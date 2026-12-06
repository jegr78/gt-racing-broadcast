#!/usr/bin/env python3
"""The simulated Sheet and its Apps Script webhook (#1230). Run: python3 tests/test_sheet_sim.py"""
import csv
import http.client
import importlib.util
import io
import json
import os
import queue
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools", "event-sim", "fakes"))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import sheet_sim  # noqa: E402
import simulation  # noqa: E402
import stream_target  # noqa: E402

for _key in [k for k in os.environ if k.startswith("RACECAST_")]:
    del os.environ[_key]
os.environ["RACECAST_SIMULATION"] = "1"
simulation.install_network_guard()

_spec = importlib.util.spec_from_file_location(
    "relay_feeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)
_gg_spec = importlib.util.spec_from_file_location(
    "get_graphics", os.path.join(ROOT, "src", "relay", "get-graphics.py"))
gg = importlib.util.module_from_spec(_gg_spec)
_gg_spec.loader.exec_module(gg)

SCHEDULE = [["URL", "Streamer", "Stint"],
            ["sim://comms1", "Comms 1", "Stint 1"],
            ["", "Comms 2", "Stint 2"],
            ["", "Comms 3", "Stint 3"]]
SETUP = [["Stint", "Streamer", "Session", "Race Control", "Flag", "Team 1", "Team 2", "Team 3"],
         ["Stint 1", "Comms 1", "Race", "", "", "Team A #1", "Team B #2", ""]]
CONFIG = [["Teams", "Stints", "Streamers", "Session", "Race Control", "Flag"],
          ["Team A #1", "Stint 1", "Comms 1", "Race", "GREEN", "Green Flag"],
          ["Team B #2", "Stint 2", "Comms 2", "", "", ""]]
CREW = [["Name", "Commentator", "Director", "Producer", "Race Control", "Discord"],
        ["Sim Director", "FALSE", "TRUE", "FALSE", "FALSE", "sim_director"]]


class Clock:
    def __init__(self, now=1795000000.0):
        self.now = now

    def __call__(self):
        return self.now


def _sim(**kw):
    tabs = {"Schedule": SCHEDULE, "Qualifying": [["URL", "Streamer", "Stint"]],
            "Setup": SETUP, "Configuration": CONFIG, "Crew": CREW,
            "POV": [["URL", "Name"], ["", ""]]}
    tabs.update(kw.pop("tabs", {}))
    return sheet_sim.SheetSim(tabs=tabs, **kw).start()


def _banner(proc, timeout=30):
    """The CLI's first stdout line, or an AssertionError once `timeout` passes."""
    lines = queue.Queue()
    threading.Thread(target=lambda: lines.put(proc.stdout.readline()), daemon=True).start()
    try:
        return lines.get(timeout=timeout).decode("utf-8", "replace")
    except queue.Empty:
        raise AssertionError("the CLI printed no banner") from None


def _stop_cli(proc, ready):
    proc.terminate()
    proc.wait(timeout=10)
    proc.stdout.close()
    if os.name != "nt":   # TerminateProcess leaves no chance to clean up
        assert not os.path.exists(ready), "the CLI removes its ready-file on exit"


def _csv_url(sim, tab, headers=False):
    url = simulation.sheet_csv_url("ignored-id", tab, sim.env(), headers=headers)
    assert url.startswith(sim.url), url
    return url


def _get(url):
    with urllib.request.urlopen(url, timeout=5) as resp:
        return resp.status, resp.headers.get("Content-Type", ""), resp.read().decode("utf-8")


def _rows(sim, tab):
    return list(csv.reader(io.StringIO(_get(_csv_url(sim, tab))[2])))


def _post(sim, payload, url=None):
    return json.loads(m.post_webhook(url or sim.push_url, payload, timeout=5))


def _status(url, data=None, headers=None, method=None):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def t_env_is_a_valid_simulation_endpoint():
    with _sim() as sim:
        env = sim.env()
        assert env[simulation.FLAG] == "1", "a caller cannot forget simulation mode and reach Google"
        assert set(env) == {simulation.FLAG, simulation.SHEET_URL, simulation.SHEET_PUSH_URL}
        assert simulation.endpoint(simulation.SHEET_URL, env) == sim.url
        assert simulation.endpoint(simulation.SHEET_PUSH_URL, env) == sim.push_url
        assert not [p for p in simulation.problems(env) if "SHEET" in p], simulation.problems(env)
        assert "key=" in sim.push_url, "the push URL carries its key like the real one"


def t_gviz_serves_every_cell_quoted_and_rectangular():
    with _sim() as sim:
        status, ctype, body = _get(_csv_url(sim, "Schedule"))
        assert status == 200 and ctype.startswith("text/csv"), (status, ctype)
        assert body.splitlines()[0] == '"URL","Streamer","Stint"', body
        assert body.splitlines()[2] == '"","Comms 2","Stint 2"', body
        assert _get(_csv_url(sim, "Schedule", headers=True))[2] == body, "headers=1 reads the same rows"
        sim.set_tab("Ragged", [["a"], ["b", "c", ""], [], ["", ""]])
        assert _rows(sim, "Ragged") == [["a", ""], ["b", "c"]], "trailing blanks are trimmed, rows padded"


def t_gviz_reads_a_tab_with_a_space_and_an_unknown_tab_as_empty():
    with _sim(tabs={"Event Notes": [["Note"], ["Bring snacks"]]}) as sim:
        assert _rows(sim, "Event Notes") == [["Note"], ["Bring snacks"]]
        status, _, body = _get(_csv_url(sim, "Quali Times"))
        assert (status, body) == (200, ""), "an unseeded tab is empty, like the merged relay stand-in"


def t_gviz_needs_the_csv_export_query():
    with _sim() as sim:
        status, _ = _status(sim.url + "/gviz/tq?sheet=Schedule")
        assert status == 400, status
        status, _ = _status(sim.http_url + "/spreadsheets/d/other/gviz/tq?tqx=out:csv&sheet=Schedule")
        assert status == 404, "another sheet id is not this sheet"


def t_schedule_write_confirms_and_a_later_read_sees_it():
    with _sim() as sim:
        body = m.post_webhook(sim.push_url, {"action": "schedule", "row": 3, "url": "sim://comms2",
                                             "name": "Comms 2"}, timeout=5)
        assert json.loads(body) == {"ok": True, "action": "schedule", "v": 9}, body
        assert m.check_webhook_response(body, "schedule") == (True, None)
        parsed = m.ScheduleSource._parse_rows(_get(_csv_url(sim, "Schedule"))[2])
        assert ("sim://comms2", "Comms 2", "Stint 2", 3) in parsed, parsed
        assert sim.records("Schedule")[1]["URL"] == "sim://comms2", "records()[i] is physical row i+2"


def t_schedule_write_targets_qualifying_appends_and_rejects_out_of_range():
    with _sim() as sim:
        _post(sim, {"action": "schedule", "row": 2, "tab": "Qualifying", "url": "sim://quali",
                    "stint": "Qualifying"})
        assert sim.tab("Qualifying")[1] == ["sim://quali", "", "Qualifying"]
        assert sim.tab("Schedule") == SCHEDULE, "a qualifying write never touches the Schedule"
        _post(sim, {"action": "schedule", "row": 5, "url": "sim://comms4"})
        assert sim.tab("Schedule")[4][0] == "sim://comms4", "row last+1 appends"
        answer = _post(sim, {"action": "schedule", "row": 9, "url": "sim://x"})
        assert answer == {"error": "row out of range: 9"}, answer
        assert _post(sim, {"action": "schedule", "row": "0"}) == {"error": "row out of range: 0"}
        ok, err = m.check_webhook_response(json.dumps(answer).encode(), "schedule")
        assert not ok and "row out of range" in err, err


def t_schedule_writes_the_laps_cell_by_its_header_and_refuses_without_one():
    with _sim(tabs={"Schedule": [["URL", "Streamer", "Stint", "Laps"], ["", "Comms 1", "Stint 1", "14"]]}) as sim:
        _post(sim, {"action": "schedule", "row": 2, "laps": "12"})
        assert sim.tab("Schedule")[1] == ["", "Comms 1", "Stint 1", "12"], sim.tab("Schedule")
        _post(sim, {"action": "schedule", "row": 2, "laps": ""})
        assert sim.tab("Schedule")[1][3] == "", "an empty count clears the cell"
    with _sim() as sim:
        answer = _post(sim, {"action": "schedule", "row": 2, "laps": "12"})
        assert answer == {"error": "no Laps column in the Schedule tab"}, answer
        assert sim.tab("Schedule") == SCHEDULE, "a refused write changes nothing"


def t_schedule_writes_a_class_laps_cell_by_its_header_and_refuses_without_one():
    tabs = {"Schedule": [["URL", "Streamer", "Stint", "Laps", "Laps  GT3"], ["", "Comms 1", "Stint 1", "14", "12"]]}
    with _sim(tabs=tabs) as sim:
        answer = _post(sim, {"action": "schedule", "row": 2, "class": "gt3", "class_laps": "11"})
        assert answer.get("v") == 9, answer
        assert sim.tab("Schedule")[1] == ["", "Comms 1", "Stint 1", "14", "11"], \
            f"the class cell, matched by its header whatever its case and spacing, never the Laps cell: {sim.tab('Schedule')}"
        _post(sim, {"action": "schedule", "row": 2, "class": "GT3", "class_laps": ""})
        assert sim.tab("Schedule")[1][4] == "", "an empty count clears the cell"
        answer = _post(sim, {"action": "schedule", "row": 2, "class": "GT4", "class_laps": "9"})
        assert answer == {"error": "no Laps GT4 column in the Schedule tab"}, answer
        assert sim.tab("Schedule")[1] == ["", "Comms 1", "Stint 1", "14", ""], "a refused write changes nothing"


def t_schedule_without_a_stint_header_skips_the_stint_and_falls_back_to_a_b():
    with _sim(tabs={"Schedule": [["sim://comms1", "Comms 1"]]}) as sim:
        _post(sim, {"action": "schedule", "row": 1, "url": "sim://comms9", "name": "Comms 9",
                    "stint": "Stint 9"})
        assert sim.tab("Schedule") == [["sim://comms9", "Comms 9"]]


def t_bad_key_writes_nothing_and_is_logged():
    with _sim() as sim:
        wrong = sim.push_url.replace("key=", "key=wrong")
        assert _post(sim, {"action": "schedule", "row": 2, "url": "sim://x"}, url=wrong) == \
            {"error": "bad key"}
        assert sim.tab("Schedule") == SCHEDULE
        log = sim.writes()
        assert len(log) == 1 and log[0]["response"] == {"error": "bad key"}, log
        assert "key" not in json.dumps(log[0]["payload"]), "the key never reaches the log"


def t_setup_write_reaches_the_overlay_mirror_the_relay_reads():
    with _sim() as sim, tempfile.TemporaryDirectory() as tmp:
        hud = m.HudSource(_csv_url(sim, "Overlay"), _csv_url(sim, "Configuration"),
                          os.path.join(tmp, "hud.json"))
        ctl = m.SetupControl(sim.push_url, hud)
        assert hud.refresh() and hud.data()["streamer"] == "Comms 1", hud.data()
        ctl._push_setup("Streamer", "Comms 2")
        assert ctl.push_status == "ok", ctl.last_error
        assert hud.data()["streamer"] == "Comms 2", "the relay reads the write back from Overlay"
        assert sim.tab("Setup")[1][1] == "Comms 2", "the value cell sits below the header"
        ctl._push_team(2, "Team A")
        assert hud.data()["teams"][1]["name"] == "Team A", hud.data()["teams"]
        assert sim.tab("Setup")[1][6] == "Team A #1", "teams writes the verbatim label"


def t_overlay_mirror_keeps_a_seeded_overlay_row_layout():
    overlay = [["", "Stint", "old"], ["", "Round Top", "Round 1"], ["", "Teams P1", "", "stale"]]
    with _sim(tabs={"Overlay": overlay}) as sim:
        parsed = m.parse_overlay(_get(_csv_url(sim, "Overlay"))[2])
        assert parsed["stint"] == "Stint 1" and parsed["round_top"] == "Round 1", parsed
        assert parsed["teams"][0] == "Team A #1", parsed["teams"]


def t_setup_rejects_unknown_fields_and_missing_headers_all_or_nothing():
    with _sim() as sim:
        assert _post(sim, {"action": "setup", "fields": {"Weather": "Rain"}}) == \
            {"error": "unknown setup field: Weather"}
        sim.set_tab("Setup", [["Stint", "Streamer"], ["Stint 1", "Comms 1"]])
        answer = _post(sim, {"action": "setup", "fields": {"Stint": "Stint 2", "Flag": "Green Flag"}})
        assert answer == {"error": "header not found in Setup tab: Flag"}, answer
        assert sim.tab("Setup")[1][0] == "Stint 1", "nothing is written when one header is missing"


def t_teams_checks_the_slot():
    with _sim() as sim:
        assert _post(sim, {"action": "teams", "slot": 4, "name": "x"}) == {"error": "slot out of range: 4"}
        sim.set_tab("Setup", [["Stint"], [""]])
        assert _post(sim, {"action": "teams", "slot": 1, "name": "x"}) == \
            {"error": "header not found in Setup tab: Team 1"}


def t_pov_write_lands_in_row_two_by_header():
    with _sim(tabs={"POV": [["Name", "URL"], ["", ""]]}) as sim:
        _post(sim, {"action": "pov", "url": "sim://pov", "name": "Driver Cam"})
        assert sim.tab("POV") == [["Name", "URL"], ["Driver Cam", "sim://pov"]]
        sim.set_tab("POV", None)
        assert _post(sim, {"action": "pov", "url": ""}) == {"error": "tab not found: POV"}


def t_relay_schedule_and_pov_saves_reach_the_sheet():
    with _sim() as sim, tempfile.TemporaryDirectory() as tmp:
        hud = m.HudSource(_csv_url(sim, "Overlay"), _csv_url(sim, "Configuration"),
                          os.path.join(tmp, "hud.json"))
        hud.refresh()
        ctl = m.SetupControl(sim.push_url, hud)
        ctl.autostart_worker = False
        assert ctl.schedule_set(2, url="sim://comms1b", name="Comms 2").get("ok")
        assert ctl.pov_set("sim://pov", name="Cam").get("ok")
        assert ctl.drain_saves() == 2 and ctl.push_status == "ok", ctl.last_error
        assert sim.tab("Schedule")[1][:2] == ["sim://comms1b", "Comms 2"]
        assert sim.tab("POV")[1] == ["sim://pov", "Cam"]
        assert [w["action"] for w in sim.writes()] == ["schedule", "pov"]


def t_crew_writes_booleans_extends_headers_and_deletes():
    with _sim() as sim, tempfile.TemporaryDirectory() as tmp:
        crew = m.CrewSource(_csv_url(sim, "Crew"), os.path.join(tmp, "crew.json"))
        ctl = m.SetupControl(sim.push_url, None, crew_source=crew)
        assert ctl.crew_set(2, name="Sim Marshal", race_control=True, discord="sim_marshal",
                            race_engineer=False) == {"ok": True, "row": 2}
        header = sim.tab("Crew")[0]
        assert header[-1] == "Race Engineer", "a missing header column is appended"
        row = dict(zip(header, sim.tab("Crew")[2], strict=True))
        assert row["Race Control"] == "TRUE" and row["Director"] == "FALSE", row
        assert row["Discord"] == "sim_marshal" and row["Race Engineer"] == "FALSE", row
        names = [r[0] for r in crew._parse_full(_get(_csv_url(sim, "Crew"))[2])]
        assert names == ["Sim Director", "Sim Marshal"], names
        assert _post(sim, {"action": "crew", "row": 1, "name": " "}) == {"error": "crew: name is required"}
        assert _post(sim, {"action": "crew", "row": "x"}) == {"error": "crew: row must be >= 1"}
        assert _post(sim, {"action": "crew", "row": 0, "name": "A"}) == {"error": "crew: row must be >= 1"}
        assert ctl.crew_delete(1) == {"ok": True, "row": 1}
        assert [r[0] for r in sim.tab("Crew")[1:]] == ["Sim Marshal"], "rows below shift up"


def t_crew_creates_its_tab_and_reads_js_truthiness():
    with _sim(tabs={"Crew": None}) as sim:
        _post(sim, {"action": "crew", "row": 1, "name": "A", "director": "false", "producer": 0})
        header, row = sim.tab("Crew")
        assert header == ["Name", "Commentator", "Director", "Producer", "Race Control", "Discord"]
        assert row == ["A", "FALSE", "TRUE", "FALSE", "FALSE", ""], "a non-empty string is truthy in JS"


def t_timer_round_trips_through_the_relay_parser():
    clock = Clock()
    with _sim(clock=clock) as sim:
        state = {"end": 1795003600.0, "duration": 3600, "visible": True, "remaining": None,
                 "updated": 0.0}
        body = m.post_webhook(sim.push_url, m.TimerStore._payload(state), timeout=5)
        assert json.loads(body) == {"ok": True, "action": "timer", "v": 9}
        read = m.parse_timer_tab(_get(_csv_url(sim, "Timer"))[2])
        assert read["end"] == state["end"] and read["duration"] == 3600 and read["visible"], read
        assert read["updated"] == clock.now, "Updated (UTC) is the script's own clock"
        assert sim.tab("Timer")[3] == ["Updated (UTC)", "2026-11-18T11:06:40.000Z"], sim.tab("Timer")


def t_stream_key_is_read_not_logged_and_answers_the_probe():
    with _sim(stream_keys={"key1": "sim-stream-1"}) as sim:
        body = m.post_webhook(sim.push_url, {"action": "get_stream_key", "ref": "key1"}, timeout=5)
        assert stream_target.parse_stream_key_response(body) == ("sim-stream-1", "")
        missing = _post(sim, {"action": "get_stream_key", "ref": "key9"})
        assert missing == {"ok": False, "action": "get_stream_key", "error": "no key for ref 'key9'"}
        assert m.probe_webhook(sim.push_url), "the recovery probe sees a running script"
        assert sim.writes() == [], "key reads stay out of the write log"
        state = json.dumps(sheet_sim.fetch(sim.http_url, "/_sim/state"))
        assert "sim-stream-1" not in state and json.loads(state)["key_reads"] == 3, state


def t_unknown_and_missing_actions_and_bad_json():
    with _sim() as sim:
        assert _post(sim, {"action": "lights"}) == {"error": "unknown action: lights"}
        assert _post(sim, {"visible": "FALSE"}) == {"ok": True, "action": "timer", "v": 9}
        status, body = _status(sim.push_url, data=b"{nope", headers={"Content-Type": "application/json"})
        assert status == 200 and json.loads(body)["error"].startswith("SyntaxError"), body
        ok, err, _ = m.push_webhook_retrying(sim.push_url, {"action": "lights"}, "lights",
                                             attempts=1, timeout=5)
        assert not ok and "unknown action" in err, err


def t_refuses_requests_a_web_page_could_send():
    with _sim() as sim:
        url = _csv_url(sim, "Schedule")
        assert _status(url, headers={"Origin": "http://example.test"})[0] == 403
        assert _status(url, headers={"Host": "sheet.example.test"})[0] == 403
        assert _status(sim.push_url, data=b"{}", headers={"Content-Type": "text/plain"})[0] == 415
        assert sim.writes() == [], "a refused request never reaches the script"


def t_refuses_an_oversized_body_before_reading_it():
    with _sim() as sim, socket.create_connection(("127.0.0.1", sim.port), timeout=5) as conn:
        conn.sendall((f"POST {sheet_sim.EXEC_PATH}?key=sim HTTP/1.1\r\nHost: 127.0.0.1:{sim.port}\r\n"
                      "Content-Type: application/json\r\nContent-Length: 999999999\r\n\r\n").encode())
        assert conn.recv(64).startswith(b"HTTP/1.1 413"), "a body over the limit is refused"
        assert sim.writes() == []


def t_refuses_a_content_length_that_is_no_number():
    with _sim() as sim, socket.create_connection(("127.0.0.1", sim.port), timeout=5) as conn:
        conn.sendall((f"POST {sheet_sim.EXEC_PATH}?key=sim HTTP/1.1\r\nHost: 127.0.0.1:{sim.port}\r\n"
                      "Content-Type: application/json\r\nContent-Length: ten\r\n\r\n").encode())
        assert conn.recv(64).startswith(b"HTTP/1.1 400"), "a non-numeric Content-Length is refused"


def t_fetch_stays_on_loopback():
    try:
        sheet_sim.fetch("http://sheet.example.test", "/_sim/state")
    except ValueError:
        return
    raise AssertionError("fetch must refuse a non-loopback URL")


def t_payloads_that_are_no_plain_object_behave_like_v7():
    with _sim() as sim:
        assert _post(sim, ["schedule"]) == {"ok": True, "action": "timer", "v": 9}, "an array runs as timer"
        assert _post(sim, None) == {"error": "TypeError: Cannot read properties of null (reading 'action')"}
        assert _post(sim, 5) == {"error": "TypeError: Cannot use 'in' operator to search for 'end' in 5"}
        assert _post(sim, {"action": ["a", "b"]}) == {"error": "unknown action: a,b"}, "String() joins an array"
        assert _post(sim, {"action": "setup", "fields": "ab"}) == {"error": "unknown setup field: 0"}
        assert _post(sim, {"action": "schedule", "row": [2], "url": "sim://list"})["ok"] is True
        assert sim.tab("Schedule")[1][0] == "sim://list", "Number([2]) is 2"
        assert _post(sim, {"action": "schedule", "row": "0_2"}) == {"error": "row out of range: 0_2"}, \
            "Number() takes no digit separators"
        assert _post(sim, {"action": "schedule", "row": "0x2", "url": "sim://hex"})["ok"] is True
        assert sim.tab("Schedule")[1][0] == "sim://hex", "Number('0x2') is 2"
        assert _post(sim, {"action": "schedule", "row": "inf"}) == {"error": "row out of range: inf"}


def t_a_content_length_in_non_ascii_digits_is_refused():
    with _sim() as sim, socket.create_connection(("127.0.0.1", sim.port), timeout=5) as conn:
        conn.sendall(b"POST /macros/s/sim/exec?key=sim HTTP/1.1\r\nHost: 127.0.0.1:%d\r\n"
                     b"Content-Type: application/json\r\nContent-Length: \xb2\r\n\r\n" % sim.port)
        assert conn.recv(64).startswith(b"HTTP/1.1 400"), "a superscript digit is no length"


def t_an_error_fault_on_a_read_needs_a_status_and_answers_an_error_page():
    with _sim() as sim, tempfile.TemporaryDirectory() as tmp:
        for target in ("read", "tab:Crew"):
            try:
                sim.fail(target, error="boom")
            except ValueError:
                continue
            raise AssertionError(f"{target} took an error without a status")
        json_ct = {"Content-Type": "application/json"}
        assert _status(sim.http_url + "/_sim/fail", b'{"target": "read", "error": "boom"}', json_ct)[0] == 400
        crew = m.CrewSource(_csv_url(sim, "Crew"), os.path.join(tmp, "crew.json"))
        sim.fail("tab:Crew", status=500, error="boom")
        req = urllib.request.Request(_csv_url(sim, "Crew"))
        try:
            urllib.request.urlopen(req, timeout=5)
        except urllib.error.HTTPError as exc:
            assert exc.code == 500 and exc.headers.get("Content-Type", "").startswith("text/html")
            assert b"boom" in exc.read()
        else:
            raise AssertionError("the read must fail")
        assert not crew.refresh() and crew.rows == [], "a failed read adds no member"


def t_delays_add_up_and_a_later_status_rule_still_answers():
    sleeps = Sleeps()
    with _sim(sleep=sleeps) as sim:
        sim.fail("read", delay=1)
        sim.fail("tab:Schedule", delay=2)
        sim.fail("tab:Schedule", status=500)
        sim.fail("tab:Schedule", status=503)
        assert _status(_csv_url(sim, "Schedule"))[0] == 500, "the first status rule answers"
        assert sleeps == [3], sleeps
        assert sim.snapshot()["faults_hit"] == 3, "the 503 rule behind the answer is not hit"


def t_fault_statuses_are_errors_only():
    with _sim() as sim:
        for status in (101, 204, 304, 399, 600):
            try:
                sim.fail("push", status=status)
            except ValueError:
                continue
            raise AssertionError(f"status {status} would make malformed HTTP")
        sim.fail("push", status=400)
        sim.fail("push", status=599)


def t_stop_interrupts_an_injected_delay_and_refuses_new_work():
    sim = _sim()
    sim.fail("push", delay=600)
    answers = queue.Queue()

    def post():
        try:
            answers.put(_status(sim.push_url, b'{"action": "pov"}', {"Content-Type": "application/json"})[0])
        except OSError as exc:
            answers.put(type(exc).__name__)
    worker = threading.Thread(target=post, daemon=True)
    worker.start()
    for _ in range(500):
        if sim.snapshot()["faults_hit"]:
            break
        threading.Event().wait(0.02)
    sim.stop()
    worker.join(timeout=30)
    assert not worker.is_alive(), "stop() ends a handler inside an injected delay"
    assert answers.get_nowait() != 200 and sim.writes() == [], "a stopped fake runs no request"
    assert sim.active_handlers() == 0, "no handler outlives stop()"


def t_stop_lets_a_woken_handler_finish_its_answer():
    import loopback_http
    original = loopback_http.LoopbackServer._write

    def headers_then_wait_for_a_cut(req, status, ctype, payload, headers):
        req.send_response(status)
        req.send_header("Content-Length", str(len(payload)))
        req.send_header("Connection", "close")
        req.end_headers()
        select.select([req.connection], [], [], 1.0)  # readable once stop() shuts the socket
        req.wfile.write(payload)
        req.close_connection = True

    loopback_http.LoopbackServer._write = staticmethod(headers_then_wait_for_a_cut)
    try:
        sim = _sim()
        sim.fail("push", delay=600)
        answers = queue.Queue()

        def post():
            try:
                answers.put(_status(sim.push_url, b'{"action": "pov"}', {"Content-Type": "application/json"}))
            except Exception as exc:  # noqa: BLE001  the failure is what the assertion reports
                answers.put(exc)
        worker = threading.Thread(target=post, daemon=True)
        worker.start()
        for _ in range(500):
            if sim.snapshot()["faults_hit"]:
                break
            threading.Event().wait(0.02)
        sim.stop()
        worker.join(timeout=30)
        got = answers.get(timeout=1)
    finally:
        loopback_http.LoopbackServer._write = original
    assert not isinstance(got, Exception) and got[0] == 503 and json.loads(got[1]) == {"error": "stopped"}, \
        f"stop() cut a handler that was already answering: {got!r}"


def t_stop_cuts_a_handler_stalled_reading_its_body():
    import loopback_http
    sim = _sim()
    with socket.create_connection(("127.0.0.1", sim.port), timeout=5) as conn:
        conn.sendall(f"POST /_sim/fail HTTP/1.1\r\nHost: 127.0.0.1:{sim.port}\r\n"
                     "Content-Type: application/json\r\nContent-Length: 10\r\n\r\n".encode())
        for _ in range(500):
            if sim.active_handlers():
                break
            threading.Event().wait(0.02)
        threading.Event().wait(0.5)  # the handler blocks in its read before stop() cuts it
        started = time.monotonic()
        sim.stop()
        took = time.monotonic() - started
    assert took < loopback_http.STOP_JOIN_S, f"stop() waited {took:.1f}s for a stalled reader"
    assert sim.active_handlers() == 0, "a handler stalled on its body ends with stop()"


def t_crew_columns_follow_the_last_column_of_the_whole_tab():
    with _sim(tabs={"Crew": [["Name", "Director"], ["A", "TRUE", "note"]]}) as sim:
        _post(sim, {"action": "crew", "row": 1, "name": "A"})
        header = sim.tab("Crew")[0]
        assert header[2] == "" and header[3] == "Commentator", header
        assert sim.tab("Crew")[1][2] == "note", "the unheaded column keeps its data"


def t_seeded_cells_are_formatted_like_sheets():
    with _sim() as sim:
        got = sheet_sim.fetch(sim.http_url, "/_sim/tab", {"name": "Crew", "rows": [["Name", "Director"],
                                                                                   ["A", True], ["B", None]]})
        assert got["rows"] == [["Name", "Director"], ["A", "TRUE"], ["B", ""]], got
        sim.set_tab("Flags", [[False, 2.0]])
        assert sim.tab("Flags") == [["FALSE", "2"]]


def t_stream_keys_are_seeded_over_http_and_never_read_back():
    with _sim() as sim:
        got = sheet_sim.fetch(sim.http_url, "/_sim/stream-keys", {"key2": "sim-stream-2"})
        assert got == {"refs": 1}, got
        body = m.post_webhook(sim.push_url, {"action": "get_stream_key", "ref": "key2"}, timeout=5)
        assert stream_target.parse_stream_key_response(body) == ("sim-stream-2", "")
        assert "sim-stream-2" not in json.dumps(sheet_sim.fetch(sim.http_url, "/_sim/state"))
        assert _status(sim.http_url + "/_sim/stream-keys")[0] == 404, "no read-back route"
        json_ct = {"Content-Type": "application/json"}
        assert _status(sim.http_url + "/_sim/stream-keys", b'{"key3": 5}', json_ct)[0] == 400


def t_the_exec_redirect_is_followed_like_apps_script():
    with _sim(redirect=True) as sim:
        conn = http.client.HTTPConnection("127.0.0.1", sim.port, timeout=5)
        conn.request("POST", sim.push_url.split(str(sim.port), 1)[1], body=b'{"action": "pov"}',
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        assert resp.status == 302 and "/macros/echo?" in resp.getheader("Location", ""), resp.status
        conn.close()
        body = m.post_webhook(sim.push_url, {"action": "pov", "url": "sim://r"}, timeout=5)
        assert m.check_webhook_response(body, "pov") == (True, None), body
        assert sim.tab("POV")[1][0] == "sim://r" and len(sim.writes()) == 2, "the GET after the 302 runs nothing"
        assert m.probe_webhook(sim.push_url)


def t_missing_tabs_and_headers_answer_the_script_errors():
    with _sim(tabs={"Setup": None, "Schedule": None}) as sim:
        assert _post(sim, {"action": "setup", "fields": {"Stint": "Stint 1"}}) == {"error": "tab not found: Setup"}
        assert _post(sim, {"action": "schedule", "row": 1}) == {"error": "tab not found: Schedule"}


def t_crew_delete_past_the_last_row_changes_nothing():
    with _sim() as sim:
        assert _post(sim, {"action": "crew", "row": 5, "delete": True})["ok"] is True
        assert sim.tab("Crew") == CREW


def t_channel_tab_and_stream_key_set_the_obs_target():
    with _sim(tabs={"Channel": [["Platform", "Channel"], ["YouTube", "sim://league"]]},
              stream_keys={"key1": "sim-stream-1"}) as sim:
        applied = []

        def set_service(platform, key):
            applied.append((platform, key))
            return True, "set"
        ok, note = m.apply_stream_service_for_ref("key1", _csv_url(sim, "Channel"), sim.push_url,
                                                  set_service)
        assert ok and applied == [("youtube", "sim-stream-1")], (ok, note, applied)
        assert "sim-stream-1" not in note, note


def t_assets_tab_reaches_the_graphics_reader():
    link = "https://drive.google.com/file/d/simfile1/view"
    with _sim(tabs={"Assets": [["Name", "Link"], ["Standby", link]]}) as sim:
        saved = dict(os.environ)
        os.environ.update(sim.env())
        try:
            rows = list(csv.reader(io.StringIO(gg.fetch_assets_csv("x", "Assets", timeout=5))))
        finally:
            os.environ.clear()
            os.environ.update(saved)
        assert gg.graphics_from_csv(rows) == {"Standby": link}, rows


def t_check_endpoints_refuse_a_bad_tab():
    with _sim() as sim:
        url = sim.http_url + "/_sim/tab"
        json_ct = {"Content-Type": "application/json"}
        assert _status(url, json.dumps({"name": 5}).encode(), json_ct)[0] == 400
        assert _status(url, json.dumps({"name": "X", "rows": ["a"]}).encode(), json_ct)[0] == 400
        assert sim.tab("X") is None


def t_a_body_shorter_than_its_length_is_never_run():
    with _sim() as sim, socket.create_connection(("127.0.0.1", sim.port), timeout=5) as conn:
        conn.sendall((f"POST {sheet_sim.EXEC_PATH}?key=sim HTTP/1.1\r\nHost: 127.0.0.1:{sim.port}\r\n"
                      "Content-Type: application/json\r\nContent-Length: 50\r\n\r\n{\"a\"").encode())
        conn.shutdown(socket.SHUT_WR)
        assert conn.recv(64) == b"", "a cut body gets no answer"
        assert sim.writes() == [], "a cut body never reaches the script"


def t_check_endpoints_seed_tabs_and_list_writes():
    with _sim() as sim:
        sheet_sim.fetch(sim.http_url, "/_sim/tab", {"name": "Channel", "csv": "Platform,URL\nYouTube,sim://yt\n"})
        assert _rows(sim, "Channel") == [["Platform", "URL"], ["YouTube", "sim://yt"]]
        sheet_sim.fetch(sim.http_url, "/_sim/tab", {"name": "Graphics", "rows": [["Name", "Link"]]})
        _post(sim, {"action": "pov", "url": "sim://a"})
        _post(sim, {"action": "pov", "url": "sim://b"})
        got = sheet_sim.fetch(sim.http_url, "/_sim/writes?since=1")
        assert [w["payload"]["url"] for w in got["writes"]] == ["sim://b"] and got["seq"] == 2, got
        tab = sheet_sim.fetch(sim.http_url, "/_sim/tab?name=Crew")
        assert tab["records"][0]["Name"] == "Sim Director", tab
        state = sheet_sim.fetch(sim.http_url, "/_sim/state")
        assert {"Channel", "Graphics", "Overlay"} <= set(state["tabs"]), state


def t_cli_seeds_tabs_from_a_directory_and_writes_a_ready_file():
    with tempfile.TemporaryDirectory() as tmp:
        tabs = os.path.join(tmp, "tabs")
        os.mkdir(tabs)
        with open(os.path.join(tabs, "Schedule.csv"), "w", encoding="utf-8", newline="") as fh:
            fh.write("URL,Streamer\nsim://comms1,Comms 1\n")
        ready = os.path.join(tmp, "sheet.json")
        keys = os.path.join(tmp, "keys.json")
        with open(keys, "w", encoding="utf-8") as fh:
            json.dump({"key1": "sim-stream-1"}, fh)
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "event-sim", "fakes",
                                                              "sheet_sim.py"),
                                 "--port", "0", "--tabs", tabs, "--stream-keys", keys,
                                 "--ready-file", ready],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        try:
            assert "sheet-sim" in _banner(proc)
            with open(ready, encoding="utf-8") as fh:
                info = json.load(fh)
            env = info["env"]
            body = _get(simulation.sheet_csv_url("x", "Schedule", env))[2]
            assert body == '"URL","Streamer"\n"sim://comms1","Comms 1"\n', body
            assert info["push_url"] == env[simulation.SHEET_PUSH_URL]
            body = m.post_webhook(info["push_url"], {"action": "get_stream_key", "ref": "key1"}, timeout=5)
            assert stream_target.parse_stream_key_response(body) == ("sim-stream-1", "")
        finally:
            _stop_cli(proc, ready)


