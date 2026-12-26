# UAS Program Ops Wall

A wall screen for a drone test program: can we fly now, when can we fly next, and who is flying. It runs on a Raspberry Pi with one Python server, no extra packages and no API keys.

> **The verdict is weather only.** It is not airspace authorization and does not replace a preflight briefing, NOTAMs or the pilot's judgement.

![The wall screen at 1920x1080](docs/images/wall.png)

*Live weather with made-up flights and a placeholder authorization.*

## What it shows

| Area | Contents |
|---|---|
| Verdict | WX GO, CAUTION, NO-GO or NO DATA, with the reasons |
| Wind by height | Surface, 260, 400 and 590 ft (590 ft is shown but not counted) |
| Stations | Nearby airport observations and their age |
| Next 72 hours | Flyable hours, gusts, wind at 400 ft, rain chance, night |
| Best windows | The best hours today and the next two days |
| Flights | Today's and upcoming flights, each judged against the forecast |
| Alerts | Weather alerts, hazards, TFRs and radar, in rotation |
| Banner and chips | Airspace restriction, and the age of every data source |
| Fleet and expiry | Drones ready or down, and anything expired or due (appears once you enter records) |

Missing or out-of-date data never produces GO:

![NO DATA state when a required source is off](docs/images/wall-no-data.png)

## Try it on any computer

Needs Python 3.9 or newer.

```
git clone https://github.com/Notgizmo1/UAS-Program-Mgmt-Dashboard.git
cd UAS-Program-Mgmt-Dashboard/ops
python3 server.py
```

On Windows use `python` in place of `python3`.

Open `http://localhost:8080/` for the wall and `http://localhost:8080/editor` for the schedule. Data takes up to a minute to arrive on first start. Stop with Ctrl+C.

## Install on the Raspberry Pi

1. Use Raspberry Pi OS with desktop, connected to the network. Install Chromium if it is missing: `sudo apt-get install chromium`
2. Clone as above into your home folder. The path must not contain spaces.
3. Edit `ops/config.json`: team name, site, limits, authorization ([settings](ops/README.md#configuration)).
4. Run the installer as your normal user, then reboot:

```
bash install.sh
sudo reboot
```

Run those from the `ops/` folder. **The installer has not yet been tested on a Pi.** Step-by-step alternative: [ops/deploy/INSTALL.md](ops/deploy/INSTALL.md).

## Add a flight

From a phone or computer on the same network, open the address shown at the top left of the wall. Fill in date, times, drone, mission and pilot, then **Add flight**.

![The schedule editor](docs/images/editor.png)

The editor has no password: anyone on your network can change the schedule.

## Fleet readiness and expiry

Track drones, batteries, pilot certificates and program authorizations. The wall shows only the exceptions, and flags any scheduled flight whose drone is down or whose pilot has something expired on that date.

![The wall with fleet records entered](docs/images/wall-fleet.png)

*Made-up records.*

Set a passcode once on the Pi, from the `ops/` folder:

```
python3 server.py --set-passcode
```

Then open `/fleet` (linked from the schedule editor). Records stay in `ops/data/`, which Git ignores: back that folder up. Details: [user guide](docs/USER_GUIDE.md#fleet-and-expiry).

## Set up before you rely on it

- [ ] Confirm the site coordinates. The default is the KNFE weather station.
- [ ] Enter your airspace authorization and its expiry. FAA data shows a restriction and a 0 ft UAS ceiling at the default point. **This repository is public: do not commit a real reference.**
- [ ] Check every limit against your own rules.
- [ ] Check the Open-Meteo licence. Its free tier is for non-commercial use only.
- [ ] Replace the placeholder logo and incident image.

## Documentation

| Document | For |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Pilots and crew: reading the screen, daily use, problems |
| [Winds aloft guide](docs/WINDS_ALOFT_GUIDE.md) | Flying when wind above differs from the surface |
| [Settings and data sources](ops/README.md) | Whoever maintains the Pi |
| [Install guide](ops/deploy/INSTALL.md) | Raspberry Pi setup by hand |
| [Review and ideas](docs/REVIEW_AND_IDEAS.md) | What was fixed and what comes next |
| [Old system](docs/legacy/README_v1.md) | The v1.1 dashboards, still in this repository |

## Layout

```
ops/                 the new wall (server, pages, tests, installer)
docs/                guides and screenshots
aircraft-counter/    old system, unchanged
weather-dashboard/   old system, unchanged
flight-schedule/     old system, unchanged
scripts/, install.sh old system, unchanged
```

## Tests

```
python3 -m unittest discover -s tests
```

Run from `ops/`.

## License

MIT, see [LICENSE](LICENSE). Weather data by [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), NOAA, the National Weather Service and the FAA.
