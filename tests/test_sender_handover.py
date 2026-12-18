#!/usr/bin/env python3
"""Two senders on one device (#1545, #1605): every start stops the sender that runs on this
device and starts itself, and --stop ends the running one.
Run: python3 tests/test_sender_handover.py"""
import os, socket, sys, threading, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_sender_settings as ts  # noqa: E402

snd, base = ts.snd, ts.base
_CODE = ts._CODE


def _ingest(relay):
    return relay.base + "/console/drive/ingest"


def _ready(run):
    """The running sender serves its settings and has written its run file."""
    token = run.token()
    run.until(lambda: snd.read_run_secret(run.port), "the run file")
    return token


def _second(argv, port):
    """A second main() on this device, against the running sender's dashboard `port`."""
    return snd.main(argv + ["--dashboard-port", str(port), "--no-browser", "--duration", "2"])


def _stack(thread):
    frame = sys._current_frames().get(thread.ident)
    return "".join(traceback.format_stack(frame)) if frame is not None else "(ended)"


def _replaced(run, argv, wait_for):
    """A second start with `argv` on the running sender's ports, while `run` sends; it must stop
    `run` and serve itself until `wait_for(status)` holds. Returns the second start's exit code."""
    done = {}
    second = threading.Thread(target=lambda: done.update(code=snd.main(
        argv + ["--dashboard-port", str(run.port), "--no-browser", "--duration", "3"])), daemon=True)
    began = time.monotonic()
    second.start()
    run._thread.join(10)
    assert not run._thread.is_alive(), (
        f"the running sender stopped for the new start: after {time.monotonic() - began:.1f} s the second "
        f"start {'ended with ' + repr(done.get('code')) if not second.is_alive() else 'still runs'}\n"
        f"old sender:\n{_stack(run._thread)}\nsecond start:\n{_stack(second)}\n"
        f"old sender said:\n{run.out.getvalue()[-3000:]}")
    run.until(lambda: wait_for(ts._get(run.port, "/status")[1] or {}), "the new sender serving on the same ports")
    second.join(15)
    return done.get("code")


def t_a_second_start_stops_the_running_sender_and_starts():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    _ready(run)
    code = _replaced(run, ["--listen", str(listen), "--speed-unit", "mph"],
                     lambda st: st.get("speed_unit") == "mph")
    out = run.finish()[1]
    assert code == 0, f"the new start runs without --replace: {code} {out}"


@ts._slow_poll
def t_the_invite_command_stops_a_practice_sender_and_sends_itself():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    try:
        _ready(run)
        code = _replaced(run, ["--url", _ingest(relay), "--code", _CODE, "--listen", str(listen)],
                         lambda st: st.get("mode") == "event")
        assert code == 0, f"the invite command runs itself, no handover: {code}"
        assert "now sends to the event" not in run.out.getvalue(), "nothing is handed to the old sender"
    finally:
        run.finish()
        relay.close()


@ts._slow_poll
def t_a_second_start_stops_a_sender_in_an_event_too():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(ts._event_argv(relay, listen), seconds=30.0, packets_to=listen)
    try:
        _ready(run)
        code = _replaced(run, ["--listen", str(listen)], lambda st: st.get("mode") == "practice")
        assert code == 0, f"a start replaces a sender in an event as well: {code}"
    finally:
        run.finish()
        relay.close()


def t_a_check_or_a_start_without_a_dashboard_leaves_a_running_sender_alone():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    try:
        _ready(run)
        import io
        old, sys.stdout = sys.stdout, io.StringIO()
        try:
            for argv in (["--url", "http://127.0.0.1:9/console/drive/ingest", "--code", _CODE, "--check"],
                         ["--no-dashboard", "--tui"]):
                snd.main(argv + ["--listen", str(base._free_udp_port()), "--bind", "127.0.0.1",
                                 "--dashboard-port", str(run.port), "--duration", "1"])
        finally:
            sys.stdout = old
        assert run._thread.is_alive(), "neither serves the dashboard port, so neither stops its sender"
    finally:
        snd.main(["--stop", "--dashboard-port", str(run.port)])
        run.finish()


def t_a_run_whose_main_loop_is_gone_still_frees_its_ports_for_a_new_start():
    listen, released = base._free_udp_port(), threading.Event()
    real_run = snd.Sender.run
    snd.Sender.run = lambda self, stop, duration=None, status=True: released.wait(60)
    try:
        run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
        _ready(run)
        snd.Sender.run = real_run
        done = {}
        second = threading.Thread(target=lambda: done.update(code=snd.main(
            ["--listen", str(listen), "--dashboard-port", str(run.port), "--no-browser", "--duration", "3",
             "--speed-unit", "mph"])), daemon=True)
        second.start()
        run.until(lambda: (ts._get(run.port, "/status")[1] or {}).get("speed_unit") == "mph",
                  "the new sender serving on the ports of a run that ignores its stop", timeout=15)
        second.join(15)
        assert done.get("code") == 0, f"the new start runs: {done} {run.out.getvalue()}"
    finally:
        snd.Sender.run = real_run
        released.set()
    run.finish()


