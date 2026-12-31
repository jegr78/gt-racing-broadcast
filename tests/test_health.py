#!/usr/bin/env python3
"""Stdlib unit checks for live-failure-visibility: cookie_health, resolve_hls
error propagation, Feed phases, Relay.status() contract.
Run: python3 tests/test_health.py"""
import contextlib, importlib.util, inspect, io, json, logging, os, tempfile, time

# resolve_hls/probe_manifest take a logger, not a path. A plain logging.Logger with no
# handlers is the stand-in: its calls are no-ops without a handler.
_LOG = logging.getLogger("test_health.resolve")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "irofeeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
_cj = importlib.util.spec_from_file_location(
    "cookie_jar", os.path.join(ROOT, "src", "scripts", "cookie_jar.py"))
cookie_jar = importlib.util.module_from_spec(_cj); _cj.loader.exec_module(cookie_jar)

# These checks exercise the auto-arm path; pin it against a developer's environment.
os.environ.setdefault("RACECAST_MANUAL_FEED_ARM", "0")


def t_cookie_health_no_path():
    assert m.cookie_health(None) == {"present": False, "age_h": None, "stale": False, "needed": True}, \
        "running cookie-less (public streams) is legitimate: never stale"


def t_cookie_health_missing_file():
    h = m.cookie_health(os.path.join(HERE, "no-such-cookies.txt"))
    assert h == {"present": False, "age_h": None, "stale": False, "needed": True}


def t_cookie_health_fresh_and_stale():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cookies.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("# Netscape HTTP Cookie File\n")
        cookie_jar.record_export(path, now=1000.0)
        fresh = m.cookie_health(path, now=1000.0 + 3600)
        assert fresh == {"present": True, "age_h": 1.0, "stale": False, "needed": True}, fresh
        stale = m.cookie_health(path, now=1000.0 + 14 * 3600)
        assert stale["present"] is True and stale["stale"] is True
        assert round(stale["age_h"]) == 14


def t_a_resolve_rewriting_the_jar_does_not_make_stale_cookies_look_fresh():
    # `yt-dlp --cookies` writes the jar back on every resolve, so an mtime-based age
    # never passed 12 h mid-event and the amber banner could not fire.
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cookies.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("# Netscape HTTP Cookie File\n")
        cookie_jar.record_export(path, now=0.0)          # exported a day ago
        now = 24 * 3600.0
        os.utime(path, (now - 60, now - 60))             # a resolve, one minute ago
        h = m.cookie_health(path, now=now)
        assert h["stale"] is True and round(h["age_h"]) == 24, h


def t_an_unstamped_jar_reports_an_unknown_age_rather_than_a_fresh_one():
    # A jar from before the stamp existed is unknown, not stale: only a known, old
    # export is stale.
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cookies.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("# Netscape HTTP Cookie File\n")
        assert m.cookie_health(path) == {"present": True, "age_h": None, "stale": False, "needed": True}


def t_cookie_max_age_matches_preflight():
    # One source of truth: 12 h, same as preflight.cookies_status default.
    assert m.COOKIE_MAX_AGE_H == 12


class _FakeRun:
    def __init__(self, stdout="", stderr=""):
        self.stdout, self.stderr = stdout, stderr


def t_resolve_hls_success_returns_url_and_no_error():
    orig = m.subprocess.run
    m.subprocess.run = lambda *a, **k: _FakeRun(stdout="rcq 854 30.0\nhttps://hls.example/x.m3u8\n")
    try:
        url, err, q = m.resolve_hls("https://yt.example/x", None, _LOG)
    finally:
        m.subprocess.run = orig
    assert url == "https://hls.example/x.m3u8" and err is None
    assert q == "854p30"      # actually-served resolution parsed from yt-dlp's --print


def t_resolve_hls_failure_returns_last_stderr_line():
    orig = m.subprocess.run
    m.subprocess.run = lambda *a, **k: _FakeRun(
        stderr="WARNING: noise\nERROR: This live event will begin in 2 hours\n")
    try:
        url, err, _q = m.resolve_hls("https://yt.example/x", None, _LOG)
    finally:
        m.subprocess.run = orig
    assert url is None
    assert "live event will begin" in err


def t_resolve_hls_failure_without_stderr_says_not_live():
    orig = m.subprocess.run
    m.subprocess.run = lambda *a, **k: _FakeRun()
    try:
        url, err, _q = m.resolve_hls("https://yt.example/x", None, _LOG)
    finally:
        m.subprocess.run = orig
    assert url is None and err == "not live?"


_NO_FORMAT_ERR = ("ERROR: [youtube] abc: Requested format is not available. "
                  "Use --list-formats for a list of available formats")


def _resolve_err(stderr, status_stdout="", status_exc=None, cookies="/c/j.txt"):
    """resolve_hls against a failing resolve (`stderr`) and a live-status call that prints
    `status_stdout` (or raises `status_exc`). Returns (url, err, quality, argvs)."""
    calls = []

    def fake_run(cmd, *a, **k):
        calls.append(cmd)
        if "-g" in cmd:
            return _FakeRun(stderr=stderr)
        if status_exc is not None:
            raise status_exc
        return _FakeRun(stdout=status_stdout)
    orig = m.subprocess.run
    m.subprocess.run = fake_run
    try:
        url, err, quality = m.resolve_hls("https://yt.example/x", cookies, _LOG)
    finally:
        m.subprocess.run = orig
    return url, err, quality, calls


def t_resolve_hls_post_live_classifies_as_ended():
    # A broadcast in Post-Live Manifestless mode: the resolve fails with this stderr
    # and the live-status call prints "rcs post_live". (#621)
    url, err, q, calls = _resolve_err(_NO_FORMAT_ERR + "\n", "rcs post_live\n")
    assert url is None and q is None
    assert err == _NO_FORMAT_ERR + " (live_status post_live)", err
    assert m.classify_source_state(err) == "ended"
    assert len(calls) == 2 and calls[1] == m.ytdlp_live_status_cmd("https://yt.example/x", "/c/j.txt")


def t_resolve_hls_was_live_and_upcoming_classify():
    _u, err, _q, _c = _resolve_err(_NO_FORMAT_ERR, "rcs was_live\n")
    assert m.classify_source_state(err) == "ended", err
    _u, err, _q, _c = _resolve_err(_NO_FORMAT_ERR, "rcs is_upcoming\n")
    assert m.classify_source_state(err) == "not_live_yet", err


def t_resolve_hls_live_without_format_stays_generic():
    # A logged-out jar on a live video fails with the same text. The live status keeps
    # it apart from an ended broadcast: a generic drop, not "ended". (#621, #615)
    _u, err, _q, _c = _resolve_err(_NO_FORMAT_ERR, "rcs is_live\n")
    assert err == _NO_FORMAT_ERR + " (live_status is_live)", err
    assert m.classify_source_state(err) is None


def t_resolve_hls_unknown_or_failed_live_status_keeps_error():
    for kw in ({"status_stdout": "rcs NA\n"}, {"status_stdout": ""},
               {"status_exc": m.subprocess.TimeoutExpired("yt-dlp", 30)},
               {"status_exc": OSError("gone")}):
        _u, err, _q, calls = _resolve_err(_NO_FORMAT_ERR, **kw)
        assert err == _NO_FORMAT_ERR, (kw, err)
        assert len(calls) == 2, kw


def t_resolve_hls_other_errors_skip_the_status_call():
    # The playability reasons (bot check, rate limit, ended text) must reach the panel
    # verbatim: no second call and no suffix.
    for e in ("ERROR: [youtube] abc: Sign in to confirm you're not a bot. Use --cookies",
              "ERROR: [youtube] abc: This live event has ended.",
              "ERROR: unable to download video data: HTTP Error 429: Too Many Requests"):
        _u, err, _q, calls = _resolve_err(e + "\n", "rcs post_live\n")
        assert err == e and len(calls) == 1, (e, err, calls)


# An anonymous jar, with no login marker. (#615)
_ANON_JAR = ("# Netscape HTTP Cookie File\n"
             ".youtube.com\tTRUE\t/\tTRUE\t0\t__Secure-YNID\tv\n"
             ".youtube.com\tTRUE\t/\tFALSE\t0\tPREF\tf6=40000000\n"
             ".youtube.com\tTRUE\t/\tTRUE\t0\tSOCS\tCAI\n")
_LOGGED_IN_JAR = _ANON_JAR + ".youtube.com\tTRUE\t/\tTRUE\t0\tSAPISID\tv\n"


def _with_jar(text, fn):
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "yt-cookies.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return fn(path)


def t_resolve_hls_logged_out_jar_adds_the_cookie_hint():
    # A live video, no muxed format, a jar without login: the error that reaches
    # last_error names the fix and stays a generic drop. (#615)
    for status in ("rcs is_live\n", "rcs NA\n", ""):
        _u, err, _q, _c = _with_jar(_ANON_JAR, lambda p, s=status: _resolve_err(
            _NO_FORMAT_ERR, s, cookies=p))
        assert err.startswith(_NO_FORMAT_ERR), (status, err)
        assert err.endswith(": " + m.cookie_jar.LOGGED_OUT_HINT), (status, err)
        assert m.classify_source_state(err) is None, (status, err)


def t_resolve_hls_logged_in_or_missing_jar_gets_no_hint():
    _u, err, _q, _c = _with_jar(_LOGGED_IN_JAR, lambda p: _resolve_err(
        _NO_FORMAT_ERR, "rcs is_live\n", cookies=p))
    assert err == _NO_FORMAT_ERR + " (live_status is_live)", err
    for cookies in (None, "/c/j.txt"):             # no jar / no file: unknown, not logged out
        _u, err, _q, _c = _resolve_err(_NO_FORMAT_ERR, "rcs is_live\n", cookies=cookies)
        assert err == _NO_FORMAT_ERR + " (live_status is_live)", (cookies, err)


