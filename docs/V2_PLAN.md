# Ops Wall v2 plan

The contract for this round. Builders work in parallel: if code and this file disagree, this file wins. `ops/fixtures/state.sample.json` is a worked example of the API.

## 1. Scope

In: one stdlib Python server (wall page, editor, API), background fetchers with age tracking, model winds aloft, 72 h outlook, best windows, per-flight assessment, second-source agreement, forecast verification, airspace and TFR display, Kp, radar, day counter, kiosk deploy files.

Deferred: ADS-B (own RTL-SDR preferred), lightning density, ensemble probabilities, buoy and water data, obstacle site map, SPC outlook, editor authentication, official NOTAM API.

Old folders (`aircraft-counter/`, `weather-dashboard/`, `flight-schedule/`, `scripts/`, `install.sh`) are not touched.

Decisions for the user (ship the default, surface on screen or in README):
- Open-Meteo's free tier is non-commercial only. Default `sources.openmeteo.enabled: true`, `license_confirmed: false`; while false the footer shows "Open-Meteo licence unconfirmed". If disabled there are no winds aloft, so the best possible verdict is UNKNOWN.
- Airspace at the configured point is a DoD 99.7 restriction with a 0 ft UAS facility map ceiling. The screen never implies legal clearance.
- Confirm the configured coordinates are the real flying site (they equal the KNFE METAR station).

## 2. Architecture and ownership

```
fetch threads (sources.py) -> per-source cache (memory + ops/data/cache)
   GET /api/state: snapshot -> assess.assess() (pure) -> server merges -> JSON
   verify.py logs forecast vs METAR in ops/data/, returns recent bias
browser (static/) polls /api/state every 30 s; never reloads
```

| Owner | Files |
|---|---|
| DATA | `ops/server.py`, `ops/sources.py`, `ops/schedule_store.py`, `ops/config.json`, `ops/tests/test_sources.py`, `ops/tests/test_server.py`, plus `ops/.gitignore` (data/), `ops/README.md`, `ops/deploy/` (systemd unit, kiosk script for labwc/Wayland, install notes) |
| FORECAST | `ops/assess.py`, `ops/verify.py`, `ops/tests/test_assess.py`, `ops/tests/test_verify.py` |
| UI | `ops/static/`: `wall.html`, `editor.html`, `css/`, `js/` |

Python 3.9+ stdlib only. Tests: `python -m unittest discover -s ops/tests`; no network in tests (use `ops/fixtures/`). Modules import each other as top-level (`import assess`); tests add `ops/` to `sys.path`. `ThreadingHTTPServer`, timeout on every urlopen (15 s), User-Agent `drone-ops-dashboard/2.0`. No em dash characters anywhere.

Deploy: systemd service with `Restart=always`; kiosk launches Chromium (`chromium` or `chromium-browser`, whichever exists) at `http://localhost:8080/` from labwc autostart, waits for `/api/health` first, hides the cursor, disables blanking. No view rotation by browser relaunch: the single wall page replaces it. Do not assume `zoneinfo` data exists on Windows dev machines (see `local_tz`).

## 3. Safety rules (all builders)

1. Verdicts: `GO`, `CAUTION`, `NOGO`, `UNKNOWN`. Severity order `NOGO > UNKNOWN > CAUTION > GO`. Display: "WX GO", "WX CAUTION", "WX NO-GO", "NO DATA".
2. GO requires every required source enabled, ok to use and not stale, and every required value present. `null` is never 0.
3. A source is stale when `now - data_time > max_age_s` OR `now - fetched_at > max_fetch_age_s` OR never fetched. A failed refresh keeps the last good data (`ok:false`, `error` set); it stays usable until stale. Stale data may be shown, marked with its age, but never supports GO.
4. HTTP 204 from PIREP means success with zero reports. A failed TFR, alert or PIREP fetch never means "none".
5. UI: if `/api/state` fails or `generated_at` is over 90 s old (server-skew corrected), replace the verdict with "NO DATA" and grey all panels. The same if the page's own render throws.
6. UI never computes a verdict. All text goes in through `textContent` or `createElementNS`; no `innerHTML` with data.
7. Clock: if any upstream observation is more than 10 min in the future, or an HTTP `Date` header differs from local time by more than 5 min, `clock.ok=false` and every verdict is UNKNOWN (a Pi has no RTC).
8. If `assess` raises, the server returns `now: null`, verdict UNKNOWN with the reason, empty outlook and windows, flights as UNKNOWN. Never 500 the state.
9. Verdict is weather only. The airspace banner is always visible and separate.

