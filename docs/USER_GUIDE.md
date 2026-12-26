# User guide

For pilots and crew. Setup is in the [README](../README.md).

![The wall screen](images/wall.png)

## Before each flight

1. Read the **banner** at the top. It is about airspace and is separate from the weather.
2. Read the **verdict** and its reasons.
3. Check the **source chips** top right. A highlighted chip is old, failed or missing.
4. Check **wind by height**, and the observed wind at the **stations**.
5. Find your flight in the list and read its reason.
6. Check NOTAMs and get your briefing (1-800-WX-BRIEF). The screen does not do this for you.
7. Test the wind on the way up: see the [winds aloft guide](WINDS_ALOFT_GUIDE.md).

## The verdict

| Verdict | Meaning |
|---|---|
| **WX GO** | All required data is current and inside limits |
| **WX CAUTION** | Something is near a limit or needs a look |
| **WX NO-GO** | A limit is exceeded |
| **NO DATA** | Something required is missing or old. Treat it as "do not know", never as GO |

**Confidence** drops when data is older, forecasts disagree or the time is further ahead.

## Default limits

Change these in `ops/config.json`.

| Item | CAUTION | NO-GO |
|---|---|---|
| Surface wind and gust, now | 15 kt | 20 kt |
| Surface wind, scheduled flight | 13 kt | 18 kt |
| Surface gust, scheduled flight | 15 kt | 20 kt |
| Wind at 260 and 400 ft | 15 kt | 20 kt |
| Visibility below | 5 SM | 3 SM |
| Ceiling below | 1500 ft | 900 ft |
| Rain chance | 30% | 70% |
| Rain per hour | 0.1 mm | 0.5 mm |
| Temperature | under 0 C or over 35 C | under -10 C or over 40 C |
| Kp (GPS disturbance) | 5 | 7 |
| Light | civil twilight | night |

Also NO-GO: thunderstorms (a forecast "chance of thunder" is CAUTION), rain in the NWS forecast wording (including "slight chance"), a convective SIGMET, severe weather warnings and severe turbulence reports.

## The rest of the screen

- **Next 72 hours:** the colour bar is the verdict for each hour. The blue line is surface gust and the dashed line is wind at 400 ft. The yellow and red lines are the 15 and 20 kt limits.
- **Best windows:** flyable runs for three days. "Margin" is how far the wind stays under the NO-GO limit.
- **Flights:** pages change on their own when there are more than fit.
- **Alerts panel:** rotates through weather alerts, hazards, TFRs and radar. Read "advisory" TFRs in NOTAMs: they do not change the verdict.
- **Forecast accuracy:** appears after about 12 hours of running.

## NO DATA

![NO DATA](images/wall-no-data.png)

In this example the wind model is switched off, so there are no winds aloft. The reasons under NO DATA name what is missing. Surface observations still show.

## Editing the schedule

![The editor](images/editor.png)

Open the address at the top left of the wall on any device on the same network.

- **Add:** fill in the form and press Add flight. Times are site time.
- **Change:** press Edit on a flight, change it and save.
- **Remove:** press Delete. **Clear all flights** removes everything and cannot be undone.
- **Move flights from the old editor:** open "Import from the old editor" and follow the steps there.

A flight without times, or beyond the forecast range, shows NO DATA.

## Fleet and expiry

This is about whether the aircraft and people are ready. It never changes the weather verdict.

![The wall with fleet records](images/wall-fleet.png)

### Setting it up

1. On the Pi, in the `ops` folder: `python3 server.py --set-passcode` (6 characters or more). Run it again to change or reset it.
2. Open the schedule editor and follow **Fleet and expiry records**.
3. Enter your name and the passcode.
4. Add drones, batteries, people and program items.

Use the same drone and pilot names on the schedule as in the records. The schedule editor suggests them as you type. Capital letters and extra spaces do not matter, but spelling does.

![The records editor](images/fleet-editor.jpg)

### On the wall

The panel appears once there is at least one record.

| Tag | Meaning |
|---|---|
| EXPIRED | Past its date |
| DOWN | Drone marked down, or battery damaged |
| URGENT | 30 days or less, or maintenance overdue |
| LIMITED | Drone marked limited, or battery at its cycle limit |
| SOON | 60 days or less |
| ? | No date recorded |

Change the 60 and 30 days under `fleet` in `ops/config.json`. People appear as initials.

### On a flight

| Flag | Meaning |
|---|---|
| DO NOT FLY | Drone down, or registration, certificate, program item or airspace authorization expired on the flight date. It replaces the weather badge, and the weather is written beside it |
| CHECK | Drone limited, or maintenance due before the flight |
| NOT CONFIRMED | Drone, pilot or observer not in the records, a person with no certificates, or a date missing |

No flag means nothing recorded stands in the way. It only knows what has been entered.

### Keep in mind

- Anyone who knows the passcode can edit. The name in the history is whatever was typed.
- The passcode travels unencrypted on your network, so do not reuse an important password.
- Records are in `ops/data/fleet.json`. Back it up, and never copy it into the public repository.
- If the panel says the records were damaged, copy your backup to `ops/data/fleet.json` and restart the service.

## Problems

| What you see | What to do |
|---|---|
| NO DATA just after starting | Wait a minute for the first fetch |
| NO DATA that stays | Check the Pi's network and clock (`timedatectl`), then read the named reason |
| One chip highlighted for long | That service may be down. Check it yourself before flying |
| "The dashboard server is not answering" or a blank screen | On the Pi: `sudo systemctl restart ops-wall`, then `journalctl -u ops-wall -e` |
| Editor refuses to save | Open it by IP address or `.local` name, or add your host name to `server.allowed_hosts` |
| Flights missing | The schedule is `ops/data/schedule.json`. Restore it from your backup |
| Screen goes black after a while | Turn screen blanking off in Raspberry Pi Configuration |

## After a change or update

```
cd UAS-Program-Mgmt-Dashboard
git pull
sudo systemctl restart ops-wall
```

Back up `ops/data/schedule.json` first. If you edited `ops/config.json`, git may ask you to stash it: run `git stash`, `git pull`, `git stash pop`.
