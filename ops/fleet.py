"""Fleet readiness and expiry tracking: record store, passcode and rules.

Records live in the data folder (ignored by Git). Readiness is separate from
the weather verdict. Anything not recorded is reported as unknown, never ready.
"""
import glob
import hashlib
import hmac
import json
import os
import secrets
import tempfile
import threading
import time
import unicodedata
from datetime import date

KINDS = ("drones", "batteries", "people", "program")
MAX_RECORDS = 200
MAX_TEXT = 80
MAX_NOTE = 200
MAX_ITEMS = 10
MAX_HISTORY = 500
WARN_DAYS = 60
URGENT_DAYS = 30
MIN_PASSCODE = 6
ITERATIONS = 200000

DRONE_STATUS = ("ready", "limited", "down")
BATTERY_CONDITION = ("in_service", "damaged", "retired")

# Flight flag levels, worst first.
FLAG_RANK = {"blocked": 3, "unknown": 2, "check": 1, "ok": 0}
# Panel line order, most serious first.
ITEM_RANK = {"expired": 0, "down": 1, "urgent": 2, "limited": 3, "soon": 4, "unknown": 5}


class FleetUnavailable(Exception):
    pass


class FleetConflict(Exception):
    """The record changed after the caller read it."""


# ---------------------------------------------------------------- validation

def _text(value, name, limit=MAX_TEXT, required=False):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("%s must be text" % name)
    value = " ".join(value.split())
    if len(value) > limit:
        raise ValueError("%s is longer than %d characters" % (name, limit))
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in value):
        raise ValueError("%s contains control characters" % name)
    if required and not value:
        raise ValueError("%s is required" % name)
    return value


def _date(value, name):
    if value is None or value == "":
        return ""
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise ValueError("%s must be a real date (YYYY-MM-DD) or empty" % name)


def _count(value, name):
    if value is None or value == "":
        return None
    if isinstance(value, str) and value.isascii() and value.isdigit():
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100000:
        raise ValueError("%s must be a whole number" % name)
    return value


def _choice(value, name, allowed):
    if value not in allowed:
        raise ValueError("%s must be one of: %s" % (name, ", ".join(allowed)))
    return value


def validate(kind, record):
    if kind not in KINDS:
        raise KeyError(kind)
    if not isinstance(record, dict):
        raise ValueError("record must be an object")
    out = {"name": _text(record.get("name"), "name", required=True)}
    if kind == "drones":
        out["status"] = _choice(record.get("status"), "status", DRONE_STATUS)
        out["note"] = _text(record.get("note"), "note", MAX_NOTE)
        if out["status"] != "ready" and not out["note"]:
            raise ValueError("say why in the note when a drone is limited or down")
        out["registration_expires"] = _date(record.get("registration_expires"), "registration expiry")
        out["maintenance_due"] = _date(record.get("maintenance_due"), "maintenance due")
    elif kind == "batteries":
        out["condition"] = _choice(record.get("condition"), "condition", BATTERY_CONDITION)
        out["cycles"] = _count(record.get("cycles"), "cycles")
        out["cycle_limit"] = _count(record.get("cycle_limit"), "cycle limit")
        out["note"] = _text(record.get("note"), "note", MAX_NOTE)
    elif kind == "people":
        items = record.get("items") or []
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise ValueError("a person can hold at most %d items" % MAX_ITEMS)
        out["items"] = []
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("each item must be an object")
            out["items"].append({"label": _text(item.get("label"), "item name", required=True),
                                 "expires": _date(item.get("expires"), "item expiry")})
    else:
        out["expires"] = _date(record.get("expires"), "expiry")
    return out


def key(name):
    return " ".join(str(name or "").split()).casefold()


# ---------------------------------------------------------------- store

def _write_json(path, value):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(value, out, indent=1)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)


def _empty():
    data = {kind: [] for kind in KINDS}
    data["history"] = []
    return data


