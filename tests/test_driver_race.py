#!/usr/bin/env python3
"""The relay's live race service: settings, layout pick and stint switch (#1112).
Run: python3 tests/test_driver_race.py"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import driver_race as dr  # noqa: E402
import live_timing  # noqa: E402
import qualifying_result as qr  # noqa: E402
import quali_plan  # noqa: E402
from test_race_distance import TRACE, L, Car, _drive, _new_lobby, _pos  # noqa: E402


def _sample(t, along, lap, speed=50.0):
    x, z = _pos(along)
    return {"mono": t, "lap": lap, "x": x, "z": z, "speed_kmh": speed * 3.6, "race_position": None}


def t_settings_validate_persist_and_fall_back():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    assert dr.read_settings(path) == {"formation": True, "finish_mode": "laps", "lap_count": None,
                                      "delay_s": 0, "public_delay_s": 30, "visible": False,
                                      "show_compound": True, "show_fuel": True, "class_laps": {}}
    saved = dr.write_settings(path, {"formation": False, "lap_count": 12})
    assert saved == {"formation": False, "finish_mode": "laps", "lap_count": 12, "delay_s": 0,
                     "public_delay_s": 30, "visible": False, "show_compound": True, "show_fuel": True, "class_laps": {}} == dr.read_settings(path)
    for bad in ({"formation": "no"}, {"finish_mode": "sprint"}, {"lap_count": 0},
                {"lap_count": 2.5}, {"lap_count": True}, {"public_delay_s": -1},
                {"public_delay_s": dr.MAX_DELAY_S + 1}, {"public_delay_s": 1.5}):
        try:
            dr.write_settings(path, bad)
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{bad} must be refused")
    assert dr.read_settings(path)["lap_count"] == 12, "a refused change writes nothing"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"lap_count": "many"}')
    assert dr.read_settings(path) == dr.DEFAULTS, "a broken file keeps the defaults"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write('{"lap_count": "many", "visible": true, "formation": false}')
    got = dr.read_settings(path)
    assert got["visible"] is True and got["formation"] is False and got["lap_count"] is None, \
        f"one bad value falls back alone, the others stay: {got}"


def _service(pick, multi=False, **kw):
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: pick[0], trace_for=lambda i: TRACE if i == "good" else None,
                     multi_lobby=lambda: multi, clock=lambda: clock[0], **kw)
    return svc, clock


def t_the_picked_line_drives_the_race_and_a_new_pick_starts_over():
    pick = [None]
    svc, clock = _service(pick)
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -5, 1))
    assert svc.standings()["state"] == "no_line", "no pick: no distance, and it says so"
    pick[0] = {"id": "good"}
    for i in range(1, 34):                       # from the grid across the line
        clock[0] = i / 10
        along = i * 5 - 20
        svc.update({"entry": "A", "conn": "a", "name": "Max"},
                   _sample(i / 10, along, 1 if along >= 0 else 0))
    snap = svc.standings()
    assert snap["state"] == "racing" and snap["track"] == "good" and snap["entries"][0]["distance_m"] > 100, snap
    pick[0] = {"id": "other"}
    assert svc.standings()["state"] == "no_line" and svc.standings()["entries"] == [], \
        "distances along another line mean nothing: the race starts over"


def t_settings_apply_live_and_the_stints_bring_the_final_lobbys_lap_count():
    pick = [{"id": "good"}]
    svc, clock = _service(pick)
    svc.set_settings({"finish_mode": "time"})
    assert svc.standings()["settings"]["finish_mode"] == "time" and svc._race.finish_mode == "time"
    svc.set_settings({"lap_count": 5})
    assert svc._race.lap_count == 5, "a single lobby takes the lap count from the settings"
    team, _clock = _service([{"id": "good"}], multi=True)
    team.set_settings({"lap_count": 5})
    assert team._race.lap_count is None, "endurance takes the final lobby's count from the stints"
    team.set_stints(3, 17)
    assert team._race.lap_count == 17 and team._race._stints == 3
    team.set_stints(3, 12)
    assert team._race.lap_count == 12, "a changed count applies at once"
    team.set_settings({"delay_s": 5})
    assert team._race.lap_count == 12, "another setting leaves the count alone"
    team._race = None
    assert team._current().lap_count == 12 and team._current()._stints == 3, "a rebuilt race keeps them"
    for bad in (0, -1, True, "3", 2.0):
        team.set_stints(bad, 12)
        assert team._race._stints is None, f"{bad!r} is no stint count"


class _ToService:
    """Hands a test car's samples to the service, as the relay does."""

    def __init__(self, svc, clock):
        self.svc, self.clock = svc, clock

    def update(self, entry, conn, name, sample):
        self.clock[0] = sample["t"]
        self.svc.update({"entry": entry, "conn": conn, "name": name}, dict(sample, mono=sample["t"]))


def _changed_team():
    """A changes into lobby 2 of 2 through the service; B still races in lobby 1."""
    team, clock = _service([{"id": "good"}], multi=True)
    team.set_stints(2, 4)
    feed = _ToService(team, clock)
    a, b = Car(feed, "A", "a1", L - 15, "Max"), Car(feed, "B", "b1", L - 115, "Ann")
    t = _drive(feed, [a, b], [50, 50], 0.0, 60)
    a.box = True
    t = _drive(feed, [a, b], [None, 50], t, 3)
    nxt = Car(feed, "A", "a2", L - 15, "Lea")
    nxt.box = True
    t = _drive(feed, [nxt, b], [None, 50], t, 3)
    nxt.box = False
    _drive(feed, [nxt, b], [40, 50], t, 3)
    return team


def t_each_teams_lobby_survives_a_rebuilt_race_but_not_a_reset_or_a_new_event():
    team = _changed_team()
    assert team._current().lobby == 2 and team._current()._final_car(team._current()._entries["A"])
    assert {r["entry"]: r["lobby"] for r in team.standings()["entries"]} == {"A": 2, "B": 1}
    team._race = None
    race = team._current()
    assert race.lobby == 2 and race.lobbies() == {"A": 2, "B": 1}, \
        f"a relay restart keeps each team's lobby, so the final lobby stays final: {race.lobbies()}"
    team.reset()
    assert team._current().lobby == 1 and team._current().lobbies() == {}, "a race reset puts every team in lobby 1"
    assert team._current().lap_count == 4, "the final lobby's count stays"
    team._race = None
    assert team._current().lobby == 1, "a rebuilt race after the reset stays in lobby 1"
    team = _changed_team()
    team.new_event()
    assert team._current().lobby == 1 and team._current().lobbies() == {}, "a new event starts in lobby 1"


def t_race_start_puts_every_team_in_lobby_1():
    team = _changed_team()
    team.race_start("race_control")
    assert team._current().lobby == 1 and team._current().lobbies() == {}, \
        f"the one Race start of a race begins it in lobby 1: {team._current().lobbies()}"
    team._race = None
    assert team._current().lobby == 1, "and a rebuilt race stays there"


def t_a_change_override_keeps_the_teams_new_lobby_for_a_rebuilt_race():
    team, clock = _service([{"id": "good"}], multi=True)
    team.set_stints(3, None)
    feed = _ToService(team, clock)
    a, b = Car(feed, "A", "a1", L - 15, "Max"), Car(feed, "B", "b1", L - 115, "Ann")
    t = _drive(feed, [a, b], [50, 50], 0.0, 60)
    nxt = Car(feed, "A", "a2", L - 15, "Lea")
    _drive(feed, [a, nxt, b], [50, 40, 50], t, 3)
    team.override_change("director", "A", "a2")
    team._race = None
    assert team._current().lobbies().get("A") == 2, \
        f"the override's change is kept like any other: {team._current().lobbies()}"


def t_qualifying_mode_feeds_no_race():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    mode = ["qualifying"]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: 1.0, enabled=lambda: mode[0] == "race")
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, 5, 1))
    assert svc.standings()["entries"] == [], "qualifying laps are no race distance"
    mode[0] = "race"
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.2, 10, 1))
    assert [r["entry"] for r in svc.standings()["entries"]] == ["A"]


def t_a_line_downloaded_after_the_pick_is_picked_up():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    clock, lines = [0.0], {}
    svc = dr.Service(path, pick=lambda: {"id": "late"}, trace_for=lines.get,
                     multi_lobby=lambda: False, clock=lambda: clock[0])
    assert svc.standings()["state"] == "no_line"
    lines["late"] = TRACE
    clock[0] = dr.LINE_RETRY_S - 1
    assert svc.standings()["state"] == "no_line", "the lookup is rate-limited"
    clock[0] = dr.LINE_RETRY_S + 1
    assert svc.standings()["state"] == "waiting", "the downloaded line is used without a new pick"


def t_final_lap_finish_and_reset():
    pick = [{"id": "good"}]
    svc, clock = _service(pick)
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, 5, 2))
    svc.final_lap()
    assert svc.standings()["state"] == "final_lap"
    svc.finish()
    assert svc.standings()["state"] == "finished"
    svc.reset()
    assert svc.standings()["state"] == "waiting" and svc.standings()["entries"] == []


def _paths():
    d = tempfile.mkdtemp()
    return (os.path.join(d, "runtime", "driver-race.json"), os.path.join(d, "league", "driver-race.json"))


def _ctl(multi=False, wall=None):
    path, league = _paths()
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: multi, clock=lambda: clock[0], league_path=league,
                     wall=wall or (lambda: 1_800_000_000.0))
    return svc, clock, path, league


def _audit(path):
    with open(dr.audit_path_for(path), encoding="utf-8") as fh:
        return [json.loads(line) for line in fh]


def t_the_league_restart_default_and_its_override_per_restart():
    svc, _clock, path, league = _ctl()
    assert dr.read_league(league)["restart"] == "keep"
    dr.write_league(league, {"restart": "neutralise"})
    assert svc.red_flag("rc:Anna")["red_flag"]["mode"] == "neutralise", "the league default applies"
    assert svc.set_restart_mode("director:Bo", "keep")["red_flag"]["mode"] == "keep"
    assert svc.release("rc:Anna")["red_flag"] is None
    for bad in ({"restart": "fast"}, {"restart": None}):
        try:
            dr.write_league(league, bad)
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{bad} must be refused")
    actions = [r["action"] for r in _audit(path)]
    assert actions == ["red_flag", "restart_mode", "release"], actions
    assert _audit(path)[1]["who"] == "director:Bo" and _audit(path)[1]["mode"] == "keep"


def t_a_red_flag_over_a_held_race_keeps_its_restart_mode():
    svc, clock, path, league = _ctl()
    dr.write_league(league, {"restart": "neutralise"})
    svc.red_flag("rc:Anna")
    svc.set_restart_mode("rc:Anna", "keep")
    clock[0] = 30.0
    again = svc.red_flag("director:Bo")["red_flag"]
    assert again["mode"] == "keep", \
        f"a second flag over a held race keeps Race Control's restart mode, not the league default: {again}"
    assert again["at"] == 0.0, f"the race counts as held since the first flag: {again}"
    assert svc._current()._red_flags == 2 and [r["action"] for r in _audit(path)][-1] == "red_flag"
    chosen = svc.red_flag("director:Bo", mode="neutralise")["red_flag"]
    assert chosen["mode"] == "neutralise", f"a mode named with the flag wins: {chosen}"
    svc.release("rc:Anna")
    assert svc.red_flag("rc:Anna")["red_flag"]["mode"] == "neutralise", "after the release the league default applies"


def t_a_second_red_flag_before_the_release_freezes_cars_that_left_the_box():
    from test_race_distance import Car, _drive, _new_lobby, _row
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    t = _drive(race, [a, b], [50, 50], 0.0, 40)
    clock[0] = t
    svc.red_flag("rc:Anna")
    for car in (a, b):
        _new_lobby(car, L - 15)
    t = _drive(race, [a, b], [None, None], t, 3)
    a.box = b.box = False
    t = _drive(race, [a, b], [40, 40], t, 10)            # restarted, no Restart released yet
    assert _row(race, "A", t)["status"] == "racing", _row(race, "A", t)
    clock[0] = t
    question = svc.red_flag("rc:Anna")["crash_question"]
    svc.answer_crash("rc:Anna", "new", question["crash"])
    held = _row(race, "A", t)["distance_m"]
    t = _drive(race, [a, b], [40, 40], t, 10)
    row = _row(race, "A", t)
    assert row["status"] == "red_flag" and row["distance_m"] == held and race._red_flags == 2, \
        f"a second incident before Restart released freezes the field again: {row}"


def t_the_league_lap_time_seconds_default_to_five_and_are_checked():
    _path, league = _paths()
    assert dr.read_league(league) == {"restart": "keep", "last_lap_s": 5}
    assert dr.write_league(league, {"last_lap_s": 12}) == {"restart": "keep", "last_lap_s": 12}
    assert dr.write_league(league, {"restart": "neutralise"}) == {"restart": "neutralise", "last_lap_s": 12}, \
        "one league key changes, the other stays"
    for bad in ({"last_lap_s": 0}, {"last_lap_s": 31}, {"last_lap_s": 5.0}, {"last_lap_s": True},
                {"last_lap_s": "5"}, {"last_lap_s": None}, {}):
        try:
            dr.write_league(league, bad)
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{bad} must be refused")
    assert dr.read_league(league)["last_lap_s"] == 12, "a refused change writes nothing"
    with open(league, "w", encoding="utf-8") as fh:
        json.dump({"last_lap_s": 99}, fh)
    assert dr.read_league(league)["last_lap_s"] == 5, "a hand-edited value out of range reads as the default"


def t_the_dashboard_carries_the_league_lap_time_seconds_live():
    path, league = _paths()
    dr.write_settings(path, {"formation": False, "delay_s": 30})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: clock[0], league_path=league,
                     context=lambda: {"mode": "race"})
    svc.tick()
    assert svc.dashboard()["show"]["last_lap_s"] == 5, svc.dashboard()["show"]
    dr.write_league(league, {"last_lap_s": 8})
    assert svc.dashboard()["show"]["last_lap_s"] == 8, \
        "a league change reaches the tower without a relay restart and without the delay"
    assert "last_lap_s" not in json.dumps(dr.public_view(svc.dashboard())), "the public page has its Last column"


def t_corrections_and_rejoins_survive_a_relay_restart():
    svc, _clock, path, league = _ctl(multi=True)
    svc.correct("rc:Anna", "A", metres=-250.0, pit_stops=1, reason="missed a cut")
    svc.rejoin("rc:Anna", "B", True)
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -20, 0))
    again.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    rows = {r["entry"]: r for r in again.standings()["entries"]}
    assert rows["A"]["correction_m"] == -250.0 and rows["A"]["pit_stops"] == 1, rows["A"]
    assert rows["B"]["rejoin"] is True
    rec = _audit(path)[0]
    assert rec == {"ts": 1_800_000_000.0, "who": "rc:Anna", "action": "correct", "entry": "A",
                   "metres": -250.0, "pit_stops": 1, "reason": "missed a cut"}, rec
    last = again.standings()["last_action"]
    assert last is not None and last["who"] == "rc:Anna", f"the last action survives a restart: {last}"


def t_a_manual_go_marks_a_leaders_rejoin_and_survives_a_relay_restart():
    svc, _clock, path, league = _ctl(multi=True)
    svc.go_manual("rc:Anna", "B", True)
    row = next(r for r in svc._go.rows(svc._wall()) if r["entry"] == "B")
    assert row["noref"] and row["kind"] == "rejoin", row
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    rows = {r["entry"]: r for r in again.standings()["entries"]}
    assert rows["B"]["rejoin"] is True and rows["B"]["rejoin_lead"] is True, \
        f"the rejoin counts from the lobby end after a restart: {rows['B']}"
    again.go_manual("rc:Anna", "B", False)
    rows = {r["entry"]: r for r in again.standings()["entries"]}
    assert rows["B"]["rejoin_lead"] is False and rows["B"]["rejoin"] is True, rows["B"]
    assert not any(r["entry"] == "B" for r in again._go.rows(again._wall()))
    assert [r["action"] for r in _audit(path)][-2:] == ["go_manual", "go_manual"], _audit(path)
    again.go_manual("rc:Anna", "B", True)
    again.rejoin("rc:Anna", "B", False)
    rows = {r["entry"]: r for r in again.standings()["entries"]}
    assert rows["B"]["rejoin_lead"] is False, "taking the rejoin mark off takes the lobby end count with it"
    assert "B" not in dr._read_json(dr._actions_path_for(path)).get("rejoin_lead", []), "and from the actions file"


def t_a_red_flag_lapses_every_rejoin_mark_and_manual_go_also_after_a_relay_restart():
    svc, _clock, path, league = _ctl(multi=True)
    svc.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    svc.rejoin("rc:Anna", "C", True)
    svc.go_manual("rc:Anna", "B", True)
    svc.red_flag("rc:Anna")
    doc = dr._read_json(dr._actions_path_for(path))
    assert not doc.get("rejoin") and not doc.get("rejoin_lead"), f"the restart uses the marks up: {doc}"
    assert not any(r["entry"] == "B" for r in svc._go.rows(svc._wall())), "the manual GO row lapses"
    lapsed = sorted(r["entry"] for r in _audit(path) if r["action"] == "rejoin_lapsed")
    assert lapsed == ["B", "C"], _audit(path)
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    row = next(r for r in again.standings()["entries"] if r["entry"] == "B")
    assert row["rejoin"] is False and row["rejoin_lead"] is False, f"a relay restart brings no mark back: {row}"


def t_actions_validate_their_input():
    svc, _clock, path, _league = _ctl()
    for call in (lambda: svc.correct("rc:A", "A", metres=10.0, reason=""),
                 lambda: svc.correct("rc:A", "A", metres=float("nan"), reason="x"),
                 lambda: svc.correct("rc:A", "A", metres=1e9, reason="x"),
                 lambda: svc.correct("rc:A", "A", pit_stops=1.5, reason="x"),
                 lambda: svc.correct("rc:A", "", metres=1.0, reason="x"),
                 lambda: svc.correct("rc:A", "A", metres=1.0, reason="x" * 201),
                 lambda: svc.red_flag("rc:A", mode="maybe"),
                 lambda: svc.rejoin("rc:A", "A", "yes")):
        try:
            call()
        except ValueError:
            pass  # expected
        else:
            raise AssertionError("an invalid action must be refused")
    assert not os.path.exists(dr.audit_path_for(path)), "a refused action logs nothing"


def t_a_consumed_rejoin_does_not_come_back_after_a_restart():
    svc, _clock, path, league = _ctl(multi=True)
    svc.rejoin("rc:Anna", "B", True)
    svc._current()._used_rejoins.append("B")                  # the team rejoined at the change
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -20, 0))
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    rows = {r["entry"]: r for r in again.standings()["entries"]}
    assert rows["B"]["rejoin"] is False, "a used rejoin mark never lifts the team a second time"
    assert _audit(path)[-1]["action"] == "rejoin_used"


def t_reset_and_a_fresh_event_drop_corrections_and_rejoins():
    svc, _clock, path, _league = _ctl(multi=True)
    svc.correct("rc:Anna", "A", metres=-250.0, reason="missed a cut")
    svc.rejoin("rc:Anna", "B", True)
    svc.reset("rc:Anna")
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -20, 0))
    assert svc.standings()["entries"][0]["correction_m"] == 0.0, "a reset race starts without corrections"
    svc.correct("rc:Anna", "A", metres=10.0, reason="x")
    dr.clear_actions(os.path.dirname(path))
    fresh = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 1.0)
    fresh.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -20, 0))
    assert fresh.standings()["entries"][0]["correction_m"] == 0.0, "the next event starts clean"
    assert [r["action"] for r in _audit(path)][-2:] == ["reset", "correct"], "the audit log stays"


def t_a_race_reset_keeps_tyre_compounds_and_qualifying_corrections():
    ctx = {"roster": ROSTER, "stint": "Q1", "remaining": None, "mode": "race", "segment": "Q1"}
    svc, _clock, path = _dash_service(ctx)
    svc.set_compound("rc:Anna", "A", "RS")
    svc.set_quali("rc:Anna", "B", 90000)
    svc.correct("rc:Anna", "A", metres=10.0, reason="x")
    svc.rejoin("rc:Anna", "B", True)
    svc.set_fastest("rc:Anna", "A", "Max", 61000)
    svc.reset("rc:Anna")
    st = svc.standings()
    assert st["compounds"]["A"]["code"] == "RS" and st["quali_overrides"] == {"B": 90000}, \
        f"a race reset is no new event: tyres and qualifying stay: {st['compounds']} {st['quali_overrides']}"
    doc = dr._read_json(dr._actions_path_for(path))
    assert "corrections" not in doc and "rejoin" not in doc, doc
    assert st["fastest"] is None and not os.path.exists(svc._fastest_path()), "the fastest lap goes"
    dr.clear_actions(os.path.dirname(path))
    st = svc.standings()
    assert st["compounds"] == {} and st["quali_overrides"] == {}, "a fresh event clears everything"


def t_a_damaged_actions_file_never_breaks_the_race():
    svc, _clock, path, _league = _ctl()
    with open(os.path.join(os.path.dirname(path), dr.ACTIONS), "w", encoding="utf-8") as fh:
        fh.write('{"corrections": {"A": [1], "B": ["x", 1], "C": [5.0, 2]}, "rejoin": "D"}')
    svc.update({"entry": "C", "conn": "c", "name": "Max"}, _sample(0.1, -20, 0))
    rows = svc.standings()["entries"]
    assert rows[0]["correction_m"] == 5.0 and rows[0]["pit_stops"] == 2 and not rows[0]["rejoin"], rows


ROSTER = {"A": {"number": "1", "bgColor": "#c00", "textColor": "#fff", "cupTeam": "Red Bulls"},
          "B": {"number": "2", "bgColor": "#00c", "textColor": "#fff", "cupTeam": ""}}


def _dash_service(ctx, path=None, multi=False):
    path = path or os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: multi, clock=lambda: clock[0], context=lambda: ctx)
    return svc, clock, path


def _feed(svc, clock, entry, conn, start, until, speed=50.0):
    t = clock[0]
    along = start
    while t < until:
        t = round(t + 0.1, 3)
        along += speed * 0.1
        clock[0] = t
        svc.update({"entry": entry, "conn": conn, "name": "Max " + entry},
                   _sample(t, along, max(0, int(along // L) + 1), speed))
    return along


def t_the_dashboard_payload_is_an_allowlist_with_roster_details():
    ctx = {"roster": ROSTER, "stint": "Stint 3", "remaining": "1:02:03", "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    _feed(svc, clock, "A", "a", -20.0, 3.0)
    svc.correct("rc:Anna", "A", metres=5.0, reason="secret reason")
    svc.tick()
    d = svc.dashboard()
    assert d["stint"] == "Stint 3" and d["remaining"] == "1:02:03" and d["mode"] == "race", d
    assert d["visible"] is False and d["track"] == "good", "the dashboard starts off air"
    svc.set_settings({"visible": True})
    svc.tick()
    assert svc.dashboard()["visible"] is True, "the director puts the dashboard on air"
    row = d["entries"][0]
    assert row["number"] == "1" and row["color"] == "#c00" and row["team"] == "Red Bulls", row
    flat = json.dumps(d)
    for leak in ("conn", "secret reason", "rc:Anna", "last_action", "correction"):
        assert leak not in flat, f"{leak} must not reach viewers"


def t_the_dashboard_says_whether_the_clock_runs_and_how_much_it_is_delayed():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": 600, "remaining_running": True, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 5})
    svc.tick()
    d = svc.dashboard()
    assert d["remaining_running"] is True and d["delay_s"] == 5, d
    pub = dr.public_view(d)
    assert pub["remaining_running"] is True and pub["delay_s"] == 5, "the public page counts down and names the delay"
    ctx["remaining_running"] = False
    clock[0] = 10.0
    svc.tick()
    clock[0] = 16.0
    svc.tick()
    assert svc.dashboard()["remaining_running"] is False, "a paused timer stops the page's clock"
    ctx["timer_shown"] = True
    clock[0] = 22.0
    svc.tick()
    clock[0] = 28.0
    svc.tick()
    assert svc.dashboard()["timer_shown"] is True, "the tower learns that the HUD shows the timer"
    assert "timer_shown" not in dr.public_view(svc.dashboard()), "the public page has no HUD to defer to"

def t_the_public_timer_is_the_delayed_one_and_only_its_hud_fields():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": 600, "remaining_running": True, "mode": "race",
           "end": 1234.0, "duration_s": 3600, "visible": True}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 5})
    svc.tick()
    clock[0], ctx["remaining"] = 10.0, 590
    svc.tick()
    pub = dr.public_view(svc.dashboard())
    assert pub["remaining"] == 600, "the page's clock is as old as its timing rows"
    timer = {k for k in pub if k.startswith("remaining") or k in ("end", "duration_s", "server_now", "sync")}
    assert timer == {"remaining", "remaining_running"}, f"only the HUD's remaining time and run state: {timer}"


def t_the_dashboard_says_whether_the_race_runs_over_several_lobbies():
    for multi in (False, True):
        svc, _clock, _path = _dash_service({"roster": ROSTER, "stint": "Stint 1", "remaining": None,
                                            "mode": "race"}, multi=multi)
        svc.tick()
        assert svc.dashboard()["multi_lobby"] is multi, f"the dashboard carries the lobby mode: {multi}"


def t_the_delay_holds_the_dashboard_back():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 5})
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    first = svc.dashboard()["entries"][0]["laps"]
    ctx["stint"] = "Stint 2"
    clock[0] = 3.0
    svc.tick()
    assert svc.dashboard()["stint"] == "Stint 1", "the stint switch waits for the delay too"
    clock[0] = 7.5
    svc.tick()
    assert svc.dashboard()["stint"] == "Stint 1", "a switch at 3 s shows at 8 s"
    clock[0] = 8.5
    svc.tick()
    assert svc.dashboard()["stint"] == "Stint 2" and first == 0
    assert dr.read_settings(svc._path)["delay_s"] == 5


def t_each_audience_reads_the_dashboard_with_its_own_delay():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 5, "public_delay_s": 20})
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    ctx["stint"] = "Stint 2"
    clock[0] = 3.0
    svc.tick()
    clock[0] = 10.0
    svc.tick()
    live, tower, public = svc.dashboard("live"), svc.dashboard(), svc.dashboard("public")
    assert live["stint"] == "Stint 2" and live["delay_s"] == 0, f"the cockpit reads the race live: {live}"
    assert tower["stint"] == "Stint 2" and tower["delay_s"] == 5, f"the tower 5 s back: {tower}"
    assert public["entries"] == [] and public["delay_s"] == 20, f"the public timing has nothing 20 s old yet: {public}"
    assert dr.public_view(public)["delay_s"] == 20, "the public page names its own delay"
    clock[0] = 22.5
    svc.tick()
    assert svc.dashboard("public")["stint"] == "Stint 1", "a switch at 3 s waits 20 s for the public timing"
    clock[0] = 23.5
    svc.tick()
    assert svc.dashboard("public")["stint"] == "Stint 2", "and shows at 23 s"
    try:
        svc.dashboard("viewers")
    except ValueError:
        return
    raise AssertionError("an unknown audience is refused")


def t_the_public_timing_waits_until_its_first_snapshot_is_old_enough():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 5, "public_delay_s": 20})
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    clock[0] = 100.0
    svc.tick()
    first = clock[0]
    assert svc.dashboard("live") and svc.dashboard(), "the cockpit and the tower show the race at once"
    clock[0] = first + 19.0
    svc.tick()
    assert dr.public_view(svc.dashboard("public")) == {"v": 1, "mode": "race", "entries": [], "delay_s": 20}, \
        "a relay started during the race has nothing 20 s old yet"
    clock[0] = first + 20.0
    svc.tick()
    assert svc.dashboard("public")["stint"] == "Stint 1", "its first snapshot shows once it is 20 s old"
    svc.set_settings({"delay_s": 5, "public_delay_s": 0})
    assert svc.dashboard("public")["stint"] == "Stint 1", "no delay, no wait"


def t_the_tower_delay_glides_at_a_quarter_second_per_second():
    assert dr.glide(None, 3.0, 0.0) == 3.0, "the first delay is served at once"
    assert dr.glide(5.0, 1.0, 1.0) == 4.75, "a shorter delay runs the tower at 125 %"
    assert dr.glide(1.0, 5.0, 4.0) == 2.0, "a longer delay replays it at 75 %"
    assert dr.glide(4.9, 5.0, 1.0) == 5.0, "the glide stops at the target"
    assert dr.glide(1.0, 8.5, 1.0) == 1.25, "a gap of 7.5 s glides, it takes 30 s"
    assert dr.glide(1.0, 9.0, 1.0) == 9.0, "a gap above 7.5 s jumps"
    assert dr.glide(9.0, 1.0, 1.0) == 1.0, "also when the delay shrinks"


def t_the_tower_follows_the_on_air_feeds_offset():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 3})
    offset = [{"feed": "A", "offset_s": 6.0}]
    svc.use_tower_offset(lambda: offset[0])
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    assert svc.dashboard()["delay_s"] == 6.0, f"the tower takes the feed offset, not the setting: {svc.dashboard()['delay_s']}"
    assert svc.standings()["tower_delay"] == {"served_s": 6.0, "target_s": 6.0, "feed": "A", "correction_s": None}, svc.standings()["tower_delay"]
    offset[0] = {"feed": "B", "offset_s": 2.0}
    for t in (2.0, 3.0, 4.0, 5.0):
        clock[0] = t
        svc.tick()
    assert svc.dashboard()["delay_s"] == 5.0, f"four seconds after the feed change the tower is 1 s nearer: {svc.dashboard()['delay_s']}"
    assert svc.standings()["tower_delay"] == {"served_s": 5.0, "target_s": 2.0, "feed": "B", "correction_s": None}, svc.standings()["tower_delay"]
    offset[0] = None
    clock[0] = 9.0
    svc.tick()
    assert svc.dashboard()["delay_s"] == 4.0, "without an offset the tower glides to the set delay"
    assert svc.standings()["tower_delay"]["feed"] is None, "and names no feed"
    assert svc.dashboard("public")["delay_s"] == 30, "the public timing keeps its own delay"
    assert svc.dashboard("live")["delay_s"] == 0, "the cockpit stays live"
    offset[0] = {"feed": "B", "offset_s": 7.0, "correction_s": 2.5}
    clock[0] = 10.0
    svc.tick()
    assert svc.standings()["tower_delay"]["correction_s"] == 2.5, "the desk sees the Director's sync"


def t_a_broken_or_out_of_range_offset_never_breaks_the_tower():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 4})
    def broken():
        raise RuntimeError("feed gone")
    svc.use_tower_offset(broken)
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    assert svc.dashboard()["delay_s"] == 4.0, "a failing offset read falls back to the set delay"
    svc.use_tower_offset(lambda: {"feed": "A", "offset_s": 500.0})
    clock[0] = 2.0
    svc.tick()
    assert svc.dashboard()["delay_s"] == dr.MAX_DELAY_S, "an offset above the maximum is capped"
    svc.use_tower_offset(lambda: {"feed": "A", "offset_s": float("nan")})
    clock[0] = 3.0
    svc.tick()
    assert svc.standings()["tower_delay"]["target_s"] == 4.0, "a non-finite offset counts as none"


def t_a_hand_set_tower_delay_applies_at_once():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 0})
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    svc.set_settings({"delay_s": 7})
    assert svc.dashboard()["delay_s"] == 7, "without a feed offset the set delay holds at once, before the next tick"
    clock[0] = 1.5
    svc.tick()
    assert svc.standings()["tower_delay"] == {"served_s": 7.0, "target_s": 7.0, "feed": None, "correction_s": None}, \
        f"a hand change does not glide: {svc.standings()['tower_delay']}"


def t_a_reconnecting_feed_keeps_its_last_offset():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 0})
    offset = [{"feed": "A", "offset_s": 9.0, "serving": True}]
    svc.use_tower_offset(lambda: offset[0])
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    offset[0] = {"feed": "A", "offset_s": None, "serving": False}
    clock[0] = 2.0
    svc.tick()
    assert svc.standings()["tower_delay"] == {"served_s": 9.0, "target_s": 9.0, "feed": "A", "correction_s": None}, \
        f"a reconnect of the feed on air holds its offset: {svc.standings()['tower_delay']}"
    offset[0] = {"feed": "B", "offset_s": None, "serving": False}
    clock[0] = 3.0
    svc.tick()
    assert svc.standings()["tower_delay"]["target_s"] == 0.0, "another feed without an offset takes the setting"
    offset[0] = {"feed": "A", "offset_s": None, "serving": True}
    clock[0] = 4.0
    svc.tick()
    assert svc.standings()["tower_delay"]["target_s"] == 0.0, "a serving feed without an offset, a local stint, takes the setting"


def t_the_public_delay_floor_adds_feed_broadcast_and_buffer():
    f = dr.public_delay_floor
    assert f(6.2, 4.0, 30) == {"floor_s": 4.0, "min_s": 15.2, "buffer_s": 5.0, "warn": False}, f(6.2, 4.0, 30)
    assert f(6.2, 4.0, 15)["warn"] is True, "a public delay below feed + broadcast + buffer warns"
    assert f(6.2, 4.0, 15.2)["warn"] is False, "exactly the minimum is enough"
    assert f(6.2, None, 30) is None, "no live broadcast, no floor"
    assert f(None, 4.0, 30) is None, "no tower delay yet, no floor"


def t_the_desk_sees_the_broadcast_floor_beside_the_public_delay():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 0, "public_delay_s": 10})
    svc.use_tower_offset(lambda: {"feed": "A", "offset_s": 6.0, "serving": True})
    floor = [None]
    svc.use_broadcast_floor(lambda: floor[0])
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    assert svc.standings()["public_floor"] is None, "no live broadcast measured yet"
    floor[0] = 3.5
    got = svc.standings()["public_floor"]
    assert got == {"floor_s": 3.5, "min_s": 14.5, "buffer_s": 5.0, "warn": True}, got
    for bad in (float("nan"), -1.0, 10_000.0, "4"):
        floor[0] = bad
        assert svc.standings()["public_floor"] is None, f"a broken floor shows nothing: {bad!r}"
    svc.use_broadcast_floor(lambda: 1 / 0)
    assert svc.standings()["public_floor"] is None, "a failing reader never breaks the standings"


def t_the_service_says_how_long_ago_a_car_crossed_the_line():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    assert svc.since_line("A") is None, "no crossing yet"
    along = _feed(svc, clock, "A", "a", -20.0, 1.0)
    _feed(svc, clock, "A", "a", along, 1.0 + L / 50.0 + 1.0)    # one lap on
    crossed = svc._current()._entries["A"].crossed
    assert crossed is not None, "the feed crossed the line"
    clock[0] = crossed[0] + 6.5
    assert abs(svc.since_line("A") - 6.5) < 1e-9, svc.since_line("A")
    assert svc.since_line("nobody") is None, "an unknown entry has no crossing"


def t_the_display_switches_skip_the_delay():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"delay_s": 60})
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    svc.tick()
    clock[0] = 2.0
    svc.set_settings({"visible": True, "show_compound": False, "show_fuel": False})
    svc.tick()
    d = svc.dashboard()
    assert d["visible"] is True and d["show"] == {"compound": False, "fuel": False, "last_lap_s": 5}, \
        f"Hide/Show and the display switches apply at once, not after the delay: {d}"
    pub = dr.public_view(d)
    assert "fuel_l" in pub["entries"][0] and "compound" in pub["entries"][0], \
        f"the switches are for OBS only, the public page keeps every column: {pub}"
    assert svc._snapshots[0][1]["visible"] is False, "the delayed snapshot itself stays untouched"


