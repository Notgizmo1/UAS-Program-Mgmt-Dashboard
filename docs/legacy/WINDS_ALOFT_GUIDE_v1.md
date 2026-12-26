> **Old system (v1.1).** Kept for reference until the new wall is checked on the Pi. Do not rely on its GO: missing or old data can read as GO. Current docs: [README](../../README.md).

# Winds Aloft Safety Feature - User Guide

## Overview

After a near-accident incident where surface winds were 0 knots but winds at 200-400ft AGL reached 20 knots, this critical safety feature was added to monitor winds aloft using real pilot reports (PIREPs).

## What's New

### Multi-Airport Weather Display
- **KNFE** (Fentress NALF) - Primary field
- **KNTU** (Virginia Beach Oceana NAS) - 15nm northeast
- **KORF** (Norfolk International) - 20nm northwest

Shows wind variations across the area to identify localized wind shear.

### PIREPs - Pilot Reports
Real-time display of actual winds aloft from aircraft flying in the area.

**What PIREPs Show:**
- Time of observation
- Altitude (flight level)
- Wind speed and direction
- Full raw report text

**Color Coding:**
- 🟠 **Orange background** = Low altitude (≤2000ft) - Most relevant for drone ops
- 🔵 **Blue border** = Standard PIREP
- 🔴 **Red text** = Wind speed highlighted when extracted

### Enhanced Warnings

**Winds Aloft Status:**
- ✅ **Green box**: Acceptable winds aloft (< 15kt)
- ⚠️ **Yellow box**: CAUTION - Winds aloft 15-19kt
- 🛑 **Red box**: NO-GO - Winds aloft ≥20kt

**Critical Warning:**
When NO PIREPs are available, a red warning displays:
> ⚠ CRITICAL: Surface winds may differ significantly from winds at 200-400ft AGL.
> Monitor PIREPs and use caution during takeoff/landing.

## How to Use Before Each Flight

### Pre-Flight Weather Check

1. **Check Weather Dashboard** (`http://192.168.6.180:8002`)

2. **Look at Surface Winds Across All Airports:**
   - Are winds consistent across KNFE/KNTU/KORF?
   - Large variations = possible wind shear or turbulence

3. **Check PIREPs Section:**
   
   **SCENARIO A - PIREPs Available:**
   - Look for LOW ALT markers (orange background)
   - Check wind speeds at reported altitudes
   - If any PIREP shows 15+kt below 2000ft → CAUTION
   - If any PIREP shows 20+kt at any altitude → NO-GO

   **SCENARIO B - No PIREPs Available:**
   - This is your situation from the incident!
   - If surface winds are calm (0-5kt) → **USE EXTREME CAUTION**
   - Winds aloft could be much higher than surface
   - Consider:
     - Delaying flight until PIREPs available
     - Calling Norfolk Tower for wind observations
     - Test hover at 50ft before climbing higher
     - Have immediate landing plan ready

4. **Check Flight Schedule Go/No-Go Indicator:**
   - Now factors in winds aloft data
   - More conservative than surface-only checks

### During Flight Operations

**If you experience unexpected winds:**
1. Immediately descend to lower altitude
2. Note the altitude and estimated wind speed
3. Land as soon as safely possible
4. Report conditions to team

**Progressive altitude test:**
- Hover at 50ft - check control authority
- If stable, climb to 100ft - recheck
- If stable, climb to 200ft - recheck
- Any significant control difficulty → descend immediately

## Understanding PIREPs

### PIREP Format
Example: `ORF UA /OV KNFE/TM 1425/FL020/TP C172/WV 27025KT`

**Decoded:**
- `ORF` = Nearest airport to report
- `UA` = Routine PIREP
- `/OV KNFE` = Over KNFE
- `/TM 1425` = Time 1425 UTC (2:25 PM local)
- `/FL020` = Flight Level 020 (2,000ft MSL)
- `/TP C172` = Aircraft type Cessna 172
- `/WV 27025KT` = Winds from 270° at 25 knots

### Flight Level to AGL Conversion
- KNFE elevation: 26ft MSL
- FL010 (1,000ft MSL) = ~970ft AGL
- FL020 (2,000ft MSL) = ~1,970ft AGL
- FL030 (3,000ft MSL) = ~2,970ft AGL

**Your critical zone:** 200-500ft AGL = ~FL003-FL005 (very low, rare in PIREPs)

### When PIREPs Aren't Enough

PIREPs typically start at 1,000ft+ MSL. Your critical altitude (200-400ft AGL) often has NO PIREP coverage.

**Additional data sources:**
1. **Norfolk Tower (KORF)** - 119.3 MHz
   - Request: "Norfolk Tower, request current winds at pattern altitude"
   - Pattern altitude: ~1,000ft, but gives indication of wind gradient

