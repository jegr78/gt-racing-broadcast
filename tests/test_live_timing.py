#!/usr/bin/env python3
"""The on-air live timing table's data (#1416): src/scripts/live_timing.py and the
relay's /live-timing routes. Run: python3 tests/test_live_timing.py"""
import importlib.util, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import driver_race  # noqa: E402
import live_timing as lt  # noqa: E402

ROW_KEYS = {"pos", "entry", "class", "class_pos", "class_color", "brand", "brand_name", "number", "color",
            "text_color", "driver", "team", "laps", "gap_s", "interval_s", "lapped",
            "last_lap_ms", "best_lap_ms", "quali_ms", "pit_stops", "status", "finished"}


def _race_row(pos, entry, cls, class_pos, **kw):
    row = {"entry": entry, "number": str(pos), "driver": f"Driver {pos}", "team": f"Team {pos}",
           "color": "#112233", "text_color": "#ffffff", "brand": "bmw", "brand_name": "BMW",
           "laps": 7, "stint_laps": 3, "gap_s": 1.5 * (pos - 1), "interval_s": 1.5 if pos > 1 else None,
           "lapped": 0, "status": "running", "pit_stops": 1, "last_lap_ms": 119000 + pos,
           "fuel_l": 40.0, "finished": False, "x": 1.0, "z": 2.0,
           "class": cls, "class_pos": class_pos, "class_gap_s": 0.0, "class_interval_s": None,
           "class_lapped": 0, "class_color": "#ff0000" if cls == "GT3" else "#00ff00",
           "pos": pos, "compound": "RM", "best_lap_ms": 118000 + pos, "quali_ms": 118412 + pos - 1}
    row.update(kw)
    return row


# Shaped like driver_race.Service._viewer in race mode with two classes, waiting rows carry quali_ms.
RACE_SNAP = {"v": 1, "mode": "race", "stint": "Stint 2", "remaining": 1834, "remaining_running": False,
             "timer_shown": False, "track": "suzuka-full", "track_name": "Suzuka", "visible": True,
             "delay_s": 30, "show": {}, "state": "racing", "red_flag": False, "grid": False,
             "lap": {"leader": 7, "count": 20}, "lobby_lap": 7, "multi_lobby": False, "fastest": None,
             "classes": [{"name": "GT3", "color": "#ff0000", "lap": 7, "laps": 20, "lobby_lap": 7, "fastest": None},
                         {"name": "GT4", "color": "#00ff00", "lap": 6, "laps": 18, "lobby_lap": 6, "fastest": None}],
             "entries": [_race_row(1, "Team 1 #1", "GT3", 1), _race_row(2, "Team 2 #2", "GT4", 1),
                         _race_row(3, "Team 3 #3", "GT3", 2)]}

QUALI_SNAP = {"v": 1, "mode": "qualifying", "stint": "Q", "remaining": 600, "remaining_running": True,
              "timer_shown": False, "track": "suzuka-full", "track_name": "Suzuka", "visible": True,
              "delay_s": 30, "show": {}, "classes": [],
              "qualifying": [
                  {"entry": "Team 1 #1", "number": "1", "driver": "Driver 1", "team": "Team 1", "color": "#112233",
                   "text_color": "#ffffff", "brand": "bmw", "brand_name": "BMW", "pos": 1, "best_ms": 118412,
                   "gap_ms": None, "interval_ms": None, "last_lap_ms": 118412, "x": 1.0, "z": 2.0,
                   "lap_fresh": False, "compound": "RS"},
                  {"entry": "Team 2 #2", "number": "2", "driver": "Driver 2", "team": "Team 2", "color": "#112233",
                   "text_color": "#ffffff", "brand": "", "brand_name": "", "pos": 2, "best_ms": 118824,
                   "gap_ms": 412, "interval_ms": 412, "last_lap_ms": 119100, "x": 1.0, "z": 2.0,
                   "lap_fresh": True, "compound": "RS"}]}


def t_the_phase_follows_mode_and_race_state():
    assert lt.phase(None) is None
    assert lt.phase({"mode": "qualifying"}) == "qualifying"
    for state, want in (("waiting", "grid"), ("no_line", "grid"), ("racing", "race"),
                        ("final_lap", "race"), ("finishing", "race"), ("finished", "classification")):
        assert lt.phase({"mode": "race", "state": state, "grid": state in ("waiting", "no_line")}) == want, state
    for state in ("waiting", "no_line"):
        assert lt.phase({"mode": "race", "state": state, "grid": False}) == "race", \
            f"a counted race {state} without its grid reads live"


def t_the_race_phase_follows_the_counting_states():
    for state in driver_race.COUNTING:
        assert lt.phase({"mode": "race", "state": state}) == "race", f"{state} counts, so the table reads live"


def t_the_phase_labels_are_the_issue_wording():
    assert lt.PHASES == {"qualifying": "Qualifying", "grid": "Starting Grid", "race": "Live Timing",
                         "classification": "Provisional Classification"}, lt.PHASES


def t_the_view_carries_the_issue_columns_and_nothing_private():
    v = lt.view(RACE_SNAP)
    assert v["ready"] and v["label"] == "Live Timing" and v["track"] == "Suzuka", v
    assert set(v) == {"v", "ready", "phase", "label", "track", "stint", "lap", "remaining_s", "red_flag", "rows"}, v
    assert v["stint"] == "Stint 2" and v["red_flag"] is False and v["phase"] == "race", v
    row = v["rows"][0]
    assert set(row) == ROW_KEYS, row
    assert (row["class"], row["class_pos"], row["class_color"]) == ("GT3", 1, "#ff0000"), row
    assert (row["laps"], row["pit_stops"], row["best_lap_ms"], row["quali_ms"]) == (7, 1, 118001, None), \
        f"quali_ms belongs to the starting grid only: {row}"
    assert [r["pos"] for r in v["rows"]] == [1, 2, 3], "the overall order stays"


def t_a_single_class_race_leaves_out_the_class_fields():
    snap = dict(RACE_SNAP, classes=[], entries=[{k: val for k, val in r.items()
                                                  if k not in driver_race._CLASS_ROW + ("class_color",)}
                                                 for r in RACE_SNAP["entries"]])
    row = lt.view(snap)["rows"][0]
    assert set(row) == ROW_KEYS - {"class", "class_pos", "class_color"}, row


def t_finished_reads_provisional_classification():
    v = lt.view(dict(RACE_SNAP, state="finished"))
    assert v["label"] == "Provisional Classification" and v["lap"] == 7, f"the final lap stays in the header: {v}"


def t_the_race_header_shows_the_lap_and_the_running_timer():
    v = lt.view(dict(RACE_SNAP, lap={"leader": 7, "count": 20}, remaining=1834, remaining_running=True))
    assert (v["lap"], v["remaining_s"]) == (7, 1834), v
    assert lt.view(dict(RACE_SNAP, remaining=1834, remaining_running=False))["remaining_s"] is None
    assert lt.view(dict(RACE_SNAP, lap=None))["lap"] is None, "no lap before the standings have one"


