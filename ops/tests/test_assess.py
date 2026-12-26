import copy
import json
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import assess  # noqa: E402
import sources  # noqa: E402

UTC = timezone.utc
# 13:30 EST: daylight, civil dusk about 22:23Z.
NOW = datetime(2026, 12, 26, 18, 30, tzinfo=UTC)

LIMITS = {
    "wind_caution_kt": 15, "wind_nogo_kt": 20, "aloft_caution_kt": 15, "aloft_nogo_kt": 20,
    "flight_wind_caution_kt": 13, "flight_wind_nogo_kt": 18, "vis_caution_sm": 5, "vis_nogo_sm": 3,
    "ceiling_caution_ft": 1500, "ceiling_nogo_ft": 900, "precip_prob_caution": 30, "precip_prob_nogo": 70,
    "precip_caution_mm": 0.1, "precip_nogo_mm": 0.5, "cape_caution": 1000, "temp_caution_low_c": 0,
    "temp_caution_high_c": 35, "temp_nogo_low_c": -10, "temp_nogo_high_c": 40,
    "density_alt_caution_ft": 3000, "kp_caution": 5, "kp_nogo": 7, "pirep_max_alt_ft": 3000,
    "pirep_max_age_min": 90, "pirep_radius_nm": 50, "tfr_near_nm": 5, "allow_night": False,
}
CONFIG = {
    "site": {"name": "NALF Fentress", "lat": 36.701, "lon": -76.129, "timezone": "America/New_York"},
    "stations": ["KNFE", "KNTU", "KORF"], "limits": LIMITS,
}


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def fixture(name):
    with open(os.path.join(os.path.dirname(HERE), "fixtures", name), encoding="utf-8") as fh:
        return json.load(fh)


def station(sid="KNTU", now=NOW, age_min=34, **kw):
    base = {"id": sid, "observed_at": iso(now - timedelta(minutes=age_min)), "stale": age_min > 75,
            "wdir": 220, "vrb": False, "wspd": 6, "wgst": None, "vis_sm": 10.0, "ceiling_ft": None,
            "wx": None, "temp_c": 10.0, "dewpoint_c": -2.0, "altimeter_hpa": 1020.0}
    base.update(kw)
    return base


def model_hour(t, **kw):
    base = {"t": iso(t), "wind": {"sfc": {"spd": 6, "dir": 220, "vrb": False, "gust": 9},
                                  "ft260": {"spd": 8, "dir": 225, "vrb": False},
                                  "ft400": {"spd": 9, "dir": 225, "vrb": False},
                                  "ft590": {"spd": 10, "dir": None, "vrb": False}},
            "vis_sm": 10.0, "cloud_pct": 0, "cloud_low_pct": 0, "precip_prob": 0, "precip_mm": 0.0,
            "temp_c": 10.0, "dewpoint_c": -2.0, "pressure_hpa": 1020.0, "cape": 0}
    base.update(kw)
    return base


def entry(data, now=NOW, **kw):
    base = {"enabled": True, "ok": True, "stale": False, "fetched_at": iso(now), "data_time": iso(now),
            "error": None, "data": data}
    base.update(kw)
    return base


def snapshot(now=NOW, hours=96):
    start = now.replace(minute=0, second=0) - timedelta(hours=12)
    times = [start + timedelta(hours=i) for i in range(hours + 12)]
    taf = {"items": [{"station": "KNTU", "issued_at": iso(now - timedelta(hours=3)),
                      "valid_to": iso(now + timedelta(hours=20)), "stale": False,
                      "periods": [{"from": iso(now - timedelta(hours=3)), "to": iso(now + timedelta(hours=20)),
                                   "wind": {"sfc": {"spd": 6, "dir": 220, "vrb": False, "gust": None}},
                                   "vis_sm": 6.0, "ceiling_ft": None, "wx": None}]}]}
    kp0 = now.replace(hour=0, minute=0, second=0) - timedelta(days=1)
    data = {
        "metar": {"primary": "KNTU", "stations": [station(now=now)]},
        "taf": taf,
        "openmeteo": {"hours": [model_hour(t) for t in times]},
        "pirep": {"items": []}, "alerts": {"items": []}, "tfr": {"items": []}, "hazards": {"items": []},
        "kp": {"series": [{"t": iso(kp0 + timedelta(hours=3 * i)), "kp": 2.0, "observed": False}
                          for i in range(60)]},
    }
    return {k: entry(v, now) for k, v in data.items()}


def run(snap=None, flights=(), now=NOW, config=CONFIG, **kw):
    return assess.assess(snap if snap is not None else snapshot(now), list(flights), config, now, **kw)


def codes(reasons):
    return [r["code"] for r in reasons]


def set_model(snap, **kw):
    for row in snap["openmeteo"]["data"]["hours"]:
        for key, value in kw.items():
            if key in ("sfc", "ft260", "ft400", "ft590"):
                row["wind"][key]["spd"] = value
            elif key == "gust":
                row["wind"]["sfc"]["gust"] = value
            else:
                row[key] = value


def set_station(snap, **kw):
    snap["metar"]["data"]["stations"][0].update(kw)


def flight(day="2026-12-27", start="10:00", end="12:00", **kw):
    base = {"id": "f1", "date": day, "startTime": start, "endTime": end, "drone": "Astro",
            "mission": "Test", "pilot": "A", "observer": ""}
    base.update(kw)
    return base


