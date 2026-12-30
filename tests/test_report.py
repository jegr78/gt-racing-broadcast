#!/usr/bin/env python3
"""Integration checks for the `racecast report` CLI (generate + send)."""
import importlib.util
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rc = _load("racecast", ("src", "racecast.py"))
hs = _load("health_store", ("src", "scripts", "health_store.py"))

import contextlib
import datetime
import io

import gt7_recording
import report_telemetry as rtel

sys.path.insert(0, HERE)
import test_report_telemetry as trt


def _seed_db(path):
    conn = hs.open_db(path)
    hs.migrate(conn)
    now = 1_700_000_000.0
    for i in range(4):
        hs.record(conn, {"ts": now + i * 30, "health_level": "green",
                         "feed_a_down": 0, "feed_b_down": 0, "live_stint": 1,
                         "health_reasons": []}, "periodic")
    conn.close()


def t_the_report_reads_the_tyre_sets_of_the_race():
    import json
    import driver_race
    orig = rc._runtime_dir
    with tempfile.TemporaryDirectory() as d:
        rc._runtime_dir = lambda: d
        try:
            assert rc._report_tyre_sets() is None, "no actions file, no section"
            with open(os.path.join(d, driver_race.ACTIONS), "w", encoding="utf-8") as fh:
                json.dump({"tyre_sets": {"entries": {"B": [{"kind": "start", "code": "RS"}],
                                                     "A": [{"kind": "start", "code": "RM"},
                                                           {"kind": "stop", "code": None, "change": None}]}}}, fh)
            assert rc._report_tyre_sets() == [{"entry": "A", "text": "RM 1", "open": 1},
                                               {"entry": "B", "text": "RS 1", "open": 0}], rc._report_tyre_sets()
            with open(os.path.join(d, driver_race.ACTIONS), "w", encoding="utf-8") as fh:
                fh.write("{broken")
            assert rc._report_tyre_sets() is None, "a broken file leaves the section out"
        finally:
            rc._runtime_dir = orig


def t_generate_writes_file(monkeypatch=None):
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        _seed_db(db)
        reports = os.path.join(d, "reports")
        orig_db, orig_dir = rc._health_db_path, rc._runtime_dir
        orig_map, orig_title = rc._report_name_map, rc._report_event_title
        orig_tel = rc._profile_has_telemetry
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._report_name_map = lambda: {1: "Alice"}
        rc._report_event_title = lambda: "Unit Event"
        rc._profile_has_telemetry = lambda: False
        try:
            rc.report_cmd(["generate"])
        finally:
            rc._health_db_path, rc._runtime_dir = orig_db, orig_dir
            rc._report_name_map, rc._report_event_title = orig_map, orig_title
            rc._profile_has_telemetry = orig_tel
        files = os.listdir(reports)
        assert files and files[0].endswith(".html"), files
        with open(os.path.join(reports, files[0]), encoding="utf-8") as fh:
            html = fh.read()
        assert "Unit Event" in html and "Alice" in html


def t_report_backlog_thresholds_follow_the_machine_env():
    # The report counts "behind live" with the relay's own reserve and threshold. (#586)
    orig = rc._machine_env_value
    vals = {"RACECAST_FEED_PREBUFFER_S": "4", "RACECAST_FEED_BACKLOG_WARN_S": "9"}
    rc._machine_env_value = lambda k: vals.get(k, "")
    try:
        assert rc._report_backlog_thresholds() == {"prebuffer_s": 4.0, "backlog_warn_s": 9.0}
        vals.clear()
        assert rc._report_backlog_thresholds() == {"prebuffer_s": 3.0, "backlog_warn_s": 5.0}
    finally:
        rc._machine_env_value = orig


def t_generate_leads_with_the_backlog_finding():
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        conn = hs.open_db(db)
        hs.migrate(conn)
        now = 1_700_000_000.0
        for i in range(4):
            hs.record(conn, {"ts": now + i * 30, "health_level": "yellow", "live_stint": 1,
                             "live_feed": "A", "feed_a_backlog_s": 19.0, "obs_fps": 45.8,
                             "obs_fps_target": 60.0, "health_reasons": []}, "periodic")
        conn.close()
        orig = (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
                rc._report_event_title, rc._machine_env_value, rc._profile_has_telemetry)
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._report_name_map = lambda: {}
        rc._report_event_title = lambda: "Unit Event"
        rc._machine_env_value = lambda k: ""
        rc._profile_has_telemetry = lambda: False
        try:
            r = rc._build_report_file()
        finally:
            (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
             rc._report_event_title, rc._machine_env_value, rc._profile_has_telemetry) = orig
        assert r["report"]["finding"]["headline"].startswith("Output ran behind live for 1m 30s")
        assert "fell behind real time" in r["summary"]
        assert "45.8 of 60" in r["html"]


