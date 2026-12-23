#!/usr/bin/env python3
"""Checks for the solo simulcast daemon (src/scripts/simulcast.py).
Run: python3 tests/test_simulcast.py
The end-to-end check needs ffmpeg; it skips without one unless SIMULCAST_REQUIRE_FFMPEG=1."""
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src", "scripts"))
import simulcast as sc  # noqa: E402

SIM = {"RACECAST_SIMULATION": "1"}


def t_redact_replaces_plain_and_quoted_keys():
    text = "rtmps://x/app/ab+c/d failed (ab%2Bc%2Fd)"
    out = sc.redact(text, ["ab+c/d"])
    assert "ab+c" not in out and "ab%2B" not in out and out.count("***") == 2, out


def t_redact_ignores_empty_keys():
    assert sc.redact("nothing here", ["", None]) == "nothing here"


def t_platform_url_uses_the_real_ingest_outside_a_simulation():
    env = {"RACECAST_SIMULATION": "0"}
    yt = sc.platform_url("youtube", "k1", env)
    tw = sc.platform_url("twitch", "k2", env)
    assert yt == "rtmps://a.rtmps.youtube.com:443/live2/k1", yt
    assert tw == "rtmps://ingest.global-contribute.live-video.net/app/k2", tw


def t_platform_url_in_a_simulation_goes_to_the_loopback_sink():
    env = dict(SIM, RACECAST_SIM_RTMP="rtmp://127.0.0.1:5555/live")
    assert sc.platform_url("twitch", "k", env) == "rtmp://127.0.0.1:5555/live/twitch-k"


def t_platform_url_in_a_simulation_without_sink_refuses_the_platform():
    try:
        sc.platform_url("youtube", "k", SIM)
    except ValueError:
        return
    raise AssertionError("a simulation must never reach a real platform")


def t_listener_binds_loopback_only():
    argv = sc.listener_argv("ffmpeg", 1234)
    assert "rtmp://127.0.0.1:1234/live/obs" in argv and "-listen" in argv, argv


def t_pusher_argv_reads_stdin_and_writes_flv():
    argv = sc.pusher_argv("ffmpeg", "rtmp://h/app/k")
    assert argv[argv.index("-i") + 1] == "pipe:0" and argv[-1] == "rtmp://h/app/k" and "flv" in argv, argv


def t_pusher_gives_up_a_dead_connection_on_its_own():
    argv = sc.pusher_argv("ffmpeg", "rtmp://h/app/k")
    assert argv[-3:-1] == ["-rw_timeout", sc.RW_TIMEOUT_US], argv


def t_a_pusher_whose_platform_takes_no_bytes_is_stalled():
    p = sc.Pusher("twitch", "k")
    now = 1000.0
    p._proc = object()
    p._fed_at, p._progress_at = now - 0.5, now - sc.STALL_S - 1
    assert p.stalled(now), "input arrives, nothing leaves: restart"
    p._progress_at = now - 1
    assert not p.stalled(now), "bytes still leave"
    p._fed_at, p._progress_at = now - 30, now - 30
    assert not p.stalled(now), "no input (OBS paused) is no stall"
    p._proc = None
    p._fed_at = now
    assert not p.stalled(now - 0)


def t_the_watchdog_kills_a_stalled_ffmpeg():
    class Proc:
        killed = False
        pid = 2 ** 31 - 1      # no real process: Windows hands it to taskkill

        def poll(self):
            return -9 if self.killed else None

        def kill(self):
            self.killed = True
    p = sc.Pusher("youtube", "k")
    proc = Proc()
    p._proc = proc
    p._fed_at, p._progress_at = time.monotonic(), time.monotonic() - sc.STALL_S - 1
    p._watch(proc, interval=0.01)
    assert proc.killed and p.state == sc.RETRYING, (proc.killed, p.state)
    assert "no data reached youtube" in p.status()["error"], p.status()


def t_kill_tree_takes_the_children_first_on_windows():
    calls = []

    class Proc:
        pid = 4711

        def poll(self):
            return None

        def kill(self):
            calls.append("kill")
    run = lambda argv, **kw: calls.append(argv)  # noqa: E731
    sc.kill_tree(Proc(), os_name="nt", run=run)
    assert calls == [["taskkill", "/F", "/T", "/PID", "4711"], "kill"], calls
    del calls[:]
    sc.kill_tree(Proc(), os_name="posix", run=run)
    assert calls == ["kill"], calls


