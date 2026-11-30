#!/usr/bin/env python3
"""GT7 telemetry: pure packet parsing + the derived-metrics engine.

No sockets: the relay owns the UDP thread and feeds decrypted packets here. All
functions are deterministic (timestamps are injected) so the engine is unit-tested
without a console. Offsets follow the community packet layout ('A' base, 'B'/'~'
extended, #711); tools/gt7-telemetry-probe.py checks them against a live console and
tests/test_gt7_fixture.py pins them with real packets. See the design spec.
"""
import json
import logging
import math
import os
import struct
import threading
import time
from collections import deque, namedtuple

# The relay's telemetry logger: one line per finished lap says whether it became
# the reference, counted, or why it was rejected (why the delta is not up yet).
LOG = logging.getLogger("racecast.relay.telemetry")
_SILENT = logging.getLogger("racecast.relay.telemetry.silent")
_SILENT.disabled = True

# Packet 'A' field offsets (little-endian).
OFF_MAGIC = 0x00
OFF_POS = 0x04          # car position x/y/z, metres (float x3)
OFF_RPM = 0x3C          # engine rpm (float)
OFF_CLUTCH_ENGAGEMENT = 0xF8  # clutch engagement 0..1 (float)
OFF_GEAR_RATIOS = 0x104       # forward gear ratios 1..8 (float x8, 0 = no gear)
OFF_PACKET_ID = 0x70          # packet sequence number (int32), +1 per packet
OFF_WHEEL_RPS = 0xA4          # wheel angular velocity FL, FR, RL, RR (float x4, rad/s)
OFF_TYRE_RADIUS = 0xB4        # tyre radius FL, FR, RL, RR (float x4, m)
WHEELS = ("FL", "FR", "RL", "RR")
# Slip limits sit outside the slip measured in normal driving; derivation: wiki Telemetry.
SLIP_MIN_SPEED_MPS = 15.0
LOCKUP_FLOOR = 0.70
WHEELSPIN_CEILING = 1.25
SLIP_EVENT_MIN_S = 0.1
OFF_GEAR = 0x90         # low nibble = current gear (uint8)
OFF_SPEED = 0x4C        # metres/second (float)
OFF_FUEL_LEVEL = 0x44   # litres in tank (float)
OFF_FUEL_CAP = 0x48     # tank capacity (float)
OFF_TYRE_FL = 0x60      # tyre surface temp, °C (float x4)
OFF_TYRE_FR = 0x64
OFF_TYRE_RL = 0x68
OFF_TYRE_RR = 0x6C
OFF_LAP = 0x74          # current lap (int16)
OFF_BEST_MS = 0x78      # best lap time, ms (int32; -1 = none)
OFF_LAST_MS = 0x7C      # last lap time, ms (int32; -1 = none)
OFF_DAY_PROGRESSION = 0x80  # time of day on track, ms since midnight (int32)
OFF_RACE_POSITION = 0x84  # own race position (int16; -1 = no session)
OFF_CAR_COUNT = 0x86      # number of cars (int16; -1 = no session)
OFF_FLAGS = 0x8E        # simulator flags (uint16 bitfield)
OFF_THROTTLE = 0x91     # 0-255 (uint8)
OFF_BRAKE = 0x92        # 0-255 (uint8)
OFF_CAR_ID = 0x124      # car id, named by gt7_cars (int32; base packet, #713)
# Extended fields, only in the longer packet types (#711). Packet 'B' adds the
# steering and motion floats, '~' adds the driver's pedal input on top.
OFF_STEER = 0x128       # steering wheel angle, radians, positive = left (float)
OFF_SWAY = 0x130        # lateral acceleration (float)
OFF_HEAVE = 0x134       # vertical acceleration (float)
OFF_SURGE = 0x138       # longitudinal acceleration, negative = braking (float)
OFF_THROTTLE_INPUT = 0x13C  # driver throttle input before assists, 0-255 (uint8)
OFF_BRAKE_INPUT = 0x13D     # driver brake input before assists, 0-255 (uint8)

# Simulator flag bits, the subset we use.
FLAG_ON_TRACK = 1 << 0
FLAG_PAUSED = 1 << 1
FLAG_LOADING = 1 << 2   # loading / processing (menu / replay transitions)

# Trace buffer (throttle/brake).
TRACE_WINDOW_S = 15.0
TRACE_MIN_DT = 1.0 / 30      # decimate 60 Hz -> ~30 Hz

TYRE_AVG_WINDOW_S = 30.0

# Delta trend: which way the gap to best is moving.
DELTA_TREND_WINDOW_S = 1.5    # compare current delta vs this-many-seconds-ago
DELTA_TREND_DEADBAND = 0.02   # s; |change| below this reads as "flat" (anti-jitter)

# A lap only becomes a completed/reference lap if it was opened AT a lap-change
# edge (not the first accumulator, which starts mid-lap when the relay connects
# while the driver is already on track) AND ran a plausible minimum length. This
# stops a partial "connect mid-lap" lap or a menu/out-lap blip (lapCount -> 0/-1)
# from being installed as the reference and permanently corrupting delta/predicted.
MIN_LAP_S = 5.0           # seconds, a loose floor below any real circuit lap
MIN_LAP_DIST = 100.0      # metres; started_at_boundary is the primary guard, so these
                          # two only drop the shortest blips that slip through clean
# Cap the per-lap distance/time sample list so a same-lap packet flood (lap held
# constant, distance forced up) cannot grow it without bound. Normal laps decimate
# to a few hundred samples; a lap that exceeds the cap is bogus and marked unclean.
SAMPLE_MIN_DIST = 4.0     # metres between retained samples
MAX_SAMPLES = 10000       # 40 km at 4 m spacing; the longest GT7 layout (Special Stage
                          # Route X, ~30.3 km) must stay well inside the cap

SESSION_JUMP_M = 500.0    # metres between on-track positions that only a new track explains
POINT_STEP_M = 20.0       # metres between kept positions (track recognition)
MIN_TRACK_POINTS = 10     # fewest points a lap needs to name or learn a track
GT7_TIME_WINDOW_S = 3.0   # GT7 updates last_ms shortly after the line
MAX_PACKET_GAP_S = 2.0
MAX_POINTS = int(MAX_SAMPLES * SAMPLE_MIN_DIST / POINT_STEP_M)  # same distance ceiling as samples

# A pit (in/out) lap is not representative: its time is inflated by the pit-lane
# transit and the stationary service, and a refuel makes its fuel delta negative.
# GT7 sends no pit flag, so we derive one: a sustained standstill (the car must
# stop in the box for ANY service, incl. tyre-only) OR fuel rising during the lap
# (a refuel). Such a lap is excluded from the reference and the time/fuel averages.
STOPPED_SPEED_MPS = 0.5   # at/below this the car counts as stationary
PIT_STOP_MIN_S = 2.0      # cumulative standstill (s) that marks a pit lap
FUEL_RISE_L = 0.05        # litres; fuel_end above fuel_start by this = a refuel


