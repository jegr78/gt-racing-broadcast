#!/usr/bin/env python3
"""Stdlib unit checks for the panel sheet-control additions.
Run: python3 tests/test_setup.py"""
import importlib.util, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "irofeeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


# Webhook response check: the v2 action echo.

def t_webhook_ok_plain():
    ok, err = m.check_webhook_response(b'{"ok": true}')
    assert ok and err is None


def t_webhook_ok_with_echo():
    ok, err = m.check_webhook_response(b'{"ok": true, "action": "setup", "v": 2}',
                                       expected_action="setup")
    assert ok and err is None


def t_webhook_v1_script_is_outdated_for_actions():
    # A v1 timer-only script answers ok without the action echo, which is not a
    # success.
    ok, err = m.check_webhook_response(b'{"ok": true}', expected_action="setup")
    assert not ok and "outdated" in err


def t_webhook_error_body():
    ok, err = m.check_webhook_response(b'{"error": "bad key"}')
    assert not ok and "bad key" in err


def t_webhook_garbage_body():
    ok, err = m.check_webhook_response(b"<html>Apps Script error page</html>")
    assert not ok and "did not confirm" in err
    ok, err = m.check_webhook_response(b"")
    assert not ok


# Schedule rows: url plus name.

SCHED_CSV = ('"https://www.youtube.com/watch?v=abc",Matt\n'
             '"UCLA_DiR1FfKNvjuUpBHmylQ",NASA\n'
             '"UCoMdktPbSTixAyNGwb-UYkQ"\n')


def t_parse_rows_url_and_name():
    rows = m.ScheduleSource._parse_rows(SCHED_CSV)
    assert rows == [("https://www.youtube.com/watch?v=abc", "Matt", "", 1),
                    ("UCLA_DiR1FfKNvjuUpBHmylQ", "NASA", "", 2),
                    ("UCoMdktPbSTixAyNGwb-UYkQ", "", "", 3)], rows


def t_parse_rows_empty_is_none():
    assert m.ScheduleSource._parse_rows("url\n\n") is None


def t_parse_csv_still_returns_urls():
    items = m.ScheduleSource._parse_csv(SCHED_CSV)
    assert items[0] == "https://www.youtube.com/watch?v=abc"
    assert len(items) == 3


def t_schedule_source_get_rows():
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    s = m.ScheduleSource("http://sched", _os.path.join(d, "cache.txt"), None)
    s.fetch = lambda timeout=15: m.ScheduleSource._parse_rows(SCHED_CSV)
    assert s.refresh() is True
    assert s.get() == ["https://www.youtube.com/watch?v=abc",
                       "UCLA_DiR1FfKNvjuUpBHmylQ", "UCoMdktPbSTixAyNGwb-UYkQ"]
    assert s.get_rows()[1] == ("UCLA_DiR1FfKNvjuUpBHmylQ", "NASA", "", 2)


def _sched_with_rows(rows):
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    s = m.ScheduleSource("http://sched", _os.path.join(d, "cache.txt"), None)
    s.fetch = lambda timeout=15, _r=rows: list(_r)
    s.refresh()
    return s


def t_inject_row_clears_url_keeps_name_stint():
    # A URL clear must update the in-memory row while keeping streamer and stint,
    # so /schedule/data and /cockpit/data reflect it before the next sheet poll.
    s = _sched_with_rows([("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2)])
    assert s.inject_row(2, url="", name="JeGr", stint="Stint 1") is True
    assert s.get_rows() == [("", "JeGr", "Stint 1", 2)]


def t_inject_row_url_none_leaves_url_untouched():
    # url=None means "leave the URL alone", so only the name changes here.
    s = _sched_with_rows([("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2)])
    assert s.inject_row(2, name="GT45") is True
    assert s.get_rows() == [("https://www.youtube.com/watch?v=x", "GT45", "Stint 1", 2)]


def t_inject_row_rejects_junk_url():
    s = _sched_with_rows([("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2)])
    assert s.inject_row(2, url="not a url") is False
    assert s.get_rows() == [("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2)]


def t_inject_row_fully_empty_drops_row():
    # Clearing every cell drops the row, matching the parser's blank-row skip, so
    # the in-memory schedule never diverges from a re-poll.
    s = _sched_with_rows([("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2),
                          ("https://www.youtube.com/watch?v=y", "GT45", "Stint 2", 3)])
    assert s.inject_row(2, url="", name="", stint="") is True
    assert s.get_rows() == [("https://www.youtube.com/watch?v=y", "GT45", "Stint 2", 3)]


def t_parse_rows_url_not_first_column():
    text = "Commentator,Channel\nMatt,UCaaaaaaaaaaaaaaaaaaaaaa\nNASA,UCbbbbbbbbbbbbbbbbbbbbbb\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("UCaaaaaaaaaaaaaaaaaaaaaa", "", "", 2),
                    ("UCbbbbbbbbbbbbbbbbbbbbbb", "", "", 3)], rows


def t_parse_rows_with_header_line():
    # Without a 'URL' header the parser falls back to positions. The header row
    # fails is_channel and is skipped, physical line numbers survive, no stint label.
    text = "Channel,Name\nUCaaaaaaaaaaaaaaaaaaaaa1,Alpha\nUCbbbbbbbbbbbbbbbbbbbbb2,Beta\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("UCaaaaaaaaaaaaaaaaaaaaa1", "Alpha", "", 2),
                    ("UCbbbbbbbbbbbbbbbbbbbbb2", "Beta", "", 3)], rows


def t_parse_rows_header_mode_reads_stint():
    # A recognized 'URL' header opts into header mode, which locates URL, Streamer
    # and Stint by name in any order and keeps physical line numbers.
    text = ("Stint,URL,Streamer\n"
            "Opening,UCaaaaaaaaaaaaaaaaaaaaa1,JeGr\n"
            "Closing,UCbbbbbbbbbbbbbbbbbbbbb2,GT45\n")
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("UCaaaaaaaaaaaaaaaaaaaaa1", "JeGr", "Opening", 2),
                    ("UCbbbbbbbbbbbbbbbbbbbbb2", "GT45", "Closing", 3)], rows


def t_parse_rows_header_mode_missing_stint_column():
    # Header mode with only URL and Streamer leaves the stint label empty.
    text = "URL,Streamer\nUCaaaaaaaaaaaaaaaaaaaaa1,JeGr\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("UCaaaaaaaaaaaaaaaaaaaaa1", "JeGr", "", 2)], rows


def t_parse_rows_header_mode_keeps_planned_stints_without_url():
    # In header mode a pre-planned stint, with a Stint label or a Streamer but no
    # URL yet, is a real stint slot. It is kept with an empty URL so the feed idles
    # until filled and the panel shows every planned stint. (#137)
    text = ("Stint,URL,Streamer\n"
            "Opening,UCaaaaaaaaaaaaaaaaaaaaa1,JeGr\n"   # live: has URL
            "Mid,,GT45\n"                                # planned: stint + streamer, no URL
            "Closing,,\n"                                # planned: stint label only
            ",,\n")                                      # spacer: nothing -> dropped
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("UCaaaaaaaaaaaaaaaaaaaaa1", "JeGr", "Opening", 2),
                    ("", "GT45", "Mid", 3),
                    ("", "", "Closing", 4)], rows


def t_parse_rows_header_mode_planned_streamer_only():
    # A row with only a Streamer (no stint label, no URL) still counts as a stint.
    text = "URL,Streamer,Stint\n,JeGr,\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("", "JeGr", "", 2)], rows


def t_parse_rows_reads_name_header_for_pov_tab():
    # The POV tab uses a 'name' column rather than 'streamer', and header mode reads
    # it into the row's name field so the relay can surface the POV name.
    text = "url,name\nhttps://www.youtube.com/watch?v=p,JeGr\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("https://www.youtube.com/watch?v=p", "JeGr", "", 2)], rows


def t_parse_rows_streamer_still_wins_over_name():
    # When both 'streamer' and 'name' headers exist, 'streamer' is the one read.
    text = ("url,streamer,name\n"
            "https://www.youtube.com/watch?v=p,RealStreamer,SomethingElse\n")
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("https://www.youtube.com/watch?v=p", "RealStreamer", "", 2)], rows


def t_parse_rows_header_mode_drops_invalid_url_keeps_planned():
    # A non-channel URL on an otherwise-planned row reads as not yet filled, so the
    # feed never serves junk and the row still shows.
    text = "Stint,URL,Streamer\nMid,not-a-url,GT45\n"
    rows = m.ScheduleSource._parse_rows(text)
    assert rows == [("", "GT45", "Mid", 2)], rows


def t_items_idle_on_planned_rows_without_url():
    # The feed URL list stays parallel to the rows, so a planned stint without a URL
    # is an empty slot the feed idles on rather than a hole in the indexing.
    import tempfile, os as _os
    text = "Stint,URL,Streamer\nOpening,UCaaaaaaaaaaaaaaaaaaaaa1,JeGr\nMid,,GT45\n"
    s = m.ScheduleSource("http://sched",
                         _os.path.join(tempfile.mkdtemp(), "cache.txt"), None)
    s.fetch = lambda timeout=15: m.ScheduleSource._parse_rows(text)
    assert s.refresh() is True
    assert s.get() == ["UCaaaaaaaaaaaaaaaaaaaaa1", ""]   # planned stint = idle slot


# Pending panel saves pinned in the source (spec 2026-10-06-async-panel-sheet-saves).

import pending_saves as _ps   # src/scripts is on sys.path once the relay module loaded


def _pinned_source(sheet_rows, target="schedule"):
    s = _sched_with_rows(sheet_rows)
    store = _ps.PendingSaves()
    s.attach_pending(store, target)
    return s, store


def t_pinned_value_survives_refresh():
    s, store = _pinned_source([("https://www.youtube.com/watch?v=old", "JeGr", "Stint 1", 2)])
    store.put("schedule", 2, {"url": "https://www.youtube.com/watch?v=new"})
    s.apply_pending()
    assert s.get() == ["https://www.youtube.com/watch?v=new"]
    assert s.refresh() is True                        # sheet still shows the old link
    assert s.get_rows() == [("https://www.youtube.com/watch?v=new", "JeGr", "Stint 1", 2)]
    assert s.sync_state(2) == ("saving", None)


def t_pinned_clear_survives_stale_refresh():
    s, store = _pinned_source([("https://www.youtube.com/watch?v=old", "JeGr", "Stint 1", 2)])
    store.put("schedule", 2, {"url": ""})
    s.apply_pending(); s.refresh()
    assert s.get_rows() == [("", "JeGr", "Stint 1", 2)]


def t_pinned_new_row_survives_refresh():
    s, store = _pinned_source([("https://www.youtube.com/watch?v=a", "JeGr", "Stint 1", 2)])
    store.put("schedule", 3, {"url": "https://www.youtube.com/watch?v=b",
                              "name": "GT45", "stint": "Stint 2"})
    s.apply_pending(); s.refresh()
    assert [r[3] for r in s.get_rows()] == [2, 3]


def t_confirmed_value_released_once_the_sheet_shows_it():
    s, store = _pinned_source([("https://www.youtube.com/watch?v=old", "JeGr", "", 2)])
    store.put("schedule", 2, {"url": "https://www.youtube.com/watch?v=new"})
    j = store.next_job(); store.done(j[0], j[1], j[3], ok=True)
    s.fetch = lambda timeout=15: [("https://www.youtube.com/watch?v=new", "JeGr", "", 2)]
    s.refresh()
    assert len(store) == 0 and s.sync_state(2) == (None, None)


def t_unattached_source_reports_no_sync_state():
    s = _sched_with_rows([("https://www.youtube.com/watch?v=a", "JeGr", "", 2)])
    assert s.sync_state(2) == (None, None)


# SetupControl.

OVERLAY_CSV = (",Stint,Intro,,,,,,,\n,Streamer,JeGr,,,,,,,\n"
               ",Session,Warmup,,,,,,,\n,Race Control,,,,,,,,\n")
CONFIG_CSV = ("Stints,Streamers,Session,Race Control,Flag,Teams,Brand Name\n"
              "Stint 1,JeGr,Qualifier,Formation Lap,Yellow Flag,T #1,Porsche\n"
              "Stint 2,GT45,Race,Final Lap,Safety Car,T #2,BMW\n")


def _hs_stub():
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    hs = m.HudSource("http://overlay", "http://config",
                     _os.path.join(d, "hud.cache.json"))
    hs._fetch = lambda url, timeout=10: OVERLAY_CSV if url == "http://overlay" else CONFIG_CSV
    hs.refresh()
    return hs


def _ctl(pushes, response=b'{"ok": true, "action": "%s", "v": 2}', pov_source=None):
    hs = _hs_stub()
    ctl = m.SetupControl("http://push", hs, pov_source=pov_source)
    ctl.autostart_worker = False       # tests run the save worker with drain_saves()
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return response % payload["action"].encode() if b"%s" in response else response
    m.post_webhook, orig = fake_post, m.post_webhook
    return ctl, hs, orig


def t_set_field_unknown_field_and_value():
    ctl = m.SetupControl("http://push", _hs_stub())
    assert "error" in ctl.set_field("nope", "x")
    assert "error" in ctl.set_field("streamer", "Not In Vocab")
    assert "error" in ctl.set_field("streamer", "")   # racecontrol/flag may clear; others can't


def t_set_field_requires_webhook():
    r = m.SetupControl(None, _hs_stub()).set_field("streamer", "GT45")
    assert "error" in r and "webhook" in r["error"]


def t_set_field_sets_override_and_pushes():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.set_field("streamer", "GT45", now=1000.0)
        assert r.get("ok") and r.get("pending")
        assert hs.data(now=1001.0)["streamer"] == "GT45"   # echo immediate
        ctl._push_setup("Streamer", "GT45")                # the thread body, run sync
        assert pushes[-1] == {"action": "setup", "fields": {"Streamer": "GT45"}}
        assert ctl.push_status == "ok"
    finally:
        m.post_webhook = orig


def t_a_retried_older_field_push_never_lands_after_a_newer_one():
    import threading
    landed, raise_failed, lower_queued = [], threading.Event(), threading.Event()
    ctl = m.SetupControl("http://push", _hs_stub())
    def post(url, payload, timeout=10):
        value = payload["fields"]["Race Control"]
        if value == "RED FLAG" and not raise_failed.is_set():
            raise_failed.set()
            lower_queued.wait(5)
            raise OSError("transient")
        landed.append(value)
        return b'{"ok": true, "action": "setup", "v": 2}'
    orig, m.post_webhook = m.post_webhook, post
    before = set(threading.enumerate())
    try:
        ctl.hud.vocab = lambda: {"racecontrol": ["RED FLAG"]}
        assert ctl.set_field("racecontrol", "RED FLAG").get("ok")
        assert raise_failed.wait(5), "the raise push started"
        assert ctl.set_field("racecontrol", "").get("ok")
        lower_queued.set()
        for t in set(threading.enumerate()) - before:
            t.join(5)
    finally:
        m.post_webhook = orig
    assert landed and landed[-1] == "", f"the lower is the last value the Sheet gets: {landed}"
    assert "RED FLAG" not in landed, f"the superseded raise is dropped, not retried: {landed}"
    assert ctl.push_status != "failed", "a dropped push is no failed push"


def t_a_push_that_raises_never_stops_the_fields_later_pushes():
    import threading
    ctl = m.SetupControl("http://push", _hs_stub())
    ctl.hud.vocab = lambda: {"racecontrol": ["RED FLAG"]}
    pushed, orig = [], ctl._push_setup
    def push(header, value, superseded=None):
        if not pushed:
            pushed.append("boom")
            raise RuntimeError("unexpected")
        pushed.append(value)
    ctl._push_setup = push
    before = set(threading.enumerate())
    assert ctl.set_field("racecontrol", "RED FLAG").get("ok")
    for t in set(threading.enumerate()) - before:
        t.join(5)
    assert ctl.set_field("racecontrol", "").get("ok")
    for t in set(threading.enumerate()) - before:
        t.join(5)
    ctl._push_setup = orig
    assert pushed == ["boom", ""], f"the field pushes again after a push raised: {pushed}"


def t_a_superseded_push_stops_before_its_next_attempt():
    posts = []
    def post(url, payload, timeout=10):
        posts.append(payload)
        raise OSError("down")
    ok, err, _b = m.push_webhook_retrying("http://push", {"action": "setup"}, "setup",
                                         post=post, sleep=lambda s: None, rand=lambda: 0.0,
                                         superseded=lambda: len(posts) >= 1)
    assert (ok, err, len(posts)) == (False, m.WEBHOOK_SUPERSEDED, 1), (ok, err, posts)


def t_clear_racecontrol_allowed():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.set_field("racecontrol", "", now=1000.0)
        assert r.get("ok")
        ctl._push_setup("Race Control", "")
        assert pushes[-1]["fields"] == {"Race Control": ""}
    finally:
        m.post_webhook = orig


def t_clear_flag_allowed():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.set_field("flag", "", now=1000.0)
        assert r.get("ok")
        ctl._push_setup("Flag", "")
        assert pushes[-1]["fields"] == {"Flag": ""}
    finally:
        m.post_webhook = orig

def t_set_flag_validates_against_vocab():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert ctl.set_field("flag", "Safety Car", now=1000.0).get("ok")
        assert hs.data(now=1001.0)["flag"] == "Safety Car"      # optimistic echo
        assert "error" in ctl.set_field("flag", "Not A Flag")   # not in vocab
    finally:
        m.post_webhook = orig


def t_v1_script_reported_outdated():
    pushes = []
    ctl, hs, orig = _ctl(pushes, response=b'{"ok": true}')   # no action echo
    try:
        ctl._push_setup("Streamer", "GT45")
        assert ctl.push_status == "failed"
        assert "outdated" in ctl.last_error
    finally:
        m.post_webhook = orig


def t_schedule_set_validates_and_pushes():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.schedule_set("x", url="https://youtu.be/a")
        assert "error" in ctl.schedule_set(0, url="https://youtu.be/a")
        assert "error" in ctl.schedule_set(1, url="not a url")
        r = ctl.schedule_set(2, url="https://www.youtube.com/watch?v=x", name="JeGr")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1] == {"action": "schedule", "row": 2,
                              "url": "https://www.youtube.com/watch?v=x", "name": "JeGr"}
    finally:
        m.post_webhook = orig


def t_schedule_set_validates_streamer_and_stint_vocab():
    # Streamer and Stint are vocabulary-constrained like the Setup fields, so an
    # off-vocab value is rejected before any webhook call.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.schedule_set(2, name="Nobody")          # not a streamer
        assert "error" in ctl.schedule_set(2, stint="Made Up Stint")   # not a stint
        assert pushes == []                                            # rejected pre-push
        r = ctl.schedule_set(2, url="https://www.youtube.com/watch?v=x",
                             name="GT45", stint="Stint 2")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1] == {"action": "schedule", "row": 2,
                              "url": "https://www.youtube.com/watch?v=x",
                              "name": "GT45", "stint": "Stint 2"}
    finally:
        m.post_webhook = orig


def t_schedule_set_clear_reflects_in_source():
    # A panel CLEAR URL writes the sheet and updates the in-memory schedule at once,
    # keeping name and stint, so no consumer shows the stale link for a poll.
    pushes = []
    hs = _hs_stub()
    s = _sched_with_rows([("https://www.youtube.com/watch?v=x", "JeGr", "Stint 1", 2)])
    ctl = m.SetupControl("http://push", hs, schedule_source=s)
    ctl.autostart_worker = False

    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "schedule", "v": 2}'
    m.post_webhook, orig = fake_post, m.post_webhook
    try:
        r = ctl.schedule_set(2, url="", name="JeGr", stint="Stint 1")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1]["url"] == ""                       # cleared in the sheet
        assert s.get_rows() == [("", "JeGr", "Stint 1", 2)]  # and live in memory
    finally:
        m.post_webhook = orig


def t_schedule_set_accepts_local_but_pov_does_not():
    # The director may point a stint at the capture card with `local:`, while the
    # POV stays remote-only. The token is written normalised. (#592)
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.schedule_set(2, url=" Local: ")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1] == {"action": "schedule", "row": 2, "url": "local:"}
        assert "error" in ctl.pov_set("local:")
    finally:
        m.post_webhook = orig

def t_pov_set_pushes():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.pov_set("nonsense")
        r = ctl.pov_set("https://www.youtube.com/watch?v=p")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1] == {"action": "pov", "url": "https://www.youtube.com/watch?v=p"}
    finally:
        m.post_webhook = orig


def t_pov_set_with_name_pushes_clamped():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.pov_set("https://www.youtube.com/watch?v=p", "A Very Long Driver Name Here")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1] == {"action": "pov",
                              "url": "https://www.youtube.com/watch?v=p",
                              "name": "A Very Long Driver N"}    # clamped to 20 chars
        assert len(pushes[-1]["name"]) == 20
    finally:
        m.post_webhook = orig


