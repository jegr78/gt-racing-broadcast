#!/usr/bin/env python3
"""The solo POV HUD's telemetry values for a fixed GT7 packet stream.

Drives gt7_telemetry.TelemetryStore (what /telemetry/data and /telemetry/trace
serve) and pins what the HUD shows at fixed points.
Run: python3 tests/test_hud_telemetry.py (--print lists the current values)
"""
import importlib.util
import json
import math
import os
import struct
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tm = _load("gt7_telemetry", ("src", "scripts", "gt7_telemetry.py"))
de = _load("gt7_dash_engine", ("src", "scripts", "gt7_dash_engine.py"))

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


def _js_round(v, digits=0):
    """JavaScript's Math.round / toFixed rounding, half away from zero for positives."""
    scale = 10 ** digits
    return math.floor(v * scale + 0.5) / scale if digits else int(math.floor(v + 0.5))


def _band(shown, thresholds):
    cold, opt_hi, crit = thresholds
    return "cold" if shown < cold else "optimal" if shown <= opt_hi else "hot" if shown <= crit else "critical"


def shown(store):
    """What the HUD telemetry block shows, as numbers and band names (hud.html's pollData)."""
    d = store.data()
    json.dumps(d, allow_nan=False)
    s = d["dash"]
    f = s["fuel"]
    imperial = d["units"]["temp"] == "°F"
    temp = (lambda c: _js_round(c * 9 / 5 + 32)) if imperial else _js_round
    vol = (lambda v: _js_round(v * 0.264172, 1)) if d["units"]["fuel"] == "gal" else (lambda v: _js_round(v, 1))
    has_ref = s["delta_s"] is not None

    def opt(v, fn):
        return None if v is None else fn(v)
    return {
        "tyres": [temp(t) for t in s["tyre_now"]],
        "tyre_avg": [temp(t) for t in s["tyre_avg"]],
        "bands": [_band(temp(t), [temp(x) if imperial else x for x in s["tyre_bands"]]) for t in s["tyre_now"]],
        "delta": _js_round(s["delta_s"], 2) if has_ref else None,
        "trend": s["delta_trend"] if has_ref else None,
        "predicted": opt(s["predicted_s"], lambda v: round(v, 3)),
        "avg_lap": opt(s["avg_s"], lambda v: round(v, 3)),
        "fuel": vol(f["level"]),
        "per_lap": opt(f["per_lap"], vol),
        "laps_left": opt(f["laps_left"], lambda v: _js_round(v, 1)),
        "time_left": opt(f["time_left_s"], lambda v: round(v, 3)),
    }


def trace_tail(store):
    """How many trace samples /telemetry/trace returns, their span and the newest one."""
    samples = store.trace()
    if not samples:
        return None
    last = samples[-1]
    return [len(samples), round(last["t"] - samples[0]["t"], 2), last["t"],
            round(last["throttle"], 3), round(last["brake"], 3)]


