#!/bin/sh
# Installs the ops wall on Raspberry Pi OS with desktop:
# a systemd service for the server and a Chromium kiosk at login.
# Run as the desktop user from anywhere: bash ops/install.sh
# Safe to run again after an update.
set -eu

fail() { echo "install: $*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "run as your normal user, not root (sudo is used where needed)"
OPS=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
USER_NAME=$(id -un)

case $OPS in
    *[!A-Za-z0-9._/-]*) fail "move the repository to a path with only letters, numbers, . _ - (now: $OPS)" ;;
esac
command -v python3 >/dev/null 2>&1 || fail "python3 is not installed"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' || fail "Python 3.9 or newer is required"
command -v systemctl >/dev/null 2>&1 || fail "systemd is required"
if ! command -v chromium >/dev/null 2>&1 && ! command -v chromium-browser >/dev/null 2>&1; then
    fail "Chromium is not installed: sudo apt-get install chromium"
fi

echo "Running tests..."
python3 -m unittest discover -s "$OPS/tests" -t "$OPS/tests" || fail "tests failed, nothing was installed"

echo "Installing the server service..."
sed -e "s|__USER__|$USER_NAME|g" -e "s|__OPS__|$OPS|g" "$OPS/deploy/ops-wall.service" \
    | sudo tee /etc/systemd/system/ops-wall.service >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable ops-wall
sudo systemctl restart ops-wall

chmod +x "$OPS/deploy/kiosk.sh"
LAUNCH="$OPS/deploy/kiosk.sh"

# labwc (Wayland), the current Raspberry Pi OS desktop. Pi OS merges this with
# the system autostart file, so the system file is not copied.
echo "Adding the kiosk to labwc autostart..."
mkdir -p "$HOME/.config/labwc"
FILE="$HOME/.config/labwc/autostart"
touch "$FILE"
grep -qF "$LAUNCH" "$FILE" || printf '\n%s &\n' "$LAUNCH" >>"$FILE"

# X11 / LXDE, older releases. labwc does not read this file.
SYSTEM_LXDE=/etc/xdg/lxsession/LXDE-pi/autostart
FILE="$HOME/.config/lxsession/LXDE-pi/autostart"
if [ -f "$FILE" ] || [ -f "$SYSTEM_LXDE" ]; then
    echo "Adding the kiosk to LXDE autostart..."
    mkdir -p "$(dirname "$FILE")"
    # A user file replaces the system one, so start from a copy of it.
    [ -f "$FILE" ] || cp "$SYSTEM_LXDE" "$FILE"
    # Stop the old rotating dashboard from starting over the new wall.
    if grep -q '^@.*start-all-dashboards\.sh' "$FILE"; then
        cp "$FILE" "$FILE.before-ops-wall"
        sed -i 's|^@.*start-all-dashboards\.sh.*|# &|' "$FILE"
        echo "  Old dashboard autostart line commented out (backup: $FILE.before-ops-wall)"
    fi
    grep -qF "$LAUNCH" "$FILE" || printf '\n@%s\n' "$LAUNCH" >>"$FILE"
fi

if command -v raspi-config >/dev/null 2>&1; then
    echo "Enabling desktop auto login and turning screen blanking off..."
    sudo raspi-config nonint do_boot_behaviour B4 || echo "  set auto login by hand in raspi-config"
    sudo raspi-config nonint do_blanking 1 || echo "  turn screen blanking off by hand in raspi-config"
else
    echo "raspi-config not found: enable desktop auto login and turn screen blanking off yourself"
fi

sleep 3
if python3 -c 'import urllib.request; urllib.request.urlopen("http://localhost:8080/api/health", timeout=5)' 2>/dev/null; then
    echo "Server is running."
else
    echo "Server did not answer on port 8080. Check: journalctl -u ops-wall -e"
    echo "(If you changed server.port, set OPS_URL in deploy/kiosk.sh to match.)"
fi
echo "Done. Edit flights at http://$(hostname -I 2>/dev/null | awk '{print $1}'):8080/editor, then: sudo reboot"