def t_pov_set_without_a_url_keeps_the_sheets_url():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.pov_set(None), "a save without any field is refused"
        assert ctl.pov_set(None, "Driver").get("ok")
        ctl.drain_saves()
        assert pushes[-1] == {"action": "pov", "name": "Driver"}, f"only the name is written: {pushes[-1]}"
        assert ctl.pov_set("").get("ok")
        ctl.drain_saves()
        assert pushes[-1]["url"] == "", f"an empty url still clears the cell: {pushes[-1]}"
        assert "error" in ctl.pov_set(None, 7), "a name that is no text is refused"
    finally:
        m.post_webhook = orig


def t_pov_set_empty_name_clears():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.pov_set("https://www.youtube.com/watch?v=p", "")
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1]["name"] == ""                           # explicit clear
    finally:
        m.post_webhook = orig


def t_setup_data_shape():
    ctl = m.SetupControl(None, _hs_stub())
    d = ctl.data()
    # Scalar fields are still present and correct (team slots add p1/p2/p3 too).
    assert d["fields"]["stint"] == "Intro"
    assert d["fields"]["streamer"] == "JeGr"
    assert d["fields"]["session"] == "Warmup"
    assert d["fields"]["racecontrol"] == ""
    assert d["options"]["racecontrol"] == ["Formation Lap", "Final Lap"]
    assert d["fields"]["flag"] == ""
    assert d["options"]["flag"] == ["Yellow Flag", "Safety Car"]
    assert d["pending"] == [] and d["push"] == "disabled"


def t_schedule_set_rejects_bool_float_and_noop():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.schedule_set(True, url="https://youtu.be/a")
        assert "error" in ctl.schedule_set(2.9, url="https://youtu.be/a")
        assert "error" in ctl.schedule_set(1)          # nothing to write
        assert "error" in ctl.schedule_set(1, url=42)
        assert "error" in ctl.schedule_set(1, name=42)
        assert "error" in ctl.pov_set(42)
        assert pushes == []                            # no webhook call on any error
    finally:
        m.post_webhook = orig


def t_push_failure_keeps_override_until_ttl():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    _base, m.WEBHOOK_RETRY_BASE_S = m.WEBHOOK_RETRY_BASE_S, 0.0
    try:
        def boom(url, payload, timeout=10):
            raise OSError("down")
        m.post_webhook = boom
        ctl.set_field("streamer", "GT45", now=1000.0)
        ctl._push_setup("Streamer", "GT45")            # thread body, run sync
        assert ctl.push_status == "failed"
        assert hs.data(now=1005.0)["streamer"] == "GT45"   # override retained
        assert hs.data(now=1000.0 + m.OVERRIDE_TTL + 1)["streamer"] == "JeGr"  # sheet truth after TTL
    finally:
        m.post_webhook = orig
        m.WEBHOOK_RETRY_BASE_S = _base


# Endpoint routing, against a real server on an ephemeral port.

def _client(setup_ctl, next_result=None, rows=None, live_idx=0, qual_rows=None):
    import json as _json, threading as _t, urllib.error
    from urllib.request import urlopen, Request

    class _StubFeed:
        def __init__(self, idx): self.idx = idx

    class _StubSource:
        def __init__(self, rows): self._rows = rows
        def get_rows(self): return list(self._rows)
        def health(self): return {"count": len(self._rows),
                                  "last_ok_age_s": 0.0, "last_error": None}

    class _StubRelay:
        def __init__(self):
            # Simulate a header at line 1: physical sheet rows are 2 and 3.
            self.race_source = _StubSource(rows if rows is not None else
                                           [("https://www.youtube.com/watch?v=a", "Alpha", "", 2),
                                            ("UCLA_DiR1FfKNvjuUpBHmylQ", "Beta", "", 3)])
            self.qual_source = _StubSource(qual_rows) if qual_rows is not None else None
            self.mode = "race"
            self.feeds = {"A": _StubFeed(0), "B": _StubFeed(1)}
        @property
        def source(self):
            return (self.qual_source if (self.mode == "qualifying" and self.qual_source)
                    else self.race_source)
        def status(self): return {"schedule_len": 2, "mode": self.mode, "feeds": {}}
        def next_auto(self): return dict(next_result or {"obs_cut": False})
        def set_stint(self, n): return self.status()
        def set_mode(self, mode):
            if mode not in ("race", "qualifying"):
                return {"error": f"unknown mode: {mode!r}"}
            if mode == "qualifying" and not self.qual_source:
                return {"error": "qualifying disabled"}
            self.mode = mode
            return self.status()
        def live_schedule_row(self):
            return m.live_schedule_row(self.source.get_rows(), live_idx)

    handler = m.make_handler(_StubRelay(), setup_ctl=setup_ctl)
    srv = m.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    _t.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def _read(req):
        # An error endpoint answers with a JSON body too, so read it either way.
        try:
            with urlopen(req, timeout=5) as r:
                return _json.loads(r.read())
        except urllib.error.HTTPError as e:
            return _json.loads(e.read())

    def get(path):
        return _read(base + path)

    def post(path, body):
        return _read(Request(base + path, data=_json.dumps(body).encode(),
                             headers={"Content-Type": "application/json"},
                             method="POST"))

    return srv, get, post