def t_stop_ends_a_running_sender():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    _ready(run)
    started = time.monotonic()
    code = snd.main(["--stop", "--dashboard-port", str(run.port)])
    assert code == 0, f"--stop ends with success: {code}"
    run._thread.join(10)
    assert not run._thread.is_alive() and time.monotonic() - started < 10, "the running sender stopped"
    code, out = run.finish()
    assert code == 0 and "stopped" in out, out
    assert snd.main(["--stop", "--dashboard-port", str(run.port)]) == 1, "--stop with nothing running fails"


def t_replace_ends_the_running_sender_and_starts_this_one():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    _ready(run)
    done = {}
    second = threading.Thread(target=lambda: done.update(code=snd.main(
        ["--replace", "--listen", str(listen), "--dashboard-port", str(run.port), "--no-browser",
         "--duration", "3", "--speed-unit", "mph"])), daemon=True)
    second.start()
    run._thread.join(10)
    assert not run._thread.is_alive(), "the running sender stopped for the new one"
    run.until(lambda: (ts._get(run.port, "/status")[1] or {}).get("speed_unit") == "mph",
              "the new sender serving on the same ports")
    second.join(15)
    out = run.finish()[1]
    assert done.get("code") == 0, f"the new sender ran: {done} {out}"


def t_a_busy_port_of_another_app_says_so():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    listen = blocker.getsockname()[1]
    port = ts._free_tcp()
    import io
    old, sys.stdout = sys.stdout, io.StringIO()
    try:
        code = _second(["--listen", str(listen), "--bind", "127.0.0.1"], port)
        out = sys.stdout.getvalue()
    finally:
        sys.stdout = old
        blocker.close()
    assert code == 2 and "another app on this device uses UDP port %d" % listen in out, out
    assert "racecast sender" not in out, "no sender answers on the dashboard port"


def t_the_stop_route_takes_only_this_device_with_the_run_token():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=3.0, packets_to=listen)
    try:
        token = run.token()
        assert ts._request("POST", run.port, "/quit", headers={"X-Sender-Token": "x" + token})[0] == 403
        assert ts._request("POST", run.port, "/quit", host="evil.example:%d" % run.port,
                           headers={"X-Sender-Token": token})[0] == 403, "a rebound DNS name is refused"
        assert run._thread.is_alive(), "a refused stop leaves the sender running"
    finally:
        run.finish()


def t_a_port_squatter_that_answers_like_a_sender_gets_no_code():
    import http.server
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def _answer(self, doc):
            data = __import__("json").dumps(doc).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            seen.append(("GET", self.path))
            self._answer({"token": "t", "event": {"joined": False}, "mode": "practice", "proof": "0" * 64})

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            seen.append(("POST", self.path, self.rfile.read(n).decode()))
            self._answer({"ok": True})

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    ts._settings_file()
    snd.write_run_file(port, "an older run's secret")      # a stale file of an earlier run on that port
    listen = base._free_udp_port()
    import io
    old, sys.stdout = sys.stdout, io.StringIO()
    try:
        code = _second(["--url", "http://127.0.0.1:9/console/drive/ingest", "--code", _CODE,
                        "--listen", str(listen), "--bind", "127.0.0.1"], port)
        assert snd.main(["--stop", "--dashboard-port", str(port)]) == 1, "--stop finds no sender there"
    finally:
        sys.stdout = old
        srv.shutdown()
        srv.server_close()
    assert not any(r[0] == "POST" for r in seen), f"nothing is posted to an unproven listener: {seen}"
    assert not any(_CODE in str(r) for r in seen), "the code never reaches it"
    assert code in (0, 2), code


def t_a_run_file_others_may_read_or_a_non_ascii_proof_proves_nothing():
    ts._settings_file()
    port = ts._free_tcp()
    assert snd.write_run_file(port, "s3cret") and snd.read_run_secret(port) == "s3cret"
    if hasattr(os, "getuid"):
        assert os.stat(snd.run_file(port)).st_mode & 0o777 == 0o600, "the run file is owner-only"

        me = os.getuid()

        def st(mode, uid=me):
            return os.stat_result((0o100000 | mode, 0, 0, 1, uid, 0, 0, 0, 0, 0))
        assert snd.owner_only(st(0o600)), "an owner-only file is trusted"
        assert not snd.owner_only(st(0o640)) and not snd.owner_only(st(0o604)), \
            "a run file its group or others may read is not trusted"
        assert not snd.owner_only(st(0o600, me + 1)), "nor one another user owns"
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            data = '{"token": "t", "event": null, "mode": "practice", "proof": "\u00e9"}'.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        snd.write_run_file(srv.server_address[1], "s3cret")
        assert snd.running_sender(srv.server_address[1]) is None, "a non-ASCII proof is no proof, and no crash"
    finally:
        srv.shutdown()
        srv.server_close()


def t_replace_waits_for_the_ports_of_the_stopped_sender():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    listen = blocker.getsockname()[1]
    threading.Timer(1.0, blocker.close).start()       # the stopped sender frees its port a moment later
    import io
    old, sys.stdout = sys.stdout, io.StringIO()
    try:
        ts._settings_file()
        code = snd.main(["--replace", "--listen", str(listen), "--bind", "127.0.0.1", "--no-dashboard",
                         "--tui", "--duration", "1"])
        out = sys.stdout.getvalue()
    finally:
        sys.stdout = old
    assert code == 0, f"--replace starts once the port is free: {code} {out}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
