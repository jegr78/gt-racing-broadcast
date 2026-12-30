#!/usr/bin/env python3
"""The event simulation's driver library (#1233): the synthetic track, the cars and their
senders on simulated time, checked against the relay's own race engine. Nothing is
spawned and no socket is opened. Run: python3 tests/test_event_sim_drive.py"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(ROOT, "src", "scripts")):
    sys.path.insert(0, _p)
import drive  # noqa: E402
import gt7_crypto  # noqa: E402
import gt7_data  # noqa: E402
import gt7_telemetry  # noqa: E402
import gt7_tracks  # noqa: E402
import race_distance  # noqa: E402
import telemetry_probe  # noqa: E402

drive.PACKETS_PER_TICK = 1   # the cipher is pure Python: one packet a tick keeps this quick
TRACK = "6e378b"
LENGTH = 1200.0
TEAMS = drive.roster(4)


class Wire:
    """Collects what the senders post, decoded: {code: [sample, ...]}."""

    def __init__(self):
        self.samples = {}
        self.now = 0.0

    def __call__(self, code, body):
        for raw in telemetry_probe.decode_batch(body):
            kind, plain = gt7_crypto.decrypt_typed(raw)
            pkt = gt7_telemetry.parse_packet(plain)
            self.samples.setdefault(code, []).append(
                {"t": self.now, "lap": pkt.lap, "speed_kmh": pkt.speed_mps * 3.6, "x": pkt.pos_x,
                 "z": pkt.pos_z, "last_ms": pkt.last_ms, "best_ms": pkt.best_ms, "pid": pkt.packet_id,
                 "kind": kind, "fuel": pkt.fuel_level, "position": pkt.race_position,
                 "cars": pkt.car_count, "loading": pkt.loading})

    def last(self, code):
        return self.samples[code][-1]

    def count(self, code):
        return len(self.samples.get(code, []))


def field(wire, cars=4, seed=7, stints=2):
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=seed)
    for k, entry in enumerate(TEAMS[:cars]):
        f.add(entry, [f"D{k}S{s}" for s in range(stints)])
        for s in range(stints):
            f.set_code(entry, s, f"c{k}s{s}")
    return f


def run(f, wire, seconds, until=None, dt=drive.TICK_S):
    """Step simulated time; returns True when `until` came true."""
    for _ in range(int(seconds / dt)):
        wire.now += dt
        f.step(wire.now, dt)
        if until is not None and until():
            return True
    return until is None


def lateral(f, sample):
    """Metres between a sample and the racing line."""
    best = None
    for a, b in zip(f.line.trace, f.line.trace[1:], strict=False):
        dx, dz = b["x"] - a["x"], b["z"] - a["z"]
        u = ((sample["x"] - a["x"]) * dx + (sample["z"] - a["z"]) * dz) / ((dx * dx + dz * dz) or 1.0)
        u = max(0.0, min(1.0, u))
        d = ((sample["x"] - a["x"] - u * dx) ** 2 + (sample["z"] - a["z"] - u * dz) ** 2) ** 0.5
        best = d if best is None else min(best, d)
    return best


def t_the_synthetic_track_is_data_the_relay_accepts():
    path = drive.synthetic_path(LENGTH)
    doc = drive.signatures_doc(TRACK, path)
    assert gt7_data.validate("signatures.json", json.dumps(doc).encode()) >= gt7_data.MIN_SIGNATURES, \
        "the relay's own validator must accept the simulated signatures"
    tmp = tempfile.mkdtemp(prefix="racecast-drive-test-")
    try:
        drive.write_track_data(tmp, TRACK, LENGTH)
        ref = gt7_tracks.TrackDB.load(tmp, os.path.join(ROOT, "src", "assets", "gt7")).reference_trace(TRACK)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    assert ref, "the relay finds a downloaded line for the picked layout"
    mine = drive.trace(path)
    assert abs(ref[-1]["d"] - mine[-1]["d"]) < 0.01, "the drivers and the relay agree on the lap length"
    assert abs(mine[-1]["d"] - LENGTH) < LENGTH * 0.02, f"the lap is about {LENGTH} m, not {mine[-1]['d']}"
    assert (mine[0]["x"], mine[0]["z"]) == (mine[-1]["x"], mine[-1]["z"]), "the line is closed"


def _host(tmp, track, line, raw=None):
    """A host runtime whose downloaded signatures.json holds `line` for `track`."""
    host = os.path.join(tmp, "host-" + track + str(len(line)))
    os.makedirs(gt7_data.data_dir(host))
    with open(os.path.join(gt7_data.data_dir(host), "signatures.json"), "w", encoding="utf-8") as fh:
        doc = drive.signatures_doc(track, line)
        doc["signatures"][0]["provenance"] = "survey"     # as a downloaded file names it
        fh.write(raw if raw is not None else json.dumps(doc))
    return host


def t_the_hosts_line_is_driven_when_it_fits_the_scenarios_lap():
    tmp = tempfile.mkdtemp(prefix="racecast-drive-test-")
    try:
        line = [[x + 500.0, z - 300.0] for x, z in drive.synthetic_path(2000.0)]   # away from the stadium's spot
        host = _host(tmp, TRACK, line)
        home = os.path.join(tmp, "home")
        drive.write_track_data(home, TRACK, 2000.0, host=host)
        with open(os.path.join(gt7_data.data_dir(home), "signatures.json"), "rb") as fh, \
                open(os.path.join(gt7_data.data_dir(host), "signatures.json"), "rb") as src:
            assert fh.read() == src.read(), "the host's file is copied, so the relay reads the same line"
        ref = drive.home_trace(home, TRACK)
        assert (ref[0]["x"], ref[0]["z"]) == tuple(line[0]), f"the drivers drive the host's line, not {ref[0]}"

        def stadium(length, host_dir):
            target = os.path.join(tmp, f"home-{length}-{os.path.basename(host_dir)}")
            drive.write_track_data(target, TRACK, length, host=host_dir)
            first = drive.home_trace(target, TRACK)[0]
            return (first["x"], first["z"]) == tuple(drive.synthetic_path(length)[0])
        assert stadium(1200.0, host), "a host line of another lap length keeps the scenario's synthetic lap"
        assert stadium(2000.0, _host(tmp, "aaaaaa", line)), "a host without the layout's line: the synthetic lap"
        assert stadium(2000.0, _host(tmp, TRACK, line[:3], raw="{broken")), "an invalid host file: the synthetic lap"
        assert stadium(2000.0, os.path.join(tmp, "nothing")), "no host file: the synthetic lap"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def t_the_line_note_says_where_the_line_came_from():
    tmp = tempfile.mkdtemp(prefix="racecast-drive-test-")
    try:
        line = [[x + 500.0, z] for x, z in drive.synthetic_path(2000.0)]
        hosted = os.path.join(tmp, "hosted")
        drive.write_track_data(hosted, TRACK, 2000.0, host=_host(tmp, TRACK, line))
        note = drive.line_note(hosted, TRACK)
        assert note.startswith("host signatures.json (") and note.endswith(" m)"), note
        plain = os.path.join(tmp, "plain")
        drive.write_track_data(plain, TRACK, 1200.0)
        assert drive.line_note(plain, TRACK).startswith("simulated lap ("), drive.line_note(plain, TRACK)
        assert drive.line_note(os.path.join(tmp, "none"), TRACK) == "none", "no line, no note"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def t_a_simulated_lap_instead_of_the_tracks_own_line_is_a_finding():
    msg = drive.line_finding("simulated lap (5800 m)", TRACK, 5800)
    assert msg and TRACK in msg and "5800" in msg, f"the run says the map shows no real circuit: {msg}"
    assert drive.line_finding("host signatures.json (Suzuka, 5807 m)", TRACK, 5800) is None
    assert drive.line_finding("none", TRACK, 5800) is None, "a run without a line draws no map to report"


def t_the_spread_bounds_each_laps_pace_around_the_cars_own():
    def paces(spread):
        f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), lambda c, b: None, seed=3, spread=spread)
        f.add(TEAMS[0], ["D0"])
        car, out = f.cars[0], []
        for n in range(200):
            f._crossed(car, float(n))
            out.append(car.pace - car.base)
        return out
    wide, tight = paces(drive.LAP_SPREAD_MPS), paces(0.1)
    assert max(map(abs, tight)) <= 0.1 < max(map(abs, wide)) <= drive.LAP_SPREAD_MPS, (max(tight), max(wide))
    for bad in (-0.1, 2.0, "x"):
        try:
            drive.Field(drive.trace(drive.synthetic_path(LENGTH)), lambda c, b: None, spread=bad)
        except ValueError as exc:
            assert "spread" in str(exc), exc
        else:
            raise AssertionError(f"a spread of {bad!r} is refused")


def t_a_track_must_be_long_enough_for_its_pit_lane():
    try:
        drive.synthetic_path(300.0)
    except ValueError as exc:
        assert "at least" in str(exc), exc
    else:
        raise AssertionError("a lap shorter than the pit lane must be refused")


def t_the_roster_is_unique_team_labels_with_numbers():
    teams = drive.roster(15)
    assert len(set(teams)) == 15 and all("#" in t for t in teams), teams
    for bad in (0, 16):
        try:
            drive.roster(bad)
        except ValueError:
            continue
        raise AssertionError(f"roster({bad}) must be refused")


def t_the_same_seed_drives_the_same_race():
    def batches(seed):
        sent = []
        f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), lambda code, body: sent.append((code, body)),
                        seed=seed)
        for k, entry in enumerate(TEAMS):
            f.add(entry, ["a"])
            f.set_code(entry, 0, f"c{k}")
        f.start()
        for i in range(300):
            f.step(i * drive.TICK_S, drive.TICK_S)
        return sent
    assert batches(7) == batches(7), "a seed must fix every packet"
    assert batches(7) != batches(8), "another seed must drive another race"


def _saved_and_restored(prepare, then, gap=5000.0):
    """The batches a field posts after `prepare`, and those of its saved and restored copy on a
    clock `gap` seconds later; `then(field)` runs on both after the save."""
    trace = drive.trace(drive.synthetic_path(LENGTH))
    sent, again = [], []
    f = drive.Field(trace, lambda code, body: sent.append((code, body)), seed=7, positions=True)
    for k, entry in enumerate(TEAMS):
        f.add(entry, [f"D{k}S{s}" for s in range(3)])
        for s in range(3):
            f.set_code(entry, s, f"c{k}s{s}")
    now = prepare(f)
    doc = json.loads(json.dumps(f.state(now)))
    g = drive.Field.from_state(doc, trace, lambda code, body: again.append((code, body)), now + gap)
    del sent[:]
    for field, t0 in ((f, now), (g, now + gap)):
        then(field)
        for i in range(1, 900):
            field.step(t0 + i * drive.TICK_S, drive.TICK_S)
    return sent, again


def t_a_saved_field_drives_on_like_the_one_it_was_saved_from():
    def mid_change(f):
        f.start()
        t = 0.0
        while not all(c.lap >= 2 for c in f.cars):
            t += drive.TICK_S
            f.step(t, drive.TICK_S)
        f.open_next(1)
        f.mute(TEAMS[3])
        while not all(c.next is not None and c.next.mode == "stand" for c in f.cars[:2]):
            t += drive.TICK_S
            f.step(t, drive.TICK_S)
        f.box()
        while not any((c.pit or {}).get("stood") is not None for c in f.cars):
            t += drive.TICK_S
            f.step(t, drive.TICK_S)
        for _ in range(5):
            t += drive.TICK_S
            f.step(t, drive.TICK_S)
        return t
    sent, again = _saved_and_restored(mid_change, lambda f: f.allow_change())
    assert len(sent) > 1000 and sent == again, \
        "a field restored a long time later posts every packet the saved one posts"


def t_every_field_car_and_sender_attribute_is_kept_or_named_as_rebuilt():
    f = field(Wire())
    f.start()
    f.open_next(1)
    car, sender = f.cars[0], f.cars[0].sender
    for obj, kept, rebuilt in ((f, drive.FIELD_STATE, drive.FIELD_REBUILT), (car, drive.CAR_STATE, ()),
                               (sender, drive.SENDER_STATE, ())):
        names = set(vars(obj))
        assert names == set(kept) | set(rebuilt), \
            f"{type(obj).__name__}: kept or rebuilt, never silently lost: {sorted(names ^ (set(kept) | set(rebuilt)))}"


def t_the_lap_counter_reads_0_on_the_grid_and_steps_at_the_line():
    wire = Wire()
    f = field(wire, cars=1)
    run(f, wire, 2.0)
    grid = wire.last("c0s0")
    assert grid["lap"] == 0 and grid["speed_kmh"] == 0, f"a car on the grid stands on lap 0: {grid}"
    f.start()
    assert run(f, wire, 20.0, lambda: wire.last("c0s0")["lap"] == 1), "the first crossing starts lap 1"
    assert wire.last("c0s0")["last_ms"] == -1, "no lap time before a complete lap"
    assert run(f, wire, 60.0, lambda: wire.last("c0s0")["lap"] == 2), "the second crossing starts lap 2"
    first_ms = wire.last("c0s0")["last_ms"]
    assert first_ms > 0 and wire.last("c0s0")["best_ms"] == -1, "GT7 marks lap 1 of a standing start red: no best lap"
    assert run(f, wire, 60.0, lambda: wire.last("c0s0")["lap"] == 3), "the third crossing starts lap 3"
    lap_ms = wire.last("c0s0")["last_ms"]
    pace = f.car(TEAMS[0]).base
    assert abs(lap_ms / 1000 - f.line.length / pace) < 1.0, f"a flying lap took {lap_ms} ms at {pace:.1f} m/s"
    assert wire.last("c0s0")["best_ms"] == lap_ms, "the first valid lap is the best lap"
    assert run(f, wire, 60.0, lambda: wire.last("c0s0")["lap"] == 4), "the fourth crossing starts lap 4"
    assert wire.last("c0s0")["best_ms"] == min(lap_ms, wire.last("c0s0")["last_ms"]), "the best lap is the quicker one"
    pids = [s["pid"] for s in wire.samples["c0s0"]]
    assert pids == sorted(set(pids)), "packet ids rise, one per packet"


def t_after_a_flying_start_lap_1_is_a_valid_best_lap():
    wire = Wire()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7, start="flying")
    f.add(TEAMS[0], ["D0S0"])
    f.set_code(TEAMS[0], 0, "c0s0")
    f.start()
    car = f.car(TEAMS[0])
    assert car.v == car.pace, "a flying start leaves the grid at racing speed"
    assert run(f, wire, 60.0, lambda: wire.last("c0s0")["lap"] == 2), "the second crossing starts lap 2"
    lap_1 = wire.last("c0s0")["last_ms"]
    assert lap_1 > 0 and wire.last("c0s0")["best_ms"] == lap_1, "GT7 takes lap 1 of a flying start as best lap"
    fails = None
    try:
        drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, start="rolling")
    except ValueError as exc:
        fails = exc
    assert fails is not None and "standing or flying" in str(fails), fails


def t_race_session_puts_the_cars_on_a_new_grid_in_the_given_order_on_lap_0():
    wire = Wire()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7, start="flying")
    for k, entry in enumerate(TEAMS[:3]):
        f.add(entry, [f"D{k}"])
        f.set_code(entry, 0, f"c{k}")
    f.start()
    assert run(f, wire, 120.0, lambda: all(wire.last(f"c{k}")["lap"] >= 2 for k in range(3))), "qualifying laps"
    order = [TEAMS[2], TEAMS[0], TEAMS[1]]
    f.race_session(order)
    run(f, wire, 2.0)
    assert [c.entry for c in f.cars] == order, "the grid is the given order"
    grid = {e: f.car(e) for e in order}
    assert all(wire.last(f"c{k}")["lap"] == 0 and wire.last(f"c{k}")["speed_kmh"] == 0 for k in range(3)), \
        "every car stands on lap 0"
    assert all(wire.last(f"c{k}")["best_ms"] == -1 for k in range(3)), "GT7 clears the lap times in a new session"
    assert grid[order[0]].odo > grid[order[1]].odo > grid[order[2]].odo, "pole stands furthest forward"
    f.start()
    run(f, wire, 1.0)
    assert all(c.v < c.pace for c in f.cars), "the race session starts standing"
    assert run(f, wire, 30.0, lambda: wire.last("c2")["lap"] == 1), "the first crossing starts lap 1 again"


def t_hold_gap_keeps_the_car_behind_within_half_a_second():
    wire = Wire()
    f = field(wire, cars=3, stints=1)
    ahead, held = TEAMS[1], TEAMS[0]
    f.start()
    f.hold_gap(held, ahead, 3.0)
    crossings = {}
    for _ in range(int(400 / drive.TICK_S)):
        laps = {e: f.car(e).lap for e in (ahead, held)}
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S)
        for e in (ahead, held):
            if f.car(e).lap > laps[e]:
                crossings.setdefault(e, {})[f.car(e).lap] = wire.now
        if f.car(held).lap >= 3:
            assert f.car(held).odo < f.car(ahead).odo, "the held car never overtakes"
        if len(crossings.get(held, {})) >= 6:
            break
    late = [lap for lap in crossings[held] if lap >= 4 and lap in crossings[ahead]]
    assert len(late) >= 3, crossings
    for lap in late:
        gap = crossings[held][lap] - crossings[ahead][lap]
        assert abs(gap - 3.0) <= 0.5, f"lap {lap}: {gap:.2f} s behind, not 3.0 s"


def _laps_driven(f, wire, laps, entry):
    """Step `f` until `entry` drove `laps` more laps; the running order by odometer then."""
    start = f.car(entry).lap
    while f.car(entry).lap < start + laps:
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S)
    return [c.entry for c in sorted(f.cars, key=lambda c: -c.odo)]


def t_a_pushed_car_passes_the_cars_ahead_and_keeps_its_pace_per_lap():
    wire = Wire()
    f = field(wire, cars=3, stints=1)
    f.start()
    last = TEAMS[2]
    assert _laps_driven(f, wire, 2, last)[-1] == last, "without a push the grid order holds"
    base = f.car(last).base
    f.push(last, 2.0)
    order = _laps_driven(f, wire, 4, last)
    assert order[0] == last, f"the pushed car leads after four laps: {order}"
    assert f.car(last).pace >= base + 2.0 - 0.45, "the push lasts across each lap's pace draw"


def t_a_push_is_a_bounded_number_for_a_known_car():
    wire = Wire()
    f = field(wire, cars=2, stints=1)
    for entry, mps, needle in ((TEAMS[0], 0, "0.1-5"), (TEAMS[0], 9, "0.1-5"), (TEAMS[0], "2", "0.1-5"),
                               ("nobody", 1.0, "nobody")):
        try:
            f.push(entry, mps)
            raise AssertionError(f"push({entry!r}, {mps!r}) must be refused")
        except drive.DriveError as exc:
            assert needle in str(exc), str(exc)


def t_gt7_positions_are_opt_in_and_follow_the_running_order():
    wire = Wire()
    plain = field(wire, cars=2)
    run(plain, wire, 1.0)
    assert wire.last("c0s0")["position"] is None, "without positions the field leaves 0x84 empty"
    wire = Wire()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7, positions=True)
    for k, entry in enumerate(TEAMS[:3]):
        f.add(entry, [f"D{k}"])
        f.set_code(entry, 0, f"c{k}s0")
    f.start()
    run(f, wire, 30.0)
    order = sorted(range(3), key=lambda k: -f.cars[k].odo)
    got = [wire.last(f"c{k}s0")["position"] for k in order]
    assert got == [1, 2, 3], f"0x84 names each car's place on the road: {got}"
    assert {wire.last(f"c{k}s0")["cars"] for k in range(3)} == {3}, "and the cars in the session"


def t_a_sender_without_a_code_sends_nothing():
    wire = Wire()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7)
    f.add(TEAMS[0], ["a"])
    f.start()
    run(f, wire, 3.0)
    assert wire.samples == {}, "an unregistered driver has no code to send with"


def t_a_pit_stop_stands_off_the_line_and_then_leaves():
    wire = Wire()
    f = field(wire, cars=1)
    f.start()
    run(f, wire, 5.0)
    f.pit(TEAMS[0], seconds=4.0)
    car = f.car(TEAMS[0])
    assert run(f, wire, 60.0, lambda: car.mode == "stand"), "the car reaches its box"
    run(f, wire, 1.0)
    s = wire.last("c0s0")
    assert s["speed_kmh"] == 0 and lateral(f, s) > race_distance.BOX_LATERAL_M, \
        f"a boxed car stands more than {race_distance.BOX_LATERAL_M} m off the line: {lateral(f, s):.1f} m"
    assert run(f, wire, 30.0, lambda: car.mode == "drive"), "the car leaves after its stop"
    assert lateral(f, wire.last("c0s0")) < 1.0, "back on the line"
    f.pit(TEAMS[0], seconds=4.0, lap=4)
    assert run(f, wire, 400.0, lambda: car.mode == "stand") and car.lap == 4, \
        f"a stop asked for lap 4 waits for that lap: lap {car.lap}"
    try:
        f.pit("Nobody #0", seconds=1.0)
    except drive.DriveError as exc:
        assert "Nobody #0" in str(exc)
    else:
        raise AssertionError("an unknown entry must be refused")


def t_box_holds_every_car_until_its_release():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 5.0)
    f.box([TEAMS[1], TEAMS[0], TEAMS[2]])
    assert run(f, wire, 80.0, lambda: all(c.mode == "stand" for c in f.cars)), "every car stands in the box"
    run(f, wire, 20.0)
    assert all(c.mode == "stand" for c in f.cars), "a boxed field waits for its release"
    spot = {c.entry: c.odo % f.line.length for c in f.cars}
    assert spot[TEAMS[1]] > spot[TEAMS[0]] > spot[TEAMS[2]], f"the box order is the order asked for: {spot}"
    f.release()
    assert run(f, wire, 60.0, lambda: all(c.mode == "drive" for c in f.cars)), "every car left the box"
    order = sorted(f.cars, key=lambda c: c.left_at)
    assert [c.entry for c in order] == TEAMS[:3], "cars leave in the order they arrived, each by its gap"


def _new_session(how):
    """(wire, field, cars) just after the host opened a new session the way `how` names."""
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    assert run(f, wire, 600.0, lambda: all(c.lap >= 2 for c in f.cars))
    if how == "next lobby with a DC team":
        f.drop(TEAMS[2])
        f.open_next(1, [TEAMS[2]])
        return wire, f, [c.next for c in f.cars]
    if how == "lobby crash":
        f.crash()
        f.restart_lobby(0, TEAMS[:3])
    else:
        f.end_session()
    f.start()
    return wire, f, f.cars


def t_no_car_of_a_new_session_starts_in_the_box():
    for how in ("next lobby with a DC team", "lobby crash", "session ended by the host"):
        wire, f, cars = _new_session(how)
        boxed = {}

        def watch(cars=cars, boxed=boxed):
            for c in cars:
                if c.mode in ("pit_in", "stand"):
                    boxed.setdefault(c.entry, c.lap)
            return all(c.mode == "stand" for c in cars)
        assert run(f, wire, 120.0, watch), f"{how}: every car reaches its box"
        assert boxed == dict.fromkeys(TEAMS[:3], 1), f"{how}: each boxes at the end of lap 1, never on lap 0: {boxed}"


def t_a_lobby_of_n_laps_boxes_each_car_at_the_end_of_its_lap_n_minus_1():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    f.box(laps=3)
    boxed = {}

    def watch():
        for c in f.cars:
            if c.mode == "pit_in" and c.entry not in boxed:
                boxed[c.entry] = c.lap
        return all(c.mode == "stand" for c in f.cars)
    assert run(f, wire, 600.0, watch), "every car boxes"
    assert boxed == {c.entry: 2 for c in f.cars}, f"each car turns into the pit lane at the end of its lap 2: {boxed}"


def _box_entries(leader_first):
    """(order the cars drove into the pit lane, per car the time it stood) for a box call
    made just after the leader passed the pit entry."""
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    entry_s = f.box_station - drive.PIT_IN_M
    lead = f.car(TEAMS[0])
    assert run(f, wire, 60.0, lambda: entry_s + 5 < lead.odo % f.line.length < entry_s + 40)
    f.box(TEAMS[:3], leader_first=leader_first)
    entered, stood = [], {}

    def watch():
        for c in f.cars:
            if c.mode != "drive" and c.entry not in entered:
                entered.append(c.entry)
            if c.mode == "stand" and c.entry not in stood:
                stood[c.entry] = wire.now
        return len(stood) == 3
    assert run(f, wire, 120.0, watch), "every car stands in the box"
    return entered, stood


def t_a_box_call_with_leader_first_lets_no_car_into_the_pit_lane_before_the_leader():
    entered, stood = _box_entries(leader_first=True)
    assert entered[0] == TEAMS[0] and min(stood, key=stood.get) == TEAMS[0], \
        f"the leader drives in first though it had just passed the pit entry: {entered}"
    entered, _ = _box_entries(leader_first=False)
    assert entered[0] != TEAMS[0], f"without it the cars behind the leader box first: {entered}"


def t_a_dropped_leader_does_not_keep_the_field_out_of_the_box():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 5.0)
    f.box(TEAMS[:3], leader_first=True)
    f.drop(TEAMS[0])
    assert run(f, wire, 80.0, lambda: all(c.mode == "stand" for c in f.cars[1:])), \
        "the others box once the leader they wait for has dropped"


def t_a_plain_pit_stop_of_the_leader_does_not_lift_the_leader_first_box_call():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 5.0)
    f.pit(TEAMS[0], seconds=2.0)
    f.box(TEAMS[:3], leader_first=True)
    held = []

    def watch():
        for c in f.cars:
            if c.mode == "pit_in" and c.pit.get("hold") and c.entry not in held:
                held.append(c.entry)
        return len(held) == 3
    assert run(f, wire, 400.0, watch), "every car drives in for the hold"
    assert held[0] == TEAMS[0], f"the leader's plain stop before its hold keeps the others out: {held}"


def t_after_the_chequered_flag_each_car_stops_sending_once_it_crosses_the_line():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    lead = f.car(TEAMS[0])
    assert run(f, wire, 600.0, lambda: lead.lap >= 2)
    at = {c.entry: c.lap for c in f.cars}
    f.chequer(done=[TEAMS[0]])
    assert lead.mode == "off", "a car that already took the flag stops at once"
    assert run(f, wire, 300.0, lambda: all(c.mode == "off" for c in f.cars)), "every car finishes its lap"
    for k, c in enumerate(f.cars[1:], 1):
        assert wire.last(f"c{k}s0")["lap"] == at[c.entry] + 1, \
            f"{c.entry} sends the crossing of the line, then nothing: {wire.last(f'c{k}s0')} {at}"
    sent = {k: wire.count(f"c{k}s0") for k in range(3)}
    run(f, wire, 5.0)
    assert {k: wire.count(f"c{k}s0") for k in range(3)} == sent, "the senders stay quiet"


def t_a_car_that_crossed_the_line_after_the_leaders_flag_has_finished_too():
    wire = Wire()
    f = field(wire, cars=3, stints=1)
    f.start()
    lead, second = f.car(TEAMS[0]), f.car(TEAMS[1])
    assert run(f, wire, 600.0, lambda: lead.lap >= 3)
    flag_lap = lead.lap
    assert run(f, wire, 60.0, lambda: second.lap == flag_lap), "the second car crosses after the leader's flag"
    third = f.car(TEAMS[2])
    assert third.lap < flag_lap, "the third car is still short of the line"
    f.chequer()
    f.chequer(done=[TEAMS[0]])
    assert second in f._finish_order, "a car that crossed after the leader's flag finished there, as in GT7"
    assert run(f, wire, drive.FINISH_TAIL_S + 1.0, lambda: second.mode == "off"), "it stops after its run-out"
    assert second.lap == flag_lap, "it starts no further lap"
    assert third.mode != "off", "a car short of the line drives on to it"
    assert run(f, wire, 120.0, lambda: third.mode == "off")
    assert [c.entry for c in f._finish_order] == [TEAMS[0], TEAMS[1], TEAMS[2]], f._finish_order


def t_a_flagged_car_drives_on_past_the_line_before_it_stops_sending():
    wire = Wire()
    f = field(wire, cars=2, stints=1)
    f.start()
    car = f.car(TEAMS[1])
    assert run(f, wire, 600.0, lambda: car.lap >= 2)
    at = car.lap
    f.chequer()
    assert run(f, wire, 120.0, lambda: car.lap > at), "the car crosses the line after the flag"
    crossed = wire.now
    assert run(f, wire, drive.FINISH_TAIL_S + 1.0, lambda: car.mode == "off")
    tail = [x for x in wire.samples["c1s0"] if x["t"] > crossed]
    assert tail and all(x["lap"] == at + 1 and x["speed_kmh"] > 0 for x in tail), \
        "GT7 keeps sending while the car runs on past the line, so one lost sample never hides the finish"
    assert tail[-1]["t"] - crossed >= drive.FINISH_TAIL_S - drive.TICK_S, tail[-1]["t"] - crossed
    sent = wire.count("c1s0")
    run(f, wire, 5.0)
    assert wire.count("c1s0") == sent, "then the sender stays quiet"


def t_a_crossing_in_a_catch_up_step_is_still_sent_before_the_car_stops():
    wire = Wire()
    f = field(wire, cars=2)
    f.start()
    assert run(f, wire, 600.0, lambda: f.cars[1].lap >= 1)
    at = f.cars[1].lap
    f.chequer()
    tick, crossed = 0, False
    while f.cars[1].mode != "off" and tick < 5000:
        tick += 1
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S, post=crossed)            # the crossing falls in a step that posts nothing
        crossed = crossed or f.cars[1].lap > at
    assert wire.last("c1s0")["lap"] == at + 1, \
        f"the crossing reaches the relay although it fell in a step that posts nothing: {wire.last('c1s0')}"


def t_a_finished_car_keeps_its_place_in_gt7s_order():
    wire = Wire()
    f = field(wire, cars=3)
    f.positions = True
    f.start()
    lead = f.car(TEAMS[0])
    assert run(f, wire, 600.0, lambda: lead.lap >= 2)
    order = sorted(f.cars, key=lambda c: -c.odo)
    f.chequer(done=[order[0].entry])
    run(f, wire, 2.0)
    k = TEAMS.index(order[1].entry)
    assert wire.last(f"c{k}s0")["position"] == 2, \
        f"the car behind the winner stays P2 in GT7's order after the winner stops: {wire.last(f'c{k}s0')}"


def t_the_next_lobby_drives_lap_1_and_each_car_takes_over_at_its_box_stop():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    assert run(f, wire, 600.0, lambda: f.car(TEAMS[0]).lap >= 2)
    f.open_next(1)
    assert all(c.next is not None for c in f.cars), "every running car gets its next lobby's car"
    assert run(f, wire, 600.0, lambda: all(c.next.mode == "stand" for c in f.cars)), "each drives lap 1 and boxes"
    assert all(c.next.lap == 1 for c in f.cars), [c.next.lap for c in f.cars]
    assert all(c.mode == "drive" and c.active == 0 for c in f.cars), "the old lobby races on meanwhile"
    run(f, wire, 60.0)
    assert all(c.next is not None and c.next.mode == "stand" for c in f.cars), \
        "no next car leaves its box before its team's old car stands there"
    f.box()
    f.allow_change()
    assert run(f, wire, 120.0, lambda: all(c.next is None and c.active == 1 and c.mode == "drive" for c in f.cars)), \
        [(c.entry, c.active, c.mode) for c in f.cars]
    old = {k: wire.count(f"c{k}s0") for k in range(3)}
    run(f, wire, 5.0)
    assert {k: wire.count(f"c{k}s0") for k in range(3)} == old, "the old lobby's senders stop at the change"
    assert all(wire.last(f"c{k}s1")["speed_kmh"] > 0 for k in range(3)), "the next drivers race on"
    assert f.stint == 1


def _overlap(cars=3, stints=2, positions=False):
    wire = Wire()
    f = field(wire, cars=cars, stints=stints)
    f.positions = positions
    f.start()
    assert run(f, wire, 600.0, lambda: all(c.lap >= 2 for c in f.cars))
    return wire, f


def t_a_next_lobby_car_starts_low_on_fuel_and_refuels_at_its_change():
    wire, f = _overlap()
    f.open_next(1)
    run(f, wire, 2.0)
    assert all(wire.last(f"c{k}s1")["fuel"] <= drive.NEXT_START_FUEL for k in range(3)), \
        "the next lobby's drivers start with little fuel"
    f.box()
    f.allow_change()
    assert run(f, wire, 900.0, lambda: all(c.active == 1 and c.mode == "drive" for c in f.cars))
    fills = [wire.last(f"c{k}s1")["fuel"] for k in range(3)]
    assert all(drive.NEXT_FILL_L[0] - 3 <= x <= drive.NEXT_FILL_L[1] for x in fills), \
        f"each fills to its own amount at the stop where it takes over: {fills}"
    assert len({round(x) for x in fills}) > 1, f"the amount differs per driver: {fills}"


def t_a_next_car_stands_as_long_as_its_refuelling_takes_from_the_go_signal():
    wire, f = _overlap(cars=1)
    f.open_next(1)
    old = f.cars[0]
    twin = old.next
    assert run(f, wire, 600.0, lambda: twin.mode == "stand")
    f.box()
    assert run(f, wire, 900.0, lambda: old.mode == "stand" and old.pit["stood"] is not None)
    go, fuel = old.pit["stood"], twin.fuel
    assert run(f, wire, 120.0, lambda: f.cars[0] is twin and twin.mode != "stand"), \
        "the go signal alone lets it leave, before any stint switch on air"
    need = drive.TYRE_CHANGE_S + (twin.fill - fuel) / drive.REFUEL_LPS
    assert abs(wire.now - go - need) < 0.5, \
        f"it leaves {wire.now - go:.1f} s after the go, tyres then refuelling take {need:.1f} s"


def t_only_the_old_car_s_change_stop_is_the_go_signal():
    wire, f = _overlap(cars=2)
    f.open_next(1)
    assert run(f, wire, 600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    f.pit(TEAMS[0], 5.0)
    run(f, wire, 90.0)
    assert all(c.next is not None and c.next.mode == "stand" for c in f.cars), "a plain pit stop gives no go"


def t_a_next_car_of_a_dropped_team_waits_for_the_stint_switch():
    wire, f = _overlap(cars=2)
    f.open_next(1)
    assert run(f, wire, 600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    f.drop(TEAMS[0])
    run(f, wire, 90.0)
    assert f.car(TEAMS[0]).next is not None, "nobody gives a dropped team's next driver the go"
    f.allow_change()
    assert run(f, wire, 120.0, lambda: f.car(TEAMS[0]).active == 1 and f.car(TEAMS[0]).mode == "drive"), \
        "the stint switch lets it go"


def t_the_next_car_s_fuel_rises_while_it_refuels():
    wire, f = _overlap(cars=1)
    f.open_next(1)
    twin = f.cars[0].next
    assert run(f, wire, 600.0, lambda: twin.mode == "stand")
    f.box()
    levels = []
    def watch():
        if twin.mode == "stand":
            levels.append(wire.last("c0s1")["fuel"])
        return f.cars[0] is twin and twin.mode != "stand"
    assert run(f, wire, 900.0, watch)
    rising = [b for a, b in zip(levels, levels[1:], strict=False) if b > a]
    assert len(rising) > 20 and levels[0] < 10 < levels[-1], f"the gauge climbs at the refuel rate: {levels[::50]}"


def t_the_next_lobby_keeps_the_old_cars_boxing_behind_their_leader():
    wire, f = _overlap(cars=4)
    f.open_next(1)
    lead = max(f.cars, key=lambda c: c.odo)
    f.box(leader_first=True, laps=lead.lap + 3)           # the next cars reach their box first
    assert run(f, wire, 300.0, lambda: lead.next.mode == "stand") and lead.mode == "drive"
    assert f.box_lead == lead.entry, "the leader's next car in its box does not lift the old cars' box order"
    first = []
    def boxed():
        for c in f.cars:
            if c.mode in ("pit_in", "stand") and c.entry not in first:
                first.append(c.entry)
        return len(first) == 4
    assert run(f, wire, 900.0, boxed)
    assert first[0] == lead.entry, f"the old leader boxes first, its next car does not release the others: {first}"
    assert run(f, wire, 300.0, lambda: all(c.next.mode == "stand" for c in f.cars)), \
        "every next car waits in its box after lap 1"


def t_stop_closes_the_next_lobby_s_cars_too():
    wire, f = _overlap()
    f.open_next(1)
    run(f, wire, 5.0)
    f.stop()
    sent = {k: wire.count(f"c{k}s1") for k in range(3)}
    run(f, wire, 5.0)
    assert {k: wire.count(f"c{k}s1") for k in range(3)} == sent, "no next car sends after stop"
    assert all(c.next is None for c in f.cars)


def t_a_second_next_lobby_waits_for_the_first_change():
    wire, f = _overlap(stints=3)
    f.open_next(1)
    try:
        f.open_next(2)
    except drive.DriveError:
        return
    raise AssertionError("open_next refuses while next cars still wait")


def t_each_lobby_ranks_its_own_cars():
    wire, f = _overlap(cars=3, positions=True)
    f.open_next(1)
    f.box([max(f.cars, key=lambda c: c.odo).entry])       # only the leader's team changes yet
    f.allow_change()
    assert run(f, wire, 900.0, lambda: sum(c.active == 1 for c in f.cars) == 1)
    changed = next(c for c in f.cars if c.active == 1)
    run(f, wire, 1.0)
    assert wire.last(f"c{f.cars.index(changed)}s1")["position"] == 1, "the only car in the new lobby leads it"
    old = sorted(wire.last(f"c{f.cars.index(c)}s0")["position"] for c in f.cars if c.active == 0
                 and c.mode not in ("dropped", "off"))
    assert old == list(range(1, len(old) + 1)), f"the old lobby ranks its own cars: {old}"


def t_a_keep_restart_releases_each_car_by_its_given_gap():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 5.0)
    f.box([TEAMS[2], TEAMS[0], TEAMS[1]])
    assert run(f, wire, 80.0, lambda: all(c.mode == "stand" for c in f.cars))
    f.release({TEAMS[0]: 0.0, TEAMS[2]: 9.0})
    assert run(f, wire, 60.0, lambda: all(c.mode == "drive" for c in f.cars))
    left = {c.entry: c.left_at for c in f.cars}
    assert abs(left[TEAMS[1]] - left[TEAMS[0]] - 9.0) <= drive.TICK_S + 1e-9, \
        f"a car without a gap leaves with the last: {left}"
    assert abs(left[TEAMS[2]] - left[TEAMS[0]] - 9.0) <= drive.TICK_S + 1e-9, \
        f"each car leaves its gap after the first, whatever the box order: {left}"
    try:
        f.release({"Nobody #0": 1.0})
    except drive.DriveError as exc:
        assert "Nobody #0" in str(exc)
    else:
        raise AssertionError("a gap for a car not on the grid must be refused")


def t_release_right_when_a_car_stops_or_before_it_stops_does_not_crash():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 5.0)
    f.box()
    assert run(f, wire, 80.0, lambda: f.cars[0].mode == "stand"), "the first car stops in its box"
    assert f.cars[0].pit["stood"] is None, "its stop time is set one tick later"
    assert any(c.mode == "pit_in" for c in f.cars) or any(c.mode == "drive" for c in f.cars), \
        "the others are still on their way"
    f.release()
    assert all("delay" in c.pit for c in f.cars if c.pit), "every held car got a release delay"
    assert run(f, wire, 90.0, lambda: all(c.mode == "drive" and c.left_at is not None for c in f.cars)), \
        f"every car stops and leaves again: {f.snapshot()}"


def t_a_step_posts_outside_the_runners_lock():
    held = []
    runner = None

    def send(code, body):
        free = runner.lock.acquire(blocking=False)
        held.append(not free)
        if free:
            runner.lock.release()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), send, seed=7)
    f.add(TEAMS[0], ["a"])
    f.set_code(TEAMS[0], 0, "c")
    f.start()
    t = [0.0]

    def sleep(s):
        t[0] += drive.TICK_S
        if t[0] > 1.0:
            runner.halt.set()
    runner = drive.Runner(f, clock=lambda: t[0], sleep=sleep)
    runner.loop()
    assert held and not any(held), "a slow relay must not block an instruction waiting for the lock"
    assert drive.Client("http://127.0.0.1:5").ingest_timeout <= 3.0, "one stuck post is bounded"


def t_nobody_drives_in_two_lobbies_at_once():
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), Wire(), seed=7)
    f.add(TEAMS[0], ["Same", "Same"])
    f.start()
    try:
        f.open_next(1)
    except drive.DriveError as exc:
        assert "two lobbies" in str(exc)
    else:
        raise AssertionError("a driver still racing cannot start the next lobby")


def t_a_drop_goes_silent_and_its_team_rejoins_from_the_next_lobbys_box():
    wire, f = _overlap(cars=2)
    f.drop(TEAMS[0])
    n = wire.count("c0s0")
    run(f, wire, 5.0)
    assert wire.count("c0s0") == n, "a dropped driver sends nothing"
    assert f.car(TEAMS[1]).mode == "drive", "the others drive on"
    for refused, needle in ((lambda: f.rejoin(TEAMS[0]), "did not start"),
                            (lambda: f.open_next(1, [TEAMS[1]]), "not dropped")):
        try:
            refused()
        except drive.DriveError as exc:
            assert needle in str(exc), exc
        else:
            raise AssertionError(f"refused: {needle}")
    f.open_next(1, [TEAMS[0]])
    twin = f.car(TEAMS[0]).next
    assert run(f, wire, 120.0, lambda: twin.mode == "stand")
    f.box()
    f.allow_change()
    assert run(f, wire, 300.0, lambda: f.car(TEAMS[1]).active == 1 and f.car(TEAMS[1]).mode == "drive")
    run(f, wire, 20.0)
    assert twin.mode == "stand" and f.stint == 0, "the DC team waits for its rejoin, the change is not complete"
    f.rejoin(TEAMS[0], seconds=10.0)
    asked = wire.now
    assert run(f, wire, 30.0, lambda: twin.mode != "stand")
    assert abs(wire.now - asked - 10.0) < 0.5, f"it leaves 10 s after the call, not {wire.now - asked:.1f} s"
    assert f.car(TEAMS[0]) is twin and f.car(TEAMS[0]).driver == "D0S1" and f.stint == 1


def t_a_next_car_leaving_early_drives_on_and_its_old_car_stops_once_it_stood():
    wire, f = _overlap(cars=2)
    try:
        f.leave_early(TEAMS[0])
    except drive.DriveError as exc:
        assert "no next car waiting" in str(exc)
    else:
        raise AssertionError("only a next car waiting in its box leaves early")
    f.open_next(1)
    try:
        f.leave_early(TEAMS[0])
    except drive.DriveError:
        pass  # expected
    else:
        raise AssertionError("a next car still on its lap 1 has no box to leave")
    assert run(f, wire, 600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    old = f.car(TEAMS[0])
    f.leave_early(TEAMS[0])
    assert run(f, wire, 120.0, lambda: old.next.mode == "drive"), "it leaves without the go signal"
    assert old.mode == "drive" and f.cars[1].next.mode == "stand", "the old car races on, the other team waits"
    lap = old.next.lap
    assert run(f, wire, 300.0, lambda: old.next.lap > lap), "the early car laps on in its lobby"
    n = wire.count("c0s0")
    f.box()
    assert run(f, wire, 300.0, lambda: f.car(TEAMS[0]) is not old and old.mode == "off"), \
        "the old car stops once it stood in its box"
    assert f.car(TEAMS[0]).active == 1 and f.car(TEAMS[0]).mode == "drive"
    assert wire.count("c0s0") > n
    n = wire.count("c0s0")
    run(f, wire, 5.0)
    assert wire.count("c0s0") == n, "the old sender stops"

def t_a_muted_sender_goes_silent_while_its_car_drives_on_and_the_next_driver_sends():
    wire, f = _overlap(cars=2)
    f.mute(TEAMS[0])
    n, lap = wire.count("c0s0"), f.car(TEAMS[0]).lap
    assert run(f, wire, 300.0, lambda: f.car(TEAMS[0]).lap > lap + 1), "the muted car laps on"
    assert wire.count("c0s0") == n, "a muted sender sends nothing"
    assert f.snapshot()[0]["sending"] is False and f.snapshot()[0]["mode"] == "drive", f.snapshot()[0]
    try:
        f.mute(TEAMS[0])
    except drive.DriveError as exc:
        assert "not sending" in str(exc)
    else:
        raise AssertionError("a muted sender cannot stop twice")
    f.open_next(1)
    assert run(f, wire, 600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    f.box()
    f.allow_change()
    assert run(f, wire, 300.0, lambda: all(c.next is None and c.active == 1 for c in f.cars)), \
        "the muted car boxes and its next driver takes over like any other"
    run(f, wire, 5.0)
    assert wire.last("c0s1")["speed_kmh"] > 0 and f.snapshot()[0]["sending"], "the next driver's sender sends"


def t_the_relays_race_engine_hands_a_silent_car_to_its_next_driver():
    wire, f = _overlap(cars=3)
    race = race_distance.Race(f.line.trace, formation=False, multi_lobby=True)
    race.set_roster(TEAMS[:3])
    fed = {}

    def go(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S)
            for k, entry in enumerate(TEAMS[:3]):
                for st in range(2):
                    code = f"c{k}s{st}"
                    for smp in wire.samples.get(code, [])[fed.get(code, 0):]:
                        race.update(entry, code, f"D{k}S{st}", smp)
                    fed[code] = wire.count(code)
            if until is not None and until():
                return True
        return until is None
    go(30.0)
    f.mute(TEAMS[1])
    go(20.0)
    row = {r["entry"]: r for r in race.standings(wire.now)["entries"]}[TEAMS[1]]
    assert row["status"] == "no_data", f"the muted car reads no data: {row}"
    f.open_next(1)
    assert go(600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    f.box()
    f.allow_change()
    assert go(300.0, lambda: all(c.next is None and c.active == 1 for c in f.cars))
    go(10.0)
    row = {r["entry"]: r for r in race.standings(wire.now)["entries"]}[TEAMS[1]]
    rows = race.standings(wire.now)["entries"]
    assert all(r["driver"].endswith("S1") for r in rows if r["entry"] != TEAMS[1]), rows
    assert row["status"] == "racing" and row["driver"] == "D1S1", \
        f"the next driver takes the silent car's team over and counts: {row}"


def t_a_car_muted_on_the_grid_reads_no_sender_until_unmute_ranks_it_by_distance():
    wire = Wire()
    f = field(wire, cars=3, stints=1)
    race = race_distance.Race(f.line.trace, formation=False)
    race.set_roster(TEAMS[:3])
    fed = {}

    def go(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S)
            for k, entry in enumerate(TEAMS[:3]):
                code = f"c{k}s0"
                for smp in wire.samples.get(code, [])[fed.get(code, 0):]:
                    race.update(entry, code, f"D{k}S0", smp)
                fed[code] = wire.count(code)
            if until is not None and until():
                return True
        return until is None
    f.mute(TEAMS[0])
    f.start()
    assert go(300.0, lambda: f.car(TEAMS[0]).lap >= 2)
    rows = race.standings(wire.now)["entries"]
    assert wire.count("c0s0") == 0 and rows[-1]["entry"] == TEAMS[0] and rows[-1]["status"] == "no_sender", \
        f"a car whose sender never started stands last with no sender: {rows}"
    f.unmute(TEAMS[0])
    go(5.0)
    rows = race.standings(wire.now)["entries"]
    row = next(r for r in rows if r["entry"] == TEAMS[0])
    assert row["status"] == "racing" and rows[-1]["entry"] != TEAMS[0], \
        f"its first data ranks it by distance: {rows}"
    try:
        f.unmute(TEAMS[0])
    except drive.DriveError as exc:
        assert "no quiet car" in str(exc)
    else:
        raise AssertionError("only a muted car is unmuted")


def t_a_rejoin_with_no_time_left_still_stands_long_enough_for_the_relay_to_see_its_box_exit():
    wire = Wire()
    f = field(wire, cars=3, stints=2)
    race = race_distance.Race(f.line.trace, formation=False)
    race.set_roster(TEAMS[:3])
    fed = {}

    def go(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S)
            for k, entry in enumerate(TEAMS[:3]):
                for s in range(2):
                    code = f"c{k}s{s}"
                    for smp in wire.samples.get(code, [])[fed.get(code, 0):]:
                        race.update(entry, code, f"D{k}S{s}", smp)
                    fed[code] = wire.count(code)
            if until is not None and until():
                return True
        return until is None
    f.start()
    assert go(300.0, lambda: f.car(TEAMS[0]).lap >= 2)
    f.drop(TEAMS[0])
    f.open_next(1, [TEAMS[0]])
    twin = f.car(TEAMS[0]).next
    f.rejoin(TEAMS[0], seconds=0.0)
    assert go(120.0, lambda: twin.mode == "drive" and f.car(TEAMS[0]) is twin)
    go(2.0)
    assert TEAMS[0] in race.change_go(wire.now)["out"], \
        "a rejoin whose GO already ran out still stands in its box before it leaves"


def t_a_rejoin_stand_counts_from_its_first_posted_batch_so_a_catch_up_cannot_hide_it():
    wire = Wire()
    f = field(wire, cars=2, stints=2)
    f.start()
    assert run(f, wire, 300.0, lambda: f.car(TEAMS[0]).lap >= 2)
    f.drop(TEAMS[0])
    f.open_next(1, [TEAMS[0]])
    twin = f.car(TEAMS[0]).next
    f.rejoin(TEAMS[0], seconds=0.0)
    assert run(f, wire, 120.0, lambda: twin.mode == "pit_in")
    while twin.mode == "pit_in":         # a stalled runner catches up and posts only the last step
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S, post=False)
    steps = int(drive.MAX_CATCH_UP_S / drive.TICK_S)
    for k in range(steps, 0, -1):
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S, post=k == 1)
    posted = wire.now
    assert twin.mode == "stand", "a stand no batch carried has not been seen: the car still stands"
    assert run(f, wire, 30.0, lambda: twin.mode != "stand")
    assert wire.now - posted >= drive.REJOIN_STAND_S - drive.TICK_S, \
        f"it leaves {wire.now - posted:.1f} s after its first posted stand, not before {drive.REJOIN_STAND_S} s"


def t_stop_ends_the_senders():
    wire = Wire()
    f = field(wire, cars=2)
    f.start()
    run(f, wire, 3.0)
    f.stop([TEAMS[0]])
    n0, n1 = wire.count("c0s0"), wire.count("c1s0")
    run(f, wire, 3.0)
    assert wire.count("c0s0") == n0 and wire.count("c1s0") > n1, "only the stopped car goes quiet"
    f.stop()
    assert all(row["mode"] == "off" for row in f.snapshot()), f.snapshot()


def t_the_relays_race_engine_reads_the_field_as_a_race():
    wire = Wire()
    f = field(wire, cars=4, stints=1)
    race = race_distance.Race(f.line.trace, formation=False)
    race.set_roster(TEAMS)
    f.start()
    fed = {}
    box_seen = False
    f.pit(TEAMS[3], seconds=6.0)
    for _ in range(int(150 / drive.TICK_S)):
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S)
        for k, entry in enumerate(TEAMS):
            code = f"c{k}s0"
            for s in wire.samples.get(code, [])[fed.get(code, 0):]:
                race.update(entry, code, f"D{k}S0", s)
            fed[code] = wire.count(code)
        rows = {r["entry"]: r for r in race.standings(wire.now)["entries"]}
        box_seen = box_seen or rows[TEAMS[3]].get("status") == "box"
    out = race.standings(wire.now)
    rows = out["entries"]
    assert out["state"] == "racing", out["state"]
    assert [r["entry"] for r in rows][:3] == TEAMS[:3], \
        f"the grid order holds for cars of falling pace: {[r['entry'] for r in rows]}"
    assert rows[0]["laps"] >= 5, f"the leader completes laps: {rows[0]['laps']}"
    assert box_seen, "the engine saw the pit stop as a car in the box"
    assert rows[-1]["entry"] == TEAMS[3] and rows[-1]["pit_stops"] == 1, \
        f"the stop costs the car its place and counts once: {rows[-1]}"


def t_a_pit_lane_step_in_a_catch_up_step_is_still_sent():
    for skipped in (1, 2):
        wire = Wire()
        f = field(wire, cars=3, stints=1)
        f.start()
        for entry in TEAMS[:3]:
            f.pit(entry, seconds=4.0)
        for n in range(int(90 / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S, post=n % (skipped + 1) == 0)
        for k in range(3):
            loads = {s["pid"] // drive.PACKETS_PER_TICK for s in wire.samples[f"c{k}s0"] if s["loading"]}
            assert len(loads) >= 2, f"car {k}: GT7's steps into the lane and out of the box: {loads}"


def _stops_and_changes(box):
    wire = Wire()
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7, box=box)
    for k, entry in enumerate(TEAMS[:2]):
        f.add(entry, [f"D{k}S{s}" for s in range(2)])
        for s in range(2):
            f.set_code(entry, s, f"c{k}s{s}")
    race = race_distance.Race(f.line.trace, formation=False, multi_lobby=True)
    race.set_roster(TEAMS[:2])
    fed, shown = {}, {}

    def rows():
        return {r["entry"]: r for r in race.standings(wire.now)["entries"]}

    def go(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S)
            for k, entry in enumerate(TEAMS[:2]):
                for st in range(2):
                    code = f"c{k}s{st}"
                    for smp in wire.samples.get(code, [])[fed.get(code, 0):]:
                        race.update(entry, code, f"D{k}S{st}", smp)
                    fed[code] = wire.count(code)
                laps = rows()[entry]["laps"]
                assert laps >= shown.get(entry, 0), f"{box}: {entry} loses a lap: {shown[entry]} to {laps}"
                shown[entry] = laps
            if until is not None and until():
                return True
        return until is None
    f.start()
    assert go(200.0, lambda: f.cars[0].lap >= 2)
    f.pit(TEAMS[0], seconds=1.8)
    go(60.0)
    assert [r["pit_stops"] for r in (rows()[TEAMS[0]], rows()[TEAMS[1]])] == [1, 0], (box, rows())
    f.open_next(1)
    assert go(600.0, lambda: all(c.next.mode == "stand" for c in f.cars))
    f.box()
    f.allow_change()
    assert go(300.0, lambda: all(c.next is None and c.active == 1 for c in f.cars))
    go(60.0)
    got = [(r["driver"], r["pit_stops"], r["lobby"], r["status"]) for r in (rows()[e] for e in TEAMS[:2])]
    assert got == [("D0S1", 2, 2, "racing"), ("D1S1", 1, 2, "racing")], (box, got)
    assert race.take_session_doubts() == [], f"{box}: no stop looks like a new session"


def t_the_relays_race_engine_counts_stops_and_changes_on_either_side_of_the_line():
    for box in drive.BOXES:
        _stops_and_changes(box)


def t_scenario_checks_read_only_fields_a_race_row_has():
    import re
    import tomllib
    wire = Wire()
    f = field(wire, cars=1, stints=1)
    race = race_distance.Race(f.line.trace, formation=False)
    race.set_roster(TEAMS[:1])
    f.start()
    for _ in range(int(5 / drive.TICK_S)):
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S)
    for s in wire.samples.get("c0s0", []):
        race.update(TEAMS[0], "c0s0", "D0S0", s)
    known = set(race.standings(wire.now)["entries"][0]) | {"brand", "brand_name"}   # driver_race.with_brands
    reads = re.compile(r"row\(race\.entries, *'entry', *'[^']+'\)\.(\w+)")
    folder = os.path.join(SIM, "scenarios")
    unknown = set()
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), "rb") as fh:
            steps = tomllib.load(fh).get("step", [])
        unknown |= {(name, m) for st in steps for e in st.get("expect", []) + st.get("soft", [])
                    for m in reads.findall(e) if m not in known}
    assert unknown == set(), f"/drivers/race rows have no such field, the check could never pass: {sorted(unknown)}"


def t_the_runner_steps_on_its_clock_and_stops():
    wire = Wire()
    f = field(wire, cars=1)
    f.start()
    ticks = []

    def sleep(s):
        ticks.append(s)
        clock.t += drive.TICK_S
        if len(ticks) == 5:
            runner.halt.set()

    class clock:  # noqa: N801  a callable namespace
        t = 50.0

    runner = drive.Runner(f, clock=lambda: clock.t, sleep=sleep)
    runner.loop()
    assert len(ticks) == 5 and wire.count("c0s0") == 5 * drive.PACKETS_PER_TICK, \
        "one batch per car and tick until halted"
    runner.close()


def slow_runner(f, tick_cost, loops):
    """A runner whose every tick costs `tick_cost` wall seconds; halts after `loops`."""
    clock = [50.0]
    done = []

    def sleep(s):
        clock[0] += tick_cost
        done.append(s)
        if len(done) == loops:
            runner.halt.set()
    runner = drive.Runner(f, clock=lambda: clock[0], sleep=sleep)
    return runner


def t_a_slow_tick_catches_up_the_wall_clock():
    loops = 30
    f = field(Wire(), cars=1)
    f.start()
    slow_runner(f, 1.0, loops).loop()
    ref = field(Wire(), cars=1)
    ref.start()
    simulated = drive.TICK_S + (loops - 1) * 1.0
    for i in range(round(simulated / drive.TICK_S)):
        ref.step(i * drive.TICK_S, drive.TICK_S)
    got, want = f.cars[0].odo, ref.cars[0].odo
    assert abs(got - want) < 0.03 * want, f"the field keeps wall time: {got:.0f} m against {want:.0f} m"


def t_a_catch_up_posts_only_the_newest_batch_per_sender():
    loops = 10
    wire = Wire()
    f = field(wire, cars=2)
    f.start()
    slow_runner(f, 1.0, loops).loop()
    for code in ("c0s0", "c1s0"):
        assert wire.count(code) == loops * drive.PACKETS_PER_TICK, \
            f"{code}: one batch per loop, not one per catch-up step ({wire.count(code)} samples)"
        pids = [s["pid"] for s in wire.samples[code]]
        assert pids == list(range(pids[0], pids[0] + len(pids))), f"{code}: a catch-up skips no packet id: {pids}"


def t_a_long_stall_catches_up_only_a_bounded_time():
    f = field(Wire(), cars=1)
    f.start()
    steps = []
    step = f.step

    def counted(now, dt, flush=True, post=True):
        steps.append(dt)
        step(now, dt, flush, post)
    f.step = counted
    slow_runner(f, 3600.0, 2).loop()
    bound = getattr(drive, "MAX_CATCH_UP_S", 0.0)
    assert sum(steps) <= drive.TICK_S + bound + 1e-6, \
        f"a stall replays at most MAX_CATCH_UP_S, not {sum(steps):.0f} s"
    assert sum(steps) >= drive.TICK_S + bound - 1e-6, f"a stall still replays the bound, not {sum(steps):.1f} s"
    assert max(steps) <= drive.TICK_S + 1e-9, f"every step stays a tick, not {max(steps)} s"


def t_a_step_that_raises_ends_the_runner_with_its_reason():
    f = field(Wire(), cars=1)
    f.step = lambda now, dt, flush=True, post=True: 1 / 0
    runner = drive.Runner(f, clock=lambda: 1.0, sleep=lambda s: None)
    runner.loop()
    assert runner.error.startswith("ZeroDivisionError"), f"the loop ends and says why: {runner.error!r}"


def t_the_runner_ends_at_its_deadline():
    wire = Wire()
    f = field(wire, cars=1)
    t = [10.0]

    def sleep(s):
        t[0] += drive.TICK_S
    drive.Runner(f, clock=lambda: t[0], sleep=sleep).loop(until=11.0)
    assert 10.9 < t[0] < 11.3, f"the loop ends at its deadline, not at {t[0]}"


def t_the_client_talks_to_loopback_unless_told_otherwise():
    for bad in ("http://192.0.2.7:8088", "https://127.0.0.1:1", "127.0.0.1:1"):
        try:
            drive.Client(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} must be refused")
    assert drive.Client("http://192.0.2.7:8088", loopback_only=False).host == "192.0.2.7"
    assert drive.Client("http://127.0.0.1:5").port == 5


def t_the_host_ends_the_session_and_every_car_grids_up_for_a_new_one():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 70.0)
    assert all(c.lap >= 1 for c in f.cars)
    order = [TEAMS[1], TEAMS[0], TEAMS[2]]
    f.end_session(order)
    run(f, wire, 2.0)
    assert all(c.mode == "grid" for c in f.cars), "every car stands on the new session's grid at once"
    s = wire.last("c0s0")
    assert s["lap"] == 0 and s["speed_kmh"] == 0 and lateral(f, s) < race_distance.BOX_LATERAL_M, \
        f"lap 0, on the grid, the same driver: {s}"
    assert wire.count("c0s1") == 0, "the next stint's driver stays out of it"
    spot = {c.entry: c.odo for c in f.cars}
    assert spot[TEAMS[1]] > spot[TEAMS[0]] > spot[TEAMS[2]], f"the grid is the order asked for: {spot}"
    f.start()
    assert run(f, wire, 120.0, lambda: all(c.mode == "stand" for c in f.cars)), "each boxes after its lap 1"
    run(f, wire, 10.0)
    assert all(c.mode == "stand" for c in f.cars), "the field waits for its release"
    f.release({TEAMS[1]: 0.0, TEAMS[0]: 1.0, TEAMS[2]: 2.0})
    assert run(f, wire, 60.0, lambda: all(c.mode == "drive" for c in f.cars)), "every car left the box"


def t_a_lobby_crash_silences_every_sender_at_once():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    run(f, wire, 10.0)
    f.stop([TEAMS[2]])
    f.crash()
    counts = {c: wire.count(c) for c in ("c0s0", "c1s0", "c2s0")}
    run(f, wire, 5.0)
    assert {c: wire.count(c) for c in counts} == counts, "no car sends after the lobby crashed"
    assert [r["mode"] for r in f.snapshot()] == ["dropped", "dropped", "off"], \
        f"the crash drops every running car, a stopped one stays off: {f.snapshot()}"


def _crashed(wire, cars=3, seconds=70.0):
    f = field(wire, cars=cars)
    f.start()
    run(f, wire, seconds)
    f.crash()
    run(f, wire, 5.0)
    return f


def t_the_restart_lobby_lines_up_on_the_hosts_grid_and_boxes_after_lap_1():
    wire = Wire()
    f = _crashed(wire)
    order = [TEAMS[1], TEAMS[0], TEAMS[2]]
    f.restart_lobby(1, order)
    run(f, wire, 2.0)
    assert all(c.mode == "grid" for c in f.cars), "the cars wait on the grid for the host's start"
    s = wire.last("c0s1")
    assert s["lap"] == 0 and s["speed_kmh"] == 0 and lateral(f, s) < race_distance.BOX_LATERAL_M, \
        f"a new session with the stint's driver, on the grid: {s}"
    spot = {c.entry: c.odo for c in f.cars}
    assert spot[TEAMS[1]] > spot[TEAMS[0]] > spot[TEAMS[2]], f"the grid is the host's order: {spot}"
    f.start()
    turned = {}

    def watch():
        for c in f.cars:
            if c.mode == "pit_in" and c.entry not in turned:
                turned[c.entry] = c.lap
        return all(c.mode == "stand" for c in f.cars)
    assert run(f, wire, 120.0, watch), "every car stands in the box after its lap 1"
    assert turned == {e: 1 for e in order}, f"each car turns into the pit lane at the end of lap 1: {turned}"
    assert f.boxed == 3, f"the field counts the cars that stood in the box: {f.boxed}"
    run(f, wire, 10.0)
    assert all(c.mode == "stand" for c in f.cars), "the field waits for Race Control's release"
    f.release({TEAMS[1]: 0.0, TEAMS[0]: 2.0, TEAMS[2]: 4.0})
    assert run(f, wire, 60.0, lambda: all(c.mode == "drive" for c in f.cars)), "every car left the box"
    left = sorted(f.cars, key=lambda c: c.left_at)
    assert [c.entry for c in left] == order, "the cars leave one by one in the release order"


def t_the_restart_lobby_refuses_a_car_that_is_not_waiting_for_it():
    wire = Wire()
    f = field(wire, cars=2)
    f.start()
    run(f, wire, 5.0)
    try:
        f.restart_lobby(0, TEAMS[:2])
    except drive.DriveError as exc:
        assert "lobby crash" in str(exc), exc
    else:
        raise AssertionError("a running car cannot join a restart lobby")
    f.crash()
    try:
        f.restart_lobby(0, [TEAMS[0], "Nobody #0"])
    except drive.DriveError as exc:
        assert "Nobody #0" in str(exc), exc
    else:
        raise AssertionError("an unknown entry is refused")


def t_the_box_counter_counts_each_car_of_a_box_call_once():
    wire = Wire()
    f = field(wire, cars=3)
    f.start()
    assert f.boxed == 0
    f.box()
    assert run(f, wire, 80.0, lambda: all(c.mode == "stand" for c in f.cars)), "every car stands in the box"
    run(f, wire, 5.0)
    assert f.boxed == 3, f.boxed
    f.release()
    run(f, wire, 30.0)
    f.box()
    assert f.boxed == 0, "a new box call counts from zero"
    f.open_next(1)
    assert run(f, wire, 120.0, lambda: f.boxed == 3), "the old cars box once more"
    assert run(f, wire, 90.0, lambda: all(c.driver.endswith("S1") for c in f.cars)), "every next car took over"
    assert f.boxed == 3, f"a next lobby's car in its own box is no old car boxing: {f.boxed}"


def t_the_relays_race_engine_restarts_the_field_from_the_restart_lobbys_box_after_lap_1():
    wire = Wire()
    f = field(wire, cars=3)
    race = race_distance.Race(f.line.trace, formation=False)
    race.set_roster(TEAMS[:3])
    fed = {}

    def feed():
        for k, entry in enumerate(TEAMS[:3]):
            for st in range(2):
                code = f"c{k}s{st}"
                for smp in wire.samples.get(code, [])[fed.get(code, 0):]:
                    race.update(entry, code, f"D{k}S{st}", smp)
                fed[code] = wire.count(code)

    def go(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            wire.now += drive.TICK_S
            f.step(wire.now, drive.TICK_S)
            feed()
            if until is not None and until():
                return True
        return until is None
    f.start()
    go(70.0)
    before = [r["entry"] for r in race.standings(wire.now)["entries"]]
    f.crash()
    go(8.0)
    race.red_flag(wire.now, "keep")
    frozen = {r["entry"]: r["distance_m"] for r in race.standings(wire.now)["entries"]}
    f.restart_lobby(0, before)
    go(3.0)
    f.start()
    assert go(120.0, lambda: all(c.mode == "stand" for c in f.cars)), "every car boxed after lap 1"
    go(10.0)
    rows = race.standings(wire.now)["entries"]
    assert all(r["status"] != "racing" for r in rows), f"lap 1 of the restart lobby does not count: {rows}"
    race.release(wire.now)
    f.release({e: 2.0 * i for i, e in enumerate(before)})
    assert go(60.0, lambda: all(r["status"] == "racing" for r in race.standings(wire.now)["entries"])), \
        f"each car counts again from its box exit: {race.standings(wire.now)['entries']}"
    out = race.standings(wire.now)
    assert out["red_flag"] is None and [r["entry"] for r in out["entries"]] == before, \
        f"the race goes on in the order of before the crash: {out['entries']}"
    on = {r["entry"]: r["distance_m"] - frozen[r["entry"]] for r in out["entries"]}
    assert all(0 <= d < 300 for d in on.values()), \
        f"each car goes on from its frozen distance at its box exit, lap 1 adds nothing: {on}"


# -- a start line past the finish line, and GT7's own chequered flag ------------------
START_M = 300.0


def offset_field(wire, cars=4, start_m=START_M):
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), wire, seed=7, start_line_m=start_m)
    for k, entry in enumerate(drive.roster(cars)):
        f.add(entry, [f"D{k}S0", f"D{k}S1"])
        for s in range(2):
            f.set_code(entry, s, f"c{k}s{s}")
    return f


def t_a_start_line_past_the_finish_holds_the_grid_and_steps_the_counter_onto_lap_1():
    wire = Wire()
    f = offset_field(wire)
    car = f.cars[0]
    assert [c.odo for c in f.cars] == [START_M - 15.0 - 16.0 * k for k in range(4)], "the grid stands behind the start line"
    f.start()
    assert run(f, wire, 20.0, lambda: car.lap == 1), "the counter steps onto lap 1"
    assert START_M <= car.odo < START_M + 15, f"at the start line, {START_M:.0f} m past the finish: {car.odo:.0f}"
    assert car.sender.last_ms == -1
    assert run(f, wire, 60.0, lambda: car.lap == 2), "lap 2 begins"
    assert LENGTH <= car.odo < LENGTH + 15, f"at the finish line: {car.odo:.0f}"
    assert run(f, wire, 60.0, lambda: car.lap == 3) and 2 * LENGTH <= car.odo < 2 * LENGTH + 15, car.odo
    f.open_next(1)
    twin = car.next
    assert twin.lap == 0 and twin.odo < START_M, "the next lobby's car starts behind the start line too"
    assert run(f, wire, 20.0, lambda: twin.lap == 1) and START_M <= twin.odo < START_M + 15, twin.odo
    f.stop()
    for restart in (False, True):
        for c in f.cars:
            c.mode = "drive"
        if restart:
            f._restart_grid(f.cars)
        else:
            f.race_session()
        assert all(c.lap == 0 and (c.odo - START_M) % LENGTH > LENGTH - 80 for c in f.cars), \
            f"every new session's grid stands behind the start line: {[c.odo for c in f.cars]}"


def t_a_start_line_lies_on_the_finish_line_or_clear_of_the_grid_and_the_pit_entry():
    trace = drive.trace(drive.synthetic_path(LENGTH))
    assert drive.Field(trace, Wire()).start_m == 0.0, "without the option both lines are one"
    for box, ok, bad in (("before", (240, 760), (-1, 100, 239, 775, True, "300", float("nan"))),
                         ("after", (240, 1020), (239, 1035, LENGTH))):
        for metres in ok:
            assert drive.Field(trace, Wire(), box=box, start_line_m=metres).start_m == metres
        for metres in bad:
            try:
                drive.Field(trace, Wire(), box=box, start_line_m=metres)
            except ValueError as exc:
                assert "start line" in str(exc), exc
            else:
                raise AssertionError(f"a start line {metres!r} m past the finish (box {box}) must be refused")


def _flagged_race(start_m):
    wire = Wire()
    f = offset_field(wire, start_m=start_m)
    f.start(laps=3)
    lead = f.cars[0]
    assert run(f, wire, 600.0, lambda: lead.flagged), "the first car to complete the laps takes the flag"
    assert lead.lap == 4 and f.chequered and 3 * LENGTH <= lead.odo < 3 * LENGTH + 15, \
        f"at the finish line of lap 3 (start line {start_m:.0f}): lap {lead.lap}, {lead.odo:.0f} m"
    assert run(f, wire, 120.0, lambda: all(c.mode == "off" for c in f.cars)), "each other car at its next crossing"
    assert [c.lap for c in f.cars] == [4] * 4 and f._finish_order[0] is lead, [c.lap for c in f.cars]
    assert all(c.odo < 3 * LENGTH + 239 for c in f.cars), \
        f"a flagged car stops sending before the start line: {[round(c.odo) for c in f.cars]}"


def t_gt7_flags_a_race_of_n_laps_itself_at_the_finish_line():
    for start_m in (0.0, START_M):
        _flagged_race(start_m)
    f = offset_field(Wire(), start_m=0.0)
    f.start()
    assert run(f, Wire(), 150.0) and not f.chequered, "without a lap count the field waits for `chequer`"


def _relay_race(start_m, laps=4, cars=6):
    """The relay's standings of a `laps` lap race the field flags itself."""
    wire = Wire()
    f = offset_field(wire, cars=cars, start_m=start_m)
    teams = drive.roster(cars)
    race = race_distance.Race(f.line.trace, formation=False, lap_count=laps)
    race.set_roster(teams)
    f.start(laps=laps)
    fed, firsts = {}, {}
    for _ in range(int(200 / drive.TICK_S)):
        wire.now += drive.TICK_S
        f.step(wire.now, drive.TICK_S)
        for k, entry in enumerate(teams):
            code = f"c{k}s0"
            for s in wire.samples.get(code, [])[fed.get(code, 0):]:
                race.update(entry, code, f"D{k}S0", s)
            fed[code] = wire.count(code)
        for r in race.standings(wire.now)["entries"]:
            if r["laps"] >= 1:
                firsts.setdefault(r["entry"], f.car(r["entry"]).odo)
    return race.standings(wire.now), f, firsts


