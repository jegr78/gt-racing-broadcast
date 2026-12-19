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


def _service(d, clock, off=0.0, pick="good", gap=0.0):
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": pick},
                     trace_for=lambda _i: TRACE, multi_lobby=lambda: True,
                     clock=lambda: clock[0] + off, enabled=lambda: True,
                     wall=lambda: WALL0 + gap + clock[0], recording_dir=d)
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

    def quiet(self, seconds, restart=False, off=0.0, gap=0.0, seam=None):
        """No car sends for `seconds` while every car drives on; `restart` stops the
        relay meanwhile and starts a new one (with `off` its monotonic clock's jump, `gap`
        wall seconds more than the race clock and `seam(runtime_dir)` before it starts)."""
        if restart:
            assert self.svc._recorder()._writer.flush(60), "the recording writer finished its queue"
            if seam is not None:
                seam(self.d)
            self.svc = _service(self.d, self.clock, off, gap=gap)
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


def _lapped(restart):
    """E falls a lap behind, the relay restarts (or its senders are only quiet) and, less
    than a lap later, the red flag freezes the grid; E's restart delay."""
    r = _Race()
    slow = {"E": 20}
    r.speed = lambda car: slow.get(car.entry, 50)
    for _ in range(40):
        r.drive(10)
        st = {e["entry"]: e for e in r.svc.standings()["entries"]}
        if st["E"].get("lapped"):
            break
    assert st["E"].get("lapped"), "E is a lap down"
    r.drive(20)
    r.quiet(5, restart=restart)
    r.drive(10)
    r.svc.red_flag("rc:Anna")
    r.drive(2)
    places = {p["entry"]: p for p in r.svc._current().restart_places()}
    return places["E"]["delay_s"], L / 50


def t_a_lapped_car_keeps_its_restart_delay_when_the_red_flag_comes_soon_after_a_restart():
    want, lap = _lapped(False)
    got, _ = _lapped(True)
    assert want is not None and want > lap * 0.8, f"the oracle's E waits about a lap: {want}"
    assert got is not None and abs(got - want) <= 2.0, \
        f"a restarted relay still knows where the leader passed E's distance: {got} vs {want}"


def t_the_kept_history_holds_its_window_at_one_point_a_second_and_skips_a_team_left_out():
    r = _Race()
    r.drive(KEEP := int(rd.KEEP_HISTORY_S) + 120)
    hist = r.svc._current().history_state(WALL0)
    for n, (ts, ds) in hist["teams"].items():
        assert len(ts) == len(ds) <= rd.KEEP_HISTORY_S / rd.COARSE_STEP_S + 1, (n, len(ts))
        assert ts[-1] - ts[0] <= rd.KEEP_HISTORY_S and all(b - a >= rd.COARSE_STEP_S for a, b in zip(ts, ts[1:], strict=False)), n
    doc = r.svc._current().state(WALL0)
    doc["history"] = dict(hist, teams=dict(hist["teams"], Gone=[[0.0], [1.0]]))
    race = rd.Race(TRACE, multi_lobby=True)
    assert race.restore_state(json.loads(json.dumps(doc)), WALL0), "a team the state left out is skipped"
    assert len(race._entries["A"].cts) > KEEP / 2, "the window comes back as the coarse history"
    newest = doc["entries"]["A"]["cts"][0]
    ts, ds = hist["teams"]["A"]
    old = [i for i, t in enumerate(ts) if hist["base"] + t < newest - 50]
    short = dict(hist, teams={"A": [[ts[i] for i in old], [ds[i] for i in old]]})
    race = rd.Race(TRACE, multi_lobby=True)
    assert race.restore_state(json.loads(json.dumps(dict(doc, history=short))), WALL0)
    cts = list(race._entries["A"].cts)
    assert cts[-1:] == [newest - WALL0] and len(cts) == len(old) + 1, \
        "a history older than the state's newest coarse point ends with that point"
    for bad in ({"base": "x", "teams": {}}, {"base": 0.0, "teams": {"A": [[1.0, 2.0], [5.0]]}},
                {"base": 0.0, "teams": {"A": [[2.0, 1.0], [5.0, 6.0]]}}, {"base": 0.0, "teams": {"A": "x"}}):
        race = rd.Race(TRACE, multi_lobby=True)
        assert race.restore_state(json.loads(json.dumps(dict(doc, history=bad))), WALL0) is False, bad
        assert race._entries == {}, f"{bad!r} restored something"