def t_generate_tells_the_builder_a_solo_profile_has_no_feeds():
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        conn = hs.open_db(db)
        hs.migrate(conn)
        now = 1_700_000_000.0
        for i in range(3):
            hs.record(conn, {"ts": now + i * 30, "health_level": "green", "obs_fps": 60.0,
                             "obs_fps_target": 60.0, "health_reasons": []}, "periodic")
        conn.close()
        orig = (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
                rc._report_event_title, rc._machine_env_value, rc._profile_has_telemetry,
                rc._profile_is_solo)
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._report_name_map = lambda: {}
        rc._report_event_title = lambda: "Unit Event"
        rc._machine_env_value = lambda k: ""
        rc._profile_has_telemetry = lambda: False
        rc._profile_is_solo = lambda: True
        try:
            r = rc._build_report_file()
        finally:
            (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
             rc._report_event_title, rc._machine_env_value, rc._profile_has_telemetry,
             rc._profile_is_solo) = orig
        assert r["report"]["solo"] is True and "Feed A" not in r["summary"], r["summary"]


def t_generate_no_data_exits():
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        conn = hs.open_db(db); hs.migrate(conn); conn.close()   # empty DB
        orig_db, orig_dir = rc._health_db_path, rc._runtime_dir
        orig_tel = rc._profile_has_telemetry
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._profile_has_telemetry = lambda: False
        try:
            raised = False
            try:
                rc.report_cmd(["generate"])
            except SystemExit:
                raised = True
            assert raised, "expected SystemExit on empty DB"
        finally:
            rc._health_db_path, rc._runtime_dir = orig_db, orig_dir
            rc._profile_has_telemetry = orig_tel


def t_send_no_webhook_exits():
    with tempfile.TemporaryDirectory() as d:
        reports = os.path.join(d, "reports")
        os.makedirs(reports)
        p = os.path.join(reports, "2026-07-01-x.html")
        with open(p, "w") as fh:
            fh.write("<!doctype html><html></html>")
        orig_dir, orig_hook = rc._runtime_dir, rc._active_discord_webhook
        rc._runtime_dir = lambda: d
        rc._active_discord_webhook = lambda: ("", "")
        try:
            raised = False
            try:
                rc.report_cmd(["send"])
            except SystemExit:
                raised = True
            assert raised, "expected SystemExit when no webhook configured"
        finally:
            rc._runtime_dir, rc._active_discord_webhook = orig_dir, orig_hook


def t_send_posts_multipart():
    with tempfile.TemporaryDirectory() as d:
        reports = os.path.join(d, "reports")
        os.makedirs(reports)
        p = os.path.join(reports, "2026-07-01-x.html")
        with open(p, "w") as fh:
            fh.write("<!doctype html><html>hi</html>")
        sent = {}

        def _fake_post(url, fields=None, files=None, **kw):
            sent["url"] = url
            sent["fields"] = fields
            sent["files"] = files
            return b"ok"

        orig_dir = rc._runtime_dir
        orig_hook = rc._active_discord_webhook
        orig_post = rc.http_util.post_multipart
        rc._runtime_dir = lambda: d
        rc._active_discord_webhook = lambda: ("https://discord.invalid/webhook", "My League")
        rc.http_util.post_multipart = _fake_post
        try:
            rc.report_cmd(["send"])
        finally:
            rc._runtime_dir = orig_dir
            rc._active_discord_webhook = orig_hook
            rc.http_util.post_multipart = orig_post
        assert sent["url"] == "https://discord.invalid/webhook"
        assert "payload_json" in sent["fields"]
        assert sent["files"][0][1] == "2026-07-01-x.zip"
        assert sent["files"][0][3] == "application/zip"


