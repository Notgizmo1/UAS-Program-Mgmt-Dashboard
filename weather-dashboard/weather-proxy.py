#!/usr/bin/env python3
from http.server import HTTPServer, SimpleHTTPRequestHandler
import urllib.request
import json
import os
from datetime import datetime, timedelta

class WeatherProxyHandler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/api/weather'):
            # Enhanced weather with multiple airports
            try:
                # Fetch METAR from nearby airports
                airports = ['KNFE', 'KNTU', 'KORF']
                metar_url = f'https://aviationweather.gov/api/data/metar?ids={",".join(airports)}&format=json'
                taf_url = f'https://aviationweather.gov/api/data/taf?ids={",".join(airports)}&format=json'
                
                with urllib.request.urlopen(metar_url) as response:
                    metar_data = json.loads(response.read().decode())
                
                try:
                    with urllib.request.urlopen(taf_url) as response:
                        taf_data = json.loads(response.read().decode())
                except:
                    taf_data = []
                
                result = {
                    'metar': metar_data,
                    'taf': taf_data
                }
                
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(result).encode())
                
            except Exception as e:
                print(f"Weather error: {e}")
                self.send_response(500)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                error_msg = {'error': str(e)}
                self.wfile.write(json.dumps(error_msg).encode())
        
        elif self.path.startswith('/api/pireps'):
            # Fetch PIREPs for winds aloft
            try:
                # Get PIREPs within 50 miles of KNFE (36.701, -76.129)
                # Using distance parameter
                pirep_url = 'https://aviationweather.gov/api/data/pirep?id=KNFE&distance=50&format=json'
                
                req = urllib.request.Request(pirep_url)
                req.add_header('User-Agent', 'DroneFlightDashboard/1.0')
                
                with urllib.request.urlopen(req) as response:
                    pirep_data = json.loads(response.read().decode())
                
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(pirep_data).encode())
                
            except Exception as e:
                print(f"PIREP error: {e}")
                self.send_response(500)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                error_msg = {'error': str(e)}
                self.wfile.write(json.dumps(error_msg).encode())
        
        elif self.path.startswith('/api/windsaloft'):
            # Fetch winds aloft forecast
            try:
                # Winds aloft for Norfolk area
                # Note: Winds aloft are typically at 3000, 6000, 9000 ft MSL
                # We'll fetch and note the lowest available
                windsaloft_url = 'https://aviationweather.gov/api/data/windtemp?region=bos&format=json'
                
                req = urllib.request.Request(windsaloft_url)
                req.add_header('User-Agent', 'DroneFlightDashboard/1.0')
                
                with urllib.request.urlopen(req) as response:
                    winds_data = json.loads(response.read().decode())
                
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(winds_data).encode())
                
            except Exception as e:
                print(f"Winds aloft error: {e}")
                self.send_response(500)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                error_msg = {'error': str(e)}
                self.wfile.write(json.dumps(error_msg).encode())
                
        elif self.path.startswith('/api/forecast'):
            # Weather forecast endpoint
            try:
                # KNFE coordinates: 36.701, -76.129
                point_url = 'https://api.weather.gov/points/36.701,-76.129'
                
                req = urllib.request.Request(point_url)
                req.add_header('User-Agent', 'DroneFlightScheduler/1.0')
                
                with urllib.request.urlopen(req) as response:
                    point_data = json.loads(response.read().decode())
                
                forecast_url = point_data['properties']['forecastHourly']
                
                req2 = urllib.request.Request(forecast_url)
                req2.add_header('User-Agent', 'DroneFlightScheduler/1.0')
                
                with urllib.request.urlopen(req2) as response:
                    forecast_data = json.loads(response.read().decode())
                
                self.send_response(200)
                self.send_header('Content-type', 'application/json')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(json.dumps(forecast_data).encode())
                
            except Exception as e:
                print(f"Forecast error: {e}")
                self.send_response(500)
                self.send_header('Content-type', 'application/json')
                self.end_headers()
                error_msg = {'error': str(e)}
                self.wfile.write(json.dumps(error_msg).encode())
        else:
            # Serve static files normally
            super().do_GET()

if __name__ == '__main__':
    # Update this path to match your installation
    os.chdir(os.path.dirname(__file__) or '.')
    server = HTTPServer(('0.0.0.0', 8002), WeatherProxyHandler)
    print("Weather dashboard server running on port 8002")
    print("Endpoints: /api/weather, /api/pireps, /api/windsaloft, /api/forecast")
    server.serve_forever()
