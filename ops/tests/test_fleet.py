import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from datetime import date, datetime, timezone
from urllib.parse import quote

OPS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, OPS)

import fleet  # noqa: E402
import server  # noqa: E402
import sources  # noqa: E402

TODAY = date(2026, 12, 26)
NOW = datetime(2026, 12, 26, 18, 55, tzinfo=timezone.utc)
DRONE = {"name": "Quad A", "status": "ready", "registration_expires": "2028-01-01",
         "maintenance_due": "2027-06-01"}
PERSON = {"name": "Jane Rivera", "items": [{"label": "Recurrent", "expires": "2028-01-01"}]}
FLIGHT = {"date": "2027-01-10", "drone": "quad  a", "pilot": "JANE RIVERA", "observer": ""}


def data(drones=(), people=(), batteries=(), program=()):
    return {"drones": [fleet.validate("drones", d) for d in drones],
            "people": [fleet.validate("people", p) for p in people],
            "batteries": [fleet.validate("batteries", b) for b in batteries],
            "program": [fleet.validate("program", p) for p in program]}


class Rules(unittest.TestCase):
    def test_expiry_boundaries(self):
        for value, level in (("2026-12-25", "expired"), ("2026-12-26", "urgent"),
                             ("2027-01-25", "urgent"), ("2027-01-26", "soon"),
                             ("2027-02-24", "soon"), ("2027-02-25", "ok"),
                             ("", "unknown"), ("garbage", "unknown"), (None, "unknown")):
            self.assertEqual(fleet.expiry(value, TODAY)[0], level, value)

    def test_nothing_recorded_is_never_counted_ready(self):
        out = fleet.summary(data(drones=[{"name": "X", "status": "ready"}]), TODAY)
        self.assertEqual(out["drones"]["ready"], 0)
        self.assertEqual(out["drones"]["unconfirmed"], 1)
        self.assertEqual(out["not_recorded"], 3)  # two dates, and no people

    def test_counts_and_order(self):
        out = fleet.summary(data(
            drones=[DRONE, {"name": "B", "status": "down", "note": "motor"},
                    dict(DRONE, name="C", registration_expires="2026-01-01"),
                    dict(DRONE, name="D", maintenance_due="2026-12-01")],
            batteries=[{"name": "P1", "condition": "damaged"},
                       {"name": "P2", "condition": "in_service", "cycles": 300, "cycle_limit": 300},
                       {"name": "P3", "condition": "retired"}],
        ), TODAY)
        self.assertEqual(out["drones"], {"ready": 1, "limited": 1, "down": 2, "unconfirmed": 0})
        self.assertEqual(out["batteries"], {"in_service": 0, "damaged": 1, "over_limit": 1})
        self.assertEqual(out["items"][0]["level"], "expired")

    def test_wall_summary_uses_initials_and_no_notes(self):
        out = fleet.summary(data(
            drones=[{"name": "B", "status": "down", "note": "private note"}],
            people=[{"name": "Jane Rivera", "items": [{"label": "Medical", "expires": "2026-01-01"}]}]),
            TODAY)
        text = json.dumps(out)
        self.assertIn("J.R. Medical, Jan 1", text)
        self.assertNotIn("Rivera", text)
        self.assertNotIn("private note", text)

    def test_config_authorization_is_tracked(self):
        out = fleet.summary(data(), TODAY, authorization={"expires": "2026-12-30"})
        self.assertIn("Airspace authorization: 4 days", out["items"][0]["text"])

    def test_flight_all_good(self):
        ready = fleet.flight_readiness(data([DRONE], [PERSON]), FLIGHT)
        self.assertEqual(ready, {"level": "ok", "flags": []})

    def test_flight_judged_on_its_own_date(self):
        person = {"name": "Jane Rivera", "items": [{"label": "Recurrent", "expires": "2027-01-09"}]}
        ready = fleet.flight_readiness(data([DRONE], [person]), FLIGHT)
        self.assertEqual(ready["level"], "blocked")
        ready = fleet.flight_readiness(data([DRONE], [person]), dict(FLIGHT, date="2027-01-09"))
        self.assertEqual(ready["level"], "ok")

    def test_flight_flags(self):
        down = dict(DRONE, status="down", note="arm")
        self.assertEqual(fleet.flight_readiness(data([down], [PERSON]), FLIGHT)["level"], "blocked")
        self.assertEqual(fleet.flight_readiness(data([], [PERSON]), FLIGHT)["level"], "unknown")
        self.assertEqual(fleet.flight_readiness(data([DRONE], []), FLIGHT)["level"], "unknown")
        empty = {"name": "Jane Rivera", "items": []}
        self.assertEqual(fleet.flight_readiness(data([DRONE], [empty]), FLIGHT)["level"], "unknown")
        lapsed = data([DRONE], [PERSON], program=[{"name": "Waiver", "expires": "2026-01-01"}])
        self.assertEqual(fleet.flight_readiness(lapsed, FLIGHT)["level"], "blocked")

    def test_expired_authorization_blocks_flights(self):
        ready = fleet.flight_readiness(data([DRONE], [PERSON]), FLIGHT, {"expires": "2026-01-01"})
        self.assertEqual(ready["level"], "blocked")

    def test_missing_maintenance_and_unknown_observer_are_not_ok(self):
        drone = dict(DRONE, maintenance_due="")
        self.assertEqual(fleet.flight_readiness(data([drone], [PERSON]), FLIGHT)["level"], "unknown")
        flight = dict(FLIGHT, observer="Bob Nobody")
        self.assertEqual(fleet.flight_readiness(data([DRONE], [PERSON]), flight)["level"], "unknown")
        people = [PERSON, {"name": "Bob Nobody", "items": []}]
        self.assertEqual(fleet.flight_readiness(data([DRONE], people), flight)["level"], "unknown")

    def test_unknown_cycles_and_empty_lists_are_reported(self):
        out = fleet.summary(data([DRONE], batteries=[
            {"name": "P", "condition": "in_service", "cycle_limit": 300}]), TODAY)
        self.assertEqual(out["batteries"]["in_service"], 0)
        self.assertEqual(out["not_recorded"], 2)
        self.assertIn("No people recorded", [i["text"] for i in out["items"]])

    def test_validation(self):
        for kind, record in (("drones", {"name": "", "status": "ready"}),
                             ("drones", {"name": "A", "status": "fine"}),
                             ("drones", {"name": "A", "status": "down"}),
                             ("drones", dict(DRONE, registration_expires="2027-02-30")),
                             ("batteries", {"name": "A", "condition": "damaged", "cycles": -1}),
                             ("batteries", {"name": "A", "condition": "damaged", "cycles": True}),
                             ("people", {"name": "A", "items": [{"label": ""}]}),
                             ("program", {"name": "x" * 81})):
            with self.assertRaises(ValueError, msg=(kind, record)):
                fleet.validate(kind, record)


