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
from race_engineer_access import AccessError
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


def _round(v):
    """JavaScript's Math.round."""
    return int(math.floor(v + 0.5))


def _finite(v):
    return isinstance(v, (int, float)) and math.isfinite(v)


def _lap_time(s):
    """TelemetryWidgets.lapTime, N/A for a missing value."""
    if not _finite(s) or s <= 0:
        return "N/A"
    ms = _round(s * 1000)
    return "%d:%02d.%03d" % (ms // 60000, ms // 1000 % 60, ms % 1000)


def _clock(s):
    t = _round(s)
    h, m, x = t // 3600, t // 60 % 60, t % 60
    return "%d:%02d:%02d" % (h, m, x) if h else "%d:%02d" % (m, x)


def _delta(s):
    if not _finite(s):
        return "N/A"
    if abs(s) < 0.005:
        return "0.00"
    return ("+" if s > 0 else "-") + _fixed(abs(s), 2)


def _band(c, limits):
    shown = _round(c)
    return "cold" if shown < limits[0] else "optimal" if shown <= limits[1] else "hot" if shown <= limits[2] else "critical"


def _num(v, fn):
    return fn(v) if _finite(v) else "N/A"


def shown(telemetry):
    """What the desk's live widgets show, as text (race-engineer.html's instruments)."""
    engineer = telemetry.engineer
    assert engineer.flush(10), "the analysis worker did not drain"
    engineer._publish()
    snap = engineer.api.snapshot()
    json.dumps(snap, allow_nan=False)
    d = snap["dash"]
    f = d["fuel"]
    tyres = [_num(t, lambda c: "%d %s" % (_round(c), _band(c, d["tyre_bands"]))) for t in d["tyre_now"]]
    return {
        "lap": _lap_time(d["lap_clock_s"]),
        "predicted": _lap_time(d["predicted_s"]),
        "delta": _delta(d["delta_s"]),
        "trend": d["delta_trend"] if _finite(d["delta_s"]) else None,
        "reference": _lap_time(d["ref_s"]),
        "best": _lap_time(d["best_s"]),
        "fuel_avg": _num(f["per_lap"], lambda v: _fixed(v, 2)),
        "laps_left": _num(f["laps_left"], lambda v: "~ %s laps left" % _fixed(v, 1)) if _finite(f["per_lap"])
        else "No lap with fuel use",
        "time_left": _num(f["time_left_s"], lambda v: "~ %s time left" % _clock(v)),
        "fuel": _num(f["level"], lambda v: _fixed(v, 1)),
        "tyres": ["%s / %s" % (tyres[0], tyres[1]), "%s / %s" % (tyres[2], tyres[3])],
        "speed": _num(d["speed_mps"], lambda v: str(_round(max(0.0, v) * 3.6))),
        "gear": _num(d["gear"], lambda g: "N" if g == 0 else str(g)),
        "rpm": _num(d["rpm"], lambda v: str(_round(v))),
        "throttle": _num(d["throttle"], lambda v: str(_round(min(1.0, max(0.0, v)) * 100))),
        "brake": _num(d["brake"], lambda v: str(_round(min(1.0, max(0.0, v)) * 100))),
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
    engineer.fuel = st.fuel
    engineer.api = api.Service(engineer, telemetry=st)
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
        car.run(0.05, 16.0, flags=tm.FLAG_ON_TRACK | tm.FLAG_LOADING)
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
    "mid lap after two clean laps": {"lap": "0:08.000", "predicted": "0:19.400", "delta": "-0.12", "trend": "down", "reference": "0:19.520", "best": "0:19.520", "fuel_avg": "0.95", "laps_left": "~ 59.9 laps left", "time_left": "~ 19:45 time left", "fuel": "57.0", "tyres": ["80 optimal / 81 optimal", "82 optimal / 83 optimal"], "speed": "187", "gear": "4", "rpm": "7120", "throttle": "100", "brake": "0"},
    "after a lap over 110 %": {"lap": "0:04.000", "predicted": "0:19.404", "delta": "+0.15", "trend": "up", "reference": "0:19.250", "best": "0:19.250", "fuel_avg": "1.02", "laps_left": "~ 54.1 laps left", "time_left": "~ 17:41 time left", "fuel": "55.0", "tyres": ["80 optimal / 81 optimal", "82 optimal / 83 optimal"], "speed": "180", "gear": "4", "rpm": "7000", "throttle": "100", "brake": "0"},
    "after the pit, the out lap and an equal lap": {"lap": "0:05.000", "predicted": "0:19.442", "delta": "+0.19", "trend": "up", "reference": "0:19.250", "best": "0:19.250", "fuel_avg": "1.01", "laps_left": "~ 71.3 laps left", "time_left": "~ 23:22 time left", "fuel": "71.9", "tyres": ["80 optimal / 81 optimal", "82 optimal / 83 optimal"], "speed": "180", "gear": "4", "rpm": "7000", "throttle": "100", "brake": "0"},
    "end, losing time": {"lap": "0:10.000", "predicted": "0:19.923", "delta": "+0.67", "trend": "up", "reference": "0:19.250", "best": "0:19.250", "fuel_avg": "1.01", "laps_left": "~ 71.1 laps left", "time_left": "~ 23:17 time left", "fuel": "71.7", "tyres": ["70 optimal / 95 hot", "85 optimal / 60 cold"], "speed": "169", "gear": "4", "rpm": "6820", "throttle": "100", "brake": "0"},
    "trace": [101, 5.0, 1.0, 0.0],
}


def t_desk_values_over_a_session():
    marks = _all_marks()
    assert set(marks) == set(EXPECTED), sorted(marks)
    for name, want in EXPECTED.items():
        assert marks[name] == want, "%s: %r != %r" % (name, marks[name], want)


def t_the_desk_snapshot_carries_the_huds_values():
    with tempfile.TemporaryDirectory() as runtime:
        engineer = live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), runtime_base=runtime)
        st = tm.TelemetryStore(engineer=engineer, dash=de)
        engineer.fuel = st.fuel
        engineer.api = api.Service(engineer, telemetry=st)
        try:
            car = Drive(st)
            car.run(10.0, 50.0, 0.05)
            car.line(20.2)
            car.lap_of(20.0)
            car.run(3.0, 50.0, 0.05)
            assert engineer.flush(10)
            hud = st.data()["dash"]
            assert hud["delta_s"] is not None and engineer.api.snapshot()["dash"] == hud, \
                "the desk shows the HUD's numbers from the same engine"
        finally:
            engineer.api.close()
            engineer.close()


