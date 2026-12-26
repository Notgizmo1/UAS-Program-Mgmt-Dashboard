"""Background fetchers for the ops wall.

Each source has a parser that turns an upstream response into the payload
described in docs/V2_PLAN.md section 6. A parser raises on anything it does not
understand, so a bad response is reported as a failed fetch and never read as
"nothing to report". A failed fetch keeps the last good data until it goes stale.
"""
import copy
import json
import math
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

USER_AGENT = "drone-ops-dashboard/2.0"
TIMEOUT_S = 15
MAX_BODY = 20 * 1024 * 1024
METAR_STALE_S = 75 * 60
TAF_MAX_ISSUE_S = 9 * 3600
FUTURE_LIMIT_S = 600
SKEW_LIMIT_S = 300
CLOCK_JUMP_S = 30
UNMAPPED_STATES = ("VA", "NC", "MD", "DC")
TFR_KEEP_NM = 30
KT_PER_KMH = 0.539957
FT_PER_M = 3.28084
M_PER_SM = 1609.344

AWC = "https://aviationweather.gov/api/data/"
ARCGIS = "https://services6.arcgis.com/ssFJjBXIUyZDrSYZ/arcgis/rest/services/"
RESTRICTION_LAYERS = ("DoD_Mar_13", "Part_Time_National_Security_UAS_Flight_Restrictions")
FACILITY_LAYER = "FAA_UAS_FacilityMap_Data"

# id: (label, required, refresh_s, max_age_s, max_fetch_age_s)
SPECS = {
    "metar": ("METAR", True, 300, 4500, 900),
    "taf": ("TAF", True, 900, 32400, 3600),
    "pirep": ("PIREP", True, 600, 1800, 1800),
    "openmeteo": ("Open-Meteo", True, 1800, 18000, 7200),
    "openmeteo_models": ("Model spread", False, 3600, 18000, 10800),
    "nws_grid": ("NWS grid", False, 1800, 21600, 7200),
    "alerts": ("NWS alerts", True, 300, 1800, 1800),
    "tfr": ("FAA TFR", True, 600, 1800, 1800),
    "kp": ("SWPC Kp", True, 3600, 21600, 21600),
    "hazards": ("AIRMET/SIGMET", True, 900, 3600, 3600),
    "airspace": ("FAA airspace", False, 86400, 604800, 604800),
    "radar": ("Radar", False, 300, 1800, 1800),
}


# ---------------------------------------------------------------- helpers

def iso(dt):
    if dt is None:
        return None
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    """ISO 8601 string (Z or offset, naive means UTC) or epoch seconds, else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, timezone.utc)
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except (ValueError, OverflowError, OSError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def need_time(value):
    dt = parse_time(value)
    if dt is None:
        raise ValueError("unreadable time: %r" % (value,))
    return dt


def num(value):
    """Finite float or int, else None. Never turns missing into 0."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, str):
        value = value.strip().rstrip("+")
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return int(out) if isinstance(value, int) else out


def visibility(value):
    """SM from 10, "10+", "6+", "1/2", "1 1/2" or "M1/4"."""
    if not isinstance(value, str):
        return num(value)
    text = value.strip().upper().rstrip("+").lstrip("PM").replace("SM", "").strip()
    if not text:
        return None
    try:
        total = 0.0
        for part in text.split():
            if "/" in part:
                top, bottom = part.split("/")
                total += float(top) / float(bottom)
            else:
                total += float(part)
    except (ValueError, ZeroDivisionError):
        return None
    return total if math.isfinite(total) else None


def haversine_nm(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2)
    return 2 * 3440.065 * math.asin(min(1.0, math.sqrt(a)))


def point_in_ring(lon, lat, ring):
    """Ray casting. ring is a list of (lon, lat)."""
    inside = False
    j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i]
        xj, yj = ring[j]
        if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
            inside = not inside
        j = i
    return inside


def ring_distance_nm(lon, lat, ring):
    """Distance from a point to a polygon edge, flat-earth (fine at TFR scale)."""
    scale = 60.0 * math.cos(math.radians(lat))
    pts = [((x - lon) * scale, (y - lat) * 60.0) for x, y in ring]
    best = None
    for i, (x1, y1) in enumerate(pts):
        x2, y2 = pts[(i + 1) % len(pts)]
        dx, dy = x2 - x1, y2 - y1
        length = dx * dx + dy * dy
        t = 0.0 if length == 0 else max(0.0, min(1.0, -(x1 * dx + y1 * dy) / length))
        d = math.hypot(x1 + t * dx, y1 + t * dy)
        best = d if best is None else min(best, d)
    return best


def load_json(body):
    return json.loads(body.decode("utf-8"))


def expect_list(value, what):
    if not isinstance(value, list):
        raise ValueError("%s: expected a list" % what)
    return value


