#!/usr/bin/env python3
"""Driver dashboard engine (#1392). Run: python3 tests/test_gt7_dash_engine.py"""
import ast, importlib.util, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "src", "scripts", "gt7_dash_engine.py")
sys.path.insert(0, os.path.dirname(SRC))

_spec = importlib.util.spec_from_file_location("gt7_dash_engine", SRC)
de = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(de)

HZ = 20


def _plain(speed=0.0, rpm=0.0, alert=(0, 0), gear=0x00, throttle=0, brake=0, fuel=50.0,
           cap=100.0, tyres=(80.0, 80.0, 80.0, 80.0), lap=0, total_laps=0, best_ms=-1,
           last_ms=-1, position=-1, cars=-1, flags=1, x=0.0, z=0.0, car_id=1):
    b = bytearray(0x128)
    struct.pack_into("<fff", b, 0x04, x, 0.0, z)
    struct.pack_into("<f", b, 0x3C, rpm)
    struct.pack_into("<ff", b, 0x44, fuel, cap)
    struct.pack_into("<f", b, 0x4C, speed)
    struct.pack_into("<4f", b, 0x60, *tyres)
    struct.pack_into("<hh", b, 0x74, lap, total_laps)
    struct.pack_into("<ii", b, 0x78, best_ms, last_ms)
    struct.pack_into("<hh", b, 0x84, position, cars)
    struct.pack_into("<HH", b, 0x88, *alert)
    struct.pack_into("<H", b, 0x8E, flags)
    struct.pack_into("<i", b, 0x124, car_id)
    b[0x90], b[0x91], b[0x92] = gear, throttle, brake
    return bytes(b)


class _Sim(object):
    """Drives a DashEngine with packets at 20 Hz on integer ticks."""

    def __init__(self, fuel=60.0, lap=1):
        self.eng = de.DashEngine()
        self.tick = 0
        self.lap = lap
        self.fuel = fuel
        self.x = 0.0
        self.last_ms = -1
        self.next_last_ms = None
        self.tyres = (80.0, 80.0, 80.0, 80.0)

    def run(self, seconds, speed=50.0, fuel_per_s=0.0, flags=1, **extra):
        for _ in range(int(round(seconds * HZ))):
            self.packet(speed=speed, flags=flags, **extra)
            self.fuel -= fuel_per_s / HZ
            self.x += speed / HZ

    def box(self, seconds, fuel_per_s=0.0):
        """GT7 blinks `loading` as it moves the car into the pits."""
        self.packet(speed=16.0, flags=1 | 4)
        self.run(seconds, speed=0.0, fuel_per_s=fuel_per_s)

    def packet(self, **fields):
        fields.setdefault("tyres", self.tyres)
        pkt = de.parse(_plain(lap=self.lap, fuel=self.fuel, last_ms=self.last_ms,
                              x=self.x, **fields))
        self.eng.update(pkt, self.tick / float(HZ))
        self.tick += 1
        if self.next_last_ms is not None:
            self.last_ms, self.next_last_ms = self.next_last_ms, None

    def line(self, lap_s):
        """Cross the line; GT7's last_ms follows one packet later."""
        self.lap += 1
        self.next_last_ms = int(round(lap_s * 1000))

    def lap_of(self, seconds, litres=3.0, speed=50.0):
        self.run(seconds, speed=speed, fuel_per_s=litres / seconds)
        self.line(seconds)

    def snap(self):
        return self.eng.snapshot()


def _three_clean(sim):
    sim.lap_of(95.0)
    for _ in range(3):
        sim.lap_of(90.0)


def t_parse_reads_gear_shift_point_and_laps():
    p = de.parse(_plain(gear=0x43, alert=(7000, 7800), total_laps=12))
    assert p.gear == 3 and p.suggested_gear == 4, "low nibble is the gear, high nibble the suggestion"
    assert p.rpm_alert_min == 7000 and p.rpm_alert_max == 7800, "GT7's shift light range"
    assert p.total_laps == 12, "total laps at 0x76"
    assert de.parse(_plain(gear=0xF2)).suggested_gear is None, "suggested gear 15 means none"
    assert de.parse(b"\0" * 0x100) is None, "a short buffer parses to None"


def t_shift_flashes_at_gt7s_point():
    eng = de.DashEngine()
    eng.update(de.parse(_plain(rpm=6999.0, alert=(7000, 7800))), 0.0)
    assert eng.snapshot()["shift"] is False, "below GT7's shift point no flash"
    eng.update(de.parse(_plain(rpm=7000.0, alert=(7000, 7800))), 0.05)
    assert eng.snapshot()["shift"] is True, "at GT7's shift point the light flashes"
    assert eng.snapshot()["rpm_max"] == 7800, "rpm_max is GT7's upper alert rpm"


