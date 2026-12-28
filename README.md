EBV Ceta 104: RS485 protocol and monitoring
================

Reads the data an EBV Ceta 104 heating controller sends on its RS485 port (A/B), stores it in InfluxDB
through Telegraf and shows it in Grafana. Other Ceta models may work too, but are untested.

Installation
------------

* `sudo ./install.sh` installs everything below on the machine with the RS485 adapter and restarts Telegraf
* `telegraf/ceta_telegraf.py`: reader for Telegraf's `inputs.execd`, needs only the Python standard library
* `telegraf/ceta.conf`: Telegraf input; the port is `/dev/ttyHEIZUNG`, change it to match yours
* `grafana/ceta.json`: dashboard; replace the data source uid `ee9eigse028lcc` with your own

The reader only listens, it never transmits. While Telegraf runs, it holds the port exclusively.

Read the port by hand (stop Telegraf first), or decode a single frame:

    python3 telegraf/ceta_telegraf.py /dev/ttyHEIZUNG
    python3 telegraf/ceta_telegraf.py --decode 210a0a84170011000001ee01af001e0295010080b3001e015a4a

Protocol
--------

9600 baud, 8N1. The controller sends one 26-byte frame about every 3 s without being asked.
Checked against 26,871 recorded frames (January/February 2023) and live data (December 2026).

All values are little endian. Temperatures are signed 16-bit in 0.1 °C. `0x8000` means "no value".

| Offset | Field | Status |
|---|---|---|
| 0 | Start marker `21` | confirmed |
| 1 | Always `0a`, on the Theta the recipient's bus address (10 = main controller) | from the Theta project |
| 2 | Always `0a`, on the Theta the sender's bus address | from the Theta project |
| 3-4 | Message type `84 17` (the only type seen) | confirmed |
| 5 | always 0 | unknown |
| 6 | Payload length, 17. Frame = 7 header + payload + 2 CRC bytes | confirmed |
| 7 | always 0 | unknown |
| 8 | Hot water state: 0 = idle, 2 = charging (including pump overrun), 1 = seen once for about 8 frames | 0/2 from behaviour, 1 unknown |
| 9 | always 1 | unknown |
| 10-11 | Hot water temperature, actual | from behaviour |
| 12-13 | Hot water setpoint | from behaviour |
| 14-15 | Boiler temperature, actual | matches display 4:1 |
| 16-17 | Boiler setpoint, `0x8000` when no heat is requested | matches display 4:2 |
| 18-19 | always `0x8000`, probably a sensor that is not connected | unknown |
| 20-21 | Outdoor temperature | matches display 3:1 |
| 22-23 | Heating circuit flow setpoint, 0 when off | matches display 6:4 (28.6 / 28.5) |
| 24-25 | CRC-16/KERMIT over bytes 0-23, low byte first | confirmed |

### Example

`210a0a84170011000001ee01af001e0295010080b3001e015a4a`, with the display read about a minute earlier:

| Field | Frame | Display |
|---|---|---|
| Hot water temperature | 49.4 | not noted |
| Hot water setpoint | 17.5 | not noted |
| Boiler temperature | 54.2 | 54.0 (4:1) |
| Boiler setpoint | 40.5 | 40.5 (4:2) |
| Outdoor temperature | 17.9 | 18.0 (3:1) |
| Flow setpoint | 28.6 | 28.5 (6:4) |

### Evidence

- **Hot water temperature:** rises from 26.2 to 42.2 °C while byte 8 is 2, then cools slowly.
- **Hot water setpoint:** switches between fixed levels (17.5, 37.0, 60.0). Charging starts when it rises above the actual temperature.
- **Boiler setpoint:** follows the flow setpoint, but goes up to setpoint + 10 (60.0 -> 70.0) during a hot water charge.
- **Burner cycles:** in about 119 recorded cycles the boiler temperature turned upwards roughly 4 to 6 K below the
  boiler setpoint and peaked roughly 11 to 14 K above it (medians per recording, heating only). No other byte changes with the burner.

### Not in the frame

Burner on/off, burner starts, operating hours, pump states, room setpoint and the averaged, minimum and
maximum outdoor temperatures. They appear on the display, but nothing in this broadcast matches them.

References
----------

* Theta model, same frame format but many message types: https://github.com/phiresky/ebv-theta-to-mqtt
* Gamma model, different protocol: https://github.com/bogeyman/gamma/wiki and https://github.com/bogeyman/gallipoli
* How to collect logs (German): https://github.com/bogeyman/gamma/wiki/Mitmachen