## 4. Thresholds (config `limits`; assess reads them, never hardcodes)

| Factor | CAUTION | NOGO |
|---|---|---|
| Surface sustained or gust (kt) | >= 15 | >= 20 |
| Aloft 260 ft and 400 ft (kt) | >= 15 | >= 20 |
| Scheduled flights: surface sustained (kt) | >= 13 | >= 18 |
| Visibility (SM) | < 5 | < 3 |
| Ceiling, BKN/OVC/VV (ft AGL) | < 1500 | < 900 |
| Precip probability (%) | >= 30 | >= 70 |
| Precip forecast (mm/h) | >= 0.1 | >= 0.5 |
| Observed or forecast wx | BR, HZ | TS, any rain/snow/drizzle/freezing, FG |
| Thunder (NWS weather or TAF) | chance wording | TS |
| CAPE >= 1000 J/kg with precip prob >= 30 | yes | |
| Temperature (C) | < 0 or > 35 | < -10 or > 40 |
| Icing: temp <= 2 C and temp-dewpoint <= 2 C | yes | |
| Density altitude (ft) | >= 3000 | |
| Kp (forecast for that hour) | >= 5 | >= 7 |
| Light | civil twilight | night (unless `allow_night`) |
| PIREP wind <= 3000 ft MSL (or altitude unknown), <= 90 min old, <= 50 nm | >= 15 | >= 20 |
| PIREP moderate turbulence or LLWS, same filter | yes | severe turbulence |
| G-AIRMET/SIGMET polygon over site, valid at that time | LLWS, turb, icing, surface wind (base at or below `hazard_max_base_ft` 3000, or unknown) | convective SIGMET |
| Another current station reports thunderstorm, or wind/gust at the surface NOGO limit | yes | |
| NWS alert overlapping the time | any other alert | Tornado Warning/Watch, Severe Thunderstorm Warning, High Wind Warning, Winter Storm Warning, Ice Storm Warning, Blizzard Warning, Hurricane Warning/Watch, Tropical Storm Warning, Extreme Wind Warning, Flash Flood Warning, Snow Squall Warning, Dust Storm Warning |
| TFR containing site or within 5 nm, or unmapped VA/NC TFR (`manual_check`) | yes (times unknown: "check NOTAM"; applies to "now" and to hours and flights starting within 24 h) | |

590 ft winds are shown but not counted (above the 400 ft ceiling). Low cloud >= 50% with no known ceiling is CAUTION. Unmapped MD/DC TFRs are listed on screen as advisories and do not change the verdict (`limits.tfr_caution_states`). Unmapped TFRs: only types other than `UAS PUBLIC GATHERING` trigger the CAUTION. An unmapped TFR whose id is listed in `limits.tfr_acknowledged` (default empty) is not counted; a TFR that contains the site or is near it always counts.

Required sources for the "now" verdict: `metar, taf, openmeteo, pirep, alerts, tfr, kp, hazards`. For forecast hours and flights: `openmeteo, alerts, tfr, kp, hazards`. `nws_grid`, `openmeteo_models`, `airspace`, `radar` are not required (their absence lowers confidence or shows on the banner).

Every current but incomplete station ahead of the displayed one (at least the primary) is assessed with it. An obscured sky with no height is ceiling 0. Open-Meteo gust, precip and precip probability describe the preceding hour, so hour T takes the row stamped T+1h. Data restored from the disk cache is stale until that source refreshes in the running process.

Required values per forecast hour: surface wind and gust, 260 ft and 400 ft wind, visibility, temperature, precip (mm). Required for "now": a METAR station younger than 75 min with wind speed and visibility, plus the current model hour.

Conservative combination: where METAR, Open-Meteo, NWS grid or TAF give the same quantity, the verdict uses the worst.

