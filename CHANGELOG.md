# Changelog

All notable changes to the Drone Dashboard System will be documented in this file.

## [2.1.0] - 2026-12-26

### Added
- Fleet readiness and expiry records for drones, batteries, people and program items
- Records editor at `/fleet`, protected by a passcode, with change history
- Wall panel showing only exceptions, and readiness flags on scheduled flights
- Drone and pilot suggestions in the schedule editor

## [2.0.0] - 2026-12-26

Not yet tested on a Raspberry Pi.

### Added
- One-screen wall display and one server (`ops/`) in place of three rotating pages
- Winds at 260, 400 and 590 ft, 72 hour outlook and best flying windows
- Per-flight assessment, airspace banner, TFRs, weather alerts, radar, Kp
- Schedule editor shared by all devices, with edit and delete
- User guide and screenshots

### Fixed
- Missing or old data could read GO
- Old observations shown as current
- Empty pilot-report response treated as an error
- Retired winds-aloft feed removed from use
- Flight dates shown a day early

The old folders are unchanged.

## [1.1.0] - 2026-01-22

### Added - Winds Aloft Safety Features

**Critical safety enhancement after near-accident incident where surface winds were 0kt but winds at 200-400ft AGL reached 20kt.**

#### Weather Dashboard Enhancements:
- **Multi-Airport METAR Display**: Now pulls weather from KNFE, KNTU, and KORF to show wind variations across the area
- **PIREPs (Pilot Reports)**: Real-time display of actual winds aloft observations from aircraft in the area
- **Winds Aloft Section**: Dedicated display showing:
  - Recent pilot reports with altitude and wind speed
  - Automatic highlighting of low-altitude reports (below 2000ft)
  - Color-coded warnings when winds aloft exceed thresholds
  - Critical warnings when no PIREPs available but surface is calm
- **Enhanced Go/No-Go Logic**: 
  - Now considers winds aloft in addition to surface winds
  - 🟢 GO: All winds < 15kt
  - 🟡 CAUTION: Winds aloft 15-19kt
  - 🔴 NO-GO: Winds aloft ≥20kt

#### New API Endpoints:
- `/api/pireps` - Fetches pilot reports within 50nm of KNFE
- `/api/windsaloft` - Fetches winds aloft forecast data
- `/api/weather` - Enhanced to pull from multiple airports

#### Flight Schedule Updates:
- More conservative wind thresholds
- Added +5kt buffer to surface forecasts to account for potential winds aloft
- Enhanced warnings: "check winds aloft" reminders in forecasts
- Earlier caution warnings (13kt surface triggers caution vs previous 15kt)

### Safety Notes:
- Always check PIREPs before flight operations
- Surface winds can be calm while winds at 200-500ft AGL are dangerous
- When no PIREPs available and surface winds are calm, exercise extreme caution
- Consider contacting Norfolk Tower (KORF) 119.3 MHz for real-time wind observations

### Technical Details:
- PIREPs updated every 10 minutes
- Displays up to 5 most recent wind reports
- Extracts wind data from PIREP raw observations using regex pattern matching
- Low-altitude reports (≤2000ft) specially highlighted in orange

## [1.0.0] - 2026-01-21

### Initial Release
- Aircraft Safety Counter with incident tracking
- Weather Dashboard with METAR/TAF for KNFE
- Flight Schedule with weather forecast integration
- Auto-rotating display between all three dashboards
- Go/No-Go indicators based on surface wind limits
- Team logo integration
- Web-based flight schedule editor

### Features:
- Real-time METAR/TAF data
- Surface wind monitoring
- Flight window scheduling
- Weather correlation for scheduled flights
- Chromium kiosk mode for TV display
- Auto-start on boot capability
