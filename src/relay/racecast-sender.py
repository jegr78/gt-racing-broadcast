#!/usr/bin/env python3
"""Send this console's GT7 telemetry to a racecast relay.

Run it on a device on the same network as the PlayStation. It asks the console for
the base packet format (A), so a dashboard app or SimHub that already receives the
telemetry keeps working, and posts the encrypted packets unchanged to the relay.

  python3 racecast-sender.py --url https://<host>/console/drive/ingest --code CODE

The invite page of the event prints that line with your code. Until Race Control
approves the registration the sender prints that it waits and asks again every 10 s.
A maintainer probe run takes --key and --name instead of --code.

Modes:
  default     heartbeat the console, receive on UDP 33740
  --forward   also pass every packet unchanged to HOST:PORT (SimHub, GT Race Engineer,
              a dashboard on another device); repeat it for several apps
  --listen    no heartbeat: read the packets another app forwards to this port (SimHub)
  --console   the PlayStation's IP address, needed on an iPhone
  --check     test heartbeat, receive and upload for 12 s, send no telemetry, then
              print OK or FAIL (exit code 0 or 1); run it before the session

The sender also shows your own telemetry as a dashboard at http://127.0.0.1:33780/,
read from the packets on this device only; nothing of it goes to the relay.
  --dashboard-lan   serve it to a phone or tablet on the network; the URL carries a token
  --dashboard-port  another port for the page
  --no-dashboard    serve no page
Without --url and --code the sender runs the dashboard alone, for practice.

A firewall that filters inbound UDP must allow 33740, or the --listen port when
another device forwards to it with --bind 0.0.0.0. The console sends from a port of
its own, so the packets do not count as a reply to the heartbeat.

Standard library only, Python 3.8 or newer.
"""
import argparse
import base64
import bisect  # noqa: F401  # the engine copy needs bisect and math in a frozen build
import collections
import hmac
import http.client
import http.server
import io
import json
import math  # noqa: F401
import re
import secrets
import socket
import socketserver
import ssl
import struct
import sys
import threading
import time
import types
import urllib.error
import urllib.parse
import urllib.request

VERSION = "1"
MAGIC = b"RCT1"
MAX_BATCH = 120           # the relay accepts two seconds of packets per post
BACKLOG = 600             # ten seconds of packets wait through an upload outage
HEARTBEAT = b"A"
HEARTBEAT_EVERY_S = 10.0
CONSOLE_PORT = 33739
RECEIVE_PORT = 33740
MIN_PACKET = 0x94         # shorter datagrams are not GT7 telemetry
MAX_PACKET = 512          # the relay refuses longer ones; GT7 sends at most 368 bytes
REFUSED_WAIT_S = 60.0     # a refused link or key is retried once a minute
PENDING_WAIT_S = 10.0     # a registration waiting for Race Control's approval
KEEPALIVE_S = 5.0         # an empty post while the console is quiet keeps the entry slot
RELATCH_S = 30.0          # a discovered console silent this long is searched again
QUIET_S = 2.0             # no packet for this long is an interruption
DISCOVERY_HINT_S = 15.0
STATUS_EVERY_S = 10.0
CHECK_S = 12.0            # below DISCOVERY_HINT_S: the check prints its own hint
CHECK_POSTS = 3
CHECK_MIN_HZ = 50.0       # GT7 sends about 60 packets per second
LATENCY_WINDOW = 200      # the posts the latency stats cover
MAX_POST_MS = 60000
USER_AGENT = "racecast-sender/" + VERSION
CONSOLE_HINT = ("start the sender with --console <PlayStation IP>; Settings, Network, Connection status "
                "on the PlayStation shows it")
DASH_PORT = 33780
DASH_STRIDE = 3           # about 20 Hz of GT7's 60
DASH_STRIDE_BUSY = 12     # while the upload queue holds more than one batch
DASH_CONNECTIONS = 8      # handler threads at once; more connections are closed at once
DASH_PER_CLIENT = 2       # so one device on the LAN cannot lock out the driver's browser
DASH_REQUEST_S = 3.0      # whole-request deadline, so a slow drip cannot hold a slot
ROUTE_PROBE = "192.0.2.1"   # TEST-NET-1: picks the default-route interface, never contacted
NAME = re.compile(r"[A-Za-z0-9 _.\-]{1,32}\Z")   # the relay accepts these names only