def ceiling_from_layers(clouds, vert_vis):
    """Return (ceiling_ft, unknown). unknown means a ceiling layer with no base."""
    bases, unknown, low = [], False, False
    vv = num(vert_vis)
    if vv is not None:
        bases.append(vv * 100 if vv < 100 else vv)
    for layer in clouds or []:
        cover = str(layer.get("cover") or "").upper()
        if cover not in ("BKN", "OVC", "OVX", "VV"):
            continue
        base = num(layer.get("base"))
        if cover in ("OVX", "VV") and vv is not None:
            continue
        if base is None:
            unknown = True
            low = low or not bases  # layers are listed lowest first
        else:
            bases.append(base)
    if low and bases:
        return 0, unknown  # a lower ceiling of unknown height: fail closed
    return (int(min(bases)) if bases else None), unknown


# ---------------------------------------------------------------- parsers

def parse_metar(data):
    """AWC METAR JSON to {station_id: Station without age_s/stale}."""
    out = {}
    for m in expect_list(data, "metar"):
        sid = m.get("icaoId")
        observed = parse_time(m.get("obsTime"))
        if not sid or observed is None:
            continue
        if sid in out and parse_time(out[sid]["observed_at"]) >= observed:
            continue
        vrb = str(m.get("wdir")).upper() == "VRB"
        ceiling, ceiling_unknown = ceiling_from_layers(m.get("clouds"), m.get("vertVis"))
        vis = visibility(m.get("visib"))
        if ceiling_unknown and ceiling is None:
            ceiling = 0  # sky obscured to an unknown height: fail closed
        out[sid] = {
            "id": sid,
            "name": str(m.get("name") or sid).split(",")[0],
            "observed_at": iso(observed),
            "wdir": None if vrb else num(m.get("wdir")),
            "vrb": vrb,
            "wspd": num(m.get("wspd")),
            "wgst": num(m.get("wgst")),
            "vis_sm": vis,
            "ceiling_ft": ceiling,
            "clouds": [{"cover": c.get("cover"), "base_ft": num(c.get("base"))}
                       for c in m.get("clouds") or []],
            "wx": m.get("wxString") or None,
            "temp_c": num(m.get("temp")),
            "dewpoint_c": num(m.get("dewp")),
            "altimeter_hpa": num(m.get("altim")),
            "flt_cat": m.get("fltCat") or None,
            "raw": m.get("rawOb"),
        }
    if not out:
        raise ValueError("metar: no usable reports")
    return out


def parse_taf(data):
    items = []
    for t in expect_list(data, "taf"):
        periods = []
        for f in t.get("fcsts") or []:
            vrb = str(f.get("wdir")).upper() == "VRB"
            ceiling, unknown = ceiling_from_layers(f.get("clouds"), f.get("vertVis"))
            if unknown and ceiling is None:
                ceiling = 0  # forecast obscuration with no height: fail closed
            sfc = {"spd": num(f.get("wspd")), "dir": None if vrb else num(f.get("wdir")),
                   "vrb": vrb, "gust": num(f.get("wgst"))}
            periods.append({
                "from": iso(need_time(f.get("timeFrom"))),
                "to": iso(need_time(f.get("timeTo"))),
                "change": f.get("fcstChange") or None,
                "prob": num(f.get("probability")),
                "wind": {"sfc": sfc, "ft260": None, "ft400": None, "ft590": None},
                "vis_sm": visibility(f.get("visib")),
                "ceiling_ft": ceiling,
                "wx": f.get("wxString") or None,
            })
        if not periods:
            raise ValueError("taf: forecast with no periods")
        items.append({
            "station": t.get("icaoId"),
            "issued_at": iso(need_time(t.get("issueTime"))),
            "valid_from": iso(need_time(t.get("validTimeFrom"))),
            "valid_to": iso(need_time(t.get("validTimeTo"))),
            "raw": t.get("rawTAF"),
            "periods": periods,
        })
    if not items:
        raise ValueError("taf: no forecasts")
    return {"items": items}


_TURB_RANK = ("SEV", "EXTRM", "MOD", "LGT", "NEG", "SMTH")


def _intensity(*values):
    """Worst intensity string of the given PIREP fields, or None."""
    given = [str(v).upper() for v in values if v]
    if not given:
        return None

    def rank(text):
        order = ("EXTRM", "EXTM", "SEV", "MOD", "LGT", "TRACE", "TRC")
        return next((i for i, word in enumerate(order) if word in text), len(order))

    return min(given, key=rank)


def parse_pirep(data, lat, lon):
    items = []
    for p in expect_list(data, "pirep"):
        level = num(p.get("fltLvl"))
        plat, plon = num(p.get("lat")), num(p.get("lon"))
        distance = None
        if plat is not None and plon is not None:
            distance = round(haversine_nm(lat, lon, plat, plon), 1)
        items.append({
            "t": iso(need_time(p.get("obsTime"))),
            "alt_ft_msl": int(level * 100) if level else None,
            "wdir": num(p.get("wdir")),
            "wspd": num(p.get("wspd")),
            "turb": _intensity(p.get("tbInt1"), p.get("tbInt2")),
            "icing": _intensity(p.get("icgInt1"), p.get("icgInt2")),
            "distance_nm": distance,
            "raw": p.get("rawOb"),
        })
    return {"items": items}