def t_clean_laps_drive_the_average_and_fuel():
    sim = _Sim()
    _three_clean(sim)
    sim.run(4.0)
    s = sim.snap()
    fuel = s["fuel"]
    assert s["clean_laps"] == 3, "the out lap stays out, three clean laps count: %r" % s["clean_laps"]
    assert abs(s["avg_s"] - 90.0) < 1e-6, "average of three 90 s laps: %r" % s["avg_s"]
    assert abs(fuel["per_lap"] - 3.0) < 1e-3, "3 L per clean lap: %r" % fuel["per_lap"]
    assert fuel["laps_left"] == fuel["level"] / fuel["per_lap"], "laps left = level / per lap"
    assert fuel["time_left_s"] == fuel["laps_left"] * s["avg_s"], "time left = laps left x avg"


def t_fuel_per_lap_counts_every_driven_lap():
    sim = _Sim()
    _three_clean(sim)                                       # join lap (not seen from the line) + 3 x 3 L
    sim.run(60.0, fuel_per_s=3.6 / 90)
    sim.run(3.0, speed=0.0)
    sim.run(2.0, speed=0.0, fuel_per_s=-10.0)               # refuel: never cancels the burn
    sim.run(27.0, fuel_per_s=0.0)
    sim.line(92.0)                                          # in lap: 2.4 L
    sim.lap_of(110.0, litres=4.2, speed=41.0)               # out lap, also over 110 %
    sim.lap_of(100.0, litres=3.3, speed=45.0)               # slow lap
    sim.run(2.0)
    sim.lap += 1                                            # a counter blip, no lap
    sim.run(4.0)
    fuel = sim.snap()["fuel"]
    burns = [3.0, 3.0, 3.0, 2.4, 4.2, 3.3]
    assert fuel["laps"] == 6, "in, out, slow and pit laps count, the join lap and a blip do not: %r" % fuel["laps"]
    assert abs(fuel["per_lap"] - sum(burns) / 6) < 1e-3, "every driven lap's burn: %r" % fuel["per_lap"]
    assert abs(sim.snap()["avg_s"] - 90.0) < 1e-6, "the lap time average keeps the clean laps only"
    assert fuel["time_left_s"] == fuel["laps_left"] * sim.snap()["avg_s"], "time left = laps left x clean average"


def t_the_first_lap_projects_its_fuel_use():
    sim = _Sim(fuel=60.0)
    sim.eng.lap_length_m = 4500.0
    sim.run(20.0, fuel_per_s=3.0 / 90)
    assert sim.eng.fuel()["per_lap"] is None, "a fifth of a lap says nothing yet"
    sim.run(15.0, fuel_per_s=3.0 / 90)
    fuel = sim.eng.fuel()
    assert abs(fuel["per_lap"] - 3.0) < 0.05 and fuel["projected"] and fuel["laps"] == 0, fuel
    assert fuel["laps_left"] == fuel["level"] / fuel["per_lap"]
    sim.line(60.0)
    sim.run(1.0, fuel_per_s=3.0 / 90)
    assert abs(sim.eng.fuel()["per_lap"] - 3.0) < 0.05, "the joined lap still counts once the next one runs"
    sim.run(89.0, fuel_per_s=3.6 / 90)
    sim.line(90.0)
    sim.run(4.0, fuel_per_s=3.0 / 90)
    fuel = sim.eng.fuel()
    assert not fuel["projected"] and fuel["laps"] == 1 and abs(fuel["per_lap"] - 3.6) < 0.05, "a measured lap replaces the projection"


def t_without_a_track_length_nothing_is_projected():
    sim = _Sim()
    sim.run(80.0, fuel_per_s=3.0 / 90)
    fuel = sim.eng.fuel()
    assert fuel["per_lap"] is None and fuel["projected"] is False, fuel


def _measured():
    sim = _Sim()
    _three_clean(sim)
    sim.run(4.0, best_ms=90000)
    return sim.eng.measured()