def t_the_history_goes_under_its_own_key_every_ten_seconds_and_a_broken_one_leaves_the_state():
    r = _Race()
    rec, keys = r.svc._recorder(), []
    keep = rec.keep_state
    rec.keep_state = lambda text, key="race_state": (keys.append(key), keep(text, key=key))[1]
    r.drive(40)
    assert keys.count("race_state") > 3 * keys.count("race_history") and 3 <= keys.count("race_history") <= 5, \
        f"the state goes each second, the history every {dr.KEEP_HISTORY_EVERY_S} s: {keys}"
    assert r.svc._recorder()._writer.flush(60)
    hist = json.loads(rec.kept_state("race_history"))
    assert hist["id"] == json.loads(rec.kept_state())["id"] and hist["track"] == "good", hist
    want = _field(r.svc)
    rec._writer.put(lambda st: st.set_meta("race_history", json.dumps(dict(hist, history={"base": "x"}))))
    r.quiet(0, restart=True)
    got = _field(r.svc)
    plain = lambda f: {n: {k: v for k, v in row.items() if k not in ("gap_s", "interval_s")}  # noqa: E731
                       for n, row in f.items()}
    assert plain(got) == plain(want), f"a broken history leaves the state to restore without it: {got}"
    assert all(len(e.cts) == 0 for e in r.svc._current()._entries.values()), "and without any history"
    for other in ({"id": "other"}, {"track": "other"}):
        r.drive(20)
        rec = r.svc._recorder()
        assert rec._writer.flush(60)
        good = json.loads(rec.kept_state("race_history"))
        rec._writer.put(lambda st, h=dict(good, **other): st.set_meta("race_history", json.dumps(h)))
        r.quiet(0, restart=True)
        assert all(len(e.cts) == 0 for e in r.svc._current()._entries.values()), \
            f"a history of another race or layout ({other}) is not taken"
    r.drive(20)
    assert r.svc._recorder()._writer.flush(60)
    r.quiet(0, restart=True)
    assert all(len(e.cts) > 5 for e in r.svc._current()._entries.values()), "the race's own history is"


def t_a_cut_or_moved_history_is_kept_again_at_once():
    r = _Race()
    r.drive(30)
    rec, keys = r.svc._recorder(), []
    keep = rec.keep_state
    rec.keep_state = lambda text, key="race_state": (keys.append(key), keep(text, key=key))[1]
    r.drive(3)
    assert "race_history" not in keys, f"no new history within {dr.KEEP_HISTORY_EVERY_S} s: {keys}"
    race = r.svc._current()
    cut = r.clock[0] - 20.0
    race._cut_history(race._entries["A"], cut)
    r.drive(2)
    assert "race_history" in keys, f"a cut history is kept again at the next state: {keys}"
    assert rec._writer.flush(60)
    hist = json.loads(rec.kept_state("race_history"))["history"]
    times = [hist["base"] + t for t in hist["teams"]["A"][0]]
    dropped = [t - WALL0 for t in times if cut + 0.5 < t - WALL0 < cut + 15]
    assert not dropped and any(t - WALL0 <= cut for t in times), \
        f"the kept history has no point the cut dropped: {dropped}"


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