class Sleeps(list):
    def __call__(self, seconds):
        self.append(seconds)


def t_an_injected_script_error_writes_nothing_and_counts_down():
    with _sim() as sim:
        sim.fail("action:schedule", error="Service invoked too many times for one day", times=1)
        ok, err, _ = m.push_webhook_retrying(sim.push_url, {"action": "schedule", "row": 2, "url": "sim://x"},
                                             "schedule", attempts=1, timeout=5)
        assert not ok and "too many times" in err, err
        assert sim.tab("Schedule") == SCHEDULE and sim.writes() == [], "the script never ran"
        assert _post(sim, {"action": "schedule", "row": 2, "url": "sim://x"})["ok"] is True, "times=1 is spent"
        assert sim.snapshot()["faults_hit"] == 1


def t_an_injected_status_hits_only_its_tab():
    with _sim() as sim:
        sim.fail("tab:Schedule", status=500)
        assert _status(_csv_url(sim, "Schedule"))[0] == 500
        assert _rows(sim, "Crew") == CREW, "other tabs still read"
        sim.clear_faults()
        assert _rows(sim, "Schedule")[0] == SCHEDULE[0]


def t_an_injected_delay_uses_the_sleep_seam():
    sleeps = Sleeps()
    with _sim(sleep=sleeps, faults=[{"target": "push", "delay": 12}]) as sim:
        assert _post(sim, {"action": "pov", "url": "sim://a"})["ok"] is True, "a delay alone still answers"
        _rows(sim, "Schedule")
        assert sleeps == [12], sleeps