def _following_hour(stamps, values):
    """Open-Meteo gust and precip describe the hour BEFORE their stamp.

    Returns the value for the hour starting at each stamp: the one stamped an hour
    later, or None where there is no such row.
    """
    by_time = dict(zip(stamps, values))
    return [by_time.get(stamp + timedelta(hours=1)) for stamp in stamps]


def parse_openmeteo(data):
    hourly = data["hourly"]
    offset = timedelta(seconds=data.get("utc_offset_seconds") or 0)
    times = hourly["time"]

    def col(name, required=True):
        values = hourly.get(name)
        if values is None:
            if required:
                raise ValueError("openmeteo: missing %s" % name)
            return [None] * len(times)
        if len(values) != len(times):
            raise ValueError("openmeteo: %s has the wrong length" % name)
        return [num(v) for v in values]

    s10, s80, s120, s180 = (col("wind_speed_%dm" % m) for m in (10, 80, 120, 180))
    d10, d120 = col("wind_direction_10m"), col("wind_direction_120m")
    d80 = col("wind_direction_80m", False)
    d180 = col("wind_direction_180m", False)
    gust, temp, dew = col("wind_gusts_10m"), col("temperature_2m"), col("dew_point_2m")
    prob, mm = col("precipitation_probability"), col("precipitation")
    cloud, low = col("cloud_cover"), col("cloud_cover_low")
    vis, pressure, cape = col("visibility"), col("surface_pressure"), col("cape")

    def wind(spd, direction):
        return {"spd": spd, "dir": direction, "vrb": False}

    stamps = [need_time(text) - offset for text in times]
    gust, prob, mm = (_following_hour(stamps, c) for c in (gust, prob, mm))

    hours = []
    for i, stamp in enumerate(stamps):
        sfc = wind(s10[i], d10[i])
        sfc["gust"] = gust[i]
        hours.append({
            "t": iso(stamp),
            "wind": {"sfc": sfc,
                     "ft260": wind(s80[i], d80[i] if d80[i] is not None else d120[i]),
                     "ft400": wind(s120[i], d120[i]),
                     "ft590": wind(s180[i], d180[i])},
            "vis_sm": None if vis[i] is None else round(min(vis[i] / M_PER_SM, 10.0), 1),
            "cloud_pct": cloud[i],
            "cloud_low_pct": low[i],
            "precip_prob": prob[i],
            "precip_mm": mm[i],
            "temp_c": temp[i],
            "dewpoint_c": dew[i],
            "pressure_hpa": pressure[i],
            "cape": cape[i],
        })
    if not any(h["wind"]["sfc"]["spd"] is not None for h in hours):
        raise ValueError("openmeteo: no wind values")
    return {"run_time": None, "hours": hours}


MODEL_NAMES = ("gfs_hrrr", "ecmwf_ifs025", "icon_seamless")


def parse_openmeteo_models(data):
    hourly = data["hourly"]
    offset = timedelta(seconds=data.get("utc_offset_seconds") or 0)
    hours, seen = [], False
    stamps = [need_time(text) - offset for text in hourly["time"]]

    def column_of(var, name):
        column = hourly.get("%s_%s" % (var, name)) or []
        return [num(column[i]) if i < len(column) else None for i in range(len(stamps))]

    gusts = {name: _following_hour(stamps, column_of("wind_gusts_10m", name)) for name in MODEL_NAMES}
    for i, stamp in enumerate(stamps):
        models = {}
        for name in MODEL_NAMES:
            def value(var):
                return column_of(var, name)[i]
            row = {"sfc_kt": value("wind_speed_10m"), "gust_kt": gusts[name][i],
                   "ft260_kt": value("wind_speed_80m")}
            if any(v is not None for v in row.values()):
                models[name] = row
                seen = True
        hours.append({"t": iso(stamp), "models": models})
    if not seen:
        raise ValueError("openmeteo_models: no values")
    return {"hours": hours}


_DURATION = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?$")


def _expand(prop):
    """NWS grid {values:[{validTime: start/duration, value}]} to {hour: value}."""
    out = {}
    for entry in (prop or {}).get("values") or []:
        start_text, _, duration = entry["validTime"].partition("/")
        match = _DURATION.match(duration)
        if not match:
            raise ValueError("nws_grid: bad duration %r" % duration)
        days, hours, minutes = (int(g or 0) for g in match.groups())
        span = timedelta(days=days, hours=hours, minutes=minutes)
        if span > timedelta(days=16):
            raise ValueError("nws_grid: duration too long")
        start = need_time(start_text)
        hour = start.replace(minute=0, second=0, microsecond=0)
        while hour < start + span:
            out[hour] = entry.get("value")
            hour += timedelta(hours=1)
    return out


