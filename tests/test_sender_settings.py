#!/usr/bin/env python3
"""The sender's status, log and settings for its dashboard, and its plain terminal lines (#1409).
Run: python3 tests/test_sender_settings.py"""
import http.client, http.server, io, itertools, json, os, socket, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_telemetry_sender as base  # noqa: E402

snd = base.snd
_SETTINGS = tempfile.mkdtemp()
_settings_path = base._real_settings_path


_RUNS = itertools.count()


def _settings_file(name=None):
    """A settings file of its own for the next run, so no test sees another's saved settings."""
    path = os.path.join(_SETTINGS, name or "run-%d.json" % next(_RUNS))
    snd.settings_path = lambda: path
    return path


def _free_tcp():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _FakeRelay:
    """The relay's driver ingest and status, with the answers the test sets."""

    def __init__(self, state="pending", ingest=423, status=200):
        self.state, self.ingest, self.status, self.seen = state, ingest, status, []
        relay = self

        class H(http.server.BaseHTTPRequestHandler):
            def _answer(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                relay.seen.append(("GET", self.path, dict(self.headers)))
                if relay.status != 200:
                    self._answer(relay.status, {"error": "broken"})
                    return
                self._answer(200, {"state": relay.state, "entry": "Team A #1", "segment": None,
                                   "name": "Max", "quiet_s": None})

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                relay.seen.append(("POST", self.path, dict(self.headers)))
                if relay.ingest == 423:
                    self._answer(423, {"ok": False, "pending": True, "error": "waiting for approval by Race Control"})
                elif relay.ingest == 410:
                    self._answer(410, {"error": "Race Control rejected this registration: "
                                                "register again on the invite page"})
                else:
                    self._answer(200, {"ok": True})

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _request(method, port, path, host=None, headers=None, body=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host or "127.0.0.1:%d" % port)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        data = json.dumps(body).encode() if body is not None else None
        if data is not None:
            conn.putheader("Content-Type", "application/json")
            conn.putheader("Content-Length", str(len(data)))
        conn.endheaders(data)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", "replace")
        return resp.status, (json.loads(text) if resp.getheader("Content-Type", "").startswith("application/json")
                             else text)
    finally:
        conn.close()


def _get(port, path, **kw):
    return _request("GET", port, path, **kw)


class _Run:
    """main() on a thread for `seconds`, with packets on loopback to `packets_to`."""

    def __init__(self, argv, seconds=3.0, packets_to=None, stdout=None, settings=None):
        self.settings = _settings_file() if settings is None else settings
        snd.settings_path = lambda: self.settings
        self.port = _free_tcp()
        self.argv = argv + ["--dashboard-port", str(self.port), "--duration", str(seconds)]
        self.out = stdout or io.StringIO()
        self.code, self._stop = None, threading.Event()
        if packets_to is not None:
            threading.Thread(target=self._feed, args=(packets_to,), daemon=True).start()
        self._old = sys.stdout
        sys.stdout = self.out
        self._thread = threading.Thread(target=self._main, daemon=True)
        self._thread.start()

    def _feed(self, port):
        tx, wire = base._udp(), base._wire_packet()
        while not self._stop.is_set():
            try:
                tx.sendto(wire, ("127.0.0.1", port))
            except OSError:
                pass  # the sender has not bound its port yet
            time.sleep(1 / 60)
        tx.close()

    def _main(self):
        self.code = snd.main(self.argv)

    def until(self, check, what, timeout=5.0):
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            try:
                last = check()
            except OSError:
                last = None
            if last:
                return last
            time.sleep(0.05)
        raise AssertionError(f"{what} within {timeout} s; output so far: {self.out.getvalue()}")

    def status(self):
        st, body = _get(self.port, "/status")
        return body if st == 200 else None

    def token(self):
        return self.until(lambda: _get(self.port, "/settings")[1], "the settings answer")["token"]

    def finish(self):
        self._thread.join(15)
        self._stop.set()
        sys.stdout = self._old
        assert not self._thread.is_alive(), "the run ends after --duration"
        return self.code, self.out.getvalue()


def _slow_poll(fn):
    """Run fn with the relay status polled, a pending code retried and the status line printed fast."""
    def wrapped():
        old = snd.RC_POLL_S, snd.STATUS_EVERY_S, snd.PENDING_WAIT_S
        snd.RC_POLL_S, snd.STATUS_EVERY_S, snd.PENDING_WAIT_S = 0.2, 0.3, 0.2
        try:
            fn()
        finally:
            snd.RC_POLL_S, snd.STATUS_EVERY_S, snd.PENDING_WAIT_S = old
    wrapped.__name__ = fn.__name__
    return wrapped


def _event_argv(relay, listen):
    return ["--url", relay.base + "/console/drive/ingest", "--code", "D1:a.b", "--listen", str(listen)]


# --- /status -------------------------------------------------------------------------------

@_slow_poll
def t_status_in_event_mode_tells_race_control_playstation_and_upload():
    relay, listen = _FakeRelay(state="pending", ingest=423), base._free_udp_port()
    run = _Run(_event_argv(relay, listen), seconds=4.0, packets_to=listen)
    try:
        body = run.until(lambda: (lambda b: b if b and b["race_control"]["state"] == "pending"
                                  and b["playstation"]["state"] == "receiving"
                                  and b["playstation"]["rate_hz"] > 0 else None)(run.status()),
                         "a pending registration and the PlayStation link")
        assert set(body) == {"mode", "race_control", "playstation", "upload", "forward", "lan", "speed_unit",
                             "temp_unit", "version"}, body
        assert body["mode"] == "event" and body["version"] == snd.VERSION, body
        rc = body["race_control"]
        assert rc["entry"] == "Team A #1" and isinstance(rc["since_s"], int), rc
        ps = body["playstation"]
        assert set(ps) == {"state", "rate_hz", "address_known"} and ps["address_known"] is False, \
            f"--listen reads another app, so no PlayStation address: {ps}"
        up = body["upload"]
        assert set(up) == {"last_ok_s", "failing_s", "queued"} and up["last_ok_s"] is None, \
            f"a waiting registration has no upload yet: {up}"
        assert body["forward"] == [] and body["lan"] == {"on": False, "url": None}, body
        polls = [{k.lower(): v for k, v in h.items()} for m, p, h in relay.seen if m == "GET"]
        assert polls and all(p == "/console/drive/status" for m, p, _h in relay.seen if m == "GET"), relay.seen
        assert polls[0]["x-driver-code"] == "D1:a.b" and polls[0]["user-agent"].startswith("racecast-sender/"), polls[0]
        relay.state, relay.ingest = "receiving", 200
        body = run.until(lambda: (lambda b: b if b and b["race_control"]["state"] == "receiving"
                                  and b["upload"]["last_ok_s"] is not None else None)(run.status()),
                         "the approval and a delivered upload")
        assert body["upload"]["failing_s"] is None and body["race_control"]["since_s"] <= 1, body
        relay.status = 500
        run.until(lambda: (lambda b: b and b["race_control"]["state"] == "unknown")(run.status()),
                  "a failed status answer turns into unknown, never the last state")
    finally:
        run.finish()
        relay.close()


@_slow_poll
def t_a_code_the_broadcast_ended_keeps_the_dashboard_to_say_why():
    relay, listen = _FakeRelay(state="rejected", ingest=410), base._free_udp_port()
    run = _Run(_event_argv(relay, listen), seconds=4.0, packets_to=listen)
    try:
        run.until(lambda: "Stopped by the broadcast" in run.out.getvalue(), "the 410")
        body = run.until(lambda: (lambda b: b if b and b["race_control"]["state"] == "rejected" else None)(
            run.status()), "the dashboard after the 410")
        assert body["race_control"]["entry"] == "Team A #1", body
        assert run._thread.is_alive(), "the sender waits for Ctrl+C, so the page can say what happened"
    finally:
        code, out = run.finish()
        relay.close()
    assert code == 0 and "Register again on the invite page" in out and "Ctrl+C" in out, \
        "the terminal says what to do and how to close: %s" % out


def t_status_in_practice_mode_uploads_nothing():
    listen = base._free_udp_port()
    run = _Run(["--listen", str(listen), "--units", "imperial"], seconds=1.5, packets_to=listen)
    try:
        body = run.until(run.status, "the status answer")
        assert body["mode"] == "practice" and body["race_control"]["state"] == "unknown", body
        assert (body["speed_unit"], body["temp_unit"]) == ("mph", "f"), \
            "--units imperial sets both, and a phone reads them from the status: %r" % body
        assert body["upload"] == {"last_ok_s": None, "failing_s": None, "queued": 0}, body
    finally:
        run.finish()


def t_the_status_url_sits_next_to_the_ingest():
    assert snd.status_url("https://h.example/console/drive/ingest") == "https://h.example/console/drive/status"
    assert snd.status_url("https://h.example/console/probe/ingest") is None, "a probe has no registration"
    assert snd.status_url("https://h.example/other") is None


def t_a_403_reads_dropped_only_after_the_broadcast_refused_the_upload_too():
    class Up:
        last_ok, _failing_since, _waiting, refused = None, None, False, False
    up, clock = Up(), [100.0]
    poll = snd.RaceControlPoll("http://x/console/drive/status", "D1:a.b", up, clock=lambda: clock[0])
    poll.record(403, None)
    assert poll.view()["state"] == "unknown", "no upload answered yet: a 403 may be an older relay asking for the link"
    up._failing_since = 90.0
    poll.record(403, None)
    assert poll.view()["state"] == "unknown", "a failing upload that no refusal ended is no drop"
    up.refused = True
    poll.record(403, None)
    assert poll.view()["state"] == "dropped", "the broadcast refused the code itself, as on the invite page"


def t_the_uploader_knows_when_the_broadcast_refused_its_code():
    import io as _io
    import urllib.error
    answers = [403, 200, 410]

    def opener(req, timeout):
        code = answers.pop(0)
        if code == 200:
            return base._Reply(b"{}")
        raise urllib.error.HTTPError(req.full_url, code, "No", {}, _io.BytesIO(b'{"error": "register again"}'))
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:abc.def", opener=opener, say=lambda line: None)
    up.put(b"p")
    up.post_once()
    assert up.refused, "a 403 from the ingest is a refusal"
    up.put(b"p")
    up.post_once()
    assert not up.refused, "an accepted post ends it"
    up.put(b"p")
    up.post_once()
    assert up.refused, "a 410 is one too"
    assert getattr(snd.NullUploader(), "refused", False) is False


# --- /log ----------------------------------------------------------------------------------

def t_the_log_keeps_the_last_200_messages_with_their_time():
    out = snd.Output(verbose=False, stream=io.StringIO())
    for i in range(250):
        out.say("line %d" % i)
    lines = out.lines()
    assert len(lines) == 200 and lines[0]["text"] == "line 50" and lines[-1]["text"] == "line 249", lines[:2]
    assert abs(lines[-1]["t"] - time.time()) < 5, "t is the epoch time of the message"


def t_the_log_route_has_the_detail_lines_the_terminal_leaves_out():
    relay, listen = _FakeRelay(ingest=200), base._free_udp_port()
    run = _Run(_event_argv(relay, listen), seconds=1.5, packets_to=listen)
    try:
        st, body = run.until(lambda: (lambda r: r if r[0] == 200 and any(
            "sending to " + relay.base in line["text"] for line in r[1]["lines"]) else None)(
            _get(run.port, "/log")), "the detail line in the log")
        assert set(body) == {"lines"} and all(set(line) == {"t", "text"} for line in body["lines"]), body
    finally:
        _code, out = run.finish()
        relay.close()
    assert relay.base not in out, f"the terminal names no relay URL in plain mode: {out}"


# --- plain and verbose terminal ------------------------------------------------------------

@_slow_poll
def t_plain_mode_prints_the_dashboard_address_and_no_details():
    relay, listen = _FakeRelay(ingest=423), base._free_udp_port()
    run = _Run(_event_argv(relay, listen), seconds=2.5, packets_to=listen)
    try:
        run.until(lambda: "Waiting for Race Control" in run.out.getvalue(), "the waiting line")
        relay.ingest = 200
        run.until(lambda: "Approved by Race Control" in run.out.getvalue(), "the approval line")
    finally:
        code, out = run.finish()
        relay.close()
    urls = [w for w in out.split() if "://" in w]
    assert code == 0 and urls == ["http://127.0.0.1:%d/" % run.port], f"only the dashboard address: {out}"
    for detail in ("received ", "posted", "batches", "/s"):
        assert detail not in out, f"no packet counts in plain mode ({detail!r}): {out}"
    for line in ("Telemetry arrives", "Sending your telemetry", "stopped"):
        assert line in out, f"{line!r} is a plain line: {out}"


@_slow_poll
def t_verbose_prints_the_details_too():
    relay, listen = _FakeRelay(ingest=200), base._free_udp_port()
    run = _Run(_event_argv(relay, listen) + ["--verbose"], seconds=1.5, packets_to=listen)
    code, out = run.finish()
    relay.close()
    assert code == 0 and "sending to " + relay.base in out and "received " in out and "posted" in out, out
    assert "Sending your telemetry" in out, f"--verbose keeps the plain lines as well: {out}"


def t_an_upload_problem_and_its_recovery_read_in_plain_words():
    told, said, calls = [], [], []

    def opener(req, timeout):
        calls.append(1)
        if len(calls) == 2:
            raise OSError("[Errno 111] Connection refused")
        return base._Reply(b'{"ok": true}')
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:a.b", opener=opener, say=said.append,
                      tell=told.append)
    for _ in range(3):
        up.put(b"p")
        up.post_once()
    assert told == ["Sending your telemetry to the broadcast",
                    "Upload problem: cannot reach the broadcast. Check this device's internet connection",
                    "Upload works again"], told
    assert not [t for t in told if "Errno" in t], "no exception text in a plain line"
    assert any("Errno 111" in s for s in said), f"the detail keeps the error for the log: {said}"


