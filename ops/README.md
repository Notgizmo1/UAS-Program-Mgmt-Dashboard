# Ops wall

One Python server for the workshop screen: weather verdict, winds by height, 72 hour outlook, flight schedule and editor, airspace notices and the day counter. Python 3.9+ standard library only, no API keys.

    python3 server.py                # wall at http://localhost:8080/, editor at /editor
    python3 -m unittest discover -s tests

Options: `--port`, `--host`, `--config`, `--data`.

## Install on the Raspberry Pi

Put the repository in a path without spaces, edit `config.json`, then run as your desktop user:

    bash install.sh
    sudo reboot

It installs the `ops-wall` service and starts Chromium full screen at login (labwc/Wayland, or LXDE on X11). Run it again after an update. Details and manual steps: `deploy/INSTALL.md`.

To remove: `sudo systemctl disable --now ops-wall`, delete `/etc/systemd/system/ops-wall.service`, and delete the `kiosk.sh` line from `~/.config/labwc/autostart` (and `~/.config/lxsession/LXDE-pi/autostart`).

The old folders and `../install.sh` are unchanged. Keep them until you have checked the new wall.

## Reading the wall

| Item | Meaning |
|---|---|
| WX GO / CAUTION / NO-GO | Weather only, with the reasons under it |
| NO DATA | Something required is missing or out of date. Do not treat it as GO |
| Red or amber banner | Airspace, separate from the weather verdict |
| Header chips | Age of each data source |
| Best windows | Runs of flyable hours for today and the next two days |
| Forecast accuracy line | Appears after about 12 hours of logged forecasts |

The screen is a planning aid. The verdict is weather only. It is not airspace authorization and does not replace a briefing or the pilot's judgement.

## Before you rely on it

- **Open-Meteo licence.** The free tier is for non-commercial use only. Until you confirm your use is allowed (or buy a licence), the footer reads "Open-Meteo licence unconfirmed". Then set `sources.openmeteo.license_confirmed` to `true`. If you set `enabled` to `false` there are no winds aloft and the best verdict is UNKNOWN.
- **Airspace.** FAA data for the configured point shows a DoD (14 CFR 99.7) restriction and a 0 ft UAS facility map ceiling. The banner stays red until you enter your authorization in `authorization.reference` and `authorization.expires` (YYYY-MM-DD). Even then it is amber: the screen does not verify it.
- **Location.** The configured coordinates equal the KNFE weather station. Confirm they are your real flying site.
- **Thresholds** are in `limits`. Check each against your own rules.
- **Procedures** are shown only with `"verified": true`. Check tower frequencies before enabling them.

## Configuration

| Key | Meaning |
|---|---|
| `server.port` | Listening port (8080) |
| `server.editor_url` | Editor address shown on the wall. `null` uses the Pi's LAN address |
| `server.allowed_hosts` | Extra host names accepted for edits. IP addresses, `localhost`, `*.local` and single-word names always work |
| `site` | Name, coordinates, time zone, team name |
| `stations`, `taf_stations` | Weather stations in order of preference |
| `limits.tfr_acknowledged` | IDs of unmapped state TFRs you have read and ruled out, for example `["5/7224"]`. Default empty. A TFR at or near the site always counts |
| `limits.tfr_caution_states` | States whose unmapped TFRs make the verdict CAUTION (VA, NC). Others (MD, DC) are listed on screen as advisories |
| `limits.hazard_max_base_ft` | AIRMET and SIGMET hazards with a higher base are ignored (3000). Convective SIGMETs always count |
| `nws_grid` | NWS forecast grid, from `https://api.weather.gov/points/<lat>,<lon>` |
| `sources.<id>.enabled` | Turn a data source off. Turning off a required one means no GO |
| `logo`, `counter.image` | Image files (PNG, JPEG, GIF or WebP), relative to this folder or absolute. Defaults are `../flight-schedule/logo.png` and `../aircraft-counter/incident-image.jpg`: replace those placeholder files with your images |

Change `nws_grid` and the stations if you move the site. The radar image is the NWS Wakefield (KAKQ) loop.

## Fleet records

`python3 server.py --set-passcode` sets the passcode for `/fleet`. Without one, records cannot be read or edited. Records, history and the salted passcode hash are in `data/` (`fleet.json`, `passcode.json`). Five wrong tries lock that computer out for a minute. `fleet.warn_days` and `fleet.urgent_days` in `config.json` set the warning periods.

## Data sources

Aviation Weather Center (METAR, TAF, PIREP, G-AIRMET, SIGMET), Open-Meteo (model winds), National Weather Service (grid forecast, alerts, radar), Space Weather Prediction Center (Kp), FAA (TFRs, UAS facility map, national security restrictions). Fetched data is cached in `data/cache/`. Each source shows its age; stale data never supports GO.

## Known limits

- Unmapped MD and DC TFRs (including the standing DC security TFR) do not change the verdict. They appear in the rotating alerts panel: check NOTAMs for them.
- After a restart, cached data shows as out of date until each source has been fetched again.
- Any NWS rain wording, including "slight chance", is NO-GO.
- The Kp forecast ends about 2.5 days out, so the last hours of the 72 hour strip can show NO DATA.
- The Raspberry Pi steps and the Pi's fonts have not been tested on hardware.

## Security

The schedule editor has no password: anyone on the same network can change the schedule. Fleet records need the passcode. Keep the Pi on a trusted network and do not forward its port to the internet.
