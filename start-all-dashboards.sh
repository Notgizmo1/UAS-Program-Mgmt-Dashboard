#!/bin/bash

# Wait for desktop environment to load
sleep 15

# Start Aircraft Counter (port 8000)
cd /home/pi/aircraft-counter
nohup python3 -m http.server 8000 > /tmp/counter-server.log 2>&1 &
echo "Started aircraft counter on port 8000"

# Start Weather Dashboard (port 8002)
cd /home/pi/weather-dashboard
nohup python3 weather-proxy.py > /tmp/weather-server.log 2>&1 &
echo "Started weather dashboard on port 8002"

# Start Flight Schedule (port 8001)
cd /home/pi/flight-schedule
nohup python3 server.py > /tmp/schedule-server.log 2>&1 &
echo "Started flight schedule on port 8001"

# Wait for services to start
sleep 5

# Start rotation
/home/pi/rotate-dashboard.sh &
echo "Started dashboard rotation"