# --- settings: who may change them ----------------------------------------------------------

def t_a_cross_site_post_without_the_run_token_changes_nothing():
    run = _Run(["--listen", str(base._free_udp_port())], seconds=3.0)
    try:
        token = run.token()
        host = "127.0.0.1:%d" % run.port
        on = {"lan": True}
        assert _request("POST", run.port, "/settings", body=on)[0] == 403, "no token, no change"
        assert _request("POST", run.port, "/settings", body=on, headers={"X-Sender-Token": "x" + token})[0] == 403
        assert _request("POST", run.port, "/settings", body=on, headers={
            "X-Sender-Token": token, "Origin": "http://evil.example"})[0] == 403, "a foreign Origin is refused"
        assert _request("POST", run.port, "/settings", host="evil.example:%d" % run.port, body=on,
                        headers={"X-Sender-Token": token})[0] == 403, "a rebound DNS name is refused"
        assert _get(run.port, "/settings", host="evil.example:%d" % run.port)[0] == 403, \
            "a rebound DNS name never reads the token"
        assert run.status()["lan"]["on"] is False, "nothing above switched the network dashboard on"
        st, body = _request("POST", run.port, "/settings", body={"speed_unit": "mph"},
                            headers={"X-Sender-Token": token, "Origin": "http://" + host})
        assert st == 200 and body["speed_unit"] == "mph" and body["token"] == token, (st, body)
    finally:
        run.finish()