# copy of src/scripts/gt7_crypto.py: tools/sync-sender-copies.py keeps it equal
_SRC_GT7_CRYPTO = r'''#!/usr/bin/env python3
"""Pure-Python Salsa20 decryption for the GT7 "Simulator Interface" UDP telemetry.

Vendored (no pip dependency): the toolkit ships as a single frozen binary and the
model is stdlib + external binaries only. Salsa20 is a stream cipher, so the same
XOR routine encrypts and decrypts. Reference: Nenkai/PDTools (MIT), the GT7
community field docs. See docs/superpowers/specs/2026-07-08-gt7-telemetry-pov-hud-design.md
"""
import struct

KEY = b"Simulator Interface Packet GT7 ver 0.0"[:32]
# Per-packet-type IV XOR constant. The heartbeat byte picks the type the console
# streams: 'A' = 296-byte base packet, 'B' = 316 bytes (+ steering, motion),
# '~' = 344 bytes (+ driver pedal input). Each type is a superset of the previous one.
IV_XOR_A = 0xDEADBEAF
IV_XOR = {"A": IV_XOR_A, "B": 0xDEADBEEF, "~": 0x55FABB4F}
# Each type's packet length: only a hint for which key to try first, never proof.
PACKET_LEN = {"A": 0x128, "B": 0x13C, "~": 0x158}
# Decrypted magic (little-endian uint32 at offset 0), the "0S7G" bytes.
MAGIC = 0x47375330

_SIGMA = struct.unpack("<4I", b"expand 32-byte k")
_MASK = 0xFFFFFFFF


def _rotl(v, n):
    v &= _MASK
    return ((v << n) | (v >> (32 - n))) & _MASK


def _quarter(x, a, b, c, d):
    x[b] ^= _rotl(x[a] + x[d], 7)
    x[c] ^= _rotl(x[b] + x[a], 9)
    x[d] ^= _rotl(x[c] + x[b], 13)
    x[a] ^= _rotl(x[d] + x[c], 18)


def _block(key, nonce8, counter8):
    k = struct.unpack("<8I", key)
    n = struct.unpack("<2I", nonce8)
    b = struct.unpack("<2I", counter8)
    state = [
        _SIGMA[0], k[0], k[1], k[2],
        k[3], _SIGMA[1], n[0], n[1],
        b[0], b[1], _SIGMA[2], k[4],
        k[5], k[6], k[7], _SIGMA[3],
    ]
    x = list(state)
    for _ in range(10):                      # 20 rounds = 10 double-rounds
        _quarter(x, 0, 4, 8, 12)             # columns
        _quarter(x, 5, 9, 13, 1)
        _quarter(x, 10, 14, 2, 6)
        _quarter(x, 15, 3, 7, 11)
        _quarter(x, 0, 1, 2, 3)              # rows
        _quarter(x, 5, 6, 7, 4)
        _quarter(x, 10, 11, 8, 9)
        _quarter(x, 15, 12, 13, 14)
    out = [(x[i] + state[i]) & _MASK for i in range(16)]
    return struct.pack("<16I", *out)


def salsa20_xor(key, nonce8, data):
    """XOR `data` with the Salsa20/20 keystream (256-bit key, 64-bit nonce, counter 0)."""
    out = bytearray(len(data))
    for off in range(0, len(data), 64):
        ks = _block(key, nonce8, struct.pack("<Q", off // 64))
        chunk = data[off:off + 64]
        for j, byte in enumerate(chunk):
            out[off + j] = byte ^ ks[j]
    return bytes(out)


# Minimum accepted packet length. The nonce is derived from offset 0x40, but the
# parser (gt7_telemetry.parse_packet) reads fixed fields up to offset 0x92 (brake).
# Requiring the full field span drops a short datagram carrying a valid magic, which
# any LAN host can forge because the key is the fixed public string, instead of
# over-reading and raising struct.error/IndexError deep in the parser.
MIN_PACKET_LEN = 0x94


def decrypt_typed(data):
    """Decrypt a received GT7 packet of any type. Returns (type, plaintext), with type
    one of IV_XOR's keys, or (None, None) if the packet is too short or no type's key
    yields the magic (foreign/corrupt datagram). The type whose length matches is
    tried first and each candidate is tested on the first keystream block only, so a
    well-formed packet costs one magic check (the pure-Python cipher runs at 60 Hz)."""
    kind, nonce = _detect(data)
    return (kind, salsa20_xor(KEY, nonce, data)) if kind else (None, None)


def decrypt_head(data, size=0x80):
    """Like decrypt_typed, but decrypts only the first `size` bytes: enough for the
    magic and the packet id at 0x70 at less than half the cost of a whole packet."""
    if len(data) < MIN_PACKET_LEN:
        return None, None
    iv1 = struct.unpack_from("<I", data, 0x40)[0]
    for kind in sorted(IV_XOR, key=lambda k: PACKET_LEN[k] != len(data)):
        head = salsa20_xor(KEY, struct.pack("<II", iv1 ^ IV_XOR[kind], iv1), data[:size])
        if struct.unpack_from("<I", head, 0)[0] == MAGIC:
            return kind, head
    return None, None


def _detect(data):
    if len(data) < MIN_PACKET_LEN:
        return None, None
    iv1 = struct.unpack_from("<I", data, 0x40)[0]
    order = sorted(IV_XOR, key=lambda kind: PACKET_LEN[kind] != len(data))   # stable
    for kind in order:
        nonce = struct.pack("<II", iv1 ^ IV_XOR[kind], iv1)
        if struct.unpack_from("<I", salsa20_xor(KEY, nonce, data[:4]), 0)[0] == MAGIC:
            return kind, nonce
    return None, None


def encrypt(plain, kind="A", iv=0):
    """Encrypt a decrypted packet the way the console sends type `kind`: cut to or
    zero-padded to the type's length, keyed by `iv` (uint32), which travels in clear
    at 0x40. Replay tools and the relay's `/A` forward targets (gt7_forward) use it."""
    size = PACKET_LEN[kind]
    data = bytes(plain[:size]).ljust(size, b"\0")
    nonce = struct.pack("<II", (iv ^ IV_XOR[kind]) & _MASK, iv & _MASK)
    out = bytearray(salsa20_xor(KEY, nonce, data))
    struct.pack_into("<I", out, 0x40, iv & _MASK)
    return bytes(out)


def decrypt_packet(data):
    """Decrypt a received GT7 packet of any type. Returns the plaintext, or None if
    the packet is too short or the magic does not match (foreign/corrupt datagram)."""
    return decrypt_typed(data)[1]
'''