**Confidence** (0-100): 100, minus 0.6 per hour of lead (max 40); minus 15 if max-min across sources for surface or 260 ft wind > 4 kt, 30 if > 8 kt (not both); minus 20 if no second source; minus 10 if recent bias magnitude > 3 kt. Any required source stale: 0. `level`: HIGH >= 70, MEDIUM >= 40, LOW.

**Best windows:** runs of consecutive future hours with verdict GO or CAUTION (never UNKNOWN), within one local date, per day for 3 days. Split runs where verdict changes. Rank: GO before CAUTION, then larger `margin_kt` (min over hours of NOGO limit minus worst wind), then confidence, then length. Keep 3 per day.

**Flights:** evaluate every hour overlapping the window; take the worst. Window not fully inside the forecast, or no start/end time: UNKNOWN. End before start means it crosses midnight. Ended flights: `status:"ENDED"`, verdict `null`. In progress or starting within 2 h: also apply the "now" reasons.

## 5. API

All times are UTC ISO 8601 with `Z`, except flight `date`/`startTime`/`endTime` (site local). Unknown is `null`. Winds kt, direction degrees true or `null` (variable: `vrb:true`), heights ft, visibility SM, temperature C.

### GET /api/state

```
{ schema: 2, generated_at,
  clock: {ok, utc_offset_min, note},
  site: {name, lat, lon, timezone, team_name},
  limits: {...},                 config limits, for the UI's limit lines
  sources: { <id>: Source },     ids: metar taf pirep openmeteo openmeteo_models nws_grid alerts tfr kp hazards airspace radar
  verdict: {level, label, reasons:[Reason], confidence:Conf, assessed_at},
  now: {station, observed_at, age_s, wind:Wind, gust_source, vis_sm, ceiling_ft, wx:str|null, temp_c, dewpoint_c,
        altimeter_hpa, density_alt_ft, light,
        sun:{civil_dawn, sunrise, sunset, civil_dusk}},
  outlook: [Hour],               up to 72, from the current hour
  windows: [{date, rank, start, end, verdict, margin_kt, max_wind_kt, max_gust_kt, confidence:Conf, summary}],
  schedule_error: str|null,
  flights: [Flight + {status, verdict, reasons:[Reason], summary, confidence:Conf|null, max_wind_kt, max_gust_kt, max_aloft_kt}],
  agreement: {level:"GOOD"|"FAIR"|"POOR"|"UNAVAILABLE", text, rows:[{source, label, sfc_kt, gust_kt, ft260_kt}]},  next 6 h maxima
  bias: {days, samples, wind_kt, gust_kt, text} | null,      forecast minus observed; positive = over-forecast
  observations: {primary: "KNTU"|null, stations:[Station]},
  taf: [{station, issued_at, valid_from, valid_to, raw, stale, periods:[{from, to, change, prob, wind:Wind, vis_sm, ceiling_ft, wx}]}],
  pireps: [{t, age_s, alt_ft_msl, wdir, wspd, turb, icing, distance_nm, raw, low_alt}],     low_alt: <= 2000 ft
  alerts: [{id, event, severity, headline, onset, ends, expires}],
  tfrs: [{id, type, state, description, distance_nm, contains_site, manual_check}],         only nearby (<= 30 nm) or manual_check
  hazards: [{kind:"airmet"|"sigmet", hazard, severity, valid_from, valid_to, base_ft, top_ft, raw}],   only over site
  kp: {current, max_24h, series:[{t, kp, observed:bool}]} | null,
  airspace: {authorization:{status:"ON_FILE"|"EXPIRED"|"NOT_AUTHORIZED", reference, expires, text},
             restricted:bool|null, facility_ceiling_ft, airspace_class, laanc:bool|null,
             restrictions:[{name, facility, floor_ft, ceiling_ft, reference, contact}], banner:{level:"red"|"amber", text}},
  counter: {title, incident_date, since_utc, date_text, location, aircraft, registration, description, casualties, image_url, image_caption},
  links: {editor_url, logo_url, radar_url},          any may be null
  procedures: [{title, lines:[str]}],                only entries with verified:true in config
  attribution: [str] }

Source = {label, required, enabled, ok, stale, fetched_at, data_time, age_s, max_age_s, max_fetch_age_s, error}
Reason = {code, severity:"caution"|"nogo"|"unknown", text, source, value, limit}     sorted worst first
Conf   = {score, level:"HIGH"|"MEDIUM"|"LOW"}
Wind   = {sfc:{spd, dir, vrb, gust}, ft260:{spd, dir, vrb}, ft400:{...}, ft590:{...}}
Hour   = {t, wind:Wind, vis_sm, ceiling_ft, cloud_pct, cloud_low_pct, precip_prob, precip_mm, temp_c, dewpoint_c,
          density_alt_ft, cape, light:"day"|"civil"|"night", verdict, reasons:[Reason], confidence:Conf}
Station = {id, name, observed_at, age_s, stale, wdir, vrb, wspd, wgst, vis_sm, ceiling_ft, clouds:[{cover, base_ft}],
           wx, temp_c, dewpoint_c, altimeter_hpa, flt_cat, raw}
Flight = {id, date, startTime, endTime, drone, mission, pilot, observer}
```