def t_a_phone_with_the_view_token_cannot_change_settings():
    run = _Run(["--listen", str(base._free_udp_port()), "--dashboard-lan", "--bind", "127.0.0.1"], seconds=3.0)
    try:
        token = run.token()
        lan = run.until(lambda: (run.status() or {}).get("lan", {}).get("url"), "the network URL")
        view = lan.rsplit("?t=", 1)[1]
        phone = "192.0.2.7:%d" % run.port
        assert _get(run.port, "/status?t=" + view, host=phone)[0] == 200, "the phone sees the status"
        assert _get(run.port, "/log?t=" + view, host=phone)[0] == 200, "the phone sees the log"
        assert _get(run.port, "/settings?t=" + view, host=phone)[0] == 403, "the phone never gets the run token"
        assert _request("POST", run.port, "/settings?t=" + view, host=phone, body={"lan": False},
                        headers={"X-Sender-Token": token})[0] == 403, "the phone cannot change settings"
    finally:
        run.finish()
    server = snd.DashboardServer(snd.DashboardFeed(base._Queue(0)), port=0, token="v")
    try:
        handler = snd._DashboardHandler.__new__(snd._DashboardHandler)
        handler.server, handler.headers = server, {"Host": "127.0.0.1:%d" % server.server_address[1]}
        handler.client_address = ("192.0.2.7", 50000)
        assert handler._local() is False, "a LAN peer naming loopback in Host is not this device"
    finally:
        server.close()


