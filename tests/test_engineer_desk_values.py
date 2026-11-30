#!/usr/bin/env python3
"""The Race Engineer desk's live values for a fixed GT7 packet stream.

Drives gt7_telemetry.TelemetryStore with the live analysis store attached (what the
desk's snapshot and trace routes serve) and pins what the desk shows at fixed points.
Run: python3 tests/test_engineer_desk_values.py (--print lists the current values)
"""
import json
import math
import os
import struct
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
sys.path.insert(0, HERE)
import gt7_dash_engine as de
import gt7_telemetry as tm
import race_engineer_api as api
import race_engineer_live as live
from test_gt7_laps import CAR, R, FakeCars, FakeTracks

HZ = 20
LAP_M = 2 * math.pi * R


def _plain(d, speed, lap, fuel, tyres, last_ms, best_ms, flags, throttle, brake, pid):
    b = bytearray(0x158)
    angle = d / R
    struct.pack_into("<I", b, tm.OFF_MAGIC, 0x47375330)
    struct.pack_into("<i", b, tm.OFF_PACKET_ID, pid)
    struct.pack_into("<3f", b, tm.OFF_POS, R * math.cos(angle), 0.0, R * math.sin(angle))
    struct.pack_into("<4f", b, tm.OFF_WHEEL_RPS, *(speed / 0.36,) * 4)
    struct.pack_into("<4f", b, tm.OFF_TYRE_RADIUS, *(0.36,) * 4)
    struct.pack_into("<f", b, tm.OFF_RPM, 4000.0 + 60.0 * speed)
    struct.pack_into("<ff", b, tm.OFF_FUEL_LEVEL, fuel, 100.0)
    struct.pack_into("<f", b, tm.OFF_SPEED, speed)
    struct.pack_into("<4f", b, tm.OFF_TYRE_FL, *tyres)
    struct.pack_into("<h", b, tm.OFF_LAP, lap)
    struct.pack_into("<ii", b, tm.OFF_BEST_MS, best_ms, last_ms)
    struct.pack_into("<hh", b, tm.OFF_RACE_POSITION, 3, 12)
    struct.pack_into("<H", b, tm.OFF_FLAGS, flags)
    b[tm.OFF_GEAR] = 4 if speed > 30 else 2 if speed > 0 else 0
    b[tm.OFF_THROTTLE], b[tm.OFF_BRAKE] = throttle, brake
    struct.pack_into("<i", b, tm.OFF_CAR_ID, CAR)
    struct.pack_into("<f", b, tm.OFF_STEER, 0.1)
    return bytes(b)


class Drive(object):
    """A car on the 1000 m test circle, 20 Hz packets on integer ticks."""

    def __init__(self, store):
        self.store = store
        self.tick = 0
        self.lap = 1
        self.fuel = 60.0
        self.d = 250.0
        self.last_ms = -1
        self.best_ms = -1
        self.pending_ms = None
        self.tyres = (80.0, 81.0, 82.0, 83.0)

    def now(self):
        return 1_700_000_000.0 + self.tick / float(HZ)

    def packet(self, speed, flags=tm.FLAG_ON_TRACK):
        throttle = 255 if self.tick % 40 < 30 else 0
        brake = 0 if throttle else 204
        plain = _plain(self.d, speed, self.lap, self.fuel, self.tyres, self.last_ms, self.best_ms,
                       flags, throttle, brake, self.tick + 1)
        self.store.update(tm.parse_packet(plain), self.now())
        self.tick += 1
        if self.pending_ms is not None:
            self.last_ms, self.pending_ms = self.pending_ms, None
            self.best_ms = self.last_ms if self.best_ms < 0 else min(self.best_ms, self.last_ms)

    def run(self, seconds, speed, litres_per_s=0.0, flags=tm.FLAG_ON_TRACK):
        for _ in range(int(round(seconds * HZ))):
            self.packet(speed, flags)
            self.fuel -= litres_per_s / HZ
            self.d += speed / HZ

    def line(self, gt7_s):
        """Cross the line; GT7's last_ms follows one packet later."""
        self.lap += 1
        self.pending_ms = int(round(gt7_s * 1000))

    def lap_of(self, seconds, litres=1.0, gt7_offset=0.02):
        self.run(seconds, LAP_M / seconds, litres / seconds)
        self.line(seconds + gt7_offset)