def t_the_fastest_lap_survives_a_relay_restart_and_carries_the_team():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, clock, path = _dash_service(ctx)
    svc._current().fastest = {"entry": "A", "driver": "Max A", "ms": 61234}
    svc.save_fastest()
    again, _clock, _p = _dash_service(ctx, path)
    again.tick()
    fl = again.dashboard()["fastest"]
    assert fl == {"entry": "A", "driver": "Max A", "team": "Red Bulls", "ms": 61234}, fl
    assert "by_class" not in dr._read_json(svc._fastest_path()), "one class: the file as before"
    svc.set_fastest("rc:Anna")
    voided, _c, _p = _dash_service(ctx, path)
    voided.tick()
    assert voided.dashboard()["fastest"] is None, "Race Control can void a fastest lap"
    voided.set_fastest("rc:Anna", "A", "Max A", 61234)
    other = {"id": "other"}
    moved = dr.Service(path, pick=lambda: other, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: 0.0, context=lambda: ctx)
    moved.tick()
    assert moved.dashboard()["fastest"] is None, "a lap on another layout is not this race's"
    dr.clear_actions(os.path.dirname(path))
    fresh, _c, _p = _dash_service(ctx, path)
    fresh.tick()
    assert fresh.dashboard()["fastest"] is None, "a new event starts without a fastest lap"


def t_qualifying_ranks_the_running_segment_by_best_lap():
    conns = [
        {"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}},
        {"entry": "B", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90100}},
        {"entry": "A", "segment": "Q2", "name": "Lea", "latest": {"best_ms": 80000}},
        {"entry": "C", "segment": "Q1", "name": "Bo", "latest": {"best_ms": -1}},
    ]
    rows = dr.qualifying(conns, "Q1", ROSTER)
    assert [(r["entry"], r["best_ms"], r["gap_ms"]) for r in rows] == [
        ("B", 90100, 0), ("A", 90500, 400), ("C", None, None)], rows
    assert rows[1]["number"] == "1" and rows[1]["driver"] == "Max"
    forged = conns + [{"entry": "A", "segment": "Q1", "name": "Mallory", "latest": {"best_ms": 1}},
                      {"entry": "B", "segment": "Q1", "name": "Ghost", "live": False,
                       "latest": {"best_ms": 85000}}]
    rows = dr.qualifying(forged, "Q1", ROSTER, min_ms=30000)
    assert [(r["entry"], r["driver"], r["best_ms"]) for r in rows][:2] == [
        ("B", "Ann", 90100), ("A", "Max", 90500)], f"impossible and quiet senders are ignored: {rows}"


def t_qualifying_rows_carry_each_live_car_s_place_on_the_track():
    conns = [
        {"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "x": 12.5, "z": -3.0}},
        {"entry": "B", "segment": "Q1", "name": "Ann", "live": False, "latest": {"best_ms": 90100, "x": 1.0, "z": 2.0}},
        {"entry": "C", "segment": "Q1", "name": "Bo", "latest": {"best_ms": 91000}},
    ]
    seen = {"B": (90100, "Ann", 90100, 1.0)}
    rows = {r["entry"]: r for r in dr.qualifying(conns, "Q1", ROSTER, seen=seen)}
    assert (rows["A"]["x"], rows["A"]["z"]) == (12.5, -3.0), f"a live car stands where it drives: {rows['A']}"
    assert rows["B"]["x"] is None and rows["B"]["z"] is None, "a quiet sender's car leaves the map, its time stays"
    assert rows["C"]["x"] is None, "a sample without a place puts no car on the map"
    twice = [{"entry": "A", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90500, "t": 9.0, "x": 1.0, "z": 1.0}},
             {"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "t": 4.0, "x": 5.0, "z": 5.0}}]
    assert dr.qualifying(twice, "Q1", ROSTER)[0]["x"] == 1.0, "of two live senders the newer sample places the car"
    far = dr.qualifying(conns, "Q1", ROSTER, in_area=lambda x, z: isinstance(x, float) and x < 10)
    assert far[0]["entry"] == "A" and far[0]["x"] is None, "a place off the line's area puts no car on the map"


def t_qualifying_rows_carry_the_interval_and_the_last_lap():
    conns = [
        {"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "last_ms": 91200}},
        {"entry": "B", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90100, "last_ms": 90100}},
        {"entry": "X", "segment": "Q1", "name": "Bo", "latest": {"best_ms": 90900, "last_ms": 5}},
        {"entry": "C", "segment": "Q1", "name": "Lea", "latest": {"best_ms": -1, "last_ms": -1}},
    ]
    seen = {}
    rows = dr.qualifying(conns, "Q1", ROSTER, min_ms=30000, seen=seen)
    assert [(r["entry"], r["gap_ms"], r["interval_ms"], r["last_lap_ms"]) for r in rows] == [
        ("B", 0, None, 90100), ("A", 400, 400, 91200), ("X", 800, 400, None), ("C", None, None, None)], \
        f"interval to the car ahead by best lap; a lap faster than the line allows is no last lap: {rows}"
    conns[0]["latest"] = {"best_ms": -1, "last_ms": -1}           # a new GT7 session
    conns[1]["live"] = False
    rows = dr.qualifying(conns, "Q1", ROSTER, min_ms=30000, seen=seen)
    assert {r["entry"]: r["last_lap_ms"] for r in rows}["A"] == 91200, \
        f"the last lap stays like the best when GT7 starts over: {rows}"
    assert {r["entry"]: r["last_lap_ms"] for r in rows}["B"] == 90100, f"and when the sender goes quiet: {rows}"
    assert "class" not in rows[0], "one class: no class fields"


def t_a_faster_lap_of_another_driver_of_the_entry_names_the_row():
    seen = {}
    alice = {"entry": "A", "segment": "Q1", "name": "Alice", "latest": {"best_ms": 96000, "last_ms": 96000}}
    bob = {"entry": "A", "segment": "Q1", "name": "Bob", "latest": {"best_ms": 95000, "last_ms": 95000}}
    dr.qualifying([alice], "Q1", ROSTER, seen=seen, now=1.0)
    row = dr.qualifying([alice, bob], "Q1", ROSTER, seen=seen, now=2.0)[0]
    assert (row["driver"], row["best_ms"]) == ("Bob", 95000), f"the best lap carries its own driver: {row}"
    row = dr.qualifying([alice, dict(bob, latest={"best_ms": 95000, "last_ms": 97000})], "Q1", ROSTER,
                        seen=seen, now=3.0)[0]
    assert row["driver"] == "Bob", f"a slower lap keeps the best lap's driver: {row}"


def t_a_sender_without_a_sample_yet_makes_its_first_lap_no_new_one():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": None}]
    svc, _ctx, wall, _path = _lap_service(conns)
    row = svc.standings()["qualifying"][0]
    assert (row["entry"], row["best_ms"], row["last_lap_ms"]) == ("A", None, None), \
        f"a sender that connected but has not sent yet has a row without a time: {row}"
    wall[0] += 1
    conns[0]["latest"] = {"best_ms": 90000, "last_ms": 91000}     # driven before the relay restart
    row = svc.standings()["qualifying"][0]
    assert row["last_lap_ms"] == 91000 and row["lap_fresh"] is False, \
        f"the first sample's lap is old, not one driven now: {row}"


QUALI_CLASSES = {"A": {"number": "1", "carClass": "GT3", "classColor": "#f00"},
                 "B": {"number": "2", "carClass": "GT4", "classColor": "#0f0"},
                 "C": {"number": "3", "carClass": "GT3", "classColor": "#f00"},
                 "D": {"number": "4", "carClass": "GT4", "classColor": "#0f0"},
                 "E": {"number": "5"}}


def t_a_class_colour_that_is_no_colour_never_reaches_a_page():
    roster = {"A": {"carClass": "GT3", "classColor": "red;background:url(x)"},
              "B": {"carClass": "GT4", "classColor": "rgba(0, 160, 0, 0.5)"},
              "C": {"carClass": "GT2", "classColor": "#0af"},
              "D": {"carClass": "GT1", "classColor": "orange"},
              "E": {"carClass": "LMP", "classColor": "expression(alert(1))"},
              "F": {"carClass": "GT3", "classColor": "#c00"}}
    got = dr._class_colors(roster)
    assert got == {"GT3": "#c00", "GT4": "rgba(0, 160, 0, 0.5)", "GT2": "#0af", "GT1": "orange", "LMP": ""}, \
        f"only a hex, rgb/rgba numbers or a colour name pass; the rest is no colour: {got}"


def t_qualifying_ranks_each_class_on_its_own():
    conns = [{"entry": e, "segment": "Q1", "name": e.lower(), "latest": {"best_ms": ms}}
             for e, ms in (("A", 90000), ("B", 95000), ("C", 90700), ("D", 96000), ("E", 91000))]
    rows, classes = dr.quali_classes(dr.qualifying(conns, "Q1", QUALI_CLASSES), QUALI_CLASSES)
    got = [(r["entry"], r["pos"], r["class"], r["class_pos"], r["class_gap_ms"], r["class_interval_ms"],
            r["class_color"]) for r in rows]
    assert got == [("A", 1, "GT3", 1, 0, None, "#f00"), ("C", 2, "GT3", 2, 700, 700, "#f00"),
                   ("E", 3, "", 1, 0, None, ""), ("B", 4, "GT4", 1, 0, None, "#0f0"),
                   ("D", 5, "GT4", 2, 1000, 1000, "#0f0")], got
    assert classes == [{"name": "GT3", "color": "#f00"}, {"name": "GT4", "color": "#0f0"},
                       {"name": "", "color": ""}], \
        f"classes in order of their fastest car, without a fastest lap: qualifying has none: {classes}"
    one = {"A": {"carClass": "GT3"}, "C": {"carClass": "GT3"}}
    rows, classes = dr.quali_classes(dr.qualifying(conns[:3:2], "Q1", one), one)
    assert classes == [] and "class" not in rows[0], "one named class is no class mode"


def t_the_qualifying_dashboard_and_desk_carry_classes_and_the_fastest_lap():
    conns = [{"entry": e, "segment": "Q1", "name": e.lower(), "latest": {"best_ms": ms, "last_ms": ms}}
             for e, ms in (("A", 90000), ("B", 95000), ("C", 90700))]
    ctx = {"roster": QUALI_CLASSES, "stint": "Q1", "remaining": 300, "mode": "qualifying",
           "segment": "Q1", "connections": conns}
    svc, _clock, _path = _dash_service(ctx)
    svc.tick()
    d = svc.dashboard()
    assert [c["name"] for c in d["classes"]] == ["GT3", "GT4"], d
    assert "fastest" not in d, f"qualifying shows no fastest lap: the best lap column holds it: {d}"
    st = svc.standings()
    assert st["mode"] == "qualifying" and st["segment"] == "Q1", st
    assert [(r["entry"], r["class_pos"], r["last_lap_ms"]) for r in st["qualifying"]] == [
        ("A", 1, 90000), ("C", 2, 90700), ("B", 1, 95000)], f"the desks get the live ranking: {st['qualifying']}"
    assert [c["name"] for c in st["quali_classes"]] == ["GT3", "GT4"], st["quali_classes"]
    pub = dr.public_view(d)
    assert pub["qualifying"][1]["class_gap_ms"] == 700 and pub["classes"][0]["fastest"] is None, pub
    assert "fastest" not in pub, f"the public activity list notes no pole lap as a fastest lap: {pub}"


def t_the_qualifying_map_places_only_cars_on_the_picked_line():
    first = TRACE[0]
    conns = [{"entry": "A", "segment": "Q1", "name": "a",
              "latest": {"best_ms": 90000, "x": first["x"], "z": first["z"]}},
             {"entry": "B", "segment": "Q1", "name": "b",
              "latest": {"best_ms": 91000, "x": first["x"] + 5000.0, "z": first["z"]}}]
    ctx = {"roster": ROSTER, "stint": "Q1", "mode": "qualifying", "segment": "Q1", "connections": conns}
    svc, _clock, _path = _dash_service(ctx)
    svc.tick()
    rows = {r["entry"]: r for r in svc.dashboard()["qualifying"]}
    assert rows["A"]["x"] == first["x"] and rows["B"]["x"] is None, \
        f"a sender 5 km off the picked line drives elsewhere and gets no dot: {rows}"


def t_a_qualifying_time_stays_when_its_sender_goes_quiet():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90100}}]
    ctx = {"roster": ROSTER, "stint": "Q1", "remaining": None, "mode": "qualifying",
           "segment": "Q1", "connections": conns}
    svc, _clock, _path = _dash_service(ctx)
    svc.tick()
    conns[1]["live"] = False                                # Ann closed the sender
    conns[0]["latest"] = {"best_ms": -1}                    # Max's new GT7 session
    svc.tick()
    rows = svc.dashboard()["qualifying"]
    assert [(r["entry"], r["driver"], r["best_ms"]) for r in rows] == [
        ("B", "Ann", 90100), ("A", "Max", 90500)], f"a set lap stays on the tower: {rows}"
    ctx["segment"] = "Q2"
    svc.tick()
    assert svc.dashboard()["qualifying"] == [], "another segment starts its own ranking"


def t_race_control_corrects_a_qualifying_time():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90100}}]
    ctx = {"roster": ROSTER, "stint": "Q1", "remaining": None, "mode": "qualifying",
           "segment": "Q1", "connections": conns}
    svc, _clock, path = _dash_service(ctx)
    svc.set_quali("rc:Anna", "B", None)                     # B's lap deleted for track limits
    svc.tick()
    rows = svc.dashboard()["qualifying"]
    assert [(r["entry"], r["best_ms"]) for r in rows] == [("A", 90500), ("B", None)], rows
    svc.set_quali("rc:Anna", "A", 91000)
    svc.tick()
    assert svc.dashboard()["qualifying"][0]["best_ms"] == 91000, "a set time replaces GT7's"
    again, _c, _p = _dash_service(ctx, path)
    again.tick()
    assert [r["best_ms"] for r in again.dashboard()["qualifying"]] == [91000, None], "it survives a restart"
    assert again.standings()["quali_overrides"] == {"A": 91000, "B": None}
    again.set_quali("rc:Anna", "B", clear=True)
    again.tick()
    assert again.dashboard()["qualifying"][0]["entry"] == "B", "clearing gives GT7's time back"
    ctx["segment"] = "Q2"
    assert again.standings()["quali_overrides"] == {}, "a correction belongs to its segment"
    again.set_quali("rc:Anna", "B", 80000)
    ctx["segment"] = "Q1"
    assert again.standings()["quali_overrides"] == {"A": 91000}, again.standings()["quali_overrides"]
    for bad in ({"ms": 0}, {"ms": 10**8}, {"ms": "1:30"}, {"ms": True}):
        try:
            again.set_quali("rc:Anna", "A", **bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} must be refused")
    full = {"qualifying": {"Q1": {f"E{i}": 90000 for i in range(dr.MAX_QUALI)}}}
    dr._write_json(dr._actions_path_for(path), full)
    try:
        again.set_quali("rc:Anna", "A-new", 90000)
    except ValueError:
        pass  # refused, as it must be
    else:
        raise AssertionError("a full list refuses instead of claiming success")
    dr.clear_actions(os.path.dirname(path))
    assert dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                      multi_lobby=lambda: False).standings()["quali_overrides"] == {}


def _lap_service(conns, path=None, requests=()):
    ctx = {"roster": ROSTER_X, "stint": "Q1", "remaining": None, "mode": "qualifying",
           "segment": "Q1", "connections": conns}
    path = path or os.path.join(tempfile.mkdtemp(), "driver-race.json")
    wall = [1000.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, context=lambda: ctx, wall=lambda: wall[0])
    svc.use_requests(lambda: list(requests))
    return svc, ctx, wall, path


def _quali_rows(svc):
    return {r["entry"]: (r["best_ms"], r["last_lap_ms"]) for r in svc.standings()["qualifying"]}


def t_race_control_adds_a_qualifying_lap_for_an_entry_without_a_sender():
    svc, ctx, wall, path = _lap_service([])
    svc.add_quali_lap("rc:Anna", "X", 91000)
    row = svc.standings()["qualifying"][0]
    assert (row["entry"], row["number"], row["team"], row["best_ms"], row["last_lap_ms"], row["gap_ms"]) == \
        ("X", "9", "Grey Team", 91000, 91000, 0), f"an added lap is the last and the best lap: {row}"
    assert row["lap_fresh"] is True, "the tower flashes the lap of a row it has not seen yet"
    wall[0] += 6
    assert svc.standings()["qualifying"][0]["lap_fresh"] is False, "after the league's lap seconds it is old"
    wall[0] += 100
    svc.add_quali_lap("rc:Anna", "X", 92000)
    assert _quali_rows(svc) == {"X": (91000, 92000)}, "a slower lap is the last lap, the best stays"
    wall[0] += 100
    svc.add_quali_lap("rc:Anna", "X", 90500)
    assert _quali_rows(svc) == {"X": (90500, 90500)}, "a faster one is both"
    assert svc.standings()["quali_laps"] == {"X": {"best": 90500, "last": 90500, "ts": 1206.0}}, \
        svc.standings()["quali_laps"]
    assert [(r["action"], r["entry"], r["ms"]) for r in _audit(path) if r["action"] == "quali_lap"] == [
        ("quali_lap", "X", 91000), ("quali_lap", "X", 92000), ("quali_lap", "X", 90500)], "each lap is audited"
    svc.tick()
    pub = dr.public_view(svc.dashboard())["qualifying"][0]
    assert pub["last_lap_ms"] == 90500 and "lap_fresh" not in pub, f"the public page gets the lap, not the flag: {pub}"
    full = {"quali_laps": {"Q1": {f"E{i}": {"best": 90000, "last": 90000, "ts": 1.0} for i in range(dr.MAX_QUALI)}}}
    keep = dr._read_json(dr._actions_path_for(path))
    dr._write_json(dr._actions_path_for(path), full)
    try:
        svc.add_quali_lap("rc:Anna", "X", 90000)
    except ValueError:
        pass  # refused, as it must be
    else:
        raise AssertionError("a full list refuses instead of claiming success")
    svc.add_quali_lap("rc:Anna", "E0", 89000)
    dr._write_json(dr._actions_path_for(path), keep)
    again, _ctx, _wall, _p = _lap_service([], path)
    assert _quali_rows(again) == {"X": (90500, 90500)}, "added laps survive a restart"
    ctx["segment"] = "Q2"
    assert _quali_rows(svc) == {} and svc.standings()["quali_laps"] == {}, "an added lap belongs to its segment"
    ctx["segment"] = "Q1"
    for bad in (0, -1, 10**8, "1:30", True, None):
        try:
            svc.add_quali_lap("rc:Anna", "X", bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} must be refused")
    svc.reset("rc:Anna")
    assert _quali_rows(svc) == {"X": (90500, 90500)}, "a race reset keeps them"
    dr.clear_actions(os.path.dirname(path))
    assert _quali_rows(svc) == {}, "a fresh event drops them"


def t_an_entry_without_a_sender_ranks_in_its_class():
    conns = [{"entry": "A", "segment": "Q1", "name": "a", "latest": {"best_ms": 90000}}]
    ctx = {"roster": QUALI_CLASSES, "stint": "Q1", "remaining": None, "mode": "qualifying",
           "segment": "Q1", "connections": conns}
    svc, _clock, _path = _dash_service(ctx)
    svc.add_quali_lap("rc:Anna", "C", 90400)
    svc.set_quali("rc:Anna", "B", 95000)
    svc.add_quali_lap("rc:Anna", "D", 94000)
    st = svc.standings()
    got = [(r["entry"], r["class"], r["class_pos"], r["class_gap_ms"], r["class_interval_ms"]) for r in st["qualifying"]]
    assert got == [("A", "GT3", 1, 0, None), ("C", "GT3", 2, 400, 400), ("D", "GT4", 1, 0, None),
                   ("B", "GT4", 2, 1000, 1000)], f"entries without a sender rank in their class: {got}"
    assert [c["name"] for c in st["quali_classes"]] == ["GT3", "GT4"], st["quali_classes"]


def t_an_added_lap_and_gt7_laps_count_together():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "last_ms": 90500}}]
    svc, _ctx, wall, path = _lap_service(conns)
    assert svc.standings()["qualifying"][0]["lap_fresh"] is False, "a lap GT7 sent before the relay saw it is old"
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 91500)
    assert _quali_rows(svc)["A"] == (90500, 91500), "an added lap after GT7's is the last lap"
    wall[0] += 10
    conns[0]["latest"] = {"best_ms": 90500, "last_ms": 92000}
    assert _quali_rows(svc)["A"] == (90500, 92000), "a new GT7 lap after it is the last lap again"
    assert svc.standings()["qualifying"][0]["lap_fresh"] is True, "and it is fresh"
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 90000)
    assert _quali_rows(svc)["A"] == (90000, 90000), "the faster of GT7's and the added laps is the best"
    conns[0]["latest"] = {"best_ms": 89000, "last_ms": 89000}
    wall[0] += 10
    assert _quali_rows(svc)["A"] == (89000, 89000), "GT7 keeps counting"


def _restarted(path, latest):
    svc, _c, wall, _p = _lap_service([{"entry": "A", "segment": "Q1", "name": "Max", "latest": latest}], path)
    wall[0] = 5000.0
    return svc


def t_the_newer_of_an_added_and_a_gt7_lap_stays_the_last_after_a_restart():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "last_ms": 90500}}]
    svc, _ctx, wall, path = _lap_service(conns)
    svc.standings()
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 91500)
    assert _quali_rows(_restarted(path, conns[0]["latest"]))["A"] == (90500, 91500), \
        "a lap added after GT7's stays the last lap"
    wall[0] += 10
    conns[0]["latest"] = {"best_ms": 90500, "last_ms": 92000}
    svc.standings()
    again = _restarted(path, conns[0]["latest"])
    assert _quali_rows(again)["A"] == (90500, 92000), "a GT7 lap after the added one stays the last lap"
    assert again.standings()["qualifying"][0]["lap_fresh"] is False, "and it is no new lap"
    moved = _restarted(path, {"best_ms": 90500, "last_ms": 93000})
    assert _quali_rows(moved)["A"] == (90500, 93000), "a GT7 lap driven while the relay was down is newer"
    assert moved.standings()["qualifying"][0]["lap_fresh"] is False, "and old"


def t_set_delete_and_gt7_time_work_with_added_laps():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500, "last_ms": 90500}}]
    svc, _ctx, wall, _path = _lap_service(conns)
    svc.set_quali("rc:Anna", "A", 91000)
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 91200)
    assert _quali_rows(svc)["A"] == (91000, 91200), "a set time stays the best against a slower added lap"
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 90800)
    assert _quali_rows(svc)["A"] == (90800, 90800) and svc.standings()["quali_overrides"] == {"A": 90800}, \
        "a faster added lap replaces the set time"
    svc.set_quali("rc:Anna", "A", None)
    assert _quali_rows(svc)["A"] == (None, 90800), "a deleted time leaves the last lap"
    wall[0] += 10
    svc.add_quali_lap("rc:Anna", "A", 91100)
    assert _quali_rows(svc)["A"] == (91100, 91100), "a lap added after the delete is the best"
    svc.set_quali("rc:Anna", "A", clear=True)
    assert _quali_rows(svc)["A"] == (90500, 90500) and svc.standings()["quali_laps"] == {}, \
        "GT7 time drops the correction and the added laps"
    svc.add_quali_lap("rc:Anna", "X", 95000)
    svc.set_quali("rc:Anna", "X", clear=True)
    assert "X" not in _quali_rows(svc), "an entry without a sender then has no row"


def t_an_approved_driver_who_never_sent_names_the_row():
    reqs = [{"conn": "c1", "entry": "X", "segment": None, "name": "Lea", "status": "approved", "ts": 1.0,
             "decided": 2.0, "disconnected": False},
            {"conn": "c2", "entry": "X", "segment": "Q1", "name": "Kim", "status": "approved", "ts": 1.5,
             "decided": 3.0, "disconnected": False},
            {"conn": "c3", "entry": "X", "segment": "Q2", "name": "Bo", "status": "approved", "ts": 2.0,
             "decided": 4.0, "disconnected": False},
            {"conn": "c4", "entry": "X", "segment": None, "name": "Ned", "status": "pending", "ts": 5.0,
             "decided": None, "disconnected": False},
            {"conn": "c6", "entry": "X", "segment": "Q1", "name": "Zed", "status": "approved", "ts": 6.0,
             "decided": 9.0, "disconnected": True},
            {"conn": "c5", "entry": "B", "segment": None, "name": "Ann", "status": "rejected", "ts": 1.0,
             "decided": 2.0, "disconnected": False}]
    svc, _ctx, _wall, _path = _lap_service([], requests=reqs)
    svc.add_quali_lap("rc:Anna", "X", 91000)
    svc.add_quali_lap("rc:Anna", "B", 92000)
    names = {r["entry"]: r["driver"] for r in svc.standings()["qualifying"]}
    assert names == {"X": "Kim", "B": ""}, \
        f"the latest approved request of the segment names it; pending, rejected and disconnected ones never do: {names}"
    svc.set_driver_name("rc:Anna", "B", "Ann B")
    svc.set_driver_name("rc:Anna", "X", "Lea X")
    names = {r["entry"]: r["driver"] for r in svc.standings()["qualifying"]}
    assert names == {"X": "Lea X", "B": "Ann B"}, f"the no-sender name override applies: {names}"
    svc.set_driver_name("rc:Anna", "X", "Kim X", driver="Kim")
    assert {r["entry"]: r["driver"] for r in svc.standings()["qualifying"]}["X"] == "Kim X", \
        "the override of the registered driver wins"


def t_the_approved_driver_of_the_stint_names_a_race_row_without_a_sender():
    def req(conn, entry, segment, name, status="approved", decided=1.0, disconnected=False):
        return {"conn": conn, "entry": entry, "segment": segment, "name": name, "status": status,
                "ts": 1.0, "decided": decided, "disconnected": disconnected}
    reqs = [req("c1", "X", None, "Lea", decided=2.0), req("c2", "X", "Stint 1", "Kim", decided=3.0),
            req("c3", "X", "Stint 2", "Bo", decided=4.0), req("c4", "A", None, "Max P"),
            req("c5", "A", "Stint 1", "Ned", status="pending", decided=None),
            req("c6", "B", "Stint 1", "Zed", decided=9.0, disconnected=True),
            req("c7", "B", "Stint 1", "Vic", decided=4.0), req("c8", "B", None, "Uli", decided=5.0)]
    ctx = {"roster": ROSTER_X, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx, multi=True)
    svc.use_requests(lambda: list(reqs))

    def names(rows):
        return {r["entry"]: r["driver"] for r in rows}
    svc.tick()
    d = svc.dashboard()
    assert d["grid"] and names(d["entries"]) == {"A": "Max P", "B": "Uli", "X": "Kim"}, \
        f"the starting grid shows the latest approved driver of the stint or of every stint: {d['entries']}"
    on_air = live_timing.view(d)
    assert on_air["phase"] == "grid" and {r["number"]: r["driver"] for r in on_air["rows"]} == \
        {"1": "Max P", "2": "Uli", "9": "Kim"}, \
        f"the on-air Starting Grid names them: {on_air['rows']}"
    assert names(dr.public_view(d)["entries"])["X"] == "Kim", "the public timing names them too"
    st = svc.standings()
    assert names(st["entries"]) == {"A": "Max P", "B": "Uli", "X": "Kim"}, f"the desks too: {names(st['entries'])}"
    assert all(r["driver_registered"] == "" for r in st["entries"]), "no sender registered yet"
    ctx["stint"] = "Stint 2"
    assert names(svc.standings()["entries"]) == {"A": "Max P", "B": "Uli", "X": "Bo"}, \
        "the next stint names its own driver"
    ctx["stint"] = "Stint 3"
    assert names(svc.standings()["entries"])["X"] == "Lea", "a registration without a stint counts for every stint"
    ctx["stint"] = "Stint 2"
    svc.set_driver_name("rc:Anna", "X", "Bo N")
    assert names(svc.standings()["entries"])["X"] == "Bo N", "the no-sender name override applies"
    svc.set_driver_name("rc:Anna", "X", "Bo R", driver="Bo")
    assert names(svc.standings()["entries"])["X"] == "Bo R", "the override of the approved driver wins"
    _feed(svc, clock, "A", "a", -20.0, 1.0)
    assert names(svc.standings()["entries"])["A"] == "Max A", "a sending car shows its sender's name"


def t_the_crew_sets_a_tyre_compound_that_outlives_a_driver_change():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, path = _dash_service(ctx)
    _feed(svc, clock, "A", "a", -20.0, 2.0)
    svc.set_compound("rc:Anna", "A", "RS")
    clock[0] = 2.5
    svc.set_compound("director:Ben", "A", "RM")                  # the later change wins
    svc.tick()
    row = svc.dashboard()["entries"][0]
    assert row["compound"] == "RM", row
    assert svc.standings()["compounds"]["A"]["who"] == "director:Ben", svc.standings()["compounds"]
    _feed(svc, clock, "A", "a2", 100.0, 4.0)                     # another sender drives on
    svc.tick()
    assert svc.dashboard()["entries"][0]["compound"] == "RM", "a driver change keeps the tyres"
    ctx.update(mode="qualifying", segment="Q1",
               connections=[{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90000}}])
    svc.tick()
    assert svc.dashboard()["qualifying"][0]["compound"] == "RM", "qualifying shows it too"
    svc.set_compound("rc:Anna", " A ", "RH")
    assert set(svc.standings()["compounds"]) == {"A"}, "entry names are stripped"
    svc.set_compound("rc:Anna", "A", None)
    svc.tick()
    assert svc.dashboard()["qualifying"][0]["compound"] is None, "no compound shows none"
    for bad in ("XX", "rs", 3):
        try:
            svc.set_compound("rc:Anna", "A", bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} is no compound")
    svc.set_settings({"show_compound": False, "show_fuel": False})
    svc.tick()
    assert svc.dashboard()["show"] == {"compound": False, "fuel": False, "last_lap_s": 5}, svc.dashboard()["show"]
    again, _c, _p = _dash_service(ctx, path)
    svc.set_compound("rc:Anna", "A", "W")
    assert again.standings()["compounds"]["A"]["code"] == "W", "it survives a restart"
    dr.clear_actions(os.path.dirname(path))
    assert again.standings()["compounds"] == {}, "the next event starts without compounds"


def t_tyre_sets_count_for_the_crew_and_survive_a_relay_restart_but_not_a_race_reset():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, path = _dash_service(ctx)
    svc.set_compound("rc:Anna", "A", "RM")
    _feed(svc, clock, "A", "a", -20.0, 3.0)
    svc.tick()
    assert svc.standings()["tyre_sets"]["A"]["text"] == "RM 1", svc.standings()["tyre_sets"]
    svc._current()._entries["A"].tyre_log.append("box")
    svc.tick()
    pending = svc.standings()["tyre_sets"]["A"]["pending"]
    assert pending == [{"index": 1, "kind": "stop", "code": None}], f"the stop waits for Race Control: {pending}"
    svc.decide_tyres("rc:Anna", "A", 1, True, "RH")
    svc.tick()
    assert svc.dashboard()["entries"][0]["tyre_sets"] == "RM 1 · RH 1", svc.dashboard()["entries"][0]
    assert "tyre_sets" not in dr.public_view(svc.dashboard())["entries"][0], "the public timing carries no sets"
    with open(dr.audit_path_for(path), encoding="utf-8") as fh:
        assert any(json.loads(line)["action"] == "tyre_set" for line in fh), "the decision is audited"
    again, _c, _p = _dash_service(ctx, path)
    assert again.standings()["tyre_sets"]["A"]["text"] == "RM 1 · RH 1", "the sets survive a relay restart"
    again.reset("rc:Anna")
    assert again.standings()["tyre_sets"] == {}, "a race reset starts the sets over"


def t_a_compound_entered_during_a_dc_waits_for_the_rejoin_set():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    svc.set_compound("rc:Anna", "B", "RH")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    svc.tick()
    sid = next(e["id"] for e in svc.recording_status()["events"] if e["entry"] == "B")
    svc.recording_decide("rc:Cy", sid, "confirm")
    svc.tick()
    assert _row_of(svc.standings()["entries"], "B")["status"] == "dc", svc.standings()["entries"]
    svc.set_compound("rc:Anna", "B", "RM")
    assert svc.standings()["tyre_sets"]["B"]["text"] == "RH 1", \
        f"the DC used up the RH set: {svc.standings()['tyre_sets']['B']}"
    svc._current()._entries["B"].tyre_log.append("change")
    svc.tick()
    assert svc.standings()["tyre_sets"]["B"]["sets"] == {"RM": 1, "RH": 1}, \
        f"the rejoin is a new set under RM: {svc.standings()['tyre_sets']['B']}"