def t_laps_from_before_a_restart_count_on():
    doc = _measured()
    assert doc["lap"] == 5 and len(doc["burns"]) == 3 and doc["laps_s"] == [90.0] * 3, doc
    sim = _Sim(lap=6)
    assert sim.eng.resumes(doc) is None, "no packet yet"
    sim.run(1.0, best_ms=90000)
    assert sim.eng.resumes(doc) is True
    sim.eng.resume(doc)
    snap = sim.snap()
    assert snap["fuel"]["laps"] == 3 and abs(snap["fuel"]["per_lap"] - 3.0) < 0.01 and not snap["fuel"]["projected"]
    assert snap["avg_s"] == 90.0 and sim.eng.resumed_s == [90.0] * 3
    sim.lap_of(90.0, litres=5.0)
    sim.run(4.0)
    sim.lap_of(88.0, litres=5.0)
    sim.run(4.0)
    snap = sim.snap()
    assert snap["fuel"]["laps"] == 4 and abs(snap["fuel"]["per_lap"] - 3.5) < 0.01, snap["fuel"]
    assert snap["optimal_s"] <= 88.1, "the kept laps have no sectors and never hide a faster lap"


def t_another_session_takes_no_laps_from_before_a_restart():
    doc = _measured()
    for what, lap, fields, want in (
            ("another car", 6, dict(car_id=2, best_ms=90000), False),
            ("an earlier lap", 2, dict(best_ms=90000), False),
            ("a slower best lap", 6, dict(best_ms=95000), False),
            ("no best lap shown", 6, dict(best_ms=-1), None),
            ("the menu", 6, dict(flags=0, best_ms=90000), None),
            ("a faster best lap", 6, dict(best_ms=89000), True)):
        sim = _Sim(lap=lap)
        sim.packet(speed=50.0, **fields)
        assert sim.eng.resumes(doc) is want, (what, sim.eng.resumes(doc))


def t_the_roll_from_the_grid_to_the_line_is_no_lap():
    # GT7 may show lap -1 while the race loads, so lap 0 starts with a counter step.
    sim = _Sim(fuel=100.0, lap=-1)
    sim.run(5, speed=0.0)
    sim.lap = 0
    sim.run(15, speed=20.0, fuel_per_s=0.35 / 15)
    sim.lap = 1
    sim.lap_of(100, litres=11.0)
    sim.run(4, speed=50.0)
    fuel = sim.eng.fuel()
    assert abs(fuel["per_lap"] - 11.0) < 0.1 and fuel["laps"] == 1, fuel
    assert sim.eng.reference()[0] > 90, "the roll must not become the delta's reference"


def _blip_gap_and_skip(sim):
    """Three clean 3 L laps, then a loading blip reading 0 L, a 3 s gap burning 1 L and
    a lap counter jumping by two."""
    _three_clean(sim)
    sim.run(30.0, fuel_per_s=3.0 / 90)
    saved = sim.fuel
    sim.fuel = 0.0
    sim.run(0.1, flags=1 | 4)                               # loading: GT7 reads the tank as empty
    sim.fuel = saved
    sim.run(60.0, fuel_per_s=3.0 / 90)
    sim.line(90.0)                                          # 3 L burned while driving
    sim.run(30.0, fuel_per_s=3.0 / 90)
    sim.tick += 3 * HZ
    sim.fuel -= 1.0                                         # burned in a gap nobody saw
    sim.run(60.0, fuel_per_s=3.0 / 90)
    sim.line(90.0)
    sim.run(90.0, fuel_per_s=6.0 / 90)                      # two laps' fuel, then the counter skips one
    sim.lap += 1
    sim.line(180.0)
    sim.run(4.0)


def t_fuel_counts_only_what_was_seen_burning():
    sim = _Sim()
    _blip_gap_and_skip(sim)
    fuel = sim.snap()["fuel"]
    assert fuel["laps"] == 5, "the skipped-counter lap does not count, the others do: %r" % fuel["laps"]
    assert abs(fuel["per_lap"] - 3.0) < 0.01, \
        "a loading blip, an unseen gap and a skipped lap add no fuel: %r" % fuel["per_lap"]


def t_no_packet_means_not_ready():
    eng = de.DashEngine()
    assert not eng.ready(), "no packet yet, no values to show"
    eng.update(de.parse(_plain()), 0.0)
    assert eng.ready()