def _session():
    """Mid-lap join, clean laps, a pit stop in the lap's second half, the out lap
    after it, a slow lap, a paused lap and two clean laps."""
    st = tm.TelemetryStore(units="metric", thresholds=(70, 85, 95), dash=de)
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
    car.run(0.05, 16.0, flags=tm.FLAG_ON_TRACK | tm.FLAG_LOADING)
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
    st = tm.TelemetryStore(units="imperial", thresholds=(60, 80, 90), dash=de)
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
    st = tm.TelemetryStore(units="metric", thresholds=(70, 85, 95), dash=de)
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
    "after two clean laps": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 90.048, "avg_lap": 91.05, "fuel": 72.8, "per_lap": 3.1, "laps_left": 23.5, "time_left": 2137.719},
    "mid lap, faster than the reference": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": -1.22, "trend": "down", "predicted": 88.83, "avg_lap": 91.05, "fuel": 71.9, "per_lap": 3.1, "laps_left": 23.2, "time_left": 2111.285},
    "after a slow lap": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 88.848, "avg_lap": 90.317, "fuel": 66.7, "per_lap": 3.1, "laps_left": 21.8, "time_left": 1965.337},
    "after the pit lap and the out lap": {"tyres": [88, 86, 84, 82], "tyre_avg": [88, 86, 84, 82], "bands": ["hot", "hot", "optimal", "optimal"], "delta": 0.0, "trend": "flat", "predicted": 88.848, "avg_lap": 90.317, "fuel": 80.7, "per_lap": 3.0, "laps_left": 26.5, "time_left": 2395.134},
    "end, losing time": {"tyres": [70, 95, 85, 60], "tyre_avg": [79, 91, 85, 71], "bands": ["optimal", "hot", "optimal", "cold"], "delta": 1.58, "trend": "up", "predicted": 90.426, "avg_lap": 90.21, "fuel": 70.8, "per_lap": 3.0, "laps_left": 23.6, "time_left": 2131.675},
    "trace": [101, 5.0, 1925.3, 1.0, 0.0],
    "imperial, league thresholds": {"tyres": [140, 158, 176, 195], "tyre_avg": [140, 158, 176, 195], "bands": ["optimal", "optimal", "optimal", "critical"], "delta": -0.01, "trend": "flat", "predicted": 90.039, "avg_lap": 90.55, "fuel": 19.3, "per_lap": 0.8, "laps_left": 24.4, "time_left": 2206.5},
    "after a 2 s lap": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": -0.02, "trend": "flat", "predicted": 90.033, "avg_lap": 90.55, "fuel": 72.7, "per_lap": 3.0, "laps_left": 24.2, "time_left": 2195.634},
    "after a car change": {"tyres": [80, 80, 80, 80], "tyre_avg": [80, 80, 80, 80], "bands": ["optimal", "optimal", "optimal", "optimal"], "delta": None, "trend": None, "predicted": None, "avg_lap": None, "fuel": 71.8, "per_lap": None, "laps_left": None, "time_left": None},
}


def t_hud_values_over_a_session():
    marks = _all_marks()
    assert set(marks) == set(EXPECTED), sorted(marks)
    for name, want in EXPECTED.items():
        assert marks[name] == want, "%s: %r != %r" % (name, marks[name], want)


def t_non_finite_floats_keep_the_payload_strict_json():
    st = tm.TelemetryStore(dash=de)
    car = Drive(st)
    car.run(1.0, 50.0)
    nan = float("nan")
    car.tyres = (nan, float("inf"), 80.0, nan)
    car.fuel = nan
    car.run(1.0, nan)
    json.dumps(st.data(), allow_nan=False)
    json.dumps(st.trace(), allow_nan=False)
    assert st.data()["dash"]["tyre_now"][2] == 80.0, "a finite reading still shows"


class _Tracks(object):
    """Recognises nothing; knows the length of the picked layout."""

    def line_length(self, _track_id):
        return TRACK_M

    def match(self, *_a, **_k):
        return None


def _kept_store(path, wall, track="le-mans"):
    st = tm.TelemetryStore(dash=de, laps_path=path, wall=lambda: wall[0])
    st._eng.track_db = _Tracks()
    st.set_track_pick({"id": track, "track": track, "layout": "", "reverse": False})
    return st


def _two_laps_then_restart(path, wall, **second):
    st = _kept_store(path, wall)
    drive = Drive(st, lap=4)
    for _ in range(3):
        drive.lap_of(90.0)
    drive.run(5.0, 50.0)
    wall[0] += second.pop("later", 60)
    again = _kept_store(path, wall, second.pop("track", "le-mans"))
    other = Drive(again, lap=second.pop("lap", drive.lap))
    other.tick, other.best_ms, other.last_ms = drive.tick, drive.best_ms, drive.last_ms
    other.car_id = second.pop("car_id", drive.car_id)
    other.run(2.0, 50.0)
    return st.fuel(), again.fuel()


def t_a_relay_restart_keeps_the_measured_laps_of_this_session_only():
    with tempfile.TemporaryDirectory() as d:
        for what, change, kept in (("the same race", {}, True), ("four laps later", {"lap": 11, "later": 400}, True),
                                   ("four laps in no time", {"lap": 11}, False),
                                   ("a later race joined on the way", {"lap": 11, "later": 3 * 3600}, False),
                                   ("a race paused for hours", {"later": 9 * 3600}, True),
                                   ("another track", {"track": "spa"}, False), ("another car", {"car_id": 7}, False),
                                   ("a new race", {"lap": 1}, False), ("the day after next", {"later": 48 * 3600}, False)):
            before, after = _two_laps_then_restart(os.path.join(d, "laps.json"), [1e9], **dict(change))
            assert before["laps"] == 2 and not before["projected"], (what, before)
            assert after["laps"] == (2 if kept else 0), (what, after)
            assert len(after["resumed_s"]) == (2 if kept else 0), (what, after)