class FleetStore:
    def __init__(self, path):
        self.path = path
        self.error = None
        self.revision = int(time.time())
        self._lock = threading.RLock()
        self._data = _empty()
        self._load()

    def _load(self):
        if not os.path.exists(self.path):
            if glob.glob(glob.escape(self.path) + ".corrupt-*"):
                self.error = "Fleet records were damaged and set aside. Restore a backup"
            return
        try:
            with open(self.path, "rb") as handle:
                raw = handle.read()
        except OSError:
            self.error = "Fleet records cannot be read"
            return
        try:
            stored = json.loads(raw.decode("utf-8-sig"))
            data = _empty()
            for kind in KINDS:
                for entry in stored[kind]:
                    record = validate(kind, entry)
                    record["id"] = str(entry["id"])
                    record["version"] = int(entry.get("version", 1))
                    data[kind].append(record)
            data["history"] = [h for h in stored.get("history", []) if isinstance(h, dict)]
            self._data = data
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            try:
                os.replace(self.path, "%s.corrupt-%d" % (self.path, int(time.time())))
            except OSError:
                pass
            self.error = "Fleet records were damaged and set aside. Restore a backup"

    def snapshot(self):
        with self._lock:
            data = json.loads(json.dumps(self._data))
            data["revision"] = self.revision
            return data

    def _commit(self, data, by, action, kind, name, detail, when):
        entry = {"t": when, "by": by, "action": action, "kind": kind, "name": name, "detail": detail}
        data["history"] = ([entry] + data["history"])[:MAX_HISTORY]
        _write_json(self.path, data)
        self._data = data
        self.revision += 1

    def _copy(self):
        if self.error:
            raise FleetUnavailable(self.error)
        return json.loads(json.dumps(self._data))

    def save(self, kind, record, by, when, record_id=None, version=None):
        """Add (record_id None) or replace one record. Returns it.

        A change must name the version it was based on, so an old form cannot
        undo a newer change (for example returning a grounded drone to ready).
        """
        clean = validate(kind, record)
        by = _text(by, "your name", required=True)
        with self._lock:
            data = self._copy()
            rows = data[kind]
            old = None
            if record_id is not None:
                old = next((r for r in rows if r["id"] == record_id), None)
                if old is None:
                    raise KeyError(record_id)
                _check_version(old, version)
            elif len(rows) >= MAX_RECORDS:
                raise ValueError("that list is full")
            if any(key(r["name"]) == key(clean["name"]) and r is not old for r in rows):
                raise ValueError("there is already a record with that name")
            clean["id"] = record_id or "%s-%s" % (kind[0], secrets.token_hex(4))
            clean["version"] = 1 if old is None else old["version"] + 1
            if old is None:
                rows.append(clean)
            else:
                rows[rows.index(old)] = clean
            rows.sort(key=lambda r: key(r["name"]))
            self._commit(data, by, "added" if old is None else "changed", kind,
                         clean["name"], _changes(old, clean), when)
            return dict(clean)

    def delete(self, kind, record_id, by, when, version=None):
        if kind not in KINDS:
            raise KeyError(kind)
        by = _text(by, "your name", required=True)
        with self._lock:
            data = self._copy()
            old = next((r for r in data[kind] if r["id"] == record_id), None)
            if old is None:
                raise KeyError(record_id)
            _check_version(old, version)
            data[kind].remove(old)
            self._commit(data, by, "removed", kind, old["name"], "", when)


def _check_version(record, version):
    if version != record["version"]:
        raise FleetConflict("someone else changed %s. Check it and try again" % record["name"])


def _changes(old, new):
    parts = []
    for field, value in new.items():
        if field in ("id", "version") or (old is not None and old.get(field) == value):
            continue
        if field == "items":
            value = "; ".join("%s %s" % (i["label"], i["expires"] or "no date") for i in value)
        if old is None and value in ("", None, []):
            continue
        parts.append("%s: %s" % (field.replace("_", " "), "cleared" if value in ("", None) else value))
    return ", ".join(parts)[:400]


# ---------------------------------------------------------------- passcode