def t_dirty_laps_stay_out():
    sim = _Sim()
    _three_clean(sim)
    sim.run(40.0, fuel_per_s=3.0 / 90)
    sim.run(2.5, speed=0.0)
    sim.run(47.5, fuel_per_s=3.0 / 90)
    sim.line(90.0)
    sim.lap_of(90.0)
    sim.run(30.0, fuel_per_s=3.0 / 90)
    sim.run(2.0, fuel_per_s=-5.0)
    sim.run(58.0, fuel_per_s=3.0 / 90)
    sim.line(90.0)
    sim.lap_of(90.0)
    sim.run(45.0, fuel_per_s=3.0 / 90)
    sim.run(0.05, flags=1 | 4)
    sim.run(45.0, fuel_per_s=3.0 / 90)
    sim.line(90.0)
    sim.lap_of(100.0, litres=3.0, speed=45.0)
    sim.run(4.0)
    s = sim.snap()
    assert s["clean_laps"] == 5, \
        "standstill, refuel, loading and slow laps stay out, the laps after a first-half stop count: %r" % s["clean_laps"]
    assert abs(s["avg_s"] - 90.0) < 1e-6, "the average stays at the clean 90 s: %r" % s["avg_s"]


def _stop_at(sim, at_s, refuel=False):
    sim.run(at_s, fuel_per_s=3.0 / 90)
    sim.box(2.5, -5.0 if refuel else 0.0)
    sim.run(87.5 - at_s, fuel_per_s=3.0 / 90)
    sim.line(90.0)


def t_a_stop_in_the_second_half_makes_the_next_lap_the_out_lap():
    for refuel in (False, True):
        sim = _Sim()
        _three_clean(sim)
        _stop_at(sim, 60.0, refuel)
        sim.lap_of(90.0)
        sim.run(4.0)
        assert sim.snap()["clean_laps"] == 3, "refuel %s: the in lap and the out lap stay out: %r" % (
            refuel, sim.snap()["clean_laps"])
        sim.lap_of(90.0)
        sim.run(4.0)
        assert sim.snap()["clean_laps"] == 4, "refuel %s: the lap after the out lap counts" % refuel


def t_a_stop_in_the_first_half_is_the_pit_lap_and_the_next_lap_counts():
    for refuel in (False, True):
        sim = _Sim()
        _three_clean(sim)
        _stop_at(sim, 20.0, refuel)
        sim.run(4.0)
        assert sim.snap()["clean_laps"] == 3, "refuel %s: the lap with the stop stays out" % refuel
        sim.lap_of(86.0)
        sim.run(4.0)
        assert sim.snap()["clean_laps"] == 4, "refuel %s: the lap after a first-half stop is no out lap: %r" % (
            refuel, sim.snap()["clean_laps"])


def t_slow_lap_rule_uses_the_session_best():
    sim = _Sim()
    _three_clean(sim)
    sim.lap_of(98.0, speed=46.0)
    sim.run(4.0)
    assert sim.snap()["clean_laps"] == 4, "a lap at 109 % of the best still counts"


def t_optimal_lap_takes_the_best_sectors_capped_at_the_fastest():
    sim = _Sim()
    sim.lap_of(40.0, speed=27.5)
    fast, slow = 50.0, 25.0
    for first, second in ((fast, slow), (slow, fast)):
        sim.run(600.0 / first, speed=first)
        sim.run(500.0 / second, speed=second)
        sim.line(600.0 / first + 500.0 / second)
    sim.run(4.0)
    want = 1000.0 / fast + 100.0 / slow
    got = sim.snap()["optimal_s"]
    assert abs(got - want) < 0.05, "best full sectors plus the fastest lap's remainder: %r vs %r" % (got, want)
    assert got < 32.0 - 1.0, "the optimal lap beats both laps: %r" % got

    sim = _Sim()
    sim.lap_of(30.0, speed=33.0)
    sim.lap_of(20.0, speed=50.0)
    sim.lap_of(21.0, speed=50.0)
    sim.run(4.0)
    got = sim.snap()["optimal_s"]
    assert abs(got - 20.0) < 1e-9, "a slower lap at the same pace gains nothing: %r" % got
    assert got <= 20.0, "the optimal lap never exceeds the fastest lap: %r" % got


def t_optimal_lap_compares_full_sectors_only():
    sim = _Sim()
    sim.lap_of(61.0, speed=20.0)
    sim.run(4.0, speed=50.0)
    sim.run(16.0, speed=50.0)
    sim.run(40.2, speed=5.0)
    sim.line(60.2)
    sim.run(2.5, speed=80.0)
    sim.run(20.0, speed=40.0)
    sim.run(39.8, speed=5.0)
    sim.line(62.3)
    sim.run(4.0)
    want = 60.2 - 1.5
    got = sim.snap()["optimal_s"]
    assert abs(got - want) < 0.05, \
        "1201 m and 1199 m laps: only the 1.5 s of the first sector is a real gain: %r vs %r" % (got, want)