def t_kill_tree_still_kills_when_taskkill_fails():
    killed = []

    class Proc:
        pid = 4711

        def poll(self):
            return None

        def kill(self):
            killed.append(1)

    def run(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 5)
    sc.kill_tree(Proc(), os_name="nt", run=run)
    assert killed


def t_kill_tree_ends_the_child_of_a_launcher():
    if os.name != "nt":
        return
    child = "import time; print('up', flush=True); time.sleep(60)"
    launcher = f"import subprocess, sys; subprocess.call([sys.executable, '-c', {child!r}])"
    proc = subprocess.Popen([sys.executable, "-c", launcher], stdout=subprocess.PIPE)
    assert proc.stdout.readline().strip() == b"up"
    eof = threading.Event()
    threading.Thread(target=lambda: (proc.stdout.read(), eof.set()), daemon=True).start()
    sc.kill_tree(proc)
    assert eof.wait(10), "the child still holds the pipe, so it survived its launcher"
    proc.wait(5)


def _with_status(answers, fn):
    real = sc.client_status
    seq = list(answers)
    sc.client_status = lambda d, timeout=2.0: seq.pop(0) if len(seq) > 1 else seq[0]
    try:
        return fn()
    finally:
        sc.client_status = real


def t_ensure_running_replaces_a_daemon_of_the_other_mode():
    calls = []
    other = "simulation" if sc.current_mode() == "live" else "live"
    st, note = _with_status([{"mode": other, "publishing": False}, None, None,
                             {"mode": sc.current_mode()}], lambda: sc.ensure_running(
        "/rt", argv=["x"], start=lambda *a, **k: calls.append("start"),
        stop=lambda d: calls.append("stop"), sleep=lambda s: None))
    assert calls == ["stop", "start"] and st["mode"] == sc.current_mode(), (calls, st, note)


def t_ensure_running_never_replaces_a_streaming_daemon():
    calls = []
    other = "simulation" if sc.current_mode() == "live" else "live"
    st, note = _with_status([{"mode": other, "publishing": True}], lambda: sc.ensure_running(
        "/rt", argv=["x"], start=lambda *a, **k: calls.append("start"),
        stop=lambda d: calls.append("stop"), sleep=lambda s: None))
    assert st is None and not calls and "still streaming" in note, (calls, note)


def t_backoff_caps_at_the_last_step():
    assert sc.backoff(0) == 1 and sc.backoff(99) == sc.BACKOFF_S[-1]