def t_send_report_embed_zip():
    import json
    import zipfile

    with tempfile.TemporaryDirectory() as d:
        reports = os.path.join(d, "reports")
        os.makedirs(reports)
        p = os.path.join(reports, "2026-07-01-x.html")
        with open(p, "w") as fh:
            fh.write("<!doctype html><html>hi</html>")
        captured = {}

        def _fake_post(url, fields=None, files=None, **kw):
            captured["fields"] = fields
            captured["files"] = files
            return b"ok"

        orig_hook = rc._active_discord_webhook
        orig_post = rc.http_util.post_multipart
        rc._active_discord_webhook = lambda: ("https://discord.invalid/webhook", "My League")
        rc.http_util.post_multipart = _fake_post
        try:
            rc._send_report_core(p, report={"header": {"uptime_pct": 99.0, "on_air_s": 60,
                "duration_s": 60, "start": 0, "end": 60}, "incidents": []})
        finally:
            rc._active_discord_webhook = orig_hook
            rc.http_util.post_multipart = orig_post

        payload = json.loads(captured["fields"]["payload_json"])
        assert payload["username"] == "GT Racecast"
        assert payload["embeds"][0]["fields"][0]["name"] == "Uptime"
        assert "description" not in payload["embeds"][0]     # no finding in this report
        fname, content, ctype = (captured["files"][0][1], captured["files"][0][2],
                                  captured["files"][0][3])
        assert fname.endswith(".zip") and ctype == "application/zip"
        names = zipfile.ZipFile(io.BytesIO(content)).namelist()
        assert any(n.endswith(".html") for n in names)


def t_send_report_embed_leads_with_the_finding():
    import json
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.html")
        with open(p, "w") as fh:
            fh.write("<!doctype html><html>hi</html>")
        captured = {}
        orig_hook, orig_post = rc._active_discord_webhook, rc.http_util.post_multipart
        rc._active_discord_webhook = lambda: ("https://discord.invalid/webhook", "L")
        rc.http_util.post_multipart = lambda url, fields=None, files=None, **kw: \
            captured.update(fields=fields)
        try:
            rc._send_report_core(p, report={
                "header": {"uptime_pct": 99.0, "on_air_s": 60, "duration_s": 60,
                           "start": 0, "end": 60}, "incidents": [],
                "finding": {"headline": "Output ran behind live for 41m of 56m."}})
        finally:
            rc._active_discord_webhook, rc.http_util.post_multipart = orig_hook, orig_post
        embed = json.loads(captured["fields"]["payload_json"])["embeds"][0]
        assert embed.get("description") == "Output ran behind live for 41m of 56m."


def t_send_bundles_sliced_logs_and_host():
    import json
    import time
    import zipfile

    def clk(s):
        return time.mktime(time.strptime(s, "%Y-%m-%d %H:%M:%S"))

    with tempfile.TemporaryDirectory() as d:
        reports = os.path.join(d, "reports")
        os.makedirs(reports)
        p = os.path.join(reports, "2026-07-05-x.html")
        with open(p, "w") as fh:
            fh.write("<!doctype html><html>hi</html>")
        # a racecast-native log (relay, sliceable) with in- and out-of-window lines...
        relay_log = os.path.join(d, "relay.console.log")
        with open(relay_log, "w") as fh:
            fh.write("2026-07-05 21:00:00 INFO way before the event\n"
                     "2026-07-05 21:24:40 INFO inside the session\n"
                     "2026-07-05 23:00:00 INFO long after the event\n")
        # ...and a foreign-format log (obs, time-only prefix) that must be kept whole
        obs_log = os.path.join(d, "obs.log")
        with open(obs_log, "w") as fh:
            fh.write("21:00:00.000: obs boot line\n21:24:40.500: obs mid line\n")
        captured = {}

        def _fake_post(url, fields=None, files=None, **kw):
            captured["fields"] = fields
            captured["files"] = files
            return b"ok"

        orig = (rc._active_discord_webhook, rc.http_util.post_multipart,
                rc._log_sources, rc._report_host)
        rc._active_discord_webhook = lambda: ("https://discord.invalid/webhook", "L")
        rc.http_util.post_multipart = _fake_post
        # all six sources are consulted; provide relay + obs, leave the rest empty
        rc._log_sources = lambda: {"relay": {"files": lambda: [relay_log]},
                                   "obs": {"files": lambda: [obs_log]}}
        rc._report_host = lambda: "STREAM-BOX"
        try:
            rc._send_report_core(p, report={"header": {"uptime_pct": 99.0, "on_air_s": 60,
                "duration_s": 60, "start": 0, "end": 60, "host": "STREAM-BOX"},
                "incidents": []},
                window=(clk("2026-07-05 21:24:32"), clk("2026-07-05 21:30:11")))
        finally:
            (rc._active_discord_webhook, rc.http_util.post_multipart,
             rc._log_sources, rc._report_host) = orig

        payload = json.loads(captured["fields"]["payload_json"])
        assert payload["embeds"][0]["footer"]["text"] == "Produced on STREAM-BOX", payload
        content = captured["files"][0][2]
        zf = zipfile.ZipFile(io.BytesIO(content))
        names = zf.namelist()
        # laid out per source (relay & streams share feed_*.log basenames otherwise)
        assert "logs/relay/relay.console.log" in names, names
        assert "logs/obs/obs.log" in names, names
        relay = zf.read("logs/relay/relay.console.log").decode()
        assert "inside the session" in relay
        assert "way before the event" not in relay
        assert "long after the event" not in relay
        assert "obs boot line" in zf.read("logs/obs/obs.log").decode(), \
            "foreign-format obs log kept whole (not emptied by the window clip)"