def _fixed(v, digits):
    """JavaScript's Number.toFixed."""
    q = Decimal(abs(v)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return ("-" if v < 0 and q != 0 else "") + str(q)


def _lap_time(s):
    if s is None or not math.isfinite(s) or s < 0:
        return "N/A"
    ms = int(math.floor(s * 1000 + 0.5))
    return "%d:%02d.%03d" % (ms // 60000, ms // 1000 % 60, ms % 1000)


def _duration(s):
    t = int(math.floor(s + 0.5))
    h, m, x = t // 3600, t // 60 % 60, t % 60
    return "%d:%02d:%02d" % (h, m, x) if h else "%d:%02d" % (m, x)


def _num(v, digits=1):
    return _fixed(v, digits) if isinstance(v, (int, float)) and math.isfinite(v) else "N/A"


def _signed(v, digits=3):
    return ("+" if v is not None and math.isfinite(v) and v > 0 else "") + _num(v, digits)


def _live_delta(service, snap):
    """The compare delta race-engineer.html shows for the live lap against its best lap A."""
    best, current = snap["best_id"], snap["current"]
    if not best or not current:
        return None, None
    service.compare(best, current["id"], lambda _id: None)
    service._queue.join()
    result = service.compare(best, current["id"], lambda _id: None)
    assert result["state"] == "ready", result["state"]
    last = result["delta"][-1] if result["compatible"] and result["delta"] else None
    return (last["delta"] if last else None), (result.get("a") or {}).get("time_s")


def shown(telemetry):
    """What the desk's live widgets show, as text (race-engineer.html's instruments and showDelta)."""
    engineer = telemetry.engineer
    assert engineer.flush(10), "the analysis worker did not drain"
    engineer._publish()
    service = engineer.api
    snap = service.snapshot()
    json.dumps(snap, allow_nan=False)
    v = snap["instruments"]
    delta, ref_s = _live_delta(service, snap)
    avg, fuel = snap["fuel_avg_l"], v.get("fuel_l")
    left = fuel / avg if avg and fuel is not None else None
    tyres = v.get("tyres_c") or []
    current = snap["current"] or {}
    return {
        "lap": _lap_time(current.get("elapsed_s")),
        "predicted": _lap_time(ref_s + delta) if delta is not None and ref_s is not None else "N/A",
        "delta": _signed(delta),
        "best": _lap_time(snap["best_s"]),
        "fuel_avg": _num(avg, 2),
        "laps_left": "N/A" if left is None else "~ %s laps left" % _num(left, 1),
        "time_left": "N/A" if left is None or snap["lap_avg_s"] is None
        else "~ %s time left" % _duration(left * snap["lap_avg_s"]),
        "fuel": _num(fuel, 1),
        "tyres": ["%s / %s" % (_num(tyres[0], 0), _num(tyres[1], 0)),
                  "%s / %s" % (_num(tyres[2], 0), _num(tyres[3], 0))],
        "speed": _num(v.get("speed_kmh"), 0),
        "gear": _num(v.get("gear"), 0),
        "rpm": _num(v.get("rpm"), 0),
        "throttle": _num(v.get("throttle"), 0),
        "brake": _num(v.get("brake"), 0),
    }


def trace_tail(telemetry):
    """How many samples the trace route returns, their span and the newest pedal values."""
    samples = telemetry.engineer.api.request("trace", {}, None)["samples"]
    if not samples:
        return None
    last = samples[-1]
    return [len(samples), round(last["t"] - samples[0]["t"], 1), last["throttle"], last["brake"]]


def _session(runtime):
    """Mid-lap join, two clean laps, a lap over 110 %, a pit stop in the lap's second half,
    the out lap, a lap as long as the one before and the lap in progress."""
    car = Drive(None)
    engineer = live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), runtime_base=runtime,
                          queue_max=8192, clock=lambda: car.now() - 1_699_999_000.0)
    st = tm.TelemetryStore(units="metric", thresholds=(70, 85, 95), engineer=engineer, dash=de)
    engineer.api = api.Service(engineer)
    car.store = st
    marks = {}
    try:
        car.run(15.0, 50.0, 0.05)
        car.line(20.2)
        car.lap_of(20.0, litres=1.0)
        car.lap_of(19.5, litres=0.9)
        car.run(8.0, 52.0, 0.05)
        marks["mid lap after two clean laps"] = shown(st)
        car.run(LAP_M / 52.0 - 8.0, 52.0, 0.05)
        car.line(19.25)
        car.lap_of(23.0, litres=1.2)
        car.run(4.0, 50.0, 0.05)
        marks["after a lap over 110 %"] = shown(st)
        car.run(LAP_M / 50.0 - 4.0 - 3.0, 50.0, 0.05)
        car.run(4.0, 0.0)
        car.fuel += 20.0
        car.run(3.0, 50.0, 0.05)
        car.line(26.0)
        car.lap_of(19.8, litres=1.0)
        car.lap_of(19.8, litres=1.0)
        car.run(5.0, 50.0, 0.05)
        marks["after the pit, the out lap and an equal lap"] = shown(st)
        car.tyres = (69.6, 95.3, 85.4, 60.0)
        car.run(5.0, 47.0, 0.05)
        marks["end, losing time"] = shown(st)
        marks["trace"] = trace_tail(st)
    finally:
        engineer.api.close()
        engineer.close()
    return marks