def t_a_restart_set_to_same_set_counts_none():
    ctx = {"roster": ROSTER, "stint": "Stint 1", "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_compound("rc:Anna", "A", "RM")
    _feed(svc, clock, "A", "a", -20.0, 3.0)
    svc.tick()
    svc.red_flag("rc:Anna")
    crash = svc._current().crash
    assert svc.standings()["tyre_restart"] == {"crash": crash, "new": True}, "a new set is the default"
    svc.set_restart_tyres("rc:Anna", False, crash)
    for bad in ((None, crash), (False, crash + 1)):
        try:
            svc.set_restart_tyres("rc:Anna", *bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} is refused")
    svc._current()._entries["A"].tyre_log.append("restart")
    svc.tick()
    assert svc.standings()["tyre_sets"]["A"]["text"] == "RM 1", "the same set counts no set at the restart"


def t_the_public_view_is_timing_only_and_ignores_the_obs_switches():
    snap = {"v": 1, "mode": "race", "stint": "Stint 2", "remaining": 600, "track": "good",
            "track_name": "Suzuka", "visible": False, "show": {"compound": False, "fuel": True},
            "state": "racing", "red_flag": False, "lap": {"leader": 3, "count": 10},
            "fastest": {"entry": "A", "driver": "Max", "team": "", "ms": 61000},
            "entries": [{"pos": 1, "entry": "A", "number": "1", "driver": "Max", "team": "",
                         "color": "#c00", "text_color": "#fff", "laps": 2, "stint_laps": 2,
                         "gap_s": 0, "interval_s": None, "lapped": 0, "status": "racing",
                         "pit_stops": 0, "last_lap_ms": 61000, "fuel_l": 40.0, "finished": False,
                         "x": 1.0, "z": 2.0, "compound": "RS"}]}
    pub = dr.public_view(snap)
    row = pub["entries"][0]
    assert row["compound"] == "RS" and row["fuel_l"] == 40.0, "the OBS switches never hide public columns"
    assert "x" not in row and "z" not in row and "visible" not in pub and "track" not in pub, pub
    assert "show" not in pub, "the public page gets no OBS switches to follow"
    assert pub["fastest"] == {"entry": "A", "driver": "Max", "team": "", "ms": 61000}
    quali = dr.public_view({"v": 1, "mode": "qualifying", "show": {"compound": True, "fuel": True},
                            "qualifying": [{"pos": 1, "entry": "A", "number": "1", "driver": "Max",
                                            "team": "", "color": "", "text_color": "", "best_ms": 90000,
                                            "gap_ms": 0, "interval_ms": None, "last_lap_ms": 90000,
                                            "class": "GT3", "class_pos": 1, "class_gap_ms": 0,
                                            "class_interval_ms": None, "class_color": "#f00",
                                            "compound": None, "conn": "leak", "latest": {"x": 1}}]})
    assert quali["qualifying"][0] == {"pos": 1, "entry": "A", "number": "1", "driver": "Max", "team": "",
                                      "color": "", "text_color": "", "best_ms": 90000, "gap_ms": 0,
                                      "interval_ms": None, "last_lap_ms": 90000, "class": "GT3",
                                      "class_pos": 1, "class_gap_ms": 0, "class_interval_ms": None,
                                      "class_color": "#f00", "compound": None}, \
        f"qualifying viewers get best lap, gap, interval, last lap and class, nothing else: {quali}"
    assert dr.public_view(None) == {"v": 1, "mode": "race", "entries": []}


def t_viewer_rows_carry_the_brand_key_and_name():
    roster = {"A": {"number": "1", "brandKey": "bmw", "brandName": "BMW M4 GT3"},
              "B": {"number": "2", "brandKey": "../etc", "brandName": "Odd"},
              "C": {"number": "3"}}
    rows = [dr._viewer_entry({"entry": e, "driver": "Max"}, roster) for e in ("A", "B", "C", "Z")]
    assert (rows[0]["brand"], rows[0]["brand_name"]) == ("bmw", "BMW M4 GT3"), rows[0]
    assert rows[1]["brand"] == "", f"a key outside the asset-key charset never reaches a page: {rows[1]}"
    assert rows[2]["brand"] == "" and rows[2]["brand_name"] == "", rows[2]
    assert rows[3]["brand"] == "", "an entry missing from the roster has no brand"
    pub = dr.public_view({"v": 1, "mode": "race", "entries": [dict(rows[0], pos=1)]})
    assert pub["entries"][0]["brand"] == "bmw" and pub["entries"][0]["brand_name"] == "BMW M4 GT3", \
        f"the public page shows the logo too: {pub}"


def t_the_public_view_names_a_brand_only_with_a_logo():
    rows = [{"entry": "A", "brand": "bmw", "brand_name": "BMW"}, {"entry": "B", "brand": "ghost", "brand_name": "G"}]
    for key in ("entries", "qualifying"):
        view = {"v": 1, key: [dict(r) for r in rows]}
        out = dr.public_brands(view, lambda k: k == "bmw")
        assert [r["brand"] for r in out[key]] == ["bmw", ""], \
            f"a brand without a logo would make every viewer ask for it again: {out}"
        assert out[key][1]["brand_name"] == "G" and view[key][1]["brand"] == "ghost", out


def t_the_desk_standings_carry_each_entrys_brand():
    st = {"state": "racing", "entries": [{"entry": "A", "laps": 1}, {"entry": "Z", "laps": 0}]}
    out = dr.with_brands(st, {"A": {"brandKey": "bmw", "brandName": "BMW", "number": "7",
                                    "bgColor": "#c00000", "textColor": "#fff"}})
    assert [(e["brand"], e["brand_name"]) for e in out["entries"]] == [("bmw", "BMW"), ("", "")], out
    assert [(e["number"], e["color"], e["text_color"]) for e in out["entries"]] == \
        [("7", "#c00000", "#fff"), ("", "", "")], f"the desk's map labels each car as the overlay does: {out}"
    assert "brand" not in st["entries"][0], "the standings themselves stay untouched"


def t_public_view_has_no_exact_gaps():
    snap = {"v": 1, "mode": "race", "show": {"compound": True, "fuel": True},
            "entries": [{"entry": "A", "gap_s": 1.0, "gap_time_s": 61.0, "interval_time_s": 61.0,
                         "quiet_s": 0.2, "in_box": False}]}
    row = dr.public_view(snap)["entries"][0]
    assert row["gap_s"] == 1.0 and not {"gap_time_s", "interval_time_s", "quiet_s", "in_box"} & set(row), row


def _recording_service(enabled=lambda: True, context=None):
    d = tempfile.mkdtemp()
    wall = [1000.0]
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: wall[0],
                     enabled=enabled, wall=lambda: wall[0], recording_dir=d, context=context)
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -5, 1))
    svc.open_recording()
    return svc, wall, d


WRITER_WAIT_S = 60.0   # sqlite commits on a Windows runner can take seconds for a whole race


def _flush(svc):
    assert svc._recorder()._writer.flush(WRITER_WAIT_S), "the recording writer finished its queue"


def t_tick_hands_the_viewer_classes_to_the_recorder():
    svc, _wall, _d = _recording_service()
    seen = []
    svc._viewer = lambda ctx: {"classes": [{"name": "GT3"}], "entries": []}
    svc._observe = lambda standings, classes=None, **_kw: seen.append(classes)
    svc.tick()
    assert seen == [[{"name": "GT3"}]], seen


def t_tick_records_which_safety_car_is_out():
    svc, wall, _d = _recording_service()
    seen = []
    svc._observe = lambda standings, classes=None, **_kw: seen.append(standings.get("safety_car"))
    svc.tick()
    svc.safety_car("race_control:Anna", True, ("chip",), kind="vsc")
    wall[0] += 1
    svc.tick()
    assert seen[0] is None and seen[1]["kind"] == "vsc", f"the recorder sees the Safety Car state: {seen}"


def t_tick_records_each_timed_lap_in_wall_time():
    d = tempfile.mkdtemp()
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: 50.0,
                     wall=lambda: 1000.0, recording_dir=d)
    svc.open_recording()
    svc._current().take_laps = lambda now=None: [{"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 40.0}]
    svc.tick()
    _flush(svc)
    laps = dr.race_recording.read_recording(svc._recorder()._store.path)["laps"]
    assert laps == [{"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 990.0}], laps


def t_laps_of_a_race_that_is_rebuilt_still_reach_the_recording():
    d = tempfile.mkdtemp()
    pick = [{"id": "good"}]
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: pick[0],
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: 50.0,
                     wall=lambda: 1000.0, recording_dir=d)
    svc.open_recording()
    old = svc._current()
    old.take_laps = lambda now=None: [{"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 40.0}]
    pick[0] = {"id": "other"}
    svc.tick()
    _flush(svc)
    assert svc._current() is not old, "the pick change rebuilt the race"
    laps = dr.race_recording.read_recording(svc._recorder()._store.path)["laps"]
    assert [x["ms"] for x in laps] == [61234], f"the old race's laps are drained before it is replaced: {laps}"


def t_a_new_event_keeps_the_old_races_laps_out_of_the_new_recording():
    svc, wall, d = _recording_service()
    lap = {"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 990.0}
    svc._current().take_laps = lambda now=None: [dict(lap)]
    svc.reset()
    svc._current().take_laps = lambda now=None: [dict(lap, ms=62000)]
    old = svc._recorder()._store.path
    svc.new_event()
    wall[0] += 5
    svc.tick()
    _flush(svc)
    new = svc._recorder()._store.path
    assert new != old, "the new event opened a new recording"
    assert dr.race_recording.read_recording(new)["laps"] == [], "no lap of the old event lands in the new recording"
    got = sorted(x["ms"] for x in dr.race_recording.read_recording(old)["laps"])
    assert got == [61234, 62000], f"the old event's laps stay with its own recording: {got}"


def t_recording_flush_writes_every_held_lap_now():
    svc, _wall, _d = _recording_service()
    held = [{"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 990.0}]
    svc._current().take_laps = lambda now=None: [dict(x) for x in held] if now is None else []
    svc.tick()
    _flush(svc)
    path = svc._recorder()._store.path
    assert dr.race_recording.read_recording(path)["laps"] == [], "the tick keeps a lap waiting for its verdict"
    svc.recording_flush()
    laps = dr.race_recording.read_recording(path)["laps"]
    assert [x["ms"] for x in laps] == [61234], f"the flush writes the held lap without its verdict: {laps}"


def t_laps_taken_before_a_new_event_reach_their_own_recording():
    svc, wall, _d = _recording_service()
    old = svc._recorder()._store.path
    held = [[{"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 990.0}]]
    svc._current().take_laps = lambda now=None: held.pop() if held else []
    observe = svc._observe

    def late(*a, **kw):
        svc.new_event()                    # lands between the take and the write
        return observe(*a, **kw)
    svc._observe = late
    svc.tick()
    svc._observe = observe
    assert [x["ms"] for x in dr.race_recording.read_recording(old)["laps"]] == [61234], \
        "the laps of the old event's tick stay with its recording"
    _flush(svc)
    assert dr.race_recording.read_recording(svc._recorder()._store.path)["laps"] == [], "and never reach the new one"


def t_recording_flush_reports_what_it_could_not_write():
    svc, _wall, _d = _recording_service()
    assert svc.recording_flush() == {"ok": True}, "a flush that went through"
    rec = svc._recorder()
    lap = {"entry": "A", "driver": "Max", "ms": 61234, "lap": 3, "t": 990.0}
    svc._current().take_laps = lambda now=None: [dict(lap)]
    put, rec._writer.put = rec._writer.put, lambda fn: False
    got = svc.recording_flush()
    assert got["ok"] is False and "dropped" in got["error"], f"a dropped lap is no success: {got}"
    rec._writer.put = put
    flush, rec._writer.flush = rec._writer.flush, lambda timeout=5.0: False
    got = svc.recording_flush()
    assert got["ok"] is False and "in time" in got["error"], f"a flush that timed out says so: {got}"
    rec._writer.flush = flush
    rec._writer.stop()
    assert svc.recording_flush()["ok"] is False, "a stopped writer is no success"


def t_a_new_event_survives_a_recorder_that_cannot_take_the_old_laps():
    svc, _wall, _d = _recording_service()
    rec = svc._recorder()
    svc._current().take_laps = lambda now=None: [{"entry": "A", "driver": "Max", "ms": 1, "lap": 1, "t": 990.0}]

    def broken(_laps):
        raise RuntimeError("disk gone")
    rec.add_laps = broken
    svc.new_event()
    assert svc._rec is not rec, "the new event went through"


def t_tick_records_in_race_mode_only():
    mode = ["race"]
    svc, wall, _d = _recording_service(enabled=lambda: mode[0] == "race")
    svc.recording_start("pit")
    svc.tick()
    _flush(svc)
    assert svc.recording_status()["span"] is not None, "race mode: tick records a sample"
    mode[0] = "qualifying"
    wall[0] += 5
    svc.tick()
    _flush(svc)
    span = svc.recording_status()["span"]
    assert span[0] == span[1] == 1000.0, f"qualifying mode records nothing: {span}"
    assert svc.recording_at(1000.0)["rows"][0]["entry"] == "A"
    assert svc.recording_csv()[0][0] == "time_utc"


def t_under_the_red_flag_viewers_get_positions_only_and_the_desks_the_gaps():
    from test_race_distance import Car, L, _drive
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    clock[0] = _drive(race, [a, b], [50, 50], 0.0, 40) + 10
    svc.red_flag("rc:Anna")
    svc._shown_lap = lambda *_a: {"entry": "A", "ms": 102300}       # a fastest lap is set
    view = svc._viewer({"roster": {}})
    rows = {r["entry"]: r for r in view["entries"]}
    assert view["red_flag"] and [r["entry"] for r in view["entries"]] == ["A", "B"], view
    for r in rows.values():
        assert all(r[k] is None for k in ("gap_s", "interval_s", "last_lap_ms", "fuel_l", "compound", "x", "z")) \
            and r["status"] == "red_flag" and r["lapped"] == 0, f"positions only on air: {r}"
    assert view["fastest"] is None, "no lap time on air under the red flag"
    desk = {e["entry"]: e for e in svc.standings()["entries"]}
    assert desk["B"]["gap_time_s"] is not None, f"the desks keep the frozen gap: {desk['B']}"
    pub = dr.public_view(view)
    assert all(r.get("gap_s") is None and r.get("fuel_l") is None for r in pub["entries"]), pub["entries"]


def t_under_the_red_flag_the_tower_and_the_desks_follow_race_controls_order():
    from test_race_distance import Car, L, _drive
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    clock[0] = _drive(race, [a, b], [50, 50], 0.0, 40) + 10
    svc.red_flag("rc:Anna")
    desk = svc.standings()
    assert [e["entry"] for e in desk["entries"]] == ["A", "B"], "before a swap the distance ranks"
    race.set_restart_order(["B", "A"], desk["restart"]["rev"])
    assert [e["entry"] for e in svc.standings()["entries"]] == ["B", "A"], "the desks' race table"
    view = svc._viewer({"roster": {}})
    assert [(r["entry"], r["pos"]) for r in view["entries"]] == [("B", 1), ("A", 2)], \
        f"the tower shows the grid Race Control sends: {view['entries']}"
    assert [r["entry"] for r in dr.public_view(view)["entries"]] == ["B", "A"], "the public timing too"


def t_under_the_red_flag_a_slot_without_a_sender_shows_no_gaps_either():
    from test_race_distance import Car, L, _drive
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    clock[0] = _drive(race, [a, b], [50, 50], 0.0, 40) + 10
    svc.red_flag("rc:Anna")
    real = race.standings

    def standings(now):
        st = real(now)
        st["entries"][1] = dict(st["entries"][1], status="no_sender", gap_s=2.0, interval_s=2.0)
        return st
    race.standings = standings
    row = svc._viewer({"roster": {}})["entries"][1]
    assert row["status"] == "no_sender" and row["gap_s"] is None and row["interval_s"] is None, row


def t_under_the_red_flag_a_classified_car_keeps_its_result_and_a_dnf_its_tyre_goes():
    from test_race_distance import Car, L, _drive
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    clock[0] = _drive(race, [a, b], [50, 50], 0.0, 40) + 10
    real = race.standings

    def standings(now):
        st = real(now)
        st["entries"][0] = dict(st["entries"][0], finished=True, gap_s=0.0)
        st["entries"][1] = dict(st["entries"][1], status="retired", last_lap_ms=101234)
        return st
    svc.red_flag("rc:Anna")
    race.standings = standings
    rows = svc._viewer({"roster": {}})["entries"]
    assert rows[0]["finished"] and rows[0]["gap_s"] == 0.0 and rows[0]["status"] != "red_flag", rows[0]
    assert rows[1]["status"] == "retired" and rows[1]["last_lap_ms"] is None and rows[1]["compound"] is None, rows[1]
    race.best_laps = lambda: {"A": 62700, "B": 62800}                  # both drove a best lap
    svc.tick()
    live = svc.live()["entries"]
    assert live[1]["best_ms"] is None, f"the league's live state gets the order only too: {live[1]}"


def _two_cars_with_counted_laps():
    from test_race_distance import Car, _drive
    svc, clock, _path, _league = _ctl()
    race = svc._current()
    a, b = Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115)
    clock[0] = _drive(race, [a, b], [50, 50], 0.0, 40) + 10
    race._entries["A"].counted = [{"ms": 119800}, {"ms": 118412}]
    svc.tick()
    return svc, race


def t_the_dashboard_rows_carry_each_cars_best_lap():
    svc, _race = _two_cars_with_counted_laps()
    rows = {r["entry"]: r for r in svc.dashboard()["entries"]}
    assert rows["A"]["best_lap_ms"] == 118412, f"the fastest of A's counted laps: {rows['A']}"
    assert rows["B"]["best_lap_ms"] is None, f"no counted lap, no best lap: {rows['B']}"


def t_the_best_lap_hides_under_the_red_flag_like_the_gaps():
    svc, race = _two_cars_with_counted_laps()
    race._entries["B"].counted = [{"ms": 120500}]
    real = race.standings

    def standings(now):
        st = real(now)
        st["entries"][1] = dict(st["entries"][1], status="retired")
        return st
    race.standings = standings
    svc.red_flag("tailnet")
    svc.tick()
    rows = {r["entry"]: r for r in svc.newest()["entries"]}
    assert rows["A"]["best_lap_ms"] is None, f"positions only under the red flag: {rows['A']}"
    assert rows["B"]["best_lap_ms"] is None, f"a retired car shows no lap time either: {rows['B']}"


def t_under_the_red_flag_a_classified_car_keeps_its_best_lap():
    svc, race = _two_cars_with_counted_laps()
    real = race.standings

    def standings(now):
        st = real(now)
        st["entries"][0] = dict(st["entries"][0], finished=True)
        return st
    race.standings = standings
    svc.red_flag("tailnet")
    row = svc._viewer({"roster": {}})["entries"][0]
    assert row["entry"] == "A" and row["best_lap_ms"] == 118412, f"a classified car keeps its result: {row}"


def t_the_public_view_does_not_gain_the_race_best_lap():
    svc, _race = _two_cars_with_counted_laps()
    out = dr.public_view(svc.newest())
    assert out["entries"] and all("best_lap_ms" not in r for r in out["entries"]), out["entries"][0]


def t_tick_hands_the_recording_a_red_flag_dated_by_the_silence():
    svc, wall, _d = _recording_service()
    svc.recording_start("pit")
    wall[0] += 2
    svc.red_flag("rc:Anna")
    wall[0] += 1
    svc.tick()
    flags = [e for e in svc.recording_status()["events"] if e.get("kind") == "red_flag"]
    assert len(flags) == 1 and flags[0]["last_packet"] == svc.standings()["red_flag"]["silent_wall"] \
        and flags[0]["last_packet"] is not None, f"the event the desk shows is dated by the silence: {flags}"


def t_a_crash_after_a_box_exit_before_the_release_is_its_own_red_flag_event():
    from test_race_distance import Car, _drive, _new_lobby
    svc, wall, _d = _recording_service()
    svc.recording_start("pit")
    race = svc._current()
    b, c = Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)
    wall[0] = _drive(race, [b, c], [50, 50], wall[0], 90)          # the formation lap, then racing
    svc.red_flag("rc:Anna")
    svc.tick()
    for car in (b, c):
        _new_lobby(car, L - 15)
    wall[0] = _drive(race, [b, c], [None, None], wall[0], 3)
    b.box = False
    wall[0] = _drive(race, [b, c], [40, None], wall[0], 5)
    question = svc.red_flag("rc:Anna")["crash_question"]
    svc.answer_crash("rc:Anna", "new", question["crash"])
    svc.tick()
    flags = sorted((e for e in svc.recording_status()["events"] if e.get("kind") == "red_flag"),
                   key=lambda e: e["id"])
    assert [e.get("crash") for e in flags] == [1, 2] and flags[0].get("ended_by") == "new crash", \
        f"the second crash opens its own event: {flags}"


def t_under_the_red_flag_a_confirmed_dc_keeps_its_label():
    svc, wall, _d = _recording_service()
    svc.recording_start("pit")
    rec = svc._recorder()
    rec._events[1] = {"id": 1, "entry": "A", "state": "confirmed"}
    rec._silent["A"] = 1
    wall[0] += 10
    svc.red_flag("rc:Anna")
    svc.tick()
    row = svc.dashboard()["entries"][0]
    assert row["status"] == "dc" and row["gap_s"] is None, f"DC stays DC, the gaps still go: {row}"


def t_a_confirmed_disconnect_reads_dc_on_the_dashboard_until_data_returns():
    svc, wall, _d = _recording_service()
    svc.recording_start("pit")
    rec = svc._recorder()
    rec._events[1] = {"id": 1, "entry": "A", "state": "suspected"}
    rec._silent["A"] = 1
    svc.tick()
    assert svc.dashboard()["entries"][0]["status"] == "no_data", "a suspicion alone is still No data"
    quiet = svc.dashboard()["entries"][0]
    assert quiet["x"] is not None and quiet["z"] is not None, "an open suspicion keeps its dot on the map"
    svc.recording_decide("Cy", 1, "confirm")
    wall[0] += 1
    svc.tick()
    assert svc.dashboard()["entries"][0]["status"] == "dc", svc.dashboard()["entries"][0]
    assert dr.public_view(svc.dashboard())["entries"][0]["status"] == "dc", "the public page names it too"
    assert svc.standings()["entries"][0]["status"] == "dc", "the desks name it too"
    for where, row in (("overlay and cockpit", svc.dashboard()["entries"][0]),
                       ("desks", svc.standings()["entries"][0])):
        assert (row["x"], row["z"]) == (None, None), f"a confirmed DC leaves the track map on the {where}: {row}"
    _flush(svc)
    assert svc.recording_at(wall[0])["rows"][0]["status"] == "dc", "the recording keeps DC for the snapshot and CSV"
    del rec._silent["A"]
    wall[0] += 1
    svc.tick()
    for where, back in (("overlay and cockpit", svc.dashboard()["entries"][0]),
                        ("desks", svc.standings()["entries"][0])):
        assert back["status"] != "dc" and back["x"] is not None, f"a returned car is back on the {where} map: {back}"

def t_a_new_event_on_a_running_relay_drops_every_action_and_rotates_the_recording():
    ctx = {"roster": ROSTER, "stint": "Q1", "remaining": None, "mode": "race", "segment": "Q1"}
    svc, wall, d = _recording_service(context=lambda: ctx)
    svc.set_compound("rc:Anna", "A", "RS")
    svc.set_quali("rc:Anna", "B", 90000)
    svc.correct("rc:Anna", "A", metres=10.0, reason="x")
    svc.retire("rc:Anna", "B", True)
    svc.set_fastest("rc:Anna", "A", "Max", 61000)
    svc.recording_start("pit")
    _flush(svc)
    old = svc._recorder()._store.path
    wall[0] += 5
    svc.new_event("tailnet")
    st = svc.standings()
    assert st["compounds"] == {} and st["quali_overrides"] == {}, \
        f"a new event drops tyres and qualifying too: {st['compounds']} {st['quali_overrides']}"
    assert dr._read_json(dr._actions_path_for(svc._path)) == {}, "the actions file is empty"
    assert all(e["correction_m"] == 0.0 and e["status"] != "retired" for e in st["entries"]), st["entries"]
    assert st.get("fastest") is None, st.get("fastest")
    assert svc._recorder()._store.path != old, "the next recording is a new file"
    assert os.path.exists(old), "the old recording stays on disk"
    assert _audit(svc._path)[-1]["action"] == "new_event", "the new event is audited"


def t_a_new_event_never_reopens_the_old_recording_or_takes_old_standings():
    import threading, time
    svc, wall, d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    svc.tick()
    _flush(svc)
    old = svc._recorder()._store.path
    assert svc._snapshots, "the tick kept a delayed viewer frame"
    stale = svc.standings()
    epoch = svc._event_epoch
    real_rotate, seen = dr.race_recording.rotate, []

    def rotate(runtime_dir):
        racer = threading.Thread(target=lambda: seen.append(svc._recorder()._store.path), daemon=True)
        racer.start()
        racer.join(0.3)       # a racer that is not blocked opens a recording right now
        real_rotate(runtime_dir)
    dr.race_recording.rotate = rotate
    try:
        wall[0] += 5
        svc.new_event("tailnet")
    finally:
        dr.race_recording.rotate = real_rotate
    deadline = time.monotonic() + 2
    while not seen and time.monotonic() < deadline:
        time.sleep(0.01)
    assert seen and seen[0] != old, f"a recorder opened during the swap is a new file: {seen} {old}"
    assert svc._recorder()._store.path != old, "the new event records into a new file"
    assert not svc._snapshots, "the last event's delayed viewer frames go with it"
    svc._observe(stale, None, epoch=epoch)
    _flush(svc)
    assert svc._recorder()._store.span() is None, "standings read before the new event are dropped"


def t_a_race_reset_ends_the_old_races_disconnects():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    svc.tick()
    ev = svc.recording_status()["events"][0]
    assert ev["entry"] == "B" and ev["state"] == "suspected", ev
    svc.recording_decide("rc:Cy", ev["id"], "confirm")
    reset_at = wall[0]
    svc.reset("rc:Anna")
    _two_cars(svc, wall, wall[0] + 1, quiet_b=True)
    svc.tick()
    assert svc._recorder().confirmed_silent() == set(), "the old race's DC never marks the new race"
    old = svc.recording_status()["events"][0]
    assert old["id"] == ev["id"] and old["reset_at"] == reset_at, \
        f"the event stays listed and is marked as ended by the reset: {old}"


def t_each_confirmed_dc_counts_one_pit_stop_of_its_race():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    svc.tick()

    def pits(entry="B"):
        return ({r["entry"]: r["pit_stops"] for r in svc.standings()["entries"]}[entry],
                {r["entry"]: r["pit_stops"] for r in svc.dashboard("live")["entries"]}[entry])
    base = pits()
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    svc.tick()
    ev = svc.recording_status()["events"][0]
    assert pits() == base, f"a suspicion alone adds no stop: {pits()} {base}"
    svc.recording_decide("rc:Cy", ev["id"], "confirm")
    svc.tick()
    assert pits() == (base[0] + 1, base[1] + 1), f"a confirmed DC counts as a pit stop on desk and tower: {pits()}"
    _two_cars(svc, wall, wall[0] + 2)
    svc.tick()
    assert pits() == (base[0] + 1, base[1] + 1), f"the stop stays when the car sends again: {pits()}"
    assert pits("C") == base, "another car keeps its count"
    svc.recording_decide("rc:Cy", ev["id"], "dismiss")
    svc.tick()
    assert pits() == base, f"a dismissed DC takes its stop back: {pits()}"
    svc.recording_decide("rc:Cy", ev["id"], "confirm")
    svc.reset("rc:Anna")
    _two_cars(svc, wall, wall[0] + 1)
    svc.tick()
    assert pits()[0] == 0, f"the old race's DC counts no stop in the new race: {pits()}"


def t_a_withdrawn_hand_dc_counts_no_pit_stop():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    svc.tick()
    base = {r["entry"]: r["pit_stops"] for r in svc.standings()["entries"]}["B"]
    out = svc.hand_dc("rc:Cy", "B", 0)
    assert {r["entry"]: r["pit_stops"] for r in out["entries"]}["B"] == base + 1, "a hand DC counts one stop"
    svc.recording_decide("rc:Cy", out["dc_event"], "dismiss")
    assert {r["entry"]: r["pit_stops"] for r in svc.standings()["entries"]}["B"] == base, \
        "withdrawing the hand DC takes the stop back"


def t_standings_taken_before_a_race_reset_open_no_event_after_it():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    observe = svc._observe

    def reset_in_the_gap(*args, **kw):
        svc._observe = observe
        svc.reset("rc:Anna")
        observe(*args, **kw)
    svc._observe = reset_in_the_gap
    svc.tick()
    evs = svc.recording_status()["events"]
    assert not [e for e in evs if e.get("reset_at") is None], \
        f"a tick that read the old race opens no event in the new one: {evs}"


def _two_cars(svc, wall, until, quiet_b=False):
    """C ahead of B at 50 m/s until `until`; B sends nothing with quiet_b."""
    while wall[0] < until:
        wall[0] = round(wall[0] + 0.1, 3)
        t = wall[0] - 1000.0
        for entry, along in (("C", 50 * t - 25), ("B", 50 * t - 125)):
            if entry == "B" and quiet_b:
                continue
            svc.update({"entry": entry, "conn": entry.lower(), "name": "Max " + entry},
                       _sample(wall[0], along, max(0, int(along // L) + 1)))


def t_an_estimated_car_reads_est_everywhere_and_is_audited():
    svc, wall, d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    rec = svc._recorder()
    rec._events[9] = {"id": 9, "entry": "B", "state": "confirmed"}
    rec._silent["B"] = 9
    race = svc.estimate("rc:Cy", "B", "C", 2.0)
    row = race["entries"][1]
    assert row["entry"] == "B" and row["status"] == "est" and row["gap_s"] == 2.0, row
    assert row["estimate"] == {"ref": "C", "seconds": 2.0, "ahead": False, "frozen": False}, "the desks see the estimate"
    svc.tick()
    dash = svc.dashboard()["entries"][1]
    assert dash["status"] == "est" and dash["gap_s"] == 2.0, f"EST wins over DC on the tower: {dash}"
    assert "estimate" not in dash, "viewers never see the reference"
    assert dr.public_view(svc.dashboard())["entries"][1]["status"] == "est"
    _flush(svc)
    sample = svc.recording_at(wall[0])["rows"][1]
    assert sample["status"] == "est" and sample["gap_time_s"] is not None, sample
    svc.estimate("rc:Cy", "B", clear=True)
    assert svc.standings()["entries"][1]["status"] == "dc", "a cleared estimate shows the DC again"
    svc.estimate("director:Bo", "B", "C", 1.5)
    del rec._silent["B"]
    _two_cars(svc, wall, wall[0] + 1)
    assert svc.standings()["entries"][1]["estimate"] is None, "returning data ends the estimate"
    got = [(r["who"], r["action"], r.get("entry"), r.get("ref"), r.get("seconds"), r.get("cleared"))
           for r in _audit(os.path.join(d, "driver-race.json")) if r["action"].startswith("estimate")]
    assert got == [("rc:Cy", "estimate", "B", "C", 2.0, None), ("rc:Cy", "estimate", "B", None, None, True),
                   ("director:Bo", "estimate", "B", "C", 1.5, None),
                   ("race", "estimate_end", "B", None, None, None)], got


def _row_of(rows, entry):
    return next(r for r in rows if r["entry"] == entry)


def _estimated_b(svc, wall):
    """B goes quiet and drives on: Race Control dismisses its suspicion and puts it 2 s behind C."""
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    svc.tick()
    sid = next(e["id"] for e in svc.recording_status()["events"] if e["entry"] == "B")
    svc.recording_decide("rc:Cy", sid, "dismiss")
    svc.estimate("rc:Cy", "B", "C", 2.0)
    _two_cars(svc, wall, wall[0] + 5, quiet_b=True)
    return sid


def t_a_hand_dc_stops_an_estimated_cars_distance_reads_dc_and_is_recorded():
    svc, wall, d = _recording_service()
    sid = _estimated_b(svc, wall)
    c = _row_of(svc.standings()["entries"], "C")["distance_m"]
    packet = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")["last_packet"]
    st = svc.hand_dc("race_control:Anna", "B", 3)
    b = _row_of(st["entries"], "B")
    assert b["status"] == "dc" and (b["x"], b["z"]) == (None, None), f"the DC car leaves the map: {b}"
    assert abs(b["distance_m"] - (c - 250)) < 5, f"its distance stops where the estimate had it 3 s ago: {c} {b}"
    _two_cars(svc, wall, wall[0] + 5, quiet_b=True)
    svc.tick()
    for where, row in (("desks", _row_of(svc.standings()["entries"], "B")),
                       ("dashboard", _row_of(svc.dashboard()["entries"], "B"))):
        assert row["status"] == "dc" and row["distance_m"] == b["distance_m"] if where == "desks" else \
            row["status"] == "dc", f"the {where} keep the DC and its distance: {row}"
    ev = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")
    assert (ev["id"], ev["state"], ev["hand"], ev["last_packet"], ev["decided_by"]) == \
        (sid, "confirmed", True, packet, "race_control:Anna"), f"the recording holds it with the identity: {ev}"
    last = _audit(os.path.join(d, "driver-race.json"))[-1]
    assert (last["who"], last["action"], last["entry"], last["seconds"]) == ("race_control:Anna", "dc_hand", "B", 3.0), last
    _flush(svc)
    assert _row_of(svc.recording_at(wall[0])["rows"], "B")["status"] == "dc", "the recording samples it as DC"
    svc.recording_decide("rc:Bo", sid, "dismiss")
    c = _row_of(svc.standings()["entries"], "C")["distance_m"]
    b = _row_of(svc.standings()["entries"], "B")
    assert b["status"] == "est" and abs(b["distance_m"] - (c - 100)) < 5, f"withdrawing restores the estimate: {c} {b}"
    ev = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")
    assert ev["state"] == "dismissed" and not ev["hand"], f"the dismissed suspicion is back: {ev}"


def t_a_hand_dc_under_a_red_flag_records_the_dc_and_moves_no_car():
    svc, wall, _d = _recording_service()
    sid = _estimated_b(svc, wall)
    svc.red_flag("rc:Anna")
    race = svc._current()
    held, frozen, row = _row_of(svc.standings()["entries"], "B")["distance_m"], race._entries["B"].frozen, \
        dict(race._grid["rows"]["B"])
    b = _row_of(svc.hand_dc("race_control:Anna", "B", 30)["entries"], "B")
    assert b["status"] == "dc" and b["distance_m"] == held, f"the DC reads, the distance stays: {held} {b}"
    assert race._entries["B"].frozen == frozen and race._grid["rows"]["B"] == row, race._grid["rows"]["B"]
    ev = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")
    assert (ev["id"], ev["state"], ev["hand"]) == (sid, "confirmed", True), ev


def t_a_confirmed_dc_whose_estimate_was_stopped_is_not_dismissed_behind_a_retired_reference():
    svc, wall, _d = _recording_service()
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    svc.tick()
    sid = next(e["id"] for e in svc.recording_status()["events"] if e["entry"] == "B")
    svc.recording_decide("rc:Cy", sid, "confirm")
    svc.estimate("rc:Cy", "B", "C", 2.0)
    _two_cars(svc, wall, wall[0] + 5, quiet_b=True)
    st = svc.hand_dc("rc:Anna", "B", 0)
    assert st["dc_event"] is None and _row_of(st["entries"], "B")["estimate"]["frozen"], "only the estimate stops"
    svc.retire("rc", "C", True)
    assert _refusal(lambda: svc.recording_decide("rc:Bo", sid, "dismiss")) == "no estimate for or behind a retired car"


def t_a_second_record_dc_on_a_stopped_car_is_refused():
    svc, wall, _d = _recording_service()
    _estimated_b(svc, wall)
    stopped = _row_of(svc.hand_dc("rc:Anna", "B", 0)["entries"], "B")["distance_m"]
    n = len(svc.recording_status()["events"])
    _two_cars(svc, wall, wall[0] + 20, quiet_b=True)
    assert _refusal(lambda: svc.hand_dc("rc:Anna", "B", 10)) == "that car's DC is recorded and its estimate stopped"
    assert len(svc.recording_status()["events"]) == n, "no second event"
    assert _row_of(svc.standings()["entries"], "B")["distance_m"] == stopped, "the stop stays"


def t_a_hand_dc_behind_a_reference_retired_since_is_not_withdrawn():
    svc, wall, _d = _recording_service()
    sid = _estimated_b(svc, wall)
    svc.hand_dc("race_control:Anna", "B", 0)
    svc.retire("race_control:Anna", "C", True)
    assert _refusal(lambda: svc.recording_decide("rc:Bo", sid, "dismiss")) == "no estimate for or behind a retired car"
    ev = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")
    assert ev["state"] == "confirmed" and ev["hand"], f"the refused withdrawal changes nothing: {ev}"
    svc._recorder()._events[99] = {"id": 99, "entry": "B", "state": "dropout"}
    assert svc.recording_decide("rc:Bo", 99, "dismiss")["state"] == "dismissed", "another event of the car is no withdrawal"
    svc.retire("race_control:Anna", "C", False)
    assert svc.recording_decide("rc:Bo", sid, "dismiss")["state"] == "dismissed"


def t_a_hand_dc_on_a_sending_car_matches_a_confirmed_suspicion():
    svc, wall, _d = _crash_service()
    svc.recording_start("pit")
    cars = _three(svc)
    _ticking(svc, wall, cars, [50] * 3, 50)
    st = svc.hand_dc("race_control:Anna", "A", 0)
    assert _row_of(st["entries"], "A")["status"] != "dc", "a car still sending keeps its own label"
    _ticking(svc, wall, cars[1:], [50, 50], 10)                    # A and its own suspicion would go quiet
    events = [e for e in _events(svc) if e["entry"] == "A"]
    assert len(events) == 1 and events[0]["state"] == "confirmed" and events[0]["returned"] is None, events
    row = _row_of(svc.standings()["entries"], "A")
    assert row["status"] == "dc" and row["gap_s"] is None and row["x"] is None, row
    places = _places_of(svc.red_flag("rc:Anna"))
    assert places["A"]["dc"] and not places["B"]["dc"], f"the red flag grid knows the hand DC: {places}"


def t_a_hand_dc_car_rejoins_like_any_dc_car():
    svc, wall, _d = _recording_service()
    _estimated_b(svc, wall)
    svc.hand_dc("race_control:Anna", "B", 0)
    st = svc.rejoin("race_control:Anna", "B", True)
    assert _row_of(st["entries"], "B")["rejoin"] is True, "the rejoin mark takes a hand DC car"
    st = svc.go_time("race_control:Anna", "B", 20)
    assert [r["kind"] for r in st["go"]["rows"] if r["entry"] == "B"] == ["rejoin"], st["go"]
    _two_cars(svc, wall, wall[0] + 2)
    svc.tick()
    b = _row_of(svc.standings()["entries"], "B")
    ev = next(e for e in svc.recording_status()["events"] if e["entry"] == "B")
    assert b["status"] == "racing" and b["estimate"] is None and ev["returned"] is not None, \
        f"its data back ends the DC and the estimate: {b} {ev}"


def t_a_hand_dc_needs_the_recording():
    svc, wall, _d = _recording_service(enabled=lambda: False)
    try:
        svc.hand_dc("rc", "A", 0)
    except RuntimeError:
        return
    raise AssertionError("without a recording no hand DC is kept")


def t_a_hand_dc_validates_and_survives_a_relay_restart():
    svc, wall, d = _recording_service()
    _estimated_b(svc, wall)
    for bad in (-1, 121, "5", True, None, float("nan")):
        assert _refusal(lambda bad=bad: svc.hand_dc("rc", "B", bad)), f"seconds {bad!r} must be refused"
    assert _refusal(lambda: svc.hand_dc("rc", "Nobody", 0)) == "that entry is not in the race"
    svc.retire("rc", "C", True)
    assert _refusal(lambda: svc.hand_dc("rc", "C", 0)) == "a retired car takes no DC"
    svc._current()._entries["A"].finished_at = wall[0]
    assert _refusal(lambda: svc.hand_dc("rc", "A", 0)) == "a finished car takes no DC"
    assert all(e.get("hand") is None for e in svc.recording_status()["events"]), "a refusal records nothing"
    stops = _row_of(svc.hand_dc("rc", "B", 0)["entries"], "B")["pit_stops"]
    own = svc._current()._entries["B"].distance
    _flush(svc)
    again = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                       trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: wall[0],
                       enabled=lambda: True, wall=lambda: wall[0], recording_dir=d,
                       context=lambda: {"roster": ROSTER, "mode": "race"})
    again.open_recording()
    _two_cars(again, wall, wall[0] + 2, quiet_b=True)
    b = _row_of(again.standings()["entries"], "B")
    assert b["status"] == "dc" and b["distance_m"] == round(own, 1) and b["estimate"] is None, \
        f"a relay restart keeps the hand DC and the car's own last distance, not an estimate: {b}"
    assert b["pit_stops"] == stops, f"the DC's pit stop survives the restart, counted once: {b['pit_stops']} {stops}"
    n = len(again.recording_status()["events"])
    assert _refusal(lambda: again.hand_dc("rc:Cy", "B", 0)) == "that car's DC is already confirmed", "no estimate to stop"
    again.retire("rc", "C", False)
    _two_cars(again, wall, wall[0] + 3, quiet_b=True)
    again.estimate("rc:Cy", "B", "C", 2.0)
    b = _row_of(again.hand_dc("rc:Cy", "B", 0)["entries"], "B")
    assert b["status"] == "dc" and b["estimate"]["frozen"] and b["distance_m"] is not None, \
        f"Race Control enters the stopped distance again: {b}"
    assert len(again.recording_status()["events"]) == n, "the DC it already holds records no second event"
    assert b["pit_stops"] == stops, f"stopping the estimate adds no second stop: {b['pit_stops']} {stops}"
    assert _refusal(lambda: again.hand_dc("rc:Cy", "B", 0)) == "that car's DC is recorded and its estimate stopped"


def t_an_estimate_ahead_places_the_quiet_car_in_front_and_is_audited():
    svc, wall, d = _recording_service()
    svc.set_settings({"formation": False})
    _two_cars(svc, wall, 1010.0)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 1, quiet_b=True)
    for bad in ("yes", 1, None):
        try:
            svc.estimate("rc:Cy", "B", "C", 2.0, ahead=bad)
        except ValueError:
            continue
        raise AssertionError(f"ahead={bad!r} must be refused, not read as a direction")
    race = svc.estimate("rc:Cy", "B", "C", 2.0, ahead=True)
    rows = race["entries"]
    assert [r["entry"] for r in rows[:2]] == ["B", "C"] and rows[0]["status"] == "est", rows[:2]
    assert rows[0]["estimate"] == {"ref": "C", "seconds": 2.0, "ahead": True, "frozen": False}, rows[0]["estimate"]
    assert rows[1]["gap_s"] == 2.0, f"the reference reads the seconds behind the estimated leader: {rows[1]}"
    svc.tick()
    assert svc.dashboard()["entries"][0]["status"] == "est", "the tower shows EST on the leader"
    got = [(r["entry"], r.get("ref"), r.get("seconds"), r.get("ahead"))
           for r in _audit(os.path.join(d, "driver-race.json")) if r["action"] == "estimate"]
    assert got == [("B", "C", 2.0, True)], got


def t_an_estimate_validates_its_input():
    svc, clock, path, _league = _ctl()
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -5, 1))
    svc.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -50, 0))
    for call in (lambda: svc.estimate("rc:A", "B", "A", -1),
                 lambda: svc.estimate("rc:A", "B", "A", float("inf")),
                 lambda: svc.estimate("rc:A", "B", "A", float("nan")),
                 lambda: svc.estimate("rc:A", "B", "A", True),
                 lambda: svc.estimate("rc:A", "B", "A", "5"),
                 lambda: svc.estimate("rc:A", "B", "A", dr.MAX_ESTIMATE_S + 1),
                 lambda: svc.estimate("rc:A", "B", "B", 1.0),
                 lambda: svc.estimate("rc:A", "B", "", 1.0),
                 lambda: svc.estimate("rc:A", "Nobody", "A", 1.0),
                 lambda: svc.estimate("rc:A", "B", clear=True),
                 lambda: svc.estimate("rc:A", "B", "A", 1.0, ahead="yes"),
                 lambda: svc.estimate("rc:A", "B", "A", 1.0, ahead=1)):
        try:
            call()
        except ValueError:
            pass  # expected
        else:
            raise AssertionError("an invalid estimate must be refused")
    assert not os.path.exists(dr.audit_path_for(path)), "a refused estimate logs nothing"


def t_recording_start_is_audited():
    svc, _wall, d = _recording_service()
    svc.recording_start("Anna")
    svc.recording_stop("Ben")
    svc._recorder()._events[1] = {"id": 1, "entry": "A", "state": "suspected"}
    svc._recorder()._store.add_event({"id": 1, "entry": "A", "state": "suspected"})
    svc.recording_decide("Cy", "1", "confirm")
    svc.recording_decide("Cy", 1, "dismiss")
    try:
        svc.recording_decide("Cy", "x", "confirm")
        raise AssertionError("a bad id must raise")
    except ValueError:
        pass
    with open(dr.audit_path_for(os.path.join(d, "driver-race.json")), encoding="utf-8") as fh:
        recs = [json.loads(line) for line in fh]
    got = [(r["who"], r["action"]) for r in recs]
    assert got == [("Anna", "recording_start"), ("Ben", "recording_stop"),
                   ("Cy", "dc_confirm"), ("Cy", "dc_dismiss")], got


def t_the_recording_carries_the_compound_code():
    svc, wall, _d = _recording_service()
    svc.set_compound("pit", "A", "RS")
    svc.recording_start("pit")
    svc.tick()
    _flush(svc)
    assert svc.recording_at(1000.0)["rows"][0]["compound"] == "RS", svc.recording_at(1000.0)


def t_the_recording_carries_the_tyre_sets_for_the_race_review():
    svc, wall, _d = _recording_service()
    svc.set_compound("pit", "A", "RS")
    svc.recording_start("pit")
    svc._tyres.observe([{"entry": "A", "tyre_log": [], "distance_m": 1.0}], True, {"A": "RS"}, True)
    svc.tick()
    _flush(svc)
    assert svc.recording_at(1000.0)["rows"][0]["tyre_sets"] == "RS 1", svc.recording_at(1000.0)


def t_voiding_the_fastest_lap_removes_it_from_its_class():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, _clock, _path = _dash_service(ctx)
    race = svc._current()
    race.fastest = {"entry": "B", "driver": "Max B", "ms": 61000}
    race.fastest_by_class = {"G": dict(race.fastest), "H": {"entry": "A", "driver": "Max A", "ms": 62000}}
    svc.set_fastest("rc:Anna")
    assert svc._current().fastest_by_class == {"H": {"entry": "A", "driver": "Max A", "ms": 62000}}, \
        f"the voided lap leaves its class, the other class keeps its lap: {svc._current().fastest_by_class}"


def t_voiding_the_fastest_lap_brings_back_the_next_counted_lap():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, _clock, _path = _dash_service(ctx)
    race = svc._current()
    for entry, ms in (("A", 61000), ("B", 62000)):
        ent = dr.race_distance._Entry(entry, None)
        ent.counted = [{"entry": entry, "driver": "Max " + entry, "ms": ms}]
        race._entries[entry] = ent
    race.fastest = {"entry": "A", "driver": "Max A", "ms": 61000}
    svc.set_fastest("rc:Anna")
    assert svc._current().fastest == {"entry": "B", "driver": "Max B", "ms": 62000}, \
        f"Race Control's void lets the next counted lap move up: {svc._current().fastest}"
    assert dr._read_json(svc._fastest_path())["ms"] == 62000, "the next lap is saved"


def t_a_failing_recording_does_not_stop_the_fastest_lap_save():
    d = tempfile.mkdtemp()
    blocker = os.path.join(d, "file")
    open(blocker, "w").close()
    wall = [1000.0]
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: wall[0],
                     wall=lambda: wall[0], recording_dir=os.path.join(blocker, "sub"))
    svc.open_recording()
    svc.set_fastest("pit", "A", "Max", 90000)
    svc.tick()
    assert os.path.exists(svc._fastest_path()), "the fastest lap is saved although recording failed"
    opened = []
    real = dr.race_recording.open_current
    dr.race_recording.open_current = lambda *a: opened.append(1) or real(*a)
    try:
        svc.tick()
        assert not opened, "a failed open is not retried within the backoff"
        wall[0] += dr.RECORDING_RETRY_S + 1
        svc.tick()
        assert opened, "it retries after the backoff"
    finally:
        dr.race_recording.open_current = real


def t_recording_without_a_directory_and_unknown_events_raise():
    svc = dr.Service(os.path.join(tempfile.mkdtemp(), "driver-race.json"), pick=lambda: None,
                     trace_for=lambda i: None, multi_lobby=lambda: False)
    try:
        svc.recording_status()
        raise AssertionError("no recording_dir must raise")
    except RuntimeError as e:
        assert "unavailable" in str(e)
    svc, _wall, _d = _recording_service()
    try:
        svc.recording_decide("Cy", "99", "confirm")
        raise AssertionError("an unknown id must raise")
    except KeyError:
        pass  # the route maps this to 404


def t_a_qualifying_relay_neither_records_nor_creates_a_file():
    d = tempfile.mkdtemp()
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False,
                     enabled=lambda: False, recording_dir=d)
    st = svc.recording_status()
    assert st["running"] is False and st["available"] is True, st
    assert st["span"] is None and st["events"] == [], st
    try:
        svc.recording_start("pit")
        raise AssertionError("a manual start in qualifying must be refused")
    except dr.NotRaceMode:
        pass
    svc.tick()
    assert not [f for f in os.listdir(d) if f.startswith("race-recording")], os.listdir(d)


def t_nothing_opens_a_recording_before_open_recording():
    d = tempfile.mkdtemp()
    wall = [1000.0]
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: wall[0],
                     wall=lambda: wall[0], recording_dir=d)
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, -5, 1))

    def files():
        return [f for f in os.listdir(d) if f.startswith("race-recording")]
    svc.tick()
    st = svc.recording_status()
    assert st["running"] is False and st["span"] is None, st
    for act in (lambda: svc.recording_start("pit"), lambda: svc.recording_stop("pit")):
        try:
            act()
        except RuntimeError:
            pass  # the route answers 503 until the relay owns its port
    assert files() == [], f"a relay that may still lose its port touches no recording: {files()}"
    svc.open_recording()
    assert "race-recording.json" in files() and len(files()) > 1, files()
    q = dr.Service(os.path.join(d, "q.json"), pick=lambda: None, trace_for=lambda i: None,
                   multi_lobby=lambda: False, enabled=lambda: False, recording_dir=tempfile.mkdtemp())
    q.open_recording()
    assert q._rec is None, "qualifying opens nothing"


def _failing_service():
    d = tempfile.mkdtemp()
    blocker = os.path.join(d, "file")
    open(blocker, "w").close()
    wall = [1000.0]
    svc = dr.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "good"},
                     trace_for=lambda i: TRACE, multi_lobby=lambda: False, clock=lambda: wall[0],
                     wall=lambda: wall[0], recording_dir=os.path.join(blocker, "sub"))
    svc.open_recording()
    return svc


