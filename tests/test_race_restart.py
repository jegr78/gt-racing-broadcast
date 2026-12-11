"""A relay restart mid-race (#1542): the rebuilt race takes the counting state the race
recording kept and goes on as if every sender had only been quiet for the same time."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))
import driver_race as dr  # noqa: E402
import race_distance as rd  # noqa: E402
from test_race_distance import TRACE, L, Car, _drive  # noqa: E402

WALL0 = 1_800_000_000.0
KEYS = ("driver", "conn", "pit_stops", "laps", "lobby", "stint_laps", "tyre_log", "status",
        "gap_s", "interval_s", "distance_m", "in_box")


class _Feed:
    """Hands a test car's samples to the service; `off` is this process's monotonic clock
    minus the first one's, as after a reboot."""

    def __init__(self, svc, clock, off=0.0):
        self.svc, self.clock, self.off = svc, clock, off

    def update(self, entry, conn, name, sample):
        self.clock[0] = sample["t"]
        t = sample["t"] + self.off
        self.svc.update({"entry": entry, "conn": conn, "name": name}, dict(sample, t=t, mono=t))


def _service(d, clock, off=0.0, pick="good"):
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": pick},
                     trace_for=lambda _i: TRACE, multi_lobby=lambda: True,
                     clock=lambda: clock[0] + off, enabled=lambda: True,
                     wall=lambda: WALL0 + clock[0], recording_dir=d)
    svc.set_stints(2, 4)
    svc.open_recording()
    return svc


def _run(svc, feed, cars, speeds, t, seconds):
    for _ in range(int(seconds)):
        t = _drive(feed, cars, speeds, t, 1)
        svc.tick()
    return t


def _field(svc):
    """The standings as a desk shows them, each row by entry."""
    out = {}
    for r in svc.standings()["entries"]:
        row = {k: r[k] for k in KEYS}
        row["distance_m"] = None if row["distance_m"] is None else round(row["distance_m"])
        row["tyre_sets"] = (svc._tyres.summaries().get(r["entry"]) or {}).get("text")
        out[r["entry"]] = row
    return out


class _Race:
    """Four teams in a two-lobby race; A changes from a1 (Max) to a2 (Lea) into lobby 2."""

    def __init__(self):
        self.d = tempfile.mkdtemp()
        self.clock = [0.0]
        dr.write_settings(os.path.join(self.d, "driver-race.json"), {"formation": False})
        self.svc = _service(self.d, self.clock)
        self.feed = _Feed(self.svc, self.clock)
        self.a, self.b, self.c, self.e = (
            Car(self.feed, n, n.lower() + "1", L - g, name)
            for n, g, name in (("A", 15, "Max"), ("B", 115, "Ann"), ("C", 215, "Cy"), ("E", 315, "Eve")))
        self.a2 = None
        for n in ("A", "B", "C", "E"):
            self.svc.set_compound("rc:Anna", n, "RM")
        self.t = self._go([self.a, self.b, self.c, self.e], [50, 50, 50, 50], 60)

    def _go(self, cars, speeds, seconds):
        self.t = _run(self.svc, self.feed, cars, speeds, getattr(self, "t", 0.0), seconds)
        return self.t

    def cars(self):
        return [c for c in (self.a, self.a2, self.b, self.c, self.e) if c is not None]

    def change(self, exit_box=True):
        """A's car stands in its box, its next car arrives in its box of lobby 2 and,
        with `exit_box`, leaves it."""
        self.a.box = True
        self._go([self.a, self.b, self.c, self.e], [None, 50, 50, 50], 3)
        self.a2 = Car(self.feed, "A", "a2", L - 15, "Lea")
        self.a2.box = True
        self._go([self.a, self.a2, self.b, self.c, self.e], [None, None, 50, 50, 50], 3)
        if exit_box:
            self.a2.box = False
            self._go([self.a, self.a2, self.b, self.c, self.e], [None, 40, 50, 50, 50], 20)

    def speed(self, car):
        return None if car is self.a or (car is self.a2 and car.box) else (40 if car is self.a2 else 50)

    def quiet(self, seconds, restart=False, off=0.0):
        """No car sends for `seconds` while every car drives on; `restart` stops the
        relay meanwhile and starts a new one (with `off` its monotonic clock's jump)."""
        if restart:
            assert self.svc._recorder()._writer.flush(60), "the recording writer finished its queue"
            self.svc = _service(self.d, self.clock, off)
            self.feed = _Feed(self.svc, self.clock, off)
            for car in self.cars():
                car.race = self.feed
        for car in self.cars():
            car.along += (self.speed(car) or 0.0) * seconds
        self.t += seconds

    def drive(self, seconds, first=None):
        cars = self.cars()
        if first is not None:
            cars = [first] + [c for c in cars if c is not first]
        self._go(cars, [self.speed(c) for c in cars], seconds)


