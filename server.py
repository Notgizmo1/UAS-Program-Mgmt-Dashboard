#!/usr/bin/env python3
from http.server import HTTPServer, SimpleHTTPRequestHandler
import json
import os

class ScheduleHandler(SimpleHTTPRequestHandler):
    def do_POST(self):
        if self.path == '/save-schedule':
            content_length = int(self.headers['Content-Length'])
            post_data = self.rfile.read(content_length)
            
            try:
                with open('schedule.json', 'w') as f:
                    f.write(post_data.decode('utf-8'))
                
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'OK')
            except Exception as e:
                self.send_response(500)
                self.end_headers()
                print(f"Error saving schedule: {e}")
        else:
            self.send_response(404)
            self.end_headers()

if __name__ == '__main__':
    # Update this path to match your installation
    os.chdir(os.path.dirname(__file__) or '.')
    server = HTTPServer(('0.0.0.0', 8001), ScheduleHandler)
    print("Flight schedule server running on port 8001")
    server.serve_forever()