def parse_nws_grid(data, now):
    props = data["properties"]
    updated = need_time(props["updateTime"])

    def series(name, factor=1.0, unit=None):
        prop = props.get(name)
        if unit and prop and prop.get("values") and prop.get("uom") not in (None, unit):
            raise ValueError("nws_grid: unexpected unit for %s" % name)
        out = {}
        for hour, raw in _expand(prop).items():
            value = num(raw)
            out[hour] = None if value is None else round(value * factor, 1)
        return out

    wind = series("windSpeed", KT_PER_KMH, "wmoUnit:km_h-1")
    gust = series("windGust", KT_PER_KMH, "wmoUnit:km_h-1")
    direction = series("windDirection")
    ceiling = series("ceilingHeight", FT_PER_M, "wmoUnit:m")
    vis = series("visibility", 1 / M_PER_SM, "wmoUnit:m")
    prob = series("probabilityOfPrecipitation")
    temp = series("temperature", 1.0, "wmoUnit:degC")
    weather = _expand(props.get("weather"))
    if not wind:
        raise ValueError("nws_grid: no wind values")
    first = now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
    hours = []
    for hour in sorted(set(wind) | set(weather)):
        if hour < first or hour > first + timedelta(hours=97):
            continue
        words = []
        for item in weather.get(hour) or []:
            if item.get("weather"):
                text = " ".join(x for x in (item.get("coverage"), item["weather"]) if x)
                words.append(text.replace("_", " ").lower())
        hours.append({
            "t": iso(hour), "wind_kt": wind.get(hour), "gust_kt": gust.get(hour),
            "wind_dir": direction.get(hour), "ceiling_ft": ceiling.get(hour),
            "vis_sm": vis.get(hour), "precip_prob": prob.get(hour),
            "temp_c": temp.get(hour), "wx": words,
        })
    return {"hours": hours, "updated": iso(updated)}


def parse_alerts(data):
    items = []
    for feature in expect_list(data.get("features"), "alerts"):
        p = feature["properties"]
        if p.get("status", "Actual") != "Actual" or p.get("messageType") == "Cancel":
            continue
        if not p.get("event"):
            raise ValueError("alerts: alert with no event")
        entry = {"id": p.get("id") or feature.get("id"), "event": p["event"],
                 "severity": p.get("severity"), "headline": p.get("headline")}
        for key in ("onset", "ends", "expires"):
            entry[key] = iso(parse_time(p.get(key)))
        if entry["onset"] is None:
            entry["onset"] = iso(parse_time(p.get("effective")))
        items.append(entry)
    return {"items": items}


def _rings(geometry):
    """Outer rings of a GeoJSON Polygon or MultiPolygon, else []."""
    if not geometry:
        return []
    kind, coords = geometry.get("type"), geometry.get("coordinates")
    if kind == "Polygon":
        polygons = [coords]
    elif kind == "MultiPolygon":
        polygons = coords
    else:
        return []
    return [[(float(pt[0]), float(pt[1])) for pt in poly[0]]
            for poly in polygons if poly and len(poly[0]) >= 3]


def parse_tfr(listing, shapes, lat, lon):
    """Join getTfrList with the GeoServer polygons."""
    entries = {}
    for row in expect_list(listing, "tfr list"):
        key = str(row.get("notam_id") or "").strip()
        if not key:
            raise ValueError("tfr: entry with no notam_id")
        entries[key] = {"id": key, "type": row.get("type"), "state": row.get("state"),
                        "description": row.get("description")}
    mapped = {}
    for feature in expect_list(shapes.get("features"), "tfr shapes"):
        props = feature.get("properties") or {}
        key = str(props.get("NOTAM_KEY") or "").split("-")[0].strip()
        if not key:
            raise ValueError("tfr: shape with no NOTAM_KEY")
        entries.setdefault(key, {"id": key, "type": props.get("LEGAL"),
                                 "state": props.get("STATE"),
                                 "description": props.get("TITLE")})
        for ring in _rings(feature.get("geometry")):
            inside = point_in_ring(lon, lat, ring)
            distance = 0.0 if inside else ring_distance_nm(lon, lat, ring)
            best = mapped.get(key)
            if best is None or distance < best[0]:
                mapped[key] = (distance, inside or bool(best and best[1]))
    total = num(shapes.get("totalFeatures"))
    if total is not None and total > len(shapes["features"]):
        raise ValueError("tfr: shape list was truncated")
    items = []
    for key, entry in entries.items():
        if key in mapped:
            distance, inside = mapped[key]
            entry.update(distance_nm=round(distance, 1), contains_site=inside,
                         manual_check=False)
            if not inside and distance > TFR_KEEP_NM:
                continue
        else:
            state = str(entry.get("state") or "").upper()
            # An entry with no state cannot be ruled out either.
            if state and state not in UNMAPPED_STATES:
                continue
            entry.update(distance_nm=None, contains_site=False, manual_check=True)
        items.append(entry)
    return {"items": items}