def t_endpoints_setup_data_and_set():
    ctl = m.SetupControl(None, _hs_stub())   # push disabled -> set errors cleanly
    srv, get, post = _client(ctl)
    try:
        d = get("/setup/data")
        assert d["fields"]["streamer"] == "JeGr" and d["push"] == "disabled"
        r = get("/setup/set/streamer/GT45")
        assert "webhook not configured" in r["error"]
        r = get("/setup/clear/racecontrol")
        assert "webhook not configured" in r["error"]
        assert "error" in get("/setup/bogus")
    finally:
        srv.shutdown()


def t_endpoints_setup_set_urlencoded_value():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    srv, get, post = _client(ctl)
    try:
        r = get("/setup/set/racecontrol/Formation%20Lap")
        assert r.get("ok") and r["value"] == "Formation Lap", r
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_clears_racecontrol_on_cut():
    # On a one-button handover /next cuts OBS back to Stint with no STINT macro
    # press following, so the relay clears Race Control itself.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    srv, get, post = _client(ctl, next_result={"obs_cut": True})
    try:
        assert get("/setup/set/racecontrol/Formation%20Lap").get("ok")
        assert hs.data()["raceControl"] == "Formation Lap"   # set before the handover
        r = get("/next")
        assert r.get("obs_cut") is True
        assert hs.data()["raceControl"] == ""                # handover cleared it
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_keeps_racecontrol_without_cut():
    # Without a real cut, the incoming feed is not serving and Race Control stays.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    srv, get, post = _client(ctl, next_result={"obs_cut": False})
    try:
        assert get("/setup/set/racecontrol/Formation%20Lap").get("ok")
        r = get("/next")
        assert r.get("obs_cut") is False
        assert hs.data()["raceControl"] == "Formation Lap"   # untouched
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_keeps_flag_on_cut():
    # A track condition outlives a commentator handover, so a cut does not clear it.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    srv, get, post = _client(ctl, next_result={"obs_cut": True})
    try:
        assert get("/setup/set/flag/Safety%20Car").get("ok")
        assert hs.data()["flag"] == "Safety Car"
        get("/next")
        assert hs.data()["flag"] == "Safety Car"   # still set after the cut
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_writes_schedule_streamer_and_stint_on_cut():
    # On a real cut the HUD follows the on-air stint's Streamer and Stint label from
    # the Schedule, through the async-optimistic set_field path. (#112)
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    live = [("https://www.youtube.com/watch?v=a", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, next_result={"obs_cut": True}, rows=live, live_idx=0)
    try:
        r = get("/next")
        assert r.get("obs_cut") is True
        assert hs.data()["streamer"] == "GT45"     # optimistic echo from the schedule row
        assert hs.data()["stint"] == "Stint 2"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_skips_off_vocab_schedule_values():
    # A schedule streamer or stint outside the Configuration vocab is rejected by
    # set_field and skipped, so the HUD keeps its prior value.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    assert hs.data()["streamer"] == "JeGr"          # baseline from OVERLAY_CSV
    live = [("https://www.youtube.com/watch?v=a", "Nobody", "Made Up", 2)]
    srv, get, post = _client(ctl, next_result={"obs_cut": True}, rows=live, live_idx=0)
    try:
        assert get("/next").get("obs_cut") is True
        assert hs.data()["streamer"] == "JeGr"      # unchanged: off-vocab skipped
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_no_write_without_cut():
    # Without a real cut there is no schedule-driven HUD write, since the new feed
    # is not on air yet.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    live = [("https://www.youtube.com/watch?v=a", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, next_result={"obs_cut": False}, rows=live, live_idx=0)
    try:
        assert get("/next").get("obs_cut") is False
        assert hs.data()["streamer"] == "JeGr"      # untouched
        assert hs.data()["stint"] == "Intro"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_next_handover_writes_schedule_on_continuation_without_cut():
    # A same-URL back-to-back continuation does not cut OBS, but the display stint
    # still advances, so the HUD label follows it. The gate is
    # should_push_live_schedule, not obs_cut alone.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    live = [("https://www.youtube.com/watch?v=a", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, next_result={"continuation": True, "obs_cut": False},
                             rows=live, live_idx=0)
    try:
        r = get("/next")
        assert r.get("continuation") is True and r.get("obs_cut") is False
        assert hs.data()["streamer"] == "GT45"     # optimistic echo from the schedule row
        assert hs.data()["stint"] == "Stint 2"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_set_stint_writes_schedule_streamer_and_stint():
    # A producer takeover via /set/stint puts a fresh stint on air, so it does the
    # same auto-write as /next, unconditionally: the director picks the scene.
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    live = [("https://www.youtube.com/watch?v=a", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, rows=live, live_idx=0)
    try:
        get("/set/stint/1")
        assert hs.data()["streamer"] == "GT45"
        assert hs.data()["stint"] == "Stint 2"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_endpoints_qualifying_data():
    ctl = m.SetupControl(None, _hs_stub())
    qrows = [("https://www.youtube.com/watch?v=q", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, qual_rows=qrows)
    try:
        d = get("/qualifying/data")
        assert d["available"] is True and d["mode"] == "race"
        assert d["rows"][0] == {"row": 1, "sheetRow": 2,
                                "url": "https://www.youtube.com/watch?v=q",
                                "name": "GT45", "stint": "Stint 2", "live": None,
                                "class": "", "entrants": "", "error": None}
    finally:
        srv.shutdown()


def t_endpoints_qualifying_data_unavailable():
    ctl = m.SetupControl(None, _hs_stub())
    srv, get, post = _client(ctl)                 # no qual_rows -> qual_source None
    try:
        d = get("/qualifying/data")
        assert d["available"] is False and d["rows"] == []
    finally:
        srv.shutdown()


def t_endpoint_mode_switch_writes_qualifying_hud():
    # GET /mode/qualifying switches the active schedule and auto-fills the HUD
    # Streamer and Stint from the now-on-air qualifying row. (#112)
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    qrows = [("https://www.youtube.com/watch?v=q", "GT45", "Stint 2", 2)]
    srv, get, post = _client(ctl, qual_rows=qrows, live_idx=0)
    try:
        r = get("/mode/qualifying")
        assert r.get("mode") == "qualifying"
        assert hs.data()["streamer"] == "GT45"
        assert hs.data()["stint"] == "Stint 2"
        assert get("/mode/race").get("mode") == "race"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_endpoint_mode_qualifying_unavailable():
    ctl = m.SetupControl(None, _hs_stub())
    srv, get, post = _client(ctl)                 # no qual_source
    try:
        assert "error" in get("/mode/qualifying")
        assert "error" in get("/mode/bogus")
    finally:
        srv.shutdown()


def t_endpoints_qualifying_set_post():
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    srv, get, post = _client(ctl, qual_rows=[])
    try:
        r = post("/qualifying/set", {"row": 2, "url": "https://youtu.be/q",
                                     "name": "JeGr", "stint": "Stint 1"})
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1]["tab"] == "Qualifying"
        assert pushes[-1]["stint"] == "Stint 1"
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_endpoints_schedule_data_marks_live():
    ctl = m.SetupControl(None, _hs_stub())
    srv, get, post = _client(ctl)
    try:
        d = get("/schedule/data")
        assert d["rows"][0] == {"row": 1, "sheetRow": 2,
                                "url": "https://www.youtube.com/watch?v=a",
                                "name": "Alpha", "stint": "", "live": "A"}
        assert d["rows"][1]["live"] == "B"
        assert d["rows"][1]["sheetRow"] == 3
    finally:
        srv.shutdown()


def t_endpoints_post_writes():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    srv, get, post = _client(ctl)
    try:
        r = post("/schedule/set", {"row": 1, "url": "https://youtu.be/x",
                                   "name": "JeGr", "stint": "Stint 1"})
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1]["action"] == "schedule"
        assert pushes[-1]["stint"] == "Stint 1"
        r = post("/pov/set", {"url": "https://youtu.be/p"})
        assert r.get("ok"), r
        ctl.drain_saves()
        assert pushes[-1]["action"] == "pov"
        assert "error" in post("/pov/bogus", {})
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_endpoints_post_rejects_bad_json():
    import urllib.error
    from urllib.request import urlopen, Request
    ctl = m.SetupControl(None, _hs_stub())
    srv, get, post = _client(ctl)
    try:
        req = Request(f"http://127.0.0.1:{srv.server_address[1]}/pov/set",
                      data=b"not json", method="POST")
        try:
            urlopen(req, timeout=5)
            raise AssertionError("expected HTTP 400")
        except urllib.error.HTTPError as e:
            assert e.code == 400
    finally:
        srv.shutdown()


def t_inject_row_adds_link_before_poll():
    s = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_x.cache"),
                         local_fallback=None)
    s.items = ["s1"]; s.rows = [("s1", "Ann", "", 1)]
    assert s.inject_row(2, "https://www.youtube.com/watch?v=abc", "Ben", "Stint 2") is True
    assert s.get() == ["s1", "https://www.youtube.com/watch?v=abc"]
    assert s.get_rows()[1] == ("https://www.youtube.com/watch?v=abc", "Ben", "Stint 2", 2)


def t_inject_row_replaces_same_physical_row():
    s = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_x.cache"),
                         local_fallback=None)
    s.items = ["s1", "old"]; s.rows = [("s1", "Ann", "", 1), ("old", "X", "", 2)]
    s.inject_row(2, "UC1234567890123456789012", "New")
    assert s.get() == ["s1", "UC1234567890123456789012"]


def t_inject_row_empty_url_with_name_is_a_clear():
    # An empty URL is a valid clear when a name or stint is present, since the slot
    # survives as a planned stint. Only a non-empty non-channel URL is junk.
    s = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_x.cache"),
                         local_fallback=None)
    s.items = ["s1"]; s.rows = [("s1", "Ann", "", 1)]
    assert s.inject_row(2, "", "Ben") is True
    assert s.get_rows()[-1] == ("", "Ben", "", 2)          # planned stint, url cleared
    assert s.inject_row(1, "not-a-channel", "Ann") is False  # junk url rejected
    assert s.get()[0] == "s1"                                # row 1 left untouched


def t_schedule_set_injects_on_success():
    src = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_y.cache"),
                           local_fallback=None)
    src.items = ["s1"]; src.rows = [("s1", "Ann", "", 1)]
    ctl = m.SetupControl(push_url="https://example.test/push", hud_source=None,
                         schedule_source=src)
    ctl.autostart_worker = False
    ctl._save_push = lambda payload, expected_action: (True, None)   # stub the webhook
    out = ctl.schedule_set(2, "https://www.youtube.com/watch?v=abc", "Ben")
    assert out.get("ok") is True
    assert src.get() == ["s1", "https://www.youtube.com/watch?v=abc"]   # available immediately


def t_schedule_set_keeps_value_when_push_fails():
    src = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_z.cache"),
                           local_fallback=None)
    src.items = ["s1"]; src.rows = [("s1", "Ann", "", 1)]
    ctl = m.SetupControl(push_url="https://example.test/push", hud_source=None,
                         schedule_source=src)
    ctl.autostart_worker = False
    ctl._save_push = lambda payload, expected_action: (False, "boom")
    out = ctl.schedule_set(2, "https://www.youtube.com/watch?v=abc", "Ben")
    ctl.drain_saves()
    assert out.get("pending"), out
    assert src.get() == ["s1", "https://www.youtube.com/watch?v=abc"]   # kept in relay
    assert src.sync_state(2) == ("local", "boom")


# Qualifying: a separate tab, its own source, Feed A. (#124)

def _qctl(pushes):
    """A SetupControl wired with BOTH a race schedule source and a qualifying
    source, plus the vocab HUD stub."""
    hs = _hs_stub()
    qsrc = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_q.cache"),
                            local_fallback=None)
    qsrc.items = []; qsrc.rows = []
    ssrc = m.ScheduleSource(csv_url=None, cache_path=os.path.join(HERE, "_s.cache"),
                            local_fallback=None)
    ssrc.items = []; ssrc.rows = []
    ctl = m.SetupControl("http://push", hs, schedule_source=ssrc, qual_source=qsrc)
    ctl.autostart_worker = False       # tests run the save worker with drain_saves()
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "schedule", "v": 4}'
    m.post_webhook, orig = fake_post, m.post_webhook
    return ctl, qsrc, ssrc, orig


