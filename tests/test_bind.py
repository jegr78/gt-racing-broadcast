#!/usr/bin/env python3
"""Stdlib unit checks for the relay's auto dual-bind (localhost + Tailscale IP).
Run: python3 tests/test_bind.py"""
import importlib.util, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "irofeeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


# _in_cgnat: Tailscale uses the 100.64.0.0/10 CGNAT range.
def t_cgnat_typical_tailscale_ip():
    assert m._in_cgnat("100.64.10.20") is True


def t_cgnat_range_edges():
    assert m._in_cgnat("100.64.0.0") is True       # bottom of /10
    assert m._in_cgnat("100.127.255.255") is True  # top of /10
    assert m._in_cgnat("100.63.255.255") is False  # just below
    assert m._in_cgnat("100.128.0.0") is False     # just above


def t_cgnat_rejects_lan_and_garbage():
    assert m._in_cgnat("192.168.1.5") is False
    assert m._in_cgnat("10.0.0.1") is False
    assert m._in_cgnat("not-an-ip") is False
    assert m._in_cgnat("") is False


# parse_tailscale_status takes the CGNAT IPv4 from `tailscale status --json`, but
# only while the backend is Running. A stopped node keeps its assigned IP, so
# `tailscale ip -4` alone reports false positives.
def _status_json(state, ips):
    return json.dumps({"BackendState": state, "Self": {"TailscaleIPs": ips}})


def t_status_running_returns_ip():
    out = _status_json("Running", ["100.64.10.20", "fd7a:115c:a1e0::1"])
    assert m.parse_tailscale_status(out) == "100.64.10.20"


def t_status_running_skips_ipv6_before_ipv4():
    out = _status_json("Running", ["fd7a:115c:a1e0::1", "100.64.10.20"])
    assert m.parse_tailscale_status(out) == "100.64.10.20"


def t_status_stopped_is_none_even_with_ip():
    # A disconnected node keeps its assigned tailnet IP.
    out = _status_json("Stopped", ["100.64.10.20"])
    assert m.parse_tailscale_status(out) is None


def t_status_needslogin_is_none():
    assert m.parse_tailscale_status(_status_json("NeedsLogin", [])) is None


def t_status_running_without_cgnat_ip_is_none():
    assert m.parse_tailscale_status(_status_json("Running", [])) is None
    assert m.parse_tailscale_status('{"BackendState": "Running"}') is None


def t_status_garbage_is_none():
    assert m.parse_tailscale_status("") is None
    assert m.parse_tailscale_status("not json") is None
    assert m.parse_tailscale_status("[1, 2]") is None


# resolve_bind_addresses: bind arg + detected ip -> ordered address list.
def t_auto_with_tailscale_ip():
    assert m.resolve_bind_addresses("auto", "100.64.10.20") == ["127.0.0.1", "100.64.10.20"]


def t_auto_without_tailscale_falls_back_to_localhost():
    assert m.resolve_bind_addresses("auto", None) == ["127.0.0.1"]


def t_explicit_localhost_ignores_tailscale():
    assert m.resolve_bind_addresses("127.0.0.1", "100.64.10.20") == ["127.0.0.1"]
    assert m.resolve_bind_addresses("localhost", "100.64.10.20") == ["127.0.0.1"]


def t_explicit_address_wins_over_auto_detection():
    assert m.resolve_bind_addresses("0.0.0.0", "100.64.10.20") == ["0.0.0.0"]
    assert m.resolve_bind_addresses("0.0.0.0", None) == ["0.0.0.0"]


# loopback_bind_failed: the loopback bind is mandatory when requested. OBS always
# reaches the relay on 127.0.0.1, so a relay that bound only the Tailscale IP
# because a stale relay holds the loopback port is a silent split-brain: 127.0.0.1
# keeps serving the old relay's pages while the new relay hides on the tailnet. A
# failed loopback bind is fatal even when other addresses bound. (#84)
def t_loopback_failed_when_requested_but_not_bound():
    # auto+Tailscale wanted [127.0.0.1, ts]; only the Tailscale IP bound.
    assert m.loopback_bind_failed(["127.0.0.1", "100.64.10.20"],
                                  ["100.64.10.20"]) is True


def t_loopback_ok_when_loopback_bound():
    assert m.loopback_bind_failed(["127.0.0.1", "100.64.10.20"],
                                  ["127.0.0.1", "100.64.10.20"]) is False
    assert m.loopback_bind_failed(["127.0.0.1"], ["127.0.0.1"]) is False