def repeated_time_matches(last_ms, duration, packet_gap):
    """A tied reported time must fit the observed lap's two sampled boundaries.

    This is a conservative receiver-clock check, not an independent GT7 timer.
    Each boundary can be uncertain by one observed packet interval, plus the
    reported timer's millisecond rounding. A stale, different lap stays unknown.
    """
    return (isinstance(last_ms, int) and last_ms > 0
            and math.isfinite(duration) and math.isfinite(packet_gap)
            and 0 < packet_gap <= MAX_PACKET_GAP_S
            and abs(last_ms / 1000.0 - duration) <= 2 * packet_gap + .001)


def reported_lap_time(pkt, before, deadline, now, next_lap, car_id, repeated):
    """Changed values settle immediately; compatible ties wait the whole window."""
    if pkt.last_ms <= 0:
        return None
    if pkt.last_ms != before:
        return pkt.last_ms / 1000.0 if now <= deadline else None
    if (repeated and deadline <= now <= deadline + MAX_PACKET_GAP_S
            and pkt.lap == next_lap and pkt.car_id == car_id
            and pkt.on_track and not pkt.paused and not pkt.loading):
        return pkt.last_ms / 1000.0
    return None


GT7Packet = namedtuple("GT7Packet", [
    "speed_mps", "fuel_level", "fuel_capacity", "tyre_temp",
    "throttle", "brake", "lap", "best_ms", "last_ms", "day_ms",
    "flags", "on_track", "paused", "loading",
    "car_id",
    "steer_rad", "sway", "heave", "surge", "throttle_input", "brake_input",
    "gear", "rpm", "pos_x", "pos_y", "pos_z", "race_position", "car_count",
    "clutch_engagement", "gear_ratios", "packet_id", "wheel_rps", "tyre_radius", "slip",
], defaults=(None,) * 20)   # None when the packet is too short to carry the field


def session_boundary(lap_num, lap, last_best_ms, best_ms, last_car_id=None, car_id=None,
                     left_at=None, on_track=False, pos=None):
    """How a new GT7 session starts between the previous packet and this one, or None.
    GT7 sends no session-change event, so it is derived: "line" when the lap counter
    goes below `lap_num` or the best lap clears to -1; "mid-lap" on a car change, or
    when, without a best lap, the car reappears on track at `pos` more than
    SESSION_JUMP_M from `left_at`, where it left the track (a track change)."""
    if last_car_id is not None and car_id is not None and last_car_id != car_id:
        return "mid-lap"
    if lap < lap_num:
        return "line"
    if last_best_ms is not None and last_best_ms > 0 and best_ms == -1:
        return "line"
    if on_track and best_ms <= 0 and left_at is not None and pos is not None \
            and math.dist(left_at, pos) > SESSION_JUMP_M:
        return "mid-lap"
    return None


def _opt_float(plain, off):
    return struct.unpack_from("<f", plain, off)[0] if len(plain) >= off + 4 else None


def _opt_int(plain, off):
    return struct.unpack_from("<i", plain, off)[0] if len(plain) >= off + 4 else None


def _opt_byte(plain, off):
    return plain[off] if len(plain) > off else None


def parse_packet(plain):
    """Parse a decrypted packet buffer of any type into a GT7Packet. Fields the
    packet type does not carry are None."""
    flags = struct.unpack_from("<H", plain, OFF_FLAGS)[0]
    position, cars = struct.unpack_from("<hh", plain, OFF_RACE_POSITION)
    cars = cars if cars > 0 else None
    position = position if cars is not None and 1 <= position <= cars else None
    return GT7Packet(
        speed_mps=struct.unpack_from("<f", plain, OFF_SPEED)[0],
        fuel_level=struct.unpack_from("<f", plain, OFF_FUEL_LEVEL)[0],
        fuel_capacity=struct.unpack_from("<f", plain, OFF_FUEL_CAP)[0],
        tyre_temp=(
            struct.unpack_from("<f", plain, OFF_TYRE_FL)[0],
            struct.unpack_from("<f", plain, OFF_TYRE_FR)[0],
            struct.unpack_from("<f", plain, OFF_TYRE_RL)[0],
            struct.unpack_from("<f", plain, OFF_TYRE_RR)[0],
        ),
        throttle=plain[OFF_THROTTLE],
        brake=plain[OFF_BRAKE],
        lap=struct.unpack_from("<h", plain, OFF_LAP)[0],
        best_ms=struct.unpack_from("<i", plain, OFF_BEST_MS)[0],
        last_ms=struct.unpack_from("<i", plain, OFF_LAST_MS)[0],
        day_ms=struct.unpack_from("<i", plain, OFF_DAY_PROGRESSION)[0],
        flags=flags,
        on_track=bool(flags & FLAG_ON_TRACK),
        paused=bool(flags & FLAG_PAUSED),
        loading=bool(flags & FLAG_LOADING),
        car_id=_opt_int(plain, OFF_CAR_ID),
        steer_rad=_opt_float(plain, OFF_STEER),
        sway=_opt_float(plain, OFF_SWAY),
        heave=_opt_float(plain, OFF_HEAVE),
        surge=_opt_float(plain, OFF_SURGE),
        throttle_input=_opt_byte(plain, OFF_THROTTLE_INPUT),
        brake_input=_opt_byte(plain, OFF_BRAKE_INPUT),
        gear=plain[OFF_GEAR] & 0x0F,
        rpm=struct.unpack_from("<f", plain, OFF_RPM)[0],
        pos_x=struct.unpack_from("<f", plain, OFF_POS)[0],
        pos_y=struct.unpack_from("<f", plain, OFF_POS + 4)[0],
        pos_z=struct.unpack_from("<f", plain, OFF_POS + 8)[0],
        race_position=position, car_count=cars,
        clutch_engagement=_opt_float(plain, OFF_CLUTCH_ENGAGEMENT),
        gear_ratios=tuple(_opt_float(plain, OFF_GEAR_RATIOS + 4 * i) for i in range(8))
        if len(plain) >= OFF_GEAR_RATIOS + 32 else None,
        packet_id=_opt_int(plain, OFF_PACKET_ID),
        **wheel_fields(plain),
    )


def wheel_fields(plain):
    """Wheel rotation, tyre radius and the slip ratio per wheel; slip is None below
    SLIP_MIN_SPEED_MPS or when a value is not finite."""
    if len(plain) < OFF_TYRE_RADIUS + 16:
        return {}
    rps = struct.unpack_from("<4f", plain, OFF_WHEEL_RPS)
    radius = struct.unpack_from("<4f", plain, OFF_TYRE_RADIUS)
    speed = struct.unpack_from("<f", plain, OFF_SPEED)[0]
    slip = None
    if math.isfinite(speed) and speed >= SLIP_MIN_SPEED_MPS:
        slip = tuple(abs(w) * r / speed for w, r in zip(rps, radius, strict=True))
        if not all(math.isfinite(s) for s in slip):
            slip = None
    return {"wheel_rps": rps, "tyre_radius": radius, "slip": slip}