def t_qualifying_set_targets_qualifying_tab_and_injects_qual_source():
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    try:
        r = ctl.qualifying_set(2, url="https://www.youtube.com/watch?v=q",
                               name="GT45", stint="Stint 2")
        assert r.get("ok"), r
        # The webhook payload carries the Qualifying tab target and the action.
        ctl.drain_saves()
        assert pushes[-1] == {"action": "schedule", "row": 2, "tab": "Qualifying",
                              "url": "https://www.youtube.com/watch?v=q",
                              "name": "GT45", "stint": "Stint 2"}
        # The optimistic echo lands in the qualifying source, not the race schedule.
        assert qsrc.get() == ["https://www.youtube.com/watch?v=q"]
        assert ssrc.get() == []
    finally:
        m.post_webhook = orig


def t_a_qualifying_row_added_below_the_last_joins_the_plan():
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    try:
        qsrc.rows = [("https://www.youtube.com/watch?v=q", "GT45", "Stint 2", 2)]
        r = ctl.qualifying_set(3, url="", name="GT45", stint="Stint 2")
        assert r.get("ok"), r
        assert [l for _u, _n, _s, l in qsrc.get_rows()] == [2, 3], \
            f"ADD ROW appends a qualifying row like the race editor's: {qsrc.get_rows()}"
        ctl.drain_saves()
        assert pushes[-1]["row"] == 3 and pushes[-1]["tab"] == "Qualifying", pushes[-1]
    finally:
        m.post_webhook = orig


def t_qualifying_set_validates_vocab():
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    try:
        assert "error" in ctl.qualifying_set(2, name="Nobody")          # off-vocab streamer
        assert "error" in ctl.qualifying_set(2, stint="Made Up")         # off-vocab stint
        assert pushes == []
    finally:
        m.post_webhook = orig


def t_schedule_set_has_no_tab_key():
    # The race schedule_set carries no tab, so it writes the default Schedule tab.
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    try:
        ctl.schedule_set(2, url="https://www.youtube.com/watch?v=x", name="JeGr")
        ctl.drain_saves()
        assert "tab" not in pushes[-1]
    finally:
        m.post_webhook = orig


TEAM_OVERLAY_CSV = (",Teams P1,Old A,,\n,Teams P2,Old B,,\n,Teams P3,,,\n")
TEAM_CONFIG_CSV = ("Teams,Number,Brand Name\n"
                   "OVO eSports,111,Porsche\nFeel Good,303,BMW\n")

def _team_ctl(pushes):
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    hs = m.HudSource("http://overlay", "http://config", _os.path.join(d, "h.json"))
    hs._fetch = lambda url, timeout=10: TEAM_OVERLAY_CSV if url == "http://overlay" else TEAM_CONFIG_CSV
    hs.refresh()
    ctl = m.SetupControl("http://push", hs)
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "teams", "v": 2}'
    m.post_webhook, orig = fake_post, m.post_webhook
    return ctl, hs, orig

def t_set_team_validates_vocab():
    ctl, hs, orig = _team_ctl([])
    try:
        assert "error" in ctl.set_team("p1", "Not A Team")   # not in roster
        assert "error" in ctl.set_team("p9", "OVO eSports")   # bad slot
    finally:
        m.post_webhook = orig

def t_set_team_echo_and_push():
    pushes = []
    ctl, hs, orig = _team_ctl(pushes)
    try:
        r = ctl.set_team("p1", "OVO eSports", now=1000.0)
        assert r.get("ok") and r.get("pending")
        assert hs.data(now=1001.0)["teams"][0]["name"] == "OVO eSports"
        assert hs.data(now=1001.0)["teams"][0]["number"] == "111"
        ctl._push_team(1, "OVO eSports")                      # thread body, run sync
        assert pushes[-1] == {"action": "teams", "slot": 1, "name": "OVO eSports"}
        assert ctl.push_status == "ok"
    finally:
        m.post_webhook = orig

TEAM_CONFIG_CSV_EMBEDDED = ("Teams,Brand Name\n"
                            "OVO eSports #111,Porsche\nFeel Good #303,BMW\n")

def _team_ctl_embedded(pushes):
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    hs = m.HudSource("http://overlay", "http://config", _os.path.join(d, "h.json"))
    hs._fetch = lambda url, timeout=10: (TEAM_OVERLAY_CSV if url == "http://overlay"
                                         else TEAM_CONFIG_CSV_EMBEDDED)
    hs.refresh()
    ctl = m.SetupControl("http://push", hs)
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "teams", "v": 2}'
    m.post_webhook, orig = fake_post, m.post_webhook
    return ctl, hs, orig

def t_push_team_sends_verbatim_label_with_number():
    # The panel offers the stripped name, and the relay writes the verbatim '#NNN'
    # label the Setup dropdown lists.
    pushes = []
    ctl, hs, orig = _team_ctl_embedded(pushes)
    try:
        assert hs.full_team_name("OVO eSports") == "OVO eSports #111"
        ctl._push_team(1, "OVO eSports")
        assert pushes[-1] == {"action": "teams", "slot": 1, "name": "OVO eSports #111"}
    finally:
        m.post_webhook = orig

def t_full_team_name_falls_back_for_unknown_team():
    ctl, hs, orig = _team_ctl_embedded([])
    try:
        assert hs.full_team_name("Mystery Crew") == "Mystery Crew", \
            "an unknown team returns the given name, stripped, never a KeyError"
    finally:
        m.post_webhook = orig

TEAM_CONFIG_CSV_DUP = ("Teams,Brand Name\n"
                       "Track Design Racing #2,Ferrari\n"
                       "Track Design Racing #4,AMG\n")

def _team_ctl_dup(pushes, overlay):
    import tempfile, os as _os
    d = tempfile.mkdtemp()
    hs = m.HudSource("http://overlay", "http://config", _os.path.join(d, "h.json"))
    hs._fetch = lambda url, timeout=10: (overlay if url == "http://overlay"
                                         else TEAM_CONFIG_CSV_DUP)
    hs.refresh()
    ctl = m.SetupControl("http://push", hs)
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "teams", "v": 2}'
    m.post_webhook, orig = fake_post, m.post_webhook
    return ctl, hs, orig

def t_setup_data_keeps_duplicate_team_numbers_in_dropdown():
    # Two cars of one team differ only by number, so the dropdown must keep both
    # verbatim options, and the slot value must be the verbatim label for the
    # <select> to select it.
    pushes = []
    ctl, hs, orig = _team_ctl_dup(
        pushes, ",Teams P1,Track Design Racing #4,,\n,Teams P2,,,\n,Teams P3,,,\n")
    try:
        d = ctl.data()
        assert d["options"]["p1"] == ["Track Design Racing #2",
                                      "Track Design Racing #4"], d["options"]["p1"]
        assert d["fields"]["p1"] == "Track Design Racing #4", d["fields"]["p1"]
    finally:
        m.post_webhook = orig

def t_set_team_distinct_cars_write_distinct_verbatim_labels():
    # Both same-name cars are assignable; each writes its OWN verbatim '#NNN'.
    pushes = []
    ctl, hs, orig = _team_ctl_dup(
        pushes, ",Teams P1,,,\n,Teams P2,,,\n,Teams P3,,,\n")
    try:
        assert ctl.set_team("p1", "Track Design Racing #2", now=1000.0).get("ok")
        assert ctl.set_team("p2", "Track Design Racing #4", now=1000.0).get("ok")
        assert hs.data(now=1001.0)["teams"][0]["number"] == "2"
        assert hs.data(now=1001.0)["teams"][1]["number"] == "4"
        ctl._push_team(1, "Track Design Racing #2")
        ctl._push_team(2, "Track Design Racing #4")
        assert pushes[-2] == {"action": "teams", "slot": 1, "name": "Track Design Racing #2"}
        assert pushes[-1] == {"action": "teams", "slot": 2, "name": "Track Design Racing #4"}
    finally:
        m.post_webhook = orig

def t_setup_data_includes_teams():
    ctl, hs, orig = _team_ctl([])
    try:
        d = ctl.data()
        assert d["options"]["p1"] == ["OVO eSports", "Feel Good"]
        assert d["fields"]["p1"] == "Old A" and d["fields"]["p2"] == "Old B"
        assert "p1" in d["options"] and "p2" in d["options"] and "p3" in d["options"]
    finally:
        m.post_webhook = orig


def t_endpoint_setup_team_sets_slot():
    ctl, hs, orig = _team_ctl([])
    srv, get, post = _client(ctl)
    try:
        r = get("/setup/team/p1/OVO%20eSports")
        assert r.get("ok") and r.get("slot") == "p1" and r.get("value") == "OVO eSports", r
        d = get("/setup/data")                       # optimistic echo visible in slot p1
        assert d["fields"]["p1"] == "OVO eSports", d
    finally:
        srv.shutdown(); m.post_webhook = orig


def t_set_teams_override_atomic_present():
    # All given slot overrides are visible after a single batch call.
    _ctl_unused, hs, orig = _team_ctl([])
    try:
        hs.set_teams_override({0: hs.resolve_team("OVO eSports"),
                               2: hs.resolve_team("Feel Good")}, now=1000.0)
        assert hs.team_pending(now=1001.0) == {0, 2}
        d = hs.data(now=1001.0)
        assert d["teams"][0]["name"] == "OVO eSports"
        assert d["teams"][2]["name"] == "Feel Good"
    finally:
        m.post_webhook = orig


def t_set_teams_validates_all_or_nothing():
    pushes = []
    ctl, hs, orig = _team_ctl(pushes)
    try:
        # One bad value in the batch applies nothing and writes nothing.
        r = ctl.set_teams({"p1": "OVO eSports", "p2": "Not A Team"}, now=1000.0)
        assert "error" in r
        assert hs.team_pending(now=1001.0) == set()
        assert pushes == []
        assert "error" in ctl.set_teams({"p9": "OVO eSports"})   # bad slot key
        assert "error" in ctl.set_teams(None)                    # not a dict
    finally:
        m.post_webhook = orig


def t_set_teams_atomic_echo_and_pushes():
    pushes = []
    ctl, hs, orig = _team_ctl(pushes)
    try:
        r = ctl.set_teams({"p1": "OVO eSports", "p2": "Feel Good",
                           "p3": "OVO eSports"}, now=1000.0)
        assert r.get("ok") and r.get("pending"), r
        assert hs.team_pending(now=1001.0) == {0, 1, 2}          # all three atomic
        d = hs.data(now=1001.0)
        assert [t["name"] for t in d["teams"][:3]] == \
            ["OVO eSports", "Feel Good", "OVO eSports"]
        ctl._push_teams([(1, "OVO eSports"), (2, "Feel Good"),
                         (3, "OVO eSports")])                    # thread body, run sync
        assert {"action": "teams", "slot": 1, "name": "OVO eSports"} in pushes
        assert {"action": "teams", "slot": 2, "name": "Feel Good"} in pushes
        assert {"action": "teams", "slot": 3, "name": "OVO eSports"} in pushes
        assert ctl.push_status == "ok"
    finally:
        m.post_webhook = orig


def t_push_teams_partial_failure_marks_failed():
    # A later slot's success must not mask an earlier slot's failed Sheet write, or
    # the panel reads "sheet sync OK" while that slot reverts after the TTL.
    pushes = []
    ctl, hs, orig = _team_ctl(pushes)
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        if payload.get("slot") == 1:                 # slot 1 fails, 2 & 3 succeed
            return b'{"ok": false, "error": "boom"}'
        return b'{"ok": true, "action": "teams", "v": 2}'
    m.post_webhook = fake_post
    try:
        ctl._push_teams([(1, "OVO eSports"), (2, "Feel Good"), (3, "OVO eSports")])
        assert ctl.push_status == "failed", ctl.push_status
        assert ctl.last_error                          # carries the first failure
    finally:
        m.post_webhook = orig


def t_endpoints_setup_teams_post():
    pushes = []
    ctl, hs, orig = _team_ctl(pushes)
    srv, get, post = _client(ctl)
    try:
        r = post("/setup/teams", {"teams": {"p1": "OVO eSports",
                                            "p2": "Feel Good", "p3": "OVO eSports"}})
        assert r.get("ok") and r.get("pending"), r
        assert hs.team_pending() == {0, 1, 2}
        assert "error" in post("/setup/teams", {"teams": {"p1": "Not A Team"}})
    finally:
        srv.shutdown(); m.post_webhook = orig


# The is_channel host allow-list and the argv separators.

def t_is_channel_accepts_youtube_and_twitch():
    for good in ("https://www.youtube.com/watch?v=abc",
                 "https://youtu.be/abc",
                 "http://youtube.com/watch?v=abc",
                 "https://m.youtube.com/watch?v=abc",
                 "https://www.twitch.tv/somechannel",
                 "https://twitch.tv/somechannel",
                 "UCabcdefghijklmnopqrstuv"):
        assert m.is_channel(good), good