def t_a_correction_or_retirement_right_after_a_restart_counts_once_with_the_gaps_of_a_race_without_it():
    def after(restart, act):
        race = _finished_race()
        kept = _field(race.svc)
        race.quiet(30, restart=restart)
        act(race.svc)
        return kept, _field(race.svc)
    correct = lambda svc: svc.correct("rc:Anna", "C", -400.0, 0, reason="cut the chicane")  # noqa: E731
    kept, want = after(False, correct)
    _, got = after(True, correct)
    assert want["C"]["gap_s"] != kept["C"]["gap_s"], (want["C"], kept["C"])
    assert got["C"]["gap_s"] == want["C"]["gap_s"] and got["C"]["distance_m"] == want["C"]["distance_m"], \
        f"a correction moves the car; its gap is the one a race without the restart shows: {got['C']} vs {want['C']}"
    retire = lambda svc: svc.retire("rc:Anna", "B", True)  # noqa: E731
    kept, want = after(False, retire)
    _, got = after(True, retire)
    assert got["E"]["gap_s"] == want["E"]["gap_s"], \
        f"so does a retirement, which changes the leader: {got['E']} vs {want['E']}"


def t_the_finish_does_not_fire_again_after_a_restart():
    race = _finished_race()
    race.quiet(30, restart=True)
    rec = race.svc._recorder()
    assert not rec._running, "the finish stopped the recording, and a restart keeps it stopped"
    n = rec._store.span()
    race.svc.tick()
    race.drive(3)
    assert rec._writer.flush(10)
    assert rec._last_state == "finished" and rec._store.span() == n, \
        f"the recorder takes the restored finish as its baseline: no final sample again ({rec._last_state}, " \
        f"{rec._store.span()} vs {n})"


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



