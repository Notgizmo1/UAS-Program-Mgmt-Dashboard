#!/bin/bash

# Drone Dashboard System - Installation Script
# Automated installation for Raspberry Pi

set -e

echo "========================================="
echo "  Drone Dashboard System Installer"
echo "  Version 1.1.0"
echo "========================================="
echo ""

# Check if running as root
if [ "$EUID" -eq 0 ]; then 
   echo "ERROR: Please do not run as root"
   echo "Run as: ./install.sh"
   exit 1
fi

# Update system
echo "[1/7] Updating system packages..."
sudo apt-get update

# Install dependencies
echo "[2/7] Installing dependencies..."
sudo apt-get install -y \
    python3 \
    python3-pip \
    chromium-browser \
    unclutter \
    xdotool

# Create home directories
echo "[3/7] Creating directories..."
mkdir -p ~/aircraft-counter
mkdir -p ~/weather-dashboard
mkdir -p ~/flight-schedule

# Copy files
echo "[4/7] Copying dashboard files..."
cp -r aircraft-counter/* ~/aircraft-counter/
cp -r weather-dashboard/* ~/weather-dashboard/
cp -r flight-schedule/* ~/flight-schedule/

# Copy scripts
echo "[5/7] Installing scripts..."
cp scripts/start-all-dashboards.sh ~/
cp scripts/rotate-dashboard.sh ~/
chmod +x ~/start-all-dashboards.sh
chmod +x ~/rotate-dashboard.sh
chmod +x ~/weather-dashboard/weather-proxy.py
chmod +x ~/flight-schedule/server.py

# Create initial data files
echo "[6/7] Creating data files..."
if [ ! -f ~/flight-schedule/schedule.json ]; then
    echo "[]" > ~/flight-schedule/schedule.json
fi

# Setup autostart
echo "[7/7] Configuring autostart..."
mkdir -p ~/.config/lxsession/LXDE-pi/

cat > ~/.config/lxsession/LXDE-pi/autostart << 'EOF'
@lxpanel --profile LXDE-pi
@pcmanfm --desktop --profile LXDE-pi
@xscreensaver -no-splash
@xset s off
@xset -dpms
@xset s noblank
@unclutter -idle 0
@/home/$USER/start-all-dashboards.sh
EOF

echo ""
echo "========================================="
echo "  Installation Complete!"
echo "========================================="
echo ""
echo "Next steps:"
echo "1. Add your images:"
echo "   - ~/aircraft-counter/incident-image.jpg"
echo "   - ~/flight-schedule/logo.png"
echo ""
echo "2. Configure settings (optional):"
echo "   - Edit ~/weather-dashboard/weather-proxy.py for airport codes"
echo "   - Edit ~/weather-dashboard/index.html for wind limits"
echo ""
echo "3. Enable auto-login for TV display:"
echo "   sudo raspi-config"
echo "   -> System Options -> Boot/Auto Login -> Desktop Autologin"
echo ""
echo "4. Start the system:"
echo "   ~/start-all-dashboards.sh"
echo ""
echo "5. Or reboot to start automatically:"
echo "   sudo reboot"
echo ""
echo "Access dashboards:"
echo "  - Aircraft Counter: http://$(hostname -I | awk '{print $1}'):8000"
echo "  - Weather Dashboard: http://$(hostname -I | awk '{print $1}'):8002"
echo "  - Flight Schedule: http://$(hostname -I | awk '{print $1}'):8001"
echo "  - Schedule Editor: http://$(hostname -I | awk '{print $1}'):8001/edit.html"
echo ""