def t_the_grid_phase_carries_the_qualifying_times():
    v = lt.view(dict(RACE_SNAP, state="waiting", grid=True, lap={"leader": 0, "count": 20}))
    assert v["label"] == "Starting Grid" and v["rows"][0]["quali_ms"] == 118412, v["rows"][0]
    assert v["lap"] == 0, f"the grid header carries the leader's lap as the snapshot has it: {v}"
    closed = dict(RACE_SNAP, state="waiting", grid=True, entries=[{k: val for k, val in r.items() if k != "quali_ms"}
                                                       for r in RACE_SNAP["entries"]])
    assert lt.view(closed)["rows"][0]["quali_ms"] is None, "a row without a grid time has none"


def t_a_knockout_grid_row_carries_its_stage():
    snap = dict(RACE_SNAP, state="waiting", grid=True,
                entries=[dict(r, quali_stage=2 - i) for i, r in enumerate(RACE_SNAP["entries"][:2])])
    assert [r["quali_stage"] for r in lt.view(snap)["rows"]] == [2, 1], lt.view(snap)["rows"]
    assert "quali_stage" not in lt.view(dict(snap, grid=False))["rows"][0], "the stage belongs to the grid only"


def t_the_grid_label_follows_the_services_grid_gate():
    import test_driver_race as tdr
    fresh, _clock, _path, _ctx = tdr._grid_service()
    fresh.tick()
    v = lt.view(fresh.dashboard())
    assert v["label"] == "Starting Grid" and v["rows"][0]["quali_ms"] == 118412, v
    for trace in (tdr.TRACE, None):
        _svc, _clock, path, _ctx = tdr._counted_grid()
        again, _clock, _path, _ctx = tdr._grid_service(path=path, trace=trace)
        again.tick()
        v = lt.view(again.dashboard())
        assert v["label"] == "Live Timing" and all(r["quali_ms"] is None for r in v["rows"]), \
            f"a counted race rebuilt by a relay restart (trace {trace is not None}) reads live: {v}"


def t_qualifying_rows_take_their_gaps_from_the_best_laps():
    v = lt.view(QUALI_SNAP)
    assert v["label"] == "Qualifying" and v["lap"] is None and v["remaining_s"] == 600, v
    row = v["rows"][1]
    assert set(row) == ROW_KEYS - {"class", "class_pos", "class_color"}, row
    assert (row["gap_s"], row["interval_s"], row["best_lap_ms"], row["laps"]) == (0.412, 0.412, 118824, None), row
    assert (row["pit_stops"], row["last_lap_ms"], row["quali_ms"]) == (None, 119100, None), row
    assert (row["lapped"], row["status"], row["finished"]) == (None, None, None), \
        f"qualifying has no race status: {row}"
    pole = v["rows"][0]
    assert (pole["gap_s"], pole["interval_s"]) == (None, None), pole


def t_qualifying_rows_carry_class_fields_with_classes():
    snap = dict(QUALI_SNAP, classes=[{"name": "GT3", "color": "#f00"}, {"name": "GT4", "color": "#0f0"}],
                qualifying=[dict(r, **{"class": "GT3", "class_pos": i + 1, "class_color": "#f00"})
                            for i, r in enumerate(QUALI_SNAP["qualifying"])])
    row = lt.view(snap)["rows"][1]
    assert set(row) == ROW_KEYS and (row["class"], row["class_pos"]) == ("GT3", 2), row


def t_under_a_red_flag_the_snapshot_masking_passes_through():
    held = _race_row(2, "Team 2 #2", "GT4", 1, gap_s=None, interval_s=None, last_lap_ms=None,
                     best_lap_ms=None, quali_ms=None, status="red_flag", lapped=0)
    done = _race_row(1, "Team 1 #1", "GT3", 1, finished=True)
    v = lt.view(dict(RACE_SNAP, red_flag=True, entries=[done, held]))
    assert v["red_flag"] is True, v
    row = v["rows"][1]
    assert (row["gap_s"], row["interval_s"], row["last_lap_ms"], row["best_lap_ms"]) == (None, None, None, None), row
    assert (row["laps"], row["pit_stops"], row["status"]) == (7, 1, "red_flag"), "laps and pit stops stay"
    first = v["rows"][0]
    assert first["best_lap_ms"] == 118001 and first["finished"] is True, "a classified car keeps its result"


def t_no_snapshot_is_not_ready():
    assert lt.view(None) == {"v": 1, "ready": False, "phase": None, "label": "", "rows": []}


def _result_page(title, kind, rows, **row):
    return {"title": title, "kind": kind, "class": "", "rows": [
        dict({"pos": i + 1, "entry": e, "number": str(i + 1), "driver": f"Driver {e}", "team": f"Team {e}", "color": "#112233",
              "text_color": "#fff", "brand": "bmw", "brand_name": "BMW", "best_ms": ms, "gap_ms": gap}, **row)
        for i, (e, ms, gap) in enumerate(rows)]}


RESULT_PAGES = [_result_page("Q1", "segment", [("A", 90000, 0), ("B", 90400, 400)]),
                _result_page("Qualifying result", "result", [("B", 89000, 0), ("A", 90000, None)])]


def t_the_shown_result_replaces_the_live_ranking():
    snap = dict(QUALI_SNAP, result_shown=False, result_pages=RESULT_PAGES)
    assert "result" not in lt.view(snap), "the snapshot's pages stay off the table until the Director shows them"
    v = lt.view(snap, result=True)
    assert [p["title"] for p in v["result"]["pages"]] == ["Q1", "Qualifying result"], v
    row = v["result"]["pages"][0]["rows"][1]
    assert row == {"pos": 2, "entry": "B", "number": "2", "driver": "Driver B", "team": "Team B", "color": "#112233",
                   "text_color": "#fff", "brand": "bmw", "brand_name": "BMW", "best_lap_ms": 90400, "gap_s": 0.4}, \
        f"a result row carries the driver and the entry the page falls back to: {row}"
    assert v["result"]["pages"][1]["rows"][1]["gap_s"] is None, v["result"]["pages"][1]
    assert v["phase"] == "qualifying" and len(v["rows"]) == 2, "the live rows stay beside the result"


def t_a_result_page_of_mixed_classes_carries_the_class():
    page = _result_page("Qualifying result", "result", [("A", 90000, 0), ("B", 95000, 5000)])
    page["rows"][0].update({"class": "GT3", "class_color": "#f00"})
    page["rows"][1].update({"class": "GT4", "class_color": "#0f0"})
    one = _result_page("GT3 · Q1", "segment", [("A", 90000, 0)], **{"class": "GT3", "class_color": "#f00"})
    v = lt.view(dict(QUALI_SNAP, result_pages=[one, page]), result=True)
    assert "class" not in v["result"]["pages"][0]["rows"][0], "a one-class page names its class in the title"
    assert [r["class"] for r in v["result"]["pages"][1]["rows"]] == ["GT3", "GT4"], v["result"]["pages"][1]


def t_the_result_needs_qualifying_and_pages():
    assert "result" not in lt.view(RACE_SNAP, result=True), "no result over a race"
    assert "result" not in lt.view(dict(QUALI_SNAP, result_pages=[]), result=True), "no pages: the live ranking"


