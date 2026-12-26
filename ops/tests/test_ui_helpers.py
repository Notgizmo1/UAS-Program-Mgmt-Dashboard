"""Checks on the browser helpers. Skipped where node is not installed."""
import json
import os
import shutil
import subprocess
import unittest

OPS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = """
global.window = {};
require(process.argv[1]);
var flights = [
  {id: 'ahead', date: '2026-12-28', startTime: '09:00', status: 'SCHEDULED'},
  {id: 'overnight', date: '2026-12-26', startTime: '23:00', status: 'IN_PROGRESS'},
  {id: 'over', date: '2026-12-26', startTime: '09:00', status: 'ENDED'}
];
console.log(JSON.stringify(window.Ops.upcoming(flights, '2026-12-27').map(function (f) { return f.id; })));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class UpcomingFlights(unittest.TestCase):
    def test_flight_across_midnight_stays_listed(self):
        common = os.path.join(OPS, "static", "js", "common.js")
        out = subprocess.run([shutil.which("node"), "-e", SCRIPT, common], capture_output=True,
                             text=True, timeout=30, check=True)
        self.assertEqual(json.loads(out.stdout), ["overnight", "ahead"])


if __name__ == "__main__":
    unittest.main()