def t_store_errors_turn_into_recording_unavailable():
    svc = _failing_service()
    for call in (svc.recording_status, lambda: svc.recording_start("pit"),
                 lambda: svc.recording_at(1.0), svc.recording_csv):
        try:
            call()
            raise AssertionError("an unopenable recording must raise RuntimeError")
        except RuntimeError as e:
            assert "unavailable" in str(e), e
    svc, _wall, _d = _recording_service()
    rec = svc._recorder()

    class _Broken:
        def sample_at(self, t):
            raise dr.sqlite3.OperationalError("disk I/O error")

        def csv_rows(self):
            yield ["time_utc"]
            raise dr.sqlite3.OperationalError("disk I/O error")
    rec._store = _Broken()
    for call in (lambda: svc.recording_at(1.0), svc.recording_csv):
        try:
            call()
            raise AssertionError("a store error must raise RuntimeError")
        except RuntimeError as e:
            assert "unavailable" in str(e), e


def t_recording_decide_rejects_bad_types():
    svc, _wall, _d = _recording_service()
    for event_id, decision in ((1, []), (1, None), (1.5, "confirm"), (float("inf"), "confirm"),
                               (float("nan"), "confirm"), ([1], "confirm")):
        try:
            svc.recording_decide("Cy", event_id, decision)
            raise AssertionError(f"{event_id!r}/{decision!r} accepted")
        except ValueError:
            pass  # the route maps this to 400
    try:
        svc.recording_decide("Cy", 1.0, "confirm")
        raise AssertionError("an unknown integral float id must reach the lookup")
    except KeyError:
        pass


def t_any_recorder_error_keeps_the_fastest_lap_save():
    svc, wall, _d = _recording_service()

    class _Boom:
        generation = 0

        def observe(self, *a):
            raise TypeError("corrupt meta")
    svc._rec = _Boom()
    svc.set_fastest("pit", "A", "Max", 90000)
    svc.tick()
    assert os.path.exists(svc._fastest_path()), "a recorder bug never skips save_fastest"


def t_a_recording_failure_reaches_the_relay_log():
    import logging
    seen = []

    class _H(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    log = logging.getLogger("racecast.relay")
    h = _H()
    log.addHandler(h)
    try:
        _failing_service()
    finally:
        log.removeHandler(h)
    assert any("race recording unavailable" in m for m in seen), seen


ROSTER_X = dict(ROSTER, X={"number": "9", "bgColor": "#999", "textColor": "#000", "cupTeam": "Grey Team"})


def _roster_service():
    ctx = {"roster": ROSTER_X, "stint": None, "remaining": None, "mode": "race"}
    svc, clock, path = _dash_service(ctx)
    _feed(svc, clock, "A", "a", -20.0, 6.0)
    _feed(svc, clock, "B", "b", -60.0, 6.0)
    return svc, clock, path, ctx


def _rows(st):
    return {r["entry"]: r for r in st["entries"]}


def t_every_roster_entry_stands_in_the_payload_without_a_sender():
    svc, clock, _path, _ctx = _roster_service()
    svc.tick()
    rows = svc.dashboard()["entries"]
    x = _rows(svc.standings())["X"]
    assert x["status"] == "no_sender" and x["gap_s"] is None and x["driver"] == "", x
    assert [r["entry"] for r in rows][-1] == "X" and rows[-1]["status"] == "no_sender", rows
    assert rows[-1]["pos"] == 3 and rows[-1]["number"] == "9" and rows[-1]["x"] is None, rows[-1]
    pub = dr.public_view(svc.dashboard())["entries"][-1]
    assert pub["status"] == "no_sender" and set(pub) <= set(dr._PUBLIC_ROW), pub


def t_an_estimate_places_a_roster_entry_that_never_sent():
    svc, clock, path, _ctx = _roster_service()
    st = svc.estimate("rc:Cy", "X", "A", 1.0)
    x = _rows(st)["X"]
    assert x["status"] == "est" and x["estimate"] == {"ref": "A", "seconds": 1.0, "ahead": False, "frozen": False}, x


def t_race_control_overrides_driver_names():
    svc, clock, path, ctx = _roster_service()
    st = svc.set_driver_name("rc:Anna", "X", "  Kim Berg ")
    assert _rows(st)["X"]["driver"] == "Kim Berg", _rows(st)["X"]
    st = svc.set_driver_name("director:Bo", "A", "Max H", driver="Max A")
    assert _rows(st)["A"]["driver"] == "Max H" and _rows(st)["A"]["driver_registered"] == "Max A", _rows(st)["A"]
    assert st["driver_overrides"] == [{"entry": "A", "driver": "Max A", "name": "Max H"},
                                      {"entry": "X", "driver": "", "name": "Kim Berg"}], st["driver_overrides"]
    svc._current().fastest = {"entry": "A", "driver": "Max A", "ms": 61000}
    assert svc.standings()["fastest"]["driver"] == "Max H", "the desks' fastest lap shows the override"
    svc.tick()
    d = svc.dashboard()
    assert _rows(d)["X"]["driver"] == "Kim Berg" and _rows(d)["A"]["driver"] == "Max H", d["entries"]
    assert d["fastest"]["driver"] == "Max H" and dr.public_view(d)["fastest"]["driver"] == "Max H", d["fastest"]
    assert "driver_registered" not in _rows(d)["A"], "viewers never see the registered name"
    rec = _audit(path)[-1]
    assert (rec["who"], rec["action"], rec["entry"], rec["driver"], rec["name"]) == \
        ("director:Bo", "driver_name", "A", "Max A", "Max H"), rec
    again, _c, _p = _dash_service(ctx, path=path)
    _feed(again, _c, "A", "a", -20.0, 2.0)
    assert _rows(again.standings())["A"]["driver"] == "Max H", "the override survives a relay restart"
    again.reset("rc:Anna")
    assert _rows(again.standings())["X"]["driver"] == "Kim Berg", "a race reset keeps the overrides"
    st = svc.set_driver_name("rc:Anna", "A", "", driver="Max A")
    assert _rows(st)["A"]["driver"] == "Max A" and len(st["driver_overrides"]) == 1, "an empty name removes it"
    dr.clear_actions(os.path.dirname(path))
    fresh, _c, _p = _dash_service(ctx, path=path)
    assert _rows(fresh.standings())["X"]["driver"] == "", "a fresh event starts without overrides"


def t_each_driver_of_an_entry_keeps_their_own_override():
    svc, clock, path, _ctx = _roster_service()
    svc.set_driver_name("rc:Anna", "A", "Max H", driver="Max A")
    svc.set_driver_name("rc:Anna", "A", "Old Name", driver="Alexander Fitzgerald-Smith")
    st = svc.set_driver_name("rc:Anna", "A", "Lea W", driver="Lea Weber")
    assert [o["driver"] for o in st["driver_overrides"]] == ["Alexander Fitzgerald-Smith", "Lea Weber", "Max A"], \
        f"a driver registered with up to 32 characters can be renamed: {st['driver_overrides']}"
    assert _rows(st)["A"]["driver"] == "Max H", "the driver in the car keeps their override"


def t_a_desk_name_follows_the_sender_name_rule():
    svc, clock, path, _ctx = _roster_service()
    bad = (None, 5, "x\ud800", "Ann\u202eBerg", "Ann\u200bBerg", "Ann\nBerg", "x" * 25, "Ann;rm",
           "Ana Ru\u00edz")
    for name in bad:
        try:
            svc.set_driver_name("rc:Anna", "X", name)
        except ValueError:
            continue
        raise AssertionError(f"{name!r} must be refused")
    for driver in ("x\ud800", "a\nb", 5):
        try:
            svc.set_driver_name("rc:Anna", "A", "Ann", driver=driver)
        except ValueError:
            continue
        raise AssertionError(f"registered name {driver!r} must be refused")
    for name in ("x\ud800", "Ann\u202e", "a\nb", "x" * 25):
        try:
            svc.set_fastest("rc:Anna", "A", name, 61000)
        except ValueError:
            continue
        raise AssertionError(f"fastest lap driver {name!r} must be refused")
    assert not os.path.exists(dr.audit_path_for(path)), "a refused name logs nothing"
    assert dr._saved_overrides(dr._actions_path_for(path)) == []
    json.dumps(svc.standings(), ensure_ascii=False).encode("utf-8")


def t_a_bad_name_in_the_actions_file_is_dropped():
    svc, clock, path, ctx = _roster_service()
    with open(dr._actions_path_for(path), "w", encoding="utf-8") as fh:
        json.dump({"driver_names": [["X", "", "Kim Berg"], ["C", "x" * 32, "Alexander Fitzgerald-Smith"],
                                    ["D", "", "x" * 33], ["B", "", "x\ud800"], ["A", "a\nb", "Ann"],
                                    ["A", "Max A", "Ann\u202e"], "junk", ["A"]]}, fh)
    fresh, _c, _p = _dash_service(ctx, path=path)
    st = fresh.standings()
    assert st["driver_overrides"] == [{"entry": "C", "driver": "x" * 32, "name": "Alexander Fitzgerald-Smith"},
                                      {"entry": "X", "driver": "", "name": "Kim Berg"}], \
        f"names saved under the old 32 character rule stay: {st['driver_overrides']}"
    json.dumps(st, ensure_ascii=False).encode("utf-8")


def t_an_entry_with_a_lone_surrogate_is_refused_by_every_action():
    svc, clock, path, _ctx = _roster_service()
    for act in (lambda: svc.retire("rc:Anna", "A\ud800", True),
                lambda: svc.set_compound("rc:Anna", "A\ud800", "RM")):
        try:
            act()
            raise AssertionError("an entry that cannot be written as UTF-8 must be refused")
        except ValueError:
            pass  # expected
    doc = dr._read_json(dr._actions_path_for(path))
    assert not doc.get("retired") and not doc.get("compounds"), f"nothing is stored: {doc}"
    json.dumps(svc.standings(), ensure_ascii=False).encode("utf-8")


def t_a_fastest_lap_with_a_bad_driver_name_is_not_loaded():
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "fastest.json")
        for driver in ("M\ud800", "Ann\u202e"):
            with open(f, "w", encoding="utf-8") as fh:
                json.dump({"track": "t", "entry": "A", "driver": driver, "ms": 90000}, fh)
            assert dr._saved_fastest(dr._read_json(f), "t") is None, f"a saved fastest lap with {driver!r} is dropped"
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"track": "t", "entry": "A", "driver": "x" * 32, "ms": 90000}, fh)
        assert dr._saved_fastest(dr._read_json(f), "t") is not None, "an old 32 character name still loads"

def t_the_audit_is_written_before_the_name_changes():
    svc, clock, path, _ctx = _roster_service()
    svc._log = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("audit failed"))
    try:
        svc.set_driver_name("rc:Anna", "X", "Kim Berg")
    except RuntimeError:
        pass  # expected
    assert dr._saved_overrides(dr._actions_path_for(path)) == [], "a failed audit leaves no name behind"
    assert _rows(svc.standings())["X"]["driver"] == ""


def t_a_retirement_is_audited_persisted_and_can_be_undone():
    svc, clock, path, ctx = _roster_service()
    st = svc.retire("director:Bo", "A", True)
    assert [r["entry"] for r in st["entries"]] == ["B", "X", "A"] and _rows(st)["A"]["status"] == "retired", st
    rec = _audit(path)[-1]
    assert (rec["who"], rec["action"], rec["entry"], rec["on"]) == ("director:Bo", "retire", "A", True), rec
    svc.tick()
    assert svc.dashboard()["entries"][-1]["status"] == "retired"
    assert dr.public_view(svc.dashboard())["entries"][-1]["status"] == "retired"
    again, _c, _p = _dash_service(ctx, path=path)
    assert _rows(again.standings())["A"]["status"] == "retired", "a retirement survives a relay restart"
    st = again.retire("rc:Anna", "A", False)
    assert _rows(st)["A"]["status"] != "retired" and _audit(path)[-1]["on"] is False
    again.retire("rc:Anna", "B", True)
    again.reset("rc:Anna")
    assert _rows(again.standings())["B"]["status"] != "retired", "a race reset drops retirements"
    again.retire("rc:Anna", "B", True)
    dr.clear_actions(os.path.dirname(path))
    fresh, _c, _p = _dash_service(ctx, path=path)
    assert _rows(fresh.standings())["B"]["status"] != "retired", "a fresh event drops retirements"
    for bad in (("A", "yes"), ("", True)):
        try:
            svc.retire("rc:Anna", *bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} must be refused")


def t_a_retired_car_raises_no_disconnect_and_records_as_retired():
    ctx = {"roster": {"C": {}, "B": {}}, "mode": "race"}
    svc, wall, d = _recording_service(context=lambda: ctx)
    svc.set_settings({"formation": False})
    svc.recording_start("pit")
    _two_cars(svc, wall, 1010.0)
    svc.retire("rc:Cy", "B", True)
    _two_cars(svc, wall, 1010.0 + dr.race_distance.NO_DATA_S + 2, quiet_b=True)
    svc.tick()
    _flush(svc)
    assert [e["entry"] for e in svc.recording_status()["events"]] == [], \
        f"a retired car raises no disconnect: {svc.recording_status()['events']}"
    sample = {r["entry"]: r for r in svc.recording_at(wall[0])["rows"]}
    assert sample["B"]["status"] == "retired", sample


def t_a_reference_retirement_ends_the_estimate_in_the_audit():
    svc, clock, path, _ctx = _roster_service()
    svc.estimate("rc:Cy", "X", "A", 1.0)
    st = svc.retire("rc:Anna", "A", True)
    assert _rows(st)["X"]["status"] == "no_sender" and _rows(st)["X"]["estimate"] is None, _rows(st)["X"]
    ends = [r for r in _audit(path) if r["action"] == "estimate_end"]
    assert [(r["who"], r["entry"], r["reason"]) for r in ends] == [("rc:Anna", "X", "reference_retired")], ends


CLASS_ROSTER = {"A": {"number": "1", "cupTeam": "Red Bulls", "carClass": "H", "classColor": "#c00"},
                "B": {"number": "2", "carClass": "G", "classColor": "#0c0"},
                "C": {"number": "3", "carClass": "G", "classColor": ""}}