def t_feed_drops_a_full_queue_instead_of_blocking():
    p = sc.Pusher("youtube", "k")
    p._active = True
    chunk = b"\x47" * sc.TS_PACKET * 1000
    for _ in range(sc.QUEUE_MAX_BYTES // len(chunk) + 2):
        p.feed(chunk)
    assert p.dropped >= 1 and p._qbytes <= sc.QUEUE_MAX_BYTES, (p.dropped, p._qbytes)


def t_feed_outside_a_session_is_ignored():
    p = sc.Pusher("youtube", "k")
    p.feed(b"\x47" * sc.TS_PACKET)
    assert p._qbytes == 0


def t_set_targets_keeps_an_unchanged_pusher_and_replaces_a_changed_key():
    sim = sc.Simulcast(0)
    sim.set_targets({"youtube": "a", "twitch": "b", "other": "x"})
    yt = sim._pushers["youtube"]
    sim.set_targets({"youtube": "a", "twitch": "c"})
    assert sim._pushers["youtube"] is yt, "an unchanged key keeps its pusher"
    assert sim._pushers["twitch"].key == "c"
    assert set(sim._pushers) == {"youtube", "twitch"}, "unknown platforms are dropped"


def t_status_never_carries_a_key():
    sim = sc.Simulcast(0)
    sim.set_targets({"youtube": "SECRETYT", "twitch": "SECRETTW"})
    dumped = json.dumps(sim.status())
    assert "SECRET" not in dumped, dumped


def t_daemon_argv_frozen_reinvokes_the_binary():
    assert sc.daemon_argv("/r", frozen=True, executable="/bin/racecast")[:3] == [
        "/bin/racecast", "simulcast", "run"]
    argv = sc.daemon_argv("/r", frozen=False, executable="python3")
    assert argv[1].endswith("simulcast.py") and argv[2] == "serve", argv


def t_frozen_daemon_unpacks_outside_the_relays_pruned_bundle_dir():
    with tempfile.TemporaryDirectory() as d:
        env = sc.daemon_env(d, frozen=True, environ={})
        tmp = env.get("TMPDIR") or env.get("TEMP") or env.get("TMP")
        assert tmp and os.path.basename(tmp) == sc.BUNDLE_DIR != "bundle", env
        assert env["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert sc.daemon_env("/r", frozen=False) is None


def t_pusher_stderr_is_redacted_before_it_is_logged():
    records = []
    handler = logging.Handler()
    handler.emit = lambda r: records.append(r.getMessage())
    sc.LOG.addHandler(handler)
    try:
        p = sc.Pusher("twitch", "twSECRET9")

        class Proc:
            stderr = [b"[tls] connect to rtmps://h/app/twSECRET9 failed\n"]
        p._pump_stderr(Proc())
    finally:
        sc.LOG.removeHandler(handler)
    assert records and not any("twSECRET9" in m for m in records), records
    assert "twSECRET9" not in p.status()["error"], p.status()


def t_the_audio_setup_note_is_not_a_platform_error():
    p = sc.Pusher("twitch", "k")

    class Proc:
        stderr = [b"[flv @ 000001e503d6f040] AAC sequence header: 11 90.\n"]
    p._pump_stderr(Proc())
    assert p.status()["error"] == "", "ffmpeg's note on the audio setup showed up as an error"


def t_apply_dual_hands_both_keys_to_the_daemon_and_points_obs_at_it():
    calls = {}
    fetch = {"r-yt": ("KYT", ""), "r-tw": ("KTW", "")}
    ok, note = sc.apply_dual(
        {"youtube": "r-yt", "twitch": "r-tw"}, lambda ref: fetch[ref], "/rt",
        lambda url: (calls.setdefault("obs", url), (True, ""))[1],
        ensure=lambda d: ({"rtmp_url": "x"}, ""),
        push=lambda d, keys: (calls.setdefault("keys", dict(keys)), ({"rtmp_url": "rtmp://127.0.0.1:1/live"}, ""))[1])
    assert ok and "KYT" not in note, note
    assert calls == {"keys": {"youtube": "KYT", "twitch": "KTW"}, "obs": "rtmp://127.0.0.1:1/live"}, calls


def t_apply_dual_stops_at_a_failed_key_before_touching_obs():
    touched = []
    ok, note = sc.apply_dual(
        {"youtube": "a", "twitch": "b"},
        lambda ref: ("K", "") if ref == "a" else ("", "no key for that reference"), "/rt",
        lambda url: touched.append(url) or (True, ""),
        ensure=lambda d: touched.append("ensure") or ({}, ""), push=None)
    assert not ok and note.startswith("twitch:") and not touched, (note, touched)


def t_apply_dual_reports_a_daemon_that_does_not_start():
    ok, note = sc.apply_dual(
        {"youtube": "a", "twitch": "b"}, lambda ref: ("K", ""), "/rt", lambda url: (True, ""),
        ensure=lambda d: (None, "simulcast did not start"))
    assert not ok and "did not start" in note


def t_apply_dual_never_swaps_keys_under_a_live_stream():
    pushed = []
    ok, note = sc.apply_dual(
        {"youtube": "a", "twitch": "b"}, lambda ref: ("K", ""), "/rt", lambda url: (True, ""),
        ensure=lambda d: ({"publishing": True}, ""),
        push=lambda d, keys: pushed.append(keys) or ({}, ""))
    assert not ok and not pushed, "a live simulcast keeps its pushers and keys"
    assert "streaming" in note, note


def t_a_restart_while_the_old_session_drains_runs_one_ffmpeg():
    release = threading.Event()
    started = []

    class Proc:
        pid = 2 ** 31 - 1

        def __init__(self):
            self.stdin, self.stdout, self.stderr = self, [], []
            self.code = None

        def poll(self):
            return self.code

        def write(self, chunk):
            pass

        def flush(self):
            pass

        def close(self):
            release.wait(5)
            self.code = 0

        def wait(self, timeout=None):
            self.code = 0
            return 0

        def kill(self):
            self.code = -9

    def popen(argv, **kw):
        proc = Proc()
        started.append(proc)
        return proc

    p = sc.Pusher("twitch", "k", popen=popen, url_for=lambda pf, key: "rtmp://127.0.0.1:1/x")
    p.start()
    assert _wait(lambda: len(started) == 1, 3)
    first = p._thread
    p.stop(wait=False)
    p.start()                       # the old thread still drains in close()
    assert _wait(lambda: len(started) == 2, 3)
    release.set()
    first.join(3)
    assert not first.is_alive() and started[0].code is not None, \
        "the old session closes its ffmpeg instead of sharing the queue with the new one"
    time.sleep(1.5)
    assert len(started) == 2, f"the drained session must not start another ffmpeg, got {len(started)}"
    assert p._active and p.state != sc.IDLE, p.state
    p.stop()


def t_down_since_survives_the_retry_cycle_and_clears_when_live():
    p = sc.Pusher("twitch", "k")
    p._set(sc.CONNECTING)
    first = p.down_since
    assert first is not None
    p._set(sc.RETRYING)
    p._set(sc.CONNECTING)
    assert p.down_since == first, "a retry cycle keeps the first down time"
    p._set(sc.LIVE)
    assert p.down_since is None


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def t_control_channel_needs_the_token_and_takes_keys():
    with tempfile.TemporaryDirectory() as d:
        t = threading.Thread(target=sc.serve, args=(d, _free_port(), _free_port(), "ffmpeg-missing"),
                             daemon=True)
        t.start()
        for _ in range(50):
            if sc.client_status(d):
                break
            time.sleep(0.1)
        st, note = sc.client_set_targets(d, {"youtube": "K1"})
        assert st and "youtube" in st["targets"] and "K1" not in json.dumps(st), (st, note)
        info = sc.read_info(d)
        bad = dict(info, token="wrong")
        try:
            sc._request(bad, "GET", "/status")
        except Exception as exc:  # noqa: BLE001
            assert "403" in str(exc), exc
        else:
            raise AssertionError("a wrong token must be refused")
        assert sc.client_stop(d)
        t.join(10)
        assert not t.is_alive() and sc.read_info(d) is None, "stop removes the info file"


class _Sink:
    """A loopback RTMP receiver that writes what it gets to a file and listens again."""

    def __init__(self, port, path):
        self.port, self.path = port, path
        self.proc = None
        self.running = True
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _loop(self):
        n = 0
        while self.running:
            n += 1
            out = f"{self.path}.{n}.ts"
            self.proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-listen", "1",
                 "-i", f"rtmp://127.0.0.1:{self.port}/app/x", "-c", "copy", "-f", "mpegts", out],
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.proc.wait()
            time.sleep(0.3)

    def received(self):
        d = os.path.dirname(self.path)
        base = os.path.basename(self.path)
        return sum(os.path.getsize(os.path.join(d, f)) for f in os.listdir(d) if f.startswith(base))

    def kill(self):
        if self.proc:
            sc.kill_tree(self.proc)

    def close(self):
        self.running = False
        self.kill()


def _wait(pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.25)
    return False


def _flv_audio_setups(data):
    """The AAC setup bytes of each audio sequence header in an FLV file, in order."""
    pos, setups = 13, []
    while pos + 11 <= len(data):
        size = int.from_bytes(data[pos + 1:pos + 4], "big")
        body = data[pos + 11:pos + 11 + size]
        if data[pos] & 31 == 8 and body[1] == 0:
            setups.append(body[2:].hex())
        pos += 15 + size
    return setups


def t_every_audio_setup_a_platform_gets_names_the_sample_rate():
    if not shutil.which("ffmpeg"):
        if os.environ.get("SIMULCAST_REQUIRE_FFMPEG") == "1":
            raise AssertionError("ffmpeg is required here")
        print("  skip: no ffmpeg on PATH")
        return
    ts = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
                         "-f", "lavfi", "-i", "testsrc=size=160x120:rate=30",
                         "-f", "lavfi", "-i", "sine=440:r=48000", "-t", "3",
                         "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
                         "-c:a", "aac", "-ac", "2", "-f", "mpegts", "pipe:1"],
                        capture_output=True, timeout=60).stdout
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "out.flv")
        argv = sc.pusher_argv("ffmpeg", out)
        cut = argv.index("-rw_timeout")          # a network option, unknown to a file
        subprocess.run(argv[:cut] + argv[cut + 2:], input=ts, capture_output=True, timeout=60, check=True)
        with open(out, "rb") as fh:
            setups = _flv_audio_setups(fh.read())
    # 1190: AAC LC, 48 kHz, stereo. YouTube played 48 kHz sound as 44.1 kHz after an empty one.
    assert setups and all(x.startswith("1190") for x in setups), setups