def t_a_damaged_lap_file_starts_from_nothing():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "laps.json")
        for text in ("", "[]", "{}", '{"car_id": 1, "lap": 2, "best_ms": 3, "track_id": "x", "at": 1e9, "burns": ["a"], "laps_s": []}',
                     '{"car_id": 1, "lap": 2, "best_ms": 3, "track_id": "x", "at": 1e9, "burns": [NaN], "laps_s": []}'):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            assert _kept_store(path, [1e9])._resume is None, text


def t_a_replay_leaves_the_kept_laps_alone():
    with tempfile.TemporaryDirectory() as d:
        path, wall = os.path.join(d, "laps.json"), [1e9]
        st = _kept_store(path, wall)
        drive = Drive(st, lap=4)
        for _ in range(3):
            drive.lap_of(90.0)
        drive.run(5.0, 50.0)
        st.reset_analysis({"active": True})
        other = Drive(st, lap=1)
        other.lap_of(80.0)
        other.lap_of(80.0)
        other.run(5.0, 50.0)
        st.reset_analysis({"active": False})
        drive.run(2.0, 50.0)
        assert st.fuel()["laps"] == 2, st.fuel()


def t_without_the_shared_engine_the_hud_values_are_absent():
    st = tm.TelemetryStore()
    Drive(st).run(1.0, 50.0)
    assert st.data()["dash"] is None and st.trace() == [], "no shared engine, no HUD values"


def t_a_return_to_the_garage_keeps_the_hud_laps():
    st = tm.TelemetryStore(dash=de)
    car = Drive(st)
    car.run(10.0, 50.0, 0.03)
    car.line(91.0)
    car.lap_of(90.0)
    car.lap_of(90.5)
    car.run(4.0, 50.0, 0.03)
    before = st.data()["dash"]
    car.run(5.0, 0.0, flags=0)
    car.x += 2000.0
    car.run(5.0, 50.0, 0.03)
    after = st.data()["dash"]
    assert before["ref_s"] is not None and after["ref_s"] == before["ref_s"], \
        "a garage visit with a best lap set is no new session: %r -> %r" % (before["ref_s"], after["ref_s"])
    assert after["avg_s"] == before["avg_s"] and after["fuel"]["per_lap"] == before["fuel"]["per_lap"]


def t_a_replay_start_clears_the_hud_values():
    st = tm.TelemetryStore(dash=de)
    car = Drive(st)
    car.run(10.0, 50.0)
    car.line(91.0)
    car.lap_of(90.0)
    car.run(4.0, 50.0)
    assert st.data()["dash"]["ref_s"] is not None
    st.reset_analysis({"active": True})
    assert st.data()["dash"] is None and st.trace() == [], "the replay starts from nothing: no values until its first packet"


def t_trace_times_are_the_relay_clock():
    st = tm.TelemetryStore(dash=de)
    car = Drive(st)
    car.run(8.0, 50.0)
    samples = st.trace()
    times = [s["t"] for s in samples]
    assert times == sorted(set(times)), "strictly increasing, so the HUD never redraws a sample"
    assert times[-1] == round(car.now() - 1.0 / HZ, 3), "the newest sample is the last packet's time"
    assert times[-1] - times[0] <= 5.0, "five seconds, the HUD's window"


def _hud():
    with open(os.path.join(ROOT, "src", "obs", "hud.html"), encoding="utf-8") as fh:
        return fh.read()


def t_the_relay_serves_the_shared_widgets_to_the_hud():
    import test_console_gate as gate
    srv = gate._serve()
    try:
        code, body = gate._get(srv.server_address[1], "/telemetry-widgets.js")
    finally:
        srv.shutdown()
    assert code == 200 and "TelemetryWidgets" in body, (code, body[:200])
    assert '<script src="/telemetry-widgets.js"></script>' in _hud(), "the HUD loads the shared widgets"


