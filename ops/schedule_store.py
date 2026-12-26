"""Flight schedule store: the server's JSON file is the source of truth."""
import glob
import json
import os
import re
import secrets
import tempfile
import threading
import time
import unicodedata
from datetime import date

MAX_TEXT = 120
MAX_FLIGHTS = 500
TEXT_FIELDS = ("drone", "mission", "pilot", "observer")
REQUIRED_TEXT = ("drone", "mission", "pilot")
FIELDS = ("date", "startTime", "endTime") + TEXT_FIELDS
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class ScheduleUnavailable(Exception):
    """The store could not be read, so it will not be changed piecemeal."""


def _check_date(value):
    if not isinstance(value, str) or not _DATE.match(value):
        raise ValueError("date must be YYYY-MM-DD")
    try:
        date(int(value[:4]), int(value[5:7]), int(value[8:]))
    except ValueError:
        raise ValueError("date is not a real date") from None
    return value


def _check_time(value, name):
    if value is None or value == "":
        return ""
    if not isinstance(value, str) or not _TIME.match(value):
        raise ValueError("%s must be HH:MM or empty" % name)
    return value


def _check_text(value, name):
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValueError("%s must be text" % name)
    value = value.strip()
    if len(value) > MAX_TEXT:
        raise ValueError("%s is longer than %d characters" % (name, MAX_TEXT))
    if any(unicodedata.category(ch) in ("Cc", "Cs") for ch in value):
        raise ValueError("%s contains control characters" % name)
    if not value and name in REQUIRED_TEXT:
        raise ValueError("%s is required" % name)
    return value


def validate(flight):
    """Strict check for new and edited flights. Returns a clean copy without id."""
    if not isinstance(flight, dict):
        raise ValueError("flight must be an object")
    out = {"date": _check_date(flight.get("date"))}
    for name in ("startTime", "endTime"):
        out[name] = _check_time(flight.get(name), name)
    for name in TEXT_FIELDS:
        out[name] = _check_text(flight.get(name), name)
    return out


def normalise(flight):
    """Lenient reading of legacy entries. Only an unusable date is rejected.

    A time that cannot be read becomes empty, which assess reports as UNKNOWN.
    """
    if not isinstance(flight, dict):
        raise ValueError("flight must be an object")
    out = {"date": _check_date(flight.get("date"))}
    start, end = flight.get("startTime"), flight.get("endTime")
    if not start and not end and isinstance(flight.get("time"), str):
        parts = flight["time"].split("-")
        if len(parts) <= 2:
            start = parts[0].strip()
            end = parts[1].strip() if len(parts) == 2 else ""
    for name, value in (("startTime", start), ("endTime", end)):
        text = value.strip() if isinstance(value, str) else ""
        if re.match(r"^\d:\d\d", text):
            text = "0" + text
        text = text[:5] if re.match(r"^\d\d:\d\d:\d\d$", text) else text
        out[name] = text if _TIME.match(text) else ""
    for name in TEXT_FIELDS:
        value = flight.get(name)
        text = "".join(" " if unicodedata.category(c) in ("Cc", "Cs") else c
                       for c in str(value if value is not None else ""))
        text = text.strip()[:MAX_TEXT]
        out[name] = text or ("Not stated" if name in REQUIRED_TEXT else "")
    return out


def _key(flight):
    return tuple(flight[f] for f in FIELDS)


def _order(flight):
    return (flight["date"], flight["startTime"], flight["endTime"], flight["id"])


def _new_id(taken):
    while True:
        candidate = "f-" + secrets.token_hex(4)
        if candidate not in taken:
            return candidate