2. **Check Multiple Times of Day:**
   - Morning: Often calm aloft due to stable overnight conditions
   - Afternoon: Mixing brings surface and aloft winds closer together
   - Evening: Wind shear increases again as boundary layer stabilizes

3. **Visual Indicators:**
   - Smoke or steam plumes - watch for bending/shearing
   - Flags at different heights - compare movement
   - Tree canopy vs. trunk movement
   - Birds struggling in certain altitude bands

## Flight Schedule Integration

The flight schedule now has enhanced wind checking:

**Conservative Buffer:**
- Adds +5kt to forecast winds to account for potential winds aloft
- Example: 10kt forecast → assumes 15kt possible aloft → triggers CAUTION

**Updated Thresholds:**
- 13kt surface → CAUTION (was 15kt)
- 18kt surface → NO-GO (was 20kt)
- All statuses include "check winds aloft" reminder

## Configuration

### Adjust Wind Limits

Edit `~/weather-dashboard/index.html`:

```javascript
const SURFACE_WIND_LIMIT = 20;     // Surface NO-GO threshold
const ALOFT_WIND_CAUTION = 15;     // Winds aloft CAUTION threshold
const ALOFT_WIND_LIMIT = 20;       // Winds aloft NO-GO threshold
```

Edit `~/flight-schedule/index.html` (line ~120):

```javascript
// Conservative buffer for winds aloft
const estimatedAloftWind = maxWind + 5;  // Add 5kt buffer

if (estimatedAloftWind >= 20 || maxWind >= 18 || hasSnow) {
    return { status: 'no-go', ... };
}
```

### Add More Airports

Edit `~/weather-dashboard/weather-proxy.py`:

```python
airports = ['KNFE', 'KNTU', 'KORF', 'KPHF']  # Add Hampton
```

### Adjust PIREP Search Radius

Edit `~/weather-dashboard/weather-proxy.py`:

```python
# Increase from 50nm to 75nm
pirep_url = 'https://aviationweather.gov/api/data/pirep?id=KNFE&distance=75&format=json'
```

## Best Practices

### Before EVERY Flight:
1. ✅ Check all three airports for wind consistency
2. ✅ Review PIREPs for low-altitude wind reports
3. ✅ If no PIREPs + calm surface → **EXTREME CAUTION**
4. ✅ Consider calling ATC for wind observations
5. ✅ Brief the crew on wind escape procedures

### During Operations:
1. ✅ Progressive altitude test (50ft → 100ft → 200ft)
2. ✅ Always have immediate landing plan
3. ✅ Monitor aircraft behavior for wind gradient signs
4. ✅ Don't hesitate to abort climb if conditions unexpected

### After Flight:
1. ✅ Log actual winds experienced at altitude
2. ✅ Note any differences from forecast/PIREPs
3. ✅ Share observations with team
4. ✅ Update procedures if new patterns discovered

## Troubleshooting

### No PIREPs Showing
- Check `/tmp/weather-server.log` for errors
- Verify internet connection
- Test: `curl http://localhost:8002/api/pireps`
- PIREPs may be genuinely unavailable (low traffic area/time)

### PIREPs But No Wind Data
- Not all PIREPs include wind information
- System shows total PIREPs found vs. wind PIREPs
- More common during low-traffic periods

### Dashboard Shows Old Data
- Check timestamp at top
- Refresh interval: 10 minutes
- Manual refresh: Press F5

## Emergency Procedures

### Unexpected High Winds Encountered:

1. **Immediately:**
   - Stop climb
   - Assess control authority
   - Begin controlled descent

2. **If Control Difficult:**
   - Descend aggressively to lower altitude
   - Accept higher descent rate to get into calmer air
   - Aim for lowest safe altitude

3. **Once Stable:**
   - Navigate to nearest safe landing area
   - Land as soon as safely possible
   - Do NOT attempt to "power through" to destination

4. **After Landing:**
   - Log the incident
   - Update weather dashboard observations
   - Brief team immediately
   - Consider updating wind limits if warranted

## Contact Information

**Norfolk Tower (KORF):**
- Frequency: 119.3 MHz
- They can provide real-time wind observations

**Oceana Tower (KNTU):**
- Frequency: 360.9 MHz (UHF) / 118.1 MHz (VHF)
- Military field, may provide winds on request

**Flight Service:**
- 1-800-WX-BRIEF
- Can provide PIREPs and winds aloft briefing

## Remember

**Surface calm ≠ Calm aloft**

This safety feature exists because of a real near-accident. Use it.

When in doubt, don't fly.