def t_optimal_lap_counts_the_fastest_laps_sectors_only():
    sim = _Sim()
    sim.lap_of(61.0, speed=20.0)
    sim.run(2.5, speed=80.0)
    sim.run(20.0, speed=40.0)
    sim.run(40.2, speed=5.0)
    sim.line(62.7)
    sim.run(4.0, speed=50.0)
    sim.run(16.0, speed=50.0)
    sim.run(39.8, speed=5.0)
    sim.line(59.8)
    sim.run(4.0)
    want = 59.8 - 1.5
    got = sim.snap()["optimal_s"]
    assert abs(got - want) < 0.05, \
        "fastest 1199 m lap plus the 1201 m lap's 1.5 s faster first sector: %r vs %r" % (got, want)


def t_optimal_lap_uses_the_laps_inside_110_percent():
    sim = _Sim()
    sim.lap_of(101.0, speed=12.0)
    sim.run(2.0, speed=100.0)
    sim.run(100.0, speed=10.0)
    sim.line(102.0)
    sim.lap_of(80.0, speed=15.0)
    sim.run(4.0)
    s = sim.snap()
    assert s["clean_laps"] == 1, "the 102 s lap is over 110 %% of 80 s: %r" % s["clean_laps"]
    assert abs(s["optimal_s"] - 80.0) < 1e-6, \
        "a lap outside 110 %% gives no sector to the optimal lap: %r" % s["optimal_s"]


def t_a_paused_lap_is_the_reference_of_the_next():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.run(45.0)
    sim.run(300.0, flags=1 | 2)
    sim.run(45.0)
    sim.line(90.0)
    sim.run(30.0)
    s = sim.snap()
    assert s["clean_laps"] == 1 and s["ref_s"] == 90.0, "five minutes of pause do no harm: %r" % s["ref_s"]
    before = s["delta_s"]
    sim.run(20.0, flags=1 | 2)
    assert abs(sim.snap()["delta_s"] - before) < 0.02, "the delta stands still while the game is paused"


def t_a_dirty_accumulated_lap_never_sets_the_best():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.run(30.0, fuel_per_s=3.0 / 90)
    sim.run(60.0, flags=1 | 4)
    sim.run(30.0, fuel_per_s=3.0 / 90)
    sim.line(95.0)
    for _ in range(3):
        sim.lap_of(90.0)
    sim.run(4.0)
    s = sim.snap()
    assert s["avg_s"] is not None and abs(s["avg_s"] - 90.0) < 1e-6, \
        "a lap with a loading screen never sets the best by its short accumulated time: %r" % s["avg_s"]
    assert s["clean_laps"] == 3, "the three laps after it count: %r" % s["clean_laps"]


def t_a_mid_lap_join_never_sets_the_best():
    sim = _Sim()
    sim.run(30.0, fuel_per_s=3.0 / 90)
    sim.line(-0.001)
    for _ in range(3):
        sim.lap_of(90.0)
    sim.run(4.0)
    s = sim.snap()
    assert s["avg_s"] is not None and abs(s["avg_s"] - 90.0) < 1e-6, \
        "a short accumulated first lap does not push the next laps over 110 %%: %r" % s["avg_s"]
    assert s["clean_laps"] == 3, "the three full laps count: %r" % s["clean_laps"]


def t_a_lap_counter_blip_never_sets_the_best():
    sim = _Sim()
    for _ in range(3):
        sim.lap_of(90.0)
    sim.run(2.0, fuel_per_s=3.0 / 90)
    sim.lap += 1
    sim.run(30.0, fuel_per_s=3.0 / 90)
    s = sim.snap()
    assert s["avg_s"] is not None and abs(s["avg_s"] - 90.0) < 1e-6, \
        "a 2 s lap without a GT7 time is no lap: %r" % s["avg_s"]
    assert abs(s["ref_s"] - 90.0) < 1e-6, "the reference stays the 90 s lap: %r" % s["ref_s"]
    assert s["clean_laps"] == 2, "the out lap and the blip stay out: %r" % s["clean_laps"]


def t_slow_laps_leave_the_average_when_a_faster_lap_comes():
    sim = _Sim()
    sim.lap_of(100.0, speed=45.0)
    sim.lap_of(99.0, litres=4.0, speed=45.0)
    sim.run(4.0)
    assert abs(sim.snap()["avg_s"] - 99.0) < 1e-6, "the 99 s lap counts at first"
    sim.lap_of(89.0, litres=3.0)
    sim.run(4.0)
    s = sim.snap()
    assert abs(s["avg_s"] - 89.0) < 1e-6, "99 s is over 110 %% of 89 s and leaves the average: %r" % s["avg_s"]
    assert abs(s["fuel"]["per_lap"] - 3.5) < 1e-3, "its fuel still counts in the per-lap use: %r" % s["fuel"]["per_lap"]
    assert s["clean_laps"] == 1, "one lap within 110 %%: %r" % s["clean_laps"]