class Baseline(unittest.TestCase):
    def test_all_good_is_go(self):
        out = run(flights=[flight()])
        self.assertEqual(out["verdict"]["level"], "GO", out["verdict"]["reasons"])
        self.assertEqual(out["verdict"]["label"], "WX GO")
        self.assertEqual(out["outlook"][0]["verdict"], "GO")
        self.assertEqual(out["flights"][0]["verdict"], "GO", out["flights"][0]["reasons"])
        self.assertEqual(out["flights"][0]["summary"], "Within limits")
        self.assertTrue(out["windows"])
        self.assertEqual(len(out["outlook"]), 72)
        self.assertEqual(out["outlook"][0]["t"], "2026-12-26T18:00:00Z")
        json.dumps(out)

    def test_result_keys(self):
        self.assertEqual(set(run()), {"verdict", "now", "outlook", "windows", "flights", "agreement"})

    def test_empty_snapshot_is_never_go(self):
        out = run({}, flights=[flight()])
        self.assertEqual(out["verdict"]["level"], "UNKNOWN")
        self.assertEqual(out["outlook"], [])
        self.assertEqual(out["windows"], [])
        self.assertEqual(out["flights"][0]["verdict"], "UNKNOWN")
        self.assertIsNone(out["now"]["wind"]["sfc"]["spd"])
        self.assertEqual(out["verdict"]["confidence"]["score"], 0)

    def test_input_not_mutated(self):
        snap = snapshot()
        before = copy.deepcopy(snap)
        run(snap, flights=[flight()])
        self.assertEqual(snap, before)


class FailClosed(unittest.TestCase):
    def test_each_required_source(self):
        for sid in assess.NOW_SOURCES:
            for change in ({"enabled": False}, {"stale": True}, {"data": None}, {"fetched_at": None},
                           {"fetched_at": iso(NOW - timedelta(days=9))},
                           {"data_time": iso(NOW - timedelta(days=9))}, {"data": {"oops": 1}}):
                with self.subTest(sid=sid, change=change):
                    snap = snapshot()
                    snap[sid].update(change)
                    out = run(snap, flights=[flight()])
                    self.assertEqual(out["verdict"]["level"], "UNKNOWN")
                    self.assertEqual(out["verdict"]["confidence"]["score"], 0)
                    if sid in assess.FORECAST_SOURCES:
                        self.assertNotIn("GO", [h["verdict"] for h in out["outlook"]])
                        self.assertEqual(out["windows"], [])
                        self.assertEqual(out["flights"][0]["verdict"], "UNKNOWN")

    def test_each_required_source_absent(self):
        for sid in assess.NOW_SOURCES:
            with self.subTest(sid=sid):
                snap = snapshot()
                del snap[sid]
                self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")

    def test_failed_refresh_with_fresh_data_is_usable(self):
        snap = snapshot()
        snap["alerts"].update(ok=False, error="HTTP 503")
        self.assertEqual(run(snap)["verdict"]["level"], "GO")

    def test_nogo_outranks_unknown(self):
        snap = snapshot()
        set_station(snap, wspd=30)
        snap["tfr"]["stale"] = True
        out = run(snap)["verdict"]
        self.assertEqual(out["level"], "NOGO")
        self.assertEqual(out["reasons"][0]["severity"], "nogo")
        self.assertIn("unknown", [r["severity"] for r in out["reasons"]])

    def test_unknown_outranks_caution(self):
        snap = snapshot()
        set_station(snap, wspd=16)
        snap["tfr"]["stale"] = True
        self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")

    def test_missing_required_model_values(self):
        for key in ("sfc", "gust", "ft260", "ft400", "temp_c", "precip_mm"):
            with self.subTest(key=key):
                snap = snapshot()
                set_model(snap, **{key: None})
                if key == "temp_c":
                    set_station(snap, temp_c=None)
                out = run(snap)
                self.assertEqual(out["verdict"]["level"], "UNKNOWN")
                self.assertEqual(out["outlook"][3]["verdict"], "UNKNOWN")

    def test_missing_visibility(self):
        snap = snapshot()
        set_model(snap, vis_sm=None)
        out = run(snap)
        self.assertEqual(out["verdict"]["level"], "GO")     # METAR has it
        self.assertEqual(out["outlook"][2]["verdict"], "UNKNOWN")

    def test_bad_types_are_missing(self):
        for bad in ("5", float("nan"), -1, True):
            with self.subTest(bad=bad):
                snap = snapshot()
                set_model(snap, ft400=bad)
                self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")

    def test_observation_missing_wind_or_vis(self):
        for key in ("wspd", "vis_sm"):
            with self.subTest(key=key):
                snap = snapshot()
                set_station(snap, **{key: None})
                out = run(snap)
                self.assertEqual(out["verdict"]["level"], "UNKNOWN")
                self.assertIn("no_observation", codes(out["verdict"]["reasons"]))

    def test_station_age_boundary(self):
        for age, expected in ((75, "GO"), (76, "UNKNOWN")):
            snap = snapshot()
            snap["metar"]["data"]["stations"] = [station(age_min=age, stale=False)]
            self.assertEqual(run(snap)["verdict"]["level"], expected, age)

    def test_nine_day_old_primary_falls_back(self):
        snap = snapshot()
        old = station("KNFE", age_min=9 * 24 * 60, wspd=0)
        snap["metar"]["data"] = {"primary": "KNFE", "stations": [old, station("KNTU")]}
        out = run(snap)
        self.assertEqual(out["now"]["station"], "KNTU")
        self.assertEqual(out["verdict"]["level"], "GO")
        snap["metar"]["data"]["stations"] = [old]
        out = run(snap)
        self.assertEqual(out["verdict"]["level"], "UNKNOWN")
        self.assertIsNone(out["now"]["station"])

    def test_future_data_is_not_trusted(self):
        snap = snapshot()
        set_station(snap, observed_at=iso(NOW + timedelta(minutes=11)))
        self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")
        snap = snapshot()
        snap["alerts"]["fetched_at"] = iso(NOW + timedelta(minutes=11))
        self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")

    def test_clock_bad(self):
        snap = snapshot()
        set_station(snap, wspd=30)
        out = run(snap, flights=[flight(), flight("2026-12-25")], clock_ok=False)
        self.assertEqual(out["verdict"]["level"], "UNKNOWN")
        self.assertEqual(out["verdict"]["reasons"][0]["code"], "clock")
        self.assertEqual({h["verdict"] for h in out["outlook"]}, {"UNKNOWN"})
        self.assertEqual(out["windows"], [])
        self.assertEqual({f["verdict"] for f in out["flights"]}, {"UNKNOWN"})

    def test_stale_taf_items(self):
        for change in ({"valid_to": iso(NOW)}, {"issued_at": iso(NOW - timedelta(hours=9, minutes=1))},
                       {"stale": True}):
            snap = snapshot()
            snap["taf"]["data"]["items"][0].update(change)
            out = run(snap)["verdict"]
            self.assertEqual(out["level"], "UNKNOWN", change)
            self.assertIn("no_taf", codes(out["reasons"]))

    def test_kp_not_covering(self):
        snap = snapshot()
        snap["kp"]["data"]["series"] = [{"t": iso(NOW - timedelta(hours=1)), "kp": 1}]
        out = run(snap)
        self.assertEqual(out["verdict"]["level"], "GO")
        self.assertEqual(out["outlook"][22]["verdict"], "UNKNOWN")     # daylight tomorrow
        snap["kp"]["data"]["series"] = []
        self.assertEqual(run(snap)["verdict"]["level"], "UNKNOWN")

    def test_openmeteo_disabled_has_no_winds_aloft(self):
        snap = snapshot()
        snap["openmeteo"]["enabled"] = False
        out = run(snap)
        self.assertEqual(out["verdict"]["level"], "UNKNOWN")
        self.assertIsNone(out["now"]["wind"]["ft400"]["spd"])
        self.assertEqual(out["outlook"], [])

    def test_missing_limit_raises(self):
        config = copy.deepcopy(CONFIG)
        del config["limits"]["wind_nogo_kt"]
        with self.assertRaises(KeyError):
            run(config=config)


