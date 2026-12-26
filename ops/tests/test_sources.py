import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

OPS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, OPS)

import sources  # noqa: E402

NOW = datetime(2026, 12, 26, 18, 55, tzinfo=timezone.utc)
LAT, LON = 36.701, -76.129


def fixture(name):
    with open(os.path.join(OPS, "fixtures", name), "rb") as handle:
        return handle.read()


def fixture_json(name):
    return json.loads(fixture(name).decode("utf-8"))


def config(**overrides):
    with open(os.path.join(OPS, "config.json"), encoding="utf-8") as handle:
        value = json.load(handle)
    value.update(overrides)
    return value


class FakeOpener:
    """Answers by URL substring. A value is (status, headers, body) or an exception."""

    def __init__(self, routes=None):
        self.routes = dict(routes or {})
        self.calls = []

    def __call__(self, url, timeout):
        self.calls.append((url, timeout))
        for part, answer in self.routes.items():
            if part in url:
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise OSError("no network")


def ok(body, headers=None):
    if not isinstance(body, bytes):
        body = json.dumps(body).encode("utf-8")
    return 200, headers or {}, body


class ParserTests(unittest.TestCase):
    def test_metar_fixture(self):
        stations = sources.parse_metar(fixture_json("metar.json"))
        knfe = stations["KNFE"]
        self.assertEqual(knfe["observed_at"], "2026-12-17T14:58:00Z")
        self.assertEqual(knfe["vis_sm"], 10.0)
        self.assertIsNone(knfe["wgst"])
        self.assertIsNone(knfe["ceiling_ft"])
        self.assertEqual(stations["KNTU"]["wspd"], 8)

    def test_metar_missing_wind_is_null_not_zero(self):
        report = {"icaoId": "KNTU", "obsTime": 1798307760, "wdir": "VRB", "visib": "1 1/2"}
        station = sources.parse_metar([report])["KNTU"]
        self.assertIsNone(station["wspd"])
        self.assertTrue(station["vrb"])
        self.assertIsNone(station["wdir"])
        self.assertEqual(station["vis_sm"], 1.5)

    def test_ceiling_layers(self):
        layers = [{"cover": "FEW", "base": 800}, {"cover": "OVC", "base": 2500},
                  {"cover": "BKN", "base": 1200}]
        self.assertEqual(sources.ceiling_from_layers(layers, None), (1200, False))
        self.assertEqual(sources.ceiling_from_layers([{"cover": "OVX", "base": 0}], 2), (200, False))
        self.assertEqual(sources.ceiling_from_layers([{"cover": "BKN", "base": None}], None),
                         (None, True))

    def test_metar_unknown_ceiling_height_fails_closed(self):
        report = {"icaoId": "KNTU", "obsTime": 1798307760, "wspd": 3, "visib": "10+",
                  "clouds": [{"cover": "OVC", "base": None}]}
        station = sources.parse_metar([report])["KNTU"]
        self.assertEqual((station["ceiling_ft"], station["vis_sm"]), (0, 10.0))

    def test_openmeteo_gust_and_precip_come_from_the_following_row(self):
        data = fixture_json("openmeteo.json")
        hourly = data["hourly"]
        for name, value in (("precipitation", 3.0), ("precipitation_probability", 95),
                            ("wind_gusts_10m", 35.0)):
            hourly[name][14] = value            # stamped 19Z, covers 18Z to 19Z
        hours = sources.parse_openmeteo(data)["hours"]
        hour = hours[13]
        self.assertEqual(hour["t"], "2026-12-26T18:00:00Z")
        self.assertEqual((hour["precip_mm"], hour["precip_prob"], hour["wind"]["sfc"]["gust"]), (3.0, 95, 35.0))
        self.assertNotEqual(hours[14]["precip_mm"], 3.0)
        self.assertIsNone(hours[-1]["precip_mm"])
        self.assertIsNone(hours[-1]["wind"]["sfc"]["gust"])
        self.assertIsNotNone(hours[-1]["wind"]["sfc"]["spd"])

    def test_taf_fixture(self):
        items = sources.parse_taf(fixture_json("taf.json"))["items"]
        kntu = next(i for i in items if i["station"] == "KNTU")
        first, second = kntu["periods"][:2]
        self.assertTrue(first["wind"]["sfc"]["vrb"])
        self.assertIsNone(first["wind"]["sfc"]["dir"])
        self.assertEqual(first["vis_sm"], 6.0)
        self.assertEqual(second["ceiling_ft"], 5000)
        self.assertEqual(second["change"], "FM")

    def test_pirep_units(self):
        items = sources.parse_pirep(fixture_json("pirep_age.json"), LAT, LON)["items"]
        low, high = items[0], items[1]
        self.assertEqual(low["alt_ft_msl"], 4000)
        self.assertEqual(low["t"], "2026-12-26T18:10:00Z")
        self.assertEqual(low["turb"], "MOD")
        self.assertIsNone(low["wspd"])
        self.assertEqual(high["alt_ft_msl"], 37000)
        self.assertTrue(100 < low["distance_nm"] < 160)

    def test_pirep_zero_level_is_unknown_altitude(self):
        item = sources.parse_pirep([{"obsTime": 1798308600, "fltLvl": 0}], LAT, LON)["items"][0]
        self.assertIsNone(item["alt_ft_msl"])

    def test_openmeteo_fixture_converts_local_times_to_utc(self):
        hours = sources.parse_openmeteo(fixture_json("openmeteo.json"))["hours"]
        self.assertEqual(hours[0]["t"], "2026-12-26T05:00:00Z")
        hour = hours[13]
        self.assertEqual(hour["t"], "2026-12-26T18:00:00Z")
        self.assertIsNotNone(hour["wind"]["ft260"]["spd"])
        self.assertIsNotNone(hour["wind"]["ft400"]["dir"])
        self.assertLessEqual(hour["vis_sm"], 10.0)

    def test_openmeteo_missing_column_is_an_error(self):
        data = fixture_json("openmeteo.json")
        del data["hourly"]["wind_gusts_10m"]
        with self.assertRaises(ValueError):
            sources.parse_openmeteo(data)

    def test_openmeteo_models(self):
        data = {"utc_offset_seconds": 0, "hourly": {
            "time": ["2026-12-26T18:00", "2026-12-26T19:00"],
            "wind_speed_10m_gfs_hrrr": [5, None], "wind_gusts_10m_gfs_hrrr": [None, 9],
            "wind_speed_80m_icon_seamless": [7, 8]}}
        hours = sources.parse_openmeteo_models(data)["hours"]
        self.assertEqual(hours[0]["models"]["gfs_hrrr"],
                         {"sfc_kt": 5, "gust_kt": 9, "ft260_kt": None})
        self.assertNotIn("gfs_hrrr", hours[1]["models"])

    def test_nws_grid_expands_intervals_and_converts_units(self):
        def prop(uom, *values):
            return {"uom": uom, "values": [{"validTime": t, "value": v} for t, v in values]}
        data = {"properties": {
            "updateTime": "2026-12-26T18:09:49+00:00",
            "windSpeed": prop("wmoUnit:km_h-1", ("2026-12-26T18:00:00+00:00/PT3H", 18.52)),
            "ceilingHeight": prop("wmoUnit:m", ("2026-12-26T18:00:00+00:00/P1DT1H", 304.8)),
            "weather": {"values": [{"validTime": "2026-12-26T19:00:00+00:00/PT1H",
                                    "value": [{"coverage": "chance", "weather": "thunderstorms"}]}]},
        }}
        hours = sources.parse_nws_grid(data, NOW)["hours"]
        self.assertEqual([h["wind_kt"] for h in hours], [10.0, 10.0, 10.0])
        self.assertEqual(hours[0]["ceiling_ft"], 1000.0)
        self.assertEqual(hours[1]["wx"], ["chance thunderstorms"])
        self.assertIsNone(hours[0]["gust_kt"])

    def test_alerts_fixture(self):
        items = sources.parse_alerts(fixture_json("nws_alerts.json"))["items"]
        self.assertEqual(items[0]["event"], "Flood Watch")
        self.assertTrue(items[0]["onset"].endswith("Z"))

    def test_alerts_error_body_is_not_no_alerts(self):
        with self.assertRaises(ValueError):
            sources.parse_alerts({"title": "Service Unavailable"})

    def test_tfr_join(self):
        listing = fixture_json("tfr.json") + [
            {"notam_id": "6/9001", "type": "SECURITY", "state": "VA", "description": "unmapped"},
            {"notam_id": "6/9002", "type": "HAZARDS", "state": "VA", "description": "over site"}]
        ring = [[LON - .1, LAT - .1], [LON + .1, LAT - .1], [LON + .1, LAT + .1],
                [LON - .1, LAT + .1], [LON - .1, LAT - .1]]
        shapes = {"features": [{"properties": {"NOTAM_KEY": "6/9002-1-FDC-F", "STATE": "VA"},
                                "geometry": {"type": "Polygon", "coordinates": [ring]}}]}
        items = {i["id"]: i for i in sources.parse_tfr(listing, shapes, LAT, LON)["items"]}
        self.assertTrue(items["6/9002"]["contains_site"])
        self.assertEqual(items["6/9002"]["distance_nm"], 0.0)
        self.assertFalse(items["6/9002"]["manual_check"])
        self.assertTrue(items["6/9001"]["manual_check"])
        self.assertIsNone(items["6/9001"]["distance_nm"])
        self.assertNotIn("6/5134", items)  # unmapped, but in Georgia

    def test_tfr_error_body_raises(self):
        with self.assertRaises(ValueError):
            sources.parse_tfr([], {"exceptions": []}, LAT, LON)

    def test_kp_fixture(self):
        series = sources.parse_kp(fixture_json("kp.json"))["series"]
        self.assertEqual(series[0], {"t": "2026-12-19T00:00:00Z", "kp": 0.67, "observed": True})
        self.assertFalse(series[-1]["observed"])

    def test_hazards_only_over_site(self):
        gairmets = fixture_json("gairmet.json")
        inside = sources.parse_hazards(gairmets, [], 42.0, -74.0)["items"]
        self.assertTrue(inside)
        self.assertEqual(sources.parse_hazards(gairmets, [], 20.0, -150.0)["items"], [])
        square = [{"lat": LAT + a, "lon": LON + b} for a, b in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
        sigmet = {"hazard": "CONVECTIVE", "airSigmetType": "SIGMET", "coords": square,
                  "validTimeFrom": 1798310000, "validTimeTo": 1798317000, "altitudeHi2": 35000}
        item = sources.parse_hazards([], [sigmet], LAT, LON)["items"][0]
        self.assertEqual((item["kind"], item["hazard"], item["top_ft"]),
                         ("sigmet", "CONVECTIVE", 35000))

    def test_airspace(self):
        layer = {"features": [{"attributes": {"Facility": "NAF Fentress", "Floor": "Surface",
                                              "Ceiling": "400' AGL", "FAA_ID": "x", "POC": "y"}}]}
        grid = {"features": [{"attributes": {"CEILING": 0, "AIRSPACE_1": "E", "APT1_LAANC": 0}}]}
        out = sources.parse_airspace([layer, {"features": []}], grid)
        self.assertEqual(out["restrictions"][0]["ceiling_ft"], 400)
        self.assertEqual(out["restrictions"][0]["floor_ft"], 0)
        self.assertEqual(out["facility"], {"ceiling_ft": 0, "airspace_class": "E", "laanc": False})
        with self.assertRaises(ValueError):
            sources.parse_airspace([{"error": {"code": 400}}], grid)


class ManagerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

    def manager(self, routes=None, **overrides):
        opener = FakeOpener(routes)
        return sources.SourceManager(config(**overrides), self.temp.name, opener=opener), opener

    def test_nothing_fetched_is_stale(self):
        manager, _ = self.manager()
        for sid, entry in manager.snapshot(NOW).items():
            self.assertTrue(entry["stale"], sid)
            self.assertIsNone(entry["data"], sid)

    def test_refresh_never_raises_without_network(self):
        manager, _ = self.manager()
        for sid in sources.SPECS:
            manager.refresh(sid, NOW)
        for entry in manager.snapshot(NOW).values():
            self.assertFalse(entry["ok"])
            self.assertTrue(entry["error"])

    def test_old_knfe_report_selects_kntu(self):
        manager, _ = self.manager({"metar?": ok(fixture("metar.json"))})
        manager.refresh("metar", NOW)
        entry = manager.snapshot(NOW)["metar"]
        self.assertEqual(entry["data"]["primary"], "KNTU")
        self.assertTrue(entry["data"]["stations"][0]["stale"])
        self.assertEqual(entry["data_time"], "2026-12-26T17:56:00Z")
        self.assertEqual(entry["age_s"], 3540)
        self.assertFalse(entry["stale"])
        later = manager.snapshot(NOW + timedelta(hours=1))["metar"]
        self.assertTrue(later["stale"])
        self.assertIsNone(later["data"]["primary"])

    def test_pirep_204_is_success_with_zero_reports(self):
        manager, _ = self.manager({"pirep?": (204, {}, b"")})
        manager.refresh("pirep", NOW)
        entry = manager.snapshot(NOW)["pirep"]
        self.assertTrue(entry["ok"])
        self.assertFalse(entry["stale"])
        self.assertIsNone(entry["error"])
        self.assertEqual(entry["data"], {"items": []})

    def test_204_elsewhere_is_a_failure(self):
        manager, _ = self.manager({"alerts": (204, {}, b"")})
        manager.refresh("alerts", NOW)
        self.assertFalse(manager.snapshot(NOW)["alerts"]["ok"])

    def test_failure_keeps_last_good_data_until_stale(self):
        manager, opener = self.manager({"pirep?": ok(fixture("pirep_age.json"))})
        manager.refresh("pirep", NOW)
        opener.routes["pirep?"] = (503, {}, b"")
        manager.refresh("pirep", NOW + timedelta(minutes=10))
        entry = manager.snapshot(NOW + timedelta(minutes=10))["pirep"]
        self.assertFalse(entry["ok"])
        self.assertEqual(entry["error"], "HTTP 503")
        self.assertFalse(entry["stale"])
        self.assertEqual(len(entry["data"]["items"]), 2)
        self.assertTrue(manager.snapshot(NOW + timedelta(minutes=31))["pirep"]["stale"])

    def test_tfr_needs_both_endpoints(self):
        manager, _ = self.manager({"getTfrList": ok(fixture("tfr.json"))})
        manager.refresh("tfr", NOW)
        entry = manager.snapshot(NOW)["tfr"]
        self.assertTrue(entry["stale"])
        self.assertIsNone(entry["data"])

    def test_openmeteo_data_time_is_model_run(self):
        manager, opener = self.manager({
            "meta.json": ok({"last_run_initialisation_time": 1798304400}),
            "v1/forecast": ok(fixture("openmeteo.json"))})
        manager.refresh("openmeteo", NOW)
        entry = manager.snapshot(NOW)["openmeteo"]
        self.assertEqual(entry["data_time"], "2026-12-26T17:00:00Z")
        self.assertEqual(entry["data"]["run_time"], "2026-12-26T17:00:00Z")
        url = opener.calls[0][0]
        self.assertIn("timezone=GMT", url)
        self.assertIn("wind_speed_unit=kn", url)
        self.assertEqual(opener.calls[0][1], 15)

    def test_taf_goes_stale_when_expired(self):
        manager, _ = self.manager({"taf?": ok(fixture("taf.json"))})
        manager.refresh("taf", NOW)
        self.assertFalse(manager.snapshot(NOW)["taf"]["stale"])
        later = NOW + timedelta(days=2)
        manager.refresh("taf", later)
        entry = manager.snapshot(later)["taf"]
        self.assertTrue(entry["stale"])
        self.assertTrue(all(t["stale"] for t in entry["data"]["items"]))

    def test_disabled_source(self):
        manager, opener = self.manager(sources={"openmeteo": {"enabled": False}})
        manager.refresh("openmeteo", NOW)
        entry = manager.snapshot(NOW)["openmeteo"]
        self.assertFalse(entry["enabled"])
        self.assertTrue(entry["stale"])
        self.assertEqual(opener.calls, [])

    def test_cache_survives_restart_and_still_ages(self):
        manager, _ = self.manager({"pirep?": (204, {}, b""),
                                   "KAKQ": (200, {}, b"GIF89a....")})
        manager.refresh("pirep", NOW)
        manager.refresh("radar", NOW)
        again, _ = self.manager()
        self.assertEqual(again.snapshot(NOW)["pirep"]["data"], {"items": []})
        self.assertEqual(again.radar_bytes(), b"GIF89a....")
        self.assertTrue(again.snapshot(NOW + timedelta(hours=1))["pirep"]["stale"])
        moved, _ = self.manager(site=dict(config()["site"], lat=40.0))
        self.assertIsNone(moved.snapshot(NOW)["pirep"]["data"])

    def test_radar_rejects_non_gif(self):
        manager, _ = self.manager({"KAKQ": (200, {}, b"<html>")})
        manager.refresh("radar", NOW)
        self.assertIsNone(manager.radar_bytes())

    def test_clock_skew_from_date_header(self):
        headers = {"Date": format_datetime(NOW + timedelta(hours=2), usegmt=True)}
        manager, _ = self.manager({"pirep?": (204, headers, b"")})
        self.assertTrue(manager.clock_status(NOW)["ok"])
        manager.refresh("pirep", NOW)
        self.assertFalse(manager.clock_status(NOW)["ok"])

    def test_cache_cannot_support_a_verdict_until_refetched(self):
        routes = {"pirep?": (204, {}, b""), "metar?": ok(fixture("metar.json")), "taf?": ok(fixture("taf.json"))}
        manager, _ = self.manager(routes)
        for sid in ("pirep", "metar", "taf"):
            manager.refresh(sid, NOW)
        # Reboot with no network: the restored clock is just after the last save.
        again, opener = self.manager()
        later = NOW + timedelta(seconds=90)
        for sid in ("pirep", "metar", "taf"):
            again.refresh(sid, later)
        snap = again.snapshot(later)
        for sid in ("pirep", "metar", "taf"):
            self.assertTrue(snap[sid]["stale"], sid)
            self.assertIsNone(snap[sid]["age_s"], sid)
            self.assertIsNotNone(snap[sid]["data"], sid)
        self.assertIsNone(snap["metar"]["data"]["primary"])
        self.assertTrue(all(s["stale"] for s in snap["metar"]["data"]["stations"]))
        self.assertTrue(all(t["stale"] for t in snap["taf"]["data"]["items"]))
        opener.routes["pirep?"] = (204, {}, b"")
        again.refresh("pirep", later)
        self.assertFalse(again.snapshot(later)["pirep"]["stale"])
        self.assertTrue(again.snapshot(later)["metar"]["stale"])

    def test_clock_step_corrects_skew_without_a_refetch(self):
        mono = [100.0]
        headers = {"Date": format_datetime(NOW, usegmt=True)}
        opener = FakeOpener({"pirep?": (204, headers, b"")})
        manager = sources.SourceManager(config(), self.temp.name, opener=opener, monotonic=lambda: mono[0])
        behind = NOW - timedelta(hours=2)
        manager.refresh("pirep", behind)                    # before NTP has stepped the clock
        self.assertFalse(manager.clock_status(behind)["ok"])
        mono[0] += 10
        self.assertTrue(manager.clock_status(NOW + timedelta(seconds=10))["ok"])
        # A step away from true time is caught the same way.
        self.assertFalse(manager.clock_status(NOW + timedelta(hours=1))["ok"])

    def test_fetch_is_due_on_interval_or_clock_step(self):
        due = sources.SourceManager._due
        self.assertTrue(due(None, 0, 1000, 300))
        self.assertFalse(due((0, 1000), 299, 1000, 300))
        self.assertTrue(due((0, 1000), 300, 1000, 300))
        self.assertTrue(due((0, 1000), 5, 1000 + 7200, 86400))
        self.assertTrue(due((0, 1000), 5, 1000 - 7200, 86400))

    def test_clock_behind_from_future_observation(self):
        manager, _ = self.manager({"metar?": ok(fixture("metar.json"))})
        manager.refresh("metar", NOW)
        self.assertTrue(manager.clock_status(NOW)["ok"])
        self.assertFalse(manager.clock_status(NOW - timedelta(hours=3))["ok"])


if __name__ == "__main__":
    unittest.main()