def _parity(prepare, seconds=8, after=40, then=None, firsts=("a1", "a2"), **restart):
    """The field after a relay restart, against the same race whose senders were only
    quiet; `then` runs on each race after the quiet time."""
    def finish(race, first=None):
        if then is not None:
            then(race)
        race.drive(after, first=first)
        return _field(race.svc)
    oracle = _Race()
    prepare(oracle)
    oracle.quiet(seconds)
    want = finish(oracle)
    got = {}
    for first in firsts:
        race = _Race()
        prepare(race)
        race.quiet(seconds, restart=True, **restart)
        got[first] = finish(race, race.a if first == "a1" else race.a2)
    return want, got


def t_a_restart_after_a_driver_change_goes_on_like_a_sender_gap():
    want, got = _parity(lambda r: r.change())
    assert want["A"]["pit_stops"] == 1 and want["A"]["lobby"] == 2 and want["A"]["driver"] == "Lea", want["A"]
    for first, field in got.items():
        assert field == want, f"{first} sends first after the restart:\n got {field}\nwant {want}"


def t_a_restart_while_a_team_stands_in_its_box_completes_its_change_once():
    def leave(r):
        r.a2.box = False
    want, got = _parity(lambda r: r.change(exit_box=False), then=leave)
    assert want["A"]["pit_stops"] == 1 and want["A"]["driver"] == "Lea", want["A"]
    for first, field in got.items():
        assert field == want, f"{first} first:\n got {field}\nwant {want}"


def t_a_restart_on_a_new_monotonic_clock_reads_every_kept_time_in_wall_time():
    want, got = _parity(lambda r: r.change(), off=50_000.0)
    for first, field in got.items():
        assert field == want, f"{first} first, clock moved:\n got {field}\nwant {want}"


def t_corrections_from_the_actions_file_apply_once_after_a_restart():
    def prepare(r):
        r.change()
        r.svc.correct("rc:Anna", "B", 25.0, 1, reason="missed stop")
    want, got = _parity(prepare)
    assert want["B"]["pit_stops"] == 1, want["B"]
    assert got["a2"] == want, f"\n got {got['a2']}\nwant {want}"


def t_a_race_reset_or_a_new_event_leaves_nothing_to_restore():
    for drop in (lambda s: s.reset("tailnet"), lambda s: s.new_event("tailnet")):
        race = _Race()
        race.change()
        drop(race.svc)
        race.quiet(8, restart=True)
        race.drive(5)
        field = _field(race.svc)
        assert field["A"]["pit_stops"] == 0 and field["A"]["tyre_log"] == [], \
            f"the dropped race's state stays dropped: {field['A']}"


def t_a_kept_state_of_another_track_is_not_taken():
    race = _Race()
    race.change()
    assert race.svc._recorder()._writer.flush(60)
    again = _service(race.d, race.clock, pick="other")
    assert again._current()._entries == {}, "another layout's race starts empty"