def t_a_platform_that_never_answers_gets_a_new_connection():
    if not shutil.which("ffmpeg"):
        if os.environ.get("SIMULCAST_REQUIRE_FFMPEG") == "1":
            raise AssertionError("ffmpeg is required here")
        print("  skip: no ffmpeg on PATH")
        return
    ts = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error",
                         "-f", "lavfi", "-i", "testsrc=size=160x120:rate=30", "-t", "20",
                         "-c:v", "libx264", "-preset", "ultrafast", "-g", "30", "-f", "mpegts",
                         "pipe:1"], capture_output=True, timeout=60).stdout
    chunk = sc.TS_PACKET * 64
    silent = socket.socket()
    silent.bind(("127.0.0.1", 0))
    silent.listen(8)          # accepts the TCP connection, never answers RTMP
    port = silent.getsockname()[1]
    p = sc.Pusher("twitch", "k", url_for=lambda pf, key: f"rtmp://127.0.0.1:{port}/app/{key}")
    p.start()
    try:
        end = time.monotonic() + 30
        pos = 0
        while time.monotonic() < end and p.status()["restarts"] < 1:
            p.feed(ts[pos:pos + chunk])
            pos = (pos + chunk) % (len(ts) - len(ts) % sc.TS_PACKET)
            time.sleep(0.05)
        assert p.status()["restarts"] >= 1, ("a silent platform must not hold its pusher", p.status())
        assert p.status()["state"] != sc.LIVE, p.status()
    finally:
        p.stop()
        silent.close()