def parse_kp(data):
    rows = expect_list(data, "kp")
    if rows and isinstance(rows[0], list):  # older header-row layout
        rows = [dict(zip(rows[0], r)) for r in rows[1:]]
    series = []
    for row in rows:
        kp = num(row.get("kp", row.get("Kp")))
        if kp is None:
            continue
        series.append({"t": iso(need_time(row.get("time_tag"))), "kp": float(kp),
                       "observed": str(row.get("observed")).lower() == "observed"})
    if not series:
        raise ValueError("kp: no values")
    return {"series": sorted(series, key=lambda s: s["t"])}


def _hundreds(value):
    if value is None:
        return None
    if str(value).upper() == "SFC":
        return 0
    level = num(value)
    return None if level is None else int(level * 100)


def parse_hazards(gairmets, sigmets, lat, lon):
    """Keep only the area hazards whose polygon covers the site."""
    def covers(coords):
        ring = [(float(c["lon"]), float(c["lat"])) for c in coords or []]
        return len(ring) >= 3 and point_in_ring(lon, lat, ring)

    items, seen = [], set()
    for g in expect_list(gairmets, "gairmet"):
        if g.get("geometryType", g.get("geom")) != "AREA" or not covers(g.get("coords")):
            continue
        valid = need_time(g.get("validTime"))
        key = (g.get("tag"), g.get("hazard"), g.get("product"), valid)
        if key in seen:
            continue
        seen.add(key)
        parts = ["G-AIRMET", g.get("product"), g.get("hazard"), g.get("severity"),
                 g.get("due_to")]
        items.append({
            "kind": "airmet", "hazard": g.get("hazard"), "severity": g.get("severity"),
            # A G-AIRMET is a snapshot; snapshots are 3 h apart.
            "valid_from": iso(valid - timedelta(minutes=90)),
            "valid_to": iso(valid + timedelta(minutes=90)),
            "base_ft": _hundreds(g.get("base")), "top_ft": _hundreds(g.get("top")),
            "raw": " ".join(str(p) for p in parts if p),
        })
    for s in expect_list(sigmets, "sigmet"):
        if not covers(s.get("coords")):
            continue
        kind = str(s.get("airSigmetType") or "SIGMET").upper()
        tops = [num(s.get(k)) for k in ("altitudeHi1", "altitudeHi2")]
        tops = [t for t in tops if t is not None]
        severity = s.get("severity")
        items.append({
            "kind": "airmet" if "AIRMET" in kind else "sigmet",
            "hazard": s.get("hazard"),
            "severity": None if severity is None else str(severity),
            "valid_from": iso(need_time(s.get("validTimeFrom"))),
            "valid_to": iso(need_time(s.get("validTimeTo"))),
            "base_ft": num(s.get("altitudeLow1")), "top_ft": max(tops) if tops else None,
            "raw": s.get("rawAirSigmet"),
        })
    return {"items": items}


def _altitude_ft(value):
    if value is None:
        return None
    text = str(value).upper()
    if text.startswith(("SURFACE", "SFC")):
        return 0
    match = re.search(r"\d[\d,]*", text)
    return int(match.group().replace(",", "")) if match else None


def parse_airspace(layers, facility):
    """layers: ArcGIS query results for the restriction layers. facility: UASFM query."""
    restrictions = []
    for layer in layers:
        for feature in expect_list(layer.get("features"), "airspace restrictions"):
            a = {str(k).lower(): v for k, v in feature["attributes"].items()}
            restrictions.append({
                "name": "National Security UAS Flight Restriction (14 CFR 99.7)",
                "facility": a.get("facility") or a.get("base"),
                "floor_ft": _altitude_ft(a.get("floor")),
                "ceiling_ft": _altitude_ft(a.get("ceiling")),
                "reference": a.get("faa_id"),
                "contact": a.get("poc"),
            })
    cells = expect_list(facility.get("features"), "facility map")
    grid = None
    if cells:
        attrs = [c["attributes"] for c in cells]
        ceilings = [num(a.get("CEILING")) for a in attrs]
        ceilings = [c for c in ceilings if c is not None]
        flag = attrs[0].get("APT1_LAANC")
        grid = {"ceiling_ft": min(ceilings) if ceilings else None,
                "airspace_class": attrs[0].get("AIRSPACE_1") or None,
                "laanc": None if flag is None else bool(flag)}
    return {"restrictions": restrictions, "facility": grid}


# ---------------------------------------------------------------- transport