def t_resolve_hls_ended_or_upcoming_source_gets_no_cookie_hint():
    # The live status already explains these, so a login hint would mislead. (#621)
    for status, state in (("rcs post_live\n", "ended"), ("rcs was_live\n", "ended"),
                          ("rcs is_upcoming\n", "not_live_yet")):
        _u, err, _q, _c = _with_jar(_ANON_JAR, lambda p, s=status: _resolve_err(
            _NO_FORMAT_ERR, s, cookies=p))
        assert "racecast cookies" not in err, (status, err)
        assert m.classify_source_state(err) == state, (status, err)


def t_resolve_hls_other_errors_get_no_cookie_hint():
    e = "ERROR: unable to download video data: HTTP Error 429: Too Many Requests"
    _u, err, _q, calls = _with_jar(_ANON_JAR, lambda p: _resolve_err(e, cookies=p))
    assert err == e and len(calls) == 1, (err, calls)


def t_cookie_login_warning_only_for_a_logged_out_jar():
    # Relay startup applies preflight's rule to the jar it will use. (#615)
    msg = _with_jar(_ANON_JAR, m.cookie_login_warning)
    assert msg is not None and m.cookie_jar.LOGGED_OUT_HINT in msg, msg
    assert _with_jar(_LOGGED_IN_JAR, m.cookie_login_warning) is None
    assert m.cookie_login_warning(None) is None
    assert m.cookie_login_warning(os.path.join(HERE, "no-such-cookies.txt")) is None


def t_parse_ytdlp_live_status():
    assert m.parse_ytdlp_live_status("rcs post_live\n") == "post_live"
    assert m.parse_ytdlp_live_status("rcs is_live") == "is_live"
    assert m.parse_ytdlp_live_status("rcs NA") == "NA"
    assert m.parse_ytdlp_live_status("https://x.example/m3u8") is None
    assert m.parse_ytdlp_live_status("") is None
    assert m.parse_ytdlp_live_status(None) is None


def t_feed_initial_phase_is_idle():
    # Feed opens a per-feed log at init -> use a tempdir, not the repo tree.
    with tempfile.TemporaryDirectory() as td:
        f = m.Feed("A", 53001, 0, lambda: [], td)
    assert f.phase == "idle"
    assert f.last_error is None
    assert isinstance(f.phase_since, float)


def t_set_phase_updates_since_only_on_change():
    with tempfile.TemporaryDirectory() as td:
        f = m.Feed("A", 53001, 0, lambda: [], td)
    f._set_phase("connecting")
    assert f.phase == "connecting"
    since = f.phase_since
    f._set_phase("connecting")          # same phase -> timestamp untouched
    assert f.phase_since == since       # duration accumulates across retries
    f._set_phase("serving")
    assert f.phase == "serving" and f.phase_since >= since


def _mk_relay(td, items, cookies=None, pov_items=None):
    src = m.ScheduleSource(None, os.path.join(td, "cache.txt"), None)
    src.items = list(items)
    src.rows = [(u, "", "", i + 1) for i, u in enumerate(items)]
    pov_src = None
    if pov_items is not None:
        pov_src = m.ScheduleSource(None, os.path.join(td, "pov-cache.txt"), None)
        pov_src.items = list(pov_items)
        pov_src.rows = [(u, "", "", i + 1) for i, u in enumerate(pov_items)]
    return m.Relay(src, [53001, 53002], td, cookies,
                   pov_source=pov_src, pov_port=53003 if pov_src else None)


def t_status_reports_feed_state_age_and_error():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
        r.A._set_phase("serving")
        r.B._set_phase("connecting")
        r.B.last_error = "ERROR: This live event will begin in 2 hours"
        st = r.status()
        assert st["feeds"]["A"]["state"] == "serving"
        assert st["feeds"]["B"]["state"] == "connecting"
        assert st["feeds"]["B"]["last_error"].startswith("ERROR:")
        assert st["feeds"]["A"]["last_error"] is None
        assert st["feeds"]["A"]["state_age_s"] >= 0
        # existing keys unchanged
        assert st["feeds"]["A"]["stint"] == 1 and st["feeds"]["A"]["port"] == 53001
        assert st["cookies"] is False


def t_status_live_and_league_block():
    # Takeover reads the on-air feed/stint + league key from /status so producer B
    # never has to guess.
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b", "c", "d"])   # A idx0/stint1, B idx1/stint2
        r.sheet_id = "SHEET123"
        st = r.status()
        assert st["live"] == {"feed": "A", "stint": 1, "mode": "race"}
        assert st["league"] == {"sheet_id": "SHEET123", "name": ""}
        r.A.idx = 2                               # after a handover B (idx1/stint2) is on air
        r.on_air_row = 1                          # a real handover advances the DISPLAY row too
        assert r.status()["live"] == {"feed": "B", "stint": 2, "mode": "race"}


def t_status_league_sheet_id_none_when_unset():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b"])
        assert r.status()["league"] == {"sheet_id": None, "name": ""}


def t_status_includes_producer_name():
    # The takeover names the outgoing producer A from /status. (#317)
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b"])
        assert r.status()["producer"] == ""        # default: unset -> hostname elsewhere
        r.producer_name = "Bob"
        assert r.status()["producer"] == "Bob"


def t_stream_transition_only_genuine_bool_changes():
    assert m.stream_transition(False, True) == "started"
    assert m.stream_transition(True, False) == "stopped"
    # None on either side (baseline / OBS-unreachable blip) = no event
    for prev, cur in ((None, True), (True, None), (None, False), (None, None),
                      (True, True), (False, False)):
        assert m.stream_transition(prev, cur) is None, (prev, cur)


def t_stream_event_log_line_formats():
    # Start: kbps appended when known. The first sample is a partial-window estimate,
    # hence the '~'.
    assert m.stream_event_log_line(True) == "OBS stream output started"
    assert (m.stream_event_log_line(True, kbps=4520.4)
            == "OBS stream output started: upstream ~4520 kbps")
    # Stop: uptime appended when known; H/M/S rollover + sub-minute forms.
    assert m.stream_event_log_line(False) == "OBS stream output stopped"
    assert (m.stream_event_log_line(False, uptime_s=1000.0)
            == "OBS stream output stopped after 16m 40s")
    assert (m.stream_event_log_line(False, uptime_s=3672.0)
            == "OBS stream output stopped after 1h 01m 12s")
    assert (m.stream_event_log_line(False, uptime_s=42.0)
            == "OBS stream output stopped after 42s")
    assert m.stream_event_log_line(False, uptime_s=-3.0) == "OBS stream output stopped", \
        "negative or None uptime is dropped, not rendered"


def t_on_stream_transition_logs_relay_line_with_uptime():
    # The transition is greppable in the relay log: a start line with upstream kbps
    # and a stop line with the uptime.
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b"])
        recs = []
        handler = logging.Handler()
        handler.emit = lambda rec: recs.append(rec.getMessage())
        prev_level = m.LOG.level
        m.LOG.setLevel(logging.INFO)
        m.LOG.addHandler(handler)
        try:
            r._on_stream_transition("started", now=1000.0, kbps=4520.0)
            r._on_stream_transition("stopped", now=2000.0)
        finally:
            m.LOG.removeHandler(handler)
            m.LOG.setLevel(prev_level)
        assert recs == ["OBS stream output started: upstream ~4520 kbps",
                        "OBS stream output stopped after 16m 40s"], recs


def t_discord_health_payload_producer_in_footer():
    p = m.discord_health_payload("red", ["Feed A down"], prev_level="green",
                                 event_title="GTEC R4", producer="Bob")
    assert p["embeds"][0]["footer"]["text"] == "GTEC R4 · Bob"
    only_prod = m.discord_health_payload("red", ["x"], producer="Bob")
    assert only_prod["embeds"][0]["footer"]["text"] == "Bob"
    neither = m.discord_health_payload("red", ["x"])
    assert "footer" not in neither["embeds"][0]


def t_on_stream_transition_records_health_event_with_producer():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b"])
        r.producer_name = "Bob"                    # no webhook URL -> _discord_post no-ops
        r.health_store = m.HealthStore(os.path.join(td, "h.db"))
        try:
            r._on_stream_transition("started", now=1000.0)
            r._on_stream_transition("stopped", now=2000.0)
            evs = r.health_store.events(0, 1e12)
            assert [e["type"] for e in evs] == ["obs_stream_start", "obs_stream_stop"]
            assert all(e["producer"] == "Bob" for e in evs)
        finally:
            r.health_store.close()


def t_status_cookies_health_no_cookies():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a"])
        st = r.status()
        assert st["cookies_health"] == {"present": False, "age_h": None, "stale": False, "needed": True}


def t_status_cookies_health_stale_file():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "cookies.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("x\n")
        cookie_jar.record_export(path, now=time.time() - 14 * 3600)
        r = _mk_relay(td, ["https://youtu.be/a"], cookies=path)
        st = r.status()
        assert st["cookies_health"]["present"] is True
        assert st["cookies_health"]["stale"] is True