def t_delta_and_prediction_follow_the_reference():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.lap_of(90.0, speed=50.0)
    sim.run(46.0, speed=50.0 * 45.0 / 46.0)
    s = sim.snap()
    assert abs(s["delta_s"] - 1.0) < 0.1, "1 s behind at half distance: %r" % s["delta_s"]
    assert abs(s["predicted_s"] - 91.0) < 0.1, "prediction = reference + delta: %r" % s["predicted_s"]
    assert s["delta_trend"] == "up", "losing time reads as up: %r" % s["delta_trend"]
    assert s["ref_s"] == 90.0, "the delta's reference is the fastest clean lap: %r" % s["ref_s"]


def t_a_chosen_reference_lap_sets_delta_prediction_and_trend():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.lap_of(90.0, speed=50.0)
    sim.run(46.0, speed=50.0 * 45.0 / 46.0)
    before = sim.snap()
    slow = (100.0, [0.0, 4500.0], [0.0, 100.0])            # a steady 100 s lap
    view = sim.eng.reference_view(slow)
    assert abs(view["delta_s"] - (46.0 - 50.0)) < 0.1, "4 s ahead of the 100 s lap at half distance: %r" % view["delta_s"]
    assert abs(view["predicted_s"] - (100.0 + view["delta_s"])) < 1e-9 and view["ref_s"] == 100.0
    assert view["delta_trend"] == "down", "gaining on the 100 s lap reads as down: %r" % view["delta_trend"]
    assert sim.snap() == before, "a chosen reference never changes the engine's own values"
    own = sim.eng.reference_view(sim.eng._ref)
    assert own["delta_s"] == before["delta_s"] and own["delta_trend"] == before["delta_trend"], \
        "the engine's own reference gives the engine's own delta and trend"
    assert de.DashEngine().reference_view(slow)["delta_s"] is None, "no lap yet, no delta"
    sim.run(2.0, speed=20.0)
    assert sim.eng.reference_view(slow)["delta_trend"] == "up", \
        "the trend reads the last 1.5 s, not the whole lap that is still ahead"


def t_a_handed_over_reference_gives_the_delta_from_the_first_lap_at_the_line():
    sim = _Sim()
    ref = (90.0, [0.0, 4500.0], [0.0, 90.0])                # a steady 90 s lap of 4500 m
    sim.run(30.0)                                          # joined mid-lap
    assert sim.eng.adopt_reference(*ref) is True
    assert sim.snap()["delta_s"] is None, "a lap opened mid-track has no delta"
    sim.line(60.0)
    sim.run(46.0, speed=50.0 * 45.0 / 46.0)
    s = sim.snap()
    assert s["ref_s"] == 90.0 and abs(s["delta_s"] - 1.0) < 0.1, s["delta_s"]
    assert sim.eng.adopt_reference(80.0, [0.0, 4500.0], [0.0, 80.0]) is False, "an own reference is never replaced"


def t_a_handed_over_reference_of_another_track_is_dropped_at_the_line():
    sim = _Sim()
    sim.run(10.0)
    sim.eng.adopt_reference(60.0, [0.0, 3000.0], [0.0, 60.0])
    sim.line(10.0)
    sim.lap_of(90.0)                                      # 4500 m, not 3000 m
    sim.run(5.0)
    assert sim.snap()["ref_s"] == 90.0, "the wrong length drops the handed lap, the own clean lap takes over"


def t_a_handed_over_reference_faster_than_the_sessions_best_is_dropped():
    sim = _Sim()
    sim.run(10.0)
    sim.eng.adopt_reference(85.0, [0.0, 4500.0], [0.0, 85.0])
    sim.packet(best_ms=88000)
    assert sim.snap()["ref_s"] is None, "GT7 says no lap of this session was that fast"


def t_an_empty_handed_reference_is_not_taken():
    eng = de.DashEngine()
    assert eng.adopt_reference(90.0, [], []) is False and eng.reference() is None, "an empty lap is no reference"
    assert eng.adopt_reference(90.0, [0.0, 1.0], [0.0]) is False, "one time per distance"


def t_the_engine_hands_out_its_own_reference():
    sim = _Sim()
    assert sim.eng.reference() is None
    sim.lap_of(95.0)
    sim.lap_of(90.0)
    sim.run(1.0)
    lap_s, dists, times = sim.eng.reference()
    assert lap_s == 90.0 and len(dists) == len(times) and abs(dists[-1] - 4500.0) < 60, (lap_s, dists[-1])