def t_a_restart_after_a_released_red_flag_keeps_the_counting_state():
    def prepare(r):
        r.change()
        r.svc.red_flag("rc:Anna")
        r.drive(3)
        r.svc.release("rc:Anna")
        r.drive(10)
    want, got = _parity(prepare)
    assert want["A"]["pit_stops"] == 1 and want["A"]["driver"] == "Lea", want["A"]
    for first, field in got.items():
        assert field == want, f"{first} first:\n got {field}\nwant {want}"


def t_a_restart_under_the_red_flag_keeps_the_crash_and_the_counting_state():
    def prepare(r):
        r.change()
        r.svc.red_flag("rc:Anna")
        r.drive(3)

    def release(r):
        r.svc.release("rc:Anna")
    want, got = _parity(prepare, then=release)
    assert want["A"]["pit_stops"] == 1 and want["A"]["driver"] == "Lea", want["A"]
    for first, field in got.items():
        assert field == want, f"{first} first:\n got {field}\nwant {want}"


def _finished_race():
    race = _Race()
    race.change()
    race.drive(10)
    race.svc.finish("rc:Anna")
    race.drive(2)
    return race


def t_a_finished_race_comes_back_finished_with_its_result_after_a_restart():
    race = _finished_race()
    want = _field(race.svc)
    assert race.svc.standings()["state"] == "finished" and want["C"]["gap_s"] == 2.0, want
    race.quiet(30, restart=True)
    race.svc.tick()
    assert race.svc.standings()["state"] == "finished", "the race comes back finished"
    assert _field(race.svc) == want, f"the final classification with its gaps:\n got {_field(race.svc)}\nwant {want}"
    race.drive(5)
    assert _field(race.svc) == want, "cars that still send change nothing in the result"


def t_a_race_finished_at_its_lap_count_keeps_its_flag_across_a_restart():
    race = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 400)
    t = _drive(race, [a, b], [50, 50], 0.0, (2 * L + 5) / 50 + 12)
    want = race.standings(t)
    assert want["state"] == "finished" and race._winner_entry is race._entries["A"], want["state"]
    doc = json.loads(json.dumps(race.state(100.0)))
    again = rd.Race(TRACE, formation=False, finish_mode="laps", lap_count=2)
    assert again.restore_state(doc, 100.0), "the kept state of a flagged race restores"
    assert again._winner_entry is again._entries["A"] and again._flag_entry is again._entries["A"], \
        "the first flag's car is the restored team"
    got = again.standings(t)
    assert [(r["entry"], r["laps"], r["status"]) for r in got["entries"]] == \
        [(r["entry"], r["laps"], r["status"]) for r in want["entries"]] and got["state"] == "finished"


def t_a_correction_after_the_restart_drops_the_kept_gaps_it_would_falsify():
    race = _finished_race()
    race.quiet(30, restart=True)
    race.svc.correct("rc:Anna", "C", -400.0, 0, reason="cut the chicane")
    row = _field(race.svc)["C"]
    assert row["gap_s"] is None and row["distance_m"] is not None, \
        f"a correction moves the car; the kept gaps no longer hold and go: {row}"
    race = _finished_race()
    race.quiet(30, restart=True)
    race.svc.retire("rc:Anna", "B", True)
    assert _field(race.svc)["E"]["gap_s"] is None, "so does a retirement, which changes the leader"


def t_the_finish_does_not_fire_again_after_a_restart():
    race = _finished_race()
    race.quiet(30, restart=True)
    rec = race.svc._recorder()
    n = rec._store.span()
    race.svc.tick()
    race.drive(3)
    assert rec._last_state == "finished" and rec._store.span() == n, \
        "the recorder takes the restored finish as its baseline: no final sample again"