def _feeds():
    spec = importlib.util.spec_from_file_location("feeds_lt", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def t_obs_page_paths_include_live_timing():
    assert "/live-timing" in _feeds().OBS_PAGE_PATHS, "event and relay start must refresh the table's source"


def t_live_timing_data_serves_the_delayed_view():
    import test_driver_routes as dr
    srv, port, _path, _hub = dr._serve()
    calls = []
    srv.race_svc.dashboard = lambda audience="tower": calls.append(1) or json.loads(json.dumps(RACE_SNAP))
    srv.race_svc.live = lambda: dict(RACE_SNAP, state="finished")
    try:
        st, body, h = dr._req(port, "/live-timing/data")
        got = json.loads(body)
        assert st == 200 and got == lt.view(RACE_SNAP) and calls, (st, got)
        assert got["ready"] and len(got["rows"]) == 3 and got["label"] == "Live Timing", got
        assert "no-store" in h.get("Cache-Control", ""), h
    finally:
        srv.shutdown()


def t_live_timing_data_without_a_race_service_is_not_ready():
    import test_console_gate as g
    import test_driver_routes as dr
    srv = g._serve()
    try:
        st, body, _h = dr._req(srv.server_address[1], "/live-timing/data")
        assert st == 200 and json.loads(body) == lt.view(None), (st, body)
    finally:
        srv.shutdown()


def t_the_live_timing_page_is_served_and_never_funnelled():
    import test_console_gate as g
    import test_driver_routes as dr
    page = os.path.join(ROOT, "src", "obs", "live-timing.html")
    srv = g._serve(live_timing_path=page)
    port = srv.server_address[1]
    try:
        st, text, h = dr._req(port, "/live-timing")
        assert st == 200 and h["Content-Type"].startswith("text/html") and "/drivers/override.css" in text, \
            (st, text[:80])
        for path in ("/console/live-timing", "/console/live-timing/data"):
            assert dr._req(port, path)[0] in (401, 403, 404), f"{path} is not funnelled"
            assert dr._req(port, f"{path}?t={g._tok('bob')}")[0] in (403, 404), f"{path} not even for the director"
    finally:
        srv.shutdown()
    srv = g._serve()
    try:
        assert dr._req(srv.server_address[1], "/live-timing")[0] == 404, "no page file, no page"
    finally:
        srv.shutdown()



# --- set_live_timing: the Director's on-air toggle (Task 3) -------------------------------------

def _gate():
    import test_console_gate as g
    return g


def _relay(solo=False, live="A"):
    import types
    return types.SimpleNamespace(solo=solo, live_feed=lambda: live)


def _set(fake, on, relay=None, **kw):
    return _gate().m.set_live_timing(relay or _relay(), fake, on, **kw)


def _fakes():
    import live_timing_fakes
    return live_timing_fakes


def t_on_from_splitscreen_enables_then_applies_the_stint_then_cuts():
    fake = _fakes().FakeObs()
    payload, status = _set(fake, True, who="director:ann")
    assert status == 200 and payload["switched"] and payload["scene"] == "Stint", payload
    assert payload["enabled"] is True and payload["changed"] is True, payload
    i_table = fake.calls.index(("enable", "Stint", "Live Timing", True))
    i_feed = next(i for i, c in enumerate(fake.calls) if c[0] in ("enable", "mute") and "Feed" in c[-2])
    assert i_table < i_feed < fake.calls.index(("scene", "Stint")), fake.calls
    assert fake.calls[-1] == ("scene", "Stint"), f"the cut comes last: {fake.calls}"
    assert ("mute", "Feed A", False) in fake.calls and ("enable", "Stint", "Feed A", True) in fake.calls, \
        f"the on-air feed is shown with its audio, as a STINT press: {fake.calls}"


def t_on_while_stint_is_program_does_not_cut():
    fake = _fakes().FakeObs(program="Stint")
    payload, status = _set(fake, True)
    assert status == 200 and payload["enabled"] and not payload["switched"], payload
    assert payload["scene"] == "Stint", payload
    assert fake.calls == [("read",), ("enable", "Stint", "Live Timing", True)], \
        f"with Stint on program only the table is switched: {fake.calls}"


def t_off_hides_the_item_and_leaves_the_scene():
    fake = _fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True})
    payload, status = _set(fake, False)
    assert status == 200 and payload["enabled"] is False and not payload["switched"], payload
    assert fake.calls == [("read",), ("enable", "Stint", "Live Timing", False)], fake.calls


def t_an_explicit_off_over_another_scene_only_hides():
    fake = _fakes().FakeObs(program="Interview", items={("Stint", "Live Timing"): True})
    payload, _ = _set(fake, False)
    assert payload["enabled"] is False and payload["scene"] == "Interview", payload
    assert not fake.calls_of("scene"), f"off never cuts: {fake.calls}"


def t_a_toggle_while_another_scene_is_program_cuts_to_the_table():
    fake = _fakes().FakeObs(program="Interview", items={("Stint", "Live Timing"): True})
    payload, _ = _set(fake, None)
    assert payload["enabled"] and payload["switched"] and fake.program == "Stint", payload


def t_a_toggle_while_the_table_is_on_air_hides_it():
    fake = _fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True})
    payload, _ = _set(fake, None)
    assert payload["enabled"] is False and payload["changed"] and not payload["switched"], payload
    assert fake.calls == [("read",), ("enable", "Stint", "Live Timing", False)], fake.calls


def t_a_toggle_over_a_hidden_table_on_stint_shows_it():
    fake = _fakes().FakeObs(program="Stint")
    payload, _ = _set(fake, None)
    assert payload["enabled"] is True and not payload["switched"], payload


def t_a_toggle_with_a_stale_from_changes_nothing():
    fake = _fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True})
    payload, status = _set(fake, None, expect=False)
    assert status == 200 and payload["changed"] is False and payload["enabled"] is True, payload
    assert fake.calls == [("read",)], fake.calls


def t_a_from_reads_on_air_only_with_the_table_scene_on_program():
    fake = _fakes().FakeObs(program="Interview", items={("Stint", "Live Timing"): True})
    payload, _ = _set(fake, None, expect=True)
    assert payload["changed"] is False and payload["scene"] == "Interview", payload
    assert payload["enabled"] is True and fake.calls == [("read",)], (payload, fake.calls)


def t_obs_unreachable_answers_503():
    fake = _fakes().FakeObs(up=False)
    payload, status = _set(fake, True)
    assert status == 503 and payload["ok"] is False and payload["error"], payload
    assert fake.calls == [("read",)], f"nothing switched without OBS: {fake.calls}"
    assert _gate().m.set_live_timing(_relay(), None, True)[1] == 503, "no obs module answers 503"


def t_a_collection_without_the_source_answers_409():
    fake = _fakes().FakeObs(items={})
    payload, status = _set(fake, True)
    assert status == 409 and "re-import" in payload["error"] and "Stint" in payload["error"], payload
    assert fake.calls == [("read",)], fake.calls


def t_solo_switches_to_program_with_the_program_macro_audio():
    fake = _fakes().FakeObs(program="Interview", items={("Program", "Live Timing"): False})
    payload, status = _set(fake, True, relay=_relay(solo=True, live=None))
    assert status == 200 and payload["switched"] and payload["scene"] == "Program", payload
    assert ("enable", "Program", "Live Timing", True) in fake.calls and ("scene", "Program") in fake.calls
    assert not any("Feed" in str(c) for c in fake.calls), fake.calls
    assert {c for c in fake.calls if c[0] == "mute"} == {
        ("mute", "Solo Capture Device", False), ("mute", "Commentary Mic Device", False),
        ("mute", "Discord Audio Capture", True)}, fake.calls