`reason.text` is short plain English readable on the wall ("Gust 22 kt at surface (limit 20)"). `airspace.banner` is red unless authorization is ON_FILE (then amber: "Restricted airspace. Authorization on file (ref, expires), not verified by this screen"). Unknown airspace data is red.

### Schedule and other endpoints

| Method, path | Body | Response |
|---|---|---|
| GET `/api/schedule` | | `{revision:int, flights:[Flight]}` |
| POST `/api/flights` | Flight without id | 201 `{revision, flight}` |
| PUT `/api/flights/<id>` | Flight without id | 200 `{revision, flight}` |
| DELETE `/api/flights/<id>` | `{}` | 200 `{revision}` |
| POST `/api/flights/clear` | `{"confirm":"CLEAR"}` | 200 `{revision}` |
| POST `/api/flights/import` | array (legacy shape, `time` allowed) | 200 `{revision, added, skipped}` (exact duplicates skipped) |
| GET `/api/health` | | `{ok:true}` |
| GET `/`, `/editor`, `/static/...` | | files from `ops/static/` only, no listing, no traversal |
| GET `/api/radar.gif` | | cached KAKQ loop, 404 if none or older than 30 min |
| GET `/assets/logo`, `/assets/incident` | | configured file if it is a real image, else 404 |

Writes require `Content-Type: application/json`, an `Origin` (if sent) matching `Host`, body <= 64 KB, `date` YYYY-MM-DD, times HH:MM or empty, text <= 120 chars, `drone`, `mission`, `pilot` non-empty. Errors: 4xx `{error:str}`, no exception text. No CORS headers. Store is a JSON array at `ops/data/schedule.json`, written atomically (temp + `os.replace`), under a lock. A corrupt file is renamed aside, never overwritten, and reported in `ScheduleStore.error`; the state then has `flights: []` and `schedule_error` set, and the wall shows "SCHEDULE ERROR" (never "no flights"). First start imports `flight-schedule/schedule.json` if the store does not exist.

Editor: list, add (date defaults to today), edit, delete one, clear all with confirm, success only after a 2xx. Import box accepts pasted legacy JSON (on the old editor browser: console `copy(localStorage.getItem('flights'))`). If the page finds `localStorage.flights` on its own origin (same port after cutover), offer one-click import.

## 6. Python interfaces

`now` is always a timezone-aware UTC datetime.