def _post_handler(length, sent):
    """A dashboard handler that took a POST /settings of `length` bytes from this device, `sent` of them sent."""
    class App:
        run_token = "tok"
    server = type("Server", (), {"app": App(), "server_address": ("127.0.0.1", 33780)})()
    h = snd._DashboardHandler.__new__(snd._DashboardHandler)
    h.server, h.client_address, h.path, h.command = server, ("127.0.0.1", 50000), "/settings", "POST"
    h.request_version, h.requestline, h.close_connection = "HTTP/1.1", "POST /settings HTTP/1.1", False
    h.headers = http.client.HTTPMessage()
    for k, v in (("Host", "127.0.0.1:33780"), ("X-Sender-Token", "tok"), ("Content-Length", str(length))):
        h.headers[k] = v
    h.rfile, h.wfile = io.BytesIO(b"x" * sent), io.BytesIO()
    h.do_POST()
    return h


def t_an_oversized_settings_body_is_read_away_so_the_page_gets_its_400():
    h = _post_handler(6000, 6000)
    assert h.wfile.getvalue().startswith(b"HTTP/1.0 400") and b"up to 4096 bytes" in h.wfile.getvalue()
    assert h.rfile.tell() == 6000, "the body is read away, so closing never resets the connection over the answer"
    h = _post_handler(10 ** 9, 200000)
    assert h.wfile.getvalue().startswith(b"HTTP/1.0 400") and h.close_connection, \
        "a body too large to read away gets its 400 and the connection closes"
    assert h.rfile.tell() <= snd.SETTINGS_DRAIN, "a huge body is read only up to the bound"


