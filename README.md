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
Checked against 26,871 recorded frames (January/February 2023) and live data (December 2026, firmware 2.4).
The controller shows its model and firmware version when it is switched on (`C 104`, `2.4`).

All values are little endian. Temperatures are signed 16-bit in 0.1 °C. `0x8000` means "no value".

| Offset | Field | Display | Status |
|---|---|---|---|
| 0 | Start marker `21` | | confirmed |
| 1 | Always `0a`, on the Theta the recipient's bus address (10 = main controller) | | from the Theta project |
| 2 | Always `0a`, on the Theta the sender's bus address | | from the Theta project |
| 3-4 | Message type `84 17` (the only type seen) | | confirmed |
| 5 | Always 0 | | unknown |
| 6 | Payload length, 17. Frame = 7 header + payload + 2 CRC bytes | | confirmed |
| 7 | 0 = normal, 2 = start-up protection (Anfahrschutz) while the boiler warms up | | from behaviour, every cold start |
| 8 | 0 = normal, 1 = manual mode (Handbetrieb), 2 = hot water charging including pump overrun | | 1 confirmed, 0 and 2 from behaviour |
| 9 | Hot water mode: 1 = automatic, 2 = heating, 3 = reduced, 4 = standby | parameter 07:04 | confirmed |
| 10-11 | Hot water temperature, actual (sensor F2) | 07:02 | matches display |
| 12-13 | Hot water setpoint | 07:03 | matches display |
| 14-15 | Boiler temperature, actual (sensor F1) | 04:01 | matches display |
| 16-17 | Boiler setpoint, `0x8000` when no heat is requested | 04:02 | matches display |
| 18-19 | Always `0x8000`, probably an input that is not connected | | unknown |
| 20-21 | Outdoor temperature (sensor F4) | 03:01 | matches display |
| 22-23 | Heating circuit flow setpoint, 0 when off | 06:04 | matches display |
| 24-25 | CRC-16/KERMIT over bytes 0-23, low byte first | | confirmed |

