#!/bin/bash

# Display each screen for 30 seconds
DISPLAY_TIME=30

export DISPLAY=:0
export XAUTHORITY=/home/pi/.Xauthority

# URLs to rotate
COUNTER_URL="http://localhost:8000"
WEATHER_URL="http://localhost:8002"
SCHEDULE_URL="http://localhost:8001"

echo "Starting dashboard rotation..."

while true; do
    # Show Aircraft Counter
    echo "$(date): Showing aircraft counter"
    pkill -9 chromium-browser
    sleep 1
    chromium-browser --kiosk --noerrdialogs --password-store=basic --disable-sync "$COUNTER_URL" > /dev/null 2>&1 &
    sleep $DISPLAY_TIME
    
    # Show Weather
    echo "$(date): Showing weather"
    pkill -9 chromium-browser
    sleep 1
    chromium-browser --kiosk --noerrdialogs --password-store=basic --disable-sync "$WEATHER_URL" > /dev/null 2>&1 &
    sleep $DISPLAY_TIME
    
    # Show Schedule
    echo "$(date): Showing schedule"
    pkill -9 chromium-browser
    sleep 1
    chromium-browser --kiosk --noerrdialogs --password-store=basic --disable-sync "$SCHEDULE_URL" > /dev/null 2>&1 &
    sleep $DISPLAY_TIME
done