def _old_jar(td, hours=14):
    path = os.path.join(td, "cookies.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("x\n")
    cookie_jar.record_export(path, now=time.time() - hours * 3600)
    return path


def t_old_cookies_are_not_stale_when_no_feed_needs_them():
    # #1091: the age only matters when a YouTube feed resolves through yt-dlp.
    with tempfile.TemporaryDirectory() as td:
        path = _old_jar(td)
        h = m.cookie_health(path, needed=False)
        assert h["present"] is True and round(h["age_h"]) == 14, h
        assert h["stale"] is False and h["needed"] is False, h
        assert m.cookie_health(path, needed=True)["stale"] is True


def t_youtube_cookies_needed_only_for_youtube_feed_sources():
    need = m.youtube_cookies_needed
    assert need([]) is False
    assert need(["", "  ", "local:"]) is False, "blank planned stints and the capture card"
    assert need(["https://www.twitch.tv/somebody"]) is False
    assert need(["https://www.twitch.tv/a", "https://youtu.be/x"]) is True
    assert need(["https://www.youtube.com/@channel/live"]) is True
    assert need(["UCabcdefghijklmnopqrstuv"]) is True, "a bare channel id is YouTube"
    assert need([None, "local:"]) is False


def t_relay_cookies_needed_reads_schedule_qualifying_and_pov():
    import types
    def src(items):
        return types.SimpleNamespace(get=lambda: list(items))
    rel = types.SimpleNamespace(race_source=src(["https://www.twitch.tv/a"]),
                                qual_source=None, pov_source=None)
    assert m.Relay.cookies_needed(rel) is False
    rel.qual_source = src(["https://youtu.be/q"])
    assert m.Relay.cookies_needed(rel) is True
    solo = types.SimpleNamespace(race_source=None, qual_source=None,
                                 pov_source=src(["https://youtu.be/pov"]))
    assert m.Relay.cookies_needed(solo) is True, "a YouTube POV needs them in solo too"
    solo.pov_source = src([""])
    assert m.Relay.cookies_needed(solo) is False

    def boom():
        raise RuntimeError("sheet gone")
    broken = types.SimpleNamespace(race_source=types.SimpleNamespace(get=boom),
                                   qual_source=None, pov_source=None)
    assert m.Relay.cookies_needed(broken) is False


def t_status_cookie_banner_stays_quiet_without_a_youtube_feed():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://www.twitch.tv/a", "local:"], cookies=_old_jar(td))
        ch = r.status()["cookies_health"]
        assert ch["needed"] is False and ch["stale"] is False, ch
        assert r._health_facts(time.time())["cookies_stale"] is False


def t_status_pov_stopped_when_paused_with_age():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a"], pov_items=["https://youtu.be/p"])
        st = r.status()                      # POV starts paused
        assert st["pov"]["state"] == "stopped"
        assert st["pov"]["state_age_s"] >= 0
        assert st["pov"]["url"] == "https://youtu.be/p"   # existing key kept


def t_cookie_health_vanished_file_treated_as_absent():
    # The cookies file can be swapped or deleted mid-poll, so this must degrade to
    # absent and never raise.
    with tempfile.TemporaryDirectory() as td:
        gone = os.path.join(td, "soon-gone.txt")
        with open(gone, "w", encoding="utf-8") as fh:
            fh.write("x\n")
        os.remove(gone)
        assert m.cookie_health(gone) == {"present": False, "age_h": None, "stale": False, "needed": True}


# Live OBS-reachability probe behind /status's obs.reachable.
def t_should_probe_obs_throttles_and_respects_inflight():
    # first call (last_ts=0, idle) -> probe
    assert m.should_probe_obs(0.0, False, 1000.0, 5.0) is True
    # within the interval -> skip
    assert m.should_probe_obs(998.0, False, 1000.0, 5.0) is False
    # interval elapsed -> probe again (>= boundary counts)
    assert m.should_probe_obs(995.0, False, 1000.0, 5.0) is True
    # a probe already in flight -> never launch a second
    assert m.should_probe_obs(0.0, True, 1000.0, 5.0) is False


class _FakeObs:
    """Stand-in for the obs_ws module: get_health_stats() returns
    (reachable, stats, note). stats defaults to {} (no OBS metrics)."""
    def __init__(self, reachable, note, stats=None):
        self._result = (reachable, dict(stats or {}), note)
        self.calls = 0

    def get_health_stats(self):
        self.calls += 1
        return self._result

    def stream_kbps(self, *args, **kwargs):
        return None


def t_status_obs_field_reports_probed_reachability():
    # status() surfaces self.obs_reachable verbatim; the default before any probe is
    # None, which the panel renders as no banner.
    orig = m._obs_ws
    m._obs_ws = None                       # disable the live probe for determinism
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            assert r.status()["obs"] == {"reachable": None, "note": None, "stream_active": None}
            r.obs_reachable = False
            r.obs_note = "OBS WebSocket not reachable on 127.0.0.1:4455 (OBS not running?)"
            st = r.status()
            assert st["obs"]["reachable"] is False
            assert "not reachable" in st["obs"]["note"]
            r.obs_reachable = True
            r.obs_note = None
            assert r.status()["obs"] == {"reachable": True, "note": None, "stream_active": None}
    finally:
        m._obs_ws = orig


def t_run_obs_probe_records_live_result_and_clears_inflight():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._obs_probe_running = True               # as set by _maybe_probe_obs
            m._obs_ws = _FakeObs(True, "")
            r._run_obs_probe()
            assert r.obs_reachable is True
            assert r.obs_note is None                 # "" normalizes to None
            assert r._obs_probe_running is False
            # an unreachable result records the reason and stays False
            r._obs_probe_running = True
            m._obs_ws = _FakeObs(False, "OBS not running?")
            r._run_obs_probe()
            assert r.obs_reachable is False
            assert r.obs_note == "OBS not running?"
            assert r._obs_probe_running is False
    finally:
        m._obs_ws = orig


def t_every_reachable_obs_probe_keeps_a_mixed_mic_muted():
    # #721 wiring: the probe (every OBS_PROBE_INTERVAL_S) is what re-mutes the OBS mic.
    class MicFakeObs(_FakeObs):
        COMMENTARY_MIC_INPUT = "Commentary Mic Device"

        def __init__(self, reachable):
            super().__init__(reachable, "")
            self.sets = []

        def get_input_mute(self, name):
            return False, ""

        def set_input_mute(self, name, muted):
            self.sets.append((name, muted))
            return True, ""
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["local:", "https://youtu.be/b"])
            r.manages_mic, r.mixes_mic = (lambda: True), (lambda: True)
            m._obs_ws = MicFakeObs(False)
            r._obs_probe_running = True
            r._run_obs_probe()
            assert m._obs_ws.sets == [], "an unreachable OBS is not asked to mute"
            m._obs_ws = MicFakeObs(True)
            r._obs_probe_running = True
            r._run_obs_probe()
            assert m._obs_ws.sets == [("Commentary Mic Device", True)], m._obs_ws.sets
    finally:
        m._obs_ws = orig


def t_run_obs_probe_latches_stream_expected():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            assert r.stream_expected is False
            # OBS reachable but NOT streaming -> latch stays False (pre-show).
            r._obs_probe_running = True
            m._obs_ws = _FakeObs(True, "", {"stream_active": False})
            r._run_obs_probe()
            assert r.stream_expected is False
            # OBS goes live -> latch sets True and stays True after it stops again.
            r._obs_probe_running = True
            m._obs_ws = _FakeObs(True, "", {"stream_active": True})
            r._run_obs_probe()
            assert r.stream_expected is True
            r._obs_probe_running = True
            m._obs_ws = _FakeObs(True, "", {"stream_active": False})
            r._run_obs_probe()
            assert r.stream_expected is True          # latched: survives going off air
    finally:
        m._obs_ws = orig


def t_maybe_probe_obs_is_noop_without_client():
    orig = m._obs_ws
    m._obs_ws = None
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._maybe_probe_obs(1000.0)
            assert r.obs_reachable is None
            assert r._obs_probe_running is False
    finally:
        m._obs_ws = orig


def t_maybe_probe_obs_throttles_repeat_calls():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            fake = _FakeObs(True, "")
            m._obs_ws = fake
            t = r._maybe_probe_obs(1000.0)
            assert t is not None; t.join(timeout=2)
            assert fake.calls == 1
            # immediate second call within the interval must not re-probe
            assert r._maybe_probe_obs(1001.0) is None
            assert fake.calls == 1
            # past the interval -> a fresh probe runs
            t = r._maybe_probe_obs(1000.0 + m.OBS_PROBE_INTERVAL_S + 0.1)
            assert t is not None; t.join(timeout=2)
            assert fake.calls == 2
    finally:
        m._obs_ws = orig


def t_maybe_probe_obs_disabled_returns_none_without_client():
    orig = m._obs_ws
    m._obs_ws = None
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            assert r._maybe_probe_obs(1000.0) is None
    finally:
        m._obs_ws = orig


# Aggregate health on the heartbeat: pure evaluation, transition, payload.
def _facts(**kw):
    base = {"feeds_down": [], "feeds_connecting_long": [], "cookies_stale": False,
            "obs_reachable": True, "tailscale_present": True}
    base.update(kw)
    return base


def t_aggregate_health_green_when_all_ok():
    h = m.aggregate_health(_facts())
    assert h["level"] == "green" and h["reasons"] == []


def t_aggregate_health_red_on_feed_down():
    h = m.aggregate_health(_facts(feeds_down=["A"]))
    assert h["level"] == "red"
    assert any("Feed A" in r and "down" in r.lower() for r in h["reasons"])


def t_aggregate_health_simulcast_youtube_down_is_red_twitch_down_is_yellow():
    yt = m.aggregate_health(_facts(simulcast_down={"youtube": "retrying"}))
    assert yt["level"] == "red" and any("YouTube" in r for r in yt["reasons"]), yt
    tw = m.aggregate_health(_facts(simulcast_down={"twitch": "retrying"}))
    assert tw["level"] == "yellow" and any("Twitch" in r for r in tw["reasons"]), tw


def t_aggregate_health_simulcast_bitrate_over_twitch_is_yellow():
    h = m.aggregate_health(_facts(simulcast_kbps_over=8000))
    assert h["level"] == "yellow" and any("8000 kbps" in r for r in h["reasons"]), h