```python
# sources.py
class SourceManager:
    def __init__(self, config: dict, data_dir: str, opener=None): ...  # opener(url, timeout) -> (status, headers: dict, body: bytes)
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def refresh(self, source_id: str, now: datetime) -> None: ...     # never raises
    def snapshot(self, now: datetime) -> dict: ...                    # {source_id: Source + {"data": payload | None}}
    def clock_status(self, now: datetime) -> dict: ...                # {"ok": bool, "note": str | None}

# schedule_store.py
class ScheduleStore:
    def __init__(self, path: str, legacy_path: str = None): ...
    error: str                       # None when healthy
    revision: int
    def list(self) -> list: ...
    def add(self, flight: dict) -> dict: ...            # ValueError on bad input
    def update(self, flight_id: str, flight: dict) -> dict: ...   # KeyError if absent
    def delete(self, flight_id: str) -> None: ...
    def clear(self) -> None: ...
    def import_list(self, flights: list) -> tuple: ...  # (added, skipped)

# assess.py (pure: no I/O, no clock reads)
def assess(snapshot: dict, flights: list, config: dict, now: datetime, bias: dict = None, clock_ok: bool = True) -> dict:
    # returns exactly {"verdict", "now", "outlook", "windows", "flights", "agreement"} as in section 5
def local_tz(name: str) -> tzinfo:      # ZoneInfo, else built-in US Eastern DST rules
def sun_times(day: date, lat: float, lon: float) -> dict:   # civil_dawn, sunrise, sunset, civil_dusk as aware UTC datetimes

# verify.py (does file I/O under data_dir)
def record(data_dir: str, snapshot: dict, now: datetime) -> None:
    # log the primary model's forecast at ~3 h and ~24 h lead, and observed METAR wind/gust; idempotent per hour; prune > 30 days
def recent_bias(data_dir: str, now: datetime, days: int = 14) -> dict:   # bias object, or None if < 12 matched samples
```

Bias is informational and lowers confidence; it never adjusts values or relaxes a limit. The server calls `record` after METAR or model refreshes (at most every 10 min) and wraps both calls in try/except. Server also provides `airspace`, `counter`, `observations` and the other raw sections from the snapshot; sections come from stale data too (the Source entry says so). `counter.since_utc` is local midnight of `incident_date` (use `assess.local_tz`).

### Snapshot `data` payloads (sources.py produces, assess.py consumes)

| id | payload | refresh / max_age / max_fetch_age (s) | data_time |
|---|---|---|---|
| metar | `{primary, stations:[Station]}`; primary = first config station not stale (order KNFE, KNTU, KORF, KCPK, KNGU) | 300 / 4500 / 900 | primary obs |
| taf | `{items:[TAF as in section 5]}`; stale if `now >= valid_to` or issued > 9 h | 900 / 32400 / 3600 | oldest valid item issue |
| pirep | `{items:[{t, alt_ft_msl, wdir, wspd, turb, icing, distance_nm, raw}]}`; fltLvl x 100, obsTime epoch s, fltLvl 0 or missing = null | 600 / 1800 / 1800 | fetch |
| openmeteo | `{run_time, hours:[{t, wind:Wind, vis_sm, cloud_pct, cloud_low_pct, precip_prob, precip_mm, temp_c, dewpoint_c, pressure_hpa, cape}]}`; request `timezone=GMT`, knots, 4 days, levels 10/80/120/180 m | 1800 / 18000 / 7200 | HRRR run time from meta.json, else fetch |
| openmeteo_models | `{hours:[{t, models:{name:{sfc_kt, gust_kt, ft260_kt}}}]}` | 3600 / 18000 / 10800 | fetch |
| nws_grid | `{hours:[{t, wind_kt, gust_kt, wind_dir, ceiling_ft, vis_sm, precip_prob, temp_c, wx:[str]}]}`; km/h to kt, expand ISO intervals; `wx` lowercase such as `"chance thunderstorms"` | 1800 / 21600 / 7200 | updateTime |
| alerts | `{items:[alert]}` | 300 / 1800 / 1800 | fetch |
| tfr | `{items:[{id, type, state, description, distance_nm, contains_site, manual_check}]}` (both endpoints must succeed) | 600 / 1800 / 1800 | fetch |
| kp | `{series:[{t, kp, observed}]}` | 3600 / 21600 / 21600 | fetch |
| hazards | `{items:[hazard]}`, already filtered to polygons containing the site, G-AIRMET and SIGMET both required | 900 / 3600 / 3600 | fetch |
| airspace | `{restrictions:[...], facility:{ceiling_ft, airspace_class, laanc} or null}` | 86400 / 604800 / 604800 | fetch |
| radar | `{}` (bytes cached by manager, `radar_bytes()` method) | 300 / 1800 / 1800 | Last-Modified |

`Station.stale` is set by sources.py (> 75 min). Fixture `pirep_age.json` shows real PIREP shape.

### config.json keys (DATA writes; assess and UI rely on these names)