# copy of src/scripts/gt7_dash_engine.py: tools/sync-sender-copies.py keeps it equal
_SRC_GT7_DASH_ENGINE = r'''"""Dashboard engine for the driver's own GT7 telemetry.

Stdlib only and Python 3.8 syntax, because the sender carries this file verbatim.
`parse` reads a decrypted packet, `DashEngine.update` folds packets in and
`DashEngine.snapshot` returns a JSON-safe dict for the dashboard page.
"""
import bisect
import collections
import math
import struct

OFF_POS = 0x04
OFF_RPM = 0x3C
OFF_FUEL_LEVEL = 0x44
OFF_FUEL_CAP = 0x48
OFF_SPEED = 0x4C
OFF_TYRE_FL = 0x60
OFF_LAP = 0x74
OFF_TOTAL_LAPS = 0x76
OFF_BEST_MS = 0x78
OFF_LAST_MS = 0x7C
OFF_RACE_POSITION = 0x84
OFF_RPM_ALERT = 0x88
OFF_FLAGS = 0x8E
OFF_GEAR = 0x90
OFF_THROTTLE = 0x91
OFF_BRAKE = 0x92
MIN_LEN = 0x128

FLAG_ON_TRACK = 1 << 0
FLAG_PAUSED = 1 << 1
FLAG_LOADING = 1 << 2

TYRE_AVG_S = 30.0
TRACE_S = 5.0
SECTOR_M = 200.0
SLOW_LAP = 1.10
TYRE_BANDS = (70.0, 85.0, 95.0)

SAMPLE_M = 4.0
MAX_SAMPLES = 10000
GT7_TIME_WINDOW_S = 3.0
MAX_GAP_S = 2.0
STOPPED_MPS = 0.5
PIT_STOP_S = 2.0
FUEL_RISE_L = 0.05
SESSION_JUMP_M = 500.0
TREND_S = 1.5
TREND_DEADBAND = 0.02

Packet = collections.namedtuple("Packet", (
    "speed_mps", "rpm", "rpm_alert_min", "rpm_alert_max", "gear", "suggested_gear",
    "throttle", "brake", "fuel_level", "fuel_capacity", "tyre_temp", "lap", "total_laps",
    "best_ms", "last_ms", "position", "car_count", "on_track", "paused", "loading",
    "pos_x", "pos_z"))


def _f(plain, off):
    v = struct.unpack_from("<f", plain, off)[0]
    return v if math.isfinite(v) else 0.0


def parse(plain):
    """Decode a decrypted GT7 packet; None when the buffer is too short."""
    if plain is None or len(plain) < MIN_LEN:
        return None
    flags = struct.unpack_from("<H", plain, OFF_FLAGS)[0]
    position, cars = struct.unpack_from("<hh", plain, OFF_RACE_POSITION)
    cars = cars if cars > 0 else None
    position = position if cars is not None and 1 <= position <= cars else None
    alert_min, alert_max = struct.unpack_from("<HH", plain, OFF_RPM_ALERT)
    gear_byte = plain[OFF_GEAR]
    suggested = gear_byte >> 4
    return Packet(
        speed_mps=_f(plain, OFF_SPEED),
        rpm=_f(plain, OFF_RPM),
        rpm_alert_min=alert_min,
        rpm_alert_max=alert_max,
        gear=gear_byte & 0x0F,
        suggested_gear=None if suggested == 15 else suggested,
        throttle=plain[OFF_THROTTLE],
        brake=plain[OFF_BRAKE],
        fuel_level=_f(plain, OFF_FUEL_LEVEL),
        fuel_capacity=_f(plain, OFF_FUEL_CAP),
        tyre_temp=tuple(_f(plain, OFF_TYRE_FL + 4 * i) for i in range(4)),
        lap=struct.unpack_from("<h", plain, OFF_LAP)[0],
        total_laps=struct.unpack_from("<h", plain, OFF_TOTAL_LAPS)[0],
        best_ms=struct.unpack_from("<i", plain, OFF_BEST_MS)[0],
        last_ms=struct.unpack_from("<i", plain, OFF_LAST_MS)[0],
        position=position,
        car_count=cars,
        on_track=bool(flags & FLAG_ON_TRACK),
        paused=bool(flags & FLAG_PAUSED),
        loading=bool(flags & FLAG_LOADING),
        pos_x=_f(plain, OFF_POS),
        pos_z=_f(plain, OFF_POS + 8),
    )


def band(temp_c, thresholds=TYRE_BANDS):
    """The HUD's tyre band name for a temperature."""
    cold, opt_hi, crit = thresholds
    if temp_c < cold:
        return "cold"
    if temp_c <= opt_hi:
        return "optimal"
    if temp_c <= crit:
        return "hot"
    return "critical"


def _interp(dists, times, d):
    i = bisect.bisect_left(dists, d)
    if i <= 0:
        return times[0]
    if i >= len(dists):
        return times[-1]
    d0, d1 = dists[i - 1], dists[i]
    t0, t1 = times[i - 1], times[i]
    if d1 <= d0:
        return t1
    return t0 + (t1 - t0) * (d - d0) / (d1 - d0)


def sector_times(dists, times):
    """Times of the full SECTOR_M mini-sectors and of the remainder after the last one."""
    total_d, total_t = dists[-1], times[-1]
    out = []
    prev = 0.0
    k = 1
    while k * SECTOR_M <= total_d:
        t = _interp(dists, times, k * SECTOR_M)
        out.append(t - prev)
        prev = t
        k += 1
    return out, total_t - prev


def _optimal(laps):
    """Best full sectors up to the fastest lap's count plus its remainder, capped at it."""
    if not laps:
        return None
    fastest = min(laps, key=lambda c: c[0])
    total = fastest[3]
    for i in range(len(fastest[2])):
        total += min(c[2][i] for c in laps if len(c[2]) > i)
    return min(total, fastest[0])


class _Lap(object):
    __slots__ = ("elapsed", "distance", "dists", "times", "last_t", "dirty", "pit",
                 "out", "at_line", "stopped_s", "fuel_start", "fuel_min", "fuel_end")

    def __init__(self, last_t, out, fuel_start, at_line):
        self.at_line = at_line
        self.elapsed = 0.0
        self.distance = 0.0
        self.dists = [0.0]
        self.times = [0.0]
        self.last_t = last_t
        self.dirty = False
        self.pit = False
        self.out = out
        self.stopped_s = 0.0
        self.fuel_start = fuel_start
        self.fuel_min = fuel_start
        self.fuel_end = fuel_start

    def add(self, pkt, now):
        dt = now - self.last_t
        self.last_t = now
        level = pkt.fuel_level
        if self.fuel_start is None:
            self.fuel_start = self.fuel_min = level
        self.fuel_min = min(self.fuel_min, level)
        self.fuel_end = level
        if level > self.fuel_min + FUEL_RISE_L:
            self.pit = True
        if dt <= 0:
            return
        if dt > MAX_GAP_S or pkt.paused or pkt.loading or not pkt.on_track:
            self.dirty = True
            return
        self.elapsed += dt
        self.distance += max(0.0, pkt.speed_mps) * dt
        if pkt.speed_mps < STOPPED_MPS:
            self.stopped_s += dt
            if self.stopped_s >= PIT_STOP_S:
                self.pit = True
        else:
            self.stopped_s = 0.0
        if self.distance >= self.dists[-1] + SAMPLE_M:
            if len(self.dists) >= MAX_SAMPLES:
                self.dirty = True
                return
            self.dists.append(self.distance)
            self.times.append(self.elapsed)


class DashEngine(object):
    """Folds GT7 packets into the driver dashboard's numbers."""

    def __init__(self):
        self._last = None
        self._now = None
        self._lap_num = None
        self._lap = None
        self._track_pos = None
        self._tyres = collections.deque()
        self._trace = collections.deque()
        self._reset_session()

    def _reset_session(self):
        self._pending = None
        self._best = None
        self._clean = []
        self._ref = None
        self._delta_hist = collections.deque()

    def update(self, pkt, now):
        last = self._last
        if self._lap_num is None:
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap < self._lap_num or self._jumped(pkt):
            self._reset_session()
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap > self._lap_num:
            closing = self._lap
            if self._pending is not None:
                self._settle(self._pending[0].elapsed, False)
            gap = now - closing.last_t > MAX_GAP_S
            if gap:
                closing.dirty = True
            self._pending = (closing, last.last_ms, now)
            self._open(pkt, now if gap else closing.last_t, out=closing.pit,
                       fuel_start=last.fuel_level, at_line=True)
        self._lap.add(pkt, now)
        if self._pending is not None:
            closing, before, line_t = self._pending
            if now - line_t <= GT7_TIME_WINDOW_S:
                if pkt.last_ms > 0 and pkt.last_ms != before:
                    self._settle(pkt.last_ms / 1000.0, True)
            else:
                self._settle(closing.elapsed, False)
        if pkt.on_track:
            self._track_pos = (pkt.pos_x, pkt.pos_z)
        self._last = pkt
        self._now = now
        self._tyres.append((now, pkt.tyre_temp))
        while self._tyres and self._tyres[0][0] < now - TYRE_AVG_S:
            self._tyres.popleft()
        self._trace.append((now, pkt.throttle / 255.0, pkt.brake / 255.0))
        while self._trace and self._trace[0][0] < now - TRACE_S:
            self._trace.popleft()
        d = self._delta()
        if d is not None:
            self._delta_hist.append((now, d))
            while self._delta_hist and self._delta_hist[0][0] < now - TREND_S:
                self._delta_hist.popleft()

    def _jumped(self, pkt):
        if not pkt.on_track or self._track_pos is None:
            return False
        dx = pkt.pos_x - self._track_pos[0]
        dz = pkt.pos_z - self._track_pos[1]
        return math.hypot(dx, dz) > SESSION_JUMP_M

    def _open(self, pkt, last_t, out, fuel_start, at_line):
        self._lap_num = pkt.lap
        self._lap = _Lap(last_t, out, fuel_start, at_line)
        self._delta_hist.clear()

    def _settle(self, lap_s, from_gt7):
        lap = self._pending[0]
        self._pending = None
        if not lap_s > 0 or not (lap.at_line or from_gt7):
            return
        if from_gt7 or not lap.dirty:
            self._best = lap_s if self._best is None else min(self._best, lap_s)
        if lap.dirty or lap.pit or lap.out:
            return
        scale = lap_s / lap.elapsed if lap.elapsed > 0 else 1.0
        dists = list(lap.dists)
        times = [t * scale for t in lap.times]
        if lap.distance > dists[-1]:
            dists.append(lap.distance)
            times.append(lap_s)
        times[-1] = lap_s
        sectors, remainder = sector_times(dists, times)
        self._clean.append((lap_s, lap.fuel_start - lap.fuel_end, sectors, remainder))
        if self._ref is None or lap_s < self._ref[0]:
            self._ref = (lap_s, dists, times)

    def _delta(self):
        if self._ref is None or self._lap is None:
            return None
        _, dists, times = self._ref
        return self._lap.elapsed - _interp(dists, times, self._lap.distance)

    def _trend(self):
        if self._ref is None or len(self._delta_hist) < 2:
            return None
        diff = self._delta_hist[-1][1] - self._delta_hist[0][1]
        if diff > TREND_DEADBAND:
            return "up"
        if diff < -TREND_DEADBAND:
            return "down"
        return "flat"

    def _tyre_avg(self):
        if not self._tyres:
            return (0.0, 0.0, 0.0, 0.0)
        n = len(self._tyres)
        return tuple(sum(t[1][i] for t in self._tyres) / n for i in range(4))

    def snapshot(self):
        """The dashboard's current numbers, JSON-safe."""
        pkt = self._last
        if pkt is None:
            pkt = Packet(0.0, 0.0, 0, 0, 0, None, 0, 0, 0.0, 0.0, (0.0, 0.0, 0.0, 0.0),
                         0, 0, -1, -1, None, None, False, False, False, 0.0, 0.0)
        tyre_avg = self._tyre_avg()
        laps = [c for c in self._clean if c[0] <= SLOW_LAP * self._best]
        avg_s = sum(c[0] for c in laps) / len(laps) if laps else None
        per_lap = sum(c[1] for c in laps) / len(laps) if laps else None
        laps_left = time_left = None
        if per_lap is not None and per_lap > 0:
            laps_left = pkt.fuel_level / per_lap
            if avg_s is not None:
                time_left = laps_left * avg_s
        else:
            per_lap = None
        delta = self._delta()
        predicted = self._ref[0] + delta if delta is not None else None
        optimal = _optimal(laps)
        now = self._now if self._now is not None else 0.0
        return {
            "speed_mps": pkt.speed_mps,
            "gear": pkt.gear,
            "suggested_gear": pkt.suggested_gear,
            "rpm": pkt.rpm,
            "rpm_max": pkt.rpm_alert_max,
            "shift": pkt.rpm_alert_min > 0 and pkt.rpm >= pkt.rpm_alert_min,
            "throttle": pkt.throttle / 255.0,
            "brake": pkt.brake / 255.0,
            "tyre_now": list(pkt.tyre_temp),
            "tyre_avg": list(tyre_avg),
            "tyre_band_now": [band(t) for t in pkt.tyre_temp],
            "tyre_band_avg": [band(t) for t in tyre_avg],
            "fuel": {"level": pkt.fuel_level, "capacity": pkt.fuel_capacity,
                     "per_lap": per_lap, "laps_left": laps_left, "time_left_s": time_left},
            "lap": pkt.lap,
            "total_laps": pkt.total_laps if pkt.total_laps > 0 else None,
            "position": pkt.position,
            "car_count": pkt.car_count,
            "lap_clock_s": self._lap.elapsed if self._lap is not None else 0.0,
            "predicted_s": predicted,
            "delta_s": delta,
            "delta_trend": self._trend(),
            "last_s": pkt.last_ms / 1000.0 if pkt.last_ms > 0 else None,
            "best_s": pkt.best_ms / 1000.0 if pkt.best_ms > 0 else None,
            "avg_s": avg_s,
            "clean_laps": len(laps),
            "optimal_s": optimal,
            "trace": [[t - now, thr, brk] for t, thr, brk in self._trace],
        }
'''