def t_the_hud_says_once_when_the_shared_widgets_did_not_load():
    hud = _hud()
    block = hud[hud.index("const TW = window.TelemetryWidgets;"):hud.index("function renderShared(")]
    assert "else if (!twMissing)" in block and "twMissing = true;" in block and "console.warn(" in block, \
        f"tyres, delta and fuel freezing without the widgets is logged, once: {block}"
    poll = hud[hud.index("async function pollData()"):]
    assert "let twMissing = false;" in hud[:hud.index("async function pollData()")] and "let twMissing" not in poll, \
        "the once-flag lives outside the poll"


def t_the_trace_route_sends_the_whole_window():
    import test_telemetry_endpoints as ep
    st = tm.TelemetryStore(dash=de)
    plain = _plain(50.0, 1, 50.0, (80.0,) * 4, -1, -1, tm.FLAG_ON_TRACK, 0.0, 255, 0, 1000)
    for i in range(8 * 60):
        st.update(tm.parse_packet(plain), 1000.0 + i / 60.0)
    srv, get = ep._serve(st)
    try:
        status, _, body = get("/telemetry/trace")
    finally:
        srv.shutdown()
    samples = json.loads(body)["samples"]
    assert status == 200 and samples == st.trace(), "the route sends the store's trace"
    assert samples[-1]["t"] - samples[0]["t"] > 4.9, "five seconds of 60 Hz packets, the HUD's window"
    assert len(samples) <= 152, "about 30 samples a second, as before: %d" % len(samples)
    assert all(s["throttle"] == round(s["throttle"], 3) for s in samples), "pedals rounded to 3 places"


def t_the_hud_renders_the_shared_values_with_the_shared_formatters():
    html = _hud()
    poll = html[html.index("async function pollData"):html.index("async function pollTrace")]
    assert "d.dash" in poll, "the HUD reads the shared engine's values"
    for call in ("TW.temp(", "TW.band(now, unit, s.tyre_bands)", "TW.delta(", "TW.lapTime(s.predicted_s)", "TW.lapTime(s.avg_s)"):
        assert call in poll, "the HUD formats with the shared widgets: " + call
    for legacy in ("d.tyres", "d.delta", "d.predicted", "d.avg_lap", "d.has_reference", "d.fuel"):
        assert legacy not in poll, "no value from the relay's own lap engine: " + legacy


def t_the_fuel_line_stays_in_its_column():
    import re
    html = _hud()
    rule = lambda sel: re.search(sel + r"\{([^}]*)\}", html).group(1)
    px = lambda body, key: float(re.search(key + r":(\d+)px", body).group(1))
    fuel, rows = rule("#tele-fuel"), rule("#tele-fuel .tf")
    assert "display:block" not in fuel and "width" not in fuel, \
        "the slot stays a flex box without a fixed width, so the builder's alignment works"
    assert px(fuel, "left") + px(rows, "max-width") <= px(rule("#tele-avg"), "left"), \
        "the fuel rows end before the AVG LAP column"
    assert "text-overflow:ellipsis" in rule("#tele-fuel .tf-row"), "a long row ellipsizes, never clips mid-character"
    poll = html[html.index("async function pollData"):html.index("async function pollTrace")]
    assert 'className = "tf"' in poll and 'className = "tf-row"' in poll and "TW.clock(f.time_left_s)" in poll, \
        "one inner block holds the level and two smaller rows"


def t_the_fuel_slot_keeps_room_for_its_three_rows():
    import re
    html = _hud()
    rule = lambda sel: re.search(sel + r"\{([^}]*)\}", html).group(1)
    num = lambda body, key: float(re.search(key + r":([\d.]+)", body).group(1))
    fuel, row = rule("#tele-fuel"), rule("#tele-fuel .tf-row")
    level = num(rule("#tele-pred,#tele-fuel,[^{]*"), "line-height")
    needed = level + 2 * num(row, "font-size") * num(row, "line-height")
    assert re.search(r"min-height:[\d.]+em", fuel) and num(fuel, "min-height") >= needed, \
        "a one-line height saved in a league layout must not clip the fuel level"
    assert "align-items:flex-start" in fuel, "the level stays on the line of AVG LAP and DISTANCE"