class SlipEvents:
    """Lock-ups (a braked wheel below LOCKUP_FLOOR) and wheelspin (a wheel under throttle
    above WHEELSPIN_CEILING) that last at least SLIP_EVENT_MIN_S. Feed packets in order;
    close() ends open events and returns every finished one since the last close()."""

    def __init__(self):
        self._open = {}
        self._done = []

    def update(self, pkt, t):
        slip = pkt.slip if pkt.on_track and not pkt.paused else None
        for i, wheel in enumerate(WHEELS):
            kind = None
            if slip is not None:
                if pkt.brake > 0 and slip[i] < LOCKUP_FLOOR:
                    kind = "lockup"
                elif pkt.throttle > 0 and slip[i] > WHEELSPIN_CEILING:
                    kind = "wheelspin"
            event = self._open.get(wheel)
            if event is not None and event["kind"] != kind:
                self._finish(wheel, t)
                event = None
            if kind is None:
                continue
            if event is None:
                self._open[wheel] = {"kind": kind, "wheel": wheel, "start_s": t, "extreme": slip[i]}
            else:
                pick = min if kind == "lockup" else max
                event["extreme"] = pick(event["extreme"], slip[i])

    def _finish(self, wheel, t):
        event = self._open.pop(wheel)
        event["duration_s"] = t - event["start_s"]
        if event["duration_s"] >= SLIP_EVENT_MIN_S - 1e-9:
            self._done.append(event)

    def close(self, t):
        for wheel in list(self._open):
            self._finish(wheel, t)
        done, self._done = sorted(self._done, key=lambda e: e["start_s"]), []
        return done

    def finished(self):
        """The events finished since the last close(), without ending the open ones."""
        return sorted(self._done, key=lambda e: e["start_s"])

    def state(self):
        return {"open": {w: dict(e) for w, e in self._open.items()}, "done": [dict(e) for e in self._done]}

    def restore(self, state):
        self._open = {w: dict(e) for w, e in state["open"].items()}
        self._done = [dict(e) for e in state["done"]]


# ---- heartbeat policy: which byte to send, and when (#711) ----
# The console streams while it gets a heartbeat at least every ~16 s, in the format
# the heartbeat byte asked for. A running stream keeps its format though: a '~'
# heartbeat into a live 'A' stream (left over from another tool, or a relay that ran
# before #711) just keeps 'A' alive. The stream only restarts in a new format after it
# lapsed, ~8 s after the last heartbeat (verified live on a PS5).
HEARTBEAT = b"~"
HEARTBEAT_INTERVAL_S = 10.0
HEARTBEAT_LAPSE_GAP_S = 2.0    # packets stopped this long = the stream has lapsed
HEARTBEAT_LAPSE_MAX_S = 30.0   # stop waiting if the stream never lapses


class HeartbeatPolicy:
    """Decides when to send the heartbeat. Pure: the relay feeds it packet types and
    the clock, and sends whatever due() returns.

    States: "request" sends HEARTBEAT every interval. The first packet of another
    type moves to "lapse": heartbeats stop until the stream has been quiet for
    HEARTBEAT_LAPSE_GAP_S, then "~" is requested at once. The switch is tried ONCE:
    if the console still answers in another format, the policy stays in "request"
    and keeps that stream alive rather than cutting telemetry again."""

    def __init__(self, want=HEARTBEAT):
        self.want = want
        self.state = "request"
        self._want_kind = want.decode("ascii")
        self._last_sent = None
        self._last_rx = None
        self._lapse_since = None
        self._tried = False

    def on_packet(self, kind, now):
        self._last_rx = now
        if kind == self._want_kind or self._tried or self.state != "request":
            return
        self._tried = True
        self.state = "lapse"
        self._lapse_since = now
        LOG.info("console streams packet type %r, pausing the heartbeat once to "
                 "switch it to %r", kind, self._want_kind)

    def due(self, now):
        """The heartbeat bytes to send now, or None."""
        if self.state == "lapse":
            if now - self._last_rx >= HEARTBEAT_LAPSE_GAP_S:
                LOG.info("telemetry stream lapsed, requesting packet type %r",
                         self._want_kind)
            elif now - self._lapse_since >= HEARTBEAT_LAPSE_MAX_S:
                LOG.warning("telemetry stream did not lapse within %.0f s, keeping "
                            "its packet type", HEARTBEAT_LAPSE_MAX_S)
            else:
                return None
            self.state = "request"
            self._last_sent = None
        if self._last_sent is None or now - self._last_sent >= HEARTBEAT_INTERVAL_S:
            self._last_sent = now
            return self.want
        return None


def _finite(value, fallback):
    return value if value is None or math.isfinite(value) else fallback


def _sanitize(pkt, last):
    """`pkt` with every NaN/inf float replaced by `last`'s reading, else 0.0 for a
    base field and None for an extended one. The engine accumulates these floats,
    and round() in format_snapshot raises on a non-finite value."""
    def keep(name, default):
        prev = getattr(last, name) if last is not None else default
        return _finite(getattr(pkt, name), prev)
    prev_tyres = last.tyre_temp if last is not None else (0.0, 0.0, 0.0, 0.0)
    return pkt._replace(
        speed_mps=keep("speed_mps", 0.0),
        fuel_level=keep("fuel_level", 0.0),
        fuel_capacity=keep("fuel_capacity", 0.0),
        tyre_temp=tuple(_finite(pkt.tyre_temp[i], prev_tyres[i]) for i in range(4)),
        steer_rad=keep("steer_rad", None),
        sway=keep("sway", None),
        heave=keep("heave", None),
        surge=keep("surge", None),
        rpm=keep("rpm", 0.0),
        clutch_engagement=keep("clutch_engagement", None),
        pos_x=keep("pos_x", 0.0),
        pos_y=keep("pos_y", 0.0),
        pos_z=keep("pos_z", 0.0),
    )


