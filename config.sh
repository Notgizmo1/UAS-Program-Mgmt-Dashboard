#!/bin/bash
# Configuration file for Drone Dashboard System

# Airport Configuration
AIRPORT_CODE="KNFE"
AIRPORT_LAT="36.701"
AIRPORT_LON="-76.129"

# Weather Limits
WIND_LIMIT_NO_GO=20  # knots
WIND_LIMIT_CAUTION=15  # knots

# Display Settings
DISPLAY_TIME=30  # seconds per dashboard
WEATHER_REFRESH=600000  # milliseconds (10 minutes)
SCHEDULE_REFRESH=10000  # milliseconds (10 seconds)
FORECAST_REFRESH=1800000  # milliseconds (30 minutes)

# Network Ports
PORT_COUNTER=8000
PORT_SCHEDULE=8001
PORT_WEATHER=8002

# Auto-start on boot
AUTO_START=true