def _class_service(path=None, along=None, until=6.0, multi=False):
    ctx = {"roster": {k: dict(v) for k, v in CLASS_ROSTER.items()}, "stint": None, "remaining": None,
           "mode": "race"}
    svc, clock, path = _dash_service(ctx, path, multi=multi)
    along = along or {"A": -20.0, "B": -60.0, "C": -100.0}
    while clock[0] < until:
        clock[0] = round(clock[0] + 0.1, 3)
        for entry in along:
            along[entry] += 5.0
            svc.update({"entry": entry, "conn": entry.lower(), "name": "Max " + entry},
                       _sample(clock[0], along[entry], max(0, int(along[entry] // L) + 1)))
    return svc, clock, path, ctx


def t_the_desk_standings_carry_the_class_colours():
    svc, _clock, _path, ctx = _class_service()
    st = svc.standings()
    assert st["classes"] == ["H", "G"], st["classes"]
    assert st.get("class_colors") == {"H": "#c00", "G": "#0c0"}, \
        f"each class in the colour the viewers see: {st.get('class_colors')}"
    for info in ctx["roster"].values():
        info["carClass"] = "H"
    st = svc.standings()
    assert st["classes"] == [] and "class_colors" not in st, "one class: the desk payload as before"


def t_the_dashboard_carries_classes_in_order():
    svc, _clock, _path, _ctx = _class_service()
    svc._current().fastest_by_class = {"G": {"entry": "C", "driver": "Max C", "ms": 63000}}
    svc.set_settings({"finish_mode": "laps", "lap_count": 10})
    svc.tick()
    d = svc.dashboard()
    assert [c["name"] for c in d["classes"]] == ["H", "G"], d["classes"]
    assert [c["color"] for c in d["classes"]] == ["#c00", "#0c0"], \
        f"a class takes the first colour set for it: {d['classes']}"
    rows = _rows(d)
    assert [(rows[e]["class"], rows[e]["class_pos"]) for e in "ABC"] == [("H", 1), ("G", 1), ("G", 2)], rows
    assert rows["C"]["class_color"] == "#0c0", f"a row shows its class colour: {rows['C']}"
    assert rows["C"]["class_gap_s"] is not None and rows["B"]["class_gap_s"] == 0, rows
    g = d["classes"][1]
    assert g["laps"] is None, g
    assert d["classes"][0]["laps"] == 10, f"the leader's class runs the race lap count: {d['classes'][0]}"
    assert g["fastest"] == {"entry": "C", "driver": "Max C", "team": "", "ms": 63000}, g
    assert d["classes"][0]["fastest"] is None, d["classes"][0]


def t_a_class_header_lap_follows_the_overall_lap_rule():
    svc, _clock, _path, _ctx = _class_service(
        along={"A": -20.0, "B": -20.0 - 0.9 * L, "C": -40.0 - 0.9 * L}, until=70.0)
    svc.set_settings({"finish_mode": "laps", "lap_count": 10})
    svc.tick()
    d = svc.dashboard()
    rows = _rows(d)
    assert rows["A"]["laps"] == rows["B"]["laps"] + 1, rows
    h, g = d["classes"]
    assert h["lap"] == d["lap"]["leader"], f"the leader's class reads the overall LAP: {h} {d['lap']}"
    assert g["lap"] == d["lap"]["leader"] - 1, f"a class leader one lap down reads one less: {g} {d['lap']}"


def t_the_lobby_lap_reaches_the_crew_and_never_the_viewers():
    svc, _clock, _path, _ctx = _class_service()
    svc.tick()
    d = svc.dashboard()
    assert isinstance(d["lobby_lap"], int) and d["lobby_lap"] >= 1, \
        f"the cockpit's dashboard carries GT7's lobby lap: {d.get('lobby_lap')}"
    assert all(isinstance(c.get("lobby_lap"), int) for c in d["classes"]), \
        f"each class carries its lobby lap for the cockpit: {d['classes']}"
    assert "lobby_lap" not in json.dumps(dr.public_view(d)), "the public timing data never carries it"
    import league_service
    assert "lobby_lap" not in json.dumps(league_service.live_state("r", 1, d)), "nor does the league service"
    pub = dr.public_view(d)
    assert "count" in pub["lap"] and all("laps" in c for c in pub["classes"]), \
        f"a single-lobby race shows its lap count to the viewers: {pub['lap']}"
    d = dict(d, multi_lobby=True)
    pub = dr.public_view(d)
    assert set(pub["lap"]) == {"leader"} and all("laps" not in c for c in pub["classes"]), \
        f"in an endurance race the lap counts come from the stint lobbies and stay on the desks: {pub}"
    assert "multi_lobby" not in pub, "the flag itself stays off the public page"
    desk = dr.with_brands(svc.standings(), {})
    assert desk["lobby_lap"] == d["lobby_lap"] and set(desk["class_count"]) == {c["name"] for c in d["classes"]}, \
        f"GET /drivers/race gives the desks the lobby lap and the class counts: {desk.get('lobby_lap')} {desk.get('class_count')}"
    root = os.path.join(os.path.dirname(HERE), "src")
    for page in ("obs/drivers.html", "console/timing.html", "timing-host/worker.js"):
        with open(os.path.join(root, page), encoding="utf-8") as fh:
            assert "lobby_lap" not in fh.read(), f"{page} is seen by viewers and never shows the lobby lap"
    for page in ("cockpit/cockpit.html", "console/driver-desk.js"):
        with open(os.path.join(root, page), encoding="utf-8") as fh:
            assert "lobby_lap" in fh.read(), f"{page} shows the lobby lap to the crew"


def t_a_class_change_in_the_roster_reaches_the_next_tick():
    svc, _clock, _path, ctx = _class_service()
    svc.tick()
    ctx["roster"]["B"]["carClass"] = "H"
    svc.tick()
    rows = _rows(svc._snapshots[-1][1])
    assert (rows["B"]["class"], rows["B"]["class_pos"]) == ("H", 2), rows["B"]
    assert (rows["C"]["class"], rows["C"]["class_pos"]) == ("G", 1), rows["C"]


def t_a_rebuilt_race_knows_the_classes_before_its_first_lap():
    svc, _clock, _path, _ctx = _class_service()
    svc.tick()
    svc._race = None
    svc.update({"entry": "A", "conn": "a", "name": "Max A"}, _sample(9.0, 10.0, 1))
    assert svc._current()._classes == {"A": "H", "B": "G", "C": "G"}, \
        f"a lap timed before the next tick is filed under its class: {svc._current()._classes}"


def t_the_public_view_keeps_the_class_fields():
    svc, _clock, _path, _ctx = _class_service()
    svc._current().fastest_by_class = {"H": {"entry": "A", "driver": "Max A", "ms": 61000}}
    svc.tick()
    d = svc.dashboard()
    d["classes"][0]["secret"] = "x"
    d["classes"][0]["fastest"]["conn"] = "leak"
    d["entries"][0]["class_secret"] = "x"
    pub = dr.public_view(d)
    for key in ("class", "class_color", "class_pos", "class_gap_s", "class_interval_s", "class_lapped"):
        assert key in pub["entries"][0], f"{key} reaches the public page: {pub['entries'][0]}"
    assert "class_secret" not in pub["entries"][0], pub["entries"][0]
    desk = _rows(svc.standings())
    assert all(isinstance(desk[e]["class_gap_time_s"], float) for e in "ABC"), \
        f"the desks get the exact class gap: {desk}"
    assert isinstance(desk["C"]["class_interval_time_s"], float), f"the desks get the exact class interval: {desk['C']}"
    for row in d["entries"] + pub["entries"]:
        assert not {"class_gap_time_s", "class_interval_time_s", "gap_time_s", "interval_time_s"} & set(row), \
            f"an exact gap never reaches the dashboard or the public page: {row}"
    assert pub["classes"][0] == {"name": "H", "color": "#c00", "lap": d["classes"][0]["lap"],
                                 "laps": d["classes"][0]["laps"],
                                 "fastest": {"entry": "A", "driver": "Max A", "team": "Red Bulls",
                                             "ms": 61000}}, pub["classes"][0]
    assert pub["classes"][1]["fastest"] is None, pub["classes"][1]


def t_a_single_class_payload_is_unchanged():
    svc, _clock, _path, ctx = _class_service()
    for info in ctx["roster"].values():
        info["carClass"] = "G"
    ctx["roster"]["C"]["carClass"] = ""
    svc.tick()
    d = svc.dashboard()
    assert d["classes"] == [], d["classes"]
    assert all(r.get("class_pos") is None and r.get("class_color") is None for r in d["entries"]), d["entries"]
    plain, plain_clock, _p = _dash_service({"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"})
    _feed(plain, plain_clock, "A", "a", -20.0, 6.0)
    plain.tick()
    assert set(d["entries"][0]) == set(plain.dashboard()["entries"][0]), \
        "one class adds no row fields to the payload"
    pub = dr.public_view(d)
    assert "classes" not in pub and not any(k.startswith("class") for r in pub["entries"] for k in r), pub


def t_class_fastest_laps_survive_a_restart():
    svc, _clock, path, ctx = _class_service()
    race = svc._current()
    race.fastest = {"entry": "A", "driver": "Max A", "ms": 61000}
    race.fastest_by_class = {"H": dict(race.fastest), "G": {"entry": "C", "driver": "Max C", "ms": 63000}}
    svc.save_fastest()
    race.fastest_by_class["G"] = {"entry": "B", "driver": "Max B", "ms": 62500}
    svc.save_fastest()
    again, _c, _p = _dash_service(ctx, path)
    assert again._current().fastest_by_class == {
        "H": {"entry": "A", "driver": "Max A", "ms": 61000},
        "G": {"entry": "B", "driver": "Max B", "ms": 62500}}, \
        f"a new class lap is saved even when the overall lap stays: {again._current().fastest_by_class}"
    again.set_fastest("rc:Anna")
    voided, _c, _p = _dash_service(ctx, path)
    assert voided._current().fastest is None and voided._current().fastest_by_class == {
        "G": {"entry": "B", "driver": "Max B", "ms": 62500}}, \
        f"voiding the overall lap keeps the other class laps: {voided._current().fastest_by_class}"
    moved = dr.Service(path, pick=lambda: {"id": "other"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: 0.0, context=lambda: ctx)
    assert moved._current().fastest_by_class == {}, "class laps on another layout are not this race's"


def t_a_damaged_class_lap_is_not_loaded():
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "fastest.json")
        by_class = {"G": {"entry": "B", "driver": "Max B", "ms": 62000},
                    "H": {"entry": "A", "driver": "Ann\u202e", "ms": 61000},
                    "x" * 25: {"entry": "C", "driver": "Max C", "ms": 61000},
                    "": {"entry": "C", "driver": "Max C", "ms": -1}}
        with open(f, "w", encoding="utf-8") as fh:
            json.dump({"track": "t", "by_class": by_class}, fh)
        assert dr._saved_fastest_by_class(dr._read_json(f), "t") == {"G": {"entry": "B", "driver": "Max B", "ms": 62000}}, \
            "only valid class laps load, without an overall lap"
        assert dr._saved_fastest_by_class(dr._read_json(f), "u") == {}, "another layout loads none"


def t_a_hand_set_fastest_lap_moves_between_classes():
    svc, _clock, path, ctx = _class_service()
    svc.tick()
    race = svc._current()
    race.fastest = {"entry": "B", "driver": "Max B", "ms": 60000}
    race.fastest_by_class = {"G": dict(race.fastest), "H": {"entry": "A", "driver": "Max A", "ms": 62000}}
    svc.set_fastest("rc:Anna", "A", "Max A", 61000)
    assert svc._current().fastest_by_class == {"H": {"entry": "A", "driver": "Max A", "ms": 61000}}, \
        f"the replaced lap leaves its class, the set lap is its class's: {svc._current().fastest_by_class}"
    again, _c, _p = _dash_service(ctx, path)
    assert again._current().fastest_by_class == svc._current().fastest_by_class, "the hand-set lap is saved"


def _fastest_service():
    svc, _clock, path, ctx = _class_service()
    svc.tick()
    race = svc._current()
    race.fastest = {"entry": "A", "driver": "Max A", "ms": 60000}
    race.fastest_by_class = {"H": dict(race.fastest), "G": {"entry": "B", "driver": "Max B", "ms": 62000}}
    return svc, path, ctx


def t_race_control_voids_one_class_fastest_lap():
    svc, path, ctx = _fastest_service()
    svc.set_fastest("rc:Anna", cls="G")
    race = svc._current()
    assert race.fastest_by_class == {"H": {"entry": "A", "driver": "Max A", "ms": 60000}}, \
        f"only the class's lap goes: {race.fastest_by_class}"
    assert race.fastest == {"entry": "A", "driver": "Max A", "ms": 60000}, "the overall lap stays"
    rec = _audit(path)[-1]
    assert (rec["who"], rec["action"], rec["class"], rec.get("cleared")) == ("rc:Anna", "fastest", "G", True), rec
    svc.set_fastest("rc:Anna", cls="H")
    assert svc._current().fastest_by_class == {} and svc._current().fastest is not None, \
        "voiding the class of the overall lap keeps the overall lap"
    again, _c, _p = _dash_service(ctx, path)
    assert again._current().fastest_by_class == {} and again._current().fastest["ms"] == 60000, "the void is saved"


def t_race_control_sets_one_class_fastest_lap():
    svc, path, _ctx = _fastest_service()
    st = svc.set_fastest("rc:Anna", "C", "Max C", 61500, cls="G")
    race = svc._current()
    assert race.fastest_by_class["G"] == {"entry": "C", "driver": "Max C", "ms": 61500}, race.fastest_by_class
    assert race.fastest == {"entry": "A", "driver": "Max A", "ms": 60000} and \
        race.fastest_by_class["H"]["ms"] == 60000, "the overall lap and the other class stay"
    rec = _audit(path)[-1]
    assert (rec["action"], rec["class"], rec["entry"], rec["ms"]) == ("fastest", "G", "C", 61500), rec
    assert st["class_fastest"]["G"]["entry"] == "C" and st["class_fastest"]["H"]["entry"] == "A", \
        f"the desk sees each class's lap: {st.get('class_fastest')}"
    for bad in ({"entry": "A", "driver": "Max A", "ms": 61000, "cls": "G"},
                {"cls": "X"}, {"cls": ""}, {"cls": "G\ud800"}, {"cls": ["G"]}, {"cls": "x" * 25}):
        try:
            svc.set_fastest("rc:Anna", **bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} must be refused")
    assert svc._current().fastest_by_class["G"]["entry"] == "C", "a refused change leaves the lap"


def t_voiding_a_class_without_a_fastest_lap_changes_nothing():
    svc, path, _ctx = _fastest_service()
    svc.set_fastest("rc:Anna", cls="G")
    before = len(_audit(path))
    svc.set_fastest("rc:Anna", cls="G")
    assert len(_audit(path)) == before, f"no lap to void, no audit line: {_audit(path)[before:]}"
    svc.set_fastest("rc:Anna")
    svc.set_fastest("rc:Anna")
    assert [r.get("cleared") for r in _audit(path)[before:]] == [True], \
        f"the overall void works the same way: {_audit(path)[before:]}"


def t_a_class_fastest_lap_audit_is_written_first():
    svc, _path, _ctx = _fastest_service()
    svc._log = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("audit failed"))
    try:
        svc.set_fastest("rc:Anna", cls="G")
    except RuntimeError:
        pass  # expected
    assert "G" in svc._current().fastest_by_class, "a failed audit leaves the class lap"


def t_the_desk_sees_no_class_fastest_laps_outside_class_mode():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, _clock, _path = _dash_service(ctx)
    assert "class_fastest" not in svc.standings(), "one class: the desk payload as before"
    try:
        svc.set_fastest("rc:Anna", cls="H")
    except ValueError:
        return
    raise AssertionError("a class outside class mode is refused")


def _class_of(d, name):
    return [c for c in d["classes"] if c["name"] == name][0]


def t_the_field_lobby_brings_its_stints_class_lap_counts():
    svc, _clock, path, ctx = _class_service(multi=True)
    svc.set_stints(1, None, [{"g": 54, "Z": 9}])
    assert svc.standings().get("class_laps") == {"G": 54}, \
        f"the desks see the count under the roster's spelling, an unknown class is dropped: {svc.standings().get('class_laps')}"
    svc.set_stints(1, None, [{"G": 50}])
    assert svc.standings()["class_laps"] == {"G": 50}, "a changed count replaces it"
    svc.set_stints(1, None, [{}])
    assert svc.standings()["class_laps"] == {}, "a lobby without a count clears it"
    svc.set_stints(2, None, [{"G": 40}, {"G": 30}])
    assert svc.standings()["class_laps"] == {"G": 40}, "lobby 1 runs the first stint's counts"
    svc._current().restore_lobbies({"A": 2})
    assert svc.standings()["class_laps"] == {"G": 30}, "once a team changed into lobby 2, its stint's counts"
    svc.set_stints(2, None, [{"G": 40}])
    assert svc.standings()["class_laps"] == {}, "a lobby past the rows handed over has no count"
    for bad in ({"G": 0}, {"G": 1000}, {"G": "5"}, {"G": True}, {"G": 5.0}, {"": 5}, {5: 5}, [("G", 5)], None):
        svc.set_stints(2, None, [{"G": 40}, bad])
        assert svc.standings()["class_laps"] == {}, f"{bad!r} is no count"
    svc.set_stints(2, None, [{"G": 40}, {"H": 54}])
    for info in ctx["roster"].values():
        info["carClass"] = "H"
    assert svc.standings()["class_laps"] == {}, "outside class mode no class has a count"


def t_a_single_lobby_keeps_its_class_lap_counts_in_the_event_settings():
    svc, _clock, path, _ctx = _class_service()
    svc.set_settings({"class_laps": {"G": 54}}, who="race_control:rc")
    assert dr.read_settings(path)["class_laps"] == {"G": 54}, "the count is an event setting, no Sheet"
    svc.set_stints(1, None, [{"G": 30}])
    assert svc.standings()["class_laps"] == {"G": 54}, "a single lobby ignores a Schedule row's count"
    svc.set_settings({"class_laps": {"H": 60}})
    assert dr.read_settings(path)["class_laps"] == {"G": 54, "H": 60}, "one class changes, the others stay"
    svc.set_settings({"class_laps": {"G": None}})
    assert dr.read_settings(path)["class_laps"] == {"H": 60}, "null clears one class"
    rec = _audit(path)[-1]
    assert (rec["action"], rec["class_laps"]) == ("settings", {"G": None}), rec
    again, _c, _p = _dash_service(_ctx, path)
    assert again.standings()["class_laps"] == {"H": 60}, "a relay restart keeps them"
    assert svc.standings()["lap_classes"] == ["G", "H"], "every class gets a field, in a stable order"
    svc.set_settings({"class_laps": {" g ": 9}})
    assert dr.read_settings(path)["class_laps"]["G"] == 9, "the class takes the roster's spelling"
    for bad in ({"G": 0}, {"G": 1000}, {"G": "5"}, {"G": True}, {"": 5}, {"x" * 25: 5}, ["G"], {"G": 5.0},
                {"GT-3": 5}):
        try:
            svc.set_settings({"class_laps": bad})
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} must be refused")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"class_laps": {"G": 7, "H": "x"}}, fh)
    assert dr.read_settings(path)["class_laps"] == dr.DEFAULTS["class_laps"] == {}, \
        "a damaged hand edit falls back to none"


def t_a_class_lap_count_below_the_leader_lap_is_kept():
    svc, _clock, path, _ctx = _class_service()
    svc.correct("rc:Anna", "A", 27 * L, 0, "test")
    svc.correct("rc:Anna", "A", 28 * L, 0, "test")
    svc.correct("rc:Anna", "B", 27 * L, 0, "test")
    svc.correct("rc:Anna", "B", 27 * L, 0, "test")
    svc.set_settings({"lap_count": 99})
    svc.tick()
    before = svc.dashboard()
    assert _class_of(before, "G")["lap"] >= 55, before["classes"]
    svc.set_settings({"class_laps": {"G": 54}})
    st = svc.standings()
    assert st["state"] == before["state"] and st.get("class_laps") == {"G": 54}, st["state"]
    svc.tick()
    after = svc.dashboard()
    assert _class_of(after, "G")["laps"] == 54 and after["state"] == before["state"], after["classes"]
    assert not any(r["finished"] for r in after["entries"]), "a class lap count never finishes a car"


def _class_flag_service():
    """H's A takes the flag on lap 3 of 3 while G's B and C run on."""
    ctx = {"roster": {k: dict(v) for k, v in CLASS_ROSTER.items()}, "stint": None, "remaining": None,
           "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    svc.set_settings({"finish_mode": "laps", "lap_count": 3})
    along, speed = {"A": -10.0, "B": -30.0, "C": -50.0}, {"A": 60.0, "B": 40.0, "C": 35.0}

    def drive(until):
        while clock[0] < until:
            clock[0] = round(clock[0] + 0.1, 3)
            for entry in along:
                along[entry] += speed[entry] / 10
                svc.update({"entry": entry, "conn": entry.lower(), "name": "Max " + entry},
                           _sample(clock[0], along[entry], max(0, int(along[entry] // L) + 1), speed[entry]))
    return svc, drive, ctx


def t_a_class_lap_stops_at_the_class_count_once_the_flag_is_out():
    svc, drive, ctx = _class_flag_service()
    drive(3 * L / 60 - 1)
    svc.set_settings({"class_laps": {"G": 1}})
    svc.tick()
    assert _class_of(svc.dashboard(), "G")["lap"] == 2, "before the flag the class lap may pass its count"
    drive(3 * L / 60 + 1)
    svc.tick()
    d = svc.dashboard()
    assert d["state"] == "finishing", d["state"]
    assert (_class_of(d, "G")["lap"], _class_of(d, "G")["laps"]) == (1, 1), \
        f"after the flag the class header never reads past its count: {d['classes']}"
    assert _class_of(dr.public_view(d), "G")["lap"] == 1, "the public page reads the same class lap"
    svc.set_settings({"class_laps": {"G": 2}})
    st = svc.standings()
    assert st["class_lap"] == {"H": 3, "G": 2}, f"the desks read the changed class count at once: {st['class_lap']}"


def t_the_schedule_laps_belong_to_the_first_named_class():
    roster = {"A": {"number": "1", "carClass": ""}, "B": {"number": "2", "carClass": "H"},
              "C": {"number": "3", "carClass": "G"}}
    svc, clock, _path = _dash_service({"roster": roster, "stint": None, "remaining": None, "mode": "race"})
    along = {"A": -20.0, "B": -60.0, "C": -100.0}
    while clock[0] < 6.0:
        clock[0] = round(clock[0] + 0.1, 3)
        for entry in along:
            along[entry] += 5.0
            svc.update({"entry": entry, "conn": entry.lower(), "name": "Max " + entry},
                       _sample(clock[0], along[entry], max(0, int(along[entry] // L) + 1)))
    svc.set_settings({"finish_mode": "laps", "lap_count": 10})
    svc.tick()
    d = svc.dashboard()
    assert [(c["name"], c["laps"]) for c in d["classes"]] == [("H", 10), ("G", None), ("", None)], \
        f"the Schedule laps go to the first named class, never to the unclassed group: {d['classes']}"


def t_a_class_lap_count_waits_for_the_final_lobby():
    ctx = {"roster": {k: dict(v) for k, v in CLASS_ROSTER.items()}, "stint": None, "remaining": None,
           "mode": "race"}
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: True, clock=lambda: clock[0], context=lambda: ctx)
    along = {"A": -20.0, "B": -60.0, "C": -100.0}
    while clock[0] < 6.0:
        clock[0] = round(clock[0] + 0.1, 3)
        for entry in along:
            along[entry] += 5.0
            svc.update({"entry": entry, "conn": entry.lower(), "name": "Max " + entry},
                       _sample(clock[0], along[entry], max(0, int(along[entry] // L) + 1)))
    svc.set_stints(2, None, [{"G": 26}, {"G": 20}])
    svc.tick()
    assert _class_of(svc.dashboard(), "G")["laps"] is None, \
        f"outside the final lobby no class shows a count in race laps: {svc.dashboard()['classes']}"
    st = svc.standings()
    assert st["class_laps"] == {"G": 26}, "the desks see the lobby's own count"
    assert st["class_lobby_lap"] == {"H": 1, "G": 1}, \
        f"every class shows the crew its lap of the lobby on air: {st['class_lobby_lap']}"


BAD = "G\ud800"   # a lone surrogate: valid JSON, never valid UTF-8


def _file(doc):
    path = os.path.join(tempfile.mkdtemp(), "actions.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    return path


def t_a_fastest_lap_without_valid_text_is_dropped():
    path = _file({"track": "t", "entry": BAD, "driver": "Max", "ms": 60000})
    got = dr._saved_fastest(dr._read_json(path), "t")
    assert got is None, got


def t_a_class_fastest_lap_without_valid_text_is_dropped():
    lap = {"entry": "B", "driver": "Max B", "ms": 62000}
    path = _file({"track": "t", "by_class": {BAD: lap, "G": lap, "H": dict(lap, entry=BAD)}})
    got = dr._saved_fastest_by_class(dr._read_json(path), "t")
    assert got == {"G": lap}, got


def t_a_qualifying_correction_without_valid_text_is_dropped():
    path = _file({"qualifying": {"": {BAD: 60000, "A": 61000}}})
    assert dr._saved_quali(path, "") == {"A": 61000}, dr._saved_quali(path, "")


def t_an_added_qualifying_lap_without_valid_values_is_dropped():
    ok = {"best": 90000, "last": 91000, "ts": 5.0}
    path = _file({"quali_laps": {"": {BAD: ok, "A": ok, "B": dict(ok, best=0), "C": dict(ok, last="1:30"),
                                      "D": dict(ok, ts=True), "E": "x"}}})
    assert dr._saved_quali_laps(path, None) == {"A": ok}, dr._saved_quali_laps(path, None)


def t_a_stored_gt7_lap_without_valid_values_is_dropped():
    path = _file({"quali_gt7": {"Q1": {BAD: [90000, 5.0], "A": [90000, 5.0], "B": [0, 5.0], "C": [90000, True],
                                       "D": [90000], "E": "x"}}})
    assert dr._saved_quali_gt7(path, "Q1") == {"A": (90000, 5.0)}, dr._saved_quali_gt7(path, "Q1")


def t_a_tyre_compound_without_valid_text_is_dropped():
    ok = {"code": "RM", "who": "rc:Anna", "ts": 1.0}
    path = _file({"compounds": {BAD: ok, "A": ok, "B": dict(ok, who=BAD)}})
    assert dr._saved_compounds(path) == {"A": ok}, dr._saved_compounds(path)


def t_a_retirement_without_valid_text_is_dropped():
    path = _file({"retired": [BAD, "A"]})
    assert dr._saved_retired(path) == ["A"], dr._saved_retired(path)


def t_a_correction_or_rejoin_without_valid_text_is_dropped():
    path = _file({"corrections": {BAD: [5.0, 0], "A": [5.0, 0]}, "rejoin": [BAD, "A"]})
    assert dr._saved_actions(path) == ({"A": (5.0, 0)}, ["A"]), dr._saved_actions(path)


def t_a_driver_name_without_valid_text_is_dropped():
    path = _file({"driver_names": [[BAD, "", "Kim"], ["A", "", "Kim"]]})
    assert dr._saved_overrides(path) == [["A", "", "Kim"]], dr._saved_overrides(path)


def t_class_fastest_laps_show_the_driver_name_override():
    svc, _clock, path, _ctx = _class_service()
    svc.set_driver_name("director:Bo", "C", "Kim Berg", driver="Max C")
    race = svc._current()
    race.fastest_by_class = {"G": {"entry": "C", "driver": "Max C", "ms": 63000}}
    svc.tick()
    g = [c for c in svc.dashboard()["classes"] if c["name"] == "G"][0]
    assert g["fastest"]["driver"] == "Kim Berg", g
    assert dr._read_json(svc._fastest_path())["by_class"]["G"]["driver"] == "Max C", \
        "the file keeps the registered name"


def t_the_result_source_carries_roster_teams_best_laps_and_the_confirmed_fastest_lap():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    d = tempfile.mkdtemp()
    path = os.path.join(d, "driver-race.json")
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good", "track": "Spa"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: clock[0], wall=lambda: 5000.0 + clock[0],
                     context=lambda: ctx, recording_dir=d)
    svc.open_recording()
    _feed(svc, clock, "A", "a", -20.0, 6.0)
    svc.tick()
    _feed(svc, clock, "B", "b", -60.0, 9.0)
    svc.set_fastest("rc:Anna", "B", "Max B", 61234)
    svc.finish()
    svc.tick()
    assert svc.race_state() == "finished"
    src = svc.result_source()
    assert src["state"] == "finished" and src["track_name"] == "Spa", src
    assert src["fastest"] == {"entry": "B", "driver": "Max B", "team": "", "ms": 61234}, src["fastest"]
    a, b = src["entries"]
    assert (a["pos"], a["entry"], a["number"], a["team"]) == (1, "A", "1", "Red Bulls"), a
    assert b["best_ms"] == 61234 and a["best_ms"] is None, "a hand-set fastest lap is its car's best lap"
    assert src["audit_path"].endswith(dr.AUDIT) and src["started_at"] is not None, src
    flat = json.dumps(src["entries"])
    for leak in ("conn", "quiet_s", "distance_m", "fuel_l", "compound", "x", "z"):
        assert '"%s"' % leak not in flat, f"{leak} is no part of a result row"
    assert svc.store_result({"ref": "M", "race": "leg-1", "finished_at": 1.0, "body": {}}) is True
    _flush(svc)
    import race_recording
    assert race_recording.stored_results(svc._recorder()._store.path)[0]["race"] == "leg-1"


def t_without_a_recording_the_result_source_still_has_the_classification():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, clock, _path = _dash_service(ctx)
    _feed(svc, clock, "A", "a", -20.0, 3.0)
    src = svc.result_source()
    assert [r["entry"] for r in src["entries"]] == ["A", "B"] and src["disconnects"] == [], \
        "every roster entry stands in the classification"
    assert src["started_at"] is None
    assert svc.store_result({"ref": "M", "race": "leg-1", "finished_at": 1.0, "body": {}}) is False, \
        "no recording to keep it in"
    assert svc.race_state() is None, "no dashboard tick yet"


def t_a_race_start_is_noted_in_the_audit_log():
    svc, _clock, path = _dash_service({"roster": ROSTER, "mode": "race"})
    svc.mark_race_start()
    with open(dr.audit_path_for(path), encoding="utf-8") as fh:
        last = json.loads(fh.read().splitlines()[-1])
    assert (last["action"], last["who"]) == ("race_start", "race"), last


class _GridCar:
    """A car whose lap counter reads 1 on a grid behind the line and steps at the end of
    lap 1, not when the start crosses the line."""

    def __init__(self, entry, along):
        self.reg = {"entry": entry, "conn": entry.lower(), "name": entry}
        self.along = along

    def lap(self):
        return max(1, int(self.along // L) + 1)


def _run(svc, clock, cars, speed, seconds):
    """Drive every car at `speed` m/s (0 stands) for `seconds`, ticking twice a second;
    returns how many race starts the service handed out."""
    starts = 0
    for _ in range(int(seconds * 10)):
        clock[0] += 0.1
        for car in cars:
            car.along += speed / 10
            svc.update(car.reg, _sample(clock[0], car.along, car.lap(), speed))
        if round(clock[0] * 10) % 5 == 0:
            svc.tick()
            starts += svc.take_race_start() is not None
    return starts


def _practice_then_grid(formation=False, multi=False):
    svc, clock = _service([{"id": "good"}], multi=multi)
    svc.set_settings({"formation": formation})
    cars = [_GridCar("A", -20.0), _GridCar("B", -40.0)]
    starts = _run(svc, clock, cars, 50.0, L / 50 * 3)
    assert svc.race_state() == "racing" and starts == 0, \
        f"lobby laps count for the race model but start nothing without Race start: {starts}"
    assert svc.standings()["race_started"] is False, "lobby laps before Race start are no race under way"
    return svc, clock, cars


def t_race_start_clears_the_lobby_laps_and_starts_from_the_grid():
    svc, clock, cars = _practice_then_grid()
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    out = svc.race_start("race_control:dave")
    assert out["start_armed"] is True and out["start_rearmed"] is False, out
    assert out["last_action"]["action"] == "race_start_arm" and out["last_action"]["who"] == "race_control:dave"
    assert _run(svc, clock, cars, 0.0, 3) == 0 and svc.race_state() == "waiting", \
        f"a car standing on the grid on lap 1 does not count yet: {svc.race_state()}"
    assert svc.standings()["race_started"] is False, "before the first race lap no race is under way"
    assert _run(svc, clock, cars, 50.0, 3) == 1, "the first race lap hands out the start once"
    assert svc.standings()["race_started"] is True, "the armed race is under way"
    assert _run(svc, clock, cars, 50.0, L / 50) == 0 and svc.standings()["start_armed"] is False, \
        "the arm is one-shot"


def t_race_start_pressed_again_says_it_re_arms():
    svc, _clock = _service([{"id": "good"}])
    assert svc.standings()["start_armed"] is False
    assert svc.race_start("tailnet")["start_rearmed"] is False, "the first press arms"
    assert svc.race_start("tailnet")["start_rearmed"] is True, "a second press says it arms again"


def t_after_race_start_the_formation_lap_starts_nothing_until_lap_two():
    svc, clock, cars = _practice_then_grid(formation=True)
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    svc.race_start("tailnet")
    assert _run(svc, clock, cars, 40.0, L / 40) == 0, "the formation lap is no race lap"
    assert cars[0].lap() == 1
    assert _run(svc, clock, cars, 40.0, 3) == 1 and cars[0].lap() == 2, "lap 2 is the first race lap"


def t_race_start_works_in_an_endurance_race():
    svc, clock, cars = _practice_then_grid(multi=True)
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    assert _run(svc, clock, cars, 0.0, 2) == 0 and all(e.held for e in svc._race._entries.values()), \
        "the counter drop holds each entry and keeps its distance"
    svc.race_start("tailnet")
    assert _run(svc, clock, cars, 0.0, 2) == 0 and svc.race_state() == "waiting", \
        f"Race start drops the held distances: {svc.race_state()}"
    assert _run(svc, clock, cars, 50.0, 3) == 1, "the first race lap hands out the start"


def t_a_race_reset_keeps_the_arm_and_a_new_event_drops_it():
    svc, clock = _service([{"id": "good"}])
    gen = svc.start_generation()
    svc.race_start("tailnet")
    assert svc.start_generation() != gen, "an arm starts a new start generation"
    svc._race_started = svc._start_due = True
    gen = svc.start_generation()
    svc.reset("tailnet")
    assert svc.take_race_start() is None, "a race reset drops a start not yet taken"
    assert svc.standings()["race_started"] is False and svc.start_generation() != gen, \
        "a race reset ends the race under way and any waiting start"
    svc.reset("tailnet")
    assert svc.standings()["start_armed"] is True, "a race reset keeps a pending Race start"
    svc._race_started = True
    svc.unlock_start("tailnet", "keep")
    svc._race_started = True
    gen = svc.start_generation()
    svc.new_event()
    assert svc.start_unlock() is None, "a new event drops a pending unlock"
    assert svc.standings()["start_armed"] is False, "a new event drops the arm"
    assert svc.standings()["race_started"] is False and svc.start_generation() != gen, \
        "a new event ends the race under way and any waiting start"


def t_race_start_checks_its_lock_inside_the_race_lock():
    svc, clock, cars = _practice_then_grid()
    race = svc._race
    svc._race_started = True              # the first race lap counted after the route's check
    try:
        svc.race_start("tailnet")
    except dr.RaceStartLocked as exc:
        assert "a race is under way" in str(exc), exc
    else:
        raise AssertionError("a race that just started is never wiped by a late press")
    assert svc._race is race and svc.standings()["last_action"]["action"] != "race_start_arm", \
        "a refused press changes nothing"
    svc._race_started = False
    try:
        svc.race_start("tailnet", locked=lambda: "the race timer runs: reset the timer first")
    except dr.RaceStartLocked as exc:
        assert "timer runs" in str(exc), exc
    else:
        raise AssertionError("the timer's lock is checked under the race lock too")
    assert svc.race_start("tailnet", locked=lambda: None)["start_armed"] is True


def t_a_taken_start_carries_its_generation():
    svc, clock, cars = _practice_then_grid()
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    svc.race_start("tailnet")
    gen = svc.start_generation()
    taken = []
    for _ in range(80):
        clock[0] += 0.1
        for car in cars:
            car.along += 5.0
            svc.update(car.reg, _sample(clock[0], car.along, car.lap(), 50.0))
        svc.tick()
        got = svc.take_race_start()
        if got is not None:
            taken.append(got)
    assert len(taken) == 1 and taken[0][1] == gen and taken[0][0] is True, \
        f"one start, with the generation it was taken under: {taken}"


def _armed_race_under_way(formation=False):
    svc, clock, cars = _practice_then_grid(formation)
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    svc.race_start("tailnet")
    assert _run(svc, clock, cars, 50.0, 3) == 1 and svc.race_started()
    for car, grid in zip(cars, (-20.0, -40.0), strict=True):
        car.along = grid
    return svc, clock, cars


def _takes(svc, clock, cars, steps=30):
    taken = []
    for _ in range(steps):
        clock[0] += 0.1
        for car in cars:
            car.along += 5.0
            svc.update(car.reg, _sample(clock[0], car.along, car.lap(), 50.0))
        svc.tick()
        got = svc.take_race_start()
        if got is not None:
            taken.append(got)
    return taken


def _locked_by(svc, **kw):
    try:
        svc.race_start("race_control:dave", **kw)
    except dr.RaceStartLocked as exc:
        return str(exc)
    return None


def t_the_director_unlocks_race_start_once_and_keeps_the_timer():
    svc, clock, cars = _armed_race_under_way()
    timer_runs = lambda: "the race timer runs, reset the timer first for a new race"  # noqa: E731
    out = svc.unlock_start("director:bob", "keep")
    assert out["race_started"] is False and out["start_unlock"] == "keep", out
    assert out["last_action"]["action"] == "race_start_unlock" and out["last_action"]["who"] == "director:bob"
    assert _locked_by(svc, locked=timer_runs) is None, "keep lets Race start past the running timer"
    st = svc.standings()
    assert st["start_unlock"] == "keep" and st["start_timer"] is False, \
        f"keep holds until the new race counts, and that race starts no timer: {st['start_unlock']}"
    assert _locked_by(svc, locked=timer_runs) is None, "a false start before the first lap needs no second unlock"
    taken = _takes(svc, clock, cars)
    assert len(taken) == 1 and taken[0][0] is False, f"keep: the next race starts no timer: {taken}"
    assert svc.race_started(), "the restarted race is under way again"
    assert svc.start_unlock() is None, "the counting race uses the unlock up"
    assert "under way" in (_locked_by(svc, locked=timer_runs) or ""), "one unlock, one race"


def t_a_fresh_unlock_still_checks_the_timer_and_starts_it():
    svc, clock, cars = _armed_race_under_way()
    svc.unlock_start("tailnet", "fresh")
    assert "timer runs" in (_locked_by(svc, locked=lambda: "the race timer runs, reset") or ""), \
        "fresh relies on the timer reset, it does not skip the timer lock"
    assert _locked_by(svc, locked=lambda: None) is None
    assert svc.start_unlock() == "fresh" and svc.standings()["start_timer"] is True, \
        "fresh holds until the new race counts and that race starts the timer"
    assert _locked_by(svc, locked=lambda: None) is None, "a false start before the first lap is allowed"
    taken = _takes(svc, clock, cars)
    assert len(taken) == 1 and taken[0][0] is True, f"fresh: the first race lap hands out a timer start: {taken}"


def t_the_race_lock_and_a_pending_unlock_survive_a_relay_restart():
    svc, clock, cars = _armed_race_under_way()
    again = dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: clock[0])
    assert again.race_started(), "a relay restart keeps the race under way"
    svc.unlock_start("tailnet", "keep")
    again = dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: clock[0])
    assert not again.race_started() and again.start_unlock() == "keep" \
        and again.standings()["start_timer"] is False, "a pending unlock survives a restart"
    svc.reset("tailnet")
    again = dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: clock[0])
    assert again.start_unlock() is None, "a race reset clears the saved unlock"
    svc._race_started = True
    svc._save_start_state()
    svc.reset("tailnet")
    again = dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: clock[0])
    assert not again.race_started(), "a race reset clears the saved race lock"
    svc._race_started = True
    svc._save_start_state()
    svc.new_event()
    again = dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: clock[0])
    assert not again.race_started(), "a new event clears the saved race lock"


def t_the_first_counting_lap_shows_as_the_last_change():
    svc, _clock = _service([{"id": "good"}])
    svc.mark_race_start()
    la = svc.standings()["last_action"]
    assert la["action"] == "race_start" and la["who"] == "race", f"the desks show when the race started: {la}"


def t_a_race_reset_keeps_a_keep_arm_from_starting_the_timer():
    svc, clock, cars = _armed_race_under_way()
    svc.unlock_start("director:bob", "keep")
    svc.race_start("race_control:dave")
    svc.reset("tailnet")
    taken = _takes(svc, clock, cars)
    assert len(taken) == 1 and taken[0][0] is False, f"a reset keeps the keep arm's no-timer start: {taken}"


def t_the_unlock_takes_only_fresh_or_keep():
    svc, _clock = _service([{"id": "good"}])
    try:
        svc.unlock_start("tailnet", "maybe")
    except ValueError:
        pass  # expected
    else:
        raise AssertionError("the unlock names what the timer does")


def t_qualifying_has_no_race_state_and_never_starts_the_race():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: clock[0], enabled=lambda: False,
                     context=lambda: {"mode": "qualifying", "segment": 1})
    svc.race_start("tailnet")
    cars = [_GridCar("A", -20.0)]
    assert _run(svc, clock, cars, 50.0, L / 50 * 2) == 0
    assert svc.race_state() is None, "qualifying snapshots carry no race state"


OFFSET = 500.0   # the race clock runs this far behind the wall


def _crash_service(d=None, offset=OFFSET, wall=None, trace=lambda _i: TRACE, pick=None, multi=False):
    """A recorded race whose own clock runs `offset` seconds behind the wall."""
    d = d or tempfile.mkdtemp()
    wall = wall if wall is not None else [1000.0]
    pick = pick or [{"id": "good"}]
    path = os.path.join(d, "driver-race.json")
    if not os.path.exists(path):
        dr.write_settings(path, {"formation": False})
    svc = dr.Service(path, pick=lambda: pick[0], trace_for=trace, multi_lobby=lambda: multi,
                     clock=lambda: wall[0] - offset, wall=lambda: wall[0], recording_dir=d)
    svc.open_recording()
    if multi:
        svc.set_stints(3, 3)
    return svc, wall, d


class _Sender:
    """Hands a test car's samples to the service, as the relay does."""

    def __init__(self, svc):
        self.svc = svc

    def update(self, entry, conn, name, sample):
        self.svc.update({"entry": entry, "conn": conn, "name": name}, dict(sample, mono=sample["t"]))


def _three(svc):
    from test_race_distance import Car
    return [Car(_Sender(svc), e, e.lower(), L - g) for e, g in (("A", 15), ("B", 115), ("C", 215))]


def _ticking(svc, wall, cars, speeds, seconds, offset=OFFSET):
    """Drive the cars on the race clock and tick once a second, as the relay does."""
    from test_race_distance import _drive
    for _ in range(int(seconds)):
        if cars:
            _drive(svc._current(), cars, speeds, wall[0] - offset, 1)
        wall[0] += 1.0
        svc.tick()


def _crash(recording=True, fix=0.0):
    """A, B and C 100 m apart at 50 m/s, a sample every second from 1001 to 1050, B
    corrected by `fix` metres at 1020; the lobby goes silent and Race Control presses
    RED FLAG 5 s later."""
    from test_race_distance import _drive
    svc, wall, d = _crash_service()
    cars = _three(svc)
    if recording:
        svc.recording_start("pit")
        _ticking(svc, wall, cars, [50] * 3, 20)
        if fix:
            svc.correct("rc:Anna", "B", fix, 0, "missed a cut")
        _ticking(svc, wall, cars, [50] * 3, 30)
    else:
        wall[0] = _drive(svc._current(), cars, [50] * 3, wall[0] - OFFSET, 50) + OFFSET
    wall[0] += 5.0
    svc.red_flag("rc:Anna")
    return svc, wall, d, cars


def _restart_lobby(svc, wall, cars, out=("A",)):
    """Every car in `cars` moves to the restart lobby's box; the cars in `out` leave it."""
    from test_race_distance import _new_lobby
    for car in cars:
        _new_lobby(car, L - 15)
    _ticking(svc, wall, cars, [None] * len(cars), 3)
    for car in cars:
        car.box = car.entry not in out
    _ticking(svc, wall, cars, [None if c.box else 40 for c in cars], 5)


def _refusal(fn):
    try:
        fn()
    except ValueError as exc:
        return str(exc)
    return None


def _places_of(st):
    return {p["entry"]: p for p in st["restart"]["places"]}


def _events(svc, kind=None):
    return sorted((e for e in svc.recording_status()["events"] if (e.get("kind") == "red_flag") == (kind == "red_flag")),
                  key=lambda e: e["id"])


def t_only_a_dc_confirmed_before_the_press_counts_before_the_flag():
    svc, wall, _d = _crash_service()
    svc.recording_start("pit")
    cars = _three(svc)
    _ticking(svc, wall, cars, [50] * 3, 50)
    _ticking(svc, wall, cars[2:], [50], 10)                        # A and B go quiet, C drives on
    ids = {e["entry"]: e["id"] for e in _events(svc) if e["state"] == "suspected"}
    assert set(ids) == {"A", "B"}, ids
    svc.recording_decide("rc:Anna", ids["A"], "confirm")
    places = _places_of(svc.red_flag("rc:Anna"))
    assert places["A"]["dc"] and not places["B"]["dc"] and not places["C"]["dc"], \
        f"only the DC confirmed before the press counts before the flag: {places}"
    svc.recording_decide("rc:Anna", ids["B"], "confirm")
    st = svc.standings()
    row = next(r for r in st["entries"] if r["entry"] == "B")
    assert not _places_of(st)["B"]["dc"] and row["status"] == "dc", \
        f"a DC confirmed after the press changes only its label: {_places_of(st)['B']} {row}"


def t_every_red_flag_after_a_restart_began_asks():
    svc, wall, _d, cars = _crash()
    _restart_lobby(svc, wall, cars)
    first = svc.red_flag("rc:Anna")["crash_question"]
    assert first and first["crash"] == 1, f"a press after the first box exit asks: {first}"
    st = svc.answer_crash("rc:Anna", "new", 1)
    assert st["crash_question"] is None and st["restart"]["crash"] == 2, st["restart"]
    _restart_lobby(svc, wall, cars)
    again = svc.red_flag("director:Ben")["crash_question"]
    assert again and again["crash"] == 2 and again["by"] == "director:Ben", \
        f"the next press after the next box exit asks again: {again}"


def t_the_crash_question_is_answered_once():
    from test_race_distance import _new_lobby
    svc, wall, d, cars = _crash()
    for car in cars:
        _new_lobby(car, L - 15)
    _ticking(svc, wall, cars, [None] * 3, 3)
    svc.release("rc:Anna")
    cars[0].box = False
    _ticking(svc, wall, cars, [40, None, None], 5)
    _flush(svc)
    assert _refusal(lambda: svc.restart_point("rc:Cleo", 1030.0, 1)) == "no red flag is on"
    assert all(r["action"] != "restart_point" for r in _audit(os.path.join(d, "driver-race.json"))), \
        "a pick the race refuses is not audited"
    st = svc.red_flag("rc:Anna")
    assert st["crash_question"] == {"crash": 1, "by": "rc:Anna", "at": wall[0], "mode": "keep"} \
        and st["red_flag"] is None, f"the press asks and holds nothing yet: {st['crash_question']} {st['red_flag']}"
    st = svc.red_flag("director:Ben")
    assert st["crash_question"]["by"] == "director:Ben" and st["red_flag"] is None, \
        f"a second press asks the one question again: {st['crash_question']}"
    try:
        svc.answer_crash("rc:Cleo", "new", 2)
    except dr.CrashAnswered:
        pass  # expected
    else:
        raise AssertionError("an answer about another crash is refused")
    assert svc.standings()["crash_question"]["crash"] == 1, "and leaves the question open"
    actions = os.path.join(d, dr.ACTIONS)
    assert dr._read_json(actions)["crash"]["red"] is None
    st = svc.answer_crash("director:Ben", "repeat", 1)
    assert dr._read_json(actions)["crash"]["red"]["crash"] == 1, "the answer is saved at once"
    rows = {r["entry"]: r for r in st["entries"]}
    assert st["red_flag"] and st["crash_question"] is None and st["restart"]["crash"] == 1 \
        and rows["A"]["waiting"], f"the same restart again holds the field, A back on its grid row: {rows['A']}"
    assert issubclass(dr.CrashAnswered, ValueError)
    for who, choice, crash in (("rc:Cleo", "new", 1), ("rc:Cleo", "new", 2)):
        try:
            svc.answer_crash(who, choice, crash)
        except dr.CrashAnswered:
            pass  # expected
        else:
            raise AssertionError(f"a second answer is refused: {choice} {crash}")
    for bad in ("maybe", None):
        try:
            svc.answer_crash("rc:Cleo", bad, 1)
        except dr.CrashAnswered:
            raise AssertionError("a bad choice is a plain ValueError") from None
        except ValueError:
            pass  # expected
        else:
            raise AssertionError(f"{bad!r} is no answer")
    assert svc.standings()["restart"]["crash"] == 1 and svc.standings()["red_flag"], "a refused answer changes nothing"
    acts = [(r["who"], r["action"], r.get("crash")) for r in _audit(os.path.join(d, "driver-race.json"))
            if r["action"].startswith("red_flag")]
    assert acts == [("rc:Anna", "red_flag", None), ("rc:Anna", "red_flag_question", 1),
                    ("director:Ben", "red_flag_question", 1), ("director:Ben", "red_flag", "repeat")], acts


def t_a_confirm_between_press_and_answer_does_not_count():
    svc, wall, _d = _crash_service()
    svc.recording_start("pit")
    a, b, c = _three(svc)
    _ticking(svc, wall, [a, b, c], [50] * 3, 50)
    _ticking(svc, wall, [a, c], [50] * 2, 10)                      # B goes quiet before the crash
    wall[0] += 5.0
    svc.red_flag("rc:Anna")
    _restart_lobby(svc, wall, [a, c])
    question = svc.red_flag("rc:Anna")["crash_question"]
    bid = next(e["id"] for e in _events(svc) if e["entry"] == "B")
    svc.recording_decide("rc:Anna", bid, "confirm")
    places = _places_of(svc.answer_crash("rc:Anna", "new", question["crash"]))
    assert not places["B"]["dc"], f"a confirm between the press and the answer does not count: {places['B']}"


def t_a_pick_takes_the_moment_show_standings_shows():
    svc, _wall, d, _cars = _crash(fix=30.0)
    _flush(svc)
    sample = svc.recording_at(1030.0)
    assert sample["t"] == 1030.0 and sample["rows"][1]["correction_m"] == 30.0, sample
    st = svc.restart_point("rc:Anna", 1030.0, 1)
    want = {r["entry"]: r["distance_m"] for r in sample["rows"]}
    assert {r["entry"]: r["distance_m"] for r in st["entries"]} == want, \
        f"each held car is where Show standings shows it: {st['entries']} {want}"
    gaps = {r["entry"]: r["gap_time_s"] for r in sample["rows"]}
    assert {e: p["delay_s"] for e, p in _places_of(st).items()} == gaps, f"and keeps its gap: {_places_of(st)} {gaps}"
    assert (st["restart"]["point_wall"], st["restart"]["point_by"]) == (1030.0, "rc:Anna"), st["restart"]
    last = _audit(os.path.join(d, "driver-race.json"))[-1]
    last.pop("ts")
    assert last == {"who": "rc:Anna", "action": "restart_point", "time": 1030.0, "crash": 1}, last


def t_a_car_missing_from_the_picked_sample_keeps_its_grid_row_as_estimated():
    svc, _wall, _d, _cars = _crash()
    _flush(svc)
    sample = svc.recording_at(1030.0)
    rows = [dict(r, gap_time_s=7.5) if r["entry"] == "B" else r for r in sample["rows"] if r["entry"] != "C"]
    svc._recorder()._store.add_sample(1030.4, dict(sample, rows=rows))
    held = _places_of(svc.standings())["C"]
    places = _places_of(svc.restart_point("rc:Anna", 1030.4, 1))
    assert places["C"]["estimated"] and places["C"]["distance_m"] == held["distance_m"] \
        and not places["A"]["estimated"], f"C keeps its grid row, shown as estimated: {places}"
    assert places["B"]["delay_s"] == 7.5, f"the sample's gap is the delay: {places['B']}"


def t_viewers_never_see_the_restart_grid_or_the_question():
    svc, wall, _d, cars = _crash()
    _flush(svc)
    st = svc.restart_point("rc:Anna", 1030.0, 1)
    svc.restart_order("rc:Anna", ["B", "A", "C"], st["restart"]["rev"], 1)
    _restart_lobby(svc, wall, cars)
    assert svc.red_flag("rc:Anna")["crash_question"]
    svc.tick()
    for view in (svc.dashboard(), dr.public_view(svc.dashboard())):
        assert not {"restart", "crash_question"} & set(view), sorted(view)
        assert all("delay_s" not in r and "dc" not in r for r in view["entries"]), view["entries"]


def t_race_control_sorts_the_restart_order_and_it_is_audited():
    svc, _wall, d, _cars = _crash()
    rev = svc.standings()["restart"]["rev"]
    assert rev == 1 and _refusal(lambda: svc.restart_order("rc:Anna", ["B", "A", "C"], True, 1)), "a revision is a whole number"
    for crash in (None, True, "1"):
        assert _refusal(lambda crash=crash: svc.restart_order("rc:Anna", ["B", "A", "C"], rev, crash)) == \
            "crash is a whole number", crash
    try:
        svc.restart_order("rc:Anna", ["B", "A", "C"], rev, 2)
    except dr.RestartOrderStale as exc:
        assert str(exc) == "that crash is not the red flag on now", exc
    else:
        raise AssertionError("an order for another crash is stale")
    st = svc.restart_order("rc:Anna", ["B", "A", "C"], rev, 1)
    assert [p["entry"] for p in st["restart"]["places"]] == ["B", "A", "C"], st["restart"]
    last = _audit(os.path.join(d, "driver-race.json"))[-1]
    assert (last["who"], last["action"], last["order"]) == ("rc:Anna", "restart_order", ["B", "A", "C"]), last
    for order, at in ((["A", "B", "C"], rev), ("ABC", rev + 1), (["A", "B", ""], rev + 1), (["A", "B", "C"], True)):
        assert _refusal(lambda order=order, at=at: svc.restart_order("rc:Cleo", order, at, 1)), (order, at)
    assert [p["entry"] for p in svc.standings()["restart"]["places"]] == ["B", "A", "C"], "a refused order changes nothing"


def t_a_pick_without_a_usable_sample_changes_nothing():
    off, _wall, _d, _cars = _crash(recording=False)
    before = off.standings()["restart"]
    assert _refusal(lambda: off.restart_point("rc:Anna", 1030.0, 1)) == "the recording has no standings at that moment"
    assert off.standings()["restart"] == before

    svc, wall, _d = _crash_service()
    svc.recording_start("pit")
    cars = _three(svc)
    _ticking(svc, wall, cars, [50] * 3, 30)
    svc.recording_stop("pit")
    _ticking(svc, wall, cars, [50] * 3, 10)                        # no samples from 1031 to 1040
    svc.recording_start("pit")
    _ticking(svc, wall, cars, [50] * 3, 10)
    wall[0] += 5.0
    svc.red_flag("rc:Anna")
    _flush(svc)
    svc._recorder()._store.add_sample(1020.5, {"state": "racing", "red_flag": None,
                                               "rows": [{"entry": e, "gap_time_s": 0.0} for e in "ABC"]})
    _flush(svc)
    before = svc.standings()["restart"]
    for t, crash, why in ((1035.5, 1, "the recording has no standings at that moment"),
                          (1020.5, 1, "that sample carries no race distance"),
                          (1025.0, 2, "that crash is not the red flag on now")):
        assert _refusal(lambda t=t, crash=crash: svc.restart_point("rc:Anna", t, crash)) == why, (t, crash)
        assert svc.standings()["restart"] == before, f"a refused pick changes nothing: {t}"
    for bad in (True, "1030", float("nan")):
        assert _refusal(lambda bad=bad: svc.restart_point("rc:Anna", bad, 1)), bad
    assert _refusal(lambda: svc.restart_point("rc:Anna", 1025.0, True)), "a crash is a whole number"


def t_a_relay_restart_under_the_red_flag_keeps_the_grid_and_the_event():
    svc, wall, d, _cars = _crash()
    svc.tick()
    _flush(svc)
    st = svc.restart_point("rc:Anna", 1030.0, 1)
    st = svc.restart_order("rc:Anna", ["B", "A", "C"], st["restart"]["rev"], 1)
    _flush(svc)
    wall[0] += 20.0
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall)
    back = again.standings()
    assert dict(back["restart"], point=None) == dict(st["restart"], point=None), \
        f"the same grid, point, order and delays in wall time: {back['restart']} {st['restart']}"
    assert back["restart"]["point_wall"] == 1030.0 and [e["entry"] for e in back["entries"]] == ["B", "A", "C"], back
    assert back["red_flag"]["mode"] == "keep" and back["red_flag"]["silent_wall"] == st["red_flag"]["silent_wall"], \
        f"the red flag stays out from the same silence: {back['red_flag']} {st['red_flag']}"
    quiet = len(_events(again))
    again.tick()
    for _ in range(30):
        wall[0] += 1.0
        again.tick()
    _flush(again)
    flags = _events(again, "red_flag")
    assert len(flags) == 1 and flags[0].get("released_at") is None, f"one red flag event stays open: {flags}"
    assert len(_events(again)) == quiet, f"no held car raises a DC suspicion: {_events(again)}"


def t_a_race_reset_and_a_new_pick_drop_the_crash():
    svc, wall, d, cars = _crash()
    actions = os.path.join(d, dr.ACTIONS)
    assert dr._read_json(actions)["crash"]["track"] == "good", "the crash is saved with its track"
    _restart_lobby(svc, wall, cars)
    assert svc.red_flag("rc:Anna")["crash_question"]
    svc.reset("rc:Anna")
    st = svc.standings()
    assert "crash" not in dr._read_json(actions) and st["restart"] is None and st["crash_question"] is None, \
        "a race reset drops the crash and its question"
    try:
        svc.answer_crash("rc:Anna", "repeat", 1)
    except dr.CrashAnswered:
        pass  # expected
    else:
        raise AssertionError("the question went with the race")
    pick = [{"id": "good"}]
    svc, _wall, d = _crash_service(pick=pick)
    _three(svc)
    svc.red_flag("rc:Anna")
    actions = os.path.join(d, dr.ACTIONS)
    assert "crash" in dr._read_json(actions)
    pick[0] = {"id": "other"}
    svc.standings()
    pick[0] = {"id": "good"}
    assert "crash" not in dr._read_json(actions) and svc.standings()["restart"] is None, "a new pick drops it"


def t_every_crash_change_is_saved_at_once():
    svc, wall, d, _cars = _crash()
    actions = os.path.join(d, dr.ACTIONS)
    _flush(svc)
    svc.restart_point("rc:Anna", 1030.0, 1)
    assert dr._read_json(actions)["crash"]["grid"]["point_wall"] == 1030.0, "a pick is saved at once"
    rows = dr._read_json(actions)["crash"]["grid"]["rows"]
    svc.correct("rc:Anna", "B", 25.0, 0, "missed a cut")
    assert dr._read_json(actions)["crash"]["grid"]["rows"]["B"]["gap"] != rows["B"]["gap"], \
        "a correction under the flag is saved while the lobby stays silent"
    svc.retire("rc:Anna", "C", True)
    assert dr._read_json(actions)["crash"]["waiting"] == ["A", "B"], "a retirement too"
    svc.set_restart_mode("rc:Anna", "neutralise")
    assert dr._read_json(actions)["crash"]["mode"] == "neutralise", "a restart mode too"
    svc.release("rc:Anna")
    assert dr._read_json(actions)["crash"]["red"] is None, "and Restart released"


def t_a_saved_crash_waits_for_the_line():
    svc, wall, d, _cars = _crash()
    actions = os.path.join(d, dr.ACTIONS)
    saved = dr._read_json(actions)["crash"]
    line, pick = [None], [None]
    later, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall, trace=lambda _i: line[0], pick=pick)
    assert later.standings()["restart"] is None and dr._read_json(actions)["crash"] == saved, \
        "the crash waits in the file until a layout is picked"
    pick[0] = {"id": "good"}
    later.update({"entry": "A", "conn": "a2", "name": "Max"}, _sample(wall[0] - 2000.0, 10.0, 0))
    assert later.standings()["restart"] is None
    assert dr._read_json(actions)["crash"] == saved, "the crash waits in the file until the line is there"
    line[0] = TRACE
    wall[0] += dr.LINE_RETRY_S
    assert later.standings()["restart"]["crash"] == 1, "and comes back once the line loads"


def t_a_crash_after_a_lost_crash_state_takes_the_next_id():
    svc, wall, d, _cars = _crash()
    svc.tick()
    svc.release("rc:Anna")
    wall[0] += 1.0
    svc.tick()
    _flush(svc)
    actions = os.path.join(d, dr.ACTIONS)
    dr._write_json(actions, dict(dr._read_json(actions), crash={"track": "good", "grid": 3}))
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall)
    assert again.standings()["restart"] is None and "crash" not in dr._read_json(actions), "a damaged crash is dropped"
    assert again.red_flag("rc:Anna")["red_flag"]["crash"] == 2, "the crash numbers go on from the recording"
    wall[0] += 1.0
    again.tick()
    _flush(again)
    flags = _events(again, "red_flag")
    assert [e["crash"] for e in flags] == [1, 2] and flags[0]["repeats"] == 0, \
        f"the released crash 1 is not reopened: {flags}"


def t_the_crash_state_is_written_only_when_it_changes():
    from test_race_distance import _new_lobby
    svc, wall, d, cars = _crash()
    svc._go_sync = lambda race: None                               # the countdowns write on their own
    writes, fail = [], [False]
    real = dr._write_json

    def counting(path, doc):
        if path.endswith(dr.ACTIONS):
            if fail[0]:
                fail[0] = False
                raise OSError("disk full")
            before = dr._read_json(path)
            if doc.get("crash") != before.get("crash") or doc.get("tyre_sets") == before.get("tyre_sets"):
                writes.append(json.loads(json.dumps(doc.get("crash"))))   # a tyre set write is no crash write
        real(path, doc)
    dr._write_json = counting
    try:
        _ticking(svc, wall, cars, [None] * 3, 5)                    # the cars stand on in the old lobby
        assert writes == [], f"standing under the flag changes nothing: {len(writes)}"
        for car in cars:
            _new_lobby(car, L - 15)
        _ticking(svc, wall, cars, [None] * 3, 3)
        n = len(writes)
        cars[0].box = False
        _ticking(svc, wall, cars, [40, None, None], 5)
        assert len(writes) == n + 1 and writes[-1]["grid"]["sent_wall"], f"a box exit is one write: {writes[n:]}"
        assert all(a != b for a, b in zip(writes, writes[1:], strict=False)), "every write is a change"
        fail[0] = True
        svc.set_restart_mode("rc:Anna", "neutralise")
        assert writes[-1]["mode"] == "keep", "the write failed"
        _ticking(svc, wall, cars, [40, None, None], 1)
        assert writes[-1]["mode"] == "neutralise", "a failed write is taken again with the next sample"
    finally:
        dr._write_json = real


def t_a_red_flag_waits_while_a_saved_crash_waits_for_the_line():
    svc, wall, d, _cars = _crash()
    svc.tick()
    _flush(svc)
    actions = os.path.join(d, dr.ACTIONS)
    saved = dr._read_json(actions)["crash"]
    line = [None]
    later, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall, trace=lambda _i: line[0])
    later.update({"entry": "A", "conn": "a2", "name": "Max"}, _sample(wall[0] - 2000.0, 10.0, 0))
    wall[0] += 1.0
    later.tick()
    _flush(later)
    assert _refusal(lambda: later.red_flag("rc:Anna")) == \
        "the red flag of the relay restart waits for the track's line; press RED FLAG again once it is back", \
        "a press would overwrite the saved crash"
    assert dr._read_json(actions)["crash"] == saved and later.standings()["red_flag"] is None
    line[0] = TRACE
    wall[0] += dr.LINE_RETRY_S
    assert later.standings()["red_flag"]["crash"] == 1
    later.tick()
    _flush(later)
    flags = _events(later, "red_flag")
    assert len(flags) == 1 and flags[0]["released_at"] is None and flags[0]["ended_by"] is None, \
        f"the crash that came back reopens its event: {flags}"


def t_race_controls_claim_on_cover_and_banner_survives_a_relay_restart_until_a_race_reset():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "driver-race.json")
    make = lambda: dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                              multi_lobby=lambda: False)
    svc = make()
    assert svc.cover_claim() is None
    svc.keep_cover_claim({"cover": True, "banner": True, "prev": "Driver Swaps"})
    assert make().cover_claim() == {"cover": True, "banner": True, "prev": "Driver Swaps"}
    for bad in ({"cover": "yes", "banner": True, "prev": ""}, {"cover": True}, [1]):
        dr._write_json(dr._actions_path_for(path), {"rc_claim": bad})
        assert make().cover_claim() is None, bad
    svc.keep_cover_claim({"cover": True, "banner": False, "prev": ""})
    svc.reset("rc:Anna")
    assert make().cover_claim() is None, "a race reset drops the claim with the crash"


def t_a_red_flag_while_every_car_sends_dates_its_event_by_the_press():
    svc, wall, _d = _crash_service()
    svc.recording_start("pit")
    cars = _three(svc)
    _ticking(svc, wall, cars, [50] * 3, 20)
    pressed = wall[0]
    svc.red_flag("rc:Anna")
    _ticking(svc, wall, cars, [50] * 3, 5)
    svc.tick()
    _flush(svc)
    flags = _events(svc, "red_flag")
    assert len(flags) == 1 and isinstance(flags[0]["last_packet"], float) \
        and abs(flags[0]["last_packet"] - pressed) <= 1.5, \
        f"no lobby silence: the press dates the event, so Show standings has a time: {flags}"


def t_in_the_hold_the_desks_gap_column_keeps_each_held_cars_frozen_gap():
    from test_race_distance import _new_lobby
    svc, wall, _d, cars = _crash()
    for car in cars:
        _new_lobby(car, L - 15)
    _ticking(svc, wall, cars, [None] * 3, 3)
    delays = {p["entry"]: p["delay_s"] for p in svc.standings()["restart"]["places"]}
    svc.release("rc:Anna")
    cars[0].box = False
    _ticking(svc, wall, cars, [40, None, None], 5)
    st = svc.standings()
    rows = {r["entry"]: r for r in st["entries"]}
    assert st["restart"]["hold"] and st["red_flag"] is None, st["restart"]
    assert (rows["B"]["gap_s"], rows["C"]["gap_s"]) == (delays["B"], delays["C"]) and delays["C"] > delays["B"] > 0, \
        f"the desk's GAP column shows each held car's frozen gap until the first lap counts: {rows['B']} {rows['C']}"
    assert rows["C"]["interval_time_s"] == round(delays["C"] - delays["B"], 2), "INT stays as it is"
    svc.tick()
    view = {r["entry"]: r for r in svc.dashboard()["entries"]}
    assert view["B"].get("gap_s") is None and view["C"].get("gap_s") is None, \
        f"the viewers keep their own rule: {view['B']} {view['C']}"



def _quali_service(ctx, pick_id="6e378b"):
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    svc = dr.Service(path, pick=lambda: {"id": pick_id} if pick_id else None, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: 0.0, context=lambda: ctx)
    return svc, qr.path_in(os.path.dirname(path))


def _relay_log():
    import logging
    seen = []

    class _H(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    h = _H()
    logging.getLogger("racecast.relay").addHandler(h)
    return seen, lambda: logging.getLogger("racecast.relay").removeHandler(h)


def _counting_writes():
    writes, real = [], qr.write

    def counted(*a, **k):
        writes.append(a)
        return real(*a, **k)
    return writes, real, counted


def t_qualifying_ticks_write_the_ranking_on_change():
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q", "name": "Ann", "latest": {"best_ms": 91100}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    svc, path = _quali_service(ctx)
    writes, real, qr.write = _counting_writes()
    try:
        svc.tick()
        svc.tick()
        assert len(writes) == 1, f"the same ranking is written once: {writes}"
        doc = qr.read(path)
        assert doc["pick"] == "6e378b" and doc["segment"] == "Q", doc
        assert doc["rows"] == [{"entry": "A", "best_ms": 90500, "segment": "Q"},
                               {"entry": "B", "best_ms": 91100, "segment": "Q"}], doc
        conns[1]["latest"] = {"best_ms": 90100}
        svc.tick()
        assert len(writes) == 2, "a new best lap rewrites the result"
        assert [r["entry"] for r in qr.read(path)["rows"]] == ["B", "A"], qr.read(path)
    finally:
        qr.write = real


def t_a_ranking_without_a_lap_time_keeps_the_saved_times():
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": [
        {"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": -1}}]}
    svc, path = _quali_service(ctx)
    written = qr.write(path, "6e378b", "Q", [{"entry": "B", "best_ms": 90100}])
    assert written
    svc.tick()
    assert [(r["entry"], r["best_ms"]) for r in qr.read(path)["rows"]] == [("B", 90100), ("A", None)], \
        f"a restarted relay or a new segment without a lap keeps the last result: {qr.read(path)}"


def t_a_restarted_relay_merges_into_the_saved_result_and_a_deletion_counts():
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q", "name": "Ann", "latest": {"best_ms": 91100}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    svc, path = _quali_service(ctx)
    svc.tick()
    restarted = dr.Service(svc._path, pick=lambda: {"id": "6e378b"}, trace_for=lambda _i: TRACE,
                           multi_lobby=lambda: False, clock=lambda: 0.0, context=lambda: ctx)
    del conns[1]                                   # Ann has not reconnected yet
    conns[0]["latest"] = {"best_ms": -1}           # Max's GT7 session started over
    restarted.tick()
    assert [(r["entry"], r["best_ms"]) for r in qr.read(path)["rows"]] == [("A", 90500), ("B", 91100)], \
        f"a restart drops no driver and no time: {qr.read(path)}"
    restarted.set_quali("rc:Anna", "A", None)
    restarted.tick()
    assert [(r["entry"], r["best_ms"]) for r in qr.read(path)["rows"]] == [("B", 91100), ("A", None)], \
        f"Race Control's deletion reaches the result: {qr.read(path)}"


def t_the_saved_result_merges_the_segments():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}}]
    ctx = {"roster": ROSTER, "stint": "Q1", "mode": "qualifying", "segment": "Q1", "connections": conns}
    svc, path = _quali_service(ctx)
    svc.tick()
    ctx["stint"] = ctx["segment"] = "Q2"
    conns[:] = [{"entry": "A", "segment": "Q2", "name": "Max", "latest": {"best_ms": 91000}},
                {"entry": "B", "segment": "Q2", "name": "Ann", "latest": {"best_ms": 90700}}]
    svc.tick()
    got = [(r["entry"], r["best_ms"], r["segment"]) for r in qr.read(path)["rows"]]
    assert got == [("A", 90500, "Q1"), ("B", 90700, "Q2")], f"each car keeps its best across segments: {got}"


