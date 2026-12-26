import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone

OPS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, OPS)

import schedule_store  # noqa: E402
import server  # noqa: E402
import sources  # noqa: E402

NOW = datetime(2026, 12, 26, 18, 55, tzinfo=timezone.utc)
FLIGHT = {"date": "2026-12-27", "startTime": "09:00", "endTime": "11:00",
          "drone": "Matrice 300", "mission": "Payload", "pilot": "A. Brooks", "observer": ""}


def offline(url, timeout):
    raise OSError("no network")


def load_config():
    return server.load_config(os.path.join(OPS, "config.json"))


class BrokenAssess:
    def assess(self, *args, **kwargs):
        raise RuntimeError("boom secret detail")

    def local_tz(self, name):
        return timezone(timedelta(hours=-5))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = os.path.join(self.temp.name, "schedule.json")

    def test_crud_persists_and_dates_do_not_shift(self):
        store = schedule_store.ScheduleStore(self.path)
        added = store.add(FLIGHT)
        again = schedule_store.ScheduleStore(self.path)
        self.assertEqual(again.list(), [added])
        self.assertEqual(again.list()[0]["date"], "2026-12-27")
        before = store.revision
        store.update(added["id"], dict(FLIGHT, mission="Changed"))
        self.assertGreater(store.revision, before)
        store.delete(added["id"])
        self.assertEqual(store.list(), [])
        with self.assertRaises(KeyError):
            store.delete(added["id"])
        with self.assertRaises(KeyError):
            store.update("f-nope", FLIGHT)

    def test_validation(self):
        store = schedule_store.ScheduleStore(self.path)
        bad = [{"date": "2026-13-01"}, {"date": "12/27/2026"}, {"startTime": "24:00"},
               {"endTime": "9:00"}, {"drone": ""}, {"mission": "   "}, {"pilot": None},
               {"observer": "x" * 121}, {"drone": "a\x00b"}, {"pilot": "\ud800"},
               {"mission": 5}]
        for change in bad:
            with self.assertRaises(ValueError, msg=change):
                store.add(dict(FLIGHT, **change))
        with self.assertRaises(ValueError):
            store.add(["not", "an", "object"])
        self.assertEqual(store.list(), [])
        store.add(dict(FLIGHT, startTime="", endTime=""))

    def test_corrupt_file_is_set_aside_and_stays_an_error(self):
        with open(self.path, "w") as handle:
            handle.write("{not json")
        store = schedule_store.ScheduleStore(self.path)
        self.assertTrue(store.error)
        self.assertEqual(store.list(), [])
        aside = [f for f in os.listdir(self.temp.name) if ".corrupt-" in f]
        self.assertEqual(len(aside), 1)
        with open(os.path.join(self.temp.name, aside[0])) as handle:
            self.assertEqual(handle.read(), "{not json")
        with self.assertRaises(schedule_store.ScheduleUnavailable):
            store.add(FLIGHT)
        self.assertTrue(schedule_store.ScheduleStore(self.path).error)  # after a restart
        store.clear()
        self.assertIsNone(store.error)
        self.assertIsNone(schedule_store.ScheduleStore(self.path).error)

    def test_legacy_import_on_first_start_only(self):
        legacy = os.path.join(self.temp.name, "old.json")
        with open(legacy, "w") as handle:
            json.dump([{"date": "2026-12-27", "time": "14:00-15:30", "drone": "Astro",
                        "mission": "m", "pilot": "p"},
                       {"date": "", "drone": "x"}], handle)
        with contextlib.redirect_stdout(io.StringIO()):
            store = schedule_store.ScheduleStore(self.path, legacy)
        self.assertEqual(len(store.list()), 1)
        self.assertEqual(store.list()[0]["startTime"], "14:00")
        self.assertEqual(store.list()[0]["endTime"], "15:30")
        store.clear()
        self.assertEqual(schedule_store.ScheduleStore(self.path, legacy).list(), [])

    def test_import_skips_duplicates(self):
        store = schedule_store.ScheduleStore(self.path)
        self.assertEqual(store.import_list([FLIGHT, FLIGHT]), (1, 1))
        self.assertEqual(store.import_list([FLIGHT]), (0, 1))
        with self.assertRaises(ValueError):
            store.import_list({"not": "a list"})

    def test_concurrent_adds_lose_nothing(self):
        store = schedule_store.ScheduleStore(self.path)
        threads = [threading.Thread(target=store.add, args=(dict(FLIGHT, mission="m%d" % i),))
                   for i in range(25)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(schedule_store.ScheduleStore(self.path).list()), 25)


