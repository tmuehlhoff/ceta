#!/usr/bin/env python3
"""Read EBV Ceta 104 frames from RS485 and print InfluxDB line protocol.

Meant for Telegraf's inputs.execd. Listens only, never transmits. Standard library only.

  ceta_telegraf.py [/dev/ttyHEIZUNG]     read the bus
  ceta_telegraf.py --decode HEX [...]    decode frames given as hex
"""
import fcntl
import os
import select
import stat
import struct
import sys
import termios
import time

PORT = "/dev/ttyHEIZUNG"
HEADER = b"\x21\x0a\x0a"
OVERHEAD = 9          # 7 header bytes + 2 CRC bytes
MAX_PAYLOAD = 128
INTERVAL = 10         # seconds between points, unless a state changes
QUIET = 1.0           # frames come every ~3 s, so a real gap is longer than this
STALL = 60            # no valid frame for this long: reopen the port
NO_VALUE = -32768     # 0x8000: sensor missing / no setpoint

# Burner estimate, set these to the controller's parameters
BURNER_HYSTERESIS = 6.0     # K, 04:04
BURNER_MIN_RUN = 120        # seconds, 04:05

# offset in frame -> field name; all int16 little endian, 0.1 degC
TEMPERATURES = {
    10: "hot_water_temp",
    12: "hot_water_setpoint",
    14: "boiler_temp",
    16: "boiler_setpoint",
    18: "unknown_18",       # always 0x8000 so far
    20: "outdoor_temp",
    22: "flow_setpoint",
}


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def crc16_kermit(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8408 if crc & 1 else crc >> 1
    return crc


def take_frames(buf):
    """Remove and return all complete frames with a valid CRC from buf."""
    frames = []
    while True:
        start = buf.find(HEADER)
        if start < 0:
            del buf[:-2]    # may hold the first bytes of a header
            return frames
        del buf[:start]
        if len(buf) < 7:
            return frames
        size = buf[6] + OVERHEAD
        if buf[6] > MAX_PAYLOAD:
            del buf[:1]
            continue
        if len(buf) < size:
            return frames
        frame = bytes(buf[:size])
        if crc16_kermit(frame[:-2]) == int.from_bytes(frame[-2:], "little"):
            frames.append(frame)
            del buf[:size]
        else:
            del buf[:1]


def decode(frame):
    """Return (measurement, fields)."""
    if frame[3:7] != b"\x84\x17\x00\x11":
        return "ceta_unknown", {"raw": '"%s"' % frame.hex()}
    fields = {}
    for offset, name in TEMPERATURES.items():
        (value,) = struct.unpack_from("<h", frame, offset)
        if value != NO_VALUE:
            fields[name] = "%.1f" % (value / 10)
    fields["heat_demand"] = "%di" % ("boiler_setpoint" in fields)
    fields["unknown_7"] = "%di" % frame[7]
    fields["hot_water_state"] = "%di" % frame[8]
    fields["hot_water_mode"] = "%di" % frame[9]
    return "ceta", fields


class BurnerEstimate:
    """The frame has no burner status, so apply the controller's own switching rule:
    on at setpoint - hysteresis/2, off at setpoint + hysteresis/2 or without a setpoint,
    but not before the minimum running time."""

    def __init__(self):
        self.on = None      # unknown until a switching point is reached
        self.since = 0.0

    def update(self, fields, now):
        if "boiler_temp" not in fields:
            self.on = None
            return None
        temp = float(fields["boiler_temp"])
        setpoint = float(fields.get("boiler_setpoint", "-inf"))
        if temp <= setpoint - BURNER_HYSTERESIS / 2:
            if not self.on:
                self.on, self.since = True, now
        elif temp >= setpoint + BURNER_HYSTERESIS / 2:
            if not self.on or now - self.since >= BURNER_MIN_RUN:
                self.on = False
        return self.on


def to_line(measurement, fields, timestamp=None):
    line = measurement + " " + ",".join("%s=%s" % kv for kv in fields.items())
    return line if timestamp is None else "%s %d" % (line, timestamp * 1e9)


def open_port(path):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        fcntl.ioctl(fd, termios.TIOCEXCL)   # a second reader would steal bytes
        attrs = termios.tcgetattr(fd)
        attrs[0] = attrs[1] = attrs[3] = 0  # raw input, output, local flags
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[4] = attrs[5] = termios.B9600
        attrs[6][termios.VMIN] = attrs[6][termios.VTIME] = 0
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        termios.tcflush(fd, termios.TCIFLUSH)
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_bus(fd, stdin_fd):
    """Yield frames. Returns when Telegraf closes stdin."""
    buf = bytearray()
    synced = False      # the adapter first replays thousands of stale frames
    last_frame = time.monotonic()
    watched = [fd] + ([stdin_fd] if stdin_fd is not None else [])
    while True:
        ready, _, _ = select.select(watched, [], [], QUIET)
        if stdin_fd in ready and not os.read(stdin_fd, 4096):
            return
        if fd in ready:
            data = os.read(fd, 4096)
            if not data:
                raise OSError("port disconnected")
            if synced:
                buf += data
                for frame in take_frames(buf):
                    last_frame = time.monotonic()
                    yield frame
        elif not ready:
            synced = True
        if time.monotonic() - last_frame > STALL:
            raise OSError("no valid frame for %d s" % STALL)


def main():
    args = sys.argv[1:]
    if args and args[0] == "--decode":
        for text in args[1:]:
            for frame in take_frames(bytearray.fromhex(text)):
                print(to_line(*decode(frame)))
        return
    path = args[0] if args else PORT
    # only a pipe signals "Telegraf is gone" through EOF
    stdin_fd = 0 if stat.S_ISFIFO(os.fstat(0).st_mode) else None
    last_time, last_state = 0.0, None
    burner = BurnerEstimate()
    while True:
        fd = None
        try:
            fd = open_port(path)
            for frame in read_bus(fd, stdin_fd):
                measurement, fields = decode(frame)
                now = time.time()
                if measurement == "ceta":
                    burner_on = burner.update(fields, now)
                    if burner_on is not None:
                        fields["burner_estimate"] = "%di" % burner_on
                    state = [fields.get(k) for k in (
                        "hot_water_state", "hot_water_setpoint", "heat_demand",
                        "unknown_7", "hot_water_mode", "burner_estimate")]
                    if state == last_state and 0 <= now - last_time < INTERVAL - 1.5:
                        continue
                    last_time, last_state = now, state
                print(to_line(measurement, fields, now), flush=True)
            return
        except BrokenPipeError:
            return
        except (OSError, termios.error) as err:
            log("E! ceta: %s: %s, retrying in 10 s" % (path, err))
            time.sleep(10)
        finally:
            if fd is not None:
                os.close(fd)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