def _write(*args, **kwargs):
    written = qr.write(*args, **kwargs)
    assert written, "the qualifying result is stored"

def _knockout_plan():
    return quali_plan.build([("u", "n", "Q1", 2), ("u", "n", "SP", 3)],
                            {2: {"class": "", "entrants": ""}, 3: {"class": "", "entrants": "top 1 of Q1"}})


def t_the_saved_result_keeps_the_segment_plan():
    conns = [{"entry": "A", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90700}}]
    ctx = {"roster": ROSTER, "stint": "Q1", "mode": "qualifying", "segment": "Q1", "connections": conns,
           "quali_segments": _knockout_plan()}
    svc, path = _quali_service(ctx)
    svc.tick()
    assert [s["label"] for s in qr.read(path)["plan"]["segments"]] == ["Q1", "SP"], qr.read(path)
    ctx["stint"] = ctx["segment"] = "SP"
    conns[:] = [{"entry": "B", "segment": "SP", "name": "Ann", "latest": {"best_ms": 89000}}]
    svc.tick()
    got = [(r["entry"], r["best_ms"], r["segment"]) for r in qr.read(path)["rows"]]
    assert got == [("A", None, None), ("B", 90700, "Q1")], \
        f"the stored plan ranks: B was out in Q1, so its Super Pole lap does not count: {got}"
    ctx["quali_segments"] = quali_plan.build([("u", "n", "Q1", 2), ("u", "n", "SP", 3)], {})
    svc.tick()
    assert "plan" not in qr.read(path), \
        "a plan edit with an unchanged ranking is stored too, and rows without Class and Entrants are no plan"


def t_class_super_poles_after_a_shared_q1_set_each_class_on_the_grid():
    roster = {e: dict(GRID_ROSTER[e], carClass=c) for e, c in zip("ABCD", ("GT3", "GT3", "HY", "HY"), strict=True)}
    plan = quali_plan.build([("u", "n", "Q1", 2), ("u", "n", "SP GT3", 3), ("u", "n", "SP HY", 4)],
                            {2: {"class": "", "entrants": ""}, 3: {"class": "GT3", "entrants": "top 2 of Q1"},
                             4: {"class": "HY", "entrants": "top 2 of Q1"}})
    laps = {"Q1": {"C": 85000, "D": 85100, "A": 95000, "B": 95100},
            "SP GT3": {"B": 94000, "A": 94100}, "SP HY": {"D": 84000, "C": 84100}}
    ctx = {"roster": roster, "mode": "qualifying", "quali_segments": plan}
    svc, _path = _quali_service(ctx)
    for seg, best in laps.items():
        ctx["stint"] = ctx["segment"] = seg
        ctx["connections"] = [{"entry": e, "segment": seg, "name": e, "latest": {"best_ms": ms}}
                              for e, ms in best.items()]
        svc.tick()
    grid, _clock, _p, _ctx = _grid_service(pick_id="6e378b", result_pick=None, path=svc._path, roster=roster)
    assert grid.grid()["order"] == ["B", "A", "D", "C"], \
        f"each class's Super Pole orders its cars from the shared Q1: {grid.grid()}"