def _all_marks():
    with tempfile.TemporaryDirectory() as runtime:
        return _session(runtime)


EXPECTED = {
    "mid lap after two clean laps": {"lap": "0:07.950", "predicted": "0:19.402", "delta": "-0.118", "best": "0:19.520", "fuel_avg": "0.88", "laps_left": "~ 64.5 laps left", "time_left": "~ 21:15 time left", "fuel": "57.0", "tyres": ["80 / 81", "82 / 83"], "speed": "187", "gear": "4", "rpm": "7120", "throttle": "100", "brake": "0"},
    "after a lap over 110 %": {"lap": "0:03.950", "predicted": "0:19.376", "delta": "+0.126", "best": "0:19.250", "fuel_avg": "0.96", "laps_left": "~ 57.3 laps left", "time_left": "~ 19:32 time left", "fuel": "55.0", "tyres": ["80 / 81", "82 / 83"], "speed": "180", "gear": "4", "rpm": "7000", "throttle": "100", "brake": "0"},
    "after the pit, the out lap and an equal lap": {"lap": "0:04.950", "predicted": "0:19.413", "delta": "+0.163", "best": "0:19.250", "fuel_avg": "0.97", "laps_left": "~ 74.1 laps left", "time_left": "~ 25:00 time left", "fuel": "71.9", "tyres": ["80 / 81", "82 / 83"], "speed": "180", "gear": "4", "rpm": "7000", "throttle": "100", "brake": "0"},
    "end, losing time": {"lap": "0:09.950", "predicted": "0:19.882", "delta": "+0.632", "best": "0:19.250", "fuel_avg": "0.97", "laps_left": "~ 73.8 laps left", "time_left": "~ 24:54 time left", "fuel": "71.7", "tyres": ["70 / 95", "85 / 60"], "speed": "169", "gear": "4", "rpm": "6820", "throttle": "100", "brake": "0"},
    "trace": [121, 6.0, 1.0, 0.0],
}


def t_desk_values_over_a_session():
    marks = _all_marks()
    assert set(marks) == set(EXPECTED), sorted(marks)
    for name, want in EXPECTED.items():
        assert marks[name] == want, "%s: %r != %r" % (name, marks[name], want)


if __name__ == "__main__":
    if "--print" in sys.argv:
        for key, value in _all_marks().items():
            print("    %s: %s," % (json.dumps(key), json.dumps(value, ensure_ascii=False)))
        sys.exit(0)
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
