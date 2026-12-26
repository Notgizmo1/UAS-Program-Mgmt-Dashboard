import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import verify  # noqa: E402

UTC = timezone.utc
NOW = datetime(2026, 12, 26, 12, 58, tzinfo=UTC)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def snapshot(now, forecast=8.0, gust=12.0, observed=10.0, observed_gust=15.0, **kw):
    top = now.replace(minute=0)
    hours = [{"t": iso(top + timedelta(hours=i)), "wind": {"sfc": {"spd": forecast, "gust": gust}}}
             for i in range(48)]
    base = {"enabled": True, "stale": False}
    base.update(kw)
    return {
        "openmeteo": dict(base, data={"hours": hours}),
        "metar": dict(base, data={"primary": "KNTU", "stations": [
            {"id": "KNTU", "observed_at": iso(now - timedelta(minutes=2)), "stale": False,
             "wspd": observed, "wgst": observed_gust}]}),
    }


class Verify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def log(self):
        with open(os.path.join(self.dir, verify.FILENAME), encoding="utf-8") as fh:
            return json.load(fh)

    def run_hours(self, count, **kw):
        for i in range(count):
            now = NOW + timedelta(hours=i)
            verify.record(self.dir, snapshot(now, **kw), now)
        return NOW + timedelta(hours=count - 1)

    def test_leads_and_idempotence(self):
        verify.record(self.dir, snapshot(NOW), NOW)
        first = self.log()
        self.assertEqual(first["forecast"]["2026-12-26T15:00:00Z"], {"3": {"wind": 8.0, "gust": 12.0}})
        self.assertIn("24", first["forecast"]["2026-12-27T12:00:00Z"])
        self.assertEqual(list(first["obs"]), ["2026-12-26T13:00:00Z"])
        verify.record(self.dir, snapshot(NOW, forecast=30.0), NOW)
        self.assertEqual(self.log(), first)

    def test_bias_needs_12_matches(self):
        end = self.run_hours(13)          # 11 hours have both a forecast and an observation
        self.assertIsNone(verify.recent_bias(self.dir, end))
        end = self.run_hours(14)
        bias = verify.recent_bias(self.dir, end)
        self.assertEqual((bias["samples"], bias["wind_kt"], bias["gust_kt"], bias["days"]), (12, -2.0, -3.0, 14))
        self.assertEqual(bias["text"], "Forecast ran 2 kt under observed wind (14 days)")

    def test_over_forecast_and_no_gusts_observed(self):
        end = self.run_hours(20, forecast=13.0, observed_gust=None)
        bias = verify.recent_bias(self.dir, end)
        self.assertEqual(bias["wind_kt"], 3.0)
        self.assertIsNone(bias["gust_kt"])
        self.assertIn("over", bias["text"])

    def test_old_samples_ignored_and_pruned(self):
        end = self.run_hours(20)
        self.assertIsNone(verify.recent_bias(self.dir, end + timedelta(days=15)))
        later = end + timedelta(days=31)
        verify.record(self.dir, snapshot(later), later)
        self.assertEqual(list(self.log()["obs"]), [iso(later.replace(minute=0) + timedelta(hours=1))])

    def test_stale_or_disabled_not_recorded(self):
        for kw in ({"stale": True}, {"enabled": False}):
            verify.record(self.dir, snapshot(NOW, **kw), NOW)
        verify.record(self.dir, {}, NOW)
        self.assertFalse(os.path.exists(os.path.join(self.dir, verify.FILENAME)))

    def test_old_observation_not_recorded(self):
        snap = snapshot(NOW)
        snap["metar"]["data"]["stations"][0]["observed_at"] = iso(NOW - timedelta(days=9))
        verify.record(self.dir, snap, NOW)
        self.assertEqual(self.log()["obs"], {})

    def test_corrupt_log_is_set_aside(self):
        path = os.path.join(self.dir, verify.FILENAME)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertIsNone(verify.recent_bias(self.dir, NOW))
        self.assertTrue(os.path.exists(path + ".corrupt"))


if __name__ == "__main__":
    unittest.main()
