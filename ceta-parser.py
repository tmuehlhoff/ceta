#!/usr/bin/env python3
import serial
import struct
import sys
import time
import argparse
import crcmod.predefined

# --------------------------------------------------
# CRC-16/KERMIT
# --------------------------------------------------
def crc16_kermit(data: bytes) -> int:
    """Compute CRC-16 KERMIT (Gamma protocol)"""
    crc = crcmod.predefined.Crc('kermit')
    crc.update(data)
    return crc.crcValue


# --------------------------------------------------
# Parser
# --------------------------------------------------
def parse_frame(frame: bytes, check_crc_flag=True):
    if len(frame) != 26:
        raise ValueError(f"Frame must be exactly 26 bytes, got {len(frame)}")

    # CRC check
    if check_crc_flag:
        data = frame[:-2]
        expected_crc = int.from_bytes(frame[-2:], "little")
        calc_crc = crc16_kermit(data)
        if calc_crc != expected_crc:
            raise ValueError(f"CRC mismatch: expected 0x{expected_crc:04x}, got 0x{calc_crc:04x}")

    # Known fields
    water_nominal = int.from_bytes(frame[12:14], "little") / 10
    burner_temp = int.from_bytes(frame[14:16], "little") / 10
    burner_mode = frame[17]
    outdoor_temp = struct.unpack("<h", frame[20:22])[0] / 10
    supply_temp = int.from_bytes(frame[22:24], "little") / 10

    # Unknown fields
    unknown_fields = {
            "msgtype":  int.from_bytes(frame[3:5], "little"),
        "unknown5": frame[5],
        "length6": frame[6],
        "unknown7": frame[7],
        "unknown8.9": int.from_bytes(frame[8:10], "little"),
        "unknown16": frame[16],
        "unknown18": frame[18],
        "unknown19": frame[19],
    }

    # Combine known and unknown
    all_fields = {
        "water_nominal": water_nominal,
        "burner_temp": burner_temp,
        "burner_mode": burner_mode,
        "outdoor_temp": outdoor_temp,
        "supply_temp": supply_temp,
    }
    all_fields.update(unknown_fields)

    return all_fields


# --------------------------------------------------
# Main
# --------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="EBV Ceta frame parser (CRC-KERMIT)")
    parser.add_argument("serial_port", nargs="?", help="Serial port (e.g. /dev/ttyUSB0)")
    parser.add_argument("baudrate", nargs="?", type=int, default=9600, help="Baudrate (default: 9600)")
    parser.add_argument("--testframe", help="Hex string to parse instead of reading serial")
    parser.add_argument("--nocrc", action="store_true", help="Disable CRC checking")
    args = parser.parse_args()

    # Test mode
    if args.testframe:
        frame = bytes.fromhex(args.testframe)
        hex_frame = frame.hex()
        try:
            values = parse_frame(frame, check_crc_flag=not args.nocrc)
            fields = ",".join(f"{k}={v}" for k, v in values.items())
            print(f"frame={hex_frame} ebv {fields}")
        except Exception as e:
            print(f"# Error parsing test frame {hex_frame}: {e}", file=sys.stderr)
        return

    if not args.serial_port:
        parser.error("You must provide either a serial_port or --testframe")

    # Serial mode
    try:
        ser = serial.Serial(args.serial_port, baudrate=args.baudrate, timeout=1)
    except Exception as e:
        print(f"Failed to open serial port {args.serial_port}: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"Listening on {args.serial_port} @ {args.baudrate} baud...", file=sys.stderr)

    BUFFER = bytearray()

    while True:
        try:
            data = ser.read(64)  # read available bytes
            if not data:
                continue
            BUFFER += data

            # process all complete frames in buffer
            while len(BUFFER) >= 26:
                # search for header 21 0a 0a
                idx = BUFFER.find(b'\x21\x0a\x0a')
                if idx == -1:
                    # keep last 2 bytes in case header is split
                    BUFFER = BUFFER[-2:]
                    break
                if len(BUFFER) - idx < 26:
                    # wait for more bytes
                    break

                frame = BUFFER[idx:idx+26]
                hex_frame = frame.hex()

                try:
                    values = parse_frame(frame, check_crc_flag=not args.nocrc)
                    fields = ",".join(f"{k}={v}" for k, v in values.items())
                    print(f"frame={hex_frame} ebv {fields}")
                except Exception as e:
                    print(f"# Error parsing frame {hex_frame}: {e}", file=sys.stderr)

                # remove processed frame from buffer
                BUFFER = BUFFER[idx+26:]

        except KeyboardInterrupt:
            print("Exiting...", file=sys.stderr)
            break
        except Exception as e:
            print(f"# Serial read error: {e}", file=sys.stderr)
            time.sleep(0.5)


if __name__ == "__main__":
    main()