def t_report_includes_teardown_events_after_last_sample():
    # part_end and obs_stream_stop are recorded during teardown, a few seconds AFTER
    # the last health sample. The report's event query must extend past the last
    # sample (to + session gap), or they vanish from the Broadcast timeline. (#523)
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        conn = hs.open_db(db)
        hs.migrate(conn)
        base = 1_700_000_000.0
        for i in range(4):
            hs.record(conn, {"ts": base + i * 30, "health_level": "green",
                             "feed_a_down": 0, "feed_b_down": 0, "live_stint": 1,
                             "health_reasons": []}, "periodic")
        last_sample = base + 90
        hs.record_event(conn, base, "part_start", label="Q started",
                        metadata={"index": 1})
        # 4 s after the last sample, the teardown tail the old window dropped.
        hs.record_event(conn, last_sample + 4, "part_end", label="Q ended",
                        metadata={"index": 1})
        conn.close()
        reports = os.path.join(d, "reports")
        orig = (rc._health_db_path, rc._runtime_dir,
                rc._report_name_map, rc._report_event_title, rc._profile_has_telemetry)
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._report_name_map = lambda: {1: "Alice"}
        rc._report_event_title = lambda: "Q Event"
        rc._profile_has_telemetry = lambda: False
        try:
            rc.report_cmd(["generate"])
        finally:
            (rc._health_db_path, rc._runtime_dir,
             rc._report_name_map, rc._report_event_title, rc._profile_has_telemetry) = orig
        with open(os.path.join(reports, os.listdir(reports)[0]),
                  encoding="utf-8") as fh:
            html = fh.read()
        assert "Q ended" in html, \
            "part_end recorded after the last sample must still appear in the timeline"


def t_auto_report_window_uses_part_boundaries_and_honors_explicit_limits():
    from unittest import mock
    with tempfile.TemporaryDirectory() as directory:
        db = os.path.join(directory, 'health-history.db')
        conn = hs.open_db(db)
        hs.migrate(conn)
        base = 1700000000.0
        for seconds in range(0, 211, 30):
            hs.record(conn, {'ts': base+seconds, 'health_level': 'green', 'health_reasons': [],
                             'feed_a_down': 0, 'feed_b_down': 0, 'live_stint': 1}, 'periodic')
        for seconds, kind in ((115, 'part_start'), (225, 'part_end'), (260, 'part_start'), (300, 'part_end')):
            hs.record_event(conn, base+seconds, kind)
        conn.close()
        with mock.patch.object(rc, '_health_db_path', return_value=db), \
             mock.patch.object(rc, '_runtime_dir', return_value=directory), \
             mock.patch.object(rc, '_read_session_start', return_value=None), \
             mock.patch.object(rc, '_report_name_map', return_value={1: 'Alice'}), \
             mock.patch.object(rc, '_report_event_title', return_value='Q'), \
             mock.patch.object(rc, '_profile_has_telemetry', return_value=False):
            result = rc._build_report_file()
            header = result['report']['header']
            assert (header['start'], header['end']) == (base+115, base+225), header
            assert result['window'] == (base+115, base+225)
            assert header['duration_s'] == header['on_air_s'] == 110 and header['uptime_pct'] == 100
            assert max(event['ts'] for event in result['report']['broadcast_timeline']) == header['end']
            explicit = rc._build_report_file(frm=base+90, to=base+200)
            assert explicit['window'] == (base+90, base+200)
            assert explicit['report']['header']['end'] == base+200
            assert all(event['ts'] <= base+200 for event in explicit['report']['broadcast_timeline'])