def t_equal_times_written_after_a_late_layout_pick_keep_the_moment_each_was_set():
    conns = [{"entry": "Bravo", "segment": "Q", "name": "Ann", "latest": {"best_ms": 90000, "last_ms": 90000}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    pick, wall = [None], [1_800_000_000.0]
    svc = dr.Service(path, pick=lambda: pick[0], trace_for=lambda _i: TRACE, multi_lobby=lambda: False,
                     clock=lambda: 0.0, context=lambda: ctx, wall=lambda: wall[0])
    svc.tick()
    wall[0] += 60
    conns.append({"entry": "Alpha", "segment": "Q", "name": "Max", "latest": {"best_ms": 90000, "last_ms": 90000}})
    svc.tick()
    wall[0] += 60
    pick[0] = {"id": "6e378b"}
    svc.tick()
    got = [r["entry"] for r in qr.read(qr.path_in(os.path.dirname(path)))["rows"]]
    assert got == ["Bravo", "Alpha"], f"Bravo set the equal time first, before the layout was picked: {got}"


TEAMS = [f"T{i:02}" for i in range(1, 15)]


def _advance_service(rows, ctx=None, pick_id="6e378b", roster=None):
    """A qualifying Service over the plan `rows` of (label, class, entrants), with the Q1 segment on air."""
    plan = quali_plan.build([("u", "n", label, i + 2) for i, (label, _c, _e) in enumerate(rows)],
                            {i + 2: {"class": c, "entrants": e} for i, (_l, c, e) in enumerate(rows)})
    ctx = dict({"roster": roster or {t: {"carClass": ""} for t in TEAMS}, "mode": "qualifying",
                "segment": rows[0][0], "stint": rows[0][0], "connections": [], "quali_segments": plan}, **(ctx or {}))
    svc, result = _quali_service(ctx, pick_id=pick_id)
    return svc, result, ctx


def _times(result, segment, times, plan_ctx, now=100.0):
    _write(result, "6e378b", segment, [{"entry": e, "best_ms": ms} for e, ms in times], now=now,
           plan=plan_ctx["quali_segments"])


def _advance(svc):
    return svc.standings()["quali_advance"]


def t_race_control_sees_the_top_seven_of_fourteen_as_the_proposal():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 7 of Q1")])
    _times(result, "Q1", [(t, 90000 + i * 100) for i, t in enumerate(reversed(TEAMS))], ctx)
    got = _advance(svc)
    assert got == [{"segment": "SP", "top": 7, "of": ["Q1"], "class": "", "proposal": list(reversed(TEAMS))[:7],
                    "confirmed": None, "differs": False, "by": None, "entries": TEAMS}], got


def t_a_class_super_pole_after_a_shared_q1_proposes_only_its_class():
    roster = {t: {"carClass": c} for t, c in zip(TEAMS[:4], ("GT3", "GT3", "HY", "HY"), strict=True)}
    rows = [("Q1", "", ""), ("SP GT3", "GT3", "top 2 of Q1"), ("SP HY", "HY", "top 2 of Q1")]
    svc, result, ctx = _advance_service(rows, roster=roster)
    _times(result, "Q1", [("T03", 85000), ("T04", 85100), ("T01", 95000), ("T02", 95100)], ctx)
    got = {a["segment"]: a["proposal"] for a in _advance(svc)}
    assert got == {"SP GT3": ["T01", "T02"], "SP HY": ["T03", "T04"]}, \
        f"each class's Super Pole proposes its own class's top 2 from the shared Q1: {got}"


def t_two_groups_combine_and_a_tie_goes_to_the_time_set_first():
    rows = [("Q1 A", "", ""), ("Q1 B", "", ""), ("SP", "", "top 3 of Q1 A, Q1 B")]
    svc, result, ctx = _advance_service(rows, ctx={"segment": "Q1 B", "stint": "Q1 B"})
    _times(result, "Q1 A", [("T01", 90000), ("T02", 90300), ("T03", 90500)], ctx, now=100.0)
    _times(result, "Q1 B", [("T04", 90100), ("T05", 90300), ("T06", 90600)], ctx, now=50.0)
    assert _advance(svc)[0]["proposal"] == ["T01", "T04", "T05"], \
        f"both groups combined, T05's 1:30.300 was set before T02's: {_advance(svc)}"


def t_race_control_overrides_the_proposal_and_each_change_is_audited():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 3 of Q1")])
    _times(result, "Q1", [("T01", 90000), ("T02", 90100), ("T03", 90200), ("T04", 90300)], ctx)
    assert svc.quali_advanced("SP") is None, "nobody signs up before the confirmation"
    st = svc.quali_advance("race_control:anna", " sp ", ["T01", "T04", "T02"])
    got = st["quali_advance"][0]
    assert (got["confirmed"], got["differs"], got["by"]) == (["T01", "T04", "T02"], True, "race_control:anna"), got
    assert got["proposal"] == ["T01", "T02", "T03"], "the proposal stays beside the confirmed list"
    assert svc.quali_advanced("sp") == ["T01", "T04", "T02"], "the sign-up hook matches the label loosely"
    last = _audit(svc._path)[-1]
    assert (last["who"], last["action"], last["segment"], last["entries"], last["differs"]) == \
        ("race_control:anna", "quali_advance", "SP", ["T01", "T04", "T02"], True), last
    assert qr.read(result)["plan"]["advanced"] == {"SP": ["T01", "T04", "T02"]}, "the list is stored with the plan"
    svc.quali_advance("director:bob", "SP", ["T01", "T02", "T03"])
    assert _advance(svc)[0]["differs"] is False, "the proposal confirmed as it is"
    st = svc.quali_advance("director:bob", "SP", None, clear=True)
    assert st["quali_advance"][0]["confirmed"] is None and svc.quali_advanced("SP") is None, st["quali_advance"]
    last = _audit(svc._path)[-1]
    assert (last["who"], last["action"], last["segment"]) == ("director:bob", "quali_advance_clear", "SP"), last
    assert qr.read(result)["plan"]["advanced"] == {}, "the withdrawal is stored too"


def t_an_advance_list_confirmed_before_the_layout_pick_survives_the_pick():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 2 of Q1")], pick_id=None)
    svc.quali_advance("race_control:anna", "SP", ["T03", "T01"])
    assert svc.quali_advanced("SP") == ["T03", "T01"], "without a layout the list is held in memory"
    svc._pick = lambda: {"id": "6e378b"}
    ctx["connections"] = [{"entry": "T01", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}}]
    svc.tick()
    assert svc.quali_advanced("SP") == ["T03", "T01"], "sign-up to SP stays open after the layout pick"
    assert qr.read(result)["plan"]["advanced"] == {"SP": ["T03", "T01"]}, \
        f"the first result write on the picked layout stores the list: {qr.read(result)}"
    assert _advance(svc)[0]["by"] == "race_control:anna", "the confirmation keeps its author"


def t_an_advance_list_outside_the_plan_or_the_roster_is_refused():
    roster = dict({t: {"carClass": "GT3"} for t in TEAMS[:4]}, T05={"carClass": "GT4"})
    svc, result, ctx = _advance_service([("Q1", "GT3", ""), ("SP", "GT3", "top 2 of Q1")], roster=roster)
    for segment, entries, why in (("Q9", ["T01"], "unknown segment"), ("Q1", ["T01"], "no advance rule"),
                                  ("SP", ["T01", "T99"], "T99"), ("SP", ["T01", "T05"], "class"),
                                  ("SP", ["T01", "T01"], "twice"), ("SP", "T01", "list"),
                                  ("SP", ["x"] * (dr.MAX_QUALI + 1), "list"), (None, ["T01"], "segment")):
        err = _refusal(lambda segment=segment, entries=entries: svc.quali_advance("rc:Anna", segment, entries))
        assert err and why in err, (segment, entries, err)
    assert not os.path.exists(dr.audit_path_for(svc._path)), "a refused list logs nothing"
    ctx["mode"] = "race"
    assert _refusal(lambda: svc.quali_advance("rc:Anna", "SP", ["T01"])), "race mode takes no advance list"
    assert svc.standings()["quali_advance"] == [], "race mode shows no advance box"


def t_a_confirmed_list_survives_a_relay_restart_and_later_rankings():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 2 of Q1")])
    ctx["connections"] = [{"entry": "T01", "segment": "Q1", "name": "Max", "latest": {"best_ms": 90500}},
                          {"entry": "T02", "segment": "Q1", "name": "Ann", "latest": {"best_ms": 90700}}]
    svc.tick()
    svc.quali_advance("rc:Anna", "SP", ["T02", "T03"])
    again = dr.Service(svc._path, pick=lambda: {"id": "6e378b"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: False, clock=lambda: 0.0, context=lambda: ctx)
    assert again.quali_advanced("SP") == ["T02", "T03"], "the restarted relay reads the list from the result"
    ctx["connections"][0]["latest"]["best_ms"] = 90100
    again.tick()
    assert qr.read(result)["plan"]["advanced"] == {"SP": ["T02", "T03"]}, \
        f"a later ranking keeps the confirmed list: {qr.read(result)['plan']}"
    assert _advance(again)[0]["confirmed"] == ["T02", "T03"] and _advance(again)[0]["by"] is None


def t_without_a_layout_the_list_stays_in_memory():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 1 of Q1")], pick_id=None)
    svc.quali_advance("rc:Anna", "SP", ["T03"])
    assert svc.quali_advanced("SP") == ["T03"] and not os.path.exists(result)
    st = svc.standings()
    assert st["quali_advance"][0]["confirmed"] == ["T03"], st["quali_advance"]


def t_the_advance_box_shows_only_between_the_segments_it_follows():
    rows = [("Q1", "", ""), ("Q2", "", "top 4 of Q1"), ("Q3", "", "top 2 of Q2")]
    svc, result, ctx = _advance_service(rows)
    assert [a["segment"] for a in _advance(svc)] == ["Q2"], "Q1 on air: Q2 follows it, Q3 waits for Q2"
    ctx["segment"] = "Q2"
    assert [a["segment"] for a in _advance(svc)] == ["Q3"], "Q2 on air: its own list is done"
    ctx["segment"] = "Q3"
    assert _advance(svc) == [], "the last segment on air"
    ctx["segment"] = None
    assert _advance(svc) == [], "no segment on air"
    ctx["quali_segments"] = quali_plan.build([("u", "n", "Q1", 2), ("u", "n", "Q2", 3)], {})
    ctx["segment"] = "Q1"
    assert _advance(svc) == [], "a Qualifying tab without a plan has no advance box"


def t_a_new_qualifying_event_drops_the_confirmed_lists():
    svc, result, ctx = _advance_service([("Q1", "", ""), ("SP", "", "top 1 of Q1")])
    _times(result, "Q1", [("T01", 90000)], ctx)
    svc.quali_advance("rc:Anna", "SP", ["T01"])
    svc.new_event(qualifying=True)
    assert svc.quali_advanced("SP") is None and _advance(svc)[0]["confirmed"] is None


def t_a_race_tick_writes_no_qualifying_result():
    svc, path = _quali_service({"roster": ROSTER, "stint": 1, "mode": "race"})
    svc.tick()
    assert not os.path.exists(path), "only qualifying writes the qualifying result"


def t_a_failed_result_write_never_stops_the_tick_and_is_retried():
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": 90500}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    svc, path = _quali_service(ctx)
    real = qr.write

    def broken(*_a, **_k):
        raise OSError("disk full")
    qr.write = broken
    try:
        svc.tick()
    finally:
        qr.write = real
    assert svc.newest() is not None and not os.path.exists(path)
    svc.tick()
    assert qr.read(path)["rows"] == [{"entry": "A", "best_ms": 90500, "segment": "Q"}], "the next tick writes it"


def t_clear_actions_keeps_the_qualifying_result():
    runtime = tempfile.mkdtemp()
    written = qr.write(qr.path_in(runtime), "6e378b", "Q", [{"entry": "A", "best_ms": 90500}])
    assert written
    dr.clear_actions(runtime)
    assert qr.read(qr.path_in(runtime)) is not None, "a fresh race event keeps the qualifying result"


def t_a_new_event_keeps_the_result_and_the_next_qualifying_tick_writes_again():
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": 90500}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    svc, path = _quali_service(ctx)
    svc.tick()
    svc.new_event()
    assert qr.read(path) is not None, "a new event on a running relay keeps the result"
    qr.clear(path)
    conns[0]["live"] = False                      # Max is not back yet in the new qualifying
    svc.tick()
    assert qr.read(path) is None and svc.dashboard()["qualifying"] == [], \
        "a new qualifying event on a running qualifying relay starts clean"
    conns[0]["live"] = True
    qr.clear(path)                                # a fresh qualifying event cleared it
    svc.tick()
    assert qr.read(path) is not None, "the new event's first qualifying tick writes the ranking"
    qr.clear(path)
    ctx["mode"] = "race"
    svc.tick()
    ctx["mode"] = "qualifying"
    svc.tick()
    assert qr.read(path) is not None, "a switch back to qualifying writes the ranking"


def _quali_ctx(best_ms=90500):
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": best_ms}}]
    return conns, {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}


def t_a_refused_qualifying_result_is_not_retried_and_names_its_cause():
    conns, ctx = _quali_ctx()
    svc, path = _quali_service(ctx)
    for i in range(qr.MAX_SEGMENTS):
        written = qr.write(path, "6e378b", f"S{i:02}", [{"entry": "B", "best_ms": 91000}])
        assert written, "the layout fills up"
    calls, real = [], qr.write

    def counted(*a, **k):
        calls.append(a)
        return real(*a, **k)
    qr.write = counted
    seen, done = _relay_log()
    try:
        svc.tick()
        svc.tick()
        svc.tick()
        retried = len(calls)
        conns[0]["latest"]["best_ms"] = 90400
        svc.tick()
    finally:
        qr.write = real
        done()
    notes = [m for m in seen if "qualifying result not saved" in m]
    assert retried == 1, f"an unchanged ranking is not written again after a refusal: {retried} writes"
    assert len(calls) == 2, f"a changed ranking is tried again: {len(calls)} writes"
    assert len(notes) == 1 and f"{qr.MAX_SEGMENTS} segments" in notes[0], f"one warning naming the cause: {notes}"


def t_a_new_qualifying_event_on_the_relay_clears_the_result():
    _conns, ctx = _quali_ctx()
    svc, path = _quali_service(ctx)
    svc.tick()
    svc.new_event()
    assert qr.read(path) is not None, "a new race event keeps the qualifying result"
    svc.new_event(qualifying=True)
    assert qr.read(path) is None, "a new qualifying event clears it on the relay"


def t_a_tick_in_the_gap_never_carries_the_old_ranking_into_the_new_qualifying():
    conns, ctx = _quali_ctx()
    svc, path = _quali_service(ctx)
    svc.tick()
    qr.clear(path)                                # the CLI's clear, before it reaches the relay
    conns[0]["latest"] = {"best_ms": 90100}       # a sender still on the test session
    svc.tick()
    assert qr.read(path) is not None, "the old relay state writes in the gap"
    conns[0]["live"] = False
    svc.new_event(qualifying=True)
    svc.tick()
    assert qr.read(path) is None, f"the relay's own clear removes what the gap wrote: {qr.read(path)}"


def t_a_snapshot_from_before_a_new_event_is_never_written():
    _conns, ctx = _quali_ctx()
    svc, path = _quali_service(ctx)
    svc.tick()
    snap, epoch = svc.newest(), svc._event_epoch
    qr.clear(path)
    svc.new_event(qualifying=True)
    svc._keep_quali_result(snap, "Q", epoch, frozenset())
    assert qr.read(path) is None, "a tick that took its snapshot before the new event writes nothing"
    svc._keep_quali_result(snap, "Q", svc._event_epoch, frozenset())
    assert qr.read(path) is not None, "the same snapshot under the current event is written"



def t_a_tick_whose_context_predates_a_new_event_writes_nothing():
    _conns, ctx = _quali_ctx()
    svc = None
    race_in = []

    def context():
        if race_in:
            race_in.pop()
            svc.new_event(qualifying=True)      # lands while this tick still holds the old connections
        return ctx
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    svc = dr.Service(path, pick=lambda: {"id": "6e378b"}, trace_for=lambda _i: TRACE,
                     multi_lobby=lambda: False, clock=lambda: 0.0, context=context)
    result = qr.path_in(os.path.dirname(path))
    svc.tick()
    race_in.append(True)
    svc.tick()
    assert qr.read(result) is None, "a snapshot of the old connections never lands in the new event's result"


def t_a_stale_tick_never_logs_the_missing_layout_into_the_new_event():
    _conns, ctx = _quali_ctx()
    svc, _path = _quali_service(ctx, pick_id=None)
    svc.tick()
    snap, epoch = svc.newest(), svc._event_epoch
    svc.new_event()
    seen, done = _relay_log()
    try:
        svc._keep_quali_result(snap, "Q", epoch, frozenset())
    finally:
        done()
    assert not [m for m in seen if "no layout picked" in m], f"the old event's tick says nothing: {seen}"

def t_qualifying_without_a_layout_saves_nothing_and_says_so():
    _conns, ctx = _quali_ctx()
    svc, path = _quali_service(ctx, pick_id=None)
    seen, done = _relay_log()
    try:
        svc.tick()
        svc.tick()
    finally:
        done()
    assert not os.path.exists(path), "no layout: nothing is stored"
    notes = [m for m in seen if "no layout picked" in m]
    assert len(notes) == 1, f"logged once: {seen}"
    assert svc.standings()["quali_result_unsaved"] == "no_layout", "the desk shows why"
    svc.new_event()
    seen, done = _relay_log()
    try:
        svc.tick()
    finally:
        done()
    assert [m for m in seen if "no layout picked" in m], "a new event logs it again"
    race, _p = _quali_service({"roster": ROSTER, "stint": 1, "mode": "race"}, pick_id=None)
    assert race.standings()["quali_result_unsaved"] is None, "a race has nothing to save"
    picked, _p = _quali_service(ctx)
    picked.tick()
    assert picked.standings()["quali_result_unsaved"] is None


def t_a_refused_result_write_is_logged_once():
    _conns, ctx = _quali_ctx()
    ctx["stint"] = ctx["segment"] = "Q" * (dr.MAX_ENTRY + 1)
    ctx["connections"][0]["segment"] = None
    svc, path = _quali_service(ctx)
    seen, done = _relay_log()
    try:
        svc.tick()
        ctx["connections"][0]["latest"] = {"best_ms": 90000}
        svc.tick()
    finally:
        done()
    assert not os.path.exists(path)
    assert len([m for m in seen if "qualifying result not saved" in m]) == 1, seen


def t_the_live_rows_carry_the_best_lap_once():
    svc, _clock, _path = _dash_service({"roster": ROSTER, "stint": 1, "mode": "race"})
    svc.update({"entry": "A", "conn": "a", "name": "Max"}, _sample(0.1, 5, 1))
    svc.tick()
    rows = svc.live()["entries"]
    assert rows and all("best_ms" in r and "best_lap_ms" not in r for r in rows), rows


def _send_position(svc, clock, entry, conn, along, position):
    clock[0] = round(clock[0] + 0.1, 3)
    svc.update({"entry": entry, "conn": conn, "name": "Max " + entry},
               dict(_sample(clock[0], along, max(0, int(along // L) + 1)), race_position=position))


def t_the_live_rows_carry_the_game_position_only_while_the_sender_is_fresh():
    import league_service
    svc, clock, _path, _ctx = _roster_service()
    _send_position(svc, clock, "A", "a", 285.0, 2)
    _send_position(svc, clock, "B", "b", 250.0, 1)
    svc.tick()
    rows = _rows(svc.live())
    assert (rows["A"]["pos"], rows["A"]["game_pos"]) == (1, 2), rows["A"]
    assert (rows["B"]["pos"], rows["B"]["game_pos"]) == (2, 1), rows["B"]
    assert rows["X"]["status"] == "no_sender" and "game_pos" not in rows["X"], rows["X"]
    body = league_service.live_state("REF", "leg-1", svc.live())
    assert [(r["entry"], r.get("game_pos")) for r in body["entries"]] == [("A", 2), ("B", 1), ("X", None)], \
        f"the league row carries the game position, the roster car without a sender stays in: {body['entries']}"
    assert "game_pos" not in dr.public_view(svc.dashboard())["entries"][0], "the public page never gets it"
    for _ in range(80):                          # B keeps sending, A falls quiet
        _send_position(svc, clock, "B", "b", 250.0 + clock[0], 1)
    svc.tick()
    rows = _rows(svc.live())
    assert rows["A"]["status"] == "no_data" and "game_pos" not in rows["A"], \
        f"a quiet sender's last 0x84 value is old: {rows['A']}"
    svc.estimate("rc:Cy", "A", "B", 1.0)
    svc.tick()
    rows = _rows(svc.live())
    assert rows["A"]["status"] == "est" and "game_pos" not in rows["A"], rows["A"]


def t_a_finished_car_that_falls_quiet_keeps_its_last_game_position():
    svc, clock, _path, _ctx = _roster_service()
    _send_position(svc, clock, "A", "a", 285.0, 2)
    _send_position(svc, clock, "B", "b", 250.0, 1)
    svc.finish()
    clock[0] += 10.0
    svc.tick()
    rows = _rows(svc.live())
    assert rows["A"]["finished"] and rows["A"]["status"] not in dr.QUIET_STATUSES, rows["A"]
    assert (rows["A"]["game_pos"], rows["B"]["game_pos"]) == (2, 1), \
        f"a finished car keeps its status and with it its position at the flag: {rows}"


def t_a_quiet_car_under_the_red_flag_sends_no_game_position():
    svc, clock, _path, _ctx = _roster_service()
    _send_position(svc, clock, "A", "a", 285.0, 1)
    _send_position(svc, clock, "B", "b", 250.0, 2)
    for _ in range(80):                          # B keeps sending, A falls quiet
        _send_position(svc, clock, "B", "b", 250.0 + clock[0], 2)
    svc.red_flag("rc:Cy")
    svc.tick()
    rows = _rows(svc.live())
    assert rows["A"]["status"] == "red_flag" and "game_pos" not in rows["A"], \
        f"the red flag label hides that A is quiet, the game position still goes: {rows['A']}"
    assert rows["B"]["game_pos"] == 2, rows["B"]


GRID_ROSTER = {e: {"number": str(i + 1), "bgColor": "#c00", "textColor": "#fff", "cupTeam": ""}
               for i, e in enumerate("ABCD")}
GRID_ROWS = [{"entry": "B", "best_ms": 118412}, {"entry": "A", "best_ms": 119000}, {"entry": "C", "best_ms": None}]


def _grid_service(pick_id="good", result_pick="good", roster=None, path=None, trace=TRACE, mode="race"):
    """A race service over roster A to D with a qualifying result B, A, C (C without a time)."""
    path = path or os.path.join(tempfile.mkdtemp(), "driver-race.json")
    dr.write_settings(path, {"formation": False})
    if result_pick:
        written = qr.write(qr.path_in(os.path.dirname(path)), result_pick, "Q", GRID_ROWS)
        assert written, "the qualifying result is stored"
    ctx = {"roster": dict(roster or GRID_ROSTER), "stint": 1, "mode": mode}
    clock = [0.0]
    svc = dr.Service(path, pick=lambda: {"id": pick_id} if pick_id else None, trace_for=lambda _i: trace,
                     multi_lobby=lambda: False, clock=lambda: clock[0], context=lambda: ctx,
                     wall=lambda: 1_800_000_000.0)
    return svc, clock, path, ctx


def _refused(fn, kind=ValueError):
    try:
        fn()
    except kind as exc:
        return exc
    raise AssertionError(f"{kind.__name__} expected")


def t_the_qualifying_result_sets_the_grid():
    svc, _clock, _path, _ctx = _grid_service()
    g = svc.grid()
    assert g["order"] == ["B", "A", "C", "D"] and g["source"] == "qualifying", g
    assert g["quali"] == {"B": 118412, "A": 119000}, g


def t_a_knockout_result_orders_the_grid_with_the_time_that_placed_each_car():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    plan = quali_plan.build([("u", "n", "Q1", 2), ("u", "n", "SP", 3)],
                            {2: {"class": "", "entrants": ""}, 3: {"class": "", "entrants": "top 3 of Q1"}})
    result = qr.path_in(os.path.dirname(path))
    _write(result, "good", "Q1", [{"entry": e, "best_ms": 90000 + i * 100} for i, e in enumerate("ABCD")],
                    plan=plan)
    _write(result, "good", "SP", [{"entry": "C", "best_ms": 89000}, {"entry": "B", "best_ms": 89500}],
                    plan=plan)
    svc, _clock, _path, _ctx = _grid_service(result_pick=None, path=path)
    g = svc.grid()
    assert g["order"] == ["C", "B", "A", "D"], \
        f"a finalist without a Super Pole time stays ahead of every Q1 knockout: {g}"
    assert g["quali"] == {"C": 89000, "B": 89500, "D": 90300} and g["source"] == "qualifying", g
    svc.tick()
    rows = svc.newest()["entries"]
    assert [(r["entry"], r["quali_ms"]) for r in rows] == [("C", 89000), ("B", 89500), ("A", None), ("D", 90300)], \
        f"the grid's quali_ms is the time that placed each car: {rows}"
    assert [r["quali_stage"] for r in rows] == [2, 2, 2, 1], \
        f"a knockout grid row names the stage its time is from, so its gap counts within it: {rows}"


def t_a_car_without_a_time_starts_at_the_end_of_its_own_class():
    path = os.path.join(tempfile.mkdtemp(), "driver-race.json")
    plan = quali_plan.build([("u", "n", "Q GT3", 2), ("u", "n", "Q GT4", 3)],
                            {2: {"class": "GT3", "entrants": ""}, 3: {"class": "GT4", "entrants": ""}})
    result = qr.path_in(os.path.dirname(path))
    _write(result, "good", "Q GT3", [{"entry": "A", "best_ms": 90000}, {"entry": "B", "best_ms": 90100}], plan=plan)
    _write(result, "good", "Q GT4", [{"entry": "D", "best_ms": 95000}], plan=plan)
    roster = {e: dict(GRID_ROSTER[e], carClass=c) for e, c in zip("ABCD", ("GT3", "GT3", "GT3", "GT4"), strict=True)}
    svc, _clock, _path, _ctx = _grid_service(result_pick=None, path=path, roster=roster)
    assert svc.grid()["order"] == ["A", "B", "C", "D"], \
        f"a GT3 car without a time starts behind the GT3 cars, ahead of the next class: {svc.grid()}"


def t_a_result_from_another_layout_sets_no_grid():
    svc, _clock, _path, _ctx = _grid_service(result_pick="other")
    assert svc.grid()["source"] == "none" and svc.grid()["order"] == ["A", "B", "C", "D"], svc.grid()
    unpicked, _clock, _path, _ctx = _grid_service(pick_id=None)
    assert unpicked.grid()["source"] == "none" and unpicked.grid()["order"] == ["A", "B", "C", "D"], \
        f"no layout picked: the result written last sets no grid: {unpicked.grid()}"


def t_the_tower_and_the_public_page_show_the_grid_before_the_start():
    svc, clock, _path, _ctx = _grid_service()
    _feed(svc, clock, "D", "d", -200.0, 1.0)
    svc.tick()
    snap = svc.newest()
    assert snap["state"] == "waiting", snap["state"]
    assert [r["entry"] for r in snap["entries"]] == svc.grid()["order"], snap["entries"]
    assert [r["entry"] for r in dr.public_view(snap)["entries"]] == svc.grid()["order"]
    assert [r["pos"] for r in snap["entries"]] == [1, 2, 3, 4]
    assert [r["quali_ms"] for r in snap["entries"]] == [118412, 119000, None, None], snap["entries"]
    assert [r["quali_ms"] for r in dr.public_view(snap)["entries"]] == [118412, 119000, None, None], \
        "the public page shows the same grid times"
    assert dr.public_view(snap)["grid"] is True, "the public page reads the same grid gate as the tower"
    st = svc.standings()
    assert st["grid"] == svc.grid(), "the desks read the grid while the race waits"


def t_the_grid_numbers_each_class_in_grid_order():
    roster = {e: dict(GRID_ROSTER[e], carClass=c) for e, c in zip("ABCD", ("GT3", "GT3", "GT4", "GT4"), strict=True)}
    svc, _clock, _path, _ctx = _grid_service(roster=roster)
    svc.tick()
    rows = svc.newest()["entries"]
    assert [(r["entry"], r["class_pos"]) for r in rows] == [("B", 1), ("A", 2), ("C", 1), ("D", 2)], rows


def t_the_grid_is_fixed_once_the_race_counts():
    svc, clock, path, _ctx = _grid_service()
    _feed(svc, clock, "A", "a", -20.0, 6.0)
    assert svc.standings()["state"] == "racing"
    assert svc.grid()["order"] == ["B", "A", "C", "D"] and svc.standings()["grid"] is None


def t_counting_rows_carry_no_qualifying_time():
    svc, clock, _path, _ctx = _grid_service()
    _feed(svc, clock, "A", "a", -20.0, 6.0)
    _feed(svc, clock, "B", "b", -60.0, 6.0)
    svc.tick()
    snap = svc.newest()
    assert snap["state"] == "racing"
    assert [r["entry"] for r in snap["entries"]][:2] == ["A", "B"], "the distance orders a counting race"
    assert all("quali_ms" not in r for r in snap["entries"]), snap["entries"]


def t_the_red_flag_before_the_start_keeps_the_grid_and_hides_the_times():
    svc, _clock, _path, _ctx = _grid_service()
    svc.red_flag("race_control:rc")
    svc.tick()
    rows = svc.newest()["entries"]
    assert [r["entry"] for r in rows] == ["B", "A", "C", "D"], rows
    assert all(r["quali_ms"] is None for r in rows), "positions only under the red flag"
    assert all(r["quali_ms"] is None for r in dr.public_view(svc.newest())["entries"]), \
        "the public page shows positions only under the red flag"



def _counted_grid():
    """A grid service whose race counted once (A crossed the line) and took a snapshot."""
    svc, clock, path, ctx = _grid_service()
    _feed(svc, clock, "A", "a", -20.0, 6.0)
    svc.tick()
    assert svc.newest()["state"] == "racing"
    assert dr.public_view(svc.newest())["grid"] is False, "the public page's grid gate closes with the count"
    return svc, clock, path, ctx


def t_a_failing_counted_mark_warns_once_per_failure_streak():
    svc, clock, _path, _ctx = _grid_service()
    real, failing = svc._save_actions, [True]

    def flaky(update):
        if failing[0]:
            raise OSError("disk full")
        return real(update)
    svc._save_actions = flaky
    seen, done = _relay_log()
    try:
        _feed(svc, clock, "A", "a", -20.0, 6.0)
        svc.tick()
        svc.tick()
        assert svc.newest()["state"] == "racing"
        first = [m for m in seen if "race counted mark not saved" in m]
        failing[0] = False
        svc.tick()
        svc.reset("rc:Anna")
        failing[0] = True
        _feed(svc, clock, "A", "a", 6.0, 40.0)
        svc.tick()
        svc.tick()
    finally:
        done()
    notes = [m for m in seen if "race counted mark not saved" in m]
    assert len(first) == 1, f"one warning for a streak of failed writes: {seen}"
    assert len(notes) == 2, f"a saved mark ends the streak, the next failure warns again: {seen}"


def t_a_relay_restart_mid_race_shows_no_grid_again():
    _svc, _clock, path, _ctx = _counted_grid()
    again, _clock, _path, _ctx = _grid_service(path=path)
    again.tick()
    snap = again.newest()
    assert snap["state"] == "waiting", "the rebuilt race has no packet yet"
    assert snap["grid"] is False, "the live timing automatic reads a closed grid as no new race"
    assert all("quali_ms" not in r for r in snap["entries"]), f"a race that counted shows no grid: {snap['entries']}"
    assert again.standings()["grid"] is None


def t_a_race_without_its_line_after_counting_shows_no_grid():
    _svc, _clock, path, _ctx = _counted_grid()
    again, _clock, _path, _ctx = _grid_service(path=path, trace=None)
    again.tick()
    assert again.newest()["state"] == "no_line" and again.newest()["grid"] is False
    assert all("quali_ms" not in r for r in again.newest()["entries"]), "no grid for the rest of the race"


def t_a_race_reset_and_a_new_event_bring_the_grid_back():
    svc, _clock, _path, _ctx = _counted_grid()
    svc.reset("director:ann")
    svc.tick()
    assert svc.newest()["entries"][0]["quali_ms"] == 118412, "a race started over waits on its grid again"
    assert svc.newest()["grid"] is True, "a race started over opens the grid for the live timing automatic"
    again, _clock, _path, _ctx = _grid_service(path=_path)
    again.tick()
    assert again.newest()["entries"][0]["quali_ms"] == 118412, "the reset outlives a relay restart"
    svc2, _clock, _path, _ctx = _counted_grid()
    svc2.new_event("director:ann")
    svc2.tick()
    assert svc2.newest()["entries"][0]["quali_ms"] == 118412, "a new event waits on its grid"


def t_the_grid_reads_its_files_only_when_they_change():
    svc, _clock, path, _ctx = _grid_service()
    reads, real = [], qr.read

    def counted(*a, **k):
        reads.append(a)
        return real(*a, **k)
    qr.read = counted
    try:
        svc.tick()
        svc.tick()
        svc.standings()
        assert len(reads) == 1, f"an unchanged result is read once: {len(reads)}"
        written = qr.write(qr.path_in(os.path.dirname(path)), "good", "Q", [{"entry": "D", "best_ms": 117000}])
        assert written, "the new result is stored"
        svc.tick()
    finally:
        qr.read = real
    assert len(reads) == 2 and svc.newest()["entries"][0]["entry"] == "D", "a new result is read again"



def _go_audit(svc, action):
    with open(dr.audit_path_for(svc._path), encoding="utf-8") as fh:
        return [r for r in map(json.loads, fh) if r["action"] == action]


def _go(svc, entry):
    return next((r for r in svc.standings()["go"]["rows"] if r["entry"] == entry), None)


def _go_restart():
    """A, B and C 100 m apart at 50 m/s; RED FLAG with Staggered release, every car then
    stands in the restart lobby's box."""
    svc, clock = _service([{"id": "good"}], wall=lambda: 1000.0 + clock[0])
    race = svc._current()
    cars = [Car(race, "A", "a", L - 15), Car(race, "B", "b", L - 115), Car(race, "C", "c", L - 215)]
    clock[0] = _drive(race, cars, [50, 50, 50], 0.0, 50)
    svc.red_flag("rc:Anna", mode="keep")
    for car in cars:
        _new_lobby(car, L - 15)
    clock[0] = _drive(race, cars, [None] * 3, clock[0], 3)
    return svc, clock, race, cars


def t_go_countdowns_run_a_staggered_restart_and_end_with_the_hold():
    svc, clock, race, cars = _go_restart()
    rows = svc.standings()["go"]["rows"]
    assert [r["entry"] for r in rows] == ["A", "B", "C"] and all(r["state"] == "pending" for r in rows), rows
    assert abs(_go(svc, "B")["seconds"] - 2.0) < 0.2, rows
    svc.go_time("rc:Anna", "C", 7.5)
    doc = dr._read_json(dr._actions_path_for(svc._path))
    assert doc["countdown"]["restart"]["edits"] == {"C": 7.5}, f"the edit survives a relay restart: {doc}"
    assert _go_audit(svc, "go_time")[-1]["who"] == "rc:Anna"
    svc.release("rc:Anna")
    cars[0].box = False
    clock[0] = _drive(race, cars, [40, None, None], clock[0], 1)
    assert _go(svc, "A")["state"] == "out" and not _go(svc, "A")["early"]
    assert _go(svc, "C")["state"] == "running", "A's box exit started its class"
    cars[2].box = False
    clock[0] = _drive(race, cars, [40, None, 40], clock[0], 1)
    assert _go(svc, "C")["state"] == "out" and _go(svc, "C")["early"], "C left 5.5 s before its zero"
    assert [(r["entry"], r["early"], r["who"]) for r in _go_audit(svc, "go_out")] == [("A", False, "race"), ("C", True, "race")]
    cars[1].box = False
    clock[0] = _drive(race, cars, [40, 40, 40], clock[0], 1)
    assert svc.standings()["go"]["rows"] == [], "every held car is out: the hold and its countdowns end"
    assert [r["entry"] for r in _go_audit(svc, "go_out")] == ["A", "C", "B"], "the exit that ended the hold counts too"
    assert dr._read_json(dr._actions_path_for(svc._path))["countdown"]["restart"]["ended"]


def t_go_countdowns_start_by_hand_take_a_go_and_go_with_a_race_reset():
    svc, clock, race, cars = _go_restart()
    svc.go_start("director:Bo", cls="")
    assert _go(svc, "B")["state"] == "running"
    svc.go_given("rc:Anna", "C")
    assert _go(svc, "C")["state"] == "given"
    for bad in (lambda: svc.go_start("rc:Anna"), lambda: svc.go_start("rc:Anna", cls="", entry="A"),
                lambda: svc.go_given("rc:Anna", "C"), lambda: svc.go_time("rc:Anna", "B", -1)):
        try:
            bad()
            raise AssertionError("refused")
        except ValueError:
            pass
    svc.reset("rc:Anna")
    assert svc.standings()["go"]["rows"] == [] and svc._go.state() == {}


def t_a_rejoin_countdown_starts_at_the_leaders_box_stop_and_ends_at_the_teams_box_exit():
    svc, clock = _service([{"id": "good"}], multi=True, wall=lambda: 1000.0 + clock[0])
    race = svc._current()
    a, d = Car(race, "A", "a1", L - 15), Car(race, "D", "d1", L - 315)
    clock[0] = _drive(race, [a, d], [50, 50], 0.0, 50)
    clock[0] = _drive(race, [a], [50], clock[0], 10)             # D's lobby dropped it
    svc.go_time("rc:Anna", "D", 30)
    assert _go(svc, "D")["state"] == "pending" and _go(svc, "D")["kind"] == "rejoin"
    a.box = True                                                  # no stint switch: NEXT is the broadcast's
    stop = clock[0]
    clock[0] = _drive(race, [a], [None], clock[0], 10)
    row = _go(svc, "D")
    assert row["state"] == "running" and abs(row["left_s"] - (30 - (clock[0] - stop))) < 0.3, (row, clock[0] - stop)
    d2 = Car(race, "D", "d2", L - 15)
    d2.box = True
    clock[0] = _drive(race, [a, d2], [None, None], clock[0], 3)
    d2.box = False
    clock[0] = _drive(race, [a, d2], [None, 40], clock[0], 1)
    row = _go(svc, "D")
    assert row["state"] == "out" and row["early"], f"D's next car left 16 s before its zero: {row}"
    assert dr.Service(svc._path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                      multi_lobby=lambda: True, clock=lambda: clock[0],
                      wall=lambda: 1000.0 + clock[0])._go.rows(1000.0 + clock[0])[0]["state"] == "out", \
        "the board survives a relay restart"


def t_race_control_restarts_in_the_next_stint_audited_and_kept_through_a_relay_restart():
    svc, wall, d = _crash_service(multi=True)
    cars = _three(svc)
    _ticking(svc, wall, cars, [50] * 3, 30)
    wall[0] += 5.0
    assert _refusal(lambda: svc.restart_stint("rc:Anna", True, 1)) == "that crash is not the red flag on now"
    svc.red_flag("rc:Anna")
    for bad in ((1, 1), (None, 1), (True, None), (True, True), (True, "1")):
        assert _refusal(lambda bad=bad: svc.restart_stint("rc:Anna", *bad)), bad
    assert _refusal(lambda: svc.restart_stint("rc:Anna", True, 2)) == "that crash is not the red flag on now"
    assert all(r["action"] != "restart_stint" for r in _audit(os.path.join(d, "driver-race.json"))), \
        "a refused choice is not audited"
    st = svc.restart_stint("rc:Anna", True, 1)
    assert (st["restart"]["stint"], st["restart"]["next"]) == (1, True), st["restart"]
    last = _audit(os.path.join(d, "driver-race.json"))[-1]
    last.pop("ts")
    assert last == {"who": "rc:Anna", "action": "restart_stint", "stint": 2, "crash": 1}, last
    assert dr._read_json(dr._actions_path_for(os.path.join(d, "driver-race.json")))["crash"]["grid"]["next"] is True, \
        "the choice is saved with the crash"
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall, multi=True)
    assert again.standings()["restart"]["next"] is True, "a relay restart keeps the choice"
    again.restart_stint("director:Ben", False, 1)
    assert _audit(os.path.join(d, "driver-race.json"))[-1]["stint"] == 1
    assert again.standings()["restart"]["next"] is False



def t_race_control_ends_the_race_under_the_red_flag_audited_recorded_and_kept():
    from test_race_distance import _FROZEN
    svc, wall, d, _cars = _crash()
    path = os.path.join(d, "driver-race.json")
    _ticking(svc, wall, [], [], 3)
    frozen = svc.standings()
    assert frozen["red_flag"] and frozen["restart"]["end_ok"], frozen["restart"]
    for bad in (None, "1", True, 1.0):
        assert _refusal(lambda bad=bad: svc.end_red_flag("rc:Anna", bad)) == "crash is a whole number", bad
    assert _refusal(lambda: svc.end_red_flag("rc:Anna", 2)) == "that crash is not the red flag on now"
    assert all(r["action"] != "red_flag_end" for r in _audit(path)), "a refused end is not audited"
    st = svc.end_red_flag("rc:Anna", 1)
    assert st["state"] == "finished" and not st["red_flag"] and st["result_frozen"] is True, st["state"]
    assert svc.result_frozen(), "the RC route asks before it raises cover and banner"
    assert [{k: r[k] for k in _FROZEN} for r in st["entries"]] == [{k: r[k] for k in _FROZEN} for r in frozen["entries"]], \
        f"the result is the frozen standings: {st['entries']} {frozen['entries']}"
    assert all(r["finished"] and r["status"] == "racing" for r in st["entries"]), st["entries"]
    last = _audit(path)[-1]
    last.pop("ts")
    assert last == {"who": "rc:Anna", "action": "red_flag_end", "crash": 1}, last
    assert dr._read_json(dr._actions_path_for(path))["crash"]["ended_wall"] is not None, "the end is saved"
    _ticking(svc, wall, [], [], 3)
    assert svc.race_state() == "finished", "the exporter and the live timing see a finished race"
    assert svc._recorder()._writer.flush(WRITER_WAIT_S), "the recording's writes finished"
    rec = svc.recording_status()
    assert not rec["running"], "the recording took its final sample and stopped"
    red = next(e for e in rec["events"] if e["kind"] == "red_flag")
    assert red["ended_by"] == "finish" and red["released_at"] is not None, f"the red flag event ends with the race: {red}"
    sample = svc.recording_at(rec["span"][1])
    assert sample["state"] == "finished" and [r["entry"] for r in sample["rows"]] == [r["entry"] for r in st["entries"]], \
        f"the final sample is the result: {sample}"
    src = svc.result_source()
    assert src["state"] == "finished" and [(r["entry"], r["gap_s"], r["status"], r["finished"]) for r in src["entries"]] \
        == [(r["entry"], r["gap_s"], r["status"], r["finished"]) for r in st["entries"]], src["entries"]
    assert _refusal(lambda: svc.end_red_flag("rc:Anna", 1)) == "the race has finished"
    assert _refusal(lambda: svc.estimate("rc:Anna", "B", "A", 2.0)), "no estimate after the end"
    kept = dr._read_json(dr._actions_path_for(path))
    assert _refusal(lambda: svc.rejoin("rc:Anna", "A", True)) == dr.RESULT_FROZEN
    assert dr._read_json(dr._actions_path_for(path)) == kept, "a refused rejoin mark saves nothing"
    assert _refusal(lambda: svc.hand_dc("rc:Anna", "A", 0)) == dr.RESULT_FROZEN
    assert not [e for e in svc.recording_status()["events"] if e.get("hand")], "a refused hand DC records nothing"
    assert _refusal(lambda: svc.override_change("rc:Anna", "A", "a", "exit")) == dr.RESULT_FROZEN
    assert _refusal(lambda: svc.dismiss_early("rc:Anna", "A")) == dr.RESULT_FROZEN
    assert dr._read_json(dr._actions_path_for(path)) == kept, "the refused hiccup actions save nothing"
    st = svc.retire("rc:Anna", "C", True)
    assert next(r for r in st["entries"] if r["entry"] == "C")["status"] == "retired", "a DNF after the end counts"
    st = svc.correct("rc:Anna", "B", 0.0, 1, "drive through")
    assert next(r for r in st["entries"] if r["entry"] == "B")["pit_stops"] == 1, "so does a pit correction"
    saved = dr._read_json(dr._actions_path_for(path))
    assert saved["retired"] == ["C"] and saved["crash"]["ended_wall"] is not None, f"saved with the end: {saved}"
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall)
    back = again.standings()
    assert back["state"] == "finished" and not back["red_flag"] and \
        [(r["entry"], r["status"], r["gap_s"], r["pit_stops"]) for r in back["entries"]] == \
        [(r["entry"], r["status"], r["gap_s"], r["pit_stops"]) for r in svc.standings()["entries"]], \
        "a relay restart keeps the result with its changes"
    again.tick()
    assert again._recorder()._writer.flush(WRITER_WAIT_S), "the restarted relay's writes finished"
    assert not again.recording_status()["running"], "nor does it record again"


def t_a_plain_finish_under_the_red_flag_is_the_same_end_and_saved():
    svc, wall, d, _cars = _crash()
    _ticking(svc, wall, [], [], 3)
    frozen = svc.standings()
    svc.finish("rc:Anna")
    st = svc.standings()
    assert st["state"] == "finished" and not st["red_flag"] and \
        [(r["entry"], r["gap_s"]) for r in st["entries"]] == [(r["entry"], r["gap_s"]) for r in frozen["entries"]], st
    _ticking(svc, wall, [], [], 5)
    svc.finish("rc:Ben")
    assert [(r["entry"], r["gap_s"], r["gap_time_s"]) for r in svc.standings()["entries"]] == \
        [(r["entry"], r["gap_s"], r["gap_time_s"]) for r in st["entries"]], "a second Finish from the other desk moves nothing"
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall)
    assert again.standings()["state"] == "finished", "saved like the explicit end"



def t_after_the_frozen_end_a_name_fix_reaches_the_result_and_a_red_flag_is_refused():
    svc, wall, d, _cars = _crash()
    path = os.path.join(d, "driver-race.json")
    svc.end_red_flag("rc:Anna", 1)
    svc.set_driver_name("rc:Anna", "A", "Max Fix", driver="Driver")
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["driver"] == "Max Fix", row
    assert next(r for r in svc.result_source()["entries"] if r["entry"] == "A")["driver"] == "Max Fix"
    audit, saved = _audit(path), dr._read_json(dr._actions_path_for(path))["crash"]
    assert _refusal(lambda: svc.red_flag("rc:Anna")) == dr.RESULT_FROZEN
    assert _audit(path) == audit and dr._read_json(dr._actions_path_for(path))["crash"] == saved, \
        "a refused red flag is neither audited nor saved"
    again, _w, _d = _crash_service(d=d, offset=2000.0, wall=wall)
    back = again.standings()
    assert not back["red_flag"] and next(r for r in back["entries"] if r["entry"] == "A")["driver"] == "Max Fix", \
        "a relay restart keeps the name fix and no red flag"



def _hiccup_service():
    """A's next car leaves its box while A's old car still races; B races 50 m behind A."""
    svc, clock, path, league = _ctl(multi=True)
    svc.set_stints(3, None)
    feed = _ToService(svc, clock)
    old, b = Car(feed, "A", "a1", L - 15, "Max"), Car(feed, "B", "b1", L - 65, "Ann")
    t = _drive(feed, [old, b], [50, 50], 0.0, 60)
    new = Car(feed, "A", "a2", L - 15, "Lea")
    new.box = True
    t = _drive(feed, [old, b, new], [50, 50, None], t, 3)
    new.box = False
    _drive(feed, [old, b, new], [50, 50, 40], t, 5)
    return svc, feed, [old, b, new], path, league


def t_an_early_box_exit_is_audited_and_race_control_decides_it():
    svc, _feed, _cars, path, _league = _hiccup_service()
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["early_exit"] == {"conn": "a2", "driver": "Lea", "anchors": ["exit", "now"]} and row["driver"] == "Max", row
    marks = [r for r in _audit(path) if r["action"] == "early_exit"]
    assert [(r["who"], r["entry"]) for r in marks] == [("race", "A")], f"the mark is audited once: {marks}"
    assert _refusal(lambda: svc.dismiss_early("rc:Anna", "B")) == "that team has no early box exit to decide"
    assert _refusal(lambda: svc.override_change("rc:Anna", "A", "a2", "later")) == "anchor is now, stop or exit"
    assert _refusal(lambda: svc.override_change("rc:Anna", "A", "a2", "stop")) == "the old car has not stood in its box"
    assert not [r for r in _audit(path) if r["action"] in ("change", "early_exit_dismiss")], "a refusal is not audited"
    st = svc.override_change("rc:Anna", "A", "a2", "exit")
    row = next(r for r in st["entries"] if r["entry"] == "A")
    assert row["driver"] == "Lea" and row["early_exit"] is None and row["pit_stops"] == 1, row
    last = _audit(path)[-1]
    last.pop("ts")
    assert last == {"who": "rc:Anna", "action": "change", "entry": "A", "conn": "a2", "anchor": "exit"}, last
    svc, _feed, _cars, path, _league = _hiccup_service()
    st = svc.dismiss_early("director:Ben", "A")
    assert next(r for r in st["entries"] if r["entry"] == "A")["early_exit"] is None
    last = _audit(path)[-1]
    last.pop("ts")
    assert last == {"who": "director:Ben", "action": "early_exit_dismiss", "entry": "A"}, last


def t_a_doubtful_session_signal_is_audited_and_race_control_decides_it():
    for new, action in ((True, "session_new"), (False, "session_same")):
        svc, feed, cars, path, _league = _hiccup_service()
        old = cars[0]
        t = 100.0
        old.best_ms = 70000
        t = _drive(feed, [old], [50], t, 1)
        old.best_ms = old.last_ms = -1
        _drive(feed, [old], [50], t, 1)
        row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
        assert row["session_doubt"] and row["distance_m"], row
        assert _refusal(lambda svc=svc: svc.decide_session("rc:Anna", "B", True)) == \
            "that team has no session change to decide"
        assert _refusal(lambda svc=svc: svc.decide_session("rc:Anna", "A", "yes")) == "new is true or false"
        st = svc.decide_session("rc:Anna", "A", new)
        assert next(r for r in st["entries"] if r["entry"] == "A")["session_doubt"] is None
        got = [(r["who"], r["action"], r["entry"]) for r in _audit(path) if r["action"].startswith("session")]
        assert got == [("race", "session_doubt", "A"), ("rc:Anna", action, "A")], got


def t_set_estimate_on_a_sending_car_holds_its_gap_as_a_tagged_correction():
    svc, feed, cars, path, league = _hiccup_service()
    before = next(r for r in svc.standings()["entries"] if r["entry"] == "B")
    assert _refusal(lambda: svc.estimate("rc:Anna", "B", "A", 3000.0)), "a gap past the history is refused"
    race = svc._current()
    race.gap_metres = lambda *_a, **_k: dr.MAX_CORRECTION_M + 1
    assert _refusal(lambda: svc.estimate("rc:Anna", "B", "A", 3.0)), "a gap past the correction limit is refused"
    del race.gap_metres
    assert not [r for r in _audit(path) if r["action"] in ("correct", "estimate")], "a refusal is not audited"
    st = svc.estimate("rc:Anna", "B", "A", 3.0)
    row = next(r for r in st["entries"] if r["entry"] == "B")
    assert row["estimate"] is None and abs(row["correction_m"] - -100.0) < 5 \
        and abs(row["distance_m"] - before["distance_m"] - row["correction_m"]) < 6, \
        f"B, still sending, is put 3 s behind A, 2 s further back, as a correction: {row} {before}"
    last = _audit(path)[-1]
    last.pop("ts")
    metres = last.pop("metres")
    assert metres == row["correction_m"] and last == {
        "who": "rc:Anna", "action": "correct", "entry": "B", "pit_stops": 0, "reason": "3 s behind A",
        "held_gap": True, "ref": "A", "seconds": 3.0, "ahead": False}, last
    assert dr._read_json(dr._actions_path_for(path))["gaps"] == {"B": metres}
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.update({"entry": "B", "conn": "b", "name": "Ann"}, _sample(0.1, -20, 0))
    back = next(r for r in again.standings()["entries"] if r["entry"] == "B")
    assert back["correction_m"] == metres, f"it comes back like a correction: {back}"


def t_set_estimate_holds_a_gap_only_for_a_car_that_sent_within_a_second():
    for after, held in ((dr.race_distance.SENDING_S - 0.1, True), (dr.race_distance.SENDING_S + 0.1, False)):
        svc, feed, _cars, path, _league = _hiccup_service()
        feed.clock[0] += after
        row = next(r for r in svc.estimate("rc:Anna", "B", "A", 2.0)["entries"] if r["entry"] == "B")
        gaps = dr._read_json(dr._actions_path_for(path)).get("gaps", {})
        assert ("B" in gaps) == held and (row["estimate"] is None) == held, \
            f"{after} s after its last sample: {'a held gap' if held else 'an estimate'}: {row} {gaps}"

def t_an_estimate_armed_on_a_briefly_quiet_car_ends_when_it_sends_again():
    svc, feed, cars, path, _league = _hiccup_service()
    old, b, new = cars
    t = _drive(feed, [b, new], [50, 40], feed.clock[0], 2)
    row = next(r for r in svc.estimate("rc:Anna", "A", "B", 2.0)["entries"] if r["entry"] == "A")
    assert row["estimate"] is not None and "A" not in dr._read_json(dr._actions_path_for(path)).get("gaps", {}), row
    t = _drive(feed, [b, new], [50, 40], t, 1)
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["estimate"] is not None, f"the team's other car sending drops nothing: {row}"
    t = _drive(feed, [old, b, new], [50, 50, 40], t, 3)
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["estimate"] is None, f"its car sends again: the armed estimate is gone: {row}"
    ends = [r for r in _audit(path) if r["action"] == "estimate_end"]
    assert [(r["who"], r["entry"], r["reason"]) for r in ends] == [("race", "A", "car_sending")], ends
    _drive(feed, [b, new], [50, 40], t, dr.race_distance.NO_DATA_S + 2)
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["estimate"] is None and row["status"] == "no_data", f"a later dropout fires no old gap: {row}"


def t_change_now_removes_the_held_gap_and_keeps_other_corrections():
    svc, _feed, _cars, path, _league = _hiccup_service()
    svc.correct("rc:Anna", "A", -30.0, 0, "track limits")
    first = next(r for r in svc.estimate("rc:Anna", "A", "B", 2.0)["entries"] if r["entry"] == "A")["correction_m"]
    second = next(r for r in svc.estimate("rc:Anna", "A", "B", 1.0)["entries"] if r["entry"] == "A")["correction_m"]
    held = dr._read_json(dr._actions_path_for(path))["gaps"]["A"]
    assert abs(held - (second + 30.0)) < 0.2 and first != second, f"a second gap replaces the first: {held}"
    row = next(r for r in svc.override_change("rc:Anna", "A", "a2", "exit")["entries"] if r["entry"] == "A")
    assert row["correction_m"] == -30.0, f"only the held gap goes, the penalty stays: {row}"
    assert "A" not in dr._read_json(dr._actions_path_for(path)).get("gaps", {})
    removed = _audit(path)[-1]
    assert (removed["action"], removed["held_gap"], removed["metres"]) == ("correct", False, -held), removed
    svc, _feed, _cars, path, _league = _hiccup_service()
    held = next(r for r in svc.estimate("rc:Anna", "A", "B", 2.0)["entries"] if r["entry"] == "A")["correction_m"]
    assert held < 0
    svc.correct("rc:Anna", "A", 5.0, 0, "partly back")
    assert dr._read_json(dr._actions_path_for(path))["gaps"]["A"] == round(held + 5.0, 1), \
        "a hand correction against the held gap uses part of it"
    svc.correct("rc:Anna", "A", -3.0, 0, "same way")
    assert dr._read_json(dr._actions_path_for(path))["gaps"]["A"] == round(held + 5.0, 1), \
        "one in its direction leaves it"
    svc.correct("rc:Anna", "A", -held + 50.0, 0, "undo the gap and more")
    assert "A" not in dr._read_json(dr._actions_path_for(path))["gaps"], "used up, never past zero"
    st = svc.override_change("rc:Anna", "A", "a2", "exit")
    assert _audit(path)[-1]["action"] == "change", "a gap cancelled by hand is not removed again"
    assert next(r for r in st["entries"] if r["entry"] == "A")["correction_m"] == round(held + 5.0 - 3.0 - held + 50.0, 1)
    for bad in ({"A": "x"}, {"A": True}, {"A": float("nan")}, {"A": None}, [1], "x", 5):
        svc, _feed, _cars, path, _league = _hiccup_service()
        actions = dr._actions_path_for(path)
        dr._write_json(actions, dict(dr._read_json(actions), gaps=bad))
        st = svc.override_change("rc:Anna", "A", "a2", "exit")
        assert next(r for r in st["entries"] if r["entry"] == "A")["driver"] == "Lea"
        assert _audit(path)[-1]["action"] == "change", f"no held gap, no removal: {bad!r}"
    svc, _feed, _cars, path, _league = _hiccup_service()
    real = dr._saved_gap
    dr._saved_gap = lambda *_a: (_ for _ in ()).throw(OSError("disk"))
    try:
        svc.override_change("rc:Anna", "A", "a2", "exit")
    except OSError:
        pass  # expected
    else:
        raise AssertionError("the failing read reaches the caller")
    finally:
        dr._saved_gap = real
    row = next(r for r in svc.standings()["entries"] if r["entry"] == "A")
    assert row["driver"] == "Max" and row["early_exit"] is not None, \
        f"a read that fails comes before the change, so nothing is half done: {row}"


def t_a_passed_over_early_car_survives_a_relay_restart_through_the_actions_file():
    svc, feed, cars, path, league = _hiccup_service()
    old, b, new = cars
    svc.dismiss_early("rc:Anna", "A")
    actions = dr._actions_path_for(path)
    assert dr._read_json(actions)["passed"] == {"A": {"lobby": 1, "conns": ["a2"]}}, \
        "Keep old car saves the passed-over car with the field lobby"
    clock = [0.0]
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: clock[0], league_path=league)
    again.set_stints(3, None)
    feed = _ToService(again, clock)
    old, b, lea = Car(feed, "A", "a1", 3 * L - 15, "Max"), Car(feed, "B", "b1", 3 * L - 65, "Ann"), \
        Car(feed, "A", "a2", 3 * L - 15, "Lea")
    t = _drive(feed, [old, b], [50, 50], 0.0, 20)
    held = next(r for r in again.standings()["entries"] if r["entry"] == "A")["distance_m"]
    lea.along = old.along
    _drive(feed, [b, lea], [50, 50], t, dr.race_distance.NO_DATA_S + 5)
    row = next(r for r in again.standings()["entries"] if r["entry"] == "A")
    assert row["driver"] == "Max" and abs(row["distance_m"] - held) < 1, \
        f"Keep old car, a relay restart, the old car quiet: the early car never takes over quietly: {row} {held}"
    for clear in ("reset", "race_start", "new_event"):
        svc, _feed, _cars, path, _league = _hiccup_service()
        svc.dismiss_early("rc:Anna", "A")
        if clear == "reset":
            svc.reset("rc:Anna")
        elif clear == "race_start":
            svc.race_start("rc:Anna")
        else:
            svc.new_event()
        assert "passed" not in dr._read_json(dr._actions_path_for(path)), f"{clear} clears it"
    svc, _feed, _cars, path, _league = _hiccup_service()
    actions = dr._actions_path_for(path)
    for bad in ({"A": "a2"}, [1], {"A": [3]}):
        dr._write_json(actions, dict(dr._read_json(actions), passed=bad))
        again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                           multi_lobby=lambda: True, clock=lambda: 5.0, league_path=_league)
        again.update({"entry": "A", "conn": "a1", "name": "Max"}, _sample(0.1, -20, 0))
        assert again._current().passed_marks() == {}, bad
    svc, _feed, _cars, path, league = _hiccup_service()
    svc.dismiss_early("rc:Anna", "A")
    actions = dr._actions_path_for(path)
    dr._write_json(actions, dict(dr._read_json(actions), lobbies={"A": 2, "B": 2}))
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 5.0, league_path=league)
    again.set_stints(3, None)
    again.update({"entry": "A", "conn": "a1", "name": "Max"}, _sample(0.1, -20, 0))
    assert "passed" not in dr._read_json(actions), \
        "restarted in a later field lobby, the actions file drops the decision of an earlier one"


def t_an_early_box_exit_survives_a_relay_restart_through_the_actions_file():
    svc, _feed, _cars, path, league = _hiccup_service()
    assert dr._read_json(dr._actions_path_for(path))["early"] == {
        "A": {"conn": "a2", "old": "a1", "driver": "Lea", "old_driver": "Max"}}, \
        "the mark is saved with both cars' connections"
    clock = [0.0]
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: clock[0], league_path=league)
    again.set_stints(3, None)
    feed = _ToService(again, clock)
    lea, old = Car(feed, "A", "a2", 2 * L - 15, "Lea"), Car(feed, "A", "a1", 3 * L - 15, "Max")
    _drive(feed, [lea, old], [40, 50], 0.0, 20)
    row = next(r for r in again.standings()["entries"] if r["entry"] == "A")
    assert row["driver"] == "Max" and row["early_exit"] == {"conn": "a2", "driver": "Lea", "anchors": ["now"]}, \
        f"after the restart Lea's car still waits for Race Control: {row}"
    assert len([r for r in _audit(path) if r["action"] == "early_exit"]) == 1, "the restored mark is no new one"
    again.dismiss_early("rc:Anna", "A")
    assert "early" not in dr._read_json(dr._actions_path_for(path)), "a decision removes it"
    svc, _feed, _cars, path, league = _hiccup_service()
    clock = [0.0]
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: clock[0], league_path=league)
    again.set_stints(3, None)
    feed = _ToService(again, clock)
    lea, b = Car(feed, "A", "a2", 2 * L - 15, "Lea"), Car(feed, "B", "y1", 3 * L - 65, "Ann")
    t = _drive(feed, [lea, b], [40, 50], 0.0, 20)
    assert next(r for r in again.standings()["entries"] if r["entry"] == "A")["distance_m"] is None, \
        "alone the early car waits"
    again.override_change("rc:Anna", "A", "a2", "now")
    _drive(feed, [lea, b], [40, 50], t, 5)
    row = next(r for r in again.standings()["entries"] if r["entry"] == "A")
    saved = dr._read_json(dr._actions_path_for(path))
    assert row["driver"] == "Lea" and row["distance_m"] is not None and saved["lobbies"]["A"] == 2 \
        and "early" not in saved, f"Change now lets it count in the next lobby: {row} {saved}"
    svc, _feed, _cars, path, _league = _hiccup_service()
    svc.red_flag("rc:Anna")
    assert "early" not in dr._read_json(dr._actions_path_for(path)), "a red flag ends it in the file too"
    svc, _feed, _cars, path, _league = _hiccup_service()
    svc.retire("rc:Anna", "A", True)
    assert "early" not in dr._read_json(dr._actions_path_for(path)), "so does a retirement"
    svc, _feed, _cars, path, _league = _hiccup_service()
    svc.estimate("rc:Anna", "B", "A", 1.0)
    svc.reset("tailnet")
    assert "early" not in dr._read_json(dr._actions_path_for(path)) and \
        "gaps" not in dr._read_json(dr._actions_path_for(path)), "a race reset drops both"



