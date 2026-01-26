#!/bin/bash

# Drone Dashboard System - Startup Script
# This script starts all three dashboard servers

echo "Starting Drone Dashboard System..."

# Wait for system to be ready (important for auto-start)
sleep 10

# Start Aircraft Counter (port 8000)
echo "Starting Aircraft Counter on port 8000..."
cd ~/aircraft-counter
nohup python3 -m http.server 8000 > /tmp/counter-server.log 2>&1 &

# Start Weather Dashboard (port 8002)
echo "Starting Weather Dashboard on port 8002..."
cd ~/weather-dashboard
nohup python3 weather-proxy.py > /tmp/weather-server.log 2>&1 &

# Start Flight Schedule (port 8001)
echo "Starting Flight Schedule on port 8001..."
cd ~/flight-schedule
nohup python3 server.py > /tmp/schedule-server.log 2>&1 &

# Wait for services to start
sleep 5

# Verify services are running
echo "Checking services..."
if pgrep -f "http.server 8000" > /dev/null; then
    echo "✓ Aircraft Counter running"
else
    echo "✗ Aircraft Counter failed to start"
fi

if pgrep -f "weather-proxy" > /dev/null; then
    echo "✓ Weather Dashboard running"
else
    echo "✗ Weather Dashboard failed to start"
fi

if pgrep -f "server.py" > /dev/null; then
    echo "✓ Flight Schedule running"
else
    echo "✗ Flight Schedule failed to start"
fi

# Start dashboard rotation
echo "Starting dashboard rotation..."
~/rotate-dashboard.sh &

echo "Drone Dashboard System started!"
echo "Access dashboards at:"
echo "  - Aircraft Counter: http://localhost:8000"
echo "  - Weather Dashboard: http://localhost:8002"  
echo "  - Flight Schedule: http://localhost:8001"