def t_each_kept_race_time_comes_back_on_the_new_clock():
    def moved(v):
        return None if v is None else round(v + 50.0, 6)

    def r6(v):
        return None if v is None else round(v, 6)
    race = _Race()
    race.change()
    old = race.svc._current()
    doc = json.loads(json.dumps(old.state(1000.0)))
    new = rd.Race(TRACE, multi_lobby=True)
    assert new.restore_state(doc, 1000.0 - 50.0), "the state restores"
    for n, e in old._entries.items():
        got = new._entries[n]
        for k in ("since", "change_stop", "finished_at"):
            assert r6(getattr(got, k)) == moved(getattr(e, k)), f"{n}.{k}: {getattr(got, k)} vs {getattr(e, k)}"
        assert [r6(t) for t in got.ts] == [moved(e.ts[-1])], f"{n}: the newest history point moves with the clock"
    for c, car in old._cars.items():
        got = new._cars[c]
        assert r6(got.t) == moved(car.t) and r6(got.box_since) == moved(car.box_since), c
        assert (got.box_exit and r6(got.box_exit[0])) == (car.box_exit and moved(car.box_exit[0])), c
    assert r6(new._lobby_at) == moved(old._lobby_at), "the race's own times move too"


def t_a_team_keeps_its_fastest_counted_laps_for_a_void_after_a_restart():
    race = rd.Race(TRACE, multi_lobby=True)
    ent = race._entries["A"] = rd._Entry("A", None)
    ent.counted = [{"entry": "A", "driver": "Max", "ms": ms} for ms in (61000, 60500, 62000, 60100, 63000, 60900, 60700)]
    back = rd.Race(TRACE, multi_lobby=True)
    assert back.restore_state(json.loads(json.dumps(race.state(0.0))), 0.0)
    assert [c["ms"] for c in back._entries["A"].counted] == [60100, 60500, 60700, 60900, 61000], \
        f"the {rd.KEPT_LAPS} fastest, fastest first: {back._entries['A'].counted}"
    back.fastest = dict(back._entries["A"].counted[0])
    back.void_fastest()
    assert back.fastest["ms"] == 60500, f"a void after the restart takes the next counted lap: {back.fastest}"


def t_every_field_of_a_team_a_car_and_the_race_is_kept_or_named_as_not_kept():
    ent, car = rd._Entry("A", None), rd._Car("a", "Max")
    race = rd.Race(TRACE, multi_lobby=True)
    for obj, kept, skipped in ((ent, rd.ENTRY_STATE, rd.ENTRY_NOT_KEPT), (car, rd.CAR_STATE, rd.CAR_NOT_KEPT),
                               (race, rd.RACE_STATE, rd.RACE_NOT_KEPT)):
        names = {k for k, v in vars(obj).items() if not callable(v)}
        missing = names - set(kept) - set(skipped)
        assert not missing, f"{type(obj).__name__} fields neither kept nor named as not kept: {sorted(missing)}"
        stale = (set(kept) | set(skipped)) - names
        assert not stale, f"{type(obj).__name__} lists fields it no longer has: {sorted(stale)}"


def t_a_malformed_kept_state_restores_nothing():
    race = rd.Race(TRACE, multi_lobby=True)
    good = race.state(0.0)["race"]
    assert rd.Race(TRACE, multi_lobby=True).restore_state({"v": 1, "race": good, "entries": {}, "cars": {}}, 0.0), \
        "the race's own fields alone restore"
    for bad in (None, [], {"v": 2}, {"v": 1, "entries": {"A": {"distance": "x"}}, "cars": {}, "race": good},
                {"v": 1, "entries": {}, "cars": {"a": {"t": "soon"}}, "race": good},
                {"v": 1, "entries": {"A": {"ends": {"two": 5.0}}}, "cars": {}, "race": good},
                {"v": 1, "entries": {}, "cars": {}, "race": dict(good, _lobby="1")},
                {"v": 1, "entries": {}, "cars": {}, "race": dict(good, _flag_entry="Z")},
                {"v": 1, "entries": {}, "cars": {}, "race": dict(good, _winner_entry=3)},
                {"v": 1, "entries": [], "cars": {}, "race": good}):
        race = rd.Race(TRACE, multi_lobby=True)
        assert race.restore_state(bad, 0.0) is False, f"{bad!r} must be refused"
        assert race._entries == {} and race._cars == {}, f"{bad!r} restored something"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
