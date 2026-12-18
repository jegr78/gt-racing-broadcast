"""Dashboard engine for the driver's own GT7 telemetry.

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
MIN_LAP_S = 5.0
MIN_LAP_M = 100.0
TYRE_BANDS = (70.0, 85.0, 95.0)

SAMPLE_M = 4.0
MAX_SAMPLES = 10000
GT7_TIME_WINDOW_S = 3.0
MAX_GAP_S = 2.0
STOPPED_MPS = 0.5
PIT_STOP_S = 2.0
FUEL_RISE_L = 0.05
SESSION_JUMP_M = 500.0
HANDED_LAP_TOLERANCE = 0.03   # a handed-over reference lap is this close to a lap driven here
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
    __slots__ = ("elapsed", "distance", "dists", "times", "last_t", "dirty", "pit", "pit_d",
                 "out", "at_line", "stopped_s", "fuel_start", "fuel_min", "fuel_end", "burn", "start", "max_dt")

    def __init__(self, last_t, out, fuel_start, at_line):
        self.at_line = at_line
        self.elapsed = 0.0
        self.distance = 0.0
        self.dists = [0.0]
        self.times = [0.0]
        self.last_t = last_t
        self.start = last_t
        self.max_dt = 0.0
        self.dirty = False
        self.pit = False
        self.pit_d = None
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
                self.pit, self.pit_d, self.fuel_min = True, self.distance, level
        self.fuel_end = level
        if dt <= 0:
            return
        self.max_dt = max(self.max_dt, dt)
        if dt > MAX_GAP_S or pkt.paused or pkt.loading or not pkt.on_track:
            self.dirty = True
            return
        self.elapsed += dt
        self.distance += max(0.0, pkt.speed_mps) * dt
        if pkt.speed_mps < STOPPED_MPS:
            if self.stopped_s < PIT_STOP_S <= self.stopped_s + dt:
                self.pit, self.pit_d = True, self.distance
            self.stopped_s += dt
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

    def __init__(self, jump_reset=True):
        self._jump_reset = jump_reset   # False when the caller decides sessions (the relay)
        self._last = None
        self._now = None
        self._lap_num = None
        self._lap = None
        self._track_pos = None
        self._broken = False
        self._tyres = collections.deque()
        self._trace = collections.deque()
        self._reset_session()

    def _reset_session(self):
        self._pending = None
        self._best = None
        self._clean = []
        self._burns = []
        self._ref = None
        self._handed = False
        self._delta_hist = collections.deque()

    def update(self, pkt, now):
        last = self._last
        if self._lap_num is None:
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap < self._lap_num or (self._jump_reset and self._jumped(pkt, now)):
            self._reset_session()
            self._open(pkt, now, out=True, fuel_start=None, at_line=False)
        elif pkt.lap > self._lap_num:
            closing = self._lap
            self._check_handed(closing)
            if pkt.lap > self._lap_num + 1:
                closing.burn = 0.0   # the counter skipped a lap: this fuel spans laps not seen
            if self._pending is not None:
                self._settle(self._pending[0].elapsed, False)
            gap = now - closing.last_t > MAX_GAP_S
            if gap:
                closing.dirty = True
            self._pending = (closing, last.last_ms, now,
                             closing.at_line and not closing.dirty
                             and _repeated(last.last_ms, closing.last_t - closing.start,
                                           max(closing.max_dt, now - closing.last_t)))
            half = (self._ref[1][-1] if self._ref is not None else closing.distance) / 2
            out = closing.pit_d is not None and (not closing.at_line or closing.pit_d >= half)
            self._open(pkt, now if gap else closing.last_t, out=out,
                       fuel_start=last.fuel_level, at_line=True)
        if self._handed and pkt.best_ms > 0 and self._ref[0] * 1000.0 < pkt.best_ms - 1.0:
            self._ref, self._handed = None, False      # faster than any lap of this session
        self._lap.add(pkt, now)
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
        if pkt.on_track and not pkt.paused and not pkt.loading:
            self._track_pos = (pkt.pos_x, pkt.pos_z, now)
            self._broken = False
        else:
            self._broken = True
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

    def _jumped(self, pkt, now):
        if not pkt.on_track or self._track_pos is None:
            return False
        if now - self._track_pos[2] > MAX_GAP_S and not self._broken:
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
        if not from_gt7 and (lap_s < MIN_LAP_S or lap.distance < MIN_LAP_M):
            return
        if lap.at_line and lap.burn > 0:
            self._burns.append(lap.burn)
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
        self._clean.append((lap_s, sectors, remainder))
        if self._ref is None or lap_s < self._ref[0]:
            self._ref = (lap_s, dists, times)

    def reference(self):
        """The delta's reference lap as (lap_s, dists, times), None before a clean lap."""
        return self._ref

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

    def fuel(self):
        """Level, fuel per lap over every lap driven from the line, counted laps, laps and
        time left; the part of the snapshot the driver radio reads."""
        level = self._last.fuel_level if self._last is not None else 0.0
        capacity = self._last.fuel_capacity if self._last is not None else 0.0
        per_lap = sum(self._burns) / len(self._burns) if self._burns else None
        laps_left = time_left = None
        if per_lap is not None and per_lap > 0:
            laps_left = level / per_lap
            laps = self._clean_laps()
            if laps:
                time_left = laps_left * sum(c[0] for c in laps) / len(laps)
        else:
            per_lap = None
        return {"level": level, "capacity": capacity, "per_lap": per_lap, "laps": len(self._burns),
                "laps_left": laps_left, "time_left_s": time_left}

    def snapshot(self):
        """The dashboard's current numbers, JSON-safe."""
        pkt = self._last
        if pkt is None:
            pkt = Packet(0.0, 0.0, 0, 0, 0, None, 0, 0, 0.0, 0.0, (0.0, 0.0, 0.0, 0.0),
                         0, 0, -1, -1, None, None, False, False, False, 0.0, 0.0)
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