def t_the_solo_audio_follows_the_relays_input_names():
    m = _gate().m
    import obs_ws
    assert dict(m._solo_program_audio()) == {m.SOLO_PREVIEW_SOURCES["capture"]: False,
                                           obs_ws.COMMENTARY_MIC_INPUT: False,
                                           obs_ws.SPLIT_DISCORD_INPUT: True}, m._solo_program_audio()
    orig = m.SOLO_PREVIEW_SOURCES["capture"]
    m.SOLO_PREVIEW_SOURCES["capture"] = "Renamed Capture"
    try:
        fake = _fakes().FakeObs(program="Interview", items={("Program", "Live Timing"): False})
        _set(fake, True, relay=_relay(solo=True, live=None))
    finally:
        m.SOLO_PREVIEW_SOURCES["capture"] = orig
    assert ("mute", "Renamed Capture", False) in fake.calls, f"a renamed capture input is still unmuted: {fake.calls}"


def t_a_refused_cut_after_the_audio_switch_says_so():
    fake = _fakes().FakeObs()
    fake.set_current_program_scene = lambda scene, **_kw: (False, "cut refused")
    payload, _ = _set(fake, True)
    assert "program audio" in payload["note"] and "Splitscreen" in payload["note"], payload
    solo = _fakes().FakeObs(program="Interview", items={("Program", "Live Timing"): False})
    solo.set_current_program_scene = lambda scene, **_kw: (False, "cut refused")
    payload, _ = _set(solo, True, relay=_relay(solo=True, live=None))
    assert "program audio" in payload["note"] and "Interview" in payload["note"], payload


def t_a_failed_cut_still_reports_the_table_on():
    fake = _fakes().FakeObs()
    fake.set_current_program_scene = lambda scene, **_kw: (fake.calls.append(("scene", scene)), (False, "cut refused"))[1]
    payload, status = _set(fake, True)
    assert status == 200 and payload["enabled"] and payload["switched"] is False, payload
    assert "cut refused" in payload["note"] and payload["scene"] == "Splitscreen", payload


def t_the_lock_covers_the_read_and_the_switch_only():
    m = _gate().m
    fake = _fakes().FakeObs()
    seen = []
    read, enable, cut = fake.read_obs_state, fake.set_scene_item_enabled, fake.set_current_program_scene
    fake.read_obs_state = lambda *a, **k: (seen.append(("read", m._ITEM_SWITCH_LOCK.locked())), read(*a, **k))[1]
    fake.set_scene_item_enabled = lambda sc, src, on, **k: (
        seen.append((src, m._ITEM_SWITCH_LOCK.locked())), enable(sc, src, on, **k))[1]
    fake.set_current_program_scene = lambda sc, **k: (seen.append(("cut", m._ITEM_SWITCH_LOCK.locked())), cut(sc, **k))[1]
    _set(fake, True)
    assert seen[0] == ("read", True) and seen[1] == ("Live Timing", True), seen
    assert all(not held for what, held in seen[2:]), f"the stint state and the cut run outside the lock: {seen}"


def t_no_stream_call():
    fake = _fakes().FakeObs()
    for on in (True, None, False):
        _set(fake, on)
    assert fake.stream_calls == [], fake.stream_calls


def t_a_companion_press_clears_a_pending_automatic_edge():
    auto, _fake = make_auto()
    relay = auto._relay
    relay.live_timing_auto.pending = "finish"
    _set(_fakes().FakeObs(), True, relay=relay, who="companion")
    assert relay.live_timing_auto.pending is None, "a hand press wins over a pending automatic edge"
    relay.live_timing_auto.pending = "finish"
    _set(_fakes().FakeObs(), True, relay=relay, who="auto")
    assert relay.live_timing_auto.pending == "finish", "the automatic leaves its own edge to its caller"


def t_every_change_is_audited_with_the_person():
    race = _fakes().FakeRace()
    _set(_fakes().FakeObs(), True, who="director:ann", race_svc=race)
    assert race.logged[-1] == ("director:ann", "live_timing", {"on": True, "switched": True}), race.logged
    _set(_fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True}), None, expect=False,
         who="director:ann", race_svc=race)
    assert len(race.logged) == 1, f"a stale press changes nothing and logs nothing: {race.logged}"


def t_a_press_that_finds_the_table_on_air_changes_and_logs_nothing():
    race = _fakes().FakeRace()
    payload, status = _set(_fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True}), True,
                           who="companion", race_svc=race)
    assert status == 200 and payload["changed"] is False and payload["enabled"] is True, payload
    assert race.logged == [], f"only a change is audited: {race.logged}"


def t_live_timing_is_no_crew_graphic():
    import obs_ws
    assert obs_ws.LIVE_TIMING_SOURCE == "Live Timing"
    assert obs_ws.LIVE_TIMING_SOURCE not in obs_ws.GRAPHIC_SOURCES, "crew graphic takes must not reach the table"


# --- the routes ---------------------------------------------------------------------------------

def _route(fire, serve=None):
    g = _gate()
    srv = (serve or g._serve)()
    got = []
    orig = g.m.set_live_timing
    g.m.set_live_timing = lambda relay, obs, on, expect=None, who="tailnet", race_svc=None: (
        got.append({"on": on, "expect": expect, "who": who, "race_svc": race_svc}), ({"ok": True}, 200))[1]
    try:
        code, body = fire(srv.server_address[1])
        return code, body, got
    finally:
        g.m.set_live_timing = orig
        srv.shutdown()


def t_the_post_forms_reach_set_live_timing():
    g = _gate()
    for body, want in (({"on": True}, (True, None)), ({"on": False}, (False, None)),
                       ({"toggle": True, "from": False}, (None, False)), ({"toggle": True}, (None, None))):
        code, _b, got = _route(lambda p, body=body: g._post(p, "/obs/live-timing", body=body))
        assert code == 200 and [(c["on"], c["expect"], c["who"]) for c in got] == [(*want, "tailnet")], (body, got)


def t_a_post_without_a_real_bool_is_refused():
    g = _gate()
    for body in ({}, {"on": "false"}, {"on": 1}, {"toggle": "yes"}, {"toggle": True, "from": "on"}):
        code, _b, got = _route(lambda p, body=body: g._post(p, "/obs/live-timing", body=body))
        assert code == 400 and got == [], (body, code, got)


def t_the_get_verbs_serve_companion():
    g = _gate()
    for verb, on in (("on", True), ("off", False), ("toggle", None)):
        code, _b, got = _route(lambda p, verb=verb: g._get(p, f"/obs/live-timing/{verb}"))
        assert code == 200 and [(c["on"], c["expect"], c["who"]) for c in got] == [(on, None, "companion")], \
            (verb, got)
    code, _b, got = _route(lambda p: g._get(p, "/obs/live-timing/flip"))
    assert code == 400 and got == [], (code, got)