class _LapAccumulator:
    """Accumulates time + distance samples within one lap.

    started_at_boundary is False for the first accumulator (opened mid-lap when
    the relay connects), True for accumulators opened at a real lap-change edge.
    Only the latter may become a completed/reference lap (see _finalise_lap)."""
    __slots__ = ("t0", "elapsed", "distance", "samples", "clean", "last_t",
                 "fuel_start", "fuel_end", "fuel_burn", "started_at_boundary", "pit", "stopped_s",
                 "why", "reasons", "top_speed", "points", "next_point_m", "max_packet_gap_s")

    def __init__(self, now, started_at_boundary=False):
        self.t0 = now
        self.elapsed = 0.0
        self.distance = 0.0
        self.samples = [(0.0, 0.0)]   # (distance, time) pairs, monotonic in distance
        self.clean = True
        self.last_t = now
        self.fuel_start = None
        self.fuel_end = None
        self.fuel_burn = 0.0          # litres burned: decreases only, a refuel never cancels it
        self.started_at_boundary = started_at_boundary
        self.pit = False
        self.stopped_s = 0.0
        self.why = None               # first reason retained for legacy consumers
        self.reasons = []
        self.top_speed = 0.0
        self.points = []              # (x, z) every POINT_STEP_M (track recognition)
        self.next_point_m = 0.0
        self.max_packet_gap_s = 0.0

    def _reject(self, why, pit=False):
        if pit:
            self.pit = True
        else:
            self.clean = False
        if why not in self.reasons:
            self.reasons.append(why)
        if self.why is None:
            self.why = why

    def add(self, pkt, now):
        dt = now - self.last_t
        self.last_t = now
        if dt <= 0:
            return
        if dt > MAX_PACKET_GAP_S:     # a long gap makes the lap time unreliable
            self._reject("data gap over 2 s")
            return
        self.max_packet_gap_s = max(self.max_packet_gap_s, dt)
        if pkt.paused or pkt.loading or not pkt.on_track:
            self._reject("paused, loading or off track")
            return
        if pkt.speed_mps > self.top_speed:
            self.top_speed = pkt.speed_mps
        self.elapsed += dt
        self.distance += max(0.0, pkt.speed_mps) * dt
        if (pkt.pos_x is not None and self.distance >= self.next_point_m
                and len(self.points) < MAX_POINTS):
            self.points.append((pkt.pos_x, pkt.pos_z))
            self.next_point_m = self.distance + POINT_STEP_M
        if pkt.speed_mps < STOPPED_SPEED_MPS:             # standstill in the pit box
            self.stopped_s += dt
            if self.stopped_s >= PIT_STOP_MIN_S:
                self._reject("pit lap: standstill", pit=True)
        if self.distance >= self.samples[-1][0] + SAMPLE_MIN_DIST:
            if len(self.samples) >= MAX_SAMPLES:
                self._reject("sample flood")  # bogus/flooded lap: cap memory, drop the lap
                return
            self.samples.append((self.distance, self.elapsed))
        if self.fuel_start is None:
            self.fuel_start = pkt.fuel_level
        if self.fuel_end is not None and pkt.fuel_level < self.fuel_end:
            self.fuel_burn += self.fuel_end - pkt.fuel_level
        self.fuel_end = pkt.fuel_level
        if self.fuel_end > self.fuel_start + FUEL_RISE_L:  # refuel = pit lap
            self._reject("pit lap: refuel", pit=True)


def _official_times():
    return {"pending": None, "best": None, "ref": None, "correction": 0.0}