def t_simulcast_down_fact_waits_out_the_connect_grace():
    now = 1000.0
    st = {"publishing": True, "targets": {
        "youtube": {"state": "live", "down_since": None},
        "twitch": {"state": "retrying", "down_since": now - 5}}}
    assert m.simulcast_down_fact(st, now) == {}, "a fresh retry is still within the grace"
    st["targets"]["twitch"]["down_since"] = now - m.SIMULCAST_DOWN_GRACE_S - 1
    assert m.simulcast_down_fact(st, now) == {"twitch": "retrying"}
    assert m.simulcast_down_fact(dict(st, publishing=False), now) == {}, "no alarm while OBS is off"
    assert m.simulcast_down_fact(None, now) == {}


def t_simulcast_down_fact_counts_a_platform_without_a_key():
    now = 1000.0
    st = {"publishing": True, "publishing_since": now - m.SIMULCAST_DOWN_GRACE_S - 1, "targets": {}}
    assert m.simulcast_down_fact(st, now) == {"youtube": "no key", "twitch": "no key"}, \
        "OBS streaming to a daemon without keys reaches nobody"
    st["publishing_since"] = now - 2
    assert m.simulcast_down_fact(st, now) == {}, "within the grace while Start Part hands the keys"


def t_aggregate_health_yellow_causes():
    # each non-feed-down problem is yellow on its own
    assert m.aggregate_health(_facts(obs_reachable=False))["level"] == "yellow"
    assert m.aggregate_health(_facts(cookies_stale=True))["level"] == "yellow"
    assert m.aggregate_health(_facts(tailscale_present=False))["level"] == "yellow"
    assert m.aggregate_health(_facts(feeds_connecting_long=["B"]))["level"] == "yellow"


def t_aggregate_health_yellow_when_rebuilds_stood_down():
    # A stood-down auto-rebuild is a yellow naming the feed and, when OBS reports it,
    # the frame rate the producer host renders. (#582)
    h = m.aggregate_health(_facts(rebuilds_stood_down={"A": 44.2}))
    assert h["level"] == "yellow"
    assert h["reasons"] == ["Feed A rebuild ineffective: 3 OBS rebuilds did not clear "
                            "the stall (producer host renders 44 fps); auto-rebuild paused"]
    h = m.aggregate_health(_facts(rebuilds_stood_down={"B": None}))
    assert h["reasons"] == ["Feed B rebuild ineffective: 3 OBS rebuilds did not clear "
                            "the stall; auto-rebuild paused"]
    assert m.aggregate_health(_facts(rebuilds_stood_down={}))["level"] == "green"


def t_aggregate_health_obs_unknown_is_not_yellow():
    # obs_reachable None = not probed yet -> must not raise a false alarm
    assert m.aggregate_health(_facts(obs_reachable=None))["level"] == "green"


def t_aggregate_health_red_lists_underlying_yellows():
    h = m.aggregate_health(_facts(feeds_down=["A"], cookies_stale=True))
    assert h["level"] == "red"
    assert any("Feed A" in r for r in h["reasons"])
    assert any("cookie" in r.lower() for r in h["reasons"])


def t_feed_health_state_ok_when_not_dropped():
    # A feed that is not dropped is never "down", regardless of served/since.
    now = 1000.0
    assert m.feed_health_state(False, None, False, now) == "ok"
    assert m.feed_health_state(False, now - 999, True, now) == "ok"


def t_feed_health_state_never_served_is_connecting():
    # Never delivered a stable picture -> cannot have lost one. Even past the grace
    # window it stays connecting (yellow), never down (red).
    now = 1000.0
    assert m.feed_health_state(True, now - 999, False, now) == "connecting"


def t_feed_health_state_within_grace_is_connecting():
    # Served, then dropped, but still inside the grace window -> connecting, not down,
    # so a self-healing reconnect blip never reaches CRITICAL.
    now = 1000.0
    assert m.feed_health_state(True, now - 5, True, now,
                               grace_s=m.HEALTH_DROP_GRACE_S) == "connecting"
    assert m.feed_health_state(True, None, True, now) == "connecting", \
        "missing timestamp is treated as just-dropped (within grace)"


def t_feed_health_state_down_after_grace_when_served():
    # Served a stable picture, then dropped continuously past the grace window
    # -> genuine loss -> down (red), and the crew gets paged.
    now = 1000.0
    assert m.feed_health_state(True, now - (m.HEALTH_DROP_GRACE_S + 1), True, now) == "down"


def t_health_grace_is_one_heartbeat_interval():
    # Grace = 30 s = one heartbeat interval.
    assert m.HEALTH_DROP_GRACE_S == 30
    assert m.HEALTH_DROP_GRACE_S == m.HEARTBEAT_INTERVAL_S
    assert m.HEALTH_SERVED_OK_S == 10


def t_connecting_settle_is_below_grace():
    # The yellow "stuck connecting" settle window must sit below the red grace so a
    # drop still surfaces yellow before it escalates to red.
    assert 0 < m.HEALTH_CONNECTING_SETTLE_S < m.HEALTH_DROP_GRACE_S


def t_drop_connecting_notifiable_blip_suppressed():
    # A served feed that just dropped is a silent blip until it has stayed down past
    # the settle window, so a reconnect that self-heals within a heartbeat never pings.
    now = 1000.0
    s = m.HEALTH_CONNECTING_SETTLE_S
    # within the settle window -> silent (NOT notifiable)
    assert m.drop_connecting_notifiable(True, now - (s - 1), now) is False
    # past the settle window -> a genuinely stuck reconnect -> notifiable
    assert m.drop_connecting_notifiable(True, now - (s + 1), now) is True
    assert m.drop_connecting_notifiable(False, None, now) is True, \
        "a never-served / not-yet-dropped connecting feed is unchanged (notifiable)"
    # missing timestamp is treated as just-dropped -> still a blip
    assert m.drop_connecting_notifiable(True, None, now) is False


def t_health_facts_quick_reconnect_blip_not_yellow():
    # A served feed that dropped a few seconds ago is reconnecting, so it must not
    # surface as "stuck connecting" and make the heartbeat @here a blip that self-heals.
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._maybe_probe_obs = lambda now: None
            r.obs_reachable = True
            now = time.time()
            r.A.dropped = True
            r.A.served_ok = True                       # HAD a stable picture
            r.A.dropped_since = now - 3                 # dropped 3 s ago (reconnecting)
            facts = r._health_facts(now)
            assert "A" not in facts["feeds_connecting_long"]
            assert m.aggregate_health(facts)["level"] == "green"
    finally:
        m.detect_tailscale_ip = orig


def t_health_facts_stuck_reconnect_past_settle_is_yellow():
    # A served feed still not reconnected past the settle window, but inside the red
    # grace, is a genuine "stuck connecting" -> yellow before it escalates to red.
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._maybe_probe_obs = lambda now: None
            r.obs_reachable = True
            now = time.time()
            r.A.dropped = True
            r.A.served_ok = True
            r.A.dropped_since = now - (m.HEALTH_CONNECTING_SETTLE_S + 2)
            facts = r._health_facts(now)
            assert "A" in facts["feeds_connecting_long"]
            assert "A" not in facts["feeds_down"]       # not yet red
            assert m.aggregate_health(facts)["level"] == "yellow"
    finally:
        m.detect_tailscale_ip = orig


def t_health_facts_demo_feed_never_red():
    # A feed whose serve never lasted long enough (served_ok False) and has been
    # dropped for a long time must not land in feeds_down, so no CRITICAL.
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._maybe_probe_obs = lambda now: None
            r.obs_reachable = True
            now = time.time()
            r.A.dropped = True
            r.A.served_ok = False
            r.A.dropped_since = now - 600          # long gone, but never served
            facts = r._health_facts(now)
            assert "A" not in facts["feeds_down"]
            assert m.aggregate_health(facts)["level"] != "red"
    finally:
        m.detect_tailscale_ip = orig


def t_health_facts_sustained_loss_is_red():
    # A feed that did serve a stable picture and then dropped past the grace window
    # is a genuine loss -> feeds_down -> red.
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r._maybe_probe_obs = lambda now: None
            r.obs_reachable = True
            now = time.time()
            r.A.dropped = True
            r.A.served_ok = True
            r.A.dropped_since = now - (m.HEALTH_DROP_GRACE_S + 5)
            facts = r._health_facts(now)
            assert "A" in facts["feeds_down"]
            assert m.aggregate_health(facts)["level"] == "red"
    finally:
        m.detect_tailscale_ip = orig


def t_health_should_notify_transitions_only():
    # first tick: announce only a non-green baseline
    assert m.health_should_notify(None, "green") is False
    assert m.health_should_notify(None, "red") is True
    # no change -> silent (anti-spam over a multi-hour race)
    assert m.health_should_notify("red", "red") is False
    assert m.health_should_notify("green", "green") is False
    # any change -> notify (degrade AND recover)
    assert m.health_should_notify("green", "yellow") is True
    assert m.health_should_notify("red", "green") is True
    assert m.health_should_notify("yellow", "red") is True


def t_discord_health_payload_shape_and_color():
    red = m.discord_health_payload("red", ["Feed A down"], prev_level="green")
    emb = red["embeds"][0]
    assert emb["color"] == m.HEALTH_COLORS["red"]
    assert "Feed A down" in emb["description"]
    # recovery wording when returning to green
    ok = m.discord_health_payload("green", [], prev_level="red")
    assert ok["embeds"][0]["color"] == m.HEALTH_COLORS["green"]
    assert "recover" in (ok["embeds"][0]["title"] + ok["embeds"][0]["description"]).lower()


def t_discord_health_payload_event_title_footer():
    # A non-empty event title rides along as the embed footer; empty means no footer
    # at all. (#207)
    with_title = m.discord_health_payload("red", ["Feed A down"], prev_level="green",
                                          event_title="GTEC - Round 4")
    assert with_title["embeds"][0]["footer"] == {"text": "GTEC - Round 4"}
    without = m.discord_health_payload("red", ["Feed A down"], prev_level="green")
    assert "footer" not in without["embeds"][0]


