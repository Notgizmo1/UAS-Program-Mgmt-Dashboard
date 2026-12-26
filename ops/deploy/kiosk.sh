#!/bin/sh
# Full-screen browser for the wall. Run from the labwc autostart file.
URL="${OPS_URL:-http://localhost:8080}"

# Only one kiosk, even if two autostart files both run this.
if command -v flock >/dev/null 2>&1; then
    exec 9>"${XDG_RUNTIME_DIR:-/tmp}/ops-wall-kiosk.lock"
    flock -n 9 || exit 0
fi

# X11 only: keep the screen on. Wayland blanking is set in raspi-config.
if [ "${XDG_SESSION_TYPE:-}" = "x11" ] && command -v xset >/dev/null 2>&1; then
    xset s off -dpms s noblank
fi

BROWSER=""
for name in chromium chromium-browser; do
    if command -v "$name" >/dev/null 2>&1; then
        BROWSER="$name"
        break
    fi
done
if [ -z "$BROWSER" ]; then
    echo "kiosk: chromium is not installed" >&2
    exit 1
fi

# Wait for the server before opening the page.
until python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=3)' \
        "$URL/api/health" >/dev/null 2>&1; do
    sleep 2
done

# Restart the browser only if it exits. It is never restarted to change views.
while true; do
    "$BROWSER" --kiosk --noerrdialogs --disable-infobars --no-first-run \
        --disable-session-crashed-bubble --incognito --password-store=basic \
        --ozone-platform-hint=auto "$URL/"
    sleep 5
done
