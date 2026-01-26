# Aircraft Counter Dashboard Setup

## Required File

**incident-image.jpg** - Photo related to the tracked incident

Recommended image specs:
- Format: JPG, PNG, or WebP
- Size: 1920x1080 or similar
- Aspect ratio: 16:9 works best

## Adding Your Image

```bash
# Copy your image
cp /path/to/your/photo.jpg ~/aircraft-counter/incident-image.jpg

# Or use scp from another computer:
scp your-photo.jpg rok-cto@YOUR_PI_IP:~/aircraft-counter/incident-image.jpg
```

## Customizing Incident Information

Edit `~/aircraft-counter/index.html` and modify the `incidentInfo` object (around line 40):

```javascript
const incidentInfo = {
    date: 'December 25, 2024',
    location: 'Your Location',
    aircraft: 'Aircraft Type',
    // ... etc
};
```

Also update the `lastCrashDate` variable to match your tracked incident date.