def t_a_broadcast_between_two_health_samples_still_gets_its_report():
    from unittest import mock
    for stamps in ((100, 130), (130,)):
        with tempfile.TemporaryDirectory() as directory:
            db = os.path.join(directory, 'health-history.db')
            conn = hs.open_db(db)
            hs.migrate(conn)
            for stamp in stamps:
                hs.record(conn, {'ts': stamp, 'health_level': 'green', 'health_reasons': [],
                                 'feed_a_down': 0, 'feed_b_down': 0, 'live_stint': 1}, 'periodic')
            hs.record_event(conn, 110, 'part_start')
            hs.record_event(conn, 119, 'part_end')
            conn.close()
            with mock.patch.object(rc, '_health_db_path', return_value=db), \
                 mock.patch.object(rc, '_runtime_dir', return_value=directory), \
                 mock.patch.object(rc, '_read_session_start', return_value=95), \
                 mock.patch.object(rc, '_report_name_map', return_value={1: 'Alice'}), \
                 mock.patch.object(rc, '_report_event_title', return_value='Q'), \
                 mock.patch.object(rc, '_profile_has_telemetry', return_value=False):
                result = rc._build_report_file()
                assert result['window'] == (min(110, *stamps), max(119, *stamps)), (stamps, result['window'])
                assert result['report']['header']['on_air_s'] == 9, (stamps, result['report']['header'])
                try:
                    rc._build_report_file(frm=105, to=125)
                except ValueError:
                    pass  # refused as asked
                else:
                    raise AssertionError("an asked window without a sample is still refused")


def t_report_finds_the_start_just_before_the_first_health_sample():
    from unittest import mock
    with tempfile.TemporaryDirectory() as directory:
        db = os.path.join(directory, 'health-history.db')
        conn = hs.open_db(db)
        hs.migrate(conn)
        for stamp in (120, 150, 180, 210):
            hs.record(conn, {'ts': stamp, 'health_level': 'green', 'health_reasons': [],
                             'feed_a_down': 0, 'feed_b_down': 0, 'live_stint': 1}, 'periodic')
        hs.record_event(conn, 115, 'part_start')
        hs.record_event(conn, 225, 'part_end')
        conn.close()
        with mock.patch.object(rc, '_health_db_path', return_value=db), \
             mock.patch.object(rc, '_runtime_dir', return_value=directory), \
             mock.patch.object(rc, '_read_session_start', return_value=None), \
             mock.patch.object(rc, '_report_name_map', return_value={1: 'Alice'}), \
             mock.patch.object(rc, '_report_event_title', return_value='Q'), \
             mock.patch.object(rc, '_profile_has_telemetry', return_value=False):
            result = rc._build_report_file()
            assert result['window'] == (115, 225), result['window']
            assert result['report']['header']['uptime_pct'] == 100


def t_recordings_in_window_by_start_and_duration():
    t0 = datetime.datetime(2026, 10, 7, 20, 0, tzinfo=datetime.timezone.utc)
    base = t0.timestamp()
    rows = [{"name": "early", "started": t0.isoformat(), "duration_s": 600.0},
            {"name": "late", "started": (t0 + datetime.timedelta(hours=2)).isoformat(),
             "duration_s": 60.0},
            {"name": "bad", "started": "", "duration_s": 5.0}]

    def pick(frm, to):
        return [r["name"] for r in rc._recordings_in_window(rows, frm, to)]

    assert pick(base + 300, base + 900) == ["early"]
    assert pick(base + 7000, base + 7230) == ["late"]
    assert pick(base + 1000, base + 2000) == [], "no recording overlaps a gap between them"


def t_report_telemetry_is_solo_pov_only():
    def boom():
        raise AssertionError("an endurance report must not look for recordings")
    orig = (rc._profile_has_telemetry, rc._telemetry_rec_dir)
    rc._profile_has_telemetry = lambda: False
    rc._telemetry_rec_dir = boom
    try:
        assert rc._report_telemetry(0.0, 1.0) is None
    finally:
        rc._profile_has_telemetry, rc._telemetry_rec_dir = orig


