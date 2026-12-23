# Home Air Plus for Home Assistant

[![CI](https://github.com/emanuelegreco29/homeairplus/actions/workflows/ci.yml/badge.svg)](https://github.com/emanuelegreco29/homeairplus/actions/workflows/ci.yml)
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

### HACS

1. HACS → three dots → **Custom repositories**.
2. Add `https://github.com/emanuelegreco29/homeairplus` with type **Integration**.
3. Download **Home Air Plus** and restart Home Assistant.

### Manual

Copy `custom_components/homeairplus` into your `config/custom_components/` folder and restart Home Assistant.

## Configuration

**Settings → Devices & services → Add integration → Home Air Plus**, then enter the address and port of the bridge. If the address changes later, use **Reconfigure**.

Options:

| Option | Default |
|---|---|
| Polling interval (seconds) | 30 |
| Lowest set-point (°C) | 15 |
| Highest set-point (°C) | 30 |

Rename zones and assign them to areas from Home Assistant as usual.

## How it talks to the controller

- Read: `GET /index.cgx` returns every variable as XML.
- Write: `GET /evo.xml?<variable>=<value>?<random number>`.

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