def t_without_driver_telemetry_a_press_only_takes_the_table_off():
    import test_driver_routes as dr

    def serve():
        srv, _port, _path, _hub = dr._serve()
        srv.relay.driver_telemetry = lambda: False
        return srv
    g = _gate()
    for fire, want in ((lambda p: g._post(p, "/obs/live-timing", body={"toggle": True, "from": True}), 200),
                       (lambda p: g._get(p, "/obs/live-timing/toggle"), 200),
                       (lambda p: g._get(p, "/obs/live-timing/off"), 200),
                       (lambda p: g._get(p, "/obs/live-timing/on"), 409),
                       (lambda p: g._post(p, "/obs/live-timing", body={"toggle": True, "from": False}), 409)):
        code, _b, got = _route(fire, serve=serve)
        assert code == want and [c["on"] for c in got] == ([False] if want == 200 else []), \
            f"a shown table comes off, nothing puts it on: {code} {got}"


def t_the_route_hands_over_the_race_service():
    import test_driver_routes as dr
    g = _gate()
    holder = {}

    def serve():
        srv, _port, _path, _hub = dr._serve()
        holder["race"] = srv.race_svc
        return srv
    code, _b, got = _route(lambda p: g._post(p, "/obs/live-timing", body={"on": True}), serve=serve)
    assert code == 200 and got[0]["race_svc"] is holder["race"], got


def t_only_the_director_reaches_it_under_console():
    g = _gate()
    for key in ("alice", "dave"):
        code, _b, got = _route(lambda p, key=key: g._post(p, "/console/obs/live-timing", g._tok(key),
                                                           body={"on": True}))
        assert code == 403 and got == [], f"{key} is no director: {code} {got}"
        code, _b, got = _route(lambda p, key=key: g._get(p, "/console/obs/live-timing/on", g._tok(key)))
        assert code == 403 and got == [], f"{key} is no director: {code} {got}"
    code, _b, got = _route(lambda p: g._post(p, "/console/obs/live-timing", g._tok("bob"), body={"on": True}))
    assert code == 200 and got[0]["who"] == "director:bob", got
    code, _b, got = _route(lambda p: g._get(p, "/console/obs/live-timing/toggle", g._tok("bob")))
    assert code == 200 and got[0]["who"] == "director:bob", f"a director press is audited by name: {got}"
    for h in ({"Sec-Fetch-Site": "cross-site"}, {"Referer": "https://foreign.example.test/x"}):
        code, _b, got = _route(lambda p, h=h: g._get(p, "/console/obs/live-timing/on", g._tok("bob"), headers=h))
        assert code == 403 and got == [], f"a cross-site GET never switches, even with a director token: {h}"



# --- set_quali_result: the Director's QUALI RESULT key (#1515) ------------------------------------

class _ResultRace:
    def __init__(self, shown=False, pages=True):
        self.shown, self.logged, self.pages = shown, [], pages

    def has_result_pages(self):
        return self.pages

    def quali_result_shown(self):
        return self.shown

    def set_quali_result(self, who, on):
        changed, self.shown = on != self.shown, on
        return changed

    def log(self, who, action, **fields):
        self.logged.append((who, action, fields))


def _qrelay(mode="qualifying"):
    import types
    return types.SimpleNamespace(solo=False, live_feed=lambda: "A", mode=mode)


def t_quali_result_on_shows_the_pages_and_puts_the_table_on_air():
    race, fake = _ResultRace(), _fakes().FakeObs()
    payload, status = _gate().m.set_quali_result(_qrelay(), fake, True, who="director:bob", race_svc=race)
    assert status == 200 and payload["shown"] is True and payload["changed"] is True, payload
    assert race.shown is True and ("enable", "Stint", "Live Timing", True) in fake.calls, fake.calls
    assert payload["live_timing"]["switched"] is True, "one press puts the result on air"


def t_quali_result_off_leaves_the_table_on_air():
    race, fake = _ResultRace(shown=True), _fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True})
    payload, status = _gate().m.set_quali_result(_qrelay(), fake, None, expect=True, who="director:bob",
                                                 race_svc=race)
    assert status == 200 and payload["shown"] is False and race.shown is False, payload
    assert fake.calls == [], f"off only goes back to the live ranking: {fake.calls}"


def t_quali_result_without_a_result_shows_nothing():
    race, fake = _ResultRace(pages=False), _fakes().FakeObs()
    payload, status = _gate().m.set_quali_result(_qrelay(), fake, True, race_svc=race)
    assert status == 409 and "no qualifying result" in payload.get("error", ""), payload
    assert race.shown is False and fake.calls == [], "a key without pages neither lights nor cuts"


def t_live_timing_off_also_ends_the_quali_result():
    race = _ResultRace(shown=True)
    fake = _fakes().FakeObs(program="Stint", items={("Stint", "Live Timing"): True})
    payload, status = _gate().m.set_live_timing(_qrelay(), fake, False, who="director:bob", race_svc=race)
    assert status == 200 and race.shown is False, \
        f"hiding the table ends the result, so the next QUALI RESULT press puts it on air again: {payload}"


def t_quali_result_with_a_stale_from_changes_nothing():
    race, fake = _ResultRace(shown=True), _fakes().FakeObs()
    payload, status = _gate().m.set_quali_result(_qrelay(), fake, None, expect=False, race_svc=race)
    assert status == 200 and payload == {"ok": True, "shown": True, "changed": False}, payload
    assert race.shown is True and fake.calls == [], fake.calls


def t_quali_result_needs_qualifying_mode():
    race = _ResultRace()
    payload, status = _gate().m.set_quali_result(_qrelay("race"), _fakes().FakeObs(), True, race_svc=race)
    assert status == 409 and race.shown is False, payload
    assert _gate().m.set_quali_result(_qrelay(), _fakes().FakeObs(), True, race_svc=None)[1] == 503


def t_quali_result_without_obs_still_shows_and_says_so():
    race = _ResultRace()
    payload, status = _gate().m.set_quali_result(_qrelay(), None, True, race_svc=race)
    assert status == 200 and race.shown is True and "not on air" in payload.get("note", ""), payload


def t_quali_result_passes_the_tables_note_on():
    race, fake = _ResultRace(), _fakes().FakeObs()
    fake.set_current_program_scene = lambda scene, **_kw: (False, "cut refused")
    payload, status = _gate().m.set_quali_result(_qrelay(), fake, True, race_svc=race)
    assert status == 200 and "cut refused" in payload.get("note", ""), \
        f"the panel toasts why the table did not reach the program: {payload}"


def _qroute(fire, serve=None):
    g = _gate()
    srv = (serve or g._serve)()
    got = []
    orig = g.m.set_quali_result
    g.m.set_quali_result = lambda relay, obs, on, expect=None, who="tailnet", race_svc=None: (
        got.append({"on": on, "expect": expect, "who": who}), ({"ok": True}, 200))[1]
    try:
        code, body = fire(srv.server_address[1])
        return code, body, got
    finally:
        g.m.set_quali_result = orig
        srv.shutdown()


def t_the_quali_result_post_forms():
    g = _gate()
    for body, want in (({"on": True}, (True, None)), ({"on": False}, (False, None)),
                       ({"toggle": True, "from": True}, (None, True))):
        code, _b, got = _qroute(lambda p, body=body: g._post(p, "/obs/quali-result", body=body))
        assert code == 200 and [(c["on"], c["expect"], c["who"]) for c in got] == [(*want, "tailnet")], (body, got)
    for body in ({}, {"on": "yes"}, {"toggle": True, "from": 1}):
        code, _b, got = _qroute(lambda p, body=body: g._post(p, "/obs/quali-result", body=body))
        assert code == 400 and got == [], (body, code, got)