class Thresholds(unittest.TestCase):
    def verdict(self, station_kw=None, **model_kw):
        snap = snapshot()
        set_model(snap, **model_kw)
        set_station(snap, **(station_kw or {}))
        if "temp_c" in model_kw:
            set_station(snap, temp_c=model_kw["temp_c"], dewpoint_c=model_kw["temp_c"] - 10)
            set_model(snap, dewpoint_c=model_kw["temp_c"] - 10, pressure_hpa=1020.0)
        return run(snap)["verdict"]["level"]

    def check(self, key, cases):
        for value, expected in cases:
            with self.subTest(key=key, value=value):
                self.assertEqual(self.verdict(**{key: value}), expected)

    def test_wind_levels(self):
        for key in ("sfc", "gust", "ft260", "ft400"):
            self.check(key, [(14.9, "GO"), (15, "CAUTION"), (19.9, "CAUTION"), (20, "NOGO")])

    def test_590_not_counted(self):
        self.assertEqual(self.verdict(ft590=50), "GO")

    def test_metar_gust(self):
        self.assertEqual(self.verdict({"wgst": 20}), "NOGO")

    def test_visibility(self):
        self.check("vis_sm", [(5, "GO"), (4.9, "CAUTION"), (3, "CAUTION"), (2.9, "NOGO"), (0, "NOGO")])

    def test_ceiling(self):
        for value, expected in [(1500, "GO"), (1499, "CAUTION"), (900, "CAUTION"), (899, "NOGO"), (0, "NOGO")]:
            self.assertEqual(self.verdict({"ceiling_ft": value}), expected, value)

    def test_precip(self):
        self.check("precip_prob", [(29, "GO"), (30, "CAUTION"), (69, "CAUTION"), (70, "NOGO")])
        self.check("precip_mm", [(0.09, "GO"), (0.1, "CAUTION"), (0.49, "CAUTION"), (0.5, "NOGO")])

    def test_temperature(self):
        self.check("temp_c", [(35, "GO"), (35.1, "CAUTION"), (40, "CAUTION"), (40.1, "NOGO"),
                              (0.1, "GO"), (-0.1, "CAUTION"), (-10, "CAUTION"), (-10.1, "NOGO")])

    def test_icing(self):
        snap = snapshot()
        set_station(snap, temp_c=2.0, dewpoint_c=0.0)
        self.assertIn("icing", codes(run(snap)["verdict"]["reasons"]))
        set_station(snap, temp_c=2.1, dewpoint_c=2.0)
        self.assertNotIn("icing", codes(run(snap)["verdict"]["reasons"]))

    def test_density_altitude(self):
        out = []
        for altimeter in (1013.25, 900.0):
            snap = snapshot()
            set_station(snap, temp_c=30.0, altimeter_hpa=altimeter)
            set_model(snap, temp_c=30.0, pressure_hpa=altimeter)
            out.append(run(snap)["verdict"]["reasons"])
        self.assertNotIn("density_alt", codes(out[0]))
        self.assertIn("density_alt", codes(out[1]))

    def test_cape(self):
        self.assertEqual(self.verdict(cape=1500, precip_prob=29), "GO")
        snap = snapshot()
        set_model(snap, cape=1000, precip_prob=30)
        self.assertIn("cape", codes(run(snap)["verdict"]["reasons"]))

    def test_low_cloud(self):
        self.assertEqual(self.verdict(cloud_low_pct=49), "GO")
        self.assertEqual(self.verdict(cloud_low_pct=50), "CAUTION")
        self.assertEqual(self.verdict({"ceiling_ft": 4000}, cloud_low_pct=90), "GO")

    def test_kp(self):
        for kp, expected in [(4.9, "GO"), (5, "CAUTION"), (6.9, "CAUTION"), (7, "NOGO")]:
            snap = snapshot()
            for row in snap["kp"]["data"]["series"]:
                row["kp"] = kp
            self.assertEqual(run(snap)["verdict"]["level"], expected, kp)

    def test_metar_and_taf_weather(self):
        cases = [("BR", "CAUTION"), ("HZ", "CAUTION"), ("-RA", "NOGO"), ("-SN", "NOGO"), ("DZ", "NOGO"),
                 ("FZFG", "NOGO"), ("FG", "NOGO"), ("VCTS", "NOGO"), ("+TSRA BR", "NOGO"),
                 ("VCSH", "NOGO"), ("NSW", "GO"), ("RERA", "GO")]
        for wx, expected in cases:
            self.assertEqual(self.verdict({"wx": wx}), expected, wx)
            snap = snapshot()
            snap["taf"]["data"]["items"][0]["periods"][0]["wx"] = wx
            self.assertEqual(run(snap)["verdict"]["level"], expected, "taf " + wx)

    def test_nws_wording(self):
        for phrase, expected in [("chance thunderstorms", "CAUTION"), ("slight chance thunderstorms", "CAUTION"),
                                 ("thunderstorms", "NOGO"), ("likely thunderstorms", "NOGO"),
                                 ("chance rain", "NOGO"), ("patchy fog", "NOGO"), ("haze", "CAUTION")]:
            snap = snapshot()
            snap["nws_grid"] = entry({"hours": [{"t": "2026-12-26T18:00:00Z", "wx": [phrase]}]})
            self.assertEqual(run(snap)["verdict"]["level"], expected, phrase)

    def test_worst_source_wins_unless_stale(self):
        snap = snapshot()
        snap["nws_grid"] = entry({"hours": [{"t": "2026-12-26T20:00:00Z", "wind_kt": 25, "gust_kt": 30}]})
        hour = run(snap)["outlook"][2]
        self.assertEqual(hour["verdict"], "NOGO")
        self.assertEqual(hour["wind"]["sfc"]["spd"], 25)
        self.assertEqual(hour["reasons"][0]["source"], "nws_grid")
        snap["nws_grid"]["stale"] = True
        self.assertEqual(run(snap)["outlook"][2]["verdict"], "GO")

    def test_variable_wind(self):
        snap = snapshot()
        set_station(snap, vrb=True, wdir=None, wspd=16)
        out = run(snap)
        self.assertEqual(out["verdict"]["level"], "CAUTION")
        self.assertTrue(out["now"]["wind"]["sfc"]["vrb"])
        self.assertIsNone(out["now"]["wind"]["sfc"]["dir"])

    def test_gust_source(self):
        snap = snapshot()
        self.assertEqual(run(snap)["now"]["gust_source"], "openmeteo")
        set_station(snap, wgst=14)
        now = run(snap)["now"]
        self.assertEqual((now["gust_source"], now["wind"]["sfc"]["gust"]), ("metar", 14))


