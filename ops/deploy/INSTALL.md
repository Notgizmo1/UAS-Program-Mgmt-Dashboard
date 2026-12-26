# Installing the ops wall on a Raspberry Pi

For Raspberry Pi OS with desktop (labwc / Wayland). Needs Python 3.9 or newer and Chromium. No other packages.

Quick way, after step 3: `bash install.sh` from `ops/`. It runs the tests, installs the service, adds the kiosk to labwc (and LXDE on X11) autostart, turns on auto login and turns blanking off. Then reboot. Steps 4 to 6 are the same thing by hand.

## 1. Stop the old dashboard

The old system starts from `~/.config/lxsession/LXDE-pi/autostart`, which current Raspberry Pi OS ignores. If your Pi still runs it, remove the `start-all-dashboards.sh` line. Do this only after the new wall has been checked.

## 2. Copy the files

Put the repository somewhere permanent, for example `~/UAS-Program-Mgmt-Dashboard`. All commands below run from its `ops/` folder.

## 3. Configure

Edit `config.json` (see `../README.md`). If you have a logo or incident photo, set `logo` and `counter.image` to their paths, for example `~/flight-schedule/logo.png` and `~/aircraft-counter/incident-image.jpg`.

## 4. Test by hand

    python3 -m unittest discover -s tests
    python3 server.py

Open `http://<pi address>:8080/` from another computer, then stop the server with Ctrl+C.

## 5. Run the server as a service

    sed -e "s|__USER__|$USER|" -e "s|__OPS__|$PWD|g" deploy/ops-wall.service | sudo tee /etc/systemd/system/ops-wall.service
    sudo systemctl daemon-reload
    sudo systemctl enable --now ops-wall
    journalctl -u ops-wall -f

The install path must not contain spaces.

## 6. Start the screen at boot

    chmod +x deploy/kiosk.sh
    mkdir -p ~/.config/labwc
    echo "$PWD/deploy/kiosk.sh &" >> ~/.config/labwc/autostart
    sudo raspi-config nonint do_boot_behaviour B4   # desktop with auto login
    sudo raspi-config nonint do_blanking 1          # 1 = screen blanking off
    sudo reboot

Check Raspberry Pi Configuration > Display > Screen Blanking is off after the reboot. The page hides the mouse pointer itself; with no mouse plugged in there is nothing else to do.

## 7. Time

A Pi has no battery clock. It needs network time (`timedatectl` should show "System clock synchronized: yes"). While the clock is wrong the wall shows NO DATA.

## 8. Old schedule

On first start the server imports `flight-schedule/schedule.json` (from this repository, or `~/flight-schedule/`). Flights that only exist in a browser's localStorage: on that browser open the old editor, press F12, run `copy(localStorage.getItem('flights'))`, then paste into the Import box of the new editor.

## Updating and backup

The schedule is `ops/data/schedule.json`. Back it up. After updating files run `sudo systemctl restart ops-wall`.
