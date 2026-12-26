"""Ops wall server: wall page, editor and API. Python 3.9+ standard library only."""
import argparse
import getpass
import ipaddress
import json
import os
import socket
import sys
import threading
import traceback
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlsplit

import fleet
import schedule_store
import sources

try:  # the server still serves NO DATA if these cannot be imported
    import assess
except Exception:
    traceback.print_exc()
    assess = None
try:
    import verify
except Exception:
    traceback.print_exc()
    verify = None

OPS_DIR = os.path.dirname(os.path.abspath(__file__))
MAX_REQUEST = 64 * 1024
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg",
        ".gif": "image/gif", ".ico": "image/x-icon", ".woff2": "font/woff2"}
RECORD_EVERY_S = 600


def utcnow():
    return datetime.now(timezone.utc)


def image_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def lan_ip():
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("10.255.255.255", 1))  # no packet is sent for UDP connect
        address = probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()
    return None if address.startswith("127.") else address


class App:
    """Everything the request handler needs. Tests inject fakes."""

    def __init__(self, config, config_dir, data_dir, manager=None, store=None,
                 assess_module=None, verify_module=None, static_dir=None, clock=utcnow):
        self.config = config
        self.config_dir = config_dir
        self.data_dir = data_dir
        self.clock = clock
        os.makedirs(data_dir, exist_ok=True)
        self.manager = manager or sources.SourceManager(config, data_dir)
        self.store = store or schedule_store.ScheduleStore(
            os.path.join(data_dir, "schedule.json"), legacy_schedule())
        self.fleet = fleet.FleetStore(os.path.join(data_dir, "fleet.json"))
        self.passcode = fleet.Passcode(os.path.join(data_dir, "passcode.json"))
        self.assess = assess_module or assess
        self.verify = verify_module or verify
        self.static_dir = os.path.realpath(static_dir or os.path.join(OPS_DIR, "static"))
        self.port = (config.get("server") or {}).get("port", 8080)
        self._bias = (None, None)
        self._stop = threading.Event()

    # -- background work

    def start(self):
        self.manager.start()
        threading.Thread(target=self._record_loop, daemon=True).start()

    def stop(self):
        self._stop.set()
        self.manager.stop()

    def record(self, now):
        if self.verify is None:
            return
        try:
            self.verify.record(self.data_dir, self.manager.snapshot(now), now)
        except Exception:
            traceback.print_exc()

    def _record_loop(self):
        seen, last = None, None
        while not self._stop.wait(30):
            now = self.clock()
            try:
                snap = self.manager.snapshot(now)
                stamp = (snap["metar"]["fetched_at"], snap["openmeteo"]["fetched_at"])
                if not self.manager.clock_status(now)["ok"]:
                    continue  # do not log forecasts against a wrong clock
            except Exception:
                traceback.print_exc()
                continue
            if stamp != seen and any(stamp) and (
                    last is None or not 0 <= (now - last).total_seconds() < RECORD_EVERY_S):
                seen, last = stamp, now
                self.record(now)

    def bias(self, now):
        if self.verify is None:
            return None
        when, value = self._bias
        if when is not None and 0 <= (now - when).total_seconds() < RECORD_EVERY_S:
            return value
        try:
            value = self.verify.recent_bias(self.data_dir, now)
        except Exception:
            traceback.print_exc()
            value = None
        self._bias = (now, value)
        return value

    # -- files named in the config

    def configured_image(self, value):
        """(bytes, content type) for a configured image that really is one."""
        if not value or not isinstance(value, str):
            return None
        path = os.path.expanduser(value)
        if not os.path.isabs(path):
            path = os.path.join(self.config_dir, path)
        try:
            if os.path.getsize(path) > 10 * 1024 * 1024:
                return None
            with open(path, "rb") as handle:
                data = handle.read()
        except OSError:
            return None
        kind = image_type(data)
        return (data, kind) if kind else None

    def radar(self, now):
        entry = self.manager.snapshot(now)["radar"]
        data = self.manager.radar_bytes()
        if not data or not entry["enabled"] or entry["stale"]:
            return None
        return data

    # -- state

    def _tz(self):
        name = self.config["site"].get("timezone", "America/New_York")
        try:
            return self.assess.local_tz(name)
        except Exception:
            return None

    def _fallback(self, flights, now, reason_text):
        reason = {"code": "assess_error", "severity": "unknown", "text": reason_text,
                  "source": "server", "value": None, "limit": None}
        return {
            "verdict": {"level": "UNKNOWN", "label": "NO DATA", "reasons": [reason],
                        "confidence": {"score": 0, "level": "LOW"},
                        "assessed_at": sources.iso(now)},
            "now": None, "outlook": [], "windows": [],
            "flights": [dict(f, status="SCHEDULED", verdict="UNKNOWN", reasons=[dict(reason)],
                             summary=reason_text, confidence=None, max_wind_kt=None,
                             max_gust_kt=None, max_aloft_kt=None) for f in flights],
            "agreement": {"level": "UNAVAILABLE", "text": "Not available", "rows": []},
        }

    def state(self, now=None):
        now = now or self.clock()
        snap = self.manager.snapshot(now)
        clock = self.manager.clock_status(now)
        tz = self._tz()
        _, flights = self.store.snapshot()
        schedule_error = self.store.error
        if schedule_error:
            flights = []
        bias = self.bias(now)
        try:
            result = self.assess.assess(snap, [dict(f) for f in flights], self.config, now,
                                        bias=bias, clock_ok=clock["ok"])
            result = {k: result[k] for k in
                      ("verdict", "now", "outlook", "windows", "flights", "agreement")}
            json.dumps(result, allow_nan=False)  # must be servable
        except Exception:
            traceback.print_exc()
            result = self._fallback(flights, now, "Assessment failed on the server")

        def data(source_id):
            return snap[source_id]["data"] or {}

        def section(build, empty):
            try:
                return build()
            except Exception:
                traceback.print_exc()
                return empty

        offset = None
        if tz is not None:
            offset = int(now.astimezone(tz).utcoffset().total_seconds() // 60)
        site = self.config["site"]
        state = {
            "schema": 2,
            "generated_at": sources.iso(now),
            "clock": {"ok": clock["ok"], "utc_offset_min": offset, "note": clock["note"]},
            "site": {k: site.get(k) for k in ("name", "lat", "lon", "timezone", "team_name")},
            "limits": dict(self.config.get("limits") or {}),
            "sources": {sid: {k: v for k, v in entry.items() if k != "data"}
                        for sid, entry in snap.items()},
            "schedule_error": schedule_error,
            "bias": bias,
            "observations": {"primary": data("metar").get("primary"),
                             "stations": data("metar").get("stations", [])},
            "taf": data("taf").get("items", []),
            "pireps": section(lambda: self._pireps(data("pirep"), now), []),
            "alerts": section(lambda: self._alerts(data("alerts"), now), []),
            "tfrs": section(lambda: [t for t in data("tfr").get("items", [])
                                     if t["contains_site"] or t["manual_check"]
                                     or (t["distance_nm"] is not None
                                         and t["distance_nm"] <= sources.TFR_KEEP_NM)], []),
            "hazards": section(lambda: [h for h in data("hazards").get("items", [])
                                        if sources.need_time(h["valid_to"]) >= now], []),
            "kp": section(lambda: self._kp(data("kp"), now), None),
            "airspace": self._airspace(snap["airspace"], now, tz),
            "counter": section(lambda: self._counter(tz), None),
            "links": self._links(now),
            "procedures": [{"title": p.get("title"), "lines": p.get("lines", [])}
                           for p in self.config.get("procedures") or []
                           if p.get("verified") is True],
            "attribution": self._attribution(),
        }
        state.update(result)
        self._add_fleet(state, now, tz, clock["ok"])
        return state

    def _add_fleet(self, state, now, tz, clock_ok):
        """Readiness sits beside the weather verdict and never changes it."""
        data = self.fleet.snapshot()
        error = self.fleet.error
        if not error and not clock_ok:
            error = "Clock not verified, expiry dates cannot be checked"
        setup = bool(error) or fleet.is_set_up(data)
        block = {"setup": setup, "error": error}
        if setup and not error:
            limits = self.config.get("fleet") or {}
            try:
                block.update(fleet.summary(
                    data, now.astimezone(tz or timezone.utc).date(),
                    int(limits.get("warn_days", fleet.WARN_DAYS)),
                    int(limits.get("urgent_days", fleet.URGENT_DAYS)),
                    self.config.get("authorization")))
            except Exception:
                traceback.print_exc()
                error = block["error"] = "Fleet records could not be checked"
        state["fleet"] = block
        flights = []
        for flight in state["flights"]:
            if error:
                ready = {"level": "unknown", "flags": [{"level": "unknown", "text": error}]}
            elif setup:
                ready = fleet.flight_readiness(data, flight, self.config.get("authorization"))
            else:
                ready = None
            flights.append(dict(flight, readiness=ready))
        state["flights"] = flights

    def _pireps(self, payload, now):
        out = []
        for item in sorted(payload.get("items", []), key=lambda p: p["t"], reverse=True):
            altitude = item.get("alt_ft_msl")
            out.append(dict(item, age_s=int((now - sources.need_time(item["t"])).total_seconds()),
                            low_alt=altitude is not None and altitude <= 2000))
        return out

    def _alerts(self, payload, now):
        out = []
        for alert in payload.get("items", []):
            end = sources.parse_time(alert.get("ends") or alert.get("expires"))
            if end is None or end >= now:
                out.append(alert)
        return out

    def _kp(self, payload, now):
        series = payload.get("series")
        if not series:
            return None
        current, upcoming, shown = None, [], []
        for point in series:
            start = sources.need_time(point["t"])
            if start <= now < start + timedelta(hours=3):
                current = point["kp"]
            if start + timedelta(hours=3) > now and start < now + timedelta(hours=24):
                upcoming.append(point["kp"])
            if now - timedelta(hours=24) <= start <= now + timedelta(hours=72):
                shown.append(point)
        return {"current": current, "max_24h": max(upcoming) if upcoming else None,
                "series": shown}

    def _airspace(self, source, now, tz):
        config = self.config.get("authorization") or {}
        reference = str(config.get("reference") or "").strip()
        expires = str(config.get("expires") or "").strip()
        today = now.astimezone(tz or timezone.utc).date()
        status, text = "NOT_AUTHORIZED", "NOT AUTHORIZED / UNVERIFIED"
        if reference and expires:
            try:
                until = date.fromisoformat(expires)
            except ValueError:
                pass
            else:
                if until >= today:
                    status = "ON_FILE"
                    text = "Authorization on file (%s, expires %s)" % (reference, expires)
                else:
                    status = "EXPIRED"
                    text = "AUTHORIZATION EXPIRED %s" % expires

        data = source["data"]
        restricted = facility = None
        restrictions = []
        if data:
            restrictions = data.get("restrictions", [])
            facility = data.get("facility")
            restricted = bool(restrictions)
        facility = facility or {}
        known = data is not None and not source["stale"]

        parts = []
        for r in restrictions[:2]:
            floor = "SFC" if r.get("floor_ft") == 0 else r.get("floor_ft")
            span = ""
            if r.get("ceiling_ft") is not None:
                span = ", %s-%s ft" % (floor if floor is not None else "?", r["ceiling_ft"])
            parts.append("DoD restriction, %s%s" % (r.get("facility") or "unnamed", span))
        if facility.get("ceiling_ft") is not None:
            laanc = {True: ", LAANC available", False: ", no LAANC"}.get(facility.get("laanc"), "")
            parts.append("UAS ceiling %g ft%s" % (facility["ceiling_ft"], laanc))
        detail = ". ".join(parts)

        if not known:
            level = "red"
            banner = "Airspace data unavailable or out of date: check before flight. " + text
            if detail:
                banner += ". Last known: " + detail
        elif status == "ON_FILE":
            level = "amber"
            banner = "%s. %s, not verified by this screen" % (
                "Restricted airspace" if restricted else "Check airspace",
                text)
        else:
            level = "red"
            banner = "%s: %s" % (text, detail or "no restriction found in FAA data, check B4UFLY")
        return {
            "authorization": {"status": status, "reference": reference, "expires": expires,
                              "text": text},
            "restricted": restricted,
            "facility_ceiling_ft": facility.get("ceiling_ft"),
            "airspace_class": facility.get("airspace_class"),
            "laanc": facility.get("laanc"),
            "restrictions": restrictions,
            "banner": {"level": level, "text": banner},
        }

    def _counter(self, tz):
        counter = self.config.get("counter") or {}
        out = {k: counter.get(k) for k in
               ("title", "incident_date", "location", "aircraft", "registration",
                "description", "casualties", "image_caption")}
        out.update(since_utc=None, date_text=None, image_url=None)
        try:
            day = date.fromisoformat(counter.get("incident_date") or "")
        except ValueError:
            day = None
        if day:
            out["date_text"] = "%s %d, %d" % (day.strftime("%B"), day.day, day.year)
            if tz is not None:
                out["since_utc"] = sources.iso(datetime(day.year, day.month, day.day, tzinfo=tz))
        if self.configured_image(counter.get("image")):
            out["image_url"] = "/assets/incident"
        return out

    def _links(self, now):
        editor = (self.config.get("server") or {}).get("editor_url")
        if not editor:
            address = lan_ip()
            editor = "http://%s:%d/editor" % (address, self.port) if address else None
        return {"editor_url": editor,
                "logo_url": "/assets/logo" if self.configured_image(self.config.get("logo")) else None,
                "radar_url": "/api/radar.gif" if self.radar(now) else None}

    def _attribution(self):
        openmeteo = (self.config.get("sources") or {}).get("openmeteo") or {}
        out = []
        if openmeteo.get("enabled", True):
            line = "Weather data by Open-Meteo.com (CC BY 4.0)"
            if openmeteo.get("license_confirmed") is not True:
                line += ". Open-Meteo licence unconfirmed"
            out.append(line)
        out.append("NOAA / NWS / AWC / SWPC, FAA")
        return out

    # -- request policy

    def host_allowed(self, host):
        """Refuse unknown host names on writes, which blocks DNS rebinding."""
        try:
            name = urlsplit("//" + host).hostname or ""
        except ValueError:
            return False
        try:
            ipaddress.ip_address(name)
            return True
        except ValueError:
            pass
        name = name.rstrip(".").lower()
        if name and ("." not in name or name.endswith((".local", ".localhost"))):
            return True
        server = self.config.get("server") or {}
        allowed = [str(h).lower() for h in server.get("allowed_hosts") or []]
        if server.get("editor_url"):
            allowed.append(urlsplit(server["editor_url"]).hostname or "")
        return name in allowed


def legacy_schedule():
    """The old schedule file: in this checkout, or where install.sh put it."""
    for path in (os.path.join(OPS_DIR, "..", "flight-schedule", "schedule.json"),
                 os.path.expanduser("~/flight-schedule/schedule.json")):
        if os.path.isfile(path):
            return path
    return None


class Handler(BaseHTTPRequestHandler):
    server_version = "drone-ops-dashboard/2.0"
    sys_version = ""
    timeout = 20  # a stalled client cannot hold a thread for ever

    @property
    def app(self):
        return self.server.app

    def log_message(self, fmt, *args):
        pass

    def log_error(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # -- replies

    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def reply_json(self, status, value):
        self.reply(status, json.dumps(value, allow_nan=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def fail(self, status, message):
        self.close_connection = True
        self.reply_json(status, {"error": message})

    def refuse(self, status, message):
        """Read a modest unread body first, so the client gets the reply instead of a reset."""
        length = self.headers.get("Content-Length", "")
        remaining = min(int(length), 4 * MAX_REQUEST) if length.isascii() and length.isdigit() else 0
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 8192))
            if not chunk:
                break
            remaining -= len(chunk)
        self.fail(status, message)

    def guarded(self, action):
        try:
            action()
        except (BrokenPipeError, ConnectionError, socket.timeout):
            self.close_connection = True
        except Exception:
            traceback.print_exc()
            try:
                self.fail(500, "internal error")
            except OSError:
                pass

    # -- reads

    def do_GET(self):
        self.guarded(self.route_get)

    def do_HEAD(self):
        self.guarded(self.route_get)

    def route_get(self):
        path = urlsplit(self.path).path
        app = self.app
        if path == "/api/health":
            return self.reply_json(200, {"ok": True})
        if path == "/api/state":
            return self.reply_json(200, app.state())
        if path == "/api/schedule":
            revision, flights = app.store.snapshot()
            body = {"revision": revision, "flights": flights}
            if app.store.error:
                body["error"] = app.store.error
            return self.reply_json(200, body)
        if path == "/api/fleet/options":
            if not app.host_allowed(self.headers.get("Host", "")):
                return self.fail(403, "unrecognised host name; add it to server.allowed_hosts")
            data = app.fleet.snapshot()
            return self.reply_json(200, {
                "drones": [d["name"] for d in data["drones"]],
                "people": [p["name"] for p in data["people"]]})
        if path == "/api/fleet":
            if not self.authorised():
                return
            body = app.fleet.snapshot()
            body["error"] = app.fleet.error
            return self.reply_json(200, body)
        if path == "/api/radar.gif":
            data = app.radar(app.clock())
            return self.reply(200, data, "image/gif") if data else self.fail(404, "not found")
        if path in ("/assets/logo", "/assets/incident"):
            value = (app.config.get("logo") if path.endswith("logo")
                     else (app.config.get("counter") or {}).get("image"))
            image = app.configured_image(value)
            return self.reply(200, *image) if image else self.fail(404, "not found")
        if path == "/":
            return self.static("wall.html")
        if path == "/editor":
            return self.static("editor.html")
        if path == "/fleet":
            return self.static("fleet.html")
        if path.startswith("/static/"):
            return self.static(path[len("/static/"):])
        return self.fail(404, "not found")

    def static(self, relative):
        relative = unquote(relative)
        parts = relative.split("/")
        if any(not p or p.startswith(".") or "\\" in p or ":" in p or "\0" in p for p in parts):
            return self.fail(404, "not found")
        root = self.app.static_dir
        full = os.path.realpath(os.path.join(root, *parts))
        kind = MIME.get(os.path.splitext(full)[1].lower())
        if not full.startswith(root + os.sep) or kind is None or not os.path.isfile(full):
            return self.fail(404, "not found")
        with open(full, "rb") as handle:
            body = handle.read()
        self.reply(200, body, kind)

    # -- fleet

    def authorised(self):
        """Check host and passcode. Replies itself on refusal; any body is already read."""
        if not self.app.host_allowed(self.headers.get("Host", "")):
            self.fail(403, "unrecognised host name; add it to server.allowed_hosts")
            return False
        given = self.headers.get("X-Fleet-Passcode") or ""
        try:
            given = unquote(given, errors="strict")
        except UnicodeError:
            given = ""
        result = self.app.passcode.check(given, self.client_address[0])
        if result == "ok":
            return True
        status, message = {
            "unset": (503, "no passcode set. On the Pi run: python3 server.py --set-passcode"),
            "locked": (429, "too many wrong tries, wait a minute"),
        }.get(result, (401, "wrong passcode"))
        self.fail(status, message)
        return False

    def route_fleet(self, path, body):
        parts = path[len("/api/fleet/"):].split("/")
        kind = parts[0]
        ident = unquote(parts[1]) if len(parts) == 2 else None
        store, method = self.app.fleet, self.command
        when = sources.iso(self.app.clock())
        try:
            if len(parts) <= 2 and isinstance(body, dict):
                if method == "POST" and ident is None:
                    record = store.save(kind, body.get("record"), body.get("by"), when)
                    return self.reply_json(201, {"record": record})
                if method == "PUT" and ident:
                    record = store.save(kind, body.get("record"), body.get("by"), when, ident,
                                        body.get("version"))
                    return self.reply_json(200, {"record": record})
                if method == "DELETE" and ident:
                    store.delete(kind, ident, body.get("by"), when, body.get("version"))
                    return self.reply_json(200, {})
        except ValueError as err:
            return self.fail(400, str(err))
        except KeyError:
            return self.fail(404, "no such record")
        except fleet.FleetConflict as err:
            return self.fail(409, str(err))
        except fleet.FleetUnavailable as err:
            return self.fail(503, str(err))
        except OSError:
            traceback.print_exc()
            return self.fail(500, "could not save the records")
        return self.fail(404, "not found")

    # -- writes

    def do_POST(self):
        self.guarded(self.route_write)

    do_PUT = do_POST
    do_DELETE = do_POST

    def read_body(self):
        """Parsed JSON body, or None after an error reply has been sent."""
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if not self.app.host_allowed(host):
            return self.refuse(403, "unrecognised host name; add it to server.allowed_hosts")
        if origin is not None and urlsplit(origin).netloc.lower() != host.lower():
            return self.refuse(403, "cross-origin request refused")
        kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if kind != "application/json":
            return self.refuse(415, "Content-Type must be application/json")
        length = self.headers.get("Content-Length", "")
        if self.headers.get("Transfer-Encoding") or not (length.isascii() and length.isdigit()):
            return self.fail(411, "Content-Length required")
        if int(length) > MAX_REQUEST:
            return self.refuse(413, "request body too large")
        raw = self.rfile.read(int(length))
        if len(raw) != int(length):
            return self.fail(400, "incomplete request body")
        try:
            return (json.loads(raw.decode("utf-8")),)
        except (ValueError, UnicodeError, RecursionError):
            return self.fail(400, "body is not valid JSON")

    def route_write(self):
        wrapped = self.read_body()
        if wrapped is None:
            return
        body = wrapped[0]
        path = urlsplit(self.path).path
        if path.startswith("/api/fleet/"):
            if self.authorised():
                self.route_fleet(path, body)
            return
        store = self.app.store
        method = self.command
        ident = None
        if path.startswith("/api/flights/"):
            ident = unquote(path[len("/api/flights/"):])
        try:
            if method == "POST" and path == "/api/flights":
                flight = store.add(body)
                return self.reply_json(201, {"revision": store.revision, "flight": flight})
            if method == "POST" and path == "/api/flights/clear":
                if not isinstance(body, dict) or body.get("confirm") != "CLEAR":
                    return self.fail(400, 'send {"confirm": "CLEAR"} to clear the schedule')
                store.clear()
                return self.reply_json(200, {"revision": store.revision})
            if method == "POST" and path == "/api/flights/import":
                added, skipped = store.import_list(body)
                return self.reply_json(200, {"revision": store.revision, "added": added,
                                             "skipped": skipped})
            if method == "PUT" and ident:
                flight = store.update(ident, body)
                return self.reply_json(200, {"revision": store.revision, "flight": flight})
            if method == "DELETE" and ident:
                store.delete(ident)
                return self.reply_json(200, {"revision": store.revision})
        except ValueError as err:  # messages written by schedule_store
            return self.fail(400, str(err))
        except KeyError:
            return self.fail(404, "no such flight")
        except schedule_store.ScheduleUnavailable as err:
            return self.fail(503, str(err))
        except OSError:
            traceback.print_exc()
            return self.fail(500, "could not save the schedule")
        return self.fail(404, "not found")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, app):
        super().__init__(address, Handler)
        self.app = app


def load_config(path):
    with open(path, "r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Drone ops wall server")
    parser.add_argument("--config", default=os.path.join(OPS_DIR, "config.json"))
    parser.add_argument("--data", default=os.path.join(OPS_DIR, "data"))
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int)
    parser.add_argument("--set-passcode", action="store_true",
                        help="set the passcode for fleet records, then exit")
    args = parser.parse_args(argv)
    if args.set_passcode:
        first = getpass.getpass("New fleet passcode (6 or more characters): ")
        if getpass.getpass("Type it again: ") != first:
            raise SystemExit("The two did not match. Nothing changed.")
        try:
            fleet.Passcode(os.path.join(args.data, "passcode.json")).set(first)
        except ValueError as err:
            raise SystemExit(str(err))
        print("Passcode set.")
        return
    config = load_config(args.config)
    if args.port:
        config.setdefault("server", {})["port"] = args.port
    app = App(config, os.path.dirname(os.path.abspath(args.config)), args.data)
    server = Server((args.host, app.port), app)
    app.start()
    print("ops wall on http://localhost:%d/  (editor at /editor)" % app.port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        server.server_close()


if __name__ == "__main__":
    main()