def t_only_the_director_shows_the_quali_result():
    g = _gate()
    for key in ("alice", "dave"):
        code, _b, got = _qroute(lambda p, key=key: g._post(p, "/console/obs/quali-result", g._tok(key),
                                                            body={"on": True}))
        assert code == 403 and got == [], f"{key} is no director: {code} {got}"
    code, _b, got = _qroute(lambda p: g._post(p, "/console/obs/quali-result", g._tok("bob"), body={"on": True}))
    assert code == 200 and got[0]["who"] == "director:bob", f"a director press is audited by name: {got}"


def t_the_table_data_and_the_status_follow_the_result_switch():
    import test_driver_routes as dr
    srv, port, _path, _hub = dr._serve()
    snap = dict(QUALI_SNAP, result_shown=False, result_pages=[
        {"title": "Qualifying result", "kind": "result", "class": "", "rows": []}])
    srv.race_svc.dashboard = lambda audience="tower": json.loads(json.dumps(snap))
    try:
        assert "result" not in json.loads(dr._req(port, "/live-timing/data")[1])
        assert json.loads(dr._req(port, "/status")[1])["quali_result"] is False
        srv.race_svc.set_quali_result("director:bob", True)
        got = json.loads(dr._req(port, "/live-timing/data")[1])
        assert [p["title"] for p in (got.get("result") or {}).get("pages", [])] == ["Qualifying result"], \
            f"the table follows the switch at once, the pages come from the delayed snapshot: {got}"
        assert json.loads(dr._req(port, "/status")[1])["quali_result"] is True, "the panel lights its key from it"
    finally:
        srv.shutdown()


class _SetupCtl:
    def __init__(self):
        self.set_field_calls = []

    def set_field(self, key, value, now=None):
        self.set_field_calls.append((key, value))
        return {"ok": True}


def t_the_race_control_message_is_never_touched():
    g = _gate()
    ctl, fake = _SetupCtl(), _fakes().FakeObs()
    srv = g._serve(setup_ctl=ctl)
    orig_obs, g.m._obs_ws = g.m._obs_ws, fake
    orig_live = g.m.Relay.live_feed
    g.m.Relay.live_feed = lambda self: "A"
    try:
        port = srv.server_address[1]
        code, body = g._post(port, "/obs/live-timing", body={"toggle": True, "from": False})
        assert code == 200 and json.loads(body)["switched"], body
        code, body = g._get(port, "/obs/live-timing/off")
        assert code == 200 and json.loads(body)["enabled"] is False, body
    finally:
        g.m._obs_ws = orig_obs
        g.m.Relay.live_feed = orig_live
        srv.shutdown()
    assert ctl.set_field_calls == [], ctl.set_field_calls
    assert fake.stream_calls == [] and fake.program == "Stint", (fake.stream_calls, fake.program)


# --- the race-end automatic (Task 4) -------------------------------------------------------------

def t_the_first_observation_after_a_restart_only_seeds():
    e = lt.Edges()
    assert e.observe("finished") is None and e.observe("finished") is None, "a restart never fires an edge"


def t_the_first_observation_after_no_state_only_seeds():
    e = lt.Edges()
    e.observe("waiting")
    assert e.observe(None) is None and e.observe("racing") is None, "no snapshot in between seeds again"


def t_edges_fire_on_finish_and_on_a_new_start():
    e = lt.Edges()
    e.observe("waiting")
    assert [e.observe(s) for s in ("racing", "final_lap", "finishing", "finished")] == \
        ["start", None, None, "finish"]


def t_a_second_race_fires_both_edges_again():
    e = lt.Edges()
    [e.observe(s) for s in ("waiting", "racing", "finished")]
    assert [e.observe(s) for s in ("waiting", "racing", "finished")] == [None, "start", "finish"]


def t_the_finish_acts_only_over_the_race_scenes():
    for scene, solo, want in (("Stint", False, True), ("Splitscreen", False, True),
                              ("Interview", False, False), ("Standby", False, False),
                              ("Program", False, False), ("Program", True, True),
                              ("Stint", True, False), ("Splitscreen", True, False), (None, False, False)):
        assert lt.finish_action(scene, solo) is want, (scene, solo)


class _AutoRace:
    """A driver race whose delayed dashboard reads each state in turn, then keeps the last;
    a waiting state has its grid open, as a new race's does."""

    def __init__(self, states, newest=None):
        self.states, self._newest, self.logged = list(states), list(newest or [None]), []
        self.live = None

    def race_state(self):
        return self.live

    def dashboard(self, audience="tower"):
        s = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {"state": s, "grid": s in driver_race.GRID_STATES}

    def newest(self):
        return {"state": self._newest.pop(0) if len(self._newest) > 1 else self._newest[0]}

    def log(self, who, action, **fields):
        self.logged.append((who, action, fields))


def make_auto(program="Splitscreen", states=("waiting",), items=None, solo=False, newest=None):
    fake = _fakes().FakeObs(program=program, items=items)
    relay = _relay(solo=solo, live=None if solo else "A")
    auto = _gate().m.LiveTimingAuto(relay, _AutoRace(states, newest), fake)
    relay.live_timing_auto = auto
    auto.run_ticks = lambda n: [auto.tick() for _ in range(n)]
    return auto, fake


def t_finish_over_a_deliberate_scene_changes_nothing():
    for scene in ("Interview", "Standby", "Outro", "Intermission", "Intro"):
        auto, fake = make_auto(program=scene, states=["racing", "finished", "finished"])
        auto.run_ticks(2)
        fake.program = "Stint"
        auto.run_ticks(5)
        assert fake.calls_of("enable") == [] and fake.calls_of("scene") == [], \
            f"finish over {scene} decides once and changes nothing: {fake.calls}"
        assert auto.pending is None, auto.pending


def t_finish_from_splitscreen_cuts_to_stint_with_the_table_on():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"])
    auto.run_ticks(2)
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing"), fake.calls
    assert auto.pending is None and fake.stream_calls == [], (auto.pending, fake.stream_calls)
    assert auto._race.logged[-1][:2] == ("auto", "live_timing"), auto._race.logged


def t_finish_over_stint_shows_the_table():
    auto, fake = make_auto(program="Stint", states=["racing", "finished"])
    auto.run_ticks(2)
    assert fake.enabled("Stint", "Live Timing") and fake.calls_of("scene") == [], fake.calls


def t_the_solo_finish_acts_only_while_program_is_on_program():
    items = {("Program", "Live Timing"): False}
    auto, fake = make_auto(program="Program", states=["racing", "finished"], items=items, solo=True)
    auto.run_ticks(2)
    assert fake.enabled("Program", "Live Timing"), fake.calls
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"], items=dict(items), solo=True)
    auto.run_ticks(3)
    assert fake.calls_of("enable") == [] and fake.calls_of("scene") == [], fake.calls


def t_a_director_off_after_the_automatic_stays_off():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"])
    auto.run_ticks(2)
    assert fake.enabled("Stint", "Live Timing"), fake.calls
    _gate().m.set_live_timing(auto._relay, fake, False, who="director:ann")
    auto.run_ticks(10)
    assert not fake.enabled("Stint", "Live Timing"), "the automatic never undoes the Director's off"