def t_faults_over_http_set_list_and_clear():
    with _sim() as sim:
        got = sheet_sim.fetch(sim.http_url, "/_sim/fail", {"target": "read", "status": 503})
        assert got["faults"] == [{"target": "read", "delay": 0, "status": 503, "error": None,
                                  "times": None}], got
        assert _status(_csv_url(sim, "Crew"))[0] == 503
        req = urllib.request.Request(sim.http_url + "/_sim/fail", data=b"", method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert json.loads(resp.read())["faults"] == [], "an empty body clears every fault"
        assert _rows(sim, "Crew") == CREW
        json_ct = {"Content-Type": "application/json"}
        for bad in ({"target": 5}, {"target": ""}, {"target": "push", "status": 99}, {"target": "push", "delay": -1},
                    {"target": "push", "times": 0}, {"target": "push", "error": 5}):
            assert _status(sim.http_url + "/_sim/fail", json.dumps(bad).encode(), json_ct)[0] == 400, bad
        assert sim.snapshot()["faults"] == []


def t_an_unknown_tab_can_answer_with_the_first_tab():
    with _sim(unknown_tab="first") as sim:
        assert _rows(sim, "Nope") == SCHEDULE, "gviz may answer an unknown name with the first sheet"
        assert _rows(sim, "Crew") == CREW


def t_zz_diagnose_windows_socket_wakeups():
    """Temporary: how each way of cutting a socket wakes a reader blocked in it."""
    import _socket
    def run(variant):
        srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen()
        cli = socket.create_connection(srv.getsockname())
        conn, _ = srv.accept()
        conn.settimeout(None if variant.startswith("blocking") else 10)
        rfile = conn.makefile("rb")
        out = {}
        def reader():
            try:
                out["got"] = rfile.read(10)
            except Exception as exc:  # noqa: BLE001
                out["got"] = repr(exc)
        th = threading.Thread(target=reader, daemon=True); th.start()
        threading.Event().wait(0.5)
        started = time.monotonic()
        try:
            if "shutdown" in variant:
                conn.shutdown(socket.SHUT_RDWR)
            if "close" in variant and "real" not in variant:
                conn.close()
            if "realclose" in variant:
                _socket.socket.close(conn)
        except OSError as exc:
            out["cut"] = repr(exc)
        th.join(4)
        took = time.monotonic() - started
        print(f"DIAG {sys.platform} {variant}: woke={not th.is_alive()} took={took:.2f} {out}", flush=True)
        cli.close(); srv.close()
    for v in ("timeout-shutdown", "timeout-shutdown-close", "timeout-shutdown-realclose",
              "timeout-realclose", "blocking-shutdown", "blocking-shutdown-realclose"):
        run(v)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
