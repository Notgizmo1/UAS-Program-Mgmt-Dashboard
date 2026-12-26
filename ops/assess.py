"""Pure weather assessment for the ops wall (contract: docs/V2_PLAN.md).

No I/O and no clock reads: everything comes from the arguments.
Rule of thumb everywhere in this file: missing, stale or unparseable data
never produces GO. Limits come from config["limits"]; a missing limit key
raises, and the server turns that into UNKNOWN.
"""

import math
import re
from datetime import date, datetime, timedelta, timezone, tzinfo

UTC = timezone.utc
HOUR = timedelta(hours=1)

GO, CAUTION, NOGO, UNKNOWN = "GO", "CAUTION", "NOGO", "UNKNOWN"
LABELS = {GO: "WX GO", CAUTION: "WX CAUTION", NOGO: "WX NO-GO", UNKNOWN: "NO DATA"}
_SEV_RANK = {"nogo": 3, "unknown": 2, "caution": 1}

NOW_SOURCES = ("metar", "taf", "openmeteo", "pirep", "alerts", "tfr", "kp", "hazards")
FORECAST_SOURCES = ("openmeteo", "alerts", "tfr", "kp", "hazards")
SOURCE_LABELS = {
    "metar": "METAR", "taf": "TAF", "openmeteo": "Open-Meteo", "openmeteo_models": "Model spread",
    "nws_grid": "NWS grid", "pirep": "PIREP", "alerts": "NWS alerts", "tfr": "FAA TFR",
    "kp": "Kp index", "hazards": "AIRMET/SIGMET",
}
# (max_age_s, max_fetch_age_s), used only if the snapshot entry lacks its own.
_DEFAULT_AGES = {
    "metar": (4500, 900), "taf": (32400, 3600), "pirep": (1800, 1800), "openmeteo": (18000, 7200),
    "openmeteo_models": (18000, 10800), "nws_grid": (21600, 7200), "alerts": (1800, 1800),
    "tfr": (1800, 1800), "kp": (21600, 21600), "hazards": (3600, 3600),
}
# Key that must hold a list in each payload, and whether an empty list is a valid answer.
_PAYLOAD = {
    "metar": ("stations", False), "taf": ("items", False), "openmeteo": ("hours", False),
    "openmeteo_models": ("hours", False), "nws_grid": ("hours", False), "pirep": ("items", True),
    "alerts": ("items", True), "tfr": ("items", True), "kp": ("series", False),
    "hazards": ("items", True),
}

FUTURE_SKEW = timedelta(minutes=10)
STATION_MAX_AGE = timedelta(minutes=75)
TAF_MAX_ISSUE_AGE = timedelta(hours=9)
DEFAULT_STATIONS = ("KNFE", "KNTU", "KORF", "KCPK", "KNGU")
ICING_TEMP_C = 2.0
ICING_SPREAD_C = 2.0
LOW_CLOUD_PCT = 50.0
OUTLOOK_HOURS = 72
WINDOW_DAYS = 3
WINDOWS_PER_DAY = 3
NEAR_TERM = timedelta(hours=2)
TFR_HORIZON = timedelta(hours=24)

NOGO_ALERTS = {
    "tornado warning", "tornado watch", "severe thunderstorm warning", "high wind warning",
    "winter storm warning", "ice storm warning", "blizzard warning", "hurricane warning",
    "hurricane watch", "tropical storm warning", "extreme wind warning", "flash flood warning",
    "snow squall warning", "dust storm warning",
}
# Hazards with a base above this are far over a 400 ft operation (unknown base counts).
HAZARD_MAX_BASE_FT = 3000
# Unmapped TFRs in these states change the verdict; others are listed as advisories.
TFR_CAUTION_STATES = ("VA", "NC")
_WX_NOGO = ("TS", "RA", "SN", "DZ", "SG", "PL", "GR", "GS", "IC", "UP", "SH", "FZ", "FG",
            "FC", "SQ", "SS", "DS")
_WX_CAUTION = ("BR", "HZ", "FU", "DU", "SA", "VA")
_NWS_NOGO = ("rain", "drizzle", "snow", "sleet", "freezing", "ice", "shower", "fog", "hail")
_NWS_CAUTION = ("haze", "smoke", "mist")
_MODEL_LABELS = {
    "gfs_hrrr": "HRRR", "gfs_seamless": "GFS", "ecmwf_ifs025": "ECMWF", "icon_seamless": "ICON",
    "gem_seamless": "GEM",
}


# ---------------------------------------------------------------- time

def _nth_sunday(year, month, n):
    first = date(year, month, 1)
    return first + timedelta(days=(6 - first.weekday()) % 7 + 7 * (n - 1))


class USEastern(tzinfo):
    """US Eastern with the post-2007 DST rules, for hosts without tz data."""

    _STD = timedelta(hours=-5)
    _DST = timedelta(hours=-4)

    @staticmethod
    def _bounds(year):
        # Wall-clock times of the two transitions (naive).
        start = _nth_sunday(year, 3, 2)
        end = _nth_sunday(year, 11, 1)
        return (datetime(year, start.month, start.day, 2), datetime(year, end.month, end.day, 2))

    def _is_dst(self, dt):
        start, end = self._bounds(dt.year)
        wall = dt.replace(tzinfo=None)
        if start <= wall < start + HOUR:          # skipped hour
            return bool(dt.fold)
        if end - HOUR <= wall < end:              # repeated hour
            return not dt.fold
        return start + HOUR <= wall < end - HOUR

    def utcoffset(self, dt):
        return self._DST if dt is not None and self._is_dst(dt) else self._STD

    def dst(self, dt):
        return HOUR if dt is not None and self._is_dst(dt) else timedelta(0)

    def tzname(self, dt):
        return "EDT" if dt is not None and self._is_dst(dt) else "EST"

    def fromutc(self, dt):
        start, end = self._bounds(dt.year)
        naive = dt.replace(tzinfo=None)
        start_utc = start - self._STD             # 07:00 UTC
        end_utc = end - self._DST                 # 06:00 UTC
        if start_utc <= naive < end_utc:
            return dt + self._DST
        local = dt + self._STD
        # First hour after the autumn change repeats the previous wall hour.
        if end_utc <= naive < end_utc + HOUR:
            local = local.replace(fold=1)
        return local


def local_tz(name):
    """ZoneInfo(name) if available, else built-in US Eastern DST rules."""
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return USEastern()