class TelemetryEngine:
    """Consumes GT7Packets (timestamp injected) and derives lap/delta/predicted.

    Lap detection uses the packet lap counter; menu/replay/paused activity never
    finalises a lap. The reference is
    the fastest clean completed lap, stored as time-vs-distance samples.
    """

    # What lap records depend on, carried by resume_state(); every other attribute
    # feeds only the HUD or is wiring.
    RESUMED_ATTRS = ("session", "_lap_num", "_last", "_acc", "_ref", "_lap_time_sum",
                     "_lap_time_n", "_lap_fuel_sum", "_lap_fuel_n", "_session_dist_m",
                     "_top_speed", "_track_pos", "_left_track")

    def __init__(self, log_laps=True):
        self._log = LOG if log_laps else _SILENT   # analysis copies must not repeat the HUD verdicts
        self._official = _official_times()       # GT7's own lap times for the HUD best/average
        self._last = None                 # last GT7Packet
        self._track_pos = None            # (x, z) of the last on-track packet
        self._left_track = False          # an off-track packet came after it
        self._lap_num = None
        self._acc = None                  # current _LapAccumulator
        self._ref = None                  # reference (best) lap: {"time": s, "samples": [...]}
        self._lap_time_sum = 0.0  # Σ admitted clean lap durations (s), whole session
        self._lap_time_n = 0
        self._lap_fuel_sum = 0.0  # Σ admitted clean lap fuel burns (L), whole session
        self._lap_fuel_n = 0
        self._session_dist_m = 0.0    # Σ on-track distance driven this session (m)
        self._trace = deque()     # (t, throttle01, brake01), decimated + windowed
        self._trace_last_t = None
        self._tyre_hist = deque()     # (t, (fl,fr,rl,rr)) over TYRE_AVG_WINDOW_S
        self._top_speed = 0.0
        self._delta_hist = deque()    # (t, delta) over DELTA_TREND_WINDOW_S; cleared per lap
        self.session = 1
        self.on_lap = None            # callable(dict) per closed lap; the recording exporter sets it
        self.track_db = None    # gt7_tracks.TrackDB, or None (no track recognition)
        self.track = None       # picked or recognised layout, or {"candidates": [...]}
        self.track_pick = None  # the producer's layout for the event, or None
        self.track_check = None  # with a pick: what recognition named this session
        self._track_miss_logged = False   # the "no match" line is logged once per session

    def set_track_pick(self, info):
        """Name the track from the first packet as `info` ({id, track, layout, reverse});
        None returns to recognition. Recognition still runs as a cross-check, and what it
        already named this session is kept."""
        if self.track_pick is None:
            recognised = self.track if self.track and "id" in self.track else None
        else:
            recognised = self.track_check
        self.track_pick = None if info is None else {
            k: info[k] for k in ("id", "track", "layout", "reverse")}
        self.track_check = recognised
        self.track = self._picked_track() or (dict(recognised) if recognised else None)

    def _picked_track(self):
        return None if self.track_pick is None else dict(self.track_pick, picked=True)

    def track_mismatch(self):
        """True when recognition named another layout and the pick is not a close one."""
        pick, found = self.track_pick, self.track_check
        return bool(pick and found and found["id"] != pick["id"]
                    and pick["id"] not in found.get("alternatives", ()))

    def _session_boundary(self, pkt):
        """How a new session starts, or None (`session_boundary`)."""
        if self._lap_num is None:
            return None
        last = self._last
        return session_boundary(
            self._lap_num, pkt.lap, None if last is None else last.best_ms, pkt.best_ms,
            last_car_id=None if last is None else last.car_id, car_id=pkt.car_id,
            left_at=self._track_pos if self._left_track else None, on_track=pkt.on_track,
            pos=None if pkt.pos_x is None else (pkt.pos_x, pkt.pos_z))

    def _reset_session(self, now, pkt, at_line=True):
        """Drop everything derived from the previous session (possibly a different
        track/car) and open a fresh lap, at the line or mid-lap."""
        acc = self._acc
        if acc is not None:                # the lap in progress never finishes
            self._log.info("GT7 lap %s %s: not counted (session change)",
                     self._lap_num, _fmt_time(acc.elapsed))
            self._emit_lap(acc, "not counted", "session change", closed=False)
        self.session += 1
        self._log.info("GT7 session change (new lap counter %s): %s", pkt.lap,
                 "reference cleared" if self._ref is not None else "no reference yet")
        self._ref = None
        self._official = _official_times()
        self._lap_time_sum = 0.0
        self._lap_time_n = 0
        self._lap_fuel_sum = 0.0
        self._lap_fuel_n = 0
        self._session_dist_m = 0.0
        self._top_speed = 0.0
        self._delta_hist.clear()
        self._lap_num = pkt.lap
        self._acc = _LapAccumulator(now, started_at_boundary=at_line)
        self.track = self._picked_track()
        self.track_check = None
        self._track_miss_logged = False

    def update(self, pkt, now):
        pkt = _sanitize(pkt, self._last)
        if self._lap_num is None:         # first packet: open a lap MID-lap (not a boundary)
            self._lap_num = pkt.lap
            self._acc = _LapAccumulator(now)                       # started_at_boundary=False
        elif (boundary := self._session_boundary(pkt)) is not None:
            self._reset_session(now, pkt, at_line=boundary == "line")
        elif pkt.lap != self._lap_num:    # lap-change edge: this new lap starts at the line
            if self._acc is not None and now - self._acc.last_t > MAX_PACKET_GAP_S:
                self._acc._reject("data gap over 2 s")
            self._finalise_lap(pkt, now)
            if self._acc is not None:     # bank the closing lap's driven distance
                self._session_dist_m += self._acc.distance
            self._lap_num = pkt.lap
            self._acc = _LapAccumulator(now, started_at_boundary=True)
            self._delta_hist.clear()
            if self._last is not None:    # seed the new lap's start-of-lap fuel reading
                self._acc.fuel_start = self._last.fuel_level
        self._take_official(pkt, now)
        if self._acc is not None:
            self._acc.add(pkt, now)
        self._last = pkt
        if pkt.on_track and pkt.pos_x is not None:
            self._track_pos, self._left_track = (pkt.pos_x, pkt.pos_z), False
        elif not pkt.on_track:
            self._left_track = True
        if self._trace_last_t is None or (now - self._trace_last_t) >= TRACE_MIN_DT:
            self._trace_last_t = now
            self._trace.append((now, pkt.throttle / 255.0, pkt.brake / 255.0))
            cutoff = now - TRACE_WINDOW_S
            while self._trace and self._trace[0][0] < cutoff:
                self._trace.popleft()
        if pkt.on_track and not pkt.paused and pkt.speed_mps > self._top_speed:
            self._top_speed = pkt.speed_mps
        self._tyre_hist.append((now, pkt.tyre_temp))
        tcut = now - TYRE_AVG_WINDOW_S
        while self._tyre_hist and self._tyre_hist[0][0] < tcut:
            self._tyre_hist.popleft()
        d = self._current_delta()
        if d is not None:
            self._delta_hist.append((now, d))
            dcut = now - DELTA_TREND_WINDOW_S
            while self._delta_hist and self._delta_hist[0][0] < dcut:
                self._delta_hist.popleft()

    def resume_state(self):
        """A JSON-safe copy of everything later lap records depend on; the HUD's rolling
        buffers are left out."""
        acc = self._acc
        return {
            "session": self.session, "lap_num": self._lap_num,
            "last": None if self._last is None else self._last._asdict(),
            "acc": None if acc is None else {
                k: list(getattr(acc, k)) if isinstance(getattr(acc, k), list) else getattr(acc, k)
                for k in _LapAccumulator.__slots__},
            "ref": self._ref, "track_pos": self._track_pos, "left_track": self._left_track,
            "totals": [self._lap_time_sum, self._lap_time_n, self._lap_fuel_sum,
                       self._lap_fuel_n, self._session_dist_m, self._top_speed]}

    def restore(self, state):
        """Continue from resume_state(), also after a JSON round trip."""
        last = state["last"]
        self._last = (None if last is None
                      else GT7Packet(**dict(last, tyre_temp=tuple(last["tyre_temp"]))))
        acc, a = None, state["acc"]
        if a is not None:
            acc = _LapAccumulator(a["t0"])
            for k in _LapAccumulator.__slots__:
                setattr(acc, k, a[k])
            acc.samples = [tuple(p) for p in a["samples"]]
            acc.points = [tuple(p) for p in a["points"]]
        ref = state["ref"]
        self._ref = None if ref is None else {
            "time": ref["time"], "samples": [tuple(p) for p in ref["samples"]]}
        (self._lap_time_sum, self._lap_time_n, self._lap_fuel_sum, self._lap_fuel_n,
         self._session_dist_m, self._top_speed) = state["totals"]
        self.session, self._lap_num, self._acc = state["session"], state["lap_num"], acc
        pos = state["track_pos"]
        self._track_pos = None if pos is None else tuple(pos)
        self._left_track = state["left_track"]

    def lap_started_at(self):
        """Wall time of the current lap's first packet, or None before any packet."""
        return self._acc.t0 if self._acc is not None else None

    def lap_distance(self):
        """Metres driven in the current lap, integrated from speed; None before any packet."""
        return self._acc.distance if self._acc is not None else None

    def _lap_record(self, acc, status, reason, closed=True):
        fuel = (acc.fuel_start - acc.fuel_end
                if acc.fuel_start is not None and acc.fuel_end is not None else None)
        record = {"session": self.session, "lap": self._lap_num, "start": acc.t0,
                  "end": acc.last_t, "elapsed": acc.elapsed, "status": status,
                  "reason": reason, "fuel_used": fuel,
                  "fuel_burn": acc.fuel_burn if acc.fuel_start is not None else None,
                  "fuel_start_l": acc.fuel_start, "fuel_end_l": acc.fuel_end,
                  "top_speed_mps": acc.top_speed,
                  "car_id": self._last.car_id if self._last is not None else None,
                  "points": list(acc.points), "distance_m": acc.distance,
                  "capture_complete": bool(closed and acc.started_at_boundary),
                  "data_quality": "ok" if acc.clean else "interrupted",
                  "max_packet_gap_s": acc.max_packet_gap_s,
                  "pit": acc.pit,
                  "reasons": list(dict.fromkeys(acc.reasons + ([reason] if reason else [])))}
        return record

    def open_lap_record(self):
        """A read-only snapshot of the unfinished capture, never a completed GT7 lap."""
        if self._acc is None:
            return None
        return self._lap_record(self._acc, "not counted", "recording ended mid-lap", closed=False)

    def _emit_lap(self, acc, status, reason, closed=True, line_packet=None):
        if self.on_lap is None:
            return
        record = self._lap_record(acc, status, reason, closed)
        if line_packet is not None and (not line_packet.on_track or line_packet.loading):
            line_packet = None
        record["line_position"] = line_packet.race_position if line_packet is not None else None
        record["line_car_count"] = line_packet.car_count if line_packet is not None else None
        try:
            self.on_lap(record)
        except Exception as e:  # noqa: BLE001  a lap consumer must never stop the telemetry
            LOG.warning("GT7 lap consumer failed: %s", e)

    def _detect_track(self, acc):
        if self.track_db is None:
            return
        if self.track_pick is not None:
            if self.track_check is None:
                self._check_pick(acc)
            return
        if self.track is not None and "id" in self.track:
            return
        if len(acc.points) < MIN_TRACK_POINTS:        # a partial or stationary lap names nothing
            return
        try:
            found = self.track_db.match(acc.points, acc.distance)
            if not isinstance(found, dict):   # also covers None: no match
                if not self._track_miss_logged:
                    self._track_miss_logged = True
                    self._log.info("GT7 track: no match for a %.0f m lap (%d points). "
                                   "A layout without a downloaded or learned line stays "
                                   "unrecognised: record a session, then Set track on it",
                                   acc.distance, len(acc.points))
                return
            if "id" in found:
                self._log.info("GT7 track: %s %s%s", found.get("track"), found.get("layout"),
                         " (reverse)" if found.get("reverse") else "")
            self.track = found
        except Exception as e:  # noqa: BLE001  bad track data must not stop the telemetry
            LOG.warning("GT7 track recognition failed: %s", e)

    def _check_pick(self, acc):
        if len(acc.points) < MIN_TRACK_POINTS:
            return
        try:
            found = self.track_db.match(acc.points, acc.distance)
        except Exception as e:  # noqa: BLE001  bad track data must not stop the telemetry
            LOG.warning("GT7 track recognition failed: %s", e)
            return
        if not isinstance(found, dict) or "id" not in found:
            return
        self.track_check = found
        if self.track_mismatch():
            self._log.warning("GT7 track: the lap matches %s %s%s, which does not match the "
                              "picked layout %s %s", found.get("track"), found.get("layout"),
                              " (reverse)" if found.get("reverse") else "",
                              self.track_pick["track"], self.track_pick["layout"])

    def _finalise_lap(self, line_packet=None, closed_at=None):
        acc = self._acc
        if acc is None:
            return
        self._detect_track(acc)
        why = None
        if not acc.clean or acc.pit:      # unclean, or an in/out lap (standstill or
            why = acc.why                 # refuel): never a reference, nor averaged
        # Only a lap that opened at a real lap-change edge and ran a plausible
        # minimum length counts. That rejects the mid-lap-connect partial and the
        # menu/out-lap blips, which would poison the reference and the averages.
        elif not acc.started_at_boundary:
            why = "partial lap (relay connected mid-lap)"
        elif len(acc.samples) < 2 or acc.elapsed < MIN_LAP_S or acc.distance < MIN_LAP_DIST:
            why = "too short"
        head = f"GT7 lap {self._lap_num} {_fmt_time(acc.elapsed)}"
        if why is not None:
            self._log.info("%s: not counted (%s)", head, why)
            self._emit_lap(acc, "not counted", why, line_packet=line_packet)
            return
        new_ref = self._ref is None or acc.elapsed < self._ref["time"]
        before = self._last.last_ms if self._last is not None else None
        edge = acc.last_t if closed_at is None else closed_at
        repeated = repeated_time_matches(before, edge - acc.t0,
                                         max(acc.max_packet_gap_s, edge - acc.last_t))
        self._official["pending"] = (
            new_ref, acc.elapsed, before, edge + GT7_TIME_WINDOW_S,
            line_packet.lap if line_packet is not None else None,
            self._last.car_id if self._last is not None else None, repeated)
        if new_ref:
            self._ref = {"time": acc.elapsed, "samples": acc.samples}
            self._official["ref"] = None
            self._log.info("%s: new reference, delta vs this lap from now on", head)
            self._emit_lap(acc, "reference", "", line_packet=line_packet)
        else:
            self._log.info("%s: counted", head)
            self._emit_lap(acc, "counted", "", line_packet=line_packet)
        self._lap_time_sum += acc.elapsed
        self._lap_time_n += 1
        if acc.fuel_start is not None and acc.fuel_end is not None:
            burn = acc.fuel_start - acc.fuel_end
            if burn > 0:
                self._lap_fuel_sum += burn
                self._lap_fuel_n += 1

    def _ref_time_at(self, distance):
        """Interpolate the reference lap's elapsed time at a given distance."""
        s = self._ref["samples"]
        if distance <= s[0][0]:
            return s[0][1]
        if distance >= s[-1][0]:
            return s[-1][1]
        lo, hi = 0, len(s) - 1
        while lo + 1 < hi:                # binary search on distance
            mid = (lo + hi) // 2
            if s[mid][0] <= distance:
                lo = mid
            else:
                hi = mid
        (d0, t0), (d1, t1) = s[lo], s[hi]
        if d1 == d0:
            return t0
        return t0 + (t1 - t0) * (distance - d0) / (d1 - d0)

    def _current_delta(self):
        """Instantaneous delta vs the reference at the current distance (seconds),
        positive = behind the reference. None when there is no reference/accumulator
        or the lap has not accumulated any time yet."""
        acc = self._acc
        if self._ref is None or acc is None or acc.elapsed <= 0:
            return None
        return acc.elapsed - self._ref_time_at(acc.distance)

    def _take_official(self, pkt, now):
        """Assign GT7's lap time to the lap closed last, as gt7_recording.LapTimeMatcher does."""
        official = self._official
        if official["pending"] is None:
            return
        is_ref, elapsed, before, deadline, next_lap, car_id, repeated = official["pending"]
        t = reported_lap_time(pkt, before, deadline, now, next_lap, car_id, repeated)
        if t is not None:
            official["pending"] = None
            official["correction"] += t - elapsed
            official["best"] = t if official["best"] is None else min(official["best"], t)
            if is_ref:
                official["ref"] = t
        elif now >= deadline:
            official["pending"] = None

    def _avg_lap_s(self):
        """Session mean of the admitted clean laps (s), GT7's time where known; None before any lap."""
        if not self._lap_time_n:
            return None
        return (self._lap_time_sum + self._official["correction"]) / self._lap_time_n

    def _fuel(self):
        pkt = self._last
        level = pkt.fuel_level if pkt else 0.0
        per_lap = laps = time_rem = None
        if self._lap_fuel_n:
            per_lap = self._lap_fuel_sum / self._lap_fuel_n
            if per_lap > 0:
                laps = level / per_lap
                avg = self._avg_lap_s()
                if avg is not None:
                    time_rem = laps * avg
        return {"level": level, "per_lap": per_lap,
                "laps_remaining": laps, "time_remaining_s": time_rem}

    def _tyre_avg(self):
        if not self._tyre_hist:
            return self._last.tyre_temp if self._last else (0.0, 0.0, 0.0, 0.0)
        sums = [0.0, 0.0, 0.0, 0.0]
        for _, temps in self._tyre_hist:
            for i in range(4):
                sums[i] += temps[i]
        n = len(self._tyre_hist)
        return tuple(s / n for s in sums)

    def snapshot(self):
        pkt = self._last
        acc = self._acc
        has_ref = self._ref is not None
        delta = predicted = best = None
        if has_ref:
            ref_time = self._official["ref"] if self._official["ref"] is not None else self._ref["time"]
            best = ref_time if self._official["best"] is None else min(ref_time, self._official["best"])
            delta = self._current_delta()
            if delta is not None:
                predicted = ref_time + delta
        delta_dir = None
        if has_ref and len(self._delta_hist) >= 2:
            diff = self._delta_hist[-1][1] - self._delta_hist[0][1]
            if diff > DELTA_TREND_DEADBAND:
                delta_dir = "up"        # gap growing -> losing time now
            elif diff < -DELTA_TREND_DEADBAND:
                delta_dir = "down"      # gap shrinking -> gaining now
            else:
                delta_dir = "flat"
        return {
            "speed_mps": pkt.speed_mps if pkt else 0.0,
            "tyre_temp": pkt.tyre_temp if pkt else (0.0, 0.0, 0.0, 0.0),
            "lap": pkt.lap if pkt else 0,
            "current_lap_s": acc.elapsed if acc else 0.0,
            "best_s": best,
            "delta_s": delta,
            "delta_dir": delta_dir,
            "predicted_s": predicted,
            "has_reference": has_ref,
            "avg_lap_s": self._avg_lap_s(),
            "session_dist_m": self._session_dist_m + (acc.distance if acc else 0.0),
            "fuel": self._fuel(),
            "tyre_temp_avg": self._tyre_avg(),
            "top_speed_mps": self._top_speed,
            "time_of_day_ms": pkt.day_ms if pkt else None,
            "car_id": pkt.car_id if pkt else None,
            "steer_rad": pkt.steer_rad if pkt else None,
        }

    def trace_batch(self, limit=150):
        items = list(self._trace)[-limit:]
        return [{"t": t, "throttle": thr, "brake": brk} for (t, thr, brk) in items]