class Hazards(unittest.TestCase):
    def with_item(self, sid, item):
        snap = snapshot()
        snap[sid]["data"]["items"] = [item]
        return run(snap, flights=[flight()])

    def test_pirep_filters(self):
        base = {"t": iso(NOW - timedelta(minutes=90)), "alt_ft_msl": 3000, "wspd": 22, "distance_nm": 50,
                "turb": None, "raw": "UA"}
        self.assertEqual(self.with_item("pirep", base)["verdict"]["level"], "NOGO")
        for change in ({"alt_ft_msl": 3100}, {"distance_nm": 51}, {"t": iso(NOW - timedelta(minutes=91))}):
            self.assertEqual(self.with_item("pirep", dict(base, **change))["verdict"]["level"], "GO", change)
        self.assertEqual(self.with_item("pirep", dict(base, alt_ft_msl=None))["verdict"]["level"], "NOGO")
        for turb, expected in (("MOD", "CAUTION"), ("SEV", "NOGO"), ("LGT", "GO"), ("NEG", "GO")):
            item = dict(base, wspd=None, turb=turb)
            self.assertEqual(self.with_item("pirep", item)["verdict"]["level"], expected, turb)

    def test_hazards(self):
        base = {"valid_from": iso(NOW - timedelta(hours=1)), "valid_to": iso(NOW + timedelta(hours=1))}
        for kind, name, expected in (("sigmet", "CONVECTIVE", "NOGO"), ("airmet", "LLWS", "CAUTION"),
                                     ("airmet", "TURB-LO", "CAUTION"), ("airmet", "ICE", "CAUTION"),
                                     ("airmet", "M_FZLVL", "GO")):
            out = self.with_item("hazards", dict(base, kind=kind, hazard=name))
            self.assertEqual(out["verdict"]["level"], expected, name)
        self.assertEqual(out["flights"][0]["verdict"], "GO")    # expired before tomorrow

    def test_alerts(self):
        base = {"onset": iso(NOW - timedelta(hours=1)), "ends": iso(NOW + timedelta(hours=1))}
        for event, expected in (("Tornado Watch", "NOGO"), ("High Wind Warning", "NOGO"),
                                ("Flood Watch", "CAUTION"), ("Severe Thunderstorm Watch", "CAUTION")):
            out = self.with_item("alerts", dict(base, event=event))
            self.assertEqual(out["verdict"]["level"], expected, event)
        out = self.with_item("alerts", {"event": "Blizzard Warning", "onset": "2026-12-27T15:00:00Z",
                                        "ends": None, "expires": "2026-12-27T16:00:00Z"})
        self.assertEqual(out["verdict"]["level"], "GO")
        self.assertEqual(out["flights"][0]["verdict"], "NOGO")

    def test_tfr(self):
        manual = {"id": "6/1", "type": "SECURITY", "state": "VA", "distance_nm": None, "manual_check": True}
        out = self.with_item("tfr", manual)
        self.assertEqual(out["verdict"]["level"], "CAUTION")
        self.assertEqual(out["flights"][0]["verdict"], "CAUTION")      # 10:00 local, within 24 h
        self.assertEqual(out["outlook"][24]["verdict"], "CAUTION")
        self.assertNotIn("tfr_manual", codes(out["outlook"][25]["reasons"]))
        self.assertEqual(self.with_item("tfr", dict(manual, type="UAS PUBLIC GATHERING"))["verdict"]["level"], "GO")
        near = {"id": "6/2", "type": "VIP", "manual_check": False, "contains_site": False}
        for distance, expected in ((5, "CAUTION"), (5.1, "GO")):
            self.assertEqual(self.with_item("tfr", dict(near, distance_nm=distance))["verdict"]["level"], expected)
        acked = dict(CONFIG, limits=dict(CONFIG["limits"], tfr_acknowledged=["6/1", "6/2"]))
        for item, expected in ((manual, "GO"), (dict(manual, id="6/9"), "CAUTION"),
                               (dict(near, distance_nm=5), "CAUTION")):
            snap = snapshot(NOW)
            snap["tfr"]["data"]["items"] = [item]
            self.assertEqual(run(snap, config=acked)["verdict"]["level"], expected)


