#!/bin/bash

echo "================================================"
echo "Drone Dashboard System - Installation Script"
echo "================================================"
echo ""

# Check if running on Linux
if [[ ! -f /etc/os-release ]]; then
    echo "Error: This script is designed for Linux systems"
    exit 1
fi

# Get username
USER_HOME=$(eval echo ~${SUDO_USER})
CURRENT_USER=${SUDO_USER:-$USER}

echo "Installing for user: $CURRENT_USER"
echo "Home directory: $USER_HOME"
echo ""

# Install dependencies
echo "[1/7] Installing dependencies..."
sudo apt update
sudo apt install -y python3 python3-pip chromium-browser unclutter xdotool

# Create directories
echo "[2/7] Creating directories..."
mkdir -p $USER_HOME/aircraft-counter
mkdir -p $USER_HOME/weather-dashboard
mkdir -p $USER_HOME/flight-schedule

# Copy files
echo "[3/7] Copying dashboard files..."
cp -r aircraft-counter/* $USER_HOME/aircraft-counter/ 2>/dev/null || echo "Note: aircraft-counter files copied"
cp -r weather-dashboard/* $USER_HOME/weather-dashboard/ 2>/dev/null || echo "Note: weather-dashboard files copied"
cp -r flight-schedule/* $USER_HOME/flight-schedule/ 2>/dev/null || echo "Note: flight-schedule files copied"
cp scripts/* $USER_HOME/ 2>/dev/null || echo "Note: scripts copied"

# Set permissions
echo "[4/7] Setting permissions..."
chmod +x $USER_HOME/*.sh 2>/dev/null
chmod 644 $USER_HOME/aircraft-counter/index.html 2>/dev/null
chmod 644 $USER_HOME/weather-dashboard/index.html 2>/dev/null
chmod 755 $USER_HOME/weather-dashboard/weather-proxy.py 2>/dev/null
chmod 644 $USER_HOME/flight-schedule/index.html 2>/dev/null
chmod 644 $USER_HOME/flight-schedule/edit.html 2>/dev/null
chmod 755 $USER_HOME/flight-schedule/server.py 2>/dev/null
chown -R $CURRENT_USER:$CURRENT_USER $USER_HOME/aircraft-counter 2>/dev/null
chown -R $CURRENT_USER:$CURRENT_USER $USER_HOME/weather-dashboard 2>/dev/null
chown -R $CURRENT_USER:$CURRENT_USER $USER_HOME/flight-schedule 2>/dev/null

# Create initial schedule file
echo "[5/7] Creating initial data files..."
echo "[]" > $USER_HOME/flight-schedule/schedule.json
chown $CURRENT_USER:$CURRENT_USER $USER_HOME/flight-schedule/schedule.json

# Set up autostart
echo "[6/7] Configuring autostart..."
mkdir -p $USER_HOME/.config/lxsession/LXDE-pi/
cat > $USER_HOME/.config/lxsession/LXDE-pi/autostart << EOF
@lxpanel --profile LXDE-pi
@pcmanfm --desktop --profile LXDE-pi
@xscreensaver -no-splash
@xset s off
@xset -dpms
@xset s noblank
@unclutter -idle 0
@$USER_HOME/start-all-dashboards.sh
EOF

chown -R $CURRENT_USER:$CURRENT_USER $USER_HOME/.config/ 2>/dev/null

echo "[7/7] Installation complete!"
echo ""
echo "================================================"
echo "Next Steps:"
echo "================================================"
echo ""
echo "1. Add your incident image:"
echo "   cp your-image.jpg $USER_HOME/aircraft-counter/incident-image.jpg"
echo ""
echo "2. Add your team logo:"
echo "   cp your-logo.png $USER_HOME/flight-schedule/logo.png"
echo ""
echo "3. Edit incident details in:"
echo "   nano $USER_HOME/aircraft-counter/index.html"
echo "   (Update the incidentInfo object with your incident details)"
echo ""
echo "4. Configure airport and settings (optional):"
echo "   nano $USER_HOME/config.sh"
echo ""
echo "5. Enable auto-login for boot display:"
echo "   sudo raspi-config"
echo "   System Options → Boot / Auto Login → Desktop Autologin"
echo ""
echo "6. Start the dashboard:"
echo "   $USER_HOME/start-all-dashboards.sh"
echo ""
echo "7. Access flight scheduler from any device:"
echo "   http://$(hostname -I | awk '{print $1}'):8001/edit.html"
echo ""
echo "================================================"
echo "Dashboards will be available at:"
echo "  - Aircraft Counter: http://$(hostname -I | awk '{print $1}'):8000"
echo "  - Weather Dashboard: http://$(hostname -I | awk '{print $1}'):8002"
echo "  - Flight Schedule: http://$(hostname -I | awk '{print $1}'):8001"
echo "================================================"