def t_a_bad_settings_body_is_refused_in_plain_words():
    run = _Run(["--listen", str(base._free_udp_port())], seconds=3.0)
    try:
        token = run.token()
        for body in ({"speed_unit": "furlongs"}, {"temp_unit": "k"}, {"lan": "yes"}, {"forward": ["no-port"]}, {"forward": "x:1"}):
            st, text = _request("POST", run.port, "/settings", body=body, headers={"X-Sender-Token": token})
            assert st == 400 and isinstance(text, str) and text, (body, st, text)
        st, text = _request("POST", run.port, "/settings", body={"forward": ["127.0.0.1:20777"]},
                            headers={"X-Sender-Token": token})
        assert st == 400 and "--listen" in text, f"--listen reads another app, so it forwards nothing: {text}"
    finally:
        run.finish()
    assert not os.path.exists(run.settings), "a refused change saves nothing"


# --- settings: apply, save, precedence ------------------------------------------------------

def t_devices_on_the_network_never_take_the_drivers_own_browser_slots():
    server = snd.DashboardServer(snd.DashboardFeed(base._Queue(0)), port=0)
    try:
        taken = 0
        for n in range(10, 30):
            for _ in range(snd.DASH_PER_CLIENT):
                taken += server._admit(("192.0.2.%d" % n, 40000))
        assert taken == snd.DASH_CONNECTIONS - snd.DASH_LOCAL_SLOTS, \
            "devices on the network share what the driver's browser leaves them: %d" % taken
        assert all(server._admit(("127.0.0.1", 40000)) for _ in range(snd.DASH_LOCAL_SLOTS)), \
            "the driver's own browser still gets its slots"
        server._leave(("192.0.2.10", 40000))
        assert server._admit(("192.0.2.99", 40000)), "a slot a device gives back serves the next one"
    finally:
        server.server_close()


def t_the_network_dashboard_opens_and_closes_its_socket_at_runtime():
    dash = snd.Dashboard(snd.DashboardFeed(base._Queue(0)), port=0)
    try:
        dash.serve(lan=False)
        first = dash.server
        assert first.server_address[0] == "127.0.0.1" and dash.lan_url() is None
        port = first.server_address[1]
        assert dash.switch_lan(True) is True, "the network dashboard takes the port the page had"
        assert dash.server.server_address == ("0.0.0.0", port) and first.socket.fileno() == -1, \
            "LAN on: one listener on every interface, the loopback one closed"
        assert dash.lan_url().endswith(":%d/?t=%s" % (port, dash.server.token)), dash.lan_url()
        lan = dash.server
        assert dash.switch_lan(False) is True, "the page takes its port back on this device"
        assert dash.server.server_address == ("127.0.0.1", port) and lan.socket.fileno() == -1, \
            "LAN off closes the network socket"
        assert _get(port, "/data")[0] == 200, "the driver's own page answers again on the same port"
    finally:
        dash.close()