class ReviewRegressions(unittest.TestCase):
    def two_stations(self, primary, other):
        snap = snapshot()
        snap["metar"]["data"] = {"primary": "KNFE", "stations": [
            station("KNFE", **primary), station("KNTU", **other)]}
        return snap

    def test_incomplete_primary_still_counts(self):
        snap = self.two_stations({"vis_sm": None, "wx": "+TSRA FG", "wspd": 30, "wgst": 40}, {"wspd": 0})
        out = run(snap, flights=[flight("2026-12-26", "13:00", "15:00")])
        self.assertEqual(out["now"]["station"], "KNTU")
        self.assertEqual(out["verdict"]["level"], "NOGO")
        self.assertIn("thunder", codes(out["verdict"]["reasons"]))
        self.assertEqual(out["flights"][0]["verdict"], "NOGO")

    def test_obscured_sky_from_the_parser_is_nogo(self):
        report = {"icaoId": "KNFE", "obsTime": int((NOW - timedelta(minutes=20)).timestamp()), "wspd": 3,
                  "visib": "10+", "temp": 10, "dewp": -2, "altim": 1020,
                  "clouds": [{"cover": "OVC", "base": None}]}
        parsed = dict(sources.parse_metar([report])["KNFE"], stale=False)
        snap = snapshot()
        snap["metar"]["data"] = {"primary": "KNFE", "stations": [parsed, station("KNTU")]}
        out = run(snap)["verdict"]
        self.assertEqual(out["level"], "NOGO")
        self.assertIn("ceiling", codes(out["reasons"]))

    def test_nearby_station_thunder_or_wind_is_caution(self):
        for other in ({"wx": "VCTS"}, {"wspd": 28}, {"wgst": 20}):
            out = run(self.two_stations({"wspd": 0}, other))["verdict"]
            self.assertEqual(out["level"], "CAUTION", other)
        self.assertEqual(run(self.two_stations({"wspd": 0}, {"wspd": 19}))["verdict"]["level"], "GO")

    def test_tropical_and_flood_alerts_are_nogo(self):
        for event in ("Hurricane Warning", "Hurricane Watch", "Tropical Storm Warning", "Extreme Wind Warning",
                      "Flash Flood Warning", "Snow Squall Warning", "Dust Storm Warning"):
            snap = snapshot()
            snap["alerts"]["data"]["items"] = [{"event": event, "onset": iso(NOW - timedelta(hours=1)),
                                               "ends": iso(NOW + timedelta(hours=1))}]
            self.assertEqual(run(snap)["verdict"]["level"], "NOGO", event)

    def test_hazard_base_and_surface_wind(self):
        cases = (("airmet", "ICE", 18000, "GO"), ("airmet", "TURB-HI", 18000, "GO"), ("airmet", "ICE", None, "CAUTION"),
                 ("airmet", "TURB-LO", 0, "CAUTION"), ("airmet", "ICE", 3000, "CAUTION"),
                 ("airmet", "SFC_WND", None, "CAUTION"), ("sigmet", "CONVECTIVE", 18000, "NOGO"))
        for kind, hazard, base, expected in cases:
            snap = snapshot()
            snap["hazards"]["data"]["items"] = [{"kind": kind, "hazard": hazard, "base_ft": base,
                                                "valid_from": iso(NOW - timedelta(hours=1)),
                                                "valid_to": iso(NOW + timedelta(hours=1))}]
            self.assertEqual(run(snap)["verdict"]["level"], expected, (hazard, base))

    def test_out_of_state_unmapped_tfr_is_advisory(self):
        for state, expected in (("DC", "GO"), ("MD", "GO"), ("VA", "CAUTION"), ("NC", "CAUTION"), (None, "CAUTION")):
            snap = snapshot()
            snap["tfr"]["data"]["items"] = [{"id": "5/7224", "type": "SECURITY", "state": state,
                                            "distance_nm": None, "manual_check": True}]
            self.assertEqual(run(snap)["verdict"]["level"], expected, state)

    def test_rain_at_a_known_hour_hits_the_flight_in_that_hour(self):
        now = datetime(2026, 12, 26, 13, 30, tzinfo=UTC)
        first = datetime(2026, 12, 26, 0, 0, tzinfo=UTC)
        count = 120
        stamps = [(first + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(count)]
        hourly = {"time": stamps}
        for name, value in (("wind_speed_10m", 6), ("wind_speed_80m", 8), ("wind_speed_120m", 9),
                            ("wind_speed_180m", 10), ("wind_direction_10m", 220), ("wind_direction_80m", 220),
                            ("wind_direction_120m", 220), ("wind_direction_180m", 220), ("wind_gusts_10m", 9),
                            ("temperature_2m", 10), ("dew_point_2m", -2), ("precipitation_probability", 0),
                            ("precipitation", 0), ("cloud_cover", 0), ("cloud_cover_low", 0),
                            ("visibility", 20000), ("surface_pressure", 1020), ("cape", 0)):
            hourly[name] = [value] * count
        wet = stamps.index("2026-12-26T16:00")          # covers 15Z to 16Z, 10:00 to 11:00 EST
        hourly["precipitation"][wet] = 3.0
        hourly["precipitation_probability"][wet] = 95
        hourly["wind_gusts_10m"][wet] = 35
        snap = snapshot(now)
        snap["openmeteo"]["data"] = sources.parse_openmeteo({"hourly": hourly})
        out = run(snap, [flight("2026-12-26", "10:00", "11:00")], now)
        self.assertEqual(out["flights"][0]["verdict"], "NOGO")
        self.assertEqual(out["flights"][0]["max_gust_kt"], 35)
        hours = {h["t"]: h["verdict"] for h in out["outlook"]}
        self.assertEqual((hours["2026-12-26T15:00:00Z"], hours["2026-12-26T16:00:00Z"]), ("NOGO", "GO"))


class TimeAndSun(unittest.TestCase):
    def test_eastern_fallback_dst(self):
        tz = assess.USEastern()
        cases = [(datetime(2027, 3, 14, 6, 59, tzinfo=UTC), 1, -5), (datetime(2027, 3, 14, 7, 0, tzinfo=UTC), 3, -4),
                 (datetime(2027, 11, 7, 5, 30, tzinfo=UTC), 1, -4), (datetime(2027, 11, 7, 6, 30, tzinfo=UTC), 1, -5),
                 (datetime(2027, 11, 7, 7, 0, tzinfo=UTC), 2, -5), (datetime(2026, 12, 26, 5, 0, tzinfo=UTC), 0, -5)]
        for utc, hour, offset in cases:
            local = utc.astimezone(tz)
            self.assertEqual((local.hour, local.utcoffset()), (hour, timedelta(hours=offset)), utc)
            self.assertEqual(local.astimezone(UTC), utc)

    def test_local_tz_offsets(self):
        tz = assess.local_tz("America/New_York")
        self.assertEqual(datetime(2026, 12, 27, 10, tzinfo=tz).astimezone(UTC).hour, 15)
        self.assertEqual(datetime(2027, 7, 1, 10, tzinfo=tz).astimezone(UTC).hour, 14)

    def test_sun_times(self):
        sun = assess.sun_times(date(2026, 12, 26), 36.701, -76.129)
        expected = {"civil_dawn": (11, 46), "sunrise": (12, 15), "sunset": (21, 54), "civil_dusk": (22, 23)}
        for key, (h, m) in expected.items():
            want = datetime(2026, 12, 26, h, m, tzinfo=UTC)
            self.assertLess(abs((sun[key] - want).total_seconds()), 180, key)
        summer = assess.sun_times(date(2027, 6, 21), 36.701, -76.129)
        self.assertEqual(summer["civil_dusk"].date(), date(2027, 6, 22))

    def light_now(self, now):
        return run(snapshot(now), now=now)["verdict"]

    def test_light(self):
        sun = assess.sun_times(date(2026, 12, 26), 36.701, -76.129)
        second = timedelta(seconds=1)
        self.assertEqual(self.light_now(sun["sunset"] - second)["level"], "GO")
        self.assertEqual(self.light_now(sun["sunset"])["level"], "CAUTION")
        self.assertEqual(self.light_now(sun["civil_dusk"])["level"], "NOGO")
        config = copy.deepcopy(CONFIG)
        config["limits"]["allow_night"] = True
        now = sun["civil_dusk"]
        self.assertEqual(run(snapshot(now), now=now, config=config)["verdict"]["level"], "GO")

    def test_hour_takes_darkest_light(self):
        hours = {h["t"]: h for h in run()["outlook"]}
        self.assertEqual(hours["2026-12-26T21:00:00Z"]["light"], "civil")
        self.assertEqual(hours["2026-12-26T22:00:00Z"]["light"], "night")

    def test_flight_dates_do_not_shift(self):
        snap = snapshot()
        snap["openmeteo"]["data"]["hours"][12 + 21]["wind"]["sfc"]["spd"] = 25   # 27th 15Z = 10:00 EST
        out = run(snap, flights=[flight("2026-12-27", "10:00", "11:00")])["flights"][0]
        self.assertEqual((out["date"], out["verdict"]), ("2026-12-27", "NOGO"))

    def test_flight_across_dst_and_ambiguous_time(self):
        now = datetime(2027, 11, 6, 16, 0, tzinfo=UTC)
        snap = snapshot(now)
        for row in snap["openmeteo"]["data"]["hours"]:
            if row["t"] == "2027-11-07T06:00:00Z":      # the second 01:00 local
                row["wind"]["ft400"]["spd"] = 25
        config = copy.deepcopy(CONFIG)
        config["limits"]["allow_night"] = True
        out = run(snap, [flight("2027-11-07", "00:30", "01:30")], now, config)["flights"][0]
        self.assertEqual(out["verdict"], "NOGO")


class Flights(unittest.TestCase):
    def one(self, f, snap=None):
        return run(snap, flights=[f])["flights"][0]

    def test_statuses(self):
        ended = self.one(flight("2026-12-26", "09:00", "11:00"))
        self.assertEqual((ended["status"], ended["verdict"], ended["summary"]), ("ENDED", None, "Ended"))
        active = self.one(flight("2026-12-26", "12:00", "15:00"))
        self.assertEqual((active["status"], active["verdict"]), ("IN_PROGRESS", "GO"), active["reasons"])

    def test_flight_limits(self):
        for speed, expected in ((12.9, "GO"), (13, "CAUTION"), (17.9, "CAUTION"), (18, "NOGO")):
            snap = snapshot()
            set_model(snap, sfc=speed)
            out = self.one(flight(), snap)
            self.assertEqual(out["verdict"], expected, speed)
            self.assertEqual(out["max_wind_kt"], speed)
        snap = snapshot()
        set_model(snap, gust=14)
        self.assertEqual(self.one(flight(), snap)["verdict"], "GO")

    def test_unknown_cases(self):
        for f in (flight("2027-01-08"), flight(start=""), flight(end=None), flight(day="bad"),
                  flight(start="10:00", end="10:00"), flight("9999-12-31", "23:00", "01:00"),
                  flight("2026-12-29", "13:00", "15:00")):
            out = self.one(f)
            self.assertEqual(out["verdict"], "UNKNOWN", f)
            self.assertEqual(out["confidence"]["score"], 0)
        self.assertEqual(self.one(flight("2027-01-08"))["summary"], "Beyond forecast range")

    def test_gap_in_forecast(self):
        snap = snapshot()
        rows = snap["openmeteo"]["data"]["hours"]
        snap["openmeteo"]["data"]["hours"] = [r for r in rows if r["t"] != "2026-12-27T16:00:00Z"]
        self.assertEqual(self.one(flight(), snap)["verdict"], "UNKNOWN")

    def test_midnight_crossing(self):
        config = copy.deepcopy(CONFIG)
        config["limits"]["allow_night"] = True
        snap = snapshot()
        for row in snap["openmeteo"]["data"]["hours"]:
            if row["t"] == "2026-12-28T05:00:00Z":
                row["wind"]["ft260"]["spd"] = 22
        out = run(snap, [flight("2026-12-27", "23:00", "01:00")], config=config)["flights"][0]
        self.assertEqual((out["verdict"], out["max_aloft_kt"]), ("NOGO", 22))

    def test_now_reasons_only_when_near(self):
        snap = snapshot()
        set_station(snap, wspd=30)
        self.assertEqual(self.one(flight("2026-12-26", "15:00", "16:00"), snap)["verdict"], "NOGO")
        self.assertEqual(self.one(flight("2026-12-26", "16:00", "16:30"), snap)["verdict"], "GO")
        snap = snapshot()
        snap["metar"]["stale"] = True
        self.assertEqual(self.one(flight("2026-12-26", "15:00", "16:00"), snap)["verdict"], "UNKNOWN")
        self.assertEqual(self.one(flight(), snap)["verdict"], "GO")

    def test_current_hour_matches_bad_observation(self):
        snap = snapshot()
        set_station(snap, wspd=30)
        hours = run(snap)["outlook"]
        self.assertEqual([h["verdict"] for h in hours[:3]], ["NOGO", "NOGO", "NOGO"])
        self.assertNotIn("wind_sfc", codes(hours[3]["reasons"]))       # more than 2 h ahead


class WindowsAndConfidence(unittest.TestCase):
    def test_windows_split_rank_and_stay_in_one_day(self):
        snap = snapshot()
        for row in snap["openmeteo"]["data"]["hours"]:
            if row["t"] in ("2026-12-27T15:00:00Z", "2026-12-27T16:00:00Z"):
                row["wind"]["sfc"]["spd"] = 16
        windows = run(snap)["windows"]
        self.assertEqual(sorted({w["date"] for w in windows}), ["2026-12-26", "2026-12-27", "2026-12-28"])
        day = [w for w in windows if w["date"] == "2026-12-27"]
        self.assertEqual([w["rank"] for w in day], list(range(1, len(day) + 1)))
        self.assertLessEqual(len(day), 3)
        self.assertEqual(day[0]["verdict"], "GO")
        self.assertIn("CAUTION", [w["verdict"] for w in day])
        first = [w for w in windows if w["date"] == "2026-12-26"][0]
        self.assertEqual(first["start"], "2026-12-26T19:00:00Z")        # current hour excluded
        for w in windows:
            self.assertLess(w["start"], w["end"])
            self.assertNotIn(w["verdict"], ("UNKNOWN", "NOGO"))
        self.assertEqual(day[0]["margin_kt"], 11)
        self.assertEqual(day[0]["summary"], "Wind to 9 kt, gust 9 kt")

    def test_confidence(self):
        out = run()
        self.assertEqual(out["verdict"]["confidence"], {"score": 100, "level": "HIGH"})
        self.assertEqual(out["outlook"][10]["confidence"]["score"], round(100 - 0.6 * 9.5))

    def test_confidence_spread_second_source_and_bias(self):
        for speed, score in ((10, 100), (10.1, 85), (14, 85), (14.1, 70)):
            snap = snapshot()
            snap["openmeteo_models"] = entry({"hours": [{"t": "2026-12-26T18:00:00Z",
                                                         "models": {"gfs_hrrr": {"sfc_kt": speed}}}]})
            self.assertEqual(run(snap)["verdict"]["confidence"]["score"], score, speed)
        self.assertEqual(run(bias={"wind_kt": -3.1})["verdict"]["confidence"]["score"], 90)
        self.assertEqual(run(bias={"wind_kt": 3})["verdict"]["confidence"]["score"], 100)
        # An hour past the TAF has no second source.
        self.assertEqual(run()["outlook"][30]["confidence"]["score"], round(100 - 0.6 * 29.5) - 20)

    def test_bias_never_changes_values_or_verdicts(self):
        a, b = run(), run(bias={"wind_kt": -10, "gust_kt": -10})
        self.assertEqual([h["verdict"] for h in a["outlook"]], [h["verdict"] for h in b["outlook"]])
        self.assertEqual([h["wind"] for h in a["outlook"]], [h["wind"] for h in b["outlook"]])

    def test_agreement(self):
        self.assertEqual(run()["agreement"]["level"], "UNAVAILABLE")
        for speed, level in ((10, "GOOD"), (10.1, "FAIR"), (14, "FAIR"), (14.1, "POOR")):
            snap = snapshot()
            snap["openmeteo_models"] = entry({"hours": [{"t": "2026-12-26T19:00:00Z",
                                                         "models": {"gfs_hrrr": {"sfc_kt": speed}}}]})
            out = run(snap)["agreement"]
            self.assertEqual(out["level"], level, speed)
            self.assertEqual([r["source"] for r in out["rows"]], ["openmeteo", "gfs_hrrr"])


class Fixtures(unittest.TestCase):
    """Shapes and values taken from the captured API responses."""

    def test_captured_weather(self):
        stations = []
        for m in fixture("metar.json"):
            observed = datetime.fromtimestamp(m["obsTime"], UTC)
            stations.append(station(m["icaoId"], observed_at=iso(observed),
                                    stale=NOW - observed > timedelta(minutes=75), wdir=m["wdir"],
                                    wspd=m["wspd"], temp_c=m["temp"], dewpoint_c=m["dewp"],
                                    altimeter_hpa=m["altim"]))
        hourly = fixture("openmeteo.json")["hourly"]
        hours = []
        for i, stamp in enumerate(hourly["time"]):
            t = datetime.strptime(stamp, "%Y-%m-%dT%H:%M").replace(tzinfo=UTC) + timedelta(hours=5)
            hours.append(model_hour(
                t, vis_sm=hourly["visibility"][i] / 1609.344, temp_c=hourly["temperature_2m"][i],
                dewpoint_c=hourly["dew_point_2m"][i], pressure_hpa=hourly["surface_pressure"][i],
                precip_prob=hourly["precipitation_probability"][i], precip_mm=hourly["precipitation"][i],
                cloud_low_pct=hourly["cloud_cover_low"][i], cape=hourly["cape"][i],
                wind={"sfc": {"spd": hourly["wind_speed_10m"][i], "gust": hourly["wind_gusts_10m"][i]},
                      "ft260": {"spd": hourly["wind_speed_80m"][i]},
                      "ft400": {"spd": hourly["wind_speed_120m"][i]},
                      "ft590": {"spd": hourly["wind_speed_180m"][i]}}))
        snap = snapshot()
        snap["metar"]["data"] = {"primary": "KNTU", "stations": stations}
        snap["openmeteo"]["data"] = {"hours": hours}
        out = run(snap, flights=[flight()])
        self.assertEqual(out["now"]["station"], "KNTU")
        self.assertEqual(out["now"]["wind"]["sfc"]["spd"], 8)
        self.assertEqual(len(out["outlook"]), 72)
        self.assertNotEqual(out["verdict"]["level"], "UNKNOWN", out["verdict"]["reasons"])
        json.dumps(out, allow_nan=False)


class ReReviewRegressions(unittest.TestCase):
    def test_no_window_within_two_hours_when_a_required_source_is_stale(self):
        for name in ("metar", "pirep"):
            snap = snapshot()
            snap[name]["stale"] = True
            result = run(snap)
            for hour in result["outlook"]:
                if hour["t"] <= iso(NOW + timedelta(hours=2)):
                    self.assertEqual(hour["verdict"], "UNKNOWN", (name, hour["t"]))

    def test_missing_precip_probability_is_not_go(self):
        snap = snapshot()
        set_model(snap, precip_prob=None)
        self.assertNotEqual(run(snap)["verdict"]["level"], "GO")

    def test_nogo_alert_without_end_outlasts_message_expiry(self):
        snap = snapshot()
        snap["alerts"]["data"]["items"] = [{"event": "Hurricane Warning", "onset": iso(NOW), "ends": None,
                                            "expires": iso(NOW + timedelta(hours=4))}]
        hours = {h["t"]: h for h in run(snap)["outlook"]}
        self.assertEqual(hours[iso(NOW.replace(minute=0) + timedelta(hours=20))]["verdict"], "NOGO")

    def test_unknown_base_under_a_known_ceiling_fails_closed(self):
        layers = [{"cover": "BKN", "base": None}, {"cover": "OVC", "base": 5000}]
        self.assertEqual(sources.ceiling_from_layers(layers, None), (0, True))


if __name__ == "__main__":
    unittest.main()