def t_is_channel_rejects_ssrf_and_flags():
    for bad in ("http://169.254.169.254/latest/meta-data/",
                "http://localhost:8088/status",
                "http://127.0.0.1/x",
                "http://192.168.1.10/x",
                "file:///etc/passwd",
                "https://youtube.com.evil.com/x",      # suffix trick
                "https://youtube.com@evil.com/x",       # userinfo trick -> host is evil.com
                "--config-location=/tmp/x",             # yt-dlp flag injection
                "ftp://youtube.com/x",
                "", "   "):
        assert not m.is_channel(bad), bad


def t_ytdlp_resolve_cmd_separates_url():
    cmd = m.ytdlp_resolve_cmd("https://youtu.be/AAA", None)
    assert cmd[-2:] == ["--", "https://youtu.be/AAA"], cmd
    assert "--cookies" not in cmd
    cmd2 = m.ytdlp_resolve_cmd("https://youtu.be/AAA", "/c/cookies.txt")
    assert cmd2[-2:] == ["--", "https://youtu.be/AAA"], cmd2
    assert cmd2.index("--cookies") < cmd2.index("--")          # cookies stay an option
    assert cmd2[cmd2.index("--cookies") + 1] == "/c/cookies.txt"


def t_ytdlp_resolve_cmd_never_ignores_no_formats():
    # --ignore-no-formats-error would turn the bot-check or rate-limit reason into a
    # hidden warning, so it belongs only on the separate live-status call. (#621)
    assert "--ignore-no-formats-error" not in m.ytdlp_resolve_cmd("https://youtu.be/AAA", "/c/j.txt")


def t_ytdlp_resolve_cmd_asks_for_a_muxed_capable_player_client():
    # yt-dlp's default player client can return only video-only and audio-only HLS
    # renditions, while `b[height<=1080]/b` asks for a muxed format, so a normal live
    # stream fails with "Requested format is not available". Listing a second client
    # unions both clients' formats, and the default path still wins when it already
    # offers a muxed one.
    cmd = m.ytdlp_resolve_cmd("https://youtu.be/AAA", None)
    i = cmd.index("--extractor-args")
    arg = cmd[i + 1]
    assert arg.startswith("youtube:player_client="), arg
    clients = arg.split("=", 1)[1].split(",")
    assert clients[0] == "default", f"the default client must stay first, got {clients}"
    assert len(clients) > 1, "a fallback client is the whole point"
    assert i < cmd.index("--"), "it is an option, not part of the URL"


def t_ytdlp_live_status_cmd():
    cmd = m.ytdlp_live_status_cmd("https://youtu.be/AAA", "/c/j.txt")
    assert cmd[-2:] == ["--", "https://youtu.be/AAA"], cmd
    head = cmd[:cmd.index("--")]
    assert "--ignore-no-formats-error" in head and "--skip-download" in head, cmd
    assert head[head.index("--print") + 1] == "rcs %(live_status)s", cmd
    assert head[head.index("--cookies") + 1] == "/c/j.txt", cmd
    assert "--cookies" not in m.ytdlp_live_status_cmd("https://youtu.be/AAA", None)


def t_streamlink_serve_cmd_separates_url():
    cmd = m.streamlink_serve_cmd("http://hls.example/x.m3u8", 53001)
    assert cmd[-3:] == ["--", "http://hls.example/x.m3u8", "best"], cmd
    assert "--player-external-http-port" in cmd
    sep = cmd.index("--")
    assert all(not str(x).startswith("http") for x in cmd[:sep])   # options precede the URL


def _panel_details_classes(html, box_id):
    import re
    tag = re.search(rf'<details[^>]*\bid="{box_id}"[^>]*>', html)
    assert tag, f"panel section {box_id} not found"
    cls = re.search(r'\bclass="([^"]*)"', tag.group(0))
    return cls.group(1).split() if cls else []


def t_panel_qualifying_section_is_styled():
    """The Qualifying region is the `#qualSched` div nested inside the merged
    `#urlsBox` (class="bus urls"), not a standalone <details id="qualBox">, so it
    inherits the schedule section's table, input, select and button styling. Guards
    against a regression back to an unstyled standalone block. (#134)"""
    with open(os.path.join(ROOT, "src", "director", "director-panel.html"),
              encoding="utf-8") as fh:
        html = fh.read()
    assert "urls" in _panel_details_classes(html, "urlsBox")        # schedule (reference)
    urls_start = html.index('id="urlsBox"')
    urls_end = html.index("</details>", urls_start)
    qual_pos = html.index('id="qualSched"')
    assert urls_start < qual_pos < urls_end, \
        "qualifying region must be nested inside the merged, styled #urlsBox"


def t_panel_schedule_qualifying_selects_are_styled():
    """The Streamer and Stint <select> dropdowns in the Schedule and Qualifying
    tables carry the same dark styling as the HUD section's `.fld select`. Without a
    dedicated rule the `.nm` selects fall back to browser defaults and the `.st`
    selects inherit the unrelated status-pill look. (#152)"""
    import re
    with open(os.path.join(ROOT, "src", "director", "director-panel.html"),
              encoding="utf-8") as fh:
        html = fh.read()
    style = re.search(r"<style>(.*?)</style>", html, re.S)
    assert style, "panel <style> block not found"
    css = style.group(1)
    rule = re.search(r"\.urls\s+select\s*\{([^}]*)\}", css)
    assert rule, ".urls select rule missing -> schedule/qualifying dropdowns unstyled (#152)"
    body = rule.group(1)
    # Mirror the HUD dropdown look: dark fill, edge border, mono font.
    assert "background" in body and "border" in body and "font-family" in body, \
        ".urls select rule must set background/border/font-family like .fld select (#152)"
    # The focus ring matches the HUD dropdowns.
    assert re.search(r"\.urls\s+select:focus\s*\{", css), \
        ".urls select:focus rule missing -> no focus affordance like the HUD dropdowns (#152)"


def t_crew_set_validates_and_pushes():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.crew_set("x", name="Dana")        # non-numeric row
        assert "error" in ctl.crew_set(0, name="Dana")          # row < 1
        assert "error" in ctl.crew_set(2, name="")              # empty name
        assert pushes == []                                     # all rejected pre-push
        r = ctl.crew_set(2, name="Dana", director=True, producer=False)
        assert r.get("ok"), r
        assert pushes[-1] == {"action": "crew", "row": 2, "name": "Dana",
                              "director": True, "producer": False,
                              "commentator": False, "race_control": False,
                              "discord": ""}
    finally:
        m.post_webhook = orig


def t_crew_set_coerces_flags_and_strips_name():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        r = ctl.crew_set(3, name="  Pia  ", director=0, producer="x",
                         commentator="yes", race_control="x", discord="  Pia#1  ")
        assert r.get("ok"), r
        assert pushes[-1] == {"action": "crew", "row": 3, "name": "Pia",
                              "director": False, "producer": True,
                              "commentator": True, "race_control": True,
                              "discord": "Pia#1"}
    finally:
        m.post_webhook = orig


def t_crew_delete_pushes_delete_flag():
    pushes = []
    ctl, hs, orig = _ctl(pushes)
    try:
        assert "error" in ctl.crew_delete(0)
        r = ctl.crew_delete(2)
        assert r.get("ok"), r
        assert pushes[-1] == {"action": "crew", "row": 2, "delete": True}
    finally:
        m.post_webhook = orig


def t_crew_requires_webhook():
    ctl = m.SetupControl(None, _hs_stub())
    assert "error" in ctl.crew_set(1, name="Dana")
    assert "error" in ctl.crew_delete(1)


def t_crew_set_reflects_in_crew_source():
    # A successful write updates the in-memory CrewSource, so /crew/data shows the
    # name and flags before the next poll, the same way the schedule does.
    pushes = []
    hs = _hs_stub()
    cs = m.CrewSource("http://crew")
    cs.rows = [("Alice", True, False, False, False, "")]  # 1 existing data row (6-tuple)
    ctl = m.SetupControl("http://push", hs, crew_source=cs)
    def fake_post(url, payload, timeout=10):
        pushes.append(payload)
        return b'{"ok": true, "action": "crew", "v": 7}'
    m.post_webhook, orig = fake_post, m.post_webhook
    try:
        assert ctl.crew_set(2, name="Bob", director=False, producer=True,
                            commentator=True, discord="bob_d").get("ok")
        assert cs.get() == [("Alice", True, False), ("Bob", False, True)]  # appended
        assert cs.get_full()[1] == ("Bob", False, True, True, False, "bob_d")  # full echo
        assert ctl.crew_set(1, name="Alice", director=False, producer=False).get("ok")
        assert cs.get()[0] == ("Alice", False, False)                     # edited in place
        assert ctl.crew_delete(2).get("ok")
        assert cs.get() == [("Alice", False, False)]                      # deleted
    finally:
        m.post_webhook = orig


# Apps Script to relay SETUP_FIELDS parity. Every setup-write field the relay can
# push must appear in the deployed Apps Script's SETUP_FIELDS allowlist, or
# writeSetup() throws "unknown setup field: <name>" and the webhook write fails
# silently. The reference script lives only as a wiki code block, so this couples
# the two lists. (#331)
SHEET_WEBHOOK_DOC = os.path.join(ROOT, "src", "docs", "wiki", "Sheet-Webhook.md")


def _documented_apps_script_setup_fields():
    import re
    with open(SHEET_WEBHOOK_DOC, encoding="utf-8") as fh:
        text = fh.read()
    match = re.search(r"const\s+SETUP_FIELDS\s*=\s*\[([^\]]*)\]", text)
    assert match, "SETUP_FIELDS array not found in the Sheet-Webhook.md Apps Script"
    return [s for s in re.findall(r"'([^']*)'", match.group(1))]


def t_setup_fields_parity_relay_vs_apps_script():
    relay_headers = {header for header, _hud_key in m.SETUP_FIELDS.values()}
    documented = set(_documented_apps_script_setup_fields())
    assert relay_headers == documented, (
        "relay SETUP_FIELDS and the documented Apps Script SETUP_FIELDS drifted: "
        f"relay-only={sorted(relay_headers - documented)}, "
        f"script-only={sorted(documented - relay_headers)}. Update the SETUP_FIELDS "
        "array in src/docs/wiki/Sheet-Webhook.md and redeploy the script.")


# The webhook push retry and its permanent-error predicate.

def t_webhook_error_permanent_predicate():
    assert m.webhook_error_permanent(m.WEBHOOK_OUTDATED_ERROR) is True
    assert m.webhook_error_permanent("webhook did not confirm: 'oops'") is False
    assert m.webhook_error_permanent(None) is False


def t_push_retry_succeeds_after_transient():
    # Two transient failures, a raise then a 'did not confirm' body, then ok.
    calls = []
    ok_body = b'{"ok": true, "action": "setup"}'
    seq = [Exception("timeout"), b'{"ok": false}', ok_body]
    def fake_post(url, payload, timeout=10):
        calls.append(timeout)
        v = seq[len(calls) - 1]
        if isinstance(v, Exception):
            raise v
        return v
    ok, err, body = m.push_webhook_retrying(
        "http://push", {"action": "setup"}, "setup",
        post=fake_post, sleep=lambda d: None, rand=lambda: 0.0, now=lambda: 0.0)
    assert ok is True and err is None and body == ok_body
    assert len(calls) == 3
    assert calls[0] == m.WEBHOOK_RETRY_TIMEOUT_S    # lower per-attempt timeout used


def t_push_retry_exhausts_then_fails():
    def fake_post(url, payload, timeout=10):
        raise OSError("egress congested")
    slept = []
    ok, err, body = m.push_webhook_retrying(
        "http://push", {"a": 1}, None,
        post=fake_post, sleep=slept.append, rand=lambda: 0.0, now=lambda: 0.0)
    assert ok is False and body is None
    assert "OSError" in err and "push:" not in err   # UNPREFIXED
    assert slept == [0.5, 1.0]                        # base*2^n, 2 sleeps for 3 attempts


def t_push_retry_permanent_error_not_retried():
    calls = []
    def fake_post(url, payload, timeout=10):
        calls.append(1)
        return b'{"ok": true}'                        # ok:true but NO action echo
    ok, err, _ = m.push_webhook_retrying(
        "http://push", {"action": "setup"}, "setup",
        post=fake_post, sleep=lambda d: None, rand=lambda: 0.0, now=lambda: 0.0)
    assert ok is False
    assert err == m.WEBHOOK_OUTDATED_ERROR
    assert len(calls) == 1                            # permanent -> no retry