def t_settings_survive_a_restart_and_the_command_line_wins():
    path = _settings_file("restart.json")
    app = base._udp()
    target = "127.0.0.1:%d" % app.getsockname()[1]
    try:
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port())],
                   seconds=3.0, settings=path)
        try:
            token = run.token()
            st, body = _request("POST", run.port, "/settings", body={"speed_unit": "mph", "forward": [target]},
                                headers={"X-Sender-Token": token})
            assert st == 200 and (body["speed_unit"], body["temp_unit"]) == ("mph", "c"), \
                f"mph with degrees C, as in the UK: {body}"
            assert st == 200 and body["forward"] == [target], (st, body)
            assert run.status()["forward"] == [{"target": target, "ok": True}], run.status()
        finally:
            run.finish()
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"speed_unit": "mph", "forward": [target]}, "the file holds what the page changed"
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port())],
                   seconds=2.0, settings=path)
        try:
            body = run.until(lambda: _get(run.port, "/settings")[1], "the settings")
            assert (body["speed_unit"], body["temp_unit"]) == ("mph", "c") and body["forward"] == [target], \
                f"saved settings come back, mph with degrees C: {body}"
            assert (run.status()["speed_unit"], run.status()["temp_unit"]) == ("mph", "c"), run.status()
        finally:
            run.finish()
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port()),
                    "--units", "metric", "--forward", "127.0.0.1:9"], seconds=2.0, settings=path)
        try:
            body = run.until(lambda: _get(run.port, "/settings")[1], "the settings")
            assert (body["speed_unit"], body["temp_unit"]) == ("kmh", "c") and body["forward"] == ["127.0.0.1:9"], \
                f"switches on the command line win for this run: {body}"
        finally:
            run.finish()
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port()),
                    "--units", "metric", "--temp-unit", "f"], seconds=2.0, settings=path)
        try:
            body = run.until(lambda: _get(run.port, "/settings")[1], "the settings")
            assert (body["speed_unit"], body["temp_unit"]) == ("kmh", "f"), \
                f"--temp-unit wins over --units for its own unit: {body}"
        finally:
            run.finish()
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh)["speed_unit"] == "mph", "a switch never overwrites the saved settings"
    finally:
        app.close()


def t_a_change_on_the_page_saves_only_that_change_over_the_saved_file():
    path = _settings_file("partial.json")
    app = base._udp()
    target = "127.0.0.1:%d" % app.getsockname()[1]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"speed_unit": "kmh", "forward": [target]}, fh)
    try:
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port()),
                    "--units", "imperial", "--forward", "127.0.0.1:9"], seconds=2.0, settings=path)
        try:
            st, body = _request("POST", run.port, "/settings", body={"temp_unit": "c"},
                                headers={"X-Sender-Token": run.token()})
            assert st == 200 and (body["speed_unit"], body["temp_unit"]) == ("mph", "c"), (st, body)
        finally:
            run.finish()
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"speed_unit": "kmh", "forward": [target], "temp_unit": "c"}, \
                "the file keeps what it held and takes only the page's change, never the run's switches"
    finally:
        app.close()


def t_the_apps_to_send_to_are_saved_as_the_sender_applies_them():
    path = _settings_file("dedupe.json")
    app = base._udp()
    target = "127.0.0.1:%d" % app.getsockname()[1]
    try:
        run = _Run(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port", str(base._free_udp_port())],
                   seconds=2.0, settings=path)
        try:
            st, body = _request("POST", run.port, "/settings", body={"forward": [target, target]},
                                headers={"X-Sender-Token": run.token()})
            assert st == 200 and body["forward"] == [target], f"one app once, as the sender sends to it: {body}"
        finally:
            run.finish()
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh)["forward"] == [target], "the file holds the apps the sender sends to"
    finally:
        app.close()


def t_a_slow_name_lookup_never_holds_the_dashboard():
    up = base._Queue(0)
    sender = snd.Sender(up, console="127.0.0.1", bind="127.0.0.1", receive_port=0, say=lambda line: None)
    dash = snd.Dashboard(snd.DashboardFeed(up), port=0, sender=sender, path=_settings_file())
    release, real = threading.Event(), snd._resolve

    def slow(host, port):
        release.wait(5)
        return real("127.0.0.1", port)
    snd._resolve = slow
    answer = []
    try:
        worker = threading.Thread(target=lambda: answer.append(dash.apply({"forward": ["slow.example:20777"]})))
        worker.start()
        time.sleep(0.2)
        started = time.monotonic()
        dash.settings_view()
        took = time.monotonic() - started
        release.set()
        worker.join(5)
        assert took < 0.5, "the settings answer while a name is looked up, not after %.1f s" % took
        assert answer and answer[0][0] == 200 and answer[0][1]["forward"] == ["slow.example:20777"], answer
    finally:
        release.set()
        snd._resolve = real
        sender.close()