def t_discord_health_payload_pings_here_on_every_level():
    # @here must live in top-level `content` because Discord ignores mentions inside
    # embeds, and allowed_mentions must permit it. Fires on degraded and on recovery.
    for level, prev in (("red", "green"), ("yellow", "green"), ("green", "red")):
        p = m.discord_health_payload(level, ["x"], prev_level=prev)
        assert p["content"] == "@here"
        assert "everyone" in p["allowed_mentions"]["parse"]


def t_status_includes_health():
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"     # present -> no false yellow in CI
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            # status() kicks off a throttled async OBS probe that can finish and
            # overwrite obs_reachable before status() reads the health facts. Disable
            # it so the assertion reflects the value set here, not a probe race.
            r._maybe_probe_obs = lambda now: None
            r.obs_reachable = True
            h = r.status()["health"]
            assert h["level"] == "green" and h["reasons"] == [] and "since_s" in h
            # A served feed that dropped past the grace window -> red.
            r.A.dropped = True                        # lost a live feed
            r.A.served_ok = True                      # it HAD a stable picture
            r.A.dropped_since = time.time() - (m.HEALTH_DROP_GRACE_S + 5)
            assert r.status()["health"]["level"] == "red"
    finally:
        m.detect_tailscale_ip = orig


def t_status_refresh_does_not_consume_notification_baseline():
    # /status refreshes the displayed level every 2 s but must never advance the
    # webhook baseline, or the 30 s heartbeat would miss the transition.
    orig = m.detect_tailscale_ip
    m.detect_tailscale_ip = lambda: "100.64.0.9"
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["https://youtu.be/a", "https://youtu.be/b"])
            r.obs_reachable = True
            r.A.dropped = True
            r.A.served_ok = True
            r.A.dropped_since = time.time() - (m.HEALTH_DROP_GRACE_S + 5)
            r.status(); r.status()
            assert r.health_level == "red"            # display followed the drop
            assert r._notified_level is None          # baseline untouched by /status
            assert m.health_should_notify(r._notified_level, r.health_level) is True
    finally:
        m.detect_tailscale_ip = orig


def t_send_health_webhook_noop_without_url():
    # No URL configured -> push disabled, never raises (health display still works).
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a"])
        assert r.discord_webhook_url is None
        r._send_health_webhook("red", ["Feed A down"], None)   # must not raise


def t_send_health_webhook_sets_user_agent():
    # Discord sits behind Cloudflare, which 403s the default "Python-urllib/x.y"
    # User-Agent, so the POST silently never arrives without an explicit one.
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a"])
        r.discord_webhook_url = "https://discord.test/api/webhooks/1/abc"
        r.event_running = lambda: True
        captured = {}

        class _Resp:
            def read(self): return b""

        def fake_urlopen(req, timeout=None):
            captured["req"] = req
            return _Resp()

        orig = m.urlopen
        m.urlopen = fake_urlopen
        try:
            r._send_health_webhook("red", ["Feed A down"], None)
        finally:
            m.urlopen = orig
        ua = captured["req"].get_header("User-agent")
        assert ua and "racecast" in ua.lower(), ua


# Auto-failover to the Intermission scene on confirmed on-air feed loss (#378).
def t_auto_failover_disabled_by_default():
    # Opt-in: absent, empty or falsey -> OFF; only an explicit truthy token arms it.
    assert m.auto_failover_enabled({}) is False
    assert m.auto_failover_enabled({"RACECAST_AUTO_FAILOVER": ""}) is False
    for off in ("0", "false", "no", "off", "  Off "):
        assert m.auto_failover_enabled({"RACECAST_AUTO_FAILOVER": off}) is False, off
    for on in ("1", "true", "YES", "on", " On "):
        assert m.auto_failover_enabled({"RACECAST_AUTO_FAILOVER": on}) is True, on


def t_should_failover_fires_on_confirmed_on_air_loss():
    # armed + on-air feed confirmed down + OBS still on the on-air scene + not yet
    # failed over -> flip.
    assert m.should_failover(True, True, "Stint",
                             on_air_scene="Stint", already_failed_over=False) is True


def t_should_failover_quiet_when_disabled():
    assert m.should_failover(False, True, "Stint",
                             on_air_scene="Stint", already_failed_over=False) is False


def t_should_failover_quiet_when_on_air_not_down():
    assert m.should_failover(True, False, "Stint",
                             on_air_scene="Stint", already_failed_over=False) is False


def t_should_failover_quiet_when_obs_not_on_air_scene():
    # Do not yank the program if the producer already moved OBS off the feed scene.
    # This is also why a second tick will not re-fire.
    assert m.should_failover(True, True, "Intermission",
                             on_air_scene="Stint", already_failed_over=False) is False
    assert m.should_failover(True, True, None,
                             on_air_scene="Stint", already_failed_over=False) is False


def t_should_failover_quiet_when_already_failed_over():
    # Fire ONCE: the latch blocks a re-fire until a manual return re-arms it.
    assert m.should_failover(True, True, "Stint",
                             on_air_scene="Stint", already_failed_over=True) is False


def t_discord_failover_payload_has_here_ping_and_names_scene():
    p = m.discord_failover_payload("A", "Intermission",
                                   event_title="6h Spa", producer="Bob")
    assert p["content"] == "@here"
    assert p["allowed_mentions"] == {"parse": ["everyone"]}
    embed = p["embeds"][0]
    assert "Intermission" in embed["description"]
    assert "Feed A" in embed["description"]
    assert embed["footer"]["text"] == "6h Spa · Bob"


class _FailoverObs:
    """obs_ws stand-in for the auto-failover path: records the program scene and
    the scene switches. `scene` is the current program scene; set_current_program_scene
    mutates it (so the next read reflects the flip)."""
    STINT_SCENE = "Stint"
    INTERMISSION_SCENE = "Intermission"

    def __init__(self, scene="Stint", reachable=True):
        self.scene = scene
        self.reachable = reachable
        self.switches = []

    def get_current_program_scene(self, *a, **k):
        if not self.reachable:
            return None, "OBS not running?"
        return self.scene, ""

    def set_current_program_scene(self, scene, *a, **k):
        if not self.reachable:
            return False, "OBS not running?"
        self.switches.append(scene)
        self.scene = scene
        return True, ""


def _arm_on_air_down(r):
    """Put feed A (on air) into the confirmed-down ('down') health state."""
    r.A._set_phase("serving")
    r.A.served_ok = True
    r.A.dropped = True
    r.A.dropped_since = time.time() - (m.HEALTH_DROP_GRACE_S + 5)
    r.A.paused = False


def t_auto_failover_flips_to_intermission_once_and_notifies():
    orig = m._obs_ws
    posts = []
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])      # A on air (idx0)
            r.auto_failover = True
            r._discord_post = lambda payload, what: posts.append((what, payload))
            fake = _FailoverObs(scene="Stint")
            m._obs_ws = fake
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())
            assert fake.switches == ["Intermission"]
            assert r._failed_over is True
            assert posts and posts[0][1]["content"] == "@here"
            # A second tick must NOT re-fire (latched; and OBS is now on Intermission)
            r._maybe_auto_failover(time.time())
            assert fake.switches == ["Intermission"]
            assert len(posts) == 1
    finally:
        m._obs_ws = orig


def t_auto_failover_does_not_fire_when_disabled():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])
            r.auto_failover = False
            fake = _FailoverObs(scene="Stint")
            m._obs_ws = fake
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())
            assert fake.switches == []
            assert r._failed_over is False
    finally:
        m._obs_ws = orig


def t_auto_failover_quiet_when_obs_already_off_feed_scene():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])
            r.auto_failover = True
            fake = _FailoverObs(scene="Intermission")   # producer already moved off
            m._obs_ws = fake
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())
            assert fake.switches == []
            assert r._failed_over is False
    finally:
        m._obs_ws = orig


def t_auto_failover_re_arms_after_manual_return():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])
            r.auto_failover = True
            r._discord_post = lambda *a, **k: None
            fake = _FailoverObs(scene="Stint")
            m._obs_ws = fake
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())
            assert fake.switches == ["Intermission"] and r._failed_over is True
            # Producer manually returns to the feed scene; feed has recovered.
            fake.scene = "Stint"
            r.A.dropped = False
            r._maybe_auto_failover(time.time())
            assert r._failed_over is False            # re-armed
            # Feed dies again -> a fresh failover is allowed.
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())
            assert fake.switches == ["Intermission", "Intermission"]
    finally:
        m._obs_ws = orig


def t_auto_failover_obs_unreachable_is_quiet_no_crash():
    orig = m._obs_ws
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])
            r.auto_failover = True
            fake = _FailoverObs(scene="Stint", reachable=False)
            m._obs_ws = fake
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())        # must not raise
            assert fake.switches == []
            assert r._failed_over is False
    finally:
        m._obs_ws = orig


def t_auto_failover_noop_without_obs_module():
    orig = m._obs_ws
    m._obs_ws = None
    try:
        with tempfile.TemporaryDirectory() as td:
            r = _mk_relay(td, ["a", "b"])
            r.auto_failover = True
            _arm_on_air_down(r)
            r._maybe_auto_failover(time.time())        # must not raise
            assert r._failed_over is False
    finally:
        m._obs_ws = orig


def t_event_stop_argv():
    # frozen: re-invoke the binary itself
    assert m.event_stop_argv(True, "/opt/racecast", "/ignored") == \
        ["/opt/racecast", "event", "stop"]
    # source: python runs ../racecast.py relative to the relay script dir
    argv = m.event_stop_argv(False, "/usr/bin/python3", "/repo/src/relay")
    assert argv[0] == "/usr/bin/python3" and argv[1].endswith("racecast.py")
    assert argv[-2:] == ["event", "stop"]
    assert "src/relay/../racecast.py".split("/")[-1] in argv[1]