def t_loopback_not_requested_is_never_fatal():
    # Explicit --bind 0.0.0.0 or a specific IP never asked for loopback, so a
    # missing 127.0.0.1 is not this rule's concern.
    assert m.loopback_bind_failed(["0.0.0.0"], ["0.0.0.0"]) is False
    assert m.loopback_bind_failed(["100.64.10.20"], ["100.64.10.20"]) is False
    assert m.loopback_bind_failed(["0.0.0.0"], []) is False


def t_loopback_localhost_alias_counts():
    assert m.loopback_bind_failed(["localhost"], []) is True
    assert m.loopback_bind_failed(["localhost"], ["localhost"]) is False


# control_port_available: early bind probe for the mandatory loopback port.
def t_control_port_available_true_when_free_false_when_taken():
    import socket
    # A port we bind and hold -> reported unavailable.
    held = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    held.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    held.bind(("127.0.0.1", 0))
    held.listen(1)
    port = held.getsockname()[1]
    try:
        assert m.control_port_available("127.0.0.1", port) is False
    finally:
        held.close()
    assert m.control_port_available("127.0.0.1", port) is True, \
        "once freed, the same port is available again"


def t_control_port_probe_sets_reuseaddr_on_posix():
    # POSIX: the probe must set SO_REUSEADDR so it agrees with the authoritative
    # HTTPServer bind, which sets allow_reuse_address. Without it a port merely in
    # TIME_WAIT is falsely reported "in use" and the relay aborts a startup bind that
    # would succeed. Windows deliberately omits it, because there SO_REUSEADDR would
    # let a bind succeed against a live listener and miss a running relay.
    import socket, sys
    if sys.platform.startswith("win"):
        return
    seen = []
    real = socket.socket
    class _Rec:
        def __init__(self, *a, **k): self._s = real(*a, **k)
        def setsockopt(self, *a): seen.append(a); return self._s.setsockopt(*a)
        def bind(self, *a): return self._s.bind(*a)
        def close(self): return self._s.close()
    socket.socket = _Rec
    try:
        m.control_port_available("127.0.0.1", 0)   # ephemeral free port -> True
    finally:
        socket.socket = real
    assert (socket.SOL_SOCKET, socket.SO_REUSEADDR, 1) in seen


def t_main_probes_control_port_before_refresh_and_logs_league():
    import inspect
    src = inspect.getsource(m.main)
    assert "control_port_available(" in src
    assert src.index("control_port_available(") < src.index("pov_source")  # before the first refresh
    assert '(args.league_name or "?")' in src                    # start line uses the injected name


