#!/usr/bin/env python3
"""The solo POV HUD's telemetry values for a fixed GT7 packet stream.

Drives gt7_telemetry.TelemetryStore (what /telemetry/data and /telemetry/trace
serve) and pins what the HUD shows at fixed points.
Run: python3 tests/test_hud_telemetry.py (--print lists the current values)
"""
import importlib.util
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tm = _load("gt7_telemetry", ("src", "scripts", "gt7_telemetry.py"))

HZ = 20
TRACK_M = 4500.0


def _plain(speed, lap, fuel, tyres, last_ms, best_ms, flags, x, throttle, brake, car_id):
    b = bytearray(0x128)
    struct.pack_into("<I", b, tm.OFF_MAGIC, 0x47375330)
    struct.pack_into("<3f", b, tm.OFF_POS, x, 0.0, 0.0)
    struct.pack_into("<ff", b, tm.OFF_FUEL_LEVEL, fuel, 100.0)
    struct.pack_into("<f", b, tm.OFF_SPEED, speed)
    struct.pack_into("<4f", b, tm.OFF_TYRE_FL, *tyres)
    struct.pack_into("<h", b, tm.OFF_LAP, lap)
    struct.pack_into("<ii", b, tm.OFF_BEST_MS, best_ms, last_ms)
    struct.pack_into("<H", b, tm.OFF_FLAGS, flags)
    b[tm.OFF_THROTTLE], b[tm.OFF_BRAKE] = throttle, brake
    struct.pack_into("<i", b, tm.OFF_CAR_ID, car_id)
    return bytes(b)


class Drive(object):
    """A car on a 4500 m track, 20 Hz packets on integer ticks."""

    def __init__(self, store, lap=1, fuel=80.0):
        self.store = store
        self.tick = 0
        self.lap = lap
        self.fuel = fuel
        self.x = 0.0
        self.last_ms = -1
        self.best_ms = -1
        self.pending_ms = None
        self.tyres = (80.0, 80.0, 80.0, 80.0)
        self.car_id = 1000

    def now(self):
        return 1000.0 + self.tick / float(HZ)

    def packet(self, speed, flags=tm.FLAG_ON_TRACK):
        throttle = 255 if self.tick % 40 < 30 else 0
        brake = 0 if throttle else 200
        plain = _plain(speed, self.lap, self.fuel, self.tyres, self.last_ms, self.best_ms,
                       flags, self.x, throttle, brake, self.car_id)
        self.store.update(tm.parse_packet(plain), self.now())
        self.tick += 1
        if self.pending_ms is not None:
            self.last_ms, self.pending_ms = self.pending_ms, None
            self.best_ms = self.last_ms if self.best_ms < 0 else min(self.best_ms, self.last_ms)

    def run(self, seconds, speed, litres_per_s=0.0, flags=tm.FLAG_ON_TRACK):
        for _ in range(int(round(seconds * HZ))):
            self.packet(speed, flags)
            self.fuel -= litres_per_s / HZ
            self.x += speed / HZ

    def line(self, gt7_s):
        """Cross the line; GT7's last_ms follows one packet later."""
        self.lap += 1
        self.pending_ms = int(round(gt7_s * 1000))

    def lap_of(self, seconds, litres=3.0, gt7_offset=0.05):
        self.run(seconds, TRACK_M / seconds, litres / seconds)
        self.line(seconds + gt7_offset)


def _lap_s(text):
    if text is None:
        return None
    m, _, s = text.rpartition(":")
    return round((int(m) * 60 if m else 0) + float(s), 3)


def shown(store):
    """What the HUD telemetry block shows, as numbers and band names."""
    d = store.data()
    json.dumps(d, allow_nan=False)
    f = d["fuel"]
    has_ref = bool(d["has_reference"] and d["delta"] is not None)
    return {
        "tyres": [t["value"] for t in d["tyres"]],
        "tyre_avg": [t["avg"] for t in d["tyres"]],
        "bands": [t["band"] for t in d["tyres"]],
        "delta": d["delta"] if has_ref else None,
        "trend": d["delta_dir"] if has_ref else None,
        "predicted": _lap_s(d["predicted"]) if has_ref else None,
        "avg_lap": _lap_s(d["avg_lap"]),
        "fuel": f["level"],
        "per_lap": f["per_lap"],
        "laps_left": f["laps_remaining"],
        "time_left": _lap_s(f["time_remaining"]),
    }


def trace_tail(store):
    """How many trace samples /telemetry/trace returns, their span and the newest one."""
    samples = store.trace(150)
    if not samples:
        return None
    last = samples[-1]
    return [len(samples), round(last["t"] - samples[0]["t"], 2), last["t"],
            round(last["throttle"], 3), round(last["brake"], 3)]