def t_the_delta_trend_reads_down_flat_and_none():
    sim = _Sim()
    assert sim.snap()["delta_trend"] is None, "no reference, no trend"
    sim.lap_of(95.0)
    sim.lap_of(90.0)
    sim.run(3.0, speed=60.0)
    assert sim.snap()["delta_trend"] == "down", "gaining time reads as down"
    sim.run(3.0)
    assert sim.snap()["delta_trend"] == "flat", "the reference pace reads as flat"
    sim.line(90.0)
    sim.packet(speed=50.0)
    assert sim.snap()["delta_trend"] is None, "a new lap starts the trend over"


def t_gt7_time_only_within_its_window_and_only_a_new_value():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.run(90.0)
    sim.lap += 1
    sim.run(4.0)
    assert abs(sim.snap()["ref_s"] - 90.0) < 0.1, "GT7's unchanged 95 s is not this lap's: %r" % sim.snap()["ref_s"]
    sim.run(84.0)
    sim.lap += 1
    sim.run(3.5)
    sim.last_ms = 70000
    sim.run(1.0)
    assert abs(sim.snap()["ref_s"] - 88.0) < 0.1, "a GT7 value after 3 s is not this lap's: %r" % sim.snap()["ref_s"]


def t_an_equal_gt7_time_is_the_next_laps_time_too():
    sim = _Sim()
    sim.lap_of(95.0)
    for _ in range(2):
        sim.run(90.0)
        sim.line(90.004)
    sim.run(6.0)
    s = sim.snap()
    assert s["avg_s"] == 90.004 and s["ref_s"] == 90.004, \
        "GT7 repeats 90.004 s for a lap of that length: both laps take it: %r" % [s["avg_s"], s["ref_s"]]
    sim.run(79.0)
    sim.line(90.004)
    sim.run(6.0)
    assert abs(sim.snap()["ref_s"] - 85.0) < 1e-6, \
        "an unchanged value that does not fit the lap is not its time: %r" % sim.snap()["ref_s"]


def t_an_equal_gt7_time_never_times_a_mid_lap_join():
    sim = _Sim()
    sim.last_ms = 30000
    sim.run(30.0)
    sim.lap += 1
    for _ in range(3):
        sim.run(90.0)
        sim.line(90.0)
    sim.run(6.0)
    s = sim.snap()
    assert abs(s["avg_s"] - 90.0) < 1e-6 and s["clean_laps"] == 3, \
        "the joined partial lap fits GT7's old 30 s but is no lap: %r" % [s["avg_s"], s["clean_laps"]]


def t_a_jump_across_loading_off_track_or_a_gap_keeps_the_session():
    """A pit stop moves the car the same way."""
    for flags in (0, 1 | 4, None):
        sim = _Sim()
        _three_clean(sim)
        sim.run(4.0)
        if flags is None:
            sim.tick += 5 * HZ
        else:
            sim.run(3.0, flags=flags)
        sim.x += 2000.0
        sim.run(3.0)
        assert sim.snap()["clean_laps"] == 3, flags


def t_a_car_change_resets_the_laps():
    sim = _Sim()
    _three_clean(sim)
    sim.run(4.0)
    sim.run(1.0, car_id=2)
    _assert_reset(sim.snap(), "another car")


def t_a_spin_with_a_standstill_does_not_make_the_next_lap_an_out_lap():
    sim = _Sim()
    _three_clean(sim)
    sim.run(60.0)
    sim.run(4.0, speed=0.0)
    sim.run(26.0)
    sim.line(90.0)
    sim.lap_of(90.0)
    sim.run(4.0)
    assert sim.snap()["clean_laps"] == 4, "only the lap with the spin stays out: %r" % sim.snap()["clean_laps"]


def t_the_trace_reads_on_the_engine_clock():
    sim = _Sim()
    sim.run(8.0, throttle=255)
    trace = sim.eng.trace()
    assert trace[-1][0] == (sim.tick - 1) / float(HZ) and trace[-1][1] == 1.0, trace[-1]
    assert trace[-1][0] - trace[0][0] <= 5.0


def t_an_equal_gt7_time_waits_for_the_car_on_track():
    sim = _Sim()
    sim.lap_of(95.0)
    sim.run(90.0)
    sim.line(90.004)
    sim.run(90.0)
    sim.line(90.004)
    sim.run(3.0)
    sim.run(1.0, flags=1 | 2)
    assert abs(sim.snap()["ref_s"] - 90.0) < 1e-6, \
        "a paused game at the end of the window leaves the measured lap: %r" % sim.snap()["ref_s"]