def t_the_relays_race_engine_counts_and_finishes_a_race_whose_start_line_lies_past_the_finish():
    plain, plain_field, _ = _relay_race(0.0)
    out, f, firsts = _relay_race(START_M)
    for standings, field_ in ((plain, plain_field), (out, f)):
        rows = standings["entries"]
        assert standings["state"] == "finished", f"every car's last lap counts: {standings['state']}"
        assert [r["laps"] for r in rows] == [4] * 6 and all(r["finished"] for r in rows), rows
        assert rows[0]["entry"] == field_._finish_order[0].entry and rows[0]["gap_s"] == 0, rows[0]
        assert sorted(r["entry"] for r in rows) == sorted(c.entry for c in field_._finish_order)
    assert all(LENGTH <= odo < LENGTH + 40 for odo in firsts.values()) and len(firsts) == 6, \
        f"the relay counts each car's lap 1 at the finish line, not at the start line: {firsts}"


# -- GT7 loads a race: the counter before the line ------------------------------------
def t_gt7_loads_a_race_with_the_counter_on_minus_1_and_the_roll_to_the_line_burns_fuel():
    wire = Wire()
    f = field(wire, cars=1, stints=1)
    car = f.cars[0]
    f.load(TEAMS[0], 8, 5.0)
    assert car.odo == -15.0 - 16.0 * 7, "grid slot 8"
    run(f, wire, 4.0)
    assert {s["lap"] for s in wire.samples["c0s0"]} == {-1}, "while GT7 loads the race the counter reads -1"
    try:
        f.start()
    except drive.DriveError as exc:
        assert "still loads" in str(exc)
    else:
        raise AssertionError("no car leaves the grid while GT7 loads the race")
    run(f, wire, 2.0)
    assert wire.last("c0s0")["lap"] == 0 and wire.last("c0s0")["speed_kmh"] == 0, "then 0 on the grid"
    full = wire.last("c0s0")["fuel"]
    f.start()
    assert run(f, wire, 30.0, lambda: wire.last("c0s0")["lap"] == 1), "the line starts lap 1"
    rolled = [s for s in wire.samples["c0s0"] if s["lap"] == 0][-1]
    assert rolled["speed_kmh"] > 0 and 0.3 < full - rolled["fuel"] < 0.4, \
        f"127 m at {drive.ROLL_FUEL_LPM} l/m: {full - rolled['fuel']:.3f}"
    for bad, why in (((TEAMS[0], 8, 5.0), "no grid"), (("nobody", 1, 0), "no car")):
        try:
            f.load(*bad)
        except drive.DriveError as exc:
            assert why in str(exc), exc
        else:
            raise AssertionError(f"load{bad} must be refused")
    g = field(Wire(), cars=1)
    for slot, seconds in ((0, 1), (16, 1), (1, -1), (1, 61), (1.0, 1), (1, "5")):
        try:
            g.load(TEAMS[0], slot, seconds)
        except drive.DriveError:
            continue
        raise AssertionError(f"load(slot {slot!r}, {seconds!r} s) must be refused")


