> **Old system (v1.1).** Kept for reference until the new wall is checked on the Pi. Do not rely on its GO: missing or old data can read as GO. Current docs: [README](../../README.md).

# 🚁 Drone Flight Operations Dashboard System

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Version](https://img.shields.io/badge/version-1.1.0-blue.svg)](https://github.com/Notgizmo1/drone-dashboard-system/releases)
[![Platform](https://img.shields.io/badge/platform-Raspberry%20Pi-red.svg)](https://www.raspberrypi.org/)

A comprehensive, safety-focused dashboard system for drone flight operations featuring real-time weather monitoring with **critical winds aloft tracking**, flight scheduling with weather correlation, and aircraft safety tracking.

**⚠️ Version 1.1.0 includes critical winds aloft monitoring - added after a near-accident where surface winds were 0kt but winds at 200-400ft AGL reached 20kt.**

---

## 📸 Screenshots

<img width="1491" height="931" alt="image" src="https://github.com/user-attachments/assets/1354122f-ac9e-4c6f-be9c-ae0a266ef6cc" />
<img width="1919" height="891" alt="image" src="https://github.com/user-attachments/assets/5b592c31-f553-4c70-9478-544212d5f29d" />


---

## 🌟 Features

### ✈️ Aircraft Safety Counter
- Real-time countdown since last major aircraft incident
- Customizable incident details and imagery
- Professional split-screen layout
- Automatic updates every second

### 🌤️ Multi-Airport Weather Dashboard **NEW in v1.1.0**
- **Real-time METAR/TAF** from multiple airports (KNFE, KNTU, KORF)
- **PIREPs Integration** - Actual winds aloft from pilot reports within 50nm
- **Critical Winds Aloft Warnings** - Surface vs. altitude wind comparison
- **Go/No-Go indicators** based on comprehensive wind analysis
- **Multi-airport comparison** to detect wind shear and local variations
- Color-coded status (Green=GO, Yellow=CAUTION, Red=NO-GO)
- Auto-refresh every 10 minutes

### ⚠️ Winds Aloft Safety System **NEW in v1.1.0**

**Why This Matters:** During a recent flight operation, surface winds were 0kt but winds at 200-400ft AGL reached 20kt, nearly causing an accident. This critical feature was added to prevent similar incidents.

Features:
- Displays recent pilot reports (PIREPs) within 50nm
- Highlights low-altitude reports (<2000ft) most relevant to drone operations
- Automatic warnings when winds aloft exceed 15kt (CAUTION) or 20kt (NO-GO)
- Critical alerts when no PIREPs available but surface winds are calm
- Conservative wind forecasting with +5kt buffer

**[Read the complete Winds Aloft Safety Guide](WINDS_ALOFT_GUIDE_v1.md)**

### 📋 Flight Schedule with Weather Correlation
- Flight window scheduling with start/end times
- Automatic weather forecast integration
- Color-coded weather indicators for each scheduled flight
- Today's vs. upcoming flights separation
- Web-based editor accessible from any network device
- Team logo integration
- Conservative wind thresholds with winds aloft consideration

### 🔄 Auto-Rotating Display
- 30-second rotation between all three dashboards
- Chromium kiosk mode for clean TV display
- Auto-start on boot capability
- Configurable display timing

---

## 📋 Requirements

### Hardware
- **Raspberry Pi 5** (16GB recommended) or Raspberry Pi 4
- HDMI display or TV
- Keyboard/mouse for initial setup
- Network connection (Ethernet or Wi-Fi)

### Software
- Raspberry Pi OS (64-bit recommended)
- Python 3.7 or higher
- Chromium browser
- Internet connection for weather data

---

## 🚀 Quick Start

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/yourusername/drone-dashboard-system.git
cd drone-dashboard-system

# 2. Run the installer
chmod +x install.sh
./install.sh

# 3. Add your custom images
# Copy your incident photo
cp /path/to/your/photo.jpg ~/aircraft-counter/incident-image.jpg

# Copy your team logo
cp /path/to/your/logo.png ~/flight-schedule/logo.png

# 4. Enable auto-login for TV display (recommended)
sudo raspi-config
# Navigate to: System Options → Boot/Auto Login → Desktop Autologin

# 5. Reboot to start automatically
sudo reboot
```

### Manual Start

```bash
# Start all services
~/start-all-dashboards.sh
```

---

## 🖥️ Accessing the Dashboards

### On the Raspberry Pi Display
- Dashboards automatically rotate every 30 seconds

### From Any Device on Your Network

Replace `YOUR_PI_IP` with your Pi's IP address (find with `hostname -I`):

- **Aircraft Counter:** `http://YOUR_PI_IP:8000`
- **Weather Dashboard:** `http://YOUR_PI_IP:8002`
- **Flight Schedule Display:** `http://YOUR_PI_IP:8001`
- **Flight Schedule Editor:** `http://YOUR_PI_IP:8001/edit.html`

---

## ⚙️ Configuration

### Customize Airport Codes

Edit `~/weather-dashboard/weather-proxy.py`:

```python
airports = ['KNFE', 'KNTU', 'KORF']  # Change to your local airports
```

### Adjust Wind Limits

Edit `~/weather-dashboard/index.html`:

```javascript
const SURFACE_WIND_LIMIT = 20;      // Surface NO-GO threshold (kt)
const ALOFT_WIND_CAUTION = 15;      // Winds aloft CAUTION threshold (kt)
const ALOFT_WIND_LIMIT = 20;        // Winds aloft NO-GO threshold (kt)
```

### Change Display Timing

Edit `~/rotate-dashboard.sh`:

```bash
DISPLAY_TIME=30  # Seconds per dashboard
```

### Customize Incident Information

Edit `~/aircraft-counter/index.html` and modify the `incidentInfo` object around line 40.

---

## 🛡️ Safety Guidelines

### ⚠️ CRITICAL: Always Check Winds Aloft

**Surface winds do NOT represent winds at your operating altitude.**

Before EVERY flight:

1. ✅ Check the weather dashboard for recent PIREPs
2. ✅ Verify multi-airport wind consistency
3. ✅ If surface is calm but no PIREPs → **USE EXTREME CAUTION**
4. ✅ Consider calling Norfolk Tower (KORF) 119.3 MHz for winds at altitude
5. ✅ When in doubt, **DO NOT FLY**

### Go/No-Go Decision Matrix

- 🟢 **GO**: All winds < 15kt, PIREPs confirm safe conditions
- 🟡 **CAUTION**: Winds 15-19kt, no recent PIREPs, or marginal conditions
- 🔴 **NO-GO**: Winds ≥20kt, missing critical data, or unsafe conditions

**Read the [Winds Aloft Safety Guide](WINDS_ALOFT_GUIDE_v1.md) for complete procedures.**

---

## 📚 Documentation

- **[Winds Aloft Safety Guide](WINDS_ALOFT_GUIDE_v1.md)** - Critical safety feature documentation
- **[CHANGELOG](../../CHANGELOG.md)** - Version history and updates
- **[LICENSE](../../LICENSE)** - MIT License

---

## 🔧 Troubleshooting

### Dashboard Not Auto-Starting After Reboot

```bash
# Check if autostart is configured
cat ~/.config/lxsession/LXDE-pi/autostart

# Manually start
~/start-all-dashboards.sh
```

### Weather Data Not Loading

```bash
# Check if weather server is running
ps aux | grep weather-proxy

# Check logs
cat /tmp/weather-server.log

# Restart weather server
pkill -f weather-proxy
cd ~/weather-dashboard
python3 weather-proxy.py
```

### Port Already in Use Errors

```bash
# Kill all dashboard processes
pkill chromium
pkill -f "http.server"
pkill -f weather-proxy
pkill -f server.py

# Wait a moment
sleep 3

# Restart
~/start-all-dashboards.sh
```

### Display Rotation Stopped

```bash
# Kill rotation
pkill -f rotate-dashboard
pkill chromium

# Restart rotation
~/rotate-dashboard.sh &
```

### Cannot Access from Other Devices

```bash
# Check if ports are listening
netstat -tuln | grep -E "8000|8001|8002"

# Check firewall (if enabled)
sudo ufw status

# Get your Pi's IP address
hostname -I
```

---

## 📦 Project Structure

```
drone-dashboard-system/
├── aircraft-counter/          # Safety counter dashboard
│   ├── index.html
│   └── incident-image.jpg     # Add your own
│
├── weather-dashboard/         # Weather with PIREPs & winds aloft
│   ├── index.html
│   └── weather-proxy.py
│
├── flight-schedule/           # Schedule with weather correlation
│   ├── index.html            # Display
│   ├── edit.html             # Editor
│   ├── server.py             # Backend
│   ├── schedule.json         # Auto-generated
│   └── logo.png              # Add your own
│
├── scripts/                   # Startup and rotation scripts
│   ├── start-all-dashboards.sh
│   └── rotate-dashboard.sh
│
├── docs/                      # Documentation
│   └── WINDS_ALOFT_GUIDE.md
│
├── install.sh                 # Automated installer
├── CHANGELOG.md               # Version history
├── LICENSE                    # MIT License
├── .gitignore                 # Git ignore rules
└── README.md                  # This file
```

---

## 🔄 Updating

```bash
cd drone-dashboard-system
git pull origin main

# Copy updated files
cp weather-dashboard/weather-proxy.py ~/weather-dashboard/
cp weather-dashboard/index.html ~/weather-dashboard/
cp flight-schedule/index.html ~/flight-schedule/

# Restart services
pkill -f weather-proxy
pkill -f server.py
~/start-all-dashboards.sh
```

---

## 🤝 Contributing

Contributions are welcome! Here's how you can help:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/AmazingFeature`)
3. Commit your changes (`git commit -m 'Add some AmazingFeature'`)
4. Push to the branch (`git push origin feature/AmazingFeature`)
5. Open a Pull Request

### Development Guidelines

- Test all changes on actual hardware before submitting
- Update documentation for new features
- Follow existing code style
- Add comments for complex logic
- Update CHANGELOG.md

---

## 📝 Changelog

See [CHANGELOG.md](../../CHANGELOG.md) for detailed version history.

### Latest: Version 1.1.0 (2026-01-23)

**Critical Safety Update:**

- ✨ Multi-airport METAR display (KNFE, KNTU, KORF)
- ✨ PIREPs integration for actual winds aloft observations
- ✨ Enhanced go/no-go logic considering winds aloft
- ✨ Conservative wind buffers (+5kt to forecasts)
- 📚 Comprehensive winds aloft safety documentation
- 🐛 Improved auto-start reliability
- ⚠️ Added critical warnings when PIREPs unavailable

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](../../LICENSE) file for details.

---

## 🙏 Acknowledgments

- **NOAA Aviation Weather Center** - METAR, TAF, and PIREP data
- **National Weather Service** - Hourly forecast data
- **Wiggles Team** - Real-world testing and feedback
- Open source community

---

## ⚠️ Disclaimer

**IMPORTANT SAFETY NOTICE:**

This system is a **tool to assist** with flight planning decisions. It does NOT replace:

- ✗ Proper weather briefing from qualified sources
- ✗ Pilot judgment and experience
- ✗ Official NOTAMs and TFRs
- ✗ Required preflight procedures and checklists
- ✗ Compliance with FAA/CAA regulations

**The system provides recommendations, but YOU are responsible for all flight safety decisions.**

### Limitation of Liability

This software is provided "as is" without warranty of any kind. The authors and contributors are not liable for any damages, injuries, or losses resulting from the use of this software. Always verify information from multiple official sources before flight operations.

---

## 📞 Support & Contact

- 🐛 **Bug Reports:** [GitHub Issues](https://github.com/Notgizmo1/drone-dashboard-system/issues)
- 💬 **Discussions:** [GitHub Discussions](https://github.com/Notgizmo1/drone-dashboard-system/discussions)

---

## 🌟 Star History

If this project helps make your operations safer, please consider giving it a star! ⭐

---

**Built for safer drone operations**

*Developed  | Last Updated: January 23, 2026*
