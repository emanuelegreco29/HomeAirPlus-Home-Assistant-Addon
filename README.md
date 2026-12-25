# Home Air Plus for Home Assistant

[![CI](https://github.com/emanuelegreco29/HomeAirPlus-Home-Assistant-Addon/actions/workflows/ci.yml/badge.svg)](https://github.com/emanuelegreco29/HomeAirPlus-Home-Assistant-Addon/actions/workflows/ci.yml)
[![HACS](https://img.shields.io/badge/HACS-custom-orange.svg)](https://hacs.xyz)
![License](https://img.shields.io/badge/license-MIT-blue)

Local control of HVAC plants run by an Eliwell controller that serves the **"Home Air Plus"** web page. No cloud: Home Assistant reads and writes the controller through your own network.

This is an **unofficial** project, not affiliated with or endorsed by Eliwell or any HVAC manufacturer. The protocol was worked out from the controller's own web page and has been tested on a single installation. Use it at your own risk.

## What you get

| Entity | Description |
|---|---|
| `climate` per zone | Current temperature, set-point, on/off, heating or cooling activity. Only installed zones (up to 6) are created, named as on the controller. |
| `climate` plant | Plant on/off and general set-point. |
| `sensor` | Supply temperature, return temperature, valve %, fan %. |

Heating or cooling follows the season set on the controller; the integration does not change the season.

## You need a bridge

These controllers are usually wired on their own isolated network and Home Assistant cannot reach them directly. Something has to sit between the two and **expose the controller's web page on your LAN**:

```
Home Assistant  ──LAN──>  bridge  ──cable──>  HVAC controller
```

If your Home Assistant host can already open the controller's page, no bridge is needed: use the controller's address directly.

The bridge can be any always-on device with two network interfaces:

- **Raspberry Pi** (recommended): Ethernet to the controller, Wi-Fi to your home network.
- **A PC or mini PC** that already runs: same idea, with a second network card or USB adapter.
- **ESP32 with Ethernet** or a similar board: it can do the job if it forwards HTTP requests, but no firmware is provided here.

### Raspberry Pi example

Addresses below are examples. `10.0.0.10` is the controller, `10.0.0.2` the Pi on the controller side; use the subnet your controller really is on.

1. Give the wired interface a fixed address in the controller's subnet, without a default route, so the Pi keeps using Wi-Fi for everything else:

   ```bash
   sudo nmcli con add type ethernet ifname eth0 con-name hvac \
     ipv4.method manual ipv4.addresses 10.0.0.2/24 ipv4.never-default yes
   sudo nmcli con up hvac
   curl -I http://10.0.0.10/index.cgx
   ```

2. Install nginx and publish the controller:

   ```bash
   sudo apt install nginx
   ```

   `/etc/nginx/sites-available/hvac`:

   ```nginx
   server {
       listen 80;

       # Only Home Assistant may talk to the plant.
       allow 192.168.1.50;
       deny all;

       location / {
           proxy_pass http://10.0.0.10;
           proxy_connect_timeout 5s;
           proxy_read_timeout 10s;
       }
   }
   ```

   ```bash
   sudo ln -s /etc/nginx/sites-available/hvac /etc/nginx/sites-enabled/hvac
   sudo rm /etc/nginx/sites-enabled/default
   sudo nginx -t && sudo systemctl reload nginx
   ```

3. Reserve a fixed LAN address for the Pi on your router, and check from a browser on the allowed machine that `http://<pi address>/index.cgx` returns XML.

### Security

The controller has **no authentication**: anyone who can reach it can change your plant. Restrict the bridge to Home Assistant as above, and **never** forward it to the internet or enable IP routing between the two networks. For remote access, go through Home Assistant.

## Installation

Requirements: Home Assistant 2026.12.0 or newer, and a bridge that already serves the controller (see above).

**Check the bridge first.** From a machine allowed by the bridge, open `http://<bridge address>/index.cgx`. You should see XML starting with `<form>`. If you do not, fix the bridge before installing anything. If you restricted access to Home Assistant only, temporarily allow your computer for this test.

### Option A: HACS (recommended)

1. Install [HACS](https://www.hacs.xyz/docs/use/download/download/) if you do not have it yet.
2. Open **HACS**, then the three dots (top right) → **Custom repositories**.
3. Repository: `https://github.com/emanuelegreco29/HomeAirPlus-Home-Assistant-Addon`, type: **Integration**. Confirm with **Add**.
4. Search **Home Air Plus**, open it and press **Download**. While only pre-releases exist, pick the version offered in the download dialog.
5. **Restart Home Assistant** (Settings → three dots → Restart).

### Option B: manual

1. Download this repository (**Code → Download ZIP**).
2. Copy the folder `custom_components/homeairplus` into the `custom_components` folder of your Home Assistant configuration (create it if missing). You should end up with `config/custom_components/homeairplus/manifest.json`.
3. Restart Home Assistant.

> This is a custom **integration**, not a Supervisor add-on: do not add it to the add-on store.

## Configuration

1. **Settings → Devices & services → Add integration**, search **Home Air Plus**.
2. **Host**: the bridge address only, such as `192.168.1.20`. No `http://`, no path.
3. **Port**: `80`, unless your bridge listens elsewhere.
4. Submit. A device named *Home Air Plus* appears with one thermostat per installed zone, one plant thermostat and four sensors.

Then, to make it yours:

- **Rename the zones**: open a thermostat → gear icon → **Name**. The names on the controller are often generic.
- **Assign areas** from the same dialog, so zones show up in the right rooms.
- **Change address or port**: the integration's three dots → **Reconfigure**.
- **Options** (**Configure** button):

| Option | Default | Notes |
|---|---|---|
| Polling interval (seconds) | 30 | 5 to 600. The controller is small: below 10, go back up if entities turn unavailable. |
| Lowest set-point (°C) | 15 | Thermostats cannot be set below this. |
| Highest set-point (°C) | 30 | Thermostats cannot be set above this. |

### Dashboard example

```yaml
type: thermostat
entity: climate.home_air_plus_zone_1  # use your entity id
features:
  - type: climate-hvac-modes
```

### First test

Change one set-point by half a degree from Home Assistant, then check it on the controller's own page. Put it back afterwards.

## Troubleshooting

| Symptom | Check |
|---|---|
| *Cannot read the controller* during setup | Open `/index.cgx` through the bridge. Check the `allow` line of nginx contains the Home Assistant address, and that Host has no `http://`. |
| Entities become unavailable | Bridge powered and reachable, cable to the controller, bridge address unchanged (reserve it on your router). |
| nginx returns `502 Bad Gateway` | The bridge cannot reach the controller: check the wired interface address and subnet. |
| A zone is missing | Only zones marked as installed by the controller are created. |
| Heating shown instead of cooling | The season is set on the controller itself. |

To report a bug, download diagnostics (integration → three dots) and open an issue. For detailed logs:

```yaml
logger:
  logs:
    custom_components.homeairplus: debug
```

## How it talks to the controller

- Read: `GET /index.cgx` returns every variable as XML.
- Write: `GET /evo.xml?<variable>=<value>?<random number>`.
- The controller sometimes accepts a write and reverts it within a second, so each write is read back after 1.5 s and sent again if it did not stick (up to 5 times, then the command fails with an error).

Variable ids are listed at the top of [`client.py`](custom_components/homeairplus/client.py). Controllers programmed differently may use other ids: open an issue with your diagnostics file.

## Development

```bash
pip install -r requirements-dev.txt
pytest
bash scripts/lint.sh
```

Tests run against a small fake controller (`tests/fake_machine.py`), so no hardware is needed.

## License

[MIT](LICENSE)