def t_the_spawned_event_stop_writes_its_output_to_the_relay_log_dir():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://youtu.be/a"])
        with open(os.path.join(td, "event-stop.log"), "wb") as fh:
            fh.write(b"previous event\n")
        seen = {}

        def popen(argv, **kw):
            seen["out"], seen["err"] = kw["stdout"], kw["stderr"]
            kw["stdout"].write(b"Report sent to Discord.\n")
        orig = m.subprocess.Popen
        m.subprocess.Popen = popen
        try:
            r._spawn_event_stop()
        finally:
            m.subprocess.Popen = orig
        assert seen["err"] == m.subprocess.STDOUT and seen["out"].closed, seen
        log = os.path.join(td, "event-stop.log")
        with open(log, "rb") as fh:
            body = fh.read()
        assert b"Report sent" in body, "the auto-stop leaves a readable trace"
        assert b"previous event" not in body, "each auto-stop replaces the log, so it stays bounded"


def t_classify_source_state():
    # Twitch: channel offline / not live yet.
    assert m.classify_source_state(
        "error: No playable streams found on this URL: twitch.tv/kekko") == "not_live_yet"
    # yt-dlp YouTube: channel not currently live.
    assert m.classify_source_state("ERROR: [youtube] abc: The channel is not currently live") == "not_live_yet"
    assert m.classify_source_state("not live?") is None       # ambiguous fallback -> generic
    # YouTube: broadcast over.
    assert m.classify_source_state("ERROR: [youtube] sgoDA5E4aJ0: This live event has ended.") == "ended"
    # Generic / transient -> None (unchanged behaviour).
    assert m.classify_source_state("HTTP Error 429: Too Many Requests") is None
    assert m.classify_source_state("HTTP Error 403: Forbidden") is None
    assert m.classify_source_state("") is None
    assert m.classify_source_state(None) is None


def t_aggregate_health_not_live_yet_distinct_reason():
    h = m.aggregate_health(_facts(feeds_connecting_long=["A"],
                                  feed_source_states={"A": "not_live_yet"}))
    assert h["level"] == "yellow"                              # severity unchanged
    assert any("source not live yet" in r for r in h["reasons"])
    assert not any("stuck connecting" in r for r in h["reasons"])


def t_aggregate_health_ended_distinct_reason():
    h = m.aggregate_health(_facts(feeds_down=["A"], feed_source_states={"A": "ended"}))
    assert h["level"] == "red"                                # ended is still a genuine loss
    assert any("live stream ENDED" in r for r in h["reasons"])
    assert not any("lost the live stream" in r for r in h["reasons"])


def t_aggregate_health_reasons_unchanged_without_source_states():
    # No feed_source_states -> the existing generic reasons (backward compat).
    assert any("lost the live stream" in r
               for r in m.aggregate_health(_facts(feeds_down=["A"]))["reasons"])
    assert any("stuck connecting" in r
               for r in m.aggregate_health(_facts(feeds_connecting_long=["B"]))["reasons"])


def t_churn_at_here_suppressed_predicate():
    assert m.churn_at_here_suppressed("not_live_yet") is True
    assert m.churn_at_here_suppressed("ended") is True
    assert m.churn_at_here_suppressed(None) is False       # genuine churn still notifies
    assert m.churn_at_here_suppressed("serving") is False


def t_churn_at_here_suppressed_for_not_live_source():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["a", "b"])
        r.health_store = m.HealthStore(os.path.join(td, "h.db"))
        posts = []
        r._discord_post = lambda payload, what: posts.append(what)
        now = 1000.0
        try:
            # Feed A churns: at least threshold feed_recovery events inside the window.
            for k in range(m.FEED_CHURN_THRESHOLD):
                r.health_store.record_event(now - 10 + k, "feed_recovery",
                                            metadata={"feed": "A"})
            # A not-live-yet source -> the @here is suppressed.
            r._maybe_notify_recovery_churn("A", now, "not_live_yet")
            assert posts == []
            # Genuine churn (source_state None) -> the @here still fires.
            r._maybe_notify_recovery_churn("A", now, None)
            assert "feed-recovery-churn" in posts
        finally:
            r.health_store.close()


def t_aggregate_health_jitter_is_yellow_reason():
    facts = {"feeds_jittery": ["A"]}
    h = m.aggregate_health(facts)
    assert h["level"] == "yellow", h
    assert any("inbound stall" in r.lower() for r in h["reasons"]), h


def t_aggregate_health_no_jitter_is_green():
    assert m.aggregate_health({"feeds_jittery": []})["level"] == "green"


def t_jitter_yellow_does_not_page_but_real_yellow_does():
    # display includes jitter (yellow); notify excludes it (green) -> no page
    facts = {"feeds_jittery": ["A"]}
    display = m.aggregate_health(facts)["level"]
    notify = m.aggregate_health({**facts, "feeds_jittery": []})["level"]
    assert display == "yellow" and notify == "green"
    assert m.health_should_notify(None, notify) is False       # green baseline -> no page
    # a real yellow (e.g. cookies) still pages even with jitter present
    real = m.aggregate_health({**facts, "feeds_jittery": [], "cookies_stale": True})["level"]
    assert real == "yellow" and m.health_should_notify("green", real) is True



def t_a_lossy_telemetry_network_is_a_quiet_yellow():
    import types
    h = m.aggregate_health({"telemetry_lossy": 0.083})
    assert h["level"] == "yellow" and any("GT7 telemetry losing 8 % of its packets" in r for r in h["reasons"]), h
    assert m.aggregate_health({"telemetry_lossy": None})["level"] == "green"
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://www.twitch.tv/a"])
        assert r._health_facts(time.time())["telemetry_lossy"] is None, "no telemetry, no fact"
        stats = {"lossy": False, "loss_rate_10s": 0.2}
        r.telemetry_store = types.SimpleNamespace(packet_stats=lambda: stats)
        assert r._health_facts(time.time())["telemetry_lossy"] is None, "a short burst is not yet lossy"
        stats["lossy"] = True
        assert r._health_facts(time.time())["telemetry_lossy"] == 0.2
        r.telemetry_store = types.SimpleNamespace(packet_stats=lambda: None)
        assert r._health_facts(time.time())["telemetry_lossy"] is None
        r.telemetry_store = types.SimpleNamespace(packet_stats=lambda: {"lossy": True, "loss_rate_10s": 0.2})
        now = time.time()
        h = r._refresh_health(now)
        assert any("GT7 telemetry" in reason for reason in h["reasons"]), h
        quiet = {"feeds_jittery": [], "feeds_backlogged": {}, "feeds_av_disturbed": {}, "mic_problem": None}
        without = m.aggregate_health({**r._health_facts(now), **quiet, "telemetry_lossy": None})["level"]
        assert h["notify_level"] == without, "a lossy telemetry network never pages Discord on its own"


def t_a_race_timer_start_waiting_for_the_sheet_is_a_quiet_yellow():
    import types
    h = m.aggregate_health({"timer_start_waiting": "Race timer: waits"})
    assert h["level"] == "yellow" and "Race timer: waits" in h["reasons"], f"a waiting start is a yellow: {h}"
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://www.twitch.tv/a"])
        assert r._health_facts(time.time())["timer_start_waiting"] is None, "no autostart, no fact"
        r.timer_autostart = types.SimpleNamespace(waiting_text=lambda now=None: "Race timer: waits")
        now = time.time()
        assert r._health_facts(now)["timer_start_waiting"] == "Race timer: waits", "the relay reads the wait"
        h = r._refresh_health(now)
        assert "Race timer: waits" in h["reasons"], h
        quiet = {"feeds_jittery": [], "feeds_backlogged": {}, "feeds_av_disturbed": {}, "mic_problem": None,
                 "telemetry_lossy": None, "track_mismatch": None}
        without = m.aggregate_health({**r._health_facts(now), **quiet, "timer_start_waiting": None})["level"]
        assert h["notify_level"] == without, "a waiting timer start never pages Discord on its own"


def t_a_sheet_that_cannot_be_read_is_a_quiet_yellow():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://www.twitch.tv/a"])
        now = time.time()
        r.source.csv_url = "https://sheet.test/csv"
        for ok, error, want in ((now - 300, None, None), (now - 60, "HTTPError: 503", None),
                                (now - 300, "HTTPError: 503", "Sheet not readable for 5 min"),
                                (None, "HTTPError: 503", "Sheet not read since the relay start")):
            r.source.last_ok, r.source.last_error = ok, error
            got = r._health_facts(now)["sheet_unread"]
            assert (got is None) if want is None else got.startswith(want), (ok, error, got)
        h = r._refresh_health(now)
        assert any(x.startswith("Sheet not read since") and "do not arrive" in x for x in h["reasons"]), h
        facts = r._health_facts(now)
        r.source.last_error = None
        assert h["notify_level"] == r._refresh_health(now)["notify_level"], "a failed read never pages Discord"
        assert facts["sheet_unread"] and "503" not in facts["sheet_unread"], "the reason names the effect, not the error"
        r.source.csv_url, r.source.last_error = None, "HTTPError: 503"
        assert r._health_facts(now)["sheet_unread"] is None, "no Sheet, no reason"


def t_the_failover_is_judged_on_the_fast_tick():
    with tempfile.TemporaryDirectory() as td:
        r = _mk_relay(td, ["https://www.twitch.tv/a"])
        seen = []
        r._maybe_auto_cover = lambda now: seen.append("cover")

        def failover(now):
            seen.append("failover")
            r._hb_stop.set()
            raise RuntimeError("a failing check never ends the tick")
        r._maybe_auto_failover = failover
        r._hb_stop.clear()
        r._auto_cover_loop()
        assert seen == ["cover", "failover"], seen
        with open(m.__file__, encoding="utf-8") as fh:
            assert "self._maybe_auto_failover(now)" not in fh.read(), "one thread decides, so it fires once"
        assert m.HEALTH_DROP_GRACE_S + m.AUTO_COVER_POLL_S == 35, "on air again within 35 s of the loss"