class Passcode:
    """Salted hash on disk. Editing stays disabled until one is set."""

    MAX_FAILS = 5
    LOCK_S = 60

    def __init__(self, path, clock=time.monotonic):
        self.path = path
        self._clock = clock
        self._lock = threading.Lock()
        self._fails = {}

    def _stored(self):
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                value = json.load(handle)
            return bytes.fromhex(value["salt"]), bytes.fromhex(value["hash"]), int(value["iterations"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def is_set(self):
        return self._stored() is not None

    def set(self, passcode):
        if len(passcode) < MIN_PASSCODE:
            raise ValueError("passcode needs at least %d characters" % MIN_PASSCODE)
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", passcode.encode("utf-8"), salt, ITERATIONS)
        _write_json(self.path, {"salt": salt.hex(), "hash": digest.hex(), "iterations": ITERATIONS})

    def check(self, passcode, client):
        """'ok', 'wrong', 'locked' or 'unset'. One check at a time slows guessing."""
        with self._lock:
            stored = self._stored()
            if stored is None:
                return "unset"
            now = self._clock()
            count, since = self._fails.get(client, (0, now))
            if count >= self.MAX_FAILS:
                if now - since < self.LOCK_S:
                    return "locked"
                count = 0
            salt, digest, iterations = stored
            given = hashlib.pbkdf2_hmac("sha256", (passcode or "").encode("utf-8", "replace"),
                                        salt, iterations)
            if hmac.compare_digest(given, digest):
                self._fails.pop(client, None)
                return "ok"
            if len(self._fails) > 1000:
                self._fails.clear()
            self._fails[client] = (count + 1, now)
            return "wrong"


# ---------------------------------------------------------------- rules

def expiry(expires, today, warn=WARN_DAYS, urgent=URGENT_DAYS):
    """(level, days left). Valid through the expiry date itself."""
    try:
        until = date.fromisoformat(expires or "")
    except ValueError:
        return "unknown", None
    days = (until - today).days
    if days < 0:
        return "expired", days
    if days <= urgent:
        return "urgent", days
    if days <= warn:
        return "soon", days
    return "ok", days


def initials(name):
    return "".join(word[0].upper() + "." for word in str(name).split()[:3])


def _short(value, today):
    d = date.fromisoformat(value)
    year = "" if d.year == today.year else " %d" % d.year
    return "%s %d%s" % (d.strftime("%b"), d.day, year)


def _expiry_text(subject, value, level, days, today):
    if level == "unknown":
        return "%s: date not recorded" % subject
    # Short on purpose: the wall tags each line EXPIRED, URGENT or SOON.
    if level == "expired":
        return "%s, %s" % (subject, _short(value, today))
    if days == 0:
        return "%s: today" % subject
    return "%s: %d day%s" % (subject, days, "" if days == 1 else "s")


def is_set_up(data):
    return any(data.get(kind) for kind in KINDS)


def summary(data, today, warn=WARN_DAYS, urgent=URGENT_DAYS, authorization=None):
    """What the wall shows: counts plus exceptions only. No full names or notes."""
    items = []
    counts = {"ready": 0, "limited": 0, "down": 0, "unconfirmed": 0}
    missing = 0

    def dated(subject, value):
        nonlocal missing
        level, days = expiry(value, today, warn, urgent)
        if level == "unknown":
            missing += 1
        elif level != "ok":
            items.append({"level": level, "text": _expiry_text(subject, value, level, days, today),
                          "days": days})
        return level

    for drone in data.get("drones", []):
        name = drone["name"]
        registration = dated("%s registration" % name, drone.get("registration_expires"))
        due, days = expiry(drone.get("maintenance_due"), today, warn, urgent)
        if due == "unknown":
            missing += 1
        elif due == "expired":
            items.append({"level": "urgent", "days": days,
                          "text": "%s maintenance overdue, %s" % (name, _short(drone["maintenance_due"], today))})
        elif due != "ok":
            items.append({"level": "soon", "days": days,
                          "text": _expiry_text("%s maintenance" % name, drone["maintenance_due"], due, days, today)})
        if drone["status"] == "down" or registration == "expired":
            counts["down"] += 1
        elif drone["status"] == "limited" or due == "expired":
            counts["limited"] += 1
        elif registration == "unknown" or due == "unknown":
            counts["unconfirmed"] += 1
        else:
            counts["ready"] += 1
        if drone["status"] != "ready":
            items.append({"level": drone["status"], "days": None,
                          "text": "%s is %s" % (name, drone["status"].upper())})

    batteries = {"in_service": 0, "damaged": 0, "over_limit": 0}
    for battery in data.get("batteries", []):
        if battery["condition"] == "retired":
            continue
        if battery["condition"] == "damaged":
            batteries["damaged"] += 1
            items.append({"level": "down", "days": None, "text": "%s is DAMAGED" % battery["name"]})
            continue
        cycles, limit = battery.get("cycles"), battery.get("cycle_limit")
        if cycles is None:
            missing += 1
        elif cycles is not None and limit is not None and cycles >= limit:
            batteries["over_limit"] += 1
            items.append({"level": "limited", "days": None,
                          "text": "%s at cycle limit (%d of %d)" % (battery["name"], cycles, limit)})
        else:
            batteries["in_service"] += 1

    if is_set_up(data):
        for kind in ("drones", "people"):
            if not data.get(kind):
                missing += 1
                items.append({"level": "unknown", "days": None, "text": "No %s recorded" % kind})

    for person in data.get("people", []):
        who = initials(person["name"])
        if not person.get("items"):
            missing += 1
        for item in person.get("items", []):
            dated("%s %s" % (who, item["label"]), item["expires"])

    for entry in data.get("program", []):
        dated(entry["name"], entry.get("expires"))
    # The airspace authorization in config.json is tracked too, when entered.
    if authorization and authorization.get("expires"):
        dated("Airspace authorization", authorization["expires"])

    items.sort(key=lambda i: (ITEM_RANK[i["level"]], i["days"] if i["days"] is not None else 0,
                              i["text"]))
    return {"drones": counts, "batteries": batteries, "items": items, "not_recorded": missing}


def flight_readiness(data, flight, authorization=None):
    """Flags for one scheduled flight, judged on the flight's own date."""
    flags = []

    def flag(level, text):
        flags.append({"level": level, "text": text})

    try:
        day = date.fromisoformat(flight.get("date") or "")
    except ValueError:
        return {"level": "unknown", "flags": [{"level": "unknown", "text": "Flight date not readable"}]}

    def find(kind, name):
        return next((r for r in data.get(kind, []) if key(r["name"]) == key(name)), None)

    drone = find("drones", flight.get("drone"))
    if drone is None:
        flag("unknown", "Drone not in fleet records")
    else:
        if drone["status"] == "down":
            flag("blocked", "Drone is DOWN")
        elif drone["status"] == "limited":
            flag("check", "Drone is LIMITED")
        level, _ = expiry(drone.get("registration_expires"), day)
        if level == "expired":
            flag("blocked", "Drone registration expired")
        elif level == "unknown":
            flag("unknown", "Registration date not recorded")
        level, _ = expiry(drone.get("maintenance_due"), day)
        if level == "expired":
            flag("check", "Maintenance due before this flight")
        elif level == "unknown":
            flag("unknown", "Maintenance date not recorded")

    for role, field in (("Pilot", "pilot"), ("Observer", "observer")):
        name = flight.get(field)
        if role == "Observer" and not key(name):
            continue
        record = find("people", name)
        if record is None:
            flag("unknown", "%s not in records" % role)
        elif not record.get("items"):
            flag("unknown", "%s has no certificates recorded" % role)
        for item in (record or {}).get("items", []):
            level, _ = expiry(item["expires"], day)
            if level == "expired":
                flag("blocked", "%s %s expired" % (role, item["label"]))
            elif level == "unknown":
                flag("unknown", "%s %s date not recorded" % (role, item["label"]))

    for entry in data.get("program", []):
        level, _ = expiry(entry.get("expires"), day)
        if level == "expired":
            flag("blocked", "%s expired" % entry["name"])
        elif level == "unknown":
            flag("unknown", "%s date not recorded" % entry["name"])

    if authorization and authorization.get("expires"):
        level, _ = expiry(str(authorization["expires"]).strip(), day)
        if level == "expired":
            flag("blocked", "Airspace authorization expired")
        elif level == "unknown":
            flag("unknown", "Airspace authorization date not readable")

    flags.sort(key=lambda f: -FLAG_RANK[f["level"]])
    return {"level": flags[0]["level"] if flags else "ok", "flags": flags}
