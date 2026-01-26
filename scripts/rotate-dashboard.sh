#!/bin/bash

# Drone Dashboard System - Display Rotation Script
# Rotates between all three dashboards every 30 seconds

# Configuration
COUNTER_URL="http://localhost:8000"
WEATHER_URL="http://localhost:8002"
SCHEDULE_URL="http://localhost:8001"
DISPLAY_TIME=30  # Seconds per dashboard

# URLs array
URLS=("$COUNTER_URL" "$WEATHER_URL" "$SCHEDULE_URL")

echo "Starting dashboard rotation..."
echo "Display time: ${DISPLAY_TIME} seconds per dashboard"

# Kill any existing chromium instances
pkill chromium

# Wait for clean shutdown
sleep 2

# Start rotation loop
while true; do
    for URL in "${URLS[@]}"; do
        echo "Displaying: $URL"
        
        # Kill previous chromium
        pkill chromium
        sleep 1
        
        # Start chromium in kiosk mode
        DISPLAY=:0 chromium-browser \
            --kiosk \
            --noerrdialogs \
            --disable-infobars \
            --disable-session-crashed-bubble \
            --disable-cache \
            --incognito \
            "$URL" &
        
        # Display for configured time
        sleep $DISPLAY_TIME
    done
done