def sun_times(day, lat, lon):
    """Civil dawn, sunrise, sunset and civil dusk (aware UTC) for a local date.

    NOAA solar equations. A value is None if the sun never crosses that angle.
    """
    noon = datetime(day.year, day.month, day.day, 12, tzinfo=UTC) - timedelta(hours=lon / 15.0)

    def solve(elevation, sign):
        t = noon
        for _ in range(3):
            jd = t.timestamp() / 86400.0 + 2440587.5
            c = (jd - 2451545.0) / 36525.0
            l0 = math.radians((280.46646 + c * (36000.76983 + c * 0.0003032)) % 360)
            m = math.radians(357.52911 + c * (35999.05029 - 0.0001537 * c))
            e = 0.016708634 - c * (0.000042037 + 0.0000001267 * c)
            eq_c = (math.sin(m) * (1.914602 - c * (0.004817 + 0.000014 * c))
                    + math.sin(2 * m) * (0.019993 - 0.000101 * c) + math.sin(3 * m) * 0.000289)
            omega = math.radians(125.04 - 1934.136 * c)
            app = l0 + math.radians(eq_c - 0.00569 - 0.00478 * math.sin(omega))
            eps0 = 23 + (26 + (21.448 - c * (46.815 + c * (0.00059 - c * 0.001813))) / 60) / 60
            eps = math.radians(eps0 + 0.00256 * math.cos(omega))
            decl = math.asin(math.sin(eps) * math.sin(app))
            y = math.tan(eps / 2) ** 2
            eqtime = 4 * math.degrees(
                y * math.sin(2 * l0) - 2 * e * math.sin(m) + 4 * e * y * math.sin(m) * math.cos(2 * l0)
                - 0.5 * y * y * math.sin(4 * l0) - 1.25 * e * e * math.sin(2 * m))
            la = math.radians(lat)
            cos_h = ((math.sin(math.radians(elevation)) - math.sin(la) * math.sin(decl))
                     / (math.cos(la) * math.cos(decl)))
            if not -1 <= cos_h <= 1:
                return None
            hour_angle = math.degrees(math.acos(cos_h))
            t = noon - timedelta(minutes=eqtime) + timedelta(minutes=sign * 4 * hour_angle)
        return t.replace(microsecond=0)

    return {
        "civil_dawn": solve(-6.0, -1), "sunrise": solve(-0.833, -1),
        "sunset": solve(-0.833, 1), "civil_dusk": solve(-6.0, 1),
    }