def default_opener(url, timeout):
    request = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/geo+json, application/json, image/gif, */*",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_BODY + 1)
            if len(body) > MAX_BODY:
                raise ValueError("response too large")
            return response.status, dict(response.headers), body
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers or {}), b""


def atomic_write(path, data):
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)


# ---------------------------------------------------------------- manager

class SourceManager:
    def __init__(self, config, data_dir, opener=None, monotonic=None):
        self._monotonic = monotonic or time.monotonic
        self.config = config
        self.site = config["site"]
        self.stations = list(config.get("stations") or [])
        self.taf_stations = list(config.get("taf_stations") or [])
        self.opener = opener or default_opener
        self.cache_dir = os.path.join(data_dir, "cache")
        self._lock = threading.Lock()
        self._locks = {sid: threading.Lock() for sid in SPECS}
        self._state = {sid: {"fetched_at": None, "data_time": None, "data": None,
                             "ok": False, "error": None, "cached": False} for sid in SPECS}
        self._skew = {}
        self._radar = None
        self._stop = threading.Event()
        self._threads = []
        # Cached data is only reusable for the same place and stations.
        self._key = json.dumps([self.site.get("lat"), self.site.get("lon"), self.stations,
                                self.taf_stations, config.get("nws_grid")])
        self._load_cache()

    def enabled(self, source_id):
        entry = (self.config.get("sources") or {}).get(source_id) or {}
        return bool(entry.get("enabled", True))

    # -- cache

    def _load_cache(self):
        for sid in SPECS:
            try:
                with open(os.path.join(self.cache_dir, sid + ".json"), "rb") as handle:
                    saved = load_json(handle.read())
                if saved["key"] != self._key:
                    continue
                fetched = need_time(saved["fetched_at"])
                if sid == "radar":
                    with open(os.path.join(self.cache_dir, "radar.gif"), "rb") as handle:
                        self._radar = handle.read()
                self._state[sid].update(
                    fetched_at=fetched, data_time=parse_time(saved["data_time"]),
                    data=saved["data"], ok=True, cached=True)
            except (OSError, ValueError, KeyError, TypeError):
                continue

    def _save_cache(self, sid, fetched, data_time, data):
        try:
            if sid == "radar":
                atomic_write(os.path.join(self.cache_dir, "radar.gif"), self._radar)
            blob = {"key": self._key, "fetched_at": iso(fetched),
                    "data_time": iso(data_time), "data": data}
            atomic_write(os.path.join(self.cache_dir, sid + ".json"),
                         json.dumps(blob).encode("utf-8"))
        except (OSError, TypeError, ValueError) as err:
            print("cache write failed for %s: %s" % (sid, err))

    # -- fetching

    def _get(self, sid, url, now, empty_ok=False):
        status, headers, body = self.opener(url, TIMEOUT_S)
        headers = {str(k).lower(): v for k, v in (headers or {}).items()}
        self._note_date(sid, headers, now)
        if status == 204 and empty_ok:
            return headers, None
        if status != 200:
            raise ValueError("HTTP %s" % status)
        if not body:
            raise ValueError("empty response")
        return headers, body

    def _json(self, sid, url, now, empty_ok=False):
        """Parsed JSON. With empty_ok, HTTP 204 is an empty list (zero reports)."""
        _, body = self._get(sid, url, now, empty_ok)
        return [] if body is None else load_json(body)

    def _note_date(self, sid, headers, now):
        try:
            served = parsedate_to_datetime(headers["date"])
            served += timedelta(seconds=int(headers.get("age", 0)))
            skew = (now - served).total_seconds()
        except (KeyError, TypeError, ValueError, OverflowError, AttributeError):
            return
        offset = now.timestamp() - self._monotonic()
        with self._lock:
            self._skew[sid] = (skew, offset)

    def _skews(self, now):
        """Each Date header comparison, corrected for wall clock steps since it was taken."""
        offset = now.timestamp() - self._monotonic()
        with self._lock:
            samples = list(self._skew.values())
        return [skew + (offset - taken) for skew, taken in samples]

    def _fetch(self, sid, now):
        """Return (data_time, payload) or raise."""
        lat, lon = float(self.site["lat"]), float(self.site["lon"])
        ids = urllib.parse.quote(",".join(self.stations), safe=",")
        if sid == "metar":
            stations = parse_metar(self._json(sid, AWC + "metar?format=json&ids=" + ids, now))
            return None, {"stations": stations}  # data_time depends on the primary
        if sid == "taf":
            tafs = urllib.parse.quote(",".join(self.taf_stations), safe=",")
            return None, parse_taf(self._json(sid, AWC + "taf?format=json&ids=" + tafs, now))
        if sid == "pirep":
            url = AWC + "pirep?format=json&distance=75&age=2&id=" + urllib.parse.quote(self.stations[0])
            return now, parse_pirep(self._json(sid, url, now, empty_ok=True), lat, lon)
        if sid in ("openmeteo", "openmeteo_models"):
            return self._fetch_openmeteo(sid, lat, lon, now)
        if sid == "nws_grid":
            url = "https://api.weather.gov/gridpoints/" + str(self.config["nws_grid"])
            payload = parse_nws_grid(self._json(sid, url, now), now)
            return need_time(payload.pop("updated")), payload
        if sid == "alerts":
            url = "https://api.weather.gov/alerts/active?point=%.4f,%.4f" % (lat, lon)
            return now, parse_alerts(self._json(sid, url, now))
        if sid == "tfr":
            listing = self._json(sid, "https://tfr.faa.gov/tfrapi/getTfrList", now)
            shapes = self._json(
                sid, "https://tfr.faa.gov/geoserver/TFR/ows?service=WFS&version=1.1.0"
                "&request=GetFeature&typeName=TFR:V_TFR_LOC&maxFeatures=2000"
                "&outputFormat=application/json&srsname=EPSG:4326", now)
            if shapes.get("features") is not None and len(shapes["features"]) >= 2000:
                raise ValueError("tfr: shape list may be truncated")
            return now, parse_tfr(listing, shapes, lat, lon)
        if sid == "kp":
            url = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index-forecast.json"
            return now, parse_kp(self._json(sid, url, now))
        if sid == "hazards":
            gairmets = []
            for hour in (0, 3, 6, 9, 12):
                gairmets += expect_list(self._json(
                    sid, AWC + "gairmet?format=json&fore=%d" % hour, now, empty_ok=True),
                    "gairmet")
            sigmets = self._json(sid, AWC + "airsigmet?format=json", now, empty_ok=True)
            return now, parse_hazards(gairmets, sigmets, lat, lon)
        if sid == "airspace":
            query = urllib.parse.urlencode({
                "geometry": "%s,%s" % (lon, lat), "geometryType": "esriGeometryPoint",
                "inSR": 4326, "spatialRel": "esriSpatialRelIntersects", "outFields": "*",
                "returnGeometry": "false", "f": "json"})
            results = [self._json(sid, "%s%s/FeatureServer/0/query?%s" % (ARCGIS, layer, query), now)
                       for layer in RESTRICTION_LAYERS + (FACILITY_LAYER,)]
            return now, parse_airspace(results[:-1], results[-1])
        if sid == "radar":
            headers, body = self._get(
                sid, "https://radar.weather.gov/ridge/standard/KAKQ_loop.gif", now)
            if not body.startswith((b"GIF87a", b"GIF89a")):
                raise ValueError("radar: not a GIF")
            modified = now
            if headers.get("last-modified"):
                modified = parsedate_to_datetime(headers["last-modified"])
            self._radar = body
            return modified, {}
        raise ValueError("unknown source " + sid)

    def _fetch_openmeteo(self, sid, lat, lon, now):
        base = {"latitude": lat, "longitude": lon, "wind_speed_unit": "kn",
                "timezone": "GMT", "forecast_days": 4}
        if sid == "openmeteo":
            names = ["wind_speed_%dm" % m for m in (10, 80, 120, 180)]
            names += ["wind_direction_%dm" % m for m in (10, 80, 120, 180)]
            names += ["wind_gusts_10m", "temperature_2m", "dew_point_2m",
                      "precipitation_probability", "precipitation", "cloud_cover",
                      "cloud_cover_low", "visibility", "surface_pressure", "cape"]
        else:
            names = ["wind_speed_10m", "wind_gusts_10m", "wind_speed_80m"]
            base["models"] = ",".join(MODEL_NAMES)
        base["hourly"] = ",".join(names)
        url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(base, safe=",")
        data = self._json(sid, url, now)
        if sid == "openmeteo_models":
            return now, parse_openmeteo_models(data)
        payload = parse_openmeteo(data)
        run = None
        try:
            meta = self._json(
                sid, "https://api.open-meteo.com/data/ncep_hrrr_conus/static/meta.json", now)
            run = parse_time(meta.get("last_run_initialisation_time"))
        except Exception:  # the run time is a nicety; the forecast still counts
            pass
        payload["run_time"] = iso(run)
        return run or now, payload

    def refresh(self, source_id, now):
        if source_id not in SPECS or not self.enabled(source_id):
            return
        with self._locks[source_id]:
            try:
                data_time, payload = self._fetch(source_id, now)
            except Exception as err:  # never raises: record and keep last good data
                message = "%s: %s" % (type(err).__name__, err)
                if isinstance(err, ValueError) and str(err).startswith("HTTP "):
                    message = str(err)
                with self._lock:
                    self._state[source_id].update(ok=False, error=message[:200])
                return
            with self._lock:
                self._state[source_id].update(fetched_at=now, data_time=data_time,
                                              data=payload, ok=True, error=None, cached=False)
            self._save_cache(source_id, now, data_time, payload)

    # -- background threads

    def start(self):
        self._stop.clear()
        for sid in SPECS:
            if self.enabled(sid):
                thread = threading.Thread(target=self._run, args=(sid,),
                                          name="fetch-" + sid, daemon=True)
                thread.start()
                self._threads.append(thread)

    def _run(self, sid):
        interval = SPECS[sid][2]
        last = None
        while not self._stop.is_set():
            now = datetime.now(timezone.utc)
            with self._lock:
                ok = self._state[sid]["error"] is None
            wait = interval if ok else min(interval, 60)
            mono = self._monotonic()
            offset = now.timestamp() - mono
            if self._due(last, mono, offset, wait):
                last = (mono, offset)
                self.refresh(sid, now)
            self._stop.wait(5)

    @staticmethod
    def _due(last, mono, offset, wait):
        """last is (monotonic, wall minus monotonic) of the previous fetch.

        A wall clock step (no RTC, then NTP) forces a new fetch.
        """
        return last is None or mono - last[0] >= wait or abs(offset - last[1]) > CLOCK_JUMP_S

    def stop(self):
        self._stop.set()
        for thread in self._threads:
            thread.join(timeout=2)
        self._threads = []

    # -- reading

    def _metar_view(self, data, now):
        raw = data["stations"]
        stations = []
        for sid in self.stations:
            if sid not in raw:
                continue
            station = dict(raw[sid])
            age = (now - need_time(station["observed_at"])).total_seconds()
            station["age_s"] = int(age)
            station["stale"] = age > METAR_STALE_S or age < -FUTURE_LIMIT_S
            stations.append(station)
        primary = next((s for s in stations if not s["stale"]), None)
        if primary:
            data_time = primary["observed_at"]
        else:
            data_time = max((s["observed_at"] for s in stations), default=None)
        return ({"primary": primary["id"] if primary else None, "stations": stations},
                parse_time(data_time))

    def _taf_view(self, data, now):
        items, issued = [], []
        for taf in data["items"]:
            taf = copy.deepcopy(taf)
            issue = need_time(taf["issued_at"])
            taf["stale"] = (now >= need_time(taf["valid_to"])
                            or (now - issue).total_seconds() > TAF_MAX_ISSUE_S)
            if not taf["stale"]:
                issued.append(issue)
            items.append(taf)
        items.sort(key=lambda t: self.taf_stations.index(t["station"])
                   if t["station"] in self.taf_stations else len(self.taf_stations))
        if not issued:
            issued = [need_time(t["issued_at"]) for t in items]
            return {"items": items}, min(issued, default=None), True
        return {"items": items}, min(issued), False

    def snapshot(self, now):
        with self._lock:
            states = {sid: dict(state) for sid, state in self._state.items()}
        skews = self._skews(now)
        clock_confirmed = bool(skews) and max(map(abs, skews)) <= SKEW_LIMIT_S
        out = {}
        for sid, (label, required, _, max_age, max_fetch_age) in SPECS.items():
            state = states[sid]
            enabled = self.enabled(sid)
            data = state["data"] if enabled else None
            data_time = state["data_time"] if enabled else None
            fetched = state["fetched_at"] if enabled else None
            forced_stale = False
            if data is not None:
                try:
                    if sid == "metar":
                        data, data_time = self._metar_view(data, now)
                    elif sid == "taf":
                        data, data_time, forced_stale = self._taf_view(data, now)
                    else:
                        data = copy.deepcopy(data)
                except (KeyError, TypeError, ValueError):
                    data, data_time = None, None
            # Data restored from disk never supports a verdict: after a reboot the
            # clock may be far behind, which would make old data look new.
            if data is not None and state["cached"]:
                forced_stale = True
                for row in data.get("stations") or [] if sid == "metar" else []:
                    row["stale"] = True
                if sid == "metar":
                    data["primary"] = None
                for row in data.get("items") or [] if sid == "taf" else []:
                    row["stale"] = True
                if not clock_confirmed:
                    data_time = fetched = None       # age unknown
            age = None if data_time is None else int((now - data_time).total_seconds())
            stale = (not enabled or data is None or age is None or fetched is None
                     or forced_stale or age > max_age
                     or not -FUTURE_LIMIT_S <= (now - fetched).total_seconds() <= max_fetch_age)
            out[sid] = {
                "label": label, "required": required, "enabled": enabled,
                "ok": enabled and state["ok"], "stale": stale,
                "fetched_at": iso(fetched), "data_time": iso(data_time), "age_s": age,
                "max_age_s": max_age, "max_fetch_age_s": max_fetch_age,
                "error": state["error"] if enabled else None, "data": data,
            }
        return out

    def radar_bytes(self):
        return self._radar

    def clock_status(self, now):
        skews = self._skews(now)
        with self._lock:
            metar = self._state["metar"]["data"]
            pirep = self._state["pirep"]["data"]
        worst = max(skews, key=abs, default=0)
        if abs(worst) > SKEW_LIMIT_S:
            return {"ok": False, "note": "Device clock is %d min %s internet time" % (
                round(abs(worst) / 60), "ahead of" if worst > 0 else "behind")}
        times = [s.get("observed_at") for s in ((metar or {}).get("stations") or {}).values()]
        times += [p.get("t") for p in (pirep or {}).get("items") or []]
        for text in times:
            observed = parse_time(text)
            if observed and (observed - now).total_seconds() > FUTURE_LIMIT_S:
                return {"ok": False, "note": "Device clock is behind: an observation is in the future"}
        return {"ok": True, "note": None}
