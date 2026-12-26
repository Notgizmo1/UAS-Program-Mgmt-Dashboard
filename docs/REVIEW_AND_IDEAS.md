# Codebase review and next ideas (2026-12-26)

## What was wrong in the old dashboard

| Problem | Effect |
|---|---|
| No age check on observations | A 9 day old KNFE report showed as current |
| Empty pilot-report response crashed the proxy | With calm surface wind the screen read GO |
| Winds-aloft feed retired (NAM) | Dead endpoint; aloft wind came only from pilot reports |
| PIREP altitude and time fields misread | Wrong altitudes and times |
| Highest aloft wind never reset | Stuck warnings until reload |
| Flight dates parsed as UTC | Flights shown a day early |
| Schedule stored in each browser | A second device overwrote other people's flights |
| Unescaped text in pages, unchecked writes | Anyone on the network could inject content |
| Chromium restarted every 30 seconds | Flicker, reloads, fragile unattended running |

## Open data now used

Aviation Weather Center (METAR, TAF, PIREP, SIGMET, G-AIRMET), Open-Meteo (winds at height), NWS (grid forecast, alerts, radar), SWPC (Kp), FAA (TFRs, UAS facility map, security restrictions). Sunrise and twilight are computed locally.

## Ideas, in the order I would do them

1. **On-site weather station with an anemometer on a mast.** The biggest accuracy gain: today the screen uses KNTU, miles away, as a stand-in. Needs hardware.
2. **Per-airframe limits.** Pick the drone on a flight and judge it against its own wind, gust, temperature and rain limits.
3. **Flight log after each flight** (flown, scrubbed, why, observed wind). Builds program metrics and tells you how often the forecast was right.
4. **Fleet readiness panel:** airframe status, open maintenance items, battery cycle counts.
5. **Pilot currency panel:** Part 107 recurrent dates and authorization expiry, with warnings.
6. **Chance of exceeding limits** from ensemble forecasts, in place of a single number.
7. **Phone alerts** when a scheduled flight's verdict changes.
8. **Your own ADS-B receiver** (RTL-SDR on the Pi) to show nearby manned traffic. Never treat an empty list as clear.
9. **Lightning density and SPC thunderstorm outlook** tiles.
10. **Water temperature and buoy winds** (NOAA) for over-water recovery and sea breeze.
11. **Site map** with FAA obstacle data and your launch and recovery points.
12. **Editor password** before anyone outside the team can reach the network.

Ideas 4, 5 and 3 turn this from a weather board into a program board.

## Check before using any of this

- Open-Meteo's free tier is non-commercial only. A company or government program may need a paid plan.
- ADS-B web feeds have their own licence limits. A receiver you own avoids them.