def _with_laps(body):
    with tempfile.TemporaryDirectory() as runtime:
        engineer = live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), runtime_base=runtime)
        st = tm.TelemetryStore(engineer=engineer, dash=de)
        engineer.fuel = st.fuel
        engineer.api = api.Service(engineer, telemetry=st)
        try:
            car = Drive(st)
            car.run(10.0, 50.0, 0.05)
            car.line(20.2)
            car.lap_of(20.0)
            car.lap_of(19.0)
            car.run(8.0, 50.0, 0.05)
            assert engineer.flush(10)
            engineer._publish()
            laps = {r["time_s"]: r["id"] for r in engineer.snapshot()["laps"] if r["state"] == "confirmed"}
            body(st, engineer.api, laps)
        finally:
            engineer.api.close()
            engineer.close()


def _snapshot(service, ref, reference=None):
    return service.request("snapshot", {"ref": [ref]} if ref else {}, reference)["dash"]


def t_the_desk_delta_follows_a_chosen_lap_and_the_hud_does_not():
    def body(st, service, laps):
        hud = st.data()["dash"]
        pinned = _snapshot(service, laps[20.02])
        assert pinned["ref_id"] == laps[20.02] and pinned["ref_s"] == 20.02, pinned["ref_s"]
        assert pinned["delta_s"] < hud["delta_s"] - 0.3, \
            "against the slower pinned lap the desk is further ahead: %r vs %r" % (pinned["delta_s"], hud["delta_s"])
        assert abs(pinned["predicted_s"] - (20.02 + pinned["delta_s"])) < 1e-9
        assert st.data()["dash"] == hud and hud["ref_s"] == 19.02, "the HUD keeps the fastest clean lap"
        own = _snapshot(service, laps[19.02])
        assert abs(own["delta_s"] - hud["delta_s"]) < 0.02, \
            "the lap the engine uses itself gives its delta, on the same distance basis: %r vs %r" % (
                own["delta_s"], hud["delta_s"])
        assert "ref_id" not in _snapshot(service, None), "no choice, the engine's reference"
    _with_laps(body)


def t_a_reference_the_desk_cannot_use_leaves_the_default():
    def body(st, service, laps):
        default = _snapshot(service, None)
        generation = laps[20.02].split(":")[0]
        for ref in (generation + ":l99", "0" * 32 + ":l2"):
            assert _snapshot(service, ref) == default, "an unknown lap leaves the default: " + ref

        def revoked(_source):
            raise AccessError("reference_unavailable", "revoked")
        assert _snapshot(service, "r:" + "a" * 32 + ":1:2", revoked) == default, \
            "a revoked shared reference never fails the snapshot"
        assert service._chosen(laps[20.02], None, {"car_id": CAR + 1}) is None, "a lap of another car is no reference"
        assert service._chosen(laps[20.02], None, {"car_id": CAR, "track_id": "other"}) is None, "nor of another track"
        assert service._chosen(laps[20.02], None, {"car_id": CAR, "track_id": None}) is None, \
            "an unknown current track is not known to be the same"
        assert _snapshot(service, "../etc") == default, "a malformed lap id leaves the default too"
    _with_laps(body)


