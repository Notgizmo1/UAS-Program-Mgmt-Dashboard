# Drone Flight Operations Dashboard System

A comprehensive dashboard system for drone flight operations featuring real-time weather monitoring, flight scheduling with weather forecasts, and safety tracking.

## Features

### 🛩️ Aircraft Safety Counter
- Days since last aircraft incident tracker
- Configurable incident details and images
- Auto-updating display

### 🌤️ Weather Dashboard (KNFE)
- Real-time METAR/TAF data
- Current conditions (wind, temperature, clouds, gusts)
- Go/No-Go flight status indicator (20kt wind limit)
- Auto-refresh every 10 minutes

### 📋 Flight Schedule with Weather Forecast
- Flight window scheduling (start/end times)
- Automatic weather correlation for scheduled flights
- Color-coded weather indicators:
  - ✓ Green (GO): Winds < 15kt, no precipitation
  - ⚠ Yellow (CAUTION): Winds 15-19kt or rain expected
  - ✗ Red (NO-GO): Winds ≥20kt, snow, or storms
- Team logo display
- Today's flights vs. Upcoming flights separation

### 🔄 Auto-Rotating Display
- 30-second rotation between all three dashboards
- Chromium kiosk mode for clean TV display
- Auto-start on boot

### ⚠️ Critical Safety Feature: Winds Aloft Monitoring

**Added after near-accident incident** where surface winds were 0kt but winds at 200-400ft AGL reached 20kt.

- **Multi-Airport Display**: KNFE, KNTU, KORF wind comparison
- **PIREPs Integration**: Real pilot reports of winds aloft
- **Enhanced Warnings**: Automatic alerts when winds aloft exceed thresholds
- **Conservative Forecasting**: +5kt buffer applied to surface winds

See [Winds Aloft Guide](docs/WINDS_ALOFT_GUIDE.md) for complete usage instructions.
## Requirements

- Raspberry Pi 5 (or similar Linux system with display output)
- Raspbian/Debian-based OS
- Python 3.7+
- Network connection for weather data
- Display connected via HDMI

## Quick Installation

```bash
# Clone the repository
git clone https://github.com/YOUR_USERNAME/drone-dashboard-system.git
cd drone-dashboard-system

# Run the installation script
chmod +x install.sh
./install.sh

# Configure your settings (optional)
nano config.sh
```

## Manual Installation

### 1. Install Dependencies

```bash
sudo apt update
sudo apt install -y python3 chromium-browser unclutter xdotool
```

### 2. Copy Files

```bash
# Copy to home directory
cp -r aircraft-counter ~/
cp -r weather-dashboard ~/
cp -r flight-schedule ~/
cp scripts/* ~/
```

### 3. Configure

Edit `~/config.sh`:
- Set your airport code (default: KNFE)
- Set wind limits
- Configure display timing
- Set auto-start preferences

### 4. Set Up Services

```bash
# Make scripts executable
chmod +x ~/start-all-dashboards.sh
chmod +x ~/rotate-dashboard.sh

# Set up autostart
mkdir -p ~/.config/lxsession/LXDE-pi/
cat > ~/.config/lxsession/LXDE-pi/autostart << 'EOF'
@lxpanel --profile LXDE-pi
@pcmanfm --desktop --profile LXDE-pi
@xscreensaver -no-splash
@xset s off
@xset -dpms
@xset s noblank
@unclutter -idle 0
@/home/YOUR_USERNAME/start-all-dashboards.sh
EOF

# Replace YOUR_USERNAME with your actual username

# Enable auto-login
sudo raspi-config
# Navigate to: System Options → Boot / Auto Login → Desktop Autologin
```

### 5. Add Your Content

#### Aircraft Counter Image:
```bash
cp your-incident-image.jpg ~/aircraft-counter/incident-image.jpg
```

#### Team Logo:
```bash
cp your-logo.png ~/flight-schedule/logo.png
```

#### Update Incident Details:
Edit `~/aircraft-counter/index.html` and update the `incidentInfo` object.

## Usage

### Starting the Dashboard

```bash
# Start all services
~/start-all-dashboards.sh
```

### Managing Flight Schedule

Access the flight scheduler from any browser on your network:
```
http://YOUR_PI_IP:8001/edit.html
```

Add flights with:
- Date
- Flight window (start/end times)
- Drone model
- Mission details
- Pilot and Observer

### Viewing Individual Dashboards