def t_a_network_switch_runs_even_when_its_answer_cannot_be_written():
    run = _Run(["--listen", str(base._free_udp_port())], seconds=4.0)
    real = snd._DashboardHandler._json

    def broken(self, value):
        if self.command == "POST":
            raise ConnectionResetError("the page went away")
        real(self, value)
    try:
        token = run.token()
        snd._DashboardHandler._json = broken
        try:
            _request("POST", run.port, "/settings", body={"lan": True}, headers={"X-Sender-Token": token})
        except (OSError, http.client.HTTPException):
            pass  # the answer is what broke
        snd._DashboardHandler._json = real
        run.until(lambda: (run.status() or {}).get("lan", {}).get("on"), "the network page after a lost answer")
    finally:
        snd._DashboardHandler._json = real
        run.finish()


def t_a_switch_goes_by_what_serves_not_by_what_was_asked_last():
    dash = snd.Dashboard(snd.DashboardFeed(base._Queue(0)), port=0, path=_settings_file())
    try:
        dash.serve(lan=False)
        dash._wanted = True       # an earlier ask whose switch never ran
        status, _answer, then = dash.apply({"lan": True})
        assert status == 200 and then is not None, "the page still serves on this device only, so it switches"
        then()
        deadline = time.monotonic() + 5
        while dash.lan_url() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert dash.lan_url() is not None, "the switch serves on the network"
        assert dash.apply({"speed_unit": "mph"})[2] is None, "a units change never switches the network"
    finally:
        dash.close()


class _Refusing:
    """snd.DashboardServer for one test: it refuses the hosts given, as a taken port does."""

    def __init__(self, *hosts):
        self.hosts, self.real = hosts, snd.DashboardServer
        refused = hosts

        class Server(snd.DashboardServer):
            def __init__(self, feed, host="127.0.0.1", port=snd.DASH_PORT, token=None, address=None):
                if host in refused:
                    raise OSError(98, "Address already in use")
                super().__init__(feed, host, port, token=token, address=address)
        self.server = Server

    def __enter__(self):
        snd.DashboardServer = self.server
        return self

    def __exit__(self, *a):
        snd.DashboardServer = self.real


def t_saved_settings_that_cannot_apply_never_stop_the_sender():
    path = _settings_file("broken.json")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    listen = base._free_udp_port()
    run = _Run(["--listen", str(listen)], seconds=1.0, settings=path)
    try:
        log = run.until(lambda: _get(run.port, "/log")[1], "the log")["lines"]
    finally:
        code, out = run.finish()
    assert code == 0 and "Saved settings could not be read" in out, out
    assert any(path in line["text"] for line in log), f"the Log names the file and the error: {log}"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"forward": ["bad target"], "speed_unit": "mph"}, fh)
    code, out = base._check(["--bind", "127.0.0.1", "--console", "127.0.0.1", "--receive-port",
                             str(base._free_udp_port()), "--dashboard-port", "0", "--duration", "0.3"])
    assert code == 0 and "The saved app address bad target is not valid, so it is skipped" in out, \
        f"a bad saved app address is skipped in plain words: {out}"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"lan": True}, fh)
    with _Refusing("0.0.0.0"):
        run = _Run(["--listen", str(listen)], seconds=1.0, settings=path)
        try:
            body = run.until(run.status, "the page on this device")
        finally:
            code, out = run.finish()
    assert code == 0 and "The dashboard cannot open for phones and tablets" in out \
        and "dashboard: http://127.0.0.1:%d/" % run.port in out and body["lan"]["on"] is False, \
        f"a network port that cannot be had leaves the page on this device: {out}"
    with _Refusing("0.0.0.0", "127.0.0.1"):
        code, out = base._check(["--listen", str(listen), "--dashboard-port", "0", "--duration", "0.3"])
    assert code == 0 and "The dashboard cannot start" in out, f"no page at all and the run goes on: {out}"


def t_the_page_switches_the_network_dashboard_on_and_off():
    run = _Run(["--listen", str(base._free_udp_port())], seconds=4.0)
    try:
        token = run.token()
        st, body = _request("POST", run.port, "/settings", body={"lan": True}, headers={"X-Sender-Token": token})
        assert st == 200 and body["lan"] is True, (st, body)
        url = run.until(lambda: (run.status() or {}).get("lan", {}).get("url"), "the network URL")
        assert ":%d/?t=" % run.port in url, url
        with open(run.settings, encoding="utf-8") as fh:
            assert json.load(fh)["lan"] is True, "the switch is saved"
        st, body = _request("POST", run.port, "/settings", body={"lan": False}, headers={"X-Sender-Token": token})
        assert st == 200 and body["lan"] is False, (st, body)
        run.until(lambda: (lambda b: b and b["lan"] == {"on": False, "url": None})(run.status()),
                  "the page back on this device only")
    finally:
        _code, out = run.finish()
    with open(run.settings, encoding="utf-8") as fh:
        assert json.load(fh)["lan"] is False, "switching off is saved"
    assert "dashboard on the network: http" in out and "dashboard on the network: off" in out, out