class ScheduleStore:
    def __init__(self, path, legacy_path=None):
        self.path = path
        self.error = None
        # Starts from the clock so a restart is seen as a change by open pages.
        self.revision = int(time.time())
        self._lock = threading.RLock()
        self._flights = []
        self._unreadable = False  # file exists but could not be read
        self._load(legacy_path)

    # -- loading

    def _load(self, legacy_path):
        if os.path.exists(self.path):
            try:
                with open(self.path, "rb") as handle:
                    raw = handle.read()
            except OSError:
                self._unreadable = True
                self.error = "Schedule file cannot be read"
                return
            try:
                entries = json.loads(raw.decode("utf-8-sig"))
                if not isinstance(entries, list):
                    raise ValueError("not a list")
                flights, taken = [], set()
                for entry in entries:
                    flight = normalise(entry)
                    ident = entry.get("id")
                    if not isinstance(ident, str) or not ident or ident in taken:
                        ident = _new_id(taken)
                    taken.add(ident)
                    flight["id"] = ident
                    flights.append(flight)
                self._flights = sorted(flights, key=_order)
            except (ValueError, UnicodeError, RecursionError):
                self._set_aside()
            return
        if glob.glob(glob.escape(self.path) + ".corrupt-*"):
            self.error = ("Schedule file was damaged and set aside. "
                          "Import a backup or clear all to continue")
            return
        if legacy_path and os.path.exists(legacy_path):
            try:
                with open(legacy_path, "rb") as handle:
                    entries = json.loads(handle.read().decode("utf-8-sig"))
                if not isinstance(entries, list):
                    raise ValueError("not a list")
                added, skipped = self.import_list(entries)
                print("imported %d flights from %s (%d skipped)" % (added, legacy_path, skipped))
            except (OSError, ValueError, UnicodeError, RecursionError) as err:
                print("legacy schedule import failed: %s" % err)
                self.error = ("Old schedule file could not be imported. "
                              "Import a backup or clear all to continue")

    def _set_aside(self):
        target = "%s.corrupt-%d" % (self.path, int(time.time()))
        try:
            os.replace(self.path, target)
        except OSError:
            self._unreadable = True
            self.error = "Schedule file is damaged and cannot be moved aside"
            return
        self.error = ("Schedule file was damaged and set aside. "
                      "Import a backup or clear all to continue")

    # -- writing

    def _commit(self, flights):
        """Write first, then change memory, so a failed write changes nothing."""
        flights = sorted(flights, key=_order)
        folder = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(folder, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=folder, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                json.dump(flights, out, indent=1)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temp, self.path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        self._flights = flights
        self.revision += 1

    def _require_healthy(self):
        if self.error:
            raise ScheduleUnavailable(self.error)

    def _require_readable(self):
        if self._unreadable:
            raise ScheduleUnavailable(self.error)

    # -- public

    def list(self):
        with self._lock:
            return [dict(f) for f in self._flights]

    def snapshot(self):
        """(revision, flights) taken together."""
        with self._lock:
            return self.revision, self.list()

    def add(self, flight):
        clean = validate(flight)
        with self._lock:
            self._require_healthy()
            if len(self._flights) >= MAX_FLIGHTS:
                raise ValueError("schedule is full; delete old flights first")
            clean["id"] = _new_id({f["id"] for f in self._flights})
            self._commit(self._flights + [clean])
            return dict(clean)

    def update(self, flight_id, flight):
        clean = validate(flight)
        with self._lock:
            self._require_healthy()
            if not any(f["id"] == flight_id for f in self._flights):
                raise KeyError(flight_id)
            clean["id"] = flight_id
            self._commit([clean if f["id"] == flight_id else f for f in self._flights])
            return dict(clean)

    def delete(self, flight_id):
        with self._lock:
            self._require_healthy()
            kept = [f for f in self._flights if f["id"] != flight_id]
            if len(kept) == len(self._flights):
                raise KeyError(flight_id)
            self._commit(kept)

    def clear(self):
        with self._lock:
            self._require_readable()
            self._commit([])
            self.error = None

    def import_list(self, flights):
        """Add legacy entries. Duplicates and entries with no usable date are skipped."""
        if not isinstance(flights, list):
            raise ValueError("import needs a list of flights")
        with self._lock:
            self._require_readable()
            current = list(self._flights)
            keys = {_key(f) for f in current}
            taken = {f["id"] for f in current}
            added = skipped = 0
            for entry in flights:
                try:
                    clean = normalise(entry)
                except ValueError:
                    skipped += 1
                    continue
                if _key(clean) in keys:
                    skipped += 1
                    continue
                if len(current) >= MAX_FLIGHTS:
                    raise ValueError("import would exceed %d flights" % MAX_FLIGHTS)
                keys.add(_key(clean))
                clean["id"] = _new_id(taken)
                taken.add(clean["id"])
                current.append(clean)
                added += 1
            if self.error and flights and not added:
                raise ValueError("nothing usable to import")
            self._commit(current)
            self.error = None
            return added, skipped