```
{ "server": {"port": 8080, "editor_url": null},
  "site": {"name":"NALF Fentress","lat":36.701,"lon":-76.129,"timezone":"America/New_York","team_name":"UAS Test Team"},
  "stations": ["KNFE","KNTU","KORF","KCPK","KNGU"], "taf_stations": ["KNTU","KORF","KNGU"],
  "nws_grid": "AKQ/97,46",
  "sources": {"<id>": {"enabled": true}, "openmeteo": {"enabled": true, "license_confirmed": false}},
  "limits": {"wind_caution_kt":15,"wind_nogo_kt":20,"aloft_caution_kt":15,"aloft_nogo_kt":20,"flight_wind_caution_kt":13,"flight_wind_nogo_kt":18,
    "vis_caution_sm":5,"vis_nogo_sm":3,"ceiling_caution_ft":1500,"ceiling_nogo_ft":900,"precip_prob_caution":30,"precip_prob_nogo":70,
    "precip_caution_mm":0.1,"precip_nogo_mm":0.5,"cape_caution":1000,"temp_caution_low_c":0,"temp_caution_high_c":35,"temp_nogo_low_c":-10,
    "temp_nogo_high_c":40,"density_alt_caution_ft":3000,"kp_caution":5,"kp_nogo":7,"pirep_max_alt_ft":3000,"pirep_max_age_min":90,
    "pirep_radius_nm":50,"tfr_near_nm":5,"tfr_acknowledged":[],"tfr_caution_states":["VA","NC"],"hazard_max_base_ft":3000,"allow_night":false},
  "authorization": {"reference":"","expires":""},
  "counter": {title, incident_date:"2024-12-25", location:"Aktau, Kazakhstan", aircraft:"Azerbaijan Airlines Flight 8243", registration:"4K-AZ65",
              description:"Embraer 190 crashed near Aktau Airport", casualties:"38 fatalities, 29 survivors", image:"../aircraft-counter/incident-image.jpg", image_caption},
  "logo": "../flight-schedule/logo.png",
  "procedures": [{"title","lines":[],"verified":false}] }
```

Counter title stays "Days Since Last Major Aircraft Crash". Procedures: progressive altitude test (50, 100, 200 ft) and 1-800-WX-BRIEF may be `verified:true`; tower frequencies stay `verified:false` until the user checks them.

## 7. Wall layout (1920x1080, no scroll, no reload)

Dark, high contrast. Read at 3-5 m: nothing essential under 24 px, table text at least 28 px, verdict word at least 130 px. Colour is always paired with a word or symbol.

| Row (height) | Left to right |
|---|---|
| Header (80) | team + logo · local time and Z · sunrise/sunset and civil dusk · data health chips with ages · editor URL |
| Airspace banner (56) | full width, always present |
| Now (370) | Verdict 620 px (word, top 3 reasons, confidence, "weather only") · Winds by height 640 px (590, 400, 260, SFC with direction and gust; agreement and bias line) · Stations 660 px (primary, KNTU, KORF: wind, gust, clouds, vis, temp, age; winds-aloft reminder) |
| Outlook (300) | 72 h strip 1320 px (verdict colour per hour, wind 400 ft and gust line with limit lines, precip, day/night shading, day labels) · Best windows 600 px (3 days) |
| Bottom (260) | Today and Upcoming flight cards 900 px (date, window, drone, mission, pilot, observer, verdict, reason; page every 10 s if overflowing, show count) · Rotating panel 640 px · Day counter 380 px (days large, h:m:s ticking, date, aircraft, location, casualties) |

Rotating panel (12 s each, skip empty, show title and position): radar, alerts + hazards + TFRs, TAF raw, METAR raw, PIREPs (up to 5 wind reports, LOW ALT highlight, total count), last incident detail + image, procedures. Current NOGO-class alerts also appear in the verdict reasons, so rotation never hides them.

Poll state every 30 s; schedule changes therefore appear within 30 s (poll `/api/schedule` every 10 s and fetch state immediately when `revision` changes). Ages tick client side. Shift layout by a few pixels every 10 min to limit burn-in.

## 8. Done means

Unit tests pass offline; server starts with no network and shows NO DATA (not GO); fixtures with a 9-day-old KNFE METAR select KNTU; 204 PIREP is not an error; flight dates do not shift; a second browser sees the same schedule.
