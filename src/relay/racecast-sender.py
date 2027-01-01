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
  --console   the PlayStation's IP address, when the sender does not find it
  --check     test heartbeat, receive and upload for 12 s, send no telemetry, then
              print OK or FAIL (exit code 0 or 1); run it before the session
  --tui       show the dashboard full screen in this terminal in place of the status
              lines and open no browser; --units imperial for mph and F,
              --speed-unit and --temp-unit for one of them

The sender also shows your own telemetry as a dashboard at http://127.0.0.1:33780/,
read from the packets on this device only; nothing of it goes to the relay.
  --dashboard-lan   serve it to a phone or tablet on the network; the URL carries a token
  --dashboard-port  another port for the page
  --no-dashboard    serve no page
  --no-browser      do not open the page in the browser at start
Without --url and --code the sender runs the dashboard alone, for practice; pasting the
invite page's command under Settings, Event joins the event without a restart. Running that
Every start first stops a sender that runs on this device, so it always starts; --stop
only stops that sender. On an iPhone, Settings, Stop sender in the dashboard stops it.

Updates: outside an event the sender asks GitHub for a newer release at start and every 6
hours (not a copy from the source tree, nor with --no-update-check or RACECAST_UPDATE_CHECK=0).
Joined to an event it offers only the release that event's broadcast runs. The dashboard's
Settings install it and start the sender again (on Windows and in a-Shell the driver starts it
again); --update installs it from the terminal and ends. The file comes from the GitHub release and must match
the checksum GitHub states for it.

The page's settings (network dashboard, speed unit, apps to send to, the joined event) are saved in
racecast-sender-settings.json in this user's config directory; a switch on the command line
wins for its run. The terminal prints a few plain lines, --verbose every message; the page's
Log shows them all.

A firewall that filters inbound UDP must allow 33740, or the --listen port when
another device forwards to it with --bind 0.0.0.0. The console sends from a port of
its own, so the packets do not count as a reply to the heartbeat.

Standard library only, Python 3.8 or newer.
"""
import argparse
import atexit
import base64
import codecs
import collections
import errno
import hashlib
import hmac
import http.client
import http.server
import io
import json
import os
import math
import re
import runpy
import secrets
import shlex
import shutil
import signal
import socket
import socketserver
import ssl
import struct
import subprocess
import sys
import threading
import time
import types
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

PROTOCOL = 2              # the relay's reply names the protocol of the sender it ships
# the racecast release of this copy; the build and the relay that serves it stamp it
RELEASE = "dev"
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
REOPEN_HINT_S = 60.0
UPDATED_SHOW_S = 3.0
NEW_CONSOLE = 0x10      # subprocess.CREATE_NEW_CONSOLE, which exists on Windows only    # the dashboard polls its status each second       # a-Shell: how often the terminal says how to get the dashboard back
REOPEN_HINT = "Dashboard closed? Tap this screen, then the keyboard's return key, to open it again"
CHECK_S = 12.0            # below DISCOVERY_HINT_S: the check prints its own hint
CHECK_POSTS = 3
CHECK_MIN_HZ = 50.0       # GT7 sends about 60 packets per second
LATENCY_WINDOW = 200      # the posts the latency stats cover
MAX_POST_MS = 60000
USER_AGENT = "racecast-sender/" + RELEASE
LOCAL_NETWORK_HINT = ("macOS blocks the sender from the local network: in System Settings, Privacy & Security, "
                      "Local Network, turn on Terminal (or the app the sender runs in). If it is on already, "
                      "restart the Mac")
MAC_EHOSTUNREACH = 65     # darwin's errno value, checked only on a Mac
CONSOLE_HINT = ("start the sender with --console <PlayStation IP>; Settings, Network, Connection status "
                "on the PlayStation shows it")
DASH_PORT = 33780
DASH_STRIDE = 2           # 30 Hz of GT7's 60
DASH_STRIDE_BUSY = 12     # while the upload queue holds more than one batch
DASH_CONNECTIONS = 8      # handler threads at once; more connections are closed at once
DASH_PER_CLIENT = 2       # so one device on the LAN cannot lock out the driver's browser
DASH_LOCAL_SLOTS = 2      # of DASH_CONNECTIONS, kept for this device's own browser
DASH_REQUEST_S = 3.0      # whole-request deadline, so a slow drip cannot hold a slot
REF_MAX_POINTS = 1000     # of a reference lap handed to the relay
REF_SYNC_S = 5.0          # how often the reference lap is compared with the relay's
REF_READ_MAX = 131072     # bytes of the relay's answer read for a reference lap
DASH_STREAM_S = 30.0      # a data stream then ends and the page reconnects, so a stalled one frees its slot
RC_POLL_S = 10.0          # how often the dashboard asks the relay for Race Control's answer
LOST_S = 10.0             # no packet for this long reads "PlayStation lost" in the terminal
LOG_LINES = 200
SETTINGS_FILE = "racecast-sender-settings.json"
SETTINGS_ENV = "RACECAST_SENDER_SETTINGS"   # a settings file of its own, for test and film runs
SETTINGS_BODY = 4096
SETTINGS_DRAIN = 65536    # a larger body is read away up to this, so its 400 is not lost to a reset
MAX_FORWARD = 8
UNITS = ("metric", "imperial")
SPEED_UNITS = ("kmh", "mph")
TEMP_UNITS = ("c", "f")
UNIT_SETS = {"metric": ("kmh", "c"), "imperial": ("mph", "f")}   # --units sets speed and temperature
SETTING_KEYS = ("speed_unit", "temp_unit", "lan", "forward", "event")
RC_STATES = ("pending", "approved", "receiving", "quiet", "rejected", "disconnected", "dropped")
RC_ENDED = {"rejected": "Race Control rejected your registration",
            "disconnected": "Race Control disconnected your code",
            "dropped": "your registration is no longer valid"}
DRIVER_CODE = re.compile(r"D1:[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\Z")   # the shape the relay mints
MAX_CODE = 1024
EVENT_MAX_AGE_S = 36 * 3600     # the relay never keeps an invite longer
RUN_FILE = "racecast-sender-run-%d.json"   # beside the settings: proves a running sender to another start
PROOF_NONCE = 64           # the longest nonce a proof request may carry
STOP_WAIT_S = 10.0         # a stopping sender flushes its last packets before its ports are free
QUIT_GRACE_S = 3.0         # then a stop frees the ports itself: a-Shell's Ctrl+C can leave a run without its loop
SIGNUP_TIMEOUT_S = 6.0     # inside the page's 10 s wait for the settings answer
SETTINGS_TIMEOUT_S = 10.0  # a join on a busy machine answers late
UPDATE_API = "https://api.github.com/repos/jegr78/gt-racing-broadcast/releases/"
UPDATE_EVERY_S = 6 * 3600.0
UPDATE_LOOK_S = 10.0      # how often the joined event's release is compared, without a request
UPDATE_MAX_BYTES = 64 * 1024 * 1024
UPDATE_ENV = "RACECAST_UPDATE_CHECK"   # 0 turns the update check off
SCRIPT_ASSET = "racecast-sender.py"
UPDATE_LIST = UPDATE_API.rstrip("/") + "?per_page=20"
UPDATE_LIST_BYTES = 4 * 1024 * 1024
# A dispatched preview (preview-main); a PR's preview rebuilds on every push to the PR, so none installs.
PREVIEW_TAG = re.compile(r"preview-(?!pr-\d)[0-9A-Za-z][0-9A-Za-z.-]{0,80}\Z")
PREVIEW_KEEP_S = 300.0     # how long the preview list stands before GitHub is asked again
RELEASE_FORM = re.compile(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})(-preview\.[0-9A-Za-z.-]{1,64})?\Z")
SWAP_TRIES = 20           # Windows frees an exclusive port once the last connection on it closes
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

import pit_stops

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
OFF_CAR_ID = 0x124
MIN_LEN = 0x128

FLAG_ON_TRACK = 1 << 0
FLAG_PAUSED = 1 << 1
FLAG_LOADING = 1 << 2

TYRE_AVG_S = 30.0
TRACE_S = 5.0
SECTOR_M = 200.0
SLOW_LAP = 1.10
MIN_LAP_S = 5.0
MIN_LAP_M = 100.0
TYRE_BANDS = (70.0, 85.0, 95.0)

SAMPLE_M = 4.0
MAX_SAMPLES = 10000
GT7_TIME_WINDOW_S = 3.0
MAX_GAP_S = 2.0
STOPPED_MPS = 0.5
STANDSTILL_S = 2.0
FUEL_RISE_L = 0.05
HANDED_LAP_TOLERANCE = 0.03   # a handed-over reference lap is this close to a lap driven here
PROJECT_FROM = 0.3   # of a lap driven before its fuel use says something about a whole lap
RESUMED_PACE_LAPS = 3
TREND_S = 1.5
TREND_DEADBAND = 0.02

Packet = collections.namedtuple("Packet", (
    "speed_mps", "rpm", "rpm_alert_min", "rpm_alert_max", "gear", "suggested_gear",
    "throttle", "brake", "fuel_level", "fuel_capacity", "tyre_temp", "lap", "total_laps",
    "best_ms", "last_ms", "position", "car_count", "on_track", "paused", "loading",
    "pos_x", "pos_z", "car_id"))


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
        car_id=struct.unpack_from("<i", plain, OFF_CAR_ID)[0],
    )


def _repeated(last_ms, duration, packet_gap):
    """GT7 kept the previous lap's time, and it fits this lap within two packets (#1164)."""
    return (last_ms > 0 and math.isfinite(duration) and 0 < packet_gap <= MAX_GAP_S
            and abs(last_ms / 1000.0 - duration) <= 2 * packet_gap + .001)


def band(temp_c, thresholds=TYRE_BANDS):
    """The tyre band of a temperature as the pages show it, rounded to a whole degree."""
    cold, opt_hi, crit = thresholds
    temp_c = math.floor(temp_c + 0.5)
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
    total = fastest[2]
    for i in range(len(fastest[1])):
        total += min(c[1][i] for c in laps if len(c[1]) > i)
    return min(total, fastest[0])


class _Lap(object):
    __slots__ = ("elapsed", "distance", "dists", "times", "last_t", "dirty", "slow", "pit_d",
                 "out", "at_line", "stopped_s", "fuel_start", "fuel_min", "fuel_end", "burn", "start", "max_dt", "paused")

    def __init__(self, last_t, out, fuel_start, at_line):
        self.at_line = at_line
        self.elapsed = 0.0
        self.distance = 0.0
        self.dists = [0.0]
        self.times = [0.0]
        self.last_t = last_t
        self.start = last_t
        self.max_dt = 0.0
        self.paused = 0.0   # the game stood still: GT7's lap time leaves it out as well
        self.dirty = False
        self.slow = False   # a standstill or a refuel: no clean lap
        self.pit_d = None   # where the car last stood in the pits
        self.out = out
        self.stopped_s = 0.0
        self.fuel_start = fuel_start
        self.fuel_min = fuel_start
        self.fuel_end = fuel_start
        self.burn = 0.0

    def add(self, pkt, now):
        dt = now - self.last_t
        self.last_t = now
        level = pkt.fuel_level
        if self.fuel_start is None:
            self.fuel_start = self.fuel_min = self.fuel_end = level
        # Only a reading of a running car counts: a loading blip or a gap carries no burn.
        if 0 < dt <= MAX_GAP_S and pkt.on_track and not pkt.paused and not pkt.loading:
            self.fuel_min = min(self.fuel_min, level)
            if level < self.fuel_end:
                self.burn += self.fuel_end - level   # a refuel never cancels what was burned
            if level > self.fuel_min + FUEL_RISE_L:
                self.slow, self.fuel_min = True, level
        self.fuel_end = level
        if dt <= 0:
            return
        self.max_dt = max(self.max_dt, dt)
        if dt > MAX_GAP_S or pkt.loading or not pkt.on_track:
            self.dirty = True
            return
        if pkt.paused:
            self.paused += dt
            return
        self.elapsed += dt
        self.distance += max(0.0, pkt.speed_mps) * dt
        if pkt.speed_mps < STOPPED_MPS:
            self.stopped_s += dt
            if self.stopped_s >= STANDSTILL_S:
                self.slow = True
                if not self.at_line:
                    self.pit_d = self.distance   # a session that opened in the pit box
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
        self._pits = pit_stops.Detector()
        self._tyres = collections.deque()
        self._trace = collections.deque()
        self.lap_length_m = None   # the track's length, set by an owner that knows the track
        self._reset_session()

    def _reset_session(self):
        self._pending = None
        self._best = None
        self._clean = []
        self._burns = []
        self._joined = None        # the lap this engine joined on the way, once it is over
        self.resumed_s = []
        self._ref = None
        self._handed = False
        self._delta_hist = collections.deque()

    def update(self, pkt, now):
        last = self._last
        if self._lap_num is None:
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap < self._lap_num or pkt.car_id != last.car_id:
            self._reset_session()
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap > self._lap_num:
            closing = self._lap
            self._check_handed(closing)
            if pkt.lap > self._lap_num + 1:
                closing.burn = 0.0   # the counter skipped a lap: this fuel spans laps not seen
            elif not closing.at_line and self._lap_num >= 1:
                self._joined = closing
            if self._pending is not None:
                self._settle(self._pending[0].elapsed, False)
            gap = now - closing.last_t > MAX_GAP_S
            if gap:
                closing.dirty = True
            # Lap 0 is the way from the grid to the line, no lap.
            self._pending = None if self._lap_num < 1 else (
                closing, last.last_ms, now,
                closing.at_line and not closing.dirty
                and _repeated(last.last_ms, closing.last_t - closing.start - closing.paused,
                              max(closing.max_dt, now - closing.last_t)))
            half = (self._ref[1][-1] if self._ref is not None else closing.distance) / 2
            out = closing.pit_d is not None and (not closing.at_line or closing.pit_d >= half)
            self._open(pkt, now if gap else closing.last_t, out=out,
                       fuel_start=last.fuel_level, at_line=True)
        if self._handed and pkt.best_ms > 0 and self._ref[0] * 1000.0 < pkt.best_ms - 1.0:
            self._ref, self._handed = None, False      # faster than any lap of this session
        self._lap.add(pkt, now)
        self._pits.update(pkt, now)
        if self._pits.standing:
            self._lap.slow, self._lap.pit_d = True, self._lap.distance
        elif self._pits.rejected:
            self._lap.pit_d = None
        if self._pending is not None:
            closing, before, line_t, repeated = self._pending
            if now - line_t <= GT7_TIME_WINDOW_S:
                if pkt.last_ms > 0 and pkt.last_ms != before:
                    self._settle(pkt.last_ms / 1000.0, True)
            elif (repeated and pkt.last_ms == before and now - line_t <= GT7_TIME_WINDOW_S + MAX_GAP_S
                  and pkt.on_track and not pkt.paused and not pkt.loading):
                self._settle(before / 1000.0, True)
            else:
                self._settle(closing.elapsed, False)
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

    def ready(self):
        """True once a packet arrived; before that the engine has no values to show."""
        return self._last is not None

    def trace(self):
        """The throttle/brake trace of the last TRACE_S seconds as (time, throttle, brake)."""
        return list(self._trace)

    def _open(self, pkt, last_t, out, fuel_start, at_line):
        self._lap_num = pkt.lap
        self._lap = _Lap(last_t, out, fuel_start, at_line)
        self._delta_hist.clear()

    def _settle(self, lap_s, from_gt7):
        lap = self._pending[0]
        self._pending = None
        if not lap_s > 0 or not (lap.at_line or from_gt7):
            return
        if not from_gt7 and (lap_s < MIN_LAP_S or lap.distance < MIN_LAP_M):
            return
        if lap.at_line and lap.burn > 0:
            self._burns.append(lap.burn)
        if from_gt7 or not lap.dirty:
            self._best = lap_s if self._best is None else min(self._best, lap_s)
        if lap.dirty or lap.slow or lap.out:
            return
        scale = lap_s / lap.elapsed if lap.elapsed > 0 else 1.0
        dists = list(lap.dists)
        times = [t * scale for t in lap.times]
        if lap.distance > dists[-1]:
            dists.append(lap.distance)
            times.append(lap_s)
        times[-1] = lap_s
        sectors, remainder = sector_times(dists, times)
        self._clean.append((lap_s, sectors, remainder))
        if self._ref is None or lap_s < self._ref[0]:
            self._ref = (lap_s, dists, times)

    def reference(self):
        """The delta's reference lap as (lap_s, dists, times), None before a clean lap."""
        return self._ref

    def lap_counts(self):
        """How many laps have fuel use and how many are clean: changes with every measured lap."""
        return len(self._burns), len(self._clean)

    def measured(self):
        """What `resume` needs to go on with this session's laps, JSON-safe."""
        last = self._last
        return {"car_id": last.car_id, "lap": last.lap, "best_ms": last.best_ms,
                "burns": list(self._burns), "laps_s": [c[0] for c in self._clean]}

    def resumes(self, doc):
        """Whether `doc` (from `measured`) was the session that runs now: True, False, or
        None while GT7 does not show it yet."""
        last = self._last
        if last is None or last.lap < 1 or not last.on_track or last.loading:
            return None
        if last.car_id != doc["car_id"] or last.lap < doc["lap"]:
            return False
        if doc["best_ms"] <= 0:
            return True
        # A session's best lap only gets faster; a pit stop can clear it for a while.
        return last.best_ms <= doc["best_ms"] if last.best_ms > 0 else None

    def resume(self, doc):
        """Put the laps of `doc` in front of the ones measured since."""
        self._burns[:0] = doc["burns"]
        self._clean[:0] = [(s, [], s) for s in doc["laps_s"]]
        if self._clean:
            self._best = min(c[0] for c in self._clean + ([(self._best,)] if self._best else []))
        self.resumed_s = [c[0] for c in self._clean_laps()][:len(doc["laps_s"])][-RESUMED_PACE_LAPS:]

    def adopt_reference(self, lap_s, dists, times):
        """Take a reference lap another device of this driver drove, while the engine has none;
        the first lap closed at the line keeps it only at the same length. True when taken."""
        if self._ref is not None or len(dists) < 2 or len(dists) != len(times):
            return False
        self._ref, self._handed = (float(lap_s), list(dists), list(times)), True
        return True

    def _check_handed(self, closing):
        if not self._handed or not closing.at_line or closing.dirty:
            return
        length = self._ref[1][-1]
        if abs(closing.distance - length) > HANDED_LAP_TOLERANCE * length:
            self._ref = None
        self._handed = False

    def _delta(self):
        if self._ref is None or self._lap is None or not self._lap.at_line:
            return None
        _, dists, times = self._ref
        return self._lap.elapsed - _interp(dists, times, self._lap.distance)

    def reference_view(self, ref):
        """Delta, prediction and trend of the lap in progress against `ref`, a chosen lap as
        (lap_s, dists, times); the engine's own reference and values stay as they are."""
        lap = self._lap
        if lap is None or ref is None:
            return {"delta_s": None, "predicted_s": None, "ref_s": None, "delta_trend": None}
        lap_s, dists, times = ref
        delta = lap.elapsed - _interp(dists, times, lap.distance)
        trend = None
        if lap.elapsed > 0:
            then = max(0.0, lap.elapsed - TREND_S)
            diff = delta - (then - _interp(dists, times, _interp(lap.times, lap.dists, then)))
            trend = "up" if diff > TREND_DEADBAND else "down" if diff < -TREND_DEADBAND else "flat"
        return {"delta_s": delta, "predicted_s": lap_s + delta, "ref_s": lap_s, "delta_trend": trend}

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

    def _clean_laps(self):
        return [c for c in self._clean if c[0] <= SLOW_LAP * self._best]

    def _projected_burn(self):
        """Fuel per lap projected from the part of a lap driven so far, None when that is too short."""
        length = self.lap_length_m or (self._ref[1][-1] if self._ref is not None else None)
        if not length:
            return None
        laps = [self._joined, self._pending[0] if self._pending is not None else None,
                self._lap if self._lap_num is not None and self._lap_num >= 1 else None]
        # A lap just closed can be both the joined and the pending one.
        laps = list({id(lap): lap for lap in laps if lap is not None}.values())
        burn, distance = sum(lap.burn for lap in laps), sum(lap.distance for lap in laps)
        return burn / distance * length if burn > 0 and distance >= PROJECT_FROM * length else None

    def fuel(self):
        """Level, fuel per lap over every lap driven from the line, counted laps, laps and
        time left; the part of the snapshot the driver radio reads. `projected`: no lap is
        measured yet, the fuel per lap comes from `_projected_burn`."""
        level = self._last.fuel_level if self._last is not None else 0.0
        capacity = self._last.fuel_capacity if self._last is not None else 0.0
        per_lap = sum(self._burns) / len(self._burns) if self._burns else self._projected_burn()
        laps_left = time_left = None
        if per_lap is not None and per_lap > 0:
            laps_left = level / per_lap
            laps = self._clean_laps()
            if laps:
                time_left = laps_left * sum(c[0] for c in laps) / len(laps)
        else:
            per_lap = None
        return {"level": level, "capacity": capacity, "per_lap": per_lap, "laps": len(self._burns),
                "projected": per_lap is not None and not self._burns,
                "laps_left": laps_left, "time_left_s": time_left}

    def snapshot(self):
        """The dashboard's current numbers, JSON-safe."""
        pkt = self._last
        if pkt is None:
            pkt = Packet(0.0, 0.0, 0, 0, 0, None, 0, 0, 0.0, 0.0, (0.0, 0.0, 0.0, 0.0),
                         0, 0, -1, -1, None, None, False, False, False, 0.0, 0.0, None)
        tyre_avg = self._tyre_avg()
        laps = self._clean_laps()
        avg_s = sum(c[0] for c in laps) / len(laps) if laps else None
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
            "tyre_bands": list(TYRE_BANDS),
            "fuel": self.fuel(),
            "lap": pkt.lap,
            "total_laps": pkt.total_laps if pkt.total_laps > 0 else None,
            "position": pkt.position,
            "car_count": pkt.car_count,
            "lap_clock_s": self._lap.elapsed if self._lap is not None else 0.0,
            "predicted_s": predicted,
            "delta_s": delta,
            "ref_s": self._ref[0] if self._ref is not None else None,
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
TELEMETRY_WIDGETS_JS = r'''(function () {
  "use strict";

  var WIDGETS = ["rpm", "speed", "position", "gear", "pedals", "tyres", "fuel", "laps", "delta", "trace"];
  var LABELS = {rpm: "Rev lights", speed: "Speed", position: "Position", gear: "Gear and rpm",
    pedals: "Pedals", tyres: "Tyres", fuel: "Fuel", laps: "Lap times", delta: "Delta", trace: "Pedal trace"};
  var DASH = "-";
  var DEG = "\u00b0";
  var LEDS = 15;
  var TRACE_S = 5;
  var WHEELS = ["FL", "FR", "RL", "RR"];
  var TYRE_MODES = {both: "avg 30 s / now", avg: "avg 30 s", now: "now"};

  function num(v) {
    return typeof v === "number" && isFinite(v);
  }

  function speed(mps, unit) {
    if (!num(mps)) return DASH;
    return String(Math.round(Math.max(0, mps) * (unit === "mph" ? 2.2369363 : 3.6)));
  }

  function temp(c, unit) {
    if (!num(c)) return DASH;
    return String(Math.round(unit === "f" ? c * 9 / 5 + 32 : c));
  }

  function band(c, unit, limits) {
    if (!num(c) || !Array.isArray(limits) || limits.length !== 3) return null;
    var f = unit === "f";
    var shown = Math.round(f ? c * 9 / 5 + 32 : c);
    var t = limits.map(function (x) { return f ? x * 9 / 5 + 32 : x; });
    return shown < t[0] ? "cold" : shown <= t[1] ? "optimal" : shown <= t[2] ? "hot" : "critical";
  }

  function pad(n, width) {
    var s = String(n);
    while (s.length < width) s = "0" + s;
    return s;
  }

  function lapTime(s) {
    if (!num(s) || s <= 0) return "-:--.---";
    var ms = Math.round(s * 1000);
    var h = Math.floor(ms / 3600000);
    var m = Math.floor(ms / 60000) % 60;
    return (h ? h + ":" + pad(m, 2) : String(m)) + ":" + pad(Math.floor(ms / 1000) % 60, 2) + "." + pad(ms % 1000, 3);
  }

  function clock(s) {
    if (!num(s) || s < 0) return DASH;
    var t = Math.round(s);
    var h = Math.floor(t / 3600);
    var m = Math.floor(t / 60) % 60;
    return (h ? h + ":" + pad(m, 2) : String(m)) + ":" + pad(t % 60, 2);
  }

  function delta(s) {
    if (!num(s)) return DASH;
    if (Math.abs(s) < 0.005) return "0.00";
    return (s > 0 ? "+" : "-") + Math.abs(s).toFixed(2);
  }

  // The sign the shown delta text has, so its colour never disagrees with it.
  function deltaSign(s) {
    var t = delta(s);
    return t === DASH ? null : t.charAt(0) === "+" ? "slower" : t.charAt(0) === "-" ? "faster" : "even";
  }

  function fixed(v, digits) {
    return num(v) ? v.toFixed(digits) : DASH;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function add(parent, tag, cls, text) {
    return parent.appendChild(el(tag, cls, text));
  }

  function set(node, text) {
    if (node.textContent !== text) node.textContent = text;
  }

  function attr(node, name, value) {
    if (value === null || value === undefined) {
      if (node.hasAttribute(name)) node.removeAttribute(name);
    } else if (node.getAttribute(name) !== value) {
      node.setAttribute(name, value);
    }
  }

  function fit(node) {
    var key = node.textContent.length + "|" + node.clientWidth;
    if (node.twFit === key) return;
    node.twFit = key;
    node.style.fontSize = "";
    if (node.clientWidth > 0 && node.scrollWidth > node.clientWidth) {
      var size = parseFloat(window.getComputedStyle(node).fontSize);
      node.style.fontSize = Math.floor(size * node.clientWidth / node.scrollWidth) + "px";
    }
  }

  function clamp01(v) {
    return num(v) ? Math.min(1, Math.max(0, v)) : 0;
  }

  function stat(parent, label, cls) {
    var row = add(parent, "div", "tw-stat" + (cls ? " " + cls : ""));
    add(row, "span", "tw-k", label);
    return add(row, "span", "tw-v", DASH);
  }

  var BUILD = {
    rpm: function (slot) {
      var bar = add(slot, "div", "tw-leds");
      var leds = [];
      for (var i = 0; i < LEDS; i++) {
        leds.push(add(bar, "span", "tw-led " + (i < 9 ? "g" : i < 12 ? "a" : "r")));
      }
      return {bar: bar, leds: leds};
    },
    speed: function (slot) {
      return {v: add(slot, "div", "tw-big", DASH), u: add(slot, "div", "tw-unit")};
    },
    position: function (slot) {
      add(slot, "div", "tw-label", "Position");
      var line = add(slot, "div", "tw-pos");
      return {p: add(line, "span", "tw-big", DASH), n: add(line, "span", "tw-of")};
    },
    gear: function (slot) {
      var top = add(slot, "div", "tw-gearline");
      return {g: add(top, "div", "tw-g", DASH), s: add(top, "div", "tw-suggest"),
        r: add(slot, "div", "tw-rev", DASH)};
    },
    pedals: function (slot) {
      var parts = slot.getAttribute("data-part") ? [slot.getAttribute("data-part")] : ["brake", "throttle"];
      var bars = {};
      parts.forEach(function (part) {
        var bar = add(slot, "div", "tw-pedal " + part);
        bars[part] = {fill: add(bar, "div", "tw-fill"), v: add(bar, "div", "tw-pct", DASH)};
      });
      return bars;
    },
    tyres: function (slot) {
      var grid = add(slot, "div", "tw-grid");
      var cells = WHEELS.map(function (w) {
        var cell = add(grid, "div", "tw-tyre");
        add(cell, "span", "tw-wheel", w);
        return {cell: cell, v: add(cell, "span", "tw-tv", DASH), a: add(cell, "span", "tw-ta")};
      });
      return {cells: cells, mode: add(slot, "div", "tw-mode")};
    },
    fuel: function (slot) {
      add(slot, "div", "tw-label", "Fuel");
      var line = add(slot, "div", "tw-fuelline");
      var out = {lvl: add(line, "span", "tw-big", DASH)};
      add(line, "span", "tw-of", "L");
      var gauge = add(slot, "div", "tw-gauge");
      out.fill = add(gauge, "div", "tw-fill");
      var rows = add(slot, "div", "tw-stats");
      out.laps = stat(rows, "Laps left", "hi");
      out.time = stat(rows, "Time left");
      out.per = stat(rows, "Per lap");
      return out;
    },
    laps: function (slot) {
      if (slot.getAttribute("data-variant") === "avg") {
        add(slot, "div", "tw-label", "Average lap");
        return {avg: add(slot, "div", "tw-big tw-time", DASH), clean: add(slot, "div", "tw-unit")};
      }
      var head = add(slot, "div", "tw-lapline");
      var out = {lap: add(head, "span", "tw-lapno", DASH), now: add(head, "span", "tw-clock", DASH)};
      var rows = add(slot, "div", "tw-stats tw-times");
      out.pred = stat(rows, "Predicted", "hi");
      out.last = stat(rows, "Last");
      out.best = stat(rows, "Best");
      out.avg = stat(rows, "Average");
      out.opt = stat(rows, "Optimal");
      return out;
    },
    delta: function (slot) {
      add(slot, "div", "tw-label", "Delta");
      var line = add(slot, "div", "tw-deltaline");
      var out = {v: add(line, "span", "tw-big", DASH), t: add(line, "span", "tw-trend"),
        ref: add(line, "span", "tw-ref")};
      var bar = add(slot, "div", "tw-deltabar");
      add(bar, "div", "tw-mid");
      out.fill = add(bar, "div", "tw-fill");
      return out;
    },
    trace: function (slot) {
      return {c: add(slot, "canvas", "tw-canvas")};
    }
  };

  function gearText(g) {
    if (!num(g)) return DASH;
    return g === 0 ? "N" : String(g);
  }

  var UPDATE = {
    rpm: function (w, s) {
      var lit = num(s.rpm) && num(s.rpm_max) && s.rpm_max > 0 ? Math.round(clamp01(s.rpm / s.rpm_max) * LEDS) : 0;
      for (var i = 0; i < LEDS; i++) w.leds[i].classList.toggle("on", i < lit);
      w.bar.classList.toggle("shift", s.shift === true);
    },
    speed: function (w, s, p) {
      set(w.v, speed(s.speed_mps, p.speed));
      set(w.u, p.speed === "mph" ? "mph" : "km/h");
    },
    position: function (w, s) {
      set(w.p, num(s.position) ? "P" + s.position : DASH);
      set(w.n, num(s.car_count) ? "/" + s.car_count : "");
    },
    gear: function (w, s) {
      set(w.g, gearText(s.gear));
      var hint = num(s.suggested_gear) && num(s.gear) && s.suggested_gear !== s.gear && s.suggested_gear > 0;
      set(w.s, hint ? (s.suggested_gear > s.gear ? "\u25b2" : "\u25bc") + s.suggested_gear : "");
      w.g.classList.toggle("shift", s.shift === true);
      set(w.r, num(s.rpm) ? Math.round(s.rpm) + " rpm" : DASH);
    },
    pedals: function (w, s) {
      Object.keys(w).forEach(function (part) {
        var v = clamp01(s[part]);
        w[part].fill.style.height = (v * 100).toFixed(1) + "%";
        set(w[part].v, num(s[part]) ? String(Math.round(v * 100)) : DASH);
      });
    },
    tyres: function (w, s, p) {
      var mode = TYRE_MODES[p.tyre] ? p.tyre : "both";
      var now = s.tyre_now || [], avg = s.tyre_avg || [];
      var bandNow = s.tyre_band_now || [], bandAvg = s.tyre_band_avg || [];
      var unit = DEG + (p.temp === "f" ? "F" : "C");
      w.cells.forEach(function (c, i) {
        var main = mode === "now" ? now[i] : avg[i];
        var shownBand = s.tyre_bands ? band(main, p.temp, s.tyre_bands) : (mode === "now" ? bandNow[i] : bandAvg[i]);
        attr(c.cell, "data-band", shownBand || null);
        set(c.v, num(main) ? temp(main, p.temp) + DEG : DASH);
        set(c.a, mode === "both" ? "now " + (num(now[i]) ? temp(now[i], p.temp) + DEG : DASH) : "");
      });
      set(w.mode, TYRE_MODES[mode] + " " + unit);
    },
    fuel: function (w, s) {
      var f = s.fuel || {};
      set(w.lvl, fixed(f.level, 1));
      w.fill.style.width = (num(f.level) && num(f.capacity) && f.capacity > 0
        ? clamp01(f.level / f.capacity) * 100 : 0).toFixed(1) + "%";
      var about = f.projected ? "~" : "";
      set(w.laps, (num(f.laps_left) ? about : "") + fixed(f.laps_left, 1));
      set(w.time, clock(f.time_left_s));
      set(w.per, num(f.per_lap) ? about + f.per_lap.toFixed(2) + " L" : DASH);
    },
    laps: function (w, s) {
      if (w.clean) {
        set(w.avg, lapTime(s.avg_s));
        fit(w.avg);
        set(w.clean, num(s.clean_laps) ? s.clean_laps + (s.clean_laps === 1 ? " clean lap" : " clean laps") : "");
        return;
      }
      set(w.lap, num(s.lap) ? "Lap " + s.lap + (num(s.total_laps) && s.total_laps > 0 ? "/" + s.total_laps : "") : DASH);
      set(w.now, lapTime(s.lap_clock_s));
      set(w.pred, lapTime(s.predicted_s));
      set(w.last, lapTime(s.last_s));
      set(w.best, lapTime(s.best_s));
      set(w.avg, lapTime(s.avg_s));
      set(w.opt, lapTime(s.optimal_s));
    },
    delta: function (w, s) {
      var d = s.delta_s;
      set(w.v, delta(d));
      set(w.t, s.delta_trend === "up" ? "\u25b2" : s.delta_trend === "down" ? "\u25bc" : "");
      set(w.ref, num(s.ref_s) && s.ref_s > 0 ? "vs " + lapTime(s.ref_s) : "");
      attr(w.v.parentNode, "data-sign", deltaSign(d));
      var part = num(d) ? Math.min(1, Math.abs(d) / 2) * 50 : 0;
      w.fill.style.left = (num(d) && d < 0 ? 50 - part : 50).toFixed(1) + "%";
      w.fill.style.width = part.toFixed(1) + "%";
      attr(w.fill, "data-sign", num(d) && d < 0 ? "faster" : "slower");
    },
    trace: function (w, s) {
      var c = w.c;
      var ratio = window.devicePixelRatio || 1;
      var width = Math.round(c.clientWidth * ratio), height = Math.round(c.clientHeight * ratio);
      if (!width || !height) return;
      if (c.width !== width || c.height !== height) {
        c.width = width;
        c.height = height;
      }
      var ctx = c.getContext("2d");
      ctx.clearRect(0, 0, width, height);
      ctx.strokeStyle = "rgba(255,255,255,0.08)";
      ctx.lineWidth = 1;
      for (var g = 1; g < TRACE_S; g++) {
        var gx = Math.round(width * g / TRACE_S) + 0.5;
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, height);
        ctx.stroke();
      }
      var pts = Array.isArray(s.trace) ? s.trace : [];
      var inset = 3 * ratio;
      [[1, "#37d67a"], [2, "#ff4d4f"]].forEach(function (line) {
        ctx.strokeStyle = line[1];
        ctx.lineWidth = 2.5 * ratio;
        ctx.lineJoin = "round";
        ctx.beginPath();
        var started = false;
        pts.forEach(function (pt) {
          if (!Array.isArray(pt) || !num(pt[0]) || !num(pt[line[0]])) return;
          var x = (pt[0] + TRACE_S) / TRACE_S * width;
          var y = height - inset - clamp01(pt[line[0]]) * (height - 2 * inset);
          if (started) ctx.lineTo(x, y);
          else ctx.moveTo(x, y);
          started = true;
        });
        ctx.stroke();
      });
    }
  };

  function render(root, snap, prefs) {
    var s = snap || {};
    var p = prefs || {};
    var hidden = Array.isArray(p.hidden) ? p.hidden : [];
    var slots = root.querySelectorAll("[data-widget]");
    for (var i = 0; i < slots.length; i++) {
      var slot = slots[i];
      var id = slot.getAttribute("data-widget");
      if (!BUILD[id]) continue;
      slot.hidden = hidden.indexOf(id) >= 0;
      if (slot.hidden) continue;
      if (!slot.twParts) {
        slot.classList.add("tw", "tw-" + id);
        slot.twParts = BUILD[id](slot);
      }
      UPDATE[id](slot.twParts, s, p);
    }
  }

  window.TelemetryWidgets = {WIDGETS: WIDGETS, LABELS: LABELS, render: render, speed: speed, temp: temp, band: band, clock: clock,
    lapTime: lapTime, delta: delta, deltaSign: deltaSign};
})();
'''


