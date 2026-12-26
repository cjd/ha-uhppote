# UHPPOTE Access Control for Home Assistant

HACS-compatible Home Assistant custom integration for 4-door **UHPPOTE / WGACCESS** (`UT0311-L04` / `WG2004`) TCP/IP Wiegand access control boards using the native 64-byte UDP port `60000` protocol with **zero external Python dependencies**.

## Features

- **Fast Polling (no controller listener mutation):** Polls status (`0x20`) and catches up missed events (`0xB0`) every 2.5 s (configurable) over direct unicast UDP, leaving each controller's `0x92` listener at `0.0.0.0:0` and never altering its `0xB4` event read pointer.
- **Per-Controller & Per-Door Devices:** Creates one parent device per controller (diagnostics, firmware, clock sync, card count) and one child device per enabled door (`via_device`) so each physical door can be named and assigned to its own Home Assistant Area.
- **Door Control:**
  - `lock` entity: momentary unlock (`0x40`); locking returns a `normally_open` door to `controlled` (`0x80`).
  - `select` entity (Config): `controlled` / `normally_open` / `normally_closed` (`0x80`).
  - `number` entity (Config): unlock relay delay `1..60` seconds (`0x80`).
- **Swipe Events & Sensors:**
  - Per-door `event` entity (`granted` / `denied`) with cardholder name, card ID, direction, reason, and timestamp.
  - Global Home Assistant bus event `uhppote_swipe` for cross-door automations.
  - Per-door `Last Swipe` sensor.
  - Disabled-by-default `Door Sensor` and `Push Button` binary sensors (enable if reed contacts / exit buttons are wired).
- **Automatic Clock Sync & RTC Health:**
  - Syncs controller clock (`0x30`) to Home Assistant local time when drift exceeds threshold (default `30s`) or clock is invalid (`2000-00-00`), rate-limited by a `300s` cooldown.
  - Exposes `RTC Fault` problem binary sensor, `Clock Drift` sensor, `Controller Time` sensor, and manual `Sync Clock` button.
- **Card ID → Name Mapping & Services:**
  - Reads optional `/config/uhppote_cards.yaml` (auto-reloaded on file change; read-only lookup, never auto-writes to boards).
  - Services: `uhppote.open_door`, `uhppote.sync_clock`, `uhppote.put_card`, `uhppote.delete_card`, `uhppote.get_cards`, `uhppote.sync_cards`, `uhppote.export_cards`.

## Known Hardware Quirks Handled

- **Broadcast discovery source-IP mismatch:** Always reads controller IP from payload bytes `8..11` instead of the UDP `recvfrom()` address, then verifies reachability over direct unicast.
- **Firmware `v6.62` header byte:** Accepts both `0x17` and `0x19` start bytes on incoming frames.
- **Invalid/zeroed BCD timestamps:** Safely decodes `2000-00-00 00:00:00` as `None` and raises `RTC Fault`.

## Installation

### HACS (Recommended)

1. Open **HACS → Integrations** in Home Assistant.
2. Open the menu (⋮) → **Custom repositories**.
3. Add `https://github.com/cjd/ha-uhppote` with category **Integration**.
4. Install **UHPPOTE Access Control** and restart Home Assistant.

### Manual

1. Copy `custom_components/uhppote/` into your Home Assistant `/config/custom_components/uhppote/` directory (or run `scripts/install_to_ha.sh /path/to/config/custom_components/uhppote`).
2. Restart Home Assistant.

### Setup

1. Go to **Settings → Devices & Services → Add Integration → UHPPOTE Access Control**.
2. Discover controllers on the LAN or enter an IP address directly, confirm enabled doors and names.

## Card Name Map (`/config/uhppote_cards.yaml`)

```yaml
# Read-only name lookup; never auto-writes to controllers.
cards:
  1000001: "Jane Doe"  # valid 2024-07-23..2029-12-31
  1000002: ""          # valid 2023-03-21..2029-12-31
```

## Standalone CLI

```bash
python3 scripts/uhppote_cli.py discover
python3 scripts/uhppote_cli.py status 192.0.2.10 192.0.2.11 192.0.2.12
python3 scripts/uhppote_cli.py sync-clock 192.0.2.10 192.0.2.11 192.0.2.12
python3 scripts/uhppote_cli.py export-cards 192.0.2.10 --out uhppote_cards.yaml
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