def _audit_rows(svc):
    with open(dr.audit_path_for(svc._path), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def _restart_then_change(mark):
    """B lost more than a lap to a DC; RED FLAG, restart, release, then every team's
    next driver change. B's distance after the restart and after the change."""
    R = _Race()
    s = R.svc
    R._go([R.a, R.c, R.e], [50] * 3, 70)
    if mark:
        s.rejoin("rc", "B", True)
    s.red_flag("rc")
    R.quiet(60)
    cars = [Car(R.feed, n.upper(), n + "9", L - 15, getattr(R, n).name) for n in "abce"]
    for k in cars:
        k.box = True
    R._go(cars, [None] * 4, 4)
    for k in cars:
        k.box = False
    R._go(cars, [50] * 4, 5)
    s.release("rc")
    R._go(cars, [50] * 4, 60)
    row = lambda: next(x for x in s.standings()["entries"] if x["entry"] == "B")  # noqa: E731
    after_restart = row()
    for k in cars:
        k.box = True
    R._go(cars, [None] * 4, 4)
    fresh = [Car(R.feed, k.entry, k.conn + "x", L - 15, "N" + k.entry) for k in cars]
    for k in fresh:
        k.box = True
    R._go(fresh, [None] * 4, 4)
    for k in fresh:
        k.box = False
    R._go(fresh, [50] * 4, 10)
    return after_restart, row()


def t_a_red_flag_restart_uses_up_an_open_rejoin_mark():
    marked_restart, marked_change = _restart_then_change(True)
    plain_restart, plain_change = _restart_then_change(False)
    assert marked_restart["rejoin"] is False, f"the restart is the team's rejoin: {marked_restart}"
    assert (marked_change["distance_m"], marked_change["lapped"]) == \
        (plain_change["distance_m"], plain_change["lapped"]), \
        f"the next driver change gives no laps back: {marked_change} vs {plain_change}"


def t_an_open_manual_go_lapses_at_the_red_flag_without_settling():
    r = rd.Race(TRACE, formation=False, multi_lobby=True)
    r.set_stints(4, 50)
    a1, b1 = Car(r, "A", "a1", L - 15, "Max"), Car(r, "B", "b1", L - 115, "Ann")
    t = _drive(r, [a1, b1], [50, 50], 0, 60)
    t = _drive(r, [b1], [50], t, 30)
    r.rejoin("A", True)
    r.rejoin_lead("A", True)
    a2 = Car(r, "A", "a2", L - 15, "Lea")
    a2.box = True
    t = _drive(r, [b1, a2], [50, None], t, 4)
    a2.box = False
    t = _drive(r, [b1, a2], [50, 50], t, 20)
    assert r._entries["A"].lead_fix is not None, "the manual GO waits for the lobby end"
    r.red_flag(t, "keep")
    t += 60
    assert r._entries["A"].lead_fix is None and "A" not in r._rejoin_lead, "RED FLAG ends the open manual GO"
    a3, b3 = Car(r, "A", "a3", L - 15, "Lea"), Car(r, "B", "b3", L - 115, "Ann")
    for c in (a3, b3):
        c.box = True
    t = _drive(r, [a3, b3], [None] * 2, t, 4)
    for c in (a3, b3):
        c.box = False
    t = _drive(r, [a3, b3], [50, 50], t, 10)
    r.release(t)
    t = _drive(r, [a3, b3], [50, 50], t, 400)
    before = {x["entry"]: x["distance_m"] for x in r.standings(t)["entries"]}
    b3.box = True
    t = _drive(r, [a3, b3], [50, None], t, 3)
    after = {x["entry"]: x["distance_m"] for x in r.standings(t)["entries"]}
    assert after["A"] - before["A"] < 200, f"B's later pit stop moves A by its own driving only: {before} -> {after}"


def _asked():
    """A red flag after the restart began: the crash question is open."""
    R = _Race()
    s = R.svc
    s.red_flag("rc")
    R.quiet(60)
    cars = []
    for n in "abce":
        k = Car(R.feed, n.upper(), n + "9", L - 15, getattr(R, n).name)
        k.box = True
        cars.append(k)
    R._go(cars, [None] * 4, 4)
    for k in cars:
        k.box = False
    R._go(cars, [50] * 4, 5)
    s.release("rc")
    R._go(cars, [50] * 4, 60)
    assert s.red_flag("rc")["crash_question"] is not None
    return R, s, cars


def t_the_crash_question_ends_with_the_finish():
    R, s, cars = _asked()
    s.release("rc")
    R._go(cars, [50] * 4, 30)
    s.finish("rc")
    assert s.standings()["crash_question"] is None, "a finished race asks nothing"
    before = [(x["entry"], x["distance_m"]) for x in s.standings()["entries"]]
    try:
        s.answer_crash("rc", "repeat", s._race.crash)
        raise AssertionError("an answer after the finish must change nothing")
    except dr.CrashAnswered:
        pass
    assert [(x["entry"], x["distance_m"]) for x in s.standings()["entries"]] == before
    assert any(r["action"] == "crash_question_lapsed" for r in _audit_rows(s)), "the audit says why it went"


def t_the_crash_question_ends_when_the_next_stint_lobby_begins():
    R, s, _cars = _asked()
    s._current()._lobby += 1
    assert s.standings()["crash_question"] is None, "the next stint lobby asks nothing about the last one"


def t_a_relay_restart_keeps_when_the_lobby_on_air_began():
    R = _Race()
    s = R.svc
    s.red_flag("rc")
    R.quiet(60)
    cars = [Car(R.feed, n.upper(), n + "9", L - 15, getattr(R, n).name) for n in "abce"]
    for k in cars:
        k.box = True
    R._go(cars, [None] * 4, 4)
    for k in cars:
        k.box = False
    R._go(cars, [50] * 4, 5)
    s.release("rc")
    R._go(cars, [50] * 4, 100)
    for k in cars:
        k.box = True
    R._go(cars, [None] * 4, 4)
    fresh = [Car(R.feed, k.entry, k.conn + "x", L - 15, "N" + k.entry) for k in cars]
    for k in fresh:
        k.box = True
    R._go(fresh, [None] * 4, 4)
    for k in fresh:
        k.box = False
    R._go(fresh, [50] * 4, 30)
    began = s._race._lobby_at
    assert s._race.lobby == 2 and began is not None
    R.a, R.b, R.c, R.e = fresh
    R.quiet(5, restart=True)
    s = R.svc
    R._go(fresh, [50] * 4, 10)
    assert abs(s._race._lobby_at - began) < 1.0, \
        f"lobby 2 began at {began}, not at the lobby 1 restart: {s._race._lobby_at}"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