def t_a_network_switch_that_cannot_bind_saves_what_serves():
    with _Refusing("0.0.0.0"):
        run = _Run(["--listen", str(base._free_udp_port())], seconds=6.0)
        try:
            token = run.token()
            st, _body = _request("POST", run.port, "/settings", body={"lan": True},
                                 headers={"X-Sender-Token": token})
            assert st == 200, st
            run.until(lambda: "cannot open for phones and tablets" in run.out.getvalue(), "the plain line", 8.0)
            body = run.until(run.status, "the page on this device again")
            assert body["lan"]["on"] is False, body
            assert _get(run.port, "/settings")[1]["lan"] is False, "the settings say what serves"
        finally:
            run.finish()
    with open(run.settings, encoding="utf-8") as fh:
        assert json.load(fh)["lan"] is False, "a failed switch saves the state that serves, not the one asked for"


def t_a_settings_file_named_without_a_directory_saves_in_the_working_directory():
    here = os.getcwd()
    os.chdir(tempfile.mkdtemp())
    try:
        snd.save_settings("plain.json", {"speed_unit": "mph", "temp_unit": "c", "lan": False, "forward": []})
        with open("plain.json", encoding="utf-8") as fh:
            assert json.load(fh)["speed_unit"] == "mph", "a bare file name is a file in the working directory"
    finally:
        os.chdir(here)


def t_the_config_dir_follows_each_platform():
    name = "racecast-sender-settings.json"
    assert _settings_path("win32", {"APPDATA": "C:\\Users\\D\\AppData\\Roaming"}, "C:\\Users\\D") == \
        "C:\\Users\\D\\AppData\\Roaming\\racecast\\" + name
    assert _settings_path("darwin", {}, "/Users/d") == "/Users/d/Library/Application Support/racecast/" + name
    assert _settings_path("linux", {"XDG_CONFIG_HOME": "/x/cfg"}, "/home/d") == "/x/cfg/racecast/" + name
    assert _settings_path("linux", {}, "/home/d") == "/home/d/.config/racecast/" + name
    assert _settings_path("darwin", {snd.SETTINGS_ENV: "/tmp/own.json"}, "/Users/d") == "/tmp/own.json", \
        "a test or film run names a file of its own"


# --- the browser ----------------------------------------------------------------------------

def t_the_browser_opens_where_the_device_has_one():
    which = {"termux-open-url": "/data/data/com.termux/files/usr/bin/termux-open-url"}.get
    termux = {"PREFIX": "/data/data/com.termux/files/usr"}
    assert snd.browser_launch("u", "linux", termux, which) == ("termux", [which("termux-open-url"), "u"])
    assert snd.browser_launch("u", "linux", {}, which) is None, "no display: a text browser would take the terminal"
    assert snd.browser_launch("u", "linux", {"DISPLAY": ":0"}, which) == ("webbrowser", None)
    assert snd.browser_launch("u", "win32", {}, which) == ("webbrowser", None)
    assert snd.browser_launch("u", "darwin", {}, which) == ("webbrowser", None)
    assert snd.browser_launch("u", "darwin", {}, which, machine="iPhone14,2") is None, \
        "on an iPhone the browser would send the sender to the background"


class _Tty(io.StringIO):
    def isatty(self):
        return True


def t_the_dashboard_opens_in_the_browser_unless_told_not_to():
    opened, real = [], snd._open_url
    snd._open_url = opened.append
    try:
        listen = base._free_udp_port()
        run = _Run(["--listen", str(listen)], seconds=0.4, stdout=_Tty())
        run.finish()
        assert opened == ["http://127.0.0.1:%d/" % run.port], opened
        for extra, stream in ((["--no-browser"], _Tty()), ([], io.StringIO()), (["--no-dashboard", "--url", "u",
                                                                                   "--code", "D1:a.b"], _Tty())):
            opened.clear()
            _Run(["--listen", str(listen)] + extra, seconds=0.3, stdout=stream).finish()
            assert opened == [], (extra, opened)
    finally:
        snd._open_url = real


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
