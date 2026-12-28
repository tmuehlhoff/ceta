# EBV Ceta 104 RS485 protocol

9600 baud, 8N1. The controller sends one 26-byte frame about every 3 s without being asked.
Checked against 26,871 recorded frames (January/February 2023) and live data (December 2026).

All values are little endian. Temperatures are signed 16-bit in 0.1 °C. `0x8000` means "no value".

| Offset | Field | Status |
|---|---|---|
| 0-2 | Start marker `21 0a 0a` | confirmed |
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

## Evidence

- **Hot water temperature:** rises from 26.2 to 42.2 °C while byte 8 is 2, then cools slowly.
- **Hot water setpoint:** switches between fixed levels (17.5, 37.0, 60.0). Charging starts when it rises above the actual temperature.
- **Boiler setpoint:** follows the flow setpoint, but goes up to setpoint + 10 (60.0 -> 70.0) during a hot water charge.
- **Byte 17 is not a burner mode.** It is the high byte of the boiler setpoint: 0, 1 and 2 are temperature ranges, 128 is `0x8000`.

## Not in the frame

Burner on/off, burner starts, operating hours, pump states, room setpoint and the averaged, minimum and
maximum outdoor temperatures. They appear on the display, but nothing in this broadcast matches them.
