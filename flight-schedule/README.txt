# Flight Schedule Dashboard Setup

## Required Files

1. **logo.png** - Your team logo (recommended size: 200x200px)
   - Copy your logo here: `~/flight-schedule/logo.png`
   - Displays on the schedule dashboard

2. **schedule.json** - Flight schedule data
   - Auto-generated when you use the editor
   - Location: `~/flight-schedule/schedule.json`

## Adding Your Logo

```bash
# Copy your logo
cp /path/to/your/logo.png ~/flight-schedule/logo.png

# Or use scp from another computer:
scp your-logo.png rok-cto@YOUR_PI_IP:~/flight-schedule/logo.png
```

## Schedule Editor

Access the web-based editor at:
http://YOUR_PI_IP:8001/edit.html

Add flights with:
- Date and time window
- Drone model
- Mission description
- Pilot and observer names

The schedule will automatically correlate with weather forecasts!