def t_push_retry_budget_cap_stops_early():
    calls = []
    def fake_post(url, payload, timeout=10):
        calls.append(1)
        raise OSError("slow")
    # now() jumps past the budget after the first attempt, so there is no second.
    ticks = [0.0, 0.0]
    ok, err, _ = m.push_webhook_retrying(
        "http://push", {"a": 1}, None, attempts=3,
        post=fake_post, sleep=lambda d: None, rand=lambda: 0.0,
        now=lambda: ticks.pop(0) if ticks else 999.0)
    assert ok is False
    assert len(calls) == 1                            # budget cap stopped further attempts


# #767: the push rides out normal Apps Script latency and logs every outcome.

class _FakeClock:
    """A monotonic clock that fake posts and sleeps advance."""
    def __init__(self):
        self.t = 0.0
    def now(self):
        return self.t
    def sleep(self, d):
        self.t += d


def t_push_retry_waits_long_enough_for_a_slow_apps_script():
    # Measured on a production webhook: typical 1.5-4 s, outliers 9.7 s and 18.9 s.
    # A 9.7 s answer must succeed on the first attempt.
    clock, calls = _FakeClock(), []
    def fake_post(url, payload, timeout=10):
        calls.append(timeout)
        if timeout < 9.7:
            clock.t += timeout
            raise TimeoutError("The read operation timed out")
        clock.t += 9.7
        return b'{"ok": true, "action": "setup"}'
    ok, err, _ = m.push_webhook_retrying(
        "http://push", {"action": "setup"}, "setup",
        post=fake_post, sleep=clock.sleep, rand=lambda: 0.0, now=clock.now)
    assert ok is True and len(calls) == 1, (ok, err, calls)


def t_push_retry_fits_three_full_timeouts_in_the_budget():
    # Every attempt hangs for its full timeout: the budget still allows all three,
    # so one slow phase of the script is ridden out instead of reported.
    clock, calls = _FakeClock(), []
    def fake_post(url, payload, timeout=10):
        calls.append(clock.t)
        clock.t += timeout
        raise TimeoutError("The read operation timed out")
    ok, _err, _ = m.push_webhook_retrying(
        "http://push", {"action": "setup"}, "setup",
        post=fake_post, sleep=clock.sleep, rand=lambda: 1.0, now=clock.now)
    assert ok is False
    assert len(calls) == m.WEBHOOK_RETRY_ATTEMPTS == 3, calls
    assert clock.t <= m.WEBHOOK_RETRY_BUDGET_S + m.WEBHOOK_RETRY_TIMEOUT_S, clock.t


def t_hud_override_outlives_the_longest_push():
    # The optimistic HUD echo must not expire while the push is still retrying,
    # or the HUD flips back to the old sheet value and then forward again.
    assert m.OVERRIDE_TTL > m.WEBHOOK_RETRY_BUDGET_S + m.WEBHOOK_RETRY_TIMEOUT_S, \
        (m.OVERRIDE_TTL, m.WEBHOOK_RETRY_BUDGET_S, m.WEBHOOK_RETRY_TIMEOUT_S)


def _capture_relay_log():
    import logging
    records = []
    class _H(logging.Handler):
        def emit(self, record):
            records.append(record)
    h = _H(level=logging.DEBUG)
    m.LOG.addHandler(h)
    old_level = m.LOG.level
    m.LOG.setLevel(logging.DEBUG)
    def stop():
        m.LOG.removeHandler(h)
        m.LOG.setLevel(old_level)
    return records, stop


SECRET_URL = "https://script.google.com/macros/s/AKfyc-test/exec?key=s3cr3t-key"


def t_push_logs_each_failed_attempt_and_the_final_failure_without_the_url():
    import logging
    records, stop = _capture_relay_log()
    try:
        clock = _FakeClock()
        def fake_post(url, payload, timeout=10):
            clock.t += timeout
            raise OSError(f"failed to reach {url}")
        ok, err, _ = m.push_webhook_retrying(
            SECRET_URL, {"action": "teams", "slot": 1, "name": "X"}, "teams",
            post=fake_post, sleep=clock.sleep, rand=lambda: 0.0, now=clock.now)
    finally:
        stop()
    assert ok is False
    msgs = [r.getMessage() for r in records]
    warns = [r.getMessage() for r in records if r.levelno == logging.WARNING]
    assert len(warns) == 4, msgs                     # 3 attempts + the final failure
    assert "teams" in warns[0] and "1/3" in warns[0], warns[0]
    assert "failed after 3 attempt" in warns[-1], warns[-1]
    for text in msgs + [err]:
        assert "s3cr3t-key" not in text and "AKfyc-test" not in text, text


def t_push_logs_a_retried_or_slow_success_but_not_a_fast_one():
    import logging
    for answer_s, fail_first, expect_info in ((1.0, False, False), (7.0, False, True),
                                              (1.0, True, True)):
        records, stop = _capture_relay_log()
        try:
            clock, n = _FakeClock(), []
            def fake_post(url, payload, timeout=10, answer_s=answer_s,
                          fail_first=fail_first, clock=clock, n=n):
                n.append(1)
                clock.t += answer_s
                if fail_first and len(n) == 1:
                    raise TimeoutError("The read operation timed out")
                return b'{"ok": true, "action": "setup"}'
            ok, _e, _ = m.push_webhook_retrying(
                SECRET_URL, {"action": "setup"}, "setup",
                post=fake_post, sleep=clock.sleep, rand=lambda: 0.0, now=clock.now)
        finally:
            stop()
        assert ok is True
        infos = [r.getMessage() for r in records if r.levelno == logging.INFO]
        assert bool(infos) == expect_info, (answer_s, fail_first, infos)
        if infos:
            assert "setup" in infos[0] and "ok after" in infos[0], infos[0]


def t_push_masks_the_url_in_an_unconfirmed_body():
    # Apps Script error pages can echo the script URL into the 120-char snippet.
    def fake_post(url, payload, timeout=10):
        return ("<html>error at " + url + "</html>").encode()
    ok, err, _ = m.push_webhook_retrying(
        SECRET_URL, {"action": "setup"}, "setup", attempts=1,
        post=fake_post, sleep=lambda d: None, rand=lambda: 0.0, now=lambda: 0.0)
    assert ok is False and "did not confirm" in err, err
    assert "s3cr3t-key" not in err and "AKfyc-test" not in err, err


def t_mask_webhook_hides_an_encoded_key():
    url = "https://script.google.com/macros/s/X/exec?key=a+b%2Bc&v=1"
    for text in ("bad key=a+b%2Bc", "bad key a b+c"):
        masked = m._mask_webhook(text, url)
        assert "a+b%2Bc" not in masked and "a b+c" not in masked, masked


def t_timer_push_is_logged_as_timer():
    import logging
    records, stop = _capture_relay_log()
    try:
        def fake_post(url, payload, timeout=10):
            raise OSError("down")
        m.push_webhook_retrying("http://push", {"end": "", "duration": "1:00:00"}, None,
                                attempts=1, post=fake_post, sleep=lambda d: None,
                                rand=lambda: 0.0, now=lambda: 0.0)
    finally:
        stop()
    warns = [r.getMessage() for r in records if r.levelno == logging.WARNING]
    assert warns and "timer" in warns[-1], warns


def _record_push_kwargs():
    seen = []
    orig = m.push_webhook_retrying
    def spy(url, payload, expected_action=None, **kw):
        seen.append((payload.get("action"), payload.get("delete", False), kw))
        return True, None, b'{"ok": true}'
    m.push_webhook_retrying = spy
    return seen, lambda: setattr(m, "push_webhook_retrying", orig)


def t_synchronous_sheet_writes_get_one_long_attempt():
    # Crew writes run inside the panel's HTTP request. Apps Script
    # answers a write in up to ~15 s in a slow phase (#780), so one attempt gets
    # 30 s; a second one only follows a fast failure.
    ctl = m.SetupControl("http://push", _hs_stub())
    seen, restore = _record_push_kwargs()
    try:
        ctl.crew_set(2, name="Someone")
        ctl.crew_delete(3)
    finally:
        restore()
    assert [a for a, _d, _k in seen] == ["crew", "crew"], seen
    for action, _d, kw in seen:
        assert kw.get("timeout") == m.WEBHOOK_SYNC_TIMEOUT_S, (action, kw)
        assert kw.get("budget_s") == m.WEBHOOK_SYNC_BUDGET_S, (action, kw)
    assert m.WEBHOOK_SYNC_TIMEOUT_S >= 30
    assert m.WEBHOOK_SYNC_BUDGET_S <= m.WEBHOOK_SYNC_TIMEOUT_S


