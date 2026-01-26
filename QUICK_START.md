# Quick Start Guide

## 🚀 5-Minute Setup

### On Your Raspberry Pi:

```bash
# 1. Clone (replace with your repo URL once uploaded)
git clone https://github.com/YOUR_USERNAME/drone-dashboard-system.git
cd drone-dashboard-system

# 2. Install
chmod +x install.sh
./install.sh

# 3. Add images
cp /path/to/incident.jpg ~/aircraft-counter/incident-image.jpg
cp /path/to/logo.png ~/flight-schedule/logo.png

# 4. Configure auto-login
sudo raspi-config
# System Options → Boot/Auto Login → Desktop Autologin

# 5. Reboot
sudo reboot
```

## 📱 Access Dashboards

From any device on your network:

- **Schedule Editor:** http://YOUR_PI_IP:8001/edit.html
- **Weather:** http://YOUR_PI_IP:8002
- **Counter:** http://YOUR_PI_IP:8000
- **Schedule Display:** http://YOUR_PI_IP:8001

Find your Pi's IP: `hostname -I`

## ⚙️ Common Tasks

### Restart Everything
```bash
pkill chromium
pkill -f "http.server"
pkill -f weather-proxy
pkill -f server.py
~/start-all-dashboards.sh
```

### Change Airports
Edit `~/weather-dashboard/weather-proxy.py` line 13

### Change Wind Limits
Edit `~/weather-dashboard/index.html` lines 43-45

### View Logs
```bash
cat /tmp/weather-server.log
cat /tmp/schedule-server.log
cat /tmp/counter-server.log
```

## ⚠️ Safety First

**ALWAYS check winds aloft before flight!**

See [docs/WINDS_ALOFT_GUIDE.md](docs/WINDS_ALOFT_GUIDE.md) for complete safety procedures.

## 🆘 Help

- Bug? [Open an issue](https://github.com/YOUR_USERNAME/drone-dashboard-system/issues)
- Question? Check [documentation](docs/)
- Can't find answer? [Start a discussion](https://github.com/YOUR_USERNAME/drone-dashboard-system/discussions)
