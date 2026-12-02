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

ROW_KEYS = {"pos", "class", "class_pos", "class_color", "brand", "brand_name", "number", "color",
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
    srv.race_svc.dashboard = lambda: calls.append(1) or json.loads(json.dumps(RACE_SNAP))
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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