def t_aggregate_health_backlog_is_a_yellow_reason_with_the_next_step():
    # Named after the measurement, not a guessed cause, and the line carries the
    # operator's next step: the RESET that drops the backlog, with its cost. Not
    # ROBUST, which restarts streamlink without rejoining OBS and, on YouTube, starts
    # two segments further behind the live edge. (#583, #588, #614)
    h = m.aggregate_health(_facts(feeds_backlogged={"A": 11.6, "B": 8.2}))
    assert h["level"] == "yellow", h
    tail = "OBS reads slower than real time; RESET {0} → LIVE drops it with a short black dropout"
    assert h["reasons"] == ["Feed A output 12 s behind live. " + tail.format("A"),
                            "Feed B output 8 s behind live. " + tail.format("B")], h
    assert m.aggregate_health(_facts(feeds_backlogged={}))["level"] == "green"


def t_aggregate_health_av_disturbance_reports_and_asks_for_eyes():
    # OBS has already repaired this by the time the relay reads its log, so the reason
    # must not name a fix. It reports what happened and asks for the only check that
    # can confirm lip sync: a person looking at the program. (#619)
    h = m.aggregate_health(_facts(feeds_av_disturbed={"A": 5415.66}))
    assert h["level"] == "yellow", h
    assert h["reasons"] == ["Feed A audio timing broke by 5416 ms with no restart to "
                            "explain it: OBS re-synced itself; check the program "
                            "picture and sound"], h
    assert m.aggregate_health(_facts(feeds_av_disturbed={}))["level"] == "green"


def t_aggregate_health_av_disturbance_without_a_magnitude_still_reads():
    # The magnitude comes from the log line; a future OBS wording could drop it. The
    # reason must survive that instead of rendering "by None ms".
    h = m.aggregate_health(_facts(feeds_av_disturbed={"B": None}))
    assert h["reasons"] == ["Feed B audio timing broke with no restart to explain it: "
                            "OBS re-synced itself; check the program picture and sound"], h


def t_aggregate_health_backlog_on_pov_names_no_reset():
    # The feed reset exists for Feed A and B only (feed_reset_target validates against
    # relay.feeds), so a POV backlog states the fact and no control.
    h = m.aggregate_health(_facts(feeds_backlogged={"POV": 9.2}))
    assert h["reasons"] == ["Feed POV output 9 s behind live. OBS reads slower than real "
                            "time"], h



def t_a_dead_commentary_mic_is_a_quiet_yellow():
    # #668: the relay found no device for the commentary mic. Yellow on the panel so the
    # producer sees it before the local stint, but display-only: it never pages Discord.
    h = m.aggregate_health({"mic_problem": "commentary mic: device 'Mikrofon (K66)' not found"})
    assert h["level"] == "yellow" and any("Mikrofon (K66)" in r for r in h["reasons"]), h
    assert m.aggregate_health({"mic_problem": None})["level"] == "green"


def t_mic_problem_and_log_lines_follow_the_check_result():
    missing = {"state": "missing", "device": "Mikrofon (K66)", "note": "no match"}
    assert "Mikrofon (K66)" in m.mic_health_problem(missing)
    assert m.mic_health_problem({"state": "ok", "device": "Mikrofon (K66)", "note": ""}) is None
    assert m.mic_health_problem({"state": "repointed", "device": "K66", "note": ""}) is None
    assert m.mic_health_problem(None) is None                     # OBS not reachable: no alarm
    # a log line only when the state changes, so a 30 s re-check does not flood the log
    lvl, msg = m.mic_check_log(None, missing)
    assert lvl == logging.WARNING and "RACECAST_MIC" in msg, msg
    assert m.mic_check_log(missing, dict(missing)) is None
    lvl, msg = m.mic_check_log(None, {"state": "repointed", "device": "Mikrofon (K66)",
                                      "note": "{old} -> {new}"})
    assert lvl == logging.INFO and "Mikrofon (K66)" in msg, msg
    assert m.mic_check_log(None, {"state": "ok", "device": "K66", "note": ""}) is None



def t_mic_check_is_throttled_and_keeps_the_last_real_answer():
    import types
    calls = []
    answers = [{"state": "missing", "device": "K66", "note": ""},
               {"state": None, "device": None, "note": "OBS gone"}]

    class Obs:
        def ensure_mic_device(self, name, want):
            calls.append((name, want)); return answers[len(calls) - 1]
    stub = types.SimpleNamespace(_obs=Obs(), mic_device=None, _mic_check_ts=None,
                                 manages_mic=lambda: True, mixes_mic=lambda: False)
    saved = m._obs_ws
    m._obs_ws = types.SimpleNamespace(COMMENTARY_MIC_INPUT="Commentary Mic Device")
    try:
        m.Relay._maybe_check_mic(stub, 100.0)
        m.Relay._maybe_check_mic(stub, 100.0 + m.MIC_CHECK_INTERVAL_S - 1)   # throttled
        assert len(calls) == 1 and stub.mic_device["state"] == "missing"
        m.Relay._maybe_check_mic(stub, 100.0 + m.MIC_CHECK_INTERVAL_S)
        assert len(calls) == 2 and stub.mic_device["state"] == "missing"     # None ignored
        stub.manages_mic = lambda: False
        m.Relay._maybe_check_mic(stub, 1e6)
        assert len(calls) == 2                                               # solo / no card
        stub.manages_mic, stub.mixes_mic = (lambda: True), (lambda: True)
        m.Relay._maybe_check_mic(stub, 2e6)
        assert len(calls) == 2              # #670: the mic is in the feed, not in OBS
    finally:
        m._obs_ws = saved



def t_mic_yellow_only_matters_with_a_local_stint_in_the_schedule():
    # review of #669: without a local: row the mic never opens, so a dead mic is not a
    # reason to show yellow all evening. The rows are (url, name, stint, line).
    assert m.schedule_has_local([("https://www.twitch.tv/x", "A", "1", 2),
                                 ("local:", "B", "2", 3)])
    assert not m.schedule_has_local([("https://www.twitch.tv/x", "A", "1", 2)])
    assert not m.schedule_has_local([])


def t_mic_recovery_is_logged_once():
    missing = {"state": "missing", "device": "Mikrofon (K66)", "note": ""}
    lvl, msg = m.mic_check_log(missing, {"state": "ok", "device": "Mikrofon (K66)", "note": ""})
    assert lvl == logging.INFO and "found again" in msg and "Mikrofon (K66)" in msg, msg
    ok = {"state": "ok", "device": "K66", "note": ""}
    assert m.mic_check_log(ok, dict(ok)) is None



def t_a_mixing_relay_keeps_the_obs_mic_muted():
    # #670: the mic travels inside the local feed; the OBS input would double the
    # voice ~3 s early, so it is muted on every plan and never unmuted.
    import types
    saved = m._OBS_WS_MODULE
    try:
        m._OBS_WS_MODULE = m._obs_ws or saved
        feed = types.SimpleNamespace(current_channel=lambda: ("local:", 1))
        remote = types.SimpleNamespace(current_channel=lambda: ("https://www.twitch.tv/x", 2))
        stub = types.SimpleNamespace(feeds={"A": feed, "B": remote},
                                     manages_mic=lambda: True, mixes_mic=lambda: True)
        audio, extra = m.Relay.obs_audio_plan(stub)
        mic = m._OBS_WS_MODULE.COMMENTARY_MIC_INPUT
        assert all(mic not in ins for ins in audio.values()) and mic in extra, (audio, extra)
        stub.mixes_mic = lambda: False                     # #593 behaviour unchanged
        audio, extra = m.Relay.obs_audio_plan(stub)
        assert mic in audio["A"] and mic in extra
    finally:
        m._OBS_WS_MODULE = saved


def t_only_a_live_mic_on_a_mixing_machine_needs_a_remute():
    # #721: the OBS mic input must never be live while the mic is mixed into the feed.
    assert m.mixed_mic_needs_remute(manages=True, mixes=True, muted=False) is True
    assert m.mixed_mic_needs_remute(manages=True, mixes=True, muted=True) is False
    assert m.mixed_mic_needs_remute(manages=True, mixes=True, muted=None) is False, (
        "an unknown mute state (OBS did not answer) is no reason to act")
    assert m.mixed_mic_needs_remute(manages=True, mixes=False, muted=False) is False  # #593
    assert m.mixed_mic_needs_remute(manages=False, mixes=True, muted=False) is False  # solo


class _MicObs:
    """A fake relay OBS facade: answers GetInputMute from `states`, records SetInputMute."""
    def __init__(self, states, set_ok=True):
        self.states, self.set_ok, self.reads, self.sets = list(states), set_ok, 0, []

    def get_input_mute(self, name):
        self.reads += 1
        return self.states.pop(0), ""

    def set_input_mute(self, name, muted):
        self.sets.append((name, muted))
        return (True, "") if self.set_ok else (False, "OBS refused")


def _mic_stub(obs, mixes=True):
    import types
    events = []
    stub = types.SimpleNamespace(_obs=obs, _mic_remute_failing=False,
                                 manages_mic=lambda: True, mixes_mic=lambda: mixes,
                                 _record_event=lambda now, t, label, md: events.append(t))
    return stub, events


def _remute(stub, now):
    import types
    saved = m._obs_ws
    m._obs_ws = types.SimpleNamespace(COMMENTARY_MIC_INPUT="Commentary Mic Device")
    lines = []

    class H(logging.Handler):
        def emit(self, rec):
            lines.append((rec.levelno, rec.getMessage()))
    h = H()
    m.LOG.addHandler(h)
    try:
        m.Relay._maybe_remute_mixed_mic(stub, now)
    finally:
        m.LOG.removeHandler(h)
        m._obs_ws = saved
    return lines