def t_synchronous_sheet_writes_run_one_at_a_time():
    # Two rows saved at once used to hit the script concurrently and slow each
    # other into a timeout (#780).
    import threading, time as _t
    ctl = m.SetupControl("http://push", _hs_stub())
    state = {"active": 0, "max": 0}
    guard = threading.Lock()
    orig = m.push_webhook_retrying
    def spy(url, payload, expected_action=None, **kw):
        with guard:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
        _t.sleep(0.05)
        with guard:
            state["active"] -= 1
        return True, None, b'{"ok": true}'
    m.push_webhook_retrying = spy
    try:
        threads = [threading.Thread(target=ctl.crew_set, args=(n,), kwargs={"name": "Someone"})
                   for n in (1, 2, 3, 4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(5)
    finally:
        m.push_webhook_retrying = orig
    assert state["max"] == 1, state


def t_background_pushes_do_not_wait_for_a_panel_write():
    import threading
    pushes = []
    ctl, _hs, orig = _ctl(pushes)
    try:
        with ctl._sync_lock:                     # a panel write is in flight
            t = threading.Thread(target=ctl._push_setup, args=("Streamer", "GT45"))
            t.start()
            t.join(5)
            assert not t.is_alive(), "a HUD field push queued behind a panel write"
    finally:
        m.post_webhook = orig
    assert pushes and pushes[-1]["action"] == "setup"


def t_crew_delete_is_never_retried():
    # A timed-out delete may still have landed: a retry would delete the NEXT row.
    ctl = m.SetupControl("http://push", _hs_stub())
    seen, restore = _record_push_kwargs()
    try:
        ctl.crew_delete(3)
    finally:
        restore()
    assert seen and seen[0][1] is True, seen
    assert seen[0][2].get("attempts") == 1, seen


# Sheet-sync recovery: a failed push clears once the webhook answers again.

def t_probe_webhook_is_a_read_and_accepts_any_script_json():
    seen = []
    def post(url, payload, timeout=10):
        seen.append(payload)
        return b'{"ok": false, "action": "get_stream_key", "error": "no key"}'
    assert m.probe_webhook("http://push", post=post) is True
    assert seen[0]["action"] == "get_stream_key"        # never a write action
    assert m.probe_webhook("http://push",
                           post=lambda u, p, timeout=10: b'{"error": "unknown action: x"}')


def t_probe_webhook_rejects_html_and_network_errors():
    assert m.probe_webhook("http://push",
                           post=lambda u, p, timeout=10: b"<html>404</html>") is False
    def boom(url, payload, timeout=10):
        raise TimeoutError("The read operation timed out")
    assert m.probe_webhook("http://push", post=boom) is False
    assert m.probe_webhook(None, post=boom) is False


def _failed_ctl(err="TimeoutError: The read operation timed out"):
    ctl = m.SetupControl("http://push", _hs_stub())
    ctl._mark_push_failed(err)
    return ctl


def t_setup_recover_push_clears_a_transient_failure():
    ctl = _failed_ctl()
    assert ctl.data()["push"] == "failed"
    assert ctl.recover_push(lambda: True) is True
    d = ctl.data()
    assert d["push"] == "ok" and d["last_error"] is None


def t_setup_recover_push_keeps_failed_while_the_probe_fails():
    ctl = _failed_ctl()
    assert ctl.recover_push(lambda: False) is False
    assert ctl.data()["push"] == "failed"


def t_setup_recover_push_never_probes_without_a_failure():
    ctl = m.SetupControl("http://push", _hs_stub())
    def probe():
        raise AssertionError("probed without a failure")
    assert ctl.recover_push(probe) is False
    assert ctl.data()["push"] == "never"


def t_setup_recover_push_keeps_an_outdated_script_red():
    ctl = _failed_ctl(m.WEBHOOK_OUTDATED_ERROR)
    def probe():
        raise AssertionError("an outdated script is a config error, not a blip")
    assert ctl.recover_push(probe) is False
    assert ctl.data()["push"] == "failed"


def t_setup_recover_push_does_not_mask_a_failure_during_the_probe():
    ctl = _failed_ctl()
    def probe():
        ctl._mark_push_failed("TimeoutError: again")   # a real write fails meanwhile
        return True
    assert ctl.recover_push(probe) is False
    assert ctl.data()["push"] == "failed"
    assert ctl.data()["last_error"] == "TimeoutError: again"


def t_failed_push_marks_the_status_for_recovery():
    pushes = []
    ctl, _hs, orig = _ctl(pushes)
    _base, m.WEBHOOK_RETRY_BASE_S = m.WEBHOOK_RETRY_BASE_S, 0.0
    try:
        def boom(url, payload, timeout=10):
            raise OSError("down")
        m.post_webhook = boom
        ctl.set_field("streamer", "GT45", now=1000.0)
        ctl._push_setup("Streamer", "GT45")            # a background HUD push fails
        assert ctl.push_status == "failed"
        assert ctl.recover_push(lambda: True) is True
        assert ctl.push_status == "ok"
    finally:
        m.post_webhook = orig
        m.WEBHOOK_RETRY_BASE_S = _base


def _timer_store():
    import tempfile
    d = tempfile.mkdtemp()
    ts = m.TimerStore(None, "http://push", os.path.join(d, "timer.json"))
    ts.pushed = []
    ts._spawn_push = ts.pushed.append
    return ts


def t_timer_recover_push_writes_the_state_the_failed_push_left_out():
    ts = _timer_store()
    ts.start(now=1000.0)
    ts.pushed.clear()
    ts._mark_push_failed("OSError: down")
    assert ts.recover_push(lambda: False) is False and ts.pushed == [], "the script is still down"
    assert ts.recover_push(lambda: True) is True
    assert ts.pushed == [ts._payload(ts.state)] and ts.pushed[0]["end"], \
        "the Sheet gets the running timer, or a takeover would read the state of before the outage"
    assert ts.recover_push(lambda: True) is False and len(ts.pushed) == 1, "one write per recovery"


def t_timer_recover_push_keeps_a_newer_state_of_the_sheet():
    ts = _timer_store()
    ts.csv_url = "http://sheet"
    ts.start(now=1000.0)
    ts.pushed.clear()
    ts._mark_push_failed("OSError: down")
    ts._fetch = lambda url, timeout=10: ('"Race End (UTC)",""\n"Duration","1:00:00"\n"Visible","TRUE"\n'
                                         '"Updated (UTC)","2030-01-01T00:00:00Z"\n"Remaining","0:20:00"\n')
    assert ts.recover_push(lambda: True) is True
    assert ts.state["remaining"] == 1200 and ts.pushed == [], "another producer's newer timer is not overwritten"


def t_timer_recover_push_clears_a_push_failure():
    ts = _timer_store()
    ts._mark_push_failed("OSError: down")
    assert ts.data()["sync"]["push"] == "failed"
    assert ts.recover_push(lambda: True) is True
    sync = ts.data()["sync"]
    assert sync["push"] == "ok" and sync["last_error"] is None


def t_timer_recover_push_keeps_a_sheet_read_error():
    ts = _timer_store()
    ts._mark_push_failed("OSError: down")
    ts.last_error = "URLError: sheet read failed"     # a later CSV-read error
    assert ts.recover_push(lambda: True) is True
    sync = ts.data()["sync"]
    assert sync["push"] == "ok"
    assert sync["last_error"] == "URLError: sheet read failed"   # not ours to clear


def t_recovery_tick_probes_once_for_all_failed_stores():
    a, b, fine = _failed_ctl(), _timer_store(), m.SetupControl("http://push", _hs_stub())
    b._mark_push_failed("OSError: down")
    calls = []
    def probe(url):
        calls.append(url)
        return True
    assert m.webhook_recovery_tick("http://push", [a, b, fine, None], probe=probe) is True
    assert calls == ["http://push"]
    assert a.push_status == "ok" and b.push_status == "ok" and fine.push_status == "never"


def t_recovery_tick_stays_quiet_without_a_failure():
    fine = m.SetupControl("http://push", _hs_stub())
    def probe(url):
        raise AssertionError("no failure, no webhook call")
    assert m.webhook_recovery_tick("http://push", [fine, None], probe=probe) is False


# Async panel saves (spec 2026-10-06-async-panel-sheet-saves).

def _async_ctl(post=None, rows=None):
    hs = _hs_stub()
    s = _sched_with_rows(rows or [("https://www.youtube.com/watch?v=old", "JeGr", "Stint 1", 2)])
    ctl = m.SetupControl("http://push", hs, schedule_source=s)
    ctl.autostart_worker = False
    calls = []
    def fake(payload, expected_action):
        calls.append(payload)
        return post(payload) if post else (True, None)
    ctl._save_push = fake
    return ctl, s, calls


def t_save_answers_pending_before_the_webhook():
    ctl, s, calls = _async_ctl()
    r = ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    assert r == {"ok": True, "row": 2, "pending": True}, r
    assert calls == []                                       # nothing pushed yet
    assert s.get() == ["https://www.youtube.com/watch?v=new"]   # live at once
    assert s.sync_state(2) == ("saving", None)
    assert ctl.drain_saves() == 1
    assert calls[-1] == {"action": "schedule", "row": 2,
                         "url": "https://www.youtube.com/watch?v=new"}
    assert s.sync_state(2) == (None, None)                   # confirmed


_TWO_STINTS = [("https://www.youtube.com/watch?v=a", "JeGr", "Stint 1", 2),
               ("https://www.youtube.com/watch?v=b", "GT45", "Stint 2", 3)]


def _laps_ctl(post=None, sheet_laps=None):
    ctl, s, calls = _async_ctl(post=post, rows=_TWO_STINTS)
    s._fetched_laps = dict(sheet_laps or {})
    s.refresh()
    return ctl, s, calls


def t_a_stint_lap_count_is_live_at_once_and_reaches_the_sheet():
    ctl, s, calls = _laps_ctl(post=lambda p: (True, None), sheet_laps={2: 14, 3: 14})
    assert ctl.schedule_laps(3, 12) == {"ok": True, "row": 3, "pending": True}
    assert calls == [], "the count does not wait for the sheet"
    assert s.stint_laps() == [{"row": 2, "stint": "Stint 1", "laps": 14, "sync": None,
                               "class_laps": {}, "class_sync": {}},
                              {"row": 3, "stint": "Stint 2", "laps": 12, "sync": "saving",
                               "class_laps": {}, "class_sync": {}}], s.stint_laps()
    assert s.final_laps() == 12, "the last row's count is the final lobby's"
    s.refresh()
    assert s.laps_at(1) == 12, "a refresh before the sheet shows it keeps the desk's count"
    assert ctl.drain_saves() == 1
    assert calls[-1] == {"action": "schedule", "row": 3, "laps": "12"}, calls
    s.fetch = lambda timeout=15: list(_TWO_STINTS)
    s.refresh()
    assert s.laps_at(1) == 12, "a confirmed count stays while the sheet still shows the old one"
    assert ctl.schedule_laps(3, None)["ok"] and s.laps_at(1) is None, "None clears the count"
    ctl.drain_saves()
    assert calls[-1] == {"action": "schedule", "row": 3, "laps": ""}, calls


def t_a_stint_lap_count_is_a_whole_number_from_1_to_999():
    ctl, s, calls = _laps_ctl()
    for bad in (0, 1000, "12", True, 1.5):
        assert "error" in ctl.schedule_laps(3, bad), bad
    for row in (0, 1, 4, "3"):
        assert "error" in ctl.schedule_laps(row, 12), f"row {row!r} is no stint of the Schedule"
    assert len(ctl.saves) == 0


def t_a_script_without_the_laps_write_keeps_the_count_in_the_relay():
    ctl, s, calls = _laps_ctl()
    ctl._save_push = m.SetupControl._save_push.__get__(ctl)
    orig = m.push_webhook_retrying
    m.push_webhook_retrying = lambda *a, **k: (True, None, b'{"ok": true, "action": "schedule", "v": 7}')
    try:
        ctl.schedule_laps(3, 12)
        ctl.drain_saves()
    finally:
        m.push_webhook_retrying = orig
    assert s.laps_at(1) == 12, "the relay keeps the count"
    assert ctl.saves.state(m.LAPS_TARGET, 3) == ("local", m.WEBHOOK_LAPS_OUTDATED_ERROR), ctl.saves.state(m.LAPS_TARGET, 3)
    assert ctl.saves.retryable() == 0, "no retry against a script that cannot write it"
    assert ctl.push_status != "failed", "the other saves still reach the sheet, so the webhook stays green"
    ctl.schedule_set(3, url="https://www.youtube.com/watch?v=c")
    m.push_webhook_retrying = lambda *a, **k: (True, None, b'{"ok": true, "action": "schedule", "v": 7}')
    try:
        ctl.drain_saves()
    finally:
        m.push_webhook_retrying = orig
    assert s.sync_state(3) == (None, None), "a URL save of the same row reaches the sheet"
    assert s.laps_at(1) == 12 and s.stint_laps()[1]["sync"] == "local"


def t_a_tab_without_a_laps_column_holds_only_the_count():
    ctl, s, calls = _laps_ctl()
    ctl._save_push = m.SetupControl._save_push.__get__(ctl)
    orig = m.push_webhook_retrying
    m.push_webhook_retrying = lambda url, payload, *a, **k: (
        (False, "webhook did not confirm: 'no Laps column in the Schedule tab'", b"") if "laps" in payload
        else (True, None, b'{"ok": true, "action": "schedule", "v": 8}'))
    try:
        ctl.schedule_laps(3, 12)
        ctl.schedule_set(3, url="https://www.youtube.com/watch?v=c")
        ctl.drain_saves()
    finally:
        m.push_webhook_retrying = orig
    assert s.stint_laps()[1]["sync"] == "local" and ctl.saves.retryable() == 0, "the count waits for a Laps column"
    assert s.sync_state(3) == (None, None), "the URL of the same row reaches the sheet"


def _class_laps_ctl(post=None, sheet=None):
    ctl, s, calls = _async_ctl(post=post, rows=_TWO_STINTS)
    s._fetched_laps = {2: 14, 3: 14}
    s._fetched_class_laps = dict(sheet or {})
    s.refresh()
    return ctl, s, calls


def t_a_class_lap_count_is_live_at_once_and_reaches_its_own_column():
    ctl, s, calls = _class_laps_ctl(post=lambda p: (True, None), sheet={2: {"GT3": 12}})
    assert ctl.schedule_class_laps(3, "GT3", 11) == {"ok": True, "row": 3, "class": "GT3", "pending": True}
    assert calls == [], "the count does not wait for the sheet"
    assert s.class_laps_at(0) == {"GT3": 12} and s.class_laps_at(1) == {"GT3": 11}, "each stint keeps its own"
    rows = s.stint_laps()
    assert rows[1]["class_laps"] == {"GT3": 11} and rows[1]["class_sync"] == {"GT3": "saving"}, rows
    assert rows[1]["laps"] == 14 and rows[1]["sync"] is None, "the overall count is untouched"
    s.refresh()
    assert s.class_laps_at(1) == {"GT3": 11}, "a refresh before the sheet shows it keeps the desk's count"
    assert ctl.drain_saves() == 1
    assert calls[-1] == {"action": "schedule", "row": 3, "class": "GT3", "class_laps": "11"}, \
        f"a class write names its class and never carries laps: {calls[-1]}"
    assert ctl.schedule_class_laps(3, "gt3", None)["ok"] and s.class_laps_at(1) == {}, \
        "None clears it, and the class matches the sheet's header whatever its case"
    ctl.drain_saves()
    assert calls[-1] == {"action": "schedule", "row": 3, "class": "GT3", "class_laps": ""}, calls


def t_a_class_lap_count_needs_a_class_and_a_whole_number():
    ctl, s, calls = _class_laps_ctl()
    for bad in (0, 1000, "12", True, 1.5):
        assert "error" in ctl.schedule_class_laps(3, "GT3", bad), bad
    for cls in ("", "  ", None, 7):
        assert "error" in ctl.schedule_class_laps(3, cls, 12), f"class {cls!r}"
    assert "error" in ctl.schedule_class_laps(4, "GT3", 12), "row 4 is no stint of the Schedule"
    assert len(ctl.saves) == 0


def t_an_older_script_or_a_missing_column_holds_only_that_class_count():
    for answer, err in (((True, None, b'{"ok": true, "action": "schedule", "v": 8}'),
                         m.WEBHOOK_CLASS_LAPS_OUTDATED_ERROR),
                        ((False, "webhook did not confirm: 'no Laps GT3 column in the Schedule tab'", b""),
                         m.WEBHOOK_CLASS_LAPS_NO_COLUMN_ERROR)):
        ctl, s, calls = _class_laps_ctl()
        ctl._save_push = m.SetupControl._save_push.__get__(ctl)
        orig = m.push_webhook_retrying
        m.push_webhook_retrying = lambda url, payload, *a, a_=answer, **k: (
            a_ if "class_laps" in payload else (True, None, b'{"ok": true, "action": "schedule", "v": 9}'))
        try:
            ctl.schedule_class_laps(3, "GT3", 11)
            ctl.schedule_laps(3, 12)
            ctl.drain_saves()
        finally:
            m.push_webhook_retrying = orig
        assert s.class_laps_at(1) == {"GT3": 11}, "the relay keeps the count"
        assert s.stint_laps()[1]["class_sync"] == {"GT3": "local"}, s.stint_laps()[1]
        assert s.stint_laps()[1]["sync"] is None, "the overall count of the same row reaches the sheet"
        assert ctl.saves.retryable() == 0, f"no retry against {err}"
        assert ctl.push_status != "failed"


def t_without_a_webhook_lap_counts_stay_in_the_relay_and_say_so():
    ctl, s, calls = _class_laps_ctl()
    ctl.push_url = ""
    assert ctl.schedule_laps(3, 12) == {"ok": True, "row": 3, "pending": True, "sheet": m.WEBHOOK_MISSING_ERROR}
    assert ctl.schedule_class_laps(3, "GT3", 11)["sheet"] == m.WEBHOOK_MISSING_ERROR
    assert s.laps_at(1) == 12 and s.class_laps_at(1) == {"GT3": 11}, "race data does not wait for a Sheet"
    row = s.stint_laps()[1]
    assert (row["sync"], row["class_sync"]) == ("local", {"GT3": "local"}), f"the desk says it is not in the Sheet: {row}"
    assert ctl.saves.next_job() is None and calls == [], "nothing is queued for a Sheet it cannot reach"
    s.refresh()
    assert s.laps_at(1) == 12 and s.class_laps_at(1) == {"GT3": 11}, "a Schedule refresh keeps them"


def t_a_class_header_with_inner_spaces_matches_its_class():
    text = "URL,Stint,Laps,Laps  GT3   Pro\nUCaaaaaaaaaaaaaaaaaaaaaa,S1,20,54\n"
    assert m.ScheduleSource._parse_class_laps(text) == {2: {"GT3 Pro": 54}}
    assert m.ScheduleSource._parse_class_headers(text) == ["GT3 Pro"]


def t_validation_errors_create_no_pending_entry():
    ctl, s, calls = _async_ctl()
    assert "error" in ctl.schedule_set(2, name="Nobody")
    assert "error" in ctl.schedule_set(2, url="not a url")
    assert "error" in ctl.pov_set("local:")
    assert len(ctl.saves) == 0 and ctl.drain_saves() == 0
    assert "error" in m.SetupControl(None, _hs_stub()).schedule_set(2, url="")


def t_failed_save_stays_in_relay_quietly():
    ctl, s, calls = _async_ctl(post=lambda p: (False, "TimeoutError: slow"))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    assert s.sync_state(2) == ("local", "TimeoutError: slow")
    assert s.get() == ["https://www.youtube.com/watch?v=new"]   # still live
    assert ctl.push_status != "failed"                          # no red banner
    assert ctl.data()["unsynced"] == 1
    assert ctl.data()["unsynced_error"] == "TimeoutError: slow"


def t_outdated_script_turns_red_and_holds():
    ctl, s, calls = _async_ctl(post=lambda p: (False, m.WEBHOOK_OUTDATED_ERROR))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    assert ctl.push_status == "failed"
    assert ctl.saves.requeue_local() == 0                   # held for a fix


def t_two_saves_for_one_row_push_the_newest():
    ctl, s, calls = _async_ctl()
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=a")
    ctl.schedule_set(2, name="GT45")
    ctl.drain_saves()
    assert calls == [{"action": "schedule", "row": 2,
                      "url": "https://www.youtube.com/watch?v=a", "name": "GT45"}]


def t_qualifying_save_targets_its_tab_and_source():
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    ctl.autostart_worker = False
    try:
        r = ctl.qualifying_set(2, url="https://www.youtube.com/watch?v=q",
                               name="GT45", stint="Stint 2")
        assert r.get("pending"), r
        assert qsrc.get() == ["https://www.youtube.com/watch?v=q"] and ssrc.get() == []
        ctl.drain_saves()
        assert pushes[-1]["tab"] == "Qualifying"
    finally:
        m.post_webhook = orig


def t_pov_save_pins_row_two():
    import tempfile
    pov = m.ScheduleSource("http://pov", os.path.join(tempfile.mkdtemp(), "p.txt"),
                           None, allow_local=False)
    pov.fetch = lambda timeout=15: [("https://www.youtube.com/watch?v=old", "Old", "", 2)]
    pov.refresh()
    ctl = m.SetupControl("http://push", _hs_stub(), pov_source=pov)
    ctl.autostart_worker = False
    ctl._save_push = lambda payload, expected_action: (True, None)
    r = ctl.pov_set("https://www.youtube.com/watch?v=p", "A Very Long Driver Name Here")
    assert r == {"ok": True, "pending": True}, r
    assert pov.get_rows() == [("https://www.youtube.com/watch?v=p", "A Very Long Driver N", "", 2)]
    pov.refresh()                                            # stale sheet
    assert pov.get()[0] == "https://www.youtube.com/watch?v=p"


def t_sync_save_requeues_a_local_row():
    results = [(False, "TimeoutError: slow"), (True, None)]
    ctl, s, calls = _async_ctl(post=lambda p: results.pop(0))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    assert ctl.sync_save("schedule", 2) == {"ok": True}
    assert ctl.drain_saves() == 1
    assert s.sync_state(2) == (None, None)
    assert "error" in ctl.sync_save("schedule", 2)            # nothing pending any more
    assert "error" in ctl.sync_save("bogus", 2)


def t_async_save_push_uses_the_long_attempt():
    seen, restore = _record_push_kwargs()
    try:
        ctl = m.SetupControl("http://push", _hs_stub())
        ok, err = ctl._save_push({"action": "schedule", "row": 2}, "schedule")
    finally:
        restore()
    assert ok and err is None                     # the spy confirms the push
    kw = seen[0][2]
    assert kw["timeout"] == m.WEBHOOK_ASYNC_SAVE_TIMEOUT_S == 45
    assert kw["attempts"] == m.WEBHOOK_ASYNC_SAVE_ATTEMPTS == 3
    assert kw["budget_s"] == m.WEBHOOK_ASYNC_SAVE_BUDGET_S


def t_worker_thread_pushes_in_the_background():
    import threading
    gate = threading.Event()
    ctl = m.SetupControl("http://push", _hs_stub(),
                         schedule_source=_sched_with_rows([("", "JeGr", "Stint 1", 2)]))
    def slow(payload, expected_action):
        gate.wait(5)
        return True, None
    ctl._save_push = slow
    r = ctl.schedule_set(2, url="https://www.youtube.com/watch?v=n")   # worker autostarts
    assert r.get("pending")
    gate.set()
    for _ in range(100):
        if ctl.schedule_source.sync_state(2) == (None, None):
            break
        import time as _t; _t.sleep(0.02)
    assert ctl.schedule_source.sync_state(2) == (None, None)


def t_script_error_is_quiet_and_recovers():
    answers = [(False, "webhook did not confirm: '{\"ok\": false, \"error\": \"Exception: Service Spreadsheets timed out\"}'"),
               (True, None)]
    ctl, s, calls = _async_ctl(post=lambda p: answers.pop(0))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    assert ctl.push_status != "failed" and s.sync_state(2)[0] == "local"
    assert m.webhook_recovery_tick("http://push", [ctl], probe=lambda url: True) is True
    assert s.sync_state(2) == ("saving", None)
    ctl.drain_saves()
    assert s.sync_state(2) == (None, None) and ctl.data()["unsynced"] == 0


def t_recovery_leaves_local_saves_while_the_probe_fails():
    ctl, s, calls = _async_ctl(post=lambda p: (False, "TimeoutError: slow"))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    assert m.webhook_recovery_tick("http://push", [ctl], probe=lambda url: False) is False
    assert s.sync_state(2)[0] == "local"


def t_probe_alone_does_not_clear_a_red_status_held_by_a_save():
    ctl, s, calls = _async_ctl(post=lambda p: (False, m.WEBHOOK_OUTDATED_ERROR))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    m.webhook_recovery_tick("http://push", [ctl], probe=lambda url: True)
    assert ctl.push_status == "failed"


def t_sync_fields_helper():
    class Src:
        def sync_state(self, row):
            return {2: ("saving", None), 3: ("local", "TimeoutError: x")}.get(row, (None, None))
    assert m.sync_fields(Src(), 2) == {"sync": "saving"}
    assert m.sync_fields(Src(), 3) == {"sync": "local", "sync_error": "TimeoutError: x"}
    assert m.sync_fields(Src(), 4) == {}
    assert m.sync_fields(object(), 2) == {}          # stub sources without sync_state


def t_endpoints_sync_routes():
    ctl, s, calls = _async_ctl(post=lambda p: (False, "TimeoutError: slow"))
    srv, get, post = _client(ctl)
    try:
        assert post("/schedule/set", {"row": 2, "url": "https://youtu.be/x"}).get("pending")
        ctl.drain_saves()
        assert post("/schedule/sync", {"row": 2}) == {"ok": True}
        assert "error" in post("/schedule/sync", {"row": 9})
        assert "error" in post("/qualifying/sync", {"row": 2})
        assert "error" in post("/pov/sync", {})
    finally:
        srv.shutdown()


def t_sync_rows_reports_a_save_that_emptied_its_row():
    # Qualifying CLEAR blanks streamer, stint and URL: the row leaves the source,
    # but the panel must still see that the save is only in the relay.
    pushes = []
    ctl, qsrc, ssrc, orig = _qctl(pushes)
    try:
        qsrc.inject_row(2, "https://www.youtube.com/watch?v=q", "GT45", "Stint 2")
        ctl._save_push = lambda payload, expected_action: (False, "TimeoutError: slow")
        ctl.qualifying_set(2, url="", name="", stint="")
        ctl.drain_saves()
        assert qsrc.get_rows() == []
        assert m.sync_rows(qsrc) == {"2": {"sync": "local", "sync_error": "TimeoutError: slow"}}
        assert m.sync_rows(ssrc) == {}
        assert m.sync_rows(object()) == {}
    finally:
        m.post_webhook = orig


def t_one_save_worker_even_when_started_concurrently():
    import threading, time as _t
    ctl = m.SetupControl("http://push", _hs_stub())
    started = []

    class SlowStart:
        def __init__(self):
            self.alive = False
        def start(self):
            _t.sleep(0.02)               # widen the check-then-start window
            started.append(self); self.alive = True
        def is_alive(self):
            return self.alive

    ctl._new_worker = SlowStart
    threads = [threading.Thread(target=ctl._ensure_worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert len(started) == 1, len(started)


def t_a_raising_push_leaves_the_save_local_not_pinned():
    ctl, s, calls = _async_ctl()
    def boom(payload, expected_action):
        raise RuntimeError("unexpected")
    ctl._save_push = boom
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    assert ctl.drain_saves() == 1                 # the job ends, nothing escapes
    sync, err = s.sync_state(2)
    assert sync == "local" and "RuntimeError" in err
    ctl._save_push = lambda payload, expected_action: (True, None)
    assert ctl.sync_save("schedule", 2) == {"ok": True}   # not stuck in flight
    assert ctl.drain_saves() == 1 and s.sync_state(2) == (None, None)


def t_outdated_only_saves_do_not_probe_every_tick():
    ctl, s, calls = _async_ctl(post=lambda p: (False, m.WEBHOOK_OUTDATED_ERROR))
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=new")
    ctl.drain_saves()
    def probe(url):
        raise AssertionError("an outdated script is not fixed by a probe")
    assert m.webhook_recovery_tick("http://push", [ctl], probe=probe) is False


def t_pov_name_clamp_drops_a_trailing_space():
    ctl, s, calls = _async_ctl()
    ctl.pov_set("https://www.youtube.com/watch?v=p", "Mustermann Racing T am")
    ctl.drain_saves()
    assert calls[-1]["name"] == "Mustermann Racing T"   # matches the stripped sheet value


def t_a_raising_push_never_stores_the_webhook_url():
    ctl = m.SetupControl("https://script.example.test/macros/s/SECRET/exec?key=K123",
                         _hs_stub(),
                         schedule_source=_sched_with_rows([("", "JeGr", "Stint 1", 2)]))
    ctl.autostart_worker = False
    def boom(payload, expected_action):
        raise ValueError("bad url https://script.example.test/macros/s/SECRET/exec?key=K123")
    ctl._save_push = boom
    ctl.schedule_set(2, url="https://www.youtube.com/watch?v=n")
    ctl.drain_saves()
    err = ctl.schedule_source.sync_state(2)[1]
    assert "SECRET" not in err and "K123" not in err, err


# setup-assets media fill: the template-driven scan.

def t_setup_media_fill_uses_template_scan():
    import placeholders as ph
    raw = '"file":"__RACECAST_MEDIA__/intermission.mp3"'
    assert "intermission.mp3" in ph.expected_media_from_template(raw)
    assert ph.media_placeholder_for("intermission.mp3") == ph.music_placeholder_path()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