"Display" is the entry in the controller's info menu (01), as numbered in the
[Ceta 104 manual](https://ebv-gmbh.eu/assets/downloads/geraeteserie-ceta/0450021016_1308_22_BA_CETA104_EbV_D.pdf) (German).

### Example

`210a0a84170011000001ee01af001e0295010080b3001e015a4a`, with the display read about a minute earlier:

| Field | Frame | Display |
|---|---|---|
| Hot water temperature | 49.4 | not noted |
| Hot water setpoint | 17.5 | not noted |
| Boiler temperature | 54.2 | 54.0 (04:01) |
| Boiler setpoint | 40.5 | 40.5 (04:02) |
| Outdoor temperature | 17.9 | 18.0 (03:01) |
| Flow setpoint | 28.6 | 28.5 (06:04) |

### Evidence

- **Hot water temperature:** rises from 26.2 to 42.2 °C while byte 8 is 2, then cools slowly.
- **Hot water setpoint:** switches between fixed levels (17.5, 37.0, 60.0). Charging starts when it rises above the actual
  temperature and ends about 2.5 K above the setpoint (half of 07:09, factory setting 5 K). Byte 8 stays 2 for another
  5 minutes, the factory setting of the pump overrun (07:12).
- **Boiler setpoint:** equals the flow setpoint, but does not go below a minimum. The 40.5 °C in the example is the minimum
  temperature (04:02, 37.5 °C) plus half the burner hysteresis (04:04, 6 K). During a hot water charge it is the higher of the
  flow setpoint and the hot water setpoint + 10 K, which is the factory setting of parameter 07:11.
- **Byte 8 = 1:** set while the controller was in manual mode. The boiler and flow setpoints start at 40.5 °C and follow the
  + and - keys, the hot water setpoint is 62.5 °C.
- **Byte 7 = 2:** set when a heat request starts with a cold boiler (18 to 19 °C on four mornings), and back to 0 after 8 to 9
  minutes, when the boiler passes 40 °C. It fits the start-up protection (04:06 = 36 °C plus 04:07 = 4 K), which
  blocks the heating circuit and hot water charging until the boiler is warm.
- **Byte 9:** followed parameter 07:04 when it was set to 2, 3, 4 and back to 1. The hot water setpoint changed with it:
  42 °C in mode 2, 19 °C in mode 3 and 5 °C (frost protection) in mode 4.
- **Heating circuit mode (06:04):** has no byte of its own. While the circuit was switched off by it, the flow setpoint was 0
  and the boiler setpoint `0x8000`.
- **Room setpoint (06:02):** raising it from 20 to 22.5 °C raised the flow setpoint from 45.3 to 52.0 °C at 7 °C outdoors.
- **Burner cycles:** the burner switches on at the boiler setpoint - 3 K and off at + 3 K (half of 04:04 = 6 K), but runs for at
  least 2 minutes (04:05). A start was observed at the controller when the boiler temperature had just fallen below that
  point. The temperature lags behind: in about 119 recorded cycles it turned upwards roughly 4 to 6 K below the setpoint and
  peaked roughly 11 to 14 K above it (medians per recording, heating only). No status byte changes with the burner.

### Burner estimate

The reader applies the switching rule above to the boiler temperature and setpoint and writes the result as
`burner_estimate`. In the old recordings all 118 rises of the boiler temperature had a matching estimated start, with one extra start.
`BURNER_HYSTERESIS` and `BURNER_MIN_RUN` in `telegraf/ceta_telegraf.py` must match parameters 04:04 and 04:05. After a
restart of the reader the value is missing until the next switching point. The number of starts and the running time in the
dashboard are derived from it.

### Not in the frame

Burner status, starts and operating hours (04:03 to 04:05), pump states (06:01, 07:01), room setpoint (06:06) and the
averaged, minimum and maximum outdoor temperatures (03:02 to 03:04). The heating circuit mode (06:04) is missing too.

Hardware
--------

* Processor: ATmega649. It has a single hardware UART.
* Data connections on the low-voltage terminals, according to the manual:

  | Terminals | Purpose | Error code if it fails |
  |---|---|---|
  | A, B | RS485 bus for networking several controllers, read by this project | 73-2, 73-6, 74-0 to 74-9 |
  | OT (2) | OpenTherm heat source, used when 04:01 is 2 | 71-6 |
  | RC (2) | CETA RC room unit | 72-6 |

  Return temperature, modulation, water pressure and flue gas temperature (05:01 to 05:05) are only available with an
  OpenTherm heat source, the room temperature (06:05) only with a CETA RC. The protocol on the RC terminals is not known yet.
* Four of the six unpopulated pads next to the processor lead to its JTAG pins (PF4 to PF7).
* A second 6-pin position sits above the low-voltage terminals, with a socket fitted on some boards. Its function is
  not known yet, a programming port (ISP) is likely.

The board carries 230 V. Disconnect it from the mains before opening the case.

Related EBV controllers
-----------------------

The Theta is a close relative, the Gamma is not.

| | Ceta 104 | Theta | Gamma |
|---|---|---|---|
| Read from | RS485 terminals A/B | service connector behind the front panel (UART) | RS485 |
| Frame start | `21 0a 0a` | `21`, recipient, sender: `21 0a 0a` or, with a room unit, `21 0c 0a` | sync bytes, then frames after a separator ending in `82` |
| Message type and length | 2 type bytes, 0, length | same | length first, then type |
| Checksum | CRC-16/KERMIT over the whole frame | same | CRC-16/KERMIT without the separator |
| Temperatures | 16-bit, 0.1 °C | same | 8-bit, 0.5 °C, outdoor with an offset of 52 |
| Messages | one type with all values | dozens of types, including relay outputs, counters and clock | several types, plus a dialogue with room units |

Credits
-------

The Theta work made this much easier. Thanks to:

* [phiresky](https://github.com/phiresky/ebv-theta-to-mqtt) for the Theta frame format, checksum and first message map
* [MartinNPN](https://github.com/phiresky/ebv-theta-to-mqtt/issues/14) for decoding the Theta's relay outputs
* [Medusa852](https://github.com/phiresky/ebv-theta-to-mqtt/issues/14) for the setpoints, outdoor temperature filter and burner hysteresis
* [vtkthomasbauer-netizen](https://github.com/phiresky/ebv-theta-to-mqtt/discussions/19) for the meaning of the header bytes
* [nilsharm](https://github.com/phiresky/ebv-theta-to-mqtt/discussions/4) for finding the `21 0c 0a` variant
* [bogeyman](https://github.com/bogeyman/gamma/wiki) for the Gamma protocol, the [gallipoli](https://github.com/bogeyman/gallipoli) reader and
  [how to collect logs](https://github.com/bogeyman/gamma/wiki/Mitmachen) (German)