def t_the_dashboard_engine_counts_no_lap_for_the_roll_of_a_loaded_race():
    import gt7_dash_engine
    eng, clock = gt7_dash_engine.DashEngine(), [0.0]

    def send(_code, body):
        for raw in telemetry_probe.decode_batch(body):
            eng.update(gt7_dash_engine.parse(gt7_crypto.decrypt_typed(raw)[1]), clock[0])
    f = drive.Field(drive.trace(drive.synthetic_path(LENGTH)), send, seed=7)
    car = f.add(TEAMS[0], ["D"])
    f.set_code(TEAMS[0], 0, "c")
    f.load(TEAMS[0], 8, 5.0)

    def step(seconds, until=None):
        for _ in range(int(seconds / drive.TICK_S)):
            clock[0] += drive.TICK_S
            f.step(clock[0], drive.TICK_S)
            if until is not None and until():
                return
    step(7.0)
    f.start()
    step(600.0, lambda: car.lap >= 4)
    step(4.0)
    fuel = eng.fuel()
    assert fuel["laps"] == 3 and abs(fuel["per_lap"] - drive.LAP_FUEL_L) < 0.05, \
        f"three laps from the line at {drive.LAP_FUEL_L} l, the roll is none: {fuel}"


def t_a_state_saved_before_the_start_line_and_the_loading_restores_without_them():
    trace = drive.trace(drive.synthetic_path(LENGTH))
    f = field(Wire(), cars=2)
    doc = json.loads(json.dumps(f.state(0.0)))
    for key in ("start_m", "laps"):
        del doc[key]
    for car in doc["cars"]:
        del car["loading"], car["roll"]
    g = drive.Field.from_state(doc, trace, Wire(), 0.0)
    assert (g.start_m, g.laps, g.cars[0].loading, g.cars[0].roll) == (0.0, None, 0.0, 0.0)
    kept = offset_field(Wire())
    kept.load(kept.cars[1].entry, 5, 3.0)
    kept.laps = 7
    back = drive.Field.from_state(json.loads(json.dumps(kept.state(0.0))), trace, Wire(), 0.0)
    assert (back.start_m, back.laps, back.cars[1].loading, back.cars[1].roll, back.cars[1].odo) == \
        (START_M, 7, 3.0, drive.ROLL_FUEL_LPM, kept.cars[1].odo)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