# copy of src/relay/sender-dashboard.html: tools/sync-sender-copies.py keeps it equal
DASHBOARD_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#08090b">
<title>GT7 dashboard</title>
<link rel="icon" href="data:,">
<style>
  :root{--bg:#08090b;--panel:#13161b;--edge:#232831;--ink:#eef1f5;--dim:#8a93a2;--faint:#555d6a;
    --green:#37d67a;--red:#ff4d4f;--amber:#f2b33d;--blue:#4ea3ff;--gap:8px;
    --num:"DIN Alternate","Bahnschrift","Roboto Condensed","Arial Narrow",system-ui,sans-serif}
  *{box-sizing:border-box}
  [hidden]{display:none!important}
  html,body{margin:0;height:100%;background:var(--bg);color:var(--ink);
    font:15px/1.2 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
    -webkit-user-select:none;user-select:none;touch-action:manipulation;-webkit-tap-highlight-color:transparent}
  body{display:flex;flex-direction:column;overflow:hidden;
    padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)}
  button{font:inherit;color:inherit;background:none;border:0;cursor:pointer}
  button:focus-visible{outline:2px solid var(--blue);outline-offset:2px}

  header{display:flex;align-items:center;flex-wrap:wrap;gap:6px 14px;padding:6px var(--gap) 0;flex:0 0 auto;
    position:sticky;top:0;z-index:4;background:var(--bg)}
  .tabs{display:flex;background:var(--panel);border:1px solid var(--edge);border-radius:8px;padding:2px;flex:0 0 auto}
  .tabs button{min-height:40px;padding:0 15px;border-radius:6px;color:var(--dim);font-weight:600}
  .tabs button[aria-selected="true"]{background:#262c36;color:var(--ink)}
  #status{flex:1 1 auto;min-width:0;display:flex;flex-wrap:wrap;justify-content:flex-end;align-items:center;gap:4px 16px}
  .chip{display:inline-flex;align-items:center;gap:7px;font-size:15px;font-weight:700;white-space:nowrap;color:var(--dim)}
  .chip::before{content:"";flex:0 0 auto;width:11px;height:11px;border-radius:50%;background:var(--faint)}
  .chip[data-tone="ok"]{color:var(--ink)}
  .chip[data-tone="ok"]::before{background:var(--green)}
  .chip[data-tone="wait"]{color:var(--amber)}
  .chip[data-tone="wait"]::before{background:var(--amber)}
  .chip[data-tone="bad"]{color:var(--red)}
  .chip[data-tone="bad"]::before{background:var(--red)}
  .chip[data-tone="info"]{color:var(--blue)}
  .chip[data-tone="info"]::before{background:var(--blue)}

  main{flex:1 1 auto;min-height:0;position:relative;padding:var(--gap)}
  .view{height:100%;display:flex;flex-direction:column;gap:var(--gap)}
  .row,.group{display:flex;gap:var(--gap);min-width:0;min-height:0}
  .cell{background:var(--panel);border:1px solid var(--edge);border-radius:10px;min-width:0;min-height:0;overflow:hidden}
  #waiting{position:absolute;inset:var(--gap);display:flex;align-items:center;justify-content:center;
    background:rgba(8,9,11,.72);border-radius:10px;font-size:clamp(22px,5vh,40px);color:var(--dim);letter-spacing:.04em;pointer-events:none}

  #full>.rpm{flex:0 0 clamp(26px,6vh,48px);background:none;border:0}
  #full>.main{flex:1.55 1 0}
  #full>.lower{flex:1 1 0}
  #full>.trace{flex:0 0 clamp(70px,14vh,140px)}
  #full .left{flex:1 1 0;flex-direction:column}
  #full .left>.tw-speed{flex:1.4 1 0}
  #full .left>.tw-position{flex:1 1 0}
  #full .centre{flex:1.25 1 0;padding:var(--gap)}
  #full .centre>.tw-gear{flex:1 1 0;min-width:0}
  #full .right{flex:1 1 0}
  #full .lower>.cell{flex:1 1 0}
  #full .lower>.laps{flex:1.25 1 0}

  #simple{flex-direction:row}
  #simple>.tyres{flex:1.35 1 0}
  #simple>.fuel{flex:1 1 0}
  #simple>.side{flex:1 1 0;flex-direction:column}
  #simple .side>.tw-laps{flex:1 1 0}
  #simple .side>.tw-gear{flex:1.3 1 0}

  .tw{display:flex;flex-direction:column;justify-content:center;padding:10px 14px;font-variant-numeric:tabular-nums}
  .left>.tw,.side>.tw{background:var(--panel);border:1px solid var(--edge);border-radius:10px;min-width:0;min-height:0;overflow:hidden}
  .tw-label{color:var(--dim);font-size:clamp(11px,1.8vh,15px);text-transform:uppercase;letter-spacing:.08em}
  .tw-big{font-family:var(--num);font-weight:700;font-size:clamp(30px,8.5vh,84px);line-height:1}
  .tw-unit,.tw-of{color:var(--dim);font-size:clamp(13px,2.4vh,20px)}
  .tw-of{margin-left:4px}

  .tw.tw-rpm{padding:0}
  .tw-leds{display:flex;gap:4px;height:100%}
  .tw-led{flex:1;border-radius:4px;background:#1b1f26;border:1px solid #242a33}
  .tw-led.g.on{background:var(--green);border-color:var(--green)}
  .tw-led.a.on{background:var(--amber);border-color:var(--amber)}
  .tw-led.r.on{background:var(--red);border-color:var(--red)}
  .tw-leds.shift .tw-led{background:var(--blue);border-color:var(--blue);animation:flash .16s steps(1) infinite}
  @keyframes flash{50%{background:#1b1f26;border-color:#242a33}}

  .tw-speed{align-items:flex-start}
  .tw-speed .tw-big{font-size:clamp(44px,14vh,140px)}
  .tw-pos{display:flex;align-items:baseline}

  .tw.tw-gear{align-items:center;padding:0}
  .tw-gearline{display:flex;align-items:flex-start;justify-content:center}
  .tw-g{font-family:var(--num);font-weight:700;font-size:clamp(90px,30vh,280px);line-height:.9}
  .tw-g.shift{color:var(--blue)}
  .tw-suggest{color:var(--amber);font-family:var(--num);font-weight:700;font-size:clamp(18px,4vh,36px);min-width:1.6em;margin-top:.4em}
  .tw-gearline::before{content:"";min-width:1.6em;font-size:clamp(18px,4vh,36px)}
  .tw-rev{color:var(--dim);font-family:var(--num);font-size:clamp(16px,3.6vh,32px);text-align:center}

  .tw-pedals{padding:0;flex-direction:row;gap:var(--gap)}
  .tw-pedal{position:relative;width:clamp(28px,4.2vw,56px);height:100%;background:#1b1f26;border-radius:8px;overflow:hidden}
  .tw-pedal .tw-fill{position:absolute;left:0;right:0;bottom:0;height:0}
  .tw-pedal.throttle .tw-fill{background:linear-gradient(0deg,#1f9a54,var(--green))}
  .tw-pedal.brake .tw-fill{background:linear-gradient(0deg,#b8282a,var(--red))}
  .tw-pct{position:absolute;left:0;right:0;bottom:6px;text-align:center;font-family:var(--num);font-weight:700;font-size:clamp(12px,2.2vh,18px);color:#fff;text-shadow:0 1px 2px #000}

  .tw.tw-tyres{justify-content:stretch;cursor:pointer}
  .tw-grid{flex:1;display:grid;grid-template-columns:1fr 1fr;grid-template-rows:1fr 1fr;gap:var(--gap);min-height:0}
  .tw-tyre{border-radius:10px;background:#252a32;color:var(--ink);display:flex;flex-direction:column;align-items:center;justify-content:center;position:relative;min-height:0}
  .tw-tyre[data-band="cold"]{background:linear-gradient(180deg,#7ab8ff,#4f8ad6);color:#08172b}
  .tw-tyre[data-band="optimal"]{background:linear-gradient(180deg,#69e097,#37b96a);color:#06281a}
  .tw-tyre[data-band="hot"]{background:linear-gradient(180deg,#e6c352,#c99a2e);color:#2a2205}
  .tw-tyre[data-band="critical"]{background:linear-gradient(180deg,#ff7a7c,#e23d40);color:#2b0708}
  .tw-wheel{position:absolute;top:6px;left:8px;font-size:clamp(10px,1.6vh,14px);font-weight:700;opacity:.7}
  .tw-tv{font-family:var(--num);font-weight:700;font-size:clamp(22px,6vh,56px);line-height:1}
  .tw-ta{font-family:var(--num);font-size:clamp(12px,2.4vh,22px);opacity:.8}
  .tw-mode{color:var(--dim);font-size:clamp(11px,1.8vh,14px);text-align:center;margin-top:6px}
  #simple .tw-tv{font-size:clamp(36px,13vh,120px)}
  #simple .tw-ta{font-size:clamp(14px,4vh,36px)}

  .tw-fuelline{display:flex;align-items:baseline}
  .tw-gauge{flex:0 0 8px;border-radius:4px;background:#1b1f26;margin:6px 0 8px;overflow:hidden}
  .tw-gauge .tw-fill{height:100%;width:0;background:var(--amber)}
  .tw-stats{display:grid;gap:2px}
  .tw-stat{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
  .tw-k{color:var(--dim);font-size:clamp(11px,1.9vh,16px)}
  .tw-v{font-family:var(--num);font-weight:700;font-size:clamp(15px,3vh,28px)}
  .tw-stat.hi .tw-v{font-size:clamp(18px,4vh,38px)}
  #full .tw-fuel .tw-big{font-size:clamp(30px,7.5vh,76px)}
  #simple .tw-fuel .tw-big{font-size:clamp(48px,16vh,150px)}
  #simple .tw-fuel .tw-stat.hi .tw-v{font-size:clamp(28px,8vh,72px)}
  #simple .tw-fuel .tw-v{font-size:clamp(18px,4.5vh,40px)}
  #simple .tw-fuel .tw-k{font-size:clamp(13px,2.6vh,22px)}

  .tw-laps .tw-times{grid-template-columns:1fr 1fr;column-gap:20px}
  .tw-laps .tw-stat.hi{grid-column:1/-1}
  .tw-lapline{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px}
  .tw-lapno{color:var(--dim);font-weight:600;font-size:clamp(13px,2.4vh,20px)}
  .tw-clock{font-family:var(--num);font-weight:700;font-size:clamp(18px,4vh,38px)}
  .tw-time{font-size:clamp(34px,10vh,96px);white-space:nowrap;overflow:hidden}
  #simple .tw-g{font-size:clamp(80px,26vh,240px)}

  .tw-deltaline{display:flex;align-items:baseline;gap:8px}
  .tw-deltaline[data-sign="faster"] .tw-big{color:var(--green)}
  .tw-deltaline[data-sign="slower"] .tw-big{color:var(--red)}
  .tw-trend{color:var(--dim);font-size:clamp(14px,3vh,26px)}
  .tw-ref{margin-left:auto;color:var(--dim);font-family:var(--num);font-size:clamp(13px,2.4vh,20px);white-space:nowrap}
  .tw-deltabar{position:relative;height:clamp(12px,2.6vh,22px);margin-top:10px;background:#1b1f26;border-radius:6px;overflow:hidden}
  .tw-deltabar .tw-mid{position:absolute;left:50%;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--faint)}
  .tw-deltabar .tw-fill{position:absolute;top:0;bottom:0;width:0}
  .tw-deltabar .tw-fill[data-sign="faster"]{background:var(--green)}
  .tw-deltabar .tw-fill[data-sign="slower"]{background:var(--red)}

  .tw-trace{padding:6px}
  .tw-canvas{width:100%;height:100%;display:block}

  #log,#sheet{overflow:auto}
  #log-lines{margin:0;padding:12px 14px;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
    white-space:pre-wrap;word-break:break-word;-webkit-user-select:text;user-select:text}
  #log-lines .t{color:var(--faint);margin-right:10px}
  #log-empty{color:var(--dim);padding:14px}
  .sheet{width:min(640px,100%);margin:0 auto;padding:6px 4px 16px}
  .sheet h2{margin:4px 0 4px;font-size:20px}
  .sheet h3{margin:22px 0 8px;font-size:13px;color:var(--dim);text-transform:uppercase;letter-spacing:.08em;font-weight:600}
  .sheet p{margin:6px 0;color:var(--dim);line-height:1.4}
  .card{background:var(--panel);border:1px solid var(--edge);border-radius:12px;padding:14px 16px;margin-top:10px}
  .card>h3:first-child{margin-top:0}
  #readonly{border-color:#3a3220;color:var(--amber)}
  .seg{display:inline-flex;background:#1b1f26;border:1px solid var(--edge);border-radius:8px;padding:2px}
  .seg button{min-height:44px;padding:0 20px;border-radius:6px;color:var(--dim);font-weight:600}
  .seg button[aria-pressed="true"]{background:#2b323d;color:var(--ink)}
  .units{display:flex;gap:16px;flex-wrap:wrap}
  .units h3{margin-top:8px}
  .switch{display:flex;align-items:center;gap:14px;width:100%;min-height:48px;text-align:left;font-weight:600}
  .switch .knob{flex:0 0 auto;width:52px;height:30px;border-radius:15px;background:#2a303a;position:relative;transition:background .15s}
  .switch .knob::after{content:"";position:absolute;top:3px;left:3px;width:24px;height:24px;border-radius:50%;background:#cfd5de;transition:left .15s}
  .switch[aria-checked="true"] .knob{background:var(--green)}
  .switch[aria-checked="true"] .knob::after{left:25px}
  #lan-box{display:flex;gap:18px;align-items:center;flex-wrap:wrap;margin-top:12px}
  #lan-qr{width:216px;height:216px;flex:0 0 auto;background:#fff;border-radius:6px;image-rendering:pixelated}
  #lan-url,.fwd-target{font:14px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;word-break:break-all;-webkit-user-select:text;user-select:text;color:var(--ink)}
  #lan-text{flex:1 1 220px;min-width:0}
  .note:empty{display:none}
  #update-text:empty{display:none}
  #update-text[data-tone="wait"]{color:var(--amber)}
  .tabs button.has-update::after{content:"";display:inline-block;width:7px;height:7px;margin-left:6px;border-radius:50%;background:var(--amber);vertical-align:middle}
  .note[data-tone="bad"]{color:var(--red)}
  .note[data-tone="wait"]{color:var(--amber)}
  .note[data-tone="ok"]{color:var(--green)}
  #fwd-list{display:grid;gap:6px;margin:8px 0;padding:0;list-style:none}
  #fwd-list li{display:flex;align-items:center;gap:10px;padding:6px 6px 6px 12px;background:#1b1f26;border:1px solid var(--edge);border-radius:8px}
  #fwd-list .fwd-target{flex:1;min-width:0}
  #fwd-list .fwd-bad{color:var(--red);font-size:13px}
  #fwd-list li.fwd-none{background:none;border:0;padding:0;color:var(--dim)}
  .fwd-add{display:flex;gap:8px}
  #fwd-input{flex:1;min-width:0;min-height:44px;padding:0 12px;font:15px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
    color:var(--ink);background:#1b1f26;border:1px solid var(--edge);border-radius:8px;-webkit-user-select:text;user-select:text}
  #event-input{display:block;width:100%;min-height:88px;padding:10px 12px;margin:8px 0;resize:vertical;box-sizing:border-box;
    font:14px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--ink);background:#1b1f26;
    border:1px solid var(--edge);border-radius:8px;-webkit-user-select:text;user-select:text;word-break:break-all}
  #event-where,#signup-where{color:var(--ink)}
  .signup-add{display:flex;gap:8px}
  #signup-pick{flex:1;min-width:0;min-height:44px;padding:0 12px;font:inherit;color:var(--ink);background:#1b1f26;
    border:1px solid var(--edge);border-radius:8px}
  .btn{min-height:44px;padding:0 18px;border-radius:8px;background:#2b323d;font-weight:700}
  .btn.small{min-height:36px;padding:0 12px;font-weight:600;color:var(--dim)}
  button:disabled,input:disabled{opacity:.45;cursor:default}
  .prow{display:flex;align-items:center;gap:8px;padding:6px 0;border-top:1px solid var(--edge)}
  .prow span{flex:1 1 0;min-width:0;overflow-wrap:anywhere}
  .prow .day{white-space:nowrap}
  #widget-list{display:grid;grid-template-columns:1fr 1fr;gap:6px}
  #widget-list button{display:flex;justify-content:space-between;min-height:44px;padding:0 12px;align-items:center;border-radius:8px;background:#1b1f26;border:1px solid var(--edge);color:var(--ink);text-align:left}
  #widget-list button::after{content:"shown";color:var(--green);font-size:13px}
  #widget-list button[aria-pressed="false"]{color:var(--faint)}
  #widget-list button[aria-pressed="false"]::after{content:"hidden";color:var(--faint)}
  .sheet .done{margin-top:18px;width:100%;min-height:48px;border-radius:8px;background:#2b323d;font-weight:700}

  @media (orientation: portrait){
    html,body{height:auto}
    body{overflow:visible;min-height:100%}
    main{flex:0 0 auto}
    .view{height:auto}
    #simple{flex-direction:column}
    .view>*,.row>*,.view .group>*{flex:0 0 auto!important}
    #full .row{flex-direction:column}
    #full .lower>.delta{order:-1}
    #full .left{flex-direction:row}
    #full .left>.tw{flex:1.3 1 0!important}
    #full .left>.tw-position{flex:1 1 0!important}
    #full .centre>.tw-gear{flex:1 1 0!important}
    #full>.rpm{height:36px}
    #full .centre{height:clamp(200px,34vh,320px)}
    #full .right,#simple>.tyres{height:clamp(220px,36vh,360px)}
    #full>.trace{height:110px}
    #simple .side{flex-direction:row;min-height:180px}
    #simple .side>.tw{flex:1 1 0!important}
    .tw-laps .tw-times{column-gap:12px}
    .tw-laps .tw-v{font-size:clamp(14px,4.4vw,24px)}
    .tw-laps .tw-stat.hi .tw-v,.tw-clock{font-size:clamp(18px,6.4vw,34px)}
    .tw-big{font-size:clamp(30px,11vw,64px)}
    .tw-speed .tw-big{font-size:clamp(44px,17vw,96px)}
    .tw-g{font-size:clamp(90px,36vw,200px)}
    .tw-tv{font-size:clamp(26px,10vw,52px)}
    #simple .tw-tv{font-size:clamp(34px,13vw,72px)}
    #simple .tw-fuel .tw-big{font-size:clamp(48px,20vw,110px)}
    #simple .tw-g{font-size:clamp(60px,20vw,120px)}
    .tw-time{font-size:clamp(24px,8vw,48px)}
    #simple .tw-ta{font-size:clamp(14px,5vw,24px)}
    .tw-pedal{width:clamp(32px,10vw,56px)}
    #waiting{position:fixed;inset:auto 16px 40% 16px;padding:24px}
    header{padding-bottom:4px}
    .tabs{flex:1 1 100%}
    .tabs button{flex:1 1 0;padding:0 6px}
    #status{justify-content:flex-start}
  }
  @media (orientation: landscape) and (max-height: 500px){
    html,body{height:auto}
    body{overflow:visible;min-height:100%}
    main{flex:0 0 auto}
    .view{height:auto}
    #full{height:calc(100vh - var(--head,48px) - 2 * var(--gap));height:calc(100dvh - var(--head,48px) - 2 * var(--gap));min-height:220px}
    #full>.rpm{flex:0 0 14px}
    #full>.main{flex:1.1 1 0}
    #full>.lower{flex:1 1 0}
    #full>.trace{display:none}
    #simple{height:calc(100vh - var(--head,48px) - 2 * var(--gap));height:calc(100dvh - var(--head,48px) - 2 * var(--gap));min-height:220px}
    header{flex-wrap:nowrap}
    .tabs button{padding:0 12px}
    #status{gap:2px 14px}
    .chip{font-size:14px}
    .tw{padding:6px 10px}
    .tw-label{font-size:11px}
    .tw-big{font-size:30px}
    .tw-unit,.tw-of{font-size:13px}
    .tw-speed .tw-big{font-size:52px}
    .tw-g{font-size:104px}
    .tw-rev{font-size:15px}
    .tw-suggest,.tw-gearline::before{font-size:18px;min-width:1.1em}
    .tw-laps .tw-times{column-gap:10px}
    .tw-laps .tw-v{font-size:14px}
    .tw-pedal{width:30px}
    .tw-tv{font-size:24px}
    .tw-ta{font-size:13px}
    .tw-mode{font-size:11px;margin-top:4px}
    .tw-k{font-size:11px}
    .tw-v{font-size:16px}
    .tw-stat.hi .tw-v,.tw-clock{font-size:20px}
    .tw-lapno{font-size:13px}
    .tw-gauge{margin:4px 0 6px}
    .tw-deltabar{height:12px;margin-top:6px}
    .tw-ref{font-size:13px}
    .tw-time{font-size:32px}
    #simple .tw-tv{font-size:44px}
    #simple .tw-ta{font-size:18px}
    #simple .tw-fuel .tw-big{font-size:56px}
    #simple .tw-fuel .tw-stat.hi .tw-v{font-size:32px}
    #simple .tw-fuel .tw-v{font-size:20px}
    #simple .tw-fuel .tw-k{font-size:14px}
    #simple .tw-g{font-size:88px}
    #waiting{position:fixed;inset:auto 16px 40% 16px;padding:24px}
    #full .tw{padding:4px 8px}
    #full .tw-speed .tw-big{font-size:clamp(28px,11vh,52px)}
    #full .tw-big{font-size:clamp(18px,7vh,30px)}
    #full .tw-g{font-size:clamp(56px,24vh,104px)}
    #full .tw-tv{font-size:clamp(16px,6vh,24px)}
    #full .tw-ta{font-size:clamp(10px,3.4vh,13px)}
    #full .tw-label,#full .tw-k{font-size:10px}
    #full .tw-v{font-size:13px}
    #full .tw-stat.hi .tw-v,#full .tw-clock{font-size:16px}
    #full .tw-gauge{margin:2px 0 3px}
    #full .tw-fuel .tw-stats{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}
    #full .tw-fuel .tw-stat{flex-direction:column;align-items:flex-start;gap:0}
  }
</style>
</head>
<body>
<header>
  <nav class="tabs" role="tablist">
    <button type="button" role="tab" data-view="full">Full</button>
    <button type="button" role="tab" data-view="simple">Simple</button>
    <button type="button" role="tab" data-view="log">Log</button>
    <button type="button" role="tab" data-view="settings" id="open-settings">Settings</button>
  </nav>
  <div id="status" role="status"><span class="chip" data-tone="off">Connecting</span></div>
</header>
<main>
  <section id="full" class="view" data-name="full">
    <div class="cell rpm" data-widget="rpm"></div>
    <div class="row main group">
      <div class="group left">
        <div data-widget="speed"></div>
        <div data-widget="position"></div>
      </div>
      <div class="cell centre group">
        <div data-widget="pedals" data-part="brake"></div>
        <div data-widget="gear"></div>
        <div data-widget="pedals" data-part="throttle"></div>
      </div>
      <div class="cell right" data-widget="tyres"></div>
    </div>
    <div class="row lower group">
      <div class="cell fuel" data-widget="fuel"></div>
      <div class="cell laps" data-widget="laps"></div>
      <div class="cell delta" data-widget="delta"></div>
    </div>
    <div class="cell trace" data-widget="trace"></div>
  </section>
  <section id="simple" class="view" data-name="simple">
    <div class="cell tyres" data-widget="tyres"></div>
    <div class="cell fuel" data-widget="fuel"></div>
    <div class="group side">
      <div data-widget="laps" data-variant="avg"></div>
      <div data-widget="gear"></div>
    </div>
  </section>
  <section id="log" class="view" data-name="log" hidden>
    <div class="cell"><div id="log-empty">No messages yet.</div><div id="log-lines"></div></div>
  </section>
  <section id="sheet" class="view" data-name="settings" hidden>
    <div class="sheet">
      <h2>Settings</h2>
      <div class="card" id="readonly" hidden>This screen only shows the settings. Change them on the device that runs the sender.</div>
      <div class="card">
        <div class="units">
          <div>
            <h3>Speed</h3>
            <div class="seg" data-pref="speed"><button type="button" data-value="kmh">km/h</button><button type="button" data-value="mph">mph</button></div>
          </div>
          <div>
            <h3>Temperature</h3>
            <div class="seg" data-pref="temp"><button type="button" data-value="c">&deg;C</button><button type="button" data-value="f">&deg;F</button></div>
          </div>
        </div>
        <p class="note" id="units-note"></p>
      </div>
      <div class="card">
        <h3>Phone or tablet</h3>
        <button type="button" class="switch" id="lan-switch" role="switch" aria-checked="false"><span class="knob"></span><span>Show this dashboard on a phone or tablet in the same Wi&#8209;Fi</span></button>
        <p class="note" id="lan-note"></p>
        <div id="lan-box" hidden>
          <canvas id="lan-qr" width="216" height="216" aria-label="QR code of the dashboard address"></canvas>
          <div id="lan-text">
            <p id="lan-scan"></p>
            <div id="lan-url"></div>
          </div>
        </div>
      </div>
      <div class="card" id="event-card" hidden>
        <h3>Event</h3>
        <div id="event-out">
          <p>On race day the invite page shows your command. Paste it here and press Join: the sender then sends your telemetry to the broadcast, with no restart.</p>
          <textarea id="event-input" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Paste the command from the invite page" aria-label="Paste the command from the invite page"></textarea>
          <button type="button" class="btn" id="event-join">Join</button>
        </div>
        <p id="event-where"></p>
        <button type="button" class="btn" id="event-leave" hidden>Leave event</button>
        <p class="note" id="event-note"></p>
      </div>
      <div class="card" id="signup-card" hidden>
        <h3>Next stint or segment</h3>
        <p id="signup-where"></p>
        <p>Driving the next one too, for example the Super Pole after Q1? Pick it and sign up: Race Control approves it like a registration on the invite page. Once approved, press Switch now when your current one is over.</p>
        <div class="signup-add">
          <select id="signup-pick" aria-label="Stint or segment"></select>
          <button type="button" class="btn" id="signup-go">Sign up</button>
        </div>
        <p class="note" id="signup-note"></p>
        <button type="button" class="btn" id="signup-switch" hidden>Switch now</button>
      </div>
      <div class="card">
        <h3>Send to another app</h3>
        <p>For SimHub, GT Race Engineer or a similar app: the sender passes every packet on to the address that app receives on. Enter the same port in that app.</p>
        <ul id="fwd-list"></ul>
        <div class="fwd-add" id="fwd-add">
          <input id="fwd-input" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="127.0.0.1:PORT" aria-label="Address of the app">
          <button type="button" class="btn" id="fwd-button">Add</button>
        </div>
        <p class="note" id="fwd-note"></p>
      </div>
      <div class="card">
        <h3>This screen</h3>
        <h3>Tyres show</h3>
        <div class="seg" data-pref="tyre"><button type="button" data-value="both">both</button><button type="button" data-value="avg">avg</button><button type="button" data-value="now">now</button></div>
        <h3>Widgets</h3>
        <div id="widget-list"></div>
      </div>
      <div class="card">
        <h3>Sender</h3>
        <p id="sender-version"></p>
        <p id="update-text"></p>
        <button type="button" class="btn" id="update-go" hidden>Install and restart</button>
        <p class="note" id="update-note"></p>
        <button type="button" class="switch" id="preview-opt" role="switch" aria-checked="false"><span class="knob"></span><span>Show preview builds (for testing)</span></button>
        <div id="preview-list"></div>
        <p class="note" id="preview-note"></p>
        <button type="button" class="btn" id="stop-go" hidden>Stop sender</button>
        <p class="note" id="stop-note"></p>
      </div>
      <button type="button" class="done" id="close-settings">Back to the dashboard</button>
    </div>
  </section>
  <div id="waiting" hidden>waiting for GT7</div>
</main>
<script id="sender-logic">
(function (root) {
  "use strict";

  var RC = {
    pending: ["wait", "Waiting"], approved: ["info", "Approved"], receiving: ["ok", "Live"],
    quiet: ["wait", "No data"], rejected: ["bad", "Rejected"], disconnected: ["bad", "Disconnected"],
    dropped: ["bad", "Dropped"]
  };
  // The invite page's advice for a registration the broadcast no longer takes.
  var ENDED = {
    rejected: "Check your entry and stint and register again on the invite page",
    disconnected: "Register again on the invite page", dropped: "Register again on the invite page"
  };
  var UPLOAD_AMBER_S = 10;
  var UPLOAD_RED_S = 30;
  var STATUS_STALE_S = 5;
  var DATA_RETRY_MAX_MS = 2000;

  // The wait before the next /data poll after a failed one: doubles up to 2 s.
  function retryDelay(prev) {
    return Math.min(DATA_RETRY_MAX_MS, prev * 2);
  }

  function num(v) {
    return typeof v === "number" && isFinite(v);
  }

  function ago(s) {
    var n = Math.floor(s);
    return n < 120 ? n + " s ago" : Math.floor(n / 60) + " min ago";
  }

  function heartbeat(upload, age) {
    var up = upload || {};
    age = num(age) ? age : 0;
    if (num(up.last_ok_s)) {
      var s = up.last_ok_s + age;
      return {tone: s >= UPLOAD_RED_S ? "bad" : s >= UPLOAD_AMBER_S ? "wait" : "ok", text: "Last upload " + ago(s)};
    }
    if (num(up.failing_s)) {
      var f = up.failing_s + age;
      return {tone: f >= UPLOAD_RED_S ? "bad" : "wait", text: "Upload problem"};
    }
    return {tone: "off", text: "No upload yet"};
  }

  function playstation(ps) {
    ps = ps || {};
    if (ps.state === "receiving") {
      var hz = num(ps.rate_hz) ? Math.round(ps.rate_hz) : 0;
      return {tone: "ok", text: hz > 0 ? "PlayStation " + hz + "/s" : "PlayStation found"};
    }
    if (ps.state === "quiet") return {tone: "bad", text: "PlayStation: no data"};
    if (typeof ps.hint === "string" && ps.hint) return {tone: "bad", text: ps.hint};
    return {tone: "wait", text: "PlayStation: searching"};
  }

  function bar(st, age, switching, updated) {
    if (!st || typeof st !== "object" || (num(age) && age > STATUS_STALE_S)) {
      if (switching) return [{key: "none", tone: "info", text: "Switching phone and tablet access"}];
      return updated ? [{key: "none", tone: "wait", text: "Updated: the sender starts again"}]
        : [{key: "none", tone: "bad", text: "Status not available"}];
    }
    var items = [];
    if (st.mode === "practice") {
      items.push({key: "rc", tone: "info", text: "Practice: nothing is uploaded"});
      items.push(dict("ps", playstation(st.playstation)));
      return items;
    }
    var state = (st.race_control || {}).state;
    var gt7 = (st.playstation || {}).state === "receiving";
    // The relay counts the sender's keepalives as receiving; Live also needs data from GT7.
    if (state === "receiving" && !gt7) state = "approved";
    var rc = RC[state];
    items.push({key: "rc", tone: rc ? rc[0] : "off", text: "Race Control: " + (rc ? rc[1] : "checking")});
    if (ENDED[state]) {
      items.push({key: "hint", tone: "bad", text: ENDED[state]});
      return items;
    }
    if (state === "approved" && !gt7 && !(st.playstation || {}).hint) {
      items.push({key: "hint", tone: "wait", text: "Start a session in GT7"});
    }
    items.push(dict("ps", playstation(st.playstation)));
    items.push(dict("up", heartbeat(st.upload, age)));
    return items;
  }

  function dict(key, v) {
    return {key: key, tone: v.tone, text: v.text};
  }

  // True when the network address is a real one; the sender names an unknown one in angle brackets.
  function scannable(url) {
    return /^https?:\/\/[A-Za-z0-9.\-]+(:\d+)?\//.test(String(url || ""));
  }

  // Whether the network switch asked at `asked` came out as wanted: null until a status answer
  // after the ask shows it, or the deadline passed with an answer still showing the old state.
  // A busy machine may take this long to switch phone and tablet access.
  var SWITCH_WAIT_MS = 10000;

  function switchDeadline(asked) {
    return asked + SWITCH_WAIT_MS;
  }

  function switched(wanted, asked, deadline, st, at) {
    if (!st || typeof st !== "object" || !(at > asked)) return null;
    var on = !!(st.lan && st.lan.on);
    if (on === wanted) return true;
    return at >= deadline ? false : null;
  }

  // The settings' Event block: only on the device that runs a sender started for practice.
  function eventBlock(local, ev, st) {
    if (!local || !ev || typeof ev !== "object") return {hidden: true};
    if (ev.joined) {
      var entry = st && st.race_control && st.race_control.entry ? String(st.race_control.entry) : "";
      return {hidden: false, joined: true,
        text: "Sending to the event at " + String(ev.host) + (entry ? " for " + entry : "") + "."};
    }
    return {hidden: false, joined: false, text: ev.ended
      ? "The broadcast ended your code: " + String(ev.ended) + ". Get a new command on the invite page and paste it here." : ""};
  }

  // The command the invite page hands over in the address's fragment, or null.
  function handoverCommand(hash) {
    var m = /^#join=(.{1,4096})$/.exec(String(hash || ""));
    if (!m) return null;
    try {
      return decodeURIComponent(m[1]);
    } catch (e) {
      return null;
    }
  }

  // What the settings say about a handed-over command. Any web page can set the link, so the host is
  // the one the sender's own join parser read, and the driver decides by pressing Join.
  function handoverAdvice(local, ev, host) {
    if (!local) return {fill: false, text: "Open the invite page's link on the device that runs the sender."};
    var text = "A link put a command for the event at " + host + " here";
    if (ev && ev.joined) text += ", instead of the one at " + String(ev.host);
    return {fill: true, text: text + ". Press Join only if it comes from your invite page."};
  }

  // The settings' sign-up for another stint or segment: on this device, for a run that sends with a code.
  function signupBlock(local, su) {
    if (!local || !su || typeof su !== "object") return {hidden: true};
    var segments = Array.isArray(su.segments) ? su.segments.map(String) : [];
    if (!segments.length) return {hidden: true};
    var current = su.segment ? String(su.segment) : "";
    var out = {hidden: false, text: current ? "Registered for " + current + "." : "Registered without a stint or segment.",
      options: segments.filter(function (s) { return s !== current; }), note: "", tone: "", canSwitch: false};
    var next = su.next;
    if (next && typeof next === "object") {
      var seg = String(next.segment);
      if (next.state === "rejected") {
        out.note = "Race Control rejected the sign-up for " + seg + ".";
        out.tone = "bad";
      } else if (next.state === "ended") {
        out.note = "The sign-up for " + seg + " no longer counts: sign up again.";
        out.tone = "bad";
      } else if (next.state === "approved") {
        out.note = "Race Control approved " + seg + ". Press Switch now once " + (current || "your current one") + " is over.";
        out.tone = "ok";
        out.canSwitch = true;
      } else {
        out.note = "Signed up for " + seg + ": waiting for Race Control.";
        out.tone = "wait";
      }
    }
    return out;
  }

  // The speed and temperature units the sender is set to, which win over this screen's last
  // choice; a missing or unknown one is null.
  function versionText(st) {
    var v = st && st.version;
    if (typeof v !== "string" || !v) return "";
    return v === "dev" ? "racecast-sender, development copy" : "racecast-sender v" + v;
  }

  // The Sender card's update line: {text, button, tone, note}. Only the device that runs the
  // sender installs; a phone or tablet only says so.
  function updateBlock(st, local) {
    var u = st && st.update, out = {text: "", button: false, tone: "", note: ""};
    if (!u || typeof u !== "object" || !u.enabled) return out;
    var v = typeof u.available === "string" ? u.available : "";
    if (u.state === "installing") return {text: String(u.note || ""), button: false, tone: "wait", note: ""};
    if (u.state === "installed") {
      out.text = String(u.note || "") + ". The sender starts again.";
      out.done = true;
      return out;
    }
    if (u.state === "failed") {
      out.tone = "bad";
      out.note = "The update failed: " + String(u.note || "");
    }
    if (v) {
      out.text = u.source === "event" ? "The joined event runs v" + v + ", a newer sender." : "racecast-sender v" + v + " is out.";
      out.button = !!local;
      if (!local) out.note = "Install it on the device that runs the sender.";
      else if (!out.note) out.note = u.source === "event"
        ? "Installing it restarts the sender: the upload pauses for a few seconds."
        : "Installing it restarts the sender.";
      return out;
    }
    if (u.failed) {
      out.note = "The update check failed: " + String(u.failed);
      return out;
    }
    if (!out.note) out.text = u.preview ? "This is a preview build: releases replace it once they are out." : "Up to date.";
    return out;
  }

  // The opt-in preview list: {rows: [{tag, text}], install, note}. Previews install only on the
  // device that runs the sender and only while it has joined no event.
  function previewList(d, local) {
    var out = {rows: [], install: false, note: ""};
    if (!d || typeof d !== "object") return out;
    if (d.failed) {
      out.note = "GitHub did not answer: " + String(d.failed);
      return out;
    }
    out.rows = (Array.isArray(d.rows) ? d.rows : []).map(function (r) {
      var day = String(r.published || "").slice(0, 10);
      return {tag: String(r.tag || ""), title: String(r.title || r.tag || ""), day: day};
    });
    if (d.joined) {
      out.rows = [];
      out.note = "Preview builds install outside an event only: Leave event first.";
    } else if (!out.rows.length) out.note = "No preview builds right now.";
    else if (!local) out.note = "Install one on the device that runs the sender.";
    else {
      out.install = true;
      out.note = "Installing one restarts the sender.";
    }
    return out;
  }

  function units(st) {
    var sp = st && st.speed_unit, t = st && st.temp_unit;
    return {speed: sp === "kmh" || sp === "mph" ? sp : null, temp: t === "c" || t === "f" ? t : null};
  }

  function utf8(text) {
    var s = unescape(encodeURIComponent(text)), out = [];
    for (var i = 0; i < s.length; i++) out.push(s.charCodeAt(i));
    return out;
  }

  // ECC level M per version 1 to 10: EC codewords per block, then [blocks, data codewords] groups.
  var QR_M = [null, [10, [1, 16]], [16, [1, 28]], [26, [1, 44]], [18, [2, 32]], [24, [2, 43]],
    [16, [4, 27]], [18, [4, 31]], [22, [2, 38], [2, 39]], [22, [3, 36], [2, 37]], [26, [4, 43], [1, 44]]];
  var QR_ALIGN = [null, [], [6, 18], [6, 22], [6, 26], [6, 30], [6, 34], [6, 22, 38], [6, 24, 42],
    [6, 26, 46], [6, 28, 50]];

  function qrDataWords(v) {
    var n = 0;
    for (var g = 1; g < QR_M[v].length; g++) n += QR_M[v][g][0] * QR_M[v][g][1];
    return n;
  }

  function gfMul(x, y) {
    var z = 0;
    for (var i = 7; i >= 0; i--) {
      z = (z << 1) ^ ((z >>> 7) * 0x11d);
      z ^= ((y >>> i) & 1) * x;
    }
    return z;
  }

  function rsDivisor(degree) {
    var out = [], r = 1, i, j;
    for (i = 0; i < degree - 1; i++) out.push(0);
    out.push(1);
    for (i = 0; i < degree; i++) {
      for (j = 0; j < degree; j++) {
        out[j] = gfMul(out[j], r);
        if (j + 1 < degree) out[j] ^= out[j + 1];
      }
      r = gfMul(r, 2);
    }
    return out;
  }

  function rsRemainder(data, div) {
    var out = div.map(function () { return 0; });
    data.forEach(function (b) {
      var f = b ^ out.shift();
      out.push(0);
      for (var i = 0; i < div.length; i++) out[i] ^= gfMul(div[i], f);
    });
    return out;
  }

  function qrCodewords(bytes, v) {
    var bits = [], cap = qrDataWords(v) * 8, i;
    function put(val, len) {
      for (var k = len - 1; k >= 0; k--) bits.push((val >>> k) & 1);
    }
    put(4, 4);
    put(bytes.length, v < 10 ? 8 : 16);
    bytes.forEach(function (b) { put(b, 8); });
    put(0, Math.min(4, cap - bits.length));
    put(0, (8 - bits.length % 8) % 8);
    for (i = 0; bits.length < cap; i++) put(i % 2 ? 0x11 : 0xec, 8);
    var words = [];
    for (i = 0; i < bits.length; i += 8) {
      var w = 0;
      for (var k = 0; k < 8; k++) w = (w << 1) | bits[i + k];
      words.push(w);
    }
    var spec = QR_M[v], div = rsDivisor(spec[0]), blocks = [], at = 0;
    for (var g = 1; g < spec.length; g++) {
      for (var b = 0; b < spec[g][0]; b++) {
        var d = words.slice(at, at + spec[g][1]);
        at += spec[g][1];
        blocks.push({d: d, e: rsRemainder(d, div)});
      }
    }
    var out = [], most = spec[spec.length - 1][1];
    for (i = 0; i < most; i++) blocks.forEach(function (bl) { if (i < bl.d.length) out.push(bl.d[i]); });
    for (i = 0; i < spec[0]; i++) blocks.forEach(function (bl) { out.push(bl.e[i]); });
    return out;
  }

  var MASKS = [
    function (x, y) { return (x + y) % 2 === 0; },
    function (x, y) { return y % 2 === 0; },
    function (x) { return x % 3 === 0; },
    function (x, y) { return (x + y) % 3 === 0; },
    function (x, y) { return (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0; },
    function (x, y) { return x * y % 2 + x * y % 3 === 0; },
    function (x, y) { return (x * y % 2 + x * y % 3) % 2 === 0; },
    function (x, y) { return ((x + y) % 2 + x * y % 3) % 2 === 0; }
  ];

  function qrBase(v, words) {
    var n = 17 + 4 * v, m = [], fn = [], x, y, i;
    for (y = 0; y < n; y++) {
      m.push([]);
      fn.push([]);
      for (x = 0; x < n; x++) {
        m[y].push(false);
        fn[y].push(false);
      }
    }
    function set(px, py, dark) {
      m[py][px] = dark;
      fn[py][px] = true;
    }
    for (i = 0; i < n; i++) {
      set(6, i, i % 2 === 0);
      set(i, 6, i % 2 === 0);
    }
    [[3, 3], [n - 4, 3], [3, n - 4]].forEach(function (c) {
      for (var dy = -4; dy <= 4; dy++) {
        for (var dx = -4; dx <= 4; dx++) {
          var d = Math.max(Math.abs(dx), Math.abs(dy)), px = c[0] + dx, py = c[1] + dy;
          if (px >= 0 && px < n && py >= 0 && py < n) set(px, py, d !== 2 && d !== 4);
        }
      }
    });
    var al = QR_ALIGN[v], last = al.length - 1;
    al.forEach(function (ax, a) {
      al.forEach(function (ay, b) {
        if ((a === 0 && b === 0) || (a === 0 && b === last) || (a === last && b === 0)) return;
        for (var dy = -2; dy <= 2; dy++) {
          for (var dx = -2; dx <= 2; dx++) set(ax + dx, ay + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
        }
      });
    });
    qrFormat(set, n, 0);
    if (v >= 7) {
      var rem = v;
      for (i = 0; i < 12; i++) rem = (rem << 1) ^ ((rem >>> 11) * 0x1f25);
      var vb = v << 12 | rem;
      for (i = 0; i < 18; i++) {
        var bit = ((vb >>> i) & 1) === 1, a2 = n - 11 + i % 3, b2 = Math.floor(i / 3);
        set(a2, b2, bit);
        set(b2, a2, bit);
      }
    }
    var k = 0;
    for (var right = n - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      for (var vert = 0; vert < n; vert++) {
        for (var j = 0; j < 2; j++) {
          x = right - j;
          y = ((right + 1) & 2) === 0 ? n - 1 - vert : vert;
          if (!fn[y][x] && k < words.length * 8) {
            m[y][x] = ((words[k >>> 3] >>> (7 - (k & 7))) & 1) === 1;
            k++;
          }
        }
      }
    }
    return {n: n, m: m, fn: fn, set: set};
  }

  function qrFormat(set, n, mask) {
    var data = mask, rem = data, i;
    for (i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >>> 9) * 0x537);
    var bits = (data << 10 | rem) ^ 0x5412;
    function bit(k) { return ((bits >>> k) & 1) === 1; }
    for (i = 0; i <= 5; i++) set(8, i, bit(i));
    set(8, 7, bit(6));
    set(8, 8, bit(7));
    set(7, 8, bit(8));
    for (i = 9; i < 15; i++) set(14 - i, 8, bit(i));
    for (i = 0; i < 8; i++) set(n - 1 - i, 8, bit(i));
    for (i = 8; i < 15; i++) set(8, n - 15 + i, bit(i));
    set(8, n - 8, true);
  }

  function qrMasked(base, mask) {
    var n = base.n, out = [], fn = base.fn, x, y;
    for (y = 0; y < n; y++) {
      out.push([]);
      for (x = 0; x < n; x++) out[y].push(base.m[y][x] !== (!fn[y][x] && MASKS[mask](x, y)));
    }
    qrFormat(function (px, py, dark) { out[py][px] = dark; }, n, mask);
    return out;
  }

  function qrPenalty(m) {
    var n = m.length, score = 0, dark = 0, x, y;
    function addRun(len, h) {
      if (h[0] === 0) len += n;
      h.pop();
      h.unshift(len);
    }
    function count(h) {
      var c = h[1], core = c > 0 && h[2] === c && h[3] === c * 3 && h[4] === c && h[5] === c;
      return (core && h[0] >= c * 4 && h[6] >= c ? 1 : 0) + (core && h[6] >= c * 4 && h[0] >= c ? 1 : 0);
    }
    function line(get) {
      var color = false, run = 0, h = [0, 0, 0, 0, 0, 0, 0];
      for (var i = 0; i < n; i++) {
        if (get(i) === color) {
          run++;
          if (run === 5) score += 3;
          else if (run > 5) score++;
        } else {
          addRun(run, h);
          if (!color) score += count(h) * 40;
          color = get(i);
          run = 1;
        }
      }
      if (color) {
        addRun(run, h);
        run = 0;
      }
      addRun(run + n, h);
      score += count(h) * 40;
    }
    for (y = 0; y < n; y++) line(function (i) { return m[y][i]; });
    for (x = 0; x < n; x++) line(function (i) { return m[i][x]; });
    for (y = 0; y < n - 1; y++) {
      for (x = 0; x < n - 1; x++) {
        var c = m[y][x];
        if (c === m[y][x + 1] && c === m[y + 1][x] && c === m[y + 1][x + 1]) score += 3;
      }
    }
    for (y = 0; y < n; y++) for (x = 0; x < n; x++) if (m[y][x]) dark++;
    score += (Math.ceil(Math.abs(dark * 20 - n * n * 10) / (n * n)) - 1) * 10;
    return score;
  }

  // The QR code of `text` (byte mode, ECC M, version 1 to 10) as rows of booleans, or null when
  // it does not fit; `mask` forces a mask pattern, otherwise the lowest penalty wins.
  function qr(text, mask) {
    var bytes = utf8(String(text));
    for (var v = 1; v <= 10; v++) {
      if (4 + (v < 10 ? 8 : 16) + bytes.length * 8 > qrDataWords(v) * 8) continue;
      var base = qrBase(v, qrCodewords(bytes, v));
      if (mask >= 0 && mask < 8) return qrMasked(base, mask);
      var best = null, low = Infinity;
      for (var k = 0; k < 8; k++) {
        var cand = qrMasked(base, k), p = qrPenalty(cand);
        if (p < low) {
          low = p;
          best = cand;
        }
      }
      return best;
    }
    return null;
  }

  root.SenderPage = {bar: bar, eventBlock: eventBlock, signupBlock: signupBlock, handoverCommand: handoverCommand, handoverAdvice: handoverAdvice, heartbeat: heartbeat, units: units, versionText: versionText, updateBlock: updateBlock, previewList: previewList, scannable: scannable, switched: switched, switchDeadline: switchDeadline, qr: qr, retryDelay: retryDelay, UPLOAD_AMBER_S: UPLOAD_AMBER_S,
    UPLOAD_RED_S: UPLOAD_RED_S};
})(window);
</script>
<!--WIDGETS-->
<script>
(function () {
  "use strict";
  var W = window.TelemetryWidgets;
  var P = window.SenderPage;
  var KEY = "racecast.dashboard.";
  var CHOICES = {speed: ["kmh", "mph"], temp: ["c", "f"], tyre: ["both", "avg", "now"], view: ["full", "simple"]};
  var TABS = ["full", "simple", "log", "settings"];

  function load(name) {
    try {
      return window.localStorage.getItem(KEY + name);
    } catch (e) {
      return null;
    }
  }

  function save(name, value) {
    try {
      window.localStorage.setItem(KEY + name, value);
    } catch (e) {
      return;
    }
  }

  function pick(name) {
    var v = load(name);
    return CHOICES[name].indexOf(v) >= 0 ? v : CHOICES[name][0];
  }

  function hiddenList() {
    try {
      var v = JSON.parse(load("hidden") || "[]");
      return Array.isArray(v) ? v.filter(function (id) { return W.WIDGETS.indexOf(id) >= 0; }) : [];
    } catch (e) {
      return [];
    }
  }

  function $(id) {
    return document.getElementById(id);
  }

  var prefs = {speed: pick("speed"), temp: pick("temp"), tyre: pick("tyre"), hidden: hiddenList()};
  var SENT = {speed: "speed_unit", temp: "temp_unit"};
  var view = pick("view");
  var tab = view;
  var views = {full: $("full"), simple: $("simple"), log: $("log"), settings: $("sheet")};
  var statusEl = $("status");
  var header = document.querySelector("header");
  var waiting = $("waiting");
  var token = new URLSearchParams(location.search).get("t");
  var query = token ? "?t=" + encodeURIComponent(token) : "";
  var url = "/data" + query;
  var snap = null, feed = "off";

  function draw() {
    if (tab !== "full" && tab !== "simple") return;
    W.render(views[view], snap, prefs);
    views[view].querySelectorAll(".group").forEach(function (g) {
      g.hidden = !g.querySelector("[data-widget]:not([hidden])");
    });
  }

  var DATA_TIMEOUT_MS = 2000;
  var SETTINGS_TIMEOUT_MS = 10000;   // a network switch on a busy machine answers late
  var WAKE_GRACE_MS = 10000;
  var lock = null, locking = false, denied = false, sleepTimer = null;

  function wake() {
    if (lock || locking || denied || document.visibilityState !== "visible") return;
    try {
      if (!navigator.wakeLock || !navigator.wakeLock.request) return;
      locking = true;
      navigator.wakeLock.request("screen").then(function (l) {
        locking = false;
        lock = l;
        l.addEventListener("release", function () { lock = null; });
      }, function () {
        locking = false;
        denied = true;
      });
    } catch (e) {
      locking = false;
      denied = true;
    }
  }

  function sleep() {
    var l = lock;
    lock = null;
    try {
      if (l) l.release().catch(function () { return; });
    } catch (e) {
      return;
    }
  }

  function setState(state) {
    feed = state;
    waiting.hidden = state !== "waiting" || (tab !== "full" && tab !== "simple");
    if (state === "live") {
      clearTimeout(sleepTimer);
      sleepTimer = null;
      wake();
    } else if (sleepTimer === null) {
      sleepTimer = setTimeout(function () {
        sleepTimer = null;
        sleep();
      }, WAKE_GRACE_MS);
    }
  }

  function fit() {
    document.documentElement.style.setProperty("--head", header.offsetHeight + "px");
  }

  function setTab(name) {
    tab = name;
    if (name === "full" || name === "simple") {
      view = name;
      save("view", name);
    }
    Object.keys(views).forEach(function (k) { views[k].hidden = k !== name; });
    document.querySelectorAll(".tabs button").forEach(function (b) {
      b.setAttribute("aria-selected", String(b.getAttribute("data-view") === name));
    });
    waiting.hidden = feed !== "waiting" || (name !== "full" && name !== "simple");
    window.scrollTo(0, 0);
    logShown = "";
    logJump = name === "log";
    if (name === "log") logTried = 0;
    if (name === "settings") readSettings();
    else handoverShown = null;
    fit();
    draw();
  }

  function setPref(name, value) {
    prefs[name] = value;
    save(name, value);
    syncSheet();
    draw();
  }

  function syncSheet() {
    document.querySelectorAll(".seg").forEach(function (seg) {
      var name = seg.getAttribute("data-pref");
      seg.querySelectorAll("button").forEach(function (b) {
        b.setAttribute("aria-pressed", String(b.getAttribute("data-value") === prefs[name]));
      });
    });
    document.querySelectorAll("#widget-list button").forEach(function (b) {
      b.setAttribute("aria-pressed", String(prefs.hidden.indexOf(b.getAttribute("data-id")) < 0));
    });
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function note(id, text, tone) {
    var n = $(id);
    n.textContent = text || "";
    if (tone) n.setAttribute("data-tone", tone);
    else n.removeAttribute("data-tone");
  }

  function timed(path, opts, ms) {
    var ctl = typeof AbortController === "function" ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, ms || DATA_TIMEOUT_MS) : null;
    var o = opts || {};
    o.cache = "no-store";
    if (ctl) o.signal = ctl.signal;
    return fetch(path, o).then(function (r) {
      clearTimeout(timer);
      return r;
    }, function (err) {
      clearTimeout(timer);
      throw err;
    });
  }

  function json(r) {
    if (!r.ok) throw new Error("HTTP " + r.status);
    return r.json();
  }

  // Status bar
  var status = null, statusAt = 0, shown = "", switching = 0, firstVersion = null, installed = null;
  var previewsOn = load("previews") === "1", previewsDoc = null, previewsAt = 0, previewBusy = false;

  function drawBar() {
    var age = status ? (Date.now() - statusAt) / 1000 : 0;
    var items = P.bar(status, age, Date.now() < switching, !!installed);
    var key = JSON.stringify(items);
    if (key === shown) return;
    shown = key;
    clear(statusEl);
    items.forEach(function (it) {
      var c = el("span", "chip", it.text);
      c.setAttribute("data-tone", it.tone);
      c.setAttribute("data-key", it.key);
      statusEl.appendChild(c);
    });
    fit();
  }

  function pollStatus() {
    return timed("/status" + query).then(json).then(function (st) {
      if (firstVersion && st.version && st.version !== firstVersion) {
        location.reload();
        return;
      }
      firstVersion = firstVersion || st.version || null;
      var up = st.update;
      $("open-settings").classList.toggle("has-update", !!(up && up.available && up.state !== "installed"));
      status = st;
      statusAt = Date.now();
      drawBar();
      var u = P.units(st);
      if (!posting) {
        if (u.speed && u.speed !== prefs.speed) setPref("speed", u.speed);
        if (u.temp && u.temp !== prefs.temp) setPref("temp", u.temp);
      }
      var ev = settings && settings.event;
      if (tab === "settings" && ev && !posting && (st.mode === "event") !== !!ev.joined) readSettings();
      else if (tab === "settings" && settings && settings.signup && !posting) readSettings();
      else if (tab === "settings") drawSettings();
    }, function () {
      status = null;
      drawBar();
    });
  }

  // Log
  var logShown = "", logJump = false;

  function stamp(t) {
    var d = new Date(t * 1000);
    function two(n) { return n < 10 ? "0" + n : String(n); }
    return two(d.getHours()) + ":" + two(d.getMinutes()) + ":" + two(d.getSeconds());
  }

  function drawLog(lines) {
    var key = lines.length ? lines.length + ":" + lines[lines.length - 1].t + lines[lines.length - 1].text : "";
    if (key === logShown) return;
    logShown = key;
    var box = views.log, list = $("log-lines");
    if (box.scrollHeight <= box.clientHeight + 1) box = document.scrollingElement || document.documentElement;
    var atEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 40;
    clear(list);
    lines.forEach(function (line) {
      var row = el("div");
      row.appendChild(el("span", "t", stamp(line.t)));
      row.appendChild(document.createTextNode(String(line.text)));
      list.appendChild(row);
    });
    $("log-empty").hidden = lines.length > 0;
    if (box.scrollHeight <= box.clientHeight + 1) box = document.scrollingElement || document.documentElement;
    if (atEnd || logJump) box.scrollTop = box.scrollHeight;
    logJump = false;
  }

  function pollLog() {
    return timed("/log" + query).then(json).then(function (doc) {
      drawLog(doc && Array.isArray(doc.lines) ? doc.lines : []);
    });
  }

  // Settings
  var settings = null, runToken = null, posting = false, lanWanted = null, lanAsked = 0, remote = false;
  var stopped = false;
  var signingUp = false, signupRefused = false;
  var handover = P.handoverCommand(location.hash), handoverShown = null;   // a command from the invite page
  if (handover !== null || /^#join=/.test(location.hash)) history.replaceState(null, "", location.pathname + location.search);   // a refused sign-up keeps its note until the next try

  function readSettings() {
    return timed("/settings").then(function (r) {
      remote = r.status === 403;
      if (remote) {
        settings = null;
        runToken = null;
      }
      return json(r);
    }).then(function (doc) {
      settings = doc;
      runToken = doc.token;
    }, function () {
      if (!remote && tab === "settings") setTimeout(function () { if (!settings) readSettings(); }, 2000);
    }).then(drawSettings);
  }

  function lanState() {
    var lan = status && status.lan;
    return {on: !!(lan && lan.on), url: lan && lan.url ? String(lan.url) : null};
  }

  function drawQr(text) {
    var canvas = $("lan-qr"), ctx = canvas.getContext && canvas.getContext("2d");
    var m = text ? P.qr(text) : null;
    canvas.hidden = !m || !ctx;
    if (!m || !ctx) return;
    var quiet = 4, n = m.length + 2 * quiet;
    var scale = Math.max(1, Math.floor(canvas.width / n)), off = Math.floor((canvas.width - n * scale) / 2);
    ctx.fillStyle = "#fff";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#000";
    m.forEach(function (row, y) {
      row.forEach(function (dark, x) {
        if (dark) ctx.fillRect(off + (x + quiet) * scale, off + (y + quiet) * scale, scale, scale);
      });
    });
  }

  var qrFor = null;

  // Preview builds: an opt-in list from GitHub, read again at most once a minute while shown.
  function drawPreviews(local) {
    var u = status && status.update;
    var offered = !!(local && u && u.enabled && !updateRuns());
    $("preview-opt").hidden = !offered;
    $("preview-opt").setAttribute("aria-checked", String(previewsOn));
    if (offered && previewsOn && Date.now() - previewsAt > 60000) {
      previewsAt = Date.now();
      timed("/previews").then(json).then(function (d) { previewsDoc = d; }, function () {
        previewsDoc = {failed: "the sender does not answer"};
      }).then(function () { drawPreviews(!!settings && !remote); });
    }
    var pl = P.previewList(offered && previewsOn ? previewsDoc : null, local);
    var box = $("preview-list");
    box.textContent = "";
    pl.rows.forEach(function (row) {
      var line = document.createElement("div");
      line.className = "prow";
      var text = document.createElement("span");
      text.textContent = row.title;
      if (row.day) {
        var day = document.createElement("span");
        day.className = "day";
        day.textContent = row.day;
        text.appendChild(document.createTextNode(" \u00b7 "));
        text.appendChild(day);
      }
      line.appendChild(text);
      if (pl.install) {
        var go = document.createElement("button");
        go.type = "button";
        go.className = "btn";
        go.textContent = "Install";
        go.disabled = previewBusy;
        go.addEventListener("click", function () { installPreview(row.tag); });
        line.appendChild(go);
      }
      box.appendChild(line);
    });
    note("preview-note", pl.note, previewsDoc && previewsDoc.failed ? "bad" : "");
  }

  function updateRuns() {
    return !!(installed || (status && status.update && status.update.state === "installing"));
  }

  function installPreview(tag) {
    if (!runToken || previewBusy) return;
    previewBusy = true;
    drawPreviews(true);
    timed("/update", {method: "POST", body: JSON.stringify({tag: tag}),
      headers: {"Content-Type": "application/json", "X-Sender-Token": runToken}}, SETTINGS_TIMEOUT_MS).then(function (r) {
      if (!r.ok) {
        return r.text().then(function (text) {
          note("preview-note", r.status === 400 ? text : "The sender did not start the update.", "bad");
        });
      }
    }, function () {
      note("preview-note", "The sender does not answer. Is it still running?", "bad");
    }).then(function () {
      previewBusy = false;
    });
  }

  function drawSettings() {
    var local = !!settings && !remote;
    $("readonly").hidden = !remote;
    $("sender-version").textContent = P.versionText(status);
    var ub = P.updateBlock(status, local);
    if (ub.done) installed = ub;
    else if (!status && installed) ub = installed;   // the stopped sender no longer answers
    $("update-text").textContent = ub.text;
    if (ub.tone) $("update-text").setAttribute("data-tone", ub.tone);
    else $("update-text").removeAttribute("data-tone");
    $("update-go").hidden = !ub.button;
    $("stop-go").hidden = !local || stopped;
    note("update-note", ub.note, ub.tone === "bad" ? "bad" : "");
    drawPreviews(local);
    document.querySelectorAll('.seg[data-pref="speed"] button, .seg[data-pref="temp"] button').forEach(function (b) { b.disabled = !local; });
    var lan = lanState();
    var result = lanWanted === null ? null : P.switched(lanWanted, lanAsked, switching, status, statusAt);
    if (result !== null) {
      if (!result) {
        note("lan-note", lanWanted ? "Phones and tablets cannot connect: another app uses the port. The Log tab says more."
          : "The dashboard stays open for phones and tablets. The Log tab says more.", "bad");
      } else {
        note("lan-note", "");
      }
      switching = 0;
      lanWanted = null;
    }
    var sw = $("lan-switch");
    sw.disabled = !local || !status || Date.now() < switching;
    sw.setAttribute("aria-checked", String(lanWanted !== null && Date.now() < switching ? lanWanted : lan.on));
    $("lan-box").hidden = !lan.url;
    if (lan.url && lan.url !== qrFor) {
      qrFor = lan.url;
      $("lan-url").textContent = lan.url;
      var known = P.scannable(lan.url);
      $("lan-scan").textContent = known ? "Scan the code with the camera of the phone or tablet, or type this address in its browser:"
        : "Type this address in the browser of the phone or tablet, with this computer's network address in place of the part in angle brackets:";
      drawQr(known ? lan.url : "");
    }
    if (!lan.url) qrFor = null;
    var targets = local ? settings.forward.map(function (t) { return {target: t, ok: true}; })
      : (status && Array.isArray(status.forward) ? status.forward : []);
    var bad = {};
    (status && Array.isArray(status.forward) ? status.forward : []).forEach(function (f) { bad[f.target] = f.ok === false; });
    var list = $("fwd-list");
    clear(list);
    targets.forEach(function (f) {
      var li = el("li");
      li.appendChild(el("span", "fwd-target", String(f.target)));
      if (bad[f.target]) li.appendChild(el("span", "fwd-bad", "cannot send"));
      if (local) {
        var rm = el("button", "btn small", "Remove");
        rm.type = "button";
        rm.addEventListener("click", function () {
          send({forward: settings.forward.filter(function (t) { return t !== f.target; })}, "fwd-note");
        });
        li.appendChild(rm);
      }
      list.appendChild(li);
    });
    if (!targets.length) list.appendChild(el("li", "fwd-none", local ? "No app yet." : "None."));
    $("fwd-add").hidden = !local;
    if (!local) note("units-note", "");
    var ev = P.eventBlock(local, settings && settings.event, status);
    $("event-card").hidden = ev.hidden;
    if (!ev.hidden) {
      $("event-out").hidden = ev.joined;
      $("event-leave").hidden = !ev.joined;
      $("event-where").textContent = ev.text;
    }
    if (handover !== null && remote) {
      handoverShown = P.handoverAdvice(false, null, null);
      handover = null;
    } else if (handover !== null && runToken && !posting) {
      var handed = handover;
      handover = null;
      send({check: handed}, "event-note").then(function (ok) {
        if (ok && settings && settings.check) {
          handoverShown = P.handoverAdvice(true, settings.event, settings.check.host);
          $("event-input").value = handed;
        } else {
          handoverShown = {fill: false, text: $("event-note").textContent, tone: "bad"};
        }
        drawSettings();
      });
    }
    if (handoverShown) {
      $("event-card").hidden = false;
      if (handoverShown.fill) $("event-out").hidden = false;   // a joined run takes the new event through Join too
      else {
        $("event-out").hidden = true;
        $("event-leave").hidden = true;
        $("event-where").textContent = "";
      }
      note("event-note", handoverShown.text, handoverShown.tone || "wait");
    }
    var su = P.signupBlock(local, settings && settings.signup);
    $("signup-card").hidden = su.hidden;
    if (!su.hidden) {
      $("signup-where").textContent = su.text;
      var pick = $("signup-pick"), keep = pick.value;
      if (pick.getAttribute("data-options") !== JSON.stringify(su.options)) {
        pick.textContent = "";
        su.options.forEach(function (o) {
          var opt = document.createElement("option");
          opt.value = o;
          opt.textContent = o;
          pick.appendChild(opt);
        });
        pick.setAttribute("data-options", JSON.stringify(su.options));
        if (su.options.indexOf(keep) >= 0) pick.value = keep;
      }
      $("signup-go").disabled = !su.options.length;
      $("signup-switch").hidden = !su.canSwitch;
      if (!signingUp && !(signupRefused && !su.note)) note("signup-note", su.note, su.tone);
    }
  }

  function send(doc, noteId, retried) {
    if (!runToken) return Promise.resolve(false);
    posting = true;
    return timed("/settings", {method: "POST", body: JSON.stringify(doc),
      headers: {"Content-Type": "application/json", "X-Sender-Token": runToken}}, SETTINGS_TIMEOUT_MS).then(function (r) {
      if (r.status === 403 && !retried) {
        return readSettings().then(function () { return send(doc, noteId, true); });
      }
      if (!r.ok) {
        return r.text().then(function (text) {
          note(noteId, r.status === 400 ? text : "The sender did not take the change.", "bad");
          return false;
        });
      }
      return r.json().then(function (body) {
        settings = body;
        runToken = body.token;
        note(noteId, "");
        drawSettings();
        return true;
      });
    }, function () {
      note(noteId, "The sender does not answer. Is it still running?", "bad");
      return false;
    }).then(function (ok) {
      posting = false;
      return ok;
    });
  }

  var list = $("widget-list");
  W.WIDGETS.forEach(function (id) {
    var b = document.createElement("button");
    b.type = "button";
    b.setAttribute("data-id", id);
    b.textContent = W.LABELS[id];
    b.addEventListener("click", function () {
      var at = prefs.hidden.indexOf(id);
      if (at >= 0) prefs.hidden.splice(at, 1);
      else prefs.hidden.push(id);
      save("hidden", JSON.stringify(prefs.hidden));
      syncSheet();
      draw();
    });
    list.appendChild(b);
  });
  document.querySelectorAll(".seg button").forEach(function (b) {
    b.addEventListener("click", function () {
      var name = b.parentNode.getAttribute("data-pref"), value = b.getAttribute("data-value");
      if (!SENT[name]) {
        setPref(name, value);
        return;
      }
      var before = prefs[name], doc = {};
      doc[SENT[name]] = value;
      setPref(name, value);
      send(doc, "units-note").then(function (ok) {
        if (ok) note("units-note", "Saved for the next start too.");
        else setPref(name, before);
      });
    });
  });
  document.querySelectorAll(".tabs button").forEach(function (b) {
    b.addEventListener("click", function () { setTab(b.getAttribute("data-view")); });
  });
  document.querySelectorAll("[data-widget=\"tyres\"]").forEach(function (slot) {
    slot.addEventListener("click", function () {
      var modes = CHOICES.tyre;
      setPref("tyre", modes[(modes.indexOf(prefs.tyre) + 1) % modes.length]);
    });
  });
  $("close-settings").addEventListener("click", function () { setTab(view); });
  $("preview-opt").addEventListener("click", function () {
    previewsOn = !previewsOn;
    save("previews", previewsOn ? "1" : "0");
    previewsAt = 0;
    previewsDoc = null;
    drawSettings();
  });
  $("update-go").addEventListener("click", function () {
    if (!runToken) return;
    var go = $("update-go");
    go.disabled = true;
    timed("/update", {method: "POST", body: "{}",
      headers: {"Content-Type": "application/json", "X-Sender-Token": runToken}}, SETTINGS_TIMEOUT_MS).then(function (r) {
      if (!r.ok) {
        return r.text().then(function (text) {
          note("update-note", r.status === 400 ? text : "The sender did not start the update.", "bad");
        });
      }
    }, function () {
      note("update-note", "The sender does not answer. Is it still running?", "bad");
    }).then(function () {
      go.disabled = false;
    });
  });
  $("stop-go").addEventListener("click", function () {
    if (!runToken) return;
    var go = $("stop-go");
    go.disabled = true;
    timed("/quit", {method: "POST", body: "{}",
      headers: {"Content-Type": "application/json", "X-Sender-Token": runToken}}, SETTINGS_TIMEOUT_MS).then(function (r) {
      if (!r.ok) {
        note("stop-note", "The sender did not stop.", "bad");
        return;
      }
      stopped = true;
      note("stop-note", "The sender stopped. To start it again, run the start command in the terminal.");
      drawSettings();
    }, function () {
      note("stop-note", "The sender does not answer. Is it still running?", "bad");
    }).then(function () {
      go.disabled = false;
    });
  });
  $("lan-switch").addEventListener("click", function () {
    var want = !lanState().on;
    var text = want ? "Switching on for phones and tablets..." : "Switching off for phones and tablets...";
    lanWanted = want;
    lanAsked = Date.now();
    switching = P.switchDeadline(lanAsked);
    note("lan-note", text, "wait");
    drawSettings();
    send({lan: want}, "lan-note").then(function (ok) {
      if (!ok) {
        lanWanted = null;
        switching = 0;
      } else if (lanWanted !== null) {
        note("lan-note", text, "wait");
      }
      drawSettings();
    });
  });
  function addTarget() {
    var input = $("fwd-input"), value = input.value.trim();
    if (!value || !settings) return;
    send({forward: settings.forward.concat([value])}, "fwd-note").then(function (ok) {
      if (ok) input.value = "";
    });
  }
  $("fwd-button").addEventListener("click", addTarget);
  $("event-join").addEventListener("click", function () {
    var input = $("event-input"), text = input.value.trim();
    if (!text) {
      note("event-note", "Paste the command from the invite page first.", "bad");
      return;
    }
    $("event-join").disabled = true;
    handoverShown = null;
    send({join: text}, "event-note").then(function (ok) {
      $("event-join").disabled = false;
      if (ok) input.value = "";
      if (ok && settings && settings.note) note("event-note", String(settings.note), "wait");
    });
  });
  $("event-leave").addEventListener("click", function () {
    handoverShown = null;
    send({leave: true}, "event-note");
  });
  $("signup-go").addEventListener("click", function () {
    var segment = $("signup-pick").value;
    if (!segment) return;
    signingUp = true;
    signupRefused = false;
    $("signup-go").disabled = true;
    send({segment: segment}, "signup-note").then(function (ok) {
      signingUp = false;
      signupRefused = !ok;
      $("signup-go").disabled = false;
      drawSettings();
    });
  });
  $("signup-switch").addEventListener("click", function () {
    signingUp = true;
    signupRefused = false;
    $("signup-switch").disabled = true;
    send({switch: true}, "signup-note").then(function (ok) {
      signingUp = false;
      signupRefused = !ok;
      $("signup-switch").disabled = false;
      drawSettings();
    });
  });
  $("fwd-input").addEventListener("keydown", function (e) {
    if (e.key === "Enter") addTarget();
  });

  var touch = null;
  document.addEventListener("touchstart", function (e) {
    touch = e.touches.length === 1 ? {x: e.touches[0].clientX, y: e.touches[0].clientY} : null;
  }, {passive: true});
  document.addEventListener("touchend", function (e) {
    var start = touch;
    touch = null;
    if (!start || (tab !== "full" && tab !== "simple") || !e.changedTouches.length) return;
    var dx = e.changedTouches[0].clientX - start.x, dy = e.changedTouches[0].clientY - start.y;
    if (Math.abs(dx) >= 50 && Math.abs(dx) > Math.abs(dy)) setTab(dx < 0 ? "simple" : "full");
  }, {passive: true});
  window.addEventListener("resize", function () {
    fit();
    draw();
  });
  document.addEventListener("visibilitychange", function () {
    denied = false;
    if (feed === "live") wake();
  });

  function fetchData() {
    var ctl = typeof AbortController === "function" ? new AbortController() : null;
    var timer = ctl ? setTimeout(function () { ctl.abort(); }, DATA_TIMEOUT_MS) : null;
    return fetch(url, ctl ? {cache: "no-store", signal: ctl.signal} : {cache: "no-store"}).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    }).then(function (data) {
      clearTimeout(timer);
      return data;
    }, function (err) {
      clearTimeout(timer);
      throw err;
    });
  }

  function safeDraw() {
    try {
      draw();
    } catch (e) {
      console.error(e);
    }
  }

  var DATA_POLL_MS = 100, dataWait = DATA_POLL_MS;

  function show(data) {
    dataWait = DATA_POLL_MS;
    snap = data && data.ok ? data : null;
    setState(snap ? "live" : "waiting");
    safeDraw();
  }

  function lost() {
    dataWait = P.retryDelay(dataWait);
    snap = null;
    setState("off");
    safeDraw();
  }

  function next() {
    setTimeout(poll, 100);
  }

  function later() {
    setTimeout(poll, dataWait);
  }

  // The live values come as a stream at the sender's 30 Hz, drawn once per display frame;
  // without EventSource, or after three refused streams, the page polls /data instead.
  var stream = null, streamRefused = 0, streamSeen = 0, frame = null;
  var nextFrame = window.requestAnimationFrame
    ? function (f) { return window.requestAnimationFrame(f); }
    : function (f) { return setTimeout(f, 16); };

  function paint() {
    frame = null;
    safeDraw();
  }

  function streamed(e) {
    var data;
    try {
      data = JSON.parse(e.data);
    } catch (err) {
      return;
    }
    streamRefused = 0;
    streamSeen = Date.now();
    snap = data && data.ok ? data : null;
    setState(snap ? "live" : "waiting");
    if (frame === null) frame = nextFrame(paint);
  }

  function openStream() {
    if (typeof EventSource !== "function" || streamRefused >= 3) return false;
    try {
      stream = new EventSource("/data/stream" + query);
    } catch (err) {
      stream = null;
      streamRefused = 3;
      return false;
    }
    streamSeen = Date.now();
    stream.onmessage = streamed;
    stream.onerror = function () {
      if (stream && stream.readyState === 2) {
        stream = null;
        streamRefused += 1;
      }
    };
    return true;
  }

  function watchStream(now) {
    if (now - streamSeen > DATA_TIMEOUT_MS && feed !== "off") lost();
  }

  var statusTried = 0, logTried = 0;

  // One request at a time beside the stream, so a phone stays within the sender's two connections per device.
  function poll() {
    var now = Date.now();
    if (now - statusTried >= 1000) {
      statusTried = now;
      pollStatus().then(next, next);
    } else if (tab === "log" && now - logTried >= 2000) {
      logTried = now;
      pollLog().then(next, next);
    } else if (stream || openStream()) {
      watchStream(now);
      next();
    } else {
      fetchData().then(show, lost).then(later, later);
    }
  }

  function tick() {
    drawBar();
    setTimeout(tick, 1000);
  }

  setTab(handover !== null ? "settings" : TABS.indexOf(view) >= 0 ? view : "full");
  syncSheet();
  readSettings();
  poll();
  tick();
})();
</script>
</body>
</html>
'''


# copy of src/scripts/pit_stops.py: tools/sync-sender-copies.py keeps it equal
_SRC_PIT_STOPS = r'''"""One pit stop detection for every GT7 packet consumer (#1660).

GT7 sends no pit flag. It moves the car through the pit lane in steps, wherever the start
line lies: the position jumps, a standing car rolls at lane speed at once, and one packet
carries `loading`. A visit opens with any of these signs, so a lost packet or a sampled
stream loses no stop. It is a stop once the car rolled on to its box, stood there and GT7
then stepped it out again, and ends when the car leaves the lane's speed limit behind. A
spin shows no step, a car put back on the track stands at once and drives off without a
second step, a menu restart drops the lap counter."""
import collections
import math

STAND_MPS = 0.5        # the box shows readings slightly above zero
ROLL_MPS = 3.0         # GT7 rolls the car on to its box at once; after a reset onto the track it stands
STAND_S = 1.0          # the shortest stop, without any service, stands 1.6 s
LANE_EXIT_MPS = 25.0   # the pit lane limit is 80 km/h
VISIT_MAX_S = 180.0
MIN_DRIVEN_M = 500.0   # loading and standing before this is the start of a session
TYRE_STEP_C = 0.3      # GT7 sets all four new tyres to one temperature in one packet
TYRE_SPREAD_C = 0.1
FUEL_RISE_L = 0.05
AWAY_S = 2.0           # off track this long is the menu or a replay
MAX_GAP_S = 2.0
MAX_SPEED_MPS = 120.0
JUMP_M = 30.0          # past what the car can drive; the shortest step into a lane is 80 m
JUMP_GAP_S = 1.0       # after a longer silence a jump says nothing
KICK_MPS = 2.0         # GT7 steps the car out at the lane's limit, faster than it can accelerate
KICK_MPS2 = 15.0
START_MPS = 5.0        # GT7 sets a standing car rolling at the pit entry, past any launch
START_MPS2 = 20.0

Stop = collections.namedtuple("Stop", ["lap", "entry", "exit", "stand_s", "tyres", "fuel_l", "line"])
Stop.__doc__ = """`lap` is the counter at the entry, `entry` and `exit` are packet times, `stand_s`
the longest stand, `line` where the lap counter stepped: 'before' or 'after' the box, or None."""


class _Visit(object):
    __slots__ = ("lap", "entry", "stand", "longest", "stood_at", "tyres", "fuel", "stepped", "rolled", "released")

    def __init__(self, lap, now):
        self.lap = lap
        self.entry = now
        self.stand = 0.0
        self.longest = 0.0
        self.stood_at = None
        self.tyres = False
        self.fuel = 0.0
        self.stepped = None
        self.rolled = False
        self.released = False

    @property
    def stood(self):
        return self.longest >= STAND_S


def _jumped(last, pkt, dt):
    if dt > JUMP_GAP_S or None in (last.pos_x, last.pos_z, pkt.pos_x, pkt.pos_z):
        return False
    return math.hypot(pkt.pos_x - last.pos_x, pkt.pos_z - last.pos_z) > MAX_SPEED_MPS * dt + JUMP_M


def _stepped(last, pkt, dt):
    return pkt.loading or _jumped(last, pkt, dt)


def _set_rolling(last, pkt, dt):
    return last.speed_mps <= STAND_MPS and dt <= JUMP_GAP_S and pkt.speed_mps > START_MPS + START_MPS2 * dt


def _new_tyres(before, now):
    return max(now) - min(now) <= TYRE_SPREAD_C and max(abs(now[i] - before[i]) for i in range(4)) >= TYRE_STEP_C


class Detector(object):
    """Fold packets; `update` returns the finished Stop with the packet that left the lane."""
    __slots__ = ("_last", "_now", "_driven", "_away", "_visit", "rejected")

    def __init__(self):
        self._last = None
        self._now = None
        self._driven = 0.0
        self._away = 0.0
        self._visit = None
        self.rejected = False      # this packet ended a visit whose stand was no stop

    @property
    def in_box(self):
        """From the first stand in the pits until the car left the lane."""
        return self._visit is not None and self._visit.stood

    @property
    def visiting(self):
        """From the first step into the pit lane, before it is known to be a stop."""
        return self._visit is not None

    @property
    def in_lane(self):
        """GT7 rolls the car through the pit lane: a stand now is one in the pits."""
        return self._visit is not None and self._visit.rolled

    @property
    def known(self):
        """It has seen enough of this session to tell a pit stop from any other stand."""
        return self._driven >= MIN_DRIVEN_M

    @property
    def standing(self):
        """The car stands in the pits now, long enough to count."""
        return self._visit is not None and self._visit.stand >= STAND_S

    @property
    def confirmed(self):
        """GT7 stepped the car on after its stand: the visit is a pit stop."""
        return self._visit is not None and self._visit.released

    @property
    def entry_lap(self):
        """The lap in which the car entered the pits, None outside a visit."""
        return None if self._visit is None else self._visit.lap

    def state(self):
        """A JSON-safe copy for `restore`, without the last packet."""
        visit = self._visit
        return {"now": self._now, "driven": self._driven, "away": self._away,
                "visit": None if visit is None else {k: getattr(visit, k) for k in _Visit.__slots__}}

    def restore(self, state, last):
        """Continue from `state()` after the packet `last`."""
        self._last, self._now = last, state["now"]
        self._driven, self._away, visit = state["driven"], state["away"], state["visit"]
        self._visit = None
        if visit is not None:
            self._visit = _Visit(visit["lap"], visit["entry"])
            for k in _Visit.__slots__:
                setattr(self._visit, k, visit[k])

    def update(self, pkt, now):
        last, self._last = self._last, pkt
        before, self._now = self._now, now
        self.rejected = False
        if last is None:
            return None
        dt = max(0.0, now - before)
        if pkt.lap < last.lap or pkt.car_id != last.car_id:
            self._visit, self._driven, self._away = None, 0.0, 0.0
            return None
        self._away = 0.0 if pkt.on_track else self._away + dt
        if self._away >= AWAY_S:
            self._visit = None
            return None
        if pkt.paused:
            return None
        if dt <= MAX_GAP_S:
            self._driven += max(0.0, pkt.speed_mps) * dt
        if self._visit is None and (_stepped(last, pkt, dt) or _set_rolling(last, pkt, dt)) and self._driven >= MIN_DRIVEN_M \
                and last.lap >= 1:
            self._visit = _Visit(last.lap, now)
        visit = self._visit
        if visit is None:
            return None
        if pkt.lap > last.lap:
            visit.stepped = now
        if now - visit.entry > VISIT_MAX_S and pkt.speed_mps > STAND_MPS:
            return self._end(visit, now)
        return self._fold(visit, last, pkt, now, dt)

    def _end(self, visit, now):
        self._visit = None
        self.rejected = visit.stood and not visit.released
        return self._stop(visit, now) if visit.released else None

    def _fold(self, visit, last, pkt, now, dt):
        if visit.stood and (_stepped(last, pkt, dt) or
                            0.0 <= dt <= JUMP_GAP_S and pkt.speed_mps - last.speed_mps > KICK_MPS + KICK_MPS2 * dt):
            visit.released = True
        if pkt.speed_mps >= ROLL_MPS or dt > JUMP_GAP_S:
            visit.rolled = True
        if pkt.speed_mps <= STAND_MPS and visit.rolled:
            visit.stand += dt
            if visit.stand > visit.longest:
                visit.longest, visit.stood_at = visit.stand, now
        else:
            visit.stand = 0.0
        if pkt.speed_mps <= STAND_MPS and _new_tyres(last.tyre_temp, pkt.tyre_temp):
            visit.tyres = True
        visit.fuel += max(0.0, pkt.fuel_level - last.fuel_level)
        if pkt.loading or pkt.speed_mps <= LANE_EXIT_MPS:
            return None
        return self._end(visit, now)

    @staticmethod
    def _stop(visit, now):
        line = None
        if visit.stepped is not None:
            line = "before" if visit.stepped < visit.stood_at else "after"
        return Stop(visit.lap, visit.entry, now, round(visit.longest, 1), visit.tyres,
                    round(visit.fuel, 1) if visit.fuel > FUEL_RISE_L else 0.0, line)
'''


def _load_copy(name, src):
    """Run a pinned source copy as a module of its own; works in a frozen binary too."""
    mod = types.ModuleType(name)
    exec(compile(src, "<racecast-sender:" + name + ">", "exec"), mod.__dict__)
    return mod


gt7_crypto = _load_copy("gt7_crypto", _SRC_GT7_CRYPTO)
pit_stops = sys.modules.setdefault("pit_stops", _load_copy("pit_stops", _SRC_PIT_STOPS))   # the dash engine imports it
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
    503: "Waiting for the producer to switch driver telemetry on",
}


def _reason(exc):
    """The relay's error text from a refused post, or the HTTP reason."""
    try:
        return json.loads(exc.read().decode("utf-8", "replace"))["error"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return exc.reason or "refused"


CA_BUNDLES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt",
              "/etc/pki/tls/certs/ca-bundle.crt")


def ca_bundle(frozen=None, platform=None, env=None, paths=None, exists=os.path.exists):
    """The system CA bundle a frozen macOS or Linux sender must load, else None: its bundled
    OpenSSL looks at the build machine's paths. Same rule as racecast's _ensure_ssl_certs."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if not frozen or platform.startswith("win") or env.get("SSL_CERT_FILE"):
        return None
    paths = paths or ssl.get_default_verify_paths()
    if any(p and exists(p) for p in (paths.openssl_cafile, paths.openssl_capath)):
        return None
    return next((p for p in CA_BUNDLES if exists(p)), None)


class Connection:
    """One kept-open connection to the relay, called like urllib's urlopen.
    Never follows a redirect: a reply of 300 or more raises HTTPError. After an error
    the next call connects again. A post on a reused connection that the relay closed
    in the meantime goes out once more on a new one; a timeout is never repeated."""

    _CLOSED = (http.client.RemoteDisconnected, BrokenPipeError, ConnectionResetError,
               ConnectionAbortedError, ssl.SSLEOFError)

    def __init__(self):
        self._conn = None
        self._target = None
        self._tls = ssl.create_default_context(cafile=ca_bundle())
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
                    self._conn.request(req.get_method(), path, body=req.data, headers=dict(req.header_items()))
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


_say_sink = None          # the running Tui, which shows the status lines on its message row


class Output:
    """The sender's messages. Each one goes to the Log; the terminal prints the plain lines and,
    when verbose, the details too."""

    def __init__(self, verbose=True, stream=None):
        self.verbose, self._stream = verbose, stream
        self._lines = collections.deque(maxlen=LOG_LINES)
        self._lock = threading.Lock()

    def _keep(self, line):
        with self._lock:
            self._lines.append({"t": time.time(), "text": line})

    def _print(self, line):
        line = time.strftime("%H:%M:%S ") + line
        if _say_sink is None or not _say_sink.message(line):
            print(line, file=self._stream or sys.stdout, flush=True)

    def say(self, line):
        self._keep(line)
        if self.verbose:
            self._print(line)

    def tell(self, line):
        self._keep(line)
        self._print(line)

    def lines(self):
        with self._lock:
            return list(self._lines)


_out = Output()


def _say(line):
    """A detail: in the Log, and in the terminal with --verbose."""
    _out.say(line)


def _tell(line):
    """A plain line for the driver: in the Log and always in the terminal."""
    _out.tell(line)


def _quiet(_line):
    pass


class Uploader:
    """Posts queued packets to the relay at the rate it asks for. Thread-safe."""

    update_how = "download it again from the invite page"   # what installs a newer sender

    def __init__(self, url, key=None, name=None, rate_hz=20.0, opener=None, say=_say,
                 clock=time.monotonic, code=None, tell=_quiet, again="Start the sender again with the new code"):
        if code:
            self.url, self._auth = url, {"X-Driver-Code": code}
        else:
            self.url = url + ("&" if "?" in url else "?") + "sender=" + urllib.parse.quote(name)
            self._auth = {"X-Probe-Key": key}
        self.rate_hz = rate_hz
        self._open = opener or Connection()
        self._say, self._tell = say, tell
        self._again = again                      # what the driver does once the relay ends the code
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
        self.last_ok = None                      # clock of the last accepted post
        self.problem = None                      # the current upload problem in plain words
        self.ended = None                        # why the relay dropped this code for good
        self.refused = False                     # the ingest's last answer refused the code (403 or 410)
        self._sending = False

    @property
    def code(self):
        """The driver code this uploader sends with, None for a probe run."""
        return self._auth.get("X-Driver-Code")

    def use_code(self, code):
        """Send with this code from the next post on: the same driver's registration for another segment."""
        with self._lock:
            self._auth = {"X-Driver-Code": code}
            self.refused = False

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
                if last is not None:
                    self._remove_through(last)
                self.stats["rejected"] += len(batch)
                return self._failed("the relay refused a batch (400)", wait=1.0 / self.rate_hz,
                                    plain="the broadcast refused some data")
            if exc.code in (403, 410):
                self.refused = True
            if exc.code == 410:              # this code never works again
                self.ended = _reason(exc)
                self._failed(f"the relay answered 410 ({self.ended}). {self._again}", repeat=True)
                self._tell("Stopped by the broadcast: " + self.ended)
                return None
            if exc.code == 423:              # the relay takes nothing before the approval
                self.refused = False
                self._settle(delivered=True)
                if last is not None:
                    self._remove_through(last)
                if not self._waiting:
                    self._waiting = True
                    self._say("%s. Trying again every %.0f s" % (_reason(exc), PENDING_WAIT_S))
                    self._tell("Waiting for Race Control to approve you")
                return PENDING_WAIT_S
            if exc.code in REFUSED:
                return self._failed(f"the relay answered {exc.code} ({_reason(exc)}). "
                                    + REFUSED[exc.code], wait=REFUSED_WAIT_S, repeat=True,
                                    plain="the broadcast refused it. " + REFUSED[exc.code])
            return self._failed(f"the relay answered {exc.code}", plain="the broadcast answered with an error")
        except (OSError, ValueError, http.client.HTTPException) as exc:
            return self._failed(f"cannot reach the relay ({exc})",
                                plain="cannot reach the broadcast. Check this device's internet connection")
        self.latencies.append(time.perf_counter() - started)
        self._last_post = self.last_ok = self._clock()
        self._settle(delivered=True)
        if last is not None:
            self._remove_through(last)
        self._failures = 0
        self.refused = False
        with self._lock:
            self.stats["posted"] += 1
        if self._waiting:
            self._waiting = False
            self._say("approved: sending telemetry")
            self._tell("Approved by Race Control")
        if self._failing_since is not None:
            self._say("upload works again after %.0f s" % (self._clock() - self._failing_since))
            self._failing_since, self.problem = None, None
            self._tell("Upload works again")
        if batch and not self._sending:
            self._sending = True
            self._tell("Sending your telemetry to the broadcast")
        newest = reply.get("sender") if isinstance(reply, dict) else None
        if type(newest) is int and newest > PROTOCOL and not getattr(self, "_outdated", False):
            self._outdated = True
            self._say("the broadcast ships sender protocol %d, this is %d" % (newest, PROTOCOL))
            self._tell("A newer racecast-sender is out: " + self.update_how)
        rate = reply.get("rate_hz") if isinstance(reply, dict) else None
        if isinstance(rate, (int, float)) and 1 <= rate <= 60:
            self.rate_hz = float(rate)
        return 1.0 / self.rate_hz

    def _request(self, packets):
        stats = dict(self.stats, **self.extra_stats(), **self._latency_stats())
        with self._lock:
            auth = dict(self._auth)
        return urllib.request.Request(self.url, data=encode_batch(packets), method="POST", headers={
            "Content-Type": "application/octet-stream", "User-Agent": USER_AGENT,
            "X-Sender-Stats": json.dumps(stats), **auth})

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

    def _failed(self, why, wait=None, repeat=False, plain=None):
        self._settle(delivered=False)
        self.stats["post_failed"] += 1
        self._failures += 1
        if self._failing_since is None or repeat:
            self._failing_since = self._failing_since or self._clock()
            self._say("upload interrupted: " + why + ("" if repeat else ". Retrying"))
            if plain is not None and plain != self.problem:
                self.problem = plain
                self._tell("Upload problem: " + plain)
        return wait if wait is not None else min(5.0, 0.5 * 2 ** min(self._failures, 4))

    def view(self):
        """The upload heartbeat for the dashboard's status bar."""
        now = self._clock()
        return {"last_ok_s": None if self.last_ok is None else round(now - self.last_ok, 1),
                "failing_s": None if self._failing_since is None else round(now - self._failing_since, 1),
                "queued": self.queued()}

    def run(self, stop):
        while not stop.is_set():
            try:
                wait = self.post_once()
            except Exception as exc:  # noqa: BLE001  a bug in one post must not end the uploads
                wait = self._failed("unexpected error (%r)" % exc)
            if wait is None:
                stop.set()                   # the relay dropped this code for good
                return
            stop.wait(wait)


class NullUploader:
    """Takes the packets of a practice run: nothing is uploaded."""

    uploads = False

    def __init__(self):
        self.stats = dict.fromkeys(("posted", "dropped", "post_failed", "rejected"), 0)
        self.extra_stats = lambda: {}

    def put(self, packet):
        pass

    def queued(self):
        return 0

    def view(self):
        return {"last_ok_s": None, "failing_s": None, "queued": 0}


def status_url(ingest_url):
    """The relay's status route next to a driver ingest URL, or None for any other URL."""
    parts = urllib.parse.urlsplit(ingest_url)
    if not parts.path.endswith("/console/drive/ingest"):
        return None
    return urllib.parse.urlunsplit(parts._replace(path=parts.path[:-len("ingest")] + "status", query=""))


def signup_url(ingest_url):
    """The relay's sign-up route for another stint or segment next to a driver ingest URL."""
    status = status_url(ingest_url)
    return None if status is None else status[:-len("status")] + "reregister"


def event_problem(url, code):
    """None for an ingest link and a driver code to join with, else what is wrong in one sentence."""
    try:
        parts = urllib.parse.urlsplit(url)
        ingest = status_url(url)
    except (TypeError, ValueError, AttributeError):
        parts = ingest = None
    try:
        port = parts.port if parts is not None else None
    except ValueError:
        parts = None
    if (ingest is None or parts is None or parts.scheme not in ("http", "https") or not parts.hostname
            or "@" in parts.netloc or not (port is None or 1 <= port <= 65535)
            or not url.isascii() or not url.isprintable() or " " in url):
        return "The link in the command is not the event's link: copy the whole command from the invite page again"
    if not isinstance(code, str) or len(code) > MAX_CODE or not DRIVER_CODE.match(code):
        return "The code in the command is not complete: copy the whole command from the invite page again"
    return None


def parse_join(text):
    """(url, code) from the sender command the invite page shows; ValueError with one plain sentence."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    found = {"--url": [], "--code": []}
    for i, token in enumerate(tokens):
        for flag in found:
            if token == flag and i + 1 < len(tokens):
                found[flag].append(tokens[i + 1])
            elif token.startswith(flag + "="):
                found[flag].append(token[len(flag) + 1:])
    if len(found["--url"]) > 1 or len(found["--code"]) > 1:
        raise ValueError("Paste one command from the invite page: this text holds more than one link or code")
    url, code = ((found[f] or [""])[0].strip("\"'\u201c\u201d\u2018\u2019") for f in ("--url", "--code"))
    if not url or not code:
        raise ValueError("Paste the whole command from the invite page: it holds --url and --code")
    problem = event_problem(url, code)
    if problem:
        raise ValueError(problem)
    return url, code


def names_console(text):
    """True when a pasted command passes --console, which a join does not take over."""
    return any(t == "--console" or t.startswith("--console=") for t in text.split())


def event_expired(event, now):
    """True for a saved event older than EVENT_MAX_AGE_S, without its time, or from the future."""
    at = event.get("saved_at")
    return at is None or not -3600 <= now - at <= EVENT_MAX_AGE_S


class RaceControlPoll:
    """Where the driver's registration stands at Race Control, read from the relay as the invite
    page reads it: one of RC_STATES, or unknown while no answer says."""

    def __init__(self, url, code, uploader, opener=None, clock=time.monotonic):
        self.url, self._code, self._up = url, code, uploader
        self._open = opener or Connection()
        self._clock = clock
        self._lock = threading.Lock()
        self._state, self._entry, self._since = "unknown", "", clock()
        self._segment, self._segments = None, []
        self.release = None       # the relay's racecast release, from its answers
        self.status = None        # the HTTP status of the last answer, 0 without one

    def use_code(self, code):
        """Ask about this code from now on: the same driver's registration for another segment."""
        with self._lock:
            self._code, self._state, self._since = code, "unknown", self._clock()
            self._segment = None

    def record(self, status, body):
        """Take one answer: the HTTP status and the JSON body, or None without one."""
        state, self.status = "unknown", status
        if status == 200 and isinstance(body, dict) and body.get("state") in RC_STATES:
            state = body["state"]
        elif status == 403 and getattr(self._up, "refused", False):
            state = "dropped"        # else a 403 is an older relay asking for the invite link
        entry = body.get("entry") if isinstance(body, dict) and isinstance(body.get("entry"), str) else None
        with self._lock:
            if state != self._state:
                self._state, self._since = state, self._clock()
            if entry is not None:
                self._entry = entry
            if status == 200 and isinstance(body, dict):
                if isinstance(body.get("release"), str):
                    self.release = body["release"]
                segment = body.get("segment")
                self._segment = segment if isinstance(segment, str) else None
                listed = body.get("segments")
                self._segments = [x for x in listed if isinstance(x, str)][:64] if isinstance(listed, list) else []

    def signup_view(self):
        """{segment, segments} of the registration this poll asks about."""
        with self._lock:
            return {"segment": self._segment, "segments": list(self._segments)}

    def poll_once(self):
        with self._lock:
            code = self._code
        req = urllib.request.Request(self.url, headers={"User-Agent": USER_AGENT, "X-Driver-Code": code})
        try:
            with self._open(req, timeout=5) as resp:
                answer = (200, json.loads(resp.read().decode("utf-8")))
        except urllib.error.HTTPError as exc:
            answer = (exc.code, None)
        except (OSError, ValueError, http.client.HTTPException):
            answer = (0, None)
        with self._lock:
            if code != self._code:
                return        # asked about the code before a switch
        self.record(*answer)

    def run(self, stop):
        while not stop.is_set():
            self.poll_once()
            stop.wait(RC_POLL_S)

    def view(self):
        with self._lock:
            return {"state": self._state, "entry": self._entry, "since_s": int(self._clock() - self._since)}


class EventSwitch:
    """The uploader of a run started for practice: a NullUploader until the driver joins an event
    from the dashboard, then that event's Uploader with its poster and Race Control poll. The Sender,
    the DashboardFeed and the Dashboard hold this one object; `put` reads one reference, no lock."""

    def __init__(self, say=_say, tell=_tell, uploader=Uploader, poll=RaceControlPoll, on_end=None):
        self._say, self._tell = say, tell
        self._make_up, self._make_poll = uploader, poll
        self.on_end = on_end                 # called once an event the broadcast ended is left
        self.update_how = None               # what installs a newer sender, for each joined event
        self._lock = threading.Lock()
        self._target = NullUploader()
        self._extra = lambda: {}
        self.poll, self._stop, self._host, self._ended, self._poster = None, None, None, None, None

    def put(self, packet):
        self._target.put(packet)

    def queued(self):
        return self._target.queued()

    def view(self):
        return self._target.view()

    @property
    def stats(self):
        return self._target.stats

    @property
    def uploads(self):
        return getattr(self._target, "uploads", True)

    @property
    def extra_stats(self):
        return self._extra

    @extra_stats.setter
    def extra_stats(self, fn):
        self._extra = self._target.extra_stats = fn

    def event_view(self):
        """The joined event for the settings page: never the code."""
        with self._lock:
            return {"joined": self._stop is not None, "host": self._host, "ended": self._ended}

    def current(self):
        """(url, code, poll) of the joined event, None in practice."""
        with self._lock:
            if self._stop is None:
                return None
            return self._target.url, self._target.code, self.poll

    def use_code(self, code):
        """Send and ask Race Control with this code of the same event from now on."""
        with self._lock:
            if self._stop is not None:
                self._target.use_code(code)
                self.poll.use_code(code)

    def join(self, url, code):
        """Send to this event from now on, in place of practice or an event joined before."""
        up = self._make_up(url, code=code, say=self._say, tell=self._tell,
                           again="Paste the new command from the invite page in Settings")
        up.extra_stats = self._extra
        if self.update_how:
            up.update_how = self.update_how
        poll = self._make_poll(status_url(url), code, up)
        stop, host = threading.Event(), urllib.parse.urlsplit(url).netloc
        poster = threading.Thread(target=self._post, args=(up, stop), name="event-upload", daemon=True)
        with self._lock:
            if self._stop is not None:
                self._stop.set()
            self._target, self.poll, self._stop, self._host, self._ended = up, poll, stop, host, None
            self._poster = poster
        poster.start()
        threading.Thread(target=self._watch, args=(poll, stop), name="event-race-control", daemon=True).start()
        self._say("sending to %s" % url)
        self._tell("joined the event at %s" % host)

    def _practice(self):
        if self._stop is not None:
            self._stop.set()
        self._target, self.poll, self._stop, self._host = NullUploader(), None, None, None
        self._target.extra_stats = self._extra

    def leave(self):
        with self._lock:
            joined = self._stop is not None
            self._practice()
            self._ended = None
        if joined:
            self._tell("left the event: practice, nothing goes to the broadcast")

    def close(self):
        with self._lock:
            if self._stop is not None:
                self._stop.set()

    def flush(self, wait=10.0):
        """Stop the joined event's poster and post what is still queued, as a command-line run does
        at its stop; False while that poster does not end."""
        with self._lock:
            stop, poster, up = self._stop, self._poster, self._target
        if stop is None:
            return True
        stop.set()
        return flush(up, poster, wait)

    def _post(self, up, stop):
        up.run(stop)
        if up.ended:
            self._end(stop, up.ended)

    def _watch(self, poll, stop):
        while not stop.is_set():
            poll.poll_once()
            state = poll.view()["state"]
            if state in RC_ENDED:
                self._end(stop, RC_ENDED[state])
                return
            stop.wait(RC_POLL_S)

    def _end(self, stop, reason):
        """The broadcast ended the event `stop` belongs to: back to practice, unless it was replaced."""
        with self._lock:
            if stop is not self._stop:
                return
            self._practice()
            self._ended = reason
        self._tell("Nothing goes to the broadcast any more: %s. Get a new command on the invite page and "
                   "paste it in Settings to join again" % reason)
        if self.on_end is not None:
            self.on_end()


class SignupError(Exception):
    """The relay refused a sign-up for another segment; the message is the relay's own words."""


def request_signup(url, code, segment, opener=None):
    """Ask the relay to register this code's driver for `segment`: the new code, which waits
    for Race Control. SignupError with the relay's reason when it refuses."""
    open_ = opener or Connection()
    req = urllib.request.Request(signup_url(url), data=json.dumps({"segment": segment}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "X-Driver-Code": code})
    try:
        with open_(req, timeout=SIGNUP_TIMEOUT_S) as resp:
            body = json.loads(resp.read(65536).decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SignupError(_reason(exc)) from None
    except (OSError, ValueError, http.client.HTTPException):
        raise SignupError("the broadcast did not answer: try again") from None
    new = body.get("code") if isinstance(body, dict) else None
    if event_problem(url, new):
        raise SignupError("the broadcast sent no valid code: try again")
    return new


class _NotSending:
    """The uploader a sign-up's poll reads: a 403 for a code not yet in use means the relay dropped it."""
    refused = True


class SegmentSignup:
    """One sign-up of the same driver for another stint or segment: asks Race Control about the
    new code until it is approved, rejected or dropped. The driver switches to it by hand."""

    WAITING = ("pending", "unknown")
    APPROVED = ("approved", "receiving", "quiet")

    def __init__(self, url, code, segment, poll=None):
        self.segment, self.code = segment, code
        self._poll = poll or RaceControlPoll(status_url(url), code, _NotSending())
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._state = "pending"

    def start(self):
        threading.Thread(target=self.run, name="segment-signup", daemon=True).start()

    def cancel(self):
        self._stop.set()

    def run(self):
        while not self._stop.is_set():
            if self.step():
                return
            self._stop.wait(RC_POLL_S)

    def step(self):
        """One look at Race Control's answer; True once it is settled."""
        self._poll.poll_once()
        state = self._poll.view()["state"]
        if state in self.WAITING:
            return False
        with self._lock:
            self._state = ("approved" if state in self.APPROVED
                           else "rejected" if state == "rejected" else "ended")
        return True

    @property
    def approved(self):
        with self._lock:
            return self._state == "approved"

    def view(self):
        with self._lock:
            return {"segment": self.segment, "state": self._state}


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
        self._updated = threading.Condition(self._lock)
        self._seq = 0
        self._engine = gt7_dash_engine.DashEngine()
        self._fed_at = None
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
                        self._fed_at = now
                        self._seq += 1
                        self._updated.notify_all()
            except Exception:  # noqa: BLE001  # one odd packet never ends the dashboard
                pass

    def snapshot(self):
        """The engine's numbers, or None before the first packet and once none came for QUIET_S."""
        with self._lock:
            return self._snapshot()

    def _snapshot(self):
        if self._fed_at is None or self._clock() - self._fed_at >= QUIET_S:
            return None
        return self._engine.snapshot()

    def reference(self):
        """The engine's reference lap as (lap_s, dists, times), or None."""
        with self._lock:
            return self._engine.reference()

    def adopt_reference(self, lap_s, dists, times):
        with self._lock:
            return self._engine.adopt_reference(lap_s, dists, times)

    def wait_newer(self, seq, timeout):
        """(update number, snapshot) once an update newer than `seq` came, or after `timeout`."""
        with self._updated:
            self._updated.wait_for(lambda: self._seq != seq, timeout)
            return self._seq, self._snapshot()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(0.5)
            self._wake.clear()
            self.drain()

    def start(self):
        self._thread = threading.Thread(target=self._run, name="dashboard", daemon=True)
        self._thread.start()
        sync = ReferenceSync(self, lambda: reference_target(self._up))
        threading.Thread(target=sync.run, args=(self._stop,), name="reference-lap", daemon=True).start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(1.0)


def reference_target(up):
    """(ingest URL, code) of the event the uploader sends to, None in practice or a probe run."""
    current = getattr(up, "current", None)
    if current is not None:
        joined = current()
        return (joined[0], joined[1]) if joined and joined[1] else None
    code = getattr(up, "code", None)
    return (up.url, code) if code else None


def reference_url(ingest_url):
    status = status_url(ingest_url)
    return None if status is None else status[:-len("status")] + "reference"


def _reference_lap(ref):
    """(lap_s, dists, times) of a reference lap from the relay, None for anything else."""
    if not isinstance(ref, dict):
        return None
    lap_s, dists, times = ref.get("lap_s"), ref.get("d"), ref.get("t")
    if type(lap_s) not in (int, float) or not 0 < lap_s < 3600:
        return None
    if not isinstance(dists, list) or not isinstance(times, list) or not 2 <= len(dists) == len(times):
        return None
    for values in (dists, times):
        if any(type(v) not in (int, float) or not 0 <= v < 1e7 for v in values) \
                or any(values[i + 1] < values[i] for i in range(len(values) - 1)):
            return None
    return float(lap_s), [float(v) for v in dists], [float(v) for v in times]


def _thinned(values, step):
    return [round(v, 3) for v in values[::step]] + ([round(values[-1], 3)] if (len(values) - 1) % step else [])


class ReferenceSync:
    """The dashboard's reference lap for the delta, kept at the relay (#1612): a new lap goes up,
    and a device that has none takes the driver's lap once, so a switched device shows the delta
    from its first lap at the line."""

    def __init__(self, feed, where, opener=None):
        self._feed, self._where = feed, where
        self._open = opener or Connection()
        self._sent, self._asked = None, None

    def _call(self, url, code, body=None):
        """(HTTP status, JSON answer), or (0, None) without one."""
        headers = {"User-Agent": USER_AGENT, "X-Driver-Code": code}
        if body is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
        try:
            with self._open(req, timeout=5) as resp:
                return 200, json.loads(resp.read(REF_READ_MAX).decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            return exc.code, None
        except (OSError, ValueError, http.client.HTTPException):
            return 0, None

    def step(self):
        where = self._where()
        url = reference_url(where[0]) if where else None
        if url is None:
            return
        code, ref = where[1], self._feed.reference()
        if ref is None:
            if self._asked == code:
                return
            status, answer = self._call(url, code)
            if status != 200 or not isinstance(answer, dict):
                return
            self._asked = code
            got = _reference_lap(answer.get("ref"))
            if got is not None and self._feed.adopt_reference(*got):
                self._sent = self._feed.reference()
            return
        if ref is self._sent:
            return
        lap_s, dists, times = ref
        step = -(-len(dists) // (REF_MAX_POINTS - 1))
        body = json.dumps({"lap_s": lap_s, "d": _thinned(dists, step), "t": _thinned(times, step)})
        if self._call(url, code, body.encode("utf-8"))[0] in (200, 400):
            self._sent = ref          # a lap the relay refused is not sent again

    def run(self, stop):
        while not stop.wait(REF_SYNC_S):
            try:
                self.step()
            except Exception:  # noqa: BLE001  the delta's helper never ends the sender
                pass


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


def settings_path(platform=None, env=None, home=None):
    """The settings file in this user's config directory, or the one SETTINGS_ENV names."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    home = os.path.expanduser("~") if home is None else home
    if env.get(SETTINGS_ENV):
        return env[SETTINGS_ENV]
    if platform == "win32":
        return (env.get("APPDATA") or home + "\\AppData\\Roaming") + "\\racecast\\" + SETTINGS_FILE
    if platform == "darwin":
        return home + "/Library/Application Support/racecast/" + SETTINGS_FILE
    return (env.get("XDG_CONFIG_HOME") or home + "/.config") + "/racecast/" + SETTINGS_FILE


def load_settings(path):
    """The saved settings that are valid, {} without a file; a broken file is named and ignored."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict):
            raise ValueError("not a JSON object")
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        _say("settings file %s not read: %s" % (path, exc))
        _tell("Saved settings could not be read, so the sender starts with its defaults")
        return {}
    saved = {}
    if doc.get("speed_unit") in SPEED_UNITS:
        saved["speed_unit"] = doc["speed_unit"]
    if doc.get("temp_unit") in TEMP_UNITS:
        saved["temp_unit"] = doc["temp_unit"]
    if isinstance(doc.get("lan"), bool):
        saved["lan"] = doc["lan"]
    if isinstance(doc.get("forward"), list):
        saved["forward"] = [v for v in doc["forward"] if isinstance(v, str)][:MAX_FORWARD]
    event = doc.get("event")
    if isinstance(event, dict) and event_problem(event.get("url"), event.get("code")) is None:
        saved["event"] = {"url": event["url"], "code": event["code"]}
        at = event.get("saved_at")
        if isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at):
            saved["event"]["saved_at"] = at
    elif event is not None:
        _say("saved event in %s skipped: not a link and a code to join with" % path)
    return saved


def forget_event(path, saved):
    """Remove the joined event from `saved` and the settings file, so the next start is practice."""
    saved.pop("event", None)
    try:
        save_settings(path, saved)
    except (OSError, TypeError) as exc:
        _say("settings not saved to %s: %s" % (path, exc))


def save_settings(path, settings):
    """Write the settings owner-only, since a joined event holds the driver's code."""
    if os.path.dirname(path):
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    part = path + ".part"
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.chmod(part, 0o600)   # a part file left from before keeps its old mode otherwise
    except OSError:
        pass  # a file system without modes keeps what it has
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump({k: settings[k] for k in SETTING_KEYS if k in settings}, fh)
    os.replace(part, path)


def run_file(port, path=None):
    """The owner-only file in which the sender serving its dashboard on `port` keeps its run secret."""
    return os.path.join(os.path.dirname(path or settings_path()), RUN_FILE % port)


def write_run_file(port, secret, path=None):
    """Keep `secret` owner-only for another start of this user; False when it cannot be written."""
    target = run_file(port, path)
    try:
        if os.path.dirname(target):
            os.makedirs(os.path.dirname(target), mode=0o700, exist_ok=True)
        part = "%s.%s.part" % (target, secrets.token_hex(8))
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"port": port, "secret": secret}, fh)
        os.replace(part, target)
        return True
    except OSError as exc:
        _say("run file not written to %s: %s" % (target, exc))
        return False


def owner_only(st):
    """True for a file this user owns that no one else may read or write; always on a system without
    POSIX owners, where the per-user config directory guards it."""
    if not hasattr(os, "getuid"):
        return True
    return st.st_uid == os.getuid() and not st.st_mode & 0o077


def read_run_secret(port, path=None):
    """The run secret of this user's sender on `port`, or None; on POSIX only from a file this
    user owns that no one else may read or write."""
    try:
        with open(run_file(port, path), encoding="utf-8") as fh:
            if not owner_only(os.fstat(fh.fileno())):
                return None
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("port") != port or not isinstance(doc.get("secret"), str):
        return None
    return doc["secret"]


def remove_run_file(port, secret, path=None):
    """Remove the run file when it still holds this run's `secret`."""
    if read_run_secret(port, path) == secret:
        try:
            os.remove(run_file(port, path))
        except OSError:
            pass  # gone already


def run_proof(secret, nonce):
    return hmac.new(secret.encode("utf-8"), nonce.encode("utf-8"), "sha256").hexdigest()


def _on_ios(platform=None, machine=None):
    platform = sys.platform if platform is None else platform
    if machine is None:
        machine = os.uname().machine if hasattr(os, "uname") else ""
    return platform == "ios" or machine.startswith(("iPhone", "iPad"))


def stop_keys(platform=None, machine=None, page=True):
    """What stops the sender on this device. On an iPhone a-Shell's Ctrl+C may give the prompt back
    while the sender runs on, so the dashboard's button does it; without the page only Ctrl+C is left."""
    if not _on_ios(platform, machine):
        return "press Ctrl+C"
    return "tap Stop sender in the dashboard's Settings" if page else "tap ^ in the bar above the keyboard, then c,"


def fresh_start(platform=None, machine=None):
    """The one step that frees this device from a sender that no longer answers."""
    if _on_ios(platform, machine):
        return "Close a-Shell in the app switcher, open it again and start the sender"
    return "Close the window where the other sender runs, then start this one again"


def browser_launch(url, platform=None, env=None, which=shutil.which, machine=None):
    """How this device opens url: ("termux", argv), ("ashell", argv), ("webbrowser", None), or None
    where it has no browser or a text browser would take the terminal. An iPhone opens a-Shell's
    own browser, because Safari in front would pause the sender."""
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    if _on_ios(platform, machine):
        return ("ashell", ["internalbrowser", url])
    if "com.termux" in env.get("PREFIX", ""):
        tool = which("termux-open-url")
        return ("termux", [tool, url]) if tool else None
    if platform in ("win32", "darwin") or env.get("DISPLAY") or env.get("WAYLAND_DISPLAY"):
        return ("webbrowser", None)
    return None


def _open_url(url, how=None, system=os.system, wait=False):
    """Open the dashboard in this device's browser, off the main thread; a failure is a Log line."""
    how = how or browser_launch(url)
    if how is None:
        return

    def go():
        try:
            if how[0] == "ashell":
                # a-Shell runs its own commands through os.system, in this process.
                if system(" ".join(shlex.quote(a) for a in how[1])) != 0:
                    _say("a-Shell's browser did not open: --tui shows the dashboard in this terminal")
            elif how[0] == "termux":
                subprocess.Popen(how[1], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
            elif not webbrowser.open(url):
                _say("no browser opened the dashboard")
        except Exception as exc:  # noqa: BLE001  # the sender runs on without a browser
            _say("the browser did not open: %s" % exc)
    if wait:
        go()
        return
    threading.Thread(target=go, name="browser", daemon=True).start()


def reopen_on_return(url, stdin, opener):
    """Open the dashboard again for each line typed in the terminal: a-Shell's back button
    closes its browser, and the running sender holds the prompt."""
    while stdin.readline():
        opener(url)


def start_reopen(url, stop, stdin=None, opener=None, tell=None, every=REOPEN_HINT_S):
    """Reopen the dashboard on Return, and repeat how until `stop`."""
    stdin = sys.stdin if stdin is None else stdin
    tell = tell or _tell
    def open_page(u):
        _open_url(u, wait=True)
    tell(REOPEN_HINT)
    threading.Thread(target=reopen_on_return, args=(url, stdin, opener or open_page), name="reopen",
                     daemon=True).start()

    def hint():
        while not stop.wait(every):
            tell(REOPEN_HINT)
    threading.Thread(target=hint, name="reopen-hint", daemon=True).start()


def run_event(up, poll):
    """(url, code, poll) of the event a run sends to with a driver code, else None."""
    if isinstance(up, EventSwitch):
        return up.current()
    code = getattr(up, "code", None)
    return (up.url, code, poll) if code and poll is not None else None


def release_key(version):
    """(X, Y, Z, 1) for release X.Y.Z, (X, Y, Z, 0) for a preview of it, None for anything else."""
    if not isinstance(version, str):
        return None
    bare = version.strip()
    bare = bare[1:] if bare.startswith("v") else bare
    m = RELEASE_FORM.match(bare)
    if m is None:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if m.group(4) else 1)


def update_target(current, joined, relay, latest):
    """The release to offer, or None. Joined to an event the event's relay sets it, else the
    latest GitHub release; only a release, never a preview, and only one newer than `current`."""
    have = release_key(current)
    want = relay if joined else latest
    key = release_key(want)
    if have is None or key is None or key[3] != 1 or key <= have:
        return None
    return "%d.%d.%d" % key[:3]


def update_asset(frozen=None, platform=None):
    """The release file that replaces this sender, or None where no release ships one."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    platform = sys.platform if platform is None else platform
    if not frozen:
        return SCRIPT_ASSET
    if platform.startswith("win"):
        return "racecast-sender-windows.exe"
    return "racecast-sender-macos" if platform == "darwin" else None


def update_path(frozen=None):
    """The file an update replaces: the program, or this script."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    return os.path.abspath(sys.executable if frozen else __file__)


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != "https":
            raise urllib.error.URLError("the update refuses a redirect off HTTPS")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def update_opener():
    """urlopen for GitHub: HTTPS only, the system CAs a frozen sender needs."""
    tls = ssl.create_default_context(cafile=ca_bundle())
    return urllib.request.build_opener(_HttpsOnly(), urllib.request.HTTPSHandler(context=tls)).open


def _github_json(opener, path, url=None, limit=1 << 20):
    req = urllib.request.Request(url or UPDATE_API + path, headers={"User-Agent": USER_AGENT,
                                                                     "Accept": "application/vnd.github+json"})
    with opener(req, timeout=15) as resp:
        return json.loads(resp.read(limit).decode("utf-8"))


class UpdateError(Exception):
    pass


def _why(exc):
    """One line for a failed update request."""
    if isinstance(exc, urllib.error.HTTPError):
        return "HTTP %d" % exc.code
    if isinstance(exc, urllib.error.URLError):
        return str(exc.reason)
    return str(exc) or type(exc).__name__


def _release_asset(release, name):
    """(url, sha256 hex, size) of the named asset of a GitHub release; UpdateError without a digest."""
    assets = release.get("assets") if isinstance(release, dict) else None
    for asset in assets if isinstance(assets, list) else []:
        if not isinstance(asset, dict) or asset.get("name") != name:
            continue
        url, digest, size = asset.get("browser_download_url"), str(asset.get("digest") or ""), asset.get("size")
        hexpart = digest[7:].lower() if digest.lower().startswith("sha256:") else ""
        if (not isinstance(url, str) or not url.startswith("https://") or len(hexpart) != 64
                or any(c not in "0123456789abcdef" for c in hexpart)):
            raise UpdateError("the release names no checksum for %s" % name)
        if type(size) is not int or not 0 < size <= UPDATE_MAX_BYTES:
            raise UpdateError("the release's %s has no usable size" % name)
        return url, hexpart, size
    raise UpdateError("the release has no %s yet" % name)


def _download(opener, url, dst, want, size):
    """Write `url` to `dst` and check it against the SHA-256 `want` and the byte `size`."""
    digest, got = hashlib.sha256(), 0
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with opener(req, timeout=120) as resp, open(dst, "wb") as fh:
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            got += len(chunk)
            if got > size:
                raise UpdateError("the download is larger than the release says")
            digest.update(chunk)
            fh.write(chunk)
    if got != size or not hmac.compare_digest(digest.hexdigest(), want):
        raise UpdateError("the download does not match the release's checksum")


def swap_in(new, target, platform=None, frozen=None):
    """Put the file `new` in place of the running `target`. Windows renames a running program
    aside, since it cannot be overwritten; old_copy() names it, removed at the next start."""
    platform = sys.platform if platform is None else platform
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if platform.startswith("win") and frozen:
        old = old_copy(target)
        if os.path.exists(old):
            os.remove(old)
        os.rename(target, old)
        try:
            os.replace(new, target)
        except OSError:
            os.rename(old, target)
            raise
        return
    os.chmod(new, os.stat(target).st_mode & 0o777)
    os.replace(new, target)


def old_copy(target):
    return os.path.join(os.path.dirname(target), "racecast-sender-old.exe")


def remove_old_copy(target=None, platform=None):
    """Remove the program an update on Windows renamed aside."""
    platform = sys.platform if platform is None else platform
    if platform.startswith("win") and getattr(sys, "frozen", False):
        try:
            os.remove(old_copy(target or update_path()))
        except OSError:
            pass  # none there, or still held for a moment


def install_update(version, opener, target, asset):
    """Download release `version`'s `asset` from GitHub, check it and put it in place of `target`."""
    release = _github_json(opener, "tags/v" + version)
    if not isinstance(release, dict) or release.get("tag_name") != "v" + version:
        raise UpdateError("GitHub has no release v%s" % version)
    url, want, size = _release_asset(release, asset)
    folder = os.path.dirname(target)
    tmp = os.path.join(folder, ".racecast-sender-update-%s" % secrets.token_hex(4))
    try:
        _download(opener, url, tmp, want, size)
        if asset == SCRIPT_ASSET:
            with open(tmp, encoding="utf-8") as fh:
                text = fh.read()
            if '\nRELEASE = "%s"\n' % version not in text:
                raise UpdateError("the downloaded script names another release")
            compile(text, SCRIPT_ASSET, "exec")
        swap_in(tmp, target)
    except (OSError, ValueError, SyntaxError, UnicodeDecodeError) as exc:
        raise UpdateError("the update could not be installed: %s" % _why(exc)) from None
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def preview_rows(releases, asset):
    """The pre-releases that carry `asset`, newest first as GitHub lists them: [{tag, title, published}]."""
    rows = []
    for rel in releases if isinstance(releases, list) else []:
        if not isinstance(rel, dict) or rel.get("prerelease") is not True:
            continue
        tag = rel.get("tag_name")
        assets = rel.get("assets") if isinstance(rel.get("assets"), list) else []
        if not isinstance(tag, str) or not PREVIEW_TAG.match(tag) or not any(
                isinstance(a, dict) and a.get("name") == asset for a in assets):
            continue
        rows.append({"tag": tag, "title": str(rel.get("name") or tag)[:120],
                     "published": str(rel.get("published_at") or "")[:40]})
    return rows


def install_preview(tag, opener, target, asset):
    """Install pre-release `tag`'s `asset` from GitHub in place of `target`; returns what now runs."""
    if not isinstance(tag, str) or not PREVIEW_TAG.match(tag):
        raise UpdateError("%r is no preview build" % (tag,))
    release = _github_json(opener, "tags/" + tag)
    if not isinstance(release, dict) or release.get("tag_name") != tag or release.get("prerelease") is not True:
        raise UpdateError("GitHub has no preview build %s" % tag)
    url, want, size = _release_asset(release, asset)
    shown = str(release.get("name") or tag)[:120]
    tmp = os.path.join(os.path.dirname(target), ".racecast-sender-update-%s" % secrets.token_hex(4))
    try:
        _download(opener, url, tmp, want, size)
        if asset == SCRIPT_ASSET:
            with open(tmp, encoding="utf-8") as fh:
                text = fh.read()
            found = re.findall(r'\nRELEASE = "([^"\n]*)"\n', text)
            key = release_key(found[0]) if len(found) == 1 else None
            if key is None or key[3] != 0:
                raise UpdateError("the downloaded script is no preview build")
            compile(text, SCRIPT_ASSET, "exec")
            shown = found[0]
        swap_in(tmp, target)
    except (OSError, ValueError, SyntaxError, UnicodeDecodeError) as exc:
        raise UpdateError("the update could not be installed: %s" % _why(exc)) from None
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return shown


def shown_version(version):
    """A release or preview number as v2.0.0, a preview title as it is."""
    return "v" + version if release_key(version) is not None else version


class UpdateCheck:
    """Whether a newer sender is out, and its installation on request.

    `event()` returns (joined, the joined event's relay release or None)."""

    def __init__(self, event=None, opener=None, enabled=True, current=None, asset=None, target=None,
                 clock=time.monotonic, tell=None):
        self.current = RELEASE if current is None else current
        self._event = event or (lambda: (False, None))
        self._open = opener
        self._asset = update_asset() if asset is None else asset
        self._target = target
        self._clock = clock
        self._tell = tell or _tell
        self.enabled = bool(enabled and release_key(self.current) and self._asset)
        self._lock = threading.Lock()
        self._latest, self._checked_at, self._failed, self._due = None, None, None, 0.0
        self._state, self._note, self._told = "idle", "", None
        self._previews, self._previews_at = None, None
        self.installed = None

    def _opener(self):
        if self._open is None:
            self._open = update_opener()
        return self._open

    def check_once(self):
        """Ask GitHub for the latest release; a failure keeps the last answer."""
        try:
            tag = _github_json(self._opener(), "latest").get("tag_name")
        except (OSError, ValueError, AttributeError, http.client.HTTPException) as exc:
            with self._lock:
                self._failed = _why(exc)
            return
        with self._lock:
            self._latest = tag if isinstance(tag, str) else None
            self._checked_at, self._failed = self._clock(), None

    def available(self):
        joined, relay = self._event()
        with self._lock:
            latest = self._latest
        return update_target(self.current, joined, relay, latest), joined

    def view(self):
        target, joined = self.available() if self.enabled else (None, False)
        with self._lock:
            return {"current": self.current, "enabled": self.enabled, "available": target,
                    "source": "event" if joined else "github", "state": self._state, "note": self._note,
                    "failed": None if joined else self._failed,
                    "preview": (release_key(self.current) or (0, 0, 0, 1))[3] == 0}

    def previews(self):
        """The preview builds this device can install: {rows, failed, joined}; the list stands a while.
        A joined sender asks its event, not GitHub, so it lists none."""
        joined = bool(self._event()[0])
        if not self.enabled or joined:
            return {"rows": [], "failed": None, "joined": joined}
        with self._lock:
            kept = self._previews if self._previews_at is not None and \
                self._clock() - self._previews_at < PREVIEW_KEEP_S else None
        if kept is None:
            try:
                rows = preview_rows(_github_json(self._opener(), "", url=UPDATE_LIST, limit=UPDATE_LIST_BYTES),
                                    self._asset)
            except (OSError, ValueError, AttributeError, http.client.HTTPException) as exc:
                return {"rows": [], "failed": _why(exc), "joined": joined}
            with self._lock:
                self._previews, self._previews_at = rows, self._clock()
            kept = rows
        return {"rows": list(kept), "failed": None, "joined": joined}

    def announce(self, how):
        """Say once per version that it is out; `how` names the way to install it."""
        target, _joined = self.available()
        if target is not None and target != self._told:
            self._told = target
            self._tell("racecast-sender v%s is out: %s" % (target, how))

    def run(self, stop, how):
        """Ask GitHub every UPDATE_EVERY_S outside an event, and say what is out."""
        while not stop.is_set():
            if self._clock() >= self._due and not self._event()[0]:
                self.check_once()
                self._due = self._clock() + UPDATE_EVERY_S
            self.announce(how)
            stop.wait(UPDATE_LOOK_S)

    def install(self, preview=None):
        """Install the offered release, or the preview build `preview` outside an event: (ok, message).
        Sets `installed` to what now runs on success."""
        if preview is not None:
            if self._event()[0]:
                return False, "preview builds install outside an event only"
            target = preview if self.enabled else None
        else:
            target, _joined = self.available()
        with self._lock:
            if self._state == "installing":
                return False, "the update already runs"
            if target is None:
                return False, "no update to install"
            self._state = "installing"
            self._note = "Installing %s" % (preview if preview is not None else "v" + target)
        try:
            if preview is not None:
                target = install_preview(preview, self._opener(), self._target or update_path(), self._asset)
            else:
                install_update(target, self._opener(), self._target or update_path(), self._asset)
        except (UpdateError, OSError, ValueError, AttributeError, http.client.HTTPException) as exc:
            message = str(exc) if isinstance(exc, UpdateError) else _why(exc)
            with self._lock:
                self._state, self._note = "failed", message
            self._tell("The update failed: %s" % message)
            return False, message
        with self._lock:
            self._state, self._note, self.installed = "installed", "Installed %s" % shown_version(target), target
        return True, "installed %s" % shown_version(target)


def restart_hint(platform=None):
    """What the driver does in the terminal when the updated sender did not start by itself."""
    if _on_ios(sys.platform if platform is None else platform):
        return "Tap the up arrow, then the keyboard's return key, to start it again."
    return "Run the start command again."


def hold_for_page(sleep=time.sleep):
    """Keep the dashboard answering until its page has read that the update is in place, so it
    says what comes next while no sender answers."""
    sleep(UPDATED_SHOW_S)


def restart_command(argv, frozen=None, executable=None, target=None, code=None):
    """The command that starts the updated sender like this run. The open page reloads itself,
    so the browser opens no second one."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    target = target or update_path(frozen)
    args = [a for a in argv if a != "--update"]
    if code is not None:
        args = ["--code=" + code if a.startswith("--code=") else
                code if i and args[i - 1] == "--code" else a for i, a in enumerate(args)]
    if "--no-browser" not in args:
        args.append("--no-browser")
    head = [target] if frozen else [executable or sys.executable, target]
    return head + args


def relaunch(command, platform=None, environ=None, run_copy=None, popen=None):
    """Start the updated sender in place of this run: in this process in a-Shell, which starts no
    second one; in a console of its own on Windows, which would otherwise share this one with the
    prompt; elsewhere as this process. A frozen program starts fresh, not from this one's files."""
    platform = sys.platform if platform is None else platform
    sys.stdout.flush()
    env = dict(os.environ if environ is None else environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    if _on_ios(platform):
        (run_copy or _run_copy)(command)
        return True
    if platform.startswith("win"):
        (popen or subprocess.Popen)(command, env=env, creationflags=NEW_CONSOLE)
        return True
    os.execve(command[0], command, env)
    return True


def _run_copy(command):
    """Run the updated script's main in this process, with this run's arguments."""
    return runpy.run_path(command[1], run_name="racecast_sender_updated")["main"](command[2:])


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
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy", "frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        """A request from this device's own browser, under a loopback name (no DNS rebinding)."""
        port = self.server.server_address[1]
        client = self.client_address[0]
        return (self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)
                and (client.startswith("127.") or client == "::1"))

    def _allowed(self, query):
        server = self.server
        local = self._local()
        if server.token is None or local:
            return local
        given = (urllib.parse.parse_qs(query).get("t") or [""])[0]
        return hmac.compare_digest(given.encode("utf-8"), server.token.encode("utf-8"))

    def _json(self, value):
        self._send(200, "application/json", json.dumps(value).encode("utf-8"))

    def _plain(self, status, text):
        self._send(status, "text/plain; charset=utf-8", text.encode("utf-8"))

    def do_GET(self):
        path, _, query = self.path.partition("?")
        app = self.server.app
        if not self._allowed(query):
            self._send(403, "text/plain; charset=utf-8", b"forbidden")
        elif app is not None and path == "/status":
            self._json(app.status())
        elif app is not None and path == "/log":
            self._json({"lines": app.log()})
        elif app is not None and path == "/previews":
            if self._local() and app.update is not None:
                self._json(app.update.previews())
            else:
                self._plain(403, "preview builds install only on the device that runs the sender")
        elif app is not None and path == "/settings":
            if self._local():
                view = app.settings_view()
                nonce = (urllib.parse.parse_qs(query).get("proof") or [""])[0]
                if nonce and len(nonce) <= PROOF_NONCE:
                    view["proof"] = run_proof(app.run_secret, nonce)
                self._json(view)
            else:
                self._plain(403, "settings change only on the device that runs the sender")
        elif path == "/":
            widgets = "<script>" + TELEMETRY_WIDGETS_JS.replace("</script", "<\\/script") + "</script>"
            page = DASHBOARD_HTML.replace("<!--WIDGETS-->", widgets)
            self._send(200, "text/html; charset=utf-8", page.encode("utf-8"))
        elif path == "/data":
            body = _snapshot_json(self.server.feed.snapshot())
            self._send(200, "application/json", body.encode("utf-8"))
        elif path == "/data/stream":
            origin = self.headers.get("Origin")
            if origin is not None and origin != "http://" + str(self.headers.get("Host")):
                self._send(403, "text/plain; charset=utf-8", b"forbidden")
                return
            self._deadline.cancel()
            self._stream()
        else:
            self._send(404, "text/plain; charset=utf-8", b"not found")

    def _stream(self):
        """Each dashboard update as a server-sent event, at least once a second, for DASH_STREAM_S."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.close_connection = True
        feed, server = self.server.feed, self.server
        ends = time.monotonic() + DASH_STREAM_S
        seq, snap = feed.wait_newer(None, 0)
        self.wfile.write(b"retry: 250\n\n")
        while True:
            self.wfile.write(("data: %s\n\n" % _snapshot_json(snap)).encode("utf-8"))
            self.wfile.flush()
            left = ends - time.monotonic()
            if left <= 0 or server.closing.is_set():
                return
            seq, snap = feed.wait_newer(seq, min(1.0, left))

    def _body_length(self):
        try:
            return int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return -1

    def _drain(self, length):
        left = min(length, SETTINGS_DRAIN)
        while left > 0:
            chunk = self.rfile.read(min(left, 8192))
            if not chunk:
                break
            left -= len(chunk)
        if length > SETTINGS_DRAIN:
            self.close_connection = True

    def do_POST(self):
        path = self.path.partition("?")[0]
        app, port = self.server.app, self.server.server_address[1]
        length = self._body_length()
        body = self.rfile.read(length) if 0 < length <= SETTINGS_BODY else None   # read, so no reset cuts the answer
        if length > SETTINGS_BODY:
            self._drain(length)
        given = (self.headers.get("X-Sender-Token") or "").encode("utf-8", "replace")
        origin = self.headers.get("Origin")
        if (app is None or not self._local()
                or origin not in (None, "http://127.0.0.1:%d" % port, "http://localhost:%d" % port)
                or not hmac.compare_digest(given, app.run_token.encode("utf-8"))):
            self._plain(403, "forbidden")
        elif path == "/quit":
            app.quit()          # before the answer, so a caller that heard it knows the stop is noted
            self._json({"ok": True})
        elif path == "/update":
            try:
                wanted = json.loads(body.decode("utf-8")) if body else {}
            except ValueError:
                wanted = None
            if not isinstance(wanted, dict):
                self._plain(400, "send the update as a JSON object")
                return
            status, answer = app.install_update(wanted.get("tag"))
            if status == 200:
                self._json(answer)
            else:
                self._plain(status, answer)
        elif path != "/settings":
            self._plain(404, "not found")
        elif body is None:
            self._plain(400, "send the settings as a JSON body of up to %d bytes" % SETTINGS_BODY)
        else:
            self._settings(body)

    def _settings(self, body):
        try:
            doc = json.loads(body.decode("utf-8"))
        except ValueError:
            doc = None
        status, answer, then = self.server.app.apply(doc)
        try:
            if status == 200:
                self._json(answer)
            else:
                self._plain(status, answer)
        finally:
            if then is not None:
                then()


class DashboardServer(http.server.ThreadingHTTPServer):
    """The driver's dashboard page and its data: on this device only, or on the LAN with
    a token in the URL. Binds at construction (OSError when it cannot serve on the port)."""

    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"   # Linux still refuses a live listener; Windows binds exclusively
    app = None                # the Dashboard behind /status, /log and /settings

    def __init__(self, feed, host="127.0.0.1", port=DASH_PORT, token=None, address=None):
        self.feed, self.token, self.address = feed, token, address
        self._slots = threading.BoundedSemaphore(DASH_CONNECTIONS)
        self._clients, self._clients_lock, self._remote = {}, threading.Lock(), 0
        self.closing = threading.Event()
        super().__init__((host, port), _DashboardHandler)
        self._thread = None

    def _admit(self, client_address):
        """Take a slot for this client, or False when it or the server is at its cap."""
        host = client_address[0]
        capped = host != "::1" and not host.startswith("127.")    # loopback: the driver's own browser
        with self._clients_lock:
            if capped and (self._clients.get(host, 0) >= DASH_PER_CLIENT
                           or self._remote >= DASH_CONNECTIONS - DASH_LOCAL_SLOTS):
                return False
            if not self._slots.acquire(blocking=False):
                return False
            self._clients[host] = self._clients.get(host, 0) + 1
            self._remote += capped
            return True

    def _leave(self, client_address):
        host = client_address[0]
        with self._clients_lock:
            self._clients[host] -= 1
            if not self._clients[host]:
                del self._clients[host]
            self._remote -= host != "::1" and not host.startswith("127.")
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
        self.closing.set()
        if self._thread is not None:
            self.shutdown()
        self.server_close()



class Dashboard:
    """The dashboard's server with its status, log and settings. It serves on this device, or on
    every interface with a token in the URL; a switch keeps the port, both tokens and the settings."""

    def __init__(self, feed, port=DASH_PORT, address=None, sender=None, up=None, poll=None, out=None,
                 settings=None, path=None, tui=None, clock=time.monotonic, saved=None):
        """`settings` are this run's, `saved` what the settings file held: a change on the page
        saves only its own keys over `saved`, so a command-line switch stays with its run."""
        self.feed, self.port, self.address = feed, port, address
        self.sender, self.up, self.poll, self.out, self.tui = sender, up, poll, out, tui
        self.settings = dict({"speed_unit": "kmh", "temp_unit": "c", "lan": False, "forward": []},
                             **(settings or {}))
        self.saved = dict(saved or {})
        self.path = path
        self.view_token = secrets.token_urlsafe(16)
        self.run_token = secrets.token_urlsafe(16)    # only the page served to loopback holds it
        self._quit_lock = threading.Lock()
        self._quit_fn, self._quit_asked, self._quit_sent = None, False, False
        self.update = None                            # the UpdateCheck of this run
        self.on_updated = None                        # ends this run after an installed update
        self.run_secret = secrets.token_urlsafe(24)   # never served: only its proof to a nonce
        self.server = None
        self._lock = threading.Lock()
        self._switching = threading.Lock()    # one network switch at a time
        self._wanted = False                  # the network state last asked for
        self._closed = False
        self._event_touched = False           # the page joined or left an event in this run
        self.signup = None                    # the sign-up for another stint or segment
        self._clock = clock
        self._started = clock()

    @property
    def on_quit(self):
        """Ends this run: a --stop or a new start on this device."""
        return self._quit_fn

    @on_quit.setter
    def on_quit(self, fn):
        with self._quit_lock:
            self._quit_fn = fn
            fire = fn is not None and self._quit_asked and not self._quit_sent
            self._quit_sent = self._quit_sent or fire
        if fire:
            fn()      # the stop came while the run was still starting

    def quit(self):
        """End this run once; a stop that arrives before the run can end waits for it."""
        with self._quit_lock:
            if self._quit_asked:
                return
            self._quit_asked = True
            fn = self._quit_fn
            self._quit_sent = fn is not None
        if fn is not None:
            fn()

    def serve(self, lan):
        """Serve on the network or on this device only; OSError when the port cannot be had."""
        if lan:
            server = DashboardServer(self.feed, "0.0.0.0", self.port, token=self.view_token, address=self.address)
        else:
            server = DashboardServer(self.feed, port=self.port)
        server.app = self
        self.port = server.server_address[1]
        server.start()
        self.server = server

    def start(self, lan):
        """Serve the page at the start of a run, on this device when the network one cannot be had;
        False, with a plain line, when no page can be served."""
        try:
            self.serve(lan)
        except OSError as exc:
            if lan:
                _say("dashboard on the network off: cannot serve on port %d (%s)" % (self.port, exc))
                _tell("The dashboard cannot open for phones and tablets: another app uses port %d" % self.port)
                return self.start(False)
            _say("dashboard off: cannot serve on port %d (%s)" % (self.port, exc))
            _tell("The dashboard cannot start: another app uses port %d" % self.port)
            return False
        self.settings["lan"] = self._wanted = lan
        write_run_file(self.port, self.run_secret, self.path)
        _tell("dashboard: http://127.0.0.1:%d/" % self.port)
        if lan:
            _tell("dashboard on the network: " + self.lan_url())
        return True

    def lan_url(self):
        server = self.server
        if server is None or server.token is None:
            return None
        return _lan_url(server.address, server.server_address[1], server.token)

    def switch_lan(self, on):
        """Serve on the network or on this device only from now on; True when it serves as asked.
        A port that stays taken leaves it serving as before."""
        old = self.server
        if old is not None and (old.token is not None) == on:
            return True
        if old is not None:
            old.close()
        error = None
        for _ in range(SWAP_TRIES):
            try:
                self.serve(on)
                return True
            except OSError as exc:
                error = exc
                time.sleep(0.1)
        _say("dashboard: cannot serve %s on port %d (%s)" % ("on the network" if on else "on this device",
                                                             self.port, error))
        try:
            self.serve(not on)
        except OSError as exc:
            self.server = None
            _say("dashboard off: cannot serve on port %d (%s)" % (self.port, exc))
            _tell("The dashboard stopped: another app took port %d" % self.port)
        return False

    def _switch(self):
        with self._switching:
            if self._closed:
                return
            with self._lock:
                on = self._wanted
            ok = self.switch_lan(on)
            url = self.lan_url()
            with self._lock:
                self.settings["lan"] = url is not None
                if not ok:
                    self._wanted = url is not None
                self._save({"lan": url is not None})
        if not ok:
            _tell("The dashboard cannot open for phones and tablets: another app uses port %d" % self.port
                  if on else "The dashboard stays on the network: port %d does not come free" % self.port)
        elif on:
            _tell("dashboard on the network: " + url)
        else:
            _tell("dashboard on the network: off")

    def close(self):
        with self._switching:
            self._closed = True
            if self.server is not None:
                self.server.close()
        remove_run_file(self.port, self.run_secret, self.path)

    def log(self):
        return (self.out or _out).lines()

    def _joins(self):
        """True where the driver can join an event from the page: a practice start with the page."""
        return isinstance(self.up, EventSwitch) and self.tui is None

    def status(self):
        poll = self.up.poll if isinstance(self.up, EventSwitch) else self.poll
        rc = poll.view() if poll is not None else {
            "state": "unknown", "entry": "", "since_s": int(self._clock() - self._started)}
        url = self.lan_url()
        return {"mode": "event" if getattr(self.up, "uploads", True) else "practice", "race_control": rc,
                "playstation": self.sender.link_view(), "upload": self.up.view(),
                "forward": self.sender.forward_view(), "lan": {"on": url is not None, "url": url},
                "speed_unit": self.settings["speed_unit"], "temp_unit": self.settings["temp_unit"],
                "version": RELEASE, "protocol": PROTOCOL,
                "update": self.update.view() if self.update is not None else None}

    def install_update(self, preview=None):
        """Start installing the offered update, or the preview build `preview`: (status, answer).
        The run ends once it is in place."""
        check = self.update
        if check is None or not check.enabled:
            return 400, "no update to install"
        if preview is not None:
            if not isinstance(preview, str) or not PREVIEW_TAG.match(preview):
                return 400, "no such preview build"
            if check.previews()["joined"]:
                return 400, "preview builds install outside an event only"
        elif check.view()["available"] is None:
            return 400, "no update to install"

        def go():
            ok, _message = check.install(preview)
            if ok and self.on_updated is not None:
                self.on_updated(check.installed)

        threading.Thread(target=go, name="update", daemon=True).start()
        return 200, {"ok": True}

    def settings_view(self):
        with self._lock:
            return {"speed_unit": self.settings["speed_unit"], "temp_unit": self.settings["temp_unit"],
                    "lan": self.settings["lan"],
                    "forward": list(self.settings["forward"]), "token": self.run_token,
                    "event": self.up.event_view() if self._joins() else None,
                    "signup": self._signup_view()}

    def event(self):
        """(url, code, poll) of the event this run sends to with a driver code, else None."""
        return run_event(self.up, self.poll)

    def _signup_view(self):
        event = self.event()
        if event is None:
            return None
        out = event[2].signup_view()
        out["next"] = self.signup.view() if self.signup is not None else None
        return out

    def switch(self):
        """Send and ask with the approved sign-up's code from now on: (status, answer). A joined
        event saves it for the next start."""
        with self._lock:
            signup, event = self.signup, self.event()
            if signup is None or not signup.approved:
                return 400, "Race Control has not approved a sign-up yet"
            if event is None:
                self._drop_signup()
                return 400, "this sender no longer sends to the event of the sign-up: join it and sign up again"
            if isinstance(self.up, EventSwitch):
                self.up.use_code(signup.code)
                saved = dict(self.saved.get("event") or {}, url=event[0], code=signup.code, saved_at=time.time())
                self._save({"event": saved})
            else:
                self.up.use_code(signup.code)
                self.poll.use_code(signup.code)
            self.signup = None
        _tell("The sender now sends for %s" % signup.segment)
        return 200, self.settings_view()

    def _drop_signup(self):
        if self.signup is not None:
            self.signup.cancel()
            self.signup = None

    def sign_up(self, segment):
        """Register this driver for `segment` with the current code: (status, answer)."""
        event = self.event()
        if event is None:
            return 400, "join an event first: the sign-up needs the code of your current registration"
        url, code, _poll = event
        try:
            new = request_signup(url, code, segment)
        except SignupError as exc:
            return 400, str(exc)
        signup = SegmentSignup(url, new, segment)
        with self._lock:
            now = self.event()
            if now is None or now[1] != code:
                return 400, "the event changed during the sign-up: sign up again"
            self._drop_signup()
            self.signup = signup
        signup.start()
        _tell("Signed up for %s: waiting for Race Control" % segment)
        return 200, self.settings_view()

    def _save(self, changes, drop=()):
        self.saved.update(changes)
        for key in drop:
            self.saved.pop(key, None)
        try:
            save_settings(self.path, self.saved)
        except (OSError, TypeError) as exc:
            _say("settings not saved to %s: %s" % (self.path, exc))
            _tell("The settings apply to this run but could not be saved")

    def rejoin(self, event):
        """Join the saved event at start, unless the page joined or left one already; True when it did."""
        with self._lock:
            if self._event_touched:
                return False
            self.up.join(event["url"], event["code"])
            return True

    def forget_event(self):
        """The broadcast ended the joined event: the next start is practice, unless the driver joined again."""
        with self._lock:
            if not self.up.event_view()["joined"]:
                self._save({}, drop=("event",))

    def apply(self, doc):
        """Check and apply a settings change from the page: (status, answer, then), where `then`
        runs once the answer is sent. A 400 answer is a plain message and changes nothing."""
        if not isinstance(doc, dict):
            return 400, "send the settings as a JSON object", None
        if "speed_unit" in doc and doc["speed_unit"] not in SPEED_UNITS:
            return 400, "the speed unit is kmh or mph", None
        if "temp_unit" in doc and doc["temp_unit"] not in TEMP_UNITS:
            return 400, "the temperature unit is c or f", None
        if "lan" in doc and not isinstance(doc["lan"], bool):
            return 400, "lan is true or false", None
        join = None
        if ("join" in doc or "leave" in doc) and not self._joins():
            return 400, ("this sender runs with --url and --code or with --tui: stop it and start it "
                         "without them to join an event here"), None
        if "join" in doc:
            if not isinstance(doc["join"], str):
                return 400, "Paste the command from the invite page", None
            try:
                join = parse_join(doc["join"])
            except ValueError as exc:
                return 400, str(exc), None
        if "leave" in doc and doc["leave"] is not True:
            return 400, "leave is true", None
        if "check" in doc:
            # The page asks which event a command joins, read as a join reads it, before the driver presses Join.
            if not isinstance(doc["check"], str) or len(doc) > 1:
                return 400, "Paste the command from the invite page", None
            if not self._joins():
                return 400, ("this sender runs with --url and --code or with --tui: stop it and start it "
                             "without them to join an event here"), None
            try:
                url, _code = parse_join(doc["check"])
            except ValueError as exc:
                return 400, str(exc), None
            return 200, dict(self.settings_view(), check={"host": urllib.parse.urlsplit(url).netloc}), None
        if "switch" in doc:
            if doc["switch"] is not True or len(doc) > 1:
                return 400, "switch is true", None
            status, answer = self.switch()
            return status, answer, None
        if "segment" in doc:
            segment = doc["segment"]
            if not isinstance(segment, str) or not segment or len(segment) > 120 or len(doc) > 1:
                return 400, "pick a stint or segment from the list", None
            status, answer = self.sign_up(segment)
            return status, answer, None
        prepared = None
        if "forward" in doc:
            forward = doc["forward"]
            if (not isinstance(forward, list) or len(forward) > MAX_FORWARD
                    or not all(isinstance(v, str) for v in forward)):
                return 400, "send to up to %d apps, each as HOST:PORT" % MAX_FORWARD, None
            targets = []
            for value in forward:
                try:
                    targets.append(_hostport(value))
                except argparse.ArgumentTypeError:
                    return 400, "%s is not an app address: use HOST:PORT, for example 127.0.0.1:20777" % value, None
            with self._lock:
                same = [_target(t) for t in targets] == self.settings["forward"]
            if not same:
                if targets and self.sender.listen is not None:
                    return 400, ("the sender reads another app's packets (--listen), so it sends to no "
                                 "other app"), None
                try:
                    prepared = self.sender.prepare_forward(targets)   # name lookups, outside the lock
                except ValueError as exc:
                    return 400, str(exc), None
        with self._lock:
            changes = {}
            if prepared is not None:
                self.sender.install_forward(prepared)
                self.settings["forward"] = [_target(t) for t in self.sender.forward]
                _say("forward: " + (", ".join(self.settings["forward"]) or "none"))
            if "forward" in doc:
                changes["forward"] = list(self.settings["forward"])
            for key in ("speed_unit", "temp_unit"):
                if key in doc:
                    self.settings[key] = changes[key] = doc[key]
            drop = ()
            if join is not None or "leave" in doc:
                self._drop_signup()
            if join is not None:
                self.up.join(*join)
                changes["event"] = {"url": join[0], "code": join[1], "saved_at": time.time()}
            elif "leave" in doc:
                self.up.leave()
                drop = ("event",)
            if join is not None or "leave" in doc:
                self._event_touched = True
            if self.tui is not None:
                self.tui.speed_unit, self.tui.temp_unit = self.settings["speed_unit"], self.settings["temp_unit"]
            then = None
            if "lan" in doc:
                lan = doc["lan"]
                if lan != (self.lan_url() is not None) or lan != self._wanted:
                    then = threading.Thread(target=self._switch, name="dashboard-switch", daemon=True).start
                self.settings["lan"] = self._wanted = changes["lan"] = lan
            self._save(changes, drop)
        answer = self.settings_view()
        if join is not None and names_console(doc["join"]):
            answer["note"] = ("Joined. The PlayStation address in the command is not used while the sender runs: "
                              "if it does not find the PlayStation, stop it and start it with --console and that address")
        return 200, answer, then


TUI_FRAME_S = 0.5
TUI_BUSY_FRAME_S = 2.0    # while the upload queue holds more than one batch
TUI_FULL_S = 5.0          # every row is drawn again this often, over anything else on the screen
TUI_WIDE = 60             # from this many columns the blocks sit in two columns
TUI_MIN = (30, 12)
TUI_TITLE = " racecast "
TUI_WRITE_TRIES = 3       # failed writes in a row before the TUI stops drawing
TUI_KEEP = 5              # messages printed again once the TUI closes
TUI_BAND = {"cold": 39, "optimal": 40, "hot": 220, "critical": 196}
TUI_GREEN, TUI_RED, TUI_LABEL, TUI_LINE = 40, 196, 245, 240
TUI_FONT = {   # five rows per character for the large gear, speed and delta
    "0": ("###", "# #", "# #", "# #", "###"), "1": (" # ", "## ", " # ", " # ", "###"),
    "2": ("###", "  #", "###", "#  ", "###"), "3": ("###", "  #", "###", "  #", "###"),
    "4": ("# #", "# #", "###", "  #", "  #"), "5": ("###", "#  ", "###", "  #", "###"),
    "6": ("###", "#  ", "###", "# #", "###"), "7": ("###", "  #", "  #", "  #", "  #"),
    "8": ("###", "# #", "###", "# #", "###"), "9": ("###", "# #", "###", "  #", "###"),
    "N": ("#  #", "## #", "# ##", "#  #", "#  #"), "-": ("   ", "   ", "###", "   ", "   "),
    "+": ("   ", " # ", "###", " # ", "   "), ".": (" ", " ", " ", " ", "#"),
}
# corners, horizontal, vertical, tees and cross
_TUI_BOX = {True: "\u250c\u2510\u2514\u2518\u2500\u2502\u251c\u2524\u252c\u2534\u253c",
            False: "++++-|+++++"}


def _enable_vt(platform=None, kernel32=None):
    """A function that puts the console mode back, or None when stdout takes no VT sequences;
    on Windows this switches the console's VT processing on."""
    if (platform or sys.platform) != "win32":
        return lambda: None
    try:
        import ctypes
        k = kernel32 or ctypes.windll.kernel32
        handle = k.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if not k.GetConsoleMode(handle, ctypes.byref(mode)):
            return None
        previous = mode.value
        if not previous & 0x0004 and not k.SetConsoleMode(handle, previous | 0x0004):
            return None

        def restore():
            k.SetConsoleMode(handle, previous)
            k.FlushConsoleInputBuffer(k.GetStdHandle(-10))   # keys typed meanwhile
        return restore
    except (AttributeError, ImportError, OSError):
        return None


def _foreground(fd):
    """True when this process owns the terminal `fd`; a background job that sets it gets SIGTTOU."""
    try:
        return os.tcgetpgrp(fd) == os.getpgrp()
    except (AttributeError, OSError):
        return False


def _set_keys(fd, when, attrs):
    import termios
    try:
        old = signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    except (AttributeError, ValueError):
        old = None   # no SIGTTOU here, or not the main thread
    try:
        termios.tcsetattr(fd, getattr(termios, when), attrs)
    finally:
        if old is not None:
            signal.signal(signal.SIGTTOU, old)


def _quiet_keys(fd):
    """Stop echo, line buffering, Ctrl+Z, Ctrl+\\ and Ctrl+S on the terminal `fd` (Ctrl+C still works);
    the saved settings or None."""
    if not _foreground(fd):
        return None
    try:
        import termios
        saved = termios.tcgetattr(fd)
        quiet = termios.tcgetattr(fd)
        quiet[3] &= ~(termios.ECHO | termios.ICANON)
        quiet[0] &= ~(termios.IXON | termios.IXOFF)
        try:
            off = bytes([os.fpathconf(fd, "PC_VDISABLE") % 256])
        except (AttributeError, OSError, ValueError):
            off = b"\x00"
        quiet[6][termios.VSUSP] = quiet[6][termios.VQUIT] = off
        _set_keys(fd, "TCSANOW", quiet)
        return saved
    except (ImportError, OSError, ValueError):
        return None   # termios.error is an OSError


def _restore_keys(fd, saved):
    """Put the saved settings back and drop the keys typed meanwhile, so the shell never runs them."""
    if not _foreground(fd):
        return
    try:
        _set_keys(fd, "TCSAFLUSH", saved)
    except (ImportError, OSError, ValueError):
        pass  # the terminal is already gone


def _is_utf8(stream):
    try:
        return codecs.lookup(getattr(stream, "encoding", None) or "ascii").name == "utf-8"
    except LookupError:
        return False


def _draws_utf8(stream, env=None):
    """UTF-8 box lines only on a UTF-8 stdout outside the C or POSIX locale, also when Python
    coerced that locale to C.UTF-8 (PEP 538)."""
    env = os.environ if env is None else env
    plain = ("C", "POSIX")
    if env.get("LC_ALL"):
        return env["LC_ALL"] not in plain and _is_utf8(stream)
    ctype, lang = env.get("LC_CTYPE", ""), env.get("LANG", "")
    if ctype in plain or (ctype in ("C.UTF-8", "C.utf8") and lang in ("",) + plain):
        return False
    return (ctype or lang) not in plain and _is_utf8(stream)


def _num(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _lap_text(s):
    s = _num(s)
    if s is None or s <= 0:
        return "--"
    ms = int(round(s * 1000))
    h, m = ms // 3600000, ms // 60000 % 60
    return ("%d:%02d" % (h, m) if h else "%d" % m) + ":%02d.%03d" % (ms // 1000 % 60, ms % 1000)


def _clock_text(s):
    s = _num(s)
    if s is None or s < 0:
        return "--"
    t = int(round(s))
    h, m = t // 3600, t // 60 % 60
    return ("%d:%02d" % (h, m) if h else "%d" % m) + ":%02d" % (t % 60)


def _at(values, i):
    return values[i] if isinstance(values, (list, tuple)) and i < len(values) else None



def _terminal_size():
    """The window's size from the terminal itself; an exported COLUMNS goes stale on a resize."""
    try:
        return os.get_terminal_size(sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        return shutil.get_terminal_size()

class Tui:
    """The full-screen terminal dashboard: fixed cells rewritten in place on the alternate screen."""

    def __init__(self, out, size_fn=None, speed_unit="kmh", temp_unit="c", utf8=True, keys_fd=None,
                 restore_console=None, clock=time.monotonic):
        self.out = out
        self.keys_fd = keys_fd
        self.restore_console = restore_console
        self.clock = clock
        self.size_fn = size_fn or _terminal_size
        self.speed_unit, self.temp_unit = speed_unit, temp_unit
        self.utf8 = utf8
        self.box = _TUI_BOX[bool(utf8)]
        self._messages = collections.deque(maxlen=20)
        self._hidden = collections.deque(maxlen=TUI_KEEP)   # shown only on the alternate screen
        self._lock = threading.Lock()          # messages only, so a status line never waits
        self._out_lock = threading.Lock()      # the screen state and every write
        self._entered = False                  # on the alternate screen: stop must leave it
        self._active = False                   # frames are drawn
        self._saved_keys = None
        self._failed_writes = 0
        self._errors = set()                   # exception types already named on the message row
        self._size = None
        self._lines = []
        self._full_at = 0.0

    def _clean(self, text):
        out = []
        for i, c in enumerate(text):
            if ord(c) < 32 or 127 <= ord(c) < 160:
                out.append(" ")
            elif unicodedata.category(c) in ("Cf", "Cs", "Co", "Cn", "Zl", "Zp", "Mn", "Me"):
                continue
            elif text[i + 1:i + 2] == "\ufe0f":   # emoji presentation: two cells
                out.append("?")
            elif ord(c) > 127 and (not self.utf8 or unicodedata.east_asian_width(c) in "WF"):
                out.append("?")
            elif not unicodedata.combining(c):
                out.append(c)
        return "".join(out)

    @staticmethod
    def _cells(segments, width):
        """The (text, colour) segments as exactly `width` cells."""
        out, used = [], 0
        for text, colour in segments:
            text = text[:max(0, width - used)]
            if not text:
                continue
            used += len(text)
            out.append(text if colour is None else "\x1b[38;5;%dm%s\x1b[0m" % (colour, text))
        return "".join(out) + " " * (width - used)

    @staticmethod
    def _spread(left, right, width):
        """Left and right segments on one row, or on two when they do not fit."""
        lw, rw = sum(len(t) for t, _ in left), sum(len(t) for t, _ in right)
        if lw + rw + 1 > width:
            return [left, [(" " * max(0, width - rw), None)] + right]
        return [left + [(" " * (width - lw - rw), None)] + right]

    def _temp(self, c):
        c = _num(c)
        if c is None:
            return "--"
        f = self.temp_unit == "f"
        return "%d%s" % (round(c * 9 / 5 + 32 if f else c), ("\u00b0" if self.utf8 else "") + ("F" if f else "C"))

    def _big(self, text):
        """The text in TUI_FONT as five rows, or None when a character has no glyph."""
        if any(c not in TUI_FONT for c in text):
            return None
        ink = "\u2588" if self.utf8 else "#"
        return [" ".join(TUI_FONT[c][r] for c in text).replace("#", ink) for r in range(5)]

    def _blocks(self, s, width, big=0):
        """The value blocks as rows of (text, colour) segments; `big` 1 adds the large gear and
        speed, 2 also the large delta."""
        L = TUI_LABEL
        speed = _num(s.get("speed_mps"))
        speed = "--" if speed is None else "%d" % round(max(0.0, speed) * (2.2369363 if self.speed_unit == "mph" else 3.6))
        gear = _num(s.get("gear"))
        gear = "--" if gear is None else ("N" if gear == 0 else "%d" % gear)
        delta = _num(s.get("delta_s"))
        if delta is None:
            dtext, dcol = "--", None
        elif abs(delta) < 0.005:
            dtext, dcol = "0.00", None
        else:
            dtext, dcol = ("+" if delta > 0 else "-") + "%.2f" % abs(delta), TUI_RED if delta > 0 else TUI_GREEN
        tyres, bands = s.get("tyre_now"), s.get("tyre_band_now")

        def tyre(i, name):
            return [(name + " ", L), (self._temp(_at(tyres, i)), TUI_BAND.get(_at(bands, i)))]
        fuel = s.get("fuel") if isinstance(s.get("fuel"), dict) else {}
        level, laps_left = _num(fuel.get("level")), _num(fuel.get("laps_left"))
        fcol = TUI_RED if laps_left is not None and laps_left < 2 else None
        pos, cars = _num(s.get("position")), _num(s.get("car_count"))
        pos = "--" if pos is None else "P%d" % pos + ("/%d" % cars if cars is not None else "")
        lap, total = _num(s.get("lap")), _num(s.get("total_laps"))
        lap = "--" if lap is None or lap < 0 else "%d" % lap + ("/%d" % total if total else "")
        blocks = {
            "gear": self._spread([("GEAR ", L), (gear, None)],
                                 [(speed, None), (" mph" if self.speed_unit == "mph" else " km/h", L)], width),
            "delta": self._spread([("DELTA ", L), (dtext, dcol)],
                                  [("REF ", L), (_lap_text(s.get("ref_s")), None)], width),
            "tyres": self._spread(tyre(0, "FL"), tyre(1, "FR"), width) + self._spread(tyre(2, "RL"), tyre(3, "RR"), width),
            "fuel": [[("FUEL ", L), (("--" if level is None else "%.1f" % level) + " L", fcol)]]
            + self._spread([(("--" if laps_left is None else ("~" if fuel.get("projected") else "") + "%.1f" % laps_left) + " laps", fcol)],
                           [(_clock_text(fuel.get("time_left_s")), fcol), (" left", L)], width),
            "laps": self._spread([("LAST ", L), (_lap_text(s.get("last_s")), None)],
                                 [("BEST ", L), (_lap_text(s.get("best_s")), None)], width)
            + [[("AVG  ", L), (_lap_text(s.get("avg_s")), None)]],
            "position": self._spread([("POS ", L), (pos, None)], [("LAP ", L), (lap, None)], width),
        }
        if big:
            g, v, d = self._big(gear), self._big(speed), self._big(dtext) if big > 1 else None
            if g and v and len(g[0]) + len(v[0]) + 2 <= width:
                blocks["gear"] += [[(g[r], None), (" " * (width - len(g[r]) - len(v[r])), None), (v[r], None)]
                                   for r in range(5)]
            if d and len(d[0]) <= width:
                blocks["delta"] += [[(r, dcol)] for r in d]
        return blocks

    @staticmethod
    def _widths(width, n):
        inner = width - 1 - 3 * n
        return [inner // n + (1 if i < inner % n else 0) for i in range(n)]

    def _boxed(self, rows_of_blocks, ws, height, tight=True):
        """The blocks in a box filling `height` rows, or None when they do not fit; `tight`
        drops the separators and then the border to make them fit."""
        tl, tr, bl, br, h, v, lt, rt, tt, bt, x = self.box
        bands = [max(len(block) for block in row) for row in rows_of_blocks]
        for seps, border in ((True, True), (False, True), (False, False))[:3 if tight else 1]:
            need = sum(bands) + (len(bands) - 1 if seps else 0) + (2 if border else 0)
            if need <= height:
                break
        else:
            return None
        pad = (height - need) // len(bands)

        def line(text):
            return "\x1b[38;5;%dm%s\x1b[0m" % (TUI_LINE, text)

        def rule(left, mid, right):
            return left + mid.join(h * (w + 2) for w in ws) + right
        edge = line(v if border else " ")
        between = " " + edge + " "

        def row(cells):
            return edge + " " + between.join(cells) + " " + edge
        rows = []
        if border:
            top = rule(tl, tt, tr)
            rows.append(line(top[:2] + TUI_TITLE + top[2 + len(TUI_TITLE):] if len(TUI_TITLE) + 2 <= ws[0] else top))
        for i, blocks in enumerate(rows_of_blocks):
            if i and seps:
                rows.append(line(rule(lt, x, rt)))
            for r in range(-(pad // 2), bands[i] + pad - pad // 2):
                rows.append(row([self._cells((_at(block, r) if r >= 0 else None) or [], ws[j])
                                 for j, block in enumerate(blocks)]))
        while len(rows) < height - (1 if border else 0):
            rows.append(row([" " * w for w in ws]))
        if border:
            rows.append(line(rule(bl, bt, br)))
        return rows

    def render(self, snapshot, width, height, messages=()):
        """The screen as `height` lines of exactly `width` cells each, colour sequences aside."""
        width, height = max(0, width), max(0, height)
        if width < TUI_MIN[0] or height < TUI_MIN[1]:
            rows = [" " * width] * height
            if height:
                rows[height // 2] = self._cells([("window too small".center(width), None)], width)
            return rows
        message = self._cells([(self._clean(messages[-1]), None)], width) if messages else " " * width
        if isinstance(snapshot, dict) and snapshot.get("ok") is not False:
            wide = width >= TUI_WIDE
            ws = self._widths(width, 2 if wide else 1)
            for big in (2, 1, 0):
                if wide:
                    left, right = self._blocks(snapshot, ws[0], big), self._blocks(snapshot, ws[1], big)
                    grid = [[left["gear"], right["delta"]], [left["tyres"], right["fuel"]],
                            [left["position"], right["laps"]]]
                else:
                    b = self._blocks(snapshot, ws[0], big)
                    grid = [[b[k]] for k in ("gear", "delta", "tyres", "fuel", "laps", "position")]
                rows = self._boxed(grid, ws, height - 1, tight=not big)
                if rows is not None:
                    return rows + [message]
        ws = self._widths(width, 1)
        waiting = [[("waiting for GT7 telemetry".center(ws[0]), None)]]
        return self._boxed([[waiting]], ws, height - 1) + [message]

    def message(self, line):
        """Keep a status line for the message row; False when the TUI is not running, so the
        caller prints it."""
        with self._lock:
            self._messages.append(line)
            kept = self._entered and self._active
            if kept:
                self._hidden.append(line)
            return kept

    def _write(self, text):
        """Write under the screen lock; a failed write redraws every row next time, and
        TUI_WRITE_TRIES of them in a row, or a closed stream, stop the frames."""
        try:
            self.out.write(text)
            self.out.flush()
            self._failed_writes = 0
            return True
        except OSError:
            self._failed_writes += 1
            self._size = None
            if self._failed_writes >= TUI_WRITE_TRIES:
                self._active = False
        except ValueError:
            self._active = False
        return False

    def start(self):
        with self._out_lock:
            if self._entered:
                return
            self._entered = self._active = True
            self._size, self._lines = None, []
            if self.keys_fd is not None:
                self._saved_keys = _quiet_keys(self.keys_fd)
            self._write("\x1b[?1049h\x1b[?25l\x1b[?7l")

    def frame(self, snapshot):
        """Draw the snapshot, rewriting only the lines that changed; a resize redraws all of them,
        and so does every TUI_FULL_S."""
        with self._lock:
            messages = list(self._messages)
        with self._out_lock:
            if not self._active:
                return
            size = self.size_fn()
            width, height = int(size[0]), int(size[1])
            lines = self.render(snapshot, width, height, messages)
            now = self.clock()
            resized = (width, height) != self._size
            full = resized or now >= self._full_at
            parts = ["\x1b[0m\x1b[2J"] if resized else []
            parts += ["\x1b[%d;1H%s" % (i + 1, line) for i, line in enumerate(lines)
                      if full or i >= len(self._lines) or self._lines[i] != line]
            self._size, self._lines = (width, height), lines
            if full:
                self._full_at = now + TUI_FULL_S
            if parts:
                self._write("".join(parts) + "\x1b[1;1H")

    def redraw(self):
        """Draw every row on the next frame."""
        with self._out_lock:
            self._size = None

    @staticmethod
    def interval(busy):
        return TUI_BUSY_FRAME_S if busy else TUI_FRAME_S

    def follow(self, snapshot_fn, stop, busy=lambda: False):
        """Redraw on a thread until `stop` is set, less often while `busy()`; a frame that fails is
        skipped and the next one draws every row."""
        def run():
            while not stop.is_set():
                wait = TUI_FRAME_S
                try:
                    self.frame(snapshot_fn())
                    wait = self.interval(busy())
                except Exception as exc:  # noqa: BLE001  # one odd frame never ends the dashboard
                    self.redraw()
                    if type(exc) not in self._errors:
                        self._errors.add(type(exc))
                        self.message("dashboard frame skipped: %s: %s" % (type(exc).__name__, exc))
                stop.wait(wait)
        thread = threading.Thread(target=run, name="tui", daemon=True)
        thread.start()
        return thread

    def stop(self):
        """Give the terminal back and print the last messages; safe to call twice. Ctrl+C waits
        until the screen is back."""
        try:
            old_int = signal.signal(signal.SIGINT, signal.SIG_IGN)
        except (AttributeError, ValueError):
            old_int = None   # not the main thread
        try:
            self._stop()
        finally:
            if old_int is not None:
                signal.signal(signal.SIGINT, old_int)

    def _stop(self):
        with self._out_lock:
            if not self._entered:
                return
            if self._saved_keys is not None:
                _restore_keys(self.keys_fd, self._saved_keys)
                self._saved_keys = None
            try:
                self.out.write("\x1b[0m\x1b[?7h\x1b[?25h\x1b[?1049l")
                self.out.flush()
            except (OSError, ValueError):
                pass  # the terminal is already gone
            with self._lock:
                hidden = list(self._hidden)
                self._hidden.clear()
                self._entered = self._active = False
            try:
                self.out.write("".join(m + "\n" for m in hidden))
                self.out.flush()
            except (OSError, ValueError):
                pass  # the terminal is already gone
            if self.restore_console is not None:
                self.restore_console()


class Sender:
    """Receives the console's packets and hands them to the uploader."""

    def __init__(self, uploader, console=None, listen=None, forward=None, bind=None,
                 console_port=CONSOLE_PORT, receive_port=RECEIVE_PORT, say=_say,
                 clock=time.monotonic, tell=_quiet):
        self.up = uploader
        self.dash = None
        self.console = console
        self._pinned = console is not None        # --console: never searched again
        self.listen = listen
        self.forward, self._fwd, self.forward_stats, self._fwd_warned = [], {}, {}, set()
        self._fwd_ok, self._fwd_lock = {}, threading.Lock()
        self.console_port = console_port
        self.say, self.tell = say, tell
        self.clock = clock
        port = listen if listen is not None else receive_port
        bind = bind or default_bind(console, listen)
        if not bind:
            raise OSError("no network interface found: pass --bind <this device's LAN address>")
        self._closed = False
        self.sock = self._open(bind, port)
        self.bind_addr, self._port = bind, self.sock.getsockname()[1]
        self._open_forward([tuple(t) for t in ([forward] if isinstance(forward, tuple) else forward or [])])
        self._swept = False              # a search went address by address
        self.stats = dict.fromkeys(("received", "forwarded", "interruptions", "heartbeats",
                                    "oversized"), 0)
        uploader.extra_stats = lambda: dict(self.stats)
        self._last_rx = None
        self._quiet = False
        self._lost = False
        self.rate_hz = 0.0
        self.heartbeat_failed = 0
        self.first_rx = None            # (clock, received) at the first packet
        self._search_hinted = False
        self.on_mac = sys.platform == "darwin" and not _on_ios()
        self.network_blocked = False
        self._broadcast_refused = 0

    def _note_blocked(self, exc):
        """Name the Local Network setting once when macOS refuses every LAN address."""
        if self.network_blocked or not self.on_mac or getattr(exc, "errno", None) != MAC_EHOSTUNREACH:
            return
        self.network_blocked = True
        self.tell(LOCAL_NETWORK_HINT)

    def _open(self, bind, port):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        if self.listen is None:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            # Windows lets a second program bind the same UDP port unless it is exclusive.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((bind, port))
        except OSError:
            sock.close()
            raise
        sock.settimeout(0.5)
        return sock

    def _reopen(self, lost):
        """Open the receive socket again after the system took it, as iOS does from a suspended app."""
        try:
            self.sock.close()
        except OSError:
            pass  # it is gone already
        try:
            self.sock = self._open(self.bind_addr, self._port)
        except OSError as exc:
            self.say(f"the system closed the receive socket ({lost}) and it cannot open again: {exc}")
            time.sleep(1)
            return
        self.say(f"the system closed the receive socket ({lost}): opened it again")

    def heartbeat(self):
        target = self.console or "255.255.255.255"
        try:
            self.sock.sendto(HEARTBEAT, (target, self.console_port))
            self.stats["heartbeats"] += 1
            self._broadcast_refused = 0
            return
        except OSError as exc:
            if self.console:
                self.heartbeat_failed += 1
                self.say(f"heartbeat to {target} failed: {exc}")
                self._note_blocked(exc)
                return
            error = exc
            # A blocked Mac refuses every broadcast but lets a few unicast addresses through;
            # a first send can fail once while macOS still decides.
            self._broadcast_refused += 1
            if self._broadcast_refused >= 2:
                self._note_blocked(exc)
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
        self._note_blocked(error)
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
            if exc.errno in (errno.ENOTCONN, errno.EBADF) and not self._closed:
                self._reopen(exc)
                return False
            raise
        if len(data) < MIN_PACKET:
            return False
        if len(data) > MAX_PACKET:
            self.stats["oversized"] += 1
            return False
        if self.listen is None:
            if self.console is None:
                if gt7_crypto.decrypt_head(data, 4)[0] is None:
                    return False         # only a GT7 packet names the console
                self.console = addr[0]
                self.say(f"found the console at {addr[0]}")
            elif addr[0] != self.console:
                return False
        now = self.clock()
        if self._quiet:
            self.say("packets again after %.1f s" % (now - self._last_rx))
            self._quiet = False
        if self._last_rx is None or self._lost:
            self._lost = False
            self.tell("PlayStation found, telemetry arrives" if self.listen is None
                      else "Telemetry arrives from the other app")
        self._last_rx = now
        self.stats["received"] += 1
        self.up.put(data)
        if self.dash is not None:
            self.dash.offer(data)
        with self._fwd_lock:
            for target, sock in self._fwd.items():
                try:
                    sock.send(data)
                    try:
                        sock.recv(2048)    # Windows reports a closed port's ICMP error on a receive
                    except (BlockingIOError, InterruptedError):
                        pass  # nothing pending: the normal case
                except OSError as exc:
                    self.forward_stats[target]["failed"] += 1
                    self._fwd_ok[target] = False
                    if target not in self._fwd_warned:
                        self._fwd_warned.add(target)
                        self.say("forward to %s failed: %s (the relay and the other apps still get "
                                 "everything)" % (_target(target), exc))
                    continue
                self.forward_stats[target]["sent"] += 1
                self._fwd_ok[target] = True
                self.stats["forwarded"] += 1
        return True

    @staticmethod
    def _prepare_forward(targets):
        """One socket per app, resolved once and connected, so a closed app's port shows as
        failed sends and its ICMP error never reaches another app. Also returns the targets
        left out, with the detail and, for an error, a plain reason."""
        seen, fwd, skipped = {}, {}, []
        for target in targets:
            try:
                addr = _resolve(*target)
            except OSError as exc:
                skipped.append((target, str(exc), "no device answers to that name"))
                continue
            if addr in seen:
                skipped.append((target, "the same app as %s" % _target(seen[addr]), None))
                continue
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setblocking(False)
            try:
                sock.connect(addr)
            except OSError as exc:
                sock.close()
                skipped.append((target, str(exc), "this device cannot reach it"))
                continue
            seen[addr] = target
            fwd[target] = sock
        return fwd, skipped

    def _install_forward(self, fwd):
        with self._fwd_lock:
            old = self._fwd
            self.forward, self._fwd = list(fwd), fwd
            self.forward_stats = {t: {"sent": 0, "failed": 0} for t in fwd}
            self._fwd_ok, self._fwd_warned = {}, set()
            for sock in old.values():
                sock.close()

    def _open_forward(self, targets):
        fwd, skipped = self._prepare_forward(targets)
        for target, why, plain in skipped:
            self.say("forward to %s skipped: %s" % (_target(target), why))
            if plain:
                self.tell("Sending to the app at %s is skipped: %s" % (_target(target), plain))
        self._install_forward(fwd)

    def prepare_forward(self, targets):
        """The sockets for these apps, for install_forward; ValueError in plain words when one of
        them cannot be reached. Looks the names up, so it may take a while."""
        fwd, skipped = self._prepare_forward(targets)
        failed = [(t, plain) for t, _why, plain in skipped if plain]
        if failed:
            for sock in fwd.values():
                sock.close()
            raise ValueError("Cannot send to the app at %s: %s" % (_target(failed[0][0]), failed[0][1]))
        return fwd

    def install_forward(self, fwd):
        """Pass the packets to the apps prepare_forward opened from now on."""
        self._install_forward(fwd)

    def set_forward(self, targets):
        """Pass the packets to these apps from now on; ValueError in plain words, and no change,
        when one of them cannot be reached."""
        self._install_forward(self.prepare_forward(targets))

    def forward_view(self):
        with self._fwd_lock:
            return [{"target": _target(t), "ok": self._fwd_ok.get(t, True)} for t in self.forward]

    def link_view(self):
        """The PlayStation link for the dashboard's status bar."""
        last = self._last_rx
        state = "searching" if last is None else "receiving" if self.clock() - last < QUIET_S else "quiet"
        view = {"state": state, "rate_hz": round(self.rate_hz, 1), "address_known": self.console is not None}
        if self.network_blocked and last is None:
            view["hint"] = LOCAL_NETWORK_HINT
        return view

    def forward_summary(self):
        """One "HOST:PORT sent N, failed M" part per forward target."""
        return ", ".join("%s sent %d, failed %d" % (_target(t), c["sent"], c["failed"])
                         for t, c in self.forward_stats.items())

    def close(self):
        self._closed = True
        with self._fwd_lock:
            for sock in [self.sock, *self._fwd.values()]:
                sock.close()

    def not_found(self):
        """Tell the driver the search found nothing yet, or that macOS blocks it."""
        if not self.network_blocked:
            self.tell("PlayStation not found yet: start a session in GT7 (on track or in the pits)")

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
        if self._last_rx is not None and not self._lost and self.clock() - self._last_rx >= LOST_S:
            self._lost = True
            self.tell("PlayStation lost: no telemetry for %.0f s (menu, replay or network?)" % LOST_S
                      if self.listen is None else "No telemetry from the other app for %.0f s" % LOST_S)

    def run(self, stop, duration=None, status=True):
        started = self.clock()
        next_beat, next_status = started, started + STATUS_EVERY_S
        hinted = False
        rx_mark = rate_mark = (started, 0)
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
                self.not_found()
            if self.receive_once() and self.first_rx is None:
                self.first_rx = (self.clock(), self.stats["received"])
            if now - rate_mark[0] >= 1.0:
                self.rate_hz = (self.stats["received"] - rate_mark[1]) / (now - rate_mark[0])
                rate_mark = (now, self.stats["received"])
            self.check_quiet()
            self.check_relatch()
            if status and now >= next_status:
                rate = (self.stats["received"] - rx_mark[1]) / (now - rx_mark[0])
                upload = (", posted %d, dropped %d, upload failures %d" % (
                    self.up.stats["posted"], self.up.stats["dropped"], self.up.stats["post_failed"])
                    if getattr(self.up, "uploads", True) else "")
                self.say("received %.1f/s%s%s" % (
                    rate, upload, "; forward " + self.forward_summary() if self.forward else ""))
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


def _console_address(value):
    """--console as the dotted IPv4 address the console's packets come from."""
    try:
        return socket.getaddrinfo(value, None, socket.AF_INET, socket.SOCK_DGRAM)[0][4][0]
    except (OSError, ValueError):
        raise argparse.ArgumentTypeError(
            "%r is no address this device can reach: use the PlayStation's IP address" % value) from None


def _hostport(value):
    host, _, port = value.rpartition(":")
    try:
        port = int(port)
    except ValueError:
        raise argparse.ArgumentTypeError("use HOST:PORT") from None
    if not 1 <= port <= 65535 or not host.isascii() or any(c.isspace() for c in host):
        raise argparse.ArgumentTypeError("use HOST:PORT with an ASCII host and a port 1-65535")
    return (host or "127.0.0.1", port)


def _local_call(port, method, path, token=None, body=None, timeout=3.0):
    """(status, JSON or None) of this device's sender dashboard on `port`; OSError when none answers."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", "127.0.0.1:%d" % port)
        data = None if body is None else json.dumps(body).encode("utf-8")
        if token is not None:
            conn.putheader("X-Sender-Token", token)
        if data is not None:
            conn.putheader("Content-Type", "application/json")
        conn.putheader("Content-Length", str(len(data or b"")))
        conn.endheaders(data)
        resp = conn.getresponse()
        text = resp.read(SETTINGS_BODY).decode("utf-8", "replace")
        try:
            doc = json.loads(text) if resp.getheader("Content-Type", "").startswith("application/json") else None
        except ValueError:
            doc = None
        return resp.status, doc if doc is not None else text
    except http.client.HTTPException as exc:
        raise OSError(str(exc)) from None
    finally:
        conn.close()


def running_sender(port):
    """The settings of this user's racecast sender that serves its dashboard on this device's `port`,
    with its `mode`, or None when none answers there with the proof of its run file."""
    if not 0 < port <= 65535:
        return None
    secret = read_run_secret(port)
    if secret is None:
        return None
    nonce = secrets.token_hex(16)
    try:
        st, view = _local_call(port, "GET", "/settings?proof=" + nonce)
        st2, status = _local_call(port, "GET", "/status")
    except OSError:
        return None
    if st != 200 or st2 != 200 or not isinstance(view, dict) or not isinstance(status, dict) \
            or not isinstance(view.get("token"), str) or status.get("mode") not in ("practice", "event") \
            or not hmac.compare_digest(str(view.get("proof") or "").encode("utf-8", "replace"),
                                       run_proof(secret, nonce).encode("ascii")):
        return None                      # no sender of this user: nothing of this start goes there
    return dict(view, mode=status["mode"])


def _stop_running(port, wait=STOP_WAIT_S):
    """Ask the sender on this device's dashboard `port` to stop and wait until it is gone; None
    when none ran, else True when it stopped in time."""
    running = running_sender(port)
    if running is None:
        return None
    try:
        _local_call(port, "POST", "/quit", token=running["token"])
    except OSError:
        pass  # it may close the connection on its way out
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if running_sender(port) is None:
            return True
        time.sleep(0.1)
    return False


def _open_sender(args, up, forward, tell, stopped=False):
    """The Sender on its ports; after a stopped sender it waits for that one to free them."""
    deadline = time.monotonic() + (STOP_WAIT_S if stopped or args.replace else 0.0)
    while True:
        try:
            return Sender(up, console=args.console, listen=args.listen, forward=forward,
                          bind=args.bind, console_port=args.console_port,
                          receive_port=args.receive_port, tell=tell)
        except OSError as exc:
            if "no network interface" in str(exc) or time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


def _start_dashboard(args, up, sender, settings, path, poll=None, tui=None, saved=None):
    """The dashboard's feed and its Dashboard, or (None, None) when it is off or cannot serve;
    the TUI keeps the feed running without the page."""
    if args.no_dashboard and tui is None:
        return None, None
    feed, dash = DashboardFeed(up), None
    if not args.no_dashboard:
        dash = Dashboard(feed, args.dashboard_port, address=args.bind or default_bind(args.console),
                         sender=sender, up=up, poll=poll, out=_out, settings=settings, path=path, tui=tui,
                         saved=saved)
        if not dash.start(settings["lan"]):
            dash = None
            if tui is None:
                return None, None
    feed.start()
    sender.dash = feed
    return feed, dash


def _hold_after_end(poll, until, quit_asked=None, keys=None):
    """The broadcast ended this code: keep the dashboard and the Race Control state until Ctrl+C
    (or `until`, the end of --duration), so the page shows why."""
    _tell("Nothing goes to the broadcast any more. Register again on the invite page and run its new "
          "command. The dashboard stays open until you " + (keys or stop_keys()).rstrip(","))
    if poll is not None:
        poll.poll_once()
    while (until is None or time.monotonic() < until) and not (quit_asked is not None and quit_asked.is_set()):
        time.sleep(0.2)


def _wants_browser(args, tui):
    if tui is not None or args.no_browser:
        return False
    try:
        return sys.stdout.isatty()
    except (AttributeError, ValueError):
        return False


def _open_tui(speed_unit="kmh", temp_unit="c"):
    """The terminal dashboard on stdout, or None with a hint when stdout cannot show it."""
    try:
        tty = sys.stdout.isatty()
    except (AttributeError, ValueError):
        tty = False
    if not tty:
        _tell("--tui needs a terminal: stdout is not one, so the sender prints status lines")
        return None
    restore = _enable_vt()
    if restore is None:
        _tell("--tui off: this console does not take VT sequences, so the sender prints status lines")
        return None
    try:
        keys = sys.stdin.fileno() if sys.stdin.isatty() else None
    except (AttributeError, OSError, ValueError):
        keys = None
    tui = Tui(sys.stdout, speed_unit=speed_unit, temp_unit=temp_unit, utf8=_draws_utf8(sys.stdout), keys_fd=keys, restore_console=restore)
    atexit.register(tui.stop)
    return tui


def _exit_on_signals():
    """SIGTERM and SIGHUP end the sender through its finally, so the screen is restored; the old handlers."""
    def leave(signum, _frame):
        raise SystemExit(128 + signum)
    old = {}
    for name in ("SIGTERM", "SIGHUP"):
        signum = getattr(signal, name, None)
        if signum is not None and signal.getsignal(signum) is not signal.SIG_IGN:   # nohup stays nohup
            try:
                old[signum] = signal.signal(signum, leave)
            except (OSError, ValueError):
                pass   # not the main thread
    return old


def _restore_signals(old):
    for signum, handler in old.items():
        if handler is not None:   # None: a handler Python did not install, which it cannot put back
            signal.signal(signum, handler)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass  # an older or replaced stream keeps its settings
    parser = argparse.ArgumentParser(description="Send GT7 telemetry to a racecast relay.")
    parser.add_argument("--version", action="version", version="racecast-sender " + RELEASE)
    parser.add_argument("--url", help="ingest URL from the invite page; without --url and --code "
                                      "the sender only serves the dashboard (practice)")
    parser.add_argument("--code", help="your code from the invite page")
    parser.add_argument("--key", help="maintainer probe only: the probe key")
    parser.add_argument("--name", help="maintainer probe only: up to 32 ASCII letters, "
                                       "digits, spaces, _ . -")
    parser.add_argument("--console", type=_console_address, help="PlayStation IP, only when the sender does not find "
                                          "it by itself")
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
    parser.add_argument("--tui", action="store_true",
                        help="show the dashboard full screen in this terminal (a-Shell, Termux, "
                             "Windows Terminal)")
    parser.add_argument("--units", choices=UNITS,
                        help="units of the dashboards: km/h and C, or mph and F (default metric, "
                             "or the saved setting)")
    parser.add_argument("--speed-unit", choices=SPEED_UNITS,
                        help="speed in km/h or mph, over --units and the saved setting")
    parser.add_argument("--temp-unit", choices=TEMP_UNITS,
                        help="temperature in C or F, over --units and the saved setting")
    parser.add_argument("--stop", action="store_true",
                        help="stop the sender that runs on this device, then end")
    parser.add_argument("--replace", action="store_true",
                        help="kept for older commands: every start stops the sender that runs on this device")
    parser.add_argument("--no-browser", action="store_true",
                        help="do not open the dashboard in the browser at start")
    parser.add_argument("--update", action="store_true",
                        help="install a newer release of the sender, then end: the joined event's release, "
                             "else the latest on GitHub")
    parser.add_argument("--no-update-check", action="store_true",
                        help="do not ask GitHub for a newer sender (also RACECAST_UPDATE_CHECK=0)")
    parser.add_argument("--verbose", action="store_true",
                        help="print every message, with addresses, counts and errors, not only the plain lines")
    args = parser.parse_args(argv)
    args.argv = list(sys.argv[1:] if argv is None else argv)
    global _out
    prev, _out = _out, Output(verbose=args.verbose or args.check)
    try:
        return _main(parser, args)
    finally:
        _out = prev


def _main(parser, args):
    global _say_sink
    if args.tui and args.check:
        parser.error("--tui and --check do not combine: the check prints its own result")
    if args.listen is not None and args.forward is not None:
        parser.error("--listen and --forward do not combine: the other app already receives")
    if args.no_dashboard and args.dashboard_lan:
        parser.error("--no-dashboard and --dashboard-lan do not combine")
    if not 0 <= args.dashboard_port <= 65535:
        parser.error("--dashboard-port takes a port 0-65535")
    if args.stop and args.replace:
        parser.error("--stop and --replace do not combine")
    if args.stop:
        stopped = _stop_running(args.dashboard_port)
        if stopped is None:
            _tell("No racecast sender runs on this device (dashboard port %d)" % args.dashboard_port)
            return 1
        _tell("The running sender stopped" if stopped else "The running sender did not stop in time")
        return 0 if stopped else 1
    if args.update:
        return _update_now(args)
    remove_old_copy()
    stopped = None
    if args.replace or not (args.check or args.no_dashboard):
        stopped = _stop_running(args.dashboard_port)   # a start always starts: an earlier run makes room
    if stopped is False:
        _tell("A sender that ran before does not stop. " + fresh_start())
        return 2
    if stopped:
        _tell("The sender that was still running is stopped. Starting this one")
    path = settings_path()
    saved = load_settings(path)
    unit_set = UNIT_SETS.get(args.units, (None, None))
    speed_unit = args.speed_unit or unit_set[0] or saved.get("speed_unit") or "kmh"
    temp_unit = args.temp_unit or unit_set[1] or saved.get("temp_unit") or "c"
    forward = args.forward
    if forward is None and saved.get("forward"):
        if args.listen is not None:
            _say("saved forward targets are off: --listen reads another app's packets")
        else:
            forward = []
            for value in saved["forward"]:
                try:
                    forward.append(_hostport(value))
                except argparse.ArgumentTypeError:
                    _say("saved forward target %r skipped: not HOST:PORT" % value)
                    _tell("The saved app address %s is not valid, so it is skipped" % value)
    lan = args.dashboard_lan or (saved.get("lan", False) and not args.no_dashboard)
    tell = _quiet if args.check else _tell
    practice = not any((args.url, args.code, args.key, args.name, args.check))
    if practice:
        if args.no_dashboard and not args.tui:
            parser.error("pass --url and --code from the invite page: without them the sender only "
                         "serves the dashboard, and --no-dashboard turns that off")
        up = EventSwitch(tell=tell)
    else:
        if not args.url:
            parser.error("pass --url from the invite page with --code, --key, --name or --check")
        if args.code:
            if args.key or args.name:
                parser.error("--code already names you: leave out --key and --name")
            up = Uploader(args.url, code=args.code, tell=tell)
        else:
            if not args.key or not args.name:
                parser.error("pass --code from the invite page (or --key and --name for a probe)")
            if not NAME.match(args.name):
                parser.error("--name takes up to 32 ASCII letters, digits, spaces, _ . -")
            up = Uploader(args.url, args.key, args.name, tell=tell)
    try:
        sender = _open_sender(args, up, forward, tell, stopped=bool(stopped))
    except OSError as exc:
        port = args.listen if args.listen is not None else args.receive_port
        _say(f"cannot receive on UDP {port}: {exc}. Another app on this device may own "
             "the port: use --listen with its forwarding, or run the sender on another device")
        if "no network interface" in str(exc):
            tell("The sender cannot start: this device is on no network")
        elif running_sender(args.dashboard_port) is not None:
            tell("The sender cannot start: a sender that ran before still holds its place. " + fresh_start())
        else:
            tell("The sender cannot start: another app on this device uses UDP port %d" % port)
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
    tui = _say_sink = _open_tui(speed_unit, temp_unit) if args.tui else None
    ingest_status = status_url(args.url) if args.code else None
    poll = RaceControlPoll(ingest_status, args.code, up) if ingest_status else None
    settings = {"speed_unit": speed_unit, "temp_unit": temp_unit, "lan": lan, "forward": [_target(t) for t in sender.forward]}
    feed, dash = _start_dashboard(args, up, sender, settings, path, poll=poll, tui=tui, saved=saved)
    if practice:
        def forget():
            forget_event(path, saved)
        up.on_end = dash.forget_event if dash is not None else forget
        if saved.get("event") and event_expired(saved["event"], time.time()):
            up.on_end()
            saved.pop("event", None)
            _tell("The event you joined is older than 36 hours, so the sender forgot it")
    stop, closing = threading.Event(), threading.Event()   # closing ends the Race Control poll
    quit_asked = threading.Event()             # a --stop or --replace on this device
    finished = threading.Event()
    updated = []
    if dash is not None:
        def free_ports():
            if not finished.wait(QUIT_GRACE_S):
                closing.set()
                dash.close()
                feed.stop()
                sender.close()

        def quit_run():
            _tell("Stopping: a new start or Stop sender ended this run")
            quit_asked.set()
            stop.set()
            threading.Thread(target=free_ports, name="free-ports", daemon=True).start()
        dash.on_quit = quit_run

        def restart(version):
            updated.append(version)
            hold_for_page()
            quit_asked.set()
            stop.set()
        dash.on_updated = restart

    def event_release():
        joined = run_event(up, poll)
        return (False, None) if joined is None else (True, joined[2].release)

    check = UpdateCheck(event=event_release,
                        enabled=not args.no_update_check and os.environ.get(UPDATE_ENV) != "0")
    if dash is not None:
        dash.update = check
    if check.enabled:
        how = ("Settings, Sender installs it" if dash is not None and tui is None
               else "start the sender with --update to install it")
        up.update_how = how
        threading.Thread(target=check.run, args=(closing, how), name="update-check", daemon=True).start()
    poster = None
    tui_stop, signals = threading.Event(), {}
    keys = stop_keys(page=dash is not None and tui is None)
    try:
        try:
            if practice:
                event = saved.get("event")
                if event and dash is not None and dash._joins() and dash.rejoin(event):
                    _tell(f"started: {keys} to stop")
                else:
                    _tell(f"practice: no upload, nothing goes to the broadcast. {keys[0].upper() + keys[1:]} to stop")
                    if event:
                        _tell("A joined event is saved: the dashboard's Settings show it when the sender runs "
                              "without --tui and with its page")
                if args.listen is not None:
                    _say("listening on UDP %d, no heartbeat" % args.listen)
            else:
                poster = threading.Thread(target=up.run, args=(stop,), daemon=True)
                poster.start()
                _say("sending %sto %s%s" % ("as %r " % args.name if args.name else "", args.url,
                                                 " (listening, no heartbeat)" if args.listen is not None else ""))
                _tell(f"started: {keys} to stop")
            if poll is not None:
                threading.Thread(target=poll.run, args=(closing,), name="race-control", daemon=True).start()
            if dash is not None and _wants_browser(args, tui):
                _open_url("http://127.0.0.1:%d/" % dash.port)
                if _on_ios():
                    start_reopen("http://127.0.0.1:%d/" % dash.port, stop)
            if tui is not None:
                signals = _exit_on_signals()
                tui.start()
                tui.follow(feed.snapshot, tui_stop, busy=lambda: up.queued() > MAX_BATCH)
            started = time.monotonic()
            sender.run(stop, duration=args.duration, status=tui is None)
            if getattr(up, "ended", None) and dash is not None:
                _hold_after_end(poll, None if args.duration is None else started + args.duration, quit_asked, keys)
        except KeyboardInterrupt:
            stop.set()
        try:
            if poster is not None or (practice and up.event_view()["joined"]):
                if tui is not None:
                    _tell("stopping: sending the last packets")
                if not (flush(up, poster) if poster is not None else up.flush()):
                    _say("the last upload still runs: packets still queued are not sent")
        except KeyboardInterrupt:
            pass  # a second Ctrl+C skips the flush
    finally:
        for signum in signals:
            signal.signal(signum, signal.SIG_IGN)
        stop.set()
        closing.set()
        tui_stop.set()
        if practice:
            up.close()
        if tui is not None:
            tui.stop()
            _say_sink = None
        if dash is not None:
            dash.close()
        if feed is not None:
            feed.stop()
        sender.close()
        _restore_signals(signals)
        finished.set()
    _tell("stopped")
    if practice:
        _say("stopped: received %d" % sender.stats["received"])
    else:
        _say("stopped: received %d, posted %d batches, dropped %d" % (
            sender.stats["received"], up.stats["posted"], up.stats["dropped"]))
    if updated:
        event = run_event(up, poll)
        return _start_updated(updated[0], args.argv, code=event[1] if event else None)
    return 0


def _start_updated(version, argv, code=None):
    """Start the updated sender with this run's command and current code, or ask the driver to."""
    command = restart_command(argv, code=code)
    try:
        _tell("Updated to %s: the sender starts again" % shown_version(version))
        if relaunch(command):
            return 0
    except OSError as exc:
        _say("the updated sender did not start: %s" % _why(exc))
    _tell("Updated to %s, but it did not start. %s" % (shown_version(version), restart_hint()))
    return 0


def _update_now(args, make_check=UpdateCheck, poll_opener=None):
    """--update: install the release the joined event runs, else the latest; then end."""
    event = (args.url, args.code) if args.url and args.code else None
    if event is None:
        saved = load_settings(settings_path()).get("event")
        if saved and not event_expired(saved, time.time()):
            event = (saved["url"], saved["code"])
    relay, status = None, None
    if event is not None:
        poll = RaceControlPoll(status_url(event[0]), event[1], None, opener=poll_opener)
        poll.poll_once()
        relay, status = poll.release, poll.status
    check = make_check(event=lambda: (event is not None, relay))
    if not check.enabled:
        _tell("This copy of the sender (%s) cannot update itself: download it again" % RELEASE)
        return 1
    if event is None:
        check.check_once()
    target, _joined = check.available()
    if target is None:
        if event is not None and status != 200:
            _tell("The event's broadcast did not answer: try again while it runs" if not status else
                  "The event no longer takes your code: get a new command from the invite page")
            return 1
        if event is not None and release_key(relay) is None:
            _tell("The event's broadcast names no release to update to")
        elif check.view()["failed"]:
            _tell("GitHub did not answer: %s" % check.view()["failed"])
            return 1
        else:
            _tell("racecast-sender v%s is up to date" % RELEASE)
        return 0
    ok, message = check.install()
    if not ok:
        return 1
    _tell("Installed racecast-sender v%s. Start the sender again to use it" % target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