class Store(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = os.path.join(temp.name, "fleet.json")

    def test_persist_history_and_duplicates(self):
        store = fleet.FleetStore(self.path)
        added = store.save("drones", DRONE, "Sam", "t1")
        with self.assertRaises(ValueError):
            store.save("drones", dict(DRONE, name="QUAD a"), "Sam", "t2")
        with self.assertRaises(ValueError):
            store.save("drones", dict(DRONE, name="Other"), "", "t2")
        store.save("drones", dict(DRONE, status="down", note="crack"), "Lee", "t3", added["id"], 1)
        for stale in (1, None):
            with self.assertRaises(fleet.FleetConflict):
                store.save("drones", DRONE, "Sam", "t4", added["id"], stale)
        with self.assertRaises(fleet.FleetConflict):
            store.delete("drones", added["id"], "Sam", "t4", 1)
        again = fleet.FleetStore(self.path)
        self.assertEqual(again.snapshot()["drones"][0]["status"], "down")
        self.assertEqual(again.snapshot()["history"][0]["by"], "Lee")
        self.assertIn("status: down", again.snapshot()["history"][0]["detail"])
        again.delete("drones", added["id"], "Lee", "t4", 2)
        self.assertEqual(again.snapshot()["drones"], [])

    def test_damaged_file_blocks_writes_and_stays_an_error(self):
        with open(self.path, "w") as handle:
            handle.write('{"drones": [')
        for _ in range(2):
            store = fleet.FleetStore(self.path)
            self.assertTrue(store.error)
            with self.assertRaises(fleet.FleetUnavailable):
                store.save("drones", DRONE, "Sam", "t")

    def test_passcode(self):
        now = [0.0]
        code = fleet.Passcode(self.path, clock=lambda: now[0])
        self.assertEqual(code.check("anything", "a"), "unset")
        with self.assertRaises(ValueError):
            code.set("123")
        code.set("hangar-42")
        with open(self.path) as handle:
            self.assertNotIn("hangar", handle.read())
        self.assertEqual(code.check("hangar-42", "a"), "ok")
        for _ in range(5):
            self.assertEqual(code.check("nope", "a"), "wrong")
        self.assertEqual(code.check("hangar-42", "a"), "locked")
        self.assertEqual(code.check("hangar-42", "b"), "ok")
        now[0] = 61
        self.assertEqual(code.check("hangar-42", "a"), "ok")


class Api(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        config = server.load_config(os.path.join(OPS, "config.json"))

        def offline(url, timeout):
            raise OSError("no network")

        manager = sources.SourceManager(config, temp.name, opener=offline)
        self.app = server.App(config, OPS, temp.name, manager=manager, clock=lambda: NOW)
        httpd = server.Server(("127.0.0.1", 0), self.app)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        self.port = httpd.server_address[1]

    def call(self, method, path, body=None, passcode=None, headers=None):
        send = {}
        if body is not None:
            send["Content-Type"] = "application/json"
        if passcode is not None:
            send["X-Fleet-Passcode"] = quote(passcode)
        send.update(headers or {})
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            link.request(method, path, None if body is None else json.dumps(body), send)
            reply = link.getresponse()
            raw = reply.read()
            return reply.status, json.loads(raw) if raw.startswith(b"{") else raw
        finally:
            link.close()

    def test_no_passcode_set_means_no_access(self):
        self.assertEqual(self.call("GET", "/api/fleet", passcode="x")[0], 503)
        body = {"by": "Sam", "record": DRONE}
        self.assertEqual(self.call("POST", "/api/fleet/drones", body, passcode="x")[0], 503)

    def test_passcode_required_and_crud(self):
        self.app.passcode.set("hangar-42 é")
        code = "hangar-42 é"
        body = {"by": "Sam", "record": DRONE}
        self.assertEqual(self.call("GET", "/api/fleet")[0], 401)
        self.assertEqual(self.call("POST", "/api/fleet/drones", body, passcode="bad")[0], 401)
        status, out = self.call("POST", "/api/fleet/drones", body, passcode=code)
        self.assertEqual(status, 201)
        ident = out["record"]["id"]
        self.assertEqual(self.call("GET", "/api/fleet", passcode=code)[1]["drones"][0]["id"], ident)
        self.assertEqual(self.call("PUT", "/api/fleet/drones/nope", body, passcode=code)[0], 404)
        self.assertEqual(self.call("POST", "/api/fleet/rockets", body, passcode=code)[0], 404)
        self.assertEqual(self.call("DELETE", "/api/fleet/drones/" + ident, {"by": "Sam"},
                                   passcode=code)[0], 409)
        self.assertEqual(self.call("DELETE", "/api/fleet/drones/" + ident,
                                   {"by": "Sam", "version": 1}, passcode=code)[0], 200)

    def test_bad_host_and_origin_refused(self):
        self.app.passcode.set("hangar-42")
        self.assertEqual(self.call("GET", "/api/fleet", passcode="hangar-42",
                                   headers={"Host": "evil.example.com"})[0], 403)
        body = {"by": "Sam", "record": DRONE}
        self.assertEqual(self.call("POST", "/api/fleet/drones", body, passcode="hangar-42",
                                   headers={"Origin": "http://evil.example.com"})[0], 403)

    def test_state_has_no_panel_until_set_up_and_no_full_records(self):
        flight = {"date": "2026-12-27", "startTime": "09:00", "endTime": "10:00",
                  "drone": "Quad A", "mission": "m", "pilot": "Jane Rivera", "observer": ""}
        self.app.store.add(flight)
        state = self.app.state()
        self.assertFalse(state["fleet"]["setup"])
        self.assertIsNone(state["flights"][0]["readiness"])
        self.app.fleet.save("drones", {"name": "Quad A", "status": "down", "note": "secret note"},
                            "Sam", "t")
        state = self.app.state()
        self.assertEqual(state["flights"][0]["readiness"]["level"], "blocked")
        self.assertNotIn("secret note", json.dumps(state))
        self.assertEqual(self.call("GET", "/api/fleet/options")[1],
                         {"drones": ["Quad A"], "people": []})

    def test_private_files_are_not_served(self):
        self.app.passcode.set("hangar-42")
        for path in ("/static/../data/passcode.json", "/data/passcode.json", "/data/fleet.json"):
            self.assertEqual(self.call("GET", path)[0], 404)


if __name__ == "__main__":
    unittest.main()
