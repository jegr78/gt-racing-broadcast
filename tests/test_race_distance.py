#!/usr/bin/env python3
"""Race distance, gaps, driver changes and finish from driver telemetry (#1112).
Run: python3 tests/test_race_distance.py"""
import copy, json, math, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import race_distance as rd  # noqa: E402

R = 500.0
L = 2 * math.pi * R
TRACE = [{"d": L * i / 720, "x": R * math.cos(2 * math.pi * i / 720),
          "z": R * math.sin(2 * math.pi * i / 720)} for i in range(721)]
HZ = 10


def _pos(station, box=False):
    a = 2 * math.pi * (station % L) / L
    r = R + (25.0 if box else 0.0)          # the pit lane runs 25 m outside the line
    return r * math.cos(a), r * math.sin(a)


class Car:
    """A car in one lobby: `along` is metres past the finish line (negative on the grid);
    GT7's lap counter reads 0 on the grid and steps at every crossing of the line."""

    def __init__(self, race, entry, conn, grid_s, name="Driver"):
        self.race, self.entry, self.conn, self.name = race, entry, conn, name
        self.along = grid_s - L                   # the grid lies behind the line
        self.box = False
        self.speed = 0.0

    def lap(self):
        return max(0, math.floor(self.along / L) + 1)

    def send(self, t, position=None):
        x, z = _pos(self.along, self.box)
        lap = self.lap()
        if lap != getattr(self, "_lap", lap):          # GT7 reports a lap time after the line
            self.last_ms = getattr(self, "forge", None) or (
                round((t - self._line_t) * 1000) if hasattr(self, "_line_t") else -1)
            self._line_t = t
            if self.last_ms > 0 and not getattr(self, "red", False):   # GT7 keeps a valid lap as best when it is no slower
                best = getattr(self, "best_ms", -1)
                self._best_due = [self.last_ms if best <= 0 else min(best, self.last_ms),
                                  getattr(self, "best_late", 0)]
        elif not hasattr(self, "_line_t") and lap >= 1:
            self._line_t = t
        self._lap = lap
        due = getattr(self, "_best_due", None)
        if due is not None:
            if due[1] <= 0:
                self.best_ms, self._best_due = due[0], None
            else:
                due[1] -= 1                            # GT7's best lap may follow its lap time a few samples later
        blink = self.box != getattr(self, "_boxed", False)      # GT7 steps the car into and out of its box
        self._boxed = self.box
        sample = {
            "t": t, "lap": lap, "x": x, "z": z, "speed_kmh": self.speed * 3.6,
            "race_position": position, "on_track": getattr(self, "on_track", True), "paused": False,
            "loading": getattr(self, "loading", False),
            "last_ms": getattr(self, "last_ms", -1), "best_ms": getattr(self, "best_ms", -1),
            "fuel_l": getattr(self, "fuel", 50.0)}
        if getattr(self, "no_best", False):
            del sample["best_ms"]
        if blink:
            self.race.update(self.entry, self.conn, self.name, dict(sample, t=t - 0.5 / HZ, loading=True, speed_kmh=60.0))
        self.race.update(self.entry, self.conn, self.name, sample)


def _drive(race, cars, speeds, t0, seconds, positions=None):
    """Advance every car at its speed (m/s, or None to stand) for `seconds`."""
    t = t0
    for _ in range(int(seconds * HZ)):
        t += 1.0 / HZ
        for car, v in zip(cars, speeds, strict=True):
            car.speed = v or 0.0
            car.along += (v or 0.0) / HZ
            car.send(t, positions(car) if positions else None)
    return t


def _row(race, entry, now):
    return next(r for r in race.standings(now)["entries"] if r["entry"] == entry)


def t_formation_lap_sets_the_start_and_the_starting_gaps():
    race = rd.Race(TRACE, formation=True)
    a, b, c = (Car(race, e, e.lower(), grid) for e, grid in (("A", L - 20), ("B", L - 40), ("C", L - 60)))
    t = _drive(race, [a, b, c], [20, 20, 20], 0.0, 0.5)
    snap = race.standings(t)
    assert snap["state"] == "waiting" and all(r["distance_m"] is None for r in snap["entries"]), snap
    t = _drive(race, [a, b, c], [40, 40, 40], t, L / 40 + 3)       # the formation lap, then lap 2
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order == ["A", "B", "C"], order
    gap_b, gap_c = _row(race, "B", t)["gap_s"], _row(race, "C", t)["gap_s"]
    assert abs(gap_b - 0.5) < 0.15 and abs(gap_c - 1.0) < 0.15, \
        f"20 m apart at 40 m/s: 0.5 s and 1.0 s at the line: {gap_b} {gap_c}"
    assert abs(_row(race, "C", t)["interval_s"] - 0.5) < 0.15
    assert _row(race, "A", t)["gap_s"] == 0 and _row(race, "A", t)["laps"] == 0, \
        "the formation lap is no race lap"


def t_without_formation_the_race_starts_on_lap_one():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 2)
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "B"] and rows[0]["distance_m"] is not None
    assert -15 < rows[0]["distance_m"] < 60, rows[0]["distance_m"]


def t_a_lapped_car_reads_plus_n_laps_and_a_pit_stop_shows_box():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 6)
    t = _drive(race, [a, b], [60, 30], 0.0, L / 30 * 1.2)            # A gains more than a lap
    row = _row(race, "B", t)
    assert row["lapped"] == 1 and row["gap_s"] is None and row["status"] == "racing", row
    b.box = True
    t = _drive(race, [a, b], [60, None], t, 5)
    assert _row(race, "B", t)["status"] == "box", _row(race, "B", t)
    b.box = False
    t = _drive(race, [a, b], [60, 30], t, 2)
    assert _row(race, "B", t)["status"] == "racing" and _row(race, "B", t)["pit_stops"] == 1


def t_a_spun_car_on_the_line_is_not_in_the_box():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [30], 0.0, 3)
    t = _drive(race, [a], [None], t, 6)                                 # stopped on the racing line
    assert _row(race, "A", t)["status"] == "racing", "standing on track is no box stop"


def t_no_data_after_the_sender_goes_quiet():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 3)
    t = _drive(race, [a], [30], t, rd.NO_DATA_S + 1)
    row = _row(race, "B", t)
    assert row["status"] == "no_data" and row["gap_s"] is None, row


def t_lap_count_finish_ends_the_leader_then_each_car_at_its_next_crossing():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 400)
    t = _drive(race, [a, b], [50, 50], 0.0, (2 * L + 5) / 50 + 1)       # A completes lap 2
    snap = race.standings(t)
    assert snap["state"] == "finishing" and _row(race, "A", t)["finished"], snap["state"]
    assert not _row(race, "B", t)["finished"]
    t = _drive(race, [a, b], [50, 50], t, 10)
    snap = race.standings(t)
    assert snap["state"] == "finished" and [r["entry"] for r in snap["entries"]] == ["A", "B"]
    frozen = _row(race, "B", t)["distance_m"]
    t = _drive(race, [a, b], [50, 80], t, 20)
    assert _row(race, "B", t)["distance_m"] == frozen, "a finished car's distance is frozen"


def t_a_finished_car_keeps_its_final_gap_after_its_data_stops():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 400)
    t = _drive(race, [a, b], [50, 50], 0.0, (2 * L + 5) / 50 + 12)     # both take the flag
    final = _row(race, "B", t)["gap_s"]
    assert _row(race, "B", t)["finished"] and final is not None, race.standings(t)
    t += rd.NO_DATA_S + 5                                                # both senders leave
    row = _row(race, "B", t)
    assert row["finished"] and row["status"] != "no_data", f"a finished car's sender may leave: {row}"
    assert row["gap_s"] == final, f"the final gap stays after the data stops: {row}"


def t_the_corrected_leader_takes_the_flag_first():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60)
    t = _drive(race, [a, b], [50, 50], 0.0, 2)
    race.correct("B", 200.0)                                  # Race Control puts B ahead
    t = _drive(race, [a, b], [50, 50], t, (2 * L + 60) / 50)
    assert _row(race, "B", t)["finished"] and not _row(race, "A", t)["finished"], \
        "the car the tower shows in front gets the chequered flag"
    t = _drive(race, [a, b], [50, 50], t, L / 50 + 2)
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["B", "A"], \
        "no car is classified with more laps than the winner took the flag on"


def t_a_lapped_car_taking_the_flag_stays_behind_a_lead_lap_car_still_running():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 6), Car(race, "C", "c", L - 100)
    t = _drive(race, [a, b, c], [60, 29.5, 50], 0.0, 110)    # A wins, B (lapped) crosses next
    assert _row(race, "A", t)["finished"] and _row(race, "B", t)["finished"], race.standings(t)
    assert not _row(race, "C", t)["finished"] and _row(race, "C", t)["laps"] == _row(race, "B", t)["laps"]
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order == ["A", "C", "B"], f"C reached that lap long before B took the flag: {order}"


def t_no_gap_turns_negative_when_a_car_ranked_ahead_takes_the_flag_later():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 6), Car(race, "C", "c", L - 100)
    t = _drive(race, [a, b, c], [60, 29.5, 50], 0.0, 110)    # B takes the flag before C
    t = _drive(race, [a, b, c], [60, 29.5, 50], t, 30)       # then C, ranked ahead of B
    snap = race.standings(t)
    assert snap["state"] == "finished" and [r["entry"] for r in snap["entries"]] == ["A", "C", "B"], snap
    for r in snap["entries"][1:]:
        for key in ("gap_s", "interval_s", "gap_time_s", "interval_time_s"):
            assert r[key] is None or r[key] >= 0, f"{r['entry']} {key}={r[key]} after the finish"
    assert _row(race, "B", t)["interval_time_s"] > 0, "B reached that lap after C, so it is behind"


def t_after_the_flag_running_cars_on_one_lap_follow_the_road():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100), Car(race, "C", "c", L - 110)
    t = _drive(race, [a, b, c], [80, 50, 50], 0.0, (2 * L + 15) / 80 + 0.5)   # A wins, B led C over the line
    assert race.standings(t)["state"] == "finishing" and _row(race, "A", t)["finished"], race.standings(t)["state"]
    t = _drive(race, [a, b, c], [80, 50, 60], t, 5)                          # C passes B on the last lap
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert not rb["finished"] and not rc["finished"] and rc["distance_m"] > rb["distance_m"] + 30, (rb, rc)
    assert _order(race, t) == ["A", "C", "B"], f"C passed B on the road: {_order(race, t)}"
    assert rb["interval_time_s"] > 0.3, f"B trails C: {rb['interval_time_s']}"


def t_after_the_flag_a_lapped_finisher_stays_behind_the_running_cars_of_its_lap():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c, f = (Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100),
                  Car(race, "C", "c", L - 110), Car(race, "F", "f", L - 6))
    t = _drive(race, [a, b, c, f], [80, 50, 50, 28], 0.0, 113)         # A wins, then lapped F finishes
    assert _row(race, "F", t)["finished"] and _row(race, "F", t)["laps"] == _row(race, "B", t)["laps"], \
        race.standings(t)
    t = _drive(race, [a, b, c, f], [80, 50, 60, 28], t, 4)             # C passes B
    assert not _row(race, "B", t)["finished"] and not _row(race, "C", t)["finished"]
    assert _order(race, t) == ["A", "C", "B", "F"], f"B and C reached that lap before F: {_order(race, t)}"


def t_after_the_flag_a_finished_car_does_not_hold_the_field_back_in_time():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100), Car(race, "C", "c", L - 105)
    t = _drive(race, [a, b, c], [80, 50, 50], 0.0, (2 * L + 15) / 80 + 0.5)
    assert _row(race, "A", t)["finished"] and not _row(race, "A", t)["status"] == "no_data"
    while _row(race, "C", t)["distance_m"] < _row(race, "B", t)["distance_m"] + 3:
        t = _drive(race, [a, b, c], [80, 50, 60], t, 0.1)              # C passes B, A still sends
    assert _order(race, t) == ["A", "C", "B"], \
        f"C passed B a moment ago; the winner's frozen history does not count: {_order(race, t)}"


def t_after_the_flag_two_running_cars_compare_at_the_same_moment():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100), Car(race, "C", "c", L - 103)
    t = _drive(race, [a, b, c], [80, 50, 50], 0.0, (2 * L + 15) / 80 + 0.5)
    for _ in range(5):                       # B runs 3 m ahead of C; C's sample is 0.2 s fresher
        t += 0.2
        for car in (a, b, c):
            car.along += 10.0
        a.send(t)
        b.send(t)
        c.along += 10.0
        c.send(t + 0.2)
        c.along -= 10.0
    assert _order(race, t + 0.2) == ["A", "B", "C"], f"B leads C on the road: {_order(race, t + 0.2)}"


def t_after_the_flag_a_runner_passing_an_estimates_reference_keeps_the_gaps_in_order():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, r, x = (Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100),
                  Car(race, "R", "r", L - 95), Car(race, "X", "x", L - 130))
    t = _drive(race, [a, b, r, x], [80, 50, 50, 50], 0.0, 60)
    t = _drive(race, [a, b, r], [80, 50, 50], t, rd.NO_DATA_S + 1)     # X goes quiet
    race.estimate("X", "R", 0.5, t)
    t = _drive(race, [a, b, r], [80, 50, 50], t, (2 * L + 15) / 80 + 0.5 - t)
    assert race.standings(t)["state"] == "finishing", race.standings(t)["state"]
    t = _drive(race, [a, b, r], [80, 60, 50], t, 4)                    # B passes R
    rows = race.standings(t)["entries"]
    assert [r_["entry"] for r_ in rows] == ["A", "B", "R", "X"], [r_["entry"] for r_ in rows]
    gaps = [r_["gap_time_s"] for r_ in rows]
    assert all(g is not None for g in gaps) and gaps == sorted(gaps), f"gaps grow down the order: {gaps}"


def t_after_the_flag_running_cars_past_the_count_keep_the_order_they_reached_it():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60), Car(race, "C", "c", L - 80)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 20)
    ea, eb, ec = race._entries["A"], race._entries["B"], race._entries["C"]
    ea.distance = L + 900.0                                  # the flag falls off the distance leaders
    race._flag(ea, t)
    eb.distance, ec.distance = 2 * L + 50.0, 2 * L + 60.0
    eb.ts, eb.ds = [t - 30, t - 10, t - 1], [L - 100.0, L + 10.0, eb.distance]
    ec.ts, ec.ds = [t - 30, t - 8, t - 1], [L - 100.0, L + 10.0, ec.distance]
    assert eb.finished_at is None and ec.finished_at is None
    assert _order(race, t) == ["A", "B", "C"], f"B reached the winner's lap count before C: {_order(race, t)}"


def t_after_the_flag_a_running_car_stays_behind_a_car_that_finished_ahead_on_the_road():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    a, f, r, s = (Car(race, "A", "a", L - 15), Car(race, "F", "f", L - 60),
                  Car(race, "R", "r", L - 80), Car(race, "S", "s", L - 90))
    t = _drive(race, [a, f, r, s], [50, 50, 50, 50], 0.0, 40)
    ea, ef, er, es = (race._entries[k] for k in "AFRS")
    ea.distance = 2 * L + 900.0                              # the final lobby's line sits 200 m past a race lap
    race._flag(ea, t - 20)
    ef.distance, ef.finished_at = L + 200.0, t - 2           # F crossed the race lap after S, passed both, finished
    ef.ts, ef.ds = [t - 30, t - 10, t - 2], [L - 300.0, L, ef.distance]
    er.distance, es.distance = L + 150.0, L + 140.0
    er.ts, er.ds = [t - 30, t - 5, t - 1], [L - 300.0, L, er.distance]
    es.ts, es.ds = [t - 30, t - 15, t - 1], [L - 300.0, L, es.distance]
    assert _order(race, t) == ["A", "F", "R", "S"], f"F took its flag ahead of R and S on the road: {_order(race, t)}"


def t_after_the_flag_finished_cars_of_one_lap_keep_their_flag_order():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    cars = [Car(race, e, e.lower(), L - 15 - 10 * i) for i, e in enumerate(["A", "F1", "F2", "S"])]
    t = _drive(race, cars, [50] * 4, 0.0, 40)
    ea, f1, f2, es = (race._entries[k] for k in ["A", "F1", "F2", "S"])
    ea.distance = 2 * L + 900.0
    race._flag(ea, t - 20)
    f1.distance, f1.finished_at = L + 180.0, t - 4          # the team anchors put F1's line short of F2's
    f1.ts, f1.ds = [t - 30, t - 9, t - 4], [L - 300.0, L, f1.distance]
    f2.distance, f2.finished_at = L + 200.0, t - 2
    f2.ts, f2.ds = [t - 30, t - 8, t - 2], [L - 300.0, L, f2.distance]
    es.distance = L + 120.0
    es.ts, es.ds = [t - 30, t - 15, t - 1], [L - 300.0, L, es.distance]
    assert _order(race, t) == ["A", "F1", "F2", "S"], f"F1 took the flag before F2: {_order(race, t)}"


def t_the_winner_stays_first_when_its_flag_is_off_a_whole_race_lap():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60)
    t = _drive(race, [a, b], [50, 50], 0.0, 20)
    ea, eb = race._entries["A"], race._entries["B"]
    ea.distance, eb.distance = L + 900.0, L + 850.0          # the final lobby's line sits mid-lap
    race._flag(ea, t)
    eb.ts, eb.ds = [t - 30, t - 10, t - 1], [L - 100.0, L + 10.0, eb.distance]
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order == ["A", "B"], f"the car that took the flag first is the winner: {order}"


def t_a_final_lobby_finish_a_few_metres_short_of_its_line_counts_the_lap():
    # These grids put B's (then also A's) finishing sample a few metres short of its own line.
    for grid_a in (L - 15, L - 15.2):
        race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
        race.set_stints(1, 3)
        a, b = Car(race, "A", "a", grid_a), Car(race, "B", "b", L - 300)
        t = _drive(race, [a, b], [50, 49], 0.0, (3 * L + 400) / 49 + 5)
        assert race.standings(t)["state"] == "finished", race.standings(t)["state"]
        ra, rb = _row(race, "A", t), _row(race, "B", t)
        assert (ra["laps"], rb["laps"]) == (3, 3), \
            f"both crossed the line of GT7's lap 3: {ra['laps']} {rb['laps']} ({ra['distance_m']}, {rb['distance_m']})"
        assert rb["lapped"] == 0 and rb["gap_time_s"] > 5, f"B finished on the lead lap behind A: {rb}"


def t_the_lap_count_follows_gt7s_counter_including_the_formation_lap():
    race = rd.Race(TRACE, formation=True, finish_mode="laps", lap_count=3)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 400)
    t = _drive(race, [a, b], [50, 50], 0.0, (2 * L + 15) / 50 + 1)      # formation + 1 race lap
    assert race.standings(t)["state"] == "racing", "two of GT7's three laps are done"
    t = _drive(race, [a, b], [50, 50], t, L / 50)
    assert race.standings(t)["state"] in ("finishing", "finished") and _row(race, "A", t)["finished"], \
        "GT7's lap 3 completed, the formation lap included"


def t_final_lap_by_time_and_finish_by_hand():
    race = rd.Race(TRACE, formation=False, finish_mode="time")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 300)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.final_lap(t)
    assert race.standings(t)["state"] == "final_lap"
    t = _drive(race, [a, b], [50, 50], t, L / 50 + 8)
    assert race.standings(t)["state"] == "finished"
    other = rd.Race(TRACE, formation=False, finish_mode="time")
    c = Car(other, "C", "c", L - 15)
    t = _drive(other, [c], [50], 0.0, 10)
    other.finish(t)
    d = _row(other, "C", t)["distance_m"]
    t = _drive(other, [c], [50], t, 10)
    assert other.standings(t)["state"] == "finished" and _row(other, "C", t)["distance_m"] == d


def _countdown_race():
    """A takes the flag of a three-lap race; B runs on the lead lap about 300 m behind it,
    C a lap down. Four seconds into GT7's finish countdown the session ends: nobody sends."""
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, b, c = Car(race, "A", "a", -10), Car(race, "B", "b", -20), Car(race, "C", "c", -30)
    t = _drive(race, [a, b, c], [52, 50, 34], 0.0, 4 * L / 52 + 1)
    t = _drive(race, [a, b, c], [None, 50, 34], t, 4)
    return race, t


def t_after_the_countdown_the_cars_short_of_the_flag_keep_their_last_gap():
    race, t = _countdown_race()
    live = {r["entry"]: r for r in race.standings(t)["entries"]}
    for wait in (10, 60):
        rows = race.standings(t + wait)["entries"]
        assert [r["entry"] for r in rows] == ["A", "B", "C"], rows
        for r in rows[1:]:
            assert r["status"] == "racing", f"silence after the flag is no lost data: {r}"
            assert (r["gap_time_s"], r["lapped"]) == (live[r["entry"]]["gap_time_s"], live[r["entry"]]["lapped"]), \
                f"{r['entry']} keeps its last gap while the session is over: {r} vs {live[r['entry']]}"
    assert race.standings(t + 60)["finish_due"], "30 s without data from a car short of the flag: press Finish"
    race.finish(t + 60)
    for now in (t + 60, t + 300):
        rows = {r["entry"]: r for r in race.standings(now)["entries"]}
        b, c = rows["B"], rows["C"]
        assert b["lapped"] == 0 and b["gap_time_s"] == live["B"]["gap_time_s"] and b["gap_s"] is not None, \
            f"B ends on the lead lap with its gap when the data stopped: {b} vs {live['B']}"
        assert c["lapped"] == 1 and c["laps"] == live["C"]["laps"], f"C ends one lap down, not two: {c}"
        assert [b["laps"], c["laps"]] == [live["B"]["laps"], live["C"]["laps"]], "no lap is added"
    assert not race.standings(t + 300)["finish_due"]


def t_a_car_gone_before_the_flag_stays_no_data_and_gets_no_lap():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, b, c = Car(race, "A", "a", -10), Car(race, "B", "b", -20), Car(race, "C", "c", -30)
    t = _drive(race, [a, b, c], [52, 50, 34], 0.0, 2 * L / 52)
    gone = _row(race, "C", t)
    t = _drive(race, [a, b], [52, 50], t, 2 * L / 52 + 1)          # C stopped sending a lap ago
    assert race.standings(t)["state"] == "finishing"
    assert _row(race, "C", t)["status"] == "no_data", "a car gone before the flag is still no data"
    t = _drive(race, [a, b], [None, 50], t, 1)
    assert not race.standings(t + 1)["finish_due"], "the countdown just started"
    race.finish(t + 60)
    c = _row(race, "C", t + 60)
    assert c["laps"] == gone["laps"] and c["lapped"] >= 2, f"no lap for a car gone before the flag: {c}"


def t_a_race_that_finishes_by_itself_freezes_the_cut_cars_too():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, b, c = Car(race, "A", "a", -10), Car(race, "B", "b", -20), Car(race, "C", "c", -400)
    t = _drive(race, [a, b, c], [52, 50, 50], 0.0, 4 * L / 52 + 1)
    assert race.standings(t)["state"] == "finishing"
    live = _row(race, "C", t)
    t = _drive(race, [a, b], [None, 50], t, 12)                   # C cut short, B takes its flag later
    st = race.standings(t)
    c = _row(race, "C", t)
    assert st["state"] == "finished" and c["finished"] and c["lapped"] == live["lapped"], \
        f"the cut car is frozen whichever way the race ends: {st['state']} {c} vs {live}"


def t_an_early_finish_credits_no_lap_to_a_car_still_sending():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, c = Car(race, "A", "a", -10), Car(race, "C", "c", -30)
    t = _drive(race, [a, c], [52, 34], 0.0, 4 * L / 52 + 1)
    before = _row(race, "C", t)
    t = _drive(race, [a, c], [None, 34], t, 2)
    race.finish(t)
    after = _row(race, "C", t)
    assert after["laps"] == before["laps"] and after["lapped"] >= before["lapped"] >= 1, \
        f"a car still sending keeps the laps it completed: {before} -> {after}"


def t_the_finish_reminder_waits_while_a_car_short_of_the_flag_still_sends():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, b = Car(race, "A", "a", -10), Car(race, "B", "b", -20)
    t = _drive(race, [a, b], [52, 50], 0.0, 4 * L / 52 + 1)
    assert race.standings(t)["state"] == "finishing"
    t = _drive(race, [a, b], [None, 5], t, 40)    # slow, so it sends for longer than the reminder waits
    st = race.standings(t)
    assert st["state"] == "finishing" and not st["finish_due"], "B still drives to its flag"
    early = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    x, y = Car(early, "X", "x", -10), Car(early, "Y", "y", -20)
    t = _drive(early, [x, y], [50, 50], 0.0, 30)
    st = early.standings(t + 60)
    assert not st["finish_due"] and {r["status"] for r in st["entries"]} == {"no_data"}, \
        f"before the flag silence is still no data: {st['entries']}"


def _batched_finish(multi_lobby, b_first=True):
    """A leads B by 10 m on the road and by 210 m in race distance (as after a keep
    restart); one 0.4 s batch carries both crossings. With `b_first` B's sender posts
    first, so B's crossing reaches the relay before A's; else A's batch arrives first
    and B's sample is stamped earlier than A's."""
    race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby, finish_mode="time")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.correct("B", -200.0)
    race.final_lap(t)
    while a.along < L - 5:
        step = min(20.0, L - 5 - a.along)
        t += step / 50
        for car in (b, a):
            car.along += step
            car.send(t if car is b else t + 0.01)
    t += 0.4                                                  # A 15 m, B 5 m past the line
    for car in (b, a) if b_first else (a, b):
        car.along += 20.0
        car.send(t if car is b else t + 0.01)
    t += 0.01
    return race, (a, b), t


def t_a_car_crossing_right_after_the_flag_finishes_there_whatever_order_its_data_arrives():
    for multi_lobby in (False, True):
        for b_first in (True, False):
            race, (a, b), t = _batched_finish(multi_lobby, b_first)
            assert b.lap() == 2, "the batch carries both crossings"
            assert _row(race, "A", t)["finished"] and _order(race, t) == ["A", "B"], race.standings(t)
            assert _row(race, "B", t)["finished"] and race.standings(t)["state"] == "finished", \
                f"B crossed the line after A took the flag, so it finishes there " \
                f"(multi_lobby={multi_lobby}, b_first={b_first})"


def t_a_car_crossing_just_before_the_flag_does_not_finish_there():
    race = rd.Race(TRACE, formation=False, multi_lobby=False, finish_mode="time")
    a, c = Car(race, "A", "a", L - 15), Car(race, "C", "c", L - 25)
    t = _drive(race, [a, c], [50, 50], 0.0, 30)
    race.correct("C", -L)
    race.final_lap(t)
    c.along = a.along + 3.0                                  # C a lap down, 3 m ahead on the road
    while a.along < L - 5:
        step = min(20.0, L - 5 - a.along)
        t += step / 50
        for car in (a, c):
            car.along += step
            car.send(t if car is a else t + 0.01)
    t += 0.4
    for car in (a, c):                                       # A's batch first, C's sample stamped later
        car.along += 20.0
        car.send(t if car is a else t + 0.01)
    t += 0.01
    ea, ec = race._entries["A"], race._entries["C"]
    assert _row(race, "A", t)["finished"] and ec.crossed[0] < ea.crossed[0], (ea.crossed, ec.crossed)
    assert not _row(race, "C", t)["finished"], "C crossed the line before A took the flag, so it runs one more lap"
    while not _row(race, "C", t)["finished"]:
        t = _drive(race, [a, c], [50, 50], t, 0.5)
    assert race.standings(t)["state"] == "finished", race.standings(t)


def t_a_late_crossing_short_of_the_cars_line_keeps_its_lap():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.final_lap(t)
    while a.along < L - 5:
        step = min(20.0, L - 5 - a.along)
        t += step / 50
        for car in (b, a):
            car.along += step
            car.send(t if car is b else t + 0.01)
    car_b = race._cars["b"]
    car_b.line = (car_b.line + 12.0) % race.length      # B's line station 12 m past the real line
    t += 0.4
    for car in (b, a):                                 # B's crossing reaches the relay first
        car.along += 20.0
        car.send(t if car is b else t + 0.01)
    t += 0.01
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert rb["finished"] and race._entries["B"].crossed[0] > race._entries["A"].crossed[0], \
        "B finishes as the late car of A's flag"
    assert (rb["laps"], rb["lapped"]) == (ra["laps"], 0), \
        f"B crossed the same line as A: {ra['laps']} {rb['laps']} ({rb['distance_m']})"


def t_a_flag_outside_the_final_lobby_short_of_the_cars_line_keeps_its_lap():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 300)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.final_lap(t)
    car_a = race._cars["a"]
    car_a.line = (car_a.line + 12.0) % race.length       # A's line station 12 m past the real line
    while not _row(race, "A", t)["finished"]:
        t = _drive(race, [a, b], [50, 50], t, 0.1)
    ra = _row(race, "A", t)
    assert ra["laps"] == 1 and race.standings(t)["state"] in ("finishing", "finished"), \
        f"A took the flag at the end of its first lap: {ra['laps']} ({ra['distance_m']})"


def t_gt7_position_disagreeing_with_the_distance_is_flagged():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60)
    t = _drive(race, [a, b], [30, 30], 0.0, 3, positions=lambda car: 2 if car.entry == "A" else 1)
    assert _row(race, "A", t)["position_mismatch"] and _row(race, "B", t)["position_mismatch"]


def t_endurance_change_continues_from_the_old_cars_anchor():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    old.box = True
    t = _drive(race, [old, rival], [None, 50], t, 3)
    anchor = _row(race, "A", t)["distance_m"]
    new = Car(race, "A", "a2", L - 15, "Lea")                           # the next lobby's car
    t = _drive(race, [new, rival], [40, 50], t, 4)                     # lap 1 of the new lobby
    assert _row(race, "A", t)["distance_m"] == anchor, "lap 1 of a follow-up lobby never counts"
    new.box = True
    t = _drive(race, [new, rival], [None, 50], t, 3)
    new.box = False
    t = _drive(race, [new, rival], [40, 50], t, 10)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (anchor + 400)) < 25, (row, anchor)
    assert row["pit_stops"] == 1, f"the driver change at a stint switch is a pit stop: {row}"


def t_overlapping_lobbies_switch_each_car_at_its_box_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")                     # the next lobby opens, old still racing
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 4)
    row = _row(race, "A", t)
    assert row["driver"] == "Max", f"the old driver still counts while the new one drives lap 1: {row}"
    new.box = True
    t = _drive(race, [old, new, rival], [50, None, 50], t, 20)    # the new car waits in its box
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["status"] == "racing", f"a waiting next car changes nothing: {row}"
    old.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 3)
    anchor = _row(race, "A", t)["distance_m"]
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 10)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (anchor + 400)) < 25, (row, anchor)
    assert row["pit_stops"] == 1, row


def _early_exit(new_leaves_after_old_stands=True, old_goes_quiet=False, new_laps=0):
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 4)
    new.along += new_laps * L                            # laps it drove in the new lobby before boxing
    new.box = True
    t = _drive(race, [old, new, rival], [50, None, 50], t, 3)
    if not new_leaves_after_old_stands:
        new.box = False
        t = _drive(race, [old, new, rival], [50, 40, 50], t, 3)
    old.box = True
    t = _drive(race, [old, new, rival], [None, None if new.box else 40, 50], t, 6)
    anchor = _row(race, "A", t)["distance_m"]
    if new.box:
        new.box = False                                  # it leaves once the old car stands
        t = _drive(race, [old, new, rival], [None, 40, 50], t, 3)
    sending = [new, rival] if old_goes_quiet else [old, new, rival]
    t = _drive(race, sending, [40, 50] if old_goes_quiet else [None, 40, 50], t, 7)
    return _row(race, "A", t), anchor


def t_a_next_car_waiting_in_its_box_takes_over_when_it_leaves_after_the_old_car_stood():
    row, anchor = _early_exit()
    assert row["driver"] == "Lea" and row["pit_stops"] == 1, f"the change counts at its box exit: {row}"
    assert abs(row["distance_m"] - (anchor + 400)) < 25, f"it counts from its box exit, 10 s at 40 m/s: {row}, {anchor}"


def t_an_early_box_exit_counts_when_the_old_driver_has_left_the_lobby():
    row, anchor = _early_exit(old_goes_quiet=True)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (anchor + 400)) < 25, \
        f"the window opens on the old car's last state, standing in its box: {row}, {anchor}"


def t_an_early_box_exit_past_lap_2_of_the_new_lobby_is_no_change():
    row, _anchor = _early_exit(new_laps=3)
    assert row["driver"] == "Max", f"only a car on lap 1 or 2 of its lobby takes over: {row}"


def t_a_change_counts_every_metre_driven_since_the_box_exit():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 4)
    new.box = old.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 6)
    anchor = _row(race, "A", t)["distance_m"]
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 40)     # 1600 m, past half a lap
    exit_t = t - 40
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 1)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (anchor + 41 * 40)) < 25, (row, anchor)
    stall = race._entries["A"].stall
    assert stall is not None and abs(stall[1] - exit_t) < 0.5, f"its change stand ends at its box exit: {stall}"


def t_a_box_exit_just_before_the_line_keeps_its_lap_when_it_crosses():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 4)
    new.along = L - 60                                   # lap 1, its box 60 m before the line
    new.box = old.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 6)
    anchor = _row(race, "A", t)["distance_m"]
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 3)       # over the line: its counter reads 2
    assert new.lap() == 2
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 1)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (anchor + 160)) < 25, \
        f"a line crossing after the exit adds no lap: {row}, {anchor}"


def t_each_team_changes_at_its_own_stop_at_the_second_swap():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a1, b1 = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 60, "Ann")
    t = _drive(race, [a1, b1], [50, 50], 0.0, 60)
    t = _switch_and_box(race, [a1, b1], t)
    a2, b2 = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 60, "Bob")
    t = _take_over(race, a2, [b1], [None], t)
    t = _take_over(race, b2, [a2], [40], t)
    assert _row(race, "A", t)["driver"] == "Lea" and _row(race, "B", t)["driver"] == "Bob"
    t = _drive(race, [a2, b2], [50, 50], t, 30)
    a3, b3 = Car(race, "A", "a3", L - 15, "Kim"), Car(race, "B", "b3", L - 60, "Uwe")
    t = _drive(race, [a2, b2, a3, b3], [50, 50, 40, 40], t, 4)
    a3.box = b3.box = a2.box = True
    t = _drive(race, [a2, b2, a3, b3], [None, 50, None, None], t, 6)
    a3.box = False                                       # A's next driver leaves before B's car stands
    t = _drive(race, [a2, b2, a3, b3], [None, 50, 40, None], t, 3)
    b2.box = True
    t = _drive(race, [a2, b2, a3, b3], [None, None, 40, None], t, 6)
    b3.box = False
    t = _drive(race, [a2, b2, a3, b3], [None, None, 40, 40], t, 6)
    assert _row(race, "A", t)["driver"] == "Kim", _row(race, "A", t)
    assert _row(race, "B", t)["driver"] == "Uwe", f"B changes at its own stop: {_row(race, 'B', t)}"


def t_an_early_exit_counts_when_the_old_car_creeps_in_its_box_at_the_switch():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 4)
    new.box = old.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 6)
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 3)
    t = _drive(race, [old, new, rival], [1.5, 40, 50], t, 1)        # the old car rolls in its box
    t = _drive(race, [old, new, rival], [1.5, 40, 50], t, 3)
    assert _row(race, "A", t)["driver"] == "Lea", _row(race, "A", t)


def t_a_next_car_that_left_before_the_old_car_stood_does_not_take_over():
    row, _anchor = _early_exit(new_leaves_after_old_stands=False)
    assert row["driver"] == "Max", f"a box exit before the old car stopped is no change: {row}"


def t_a_driver_staying_on_continues_into_the_next_lobby():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    car, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [car, rival], [50, 50], 0.0, 60)
    car.box = True
    t = _drive(race, [car, rival], [None, 50], t, 3)
    anchor = _row(race, "A", t)["distance_m"]
    car.along = -5.0                                  # the next lobby: same console, counter 0
    t = _drive(race, [car, rival], [None, 50], t, 3)
    car.box = False
    t = _drive(race, [car, rival], [40, 50], t, 10)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and abs(row["distance_m"] - (anchor + 400)) < 25, (row, anchor)


def _switch_and_box(race, cars, t):
    """Every car in `cars` stands in its box of the old lobby."""
    for car in cars:
        car.box = True
    return _drive(race, cars, [None] * len(cars), t, 3)


def _take_over(race, car, others, speeds, t):
    """`car` starts lap 1 of the next lobby, stops in its box and leaves it."""
    car.box = True
    t = _drive(race, [car] + others, [None] + speeds, t, 3)
    car.box = False
    return _drive(race, [car] + others, [40] + speeds, t, 5)


def t_a_driver_staying_on_counts_one_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    car, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [car, rival], [50, 50], 0.0, 60)
    t = _switch_and_box(race, [car], t)
    car.along = -5.0                                  # the next lobby: same console, counter 0
    t = _take_over(race, car, [rival], [50], t)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["pit_stops"] == 1, \
        f"staying on through a stint switch is one pit stop: {row}"
    assert row["tyre_log"] == ["change"], f"the stint switch is one tyre event, a change: {row['tyre_log']}"


def t_a_rejoined_team_counts_one_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    lead, gone = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [lead, gone], [50, 50], 0.0, 30)
    t = _drive(race, [lead], [50], t, 30)                               # B disconnected
    race.rejoin("B", True)
    t = _switch_and_box(race, [lead], t)
    nxt, back = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 15, "Ben")
    t = _drive(race, [nxt, back], [40, 40], t, 2)
    nxt.box = back.box = True
    t = _drive(race, [nxt, back], [None, None], t, 3)
    nxt.box = back.box = False
    t = _drive(race, [nxt, back], [40, 40], t, 5)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert rb["driver"] == "Ben" and rb["pit_stops"] == 1, f"a rejoin is one pit stop: {rb}"
    assert ra["driver"] == "Lea" and ra["pit_stops"] == 1, f"a takeover is one pit stop: {ra}"


def _leader_rejoin(lead, go_before_stop=30, work_dc=20, work_p2=25):
    """A leads and disconnects; Race Control gives its next driver the GO `go_before_stop`
    seconds before B's old car stops at the lobby end. Returns A's lead over B afterwards."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a1, b1 = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a1, b1], [50, 50], 0.0, 30)
    t = _drive(race, [b1], [50], t, 30)                               # A disconnected
    race.rejoin("A", True)
    race.rejoin_lead("A", lead)
    a2, b2 = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 115, "Bob")
    t = _drive(race, [b1, a2, b2], [50, 40, 40], t, 2)
    a2.box = b2.box = True
    t = _drive(race, [b1, a2, b2], [50, None, None], t, 3)            # the GO for A comes now
    t = _drive(race, [b1, a2, b2], [50, None, None], t, work_dc)
    a2.box = False
    t = _drive(race, [b1, a2, b2], [50, 50, None], t, go_before_stop - work_dc)
    b1.box = True
    t = _drive(race, [b1, a2, b2], [None, 50, None], t, work_p2)
    b2.box = False
    t = _drive(race, [b1, a2, b2], [None, 50, 50], t, 20)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert ra["driver"] == "Lea" and rb["driver"] == "Bob", (ra, rb)
    assert ra["rejoin"] is False and ra["rejoin_lead"] is False, f"the change used both marks: {ra}"
    return race, t, rb["gap_s"]


def t_a_leader_rejoining_on_race_controls_go_counts_from_the_lobby_end():
    race, t, gap = _leader_rejoin(lead=True)
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "B"]
    assert gap is not None and abs(gap - 35) < 2, \
        f"GO 30 s before B stopped, 5 s less work: A leads by 35 s: {gap}"


def t_a_rejoin_without_the_lead_mark_counts_from_the_field_at_its_box_exit():
    race, t, gap = _leader_rejoin(lead=False)
    assert gap is not None and abs(gap - 25) < 2, f"anchored on B's distance at A's exit, 10 s short of its stop: {gap}"


def t_two_changes_count_two_pit_stops():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    car, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [car, rival], [50, 50], 0.0, 60)
    for n, conn in enumerate(("a2", "a3"), start=1):
        t = _switch_and_box(race, [car], t)
        car = Car(race, "A", conn, L - 15, "Driver " + conn)
        t = _drive(race, [car, rival], [40, 50], t, 2)
        t = _take_over(race, car, [rival], [50], t)
        t = _drive(race, [car, rival], [50, 50], t, 60)
        row = _row(race, "A", t)
        assert row["driver"] == "Driver " + conn and row["pit_stops"] == n, (n, row)
        assert row["tyre_log"] == ["change"] * n, f"each change is one tyre change event: {row['tyre_log']}"


def t_a_restart_lobby_after_a_change_adds_no_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = Car(race, "A", "a1", L - 15, "Max")
    rivals = [Car(race, e, e.lower() + "1", L - 10 - 20 * i, "Old" + e) for i, e in enumerate("BC")]
    t = _drive(race, [old] + rivals, [50] * 3, 0.0, 60)
    t = _switch_and_box(race, [old], t)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [new] + rivals, [40, 50, 50], t, 2)
    t = _take_over(race, new, rivals, [50, 50], t)
    race.red_flag(t, "keep")
    cars = []
    for i, e in enumerate("ABC"):
        car = Car(race, e, e.lower() + "3", 0.0, "Restart " + e)
        _new_lobby(car, L - 300 - 20 * i)
        cars.append(car)
    t = _drive(race, cars, [None] * 3, t, 3)
    for car in cars:
        car.box = False
    t = _drive(race, cars, [40] * 3, t, 5)
    rows = {e: _row(race, e, t) for e in "ABC"}
    assert all(r["driver"] == "Restart " + e for e, r in rows.items()), rows
    assert [rows[e]["pit_stops"] for e in "ABC"] == [1, 0, 0], \
        f"only the driver change counts, not the restart lobby's box exit: {rows}"
    assert [rows[e]["tyre_log"] for e in "ABC"] == [["change", "restart"], ["restart"], ["restart"]], \
        f"each restart box exit is one tyre event: {[rows[e]['tyre_log'] for e in 'ABC']}"

def t_a_single_lobby_box_exit_counts_once():
    race = rd.Race(TRACE, formation=False)
    car = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [car], [50], 0.0, 30)
    t = _take_over(race, car, [], [], t)
    assert _row(race, "A", t)["pit_stops"] == 1, "a single lobby counts the plain box stop only"
    assert _row(race, "A", t)["tyre_log"] == ["box"], "a plain box stop is a box tyre event"


def t_a_box_exit_that_is_also_a_rejoin_counts_once():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    lead, late = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [lead, late], [50, 50], 0.0, 20)                   # both still on lap 1
    race.rejoin("B", True)
    t = _take_over(race, late, [lead], [50], t)
    row = _row(race, "B", t)
    assert race.take_used_rejoins() == ["B"], "the box exit took the rejoin"
    assert row["pit_stops"] == 1, f"the counting car's box exit and its rejoin are one stop: {row}"


def t_a_change_override_counts_one_pit_stop_per_change():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    t = _switch_and_box(race, [old], t)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [new, rival], [40, 50], t, 25)                     # crosses without a box stop
    assert race.override_change("A", "a2", t)
    assert race.override_change("A", "a2", t), "a second override of the same change"
    t = _drive(race, [new, rival], [40, 50], t, 2)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["pit_stops"] == 1, \
        f"an override for a missed change counts once: {row}"
    race.rejoin("A", True)                                              # marked by mistake
    late = Car(race, "A", "a4", L - 15, "Kai")
    t = _drive(race, [late, rival], [40, 50], t, 2)
    t = _take_over(race, late, [rival], [50], t)
    row = _row(race, "A", t)
    assert row["driver"] == "Kai" and row["pit_stops"] == 2 and row["lobby"] == 3, \
        f"a rejoin after the override is a change into the next lobby of its own: {row}"
    t = _drive(race, [late, rival], [50, 50], t, 30)
    t = _switch_and_box(race, [late], t)
    nxt = Car(race, "A", "a3", L - 15, "Ben")
    t = _drive(race, [nxt, rival], [40, 50], t, 2)
    t = _take_over(race, nxt, [rival], [50], t)
    assert _row(race, "A", t)["driver"] == "Ben", "the automatic change happened first"
    assert race.override_change("A", "a3", t)
    row = _row(race, "A", t)
    assert row["driver"] == "Ben" and row["pit_stops"] == 3 and row["lobby"] == 4, \
        f"an override after the automatic change adds nothing: {row}"


def t_a_box_stop_and_a_later_override_count_a_pit_stop_each():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    t = _switch_and_box(race, [old], t)
    old.box = False
    t = _drive(race, [old, rival], [40, 50], t, 5)                      # drives on: a plain stop
    assert _row(race, "A", t)["pit_stops"] == 1, _row(race, "A", t)
    assert _row(race, "A", t)["tyre_log"] == ["box"], "the stop the old car drove out of is a box stop"
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 25)
    assert race.override_change("A", "a2", t)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["pit_stops"] == 2, \
        f"the stop the old car drove out of stays a pit stop, the change is one more: {row}"


def t_a_stand_twice_in_one_pit_lane_visit_and_the_change_count_one_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    t = _switch_and_box(race, [old], t)
    old.box = False
    t = _drive(race, [old, rival], [3, 50], t, 4)                       # creeps 12 m along the pit lane
    old.box = True
    t = _drive(race, [old, rival], [None, 50], t, 3)
    stood = _row(race, "A", t)["distance_m"]
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _take_over(race, new, [rival], [50], t)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["pit_stops"] == 1 and abs(row["distance_m"] - (stood + 200)) < 25, \
        f"standing again in the same pit lane visit and changing there is one pit stop: {row} {stood}"
    assert row["tyre_log"] == ["change"], \
        f"the box exit counted in that visit becomes the change's tyre event: {row['tyre_log']}"


def _quiet_sender(race, seconds=20.0):
    """A leads, B runs 100 m behind; B's sender goes quiet while B drives on."""
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    for _ in range(int(seconds * HZ)):            # b drives on but sends nothing
        t += 1.0 / HZ
        a.along += 50 / HZ
        b.along += 50 / HZ
        a.send(t)
    return a, b, t


def t_a_sender_registered_anew_counts_on_in_the_quiet_cars_place():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b, t = _quiet_sender(race)
    race.estimate("B", "A", 2.0, t)
    again = Car(race, "B", "b2", 0.0, "Ann")
    again.along = b.along                         # the same car in the same session
    t = _drive(race, [a, again], [50, 50], t, 5)
    row = _row(race, "B", t)
    assert row["conn"] == "b2" and row["status"] == "racing" and row["estimate"] is None, \
        f"the new code takes the quiet car's place and ends the estimate: {row}"
    assert abs(row["gap_s"] - 2.0) < 0.3, f"it counts from its own spot, 100 m behind at 50 m/s: {row}"
    assert race.take_ended_estimates() == ["B"]


def t_a_new_code_takes_no_team_over_while_its_car_still_sends_or_from_another_spot():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    twin = Car(race, "B", "b2", 0.0, "Ann")
    twin.along = b.along
    t = _drive(race, [a, b, twin], [50, 50, 50], t, 10)
    assert _row(race, "B", t)["conn"] == "b1", "the sending car keeps its team"
    race2 = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b, t = _quiet_sender(race2)
    elsewhere = Car(race2, "B", "b2", 0.0, "Ann")
    elsewhere.along = b.along - 1300              # 300 m behind its last sample: another session
    t = _drive(race2, [a, elsewhere], [50, 50], t, 5)
    assert _row(race2, "B", t)["conn"] == "b1", "a spot the quiet car cannot be at takes nothing over"


def t_a_fresh_counter_takes_no_quiet_team_over_in_place_while_its_change_runs():
    for laps, takes in ((0, False), (3, True)):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
        t = _drive(race, [a, b], [50, 50], 0.0, 30 + laps * L / 50)
        nxt = Car(race, "B", "b3", L - 15, "Ben")
        nxt.box = True
        for _ in range(int(20 * HZ)):                  # b drives on unheard, its next car waits in its box
            t += 1.0 / HZ
            a.along += 50 / HZ
            b.along += 50 / HZ
            a.send(t)
            nxt.send(t)
        again = Car(race, "B", "b2", 0.0, "Ann")
        again.along = b.along                          # the quiet car's spot and counter
        t = _drive(race, [a, nxt, again], [50, None, 50], t, 5)
        row = _row(race, "B", t)
        assert (row["conn"] == "b2") is takes, \
            f"lap {again.lap()}: a new code {'continues' if takes else 'on a fresh counter waits'}: {row}"


def _change_after_quiet(estimate):
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b, t = _quiet_sender(race)
    if estimate:
        race.estimate("B", "A", 2.0, t)
    a.box = True
    t = _drive(race, [a], [None], t, 3)
    shown = _row(race, "B", t)["distance_m"]
    na, nb = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 15, "Ben")
    t = _drive(race, [na, nb], [40, 40], t, 2)    # lap 1 of the next lobby
    na.box = nb.box = True
    t = _drive(race, [na, nb], [None, None], t, 3)
    na.box = nb.box = False
    t = _drive(race, [na, nb], [40, 40], t, 5)
    return _row(race, "B", t), shown


def t_the_next_driver_of_a_quiet_car_takes_over_from_its_estimate():
    row, shown = _change_after_quiet(estimate=True)
    assert row["driver"] == "Ben" and row["estimate"] is None and row["pit_stops"] == 1, row
    assert abs(row["distance_m"] - (shown + 200)) < 25, f"it counts on from the estimate: {row}, {shown}"


def t_the_next_driver_of_a_quiet_car_without_an_estimate_takes_over_from_its_last_distance():
    row, shown = _change_after_quiet(estimate=False)
    assert row["driver"] == "Ben" and abs(row["distance_m"] - (shown + 200)) < 25, \
        f"it counts on from where the team was last known: {row}, {shown}"


def t_a_stand_then_a_fresh_lobby_box_exit_changes_without_next():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [old], [50], 0.0, 30)
    old.box = True
    t = _drive(race, [old], [None], t, 3)
    other = Car(race, "A", "a2", L - 15, "Lea")
    other.box = True
    t = _drive(race, [other], [None], t, 3)
    other.box = False
    t = _drive(race, [other], [40], t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["pit_stops"] == 1 and row["lobby"] == 2, \
        f"the old car stood, then the next car left its box: a change, NEXT or not: {row}"


def _lapped_through_a_change(in_lap_s, on_tick, stall_s=40.0, after_s=200.0, pit_s=10.0, b_mode="change",
                             b_slow=None):
    """A leads; C runs 10 s behind; B a lap and about 20 s down. At a stint switch A
    stands in its box, C and B drive on for 10 s and `in_lap_s` to theirs. Every team
    stands `stall_s` and leaves the next lobby's box; each car runs the pit lane, the
    last and first `pit_s` around its stand, at 15 m/s and otherwise at 50 m/s.
    `on_tick(race, t, rows, out)` runs on every tick from A's stop on; `out` is the
    set of teams whose next car has left the box. `b_mode` "never": B drives on past its
    box; "pit": B stops for 8 s and drives on; "queue": B halts 2 s in the pit lane, moves
    on for 4 s at 50 m/s, then stands for its change. `b_slow` (from, seconds, m/s): B's
    old car crawls on track then. Returns the gaps before the switch."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = {"A": Car(race, "A", "a1", L - 15), "B": Car(race, "B", "b1", L - 25),
           "C": Car(race, "C", "c1", L - 515)}
    t = _drive(race, list(old.values()), [50, 40, 50], 0.0, 415)
    t = _drive(race, list(old.values()), [50, 50, 50], t, 20)
    before = {e: _row(race, e, t)["gap_time_s"] for e in "BC"}
    stop = {"A": pit_s, "C": pit_s + 10.0, "B": pit_s + in_lap_s}
    new, out = {}, set()
    for step in range(int((max(stop.values()) + stall_s + after_s) * HZ)):
        since = step / HZ
        for e, car in old.items():
            car.box = car.box or (since >= stop[e] and e not in out and not (e == "B" and b_mode == "never"))
        if b_mode == "queue" and "B" not in out:
            old["B"].box = since >= stop["B"] and not stop["B"] + 2 <= since < stop["B"] + 6
        if b_mode == "pit" and "B" not in out and since >= stop["B"] + 8:
            old["B"].box = False
            out.add("B")
        for e in "ABC" if b_mode in ("change", "queue") else "AC":
            if e not in new and since >= stop[e] + stall_s - 5:
                new[e] = Car(race, e, e.lower() + "2", L - 15)
                new[e].box = True
            if e in new and e not in out and since >= stop[e] + stall_s:
                new[e].box = False
                out.add(e)
        cars = [old[e] for e in "ABC" if e not in new or e not in out] + [new[e] for e in "ABC" if e in new]
        lane = {id(old[e]) for e in "ABC" if stop[e] - pit_s <= since and e not in out} | \
            {id(new[e]) for e in out if e in new and since < stop[e] + stall_s + pit_s}
        if b_mode == "never":
            lane.discard(id(old["B"]))
        elif b_mode == "queue" and stop["B"] + 2 <= since < stop["B"] + 6:
            lane.discard(id(old["B"]))
        elif b_mode == "pit" and "B" in out and since < stop["B"] + 8 + pit_s:
            lane.add(id(old["B"]))
        speeds = [None if c.box else 15 if id(c) in lane else 50 for c in cars]
        if b_slow and b_slow[0] <= since < b_slow[0] + b_slow[1]:
            speeds = [b_slow[2] if c is old["B"] else v for c, v in zip(cars, speeds, strict=True)]
        t = _drive(race, cars, speeds, t, 1.0 / HZ)
        rows = {r["entry"]: r for r in race.standings(t)["entries"]}
        on_tick(race, t, rows, out)
    return before


def t_a_lapped_car_keeps_its_gap_through_a_driver_change():
    """B's own pit lane shows in its gap until it passes where A lost the same, as at any
    pit stop of a lapped car; the stand for the change never does."""
    seen = []
    before = _lapped_through_a_change(15.0, lambda race, t, rows, out: seen.append(
        (rows["B"]["gap_time_s"], rows["C"]["gap_time_s"])) if out >= {"B", "C"} else None)
    assert before["B"] > L / 50 + 15, before
    gaps_b, gaps_c = [b for b, _ in seen], [c for _, c in seen]
    pit_lane = 2 * 10.0 * (1 - 15 / 50)
    assert max(gaps_b) < before["B"] + pit_lane + 1.0, \
        f"B's gap from its box exit on: {before['B']} -> {min(gaps_b)} .. {max(gaps_b)}"
    assert max(abs(a - b) for a, b in zip(gaps_b[:-1], gaps_b[1:], strict=True)) < 1.0, "B's gap never steps"
    assert all(abs(g - before["B"]) < 0.3 for g in gaps_b[-100:]), \
        f"past A's pit lane B reads its old gap: {before['B']} -> {gaps_b[-100:][::25]}"
    assert all(abs(g - before["C"]) < 0.5 for g in gaps_c), \
        f"C's gap holds from its box exit on: {before['C']} -> {min(gaps_c)} .. {max(gaps_c)}"


def t_a_lapped_car_stays_lapped_while_the_field_stands_for_a_change():
    # B's box before, beyond and far beyond the leader's a lap on; B queueing behind a car first.
    for in_lap_s, mode in ((15.0, "change"), (25.0, "change"), (30.0, "change"), (25.0, "queue")):
        seen = []
        _lapped_through_a_change(in_lap_s, lambda race, t, rows, out, seen=seen: seen.append(
            (rows["B"]["lapped"], rows["C"]["lapped"])), after_s=20.0, b_mode=mode)
        assert all(b == 1 for b, _ in seen), \
            f"B stays a lap down ({in_lap_s} s in-lap, {mode}): {[b for b, _ in seen].count(0)} ticks on 0"
        assert all(c == 0 for _, c in seen), f"C stays on the lead lap ({in_lap_s} s in-lap, {mode})"


def t_a_lapped_car_that_skips_its_change_regains_the_lead_lap():
    """B never takes over, so the leader's stand is a real gain: it drives past its box,
    or stops only briefly and drives on."""
    for mode in ("never", "pit"):
        seen = []
        _lapped_through_a_change(25.0, lambda race, t, rows, out, seen=seen: seen.append(
            (rows["B"]["lapped"], rows["B"]["gap_time_s"], "B" in out)), b_mode=mode, after_s=80.0)
        lapped, gap, _ = seen[-1]
        assert lapped == 0 and gap < L / 50, f"B ({mode}) is on the lead lap again: {seen[-1]}"
        if mode == "pit":
            assert all(lap == 0 for lap, _, gone in seen[-200:]), "back at racing pace out of the pit lane"


def t_a_place_counts_only_inside_the_line_s_area():
    race = rd.Race([{"x": 0.0, "z": 0.0}, {"x": 1000.0, "z": 0.0}, {"x": 1000.0, "z": 500.0}])
    assert race.in_area(500.0, 250.0) and race.in_area(-299.0, 0.0), "on the line's area and its margin"
    assert not race.in_area(-301.0, 0.0), "beyond the margin is another place, not this track"
    assert not race.in_area(None, 1.0) and not race.in_area(float("nan"), 1.0) and not race.in_area(True, 1.0)
    assert rd.Race(None).in_area(1e9, -1e9), "without a line any finite place counts"


def t_a_lapped_car_back_on_the_lead_lap_keeps_it_through_a_spin_or_a_stop_on_track():
    for mode in ("never", "pit"):
        for slow in ((60.0, 10.0, 5.0), (60.0, 60.0, 0.0001)):
            seen = []

            def tick(race, t, rows, out, seen=seen):
                a, b = race._entries["A"], race._entries["B"]
                seen.append((rows["B"]["lapped"], max(0, math.floor((race._shown(a) - race._shown(b)) / L))))
            _lapped_through_a_change(25.0, tick, b_mode=mode, after_s=80.0, b_slow=slow)
            wrong = [x for x in seen[int(slow[0] * HZ):] if x[0] != x[1]]
            assert not wrong, f"B ({mode}, {slow}) slow on track is no pit lane: {len(wrong)} ticks off its distance"


def _lapped_field(extra=()):
    """A leads, B a lap and about 20 s down, C 10 s behind A; `extra` adds (entry, grid)."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    grids = [("A", L - 15), ("B", L - 25), ("C", L - 515), *extra]
    cars = {e: Car(race, e, e.lower() + "1", g) for e, g in grids}
    t = _drive(race, list(cars.values()), [40 if e == "B" else 50 for e in cars], 0.0, 415)
    return race, cars, _drive(race, list(cars.values()), [50] * len(cars), t, 20)


def t_a_red_flag_while_teams_change_hands_the_laps_down_to_the_restart():
    """B stands in its box past where A stopped, a lap on, when the red flag falls: keep
    starts it from A's frozen distance, on A's lap."""
    race, cars, t = _lapped_field()
    cars["A"].box = True
    t = _drive(race, list(cars.values()), [None, 50, 50], t, 10)
    cars["C"].box = True
    t = _drive(race, list(cars.values()), [None, 50, None], t, 12)
    cars["B"].box = True
    t = _drive(race, list(cars.values()), [None] * 3, t, 3)
    race.red_flag(t, "keep")
    for car in cars.values():
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars.values()), [None] * 3, t, 5)
    seen = []
    for step in range(int(60 * HZ)):
        for e, at in (("A", 0), ("C", 10), ("B", 30)):
            cars[e].box = cars[e].box and step < at * HZ
        t = _drive(race, list(cars.values()), [None if c.box else 50 for c in cars.values()], t, 1.0 / HZ)
        if not cars["B"].box:
            seen.append(_row(race, "B", t)["lapped"])
    race.release(t)
    assert seen and all(lap == 0 for lap in seen), f"B restarted on A's lap: {sorted(set(seen))}"


def t_a_rejoined_leader_keeps_the_lapped_car_lapped_through_the_change():
    race, cars, t = _lapped_field(extra=(("R", L - 5),))
    t = _drive(race, [c for e, c in cars.items() if e != "R"], [50, 50, 50], t, rd.NO_DATA_S + 1)
    race.rejoin("R", True)
    back = Car(race, "R", "r2", L - 15)
    back.box = True
    seen = []
    plan = {"A": (10.0, 50.0), "C": (20.0, 60.0), "B": (35.0, 75.0)}
    new = {}
    for step in range(int(120 * HZ)):
        since = step / HZ
        back.box = since < 12.0
        for e, (stop, out) in plan.items():
            cars[e].box = since >= stop
            if since >= out - 5 and e not in new:
                new[e] = Car(race, e, e.lower() + "2", L - 15)
            if e in new:
                new[e].box = since < out
        drive = [cars[e] for e in "ABC" if e not in new or new[e].box] + list(new.values()) + [back]
        t = _drive(race, drive, [None if c.box else 50 for c in drive], t, 1.0 / HZ)
        rows = {r["entry"]: r for r in race.standings(t)["entries"]}
        seen.append((rows["B"]["lapped"], rows["C"]["lapped"]))
    assert _order(race, t)[0] == "R", _order(race, t)
    assert all(b == 1 for b, _ in seen), f"B stays a lap down: {[b for b, _ in seen].count(0)} ticks on 0"
    assert all(c == 0 for _, c in seen), "C stays on the lead lap"


def t_distance_stays_continuous_when_the_line_starts_mid_lap():
    shifted = [{"d": p["d"], "x": q["x"], "z": q["z"]}
               for p, q in zip(TRACE, TRACE[240:] + TRACE[1:241], strict=True)]
    race = rd.Race(shifted, formation=False)
    a = Car(race, "A", "a", L - 15)
    t, last = 0.0, None
    for _ in range(int(2.5 * L / 50)):
        t = _drive(race, [a], [50], t, 1)
        d = _row(race, "A", t)["distance_m"]
        assert last is None or 40 < d - last < 60, f"one second at 50 m/s moved {d - last} m"
        last = d


def t_implausible_samples_change_nothing():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 3)
    before = _row(race, "B", t)
    x, z = _pos(b.along)
    bad = [{"x": float("nan"), "z": z}, {"x": float("inf"), "z": z}, {"x": 1e9, "z": 1e9},
           {"x": x, "z": z, "speed_kmh": float("nan")}, {"x": x, "z": z, "lap": 32767},
           {"x": x, "z": z, "t": t - 30}, {"x": x, "z": z, "lap": 2.5}]
    for over in bad:
        sample = dict({"t": t + 0.05, "lap": b.lap(), "speed_kmh": 108.0, "race_position": None},
                      **over)
        race.update("B", "b", "Driver", sample)
        row = _row(race, "B", t)
        assert row["distance_m"] == before["distance_m"] and race.standings(t)["state"] == "racing", \
            f"{over} must be dropped: {row}"
    assert race._cars["b"].lap == b.lap(), "a dropped sample leaves the lap counter alone"
    waiting = rd.Race(TRACE, formation=True)
    c = Car(waiting, "C", "c", L - 30)
    t = _drive(waiting, [c], [20], 0.0, 1)
    x, z = _pos(c.along)
    waiting.update("C", "c", "Driver", {"t": t - 1, "lap": c.lap(), "x": x, "z": z,
                                        "speed_kmh": 1.0, "race_position": 9})
    assert waiting._cars["c"].position is None and waiting._cars["c"].speed > 15, \
        "a sample older than the car's last one changes nothing"


def t_history_and_quiet_connections_stay_bounded():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = 0.0
    for _ in range(rd.MAX_HISTORY + 300):            # the first 100 stand on the grid
        t += 0.001                                   # a burst far denser than HISTORY_S trims
        a.along += 0.05
        a.speed = 50
        a.send(t)
    assert len(race._entries["A"].ts) == rd.MAX_HISTORY, len(race._entries["A"].ts)
    for i in range(30):
        race.update("A", f"gone{i}", "X", {"t": t, "lap": 1, "x": 0.0, "z": 0.0, "speed_kmh": 0})
    _drive(race, [a], [50], t, rd.CAR_FORGET_S + rd.PRUNE_EVERY_S + 1)
    assert set(race._cars) == {"a"}, f"quiet connections no entry follows are dropped: {set(race._cars)}"


def t_order_and_interval_compare_two_cars_at_the_same_moment():
    race = rd.Race(TRACE, formation=False)
    lead, a, b = Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300), Car(race, "B", "b", L - 302)
    t = _drive(race, [lead, a, b], [50, 50, 50], 0.0, 30)
    for _ in range(5):                       # A runs ahead of B; B's sample is 0.2 s fresher
        t += 0.2
        for car in (lead, a, b):
            car.along += 10.0
        lead.send(t)
        a.send(t)
        b.along += 10.0
        b.send(t + 0.2)
        b.along -= 10.0
    now = t + 0.2
    rows = race.standings(now)["entries"]
    assert [r["entry"] for r in rows] == ["L", "A", "B"], f"A leads B on the road: {[r['entry'] for r in rows]}"
    ra, rb = rows[1], rows[2]
    assert rb["gap_time_s"] > ra["gap_time_s"], f"gaps grow down the order: {ra['gap_time_s']} {rb['gap_time_s']}"
    assert rb["interval_time_s"] > 0 and abs(rb["interval_time_s"] - (rb["gap_time_s"] - ra["gap_time_s"])) <= 0.02, \
        f"B's interval to A is the difference of their gaps: {ra} {rb}"
    assert ra["interval_time_s"] > 5, f"A's interval is to the leader: {ra['interval_time_s']}"


def t_an_estimate_stays_behind_its_reference_when_the_field_compares_back():
    race = rd.Race(TRACE, formation=False)
    ld, a, x = Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300), Car(race, "X", "x", L - 330)
    t = _drive(race, [ld, a, x], [50, 50, 50], 0.0, 30)
    for _ in range(8 * HZ):                  # X goes quiet; L's samples lag A's by 0.8 s
        t += 1.0 / HZ
        for car in (ld, a):
            car.speed = 50.0
            car.along += 50.0 / HZ
        a.send(t)
        ld.along -= 40.0
        if t - 0.8 > 30:
            ld.send(t - 0.8)
        ld.along += 40.0
    race.estimate("X", "A", 0.5, t)
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["L", "A", "X"], f"X is estimated behind A: {[r['entry'] for r in rows]}"
    assert abs(rows[2]["interval_time_s"] - 0.5) <= 0.05, f"X is 0.5 s behind A: {rows[2]}"


def t_a_quiet_car_does_not_hold_the_field_back_in_time():
    race = rd.Race(TRACE, formation=False)
    ld, a, b, c = (Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300),
                   Car(race, "B", "b", L - 310), Car(race, "C", "c", L - 600))
    t = _drive(race, [ld, a, b, c], [50, 50, 50, 50], 0.0, 30)
    t = _drive(race, [ld, a, b], [50, 50, 50], t, rd.NO_DATA_S + 2)      # C's sender drops
    while _row(race, "B", t)["distance_m"] < _row(race, "A", t)["distance_m"] + 5:
        t = _drive(race, [ld, a, b], [50, 50, 60], t, 0.1)               # B passes A
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order[:3] == ["L", "B", "A"], f"B passed A half a second ago, every sample is fresh: {order}"


def t_a_car_going_quiet_keeps_its_place_until_it_shows_no_data():
    race = rd.Race(TRACE, formation=False)
    ld, a, b = Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300), Car(race, "B", "b", L - 400)
    t = _drive(race, [ld, a, b], [50, 50, 50], 0.0, 30)
    t = _drive(race, [ld, b], [50, 50], t, 3.5)                          # A's sender stops
    t = _drive(race, [ld, b], [50, 50], t, 0.1)
    assert b.along > a.along + 50 and _row(race, "A", t)["status"] == "racing", "B drove past A's last point"
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["L", "A", "B"], f"A has not shown No data yet: {[r['entry'] for r in rows]}"
    assert rows[1]["gap_time_s"] < rows[2]["gap_time_s"], f"gaps grow down the order: {rows}"
    assert abs(rows[2]["interval_time_s"] - 2.0) <= 0.2, f"B ran 2 s behind A: {rows[2]['interval_time_s']}"


def t_a_car_going_quiet_fast_stays_behind_a_car_ahead_that_slows():
    race = rd.Race(TRACE, formation=False)
    ld, f, s, b = (Car(race, "L", "l", L - 15), Car(race, "F", "f", L - 300),
                   Car(race, "S", "s", L - 315), Car(race, "B", "b", L - 330))
    t = _drive(race, [ld, f, s, b], [50, 50, 50, 50], 0.0, 30)
    t = _drive(race, [ld, f, b], [20, 20, 50], t, 3)                     # S's sender stops; L and F slow
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order.index("F") < order.index("S"), f"S was behind F when it fell silent: {order}"
    assert rows["F"]["interval_time_s"] > 1, f"F's interval to L stays: {rows['F']['interval_time_s']}"
    assert rows["S"]["interval_time_s"] > 0.1, f"S trails F: {rows['S']['interval_time_s']}"


def t_a_leader_going_quiet_keeps_the_lead():
    race = rd.Race(TRACE, formation=False)
    ld, a = Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 50)
    t = _drive(race, [ld, a], [50, 50], 0.0, 30)
    t = _drive(race, [a], [70], t, 3)                                    # L falls silent, A speeds up
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["L", "A"], "L has not shown No data yet"


def t_gaps_behind_a_dead_sender_follow_the_road_after_no_data():
    race = rd.Race(TRACE, formation=False)
    ld, c = Car(race, "L", "l", L - 15), Car(race, "C", "c", L - 1015)
    t = _drive(race, [ld, c], [50, 50], 0.0, 40)
    t = _drive(race, [c], [50], t, rd.NO_DATA_S + 1)                     # L's sender stops for good
    before = _row(race, "C", t)["gap_s"]
    t = _drive(race, [c], [80], t, 4)
    after = _row(race, "C", t)["gap_s"]
    assert _row(race, "L", t)["status"] == "no_data" and before - after > 1, \
        f"C closes on L's last point, its gap does not freeze at L's silent moment: {before} -> {after}"


def t_a_car_standing_when_its_sender_stops_is_passed():
    for box in (False, True):
        race = rd.Race(TRACE, formation=False)
        ld, a, b = Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300), Car(race, "B", "b", L - 400)
        t = _drive(race, [ld, a, b], [50, 50, 50], 0.0, 30)
        a.box = box
        t = _drive(race, [ld, a, b], [50, None, 50], t, 1.0)             # A stands, then its sender stops
        t = _drive(race, [ld, b], [50, 50], t, 3.5)
        assert b.along > a.along + 50 and _row(race, "A", t)["status"] in ("racing", "box")
        order = [r["entry"] for r in race.standings(t)["entries"]]
        assert order == ["L", "B", "A"], f"A stood still (box={box}), B drove past it: {order}"


def t_a_car_going_quiet_does_not_hold_the_field_back_in_time():
    race = rd.Race(TRACE, formation=False)
    ld, a, b, c = (Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300),
                   Car(race, "B", "b", L - 310), Car(race, "C", "c", L - 600))
    t = _drive(race, [ld, a, b, c], [50, 50, 50, 50], 0.0, 30)
    t = _drive(race, [ld, a, b], [50, 50, 50], t, 2)                     # C's sender stops
    while _row(race, "B", t)["distance_m"] < _row(race, "A", t)["distance_m"] + 5:
        t = _drive(race, [ld, a, b], [50, 50, 60], t, 0.1)               # B passes A
    assert _row(race, "C", t)["status"] == "racing", "C has not shown No data yet"
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order[:3] == ["L", "B", "A"], f"B passed A half a second ago, a silent car pins no moment: {order}"


def t_gaps_to_a_winner_whose_sender_stops_at_the_flag_stay_current():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 100), Car(race, "C", "c", L - 105)
    t = _drive(race, [a, b, c], [80, 50, 50], 0.0, (2 * L + 15) / 80 - 0.5)
    while not _row(race, "A", t)["finished"]:
        t = _drive(race, [a, b, c], [80, 50, 50], t, 0.1)
    t = _drive(race, [b, c], [50, 65], t, 3)                             # A's sender stops; C passes B
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "C", "B"], [r["entry"] for r in rows]
    assert rows[1]["gap_time_s"] < rows[2]["gap_time_s"], f"C's gap is the current one: {[r['gap_time_s'] for r in rows]}"


def t_a_held_car_does_not_hold_the_field_back_in_time():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    ld, a, b, c = (Car(race, "L", "l", L - 15), Car(race, "A", "a", L - 300),
                   Car(race, "B", "b", L - 310), Car(race, "C", "c", L - 600))
    t = _drive(race, [ld, a, b, c], [50, 50, 50, 50], 0.0, 30)
    c.along = -50.0                                                      # C's console starts a new session
    t = _drive(race, [ld, a, b, c], [50, 50, 50, None], t, 3)
    assert race._entries["C"].held and not race._quiet(race._entries["C"], t), "C is held but still sends"
    while _row(race, "B", t)["distance_m"] < _row(race, "A", t)["distance_m"] + 5:
        t = _drive(race, [ld, a, b, c], [50, 50, 60, None], t, 0.1)      # B passes A
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order[:3] == ["L", "B", "A"], f"B passed A half a second ago; a held car's old history does not count: {order}"


def t_a_car_far_behind_keeps_its_exact_gap_to_the_leader():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 30)
    t = _drive(race, [a, b], [50, 10], 0.0, 1500)         # B falls 20 minutes behind
    row = _row(race, "B", t)
    passed = (row["distance_m"] + 15) / 50                 # when A was where B is now
    assert race._entries["A"].ts[0] > passed, "the gap reaches back past the fine history"
    assert row["gap_time_s"] is not None and abs(row["gap_time_s"] - (t - passed)) < 1.0, \
        (row["gap_time_s"], t - passed)


def t_the_long_history_stays_small():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    _drive(race, [a], [50], 0.0, rd.HISTORY_S + 120)
    ent = race._entries["A"]
    assert len(ent.ts) <= rd.MAX_HISTORY, len(ent.ts)
    assert len(ent.cts) <= 125, f"older history keeps one point per second: {len(ent.cts)}"


def t_a_long_gap_mid_lap_keeps_every_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 10)
    a.speed = 5.0
    a.send(t)                                          # a slow last sample before the outage
    a.along += 0.8 * L - 400                           # 0.67 laps unseen, landing mid-lap
    t += (0.8 * L - 400) / 50
    a.speed = 50.0
    a.send(t)
    assert abs(_row(race, "A", t)["distance_m"] - a.along) < 5, (_row(race, "A", t), a.along)


def t_practice_before_the_race_restarts_the_entry():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, L / 50 * 2.5)      # free laps in the lobby
    assert _row(race, "A", t)["laps"] == 2
    a.along = -20.0                                     # the race grid: the counter drops to 0
    t = _drive(race, [a], [None], t, 1)
    assert _row(race, "A", t)["distance_m"] is None, _row(race, "A", t)
    t = _drive(race, [a], [50], t, 3)
    assert 0 < _row(race, "A", t)["distance_m"] < 200 and _row(race, "A", t)["laps"] == 0


def _doubtful_session(multi_lobby=False):
    race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, L / 50 * 1.5)
    a.best_ms = 70000
    t = _drive(race, [a], [50], t, 1)
    a.best_ms = a.last_ms = -1                                  # the counter still reads the same lap
    return race, a, _drive(race, [a], [50], t, 1)


def t_a_cleared_best_lap_alone_keeps_the_standings_and_asks_race_control():
    for multi in (False, True):
        race, a, t = _doubtful_session(multi)
        row = _row(race, "A", t)
        assert abs(row["distance_m"] - a.along) < 5 and row["session_doubt"] == {"lap": 2}, row
        assert race.take_session_doubts() == ["A"] and race.take_session_doubts() == [], "reported once"
        assert not race.decide_session("B", True), "only a team with an open signal"
        assert race.decide_session("A", False) and not race.decide_session("A", False)
        t = _drive(race, [a], [50], t, 1)
        row = _row(race, "A", t)
        assert abs(row["distance_m"] - a.along) < 5 and row["session_doubt"] is None, row


def t_a_confirmed_new_session_starts_the_entry_over_or_holds_it_for_a_rejoin():
    race, _a, t = _doubtful_session()
    assert race.decide_session("A", True)
    row = _row(race, "A", t)
    assert row["distance_m"] is None and row["session_doubt"] is None, row
    race, _a, t = _doubtful_session(True)
    before = _row(race, "A", t)["distance_m"]
    assert race.decide_session("A", True)
    t = _drive(race, [_a], [50], t, 2)
    assert race._entries["A"].held and _row(race, "A", t)["distance_m"] == before, _row(race, "A", t)


def t_a_lower_lap_counter_needs_no_answer():
    race, a, t = _doubtful_session()
    a.along -= L
    _drive(race, [a], [50], t, 1)
    assert not race.decide_session("A", False), "a real session change settles the open question"


def t_a_short_stop_counts_and_a_spin_beside_the_track_does_not():
    for spin, stand, stops in ((False, 1.6, 1), (True, 5.0, 0)):
        race = rd.Race(TRACE, formation=False)
        a = Car(race, "A", "a", L - 15)
        t = _drive(race, [a], [50], 0.0, 30)
        a.box = True
        a._boxed = spin                                         # no step into the pit lane
        t = _drive(race, [a], [None], t, stand)
        assert (_row(race, "A", t)["status"] == "box") is not spin, (spin, _row(race, "A", t))
        a.box, a._boxed = False, not spin
        t = _drive(race, [a], [40], t, 5)
        assert _row(race, "A", t)["pit_stops"] == stops, (spin, _row(race, "A", t)["pit_stops"])


def t_a_car_put_back_on_the_track_is_no_stop():
    for loading in (False, True):
        race = rd.Race(TRACE, formation=False)
        a = Car(race, "A", "a", L - 15)
        t = _drive(race, [a], [50], 0.0, 30)
        a.along -= 60                                           # GT7 resets it onto the track, where it stands
        a.loading = loading
        t = _drive(race, [a], [None], t, 1 / HZ)
        a.loading = False
        for _ in range(5):
            t = _drive(race, [a], [None], t, 1)
            assert _row(race, "A", t)["status"] == "racing", (loading, "it never reads as in its box")
        for speed in range(1, 41):
            t = _drive(race, [a], [speed], t, 1 / HZ)
        row = _row(race, "A", t)
        assert row["pit_stops"] == 0 and row["status"] == "racing", (loading, row)


def t_a_step_into_the_pit_lane_moves_the_car_on():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 30)
    a.box, a.along = True, a.along + 330                        # GT7 moves the car 330 m to its box
    t = _drive(race, [a], [None], t, 1.6)
    row = _row(race, "A", t)
    assert row["status"] == "box" and abs(row["distance_m"] - a.along) < 5, (row, a.along)


def _held_in_its_session():
    """A and B 100 m apart at 50 m/s on lap 2 with a best lap; RED FLAG."""
    race = rd.Race(TRACE, formation=False)
    cars = a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, list(cars), [50, 50], 0.0, L / 50 * 1.5)
    a.best_ms = b.best_ms = 70000
    t = _drive(race, list(cars), [50, 50], t, 1)
    race.red_flag(t, "keep")
    return race, cars, t


def t_a_held_car_whose_best_lap_clears_is_in_its_restart_session():
    race, (a, b), t = _held_in_its_session()
    anchor = race._anchor_of(race._entries["A"])
    assert a.lap() == 2
    a.best_ms = a.last_ms = -1
    a.box = True
    t = _drive(race, [a, b], [None, 50], t, 3)
    t = _out(race, [a, b], t, 5, a)
    assert abs(_row(race, "A", t)["distance_m"] - (anchor + 200)) < 25, \
        f"GT7 cleared A's best lap: a new session, its box exit restarts it: {_row(race, 'A', t)} {anchor}"


def t_a_held_car_that_reappears_far_away_is_in_its_restart_session():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 20)                 # lap 1, no best lap yet
    race.red_flag(t, "keep")
    anchor = race._anchor_of(race._entries["A"])
    assert a.lap() == 1 and getattr(a, "best_ms", -1) <= 0
    a.on_track = False                                          # off the track, then back 800 m on
    t = _drive(race, [a, b], [None, 50], t, 1)
    a.on_track, a.along, a.box = True, a.along + 800, True
    t = _drive(race, [a, b], [None, 50], t, 3)
    t = _out(race, [a, b], t, 5, a)
    assert abs(_row(race, "A", t)["distance_m"] - (anchor + 200)) < 25, \
        f"a reappearance more than SESSION_JUMP_M away is a new session: {_row(race, 'A', t)} {anchor}"


def t_a_car_held_at_lap_zero_shows_no_session_boundary():
    import gt7_telemetry
    assert gt7_telemetry.session_boundary(0, 0, -1, -1, left_at=None, on_track=True, pos=(0.0, 0.0)) is None, \
        "a car boxed at lap 0 without a best lap gives GT7's rule nothing to see"


def t_an_implausible_step_keeps_the_entry_live():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 3)
    d = _row(race, "A", t)["distance_m"]
    for _ in range(int(rd.NO_DATA_S * HZ) + 10):
        t += 1.0 / HZ
        x, z = _pos(a.along)
        race.update("A", "a", "Driver", {"t": t, "lap": 40, "x": x, "z": z, "speed_kmh": 180.0})
    row = _row(race, "A", t)
    assert row["distance_m"] == d and row["status"] == "racing", row


def t_a_corrected_name_applies_even_with_a_sample_of_the_same_time():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 3)
    x, z = _pos(a.along)
    race.update("A", "a", "Corrected", {"t": t, "lap": 1, "x": x, "z": z, "speed_kmh": 180.0})
    assert _row(race, "A", t)["driver"] == "Corrected", \
        "the name is the registration's, not the sample's: a coarse clock repeats a time"


def t_the_final_lobby_count_waits_for_the_final_lobbys_car():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 60, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 3 * L / 50)       # lap counters near 4
    race.set_stints(2, 2)
    t = _drive(race, [old, rival], [50, 40], t, L / 50 + 2)          # the old cars' in-laps
    assert race.standings(t)["state"] == "racing", "the old lobby's counters are not the final lobby's"
    old.box = True
    t = _drive(race, [old, rival], [None, 40], t, 3)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [new, rival], [40, 40], t, 2)                   # lap 1 of the final lobby
    new.box = True
    t = _drive(race, [new, rival], [None, 40], t, 3)
    new.box = False
    t = _drive(race, [new, rival], [50, 40], t, (2 * L) / 50 + 2)    # its lobby counter passes 2
    assert race.standings(t)["state"] in ("finishing", "finished") and _row(race, "A", t)["finished"]


def t_the_lap_display_shows_race_laps_and_the_final_lobbys_count_in_race_laps():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 60, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 3 * L / 50)
    race.set_stints(2, 2)
    t = _drive(race, [old, rival], [50, 40], t, L / 50 + 2)
    assert race.standings(t)["lap"] == {"leader": 5, "count": None}, \
        f"before the final lobby's car counts, race laps show without the count: {race.standings(t)['lap']}"
    old.box = True
    t = _drive(race, [old, rival], [None, 40], t, 3)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [new, rival], [40, 40], t, 2)
    new.box = True
    t = _drive(race, [new, rival], [None, 40], t, 3)
    new.box = False
    t = _drive(race, [new, rival], [50, 40], t, 20)
    st = race.standings(t)
    assert st["lap"] == {"leader": 5, "count": 6} and st["lobby_lap"] == new.lap() == 1, \
        f"race lap 5 on the final lobby's lap 1 of 2 ends after race lap 6: {st['lap']} {st['lobby_lap']}"
    t = _drive(race, [new, rival], [50, 40], t, (2 * L) / 50 + 2)
    st = race.standings(t)
    assert st["lap"] == {"leader": 6, "count": 6} and _row(race, "A", t)["laps"] == 6, \
        f"the flag falls on the count, which the desk's laps reach: {st['lap']} {_row(race, 'A', t)['laps']}"
    single = rd.Race(TRACE, formation=True, finish_mode="laps", lap_count=3)
    a = Car(single, "A", "a", L - 15)
    t = _drive(single, [a], [50], 0.0, (1.5 * L) / 50)
    st = single.standings(t)
    assert st["lap"] == {"leader": 1, "count": 2} and st["lobby_lap"] == 2, \
        f"GT7's lap 2 is race lap 1 of 2: the formation lap is no race lap: {st['lap']} {st['lobby_lap']}"
    t = _drive(single, [a], [50], t, (1.5 * L + 15) / 50 + 1)
    assert _row(single, "A", t)["finished"] and single.standings(t)["lap"] == {"leader": 2, "count": 2} \
        and _row(single, "A", t)["laps"] == 2, (single.standings(t)["lap"], _row(single, "A", t)["laps"])


def t_after_a_timed_flag_the_header_reads_the_winners_race_laps():
    race = rd.Race(TRACE, formation=True, finish_mode="time")
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60)
    t = _drive(race, [a, b], [50, 45], 0.0, 3.5 * L / 50)
    race.final_lap(t)
    t = _drive(race, [a, b], [50, 45], t, 0.6 * L / 50)
    st = race.standings(t)
    lead = st["entries"][0]
    assert st["state"] == "finishing" and lead["finished"] and st["lap"] == {"leader": lead["laps"], "count": None}, \
        f"the winner's race laps, never one more: {st['lap']} {lead['laps']}"


def t_a_timed_endurance_keeps_race_laps_on_the_display_in_the_final_lobby():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 60, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 3 * L / 50)
    race.set_stints(2, None)
    old.box = True
    t = _drive(race, [old, rival], [None, 5], t, 3)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [new, rival], [40, 5], t, 2)                     # lap 1 of the final lobby
    new.box = True
    t = _drive(race, [new, rival], [None, 5], t, 3)
    new.box = False
    t = _drive(race, [new, rival], [50, 5], t, 10)
    assert _row(race, "A", t)["driver"] == "Lea" and race.standings(t)["entries"][0]["entry"] == "A"
    lap = race.standings(t)["lap"]
    assert lap["count"] is None and lap["leader"] >= 4, f"without a count the race laps stay: {lap}"


def t_one_sender_cannot_move_the_line_or_jump_the_field():
    race = rd.Race(TRACE, formation=False)
    x0, z0 = _pos(L / 2)
    for i, lap in enumerate((0, 1, 2)):                # a forged crossing in mid-lap
        race.update("X", "x", "Forger", {"t": 0.1 * (i + 1), "lap": lap, "x": x0, "z": z0,
                                          "speed_kmh": 0.0})
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [50, 50], 1.0, 20)
    assert abs(_row(race, "A", t)["distance_m"] - a.along) < 5, (_row(race, "A", t), a.along)
    late = Car(race, "C", "c", L - 15)
    late.along = L + 100                               # claims lap 2 while the field is on lap 1
    _drive(race, [late], [50], t, 2)
    assert _row(race, "C", t)["distance_m"] is None, "a start ahead of the leader's lap is refused"


def t_the_line_medoid_needs_a_quorum_of_counting_entries():
    race = rd.Race(TRACE, formation=False)
    cars = [Car(race, e, e.lower(), L - 15 - 10 * i) for i, e in enumerate("ABC")]
    _drive(race, cars, [50, 50, 50], 0.0, 3)
    loner = rd._Car("z", "Z")
    agreed = race._line_of(loner)
    assert agreed is not None, "three counting entries that agree give a line"
    race._cars["a"].line_s, race._cars["b"].line_s = L / 2, L / 4
    assert race._line_of(loner) == agreed, "a later disagreement keeps the line the quorum agreed on"
    race._shared_line = None
    assert race._line_of(loner) is None, "no majority within SNAP_M: no shared line"
    two = rd.Race(TRACE, formation=False)
    pair = [Car(two, e, e.lower(), L - 15 - 10 * i) for i, e in enumerate("AB")]
    _drive(two, pair, [50, 50], 0.0, 3)
    assert two._line_of(loner) is None, "two entries are no quorum"


def t_every_car_leaving_the_next_lobbys_box_takes_over_whatever_the_others_do():
    """The next lobby's cars connect in the box and leave it within seconds of each
    other, before any of them crosses the line: by the last exit no counting car has a
    line station of its own."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    teams = "ABCD"
    old = [Car(race, e, e.lower() + "1", L - 15 - 20 * i, "Old" + e) for i, e in enumerate(teams)]
    t = _drive(race, old, [50] * 4, 0.0, 60)
    for car in old:
        car.box = True
    t = _drive(race, old, [None] * 4, t, 3)
    anchors = {e: _row(race, e, t)["distance_m"] for e in teams}
    new = []
    for i, e in enumerate(teams):
        car = Car(race, e, e.lower() + "2", 0.0, "New" + e)
        _new_lobby(car, L - 300 - 20 * i)
        new.append(car)
    t = _drive(race, new, [None] * 4, t, 3)
    for car in new:
        car.box = False
        t = _drive(race, new, [40 if c.box is False else None for c in new], t, 1)
    t = _drive(race, new, [40] * 4, t, 3)
    rows = {e: _row(race, e, t) for e in teams}
    assert all(rows[e]["driver"] == "New" + e for e in teams), \
        f"every box exit takes its entry over: {[(e, r['driver'], r['status']) for e, r in rows.items()]}"
    assert all(abs(rows[e]["distance_m"] - anchors[e] - 40 * (7 - i)) < 25 for i, e in enumerate(teams)), \
        f"each continues from its anchor: {[(rows[e]['distance_m'], anchors[e]) for e in teams]}"


def t_a_restart_lobby_of_new_connections_resumes_every_car_at_its_box_exit():
    race = rd.Race(TRACE, formation=False)
    teams = "ABC"
    old = [Car(race, e, e.lower() + "1", L - 15 - 20 * i, "Old" + e) for i, e in enumerate(teams)]
    t = _drive(race, old, [50] * 3, 0.0, 40)
    lead = max(_row(race, e, t)["distance_m"] for e in teams)
    race.red_flag(t, "keep")
    new = []
    for i, e in enumerate(teams):
        car = Car(race, e, e.lower() + "2", 0.0, "New" + e)
        _new_lobby(car, L - 300 - 20 * i)
        new.append(car)
    t = _drive(race, new, [None] * 3, t, 3)
    for car in new:
        car.box = False
    t = _drive(race, new, [40] * 3, t, 3)
    rows = {e: _row(race, e, t) for e in teams}
    assert all(r["driver"] == "New" + e and r["status"] == "racing" for e, r in rows.items()) \
        and all(abs(r["distance_m"] - lead - 120) < 15 for r in rows.values()), \
        f"no car of the restart lobby has crossed yet, each resumes from the keep anchor: {rows}"


def t_a_change_needs_a_fresh_lobby_counter():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [old], [50], 0.0, 30)
    old.box = True
    t = _drive(race, [old], [None], t, 3)
    forged = Car(race, "A", "a2", L - 15, "Lea")
    forged.along, forged.box = 40 * L - 300, True       # leaves a box on "lap 40"
    t = _drive(race, [forged], [None], t, 3)
    forged.box = False
    t = _drive(race, [forged], [40], t, 3)
    assert _row(race, "A", t)["driver"] == "Max", "a car past lap 2 of its lobby takes over nobody"


def t_a_reassigned_sender_counts_for_its_new_entry():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 5)
    a.entry = "B"                                      # the producer corrected the registration
    t = _drive(race, [a], [50], t, 1)
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["B"], race.standings(t)["entries"]


def t_moving_a_teams_only_car_away_and_back_keeps_the_team():
    for multi in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi)
        a = Car(race, "A", "a", L - 15)
        t = _drive(race, [a], [50], 0.0, 30)
        race.correct("A", 500.0, pit_stops=1)
        a.entry = "X"                                      # moved to the wrong entry by mistake
        t = _drive(race, [a], [50], t, 2)
        race.correct("A", 20.0)                            # Race Control corrects it meanwhile
        a.entry = "A"
        t = _drive(race, [a], [50], t, 2)
        row = _row(race, "A", t)
        assert row["correction_m"] == 520.0 and row["pit_stops"] == 1, (multi, row)
        assert abs(row["distance_m"] - (a.along + 520.0)) < 5, \
            f"the team counts on from its own laps: {multi} {row} {a.along}"


def t_no_line_means_no_distance():
    race = rd.Race(None, formation=False)
    a = Car(race, "A", "a", 0)
    t = _drive(race, [a], [30], 0.0, 2)
    snap = race.standings(t)
    assert snap["state"] == "no_line" and snap["entries"][0]["distance_m"] is None, snap


def _new_lobby(car, grid):
    """The car's console moves to the restart lobby, a new GT7 session: it stands in the
    box, counter 0, and GT7 cleared its lap times."""
    car.along, car.box = grid - L, True
    car.last_ms = car.best_ms = -1
    for key in ("_line_t", "_lap", "_best_due"):
        car.__dict__.pop(key, None)


def _new_session(race, cars, t):
    """The host ends the race and starts a new one in the same room: every car stands
    in its box with the counter at 0."""
    for car in cars:
        _new_lobby(car, L - 15)
    return _drive(race, list(cars), [None] * len(cars), t, 3)


def t_red_flag_anchors_and_each_car_continues_from_its_anchor():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    da, db = _row(race, "A", t)["distance_m"], _row(race, "B", t)["distance_m"]
    race.red_flag(t, "keep")
    t = _drive(race, [a, b], [30, 30], t, 5)                         # still moving in the old lobby
    assert race.standings(t)["red_flag"]["mode"] == "keep"
    assert _row(race, "A", t)["distance_m"] == da, "a red flag freezes the distance"
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)                        # A leaves the box first
    assert abs(_row(race, "A", t)["distance_m"] - (da + 200)) < 25, _row(race, "A", t)
    assert _row(race, "B", t)["distance_m"] == db and _row(race, "B", t)["status"] == "box"
    b.box = False
    t = _drive(race, [a, b], [40, 40], t, 5)
    assert abs(_row(race, "B", t)["distance_m"] - (da + 200)) < 25, \
        f"keep restarts B from A's frozen distance; its later release is its gap: {db}"
    assert _row(race, "A", t)["pit_stops"] == 0 and _row(race, "B", t)["pit_stops"] == 0, \
        "a red flag restart is no pit stop"
    race.release(t)
    assert race.standings(t)["red_flag"] is None


def t_under_the_red_flag_the_desk_keeps_each_cars_frozen_gap():
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 400)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 40)
    t = _drive(race, [a, b], [50, 50], t, 8)                       # C dropped before the crash
    race.red_flag(t + 10, "keep")
    rows = {r["entry"]: r for r in race.standings(t + 60)["entries"]}
    def near(v, want, tol):
        return isinstance(v, float) and abs(v - want) < tol
    assert near(rows["B"]["gap_time_s"], 2.0, 0.2), f"B's release delay is its frozen gap: {rows['B']}"
    assert near(rows["C"]["gap_time_s"], 7.7, 0.3), f"a DC car's computed rejoin time: {rows['C']}"
    assert near(rows["C"]["interval_time_s"], 5.7, 0.3), rows["C"]


def _dc_crash(mode="keep", dc=frozenset({"C"})):
    """A, B and C as in the frozen gap test: C dropped 8 s before the crash."""
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 400)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 40)
    t = _drive(race, [a, b], [50, 50], t, 8)
    race.red_flag(t + 10, mode, dc=dc)
    return race, t + 60


def t_the_grid_holds_each_cars_frozen_distance_and_gap():
    race, now = _dc_crash()
    snap = race.standings(now)
    rows = {r["entry"]: r for r in snap["entries"]}
    restart = snap["restart"]
    assert restart is not None and {k: restart[k] for k in ("crash", "point", "point_by", "rev", "open", "hold")} \
        == {"crash": 1, "point": None, "point_by": None, "rev": 1, "open": True, "hold": False}, restart
    places = restart["places"]
    assert [p["entry"] for p in places] == ["A", "B", "C"], places
    assert [p["dc"] for p in places] == [False, False, True], f"only C dropped before the press: {places}"
    for p in places:
        row = rows[p["entry"]]
        assert (p["distance_m"], p["laps"]) == (row["distance_m"], row["laps"]), f"the grid row is the desk row: {p} {row}"
        assert p["delay_s"] == row["gap_time_s"], f"the desk's gap is the car's own delay: {p} {row}"
    delays = [p["delay_s"] for p in places]
    assert delays[0] == 0.0 and abs(delays[1] - 2.0) < 0.2 and abs(delays[2] - 7.7) < 0.3, delays
    assert abs(rows["C"]["interval_time_s"] - (delays[2] - delays[1])) < 0.011, \
        f"the interval is the difference of the delays: {rows['C']} {delays}"
    assert snap["red_flag"]["crash"] == 1, snap["red_flag"]


def t_a_dc_car_stays_in_its_frozen_running_order():
    for mode in ("keep", "neutralise"):
        race = rd.Race(TRACE, formation=False)
        a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 400)
        t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 40)
        t = _drive(race, [a, c], [50, 50], t, 1)                     # B dropped, still ahead of C
        race.red_flag(t, mode, dc={"B"})
        places = (race.standings(t + 30)["restart"] or {}).get("places") or []
        assert [(p["entry"], p["dc"]) for p in places] == [("A", False), ("B", True), ("C", False)], \
            f"{mode}: a DC car stays where its frozen distance puts it: {places}"


def t_no_rule_moves_a_dc_car():
    for mode in ("keep", "neutralise"):
        anchors = []
        for dc in (frozenset(), frozenset({"C"})):
            race, _now = _dc_crash(mode, dc)
            anchors.append({e: race._anchor_of(race._entries[e]) for e in "ABC"})
        assert anchors[0] == anchors[1], f"{mode}: the DC flag never moves an anchor: {anchors}"


def t_an_undone_retirement_takes_its_grid_place():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    db = _row(race, "B", t)["distance_m"]
    race.retire("B", True, t)
    t = _drive(race, [a, b], [50, 50], t, 2)
    race.red_flag(t, "keep")
    assert [p["entry"] for p in (race.standings(t)["restart"] or {}).get("places", [])] == ["A"], \
        "a retired car is no place"
    race._grid["rows"]["B"]["d"] -= 100.0                     # the grid row, not B's own distance
    race.retire("B", False, t + 5)
    row = _row(race, "B", t + 5)
    places = race.standings(t + 5)["restart"]["places"]
    assert [p["entry"] for p in places] == ["A", "B"] and places[1]["distance_m"] == db - 100, places
    assert row["status"] == "red_flag" and row["waiting"] and row["distance_m"] == db - 100, \
        f"B waits on its grid row: {row}"


def t_each_crash_carries_its_own_id():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    assert race.crash == 0 and race.standings(t)["restart"] is None
    race.red_flag(t, "keep")
    race.red_flag(t + 5, "keep")
    assert race.crash == 1 and race.standings(t + 5)["red_flag"]["crash"] == 1, "a second press before any box exit"
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t + 5, 3)
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)
    assert set(race._grid["sent"]) == {"A"}, f"the grid knows who left the box: {race._grid['sent']}"
    race.red_flag(t, "keep", crash="new")
    snap = race.standings(t)
    assert race.crash == 2 and snap["red_flag"]["crash"] == 2 and snap["restart"]["crash"] == 2, \
        f"a crash after a box exit, before Restart released, is its own: {snap['red_flag']}"
    assert snap["restart"]["rev"] > 1 and [p["entry"] for p in snap["restart"]["places"]] == ["A", "B"], snap["restart"]


def t_a_release_with_every_car_held_keeps_the_crash():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    race.red_flag(t, "keep")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    race.release(t)
    race.red_flag(t + 1, "keep")
    assert race.crash == 1 and race.standings(t + 1)["red_flag"]["crash"] == 1, \
        "nobody left the box: the same crash"


def t_a_red_flag_after_a_mis_press_is_a_new_crash():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    race.red_flag(t, "keep")                                   # pressed by mistake
    race.release(t + 1)
    t = _drive(race, [a, b], [50, 50], t, 10)                  # the field raced on
    da = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    places = (race.standings(t)["restart"] or {}).get("places") or [{}]
    assert race.crash == 2 and places[0]["distance_m"] == da, \
        f"the real crash freezes the field where it is now: {places} {da}"


def t_a_red_flag_before_the_start_then_the_real_crash_is_a_new_crash():
    race = rd.Race(TRACE, formation=True)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 5)
    race.red_flag(t, "keep")                                   # on the formation lap, nobody counts yet
    race.release(t + 1)
    t = _drive(race, [a, b], [50, 50], t, 2 * L / 50 + 5)
    race.red_flag(t, "keep", dc={"B"})
    restart = race.standings(t)["restart"]
    assert race.crash == 2 and \
        [(p["entry"], p["dc"]) for p in restart["places"]] == [("A", False), ("B", True)], \
        f"a grid nobody waits on is no crash to keep: {race.crash} {restart}"


def t_a_car_that_starts_while_the_field_waits_joins_the_grid():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    race.red_flag(t, "keep")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    race.release(t)
    c = Car(race, "C", "c", L - 30)                            # a late sender counts from its line
    t = _drive(race, [a, b, c], [None, None, 50], t, 3)
    race.red_flag(t, "keep")
    restart = race.standings(t)["restart"]
    assert race.crash == 1 and restart["rev"] == 2 and [p["entry"] for p in restart["places"]] == ["A", "B", "C"], \
        f"A and B still wait: the same crash, C joins at its distance: {race.crash} {restart}"


def _near(v, want, tol):
    return isinstance(v, float) and abs(v - want) < tol


def _point_crash(late=(50, 50)):
    """A 100 m ahead of B at 50 m/s until `t0`, then 10 s at `late` speeds until the
    lobby goes silent; RED FLAG 5 s later. Returns their raw distances at `t0`."""
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t0 = _drive(race, [a, b], [50, 50], 0.0, 30)
    t = _drive(race, [a, b], list(late), t0, 10)
    race.red_flag(t + 5, "keep")
    at = {e: race._distance_at(race._entries[e], t0) for e in "AB"}
    return race, (a, b), t0, t + 5, at


def _places(race, now):
    return {p["entry"]: p for p in race.standings(now)["restart"]["places"]}


def _refused(race, *args):
    try:
        race.restart_point(*args)
    except ValueError as exc:
        return str(exc)
    return None


def t_a_correction_under_the_flag_moves_the_grid_gap():
    race, now = _dc_crash()
    race.correct("B", 50)
    rows = {r["entry"]: r for r in race.standings(now)["entries"]}
    assert _near(rows["B"]["gap_time_s"], 1.0, 0.2), f"B 50 m closer at 50 m/s: {rows['B']}"
    assert _near(rows["C"]["gap_time_s"], 7.7, 0.3) and _near(rows["C"]["interval_time_s"], 6.7, 0.3), \
        f"C's interval follows B's gap: {rows['C']}"
    assert _places(race, now)["B"]["delay_s"] == rows["B"]["gap_time_s"], "the grid row moved, not only the desk"
    race.correct("A", 50)
    rows = {r["entry"]: r for r in race.standings(now)["entries"]}
    assert _near(rows["B"]["gap_time_s"], 2.0, 0.2) and _near(rows["C"]["gap_time_s"], 8.7, 0.3), \
        f"the leader's correction moves every delay: {rows['B']} {rows['C']}"


def t_a_correction_after_a_pick_moves_the_picked_gap():
    race, _cars, t0, now, at = _point_crash(late=(50, 40))
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 2.0)}, "rc:Anna")
    race.correct("B", 50)
    assert _near(_places(race, now)["B"]["delay_s"], 1.0, 0.2), \
        f"the gap at the picked distance, not at the flag's (3.0): {_places(race, now)['B']}"


def t_a_restart_point_moves_every_held_car_back():
    race, _cars, t0, now, at = _point_crash()
    race.correct("B", 20)
    rev = race.standings(now)["restart"]["rev"]
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 3.1)}, "rc:Anna")
    snap = race.standings(now)
    rows = {r["entry"]: r for r in snap["entries"]}
    places = {p["entry"]: p for p in snap["restart"]["places"]}
    for e, adj in (("A", 0.0), ("B", 20.0)):
        assert abs(rows[e]["distance_m"] - (at[e] + adj)) < 0.06 and abs(places[e]["distance_m"] - (at[e] + adj)) < 0.06, \
            f"{e} goes back to the point, its correction kept: {rows[e]} {places[e]} {at[e]}"
    assert places["B"]["delay_s"] == 3.1 and rows["B"]["gap_time_s"] == 3.1, f"B's delay is the pick's: {places['B']}"
    restart = snap["restart"]
    assert (restart["point"], restart["point_by"], restart["rev"]) == (t0, "rc:Anna", rev + 1), restart


def t_a_pick_without_a_gap_takes_it_from_the_history_never_the_flags():
    race, _cars, t0, now, at = _point_crash(late=(50, 40))
    assert _near(_places(race, now)["B"]["delay_s"], 4.0, 0.2), "200 m at the flag"
    race.restart_point(t0, {"A": (at["A"], None), "B": (at["B"], None)}, "rc:Anna")
    places = _places(race, now)
    assert places["A"]["delay_s"] == 0.0 and _near(places["B"]["delay_s"], 2.0, 0.2), \
        f"the gap at the point from the history: {places}"
    race, _cars, t0, now, at = _point_crash(late=(50, 40))
    for ent in race._entries.values():                           # a relay restart left no history
        ent.ts, ent.ds, ent.cts, ent.cds = [], [], rd.array("d"), rd.array("d")
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], None)}, "rc:Anna")
    assert _places(race, now)["B"]["delay_s"] is None, \
        f"no delay rather than the flag's next to a moved distance: {_places(race, now)['B']}"


def t_a_new_pick_replaces_the_old_one():
    race, _cars, t0, now, at = _point_crash()
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 3.1)}, "rc:Anna")
    t1 = t0 + 5.0
    at1 = {e: race._distance_at(race._entries[e], t1) for e in "AB"}
    race.restart_point(t1, {"A": (at1["A"], 0.0), "B": (at1["B"], 2.5)}, "rc:Ben")
    restart = race.standings(now)["restart"]
    places = {p["entry"]: p for p in restart["places"]}
    assert all(abs(places[e]["distance_m"] - at1[e]) < 0.06 for e in "AB") and places["B"]["delay_s"] == 2.5, \
        f"the second pick wins: {places} {at1}"
    assert (restart["point"], restart["point_by"]) == (t1, "rc:Ben"), restart


def t_a_car_the_pick_does_not_carry_keeps_its_grid_row_as_estimated():
    race, cars, t0, t = _held()
    rows = race._grid["rows"]
    kept = dict(rows["C"])
    at = {e: race._distance_at(race._entries[e], t0) for e in "AB"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    places = _places(race, t)
    assert rows["C"] == kept and places["C"].get("estimated"), f"C keeps its grid row, shown as estimated: {places['C']}"
    assert not places["A"]["estimated"] and not places["B"]["estimated"], places
    new, _moved, shift = _relay_restart(race, cars)
    assert _places(new, t + shift)["C"]["estimated"], "the mark comes back after a relay restart"
    at["C"] = race._distance_at(race._entries["C"], t0)
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Ben")
    assert not any(p["estimated"] for p in _places(race, t).values()), "a pick that carries C ends the mark"


def t_a_car_quiet_before_the_point_keeps_its_last_state():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    last_b = race._entries["B"].distance
    t0 = _drive(race, [a], [50], t, 5)                           # B dropped before the point
    t = _drive(race, [a], [50], t0, 10)
    race.red_flag(t + 5, "keep")
    da = race._distance_at(race._entries["A"], t0)
    race.restart_point(t0, {"A": (da, None), "B": (last_b, None)}, "rc:Anna")
    b_place = _places(race, t + 5)["B"]
    assert abs(b_place["distance_m"] - last_b) < 0.06 and _near(b_place["delay_s"], 2.0, 0.2), \
        f"B keeps its last state before the point: {b_place} {last_b}"


def t_a_pick_after_the_first_box_exit_is_refused():
    race, (a, b), t0, now, at = _point_crash()
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], now, 3)
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)
    assert race.standings(t)["restart"]["open"] is False, "the first box exit closes the grid"
    before = copy.deepcopy(race._grid)
    msg = _refused(race, t0, {"A": (at["A"], 0.0), "B": (at["B"], 2.0)}, "rc:Anna")
    assert msg and "begun" in msg and race._grid == before, f"a car already out is never moved: {msg}"


def t_a_pick_after_restart_released_is_refused():
    race, (a, b), t0, now, at = _point_crash()
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], now, 3)
    race.release(t)
    msg = _refused(race, t0, {"A": (at["A"], 0.0)}, "rc:Anna")
    assert msg and "red flag" in msg, f"no pick without the red flag: {msg}"
    race.red_flag(t + 1, "keep")                                # the same crash: nobody left the box
    msg = _refused(race, t0, {"A": (at["A"], 0.0)}, "rc:Anna")
    assert race.crash == 1 and msg is None, f"a press with every car still boxed opens the picks again: {msg}"


def t_a_pick_after_the_silence_or_before_the_lobby_is_refused():
    race = rd.Race(TRACE, formation=False)
    assert "red flag" in (_refused(race, 1.0, {}, "rc:Anna") or ""), "no pick before any red flag"
    race, (a, b), t0, now, at = _point_crash()
    silent = race.standings(now)["red_flag"]["silent_at"]
    before = copy.deepcopy(race._grid)
    msg = _refused(race, silent + 0.5, {"A": (at["A"], 0.0)}, "rc:Anna")
    assert msg and race._grid == before, f"no point after the lobby went silent: {msg}"
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], now, 3)
    a.box = b.box = False
    t = _drive(race, [a, b], [40, 40], t, 20)
    lobby = race._grid["sent"]["A"]
    race.red_flag(t + 5, "keep", crash="new")
    assert race.crash == 2
    before = copy.deepcopy(race._grid)
    msg = _refused(race, lobby - 1.0, {"A": (at["A"], 0.0)}, "rc:Anna")
    assert msg and race._grid == before, f"no point before the lobby on air began: {msg}"
    assert _refused(race, lobby + 10.0, {"A": (race._distance_at(race._entries["A"], lobby + 10.0), 0.0)},
                    "rc:Anna") is None, "a point in this lobby"


def t_corrections_and_retirements_survive_a_pick():
    race = rd.Race(TRACE, formation=False)
    cars = [Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)]
    t0 = _drive(race, cars, [50, 50, 50], 0.0, 30)
    t = _drive(race, cars, [50, 50, 50], t0, 5)
    race.retire("C", True, t)
    dc_own = race._entries["C"].distance
    t = _drive(race, cars, [50, 50, 50], t, 5)
    race.red_flag(t + 5, "keep")
    race.correct("A", 30)
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    ents = race._entries
    assert "C" in race._retired and ents["C"].distance == dc_own and race._grid["rows"]["C"]["d"] == at["C"], \
        "a retired car stays retired: the pick moves only its grid row"
    assert abs(_places(race, t + 5)["A"]["distance_m"] - (at["A"] + 30)) < 0.06
    assert abs(race._anchor_of(ents["A"]) - at["A"]) < 1e-6 and abs(race._anchor_of(ents["B"]) - (at["A"] + 30)) < 1e-6, \
        "the correction still adds to the anchor"


def t_a_car_undone_after_the_first_box_exit_takes_its_picked_place():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t0 = _drive(race, [a, b], [50, 50], 0.0, 30)
    t = _drive(race, [a, b], [50, 50], t0, 5)
    race.retire("B", True, t)
    t = _drive(race, [a, b], [50, 50], t, 5)
    race.red_flag(t + 5, "keep")
    at = {e: race._distance_at(race._entries[e], t0) for e in "AB"}
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], None)}, "rc:Anna")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t + 5, 3)
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)
    race.retire("B", False, t)
    row = _row(race, "B", t)
    assert row["waiting"] and abs(row["distance_m"] - at["B"]) < 0.06, f"B waits at its picked row: {row} {at['B']}"
    b.box = False
    t = _drive(race, [a, b], [40, 40], t, 5)
    assert abs(_row(race, "B", t)["distance_m"] - (at["A"] + 200)) < 25, \
        f"B starts from its anchor: {_row(race, 'B', t)} {at['A']}"


def _grid_order(race, now):
    return [p["entry"] for p in race.standings(now)["restart"]["places"]]


def _ordered(race, *args):
    try:
        race.set_restart_order(*args)
    except ValueError as exc:
        stale = isinstance(exc, rd.RestartOrderStale)
        assert stale == (str(exc) == "the restart order changed meanwhile"), \
            f"only a stale revision is RestartOrderStale: {exc!r}"
        return str(exc)
    return None


def t_race_control_swaps_any_two_held_cars():
    race, now = _dc_crash(dc=frozenset())
    rev = race.standings(now)["restart"]["rev"]
    race.set_restart_order(["C", "B", "A"], rev)
    restart = race.standings(now)["restart"]
    assert [p["entry"] for p in restart["places"]] == ["C", "B", "A"], f"A and C swapped: {restart['places']}"
    assert restart["rev"] == rev + 1 and not any(p["dc"] for p in restart["places"]), restart


def t_the_go_delays_move_with_the_cars():
    race, now = _dc_crash()
    ents = race._entries
    before = _places(race, now)
    anchors = {e: race._anchor_of(ents[e]) for e in "ABC"}
    race.set_restart_order(["C", "B", "A"], race.standings(now)["restart"]["rev"])
    after = _places(race, now)
    assert all(after[e]["delay_s"] == before[e]["delay_s"] for e in "ABC"), \
        f"each car keeps its own delay: {before} {after}"
    assert {e: race._anchor_of(ents[e]) for e in "ABC"} == anchors, "the hand order moves no anchor"


def t_under_the_red_flag_the_table_follows_the_hand_order():
    race, now = _dc_crash()
    race.set_classes({"A": "X", "B": "Y", "C": "X"})
    snap = race.standings(now)
    delays = {p["entry"]: p["delay_s"] for p in snap["restart"]["places"]}
    race.set_restart_order(["C", "B", "A"], snap["restart"]["rev"])
    after = race.standings(now)
    rows = after["entries"]
    assert [r["entry"] for r in rows] == ["C", "B", "A"], f"the table follows Race Control's order: {rows}"
    assert all(r["gap_time_s"] == delays[r["entry"]] for r in rows), \
        f"each row keeps its own delay as its gap: {rows} {delays}"
    assert [r["interval_time_s"] for r in rows] == \
        [None, round(delays["C"] - delays["B"], 2), round(delays["B"] - delays["A"], 2)], \
        f"the interval to a car with the longer delay ahead is the difference: {rows}"
    assert {r["entry"]: r["class_pos"] for r in rows} == {"C": 1, "B": 1, "A": 2}, \
        f"the class places follow the hand order: {rows}"
    assert [r["class_interval_time_s"] for r in rows] == [None, None, round(delays["C"] - delays["A"], 2)], \
        f"the class intervals follow too: {rows}"
    assert after["lap"] == snap["lap"], "the lap counter stays the distance leader's"


def t_a_hand_order_on_an_old_revision_is_refused():
    race, now = _dc_crash()
    rev = race.standings(now)["restart"]["rev"]
    race.set_restart_order(["C", "B", "A"], rev)
    err = _ordered(race, ["B", "A", "C"], rev)
    assert err == "the restart order changed meanwhile", err
    assert _grid_order(race, now) == ["C", "B", "A"], "the first order stands"
    race.set_restart_order(["C", "B", "A"], rev + 1)
    assert _grid_order(race, now) == ["C", "B", "A"], "the same order again changes nothing"


def t_a_hand_order_needs_exactly_the_held_cars():
    race, now = _dc_crash()
    rev = race.standings(now)["restart"]["rev"]
    for bad in (["A", "B"], ["A", "B", "C", "X"], ["A", "B", "C", "C"], ["A", "B", "B"]):
        assert _ordered(race, bad, rev) is not None, f"{bad} must be refused"
    assert _grid_order(race, now) == ["A", "B", "C"] and race.standings(now)["restart"]["rev"] == rev, \
        "a refused order changes nothing"
    race.retire("B", True, now)
    assert _ordered(race, ["C", "A"], rev) == "the restart order changed meanwhile", \
        "a retirement makes the desk's order stale"
    rev = race.standings(now)["restart"]["rev"]
    assert _ordered(race, ["C", "B", "A"], rev) is not None, "a retired car is no place"
    race.set_restart_order(["C", "A"], rev)
    assert _grid_order(race, now) == ["C", "A"]
    assert sorted(race._grid["order"]) == sorted(race._grid["rows"]), "the retired row stays on the grid"
    race.release(now)
    assert _ordered(race, ["A", "C"], race._grid["rev"]) is not None, "the order is fixed after Restart released"
    assert _ordered(rd.Race(TRACE, formation=False), ["A"], 1) is not None, "no red flag, no order"


def t_a_hand_order_after_the_first_box_exit_is_refused():
    race, (a, b), _t0, now, _at = _point_crash()
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], now, 3)
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)
    rev = race.standings(t)["restart"]["rev"]
    err = _ordered(race, ["B", "A"], rev)
    assert err and "begun" in err and _grid_order(race, t) == ["A", "B"], f"a car already out keeps its place: {err}"


def t_a_car_already_out_keeps_its_table_slot_under_the_hand_order():
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 40)
    race.red_flag(t + 5, "keep")
    for car in (a, b, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, c], [None, None, None], t + 5, 3)
    race.set_restart_order(["C", "B", "A"], race.standings(t)["restart"]["rev"])
    a.box = False
    t = _drive(race, [a, b, c], [40, None, None], t, 5)
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "C", "B"], \
        f"A counts again from its anchor, the held cars follow in the hand order: {race.standings(t)['entries']}"


def t_an_undone_retirement_joins_the_hand_order_at_its_distance():
    race, now = _dc_crash()
    race.retire("B", True, now)
    race.set_restart_order(["C", "A"], race.standings(now)["restart"]["rev"])
    rev = race.standings(now)["restart"]["rev"]
    race.retire("B", False, now + 1)
    restart = race.standings(now + 1)["restart"]
    assert [p["entry"] for p in restart["places"]] == ["B", "C", "A"], \
        f"B goes ahead of the first car its distance beats, C and A keep their order: {restart['places']}"
    assert restart["rev"] > rev, "a stale desk order is refused after the undo"


def t_a_new_pick_keeps_the_hand_order():
    race, _cars, t0, now, at = _point_crash()
    race.restart_point(t0, {"A": (at["B"] - 50, 0.0), "B": (at["B"], 1.0)}, "rc:Anna")
    assert _grid_order(race, now) == ["B", "A"], "without a hand order the pick sets the positions"
    race, _cars, t0, now, at = _point_crash()
    race.set_restart_order(["B", "A"], race.standings(now)["restart"]["rev"])
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 2.0)}, "rc:Anna")
    assert _grid_order(race, now) == ["B", "A"], "a pick keeps Race Control's order"
    assert [r["entry"] for r in race.standings(now)["entries"]] == ["B", "A"]


def t_a_correction_reranks_the_grid_only_without_a_hand_order():
    race, now = _dc_crash()
    race.correct("C", 900)
    assert _grid_order(race, now) == ["C", "A", "B"] and \
        [r["entry"] for r in race.standings(now)["entries"]] == ["C", "A", "B"], \
        "without a hand order the corrected distance ranks"
    race, now = _dc_crash()
    race.set_restart_order(["A", "B", "C"], race.standings(now)["restart"]["rev"])
    race.correct("C", 900)
    assert _grid_order(race, now) == ["A", "B", "C"] and \
        [r["entry"] for r in race.standings(now)["entries"]] == ["A", "B", "C"], \
        "Race Control's order stands over a correction"


def t_an_estimated_car_goes_back_with_the_pick():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    t = _drive(race, [a], [50], t, rd.NO_DATA_S + 1)
    race.estimate("B", "A", 2.0, t)
    t0 = _drive(race, [a], [50], t, 5)
    t = _drive(race, [a], [50], t0, 10)
    race.red_flag(t + 5, "keep")
    race.correct("B", 10)
    da = race._distance_at(race._entries["A"], t0)
    db = da - 150.0
    race.restart_point(t0, {"A": (da, 0.0), "B": (db, None)}, "rc:Anna")
    row = _row(race, "B", t + 5)
    assert abs(row["distance_m"] - (db + 10)) < 0.06 and abs(_places(race, t + 5)["B"]["distance_m"] - (db + 10)) < 0.06, \
        f"the estimate goes back with the pick: {row} {db}"
    t = _drive(race, [a, b], [None, None], t + 5, 1)            # B's data returns
    assert race.take_ended_estimates() == ["B"] and _row(race, "B", t)["waiting"], "its data ends the estimate"
    assert abs(_places(race, t)["B"]["distance_m"] - (db + 10)) < 0.06, "its grid row stays the pick's"


def t_a_pit_stop_after_the_point_stays_counted():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t0 = _drive(race, [a, b], [50, 50], 0.0, 30)
    a.box = True
    t = _drive(race, [a, b], [None, 50], t0, 5)
    a.box = False
    t = _drive(race, [a, b], [50, 50], t, 3)
    assert _row(race, "A", t)["pit_stops"] == 1
    race.red_flag(t + 5, "keep")
    at = {e: race._distance_at(race._entries[e], t0) for e in "AB"}
    race.restart_point(t0, {"A": (at["A"], None), "B": (at["B"], None)}, "rc:Anna")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t + 5, 3)
    a.box = b.box = False
    t = _drive(race, [a, b], [40, 40], t, 5)
    assert _row(race, "A", t)["pit_stops"] == 1 and _row(race, "B", t)["pit_stops"] == 0, \
        "a pit stop between the point and the crash stays counted"


def t_the_first_box_exit_drops_what_each_car_drove_after_the_point():
    keep = rd.HISTORY_S
    rd.HISTORY_S = 5.0                                          # part of it in the coarse history
    try:
        race, (a, b), t0, now, at = _point_crash()
        race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], None)}, "rc:Anna")
        ents = race._entries
        assert any(x > t0 for x in ents["B"].cts) and any(x > t0 for x in ents["B"].ts), "both lists reach past t0"
        for car in (a, b):
            _new_lobby(car, L - 15)
        t = _drive(race, [a, b], [None, None], now, 3)
        a.box = False
        _drive(race, [a, b], [40, None], t, 5)
    finally:
        rd.HISTORY_S = keep
    out = race._grid["sent"]["A"]
    for e in "AB":
        kept = list(ents[e].ts) + list(ents[e].cts)
        assert not [x for x in kept if t0 < x < out], f"{e}'s history ends at the point"
    assert max(list(ents["B"].ts) + list(ents["B"].cts)) <= t0
    assert race._pauses[-1] == (t0, out), f"the stoppage starts at the point: {race._pauses}"


def _held(mode="keep"):
    """A, B and C 100 m apart at 50 m/s; RED FLAG 10 s after `t0`, every car then
    stands in the restart lobby's box."""
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t0 = _drive(race, list(cars), [50, 50, 50], 0.0, 40)
    t = _drive(race, list(cars), [50, 50, 50], t0, 10)
    race.red_flag(t, mode)
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 3)
    return race, cars, t0, t


def _out(race, cars, t, seconds, *sent):
    """The cars in `sent` leave the box; every car out drives on at 40 m/s."""
    for car in sent:
        car.box = False
    return _drive(race, list(cars), [None if c.box else 40 for c in cars], t, seconds)


def _asks(race, *args, **kw):
    try:
        race.red_flag(*args, **kw)
    except rd.CrashChoiceNeeded:
        return True
    return False


def _state(race, now):
    return (copy.deepcopy(race._grid), copy.deepcopy(race._red), race._red_flags, race.crash,
            race._stopped, list(race._pauses), race.standings(now))


def t_a_red_flag_after_the_first_box_exit_needs_a_choice():
    assert issubclass(rd.CrashChoiceNeeded, ValueError)
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 5, cars[0])
    assert race.restart_begun(), "a car left the restart box"
    before = _state(race, t)
    for choice in (None, "maybe"):
        assert _asks(race, t, "keep", crash=choice), f"{choice!r}: Race Control must choose"
        assert _state(race, t) == before, "an unanswered press changes nothing"
    race.release(t)
    t = _out(race, cars, t, 1)
    assert _asks(race, t, "keep"), "after Restart released too"


def t_a_second_press_before_any_box_exit_asks_nothing():
    race, _cars, _t0, t = _held()
    assert not race.restart_begun()
    assert not _asks(race, t, "keep") and not _asks(race, t + 1, "keep", crash="new"), \
        "no car left the box: a plain second press"
    assert race.crash == 1 and race.standings(t + 1)["restart"]["crash"] == 1


def t_same_restart_repeated_puts_every_car_back_on_its_grid_place():
    race, cars, t0, t = _held()
    a, b, _c = cars
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    race.set_restart_order(["A", "C", "B"], race._grid["rev"])
    grid = copy.deepcopy(race._grid)
    anchors = {e: race._anchor_of(race._entries[e]) for e in "ABC"}
    t = _out(race, cars, t, 300 / 40, a)                        # A drives 300 m of the aborted restart
    assert race._entries["A"].distance > at["A"] + 250
    race.red_flag(t, "keep", crash="repeat")
    restart = race.standings(t)["restart"]
    place_a = next(p for p in restart["places"] if p["entry"] == "A")
    row_a = _row(race, "A", t)
    assert race.crash == 1 and restart["crash"] == 1, "the same crash"
    assert row_a["waiting"] and abs(row_a["distance_m"] - at["A"]) < 0.06 and place_a["distance_m"] == row_a["distance_m"], \
        f"A waits at its grid place again: {row_a} {at['A']}"
    assert (restart["point"], restart["point_by"]) == (t0, "rc:Anna"), restart
    assert [p["entry"] for p in restart["places"]] == ["A", "C", "B"] and race._grid["hand"], "the hand order stands"
    assert {p["entry"]: p["delay_s"] for p in restart["places"]} == \
        {e: round(grid["rows"][e]["gap"], 2) for e in "ABC"}, "every car keeps its delay"
    assert restart["open"] and restart["rev"] == grid["rev"] + 1 and race._grid["sent"] == {} \
        and not race.restart_begun(), restart
    ent_a = race._entries["A"]
    assert max(list(ent_a.ts) + list(ent_a.cts)) <= t0, "A's run in the aborted restart is gone"
    _new_lobby(a, L - 15)                                       # A's counter drops; B and C stay boxed at lap 0
    t = _drive(race, list(cars), [None] * 3, t, 3)
    t = _out(race, cars, t, 5, a)
    assert abs(_row(race, "A", t)["distance_m"] - (anchors["A"] + 200)) < 25, \
        f"A starts again from its grid anchor: {_row(race, 'A', t)} {anchors['A']}"
    t = _out(race, cars, t, 5, b)
    assert abs(_row(race, "B", t)["distance_m"] - (anchors["B"] + 200)) < 25, \
        f"B, never out, starts from its grid anchor: {_row(race, 'B', t)} {anchors['B']}"


def t_a_repeat_restarts_from_a_new_session_in_the_same_room():
    race, cars, _t0, t = _held()
    a, b, _c = cars
    anchors = {e: race._anchor_of(race._entries[e]) for e in "AB"}
    t = _out(race, cars, t, 2.2 * L / 40, a)                    # A drives two laps of the aborted restart
    assert a.lap() == 3 and race.fastest is not None and race.fastest["entry"] == "A", race.fastest
    fastest = dict(race.fastest)
    race.red_flag(t, "keep", crash="repeat")
    assert race.fastest == fastest, "a fastest lap from the aborted restart stays"
    a.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    t = _out(race, cars, t, 5, a)
    assert _row(race, "A", t)["waiting"], "a box exit in the session the aborted restart ran in is no restart"
    t = _new_session(race, cars, t)
    t = _out(race, cars, t, 5, a)
    assert abs(_row(race, "A", t)["distance_m"] - (anchors["A"] + 200)) < 25, \
        f"A counts on from its grid anchor at the new session's box exit: {_row(race, 'A', t)} {anchors['A']}"
    t = _out(race, cars, t, 5, b)
    assert abs(_row(race, "B", t)["distance_m"] - (anchors["B"] + 200)) < 25, \
        f"B starts from its grid anchor: {_row(race, 'B', t)} {anchors['B']}"
    assert race.fastest == fastest and _row(race, "A", t)["pit_stops"] == 0, "no box stop here is a pit stop"


def t_a_repeat_keeps_the_pit_stops_of_the_aborted_restart():
    race, cars, _t0, t = _held()
    a = cars[0]
    t = _out(race, cars, t, 5, a)
    a.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    t = _out(race, cars, t, 3, a)
    assert _row(race, "A", t)["pit_stops"] == 1, "A pitted in the aborted restart"
    race.red_flag(t, "keep", crash="repeat")
    assert _row(race, "A", t)["pit_stops"] == 1, "the repeat keeps the pit stop; Race Control corrects it by hand"


def t_a_pit_stop_in_the_repeated_restart_counts_again():
    race, cars, _t0, t = _held()
    a = cars[0]
    t = _out(race, cars, t, 5, a)
    a.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    t = _out(race, cars, t, 3, a)
    race.red_flag(t, "keep", crash="repeat")
    a.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    t = _out(race, cars, t, 3, a)
    assert _row(race, "A", t)["pit_stops"] == 1, "a box stop while held is no pit stop"
    _new_lobby(a, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 3)
    t = _out(race, cars, t, 5, a)
    a.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    t = _out(race, cars, t, 3, a)
    assert _row(race, "A", t)["pit_stops"] == 2, "a stop in the repeated restart is a new pit lane visit"


def t_a_repeat_keeps_the_crash_whatever_the_field_did():
    race = rd.Race(TRACE, formation=False)
    cars = a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, list(cars), [50, 50, 50], 0.0, 40)
    race.red_flag(t, "keep")
    for car in (a, c):                                          # B stays in its old session
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None, 50, None], t, 3)
    race.release(t)
    t = _out(race, cars, t, 5, a)
    assert not race._entries["B"].waiting, "B counts on in its old session"
    race.red_flag(t, "keep", crash="repeat")
    assert race.crash == 1 and race.standings(t)["restart"]["crash"] == 1, "Race Control named the same restart"


def t_a_pick_after_a_repeat_stays_inside_the_crashs_lobby():
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 1, *cars)
    race.release(t)
    lobby = race._lobby_at
    t = _out(race, cars, t, 30)
    race.red_flag(t, "keep", crash="new")
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 3)
    t = _out(race, cars, t, 5, cars[0])
    race.red_flag(t, "keep", crash="repeat")
    assert "lobby" in (_refused(race, lobby - 1.0, {}, "rc:Anna") or ""), "no point before the crash's lobby began"
    assert _refused(race, lobby + 10.0, {}, "rc:Anna") is None, "a point in the crash's lobby, before the aborted restart"


def t_a_repeat_after_restart_released_brings_back_the_crash():
    race, cars, _t0, t = _held()
    red = dict(race.standings(t)["red_flag"])
    race.release(t)
    t = _out(race, cars, t, 5, cars[0])
    assert race.standings(t)["restart"]["hold"]
    race.red_flag(t, "keep", crash="repeat")
    assert not race.standings(t)["restart"]["hold"], "the red flag holds the field again, no hold after a release"
    now = race.standings(t)["red_flag"]
    keys = ("crash", "silent_at")
    assert now is not None and {k: now[k] for k in keys} == {k: red[k] for k in keys}, \
        f"the crash and its silence hold again: {now} {red}"


def t_a_red_flag_after_restart_released_with_no_car_out_asks_nothing():
    race, cars, t0, t = _held()
    rows = copy.deepcopy(race._grid["rows"])
    red = race.standings(t)["red_flag"]
    race.release(t)
    assert not _asks(race, t + 1, "keep"), "no car left the box: nothing to ask"
    snap = race.standings(t + 1)
    restart = snap["restart"]
    assert race.crash == 1 and race._grid["rows"] == rows and restart["open"], \
        f"the same grid holds again, open for a pick: {restart}"
    assert snap["red_flag"]["silent_at"] == red["silent_at"], f"the same crash keeps its silence: {snap['red_flag']}"
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    anchor = race._anchor_of(race._entries["A"])
    race.release(t + 2)
    t = _out(race, cars, t + 2, 5, cars[0])
    assert abs(_row(race, "A", t)["distance_m"] - (anchor + 200)) < 25 and abs(anchor - at["A"]) < 1e-6, \
        f"A starts from its picked grid anchor: {_row(race, 'A', t)} {anchor}"


def t_a_new_crash_freezes_the_field_where_it_is_now():
    race, cars, _t0, t = _held()
    silent = race.standings(t)["red_flag"]["silent_at"]
    held_b = _row(race, "B", t)["distance_m"]
    t = _out(race, cars, t, 300 / 40, cars[0])
    da = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep", crash="new")
    snap = race.standings(t)
    places = {p["entry"]: p for p in snap["restart"]["places"]}
    assert race.crash == 2 and snap["restart"]["crash"] == 2 and snap["red_flag"]["crash"] == 2
    assert places["A"]["distance_m"] == da and snap["restart"]["point"] is None, \
        f"A is frozen where it is now: {places['A']} {da}"
    assert places["B"]["distance_m"] == held_b, "B, still held, keeps its old distance"
    assert snap["red_flag"]["silent_at"] > silent and race._grid["sent"] == {}, \
        "a new silence, a new grid"


def t_a_new_crash_is_new_whoever_still_waits():
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 5, cars[0])
    race.retire("A", True, t)
    race.red_flag(t, "keep", crash="new")
    assert race.crash == 2 and race.standings(t)["restart"]["crash"] == 2, "Race Control named a new crash"


def t_a_red_flag_while_every_car_keeps_sending_holds_the_field_until_the_session_ends():
    race = rd.Race(TRACE, formation=False)
    cars = a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t0 = _drive(race, list(cars), [50, 50, 50], 0.0, 30)
    t = _drive(race, list(cars), [50, 50, 50], t0, 10)
    frozen = {e: _row(race, e, t)["distance_m"] for e in "ABC"}
    race.red_flag(t, "keep")                                    # Race Control's call: the lobby runs on
    press = t
    t = _drive(race, list(cars), [30, 30, 30], t, 10)           # the field drives on to the pits
    for car in cars:
        car.box = True
    t = _drive(race, list(cars), [None] * 3, t, 4)
    for car in cars:
        car.box = False
    t = _drive(race, list(cars), [20, 20, 20], t, 3)
    snap = race.standings(t)
    rows = {r["entry"]: r for r in snap["entries"]}
    assert all(rows[e]["distance_m"] == frozen[e] and rows[e]["waiting"] and rows[e]["pit_stops"] == 0 for e in "ABC"), \
        f"cars sending under the flag never count on: {rows}"
    assert snap["red_flag"]["silent_at"] == t > press, f"the field still sends: no silence yet: {snap['red_flag']}"
    delays = {p["entry"]: p["delay_s"] for p in snap["restart"]["places"]}
    assert delays["A"] == 0.0 and _near(delays["B"], 2.0, 0.2) and _near(delays["C"], 4.0, 0.2), delays
    assert _refused(race, press + 1.0, {"A": (frozen["A"], 0.0)}, "rc:Anna"), "no point after the press"
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    assert _refused(race, t0, {e: (d, None) for e, d in at.items()}, "rc:Anna") is None, "a point before the press"
    anchors = {e: race._anchor_of(race._entries[e]) for e in "ABC"}
    end = t
    t = _new_session(race, cars, t)                             # the host ends the race and starts a new one
    assert race.standings(t)["red_flag"]["silent_at"] == end, "the session end stands in for the silence"
    race.release(t)
    t = _out(race, cars, t, 5, a)
    assert race.standings(t)["restart"]["hold"] and _row(race, "B", t)["gap_time_s"] == round(race._grid["rows"]["B"]["gap"], 2)
    assert abs(_row(race, "A", t)["distance_m"] - (anchors["A"] + 200)) < 25, _row(race, "A", t)
    assert _asks(race, t, "keep"), "the restart began: Race Control must choose"
    race.red_flag(t, "keep", crash="repeat")
    t = _new_session(race, cars, t)
    t = _out(race, cars, t, 5, a)
    assert abs(_row(race, "A", t)["distance_m"] - (anchors["A"] + 200)) < 25, \
        f"the repeat restarts A from its grid anchor in a new session: {_row(race, 'A', t)}"


def _hold(hand=None):
    """`_held`, B 2 s behind A, C 2 s behind B; Restart released, then A out."""
    race, cars, _t0, t = _held()
    if hand:
        race.set_restart_order(hand, race._grid["rev"])
    delays = {p["entry"]: p["delay_s"] for p in race.standings(t)["restart"]["places"]}
    race.release(t)
    assert race.standings(t)["restart"]["hold"], "the hold starts at Restart released"
    t = _out(race, cars, t, 5, cars[0])
    return race, cars, t, delays


def t_the_desks_keep_the_grid_gaps_after_restart_released():
    race, _cars, t, delays = _hold()
    snap = race.standings(t)
    rows = {r["entry"]: r for r in snap["entries"]}
    assert snap["red_flag"] is None and snap["restart"]["hold"], snap["restart"]
    assert _near(delays["B"], 2.0, 0.2) and _near(delays["C"], 4.0, 0.2), delays
    assert rows["B"]["gap_time_s"] == delays["B"] and rows["C"]["gap_time_s"] == delays["C"], \
        f"each held car keeps its delay though A is out: {rows['B']} {rows['C']}"
    assert rows["B"]["interval_time_s"] is None and rows["C"]["interval_time_s"] == round(delays["C"] - delays["B"], 2), \
        f"the interval is the difference to the held car ahead: {rows['B']} {rows['C']}"
    assert rows["B"]["gap_s"] is None and rows["C"]["gap_s"] is None, "the viewers' gaps stay empty"


def t_in_the_hold_each_class_keeps_its_grid_gaps():
    race, cars, _t0, t = _held()
    race.set_classes({"A": "X", "B": "Y", "C": "Y"})
    delays = {p["entry"]: p["delay_s"] for p in race.standings(t)["restart"]["places"]}
    race.release(t)
    t = _out(race, cars, t, 5, cars[0])
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    assert rows["B"]["class_gap_time_s"] == 0.0 and rows["B"]["class_interval_time_s"] is None, rows["B"]
    assert rows["C"]["class_gap_time_s"] == round(delays["C"] - delays["B"], 2) == rows["C"]["class_interval_time_s"], \
        f"C's class gap is its delay behind its class leader's: {rows['C']}"


def t_the_hand_order_holds_until_the_live_gaps_return():
    race, cars, t, delays = _hold(hand=["A", "C", "B"])
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "C", "B"], f"the hold keeps Race Control's order: {rows}"
    assert [r["gap_time_s"] for r in rows[1:]] == [delays["C"], delays["B"]], rows
    t = _out(race, cars, t, 5, cars[1], cars[2])
    assert not race.standings(t)["restart"]["hold"]
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "B", "C"], "live gaps rank again"


def t_a_correction_in_the_hold_moves_the_grid_gap():
    race, _cars, t, delays = _hold()
    race.correct("B", 50)
    assert _near(_row(race, "B", t)["gap_time_s"], delays["B"] - 1.0, 0.2), \
        f"B 50 m closer at 50 m/s: {_row(race, 'B', t)}"


def t_the_hold_ends_when_the_first_car_completes_its_first_lap():
    race, cars, t, delays = _hold()                             # A drove 200 m since its box exit
    t = _out(race, cars, t, (L - 240) / 40, cars[1])
    assert race.standings(t)["restart"]["hold"] and _row(race, "C", t)["gap_time_s"] == delays["C"], \
        "A has not yet driven a lap since its box exit"
    t = _out(race, cars, t, 2)
    assert not race.standings(t)["restart"]["hold"], "A, the first car sent, drove its first lap after its box exit"
    assert _row(race, "C", t)["gap_time_s"] is None, "no held gap once the live gaps return"


def t_the_hold_ends_when_the_last_car_is_sent():
    race, cars, t, _delays = _hold()
    t = _out(race, cars, t, 2, cars[1])
    assert race.standings(t)["restart"]["hold"], "C still waits"
    t = _out(race, cars, t, 2, cars[2])
    assert not race.standings(t)["restart"]["hold"], "every held car is out"


def t_a_car_whose_sender_joins_after_restart_released_starts_from_its_grid_place():
    race = rd.Race(TRACE, formation=False)
    cars = a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, list(cars), [50, 50, 50], 0.0, 40)
    race.red_flag(t, "keep")
    for car in (a, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, c], [None, None], t, rd.NO_DATA_S + 1)   # B's sender is silent
    anchor = race._anchor_of(race._entries["B"])
    race.release(t)
    t = _out(race, [a, c], t, 5, a)
    assert race._entries["B"].waiting, "B still waits for its restart"
    _new_lobby(b, L - 15)
    t = _drive(race, list(cars), [40, None, None], t, 3)
    t = _out(race, cars, t, 5, b)
    assert abs(_row(race, "B", t)["distance_m"] - (anchor + 200)) < 25, \
        f"B starts from its grid anchor: {_row(race, 'B', t)} {anchor}"


def t_a_car_sent_after_the_hold_still_starts_from_its_grid_place():
    race, cars, t, _delays = _hold()
    anchor = race._anchor_of(race._entries["B"])
    t = _out(race, cars, t, 1.1 * L / 40)
    assert not race.standings(t)["restart"]["hold"]
    t = _out(race, cars, t, 5, cars[1])
    assert abs(_row(race, "B", t)["distance_m"] - (anchor + 200)) < 25, \
        f"B starts from its grid anchor: {_row(race, 'B', t)} {anchor}"


def t_a_repeat_counts_the_gaps_on_one_clock():
    for pick in ("none", "before", "after"):
        race = rd.Race(TRACE, formation=False)
        cars = a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
        t0 = _drive(race, list(cars), [50, 50, 20], 0.0, 140)
        t = _drive(race, list(cars), [50, 50, 20], t0, 10)
        race.red_flag(t, "keep")
        press = t
        if pick == "before":
            at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
            race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
        for car in cars:
            _new_lobby(car, L - 15)
        t = _drive(race, list(cars), [None] * 3, t, 30)
        assert race.standings(t)["red_flag"]["silent_at"] == press, "a new lobby's samples are no old session's"
        a.box = False
        t = _drive(race, list(cars), [50, None, None], t, 20)      # the aborted restart
        race.red_flag(t, "keep", crash="repeat")
        if pick == "after":
            at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
            race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
        t = _new_session(race, cars, t)
        t = _drive(race, list(cars), [None] * 3, t, 30)
        a.box = False
        t = _drive(race, list(cars), [50, None, None], t, 2)
        b.box = False
        t = _drive(race, list(cars), [50, 50, None], t, 1)
        c.box = False
        t = _drive(race, list(cars), [50, 50, 50], t, 0.5)
        race.release(t)
        held_from = t0 if pick != "none" else race._held_from(race._grid["red"])
        paused = sum(b - a for a, b in race._pauses)
        assert abs(paused - (race._grid["sent"]["A"] - held_from)) < 1e-6, \
            f"pick {pick}: one stoppage from the point to the restart: {race._pauses}"
        for _ in range(20):
            rb, rc = _row(race, "B", t), _row(race, "C", t)
            assert _near(rb["gap_time_s"], 2.0, 0.3), f"pick {pick}: B's gap is its stagger: {rb}"
            assert rc["lapped"] == 1 and _near(rc["gap_time_s"], L / 50 + 3.0, 0.5), \
                f"pick {pick}: C reads A's lap plus its 3 s, without either stoppage: {rc}"
            t = _drive(race, list(cars), [50, 50, 50], t, 0.5)


def t_a_box_stop_in_the_old_lobby_is_no_restart():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 20)
    da = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    a.box = True
    t = _drive(race, [a], [None], t, 3)
    a.box = False
    t = _drive(race, [a], [40], t, 5)
    row = _row(race, "A", t)
    assert row["distance_m"] == da and row["status"] == "red_flag", \
        f"only the restart lobby's box exit resumes: {row}"


def t_a_loading_blink_at_a_box_stop_is_no_new_session():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 20)
    da = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    a.box = True
    t = _drive(race, [a], [None], t, 2)
    a.loading = True                                            # GT7 blinks it at a pit stop in the running session
    t = _drive(race, [a], [None], t, 0.1)
    a.loading = False
    t = _drive(race, [a], [None], t, 2)
    a.box = False
    t = _drive(race, [a], [40], t, 5)
    row = _row(race, "A", t)
    assert row["distance_m"] == da and row["status"] == "red_flag", f"a pit stop in the running session is no restart: {row}"


def t_a_neutralised_restart_levels_cars_on_the_same_lap():
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 25)
    t = _drive(race, [a, b, c], [50, 50, 25], 0.0, 160)               # C is a lap down
    da, dc = _row(race, "A", t)["distance_m"], _row(race, "C", t)["distance_m"]
    assert _row(race, "C", t)["lapped"] == 1
    race.red_flag(t, "keep")
    race.set_restart_mode("neutralise")
    for car in (a, b, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, c], [None, None, None], t, 3)
    t = _drive(race, [a, b, c], [None, None, None], t, 0.1)
    for car in (a, b, c):
        car.box = False
    t = _drive(race, [a, b, c], [40, 40, 40], t, 1)
    ra, rb, rc = (_row(race, e, t) for e in "ABC")
    assert abs(ra["distance_m"] - rb["distance_m"]) < 1, "cars on the same lap start level"
    assert abs(ra["distance_m"] - (da + 40)) < 10 and abs(rc["distance_m"] - (dc + 40)) < 10, \
        "a lapped car keeps its own lap"
    assert [r["entry"] for r in race.standings(t)["entries"]][-1] == "C"


def t_a_neutralised_restart_levels_the_laps_the_tower_shows():
    race = rd.Race(TRACE, formation=False)
    a, c = Car(race, "A", "a", L - 15), Car(race, "C", "c", L - 25)
    t = _drive(race, [a, c], [50, 25], 0.0, 160)                      # C is a lap down on the road
    race.correct("C", L)                                              # Race Control gives the lap back
    da = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    race.set_restart_mode("neutralise")
    for car in (a, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, c], [None, None], t, 3)
    t = _drive(race, [a, c], [None, None], t, 0.1)
    for car in (a, c):
        car.box = False
    t = _drive(race, [a, c], [40, 40], t, 1)
    ra, rc = _row(race, "A", t), _row(race, "C", t)
    assert abs(ra["distance_m"] - rc["distance_m"]) < 1 and abs(ra["distance_m"] - (da + 40)) < 10, \
        f"cars the tower shows on the same lap start level: {ra['distance_m']} {rc['distance_m']}"


def t_corrections_move_order_gaps_and_pit_stops():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.correct("B", 150.0, pit_stops=2)
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["B", "A"], rows
    assert rows[1]["gap_s"] is not None and abs(rows[1]["gap_s"] - 1.0) < 0.15, \
        f"A is 50 m behind the corrected B: {rows[1]}"
    assert rows[0]["pit_stops"] == 2 and rows[0]["correction_m"] == 150.0
    race.correct("B", -150.0, pit_stops=-2)
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "B"]


def t_a_rejoin_starts_the_team_at_the_leaders_distance():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    lead, gone = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [lead, gone], [50, 50], 0.0, 30)
    t = _drive(race, [lead], [50], t, 30)                               # B disconnected
    race.rejoin("B", True)
    lead.box = True
    t = _drive(race, [lead], [None], t, 3)
    start = _row(race, "A", t)["distance_m"]
    nxt, back = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 15, "Ben")
    t = _drive(race, [nxt, back], [40, 40], t, 2)                       # lap 1 of the next lobby
    nxt.box = back.box = True
    t = _drive(race, [nxt, back], [None, None], t, 3)
    nxt.box = False
    t = _drive(race, [nxt, back], [40, None], t, 10)                   # B departs 10 s later
    back.box = False
    t = _drive(race, [nxt, back], [40, 40], t, 5)
    rb = _row(race, "B", t)
    assert rb["driver"] == "Ben" and abs(rb["distance_m"] - (start + 200)) < 25, (rb, start)
    assert abs(rb["gap_s"] - 10.0) < 0.5, f"the later departure is the deficit: {rb}"
    assert race.take_used_rejoins() == ["B"] and race.take_used_rejoins() == [], \
        "a consumed rejoin is reported once, so the service can drop the saved mark"


def t_a_rejoin_starts_where_the_leaders_old_car_stopped_even_after_an_early_switch():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    lead, gone = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    quiet = Car(race, "X", "x1", L - 65, "Xen")
    t = _drive(race, [lead, gone, quiet], [50, 50, 50], 0.0, 30)
    t = _drive(race, [lead], [50], t, 30)                               # B disconnected, X quiet
    race.estimate("X", "A", 1.0, t)                                     # X follows A's next car too
    race.rejoin("B", True)
    t = _drive(race, [lead], [50], t, 5)
    lead.box = True
    t = _drive(race, [lead], [None], t, 3)
    stop = _row(race, "A", t)["distance_m"]
    nxt, back = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 15, "Ben")
    t = _drive(race, [nxt, back], [40, 40], t, 2)
    nxt.box = back.box = True
    t = _drive(race, [nxt, back], [None, None], t, 3)
    nxt.box = False
    for _ in range(10):                                                 # B departs 10 s later
        t = _drive(race, [nxt, back], [40, None], t, 1)
        race.standings(t)
    assert _row(race, "X", t)["distance_m"] > stop, "the estimate runs past A's stint end"
    back.box = False
    t = _drive(race, [nxt, back], [40, 40], t, 5)
    rb = _row(race, "B", t)
    assert abs(rb["distance_m"] - (stop + 200)) < 25, f"B starts where A's old car stopped: {rb} {stop}"
    assert abs(rb["gap_s"] - 10.0) < 0.5, f"only the later departure is the deficit: {rb}"


def t_a_change_override_switches_the_team_now():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [old], [50], 0.0, 20)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new], [50, 40], t, 2)
    before = _row(race, "A", t)["distance_m"]
    assert race.override_change("A", "a2", t)
    t = _drive(race, [old, new], [50, 40], t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (before + 200)) < 25, (row, before)
    assert not race.override_change("A", "nobody", t), "only a connection of the team"
    assert row["pit_stops"] == 1 and row["lobby"] == 2, \
        f"an override to a car on a fresh lobby counter is a driver change: {row}"
    twin = Car(race, "A", "a3", L - 15, "Lea")
    twin.along = new.along + 3 * L                       # the same session's counter, three laps on
    t = _drive(race, [new, twin], [40, 40], t, 2)
    assert race.override_change("A", "a3", t)
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["pit_stops"] == 1 and row["lobby"] == 2, \
        f"an override to a car that continues the counter is no change: {row}"


def t_a_change_override_without_a_known_line_continues_from_the_distance():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [old], [50], 0.0, 20)
    new = Car(race, "A", "a2", L - 15, "Lea")
    new.along = -L / 2                                    # mid-lap, no crossing of its own yet
    t = _drive(race, [old, new], [50, 40], t, 2)
    before = _row(race, "A", t)["distance_m"]
    assert race.override_change("A", "a2", t), "the reference line's start stands in for its line"
    t = _drive(race, [old, new], [50, 40], t, 2)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (before + 80)) < 10, \
        f"the new car counts on from the team's distance: {row} {before}"


def t_a_release_in_the_same_lobby_drives_on_from_where_the_cars_are():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 20)
    race.red_flag(t, "keep")                                   # pressed by mistake
    t = _drive(race, [a, b], [50, 50], t, 4)
    race.release(t)
    t = _drive(race, [a, b], [50, 50], t, 4)
    for car, entry in ((a, "A"), (b, "B")):
        row = _row(race, entry, t)
        assert row["status"] == "racing" and abs(row["distance_m"] - (car.along + 15 - 15)) < 5, (row, car.along)
    assert abs(_row(race, "B", t)["gap_time_s"] - 2.0) < 0.2, \
        f"the lobby raced on, so no stoppage leaves the gaps: {_row(race, 'B', t)}"


def _mis_press_with_a_car_that_never_sent():
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "E"])
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 20)
    race.estimate("E", "B", 2.0, t)                            # E never sent: no car waits for it
    t = _drive(race, [a, b], [50, 50], t, 2)
    race.red_flag(t, "keep")                                   # pressed by mistake
    t = _drive(race, [a, b], [50, 50], t, 4)
    race.release(t)
    return race, (a, b), _drive(race, [a, b], [50, 50], t, 5)


def t_a_mis_pressed_red_flag_leaves_no_stoppage_behind_a_car_that_never_sent():
    race, (a, b), t = _mis_press_with_a_car_that_never_sent()
    assert abs(_row(race, "B", t)["gap_time_s"] - 2.0) < 0.2, \
        f"the lobby raced on, so no stoppage leaves the gaps: {_row(race, 'B', t)}"
    t = _drive(race, [a, b], [50, 50], t, 30)
    race.red_flag(t, "keep")
    flag = t
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 20)
    a.box = False
    t = _drive(race, [a, b], [50, None], t, 2)
    b.box = False
    t = _drive(race, [a, b], [50, 50], t, 1)
    race.release(t)
    assert len(race._pauses) == 1 and abs(race._pauses[0][0] - flag) < 0.2, \
        f"only the real red flag's stoppage counts: {race._pauses} from {flag}"
    t = _drive(race, [a, b], [50, 50], t, 5)
    assert abs(_row(race, "B", t)["gap_time_s"] - 2.0) < 0.3, _row(race, "B", t)


def t_a_stoppage_ends_when_its_last_restart_lobby_car_retires_or_the_race_finishes():
    for end in ("retire", "finish"):
        race = rd.Race(TRACE, formation=False)
        a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
        t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 20)
        race.red_flag(t, "keep")
        _new_lobby(c, L - 15)                                  # only C moved to a restart lobby
        t = _drive(race, [a, b, c], [50, 50, None], t, 4)
        race.release(t)                                        # A and B raced on
        if end == "retire":
            race.retire("C", True, t)
        else:
            race.finish(t)
        t = _drive(race, [a, b], [50, 50], t, 3)
        assert race._stopped is None and (end == "finish" or abs(_row(race, "B", t)["gap_time_s"] - 2.0) < 0.2), \
            f"after a {end} no stoppage stays open: {race._stopped} {_row(race, 'B', t)}"


def t_a_lap_count_finish_after_a_red_flag_restart_counts_the_whole_race():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, (L + 30) / 50)            # 1 lap and a bit
    frozen = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    _new_lobby(a, L / 2)                                        # the restart box sits mid-lap
    t = _drive(race, [a], [None], t, 3)
    a.box = False
    t = _drive(race, [a], [50], t, (3 * L - frozen) / 50 - 3)   # just short of 3 race laps
    assert race.standings(t)["state"] == "racing", race.standings(t)["entries"][0]
    t = _drive(race, [a], [50], t, 0.2 * L / 50)
    assert _row(race, "A", t)["finished"], "3 laps of race distance finish it, whatever the restart lobby counts"


def _keep_restart_final_lobby(mode, lap_count=3, quiet_car=False):
    """Endurance final lobby after a keep restart from one box 180 m before the line:
    A leaves the box first, B 2 s later, and Race Control then takes 150 m off B, so B
    trails by 230 m of race distance but only 80 m on the road; C leaves 8 s after B.
    B is faster, so it passes A on the road but not in race distance.
    `quiet_car`: the final lobby runs five laps before the red flag, and a fourth car
    E stops sending shortly before it and never joins the restart lobby."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode=mode)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 165), Car(race, "C", "c", L - 600)
    if quiet_car:
        race.set_stints(1, lap_count if mode == "laps" else None)
        e = Car(race, "E", "e", L - 300)
        t = _drive(race, [a, b, c, e], [50] * 4, 0.0, 5 * L / 50 - 10)
        t = _drive(race, [a, b, c], [50] * 3, t, 10)
    else:
        t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 40)
        race.set_stints(1, lap_count if mode == "laps" else None)
    race.red_flag(t, "keep")
    for car in (a, b, c):
        _new_lobby(car, L - 180)
    t = _drive(race, [a, b, c], [None] * 3, t, 3)
    a.box = False
    t = _drive(race, [a, b, c], [40, None, None], t, 2)
    b.box = False
    t = _drive(race, [a, b, c], [40, 40, None], t, 8)                  # C released by its larger gap
    c.box = False
    t = _drive(race, [a, b, c], [50, 50.8, 50], t, 3)
    race.release(t)
    race.correct("B", -150.0)
    return race, (a, b, c), t


def _flags(race, cars, t, seconds, speeds=(50, 50.8, 50)):
    """Drive on and record each car's (time, GT7 lap) when it first shows finished."""
    flags = {}
    for _ in range(int(seconds * HZ)):
        t = _drive(race, list(cars), list(speeds), t, 1.0 / HZ)
        for car in cars:
            if car.entry not in flags and _row(race, car.entry, t)["finished"]:
                flags[car.entry] = (t, car.lap())
    return flags, t


def t_after_a_keep_restart_the_first_car_past_the_lobby_count_starts_the_finish():
    race, cars, t = _keep_restart_final_lobby("laps")
    while race.standings(t)["state"] == "racing":
        t = _drive(race, list(cars), [50, 50.8, 50], t, 1.0 / HZ)
    assert _row(race, "B", t)["finished"] and not _row(race, "A", t)["finished"] \
        and _order(race, t)[0] == "A", \
        f"A, still running, stays ahead of B, whose correction puts it behind A: {race.standings(t)['entries']}"
    flags, t = _flags(race, cars, t, 1.6 * 3 * L / 50)
    assert {e: lap for e, (_, lap) in flags.items()} == {"A": 4, "B": 4, "C": 4}, \
        f"every car takes the flag on the lobby lap GT7 ends the race: {flags}"
    assert flags["B"][0] < flags["A"][0], f"B leads on the road, so it takes the flag first: {flags}"
    snap = race.standings(t)
    rows = snap["entries"]
    assert snap["state"] == "finished" and [r["entry"] for r in rows] == ["A", "B", "C"], \
        f"race laps, then who completed them first: {[(r['entry'], r['laps']) for r in rows]}"
    assert len({r["laps"] for r in rows}) == 1, [r["laps"] for r in rows]
    gaps = [r["gap_time_s"] for r in rows]
    assert gaps[0] == 0.0 and 0 < gaps[1] < gaps[2] < 30, f"gaps in tower order: {gaps}"


def t_after_a_keep_restart_the_lap_count_in_race_laps_falls_with_the_flag():
    """After the keep restart the race distance's lap lines no longer sit on the lobby's
    line; the count in race laps still meets the leader's laps at the flag."""
    race, (a, b, c), t = _keep_restart_final_lobby("laps")
    counts, over = set(), []
    while race.standings(t)["state"] == "racing":
        t = _drive(race, [a, b, c], [50, 50.8, 50], t, 1.0 / HZ)
        lap = race.standings(t)["lap"]
        counts.add(lap["count"])
        if lap["leader"] > lap["count"]:
            over.append(lap)
    assert len(counts) == 1 and not over, f"one count, never passed: {counts} {over[:2]}"
    t = _drive(race, [a, b, c], [50, 50.8, 50], t, 5)
    st = race.standings(t)
    assert st["lap"]["leader"] == st["lap"]["count"] == st["entries"][0]["laps"], \
        f"the header ends on the leader's race laps: {st['lap']} {st['entries'][0]['laps']}"


def t_after_a_keep_restart_a_timed_finish_ends_at_the_first_lead_lap_crossing():
    race, cars, t = _keep_restart_final_lobby("time")
    t = _drive(race, list(cars), [50, 50.8, 50], t, 100)
    race.final_lap(t)
    called = t
    flags, t = _flags(race, cars, t, 1.6 * L / 50)
    assert set(flags) == {"A", "B", "C"} and max(f[0] for f in flags.values()) - called < L / 50, \
        f"every car takes the flag within one lap of the call: {flags}"
    assert min(flags, key=lambda e: flags[e][0]) == "B", f"B crosses first on the lead lap: {flags}"
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "B", "C"] and len({r["laps"] for r in rows}) == 1, \
        [(r["entry"], r["laps"]) for r in rows]


def t_after_a_keep_restart_a_lapped_finisher_leaves_the_leaders_their_laps():
    race, cars, t = _keep_restart_final_lobby("laps")
    race.correct("C", -L)                                     # Race Control takes a lap off C
    flags, t = _flags(race, cars, t, 1.6 * 3 * L / 50)
    rows = race.standings(t)["entries"]
    assert set(flags) == {"A", "B", "C"} and [r["entry"] for r in rows] == ["A", "B", "C"], (flags, rows)
    assert rows[0]["laps"] == rows[1]["laps"] == rows[2]["laps"] + 1, \
        f"a lapped car's flag does not take a lap off the leaders: {[(r['entry'], r['laps']) for r in rows]}"
    assert rows[1]["lapped"] == 0 and 0 < rows[1]["gap_time_s"] < 5, rows[1]


def t_a_running_car_keeps_its_gap_and_lap_against_a_finished_car():
    """After a keep restart C and D left their box 100 m before A's, so their race
    distance reaches A's frozen finish distance 100 m before their own line."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    a, c, d = Car(race, "A", "a", L - 15), Car(race, "C", "c", L - 65), Car(race, "D", "d", L - 115)
    t = _drive(race, [a, c, d], [50, 50, 50], 0.0, 40)
    race.set_stints(1, None)
    race.red_flag(t, "keep")
    _new_lobby(a, L - 180)
    _new_lobby(c, L - 280)
    _new_lobby(d, L - 280)
    t = _drive(race, [a, c, d], [None] * 3, t, 3)
    a.box = False
    t = _drive(race, [a, c, d], [50, None, None], t, 3)
    c.box = False
    t = _drive(race, [a, c, d], [50, 50, None], t, 3)
    d.box = False
    t = _drive(race, [a, c, d], [50, 50, 50], t, 3)
    race.correct("D", -L)                                       # Race Control takes a lap off D
    t = _drive(race, [a, c, d], [50, 50, 50], t, 60)
    while not a.lap() == c.lap() == d.lap():
        t = _drive(race, [a, c, d], [50, 50, 50], t, 1.0 / HZ)
    race.final_lap(t)
    seen = []
    while not _row(race, "D", t)["finished"] and len(seen) < 3 * L / 50 * HZ:
        t = _drive(race, [a, c, d], [50, 50, 50], t, 1.0 / HZ)
        rc, rd_ = _row(race, "C", t), _row(race, "D", t)
        if _row(race, "A", t)["finished"]:
            seen.append((rc["finished"], rc["gap_time_s"], rc["interval_time_s"], rd_["lapped"]))
    running = [s for s in seen if not s[0]]
    assert running and all(g is not None and abs(g - 3.0) < 0.2 for _, g, _, _ in running), \
        f"a running car keeps its 3 s behind a finished one, never 0.0: {[s[1] for s in running]}"
    assert all(i is not None and abs(i - 3.0) < 0.2 for _, _, i, _ in running), \
        f"and its interval: {[s[2] for s in running]}"
    assert seen and all(s[3] == 1 for s in seen), \
        f"a lapped car stays lapped until and after its flag: {[s[3] for s in seen]}"


def t_a_quiet_car_does_not_hold_back_a_timed_finish_after_a_keep_restart():
    race, cars, t = _keep_restart_final_lobby("time", quiet_car=True)
    t = _drive(race, list(cars), [50, 50.8, 50], t, 100)
    race.final_lap(t)
    called = t
    flags, t = _flags(race, cars, t, 1.6 * L / 50)
    assert set(flags) == {"A", "B", "C"} and max(f[0] for f in flags.values()) - called < L / 50, \
        f"E's counter from before the red flag is no lead lap: {flags}"


def _final_lap_called_mid_lap(multi_lobby, keep):
    """A leads B by 40 s on the road and is 300 m into its lap when Final lap is
    called, so B, still on the lap behind on the road, crosses the line first."""
    race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby, finish_mode="time")
    if multi_lobby:
        race.set_stints(1, None)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 2015)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    if keep:
        race.red_flag(t, "keep")
        for car in (a, b):
            _new_lobby(car, L - 180)
        t = _drive(race, [a, b], [None, None], t, 3)
        a.box = False
        t = _drive(race, [a, b], [50, None], t, 40)          # B released by its 40 s gap
        b.box = False
        t = _drive(race, [a, b], [50, 50], t, 3)
        race.release(t)
    while not (a.lap() > b.lap() and a.along % L > 300):
        t = _drive(race, [a, b], [50, 50], t, 1.0 / HZ)
    race.final_lap(t)
    return race, (a, b), t


def t_final_lap_ends_the_race_at_the_leaders_next_crossing_not_a_trailing_cars():
    for multi_lobby in (False, True):
        for keep in (False, True):
            race, (a, b), t = _final_lap_called_mid_lap(multi_lobby, keep)
            called = t
            flags, t = _flags(race, [a, b], t, 2.5 * L / 50, speeds=(50, 50))
            case = f"multi_lobby={multi_lobby}, keep={keep}: {flags}"
            assert set(flags) == {"A", "B"} and flags["A"][0] < flags["B"][0], \
                f"the leader takes the flag first, B finishes at its first crossing after it ({case})"
            assert flags["A"][0] - called < L / 50, f"A finishes within a lap of the call ({case})"
            rows = race.standings(t)["entries"]
            assert [r["entry"] for r in rows] == ["A", "B"] and rows[0]["laps"] == rows[1]["laps"] \
                and rows[1]["lapped"] == 0 and abs(rows[1]["gap_time_s"] - 40) < 1.5, \
                f"B finishes on the leader's lap, 40 s down ({case}): {rows[:2]}"


def _keep_restart_boxes_apart(freeze_s):
    """A, B and C run 2 s apart. After the keep restart C's box sits 150 m further up
    the pit lane, so released at its 4 s gap it runs 1 s behind A on the road and
    passes B there, while race distance still has it 4 s down. The red flag falls
    `freeze_s` into the race."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    race.set_stints(1, None)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, [a, b, c], [50] * 3, 0.0, freeze_s)
    race.red_flag(t, "keep")
    for car, box in ((a, L - 400), (b, L - 400), (c, L - 250)):
        _new_lobby(car, box)
    t = _drive(race, [a, b, c], [None] * 3, t, 3)
    a.box = False
    t = _drive(race, [a, b, c], [50, None, None], t, 2)
    b.box = False
    t = _drive(race, [a, b, c], [50, 50, None], t, 2)
    c.box = False
    t = _drive(race, [a, b, c], [50] * 3, t, 3)
    race.release(t)
    t = _drive(race, [a, b, c], [50] * 3, t, 60)
    race.final_lap(t)
    return race, (a, b, c), t


def t_after_a_keep_restart_the_final_lobby_classifies_by_the_crossings():
    # Frozen at 57.1 s, A's race laps end 100 m past the lobby's line and C's 50 m before it.
    for freeze_s in (40, 57.1):
        race, (a, b, c), t = _keep_restart_boxes_apart(freeze_s)
        while not _row(race, "C", t)["finished"]:
            t = _drive(race, [a, b, c], [50] * 3, t, 1.0 / HZ)
        assert not _row(race, "B", t)["finished"] and _order(race, t) == ["A", "C", "B"], \
            f"B, still running, stays behind C, which finished ahead of it on the road: {race.standings(t)}"
        flags, t = _flags(race, [a, b, c], t, 1.6 * L / 50, speeds=(50, 50, 50))
        rows = race.standings(t)["entries"]
        case = f"freeze_s={freeze_s}: {[(r['entry'], r['laps'], r['lapped'], r['gap_time_s']) for r in rows]}"
        assert set(flags) == {"A", "B", "C"} and [r["entry"] for r in rows] == ["A", "C", "B"], \
            f"the finish follows the crossings, not race distance ({case})"
        assert len({r["laps"] for r in rows}) == 1 and not any(r["lapped"] for r in rows), \
            f"cars that finish on the leader's lobby lap keep its race laps ({case})"
        assert abs(rows[1]["gap_time_s"] - 1.0) < 0.15 and abs(rows[2]["gap_time_s"] - 2.0) < 0.15 \
            and abs(rows[2]["interval_time_s"] - 1.0) < 0.15, \
            f"finish gaps are the crossing times after the leader's flag ({case})"


def t_after_a_keep_restart_a_running_lead_lap_car_stays_ahead_of_a_lapped_finisher():
    """R runs 30 s behind A on A's lap; D, a lap down on the road, crosses 10 s after A's
    flag. Frozen at 60 s, R's race lap line lies past the lobby's, so until R crosses
    it shows the laps D finished with."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
    race.set_stints(1, None)
    a, r, d = Car(race, "A", "a", L - 15), Car(race, "R", "r", L - 115), Car(race, "D", "d", L - 215)
    t = _drive(race, [a, r, d], [50] * 3, 0.0, 60)
    race.red_flag(t, "keep")
    for car in (a, r, d):
        _new_lobby(car, L - 400)
    t = _drive(race, [a, r, d], [None] * 3, t, 3)
    a.box = False
    t = _drive(race, [a, r, d], [50, None, None], t, 30)
    r.box = False
    t = _drive(race, [a, r, d], [50, 50, None], t, 2)
    d.box = False
    t = _drive(race, [a, r, d], [50] * 3, t, 3)
    race.release(t)
    while a.along - d.along < L + 500:
        t = _drive(race, [a, r, d], [50, 50, 30], t, 1.0 / HZ)
    t = _drive(race, [a, r, d], [50] * 3, t, 30)
    race.final_lap(t)
    wrong = []
    while race.standings(t)["state"] != "finished" and len(wrong) < 5:
        t = _drive(race, [a, r, d], [50] * 3, t, 1.0 / HZ)
        order = _order(race, t)
        if order.index("D") < order.index("R"):
            wrong.append((round(t, 1), [(x["entry"], x["laps"], x["finished"]) for x in race.standings(t)["entries"]]))
    assert not wrong, f"the lapped finisher D never passes R, which runs on the leader's lap: {wrong}"
    assert _order(race, t) == ["A", "R", "D"] and _row(race, "D", t)["lapped"] == 1, race.standings(t)["entries"]


def t_after_a_keep_restart_a_correction_short_of_a_lap_counts_as_time_only():
    for metres in (-0.4 * L, -0.55 * L, -0.6 * L):
        race, (a, b, c), t = _keep_restart_boxes_apart(40)
        race.correct("C", metres)
        t = _drive(race, [a, b, c], [50] * 3, t, 1)
        flags, t = _flags(race, [a, b, c], t, 2 * L / 50, speeds=(50, 50, 50))
        rc = _row(race, "C", t)
        assert set(flags) == {"A", "B", "C"} and rc["lapped"] == 0 and rc["laps"] == _row(race, "A", t)["laps"] \
            and abs(rc["gap_time_s"] - (1.0 - metres / 50)) < 0.3, \
            f"{metres:.0f} m after the restart cost C time, not a lap: {race.standings(t)['entries']}"


def t_after_a_keep_restart_a_car_counting_on_from_an_override_keeps_one_rule_for_the_finish():
    """An override after the keep restart starts B from its distance at that moment, so
    its race no longer matches the road; the finish then compares every car by race
    distance, as before a keep restart."""
    race, (a, b, c), t = _keep_restart_boxes_apart(40)
    assert race.override_change("B", "b", t)
    flags, t = _flags(race, [a, b, c], t, 1.6 * L / 50, speeds=(50, 50, 50))
    rows = race.standings(t)["entries"]
    assert set(flags) == {"A", "B", "C"} and [r["entry"] for r in rows] == ["A", "B", "C"] \
        and abs(rows[1]["gap_time_s"] - 2.0) < 0.15 and abs(rows[2]["gap_time_s"] - 4.0) < 0.15, \
        f"one rule for every car, race distance: {[(r['entry'], r['gap_time_s']) for r in rows]}"


def t_after_a_keep_restart_an_undone_dnf_or_an_override_during_the_finish_keeps_the_road_rule():
    for action in ("undo_dnf", "undo_dnf_before_the_call", "override"):
        race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="time")
        race.set_stints(1, None)
        cars = [Car(race, e, e.lower(), L - 15 - 100 * i) for i, e in enumerate("ABCD")]
        t = _drive(race, cars, [50] * 4, 0.0, 40)
        race.red_flag(t, "keep")
        for car, box in zip(cars, (L - 400, L - 400, L - 250, L - 400), strict=True):
            _new_lobby(car, box)
        t = _drive(race, cars, [None] * 4, t, 3)
        for k in range(4):
            cars[k].box = False
            t = _drive(race, cars, [50 if i <= k else None for i in range(4)], t, 2)
        race.release(t)
        t = _drive(race, cars, [50] * 4, t, 50)
        race.retire("D", True, t)
        if action == "undo_dnf_before_the_call":
            t = _drive(race, cars, [50] * 4, t, 2)
            race.retire("D", False, t)
            t = _drive(race, cars, [50] * 4, t, 2)
        race.final_lap(t)
        while not _row(race, "C", t)["finished"]:
            t = _drive(race, cars, [50] * 4, t, 1.0 / HZ)
        if action == "undo_dnf":
            race.retire("D", False, t)
        elif action == "override":
            assert race.override_change("B", "b", t)
        while race.standings(t)["state"] != "finished" and t < 400:
            t = _drive(race, cars, [50] * 4, t, 1.0 / HZ)
            rows = race.standings(t)["entries"]
            assert [r["entry"] for r in rows][:3] == ["A", "C", "B"] \
                and abs(_row(race, "C", t)["gap_time_s"] - 1.0) < 0.15, \
                f"{action} leaves the road rule of the finish alone: {[(r['entry'], r['gap_time_s']) for r in rows]}"


def t_after_a_keep_restart_a_whole_lap_correction_never_moves_a_running_car_ahead():
    race, (a, b, c), t = _keep_restart_boxes_apart(40)
    for entry in "ABC":
        race.correct(entry, L)                                # every car a lap up
    while not _row(race, "C", t)["finished"]:
        t = _drive(race, [a, b, c], [50] * 3, t, 1.0 / HZ)
    assert not _row(race, "B", t)["finished"] and _order(race, t) == ["A", "C", "B"], \
        f"B, still running, stays behind C, which finished ahead of it on the road: {race.standings(t)['entries']}"


def t_an_endurance_winner_stays_first_when_its_race_lap_ends_past_the_line():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_stints(1, 2)
    x, y = Car(race, "X", "x", L - 25), Car(race, "Y", "y", L - 15)
    t = _drive(race, [x, y], [50, 50], 0.0, 5)
    race.correct("X", -5.0)                                   # X's race lap ends 5 m past the line
    race.correct("Y", 5.0)                                    # Y's 5 m before it
    flags, t = _flags(race, [x, y], t, 2 * L / 50 + 10, speeds=(51, 50))
    rows = race.standings(t)["entries"]
    assert set(flags) == {"X", "Y"} and flags["X"][0] < flags["Y"][0], flags
    assert [r["entry"] for r in rows] == ["X", "Y"] and rows[1]["laps"] <= rows[0]["laps"], \
        f"X passed Y and took the flag first: {[(r['entry'], r['laps']) for r in rows]}"


def t_a_car_sent_round_again_shows_the_winners_laps_and_its_gap_at_that_lap():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60), Car(race, "C", "c", L - 800)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 2)
    race.correct("B", 200.0)                                  # Race Control puts B ahead
    t = _drive(race, [a, b, c], [50, 50, 50], t, (2 * L + 60) / 50)
    t = _drive(race, [a, b, c], [50, 50, 50], t, L / 50 + 2)  # A goes round again
    ra, rb, rc = (_row(race, e, t) for e in "ABC")
    assert ra["finished"] and ra["laps"] == rb["laps"], f"no more laps than the winner: {ra} {rb}"
    assert ra["gap_time_s"] is not None and 0 < ra["gap_time_s"] < rc["gap_time_s"], \
        f"A's gap is measured where it completed the winner's laps: {ra['gap_time_s']} {rc['gap_time_s']}"


def t_lap_times_fuel_and_the_fastest_race_lap():
    race = rd.Race(TRACE, formation=True)
    a, b = Car(race, "A", "a", L - 15, "Lena"), Car(race, "B", "b", L - 60, "Marco")
    t = _drive(race, [a, b], [50, 50], 0.0, 1.5 * L / 50)          # formation lap, half of race lap 1
    assert _row(race, "A", t)["last_lap_ms"] is None, "the formation lap is no race lap"
    t = _drive(race, [a, b], [50, 50], t, 0.5 * L / 50 + 2)
    t = _drive(race, [a, b], [50, 60], t, L / 50 + 1)                # B laps faster
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert abs(ra["last_lap_ms"] - L / 50 * 1000) < 150, ra
    assert abs(rb["last_lap_ms"] - L / 60 * 1000) < 150 or rb["last_lap_ms"] is None, rb
    t = _drive(race, [a, b], [50, 60], t, L / 50 + 1)
    fl = race.standings(t)["fastest"]
    assert fl["entry"] == "B" and fl["driver"] == "Marco" and abs(fl["ms"] - L / 60 * 1000) < 150, fl
    ra = _row(race, "A", t)
    assert ra["fuel_l"] == 50.0 and ra["stint_laps"] == ra["laps"] == 3, ra


def t_every_timed_lap_is_handed_out_once_with_its_line_time():
    race = rd.Race(TRACE, formation=True)
    a = Car(race, "A", "a", L - 15, "Lena")
    t = _drive(race, [a], [50], 0.0, 1.5 * L / 50)
    assert race.take_laps() == [], "the formation lap is no race lap"
    t = _drive(race, [a], [50], t, 0.5 * L / 50 + 2)
    t = _drive(race, [a], [55], t, L / 55 + 4)
    laps = race.take_laps()
    assert [(x["entry"], x["driver"], x["lap"]) for x in laps] == [("A", "Lena", 1), ("A", "Lena", 2)], laps
    assert all(x["t"] < t for x in laps) and abs(laps[0]["ms"] - L / 50 * 1000) < 150, laps
    assert abs(laps[1]["t"] - laps[0]["t"] - laps[1]["ms"] / 1000) < 0.2, f"one lap apart: {laps}"
    assert race.take_laps() == [], "each lap is handed out once"


def t_each_timed_lap_carries_its_validity_from_gt7s_best_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, times, _seen = _laps(race, a, [50, 56, 49, 53], t, red={2})
    t = _drive(race, [a], [50], t, rd.LAP_TIME_WAIT_S + 3)
    laps = race.take_laps(t)
    assert [x["ms"] for x in laps] == times, (laps, times)
    assert [x.get("valid") for x in laps] == [True, False, None, True], \
        f"GT7's best lap took laps 1 and 4, kept its best through the faster red lap 2, lap 3 was slower: {laps}"


def t_a_red_first_lap_is_marked_invalid():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, _times, _seen = _laps(race, a, [56], t, red={1})
    t = _drive(race, [a], [50], t, rd.LAP_TIME_WAIT_S + 3)
    assert [x.get("valid") for x in race.take_laps(t)] == [False], "GT7 has no best lap after a red first lap"


def t_a_timed_lap_waits_for_its_verdict_on_the_senders_own_samples():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    a.best_late = 10 ** 6                                   # GT7 never confirms the best lap
    t = _drive(race, [a], [50], t, L / 50 + 1)
    assert race.take_laps(t) == [], "a lap waits while GT7 may still take it as best lap"
    assert race.take_laps(t + 9) == [], "a quiet sender has not closed the lap's window on its own samples"
    t = _drive(race, [a], [50], t + 9, 0.5)
    laps = race.take_laps(t)
    assert [x.get("valid") for x in laps] == [False], f"the late sample still gives the verdict: {laps}"
    assert race.take_laps() == [], "each lap is handed out once"


def t_a_slower_lap_leaves_as_soon_as_its_window_closed():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, _times, _seen = _laps(race, a, [50, 45], t)
    assert [x.get("valid") for x in race.take_laps(t)] == [True], "the first lap is GT7's best, the second waits"
    line = t - 1
    t = _drive(race, [a], [45], t, rd.LAP_TIME_WAIT_S + 1)
    laps = race.take_laps(t)
    assert t - line < rd.LAP_HOLD_MAX_S and len(laps) == 1 and "valid" not in laps[0], \
        f"the slower lap's window closed on the car's samples, no need to wait for the bound: {laps}"


def t_a_held_lap_is_released_after_the_hard_bound():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    a.best_late = 10 ** 6
    t = _drive(race, [a], [50], t, L / 50 + 1)
    line = t - 1
    assert race.take_laps(line + rd.LAP_HOLD_MAX_S - 0.5) == [], "held below the bound"
    laps = race.take_laps(line + rd.LAP_HOLD_MAX_S + 0.5)
    assert len(laps) == 1 and "valid" not in laps[0], f"a sender that never comes back loses only the verdict: {laps}"
    assert set(laps[0]) == {"entry", "driver", "ms", "lap", "t"}, laps[0]


def t_a_lap_time_that_disagrees_with_the_relays_clock_is_ignored():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, L / 50 - 2)            # just before the end of race lap 1
    a.forge = 1000                                            # GT7 reports that lap as 1 s
    t = _drive(race, [a], [50], t, 5)
    assert a.last_ms == 1000, "the forged time reached the race"
    assert race.standings(t)["fastest"] is None, race.standings(t)["fastest"]


def t_a_lap_faster_than_the_line_allows_never_counts():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15, "Mallory")
    t = _drive(race, [a], [50], 0.0, 1.0)
    for _ in range(int(L / 30) + 2):            # a whole lap at 300 m/s, inside the step check
        a.along += 30
        t = round(t + 0.1, 3)
        a.send(t)
    t = _drive(race, [a], [50], t, 2)
    assert race.standings(t)["fastest"] is None, race.standings(t)["fastest"]
    before = _row(race, "A", t)["distance_m"]
    a.send(t)                                   # the same timestamp again
    a.along += 10
    a.send(t)
    assert _row(race, "A", t)["distance_m"] == before, "a sample without new time never moves a car"


def _laps(race, car, speeds, t, red=()):
    """Drive `car` one lap per speed, each lap's line inside its drive; GT7 marks the laps
    numbered in `red` invalid. Returns the time, each lap's GT7 time and the fastest lap
    after each lap."""
    times, seen = [], []
    for i, v in enumerate(speeds, start=1):
        car.red = i in red
        t = _drive(race, [car], [v], t, L / v + 1)        # GT7's time and best lap arrive after the line
        times.append(car.last_ms)
        seen.append(race.standings(t)["fastest"])
    return t, times, seen


def _start(race, car):
    """The car on lap 1 just past the line, counted."""
    return _drive(race, [car], [50], 0.0, 0.5)


def _ms(seen):
    return [None if f is None else f["ms"] for f in seen]


def t_an_invalid_time_trial_lap_never_becomes_the_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, times, seen = _laps(race, a, [50, 44, 49.5, 51, 53], t, red={3, 4})
    assert times[3] < times[0], times
    assert _ms(seen) == [times[0]] * 4 + [times[4]], \
        f"GT7 kept its best through the faster red lap, the next valid faster lap counts: {times} {seen}"
    assert _row(race, "A", t)["last_lap_ms"] == times[4], "the last lap shows GT7's time"


def t_a_red_first_race_lap_never_becomes_the_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "H", "B": "G"})
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, times, seen = _laps(race, a, [56, 50], t, red={1})
    assert times[0] < times[1], times
    assert _ms(seen) == [None, times[1]], f"GT7 never takes lap 1 as best lap: {times} {seen}"
    assert race.fastest_by_class["H"] == seen[1], race.fastest_by_class


def t_a_race_of_red_laps_has_no_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _start(race, a)
    t, times, seen = _laps(race, a, [45, 50, 40], t, red={1, 2, 3})
    assert _ms(seen) == [None, None, None], f"no lap GT7 rejected counts: {seen}"
    assert _row(race, "A", t)["last_lap_ms"] == times[2], "the in-lap still shows as last lap"
    assert race.fastest_by_class == {}, race.fastest_by_class


def t_a_cut_lap_gt7_keeps_valid_counts_also_when_its_best_lap_follows_late():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    a.best_late = 3                                       # GT7's best lap three samples after its lap time
    t = _start(race, a)
    t, times, seen = _laps(race, a, [44, 50, 49.5, 51, 53], t, red={1})
    assert _ms(seen) == [None, times[1], times[1], times[3], times[4]], \
        f"each new GT7 best is the fastest lap: {times} {seen}"


def t_a_best_lap_that_never_arrives_in_time_sets_no_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    a.best_late = int((rd.LAP_TIME_WAIT_S + 1) * HZ)
    t = _start(race, a)
    t = _drive(race, [a], [50], t, L / 50 + rd.LAP_TIME_WAIT_S + 2)
    assert a.best_ms > 0, "GT7's best lap arrived"
    assert race.standings(t)["fastest"] is None, "a best lap later than GT7's lap time window is no proof"


def _two_cars_with_laps(classes=None):
    """A sets the faster laps, B the slower ones; both GT7 best laps count."""
    race = rd.Race(TRACE, formation=False)
    if classes:
        race.set_classes(classes)
    a, b = Car(race, "A", "a", L - 15, "Lena"), Car(race, "B", "b", L - 60, "Marco")
    t = _drive(race, [a, b], [50, 50], 0.0, 1.5)
    t = _drive(race, [a, b], [55, 50], t, 2 * L / 50 + 2)
    return race, a, b, t


def t_voiding_the_fastest_lap_brings_back_the_next_counted_one():
    race, a, b, t = _two_cars_with_laps()
    first, best = race.fastest["ms"], a.best_ms
    race.void_fastest()
    assert race.fastest is not None, "a void brings back another counted lap"
    assert race.fastest["entry"] == "A" and race.fastest["ms"] > best, \
        f"A's earlier counted lap moves up when its best is voided: {best} {race.fastest}"
    race.void_fastest()
    assert first == best and race.fastest == {"entry": "B", "driver": "Marco", "ms": b.best_ms}, \
        f"then B's counted best lap: {race.fastest}"


def t_each_entry_best_lap_is_its_fastest_counted_lap_and_follows_a_void():
    race, a, b, t = _two_cars_with_laps()
    best = race.best_laps()
    assert best == {"A": race.fastest["ms"], "B": b.best_ms}, best
    race.void_fastest()
    assert race.best_laps()["A"] == race.fastest["ms"] > best["A"], \
        f"a voided lap is no entry's best lap any more: {race.best_laps()}"
    race._entries["B"].counted = [{"entry": "B", "driver": "Marco", "ms": ms} for ms in (61000, 60000, 60500)]
    assert race.best_laps()["B"] == 60000, "the fastest counted lap, not the latest"


def t_voiding_a_class_fastest_lap_brings_back_the_next_one_of_that_class():
    race, a, b, t = _two_cars_with_laps({"A": "H", "B": "H"})
    assert race.fastest_by_class["H"]["entry"] == "A", race.fastest_by_class
    race.void_fastest("H")
    race.void_fastest("H")
    assert race.fastest_by_class.get("H") == {"entry": "B", "driver": "Marco", "ms": b.best_ms}, \
        f"B's counted best lap moves up in the class: {race.fastest_by_class}"
    assert race.fastest["entry"] == "A", "a class void leaves the overall lap"


def t_after_a_void_a_lap_slower_than_its_own_gt7_best_still_never_counts():
    race, a, b, t = _two_cars_with_laps()
    voided = race.fastest["ms"]
    race.void_fastest()
    race.void_fastest()
    assert race.fastest is not None, "B's counted lap moved up"
    _drive(race, [a, b], [52, 50], t, L / 52 + 2)
    assert voided < a.last_ms < b.best_ms, f"A's lap beats B's but not A's own GT7 best: {a.last_ms} {b.best_ms}"
    assert race.fastest["entry"] == "B", \
        f"GT7 kept A's voided lap as best, so A's slower lap is not known valid: {race.fastest} {a.last_ms}"


def t_a_sample_without_gt7_best_lap_sets_no_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    a.no_best = True
    t = _start(race, a)
    t = _drive(race, [a], [50], t, L / 50 + 2)
    assert _row(race, "A", t)["last_lap_ms"] is not None, "the lap time still shows"
    assert race.standings(t)["fastest"] is None, "without GT7's best lap no lap is known valid"


def t_a_lap_with_a_red_flag_or_a_restart_never_sets_the_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 10)
    race.red_flag(t, "keep")
    t = _drive(race, [a], [50], t, 5)
    race.release(t)
    t = _drive(race, [a], [50], t, L / 50)                  # completes the interrupted lap
    assert race.standings(t)["fastest"] is None, "the lap with the red flag in it waits"


def t_a_race_built_mid_race_counts_the_cars_from_their_own_laps():
    race = rd.Race(TRACE, formation=False)                  # a relay restart late in lap 5
    a, b = Car(race, "A", "a", 5 * L - 60), Car(race, "B", "b", 5 * L - 120)
    t = _drive(race, [a, b], [50, 50], 0.0, 4)              # both cross into lap 6
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert race.standings(t)["state"] == "racing", race.standings(t)
    assert ra["laps"] == 4 and abs(ra["distance_m"] - a.along) < 10, "the same distance as a race counted from the start"
    assert rb["laps"] == 4 and ra["distance_m"] > rb["distance_m"], (ra, rb)
    c = Car(race, "C", "c", 9 * L + 10)                       # a later sender still meets the bound
    t = _drive(race, [a, b, c], [50, 50, 50], t, 2)
    assert _row(race, "C", t)["distance_m"] is None, "a late sender cannot claim more laps than the field"


def t_one_sender_cannot_lift_the_start_bound_of_a_fresh_race():
    race = rd.Race(TRACE, formation=False)
    liar = Car(race, "A", "a", 40 * L - 60)                   # alone, claiming lap 40
    t = _drive(race, [liar], [50], 0.0, 4)
    assert _row(race, "A", t)["distance_m"] is None, "a lone sender past the start lap waits for a second car"
    twin = Car(race, "A", "a2", 40 * L - 30)                  # a second connection of the same entry
    t = _drive(race, [liar, twin], [50, 50], t, 2)
    assert _row(race, "A", t)["distance_m"] is None, "an entry's own connections never vouch for it"
    b, c = Car(race, "B", "b", L - 15), Car(race, "C", "c", L - 40)
    t = _drive(race, [liar, twin, b, c], [50, 50, 50, 50], t, 4)
    assert _row(race, "A", t)["distance_m"] is None, "the field's lap bounds the claim"
    assert _row(race, "B", t)["distance_m"] is not None, "the honest cars start"


def t_one_other_entry_cannot_vouch_alone_when_more_are_known():
    race = rd.Race(TRACE, formation=False)
    cars = [Car(race, "B", "b", 100), Car(race, "C", "c", 60),       # still on the grid
            Car(race, "A", "a", 40 * L - 60), Car(race, "D", "d", 40 * L - 30)]
    t = _drive(race, cars, [50] * 4, 0.0, 4)
    assert _row(race, "A", t)["distance_m"] is None and _row(race, "D", t)["distance_m"] is None, \
        "two entries out of four do not set the field's lap"


def t_lapped_car_keeps_an_exact_time_to_the_leader():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 6)
    t = _drive(race, [a, b], [60, 30], 0.0, L / 30 * 1.2)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert rb["lapped"] == 1 and rb["gap_s"] is None, rb
    expected = (ra["distance_m"] - rb["distance_m"]) / 60
    assert expected > L / 60, expected
    assert abs(rb["gap_time_s"] - expected) < 0.5, (rb["gap_time_s"], expected)
    assert rb["interval_time_s"] == rb["gap_time_s"], rb


def t_leader_has_zero_gap_time_and_no_interval():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 3)
    row = _row(race, "A", t)
    assert row["gap_time_s"] == 0.0 and row["interval_time_s"] is None, row


def t_quiet_car_reports_its_silence_and_box():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 3)
    b.box = True
    t = _drive(race, [a, b], [30, None], t, 6)
    t = _drive(race, [a], [30], t, rd.NO_DATA_S + 1)
    row = _row(race, "B", t)
    assert row["status"] == "no_data" and row["quiet_s"] >= 6.0, row
    assert row["in_box"] is True and row["gap_time_s"] is None, row
    assert _row(race, "A", t)["quiet_s"] < 1.0


def t_standings_report_each_teams_lobby_and_its_running_change():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 3 * L / 50)
    st = race.standings(t)
    assert st["lobby"] == 1 and not any(r["changing"] for r in st["entries"]), st["entries"]
    nxt = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [a, b, nxt], [50, 50, 40], t, 2)
    assert _row(race, "A", t)["changing"] and not _row(race, "B", t)["changing"], \
        "A's next car sends from a fresh lobby: A's change runs"
    a.box = True
    t = _drive(race, [a, b, nxt], [None, 50, 40], t, 3)
    nxt.box = True
    t = _drive(race, [a, b, nxt], [None, 50, None], t, 3)
    nxt.box = False
    t = _drive(race, [b, nxt], [50, 40], t, 6)
    st = race.standings(t)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert st["lobby"] == 2 and ra["lobby"] == 2 and not ra["changing"], ra
    assert rb["lobby"] == 1 and rb["changing"], f"the field changed into a lobby B has not: {rb}"
    single = rd.Race(TRACE, formation=False)
    c = Car(single, "C", "c", L - 15)
    t = _drive(single, [c], [50], 0.0, 2)
    assert single.standings(t)["lobby"] == 1 and not _row(single, "C", t)["changing"]


def t_rows_mark_entries_waiting_for_their_restart():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    assert not _row(race, "A", t)["waiting"], "a racing car waits for nothing"
    race.red_flag(t, "keep")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    race.release(t)
    assert race.standings(t)["red_flag"] is None
    assert _row(race, "A", t)["waiting"] and _row(race, "B", t)["waiting"], \
        "after the release the cars in the restart lobby still wait for their restart"
    a.box = False
    t = _drive(race, [a, b], [40, None], t, 5)
    assert not _row(race, "A", t)["waiting"], "A restarted"
    assert _row(race, "B", t)["waiting"], "B still stands in the box"


def _staggered_keep_restart():
    """A leads B by 2 s, C runs more than a lap down. After a minute's red flag Race
    Control releases the restart lobby by the gaps: A, B 2 s later, C 3 s after A."""
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, [a, b, c], [50, 50, 20], 0.0, 140)
    before = {e: _row(race, e, t) for e in "ABC"}
    assert before["C"]["lapped"] == 1 and abs(before["B"]["gap_time_s"] - 2.0) < 0.1, before
    race.red_flag(t, "keep")
    for car in (a, b, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, c], [None] * 3, t, 60)
    a.box = False
    t = _drive(race, [a, b, c], [50, None, None], t, 2)
    b.box = False
    t = _drive(race, [a, b, c], [50, 50, None], t, 1)
    c.box = False
    t = _drive(race, [a, b, c], [50, 50, 50], t, 0.5)
    race.release(t)
    return race, (a, b, c), t, before


def t_a_keep_restart_released_by_the_gaps_counts_each_gap_once():
    race, cars, t, before = _staggered_keep_restart()
    lead = before["A"]["distance_m"]
    for _ in range(100):
        rb, rc = _row(race, "B", t), _row(race, "C", t)
        assert abs(rb["gap_time_s"] - 2.0) < 0.3 and abs(rb["gap_s"] - 2.0) < 0.3, \
            f"B left 2 s after A from A's distance: its gap is the stagger, once: {rb}"
        assert rc["lapped"] == 1 and abs(rc["gap_time_s"] - (L / 50 + 3.0)) < 0.5, \
            f"C keeps its lap down and reads A's lap plus its 3 s, without the stoppage: {rc}"
        t = _drive(race, list(cars), [50, 50, 50], t, 0.5)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert abs(ra["distance_m"] - rb["distance_m"] - 100) < 15, \
        f"B resumed from A's frozen distance {lead}, 2 s later: {ra['distance_m']} {rb['distance_m']}"
    assert _row(race, "C", t)["laps"] == _row(race, "A", t)["laps"] - 1, "C keeps its whole lap behind"
    race.finish(t)
    rc = _row(race, "C", t)
    assert rc["finished"] and abs(rc["gap_time_s"] - (L / 50 + 3.0)) < 0.5, f"C's final gap: {rc}"


def _pit_lane_restart(mode="keep", lead_speed=50, seconds=200, on_step=None):
    """As `_staggered_keep_restart`, but every car leaves the restart box down a 150 m
    pit lane at 15 m/s; A and B then run at `lead_speed`. `on_step(race, cars, step, t)`
    runs after each tick from the last release on; returns its results."""
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t = _drive(race, list(cars), [50, 50, 20], 0.0, 140)
    race.red_flag(t, mode)
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 60)
    out, seen = {}, []
    for step in range(int(seconds * HZ)):
        for car, at in zip(cars, (0, 20, 30), strict=True):
            if car.entry not in out and step >= at:
                car.box, out[car.entry] = False, car.along
        speeds = [None if car.box else 15 if car.along - out[car.entry] < 150 else v
                  for car, v in zip(cars, (lead_speed, lead_speed, 50), strict=True)]
        t = _drive(race, list(cars), speeds, t, 1.0 / HZ)
        if step >= 30 and on_step is not None:
            seen.append(on_step(race, cars, step, t))
    return race, [x for x in seen if x is not None]


def _plain_gap(race, ahead, entry, now):
    """`entry`'s time behind `ahead` from `ahead`'s pass of the same distance."""
    a, e = race._entries[ahead], race._entries[entry]
    reached = race._time_at(a, e.distance + e.adjust - a.adjust)
    return race._racing(race._cars[e.active].t) - race._racing(reached)


def t_a_lapped_car_released_at_its_gap_keeps_it_through_the_pit_lane():
    def sample(race, cars, step, t):
        if step % 5 == 0:
            rb, rc = _row(race, "B", t), _row(race, "C", t)
            return rb["gap_time_s"], rc["gap_time_s"], rc["interval_time_s"], rc["lapped"]
        return None
    _, seen = _pit_lane_restart(on_step=sample)
    assert all(abs(g - 2.0) < 0.3 for g, _, _, _ in seen), f"B's gap: {sorted({s[0] for s in seen})}"
    assert all(lap == 1 and abs(g - (L / 50 + 3.0)) < 0.5 for _, g, _, lap in seen), \
        f"C reads A's lap plus its 3 s from the box exit on: {sorted({s[1] for s in seen})}"
    assert all(abs(i - (L / 50 + 1.0)) < 0.5 for _, _, i, _ in seen), \
        f"and B's lap plus 1 s behind B: {sorted({s[2] for s in seen})}"


def t_a_correction_after_a_keep_restart_moves_the_gaps_once():
    def sample(race, cars, step, t):
        if step == 40:
            race.correct("A", 100.0)                      # 2 s at 50 m/s
        if step > 40 and step % 5 == 0:
            return _row(race, "B", t)["gap_time_s"], _row(race, "C", t)["gap_time_s"]
        return None
    _, seen = _pit_lane_restart(on_step=sample)
    assert all(abs(b - 4.0) < 0.3 for b, _ in seen), f"B's 2 s plus A's 100 m: {sorted({s[0] for s in seen})}"
    assert all(abs(c - (L / 50 + 5.0)) < 0.5 for _, c in seen), \
        f"C's lap and 3 s plus A's 100 m, counted once: {sorted({s[1] for s in seen})}"


def t_a_neutralised_restart_keeps_the_lapped_gap_through_the_pit_lane():
    def sample(race, cars, step, t):
        if step % 5 == 0:
            return _row(race, "C", t)["gap_time_s"]
        return None
    _, seen = _pit_lane_restart(mode="neutralise", on_step=sample)
    assert max(seen) - min(seen) < 0.5, f"C's gap holds from its box exit on: {min(seen)} to {max(seen)}"


def t_a_lapped_car_hands_back_to_the_plain_gap_a_lap_past_the_leaders_restart():
    """A and B run 55 m/s after the restart: past the window the gap is the plain one."""
    def sample(race, cars, step, t):
        a, c = race._entries["A"], race._entries["C"]
        past = c.distance + c.adjust - (a.resumed[2] + a.adjust) - L
        if past > 0:
            return past, _row(race, "C", t)["gap_time_s"], _plain_gap(race, "A", "C", t)
        return None
    _, seen = _pit_lane_restart(lead_speed=55, seconds=260, on_step=sample)
    assert seen and all(abs(g - plain) < 0.05 for _, g, plain in seen), \
        f"a lap past A's restart point C reads its plain gap: {seen[:3]}"


def t_a_second_red_flag_resets_the_restart_reference():
    """After the first restart a second red flag sends only C to a restart lobby; A
    and B race on. C's restart point and A's then come from different red flags."""
    def sample(race, cars, step, t):
        a, b, c = cars
        if step == 60:
            race.red_flag(t, "keep", crash="new")
            _new_lobby(c, L - 15)
        if step == 70:
            race.release(t)
        if step == 90:
            c.box = False
        if step >= 120 and step % 5 == 0 and race._entries["C"].resumed[0] == 2:
            return _row(race, "C", t)["gap_time_s"], _plain_gap(race, "A", "C", t)
        return None
    _, seen = _pit_lane_restart(seconds=60, on_step=sample)
    assert seen and all(abs(g - plain) < 0.05 for g, plain in seen), \
        f"no reference across two red flags: {seen[:3]}"


def t_a_finish_by_hand_after_a_keep_restart_leaves_out_the_stoppage():
    race = rd.Race(TRACE, formation=False)
    a, c = Car(race, "A", "a", L - 15), Car(race, "C", "c", L - 25)
    t = _drive(race, [a, c], [50, 15], 0.0, 1.9 * L / 50)            # C a lap down, still on lap 0
    race.red_flag(t, "keep")
    for car in (a, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, c], [None, None], t, 60)
    a.box = False
    t = _drive(race, [a, c], [50, None], t, 3)
    c.box = False
    t = _drive(race, [a, c], [50, 50], t, 2)
    race.finish(t)
    rc = _row(race, "C", t)
    assert rc["finished"] and rc["laps"] == 0 and abs(rc["gap_time_s"] - (L / 50 + 3.0)) < 0.5, \
        f"C's final gap is A's lap plus the 3 s stagger, without the stoppage: {rc}"


def t_a_reference_inside_the_restart_jump_never_lands_in_the_stoppage():
    """B stood 300 m behind A at the red flag, so keep moves its anchor 300 m ahead; E
    ran 50 m behind B and Race Control takes 100 m off E after the restart. E's
    restart point then lies inside B's jump from its frozen distance to its anchor."""
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 315), Car(race, "E", "e", L - 365)
    t = _drive(race, list(cars), [50] * 3, 0.0, 40)
    race.red_flag(t, "keep")
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 60)
    seen = []
    for step in range(int(40 * HZ)):
        for car, at in zip(cars, (0, 60, 70), strict=True):
            if step == at:
                car.box = False
        t = _drive(race, list(cars), [None if c.box else 50 for c in cars], t, 1.0 / HZ)
        if step == 80:
            race.correct("E", -100.0)                       # 2 s at 50 m/s
        if step > 80 and step % 5 == 0:
            re = _row(race, "E", t)
            seen.append((re["gap_time_s"], re["interval_time_s"]))
    assert all(abs(g - 9.0) < 0.3 for g, _ in seen), f"E's 7 s release plus 2 s: {sorted({s[0] for s in seen})}"
    assert all(abs(i - 3.0) < 0.3 for _, i in seen), \
        f"1 s after B plus 2 s, B's way to its anchor on the racing clock: {sorted({s[1] for s in seen})}"


def t_a_lapped_finish_before_its_restart_point_compares_the_laps_it_drove_before():
    """C finishes right after its keep restart, so its lap count lies behind its restart
    point: both cars passed it before the red flag, A at changing pace."""
    race = rd.Race(TRACE, formation=False)
    a, c = Car(race, "A", "a", L - 15), Car(race, "C", "c", L - 25)
    t = _drive(race, [a, c], [50, 22], 0.0, 1.75 * L / 50)
    t = _drive(race, [a, c], [40, 22], t, 0.75 * L / 40)
    race.red_flag(t, "keep")
    for car in (a, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, c], [None, None], t, 60)
    a.box = False
    t = _drive(race, [a, c], [50, None], t, 3)
    c.box = False
    t = _drive(race, [a, c], [50, 50], t, 2)
    race.finish(t)
    rc, ea, ec = _row(race, "C", t), race._entries["A"], race._entries["C"]
    plain = race._racing(race._time_at(ec, L)) - race._racing(race._time_at(ea, L))
    assert rc["finished"] and rc["laps"] == 1 and abs(rc["gap_time_s"] - plain) < 0.05, \
        f"C's final gap at its lap count: {rc['gap_time_s']} vs {plain}"


def t_a_quiet_car_ahead_gives_no_exact_gap():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [30, 30], 0.0, 3)
    t = _drive(race, [b], [2], t, rd.NO_DATA_S + 1)
    row = _row(race, "B", t)
    assert row["gap_time_s"] is None and row["interval_time_s"] is None, \
        f"the quiet leader's stale history gives no exact time: {row}"
    assert row["gap_s"] is not None, f"gap_s keeps its meaning: {row}"


def _quiet_c(seconds=1.0, **kw):
    """A, B, C and D at 40 m/s, C one second behind B; C's sender stops and Race
    Control puts it `seconds` behind B."""
    race = rd.Race(TRACE, formation=False, **kw)
    a, b, c, d = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90), ("D", 170)))
    t = _drive(race, [a, b, c, d], [40, 40, 40, 40], 0.0, 5)
    t = _drive(race, [a, b, d], [40, 40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("C", "B", seconds, t)
    return race, (a, b, c, d), t


def t_a_dc_stops_an_estimate_at_its_time_and_withdrawing_it_resumes_the_estimate():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    assert race.dc_estimate("C", t - 4.0, t) is True
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert abs(rc["distance_m"] - (rb["distance_m"] - 200)) < 4, f"C stops where it was 4 s ago: {rb} {rc}"
    assert rc["estimate"]["frozen"] is True and rc["gap_s"] is None, rc
    held = rc["distance_m"]
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    assert _row(race, "C", t)["distance_m"] == held, "a disconnected car does not move on"
    for act in (lambda: race.estimate("C", "A", 1.0, t), lambda: race.clear_estimate("C")):
        try:
            act()
        except ValueError:
            continue
        raise AssertionError("the estimate of a disconnected car stays until the DC is withdrawn")
    race.thaw_dc("C")
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert abs(rc["distance_m"] - (rb["distance_m"] - 40)) < 4 and rc["estimate"]["frozen"] is False, \
        f"withdrawing the DC restores the estimate: {rb} {rc}"


def t_a_dc_keeps_an_estimate_waiting_for_the_quiet_from_taking_over():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 5)
    race.estimate("B", "A", 2.0, t)
    assert race.dc_estimate("B", t - 1.0, t) is True
    own = _row(race, "B", t)["distance_m"]
    t = _drive(race, [a], [40], t, rd.NO_DATA_S + 5)
    rb = _row(race, "B", t)
    assert rb["status"] == "no_data" and rb["distance_m"] == own, f"the DC car keeps its own last distance: {rb}"
    race.thaw_dc("B")
    assert _row(race, "B", t)["status"] == "est", "withdrawing the DC lets the estimate take over"


def t_the_car_behind_a_disconnected_estimate_measures_its_interval_to_the_car_ahead_of_it():
    race, (a, b, c, d), t = _quiet_c()
    race.set_classes({"A": "H", "B": "G", "C": "G", "D": "G"})
    t = _drive(race, [a, b, d], [40, 40, 40], t, 2)
    race.dc_estimate("C", t, t)
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    rb, rc, rd_ = rows["B"], rows["C"], rows["D"]
    assert rd_["interval_s"] == round(rd_["gap_s"] - rb["gap_s"], 2) and \
        rd_["interval_time_s"] == round(rd_["gap_time_s"] - rb["gap_time_s"], 2), \
        f"D measures to B, as behind any quiet DC car: {rb} {rd_}"
    assert rc["class_gap_s"] is None and rc["class_interval_s"] is None, rc
    assert rd_["class_interval_s"] == round(rd_["class_gap_s"] - rb["class_gap_s"], 2) and \
        rd_["class_interval_time_s"] is not None, f"in its class too: {rb} {rd_}"


def t_a_dc_under_a_red_flag_leaves_the_frozen_distance_and_the_grid_row():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 20)
    race.red_flag(t, "keep")
    t = _drive(race, [a, b, d], [None] * 3, t, 2)
    held, frozen = _row(race, "C", t)["distance_m"], race._entries["C"].frozen
    row = dict(race._grid["rows"]["C"])
    assert race.dc_estimate("C", t - 25.0, t) is True
    assert _row(race, "C", t)["distance_m"] == held and race._entries["C"].frozen == frozen, \
        "under the red flag the tool places no DC car"
    assert race._grid["rows"]["C"] == row, race._grid["rows"]["C"]


def _dc_back(race, t, back=4.0):
    before = _row(race, "C", t)["distance_m"]
    race.dc_estimate("C", t - back, t)
    assert _row(race, "C", t)["distance_m"] < before - 50, "the DC moves the car back to its time"
    return before


def t_withdrawing_a_dc_while_the_estimate_holds_gives_back_its_distance():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    race.red_flag(t, "keep")
    before = _row(race, "C", t)["distance_m"]
    race.dc_estimate("C", t - 4.0, t)
    race.thaw_dc("C")
    assert _row(race, "C", t)["distance_m"] == before, "a DC under a red flag and its withdrawal move nothing"
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    _dc_back(race, t)
    race.red_flag(t, "keep")
    race.thaw_dc("C")
    grid = race._grid["rows"]["C"]["d"]
    assert abs(_row(race, "C", t)["distance_m"] - grid) < 0.01 and race._entries["C"].frozen == grid, \
        "withdrawn under the red flag that froze its DC distance, the car keeps its grid row"
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    _dc_back(race, t)
    race.red_flag(t, "keep")
    grid = race._grid["rows"]["C"]["d"]
    race.release(t)
    t = _drive(race, [a, d], [None, None], t, rd.NO_DATA_S + 1)    # B, C's reference, goes quiet
    race.thaw_dc("C")
    assert abs(_row(race, "C", t)["distance_m"] - grid) < 0.01, "withdrawn after the red flag it starts from its grid row"
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    race.red_flag(t, "keep")
    t = _drive(race, [a, b, d], [None] * 3, t, 1)
    race.dc_estimate("C", t, t)
    point = {n: (race._grid["rows"][n]["d"] - 100, None) for n in race._grid["rows"]}
    race.restart_point(race._racing(t) - 5, point, "rc:Anna")
    race.release(t)
    t = _drive(race, [a, d], [None, None], t, rd.NO_DATA_S + 1)    # B, C's reference, goes quiet
    race.thaw_dc("C")
    assert abs(_row(race, "C", t)["distance_m"] - race._grid["rows"]["C"]["d"]) < 0.01, \
        "a restart point after the DC is what the withdrawn car shows"
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    before = _dc_back(race, t)
    t = _drive(race, [a, d], [40, 40], t, rd.NO_DATA_S + 1)          # B, C's reference, goes quiet
    race.thaw_dc("C")
    assert _row(race, "C", t)["distance_m"] == before, "while the reference is quiet"
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    before = _dc_back(race, t)
    race.finish(t)
    race.thaw_dc("C")
    assert _row(race, "C", t)["distance_m"] == before, "after the flag"


def t_a_dc_after_a_restart_point_never_puts_the_car_ahead_of_where_it_was_shown():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    race.red_flag(t, "keep")
    t = _drive(race, [a, b, d], [None] * 3, t, 1)
    race.restart_point(race._racing(t) - 30, {n: (r["d"] - 1000, None) for n, r in race._grid["rows"].items()}, "rc")
    race.release(t)
    shown, ref = _row(race, "C", t)["distance_m"], _row(race, "B", t)["distance_m"]
    t = _drive(race, [a, d], [None, None], t, 2)
    for back in (1, 30, 120):
        race.thaw_dc("C")
        race.dc_estimate("C", t - back, t)
        dc = _row(race, "C", t)["distance_m"]
        assert dc <= shown + 0.01 and dc < ref, f"{back} s back: C stays where the restart showed it: {dc} {shown} {ref}"


def t_an_estimate_keeps_what_it_showed_only_as_far_back_as_a_dc_can_reach():
    race, (a, b, c, d), t = _quiet_c()
    for _ in range(int(rd.TRAIL_S * 2 / 5)):
        t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
        race.standings(t)
    trail = race._est["C"]["trail"]
    assert trail[1][0] > t - rd.TRAIL_S and len(trail) <= rd.TRAIL_S / 5 + 2, f"older notes go: {len(trail)} {trail[:2]}"
    shown = _row(race, "B", t)["distance_m"] - 40 * 120 - 40
    race.dc_estimate("C", t - 120, t)
    assert abs(_row(race, "C", t)["distance_m"] - shown) < 2, "a DC 120 s back still stops where it was"


def t_a_dc_dated_while_the_estimate_held_stops_where_it_held():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 3)
    race.standings(t)
    for _ in range(4):                                  # B, C's reference, goes quiet and the estimate holds
        t = _drive(race, [a, d], [40, 40], t, 3)
        race.standings(t)
    held, mid = _row(race, "C", t)["distance_m"], t - 3
    for _ in range(3):
        t = _drive(race, [a, b, d], [40, 40, 40], t, 2)
        race.standings(t)
    race.dc_estimate("C", mid, t)
    assert abs(_row(race, "C", t)["distance_m"] - held) < 0.01, f"it stops where it held: {_row(race, 'C', t)} {held}"


def t_a_dc_on_a_stopped_estimate_is_refused_and_moves_nothing():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    race.standings(t)
    pre = _row(race, "C", t)["distance_m"]
    race.dc_estimate("C", t, t)
    saved = race._est["C"]["pre_dc"]
    t = _drive(race, [a, b, d], [40, 40, 40], t, 20)
    try:
        race.dc_estimate("C", t - 10, t)
    except ValueError as e:
        assert str(e) == "that car's estimate is already stopped", e
    else:
        raise AssertionError("a second DC must not move a stopped car")
    assert _row(race, "C", t)["distance_m"] == pre and race._est["C"]["pre_dc"] == saved, \
        "the stop and the saved distance stay the first DC's"


def t_a_dc_dated_earlier_never_stops_a_shrinking_ahead_estimate_higher():
    race, (a, b, c, d), t = _quiet_c()
    race.clear_estimate("C")
    race.estimate("C", "B", 2.0, t, ahead=True)
    for _ in range(30):
        t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
        race.standings(t)
    for _ in range(4):                                  # B stops sending: the ahead estimate shrinks, then holds
        t = _drive(race, [a, d], [40, 40], t, 5)
        race.standings(t)
    for _ in range(4):
        t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
        race.standings(t)
    shown = []
    for back in [x / 4 for x in range(0, 481)]:
        race.thaw_dc("C")
        race.dc_estimate("C", t - back, t)
        shown.append((back, _row(race, "C", t)["distance_m"]))
    worse = [(x, y) for x, y in zip(shown, shown[1:], strict=False) if y[1] > x[1] + 1e-6]
    assert not worse, f"an earlier DC never stops higher: {worse[:3]}"


def t_a_dc_without_the_references_history_stops_where_the_estimate_shows_now():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
    shown = _row(race, "C", t)["distance_m"]
    race._advance = lambda now: None
    race._distance_at = lambda ent, when: None
    race.dc_estimate("C", t + 0.1, t + 0.3)
    assert abs(race._est["C"]["held"] - shown) < 0.01, f"it stops where it shows now: {race._est['C']}"


def t_hammering_the_standings_keeps_the_trail_bounded():
    race, (a, b, c, d), t = _quiet_c()
    for _ in range(int(rd.TRAIL_S * 2 * HZ)):
        t = _drive(race, [a, b, d], [40, 40, 40], t, 1.0 / HZ)
        race.standings(t)
        race.standings(t)
    trail = race._est["C"]["trail"]
    assert len(trail) <= rd.TRAIL_S / rd.TRAIL_NOTE_S + 2, f"one note per {rd.TRAIL_NOTE_S} s at most: {len(trail)}"
    assert trail[1][0] <= t - rd.TRAIL_S + 1, "and still TRAIL_S of them"


def t_a_dc_dated_back_follows_the_references_later_correction():
    race, (a, b, c, d), t = _quiet_c()
    start = _row(race, "C", t)["distance_m"]
    t = _drive(race, [a, b, d], [40, 40, 40], t, 6)
    race.correct("B", 500.0)
    race.dc_estimate("C", t - 120, t)
    assert abs(_row(race, "C", t)["distance_m"] - (start + 500)) < 1, \
        f"the estimate's start moves with B's correction: {_row(race, 'C', t)['distance_m']} {start}"


def t_a_second_red_flag_drops_the_distance_saved_at_a_dc_of_a_waiting_car():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    race.red_flag(t, "keep")
    race.release(t)
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    assert race._entries["C"].waiting, "an estimated car never sends again, so it stays waiting"
    race.dc_estimate("C", t - 4, t)
    stopped = _row(race, "C", t)["distance_m"]
    race.red_flag(t, "keep")
    race.thaw_dc("C")
    assert _row(race, "C", t)["distance_m"] == stopped, "withdrawn under the second red flag it stays where the flag found it"


def t_a_dc_dated_before_the_estimate_stops_at_the_estimates_start():
    race, (a, b, c, d), t = _quiet_c()
    start = _row(race, "C", t)["distance_m"]
    t = _drive(race, [a, b, d], [40, 40, 40], t, 6)
    shown = []
    for back in (0, 3, 6, 9, 30, 300):
        race.thaw_dc("C")
        race.dc_estimate("C", t - back, t)
        shown.append(_row(race, "C", t)["distance_m"])
    assert shown == sorted(shown, reverse=True), f"an earlier DC never shows a larger distance: {shown}"
    assert abs(shown[-1] - start) < 1 and shown[-2] == shown[-1], f"it stops at the estimate's start: {shown} {start}"


def _dc_sweep(race, entry, t, backs=(0, 2, 4, 6, 8, 12, 20, 60, 300)):
    shown = []
    for back in backs:
        race.thaw_dc(entry)
        race.dc_estimate(entry, t - back, t)
        shown.append(_row(race, entry, t)["distance_m"])
    return shown


def t_a_dc_dated_before_a_waiting_estimate_took_over_stops_where_it_took_over():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 5)
    race.estimate("B", "A", 1.0, t)
    t = _drive(race, [a], [40], t, rd.NO_DATA_S + 1)
    start = _row(race, "B", t)["distance_m"]
    assert _row(race, "B", t)["status"] == "est", "the estimate takes over once B is quiet"
    t = _drive(race, [a], [40], t, 4)
    shown = _dc_sweep(race, "B", t)
    assert shown == sorted(shown, reverse=True) and min(shown) >= start - 1, \
        f"never below where the estimate took over: {shown} {start}"


def t_a_dc_dated_before_the_references_history_stops_at_the_estimates_start():
    race = rd.Race(TRACE, formation=False)
    a, c = Car(race, "A", "a", L - 10), Car(race, "C", "c", L - 300)
    t = _drive(race, [a, c], [40, 40], 0.0, 30)
    b = Car(race, "B", "b", L - 50)
    b.along = a.along - 100
    t = _drive(race, [a, b, c], [40, 40, 40], t, 3)
    t = _drive(race, [a, b], [40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("C", "B", 10.0, t)
    start = _row(race, "C", t)["distance_m"]
    t = _drive(race, [a, b], [40, 40], t, 4)
    shown = _dc_sweep(race, "C", t)
    assert shown == sorted(shown, reverse=True) and min(shown) >= start - 1, \
        f"never below the estimate's start, also before B's history: {shown} {start}"


def t_a_disconnected_leader_on_an_estimate_leaves_the_fields_gaps_alone():
    race, _cars, t = _quiet_c()
    race.clear_estimate("C")
    race.estimate("C", "A", 2.0, t, ahead=True)
    assert race.standings(t)["entries"][0]["entry"] == "C", "C leads on its estimate"
    race.dc_estimate("C", t, t)
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    assert rows["C"]["gap_s"] is None, rows["C"]
    assert rows["A"]["gap_s"] == 0.0 and rows["B"]["gap_s"] is not None and rows["D"]["gap_s"] is not None, \
        f"the field keeps its gaps behind a disconnected leader: {rows}"
    assert rows["A"]["interval_s"] is None and rows["B"]["interval_s"] == round(rows["B"]["gap_s"], 2), \
        f"A leads the measured field: {rows}"


def t_two_disconnected_estimates_in_a_row_leave_the_interval_to_the_car_ahead_of_both():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, d], [40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("B", "A", 1.0, t)
    race.clear_estimate("C")
    race.estimate("C", "A", 2.0, t)
    race.dc_estimate("B", t, t)
    race.dc_estimate("C", t, t)
    rows = [r["entry"] for r in race.standings(t)["entries"]]
    assert rows == ["A", "B", "C", "D"], rows
    rd_ = _row(race, "D", t)
    assert rd_["interval_s"] == rd_["gap_s"] and rd_["gap_s"] is not None, f"D measures to A: {rd_}"


def t_a_dc_estimate_outlives_its_reference_retiring_and_ends_when_the_car_returns():
    race, (a, b, c, d), t = _quiet_c()
    assert race.dc_estimate("A", t, t) is False, "a car without an estimate has none to stop"
    race.dc_estimate("C", t, t)
    held = _row(race, "C", t)["distance_m"]
    assert race.retire("B", True, t) == [], "the frozen estimate needs its reference no more"
    t = _drive(race, [a, d], [40, 40], t, 2)
    assert _row(race, "C", t)["distance_m"] == held and _row(race, "C", t)["status"] == "est"
    t = _drive(race, [a, c, d], [40, 40, 40], t, 1)
    assert _row(race, "C", t)["estimate"] is None and race.take_ended_estimates() == ["C"], \
        "the car's own data ends the estimate"


def t_an_estimated_car_moves_on_the_map_with_its_reference():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 30)
    rc = _row(race, "C", t)
    x, z = _pos(b.along - 40)                              # where B was a second ago
    assert math.hypot(rc["x"] - x, rc["z"] - z) < 5, \
        f"C's map dot follows B: {(rc['x'], rc['z'])} vs {(x, z)}"

def t_an_estimate_moves_a_quiet_car_with_its_reference():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 30)
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert rc["status"] == "est", rc
    assert abs(rc["distance_m"] - (rb["distance_m"] - 40)) < 3, \
        f"C is where B was a second ago: {rc['distance_m']} vs {rb['distance_m']}"
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "B", "C", "D"], \
        "the quiet car keeps its place ahead of D"
    assert abs(rc["gap_s"] - (rb["gap_s"] + 1.0)) < 0.02, (rb["gap_s"], rc["gap_s"])
    assert abs(rc["gap_time_s"] - (rb["gap_time_s"] + 1.0)) < 0.02, (rb, rc)
    assert abs(rc["interval_s"] - 1.0) < 0.02 and abs(rc["interval_time_s"] - 1.0) < 0.02, rc
    rd_ = _row(race, "D", t)
    assert abs(rd_["interval_time_s"] - (rd_["gap_time_s"] - rc["gap_time_s"])) < 0.02, \
        f"the car behind takes its interval from the gaps: {rd_}"
    assert rc["estimate"] == {"ref": "B", "seconds": 1.0, "ahead": False, "frozen": False}, rc["estimate"]


def t_an_estimate_ends_when_the_car_sends_again():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    assert _row(race, "C", t)["status"] == "est"
    c.along = b.along - 300                               # it really fell back
    t = _drive(race, [a, b, c, d], [40, 40, 40, 40], t, 2)
    rc = _row(race, "C", t)
    assert rc["status"] == "racing" and rc["estimate"] is None, rc
    assert race.take_ended_estimates() == ["C"] and race.take_ended_estimates() == []
    assert [r["entry"] for r in race.standings(t)["entries"]] == ["A", "B", "D", "C"], \
        "C continues from its real distance"
    t = _drive(race, [a, b, d], [40, 40, 40], t, rd.NO_DATA_S + 1)
    assert _row(race, "C", t)["status"] == "no_data", "an ended estimate does not come back"


def t_an_armed_estimate_ends_once_its_car_sends_again():
    for quiet, back in ((0.0, 0.0), (2.0, 0.5), (1.5, 2.5)):
        race = rd.Race(TRACE, formation=False)
        a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
        t = _drive(race, [a, b], [40, 40], 0.0, 5)
        t = _drive(race, [a], [40], t, quiet)
        race.estimate("B", "A", 2.0, t)
        t = _drive(race, [a], [40], t, back)
        assert _row(race, "B", t)["estimate"] is not None, "armed until the car sends again"
        t = _drive(race, [a, b], [40, 40], t, 0.2)
        assert _row(race, "B", t)["estimate"] is None and race.take_dropped_estimates() == ["B"], \
            f"quiet {quiet} s, back {back} s after the press: its data drops the armed estimate"
        assert race.take_dropped_estimates() == [] and race.take_ended_estimates() == []
        t = _drive(race, [a], [40], t, rd.NO_DATA_S + 1)
        assert _row(race, "B", t)["status"] == "no_data", "a later dropout fires no old gap"
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 5)
    t = _drive(race, [a], [40], t, 2.0)
    race.estimate("B", "A", 2.0, t)
    t = _drive(race, [a], [40], t, 2.0)
    t = _drive(race, [a, b], [40, 40], t, 0.1)
    assert _row(race, "B", t)["estimate"] is not None, "one sample after a gap is no car that sends again"
    t = _drive(race, [a], [40], t, rd.NO_DATA_S + 1)
    rb, ra = _row(race, "B", t), _row(race, "A", t)
    assert rb["status"] == "est" and abs(rb["distance_m"] - (ra["distance_m"] - 80)) < 4, (ra, rb)
    assert rb["gap_s"] == 2.0 and race.take_dropped_estimates() == [], rb


def t_an_estimate_holds_under_a_red_flag_and_after_the_flag():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
    race.red_flag(t, "keep")
    held = _row(race, "C", t)["distance_m"]
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    rc = _row(race, "C", t)
    assert rc["distance_m"] == held and rc["status"] == "est", f"no movement under a red flag: {held} {rc}"
    assert abs(race._entries["C"].frozen - held) < 0.5, "the restart anchor is the estimate"
    try:
        race.estimate("C", "A", 1.0, t)
        raise AssertionError("no estimate is set under a red flag")
    except ValueError:
        pass  # expected
    race2, (a, b, c, d), t = _quiet_c()
    t = _drive(race2, [a, b, d], [40, 40, 40], t, 5)
    race2.finish(t)
    held = _row(race2, "C", t)["distance_m"]
    t = _drive(race2, [a, b, d], [40, 40, 40], t, 10)
    assert _row(race2, "C", t)["distance_m"] == held, "no movement after the flag"
    try:
        race2.estimate("C", "B", 1.0, t)
        raise AssertionError("no estimate is set after the flag")
    except ValueError:
        pass  # expected


def t_an_estimate_behind_follows_racing_time_across_a_keep_restart():
    race, (a, b, c, d), t = _quiet_c(seconds=3.0)
    t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
    race.red_flag(t, "keep")
    held = _row(race, "C", t)["distance_m"]
    for car in (a, b, d):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, d], [None] * 3, t, 30)
    b.box = False
    t = _drive(race, [a, b, d], [None, 40, None], t, 0.5)
    race.release(t)
    t = _drive(race, [a, b, d], [None, 40, None], t, 0.5)
    assert abs(_row(race, "C", t)["distance_m"] - (held + 40)) < 5, \
        f"C shows where B was three racing seconds ago, not inside the stoppage: {_row(race, 'C', t)} {held}"


def t_an_estimate_ends_when_the_car_returns_on_another_connection():
    race, (a, b, c, d), t = _quiet_c()
    t = _drive(race, [a, b, d], [40, 40, 40], t, 5)
    race.red_flag(t, "keep")
    c2 = Car(race, "C", "c2", L - 15)
    for car in (a, b, d, c2):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, d, c2], [None] * 4, t, 3)
    for car in (a, b, d, c2):
        car.box = False
    t = _drive(race, [a, b, d, c2], [40] * 4, t, 5)
    race.release(t)
    rc = _row(race, "C", t)
    assert rc["status"] == "racing" and rc["estimate"] is None, rc
    assert race.take_ended_estimates() == ["C"], "the returning car ends the estimate"
    t = _drive(race, [a, b, d], [40] * 3, t, rd.NO_DATA_S + 1)
    assert _row(race, "C", t)["status"] == "no_data", "an ended estimate does not come back"


def t_an_estimated_car_keeps_its_place_when_the_winner_takes_the_flag():
    race, (a, b, c, d), t = _quiet_c(finish_mode="laps", lap_count=2)
    while _row(race, "A", t)["finished"] is False:
        t = _drive(race, [a, b, d], [40, 40, 40], t, 0.1)
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order == ["A", "B", "C", "D"], f"C stays between B and D after A's flag: {order}"


def t_an_estimate_that_reaches_before_the_history_holds_at_its_start():
    race, _cars, t = _quiet_c()
    race.clear_estimate("C")
    race.estimate("C", "B", 3000.0, t)
    rc = _row(race, "C", t)
    assert rc["status"] == "est" and abs(rc["distance_m"] - race._entries["B"].ds[0]) < 0.01, rc


def t_an_estimate_needs_two_cars_and_a_reference_with_data():
    race, (a, b, c, d), t = _quiet_c()
    for args in (("C", "C", 1.0), ("C", "Nobody", 1.0), ("Nobody", "B", 1.0)):
        try:
            race.estimate(*args, t)
        except ValueError:
            continue
        raise AssertionError(f"{args} must be refused")
    t = _drive(race, [a, b], [40, 40], t, rd.NO_DATA_S + 1)
    try:
        race.estimate("C", "D", 1.0, t)
        raise AssertionError("a quiet reference must be refused")
    except ValueError:
        pass  # expected
    assert race.clear_estimate("C") is True and race.clear_estimate("C") is False
    assert _row(race, "C", t)["status"] == "no_data", "a cleared estimate leaves the car without data"


def t_an_estimate_reads_the_coarse_history_too():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, rd.HISTORY_S + 200)
    t = _drive(race, [a], [40], t, rd.NO_DATA_S + 1)
    race.estimate("B", "A", rd.HISTORY_S + 100, t)
    ent = race._entries["A"]
    assert ent.ts[0] > t - rd.HISTORY_S - 100, "the lookup reaches back past the fine history"
    rb, ra = _row(race, "B", t), _row(race, "A", t)
    assert abs(rb["distance_m"] - (ra["distance_m"] - 40 * (rd.HISTORY_S + 100))) < 45, (ra, rb)


def _order(race, t):
    return [r["entry"] for r in race.standings(t)["entries"]]


def _raises(fn, why):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(why)


def _field(roster=("A", "B", "X"), **kw):
    """A and B at 40 m/s, B one second behind; X is in the roster and never sends."""
    race = rd.Race(TRACE, formation=False, **kw)
    race.set_roster(list(roster))
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 12)
    return race, (a, b), t


def t_a_roster_entry_without_a_sender_stands_at_the_end_as_no_sender():
    race, _cars, t = _field(roster=("X", "A", "B", "Y"))
    assert _order(race, t) == ["A", "B", "X", "Y"], _order(race, t)
    rx = _row(race, "X", t)
    assert rx["status"] == "no_sender" and rx["gap_s"] is None and rx["distance_m"] is None, rx
    assert rx["driver"] == "" and rx["quiet_s"] is None and rx["x"] is None and rx["laps"] == 0, rx
    assert not rx["finished"] and rx["estimate"] is None, rx


def t_a_sender_that_connects_later_takes_over_the_roster_entry():
    race, (a, b), t = _field()
    x = Car(race, "X", "x", L - 100)
    x.along = b.along - 100
    t = _drive(race, [a, b, x], [40, 40, 40], t, L / 40 + 2)       # its own crossing gives its line
    rx = _row(race, "X", t)
    assert rx["status"] == "racing" and rx["distance_m"] is not None and rx["driver"] == "Driver", rx


def t_an_estimate_places_a_car_that_never_sent():
    race, (a, b), t = _field()
    race.estimate("X", "B", 1.0, t)
    t = _drive(race, [a, b], [40, 40], t, 10)
    rb, rx = _row(race, "B", t), _row(race, "X", t)
    assert rx["status"] == "est" and abs(rx["distance_m"] - (rb["distance_m"] - 40)) < 3, (rb, rx)
    assert abs(rx["gap_s"] - (rb["gap_s"] + 1.0)) < 0.02 and abs(rx["interval_s"] - 1.0) < 0.02, rx
    assert rx["estimate"] == {"ref": "B", "seconds": 1.0, "ahead": False, "frozen": False} and rx["quiet_s"] is None, rx
    assert _order(race, t) == ["A", "B", "X"], _order(race, t)


def t_an_estimated_never_seen_car_can_sit_between_two_cars_with_data():
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "C", "X"])
    a, b, c = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50), Car(race, "C", "c", L - 170)
    t = _drive(race, [a, b, c], [40, 40, 40], 0.0, 12)
    race.estimate("X", "B", 1.0, t)
    t = _drive(race, [a, b, c], [40, 40, 40], t, 5)
    assert _order(race, t) == ["A", "B", "X", "C"], _order(race, t)
    rx, rc = _row(race, "X", t), _row(race, "C", t)
    assert abs(rc["interval_s"] - (rc["gap_s"] - rx["gap_s"])) < 0.02, (rx, rc)


def t_an_estimate_needs_a_roster_entry_and_leaves_no_row_when_refused():
    race, _cars, t = _field()
    _raises(lambda: race.estimate("Nobody", "B", 1.0, t), "an entry outside the roster is refused")
    race.red_flag(t, "keep")
    _raises(lambda: race.estimate("X", "B", 1.0, t), "no estimate under a red flag")
    assert "X" not in race._entries and _row(race, "X", t)["status"] == "no_sender", \
        "a refused estimate creates no car"


def t_a_cleared_estimate_leaves_a_never_seen_car_without_a_sender():
    race, (a, b), t = _field(roster=("A", "B", "X", "Y"))
    race.estimate("Y", "B", 1.0, t)
    assert race.clear_estimate("Y")
    t = _drive(race, [a, b], [40, 40], t, 2)
    assert _row(race, "Y", t)["status"] == "no_sender" and _order(race, t) == ["A", "B", "X", "Y"], \
        f"cars without a sender keep the roster order: {_order(race, t)}"
    race.finish(t)
    assert not _row(race, "Y", t)["finished"], "a car without a sender takes no flag"


def t_real_data_ends_the_estimate_of_a_never_seen_car():
    race, (a, b), t = _field()
    race.estimate("X", "B", 1.0, t)
    t = _drive(race, [a, b], [40, 40], t, 3)
    x = Car(race, "X", "x", L - 300)
    x.along = b.along - 300
    t = _drive(race, [a, b, x], [40, 40, 40], t, 3)
    rx = _row(race, "X", t)
    assert rx["status"] == "racing" and rx["estimate"] is None and rx["quiet_s"] == 0.0, \
        f"its own sender ends the estimate: {rx}"
    assert abs(rx["distance_m"] - x.along) < 5, f"it counts from where it drives on lap 1: {rx}"
    assert race.take_ended_estimates() == ["X"]


def t_an_estimate_at_the_start_holds_at_the_references_first_distance():
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "X"])
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 3)
    first = race._entries["B"].ds[0]
    race.estimate("X", "B", 5.0, t)
    rb, rx = _row(race, "B", t), _row(race, "X", t)
    assert rx["status"] == "est" and abs(rx["distance_m"] - first) < 0.01, (first, rx)
    assert _order(race, t) == ["A", "B", "X"], _order(race, t)
    lag = t - race._entries["B"].ts[0]
    assert abs(rx["gap_s"] - (rb["gap_s"] + lag)) < 0.05, f"the hold's gap is the time since then: {rx} {lag}"
    t = _drive(race, [a, b], [40, 40], t, 1)
    assert abs(_row(race, "X", t)["distance_m"] - first) < 0.01, "it holds until the history covers S"
    t = _drive(race, [a, b], [40, 40], t, 10)
    rb, rx = _row(race, "B", t), _row(race, "X", t)
    assert abs(rx["distance_m"] - (rb["distance_m"] - 200)) < 5, f"then it follows 5 s behind: {rb} {rx}"
    assert abs(rx["gap_s"] - (rb["gap_s"] + 5.0)) < 0.02, rx


def _retire_field():
    """A, B, C and D at 40 m/s, a second apart."""
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "C", "D", "X"])
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90), ("D", 130))]
    t = _drive(race, cars, [40] * 4, 0.0, 12)
    return race, cars, t


def t_a_retired_car_sits_below_every_running_car_and_stops_counting():
    race, (a, b, c, d), t = _retire_field()
    race.retire("A", True, t)
    held = _row(race, "A", t)["distance_m"]
    t = _drive(race, [a, b, c, d], [40] * 4, t, 5)
    ra = _row(race, "A", t)
    assert _order(race, t) == ["B", "C", "D", "X", "A"], _order(race, t)
    assert ra["status"] == "retired" and ra["distance_m"] == held, ra
    assert ra["gap_s"] is None and ra["interval_s"] is None and ra["x"] is None and ra["fuel_l"] is None, ra
    assert _row(race, "B", t)["gap_s"] == 0, "the next car leads"


def t_retired_cars_rank_among_themselves_by_distance():
    race, (a, b, c, d), t = _retire_field()
    race.set_roster(["A", "B", "C", "D", "AA"])
    race.retire("D", True, t)
    t = _drive(race, [a, b, c], [40] * 3, t, 5)
    race.retire("B", True, t)
    race.retire("AA", True, t)
    assert _order(race, t) == ["A", "C", "B", "D", "AA"], _order(race, t)
    assert _row(race, "AA", t)["status"] == "retired"


def t_undoing_a_retirement_counts_on_from_the_last_distance():
    race, (a, b, c, d), t = _retire_field()
    race.retire("B", True, t)
    held = _row(race, "B", t)["distance_m"]
    t = _drive(race, [a, b, c, d], [40] * 4, t, 5)
    race.retire("B", False, t)
    t = _drive(race, [a, b, c, d], [40] * 4, t, 2)
    rb = _row(race, "B", t)
    assert rb["status"] == "racing" and abs(rb["distance_m"] - (held + 80)) < 5, (held, rb)


def t_undoing_a_retirement_under_a_red_flag_waits_for_the_restart_like_every_car():
    for multi_lobby in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
        a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25)
        t = _drive(race, [a, b], [50, 50], 0.0, 90)
        race.retire("B", True, t)
        t = _drive(race, [a, b], [50, 50], t, 2)
        db = _row(race, "B", t)["distance_m"]
        race.red_flag(t, "keep")
        race.retire("B", False, t)
        t = _drive(race, [a, b], [50, 50], t, 2)
        assert _row(race, "B", t)["distance_m"] == db, "the undone car stays frozen while the red flag holds"
        for car in (a, b):
            _new_lobby(car, L - 15)
        t = _drive(race, [a, b], [None, None], t, 3)
        assert _row(race, "B", t)["distance_m"] == db, \
            f"the restart lobby keeps the undone car's laps: {_row(race, 'B', t)}"
        a.box = b.box = False
        t = _drive(race, [a, b], [40, 40], t, 5)
        assert _row(race, "B", t)["distance_m"] > db, f"B resumes from its anchor: {_row(race, 'B', t)}"


def t_an_undone_retirement_under_a_mis_pressed_red_flag_counts_on_from_the_undo():
    for multi_lobby in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
        a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25)
        t = _drive(race, [a, b], [50, 50], 0.0, 90)
        race.retire("B", True, t)
        t = _drive(race, [a, b], [50, 50], t, 2)
        db = _row(race, "B", t)["distance_m"]
        race.red_flag(t, "keep")
        race.retire("B", False, t)
        t = _drive(race, [a, b], [50, 50], t, 2)
        race.release(t)
        t = _drive(race, [a, b], [50, 50], t, 4)
        rb = _row(race, "B", t)
        assert abs(rb["distance_m"] - (db + 300)) < 30, \
            f"B counts the metres from the undo on, none driven while retired: {db} {rb['distance_m']}"


def t_an_undone_retirement_of_a_finished_car_under_a_red_flag_stays_finished():
    race = rd.Race(TRACE, formation=False, finish_mode="time")
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25), Car(race, "C", "c", L - 300)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 30)
    race.final_lap(t)
    while not _row(race, "B", t)["finished"]:
        t = _drive(race, [a, b, c], [50, 50, 50], t, 0.2)
    race.retire("B", True, t)
    race.red_flag(t, "keep")
    race.retire("B", False, t)
    rb = _row(race, "B", t)
    assert rb["finished"] and not rb["waiting"] and rb["status"] != "red_flag", \
        f"a finished car does not wait for the restart: {rb}"


def _undo_in_the_restart_lobby(new_console):
    """B retires, the red flag falls, B's console reaches the restart lobby while
    retired (the same console, or `new_console` connecting there), then Undo DNF."""
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25), Car(race, "C", "c", L - 35)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 90)
    race.retire("B", True, t)
    t = _drive(race, [a, b, c], [50, 50, 50], t, 2)
    db = _row(race, "B", t)["distance_m"]
    race.red_flag(t, "keep")
    if new_console:
        b = Car(race, "B", "b2", 0.0)
    for car in (a, b, c):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b, c], [None] * 3, t, 3)
    race.retire("B", False, t)
    a.box = b.box = c.box = False
    t = _drive(race, [a, b, c], [40] * 3, t, 5)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert rb["status"] == "racing" and abs(rb["distance_m"] - ra["distance_m"]) < 15, \
        f"B restarts from the keep anchor beside A, not from {db}: {ra['distance_m']} {rb}"
    race.release(t)
    t = _drive(race, [a, b, c], [40] * 3, t, 5)
    gap = _row(race, "A", t)["distance_m"] - _row(race, "B", t)["distance_m"]
    assert abs(gap) < 15, f"B keeps racing beside A after the release: {gap}"


def t_an_undone_retirement_counts_from_a_restart_box_exit_made_while_retired():
    for multi_lobby in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
        cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25), Car(race, "C", "c", L - 35)
        t = _drive(race, list(cars), [50] * 3, 0.0, 90)
        race.retire("B", True, t)
        t = _drive(race, list(cars), [50] * 3, t, 2)
        race.red_flag(t, "keep")
        for car in cars:
            _new_lobby(car, L - 15)
        t = _drive(race, list(cars), [None] * 3, t, 3)
        for car in cars:
            car.box = False
        t = _drive(race, list(cars), [40] * 3, t, 3)
        race.retire("B", False, t)
        ra, rb = _row(race, "A", t), _row(race, "B", t)
        assert rb["status"] == "racing" and abs(rb["distance_m"] - ra["distance_m"]) < 15, \
            f"B counts from its box exit beside A: {ra['distance_m']} {rb}"
        race.release(t)
        t = _drive(race, list(cars), [40] * 3, t, 10)
        gap = _row(race, "A", t)["distance_m"] - _row(race, "B", t)["distance_m"]
        assert abs(gap) < 15, f"B keeps racing beside A after the release: {gap}"


def t_a_second_undo_under_the_same_red_flag_does_not_count_the_box_exit_again():
    for multi_lobby in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
        cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25), Car(race, "C", "c", L - 35)
        t = _drive(race, list(cars), [50] * 3, 0.0, 90)
        race.retire("B", True, t)
        race.red_flag(t, "keep")
        for car in cars:
            _new_lobby(car, L - 15)
        t = _drive(race, list(cars), [None] * 3, t, 3)
        for car in cars:
            car.box = False
        t = _drive(race, list(cars), [40] * 3, t, 5)
        race.retire("B", False, t)
        t = _drive(race, list(cars), [40] * 3, t, 5)
        race.retire("B", True, t)
        t = _drive(race, list(cars), [40] * 3, t, 5)
        race.retire("B", False, t)
        t = _drive(race, list(cars), [40] * 3, t, 5)
        gap = _row(race, "B", t)["distance_m"] - _row(race, "A", t)["distance_m"]
        assert gap < 15, f"B does not count the metres since its box exit twice: {gap}"


def t_undoing_a_retirement_after_the_restart_under_the_red_flag_counts_on_from_the_last_distance():
    for multi_lobby in (False, True):
        race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
        cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 25), Car(race, "C", "c", L - 35)
        t = _drive(race, list(cars), [50] * 3, 0.0, 90)
        race.red_flag(t, "keep")
        for car in cars:
            _new_lobby(car, L - 15)
        t = _drive(race, list(cars), [None] * 3, t, 3)
        for car in cars:
            car.box = False
        t = _drive(race, list(cars), [40] * 3, t, 5)
        race.retire("B", True, t)
        db = _row(race, "B", t)["distance_m"]
        t = _drive(race, list(cars), [40] * 3, t, 2)
        race.retire("B", False, t)
        t = _drive(race, list(cars), [40] * 3, t, 5)
        rb = _row(race, "B", t)
        assert rb["status"] == "racing" and abs(rb["distance_m"] - (db + 200)) < 15, \
            f"a car that already restarted counts on from its last distance: {db} {rb}"
        race.release(t)
        t = _drive(race, list(cars), [40] * 3, t, 20)
        assert abs(_row(race, "B", t)["distance_m"] - (db + 1000)) < 15, \
            f"B keeps counting after the release: {db} {_row(race, 'B', t)}"


def t_an_undone_retirement_restarts_from_a_restart_lobby_it_joined_while_retired():
    _undo_in_the_restart_lobby(new_console=False)


def t_an_undone_retirement_restarts_with_a_console_that_joined_the_restart_lobby_while_retired():
    _undo_in_the_restart_lobby(new_console=True)


def t_a_retired_car_keeps_its_distance_when_its_console_leaves_the_session():
    race, (a, b, c, d), t = _retire_field()
    race.retire("B", True, t)
    held = _row(race, "B", t)["distance_m"]
    _new_lobby(b, L - 15)
    t = _drive(race, [a, b, c, d], [40, None, 40, 40], t, 3)
    assert _row(race, "B", t)["distance_m"] == held, "a new session does not wipe a retired car"


def t_a_retirement_ends_its_estimate_and_it_is_no_reference():
    race, (a, b, c, d), t = _retire_field()
    t = _drive(race, [a, b, d], [40] * 3, t, rd.NO_DATA_S + 1)
    race.estimate("C", "B", 1.0, t)
    race.retire("C", True, t)
    assert _row(race, "C", t)["status"] == "retired" and _row(race, "C", t)["estimate"] is None
    race.retire("C", False, t)
    race.retire("B", True, t)
    _raises(lambda: race.estimate("C", "B", 1.0, t), "a retired car is no reference")
    _raises(lambda: race.estimate("B", "A", 1.0, t), "a retired car takes no estimate")


def t_an_estimate_ends_when_its_reference_retires():
    race, (a, b, c, d), t = _retire_field()
    t = _drive(race, [a, b, d], [40] * 3, t, rd.NO_DATA_S + 1)
    race.estimate("C", "B", 1.0, t)
    t = _drive(race, [a, b, d], [40] * 3, t, 1)
    assert race.retire("B", True, t) == ["C"], "the retirement names the estimate it ended"
    rc = _row(race, "C", t)
    assert rc["status"] == "no_data" and rc["estimate"] is None, f"Race Control re-attaches it: {rc}"
    assert race.retire("B", False, t) == []
    assert _row(race, "C", t)["estimate"] is None, "undoing the DNF does not bring the estimate back"


def t_a_retired_leader_does_not_hold_back_the_flag():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    race.set_roster(["A", "B", "X"])
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 12)
    race.retire("A", True, t)
    t = _drive(race, [a, b], [40, 40], t, 2 * L / 40 + 2)
    snap = race.standings(t)
    assert snap["state"] == "finished", f"B wins once the leader retired: {snap['state']}"
    assert _row(race, "B", t)["finished"] and not _row(race, "A", t)["finished"]
    assert _row(race, "A", t)["status"] == "retired" and _order(race, t) == ["B", "X", "A"]


def t_a_finish_by_hand_leaves_a_retired_car_unclassified():
    race, (a, b, c, d), t = _retire_field()
    race.retire("D", True, t)
    race.finish(t)
    rd_ = _row(race, "D", t)
    assert rd_["status"] == "retired" and not rd_["finished"], rd_
    held = _row(race, "D", t)["distance_m"]
    race.retire("D", False, t)
    t = _drive(race, [a, b, c, d], [40] * 4, t, 3)
    rd_ = _row(race, "D", t)
    assert rd_["finished"] and rd_["distance_m"] == held, f"undone after the flag it is classified where it stopped: {rd_}"
    assert _order(race, t)[3] == "D", _order(race, t)
    race.retire("A", True, t)
    assert not _row(race, "A", t)["finished"], "a DNF after the flag reads DNF, not finished"


def t_a_retired_leader_does_not_hold_back_the_final_lap():
    race = rd.Race(TRACE, formation=False, finish_mode="time")
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [80, 40], 0.0, 60)
    race.retire("A", True, t)
    race.final_lap(t)
    t = _drive(race, [a, b], [80, 40], t, 25)                      # B crosses well short of A
    assert _row(race, "B", t)["finished"], "B takes the flag at its next crossing"


def t_race_control_overrides_the_name_of_one_driver_of_an_entry():
    race, _cars, t = _field()
    race.set_driver_name("X", "", "Kim Berg")
    race.set_driver_name("A", "Driver", "Ann")
    race.set_driver_name("B", "Somebody Else", "Zed")
    assert _row(race, "X", t)["driver"] == "Kim Berg", "a car without a sender shows the name"
    assert _row(race, "A", t)["driver"] == "Ann" and _row(race, "A", t)["driver_registered"] == "Driver", \
        "a sender's name is overridden, its registered name kept for the desks"
    assert _row(race, "B", t)["driver"] == "Driver", "another driver of the entry keeps their own name"
    assert race.display_name("A", "Driver") == "Ann" and race.display_name("A", "Other") == "Other"
    race.set_driver_name("X", "", "")
    assert _row(race, "X", t)["driver"] == ""


def t_retired_and_senderless_cars_hold_no_team_in_its_change():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_roster(["A", "B", "C", "X"])
    a, b, c = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 60), ("C", 110)))
    t = _drive(race, [a, b, c], [50] * 3, 0.0, 60)
    race.retire("C", True, t)
    race.estimate("X", "B", 1.0, t)
    for car in (a, b):
        car.box = True
    t = _drive(race, [a, b, c], [None, None, 50], t, 3)
    for car in (a, b):
        car.along = -5.0
    t = _drive(race, [a, b, c], [None, None, 50], t, 3)
    for car in (a, b):
        car.box = False
    t = _drive(race, [a, b, c], [40, 40, 50], t, 5)
    st = race.standings(t)
    rows = {r["entry"]: r for r in st["entries"]}
    assert st["lobby"] == 2 and rows["A"]["lobby"] == rows["B"]["lobby"] == 2, rows
    assert not rows["A"]["changing"] and not rows["B"]["changing"] and not rows["C"]["changing"], \
        f"every team that can change has changed, a retired car changes nothing: {rows}"


def t_a_retired_car_still_sending_does_not_hold_back_the_finish():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b, c = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90)))
    t = _drive(race, [a, b, c], [40] * 3, 0.0, 12)
    race.retire("C", True, t)
    t = _drive(race, [a, b, c], [40] * 3, t, 2 * L / 40 + 3)
    assert race.standings(t)["state"] == "finished", race.standings(t)["state"]


def t_a_retired_car_does_not_level_a_neutralised_restart():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    db = _row(race, "B", t)["distance_m"]
    race.retire("A", True, t)
    race.red_flag(t, "neutralise")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3.1)
    b.box = False
    t = _drive(race, [a, b], [None, 40], t, 1)
    assert abs(_row(race, "B", t)["distance_m"] - (db + 40)) < 10, \
        f"B restarts from its own distance, not the retired car's: {db} {_row(race, 'B', t)}"


def t_a_rejoin_before_the_leader_stops_starts_at_the_leaders_distance_then():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    out = Car(race, "R", "r1", L - 12, "Rex")
    lead, gone = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [out, lead, gone], [60, 50, 50], 0.0, 30)
    t = _drive(race, [out, lead], [60, 50], t, 30)
    race.retire("R", True, t)
    race.rejoin("B", True)
    back = Car(race, "B", "b2", L - 15, "Ben")
    t = _drive(race, [lead, back], [50, 40], t, 2)                     # lap 1 of the next lobby
    back.box = True
    t = _drive(race, [lead, back], [50, None], t, 3)
    back.box = False
    t = _drive(race, [lead, back], [50, 40], t, 1)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert abs(rb["distance_m"] - (ra["distance_m"] - 10)) < 15, \
        f"B joins at A's distance when it leaves the box, not R's: {ra} {rb}"


def t_corrections_reach_a_car_without_a_sender():
    race, _cars, t = _field()
    race.correct("X", 0.0, pit_stops=1)
    race.rejoin("X", True)
    rx = _row(race, "X", t)
    assert rx["pit_stops"] == 1 and rx["rejoin"] is True, f"a pit stop correction shows on a car without a sender: {rx}"


def t_a_parked_entry_can_be_estimated():
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "C"])
    a, b, c = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50), Car(race, "C", "c", L - 90)
    t = _drive(race, [a, b, c], [40] * 3, 0.0, 12, positions=lambda car: "ABC".index(car.entry) + 1)
    b.entry = "A"                                          # the producer moves B's only car to A
    t = _drive(race, [a, b, c], [40] * 3, t, rd.NO_DATA_S + 1)
    race.estimate("B", "C", 1.0, t)
    rb = _row(race, "B", t)
    assert rb["status"] == "est" and rb["distance_m"] is not None, rb


def _mid_lap_start():
    """Three cars cross the line and give the medoid; A and B, 200 m apart in mid lap,
    then start from where they are, so A's history begins ahead of B."""
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "Q1", "Q2", "Q3", "X"])
    qs = [Car(race, "Q%d" % i, "q%d" % i, L - 5 * i) for i in (1, 2, 3)]
    t = _drive(race, qs, [20] * 3, 0.0, 2)
    a, b = Car(race, "A", "a", 1.5 * L), Car(race, "B", "b", 1.5 * L - 200)
    t = _drive(race, qs + [a, b], [20, 20, 20, 40, 40], t, 1)
    return race, (a, b, *qs), t


def t_a_running_car_has_a_gap_before_the_car_ahead_has_history_there():
    race, cars, t = _mid_lap_start()
    rb = _row(race, "B", t)
    assert rb["status"] == "racing" and rb["gap_s"] is not None and abs(rb["gap_s"] - 5.0) < 0.5, \
        f"200 m at 40 m/s is about 5 s while A's history starts ahead of B: {rb}"
    assert rb["interval_s"] is not None and rb["gap_time_s"] is not None, rb


def t_a_start_hold_estimate_shows_its_reference_gap_plus_the_lag():
    race, cars, t = _mid_lap_start()
    race.estimate("X", "B", 30.0, t)
    rb, rx = _row(race, "B", t), _row(race, "X", t)
    lag = t - race._entries["B"].ts[0]
    assert rx["status"] == "est" and rx["gap_s"] is not None and abs(rx["gap_s"] - (rb["gap_s"] + lag)) < 0.05, \
        (rb, rx)


def t_class_positions_and_gaps_follow_the_class():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "H", "B": "G", "C": "G"})
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60), Car(race, "C", "c", L - 120)
    t = _drive(race, [a, b, c], [60, 30, 30], 0.0, L / 30 * 1.2)      # A laps both
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert rb["lapped"] == 1 and rb["class"] == "G", rb
    assert rb["class_pos"] == 1 and rb["class_gap_s"] == 0 and rb["class_lapped"] == 0, rb
    behind = (rb["distance_m"] - rc["distance_m"]) / 30
    assert rc["class_pos"] == 2 and rc["class_lapped"] == 0 and abs(rc["class_gap_s"] - behind) < 0.05, (behind, rc)
    assert abs(rc["class_interval_s"] - behind) < 0.05 and rb["class_interval_s"] is None, (rb, rc)
    ra = _row(race, "A", t)
    assert ra["class_pos"] == 1 and ra["class_gap_s"] == 0, ra


def t_a_class_count_shows_only_where_the_overall_count_shows():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_classes({"A": "H", "B": "G"})
    old_a, old_b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 60, "Ann")
    t = _drive(race, [old_a, old_b], [50, 40], 0.0, 3 * L / 50)
    race.set_stints(2, 9)
    t = _drive(race, [old_a, old_b], [50, 40], t, 2)
    assert race.standings(t)["class_counts"] == {"H": False, "G": False}, \
        f"before the final lobby's cars count, no class shows a count: {race.standings(t)['class_counts']}"
    old_a.box = old_b.box = True
    t = _drive(race, [old_a, old_b], [None, None], t, 3)
    new_a, new_b = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 60, "Bo")
    t = _drive(race, [new_a, new_b], [40, 40], t, 2)
    new_a.box = new_b.box = True
    t = _drive(race, [new_a, new_b], [None, None], t, 3)
    new_a.box = new_b.box = False
    t = _drive(race, [new_a, new_b], [50, 40], t, 20)
    st = race.standings(t)
    assert st["lap"]["count"] is not None and st["class_counts"] == {"H": True, "G": True}, \
        f"with the final lobby on the line every class shows its count: {st['lap']} {st['class_counts']}"
    single = rd.Race(TRACE, formation=False, finish_mode="laps")
    single.set_classes({"A": "H", "B": "G"})
    cars = [Car(single, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50))]
    t = _drive(single, cars, [40] * 2, 0.0, 12)
    assert single.standings(t)["class_counts"] == {"H": False, "G": False}, \
        "a single lobby without a lap count shows no class count either"
    single.lap_count = 20
    assert single.standings(t)["class_counts"] == {"H": True, "G": True}, "a single lobby with a count shows them"
    timed = rd.Race(TRACE, formation=False, finish_mode="time", lap_count=20)
    timed.set_classes({"A": "H", "B": "G"})
    cars = [Car(timed, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50))]
    t = _drive(timed, cars, [40] * 2, 0.0, 12)
    assert timed.standings(t)["class_counts"] == {"H": False, "G": False}, "a timed race shows no class count"
    plain = rd.Race(TRACE, formation=False)
    assert plain.standings(0.0)["class_counts"] == {}, "outside class mode there is none"


def t_a_car_lapped_in_its_class_keeps_the_time_to_its_class_leader():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "H", "B": "G", "C": "G"})
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 60), Car(race, "C", "c", L - 120)
    t = _drive(race, [a, b, c], [60, 40, 20], 0.0, L / 20 * 1.2)      # B laps C, A laps both
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert rc["class_lapped"] == 1 and rc["class_gap_s"] is None, rc
    behind = (rb["distance_m"] - rc["distance_m"]) / 40
    assert rc["class_gap_time_s"] is not None and abs(rc["class_gap_time_s"] - behind) < 0.2, \
        f"a car lapped in its class keeps the time its class leader took to its distance: {behind} {rc}"
    assert rb["class_gap_time_s"] == 0 and _row(race, "A", t)["class_gap_time_s"] == 0, (rb, _row(race, "A", t))
    assert rc["class_interval_s"] is None and rc["class_interval_time_s"] is not None \
        and abs(rc["class_interval_time_s"] - behind) < 0.2, \
        f"a car a lap behind the class car ahead keeps the exact interval: {behind} {rc}"
    assert rb["class_interval_time_s"] is None, f"a class leader has no interval: {rb}"


def _class_flag_race(class_laps):
    """H's A takes the flag on lap 3 of 3; G's B (40 m/s) and C (35 m/s) run on."""
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=3)
    race.set_classes({"A": "H", "B": "G", "C": "G"})
    race.set_class_laps(class_laps)
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 30), ("C", 50))]
    return race, cars


def t_a_class_lap_stops_at_its_class_count_once_the_flag_is_out():
    race, cars = _class_flag_race({"G": 1, "H": 1})
    t = _drive(race, cars, [60, 40, 35], 0.0, 3 * L / 60 - 1)
    st = race.standings(t)
    assert st["state"] == "racing" and st["class_lap"]["G"] == 2, \
        f"before the flag a class lap may pass its count: {st['class_lap']}"
    t = _drive(race, cars, [60, 40, 35], t, 2)
    st = race.standings(t)
    assert st["state"] == "finishing" and st["class_lap"]["G"] == 1, \
        f"after the flag a class lap never passes its class count: {st['state']} {st['class_lap']}"
    assert st["class_lap"]["H"] == 3, f"the first class follows the overall count, not a saved one: {st['class_lap']}"
    plain, plain_cars = _class_flag_race({})
    t = _drive(plain, plain_cars, [60, 40, 35], 0.0, 3 * L / 60 + 1)
    other = plain.standings(t)
    assert other["class_lap"]["G"] == 2 == _row(plain, "B", t)["laps"] and _row(plain, "B", t)["finished"], \
        f"without a class count the finished class leader reads its own race laps: {other['class_lap']}"
    assert [r["finished"] for r in st["entries"]] == [r["finished"] for r in other["entries"]], \
        "a class count never finishes a car"


def t_each_class_reads_its_own_lap_of_the_lobby():
    race, cars = _class_flag_race({})
    t = _drive(race, cars, [60, 40, 35], 0.0, 2 * L / 60 + 1)
    st = race.standings(t)
    assert st["class_lobby_lap"] == {"H": 3, "G": 2}, \
        f"each class's highest GT7 counter, not the lobby's: {st['class_lobby_lap']} {st['lobby_lap']}"


def t_a_class_count_reads_race_laps_like_the_overall_one():
    race = rd.Race(TRACE, formation=True, finish_mode="laps", lap_count=4)
    race.set_classes({"A": "H", "B": "G"})
    race.set_class_laps({"G": 3})
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 30))]
    t = _drive(race, cars, [60, 40], 0.0, 4 * L / 60 + 1)
    st = race.standings(t)
    assert st["state"] == "finishing" and st["class_count"] == {"H": 3, "G": 2}, \
        f"GT7's counts less the formation lap: {st['class_count']}"
    assert st["class_lap"] == {"H": 3, "G": 2}, f"each class lap in race laps, capped: {st['class_lap']}"


def t_a_lap_count_of_one_never_reads_zero():
    race = rd.Race(TRACE, formation=True, finish_mode="laps", lap_count=1)
    race.set_classes({"A": "H", "B": "G"})
    race.set_class_laps({"G": 1})
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 30))]
    t = _drive(race, cars, [60, 40], 0.0, L / 60 + 1)
    st = race.standings(t)
    assert st["lap"]["count"] == 1 and st["class_count"]["G"] == 1, \
        f"a race of one lap reads 1, not 0 / 0: {st['lap']} {st['class_count']}"


def t_a_finisher_with_fewer_laps_reads_lapped_overall_and_in_its_class():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=6)
    pack = ["G%d" % i for i in range(1, 9)]
    race.set_classes({"X": "H", **{e: "G" for e in pack}})
    race.set_class_laps({"G": 5})
    cars = [Car(race, e, e.lower(), L - 10 - 7 * i) for i, e in enumerate(["X"] + pack)]
    t = _drive(race, cars, [60, 50.5, 50.4, 50.3, 50.2, 50.1, 49.9, 49.8, 49.7], 0.0, 6 * L / 49 + 20)
    st = race.standings(t)
    rows = st["entries"]
    assert st["state"] == "finished" and st["class_lap"]["G"] == 5, (st["state"], st["class_lap"])
    lead_g = next(r for r in rows if r["class"] == "G" and r["class_pos"] == 1)
    short = [r for r in rows if r["class"] == "G" and r["laps"] < lead_g["laps"]]
    assert short and any(r["distance_m"] % L > lead_g["distance_m"] % L for r in short), \
        "a lapped finisher crossed its line further past it than the class leader did"
    for r in rows:
        down = rows[0]["laps"] - r["laps"]
        assert r["lapped"] == down and (r["gap_s"] is None) == bool(down), \
            f"{r['entry']} finished {down} lap(s) down overall: {r}"
        down = lead_g["laps"] - r["laps"] if r["class"] == "G" else 0
        assert r["class_lapped"] == down and (r["class_gap_s"] is None) == bool(down), \
            f"{r['entry']} finished {down} lap(s) down in its class, the class count notwithstanding: {r}"


def t_an_estimated_car_finished_a_lap_down_reads_lapped_overall_and_in_its_class():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    race.set_classes({"A": "H", "B": "G", "C": "G", "D": "G"})
    a, b, c, d = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90), ("D", 170)))
    t = _drive(race, [a, b, c, d], [45, 40, 40, 40], 0.0, 40)
    t = _drive(race, [a, b, d], [45, 40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("C", "B", 20.0, t)
    for _ in range(4):                                     # the estimate moves on each standings read
        t = _drive(race, [a, b, d], [45, 40, 40], t, L / 80)
        race.standings(t)
    assert all(_row(race, e, t)["finished"] for e in "ABD"), race.standings(t)
    race.finish(t)
    rb, rc = _row(race, "B", t), _row(race, "C", t)
    assert rc["status"] == "est" and rc["laps"] == rb["laps"] - 1 \
        and rc["distance_m"] % L > rb["distance_m"] % L, (rb, rc)
    assert rc["lapped"] == 1 and rc["gap_s"] is None, f"C finished a lap down overall: {rc}"
    assert rc["class_lapped"] == 1 and rc["class_gap_s"] is None, f"C finished a lap down in its class: {rc}"


def t_a_hidden_class_count_never_caps_the_class_lap():
    race = rd.Race(TRACE, formation=False, finish_mode="time")
    race.set_classes({"A": "H", "B": "G", "C": "G"})
    race.set_class_laps({"G": 1})
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 30), ("C", 50))]
    t = _drive(race, cars, [60, 40, 35], 0.0, 3 * L / 60 - 1)
    race.final_lap(t)
    t = _drive(race, cars, [60, 40, 35], t, 2)
    st = race.standings(t)
    assert st["state"] == "finishing" and st["class_counts"]["G"] is False, (st["state"], st["class_counts"])
    assert st["class_lap"]["G"] == 2 == _row(race, "B", t)["laps"], \
        f"a class count that does not show caps nothing below the class leader's laps: {st['class_lap']}"


def t_an_entry_without_a_class_forms_its_own_group():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "H", "B": "G"})
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90))]
    t = _drive(race, cars, [40] * 3, 0.0, 12)
    st = race.standings(t)
    assert st["classes"] == ["H", "G", ""], st["classes"]
    rc = _row(race, "C", t)
    assert rc["class"] == "" and rc["class_pos"] == 1 and rc["class_gap_s"] == 0, rc


def t_the_unclassified_group_stays_last_when_it_leads():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"B": "G", "C": "H"})
    cars = [Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90))]
    t = _drive(race, cars, [40] * 3, 0.0, 12)
    assert race.standings(t)["classes"] == ["G", "H", ""], race.standings(t)["classes"]


def t_one_named_class_and_blank_cells_is_no_class_mode():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "GT3", "B": ""})
    race.set_roster(["A", "B", "X"])
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 12)
    st = race.standings(t)
    assert st["classes"] == [], f"blank Class cells never make a second class: {st['classes']}"
    assert all(r["class"] is None and r["class_pos"] is None for r in st["entries"]), st["entries"]


def t_one_class_leaves_the_rows_unchanged():
    for classes in ({"A": "GT3", "B": "GT3", "X": "GT3"}, {}, {"A": "", "B": ""}):
        race = rd.Race(TRACE, formation=False)
        race.set_classes(classes)
        race.set_roster(["A", "B", "X"])
        a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
        t = _drive(race, [a, b], [40, 40], 0.0, 12)
        st = race.standings(t)
        assert st["classes"] == [], (classes, st["classes"])
        for r in st["entries"]:
            assert r["class"] is None and r["class_pos"] is None and r["class_gap_s"] is None \
                and r["class_interval_s"] is None and r["class_lapped"] is None \
                and r["class_gap_time_s"] is None and r["class_interval_time_s"] is None, (classes, r)


def t_the_fastest_lap_is_kept_per_class():
    race = rd.Race(TRACE, formation=True)
    race.set_classes({"A": "H", "B": "G"})
    a, b = Car(race, "A", "a", L - 60, "Lena"), Car(race, "B", "b", L - 15, "Marco")
    _drive(race, [a, b], [50, 60], 0.0, 3 * L / 50 + 2)       # B leads and sets the faster laps first
    fa, fb = race.fastest_by_class.get("H"), race.fastest_by_class.get("G")
    assert fa and fa["entry"] == "A" and fa["driver"] == "Lena" and abs(fa["ms"] - L / 50 * 1000) < 150, fa
    assert fb and fb["entry"] == "B" and abs(fb["ms"] - L / 60 * 1000) < 150, fb
    assert race.fastest == fb, race.fastest


def t_a_rejected_lap_sets_no_class_fastest_lap():
    race = rd.Race(TRACE, formation=False)
    race.set_classes({"A": "H", "B": "G"})
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, L / 50 - 2)
    a.forge = 1000
    _drive(race, [a], [50], t, 5)
    assert race.fastest_by_class == {}, race.fastest_by_class


def t_retired_and_no_sender_cars_hold_a_class_place_but_no_class_gap():
    race, (a, b, c, d), t = _retire_field()
    race.set_classes({"A": "H", "C": "H", "B": "G", "D": "G", "X": "G"})
    race.retire("B", True, t)
    t = _drive(race, [a, b, c, d], [40] * 4, t, 3)
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    assert [rows[e]["class_pos"] for e in "DXB"] == [1, 2, 3], rows
    assert rows["D"]["class_gap_s"] == 0 and rows["D"]["class_interval_s"] is None, \
        f"a retired car is no class reference: {rows['D']}"
    for e in "XB":
        assert rows[e]["class_gap_s"] is None and rows[e]["class_interval_s"] is None \
            and rows[e]["class_lapped"] is None and rows[e]["class_gap_time_s"] is None \
            and rows[e]["class_interval_time_s"] is None, rows[e]
    assert abs(rows["C"]["class_gap_s"] - 2.0) < 0.05, rows["C"]


def t_an_estimated_car_takes_its_class_gap_from_its_reference():
    race, (a, b), t = _field()
    race.set_classes({"A": "H", "B": "G", "X": "G"})
    race.estimate("X", "B", 1.0, t)
    t = _drive(race, [a, b], [40, 40], t, 5)
    rx = _row(race, "X", t)
    assert rx["status"] == "est" and rx["class_pos"] == 2 and rx["class_lapped"] == 0, rx
    assert abs(rx["class_gap_s"] - 1.0) < 0.02 and abs(rx["class_interval_s"] - 1.0) < 0.02, rx
    assert rx["class_gap_time_s"] is not None and abs(rx["class_gap_time_s"] - 1.0) < 0.02, \
        f"the exact class gap follows the reference too: {rx}"
    assert rx["class_interval_time_s"] is not None and abs(rx["class_interval_time_s"] - 1.0) < 0.02, \
        f"the exact class interval follows the reference too: {rx}"


def t_an_estimated_class_leader_behind_another_class_leads_its_class():
    race = rd.Race(TRACE, formation=False)
    race.set_roster(["A", "B", "C", "X"])
    race.set_classes({"A": "H", "B": "H", "C": "G", "X": "G"})
    a, b, c = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50), Car(race, "C", "c", L - 170)
    t = _drive(race, [a, b, c], [40, 40, 40], 0.0, 12)
    race.estimate("X", "B", 1.0, t)
    t = _drive(race, [a, b, c], [40, 40, 40], t, 5)
    rx, rc = _row(race, "X", t), _row(race, "C", t)
    assert rx["class_pos"] == 1 and rx["class_gap_s"] == 0 and rx["class_lapped"] == 0 \
        and rx["class_interval_s"] is None, rx
    assert rc["class_pos"] == 2 and abs(rc["class_gap_s"] - 2.0) < 0.05 \
        and abs(rc["class_interval_s"] - 2.0) < 0.05, rc


def _quiet_a(seconds=1.0, **kw):
    """A, B, C and D at 40 m/s, A one second ahead of B; A's sender stops and Race
    Control puts it `seconds` ahead of B."""
    race = rd.Race(TRACE, formation=False, **kw)
    a, b, c, d = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90), ("D", 170)))
    t = _drive(race, [a, b, c, d], [40, 40, 40, 40], 0.0, 5)
    t = _drive(race, [b, c, d], [40, 40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("A", "B", seconds, t, ahead=True)
    return race, (a, b, c, d), t


def t_an_estimate_ahead_puts_a_quiet_leader_in_front_of_its_reference():
    race, (a, b, c, d), t = _quiet_a()
    t = _drive(race, [b, c, d], [40, 40, 40], t, 30)
    snap = race.standings(t)
    ra, rb, rc, rd_ = (_row(race, e, t) for e in "ABCD")
    assert ra["status"] == "est" and abs(ra["distance_m"] - (rb["distance_m"] + 40)) < 3, \
        f"A is where B will be in a second: {ra['distance_m']} vs {rb['distance_m']}"
    assert [r["entry"] for r in snap["entries"]] == ["A", "B", "C", "D"], snap["entries"]
    assert ra["gap_s"] == 0 and ra["gap_time_s"] == 0.0 and ra["interval_s"] is None, ra
    assert abs(rb["gap_s"] - 1.0) < 0.02 and abs(rb["gap_time_s"] - 1.0) < 0.02, rb
    assert abs(rb["interval_s"] - 1.0) < 0.02 and abs(rb["interval_time_s"] - 1.0) < 0.02, rb
    assert abs(rc["gap_s"] - 2.0) < 0.05 and abs(rc["gap_time_s"] - 2.0) < 0.05, \
        f"C's gap is its gap to B plus the seconds: {rc}"
    assert abs(rd_["gap_time_s"] - 4.0) < 0.05 and abs(rd_["interval_time_s"] - 2.0) < 0.05, rd_
    assert ra["estimate"] == {"ref": "B", "seconds": 1.0, "ahead": True, "frozen": False}, ra["estimate"]
    assert snap["lap"]["leader"] == math.floor(ra["distance_m"] / L) + 1, snap["lap"]


def t_an_estimated_car_ahead_moves_on_the_map_ahead_of_its_reference():
    race, (a, b, c, d), t = _quiet_a()
    t = _drive(race, [b, c, d], [40, 40, 40], t, 30)
    ra = _row(race, "A", t)
    x, z = _pos(b.along + 40)
    assert math.hypot(ra["x"] - x, ra["z"] - z) < 5, f"A's dot runs a second ahead of B: {(ra['x'], ra['z'])}"


def t_an_estimate_ahead_adds_the_distance_the_reference_covered_in_the_seconds():
    race, (a, b, c, d), t = _quiet_a(seconds=2.0)
    t = _drive(race, [b, c, d], [60, 60, 60], t, 10)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert abs(ra["distance_m"] - (rb["distance_m"] + 120)) < 3, \
        f"two seconds of B's own recent pace: {ra['distance_m']} vs {rb['distance_m']}"


def t_an_estimate_ahead_before_the_history_covers_the_seconds_uses_what_it_has():
    race, _cars, t = _quiet_a()
    race.clear_estimate("A")
    race.estimate("A", "B", 3000.0, t, ahead=True)
    ent = race._entries["B"]
    first_t, first_d = ent.ts[0], ent.ds[0]
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert abs(ra["distance_m"] - (2 * rb["distance_m"] - first_d)) < 0.1, (ra, rb, first_d)
    assert abs(rb["gap_time_s"] - (t - first_t)) < 0.02, f"B's gap is the time its history covers: {rb}"


def t_an_estimate_ahead_of_zero_seconds_wins_the_tie():
    race, (a, b, c, d), t = _quiet_a(seconds=0.0)
    t = _drive(race, [b, c, d], [40, 40, 40], t, 2)
    assert _order(race, t)[:2] == ["A", "B"], _order(race, t)


def t_an_estimate_ahead_can_place_a_car_in_the_middle_of_the_field():
    race, (a, b, c, d), t = _quiet_c()
    race.clear_estimate("C")
    race.estimate("C", "D", 1.0, t, ahead=True)
    t = _drive(race, [a, b, d], [40, 40, 40], t, 10)
    rc, rd_ = _row(race, "C", t), _row(race, "D", t)
    assert _order(race, t) == ["A", "B", "C", "D"], _order(race, t)
    assert abs(rc["gap_s"] - (rd_["gap_s"] - 1.0)) < 0.02, (rc, rd_)
    assert abs(rd_["interval_s"] - 1.0) < 0.02 and abs(rd_["interval_time_s"] - 1.0) < 0.02, rd_


def t_an_estimate_ahead_holds_under_a_red_flag():
    race, (a, b, c, d), t = _quiet_a()
    t = _drive(race, [b, c, d], [40, 40, 40], t, 5)
    race.red_flag(t, "keep")
    held = _row(race, "A", t)["distance_m"]
    t = _drive(race, [b, c, d], [40, 40, 40], t, 10)
    assert _row(race, "A", t)["distance_m"] == held, "no movement under a red flag"
    assert abs(race._entries["A"].frozen - held) < 0.5, "the restart anchor is the estimate"


def _until_finished(race, cars, entry, t, limit):
    end = t + limit
    while not _row(race, entry, t)["finished"]:
        assert t < end, f"{entry} never takes the flag: {race.standings(t)['entries']}"
        t = _drive(race, cars, [40] * len(cars), t, 0.1)
    return t


def t_an_estimated_leader_never_blocks_the_flag():
    race, (a, b, c, d), t = _quiet_a(finish_mode="laps", lap_count=2)
    t = _until_finished(race, [b, c, d], "B", t, 2 * L / 40)
    dist = _row(race, "B", t)["distance_m"]
    assert 2 * L - rd.SNAP_M <= dist < 2 * L + 10, f"B takes the flag at its crossing of the count: {dist}"
    t = _until_finished(race, [b, c, d], "D", t, 10)
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "B", "C", "D"], f"A keeps its estimated place: {rows}"
    assert not rows[0]["finished"] and rows[0]["status"] == "est", "the estimate takes no flag by itself"


def t_an_estimated_leader_never_blocks_the_flag_in_the_final_lobby():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_stints(1, 2)
    a, b, c = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90)))
    t = _drive(race, [a, b, c], [40, 40, 40], 0.0, 5)
    t = _drive(race, [b, c], [40, 40], t, rd.NO_DATA_S + 1)
    race.estimate("A", "B", 1.0, t, ahead=True)
    assert race.standings(t)["lap"]["count"] == 2, "the header keeps the final lobby's count"
    t = _until_finished(race, [b, c], "B", t, 2 * L / 40)
    assert b.lap() == 3, f"B takes the flag past the lobby count: {b.lap()}"
    t = _until_finished(race, [b, c], "C", t, 10)
    assert _order(race, t) == ["A", "B", "C"], _order(race, t)


def t_an_estimate_ahead_keeps_its_place_when_a_car_between_takes_the_flag():
    race, (a, b, c, d), t = _quiet_c(finish_mode="laps", lap_count=2)
    race.clear_estimate("C")
    race.estimate("C", "D", 4.5, t, ahead=True)
    t = _drive(race, [a, b, d], [40, 40, 40], t, 1)
    assert _order(race, t) == ["C", "A", "B", "D"], _order(race, t)
    t = _until_finished(race, [a, b, d], "A", t, 2 * L / 40)
    assert _order(race, t) == ["C", "A", "B", "D"], f"C stays ahead of A after A's flag: {_order(race, t)}"


def t_an_estimate_ahead_places_a_never_seen_car_in_the_lead():
    race, (a, b), t = _field()
    race.estimate("X", "A", 1.0, t, ahead=True)
    t = _drive(race, [a, b], [40, 40], t, 5)
    snap = race.standings(t)
    rx, ra, rb = (_row(race, e, t) for e in "XAB")
    assert _order(race, t) == ["X", "A", "B"] and rx["status"] == "est", snap["entries"]
    assert abs(ra["gap_s"] - 1.0) < 0.02 and abs(rb["gap_s"] - 2.0) < 0.05, (ra, rb)
    assert snap["lap"]["leader"] is not None, f"the header reads the estimated leader's lap: {snap['lap']}"


def t_a_never_seen_estimated_leader_keeps_the_final_lobby_header():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_roster(["A", "B", "X"])
    race.set_stints(1, 3)
    a, b = Car(race, "A", "a", L - 10), Car(race, "B", "b", L - 50)
    t = _drive(race, [a, b], [40, 40], 0.0, 12)
    race.estimate("X", "A", 1.0, t, ahead=True)
    snap = race.standings(t)
    assert _order(race, t)[0] == "X" and snap["lap"] == {"leader": _row(race, "A", t)["laps"] + 1, "count": 3}, \
        f"the header reads the race lap; a final lobby that started with the race counts race laps: {snap['lap']}"

def t_an_estimated_leader_past_the_count_never_lifts_the_lap_header_past_it():
    race, (a, b, c, d), t = _quiet_a(seconds=2.0, finish_mode="laps", lap_count=2)
    seen = []
    while not _row(race, "B", t)["finished"]:
        t = _drive(race, [b, c, d], [40, 40, 40], t, 0.1)
        snap = race.standings(t)
        if snap["state"] == "racing" and _row(race, "A", t)["distance_m"] >= 2 * L:
            seen.append(snap["lap"]["leader"])
    assert seen and set(seen) == {2}, f"the header stays on the count before the flag: {sorted(set(seen))}"


def t_an_estimated_class_leader_never_lifts_its_class_header_past_the_class_count():
    race, (a, b, c, d), t = _quiet_c(finish_mode="laps", lap_count=5)
    race.set_classes({"A": "H", "B": "H", "C": "G", "D": "G"})
    race.set_class_laps({"G": 1})
    race.clear_estimate("C")
    race.estimate("C", "D", 2.0, t, ahead=True)
    seen = set()
    while _row(race, "D", t)["distance_m"] < L:
        t = _drive(race, [a, b, d], [40, 40, 40], t, 0.5)
        if _row(race, "C", t)["distance_m"] >= L:
            seen.add(race.standings(t)["class_lap"]["G"])
    assert seen == {1}, f"the class header stays on its count before the flag: {seen}"


def t_an_estimated_leader_ahead_of_a_lapped_reference_still_sets_every_gap():
    race = rd.Race(TRACE, formation=False)
    a, b, c, d = (Car(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 50), ("C", 90), ("D", 170)))
    t = _drive(race, [a, b, c, d], [40, 40, 40, 40], 0.0, 120)
    t = _drive(race, [b, c, d], [40, 40, 40], t, rd.NO_DATA_S + 1)
    race.correct("D", -L)                                   # D a lap down: its gap_s is empty
    race.estimate("A", "D", 82.5, t, ahead=True)
    t = _drive(race, [b, c, d], [40, 40, 40], t, 5)
    rb, rc, rd_ = (_row(race, e, t) for e in "BCD")
    assert _order(race, t) == ["A", "B", "C", "D"] and rd_["gap_s"] is None, (_order(race, t), rd_)
    assert abs(rb["gap_s"] - 0.97) < 0.1 and abs(rc["gap_s"] - 1.97) < 0.1, \
        f"the gaps count from the estimated leader, not from B: {rb['gap_s']} {rc['gap_s']}"
    assert abs(rb["gap_time_s"] - 0.97) < 0.1, rb

# -- a pit-lane finish (#1263) -------------------------------------------------------
HAIRPIN_M = 200.0
# The reference line starts past a hairpin behind the finish line and closes over it with a chord.
STEP_TRACE = [{"d": p["d"] - HAIRPIN_M, "x": p["x"], "z": p["z"]} for p in TRACE if p["d"] >= HAIRPIN_M]
CHORD_M = math.dist((STEP_TRACE[-1]["x"], STEP_TRACE[-1]["z"]), (STEP_TRACE[0]["x"], STEP_TRACE[0]["z"]))


def _spa_pos(station, pit):
    """The real path: past the line a hairpin bulges up to 150 m outside the reference
    line's chord; the pit lane runs 25 m outside the line and cuts across the hairpin."""
    a = 2 * math.pi * (station % L) / L
    into = station % L
    r = R + (25.0 if pit else 150.0 * math.sin(math.pi * into / HAIRPIN_M) if into < HAIRPIN_M else 0.0)
    return r * math.cos(a), r * math.sin(a)


class PitCar(Car):
    """GT7 in a race: the counter reads 1 on the grid, steps when the car crosses the line
    on track, and in the pit lane where `_go` says (the line runs through the boxes)."""

    def __init__(self, race, entry, conn, grid_s):
        super().__init__(race, entry, conn, grid_s)
        self.counter = 1

    def send(self, t, position=None):
        x, z = _spa_pos(self.along, self.box)
        sample = {
            "t": t, "lap": self.counter, "x": x, "z": z, "speed_kmh": self.speed * 3.6,
            "race_position": position, "on_track": True, "paused": False, "loading": False,
            "last_ms": -1, "fuel_l": 50.0}
        if self.box != getattr(self, "_boxed", False):
            self.race.update(self.entry, self.conn, self.name, dict(sample, t=t - 0.5 / HZ, loading=True, speed_kmh=60.0))
        self._boxed = self.box
        self.race.update(self.entry, self.conn, self.name, sample)


def _go(race, car, t, seconds, v, pit=False, step_after=None, seen=None):
    """`car` for `seconds` at v m/s (0 stands), in the pit lane when `pit`. GT7's counter
    steps at a line crossing on track, or in the pit lane after `step_after` seconds."""
    car.box = pit
    for i in range(int(round(seconds * HZ))):
        t += 1.0 / HZ
        before = car.along
        car.speed = v
        car.along += v / HZ
        if not pit and (before >= 0 or car.counter == 0) and math.floor(car.along / L) > math.floor(before / L):
            car.counter += 1
        if step_after is not None and i == int(step_after * HZ):
            car.counter += 1
        car.send(t)
        if seen is not None:
            seen.append((t, v, car.counter, _row(race, car.entry, t)))
    return t


def _spa_race(multi_lobby):
    """Four laps alone, formation lap off, with two pit visits: the first stops short in
    the pit lane where the counter steps, then in the box; the second's counter steps while
    the car stands in the box."""
    race = rd.Race(STEP_TRACE, formation=False, multi_lobby=multi_lobby)
    car, seen = PitCar(race, "A", "a", L - 20), []
    t = _go(race, car, 0.0, 2, 0, seen=seen)                                   # on the grid
    t = _go(race, car, t, (L - 300 + 20) / 50, 50, seen=seen)                  # lap 1
    t = _go(race, car, t, 150 / 15, 15, pit=True, seen=seen)                   # into the pit lane
    t = _go(race, car, t, 7, 0, pit=True, step_after=3, seen=seen)            # stands where the line runs
    t = _go(race, car, t, 50 / 15, 15, pit=True, seen=seen)
    t = _go(race, car, t, 30, 0, pit=True, seen=seen)                          # the box
    t = _go(race, car, t, 350 / 15, 15, pit=True, seen=seen)                   # out past the line
    t = _go(race, car, t, (2 * L - 300 - car.along) / 50, 50, seen=seen)       # lap 2, then lap 3 to the pit
    t = _go(race, car, t, L / 50, 50, seen=seen)
    t = _go(race, car, t, 200 / 15, 15, pit=True, seen=seen)
    t = _go(race, car, t, 60, 0, pit=True, step_after=30, seen=seen)          # the counter steps in the box
    t = _go(race, car, t, 350 / 15, 15, pit=True, seen=seen)
    t = _go(race, car, t, (4 * L + 100 - car.along) / 50, 50, seen=seen)       # lap 4 over the line
    return race, car, t, seen


def t_a_pit_lane_finish_counts_every_lap_once_without_a_jump():
    for multi in (False, True):
        race, car, t, seen = _spa_race(multi)
        assert car.counter == 5, f"the drive completes GT7's four laps: {car.counter}"
        first = next((t_ for t_, _v, _c, r in seen if r["distance_m"] is not None), None)
        assert first is not None and first <= 2 + (20 + HAIRPIN_M) / 50 + 0.2, \
            f"lap 1 counts once the car passes the reference line's start ({multi}): {first}"
        laps = [r["laps"] for *_x, r in seen]
        assert all(b >= a for a, b in zip(laps, laps[1:], strict=False)), \
            f"the lap count never steps back ({multi}): {[l for i, l in enumerate(laps) if not i or l != laps[i - 1]]}"
        assert laps[-1] == 4, f"four laps driven, four counted ({multi}): {laps[-1]}"
        jumps = []
        for (t0, _v0, _c0, r0), (t1, v1, c1, r1) in zip(seen, seen[1:], strict=False):
            if r0["distance_m"] is None:
                continue
            step = r1["distance_m"] - r0["distance_m"]
            if not -1.0 <= step <= v1 * (t1 - t0) + 5.0:
                jumps.append((round(t1, 1), round(step), c1))
        assert len(jumps) == 1 and abs(jumps[0][1] - CHORD_M) < 10 and jumps[0][2] == 3, \
            f"only the first crossing on track moves the count onto its own line, by the chord ({multi}): {jumps}"
        assert seen[-1][3]["pit_stops"] == 2, f"two pit visits ({multi}): {seen[-1][3]['pit_stops']}"


def t_every_car_on_a_grid_that_reads_lap_one_counts_from_the_line():
    race = rd.Race(TRACE, formation=False)
    cars = [PitCar(race, e, e.lower(), L - g) for e, g in (("A", 10), ("B", 30), ("C", 50))]
    t = _drive(race, cars, [0, 0, 0], 0.0, 1)
    assert all(_row(race, e, t)["status"] == "waiting" for e in "ABC"), \
        "on the grid before the reference line's start a car may stand or roll: it waits"
    t = _drive(race, cars, [40, 40, 40], t, 5)
    assert all(abs(_row(race, c.entry, t)["distance_m"] - c.along) < 5 for c in cars), \
        [(_row(race, c.entry, t)["distance_m"], c.along) for c in cars]
    assert _order(race, t) == ["A", "B", "C"] and abs(_row(race, "C", t)["gap_s"] - 1.0) < 0.1, \
        (_order(race, t), _row(race, "C", t)["gap_s"])


def t_a_red_flag_on_lap_one_restarts_cars_that_never_crossed_the_line():
    race = rd.Race(STEP_TRACE, formation=False)
    old = [PitCar(race, e, e.lower() + "1", L - g) for e, g in (("A", 10), ("B", 30))]
    t = _drive(race, old, [40, 40], 0.0, 20)
    lead = _row(race, "A", t)["distance_m"]
    race.red_flag(t, "keep")
    new = [PitCar(race, e, e.lower() + "2", L - 300 - 20 * i) for i, e in enumerate("AB")]
    for car in new:
        car.box = True
    t = _drive(race, new, [None, None], t, 3)
    for car in new:
        car.box = False
    t = _drive(race, new, [40, 40], t, 3)
    rows = {e: _row(race, e, t) for e in "AB"}
    assert all(r["status"] == "racing" and r["distance_m"] is not None
               and abs(r["distance_m"] - lead - 120) < 15 for r in rows.values()), \
        f"each car resumes from the keep anchor without a line of its own: {lead} {rows}"
    race.release(t)
    seen = []
    _go(race, new[0], t, (L + 200 - new[0].along) / 40, 40, seen=seen)
    steps = [b[3]["distance_m"] - a[3]["distance_m"] for a, b in zip(seen, seen[1:], strict=False)]
    assert new[0].counter == 2 and all(0 <= d <= 4 + 5 for d in steps), \
        f"its first crossing moves the line, not a distance counted from the anchor: {min(steps)} {max(steps)}"


def t_a_counter_step_while_standing_in_the_box_moves_nothing():
    race = rd.Race(TRACE, formation=False)
    car = PitCar(race, "A", "a", L - 20)
    car.counter = 0                                                 # counts from its own crossing
    t = _go(race, car, 0.0, (2 * L - 120) / 50, 50)
    t = _go(race, car, t, 40 / 15, 15, pit=True)
    seen = []
    t = _go(race, car, t, 90, 0, pit=True, step_after=10, seen=seen)
    dist = {r["distance_m"] for *_x, r in seen}
    assert len(dist) == 1 and {r["laps"] for *_x, r in seen} == {1}, \
        f"standing in the box the distance and the laps stay: {sorted(dist)[:2]}..{sorted(dist)[-1:]}"
    t = _go(race, car, t, 300 / 15, 15, pit=True, seen=seen)
    _go(race, car, t, 40, 50, seen=seen)
    laps = [r["laps"] for *_x, r in seen]
    assert all(b >= a for a, b in zip(laps, laps[1:], strict=False)) and laps[-1] == 2, \
        f"out of the box past the line the count goes on, never back: {sorted(set(laps))}"


def t_only_a_crossing_on_track_marks_the_line():
    race = rd.Race(TRACE, formation=True)
    car = PitCar(race, "A", "a", L - 20)
    car.counter = 0
    t = _go(race, car, 0.0, 1, 0)
    t = _go(race, car, t, 2, 0, step_after=1)                       # the race loads: 0 -> 1 standing
    assert race._cars["a"].line_s is None, "a step while standing is no crossing"
    t = _go(race, car, t, (L - 200 + 20) / 50, 50)
    t = _go(race, car, t, 100 / 15, 15, pit=True, step_after=2)     # 1 -> 2 in the pit lane
    assert race._cars["a"].line_s is None, "a step in the pit lane is no crossing"
    t = _go(race, car, t, 150 / 15, 15, pit=True)
    _go(race, car, t, L / 50, 50)                               # 2 -> 3 on the line
    s = race._cars["a"].line_s
    assert s is not None and race._circ(s, 0.0) < 10, f"the crossing on track marks the line: {s}"
    off = rd.Race(TRACE, formation=True)
    x, z = _pos(L / 2)
    for i, (lap, on) in enumerate(((-1, True), (0, True), (1, False))):
        off.update("B", "b", "Driver", {"t": 0.1 * (i + 1), "lap": lap, "x": x + 0.5 * i, "z": z,
                                        "speed_kmh": 150.0, "on_track": on})
    assert off._cars["b"].line_s is None, "a replay or a step onto lap 0 marks no line"


def t_a_car_that_does_not_count_yet_shows_waiting_not_box():
    race = rd.Race(TRACE, formation=True)
    car = PitCar(race, "A", "a", L - 20)
    t = _go(race, car, 0.0, (L - 200 + 20) / 50, 50)                # the formation lap
    t = _go(race, car, t, 50 / 15, 15, pit=True)
    t = _go(race, car, t, 6, 0, pit=True)
    row = _row(race, "A", t)
    assert row["distance_m"] is None and row["status"] == "waiting", row


# -- review findings (#1263) ---------------------------------------------------------
def _rotated(start_m):
    """TRACE starting `start_m` past the finish line."""
    n = 720
    return [{"d": L * i / n, "x": R * math.cos(2 * math.pi * (start_m + L * i / n) / L),
             "z": R * math.sin(2 * math.pi * (start_m + L * i / n) / L)} for i in range(n + 1)]


class GridCar:
    """GT7 in a race from a grid behind the line: the counter reads 1 there and stays 1
    over the start, then steps at each crossing of the line."""

    def __init__(self, race, entry, behind, counter=1):
        self.race, self.entry, self.along, self.counter = race, entry, -behind, counter

    def tick(self, t, v, send=True, pit=False):
        before = self.along
        self.along += v / HZ
        if not pit and self.along >= L and math.floor(self.along / L) > math.floor(before / L):
            self.counter += 1
        if send:
            x, z = _pos(self.along, pit)
            self.race.update(self.entry, self.entry.lower(), "Driver", {
                "t": t, "lap": self.counter, "x": x, "z": z, "speed_kmh": v * 3.6,
                "on_track": True, "race_position": None, "last_ms": -1})


def _finish_points(race, cars, t, v, until, hold=()):
    """Drive until the first car passes `until`; where each car was when it finished."""
    done = {}
    while cars[0].along < until:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 0 if c.entry in hold and c.along < -hold[c.entry] else v)
        for r in race.standings(t)["entries"]:
            if r["finished"] and r["entry"] not in done:
                done[r["entry"]] = next(c.along for c in cars if c.entry == r["entry"])
    return done, t


def t_a_flying_start_counts_lap_one_once():
    race = rd.Race(TRACE, formation=False, lap_count=3)
    cars = [GridCar(race, e, g) for e, g in (("A", 200), ("B", 230), ("C", 260))]
    t = 0.0
    while cars[0].along < L / 2:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50)
        d = _row(race, "A", t)["distance_m"]
        assert d is None or d < cars[0].along + 10, f"on lap 1 no lap ahead: {d} at {cars[0].along:.0f}"
    done, _t = _finish_points(race, cars, t, 50, 3.5 * L)
    assert all(abs(a - 3 * L) < 10 for a in done.values()) and len(done) == 3, \
        f"first seen moving before the line on lap 1, each finishes after three laps at {3 * L:.0f}: {done}"


def t_a_car_moving_before_the_line_among_a_standing_grid_leads_nobody():
    race = rd.Race(TRACE, formation=False, lap_count=3)
    cars = [GridCar(race, e, g) for e, g in (("A", 20), ("B", 40), ("C", 60), ("Z", 400))]
    t = 0.0
    for _ in range(20):
        t += 1.0 / HZ
        for c in cars[:3]:
            c.tick(t, 0)
    for _ in range(50):
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50)
    assert _order(race, t)[0] == "A", f"Z rolling in from behind leads nobody on lap 1: {_order(race, t)}"
    done, t = _finish_points(race, cars, t, 50, 3.5 * L)
    assert _order(race, t)[0] == "A" and abs(done["Z"] - 3 * L) < 10, \
        f"Z, rolling in from 400 m behind, is no lap up: {_order(race, t)} {done}"


def t_a_reference_line_starting_far_past_the_finish_adds_no_lap():
    for start in (1000.0, 1400.0):
        race = rd.Race(_rotated(start), formation=False, lap_count=3)
        cars = [GridCar(race, e, g) for e, g in (("A", 20), ("B", 40), ("C", 60))]
        t = 0.0
        for _ in range(20):
            t += 1.0 / HZ
            for c in cars:
                c.tick(t, 0)
        done, _t = _finish_points(race, cars, t, 50, 3.5 * L)
        assert len(done) == 3 and all(abs(a - 3 * L) < 10 for a in done.values()), \
            f"the first crossing moves the count onto the line, never a lap on ({start}): {done}"


# -- a start line past the finish line (#1671) ----------------------------------------
START_M = 826.0


class StartLineCar(GridCar):
    """GT7 on a layout whose start line lies `START_M` past the finish line: the counter
    steps from 0 to 1 at the start line while the car rolls over it."""

    def __init__(self, race, entry, behind):
        super().__init__(race, entry, behind - START_M, counter=0)

    def tick(self, t, v, send=True, pit=False):
        if self.counter == 0 and self.along + v / HZ >= START_M:
            self.counter = 1
        super().tick(t, v, send, pit)


def _start_line_race(start, **kw):
    race = rd.Race(_rotated(start), formation=False, **kw)
    return race, [StartLineCar(race, e, g) for e, g in (("A", 20), ("B", 40), ("C", 60))]


def t_a_start_line_past_the_finish_counts_every_lap_at_the_finish():
    for start in (0.0, START_M):                      # the reference line starts at the finish or at the grid
        for multi in (False, True):
            race, cars = _start_line_race(start, multi_lobby=multi)
            t, laps = 0.0, []
            while cars[0].counter < 5:
                t += 1.0 / HZ
                for c in cars:
                    c.tick(t, 50)
                laps.append(_row(race, "A", t)["laps"])
            case = f"reference start {start:.0f}, multi {multi}"
            assert laps[-1] == 4, f"GT7 completed four laps ({case}): {laps[-1]}"
            assert all(b >= a for a, b in zip(laps, laps[1:], strict=False)), f"no lap taken back ({case})"
            for _ in range(20):
                t += 1.0 / HZ
                for c in cars:
                    c.tick(t, 50)
            assert _order(race, t) == ["A", "B", "C"] and [_row(race, e, t)["laps"] for e in "ABC"] == [4] * 3, case
            assert abs(_row(race, "C", t)["gap_s"] - 0.8) < 0.15, \
                f"40 m at 50 m/s, whichever car's line was corrected first ({case}): {_row(race, 'C', t)}"


def t_a_start_line_past_the_finish_ends_the_race_on_its_last_lap():
    for start in (0.0, START_M):
        race, cars = _start_line_race(start, lap_count=4)
        done, _t = _finish_points(race, cars, 0.0, 50, 4.5 * L)
        assert len(done) == 3 and all(abs(a - 4 * L) < 10 for a in done.values()), \
            f"each car finishes at the finish line of lap 4, {4 * L:.0f} m: {done}"


def t_a_late_sender_corrects_a_line_the_field_took_from_the_start():
    race, cars = _start_line_race(0.0)
    late = StartLineCar(race, "D", 80)
    t = 0.0
    while cars[0].counter < 4:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50)
        late.tick(t, 50, send=t > 15)
    assert race._circ(race._shared_line, 0.0) < rd.SNAP_M, f"the field agrees on the finish: {race._shared_line}"
    for _ in range(20):
        t += 1.0 / HZ
        for c in (*cars, late):
            c.tick(t, 50)
    assert _row(race, "D", t)["laps"] == 3, _row(race, "D", t)


def t_the_next_drivers_car_takes_the_fields_line_over_its_own_start():
    race, cars = _start_line_race(0.0)
    t = 0.0
    while cars[2].counter < 3:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50)
    new = rd._Car("n", "Driver")
    new.line_s = START_M                               # its counter stepped onto lap 1 at the start line
    assert race._circ(race._line_of(new), 0.0) < rd.SNAP_M, race._line_of(new)
    new.line_s, new.line_ok = 100.0, True
    assert race._line_of(new) == 100.0, "its own crossing of the finish counts before the field's"
    alone = rd.Race(TRACE, formation=False)
    new.line_ok = False
    assert alone._line_of(new) == 100.0, "without a field its start is all there is"


def t_a_rejected_sample_corrects_no_line():
    race, cars = _start_line_race(0.0)
    t = 0.0
    while cars[0].along < START_M + 1000:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50)
    car = race._cars["a"]
    before = _row(race, "A", t)["distance_m"], car.line, car.line_s, car.line_ok
    x, z = _pos(cars[0].along + L / 3)
    race.update("A", "a", "Driver", {"t": t + 0.1, "lap": 2, "x": x, "z": z, "speed_kmh": 180.0,
                                     "on_track": True, "race_position": None, "last_ms": -1})
    after = _row(race, "A", t)["distance_m"], car.line, car.line_s, car.line_ok
    assert after == before, f"a jump of a third of a lap moves neither the car nor its line: {before} {after}"


def t_a_sender_joining_just_before_the_line_counts_its_lap():
    race = rd.Race(TRACE, formation=False)
    cars = [GridCar(race, e, g) for e, g in (("A", 20), ("B", 40), ("C", 60), ("D", 80))]
    t = 0.0
    while cars[3].along < 3.5 * L:
        t += 1.0 / HZ
        for c in cars:
            c.tick(t, 50, send=c.entry != "D" or c.along > 3 * L - 40)
    row = _row(race, "D", t)
    assert row["laps"] == 3 and abs(row["distance_m"] - cars[3].along) < 10, (row["distance_m"], cars[3].along)


def t_a_counter_step_in_the_pit_lane_never_corrects_the_line():
    race = rd.Race(TRACE, formation=False)
    car = GridCar(race, "A", 20)
    car.counter, t = 0, 0.0
    while car.along < L - 600:
        t += 1.0 / HZ
        if car.counter == 0 and car.along + 5 >= 0:
            car.counter = 1
        car.tick(t, 50)
    assert race._circ(race._cars["a"].line_s, 0.0) < 10
    car.along += 300                                  # GT7 steps the car into the lane, beside the line
    for i in range(30):
        t += 1.0 / HZ
        car.counter += i == 10
        car.tick(t, 20)
    line = race._cars["a"].line_s
    assert car.counter == 2 and race._circ(line, 0.0) < 10, f"the line stays where the car crossed it: {line}"


def t_a_counter_step_in_the_box_survives_a_sender_gap():
    race = rd.Race(TRACE, formation=True)
    car = GridCar(race, "A", 20)
    t = 0.0
    while car.along < 2 * L - 150:
        t += 1.0 / HZ
        car.tick(t, 50, pit=car.along > 2 * L - 300)
    for _ in range(30):
        t += 1.0 / HZ
        car.tick(t, 0, pit=True)
    car.counter += 1                                  # the line runs through the boxes
    for silent in (False,) + (True,) * 300 + (False,) * 30:
        t += 1.0 / HZ
        car.tick(t, 0, send=not silent, pit=True)
    while car.along < 3.5 * L:
        t += 1.0 / HZ
        car.tick(t, 50 if car.along > 2 * L + 200 else 15, pit=car.along <= 2 * L + 200)
    car_d = _row(race, "A", t)["distance_m"]
    assert abs(car_d - (car.along - L)) < 10, \
        f"after 30 s without data in the box the car counts its own laps: {car_d} vs {car.along - L:.0f}"


def t_the_first_sample_after_a_gap_is_no_crossing():
    race = rd.Race(_rotated(1000.0), formation=False)
    cars = [GridCar(race, e, g) for e, g in (("A", 20), ("Z", 80))]
    t = 0.0
    while t < 90:
        t += 1.0 / HZ
        cars[0].tick(t, 50)
        cars[1].tick(t, 50, send=t < 1.0 or t > 89.5)
    line_s = race._cars["z"].line_s
    assert line_s is None or race._circ(line_s, L - 1000.0) < 10, \
        f"a counter that stepped during the gap marks no line where the car reappears: {line_s}"


def t_two_stops_400_m_apart_are_two_pit_stops():
    for apart, stops in ((300.0, 1), (500.0, 2)):
        race = rd.Race(TRACE, formation=False)
        car = PitCar(race, "A", "a", L - 20)
        car.counter = 0
        t = _go(race, car, 0.0, (L + 1000) / 50, 50)
        for leg in (0.0, apart):
            t = _go(race, car, t, leg / 15, 15, pit=True)
            t = _go(race, car, t, 5, 0, pit=True)
        t = _go(race, car, t, 100 / 15, 15, pit=True)
        t = _go(race, car, t, 5, 50)
        assert _row(race, "A", t)["pit_stops"] == stops, \
            f"stands {apart:.0f} m apart: {stops} pit stop(s), got {_row(race, 'A', t)['pit_stops']}"


def t_moving_a_car_away_and_back_restores_how_it_counts():
    race = rd.Race(STEP_TRACE, formation=False)
    car = PitCar(race, "A", "a", L - 20)
    t = _go(race, car, 0.0, 2, 0)
    t = _go(race, car, t, (L / 2 + 20) / 50, 50)                   # A counts from the reference start
    car.entry = "X"                                                 # moved by mistake
    t = _go(race, car, t, (L / 2 + 100) / 50, 50)                   # X's own crossing rebases it
    moved = race._cars["a"]
    assert not moved.provisional and moved.line_s is not None, "on X the car crossed and moved its line"
    car.entry = "A"
    _go(race, car, t, 1, 50)
    back = race._cars["a"]
    assert (back.provisional, back.from_line, back.line, back.lap_off) == (True, True, 0.0, 0), \
        f"back on A it counts as A did: {(back.provisional, back.from_line, back.line, back.lap_off)}"


def t_a_rebase_after_a_red_flag_moves_every_kept_distance():
    race = rd.Race(STEP_TRACE, formation=False)
    car = PitCar(race, "A", "a", L - 20)
    t = _go(race, car, 0.0, 2, 0)
    t = _go(race, car, t, (L - 400 + 20) / 50, 50)
    race.red_flag(t, "keep")
    t_red, ent = t, race._entries["A"]
    t = _go(race, car, t, 600 / 50, 50)                             # crosses the line, not counting
    race.release(t)
    t = _go(race, car, t, (2 * L - 400 - car.along) / 50, 50)
    assert race._cars["a"].provisional, "the next crossing on track rebases it"
    held = rd.Race._distance_at(ent, t_red)
    ent.change_anchor = ent.halted = held
    ent.ends = {2: held}
    ent.crossed, ent.resumed = (t_red, t_red, held), (1, t_red, held)
    frozen = ent.frozen
    _go(race, car, t, 600 / 50, 50)
    assert not race._cars["a"].provisional, "rebased after the release"
    now = rd.Race._distance_at(ent, t_red)
    assert abs((now - held) - CHORD_M) < 10, f"the history moved by the chord: {now - held}"
    kept = {"frozen": ent.frozen - frozen + held, "end": ent.ends[2], "change_anchor": ent.change_anchor,
            "halted": ent.halted, "resumed": ent.resumed[2]}     # the crossing itself rewrites `crossed`
    assert all(abs(v - now) < 0.01 for v in kept.values()), f"every kept distance moved with the history to {now}: {kept}"


def t_a_gap_that_starts_on_the_line_carries_no_lap():
    race = rd.Race(TRACE, formation=False)
    car = GridCar(race, "A", 20)
    t = 0.0
    while car.along < 2 * L - 10:
        t += 1.0 / HZ
        car.tick(t, 50)
    car.along, t = 2 * L + 8, t + 1.0 / HZ         # just past the line, the counter a sample late
    x, z = _pos(car.along)
    race.update("A", "a", "Driver", {"t": t, "lap": car.counter, "x": x, "z": z, "speed_kmh": 180.0,
                                     "on_track": True, "last_ms": -1})
    car.counter += 1
    for _ in range(60 * HZ):                      # the sender is silent from that sample on
        t += 1.0 / HZ
        car.tick(t, 50, send=False)
    for _ in range(3 * HZ):
        t += 1.0 / HZ
        car.tick(t, 50)
    d = _row(race, "A", t)["distance_m"]
    assert abs(d - car.along) < 10, f"a lap offset read on the line survives no gap: {d} vs {car.along:.0f}"



def _relay_restart(race, cars=(), out=1000.0, back=2000.0, presets=None, retired=()):
    """The relay restarts: the crash state leaves at clock offset `out` through JSON and
    comes back into a new race at `back`, with the saved corrections, retirements and
    classes as the service applies them; each car's sender reconnects there. Returns the
    race, the reconnected cars and the clock shift."""
    doc = json.loads(json.dumps(race.crash_state(out)))
    new = rd.Race(TRACE, formation=False)
    for entry, metres in (presets or {}).items():
        new.correct(entry, metres)
    for entry in retired:
        new.retire(entry, True, 0.0)
    new.restore_crash(doc, back)
    new.set_classes(dict(race._classes))
    moved = []
    for car in cars:
        c = Car(new, car.entry, car.conn + "2", 0.0)
        c.along, c.box = car.along, car.box
        moved.append(c)
    return new, moved, out - back


def _table(snap):
    return [(r["entry"], r["distance_m"], r["gap_time_s"], r["interval_time_s"], r["waiting"])
            for r in snap["entries"]]


def t_crash_state_round_trips():
    race, cars, t0, t = _held()
    race.correct("B", 20)
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    race.set_restart_order(["B", "A", "C"], race._grid["rev"])
    snap = race.standings(t)
    new, moved, shift = _relay_restart(race, cars, presets={"B": 20})
    now = t + shift
    back = new.standings(now)
    assert abs(back["restart"]["point"] - (t0 + shift)) < 1e-6, f"the point moves to the new clock: {back['restart']}"
    assert dict(back["restart"], point=None) == dict(snap["restart"], point=None), \
        f"the same grid, order, delays and revision: {back['restart']} {snap['restart']}"
    red, old = back["red_flag"], snap["red_flag"]
    for k in ("at", "silent_at"):
        assert abs(red[k] - (old[k] + shift)) < 1e-6, f"{k} moves to the new clock: {red} {old}"
    assert {k: v for k, v in red.items() if k not in ("at", "silent_at")} == \
        {k: v for k, v in old.items() if k not in ("at", "silent_at")}, f"the same mode, plan and crash: {red} {old}"
    assert (new.crash, new._red_flags, new.restart_mode) == (race.crash, race._red_flags, race.restart_mode)
    assert _table(back) == _table(snap), \
        f"each held car keeps its table slot, distance and delay before its sender returns: {_table(back)} {_table(snap)}"
    assert not new.take_crash_changed(), "a restored crash state is already saved"
    assert new.crash_state(2000.0) == json.loads(json.dumps(race.crash_state(1000.0))), \
        "the restored state goes out again unchanged"
    for c in moved:
        c.send(now + 0.1)
    rows = new.standings(now + 0.1)["entries"]
    assert [r["status"] for r in rows] == ["red_flag"] * 3, f"every car is held again: {rows}"


def t_a_restored_car_restarts_from_its_grid_anchor():
    race = rd.Race(TRACE, formation=False)
    cars = a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, list(cars), [50, 50], 0.0, 40)
    race.red_flag(t + 5, "keep")                                # the lobby went silent at t
    _new_lobby(a, L - 15)                                       # A reached the restart lobby before the relay restart
    t = _drive(race, [a], [None], t + 5, 3)
    anchors = {e: race._anchor_of(race._entries[e]) for e in "AB"}
    new, moved, shift = _relay_restart(race, cars)
    _new_lobby(moved[1], L - 15)                                # B's console comes back in the restart lobby
    t = _drive(new, moved, [None, None], t + shift, 3)
    t = _out(new, moved, t, 5, *moved)
    for e in "AB":
        assert abs(_row(new, e, t)["distance_m"] - (anchors[e] + 200)) < 25, \
            f"{e} starts from its grid anchor: {_row(new, e, t)} {anchors[e]}"


def t_a_car_still_in_its_session_at_a_relay_restart_waits_for_a_new_one():
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, list(cars), [50, 50], 0.0, 30)
    race.red_flag(t, "keep")                                    # the lobby runs on
    t = _drive(race, list(cars), [30, 30], t, 5)
    anchors = {e: race._anchor_of(race._entries[e]) for e in "AB"}
    new, moved, shift = _relay_restart(race, cars)
    t = _drive(new, moved, [30, 30], t + shift, 2)
    for car in moved:
        car.box = True
    t = _drive(new, moved, [None, None], t, 3)
    t = _out(new, moved, t, 3, *moved)
    assert all(m.lap() <= rd.MAX_CHANGE_LAP for m in moved)
    assert all(_row(new, e, t)["waiting"] for e in "AB"), \
        f"a new connection in the running session is no restart: {new.standings(t)['entries']}"
    t = _new_session(new, moved, t)
    t = _out(new, moved, t, 5, *moved)
    for e in "AB":
        assert abs(_row(new, e, t)["distance_m"] - (anchors[e] + 200)) < 25, \
            f"{e} starts from its grid anchor in the new session: {_row(new, e, t)} {anchors[e]}"


def t_a_restart_during_the_hold_still_knows_who_was_sent():
    for reconnect in (False, True):
        race, cars, t, delays = _hold()
        grid_a = race._grid["rows"]["A"]["d"]
        new, moved, shift = _relay_restart(race, cars)
        t += shift
        snap = new.standings(t)
        rows = {r["entry"]: r for r in snap["entries"]}
        assert new.restart_begun() and not snap["restart"]["hold"], \
            f"A came back without its box exit, so its first lap cannot end the hold: {snap['restart']}"
        assert new.crash_state(2000.0) == dict(json.loads(json.dumps(race.crash_state(1000.0))),
                                               grid=dict(race.crash_state(1000.0)["grid"], hold=False)), \
            "the box exits come back on the new clock"
        assert [p["delay_s"] for p in snap["restart"]["places"][1:]] == [delays["B"], delays["C"]] \
            and rows["B"]["waiting"] and rows["C"]["waiting"], f"the grid keeps the held cars' delays: {rows}"
        if reconnect:
            t = _drive(new, moved, [None if c.box else 40 for c in moved], t, 3)
        assert _asks(new, t, "keep"), "a press after the first box exit still asks"
        new.red_flag(t, "keep", crash="repeat")
        row = _row(new, "A", t)
        place = _places(new, t)["A"]
        assert row["waiting"] and abs(row["distance_m"] - grid_a) < 0.06 and place["distance_m"] == row["distance_m"], \
            f"A is back on its grid row (sender back: {reconnect}): {row} {place} {grid_a}"


def t_a_new_crash_after_a_relay_restart_takes_the_next_id():
    race, cars, t, _delays = _hold()
    new, _moved, shift = _relay_restart(race, cars)
    new.red_flag(t + shift, "keep", crash="new")
    snap = new.standings(t + shift)
    assert new.crash == 2 and snap["red_flag"]["crash"] == 2 and snap["restart"]["crash"] == 2, \
        f"crash ids stay unique across a relay restart: {snap['red_flag']}"


def t_a_pick_after_a_relay_restart_stays_inside_the_crashs_lobby():
    race, cars, t, _delays = _hold()
    race.red_flag(t, "keep", crash="new")                      # the lobby on air began at A's box exit
    lobby = race._grid["lobby"]
    new, _moved, shift = _relay_restart(race, cars)
    rows = {"A": (race._grid["rows"]["A"]["d"], None)}
    assert _refused(new, lobby + shift - 1.0, rows, "rc:Anna") == _refused(race, lobby - 1.0, rows, "rc:Anna") \
        == "the restart point lies before the lobby on air began"


def t_a_retirement_undone_after_a_relay_restart_takes_its_grid_row():
    race, cars, _t0, t = _held()
    race.retire("C", True, t)
    grid_c = race._grid["rows"]["C"]["d"]
    doc = json.loads(json.dumps(race.crash_state(0.0)))
    new = rd.Race(TRACE, formation=False)
    new.retire("C", True, t)                                    # the service restores retirements first
    new.restore_crash(doc, 0.0)
    new.retire("C", False, t)
    row = _row(new, "C", t)
    assert row["waiting"] and row["distance_m"] == round(grid_c, 1), f"C waits at its grid row: {row} {grid_c}"


def _still_sending():
    """A and B on lap 1; RED FLAG while the lobby runs on, then a relay restart while
    both cars are still in that session. Returns the old race, the new one with the
    reconnected cars, the clock there and the anchors."""
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, list(cars), [50, 50], 0.0, 30)
    race.red_flag(t, "keep")
    t = _drive(race, list(cars), [30, 30], t, 5)
    anchors = {e: race._anchor_of(race._entries[e]) for e in "AB"}
    new, moved, shift = _relay_restart(race, cars)
    return race, new, moved, t + shift, anchors


def t_restart_released_after_a_relay_restart_counts_a_car_on_from_its_grid_row():
    race, new, moved, t, _anchors = _still_sending()
    grid = {e: race._grid["rows"][e]["d"] for e in "AB"}
    t = _drive(new, moved, [30, 30], t, 2)
    new.release(t)
    t = _drive(new, moved, [30, 30], t, 5)
    for e in "AB":
        row = _row(new, e, t)
        assert not row["waiting"] and abs(row["distance_m"] - (grid[e] + 150)) < 25, \
            f"{e} counts on from its grid row, the only distance the relay kept: {row} {grid[e]}"


def t_a_second_sender_of_a_held_team_still_needs_a_new_session():
    _race, new, moved, t, _anchors = _still_sending()
    a = moved[0]
    t = _drive(new, [a], [30], t, 1)
    other = Car(new, "A", "a3", 0.0)                            # the team's other console, in the same session
    other.along = a.along
    t = _drive(new, [a, other], [30, 30], t, 1)
    other.box = True
    t = _drive(new, [a, other], [30, None], t, 3)
    t = _out(new, [a, other], t, 3, other)
    assert _row(new, "A", t)["waiting"], "a connection made after the team's first sample is no new session either"


def t_a_second_relay_restart_keeps_the_saved_counter():
    race, new, moved, t, anchors = _still_sending()
    a, b = moved
    a.loading = True                                            # A sends only loading samples
    a.send(t + 0.1)
    doc = json.loads(json.dumps(new.crash_state(2000.0)))
    assert doc["held_laps"] == json.loads(json.dumps(race.crash_state(1000.0)))["held_laps"] == {"A": 1, "B": 1}, doc
    third = rd.Race(TRACE, formation=False)
    third.restore_crash(doc, 2000.0)
    cars = []
    for car in (a, b):
        c = Car(third, car.entry, car.conn + "3", 0.0)
        c.along = car.along
        cars.append(c)
    t = _drive(third, cars, [30, 30], t + 1, 2)
    for car in cars:
        car.box = True
    t = _drive(third, cars, [None, None], t, 3)
    t = _out(third, cars, t, 3, *cars)
    assert all(_row(third, e, t)["waiting"] for e in "AB"), "still the running session after a second relay restart"


def t_a_car_out_under_the_flag_does_not_move_the_silence_after_a_relay_restart():
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 5, cars[0])                          # A out before Restart released
    new, moved, shift = _relay_restart(race, cars)
    silent = new.standings(t + shift)["red_flag"]["silent_at"]
    t = _drive(new, moved, [40, None, None], t + shift, 3)
    assert new.standings(t)["red_flag"]["silent_at"] == silent, "a car already sent is in its restart session"


def t_a_crash_state_waits_for_the_line():
    race, _cars, _t0, _t = _held()
    new = rd.Race(None, formation=False)
    try:
        new.restore_crash(race.crash_state(0.0), 0.0)
        raised = False
    except ValueError:
        raised = True
    assert raised and new._grid is None and not new.red_flagged, "without the line no grid can be shown"


def t_a_broken_crash_state_is_ignored():
    race, cars, _t0, _t = _held()
    good = json.loads(json.dumps(race.crash_state(0.0)))

    def broken(**change):
        doc = copy.deepcopy(good)
        for path, value in change.items():
            *keys, last = path.split("__")
            node = doc
            for k in keys:
                node = node[k]
            node[last] = value
        return doc
    docs = [{"grid": 3}, [], broken(crash=True), broken(mode="fast"), broken(red_flags=1.5),
            broken(red__at=float("nan")), broken(red__mode="go"), broken(grid__rows__A__d="x"), broken(grid__rows__A__d=True),
            broken(grid__rows__A__gap=float("inf")), broken(grid__rows__A__dc=1), broken(grid__order=["A", "B"]),
            broken(grid__order=["A", "B", "B"]), broken(grid__sent_wall={"D": 1.0}), broken(waiting=["D"]),
            broken(waiting=[7]), broken(grid__rev="2"), broken(grid__point_by=5), broken(stopped_wall="x"),
            broken(held_laps={"A": 1.5}), broken(grid__order=[["A"], "B", "C"]), broken(waiting=[{}]),
            broken(grid__rows__A__d=10 ** 400), broken(grid__red=None)]
    for doc in docs:
        new = rd.Race(TRACE, formation=False)
        new.correct("B", 20)
        try:
            new.restore_crash(doc, 0.0)
            raised = False
        except ValueError:
            raised = True
        assert raised, f"a malformed crash state raises: {doc}"
        assert not new.red_flagged and new._grid is None and new.crash == 0 and new._entries == {} \
            and new._preset == {"B": [20.0, 0, False]}, f"nothing changed: {doc}"


def t_an_older_crash_state_without_the_later_keys_restores():
    race, cars, _t0, t = _held()
    doc = json.loads(json.dumps(race.crash_state(0.0)))
    for key in ("hand", "hold", "lobby_wall"):
        del doc["grid"][key]
    del doc["held_laps"]
    new = rd.Race(TRACE, formation=False)
    new.restore_crash(doc, 0.0)
    restart = new.standings(t)["restart"]
    assert [p["entry"] for p in restart["places"]] == ["A", "B", "C"] and not restart["hold"], restart


def t_after_a_relay_restart_a_correction_keeps_the_picked_delay():
    race, _cars, t0, now, at = _point_crash(late=(50, 40))
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 3.1)}, "rc:Anna")
    new, _moved, shift = _relay_restart(race)
    new.correct("B", 50)
    assert _places(new, now + shift)["B"]["delay_s"] == 3.1, \
        f"no history to move it: the picked delay stays: {_places(new, now + shift)}"
    new.correct("A", 50)
    assert _places(new, now + shift)["B"]["delay_s"] == 3.1, "nor does the leader's correction drop it"


def t_the_crash_state_reports_each_change_once():
    race = rd.Race(TRACE, formation=False)
    cars = a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    t0 = _drive(race, list(cars), [50, 50, 50], 0.0, 40)
    t = _drive(race, list(cars), [50, 50, 50], t0, 10)
    assert not race.take_crash_changed(), "no crash yet"

    def once(what):
        assert race.take_crash_changed(), f"{what} changes the crash state"
        assert not race.take_crash_changed(), f"{what} is reported once"
    race.red_flag(t, "keep")
    once("RED FLAG")
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, list(cars), [None] * 3, t, 3)
    once("the cars reaching the restart lobby")
    t = _drive(race, list(cars), [None] * 3, t, 3)
    assert not race.take_crash_changed(), "cars standing in the box change nothing"
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
    once("a pick")
    race.set_restart_order(["B", "A", "C"], race._grid["rev"])
    once("a hand order")
    race.set_restart_mode("neutralise")
    once("the restart mode")
    race.set_restart_mode("keep")
    once("the restart mode back")
    race.correct("C", 30)
    once("a correction")
    race.retire("C", True, t)
    once("a retirement")
    race.retire("C", False, t)
    once("an undone retirement")
    race.release(t)
    once("Restart released")
    t = _out(race, cars, t, 1, a)
    once("a box exit")
    t = _out(race, cars, t, 5)
    assert not race.take_crash_changed(), "a car out drives without changing the crash state"
    t = _out(race, cars, t, (L - 240) / 40 + 2)
    assert not race.standings(t)["restart"]["hold"]
    once("the hold's end")


def t_a_car_still_sending_under_the_flag_moves_the_silence_without_a_save():
    race = rd.Race(TRACE, formation=False)
    cars = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, list(cars), [50, 50], 0.0, 30)
    race.red_flag(t, "keep")
    race.take_crash_changed()
    silent = race._red["silent_at"]
    _drive(race, list(cars), [30, 30], t, 1)
    assert race._red["silent_at"] > silent and not race.take_crash_changed(), \
        "the silence follows every sample of the running session; saving it each time would write at sample rate"


def t_a_running_car_that_reappears_far_away_keeps_counting():
    race = rd.Race(TRACE, formation=False)
    a = Car(race, "A", "a", L - 15)
    t = _drive(race, [a], [50], 0.0, 20)                        # no best lap yet
    before = _row(race, "A", t)["distance_m"]
    a.on_track = False
    t = _drive(race, [a], [50], t, 0.5)
    a.on_track, a.along = True, a.along + 1000               # a menu or replay blip: GT7's mid-lap jump rule
    t = _drive(race, [a], [50], t, 0.5)
    row = _row(race, "A", t)
    assert row["distance_m"] is not None and before <= row["distance_m"] < before + 100, \
        f"outside a red flag only the lap counter or a cleared best lap restarts a car: {row} {before}"


def t_a_correction_that_moves_a_grid_row_makes_a_desks_order_stale():
    race, now = _dc_crash()
    rev = race.standings(now)["restart"]["rev"]
    order = [p["entry"] for p in _places(race, now).values()]
    race.correct("C", 1000)
    assert [p["entry"] for p in race.standings(now)["restart"]["places"]][0] == "C", "C's metres move it to the front"
    assert race.standings(now)["restart"]["rev"] > rev, "the desk's order against the old revision is stale"
    try:
        race.set_restart_order(order, rev)
    except rd.RestartOrderStale:
        pass  # refused, as it should be
    else:
        raise AssertionError("an order built before the correction is refused")
    rev = race.standings(now)["restart"]["rev"]
    race.correct("C", 0, pit_stops=1)
    assert race.standings(now)["restart"]["rev"] == rev, "a pit stop correction moves no grid row"


def t_a_new_crash_never_reuses_a_grid_revision():
    race, cars, _t0, t = _held()
    old = race._grid["rev"]
    t = _out(race, cars, t, 5, cars[0])
    race.red_flag(t, "keep", crash="new")
    assert race.crash == 2 and race._grid["rev"] > old, \
        f"a desk's order for crash 1 can never match crash 2's revision: {old} {race._grid['rev']}"


def t_restart_released_before_any_box_exit_drops_what_each_car_drove_after_the_point():
    race, (a, b), t0, now, at = _point_crash()
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], None)}, "rc:Anna")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], now, 3)
    race.release(t)
    a.box = False
    _drive(race, [a, b], [40, None], t, 5)
    out = race._grid["sent"]["A"]
    for e in "AB":
        ent = race._entries[e]
        assert not [x for x in list(ent.ts) + list(ent.cts) if t0 < x < out], \
            f"{e}'s history ends at the point, whichever closed the grid first"


def t_a_pick_after_the_same_restart_again_counts_the_stoppage_once():
    for back in (0.0, 5.0, -5.0):
        race, cars, t0, t = _held()
        point = t0 - back
        recorded = {e: race._distance_at(race._entries[e], point) for e in "ABC"}   # the recording keeps it
        at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
        race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")
        t = _out(race, cars, t, 5, cars[0])
        race.red_flag(t, "keep", crash="repeat")
        race.restart_point(point, {"A": (recorded["A"], 0.0), "B": (recorded["B"], 2.0),
                                   "C": (recorded["C"], 4.0)}, "rc:Anna")
        t = _new_session(race, cars, t)
        _out(race, cars, t, 2, cars[0])
        paused = sum(b - a for a, b in race._pauses)
        assert abs(paused - (race._grid["sent"]["A"] - point)) < 1e-6, \
            f"{back} s back: one stoppage from the point to the restart: {race._pauses}"


def t_retiring_the_grid_leader_measures_every_delay_from_the_new_one():
    race, _cars, _t0, t = _held()
    before = {e: p["delay_s"] for e, p in _places(race, t).items()}
    assert _near(before["B"], 2.0, 0.2) and _near(before["C"], 4.0, 0.2), before
    race.retire("A", True, t)
    places = _places(race, t)
    assert places["B"]["delay_s"] == 0.0 and _near(places["C"]["delay_s"], 2.0, 0.2), \
        f"B leads the grid now: {places}"
    race.retire("A", False, t)
    places = _places(race, t)
    assert places["A"]["delay_s"] == 0.0 and _near(places["B"]["delay_s"], 2.0, 0.2) \
        and _near(places["C"]["delay_s"], 4.0, 0.2), f"A leads again: {places}"


def t_the_hold_measures_the_first_lap_from_the_anchor_at_the_box_exit():
    race, cars, t, _delays = _hold()                            # A drove 200 m since its box exit
    race.correct("B", 500)                                      # B now leads the grid: a live anchor would move A's
    t = _out(race, cars, t, (L - 200) / 40 + 2)
    assert not race.standings(t)["restart"]["hold"], "A drove a lap from where it left the box"


def t_a_sent_car_restored_without_its_box_exit_ends_the_hold():
    race, cars, t, _delays = _hold()
    new, _moved, shift = _relay_restart(race, cars)
    t += shift
    new.standings(t)
    assert not new.standings(t)["restart"]["hold"], \
        "A's lap since its box exit cannot be measured after a relay restart: the live gaps return"


def t_after_a_hand_swap_the_interval_is_the_difference_to_the_car_shown_ahead():
    race, _cars, _t0, t = _held()
    race.set_restart_order(["A", "C", "B"], race._grid["rev"])
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    delays = {e: p["delay_s"] for e, p in _places(race, t).items()}
    assert rows["B"]["interval_time_s"] == round(abs(delays["B"] - delays["C"]), 2) > 1.5, \
        f"B, behind C with the shorter delay, reads the difference: {rows['B']}"
    race, _cars, t, delays = _hold(hand=["A", "C", "B"])
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    assert rows["B"]["interval_time_s"] == round(abs(delays["B"] - delays["C"]), 2) > 1.5, \
        f"in the hold too, never 0.0: {rows['B']}"


def t_picked_delays_count_from_the_grid_leader_not_the_samples_leader():
    race, _cars, t0, t = _held()
    race.retire("A", True, t)                                   # B leads the grid; the sample's gaps count from A
    at = {e: race._distance_at(race._entries[e], t0) for e in "ABC"}
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 2.0), "C": (at["C"], 4.5)}, "rc:Anna")
    places = _places(race, t)
    assert places["B"]["delay_s"] == 0.0 and places["C"]["delay_s"] == 2.5, \
        f"each delay less the grid leader's own gap in that sample: {places}"
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], None), "C": (at["C"], 4.5)}, "rc:Anna")
    places = _places(race, t)
    assert places["B"]["delay_s"] == 0.0 and _near(places["C"]["delay_s"], 2.0, 0.2), \
        f"without the grid leader's gap in the sample the delays come from the history: {places}"
    race.retire("A", False, t)
    race.restart_point(t0, {"A": (at["A"], 0.0), "B": (at["B"], 2.0)}, "rc:Anna")
    places = _places(race, t)
    assert (places["A"]["delay_s"], places["B"]["delay_s"]) == (0.0, 2.0) and places["C"]["estimated"], \
        f"a car the pick left at another moment never leads the grid: {places}"


def t_the_red_flag_counts_each_same_restart_again():
    race, cars, _t0, t = _held()
    assert race.standings(t)["red_flag"]["repeats"] == 0
    t = _out(race, cars, t, 5, cars[0])
    race.red_flag(t, "keep", crash="repeat")
    assert race.standings(t)["red_flag"]["repeats"] == 1, "a repeat while the flag is still out counts"
    new, _moved, shift = _relay_restart(race, cars)
    assert new.standings(t + shift)["red_flag"]["repeats"] == 1, "the count survives a relay restart"
    t = _new_session(race, cars, t)
    t = _out(race, cars, t, 5, cars[0])
    race.red_flag(t, "keep", crash="new")
    assert race.standings(t)["red_flag"]["repeats"] == 0, "a new crash counts from 0"


def t_an_estimated_car_never_lifts_the_keep_anchors():
    race, _cars, t0, _t = _held()
    at = {e: race._distance_at(race._entries[e], t0) for e in "BC"}
    race.restart_point(t0, {e: (d, None) for e, d in at.items()}, "rc:Anna")   # A keeps its later row
    rows = race._grid["rows"]
    assert rows["A"]["d"] > rows["B"]["d"] and race._grid["unpicked"] == ["A"], rows
    anchors = {e: race._anchor_of(race._entries[e]) for e in "ABC"}
    assert anchors == {"A": rows["B"]["d"], "B": rows["B"]["d"], "C": rows["B"]["d"]}, \
        f"keep anchors at the grid leader's distance, never an estimated row's: {anchors} {rows}"


def _change_field():
    """A 100 m ahead of B, B 100 m ahead of C, all at 50 m/s, multi-lobby."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    cars = [Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115), Car(race, "C", "c1", L - 215)]
    t = _drive(race, cars, [50, 50, 50], 0.0, 60)
    return race, cars, t


def t_the_change_reference_is_when_the_class_leader_began_standing_in_its_box():
    race, (a, b, c), t = _change_field()
    assert race.change_go(t)["refs"] == {}, "nobody stands yet"
    a.box = True
    stop = t
    t = _drive(race, [a, b, c], [None, 50, 50], t, 3)
    refs = race.change_go(t)["refs"]
    assert set(refs) == {""} and abs(refs[""] - stop) < 0.2, f"A stood from its first standing sample: {refs}, {stop}"
    new = Car(race, "A", "a2", L - 15)
    new.box = True
    t = _drive(race, [a, new, b, c], [None, None, 50, 50], t, 3)
    new.box = False
    t = _drive(race, [a, new, b, c], [None, 40, 50, 50], t, 3)
    out = race.change_go(t)["out"]
    assert t - 3.5 < out["A"] < t - 2.5 and "B" not in out, f"A's next car left its box on lap 0: {out}, {t}"


def t_a_car_behind_stopping_first_is_no_reference_and_one_passing_the_standing_leader_takes_none():
    race, (a, b, c), t = _change_field()
    b.box = True
    t = _drive(race, [a, b, c], [50, None, 50], t, 3)
    assert race.change_go(t)["refs"] == {}, "A still races ahead of B"
    a.box = True
    stop = t
    t = _drive(race, [a, b, c], [None, None, 50], t, 6)          # C drives past where A stands
    refs = race.change_go(t)["refs"]
    assert abs(refs[""] - stop) < 0.2, f"A was the leader when it stopped: {refs}, {stop}"


def t_each_class_has_its_own_change_reference_and_a_skipped_leader_gives_none():
    race, (a, b, c), t = _change_field()
    race.set_classes({"A": "GT3", "B": "GT4", "C": "GT4"})
    b.box = True
    stop = t
    t = _drive(race, [a, b, c], [50, None, 50], t, 3)
    assert set(race.change_go(t)["refs"]) == {"GT4"} and abs(race.change_go(t)["refs"]["GT4"] - stop) < 0.2
    assert race.change_go(t, skip={"B"})["refs"] == {}, "a car with its own countdown is no reference"


def t_the_change_reference_needs_no_next_and_lasts_while_the_leader_stands():
    race, (a, b, c), t = _change_field()
    a.box = True
    stop = t
    t = _drive(race, [a, b, c], [None, 50, 50], t, 6)          # B and C pass where A stands
    assert abs(race.change_go(t)["refs"][""] - stop) < 0.2, "A stands: it is the reference from its stop"
    a.box = False
    t = _drive(race, [a, b, c], [40, 50, 50], t, 2)
    assert race.change_go(t)["refs"] == {}, "nobody stands any more"
    race.red_flag(t, "keep")
    b.box = True
    t = _drive(race, [a, b, c], [50, None, 50], t, 3)
    assert race.change_go(t)["refs"] == {}, "under the red flag the restart counts down"

def t_the_restart_go_lists_the_held_cars_through_the_hold_only_under_keep():
    race, cars, _t0, t = _held()
    go = race.restart_go()
    assert go["key"] == [1, 0] and [c["entry"] for c in go["cars"]] == ["A", "B", "C"], go
    assert all(c["sent"] is None and c["class"] == "" for c in go["cars"]), go
    assert _near(go["cars"][1]["delay_s"], 2.0, 0.2), go
    race.release(t)
    t = _out(race, cars, t, 2, cars[0])
    go = race.restart_go()
    assert go is not None and go["cars"][0]["sent"] is not None and go["cars"][1]["sent"] is None, go
    _out(race, cars, t, 2, cars[1], cars[2])
    go = race.restart_go()
    assert go["ended"] and all(c["sent"] is not None for c in go["cars"]), \
        f"the hold ended with the last exit, which the countdowns still see: {go}"
    race, *_ = _held("neutralise")
    assert race.restart_go() is None, "Release together runs no countdown"


def t_the_same_restart_again_is_a_new_run_of_the_restart_go():
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 2, cars[0])
    race.red_flag(t, "keep", crash="repeat")
    assert race.restart_go()["key"] == [1, 1] and race.restart_go()["cars"][0]["sent"] is None


def _swap(race, olds, others, t, stand_s=3.0, extra=()):
    """Each car of `olds` stands in its old lobby's box; each team's next car then drives
    lap 1 of the next lobby, stops in its box and leaves it. `others` keep racing at
    50 m/s. Returns (the next cars, t, {entry: shown distance where its old car stood})."""
    for car in olds:
        car.box = True
    t = _drive(race, olds + others, [None] * len(olds) + [50] * len(others), t, stand_s)
    stood = {c.entry: _row(race, c.entry, t)["distance_m"] for c in olds}
    nxt = [Car(race, c.entry, c.conn[:-1] + str(int(c.conn[-1]) + 1), L - 15, "Next " + c.entry) for c in olds]
    t = _drive(race, nxt + others + list(extra), [40] * len(nxt) + [50] * len(others) + [None] * len(extra), t, 2)
    for car in nxt:
        car.box = True
    t = _drive(race, nxt + others, [None] * len(nxt) + [50] * len(others), t, 3)
    for car in nxt:
        car.box = False
    t = _drive(race, nxt + others, [40] * len(nxt) + [50] * len(others), t, 5)
    return nxt, t, stood


def t_two_swaps_without_next_change_every_team_with_one_pit_stop_each():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    cars = [Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)]
    t = _drive(race, cars, [50, 50], 0.0, 60)
    assert race.standings(t)["lobby"] == 1
    for n in (2, 3):
        before = {c.entry: _row(race, c.entry, t)["pit_stops"] for c in cars}
        cars, t, stood = _swap(race, cars, [], t)
        for c in cars:
            row = _row(race, c.entry, t)
            assert row["driver"] == "Next " + c.entry and row["lobby"] == n, f"swap {n - 1} changes {c.entry}: {row}"
            assert abs(row["distance_m"] - (stood[c.entry] + 200)) < 25, \
                f"it counts on from where its old car stood, 5 s at 40 m/s: {row} {stood}"
            assert row["pit_stops"] == before[c.entry] + 1, f"one pit stop per change: {row}"
        assert race.standings(t)["lobby"] == n, "the field lobby is the newest lobby a team changed into"
        t = _drive(race, cars, [50, 50], t, 60)


def t_a_team_twenty_minutes_behind_the_others_still_changes_with_one_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    (a2,), t, _ = _swap(race, [a], [b], t)
    assert _row(race, "A", t)["driver"] == "Next A" and _row(race, "B", t)["lobby"] == 1
    t = _drive(race, [a2, b], [50, 50], t, 1200)                   # B races on in lobby 1
    assert _row(race, "B", t)["driver"] == "Driver" and race.standings(t)["lobby"] == 2
    _nxt, t, stood = _swap(race, [b], [a2], t)
    row = _row(race, "B", t)
    assert row["driver"] == "Next B" and row["lobby"] == 2 and row["pit_stops"] == 1, \
        f"a change 20 minutes after the first team's is a change with one pit stop: {row}"
    assert abs(row["distance_m"] - (stood["B"] + 200)) < 25, (row, stood)


def t_an_old_driver_who_missed_the_box_entry_changes_at_the_next_lap_s_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [50, 40, 50], t, 2)       # lap 1 of the next lobby
    new.box = True
    t = _drive(race, [old, new, rival], [50, None, 50], t, L / 50)  # Max misses the box, one more lap
    assert _row(race, "A", t)["driver"] == "Max" and _row(race, "A", t)["lobby"] == 1, _row(race, "A", t)
    old.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 3)
    stood = _row(race, "A", t)["distance_m"]
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and abs(row["distance_m"] - (stood + 200)) < 25 and row["pit_stops"] == 1, \
        f"the next driver takes over from the stop a lap later: {row} {stood}"


def t_a_rejoin_at_the_second_swap_starts_at_the_leaders_stint_end_of_that_swap():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    cars = [Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)]
    t = _drive(race, cars, [50, 50], 0.0, 60)
    cars, t, first = _swap(race, cars, [], t)
    a2, b2 = cars
    t = _drive(race, [a2, b2], [50, 50], t, 30)
    t = _drive(race, [a2], [50], t, 30)                               # B disconnected in lobby 2
    race.rejoin("B", True)
    a2.box = True
    t = _drive(race, [a2], [None], t, 3)
    stop = _row(race, "A", t)["distance_m"]
    a3, back = Car(race, "A", "a3", L - 15, "Kim"), Car(race, "B", "b3", L - 15, "Ben")
    t = _drive(race, [a3, back], [40, 40], t, 2)
    a3.box = back.box = True
    t = _drive(race, [a3, back], [None, None], t, 3)
    a3.box = False
    t = _drive(race, [a3, back], [40, None], t, 10)
    back.box = False
    t = _drive(race, [a3, back], [40, 40], t, 5)
    rb = _row(race, "B", t)
    assert rb["driver"] == "Ben" and rb["lobby"] == 3, rb
    assert abs(rb["distance_m"] - (stop + 200)) < 25, \
        f"B starts where A stopped at swap 2 ({stop}), not at swap 1 ({first['A']}): {rb}"


def t_a_team_that_sat_out_a_lobby_rejoins_the_lobby_starting_now_whoever_leaves_first():
    for rejoin_first in (True, False):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.set_stints(3, None)
        a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
        t = _drive(race, [a, b], [50, 50], 0.0, 60)
        t = _drive(race, [a], [50], t, 30)                            # B disconnected in lobby 1
        (a2,), t, _ = _swap(race, [a], [], t)
        t = _drive(race, [a2], [50], t, 30)
        race.rejoin("B", True)
        a2.box = True
        t = _drive(race, [a2], [None], t, 3)
        stop = _row(race, "A", t)["distance_m"]
        a3, back = Car(race, "A", "a3", L - 15, "Kim"), Car(race, "B", "b3", L - 15, "Ben")
        t = _drive(race, [a3, back], [40, 40], t, 2)
        a3.box = back.box = True
        t = _drive(race, [a3, back], [None, None], t, 3)
        first, second = (back, a3) if rejoin_first else (a3, back)
        first.box = False
        t = _drive(race, [first, second], [40, None], t, 10 if first is a3 else 5)
        if first is back:
            rb = _row(race, "B", t)
        second.box = False
        t = _drive(race, [a3, back], [40, 40], t, 5)
        if second is back:
            rb = _row(race, "B", t)
        assert rb["lobby"] == 3 and race._final_car(race._entries["B"]), \
            f"B rejoins lobby 3, the one starting now ({'before' if rejoin_first else 'after'} A's change): {rb}"
        assert abs(rb["distance_m"] - (stop + 200)) < 25, \
            f"B starts where A stood for lobby 3 ({stop}), whoever leaves first ({rejoin_first}): {rb}"


def t_a_regular_pit_stop_while_the_next_lobby_is_open_stays_a_pit_stop():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    (b2,), t, _ = _swap(race, [b], [a], t)
    nxt = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [a, b2, nxt], [50, 50, 40], t, 2)
    nxt.box = True
    t = _drive(race, [a, b2, nxt], [50, 50, None], t, 3)               # A's next car waits in its box
    a.box = b2.box = True
    t = _drive(race, [a, b2, nxt], [None, None, None], t, 4)
    a.box = b2.box = False
    t = _drive(race, [a, b2, nxt], [40, 40, None], t, 5)
    ra, rb = _row(race, "A", t), _row(race, "B", t)
    assert ra["driver"] == "Max" and ra["lobby"] == 1 and ra["pit_stops"] == 1, \
        f"the same car leaving its box again is a pit stop, not a change: {ra}"
    assert rb["driver"] == "Next B" and rb["lobby"] == 2 and rb["pit_stops"] == 2, \
        f"a stop after the change is a pit stop of its own: {rb}"


def t_the_final_lobby_begins_with_the_first_team_changing_into_the_last_stint():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_stints(3, 2)
    cars = [Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)]
    t = _drive(race, cars, [50, 50], 0.0, 60)
    cars, t, _ = _swap(race, cars, [], t)
    st = race.standings(t)
    assert st["lobby"] == 2 and st["lap"]["count"] is None, f"lobby 2 of 3 runs no count: {st['lap']}"
    t = _drive(race, cars, [50, 50], t, 30)
    (a3,), t, _ = _swap(race, [cars[0]], [cars[1]], t)
    assert race.standings(t)["lobby"] == 3, "A's change began the final lobby"
    assert race._race_count(race._entries["A"], 2) is not None and race._race_count(race._entries["B"], 2) is None, \
        "A races the final lobby's count, B's car still races in lobby 2"
    t = _drive(race, [a3, cars[1]], [50, 40], t, 2 * L / 50 + 2)
    assert _row(race, "A", t)["finished"], "A's final lobby counter passed 2 laps"


def t_a_stand_before_a_red_flag_leaves_no_anchor_for_a_later_box_exit():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    a.box = True
    t = _drive(race, [a, b], [None, 50], t, 3)
    race.red_flag(t, "keep")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    a.box = b.box = False
    t = _drive(race, [a, b], [40, 40], t, 30)
    race.release(t)
    t = _drive(race, [a, b], [50, 50], t, 10)
    late = Car(race, "A", "a2", L - 15, "Lea")
    late.box = True
    t = _drive(race, [a, b, late], [50, 50, None], t, 3)
    late.box = False
    t = _drive(race, [a, b, late], [50, 50, 40], t, 5)
    assert _row(race, "A", t)["driver"] == "Max", \
        f"Max never stood after the restart: no change from the stand before the flag: {_row(race, 'A', t)}"


def t_the_field_lobby_and_each_teams_lobby_survive_a_rebuilt_race():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    cars = [Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)]
    t = _drive(race, cars, [50, 50], 0.0, 60)
    _nxt, t, _ = _swap(race, [cars[0]], [cars[1]], t)
    assert race.take_lobbies_changed() and not race.take_lobbies_changed(), "a change is reported once"
    saved = race.lobbies()
    assert saved == {"A": 2, "B": 1}, saved
    again = rd.Race(TRACE, formation=False, multi_lobby=True)
    again.set_stints(2, 5)
    again.restore_lobbies(saved)
    assert again.lobby == 2 and not again.take_lobbies_changed(), "a restore is no change to save"
    c = Car(again, "C", "c1", L - 15)
    a = Car(again, "A", "a2", L - 15)
    _drive(again, [a, c], [50, 50], 0.0, 5)
    assert again._entries["A"].lobby == 2 and again._entries["C"].lobby == 1, \
        "a team seen after the restore starts in lobby 1, never in another team's"
    assert again._final_car(again._entries["A"]), "lobby 2 of 2 is the final lobby"
    for bad in ({"A": 0}, {"A": True}, {"A": "2"}, {"": 2}, [2], {"A": 10 ** 6}):
        fresh = rd.Race(TRACE, formation=False, multi_lobby=True)
        fresh.restore_lobbies(bad)
        assert fresh.lobby == 1 and fresh.lobbies() == {}, f"{bad!r} restores nothing"
    capped = rd.Race(TRACE, formation=False, multi_lobby=True)
    capped.set_stints(3, 5)
    capped.restore_lobbies({"A": 7, "B": 1})
    assert capped.lobby == 3 and capped.lobbies() == {"A": 3, "B": 1}, \
        f"a saved lobby past the stint count is capped: {capped.lobbies()}"
    late = rd.Race(TRACE, formation=False, multi_lobby=True)
    late.restore_lobbies({"A": 7, "B": 1})
    _drive(late, [Car(late, "A", "a7", L - 15)], [50], 0.0, 2)
    late.set_stints(3, 5)
    assert late.lobby == 3 and late.lobbies() == {"A": 3, "B": 1} and late._entries["A"].lobby == 3, \
        f"a stint count known after the restore caps it too: {late.lobby}, {late.lobbies()}"


def t_after_a_restore_the_lobby_lap_counts_only_the_field_lobbys_cars():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, None)
    a, b = Car(race, "A", "a2", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [30, 60], 0.0, 4 * L / 60)  # B's counter runs laps ahead of A's
    race.restore_lobbies({"A": 2, "B": 1})
    t = _drive(race, [a, b], [30, 60], t, 1)
    st = race.standings(t)
    assert b.lap() > a.lap(), (a.lap(), b.lap())
    assert st["lobby"] == 2 and st["lobby_lap"] == a.lap(), \
        f"lobby 2's lap is A's counter, not B's from lobby 1: {st['lobby_lap']} (A {a.lap()}, B {b.lap()})"


def t_a_changed_team_never_starts_over_from_zero_with_a_new_code():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 3 * L / 50)
    (a2,), t, _ = _swap(race, [a], [b], t)
    t = _drive(race, [a2, b], [50, 50], t, 30)
    before = _row(race, "A", t)["distance_m"]
    for car in (a, a2):                                 # the producer moves both cars to another entry
        car.entry = "Z"
        t = _drive(race, [a, a2, b], [None, 50, 50], t, 1)
    nxt = Car(race, "A", "a9", L - 15, "Lea")
    nxt.along = a2.along + 2 * L                        # a new code on a counter that is no fresh lobby
    t = _drive(race, [a, a2, b, nxt], [None, 50, 50, 50], t, 3)
    assert _row(race, "A", t)["distance_m"] >= before, \
        f"a changed team takes no late start from zero: {before} -> {_row(race, 'A', t)['distance_m']}"


def t_a_car_moved_to_a_new_entry_as_it_leaves_its_box_breaks_nothing():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    a.box = True
    t = _drive(race, [a, b], [None, 50], t, 3)
    a.entry, a.box = "Z", False                         # the producer moves it while it drives out
    t = _drive(race, [a, b], [50, 50], t, 3)
    assert _row(race, "B", t)["status"] == "racing", "the race goes on"


def t_once_both_teams_changed_a_lap_down_counts_by_distance_again():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 25)
    t = _drive(race, [a, b], [50, 40], 0.0, (L + 200) / 10)
    t = _drive(race, [a, b], [50, 50], t, 5)
    assert _row(race, "B", t)["lapped"] == 1, "B runs a lap down"
    (a2,), t, _ = _swap(race, [a], [b], t, stand_s=30.0)       # A stands long, B gains back half a lap
    (b2,), t, _ = _swap(race, [b], [a2], t, stand_s=3.0)
    t = _drive(race, [a2, b2], [50, 50], t, 5)
    behind = (race._shown(race._entries["A"]) - race._shown(race._entries["B"])) / L
    assert behind < 1 and _row(race, "B", t)["lapped"] == 0, \
        f"both in the same lobby, B is {behind:.2f} laps behind, no lap down: {_row(race, 'B', t)}"


def t_the_stand_of_the_car_ahead_counts_in_the_gap_until_the_car_behind_changed_too():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 2015)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    (a2, b2), t, _ = _swap(race, [a, b], [], t)
    t = _drive(race, [a2, b2], [50, 50], t, 60)
    before = _row(race, "B", t)["gap_time_s"]
    _nxt, t, _ = _swap(race, [a2], [b2], t, stand_s=20.0)      # A changes again, B has not reached its box
    row = _row(race, "B", t)
    assert row["lobby"] == 2 and abs(row["gap_time_s"] - before) < 1.0, \
        f"B still in lobby 2 is {before} s behind where A passed, A's stand is no gain yet: {row}"


def t_a_red_flag_restart_keeps_every_teams_lobby():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    (a2,), t, _ = _swap(race, [a], [b], t)
    race.red_flag(t, "keep")
    for car in (a2, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a2, b], [None, None], t, 3)
    a2.box = b.box = False
    t = _drive(race, [a2, b], [40, 40], t, 30)
    race.release(t)
    _drive(race, [a2, b], [50, 50], t, 10)
    assert race.lobbies() == {"A": 2, "B": 1} and race.lobby == 2, \
        f"a restart is no change and no race start: {race.lobbies()}"


def t_only_the_old_car_standing_for_its_teams_change_is_a_change_stand():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    b.box = True
    t = _drive(race, [a, b], [50, None], t, 3)
    t = _drive(race, [a], [50], t, 8)                              # B goes quiet at a regular stop
    assert not _row(race, "B", t)["change_stand"], "a quiet car at a regular pit stop is no change stand"
    a.box = True
    t = _drive(race, [a], [None], t, 3)
    nxt = Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [nxt], [40], t, 8)                            # A's old car goes quiet, Lea drives lap 1
    assert _row(race, "A", t)["change_stand"], "the old car standing while its next car comes is a change stand"
    nxt.box = True
    t = _drive(race, [nxt], [None], t, 3)
    nxt.box = False
    t = _drive(race, [nxt], [40], t, 3)
    assert _row(race, "A", t)["driver"] == "Lea" and not _row(race, "A", t)["change_stand"], \
        "the takeover ends it"
    b.box = False
    t = _drive(race, [nxt, b], [40, 50], t, 5)
    t = _drive(race, [nxt], [40], t, 8)                            # B, a lobby behind, goes quiet on track
    row = _row(race, "B", t)
    assert row["changing"] and not row["change_stand"], f"a car quiet on track is no change stand: {row}"
    solo = rd.Race(TRACE, formation=False)
    c = Car(solo, "C", "c1", L - 15)
    t = _drive(solo, [c], [50], 0.0, 60)
    c.box = True
    t = _drive(solo, [c], [None], t, 3)
    nxt = Car(solo, "C", "c2", L - 15)
    t = _drive(solo, [nxt], [40], t, 8)
    assert not _row(solo, "C", t)["change_stand"], "a single lobby has no driver change stand"


def t_a_team_changing_more_often_than_there_are_stints_moves_no_other_team():
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_stints(2, 2)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    for _ in range(3):                                  # A's driver stays on, its session restarts each time
        a.box = True
        t = _drive(race, [a, b], [None, 50], t, 3)
        _new_lobby(a, L - 15)
        t = _drive(race, [a, b], [40, 50], t, 2)
        a.box = True
        t = _drive(race, [a, b], [None, 50], t, 3)
        a.box = False
        t = _drive(race, [a, b], [40, 50], t, 5)
    st = race.standings(t)
    rows = {r["entry"]: r for r in st["entries"]}
    assert rows["A"]["lobby"] == 2 and st["lobby"] == 2, f"no team passes the stint count: {st['lobby']}, {rows['A']}"
    assert rows["B"]["lobby"] == 1 and not race._final_car(race._entries["B"]), \
        f"A's changes leave B in its own lobby, short of the final one: {rows['B']}"
    assert race._race_count(race._entries["B"], 2) is None and not rows["B"]["finished"], \
        "B counts no final lobby laps it never changed into"
    c = Car(race, "C", "c1", L - 215, "Cid")
    t = _drive(race, [a, b, c], [40, 50, 50], t, 5)
    assert _row(race, "C", t)["lobby"] == 1, "a team seen late starts in its own first lobby"



def _late_red_flag(next_stint, stints=3, mode="keep", lapped=False, between=None):
    """A and B race lobby 1 of `stints`, C retired before a lobby crash. The restart lobby
    then seats each running team's stint 2 driver with `next_stint`, else its stint 1
    driver; B, lapped with `lapped`, leaves the box 4 s after A. `between` gets the rows
    while A is out and B still waits."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True, finish_mode="laps")
    race.set_stints(stints, 3)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    c = Car(race, "C", "c1", L - 215, "Cid")
    t = _drive(race, [a, b, c], [50, 40 if lapped else 50, 50], 0.0, (L + 200) / 10 if lapped else 60)
    race.retire("C", True, t)
    t = _drive(race, [a, b], [50, 50], t, 5)
    race.red_flag(t, mode)
    if next_stint:
        race.set_restart_stint(True)
        cars = [Car(race, "A", "a2", 0.0, "Lea"), Car(race, "B", "b2", 0.0, "Ben")]
    else:
        cars = [a, b]
    for i, car in enumerate(cars):
        _new_lobby(car, L - 15 - 20 * i)
    t = _drive(race, cars, [None, None], t, 3)
    t = _out(race, cars, t, 4, cars[0])
    if between is not None:
        between.append(race.standings(t)["entries"])
    t = _out(race, cars, t, 20, cars[1])
    return race, cars, t


def t_a_restart_in_the_next_stint_hands_each_running_team_to_its_next_driver():
    race, _cars, t = _late_red_flag(True)
    rows = {r["entry"]: r for r in race.standings(t)["entries"]}
    for e, name in (("A", "Lea"), ("B", "Ben")):
        assert rows[e]["driver"] == name and rows[e]["lobby"] == 2 and rows[e]["pit_stops"] == 1, \
            f"{e}'s stint 2 driver took over at the restart with one pit stop: {rows[e]}"
        assert rows[e]["tyre_log"] == ["restart"], \
            f"a restart into the next stint is one restart tyre event, no extra change: {rows[e]['tyre_log']}"
    assert race.standings(t)["lobby"] == 2, "the field lobby is the restart's stint"
    assert rows["C"]["lobby"] == 1 and rows["C"]["pit_stops"] == 0, f"a retired team does not move: {rows['C']}"
    assert race.lobbies() == {"A": 2, "B": 2, "C": 1} and race.take_lobbies_changed(), \
        "the moved lobbies are kept for a rebuilt race"


def t_a_restart_in_the_next_stint_counts_distance_and_gaps_like_one_in_its_own_stint():
    for mode in ("keep", "neutralise"):
        mid = []
        same, _c, t = _late_red_flag(False, mode=mode, lapped=True, between=mid)
        nxt, _c, t2 = _late_red_flag(True, mode=mode, lapped=True, between=mid)
        assert abs(t - t2) < 1e-9
        for a, b in zip(*mid, strict=True):
            for k in ("distance_m", "laps", "lapped", "gap_time_s", "interval_time_s"):
                assert a[k] == b[k], f"{mode}: while only A is out, {a['entry']}'s {k} is the same in both: {a} {b}"
        for e in "AB":
            a, b = _row(same, e, t), _row(nxt, e, t)
            for k in ("distance_m", "laps", "lapped", "gap_time_s", "interval_time_s"):
                assert a[k] == b[k], f"{mode}: {e}'s {k} counts from the same anchor in both stints: {a[k]} {b[k]}"
            assert (a["lobby"], a["pit_stops"], b["lobby"], b["pit_stops"]) == (1, 0, 2, 1), \
                f"{mode}: only the lobby and the change's pit stop differ: {a} {b}"
        assert _row(nxt, "B", t)["lapped"] == 1, "B stays a lap down through the change"


def t_a_restart_into_the_last_stint_makes_it_the_final_lobby():
    race, cars, t = _late_red_flag(True, stints=2)
    assert all(race._final_car(race._entries[e]) for e in "AB"), "both restart in the final lobby"
    assert not race._final_car(race._entries["C"]), "the retired team never reaches it"
    t = _drive(race, cars, [40, 40], t, 3.3 * L / 40)
    st = race.standings(t)
    assert st["state"] in ("finishing", "finished") and _row(race, "A", t)["finished"], \
        f"the final lobby's lap count on the restart counter takes the flag: {st['state']} {_row(race, 'A', t)}"


def t_a_restart_in_its_own_stint_needs_no_choice_and_moves_no_lobby():
    race, _cars, t = _late_red_flag(False)
    assert race.standings(t)["restart"]["next"] is False
    assert race.lobbies() == {"A": 1, "B": 1, "C": 1} and race.standings(t)["lobby"] == 1
    assert [_row(race, e, t)["pit_stops"] for e in "AB"] == [0, 0], "a restart in its stint is no pit stop"


def _stint_refused(fn):
    try:
        fn()
    except ValueError as exc:
        return str(exc)
    return None


def t_the_next_stint_is_refused_in_the_last_stint_a_solo_race_and_once_the_restart_began():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    assert _stint_refused(lambda: race.set_restart_stint(True)) == "no red flag is on"
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    race.red_flag(t, "keep")
    assert _stint_refused(lambda: race.set_restart_stint(True)) == "the stint count is not known yet"
    race.set_stints(1, 3)
    assert _stint_refused(lambda: race.set_restart_stint(True)) == "the last stint restarts in itself"
    assert race.standings(t)["restart"]["next_ok"] is False
    race.set_stints(2, 3)
    assert race.standings(t)["restart"]["next_ok"] is True
    race.set_restart_stint(True)
    race.set_restart_stint(False)
    race.set_restart_stint(True)
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    race.release(t)
    race.set_restart_stint(False)
    race.set_restart_stint(True)
    assert race.standings(t)["restart"]["next"] is True, "Restart released leaves the choice open until a box exit"
    t = _out(race, [a, b], t, 4, a)
    assert _stint_refused(lambda: race.set_restart_stint(False)) == "the restart has begun, its stint is fixed"
    assert race.standings(t)["restart"]["fixed"] is True
    solo = rd.Race(TRACE, formation=False)
    solo.set_stints(2, 3)
    c = Car(solo, "C", "c1", L - 15)
    t = _drive(solo, [c], [50], 0.0, 60)
    solo.red_flag(t, "keep")
    assert _stint_refused(lambda: solo.set_restart_stint(True)) == "a single-lobby race restarts in its stint"
    assert solo.standings(t)["restart"]["next_ok"] is False
    solo.set_restart_stint(False)


def t_the_same_restart_again_after_a_next_stint_restart_moves_no_team_twice():
    race, cars, t = _late_red_flag(True)
    race.red_flag(t, "keep", crash="repeat")
    assert _stint_refused(lambda: race.set_restart_stint(False)) == "the restart has begun, its stint is fixed"
    for i, car in enumerate(cars):
        _new_lobby(car, L - 15 - 20 * i)
    t = _drive(race, cars, [None, None], t, 3)
    t = _out(race, cars, t, 10, *cars)
    for e in "AB":
        row = _row(race, e, t)
        assert row["lobby"] == 2 and row["pit_stops"] == 1, f"the repeat restarts {e} in the same lobby: {row}"


def t_a_driver_staying_on_into_the_next_stint_restart_makes_no_pit_stop():
    for conn in ("a1", "a9"):                                 # the same sender, or the same driver registered anew
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.set_stints(3, 3)
        a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
        t = _drive(race, [a, b], [50, 50], 0.0, 60)
        race.red_flag(t, "keep")
        race.set_restart_stint(True)
        cars = [a if conn == "a1" else Car(race, "A", conn, 0.0, "Max"), Car(race, "B", "b2", 0.0, "Ben")]
        for i, car in enumerate(cars):
            _new_lobby(car, L - 15 - 20 * i)
        t = _drive(race, cars, [None, None], t, 3)
        t = _out(race, cars, t, 10, *cars)
        rows = {e: _row(race, e, t) for e in "AB"}
        assert (rows["A"]["driver"], rows["A"]["lobby"], rows["A"]["pit_stops"]) == ("Max", 2, 0), \
            f"{conn}: Max stays on into stint 2 with no pit stop: {rows['A']}"
        assert (rows["B"]["driver"], rows["B"]["lobby"], rows["B"]["pit_stops"]) == ("Ben", 2, 1), \
            f"{conn}: B's change counts its pit stop: {rows['B']}"


def t_a_repeat_of_a_restart_in_its_own_stint_opens_the_stint_choice_again():
    race, cars, t = _late_red_flag(False)
    race.red_flag(t, "keep", crash="repeat")
    assert race.standings(t)["restart"]["fixed"] is False, "no team changed stint, so the choice is open again"
    race.set_restart_stint(True)
    nxt = [Car(race, "A", "a2", 0.0, "Lea"), Car(race, "B", "b2", 0.0, "Ben")]
    for i, car in enumerate(nxt):
        _new_lobby(car, L - 15 - 20 * i)
    t = _drive(race, nxt, [None, None], t, 3)
    t = _out(race, nxt, t, 10, *nxt)
    for e, name in (("A", "Lea"), ("B", "Ben")):
        row = _row(race, e, t)
        assert (row["driver"], row["lobby"], row["pit_stops"]) == (name, 2, 1), \
            f"the repeat restarts {e} in stint 2 with its next driver: {row}"
    assert _stint_refused(lambda: race.set_restart_stint(False)) == "the restart has begun, its stint is fixed"


def t_the_next_driver_after_a_relay_restart_counts_its_pit_stop_whichever_sender_comes_first():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    doc, lobbies = json.loads(json.dumps(race.crash_state(0.0))), race.lobbies()
    new = rd.Race(TRACE, formation=False, multi_lobby=True)
    new.set_stints(3, 3)
    new.restore_lobbies(lobbies)
    new.restore_crash(doc, 0.0)
    cars = [Car(new, "A", "a2", 0.0, "Lea"), Car(new, "B", "b2", 0.0, "Ben")]
    for i, car in enumerate(cars):
        _new_lobby(car, L - 15 - 20 * i)
    t = _drive(new, cars, [None, None], t, 3)
    t = _out(new, cars, t, 10, *cars)
    for e, name in (("A", "Lea"), ("B", "Ben")):
        row = _row(new, e, t)
        assert (row["driver"], row["lobby"], row["pit_stops"]) == (name, 2, 1), \
            f"the restored grid knows {e}'s old driver, so the change counts: {row}"


def t_the_old_lobby_car_restarts_no_team_after_a_repeat_of_a_next_stint_restart():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 20)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    cars = [Car(race, "A", "a2", 0.0, "Lea"), Car(race, "B", "b2", 0.0, "Ben")]
    for i, car in enumerate(cars):
        _new_lobby(car, L - 15 - 20 * i)
    t = _drive(race, [*cars, a], [None, None, 20], t, 3)
    t = _out(race, cars, t, 10, *cars)
    race.red_flag(t, "keep", crash="repeat")
    for car in cars:
        _new_lobby(car, L - 15)
    a.box = True
    t = _drive(race, [*cars, a], [None, None, None], t, 3)
    t = _out(race, [*cars, a], t, 6, a)
    row = _row(race, "A", t)
    assert row["waiting"] and row["driver"] == "Lea", f"Max's car in its old lobby 1 session restarts nothing: {row}"


def t_a_team_reinstated_under_the_flag_restarts_with_its_next_driver_seen_before_it():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, a2 = Car(race, "A", "a1", L - 15, "Max"), Car(race, "A", "a2", 0.0, "Lea")
    b = Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    a2.loading = True
    t = _drive(race, [a, b, a2], [50, 50, None], t, 2)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    race.retire("A", True, t)
    a2.loading = False
    _new_lobby(a2, L - 15)
    t = _drive(race, [a2], [None], t, 3)
    t = _out(race, [a2], t, 10, a2)
    race.retire("A", False, t)
    t = _drive(race, [a2], [40], t, 5)
    row = _row(race, "A", t)
    assert (row["driver"], row["lobby"], row["pit_stops"], row["waiting"]) == ("Lea", 2, 1, False), \
        f"Lea's box exit while A was retired restarts A once it is reinstated: {row}"


def t_a_team_a_lobby_behind_moves_to_the_restart_stint_too():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 1115)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    _nxt, t, _ = _swap(race, [a], [b], t)
    assert (_row(race, "A", t)["lobby"], _row(race, "B", t)["lobby"]) == (2, 1)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    cars = [Car(race, "A", "a3", 0.0, "Eva"), Car(race, "B", "b2", 0.0, "Ben")]
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, cars, [None, None], t, 3)
    t = _out(race, cars, t, 10, *cars)
    assert [(_row(race, e, t)["lobby"], _row(race, e, t)["pit_stops"]) for e in "AB"] == [(3, 2), (3, 1)], \
        f"every running team restarts in stint N+1 with one pit stop: {race.standings(t)['entries']}"
    assert race.lobbies()["A"] == 3 and race.lobby == 3, "nothing passes the stint count"


def t_a_next_driver_waiting_in_its_box_before_the_flag_takes_over_at_the_restart():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    a2, b2 = Car(race, "A", "a2", L - 15, "Lea"), Car(race, "B", "b2", L - 35, "Ben")
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    t = _drive(race, [a, b, a2, b2], [50, 50, 40, 40], t, 2)        # the next lobby opens early
    a2.box = b2.box = True
    t = _drive(race, [a, b, a2, b2], [50, 50, None, None], t, 3)
    t = _drive(race, [a2, b2], [None, None], t, 3)                  # the old lobby crashes
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    t = _out(race, [a2, b2], t, 10, a2, b2)
    for e, name in (("A", "Lea"), ("B", "Ben")):
        row = _row(race, e, t)
        assert row["driver"] == name and row["lobby"] == 2 and row["pit_stops"] == 1 and not row["waiting"], \
            f"{e}'s next driver, already in the stint 2 box, restarts the team: {row}"


def t_a_next_driver_in_its_box_restarts_no_team_in_its_own_stint():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, a2 = Car(race, "A", "a1", L - 15, "Max"), Car(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [a], [50], 0.0, 60)
    t = _drive(race, [a, a2], [50, 40], t, 2)
    a2.box = True
    t = _drive(race, [a, a2], [50, None], t, 3)
    t = _drive(race, [a2], [None], t, 3)
    race.red_flag(t, "keep")
    t = _out(race, [a2], t, 10, a2)
    row = _row(race, "A", t)
    assert row["waiting"] and row["driver"] == "Max", f"without the next stint the old session's next car waits: {row}"


def t_the_restart_stint_survives_a_relay_restart():
    race, cars, _t0, t = _held()
    race.multi_lobby = True
    race.set_stints(3, 3)
    race.set_restart_stint(True)
    doc = json.loads(json.dumps(race.crash_state(0.0)))
    assert (doc["grid"]["stint"], doc["grid"]["next"]) == (1, True), doc["grid"]
    new = rd.Race(TRACE, formation=False, multi_lobby=True)
    new.set_stints(3, 3)
    new.restore_crash(doc, 0.0)
    view = new.standings(t)["restart"]
    assert (view["stint"], view["next"], view["next_ok"], view["fixed"]) == (1, True, True, False), view
    for key in ("stint", "next"):
        old = copy.deepcopy(doc)
        del old["grid"][key]
        back = rd.Race(TRACE, formation=False, multi_lobby=True)
        back.restore_crash(old, 0.0)
        assert back.standings(t)["restart"]["next"] is (key != "next"), f"an older state without {key} restores"
    for bad in ({"next": 1}, {"stint": 0}, {"stint": True}, {"stint": 1.5}):
        broken = copy.deepcopy(doc)
        broken["grid"].update(bad)
        assert _stint_refused(lambda d=broken: rd.Race(TRACE, formation=False).restore_crash(d, 0.0)), bad



def t_the_old_car_still_in_its_session_restarts_no_team_in_the_next_stint():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 115, "Ann")
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.red_flag(t, "keep")                                   # every car keeps sending
    race.set_restart_stint(True)
    a.box = True
    t = _drive(race, [a, b], [None, 30], t, 3)
    t = _out(race, [a, b], t, 5, a)
    row = _row(race, "A", t)
    assert row["waiting"] and row["lobby"] == 1 and row["driver"] == "Max", \
        f"the old driver's box exit in its old session is no restart in the next stint: {row}"


def t_a_restart_stint_needs_a_red_flag_or_its_hold():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 30)
    race.red_flag(t, "keep")
    t = _drive(race, [a, b], [30, 30], t, 2)
    race.release(t)                                            # a mis-press: every car counts on in its session
    assert _stint_refused(lambda: race.set_restart_stint(True)) == "no red flag is on"


def t_a_restart_into_the_next_stint_never_passes_a_shrunk_stint_count():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(2, 3)
    a = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [a], [50], 0.0, 60)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    race.set_stints(1, 3)                                      # the Schedule lost its last row
    nxt = Car(race, "A", "a2", 0.0, "Lea")
    _new_lobby(nxt, L - 15)
    t = _drive(race, [nxt], [None], t, 3)
    t = _out(race, [nxt], t, 5, nxt)
    assert race.lobbies() == {"A": 1} and race.lobby == 1, f"nothing passes the stint count: {race.lobbies()}"
    assert _row(race, "A", t)["pit_stops"] == 0, "a restart that changes no lobby counts no change"



def t_a_retired_team_with_a_car_in_the_restart_box_does_not_move():
    for before in (True, False):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.set_stints(3, 3)
        a, c = Car(race, "A", "a1", L - 15), Car(race, "C", "c1", L - 215)
        t = _drive(race, [a, c], [50, 50], 0.0, 60)
        if before:
            race.retire("C", True, t)
        race.red_flag(t, "keep")
        if not before:
            race.retire("C", True, t)
        race.set_restart_stint(True)
        cars = [Car(race, "A", "a2", 0.0), Car(race, "C", "c2", 0.0)]
        for car in cars:
            _new_lobby(car, L - 15)
        t = _drive(race, cars, [None, None], t, 3)
        t = _out(race, cars, t, 10, *cars)
        row = _row(race, "C", t)
        assert row["lobby"] == 1 and row["pit_stops"] == 0 and race.lobbies()["C"] == 1, \
            f"a team retired {'before' if before else 'under'} the flag stays in its lobby: {row}"
        assert _row(race, "A", t)["lobby"] == 2


def t_a_next_driver_whose_sender_was_loading_before_the_flag_restarts_its_team():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, a2 = Car(race, "A", "a1", L - 15, "Max"), Car(race, "A", "a2", 0.0, "Lea")
    t = _drive(race, [a], [50], 0.0, 60)
    a2.loading = True
    t = _drive(race, [a, a2], [50, None], t, 2)                 # the next driver's sender connects in a menu
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    a2.loading = False
    _new_lobby(a2, L - 15)
    t = _drive(race, [a2], [None], t, 3)
    assert not race._cars["a2"].restart_ready, "a car seen before the flag is no restart lobby car"
    t = _out(race, [a2], t, 10, a2)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["lobby"] == 2 and row["pit_stops"] == 1 and not row["waiting"], \
        f"the next driver connected before the flag restarts the team in the next stint: {row}"


def t_a_new_crash_during_a_next_stint_restart_leaves_the_waiting_team_in_its_own_lobby():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.set_stints(3, 3)
    a, b = Car(race, "A", "a1", L - 15), Car(race, "B", "b1", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 60)
    race.red_flag(t, "keep")
    race.set_restart_stint(True)
    cars = [Car(race, "A", "a2", 0.0), Car(race, "B", "b2", 0.0)]
    for car in cars:
        _new_lobby(car, L - 15)
    t = _drive(race, cars, [None, None], t, 3)
    t = _out(race, cars, t, 10, cars[0])
    race.red_flag(t, "keep", crash="new")
    view = race.standings(t)["restart"]
    assert (view["stint"], view["next"]) == (2, False), f"the new crash's grid starts in the field lobby: {view}"
    t = _out(race, cars, t, 10, cars[1])
    row = _row(race, "B", t)
    assert _row(race, "A", t)["lobby"] == 2 and row["waiting"] and row["lobby"] == 1 and row["pit_stops"] == 0, \
        f"B's exit from the old restart lobby restarts nothing; it waits in its own lobby for the new crash's: {row}"


# -- Race Control ends the race under the red flag (#1443) ----------------------------
_FROZEN = ("entry", "distance_m", "laps", "gap_s", "interval_s", "gap_time_s", "interval_time_s", "lapped",
           "pit_stops", "correction_m", "lobby", "class", "class_pos", "class_gap_s", "class_interval_s",
           "class_lapped", "class_gap_time_s", "class_interval_time_s")
_HEADER = ("lap", "lobby_lap", "classes", "class_lap", "class_counts", "class_count", "class_lobby_lap", "lobby")


def _end_crash(mode="keep", multi_lobby=False, hand=True):
    """A, B, C and D: D retired, C dropped 8 s before the lobby crash and Race Control
    confirmed its DC; under the flag Race Control swaps B and C. The lobby stays silent."""
    race = rd.Race(TRACE, formation=False, multi_lobby=multi_lobby)
    if multi_lobby:
        race.set_stints(3, None)
    race.set_classes({"A": "GT3", "B": "GT4", "C": "GT3", "D": "GT4"})
    cars = [Car(race, e, e.lower(), g) for e, g in (("A", L - 15), ("B", L - 115), ("C", L - 400), ("D", L - 600))]
    t = _drive(race, cars, [50] * 4, 0.0, 40)
    race.retire("D", True, t)
    t = _drive(race, cars[:3], [50] * 3, t, 2)
    t = _drive(race, cars[:2], [50, 50], t, 8)
    race.red_flag(t + 10, mode, dc={"C"})
    if hand:
        race.set_restart_order(["A", "C", "B"], race._grid["rev"])
    return race, cars, t + 60


def _frozen(rows):
    return [{k: r[k] for k in _FROZEN} for r in rows]


def t_ending_under_the_red_flag_makes_the_frozen_standings_the_result():
    for multi in (False, True):
        for mode in ("keep", "neutralise"):
            race, _cars, now = _end_crash(mode, multi)
            before = race.standings(now)
            assert before["restart"]["end_ok"], f"{mode}: offered under the flag before the restart"
            race.end_red_flag(now)
            after = race.standings(now + 30)
            what = f"multi_lobby={multi} {mode}"
            assert after["state"] == "finished" and after["red_flag"] is None, f"{what}: the race reads finished"
            assert after["result_frozen"] is True and "result_frozen" not in before, f"{what}: the desks see the end"
            assert _frozen(after["entries"]) == _frozen(before["entries"]), \
                f"{what}: order, laps, gaps and intervals are the frozen ones: {after['entries']} {before['entries']}"
            assert {k: after[k] for k in _HEADER} == {k: before[k] for k in _HEADER}, f"{what}: the lap header too"
            got = {r["entry"]: (r["status"], r["finished"], r["waiting"]) for r in after["entries"]}
            assert got == {"A": ("racing", True, False), "C": ("racing", True, False), "B": ("racing", True, False),
                           "D": ("retired", False, False)}, \
                f"{what}: classified like a plain finish, the DC car C where the frozen standings put it, D DNF: {got}"
            assert [r["entry"] for r in after["entries"]] == ["A", "C", "B", "D"], f"{what}: Race Control's order"
            assert not after["restart"]["end_ok"] and not after["restart"]["open"] and not after["restart"]["hold"], \
                f"{what}: nothing of the restart is open: {after['restart']}"


def t_a_plain_finish_under_the_red_flag_gives_the_same_frozen_result():
    for mode in ("keep", "neutralise"):
        ended, _c, now = _end_crash(mode)
        ended.end_red_flag(now)
        plain, _c, now = _end_crash(mode)
        before = plain.standings(now)
        plain.finish(now)
        assert plain.standings(now + 5) == ended.standings(now + 5), f"{mode}: Finish under the flag is the same end"
        assert _frozen(plain.standings(now + 5)["entries"]) == _frozen(before["entries"]), mode


def _flag_then_red(red):
    """A takes the flag of a two-lap race, B and C stop short of it; RED FLAG with `red`."""
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    cars = [Car(race, e, e.lower(), g) for e, g in (("A", L - 15), ("B", L - 400), ("C", L - 800))]
    t = _drive(race, cars, [50] * 3, 0.0, (2 * L + 5) / 50 + 1)
    if red:
        race.red_flag(t + 1, "keep")
    return race, t + 20


def t_after_the_leaders_flag_the_end_classifies_by_the_flag():
    plain, now = _flag_then_red(False)
    plain.finish(now)
    for end in ("end_red_flag", "finish"):
        race, now = _flag_then_red(True)
        assert race.standings(now)["state"] == "finishing" and race.red_flagged
        getattr(race, end)(now)
        st = race.standings(now)
        assert st["state"] == "finished" and st["red_flag"] is None and not race.result_frozen, end
        assert st["entries"] == plain.standings(now)["entries"], \
            f"{end}: the held cars short of the flag are classified with their gaps as without the red flag: {st}"


def t_ending_under_the_red_flag_is_refused_outside_the_flag_and_once_the_restart_began():
    race, _c, now = _end_crash()
    race.release(now)
    _end_refused(race, now, "no red flag", "after Restart released")
    race, cars, _t0, t = _held()
    t = _out(race, cars, t, 5, cars[0])
    assert not race.standings(t)["restart"]["end_ok"], "the desks no longer offer it once a car left the box"
    _end_refused(race, t, "restart has begun", "a car left the restart box")
    race.red_flag(t, "keep", crash="repeat")
    assert race.standings(t)["restart"]["end_ok"], "the same restart again holds every car on its grid place"
    race.end_red_flag(t)
    _end_refused(race, t + 1, "finished", "a second end")
    _end_refused(rd.Race(TRACE, formation=False), 1.0, "no red flag", "a race never held")


def _end_refused(race, now, why, what):
    before = race.standings(now)
    try:
        race.end_red_flag(now)
    except ValueError as exc:
        assert why in str(exc), f"{what}: the refusal says why: {exc}"
    else:
        raise AssertionError(f"{what}: the end is refused")
    assert race.standings(now) == before, f"{what}: a refused end changes nothing"


def t_after_the_end_no_sample_changes_the_result():
    race, cars, _t0, t = _held()
    race.end_red_flag(t)
    result = race.standings(t)
    t = _out(race, cars, t, 30, *cars)
    assert race.standings(t)["entries"] == result["entries"], "cars leaving the restart box change nothing"
    assert race.restart_go()["ended"], "the GO countdowns see the restart over"


def _kept(rows):
    return [{k: r[k] for k in _FROZEN + ("status", "finished", "driver")} for r in rows]


def t_an_ended_race_survives_a_relay_restart():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    result = race.standings(now)
    new, _moved, shift = _relay_restart(race, retired=("D",))
    back = new.standings(now + shift)
    assert back["state"] == "finished" and back["red_flag"] is None, "the end comes back, never the red flag"
    assert _kept(back["entries"]) == _kept(result["entries"]), f"the result comes back: {back['entries']}"
    assert not new.take_crash_changed(), "a restored end is already saved"
    assert not new.red_flagged and new.result_frozen


def t_a_broken_end_time_is_ignored():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    good = json.loads(json.dumps(race.crash_state(0.0)))
    for bad in ("x", float("nan"), True):
        doc = dict(good, ended_wall=bad)
        new = rd.Race(TRACE, formation=False)
        try:
            new.restore_crash(doc, 0.0)
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"a malformed end time raises: {bad!r}")
        assert not new.result_frozen and new._grid is None, "nothing changed"


def _changed(change, after_end, hand=False, later=0.0):
    """The result of `_end_crash` with `change(race, now)` made `later` seconds after the
    end or, as the view under the flag would show it, just before it."""
    race, _cars, now = _end_crash(hand=hand)
    if not after_end:
        change(race, now)
    race.end_red_flag(now)
    if after_end:
        change(race, now + later)
    return race, race.standings(now + later)["entries"]


def _as_under_the_flag(change, what, hand=False):
    race, after = _changed(change, True, hand)
    _late, later = _changed(change, True, hand, later=300.0)
    assert [{k: v for k, v in r.items() if k != "quiet_s"} for r in later] == \
        [{k: v for k, v in r.items() if k != "quiet_s"} for r in after], f"{what} later gives the same result"
    _race, before = _changed(change, False, hand)
    assert after == before, f"{what} after the end follows the red flag rules: {after} {before}"
    _plain, untouched = _changed(lambda r, n: None, True, hand)
    assert after != untouched, f"{what} changes the result"
    return race, after


def t_a_retirement_after_the_end_regaps_from_the_new_grid_leader():
    _race, rows = _as_under_the_flag(lambda r, n: r.retire("A", True, n), "retiring the leader")
    got = {r["entry"]: (r["status"], r["finished"]) for r in rows}
    assert got["A"] == ("retired", False) and rows[-1]["entry"] in ("A", "D"), f"A is a DNF: {rows}"
    assert rows[0]["entry"] == "B" and rows[0]["gap_time_s"] == 0.0, f"B leads, the delays follow it: {rows}"


def t_a_reinstatement_after_the_end_undoes_the_dnf():
    def undo(race, now):
        race.retire("D", False, now)
    race, rows = _as_under_the_flag(undo, "reinstating D")
    row = next(r for r in rows if r["entry"] == "D")
    assert row["status"] == "racing" and row["finished"], f"D is classified again: {row}"


def t_a_distance_correction_after_the_end_regaps_that_car():
    _race, rows = _as_under_the_flag(lambda r, n: r.correct("C", 700.0), "C +700 m")
    assert [r["entry"] for r in rows][:3] == ["A", "C", "B"], f"C moves ahead of B: {rows}"
    _race, rows = _as_under_the_flag(lambda r, n: r.correct("B", -800.0), "B -800 m with a hand order", hand=True)
    assert [r["entry"] for r in rows][:3] == ["A", "C", "B"], f"the hand order keeps its slots: {rows}"


def t_a_pit_correction_after_the_end_counts():
    _race, rows = _as_under_the_flag(lambda r, n: r.correct("B", 0.0, 1), "a pit stop for B")
    assert next(r for r in rows if r["entry"] == "B")["pit_stops"] == 1, rows


def t_after_the_end_nothing_of_the_restart_moves():
    race, _cars, now = _end_crash(multi_lobby=True)
    twin, _cars, _now = _end_crash(multi_lobby=True)
    twin.restart_point(twin._red["silent_at"] - 20, {"A": (2000.0, None), "B": (1900.0, None), "C": (1800.0, None)},
                       "rc:Anna")
    assert race.standings(now)["restart"]["next_ok"], "the next stint is offered before the end"
    race.end_red_flag(now)
    before, result = race.crash_state(0.0), race.standings(now)["entries"]
    rows = {"A": (2000.0, None), "B": (1900.0, None), "C": (1800.0, None)}
    for name, act in (("release", lambda: race.release(now)),
                      ("restart mode", lambda: race.set_restart_mode("neutralise")),
                      ("restart point", lambda: race.restart_point(race._red["silent_at"] - 20, rows, "rc:Anna")),
                      ("restart order", lambda: race.set_restart_order(["B", "A", "C"], race._grid["rev"])),
                      ("restart stint", lambda: race.set_restart_stint(True))):
        try:
            act()
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{name} is refused after the end")
        assert race.crash_state(0.0) == before, f"{name} changes nothing"
    assert not race.override_change("A", "a", now + 5), "no driver change after the end"
    race.finish(now + 5)
    assert race.crash_state(0.0) == before and race.standings(now + 5)["entries"] == result, \
        "a Finish after the end changes nothing"


def t_a_car_reinstated_after_the_end_goes_back_to_its_grid_row_even_after_its_box_exit():
    race, cars, _t0, t = _held()
    race.retire("C", True, t)
    t = _out(race, cars, t, 20, cars[2])
    assert race.standings(t)["restart"]["end_ok"], "a retired car's exit begins no restart"
    stopped = race._stopped
    race.end_red_flag(t)
    race.retire("C", False, t + 1)
    twin, _cars, _t0, t2 = _held()
    twin.retire("C", True, t2)
    twin.retire("C", False, t2)
    twin.end_red_flag(t2)
    got, want = race.standings(t + 1)["entries"], twin.standings(t2)["entries"]
    keys = _FROZEN + ("status", "finished")
    assert [{k: r[k] for k in keys} for r in got] == [{k: r[k] for k in keys} for r in want], \
        f"C is back on its grid row as if reinstated before its exit: {got} {want}"
    assert not race.restart_begun() and race._stopped == stopped, "nothing restarts after the end"


def t_an_estimate_cleared_or_a_rejoin_mark_after_the_end_is_refused():
    race = rd.Race(TRACE, formation=False)
    cars = [Car(race, e, e.lower(), g) for e, g in (("A", L - 15), ("B", L - 115), ("C", L - 400))]
    t = _drive(race, cars, [50] * 3, 0.0, 40)
    t = _drive(race, cars[:2], [50, 50], t, 20)
    race.estimate("C", "B", 5.0, t)
    t = _drive(race, cars[:2], [50, 50], t, 5)
    race.red_flag(t + 10, "keep")
    race.end_red_flag(t + 60)
    result = race.standings(t + 60)["entries"]
    assert next(r for r in result if r["entry"] == "C")["status"] == "est", result
    for name, act in (("clearing the estimate", lambda: race.clear_estimate("C")),
                      ("a rejoin mark", lambda: race.rejoin("A", True))):
        try:
            act()
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{name} is refused after the end")
        assert race.standings(t + 60)["entries"] == result, f"{name} changes nothing"


def t_an_estimate_after_the_end_is_refused_like_after_a_finish():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    try:
        race.estimate("C", "B", 2.0, now)
    except ValueError:
        assert not race._est, "nothing is estimated"
    else:
        raise AssertionError("no estimate after the end")


def t_a_change_after_the_end_survives_a_relay_restart():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    race.correct("C", 600.0)
    result = race.standings(now)["entries"]
    new, _moved, shift = _relay_restart(race, presets={"C": 600.0}, retired=("D",))
    back = new.standings(now + shift)["entries"]
    assert _kept(back) == _kept(result), f"the corrected result comes back: {back} {result}"
    new.retire("A", True, now + shift)
    rows = new.standings(now + shift)["entries"]
    assert next(r for r in rows if r["entry"] == "A")["status"] == "retired", \
        f"a change after a relay restart applies from there, with the saved delays: {rows}"
    new.correct("B", -200.0)
    row = next(r for r in new.standings(now + shift)["entries"] if r["entry"] == "B")
    assert row["distance_m"] == 2185.0 and row["finished"], \
        f"a distance correction after a relay restart moves the distance, never the saved delay: {row}"


def t_a_driver_name_set_after_the_end_reaches_the_result():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    race.set_driver_name("A", "Driver", "Max Fix")
    assert _row(race, "A", now)["driver"] == "Max Fix", "a name fix reaches the result as after a plain finish"
    doc = json.loads(json.dumps(race.crash_state(1000.0)))
    new = rd.Race(TRACE, formation=False)
    new.set_driver_name("A", "Driver", "Max Fix")
    new.restore_crash(doc, 2000.0)
    assert _row(new, "A", now)["driver"] == "Max Fix", "also after a relay restart"
    new.set_driver_name("A", "Driver", "")
    assert _row(new, "A", now)["driver"] == "Driver", "a removed name shows the registered one again"


def t_a_red_flag_after_the_frozen_end_is_refused():
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    before, state = race.standings(now + 5), race.crash_state(0.0)
    try:
        race.red_flag(now + 5, "keep")
    except ValueError as exc:
        assert "ended under the red flag" in str(exc), exc
    else:
        raise AssertionError("a red flag over the frozen result is refused")
    assert race.standings(now + 5) == before and race.crash_state(0.0) == state and race.crash == 1, \
        "a refused red flag opens no crash"



# -- driver change hiccups (#1439) ----------------------------------------------------
def _hiccup(rival_behind=False):
    """A's next car leaves its box while A's old car still races at 50 m/s; B races 5 m
    ahead of A, C (with `rival_behind`) 400 m behind."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    field = [old, b] + ([Car(race, "C", "c1", L - 415, "Kim")] if rival_behind else [])
    t = _drive(race, field, [50] * len(field), 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    new.box = True
    t = _drive(race, field + [new], [50] * len(field) + [None], t, 3)
    new.box = False
    exit_t, at_exit = t + 0.1, _row(race, "A", t)["distance_m"] + 5.0
    cars = field + [new]
    t = _drive(race, cars, [50] * len(field) + [40], t, 5)
    return race, cars, t, exit_t, at_exit


def _speeds(cars, old=50, new=40):
    return [old if c.conn == "a1" else new if c.conn == "a2" else 50 for c in cars]


def _stand_old(race, cars, t, seconds=6):
    """A's old car stands in its box; (time, A's distance) where its stand began."""
    old = cars[0]
    old.box = True
    stop_t, stop_d = t + 0.1, _row(race, "A", t)["distance_m"]
    return _drive(race, cars, _speeds(cars, old=None), t, seconds), stop_t, stop_d


def t_a_next_car_that_left_its_box_before_the_old_car_stood_waits_for_race_control():
    race, cars, t, _exit_t, _d = _hiccup()
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"] == {"conn": "a2", "driver": "Lea", "anchors": ["exit", "now"]}, \
        f"the team stays on its old car, marked, with the anchors that place it: {row}"
    assert _row(race, "B", t)["early_exit"] is None
    assert race.take_early_exits() == ["A"] and race.take_early_exits() == [], "each mark is reported once"
    t, _stop_t, _stop_d = _stand_old(race, cars, t)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2", f"the old car's stand takes nothing over: {row}"
    assert row["early_exit"]["anchors"] == ["exit", "stop", "now"], row["early_exit"]
    new = cars[-1]
    assert new.lap() <= rd.MAX_CHANGE_LAP
    new.box = True
    t = _drive(race, cars, _speeds(cars, old=None, new=None), t, 3)
    new.box = False
    t = _drive(race, cars, _speeds(cars, old=None), t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2" and row["pit_stops"] == 0, \
        f"a later box exit of the marked car after the old car stood takes nothing over either: {row}"
    cars[0].on_track = False
    t = _drive(race, cars[1:], _speeds(cars[1:]), t, rd.NO_DATA_S + 1)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2", \
        f"nor once the old car went quiet: {row}"


def t_dismissing_an_early_box_exit_keeps_the_team_on_its_old_car():
    race, cars, t, _exit_t, _d = _hiccup()
    assert race.dismiss_early("A") and not race.dismiss_early("A"), "one mark, dismissed once"
    assert not race.dismiss_early("B")
    t = _drive(race, cars, _speeds(cars), t, 3)
    row = _row(race, "A", t)
    assert row["early_exit"] is None and row["driver"] == "Max", f"the next sample marks nothing again: {row}"
    t, _stop_t, _stop_d = _stand_old(race, cars, t)
    new = cars[-1]
    new.box = True
    t = _drive(race, cars, _speeds(cars, old=None, new=None), t, 3)
    new.box = False
    t = _drive(race, cars, _speeds(cars, old=None), t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["pit_stops"] == 1, \
        f"after the dismissal its next box exit is a normal change: {row}"
    race, cars, t, _exit_t, _d = _hiccup()
    race.dismiss_early("A")
    new = cars[-1]
    new.along += 2 * L                                    # on lap 3 of its lobby it stops again
    new.box = True
    t = _drive(race, cars, _speeds(cars, new=None), t, 3)
    new.box = False
    t = _drive(race, cars, _speeds(cars), t, 3)
    assert new.lap() > rd.MAX_CHANGE_LAP and _row(race, "A", t)["early_exit"] is None, \
        "a later pit stop past lap 2 is no early exit"


def t_an_early_box_exit_whose_sender_was_dropped_can_still_be_dismissed():
    race, cars, t, _exit_t, _d = _hiccup()
    t = _drive(race, cars[:2], [50, 50], t, rd.CAR_FORGET_S + rd.PRUNE_EVERY_S + 1)
    assert "a2" not in race._cars, "the quiet next car was forgotten"
    assert _row(race, "A", t)["early_exit"] == {"conn": None, "driver": "Lea", "anchors": []}, \
        "a forgotten car offers no Change now"
    assert race.dismiss_early("A") and _row(race, "A", t)["early_exit"] is None


def t_a_red_flag_or_a_retirement_ends_an_early_box_exit_mark():
    race, cars, t, _exit_t, _d = _hiccup()
    race.red_flag(t, "keep")
    assert _row(race, "A", t)["early_exit"] is None, "the restart puts every team anew"
    race, cars, t, _exit_t, _d = _hiccup()
    race.retire("A", True, t)
    assert _row(race, "A", t)["early_exit"] is None, "a retired team has nothing to decide"


def _leaves_box(race, cars, new, t, speeds=None):
    speeds = speeds or [50] * len(cars)
    new.box = True
    t = _drive(race, cars + [new], speeds + [None], t, 3)
    new.box = False
    return _drive(race, cars + [new], speeds + [40], t, 3)


def t_no_early_exit_before_the_team_counts_or_once_it_waits_for_a_rejoin_or_finished():
    race = rd.Race(TRACE, formation=True, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _leaves_box(race, [old, b], Car(race, "A", "a2", L - 15, "Lea"), 0.0)
    assert _row(race, "A", t)["distance_m"] is None and _row(race, "A", t)["early_exit"] is None, \
        "a car leaving its box before the race counts is no early exit"
    race, cars, t, _exit_t, _d = _hiccup()
    race.dismiss_early("A")
    old = cars[0]
    old.along = -5.0                                      # the old driver's counter drops on track
    t = _drive(race, cars, _speeds(cars), t, 2)
    assert race._entries["A"].held
    t = _leaves_box(race, cars[:2], cars[-1], t)
    assert _row(race, "A", t)["early_exit"] is None, "a team waiting for its rejoin is no early exit"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 60)
    race.finish(t)
    t = _leaves_box(race, [old, b], Car(race, "A", "a2", L - 15, "Lea"), t)
    assert _row(race, "A", t)["early_exit"] is None, "after the finish nothing is marked"


def t_only_the_car_of_an_early_box_exit_takes_a_backdated_anchor():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 60)
    old.box = True
    t = _drive(race, [old, b], [None, 50], t, 4)
    old.box = False
    t = _drive(race, [old, b], [40, 50], t, 10)            # a pit stop, the same car drives on
    before = _row(race, "A", t)
    new = Car(race, "A", "a2", L - 15, "Lea")
    new.along += 4 * L                                    # lap 4 of its lobby: no early exit
    t = _leaves_box(race, [old, b], new, t, [40, 50])
    assert _row(race, "A", t)["early_exit"] is None
    for conn in ("a1", "a2"):
        for anchor in ("exit", "stop"):
            try:
                race.override_change("A", conn, t, anchor=anchor)
            except ValueError as exc:
                assert "early box exit" in str(exc), exc
            else:
                raise AssertionError(f"{anchor} on {conn}: only a marked car counts from a box stop or exit")
    row = _row(race, "A", t)
    assert (row["driver"], row["lobby"], row["pit_stops"]) == ("Max", 1, before["pit_stops"]), \
        f"a refused anchor counts no change: {row}"


def t_a_backdated_change_needs_the_cars_way_since_that_point():
    race, cars, t, _exit_t, _d = _hiccup()
    t = _drive(race, cars, _speeds(cars), t, rd.HISTORY_S + 5)
    try:
        race.override_change("A", "a2", t, anchor="exit")
    except ValueError as exc:
        assert "no longer kept" in str(exc), exc
    else:
        raise AssertionError("a box exit older than the kept way is refused")


def t_a_jump_no_car_can_drive_adds_nothing_to_its_way():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    car = Car(race, "A", "a1", L - 15, "Max")
    t = _drive(race, [car], [50], 0.0, 2)
    before = race._cars["a1"].odo
    car.along += L / 3
    car.send(t + 0.1)
    _drive(race, [car], [50], t + 0.1, 1)
    assert abs(race._cars["a1"].odo - before - 50 - 5) < 6, \
        f"a session load moves the car, not its way: {race._cars['a1'].odo - before}"


def t_a_car_leaving_its_box_while_the_old_car_creeps_in_its_box_is_no_early_exit():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    new.box = old.box = True
    t = _drive(race, [old, b, new], [None, 50, None], t, 6)
    t = _drive(race, [old, b, new], [1.5, 50, None], t, 1)          # the old car rolls in its box
    new.box = False
    t = _drive(race, [old, b, new], [1.5, 50, 40], t, 3)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["early_exit"] is None, f"the stand set the anchor: a change: {row}"

def t_a_car_leaving_its_box_while_the_old_car_begins_its_stand_is_no_early_exit():
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 60)
    new = Car(race, "A", "a2", L - 15, "Lea")
    new.box = True
    t = _drive(race, [old, b, new], [50, 50, None], t, 3)
    old.box = True
    t = _drive(race, [old, b, new], [None, 50, None], t, 0.5)       # standing, not yet a stand
    new.box = False
    t = _drive(race, [old, b, new], [None, 50, 40], t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["early_exit"] is None and race.take_early_exits() == [], \
        f"it takes over from its box exit, unmarked: {row}"


def t_change_now_counts_from_the_anchor_race_control_picks():
    race, cars, t, exit_t, at_exit = _hiccup()
    t, stop_t, stop_d = _stand_old(race, cars, t)
    t = _drive(race, cars, _speeds(cars, old=None), t, 4)
    want = {"now": stop_d, "stop": stop_d + 40 * (t - stop_t), "exit": at_exit + 40 * (t - exit_t)}
    for anchor, at in want.items():
        twin, tw_cars = copy.deepcopy((race, cars))
        assert twin.override_change("A", "a2", t, anchor=anchor), anchor
        row = _row(twin, "A", t)
        assert row["driver"] == "Lea" and abs(row["distance_m"] - at) < 25, \
            f"{anchor}: the metres the car drove since that point: {row['distance_m']} vs {at}"
        assert row["pit_stops"] == 1 and row["lobby"] == 2 and row["early_exit"] is None, \
            f"{anchor}: one pit stop for the change, the mark resolved: {row}"
        stall = twin._entries["A"].stall
        assert (stall is None) == (anchor != "now") and (stall is None or abs(stall[1] - t) < 0.2), \
            f"{anchor}: a car on its way at the anchor had no stand: {stall}"
        t2 = _drive(twin, tw_cars, _speeds(tw_cars, old=None), t, 2)
        assert abs(_row(twin, "A", t2)["distance_m"] - (at + 80)) < 25, f"{anchor}: it counts on from there"


def t_a_backdated_change_rewrites_the_teams_history_for_the_gaps_behind_it():
    race, cars, t, exit_t, at_exit = _hiccup(rival_behind=True)
    t = _drive(race, cars, _speeds(cars), t, 10)
    assert race.override_change("A", "a2", t, anchor="exit")
    a, c = _row(race, "A", t), _row(race, "C", t)
    assert abs(a["distance_m"] - (at_exit + 40 * (t - exit_t))) < 25, a
    passed = exit_t + (c["distance_m"] - at_exit) / 40
    order = [r["entry"] for r in race.standings(t)["entries"]]
    assert order == ["B", "A", "C"] and at_exit < c["distance_m"], (order, c, at_exit)
    assert abs(c["interval_s"] - (t - passed)) < 0.5, \
        f"C compares with the next car's way since its box exit: {c['interval_s']} vs {t - passed}"


def t_a_marked_car_leaving_its_box_as_the_old_car_stops_takes_nothing_over():
    race, cars, t, _exit_t, _d = _hiccup()
    old, new = cars[0], cars[-1]
    new.box = True
    t = _drive(race, cars, _speeds(cars, new=None), t, 3)
    old.box, new.box = True, False
    t = _drive(race, cars, _speeds(cars, old=None), t, 6)
    row = _row(race, "A", t)
    assert new.lap() <= rd.MAX_CHANGE_LAP and row["driver"] == "Max" and row["early_exit"]["conn"] == "a2", \
        f"a box exit as the old car's stand begins is no takeover for the marked car: {row}"

def t_a_backdated_change_after_the_flag_counts_the_way_only_to_the_flag():
    race, cars, t, exit_t, at_exit = _hiccup()
    t = _drive(race, cars, _speeds(cars), t, 5)
    race.finish(t)
    at_flag = copy.deepcopy(race)
    assert at_flag.override_change("A", "a2", t, anchor="exit")
    flag = _row(at_flag, "A", t)["distance_m"]
    assert abs(flag - (at_exit + 40 * (t - exit_t))) < 25, flag
    later = _drive(race, cars, _speeds(cars), t, 60)
    assert race.override_change("A", "a2", later, anchor="exit")
    assert abs(_row(race, "A", later)["distance_m"] - flag) < 1, \
        f"a minute after the flag it counts no metres past the flag: {_row(race, 'A', later)['distance_m']} vs {flag}"


def _restarted(marks, early_first=True):
    """A race rebuilt after a relay restart with `marks` restored; Lea (A's early car) and,
    unless only she sends, Max (A's old car) and Ann send again on new connections."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early(marks)
    lea = Car(race, "A", "x2", 2 * L - 15, "Lea")
    old, b = Car(race, "A", "x1", 3 * L - 15, "Max"), Car(race, "B", "y1", 3 * L - 10, "Ann")
    cars = [lea, old, b] if early_first else [old, b, lea]
    return race, cars, _drive(race, cars, [40 if c is lea else 50 for c in cars], 0.0, 30)


def t_an_early_box_exit_survives_a_relay_restart_and_its_driver_waits():
    race, _cars, _t, _e, _d = _hiccup()
    marks = race.early_marks()
    assert marks == {"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Max"}}, marks
    for early_first in (True, False):
        race, cars, t = _restarted(marks, early_first)
        row = _row(race, "A", t)
        assert row["driver"] == "Max" and row["early_exit"] == {"conn": "x2", "driver": "Lea", "anchors": ["now"]}, \
            f"the early car never counts by itself after a restart, whoever sends first: {row}"
        assert race.early_marks() == marks, \
            "the saved mark keeps its senders; the only new car of that name is the early car"
        assert race.override_change("A", "x2", t, anchor="now")
        assert _row(race, "A", t)["driver"] == "Lea" and race.early_marks() == {}
    race, (old, b, lea), t = _restarted(marks, early_first=False)
    lea.along = old.along
    t = _drive(race, [old, b, lea], [50, 50, 50], t, 2)
    t = _drive(race, [b, lea], [50, 50], t, rd.NO_DATA_S + 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "x2", \
        f"nor does it take a quiet old car over from the same spot: {row}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early(marks)
    lea, b = Car(race, "A", "a2", 2 * L - 15, "Lea"), Car(race, "B", "y1", 3 * L - 10, "Ann")
    t = _drive(race, [lea, b], [40, 50], 0.0, 30)
    row = _row(race, "A", t)
    assert row["distance_m"] is None and row["early_exit"]["anchors"] == ["now"], \
        f"alone it waits, marked, instead of counting: {row}"
    assert race.override_change("A", "a2", t)
    t = _drive(race, [lea, b], [40, 50], t, 5)
    row = _row(race, "A", t)
    t = _drive(race, [lea, b], [40, 50], t, 5)
    later = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["distance_m"] is not None and later["distance_m"] > row["distance_m"] + 150, \
        f"Change now lets it count like a late sender: {row} {later}"
    assert (later["lobby"], later["pit_stops"]) == (2, 1), f"a driver change into the next lobby: {later}"
    assert race.take_lobbies_changed(), "its lobby is kept"


def _pair(marks, conns, names, early_first):
    """A rebuilt race with `marks`: A's old car and early car send on `conns` with `names`."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early(marks)
    old = Car(race, "A", conns[0], 3 * L - 15, names[0])
    lea = Car(race, "A", conns[1], 2 * L - 15, names[1])
    b = Car(race, "B", "y1", 3 * L - 10, "Ann")
    cars = [lea, old, b] if early_first else [old, b, lea]
    t = _drive(race, cars, [40 if c is lea else 50 for c in cars], 0.0, 30)
    return race, cars, t


def t_an_early_car_is_known_by_its_connection_before_its_name():
    marks = {"A": {"conn": "a2", "old": "a1", "driver": "Lea"}}
    for early_first in (True, False):
        race, _cars, t = _pair(marks, ("a1", "a2"), ("Lea", "Lea"), early_first)
        row = _row(race, "A", t)
        assert row["conn"] == "a1" and row["distance_m"] is not None and row["early_exit"]["conn"] == "a2", \
            f"same name, early_first={early_first}: the old car counts on, the early car waits: {row}"
        race, _cars, t = _pair(marks, ("a1", "a2"), ("Max", "Lea R."), early_first)
        row = _row(race, "A", t)
        assert row["conn"] == "a1" and row["early_exit"]["conn"] == "a2", \
            f"renamed by an approval before the restart, early_first={early_first}: {row}"
        race, cars, t = _pair(marks, ("x1", "x2"), ("Lea", "Lea"), early_first)
        row = _row(race, "A", t)
        assert row["distance_m"] is None and race._entries["A"].active is None and row["early_exit"] is not None \
            and row["early_exit"]["anchors"] == [], \
            f"two new connections of one name, early_first={early_first}: the team waits, no guess: {row}"
        t = _drive(race, cars, [40 if c.conn == "x2" else 50 for c in cars], t, 3)
        assert _row(race, "A", t)["early_exit"]["conn"] is None, "no car is taken for the early one by guess"
        assert race.override_change("A", "x2", t)
        t = _drive(race, cars, [40 if c.conn == "x2" else 50 for c in cars], t, 5)
        row = _row(race, "A", t)
        assert row["conn"] == "x2" and row["distance_m"] is not None and row["early_exit"] is None \
            and (row["lobby"], row["pit_stops"]) == (2, 1), \
            f"Change now in Corrections picks the early car: the driver change: {row}"
    for conns, active, why in ((("x1", "a2"), None, "the early car known by its sender, the other car of its name "
                                                     "is no early car but not known as the old one either"),
                               (("a1", "x2"), "a1", "the old car known by its sender, the other car of the name is the early one")):
        race, _cars, t = _pair(marks, conns, ("Lea", "Lea"), False)
        row = _row(race, "A", t)
        assert race._entries["A"].active == active and row["early_exit"]["conn"] == conns[1], f"{why}: {row}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early(marks)
    cars = [Car(race, "A", "a1", 3 * L - 15, "Max"), Car(race, "A", "x2", L - 15, "Lea"),
            Car(race, "A", "x3", L - 25, "Lea"), Car(race, "B", "y1", 3 * L - 10, "Ann")]
    t = _drive(race, cars, [50, 10, 10, 50], 0.0, 30)
    row = _row(race, "A", t)
    assert row["conn"] == "a1" and row["early_exit"]["conn"] is None and row["early_exit"]["anchors"] == [], \
        f"two new cars of the early driver's name: none taken for the early car: {row}"
    old, x2, _x3, _b = cars
    old.box = x2.box = True
    t = _drive(race, cars, [None, None, 10, 50], t, 6)
    x2.box = False
    t = _drive(race, cars, [None, 30, 10, 50], t, 5)
    assert x2.lap() <= rd.MAX_CHANGE_LAP and _row(race, "A", t)["conn"] == "a1", \
        f"nor does either take the team over at the old car's stop: {_row(race, 'A', t)}"
    race, cars, t, _exit_t, _d = _hiccup()
    cars[-1].name = "Lea R."
    t = _drive(race, cars, _speeds(cars), t, 3)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2", f"a live rename keeps it waiting: {row}"

def t_change_now_on_a_marked_team_is_the_driver_change_unless_it_picks_the_old_car():
    marks = {"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Lea"}}
    for early_first in (True, False):
        race, cars, t = _pair(marks, ("x1", "x2"), ("Lea", "Lea"), early_first)
        assert race._entries["A"].active is None
        assert race.override_change("A", "x2", t)
        t = _drive(race, cars, [40 if c.conn == "x2" else 50 for c in cars], t, 5)
        row = _row(race, "A", t)
        assert row["conn"] == "x2" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (2, 1), \
            f"a waiting team: a pick other than the old car is the driver change, early_first={early_first}: {row}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early(marks)
    cars = [Car(race, "A", "a1", 3 * L - 15, "Lea"), Car(race, "A", "x2", 3 * L - 60, "Lea"),
            Car(race, "A", "x3", 3 * L - 80, "Lea"), Car(race, "B", "y1", 3 * L - 10, "Ann")]
    t = _drive(race, cars, [50, 50, 50, 50], 0.0, 4)
    old, x2 = cars[0], cars[1]
    assert x2.lap() > rd.MAX_CHANGE_LAP and x2.lap() >= old.lap() and _row(race, "A", t)["conn"] == "a1"
    assert race.override_change("A", "x2", t)
    t = _drive(race, cars, [50, 50, 50, 50], t, 3)
    row = _row(race, "A", t)
    assert row["conn"] == "x2" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (2, 1), \
        f"a counting team: a pick other than the old car is the driver change, whatever its lap: {row}"
    named = {"A": dict(marks["A"], old_driver="Max")}
    for marks_, conns, names, why in ((marks, ("a1", "x2"), ("Lea", "Lea"), "the old car known by its sender"),
                                      (named, ("x1", "x2"), ("Max", "Lea"), "the old car known by its name")):
        race, cars, t = _pair(marks_, conns, names, False)
        d = _row(race, "A", t)["distance_m"]
        assert race.override_change("A", conns[0], t)
        t = _drive(race, cars, [40 if c.conn == "x2" else 50 for c in cars], t, 5)
        row = _row(race, "A", t)
        assert row["conn"] == conns[0] and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (1, 0) \
            and row["distance_m"] > d + 200, f"{why} after a restart: picking it keeps the old car: {row}"
    race, cars, t, _exit_t, _d = _hiccup()
    assert race.override_change("A", "a1", t)
    t = _drive(race, cars, _speeds(cars), t, 3)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (1, 0), \
        f"picking the counting old car is Keep old car: {row}"


def t_while_a_mark_is_open_only_the_old_car_counts():
    bare = {"A": {"conn": "a2", "old": "a1", "driver": "Lea"}}
    named = {"A": dict(bare["A"], old_driver="Max")}
    shared = {"A": dict(bare["A"], old_driver="Lea")}
    for early_first in (True, False):
        for marks, conns, names, active, why in (
                (bare, ("x1", "x2"), ("Max", "Lea R."), None, "no sender known and no old name: the team waits"),
                (named, ("x1", "x2"), ("Max", "Lea R."), "x1", "the old car by its name, the renamed sender waits"),
                (named, ("a1", "x2"), ("Kim", "Lea R."), "a1", "the old car by its sender"),
                (shared, ("x1", "x2"), ("Lea", "Lea"), None, "old and early driver share a name: no first sample decides"),
                (shared, ("x1", "a2"), ("Lea", "Lea"), "x1", "the early car by its sender, the other of the name is the old one")):
            race, cars, t = _pair(marks, conns, names, early_first)
            row = _row(race, "A", t)
            assert race._entries["A"].active == active and (row["distance_m"] is None) == (active is None) \
                and row["early_exit"] is not None, f"{why}, early_first={early_first}: {row}"
    race, cars, t = _pair(named, ("x1", "x2"), ("Max", "Lea R."), False)
    cars[0].name = "Max B."
    cars.append(Car(race, "A", "x3", 0, "Max"))
    cars[-1].along = cars[0].along - 20
    t = _drive(race, cars, [50, 50, 40, 50], t, 3)
    assert cars[-1].lap() > rd.MAX_CHANGE_LAP and cars[-1].lap() >= cars[0].lap()
    assert race.override_change("A", "x3", t) and (_row(race, "A", t)["lobby"], _row(race, "A", t)["pit_stops"]) == (2, 1), \
        "once the old car counts, only it is the old car, whatever names change"
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    kim = Car(race, "A", "a3", 0, "Kim")
    kim.along = old.along
    t = _drive(race, [old, b, new, kim], [50, 50, 40, 50], t, 2)
    t = _drive(race, [b, new, kim], [50, 40, 50], t, rd.NO_DATA_S + 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2", \
        f"a third sender of the team does not take a quiet old car over while the mark is open: {row}"


def _old_registers_anew(names=("Max",), early="Lea", quiet=True):
    """A's old car Max runs on lap 5 when Lea's car leaves its box early; then Max's
    sender goes quiet, unless not `quiet`, and Max sends again on new connections with
    `names` from his spot."""
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, b = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 4 * L / 50 + 20)
    new = Car(race, "A", "a2", L - 15, early)
    new.box = True
    t = _drive(race, [old, b, new], [50, 50, None], t, 3)
    new.box = False
    t = _drive(race, [old, b, new], [50, 50, 40], t, 5)
    assert race._entries["A"].early is not None and old.lap() > rd.MAX_CHANGE_LAP
    d = _row(race, "A", t)["distance_m"]
    field = [b, new] if quiet else [old, b, new]
    if quiet:
        old.along += 50 * (rd.NO_DATA_S + 2)
    t = _drive(race, field, [50] * len(field), t, rd.NO_DATA_S + 2)
    again = []
    for i, name in enumerate(names):
        car = Car(race, "A", f"a{3 + i}", 0, name)
        car.along = old.along - 10 * i
        again.append(car)
    t = _drive(race, field + again, [50] * len(field + again), t, 10)
    return race, field + again, t, d


def t_an_old_driver_registered_anew_takes_over_while_the_mark_is_open():
    race, cars, t, d = _old_registers_anew()
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["distance_m"] > d + 500 and row["early_exit"]["conn"] == "a2", \
        f"the old driver's new sender takes over silently and the mark stays: {row}"
    assert race.override_change("A", "a3", t)
    t = _drive(race, cars, [50, 40, 50], t, 3)
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (1, 0), \
        f"picking it is Keep old car: {row}"
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    t = _drive(race, [b, new], [50, 40], t, rd.NO_DATA_S + 2)
    a3 = Car(race, "A", "a3", 0, "Max")
    a3.along = old.along + 50 * (rd.NO_DATA_S + 2)
    t = _drive(race, [b, new, a3], [50, 40, 50], t, 5)
    row = _row(race, "A", t)
    assert a3.lap() <= rd.MAX_CHANGE_LAP and row["conn"] == "a3" and row["early_exit"]["conn"] == "a2", \
        f"on a fresh lobby counter too it takes over silently: the early car's counter runs no change: {row}"
    assert race.override_change("A", "a3", t)
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (1, 0), \
        f"on a fresh lobby counter too, picking the old driver's new sender is Keep old car: {row}"
    race, _cars, t, _d = _old_registers_anew(early="Max")
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["early_exit"]["conn"] == "a2", \
        f"the early car known by its sender is never taken for the old driver of the same name: {row}"
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    t = _drive(race, [b, new], [50, 40], t, rd.NO_DATA_S + 2)
    a3 = Car(race, "A", "a3", 0, "Max")
    a3.along = 200
    t = _drive(race, [b, new, a3], [50, 40, 50], t, 3)
    assert a3.lap() <= rd.MAX_CHANGE_LAP and _row(race, "A", t)["conn"] == "a1" and race.override_change("A", "a3", t)
    row = _row(race, "A", t)
    assert row["conn"] == "a3" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (2, 1), \
        f"one from another spot is no old car: it does not take over, and picking it is the driver change: {row}"
    race, cars, t, _d = _old_registers_anew(quiet=False)
    assert race.override_change("A", "a3", t)
    row = _row(race, "A", t)
    assert (row["lobby"], row["pit_stops"]) == (2, 1), \
        f"while the old car still sends, another sender of its name is no old car: {row}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early({"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Lea"}})
    old, b = Car(race, "A", "a1", L - 15, "Lea"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, b], [50, 50], 0.0, 4 * L / 50 + 20)
    old.along += 50 * (rd.NO_DATA_S + 2)
    t = _drive(race, [b], [50], t, rd.NO_DATA_S + 2)
    x3 = Car(race, "A", "x3", 0, "Lea")
    x3.along = old.along
    t = _drive(race, [b, x3], [50, 50], t, 10)
    assert _row(race, "A", t)["conn"] == "a1", \
        "old and early driver share a name and the early sender is unseen: a new sender of it waits"
    race, _cars, t, d = _old_registers_anew(("Kim",))
    row = _row(race, "A", t)
    assert row["conn"] == "a1" and row["early_exit"]["conn"] == "a2", \
        f"a new sender of another name still waits for Race Control: {row}"


def t_no_car_books_a_driver_change_by_itself_while_a_mark_is_open():
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    t = _drive(race, [b, new], [50, 40], t, rd.NO_DATA_S + 2)
    a3 = Car(race, "A", "a3", 0, "Max")
    a3.along, a3.box = 200.0, True
    t = _drive(race, [b, new, a3], [50, 40, None], t, 4)
    a3.box = False
    t = _drive(race, [b, new, a3], [50, 40, 40], t, 5)
    row = _row(race, "A", t)
    assert a3.lap() <= rd.MAX_CHANGE_LAP and row["conn"] == "a1" and (row["lobby"], row["pit_stops"]) == (1, 0) \
        and row["early_exit"]["conn"] == "a2", f"a sender of the old name from another spot leaving a box waits: {row}"
    for lobby in (1, 2):
        for button in ("change", "keep"):
            for wait in (5, 120):
                race, cars, t, _exit_t, _d = _hiccup()
                if lobby == 2:
                    race.restore_lobbies({"A": 2, "B": 2})
                    race._entries["A"].ends[2] = 0.0
                t, _stop_t, _stop_d = _stand_old(race, cars, t)
                old, b, new = cars
                held = _row(race, "A", t)["distance_m"]
                _new_lobby(old, L - 15)
                t = _drive(race, cars, [None, 50, 40], t, 3)
                old.box = False
                t = _drive(race, cars, [40, 50, 40], t, wait)
                row = _row(race, "A", t)
                why = f"lobby {lobby}, {button} {wait} s after the old driver stayed on"
                assert (row["lobby"], row["pit_stops"]) == (lobby, 0) and row["early_exit"]["conn"] == "a2" \
                    and row["distance_m"] == held, f"{why}: no change booked, the team held at its stand: {row} {held}"
                assert race.override_change("A", "a1", t) if button == "change" else race.dismiss_early("A")
                t = _drive(race, cars, [40, 50, 40], t, 10)
                row = _row(race, "A", t)
                assert row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (lobby + 1, 1) \
                    and 300 < row["distance_m"] - held < 500 and not race._entries["A"].relobby, \
                    f"{why}: Race Control books the stay-on from the stand, the car counts on: {row} {held}"
                t = _drive(race, cars, [40, 50, 40], t, 20)
                old.box = True
                t = _drive(race, cars, [None, 50, 40], t, 6)
                old.box = False
                t = _drive(race, cars, [40, 50, 40], t, 5)
                row = _row(race, "A", t)
                assert (row["lobby"], row["pit_stops"]) == (lobby + 1, 2), f"{why}: a later stop is a pit stop: {row}"


def t_the_early_car_never_takes_over_quietly_once_race_control_kept_the_old_car():
    for stays in (True, False):
        for button in ("keep", "change"):
            race, cars, t, _exit_t, _d = _hiccup()
            old, b, new = cars
            if stays:
                t, _stop_t, _stop_d = _stand_old(race, cars, t)
                _new_lobby(old, L - 15)
                t = _drive(race, cars, [None, 50, 40], t, 3)
                old.box = False
                t = _drive(race, cars, [40, 50, 40], t, 5)
            held = _row(race, "A", t)["distance_m"]
            t = _drive(race, [b, new], [50, 40], t, 30)
            assert race.override_change("A", "a1", t) if button == "change" else race.dismiss_early("A")
            t = _drive(race, [b, new], [50, 40], t, 10)
            row = _row(race, "A", t)
            why = f"{button}, the old driver {'stayed on' if stays else 'drove on'}, his sender quiet"
            assert row["conn"] == "a1" and row["early_exit"] is None and abs(row["distance_m"] - held) < 1, \
                f"{why}: the early car does not take over, the team stays where the old car was: {row} {held}"
            new.box = True
            t = _drive(race, [b, new], [50, None], t, 4)
            new.box = False
            t = _drive(race, [b, new], [50, 40], t, 3)
            row, lobby = _row(race, "A", t), 3 if stays else 2
            assert new.lap() <= rd.MAX_CHANGE_LAP and row["conn"] == "a2" and (row["lobby"], row["pit_stops"]) == \
                (lobby, lobby - 1) and row["distance_m"] > held + 100 and race.passed_marks() == {}, \
                f"{why}: its real box exit is a driver change like any: {row} {held}"


def t_an_early_car_found_by_its_name_is_passed_over_too():
    marks = {"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Max"}}
    race, (old, b, lea), t = _pair(marks, ("a1", "x2"), ("Max", "Lea"), False)
    assert _row(race, "A", t)["early_exit"]["conn"] == "x2" and race.dismiss_early("A")
    held = _row(race, "A", t)["distance_m"]
    lea.along = old.along
    t = _drive(race, [old, b, lea], [50, 50, 50], t, 1)
    t = _drive(race, [b, lea], [50, 50], t, rd.NO_DATA_S + 5)
    row = _row(race, "A", t)
    assert row["conn"] == "a1" and abs(row["distance_m"] - (held + 50)) < 5, \
        f"Keep old car passes over the early car found by its name: it never takes over quietly: {row} {held}"


def t_a_passed_over_early_car_is_kept_over_a_relay_restart():
    race, _cars, _t, _exit_t, _d = _hiccup()
    assert race.passed_marks() == {} and race.dismiss_early("A")
    marks = race.passed_marks()
    assert marks == {"A": {"lobby": 1, "conns": ["a2"]}}, marks
    for passed in (marks, {"A": ["a2"]}, {"A": {"a2": None}}, {"A": {"a2": 3}}, None):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        if passed is None:
            race.restore_early({"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Max"}})
            assert race.dismiss_early("A")
        else:
            race.restore_passed(passed)
        assert race.passed_marks() == marks, f"kept before the team sends again, {'restored' if passed else 'kept by hand'}"
        old, b, new = (Car(race, e, c, 3 * L - g, n) for e, c, g, n in
                       (("A", "a1", 15, "Max"), ("B", "b1", 10, "Ann"), ("A", "a2", 15, "Lea")))
        t = _drive(race, [old, b], [50, 50], 0.0, 30)
        held = _row(race, "A", t)["distance_m"]
        new.along = old.along
        t = _drive(race, [b, new], [50, 50], t, rd.NO_DATA_S + 5)
        row = _row(race, "A", t)
        assert row["conn"] == "a1" and abs(row["distance_m"] - held) < 1, \
            f"after a restart the passed-over early car still never takes over quietly: {row} {held}"
    race.red_flag(t, "keep")
    assert race.passed_marks() == {}, "a red flag ends it"
    for end in ("red_flag", "retire"):
        for seen in (False, True):
            race = rd.Race(TRACE, formation=False, multi_lobby=True)
            race.restore_passed(marks)
            b = Car(race, "B", "b1", 3 * L - 10, "Ann")
            field = [b] + ([Car(race, "A", "a1", 3 * L - 15, "Max")] if seen else [])
            t = _drive(race, field, [50] * len(field), 0.0, 5)
            if end == "red_flag":
                race.red_flag(t, "keep")
            else:
                race.retire("A", True, t)
            assert race.passed_marks() == {}, f"{end} ends it, the team seen={seen}"
    for lobby, doc, blocked in ((2, {"A": ["a2"]}, True), (2, {"A": {"lobby": 2, "conns": ["a2"]}}, True),
                                (2, {"A": {"lobby": 5, "conns": ["a2"]}}, True), (2, marks, False)):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.restore_lobbies({"A": lobby, "B": lobby})
        race.restore_passed(doc)
        assert race.passed_marks() == ({"A": {"lobby": lobby, "conns": ["a2"]}} if blocked else {}), \
            f"restored in lobby {lobby} from {doc}: {race.passed_marks()}"
        old, b, new = (Car(race, e, c, 3 * L - g, n) for e, c, g, n in
                       (("A", "a1", 15, "Max"), ("B", "b1", 10, "Ann"), ("A", "a2", 15, "Lea")))
        t = _drive(race, [old, b], [50, 50], 0.0, 30)
        new.along = old.along
        t = _drive(race, [b, new], [50, 50], t, rd.NO_DATA_S + 5)
        assert _row(race, "A", t)["conn"] == ("a1" if blocked else "a2"), \
            f"restored in lobby {lobby} from {doc}: blocked={blocked}, {_row(race, 'A', t)}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_lobbies({"A": 2, "B": 2})
    race.restore_early({"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Max"}})
    assert race.dismiss_early("A") and race.passed_marks() == {"A": {"lobby": 2, "conns": ["a2"]}}, \
        f"kept by hand after a restart in lobby 2: {race.passed_marks()}"
    for bad in (None, ["A"], {"A": "a2"}, {"A": [2]}, {"A": [""]}, {"": ["a2"]}, {"A": []}, {"A": {}},
                {"A": {"a2": "1"}}, {"A": {"a2": True}}, {"A": {"a2": -1}}, {"A": {"": 1}},
                {"A": {"lobby": 0, "conns": ["a2"]}}, {"A": {"lobby": True, "conns": ["a2"]}},
                {"A": {"lobby": "1", "conns": ["a2"]}}, {"A": {"lobby": 1, "conns": []}},
                {"A": {"lobby": 1, "conns": "a2"}}):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.restore_passed(bad)
        assert race.passed_marks() == {}, bad


def t_a_passed_over_early_car_stays_passed_over_until_the_field_lobby_moves_on():
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    assert race.dismiss_early("A")
    t = _drive(race, cars, [50, 50, 40], t, 5)
    held = _row(race, "A", t)["distance_m"]
    new.along = old.along
    t = _drive(race, [b, new], [50, 50], t, rd.NO_DATA_S + 5)
    row = _row(race, "A", t)
    assert row["conn"] == "a1" and abs(row["distance_m"] - held) < 60, f"no quiet takeover: {row} {held}"
    gap = rd.CAR_FORGET_S + rd.PRUNE_EVERY_S + 1
    t = _drive(race, [b], [50], t, gap)
    assert "a2" not in race._cars and race.passed_marks() == {"A": {"lobby": 1, "conns": ["a2"]}}, \
        f"a forgotten car stays passed over in the same field lobby: {race.passed_marks()}"
    b.box = True
    t = _drive(race, [b], [None], t, 6)
    b2 = Car(race, "B", "b2", L - 10, "Bob")
    b2.box = True
    t = _drive(race, [b, b2], [None, None], t, 3)
    b2.box = False
    t = _drive(race, [b, b2], [None, 50], t, 5)
    assert _row(race, "B", t)["lobby"] == 2 and race.passed_marks() == {} and race._entries["A"].passed == set(), \
        f"the field's next lobby ends what Race Control decided: {race.passed_marks()}"


def t_a_passed_over_early_car_counts_again_in_a_later_session():
    for quiet, parked in ((False, 120), (True, 120), (True, 30)):
        race, cars, t, _exit_t, _d = _hiccup()
        old, b, new = cars
        assert race.dismiss_early("A")
        new.box = True
        t = _drive(race, cars, [50, 50, None], t, 3)
        t = _drive(race, [old, b], [50, 50], t, parked)
        if quiet:
            t = _drive(race, [b], [50], t, rd.NO_DATA_S + 2)
            live, speeds = [b, new], lambda v: [50, v]
        else:
            old.box = True
            t = _drive(race, [old, b], [None, 50], t, 6)
            live, speeds = [old, b, new], lambda v: [None, 50, v]
        _new_lobby(new, L - 15)
        t = _drive(race, live, speeds(None), t, 3)
        new.box = False
        t = _drive(race, live, speeds(40), t, 20)
        row = _row(race, "A", t)
        assert row["conn"] == "a2" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (2, 1) \
            and race.passed_marks() == {}, \
            f"old car {'quiet' if quiet else 'standing'}, Lea's sender off {parked} s: her next lobby is a change like any: {row}"
    for field in (1, 2):
        race, cars, t, _exit_t, _d = _hiccup()
        if field == 2:
            race.restore_lobbies({"A": 1, "B": 2})
        assert race.dismiss_early("A")
        t, _stop_t, _stop_d = _stand_old(race, cars, t)
        kim = Car(race, "A", "a3", L - 15, "Kim")
        kim.box = True
        t = _drive(race, cars + [kim], [None, 50, 40, None], t, 3)
        kim.box = False
        t = _drive(race, cars + [kim], [None, 50, 40, 40], t, 5)
        row = _row(race, "A", t)
        assert row["conn"] == "a3" and row["lobby"] == 2 and race._lobby == 2 and race.passed_marks() == {}, \
            f"field in lobby {field}: any change the team counts ends what Race Control decided: {row} {race.passed_marks()}"
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    race.restore_early({"A": "Lea"})
    assert race.dismiss_early("A") and race.passed_marks() == {}, "a mark without a connection passes none over"


def t_a_marked_team_changes_by_no_box_exit_rejoin_or_stand():
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    new.box = True
    t = _drive(race, cars, [50, 50, None], t, 3)
    old.box = True
    t = _drive(race, cars, [None, 50, None], t, 0.5)
    new.box = False
    t = _drive(race, cars, [None, 50, 40], t, 5)
    row = _row(race, "A", t)
    assert row["driver"] == "Max" and row["early_exit"]["conn"] == "a2" and row["pit_stops"] == 0, \
        f"the early car leaving its box again as the old car begins its stand takes nothing over: {row}"
    race, cars, t, _exit_t, _d = _hiccup()
    race.rejoin("A", True)
    t, _stop_t, _stop_d = _stand_old(race, cars, t)
    old = cars[0]
    _new_lobby(old, L - 15)
    t = _drive(race, cars, [None, 50, 40], t, 3)
    old.box = False
    t = _drive(race, cars, [40, 50, 40], t, 5)
    row = _row(race, "A", t)
    assert (row["lobby"], row["pit_stops"]) == (1, 0) and row["early_exit"]["conn"] == "a2", \
        f"a rejoin waits for the mark too: {row}"
    for pick in (False, True):
        race, cars, t, _exit_t, _d = _hiccup()
        old, b, new = cars
        t = _drive(race, [b, new], [50, 40], t, rd.NO_DATA_S + 2)
        a3 = Car(race, "A", "a3", 0, "Max")
        a3.along, a3.box = old.along + 50 * (rd.NO_DATA_S + 2), True
        t = _drive(race, [b, new, a3], [50, 40, None], t, 4)
        if pick:
            assert a3.lap() <= rd.MAX_CHANGE_LAP and race.override_change("A", "a3", t)
            row = _row(race, "A", t)
            assert row["conn"] == "a3" and row["early_exit"] is None and (row["lobby"], row["pit_stops"]) == (1, 0), \
                f"picking the old driver's new sender in its box is Keep old car: {row}"
            continue
        a3.box = False
        t = _drive(race, [b, new, a3], [50, 40, 40], t, 5)
        row = _row(race, "A", t)
        assert row["conn"] == "a3" and row["lobby"] == 1 and row["early_exit"]["conn"] == "a2", \
            f"the old driver's new sender leaving its box takes over silently, no driver change booked: {row}"


def t_a_team_behind_the_field_lobby_still_holds_a_fresh_counter_back_while_a_mark_is_open():
    race, cars, t, _exit_t, _d = _hiccup()
    old, b, new = cars
    race.restore_lobbies({"A": 1, "B": 2})
    t = _drive(race, [b, new], [50, 40], t, rd.NO_DATA_S + 2)
    a3 = Car(race, "A", "a3", 0, "Max")
    a3.along = old.along + 50 * (rd.NO_DATA_S + 2)
    t = _drive(race, [b, new, a3], [50, 40, 50], t, 5)
    assert a3.lap() <= rd.MAX_CHANGE_LAP and _row(race, "A", t)["conn"] == "a1", \
        "the field changed into a lobby the team has not: a fresh counter waits for its box exit"


def t_a_name_only_mark_from_an_older_relay_is_kept():
    for early_first in (True, False):
        race, _cars, t = _pair({"A": "Lea"}, ("x1", "x2"), ("Max", "Lea"), early_first)
        row = _row(race, "A", t)
        assert row["conn"] == "x1" and row["early_exit"] == {"conn": "x2", "driver": "Lea", "anchors": ["now"]}, \
            f"early_first={early_first}: the early driver waits, the one other sender counts: {row}"
        assert race.early_marks() == {"A": {"conn": None, "old": None, "driver": "Lea", "old_driver": None}}
    race, cars, t = _pair({"A": "Lea"}, ("x1", "x2"), ("Max", "Kim"), False)
    assert race._entries["A"].active is None, "no sender of the early driver's name: the team waits"
    cars.append(Car(race, "A", "x3", 2 * L - 30, "Lea"))
    _drive(race, cars, [50, 50, 50, 40], t, 3)
    assert race._entries["A"].active is None, "two senders of other names: the team waits"


def t_a_restored_early_box_exit_ends_like_a_live_one():
    for end in ("dismiss", "red_flag", "retire"):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.restore_early({"A": {"conn": "a2", "old": "a1", "driver": "Lea"}})
        b = Car(race, "B", "y1", 3 * L - 10, "Ann")
        t = _drive(race, [b], [50], 0.0, 5)
        assert race.early_marks() == {"A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": None}}, \
            "kept before the team sends again"
        if end == "dismiss":
            assert race.dismiss_early("A")
        elif end == "red_flag":
            race.red_flag(t, "keep")
        else:
            race.retire("A", True, t)
        assert race.early_marks() == {}, end
        lea = Car(race, "A", "x2", 2 * L - 15, "Lea")
        _drive(race, [b, lea], [50, 40], t, 2)
        assert race._entries["A"].early is None, f"{end}: nothing left to restore"
    for bad in (None, ["A"], {"A": 3}, {"A": ""}, {"": {"conn": "a2", "driver": "Lea"}},
                {"A": {"conn": "a2", "driver": "Lea", "old_driver": 3}},
                {"A": {"conn": "a2", "driver": ""}}, {"A": {"conn": 2, "driver": "Lea"}},
                {"A": {"conn": "a2", "old": [], "driver": "Lea"}}):
        race = rd.Race(TRACE, formation=False, multi_lobby=True)
        race.restore_early(bad)
        assert race.early_marks() == {}, bad


def t_change_now_refuses_an_anchor_it_cannot_place():
    race, cars, t, _exit_t, _d = _hiccup()
    for anchor, why in (("stop", "stood"), ("soon", "anchor")):
        try:
            race.override_change("A", "a2", t, anchor=anchor)
        except ValueError as exc:
            assert why in str(exc), exc
        else:
            raise AssertionError(f"{anchor} must be refused")
    assert _row(race, "A", t)["driver"] == "Max" and _row(race, "A", t)["early_exit"] is not None, \
        "a refused change changes nothing"
    try:
        race.override_change("A", "b1", t, anchor="exit")
    except ValueError:
        raise AssertionError("a car of another team is no sender of A: False, not an error") from None
    race, cars, t, _exit_t, _d = _hiccup()
    race.red_flag(t, "keep")
    try:
        race.override_change("A", "a2", t, anchor="exit")
    except ValueError as exc:
        assert "red flag" in str(exc) or "early box exit" in str(exc), exc
    else:
        raise AssertionError("no backdated change under a red flag, which ends the mark")


def t_change_now_with_the_marked_car_is_a_driver_change_whatever_its_counter():
    race, cars, t, _exit_t, _d = _hiccup()
    new = cars[-1]
    new.along += 3 * L                                    # its counter passed the old car's
    t = _drive(race, cars, _speeds(cars), t, 1)
    assert new.lap() > cars[0].lap()
    assert race.override_change("A", "a2", t)
    row = _row(race, "A", t)
    assert row["driver"] == "Lea" and row["lobby"] == 2 and row["pit_stops"] == 1, \
        f"the marked car's change is a driver change into the next lobby: {row}"


def t_a_gap_for_a_car_that_still_sends_holds_as_a_correction():
    race = rd.Race(TRACE, formation=False)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 65)       # B 1 s behind A
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    before = _row(race, "B", t)["distance_m"]
    metres = race.gap_metres("B", "A", 3.0, t)
    assert abs(metres - -100.0) < 5, f"2 s more at 50 m/s: {metres}"
    assert _row(race, "B", t)["distance_m"] == before, "it only measures"
    race.correct("B", metres)
    t = _drive(race, [a, b], [50, 50], t, 10)
    row = _row(race, "B", t)
    assert abs(row["gap_s"] - 3.0) < 0.2 and abs(row["correction_m"] - metres) < 0.1, \
        f"the gap holds as a fixed correction: {row}"
    ahead = race.gap_metres("B", "A", 2.0, t, ahead=True)
    assert abs(ahead - (150 + 100)) < 10, f"from 3 s behind to 2 s ahead: {ahead}"


def t_a_gap_for_a_sending_car_is_refused_where_an_estimate_is():
    race = rd.Race(TRACE, formation=False)
    a, b, c = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 65), Car(race, "C", "c", L - 115)
    t = _drive(race, [a, b, c], [50, 50, 50], 0.0, 20)
    t = _drive(race, [a, b], [50, 50], t, rd.NO_DATA_S + 1)
    for args, why in ((("B", "B", 1.0), "itself"), (("C", "A", 1.0), "sends"),
                      (("B", "C", 1.0), "reference"), (("B", "A", 60.0), "history"),
                      (("B", "Z", 1.0), "reference")):
        try:
            race.gap_metres(*args, t)
        except ValueError as exc:
            assert why in str(exc), (args, exc)
        else:
            raise AssertionError(f"{args} must be refused")
    race.retire("A", True, t)
    try:
        race.gap_metres("B", "A", 1.0, t)
    except ValueError as exc:
        assert "retired" in str(exc), exc
    else:
        raise AssertionError("no gap behind a retired car")
    race.retire("A", False, t)
    race.red_flag(t, "keep")
    try:
        race.gap_metres("B", "A", 1.0, t)
    except ValueError as exc:
        assert "red flag" in str(exc), exc
    else:
        raise AssertionError("no gap under a red flag")
    race, _cars, now = _end_crash()
    race.end_red_flag(now)
    try:
        race.gap_metres("B", "A", 1.0, now)
    except ValueError as exc:
        assert "after the flag" in str(exc), exc
    else:
        raise AssertionError("no gap after the end")
    race = rd.Race(TRACE, formation=False, lap_count=2)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, (2 * L + 15) / 50 + 0.5)
    assert _row(race, "A", t)["finished"] and not _row(race, "B", t)["finished"]
    for args in (("A", "B"), ("B", "A")):
        try:
            race.gap_metres(*args, 1.0, t)
        except ValueError as exc:
            assert "after the flag" in str(exc), exc
        else:
            raise AssertionError(f"{args}: no gap for or behind a car that took the flag")


def t_a_takeover_sample_older_than_the_history_keeps_the_history_in_time_order():
    class LateCar(Car):
        def send(self, t, position=None):
            super().send(t - 2.0, position)   # its sender's samples arrive stamped 2 s behind
    race = rd.Race(TRACE, formation=False, multi_lobby=True)
    old, rival = Car(race, "A", "a1", L - 15, "Max"), Car(race, "B", "b1", L - 10, "Ann")
    t = _drive(race, [old, rival], [50, 50], 0.0, 60)
    old.box = True
    t = _drive(race, [old, rival], [None, 50], t, 3)
    new = LateCar(race, "A", "a2", L - 15, "Lea")
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 4)
    new.box = True
    t = _drive(race, [old, new, rival], [None, None, 50], t, 3)
    new.box = False
    t = _drive(race, [old, new, rival], [None, 40, 50], t, 10)
    ent = race._entries["A"]
    assert _row(race, "A", t)["driver"] == "Lea", "the new car took over"
    back = [(a, b) for a, b in zip(ent.ts, ent.ts[1:], strict=False) if a > b]
    assert not back, f"the history never runs backwards across the change: {back}"


def t_a_backlog_after_an_upload_outage_keeps_the_order_and_the_gap():
    import struct
    sys.path.insert(0, HERE)
    import gt7_crypto
    import telemetry_probe as tp
    from test_gt7_telemetry import _packet
    v = 50.0
    race = rd.Race(TRACE, formation=False, lap_count=3)
    a = Car(race, "A", "ca", grid_s=L - 20)
    b = Car(race, "B", "cb", grid_s=L - 20 - v)       # one second behind A
    for c in (a, b):
        c.forge = 60000
    t = _drive(race, [a, b], [v, v], 0.0, (3 * L + 20) / v - 13.0)
    clock = [t]
    probe = tp.Probe("k", clock=lambda: clock[0], on_sample=lambda name, s: race.update(
        "A", "ca", "Driver", dict(s, t=s["mono"])))
    taken = []
    a.race = type("Take", (), {"update": lambda self, *args: taken.append(args[3])})()
    queue, pid = [], 0
    for tick in range(int(40 * 60)):                  # A's samples go through the probe at 60 Hz
        t += 1 / 60
        clock[0] = t
        pid += 1
        a.along += v / 60
        a.speed = v
        a.send(t)
        s = taken.pop()
        plain = bytearray(_packet(lap=s["lap"], speed_mps=v, pos=(s["x"], 0.0, s["z"]),
                                  last_ms=s["last_ms"], best_ms=s["best_ms"]))
        struct.pack_into("<i", plain, 0x70, pid)
        queue = (queue + [gt7_crypto.encrypt(bytes(plain), "A", iv=pid)])[-600:]
        b.along += v / 60
        b.speed = v
        b.send(t)
        outage = 2 * 60 <= tick < 12 * 60               # a 10 s upload outage ending 1 s before A's flag
        if tick % 3 == 2 and not outage:
            probe.ingest("A", tp.encode_batch(queue[:tp.MAX_BATCH]), None)
            del queue[:tp.MAX_BATCH]
    rows = race.standings(t)["entries"]
    assert [r["entry"] for r in rows] == ["A", "B"] and all(r["finished"] for r in rows), \
        f"the car that took the flag first wins after its backlog: {[(r['entry'], r['finished']) for r in rows]}"
    assert abs(rows[1]["gap_time_s"] - 1.0) < 0.2, f"the gap stays one second: {rows[1]['gap_time_s']}"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