def _assert_reset(s, what):
    for key in ("avg_s", "optimal_s", "delta_s", "ref_s"):
        assert s[key] is None, "%s clears %s: %r" % (what, key, s[key])
    assert s["fuel"]["per_lap"] is None, "%s clears fuel per lap" % what


def t_a_new_session_resets_the_laps():
    sim = _Sim()
    _three_clean(sim)
    sim.run(4.0)
    assert sim.snap()["avg_s"] is not None, "clean laps before the restart"
    sim.lap = 1
    sim.run(1.0)
    _assert_reset(sim.snap(), "a lap counter going down")
    sim.lap_of(99.0, speed=45.0)
    sim.lap_of(105.0, speed=43.0)
    sim.run(4.0)
    s = sim.snap()
    assert s["clean_laps"] == 1 and abs(s["avg_s"] - 105.0) < 1e-6, \
        "the old session's best does not judge the new session: %r" % s["clean_laps"]


def t_a_stop_in_a_partial_lap_makes_the_next_lap_the_out_lap():
    sim = _Sim(lap=0)
    sim.run(10.0, speed=0.0)
    sim.run(4.0, speed=16.0)
    sim.lap += 1
    sim.run(20.0, speed=16.0, fuel_per_s=0.03)
    sim.run(76.0, fuel_per_s=0.03)
    sim.line(96.0)
    sim.lap_of(90.0)
    sim.run(4.0)
    clean = [round(c[0], 1) for c in sim.eng._clean]
    assert clean == [90.0], "a session opened in the pit box makes the first full lap the out lap: %r" % clean


def t_a_stop_is_measured_against_half_the_reference_lap():
    sim = _Sim()
    _three_clean(sim)
    sim.run(50.0, fuel_per_s=3.0 / 90)
    sim.box(2.5)
    sim.run(60.0, fuel_per_s=3.0 / 90)
    sim.line(112.5)
    sim.lap_of(90.0)
    sim.run(4.0)
    assert sim.snap()["clean_laps"] == 3, \
        "a stop past half the reference lap is a late stop even in a longer closing lap: %r" % sim.snap()["clean_laps"]


def t_tyres_average_over_30_s():
    sim = _Sim()
    sim.run(40.0)
    sim.tyres = (100.0, 80.0, 80.0, 80.0)
    sim.run(7.0)
    s = sim.snap()
    assert abs(s["tyre_avg"][0] - 85.0) < 0.5, "30 s mean of the front left: %r" % s["tyre_avg"][0]
    assert s["tyre_band_now"][0] == "critical", "100 C now is critical"
    assert s["tyre_band_avg"][0] == "optimal", "the 30 s mean is optimal"


def t_trace_keeps_five_seconds():
    sim = _Sim()
    sim.run(8.0, throttle=255, brake=0)
    trace = sim.snap()["trace"]
    assert trace and all(e[0] >= -5.0 for e in trace), "trace holds the last 5 s only"
    assert trace[-1] == [0.0, 1.0, 0.0], "newest entry is now, throttle full: %r" % trace[-1]


def t_band_critical_strictly_above_threshold():
    assert de.band(95.0) == "hot", "exactly at the threshold is still hot"
    assert de.band(95.01) == "hot", "95.01 C shows as 95 C"
    assert de.band(85.0) == "optimal"
    assert de.band(69.6) == "optimal", "69.6 C shows as 70 C, so it takes the 70 C colour"
    assert de.band(69.4) == "cold" and de.band(95.4) == "hot" and de.band(95.5) == "critical"
    assert de.band(59.0, (60, 80, 90)) == "cold" and de.band(91.0, (60, 80, 90)) == "critical"
    assert de.DashEngine().snapshot()["tyre_bands"] == [70.0, 85.0, 95.0], "the page bands its own unit"


def t_snapshot_before_any_packet():
    s = de.DashEngine().snapshot()
    assert s["avg_s"] is None and s["trace"] == [], "an empty engine still answers"


def t_runs_on_python_38():
    with open(SRC, encoding="utf-8") as f:
        src = f.read()
    tree = ast.parse(src, feature_version=(3, 8))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module)
    assert names <= {"struct", "math", "collections", "bisect", "pit_stops"}, "stdlib and the sender's other copy only: %r" % names
    assert "'''" not in src, "the sender embeds this file in a ''' string"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