class ServerCase(unittest.TestCase):
    assess_module = None

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        static = os.path.join(self.root, "static")
        os.makedirs(os.path.join(static, "js"))
        for name, text in (("wall.html", "<p>wall</p>"), ("editor.html", "<p>editor</p>"),
                           (os.path.join("js", "wall.js"), "1;")):
            with open(os.path.join(static, name), "w") as handle:
                handle.write(text)
        with open(os.path.join(self.root, "secret.html"), "w") as handle:
            handle.write("secret")
        self.config = load_config()
        data = os.path.join(self.root, "data")
        manager = sources.SourceManager(self.config, data, opener=offline)
        self.app = server.App(
            self.config, self.root, data, manager=manager,
            store=schedule_store.ScheduleStore(os.path.join(data, "schedule.json")),
            assess_module=self.assess_module, static_dir=static, clock=lambda: NOW)
        self.httpd = server.Server(("127.0.0.1", 0), self.app)
        self.port = self.httpd.server_address[1]
        thread = threading.Thread(target=self.httpd.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = dict(headers or {})
        if body is not None and not isinstance(body, (bytes, str)):
            body = json.dumps(body)
            headers.setdefault("Content-Type", "application/json")
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            raw = response.read()
        finally:
            connection.close()
        if response.getheader("Content-Type", "").startswith("application/json"):
            raw = json.loads(raw)
        return response.status, raw, response


class ServerTests(ServerCase):
    def test_health_pages_and_traversal(self):
        self.assertEqual(self.request("GET", "/api/health")[:2], (200, {"ok": True}))
        self.assertEqual(self.request("GET", "/")[1], b"<p>wall</p>")
        self.assertEqual(self.request("GET", "/editor")[1], b"<p>editor</p>")
        self.assertEqual(self.request("GET", "/static/js/wall.js?v=2")[0], 200)
        for path in ("/static/../secret.html", "/static/%2e%2e/secret.html",
                     "/static/..%2fsecret.html", "/static/..%5csecret.html",
                     "/static//etc/passwd", "/static/", "/static/js", "/static/C:/x.js",
                     "/secret.html", "/config.json", "/api/nope"):
            self.assertEqual(self.request("GET", path)[0], 404, path)

    def test_write_api_and_second_client(self):
        status, body, _ = self.request("POST", "/api/flights", FLIGHT)
        self.assertEqual(status, 201)
        ident = body["flight"]["id"]
        seen = self.request("GET", "/api/schedule")[1]
        self.assertEqual(seen["flights"][0]["date"], "2026-12-27")
        self.assertEqual(seen["revision"], body["revision"])
        status, body, _ = self.request("PUT", "/api/flights/" + ident, dict(FLIGHT, pilot="B"))
        self.assertEqual((status, body["flight"]["pilot"]), (200, "B"))
        self.assertEqual(self.request("DELETE", "/api/flights/" + ident, {})[0], 200)
        self.assertEqual(self.request("DELETE", "/api/flights/" + ident, {})[0], 404)

    def test_import_and_clear(self):
        status, body, _ = self.request("POST", "/api/flights/import", [FLIGHT, FLIGHT])
        self.assertEqual((status, body["added"], body["skipped"]), (200, 1, 1))
        self.assertEqual(self.request("POST", "/api/flights/clear", {})[0], 400)
        self.assertEqual(len(self.app.store.list()), 1)
        self.assertEqual(self.request("POST", "/api/flights/clear", {"confirm": "CLEAR"})[0], 200)
        self.assertEqual(self.app.store.list(), [])

    def test_write_rejections(self):
        post = lambda body, headers: self.request("POST", "/api/flights", body, headers)[0]
        good = json.dumps(FLIGHT)
        json_type = {"Content-Type": "application/json"}
        self.assertEqual(post(good, {"Content-Type": "text/plain"}), 415)
        self.assertEqual(post(good, dict(json_type, Origin="http://evil.example")), 403)
        self.assertEqual(post(good, dict(json_type, Origin="null")), 403)
        self.assertEqual(post(good, dict(json_type, Host="evil.example",
                                         Origin="http://evil.example")), 403)
        self.assertEqual(post("x" * 70000, json_type), 413)
        self.assertEqual(post("{bad", json_type), 400)
        self.assertEqual(post("[" * 30000, json_type), 400)
        status, body, _ = self.request("POST", "/api/flights", dict(FLIGHT, date="nope"))
        self.assertEqual((status, body), (400, {"error": "date must be YYYY-MM-DD"}))
        self.assertEqual(self.app.store.list(), [])
        same = "http://127.0.0.1:%d" % self.port
        self.assertEqual(post(good, dict(json_type, Origin=same)), 201)

    def test_no_cors_headers(self):
        response = self.request("GET", "/api/schedule")[2]
        self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))

    def test_images_and_radar(self):
        self.assertEqual(self.request("GET", "/api/radar.gif")[0], 404)
        self.assertEqual(self.request("GET", "/assets/logo")[0], 404)
        with open(os.path.join(self.root, "logo.png"), "wb") as handle:
            handle.write(b"not really an image")
        self.config["logo"] = "logo.png"
        self.assertEqual(self.request("GET", "/assets/logo")[0], 404)
        with open(os.path.join(self.root, "logo.png"), "wb") as handle:
            handle.write(b"\x89PNG\r\n\x1a\nxxxx")
        status, _, response = self.request("GET", "/assets/logo")
        self.assertEqual((status, response.getheader("Content-Type")), (200, "image/png"))

    def test_no_network_state_is_never_go(self):
        status, state, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["verdict"]["level"], "UNKNOWN")
        self.assertEqual(state["verdict"]["label"], "NO DATA")
        self.assertIsNone(state["kp"])
        self.assertEqual(state["airspace"]["banner"]["level"], "red")
        self.assertIsNone(state["airspace"]["restricted"])
        self.assertFalse(any("data" in s for s in state["sources"].values()))

    def test_state_has_the_sample_shape(self):
        with open(os.path.join(OPS, "fixtures", "state.sample.json"), encoding="utf-8") as handle:
            sample = json.load(handle)
        state = self.app.state(NOW)
        self.assertEqual(set(sample) - set(state), set())
        for key in ("site", "airspace", "counter", "links", "observations", "clock"):
            self.assertEqual(set(sample[key]) - set(state[key]), set(), key)
        for sid, entry in state["sources"].items():
            self.assertEqual(set(entry), set(sample["sources"][sid]), sid)

    def test_counter_procedures_attribution(self):
        state = self.app.state(NOW)
        self.assertEqual(state["counter"]["since_utc"], "2024-12-25T05:00:00Z")
        self.assertEqual(state["counter"]["date_text"], "December 25, 2024")
        titles = [p["title"] for p in state["procedures"]]
        self.assertNotIn("Tower frequencies", titles)
        self.assertIn("Progressive altitude test", titles)
        self.assertIn("licence unconfirmed", state["attribution"][0])

    def test_authorization_banner(self):
        source = {"stale": False, "data": {"restrictions": [], "facility": None}}

        def banner(reference, expires, entry=source):
            self.config["authorization"] = {"reference": reference, "expires": expires}
            out = self.app._airspace(entry, NOW, timezone.utc)
            return out["authorization"]["status"], out["banner"]["level"]

        self.assertEqual(banner("", ""), ("NOT_AUTHORIZED", "red"))
        self.assertEqual(banner("W-1", ""), ("NOT_AUTHORIZED", "red"))
        self.assertEqual(banner("W-1", "2026-01-01"), ("EXPIRED", "red"))
        self.assertEqual(banner("W-1", "2027-12-01"), ("ON_FILE", "amber"))
        self.assertEqual(banner("W-1", "2027-12-01", {"stale": True, "data": None}),
                         ("ON_FILE", "red"))

    def test_corrupt_schedule_is_reported(self):
        self.app.store.error = "Schedule file was damaged"
        state = self.app.state(NOW)
        self.assertEqual((state["schedule_error"], state["flights"]),
                         ("Schedule file was damaged", []))
        self.assertEqual(self.request("POST", "/api/flights", FLIGHT)[0], 503)
        self.assertIn("error", self.request("GET", "/api/schedule")[1])


class AssessFailureTests(ServerCase):
    assess_module = BrokenAssess()

    def test_assess_error_gives_unknown_not_500(self):
        self.app.store.add(FLIGHT)
        with contextlib.redirect_stderr(io.StringIO()):
            status, state, _ = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["verdict"]["level"], "UNKNOWN")
        self.assertIsNone(state["now"])
        self.assertEqual((state["outlook"], state["windows"]), ([], []))
        self.assertEqual(state["flights"][0]["verdict"], "UNKNOWN")
        self.assertNotIn("secret detail", json.dumps(state))


if __name__ == "__main__":
    unittest.main()
