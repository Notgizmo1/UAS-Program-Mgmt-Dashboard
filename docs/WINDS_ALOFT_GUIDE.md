# Winds aloft guide

**Surface calm does not mean calm aloft.** This exists because of a near-accident: 0 kt on the ground, 20 kt at 200 to 400 ft.

## Where the screen gets wind above the ground

| Source | What it is | Limit of it |
|---|---|---|
| Wind by height panel | Forecast model (Open-Meteo) at 80, 120 and 180 m, shown as 260, 400 and 590 ft | A model estimate, not a measurement |
| Forecast lines | The same model, 72 hours ahead | Less reliable further out |
| Pilot reports (PIREPs) | Measured by aircraft within 50 nm, up to 3000 ft, last 90 minutes | Often none at drone heights |
| Station observations | Measured at the surface at nearby airports | Says nothing about wind above |

CAUTION at 15 kt and NO-GO at 20 kt apply to the 260 and 400 ft winds. 590 ft is shown but not counted. No pilot reports does not mean calm.

## Before flight

1. Read wind by height, not only the surface number.
2. Compare the stations. Large differences suggest shear or gusts.
3. Morning can be calm on the ground with wind just above it. Evening can be the same.
4. Watch flags, smoke and tree tops.
5. If in doubt, call Flight Service (1-800-WX-BRIEF).

## Climb test

1. Hover at 50 ft and check control authority.
2. If stable, climb to 100 ft and check again.
3. If stable, climb to 200 ft and check again.
4. Any significant control difficulty: descend.

## Unexpected wind

1. Stop climbing and assess control.
2. Descend to calmer air.
3. Land at the nearest safe place. Do not push on to the destination.
4. Log the height and estimated wind, and brief the team.

## Reading a PIREP

Example: `ORF UA /OV KNFE/TM 1425/FL020/TP C172/WV 27025KT`

| Part | Meaning |
|---|---|
| `UA` | Routine report (`UUA` is urgent) |
| `/OV KNFE` | Location |
| `/TM 1425` | Time, UTC |
| `/FL020` | 2,000 ft above sea level |
| `/TP C172` | Aircraft type |
| `/WV 27025KT` | Wind from 270 degrees at 25 kt |

## After flight

Record the wind you actually met and how it differed from the screen.

Tower frequencies listed in the [old guide](legacy/WINDS_ALOFT_GUIDE_v1.md) have not been checked. Verify them in the current FAA Chart Supplement before use.
