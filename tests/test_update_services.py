#!/usr/bin/env python3
"""Stdlib checks for what `racecast update` does with running parts. Run: python3 tests/test_update_services.py"""
import contextlib, io, os, subprocess, sys, tempfile, time, types, urllib.error
from unittest.mock import patch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import obs_ws                     # noqa: E402
import update_services as m       # noqa: E402

RELAY = {"alive": True, "http_ok": True, "starting": False, "mode": "live", "profile": "iro"}
IDLE = {"relay": RELAY, "active_profile": "iro", "streams": False, "simulcast": None,
        "outputs": False, "obs_note": "", "obs_running": True, "part_live": False}


def _why(**over):
    return m.live_reason(**{**IDLE, **over})


def t_an_idle_machine_may_update():
    assert _why() == ""
    assert _why(relay={"alive": False}) == ""
    assert _why(outputs=None, obs_running=False, obs_note="refused") == "", "OBS is closed"
    assert _why(part_live=True) == "", "OBS says nothing streams, so the Part record is stale"
    assert _why(simulcast={"publishing": False}) == ""


def t_a_live_program_refuses():
    assert "streaming or recording" in _why(outputs=True)
    assert "static streams" in _why(streams=True)
    assert "YouTube and Twitch" in _why(simulcast={"publishing": True})


def t_an_unreadable_obs_counts_as_live():
    assert "could not read" in _why(outputs=None) and "wrong password" in _why(outputs=None, obs_note="wrong password")
    assert "could not read" in _why(outputs=None, obs_running=False, part_live=True)


def t_a_relay_that_cannot_be_restored_refuses():
    assert "still starting" in _why(relay={**RELAY, "http_ok": False, "starting": True})
    assert "does not answer" in _why(relay={**RELAY, "http_ok": False})
    assert "simulation" in _why(relay={**RELAY, "mode": "simulation"})
    assert "profile iro" in _why(active_profile="other")


class _Session:
    def __init__(self, stream, record):
        self.states = {"GetStreamStatus": stream, "GetRecordStatus": record}

    def request(self, kind, _data):
        return {"outputActive": self.states[kind]}


def t_obs_outputs_cover_stream_and_recording():
    read = lambda *states: obs_ws.outputs_active(session=_Session(*states))[0]  # noqa: E731
    assert read(True, False) is True and read(False, True) is True
    assert read(False, False) is False
    assert read(False, None) is None, "an unknown state is no all-clear"


class _Host:
    """The racecast functions update_services uses, with a fake relay."""

    def __init__(self, relay=True, comes_up=True):
        self.relay, self.comes_up, self.calls = relay, comes_up, []
        self.dir = tempfile.mkdtemp()

    def _frozen_child_env(self):
        return {"RACECAST_PROFILE": "iro", "RACECAST_UI_PORT": "9", "KEEP": "1"}

    def _runtime_base_dir(self):
        return self.dir

    def _own_ui_port(self):
        return 8099

    def _relay_is_alive(self):
        return self.relay

    def _restart_resume_args(self, rest):
        return ["--stint", "4"], ""

    def relay_stop(self, rest):
        self.calls.append("relay stop")
        self.relay = False

    def _stop_simulcast(self):
        self.calls.append("simulcast stop")
        return True

    def _read_env_file(self):
        return {"RACECAST_UI_PORT": "9"}

    def _ui_app_log_dir(self):
        return self.dir

    def run(self, argv, env=None, **_kw):
        self.calls.append(" ".join(argv))
        if argv[1:3] == ["relay", "start"]:
            self.relay = self.comes_up
        return 0


@contextlib.contextmanager
def _running(host, simulcast):
    with patch.object(m.simulcast, "client_status", lambda base: {"publishing": False} if simulcast else None), \
         patch.object(m.simulcast, "wait_gone", lambda *a: True), \
         patch.object(m.subprocess, "call", host.run), contextlib.redirect_stdout(io.StringIO()):
        yield m.Services(host)


def t_what_ran_comes_back_with_its_stint():
    host = _Host()
    with _running(host, True) as services:
        services.stop()
        assert services.env[m.SWAPPING] == "1", "the children must not delete the old files yet"
        assert services.start("new") is True
    assert host.calls == ["simulcast stop", "relay stop", "new relay start --stint 4", "new " + m.RESUME_SIMULCAST]


def t_what_was_stopped_stays_stopped():
    host = _Host(relay=False)
    with _running(host, False) as services:
        services.stop()
        assert services.start("new") is True
    assert host.calls == []


def t_a_relay_that_does_not_come_up_is_reported():
    host = _Host(comes_up=False)
    with _running(host, False) as services:
        services.stop()
        assert services.start("new") is False


def t_the_control_center_restarts_without_the_settings_of_the_old_one():
    host = _Host(relay=False)
    spawned = []
    with _running(host, False) as services, \
         patch.object(m.subprocess, "run", lambda *a, **kw: types.SimpleNamespace(returncode=0)), \
         patch.object(m.subprocess, "Popen", lambda argv, **kw: spawned.append((argv, kw["env"]))):
        services.stop()
        services.finish("new")
    argv, env = spawned[0]
    assert argv == ["new", m.FINISH, "--wait", str(os.getpid()), "--ui-port", "8099"]
    assert env == {"KEEP": "1"}, "the .env and the active profile are read afresh"


def t_an_older_version_gets_no_hidden_step():
    host = _Host(relay=False)
    with _running(host, False) as services, patch.object(m.subprocess, "run", lambda *a, **kw: types.SimpleNamespace(returncode=1)), \
         patch.object(m.subprocess, "Popen") as popen:
        services.stop()
        services.finish("new")
    assert not popen.called


def _http_error(code):
    return urllib.error.HTTPError("http://x", code, "busy", {}, io.BytesIO(b"{}"))


def t_a_busy_control_center_is_asked_again():
    answers = [_http_error(409), None]

    def post(_url):
        answer = answers.pop(0)
        if answer:
            raise answer
    assert m.quit_ui(1, post=post, sleep=lambda s: None) is True and not answers
    ticks = iter(range(0, 1000, 100))

    def busy(_url):
        raise _http_error(409)
    assert m.quit_ui(1, wait_s=300, post=busy, clock=lambda: next(ticks), sleep=lambda s: None) is False


def t_the_last_step_restarts_the_control_center_and_cleans_up():
    spawned, logs = [], []
    with patch.object(m.services, "pid_alive", lambda pid: False), patch.object(m, "quit_ui", lambda port: True), \
         patch.object(m.time, "sleep", lambda s: None), \
         patch.object(m.subprocess, "Popen", lambda argv, **kw: spawned.append(argv)):
        code = m.finish_main(["--wait", "5", "--ui-port", "8099"], home=".", ui_argv=["ui", "--no-browser"],
                             cleanup=lambda: True, port_free=lambda port: True, log=logs.append)
    assert code == 0 and spawned == [["ui", "--no-browser"]], (spawned, logs)
    assert m.finish_main(["--check"], home=".", ui_argv=[], cleanup=None, port_free=None) == 0


def t_process_path_names_a_real_process():
    proc = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"], stdin=subprocess.PIPE)
    try:
        time.sleep(0.5)
        assert "python" in os.path.basename(m.process_path(proc.pid)).lower(), m.process_path(proc.pid)
    finally:
        proc.stdin.close()
        proc.wait(10)
    assert m.process_path(0) == "" or sys.platform == "win32"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and isinstance(fn, types.FunctionType):
            fn(); print("ok", name)
    print("ALL PASS")