def t_a_mixing_relay_remutes_a_live_obs_mic_and_says_so_once():
    obs = _MicObs([False, True])
    stub, events = _mic_stub(obs)
    lines = _remute(stub, 100.0)
    assert obs.sets == [("Commentary Mic Device", True)], obs.sets
    assert events == ["mic_remuted"], events
    assert len(lines) == 1 and lines[0][0] == logging.WARNING, lines
    assert "doubled" in lines[0][1] and "Commentary Mic Device" in lines[0][1], lines
    assert _remute(stub, 105.0) == [] and obs.sets == [("Commentary Mic Device", True)]
    assert events == ["mic_remuted"]                     # nothing to do while it stays muted


def t_a_failing_remute_is_retried_but_warned_once():
    obs = _MicObs([False, False, False, True], set_ok=False)
    stub, events = _mic_stub(obs)
    first, second = _remute(stub, 1.0), _remute(stub, 6.0)
    assert len(obs.sets) == 2, "every probe retries the mute"
    assert len(first) == 1 and "OBS refused" in first[0][1], first
    assert second == [], "a mute OBS keeps refusing is warned once, not every 5 s"
    assert events == [], "no remute happened, so no event"
    _remute(stub, 11.0)                                  # still live: retried, still quiet
    assert _remute(stub, 16.0) == [] and stub._mic_remute_failing is False, (
        "once the input reads muted again, a later refusal must warn again")


def t_without_mixing_the_relay_leaves_the_obs_mic_alone():
    obs = _MicObs([False])
    stub, events = _mic_stub(obs, mixes=False)           # #593: the relay opens it on air
    assert _remute(stub, 1.0) == []
    assert obs.reads == 0 and obs.sets == [] and events == [], (
        "without mixing (#593) the relay opens the OBS mic itself; never fight that")


def t_mixes_mic_needs_windows_a_card_and_a_mic_name():
    env = {"RACECAST_CAPTURE": "card", "RACECAST_MIC_NAME": "Mikrofon (K66)"}
    assert m.mixes_mic_env(env, "win32", solo=False)
    assert m.mixes_mic_env(env, "darwin", solo=False)
    assert not m.mixes_mic_env(env, "linux", solo=False)       # Linux opens RACECAST_MIC
    assert m.mixes_mic_env({"RACECAST_CAPTURE": "card", "RACECAST_MIC": "alsa_input.mic"},
                           "linux", solo=False)                # (#675: every platform)
    assert not m.mixes_mic_env(env, "win32", solo=True)
    assert not m.mixes_mic_env({"RACECAST_CAPTURE": "card"}, "win32", solo=False)
    assert not m.mixes_mic_env(env, "sunos5", solo=False)



def _local_feed(mic_mixed, note=None, phase="serving"):
    import types
    return types.SimpleNamespace(current_channel=lambda: ("local:", 1), mic_mixed=mic_mixed,
                                 mic_note=note, phase=phase)


def t_a_local_stint_without_the_mixed_mic_gets_the_obs_mic():
    # #1124: the stint must never go out silent. The OBS input carries the voice instead.
    import types
    saved = m._OBS_WS_MODULE
    try:
        m._OBS_WS_MODULE = m._obs_ws or saved
        mic = m._OBS_WS_MODULE.COMMENTARY_MIC_INPUT
        remote = types.SimpleNamespace(current_channel=lambda: ("https://www.twitch.tv/x", 2))
        stub = types.SimpleNamespace(feeds={"A": _local_feed(False), "B": remote},
                                     manages_mic=lambda: True, mixes_mic=lambda: True)
        audio, extra = m.Relay.obs_audio_plan(stub)
        assert mic in audio["A"] and mic not in audio["B"] and mic in extra, (audio, extra)
        stub.feeds["A"] = _local_feed(True)
        audio, extra = m.Relay.obs_audio_plan(stub)
        assert all(mic not in ins for ins in audio.values()), "a mixed mic keeps the OBS copy muted"
    finally:
        m._OBS_WS_MODULE = saved


def t_the_obs_probe_opens_the_obs_mic_for_an_unmixed_stint_on_air():
    obs = _MicObs([True, False, False])
    stub, events = _mic_stub(obs)
    stub.live_feed = lambda: "A"
    stub.feeds = {"A": _local_feed(False, "mic could not be opened")}
    lines = _remute(stub, 100.0)
    assert obs.sets == [("Commentary Mic Device", False)], obs.sets
    assert events == ["mic_fallback"], events
    assert len(lines) == 1 and lines[0][0] == logging.WARNING and "Feed A" in lines[0][1], lines
    assert _remute(stub, 105.0) == [] and len(obs.sets) == 1, "an open OBS mic stays as it is"
    stub.feeds = {"A": _local_feed(True)}
    _remute(stub, 110.0)
    assert obs.sets[-1] == ("Commentary Mic Device", True), "back to the mixed mic: muted again"
    assert events == ["mic_fallback"], "closing the relay's own fallback is no doubled voice"


def t_a_local_stint_without_the_mixed_mic_pages_discord():
    import types
    feeds = {"A": _local_feed(False, "commentary mic 'K66' not found"),
             "B": _local_feed(True), "POV": _local_feed(False, phase="idle")}
    fact = m.mic_fallback_fact(feeds)
    assert fact == {"A": "commentary mic 'K66' not found"}, fact
    h = m.aggregate_health({"mic_fallback": fact})
    assert h["level"] == "yellow", h
    reason = h["reasons"][0]
    assert "Feed A" in reason and "OBS mic" in reason and "3 s" in reason and "K66" in reason, reason
    assert m.mic_fallback_fact({"A": types.SimpleNamespace(current_channel=lambda: ("x", 1))}) == {}


def t_health_reads_each_feeds_own_reserve():
    # #673: a local stint runs with a 0.5 s reserve; the backlog/jitter signals must
    # judge it against that, not the relay-wide 3 s.
    import types
    stub = types.SimpleNamespace(feed_prebuffer_s=3.0)
    local = types.SimpleNamespace(fanout_server=types.SimpleNamespace(prebuffer_s=0.5))
    bare = types.SimpleNamespace(fanout_server=None)
    assert m.Relay._prebuffer_of(stub, local) == 0.5
    assert m.Relay._prebuffer_of(stub, bare) == 3.0


def _posting_relay(td, running):
    """A relay with a webhook; `running` is {"on": bool}, whether an event runs."""
    r = _mk_relay(td, ["https://youtu.be/a"])
    r.discord_webhook_url = "https://discord.test/api/webhooks/1/abc"
    r.event_running = lambda: running["on"]
    return r


@contextlib.contextmanager
def _captured_posts():
    sent, orig = [], m.urlopen

    def fake(req, timeout=None):
        sent.append(json.loads(req.data))
        return io.BytesIO(b"")

    m.urlopen = fake
    try:
        yield sent
    finally:
        m.urlopen = orig


def t_no_discord_post_without_a_running_event():
    running = {"on": False}
    with tempfile.TemporaryDirectory() as td, _captured_posts() as sent:
        r = _posting_relay(td, running)
        r._discord_post({"content": "x"}, "auto-failover")
        r._send_health_webhook("red", ["Feed A down"], None)
        r._on_stream_transition("started", 1000)
        assert sent == [], "without an event nothing reaches Discord"
        running["on"] = True
        r._discord_post({"content": "x"}, "auto-failover")
        assert len(sent) == 1, "a running event posts"
        running["on"] = False
        r._discord_post({"content": "x"}, "auto-failover")
        assert len(sent) == 1, "event stop ends the posts of a relay that keeps running"


def t_a_relay_without_an_event_check_posts_nothing():
    with tempfile.TemporaryDirectory() as td, _captured_posts() as sent:
        r = _mk_relay(td, ["https://youtu.be/a"])
        r.discord_webhook_url = "https://discord.test/api/webhooks/1/abc"
        r._discord_post({"content": "x"}, "test")
        assert sent == []


def t_event_start_reports_the_health_of_that_event():
    running, level = {"on": False}, {"now": "red"}
    with tempfile.TemporaryDirectory() as td, _captured_posts() as sent:
        r = _posting_relay(td, running)
        for name in ("_maybe_probe_obs", "_sample_connectivity", "_sample_inbound_gaps",
                     "_sample_consumer_backlogs", "_backlog_shed_tick", "record_health_sample",
                     "_record_render_counts", "_record_consumer_overflows"):
            setattr(r, name, lambda *a: None)
        r._refresh_health = lambda now: {"notify_level": level["now"]}
        r._heartbeat_tick(1)
        assert sent == []
        level["now"], running["on"] = "green", True
        r._heartbeat_tick(2)
        assert sent == [], "a recovery from before the event is not announced in it"
        level["now"] = "red"
        r._heartbeat_tick(3)
        assert len(sent) == 1
        running["on"] = False
        r._heartbeat_tick(4)
        running["on"] = True
        r._heartbeat_tick(5)
        assert len(sent) == 2, "a fault still there at the next event start is announced again"


def t_the_event_check_is_wired_before_the_relay_starts():
    src = inspect.getsource(m.main)
    assert src.index("relay.event_running = ") < src.index("relay.start()"), \
        "the first heartbeat of a running event must already see that event"


def t_the_log_says_once_that_posts_are_off():
    with tempfile.TemporaryDirectory() as td, _captured_posts():
        r = _posting_relay(td, {"on": False})
        lines, orig = [], m.LOG.info
        m.LOG.info = lambda msg, *a: lines.append(msg % a if a else msg)
        try:
            for _ in range(3):
                r._discord_open()
        finally:
            m.LOG.info = orig
        assert len([x for x in lines if "no event is running" in x]) == 1, lines


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
