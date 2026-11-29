#!/usr/bin/env python3
"""Synthetic GT7 driver for the sender dashboard (maintainer tool, screenshots and demos).

Sends encrypted type-A packets at 60 Hz to 127.0.0.1:PORT: a 600 m loop with tyre, fuel,
gear and pedal changes, and a lap counter that stays within the race's lap count.

  python3 tools/sender-dashboard-demo.py --port 33740 [--seconds 30]
"""
import argparse
import math
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "scripts"))
import gt7_crypto  # noqa: E402

TRACK_M = 600.0
RADIUS = TRACK_M / (2 * math.pi)
HZ = 60.0
TOTAL_LAPS = 12


def speed_at(d, lap):
    """Speed along the lap: two straights and two slow corners, a little slower on some laps."""
    v = 42.0 + 20.0 * math.cos(4 * math.pi * d / TRACK_M)
    return v * (1.0 - 0.012 * ((lap * 7) % 3))


def plain(t, d, lap, last_ms, best_ms, fuel, accel):
    v = speed_at(d % TRACK_M, lap)
    gear = max(1, min(6, int(v / 11.0) + 1))
    rpm = 3500 + (v - (gear - 1) * 11.0) / 11.0 * 4400
    suggested = gear + 1 if rpm > 7400 and gear < 6 else 15
    throttle = 255 if accel > 0 else max(0, int(255 * (0.3 + accel / 30)))
    brake = int(min(255, max(0, -accel * 12))) if accel < -3 else 0
    tyres = (84 + 8 * math.sin(t / 6.0), 92 + 4 * math.sin(t / 5.0), 66 + 3 * math.sin(t / 7.0),
             90 + 9 * math.sin(t / 4.0))
    ang = 2 * math.pi * (d % TRACK_M) / TRACK_M
    b = bytearray(0x128)
    struct.pack_into("<I", b, 0, gt7_crypto.MAGIC)
    struct.pack_into("<fff", b, 0x04, RADIUS * math.cos(ang), 0.0, RADIUS * math.sin(ang))
    struct.pack_into("<f", b, 0x3C, rpm)
    struct.pack_into("<ff", b, 0x44, fuel, 100.0)
    struct.pack_into("<f", b, 0x4C, v)
    struct.pack_into("<4f", b, 0x60, *tyres)
    struct.pack_into("<hh", b, 0x74, lap, TOTAL_LAPS)
    struct.pack_into("<ii", b, 0x78, best_ms, last_ms)
    struct.pack_into("<hh", b, 0x84, 3, 16)
    struct.pack_into("<HH", b, 0x88, 7000, 7800)
    struct.pack_into("<H", b, 0x8E, 1)
    b[0x90], b[0x91], b[0x92] = (gear & 0x0F) | (suggested << 4), throttle, brake
    return bytes(b)


def _args():
    parser = argparse.ArgumentParser(description="Feed synthetic GT7 packets to a sender on this machine.")
    parser.add_argument("--port", type=int, default=33740, help="UDP port the sender listens on (default 33740)")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this long (default: run until stopped)")
    return parser.parse_args()


def main():
    args = _args()
    port, deadline = args.port, args.seconds
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    d, lap, lap_t, last_ms, best_ms, fuel = 0.0, 1, 0.0, -1, -1, 45.0
    t0 = time.monotonic()
    tick = 0
    v_prev = speed_at(0.0, lap)
    pending = None
    while not deadline or time.monotonic() - t0 < deadline:
        t = tick / HZ
        v = speed_at(d % TRACK_M, lap)
        accel = (v - v_prev) * HZ
        v_prev = v
        d += v / HZ
        lap_t += 1.0 / HZ
        fuel -= 1.8 * v / HZ / TRACK_M
        if fuel < 3.0:
            fuel = 45.0
        if d >= lap * TRACK_M and lap >= TOTAL_LAPS:
            d -= lap * TRACK_M
            lap, lap_t, last_ms, best_ms, pending, fuel = 1, 0.0, -1, -1, None, 45.0
        elif d >= lap * TRACK_M:
            lap += 1
            pending = int(round(lap_t * 1000))
            lap_t = 0.0
        elif pending is not None:
            last_ms, pending = pending, None
            best_ms = last_ms if best_ms < 0 else min(best_ms, last_ms)
        sock.sendto(gt7_crypto.encrypt(plain(t, d, lap, last_ms, best_ms, fuel, accel), "A", tick), ("127.0.0.1", port))
        tick += 1
        delay = t0 + tick / HZ - time.monotonic()
        if delay > 0:
            time.sleep(delay)


if __name__ == "__main__":
    main()