def t_one_dash_per_desk_poll():
    def body(st, service, laps):
        calls, real = [], st.dash
        st.dash = lambda reference=None: calls.append(reference) or real(reference)
        service.snapshot()
        service.snapshot(laps[20.02])
        assert len(calls) == 2 and calls[0] is None and calls[1] is not None, \
            "each poll builds the dash once, with the chosen lap when there is one: %r" % [c is None for c in calls]
        assert "dash" not in service.live.snapshot(compact=True), "the analysis store adds no second dash for the desk"
    _with_laps(body)


def t_a_chosen_lap_is_on_the_driven_distance():
    with live.Store(lambda: True) as store:
        service = api.Service(store)
        try:
            row = {"state": "confirmed", "time_s": 120.0, "distance_m": 7040.0, "car_id": CAR, "track_id": "t",
                   "trace": [{"d": 0.0, "t": 0.0}, {"d": 3502.0, "t": 60.0}, {"d": 7004.0, "t": 120.0}]}
            service._detail = lambda _ref, _reference: {"state": "ready", "lap": row}
            lap_s, dists, times = service._chosen("a" * 32 + ":l3", None, {"car_id": CAR, "track_id": "t"})
            assert [round(d, 6) for d in dists] == [0.0, 3520.0, 7040.0] and times == [0.0, 60.0, 120.0], \
                "the 7004 m definition scales to the 7040 m the lap drove, as the live lap counts: %r" % dists
        finally:
            service.close()


def t_no_packet_no_values():
    with live.Store(lambda: True) as engineer:
        st = tm.TelemetryStore(engineer=engineer, dash=de)
        engineer.fuel = st.fuel
        service = api.Service(engineer, telemetry=st)
        try:
            assert service.snapshot()["dash"] is None and st.fuel() is None, "before the first packet the desk shows N/A"
            assert engineer.snapshot()["dash"] == {"fuel": None}
            Drive(st).run(1.0, 50.0)
            assert service.snapshot()["dash"]["speed_mps"] == 50.0
            st.reset_analysis({"active": True})
            assert service.snapshot()["dash"] is None, "a replay start has no values until its first packet"
        finally:
            service.close()


def t_live_values_never_wait_for_a_replay_switch():
    import threading
    st = tm.TelemetryStore(dash=de)
    Drive(st).run(1.0, 50.0)
    held = threading.Lock()
    st.replay = type("Replay", (), {"_lock": held, "status": lambda self: {"active": True}})()
    out = []
    with held:
        reader = threading.Thread(target=lambda: out.append((st.dash(), st.fuel())))
        reader.start()
        reader.join(2)
    assert out and out[0][0] is not None and out[0][1] is not None, \
        "the desk, radio and coach read on while a replay starts or stops"


def _page():
    with open(os.path.join(ROOT, "src", "console", "race-engineer.html"), encoding="utf-8") as fh:
        return fh.read()


def t_the_relay_serves_the_shared_widgets_under_console():
    import test_console_gate as gate
    srv = gate._serve()
    try:
        code, body = gate._get(srv.server_address[1], "/console/telemetry-widgets.js")
    finally:
        srv.shutdown()
    assert code == 200 and "TelemetryWidgets" in body, "public static code, like track-map.js: %r" % ((code, body[:200]),)
    assert '<script src="__RC_API_BASE__/telemetry-widgets.js"></script>' in _page(), "the desk loads the shared widgets"


def t_the_desk_formats_with_the_shared_widgets():
    page = _page()
    body = page[page.index("\nfunction instruments(snap)"):page.index("\nfunction age()")]
    for call in ("snap.dash", "TW.speed(", "TW?.lapTime", "TW?.delta", "TW.clock(", "TW.temp(", "TW.band("):
        assert call in body, "the desk formats the shared engine's values: " + call
    for legacy in ("v.speed_kmh", "v.rpm", "v.gear", "v.fuel_l", "v.tyres_c", "snap.fuel_avg_l", "snap.lap_avg_s",
                   "snap.best_s", "current?.elapsed_s"):
        assert legacy not in body, "no live value from the analysis store: " + legacy


def t_the_desk_keeps_its_hooks():
    page = _page()
    for hook in ('id="lap-time"', 'id="predicted"', 'id="delta"', 'id="delta-trend"', 'id="best"', 'id="fuel-avg"',
                 'id="fuel"', 'id="tyres-front"', 'id="tyres-rear"', 'id="speed"', 'id="gear"', 'id="rpm"',
                 'id="throttle"', 'id="brake"', 'id="input-trace"', ".trend.up", ".trend.down", ".gain{", ".loss{"):
        assert hook in page, "the desk's layout and colours target " + hook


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