# copy of src/ui/telemetry-widgets.js: tools/sync-sender-copies.py keeps it equal
TELEMETRY_WIDGETS_JS = r''''''


# copy of src/relay/sender-dashboard.html: tools/sync-sender-copies.py keeps it equal
DASHBOARD_HTML = r''''''


def _load_copy(name, src):
    """Run a pinned source copy as a module of its own; works in a frozen binary too."""
    mod = types.ModuleType(name)
    exec(compile(src, "<racecast-sender:" + name + ">", "exec"), mod.__dict__)
    return mod


gt7_crypto = _load_copy("gt7_crypto", _SRC_GT7_CRYPTO)
gt7_dash_engine = _load_copy("gt7_dash_engine", _SRC_GT7_DASH_ENGINE)


def encode_batch(packets):
    """The relay's batch format, version 1: MAGIC, then per packet a big-endian uint16
    length and the packet bytes as received."""
    return MAGIC + b"".join(struct.pack(">H", len(p)) + p for p in packets)


def default_bind(console=None, listen=None):
    """The local address to receive on: loopback in listen mode (the other app forwards
    on this device), else the interface that reaches the console, or the default-route
    interface while the console is unknown. None when no interface can be found. Never
    all interfaces: the sender has no business on a VPN or a second network."""
    if listen is not None:
        return "127.0.0.1"
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((console or ROUTE_PROBE, CONSOLE_PORT))   # UDP connect sends nothing
        return probe.getsockname()[0]
    except OSError:
        return None
    finally:
        probe.close()


REFUSED = {   # what the driver does about a refusal; the sender retries once a minute
    401: "Check the link and the code",
    403: "Register again on the invite page",
    404: "Check the link: the event may not run yet",
    409: "Someone else sends for this entry: ask the producer",
    429: "Retrying in a minute",
}


