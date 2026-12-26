"""Forecast verification: log what the model said, compare with METAR later.

The bias is informational only. It lowers confidence and is never used to
adjust a value or relax a limit.
"""

import json
import os
import threading
from datetime import timedelta

from assess import (HOUR, _dict, _dicts, _floor_hour, _iso, _num, _parse, _pos,
                    _station_time)

FILENAME = "verify.json"
LEADS_H = (3, 24)
KEEP_DAYS = 30
MIN_SAMPLES = 12

_lock = threading.Lock()


def _empty():
    return {"forecast": {}, "obs": {}}


def _load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            log = json.load(fh)
        if isinstance(log.get("forecast"), dict) and isinstance(log.get("obs"), dict):
            return log
    except FileNotFoundError:
        return _empty()
    except (OSError, ValueError, AttributeError):
        pass
    try:
        os.replace(path, path + ".corrupt")
    except OSError:
        pass
    return _empty()


def _save(path, log):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(log, fh, separators=(",", ":"), sort_keys=True)
    os.replace(tmp, path)


def _usable(snapshot, source):
    entry = _dict(_dict(snapshot).get(source))
    if entry.get("enabled") is not True or entry.get("stale") is not False:
        return {}
    return _dict(entry.get("data"))


def record(data_dir, snapshot, now):
    """Log the ~3 h and ~24 h forecasts and the current observation. Idempotent per hour."""
    path = os.path.join(data_dir, FILENAME)
    with _lock:
        log = _load(path)
        before = json.dumps(log, sort_keys=True)

        hours = {}
        for row in _dicts(_usable(snapshot, "openmeteo").get("hours")):
            t = _parse(row.get("t"))
            if t is not None:
                hours[_floor_hour(t)] = _dict(_dict(row.get("wind")).get("sfc"))
        for lead in LEADS_H:
            valid = _floor_hour(now) + lead * HOUR
            wind = _pos(_dict(hours.get(valid)).get("spd"))
            if wind is None:
                continue
            slot = log["forecast"].setdefault(_iso(valid), {})
            slot.setdefault(str(lead), {"wind": wind, "gust": _pos(hours[valid].get("gust"))})

        metar = _usable(snapshot, "metar")
        for station in _dicts(metar.get("stations")):
            if station.get("id") != metar.get("primary"):
                continue
            observed = _station_time(station, now)
            wind = _pos(station.get("wspd"))
            if observed is None or wind is None:
                continue
            # A report at :56 verifies the next whole hour.
            valid = _floor_hour(observed + timedelta(minutes=30))
            offset = abs((observed - valid).total_seconds())
            old = log["obs"].get(_iso(valid))
            if old is None or offset < old.get("offset", float("inf")):
                log["obs"][_iso(valid)] = {"wind": wind, "gust": _pos(station.get("wgst")),
                                           "offset": offset, "station": station.get("id")}

        cutoff = now - timedelta(days=KEEP_DAYS)
        for table in ("forecast", "obs"):
            log[table] = {k: v for k, v in log[table].items()
                          if _parse(k) is not None and _parse(k) >= cutoff}

        if json.dumps(log, sort_keys=True) != before:
            os.makedirs(data_dir, exist_ok=True)
            _save(path, log)


def _mean(values):
    return sum(values) / len(values)


def recent_bias(data_dir, now, days=14):
    """Forecast minus observed over the last `days`, or None with < 12 matched hours."""
    with _lock:
        log = _load(os.path.join(data_dir, FILENAME))
    cutoff = now - timedelta(days=days)
    winds, gusts = [], []
    for key, obs in log["obs"].items():
        valid = _parse(key)
        if valid is None or not cutoff <= valid <= now + HOUR:
            continue
        obs = _dict(obs)
        leads = [_dict(v) for v in _dict(log["forecast"].get(key)).values()]
        observed = _num(obs.get("wind"))
        forecast = [v["wind"] for v in leads if _num(v.get("wind")) is not None]
        if observed is None or not forecast:
            continue
        winds.append(_mean(forecast) - observed)
        # METAR only reports a gust when there is one, so compare just those hours.
        observed_gust = _num(obs.get("gust"))
        forecast_gust = [v["gust"] for v in leads if _num(v.get("gust")) is not None]
        if observed_gust is not None and forecast_gust:
            gusts.append(_mean(forecast_gust) - observed_gust)
    if len(winds) < MIN_SAMPLES:
        return None
    wind = round(_mean(winds), 1)
    if abs(wind) < 0.5:
        text = "Forecast matched observed wind (%d days)" % days
    else:
        text = "Forecast ran %d kt %s observed wind (%d days)" % (
            max(1, round(abs(wind))), "over" if wind > 0 else "under", days)
    return {"days": days, "samples": len(winds), "wind_kt": wind,
            "gust_kt": round(_mean(gusts), 1) if len(gusts) >= MIN_SAMPLES else None, "text": text}