def _session():
    """Mid-lap join, clean laps, a pit stop in the lap's second half, the out lap
    after it, a slow lap, a paused lap and two clean laps."""
    st = tm.TelemetryStore(units="metric", thresholds=(70, 85, 95))
    car = Drive(st)
    marks = {}
    car.run(30.0, 50.0, 0.03)
    car.line(91.0)
    car.lap_of(92.0, litres=3.2)
    car.lap_of(90.0, litres=3.0)
    car.run(4.0, 50.0, 0.03)
    marks["after two clean laps"] = shown(st)
    car.tyres = (88.0, 86.0, 84.0, 82.0)
    car.run(30.0, 52.0, 0.03)
    marks["mid lap, faster than the reference"] = shown(st)
    car.run(54.8, 50.0, 0.03)
    car.line(88.85)
    car.lap_of(110.0, litres=3.4)
    car.run(4.0, 50.0, 0.03)
    marks["after a slow lap"] = shown(st)
    car.run(66.0, 50.0, 0.03)
    car.run(6.0, 0.0)
    car.fuel += 20.0
    car.run(30.0, 1000.0 / 30.0, 0.03)
    car.line(106.05)
    car.lap_of(92.0, litres=3.0)
    car.run(4.0, 50.0, 0.03)
    marks["after the pit lap and the out lap"] = shown(st)
    car.run(36.0, 50.0, 0.03)
    car.run(1.5, 0.0, flags=tm.FLAG_PAUSED)
    car.run(50.0, 50.0, 0.03)
    car.line(91.55)
    car.lap_of(89.0, litres=2.9)
    car.lap_of(91.0, litres=3.1)
    car.run(30.0, 50.0, 0.03)
    car.tyres = (69.6, 95.3, 85.4, 60.0)
    car.run(10.0, 50.0, 0.03)
    car.run(5.0, 46.0, 0.03)
    marks["end, losing time"] = shown(st)
    marks["trace"] = trace_tail(st)
    return st, marks


def _imperial():
    """Imperial units and league tyre thresholds."""
    st = tm.TelemetryStore(units="imperial", thresholds=(60, 80, 90))
    car = Drive(st)
    car.tyres = (59.8, 70.0, 80.2, 90.4)
    car.run(10.0, 50.0, 0.03)
    car.line(91.0)
    car.lap_of(90.0, litres=3.0)
    car.lap_of(91.0, litres=3.0)
    car.run(20.0, 50.0, 0.03)
    return {"imperial, league thresholds": shown(st)}


def _short_lap_and_car_change():
    """A lap counter blip two seconds after the line, then another car."""
    st = tm.TelemetryStore(units="metric", thresholds=(70, 85, 95))
    car = Drive(st)
    marks = {}
    car.run(10.0, 50.0, 0.03)
    car.line(91.0)
    car.lap_of(90.0, litres=3.0)
    car.lap_of(91.0, litres=3.0)
    car.run(2.0, 50.0, 0.03)
    car.lap += 1
    car.run(30.0, 50.0, 0.03)
    marks["after a 2 s lap"] = shown(st)
    car.car_id = 2000
    car.run(30.0, 50.0, 0.03)
    marks["after a car change"] = shown(st)
    return marks


def _all_marks():
    marks = dict(_session()[1])
    marks.update(_imperial())
    marks.update(_short_lap_and_car_change())
    return marks


EXPECTED = {
    "after two clean laps": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 90.05, "avg_lap": 91.05, "fuel": 72.8, "per_lap": 3.1, "laps_left": 23.5, "time_left": 2137.719},
    "mid lap, faster than the reference": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": -1.2, "trend": "down", "predicted": 88.85, "avg_lap": 91.05, "fuel": 71.9, "per_lap": 3.1, "laps_left": 23.2, "time_left": 2111.285},
    "after a slow lap": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 88.851, "avg_lap": 95.25, "fuel": 66.7, "per_lap": 3.1, "laps_left": 21.8, "time_left": 2072.689},
    "after the pit lap and the out lap": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 88.851, "avg_lap": 94.61, "fuel": 80.7, "per_lap": 3.1, "laps_left": 26.4, "time_left": 2501.563},
    "end, losing time": {"tyres": [70, 95, 85, 60], "tyre_avg": [79, 91, 85, 71], "bands": ["optimal", "hot", "optimal", "cold"], "delta": 1.6, "trend": "up", "predicted": 90.45, "avg_lap": 93.307, "fuel": 70.8, "per_lap": 3.0, "laps_left": 23.3, "time_left": 2174.364},
    "trace": [150, 7.45, 1925.25, 1.0, 0.0],
    "imperial, league thresholds": {"tyres": [140, 158, 176, 195], "tyre_avg": [140, 158, 176, 195], "bands": ["optimal", "optimal", "optimal", "critical"], "delta": 0.0, "trend": "flat", "predicted": 90.05, "avg_lap": 90.55, "fuel": 19.3, "per_lap": 0.8, "laps_left": 24.4, "time_left": 2206.5},
    "after a 2 s lap": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 90.05, "avg_lap": 90.55, "fuel": 72.7, "per_lap": 3.0, "laps_left": 24.2, "time_left": 2195.634},
    "after a car change": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": None, "trend": None, "predicted": None, "avg_lap": None, "fuel": 71.8, "per_lap": None, "laps_left": None, "time_left": None},
}


def t_hud_values_over_a_session():
    marks = _all_marks()
    assert set(marks) == set(EXPECTED), sorted(marks)
    for name, want in EXPECTED.items():
        assert marks[name] == want, "%s: %r != %r" % (name, marks[name], want)


if __name__ == "__main__":
    if "--print" in sys.argv:
        for key, value in _all_marks().items():
            print("    %s: %s," % (json.dumps(key), json.dumps(value)))
        sys.exit(0)
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
