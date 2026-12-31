#!/usr/bin/env python3
"""Stdlib checks for the racecast dispatcher routing. Run: python3 tests/test_racecast.py"""
import contextlib, importlib.util, io, json, logging, os, re, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("racecast", os.path.join(ROOT, "src", "racecast.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

# The takeover announcement does real network and DB I/O (sheet fetch, Discord,
# health DB), so it is a no-op for the whole file and the suite stays offline. The
# saved original is verified in its own seam-isolated test below. (#317)
_ORIG_ANNOUNCE_TAKEOVER = m._announce_takeover
m._announce_takeover = lambda *a, **k: None
# event start/stop must never touch the invite a running event on this machine holds.
_INVITE_DIR = tempfile.mkdtemp(prefix="racecast-invite-")
m._driver_invite_path = lambda: os.path.join(_INVITE_DIR, "driver-invite.json")
# Nor read the mode stamp of a relay that runs on this machine.
_ORIG_RUN_MODE, _ORIG_RUN_PROFILE = m._running_relay_run_mode, m._running_relay_profile
m._running_relay_run_mode = lambda: ""
# Nor see the record or the start lock of a relay on this machine.
_RELAY_PROCESS_DIR = tempfile.mkdtemp(prefix="racecast-relay-process-")
m._relay_process_dir = lambda: _RELAY_PROCESS_DIR
# Nor ask a relay on this machine for its schedule mode.
m._relay_schedule_mode = lambda: None
import qualifying_result as qr  # noqa: E402


def t_frozen_child_env_moves_the_extraction_dir_out_of_os_temp():
    # A frozen daemon lives for days; the OS reaps its temp dir underneath it.
    # The child must unpack into runtime/bundle instead, and only the parent can
    # decide this, because the bootloader reads TMPDIR before Python.
    with tempfile.TemporaryDirectory() as tmp:
        orig_frozen, orig_base = m.IS_FROZEN, m._runtime_base_dir
        try:
            m.IS_FROZEN = True
            m._runtime_base_dir = lambda: tmp
            env = m._frozen_child_env()
            assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
            expected = os.path.join(tmp, "bundle")
            key = "TEMP" if os.name == "nt" else "TMPDIR"
            assert env[key] == expected, env[key]
            assert os.path.isdir(expected)     # created, or the child would fail
        finally:
            m.IS_FROZEN, m._runtime_base_dir = orig_frozen, orig_base


def t_frozen_child_env_is_none_when_not_frozen():
    assert m._frozen_child_env() is None, "source runs must inherit the environment untouched"


def t_service_start():
    assert m.route(["relay", "start"]) == \
        {"kind": "service", "command": "relay", "verb": "start", "rest": []}


def t_relay_run_forwards_rest():
    r = m.route(["relay", "run", "--no-pov"])
    assert r["kind"] == "service" and r["verb"] == "run" and r["rest"] == ["--no-pov"]


def t_companion_and_streams_verbs():
    assert m.route(["companion", "logs"])["verb"] == "logs"
    assert m.route(["streams", "restart"])["verb"] == "restart"


def t_aggregate_status():
    assert m.route(["status"]) == {"kind": "aggregate"}


def t_oneshot_with_args():
    assert m.route(["cookies", "chrome"]) == \
        {"kind": "oneshot", "command": "cookies", "rest": ["chrome"]}
    assert m.route(["preflight"])["command"] == "preflight"


def t_help_when_empty():
    assert m.route([])["kind"] == "help"


def _routed_commands():
    """Every command literal route() dispatches on, read from its source, so a new
    subcommand is covered by the help guard without editing this test."""
    import inspect
    src = inspect.getsource(m.route)
    cmds = set(re.findall(r'cmd == "([a-z0-9-]+)"', src))
    return cmds | set(m.SERVICES)


def t_help_flag_after_any_command_never_dispatches():
    cmds = _routed_commands() - set(m.ONESHOTS)
    assert {"event", "profile", "relay", "obs", "funnel"} <= cmds, cmds
    for cmd in sorted(cmds):
        for argv in ([cmd, "--help"], [cmd, "-h"], [cmd, "start", "--help"],
                     [cmd, "new", "x", "-h"]):
            try:
                r = m.route(argv)
            except ValueError as e:
                raise AssertionError(f"{argv} was parsed as a command, not help: {e}") from e
            assert r == {"kind": "help", "topic": cmd}, (argv, r)


def t_help_flag_on_event_start_and_profile_new_is_help():
    assert m.route(["event", "start", "--help"]) == {"kind": "help", "topic": "event"}
    assert m.route(["profile", "new", "--help"]) == {"kind": "help", "topic": "profile"}
    assert m.route(["relay", "run", "--help"]) == {"kind": "help", "topic": "relay"}


def t_event_start_and_stop_refuse_what_they_do_not_know():
    for verb, argv, word in (("start", ["--stnt", "4"], "--stnt"), ("start", ["--stint"], "--stint"),
                             ("start", ["4"], "4"), ("start", ["--stint=4", "--titel=x"], "--titel=x"),
                             ("stop", ["--no-reprot"], "--no-reprot")):
        try:
            m._check_event_flags(verb, argv)
        except SystemExit as exc:
            assert word in str(exc.code) and f"event {verb}" in str(exc.code), exc.code
        else:
            raise AssertionError(f"event {verb} {argv} must be refused")
    for verb, argv in (("start", []), ("start", ["--stint", "4", "--part=2", "--qualifying", "--force", "--no-color"]),
                       ("start", ["--title", "Round 3", "--driver-telemetry", "on"]), ("start", ["--title="]),
                       ("stop", ["--no-report"]), ("stop", [])):
        m._check_event_flags(verb, argv)


def t_a_relay_that_did_not_come_up_ends_the_command_with_exit_code_1():
    saved = dict(m.DISPATCH)
    try:
        for verb, fn_name in (("start", "relay_start"), ("restart", "relay_restart")):
            m.DISPATCH[("relay", verb)] = getattr(m, fn_name)
            real = getattr(m, fn_name)
            for result, want in ((1, 1), (None, None)):
                setattr(m, fn_name, lambda rest, result=result: result)
                m.DISPATCH[("relay", verb)] = getattr(m, fn_name)
                try:
                    m.main(["relay", verb])
                    code = None
                except SystemExit as exc:
                    code = exc.code
                finally:
                    setattr(m, fn_name, real)
                assert code == want, f"relay {verb} returning {result!r} must exit {want!r}, got {code!r}"
    finally:
        m.DISPATCH.clear()
        m.DISPATCH.update(saved)
def t_a_solo_profile_refuses_takeover_smoke_test_and_benchmark():
    saved = m._profile_is_solo
    m._profile_is_solo = lambda: True
    try:
        for fn, argv, word in ((m.event_takeover, ["100.64.0.9"], "takeover"),
                               (m.smoketest_cmd, [], "smoke test"),
                               (m.obs_benchmark_cmd, [], "benchmark")):
            try:
                fn(argv)
            except SystemExit as exc:
                assert "solo" in str(exc.code) and word in str(exc.code), f"{word}: {exc.code!r}"
            else:
                raise AssertionError(f"{word} must be refused in a solo profile")
    finally:
        m._profile_is_solo = saved


def t_help_flag_passes_through_to_argparse_oneshots():
    for cmd in m.ONESHOTS:
        r = m.route([cmd, "--help"])
        assert r == {"kind": "oneshot", "command": cmd, "rest": ["--help"]}, (cmd, r)


def t_help_word_takes_an_optional_topic():
    assert m.route(["help"]) == {"kind": "help"}
    assert m.route(["help", "event"]) == {"kind": "help", "topic": "event"}


def t_usage_for_topic_shows_only_that_command():
    text = m.usage_for("event")
    assert "racecast event start --stint N" in text, text
    assert "racecast obs refresh" not in text, "event help must not list other groups"
    assert "racecast --help" in text, "topic help must point at the full reference"
    assert "racecast <svc> logs" in m.usage_for("relay"), "services share the <svc> lines"
    assert m.usage_for(None) == m.USAGE
    assert m.usage_for("no-such-verb") == m.USAGE, "a command without usage lines gets the full text"


def t_every_routed_verb_has_usage_lines():
    for verb in ("console", "funnel", "links", "health"):
        assert m.usage_for(verb) != m.USAGE, f"`racecast {verb} --help` must show its own lines"
    console = m.usage_for("console")
    for sub in m.CONSOLE_VERBS:
        assert re.search(rf"console\s+{sub}\b", console), f"`racecast console --help` must list {sub}"
    assert m.USAGE.isascii(), "the usage text is printed on cp1252 consoles"


def _no_bootstrap():
    """Stub main()'s process startup: the real one loads the machine's active
    profile into os.environ (leaking RACECAST_KIND & co. into every later test in
    this process) and seeds the app home. Returns a restore callable."""
    orig = m._bootstrap
    m._bootstrap = list                    # argv through unchanged (a copy)
    return lambda: setattr(m, "_bootstrap", orig)


def t_main_prints_topic_help_without_dispatching():
    calls = []
    orig = dict(m.DISPATCH)
    m.DISPATCH.update({k: (lambda *a, **k2: calls.append(a)) for k in orig})
    buf, old = io.StringIO(), sys.stdout
    env_before = dict(os.environ)
    unboot = _no_bootstrap()
    try:
        sys.stdout = buf
        m.main(["event", "start", "--help"])
    finally:
        sys.stdout = old
        unboot()
        m.DISPATCH.clear(); m.DISPATCH.update(orig)
    assert dict(os.environ) == env_before, "main() in a test must not change the env"
    assert calls == [], "a help request must not run the command"
    out = buf.getvalue()
    assert "racecast event start --stint N" in out, out
    assert "racecast obs refresh" not in out, "main must print the topic help, not the full usage"


def t_run_only_valid_for_relay():
    _raises(lambda: m.route(["companion", "run"]))


def t_bad_verb_and_unknown_command_raise():
    _raises(lambda: m.route(["relay", "bogus"]))
    _raises(lambda: m.route(["nonsense"]))


def t_relay_open_verbs():
    for verb in ("open-panel", "open-hud", "open-status"):
        assert m.route(["relay", verb])["verb"] == verb


def t_companion_open_verbs():
    for verb in ("open-buttons", "open-admin"):
        assert m.route(["companion", verb])["verb"] == verb


def t_open_verbs_are_not_cross_service():
    _raises(lambda: m.route(["companion", "open-panel"]))
    _raises(lambda: m.route(["relay", "open-buttons"]))
    _raises(lambda: m.route(["streams", "open-hud"]))


def t_tailscale_verbs():
    for verb in ("up", "down", "status"):
        assert m.route(["tailscale", verb]) == \
            {"kind": "service", "command": "tailscale", "verb": verb, "rest": []}


def t_tailscale_bad_verb_raises():
    _raises(lambda: m.route(["tailscale"]))
    _raises(lambda: m.route(["tailscale", "restart"]))


def t_tailscale_login_hint_linux_points_to_cli_not_a_gui_app():
    # Linux has no Tailscale GUI app: the first sign-in is `sudo tailscale up`
    # plus the printed browser URL, NOT "open the app". Whole-string equality, not
    # a substring `in` check, because the latter trips CodeQL's URL-sanitization
    # query.
    hint = m._tailscale_login_hint("linux")
    assert hint == ("run `sudo tailscale up` in a terminal, then open the printed "
                    "https://login.tailscale.com/… URL in a browser to sign in")
    assert "sudo tailscale up" in hint        # the actual command to run (not a URL)
    assert "app" not in hint.lower()          # never tells Linux users to "open the app"


def t_tailscale_login_hint_desktop_uses_the_gui_app():
    for plat in ("darwin", "win32"):
        assert m._tailscale_login_hint(plat) == "open the Tailscale app and sign in"


def t_tailscale_operator_hint_linux_points_to_one_time_operator_fix():
    # `tailscale up/down` need root on Linux ("prefs write access denied"); the
    # durable fix that makes the Control Center buttons work without sudo is the
    # one-time `tailscale set --operator`.
    hint = m._tailscale_operator_hint("down", "linux")
    assert "--operator=$USER" in hint
    assert "sudo tailscale down" in hint        # immediate workaround for this verb
    assert "sudo tailscale up" in m._tailscale_operator_hint("up", "linux")


def t_tailscale_operator_hint_empty_off_linux():
    for plat in ("darwin", "win32"):
        assert m._tailscale_operator_hint("up", plat) == ""


def t_obs_refresh_route():
    assert m.route(["obs", "refresh"]) == \
        {"kind": "service", "command": "obs", "verb": "refresh", "rest": []}


def t_obs_bad_verb_raises():
    _raises(lambda: m.route(["obs"]))
    _raises(lambda: m.route(["obs", "bogus"]))


def t_sheet_routes():
    for verb in ("url", "open"):
        assert m.route(["sheet", verb]) == \
            {"kind": "service", "command": "sheet", "verb": verb, "rest": []}


def t_sheet_bad_verb_raises():
    _raises(lambda: m.route(["sheet"]))
    _raises(lambda: m.route(["sheet", "bogus"]))


def t_sheet_url_cmd_exits_without_sheet_id():
    old = m._active_sheet_url
    m._active_sheet_url = lambda: ""
    try:
        try:
            m.sheet_url_cmd([])
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert "no SHEET_ID" in str(e.code)
    finally:
        m._active_sheet_url = old


def t_sheet_url_cmd_prints_url(capsys=None):
    old_url, old_open = m._active_sheet_url, m._open_url
    opened = []
    m._active_sheet_url = lambda: "https://docs.google.com/spreadsheets/d/X/edit"
    m._open_url = opened.append
    try:
        m.sheet_open_cmd([])
        assert opened == ["https://docs.google.com/spreadsheets/d/X/edit"]
    finally:
        m._active_sheet_url, m._open_url = old_url, old_open


def t_route_telemetry_verbs():
    for verb in ("record", "list", "export", "delete"):
        assert m.route(["telemetry", verb, "x"]) == \
            {"kind": "service", "command": "telemetry", "verb": verb, "rest": ["x"]}
    _raises(lambda: m.route(["telemetry"]))
    _raises(lambda: m.route(["telemetry", "bogus"]))


def t_route_gt7_data_verbs():
    for verb in ("update", "status"):
        assert m.route(["gt7-data", verb]) == \
            {"kind": "service", "command": "gt7-data", "verb": verb, "rest": []}
    _raises(lambda: m.route(["gt7-data"]))
    _raises(lambda: m.route(["gt7-data", "bogus"]))


@contextlib.contextmanager
def _fake_gt7_data(fake):
    real = m._gt7_data_module
    m._gt7_data_module = lambda: fake
    try:
        yield
    finally:
        m._gt7_data_module = real


def t_gt7_data_update_data_forces_and_never_raises():
    seen = []

    class Fake:
        @staticmethod
        def update(base, force=False):
            seen.append(force)
            return {"checked": True, "changed": True, "files": {"cars.csv": "updated"}}

        @staticmethod
        def status(base, bundled=None):
            raise RuntimeError("disk")

    with _fake_gt7_data(Fake):
        assert m.gt7_data_update_data()["ok"] is True and seen == [True]
        assert m.gt7_data_status_data() == {"ok": False,
                                            "error": "could not read GT7 data: RuntimeError"}


def t_event_start_fetches_gt7_track_lines_only_when_none_were_downloaded():
    missing = {"ok": True, "checked": None,
               "files": {"signatures.json": {"source": "missing", "rows": None}}}
    present = {"ok": True, "checked": 1.0,
               "files": {"signatures.json": {"source": "runtime", "rows": 88}}}
    calls = []

    def update():
        calls.append(1)
        return {"ok": True, "changed": True, "files": {"signatures.json": "updated"}}

    note = m._event_gt7_lines_fetch(status=missing, update=update)
    assert calls == [1] and "downloaded" in note, note
    assert m._event_gt7_lines_fetch(status=present, update=update) is None, "old lines stay as they are"
    assert calls == [1], "present lines are never fetched again by event start"


def t_event_start_goes_on_when_the_gt7_track_line_download_fails():
    missing = {"ok": True, "checked": None,
               "files": {"signatures.json": {"source": "missing", "rows": None}}}
    note = m._event_gt7_lines_fetch(status=missing, update=lambda: {"ok": False, "files": {
        "signatures.json": "error: offline"}})
    assert "racecast gt7-data update" in note and "offline" in note, note


def t_gt7_data_update_data_maps_errors():
    class AllFailed:
        @staticmethod
        def update(base, force=False):
            return {"checked": True, "changed": False, "files": {"cars.csv": "error: offline"}}

    class Boom:
        @staticmethod
        def update(base, force=False):
            raise RuntimeError("disk")

    with _fake_gt7_data(AllFailed):
        assert m.gt7_data_update_data()["ok"] is False, "every file failed -> not ok"
    with _fake_gt7_data(Boom):
        assert m.gt7_data_update_data() == {"ok": False,
                                            "error": "could not update GT7 data: RuntimeError"}


def t_gt7_data_wrappers_name_no_runtime_path():
    where = os.path.join(os.sep, "home", "producer", "runtime", "gt7")

    class Locked:
        @staticmethod
        def update(base, force=False):
            raise PermissionError(13, "Permission denied", where)

        @staticmethod
        def status(base, bundled=None):
            raise RuntimeError(f"cannot read {where}")

    with _fake_gt7_data(Locked):
        up, st = m.gt7_data_update_data(), m.gt7_data_status_data()
    assert up["error"] == "could not update GT7 data: Permission denied", up
    assert where not in st["error"] and st["ok"] is False, st


def t_gt7_data_status_cmd_names_missing_signatures():
    class Fake:
        @staticmethod
        def status(base, bundled=None):
            return {"checked": None, "files": {
                "cars.csv": {"source": "bundled", "updated": None, "rows": 500},
                "signatures.json": {"source": "missing", "updated": None, "rows": None}}}

    out = io.StringIO()
    with _fake_gt7_data(Fake), contextlib.redirect_stdout(out):
        m.gt7_data_status_cmd([])
    text = out.getvalue()
    assert "last check: never" in text, text
    assert "cars.csv: bundled, 500 rows" in text, text
    assert "signatures.json: not downloaded yet" in text and "gt7-data update" in text, text


def t_gt7_data_update_cmd_prints_files_and_fails_when_all_fail():
    seen = []

    class Fake:
        files = {"cars.csv": "updated", "index.json": "unchanged"}

        @classmethod
        def update(cls, base, force=False):
            seen.append(force)
            return {"checked": True, "changed": True, "files": cls.files}

    out = io.StringIO()
    with _fake_gt7_data(Fake), contextlib.redirect_stdout(out):
        m.gt7_data_update_cmd([])
    assert "cars.csv: updated" in out.getvalue() and seen == [True], out.getvalue()
    Fake.files = {"cars.csv": "error: offline"}
    try:
        with _fake_gt7_data(Fake), contextlib.redirect_stdout(io.StringIO()):
            m.gt7_data_update_cmd([])
    except SystemExit as e:
        assert "failed" in str(e.code), e.code
    else:
        raise AssertionError("an update where every file failed must exit non-zero")
    for flag in (["--bogus"], ["--force"]):
        try:
            m.gt7_data_update_cmd(flag)
        except SystemExit as e:
            assert "usage" in str(e.code), e.code
        else:
            raise AssertionError(f"{flag} must print usage: the update always forces")


def _rec_dir_with_one(d):
    import importlib
    gr = importlib.import_module("gt7_recording")
    w = gr.RecordingWriter(d, "Demo", "dev", flush_s=0.05)
    b = bytearray(0x128)
    b[0:4] = (0x47375330).to_bytes(4, "little")
    w.put(1000.0, "A", bytes(b))
    w.close()
    return os.path.basename(w.path)


def t_resolve_recording_by_name_stem_and_latest():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        stem = name[:-len(".gt7rec")]
        for q in (name, stem, "latest"):
            assert os.path.basename(m._resolve_recording(d, q)) == name, q
        try:
            m._resolve_recording(d, "nope"); raise AssertionError("unknown accepted")
        except SystemExit as e:
            assert "no recording" in str(e)


def t_resolve_recording_latest_picks_by_started_time_not_name_sort():
    import importlib
    gr = importlib.import_module("gt7_recording")
    with tempfile.TemporaryDirectory() as d:
        ts = 1760000000.0
        b = bytearray(0x128)
        b[0:4] = (0x47375330).to_bytes(4, "little")
        w1 = gr.RecordingWriter(d, "Demo", "dev", flush_s=0.05)
        w1.put(ts, "A", bytes(b))
        w1.close()
        w2 = gr.RecordingWriter(d, "Demo", "dev", flush_s=0.05)
        w2.put(ts, "A", bytes(b))
        w2.close()
        assert "-2" in os.path.basename(w2.path) and "-2" not in os.path.basename(w1.path)
        assert os.path.basename(w2.path) < os.path.basename(w1.path), "sanity: name order is reversed"
        os.utime(w1.path, (ts, ts))             # distinct mtimes on any filesystem
        os.utime(w2.path, (ts + 10, ts + 10))
        assert m._resolve_recording(d, "latest") == w2.path, \
            "latest is the later of two same-second recordings, though its -2 name sorts first"


def _stub_telemetry_cli(d, status, running="", active="demo", http_ok=True):
    """Point the telemetry commands at rec dir d and a fake relay; returns a restore callable."""
    saved = (m._telemetry_rec_dir, m._relay_record_status, m._relay_record_call,
             m._running_relay_profile, m._active_profile_name, m._relay_http_ok)
    calls = []
    m._telemetry_rec_dir = lambda: d
    m._relay_record_status = lambda: status
    m._relay_record_call = lambda verb: calls.append(verb) or status
    m._running_relay_profile = lambda: running
    m._active_profile_name = lambda: active
    m._relay_http_ok = lambda: http_ok

    def restore():
        (m._telemetry_rec_dir, m._relay_record_status, m._relay_record_call,
         m._running_relay_profile, m._active_profile_name, m._relay_http_ok) = saved
    restore.calls = calls
    return restore


def t_telemetry_delete_refuses_the_open_file():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        restore = _stub_telemetry_cli(d, {"active": True, "file": name}, running="demo")
        try:
            try:
                m.telemetry_delete_cmd([name]); raise AssertionError("open file deleted")
            except SystemExit as e:
                assert "currently recording" in str(e)
            m._relay_record_status = lambda: None
            m.telemetry_delete_cmd([name])
            assert not os.path.exists(os.path.join(d, name))
        finally:
            restore()


def t_telemetry_delete_reports_os_errors():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        os.makedirs(os.path.join(d, name[:-len(".gt7rec")]))      # an export folder
        restore = _stub_telemetry_cli(d, None)
        real_remove, real_rmtree = m.os.remove, m.shutil.rmtree

        def locked(*_a, **_k):
            raise PermissionError(13, "Permission denied", os.path.join(d, name))
        try:
            for target in ("remove", "rmtree"):
                if target == "remove":
                    m.os.remove = locked
                else:
                    m.os.remove, m.shutil.rmtree = real_remove, locked
                try:
                    m.telemetry_delete_cmd([name]); raise AssertionError(f"{target} error swallowed")
                except SystemExit as e:
                    assert str(e) == f"could not delete {name}: Permission denied", \
                        f"a failed {target} must exit with a short message, not a traceback: {e}"
        finally:
            m.os.remove, m.shutil.rmtree = real_remove, real_rmtree
            restore()


def t_telemetry_record_refuses_a_relay_on_another_profile():
    restore = _stub_telemetry_cli("unused", {"active": True, "file": None},
                                  running="other-league", active="demo")
    try:
        for verb in ("start", "stop", "status"):
            try:
                m.telemetry_record_cmd([verb]); raise AssertionError(f"{verb} accepted")
            except SystemExit as e:
                assert "other-league" in str(e), f"the refusal must name the running profile: {e}"
        assert restore.calls == [], f"no request may reach the foreign relay: {restore.calls}"
    finally:
        restore()


def t_telemetry_list_ignores_the_open_file_of_a_relay_on_another_profile():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        restore = _stub_telemetry_cli(d, {"active": True, "file": name},
                                      running="other-league", active="demo")
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                m.telemetry_list_cmd([])
        finally:
            restore()
        text = out.getvalue()
        assert "recording" not in text.split("\n")[0], \
            f"another profile's open file must not mark this profile's recording: {text}"
        assert "other-league" in text, f"list must say the relay runs another profile: {text}"


def t_telemetry_delete_ignores_the_open_file_of_a_relay_on_another_profile():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        restore = _stub_telemetry_cli(d, {"active": True, "file": name},
                                      running="other-league", active="demo")
        try:
            m.telemetry_delete_cmd([name])
        finally:
            restore()
        assert not os.path.exists(os.path.join(d, name)), \
            "a relay on another profile does not hold this profile's file open"


def t_telemetry_export_writes_next_to_recording():
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        real = m._telemetry_rec_dir
        m._telemetry_rec_dir = lambda: d
        try:
            m.telemetry_export_cmd(["latest"])
        finally:
            m._telemetry_rec_dir = real
        out = os.path.join(d, name[:-len(".gt7rec")])
        assert os.path.exists(os.path.join(out, "samples.csv"))
        assert os.path.exists(os.path.join(out, "laps.csv"))
        with open(os.path.join(out, "laps.csv"), encoding="utf-8") as fh:
            assert fh.readline().rstrip().endswith(",track,layout")


def t_telemetry_export_failure_exits_with_a_clean_message():
    import struct
    import gt7_export
    import gt7_recording
    with tempfile.TemporaryDirectory() as d:
        name = _rec_dir_with_one(d)
        real_dir, real_export = m._telemetry_rec_dir, gt7_export.export_csv
        m._telemetry_rec_dir = lambda: d
        try:
            for exc in (OSError(28, "No space left on device", os.path.join(d, "out")),
                        struct.error("unpack requires a buffer of 4 bytes"),
                        gt7_recording.RecordingError(os.path.join(d, name), "truncated header"),
                        gt7_recording.RecordingError(os.path.join(d, name))):
                def boom(*_a, _exc=exc, **_k):
                    raise _exc
                gt7_export.export_csv = boom
                try:
                    m.telemetry_export_cmd([name])
                    raise AssertionError("a failed export must exit non-zero")
                except SystemExit as e:
                    msg = str(e.code)
                assert d not in msg and msg.startswith("could not export"), msg
                stem = os.path.splitext(name)[0]
                assert msg.count(stem) == 1, f"the recording is named once: {msg}"
        finally:
            m._telemetry_rec_dir, gt7_export.export_csv = real_dir, real_export


def t_telemetry_record_without_relay_exits_nonzero():
    real = m._relay_record_call
    m._relay_record_call = lambda verb: None
    try:
        m.telemetry_record_cmd(["start"]); raise AssertionError("no error without relay")
    except SystemExit as e:
        assert e.code not in (0, None)
    finally:
        m._relay_record_call = real


@contextlib.contextmanager
def _telemetry_sandbox(fake_dbs=True):
    """A profile 'solo' with an empty recordings dir and no relay; fake track and car
    tables unless fake_dbs is False."""
    import test_gt7_laps as tgl
    saved = (m._telemetry_rec_dir, m._runtime_base_dir, m._active_profile_name,
             m._telemetry_dbs, m._relay_record_status, m._running_relay_profile)
    with tempfile.TemporaryDirectory() as td:
        rec_dir = os.path.join(td, "runtime", "solo", "telemetry-recordings")
        os.makedirs(rec_dir)
        m._telemetry_rec_dir = lambda: rec_dir
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        m._active_profile_name = lambda: "solo"
        m._relay_record_status = lambda: None
        m._running_relay_profile = lambda: ""
        if fake_dbs:
            m._telemetry_dbs = lambda: (tgl.FakeTracks(), tgl.FakeCars())
        m._TELEMETRY_MEMO.clear()
        try:
            yield rec_dir, tgl
        finally:
            m._TELEMETRY_MEMO.clear()
            (m._telemetry_rec_dir, m._runtime_base_dir, m._active_profile_name,
             m._telemetry_dbs, m._relay_record_status, m._running_relay_profile) = saved


def _stem(path):
    return os.path.basename(path)[:-len(".gt7rec")]


def t_find_recording_accepts_only_names_in_the_dir():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        for q in (_stem(path), _stem(path) + ".gt7rec"):
            assert m._find_recording(rec_dir, q) == path, q
        for bad in ("", ".", "..", "../" + _stem(path), os.path.join("..", _stem(path)),
                    "nope", None):
            assert m._find_recording(rec_dir, bad) is None, bad


def t_telemetry_track_key_needs_a_profile():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        assert m._telemetry_track_key(path) == f"solo/{_stem(path)}"
        m._active_profile_name = lambda: None
        assert m._telemetry_track_key(path) is None, "never 'None/<stem>'"
        assert m.telemetry_learn_data(_stem(path), "ring01") == {
            "ok": False, "error": "no active profile"}


def t_telemetry_recordings_data_newest_first_with_cached_track():
    with _telemetry_sandbox() as (rec_dir, tgl):
        old = tgl.write_circle_recording(rec_dir)
        new = tgl.write_circle_recording(rec_dir, t0=1_700_007_200.0)
        d = m.telemetry_recordings_data()
        assert d["ok"] and [r["name"] for r in d["recordings"]] == \
            [os.path.basename(new), os.path.basename(old)]
        top = d["recordings"][0]
        assert top["indexed"] is False and top["track"] is None and top["laps"] is None
        assert top["recording"] is False and "path" not in top, "machine paths stay server-side"
        m.telemetry_laps_data(rec=top["rec"])
        top = m.telemetry_recordings_data()["recordings"][0]
        assert top["indexed"] is True and top["track"]["id"] == "ring01" and top["laps"] == 4


def t_telemetry_duration_survives_copy_and_missing_or_valid_index():
    import gt7_recording as gr
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        times = [ts for ts, _kind, _payload in gr.Recording(path).packets()]
        expected = round(times[-1] - times[0], 1)
        os.utime(path, (2_000_000_000, 2_000_000_000))
        row = m.telemetry_recordings_data()['recordings'][0]
        assert not row['indexed'] and row['duration_s'] == expected, row
        m.telemetry_laps_data(rec=_stem(path))
        row = m.telemetry_recordings_data()['recordings'][0]
        assert row['indexed'] and row['duration_s'] == expected, row


def t_telemetry_recordings_data_marks_the_file_the_relay_writes():
    with _telemetry_sandbox() as (rec_dir, tgl):
        old = tgl.write_circle_recording(rec_dir)
        new = tgl.write_circle_recording(rec_dir, t0=1_700_007_200.0)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(new)}
        rows = m.telemetry_recordings_data()["recordings"]
        assert [r["recording"] for r in rows] == [True, False], \
            f"only {os.path.basename(new)} is being written, not {os.path.basename(old)}"


def t_telemetry_laps_data_for_a_recording_and_the_pool():
    with _telemetry_sandbox() as (rec_dir, tgl):
        a = tgl.write_circle_recording(rec_dir)
        tgl.write_circle_recording(rec_dir, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0)
        d = m.telemetry_laps_data(rec=_stem(a))
        assert d["ok"] and d["recording"]["rec"] == _stem(a) and len(d["laps"]) == 4
        assert d["recording"]["start_ts"] == 1_700_000_000.0
        assert "trace" not in d["laps"][0] and "points" not in d["laps"][0]
        p = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        assert p["ok"] and [lap["time_s"] for lap in p["laps"]] == [16.0, 18.0, 19.0, 20.0, 20.0]
        assert "reference" not in p, "the page picks lap A itself"
        assert p["best_sectors"] == [3.2, 3.2, 3.2, 3.2, 3.2], p["best_sectors"]
        assert p["theoretical_best"] == 16.0, "the 16 s lap owns every sector up to the line"
        assert m.telemetry_laps_data(track="", car=str(tgl.CAR))["ok"] is False, \
            "an unknown track compares only within one session"
        mine = m.telemetry_laps_data(rec=_stem(a), session="1", track="", car=str(tgl.CAR))
        assert mine["ok"] and mine["laps"] == [], "every lap of this recording has a track"
        assert m.telemetry_laps_data(rec="../etc")["ok"] is False
        assert m.telemetry_laps_data(track="ring01", car="x") == {
            "ok": False, "error": "car and session must be numbers"}


def t_telemetry_laps_data_summarises_a_recording_like_the_report():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import report_telemetry as rtel
        a = tgl.write_circle_recording(rec_dir)
        d = m.telemetry_laps_data(rec=_stem(a))
        assert d.get("summary") is not None, f"a recording answer carries its summary: {sorted(d)}"
        s = d["summary"]
        assert s["laps_total"] == 4 and len(s["groups"]) == 1, s
        g = s["groups"][0]
        assert g["best_s"] == 16.0 and g["laps_counted"] == g["laps_total"] - 1, g
        assert "map" not in g, "the view draws its own map, the summary stays small"
        idx = m._telemetry_with_context(m._telemetry_index(a), a)
        want = rtel.telemetry_block([idx], (float("-inf"), float("inf")))["groups"][0]
        want.pop("map")
        assert g == want, "the view and the post-event report show the same figures"
        brief = m.telemetry_laps_data(rec=_stem(a), build=False)
        assert brief["summary"] == s, "the cached brief index summarises the same"


def t_telemetry_summary_failure_keeps_the_lap_list():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import report_telemetry as rtel
        a = tgl.write_circle_recording(rec_dir)
        real = rtel.telemetry_block
        rtel.telemetry_block = lambda *a, **k: (_ for _ in ()).throw(ValueError("bad index"))
        try:
            d = m.telemetry_laps_data(rec=_stem(a))
        finally:
            rtel.telemetry_block = real
        assert d["ok"] and len(d["laps"]) == 4 and d["summary"] is None,             f"a summary that cannot be built leaves the laps readable: {d.get('error')}"


def t_telemetry_pool_without_build_reads_only_cached_indexes():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import gt7_laps
        a = tgl.write_circle_recording(rec_dir)
        b = tgl.write_circle_recording(rec_dir, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0)
        m.telemetry_laps_data(rec=_stem(a))
        p = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR), build=False)
        assert p["ok"] and p["unindexed"] == 1, p
        assert p.get("data_version") == m._telemetry_data_version(), \
            f"a pool names the data version it checked against: {p}"
        assert {lap["rec"] for lap in p["laps"]} == {_stem(a)}, "only the cached recording pools"
        assert gt7_laps.cached(b, m._runtime_base_dir()) is None, "the pool request built b"
        own = m.telemetry_laps_data(rec=_stem(a), session="1", track="", car=str(tgl.CAR),
                                    build=False)
        assert own["unindexed"] == 0, "an unknown-track pool needs only its own recording"
        full = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        assert full["unindexed"] == 0 and len(full["laps"]) == 5, full


def t_telemetry_index_cmd_builds_what_the_pool_lacks():
    with _telemetry_sandbox() as (rec_dir, tgl):
        a = tgl.write_circle_recording(rec_dir)
        b = tgl.write_circle_recording(rec_dir, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(b)}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            m.telemetry_index_cmd([])
        m._TELEMETRY_MEMO.clear()
        text = out.getvalue()
        assert f"{_stem(a)}: 4 laps" in text and _stem(b) not in text, \
            f"every closed recording is indexed, the open one skipped: {text}"
        p = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR), build=False)
        assert p["unindexed"] == 0, p
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            m.telemetry_index_cmd([])
        assert "0 recording(s) indexed" in out.getvalue(), out.getvalue()


def t_telemetry_index_cmd_names_a_failed_recording_once():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import gt7_recording
        stem = _stem(tgl.write_circle_recording(rec_dir))

        def broken(path, dbs=None, stamp=None):
            raise gt7_recording.RecordingError(f"{path}: damaged", reason="bad header")
        real, m._telemetry_index = m._telemetry_index, broken
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                try:
                    m.telemetry_index_cmd([])
                except SystemExit as e:
                    assert e.code == 1, e.code
        finally:
            m._telemetry_index = real
        line = out.getvalue().splitlines()[0]
        assert line == f"{stem}: not indexed (bad header)", line


def t_telemetry_index_cmd_ends_with_every_failed_recording():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import gt7_recording
        good = _stem(tgl.write_circle_recording(rec_dir))
        bad = [_stem(tgl.write_circle_recording(rec_dir, t0=1_700_007_200.0 + 3600 * k, n=40))
               for k in range(2)]
        real = m._telemetry_index

        def some_broken(path, dbs=None, stamp=None):
            if _stem(path) in bad:
                raise gt7_recording.RecordingError(f"{path}: damaged", reason="bad header")
            return real(path, dbs, stamp)
        m._telemetry_index = some_broken
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                try:
                    m.telemetry_index_cmd([])
                except SystemExit as e:
                    assert e.code == 1, e.code
        finally:
            m._telemetry_index = real
        last = out.getvalue().splitlines()[-1]
        assert last == f"1 recording(s) indexed, 2 failed: {bad[0]}, {bad[1]}", \
            f"the last line names every failed recording, {good} is not one: {last}"


def _requests_without_build(stem, tid):
    return [m.telemetry_laps_data(rec=stem, build=False),
            m.telemetry_lap_data(stem, "1", "3", build=False),
            m.telemetry_learn_data(stem, tid, build=False)]


def t_telemetry_requests_never_build_a_lap_index():
    import gt7_laps
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem, cache = _stem(path), os.path.join(rec_dir, _stem(path) + ".laps.json")
        tid = m._telemetry_dbs()[0].layouts()[0]["id"]
        real = gt7_laps.index

        def no_replay(*_a, **_k):
            raise AssertionError("a request replayed the recording")
        gt7_laps.index = no_replay
        try:
            answers = _requests_without_build(stem, tid)
        finally:
            gt7_laps.index = real
        want = {"ok": True, "unindexed": 1,
                "note": f"{stem} has no lap index yet: racecast telemetry index builds it",
                "data_version": m._telemetry_data_version()}
        assert answers == [want] * 3, f"each request answers unindexed: {answers}"
        assert not os.path.exists(cache), "a request wrote a lap index"
        with contextlib.redirect_stdout(io.StringIO()):
            m.telemetry_index_cmd([])
        assert os.path.exists(cache), "the CLI index command still builds"
        laps, lap, learn = _requests_without_build(stem, tid)
        assert laps["ok"] and len(laps["laps"]) == 4 and "unindexed" not in laps, laps
        assert lap["ok"] and lap["lap"]["trace"], lap
        assert learn["ok"] and learn["learned"] is True, learn


def t_telemetry_requests_after_a_set_track_do_not_rebuild():
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem, cache = _stem(path), os.path.join(rec_dir, _stem(path) + ".laps.json")
        tid = m._telemetry_dbs()[0].layouts()[0]["id"]
        assert m.telemetry_learn_data(stem, tid)["ok"], "the default form still builds"
        mtime = os.stat(cache).st_mtime_ns
        answers = _requests_without_build(stem, tid)
        assert [a.get("unindexed") for a in answers] == [1, 1, 1], \
            f"a Set track makes the index stale and no request rebuilds it: {answers}"
        assert {a.get("data_version") for a in answers} == {m._telemetry_data_version()}, \
            f"each answer names the data version it checked against: {answers}"
        assert os.stat(cache).st_mtime_ns == mtime, "a request rewrote the stale index"


def t_telemetry_requests_check_the_recording_before_the_index():
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        tid = m._telemetry_dbs()[0].layouts()[0]["id"]
        for d in _requests_without_build("nope", tid):
            assert d == {"ok": False, "error": "no recording named 'nope'"}, d
        path = tgl.write_circle_recording(rec_dir)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(path)}
        for d in _requests_without_build(_stem(path), tid):
            assert d == {"ok": False, "error": "recording in progress: stop the recording "
                                               "to analyse it"}, d


def t_report_read_data_serves_only_written_reports():
    with tempfile.TemporaryDirectory() as td:
        real = m._reports_dir
        m._reports_dir = lambda: td
        try:
            with open(os.path.join(td, "Event 2026-10-09.html"), "w", encoding="utf-8") as fh:
                fh.write("<p>r</p>")
            with open(os.path.join(td, "notes.txt"), "w", encoding="utf-8") as fh:
                fh.write("x")
            d = m.report_read_data("Event 2026-10-09.html")
            assert d == {"ok": True, "path": os.path.join(td, "Event 2026-10-09.html"),
                         "html": "<p>r</p>"}, d
            for bad in ("notes.txt", "../Event 2026-10-09.html", "missing.html", "", None):
                d = m.report_read_data(bad)
                assert d["ok"] is False and td not in d["error"], (bad, d)
        finally:
            m._reports_dir = real


def t_report_latest_data_serves_the_newest_written_report():
    with tempfile.TemporaryDirectory() as td:
        real = m._reports_dir
        m._reports_dir = lambda: td
        try:
            assert m.report_latest_data() == {"ok": False, "none": True, "error": "no report yet"}
            for name, body, at in (("Event A.html", "<p>a</p>", 1000), ("Event B.html", "<p>b</p>", 2000),
                                   ("newer.txt", "x", 3000)):
                path = os.path.join(td, name)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(body)
                os.utime(path, (at, at))
            d = m.report_latest_data()
            assert d == {"ok": True, "path": os.path.join(td, "Event B.html"), "html": "<p>b</p>"}, \
                f"the newest .html report is shown: {d}"
        finally:
            m._reports_dir = real


def t_report_telemetry_still_builds_the_lap_index():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        cache = os.path.join(rec_dir, _stem(path) + ".laps.json")
        real = m._profile_has_telemetry
        m._profile_has_telemetry = lambda: True
        try:
            block = m._report_telemetry(1_699_999_000.0, 1_700_001_000.0)
        finally:
            m._profile_has_telemetry = real
        assert block is not None and os.path.exists(cache), \
            "the CLI and event-stop report build the index they need"


def t_report_telemetry_uses_current_context_without_reindex():
    import gt7_context as gc
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m.telemetry_laps_data(rec=_stem(path))
        gc.Store.for_recording(path).save({'sessions': {'1': {
            'confirmed': True, 'settings': {'bop': True}, 'stints': [
                {'id': 'rm', 'start_lap': 1, 'compound': 'RM', 'confirmed': True,
                 'tyre_service': False, 'warmup_laps': 0}]}}}, expected=0)
        real = m._profile_has_telemetry
        m._profile_has_telemetry = lambda: True
        try:
            block = m._report_telemetry(1_699_999_000.0, 1_700_001_000.0)
        finally:
            m._profile_has_telemetry = real
        assert block['groups'][0]['compound'] == 'RM', 'report must join current context'
        assert block['groups'][0]['context_confirmed']
        assert block['context_snapshots'][_stem(path)]['revision'] == 1
        assert 'draft' not in block['context_snapshots'][_stem(path)]


def t_telemetry_list_counts_laps_from_the_cache():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import gt7_recording as gr
        a = tgl.write_circle_recording(rec_dir)
        b = tgl.write_circle_recording(rec_dir, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0)
        m.telemetry_laps_data(rec=_stem(a))
        replayed = []
        real = gr.replay_counts
        gr.replay_counts = lambda path: replayed.append(os.path.basename(path)) or real(path)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                m.telemetry_list_cmd([])
        finally:
            gr.replay_counts = real
        lines = out.getvalue().splitlines()
        assert replayed == [os.path.basename(b)], f"a cached recording is not replayed: {replayed}"
        assert "   4 laps" in lines[0] and "   3 laps" in lines[1], lines


def t_telemetry_laps_data_names_a_broken_recording_without_its_path():
    with _telemetry_sandbox() as (rec_dir, tgl):
        import gt7_recording
        stem = _stem(tgl.write_circle_recording(rec_dir))
        real = m._telemetry_index

        def broken(path, dbs=None):
            raise gt7_recording.RecordingError(f"{path}: damaged")
        m._telemetry_index = broken
        try:
            d = m.telemetry_laps_data(rec=stem)
        finally:
            m._telemetry_index = real
        assert d["ok"] is False and rec_dir not in d["error"], d


def t_telemetry_channel_detail_reuses_the_index_and_refuses_invalid_or_active_sources():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        unknown = m.telemetry_channels_data(stem, '1', '3', keys='rpm', axis='time', start='1', end='2')
        assert unknown.get('unindexed') == 1, 'channel requests must not build a capture index'
        m.telemetry_lap_data(stem, '1', '3')
        answer = m.telemetry_channels_data(stem, '1', '3', keys='rpm,gear', axis='time', start='1', end='2')
        assert answer['ok'] and answer['detail']['rows'] and answer['detail']['availability']['gear']['constant']
        assert 'throttle_pct' not in answer['detail']['rows'][0], 'detail carries only selected channels'
        assert m.telemetry_channels_data()['channels']
        bad = m.telemetry_channels_data(stem, '1', '3', keys='rpm', axis='time', start='0', end='100')
        assert not bad['ok'] and '30 seconds' in bad['error']
        missing = m.telemetry_channels_data('../elsewhere', '1', '3', keys='rpm')
        assert not missing['ok'] and 'no recording named' in missing['error']
        m._relay_record_status = lambda: {'active': True, 'file': os.path.basename(path)}
        active = m.telemetry_channels_data(stem, '1', '3', keys='rpm')
        assert not active['ok'] and 'recording in progress' in active['error']


def t_channel_api_rejects_boolean_bounds_and_fractional_session_numbers():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        for session in (True, 1.5):
            response = m.telemetry_channels_data(stem, session, 3, keys='rpm', axis='time', start=0, end=1)
            assert not response['ok'] and 'session and lap' in response['error'], 'invalid session identity must not become a valid lap request'
        response = m.telemetry_channels_data(stem, 1, 3, keys='rpm', axis='time', start=True, end=2)
        assert not response['ok'] and 'boolean' in response['error'], 'boolean bounds must not become measured time values'


def t_shift_reference_search_reports_the_local_cache_without_a_recording():
    import gt7_shifts

    class Cars:
        rows = [{'id': 485, 'maker': 'Toyota', 'name': "Supra GT500 '97", 'group': 'Gr.2'},
                {'id': 486, 'maker': 'Toyota', 'name': 'Supra RZ', 'group': None}]

        def search(self, query, limit=25):
            return [dict(r) for r in self.rows if query.lower() in (r['maker']+' '+r['name']).lower()][:limit]

        def lookup(self, car_id):
            return next((dict(r) for r in self.rows if r['id'] == car_id), None)

    with _telemetry_sandbox() as (_rec_dir, tgl):
        m._telemetry_dbs = lambda: (tgl.FakeTracks(), Cars())
        cache = gt7_shifts.Cache(m._runtime_base_dir())
        os.makedirs(cache.root)
        with open(cache.path(485), 'w', encoding='utf-8') as fh:
            json.dump({'format': 'racecast-shift-source', 'version': 1, 'car_id': 485, 'curve': None,
                       'ratios': [2.0, 1.0], 'revbar_rpm': None,
                       'source': {'identity': gt7_shifts.SOURCE, 'commit': 'a'*40,
                                  'fetched_at': '2026-10-16T10:00:00+00:00'}}, fh)
        with open(cache.path(486), 'w', encoding='utf-8') as fh:
            fh.write('{"format": "other"}')
        found = m.telemetry_shift_references_data('supra')
        assert found['ok'] and [c['id'] for c in found['cars']] == [485, 486]
        first, second = found['cars']
        assert first['cached'] and first['ratios'] and not first['curve'] and first['fetched_at'].startswith('2026-10-16')
        assert not second['cached'] and second['error'], 'an unreadable cache entry is reported, not hidden'
        cached = m.telemetry_shift_references_data('')
        assert [c['id'] for c in cached['cars']] == [485, 486], 'an empty query lists the cars with local entries'


def t_track_definition_editor_apply_is_explicit_scoped_and_revisioned():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        read = m.telemetry_track_definition_read_data(stem, '1', '3')
        assert read['ok'] and read['definition']['reviewed'] is False
        draft = read['definition']
        draft['numbering_scheme'] = 'Reviewed synthetic test'
        draft['reviewed'] = True
        draft['variants'][0].update(kind='coaching', reviewed=True)
        payload = {'rec': stem, 'session': 1, 'lap': 3, 'profile': read['profile'],
                   'source_id': read['source_id'], 'expected_revision': read['revision'], 'definition': draft}
        saved = m.telemetry_track_definition_write_data(payload)
        assert saved['ok'] and saved['revision'] == 1
        stale = m.telemetry_track_definition_write_data(payload)
        assert not stale['ok'] and stale.get('conflict') and 'changed' in stale['error']
        foreign = dict(payload, profile='elsewhere', expected_revision=1)
        denied = m.telemetry_track_definition_write_data(foreign)
        assert not denied['ok'] and denied.get('conflict') and 'profile' in denied['error']
        replaced = m.telemetry_track_definition_write_data(dict(payload, source_id='other', expected_revision=1))
        assert not replaced['ok'] and replaced.get('conflict') and 'identity' in replaced['error'], \
            'a replaced recording must not authorize a shared map edit'
        current = m.telemetry_track_definition_read_data(stem, '1', '3')
        assert current['definition']['reviewed'] and current['revision'] == 1


def t_track_definition_editor_keeps_its_map_when_the_draft_does_not_project():
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        m.telemetry_lap_data(stem, '1', '3')
        draft = m.telemetry_track_definition_read_data(stem, '1', '3')['definition']
        off = draft['variants'][0]['boundaries'][1]
        draft['variants'][0]['boundaries'][0] = dict(off)
        draft['variants'][0]['boundaries'][-1] = dict(off)
        m._telemetry_definition_store().save(draft, 0)
        read = m.telemetry_track_definition_read_data(stem, '1', '3')
        assert read['ok'] and read['geometry'] and read['projection'] is None, read
        assert 'start/finish' in read['projection_error'], 'the editor must stay usable to move the boundary back'


def t_sector_variant_selection_is_session_scoped_and_preserves_notes_and_drafts():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        context = m.telemetry_context_read_data(stem)
        initial = {'rec': stem, 'profile': context['profile'], 'source_id': context['context']['source_id'],
                   'expected_revision': context['context']['revision'], 'action': 'save',
                   'data': {'notes': [{'id': 'keep', 'scope': 'recording', 'text': 'Keep notes'}],
                            'sessions': {}, 'track_definition': None}, 'draft': {'fuel': '1e'}}
        context = m.telemetry_context_write_data(initial)
        payload = {'rec': stem, 'profile': context['profile'], 'source_id': context['context']['source_id'],
                   'expected_revision': context['context']['revision'], 'action': 'select-track-variant',
                   'session': 1, 'lap': 3, 'variant_id': 'provisional-3'}
        selected = m.telemetry_context_write_data(payload)
        assert selected['ok'], selected
        assert selected['context']['data']['notes'][0]['text'] == 'Keep notes'
        assert selected['context']['draft'] == {'fuel': '1e'}
        choice = selected['context']['data']['track_definition']['selections']['1']
        assert choice == {'layout_id': 'ring01', 'reverse': False, 'variant_id': 'provisional-3'}
        assert m.telemetry_lap_data(stem, '1', '3')['lap']['sector_variant_id'] == 'provisional-3'


def t_comparison_pool_reports_larger_sector_sources_without_promoting_proposals():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        pool = m.telemetry_laps_data(rec=stem, session='1', lap='3', track='ring01', car=str(tgl.CAR))
        theory = pool.get('sector_theory')
        assert theory and len(theory['best_sectors']) == 3, 'larger-sector pool must expose each best source'
        assert all(s['source']['rec'] == stem and s['source']['lap'] >= 2 for s in theory['best_sectors'])
        assert not theory['confirmed'], 'proposed divisions cannot become confirmed pool bests'


def t_telemetry_lap_data_returns_the_trace():
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        d = m.telemetry_lap_data(stem, "1", "3")
        assert d["ok"] and d["lap"]["lap"] == 3 and d["lap"]["trace"][0]["d"] == 0.0
        assert (d["step_m"], d["sector_m"]) == (5.0, 200.0) and "points" not in d["lap"]
        assert m.telemetry_lap_data(stem, "1", "99")["ok"] is False
        assert m.telemetry_lap_data(stem, "x", "3")["ok"] is False
        assert m.telemetry_lap_data(stem, None, "3")["ok"] is False


def t_telemetry_lap_data_refuses_the_open_file():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(path)}
        assert m.telemetry_lap_data(_stem(path), "1", "3") == {
            "ok": False, "error": "recording in progress: stop the recording to analyse it"}


def t_telemetry_index_is_memoised_until_the_file_or_the_data_change():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        first = m._telemetry_index(path)
        assert m._telemetry_index(path) is first, "an unchanged recording is not read again"
        with open(path, "ab") as fh:
            fh.write(b"\x00")
        second = m._telemetry_index(path)
        assert second is not first, "a grown recording is read again"
        os.makedirs(os.path.join(m._runtime_base_dir(), "gt7"))
        with open(os.path.join(m._runtime_base_dir(), "gt7", "learned-tracks.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{}")
        assert m._telemetry_index(path) is not second, "a learned track is read again"
        assert m.TELEMETRY_MEMO_MAX >= 4096, "a list scan of every recording must fit the memo"
        real_max, m.TELEMETRY_MEMO_MAX = m.TELEMETRY_MEMO_MAX, 3
        try:
            for k in range(m.TELEMETRY_MEMO_MAX + 1):
                m._telemetry_index(tgl.write_circle_recording(
                    rec_dir, t0=1_700_007_200.0 + 3600 * k, n=40))
            assert len(m._TELEMETRY_MEMO) == m.TELEMETRY_MEMO_MAX, "the memo stays bounded"
        finally:
            m.TELEMETRY_MEMO_MAX = real_max
        assert path not in m._TELEMETRY_MEMO, "the least recently used index goes first"


def t_shift_analysis_uses_the_recorded_car_and_manual_context_without_network():
    import http_util
    with _telemetry_sandbox() as (rec_dir, fixture):
        path = fixture.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        context = m.telemetry_context_read_data(stem)
        data = context['context']['data']
        data['sessions']['1'] = {'settings': {}, 'confirmed': True,
                                 'shift_reference': {'car_id': fixture.CAR, 'targets': {'2': 5500},
                                                     'configuration': 'Fixed test', 'provenance': 'Own event test', 'confirmed': True}}
        saved = m.telemetry_context_write_data({'rec': stem, 'profile': context['profile'],
                                                'source_id': context['context']['source_id'],
                                                'expected_revision': 0, 'data': data})
        assert saved['ok'], saved
        original = http_util.open_url
        try:
            http_util.open_url = lambda *a, **k: (_ for _ in ()).throw(AssertionError('lookup must remain offline'))
            reply = m.telemetry_shifts_data(stem, '1', '3')
        finally:
            http_util.open_url = original
        assert reply['ok'] and reply['analysis']['reference']['car_id'] == fixture.CAR, \
            'shift lookup must resolve the recorded vehicle'
        assert reply['analysis']['reference']['kind'] == 'manual-event'
        assert reply['analysis']['reference']['event_confirmed']
        assert reply['analysis']['reference']['targets'][0]['rpm'] == 5500
        assert m.telemetry_shifts_data(stem, '1', '3') == reply, 'warm lookup must retain its reference snapshot'
        bad = m.telemetry_shifts_data(stem, '1', 'missing')
        assert not bad['ok'] and bad.get('invalid') and 'number' in bad['error']


def t_closed_recordings_expose_shift_lookup_for_their_final_partial_segment():
    with _telemetry_sandbox() as (rec_dir, fixture):
        path = fixture.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        final = m._telemetry_cached_full(path)['open_lap']
        reply = m.telemetry_shifts_data(stem, str(final['session']), str(final['lap']))
        assert reply['ok'] and reply['analysis']['reference']['car_id'] == fixture.CAR, \
            'a closed capture must retain available references for its final partial segment'


def t_active_capture_is_refused_before_shift_packet_reads():
    with _telemetry_sandbox() as (rec_dir, fixture):
        path = fixture.write_circle_recording(rec_dir)
        stem = _stem(path)
        m.telemetry_lap_data(stem, '1', '3')
        original = m._relay_open_file
        try:
            m._relay_open_file = lambda: stem
            reply = m.telemetry_shifts_data(stem, '1', '3')
        finally:
            m._relay_open_file = original
        assert not reply['ok'] and reply.get('invalid') and 'in progress' in reply['error'], \
            'active captures cannot enter post-session shift analysis'


def t_telemetry_tracks_data_lists_layouts():
    with _telemetry_sandbox():
        d = m.telemetry_tracks_data()
        assert d == {"ok": True, "tracks": [{"id": "ring01", "track": "Test Ring",
                                             "layout": "Full", "reverse": False}]}


def t_telemetry_learn_data_records_the_assignment():
    import gt7_tracks
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        base, bundled = m._runtime_base_dir(), m.resource_path("assets/gt7")
        tid = gt7_tracks.TrackDB.load(base, bundled).layouts()[0]["id"]
        assert m.telemetry_learn_data(stem, "no-such-layout")["ok"] is False
        assert m.telemetry_learn_data("nope", tid)["ok"] is False
        d = m.telemetry_learn_data(stem, tid)
        assert d["ok"] and d["track"]["id"] == tid and d["learned"] is True, d
        assert gt7_tracks.TrackDB.load(base, bundled).assignment(f"solo/{stem}") == tid
        laps = m.telemetry_laps_data(rec=stem)["laps"]
        assert {lap["track_id"] for lap in laps} == {tid}, "the assignment wins for every session"


def _sessions_recording(rec_dir, tgl):
    """Three GT7 sessions of counted laps: session 2 on a 1000 m ring, session 3 on a
    longer one."""
    import random

    class _Steady(random.Random):        # no paused packet, no jitter
        def random(self):
            return 0.5
    return tgl._write_sessions(rec_dir, _Steady(7))


def t_telemetry_learn_data_learns_one_session_only():
    import gt7_tracks
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        stem = _stem(_sessions_recording(rec_dir, tgl))
        base, bundled = m._runtime_base_dir(), m.resource_path("assets/gt7")
        tid = gt7_tracks.TrackDB.load(base, bundled).layouts()[0]["id"]
        d = m.telemetry_learn_data(stem, tid, session=2)
        assert d["ok"] and d["learned"] is True, d
        db = gt7_tracks.TrackDB.load(base, bundled)
        assert db.assignment(f"solo/{stem}") is None, "the recording as a whole stays unassigned"
        assert db.assignment(f"solo/{stem}#2") == tid
        assert abs(db.line_length(tid) - 1000.0) < 30.0, \
            f"the line comes from session 2's 1000 m ring, not the longest lap: {db.line_length(tid)}"
        laps = m.telemetry_laps_data(rec=stem)
        by_session = {}
        for lap in laps["laps"]:
            by_session.setdefault(lap["session"], set()).add(lap["track_id"])
        assert by_session[2] == {tid} and by_session[3] == {None}, by_session
        assert laps["recording"]["sessions"]["2"]["id"] == tid, laps["recording"]["sessions"]


def t_telemetry_learn_data_needs_a_session_with_counted_laps():
    import gt7_tracks
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        stem = _stem(_sessions_recording(rec_dir, tgl))
        base, bundled = m._runtime_base_dir(), m.resource_path("assets/gt7")
        tid = gt7_tracks.TrackDB.load(base, bundled).layouts()[0]["id"]
        d = m.telemetry_learn_data(stem, tid)
        assert d == {"ok": False, "error": "this recording holds counted laps of several "
                                           "sessions: set the track of one session"}, d
        for bad in (0, -1, True, "2"):
            assert m.telemetry_learn_data(stem, tid, session=bad) == {
                "ok": False, "error": "invalid session"}, bad
        d = m.telemetry_learn_data(stem, tid, session=9)
        assert d == {"ok": False, "error": "session 9 has no counted lap to learn the "
                                           "track from"}, d
        assert not os.path.exists(os.path.join(base, "gt7", "learned-tracks.json")), \
            "a refused learn writes nothing"


def t_telemetry_learn_data_keeps_a_downloaded_line():
    import gt7_data, gt7_tracks
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        base, bundled = m._runtime_base_dir(), m.resource_path("assets/gt7")
        cars = m._telemetry_dbs()[1]
        tid = gt7_tracks.TrackDB.load(base, bundled).layouts()[0]["id"]
        sig = os.path.join(base, "signatures.json")
        os.makedirs(base, exist_ok=True)
        with open(sig, "w", encoding="utf-8") as fh:
            json.dump({"signatures": [{"official_id": tid, "official_name": "X", "length_m": 19.0,
                                       "min_x": 9000.0, "max_x": 9019.0, "min_z": 9000.0,
                                       "max_z": 9000.0, "reverse": None, "ambiguous_with": [],
                                       "flags": [],
                                       "path": [[9000.0 + i, 9000.0] for i in range(20)]}]}, fh)

        def db():
            return gt7_tracks.TrackDB(os.path.join(bundled, "index.json"), sig,
                                      gt7_data.learned_path(base))
        m._telemetry_dbs = lambda: (db(), cars)
        full = m._telemetry_full_index

        def no_replay(*_a):
            raise AssertionError("an assignment needs no lap index")
        m._telemetry_full_index = no_replay
        try:
            d = m.telemetry_learn_data(stem, tid)
            one = m.telemetry_learn_data(stem, tid, session=3)
        finally:
            m._telemetry_full_index = full
        assert d["ok"] and d["learned"] is False, f"only the recording is assigned: {d}"
        assert db().assignment(f"solo/{stem}") == tid
        assert one["ok"] and one["learned"] is False, one
        assert db().assignment(f"solo/{stem}#3") == tid, "a session is assigned on its own key"
        assert abs(db().line_length(tid) - 38.0) < 0.5, f"the downloaded line stays: {db().line_length(tid)}"


def t_telemetry_learn_data_hides_the_path_of_a_failed_write():
    import gt7_tracks
    with _telemetry_sandbox(fake_dbs=False) as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        real = gt7_tracks.TrackDB.learn

        def locked(self, *_a, **_k):
            raise PermissionError(13, "Permission denied", os.path.join(rec_dir, "x.json"))
        gt7_tracks.TrackDB.learn = locked
        try:
            tid = m._telemetry_dbs()[0].layouts()[0]["id"]
            d = m.telemetry_learn_data(stem, tid)
        finally:
            gt7_tracks.TrackDB.learn = real
        assert d == {"ok": False, "error": "could not save the learned track: Permission denied"}, d


def t_telemetry_learn_data_refuses_the_open_file():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(path)}
        assert m.telemetry_learn_data(_stem(path), "ring01") == {
            "ok": False, "error": "recording in progress: stop the recording to analyse it"}


def t_telemetry_delete_removes_the_lap_index():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m.telemetry_laps_data(rec=_stem(path))
        cache = os.path.join(rec_dir, _stem(path) + ".laps.json")
        assert os.path.exists(cache) and path in m._TELEMETRY_MEMO
        sidecar = os.path.join(rec_dir, _stem(path) + ".track.json")
        with open(sidecar, "w", encoding="utf-8") as fh:
            fh.write('{"id": "ring01"}')
        m.telemetry_delete_cmd([_stem(path)])
        assert not os.path.exists(cache) and not os.path.exists(path)
        assert not os.path.exists(sidecar), "the recording's picked-layout file must go with it"
        assert path not in m._TELEMETRY_MEMO


def t_telemetry_delete_data_removes_a_recording_for_the_control_center():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        keep = tgl.write_circle_recording(rec_dir, t0=1_700_007_200.0)
        m.telemetry_laps_data(rec=_stem(path))
        cache = os.path.join(rec_dir, _stem(path) + ".laps.json")
        os.makedirs(os.path.join(rec_dir, _stem(path)))                 # an export folder
        d = m.telemetry_delete_data(_stem(path))
        assert d == {"ok": True, "deleted": os.path.basename(path), "notes": []}, d
        for gone in (path, cache, os.path.join(rec_dir, _stem(path))):
            assert not os.path.exists(gone), gone
        assert path not in m._TELEMETRY_MEMO and os.path.exists(keep), "only that recording goes"
        for bad in ("", "../etc", _stem(path), "latest"):
            r = m.telemetry_delete_data(bad)
            assert r["ok"] is False and "no recording named" in r["error"], (bad, r)
        assert os.path.exists(keep), "a delete names its recording: 'latest' is no name"


def t_telemetry_delete_data_refuses_the_open_file_without_a_path():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(path)}
        m._running_relay_profile = lambda: "solo"
        d = m.telemetry_delete_data(_stem(path))
        assert d["ok"] is False and "currently recording" in d["error"] and os.path.exists(path), d
        m._relay_record_status = lambda: None
        real = m.os.remove

        def locked(f):
            raise PermissionError(13, "Permission denied", f)
        m.os.remove = locked
        try:
            d = m.telemetry_delete_data(_stem(path))
        finally:
            m.os.remove = real
        assert d == {"ok": False, "error": f"could not delete {os.path.basename(path)}: "
                                          "Permission denied"}, d
        assert rec_dir not in d["error"], "machine paths stay server-side"


def t_telemetry_comparisons_follow_context_revisions_without_reindexing():
    import gt7_context as gc
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        raw = m.telemetry_laps_data(rec=stem)
        settings = {'notes': [], 'sessions': {'1': {'confirmed': True, 'settings': {'bop': True},
                     'stints': [{'id': 'rm', 'start_lap': 1, 'compound': 'RM', 'confirmed': True,
                                 'tyre_service': False, 'warmup_laps': 0},
                                {'id': 'rh', 'start_lap': 2, 'compound': 'RH', 'confirmed': True,
                                 'tyre_service': True, 'warmup_laps': 1}]}}}
        store = gc.Store.for_recording(path)
        store.save(settings, expected=0)
        indexed_stamp = os.stat(gc._stem(path) + '.laps.json').st_mtime_ns
        answer = m.telemetry_laps_data(rec=stem)
        lap = next(l for l in answer['laps'] if l['lap'] == 3)
        assert lap['analysis_role'] == 'warmup' and not lap['comparison_eligible']
        pool = m.telemetry_laps_data(rec=stem, session='1', lap='4', track='ring01', car=str(tgl.CAR))
        assert [l['lap'] for l in pool['laps']] == [4], pool
        broader = m.telemetry_laps_data(rec=stem, session='1', lap='4', track='ring01',
                                       car=str(tgl.CAR), compare_all=True)
        assert {l['lap'] for l in broader['laps']} == {2, 3, 4}
        settings['sessions']['1']['stints'][1]['warmup_laps'] = 0
        store.save(settings, expected=1)
        updated = m.telemetry_laps_data(rec=stem, session='1', lap='4', track='ring01', car=str(tgl.CAR))
        assert {l['lap'] for l in updated['laps']} == {3, 4}
        assert os.stat(gc._stem(path) + '.laps.json').st_mtime_ns == indexed_stamp, \
            'context edits join existing measurements rather than rebuilding the raw index'
        assert [l['gt7_time_s'] for l in answer['laps']] == [l['gt7_time_s'] for l in raw['laps']]


def t_telemetry_context_data_is_profile_scoped_and_usable_during_recording():
    import gt7_context as context
    import test_gt7_context as tc
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        stem = _stem(path)
        get = m.telemetry_context_read_data(stem)
        assert get['ok'] and get['context']['revision'] == 0
        payload = {'rec': stem, 'profile': get['profile'], 'source_id': get['context']['source_id'],
                   'expected_revision': 0, 'action': 'save', 'data': tc.data()}
        saved = m.telemetry_context_write_data(payload)
        assert saved['ok'] and saved['context']['revision'] == 1
        bad = dict(payload, profile='another-profile')
        refused = m.telemetry_context_write_data(bad)
        assert not refused['ok'] and refused['conflict'] and refused['error'].startswith('active profile changed')
        foreign = dict(payload, source_id='wrong-recording', expected_revision=1)
        refused = m.telemetry_context_write_data(foreign)
        assert not refused['ok'] and refused['conflict'] and refused['error'].startswith('recording identity changed')
        stale = m.telemetry_context_write_data(payload)
        assert not stale['ok'] and stale['conflict']
        assert not m.telemetry_context_read_data('../outside')['ok']
        real = m._relay_open_file
        m._relay_open_file = lambda: os.path.basename(path)
        try:
            assert m.telemetry_context_read_data(stem)['ok'], 'notes remain editable while recording'
        finally:
            m._relay_open_file = real
        assert context.Store.for_recording(path).read()['revision'] == 1
        m.telemetry_delete_data(stem)
        assert not os.path.exists(context.Store(_context_path(path), 'unused').path)


def t_corrupt_optional_templates_or_history_do_not_hide_valid_recording_notes():
    import gt7_context as gc
    import test_gt7_context as tc
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        store = gc.Store.for_recording(path)
        store.save(tc.data(), 0)
        templates = os.path.join(gc._profile_root(rec_dir), 'telemetry-templates.json')
        gc._atomic(templates, {'version': 1, 'templates': {'bad': None}})
        reply = m.telemetry_context_read_data(_stem(path))
        assert reply['ok'] and reply['context']['data']['notes'] == tc.data()['notes'], \
            'invalid optional templates must not hide saved notes'
        assert reply['templates'] == {} and reply['templates_error']
        gc._atomic(templates, {'version': 1, 'templates': {}})
        gc._atomic(os.path.join(store.history_dir, '0.json.gz'), [], compressed=True)
        reply = m.telemetry_context_read_data(_stem(path))
        assert reply['ok'] and reply['context']['data']['notes'] == tc.data()['notes'], \
            'invalid optional history must not hide saved notes'
        assert reply['history'] == [] and reply['history_error']


def _context_path(path):
    return path[:-len('.gt7rec')] + '.context.json'


def t_telemetry_exposes_an_open_capture_without_inventing_a_finished_lap():
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        d = m.telemetry_laps_data(rec=stem)
        assert len(d["laps"]) == 4
        assert d["open_lap"]["lap"] == 5 and d["open_lap"]["time_s"] is None
        tail = m.telemetry_lap_data(stem, "1", "5")
        assert tail["ok"] and tail["lap"]["trace"]
        assert not tail["lap"]["capture_complete"] and not tail["lap"]["pace_eligible"]
        for _stamp, idx in m._TELEMETRY_MEMO.values():
            assert "trace" not in idx["open_lap"] and "points" not in idx["open_lap"]
        missing = m.telemetry_lap_data(stem, "1", "99")
        assert missing["ok"] is False and missing["error"] == f"no lap 99 in session 1 of {stem}"


def t_telemetry_memo_holds_summaries_and_lap_data_the_full_trace():
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        assert m.telemetry_laps_data(rec=stem)["ok"]
        for _stamp, idx in m._TELEMETRY_MEMO.values():
            assert all("trace" not in lap and "points" not in lap for lap in idx["laps"]), \
                "the memo keeps no traces or points"
        d = m.telemetry_lap_data(stem, "1", "3")
        assert d["ok"] and len(d["lap"]["trace"]) > 100, "lap_data reads the full trace"
        for _stamp, idx in m._TELEMETRY_MEMO.values():
            assert all("trace" not in lap for lap in idx["laps"]), "lap_data never memoises a trace"
        full = m._telemetry_full_index(m._find_recording(rec_dir, stem),
                                       (tgl.FakeTracks(), tgl.FakeCars()))
        assert all(lap["trace"] and "points" in lap for lap in full["laps"]), \
            "the full index keeps every lap's trace and points"


def t_telemetry_index_builds_once_under_concurrent_requests():
    import threading
    import gt7_laps
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir, n=40)
        real, calls, gate = gt7_laps.index, [], threading.Event()

        def slow(*a, **k):
            calls.append(1)
            gate.wait(2.0)
            return real(*a, **k)
        gt7_laps.index = slow
        out = []
        try:
            threads = [threading.Thread(target=lambda: out.append(m._telemetry_index(path)))
                       for _ in range(2)]
            for t in threads:
                t.start()
            time.sleep(0.2)
            gate.set()
            for t in threads:
                t.join()
        finally:
            gt7_laps.index = real
        assert len(calls) == 1, f"two requests built the index {len(calls)} times"
        assert len(out) == 2 and out[0] is out[1], "both requests get the one memo entry"


def t_telemetry_data_functions_catch_any_error_without_paths():
    import struct
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        real_index, real_full = m._telemetry_index, m._telemetry_full_index
        for exc in (struct.error("unpack requires a buffer of 4 bytes"),
                    RuntimeError(f"broken file {os.path.join(rec_dir, stem)}.gt7rec"),
                    KeyError(rec_dir)):
            def boom(path, dbs=None, _exc=exc, **_k):
                raise _exc
            m._telemetry_index = m._telemetry_full_index = boom
            try:
                results = [m.telemetry_laps_data(rec=stem),
                           m.telemetry_laps_data(track="ring01", car=str(tgl.CAR)),
                           m.telemetry_lap_data(stem, "1", "3"),
                           m.telemetry_learn_data(stem, "ring01")]
            finally:
                m._telemetry_index, m._telemetry_full_index = real_index, real_full
            for d in results[:1] + results[2:]:
                assert d["ok"] is False and rec_dir not in d["error"], d
            assert results[1]["ok"] and results[1]["laps"] == [], \
                "one unreadable recording does not hide the pool"


def t_telemetry_reason_keeps_the_path_free_reason_of_a_recording_error():
    import gt7_recording
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "new.gt7rec")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write('{"format": "racecast-gt7rec", "version": 99}\n')
        try:
            gt7_recording.Recording(f)
            raise AssertionError("a newer format must not be read")
        except gt7_recording.RecordingError as e:
            text = m._telemetry_reason(e, "new.gt7rec")
        assert td not in text and "update racecast" in text and "new.gt7rec" in text, text


def t_telemetry_full_index_reads_a_stale_cache_once():
    import gt7_laps
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir)
        m._telemetry_full_index(path)
        with open(path, "ab") as fh:
            fh.write(b"\x00")                       # grown: the cache is stale now
        loads, real = [], gt7_laps._load_cache
        gt7_laps._load_cache = lambda p: loads.append(p) or real(p)
        try:
            assert m._telemetry_full_index(path)["laps"]
        finally:
            gt7_laps._load_cache = real
        assert len(loads) == 1, f"one read of the stale cache per index: {len(loads)}"


def t_telemetry_reason_names_no_path():
    import gt7_recording
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "a.gt7rec")
        assert m._telemetry_reason(PermissionError(13, "Permission denied", f)) == \
            "Permission denied"
        assert m._telemetry_reason(gt7_recording.RecordingError(f"{f}: bad"), "a") == \
            "a is not a readable recording"
        assert m._telemetry_reason(ValueError("need 10 points")) == "need 10 points", \
            "our own ValueError texts pass through"
        assert m._telemetry_reason(RuntimeError(f"broken {f}")) == "RuntimeError", \
            "an unexpected error shows only its type"


def t_telemetry_laps_data_returns_copies_of_the_memo():
    with _telemetry_sandbox() as (rec_dir, tgl):
        stem = _stem(tgl.write_circle_recording(rec_dir))
        d = m.telemetry_laps_data(rec=stem)
        d["laps"][0]["time_s"] = -1.0
        p = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        p["laps"][0]["time_s"] = -1.0
        assert m.telemetry_laps_data(rec=stem)["laps"][0]["time_s"] != -1.0, \
            "a caller editing a lap leaves the memo intact"
        again = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        assert again["laps"][0]["time_s"] == 16.0


def t_telemetry_memo_holds_more_recordings_than_a_list_scans():
    import gt7_laps
    with _telemetry_sandbox() as (rec_dir, tgl):
        for k in range(10):
            tgl.write_circle_recording(rec_dir, t0=1_700_000_000.0 + 3600 * k, n=40)
        rows = m.telemetry_recordings_data()["recordings"]
        for r in rows:
            answer = m.telemetry_laps_data(rec=r["rec"])
            assert all(lap.get('larger_sectors') for lap in answer['laps']), 'warm-cache proof must include actual derived sector data'
        real, reads = gt7_laps.cached, []
        gt7_laps.cached = lambda *a, **k: reads.append(1) or real(*a, **k)
        try:
            for _ in range(2):
                m.telemetry_recordings_data()
                for r in rows:
                    m.telemetry_laps_data(rec=r["rec"])
                m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        finally:
            gt7_laps.cached = real
        assert reads == [], f"{len(reads)} cache-file reads for 10 memoised recordings"


def t_telemetry_pool_loads_the_track_data_only_for_a_stale_cache():
    with _telemetry_sandbox() as (rec_dir, tgl):
        paths = [tgl.write_circle_recording(rec_dir, t0=1_700_000_000.0 + 3600 * k, n=40)
                 for k in range(3)]
        m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        fake, calls = m._telemetry_dbs, []
        m._telemetry_dbs = lambda: calls.append(1) or fake()
        pool = lambda: m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
        m._TELEMETRY_MEMO.clear()
        assert pool()["ok"] and calls == [], "valid cache files need no track database"
        for path in paths[:2]:
            st = os.stat(path)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
        m._TELEMETRY_MEMO.clear()
        assert len(pool()["laps"]) == 9 and calls == [1], \
            f"two stale caches share one database load, not {len(calls)}"


def t_telemetry_pool_and_list_skip_the_file_the_relay_writes():
    import gt7_laps
    with _telemetry_sandbox() as (rec_dir, tgl):
        a = tgl.write_circle_recording(rec_dir)
        b = tgl.write_circle_recording(rec_dir, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0)
        m._relay_record_status = lambda: {"active": True, "file": os.path.basename(b)}
        real_index, real_cached, touched = gt7_laps.index, gt7_laps.cached, []

        def spy(fn):
            return lambda path, *a, **k: touched.append(path) or fn(path, *a, **k)
        gt7_laps.index, gt7_laps.cached = spy(real_index), spy(real_cached)
        try:
            p = m.telemetry_laps_data(track="ring01", car=str(tgl.CAR))
            rows = m.telemetry_recordings_data()["recordings"]
            assert b not in touched, "the pool and the list never index the open recording"
            mine = m.telemetry_laps_data(rec=_stem(b))
        finally:
            gt7_laps.index, gt7_laps.cached = real_index, real_cached
        assert [lap["time_s"] for lap in p["laps"]] == [16.0, 20.0, 20.0], p["laps"]
        assert {lap["rec"] for lap in p["laps"]} == {_stem(a)}
        top = rows[0]
        assert top["recording"] is True and top["indexed"] is False and top["laps"] is None
        assert mine == {"ok": False,
                        "error": "recording in progress: stop the recording to analyse it"}, \
            "the open recording is refused, not indexed cold"
        assert b not in touched, "refusing the open recording still never indexes it"


def t_telemetry_delete_reports_a_leftover_instead_of_failing():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir, n=40)
        m.telemetry_laps_data(rec=_stem(path))
        real = m.os.remove

        def remove(f):
            if f.endswith(".laps.json"):
                raise PermissionError(13, "Permission denied", f)
            real(f)
        m.os.remove = remove
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                m.telemetry_delete_cmd([_stem(path)])
        finally:
            m.os.remove = real
        assert not os.path.exists(path)
        text = out.getvalue()
        assert "deleted" in text and _stem(path) + ".laps.json" in text \
            and "Permission denied" in text, text


def t_telemetry_delete_removes_an_interrupted_cache_write():
    with _telemetry_sandbox() as (rec_dir, tgl):
        path = tgl.write_circle_recording(rec_dir, n=40)
        other = tgl.write_circle_recording(rec_dir, t0=1_700_007_200.0, n=40)
        tmp = os.path.join(rec_dir, _stem(path) + ".laps-abc123.tmp")
        keep = os.path.join(rec_dir, _stem(other) + ".laps-def456.tmp")
        for f in (tmp, keep):
            with open(f, "w", encoding="utf-8") as fh:
                fh.write("{")
        m.telemetry_delete_cmd([_stem(path)])
        assert not os.path.exists(tmp), "the interrupted cache write goes with the recording"
        assert os.path.exists(keep), "another recording's cache write stays"


def t_control_center_wires_the_telemetry_routes():
    with open(os.path.join(ROOT, "src", "racecast.py"), encoding="utf-8") as fh:
        src = fh.read()
    for key in ("recordings", "laps", "lap", "tracks", "learn"):
        assert f'"telemetry_{key}": telemetry_{key}_data,' in src, key


def t_route_obs_benchmark():
    action = m.route(["obs", "benchmark", "--window", "30"])
    assert action["command"] == "obs" and action["verb"] == "benchmark"
    assert action["rest"] == ["--window", "30"]
    assert m.DISPATCH[("obs", "benchmark")] is m.obs_benchmark_cmd


def t_parse_benchmark_args_defaults_and_flags():
    import obs_benchmark as ob
    import obs_ws
    assert m._parse_benchmark_args([]) == {
        "window_s": ob.DEFAULT_WINDOW_S, "settle_s": ob.DEFAULT_SETTLE_S,
        "scene": obs_ws.STINT_SCENE, "keep_recording": False, "json": False}
    o = m._parse_benchmark_args(["--window", "90", "--settle", "3", "--scene", "Split",
                                 "--keep-recording", "--json"])
    assert o == {"window_s": 90, "settle_s": 3, "scene": "Split",
                 "keep_recording": True, "json": True}


def t_parse_benchmark_args_rejects_bad_input():
    # OBS rebuilds its input after the rejoin; a settle below 3 s samples that (#618)
    for bad in (["--window"], ["--window", "x"], ["--window", "5"], ["--settle", "2"],
                ["--scene"], ["--bogus"]):
        try:
            m._parse_benchmark_args(bad)
        except ValueError:
            continue
        raise AssertionError(f"accepted {bad}")


def t_obs_benchmark_cmd_exits_when_relay_down():
    old = m._relay_http_ok
    m._relay_http_ok = lambda: False
    try:
        try:
            m.obs_benchmark_cmd([])
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert "relay not responding" in str(e.code)
    finally:
        m._relay_http_ok = old


def t_benchmark_relay_raises_when_the_relay_refuses_a_tier():
    old = m._relay_post_json
    sent = []
    m._relay_post_json = lambda url, body, timeout=3: sent.append((url, body)) or {
        "ok": False, "error": "unknown feed"}
    try:
        try:
            m._BenchmarkRelay("http://relay").set_quality("A", "robust")
            raise AssertionError("expected RuntimeError")
        except RuntimeError as exc:
            assert "unknown feed" in str(exc)
    finally:
        m._relay_post_json = old
    assert sent == [("http://relay/feed/A/quality", {"tier": "robust"})]


def t_benchmark_relay_rejoins_obs_through_the_feed_reset():
    old = m._relay_post_json
    sent = []
    m._relay_post_json = lambda url, body, timeout=3: sent.append((url, body)) or {
        "ok": True, "feed": "A"}
    try:
        m._BenchmarkRelay("http://relay").feed_reset("A")
        m._relay_post_json = lambda url, body, timeout=3: {"ok": False, "error": "no OBS"}
        try:
            m._BenchmarkRelay("http://relay").feed_reset("A")
            raise AssertionError("expected RuntimeError")
        except RuntimeError as exc:
            assert "no OBS" in str(exc)
    finally:
        m._relay_post_json = old
    assert sent == [("http://relay/obs/feed-reset", {"feed": "A"})]


def t_obs_refresh_cmd_exits_when_relay_down():
    old = m._relay_http_ok
    m._relay_http_ok = lambda: False
    try:
        try:
            m.obs_refresh_cmd([])
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert "relay not responding" in str(e.code)
    finally:
        m._relay_http_ok = old


def t_http_url():
    assert m._http_url("127.0.0.1", 8088, "/panel") == "http://127.0.0.1:8088/panel"
    assert m._http_url("100.64.10.20", 8000, "/tablet") == "http://100.64.10.20:8000/tablet"


def t_src_base_modes():
    assert m._src_base(False, "", os.path.join("repo", "src")) == os.path.join("repo", "src")
    assert m._src_base(True, os.path.join("tmp", "_MEI1"), "x") == \
        os.path.join("tmp", "_MEI1", "src")


def t_untranslocate_app_translocation():
    # macOS App Translocation only affects a frozen .app launched from Finder, so
    # both guards must short-circuit BEFORE the (macOS-only) resolver is consulted.
    seen = []
    def resolver(p):
        seen.append(p); return "/Users/x/racecast/racecast-ui.app/Contents/MacOS/racecast-ui"
    tl = "/private/var/folders/pk/T/AppTranslocation/UUID/d/racecast-ui.app/Contents/MacOS/racecast-ui"
    assert m._untranslocate(tl, frozen=False, platform="darwin", resolver=resolver) == tl
    assert m._untranslocate(tl, frozen=True, platform="linux", resolver=resolver) == tl
    assert seen == []
    # frozen + macOS: map the translocated path back to its real on-disk location.
    assert m._untranslocate(tl, frozen=True, platform="darwin", resolver=resolver) == \
        "/Users/x/racecast/racecast-ui.app/Contents/MacOS/racecast-ui"
    # best-effort: a resolver that fails (None / raises) falls back to the input.
    assert m._untranslocate(tl, frozen=True, platform="darwin",
                            resolver=lambda p: None) == tl
    def boom(p):
        raise OSError("Security framework unavailable")
    assert m._untranslocate(tl, frozen=True, platform="darwin", resolver=boom) == tl


def t_runtime_base_modes():
    assert m._runtime_base(False, "python3", os.path.join("repo", "src")) == \
        os.path.join("repo", "runtime")
    assert m._runtime_base(False, "python3", "pkg") == os.path.join("pkg", "runtime")
    assert m._runtime_base(True, os.path.join("apps", "racecast"), "ignored") == \
        os.path.join("apps", "runtime")


def t_force_utf8_io_reconfigures_and_is_safe():
    calls = []
    class Stream:
        def reconfigure(self, **kw):
            calls.append(kw)
    class NoReconfigure:                      # py<3.7 / an exotic stream
        pass
    class Raises:
        def reconfigure(self, **kw):
            raise OSError("console detached")
    # None models a --windowed app whose PyInstaller build has no stdout. It must
    # never raise; non-reconfigurable or raising streams are skipped, not fatal.
    m._force_utf8_io([Stream(), NoReconfigure(), Raises(), None, Stream()])
    assert calls == [{"encoding": "utf-8", "errors": "replace"}] * 2


def t_parse_env_text():
    text = "# comment\nRACECAST_SHEET_ID=abc\nOTHER_TIMER_URL='http://x'\n\nnot a pair\n"
    assert m.parse_env_text(text) == {"RACECAST_SHEET_ID": "abc", "OTHER_TIMER_URL": "http://x"}


def t_ensure_env_file_creates_once():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env.example"), "w", encoding="utf-8") as fh:
            fh.write("RACECAST_SHEET_ID=\n")
        # not frozen -> no-op
        assert m.ensure_env_file(d, frozen=False) is False
        assert not os.path.exists(os.path.join(d, ".env"))
        # frozen + template + no .env -> created from the template
        assert m.ensure_env_file(d, frozen=True) is True
        with open(os.path.join(d, ".env"), encoding="utf-8") as fh:
            assert fh.read() == "RACECAST_SHEET_ID=\n"
        # existing .env is never overwritten
        with open(os.path.join(d, ".env"), "w", encoding="utf-8") as fh:
            fh.write("RACECAST_SHEET_ID=real\n")
        assert m.ensure_env_file(d, frozen=True) is False
        with open(os.path.join(d, ".env"), encoding="utf-8") as fh:
            assert fh.read() == "RACECAST_SHEET_ID=real\n"


def t_cleanup_old_binary():
    with tempfile.TemporaryDirectory() as d:
        old = os.path.join(d, "racecast-old.exe")
        with open(old, "wb") as fh:
            fh.write(b"x")
        # only frozen windows cleans up
        assert m.cleanup_old_binary(d, frozen=False, platform="win32") is False
        assert m.cleanup_old_binary(d, frozen=True, platform="darwin") is False
        assert os.path.exists(old)
        assert m.cleanup_old_binary(d, frozen=True, platform="win32") is True
        assert not os.path.exists(old)
        # absent file -> quiet False
        assert m.cleanup_old_binary(d, frozen=True, platform="win32") is False


def t_cleanup_old_binary_also_removes_ui():
    # install_ui renames a locked, running racecast-ui.exe aside to
    # racecast-ui-old.exe during a self-update; cleanup must sweep that too, not
    # only the main binary's racecast-old.exe.
    with tempfile.TemporaryDirectory() as d:
        ui_old = os.path.join(d, "racecast-ui-old.exe")
        with open(ui_old, "wb") as fh:
            fh.write(b"x")
        assert m.cleanup_old_binary(d, frozen=True, platform="win32") is True
        assert not os.path.exists(ui_old)


def t_ensure_example_profile_seeds_once():
    with tempfile.TemporaryDirectory() as d:
        bundled = os.path.join(d, "bundled-example")
        os.makedirs(bundled)
        with open(os.path.join(bundled, "profile.env"), "w", encoding="utf-8") as fh:
            fh.write("NAME=Example League\nSHEET_ID=\n")
        home = os.path.join(d, "home")
        os.makedirs(home)
        # not frozen -> no-op
        assert m.ensure_example_profile(home, frozen=False, bundled=bundled) is False
        assert not os.path.exists(os.path.join(home, "profiles", "example"))
        # frozen + bundled template + no profiles/example -> seeded next to the binary
        assert m.ensure_example_profile(home, frozen=True, bundled=bundled) is True
        seeded = os.path.join(home, "profiles", "example", "profile.env")
        assert os.path.isfile(seeded)
        # existing profiles/example is never clobbered
        with open(seeded, "w", encoding="utf-8") as fh:
            fh.write("NAME=Edited\n")
        assert m.ensure_example_profile(home, frozen=True, bundled=bundled) is False
        with open(seeded, encoding="utf-8") as fh:
            assert fh.read() == "NAME=Edited\n"


def t_ensure_example_profile_without_bundle():
    with tempfile.TemporaryDirectory() as d:
        home = os.path.join(d, "home")
        os.makedirs(home)
        missing = os.path.join(d, "nope")
        assert m.ensure_example_profile(home, frozen=True, bundled=missing) is False
        assert not os.path.exists(os.path.join(home, "profiles", "example"))


def t_ensure_env_file_without_template():
    with tempfile.TemporaryDirectory() as d:
        assert m.ensure_env_file(d, frozen=True) is False
        assert not os.path.exists(os.path.join(d, ".env"))


def t_ensure_env_file_copy_failure():
    def boom(src, dst):
        raise OSError("boom")
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env.example"), "w", encoding="utf-8") as fh:
            fh.write("RACECAST_SHEET_ID=\n")
        orig = m.shutil.copyfile
        m.shutil.copyfile = boom
        try:
            assert m.ensure_env_file(d, frozen=True) is False
        finally:
            m.shutil.copyfile = orig
        assert not os.path.exists(os.path.join(d, ".env"))


def t_pick_ca_bundle():
    ex = lambda paths: (lambda p: p in paths)
    # build's own cafile exists -> trust it, no override
    assert m.pick_ca_bundle("/build/cert.pem", None, ("/etc/a",), exists=ex({"/build/cert.pem"})) is None
    # build's capath exists -> trust it
    assert m.pick_ca_bundle(None, "/build/certs", ("/etc/a",), exists=ex({"/build/certs"})) is None
    # neither exists -> first existing candidate
    assert m.pick_ca_bundle("/build/cert.pem", "/build/certs", ("/etc/a", "/etc/b"),
                            exists=ex({"/etc/b"})) == "/etc/b"
    # nothing exists anywhere -> None (leave things alone)
    assert m.pick_ca_bundle(None, None, ("/etc/a",), exists=ex(set())) is None


def t_augment_path():
    ex = lambda paths: (lambda p: p in paths)
    sep = os.pathsep
    # a missing-from-PATH tool dir that exists gets prepended (Homebrew wins)
    assert m.augment_path("/usr/bin", ("/opt/homebrew/bin", "/usr/local/bin"),
                          exists=ex({"/opt/homebrew/bin"})) == "/opt/homebrew/bin" + sep + "/usr/bin"
    # already on PATH -> nothing to add (no duplicate)
    assert m.augment_path("/opt/homebrew/bin" + sep + "/usr/bin",
                          ("/opt/homebrew/bin",), exists=ex({"/opt/homebrew/bin"})) is None
    # candidate doesn't exist on disk -> left alone
    assert m.augment_path("/usr/bin", ("/opt/homebrew/bin",), exists=ex(set())) is None
    # several existing+missing dirs keep candidate order, ahead of the old PATH
    assert m.augment_path("/usr/bin", ("/opt/homebrew/bin", "/usr/local/bin"),
                          exists=ex({"/opt/homebrew/bin", "/usr/local/bin"})) \
        == sep.join(("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"))
    # empty PATH -> just the existing candidates
    assert m.augment_path("", ("/opt/homebrew/bin", "/usr/local/bin"),
                          exists=ex({"/opt/homebrew/bin"})) == "/opt/homebrew/bin"


def t_ensure_tool_path_adds_managed_bin():
    """install-tools drops direct-download tools (deno on Linux, the Ookla
    speedtest CLI on mac/Linux) into runtime/bin, never on the user's shell PATH.
    _ensure_tool_path() must prepend it so preflight and the spawned relay resolve
    them."""
    td = tempfile.mkdtemp()
    binr = os.path.join(td, "runtime", "bin")
    os.makedirs(binr)
    orig_rt, orig_path = m._runtime_base_dir, os.environ.get("PATH", "")
    m._runtime_base_dir = lambda: os.path.join(td, "runtime")
    try:
        os.environ["PATH"] = os.path.join("/usr", "bin")
        m._ensure_tool_path()
        parts = os.environ["PATH"].split(os.pathsep)
        assert parts[0] == binr            # prepended ahead of the old PATH
    finally:
        m._runtime_base_dir = orig_rt
        os.environ["PATH"] = orig_path


def t_ensure_tool_path_appends_winget_dirs_on_windows():
    """Windows: a portable winget package whose WinGet\\Links alias an upgrade dropped
    is still found in its package dir; that dir is APPENDED (never shadows PATH)."""
    td = tempfile.mkdtemp()
    ytd = os.path.join(td, "Microsoft", "WinGet", "Packages",
                       "yt-dlp.yt-dlp_Microsoft.Winget.Source_8wekyb3d8bbwe")
    os.makedirs(ytd)
    open(os.path.join(ytd, "yt-dlp.exe"), "wb").close()
    saved = (m._runtime_base_dir, m.sys.platform, m.shutil.which,
             os.environ.get("PATH", ""), os.environ.get("LOCALAPPDATA"))
    m._runtime_base_dir = lambda: os.path.join(td, "runtime")   # no runtime/bin
    m.sys.platform = "win32"
    m.shutil.which = lambda name, *a, **k: None if name == "yt-dlp" else "x"
    try:
        os.environ["PATH"] = os.path.join(td, "sys")
        os.environ["LOCALAPPDATA"] = td
        m._ensure_tool_path()
        assert os.environ["PATH"].split(os.pathsep) == [os.path.join(td, "sys"), ytd]
    finally:
        (m._runtime_base_dir, m.sys.platform, m.shutil.which, path, lad) = saved
        os.environ["PATH"] = path
        if lad is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = lad


def t_ensure_tool_path_noop_when_bin_absent():
    td = tempfile.mkdtemp()                # runtime/bin does NOT exist here
    orig_rt, orig_path = m._runtime_base_dir, os.environ.get("PATH", "")
    orig_winget = m._append_winget_tool_dirs
    m._runtime_base_dir = lambda: os.path.join(td, "runtime")
    m._append_winget_tool_dirs = lambda: None   # this machine's winget dirs stay out
    try:
        os.environ["PATH"] = os.path.join("/usr", "bin")
        m._ensure_tool_path()
        assert os.environ["PATH"] == os.path.join("/usr", "bin")   # unchanged
    finally:
        m._runtime_base_dir = orig_rt
        m._append_winget_tool_dirs = orig_winget
        os.environ["PATH"] = orig_path


def t_script_invocation_repo():
    kind, argv, _ = m._script_invocation("scripts/preflight.py", ["--quick"], False)
    assert kind == "subprocess"
    assert argv[0] == sys.executable
    assert argv[1].endswith(os.path.join("scripts", "preflight.py"))
    assert argv[-1] == "--quick"


def t_script_invocation_frozen():
    kind, path, args = m._script_invocation("relay/racecast-feeds.py", ["--no-pov"], True,
                                            base=os.path.join("MEI", "src"))
    assert kind == "inprocess"
    assert path == os.path.join("MEI", "src", "relay", "racecast-feeds.py")
    assert args == ["--no-pov"]


def t_relay_daemon_argv():
    repo = m._relay_daemon_argv(["--no-pov"], False)
    assert repo[0] == sys.executable and repo[1].endswith("racecast-feeds.py")
    assert "--runtime-dir" in repo and repo[-1] == "--no-pov"
    assert m._relay_daemon_argv(["--no-pov"], True) == \
        [sys.executable, "relay", "run", "--no-pov"]


def t_oneshot_extra():
    # setup's default import name follows RACECAST_KIND, which another test in this
    # process (or a solo profile active on the machine) may have left set; these
    # expectations are for the endurance default.
    saved = os.environ.pop("RACECAST_KIND", None)
    try:
        _oneshot_extra_cases()
    finally:
        if saved is not None:
            os.environ["RACECAST_KIND"] = saved


def _oneshot_extra_cases():
    # Signature: (command, rest, runtime_dir, base_dir). --out is always injected,
    # profile-scoped, not only when frozen.
    R = os.path.join("x", "runtime", "demo")   # profile runtime
    B = os.path.join("x", "runtime")           # base runtime
    assert m._oneshot_extra("preflight", [], R, B) == ["--runtime-dir", B]
    assert m._oneshot_extra("graphics", [], R, B) == \
        ["--out", os.path.join(R, "graphics")]
    assert m._oneshot_extra("media", [], R, B) == ["--out", os.path.join(R, "media")]
    # setup INJECTS media/graphics dirs into the collection, always profile-scoped.
    assert m._oneshot_extra("setup", [], R, B) == \
        ["--out", os.path.join(R, "GT_Racing_Endurance.import.json"),
         "--media", os.path.join(R, "media"),
         "--graphics", os.path.join(R, "graphics")]
    assert m._oneshot_extra("setup", ["--media", "m"], R, B) == \
        ["--out", os.path.join(R, "GT_Racing_Endurance.import.json"),
         "--graphics", os.path.join(R, "graphics")]
    assert m._oneshot_extra(
        "setup", ["--out", "z", "--media", "m", "--graphics", "g"], R, B) == []
    assert m._oneshot_extra("graphics", ["--out", "z"], R, B) == []

    # --overlay-css is injected for `setup` only when the passed path exists.
    with tempfile.TemporaryDirectory() as d:
        css = os.path.join(d, "hud.css")
        assert m._oneshot_extra("setup", [], R, B, overlay_css=css) == \
            ["--out", os.path.join(R, "GT_Racing_Endurance.import.json"),
             "--media", os.path.join(R, "media"),
             "--graphics", os.path.join(R, "graphics")]            # file absent -> skipped
        with open(css, "w") as fh:
            fh.write("#pov { left: 1516px; }")
        assert m._oneshot_extra("setup", [], R, B, overlay_css=css) == \
            ["--out", os.path.join(R, "GT_Racing_Endurance.import.json"),
             "--media", os.path.join(R, "media"),
             "--graphics", os.path.join(R, "graphics"),
             "--overlay-css", css]                                 # file present -> added
        # explicit --overlay-css in rest wins: the auto one is not appended.
        assert m._oneshot_extra("setup", ["--overlay-css", "x"], R, B,
                                overlay_css=css).count("--overlay-css") == 0

    # --profile-graphics is injected for `setup` only when the committed dir exists.
    with tempfile.TemporaryDirectory() as d:
        pg = os.path.join(d, "graphics")
        assert m._oneshot_extra("setup", [], R, B, profile_graphics=pg).count(
            "--profile-graphics") == 0                                 # dir absent -> skipped
        os.makedirs(pg)
        assert m._oneshot_extra("setup", [], R, B, profile_graphics=pg)[-2:] == \
            ["--profile-graphics", pg]                                 # dir present -> added
        # not injected for non-setup commands, and an explicit one in rest wins.
        assert m._oneshot_extra("graphics", [], R, B, profile_graphics=pg).count(
            "--profile-graphics") == 0
        assert m._oneshot_extra("setup", ["--profile-graphics", "x"], R, B,
                                profile_graphics=pg).count("--profile-graphics") == 0


def t_sync_pov_transform_calls_setter_with_merged_box():
    # All three mapped slots ("pov" -> Stint/"Feed POV", "webcam" -> Program/"Solo
    # Webcam", "tyres-capture" -> Program/"Solo Tyres/Fuel Capture") must be synced
    # from one call, so capture every set_transform call.
    calls = []

    def fake_set(scene, source, transform):
        calls.append({"scene": scene, "source": source, "transform": transform})
        return True, ""

    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "hud.css"), "w") as fh:
            # override only #pov's left/top; width/height fall back to the
            # hud.html base. #webcam and #tyres-capture get no override -> base
            # box only.
            fh.write("#pov { left: 1516px; top: 600px; }")
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            m._sync_pov_transform(set_transform=fake_set, solo=False,
                                  set_enabled=lambda *a: (True, ""))
        finally:
            m._active_overlay_dir = orig

    by_source = {c["source"]: c for c in calls}
    assert set(by_source) == {"Feed POV", "Solo Webcam", "Solo Tyres/Fuel Capture"}

    pov = by_source["Feed POV"]
    assert pov["scene"] == "Stint"
    tf = pov["transform"]
    assert tf["positionX"] == 1516 and tf["positionY"] == 600   # from the override
    assert tf["boundsWidth"] == 384 and tf["boundsHeight"] == 216  # from the base
    assert tf["boundsType"] == "OBS_BOUNDS_SCALE_INNER" and tf["alignment"] == 5

    webcam = by_source["Solo Webcam"]
    assert webcam["scene"] == "Program"
    wtf = webcam["transform"]
    # no override for #webcam -> the hud.html base box (16:9 default).
    assert wtf["positionX"] == 14 and wtf["positionY"] == 695
    assert wtf["boundsWidth"] == 336 and wtf["boundsHeight"] == 189

    tyres = by_source["Solo Tyres/Fuel Capture"]
    assert tyres["scene"] == "Program"
    ttf = tyres["transform"]
    # no override for #tyres-capture -> the hud.html base box.
    assert ttf["positionX"] == 7 and ttf["positionY"] == 926
    assert ttf["boundsWidth"] == 245 and ttf["boundsHeight"] == 84


def t_sync_pov_transform_only_hides_items_live():
    # #766: the live sync (relay start, event start, obs refresh, backup restore)
    # only hides what the profile CSS hides. It never shows an item, because the
    # director's WEBCAM toggle may have hidden it on air; showing is the setup bake's
    # job. Feed POV is left to the director's live toggle.
    enabled = []
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "hud.css"), "w") as fh:
            fh.write("#webcam { display: none; }\n#pov { display: none; }")
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            m._sync_pov_transform(set_transform=lambda *a: (True, ""), solo=True,
                                  set_enabled=lambda scene, source, on:
                                  (enabled.append((scene, source, on)), (True, ""))[1])
        finally:
            m._active_overlay_dir = orig
    assert enabled == [("Program", "Solo Webcam", False)], enabled


def t_sync_pov_transform_reads_a_hud_css_that_is_not_utf8():
    # A stray byte in an imported hud.css must not crash relay start after the
    # relay spawned; the slot rules still apply.
    enabled = []
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "hud.css"), "wb") as fh:
            fh.write(b"/* caf\xe9 */\n#webcam { display: none; }")
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            m._sync_pov_transform(set_transform=lambda *a: (True, ""), solo=True,
                                  set_enabled=lambda scene, source, on:
                                  (enabled.append((source, on)), (True, ""))[1])
        finally:
            m._active_overlay_dir = orig
    assert enabled == [("Solo Webcam", False)], enabled


def t_sync_pov_transform_targets_program_in_solo():
    calls = []
    with tempfile.TemporaryDirectory() as d:
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            m._sync_pov_transform(set_transform=lambda scene, source, tf:
                                  (calls.append((scene, source)), (True, ""))[1], solo=True,
                                  set_enabled=lambda *a: (True, ""))
        finally:
            m._active_overlay_dir = orig
    assert ("Program", "Feed POV") in calls, \
        f"the solo collections hold Feed POV in Program, not Stint: {calls}"


def _sync_output(result):
    buf = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            with contextlib.redirect_stdout(buf):
                m._sync_pov_transform(set_transform=lambda scene, source, tf: result(source),
                                      solo=False,
                                      set_enabled=lambda scene, source, on: result(source))
        finally:
            m._active_overlay_dir = orig
    return buf.getvalue()


def t_sync_pov_transform_reports_a_rejected_transform():
    rejected = ("SetSceneItemTransform failed: {'code': 401, 'comment': 'The field "
                "value of `boundsType` must be a string.'}")
    out = _sync_output(lambda source: (False, rejected))
    assert "obs: webcam box sync failed" in out and "401" in out, \
        f"a transform OBS rejected must be reported, got {out!r}"


def t_sync_pov_transform_reports_a_refused_show_or_hide():
    buf = io.StringIO()
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "hud.css"), "w") as fh:
            fh.write("#webcam { display: none; }")
        orig = m._active_overlay_dir
        m._active_overlay_dir = lambda: d
        try:
            with contextlib.redirect_stdout(buf):
                m._sync_pov_transform(set_transform=lambda *a: (True, ""), solo=True,
                                      set_enabled=lambda *a: (False, "connection refused"))
        finally:
            m._active_overlay_dir = orig
    out = buf.getvalue()
    assert "could not hide 'Solo Webcam'" in out and "connection refused" in out, out


def t_sync_pov_transform_is_silent_for_a_slot_the_collection_lacks():
    missing = ("GetSceneItemId failed: {'code': 600, 'comment': 'No scene exists by "
               "that name or UUID.', 'result': False}")
    out = _sync_output(lambda source: (False, missing))
    assert out == "", f"a slot the collection does not have must stay silent, got {out!r}"


def _in_frozen_layout(fn, bundled=True):
    """Run fn() with the paths of the built binary: data below _MEIPASS/src, HERE without any."""
    import shutil
    saved = (m.IS_FROZEN, m.HERE, getattr(sys, "_MEIPASS", None))
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "src"))
        if bundled:
            shutil.copytree(os.path.join(m.HERE, "obs"), os.path.join(d, "src", "obs"))
        m.IS_FROZEN, m.HERE, sys._MEIPASS = True, d, d
        try:
            return fn()
        finally:
            m.IS_FROZEN, m.HERE = saved[:2]
            if saved[2] is None:
                del sys._MEIPASS
            else:
                sys._MEIPASS = saved[2]


def t_sync_pov_transform_works_in_the_built_binary():
    out = _in_frozen_layout(lambda: _sync_output(lambda source: (True, "")))
    assert "tyres-capture box synced" in out, f"the binary must sync the boxes too, got {out!r}"


def t_sync_pov_transform_reports_a_missing_hud_page():
    out = _in_frozen_layout(lambda: _sync_output(lambda source: (True, "")), bundled=False)
    assert "box sync skipped" in out, f"a sync that cannot run must say so, got {out!r}"


def t_overlay_pages_are_found_in_the_zip_package():
    """tools/build.py puts the pages next to racecast.py and only the templates in obs/."""
    import shutil
    here = m.HERE
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "obs"))
        for page in ("hud", "intermission"):
            shutil.copy2(os.path.join(here, "obs", page + ".html"), d)
        raw = m._overlay_raw_html("intermission")
        m.HERE = d
        try:
            out = _sync_output(lambda source: (True, ""))
            packaged = m._overlay_raw_html("intermission")
        finally:
            m.HERE = here
    assert "tyres-capture box synced" in out, f"the package must sync the boxes too, got {out!r}"
    assert raw and packaged == raw, "the overlay builder reads the packaged page"


def t_obs_expected_graphics_are_known_in_the_built_binary():
    expected = m._obs_expected_graphics()
    assert "Race Info.png" in expected, expected
    assert _in_frozen_layout(m._obs_expected_graphics) == expected


def t_run_module_exit_codes():
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "fake-tool.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("import sys\n"
                     "def main():\n"
                     "    if sys.argv[1:] == ['--fail']:\n"
                     "        return 3\n"
                     "    if sys.argv[1:] == ['--exit-str']:\n"
                     "        sys.exit('boom guide')\n"
                     "    return None\n")
        before = list(sys.argv)
        assert m._run_module(script, ["--fail"]) == 3
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            assert m._run_module(script, ["--exit-str"]) == 1
        assert "boom guide" in err.getvalue()  # sys.exit(str) must reach stderr
        assert m._run_module(script, []) == 0
        assert sys.argv == before


def t_run_module_missing_main():
    with tempfile.TemporaryDirectory() as td:
        script = os.path.join(td, "no-main.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write("X = 1\n")
        assert m._run_module(script, []) == 1


def t_streams_run_feed_hidden():
    assert m.route(["streams", "run-feed", "UC1", "53001"])["verb"] == "run-feed"
    try:
        m.route(["streams", "bogus"])
    except ValueError as e:
        assert "run-feed" not in str(e)  # hidden verb is not advertised
    else:
        raise AssertionError("expected ValueError")


def t_install_tools_oneshot():
    assert m.route(["install-tools"]) == \
        {"kind": "oneshot", "command": "install-tools", "rest": []}


def t_version_route_and_dev_default():
    assert m.route(["--version"]) == {"kind": "version"}
    assert m.route(["-V"]) == {"kind": "version"}
    assert m.version() == "dev"  # repo checkout has no bundled VERSION file


def t_export_route():
    r = m.route(["export", "companion", "--out", "x"])
    assert r == {"kind": "export", "target": "companion", "rest": ["--out", "x"]}
    _raises(lambda: m.route(["export"]))
    _raises(lambda: m.route(["export", "obs"]))


def t_export_companion_writes_file():
    with tempfile.TemporaryDirectory() as td:
        dst = os.path.join(td, "buttons.companionconfig")
        m.export_companion(["--out", dst])
        assert os.path.getsize(dst) > 0


def t_export_companion_default_into_runtime():
    # No --out -> runtime/ (same home as the localized OBS collection), and the
    # dir is created on demand, NOT in the caller's cwd.
    with tempfile.TemporaryDirectory() as td:
        old = m._runtime_dir
        m._runtime_dir = lambda: os.path.join(td, "runtime")
        try:
            m.export_companion([])
            out = os.path.join(td, "runtime", "racecast-buttons.companionconfig")
            assert os.path.getsize(out) > 0
        finally:
            m._runtime_dir = old


def t_install_apps_oneshot():
    assert m.route(["install-apps"]) == \
        {"kind": "oneshot", "command": "install-apps", "rest": []}


def t_update_routes_as_oneshot():
    a = m.route(["update", "--check"])
    assert a == {"kind": "oneshot", "command": "update", "rest": ["--check"]}, a


def t_update_oneshot_extra_injects_nothing():
    assert m._oneshot_extra("update", [], "/rt/demo", "/rt") == [], \
        "update needs no runtime-dir/--out injection; --current is added in oneshot()"


def t_event_routes():
    assert m.route(["event", "status"]) == \
        {"kind": "service", "command": "event", "verb": "status", "rest": []}
    assert m.route(["event", "start"])["verb"] == "start"
    assert m.route(["event", "stop"])["verb"] == "stop"
    assert m.route(["event", "status", "--no-color"])["rest"] == ["--no-color"]
    _raises(lambda: m.route(["event"]))
    _raises(lambda: m.route(["event", "restart"]))   # no restart/logs for event
    _raises(lambda: m.route(["event", "logs"]))


def t_event_dispatch_wired():
    for verb in ("status", "start", "stop"):
        assert ("event", verb) in m.DISPATCH


def t_every_dispatched_verb_is_reachable_from_the_command_line():
    for cmd, verb in m.DISPATCH:
        r = m.route([cmd, verb])
        assert (r.get("command"), r.get("verb")) == (cmd, verb), f"racecast {cmd} {verb} routes to {r}"


def t_stint_args_extraction():
    # event_start forwards only the --stint flag to the relay launch
    assert m._stint_args([]) == []
    assert m._stint_args(["--no-color"]) == []
    assert m._stint_args(["--stint", "4"]) == ["--stint", "4"]
    assert m._stint_args(["--no-color", "--stint=7"]) == ["--stint", "7"]
    assert m._stint_args(["--stint"]) == []          # missing value: let relay default


def t_stint_args_rejects_garbage():
    # fail fast BEFORE a daemon is spawned (its error would only hit the log)
    for bad in (["--stint", "abc"], ["--stint=0"], ["--stint", "-3"]):
        try:
            m._stint_args(bad)
            raise AssertionError(f"accepted {bad}")
        except SystemExit:
            pass


def t_title_args_extraction():
    # event_start forwards --title (free text) to the relay as --event-title (#207)
    assert m._title_args([]) == []
    assert m._title_args(["--qualifying"]) == []
    assert m._title_args(["--title", "Round 4"]) == ["--event-title", "Round 4"]
    assert m._title_args(["--title=Round 5 — Spa"]) == ["--event-title", "Round 5 — Spa"]
    assert m._title_args(["--stint", "3", "--title", "GTEC R4"]) == \
        ["--event-title", "GTEC R4"]
    assert m._title_args(["--title="]) == ["--event-title", ""]   # explicit clear
    assert m._title_args(["--title", "--qualifying"]) == [], \
        "bare --title followed by another flag is NOT consumed as the value"


def t_takeover_event_title_extracts():
    # A's on-air title is adopted at takeover; missing/bad -> None (leave local alone)
    assert m._takeover_event_title({"event_title": "Round 4"}) == "Round 4"
    assert m._takeover_event_title({"event_title": ""}) == ""        # clear to match A
    assert m._takeover_event_title({"live": {}}) is None             # older relay (no field)
    assert m._takeover_event_title(None) is None                     # A unreachable
    assert m._takeover_event_title({"event_title": 5}) is None       # bad type ignored


def _restart_calls(rest, running, status, continues=False, recorded=None, recorded_mode=None):
    """The calls relay_restart makes, with the relay and the event record stubbed."""
    names = ("_relay_already_running_for_active_profile", "_relay_status_probe", "relay_stop",
             "relay_start", "_unstopped_event_continues", "_read_positive", "_read_on_air")
    saved = {n: getattr(m, n) for n in names}
    calls = []
    m._relay_already_running_for_active_profile = lambda: running
    m._relay_status_probe = lambda: calls.append("status") or status
    m.relay_stop = lambda rest: calls.append("stop")
    m.relay_start = lambda rest: calls.append(("start", list(rest)))
    m._unstopped_event_continues = lambda: continues
    m._read_positive = lambda _path, key: recorded if key == "stint" else None
    on_air = m._on_air_record_path()
    m._read_on_air = lambda path: {"mode": recorded_mode} if recorded_mode and path == on_air else {}
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.relay_restart(list(rest))
    finally:
        for n, fn in saved.items():
            setattr(m, n, fn)
    return calls, out.getvalue()


def t_relay_restart_comes_back_on_the_stint_that_was_on_air():
    race = {"live": {"feed": "B", "stint": 2, "mode": "race"}}
    calls, out = _restart_calls([], True, race)
    assert calls == ["status", "stop", ("start", ["--stint", "2"])], \
        f"the stint is read before the stop and handed to the start: {calls}"
    assert "stint 2" in out, f"the restart says where it resumes: {out!r}"
    assert _restart_calls(["--stint", "5"], True, race)[0][-1] == ("start", ["--stint", "5"]), \
        "an explicit --stint wins"
    for status in ({"live": {"feed": None, "stint": None, "mode": "solo"}}, {}):
        assert _restart_calls([], True, status)[0][-1] == ("start", []), \
            f"only a race stint is resumed: {status}"


def t_relay_restart_comes_back_in_qualifying_mode():
    quali = {"live": {"feed": "A", "stint": 3, "mode": "qualifying"}}
    race = {"live": {"feed": "B", "stint": 2, "mode": "race"}}
    calls, out = _restart_calls([], True, quali)
    assert calls[-1] == ("start", ["--qualifying"]), \
        f"a relay in qualifying mode restarts in it, without a race stint: {calls}"
    assert "qualifying" in out, f"the restart says so: {out!r}"
    assert _restart_calls(["--qualifying"], True, quali)[0][-1] == ("start", ["--qualifying"]), \
        "an explicit --qualifying is not doubled"
    assert _restart_calls(["--no-qualifying"], True, quali)[0][-1] == ("start", ["--no-qualifying"]), \
        "an explicit --no-qualifying wins over the running mode"
    assert _restart_calls(["--qualifying"], True, race)[0][-1] == ("start", ["--qualifying"]), \
        "an explicit --qualifying on a race relay takes no race stint along"
    calls, out = _restart_calls(["--stint", "5"], True, quali)
    assert calls[-1] == ("start", ["--stint", "5"]), \
        f"an explicit --stint means a race stint, so qualifying is not resumed: {calls}"
    assert "race mode" in out and "--qualifying" in out, f"the restart says how to keep qualifying: {out!r}"
    assert _restart_calls(["--stint", "5", "--qualifying"], True, quali)[0][-1] == \
        ("start", ["--stint", "5", "--qualifying"]), "an explicit --qualifying still wins"
    assert _restart_calls([], False, None, continues=True, recorded=4, recorded_mode="qualifying")[0][-1] == \
        ("start", ["--qualifying"]), "a relay that does not answer takes the mode from the on-air record"
    assert _restart_calls([], False, None, continues=False, recorded=4, recorded_mode="qualifying")[0][-1] == \
        ("start", []), "without an unstopped event an old record is not resumed"
    assert _restart_calls([], False, None, continues=True, recorded=4, recorded_mode="race")[0][-1] == \
        ("start", ["--stint", "4"])


def t_a_solo_relay_restart_comes_back_in_qualifying_mode():
    solo = {"solo": True, "mode": "solo", "live": {"feed": None, "stint": None, "mode": "solo"},
            "qualifying": {"active": True}}
    assert _restart_calls([], True, solo)[0][-1] == ("start", ["--qualifying"]), \
        "a solo relay in qualifying mode restarts in it"
    solo["qualifying"]["active"] = False
    assert _restart_calls([], True, solo)[0][-1] == ("start", []), "a solo relay in race mode takes no flag"


def t_relay_restart_with_an_empty_schedule_takes_the_stint_from_the_record():
    empty = {"schedule_len": 0, "live": {"feed": "A", "stint": 1, "mode": "race"}}
    assert _restart_calls([], True, empty, continues=True, recorded=4)[0][-1] == ("start", ["--stint", "4"]), \
        "a relay whose schedule is empty reports stint 1 whatever is on air: the event record knows better"
    assert _restart_calls([], True, empty, continues=False, recorded=4)[0][-1] == ("start", []), \
        "without an unstopped event neither source is used"
    loaded = dict(empty, schedule_len=6)
    assert _restart_calls([], True, loaded, continues=True, recorded=4)[0][-1] == ("start", ["--stint", "1"]), \
        "a loaded schedule keeps the stint the relay reports"
    quali = {"schedule_len": 0, "live": {"feed": "A", "stint": 1, "mode": "qualifying"}}
    assert _restart_calls([], True, quali, continues=True, recorded=4)[0][-1] == ("start", ["--qualifying"]), \
        "the mode still comes from the running relay"


def t_relay_restart_of_a_silent_relay_uses_the_event_record():
    for running, status in ((False, None), (True, None)):
        assert _restart_calls([], running, status, continues=True, recorded=4)[0][-1] == \
            ("start", ["--stint", "4"]), "a relay that does not answer resumes the unstopped event's record"
    assert _restart_calls([], False, None, continues=False, recorded=4)[0][-1] == ("start", []), \
        "without an unstopped event an old record is not resumed"
    assert _restart_calls([], False, None, continues=True, recorded=None)[0][-1] == ("start", [])


def t_relay_start_warns_when_running_and_stint_ignored():
    # already-running + --stint: must tell the operator the flag was ignored.
    # Patch every signal so relay_start_plan returns "running": pid on the port,
    # alive PID, HTTP ok, and profile match.
    old_read = m.sv.read_pid
    old_alive = m.sv.pid_alive
    old_pids_on_port = m.pt.pids_on_port
    old_http_ok = m._relay_http_ok
    old_running = m._running_relay_profile
    old_active = m._active_profile_name
    m.sv.read_pid = lambda path: 4242
    m.sv.pid_alive = lambda pid: True
    m.pt.pids_on_port = lambda port: [4242]
    m._relay_http_ok = lambda: True
    m._running_relay_profile = lambda: "testing"
    m._active_profile_name = lambda: "testing"
    old_starting = m._relay_starting
    m._relay_starting = lambda: False
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start(["--stint", "5"])
        out = buf.getvalue()
        assert "already running" in out
        assert "--stint ignored" in out and "/set/stint/5" in out
    finally:
        m.sv.read_pid = old_read
        m.sv.pid_alive = old_alive
        m.pt.pids_on_port = old_pids_on_port
        m._relay_http_ok = old_http_ok
        m._running_relay_profile = old_running
        m._active_profile_name = old_active
        m._relay_starting = old_starting


def _relay_spawn_stubs(http_ok_seq, starting=False):
    """Patch relay_start's whole effectful surface for a plain (port-free) start so
    only the spawn/verify/retry orchestration is exercised. http_ok_seq: the booleans
    _relay_http_ok returns on successive VERIFY calls. Returns (restore_fn, calls) where
    calls['spawn'] counts start_detached invocations. wait_for is reduced to a single
    probe() so a down verify doesn't burn the real 15 s window."""
    seq = iter(http_ok_seq)
    calls = {"spawn": 0, "waits": []}
    saves = [
        ("pt", "pids_on_port", lambda port: []),                 # port free -> plain start
        ("sv", "read_pid", lambda path: 4242 if calls["spawn"] else None),   # the spawn writes it
        ("sv", "pid_alive", bool),
        ("sv", "stop_pid", lambda *args, **kwargs: True),
        ("sv", "start_detached", lambda *a, **k: (
            calls.__setitem__("spawn", calls["spawn"] + 1), 4242)[1]),
        (None, "_relay_http_ok", lambda: next(seq)),
        (None, "_relay_starting", lambda: starting),
        (None, "_running_relay_profile", lambda: ""),
        (None, "_active_profile_name", lambda: "testing"),
        (None, "_ensure_active_console_secret", lambda: None),
        (None, "_resolve_producer_name", lambda: "P"),
        (None, "_write_relay_profile_stamp", lambda *a: None),
        (None, "_append_tailscale_snapshot", lambda: None),
        (None, "_refresh_obs_pages", lambda *a, **k: None),
        (None, "_record_relay_start", lambda pid: None),
        (None, "wait_for", lambda probe, wait, **k: calls["waits"].append(wait) or probe()),
    ]
    originals = []
    for obj_name, attr, val in saves:
        obj = getattr(m, obj_name) if obj_name else m
        originals.append((obj, attr, getattr(obj, attr)))
        setattr(obj, attr, val)
    def restore():
        for obj, attr, old in originals:
            setattr(obj, attr, old)
    return restore, calls


def t_qualifying_mode_mismatch_note():
    # event start --qualifying but the relay came up in race mode -> warn (missing
    # Qualifying tab; the Parts control would push the wrong stream key).
    note = m.qualifying_mode_mismatch_note(True, "race")
    assert note is not None and "RACE mode" in note
    # Consistent / not requested / relay unreachable -> no warning.
    assert m.qualifying_mode_mismatch_note(True, "qualifying") is None
    assert m.qualifying_mode_mismatch_note(False, "race") is None
    assert m.qualifying_mode_mismatch_note(True, None) is None


def t_relay_start_retries_when_first_spawn_not_up():
    # The event-start race: the freshly spawned relay aborts on a still-clearing port,
    # so start_detached returns a PID for a child that died. relay_start must NOT claim
    # success on the first (failed) verify. It respawns once, and the port has
    # cleared by then.
    restore, calls = _relay_spawn_stubs([False, True])   # down, then up on retry
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 2, f"expected one retry, got {calls['spawn']} spawns"
        assert "relay started" in out
        assert "retrying" in out
    finally:
        restore()


def t_relay_start_waits_for_a_relay_that_answers_starting():
    # A slow first Sheet read: the relay bound its port and answers "starting".
    restore, calls = _relay_spawn_stubs([False, True], starting=True)
    stops = []
    m.sv.stop_pid = lambda *a, **k: stops.append(a) or True
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 1 and stops == [], \
            f"a starting relay is neither stopped nor respawned: spawns={calls['spawn']} stops={stops}"
        assert calls["waits"] == [m.RELAY_START_VERIFY_S, m.RELAY_BOOT_WAIT_S], \
            f"the verify window, then the boot wait: {calls['waits']}"
        assert "still reading the Google Sheet" in out and "relay started" in out, out
    finally:
        restore()


def t_relay_start_reports_a_starting_relay_that_exits():
    restore, calls = _relay_spawn_stubs([False, False], starting=True)
    alive = iter([True, False])
    m.sv.pid_alive = lambda pid: next(alive, False)
    boot_log = m._relay_boot_log_since
    m._relay_boot_log_since = lambda offset: "ERROR: no schedule available. Sheet error: x\n"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 1, f"a relay that bound its port and died is not respawned: {calls}"
        assert "no schedule available" in out and "relay started" not in out, out
    finally:
        m._relay_boot_log_since = boot_log
        restore()


def t_relay_start_gives_up_on_a_relay_starting_past_the_boot_wait():
    restore, calls = _relay_spawn_stubs([False, False], starting=True)
    stops = []
    m.sv.stop_pid = lambda pid, **k: stops.append(pid) or True
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 1 and stops == [4242], \
            f"a relay still starting after the boot wait is stopped once, not respawned: {calls} {stops}"
        assert "still starting" in out and "ERROR" in out and "relay started" not in out, out
    finally:
        restore()


def t_relay_start_never_respawns_a_relay_that_was_starting():
    # Stopped during its boot with an empty boot log: no reason, still no respawn.
    restore, calls = _relay_spawn_stubs([False, False, False], starting=True)
    seen = []
    m._relay_starting = lambda: seen.append(True) or True
    m.sv.pid_alive = lambda pid: bool(pid) and not seen   # dies right after its boot reply
    boot_log = m._relay_boot_log_since
    m._relay_boot_log_since = lambda offset: ""
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.relay_start([])
        assert calls["spawn"] == 1, f"a relay that bound its port is never respawned: {calls}"
        assert "relay started" not in out.getvalue(), out.getvalue()
    finally:
        m._relay_boot_log_since = boot_log
        restore()


def t_relay_start_leaves_a_relay_whose_pid_file_moved_on():
    # `relay stop` (or another start) took the PID file while this one was starting.
    restore, calls = _relay_spawn_stubs([False, False], starting=True)
    stops, removed = [], []
    m.sv.stop_pid = lambda pid, **k: stops.append(pid) or True
    m.sv.read_pid = lambda path: None
    real_remove = m.os.remove
    m.os.remove = removed.append
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.relay_start([])
        assert calls["spawn"] == 1 and stops == [] and removed == [], \
            f"no respawn, no stop, no PID file removal for a relay someone else took over: {calls} {stops} {removed}"
        assert "racecast relay" in out.getvalue(), out.getvalue()
    finally:
        m.os.remove = real_remove
        restore()


def t_a_second_start_names_relay_stop_when_the_boot_wait_runs_out():
    restore = _stub_relay_signals([100], 100, False, "testing", "testing")
    m._relay_starting = lambda: True
    saved = (m.wait_for, m.sv.start_detached)
    waits = []
    m.wait_for = lambda probe, wait, **k: waits.append(wait) or probe()
    m.sv.start_detached = lambda *a, **k: (_ for _ in ()).throw(AssertionError("spawned"))
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.relay_start([])
        assert waits == [m.RELAY_BOOT_WAIT_S], waits
        assert "racecast relay stop" in out.getvalue(), out.getvalue()
    finally:
        m.wait_for, m.sv.start_detached = saved
        restore()


def t_relay_start_with_stint_restarts_a_starting_relay():
    restore = _stub_relay_signals([100], 100, False, "testing", "testing")
    m._relay_starting = lambda: True
    saved = (m.pt.kill_pid, m._spawn_relay_verified, m._wait_relay_boot)
    killed, spawned = [], []
    m.pt.kill_pid = killed.append
    m._spawn_relay_verified = lambda argv: spawned.append(argv) or None
    m._wait_relay_boot = lambda pid: (_ for _ in ()).throw(AssertionError("waited"))
    stubs = [(n, getattr(m, n)) for n in ("_ensure_active_console_secret", "_resolve_producer_name",
                                          "_write_relay_profile_stamp", "_clear_relay_profile_stamp")]
    for n, _f in stubs:
        setattr(m, n, lambda *a: "P")
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = m.relay_start(["--stint", "5"])
        assert code == 1, f"a relay that did not come up is exit code 1, got {code!r}"
        assert killed == [100] and len(spawned) == 1 and "--stint" in spawned[0], \
            f"--stint on a starting relay restarts it at that stint: {killed} {spawned}"
        assert "5" in out.getvalue(), out.getvalue()
    finally:
        m.pt.kill_pid, m._spawn_relay_verified, m._wait_relay_boot = saved
        for n, f in stubs:
            setattr(m, n, f)
        restore()


def t_restart_resume_ignores_a_non_dict_status():
    calls, _out = _restart_calls([], True, "starting")
    assert calls[-1] == ("start", []), f"a status that is not a dict resumes nothing: {calls}"


def t_relay_starting_reads_only_the_boot_reply():
    import email.message
    def reply(code, body):
        def get(url, **k):
            raise m.http_util.HTTPError(url, code, "x", email.message.Message(), io.BytesIO(body))
        return get
    old = m.http_util.get_bytes
    try:
        for code, body, want in ((503, b'{"starting": true, "schedule": "loading"}', True),
                                 (503, b'{"error": "busy"}', False), (503, b"<html>", False),
                                 (500, b'{"starting": true}', False)):
            m.http_util.get_bytes = reply(code, body)
            assert m._relay_starting() is want, f"{code} {body!r} -> {want}"
            assert m._relay_status_probe() is None, f"the status probe answers only a ready relay: {code}"
        def refused(url, **k):
            raise OSError("refused")
        m.http_util.get_bytes = refused
        assert m._relay_starting() is False
    finally:
        m.http_util.get_bytes = old


def t_relay_status_data_names_a_starting_relay():
    d = m.relay_status_data(read_pid=lambda p: 4242, alive=lambda pid: True,
                            probe=lambda: None, mode=lambda: "live", starting=lambda: True)
    assert d["http_ok"] is False and d["starting"] is True, d
    assert "starting" in m._relay_extra_text(d, None), m._relay_extra_text(d, None)


def t_relay_start_plan_waits_for_its_own_starting_relay():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[200], pidfile_pid=100, pidfile_alive=True,
        running_profile="testing", active_profile="testing", http_ok=False, starting=True)
    assert (action, kill) == ("starting", []), "a second start never kills a relay that is still starting"
    action, kill, _ = m.relay_start_plan(
        port_pids=[100], feed_pids=[], pidfile_pid=None, pidfile_alive=False,
        running_profile="", active_profile="testing", http_ok=False, starting=True)
    assert action == "heal" and kill == [100], "a foreign starting holder still heals"


def t_relay_start_joins_a_relay_that_is_starting():
    restore = _stub_relay_signals([100], 100, False, "testing", "testing")
    m._relay_starting = lambda: True
    answers = iter([False, True])
    m._relay_http_ok = lambda: next(answers)
    saved = (m.wait_for, m.sv.start_detached, m.pt.kill_pid, m.relay_status)
    spawned, killed = [], []
    m.relay_status = lambda rest: None
    m.wait_for = lambda probe, wait, **k: probe() or probe()
    m.sv.start_detached = lambda *a, **k: spawned.append(a) or 1
    m.pt.kill_pid = killed.append
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert spawned == [] and killed == [], f"no second relay and no kill: {spawned} {killed}"
        assert "starting" in out and "already running" in out, out
    finally:
        m.wait_for, m.sv.start_detached, m.pt.kill_pid, m.relay_status = saved
        restore()


def _owner(pid=100, launcher=None, slug="testing", mode="live"):
    return m.relay_process.Owner(pid, launcher, os.path.join(m._runtime_base_dir(), slug), mode, 1000)


@contextlib.contextmanager
def _relay_files_in(d, owner):
    """The relay's PID file and stamps live in `d`; `owner` is what the port holder recorded."""
    names = {"_relay_pid_path": "relay.pid", "_relay_profile_path": "relay.profile",
             "_relay_mode_path": "relay.mode", "_relay_start_path": "relay.started"}
    saved = [(n, getattr(m, n)) for n in (*names, "_relay_owner", "relay_status")]
    for n, f in names.items():
        setattr(m, n, lambda f=f: os.path.join(d, f))
    m._relay_owner = lambda: owner
    m.relay_status = lambda rest: None
    try:
        yield
    finally:
        for n, f in saved:
            setattr(m, n, f)


def t_relay_start_tracks_a_running_relay_without_a_pid_file():
    restore = _stub_relay_signals([100], None, True, "", "testing")
    m._running_relay_profile, m._running_relay_run_mode = _ORIG_RUN_PROFILE, _ORIG_RUN_MODE
    saved = (m.sv.start_detached, m.pt.kill_pid)
    acted = []
    m.sv.start_detached = lambda *a, **k: acted.append("spawn") or 1
    m.pt.kill_pid = acted.append
    try:
        with tempfile.TemporaryDirectory() as d, _relay_files_in(d, _owner()):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                m.relay_start([])
            assert acted == [], f"a healthy relay is neither killed nor doubled: {acted}"
            with open(os.path.join(d, "relay.pid")) as fh:
                assert fh.read() == "100"
            assert os.path.getmtime(fh.name) == 1000, "the uptime counts from the relay's own start"
            with open(os.path.join(d, "relay.profile")) as fh:
                assert fh.read() == "testing"
            assert "Tracking it again" in out.getvalue(), out.getvalue()
    finally:
        m.sv.start_detached, m.pt.kill_pid = saved
        restore()


def t_an_untracked_relay_of_another_profile_still_heals():
    restore = _stub_relay_signals([100], None, True, "testing", "testing")
    m._running_relay_profile, m._running_relay_run_mode = _ORIG_RUN_PROFILE, _ORIG_RUN_MODE
    saved = m._relay_owner
    m._relay_owner = lambda: _owner(slug="other")
    try:
        action, kill, reason = m.relay_start_plan(**m._relay_start_signals())
        assert (action, kill) == ("heal", [100]) and "other" in reason, (action, kill, reason)
    finally:
        m._relay_owner = saved
        restore()


def t_the_frozen_launcher_in_the_pid_file_is_the_relay_on_the_port():
    # The onefile binary's launcher is spawned and tracked, its child binds the port.
    restore = _stub_relay_signals([200], 100, True, "testing", "testing")
    saved = m._relay_owner
    m._relay_owner = lambda: _owner(pid=200, launcher=100)
    try:
        plan = m.relay_start_plan(**m._relay_start_signals())
        assert plan == ("running", [], ""), f"a second start must not kill the healthy relay: {plan}"
    finally:
        m._relay_owner = saved
        restore()


def t_relay_status_names_an_untracked_relay():
    saved = (m.sv.read_pid, m.sv.pid_alive, m._relay_owner)
    m.sv.read_pid, m.sv.pid_alive = (lambda path: None), bool
    m._relay_owner = _owner
    try:
        d = m.relay_status_data(probe=lambda: {}, mode=lambda: "live")
        assert d["alive"] and d["pid"] == 100 and d["untracked"] is True, d
        assert "not in relay.pid" in m._relay_extra_text(d, None)
        m.sv.read_pid = lambda path: 100
        d = m.relay_status_data(probe=lambda: {}, mode=lambda: "live")
        assert d["untracked"] is False, d
    finally:
        m.sv.read_pid, m.sv.pid_alive, m._relay_owner = saved


def t_a_start_that_loses_the_port_leaves_the_winner_tracked():
    restore, calls = _relay_spawn_stubs([True, True])
    stops = []
    m.sv.stop_pid = lambda pid, **k: stops.append(pid) or True
    try:
        with tempfile.TemporaryDirectory() as d, _relay_files_in(d, None):
            m.sv.start_detached = lambda *a, **k: (
                calls.__setitem__("spawn", calls["spawn"] + 1),
                setattr(m, "_relay_owner", lambda: _owner(pid=777)), 4242)[-1]
            with contextlib.redirect_stdout(io.StringIO()) as out:
                m.relay_start([])
            with open(os.path.join(d, "relay.pid")) as fh:
                assert fh.read() == "777", "the PID file names the relay that holds the port"
        assert calls["spawn"] == 1 and stops == [4242], (calls, stops)
        assert "relay started" not in out.getvalue() and "777" in out.getvalue(), out.getvalue()
    finally:
        restore()


@contextlib.contextmanager
def _another_start_runs():
    lock = m.relay_process.StartLock(m._relay_process_dir())
    got = lock.acquire()
    assert got
    try:
        yield lock
    finally:
        lock.release()


def _exit_text(fn):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            fn()
    except SystemExit as exc:
        return str(exc.code)
    return ""


def t_a_restart_and_a_forced_freeport_leave_a_running_start_alone():
    saved = (m.relay_stop, m.pt.kill_pid, m.pt.pids_on_port)
    acted = []
    m.relay_stop = lambda rest: acted.append("stop")
    m.pt.kill_pid, m.pt.pids_on_port = acted.append, lambda port: [100]
    try:
        with _another_start_runs():
            text = _exit_text(lambda: m.relay_restart([]))
            assert "Nothing was restarted" in text, text
            text = _exit_text(lambda: m.freeport_cmd(["--force", "8088", "53001"]))
            assert "relay stop" in text, text
            assert acted == [], acted
            code = _exit_text(lambda: m.freeport_cmd(["--force", "9999"]))
            assert acted == [100] and code == "0", "a port the relay never uses is freed as before"
    finally:
        m.relay_stop, m.pt.kill_pid, m.pt.pids_on_port = saved


def _second_start(rest, plan="running", http_ok=True, relay_dies=lambda: None, wait=20):
    """relay_start(rest) while another start holds the lock; it lets go after 0.4 s or, for a
    stopped relay, as soon as that happened. Returns (starts, stopped PIDs, exit text, output)."""
    saved = {n: getattr(m, n) for n in ("_relay_start", "RELAY_LOCK_WAIT_S", "relay_start_plan",
                                        "_relay_start_signals", "_relay_http_ok", "_relay_pid",
                                        "_relay_is_target")}
    svs = (m.sv.pid_alive, m.sv.stop_pid)
    started, stopped = [], []
    m._relay_start = started.append
    m.RELAY_LOCK_WAIT_S = wait
    m._relay_start_signals, m.relay_start_plan = dict, lambda **k: (plan, [], "")
    m._relay_http_ok, m._relay_pid = (lambda: http_ok), lambda: 4242
    m._relay_is_target = m.sv.pid_alive = lambda pid: True
    out = io.StringIO()
    try:
        with _another_start_runs() as lock:
            m.sv.stop_pid = lambda pid, *a, **k: stopped.append(pid) or lock.release() or True
            timer = threading.Timer(0.4, lock.release)
            if wait and http_ok:
                timer.start()
            text = ""
            try:
                with contextlib.redirect_stdout(out):
                    m.relay_start(rest)
            except SystemExit as exc:
                text = str(exc.code)
            timer.cancel()
    finally:
        for n, f in saved.items():
            setattr(m, n, f)
        m.sv.pid_alive, m.sv.stop_pid = svs
    return started, stopped, text, out.getvalue()


def t_a_second_start_waits_for_the_first():
    started, stopped, text, out = _second_start(["--no-pov"])
    assert started == [["--no-pov"]] and not stopped and "Waiting" in out, (started, stopped, out)
    started, _stopped, text, _out = _second_start([], wait=0)
    assert started == [] and "still running" in text, (started, text)


def t_a_start_that_waited_for_a_stopped_one_starts_nothing():
    started, _stopped, text, _out = _second_start([], plan="start")
    assert started == [] and "stopped or failed" in text, \
        f"`relay stop` must not be undone by a start that queued behind: {started} {text}"


def t_a_takeover_stops_the_start_in_progress_and_comes_up_at_its_stint():
    started, stopped, _text, out = _second_start(["--stint", "5"], plan="start", http_ok=False)
    assert stopped == [4242] and started == [["--stint", "5"]], (started, stopped)
    assert "stint 5" in out, out
    started, stopped, _text, _out = _second_start(["--stint", "5"], http_ok=True)
    assert stopped == [] and len(started) == 1, "a relay that already answers is never stopped here"


def t_a_stop_right_after_the_spawn_ends_the_start():
    # Stopped before its boot reply: no reason in the log, and still no respawn.
    restore, calls = _relay_spawn_stubs([False, False])
    m.sv.read_pid = lambda path: None
    m.sv.pid_alive = lambda pid: False
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            m.relay_start([])
        assert calls["spawn"] == 1, f"a stopped relay must not come back: {calls}"
        assert "stopped or replaced" in out.getvalue(), out.getvalue()
    finally:
        restore()


def t_the_relays_own_record_beats_its_stamps():
    saved = m._relay_owner
    m._relay_owner = lambda: _owner(slug="clr", mode="simulation")
    try:
        assert _ORIG_RUN_PROFILE() == "clr"
        assert _ORIG_RUN_MODE() == "simulation"
    finally:
        m._relay_owner = saved


def t_event_start_asks_and_starts_under_one_lock():
    seen = []
    saved = (m._event_start_relay_locked,)
    m._event_start_relay_locked = lambda rest, new: seen.append(m._relay_lock_held.on)
    try:
        m._event_start_relay([], True)
        assert seen == [True] and not m._relay_lock_held.on, seen
    finally:
        m._event_start_relay_locked, = saved


def t_the_relay_start_marker_creates_its_directory():
    with tempfile.TemporaryDirectory() as td:
        saved = (m._runtime_base_dir, m.simulation.process_started)
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        m.simulation.process_started = lambda pid: "marker"
        try:
            m._record_relay_start(4242)
            with open(os.path.join(td, "runtime", "relay.started"), encoding="utf-8") as fh:
                assert fh.read() == "marker", "the start marker lands in a runtime dir that did not exist yet"
        finally:
            m._runtime_base_dir, m.simulation.process_started = saved


def t_relay_start_refreshes_the_obs_pages():
    restore, _calls = _relay_spawn_stubs([True])
    refreshes = []
    m._refresh_obs_pages = lambda *a, **k: refreshes.append(k)
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_start([])
        assert refreshes == [{"wait": 0}], f"a relay start must refresh OBS once, got {refreshes}"
    finally:
        restore()


def t_relay_start_reports_failure_when_relay_never_comes_up():
    # If the relay never binds the control port, relay_start must report an HONEST
    # failure, never "relay started" for a dead child, which would make event-start
    # look green while the relay is down.
    restore, calls = _relay_spawn_stubs([False, False])   # down on both attempts
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 2
        assert "ERROR" in out
        assert "relay started" not in out
    finally:
        restore()


def t_relay_boot_failure_line():
    # The relay's sys.exit("ERROR: ...") lands in the boot log; that is the reason.
    assert m.relay_boot_failure_line(
        "noise\nERROR: 'yt-dlp' not found on PATH (brew install yt-dlp).\n") \
        == "ERROR: 'yt-dlp' not found on PATH (brew install yt-dlp)."
    # An uncaught crash: the traceback's final exception line.
    tb = ("Traceback (most recent call last):\n  File \"x.py\", line 1, in <module>\n"
          "ValueError: bad schedule\n")
    assert m.relay_boot_failure_line(tb) == "ValueError: bad schedule"
    # Handled "--- Logging error ---" noise is not a startup failure.
    noise = ("--- Logging error ---\nTraceback (most recent call last):\n"
             "PermissionError: [WinError 32] locked\nCall stack:\n"
             "Message: 'relay starting'\nArguments: ('',)\n")
    assert m.relay_boot_failure_line(noise) is None
    assert m.relay_boot_failure_line("") is None


def t_relay_boot_log_since_survives_a_rotation():
    # start_detached may rotate the boot log after relay_start measured the offset:
    # the fresh file is then shorter than the offset, so read it from the top.
    td = tempfile.mkdtemp()
    path = os.path.join(td, "relay.boot.log")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("=== start x ===\nERROR: 'yt-dlp' not found on PATH\n")
    old = m._relay_boot_log_path
    m._relay_boot_log_path = lambda: path
    try:
        assert "not found" in m._relay_boot_log_since(10_000)
        assert m._relay_boot_log_since(os.path.getsize(path)) == ""
    finally:
        m._relay_boot_log_path = old


def t_relay_start_names_the_boot_error_and_skips_a_pointless_retry():
    # A relay that exits on a config/tool error (not a still-clearing port) must
    # surface that reason, not "the port may still be clearing", and not respawn.
    restore, calls = _relay_spawn_stubs([False, False])
    old_tail = m._relay_boot_log_since
    m._relay_boot_log_since = lambda offset: "ERROR: 'yt-dlp' not found on PATH (x).\n"
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m.relay_start([])
        out = buf.getvalue()
        assert calls["spawn"] == 1, f"no retry for a tool error, got {calls['spawn']}"
        assert "'yt-dlp' not found on PATH" in out
        assert "may still be clearing" not in out
        assert "relay started" not in out
    finally:
        m._relay_boot_log_since = old_tail
        restore()


def t_relay_start_still_retries_a_port_error():
    restore, calls = _relay_spawn_stubs([False, True])
    old_tail = m._relay_boot_log_since
    m._relay_boot_log_since = lambda offset: "ERROR: control port 8088 already in use\n"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_start([])
        assert calls["spawn"] == 2
    finally:
        m._relay_boot_log_since = old_tail
        restore()


def t_relay_start_waits_out_the_window_before_a_retry():
    # The verify wait ends early once the child is gone, but a child that died on a
    # still-clearing port needs the rest of the window before the respawn, or the
    # retry hits the same port. Waits: verify, pause, verify.
    restore, calls = _relay_spawn_stubs([False, True])
    waits = []
    m.wait_for = lambda probe, wait, **k: (waits.append(wait), probe())[1]
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_start([])
        assert calls["spawn"] == 2
        assert len(waits) == 3, waits
        assert 0 < waits[1] <= m.RELAY_START_VERIFY_S, waits
    finally:
        restore()


def t_relay_start_port_match_is_a_whole_word():
    # "import"/"export"/"report" contain "port" but are no port error: no retry.
    restore, calls = _relay_spawn_stubs([False, False])
    old_tail = m._relay_boot_log_since
    m._relay_boot_log_since = lambda offset: "ERROR: cannot import the schedule module\n"
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_start([])
        assert calls["spawn"] == 1, calls
    finally:
        m._relay_boot_log_since = old_tail
        restore()


def t_relay_stop_releases_obs_feeds_after_kill():
    # AFTER the kill: a source rebuild against a live relay would reconnect.
    # Against the dead relay it just drops the half-dead connection, freeing
    # the feed ports (otherwise FIN_WAIT_1 -> preflight "port in use").
    calls = []
    old = (m.sv.read_pid, m.sv.pid_alive, m.sv.stop_pid, m._release_obs_feeds, m._relay_identity)
    m._relay_identity = lambda pid: "relay"
    m.sv.read_pid = lambda path: 4242
    m.sv.pid_alive = lambda pid: True
    m.sv.stop_pid = lambda pid, path, is_target=None: (
        calls.append(("stop_pid", is_target)), True)[1]
    m._release_obs_feeds = lambda: calls.append("obs")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_stop([])
        assert calls == [("stop_pid", m._relay_is_target), "obs"], \
            "the relay stop must verify process identity before killing (#102)"
    finally:
        m.sv.read_pid, m.sv.pid_alive, m.sv.stop_pid, m._release_obs_feeds, m._relay_identity = old


def t_relay_stop_skips_obs_release_when_kill_failed():
    # Relay may still be alive -> a rebuild would reconnect. Don't release.
    calls = []
    old = (m.sv.read_pid, m.sv.pid_alive, m.sv.stop_pid, m._release_obs_feeds, m._relay_identity)
    m._relay_identity = lambda pid: "relay"
    m.sv.read_pid = lambda path: 4242
    m.sv.pid_alive = lambda pid: True
    m.sv.stop_pid = lambda pid, path, is_target=None: (calls.append("stop_pid"), False)[1]
    m._release_obs_feeds = lambda: calls.append("obs")
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.relay_stop([])
        assert calls == ["stop_pid"]
    finally:
        m.sv.read_pid, m.sv.pid_alive, m.sv.stop_pid, m._release_obs_feeds, m._relay_identity = old


def t_relay_stop_skips_obs_when_relay_not_running():
    calls = []
    old = (m.sv.read_pid, m.sv.pid_alive, m._release_obs_feeds, m._relay_pid_path)
    with tempfile.TemporaryDirectory() as tmp:
        m._relay_pid_path = lambda: os.path.join(tmp, "relay.pid")
        m.sv.read_pid = lambda path: None
        m.sv.pid_alive = lambda pid: False
        m._release_obs_feeds = lambda: calls.append("obs")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.relay_stop([])
            assert calls == []                  # nothing ran -> nothing to release
        finally:
            m.sv.read_pid, m.sv.pid_alive, m._release_obs_feeds, m._relay_pid_path = old


def t_streams_stop_releases_obs_feeds_when_feeds_exist():
    calls = []
    old = (m._release_obs_feeds, m._run_script, m._streams_static_dir)
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "feed_53001.pid"), "w") as fh:
            fh.write("1")
        m._streams_static_dir = lambda: tmp
        m._release_obs_feeds = lambda: calls.append("obs")
        m._run_script = lambda rel, args: (calls.append("run_script"), 0)[1]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.streams_stop([])
            assert calls == ["run_script", "obs"]   # release AFTER the feeds die
        finally:
            m._release_obs_feeds, m._run_script, m._streams_static_dir = old


def t_streams_stop_skips_obs_without_feed_pids():
    calls = []
    old = (m._release_obs_feeds, m._run_script, m._streams_static_dir)
    with tempfile.TemporaryDirectory() as tmp:
        m._streams_static_dir = lambda: tmp
        m._release_obs_feeds = lambda: calls.append("obs")
        m._run_script = lambda rel, args: (calls.append("run_script"), 0)[1]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.streams_stop([])
            assert calls == ["run_script"]
        finally:
            m._release_obs_feeds, m._run_script, m._streams_static_dir = old


def t_init_routes_with_rest():
    assert m.route(["init"]) == {"kind": "init", "rest": []}
    assert m.route(["init", "--force", "--browser", "chrome"])["rest"] == \
        ["--force", "--browser", "chrome"]


def t_env_base_per_mode():
    # mirrors _runtime_base: frozen -> next to the binary; repo -> repo root;
    # package -> the package dir itself
    assert m._env_base(True, "/opt/racecast/racecast", "/tmp/_MEIxx/src") == "/opt/racecast"
    assert m._env_base(False, "", "/repo/src") == "/repo"
    assert m._env_base(False, "", "/pkg") == "/pkg"


def t_relay_serves_pages_true_when_every_page_answers():
    fetched = []
    served = m.relay_serves_pages(fetch=lambda p: fetched.append(p) or b"x")
    assert served is True
    assert tuple(fetched) == m.OBS_PAGE_PATHS, "every OBS page must be probed, in order"


def t_relay_serves_pages_false_when_any_fetch_fails():
    for broken in ("/hud", "/hud/override.css", "/intermission/override.css"):
        def fetch(path, broken=broken):
            if path == broken:
                raise OSError("connection refused")
            return b"x"
        failed = []
        assert m.relay_serves_pages(fetch=fetch, failed=failed) is False and failed == [broken], \
            f"the failing path is reported: {failed}"
        assert m.relay_serves_pages(fetch=fetch) is False, f"{broken} down must report False"


def t_refresh_obs_pages_reloads_even_when_pages_are_unchanged():
    # A source that loaded while the relay was down keeps CEF's error page; identical
    # page bytes must not skip the reload (#681).
    reloads = []
    fake_ws = type(sys)("obs_ws")
    fake_ws.refresh_browser_inputs = lambda needle, skip_paths=(): (reloads.append(needle) or ["HUD Overlay"], "")
    fake_ws.set_feed_close_when_inactive = lambda names, on: ""
    saved = (m._relay_http_ok, m.relay_serves_pages, m._sync_pov_transform,
             sys.modules.get("obs_ws"))
    m._relay_http_ok = lambda: True
    m.relay_serves_pages = lambda **_kw: True
    m._sync_pov_transform = lambda: None
    sys.modules["obs_ws"] = fake_ws
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m._refresh_obs_pages()
            m._refresh_obs_pages()
    finally:
        m._relay_http_ok, m.relay_serves_pages, m._sync_pov_transform = saved[:3]
        if saved[3] is None:
            sys.modules.pop("obs_ws", None)
        else:
            sys.modules["obs_ws"] = saved[3]
    assert len(reloads) == 2, f"both starts must reload OBS, got {len(reloads)}"


def t_relay_serves_pages_true_without_a_page_an_older_relay_lacks():
    def fetch(path):
        if path == "/live-timing":
            raise OSError("HTTP Error 404")
        return b"x"
    failed = []
    assert m.relay_serves_pages(fetch=fetch, failed=failed) is True and failed == ["/live-timing"], failed


def t_refresh_obs_pages_refreshes_what_the_relay_serves_and_names_the_rest():
    pressed = []
    fake_ws = type(sys)("obs_ws")
    fake_ws.refresh_browser_inputs = lambda needle, skip_paths=(): (pressed.append(tuple(skip_paths))
                                                                     or ["HUD Overlay"], "")
    fake_ws.set_feed_close_when_inactive = lambda names, on: ""
    saved = (m._relay_http_ok, m._fetch_relay_page, m._sync_pov_transform, m._sync_scene_layouts,
             sys.modules.get("obs_ws"))

    def fetch(path):
        if path == "/live-timing":
            raise OSError("HTTP Error 404")
        return b"x"
    m._relay_http_ok, m._fetch_relay_page = (lambda: True), fetch
    m._sync_pov_transform = lambda: None
    m._sync_scene_layouts = lambda page="intermission", **kw: {}
    sys.modules["obs_ws"] = fake_ws
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            m._refresh_obs_pages()
    finally:
        m._relay_http_ok, m._fetch_relay_page, m._sync_pov_transform, m._sync_scene_layouts = saved[:4]
        if saved[4] is None:
            sys.modules.pop("obs_ws", None)
        else:
            sys.modules["obs_ws"] = saved[4]
    assert pressed == [("/live-timing",)], f"the other pages refresh, the missing one is left out: {pressed}"
    assert "/live-timing" in out.getvalue() and "refreshed browser sources HUD Overlay" in out.getvalue(), \
        out.getvalue()


def t_refresh_obs_pages_reports_scene_layout_sync_warnings():
    # The automatic scene-layout sync must not fail silently: its warnings are
    # printed like the POV box sync's, in ASCII for the cp1252 producer console.
    fake_ws = type(sys)("obs_ws")
    fake_ws.refresh_browser_inputs = lambda needle, skip_paths=(): (["HUD Overlay"], "")
    fake_ws.set_feed_close_when_inactive = lambda names, on: ""

    def sync(page="intermission", **kw):
        return {"ok": False, "page": page, "applied": [],
                "warnings": [f"{page} item unavailable; update the OBS collection"]}
    saved = (m._relay_http_ok, m.relay_serves_pages, m._sync_pov_transform,
             m._sync_scene_layouts, sys.modules.get("obs_ws"))
    m._relay_http_ok = lambda: True
    m.relay_serves_pages = lambda **_kw: True
    m._sync_pov_transform = lambda: None
    m._sync_scene_layouts = sync
    sys.modules["obs_ws"] = fake_ws
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            m._refresh_obs_pages()
    finally:
        (m._relay_http_ok, m.relay_serves_pages, m._sync_pov_transform,
         m._sync_scene_layouts) = saved[:4]
        if saved[4] is None:
            sys.modules.pop("obs_ws", None)
        else:
            sys.modules["obs_ws"] = saved[4]
    text = out.getvalue()
    for page in ("intermission", "splitscreen"):
        line = next((x for x in text.splitlines()
                     if f"{page} item unavailable" in x), None)
        assert line and line.startswith("obs: ") and line.isascii(), text


def t_wait_for_polls_until_deadline():
    ticks = iter([0, 1, 2, 3, 4, 5])
    slept = []
    ok = m.wait_for(lambda: False, 2, clock=lambda: next(ticks),
                    sleep=slept.append)
    assert ok is False
    assert slept                                                 # polled, not busy-spun
    assert m.wait_for(lambda: True, 0, clock=lambda: 0,
                      sleep=lambda s: None) is True               # checks at least once


def t_route_ui():
    assert m.route(["ui"]) == {"kind": "ui", "rest": []}
    assert m.route(["ui", "--no-browser"]) == {"kind": "ui", "rest": ["--no-browser"]}


def t_profile_routing():
    assert m.route(["profile", "list"]) == {"kind": "profile", "rest": ["list"]}
    assert m.route(["profile", "new", "erf", "--from", "example"]) == {
        "kind": "profile", "rest": ["new", "erf", "--from", "example"]}
    # an unknown profile verb is NOT validated at the route seam (parse_profile_args
    # does that); route just hands the rest through:
    assert m.route(["profile", "bogus"]) == {"kind": "profile", "rest": ["bogus"]}


def t_oneshot_extra_paths():
    rd = os.path.join("R", "demo")   # profile runtime
    base = "R"                       # base runtime (cookies/preflight)
    assert m._oneshot_extra("graphics", [], rd, base) == [
        "--out", os.path.join(rd, "graphics")]
    assert m._oneshot_extra("media", [], rd, base) == [
        "--out", os.path.join(rd, "media")]
    assert m._oneshot_extra("setup", [], rd, base) == [
        "--out", os.path.join(rd, "GT_Racing_Endurance.import.json"),
        "--media", os.path.join(rd, "media"),
        "--graphics", os.path.join(rd, "graphics")]
    assert m._oneshot_extra("cookies", [], rd, base) == ["--runtime-dir", base]
    assert m._oneshot_extra("preflight", [], rd, base) == ["--runtime-dir", base]
    assert m._oneshot_extra("graphics", ["--out", "X"], rd, base) == []  # user override respected


def t_oneshot_extra_media_injects_cookies_when_present():
    # `racecast media` must hand get-media the REAL top-level cookie jar so the
    # frozen binary stops 403-ing Intro/Outro (get-media's here-relative fallback
    # resolves into the PyInstaller bundle). Injected only when the jar exists and
    # the user didn't pass their own --cookies.
    with tempfile.TemporaryDirectory() as base:
        rd = os.path.join(base, "demo")
        open(os.path.join(base, "yt-cookies.txt"), "w").close()
        assert m._oneshot_extra("media", [], rd, base) == [
            "--out", os.path.join(rd, "media"),
            "--cookies", os.path.join(base, "yt-cookies.txt")]
        # legacy jar name is honored too
    with tempfile.TemporaryDirectory() as base:
        rd = os.path.join(base, "demo")
        open(os.path.join(base, "cookies.txt"), "w").close()
        assert m._oneshot_extra("media", [], rd, base) == [
            "--out", os.path.join(rd, "media"),
            "--cookies", os.path.join(base, "cookies.txt")]


def t_oneshot_extra_media_no_cookies_when_absent_or_user_supplied():
    # No jar on disk -> no injection (existing behavior preserved).
    assert m._oneshot_extra("media", [], os.path.join("/rt", "demo"), "/rt") == [
        "--out", os.path.join("/rt", "demo", "media")]
    # A user-supplied --cookies wins: nothing auto-injected.
    with tempfile.TemporaryDirectory() as base:
        rd = os.path.join(base, "demo")
        open(os.path.join(base, "yt-cookies.txt"), "w").close()
        assert m._oneshot_extra("media", ["--cookies", "/my/jar"], rd, base) == [
            "--out", os.path.join(rd, "media")]
def t_oneshot_extra_setup_out_is_kind_aware():
    # The `setup` default --out filename depends on the active profile kind. (#304)
    # endurance (explicit or the default when unset) keeps the byte-identical name;
    # solo gets its own template basename. An explicit --out always wins regardless.
    rd = os.path.join("R", "demo")
    base = "R"
    assert m._oneshot_extra("setup", [], rd, base, kind="endurance") == [
        "--out", os.path.join(rd, "GT_Racing_Endurance.import.json"),
        "--media", os.path.join(rd, "media"),
        "--graphics", os.path.join(rd, "graphics")]
    assert m._oneshot_extra("setup", [], rd, base, kind="solo") == [
        "--out", os.path.join(rd, "GT_Racing_Solo.import.json"),
        "--media", os.path.join(rd, "media"),
        "--graphics", os.path.join(rd, "graphics")]
    # no kind passed -> falls back to RACECAST_KIND from the environment (endurance
    # when unset/blank/unknown, matching setup-assets' own default).
    saved = os.environ.pop("RACECAST_KIND", None)
    try:
        assert m._oneshot_extra("setup", [], rd, base) == [
            "--out", os.path.join(rd, "GT_Racing_Endurance.import.json"),
            "--media", os.path.join(rd, "media"),
            "--graphics", os.path.join(rd, "graphics")]
        os.environ["RACECAST_KIND"] = "solo"
        assert m._oneshot_extra("setup", [], rd, base) == [
            "--out", os.path.join(rd, "GT_Racing_Solo.import.json"),
            "--media", os.path.join(rd, "media"),
            "--graphics", os.path.join(rd, "graphics")]
    finally:
        if saved is None:
            os.environ.pop("RACECAST_KIND", None)
        else:
            os.environ["RACECAST_KIND"] = saved
    # explicit --out still wins over the kind-aware default.
    assert m._oneshot_extra("setup", ["--out", "z", "--media", "m", "--graphics", "g"],
                            rd, base, kind="solo") == []


def t_setup_import_name_by_kind():
    # The kind-aware setup import filename is shared logic: both _oneshot_extra and
    # the init wizard's "is setup already done?" probe (_init_import_json) must
    # resolve to the SAME basename for a given kind. (#304)
    assert m._setup_import_name("solo") == "GT_Racing_Solo.import.json"
    assert m._setup_import_name("endurance") == "GT_Racing_Endurance.import.json"
    assert m._setup_import_name("") == "GT_Racing_Endurance.import.json"


def t_init_import_json_is_kind_aware():
    # _init_import_json must follow RACECAST_KIND the same way _oneshot_extra's
    # setup default does, or a solo profile (whose setup writes
    # GT_Racing_Solo.import.json) never reads as done and the wizard re-runs it.
    # (#304)
    saved = os.environ.pop("RACECAST_KIND", None)
    try:
        os.environ["RACECAST_KIND"] = "solo"
        assert m._init_import_json().endswith("GT_Racing_Solo.import.json")
        os.environ["RACECAST_KIND"] = "endurance"
        assert m._init_import_json().endswith("GT_Racing_Endurance.import.json")
        os.environ.pop("RACECAST_KIND", None)
        assert m._init_import_json().endswith("GT_Racing_Endurance.import.json")
    finally:
        if saved is None:
            os.environ.pop("RACECAST_KIND", None)
        else:
            os.environ["RACECAST_KIND"] = saved


def t_brands_oneshot_mapping_and_out():
    assert m.ONESHOT_MAP["brands"] == "relay/get-brands.py"
    assert "brands" in m.ONESHOTS
    extra = m._oneshot_extra("brands", [], os.path.join("/rt", "demo"), "/rt")
    assert extra == ["--out", os.path.join("/rt", "demo", "brands")], extra
    assert m._oneshot_extra("brands", ["--out", "/x"], os.path.join("/rt", "demo"), "/rt") == [], \
        "an explicit --out from the user wins (no injected default)"


def t_profile_env_vars_filters_empty():
    rc = m.pcfg.ResolvedConfig(
        profile="demo", name="Demo", sheet_id="abc",
        sheet_push_url="", intro_url="https://i", outro_url="")
    assert m._profile_env_vars(rc) == {
        "RACECAST_SHEET_ID": "abc", "RACECAST_INTRO_URL": "https://i",
        "RACECAST_PROFILE_NAME": "Demo", "RACECAST_KIND": "endurance"}


def t_profile_env_vars_includes_obs_collection():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo League", sheet_id="abc",
                               obs_collection="Demo Broadcast")
    out = m._profile_env_vars(rc)
    assert out["RACECAST_OBS_COLLECTION"] == "Demo Broadcast"


def t_profile_env_vars_includes_graphics_take():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               graphics_take="direct")
    assert m._profile_env_vars(rc)["RACECAST_GRAPHICS_TAKE"] == "direct"


def t_timing_host_keys_injected():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               timing_host_account_id="acc", timing_host_api_token="tok",
                               timing_host_publish_key="key", timing_host_url="https://h",
                               profile_dir=os.path.join("p", "profiles", "demo"))
    out = m._profile_env_vars(rc)
    assert out["RACECAST_TIMING_HOST_URL"] == "https://h", out
    for secret in ("acc", "tok", "key"):
        assert secret not in out.values(), f"no child process inherits the Cloudflare credentials: {secret}"
    assert out["RACECAST_PROFILE_ENV_FILE"] == os.path.join("p", "profiles", "demo", "profile.env")


def t_profile_env_vars_includes_telemetry_record():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               telemetry_record="1")
    assert m._profile_env_vars(rc)["RACECAST_TELEMETRY_RECORD"] == "1"


def t_race_setups_from_the_cli_the_control_center_and_event_start():
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        out = io.StringIO()
        with patch.object(m, "_runtime_dir", return_value=d), \
                patch.object(m, "_active_profile_name", return_value="solo"), contextlib.redirect_stdout(out):
            m.telemetry_setups_cmd(["list"])
            assert "no race setups yet" in out.getvalue()
            made = m.race_setups_data({"expectedProfile": "solo", "action": "create", "name": "Daily A"})
            assert made["ok"] and made["result"]["name"] == "Daily A", made
            m.race_setups_data({"expectedProfile": "solo", "action": "session", "session": "qualifying"})
            m.race_setups_data({"expectedProfile": "solo", "action": "save", "values": {"duration_min": 10}})
            assert not m.race_setups_data({"expectedProfile": "other", "action": "next"})["ok"]
            m.telemetry_setups_cmd(["use", "daily a", "race"])
            assert "session: race\n" in out.getvalue() and "qualifying, 10 minutes" in out.getvalue(), out.getvalue()
            for bad in ([], ["use"], ["use", "Daily B"], ["use", "Daily A", "warmup"], ["list", "x"]):
                try:
                    m.telemetry_setups_cmd(bad)
                except SystemExit as exc:
                    assert exc.code, bad
                else:
                    raise AssertionError(bad)
            m._reset_race_setup()
            view = m.race_setups_data()["result"]
            assert view["name"] == "Daily A" and view["session"] == "race" and not view["confirmed"], view


def t_reset_telemetry_record_removes_state_file():
    with tempfile.TemporaryDirectory() as d:
        state = os.path.join(d, "telemetry-record.json")
        with open(state, "w", encoding="utf-8") as fh:
            fh.write('{"active": false}')
        real = m._runtime_dir
        m._runtime_dir = lambda: d
        try:
            m._reset_telemetry_record()
            assert not os.path.exists(state), "a new broadcast starts from the profile default"
            m._reset_telemetry_record()            # absent file: no error
        finally:
            m._runtime_dir = real


def t_telemetry_record_wanted_follows_profile_default():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               telemetry_record="1")
    assert m._telemetry_record_wanted(rc) is True
    rc_off = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                                   telemetry_record="")
    assert m._telemetry_record_wanted(rc_off) is False
    assert m._telemetry_record_wanted(None) is False


def t_sync_live_telemetry_record_pushes_the_profile_default_to_the_relay():
    calls = []
    orig_cfg, orig_call = m._active_config, m._relay_record_call
    try:
        m._active_config = lambda: m.pcfg.ResolvedConfig(
            profile="demo", name="Demo", sheet_id="abc", telemetry_record="1")
        m._relay_record_call = calls.append
        m._sync_live_telemetry_record()
        assert calls == ["start"], f"a running relay must get the profile default pushed: {calls}"
        calls.clear()
        m._active_config = lambda: m.pcfg.ResolvedConfig(
            profile="demo", name="Demo", sheet_id="abc", telemetry_record="")
        m._sync_live_telemetry_record()
        assert calls == ["stop"], f"a running relay must get the profile default pushed: {calls}"
    finally:
        m._active_config, m._relay_record_call = orig_cfg, orig_call


def t_sync_live_telemetry_record_never_raises():
    orig = m._active_config
    try:
        def _boom():
            raise RuntimeError("no profile resolves")
        m._active_config = _boom
        m._sync_live_telemetry_record()      # must not raise
    finally:
        m._active_config = orig


def _stub_relay_signals(port_pids, pidfile_pid, http_ok, running, active):
    """Stub every signal relay_start_plan reads; returns a restore callable."""
    saved = (m.pt.pids_on_port, m.sv.read_pid, m.sv.pid_alive, m._relay_http_ok,
             m._running_relay_profile, m._active_profile_name, m._running_relay_run_mode,
             m._relay_starting)
    m._relay_starting = lambda: False
    m._running_relay_run_mode = lambda: "live" if running else ""
    m.pt.pids_on_port = lambda port: list(port_pids) if port == m.RELAY_PORT else []
    m.sv.read_pid = lambda path: pidfile_pid
    m.sv.pid_alive = lambda pid: pid is not None
    m._relay_http_ok = lambda: http_ok
    m._running_relay_profile = lambda: running
    m._active_profile_name = lambda: active

    def restore():
        (m.pt.pids_on_port, m.sv.read_pid, m.sv.pid_alive, m._relay_http_ok,
         m._running_relay_profile, m._active_profile_name, m._running_relay_run_mode,
         m._relay_starting) = saved
    return restore


def _sim_env(**values):
    """Set simulation env vars; returns a restore callable."""
    keys = ("RACECAST_SIMULATION", "RACECAST_SIM_FEED_PORTS", "RACECAST_SIM_RELAY_PORT")
    saved = {k: os.environ.get(k) for k in keys}
    for k in keys:
        os.environ.pop(k, None)
    os.environ.update(values)

    def restore():
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    return restore


def t_a_simulated_relay_start_never_kills_a_feed_port_holder():
    restore = _stub_relay_signals((4242,), 4242, True, "demo", "demo")
    saved = m.pt.pids_on_port
    holders = {53001: [777], 53002: [777], 53003: [777], 41001: [888], 41002: [888], 41003: [889]}
    env = _sim_env()
    try:
        m.pt.pids_on_port = lambda port: [4242] if port == m._relay_port() else holders.get(port, [])
        assert m._relay_start_signals()["feed_pids"] == [777], "a live start heals its own feed ports"
        os.environ.update(RACECAST_SIMULATION="1", RACECAST_SIM_RELAY_PORT="41000",
                          RACECAST_SIM_FEED_PORTS="41001,41002,41003")
        signals = m._relay_start_signals()
        assert signals["feed_pids"] == [], \
            "a simulated start cannot prove who holds a feed port, so it kills none of them"
        action, kill, _ = m.relay_start_plan(**dict(signals, http_ok=False, running_mode="simulation"))
        assert action == "heal" and kill == [4242], f"a hung simulation relay heals itself only: {action} {kill}"
    finally:
        env()
        m.pt.pids_on_port = saved
        restore()


def t_simulated_feed_ports_reach_the_helpers_and_the_relay_reads_them_itself():
    env = _sim_env()
    try:
        assert m._feed_ports() == (53001, 53002, 53003)
        os.environ.update(RACECAST_SIMULATION="1", RACECAST_SIM_FEED_PORTS="41001,41002,41003",
                          RACECAST_SIM_RELAY_PORT="41000")
        assert m._feed_ports() == (41001, 41002, 41003)
        assert "--ports" not in m._relay_runtime_args(), \
            "the relay reads the variable itself, so every way of starting it agrees"
    finally:
        env()


def t_simulated_freeport_defaults_to_the_simulated_feed_ports():
    env = _sim_env(RACECAST_SIMULATION="1", RACECAST_SIM_FEED_PORTS="41001,41002,41003",
                   RACECAST_SIM_RELAY_PORT="41000")
    seen, saved = [], m._simulated_freeport
    m._simulated_freeport = lambda ports: seen.append(list(ports)) or 0
    try:
        try:
            m.freeport_cmd([])
        except SystemExit as exc:
            assert exc.code == 0
        assert seen == [[41001, 41002, 41003]], f"freeport without ports looks at the simulated ones: {seen}"
        assert m.freeport_owner(53002, True, set()) == "relay", "outside simulation the owner check is unchanged"
    finally:
        m._simulated_freeport = saved
        env()


def t_static_streams_refuse_to_start_in_simulation():
    env = _sim_env(RACECAST_SIMULATION="1")
    ran, saved = [], m._run_script
    m._run_script = lambda *a, **k: ran.append(a) or 0
    try:
        try:
            m.streams_start([])
        except SystemExit as exc:
            assert "simulation" in str(exc.code) and "53001" in str(exc.code), exc.code
        else:
            raise AssertionError("streams start binds 53001/53002: it must refuse in simulation")
        assert ran == [], "nothing is started"
    finally:
        m._run_script = saved
        env()


def t_relay_already_running_for_active_profile_requires_both():
    cases = [
        ((4242,), 4242, True, "demo", "demo", True, "our healthy relay on the active profile"),
        ((4242,), 4242, False, "demo", "demo", False, "relay not answering"),
        ((4242,), 4242, True, "other-league", "demo", False, "foreign-profile holder"),
        ((4242,), 4242, True, "", "", False, "an empty stamp is an unknown profile"),
        ((4242,), 999, True, "demo", "demo", False, "stamp matches but the port holder is not ours"),
        ((), None, True, "demo", "demo", False, "nothing holds the control port"),
    ]
    for port_pids, pid, http_ok, running, active, want, why in cases:
        restore = _stub_relay_signals(port_pids, pid, http_ok, running, active)
        try:
            got = m._relay_already_running_for_active_profile()
        finally:
            restore()
        assert got is want, f"{why}: got {got}"


def t_event_start_waits_for_a_booting_relay_and_treats_it_as_running():
    restore = _stub_relay_signals((4242,), 4242, False, "demo", "demo")
    m._relay_starting = lambda: True
    saved = (m._wait_relay_boot, m._relay_already_running_for_active_profile)
    waited = []
    def boot(pid):
        waited.append(pid)
        m._relay_http_ok = lambda: True
        m._relay_starting = lambda: False
        return True
    m._wait_relay_boot = boot
    try:
        with contextlib.redirect_stdout(io.StringIO()) as out:
            assert m._relay_running_after_boot() is True, "a relay that finished starting counts as running"
        assert waited == [4242] and "starting" in out.getvalue(), (waited, out.getvalue())
        m._relay_http_ok, m._relay_starting = (lambda: False), (lambda: False)
        assert m._relay_running_after_boot() is False, "a relay that does not answer is not running"
    finally:
        m._wait_relay_boot, m._relay_already_running_for_active_profile = saved
        restore()


def t_event_start_pushes_live_telemetry_record_only_when_relay_already_running():

    class _Reached(Exception):
        pass

    def _drive(http_ok, running_profile, active_profile):
        ev = m._event_modules()[0]
        calls = []
        saved = (m._event_gate_results, m._tailscale_connect, ev.app_running,
                 m._runtime_dir, m._sync_live_telemetry_record, m.relay_start,
                 m._wait_for_obs_ready, m._driver_invite_path)
        restore = _stub_relay_signals((4242,) if http_ok else (), 4242 if http_ok else None,
                                      http_ok, running_profile, active_profile)
        with tempfile.TemporaryDirectory() as tmp:
            m._driver_invite_path = lambda: os.path.join(tmp, "driver-invite.json")   # no event yet
            m._event_gate_results = lambda e, p: []
            m._tailscale_connect = lambda e: "ok"
            ev.app_running = lambda app, platform=None: True
            m._runtime_dir = lambda: tmp
            m._sync_live_telemetry_record = lambda: calls.append("sync")
            m._wait_for_obs_ready = lambda timeout=0, early=False: False   # no OBS probe

            def _boom(_rest):
                raise _Reached()
            m.relay_start = _boom
            try:
                m.event_start([])
                raise AssertionError("expected to reach relay_start")
            except _Reached:
                return calls
            finally:
                restore()
                (m._event_gate_results, m._tailscale_connect, ev.app_running,
                 m._runtime_dir, m._sync_live_telemetry_record, m.relay_start,
                 m._wait_for_obs_ready, m._driver_invite_path) = saved

    assert _drive(True, "demo", "demo") == ["sync"], "same relay, same profile: push it"
    assert _drive(False, "", "demo") == [], "no relay yet: relay_start seeds state from scratch"
    assert _drive(True, "other-league", "demo") == [], \
        "a foreign-profile relay (e.g. mid `profile use --force`) must not get this profile's state pushed into it"



def _start_until_relay(args, runtime):
    """event_start(args) on a fresh event with no relay running, up to relay_start."""
    class _Reached(Exception):
        pass
    ev = m._event_modules()[0]
    saved = (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
             m.relay_start, m._wait_for_obs_ready, m._driver_invite_path)
    restore = _stub_relay_signals((), None, False, "", "demo")
    m._driver_invite_path = lambda: os.path.join(runtime, "driver-invite.json")
    m._event_gate_results = lambda e, p: []
    m._tailscale_connect = lambda e: "ok"
    ev.app_running = lambda app, platform=None: True
    m._runtime_dir = lambda: runtime
    m._wait_for_obs_ready = lambda timeout=0, early=False: False
    started = []

    def _reach(rest):
        started.append(os.path.exists(qr.path_in(runtime)))
        raise _Reached()
    m.relay_start = _reach
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            m.event_start(args)
    except _Reached:
        return started[0]
    finally:
        restore()
        (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
         m.relay_start, m._wait_for_obs_ready, m._driver_invite_path) = saved
    raise AssertionError("expected to reach relay_start")


QUALI_ROWS = [{"entry": "A", "best_ms": 90500}]


def t_a_fresh_qualifying_event_clears_the_result():
    with tempfile.TemporaryDirectory() as runtime:
        written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
        assert written
        assert _start_until_relay(["--qualifying"], runtime) is False, \
            "a new qualifying event starts without the last one's result, before the relay starts"
        assert not os.path.exists(qr.path_in(runtime))


def t_a_fresh_race_event_keeps_the_qualifying_result():
    with tempfile.TemporaryDirectory() as runtime:
        written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
        assert written
        assert _start_until_relay([], runtime) is True, "the race event sets its grid from it"


def _stop_with_mode(mode, runtime, alive=True, stored=None):
    """event_stop with the relay answering `mode`; `stored` is the mode event start put in part.json."""
    saved = (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir,
             m._relay_is_alive, m._nudge_relay_timing_host, m._wait_timing_host_end,
             m._discord_autoleave, m._driver_invite_path, m._relay_schedule_mode, m._runtime_dir)
    asked = []
    if stored:
        with open(os.path.join(runtime, "part.json"), "w", encoding="utf-8") as fh:
            json.dump({"index": 1, "live": False, "mode": stored}, fh)
    try:
        m._runtime_dir = lambda: runtime
        m._driver_invite_path = lambda: os.path.join(runtime, "driver-invite.json")
        m._relay_schedule_mode = lambda: mode
        m._nudge_relay_timing_host = lambda: None
        m._wait_timing_host_end = lambda: None
        m.relay_stop = lambda a: asked.append(os.path.exists(qr.path_in(runtime)))
        m.companion_stop = lambda a: None
        m.streams_stop = lambda a: None
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"
        m._relay_is_alive = lambda: alive
        m._discord_autoleave = lambda: None
        with contextlib.redirect_stdout(io.StringIO()):
            m.event_stop(["--no-report"])
    finally:
        (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir,
         m._relay_is_alive, m._nudge_relay_timing_host, m._wait_timing_host_end,
         m._discord_autoleave, m._driver_invite_path, m._relay_schedule_mode, m._runtime_dir) = saved
    return asked


def t_a_race_stop_without_the_relays_answer_clears_by_the_event_start_mode():
    for alive, mode in ((False, None), (True, None)):
        for stored, kept in (("race", False), ("qualifying", True), (None, True)):
            with tempfile.TemporaryDirectory() as runtime:
                written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
                assert written
                _stop_with_mode(mode, runtime, alive=alive, stored=stored)
                got = os.path.exists(qr.path_in(runtime))
                assert got == kept, f"relay alive={alive}, part.json mode {stored}: kept={got}"
    with tempfile.TemporaryDirectory() as runtime:
        written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
        assert written
        _stop_with_mode("qualifying", runtime, stored="race")
        assert os.path.exists(qr.path_in(runtime)), "the live relay's answer wins over part.json"


def t_a_qualifying_event_keeps_its_result_after_the_relay_switched_to_race():
    spec = importlib.util.spec_from_file_location(
        "feeds_event_mode", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    feeds = importlib.util.module_from_spec(spec); spec.loader.exec_module(feeds)
    for alive in (True, False):
        with tempfile.TemporaryDirectory() as runtime:
            written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
            assert written
            saved = m._runtime_dir
            m._runtime_dir = lambda r=runtime: r
            try:
                m._write_part_reset(1, "qualifying")
            finally:
                m._runtime_dir = saved
            parts = feeds.PartStore(os.path.join(runtime, "part.json"), mode=lambda: "race")
            parts.reset()                  # the Director Panel's switch to race mode
            parts.mark_live(1)
            _stop_with_mode("race", runtime, alive=alive)
            assert os.path.exists(qr.path_in(runtime)), \
                f"relay alive={alive}: the event started in qualifying, its result stays for the race"


def t_a_fresh_event_beside_a_running_relay_records_its_mode():
    with tempfile.TemporaryDirectory() as runtime:
        saved = m._runtime_dir
        m._runtime_dir = lambda: runtime
        try:
            with open(m._part_path(), "w", encoding="utf-8") as fh:
                json.dump({"index": 3, "live": True, "mode": "race"}, fh)
            m._write_part_mode("qualifying")
            with open(m._part_path(), encoding="utf-8") as fh:
                doc = json.load(fh)
        finally:
            m._runtime_dir = saved
    assert doc == {"index": 3, "live": True, "mode": "qualifying", "event_mode": "qualifying"}, doc


def t_a_qualifying_start_asks_the_running_relay_to_clear_the_result():
    saved = m._relay_post_json
    sent = []
    try:
        m._relay_post_json = lambda url, payload, timeout=3: sent.append(payload) or {"ok": True}
        m._relay_new_event(qualifying=True)
        m._relay_new_event()
    finally:
        m._relay_post_json = saved
    assert sent == [{"qualifying": True}, {}], sent


def t_a_race_event_stop_clears_the_qualifying_result():
    with tempfile.TemporaryDirectory() as runtime:
        written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
        assert written
        assert _stop_with_mode("race", runtime) == [False], "the race used it: the next race qualifies anew"


def t_a_qualifying_event_stop_keeps_the_result():
    for mode in ("qualifying", None):
        with tempfile.TemporaryDirectory() as runtime:
            written = qr.write(qr.path_in(runtime), "6e378b", "Q", QUALI_ROWS)
            assert written
            _stop_with_mode(mode, runtime)
            assert qr.read(qr.path_in(runtime)) is not None, \
                f"a stop in mode {mode} keeps the result for the race event"

def _relay_status(mode, part_live=False, streaming=False):
    return {"mode": mode, "part_live": part_live,
            "obs": {"reachable": True, "stream_active": streaming}}


def t_align_running_relay_mode_switches_an_idle_relay_to_the_mode_start_event_asked_for():
    switched = []

    def _switch(mode):
        switched.append(mode)
        return {"mode": mode}
    idle = {"read_stream": lambda: False}
    note = m._align_running_relay_mode("qualifying", read_status=lambda: _relay_status("race"),
                                       switch=_switch, **idle)
    assert switched == ["qualifying"], switched
    assert "race" in note and "qualifying" in note, note
    switched.clear()
    note = m._align_running_relay_mode("race", read_status=lambda: _relay_status("qualifying"),
                                       switch=_switch, **idle)
    assert switched == ["race"], "a start without Qualifying brings a qualifying relay back to race"
    assert "qualifying" in note and "race" in note, note
    switched.clear()
    assert m._align_running_relay_mode("race", read_status=lambda: _relay_status("race"),
                                       switch=_switch, **idle) is None
    assert m._align_running_relay_mode("qualifying", read_status=lambda: None, switch=_switch,
                                       **idle) is None
    assert switched == [], "a relay already in that mode, or unreachable, is left alone"
    note = m._align_running_relay_mode("qualifying", read_status=lambda: _relay_status("race"),
                                       switch=lambda mode: {"error": "no Qualifying tab"}, **idle)
    assert "no Qualifying tab" in note and "race" in note, note


def t_align_running_relay_mode_never_switches_a_live_or_unknown_program():
    switched = []
    cases = ((_relay_status("race", streaming=True), "OBS is streaming", False),
             (_relay_status("race", streaming=None), "OBS", False),
             (dict(_relay_status("race"), obs={"reachable": False}), "OBS", False),
             (dict(_relay_status("race"), obs={"reachable": False, "stream_active": False}), "OBS", False),
             ({"mode": "race"}, "OBS", False),
             (_relay_status("race"), "OBS is streaming", True),
             (_relay_status("race"), "OBS", None),
             (_relay_status("race", part_live=True), "the Part record says live", None))
    for status, why, now in cases:
        note = m._align_running_relay_mode("qualifying", read_status=lambda s=status: s,
                                           switch=switched.append, read_stream=lambda n=now: n)
        assert switched == [], f"Start event switched the mode under {status}, OBS now {now}"
        assert note.startswith("WARNING") and why in note, (status, note)
        assert "still in race mode" in note and "Director Panel" in note, note
    assert note.isascii(), "the warning prints on a cp1252 console"


def t_align_running_relay_mode_trusts_obs_over_a_stale_part_record():
    switched = []

    def _switch(mode):
        switched.append(mode)
        return {"mode": mode}
    note = m._align_running_relay_mode("qualifying", read_status=lambda: _relay_status("race", part_live=True),
                                       switch=_switch, read_stream=lambda: False)
    assert switched == ["qualifying"], "a Part ended by OBS Stop Streaming must not block the switch"
    assert "Part record says live, OBS is not streaming" in note and "switched to qualifying" in note, note


def t_event_start_aligns_a_running_relay_with_the_requested_mode():

    class _Reached(Exception):
        pass

    def _drive(rest):
        ev = m._event_modules()[0]
        seen = []
        saved = (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
                 m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
                 m._driver_invite_path, m._align_running_relay_mode, m.companion_start,
                 m._event_launch, m.http_util.post_json, m.http_util.get_json, m.http_util.get_bytes)
        restore = _stub_relay_signals((4242,), 4242, True, "demo", "demo")
        with tempfile.TemporaryDirectory() as tmp:
            m._driver_invite_path = lambda: os.path.join(tmp, "driver-invite.json")
            m._event_gate_results = lambda e, p: []
            m._tailscale_connect = lambda e: "ok"
            ev.app_running = lambda app, platform=None: True
            m._runtime_dir = lambda: tmp
            m._sync_live_telemetry_record = lambda: None
            m._wait_for_obs_ready = lambda timeout=0, early=False: False
            m.relay_start = lambda _rest: None

            def _no_relay(url, *a, **k):
                urls.append(url)
                raise OSError("no relay in this test")
            m.http_util.post_json = m.http_util.get_json = m.http_util.get_bytes = _no_relay

            def _past(*a, **kw):
                raise AssertionError("event start went past the mode check without aligning it")
            m.companion_start = m._event_launch = _past

            def _align(mode, **kw):
                seen.append(mode)
                raise _Reached()
            m._align_running_relay_mode = _align
            try:
                m.event_start(rest)
                raise AssertionError("expected the running relay's mode to be aligned")
            except _Reached:
                return seen
            finally:
                restore()
                (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
                 m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
                 m._driver_invite_path, m._align_running_relay_mode, m.companion_start,
                 m._event_launch, m.http_util.post_json, m.http_util.get_json,
                 m.http_util.get_bytes) = saved

    urls = []
    assert _drive(["--qualifying"]) == ["qualifying"]
    assert _drive([]) == ["race"]
    assert all(u.endswith("/drivers/race/new-event") for u in urls), f"only the stubbed new-event call: {urls}"



def t_a_start_on_a_running_relay_records_its_mode_for_a_dead_relay_stop():
    class _Reached(Exception):
        pass
    ev = m._event_modules()[0]
    saved = (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
             m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
             m._driver_invite_path, m._align_running_relay_mode, m._relay_post_json)
    restore = _stub_relay_signals((4242,), 4242, True, "demo", "demo")
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "part.json"), "w", encoding="utf-8") as fh:
            json.dump({"index": 3, "live": True, "mode": "race"}, fh)     # the last event's race
        try:
            m._driver_invite_path = lambda: os.path.join(tmp, "driver-invite.json")
            m._event_gate_results = lambda e, p: []
            m._tailscale_connect = lambda e: "ok"
            ev.app_running = lambda app, platform=None: True
            m._runtime_dir = lambda: tmp
            m._sync_live_telemetry_record = lambda: None
            m._wait_for_obs_ready = lambda timeout=0, early=False: False
            m.relay_start = lambda _rest: None
            m._relay_post_json = lambda *a, **k: {"ok": True}

            def _align(mode, **kw):
                raise _Reached()
            m._align_running_relay_mode = _align
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    m.event_start(["--qualifying"])
            except _Reached:
                pass  # stopped at the mode alignment, after part.json
        finally:
            restore()
            (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
             m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
             m._driver_invite_path, m._align_running_relay_mode, m._relay_post_json) = saved
        with open(os.path.join(tmp, "part.json"), encoding="utf-8") as fh:
            part = json.load(fh)
        assert part == {"index": 3, "live": True, "mode": "qualifying", "event_mode": "qualifying"}, \
            f"only the mode changes, the running relay keeps its live pointer: {part}"
        written = qr.write(qr.path_in(tmp), "6e378b", "Q", QUALI_ROWS)
        assert written
        _stop_with_mode(None, tmp, alive=False)
        assert os.path.exists(qr.path_in(tmp)), "a dead relay's qualifying stop keeps the result"

def t_event_start_and_stop_drive_the_invite():
    class _Reached(Exception):
        pass

    def _start(rest, running, new_session=True, seed=None, out=None, relay_args=None, after=None,
               race=None, posts=None, league="on", links=None, choice=None):
        ev = m._event_modules()[0]
        calls = []
        saved = (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
                 m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
                 m._start_driver_invite, m._driver_invite_path, m._relay_post_json, m._driver_telemetry_env)
        restore = _stub_relay_signals((4242,) if running else (), 4242 if running else None,
                                      running, "demo" if running else "", "demo")
        with tempfile.TemporaryDirectory() as tmp:
            m._event_gate_results = lambda e, p: []
            m._tailscale_connect = lambda e: "ok"
            ev.app_running = lambda app, platform=None: True
            m._runtime_dir = lambda: tmp
            m._sync_live_telemetry_record = lambda: None
            m._wait_for_obs_ready = lambda timeout=0, early=False: False
            m._start_driver_invite = lambda fresh, race_data=True, links_on=True, **kw: (
                calls.append(fresh), race is not None and race.append(race_data),
                links is not None and links.append(kw.get("links", links_on)))
            env = os.path.join(tmp, "profile.env")
            with open(env, "w", encoding="utf-8") as fh:
                fh.write(f"DRIVER_TELEMETRY={league}\n")
            m._driver_telemetry_env = lambda rc: env
            if choice is not None:
                import driver_telemetry
                driver_telemetry.set_event(tmp, choice)
            m._driver_invite_path = lambda: os.path.join(tmp, "driver-invite.json")
            m._relay_post_json = lambda url, payload, timeout=3: (
                posts is not None and posts.append(url)) or {"ok": True}
            if seed:
                seed(tmp)

            def _boom(_rest):
                if relay_args is not None:
                    relay_args.append(_rest)
                if after:
                    after(tmp)
                raise _Reached()
            m.relay_start = _boom
            try:
                with contextlib.redirect_stdout(out or io.StringIO()):
                    m.event_start(rest, _new_session=new_session)
            except _Reached:
                return calls
            finally:
                restore()
                (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
                 m._sync_live_telemetry_record, m.relay_start, m._wait_for_obs_ready,
                 m._start_driver_invite, m._driver_invite_path, m._relay_post_json, m._driver_telemetry_env) = saved
        raise AssertionError("expected to reach relay_start")

    links, out = [], io.StringIO()
    assert _start([], running=False, league="off", links=links, out=out) == [True] and links == [False], \
        f"a league without driver telemetry starts its event without invite and timing link: {links}"
    assert "driver telemetry off: the drivers' invite and the public timing link stay closed" in out.getvalue(), \
        out.getvalue()
    posts, out = [], io.StringIO()
    _start([], running=True, league="off", posts=posts, out=out)
    assert posts == [f"http://127.0.0.1:{m.RELAY_PORT}/drivers/race/new-event"], \
        f"a running relay starts a new event without driver telemetry too: {posts}"
    assert "race data cleared and a new race recording" in out.getvalue(), out.getvalue()
    links = []
    _start(["--driver-telemetry", "on"], running=False, league="off", links=links)
    assert links == [True], "the producer turns it on for this event"
    links = []
    _start(["--driver-telemetry=off"], running=False, league="on", links=links)
    assert links == [False], "or off, whatever the league says"
    links = []
    _start([], running=False, league="on", links=links, choice=False)
    assert links == [True], "a new event drops the last event's choice"
    links = []
    _start(["--stint", "3"], running=False, league="on", links=links, choice=False)
    assert links == [False], "a recovery restart keeps this event's choice"

    assert _start([], running=False) == [True], "a new event gets a new invite link"
    race, posts, out = [], [], io.StringIO()
    assert _start([], running=True, race=race, posts=posts, out=out) == [True] and race == [False], \
        "a running relay without an unstopped event gets new codes; it clears its own race data"
    assert posts == [f"http://127.0.0.1:{m.RELAY_PORT}/drivers/race/new-event"], \
        f"the running relay is asked to start the new event's race: {posts}"
    assert "race data cleared and a new race recording" in out.getvalue(), out.getvalue()

    assert _start(["--stint", "3"], running=False) == [False], "a recovery restart keeps the link"
    assert _start([], running=False, new_session=False) == [False], "a takeover keeps or creates one"

    def _invite(age_s, health_age_s=None, alive_age_s=None):
        def seed(tmp):
            import driver_invite
            driver_invite.create(driver_invite.path_in(tmp), now=time.time() - age_s)
            if alive_age_s is not None:
                with open(os.path.join(tmp, "on-air.json"), "w", encoding="utf-8") as fh:
                    json.dump({"alive": time.time() - alive_age_s}, fh)
            if health_age_s is not None:
                import sqlite3
                conn = sqlite3.connect(os.path.join(tmp, "health-history.db"))
                conn.execute("CREATE TABLE samples (ts REAL NOT NULL)")
                conn.execute("INSERT INTO samples VALUES (?)", (time.time() - health_age_s,))
                conn.commit()
                conn.close()
        return seed

    out = io.StringIO()
    assert _start([], running=False, seed=_invite(3600), out=out) == [False], \
        "a plain Start event after a relay death keeps the unstopped event's codes"
    assert "continuing today's event: driver codes and timing link kept" in out.getvalue(), out.getvalue()
    out = io.StringIO()
    assert _start([], running=False, seed=_invite(13 * 3600), out=out) == [True], \
        "an unstopped invite older than the limit is a new event"
    assert "new event: new driver codes and timing link" in out.getvalue(), out.getvalue()
    assert _start([], running=False, seed=_invite(20 * 3600, alive_age_s=60)) == [False], \
        "an event relay alive a minute ago keeps a long race going"
    assert _start([], running=False, seed=_invite(20 * 3600, health_age_s=60)) == [True], \
        "health samples of any relay never extend an event"
    assert _start([], running=False, seed=_invite(3 * 86400, health_age_s=60)) == [True], \
        "an invite days old plus a fresh sample from a standalone relay run is a new event"
    assert _start([], running=False, seed=_invite(40 * 3600, alive_age_s=60)) == [True], \
        "an event older than EVENT_MAX_AGE_S is new however recently its relay ran"
    def _stopped(tmp):
        _invite(60)(tmp)
        m._stop_driver_invite(os.path.join(tmp, "driver-invite.json"))
    assert _start([], running=False, seed=_stopped) == [True], "Stop event then Start event is a new event"
    posts = []
    _start([], running=False, posts=posts)
    _start([], running=True, seed=_invite(60), posts=posts)
    assert posts == [], f"a stopped relay or a continued event needs no reset call: {posts}"

    def _broadcast(age_s, stint=5, part=2, mode="race"):
        def seed(tmp):
            _invite(age_s)(tmp)
            with open(os.path.join(tmp, "on-air.json"), "w", encoding="utf-8") as fh:
                json.dump({"stint": stint}, fh)
            with open(os.path.join(tmp, "part.json"), "w", encoding="utf-8") as fh:
                json.dump({"index": part, "live": True, "mode": mode}, fh)
        return seed

    def _files(tmp):
        def read(name):
            try:
                with open(os.path.join(tmp, name), encoding="utf-8") as fh:
                    return json.load(fh)
            except OSError:
                return None
        state.append((read("part.json"), read("on-air.json")))

    state = []
    session = []
    saved = m._write_session_start
    m._write_session_start = lambda: session.append(True)
    try:
        _start([], running=False, seed=_invite(3600))
    finally:
        m._write_session_start = saved
    assert session == [], "a continuation keeps the report window like --stint"
    m._write_session_start = lambda: session.append(True)
    out = io.StringIO()
    try:
        assert _start([], running=True, seed=_broadcast(60), out=out, after=_files) == [False], \
            "a running relay keeps the codes"
        assert session == [], "Start event on the running event's relay keeps the report window"
        assert state[0][0] == {"index": 2, "live": True, "mode": "race"}, \
            f"the running relay's Part pointer is left alone: {state}"
        assert "continuing today's event" in out.getvalue(), out.getvalue()
        assert "resuming" not in out.getvalue(), "a running relay keeps its own position"
        out = io.StringIO()
        assert _start([], running=True, seed=_invite(40 * 3600), out=out) == [True], \
            "a running relay never keeps an expired invite"
    finally:
        m._write_session_start = saved
    assert session == [True], "a running relay without an unstopped event opens a new report window"
    assert "a new report window starts here" in out.getvalue(), out.getvalue()

    args, state, out = [], [], io.StringIO()
    _start([], running=False, seed=_broadcast(60), out=out, relay_args=args, after=_files)
    assert args == [["--stint", "5"]], f"a continuation resumes the stint on air: {args}"
    assert state[0][0] == {"index": 2, "live": False, "mode": "race", "event_mode": "race"}, \
        f"a continuation keeps the Part: {state}"
    assert "resuming stint 5, Part 2" in out.getvalue(), out.getvalue()
    args, state = [], []
    _start(["--stint", "3", "--part", "1"], running=False, seed=_broadcast(60),
           relay_args=args, after=_files)
    assert args == [["--stint", "3"]] and state[0][0]["index"] == 1, \
        f"explicit --stint/--part win: {args} {state}"
    args, state, out = [], [], io.StringIO()
    _start(["--stint", "7"], running=False, seed=_broadcast(60), out=out, relay_args=args, after=_files)
    assert args == [["--stint", "7"]] and state[0][0]["index"] == 2, \
        f"--stint alone still resumes the Part: {args} {state}"
    assert "resuming Part 2." in out.getvalue(), out.getvalue()
    assert "continuing today's event" in out.getvalue(), out.getvalue()
    args, state = [], []
    _start(["--part", "3"], running=False, seed=_broadcast(60), relay_args=args, after=_files)
    assert args == [["--stint", "5"]] and state[0][0]["index"] == 3, \
        f"--part alone still resumes the stint: {args} {state}"
    args, state = [], []
    _start([], running=False, seed=_broadcast(13 * 3600), relay_args=args, after=_files)
    assert args == [[]], f"a new event starts at stint 1: {args}"
    assert state[0] == ({"index": 1, "live": False, "mode": "race", "event_mode": "race"}, None), \
        f"a new event resets the Part and drops the last stint record: {state}"
    args, state = [], []
    _start(["--qualifying"], running=False, seed=_broadcast(60), relay_args=args, after=_files)
    assert args == [["--qualifying"]], f"the race stint is not forced onto qualifying: {args}"
    assert state[0][0] == {"index": 1, "live": False, "mode": "qualifying", "event_mode": "qualifying"}, \
        f"a race Part is not resumed in qualifying: {state}"
    state = []
    _start(["--qualifying"], running=False, seed=_broadcast(60, part=3, mode="qualifying"),
           after=_files)
    assert state[0][0]["index"] == 3, f"a qualifying Part resumes in qualifying: {state}"
    state = []
    _start([], running=False, seed=_broadcast(60, part=3, mode="qualifying"), after=_files)
    assert state[0][0] == {"index": 1, "live": False, "mode": "race", "event_mode": "race"}, \
        f"a qualifying Part is not resumed in the race: {state}"


def t_event_age_limit_matches_the_relays():
    import driver_invite
    assert m.EVENT_MAX_AGE_S == driver_invite.EVENT_MAX_AGE_S


def t_event_continues_bounds():
    limit = m.EVENT_CONTINUE_MAX_AGE_S
    now = 1_000_000.0
    assert m._event_continues(now - limit + 1, None, now) is True
    assert m._event_continues(now - limit, None, now) is False, "the limit itself is a new event"
    assert m._event_continues(None, now, now) is False, "an invite without a creation time is a new event"
    assert m._event_continues("x", None, now) is False
    assert m._event_continues(now + 3600, None, now) is False, "a creation time in the future is a new event"
    assert m._event_continues(now - 2 * limit, now - 60, now) is True, "a recent relay stamp extends it"
    total = m.EVENT_MAX_AGE_S
    assert m._event_continues(now - total + 1, now - 60, now) is True
    assert m._event_continues(now - total, now - 60, now) is False, "no stamp extends an event past its total age"


def t_relay_new_event_says_when_the_relay_kept_its_race():
    saved = m._relay_post_json
    try:
        def _down(*_a, **_k):
            raise OSError("connection refused")
        m._relay_post_json = _down
        assert "Stop event and Start event clear it" in m._relay_new_event()
        m._relay_post_json = lambda *_a, **_k: {"ok": False, "error": "not found"}
        assert "(not found)" in m._relay_new_event(), "an older relay without the route says so"
        m._relay_post_json = lambda *_a, **_k: {"ok": True}
        assert m._relay_new_event() == "race data cleared and a new race recording"
    finally:
        m._relay_post_json = saved


def t_event_stop_ends_the_invite_without_a_relay():
    stopped = []
    saved = (m._stop_driver_invite, m._relay_is_alive)
    try:
        m._stop_driver_invite = lambda: stopped.append(True)
        m._relay_is_alive = lambda: False
        m.event_stop([])
    finally:
        m._stop_driver_invite, m._relay_is_alive = saved
    assert stopped == [True], "event stop ends the invite even when the relay is already gone"


def t_profile_env_vars_includes_event_title():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               event_title="GTEC - Round 4")
    assert m._profile_env_vars(rc)["RACECAST_EVENT_TITLE"] == "GTEC - Round 4"
    # empty -> filtered out (relay falls back to event.json / no title)
    rc2 = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc")
    assert "RACECAST_EVENT_TITLE" not in m._profile_env_vars(rc2)


def t_profile_env_vars_includes_trailer_url():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               trailer_url="https://youtu.be/TTT")
    assert m._profile_env_vars(rc)["RACECAST_TRAILER_URL"] == "https://youtu.be/TTT"
    # empty -> filtered out
    rc2 = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc")
    assert "RACECAST_TRAILER_URL" not in m._profile_env_vars(rc2)


def t_profile_env_vars_includes_discord_webhook():
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               discord_webhook_url="https://discord.com/api/webhooks/1/x")
    assert m._profile_env_vars(rc)["RACECAST_DISCORD_WEBHOOK_URL"] == \
        "https://discord.com/api/webhooks/1/x"
    # empty -> filtered out (push disabled)
    rc2 = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc")
    assert "RACECAST_DISCORD_WEBHOOK_URL" not in m._profile_env_vars(rc2)


def t_active_obs_collection_falls_back_to_constant_without_profile():
    import obs_ws
    saved = dict(os.environ)
    try:
        os.environ.pop("RACECAST_PROFILE", None)
        with tempfile.TemporaryDirectory() as td:
            orig = m._env_base
            m._env_base = lambda *a, **k: td      # empty root -> no profile resolves
            try:
                assert m._active_obs_collection() == obs_ws.EXPECTED_SCENE_COLLECTION
            finally:
                m._env_base = orig
    finally:
        os.environ.clear(); os.environ.update(saved)


def t_profile_runtime_scoping():
    assert m._profile_runtime("/r", "demo") == os.path.join("/r", "demo")
    assert m._profile_runtime("/r", "erf") == os.path.join("/r", "erf")
    assert m._profile_runtime("/r", None) == "/r"


def t_profiles_data_reports_active_logo_flag():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles")
        os.makedirs(os.path.join(prof, "demo"))
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "demo", "profile.env"), "w") as fh:
            fh.write("NAME=Demo League\nLOGO=logo.png\n")
        with open(os.path.join(prof, "demo", "logo.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\nFAKE")              # any bytes; isfile is what matters
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            with_logo = m.profiles_data()
            os.remove(os.path.join(prof, "demo", "logo.png"))   # file gone -> flag false
            without_logo = m.profiles_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert with_logo["ok"] is True and with_logo["logo"] is True
        assert without_logo["logo"] is False


def t_profiles_data_lists_active_and_available():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles")
        os.makedirs(os.path.join(prof, "demo"))
        os.makedirs(os.path.join(prof, "erf"))
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "demo", "profile.env"), "w") as fh:
            fh.write("NAME=Demo League\nSHEET_ID=abc\n")
        with open(os.path.join(prof, "erf", "profile.env"), "w") as fh:
            fh.write("NAME=ERF\n")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profiles_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is True
        assert d["active"] == "demo"
        names = {p["name"]: p for p in d["profiles"]}
        assert names["demo"]["display"] == "Demo League"
        assert names["demo"]["sheet_set"] is True
        assert names["erf"]["sheet_set"] is False


def t_profiles_data_reports_kind():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles")
        os.makedirs(os.path.join(prof, "demo"))
        os.makedirs(os.path.join(prof, "solo1"))
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "demo", "profile.env"), "w") as fh:
            fh.write("NAME=Demo League\nSHEET_ID=abc\n")
        with open(os.path.join(prof, "solo1", "profile.env"), "w") as fh:
            fh.write("NAME=Solo One\nKIND=solo\nTEMPLATE=commentary\n")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profiles_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        by = {p["name"]: p for p in d["profiles"]}
        assert by["demo"]["kind"] == "endurance", by["demo"]
        assert by["solo1"]["kind"] == "solo", by["solo1"]


def t_profiles_data_reports_template():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles")
        envs = {"demo": "NAME=Demo\n", "pov1": "NAME=P\nKIND=solo\nTEMPLATE=pov\n",
                "com1": "NAME=C\nKIND=solo\nTEMPLATE=commentary\n",
                "bare": "NAME=B\nKIND=solo\n"}
        for name, body in envs.items():
            os.makedirs(os.path.join(prof, name))
            with open(os.path.join(prof, name, "profile.env"), "w") as fh:
                fh.write(body)
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profiles_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        got = {p["name"]: p["template"] for p in d["profiles"]}
    assert got == {"demo": "", "pov1": "pov", "com1": "commentary", "bare": "commentary"}, \
        f"solo without a template builds the commentary collection, endurance has none: {got}"


def t_profile_use_data_switches_pointer():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "profile.env"), "w") as fh:
            fh.write("SHEET_ID=abc\n")
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_use_data("demo")
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d == {"ok": True, "active": "demo"}
        with open(os.path.join(td, "runtime", "active-profile")) as fh:
            assert fh.read().strip() == "demo"


def t_profile_use_data_refuses_a_switch_the_environment_overrides():
    switched, records = [], []
    handler = logging.Handler()
    handler.emit = lambda r: records.append(r.getMessage())
    log = logging.getLogger("racecast.app")
    level = log.level
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    saved = os.environ.get("RACECAST_PROFILE")
    try:
        os.environ["RACECAST_PROFILE"] = "clr"
        d = m.profile_use_data("demo", set_active=lambda *a: switched.append(a))
        assert d["ok"] is False and "RACECAST_PROFILE=clr" in d["error"] and not switched, (d, switched)
        assert not records, "a refused switch is not logged as one"
        os.environ.pop("RACECAST_PROFILE")
        d = m.profile_use_data("demo", set_active=lambda *a: switched.append(a))
        assert d == {"ok": True, "active": "demo"} and len(switched) == 1, d
        assert any("-> demo" in r for r in records), f"app.log names every switch: {records}"
    finally:
        log.removeHandler(handler)
        log.setLevel(level)
        if saved is None:
            os.environ.pop("RACECAST_PROFILE", None)
        else:
            os.environ["RACECAST_PROFILE"] = saved


def t_profile_use_data_unknown_is_error():
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_use_data("nope")
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is False and d["error"]


def t_profile_new_data_creates_from_example():
    with tempfile.TemporaryDirectory() as td:
        ex = os.path.join(td, "profiles", "example")
        os.makedirs(ex)
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(ex, "profile.env"), "w") as fh:
            fh.write("NAME=Example\nSHEET_ID=\n")
        orig_b = m._env_base
        m._env_base = lambda *a, **k: td
        try:
            d = m.profile_new_data("gt3", "example")
        finally:
            m._env_base = orig_b
        assert d["ok"] is True and d["name"] == "gt3"
        assert os.path.isfile(os.path.join(td, "profiles", "gt3", "profile.env"))


def t_profile_new_data_spaced_name_returns_slug():
    with tempfile.TemporaryDirectory() as td:
        ex = os.path.join(td, "profiles", "example")
        os.makedirs(ex)
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(ex, "profile.env"), "w") as fh:
            fh.write("NAME=Example\nSHEET_ID=\n")
        orig_b = m._env_base
        m._env_base = lambda *a, **k: td
        try:
            d = m.profile_new_data("Demo League", "example")
        finally:
            m._env_base = orig_b
        assert d["ok"] is True and d["name"] == "demo-league"   # slug, switchable via `use`
        assert os.path.isfile(os.path.join(td, "profiles", "demo-league", "profile.env"))


def t_profile_new_data_bad_name_is_error():
    with tempfile.TemporaryDirectory() as td:
        os.makedirs(os.path.join(td, "profiles", "example"))
        open(os.path.join(td, ".env.example"), "w").close()
        open(os.path.join(td, "profiles", "example", "profile.env"), "w").close()
        orig_b = m._env_base
        m._env_base = lambda *a, **k: td
        try:
            d = m.profile_new_data("!!!", "example")   # slugifies to empty -> rejected
        finally:
            m._env_base = orig_b
        assert d["ok"] is False and d["error"]


def t_profile_new_data_forwards_kind_template():
    seen = {}
    def fake_create(root, name, source, kind=None, template=None):
        seen.update(root=root, name=name, source=source, kind=kind,
                    template=template)
        return os.path.join(root, "profiles", "solo1")
    orig = m._env_base
    m._env_base = lambda *a, **k: "/tmp/x"
    try:
        r = m.profile_new_data("Solo One", None, create=fake_create,
                               kind="solo", template="pov")
    finally:
        m._env_base = orig
    assert r["ok"] is True, r
    assert seen["kind"] == "solo" and seen["template"] == "pov", seen


def t_profile_new_data_defaults_endurance():
    seen = {}
    def fake_create(root, name, source, kind=None, template=None):
        seen.update(kind=kind, template=template)
        return os.path.join(root, "profiles", "gt3")
    orig = m._env_base
    m._env_base = lambda *a, **k: "/tmp/x"
    try:
        m.profile_new_data("GT3", "demo", create=fake_create)
    finally:
        m._env_base = orig
    assert seen["kind"] == m.pcfg.DEFAULT_KIND and seen["template"] is None, seen


def t_profile_env_entries_data_reads_active():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "profile.env"), "w") as fh:
            fh.write("# comment\nSHEET_ID=abc\nNAME=Demo\n")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_env_entries_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is True and d["active"] == "demo"
        keys = [e["key"] for e in d["entries"]]
        assert "SHEET_ID" in keys and "NAME" in keys


def t_profile_env_entries_data_no_profile_is_error():
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_env_entries_data()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is False and d["error"]


def t_profile_env_write_data_persists_to_active():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "profile.env"), "w") as fh:
            fh.write("# keep me\nSHEET_ID=old\n")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_env_write_data([{"key": "SHEET_ID", "value": "new"},
                                          {"key": "OBS_COLLECTION", "value": "GT3"}])
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is True
        with open(os.path.join(prof, "profile.env")) as fh:
            text = fh.read()
        assert "SHEET_ID=new" in text and "OBS_COLLECTION=GT3" in text
        assert "# keep me" in text


def t_the_profile_editor_never_writes_back_what_a_switch_changed_since_it_loaded():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(td, ".env.example"), "w").close()
        env = os.path.join(prof, "profile.env")
        with open(env, "w") as fh:
            fh.write("SHEET_ID=s\nDRIVER_TELEMETRY=off\n")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            loaded = m.profile_env_entries_data()
            with open(env, "a") as fh:
                fh.write("FLAG_ON_AIR=both\n")      # a switch writes while the editor is open
            stale = m.profile_env_write_data(loaded["entries"], revision=loaded["revision"])
            fresh = m.profile_env_entries_data()
            saved = m.profile_env_write_data(fresh["entries"], revision=fresh["revision"])
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert stale["ok"] is False and "changed" in stale["error"], stale
        with open(env) as fh:
            assert "FLAG_ON_AIR=both" in fh.read(), "the switch's value stays"
        assert saved["ok"] is True, saved


def t_profile_env_write_data_no_profile_is_error():
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.profile_env_write_data([{"key": "SHEET_ID", "value": "x"}])
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is False and d["error"]
        assert not os.path.exists(os.path.join(td, ".env")), \
            "the machine .env must never be touched when no profile is active"


def t_overlay_read_absent_ok_empty():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(prof, "profile.env"), "w").close()
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            d = m.overlay_read_data("hud")
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert d["ok"] is True and d["css"] == "" and d["page"] == "hud"


def t_overlay_write_then_read_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(prof, "profile.env"), "w").close()
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            w = m.overlay_write_data("hud", "#stint{left:5px}")
            d = m.overlay_read_data("hud")
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert w["ok"] is True
        assert d["ok"] is True and d["css"] == "#stint{left:5px}"
        on_disk = os.path.join(td, "profiles", "demo", "overlay", "hud.css")
        assert os.path.exists(on_disk)


def t_overlay_rejects_unknown_page():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles", "demo")
        os.makedirs(prof)
        open(os.path.join(prof, "profile.env"), "w").close()
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            assert m.overlay_write_data("timer", "x")["ok"] is False
            assert m.overlay_write_data("panel", "x")["ok"] is False
            assert m.overlay_read_data("../etc")["ok"] is False
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r


def t_overlay_no_profile_is_error():
    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, ".env.example"), "w").close()
        os.makedirs(os.path.join(td, "runtime"))
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            assert m.overlay_read_data("hud")["ok"] is False
            assert m.overlay_write_data("hud", "x")["ok"] is False
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r


def _mk_active_profile(td):
    """Temp profile 'demo' + active pointer; returns the patched (env_base,
    runtime_base) restorers' originals via a tuple. Mirrors the overlay tests."""
    prof = os.path.join(td, "profiles", "demo")
    os.makedirs(prof)
    open(os.path.join(prof, "profile.env"), "w").close()
    open(os.path.join(td, ".env.example"), "w").close()
    os.makedirs(os.path.join(td, "runtime"))
    with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
        fh.write("demo\n")
    orig = (m._env_base, m._runtime_base_dir)
    m._env_base = lambda *a, **k: td
    m._runtime_base_dir = lambda: os.path.join(td, "runtime")
    return orig


def t_overlay_layout_write_compiles_and_persists():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            w = m.overlay_layout_write_data(
                "hud", {"page": "hud",
                        "slots": {"stint": {"left": 800, "top": 30, "fontSize": 44}}})
            r = m.overlay_layout_read_data("hud")
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert w["ok"] is True and "left: 800px" in w["css"] and "font-size: 44px" in w["css"]
        od = os.path.join(td, "profiles", "demo", "overlay")
        assert os.path.exists(os.path.join(od, "hud.css"))
        assert os.path.exists(os.path.join(od, "layout-hud.json"))
        # relay serves the generated hud.css verbatim -> the compiled CSS is on disk
        with open(os.path.join(od, "hud.css"), encoding="utf-8") as fh:
            assert "left: 800px" in fh.read()
        assert r["ok"] and r["migrated"] is False
        assert r["layout"]["slots"]["stint"]["left"] == 800


def t_overlay_layout_read_migrates_handwritten_css():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        od = os.path.join(td, "profiles", "demo", "overlay")
        os.makedirs(od)
        with open(os.path.join(od, "hud.css"), "w", encoding="utf-8") as fh:
            fh.write("#stint{left:999px}/* mine */")
        try:
            r = m.overlay_layout_read_data("hud")    # no layout-hud.json yet
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert r["ok"] and r["migrated"] is True
        assert r["layout"]["customCss"] == "#stint{left:999px}/* mine */"
        assert r["layout"]["slots"] == {}


def t_overlay_layout_folds_legacy_timer_css():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        od = os.path.join(td, "profiles", "demo", "overlay")
        os.makedirs(od)
        # Write a layout-hud.json so migration path is skipped (we test the fold path)
        with open(os.path.join(od, "layout-hud.json"), "w", encoding="utf-8") as fh:
            json.dump({"page": "hud", "slots": {}, "fonts": [], "customCss": ""}, fh)
        # Write a real timer.css with actual CSS rules
        with open(os.path.join(od, "timer.css"), "w", encoding="utf-8") as fh:
            fh.write("#clock { color: #f4f4f4; }")
        try:
            d = m.overlay_layout_read_data("hud")
            # Idempotency: re-reading must not accumulate another copy of the timer CSS.
            d2 = m.overlay_layout_read_data("hud")
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True
        assert "#clock { color: #f4f4f4; }" in (d["layout"].get("customCss") or "")
        assert (d2["layout"].get("customCss") or "").count("#clock") == 1


def t_overlay_layout_ignores_comment_only_timer_css():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        od = os.path.join(td, "profiles", "demo", "overlay")
        os.makedirs(od)
        # Write a layout-hud.json
        with open(os.path.join(od, "layout-hud.json"), "w", encoding="utf-8") as fh:
            json.dump({"page": "hud", "slots": {}, "fonts": [], "customCss": ""}, fh)
        # Write a comment-only timer.css (the default scaffold, no real rules)
        with open(os.path.join(od, "timer.css"), "w", encoding="utf-8") as fh:
            fh.write("/* just the template, no rules */\n")
        try:
            d = m.overlay_layout_read_data("hud")
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True
        assert "template" not in (d["layout"].get("customCss") or "")


def t_overlay_layout_write_rejects_unknown_page():
    assert m.overlay_layout_write_data("panel", {"page": "panel"})["ok"] is False


def t_overlay_slots_data_from_real_hud():
    r = m.overlay_slots_data("hud")
    assert r["ok"] is True
    assert any(s["id"] == "stint" for s in r["slots"])
    assert "#stint" in r["css"] and r["sample"]["stint"]


def t_overlay_slots_data_flags_telemetry_for_solo_pov_only():
    # The builder canvas lifts the HUD's runtime gating; the telemetry block must
    # only appear for a profile whose relay serves telemetry (solo + pov), never
    # in endurance or solo commentary, where the live HUD never shows it.
    # A shell-exported RACECAST_PROFILE would win over the temp root's only profile.
    saved_profile = os.environ.pop("RACECAST_PROFILE", None)
    try:
        for env, want in (("KIND=solo\nTEMPLATE=pov\n", True),
                          ("KIND=solo\nTEMPLATE=commentary\n", False),
                          ("", False)):
            with tempfile.TemporaryDirectory() as td:
                os.makedirs(os.path.join(td, "profiles", "lg"))
                open(os.path.join(td, ".env.example"), "w").close()
                with open(os.path.join(td, "profiles", "lg", "profile.env"), "w") as fh:
                    fh.write("NAME=League\n" + env)
                os.makedirs(os.path.join(td, "runtime"))
                orig_b, orig_r = m._env_base, m._runtime_base_dir
                m._env_base = lambda *a, **k: td
                m._runtime_base_dir = lambda: os.path.join(td, "runtime")
                try:
                    r = m.overlay_slots_data("hud")
                finally:
                    m._env_base, m._runtime_base_dir = orig_b, orig_r
            assert r["ok"] and r["telemetry"] is want, (env, r.get("telemetry"))
    finally:
        if saved_profile is not None:
            os.environ["RACECAST_PROFILE"] = saved_profile


def t_overlay_slots_data_offers_the_webcam_slot_to_solo_profiles_only():
    from unittest.mock import patch
    for solo in (True, False):
        with patch.object(m, "_profile_is_solo", return_value=solo):
            r = m.overlay_slots_data("hud")
        assert r["ok"], r
        assert any(s["id"] == "webcam" for s in r["slots"]) is solo, f"webcam slot offered, solo={solo}"
        assert ('id="webcam"' in r["body"]) is solo, f"webcam frame on the canvas, solo={solo}"
        assert 'id="tyres-capture"' in r["body"] and 'id="clock"' in r["body"], "the other slots stay"


def t_overlay_slots_data_points_the_logo_at_the_control_center():
    saved_profile = os.environ.pop("RACECAST_PROFILE", None)
    try:
        for logo, want in (("LOGO=logo.svg\n", 'src="/api/profile/logo?p=lg"'), ("", 'src=""')):
            with tempfile.TemporaryDirectory() as td:
                pdir = os.path.join(td, "profiles", "lg")
                os.makedirs(pdir)
                open(os.path.join(td, ".env.example"), "w").close()
                open(os.path.join(pdir, "logo.svg"), "w").close()
                with open(os.path.join(pdir, "profile.env"), "w") as fh:
                    fh.write("NAME=League\n" + logo)
                os.makedirs(os.path.join(td, "runtime"))
                orig_b, orig_r = m._env_base, m._runtime_base_dir
                m._env_base = lambda *a, **k: td
                m._runtime_base_dir = lambda: os.path.join(td, "runtime")
                try:
                    r = m.overlay_slots_data("hud")
                finally:
                    m._env_base, m._runtime_base_dir = orig_b, orig_r
            assert r["ok"] and want in r["body"] and "/hud/logo" not in r["body"], (logo, want)
    finally:
        if saved_profile is not None:
            os.environ["RACECAST_PROFILE"] = saved_profile


def t_overlay_slots_data_includes_flag_presets():
    r = m.overlay_slots_data("hud")
    assert r["ok"], r
    fp = r["flagPresets"]
    assert isinstance(fp, list) and fp, "flagPresets must be a non-empty list"
    assert all(isinstance(p, dict) and "state" in p and "label" in p for p in fp)
    assert "safety-car" in [p["state"] for p in fp]


def t_overlay_fonts_upload_then_list_and_serve():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            up = m.overlay_font_upload_data("League.woff2", b"OTTOfontbytes")
            bad = m.overlay_font_upload_data("../evil.woff2", b"x")
            badext = m.overlay_font_upload_data("League.exe", b"x")
            listing = m.overlay_fonts_list_data()
            served = m.overlay_font_serve("League.woff2")
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert up["ok"] is True and up["name"] == "League.woff2"
        assert bad["ok"] is False and badext["ok"] is False
        assert listing["ok"] and listing["fonts"] == ["League.woff2"]
        assert served and served[1] == "font/woff2"
        assert os.path.basename(served[0]) == "League.woff2"


def t_machine_font_download_into_library():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        css = ('@font-face{font-family:Oswald;'
               'src:url(https://fonts.gstatic.com/s/oswald/v1/x.woff2) format("woff2")}')
        try:
            d = m.machine_font_download_data(
                "Oswald", css_fetch=lambda u: css, bin_fetch=lambda u: b"WOFF2DATA")
            lib = m.machine_fonts_list_data()
            ov = m.overlay_fonts_list_data()
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True and d["name"] == "Oswald.woff2"
        # lands in the machine-wide library, NOT the profile, until used
        assert os.path.exists(os.path.join(td, "runtime", "fonts", "Oswald.woff2"))
        assert "Oswald.woff2" in lib["fonts"] and "catalog" not in lib
        assert "Oswald.woff2" in ov["library"] and "Oswald.woff2" not in ov["fonts"]


def _latin_cuts_css():
    """A css2 response with the four latin cuts (regular/bold/italic/bold-italic)
    plus a cyrillic block that must be dropped (no U+0000-00FF)."""
    def block(style, weight, fn, latin=True):
        ur = "U+0000-00FF, U+0131" if latin else "U+0400-045F"
        return ("@font-face { font-family:'Nunito Sans'; font-style:%s; font-weight:%s;"
                " src: url(https://fonts.gstatic.com/s/ns/%s) format('woff2');"
                " unicode-range: %s; }" % (style, weight, fn, ur))
    return "\n".join([
        block("normal", "400", "cyr.woff2", latin=False),
        block("normal", "400", "reg.woff2"),
        block("normal", "700", "bold.woff2"),
        block("italic", "400", "ital.woff2"),
        block("italic", "700", "bolditalic.woff2"),
    ])


def t_machine_font_download_saves_all_cuts():
    # The cuts path self-hosts regular + bold + italic + bold-italic so a slot can
    # render TRUE bold/italic; the base name is returned for the library entry.
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            d = m.machine_font_download_data(
                "Nunito Sans",
                css_fetch=lambda u: _latin_cuts_css(),
                bin_fetch=lambda u: b"WOFF2")
            lib = m.machine_fonts_list_data()["fonts"]
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True and d["name"] == "NunitoSans.woff2"
        fdir = os.path.join(td, "runtime", "fonts")
        for fn in ("NunitoSans.woff2", "NunitoSans-Bold.woff2",
                   "NunitoSans-Italic.woff2", "NunitoSans-BoldItalic.woff2"):
            assert os.path.exists(os.path.join(fdir, fn)), fn
            assert fn in lib
        assert "NunitoSanscyr.woff2" not in lib              # cyrillic block dropped


def t_machine_font_download_single_cut_fallback():
    # A response without latin subset blocks (the legacy/stub shape) still self-hosts
    # one file, back-compat for families the cuts request cannot satisfy.
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            d = m.machine_font_download_data(
                "Oswald", css_fetch=lambda u: "url(https://fonts.gstatic.com/x.woff2)",
                bin_fetch=lambda u: b"DATA")
            lib = m.machine_fonts_list_data()["fonts"]
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True and d["name"] == "Oswald.woff2"
        assert lib == ["Oswald.woff2"]


def t_machine_font_delete_removes_whole_family():
    # Deleting a base family also removes its cut siblings (else a half-deleted family
    # would break: a slot referencing it loses its bold/italic faces).
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            m.machine_font_download_data(
                "Nunito Sans", css_fetch=lambda u: _latin_cuts_css(),
                bin_fetch=lambda u: b"WOFF2")
            d = m.machine_font_delete_data("NunitoSans.woff2")
            after = m.machine_fonts_list_data()["fonts"]
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True
        assert after == []                                   # base + all siblings gone


def t_overlay_save_copies_font_cut_siblings_into_profile():
    # Copy-on-save pulls the WHOLE family (base + bold + italic) into the profile so
    # `profile export` carries true bold/italic offline, and the CSS groups them.
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            m.machine_font_download_data(
                "Nunito Sans", css_fetch=lambda u: _latin_cuts_css(),
                bin_fetch=lambda u: b"WOFF2")
            w = m.overlay_layout_write_data(
                "hud", {"page": "hud", "slots": {"stint": {"fontFamily": "NunitoSans"}}})
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert w["ok"] is True
        pdir = os.path.join(td, "profiles", "demo", "overlay", "fonts")
        for fn in ("NunitoSans.woff2", "NunitoSans-Bold.woff2",
                   "NunitoSans-Italic.woff2", "NunitoSans-BoldItalic.woff2"):
            assert os.path.exists(os.path.join(pdir, fn)), fn
        assert 'font-family: "NunitoSans"' in w["css"] and "font-style: italic" in w["css"]


def t_restore_bundled_fonts_force_overwrites_library_and_profiles():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        other = os.path.join(td, "profiles", "league2")
        os.makedirs(os.path.join(other, "overlay", "fonts"))
        open(os.path.join(other, "profile.env"), "w").close()
        zp = os.path.join(td, "fonts.zip")
        m.fb.build_zip(zp, {"Oswald.woff2": b"NEW", "Teko.woff2": b"TEKO"})
        lib = os.path.join(td, "runtime", "fonts")
        os.makedirs(lib)
        stale = [os.path.join(lib, "Oswald.woff2"),
                 os.path.join(td, "profiles", "demo", "overlay", "fonts", "Oswald.woff2"),
                 os.path.join(other, "overlay", "fonts", "Oswald.woff2")]
        for path in stale:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(b"STALE")
        orig_zip = m._bundled_fonts_zip
        m._bundled_fonts_zip = lambda: zp
        try:
            soft = m.restore_bundled_fonts_data(force=False)
            with open(stale[0], "rb") as fh:
                soft_bytes = fh.read()
            hard = m.restore_bundled_fonts_data(force=True)
        finally:
            m._env_base, m._runtime_base_dir = orig
            m._bundled_fonts_zip = orig_zip
        assert soft["ok"] and soft["library"] == ["Teko.woff2"], soft
        assert soft_bytes == b"STALE", "without force an existing font must stay"
        assert hard["ok"] and sorted(hard["library"]) == ["Oswald.woff2", "Teko.woff2"], hard
        assert hard["profiles"] == {"demo": ["Oswald.woff2"], "league2": ["Oswald.woff2"]}, hard
        for path in stale:
            with open(path, "rb") as fh:
                assert fh.read() == b"NEW", f"{path} not restored"
        assert not os.path.exists(os.path.join(other, "overlay", "fonts", "Teko.woff2")), \
            "a profile must not gain fonts it never used"


def t_restore_bundled_fonts_without_zip_fails():
    orig_zip = m._bundled_fonts_zip
    m._bundled_fonts_zip = lambda: None
    try:
        d = m.restore_bundled_fonts_data(force=True)
    finally:
        m._bundled_fonts_zip = orig_zip
    assert d["ok"] is False and "fonts.zip" in d["error"], d


def t_route_fonts_restore():
    assert m.route(["fonts", "restore", "--force"]) == \
        {"kind": "fonts", "rest": ["restore", "--force"]}
    try:
        m.route(["fonts"])
        raise AssertionError("bare `fonts` must be a usage error")
    except ValueError as exc:
        assert "racecast fonts restore" in str(exc), exc


def t_machine_font_download_rejects_unsafe_name():
    # SSRF gate: a name with path/host tricks is rejected before any fetch.
    hit = {"n": 0}
    d = m.machine_font_download_data(
        "../etc/passwd", css_fetch=lambda u: hit.__setitem__("n", 1) or "x",
        bin_fetch=lambda u: b"x")
    assert d["ok"] is False and "invalid" in d["error"] and hit["n"] == 0


def t_machine_font_download_allows_uncurated_name():
    # Any syntactically valid family (not just the catalog) is fetchable.
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            d = m.machine_font_download_data(
                "Big Shoulders Display",
                css_fetch=lambda u: "url(https://fonts.gstatic.com/x.woff2)",
                bin_fetch=lambda u: b"DATA")
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert d["ok"] is True and d["name"] == "BigShouldersDisplay.woff2"


def t_machine_font_download_no_woff2_is_error():
    d = m.machine_font_download_data(
        "Oswald", css_fetch=lambda u: "/* nothing */", bin_fetch=lambda u: b"")
    assert d["ok"] is False


def t_machine_font_delete_removes_from_library():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            m.machine_font_download_data(
                "Oswald", css_fetch=lambda u: "url(https://fonts.gstatic.com/x.woff2)",
                bin_fetch=lambda u: b"DATA")
            before = m.machine_fonts_list_data()["fonts"]
            d = m.machine_font_delete_data("Oswald.woff2")
            after = m.machine_fonts_list_data()["fonts"]
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert "Oswald.woff2" in before and d["ok"] is True
        assert "Oswald.woff2" not in after


def t_google_font_catalog_parses_metadata():
    meta = ('{"familyMetadataList":[{"family":"Oswald"},{"family":"Big Shoulders Display"},'
            '{"family":"Bad/Name"},{"family":"Roboto"}]}')
    d = m.google_font_catalog_data(fetch=lambda: meta)
    assert d["ok"] is True and d["source"] == "google"
    assert "Oswald" in d["families"] and "Big Shoulders Display" in d["families"]
    assert "Bad/Name" not in d["families"]                 # unfetchable names filtered out
    assert d["families"] == sorted(d["families"])          # sorted for the typeahead


def t_google_font_catalog_falls_back_to_curated():
    def boom():
        raise OSError("offline")
    d = m.google_font_catalog_data(fetch=boom)
    assert d["ok"] is True and d["source"] == "curated"
    assert d["families"] == list(m.ob.GOOGLE_FONTS)


def t_overlay_save_copies_referenced_library_font_into_profile():
    # Copy-on-save: a design that references a library font copies it into the
    # profile (portable export) and emits its @font-face in the generated CSS.
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            m.machine_font_download_data(
                "Oswald", css_fetch=lambda u: "url(https://fonts.gstatic.com/x.woff2)",
                bin_fetch=lambda u: b"DATA")
            w = m.overlay_layout_write_data(
                "hud", {"page": "hud",
                        "slots": {"stint": {"fontFamily": "Oswald"}}})
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert w["ok"] is True
        copied = os.path.join(td, "profiles", "demo", "overlay", "fonts", "Oswald.woff2")
        assert os.path.exists(copied)                 # copied into the profile
        assert "@font-face" in w["css"] and 'font-family: "Oswald"' in w["css"]
        assert 'url(/overlay/fonts/Oswald.woff2)' in w["css"]


def t_overlay_bg_path_present_and_absent():
    with tempfile.TemporaryDirectory() as td:
        orig = _mk_active_profile(td)
        try:
            assert m.overlay_bg_path() is None         # no Overlay.png yet
            g = os.path.join(td, "runtime", "demo", "graphics")
            os.makedirs(g)
            with open(os.path.join(g, "Overlay.png"), "wb") as fh:
                fh.write(b"\x89PNG")
            hit = m.overlay_bg_path()
        finally:
            m._env_base, m._runtime_base_dir = orig
        assert hit and hit.endswith("Overlay.png")


def t_obs_page_paths_include_overrides():
    assert m.OBS_PAGE_PATHS == ("/hud", "/hud/override.css",
                                "/splitscreen", "/splitscreen/override.css",
                                "/splitscreen/hud", "/splitscreen/hud/override.css",
                                "/intermission", "/intermission/override.css",
                                "/drivers", "/drivers/override.css",
                                "/live-timing")


def t_obs_page_paths_relay_mirror_in_sync():
    # OBS_PAGE_PATHS lives in racecast.py (the obs-refresh relay-up probe reads it); the
    # relay keeps a mirror constant only for test discoverability. Pin the two equal
    # so a future overlay page added to one can never silently drift from the other.
    spec2 = importlib.util.spec_from_file_location(
        "feeds_opp", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    feeds = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(feeds)
    assert tuple(feeds.OBS_PAGE_PATHS) == tuple(m.OBS_PAGE_PATHS)


def t_obs_ws_persist_default_on():
    # Persistent obs-websocket connections default ON; a falsey
    # RACECAST_OBS_WS_PERSIST restores connect-per-call. (#537)
    spec2 = importlib.util.spec_from_file_location(
        "feeds_persist", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    feeds = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(feeds)
    assert feeds.obs_ws_persist_enabled({}) is True
    assert feeds.obs_ws_persist_enabled({"RACECAST_OBS_WS_PERSIST": "0"}) is False


def t_relay_runtime_args_pass_the_runtime_base():
    args = m._relay_runtime_args()
    i = args.index("--runtime-base")
    assert args[i + 1] == m._runtime_base_dir(), args


def t_relay_runtime_args_adds_overlay_when_dir_exists():
    with tempfile.TemporaryDirectory() as tmp:
        od = os.path.join(tmp, "overlay"); os.makedirs(od)
        assert m._overlay_relay_args(od) == ["--overlay-dir", od]


def t_relay_runtime_args_omits_overlay_when_unresolved():
    assert m._overlay_relay_args(None) == []


def t_relay_runtime_args_keeps_future_overlay_for_first_live_save():
    with tempfile.TemporaryDirectory() as td:
        future = os.path.join(td, 'overlay')
        assert m._overlay_relay_args(future) == ['--overlay-dir', future]


def t_servable_logo_path_allows_web_images_only():
    for p in ("a/logo.png", "a/logo.JPG", "x.jpeg", "x.webp", "x.gif", "brand.svg"):
        assert m.servable_logo_path(p) == p          # web image -> passed through
    for p in ("", "profile.env", "notes.txt", "clip.mp4", "a/logo", "x.PNG.bak"):
        assert m.servable_logo_path(p) == ""          # not a web image -> blanked


def t_profile_logo_returns_active_servable_path():
    with tempfile.TemporaryDirectory() as td:
        prof = os.path.join(td, "profiles")
        os.makedirs(os.path.join(prof, "demo"))
        open(os.path.join(td, ".env.example"), "w").close()
        with open(os.path.join(prof, "demo", "profile.env"), "w") as fh:
            fh.write("NAME=Demo\nLOGO=logo.svg\n")
        logo = os.path.join(prof, "demo", "logo.svg")
        with open(logo, "wb") as fh:
            fh.write(b"<svg/>")
        os.makedirs(os.path.join(td, "runtime"))
        with open(os.path.join(td, "runtime", "active-profile"), "w") as fh:
            fh.write("demo\n")
        orig_b, orig_r = m._env_base, m._runtime_base_dir
        m._env_base = lambda *a, **k: td
        m._runtime_base_dir = lambda: os.path.join(td, "runtime")
        try:
            got = m.profile_logo()
            os.remove(logo)                # file gone -> None
            gone = m.profile_logo()
        finally:
            m._env_base, m._runtime_base_dir = orig_b, orig_r
        assert got == logo
        assert gone is None


def t_route_backup():
    assert m.route(["backup", "list"]) == {"kind": "backup", "rest": ["list"]}
    assert m.route(["backup", "create", "Winter"]) == {"kind": "backup", "rest": ["create", "Winter"]}


def _raises(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("expected ValueError")


def t_solo_event_refuses_the_qualifying_start_before_anything_runs():
    from unittest.mock import patch
    ran = []
    for call in (lambda: m.event_start(["--qualifying"]),):
        with patch.object(m, "_profile_is_solo", return_value=True), \
                patch.object(m, "_relay_start_signals", side_effect=lambda: ran.append("start")), \
                patch.object(m, "_relay_fetch_json", side_effect=lambda *a, **k: ran.append("fetch")):
            try:
                call()
                raise AssertionError("expected SystemExit")
            except SystemExit as exc:
                assert "Director Panel" in str(exc.code), f"the message names where to switch: {exc.code}"
    assert ran == [], f"nothing ran before the refusal: {ran}"


def t_event_start_gate_blocks_without_force():
    # A static-precondition FAIL aborts bring-up (exit 1) BEFORE any service is
    # launched, when --force is absent.
    ev = m._event_modules()[0]
    orig = m._event_gate_results
    m._event_gate_results = lambda e, p: [ev.Result(ev.FAIL, ".env", "missing RACECAST_SHEET_ID")]
    try:
        try:
            m.event_start([])
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert e.code == 1
    finally:
        m._event_gate_results = orig


def t_event_start_force_skips_gate():
    # --force bypasses the gate even with a FAIL present: event_start proceeds to
    # step 1 (_tailscale_connect), which we stub to prove the gate was skipped.
    ev = m._event_modules()[0]
    orig_gate, orig_ts = m._event_gate_results, m._tailscale_connect

    class _Reached(Exception):
        pass

    m._event_gate_results = lambda e, p: [ev.Result(ev.FAIL, ".env", "x")]
    def _boom(_ev):
        raise _Reached()
    m._tailscale_connect = _boom
    try:
        try:
            m.event_start(["--force"])
            raise AssertionError("expected to reach _tailscale_connect")
        except _Reached:
            pass                                # got past the gate
        except SystemExit:
            raise AssertionError("--force should have skipped the gate") from None
    finally:
        m._event_gate_results, m._tailscale_connect = orig_gate, orig_ts


def t_takeover_plan_relay_reachable_race():
    st = {"live": {"feed": "A", "stint": 5, "mode": "race"}}
    p = m.takeover_plan(st)
    assert p == {"stint": 5, "qualifying": False, "source": "relay"}


def t_takeover_plan_relay_reachable_qualifying():
    st = {"live": {"feed": "A", "stint": 1, "mode": "qualifying"}}
    assert m.takeover_plan(st)["qualifying"] is True


def t_takeover_plan_override_beats_relay():
    st = {"live": {"feed": "A", "stint": 5, "mode": "race"}}
    p = m.takeover_plan(st, stint_override=8)
    assert p == {"stint": 8, "qualifying": False, "source": "override"}


def t_takeover_plan_qualifying_flag_forces_mode():
    st = {"live": {"feed": "A", "stint": 5, "mode": "race"}}
    assert m.takeover_plan(st, qualifying_flag=True)["qualifying"] is True
    # override + flag
    assert m.takeover_plan(None, stint_override=3, qualifying_flag=True) == {
        "stint": 3, "qualifying": True, "source": "override"}


def t_takeover_plan_unreachable_no_override_is_sheet_none():
    assert m.takeover_plan(None) == {"stint": None, "qualifying": False, "source": "sheet"}
    # a status dict from an older relay without a live block also yields None
    assert m.takeover_plan({"feeds": {}})["stint"] is None


def t_league_guard():
    # same league -> allowed
    assert m.league_guard("SHEET1", "SHEET1", force=False) is None
    # mismatch -> blocked with a message naming both
    msg = m.league_guard("SHEETA", "SHEETB", force=False)
    assert msg and "SHEETA" in msg and "SHEETB" in msg
    # --force overrides
    assert m.league_guard("SHEETA", "SHEETB", force=True) is None
    # unknown id (older relay / unset) -> cannot verify, allow
    assert m.league_guard(None, "SHEETB", force=False) is None
    assert m.league_guard("SHEETA", "", force=False) is None


def t_event_takeover_routing():
    r = m.route(["event", "takeover", "100.64.1.2", "--stint", "5"])
    assert r["verb"] == "takeover" and r["rest"] == ["100.64.1.2", "--stint", "5"]


def _with_env(**kv):
    """Set env keys (None deletes), return a restore callable."""
    saved = dict(os.environ)
    for k, v in kv.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return lambda: (os.environ.clear(), os.environ.update(saved))


def _refuse_network(*a, **k):
    raise OSError("no network in tests")


def _event_start_tripwire(a, **kw):
    raise AssertionError("event_start must not run in this test")


@contextlib.contextmanager
def _takeover_sandbox(**overrides):
    """Run event_takeover hermetically: every runtime file it writes (chat, console
    versions, cues, health DB, event title) goes to a temp dir, every network and
    relay call is refused or a no-op, the checkout's active profile is not applied
    over the test's env, and event_start trips unless a test replaces it. Without
    this, a checkout with a real league active loses its chat, console versions
    and event title to the test, and an abort path that failed to fire would bring
    the real event stack up. Pass a test's fakes as keyword overrides. Yields the
    temp dir."""
    with tempfile.TemporaryDirectory() as d:
        patches = {
            "_apply_active_profile_env": lambda: None,
            "_chat_path": lambda: os.path.join(d, "chat.json"),
            "_console_versions_path": lambda: os.path.join(d, "console-versions.json"),
            "_cues_path": lambda: os.path.join(d, "cues.json"),
            "_health_db_path": lambda: os.path.join(d, "health.db"),
            "_event_title_path": lambda: os.path.join(d, "event.json"),
            "_chat_reload_if_running": lambda: None,
            "_cues_reload_if_running": lambda: None,
            "chat_cmd": lambda rest: None,
            "console_cmd": lambda rest: None,
            "_relay_fetch_json": _refuse_network,
            "_takeover_get": _refuse_network,
            "_takeover_get_text": _refuse_network,
            "_announce_takeover": lambda status, plan, a_title: None,
            "event_start": _event_start_tripwire,
        }
        patches.update(overrides)
        saved = {name: getattr(m, name) for name in patches}
        saved_open = m.http_util.open_url
        try:
            for name, fake in patches.items():
                setattr(m, name, fake)
            m.http_util.open_url = _refuse_network
            yield d
        finally:
            for name, orig in saved.items():
                setattr(m, name, orig)
            m.http_util.open_url = saved_open


def t_event_takeover_blocks_league_mismatch():
    restore = _with_env(RACECAST_SHEET_ID="SHEET_B")
    try:
        with _takeover_sandbox(_relay_fetch_json=lambda url, timeout=3: {
                "league": {"sheet_id": "SHEET_A"},
                "live": {"feed": "A", "stint": 3, "mode": "race"}}):
            try:
                m.event_takeover(["100.64.1.2"])
                raise AssertionError("expected SystemExit")
            except SystemExit as e:
                assert "league mismatch" in str(e.code)
    finally:
        restore()


def t_event_takeover_unreachable_without_stint_errors():
    restore = _with_env(RACECAST_SHEET_ID=None, RACECAST_SHEET_PUSH_URL="x")
    try:
        with _takeover_sandbox():                  # /status refused -> unreachable
            try:
                m.event_takeover(["100.64.1.2"])
                raise AssertionError("expected SystemExit")
            except SystemExit as e:
                assert "--stint" in str(e.code)
    finally:
        restore()


def t_event_takeover_of_an_unreachable_producer_starts_at_the_given_stint():
    restore = _with_env(RACECAST_SHEET_ID="S", RACECAST_SHEET_PUSH_URL="https://push",
                        RACECAST_CONSOLE_SECRET="S")
    got = []
    try:
        for args in (["100.64.1.2", "--stint", "5"],
                     ["producer-a.example.ts.net", "--funnel", "--stint", "5"]):
            with _takeover_sandbox(event_start=lambda a, **kw: got.append(a)):   # every call to A is refused
                m.event_takeover(args)
    finally:
        restore()
    assert got == [["--stint", "5"], ["--stint", "5"]], \
        f"A is gone, which is what a takeover is for: B starts at the stint it was given: {got}"


def t_event_takeover_success_calls_event_start():
    restore = _with_env(RACECAST_SHEET_ID="S", RACECAST_SHEET_PUSH_URL="https://push")
    captured = {}
    try:
        with _takeover_sandbox(
                _relay_fetch_json=lambda url, timeout=3: {
                    "league": {"sheet_id": "S"},
                    "live": {"feed": "B", "stint": 7, "mode": "race"}},
                event_start=lambda a, **kw: captured.update(args=a, kw=kw)):
            m.event_takeover(["100.64.1.2"])
    finally:
        restore()
    assert captured["args"] == ["--stint", "7"]
    # a takeover must NOT reset the report session window (continuity on B)
    assert captured["kw"].get("_new_session") is False, captured["kw"]


def t_is_continuation_start():
    # a fresh event start (no flags) begins a new report session
    assert m._is_continuation_start([]) is False
    assert m._is_continuation_start(["--force", "--title", "GP"]) is False
    # a mid-event bring-up (--stint / --part, both spellings) continues it
    assert m._is_continuation_start(["--stint", "7"]) is True
    assert m._is_continuation_start(["--stint=7"]) is True
    assert m._is_continuation_start(["--part", "2"]) is True
    assert m._is_continuation_start(["--part=2"]) is True


def t_event_takeover_qualifying_and_override_forwarded():
    restore = _with_env(RACECAST_SHEET_ID="S", RACECAST_SHEET_PUSH_URL="https://push")
    captured = {}
    try:
        with _takeover_sandbox(
                _relay_fetch_json=lambda url, timeout=3: {
                    "league": {"sheet_id": "S"},
                    "live": {"feed": "A", "stint": 2, "mode": "race"}},
                event_start=lambda a, **kw: captured.__setitem__("args", a)):
            m.event_takeover(["100.64.1.2", "--stint", "9", "--qualifying"])
    finally:
        restore()
    assert captured["args"] == ["--stint", "9", "--qualifying"]   # override wins, mode forced


def t_event_takeover_keeps_producer_as_driver_telemetry_choice():
    restore = _with_env(RACECAST_SHEET_ID="S", RACECAST_SHEET_PUSH_URL="https://push")
    got = []
    try:
        for a_on in (True, False):
            with _takeover_sandbox(
                    _relay_fetch_json=lambda url, timeout=3, on=a_on: {
                        "league": {"sheet_id": "S"}, "driver_telemetry": on,
                        "live": {"feed": "A", "stint": 2, "mode": "race"}},
                    event_start=lambda a, **kw: got.append(a)):
                m.event_takeover(["100.64.1.2"])
    finally:
        restore()
    assert got == [["--stint", "2", "--driver-telemetry", "on"], ["--stint", "2", "--driver-telemetry", "off"]], \
        f"B runs the event with A's driver telemetry choice: {got}"


def t_event_takeover_pulls_event_title():
    # Takeover adopts producer A's on-air event title (#207), persisting it to
    # event.json BEFORE bring-up so the new relay loads it (mirrors the chat pull).
    restore = _with_env(RACECAST_SHEET_ID="S", RACECAST_SHEET_PUSH_URL="https://push")
    try:
        with _takeover_sandbox(
                _relay_fetch_json=lambda url, timeout=3: {
                    "league": {"sheet_id": "S"},
                    "live": {"feed": "A", "stint": 3, "mode": "race"},
                    "event_title": "GTEC - Round 4 - Nürburgring"},
                event_start=lambda a, **kw: None) as d:
            m.event_takeover(["100.64.1.2"])
            with open(os.path.join(d, "event.json"), encoding="utf-8") as fh:
                assert json.load(fh) == {"title": "GTEC - Round 4 - Nürburgring"}
    finally:
        restore()


def t_funnel_takeover_base_builds_console_url():
    assert m._funnel_takeover_base("producer-a.example.ts.net") == \
        "https://producer-a.example.ts.net/console/takeover"
    assert m._funnel_takeover_base("https://producer-a.example.ts.net/console") == \
        "https://producer-a.example.ts.net/console/takeover"
    assert m._funnel_takeover_base("http://producer-a.example.ts.net/") == \
        "https://producer-a.example.ts.net/console/takeover"


def t_event_takeover_funnel_requires_secret():
    # --funnel with no CONSOLE_SECRET in the active profile -> clear abort. The
    # sandbox keeps the checkout's active profile (and its real secret) out, which
    # would otherwise skip the abort and run the real bring-up.
    restore = _with_env(RACECAST_CONSOLE_SECRET="", RACECAST_SHEET_ID="L1")
    try:
        with _takeover_sandbox():
            try:
                m.event_takeover(["producer-a.example.ts.net", "--funnel", "--stint", "3"])
                raise AssertionError("expected SystemExit")
            except SystemExit as e:
                msg = str(e.code).lower() if e.code else ""
                assert "secret" in msg or "console_secret" in msg
    finally:
        restore()


def _takeover_http_error(code, reason):
    import urllib.error
    def fake_get(url, secret=None, timeout=5):
        raise urllib.error.HTTPError(url, code, reason, {}, None)
    return fake_get


def t_event_takeover_funnel_auth_rejected_aborts():
    # A 403/401 from the funnel endpoint means a bad or missing secret, so abort
    # rather than silently falling back the way a network failure does.
    restore = _with_env(RACECAST_CONSOLE_SECRET="S", RACECAST_SHEET_ID="L1")
    try:
        with _takeover_sandbox(_takeover_get=_takeover_http_error(403, "forbidden")):
            try:
                m.event_takeover(["producer-a.example.ts.net", "--funnel", "--stint", "3"])
                raise AssertionError("expected SystemExit")
            except SystemExit as e:
                msg = str(e.code).lower() if e.code else ""
                assert "secret" in msg or "rejected" in msg
    finally:
        restore()


def t_event_takeover_funnel_401_blames_old_relay_not_secret():
    # A 401 (not 403) means A is an OLDER relay that still requires a console
    # token, so the abort message must NOT blame the secret.
    restore = _with_env(RACECAST_CONSOLE_SECRET="S", RACECAST_SHEET_ID="L1")
    try:
        with _takeover_sandbox(_takeover_get=_takeover_http_error(401, "unauthorized")):
            try:
                m.event_takeover(["producer-a.example.ts.net", "--funnel", "--stint", "3"])
                raise AssertionError("expected SystemExit")
            except SystemExit as e:
                msg = str(e.code).lower() if e.code else ""
                assert "401" in msg, msg
                assert "older" in msg or "update" in msg, msg
                assert "console_secret" not in msg, msg   # must NOT misattribute to the secret
    finally:
        restore()


def t_event_takeover_funnel_success_calls_event_start():
    seen = {}
    def fake_get(url, secret=None, timeout=5):
        seen.setdefault("urls", []).append(url)
        seen["secret"] = secret
        if url.endswith("/status"):
            return {"live": {"feed": "A", "stint": 3, "mode": "race"},
                    "league": {"sheet_id": "L1"}, "event_title": "", "timer": None}
        if url.endswith("/chat"):
            return {"messages": []}
        if url.endswith("/versions"):
            return {"versions": {}}
        return {}
    restore = _with_env(RACECAST_CONSOLE_SECRET="S", RACECAST_SHEET_ID="L1",
                        RACECAST_SHEET_PUSH_URL="https://push")
    es = {}
    try:
        with _takeover_sandbox(_takeover_get=fake_get,
                               event_start=lambda a, **kw: es.update(args=a)):
            m.event_takeover(["producer-a.example.ts.net", "--funnel"])
    finally:
        restore()
    assert es.get("args") == ["--stint", "3"], es           # derived from A's live.stint
    assert all(u.startswith("https://producer-a.example.ts.net/console/takeover")
               for u in seen["urls"])
    assert seen["secret"] == "S"                            # step-up header sent


def t_takeover_sandbox_keeps_runtime_files_out_of_the_checkout():
    # Every file event_takeover writes must land in the sandbox's temp dir.
    restore = _with_env(RACECAST_CONSOLE_SECRET="S", RACECAST_SHEET_ID="L1",
                        RACECAST_SHEET_PUSH_URL="https://push")
    def fake_get(url, secret=None, timeout=5):
        if url.endswith("/status"):
            return {"live": {"feed": "A", "stint": 3, "mode": "race"},
                    "league": {"sheet_id": "L1"}, "event_title": "T", "timer": None}
        return {"messages": []} if url.endswith("/chat") else {"versions": {}}
    try:
        with _takeover_sandbox(_takeover_get=fake_get,
                               event_start=lambda a, **kw: None) as d:
            for name in ("_chat_path", "_console_versions_path", "_cues_path",
                         "_health_db_path", "_event_title_path"):
                assert getattr(m, name)().startswith(d), name
            m.event_takeover(["producer-a.example.ts.net", "--funnel"])
            assert os.path.exists(os.path.join(d, "event.json"))
    finally:
        restore()


def t_chat_routing():
    # verb is passed through in rest; route() does not validate it (chat_cmd does)
    assert m.route(["chat", "clear"]) == {"kind": "chat", "rest": ["clear"]}
    assert m.route(["chat", "export", "--out", "/tmp/x.json"]) == {
        "kind": "chat", "rest": ["export", "--out", "/tmp/x.json"]}
    assert m.route(["chat", "pull", "100.64.1.2"]) == {
        "kind": "chat", "rest": ["pull", "100.64.1.2"]}
    # bare "chat" (no verb) routes correctly; chat_cmd handles the usage error
    assert m.route(["chat"]) == {"kind": "chat", "rest": []}


def t_discord_routing():
    # verb is passed through in rest; route() does not validate it (discord_cmd does)
    assert m.route(["discord", "join"]) == {"kind": "discord", "rest": ["join"]}
    assert m.route(["discord", "leave"]) == {"kind": "discord", "rest": ["leave"]}
    assert m.route(["discord", "status"]) == {"kind": "discord", "rest": ["status"]}
    # bare "discord" (no verb) routes correctly; discord_cmd defaults to "status"
    assert m.route(["discord"]) == {"kind": "discord", "rest": []}


def t_discord_voice_target_sheet_failure_falls_back_to_env():
    # Any Sheet-fetch failure (network, 4xx, bad CSV) must be swallowed and never
    # propagate; the env RACECAST_DISCORD_VOICE_URL is the fallback target.
    import http_util as _hu
    saved = dict(os.environ)
    orig_get_bytes = _hu.get_bytes

    def boom(*a, **k):
        raise OSError("no net")

    try:
        os.environ["RACECAST_SHEET_ID"] = "SOME_SHEET_ID"
        os.environ["RACECAST_DISCORD_VOICE_URL"] = "https://discord.com/channels/9/8"
        _hu.get_bytes = boom
        assert m._discord_voice_target() == ("9", "8")
    finally:
        _hu.get_bytes = orig_get_bytes
        os.environ.clear(); os.environ.update(saved)


def t_discord_cmd_join_uses_resolved_target():
    orig_client, orig_target = m._discord_voice_client, m._discord_voice_target
    calls = {}

    class _FakeClient:
        def join(self, guild, channel):
            calls["join"] = (guild, channel)
            return True, "joined #general"

    m._discord_voice_client = _FakeClient
    m._discord_voice_target = lambda: ("111", "222")
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.discord_cmd(["join"])
        assert calls["join"] == ("111", "222")
        assert rc == 0
        assert "joined #general" in buf.getvalue()
    finally:
        m._discord_voice_client, m._discord_voice_target = orig_client, orig_target


def t_discord_cmd_join_without_target_exits():
    orig_client, orig_target = m._discord_voice_client, m._discord_voice_target
    m._discord_voice_client = object   # never reaches .join()
    m._discord_voice_target = lambda: None
    try:
        try:
            m.discord_cmd(["join"])
            raise AssertionError("expected SystemExit")
        except SystemExit as e:
            assert "no voice channel configured" in str(e.code)
    finally:
        m._discord_voice_client, m._discord_voice_target = orig_client, orig_target


def t_discord_cmd_leave_does_not_resolve_target():
    orig_client, orig_target = m._discord_voice_client, m._discord_voice_target
    calls = {}

    class _FakeClient:
        def leave(self):
            calls["left"] = True
            return True, "left the voice channel"

    m._discord_voice_client = _FakeClient
    def _boom():
        raise AssertionError("leave must not resolve a voice target")
    m._discord_voice_target = _boom
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.discord_cmd(["leave"])
        assert calls.get("left") is True
        assert rc == 0
        assert "left the voice channel" in buf.getvalue()
    finally:
        m._discord_voice_client, m._discord_voice_target = orig_client, orig_target


def t_discord_cmd_leave_failure_returns_nonzero():
    orig_client = m._discord_voice_client

    class _FakeClient:
        def leave(self):
            return False, "Discord not running"

    m._discord_voice_client = _FakeClient
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            rc = m.discord_cmd(["leave"])
        assert rc == 1
    finally:
        m._discord_voice_client = orig_client


def t_discord_cmd_status_reports_configured_target():
    orig_client, orig_target = m._discord_voice_client, m._discord_voice_target
    m._discord_voice_client = object
    m._discord_voice_target = lambda: ("111", "222")
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.discord_cmd(["status"])
        assert rc == 0
        assert "111#222" in buf.getvalue()
    finally:
        m._discord_voice_client, m._discord_voice_target = orig_client, orig_target


def t_discord_cmd_status_reports_none_configured():
    orig_client, orig_target = m._discord_voice_client, m._discord_voice_target
    m._discord_voice_client = object
    m._discord_voice_target = lambda: None
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.discord_cmd(["status"])
        assert rc == 0
        assert "none configured" in buf.getvalue()
    finally:
        m._discord_voice_client, m._discord_voice_target = orig_client, orig_target


def t_discord_cmd_unknown_verb_prints_usage():
    try:
        m.discord_cmd(["bogus"])
        raise AssertionError("expected SystemExit")
    except SystemExit as e:
        assert str(e.code) == "usage: racecast discord {join|leave|status}"


def t_discord_cmd_requires_client_credentials():
    # join/leave build the client and require creds; status does NOT (it is read-only).
    restore = _with_env(RACECAST_DISCORD_CLIENT_ID=None, RACECAST_DISCORD_CLIENT_SECRET=None)
    try:
        for verb in ("join", "leave"):
            try:
                m.discord_cmd([verb])
                raise AssertionError("expected SystemExit for " + verb)
            except SystemExit as e:
                assert "DISCORD_CLIENT_ID/SECRET" in str(e.code)
    finally:
        restore()


def t_discord_cmd_status_without_credentials_is_readonly():
    # status must never require creds or sys.exit; it reports the target and a
    # note that the Discord app is not configured.
    orig_target = m._discord_voice_target
    m._discord_voice_target = lambda: None
    restore = _with_env(RACECAST_DISCORD_CLIENT_ID=None, RACECAST_DISCORD_CLIENT_SECRET=None)
    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = m.discord_cmd(["status"])
        assert rc == 0
        assert "no DISCORD_CLIENT_ID/SECRET" in buf.getvalue()
    finally:
        m._discord_voice_target = orig_target
        restore()


def t_main_dispatches_discord_join_leave_status():
    orig = m.discord_cmd
    captured = {}
    m.discord_cmd = lambda rest: captured.setdefault("rest", rest)
    unboot = _no_bootstrap()
    try:
        for verb in ("join", "leave", "status"):
            captured.clear()
            m.main(["discord", verb])
            assert captured["rest"] == [verb]
    finally:
        unboot()
        m.discord_cmd = orig


def t_set_env_key_preserves_other_keys():
    """_set_env_key must NOT drop other keys or comments: passing a single pair to
    the full-set _write_env_file wipes everything else."""
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "profile.env")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("# header comment\nNAME=Demo\nSHEET_ID=abc123\n"
                     "SHEET_PUSH_URL=https://x/exec\n")
        res = m._set_env_key(p, "CONSOLE_SECRET", "deadbeef")
        assert res.get("ok"), res
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
        got = m.parse_env_text(text)
        assert got["NAME"] == "Demo"
        assert got["SHEET_ID"] == "abc123"            # NOT wiped
        assert got["SHEET_PUSH_URL"] == "https://x/exec"
        assert got["CONSOLE_SECRET"] == "deadbeef"    # added
        assert "# header comment" in text             # comments preserved
        # updating an existing key keeps the others too
        m._set_env_key(p, "SHEET_ID", "newid")
        with open(p, encoding="utf-8") as fh:
            got = m.parse_env_text(fh.read())
        assert got["SHEET_ID"] == "newid" and got["NAME"] == "Demo"
        assert got["CONSOLE_SECRET"] == "deadbeef"


def t_route_cockpit():
    assert m.route(["console", "token", "revoke", "Alpha"]) == {
        "kind": "console", "rest": ["token", "revoke", "Alpha"]}
    # `links` is a top-level command and `funnel` no longer exists, so like the
    # removed enable/disable verbs both are rejected at route() time. (#216)
    for bad in (["console"], ["console", "bogus"], ["console", "enable"],
                ["console", "disable"], ["console", "funnel", "on"],
                ["console", "links"]):
        try:
            m.route(bad)
            raise AssertionError(bad)
        except ValueError:
            pass


def t_route_links():
    assert m.route(["links"]) == {"kind": "links", "rest": []}
    assert m.route(["links", "--post"]) == {"kind": "links", "rest": ["--post"]}


def t_links_roster_union():
    # People = Schedule ∪ Crew, deduped by streamer_key (== asset_key), schedule
    # first. A crew-only director joins the list; a person in both appears once.
    orig_sched = m._console_roster
    orig_crew = m._crew_roster
    try:
        m._console_roster = lambda: ["Alice", "Bob"]          # schedule (streamers)
        m._crew_roster = lambda: ["Bob", "Dana the Director"]  # crew tab
        assert m._links_roster() == ["Alice", "Bob", "Dana the Director"]
    finally:
        m._console_roster = orig_sched
        m._crew_roster = orig_crew


def t_links_cmd_prints_share_url_and_redirect_uri():
    # links_cmd must print a bare share URL and OAuth redirect URI after the
    # per-person link list.
    orig_roster = m._links_roster
    orig_magic = m._tailscale_magicdns
    orig_ip = m._tailscale_ip
    orig_secret = m._ensure_active_console_secret
    orig_versions = m.cpadm.load_versions
    orig_apply = m._apply_active_profile_env
    orig_versions_path = m._console_versions_path
    try:
        m._links_roster = lambda: ["Alice"]
        m._tailscale_magicdns = lambda: "my-host.ts.net"
        m._tailscale_ip = lambda: "100.64.0.1"
        m._ensure_active_console_secret = lambda: "testsecret"
        m.cpadm.load_versions = lambda p: {}
        m._apply_active_profile_env = lambda: None
        m._console_versions_path = lambda: "/tmp/versions.json"
        buf = io.StringIO()
        old_stdout = sys.stdout
        sys.stdout = buf
        try:
            m.links_cmd([])
        finally:
            sys.stdout = old_stdout
        out = buf.getvalue()
        assert "/console/oauth/callback" in out, out
        assert "/console" in out, out
    finally:
        m._links_roster = orig_roster
        m._tailscale_magicdns = orig_magic
        m._tailscale_ip = orig_ip
        m._ensure_active_console_secret = orig_secret
        m.cpadm.load_versions = orig_versions
        m._apply_active_profile_env = orig_apply
        m._console_versions_path = orig_versions_path


def t_route_funnel():
    assert m.route(["funnel", "on"]) == {"kind": "funnel", "rest": ["on"]}
    assert m.route(["funnel", "off"]) == {"kind": "funnel", "rest": ["off"]}
    # Validation of on|off happens in funnel_cmd, not route(): route stays a
    # pure pass-through for the funnel command (like chat/profile).
    assert m.route(["funnel"]) == {"kind": "funnel", "rest": []}


def t_funnel_auto_enabled_gate():
    # _funnel_auto_enabled gates `event start` auto-bringup. The Funnel is now
    # OPT-OUT: it auto-enables by default and only stays down when the machine
    # flag RACECAST_FUNNEL (legacy RACECAST_COCKPIT_FUNNEL) is explicitly falsey
    # (false/0/no/off). It still requires a usable cockpit. The gate reads
    # console_status_data(), whose real shape is {ok, has_secret, ...} with NO
    # "enabled" key; a gate on st["enabled"] makes the whole auto-enable path dead.
    # (#216)
    orig_env_file = m._env_file
    orig_status = m.console_status_data
    try:
        with tempfile.TemporaryDirectory() as d:
            epath = os.path.join(d, ".env")
            m._env_file = lambda: epath
            usable = {"ok": True, "has_secret": True}
            m.console_status_data = lambda: usable

            # Flag absent entirely (empty .env) + usable console -> True
            # (opt-out default).
            with open(epath, "w", encoding="utf-8") as fh:
                fh.write("")
            assert m._funnel_auto_enabled() is True

            # No .env file at all + usable console -> True (same opt-out default).
            os.remove(epath)
            assert m._funnel_auto_enabled() is True

            # Empty value -> True (treated as absent, not a falsey override).
            with open(epath, "w", encoding="utf-8") as fh:
                fh.write("RACECAST_FUNNEL=\n")
            assert m._funnel_auto_enabled() is True

            # Explicit truthy flag -> True.
            with open(epath, "w", encoding="utf-8") as fh:
                fh.write("RACECAST_FUNNEL=true\n")
            assert m._funnel_auto_enabled() is True

            # Every falsey form explicitly opts OUT -> False.
            for falsey in ("false", "0", "no", "off", "FALSE", "Off"):
                with open(epath, "w", encoding="utf-8") as fh:
                    fh.write("RACECAST_FUNNEL=%s\n" % falsey)
                assert m._funnel_auto_enabled() is False, falsey

            # Legacy env name still honored as the opt-out lever.
            with open(epath, "w", encoding="utf-8") as fh:
                fh.write("RACECAST_COCKPIT_FUNNEL=off\n")
            assert m._funnel_auto_enabled() is False

            # Default-on but console not usable (no secret) -> False.
            with open(epath, "w", encoding="utf-8") as fh:
                fh.write("")
            m.console_status_data = lambda: {"ok": True, "has_secret": False}
            assert m._funnel_auto_enabled() is False
    finally:
        m._env_file = orig_env_file
        m.console_status_data = orig_status


def t_cookies_twitch_routing():
    # "twitch" as the first token selects the Twitch export
    args = m._cookies_oneshot_args(["twitch", "firefox"])
    assert "--platform" in args and args[args.index("--platform") + 1] == "twitch"
    assert "firefox" in args
    # no leading "twitch" -> YouTube flow unchanged (no --platform injected)
    args2 = m._cookies_oneshot_args(["firefox"])
    assert "--platform" not in args2 and "firefox" in args2
    assert m._cookies_oneshot_args([]) == [], "empty list is unchanged"


def t_freeport_route():
    assert m.route(["freeport"]) == {"kind": "freeport", "rest": []}
    assert m.route(["freeport", "53001", "--force"]) == \
        {"kind": "freeport", "rest": ["53001", "--force"]}


def t_freeport_parse_args_defaults_and_flags():
    assert m.parse_freeport_args([]) == ([53001, 53002, 53003], False)
    assert m.parse_freeport_args(["53001"]) == ([53001], False)
    assert m.parse_freeport_args(["53002", "--force"]) == ([53002], True)
    assert m.parse_freeport_args(["-f", "53003"]) == ([53003], True)


def t_freeport_parse_args_rejects_bad_tokens():
    _raises(lambda: m.parse_freeport_args(["nope"]))
    _raises(lambda: m.parse_freeport_args(["70000"]))      # out of range
    _raises(lambda: m.parse_freeport_args(["--what"]))


def t_freeport_owner_running_relay_owns_feed_and_control_ports():
    assert m.freeport_owner(53001, relay_alive=True, static_alive_ports=set()) == "relay"
    assert m.freeport_owner(m.RELAY_PORT, relay_alive=True, static_alive_ports=set()) == "relay"
    # relay down -> not owned by the relay
    assert m.freeport_owner(53001, relay_alive=False, static_alive_ports=set()) is None


def t_freeport_owner_static_feed():
    assert m.freeport_owner(53002, relay_alive=False, static_alive_ports={53002}) == "streams"
    assert m.freeport_owner(53003, relay_alive=False, static_alive_ports={53002}) is None


def t_overlay_asset_serve_resolves_and_guards():
    # The builder canvas previews bundled HUD flags/brands offline (no relay).
    flag = m.overlay_asset_serve("flags", "belgium")
    assert flag and os.path.exists(flag[0]) and flag[1] == "image/svg+xml"
    brand = m.overlay_asset_serve("brands", "bmw")
    assert brand and os.path.exists(brand[0]) and brand[1] == "image/png"
    # strict key + subdir whitelist -> traversal / unknown sub / missing -> None
    assert m.overlay_asset_serve("flags", "../config") is None
    assert m.overlay_asset_serve("evil", "bmw") is None
    assert m.overlay_asset_serve("brands", "definitely-not-a-brand") is None
    assert m.overlay_asset_serve("flags", "Bel/gium") is None


def t_route_speedtest_is_oneshot():
    assert m.route(["speedtest"]) == {"kind": "oneshot", "command": "speedtest", "rest": []}
    assert m.route(["speedtest", "--json"]) == \
        {"kind": "oneshot", "command": "speedtest", "rest": ["--json"]}


def t_speedtest_is_a_runtime_dir_oneshot():
    # It must receive --runtime-dir <base> so history lands at the machine-level runtime.
    assert "speedtest" in m.RUNTIME_DIR_ONESHOTS
    assert m.ONESHOT_MAP["speedtest"] == "scripts/speedtest.py"


def t_speedtest_op_registered():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "ui"))
    import ui_ops
    assert ui_ops.OPS["speedtest"] == ["speedtest"]


def t_speedtest_data_shape():
    d = tempfile.mkdtemp()
    # seed one record through the speedtest module the provider reads
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src", "scripts"))
    import speedtest as st
    st.append_record({"ts": 1, "download_mbps": 50.0, "upload_mbps": 20.0,
                      "ping_ms": 9.0, "jitter_ms": 1.0, "packet_loss": 0.0,
                      "server": "S", "isp": "I", "result_url": None}, d)
    out = m.speedtest_data(base_dir=d)
    assert out["ok"] is True
    assert out["latest"]["download_mbps"] == 50.0
    assert len(out["history"]) == 1
    # thresholds travel with the response so the UI badge can't drift from them
    assert out["thresholds"] == {"min_down": 25.0, "min_up": 10.0,
                                 "rec_down": 50.0, "rec_up": 20.0}


def t_companion_cmds_linux_uses_systemd_when_unit_present():
    import companion_linux as cl
    orig_platform = m.sys.platform
    orig_detect = cl.detect_unit
    try:
        m.sys.platform = "linux"
        cl.detect_unit = lambda *a, **k: "companion"
        cmds = m._companion_cmds(m._companion())
        assert cmds["running"] == ["systemctl", "is-active", "companion"]
    finally:
        m.sys.platform = orig_platform
        cl.detect_unit = orig_detect


def t_companion_cmds_linux_none_without_unit():
    import companion_linux as cl
    orig_platform = m.sys.platform
    orig_detect = cl.detect_unit
    try:
        m.sys.platform = "linux"
        cl.detect_unit = lambda *a, **k: None
        assert m._companion_cmds(m._companion()) is None
    finally:
        m.sys.platform = orig_platform
        cl.detect_unit = orig_detect


def t_unsupported_msg_linux_is_no_service_wording():
    orig = m.sys.platform
    try:
        m.sys.platform = "linux"
        msg = m._companion_unsupported_msg()
        assert "no companion.service" in msg.lower()
    finally:
        m.sys.platform = orig


def _linux_companion_env(detect="companion", ts="100.64.1.2", run_calls=None):
    """Monkeypatch racecast for the Linux companion_start/stop branch. Returns
    (teardown, cl). `run_calls` collects argv passed to subprocess.run."""
    import companion_linux as cl
    saved = {
        "platform": m.sys.platform, "detect": cl.detect_unit,
        "ts": m._tailscale_ip, "run": m.subprocess.run,
        "running": m._companion_running,
    }
    m.sys.platform = "linux"
    cl.detect_unit = lambda *a, **k: detect
    m._tailscale_ip = lambda: ts
    m._companion_running = lambda cc: False

    class P:
        returncode = 0
    def fake_run(argv, **kw):
        if run_calls is not None:
            run_calls.append(argv)
        return P()
    m.subprocess.run = fake_run

    def teardown():
        m.sys.platform = saved["platform"]
        cl.detect_unit = saved["detect"]
        m._tailscale_ip = saved["ts"]
        m.subprocess.run = saved["run"]
        m._companion_running = saved["running"]
    return teardown, cl


def t_companion_start_linux_calls_helper_with_tailscale_ip():
    calls = []
    teardown, cl = _linux_companion_env(ts="100.64.1.2", run_calls=calls)
    orig_exists = m.os.path.exists
    try:
        m.os.path.exists = lambda p: True   # helper present (enable-control done)
        m.companion_start(["auto"])
    finally:
        m.os.path.exists = orig_exists
        teardown()
    assert ["sudo", "-n", cl.HELPER_PATH, "100.64.1.2"] in calls


def t_companion_start_linux_falls_back_to_localhost_without_tailscale():
    calls = []
    teardown, cl = _linux_companion_env(ts=None, run_calls=calls)
    orig_exists = m.os.path.exists
    try:
        m.os.path.exists = lambda p: True
        m.companion_start(["auto"])
    finally:
        m.os.path.exists = orig_exists
        teardown()
    assert ["sudo", "-n", cl.HELPER_PATH, "127.0.0.1"] in calls


def t_companion_start_linux_guides_when_not_enabled():
    calls = []
    teardown, cl = _linux_companion_env(run_calls=calls)
    orig_exists = m.os.path.exists
    raised = False
    try:
        m.os.path.exists = lambda p: False  # helper absent -> enable-control needed
        try:
            m.companion_start(["auto"])
        except SystemExit:
            raised = True
    finally:
        m.os.path.exists = orig_exists
        teardown()
    assert not any(cl.HELPER_PATH in " ".join(c) for c in calls)
    assert raised


def t_companion_stop_linux_runs_systemctl_stop():
    calls = []
    teardown, cl = _linux_companion_env(run_calls=calls)
    try:
        m._companion_running = lambda cc: True
        m.companion_stop([])
    finally:
        teardown()
    assert ["sudo", "-n", "systemctl", "stop", "companion"] in calls


def t_companion_enable_control_routes():
    assert m.route(["companion", "enable-control"])["verb"] == "enable-control"


def t_companion_enable_control_is_dispatchable():
    assert ("companion", "enable-control") in m.DISPATCH


def t_function_local_peer_imports_are_frozen():
    """Every peer module racecast.py imports INSIDE a function (lazy import) must be
    declared as a PyInstaller --hidden-import in tools/build-binary.py. PyInstaller's
    static scan misses function-local imports, so a missing one makes the frozen
    binary raise ModuleNotFoundError at runtime, and binary-smoke does not catch a
    lazily-imported, error-swallowed path."""
    import ast
    src_dir = os.path.join(ROOT, "src")
    scripts_dir = os.path.join(src_dir, "scripts")

    def is_peer(name):
        return (os.path.exists(os.path.join(scripts_dir, name + ".py"))
                or os.path.exists(os.path.join(src_dir, name + ".py")))

    with open(os.path.join(src_dir, "racecast.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    local_imports = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(fn):
                if isinstance(node, ast.Import):
                    local_imports |= {a.name for a in node.names if is_peer(a.name)}

    with open(os.path.join(ROOT, "tools", "build-binary.py"), encoding="utf-8") as fh:
        build_src = fh.read()
    missing = sorted(m for m in local_imports if f'"{m}"' not in build_src)
    assert not missing, ("peer modules imported function-locally in racecast.py but "
                         f"not --hidden-import in tools/build-binary.py: {missing}")


def t_frozen_modules_do_not_load_siblings_by_file_path():
    """A --hidden-import module is frozen into the binary's archive, where its
    __file__ has no sibling .py next to it, so loading a peer by a __file__-relative
    path fails there and only there (gt7-discover rejected every console, #680)."""
    import ast
    with open(os.path.join(ROOT, "tools", "build-binary.py"), encoding="utf-8") as fh:
        hidden = set(re.findall(r'"--hidden-import", "([a-z0-9_]+)"', fh.read()))
    # Reached only from the script's main(), which the binary runs by path.
    script_only = {("install_apps", "_common"), ("install_tools", "_common")}
    offenders = []
    for mod in sorted(hidden):
        path = os.path.join(ROOT, "src", "scripts", mod + ".py")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        for fn in ast.walk(ast.parse(text)):
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = ast.get_source_segment(text, fn) or ""
                if ("spec_from_file_location" in body and "__file__" in body
                        and (mod, fn.name) not in script_only):
                    offenders.append(f"{mod}.{fn.name}")
    assert not offenders, ("frozen modules load a sibling by __file__ path; import it "
                           f"as a module instead: {offenders}")


def t_path_loaded_module_imports_are_frozen():
    """src/ui/*.py is loaded by PATH, not imported as a package, so PyInstaller's
    scan never walks it, so a peer module imported there is invisible to the build
    even at module level. It must be a --hidden-import unless racecast.py already
    imports it at module level, where the scan picks it up via that route."""
    import ast
    src_dir = os.path.join(ROOT, "src")
    scripts_dir = os.path.join(src_dir, "scripts")

    def is_peer(name):
        return os.path.exists(os.path.join(scripts_dir, name + ".py"))

    def imported_names(path, top_level_only=False):
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        nodes = tree.body if top_level_only else ast.walk(tree)
        found = set()
        for node in nodes:
            if isinstance(node, ast.Import):
                found |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                found.add(node.module)
        return found

    seen_by_scan = imported_names(os.path.join(src_dir, "racecast.py"),
                                  top_level_only=True)
    with open(os.path.join(ROOT, "tools", "build-binary.py"), encoding="utf-8") as fh:
        build_src = fh.read()

    missing = set()
    ui_dir = os.path.join(src_dir, "ui")
    for name in sorted(os.listdir(ui_dir)):
        if not name.endswith(".py"):
            continue
        for mod in imported_names(os.path.join(ui_dir, name)):
            if is_peer(mod) and mod not in seen_by_scan and f'"{mod}"' not in build_src:
                missing.add(mod)
    assert not missing, ("peer modules imported by path-loaded src/ui modules but "
                         f"not --hidden-import in tools/build-binary.py: {sorted(missing)}")


# The event's GT7 layout pick (#1129).

class _PickTracks:
    CAT = {"aaa001": {"id": "aaa001", "track": "Oval", "layout": "Full", "reverse": False}}

    def name(self, oid):
        return dict(self.CAT[oid]) if oid in self.CAT else None

    def has_downloaded_line(self, oid):
        return False

    def layouts(self):
        return [dict(v) for v in self.CAT.values()]


def t_event_track_write_and_read_without_relay():
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "event-track.json")
        d = m.event_track_write_data("aaa001", alive=lambda: False, path=p, tracks=_PickTracks())
        assert d["ok"] and d["applied"] == "file" and d["pick"]["id"] == "aaa001", d
        assert "no downloaded racing line" in d["pick"]["warning"], d
        r = m.event_track_read_data(alive=lambda: False, path=p, tracks=_PickTracks())
        assert r["source"] == "file" and r["pick"]["id"] == "aaa001", r
        assert [x["id"] for x in r["layouts"]] == ["aaa001"], r
        bad = m.event_track_write_data("zzz999", alive=lambda: False, path=p, tracks=_PickTracks())
        assert not bad["ok"] and "unknown track layout" in bad["error"], bad
        assert m.event_track_write_data("", alive=lambda: False, path=p,
                                        tracks=_PickTracks())["pick"] is None
        assert not os.path.exists(p), "clearing must remove the pick file"


def t_event_track_goes_through_a_running_relay():
    sent = {}

    def post(url, payload):
        sent.update(url=url, payload=payload)
        return {"ok": True, "pick": {"id": payload["id"]}}
    d = m.event_track_write_data("aaa001", alive=lambda: True, post=post, tracks=_PickTracks(),
                                 foreign=lambda: "")
    assert d == {"ok": True, "pick": {"id": "aaa001"}, "applied": "relay"}, d
    assert sent["url"].endswith("/event/track") and sent["payload"] == {"id": "aaa001"}, sent
    r = m.event_track_read_data(alive=lambda: True, foreign=lambda: "", fetch=lambda u: {
        "pick": {"id": "aaa001"}, "recognised": {"id": "b"}, "mismatch": True, "layouts": []})
    assert r["source"] == "relay" and r["mismatch"] is True and r["recognised"] == {"id": "b"}, r
    refused = m.event_track_write_data("aaa001", alive=lambda: True, foreign=lambda: "",
                                       post=lambda u, b: {"error": "nope"}, tracks=_PickTracks())
    assert not refused["ok"] and "nope" in refused["error"], refused



def t_event_track_never_changes_a_relay_of_another_profile():
    def post(url, payload):
        raise AssertionError("a relay of another profile must not get this profile's layout")
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "event-track.json")
        d = m.event_track_write_data("aaa001", alive=lambda: True, foreign=lambda: "other",
                                     post=post, path=p, tracks=_PickTracks())
        assert d["ok"] and d["applied"] == "file", d
        r = m.event_track_read_data(alive=lambda: True, foreign=lambda: "other", path=p,
                                    fetch=post, tracks=_PickTracks(), layouts=False)
        assert r["source"] == "file" and r["pick"]["id"] == "aaa001" and r["layouts"] == [], r


# Event-title providers for the Control Center Home. (#207)

def t_event_title_read_from_relay_when_alive():
    d = m.event_title_read_data(alive=lambda: True,
                                fetch=lambda u: {"event_title": "Round 4"})
    assert d == {"ok": True, "title": "Round 4",
                 "source": "relay", "relay_alive": True}, d


def t_event_title_read_relay_unreachable_falls_back_to_file():
    # alive() True but the GET blows up -> read the persisted file instead.
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "event.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"title": "From File"}, fh)
        def boom(_u):
            raise OSError("relay starting up")
        d = m.event_title_read_data(alive=lambda: True, fetch=boom,
                                    path=p, default="Default Cup")
        assert d["title"] == "From File" and d["source"] == "file", d


def t_event_title_read_file_then_default_when_relay_down():
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "event.json")
        # no file -> profile default
        d = m.event_title_read_data(alive=lambda: False, path=p, default="Default Cup")
        assert d == {"ok": True, "title": "Default Cup",
                     "source": "default", "relay_alive": False}, d
        # file present -> file wins
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"title": "From File"}, fh)
        d = m.event_title_read_data(alive=lambda: False, path=p, default="Default Cup")
        assert d["title"] == "From File" and d["source"] == "file", d


def t_event_title_write_posts_to_relay_when_alive():
    sent = {}
    def post(url, payload):
        sent["url"] = url; sent["payload"] = payload
        return {"ok": True, "title": payload["title"]}
    d = m.event_title_write_data("  Round 5  ", alive=lambda: True, post=post,
                                 sanitize=lambda s: s.strip())
    assert d == {"ok": True, "title": "Round 5", "applied": "relay"}, d
    assert sent["url"].endswith("/event/title"), sent
    assert sent["payload"] == {"title": "Round 5"}, sent


def t_event_title_write_writes_file_when_relay_down():
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "sub", "event.json")     # dir created on demand
        d = m.event_title_write_data("Round 6", alive=lambda: False, path=p,
                                     sanitize=lambda s: s.strip())
        assert d == {"ok": True, "title": "Round 6", "applied": "file"}, d
        with open(p, encoding="utf-8") as fh:
            assert json.load(fh) == {"title": "Round 6"}


def t_event_title_write_applies_the_real_relay_sanitizer():
    # No sanitize seam -> exercises _event_title_sanitizer loading the relay rule.
    with tempfile.TemporaryDirectory() as dd:
        p = os.path.join(dd, "event.json")
        d = m.event_title_write_data("Round\n7\tCup", alive=lambda: False, path=p)
        assert d["ok"] and d["title"] == "Round7Cup", d   # control chars stripped


def t_event_title_write_relay_error_returns_not_ok():
    def boom(_u, _p):
        raise OSError("connection refused")
    d = m.event_title_write_data("x", alive=lambda: True, post=boom,
                                 sanitize=lambda s: s)
    assert d["ok"] is False and "connection refused" in d["error"], d


def t_console_internal_host_prefers_tailscale_then_loopback():
    # The Control Center's "internal" cockpit link mirrors the relay panel:
    # the producer's Tailscale IP when the tailnet is up, 127.0.0.1 when down.
    assert m._console_internal_host("100.64.0.5") == "100.64.0.5"
    assert m._console_internal_host(None) == "127.0.0.1"
    assert m._console_internal_host("") == "127.0.0.1"


def _with_cockpit_secret_env_cleared(fn):
    """Run fn() with RACECAST_CONSOLE_SECRET cleared +
    _active_profile_env_strict restored afterwards (zero-config auto-provision tests
    monkeypatch both)."""
    saved_new = os.environ.pop("RACECAST_CONSOLE_SECRET", None)
    saved_strict = m._active_profile_env_strict
    try:
        fn()
    finally:
        m._active_profile_env_strict = saved_strict
        os.environ.pop("RACECAST_CONSOLE_SECRET", None)
        if saved_new is not None:
            os.environ["RACECAST_CONSOLE_SECRET"] = saved_new


def t_ensure_active_console_secret_generates_and_is_idempotent():
    def body():
        with tempfile.TemporaryDirectory() as dd:
            ppath = os.path.join(dd, "profile.env")
            with open(ppath, "w", encoding="utf-8") as fh:
                fh.write("NAME=Demo\n")
            m._active_profile_env_strict = lambda: ("demo", ppath)
            s1 = m._ensure_active_console_secret()
            assert s1 and len(s1) == 64, s1                  # token_hex(32) -> 64 hex
            assert os.environ.get("RACECAST_CONSOLE_SECRET") == s1   # new env var name
            with open(ppath, encoding="utf-8") as fh:
                written = m.parse_env_text(fh.read())
            assert written.get("CONSOLE_SECRET") == s1        # new key written
            os.environ.pop("RACECAST_CONSOLE_SECRET", None)   # idempotent: returns the same
            assert m._ensure_active_console_secret() == s1
            with open(ppath, encoding="utf-8") as fh:
                assert m.parse_env_text(fh.read())["NAME"] == "Demo"   # other keys kept
    _with_cockpit_secret_env_cleared(body)


def t_ensure_active_console_secret_skips_example_and_missing():
    def body():
        with tempfile.TemporaryDirectory() as dd:
            ppath = os.path.join(dd, "profile.env")
            with open(ppath, "w", encoding="utf-8") as fh:
                fh.write("NAME=Example\n")
            m._active_profile_env_strict = lambda: ("example", ppath)   # never the shipped profile
            assert m._ensure_active_console_secret() is None
            m._active_profile_env_strict = lambda: ("ghost",
                                                    os.path.join(dd, "nope", "profile.env"))
            assert m._ensure_active_console_secret() is None            # never fabricate a profile
    _with_cockpit_secret_env_cleared(body)


def _league_rc(**kw):
    """A ResolvedConfig for the profile-env switch tests (#768)."""
    base = dict(profile="demo", name="Demo", sheet_id="abc")
    base.update(kw)
    return m.pcfg.ResolvedConfig(**base)


def t_apply_profile_env_clears_values_the_new_profile_leaves_empty():
    # #768: switching to a profile with an empty CONSOLE_SECRET / webhook must not
    # keep the previous league's values; a relay started next would verify console
    # tokens with, and post to, the wrong league.
    env = {}
    m._apply_profile_env(_league_rc(console_secret="secret-a",
                                    discord_webhook_url="https://discord.com/api/webhooks/1/a"),
                         environ=env)
    assert env["RACECAST_CONSOLE_SECRET"] == "secret-a", env
    m._apply_profile_env(_league_rc(profile="b", name="B", sheet_id="def"), environ=env)
    assert "RACECAST_CONSOLE_SECRET" not in env, env
    assert "RACECAST_DISCORD_WEBHOOK_URL" not in env, env
    assert env["RACECAST_SHEET_ID"] == "def", env


def t_apply_profile_env_clears_values_a_child_process_inherited():
    # The Control Center starts the relay as a `racecast relay start` child that
    # inherits a COPY of its environment: the child must still recognise the
    # previous profile's values as profile-owned and drop them.
    parent = {}
    m._apply_profile_env(_league_rc(console_secret="secret-a"), environ=parent)
    child = dict(parent)
    m._apply_profile_env(_league_rc(profile="b", name="B"), environ=child)
    assert "RACECAST_CONSOLE_SECRET" not in child, child


def t_apply_profile_env_keeps_machine_and_shell_values():
    # A league key the machine .env or the shell set, and no profile ever
    # injected, survives a profile that leaves it empty.
    env = {"RACECAST_SHEET_PUSH_URL": "https://script.google.com/macros/s/x/exec"}
    m._apply_profile_env(_league_rc(), environ=env)
    assert env.get("RACECAST_SHEET_PUSH_URL") == "https://script.google.com/macros/s/x/exec", env


def t_apply_profile_env_restores_the_machine_value_a_profile_overrode():
    env = {}
    machine = {"RACECAST_SHEET_PUSH_URL": "https://machine/exec"}
    m._apply_profile_env(_league_rc(sheet_push_url="https://league-a/exec",
                                    machine_env=machine), environ=env)
    assert env["RACECAST_SHEET_PUSH_URL"] == "https://league-a/exec", env
    m._apply_profile_env(_league_rc(profile="b", name="B", machine_env=machine),
                         environ=env)
    assert env.get("RACECAST_SHEET_PUSH_URL") == "https://machine/exec", env


def t_ensure_active_console_secret_provisions_after_a_profile_switch():
    # #768 end to end: profile A's secret is in the environment, the active profile
    # B has none. Applying B and ensuring the secret must provision B's own secret,
    # not hand back A's.
    def body():
        with tempfile.TemporaryDirectory() as dd:
            ppath = os.path.join(dd, "profile.env")
            with open(ppath, "w", encoding="utf-8") as fh:
                fh.write("NAME=B\n")
            m._apply_profile_env(_league_rc(console_secret="secret-a"))
            m._apply_profile_env(_league_rc(profile="b", name="B"))
            m._active_profile_env_strict = lambda: ("b", ppath)
            got = m._ensure_active_console_secret()
            assert got and got != "secret-a" and len(got) == 64, got
            with open(ppath, encoding="utf-8") as fh:
                assert m.parse_env_text(fh.read())["CONSOLE_SECRET"] == got
            # the provisioned secret belongs to B: a switch to a third profile
            # without a secret drops it again
            m._apply_profile_env(_league_rc(profile="c", name="C"))
            assert "RACECAST_CONSOLE_SECRET" not in os.environ, \
                "the provisioned secret leaked into the next profile"
    keys = (*m.PROFILE_ENV_KEYS, m.PROFILE_ENV_MARKER)
    saved = {k: os.environ.pop(k, None) for k in keys}
    try:
        _with_cockpit_secret_env_cleared(body)
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def t_apply_active_profile_env_switch_drops_the_previous_league_values():
    # The production path: two real profile dirs, switch the active one.
    keys = (*m.PROFILE_ENV_KEYS, m.PROFILE_ENV_MARKER)
    saved = {k: os.environ.pop(k, None) for k in keys}
    saved_fns = (m._active_profile_name, m._env_base, m._runtime_base_dir)
    try:
        with tempfile.TemporaryDirectory() as root:
            for name, body in (("a", "NAME=A\nSHEET_ID=sa\nCONSOLE_SECRET=secret-a\n"
                                     "DISCORD_WEBHOOK_URL=https://discord.com/api/webhooks/1/a\n"),
                               ("b", "NAME=B\nSHEET_ID=sb\n")):
                os.makedirs(os.path.join(root, "profiles", name))
                with open(os.path.join(root, "profiles", name, "profile.env"), "w",
                          encoding="utf-8") as fh:
                    fh.write(body)
            m._env_base = lambda *_a: root
            m._runtime_base_dir = lambda: os.path.join(root, "runtime")
            m._active_profile_name = lambda: "a"
            assert m._apply_active_profile_env() == "a"
            assert os.environ.get("RACECAST_CONSOLE_SECRET") == "secret-a"
            m._active_profile_name = lambda: "b"
            assert m._apply_active_profile_env() == "b"
            assert os.environ.get("RACECAST_SHEET_ID") == "sb"
            assert os.environ.get("RACECAST_CONSOLE_SECRET") is None, \
                "profile a's console secret survived the switch to b"
            assert os.environ.get("RACECAST_DISCORD_WEBHOOK_URL") is None, \
                "profile a's Discord webhook survived the switch to b"
    finally:
        m._active_profile_name, m._env_base, m._runtime_base_dir = saved_fns
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def t_ensure_active_console_secret_respects_existing_env():
    """RACECAST_CONSOLE_SECRET in env is returned immediately without resolving a profile."""
    def body():
        os.environ["RACECAST_CONSOLE_SECRET"] = "already-set"
        def _boom():
            raise AssertionError("must not resolve a profile when env carries a secret")
        m._active_profile_env_strict = _boom
        assert m._ensure_active_console_secret() == "already-set"
    _with_cockpit_secret_env_cleared(body)



def t_log_sources_registry_shape():
    src = m._log_sources()
    assert set(["relay", "streams", "obs", "companion", "tailscale",
                "aggregate", "app"]) <= set(src)
    for _name, spec in src.items():
        assert callable(spec["files"])          # () -> list[path]
        assert callable(spec["archives"])       # () -> list[token]
        assert callable(spec["read"])           # (token) -> text
    # the app source points at the machine-wide runtime/logs dir
    assert src["app"]["dir"] == m._ui_app_log_dir()
    # aggregate's file set is the union of the FIVE service sources (app is standalone)
    agg = set(src["aggregate"]["files"]())
    parts = set()
    for n in ("relay", "streams", "obs", "companion", "tailscale"):
        parts |= set(src[n]["files"]())
    assert agg == parts


def t_dispatch_has_obs_and_tailscale_logs():
    assert ("obs", "logs") in m.DISPATCH
    assert ("tailscale", "logs") in m.DISPATCH


def t_relay_start_spawns_to_boot_log_not_console():
    # The relay daemon attaches its own rotating handler to relay.console.log; the
    # detached spawn MUST capture raw stdout/stderr to a separate boot file, or the
    # two writers corrupt midnight rotation (the inherited fd keeps writing to the
    # renamed inode).
    import inspect
    # The spawn and its retry live in _spawn_relay_verified, so the guard does too.
    src = inspect.getsource(m._spawn_relay_verified)
    assert "_relay_boot_log_path()" in src
    assert "_relay_log_path()" not in src   # never hand the console log to start_detached
    assert m._relay_boot_log_path() != m._relay_log_path()


def t_ui_app_log_path_is_machine_wide():
    # app.log lives at the un-scoped runtime base, NOT under a profile.
    assert m._ui_app_log_dir() == os.path.join(m._runtime_base_dir(), "logs")
    assert m._ui_app_log_path() == os.path.join(m._runtime_base_dir(), "logs", "app.log")


def t_run_ui_wires_app_logger():
    import inspect
    src = inspect.getsource(m.run_ui)
    assert 'configure_logging("racecast.app"' in src   # dedicated logger created
    assert "_ui_app_log_path()" in src
    assert "prune_old_logs" in src                      # retention applied at startup
    assert "logger=_app_logger" in src                  # passed into the JobManager


def t_console_status_links_union_crew():
    # console_status_data() must union _crew_roster_safe() into the link list,
    # deduped by streamer_key. Both rosters contribute; dedup removes same-key dupes.
    orig_sched = m._console_roster_safe
    orig_crew = m._crew_roster_safe
    orig_secret = m._ensure_active_console_secret
    orig_magic = m._tailscale_magicdns
    try:
        m._console_roster_safe = lambda: ["Alice"]
        m._crew_roster_safe = lambda: ["Dana the Director"]
        m._ensure_active_console_secret = lambda: "s" * 64
        m._tailscale_magicdns = lambda: "host.tail.ts.net"
        data = m.console_status_data()
        names = [l["name"] for l in data["links"]]
        assert names == ["Alice", "Dana the Director"], names
        assert all("/console?t=" in l["internal"] for l in data["links"])
        # the shared (token-free) landing-page link the distribute buttons use
        assert data["console_url"] == "https://host.tail.ts.net/console"
    finally:
        m._console_roster_safe = orig_sched
        m._crew_roster_safe = orig_crew
        m._ensure_active_console_secret = orig_secret
        m._tailscale_magicdns = orig_magic


def t_console_status_console_url_empty_without_magicdns():
    orig_secret = m._ensure_active_console_secret
    orig_magic = m._tailscale_magicdns
    try:
        m._ensure_active_console_secret = lambda: "s" * 64
        m._tailscale_magicdns = lambda: ""
        assert m.console_status_data()["console_url"] == ""
    finally:
        m._ensure_active_console_secret = orig_secret
        m._tailscale_magicdns = orig_magic


def t_console_post_link_errors_without_magicdns():
    orig = m._tailscale_magicdns
    try:
        m._tailscale_magicdns = lambda: ""
        r = m.console_post_link_data()
        assert r["ok"] is False and "MagicDNS" in r["error"]
    finally:
        m._tailscale_magicdns = orig


def t_console_post_link_errors_without_webhook():
    orig_magic = m._tailscale_magicdns
    orig_hook = m._active_discord_webhook
    try:
        m._tailscale_magicdns = lambda: "h.ts.net"
        m._active_discord_webhook = lambda: ("", "")
        r = m.console_post_link_data()
        assert r["ok"] is False and "DISCORD_WEBHOOK_URL" in r["error"]
    finally:
        m._tailscale_magicdns = orig_magic
        m._active_discord_webhook = orig_hook


def t_console_post_link_posts_payload_to_webhook():
    sent = {}
    orig_magic = m._tailscale_magicdns
    orig_hook = m._active_discord_webhook
    orig_post = m._post_discord_webhook
    try:
        m._tailscale_magicdns = lambda: "h.ts.net"
        m._active_discord_webhook = lambda: ("https://discord/webhook", "GT Masters")
        m._post_discord_webhook = lambda url, payload: sent.update(url=url, payload=payload)
        r = m.console_post_link_data()
        assert r["ok"] is True
        assert sent["url"] == "https://discord/webhook"
        assert sent["payload"]["content"] == "@here"
        # the server-computed link rides in the embed (built from MagicDNS)
        assert "https://h.ts.net/console" in sent["payload"]["embeds"][0]["description"]
        assert sent["payload"]["embeds"][0]["footer"] == {"text": "GT Masters"}
    finally:
        m._tailscale_magicdns = orig_magic
        m._active_discord_webhook = orig_hook
        m._post_discord_webhook = orig_post


def t_console_post_link_reports_post_failure():
    orig_magic = m._tailscale_magicdns
    orig_hook = m._active_discord_webhook
    orig_post = m._post_discord_webhook
    def boom(url, payload):
        raise RuntimeError("HTTP 404")
    try:
        m._tailscale_magicdns = lambda: "h.ts.net"
        m._active_discord_webhook = lambda: ("https://discord/webhook", "")
        m._post_discord_webhook = boom
        r = m.console_post_link_data()
        assert r["ok"] is False and "404" in r["error"]
    finally:
        m._tailscale_magicdns = orig_magic
        m._active_discord_webhook = orig_hook
        m._post_discord_webhook = orig_post


def t_post_discord_webhook_sets_user_agent():
    # Discord sits behind Cloudflare, which 403s the default urllib
    # "Python-urllib/x.y" User-Agent. The poster MUST send an explicit UA or the
    # link never arrives. Capture the Request instead of hitting the network, and
    # patch http_util.urlopen, the name bound at import time in the helper module
    # (urllib.request.urlopen is a different binding after the http_util migration).
    import http_util as _hu
    captured = {}

    class _Resp:
        def read(self):
            return b""
        def __enter__(self):
            return self
        def __exit__(self, *a):
            pass

    def fake_urlopen(req, timeout=None):
        captured["ua"] = req.get_header("User-agent")
        captured["ct"] = req.get_header("Content-type")
        return _Resp()

    orig = _hu.urlopen
    _hu.urlopen = fake_urlopen
    try:
        m._post_discord_webhook("https://discord/webhook", {"content": "hi"})
    finally:
        _hu.urlopen = orig
    assert captured["ua"] and "Python-urllib" not in captured["ua"], captured["ua"]
    assert captured["ct"] == "application/json", captured["ct"]


def t_crew_entries_data_maps_relay_rows():
    seen = {}
    def fake_fetch(url, timeout=3):
        seen["url"] = url
        return {"rows": [
            {"name": "Dana", "director": True, "producer": False,
             "commentator": False, "discord": "dana_d"},
            {"name": "Pia", "director": 0, "producer": "x",
             "commentator": "x", "race_control": "x", "discord": None}]}
    orig = m._relay_fetch_json
    m._relay_fetch_json = fake_fetch
    try:
        out = m.crew_entries_data()
    finally:
        m._relay_fetch_json = orig
    assert out["ok"] is True, out
    # Each entry carries a 1-based crew DATA-row index so the editor can Save/Delete
    # a sheet-loaded row. /crew/data is index-free, so without it the UI sends
    # row=undefined and every edit of an existing person fails.
    assert out["entries"] == [
        {"row": 1, "name": "Dana", "director": True, "producer": False,
         "commentator": False, "race_control": False, "discord": "dana_d", "race_engineer": False},
        {"row": 2, "name": "Pia", "director": False, "producer": True,
         "commentator": True, "race_control": True, "discord": "", "race_engineer": False}]
    assert [e["row"] for e in out["entries"]] == [1, 2]
    assert seen["url"].endswith("/crew/data")


def t_crew_entries_data_relay_down_is_error_not_raise():
    def boom(url, timeout=3):
        raise OSError("connection refused")
    orig = m._relay_fetch_json
    m._relay_fetch_json = boom
    try:
        out = m.crew_entries_data()
    finally:
        m._relay_fetch_json = orig
    assert out["ok"] is False and "error" in out


def t_crew_write_and_delete_post_to_relay():
    posts = []
    def fake_post(url, payload, timeout=3):
        posts.append((url, payload))
        return {"ok": True, "row": payload.get("row")}
    orig = m._relay_post_json
    m._relay_post_json = fake_post
    try:
        w = m.crew_write_data(2, "Dana", True, False, commentator=True,
                              race_control=True, discord="  dana_d ")
        d = m.crew_delete_data(3)
    finally:
        m._relay_post_json = orig
    assert w == {"ok": True, "row": 2}
    assert posts[0][0].endswith("/crew/set")
    assert posts[0][1] == {"row": 2, "name": "Dana", "director": True, "producer": False,
                           "commentator": True, "race_control": True, "discord": "dana_d"}
    assert d == {"ok": True, "row": 3}
    assert posts[1][0].endswith("/crew/delete") and posts[1][1] == {"row": 3}


# The singleton relay control port and the profile-switch guard. (#273)

def t_relay_pid_is_singleton_top_level():
    # The relay binds the SHARED control port (8088) + feed ports, so only ONE
    # can run per machine. Its PID lives at the un-scoped runtime/ top level, NOT
    # under runtime/<profile>/, so stop/status find the one relay regardless of the
    # active profile. (#273)
    orig_base, orig_active = m._runtime_base_dir, m._active_profile_name
    base = os.path.join("X", "runtime")
    m._runtime_base_dir = lambda: base
    m._active_profile_name = lambda: "league-a"
    try:
        assert m._relay_pid_path() == os.path.join(base, "relay.pid")
        assert "league-a" not in m._relay_pid_path()
        assert m._relay_profile_path() == os.path.join(base, "relay.profile")
    finally:
        m._runtime_base_dir, m._active_profile_name = orig_base, orig_active


def t_running_relay_dir_follows_profile_stamp():
    td = tempfile.mkdtemp()
    base = os.path.join(td, "runtime")
    os.makedirs(base)
    orig_base, orig_active = m._runtime_base_dir, m._active_profile_name
    m._runtime_base_dir = lambda: base
    m._active_profile_name = lambda: "league-b"        # active switched away
    try:
        # no stamp -> falls back to the ACTIVE profile's dir
        assert m._running_relay_dir() == os.path.join(base, "league-b")
        # stamp present -> the relay's OWN profile dir, regardless of active, so
        # `relay logs`/`status` read the dir the daemon actually writes to.
        with open(m._relay_profile_path(), "w", encoding="utf-8") as fh:
            fh.write("league-a")
        assert m._running_relay_dir() == os.path.join(base, "league-a")
        assert m._relay_log_path() == \
            os.path.join(base, "league-a", "logs", "relay.console.log")
    finally:
        m._runtime_base_dir, m._active_profile_name = orig_base, orig_active


def t_the_relay_log_source_includes_the_auto_stop_log():
    with tempfile.TemporaryDirectory() as td:
        logs = os.path.join(td, "logs")
        os.makedirs(logs)
        for name in ("relay.console.log", "event-stop.log"):
            open(os.path.join(logs, name), "w").close()
        orig = m._running_relay_dir
        m._running_relay_dir = lambda: td
        try:
            names = [os.path.basename(p) for p in m._relay_files()]
        finally:
            m._running_relay_dir = orig
        assert "event-stop.log" in names, f"the auto-stop output is readable in the Control Center: {names}"


def t_relay_start_plan_port_free_starts():
    action, kill, reason = m.relay_start_plan(
        port_pids=[], feed_pids=[], pidfile_pid=None, pidfile_alive=False,
        running_profile="", active_profile="testing", http_ok=False)
    assert action == "start" and kill == [] and reason == ""


def t_relay_start_plan_healthy_active_is_noop():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[200], pidfile_pid=100, pidfile_alive=True,
        running_profile="testing", active_profile="testing", http_ok=True)
    assert action == "running" and kill == [] and reason == ""


def t_relay_start_plan_dead_pidfile_but_port_held_heals():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[], pidfile_pid=None, pidfile_alive=False,
        running_profile="", active_profile="testing", http_ok=False)
    assert action == "heal" and kill == [100]
    assert "dead pidfile" in reason and "100" in reason


def t_relay_start_plan_split_brain_heals_and_unions_pids():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100, 101], feed_pids=[200], pidfile_pid=100, pidfile_alive=True,
        running_profile="testing", active_profile="testing", http_ok=True)
    assert action == "heal" and kill == [100, 101, 200] and "split-brain" in reason


def t_relay_start_plan_not_responding_heals():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[], pidfile_pid=100, pidfile_alive=True,
        running_profile="testing", active_profile="testing", http_ok=False)
    assert action == "heal" and kill == [100] and "responding" in reason


def t_relay_start_plan_foreign_holder_heals():
    action, kill, reason = m.relay_start_plan(
        port_pids=[999], feed_pids=[], pidfile_pid=100, pidfile_alive=True,
        running_profile="testing", active_profile="testing", http_ok=True)
    assert action == "heal" and kill == [999] and "foreign" in reason


def t_relay_start_plan_wrong_profile_heals_and_names_both():
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[], pidfile_pid=100, pidfile_alive=True,
        running_profile="iro-gtec", active_profile="testing", http_ok=True)
    assert action == "heal" and kill == [100]
    assert "iro-gtec" in reason and "testing" in reason


def t_relay_start_plan_empty_stamp_is_mismatch_heals():
    # A current-binary relay always stamps its profile; an absent stamp means an
    # old/pre-stamp daemon -> heal (never a "running" no-op on an empty stamp).
    action, kill, reason = m.relay_start_plan(
        port_pids=[100], feed_pids=[], pidfile_pid=100, pidfile_alive=True,
        running_profile="", active_profile="testing", http_ok=True)
    assert action == "heal" and kill == [100]
    assert "(none)" in reason and "testing" in reason


def t_profile_switch_block_reason():
    assert m.profile_switch_block_reason(False, False, False) == []
    assert m.profile_switch_block_reason(True, False, False) == ["relay"]
    assert m.profile_switch_block_reason(False, True, False) == ["static streams"]
    assert m.profile_switch_block_reason(True, True, False) == ["relay", "static streams"]
    assert m.profile_switch_block_reason(True, True, True) == []   # --force overrides


def t_route_health_subcommand():
    assert m.route(["health", "export"]) == {"kind": "health", "rest": ["export"]}
    assert m.route(["health", "pull", "100.64.0.1"]) == {"kind": "health", "rest": ["pull", "100.64.0.1"]}
    # bare "health" (no verb) routes correctly; health_cmd handles the usage error
    assert m.route(["health"]) == {"kind": "health", "rest": []}


def t_health_export_import_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        db = os.path.join(d, "health-history.db")
        conn = m.hsmod.open_db(db)
        m.hsmod.migrate(conn)
        m.hsmod.record(conn, {"ts": 1.0, "health_level": "green", "health_reasons": []}, "periodic")
        conn.close()
        out = os.path.join(d, "dump.jsonl")
        # Init the second DB up front and CLOSE it: an open sqlite handle blocks
        # tempdir cleanup (rmtree) on Windows (WinError 32).
        db2 = os.path.join(d, "h2.db")
        c2 = m.hsmod.open_db(db2); m.hsmod.migrate(c2); c2.close()
        # Point the CLI at our temp DB via monkeypatching the path resolver.
        orig_path = m._health_db_path
        try:
            m._health_db_path = lambda: db
            m.health_cmd(["export", "--out", out])
            assert os.path.exists(out) and os.path.getsize(out) > 0
            # Import into the second DB.
            m._health_db_path = lambda: db2
            m.health_cmd(["import", out])
            conn2 = m.hsmod.open_db(db2)
            try:
                assert len(m.hsmod.query_range(conn2, 0, 1e12)) == 1
            finally:
                conn2.close()
        finally:
            m._health_db_path = orig_path


# producer_schedule_data, a tolerant provider with seams.
_PRODUCER_CSV = ("Part,Producer,MagicDNS\r\n"
                 "1,Alice,producer-a.tail1234.ts.net\r\n"
                 "2,Bob,producer-b.tail1234.ts.net\r\n")


def t_producer_schedule_tags_self_and_shape():
    os.environ["RACECAST_SHEET_ID"] = "SHEET123"
    data = m.producer_schedule_data(
        fetch=lambda url: _PRODUCER_CSV,
        self_name="producer-b.tail1234.ts.net",
        refresh_env=lambda: None)
    assert data["self_name"] == "producer-b.tail1234.ts.net"
    assert data["self_known"] is True
    rows = data["rows"]
    assert [r["producer"] for r in rows] == ["Alice", "Bob"]
    assert rows[0]["self"] is False
    assert rows[1]["self"] is True           # Bob == me -> locked


def t_producer_schedule_unknown_self_known_false():
    os.environ["RACECAST_SHEET_ID"] = "SHEET123"
    data = m.producer_schedule_data(
        fetch=lambda url: _PRODUCER_CSV, self_name="", refresh_env=lambda: None)
    assert data["self_known"] is False
    assert all(r["self"] is False for r in data["rows"])


def t_producer_schedule_no_sheet_id_is_empty():
    os.environ.pop("RACECAST_SHEET_ID", None)
    data = m.producer_schedule_data(
        fetch=lambda url: _PRODUCER_CSV, self_name="x.ts.net", refresh_env=lambda: None)
    assert data == {"rows": [], "self_name": "x.ts.net", "self_known": True}


def t_producer_schedule_fetch_failure_is_empty():
    os.environ["RACECAST_SHEET_ID"] = "SHEET123"
    def boom(url):
        raise OSError("network down")
    data = m.producer_schedule_data(
        fetch=boom, self_name="x.ts.net", refresh_env=lambda: None)
    assert data["rows"] == [] and data["self_known"] is True


def t_producer_schedule_pins_gviz_header_row():
    # gviz auto-detection merges the header into row 1 when the Part column mixes
    # text + numbers (an empty/"Q" qualifying label alongside numbered parts), so
    # parse_producer_rows finds no header and returns [] -> the Home "Producer
    # schedule" card AND the relay Parts control silently come up empty (the
    # stream keys never resolve). The fetch MUST pin headers=1 so gviz always
    # treats sheet row 1 as the header.
    os.environ["RACECAST_SHEET_ID"] = "SHEET123"
    seen = {}
    def capture(url):
        seen["url"] = url
        return _PRODUCER_CSV
    m.producer_schedule_data(
        fetch=capture, self_name="x.ts.net", refresh_env=lambda: None)
    assert "headers=1" in seen["url"], seen["url"]


# Producer identity for events. (#317)
def t_takeover_producer_extracts_name():
    assert m._takeover_producer({"producer": "Alice"}) == "Alice"
    assert m._takeover_producer({"producer": "  Bob  "}) == "Bob"
    assert m._takeover_producer({}) == ""
    assert m._takeover_producer(None) == ""
    assert m._takeover_producer({"producer": None}) == ""


def t_resolve_producer_name_prefers_sheet_self_row():
    m._PRODUCER_NAME_CACHE = None
    orig = m.producer_schedule_data
    try:
        m.producer_schedule_data = lambda: {"rows": [
            {"producer": "Alice", "self": False},
            {"producer": "Bob", "self": True}]}
        assert m._resolve_producer_name() == "Bob"
    finally:
        m.producer_schedule_data = orig
        m._PRODUCER_NAME_CACHE = None


def t_resolve_producer_name_env_then_hostname_fallback():
    import socket
    m._PRODUCER_NAME_CACHE = None
    orig = m.producer_schedule_data
    try:
        m.producer_schedule_data = lambda: {"rows": [{"producer": "Alice", "self": False}]}
        os.environ["RACECAST_PRODUCER_NAME"] = "Manual Override"
        assert m._resolve_producer_name() == "Manual Override"   # no self row -> env wins
        m._PRODUCER_NAME_CACHE = None
        os.environ.pop("RACECAST_PRODUCER_NAME", None)
        assert m._resolve_producer_name() == socket.gethostname()  # then hostname
    finally:
        m.producer_schedule_data = orig
        os.environ.pop("RACECAST_PRODUCER_NAME", None)
        m._PRODUCER_NAME_CACHE = None


def t_announce_takeover_writes_health_event_hermetic():
    orig_resolve = m._resolve_producer_name
    orig_wh = m._active_discord_webhook
    orig_dbpath = m._health_db_path
    with tempfile.TemporaryDirectory() as d:
        dbp = os.path.join(d, "h.db")
        m._resolve_producer_name = lambda: "Mara"          # no sheet fetch
        m._active_discord_webhook = lambda: ("", "")        # no webhook -> no Discord post
        m._health_db_path = lambda: dbp                     # temp DB, never the real runtime
        try:
            _ORIG_ANNOUNCE_TAKEOVER({"producer": "Jens"},
                                    {"stint": 7, "qualifying": False}, "GTEC R4")
            conn = m.hsmod.open_db(dbp)
            rows = m.hsmod.query_events(conn, 0, 1e12)
            conn.close()
            assert len(rows) == 1 and rows[0]["type"] == "takeover"
            assert rows[0]["producer"] == "Mara"
            assert rows[0]["label"] == "Mara took over from Jens"
            assert rows[0]["metadata"] == {"from": "Jens", "stint": 7}
        finally:
            m._resolve_producer_name = orig_resolve
            m._active_discord_webhook = orig_wh
            m._health_db_path = orig_dbpath


def t_resolve_producer_name_tolerates_fetch_failure():
    m._PRODUCER_NAME_CACHE = None
    orig = m.producer_schedule_data
    try:
        def boom():
            raise OSError("network down")
        m.producer_schedule_data = boom
        os.environ["RACECAST_PRODUCER_NAME"] = "Fallback"
        assert m._resolve_producer_name() == "Fallback"
    finally:
        m.producer_schedule_data = orig
        os.environ.pop("RACECAST_PRODUCER_NAME", None)
        m._PRODUCER_NAME_CACHE = None


def t_route_obs_stream_target_is_accepted():
    action = m.route(["obs", "stream-target", "1"])
    assert action["command"] == "obs" and action["verb"] == "stream-target"
    assert action["rest"] == ["1"]


def t_apply_stream_target_happy_path_sets_service_and_hides_key():
    # Seams: fetch(url)->csv text by tab, post(url,obj)->webhook bytes,
    # apply_obs(platform,key)->(ok,note). refresh_env no-op.
    producer_csv = "Part,Producer,MagicDNS,Stream Key\r\n1,Alice,a.ts.net,key1\r\n"
    channel_csv = "Platform,Channel\r\ntwitch,https://twitch.tv/foo\r\n"

    def fetch(url):
        return producer_csv if "Producer" in url else channel_csv

    def post(url, obj):
        assert obj == {"action": "get_stream_key", "ref": "key1"}
        return b'{"ok": true, "action": "get_stream_key", "key": "SECRET"}'

    seen = {}
    def apply_obs(platform, key):
        seen["platform"], seen["key"] = platform, key
        return True, ""

    _saved_id = os.environ.get("RACECAST_SHEET_ID")
    _saved_push = os.environ.get("RACECAST_SHEET_PUSH_URL")
    try:
        os.environ["RACECAST_SHEET_ID"] = "SID"
        os.environ["RACECAST_SHEET_PUSH_URL"] = "https://script.example/exec"
        ok, note = m._apply_stream_target("1", fetch=fetch, post=post,
                                          apply_obs=apply_obs, refresh_env=lambda: None)
        assert ok is True, note
        assert seen == {"platform": "twitch", "key": "SECRET"}
        assert "SECRET" not in note                       # key never surfaced
    finally:
        if _saved_id is None:
            os.environ.pop("RACECAST_SHEET_ID", None)
        else:
            os.environ["RACECAST_SHEET_ID"] = _saved_id
        if _saved_push is None:
            os.environ.pop("RACECAST_SHEET_PUSH_URL", None)
        else:
            os.environ["RACECAST_SHEET_PUSH_URL"] = _saved_push


def _env_run(pairs, fn):
    saved = {k: os.environ.get(k) for k in pairs}
    try:
        os.environ.update(pairs)
        return fn()
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


DUAL_PRODUCER = "Part,Producer,MagicDNS,Stream Key,Twitch Stream Key\r\n1,Me,me.ts.net,yt1,tw1\r\n"
DUAL_CHANNEL = "Platform,Channel\r\nyoutube,@me\r\ntwitch,https://twitch.tv/me\r\n"
SHEET_ENV = {"RACECAST_SHEET_ID": "SID", "RACECAST_SHEET_PUSH_URL": "https://script.example/exec"}


def t_apply_stream_target_solo_dual_uses_simulcast_with_both_keys():
    seen = {}

    def dual(refs, fetch_key, runtime_dir, set_loopback):
        seen["keys"] = {pf: fetch_key(r)[0] for pf, r in refs.items()}
        return True, "stream target set on YouTube and Twitch (simulcast)"

    def post(url, obj):
        return json.dumps({"ok": True, "action": "get_stream_key", "key": "K-" + obj["ref"]}).encode()

    ok, note = _env_run(dict(SHEET_ENV, RACECAST_KIND="solo"), lambda: m._apply_stream_target(
        "1", fetch=lambda u: DUAL_PRODUCER if "Producer" in u else DUAL_CHANNEL, post=post,
        apply_obs=lambda p, k: seen.setdefault("direct", p) and (True, ""),
        refresh_env=lambda: None, apply_dual=dual, apply_loopback=lambda u: (True, "")))
    assert ok and seen == {"keys": {"youtube": "K-yt1", "twitch": "K-tw1"}}, (note, seen)


def t_apply_stream_target_endurance_with_two_channels_stays_direct():
    seen = {}
    ok, note = _env_run(dict(SHEET_ENV, RACECAST_KIND="endurance"), lambda: m._apply_stream_target(
        "1", fetch=lambda u: DUAL_PRODUCER if "Producer" in u else DUAL_CHANNEL,
        post=lambda u, o: b'{"ok": true, "action": "get_stream_key", "key": "K"}',
        apply_obs=lambda p, k: (seen.setdefault("direct", p), (True, ""))[1],
        refresh_env=lambda: None,
        apply_dual=lambda *a: (_ for _ in ()).throw(AssertionError("no simulcast in endurance"))))
    assert ok and seen == {"direct": "youtube"}, (note, seen)


def t_apply_stream_target_solo_single_stops_a_leftover_simulcast():
    seen = {}
    single_channel = "Platform,Channel\r\nyoutube,@me\r\n"
    ok, note = _env_run(dict(SHEET_ENV, RACECAST_KIND="solo"), lambda: m._apply_stream_target(
        "1", fetch=lambda u: DUAL_PRODUCER if "Producer" in u else single_channel,
        post=lambda u, o: b'{"ok": true, "action": "get_stream_key", "key": "K"}',
        apply_obs=lambda p, k: (seen.setdefault("direct", p), (True, ""))[1],
        refresh_env=lambda: None,
        stop_simulcast=lambda d: seen.setdefault("stopped", d)))
    assert ok and seen == {"direct": "youtube", "stopped": m._runtime_base_dir()}, (note, seen)


def t_ensure_simulcast_only_in_dual_mode():
    started = []
    m._ensure_simulcast_for_profile(mode=lambda: ("single", "youtube"),
                                    ensure=lambda d: started.append(d) or ({}, ""))
    assert not started
    m._ensure_simulcast_for_profile(mode=lambda: ("dual", ("youtube", "twitch")),
                                    ensure=lambda d: started.append(d) or ({}, ""))
    assert started == [m._runtime_base_dir()], started


def t_event_stop_never_ends_a_live_simulcast():
    stopped = []
    live = lambda d: {"publishing": True}  # noqa: E731
    kept = m._stop_simulcast(stop=lambda d: stopped.append(d) or True, status=live)
    assert kept is False and not stopped, "OBS still streams through it: the service stays"
    forced = m._stop_simulcast(stop=lambda d: stopped.append(d) or True, status=live, force=True)
    idle = m._stop_simulcast(stop=lambda d: stopped.append(d) or True,
                             status=lambda d: {"publishing": False})
    assert forced and idle and len(stopped) == 2, stopped


def t_simulcast_status_data_names_states_without_keys():
    d = m.simulcast_status_data(status=lambda rt: {"publishing": True, "targets": {
        "youtube": {"state": "live", "error": "", "bytes": 5}}})
    assert d == {"ok": True, "running": True, "publishing": True,
                 "targets": {"youtube": {"state": "live", "error": ""}}}, d
    assert m.simulcast_status_data(status=lambda rt: None)["running"] is False


def t_simulcast_routes_status_stop_and_the_hidden_run():
    assert m.route(["simulcast", "status"])["verb"] == "status"
    assert m.route(["simulcast", "run", "--runtime-dir", "x"])["rest"] == ["--runtime-dir", "x"]
    try:
        m.route(["simulcast", "start"])
    except ValueError:
        return
    raise AssertionError("simulcast start is not a verb: relay start starts it")


def t_apply_stream_target_no_ref_is_clear_error():
    producer_csv = "Part,Producer,MagicDNS,Stream Key\r\n1,Alice,a.ts.net,\r\n"
    channel_csv = "Platform,Channel\r\ntwitch,x\r\n"
    _saved_id = os.environ.get("RACECAST_SHEET_ID")
    _saved_push = os.environ.get("RACECAST_SHEET_PUSH_URL")
    try:
        os.environ["RACECAST_SHEET_ID"] = "SID"
        os.environ["RACECAST_SHEET_PUSH_URL"] = "https://script.example/exec"
        ok, note = m._apply_stream_target(
            "1", fetch=lambda u: producer_csv if "Producer" in u else channel_csv,
            post=lambda u, o: b"{}", apply_obs=lambda p, k: (True, ""),
            refresh_env=lambda: None)
        assert ok is False and "reference" in note.lower()
    finally:
        if _saved_id is None:
            os.environ.pop("RACECAST_SHEET_ID", None)
        else:
            os.environ["RACECAST_SHEET_ID"] = _saved_id
        if _saved_push is None:
            os.environ.pop("RACECAST_SHEET_PUSH_URL", None)
        else:
            os.environ["RACECAST_SHEET_PUSH_URL"] = _saved_push


def t_apply_stream_target_webhook_error_surfaces_and_skips_obs():
    producer_csv = "Part,Producer,MagicDNS,Stream Key\r\n1,Alice,a.ts.net,key1\r\n"
    channel_csv = "Platform,Channel\r\ntwitch,x\r\n"
    _saved_id = os.environ.get("RACECAST_SHEET_ID")
    _saved_push = os.environ.get("RACECAST_SHEET_PUSH_URL")
    called = {"obs": 0}
    def apply_obs(p, k):
        called["obs"] += 1; return True, ""
    try:
        os.environ["RACECAST_SHEET_ID"] = "SID"
        os.environ["RACECAST_SHEET_PUSH_URL"] = "https://script.example/exec"
        ok, note = m._apply_stream_target(
            "1", fetch=lambda u: producer_csv if "Producer" in u else channel_csv,
            post=lambda u, o: b'{"ok": false, "error": "no key for ref \'key1\'"}',
            apply_obs=apply_obs, refresh_env=lambda: None)
        assert ok is False and "no key" in note
        assert called["obs"] == 0                          # never touched OBS
    finally:
        if _saved_id is None:
            os.environ.pop("RACECAST_SHEET_ID", None)
        else:
            os.environ["RACECAST_SHEET_ID"] = _saved_id
        if _saved_push is None:
            os.environ.pop("RACECAST_SHEET_PUSH_URL", None)
        else:
            os.environ["RACECAST_SHEET_PUSH_URL"] = _saved_push


def t_part_index_default_and_parse():
    assert m._part_index([]) == 1
    assert m._part_index(["--part", "2"]) == 2
    assert m._part_index(["--part=3"]) == 3


def t_part_index_rejects_bad():
    for bad in (["--part", "0"], ["--part", "x"], ["--part=-1"]):
        try:
            m._part_index(bad)
            raise AssertionError("expected SystemExit for {!r}".format(bad))
        except SystemExit:
            pass


def t_write_part_reset_writes_file():
    d = tempfile.mkdtemp()
    orig = m._runtime_dir
    m._runtime_dir = lambda: d
    try:
        m._write_part_reset(2)
        with open(m._part_path(), encoding="utf-8") as fh:
            assert json.load(fh) == {"index": 2, "live": False, "mode": "race", "event_mode": "race"}
        m._write_part_reset(1, "qualifying")
        with open(m._part_path(), encoding="utf-8") as fh:
            assert json.load(fh) == {"index": 1, "live": False, "mode": "qualifying", "event_mode": "qualifying"}
    finally:
        m._runtime_dir = orig


def t_discord_autojoin_gate():
    assert m._discord_autojoin_enabled({}) is True                       # default on
    assert m._discord_autojoin_enabled({"RACECAST_DISCORD_AUTOJOIN": "0"}) is False
    assert m._discord_autojoin_enabled({"RACECAST_DISCORD_AUTOJOIN": "1"}) is True


def t_collection_switch_enabled_default_on_and_optout():
    orig = m._machine_env_value
    try:
        m._machine_env_value = lambda name: ""                 # unset -> default on
        assert m._collection_switch_enabled() is True
        for off in ("0", "false", "no", "off", " OFF ", "False"):
            m._machine_env_value = lambda name, v=off: v
            assert m._collection_switch_enabled() is False, off
        for on in ("1", "true", "yes", "on", "anything"):
            m._machine_env_value = lambda name, v=on: v
            assert m._collection_switch_enabled() is True, on
    finally:
        m._machine_env_value = orig


def t_standby_on_start_enabled_default_on_and_optout():
    orig = m._machine_env_value
    try:
        m._machine_env_value = lambda name: ""                 # unset -> default on
        assert m._standby_on_start_enabled() is True
        for off in ("0", "false", "no", "off", " OFF ", "False"):
            m._machine_env_value = lambda name, v=off: v
            assert m._standby_on_start_enabled() is False, off
        for on in ("1", "true", "yes", "on", "anything"):
            m._machine_env_value = lambda name, v=on: v
            assert m._standby_on_start_enabled() is True, on
    finally:
        m._machine_env_value = orig


def _obsws_module():
    SCRIPTS = os.path.join(ROOT, "src", "scripts")
    if SCRIPTS not in sys.path:
        sys.path.insert(0, SCRIPTS)
    import obs_ws
    return obs_ws


def t_check_scene_collection_switches_on_mismatch_when_enabled():
    obs_ws = _obsws_module()
    expected = "GT Racing Endurance — demo"
    st = obs_ws.scene_collection_status(
        "Old League", ["Old League", expected], expected=expected)   # mismatch, present
    calls = {}
    saved = (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
             m._active_obs_collection, m._collection_switch_enabled)
    try:
        obs_ws.get_scene_collection = lambda **kw: (st, "")
        def _fake_set(name, **kw):
            calls["name"] = name
            return (True, "")
        obs_ws.set_scene_collection = _fake_set
        m._active_obs_collection = lambda: expected
        m._collection_switch_enabled = lambda: True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m._check_scene_collection()
        assert calls.get("name") == expected, calls
        assert "switched to" in buf.getvalue(), buf.getvalue()
    finally:
        (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
         m._active_obs_collection, m._collection_switch_enabled) = saved


def t_check_scene_collection_warns_not_switches_when_disabled():
    obs_ws = _obsws_module()
    expected = "GT Racing Endurance — demo"
    st = obs_ws.scene_collection_status(
        "Old League", ["Old League", expected], expected=expected)
    calls = {}
    saved = (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
             m._active_obs_collection, m._collection_switch_enabled)
    try:
        obs_ws.get_scene_collection = lambda **kw: (st, "")
        def _fake_set(name, **kw):
            calls["name"] = name
            return (True, "")
        obs_ws.set_scene_collection = _fake_set
        m._active_obs_collection = lambda: expected
        m._collection_switch_enabled = lambda: False              # kill-switch
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m._check_scene_collection()
        assert "name" not in calls, "must not switch when disabled"
        out = buf.getvalue()
        assert "WARNING" in out and expected in out, out
    finally:
        (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
         m._active_obs_collection, m._collection_switch_enabled) = saved


def t_check_scene_collection_warns_when_switch_fails():
    obs_ws = _obsws_module()
    expected = "GT Racing Endurance — demo"
    st = obs_ws.scene_collection_status(
        "Old League", ["Old League", expected], expected=expected)   # mismatch, present
    calls = {}
    saved = (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
             m._active_obs_collection, m._collection_switch_enabled)
    try:
        obs_ws.get_scene_collection = lambda **kw: (st, "")
        def _fake_set(name, **kw):
            calls["name"] = name
            return (False, "output active")
        obs_ws.set_scene_collection = _fake_set
        m._active_obs_collection = lambda: expected
        m._collection_switch_enabled = lambda: True
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            m._check_scene_collection()
        assert calls.get("name") == expected, calls
        out = buf.getvalue()
        assert "Could not switch" in out and "output active" in out, out
    finally:
        (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
         m._active_obs_collection, m._collection_switch_enabled) = saved


def t_event_stop_reports_then_tears_down():
    calls = []
    saved = (m._build_report_file, m._send_report_core, m.relay_stop,
              m.companion_stop, m.streams_stop, m._streams_static_dir,
              m._relay_is_alive, m._event_stop_review, m._driver_telemetry_env, m._runtime_dir)
    tmp = tempfile.mkdtemp()
    with open(os.path.join(tmp, "profile.env"), "w", encoding="utf-8") as fh:
        fh.write("DRIVER_TELEMETRY=on\n")
    try:
        m._driver_telemetry_env = lambda rc: os.path.join(tmp, "profile.env")
        m._runtime_dir = lambda: tmp
        m._event_stop_review = lambda: calls.append("review")
        m._build_report_file = lambda: (calls.append("build"),
                                         {"path": "/tmp/r.html", "summary": "s",
                                          "report": {"x": 1}})[1]
        m._send_report_core = lambda p, report=None, window=None: calls.append("send")
        m.relay_stop = lambda a: calls.append("relay_stop")
        m.companion_stop = lambda a: calls.append("companion_stop")
        m.streams_stop = lambda a: calls.append("streams_stop")
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"   # no feed pids
        m._relay_is_alive = lambda: True                 # a live event to stop
        m._write_session_start()

        m.event_stop([])
        assert calls.index("send") < calls.index("relay_stop")   # report BEFORE teardown
        assert "build" in calls and "relay_stop" in calls
        # relay is stopped LAST: on Windows the spawned `event stop` is a child of
        # the relay and relay_stop's `taskkill /T` would kill it mid-teardown, so
        # companion/streams cleanup must finish first.
        assert calls.index("companion_stop") < calls.index("relay_stop")
        assert calls.index("review") < calls.index("relay_stop"), "the race review is made before the relay stops"

        calls.clear()
        m.event_stop(["--no-report"])
        assert "build" not in calls and "send" not in calls and "review" not in calls
        assert "relay_stop" in calls
        with open(os.path.join(tmp, "session.json"), encoding="utf-8") as fh:
            assert json.load(fh).get("stop"), "the stop is on record for a review made later"
    finally:
        (m._build_report_file, m._send_report_core, m.relay_stop,
         m.companion_stop, m.streams_stop, m._streams_static_dir,
         m._relay_is_alive, m._event_stop_review, m._driver_telemetry_env, m._runtime_dir) = saved


def t_event_stop_makes_the_race_review_of_the_current_recording():
    import race_recording
    saved = (m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json)
    with tempfile.TemporaryDirectory() as d:
        try:
            m._runtime_dir = lambda: d
            m._active_config = lambda: None
            m._report_event_title = lambda: "Spa 6h"
            m._relay_post_json = lambda *_a, **_k: {"ok": True}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                m._event_stop_review()
            assert buf.getvalue() == "race review: skipped (no event to review: none was started on this machine).\n", \
                buf.getvalue()
            buf = io.StringIO()
            store = race_recording.open_current(d, 1796493600.0)
            store.add_sample(1796493605.0, {"state": "racing", "red_flag": None, "rows": []})
            store.close()
            with contextlib.redirect_stdout(buf):
                m._event_stop_review()
            out = buf.getvalue()
            path = os.path.join(d, "reviews", "race-review-20261205-180000.html")
            assert os.path.isfile(path) and "Race review written -> " + path in out, out
            with open(path, encoding="utf-8") as fh:
                assert "Spa 6h" in fh.read(), "the current recording carries the event title"
        finally:
            m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json = saved


def t_an_event_without_a_race_recording_gets_its_review_from_the_audit_and_the_drivers_laps():
    import driver_race
    import race_review
    saved = (m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json, m._report_telemetry,
             m.time.time)
    lap = {"n": 1, "ts": 1796493700.0, "rec": "20261205-175500", "session": 1, "lap": 1, "time_s": 91.234,
           "status": "counted", "reason": "", "counted": True, "car": "Porsche 911 RSR",
           "track": "Grand Valley - Highway 1", "position": 14, "cars": 16, "pit": False, "pit_entry_lap": None, "timed": True}
    with tempfile.TemporaryDirectory() as d:
        try:
            windows, posts = [], []
            m._runtime_dir = lambda: d
            m._active_config = lambda: None
            m._report_event_title = lambda: "Solo night"
            m._relay_post_json = lambda *a, **k: posts.append(a) or {"ok": True}
            m._report_telemetry = lambda frm, to: windows.append((frm, to)) or {"laps": [lap]}
            m.time.time = lambda: 1796493000.0   # 2026-12-05 17:50:00 UTC
            driver_race.append_audit(d, "producer", "new_event")
            driver_race.append_audit(d, "rc:Anna", "hud_message", text="Formation Lap")
            m._write_session_start()
            m.time.time = lambda: 1796496600.0
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                m._event_stop_review()
            path = os.path.join(d, "reviews", "race-review-20261205-175000-event.html")
            assert "Race review written -> " + path in buf.getvalue() and os.path.isfile(path), buf.getvalue()
            assert not posts, "without a recording the relay holds no laps to flush"
            assert windows == [(1796493000.0, 1796496600.0)], f"the laps from the event's start until now: {windows}"
            with open(path, encoding="utf-8") as fh:
                page = fh.read()
            data = race_review.unpack(page.split('type="application/octet-stream">')[1].split("<")[0])
            assert [r["action"] for r in data["audit"]] == ["new_event", "hud_message"], data["audit"]
            assert data["own_laps"][0]["laps"][0]["time_ms"] == 91234 and data["title"] == "Solo night", data
            m._write_session_stop()
            m.time.time = lambda: 1796583000.0   # a day later
            r = m.race_review_make_data()
            assert r["ok"] and r["path"] == path, "Make after the stop writes the same event's file"
            assert windows[-1] == (1796493000.0, 1796496600.0), \
                f"laps driven after Stop event never reach its review: {windows[-1]}"
            listed = m.race_review_list_data()
            assert listed["items"][0]["event"] and listed["items"][0]["review"] == os.path.basename(path), listed
            with open(path, encoding="utf-8") as fh:
                before = fh.read()
            m._start_driver_invite(False, path=os.path.join(d, "driver-invite.json"), race_data=False)
            m.time.time = lambda: 1796590200.0
            r = m.race_review_make_data()
            late = os.path.join(d, "reviews", "race-review-20261206-185000-event.html")
            assert r["ok"] and r["path"] == late, f"an event taken over gets its own file from its start here: {r}"
            assert windows[-1] == (1796583000.0, 1796590200.0), windows[-1]
            with open(path, encoding="utf-8") as fh:
                assert fh.read() == before, "the last event's review is never rewritten"
            with open(late, encoding="utf-8") as fh:
                data = race_review.unpack(fh.read().split('type="application/octet-stream">')[1].split("<")[0])
            assert data["audit"] == [], f"none of the last event's lines: {data['audit']}"
            bad = m.race_review_make_data("race-recording-20261205-180000.sqlite")
            assert not bad["ok"] and "no such recording" in bad["error"], "a named recording never falls back"
        finally:
            (m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json, m._report_telemetry,
             m.time.time) = saved


def t_event_stop_writes_the_held_laps_before_the_race_review():
    import race_recording
    import race_review
    saved = (m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json)
    with tempfile.TemporaryDirectory() as d:
        try:
            m._runtime_dir = lambda: d
            m._active_config = lambda: None
            m._report_event_title = lambda: ""
            store = race_recording.open_current(d, 1796493600.0)
            store.add_sample(1796493605.0, {"state": "racing", "red_flag": None, "rows": []})
            store.close()
            posted = []

            def relay(url, payload, timeout=3):
                posted.append((url, payload))
                held = race_recording.open_current(d, 1796493600.0)
                held.add_laps([{"entry": "7", "driver": "D", "ms": 90000, "lap": 9, "t": 1796493604.0}])
                held.close()
                return {"ok": True}
            m._relay_post_json = relay
            with contextlib.redirect_stdout(io.StringIO()):
                m._event_stop_review()
            assert [p for u, p in posted if u.endswith("/drivers/race/recording")] == [{"action": "flush"}], posted
            with open(os.path.join(d, "reviews", "race-review-20261205-180000.html"), encoding="utf-8") as fh:
                page = fh.read()
            data = race_review.unpack(page.split('type="application/octet-stream">')[1].split("<")[0])
            assert [x["ms"] for x in data["laps"]] == [90000], f"the held lap is in the review: {data['laps']}"

            m._relay_post_json = lambda *_a, **_k: {"ok": False, "error": "the recording dropped the held laps"}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                m._event_stop_review()
            out = buf.getvalue()
            assert "the last laps may be missing (the recording dropped the held laps)" in out, out
            assert "Race review written" in out, "a failed flush only says so, the review is still made"

            def down(url, payload, timeout=3):
                raise OSError("relay down")
            m._relay_post_json = down
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                m._event_stop_review()
            assert "Race review written" in buf.getvalue(), "a relay that does not answer never blocks the review"
        finally:
            m._runtime_dir, m._active_config, m._report_event_title, m._relay_post_json = saved


def t_event_stop_report_failure_still_tears_down():
    calls = []
    saved = (m._build_report_file, m.relay_stop, m.companion_stop,
              m.streams_stop, m._streams_static_dir, m._relay_is_alive, m._event_stop_review)
    try:
        m._event_stop_review = lambda: None
        def boom():
            raise RuntimeError("no health data")
        m._build_report_file = boom
        m.relay_stop = lambda a: calls.append("relay_stop")
        m.companion_stop = lambda a: calls.append("companion_stop")
        m.streams_stop = lambda a: None
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"
        m._relay_is_alive = lambda: True
        m.event_stop([])                       # must not raise
        assert "relay_stop" in calls
    finally:
        (m._build_report_file, m.relay_stop, m.companion_stop,
         m.streams_stop, m._streams_static_dir, m._relay_is_alive, m._event_stop_review) = saved


def t_discord_autoleave_gate():
    assert m._discord_autoleave_enabled({}) is True                         # default on
    assert m._discord_autoleave_enabled({"RACECAST_DISCORD_AUTOLEAVE": "0"}) is False
    assert m._discord_autoleave_enabled({"RACECAST_DISCORD_AUTOLEAVE": "1"}) is True


def t_discord_autoleave_noop_without_creds():
    # flag on (default) but no CLIENT_ID/SECRET -> never builds a client, never raises.
    saved_env = {k: os.environ.get(k) for k in
                 ("RACECAST_DISCORD_AUTOLEAVE", "RACECAST_DISCORD_CLIENT_ID",
                  "RACECAST_DISCORD_CLIENT_SECRET")}
    saved_client = m._discord_voice_client
    try:
        os.environ.pop("RACECAST_DISCORD_AUTOLEAVE", None)                  # default on
        os.environ.pop("RACECAST_DISCORD_CLIENT_ID", None)
        os.environ.pop("RACECAST_DISCORD_CLIENT_SECRET", None)

        def _boom():
            raise AssertionError("must not build a voice client without creds")
        m._discord_voice_client = _boom
        m._discord_autoleave()                                     # must be a silent no-op
    finally:
        m._discord_voice_client = saved_client
        for k, v in saved_env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def t_event_stop_calls_discord_autoleave():
    calls = []
    saved = (m._build_report_file, m._send_report_core, m.relay_stop,
             m.companion_stop, m.streams_stop, m._streams_static_dir,
             m._discord_autoleave, m._relay_is_alive, m._event_stop_review)
    try:
        m._event_stop_review = lambda: None
        m._build_report_file = lambda: {"path": "/tmp/r.html", "summary": "s",
                                        "report": {}}
        m._send_report_core = lambda p, report=None, window=None: None
        m.relay_stop = lambda a: None
        m.companion_stop = lambda a: None
        m.streams_stop = lambda a: None
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"
        m._discord_autoleave = lambda: calls.append("autoleave")
        m._relay_is_alive = lambda: True
        m.event_stop([])
        assert "autoleave" in calls
    finally:
        (m._build_report_file, m._send_report_core, m.relay_stop,
         m.companion_stop, m.streams_stop, m._streams_static_dir,
         m._discord_autoleave, m._relay_is_alive, m._event_stop_review) = saved


def t_event_stop_noop_when_already_stopped():
    # The last-part auto-stop (STOP PART Q) already fired `event stop` with its
    # report and teardown. A SECOND stop, such as Control Center "Stop Event"
    # afterwards, runs with the relay already gone and MUST NOT regenerate and
    # re-send a report: relay down means no commentator names and no qualifying
    # marker, a worse report overwriting the good one. With no live relay, event
    # stop is a no-op: no report, no send, no teardown, no autoleave. (#524)
    calls = []
    saved = (m._relay_is_alive, m._build_report_file, m._send_report_core,
             m.relay_stop, m.companion_stop, m.streams_stop, m._discord_autoleave)
    try:
        m._relay_is_alive = lambda: False            # event already stopped
        m._build_report_file = lambda: calls.append("build") or {"path": "", "summary": ""}
        m._send_report_core = lambda p, report=None, window=None: calls.append("send")
        m.relay_stop = lambda a: calls.append("relay_stop")
        m.companion_stop = lambda a: calls.append("companion_stop")
        m.streams_stop = lambda a: calls.append("streams_stop")
        m._discord_autoleave = lambda: calls.append("autoleave")
        m.event_stop([])
        assert calls == [], "already-stopped event stop must be a no-op, got: {}".format(calls)
    finally:
        (m._relay_is_alive, m._build_report_file, m._send_report_core,
         m.relay_stop, m.companion_stop, m.streams_stop, m._discord_autoleave) = saved


def t_qualifying_title_marks_when_qualifying():
    orig = m._relay_schedule_mode
    try:
        m._relay_schedule_mode = lambda: "qualifying"
        assert m._qualifying_title("Le Mans 24h") == "Le Mans 24h — Qualifying"
        assert m._qualifying_title("") == "Qualifying"
        m._relay_schedule_mode = lambda: "race"
        assert m._qualifying_title("Le Mans 24h") == "Le Mans 24h"
        m._relay_schedule_mode = lambda: None
        assert m._qualifying_title("Le Mans 24h") == "Le Mans 24h"
    finally:
        m._relay_schedule_mode = orig


def t_report_log_is_fresh_window_gate():
    # The freshness gate keeps a file only if its mtime is within the report
    # session (>= start - grace). since=None keeps everything. (#519)
    g = m.REPORT_LOG_FRESHNESS_GRACE_S
    assert m._report_log_is_fresh(0.0, None) is True            # no window -> keep all
    assert m._report_log_is_fresh(1000.0, 1000.0) is True       # exactly at start
    assert m._report_log_is_fresh(1000.0 - g - 1, 1000.0) is False   # older than grace -> stale
    assert m._report_log_is_fresh(1000.0 - g + 1, 1000.0) is True    # within grace
    assert m._report_log_is_fresh(5000.0, 1000.0) is True       # written during the session


def t_report_log_files_drops_stale_source():
    # A leftover current file from a source that did NOT run this session (e.g. a
    # weeks-old runtime/static/logs/feed_*.log from a one-off `racecast streams`
    # test) must not ride along in an unrelated event's report bundle (#519).
    with tempfile.TemporaryDirectory() as d:
        fresh = os.path.join(d, "relay.log")
        stale = os.path.join(d, "feed_53001.log")
        for p in (fresh, stale):
            with open(p, "w") as fh:
                fh.write("x")
        now = time.time()
        os.utime(fresh, (now, now))
        os.utime(stale, (now - 40 * 86400, now - 40 * 86400))   # 40 days old
        saved = m._log_sources
        try:
            m._log_sources = lambda: {"relay": {"files": lambda: [fresh]},
                                      "streams": {"files": lambda: [stale]}}
            # windowed: the 40-day-old streams leftover is excluded
            pairs = m._report_log_files(since=now - 3600)
            assert (("relay", fresh) in pairs) and (("streams", stale) not in pairs), pairs
            # no window -> back-compat, both included
            all_pairs = m._report_log_files()
            assert (("relay", fresh) in all_pairs) and (("streams", stale) in all_pairs)
        finally:
            m._log_sources = saved
def t_profile_env_vars_includes_kind():
    class _RC:  # minimal ResolvedConfig stand-in
        sheet_id = "abc"; sheet_push_url = ""; intro_url = ""; outro_url = ""
        trailer_url = ""
        discord_webhook_url = ""; obs_collection = ""; console_secret = ""
        discord_client_id = ""; discord_client_secret = ""; discord_voice_url = ""
        event_title = ""; graphics_take = ""; name = "Solo League"; logo_path = ""; kind = "solo"
        template = ""; telemetry_record = ""; profile_dir = ""
        timing_host_account_id = timing_host_api_token = timing_host_publish_key = ""
        timing_host_url = ""
    env = m._profile_env_vars(_RC())
    assert env["RACECAST_KIND"] == "solo"
    assert env["RACECAST_SHEET_ID"] == "abc"


def t_profile_env_vars_includes_template():
    # solo + a chosen starter template -> RACECAST_TEMPLATE flows to the child env
    # (setup-assets.py reads it to pick GT_Racing_Solo_Commentary/GT_Racing_Solo_POV, #303).
    rc = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc",
                               kind="solo", template="pov")
    assert m._profile_env_vars(rc)["RACECAST_TEMPLATE"] == "pov"
    # endurance profiles leave template empty -> filtered out (byte-identical env)
    rc2 = m.pcfg.ResolvedConfig(profile="demo", name="Demo", sheet_id="abc")
    assert "RACECAST_TEMPLATE" not in m._profile_env_vars(rc2)


def t_env_upsert_preserves_other_keys():
    # env_upsert_data must overlay ONLY the given keys. env_write_data (the
    # underlying writer) treats its entries as the complete set and drops any
    # unlisted real key, which would silently delete e.g. RACECAST_OBS_WS_PASSWORD
    # if a naive two-key write were used to persist device selection (#304).
    d = tempfile.mkdtemp(prefix="racecast-envupsert-")
    p = os.path.join(d, ".env")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("# machine knobs\nRACECAST_OBS_WS_PASSWORD=secret\nRACECAST_UI_PORT=8089\n")
    res = m.env_upsert_data({"RACECAST_WEBCAM": "cam0", "RACECAST_CAPTURE": "cap1"}, path=p)
    assert res["ok"], res
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "RACECAST_OBS_WS_PASSWORD=secret" in text   # unrelated key preserved
    assert "RACECAST_UI_PORT=8089" in text
    assert "RACECAST_WEBCAM=cam0" in text
    assert "RACECAST_CAPTURE=cap1" in text
    assert "# machine knobs" in text                   # comment preserved


def t_env_upsert_updates_existing_key_in_place():
    d = tempfile.mkdtemp(prefix="racecast-envupsert2-")
    p = os.path.join(d, ".env")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("RACECAST_WEBCAM=old\nRACECAST_UI_PORT=8089\n")
    m.env_upsert_data({"RACECAST_WEBCAM": "new"}, path=p)
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "RACECAST_WEBCAM=new" in text and "RACECAST_WEBCAM=old" not in text
    assert "RACECAST_UI_PORT=8089" in text


def t_env_upsert_rejects_foreign_key_clearly():
    # A machine .env that already holds a non-RACECAST_ key (should never happen,
    # but the editor/device-scan must not blow up with the raw env_write_data
    # wording) gets a clear, device-context error and writes nothing. (#304)
    d = tempfile.mkdtemp(prefix="racecast-envupsert-foreign-")
    p = os.path.join(d, ".env")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("FOO=bar\nRACECAST_UI_PORT=8089\n")
    with open(p, encoding="utf-8") as fh:
        before = fh.read()
    res = m.env_upsert_data({"RACECAST_WEBCAM": "x"}, path=p)
    assert not res["ok"]
    assert "could not be saved" in res["error"]
    with open(p, encoding="utf-8") as fh:
        after = fh.read()
    assert after == before                            # nothing written


def t_resolve_device_selection_by_index_and_id():
    devs = [{"name": "FaceTime", "value": "0x14000000"},
            {"name": "Elgato HD60", "value": "0x14200000"}]
    assert m.resolve_device_selection(devs, "1") == ("0x14000000", None)   # 1-based index
    assert m.resolve_device_selection(devs, "2") == ("0x14200000", None)
    assert m.resolve_device_selection(devs, "Elgato") == ("0x14200000", None)  # name substring
    assert m.resolve_device_selection(devs, "0x14000000") == ("0x14000000", None)  # exact value
    val, err = m.resolve_device_selection(devs, "9")
    assert val is None and "out of range" in err
    val, err = m.resolve_device_selection(devs, "nosuch")
    assert val is None and err
    assert m.resolve_device_selection(devs, "") == (None, None)   # blank = skip/leave


def t_parse_device_scan_args_mic():
    # --mic is a third recognized flag alongside --webcam/--capture, mapping to
    # writing RACECAST_MIC via env_upsert_data, which preserves other keys. (#307)
    assert m._parse_device_scan_args([]) == (None, None, None, None, None)
    assert m._parse_device_scan_args(["--mic", "2"]) == (None, None, "2", None, None)
    assert m._parse_device_scan_args(
        ["--webcam", "1", "--capture", "2", "--mic", "3"]) == ("1", "2", "3", None, None)
    try:
        m._parse_device_scan_args(["--bogus", "x"])
        raise AssertionError("expected ValueError for an unrecognized flag")
    except ValueError:
        pass  # expected: unrecognized flag


def t_parse_device_scan_args_tyres():
    # --tyres is a fourth recognized flag (VIDEO device, resolves against
    # the same enumerated video list as --webcam/--capture), mapping to writing
    # RACECAST_TYRES_CAPTURE.
    assert m._parse_device_scan_args(["--tyres", "2"]) == (None, None, None, "2", None)
    assert m._parse_device_scan_args(
        ["--webcam", "1", "--tyres", "3"]) == ("1", None, None, "3", None)


def t_device_scan_stores_the_radio_output_by_name():
    import obs_ws
    assert m._parse_device_scan_args(["--radio-output", "cable"]) == (
        None, None, None, None, "cable")
    cable = "CABLE Input (VB-Audio Virtual Cable)"
    written = {}
    saved = obs_ws.probe_device_options, m.env_upsert_data
    obs_ws.probe_device_options = lambda *a, **k: {
        "devices": [], "note": "", "mic": [], "mic_note": "", "output_note": "",
        "output": [{"name": "Default", "value": "default"}, {"name": cable, "value": "{id}"}]}
    m.env_upsert_data = lambda updates: written.update(updates) or {"ok": True}
    try:
        m.device_scan_cmd(["--radio-output", "cable"])
        assert written == {"RACECAST_RADIO_OUTPUT": cable}
        m.device_scan_cmd(["--radio-output", "default"])
        assert written == {"RACECAST_RADIO_OUTPUT": "default"}, "the system default stays selectable"
    finally:
        obs_ws.probe_device_options, m.env_upsert_data = saved


def t_devices_write_data_accepts_the_radio_output():
    p = os.path.join(tempfile.mkdtemp(prefix="racecast-devwrite-radio-"), ".env")
    open(p, "w", encoding="utf-8").close()
    res = m.devices_write_data(None, None, radio_output="CABLE Input (VB-Audio Virtual Cable)", path=p)
    assert res["ok"], res
    with open(p, encoding="utf-8") as fh:
        assert "RACECAST_RADIO_OUTPUT=CABLE Input (VB-Audio Virtual Cable)" in fh.read()


def t_devices_write_data_accepts_mic():
    # devices_write_data (the /api/devices/select backing) accepts a mic value and
    # upserts RACECAST_MIC without disturbing unrelated .env keys (#307).
    d = tempfile.mkdtemp(prefix="racecast-devwrite-mic-")
    p = os.path.join(d, ".env")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("RACECAST_OBS_WS_PASSWORD=secret\n")
    res = m.devices_write_data(None, None, "MIC-ID", path=p)
    assert res["ok"], res
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "RACECAST_MIC=MIC-ID" in text


def t_devices_write_data_accepts_tyres():
    # devices_write_data accepts a tyres/fuel capture value and upserts
    # RACECAST_TYRES_CAPTURE (Control Center parity with device-scan --tyres).
    d = tempfile.mkdtemp(prefix="racecast-devwrite-tyres-")
    p = os.path.join(d, ".env")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("RACECAST_OBS_WS_PASSWORD=secret\n")
    res = m.devices_write_data(None, None, None, "TYRE-ID", path=p)
    assert res["ok"], res
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "RACECAST_TYRES_CAPTURE=TYRE-ID" in text
    assert "RACECAST_OBS_WS_PASSWORD=secret" in text        # unrelated key preserved
    assert "RACECAST_OBS_WS_PASSWORD=secret" in text


def t_devices_enumerate_data_maps_probe_result():
    import obs_ws
    saved = obs_ws.probe_device_options
    obs_ws.probe_device_options = lambda *a, **k: {
        "devices": [{"name": "Cam", "value": "0x1", "enabled": True}],
        "note": "",
        "mic": [{"name": "Mic", "value": "uid", "enabled": True}],
        "mic_note": "audio note",
        "output": [{"name": "Default", "value": "default", "enabled": True},
                   {"name": "Cable", "value": "{id}", "enabled": True}],
        "output_note": ""}
    try:
        out = m.devices_enumerate_data()
    finally:
        obs_ws.probe_device_options = saved
    assert out["ok"] is True                       # ok reflects the video note only
    assert out["devices"] == [{"name": "Cam", "value": "0x1"}]
    assert out["note"] == ""
    assert out["mic"] == [{"name": "Mic", "value": "uid"}]
    assert out["mic_note"] == "audio note"
    assert out["output"] == [{"name": "Default", "value": "default"},
                             {"name": "Cable", "value": "Cable"}], "ffplay opens a device by name"


def t_devices_enumerate_data_note_sets_ok_false():
    import obs_ws
    saved = obs_ws.probe_device_options
    obs_ws.probe_device_options = lambda *a, **k: {
        "devices": [], "note": "OBS unreachable", "mic": [], "mic_note": "OBS unreachable"}
    try:
        out = m.devices_enumerate_data()
    finally:
        obs_ws.probe_device_options = saved
    assert out["ok"] is False
    assert out["note"] == "OBS unreachable"


def t_route_device_scan():
    # device-scan is a single-word command (like freeport/links) that forwards
    # any flags (--webcam/--capture) straight through to device_scan_cmd (#304).
    assert m.route(["device-scan"]) == {"kind": "device-scan", "rest": []}
    assert m.route(["device-scan", "--webcam", "1", "--capture", "2"]) == \
        {"kind": "device-scan", "rest": ["--webcam", "1", "--capture", "2"]}


def t_resolve_console_prefers_relay():
    # A running relay that already latched a console short-circuits the scan.
    out = m.resolve_console(
        relay_get=lambda: {"source": "192.168.1.42"},
        discover=lambda **k: (_ for _ in ()).throw(AssertionError("must not scan")))
    assert out == {"consoles": ["192.168.1.42"], "note": "", "from_relay": True}


def t_resolve_console_scans_when_no_relay():
    # No relay (relay_get returns None) -> fall through to the scanner.
    out = m.resolve_console(
        relay_get=lambda: None,
        discover=lambda **k: {"consoles": ["192.168.1.50"], "note": ""})
    assert out == {"consoles": ["192.168.1.50"], "note": "", "from_relay": False}


def t_resolve_console_scans_when_relay_unlatched():
    # Relay up but telemetry not yet latched (source None) -> scan.
    out = m.resolve_console(
        relay_get=lambda: {"source": None},
        discover=lambda **k: {"consoles": [], "note": "nope"})
    assert out == {"consoles": [], "note": "nope", "from_relay": False}


def t_route_gt7_discover():
    assert m.route(["gt7-discover"]) == {"kind": "gt7-discover", "rest": []}
    assert m.route(["gt7-discover", "--save", "--timeout", "6"]) == \
        {"kind": "gt7-discover", "rest": ["--save", "--timeout", "6"]}


def t_parse_gt7_discover_args():
    assert m._parse_gt7_discover_args([]) == (False, False, 4.0, None)
    assert m._parse_gt7_discover_args(["--save"]) == (True, False, 4.0, None)
    assert m._parse_gt7_discover_args(["--print"]) == (False, True, 4.0, None)
    assert m._parse_gt7_discover_args(["--timeout", "6"]) == (False, False, 6.0, None)
    assert m._parse_gt7_discover_args(["--pick", "2"]) == (False, False, 4.0, "2")
    try:
        m._parse_gt7_discover_args(["--nope"])
    except ValueError as e:
        assert "usage:" in str(e)
    else:
        raise AssertionError("expected ValueError")


def t_ps_ip_write_validates_and_upserts(tmp_path=None):
    fd, path = tempfile.mkstemp(suffix=".env"); os.close(fd)
    try:
        bad = m.ps_ip_write_data("not a host!", path=path)
        assert bad["ok"] is False and "invalid" in bad["error"].lower()
        good = m.ps_ip_write_data("192.168.1.42", path=path)
        assert good["ok"] is True
        with open(path, encoding="utf-8") as f:
            assert "RACECAST_GT7_PS_IP=192.168.1.42" in f.read()
    finally:
        os.remove(path)


def t_env_edit_reaches_services_the_control_center_starts_later():
    env = {"RACECAST_GT7_FORWARD": "10.0.0.5:1", "RACECAST_OLD": "x", "RACECAST_REAL": "shell"}
    before = {"RACECAST_GT7_FORWARD": "10.0.0.5:1", "RACECAST_OLD": "x", "RACECAST_REAL": "file"}
    after = {"RACECAST_GT7_FORWARD": "", "RACECAST_NEW": "1", "RACECAST_REAL": "file2"}
    m._sync_environ_with_env_file(before, after, environ=env)
    assert env == {"RACECAST_GT7_FORWARD": "", "RACECAST_NEW": "1", "RACECAST_REAL": "shell"}, \
        f"file values follow the edit, a removed key goes, a real environment value wins: {env}"


def t_feed_arm_write_stores_the_mode_as_the_relay_flag():
    fd, path = tempfile.mkstemp(suffix=".env"); os.close(fd)
    try:
        for mode in ("sometimes", ["manual"], {"m": 1}, None):
            try:
                bad = m.feed_arm_write_data(mode, path=path)
            except TypeError as exc:
                bad = {"ok": None, "error": f"raised {exc}"}
            assert bad["ok"] is False and "auto or manual" in bad["error"], f"{mode!r} is refused, never raises: {bad}"
        # "on", not the old template's "1", so the Control Center can tell the two apart.
        for mode, flag in (("manual", "on"), ("auto", "off")):
            res = m.feed_arm_write_data(mode, path=path)
            assert res["ok"] is True and res["mode"] == mode, res
            with open(path, encoding="utf-8") as f:
                assert f"RACECAST_MANUAL_FEED_ARM={flag}" in f.read(), f"{mode} writes the relay's flag {flag}"
    finally:
        os.remove(path)


def t_gt7_forward_write_validates_normalises_and_clears():
    fd, path = tempfile.mkstemp(suffix=".env"); os.close(fd)
    try:
        bad = m.gt7_forward_write_data("host-without-port", path=path)
        assert bad["ok"] is False and "HOST:PORT" in bad["error"], bad
        good = m.gt7_forward_write_data(" 127.0.0.1:20777/raw , 10.0.0.5:33740/A ", path=path)
        assert good["ok"] is True and good["value"] == "127.0.0.1:20777,10.0.0.5:33740/A", good
        with open(path, encoding="utf-8") as f:
            assert "RACECAST_GT7_FORWARD=127.0.0.1:20777,10.0.0.5:33740/A" in f.read()
        cleared = m.gt7_forward_write_data("", path=path)
        assert cleared["ok"] is True and cleared["value"] == "", cleared
        with open(path, encoding="utf-8") as f:
            text = f.read()
        assert "10.0.0.5" not in text, f"an empty text clears the targets: {text!r}"
    finally:
        os.remove(path)


def t_driver_race_settings_go_to_the_relay_or_the_file():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "driver-race.json")
    league = os.path.join(d, "profile", "driver-race.json")
    assert m.event_race_read_data(path=path, league_path=league)["settings"] == {
        "formation": True, "finish_mode": "laps", "lap_count": None, "delay_s": 0, "public_delay_s": 30,
        "visible": False,
        "show_compound": True, "show_fuel": True, "class_laps": {}, "restart": "keep", "last_lap_s": 5}
    off = m.event_race_write_data({"formation": False, "lap_count": 20}, alive=lambda: False, path=path, league_path=league)
    assert off["ok"] and off["applied"] == "file" and off["settings"]["lap_count"] == 20, off
    assert m.event_race_read_data(path=path, league_path=league)["settings"]["formation"] is False
    posted = []
    live = m.event_race_write_data(
        {"finish_mode": "time"}, alive=lambda: True, foreign=lambda: False, path=path, league_path=league,
        post=lambda url, body: posted.append((url, body)) or {"ok": True, "settings": dict(body)})
    assert live["applied"] == "relay" and posted[0][0].endswith("/drivers/race/settings"), live
    bad = m.event_race_write_data({"lap_count": 0}, alive=lambda: False, path=path, league_path=league)
    assert not bad["ok"] and "lap_count" in bad["error"], bad
    assert m.event_race_read_data(path=path, league_path=league)["settings"]["lap_count"] == 20, "a refused change writes nothing"
    saved = m.event_race_write_data({"restart": "neutralise"}, alive=lambda: True, path=path,
                                    league_path=league, post=lambda *_a: 1 / 0)
    assert saved["ok"] and saved["applied"] == "profile" and saved["settings"]["restart"] == "neutralise", \
        "the restart default is a profile file, no relay call"
    bad = m.event_race_write_data({"restart": "fast"}, alive=lambda: False, path=path, league_path=league)
    assert not bad["ok"] and "restart" in bad["error"], bad
    both = m.event_race_write_data({"restart": "keep", "finish_mode": "laps"}, alive=lambda: True,
                                   foreign=lambda: False, path=path, league_path=league,
                                   post=lambda *_a: {"ok": False, "error": "busy"})
    assert not both["ok"], both
    assert m.event_race_read_data(path=path, league_path=league)["settings"]["restart"] == "neutralise", \
        "a refused combined change leaves the restart default as it was"
    secs = m.event_race_write_data({"last_lap_s": 9}, alive=lambda: True, path=path,
                                   league_path=league, post=lambda *_a: 1 / 0)
    assert secs["ok"] and secs["applied"] == "profile" and secs["settings"]["last_lap_s"] == 9, \
        "the lap time seconds are a profile file, no relay call"
    for n in (0, 31, 5.5, "5"):
        bad = m.event_race_write_data({"last_lap_s": n}, alive=lambda: False, path=path, league_path=league)
        assert not bad["ok"] and "last_lap_s" in bad["error"], bad
    both = m.event_race_write_data({"last_lap_s": 3, "finish_mode": "time"}, alive=lambda: True,
                                   foreign=lambda: False, path=path, league_path=league,
                                   post=lambda *_a: {"ok": False, "error": "busy"})
    assert not both["ok"], both
    assert m.event_race_read_data(path=path, league_path=league)["settings"]["last_lap_s"] == 9, \
        "a refused combined change leaves the lap time seconds as they were"
    assert m.event_race_write_data({"last_lap_s": 3, "restart": "keep"}, alive=lambda: False, path=path,
                                   league_path=league)["settings"]["last_lap_s"] == 3


def t_event_race_takes_the_lap_time_seconds():
    calls = []
    old = (m.event_race_write_data, m._apply_active_profile_env)
    m.event_race_write_data = lambda changes: calls.append(changes) or {
        "ok": True, "applied": "profile", "settings": {"formation": True, "finish_mode": "time",
                                                        "lap_count": None, "restart": "keep", "last_lap_s": 7}}
    m._apply_active_profile_env = lambda: None
    try:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            m.event_race_cmd(["--last-lap-seconds", "7"])
    finally:
        m.event_race_write_data, m._apply_active_profile_env = old
    assert calls == [{"last_lap_s": 7}], calls
    assert "new lap shows 7 s" in out.getvalue(), out.getvalue()


def t_a_simulated_event_hands_out_the_loopback_links_the_relay_serves():
    old = m._tailscale_magicdns, m._tailscale_ip, dict(m._INVITE_HOSTS)
    m._tailscale_magicdns, m._tailscale_ip = (lambda: "box.tailnet.ts.net"), (lambda: "100.64.0.7")
    m._INVITE_HOSTS.update(at=None, magic="", ip=None)
    env = _sim_env(RACECAST_SIMULATION="1", RACECAST_SIM_RELAY_PORT="41234",
                   RACECAST_SIM_FEED_PORTS="41001,41002,41003")
    try:
        assert m._invite_links("abc") == {"funnel": None,
                                          "tailnet": "http://127.0.0.1:41234/console/drive?i=abc"}, \
            "simulation never names a Tailscale host: the link is the relay's own loopback address"
        assert m._timing_links("xyz")["tailnet"] == "http://127.0.0.1:41234/console/timing?l=xyz"
        assert m._INVITE_HOSTS["at"] is None, "a simulated answer is not cached for a later live run"
        env()
        env = _sim_env()
        assert m._invite_links("abc")["funnel"] == "https://box.tailnet.ts.net/console/drive?i=abc", \
            "outside simulation the Funnel link is unchanged"
    finally:
        env()
        m._tailscale_magicdns, m._tailscale_ip = old[0], old[1]
        m._INVITE_HOSTS.clear(); m._INVITE_HOSTS.update(old[2])


def t_invite_hosts_retry_a_failed_tailscale_lookup_soon():
    answers = [("", None), ("box.tailnet.ts.net", "100.64.0.7"), ("other.ts.net", "100.64.0.8")]
    clock = [100.0]
    old = m._tailscale_magicdns, m._tailscale_ip, dict(m._INVITE_HOSTS)
    m._tailscale_magicdns = lambda: answers[0][0]
    m._tailscale_ip = lambda: answers[0][1]
    m._INVITE_HOSTS.update(at=None, magic="", ip=None)
    try:
        assert m._invite_hosts(clock=lambda: clock[0]) == ("", None)
        answers.pop(0)
        clock[0] = 110.0
        assert m._invite_hosts(clock=lambda: clock[0]) == ("box.tailnet.ts.net", "100.64.0.7"), \
            "after `tailscale up` the link must appear within seconds, not a minute"
        answers.pop(0)
        clock[0] = 150.0
        assert m._invite_hosts(clock=lambda: clock[0]) == ("box.tailnet.ts.net", "100.64.0.7"), \
            "a found host stays cached for a minute"
    finally:
        m._tailscale_magicdns, m._tailscale_ip = old[0], old[1]
        m._INVITE_HOSTS.clear(); m._INVITE_HOSTS.update(old[2])


def t_invite_hosts_cache_expiry_counts_from_the_end_of_a_slow_lookup():
    clock = [100.0]
    lookups = []

    def slow(answer):
        def lookup():
            lookups.append(clock[0])
            clock[0] += 3.0                 # a hanging tailscale binary times out after 3 s
            return answer
        return lookup

    old = m._tailscale_magicdns, m._tailscale_ip, dict(m._INVITE_HOSTS)
    m._tailscale_magicdns, m._tailscale_ip = slow(""), slow(None)
    m._INVITE_HOSTS.update(at=None, magic="", ip=None)
    try:
        assert m._invite_hosts(clock=lambda: clock[0]) == ("", None)
        assert clock[0] == 106.0, clock
        clock[0] = 109.0
        m._invite_hosts(clock=lambda: clock[0])
        assert len(lookups) == 2, "a poll 3 s after a 6 s failed lookup must not run tailscale again"
        clock[0] = 111.5
        m._invite_hosts(clock=lambda: clock[0])
        assert len(lookups) == 4, "a failed lookup is retried 5 s after it ended"
    finally:
        m._tailscale_magicdns, m._tailscale_ip = old[0], old[1]
        m._INVITE_HOSTS.clear(); m._INVITE_HOSTS.update(old[2])


def t_driver_invite_follows_the_event_and_regenerates():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "driver-invite.json")
    links = lambda i: {"funnel": f"https://h/console/drive?i={i}", "tailnet": "t"}  # noqa: E731
    assert m.event_invite_data(path=path, links=links) == {"ok": True, "active": False}
    m._start_driver_invite(True, path=path)
    first = m.event_invite_data(path=path, links=links)
    assert first["active"] and first["funnel"].startswith("https://h/console/drive?i="), first
    actions = os.path.join(d, "driver-race-actions.json")
    with open(actions, "w", encoding="utf-8") as fh:
        fh.write('{"corrections": {"A": [10.0, 0]}}')
    pointer = os.path.join(d, "race-recording.json")
    with open(pointer, "w", encoding="utf-8") as fh:
        fh.write('{"file": "race-recording-x.sqlite"}')
    m._start_driver_invite(False, path=path)
    assert os.path.exists(pointer), "a takeover keeps the recording"
    assert m.event_invite_data(path=path, links=links)["funnel"] == first["funnel"], \
        "a takeover or recovery restart keeps the invite the drivers hold"
    assert os.path.exists(actions), "a takeover keeps the race's corrections"
    before = m.event_invite_data(path=path, links=links)["funnel"]
    m._start_driver_invite(True, path=path, race_data=False)
    assert os.path.exists(actions) and os.path.exists(pointer), \
        "a running relay keeps its race data, which it would write back anyway"
    assert m.event_invite_data(path=path, links=links)["funnel"] != before, \
        "a new event on a running relay still gets a new invite"
    m._start_driver_invite(True, path=path)
    assert not os.path.exists(actions), "a new event drops the last event's corrections"
    assert not os.path.exists(pointer), "a new event rotates the recording"
    with open(os.path.join(d, "driver-race-audit.jsonl"), encoding="utf-8") as fh:
        marks = [json.loads(line)["action"] for line in fh]
    assert marks == ["new_event", "new_event"], f"each new event with the relay stopped marks the audit log: {marks}"
    assert m.event_invite_data(path=path, links=links)["funnel"] != first["funnel"], "a new event, a new link"
    renewed = m.event_invite_data(new=True, path=path, links=links)
    assert renewed["active"] and renewed["funnel"] != first["funnel"]
    timing = os.path.join(d, "timing-link.json")
    tlinks = lambda i: {"funnel": f"https://h/console/timing?l={i}", "tailnet": "t"}  # noqa: E731
    pub = m.event_timing_data(path=timing, links=tlinks)
    assert pub["active"] and pub["funnel"].startswith("https://h/console/timing?l="), pub
    assert pub["funnel"].split("l=")[1] not in m.event_invite_data(path=path, links=links)["funnel"], \
        "the public link is not the drivers' invite"
    m._start_driver_invite(False, path=path)
    assert m.event_timing_data(path=timing, links=tlinks)["funnel"] == pub["funnel"], "a takeover keeps it"
    renewed = m.event_timing_data(new=True, path=timing, links=tlinks)
    assert renewed["funnel"] != pub["funnel"], "the producer replaces it"
    requests = os.path.join(d, "driver-requests.json")
    with open(requests, "w", encoding="utf-8") as fh:
        fh.write('{"invite": "x", "requests": []}')
    m._stop_driver_invite(path=path)
    assert m.event_invite_data(path=path, links=links)["active"] is False, "event stop ends the link"
    assert not os.path.exists(requests), "event stop drops the drivers' requests with their names"
    assert m.event_timing_data(path=timing, links=tlinks)["active"] is False, "and the timing link"
    for fn, p, ln in ((m.event_invite_data, path, links), (m.event_timing_data, timing, tlinks)):
        refused = fn(new=True, path=p, links=ln)
        assert not refused["ok"] and "Start event" in refused["error"], refused
        assert fn(path=p, links=ln)["active"] is False, "no link opens between events"


def _timing_rig():
    d = tempfile.mkdtemp()
    path = os.path.join(d, "timing-link.json")
    link = m.timing_link_mod().create(path)["id"]
    tlinks = lambda i: {"funnel": f"https://h/console/timing?l={i}", "tailnet": "t"}  # noqa: E731
    return path, link, tlinks


def t_event_timing_reports_hosted_link_and_default_path():
    path, link, tlinks = _timing_rig()
    saved = os.environ.get("RACECAST_TIMING_HOST_URL")
    os.environ["RACECAST_TIMING_HOST_URL"] = "https://timing-demo.example.workers.dev"
    try:
        d = m.event_timing_data(path=path, links=tlinks, relay=lambda: None)
        assert d["hosted"] == f"https://timing-demo.example.workers.dev/t/{link}", d
        assert d["served"] == "hosted" and d["host"] is None, d
        os.environ["RACECAST_TIMING_HOST_URL"] = ""
        d = m.event_timing_data(path=path, links=tlinks, relay=lambda: None)
        assert d["hosted"] is None and d["served"] == "funnel", "without a host only Funnel exists"
    finally:
        if saved is None:
            os.environ.pop("RACECAST_TIMING_HOST_URL", None)
        else:
            os.environ["RACECAST_TIMING_HOST_URL"] = saved


def t_event_timing_prefers_the_running_relay():
    path, link, tlinks = _timing_rig()
    live = {"served": "funnel", "hosted_url": "https://x/t/" + link, "host": {"viewers": 9}}
    d = m.event_timing_data(path=path, links=tlinks, relay=lambda: live)
    assert (d["served"], d["hosted"], d["host"]) == ("funnel", live["hosted_url"], {"viewers": 9}), d


def t_serve_switch_stores_and_nudges_the_relay():
    path, _link, tlinks = _timing_rig()
    nudged = []
    d = m.event_timing_data(serve="funnel", path=path, links=tlinks, relay=lambda: None,
                            nudge=lambda: nudged.append(1), funnel_on=lambda: True)
    assert d["ok"] and m.timing_link_mod().served(path) == "funnel" and nudged == [1], d


def t_renewing_the_timing_link_nudges_the_relay():
    path, _link, tlinks = _timing_rig()
    nudged = []
    d = m.event_timing_data(new=True, path=path, links=tlinks, relay=lambda: None,
                            nudge=lambda: nudged.append(1))
    assert d["ok"] and nudged == [1], "the publisher ends the old room at once"


class _FakeTime:
    def __init__(self):
        self.t = 0.0

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s


def t_timing_host_end_waits_until_the_room_is_left():
    answers = [{"host": {"configured": True, "room": True}}] * 3 + [
        {"host": {"configured": True, "room": False}}]
    calls, ft = [], _FakeTime()

    def relay():
        calls.append(1)
        return answers[min(len(calls) - 1, len(answers) - 1)]
    m._wait_timing_host_end(relay=relay, sleep=ft.sleep, clock=ft.clock)
    assert len(calls) == 4, calls


def t_timing_host_end_wait_is_bounded_and_skips_without_a_room():
    ft = _FakeTime()
    m._wait_timing_host_end(relay=lambda: {"host": {"configured": True, "room": True}},
                            sleep=ft.sleep, clock=ft.clock)
    assert ft.t <= m.TIMING_END_WAIT_S + 0.5, ft.t
    for live in (None, {"host": None}, {"host": {"configured": False, "room": True}}):
        ft = _FakeTime()
        m._wait_timing_host_end(relay=lambda live=live: live, sleep=ft.sleep, clock=ft.clock)
        assert ft.t == 0.0, live


def t_event_stop_ends_the_hosted_room_before_the_relay_stops():
    calls = []
    saved = (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir,
             m._relay_is_alive, m._stop_driver_invite, m._nudge_relay_timing_host,
             m._wait_timing_host_end, m._discord_autoleave)
    try:
        m._stop_driver_invite = lambda: calls.append("clear")
        m._nudge_relay_timing_host = lambda: calls.append("nudge")
        m._wait_timing_host_end = lambda: calls.append("wait")
        m.relay_stop = lambda a: calls.append("relay_stop")
        m.companion_stop = lambda a: None
        m.streams_stop = lambda a: None
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"
        m._relay_is_alive = lambda: True
        m._discord_autoleave = lambda: None
        m.event_stop(["--no-report"])
        assert calls == ["clear", "nudge", "wait", "relay_stop"], calls
    finally:
        (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir,
         m._relay_is_alive, m._stop_driver_invite, m._nudge_relay_timing_host,
         m._wait_timing_host_end, m._discord_autoleave) = saved


def t_serve_funnel_refused_without_funnel_host():
    path, _link, _t = _timing_rig()
    d = m.event_timing_data(serve="funnel", path=path,
                            links=lambda i: {"funnel": None, "tailnet": "t"}, relay=lambda: None,
                            nudge=lambda: None)
    assert not d["ok"] and "Funnel" in d["error"], d
    assert m.timing_link_mod().served(path) is None, "a refused switch changes nothing"


def t_serve_funnel_refused_while_funnel_is_off():
    path, _link, tlinks = _timing_rig()
    d = m.event_timing_data(serve="funnel", path=path, links=tlinks, relay=lambda: None,
                            nudge=lambda: None, funnel_on=lambda: False)
    assert not d["ok"] and "Funnel" in d["error"], d
    live = {"served": "hosted", "hosted_url": "https://x/t/y", "host": {}, "funnel_url": None}
    d = m.event_timing_data(serve="funnel", path=path, links=tlinks, relay=lambda: live,
                            nudge=lambda: None, funnel_on=lambda: True)
    assert not d["ok"], "the running relay's view of Funnel wins"
    assert m.timing_link_mod().served(path) is None


def t_serve_rejects_unknown_path_and_needs_an_event():
    path, _link, tlinks = _timing_rig()
    assert not m.event_timing_data(serve="cdn", path=path, links=tlinks, relay=lambda: None,
                                   nudge=lambda: None)["ok"]
    m.timing_link_mod().clear(path)
    d = m.event_timing_data(serve="hosted", path=path, links=tlinks, relay=lambda: None,
                            nudge=lambda: None)
    assert not d["ok"] and "Start event" in d["error"], d


def t_fresh_event_resets_the_served_path():
    d = tempfile.mkdtemp()
    invite = os.path.join(d, "driver-invite.json")
    timing = os.path.join(d, "timing-link.json")
    m._start_driver_invite(True, path=invite)
    m.timing_link_mod().set_served(timing, "funnel")
    m._start_driver_invite(False, path=invite)
    assert m.timing_link_mod().served(timing) == "funnel", "a takeover keeps the choice"
    m._start_driver_invite(True, path=invite)
    assert m.timing_link_mod().served(timing) is None, "a new event starts on the default"


def t_timing_host_parse():
    assert m.route(["timing-host", "deploy"]) == \
        {"kind": "service", "command": "timing-host", "verb": "deploy", "rest": []}
    assert ("timing-host", "status") in m.DISPATCH
    try:
        m.route(["timing-host", "bogus"])
    except ValueError:
        return
    raise AssertionError("unknown verbs are refused")


def _host_profile(body):
    d = tempfile.mkdtemp()
    path = os.path.join(d, "profile.env")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return path


def _read_env(path):
    with open(path, encoding="utf-8") as fh:
        return m.parse_env_text(fh.read())


def t_cli_deploy_writes_url_and_generates_key_once():
    path = _host_profile("NAME=Demo\nTIMING_HOST_ACCOUNT_ID=acc\nTIMING_HOST_API_TOKEN=tok\n")
    calls, nudged = [], []

    def fake(account, token, profile, worker, page, key, request=None, kind=None):
        calls.append((account, token, profile, key))
        return {"ok": True, "url": f"https://{kind}-demo.sub.workers.dev"}
    r = m.timing_host_deploy_data(deploy_fn=fake, env=("demo", path), nudge=lambda: nudged.append(1))
    env = _read_env(path)
    assert r["ok"] and env["TIMING_HOST_URL"] == "https://timing-demo.sub.workers.dev", (r, env)
    key = env["TIMING_HOST_PUBLISH_KEY"]
    assert len(key) >= 32 and calls[0] == ("acc", "tok", "demo", key), calls
    assert env["NAME"] == "Demo", "other keys stay"
    m.timing_host_deploy_data(deploy_fn=fake, env=("demo", path), nudge=lambda: nudged.append(1))
    assert _read_env(path)["TIMING_HOST_PUBLISH_KEY"] == key and calls[1][3] == key, "the key is kept"
    assert nudged == [1, 1], "a running relay picks the host up at once"
    assert "TELEMETRY_HOST_URL" not in _read_env(path), "only solo POV has a public desk"
    r = m.timing_host_deploy_data(deploy_fn=fake, env=("demo", path), nudge=lambda: None, desk=True)
    assert r["desk_url"] == _read_env(path)["TELEMETRY_HOST_URL"] == "https://telemetry-demo.sub.workers.dev", r
    st = m.timing_host_status_data(env=("demo", path), desk=True, status_fn=lambda *a, kind=None: {
        "ok": True, "configured": True, "deployed": True, "up_to_date": kind == "timing", "url": kind})
    assert st["up_to_date"] and st["desk"] == {"ok": True, "configured": True, "deployed": True,
                                               "up_to_date": False, "url": "telemetry"}, st


def t_cli_deploy_failure_keeps_url_unset():
    path = _host_profile("TIMING_HOST_ACCOUNT_ID=acc\nTIMING_HOST_API_TOKEN=tok\n")
    r = m.timing_host_deploy_data(deploy_fn=lambda *a, **k: {"ok": False, "error": "nope"},
                                  env=("demo", path), nudge=lambda: None)
    assert not r["ok"] and "TIMING_HOST_URL" not in _read_env(path), r


def t_cli_deploy_needs_account_and_token():
    path = _host_profile("NAME=Demo\n")
    r = m.timing_host_deploy_data(deploy_fn=lambda *a, **k: {"ok": True, "url": "x"},
                                  env=("demo", path), nudge=lambda: None)
    assert not r["ok"] and "TIMING_HOST_ACCOUNT_ID" in r["error"], r
    assert "TIMING_HOST_PUBLISH_KEY" not in _read_env(path), "nothing is written without a host"


def t_profile_save_touching_the_host_nudges_the_relay():
    path = _host_profile("NAME=Demo\nTIMING_HOST_URL=https://h\nTIMING_HOST_PUBLISH_KEY=" + "k" * 32 + "\n")
    nudged = []
    saved = m._active_profile_env_strict
    m._active_profile_env_strict = lambda: ("demo", path)
    try:
        m.profile_env_write_data([{"key": "NAME", "value": "Demo 2"},
                                  {"key": "TIMING_HOST_URL", "value": "https://h"},
                                  {"key": "TIMING_HOST_PUBLISH_KEY", "value": "k" * 32}],
                                 nudge=lambda: nudged.append(1))
        assert nudged == [], "an unrelated edit leaves the publisher alone"
        m.profile_env_write_data([{"key": "NAME", "value": "Demo 2"}], nudge=lambda: nudged.append(1))
        assert nudged == [1], "removing the host stops publishing without a relay restart"
    finally:
        m._active_profile_env_strict = saved


def t_deploy_without_shipped_sources_is_a_clear_error():
    path = _host_profile("TIMING_HOST_ACCOUNT_ID=acc\nTIMING_HOST_API_TOKEN=tok\n")
    saved = m.resource_path
    m.resource_path = lambda rel: os.path.join(tempfile.mkdtemp(), rel)
    try:
        r = m.timing_host_deploy_data(deploy_fn=lambda *a, **k: {"ok": True, "url": "x"},
                                      env=("demo", path), nudge=lambda: None)
    finally:
        m.resource_path = saved
    assert not r["ok"] and "timing" in r["error"], r


def t_timing_host_sources_exist():
    worker, pages = m._timing_host_sources()
    assert b"TimingRoom" in worker and "timing-logic" in pages["page.js"]
    assert "DeskGuest" in pages["desk-page.js"] and "/chat/send" not in pages["desk-page.js"]


def t_public_desk_link_follows_the_switch_and_the_event():
    import driver_invite
    import public_desk
    env, runtime = _host_profile("NAME=Demo\nTELEMETRY_HOST_URL=https://h\nTIMING_HOST_PUBLISH_KEY=" + "k" * 32 + "\n"), \
        tempfile.mkdtemp()
    nudged = []

    def desk(choice=None, available=True, **kw):
        return m.event_desk_data(choice, env=env, runtime=runtime, relay=lambda: None,
                                 nudge=lambda: nudged.append(1), available=available, **kw)
    assert desk()["on"] is False and desk()["active"] is False, "off until the league turns it on"
    assert desk("on", available=False)["ok"] is False, "only solo POV has the desk"
    d = desk("on")
    assert d["on"] and not d["active"], "without an event there is no link"
    assert desk(new=True)["ok"] is False
    invite = os.path.join(runtime, "driver-invite.json")
    driver_invite.create(invite)
    d = desk("on")
    assert d["url"].startswith("https://h/e/"), d
    assert desk(new=True)["url"] != d["url"], "a new link replaces the old one"
    began = driver_invite.current(invite)["event_at"]
    m.event_invite_data(new=True, path=invite, links=lambda i: {})
    assert driver_invite.current(invite)["event_at"] == began, "a new driver invite never hides the event's earlier laps"
    assert desk("off")["active"] is False and nudged, "off closes the desk at once"
    desk("on")
    m._stop_driver_invite(path=invite)
    assert public_desk.current(public_desk.path_in(runtime)) is None, "Stop event ends the link"


def t_gt7_discover_cmd_single_save(capsys=None):
    # One console found + --save -> writes RACECAST_GT7_PS_IP via ps_ip_write_data
    # (both resolve_console and ps_ip_write_data are mocked, so no real .env is touched).
    saved_resolve = m.resolve_console
    saved_write = m.ps_ip_write_data
    writes = {}
    m.resolve_console = lambda **k: {"consoles": ["192.168.1.42"], "note": "",
                                     "from_relay": True}
    m.ps_ip_write_data = lambda ip, path=None: writes.update(ip=ip) or {"ok": True}
    try:
        m.gt7_discover_cmd(["--save"])
    finally:
        m.resolve_console = saved_resolve
        m.ps_ip_write_data = saved_write
    assert writes["ip"] == "192.168.1.42"


# The GUI launch environment.


class _FakeApp:
    """Minimal `event` stand-in: one GUI app, optional session overrides."""

    def __init__(self, overrides=None):
        self._overrides = {} if overrides is None else overrides

    def launch_command(self, app, platform, **kw):
        return (["/usr/bin/obs"], None)

    def launch_env(self, app, platform):
        return dict(self._overrides)


class _FakeProc:
    """Popen stand-in. rc=None = still running; a number = already exited."""

    def __init__(self, rc=None):
        self._rc = rc

    def poll(self):
        return self._rc


def _launch(ev, popen, app="obs"):
    """Drive _event_launch through its seams, mutating no stdlib module. The house
    style injects the same way (preflight.tool_version(run=…))."""
    import install_apps
    saved = install_apps.app_present
    saved_wait = m._wait_for_obs_exit
    try:
        m._wait_for_obs_exit = lambda: True
        install_apps.app_present = lambda a, platform: True
        return m._event_launch(ev, app, popen=popen, sleep=lambda _s: None)
    finally:
        install_apps.app_present = saved
        m._wait_for_obs_exit = saved_wait


def t_event_launch_strips_the_pyinstaller_library_path():
    """OBS and Discord link the SYSTEM libraries. Handing them the frozen binary's
    LD_LIBRARY_PATH makes them load our bundled libssl and die with "version
    `OPENSSL_3.2.0' not found" before they can even write a log, and stderr=DEVNULL
    hides it so `event start` only says "still not up". (#572)
    """
    seen = {}
    saved_env = m.sv.external_tool_env
    m.sv.external_tool_env = lambda *a, **k: {"PATH": "/usr/bin", "DISPLAY": ":0"}
    try:
        ok = _launch(_FakeApp({"XDG_RUNTIME_DIR": "/run/user/1000"}),
                     lambda argv, **kw: seen.update(kw) or _FakeProc())
    finally:
        m.sv.external_tool_env = saved_env
    assert ok is True
    env = seen.get("env") or {}
    # Never assert with `env` as the message: it would dump the whole
    # process environment (tokens included) into the test output on failure.
    assert "LD_LIBRARY_PATH" not in env, "LD_LIBRARY_PATH reached the GUI app"
    # The session overrides still have to reach the app (PR #560).
    assert env.get("XDG_RUNTIME_DIR") == "/run/user/1000", "session override lost"
    assert env.get("DISPLAY") == ":0", "external_tool_env base not used"


def t_event_launch_strips_it_even_without_session_overrides():
    """macOS/Windows have no session overrides, but a frozen parent still puts
    its bundle on DYLD_/LD_LIBRARY_PATH. Passing env=None there would inherit it."""
    seen = {}
    saved_env = m.sv.external_tool_env
    m.sv.external_tool_env = lambda *a, **k: {"PATH": "/usr/bin"}
    try:
        ok = _launch(_FakeApp(), lambda argv, **kw: seen.update(kw) or _FakeProc())
    finally:
        m.sv.external_tool_env = saved_env
    assert ok is True
    assert seen.get("env") == {"PATH": "/usr/bin"}, "frozen env not passed through"


def t_event_launch_reports_an_app_that_dies_immediately():
    """The reason #572 stayed invisible: OBS said exactly what was wrong and the
    message went to DEVNULL. An app already gone after the grace window now has
    its own words printed."""
    saved_env = m.sv.external_tool_env
    m.sv.external_tool_env = lambda *a, **k: {"PATH": "/usr/bin"}

    def _dies(argv, **kw):
        kw["stderr"].write(b"obs: libssl.so.3: version `OPENSSL_3.2.0' not found\n")
        return _FakeProc(rc=127)

    out = io.StringIO()
    saved_stdout = sys.stdout
    sys.stdout = out
    try:
        _launch(_FakeApp(), _dies)
    finally:
        sys.stdout = saved_stdout
        m.sv.external_tool_env = saved_env
    printed = out.getvalue()
    assert "exited immediately" in printed, printed
    assert "OPENSSL_3.2.0" in printed, printed


def t_gui_spawn_keeps_quiet_about_a_healthy_app():
    """A live GUI app's stderr is not ours to keep: no note, nothing printed."""
    out = io.StringIO()
    saved_stdout = sys.stdout
    sys.stdout = out
    saved_wait = m._wait_for_obs_exit
    m._wait_for_obs_exit = lambda: True
    try:
        note = m._gui_spawn(["/usr/bin/obs"], None, None, "obs",
                            popen=lambda argv, **kw: _FakeProc(), sleep=lambda _s: None)
    finally:
        m._wait_for_obs_exit = saved_wait
        sys.stdout = saved_stdout
    assert note == ""
    assert out.getvalue() == "", out.getvalue()
# Smoke-test glue. http_util.post_json returns the RAW BODY (unlike get_json,
# which parses), so every POST site has to decode it. The pure smoketest module
# cannot catch that, so these exercise the glue in racecast.py itself with the
# network stubbed.

class _StubHttp:
    """Records calls and replays canned bodies, in http_util's own return shapes."""

    # The real module re-exports this so callers never import urllib to catch it.
    import urllib.error as _ue
    HTTPError = _ue.HTTPError
    del _ue

    def __init__(self, post=b"{}", get=b"{}"):
        self._post, self._get = post, get
        self.posts = []

    def post_json(self, url, obj, *, headers=None, timeout=None):
        self.posts.append((url, obj))
        return self._post

    def get_bytes(self, url, *, headers=None, timeout=None):
        return self._get

    def get_json(self, url, *, headers=None, timeout=None):
        return json.loads(self._get.decode("utf-8"))


def _with_stub_http(stub, fn):
    saved = m.http_util
    m.http_util = stub
    try:
        return fn()
    finally:
        m.http_util = saved


def t_smoke_push_reads_the_webhook_ok_flag():
    stub = _StubHttp(post=b'{"ok": true}')
    ok, note = _with_stub_http(stub, lambda: m._smoke_push("https://example.invalid/w", 1, "u"))
    assert ok and note == "", note
    assert stub.posts[0][1] == {"action": "schedule", "row": 1, "url": "u"}, \
        "column A only: Streamer and Stint must never be sent"


def t_smoke_push_reports_a_rejected_write():
    stub = _StubHttp(post=b'{"ok": false, "error": "nope"}')
    ok, _note = _with_stub_http(stub, lambda: m._smoke_push("https://example.invalid/w", 1, "u"))
    assert not ok


def _write_schedule(pushes, sheets, clear=(2,), rows=None):
    """Drive _smoke_write_schedule with a scripted sheet: `sheets` is the list of
    CSV row-lists returned on successive polls."""
    rows = [(2, "https://www.youtube.com/watch?v=1")] if rows is None else rows
    said, seen = [], iter(sheets)
    saved = {n: getattr(m, n) for n in ("_smoke_push", "_smoke_schedule_rows",
                                        "SMOKE_READBACK_S")}
    last = [sheets[-1]]
    m._smoke_push = pushes
    m._smoke_schedule_rows = lambda sheet_id: next(seen, last[0])
    # 0 s: each phase gets exactly one poll, because the deadline is checked AFTER
    # the match attempt, so the loop never reaches its sleep. Keeps the suite fast.
    m.SMOKE_READBACK_S = 0
    try:
        return m._smoke_write_schedule("https://example.invalid/w", "sheet",
                                       rows, list(clear), said.append), said
    finally:
        for n, fn in saved.items():
            setattr(m, n, fn)


def t_smoke_write_schedule_confirms_the_clear_then_the_write():
    """Two confirmations, not one: the cleared rows must come back EMPTY before
    the write, then every row must carry ITS url."""
    sheets = [[["URL", "Streamer"], ["", "A"]],                       # cleared
              [["URL", "Streamer"], ["https://www.youtube.com/watch?v=1", "A"]]]
    (ok, note, notes), said = _write_schedule(lambda u, r, v: (True, ""), sheets)
    assert ok, note
    assert notes == []
    assert any("cleared rows confirmed empty" in line for line in said), said


def t_smoke_write_schedule_survives_a_push_that_reported_an_error():
    """The webhook's HTTP result is not proof; the sheet is. A reported failure
    must not abort when the sheet ends up right, and it is NOT retried."""
    sheets = [[["URL", "Streamer"], ["", "A"]],
              [["URL", "Streamer"], ["https://www.youtube.com/watch?v=1", "A"]]]
    (ok, _note, notes), said = _write_schedule(
        lambda u, r, v: (False, "HTTP 404"), sheets)
    assert ok
    assert notes and any("write row 2" in n for n in notes), notes
    assert any("a push had reported an error" in line for line in said), said


def t_smoke_write_schedule_fails_when_nothing_changed():
    """The hole a plain `want <= got` left open: a repeat run against a DEAD
    webhook wants the URLs the previous run already wrote, so an end-state check
    passes while nothing was written. Confirming the CLEAR first closes it."""
    unchanged = [["URL", "Streamer"], ["https://www.youtube.com/watch?v=1", "A"]]
    ok, note, _notes = _write_schedule(
        lambda u, r, v: (False, "HTTP 404"), [unchanged])[0]
    assert not ok
    assert "cleared" in note and "HTTP 404" in note, note


def t_smoke_write_schedule_fails_when_a_url_lands_in_the_wrong_row():
    """Per row, not set inclusion: the right URL in the wrong row is not a pass."""
    sheets = [[["URL", "S"], ["", "A"], ["", "B"]],
              [["URL", "S"], ["", "A"], ["https://www.youtube.com/watch?v=1", "B"]]]
    ok, note, _n = _write_schedule(lambda u, r, v: (True, ""), sheets,
                                   clear=(2, 3),
                                   rows=[(2, "https://www.youtube.com/watch?v=1")])[0]
    assert not ok and "written" in note, note


def t_smoke_push_never_reports_the_webhook_url():
    """http.client.InvalidURL carries the whole Apps Script path, which is the
    sheet's write capability, and does NOT inherit from ValueError, so it passes
    the JSON guard into stdout, --json and the history file."""
    import http.client

    class _Bad(_StubHttp):
        def post_json(self, url, obj, *, headers=None, timeout=None):
            raise http.client.InvalidURL(
                "URL can't contain control characters. "
                "'/macros/s/AKfycbSECRETID12345/ex ec' (found at least ' ')")

    ok, note = _with_stub_http(_Bad(),
                               lambda: m._smoke_push("https://example.invalid/w", 2, "u"))
    assert not ok
    assert "AKfycb" not in note and "macros" not in note, note
    assert note == "InvalidURL", note


def t_smoke_relay_post_returns_a_parsed_reply():
    stub = _StubHttp(post=b'{"scene": "Standby", "muted": {}}')
    got = _with_stub_http(stub, lambda: m._smoke_relay_post("obs/state", {}))
    assert got["scene"] == "Standby"      # a bytes reply would have no .get


def t_smoke_twitch_candidates_parses_the_gql_reply():
    body = (b'{"data": {"game": {"streams": {"edges": [{"node": '
            b'{"title": "t", "viewersCount": 9, "broadcaster": {"login": "someone"}}}]}}}}')
    stub = _StubHttp(post=body)
    got = _with_stub_http(stub, lambda: m._smoke_twitch_candidates("iRacing"))
    assert [c["login"] for c in got] == ["someone"]


def t_smoke_twitch_candidates_survives_a_junk_reply():
    """Discovery is best effort: a malformed body must not abort the run."""
    stub = _StubHttp(post=b"<html>503</html>")
    got = _with_stub_http(stub, lambda: m._smoke_twitch_candidates("iRacing"))
    assert got == []


def _http_error(code, body):
    import urllib.error
    return urllib.error.HTTPError("http://127.0.0.1/x", code, "err", {},
                                  io.BytesIO(body))


def t_smoke_apply_split_is_one_relay_call():
    """#591: the rundown's SPLIT names no source. It cuts, then leaves the
    visibility and the audio to the relay, exactly like the panel and board."""
    stub = _StubHttp(post=b'{"ok": true}')
    split = next(s for s in m._sm().RUNDOWN if s.label == "SPLIT")
    _with_stub_http(stub, lambda: m._smoke_apply(split))
    paths = [url.rsplit(":8088/", 1)[-1] for url, _ in stub.posts]
    assert paths == ["obs/scene", "obs/split"], paths
    assert stub.posts[0][1] == {"scene": "Splitscreen"}, stub.posts


def t_smoke_apply_stint_is_one_relay_call():
    """STINT A/B cut, then take visibility, audio and the commentary mic from the
    relay (/obs/stint), the same call the Director Panel and Companion make."""
    stub = _StubHttp(post=b'{"ok": true}')
    for label, feed in (("STINT A", "A"), ("STINT B", "B")):
        stub.posts.clear()
        step = next(s for s in m._sm().RUNDOWN if s.label == label)
        _with_stub_http(stub, lambda step=step: m._smoke_apply(step))
        paths = [url.rsplit(":8088/", 1)[-1] for url, _ in stub.posts]
        assert paths == ["obs/scene", "obs/stint"], (label, paths)
        assert stub.posts[1][1] == {"feed": feed}, stub.posts


def t_smoke_relay_post_keeps_the_error_body_of_a_503():
    """The relay answers a dead OBS with 503 + {"error": "obs unavailable"}.
    urllib raises on 5xx, so without reading the body back the run only ever sees
    "HTTP Error 503" and the SPLIT step fails hard instead of warning."""
    class _Raiser(_StubHttp):
        def post_json(self, url, obj, *, headers=None, timeout=None):
            raise _http_error(503, b'{"error": "obs unavailable"}')

    got = _with_stub_http(_Raiser(), lambda: m._smoke_relay_post("obs/split", {}))
    assert got["error"] == "obs unavailable", got
    assert m._sm().step_error_verdict(got["error"])[0] == m._sm().WARN


def t_smoke_relay_post_falls_back_to_the_status_code():
    """A non-JSON error page must still produce a readable note, not a traceback."""
    class _Raiser(_StubHttp):
        def post_json(self, url, obj, *, headers=None, timeout=None):
            raise _http_error(500, b"<html>boom</html>")

    got = _with_stub_http(_Raiser(), lambda: m._smoke_relay_post("obs/state", {}))
    assert "500" in got["error"], got


def t_smoke_capture_de_pyinstallers_the_child_environment():
    """yt-dlp and streamlink run under the SYSTEM python, and the frozen bootloader
    puts our bundled libcrypto on their library path, so they die and the
    fingerprint reports them as missing tools. services.external_tool_env() is the
    house fix and is None off the frozen binary, so a source run is unaffected."""
    seen = {}
    saved_run, saved_env = m.subprocess.run, m.sv.external_tool_env
    sentinel = {"LD_LIBRARY_PATH": "/usr/lib"}

    class _P:
        returncode, stdout, stderr = 0, "ok", ""

    m.sv.external_tool_env = lambda *a, **k: sentinel
    m.subprocess.run = lambda argv, **kw: seen.update(kw) or _P()
    try:
        rc, txt = m._smoke_capture(["yt-dlp", "--version"])
    finally:
        m.subprocess.run, m.sv.external_tool_env = saved_run, saved_env
    assert rc == 0 and txt == "ok"
    assert seen.get("env") is sentinel, seen.get("env")


def t_smoke_capture_separates_a_missing_tool_from_a_broken_one():
    """'not on PATH' must not be reported for a tool that is present but broken."""
    saved = m.subprocess.run

    def _boom(argv, **kw):
        raise FileNotFoundError(argv[0])

    m.subprocess.run = _boom
    try:
        rc, txt = m._smoke_capture(["nope", "--version"])
    finally:
        m.subprocess.run = saved
    assert rc == 127 and "not found" in txt



def t_rundown_reports_each_step_once():
    """An ARM step must appear once. If the byte-wait branch falls through into the
    scene-less branch it appends a second result under the same name, inflating
    the count and half-reporting a failing arm."""
    saved = {name: getattr(m, name) for name in
             ("_smoke_relay_get", "_smoke_relay_post", "_smoke_apply",
              "_smoke_wait_bytes")}
    m._smoke_relay_get = lambda path, **kw: {"manual_feed_arm": True,
                                             "live": {"feed": "B"}}
    m._smoke_relay_post = lambda path, body, **kw: {"ok": True, "scene": None,
                                                    "sources": [], "audio": []}
    m._smoke_apply = lambda step: {"ok": True}
    m._smoke_wait_bytes = lambda which, say: True
    saved_pause = m.SMOKE_STEP_PAUSE_S
    m.SMOKE_STEP_PAUSE_S = 0
    try:
        results = m._smoke_rundown(lambda msg: None)
    finally:
        for name, fn in saved.items():
            setattr(m, name, fn)
        m.SMOKE_STEP_PAUSE_S = saved_pause
    names = [r.name for r in results]
    assert len(names) == len(set(names)), [n for n in names if names.count(n) > 1]
    assert len(names) == len(m._sm().RUNDOWN), (len(names), len(m._sm().RUNDOWN))

def t_rundown_under_auto_arm_waits_for_bytes_without_arming():
    saved = {name: getattr(m, name) for name in
             ("_smoke_relay_get", "_smoke_relay_post", "_smoke_apply",
              "_smoke_wait_bytes")}
    applied, said = [], []
    m._smoke_relay_get = lambda path, **kw: {"manual_feed_arm": False,
                                             "live": {"feed": "B"}}
    m._smoke_relay_post = lambda path, body, **kw: {"ok": True, "scene": None,
                                                    "sources": [], "audio": []}
    m._smoke_apply = lambda step: applied.append(step.kind) or {"ok": True}
    m._smoke_wait_bytes = lambda which, say: True
    saved_pause = m.SMOKE_STEP_PAUSE_S
    m.SMOKE_STEP_PAUSE_S = 0
    try:
        results = m._smoke_rundown(said.append)
    finally:
        for name, fn in saved.items():
            setattr(m, name, fn)
        m.SMOKE_STEP_PAUSE_S = saved_pause
    arms = [r for r in results if "_arm_" in r.name]
    assert "arm" not in applied, f"auto-arm refuses feed/X/activate, so no ARM call is sent: {applied}"
    assert arms and all(r.severity == m._sm().PASS and "self-armed" in r.note for r in arms), arms
    assert any("auto-arm" in s for s in said), said


def t_smoketest_tears_down_even_when_event_start_aborts():
    """`event start` exits non-zero when its readiness report has a FAIL, but by
    then the relay, Companion and a PUBLIC Funnel are already up. Arming the
    teardown only on a successful bring-up leaves all three running, with no
    verdict printed at all."""
    calls = []
    saved = {name: getattr(m, name) for name in
             ("_active_profile_name", "_relay_is_alive", "_smoke_confirm",
              "_smoke_fingerprint", "_smoke_vocab", "_smoke_discover",
              "_smoke_js_runtime", "_smoke_schedule_rows", "_smoke_write_schedule",
              "_smoke_append_history", "event_start", "event_stop")}
    saved_env = {k: os.environ.get(k) for k in
                 ("RACECAST_SHEET_ID", "RACECAST_SHEET_PUSH_URL")}
    os.environ["RACECAST_SHEET_ID"] = "sheet"
    os.environ["RACECAST_SHEET_PUSH_URL"] = "https://example.invalid/w"
    m._active_profile_name = lambda *a, **k: "testing"
    m._relay_is_alive = lambda *a, **k: False
    m._smoke_confirm = lambda *a, **k: None
    m._smoke_fingerprint = lambda: {"yt-dlp": "1", "js_runtime": "unknown"}
    m._smoke_vocab = lambda sheet_id: (["q"], ["c"])
    m._smoke_discover = lambda *a, **k: (["https://www.youtube.com/watch?v=1",
                                          "https://www.youtube.com/watch?v=2"],
                                         ["https://www.twitch.tv/x"], [])
    m._smoke_js_runtime = lambda url: "deno-x"
    m._smoke_schedule_rows = lambda sheet_id: [["URL", "Streamer"], ["a", "b"],
                                               ["c", "d"], ["e", "f"]]
    m._smoke_write_schedule = lambda *a, **k: (True, "", [])
    m._smoke_append_history = lambda entry: calls.append("history")

    def _boom(rest):
        calls.append("start")
        raise SystemExit(1)          # event_status exits 1 when FAILs remain

    m.event_start = _boom
    m.event_stop = lambda rest: calls.append("stop")
    try:
        try:
            m.smoketest_cmd(["--json", "--minutes", "1"])
        except SystemExit as exc:
            calls.append(f"exit{exc.code}")
    finally:
        for name, fn in saved.items():
            setattr(m, name, fn)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    assert "start" in calls, calls
    assert "stop" in calls, "teardown skipped: services left running"
    assert "history" in calls, "verdict/history lost"
    assert "exit1" in calls, calls



def t_smoketest_runs_the_rundown_when_event_start_exits_zero():
    """`event start` ends through event_status, which exits 0 when the stack is
    ready. Treating every SystemExit as an abort skips the whole rundown on a
    healthy bring-up."""
    calls = []
    saved = {name: getattr(m, name) for name in
             ("_active_profile_name", "_relay_is_alive", "_smoke_confirm",
              "_smoke_fingerprint", "_smoke_vocab", "_smoke_discover",
              "_smoke_js_runtime", "_smoke_schedule_rows", "_smoke_write_schedule",
              "_smoke_append_history", "event_start", "event_stop",
              "_smoke_rundown", "_smoke_observe")}
    saved_env = {k: os.environ.get(k) for k in
                 ("RACECAST_SHEET_ID", "RACECAST_SHEET_PUSH_URL")}
    os.environ["RACECAST_SHEET_ID"] = "sheet"
    os.environ["RACECAST_SHEET_PUSH_URL"] = "https://example.invalid/w"
    m._active_profile_name = lambda *a, **k: "testing"
    m._relay_is_alive = lambda *a, **k: False
    m._smoke_confirm = lambda *a, **k: None
    m._smoke_fingerprint = lambda: {"yt-dlp": "1", "js_runtime": "unknown"}
    m._smoke_vocab = lambda sheet_id: (["q"], ["c"])
    m._smoke_discover = lambda *a, **k: (["https://www.youtube.com/watch?v=1",
                                          "https://www.youtube.com/watch?v=2"],
                                         ["https://www.twitch.tv/x"], [])
    m._smoke_js_runtime = lambda url: "deno-x"
    m._smoke_schedule_rows = lambda sheet_id: [["URL", "Streamer"],
                                               ["https://www.youtube.com/watch?v=o", "A"],
                                               ["https://www.twitch.tv/o", "B"],
                                               ["https://youtu.be/o", "C"]]
    m._smoke_write_schedule = lambda *a, **k: (True, "", [])
    m._smoke_append_history = lambda entry: None
    m.event_start = lambda rest: (_ for _ in ()).throw(SystemExit(0))
    m.event_stop = lambda rest: calls.append("stop")
    m._smoke_rundown = lambda say: calls.append("rundown") or []
    m._smoke_observe = lambda minutes, say: calls.append("observe") or []
    try:
        try:
            m.smoketest_cmd(["--json", "--minutes", "1"])
        except SystemExit:
            # The command exits through SystemExit by design; this test asserts
            # on the teardown it ran on the way out, not on the exit code.
            pass
    finally:
        for name, fn in saved.items():
            setattr(m, name, fn)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    assert calls == ["rundown", "observe", "stop"], calls

def t_smoketest_teardown_failure_reaches_the_verdict():
    """A failing `event stop` has to be a check, not a say() note: a note is
    suppressed entirely under --json, so a run prints PASS, exits 0 and leaves the
    relay pulling two strangers' streams."""
    seen = {}
    saved = {name: getattr(m, name) for name in
             ("_active_profile_name", "_relay_is_alive", "_smoke_confirm",
              "_smoke_fingerprint", "_smoke_vocab", "_smoke_discover",
              "_smoke_js_runtime", "_smoke_schedule_rows", "_smoke_write_schedule",
              "_smoke_append_history", "event_start", "event_stop",
              "_smoke_rundown", "_smoke_observe")}
    saved_env = {k: os.environ.get(k) for k in
                 ("RACECAST_SHEET_ID", "RACECAST_SHEET_PUSH_URL")}
    os.environ["RACECAST_SHEET_ID"] = "sheet"
    os.environ["RACECAST_SHEET_PUSH_URL"] = "https://example.invalid/w"
    m._active_profile_name = lambda *a, **k: "testing"
    m._relay_is_alive = lambda *a, **k: False
    m._smoke_confirm = lambda *a, **k: None
    m._smoke_fingerprint = lambda: {"yt-dlp": "1", "js_runtime": "unknown"}
    m._smoke_vocab = lambda sheet_id: (["q"], ["c"])
    m._smoke_discover = lambda *a, **k: (["https://www.youtube.com/watch?v=1",
                                          "https://www.youtube.com/watch?v=2"],
                                         ["https://www.twitch.tv/x"], [])
    m._smoke_js_runtime = lambda url: "deno-x"
    m._smoke_schedule_rows = lambda sheet_id: [["URL", "Streamer"],
                                               ["https://www.youtube.com/watch?v=o", "A"],
                                               ["https://www.twitch.tv/o", "B"],
                                               ["https://youtu.be/o", "C"]]
    m._smoke_write_schedule = lambda *a, **k: (True, "", [])
    m._smoke_append_history = lambda entry: seen.update(entry=entry)
    m.event_start = lambda rest: None
    m._smoke_rundown = lambda say: []
    m._smoke_observe = lambda minutes, say: []

    def _stop_boom(rest):
        raise SystemExit("relay stop failed")

    m.event_stop = _stop_boom
    code = None
    try:
        try:
            m.smoketest_cmd(["--json", "--minutes", "1"])
        except SystemExit as exc:
            code = exc.code
    finally:
        for name, fn in saved.items():
            setattr(m, name, fn)
        for k, v in saved_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    names = [c["name"] for c in (seen.get("entry") or {}).get("checks", [])]
    assert "teardown" in names, names
    assert code == 1, code
    # The URLs the run blanked are recorded; nothing restores them.
    assert (seen.get("entry") or {}).get("cleared"), "pre-run URLs not recorded"


# _open_url: the browser must not inherit the frozen library path. Under
# LD_LIBRARY_PATH=/tmp/_MEI… even /bin/bash dies with "undefined symbol:
# rl_print_keybinding", so google-chrome never starts, and webbrowser sends the
# child's stderr to devnull so nothing says why. (#572, #573)

def t_url_opener_argv_prefers_xdg_open():
    got = m.url_opener_argv("linux", "http://127.0.0.1:8089/",
                            which=lambda t: "/usr/bin/" + t)
    assert got == ["/usr/bin/xdg-open", "http://127.0.0.1:8089/"], got


def t_url_opener_argv_gio_ends_option_parsing():
    """gio takes the URL after an `open` verb; `--` stops option parsing there,
    matching what CPython's own webbrowser passes."""
    got = m.url_opener_argv("linux", "http://h/",
                            which=lambda t: "/usr/bin/gio" if t == "gio" else None)
    assert got == ["/usr/bin/gio", "open", "--", "http://h/"], got


def t_url_opener_argv_macos_uses_open():
    got = m.url_opener_argv("darwin", "http://h/", which=lambda t: "/usr/bin/" + t)
    assert got == ["/usr/bin/open", "http://h/"], got


def t_url_opener_argv_refuses_anything_but_http():
    """`open`/`gio open` launch a FILE with its default application. Only ever
    spawn them for a real http(s) URL, so a future caller handing over a path, or
    a `-`-leading string, can never reach them."""
    for plat in ("linux", "darwin"):
        for bad in ("/etc/passwd", "-x", "file:///etc/passwd", "javascript:x", ""):
            assert m.url_opener_argv(plat, bad, which=lambda t: "/usr/bin/" + t) is None, (plat, bad)


def t_url_opener_argv_none_when_there_is_nothing_to_spawn():
    assert m.url_opener_argv("win32", "http://h/", which=lambda t: "C:/x") is None, \
        "windows has no library-path problem, so there is nothing to fix there"
    assert m.url_opener_argv("linux", "http://h/", which=lambda t: None) is None, \
        "a Linux box without any opener: fall back rather than invent one"


class _FakeOpenerProc:
    """Popen stand-in for the URL opener: `rc` None = still running, else exit code."""

    def __init__(self, rc):
        self._rc = rc

    def poll(self):
        return self._rc


def _capture_open_url(env, platform="linux", which=lambda t: "/usr/bin/" + t,
                      rc=0, stderr_text=b"", raises=None):
    """Run _open_url with stubbed seams. Returns (popen_calls, browser_calls, out)."""
    popen_calls, wb_calls, out = [], [], []

    def _popen(argv, **kw):
        if raises is not None:
            raise raises
        popen_calls.append((argv, kw))
        if stderr_text:
            kw["stderr"].write(stderr_text)
        return _FakeOpenerProc(rc)

    saved_env = m.sv.external_tool_env
    buf = io.StringIO()
    try:
        m.sv.external_tool_env = lambda *a, **k: env
        with contextlib.redirect_stdout(buf):
            m._open_url("http://127.0.0.1:8089/", which=which, platform=platform,
                        popen=_popen, sleep=lambda _s: None, browser=wb_calls.append)
    finally:
        m.sv.external_tool_env = saved_env
    out.extend(buf.getvalue().splitlines())
    return popen_calls, wb_calls, out


def t_open_url_hands_the_opener_a_de_pyinstaller_env():
    clean = {"PATH": "/usr/bin"}          # what external_tool_env returns when frozen
    popen_calls, wb_calls, _out = _capture_open_url(clean)
    assert not wb_calls, "webbrowser.open would inherit the frozen environment"
    assert len(popen_calls) == 1, popen_calls
    argv, kw = popen_calls[0]
    assert argv == ["/usr/bin/xdg-open", "http://127.0.0.1:8089/"], argv
    assert kw["env"] is clean, kw
    # Detached via the repo's own per-OS helper, not a hardcoded flag. Asserting
    # the helper's OWN answer, never `start_new_session is True`: on the Windows
    # runner that key does not exist (creationflags does), so pinning one OS's
    # answer here goes green on macOS/Linux and red on windows-latest, the same
    # cross-platform trap CLAUDE.md records for os.path.join.
    for key, val in m.sv.spawn_kwargs(os.name).items():
        assert kw.get(key) == val, (key, kw)
    # stderr is CAPTURED, never DEVNULL; a silent linker death is invisible. (#572)
    assert kw["stderr"] is not m.subprocess.DEVNULL, kw


def t_url_opener_detaches_per_os():
    """Both branches of the detach helper, checked from any OS. The matrix runs
    this file on Windows too, where the POSIX answer is simply absent."""
    assert m.sv.spawn_kwargs("posix") == {"start_new_session": True}
    assert "creationflags" in m.sv.spawn_kwargs("nt")


def t_open_url_treats_a_clean_exit_as_success():
    """A URL opener HANDS OVER and exits. Unlike a GUI app, being gone is the
    normal case, so the exit CODE decides, not whether it is still running."""
    _popen, wb_calls, _out = _capture_open_url({"PATH": "/usr/bin"}, rc=0)
    assert not wb_calls, "a successful xdg-open must not also open a second browser"


def t_open_url_reports_a_failing_opener_then_falls_back():
    popen_calls, wb_calls, out = _capture_open_url(
        {"PATH": "/usr/bin"}, rc=3, stderr_text=b"gio: no handler\nsecond line\n")
    assert len(popen_calls) == 1
    assert wb_calls == ["http://127.0.0.1:8089/"], wb_calls
    joined = " | ".join(out)
    assert "no handler" in joined, joined            # the opener's own words
    assert "open http://127.0.0.1:8089/ yourself" in joined, joined


def t_open_url_reports_a_bare_exit_code_when_the_opener_said_nothing():
    _p, wb_calls, out = _capture_open_url({"PATH": "/usr/bin"}, rc=4)
    assert wb_calls, "a non-zero exit must still fall back"
    assert "exit 4" in " | ".join(out), out


def t_open_url_falls_back_when_the_opener_cannot_start():
    """Popen itself raises when the opener vanishes between which() and the spawn."""
    _p, wb_calls, out = _capture_open_url({"PATH": "/usr/bin"},
                                          raises=OSError("No such file"))
    assert wb_calls == ["http://127.0.0.1:8089/"], wb_calls
    assert "No such file" in " | ".join(out), out


def t_open_url_uses_webbrowser_off_the_frozen_build():
    """external_tool_env() returns None when not frozen, so a source run must keep
    webbrowser's own browser discovery, unchanged."""
    popen_calls, wb_calls, _out = _capture_open_url(None)
    assert wb_calls == ["http://127.0.0.1:8089/"], wb_calls
    assert not popen_calls, popen_calls


def t_open_url_falls_back_when_there_is_no_opener():
    popen_calls, wb_calls, _out = _capture_open_url({"PATH": "/usr/bin"},
                                                    which=lambda t: None)
    assert wb_calls == ["http://127.0.0.1:8089/"], wb_calls
    assert not popen_calls, popen_calls



def t_device_name_for_maps_a_picked_value_to_its_name():
    devs = [{"name": "Mikrofon (K66)", "value": "{a}"}, {"name": "Default", "value": "default"}]
    assert m.device_name_for(devs, "{a}") == "Mikrofon (K66)"
    assert m.device_name_for(devs, "{gone}") is None
    assert m.device_name_for(devs, None) is None


def t_devices_write_data_stores_the_mic_name():
    # #668: the name lets the relay re-find a mic whose OS id changed.
    p = os.path.join(tempfile.mkdtemp(prefix="racecast-devwrite-micname-"), ".env")
    open(p, "w", encoding="utf-8").close()
    res = m.devices_write_data(None, None, "MIC-ID", mic_name="Mikrofon (K66)", path=p)
    assert res["ok"], res
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    assert "RACECAST_MIC=MIC-ID" in text and "RACECAST_MIC_NAME=Mikrofon (K66)" in text, text


def t_ai_analysis_cli_routes_and_defaults_to_preview():
    action=m.route(['telemetry','analyze','fixture','--session','1','--agent','coach'])
    assert action['verb']=='analyze'
    calls=[];original=m.ai_request_data
    try:
        def request(op,payload):calls.append((op,payload));return {'ok':True}
        m.ai_request_data=request
        out=io.StringIO()
        with contextlib.redirect_stdout(out):
            m.telemetry_analyze_cmd(['fixture','--session','1','--agent','coach','--laps','2,3','--reference','ref:1:8'])
        assert calls[0][0]=='preview' and calls[0][1]['laps']==[2,3]
        assert calls[0][1]['references']==[{'rec':'ref','session':1,'lap':8}]
        assert json.loads(out.getvalue())['ok'] is True
        assert 'telemetry analyze' in m.usage_for('telemetry')
    finally:m.ai_request_data=original


# --- #1038: switch the OBS collection before arming a local capture feed ---------

_BUSY_PAUSED = ("stint source unavailable: paused after 5 attempts; /next or /reload "
                "to retry (capture device busy or missing. Close any other program "
                "using it (OBS capture source, Elgato utility); see feed log)")


def _drive_event_start_to_relay(obs_running, switched, relay_up=True, fetch=None):
    """Run event_start up to relay_start (which raises) with every side effect stubbed.
    Returns the ordered call log."""
    class _Reached(Exception):
        pass

    ev = m._event_modules()[0]
    calls = []
    saved = (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
             m._wait_for_obs_ready, m._check_scene_collection, m._relay_http_ok,
             m._relay_fetch_json, m.relay_start)
    with tempfile.TemporaryDirectory() as tmp:
        m._event_gate_results = lambda e, p: []
        m._tailscale_connect = lambda e: "ok"
        ev.app_running = lambda app, platform=None: obs_running if app == "obs" else True
        m._runtime_dir = lambda: tmp

        def _ready(timeout=m.OBS_READY_TIMEOUT_S, early=False):
            calls.append("obs-ready")
            return True
        m._wait_for_obs_ready = _ready

        def _check():
            calls.append("collection")
            return switched
        m._check_scene_collection = _check
        m._relay_http_ok = lambda: relay_up

        def _fetch(url, timeout=3):
            calls.append(url.rsplit(str(m.RELAY_PORT), 1)[1])
            if fetch is not None:
                return fetch(url)
            return {"feeds": {"A": {"state": "idle", "last_error": _BUSY_PAUSED}}}
        m._relay_fetch_json = _fetch

        def _boom(_rest):
            calls.append("relay_start")
            raise _Reached()
        m.relay_start = _boom
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.event_start([], _new_session=False)
            raise AssertionError("expected to reach relay_start")
        except _Reached:
            return calls
        finally:
            (m._event_gate_results, m._tailscale_connect, ev.app_running, m._runtime_dir,
             m._wait_for_obs_ready, m._check_scene_collection, m._relay_http_ok,
             m._relay_fetch_json, m.relay_start) = saved


def t_event_start_checks_collection_before_relay_when_obs_running():
    calls = _drive_event_start_to_relay(obs_running=True, switched=False)
    assert calls == ["obs-ready", "collection", "relay_start"], calls
    # OBS not running yet: nothing to align, the late check after the launch covers it.
    calls = _drive_event_start_to_relay(obs_running=False, switched=False)
    assert calls == ["relay_start"], calls


def t_event_start_early_switch_retries_busy_feeds_of_a_running_relay():
    calls = _drive_event_start_to_relay(obs_running=True, switched=True)
    assert calls == ["obs-ready", "collection", "/status", "/reload/A", "relay_start"], calls
    # No relay up yet: nothing can be paused, no status probe at all.
    calls = _drive_event_start_to_relay(obs_running=True, switched=True, relay_up=False)
    assert calls == ["obs-ready", "collection", "relay_start"], calls


def t_event_start_survives_a_failed_busy_feed_retry():
    def _fail(url):
        raise OSError("connection refused")
    calls = _drive_event_start_to_relay(obs_running=True, switched=True, fetch=_fail)
    assert calls[-1] == "relay_start", calls


def _reload_busy(status, fail_reload=False, fail_status=False, timeouts=None):
    urls = []

    def _fetch(url, timeout=3):
        path = url.rsplit(str(m.RELAY_PORT), 1)[1]
        urls.append(path)
        if timeouts is not None:
            timeouts[path] = timeout
        if path == "/status":
            if fail_status:
                raise OSError("timed out")
            return status
        if fail_reload:
            raise OSError("connection reset")
        return {"ok": True}
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        got = m._reload_busy_local_feeds(fetch=_fetch)
    return got, urls, buf.getvalue()


def t_reload_busy_local_feeds_only_touches_busy_paused_feeds():
    status = {"feeds": {
        "A": {"state": "idle", "last_error": _BUSY_PAUSED},            # the #1038 case
        "B": {"state": "serving", "last_error": _BUSY_PAUSED},         # playing: never
    }}
    got, urls, out = _reload_busy(status)
    assert got == ["A"] and urls == ["/status", "/reload/A"], (got, urls)
    assert "Feed A" in out, out
    # A remote feed paused on dead serves is a real source problem, not the card.
    status = {"feeds": {
        "A": {"state": "idle", "last_error": "stint source unavailable: paused after 5 "
              "attempts; /next or /reload to retry"},
        "B": {"state": "connecting", "last_error": None},
    }}
    got, urls, _ = _reload_busy(status)
    assert got == [] and urls == ["/status"], (got, urls)
    # Still retrying on its own (busy, but not yet paused): leave it to its own backoff.
    status = {"feeds": {"A": {"state": "connecting",
                              "last_error": "capture device busy or missing. Close"}}}
    got, urls, _ = _reload_busy(status)
    assert got == [] and urls == ["/status"], (got, urls)
    # Idle between attempts with a busy error but no pause: not the relay giving up.
    status = {"feeds": {"A": {"state": "idle",
                              "last_error": "capture device busy or missing. Close"}}}
    got, urls, _ = _reload_busy(status)
    assert got == [] and urls == ["/status"], (got, urls)
    # A deactivated (stopped) feed is the operator's choice.
    status = {"feeds": {"A": {"state": "stopped", "last_error": _BUSY_PAUSED}}}
    got, urls, _ = _reload_busy(status)
    assert got == [] and urls == ["/status"], (got, urls)


def t_reload_busy_local_feeds_failure_is_one_line_never_raises():
    status = {"feeds": {"A": {"state": "idle", "last_error": _BUSY_PAUSED}}}
    got, urls, out = _reload_busy(status, fail_reload=True)
    assert got == [] and urls == ["/status", "/reload/A"], (got, urls)
    assert len(out.strip().splitlines()) == 1 and "RELOAD A" in out, out
    got, urls, out = _reload_busy(status, fail_status=True)
    assert got == [] and urls == ["/status"], (got, urls)
    assert len(out.strip().splitlines()) == 1, out
    # A malformed status (solo mode has empty feeds; junk has none) is a no-op.
    for junk in ({"feeds": {}}, {}, None, {"feeds": {"A": "x"}}):
        got, urls, _ = _reload_busy(junk)
        assert got == [] and urls == ["/status"], (junk, got, urls)


def t_align_scene_collection_retries_only_after_a_switch():
    saved = (m._check_scene_collection, m._reload_busy_local_feeds)
    calls = []
    try:
        m._reload_busy_local_feeds = lambda: calls.append("reload") or []
        m._check_scene_collection = lambda: False
        m._align_scene_collection()
        assert calls == [], "no switch -> no feed reload"
        m._check_scene_collection = lambda: True
        assert m._align_scene_collection() is True
        assert calls == ["reload"], calls
        # The outcome passes through, so event start can tell "OBS not reached".
        m._check_scene_collection = lambda: None
        assert m._align_scene_collection() is None and calls == ["reload"], calls
    finally:
        m._check_scene_collection, m._reload_busy_local_feeds = saved


def t_check_scene_collection_returns_whether_it_switched():
    obs_ws = _obsws_module()
    expected = "GT Racing Endurance — demo"
    saved = (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
             m._active_obs_collection, m._collection_switch_enabled)
    try:
        m._active_obs_collection = lambda: expected
        m._collection_switch_enabled = lambda: True
        mismatch = obs_ws.scene_collection_status(
            "Solo", ["Solo", expected], expected=expected)
        match = obs_ws.scene_collection_status(expected, ["Solo", expected],
                                               expected=expected)
        for st, set_ok, want in ((mismatch, True, True), (mismatch, False, False),
                                 (match, True, False), (None, True, None)):
            obs_ws.get_scene_collection = lambda st=st, **kw: (st, "refused")
            obs_ws.set_scene_collection = lambda name, set_ok=set_ok, **kw: (set_ok, "x")
            with contextlib.redirect_stdout(io.StringIO()):
                got = m._check_scene_collection()
            assert got is want, (st, set_ok, got)

        def _raise(**kw):
            raise OSError("refused")
        obs_ws.get_scene_collection = _raise
        with contextlib.redirect_stdout(io.StringIO()):
            assert m._check_scene_collection() is None, "an exception is not reaching OBS"
    finally:
        (obs_ws.get_scene_collection, obs_ws.set_scene_collection,
         m._active_obs_collection, m._collection_switch_enabled) = saved


def t_local_busy_marks_match_the_relay():
    # racecast.py recognises a busy-paused local feed by text from the relay's
    # /status last_error. Pin the marks to the relay's own strings.
    spec2 = importlib.util.spec_from_file_location(
        "feeds_busy", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    feeds = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(feeds)
    assert m.LOCAL_BUSY_MARK in feeds.LOCAL_DEVICE_BUSY, feeds.LOCAL_DEVICE_BUSY
    with open(os.path.join(ROOT, "src", "relay", "racecast-feeds.py"),
              encoding="utf-8") as fh:
        src = fh.read()
    assert f'"stint source unavailable: {m.FEED_PAUSED_MARK}' in src


def t_reload_busy_local_feeds_outlasts_the_relays_sheet_refresh():
    # Relay.reload() runs source.refresh(timeout=6) before it answers, so the reload
    # call needs more than the 3 s default or a slow Sheet prints a false failure.
    status = {"feeds": {"A": {"state": "idle", "last_error": _BUSY_PAUSED}}}
    timeouts = {}
    got, _, out = _reload_busy(status, timeouts=timeouts)
    assert got == ["A"], out
    assert timeouts["/reload/A"] == m.RELAY_RELOAD_TIMEOUT_S >= 10, timeouts


def t_wait_for_obs_ready_early_probe_says_it_will_retry():
    obs_ws = _obsws_module()
    saved = obs_ws.wait_until_ready
    try:
        obs_ws.wait_until_ready = lambda timeout=0, **kw: (False, "207 not ready")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert m._wait_for_obs_ready(timeout=5, early=True) is False
        out = buf.getvalue()
        assert "may be skipped" not in out, out
        assert "after the launches" in out, out
        # The late (default) probe keeps its warning: nothing retries after it.
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert m._wait_for_obs_ready(timeout=5) is False
        assert "may be skipped" in buf.getvalue(), buf.getvalue()
    finally:
        obs_ws.wait_until_ready = saved


def _drive_event_start_to_late_obs(obs_running, early_ready, early_outcome):
    """Run event_start through to the late OBS steps (stops at the page refresh) with
    every side effect stubbed. Returns the ordered call log."""
    import install_apps

    class _Reached(Exception):
        pass

    ev = m._event_modules()[0]
    calls = []
    names = ("_event_gate_results", "_tailscale_connect", "_runtime_dir",
             "_wait_for_obs_ready", "_check_scene_collection", "_relay_http_ok",
             "relay_start", "_event_launch", "companion_start", "_companion_cmds",
             "_funnel_auto_enabled", "_refresh_obs_pages")
    saved = {n: getattr(m, n) for n in names}
    saved_ev = (ev.app_running, ev.wait_until_up)
    saved_present = install_apps.app_present
    with tempfile.TemporaryDirectory() as tmp:
        m._event_gate_results = lambda e, p: []
        m._tailscale_connect = lambda e: "ok"
        ev.app_running = lambda app, platform=None: obs_running if app == "obs" else True
        ev.wait_until_up = lambda probes: {}
        m._runtime_dir = lambda: tmp

        def _ready(timeout=m.OBS_READY_TIMEOUT_S, early=False):
            calls.append("obs-ready-early" if early else "obs-ready")
            return early_ready if early else True
        m._wait_for_obs_ready = _ready

        def _check():
            calls.append("collection")
            return early_outcome if "relay_start" not in calls else False
        m._check_scene_collection = _check
        m._relay_http_ok = lambda: False
        m.relay_start = lambda rest: calls.append("relay_start")
        m._event_launch = lambda e, app: calls.append("launch-" + app)
        m.companion_start = lambda rest: None
        m._companion_cmds = lambda cc: None
        m._funnel_auto_enabled = lambda: False
        install_apps.app_present = lambda app, platform: False

        def _refresh():
            calls.append("refresh")
            raise _Reached()
        m._refresh_obs_pages = _refresh
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                m.event_start([], _new_session=False)
            raise AssertionError("expected to reach the page refresh")
        except _Reached:
            return calls
        finally:
            for n, v in saved.items():
                setattr(m, n, v)
            ev.app_running, ev.wait_until_up = saved_ev
            install_apps.app_present = saved_present


def t_event_start_skips_the_late_collection_check_after_step_2b_reached_obs():
    # Step 2b reached OBS (here: a refused switch while OBS streams): the late check
    # would only print the same warning twice. Page refresh still runs.
    calls = _drive_event_start_to_late_obs(True, True, False)
    assert calls == ["obs-ready-early", "collection", "relay_start", "obs-ready",
                     "refresh"], calls
    calls = _drive_event_start_to_late_obs(True, True, True)
    assert calls.count("collection") == 1 and calls[-1] == "refresh", calls
    # Step 2b ran but OBS did not answer the collection request: check again late.
    calls = _drive_event_start_to_late_obs(True, True, None)
    assert calls == ["obs-ready-early", "collection", "relay_start", "obs-ready",
                     "collection", "refresh"], calls
    # The early readiness probe timed out: step 2b never asked, the late check runs.
    calls = _drive_event_start_to_late_obs(True, False, False)
    assert calls == ["obs-ready-early", "relay_start", "obs-ready", "collection",
                     "refresh"], calls
    # OBS launched by event start: only the late check.
    calls = _drive_event_start_to_late_obs(False, True, False)
    assert calls == ["relay_start", "launch-obs", "obs-ready", "collection",
                     "refresh"], calls


def t_report_send_from_the_ui_sends_only_a_generated_report():
    from unittest import mock
    d = tempfile.mkdtemp()
    reports, outside = os.path.join(d, "reports"), os.path.join(d, "secret.txt")
    os.makedirs(reports)
    good = os.path.join(reports, "event.html")
    for p in (good, outside):
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("x")
    sent = []
    with mock.patch.object(m, "_reports_dir", lambda: reports), \
            mock.patch.object(m, "_send_report_core", lambda path, **kw: sent.append(path)):
        for bad in (outside, os.path.join(reports, "..", "secret.txt"), os.path.join(reports, "nope.html")):
            r = m.report_send_data(bad)
            assert not r["ok"], (bad, r)
        assert sent == [], "no file outside the reports dir reaches the league webhook"
        assert m.report_send_data(good)["ok"] and sent == [good]

def t_a_busy_own_relay_gets_more_than_one_probe_before_a_heal():
    answers, slept = [False, False, True], []
    busy = m._relay_responds(True, probe=lambda: answers.pop(0), sleep=slept.append)
    assert busy is True and len(slept) == 2, "a relay busy for a few seconds is not killed off the air"
    calls = []
    foreign = m._relay_responds(False, probe=lambda: calls.append(1) or False, sleep=slept.append)
    assert foreign is False and calls == [1], "a foreign or split holder is judged on one probe"

def t_ai_start_and_the_ui_service_turn_termination_into_cleanup():
    import ai_jobs
    from unittest import mock
    calls = []

    class _Ctl:
        def start(self, payload, background):
            calls.append(("start", background))
            return {"ok": True}
    with mock.patch.object(ai_jobs, "interrupt_on_termination", lambda: calls.append("signals")), \
            mock.patch.object(m, "_ai_controller", _Ctl), \
            contextlib.redirect_stdout(io.StringIO()):
        m.telemetry_analyze_cmd(["rec", "--session", "1", "--start"])
    assert calls == ["signals", ("start", False)], "signals are routed before a foreground analysis starts"
    if os.name == "nt":
        return
    import signal, socket, subprocess, urllib.request
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    # A file, not a pipe: a descendant holding an inherited pipe must not stand in for the UI's exit.
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "src", "racecast.py"), "ui", "--no-browser"],
                                env=dict(os.environ, RACECAST_UI_PORT=str(port)), stdout=log,
                                stderr=subprocess.STDOUT)
        try:
            deadline, ready = time.monotonic() + 60, False
            while not ready and proc.poll() is None and time.monotonic() < deadline:
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1); ready = True
                except Exception:
                    time.sleep(0.2)
            proc.send_signal(signal.SIGTERM)
            try:
                proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                pass  # judged below from proc.poll()
            code = proc.poll()
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait()
        log.seek(0)
        out = log.read().decode("utf-8", "replace")
    assert ready, "racecast ui never answered /api/ping: " + out[-2000:]
    assert code is not None, "racecast ui ignored SIGTERM for 60 s: " + out[-2000:]
    assert "Control Center stopped" in out, f"a SIGTERM runs the UI's shutdown (exit {code}): " + out[-2000:]


if __name__ == "__main__":
    # Only here: tools/e2e-scene-layouts.py imports this file and runs a solo profile.
    m._profile_is_solo = lambda: False   # an endurance league, whatever profile this machine has active
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