def t_an_answered_crash_question_drops_the_early_box_exit_from_the_actions_file():
    svc, _feed, _cars, path, league = _hiccup_service()
    assert "early" in dr._read_json(dr._actions_path_for(path))
    crash = svc._current().crash
    svc._crash_question = {"crash": crash, "by": "rc:Anna", "at": 0.0, "mode": "keep", "dc": []}
    svc.answer_crash("rc:Anna", "new", crash)
    assert "early" not in dr._read_json(dr._actions_path_for(path)), \
        "the answered red flag ends the early box exit in the file too"
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: True, clock=lambda: 0.0, league_path=league)
    again.set_stints(3, None)
    assert again._current().early_marks() == {}, "a relay restart brings back no dropped mark"


def t_a_failed_go_board_write_is_taken_again_at_the_next_check():
    svc, clock, race, cars = _go_restart()
    real, fails = svc._save_actions, [2]   # go_time's write and its standings' retry

    def flaky(update):
        probe = {}
        update(probe)
        if fails[0] and probe.get("countdown", {}).get("restart", {}).get("edits") == {"C": 7.5}:
            fails[0] -= 1
            raise OSError("disk full")
        real(update)
    svc._save_actions = flaky
    svc.go_time("rc:Anna", "C", 7.5)
    doc = dr._read_json(dr._actions_path_for(svc._path))
    assert fails[0] == 0 and doc.get("countdown", {}).get("restart", {}).get("edits") != {"C": 7.5}, \
        f"both writes failed without failing the route: {fails} {doc}"
    svc.tick()
    doc = dr._read_json(dr._actions_path_for(svc._path))
    assert doc["countdown"]["restart"]["edits"] == {"C": 7.5}, f"the next check writes the board: {doc}"


def t_two_driver_renames_at_once_both_reach_the_actions_file():
    import threading
    svc, _clock = _service([{"id": "good"}])
    actions = dr._actions_path_for(svc._path)
    real_read, other = dr._read_json, []

    def read(path):
        doc = real_read(path)
        if path == actions and threading.current_thread() is main and not other:
            t = threading.Thread(target=svc.set_driver_name, args=("rc:Bo", "B", "Ann B"))
            other.append(t)
            t.start()
            t.join(0.3)   # the rename racing this one, done before this one writes unless the lock holds it
        return doc
    main = threading.current_thread()
    dr._read_json = read
    try:
        svc.set_driver_name("rc:Anna", "A", "Max A")
    finally:
        dr._read_json = real_read
    other[0].join()
    names = sorted(map(tuple, dr._read_json(actions)["driver_names"]))
    assert names == [("A", "", "Max A"), ("B", "", "Ann B")], f"neither rename is lost: {names}"


def t_a_failed_fastest_lap_write_is_taken_again():
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, _clock, _path = _dash_service(ctx)
    svc._current().fastest = {"entry": "A", "driver": "Max A", "ms": 61234}
    real, fails = dr._write_json, [1]

    def flaky(path, doc):
        if path == svc._fastest_path() and fails[0]:
            fails[0] -= 1
            raise OSError("disk full")
        real(path, doc)
    dr._write_json = flaky
    try:
        svc.save_fastest()
        assert not os.path.exists(svc._fastest_path())
        svc.save_fastest()
    finally:
        dr._write_json = real
    assert dr._read_json(svc._fastest_path()).get("ms") == 61234, "the next save writes the lap the failed one lost"


def t_the_newest_fastest_lap_is_the_one_written_last():
    import threading
    ctx = {"roster": ROSTER, "stint": None, "remaining": None, "mode": "race"}
    svc, _clock, _path = _dash_service(ctx)
    race = svc._current()
    race.fastest = {"entry": "A", "driver": "Max A", "ms": 61234}
    real, other = dr._write_json, []

    def write(path, doc):
        if path == svc._fastest_path() and not other:
            race.fastest = {"entry": "B", "driver": "Ann B", "ms": 60999}
            t = threading.Thread(target=svc.save_fastest)
            other.append(t)
            t.start()
            t.join(0.3)   # the newer save, done before this older one writes unless it waits
        real(path, doc)
    dr._write_json = write
    try:
        svc.save_fastest()
        other[0].join()
    finally:
        dr._write_json = real
    assert dr._read_json(svc._fastest_path()).get("ms") == 60999, "an older snapshot never overwrites a newer one"

RESULT_ROW_KEYS = {"pos", "entry", "number", "driver", "team", "color", "text_color", "brand", "brand_name",
                   "best_ms", "gap_ms"}


def _result_service():
    conns = [{"entry": "A", "segment": "Q", "name": "Max", "latest": {"best_ms": 90500}},
             {"entry": "B", "segment": "Q", "name": "Ann", "latest": {"best_ms": 91100}}]
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": conns}
    svc, _path = _quali_service(ctx)
    svc.tick()
    svc.tick()                                     # the second snapshot reads the written result
    return svc, ctx


def t_the_qualifying_snapshot_carries_the_result_pages_and_the_flag():
    svc, _ctx = _result_service()
    snap = svc.dashboard()
    assert snap["result_shown"] is False, snap
    assert [p["title"] for p in snap["result_pages"]] == ["Qualifying result"], snap["result_pages"]
    row = snap["result_pages"][0]["rows"][0]
    assert row == {"pos": 1, "entry": "A", "number": "1", "driver": "Max", "team": "Red Bulls", "color": "#c00",
                   "text_color": "#fff", "brand": "", "brand_name": "", "best_ms": 90500, "gap_ms": 0}, \
        f"a result row names the driver who set its time: {row}"
    assert snap["result_pages"][0]["rows"][1]["gap_ms"] == 600, snap["result_pages"][0]["rows"]


def t_the_service_knows_whether_a_result_can_show():
    ctx = {"roster": ROSTER, "stint": "Q", "mode": "qualifying", "segment": "Q", "connections": []}
    empty, _path = _quali_service(ctx)
    assert empty.has_result_pages() is False, "no lap stored yet: nothing to show"
    svc, _ctx = _result_service()
    assert svc.has_result_pages() is True, "a stored lap gives the result page"


def t_the_result_flag_is_audited_and_only_a_change_counts():
    svc, _ctx = _result_service()
    assert svc.set_quali_result("director:bob", True) is True and svc.quali_result_shown() is True
    assert svc.set_quali_result("director:bob", True) is False, "showing it again changes nothing"
    audit = dr.audit_path_for(svc._path)
    with open(audit, encoding="utf-8") if os.path.exists(audit) else open(os.devnull, encoding="utf-8") as fh:
        logged = [json.loads(line) for line in fh if '"quali_result"' in line]
    assert [(r["who"], r["on"]) for r in logged] == [("director:bob", True)], logged
    svc.tick()
    assert svc.dashboard()["result_shown"] is True, "the snapshot carries the flag, so viewers see it delayed"


def t_the_result_flag_ends_with_qualifying_and_with_a_new_event():
    svc, ctx = _result_service()
    svc.set_quali_result("director:bob", True)
    ctx["mode"] = "race"
    svc.tick()
    assert svc.quali_result_shown() is False, "leaving qualifying mode takes the result off"
    assert "result_pages" not in svc.dashboard(), "a race snapshot carries no result pages"
    ctx["mode"] = "qualifying"
    svc.set_quali_result("director:bob", True)
    svc.new_event("tailnet")
    assert svc.quali_result_shown() is False, "a new event starts without the result"


def t_the_public_view_carries_the_result_pages_only_while_shown():
    svc, _ctx = _result_service()
    assert "result_pages" not in dr.public_view(svc.dashboard("public")), "not shown: no result pages"
    svc.set_quali_result("director:bob", True)
    svc.tick()
    snap = svc.dashboard("live")
    pub = dr.public_view(dict(snap, result_pages=[dict(p, extra="x", rows=[dict(r, conn="leak",
                                                                                  compound="RS")
                                                                             for r in p["rows"]])
                                                  for p in snap["result_pages"]]))
    assert [set(p) for p in pub["result_pages"]] == [{"title", "kind", "rows"}], pub["result_pages"]
    assert {frozenset(r) for r in pub["result_pages"][0]["rows"]} == {frozenset(RESULT_ROW_KEYS)}, \
        f"a result row carries exactly the allowlisted fields: {pub['result_pages'][0]['rows']}"
    assert set(pub) - set(dr.public_view(dict(snap, result_shown=False))) == {"result_pages"}, \
        "the result adds no other public field"


def t_the_public_result_takes_the_public_delay():
    svc, _ctx = _result_service()
    dr.write_settings(svc._path, {"formation": False, "public_delay_s": 30})
    clock = [0.0]
    svc._clock = lambda: clock[0]
    svc.set_quali_result("director:bob", True)
    clock[0] = 30.5
    svc.tick()
    assert svc.dashboard("public")["result_pages"], "the delayed snapshot holds the pages"
    assert "result_pages" not in dr.public_view(svc.dashboard("public")), "the public page sees the switch 30 s later"
    clock[0] = 61.0
    svc.tick()
    assert "result_pages" in dr.public_view(svc.dashboard("public")), "after the public delay it shows"


def t_result_rows_name_a_brand_only_with_a_logo():
    view = {"v": 1, "qualifying": [], "result_pages": [{"title": "Q", "kind": "result", "rows": [
        {"entry": "A", "brand": "bmw"}, {"entry": "B", "brand": "ghost"}]}]}
    out = dr.public_brands(view, lambda k: k == "bmw")
    assert [r["brand"] for r in out["result_pages"][0]["rows"]] == ["bmw", ""], out
    assert view["result_pages"][0]["rows"][1]["brand"] == "ghost", "the snapshot stays untouched"



def t_race_control_turns_the_safety_car_on_and_off_and_each_change_is_audited():
    svc, _clock, path, _league = _ctl()
    assert svc.standings()["safety_car"] is None and svc.safety_car_state() is None
    st = svc.safety_car("race_control:Anna", True, ("chip",))
    assert st["safety_car"] == {"since": 1_800_000_000.0, "by": "race_control:Anna", "kind": "sc", "shown": ["chip"]}, \
        st["safety_car"]
    again = svc.safety_car("race_control:Ben", True, ("graphic",))
    assert again["safety_car"]["by"] == "race_control:Anna", "a second press while it is out changes nothing"
    vsc = svc.safety_car("race_control:Ben", True, ("chip",), kind="vsc")
    assert vsc["safety_car"]["kind"] == "vsc" and vsc["safety_car"]["by"] == "race_control:Ben", \
        f"the other kind replaces it: {vsc['safety_car']}"
    assert svc.safety_car("race_control:Ben", False)["safety_car"] is None
    assert svc.safety_car("race_control:Ben", False)["safety_car"] is None, "off twice stays off"
    try:
        svc.safety_car("race_control:Ben", True, kind="fcy")
        raise AssertionError("an unknown kind is refused")
    except ValueError:
        pass
    sc = [(r["who"], r.get("on"), r.get("kind"), r.get("shown")) for r in _audit(path) if r["action"] == "safety_car"]
    assert sc == [("race_control:Anna", True, "sc", ["chip"]), ("race_control:Ben", True, "vsc", ["chip"]),
                  ("race_control:Ben", False, None, None)], \
        f"each real change is audited with the person, a repeated press is not: {sc}"

def t_the_safety_car_survives_a_relay_restart_and_a_race_reset_but_not_a_new_event():
    svc, _clock, path, league = _ctl()
    svc.safety_car("race_control:Anna", True, ())
    again = dr.Service(path, pick=lambda: {"id": "good"}, trace_for=lambda _i: TRACE,
                       multi_lobby=lambda: False, league_path=league, wall=lambda: 1_800_000_000.0)
    assert again.safety_car_state()["by"] == "race_control:Anna", "a relay restart keeps the Safety Car out"
    again.reset("tailnet")
    assert again.safety_car_state() is not None, "a race reset does not end it"
    again.new_event("tailnet")
    assert again.safety_car_state() is None, "a new event starts without the Safety Car"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