def t_a_director_press_drops_a_pending_finish():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"])
    fake.up = False
    auto.run_ticks(2)
    assert auto.pending == "finish", auto.pending
    fake.up = True
    _gate().m.set_live_timing(auto._relay, fake, False, who="director:ann")
    auto.run_ticks(3)
    assert not fake.enabled("Stint", "Live Timing") and fake.program == "Splitscreen", fake.calls


def t_an_unreachable_obs_keeps_the_edge_pending_while_the_state_holds():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    fake.up = False
    auto.run_ticks(2)
    assert auto.pending == "finish" and not fake.enabled("Stint", "Live Timing"), auto.pending
    fake.up = True
    auto.run_ticks(1)
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing"), fake.calls
    auto, fake = make_auto(program="Splitscreen", states=["racing"] + ["finished"] * 20 + ["waiting"])
    fake.up = False
    auto.run_ticks(21)
    assert auto.pending == "finish", "no retry time limit while finished holds"
    auto.run_ticks(1)
    fake.up = True
    auto.run_ticks(3)
    assert auto.pending is None and fake.calls_of("enable") == [] and fake.program == "Splitscreen", fake.calls


def t_a_press_during_the_automatics_scene_read_wins():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    auto.run_ticks(1)
    real = fake.read_obs_state

    def read(*a, **kw):
        auto.pending = None
        return real(*a, **kw)
    fake.read_obs_state = read
    auto.run_ticks(2)
    assert fake.calls_of("enable") == [] and fake.calls_of("scene") == [], \
        f"a press that dropped the edge mid-tick is not undone: {fake.calls}"


def t_a_director_press_during_the_automatics_switch_read_is_not_overruled():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    auto.run_ticks(1)
    real = fake.read_obs_state

    def read(items, *a, **kw):
        if items:                  # the read set_live_timing makes before it switches
            auto.human_press()
        return real(items, *a, **kw)
    fake.read_obs_state = read
    auto.run_ticks(2)
    assert fake.calls_of("enable") == [] and fake.calls_of("scene") == [], \
        f"a press between the automatic's check and its switch wins: {fake.calls}"
    assert auto._race.logged == [], f"a superseded automatic logs nothing: {auto._race.logged}"


def t_a_director_press_during_the_automatics_switch_skips_its_cut():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    auto.run_ticks(1)
    real = fake.set_scene_item_enabled

    def enable(*a, **kw):
        auto.human_press()
        return real(*a, **kw)
    fake.set_scene_item_enabled = enable
    auto.run_ticks(2)
    assert fake.calls_of("scene") == [] and fake.program == "Splitscreen", \
        f"a press after the switch leaves the program to the Director: {fake.calls}"
    assert auto.pending is None and not auto._cut_only, (auto.pending, auto._cut_only)


def t_a_refused_switch_keeps_the_edge_for_the_next_tick():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    real = fake.set_scene_item_enabled
    fake.set_scene_item_enabled = lambda *a, **kw: (False, "busy")
    auto.run_ticks(2)
    assert auto.pending == "finish" and fake.program == "Splitscreen", (auto.pending, fake.calls)
    fake.set_scene_item_enabled = real
    auto.run_ticks(1)
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing"), "a 503 from the switch retries"


def t_a_collection_without_the_source_drops_the_finish():
    auto, fake = make_auto(program="Stint", states=["racing", "finished"], items={})
    auto.run_ticks(4)
    assert auto.pending is None and fake.calls_of("enable") == [], (auto.pending, fake.calls)


def t_a_new_race_counting_takes_the_table_off():
    auto, fake = make_auto(program="Stint", states=["finished", "waiting", "racing"],
                           items={("Stint", "Live Timing"): True})
    auto.run_ticks(3)
    assert not fake.enabled("Stint", "Live Timing") and fake.calls_of("scene") == [], fake.calls
    assert fake.program == "Stint" and auto.pending is None, (fake.program, auto.pending)
    assert auto._race.logged == [("auto", "live_timing", {"on": False, "switched": False})], auto._race.logged


def t_a_new_race_over_a_hidden_table_changes_nothing():
    auto, fake = make_auto(program="Stint", states=["finished", "waiting", "racing", "racing"])
    auto.run_ticks(4)
    assert fake.calls_of("enable") == [] and auto.pending is None, (fake.calls, auto.pending)


def t_a_start_waits_for_obs_while_the_race_counts():
    auto, fake = make_auto(program="Interview", states=["waiting", "racing", "racing", "racing"],
                           items={("Stint", "Live Timing"): True})
    fake.up = False
    auto.run_ticks(3)
    assert auto.pending == "start", auto.pending
    fake.up = True
    auto.run_ticks(1)
    assert not fake.enabled("Stint", "Live Timing") and fake.program == "Interview", fake.calls


def t_a_relay_restart_mid_race_keeps_the_table_and_finishes_once():
    auto, fake = make_auto(program="Stint", states=["racing", "racing", "finished", "finished", "finished"],
                           items={("Stint", "Live Timing"): True})
    auto.run_ticks(2)
    assert fake.calls == [], f"the first observation only seeds: {fake.calls}"
    auto.run_ticks(3)
    assert fake.calls_of("enable") == [("enable", "Stint", "Live Timing", True)], \
        f"the finish fires once and never hides the table: {fake.calls}"
    assert fake.calls_of("scene") == [] and auto.pending is None, (fake.calls, auto.pending)


class _Warnings:
    def __init__(self):
        import logging
        self.records, self._h = [], logging.Handler(logging.WARNING)
        self._h.emit = self.records.append

    def __enter__(self):
        _gate().m.LOG.addHandler(self._h)
        return self

    def __exit__(self, *_exc):
        _gate().m.LOG.removeHandler(self._h)

    def about(self, text):
        return [r for r in self.records if text in r.getMessage()]


def t_a_press_during_an_obs_outage_drops_a_pending_finish():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"])
    fake.up = False
    auto.run_ticks(2)
    assert auto.pending == "finish", auto.pending
    payload, status = _gate().m.set_live_timing(auto._relay, fake, False, who="director:ann")
    assert status == 503 and auto.pending is None, (status, payload, auto.pending)
    fake.up = True
    auto.run_ticks(3)
    assert fake.calls_of("enable") == [] and fake.program == "Splitscreen", "the press during the outage wins"


def t_a_failing_switch_warns_once_per_edge():
    auto, fake = make_auto(program="Splitscreen", states=["racing"] + ["finished"] * 6 + ["waiting", "racing", "finished"])
    fake.up = False
    with _Warnings() as w:
        auto.run_ticks(7)
        assert len(w.about("live timing automatic")) == 1, [r.getMessage() for r in w.records]
        fake.set_scene_item_enabled = lambda *a, **kw: (False, "busy")
        fake.up = True
        auto.run_ticks(3)
        assert auto.pending == "finish", auto.pending
        assert len(w.about("live timing automatic")) == 2, [r.getMessage() for r in w.records]


def t_a_refused_cut_keeps_the_finish_until_the_table_is_on_air():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished", "finished"])
    real = fake.set_current_program_scene
    fake.set_current_program_scene = lambda *a, **kw: (fake.calls.append(("scene", a[0])), (False, "busy"))[1]
    auto.run_ticks(2)
    assert fake.enabled("Stint", "Live Timing") and fake.program == "Splitscreen", fake.calls
    assert auto.pending == "finish", "an enabled table off air is no finished edge"
    fake.set_current_program_scene = real
    auto.run_ticks(1)
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing") and auto.pending is None, \
        (fake.calls, auto.pending)