def _fmt_time(seconds):
    if seconds is None:
        return None
    m = int(seconds // 60)
    s = seconds - m * 60
    return f"{m}:{s:06.3f}" if m else f"{s:.3f}"


def _fmt_clock(ms):
    """Format ms-since-midnight as HH:MM:SS (wrapped to 24 h). None -> None."""
    if ms is None:
        return None
    total = (int(ms) // 1000) % 86400
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _steer_deg(rad):
    if rad is None or not math.isfinite(rad):
        return None
    return round(math.degrees(rad), 1)


def format_snapshot(snap, units):
    """The relay engine's values the shared dashboard engine does not carry, in display units."""
    imperial = units == "imperial"
    spd = snap["speed_mps"] * (2.2369363 if imperial else 3.6)
    dist = snap.get("session_dist_m", 0.0) * (0.000621371 if imperial else 0.001)
    return {
        "speed": round(spd),
        "top_speed": round(snap["top_speed_mps"] * (2.2369363 if imperial else 3.6)),
        "lap": snap["lap"],
        "time_of_day": _fmt_clock(snap["time_of_day_ms"]),
        "session_distance": round(dist, 1),
        # Steering wheel angle for the HUD wheel (#712), positive = left; None on a
        # base 'A' stream, which carries no steering, and for a non-finite float,
        # which json.dumps would emit as a bare NaN the HUD cannot parse.
        "steer_deg": _steer_deg(snap.get("steer_rad")),
        "units": {
            "speed": "mph" if imperial else "km/h",
            "temp": "°F" if imperial else "°C",
            "fuel": "gal" if imperial else "L",
            "distance": "mi" if imperial else "km",
        },
    }


def dash_packet(dash, pkt):
    """`pkt` as the shared dashboard engine's Packet; fields a GT7Packet lacks stay unset."""
    return dash.Packet(
        speed_mps=pkt.speed_mps, rpm=pkt.rpm, rpm_alert_min=0, rpm_alert_max=0,
        gear=pkt.gear, suggested_gear=None, throttle=pkt.throttle, brake=pkt.brake,
        fuel_level=pkt.fuel_level, fuel_capacity=pkt.fuel_capacity, tyre_temp=pkt.tyre_temp,
        lap=pkt.lap, total_laps=0, best_ms=pkt.best_ms, last_ms=pkt.last_ms,
        position=pkt.race_position, car_count=pkt.car_count, on_track=pkt.on_track,
        paused=pkt.paused, loading=pkt.loading, pos_x=pkt.pos_x, pos_z=pkt.pos_z)


class TelemetryStore:
    """Thread-safe wrapper around TelemetryEngine. Persists the reference lap to
    `path` (survives an OBS Browser Source reload; resets on relay restart) and the
    producer's show/hide choice for the HUD block to `view_path`, which a relay
    restart keeps: hidden for the lobby or a replay stays hidden.
    """

    def __init__(self, path=None, units="metric", thresholds=(70, 85, 95), reset=False,
                 view_path=None, cars=None, recorder=None, tracks=None, engineer=None,
                 clock=time.monotonic, packets=None, dash=None):
        self._eng = TelemetryEngine()
        self._dash_mod = dash          # gt7_dash_engine: the HUD's shared values, or None
        self._dash = dash.DashEngine() if dash is not None else None
        self._dash_now = None
        self._track_pick = None        # the event's picked layout, kept across analysis resets
        self._replaying = False
        self._clock = clock
        self._packets = packets        # gt7_packet_stats.PacketStats for live UDP, or None
        self._packets_lock = threading.Lock()
        self._eng.track_db = tracks    # gt7_tracks.TrackDB (or None: no track recognition)
        self._cars = cars              # gt7_cars.CarDB (or None: no car names)
        self._view_path = view_path
        self._visible = self._load_visible()
        self.replay = None
        self._replay_marker = self._load_marker()
        self._lock = threading.Lock()
        self._source = None            # latched console IP (discovery/UX), or None
        self._path = path
        self._units = units
        self._thresholds = thresholds
        self._dirty_ref = None
        self.recorder = recorder       # gt7_recording.RecordControl, or None
        self.engineer = engineer       # Optional nonblocking shared analysis consumer.
        self.data_listeners = []       # callables(cars, tracks) for each GT7 data reload
        self._engineer_failed = False
        if reset:
            # Fresh session: the relay resets the reference on every start (spec §D)
            # so a stale lap from another track/car/session is never loaded. Drop
            # any persisted file so it can't resurface; _save recreates it live.
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass  # no stale file to clear
        else:
            self._load()

    def reset_analysis(self, metadata):
        with self._lock:
            tracks = self._eng.track_db
            self._eng = TelemetryEngine()
            self._eng.track_db = tracks
            self._reset_dash()
            self._replaying = bool((metadata or {}).get("active"))
            self._eng.set_track_pick(None if self._replaying else self._track_pick)
            self._dirty_ref = None
            self._remove_file()
        if self.engineer is not None:
            self.engineer.reset(metadata)

    def _reset_dash(self):
        if self._dash_mod is not None:
            self._dash = self._dash_mod.DashEngine()
            self._dash_now = None

    def update(self, pkt, now):
        with self._lock:
            had = self._eng._ref
            session = self._eng.session
            self._eng.update(pkt, now)
            if self._dash is not None:
                if self._eng.session != session:   # also a car change, which the dash engine misses
                    self._reset_dash()
                self._dash.update(dash_packet(self._dash_mod, self._eng._last), now)
                self._dash_now = now
            if self._eng._ref is not had:
                if self._eng._ref is None:     # session reset dropped the reference
                    self._remove_file()
                else:                          # a new reference lap was set
                    self._save()
        if self.engineer is not None:
            try:
                self.engineer.put(pkt, now)
            except Exception as exc:  # noqa: BLE001  analysis must never stop telemetry or broadcast
                if not self._engineer_failed:
                    LOG.warning("Engineer ingestion failed: %s", type(exc).__name__)
                self._engineer_failed = True

    def record(self, wall_ts, kind, plain):
        """Hand one accepted packet to the recorder, if any; never raises."""
        rec = self.recorder
        if rec is None:
            return
        try:
            rec.put(wall_ts, kind, plain)
        except Exception as e:  # noqa: BLE001  recording must never stop the telemetry loop
            LOG.warning("telemetry recording failed: %s", e)

    def count_packet(self, outcome, pid=None, now=None):
        """Count one received datagram: 'ok' with its packet id, 'decrypt' or 'parse'."""
        if self._packets is None:
            return
        now = self._clock() if now is None else now
        with self._packets_lock:
            if outcome == "ok" and pid is not None:
                self._packets.on_packet(pid, now)
            elif outcome == "decrypt":
                self._packets.on_decrypt_failure(now)
            elif outcome == "parse":
                self._packets.on_parse_failure(now)

    def packet_stats(self, now=None):
        """Loss and decode counters of the current GT7 stream, None without counters."""
        if self._packets is None:
            return None
        now = self._clock() if now is None else now
        with self._packets_lock:
            return self._packets.snapshot(now)

    def set_source(self, ip):
        """Record the console IP the listener latched (surfaced on /telemetry/data
        so `racecast gt7-discover` can read it without a second 33740 bind)."""
        with self._lock:
            self._source = ip

    def data(self):
        if self.replay is not None:
            with self.replay._lock:
                return self._data()
        return self._data()

    def _data(self):
        with self._lock:
            snap = self._eng.snapshot()
            dash = self._dash.snapshot() if self._dash is not None else None
            source = self._source
        out = format_snapshot(snap, self._units)
        if dash is not None:
            del dash["trace"]
            dash["tyre_bands"] = list(self._thresholds)
            for key in ("now", "avg"):
                dash["tyre_band_" + key] = [self._dash_mod.band(t, self._thresholds)
                                            for t in dash["tyre_" + key]]
        out["dash"] = dash
        out["replay"] = self.replay.status() if self.replay else {"active": False}
        out["replay_marker"] = self._replay_marker
        out["source"] = source
        out["visible"] = self.visible()
        out["car"] = self._lookup_car(snap["car_id"])
        out["track"] = self.track()
        out["packets"] = self.packet_stats()
        return out

    def _lookup_car(self, car_id):
        return self._cars.lookup(car_id) if self._cars is not None else None

    def car(self):
        """The current car ({id, maker, name, group}) or None, for /status."""
        with self._lock:
            pkt = self._eng._last
        return self._lookup_car(pkt.car_id if pkt else None)

    def has_tracks(self):
        return self._eng.track_db is not None

    def track(self):
        with self._lock:
            return dict(self._eng.track) if self._eng.track else None

    def set_track_pick(self, info):
        """The producer's layout for the event (see TelemetryEngine.set_track_pick); a
        replayed recording runs without it until the replay ends."""
        with self._lock:
            self._track_pick = info
            if not self._replaying:
                self._eng.set_track_pick(info)
        if self.engineer is not None and hasattr(self.engineer, "set_track_pick"):
            self.engineer.set_track_pick(info)

    def track_status(self):
        """The current track, what recognition named with a pick, and whether they differ."""
        with self._lock:
            eng = self._eng
            return {"track": dict(eng.track) if eng.track else None,
                    "recognised": dict(eng.track_check) if eng.track_check else None,
                    "mismatch": eng.track_mismatch()}

    def reload_data(self, cars, tracks):
        """Swap in refreshed car and track data (after a GT7 data update)."""
        with self._lock:
            self._cars = cars
            self._eng.track_db = tracks
        for listener in list(self.data_listeners):
            listener(cars, tracks)

    def visible(self):
        with self._lock:
            return self._visible

    def set_visible(self, on):
        """Show or hide the HUD telemetry block; persisted to `view_path`."""
        with self._lock:
            self._visible = bool(on)
            self._save_visible()
            return {"visible": self._visible}

    def toggle(self):
        """Flip and persist in one locked step, so two simultaneous toggles (panel
        key and Companion button) cannot both read the old state and lose one."""
        with self._lock:
            self._visible = not self._visible
            self._save_visible()
            return {"visible": self._visible}

    def _load_visible(self):
        """Shown unless `view_path` holds a valid {"visible": false}."""
        if not self._view_path:
            return True
        try:
            with open(self._view_path, encoding="utf-8") as fh:
                v = json.load(fh).get("visible")
            return v if isinstance(v, bool) else True
        except (OSError, ValueError, AttributeError):
            return True

    def _load_marker(self):
        try:
            with open(self._view_path, encoding="utf-8") as fh:
                value = json.load(fh).get("replay_marker")
            return value if isinstance(value, bool) else True
        except (OSError, ValueError, TypeError, AttributeError):
            return True

    def set_replay_marker(self, on=None):
        with self._lock:
            self._replay_marker = not self._replay_marker if on is None else bool(on)
            self._save_visible()
            return {"replay_marker": self._replay_marker}

    def _save_visible(self):
        if not self._view_path:
            return
        try:
            tmp = self._view_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"visible": self._visible, "replay_marker": self._replay_marker}, fh)
            os.replace(tmp, self._view_path)
        except OSError:
            pass                               # best-effort, never crash the relay

    def trace(self, limit=300):
        """The shared engine's throttle/brake samples on the relay clock, newest last."""
        with self._lock:
            if self._dash is None or self._dash_now is None:
                return []
            now, items = self._dash_now, self._dash.snapshot()["trace"][-limit:]
        return [{"t": round(now + rel, 3), "throttle": thr, "brake": brk} for rel, thr, brk in items]

    def _save(self):
        if not self._path or self._eng._ref is None:
            return
        try:
            tmp = self._path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._eng._ref, fh)
            os.replace(tmp, self._path)
        except OSError:
            pass                               # best-effort, never crash the relay

    def _remove_file(self):
        if not self._path:
            return
        try:
            os.remove(self._path)
        except OSError:
            pass                               # best-effort, never crash the relay

    def _load(self):
        if not self._path:
            return
        try:
            with open(self._path, encoding="utf-8") as fh:
                ref = json.load(fh)
            if (isinstance(ref, dict) and isinstance(ref.get("time"), (int, float))
                    and isinstance(ref.get("samples"), list) and len(ref["samples"]) >= 2):
                ref["samples"] = [(float(d), float(t)) for d, t in ref["samples"]]
                self._eng._ref = ref
        except (OSError, ValueError, TypeError):
            pass  # no valid reference file yet; start without one