def t_one_failing_platform_never_stops_the_other():
    if not shutil.which("ffmpeg"):
        if os.environ.get("SIMULCAST_REQUIRE_FFMPEG") == "1":
            raise AssertionError("ffmpeg is required here")
        print("  skip: no ffmpeg on PATH")
        return
    records = []
    handler = logging.Handler()
    handler.emit = lambda r: records.append(r.getMessage())
    sc.LOG.addHandler(handler)
    sc.LOG.setLevel(logging.INFO)
    keys = {"youtube": "ytSECRET42", "twitch": "twSECRET42"}
    with tempfile.TemporaryDirectory() as d:
        ports = {"youtube": _free_port(), "twitch": _free_port()}
        sinks = {pf: _Sink(ports[pf], os.path.join(d, pf)) for pf in ports}
        rtmp = _free_port()
        sim = sc.Simulcast(rtmp, url_for=lambda pf, key: f"rtmp://127.0.0.1:{ports[pf]}/app/{key}")
        sim.set_targets(keys)
        threading.Thread(target=sim.serve_listener, daemon=True).start()
        time.sleep(1.0)
        pub = subprocess.Popen(
            ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-re",
             "-f", "lavfi", "-i", "testsrc=size=320x240:rate=30",
             "-re", "-f", "lavfi", "-t", "40", "-i", "sine=frequency=440:sample_rate=48000",
             "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
             "-c:a", "aac", "-b:a", "128k", "-f", "flv",
             f"rtmp://127.0.0.1:{rtmp}/live/obs"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            live = lambda pf: sim.status()["targets"][pf]["state"] == sc.LIVE  # noqa: E731
            assert _wait(lambda: live("youtube") and live("twitch"), 20), sim.status()
            sinks["twitch"].kill()
            assert _wait(lambda: sim.status()["targets"]["twitch"]["restarts"] >= 1, 15), sim.status()
            before = sinks["youtube"].received()
            # The sink writes in 256 KiB blocks, about one per 7 s at this bitrate.
            assert _wait(lambda: sinks["youtube"].received() > before, 15), \
                "YouTube must keep receiving while Twitch fails"
            assert sim.status()["targets"]["youtube"]["restarts"] == 0, sim.status()
            first = sinks["youtube"].path + ".1.ts"
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name", "-of", "csv=p=0",
                 first], capture_output=True, text=True, errors="replace", timeout=20)
            codecs = set(probe.stdout.split())
            assert {"h264", "aac"} <= codecs, f"video and audio must both reach the platform: {codecs}"
            assert _wait(lambda: live("twitch"), 30), ("Twitch must reconnect", sim.status())
        finally:
            sc.kill_tree(pub)
            pub.wait()
            sim.shutdown()
            for s in sinks.values():
                s.close()
            sc.LOG.removeHandler(handler)
    leaked = [m for m in records if "SECRET42" in m]
    assert not leaked, leaked


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