def t_report_telemetry_skips_a_broken_recording_and_reads_the_open_one():
    started = "2026-10-07T20:00:00+02:00"
    start = datetime.datetime.fromisoformat(started).timestamp()
    rows = [{"name": f"{p}.gt7rec{ext}", "path": p, "size": 1, "started": started,
             "duration_s": 600.0, "laps": None, "partial": bool(ext)}
            for p, ext in (("a", ""), ("b", ""), ("c", ".part"))]
    asked = []

    def full_index(path, dbs=None):
        asked.append(path)
        if path == "b":
            raise gt7_recording.RecordingError("/home/someone/b.gt7rec: corrupt")
        lap = trt._lap(1, 5.0, status="not counted", reason="pit", relay=95.0, rec=path)
        return {"rec": path, "started": started, "start_ts": start, "end_ts": start + 600,
                "track": None, "laps": [lap]}

    stubs = {"_profile_has_telemetry": lambda: True, "_telemetry_rec_dir": lambda: "unused",
             "_telemetry_dbs": lambda: (None, None), "_telemetry_full_index": full_index,
             "_relay_open_file": lambda: "c.gt7rec"}
    orig = {k: getattr(rc, k) for k in stubs}
    orig_list = gt7_recording.list_recordings
    for k, v in stubs.items():
        setattr(rc, k, v)
    gt7_recording.list_recordings = lambda d: rows
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            block = rc._report_telemetry(start, start + 600)
    finally:
        for k, v in orig.items():
            setattr(rc, k, v)
        gt7_recording.list_recordings = orig_list
    assert asked == ["a", "b", "c"], "the report also indexes the recording the relay is writing"
    assert block is not None and block["laps_total"] == 2, "the broken recording adds no lap"
    assert block["partial"] is True, "the open recording marks the block partial"
    assert "b.gt7rec is not a readable recording" in out.getvalue(), out.getvalue()
    assert "/home/someone" not in out.getvalue(), "no machine path in the note"


def t_generate_passes_the_window_to_telemetry():
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        _seed_db(db)
        seen = []
        tel = rtel.telemetry_block([trt.session_index()], trt.WINDOW)

        def fake(frm, to):
            seen.append((frm, to))
            return tel

        orig = (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
                rc._report_event_title, rc._report_telemetry)
        rc._health_db_path = lambda: db
        rc._runtime_dir = lambda: d
        rc._report_name_map = lambda: {}
        rc._report_event_title = lambda: "Solo Event"
        rc._report_telemetry = fake
        try:
            r = rc._build_report_file()
        finally:
            (rc._health_db_path, rc._runtime_dir, rc._report_name_map,
             rc._report_event_title, rc._report_telemetry) = orig
        assert seen == [r["window"]], seen
        assert "<h2>Telemetry</h2>" in r["html"]
        assert "Best lap 0:43.810" in r["summary"]


def t_recordings_in_window_drops_only_a_row_with_a_bad_duration():
    t0 = datetime.datetime(2026, 10, 7, 20, 0, tzinfo=datetime.timezone.utc)
    rows = [{"name": "bad", "started": t0.isoformat(), "duration_s": "n/a"},
            {"name": "good", "started": t0.isoformat(), "duration_s": 600.0}]
    names = [r["name"] for r in rc._recordings_in_window(rows, t0.timestamp(),
                                                          t0.timestamp() + 60)]
    assert names == ["good"], f"a malformed duration drops only its own row: {names}"


def t_report_telemetry_outer_failure_is_a_path_free_note():
    started = "2026-10-07T20:00:00+02:00"
    start = datetime.datetime.fromisoformat(started).timestamp()
    rows = [{"name": "a.gt7rec", "path": "a", "size": 1, "started": started,
             "duration_s": 600.0, "laps": None, "partial": False}]
    with tempfile.TemporaryDirectory() as d:
        secret = os.path.join(d, "tracks.json")

        def dbs():
            raise OSError(2, "No such file or directory", secret)

        stubs = {"_profile_has_telemetry": lambda: True, "_telemetry_rec_dir": lambda: d,
                 "_telemetry_dbs": dbs}
        orig = {k: getattr(rc, k) for k in stubs}
        orig_list = gt7_recording.list_recordings
        for k, v in stubs.items():
            setattr(rc, k, v)
        gt7_recording.list_recordings = lambda _d: rows
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                block = rc._report_telemetry(start, start + 600)
        finally:
            for k, v in orig.items():
                setattr(rc, k, v)
            gt7_recording.list_recordings = orig_list
    assert block is None, "a failure outside one recording skips the section"
    assert "note: telemetry section skipped" in out.getvalue(), out.getvalue()
    assert d not in out.getvalue(), f"no machine path in the note: {out.getvalue()}"


def run():
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")


if __name__ == "__main__":
    run()