def t_control_server_queues_a_browser_burst():
    # A panel tab opens a dozen parallel requests; the stdlib backlog of 5 reset
    # the overflow on macOS (Failed to fetch, #764).
    import socket, threading
    from http.server import BaseHTTPRequestHandler

    class Ok(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"ok")
        def log_message(self, *a):
            pass

    assert m.QuietThreadingHTTPServer.request_queue_size >= 128, \
        "the control server needs a listen backlog for a browser's parallel polls"
    srv = m.QuietThreadingHTTPServer(("127.0.0.1", 0), Ok)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    errors = []
    def one():
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=10) as c:
                c.sendall(b"GET / HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
                if not c.recv(64).startswith(b"HTTP/1.0 200"):
                    errors.append("bad reply")
        except OSError as exc:
            errors.append(type(exc).__name__)
    try:
        threads = [threading.Thread(target=one) for _ in range(40)]
        for t in threads: t.start()
        for t in threads: t.join()
    finally:
        srv.shutdown(); srv.server_close()
    assert errors == [], f"40 parallel connections must all be served, got {errors}"


def t_no_http_server_in_src_keeps_the_stdlib_backlog():
    import re
    bare = []
    for dirpath, _, files in os.walk(os.path.join(ROOT, "src")):
        for fn in files:
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            for mo in re.finditer(r"\b(?:Threading)?(?:HTTP|TCP)Server\(", text):
                bare.append(f"{os.path.relpath(path, ROOT)}:{text.count(chr(10), 0, mo.start()) + 1}")
    assert bare == [], f"construct a subclass with request_queue_size set, not the stdlib default of 5: {bare}"


def _status(port, method="GET", path="/status", body=None):
    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request(method, path, body=body)
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def t_control_port_answers_starting_while_the_sheet_loads():
    import threading
    from http.server import BaseHTTPRequestHandler

    class Live(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"{}")
        def log_message(self, *a):
            pass

    servers, bound = m.boot_control_servers(["127.0.0.1"], 0)
    assert bound == ["127.0.0.1"] and len(servers) == 1
    port = servers[0].server_address[1]
    m.serve_control_servers(servers)
    sheet = threading.Event()   # a slow first schedule read, released by the test
    loaded = []
    reader = threading.Thread(target=lambda: sheet.wait(10) and loaded.append(True), daemon=True)
    reader.start()
    try:
        status, raw = _status(port, "GET", "/status?x=1")
        assert status == 503 and json.loads(raw) == {"starting": True, "schedule": "loading"}, \
            f"/status during the sheet read must answer the fixed starting body: {status} {raw!r}"
        for method, path, body in (("POST", "/next", b"x" * 300), ("GET", "/hud/data", None),
                                   ("GET", "/console/cockpit", None)):
            status, raw = _status(port, method, path, body)
            assert (status, raw) == (503, b""), \
                f"{method} {path} during the sheet read must answer an empty 503: {status} {raw!r}"
        sheet.set(); reader.join(5)
        assert loaded, "the stubbed sheet read finished"
        m.go_live(servers, Live)
        status, raw = _status(port)
        assert status == 200 and raw == b"{}", f"after go_live the real handler answers: {status} {raw!r}"
    finally:
        for srv in servers:
            srv.shutdown(); srv.server_close()


def t_main_binds_the_control_port_before_the_first_sheet_read():
    import inspect
    src = inspect.getsource(m.main)
    boot = src.index("boot_control_servers(")
    for read in ("pov_source.refresh()", "qual_source.refresh()", "crew_source.refresh()",
                 "hud_source.refresh()", "source.load_initial("):
        assert boot < src.index(read), f"the control port must answer before {read}"
    assert boot < src.index("relay_process.write_record(") < src.index("serve_control_servers(servers)"), \
        "the port's holder records itself before it answers"
    assert src.index("serve_control_servers(servers)") < src.index("pov_source.refresh()"), \
        "the boot handler must serve before the first sheet read"
    assert src.index('signal.signal(signal.SIGTERM, shutdown)') < src.index("serve_live(servers, handler)"), \
        "the real handler goes live only once SIGTERM stops the relay cleanly"


def t_the_main_thread_takes_over_the_serve_loop_with_the_real_handler():
    import threading
    from http.server import BaseHTTPRequestHandler

    class Live(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers()
            self.wfile.write(b"{}")
        def log_message(self, *a):
            pass

    servers, _bound = m.boot_control_servers(["127.0.0.1"], 0)
    port = servers[0].server_address[1]
    m.serve_control_servers(servers)
    main = threading.Thread(target=m.serve_live, args=(servers, Live), daemon=True)
    main.start()
    try:
        deadline = __import__("time").monotonic() + 5
        status = None
        while __import__("time").monotonic() < deadline:
            status, _raw = _status(port)
            if status == 200:
                break
        assert status == 200, f"serve_live answers with the real handler: {status}"
        assert main.is_alive(), "serve_live keeps serving on the calling thread"
    finally:
        servers[0].shutdown()
        main.join(5)
        servers[0].server_close()
    assert not main.is_alive(), "the calling thread runs the server's loop, so shutdown ends it"


def t_tailscale_ip_waits_only_for_a_running_backend_without_ipv4():
    clock = [0.0]
    def sleep(s): clock[0] += s
    answers = iter([(None, True), (None, True), ("100.64.1.2", True)])
    assert m.detect_tailscale_ip(wait=10, clock=lambda: clock[0], sleep=sleep,
                                 status=lambda: next(answers)) == "100.64.1.2", \
        "a connected backend gets time to report its IPv4"
    clock[0] = 0.0
    assert m.detect_tailscale_ip(wait=10, clock=lambda: clock[0], sleep=sleep,
                                 status=lambda: (None, False)) is None and clock[0] == 0.0, \
        "a stopped backend is not waited for"
    assert m.detect_tailscale_ip(wait=10, clock=lambda: clock[0], sleep=sleep,
                                 status=lambda: (None, True)) is None and 10 <= clock[0] <= 11, \
        f"the wait is bounded: {clock[0]}"
    assert m.TAILSCALE_IP_WAIT_S > 0


def t_tailscale_status_reports_a_running_backend_without_ipv4():
    assert m.tailscale_backend_running(_status_json("Running", [])) is True
    assert m.tailscale_backend_running(_status_json("Stopped", ["100.64.10.20"])) is False
    assert m.tailscale_backend_running("not json") is False


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