def t_a_refused_cut_retries_only_the_cut():
    auto, fake = make_auto(program="Splitscreen", states=["racing"] + ["finished"] * 5)
    real = fake.set_current_program_scene
    fake.set_current_program_scene = lambda *a, **kw: (fake.calls.append(("scene", a[0])), (False, "busy"))[1]
    auto.run_ticks(4)
    fake.set_current_program_scene = real
    auto.run_ticks(1)
    setup = [c for c in fake.calls if c[0] in ("enable", "mute")]
    assert setup and len(setup) == len(set(setup)), f"the stint state and the table are set once per edge: {fake.calls}"
    assert fake.calls_of("scene") == [("scene", "Stint")] * 4, fake.calls
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing") and auto.pending is None, fake.calls
    assert auto._race.logged[-1] == ("auto", "live_timing", {"on": True, "switched": True}), auto._race.logged


def t_a_later_finish_after_a_dropped_cut_sets_the_table_again():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "waiting", "racing", "finished"])
    real = fake.set_current_program_scene
    fake.set_current_program_scene = lambda *a, **kw: (fake.calls.append(("scene", a[0])), (False, "busy"))[1]
    auto.run_ticks(2)
    fake.set_current_program_scene = real
    fake.items[("Stint", "Live Timing")] = False
    auto.run_ticks(3)
    assert fake.enabled("Stint", "Live Timing") and fake.program == "Stint", \
        f"a new finish edge sets the table, not only the cut: {fake.calls}"


def t_a_press_after_a_refused_cut_drops_the_cut_retry():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished", "finished"])
    real = fake.set_current_program_scene
    fake.set_current_program_scene = lambda *a, **kw: (fake.calls.append(("scene", a[0])), (False, "busy"))[1]
    auto.run_ticks(2)
    fake.set_current_program_scene = real
    _gate().m.set_live_timing(auto._relay, fake, False, who="director:ann")
    auto.run_ticks(2)
    assert fake.program == "Splitscreen" and not fake.enabled("Stint", "Live Timing"), fake.calls


def t_a_press_during_the_cut_retrys_read_wins():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished", "finished"])
    real_cut, real_read = fake.set_current_program_scene, fake.read_obs_state
    fake.set_current_program_scene = lambda *a, **kw: (fake.calls.append(("scene", a[0])), (False, "busy"))[1]
    auto.run_ticks(2)
    fake.set_current_program_scene = real_cut

    def read(*a, **kw):
        auto.pending = None
        return real_read(*a, **kw)
    fake.read_obs_state = read
    auto.run_ticks(1)
    assert fake.program == "Splitscreen", f"a press that dropped the edge mid-tick is not undone: {fake.calls}"


def t_a_finish_under_a_red_flag_goes_over_the_standby_cover():
    auto, fake = make_auto(program="Stint", states=["racing", "finished"],
                           items={("Stint", "Live Timing"): False, ("Stint", "Standby Cover"): True})
    auto.run_ticks(2)
    assert fake.enabled("Stint", "Live Timing"), f"a called race shows the table over the cover: {fake.calls}"
    assert fake.enabled("Stint", "Standby Cover") and fake.program == "Stint", fake.calls


def t_a_press_at_the_live_finish_consumes_the_delayed_edge():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "racing", "finished", "finished"])
    auto.run_ticks(1)
    auto._race.live = "finished"
    m = _gate().m
    m.set_live_timing(auto._relay, fake, True, who="director:ann")
    m.set_live_timing(auto._relay, fake, False, who="director:ann")
    auto.run_ticks(4)
    assert not fake.enabled("Stint", "Live Timing"), "the delayed finish never undoes the Director's off"
    auto, fake = make_auto(program="Splitscreen", states=["racing", "racing", "finished"])
    auto.run_ticks(1)
    auto._race.live = "racing"
    m.set_live_timing(auto._relay, fake, True, who="director:ann")
    m.set_live_timing(auto._relay, fake, False, who="director:ann")
    fake.program = "Splitscreen"
    auto.run_ticks(2)
    assert fake.enabled("Stint", "Live Timing") and fake.program == "Stint", \
        "a press before the live finish leaves the finish to the automatic"


def t_the_automatic_loop_survives_a_failing_tick():
    import logging, threading
    m = _gate().m

    class Relay:
        _warn_tick_error, _tick_ok = m.Relay._warn_tick_error, m.Relay._tick_ok

    class Auto:
        n = 0

        def tick(self):
            self.n += 1
            if self.n <= 3:
                raise RuntimeError("obs gone")
            if self.n >= 6:
                stop.set()

    stop, auto, infos = threading.Event(), Auto(), []
    h = logging.Handler(logging.INFO)
    h.emit = infos.append
    m.LOG.addHandler(h)
    level = m.LOG.level
    m.LOG.setLevel(logging.INFO)
    try:
        with _Warnings() as w:
            worker = threading.Thread(target=m.live_timing_auto_loop, args=(Relay(), auto, stop, 0.001), daemon=True)
            worker.start()
            worker.join(5)
    finally:
        m.LOG.removeHandler(h)
        m.LOG.setLevel(level)
    assert auto.n >= 6, "the loop keeps ticking after an error"
    assert len(w.about("obs gone")) == 1, "one warning per distinct error"
    assert any("live timing automatic tick recovered" in r.getMessage() for r in infos), \
        [r.getMessage() for r in infos]


def t_a_relay_restart_mid_race_reseeds_on_the_fresh_waiting_race():
    auto, fake = make_auto(program="Stint", states=["racing"], items={("Stint", "Live Timing"): True})
    auto._race.dashboard = iter([{"state": "no_line", "grid": False}, {"state": "waiting", "grid": False},
                                 {"state": "racing", "grid": False}, {"state": "racing", "grid": False}]).__next__
    auto.run_ticks(4)
    assert fake.calls == [] and fake.enabled("Stint", "Live Timing"), \
        f"a counted race waiting after a restart is no new race start: {fake.calls}"


def t_a_new_race_reads_waiting_with_its_grid_open():
    auto, fake = make_auto(program="Stint", states=["racing"], items={("Stint", "Live Timing"): True})
    auto._race.dashboard = iter([{"state": "finished", "grid": False}, {"state": "waiting", "grid": True},
                                 {"state": "racing", "grid": False}]).__next__
    auto.run_ticks(3)
    assert not fake.enabled("Stint", "Live Timing"), fake.calls


def t_the_automatic_reads_the_delayed_state():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "racing", "racing"],
                           newest=["racing", "finished", "finished"])
    auto.run_ticks(3)
    assert fake.calls == [] and auto.pending is None, "the table follows what viewers see"


def t_the_relay_starts_the_automatic_with_the_race_service():
    with open(os.path.join(ROOT, "src", "relay", "racecast-feeds.py"), encoding="utf-8") as fh:
        src = fh.read()
    i = src.index("relay.live_timing_auto = LiveTimingAuto(")
    assert src.index("race_svc.open_recording()") < i, "only the relay that owns the control port acts"
    assert _gate().m.LIVE_TIMING_POLL_S == 1.0


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