def _parse(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _iso(dt):
    return None if dt is None else dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _floor_hour(dt):
    return dt.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


# ---------------------------------------------------------------- values

def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _pos(value):
    """A non-negative number (wind speed, visibility...), else None."""
    value = _num(value)
    return value if value is not None and value >= 0 else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _dicts(value):
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _r1(value):
    return None if value is None else round(value, 1)


def _max(values):
    values = [v for v in values if v is not None]
    return max(values) if values else None


def _min(values):
    values = [v for v in values if v is not None]
    return min(values) if values else None


def _wind(value):
    """Normalise a Wind object; every level always present."""
    value = _dict(value)
    out = {}
    for level in ("sfc", "ft260", "ft400", "ft590"):
        src = _dict(value.get(level))
        item = {"spd": _pos(src.get("spd")), "dir": _num(src.get("dir")), "vrb": bool(src.get("vrb"))}
        if level == "sfc":
            item["gust"] = _pos(src.get("gust"))
        out[level] = item
    return out


def density_altitude(temp_c, pressure_hpa):
    if temp_c is None or pressure_hpa is None or pressure_hpa <= 0:
        return None
    pressure_alt = 145366.45 * (1 - (pressure_hpa / 1013.25) ** 0.190284)
    isa = 15.0 - 1.98 * pressure_alt / 1000.0
    return int(round((pressure_alt + 118.8 * (temp_c - isa)) / 10.0) * 10)


# ---------------------------------------------------------------- reasons

def _reason(code, severity, text, source, value=None, limit=None, rank=0.0, key=None):
    return {"code": code, "severity": severity, "text": text, "source": source,
            "value": _r1(value) if isinstance(value, float) else value, "limit": limit,
            "_rank": rank, "_key": key or code}


def _merge(reasons):
    """One reason per key (the worst), sorted nogo, unknown, caution."""
    best = {}
    for r in reasons:
        old = best.get(r["_key"])
        if old is None or (_SEV_RANK[r["severity"]], r["_rank"]) > (_SEV_RANK[old["severity"]], old["_rank"]):
            best[r["_key"]] = r
    return sorted(best.values(), key=lambda r: -_SEV_RANK[r["severity"]])


def _public(reasons):
    return [{k: v for k, v in r.items() if not k.startswith("_")} for r in reasons]


def _level(reasons):
    severities = {r["severity"] for r in reasons}
    if "nogo" in severities:
        return NOGO
    if "unknown" in severities:
        return UNKNOWN
    return CAUTION if severities else GO


def _high(out, code, value, caution, nogo, text, source):
    """value >= threshold. text is a format string taking value and limit."""
    if value is None:
        return
    if nogo is not None and value >= nogo:
        out.append(_reason(code, "nogo", text % (round(value), nogo), source, value, nogo, value))
    elif value >= caution:
        out.append(_reason(code, "caution", text % (round(value), caution), source, value, caution, value))


def _low(out, code, value, caution, nogo, text, source):
    """value < threshold."""
    if value is None:
        return
    shown = ("%.2f" % value).rstrip("0").rstrip(".")
    if value < nogo:
        out.append(_reason(code, "nogo", text % (shown, nogo), source, value, nogo, -value))
    elif value < caution:
        out.append(_reason(code, "caution", text % (shown, caution), source, value, caution, -value))


def _wx_codes(out, wx, source):
    """METAR/TAF present weather string such as "-RA BR" or "VCTS"."""
    if not isinstance(wx, str):
        return
    for token in wx.upper().split():
        body = token.lstrip("+-")
        if body.startswith("RE") or body == "NSW":
            continue
        if body.startswith("VC"):
            body = body[2:]
        codes = re.findall("..", body)
        if "TS" in codes:
            out.append(_reason("thunder", "nogo", "Thunderstorm (%s %s)" % (source.upper(), token), source))
        elif any(c in _WX_NOGO for c in codes):
            out.append(_reason("wx", "nogo", "Weather %s (%s)" % (token, source.upper()), source))
        elif any(c in _WX_CAUTION for c in codes):
            out.append(_reason("wx", "caution", "Weather %s (%s)" % (token, source.upper()), source))


def _nws_wx(out, phrases):
    for phrase in phrases if isinstance(phrases, list) else []:
        if not isinstance(phrase, str):
            continue
        p = phrase.lower().replace("_", " ")
        text = "NWS forecast: %s" % p
        if "thunder" in p:
            severity = "caution" if "chance" in p else "nogo"
            out.append(_reason("thunder", severity, text, "nws_grid"))
        elif any(w in p for w in _NWS_NOGO):
            out.append(_reason("wx", "nogo", text, "nws_grid"))
        elif any(w in p for w in _NWS_CAUTION):
            out.append(_reason("wx", "caution", text, "nws_grid"))


# ---------------------------------------------------------------- snapshot

def _age_text(seconds):
    if seconds >= 172800:
        return "%d d old" % (seconds // 86400)
    if seconds >= 7200:
        return "%d h old" % (seconds // 3600)
    return "%d min old" % max(0, seconds // 60)


class _Sources:
    """Payloads plus the reason each source cannot support GO (if any)."""

    def __init__(self, snapshot, now):
        self.data = {}      # enabled and well formed, possibly stale
        self.fresh = {}     # also not stale
        self.problem = {}   # source id -> unknown reason
        for sid in _DEFAULT_AGES:
            self._load(sid, _dict(_dict(snapshot).get(sid)), now)

    def _load(self, sid, entry, now):
        label = SOURCE_LABELS[sid]

        def fail(code, text):
            self.problem[sid] = _reason(code, "unknown", text, sid, key="%s:%s" % (code, sid))

        if not entry:
            return fail("source_unavailable", "%s unavailable" % label)
        if entry.get("enabled") is not True:
            return fail("source_disabled", "%s disabled" % label)
        payload = entry.get("data")
        key, empty_ok = _PAYLOAD[sid]
        rows = payload.get(key) if isinstance(payload, dict) else None
        if not isinstance(rows, list) or (not rows and not empty_ok) or len(_dicts(rows)) != len(rows):
            return fail("source_unavailable", "%s unavailable" % label)
        self.data[sid] = payload

        max_age = _num(entry.get("max_age_s")) or _DEFAULT_AGES[sid][0]
        max_fetch = _num(entry.get("max_fetch_age_s")) or _DEFAULT_AGES[sid][1]
        stale = entry.get("stale") is not False
        age = None
        for stamp, limit in ((entry.get("data_time"), max_age), (entry.get("fetched_at"), max_fetch)):
            when = _parse(stamp)
            if when is None or when - now > FUTURE_SKEW or (now - when).total_seconds() > limit:
                stale = True
            if when is not None and age is None:
                age = int((now - when).total_seconds())
        if stale:
            suffix = " (%s)" % _age_text(age) if age is not None and age >= 0 else ""
            return fail("source_stale", "%s stale%s" % (label, suffix))
        self.fresh[sid] = payload


def _hour_index(payload):
    out = {}
    for row in _dicts(_dict(payload).get("hours")):
        t = _parse(row.get("t"))
        if t is not None:
            out[_floor_hour(t)] = row
    return out


def _station_time(station, now):
    """Observation time if the station is current, else None."""
    observed = _parse(station.get("observed_at"))
    if station.get("stale") or observed is None:
        return None
    if now - observed > STATION_MAX_AGE or observed - now > FUTURE_SKEW:
        return None
    return observed


def _pick_station(payload, config, now):
    """(station, assessed, others).

    station is the first current one with wind and visibility, else the first
    current one. assessed also holds every incomplete current station ahead of it,
    so a dangerous report is never dropped for lacking one value. others are the
    remaining current stations.
    """
    stations = {s.get("id"): s for s in _dicts(_dict(payload).get("stations"))}
    order = [_dict(payload).get("primary")] + list(config.get("stations") or DEFAULT_STATIONS)
    current = [stations[i] for i in dict.fromkeys(order)
               if i in stations and _station_time(stations[i], now)]
    for index, station in enumerate(current):
        if _pos(station.get("wspd")) is not None and _pos(station.get("vis_sm")) is not None:
            return station, current[:index + 1], current[index + 1:]
    return (current[0] if current else None), current, []


def _nearby_reasons(stations, lim):
    """Thunderstorm or NOGO-level wind at a station that is not the one assessed."""
    out = []
    for station in stations:
        sid = station.get("id")
        seen = []
        _wx_codes(seen, station.get("wx"), "metar")
        if any(r["code"] == "thunder" for r in seen):
            out.append(_reason("nearby_wx", "caution", "%s reports thunderstorm" % sid, "metar",
                               key="nearby_wx:%s" % sid))
        wind = _max([_pos(station.get("wspd")), _pos(station.get("wgst"))])
        if wind is not None and wind >= lim["wind_nogo_kt"]:
            out.append(_reason("nearby_wind", "caution",
                               "%s reports %d kt (limit %s)" % (sid, round(wind), lim["wind_nogo_kt"]),
                               "metar", wind, lim["wind_nogo_kt"], wind, key="nearby_wind:%s" % sid))
    return out


class _Ctx:
    def __init__(self, snapshot, config, now, bias, clock_ok):
        self.config = config
        self.limits = config["limits"]
        self.now = now
        self.bias = bias
        self.clock_ok = clock_ok
        site = config["site"]
        self.lat, self.lon = site["lat"], site["lon"]
        self.tz = local_tz(site.get("timezone", "America/New_York"))
        self.src = _Sources(snapshot, now)
        self.model = _hour_index(self.src.data.get("openmeteo"))
        # Optional sources are ignored once stale.
        self.nws = _hour_index(self.src.fresh.get("nws_grid"))
        self.models = _hour_index(self.src.fresh.get("openmeteo_models"))
        self.taf_periods = self._taf_periods()
        self._sun = {}

    def _taf_periods(self):
        periods = []
        for item in _dicts(_dict(self.src.data.get("taf")).get("items")):
            issued, valid_to = _parse(item.get("issued_at")), _parse(item.get("valid_to"))
            if item.get("stale") or valid_to is None or self.now >= valid_to:
                continue
            if issued is None or self.now - issued > TAF_MAX_ISSUE_AGE:
                continue
            for p in _dicts(item.get("periods")):
                start, end = _parse(p.get("from")), _parse(p.get("to"))
                if start is not None and end is not None:
                    periods.append((start, end, p))
        return periods

    def taf_between(self, a, b):
        return [p for start, end, p in self.taf_periods if start < b and end > a]

    def sun(self, day):
        if day not in self._sun:
            self._sun[day] = sun_times(day, self.lat, self.lon)
        return self._sun[day]

    def light_at(self, t):
        s = self.sun(t.astimezone(self.tz).date())
        if None in s.values():
            return "night"
        if s["sunrise"] <= t < s["sunset"]:
            return "day"
        if s["civil_dawn"] <= t < s["civil_dusk"]:
            return "civil"
        return "night"

    def light_over(self, a, b):
        """Darkest light condition in [a, b)."""
        rank = {"day": 0, "civil": 1, "night": 2}
        worst = self.light_at(a)
        t = a
        last = max(a, b - timedelta(seconds=1))
        while t < last:
            t = min(t + timedelta(minutes=5), last)
            light = self.light_at(t)
            if rank[light] > rank[worst]:
                worst = light
        return worst

    def light_reasons(self, light):
        if light == "civil":
            return [_reason("light", "caution", "Civil twilight", "sun", rank=1)]
        if light == "night" and not self.limits["allow_night"]:
            return [_reason("light", "nogo", "Night", "sun", rank=2)]
        return []

    def source_reasons(self, ids):
        return [self.src.problem[i] for i in ids if i in self.src.problem]

    # Time-window sources. Stale data still adds adverse reasons.

    def alert_reasons(self, a, b):
        out = []
        for alert in _dicts(_dict(self.src.data.get("alerts")).get("items")):
            start = _parse(alert.get("onset"))
            event = str(alert.get("event") or "NWS alert")
            severity = "nogo" if event.lower() in NOGO_ALERTS else "caution"
            end = _parse(alert.get("ends"))
            if end is None:
                # "expires" can be the message expiry, not the end of the hazard.
                end = _parse(alert.get("expires"))
                if end is not None and severity == "nogo":
                    end = max(end, self.now + timedelta(hours=24))
            if (start is not None and start >= b) or (end is not None and end <= a):
                continue
            out.append(_reason("alert", severity, event, "alerts", key="alert:" + event))
        return out

    def hazard_reasons(self, a, b):
        out = []
        for h in _dicts(_dict(self.src.data.get("hazards")).get("items")):
            start, end = _parse(h.get("valid_from")), _parse(h.get("valid_to"))
            if (start is not None and start >= b) or (end is not None and end < a):
                continue
            kind = str(h.get("kind") or "").lower()
            name = str(h.get("hazard") or "").upper()
            label = "SIGMET" if kind == "sigmet" else "G-AIRMET"
            text = "%s %s over site" % (label, name or "hazard")
            base = _num(h.get("base_ft"))
            if kind == "sigmet" and ("CONV" in name or name == "TS"):
                severity = "nogo"
                text = "Convective SIGMET over site"
            elif base is not None and base > self.limits.get("hazard_max_base_ft", HAZARD_MAX_BASE_FT):
                continue
            elif name.replace(" ", "_") == "SFC_WND":
                severity = "caution"
                text = "%s strong surface wind over site" % label
            elif any(w in name for w in ("LLWS", "TURB", "ICE", "ICING")):
                severity = "caution"
            else:
                continue
            out.append(_reason("hazard", severity, text, "hazards", key="hazard:" + text))
        return out

    def tfr_reasons(self):
        out = []
        near = self.limits["tfr_near_nm"]
        # Owner-reviewed standing TFRs. Only silences the unmapped "check NOTAMs" case.
        acknowledged = {str(i) for i in self.limits.get("tfr_acknowledged") or []}
        caution_states = self.limits.get("tfr_caution_states", TFR_CAUTION_STATES)
        for t in _dicts(_dict(self.src.data.get("tfr")).get("items")):
            distance = _num(t.get("distance_nm"))
            ident = str(t.get("id") or "?")
            if t.get("contains_site"):
                text = "TFR %s contains site: check NOTAM" % ident
            elif distance is not None and distance <= near:
                text = "TFR %s %.0f nm away: check NOTAM" % (ident, distance)
            elif t.get("manual_check"):
                if ident in acknowledged or str(t.get("type") or "").upper() == "UAS PUBLIC GATHERING":
                    continue
                state = str(t.get("state") or "").upper()
                if state and state not in caution_states:
                    continue        # advisory only: the wall still lists it
                text = "Unmapped %s TFR: check NOTAMs" % (t.get("state") or "area")
            else:
                continue
            code = "tfr_manual" if t.get("manual_check") else "tfr"
            out.append(_reason(code, "caution", text, "tfr", key="tfr:" + text))
        return out

    def kp_reasons(self, a, b):
        if "kp" not in self.src.data:
            return []
        values = []
        for row in _dicts(self.src.data["kp"].get("series")):
            t, kp = _parse(row.get("t")), _pos(row.get("kp"))
            if t is not None and kp is not None and t < b and t + 3 * HOUR > a:
                values.append(kp)
        if not values:
            return [_reason("kp_missing", "unknown", "No Kp value for this time", "kp")]
        kp = max(values)
        out = []
        if kp >= self.limits["kp_nogo"]:
            out.append(_reason("kp", "nogo", "Kp %.1f (limit %s)" % (kp, self.limits["kp_nogo"]),
                               "kp", float(kp), self.limits["kp_nogo"], kp))
        elif kp >= self.limits["kp_caution"]:
            out.append(_reason("kp", "caution", "Kp %.1f (limit %s)" % (kp, self.limits["kp_caution"]),
                               "kp", float(kp), self.limits["kp_caution"], kp))
        return out

    def pirep_reasons(self):
        lim = self.limits
        out = []
        for p in _dicts(_dict(self.src.data.get("pirep")).get("items")):
            alt = _num(p.get("alt_ft_msl"))
            distance = _num(p.get("distance_nm"))
            t = _parse(p.get("t"))
            if alt is not None and alt > lim["pirep_max_alt_ft"]:
                continue
            if distance is not None and distance > lim["pirep_radius_nm"]:
                continue
            if t is not None and self.now - t > timedelta(minutes=lim["pirep_max_age_min"]):
                continue
            _high(out, "pirep_wind", _pos(p.get("wspd")), lim["wind_caution_kt"], lim["wind_nogo_kt"],
                  "PIREP wind %d kt nearby (limit %s)", "pirep")
            turb = str(p.get("turb") or "").upper()
            if any(w in turb for w in ("SEV", "EXTM", "EXTRM", "EXTREME")):
                out.append(_reason("pirep_turb", "nogo", "PIREP severe turbulence nearby", "pirep", rank=2))
            elif "MOD" in turb:
                out.append(_reason("pirep_turb", "caution", "PIREP moderate turbulence nearby", "pirep", rank=1))
            if "LLWS" in turb or "LLWS" in str(p.get("raw") or "").upper():
                out.append(_reason("pirep_llws", "caution", "PIREP wind shear nearby", "pirep"))
        return out


# ---------------------------------------------------------------- weather

def _new_values():
    keys = ("sfc", "gust", "ft260", "ft400", "vis", "ceiling", "cloud_low", "precip_prob",
            "precip_mm", "temp", "da", "cape")
    values = {k: [] for k in keys}
    values.update({"icing": [], "wx": [], "nws_wx": []})
    return values


def _add(values, key, value, source):
    if value is not None:
        values[key].append((value, source))


def _add_temp(values, temp, dewpoint, source):
    _add(values, "temp", temp, source)
    if temp is not None and dewpoint is not None:
        values["icing"].append((temp, dewpoint, source))


def _model_values(values, row):
    if row is None:
        return
    wind = _wind(row.get("wind"))
    _add(values, "sfc", wind["sfc"]["spd"], "openmeteo")
    _add(values, "gust", wind["sfc"]["gust"], "openmeteo")
    _add(values, "ft260", wind["ft260"]["spd"], "openmeteo")
    _add(values, "ft400", wind["ft400"]["spd"], "openmeteo")
    _add(values, "vis", _pos(row.get("vis_sm")), "openmeteo")
    _add(values, "cloud_low", _pos(row.get("cloud_low_pct")), "openmeteo")
    _add(values, "precip_prob", _pos(row.get("precip_prob")), "openmeteo")
    _add(values, "precip_mm", _pos(row.get("precip_mm")), "openmeteo")
    _add(values, "cape", _pos(row.get("cape")), "openmeteo")
    temp, dew = _num(row.get("temp_c")), _num(row.get("dewpoint_c"))
    _add_temp(values, temp, dew, "openmeteo")
    _add(values, "da", density_altitude(temp, _num(row.get("pressure_hpa"))), "openmeteo")


def _nws_values(values, row):
    if row is None:
        return
    _add(values, "sfc", _pos(row.get("wind_kt")), "nws_grid")
    _add(values, "gust", _pos(row.get("gust_kt")), "nws_grid")
    _add(values, "vis", _pos(row.get("vis_sm")), "nws_grid")
    _add(values, "ceiling", _pos(row.get("ceiling_ft")), "nws_grid")
    _add(values, "precip_prob", _pos(row.get("precip_prob")), "nws_grid")
    _add(values, "temp", _num(row.get("temp_c")), "nws_grid")
    values["nws_wx"].append(row.get("wx"))


def _taf_values(values, periods):
    for p in periods:
        wind = _wind(p.get("wind"))
        _add(values, "sfc", wind["sfc"]["spd"], "taf")
        _add(values, "gust", wind["sfc"]["gust"], "taf")
        _add(values, "vis", _pos(p.get("vis_sm")), "taf")
        _add(values, "ceiling", _pos(p.get("ceiling_ft")), "taf")
        values["wx"].append((p.get("wx"), "taf"))


def _metar_values(values, station):
    if station is None:
        return
    _add(values, "sfc", _pos(station.get("wspd")), "metar")
    _add(values, "gust", _pos(station.get("wgst")), "metar")
    _add(values, "vis", _pos(station.get("vis_sm")), "metar")
    _add(values, "ceiling", _pos(station.get("ceiling_ft")), "metar")
    temp, dew = _num(station.get("temp_c")), _num(station.get("dewpoint_c"))
    _add_temp(values, temp, dew, "metar")
    _add(values, "da", density_altitude(temp, _num(station.get("altimeter_hpa"))), "metar")
    values["wx"].append((station.get("wx"), "metar"))


def _weather_reasons(v, lim, flight):
    out = []

    def top(key):
        return max(v[key], key=lambda p: p[0]) if v[key] else (None, None)

    def bottom(key):
        return min(v[key], key=lambda p: p[0]) if v[key] else (None, None)

    wind_caution = lim["flight_wind_caution_kt"] if flight else lim["wind_caution_kt"]
    wind_nogo = lim["flight_wind_nogo_kt"] if flight else lim["wind_nogo_kt"]
    value, src = top("sfc")
    _high(out, "wind_sfc", value, wind_caution, wind_nogo, "Wind %d kt at surface (limit %s)", src)
    value, src = top("gust")
    _high(out, "gust_sfc", value, lim["wind_caution_kt"], lim["wind_nogo_kt"],
          "Gust %d kt at surface (limit %s)", src)
    for height in (260, 400):
        value, src = top("ft%d" % height)
        _high(out, "wind_%d" % height, value, lim["aloft_caution_kt"], lim["aloft_nogo_kt"],
              "Wind %%d kt at %d ft (limit %%s)" % height, src)
    value, src = bottom("vis")
    _low(out, "vis", value, lim["vis_caution_sm"], lim["vis_nogo_sm"], "Visibility %s SM (limit %s)", src)
    value, src = bottom("ceiling")
    _low(out, "ceiling", value, lim["ceiling_caution_ft"], lim["ceiling_nogo_ft"],
         "Ceiling %s ft (limit %s)", src)
    low_cloud, src = top("cloud_low")
    if not v["ceiling"] and low_cloud is not None and low_cloud >= LOW_CLOUD_PCT:
        out.append(_reason("low_cloud", "caution", "Low cloud %d%%, ceiling unknown" % round(low_cloud), src))
    prob, src = top("precip_prob")
    _high(out, "precip_prob", prob, lim["precip_prob_caution"], lim["precip_prob_nogo"],
          "Precip chance %d%% (limit %s%%)", src)
    mm, src = top("precip_mm")
    if mm is not None and mm >= lim["precip_caution_mm"]:
        severity = "nogo" if mm >= lim["precip_nogo_mm"] else "caution"
        limit = lim["precip_nogo_mm"] if severity == "nogo" else lim["precip_caution_mm"]
        out.append(_reason("precip_mm", severity, "Precip %.1f mm/h (limit %s)" % (mm, limit),
                           src, float(mm), limit, mm))
    cape, src = top("cape")
    if (cape is not None and cape >= lim["cape_caution"]
            and prob is not None and prob >= lim["precip_prob_caution"]):
        out.append(_reason("cape", "caution", "Unstable air (CAPE %d)" % round(cape), src, rank=cape))
    cold, src = bottom("temp")
    if cold is not None:
        if cold < lim["temp_nogo_low_c"]:
            out.append(_reason("temp_low", "nogo", "Temp %d C (limit %s)" % (round(cold), lim["temp_nogo_low_c"]),
                               src, float(cold), lim["temp_nogo_low_c"], -cold))
        elif cold < lim["temp_caution_low_c"]:
            out.append(_reason("temp_low", "caution", "Temp %d C (limit %s)" % (round(cold), lim["temp_caution_low_c"]),
                               src, float(cold), lim["temp_caution_low_c"], -cold))
    hot, src = top("temp")
    if hot is not None:
        if hot > lim["temp_nogo_high_c"]:
            out.append(_reason("temp_high", "nogo", "Temp %d C (limit %s)" % (round(hot), lim["temp_nogo_high_c"]),
                               src, float(hot), lim["temp_nogo_high_c"], hot))
        elif hot > lim["temp_caution_high_c"]:
            out.append(_reason("temp_high", "caution", "Temp %d C (limit %s)" % (round(hot), lim["temp_caution_high_c"]),
                               src, float(hot), lim["temp_caution_high_c"], hot))
    for temp, dew, src in v["icing"]:
        if temp <= ICING_TEMP_C and temp - dew <= ICING_SPREAD_C:
            out.append(_reason("icing", "caution", "Icing risk: cold and near saturation", src))
    da, src = top("da")
    _high(out, "density_alt", da, lim["density_alt_caution_ft"], None,
          "Density altitude %d ft (limit %s)", src)
    for wx, src in v["wx"]:
        _wx_codes(out, wx, src)
    for phrases in v["nws_wx"]:
        _nws_wx(out, phrases)
    return out


# ---------------------------------------------------------------- confidence

def _conf(score):
    score = int(round(max(0, min(100, score))))
    return {"score": score, "level": "HIGH" if score >= 70 else "MEDIUM" if score >= 40 else "LOW"}


def _confidence(ctx, lead_h, sfc, ft260, second, verdict):
    """verdict UNKNOWN (missing or stale required data) always scores 0."""
    if verdict == UNKNOWN:
        return _conf(0)
    score = 100 - min(40, 0.6 * max(0, lead_h))
    spread = max((max(s) - min(s) for s in (sfc, ft260) if len(s) > 1), default=0)
    if spread > 8:
        score -= 30
    elif spread > 4:
        score -= 15
    if not second:
        score -= 20
    bias = _dict(ctx.bias)
    if max(abs(_num(bias.get("wind_kt")) or 0), abs(_num(bias.get("gust_kt")) or 0)) > 3:
        score -= 10
    return _conf(score)


def _comparison(ctx, t, values):
    """Sustained winds by source for the spread, and whether a second source exists."""
    sfc = [v for v, _ in values["sfc"]]
    ft260 = [v for v, _ in values["ft260"]]
    second = any(src != "openmeteo" for _, src in values["sfc"])
    for model in _dict(_dict(ctx.models.get(t)).get("models")).values():
        model = _dict(model)
        a, b = _pos(model.get("sfc_kt")), _pos(model.get("ft260_kt"))
        if a is not None:
            sfc.append(a)
            second = True
        if b is not None:
            ft260.append(b)
            second = True
    return sfc, ft260, second


def _source_stale(ctx, ids):
    return any(i in ctx.src.problem for i in ids)


# ---------------------------------------------------------------- now

def _assess_now(ctx, flight):
    """Reasons for conditions right now. Returns (reasons, station, values, light)."""
    now = ctx.now
    hour = _floor_hour(now)
    station, assessed, others = _pick_station(ctx.src.data.get("metar"), ctx.config, now)
    model = ctx.model.get(hour)
    values = _new_values()
    for reporting in assessed:
        _metar_values(values, reporting)
    _model_values(values, model)
    _nws_values(values, ctx.nws.get(hour))
    instant = now + timedelta(seconds=1)
    taf_periods = ctx.taf_between(now, instant)
    _taf_values(values, taf_periods)

    reasons = ctx.source_reasons(NOW_SOURCES)
    if station is None or _pos(station.get("wspd")) is None or _pos(station.get("vis_sm")) is None:
        reasons.append(_reason("no_observation", "unknown",
                               "No METAR under 75 min old with wind and visibility", "metar"))
    if not taf_periods and "taf" not in ctx.src.problem:
        reasons.append(_reason("no_taf", "unknown", "No current TAF", "taf"))
    reasons += _missing_values(model, has_vis=True, has_temp=station is not None
                               and _num(station.get("temp_c")) is not None)
    reasons += _weather_reasons(values, ctx.limits, flight)
    reasons += _nearby_reasons(others, ctx.limits)
    reasons += ctx.alert_reasons(now, instant) + ctx.hazard_reasons(now, instant)
    reasons += ctx.tfr_reasons() + ctx.kp_reasons(now, instant) + ctx.pirep_reasons()
    light = ctx.light_at(now)
    reasons += ctx.light_reasons(light)
    return _merge(reasons), station, values, light


def _missing_values(model, has_vis=False, has_temp=False, has_pp=False):
    if model is None:
        return [_reason("no_forecast", "unknown", "No model forecast for this hour", "openmeteo")]
    wind = _wind(model.get("wind"))
    checks = [
        ("surface wind", wind["sfc"]["spd"]), ("surface gust", wind["sfc"]["gust"]),
        ("wind at 260 ft", wind["ft260"]["spd"]), ("wind at 400 ft", wind["ft400"]["spd"]),
        ("precip", _pos(model.get("precip_mm"))),
    ]
    if not has_pp:
        checks.append(("precip chance", _pos(model.get("precip_prob"))))
    if not has_vis:
        checks.append(("visibility", _pos(model.get("vis_sm"))))
    if not has_temp:
        checks.append(("temperature", _num(model.get("temp_c"))))
    missing = [name for name, value in checks if value is None]
    if not missing:
        return []
    return [_reason("missing_data", "unknown", "Forecast missing: " + ", ".join(missing), "openmeteo")]


def _now_block(ctx, station, values, light):
    model = ctx.model.get(_floor_hour(ctx.now))
    wind = _wind(_dict(model).get("wind"))
    station = station or {}
    observed = _parse(station.get("observed_at"))
    model_gust = wind["sfc"]["gust"]
    metar_gust = _pos(station.get("wgst"))
    gust = _max([metar_gust, model_gust])
    gust_source = None
    if gust is not None:
        gust_source = "metar" if metar_gust is not None and metar_gust >= gust else "openmeteo"
    wind["sfc"] = {"spd": _pos(station.get("wspd")), "dir": _num(station.get("wdir")),
                   "vrb": bool(station.get("vrb")), "gust": gust}
    if wind["sfc"]["vrb"]:
        wind["sfc"]["dir"] = None
    temp = _num(station.get("temp_c"))
    altimeter = _num(station.get("altimeter_hpa"))
    sun = ctx.sun(ctx.now.astimezone(ctx.tz).date())
    return {
        "station": station.get("id"),
        "observed_at": _iso(observed),
        "age_s": None if observed is None else int((ctx.now - observed).total_seconds()),
        "wind": wind,
        "gust_source": gust_source,
        "vis_sm": _pos(station.get("vis_sm")),
        "ceiling_ft": _pos(station.get("ceiling_ft")),
        "wx": station.get("wx"),
        "temp_c": temp,
        "dewpoint_c": _num(station.get("dewpoint_c")),
        "altimeter_hpa": altimeter,
        "density_alt_ft": density_altitude(temp, altimeter),
        "light": light,
        "sun": {k: _iso(v) for k, v in sun.items()},
    }


# ---------------------------------------------------------------- hours

def _forecast_hour(ctx, t, flight):
    """Weather reasons for hour t, without light and TFR (added by the caller)."""
    model = ctx.model.get(t)
    values = _new_values()
    _model_values(values, model)
    _nws_values(values, ctx.nws.get(t))
    _taf_values(values, ctx.taf_between(t, t + HOUR))
    reasons = ctx.source_reasons(FORECAST_SOURCES)
    reasons += _missing_values(model, has_pp=_max(v for v, _ in values["precip_prob"]) is not None)
    reasons += _weather_reasons(values, ctx.limits, flight)
    reasons += ctx.alert_reasons(t, t + HOUR) + ctx.hazard_reasons(t, t + HOUR)
    reasons += ctx.kp_reasons(t, t + HOUR)
    return reasons, values


def _outlook(ctx, now_reasons, clock_reason):
    current = _floor_hour(ctx.now)
    hours = []
    for t in sorted(ctx.model):
        if not current <= t < current + OUTLOOK_HOURS * HOUR:
            continue
        row = ctx.model[t]
        reasons, values = _forecast_hour(ctx, t, False)
        light = ctx.light_over(t, t + HOUR)
        reasons += ctx.light_reasons(light)
        if t <= ctx.now + TFR_HORIZON:
            reasons += ctx.tfr_reasons()
        # The wall must not show a calm current hour under a bad observation.
        if t <= ctx.now:
            reasons += [r for r in now_reasons if r["code"] != "light"]
        elif t <= ctx.now + NEAR_TERM:
            reasons += [r for r in now_reasons if r["code"] != "light"]
        if clock_reason:
            reasons.append(clock_reason)
        reasons = _merge(reasons)
        verdict = UNKNOWN if clock_reason else _level(reasons)
        sfc, ft260, second = _comparison(ctx, t, values)
        lead = (t - ctx.now).total_seconds() / 3600.0
        confidence = _confidence(ctx, lead, sfc, ft260, second, verdict)
        if _source_stale(ctx, FORECAST_SOURCES):
            confidence = _conf(0)
        wind = _wind(row.get("wind"))
        wind["sfc"]["spd"] = _max(v for v, _ in values["sfc"])
        wind["sfc"]["gust"] = _max(v for v, _ in values["gust"])
        temp = _num(row.get("temp_c"))
        hours.append({
            "t": _iso(t),
            "wind": wind,
            "vis_sm": _min(v for v, _ in values["vis"]),
            "ceiling_ft": _min(v for v, _ in values["ceiling"]),
            "cloud_pct": _pos(row.get("cloud_pct")),
            "cloud_low_pct": _pos(row.get("cloud_low_pct")),
            "precip_prob": _max(v for v, _ in values["precip_prob"]),
            "precip_mm": _pos(row.get("precip_mm")),
            "temp_c": temp,
            "dewpoint_c": _num(row.get("dewpoint_c")),
            "density_alt_ft": density_altitude(temp, _num(row.get("pressure_hpa"))),
            "cape": _pos(row.get("cape")),
            "light": light,
            "verdict": verdict,
            "reasons": _public(reasons),
            "confidence": confidence,
        })
    return hours


def _window_summary(wind, gust):
    return "Wind to %d kt, gust %d kt" % (round(wind), round(gust))


def _windows(ctx, hours):
    lim = ctx.limits
    today = ctx.now.astimezone(ctx.tz).date()
    days = [today + timedelta(days=i) for i in range(WINDOW_DAYS)]
    runs = []
    previous = None
    for h in hours:
        t = _parse(h["t"])
        day = t.astimezone(ctx.tz).date()
        if t < ctx.now or h["verdict"] not in (GO, CAUTION) or day not in days:
            previous = None
            continue
        key = (day, h["verdict"])
        if previous is None or previous[0] != key or t - previous[1] != HOUR:
            runs.append((key, []))
        runs[-1][1].append((t, h))
        previous = (key, t)

    by_day = {}
    for (day, verdict), run in runs:
        margins, winds, gusts, scores = [], [], [], []
        for _, h in run:
            w = h["wind"]
            surface = _max([w["sfc"]["spd"], w["sfc"]["gust"]])
            aloft = _max([w["ft260"]["spd"], w["ft400"]["spd"]])
            margins.append(min(lim["wind_nogo_kt"] - surface, lim["aloft_nogo_kt"] - aloft))
            winds.append(_max([w["sfc"]["spd"], aloft]))
            gusts.append(w["sfc"]["gust"])
            scores.append(h["confidence"]["score"])
        by_day.setdefault(day, []).append({
            "date": day.isoformat(),
            "start": _iso(run[0][0]),
            "end": _iso(run[-1][0] + HOUR),
            "verdict": verdict,
            "margin_kt": round(min(margins), 1),
            "max_wind_kt": _r1(max(winds)),
            "max_gust_kt": _r1(max(gusts)),
            "confidence": _conf(min(scores)),
            "summary": _window_summary(max(winds), max(gusts)),
            "_hours": len(run),
        })

    out = []
    for day in sorted(by_day):
        ranked = sorted(by_day[day], key=lambda w: (
            w["verdict"] != GO, -w["margin_kt"], -w["confidence"]["score"], -w["_hours"], w["start"]))
        for rank, window in enumerate(ranked[:WINDOWS_PER_DAY], 1):
            window.pop("_hours")
            out.append(dict(window, rank=rank))
    return out


# ---------------------------------------------------------------- flights

_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _flight_window(ctx, flight):
    """(start, end) in UTC, or None. Ambiguous local times take the longer window."""
    try:
        day = datetime.strptime(flight.get("date") or "", "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    start = _TIME_RE.match(str(flight.get("startTime") or ""))
    end = _TIME_RE.match(str(flight.get("endTime") or ""))
    if not start or not end:
        return None
    start_local = day.replace(hour=int(start.group(1)), minute=int(start.group(2)))
    end_local = day.replace(hour=int(end.group(1)), minute=int(end.group(2)))
    if end_local == start_local:
        return None
    if end_local < start_local:
        if day.year >= 9999:
            return None
        end_local += timedelta(days=1)

    def both(local):
        return [local.replace(tzinfo=ctx.tz, fold=f).astimezone(UTC) for f in (0, 1)]

    try:
        return min(both(start_local)), max(both(end_local))
    except (OverflowError, ValueError):
        return None


def _flight_result(flight, status, verdict, reasons, summary, confidence=None, wind=None, gust=None, aloft=None):
    out = {k: flight.get(k) for k in
           ("id", "date", "startTime", "endTime", "drone", "mission", "pilot", "observer")}
    out.update({"status": status, "verdict": verdict, "reasons": _public(reasons), "summary": summary,
                "confidence": confidence, "max_wind_kt": _r1(wind), "max_gust_kt": _r1(gust),
                "max_aloft_kt": _r1(aloft)})
    return out


def _assess_flight(ctx, flight, now_reasons, clock_reason):
    window = _flight_window(ctx, flight)
    if window is None:
        reasons = [_reason("no_time", "unknown", "No valid date and start/end time", "schedule")]
        if clock_reason:
            reasons.insert(0, clock_reason)
        return _flight_result(flight, "SCHEDULED", UNKNOWN, reasons, reasons[0]["text"], _conf(0))
    start, end = window
    now = ctx.now
    if end <= now and not clock_reason:
        return _flight_result(flight, "ENDED", None, [], "Ended")
    status = "IN_PROGRESS" if start <= now < end and not clock_reason else "SCHEDULED"

    # The past part of a flight in progress is not evaluated.
    t = _floor_hour(max(start, now) if start <= now < end else start)
    first = t
    reasons, scores, winds, gusts, alofts = [], [], [], [], []
    in_range = True
    current = _floor_hour(now)
    horizon = current + OUTLOOK_HOURS * HOUR
    while t < end:
        if t not in ctx.model or not current <= t < horizon:
            in_range = False
        hour_reasons, values = _forecast_hour(ctx, t, True)
        reasons += hour_reasons
        sfc, ft260, second = _comparison(ctx, t, values)
        lead = (t - now).total_seconds() / 3600.0
        scores.append(_confidence(ctx, lead, sfc, ft260, second, GO)["score"])
        winds += [v for v, _ in values["sfc"]]
        gusts += [v for v, _ in values["gust"]]
        alofts += [v for v, _ in values["ft260"] + values["ft400"]]
        t += HOUR

    reasons += ctx.light_reasons(ctx.light_over(max(start, first), end))
    if start <= now + TFR_HORIZON:
        reasons += ctx.tfr_reasons()
    if start <= now + NEAR_TERM and end > now:
        _, station, values, _ = _assess_now(ctx, True)
        reasons += [r for r in now_reasons if r["code"] != "light"]
        winds += [v for v, _ in values["sfc"]]
        gusts += [v for v, _ in values["gust"]]
        alofts += [v for v, _ in values["ft260"] + values["ft400"]]

    if not in_range:
        # A missing hour is not a per-value problem; say it once.
        reasons = [r for r in reasons if r["code"] not in ("no_forecast", "kp_missing")]
        reasons.insert(0, _reason("beyond_forecast", "unknown", "Beyond forecast range", "openmeteo"))
    if clock_reason:
        reasons.insert(0, clock_reason)
    reasons = _merge(reasons)
    verdict = UNKNOWN if clock_reason else _level(reasons)
    confidence = _conf(min(scores)) if scores else _conf(0)
    if verdict == UNKNOWN or _source_stale(ctx, FORECAST_SOURCES):
        confidence = _conf(0)
    summary = reasons[0]["text"] if reasons else "Within limits"
    return _flight_result(flight, status, verdict, reasons, summary, confidence,
                          _max(winds), _max(gusts), _max(alofts))


# ---------------------------------------------------------------- agreement

def _agreement(ctx):
    current = _floor_hour(ctx.now)
    times = [current + i * HOUR for i in range(6)]
    rows = []

    def add(source, label, triples):
        sfc = _max(a for a, _, _ in triples)
        gust = _max(b for _, b, _ in triples)
        ft260 = _max(c for _, _, c in triples)
        if sfc is not None or ft260 is not None:
            rows.append({"source": source, "label": label, "sfc_kt": _r1(sfc), "gust_kt": _r1(gust),
                         "ft260_kt": _r1(ft260)})

    if "openmeteo" in ctx.src.fresh:
        winds = [_wind(ctx.model[t].get("wind")) for t in times if t in ctx.model]
        add("openmeteo", "Open-Meteo best match",
            [(w["sfc"]["spd"], w["sfc"]["gust"], w["ft260"]["spd"]) for w in winds])
    names = []
    for t in times:
        for name in _dict(_dict(ctx.models.get(t)).get("models")):
            if name not in names:
                names.append(name)
    for name in names:
        items = [_dict(_dict(_dict(ctx.models.get(t)).get("models")).get(name)) for t in times]
        add(name, _MODEL_LABELS.get(name, name),
            [(_pos(m.get("sfc_kt")), _pos(m.get("gust_kt")), _pos(m.get("ft260_kt"))) for m in items])
    nws = [_dict(ctx.nws.get(t)) for t in times]
    add("nws_grid", "NWS grid", [(_pos(n.get("wind_kt")), _pos(n.get("gust_kt")), None) for n in nws])

    stale = [SOURCE_LABELS[s] for s in ("openmeteo", "openmeteo_models", "nws_grid")
             if _dict(ctx.src.problem.get(s)).get("code") == "source_stale"]
    note = " (%s stale)" % ", ".join(stale) if stale else ""

    spreads = []
    for key, where in (("ft260_kt", "at 260 ft"), ("sfc_kt", "at surface")):
        values = [r[key] for r in rows if r[key] is not None]
        if len(values) > 1:
            spreads.append((max(values) - min(values), where))
    if not spreads or not ctx.clock_ok:
        return {"level": "UNAVAILABLE", "text": "No second source to compare" + note, "rows": rows}
    spread, where = max(spreads, key=lambda s: s[0])
    level = "GOOD" if spread <= 4 else "FAIR" if spread <= 8 else "POOR"
    return {"level": level, "text": "Models differ by up to %d kt %s%s" % (round(spread), where, note),
            "rows": rows}


# ---------------------------------------------------------------- entry

def assess(snapshot, flights, config, now, bias=None, clock_ok=True):
    """Return {verdict, now, outlook, windows, flights, agreement} (see V2_PLAN section 5)."""
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    now = now.astimezone(UTC)
    ctx = _Ctx(snapshot, config, now, bias, clock_ok)
    clock_reason = None if clock_ok else _reason(
        "clock", "unknown", "System clock is wrong: do not trust this screen", "clock")

    now_reasons, station, values, light = _assess_now(ctx, False)
    flight_now_reasons = _assess_now(ctx, True)[0]
    reasons = _merge(now_reasons + ([clock_reason] if clock_reason else []))
    if clock_reason:
        # The clock explains everything else, so it goes first.
        reasons = [clock_reason] + [r for r in reasons if r["code"] != "clock"]
    verdict = UNKNOWN if clock_reason else _level(reasons)
    hour = _floor_hour(now)
    sfc, ft260, second = _comparison(ctx, hour, values)
    confidence = _confidence(ctx, 0, sfc, ft260, second, verdict)
    if _source_stale(ctx, NOW_SOURCES):
        confidence = _conf(0)

    outlook = _outlook(ctx, now_reasons, clock_reason)
    ordered = sorted((f for f in flights or [] if isinstance(f, dict)),
                     key=lambda f: (str(f.get("date") or ""), str(f.get("startTime") or "")))
    return {
        "verdict": {"level": verdict, "label": LABELS[verdict], "reasons": _public(reasons),
                    "confidence": confidence, "assessed_at": _iso(now)},
        "now": _now_block(ctx, station, values, light),
        "outlook": outlook,
        "windows": [] if clock_reason else _windows(ctx, outlook),
        "flights": [_assess_flight(ctx, f, flight_now_reasons, clock_reason) for f in ordered],
        "agreement": _agreement(ctx),
    }