def t_the_hud_values_without_the_shared_widgets_keep_updating():
    html = _hud()
    poll = html[html.index("async function pollData"):html.index("async function pollTrace")]
    first_tw = poll.index("TW.")
    for own in ('"tele-dist"', '"tele-top"', '"tele-car"', '"tele-steer"', '"tele-clock"'):
        assert poll.index(own) < first_tw, "set before any shared widget call: " + own
    assert "if (TW" in poll, "the shared values wait for the widget script"


def t_the_time_of_day_is_an_icon_and_hours_and_minutes_without_a_box():
    import re
    html = _hud()
    own = re.search(r"#tele-clock\{([^}]*)\}", html).group(1)
    assert "background" not in own, "the time of day stands on the game picture"
    icon = re.search(r"#tele-clock::before\{(.*)", html, re.S).group(1).split("/* Tyre blocks")[0]
    assert "background:currentColor" in icon and "--clock-icon:url(" in icon, "the icon follows the text colour"
    assert "clock.textContent = d.time_of_day.slice(0, 5);" in html, "no seconds"


def t_a_shown_negative_delta_is_green():
    poll = _hud()
    assert 'const sign = TW.deltaSign(s.delta_s);' in poll and \
        'sign === "faster" ? "#3ce07f" : sign === "slower" ? "#ff7b7b" : ""' in poll, \
        "the colour follows the sign the shown text has, an even 0.00 keeps the plain colour"


def t_the_delta_text_and_its_sign_agree():
    import test_telemetry_sender as ts
    vals = [0.004, -0.004, 0.005, -0.005, 0.3, -0.3, 0.0, None]
    got = ts._node("var window = {};\n" + ts._text(ts.WIDGETS_JS) + "\nvar W = window.TelemetryWidgets;"
                   "\nconsole.log(JSON.stringify(" + json.dumps(vals) + ".map(v => [W.delta(v), W.deltaSign(v)])));")
    if got is None:
        return
    assert got == [["0.00", "even"], ["0.00", "even"], ["+0.01", "slower"], ["-0.01", "faster"],
                   ["+0.30", "slower"], ["-0.30", "faster"], ["0.00", "even"], ["-", None]], \
        f"the sign comes from the shown text, so 0.00 is even and +0.01 is slower: {got}"
    src = ts._text(ts.WIDGETS_JS)
    assert 'attr(w.v.parentNode, "data-sign", deltaSign(d));' in src, "the widget's data-sign uses the same sign"


def t_the_hud_keeps_its_overlay_hooks():
    html = _hud()
    for hook in ('class="tw" data-w="fl"', 'class="ta" data-a="rr"', 'id="tele-delta-val"',
                 'id="tele-delta-arrow"', ".tw[data-band=\"critical\"]"):
        assert hook in html, "league overlay CSS targets " + hook


def t_the_delta_sits_in_a_dark_box_below_the_in_game_timer():
    import re
    with open(os.path.join(ROOT, "src", "obs", "hud.html"), encoding="utf-8") as fh:
        html = fh.read()
    rule = re.search(r"#tele-delta\{([^}]*)\}", html).group(1)
    top = int(re.search(r"top:(\d+)px", rule).group(1))
    assert top > 281, "GT7 shows its timer down to y 281 and FINAL LAP above it"
    alpha = float(re.search(r"background:rgba\([\d,]+,([.\d]+)\)", rule).group(1))

    def lum(rgb):
        c = [v / 255 / 12.92 if v / 255 <= .03928 else ((v / 255 + .055) / 1.055) ** 2.4 for v in rgb]
        return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]

    box = lum([v * alpha + 235 * (1 - alpha) for v in (9, 12, 17)])     # over a bright sky
    block = html[html.index('const delta = document.getElementById("tele-delta")'):]
    colors = set(re.findall(r'"#([0-9a-f]{6})"', block[:block.index("TW.lapTime")]))
    assert len(colors) == 2, colors
    for c in colors:
        ratio = (lum([int(c[i:i + 2], 16) for i in (0, 2, 4)]) + .05) / (box + .05)
        assert ratio >= 4.5, f"#{c} reads at {ratio:.1f}:1 over a bright sky"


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