- Aircraft Counter: `http://YOUR_PI_IP:8000`
- Weather Dashboard: `http://YOUR_PI_IP:8002`
- Flight Schedule: `http://YOUR_PI_IP:8001`

### Manual Controls

```bash
# Stop rotation
pkill -f rotate-dashboard

# Show specific dashboard
DISPLAY=:0 chromium-browser --kiosk http://localhost:8000 &  # Counter
DISPLAY=:0 chromium-browser --kiosk http://localhost:8002 &  # Weather
DISPLAY=:0 chromium-browser --kiosk http://localhost:8001 &  # Schedule

# Restart rotation
pkill chromium
~/rotate-dashboard.sh &
```

## Configuration

### Airport Code
Default: KNFE (Fentress Naval Auxiliary Landing Field)

To change, edit:
- `~/weather-dashboard/weather-proxy.py` - Update coordinates
- `~/weather-dashboard/index.html` - Update AIRPORT constant

### Wind Limits
Default: 20 knots for NO-GO, 15 knots for CAUTION

Edit in:
- `~/weather-dashboard/index.html` - WIND_LIMIT constant
- `~/flight-schedule/index.html` - Wind thresholds in checkFlightWeather()

### Display Timing
Default: 30 seconds per dashboard

Edit `~/rotate-dashboard.sh`:
```bash
DISPLAY_TIME=30  # Change to desired seconds
```

### Refresh Intervals
- Weather Dashboard: 10 minutes (600000ms)
- Flight Schedule: 10 seconds (10000ms)
- Weather Forecast: 30 minutes (1800000ms)

## Troubleshooting

### Dashboard not showing on TV
```bash
# Check if servers are running
ps aux | grep python3
ps aux | grep chromium

# Check ports
netstat -tuln | grep -E "8000|8001|8002"

# Restart everything
pkill chromium
pkill -f "http.server"
pkill -f "server.py"
pkill -f "weather-proxy"
~/start-all-dashboards.sh
```

### Weather not updating
```bash
# Test weather endpoint
curl http://localhost:8002/api/weather
curl http://localhost:8002/api/forecast

# Check logs
cat /tmp/weather-server.log

# Restart weather server
pkill -f weather-proxy
cd ~/weather-dashboard
nohup python3 weather-proxy.py > /tmp/weather-server.log 2>&1 &
```

### Flight schedule not saving
```bash
# Check schedule server
ps aux | grep server.py
cat /tmp/schedule-server.log

# Verify file permissions
ls -la ~/flight-schedule/schedule.json
chmod 644 ~/flight-schedule/schedule.json

# Restart schedule server
pkill -f server.py
cd ~/flight-schedule
nohup python3 server.py > /tmp/schedule-server.log 2>&1 &
```

### Browser cache issues
```bash
# Clear Chromium cache
rm -rf ~/.cache/chromium/*
rm -rf ~/.config/chromium/Default/Cache/*

# Force refresh on TV
DISPLAY=:0 xdotool key ctrl+shift+r
```

## File Structure

```
drone-dashboard-system/
├── aircraft-counter/
│   ├── index.html           # Main counter display
│   └── incident-image.jpg   # Incident photo (add your own)
├── weather-dashboard/
│   ├── index.html           # Weather display
│   └── weather-proxy.py     # Weather API proxy
├── flight-schedule/
│   ├── index.html           # Schedule display
│   ├── edit.html           # Schedule editor
│   ├── server.py           # Schedule server
│   ├── schedule.json       # Flight data (auto-generated)
│   └── logo.png           # Team logo (add your own)
├── scripts/
│   ├── start-all-dashboards.sh  # Start all services
│   └── rotate-dashboard.sh      # Display rotation
├── docs/
│   └── screenshot.png      # (optional)
├── install.sh              # Automated installer
├── config.sh              # Configuration file
├── .gitignore             # Git ignore patterns
├── LICENSE                # MIT License
└── README.md              # This file
```

## Contributing

Pull requests are welcome! For major changes, please open an issue first.

## License

MIT License - See LICENSE file for details

## Credits

- Weather data: NOAA Aviation Weather Center & National Weather Service

## Support

For issues or questions:
- Open a GitHub issue
- Check the troubleshooting section above

## Notes

- **incident-image.jpg**: You need to add your own incident image
- **logo.png**: You need to add your team logo
- **schedule.json**: Auto-generated, don't need to create it
- Make sure to update usernames in scripts if not using default 'pi' user