def _reason(exc):
    """The relay's error text from a refused post, or the HTTP reason."""
    try:
        return json.loads(exc.read().decode("utf-8", "replace"))["error"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return exc.reason or "refused"


class Connection:
    """One kept-open connection to the relay, called like urllib's urlopen for a POST.
    Never follows a redirect: a reply of 300 or more raises HTTPError. After an error
    the next call connects again. A post on a reused connection that the relay closed
    in the meantime goes out once more on a new one; a timeout is never repeated."""

    _CLOSED = (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError,
               ConnectionAbortedError, ssl.SSLEOFError)

    def __init__(self):
        self._conn = None
        self._target = None
        self._tls = ssl.create_default_context()
        self._lock = threading.Lock()

    def _new(self, scheme, host, port, timeout):
        """A connection to the relay. When getproxies() names a proxy for the scheme and
        proxy_bypass() does not exempt host:port, it runs through a CONNECT tunnel to the
        relay, for http too; TLS inside the tunnel checks the relay's name. A port left
        out is the scheme's, for the relay and for the proxy, as urlopen does."""
        port = port or (443 if scheme == "https" else 80)
        proxy = urllib.request.getproxies().get(scheme)
        netloc = ("[%s]" % host if ":" in host else host) + ":%d" % port
        if proxy and urllib.request.proxy_bypass(netloc):
            proxy = None
        target = (host, port)
        if proxy:
            via = urllib.parse.urlsplit(proxy if "://" in proxy else "http://" + proxy)
            target = (via.hostname, via.port or (443 if scheme == "https" else 80))
        if scheme == "https":
            conn = http.client.HTTPSConnection(*target, timeout=timeout, context=self._tls)
        else:
            conn = http.client.HTTPConnection(*target, timeout=timeout)
        if proxy:
            auth = {}
            if via.username is not None:
                login = "%s:%s" % (urllib.parse.unquote(via.username),
                                   urllib.parse.unquote(via.password or ""))
                auth["Proxy-Authorization"] = "Basic " + base64.b64encode(login.encode()).decode()
            conn.set_tunnel(host, port, headers=auth)
        return conn

    def close(self):
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __call__(self, req, timeout):
        url = urllib.parse.urlsplit(req.full_url)
        if url.scheme not in ("http", "https") or not url.hostname:
            raise ValueError("the relay URL must start with http:// or https://")
        target = (url.scheme, url.hostname, url.port)
        path = url.path + ("?" + url.query if url.query else "")
        with self._lock:
            if target != self._target:
                self.close()
                self._target = target
            again = self._conn is not None
            while True:
                if self._conn is None:
                    self._conn = self._new(url.scheme, url.hostname, url.port, timeout)
                try:
                    self._conn.request("POST", path, body=req.data, headers=dict(req.header_items()))
                    resp = self._conn.getresponse()
                    body = resp.read()
                except self._CLOSED:
                    self.close()
                    if again:
                        again = False
                        continue
                    raise
                except BaseException:
                    self.close()             # never reuse a connection a request stopped half-way
                    raise
                if resp.will_close:
                    self.close()
                if resp.status >= 300:
                    raise urllib.error.HTTPError(req.full_url, resp.status, resp.reason,
                                                 resp.headers, io.BytesIO(body))
                return io.BytesIO(body)


def flush(up, poster, wait=10.0):
    """Post what is still queued once the poster has stopped. False, and nothing posted,
    while it still runs: a post beside it could send a batch twice."""
    poster.join(wait)
    if poster.is_alive():
        return False
    deadline = time.monotonic() + wait
    while up.pending() and up._failing_since is None and time.monotonic() < deadline:
        up.post_once()
    return True


def _say(line):
    print(time.strftime("%H:%M:%S ") + line, flush=True)


class Uploader:
    """Posts queued packets to the relay at the rate it asks for. Thread-safe."""

    def __init__(self, url, key=None, name=None, rate_hz=20.0, opener=None, say=_say,
                 clock=time.monotonic, code=None):
        if code:
            self.url, self._auth = url, {"X-Driver-Code": code}
        else:
            self.url = url + ("&" if "?" in url else "?") + "sender=" + urllib.parse.quote(name)
            self._auth = {"X-Probe-Key": key}
        self.rate_hz = rate_hz
        self._open = opener or Connection()
        self._say = say
        self._clock = clock
        self._lock = threading.Lock()
        self._queue = collections.deque()        # (sequence, packet)
        self._seq = 0
        self._inflight = None                    # last sequence of the post under way
        self._evicted_inflight = 0
        self.stats = dict.fromkeys(("posted", "dropped", "post_failed", "rejected"), 0)
        self.extra_stats = lambda: {}
        self._failing_since = None
        self._waiting = False
        self._failures = 0                       # consecutive, for the backoff
        self._last_post = clock()
        self.latencies = collections.deque(maxlen=2000)

    def put(self, packet):
        with self._lock:
            if len(self._queue) >= BACKLOG:
                seq, _packet = self._queue.popleft()
                if self._inflight is not None and seq <= self._inflight:
                    self._evicted_inflight += 1  # still delivered, unless that post fails
                else:
                    self.stats["dropped"] += 1
            self._seq += 1
            self._queue.append((self._seq, packet))

    def _remove_through(self, last):
        """Drop the queued packets up to sequence `last`, whatever put() evicted since."""
        with self._lock:
            while self._queue and self._queue[0][0] <= last:
                self._queue.popleft()

    def pending(self):
        with self._lock:
            return len(self._queue)

    def queued(self):
        return self.pending()

    def post_once(self):
        """Post up to MAX_BATCH queued packets; returns the seconds until the next try."""
        with self._lock:
            batch = [self._queue[i] for i in range(min(MAX_BATCH, len(self._queue)))]
            if batch:
                self._inflight, self._evicted_inflight = batch[-1][0], 0
        if not batch and self._clock() - self._last_post < KEEPALIVE_S:
            return 1.0 / self.rate_hz
        last = batch[-1][0] if batch else None
        req = self._request([p for _s, p in batch])
        started = time.perf_counter()        # monotonic ticks in ~15 ms steps on Windows
        try:
            with self._open(req, timeout=5) as resp:
                reply = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 400:              # this batch can never be accepted: drop it
                self._settle(delivered=True)     # counted as rejected below, not as dropped
                self._remove_through(last)
                self.stats["rejected"] += len(batch)
                return self._failed("the relay refused a batch (400)", wait=1.0 / self.rate_hz)
            if exc.code == 410:              # this code never works again
                self._failed(f"the relay answered 410 ({_reason(exc)}). Start the sender again "
                             "with the new code", repeat=True)
                return None
            if exc.code == 423:              # the relay takes nothing before the approval
                self._settle(delivered=True)
                if last is not None:
                    self._remove_through(last)
                if not self._waiting:
                    self._waiting = True
                    self._say("%s. Trying again every %.0f s" % (_reason(exc), PENDING_WAIT_S))
                return PENDING_WAIT_S
            if exc.code in REFUSED:
                return self._failed(f"the relay answered {exc.code} ({_reason(exc)}). "
                                    + REFUSED[exc.code], wait=REFUSED_WAIT_S, repeat=True)
            return self._failed(f"the relay answered {exc.code}")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            return self._failed(f"cannot reach the relay ({exc})")
        self.latencies.append(time.perf_counter() - started)
        self._last_post = self._clock()
        self._settle(delivered=True)
        if last is not None:
            self._remove_through(last)
        self._failures = 0
        with self._lock:
            self.stats["posted"] += 1
        if self._waiting:
            self._waiting = False
            self._say("approved: sending telemetry")
        if self._failing_since is not None:
            self._say("upload works again after %.0f s" % (self._clock() - self._failing_since))
            self._failing_since = None
        rate = reply.get("rate_hz") if isinstance(reply, dict) else None
        if isinstance(rate, (int, float)) and 1 <= rate <= 60:
            self.rate_hz = float(rate)
        return 1.0 / self.rate_hz

    def _request(self, packets):
        stats = dict(self.stats, **self.extra_stats(), **self._latency_stats())
        return urllib.request.Request(self.url, data=encode_batch(packets), method="POST", headers={
            "Content-Type": "application/octet-stream", "User-Agent": USER_AGENT,
            "X-Sender-Stats": json.dumps(stats), **self._auth})

    def _latency_stats(self):
        recent = sorted(list(self.latencies)[-LATENCY_WINDOW:])
        if not recent:
            return {}
        def ms(q):
            return min(MAX_POST_MS, max(0, round(recent[min(len(recent) - 1, int(q * len(recent)))] * 1000)))
        return {"post_ms_p50": ms(0.5), "post_ms_p95": ms(0.95)}

    def check(self, posts=CHECK_POSTS):
        """Post `posts` empty batches: (ok, what the driver reads, median seconds or None)."""
        took, verdict = [], None
        for _ in range(posts):
            started = time.perf_counter()
            try:
                with self._open(self._request([]), timeout=5) as resp:
                    resp.read()
                verdict = (True, "approved, the broadcast takes your telemetry")
            except urllib.error.HTTPError as exc:
                if exc.code == 423:
                    verdict = (True, "registered, waiting for approval by Race Control. "
                                     "Start the sender anyway; it waits")
                else:
                    hint = REFUSED.get(exc.code)
                    return False, f"the relay answered {exc.code} ({_reason(exc)})" + \
                        (f". {hint}" if hint else ""), None
            except (OSError, ValueError, http.client.HTTPException) as exc:
                return False, f"cannot reach the relay ({exc}). Check the link and this device's " \
                              "internet connection", None
            took.append(time.perf_counter() - started)
        took.sort()
        return verdict[0], verdict[1], took[len(took) // 2]

    def _settle(self, delivered):
        with self._lock:
            if not delivered:
                self.stats["dropped"] += self._evicted_inflight
            self._inflight, self._evicted_inflight = None, 0

    def _failed(self, why, wait=None, repeat=False):
        self._settle(delivered=False)
        self.stats["post_failed"] += 1
        self._failures += 1
        if self._failing_since is None or repeat:
            self._failing_since = self._failing_since or self._clock()
            self._say("upload interrupted: " + why + ("" if repeat else ". Retrying"))
        return wait if wait is not None else min(5.0, 0.5 * 2 ** min(self._failures, 4))

    def run(self, stop):
        while not stop.is_set():
            wait = self.post_once()
            if wait is None:
                stop.set()                   # the relay dropped this code for good
                return
            stop.wait(wait)


class NullUploader:
    """Takes the packets of a practice run: nothing is uploaded."""

    def __init__(self):
        self.stats = dict.fromkeys(("posted", "dropped", "post_failed", "rejected"), 0)
        self.extra_stats = lambda: {}

    def put(self, packet):
        pass

    def queued(self):
        return 0


class DashboardFeed:
    """Decrypts a share of the received packets into the dashboard engine on a worker
    thread; fewer while the upload queue waits, so the upload always wins."""

    def __init__(self, uploader, clock=time.monotonic):
        self._up = uploader
        self._clock = clock
        self._inbox = collections.deque(maxlen=2)
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._engine = gt7_dash_engine.DashEngine()
        self._fed = False
        self._count = 0
        self._thread = None
        self.stride = DASH_STRIDE
        self.decrypted = 0

    def offer(self, data):
        self.stride = DASH_STRIDE_BUSY if self._up.queued() > MAX_BATCH else DASH_STRIDE
        self._count += 1
        if self._count >= self.stride:
            self._count = 0
            self._inbox.append((self._clock(), data))
            self._wake.set()

    def drain(self):
        while True:
            try:
                now, data = self._inbox.popleft()
            except IndexError:
                return
            self.decrypted += 1
            try:
                plain = gt7_crypto.decrypt_packet(data)
                pkt = gt7_dash_engine.parse(plain) if plain else None
                if pkt is not None:
                    with self._lock:
                        self._engine.update(pkt, now)
                        self._fed = True
            except Exception:  # noqa: BLE001  # one odd packet never ends the dashboard
                pass

    def snapshot(self):
        with self._lock:
            return self._engine.snapshot() if self._fed else None

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(0.5)
            self._wake.clear()
            self.drain()

    def start(self):
        self._thread = threading.Thread(target=self._run, name="dashboard", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(1.0)


def _finite(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _snapshot_json(snapshot):
    if snapshot is None:
        return json.dumps({"ok": False})
    return json.dumps(dict(_finite(snapshot), ok=True), allow_nan=False)


def _lan_url(address, port, token):
    if not address or address == "0.0.0.0" or address.startswith("127."):
        address = "<this device's IP>"
    return "http://%s:%d/?t=%s" % (address, port, token)


class _DashboardHandler(http.server.BaseHTTPRequestHandler):
    timeout = DASH_REQUEST_S

    def setup(self):
        super().setup()
        self._deadline = threading.Timer(DASH_REQUEST_S, self._expire)
        self._deadline.daemon = True
        self._deadline.start()

    def _expire(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # already closed

    def finish(self):
        self._deadline.cancel()
        super().finish()

    def log_message(self, *args):
        pass

    def _send(self, status, ctype, body):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _allowed(self, query):
        server = self.server
        if server.token is not None:
            given = (urllib.parse.parse_qs(query).get("t") or [""])[0]
            return hmac.compare_digest(given.encode("utf-8"), server.token.encode("utf-8"))
        port = server.server_address[1]
        return self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if not self._allowed(query):
            self._send(403, "text/plain; charset=utf-8", b"forbidden")
        elif path == "/":
            widgets = "<script>" + TELEMETRY_WIDGETS_JS.replace("</script", "<\\/script") + "</script>"
            page = DASHBOARD_HTML.replace("<!--WIDGETS-->", widgets)
            self._send(200, "text/html; charset=utf-8", page.encode("utf-8"))
        elif path == "/data":
            body = _snapshot_json(self.server.feed.snapshot())
            self._send(200, "application/json", body.encode("utf-8"))
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found")


class DashboardServer(http.server.ThreadingHTTPServer):
    """The driver's dashboard page and its data: on this device only, or on the LAN with
    a token in the URL. Binds at construction (OSError when it cannot serve on the port)."""

    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # Linux still refuses a live listener; Windows binds exclusively

    def __init__(self, feed, host="127.0.0.1", port=DASH_PORT, token=None, address=None):
        self.feed, self.token, self.address = feed, token, address
        self._slots = threading.BoundedSemaphore(DASH_CONNECTIONS)
        self._clients, self._clients_lock = {}, threading.Lock()
        super().__init__((host, port), _DashboardHandler)
        self._thread = None

    def _admit(self, client_address):
        """Take a slot for this client, or False when it or the server is at its cap."""
        host = client_address[0]
        capped = not (host.startswith("127.") or host == "::1")    # the driver's own browser
        with self._clients_lock:
            if (capped and self._clients.get(host, 0) >= DASH_PER_CLIENT) or not self._slots.acquire(blocking=False):
                return False
            self._clients[host] = self._clients.get(host, 0) + 1
            return True

    def _leave(self, client_address):
        host = client_address[0]
        with self._clients_lock:
            self._clients[host] -= 1
            if not self._clients[host]:
                del self._clients[host]
            self._slots.release()

    def process_request(self, request, client_address):
        if not self._admit(client_address):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._leave(client_address)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._leave(client_address)

    def server_bind(self):
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socketserver.TCPServer.server_bind(self)    # HTTPServer's would wait on a reverse DNS lookup
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):
            super().handle_error(request, client_address)   # a dropped phone connection is no error

    def start(self):
        self._thread = threading.Thread(target=self.serve_forever, name="dashboard-http", daemon=True)
        self._thread.start()
        port = self.server_address[1]
        if self.token is not None:
            return _lan_url(self.address, port, self.token)
        return "http://127.0.0.1:%d/" % port

    def close(self):
        if self._thread is not None:
            self.shutdown()
        self.server_close()


class Sender:
    """Receives the console's packets and hands them to the uploader."""

    def __init__(self, uploader, console=None, listen=None, forward=None, bind=None,
                 console_port=CONSOLE_PORT, receive_port=RECEIVE_PORT, say=_say,
                 clock=time.monotonic):
        self.up = uploader
        self.dash = None
        self.console = console
        self._pinned = console is not None        # --console: never searched again
        self.listen = listen
        self.forward, self._fwd, self.forward_stats, self._fwd_warned = [], {}, {}, set()
        self.console_port = console_port
        self.say = say
        self.clock = clock
        port = listen if listen is not None else receive_port
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if listen is None:
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows lets a second program bind the same UDP port unless it is exclusive.
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        bind = bind or default_bind(console, listen)
        if not bind:
            raise OSError("no network interface found: pass --bind <this device's LAN address>")
        try:
            self.sock.bind((bind, port))
        except OSError:
            self.sock.close()
            raise
        self.bind_addr = bind
        self._open_forward([tuple(t) for t in ([forward] if isinstance(forward, tuple) else forward or [])])
        self._swept = False              # a search went address by address
        self.sock.settimeout(0.5)
        self.stats = dict.fromkeys(("received", "forwarded", "interruptions", "heartbeats",
                                    "oversized"), 0)
        uploader.extra_stats = lambda: dict(self.stats)
        self._last_rx = None
        self._quiet = False
        self.heartbeat_failed = 0
        self.first_rx = None            # (clock, received) at the first packet
        self._search_hinted = False

    def heartbeat(self):
        target = self.console or "255.255.255.255"
        try:
            self.sock.sendto(HEARTBEAT, (target, self.console_port))
            self.stats["heartbeats"] += 1
            return
        except OSError as exc:
            if self.console:
                self.heartbeat_failed += 1
                self.say(f"heartbeat to {target} failed: {exc}")
                return
            error = exc
        # iOS refuses the broadcast but lets unicast through: this round goes address by address.
        if not self._swept:
            self.say(f"the broadcast failed ({error}): searching the local network address by address")
        self._swept = True
        self._heartbeat_each(error)

    def _heartbeat_each(self, error):
        """One heartbeat to every other address of the bound interface's /24."""
        net, _, own = self.bind_addr.rpartition(".")
        if self.bind_addr == "0.0.0.0" or self.bind_addr.startswith("127."):
            net = None
        sent = 0
        for host in range(1, 255) if net else ():
            if str(host) == own:
                continue
            try:
                self.sock.sendto(HEARTBEAT, (f"{net}.{host}", self.console_port))
                sent += 1
            except OSError as exc:
                error = exc
        if sent:
            self.stats["heartbeats"] += 1
            return
        self.heartbeat_failed += 1
        hint = ""
        if not self._search_hinted:
            self._search_hinted = True
            hint = ". " + CONSOLE_HINT
        where = f"no address of {net}.0/24 took a heartbeat" if net else "the search needs the device's network address"
        self.say(f"{where}: {error}{hint}")

    def receive_once(self):
        try:
            data, addr = self.sock.recvfrom(4096)
        except socket.timeout:
            return False
        except ConnectionResetError:
            return False  # Windows reports an ICMP port unreachable of a heartbeat here
        except OSError as exc:
            if getattr(exc, "winerror", None) == 10040:   # a datagram over 4096 bytes
                self.stats["oversized"] += 1
                return False
            raise
        if len(data) < MIN_PACKET:
            return False
        if len(data) > MAX_PACKET:
            self.stats["oversized"] += 1
            return False
        if self.listen is None:
            if self.console is None:
                self.console = addr[0]
                self.say(f"found the console at {addr[0]}")
            elif addr[0] != self.console:
                return False
        now = self.clock()
        if self._quiet:
            self.say("packets again after %.1f s" % (now - self._last_rx))
            self._quiet = False
        self._last_rx = now
        self.stats["received"] += 1
        self.up.put(data)
        if self.dash is not None:
            self.dash.offer(data)
        for target, sock in self._fwd.items():
            try:
                sock.send(data)
                try:
                    sock.recv(2048)    # Windows reports a closed port's ICMP error on a receive
                except (BlockingIOError, InterruptedError):
                    pass  # nothing pending: the normal case
            except OSError as exc:
                self.forward_stats[target]["failed"] += 1
                if target not in self._fwd_warned:
                    self._fwd_warned.add(target)
                    self.say("forward to %s failed: %s (the relay and the other apps still get "
                             "everything)" % (_target(target), exc))
                continue
            self.forward_stats[target]["sent"] += 1
            self.stats["forwarded"] += 1
        return True

    def _open_forward(self, targets):
        """One socket per app, resolved once and connected, so a closed app's port shows as
        failed sends and its ICMP error never reaches another app."""
        seen = {}
        for target in targets:
            try:
                addr = _resolve(*target)
            except OSError as exc:
                self.say("forward to %s skipped: %s" % (_target(target), exc))
                continue
            if addr in seen:
                self.say("forward to %s skipped: the same app as %s" % (_target(target), _target(seen[addr])))
                continue
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setblocking(False)
            try:
                sock.connect(addr)
            except OSError as exc:
                sock.close()
                self.say("forward to %s skipped: %s" % (_target(target), exc))
                continue
            seen[addr] = target
            self.forward.append(target)
            self._fwd[target] = sock
            self.forward_stats[target] = {"sent": 0, "failed": 0}

    def forward_summary(self):
        """One "HOST:PORT sent N, failed M" part per forward target."""
        return ", ".join("%s sent %d, failed %d" % (_target(t), c["sent"], c["failed"])
                         for t, c in self.forward_stats.items())

    def close(self):
        for sock in [self.sock, *self._fwd.values()]:
            sock.close()

    def check_relatch(self):
        """Search the console again when a discovered one stays silent (new IP)."""
        if (self.listen is None and not self._pinned and self.console is not None
                and self._last_rx is not None and self.clock() - self._last_rx >= RELATCH_S):
            self.say(f"no packets from {self.console} for {RELATCH_S:.0f} s: searching again")
            self.console = None
            self._last_rx = None
            self._quiet = False

    def check_quiet(self):
        if self._last_rx is not None and not self._quiet and self.clock() - self._last_rx >= QUIET_S:
            self._quiet = True
            self.stats["interruptions"] += 1
            self.say("no packets from the console for %.0f s (menu, replay or network?)" % QUIET_S)

    def run(self, stop, duration=None, status=True):
        started = self.clock()
        next_beat, next_status = started, started + STATUS_EVERY_S
        hinted = False
        rx_mark = (started, 0)
        while not stop.is_set():
            now = self.clock()
            if duration is not None and now - started >= duration:
                break
            if self.listen is None and now >= next_beat:
                self.heartbeat()
                next_beat = now + HEARTBEAT_EVERY_S
            if (self.listen is None and not hinted and self._last_rx is None
                    and now - started >= DISCOVERY_HINT_S):
                hinted = True
                self.say("no console found: pass --console <PlayStation IP> and allow "
                         "inbound UDP %d in the firewall" % self.sock.getsockname()[1])
            if self.receive_once() and self.first_rx is None:
                self.first_rx = (self.clock(), self.stats["received"])
            self.check_quiet()
            self.check_relatch()
            if status and now >= next_status:
                rate = (self.stats["received"] - rx_mark[1]) / (now - rx_mark[0])
                self.say("received %.1f/s, posted %d, dropped %d, upload failures %d%s" % (
                    rate, self.up.stats["posted"], self.up.stats["dropped"],
                    self.up.stats["post_failed"],
                    "; forward " + self.forward_summary() if self.forward else ""))
                rx_mark = (now, self.stats["received"])
                next_status = now + STATUS_EVERY_S
        stop.set()


class _CheckSink:
    """Takes the packets of a check in place of the uploader: counted, never sent."""

    def __init__(self):
        self.sizes = collections.Counter()

    def put(self, packet):
        self.sizes[len(packet)] += 1


def self_check(sender, up, duration=CHECK_S, say=_say):
    """Heartbeat and receive for `duration` seconds, then post empty batches. Prints one
    verdict per part and returns the exit code: 0 when no part failed, else 1."""
    sink = _CheckSink()
    sender.up = sink
    say("checking for %.0f s: heartbeat, receive and upload, no telemetry is sent" % duration)
    sender.run(threading.Event(), duration=duration, status=False)
    ended = sender.clock()
    port = sender.sock.getsockname()[1]
    results = []
    if sender.listen is not None:
        results.append(("heartbeat", "skipped", "listening on UDP %d for another app's packets" % port))
    elif sender.stats["heartbeats"]:
        results.append(("heartbeat", "OK", "%d sent to %s" % (
            sender.stats["heartbeats"], sender.console or ("the local network, address by address"
                                                           if sender._swept else "the local network (broadcast)"))))
    else:
        results.append(("heartbeat", "FAIL", "%d failed: pass --console <PlayStation IP>. %s" % (
            sender.heartbeat_failed, CONSOLE_HINT)))
    received = sender.stats["received"]
    first_t, first_n = sender.first_rx or (ended, received)
    span = ended - first_t
    rate = (received - first_n) / span if span > 0 else 0.0     # from the first packet on
    if not received:
        fix = ("check that the other app forwards to UDP %d" % port if sender.listen is not None else
               "start a session in GT7 (on track or in the pits), pass --console <PlayStation IP> "
               "and allow inbound UDP %d in the firewall" % port)
        results.append(("receive", "FAIL", "no packets in %.0f s: %s" % (duration, fix)))
    else:
        where = " from %s" % sender.console if sender.console else ""
        sizes = ", ".join("%d bytes" % n for n, _c in sink.sizes.most_common(2))
        low = "" if rate >= CHECK_MIN_HZ else " (GT7 sends about 60/s: a weak Wi-Fi or a busy device?)"
        results.append(("receive", "OK" if rate >= CHECK_MIN_HZ else "FAIL",
                        "%d packets%s, %.1f/s, %s%s" % (received, where, rate, sizes, low)))
    if sender.forward and not received:
        results.append(("forward", "skipped", "no packets to pass on"))
    elif sender.forward:
        bad = [t for t, c in sender.forward_stats.items() if c["failed"] or not c["sent"]]
        results.append(("forward", "FAIL" if bad else "OK", sender.forward_summary() + (
            ": is the app running and set to that port?" if bad else "")))
    ok, text, took = up.check()
    results.append(("relay", "OK" if ok else "FAIL",
                    text + ("" if took is None else ", post %.0f ms" % (took * 1000))))
    for n, (part, verdict, text) in enumerate(results, 1):
        say("check %d/%d %s: %s %s" % (n, len(results), part, verdict, text))
    failed = [part for part, verdict, _t in results if verdict == "FAIL"]
    say("RESULT: OK, ready for the session" if not failed else "RESULT: FAIL (%s)" % ", ".join(failed))
    return 1 if failed else 0


def _target(target):
    return "%s:%d" % target


def _resolve(host, port):
    """The IPv4 address of a forward target, looked up once at start."""
    return socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_DGRAM)[0][4]


def _hostport(value):
    host, _, port = value.rpartition(":")
    try:
        port = int(port)
    except ValueError:
        raise argparse.ArgumentTypeError("use HOST:PORT") from None
    if not 1 <= port <= 65535 or not host.isascii() or any(c.isspace() for c in host):
        raise argparse.ArgumentTypeError("use HOST:PORT with an ASCII host and a port 1-65535")
    return (host or "127.0.0.1", port)


def _start_dashboard(args, up, sender):
    """The dashboard's feed and server, or (None, None) when it is off or cannot serve."""
    if args.no_dashboard:
        return None, None
    feed = DashboardFeed(up)
    try:
        if args.dashboard_lan:
            server = DashboardServer(feed, "0.0.0.0", args.dashboard_port, token=secrets.token_urlsafe(16),
                                     address=args.bind or default_bind(args.console))
        else:
            server = DashboardServer(feed, port=args.dashboard_port)
    except OSError as exc:
        _say("dashboard off: cannot serve on port %d (%s)" % (args.dashboard_port, exc))
        return None, None
    feed.start()
    sender.dash = feed
    _say("dashboard: " + server.start())
    return feed, server


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass  # an older or replaced stream keeps its settings
    parser = argparse.ArgumentParser(description="Send GT7 telemetry to a racecast relay.")
    parser.add_argument("--url", help="ingest URL from the invite page; without --url and --code "
                                      "the sender only serves the dashboard (practice)")
    parser.add_argument("--code", help="your code from the invite page")
    parser.add_argument("--key", help="maintainer probe only: the probe key")
    parser.add_argument("--name", help="maintainer probe only: up to 32 ASCII letters, "
                                       "digits, spaces, _ . -")
    parser.add_argument("--console", help="PlayStation IP: needed on an iPhone, elsewhere "
                                          "when discovery does not find it")
    parser.add_argument("--forward", type=_hostport, metavar="HOST:PORT", action="append",
                        help="also pass every packet to this app (SimHub, GT Race Engineer, "
                             "a dashboard on another device); repeat for several apps")
    parser.add_argument("--listen", type=int, metavar="PORT",
                        help="no heartbeat: read packets another app forwards to PORT")
    parser.add_argument("--bind", help="local address to receive on (default: the interface "
                                       "that reaches the console; 127.0.0.1 with --listen)")
    parser.add_argument("--receive-port", type=int, default=RECEIVE_PORT, help=argparse.SUPPRESS)
    parser.add_argument("--console-port", type=int, default=CONSOLE_PORT, help=argparse.SUPPRESS)
    parser.add_argument("--duration", type=float, help="stop after this many seconds")
    parser.add_argument("--check", action="store_true",
                        help="test heartbeat, receive and upload for %.0f s (or --duration), "
                             "send no telemetry, print OK or FAIL" % CHECK_S)
    parser.add_argument("--no-dashboard", action="store_true", help="serve no dashboard page")
    parser.add_argument("--dashboard-lan", action="store_true",
                        help="serve the dashboard to other devices on the network, with a token in the URL")
    parser.add_argument("--dashboard-port", type=int, default=DASH_PORT, metavar="PORT",
                        help="port of the dashboard page (default %d)" % DASH_PORT)
    args = parser.parse_args(argv)
    if args.listen is not None and args.forward is not None:
        parser.error("--listen and --forward do not combine: the other app already receives")
    if args.no_dashboard and args.dashboard_lan:
        parser.error("--no-dashboard and --dashboard-lan do not combine")
    if not 0 <= args.dashboard_port <= 65535:
        parser.error("--dashboard-port takes a port 0-65535")
    practice = not (args.url or args.code or args.key or args.name or args.check)
    if practice:
        if args.no_dashboard:
            parser.error("pass --url and --code from the invite page: without them the sender only "
                         "serves the dashboard, and --no-dashboard turns that off")
        up = NullUploader()
    elif not args.url:
        parser.error("pass --url from the invite page with --code, --key, --name or --check")
    elif args.code:
        if args.key or args.name:
            parser.error("--code already names you: leave out --key and --name")
        up = Uploader(args.url, code=args.code)
    else:
        if not args.key or not args.name:
            parser.error("pass --code from the invite page (or --key and --name for a probe)")
        if not NAME.match(args.name):
            parser.error("--name takes up to 32 ASCII letters, digits, spaces, _ . -")
        up = Uploader(args.url, args.key, args.name)
    try:
        sender = Sender(up, console=args.console, listen=args.listen, forward=args.forward,
                        bind=args.bind, console_port=args.console_port,
                        receive_port=args.receive_port)
    except OSError as exc:
        port = args.listen if args.listen is not None else args.receive_port
        _say(f"cannot receive on UDP {port}: {exc}. Another app on this device may own "
             "the port: use --listen with its forwarding, or run the sender on another device")
        if args.check:
            _say("RESULT: FAIL (receive)")
            return 1
        return 2
    if args.check:
        try:
            return self_check(sender, up, duration=args.duration or CHECK_S)
        except KeyboardInterrupt:
            return 1
        finally:
            sender.close()
    feed, server = _start_dashboard(args, up, sender)
    stop = threading.Event()
    poster = None
    if practice:
        _say("practice: no upload%s" % (" (listening, no heartbeat)" if args.listen is not None else ""))
    else:
        poster = threading.Thread(target=up.run, args=(stop,), daemon=True)
        poster.start()
        _say("sending %sto %s%s" % ("as %r " % args.name if args.name else "", args.url,
                                         " (listening, no heartbeat)" if args.listen is not None else ""))
    try:
        try:
            sender.run(stop, duration=args.duration)
        except KeyboardInterrupt:
            stop.set()
        try:
            if poster is not None and not flush(up, poster):
                _say("the last upload still runs: packets still queued are not sent")
        except KeyboardInterrupt:
            pass  # a second Ctrl+C skips the flush
    finally:
        if server is not None:
            server.close()
        if feed is not None:
            feed.stop()
        sender.close()
    _say("stopped: received %d, posted %d batches, dropped %d" % (
        sender.stats["received"], up.stats["posted"], up.stats["dropped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
