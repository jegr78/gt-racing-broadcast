#!/usr/bin/env python3
"""Live-server integration checks for the /console auth gate (#216 phase 3a).
Run: python3 tests/test_console_gate.py"""
import importlib.util, os, re, socket, tempfile, threading, time, json, types
import urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOGDIR = tempfile.mkdtemp(prefix="racecast-test-logs-")
spec = importlib.util.spec_from_file_location(
    "irofeeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

# No test in this file may drive a real OBS. A producer machine runs one on 4455:
# a director POST to /console/obs/scene would cut its program to "Stint". NoObs
# answers every OBS call as unreachable and any real connection attempt fails
# the test; a test can still swap in its own recording fake.
import _obs_guard  # noqa: E402
_obs_guard.install(m)

# These checks exercise the auto-arm path; pin it against a developer's environment.
os.environ.setdefault("RACECAST_MANUAL_FEED_ARM", "0")

SECRET = "s3cret-league"
_URLS8 = [f"https://www.youtube.com/watch?v=stint{i}" for i in range(1, 9)]


class _FakeSource:
    """A schedule source exposing .get() (URL list) and get_rows()/.rows (the
    (url,name,stint,line) tuples the gate reads for schedule_keys and the cockpit
    chat handler reads for the speaker name)."""
    def __init__(self, urls, rows):
        self.items = list(urls)
        self.rows = list(rows)
    def get(self): return self.items
    def get_rows(self): return self.rows
    def refresh(self, timeout=None): pass
    def health(self): return {"ok": True}


class _Crew:
    def __init__(self, rows, rc=frozenset()):
        self._rows = list(rows)
        self._rc = frozenset(rc)
    def get(self): return list(self._rows)
    def commentator_keys(self): return frozenset()
    def race_control_keys(self): return self._rc


def _serve(companion_url=None, logo_path=None, sheet_id=None, graphics_dir=None,
           graphics_take="off", flag_graphic_store=None, solo=False, browser_hosts=(),
           track_pick=None, telemetry_probe_obj=None, **extra):
    rows = [("https://youtu.be/a", "Alice", "1", 2)]           # alice -> commentator
    src = _FakeSource(_URLS8, rows)
    relay = m.Relay(src, [53001, 53002], LOGDIR, sheet_id=sheet_id)
    relay.solo = solo
    # bob=director, carol=producer; dave=race_control desk (no other role)
    crew = _Crew([("Bob", True, False), ("Carol", False, True)], rc={"dave"})
    SRC = os.path.join(ROOT, "src")
    handler = m.make_handler(
        relay, console_secret=SECRET, console_versions_path=None,
        chat_store=m.ChatStore(os.path.join(LOGDIR, "chat.json")),
        crew_source=crew,
        panel_path=os.path.join(SRC, "director", "director-panel.html"),
        cockpit_page_path=os.path.join(SRC, "cockpit", "cockpit.html"),
        console_page_path=os.path.join(SRC, "console", "console.html"),
        race_control_page_path=os.path.join(SRC, "racecontrol", "race-control.html"),
        buttons_page_path=os.path.join(SRC, "console", "buttons.html"),
        health_store=m.HealthStore(os.path.join(LOGDIR, "health.db")),
        health_monitor_page_path=os.path.join(SRC, "console", "health-monitor.html"),
        uplot_dir=os.path.join(SRC, "assets", "vendor", "uplot"),
        companion_url=companion_url,
        browser_hosts=browser_hosts,
        logo_path=logo_path,
        graphics_dir=graphics_dir,
        graphics_take=graphics_take,
        flag_graphic_store=flag_graphic_store,
        track_pick=track_pick, telemetry_probe_obj=telemetry_probe_obj, **extra)
    srv = m.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    srv.relay = relay
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

def _recv(sock):
    """What the socket reads, b"" once the server closed it; macOS resets and Windows aborts a socket closed with unread data."""
    try:
        return sock.recv(4096)
    except (ConnectionResetError, ConnectionAbortedError):
        return b""



def _tok(key):
    return m.console_auth.mint_token(SECRET, key)


def _get(port, path, token=None, secret=None, secret_header="X-Console-Secret",
         headers=None):
    url = f"http://127.0.0.1:{port}{path}"
    if token:
        url += ("&" if "?" in path else "?") + "t=" + token
    req = urllib.request.Request(url)
    if secret:
        req.add_header(secret_header, secret)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def _post(port, path, token=None, secret=None, body=None, secret_header="X-Console-Secret"):
    url = f"http://127.0.0.1:{port}{path}"
    if token:
        url += ("&" if "?" in path else "?") + "t=" + token
    data = json.dumps(body or {}).encode()
    req = urllib.request.Request(url, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    if secret:
        req.add_header(secret_header, secret)
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def t_no_token_is_401():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/status")[0] == 401
    finally:
        srv.shutdown()


def t_any_authenticated_read_allowed():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/status", _tok("alice"))   # commentator -> any read ok
        assert code == 200, (code, body)
    finally:
        srv.shutdown()


def t_commentator_forbidden_from_director_op():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/next", _tok("alice"))[0] == 403
    finally:
        srv.shutdown()


def t_director_allowed_director_op():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/reload", _tok("bob"))[0] == 200
    finally:
        srv.shutdown()


def t_producer_stepup_required_without_secret():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/set/stint/2", _tok("carol"))[0] == 403
    finally:
        srv.shutdown()


def t_producer_stepup_allowed_with_secret():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/set/stint/2", _tok("carol"), secret=SECRET)[0] == 200
    finally:
        srv.shutdown()


def t_role_gate_precedes_stepup():
    # A director (not producer) with the correct secret is still FORBIDDEN.
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/set/stint/2", _tok("bob"), secret=SECRET)[0] == 403
    finally:
        srv.shutdown()


def t_unknown_console_route_is_404():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/bogus", _tok("bob"))[0] == 404
    finally:
        srv.shutdown()


def t_chat_send_forces_token_identity():
    srv = _serve(); port = srv.server_address[1]
    try:
        url = f"http://127.0.0.1:{port}/console/chat/send?t=" + _tok("alice")
        body = json.dumps({"text": "hello from the console"}).encode()
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
        code, data = _get(port, "/console/chat/data", _tok("alice"))
        assert code == 200, (code, data)
        msgs = json.loads(data).get("messages", [])
        # ChatStore messages are {"ts","user","text"}; the speaker is "user" and is
        # server-forced to the token's streamer (display name), never client-declared.
        assert any(msg.get("text") == "hello from the console"
                   and m.asset_key(msg.get("user", "")) == "alice" for msg in msgs), data
    finally:
        srv.shutdown()


def t_chat_send_ignores_client_supplied_user():
    # A client-supplied "user" field in the POST body must be overridden by the
    # token identity, so the stored speaker is the token's key and never "bob".
    srv = _serve(); port = srv.server_address[1]
    try:
        url = f"http://127.0.0.1:{port}/console/chat/send?t=" + _tok("alice")
        body = json.dumps({"user": "bob", "text": "spoof attempt"}).encode()
        req = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
        code, data = _get(port, "/console/chat/data", _tok("alice"))
        msgs = json.loads(data).get("messages", [])
        spoof = [msg for msg in msgs if msg.get("text") == "spoof attempt"]
        assert spoof, data
        # The stored speaker must be the TOKEN identity (alice), never the client's "bob".
        for msg in spoof:
            assert m.asset_key(msg.get("user", "")) == "alice", msg
    finally:
        srv.shutdown()


def t_wrong_method_console_route_is_404():
    # /status is GET-only; POSTing it through /console authorizes (ANY) then 404s
    # at the root dispatch. Pins the GET/POST asymmetry.
    srv = _serve(); port = srv.server_address[1]
    try:
        url = f"http://127.0.0.1:{port}/console/status?t=" + _tok("alice")
        req = urllib.request.Request(url, data=b"{}", method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                code = r.status
        except urllib.error.HTTPError as e:
            code = e.code
        assert code == 404, code
    finally:
        srv.shutdown()


def t_root_cockpit_page_has_empty_base():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/cockpit", _tok("alice"))
        assert code == 200, (code, body)
        assert 'window.RC_API_BASE = ""' in body, body[:400]
    finally:
        srv.shutdown()


def t_console_whoami_returns_roles():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, data = _get(port, "/console/whoami", _tok("bob"))   # bob = director
        assert code == 200, (code, data)
        body = json.loads(data)
        assert body["subject"] == "bob"
        assert "director" in body["roles"]
    finally:
        srv.shutdown()


def t_console_launcher_served_any_auth():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console", _tok("alice"))   # commentator
        assert code == 200, (code, body)
        assert 'window.RC_API_BASE = "/console"' in body, body[:400]
    finally:
        srv.shutdown()


def t_console_cockpit_page_any_auth_with_console_base_and_cookie():
    srv = _serve(); port = srv.server_address[1]
    try:
        url = f"http://127.0.0.1:{port}/console/cockpit?t=" + _tok("alice")
        with urllib.request.urlopen(url, timeout=5) as r:
            body = r.read().decode()
            setc = r.headers.get("Set-Cookie", "")
        assert 'window.RC_API_BASE = "/console"' in body, body[:400]
        assert "Path=/console" in setc, setc
    finally:
        srv.shutdown()


def t_console_whoami_includes_race_control_role():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, data = _get(port, "/console/whoami", _tok("dave"))   # dave = race_control
        assert code == 200, (code, data)
        body = json.loads(data)
        assert body["subject"] == "dave"
        assert "race_control" in body["roles"], body
    finally:
        srv.shutdown()


def t_console_race_control_page_requires_role():
    srv = _serve(); port = srv.server_address[1]
    try:
        # commentator + director are NOT race_control -> 403
        assert _get(port, "/console/race-control", _tok("alice"))[0] == 403
        assert _get(port, "/console/race-control", _tok("bob"))[0] == 403
        code, body = _get(port, "/console/race-control", _tok("dave"))   # race_control
        assert code == 200, (code, body)
        assert 'window.RC_API_BASE = "/console"' in body, body[:400]
    finally:
        srv.shutdown()


def t_console_race_control_data_says_whether_the_relay_is_solo():
    for solo in (False, True):
        srv = _serve(solo=solo); port = srv.server_address[1]
        try:
            code, data = _get(port, "/console/race-control/data", _tok("dave"))
        finally:
            srv.shutdown()
        assert code == 200 and json.loads(data)["solo"] is solo, (solo, code, data)


def t_console_race_control_data_redacted_and_gated():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/race-control/data", _tok("alice"))[0] == 403
        code, data = _get(port, "/console/race-control/data", _tok("dave"))
        assert code == 200, (code, data)
        blob = json.loads(data)
        assert "schedule" in blob and "on_air" in blob, blob
        assert blob["mode"] == "race", blob
        # Redaction: no stream URLs leave the tailnet via the public Funnel desk.
        serialised = json.dumps(blob)
        assert "url" not in serialised and "http" not in serialised.lower(), serialised
        # The schedule row carries stint + streamer + the live marker only.
        assert blob["schedule"] and set(blob["schedule"][0]) == {"stint", "streamer", "live", "on_air"}, blob
    finally:
        srv.shutdown()


def t_console_race_control_reuses_any_cockpit_endpoints():
    # The desk reuses the ANY cockpit monitors; a race_control token reaches them.
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/cockpit/timer", _tok("dave"))[0] in (200, 404)
        assert _get(port, "/console/cockpit/chat/data", _tok("dave"))[0] == 200
    finally:
        srv.shutdown()


def t_the_served_panel_carries_its_fonts_inline():
    import base64
    srv = _serve(); port = srv.server_address[1]
    try:
        for path, token in (("/panel", None), ("/console/panel", _tok("bob"))):
            status, body = _get(port, path, token)
            assert status == 200, (path, status)
            assert "__RC_PANEL_FONTS__" not in body and "fonts.googleapis" not in body, path
            faces = re.findall(r"@font-face\{font-family:'([^']+)';font-weight:(\d+);.*?"
                               r"src:url\(data:font/woff2;base64,([A-Za-z0-9+/=]+)\)", body)
            cuts = {(f, w) for f, w, _ in faces}
            assert cuts == {("Saira Condensed", "500"), ("Saira Condensed", "700"), ("IBM Plex Mono", "400"),
                            ("IBM Plex Mono", "500"), ("IBM Plex Mono", "600")}, f"{path}: {sorted(cuts)}"
            assert all(base64.b64decode(data)[:4] == b"wOF2" for _f, _w, data in faces), path
    finally:
        srv.shutdown()


def t_console_panel_requires_director():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/panel", _tok("alice"))[0] == 403   # commentator -> no
        assert _get(port, "/console/panel", _tok("bob"))[0] == 200      # director -> yes
    finally:
        srv.shutdown()


def t_console_launcher_links_are_mount_absolute():
    # Card hrefs must be built through RC_API so they resolve under /console
    # (a bare relative 'cockpit' against /console would navigate to /cockpit).
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console", _tok("bob"))   # bob = director: both cards render
        assert code == 200, (code, body)
        assert "RC_API('/cockpit')" in body, body
        assert "RC_API('/panel')" in body, body
        # The old bare-relative forms must be gone.
        assert "card('cockpit'" not in body and "card('panel'" not in body, body
    finally:
        srv.shutdown()


def t_takeover_status_needs_step_up_secret():
    # Producer-to-producer takeover is authorized by the shared step-up secret
    # alone, because producer B holds the league CONSOLE_SECRET rather than a
    # per-person token. No secret is 403, never 401, which would point at the
    # token instead. The secret with no token returns a redacted body.
    srv = _serve(); port = srv.server_address[1]
    try:
        code, _ = _get(port, "/console/takeover/status")                          # no auth at all
        assert code == 403, code
        code, _ = _get(port, "/console/takeover/status", _tok("carol"))           # token, no secret
        assert code == 403, code
        code, _ = _get(port, "/console/takeover/status", secret="wrong-secret")   # bad secret
        assert code == 403, code
        code, body = _get(port, "/console/takeover/status", secret=SECRET)        # SECRET ONLY, no token
        assert code == 200, (code, body)
        blob = json.loads(body)
        assert "live" in blob and "league" in blob, blob
        # Redaction: the public takeover status must NOT carry the feed map or stream URLs.
        assert "feeds" not in blob and "pov" not in blob, blob
        serialised = json.dumps(blob)
        assert "youtube" not in serialised.lower() and "http" not in serialised.lower(), serialised
    finally:
        srv.shutdown()



def t_takeover_authorized_by_secret_regardless_of_token():
    # The step-up secret signs every token, so possessing it is strictly stronger
    # than holding any single token: takeover no longer ALSO requires a producer
    # token. A director token + secret -> 200, and the secret with NO token -> 200.
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/takeover/status", _tok("bob"), SECRET)[0] == 200
        assert _get(port, "/console/takeover/status", secret=SECRET)[0] == 200
    finally:
        srv.shutdown()


def t_console_obs_scene_requires_director():
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _post(port, "/console/obs/scene", body={"scene": "Stint"})[0] == 401   # no token
        assert _post(port, "/console/obs/scene", _tok("alice"),                        # commentator, not director
                     body={"scene": "Stint"})[0] == 403
        # A producer implies director -> OBS control is allowed for carol.
        assert _post(port, "/console/obs/scene", _tok("carol"),
                     body={"scene": "Stint"})[0] in (200, 503)
        code, _ = _post(port, "/console/obs/scene", _tok("bob"), body={"scene": "Stint"})
        assert code in (200, 503), code   # director allowed (200 ok, or 503 when no OBS in the test)
    finally:
        srv.shutdown()


def t_obs_scene_forwards_transition_and_clamps_duration():
    # The /obs/scene endpoint must forward transition + a clamped duration_ms to
    # _obs_ws.set_current_program_scene and return {"ok": True} (or the note).
    srv = _serve(); port = srv.server_address[1]
    calls = {}

    class _FakeObs:
        def set_current_program_scene(self, scene, transition=None, duration_ms=None):
            calls["args"] = (scene, transition, duration_ms)
            return True, ""

    orig, m._obs_ws = m._obs_ws, _FakeObs()
    try:
        code, body = _post(port, "/console/obs/scene", _tok("bob"),
                           body={"scene": "Stint", "transition": "fade",
                                 "duration": 999999})
        assert code == 200, (code, body)
        assert "args" in calls, "set_current_program_scene was not called"
        assert calls["args"][0] == "Stint", calls["args"]
        assert calls["args"][1] == "fade", calls["args"]
        assert calls["args"][2] == 10000, calls["args"]   # clamped to 0..10000 ceiling
    finally:
        m._obs_ws = orig
        srv.shutdown()


def t_takeover_chat_and_versions_gated_and_routed():
    srv = _serve(); port = srv.server_address[1]
    try:
        # Secret ALONE (no token) authorizes the full-data pull and routes to the
        # underlying handler (chat history / versions map).
        code, body = _get(port, "/console/takeover/chat", secret=SECRET)
        assert code == 200, (code, body)
        assert "messages" in json.loads(body), body
        code, body = _get(port, "/console/takeover/versions", secret=SECRET)
        assert code == 200, (code, body)
        assert "versions" in json.loads(body), body
        # Without the step-up secret both are 403 (even with a producer token).
        assert _get(port, "/console/takeover/chat", _tok("carol"))[0] == 403
        assert _get(port, "/console/takeover/versions", _tok("carol"))[0] == 403
    finally:
        srv.shutdown()


from http.server import BaseHTTPRequestHandler


class _StubCompanion(BaseHTTPRequestHandler):
    last = {}
    def do_GET(self):
        _StubCompanion.last = {"path": self.path,
                               "prefix": self.headers.get("Companion-custom-prefix"),
                               "cookie": self.headers.get("Cookie")}
        body = b"<html>companion web buttons</html>"
        self.send_response(200); self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass


def _stub_companion():
    srv = m.ThreadingHTTPServer(("127.0.0.1", 0), _StubCompanion)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def t_buttons_http_proxies_for_director():
    up = _stub_companion(); upurl = f"http://127.0.0.1:{up.server_address[1]}"
    srv = _serve(companion_url=upurl); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/buttons/tablet", _tok("bob"))   # director
        assert code == 200, (code, body)
        assert "companion web buttons" in body, body
        assert _StubCompanion.last["prefix"] == "console/buttons", _StubCompanion.last  # no slash
        assert _StubCompanion.last["path"] == "/tablet", _StubCompanion.last
    finally:
        srv.shutdown(); up.shutdown()


def t_buttons_forbidden_for_commentator():
    up = _stub_companion(); upurl = f"http://127.0.0.1:{up.server_address[1]}"
    srv = _serve(companion_url=upurl); port = srv.server_address[1]
    try:
        assert _get(port, "/console/buttons/tablet", _tok("alice"))[0] == 403
    finally:
        srv.shutdown(); up.shutdown()


def t_buttons_502_when_companion_down():
    srv = _serve(companion_url="http://127.0.0.1:1"); port = srv.server_address[1]
    try:
        assert _get(port, "/console/buttons/tablet", _tok("bob"))[0] == 502
    finally:
        srv.shutdown()


def t_buttons_never_reach_a_real_companion_in_simulation():
    up = _stub_companion(); upurl = f"http://127.0.0.1:{up.server_address[1]}"
    orig = m.console_proxy.resolve_companion_base
    m.console_proxy.resolve_companion_base = lambda *a: upurl   # Companion running on loopback
    srv = _serve(); port = srv.server_address[1]
    os.environ["RACECAST_SIMULATION"] = "1"
    try:
        _StubCompanion.last = {}
        code, _body = _get(port, "/console/buttons/tablet", _tok("bob"))
        assert code == 503 and _StubCompanion.last == {}, \
            f"simulation proxied to a real Companion: {code} {_StubCompanion.last}"
        code, body = _get(port, "/console/buttons/health", _tok("bob"))
        assert code == 200 and json.loads(body)["reachable"] is False, body
        assert _StubCompanion.last == {}, "the health probe reached a real Companion"
        del os.environ["RACECAST_SIMULATION"]
        assert _get(port, "/console/buttons/tablet", _tok("bob"))[0] == 200, \
            "outside simulation the proxy reaches Companion"
    finally:
        os.environ.pop("RACECAST_SIMULATION", None)
        m.console_proxy.resolve_companion_base = orig
        srv.shutdown(); up.shutdown()


def t_buttons_health_shape_and_director_gated():
    srv = _serve(companion_url="http://127.0.0.1:1"); port = srv.server_address[1]
    try:
        assert _get(port, "/console/buttons/health", _tok("alice"))[0] == 403   # commentator
        code, body = _get(port, "/console/buttons/health", _tok("bob"))         # director
        assert code == 200, (code, body)
        blob = json.loads(body)
        assert set(blob) == {"reachable", "version", "ok"}, blob
        assert blob["reachable"] is False and blob["ok"] is False               # nothing on port 1
    finally:
        srv.shutdown()


import socket as _socket


class _WSStub:
    last_request = b""


def _ws_echo_stub():
    """Raw-socket upstream: records the handshake request line, completes a 101, echoes bytes."""
    srv = _socket.socket(_socket.AF_INET, _socket.SOCK_STREAM)
    srv.setsockopt(_socket.SOL_SOCKET, _socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0)); srv.listen(1)
    def serve():
        while True:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
            _WSStub.last_request = data
            conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\nConnection: Upgrade\r\n\r\n")
            try:
                while True:
                    b = conn.recv(4096)
                    if not b:
                        break
                    conn.sendall(b)
            except OSError:
                pass  # the client disconnected, which is normal teardown
            conn.close()
    threading.Thread(target=serve, daemon=True).start()
    return srv


def t_buttons_ws_passthrough_and_strips_token():
    up = _ws_echo_stub(); upurl = f"http://127.0.0.1:{up.getsockname()[1]}"
    srv = _serve(companion_url=upurl); port = srv.server_address[1]
    try:
        c = _socket.create_connection(("127.0.0.1", port), timeout=5)
        req = ("GET /console/buttons/trpc?t=%s HTTP/1.1\r\n"
               "Host: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n") % _tok("bob")
        c.sendall(req.encode())
        resp = c.recv(4096)
        assert resp.split(b"\r\n")[0].endswith(b"101 Switching Protocols"), resp
        c.sendall(b"hello-trpc")
        assert c.recv(4096) == b"hello-trpc"
        c.close()
        # The upstream handshake must hit /trpc with the relay token stripped.
        first_line = _WSStub.last_request.split(b"\r\n")[0]
        assert first_line.startswith(b"GET /trpc"), first_line
        assert b"t=" not in first_line, first_line
    finally:
        srv.shutdown(); up.close()


def t_buttons_http_does_not_forward_relay_cookie():
    # The rc_console auth cookie must be scrubbed before forwarding upstream;
    # other cookies in the same header must be preserved.
    up = _stub_companion(); upurl = f"http://127.0.0.1:{up.server_address[1]}"
    srv = _serve(companion_url=upurl); port = srv.server_address[1]
    try:
        url = f"http://127.0.0.1:{port}/console/buttons/tablet?t=" + _tok("bob")
        req = urllib.request.Request(url)
        req.add_header("Cookie", "rc_console=secret; keep=1")
        with urllib.request.urlopen(req, timeout=5) as r:
            assert r.status == 200
        # The stub saw the Cookie header with keep=1 but NOT rc_console.
        received_cookie = _StubCompanion.last.get("cookie") or ""
        assert "rc_console" not in received_cookie, received_cookie
        assert "keep=1" in received_cookie, received_cookie
    finally:
        srv.shutdown(); up.shutdown()


def t_buttons_ws_does_not_forward_relay_cookie_and_carries_prefix():
    # The WS upgrade path must scrub rc_console and inject the sub-path prefix header.
    up = _ws_echo_stub(); upurl = f"http://127.0.0.1:{up.getsockname()[1]}"
    srv = _serve(companion_url=upurl); port = srv.server_address[1]
    try:
        c = _socket.create_connection(("127.0.0.1", port), timeout=5)
        req = ("GET /console/buttons/trpc?t=%s HTTP/1.1\r\n"
               "Host: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
               "Sec-WebSocket-Version: 13\r\n"
               "Cookie: rc_console=%s\r\n\r\n") % (_tok("bob"), _tok("bob"))
        c.sendall(req.encode())
        resp = c.recv(4096)
        assert resp.split(b"\r\n")[0].endswith(b"101 Switching Protocols"), resp
        c.close()
        # rc_console must not appear in the upstream handshake.
        assert b"rc_console" not in _WSStub.last_request, _WSStub.last_request[:400]
        # The prefix header must be present.
        assert b"Companion-custom-prefix: console/buttons" in _WSStub.last_request, \
            _WSStub.last_request[:400]
    finally:
        srv.shutdown(); up.close()


def t_console_launcher_has_buttons_wiring_for_director():
    srv = _serve(companion_url="http://127.0.0.1:1"); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console", _tok("bob"))   # director
        assert code == 200, (code, body)
        assert "/buttons/health" in body, body
        # The card lands on the /console/buttons wrapper (same tab; the wrapper embeds
        # Companion in an iframe), not directly on Companion's tablet/admin page.
        assert "RC_API('/buttons')" in body, body
        assert "/buttons/tablet" not in body, body
        assert "_blank" not in body, body
    finally:
        srv.shutdown()


def t_console_buttons_wrapper_page_director_only():
    # GET /console/buttons (exact) -> our wrapper HTML (back bar + iframe), director-gated.
    # /console/buttons/<rest> still proxies to Companion (covered elsewhere).
    srv = _serve(companion_url="http://127.0.0.1:1"); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/buttons", _tok("bob"))   # director
        assert code == 200, (code, body)
        assert "<iframe" in body, body
        assert "RC_API('/buttons/tablet')" in body, body   # iframe targets the proxied UI
        assert 'id="back"' in body, body                    # carries the back link
        # A commentator may not reach the buttons wrapper.
        code2, _ = _get(port, "/console/buttons", _tok("alice"))
        assert code2 == 403, code2
    finally:
        srv.shutdown()


def t_console_logo_served_any_auth():
    import tempfile
    # The minimal bytes that pass the signature and extension checks.
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as fh:
        fh.write(b"\x89PNG\r\n\x1a\n" + b"\x00" * 20)
        logo_path = fh.name
    try:
        srv = _serve(logo_path=logo_path); port = srv.server_address[1]
        try:
            # Any authenticated subject (alice = commentator) can GET /console/logo.
            url = f"http://127.0.0.1:{port}/console/logo?t=" + _tok("alice")
            with urllib.request.urlopen(url, timeout=5) as r:
                code = r.status
                body = r.read()
            assert code == 200, code
            assert len(body) > 0, "logo body was empty"
            # No token -> 401.
            code2, _ = _get(port, "/console/logo")
            assert code2 == 401, code2
        finally:
            srv.shutdown()
    finally:
        os.unlink(logo_path)


def t_console_logo_404_when_unset():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/logo", _tok("alice"))
        assert code == 404, (code, body)
    finally:
        srv.shutdown()


# Helpers for the OAuth endpoint tests.

class _CrewWithDiscord(_Crew):
    """Extends _Crew with a discord_map() that returns a fixed handle->name mapping."""
    def __init__(self, rows, discord):
        super().__init__(rows)
        self._discord = discord
    def discord_map(self):
        return dict(self._discord)


def _serve_oauth(discord_client_id="cid", discord_client_secret="sec"):
    rows = [("https://youtu.be/a", "Alice", "1", 2)]
    src = _FakeSource(_URLS8, rows)
    relay = m.Relay(src, [53001, 53002], LOGDIR)
    crew = _CrewWithDiscord(
        [("Alice", False, False), ("Bob", True, False)],
        {"alice_discord": "Alice"})
    SRC = os.path.join(ROOT, "src")
    handler = m.make_handler(
        relay, console_secret=SECRET, console_versions_path=None,
        chat_store=m.ChatStore(os.path.join(LOGDIR, "chat2.json")),
        crew_source=crew,
        panel_path=os.path.join(SRC, "director", "director-panel.html"),
        cockpit_page_path=os.path.join(SRC, "cockpit", "cockpit.html"),
        console_page_path=os.path.join(SRC, "console", "console.html"),
        discord_client_id=discord_client_id,
        discord_client_secret=discord_client_secret)
    srv = m.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, msg, headers, fp)


_NO_REDIRECT_OPENER = urllib.request.build_opener(_NoRedirect)


def _get_with_headers(port, path, extra_headers=None):
    """Like _get but supports arbitrary request headers and sends no auth token.
    It does not follow redirects, so the 302 Location is returned as-is."""
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(url)
    for k, v in (extra_headers or {}).items():
        req.add_header(k, v)
    try:
        with _NO_REDIRECT_OPENER.open(req, timeout=5) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


# OAuth endpoint tests.

def t_console_login_redirects_when_oauth_configured():
    srv = _serve_oauth(); port = srv.server_address[1]
    try:
        code, headers, _ = _get_with_headers(port, "/console/login",
                                             {"Host": "box.tail1.ts.net",
                                              "X-Forwarded-Proto": "https"})
        assert code == 302, code
        loc = headers.get("Location") or headers.get("location") or ""
        assert loc.startswith("https://discord.com/oauth2/authorize?"), loc
        assert "client_id=cid" in loc, loc
        assert "redirect_uri=https%3A%2F%2Fbox.tail1.ts.net%2Fconsole%2Foauth%2Fcallback" in loc, loc
    finally:
        srv.shutdown()


def t_console_login_404_when_oauth_unconfigured():
    srv = _serve_oauth(discord_client_id="", discord_client_secret="")
    port = srv.server_address[1]
    try:
        code, _h, _b = _get_with_headers(port, "/console/login",
                                          {"Host": "box.tail1.ts.net"})
        assert code == 404, code
    finally:
        srv.shutdown()


def t_oauth_callback_sets_cookie_on_crew_match():
    # The CSRF state cookie (rc_oauth_state) must carry the same nonce embedded in
    # the signed `state`, or the callback rejects it as a forged/expired login.
    import time as _t
    m._TEST_EXCHANGE = lambda code, redirect_uri: "alice_discord"
    try:
        srv = _serve_oauth(); port = srv.server_address[1]
        try:
            state = m.discord_oauth.sign_state(SECRET, "n1", int(_t.time()))
            code, headers, _ = _get_with_headers(
                port, f"/console/oauth/callback?code=abc&state={state}",
                {"Host": "box.tail1.ts.net", "X-Forwarded-Proto": "https",
                 "Cookie": "rc_oauth_state=n1"})
            assert code == 302, code
            loc = headers.get("Location") or headers.get("location") or ""
            assert loc.endswith("/console"), loc
            setc = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
            assert "rc_console=" in setc, setc
            assert "Path=/console" in setc, setc
            assert "HttpOnly" in setc, setc
            # Behind https the auth cookie must be marked Secure.
            assert "Secure" in setc, setc
        finally:
            srv.shutdown()
    finally:
        del m._TEST_EXCHANGE


def t_oauth_callback_bad_state_400():
    m._TEST_EXCHANGE = lambda code, redirect_uri: "alice_discord"
    try:
        srv = _serve_oauth(); port = srv.server_address[1]
        try:
            code, _h, _b = _get_with_headers(
                port, "/console/oauth/callback?code=abc&state=not.valid.sig",
                {"Host": "box.tail1.ts.net"})
            assert code == 400, code
        finally:
            srv.shutdown()
    finally:
        del m._TEST_EXCHANGE


def t_oauth_callback_csrf_cookie_mismatch_400():
    # A correctly-signed state but a missing/mismatched session cookie is the
    # login-CSRF case: the callback must reject with 400 BEFORE any token exchange.
    import time as _t
    called = []
    m._TEST_EXCHANGE = lambda code, redirect_uri: called.append(1) or "alice_discord"
    try:
        srv = _serve_oauth(); port = srv.server_address[1]
        try:
            state = m.discord_oauth.sign_state(SECRET, "n1", int(_t.time()))
            # No cookie at all.
            code, _h, _b = _get_with_headers(
                port, f"/console/oauth/callback?code=abc&state={state}",
                {"Host": "box.tail1.ts.net"})
            assert code == 400, code
            # Wrong nonce in the cookie.
            code2, _h2, _b2 = _get_with_headers(
                port, f"/console/oauth/callback?code=abc&state={state}",
                {"Host": "box.tail1.ts.net", "Cookie": "rc_oauth_state=WRONG"})
            assert code2 == 400, code2
            assert not called, "exchange must not run on a CSRF mismatch"
        finally:
            srv.shutdown()
    finally:
        del m._TEST_EXCHANGE


def t_oauth_callback_502_when_exchange_fails():
    # The token-exchange returning "" (Discord error) -> 502, no rc_console cookie.
    import time as _t
    m._TEST_EXCHANGE = lambda *_: ""
    try:
        srv = _serve_oauth(); port = srv.server_address[1]
        try:
            state = m.discord_oauth.sign_state(SECRET, "n1", int(_t.time()))
            code, headers, _b = _get_with_headers(
                port, f"/console/oauth/callback?code=abc&state={state}",
                {"Host": "box.tail1.ts.net", "Cookie": "rc_oauth_state=n1"})
            assert code == 502, code
            setc = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
            assert "rc_console=" not in setc, setc
        finally:
            srv.shutdown()
    finally:
        del m._TEST_EXCHANGE


def t_oauth_callback_no_crew_match_denies():
    import time as _t
    m._TEST_EXCHANGE = lambda code, redirect_uri: "ghost_user"
    try:
        srv = _serve_oauth(); port = srv.server_address[1]
        try:
            state = m.discord_oauth.sign_state(SECRET, "n1", int(_t.time()))
            code, headers, body = _get_with_headers(
                port, f"/console/oauth/callback?code=abc&state={state}",
                {"Host": "box.tail1.ts.net", "Cookie": "rc_oauth_state=n1"})
            assert code == 403, code
            assert b"crew" in body.lower() or b"not on the crew" in body.lower(), body
            setc = headers.get("Set-Cookie") or headers.get("set-cookie") or ""
            assert "rc_oauth_state=" in setc and "Max-Age=0" in setc, \
                f"403 should clear state cookie; got Set-Cookie: {setc!r}"
        finally:
            srv.shutdown()
    finally:
        del m._TEST_EXCHANGE


def t_console_root_auth_optional_with_oauth():
    # With OAuth configured and NO token cookie, GET /console serves the launcher
    # page (200) so an unauthenticated visitor sees the Login-with-Discord button.
    srv = _serve_oauth(); port = srv.server_address[1]
    try:
        code, _h, body = _get_with_headers(port, "/console",
                                           {"Host": "box.tail1.ts.net"})
        assert code == 200, code
        assert body, "launcher page should have a body"
    finally:
        srv.shutdown()


def t_console_cockpit_graphics_list_any_auth():
    # A commentator token reaches the graphics list over the /console mount.
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/cockpit/graphics", _tok("alice"))
        assert code == 200, (code, body)
        assert json.loads(body)["graphics"] == [], body   # no dir -> empty
    finally:
        srv.shutdown()


def t_console_cockpit_graphic_file_served_over_mount():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "Standings.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\nX")
        srv = _serve(graphics_dir=d)
        try:
            url = (f"http://127.0.0.1:{srv.server_address[1]}"
                   f"/console/cockpit/graphics/Standings.png?t=" + _tok("alice"))
            with urllib.request.urlopen(url, timeout=5) as r:
                code = r.status; body = r.read()
            assert code == 200 and body == b"\x89PNG\r\nX", (code, body)
        finally:
            srv.shutdown()


def t_status_league_includes_name():
    rows = [("https://youtu.be/a", "Alice", "1", 2)]
    src = _FakeSource(_URLS8, rows)
    relay = m.Relay(src, [53001, 53002], LOGDIR, league_name="IRO GTEC")
    assert relay.status()["league"]["name"] == "IRO GTEC"


def t_console_launcher_fetches_status_and_logo():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console", _tok("bob"))   # director
        assert code == 200, (code, body)
        assert "RC_API('/status')" in body, body
        assert "RC_API('/logo')" in body, body
    finally:
        srv.shutdown()


def t_console_status_strips_feed_urls_for_commentator():
    # Funnel-exposed /console/status must NOT leak the commentator feed stream
    # URLs (feeds[*].channel) to a commentator token, nor the POV url / Sheet id.
    srv = _serve(sheet_id="SHEET-XYZ"); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/status", _tok("alice"))   # commentator
        assert code == 200, (code, body)
        d = json.loads(body)
        assert d["feeds"]["A"]["stint"], d            # operational data kept
        assert "channel" not in d["feeds"]["A"], d    # stream URL stripped
        assert "name" in d["league"], d               # league name kept
        assert "sheet_id" not in d["league"], d       # sheet id stripped for commentator
    finally:
        srv.shutdown()


def t_console_status_keeps_sheet_id_and_feed_urls_for_director():
    srv = _serve(sheet_id="SHEET-XYZ"); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/status", _tok("bob"))     # director
        assert code == 200, (code, body)
        d = json.loads(body)
        # Feed stream URLs are kept for director and producer over the Funnel, the
        # same boundary as /schedule/data, because they power the Director-Panel
        # Preview button. Every other role has them stripped. (#493)
        assert d["feeds"]["A"]["channel"] == "https://www.youtube.com/watch?v=stint1", d
        assert d["league"]["sheet_id"] == "SHEET-XYZ", d  # director keeps sheet id
    finally:
        srv.shutdown()


def t_console_schedule_data_is_director_only():
    # /schedule/data + /qualifying/data return per-stint stream URLs, so over the
    # Funnel a commentator must NOT reach them (sibling of the /status leak).
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/schedule/data", _tok("alice"))[0] == 403   # commentator
        assert _get(port, "/console/qualifying/data", _tok("alice"))[0] == 403
        assert _get(port, "/console/schedule/data", _tok("bob"))[0] == 200      # director
    finally:
        srv.shutdown()


def t_tailnet_status_is_unredacted():
    # The plain tailnet /status never passes the /console gate and keeps the full
    # payload including feed stream URLs, because the tailnet is the boundary.
    srv = _serve(sheet_id="SHEET-XYZ"); port = srv.server_address[1]
    try:
        code, body = _get(port, "/status")                # no /console, no token
        assert code == 200, (code, body)
        d = json.loads(body)
        assert d["feeds"]["A"]["channel"], d              # full feed URL present
        assert d["league"]["sheet_id"] == "SHEET-XYZ", d
    finally:
        srv.shutdown()


def t_console_health_monitor_page_any_authenticated():
    srv = _serve(); port = srv.server_address[1]
    try:
        # alice is a commentator, bob a director and dave race_control; all may view.
        for who in ("alice", "bob", "dave"):
            code, body = _get(port, "/console/health-monitor", _tok(who))
            assert code == 200, (who, code)
            assert 'window.RC_API_BASE = "/console"' in body or '__RC_API_BASE__' not in body
        # No token -> 401.
        assert _get(port, "/console/health-monitor", None)[0] in (401, 404)
    finally:
        srv.shutdown()


def t_console_health_monitor_data_shape_and_redaction():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/console/health-monitor/data", _tok("alice"))
        assert code == 200, (code, body)
        blob = json.loads(body)
        for key in ("now", "current", "bands", "incidents", "series"):
            assert key in blob, key
        serialised = json.dumps(blob)
        assert "youtu" not in serialised and "watch?v=" not in serialised   # redaction
    finally:
        srv.shutdown()


def t_health_monitor_names_the_mode_the_panel_set_in_solo_too():
    srv = _serve(solo=True); port = srv.server_address[1]
    try:
        for mode in ("race", "qualifying"):
            srv.relay.mode = mode
            _code, body = _get(port, "/health-monitor/data")
            assert json.loads(body)["current"]["mode"] == mode, f"solo in {mode}: {body[:200]}"
    finally:
        srv.shutdown()


def t_console_health_monitor_never_shows_the_obs_note():
    srv = _serve(); port = srv.server_address[1]
    srv.relay.obs_reachable, srv.relay.obs_note = False, "ConnectionRefusedError: obs-host.example:4455"
    try:
        for who in ("alice", "dave", "bob"):
            code, body = _get(port, "/console/health-monitor/data", _tok(who))
            assert code == 200, (who, code)
            assert json.loads(body)["current"]["obs"] == {"reachable": False}, \
                ("the Funnel health data must not name the WebSocket host", who, body)
        code, body = _get(port, "/health-monitor/data")
        assert "note" in json.loads(body)["current"]["obs"], "the tailnet view keeps the note"
    finally:
        srv.shutdown()


def t_takeover_health_requires_step_up_secret():
    srv = _serve(); port = srv.server_address[1]
    try:
        # carol=producer; without the secret header -> step-up (403/401).
        assert _get(port, "/console/takeover/health", _tok("carol"))[0] in (401, 403)
        code, body = _get(port, "/console/takeover/health", _tok("carol"),
                          headers={"X-Console-Secret": SECRET})
        assert code == 200, (code, body)
        # A possibly empty JSON-Lines body in which every non-empty line parses.
        for line in body.splitlines():
            if line.strip():
                json.loads(line)
    finally:
        srv.shutdown()


def t_health_monitor_assets_served():
    srv = _serve(); port = srv.server_address[1]
    try:
        code, body = _get(port, "/health-monitor/assets/uPlot.min.css", None)
        assert code == 200 and body.strip(), code
        # Path traversal is refused (multi-segment and a bare dot-dot segment).
        assert _get(port, "/health-monitor/assets/../../racecast.py", None)[0] in (400, 404)
        assert _get(port, "/health-monitor/assets/..", None)[0] in (400, 404)
    finally:
        srv.shutdown()


def t_console_obs_split_audio_resolves_on_air_feed():
    # SPLIT audio must resolve the actual on-air feed server-side; a hardcoded
    # "unmute A, mute B" silences the live commentator whenever B is on air.
    # Force live_feed() to "B" and assert B is unmuted while A and the Discord
    # bus are muted. (#534)
    srv = _serve(); port = srv.server_address[1]
    calls = []

    class _FakeObs:
        def set_input_mute(self, name, muted):
            calls.append((name, muted)); return True, ""

    orig_obs, m._obs_ws = m._obs_ws, _FakeObs()
    orig_live_feed = m.Relay.live_feed
    m.Relay.live_feed = lambda self: "B"
    try:
        code, body = _post(port, "/console/obs/split-audio", _tok("bob"))
        assert code == 200, (code, body)
        data = json.loads(body)
        assert data["live"] == "B", data
        assert ("Feed B", False) in calls, calls          # on-air unmuted
        assert ("Feed A", True) in calls, calls           # off-air muted
        assert ("Discord Audio Capture", True) in calls, calls
    finally:
        m._obs_ws = orig_obs
        m.Relay.live_feed = orig_live_feed
        srv.shutdown()


def t_obs_split_audio_get_route_for_companion():
    # The Companion "Split Scene" button hits the ungated tailnet-root GET route,
    # like /obs/flag. Same handler, so with B on air B is unmuted and A and
    # Discord are muted. (#534)
    srv = _serve(); port = srv.server_address[1]
    calls = []

    class _FakeObs:
        def set_input_mute(self, name, muted):
            calls.append((name, muted)); return True, ""

    orig_obs, m._obs_ws = m._obs_ws, _FakeObs()
    orig_live_feed = m.Relay.live_feed
    m.Relay.live_feed = lambda self: "B"
    try:
        code, body = _get(port, "/obs/split-audio")       # root path, no token
        assert code == 200, (code, body)
        data = json.loads(body)
        assert data["live"] == "B", data
        assert ("Feed B", False) in calls, calls
        assert ("Feed A", True) in calls, calls
        assert ("Discord Audio Capture", True) in calls, calls
    finally:
        m._obs_ws = orig_obs
        m.Relay.live_feed = orig_live_feed
        srv.shutdown()


class _SplitFakeObs:
    """Records the per-verb calls /obs/split makes. Swapped in for the real
    obs_ws module, because a developer machine may run a real OBS on 4455 that a
    test must not drive."""

    def __init__(self):
        self.calls = []

    def set_scene_item_enabled(self, scene, source, enabled):
        self.calls.append(("item", scene, source, enabled)); return True, ""

    def set_input_mute(self, name, muted):
        self.calls.append(("mute", name, muted)); return True, ""


def _split_with_b_on_air(fire):
    srv = _serve(); port = srv.server_address[1]
    fake = _SplitFakeObs()
    orig_obs, m._obs_ws = m._obs_ws, fake
    orig_live_feed = m.Relay.live_feed
    m.Relay.live_feed = lambda self: "B"
    try:
        code, body = fire(port)
        return code, body, fake.calls
    finally:
        m._obs_ws = orig_obs
        m.Relay.live_feed = orig_live_feed
        srv.shutdown()


def _assert_split_b_on_air(code, body, calls):
    assert code == 200, (code, body)
    data = json.loads(body)
    assert data["live"] == "B" and data["unmute"] == ["Feed B"], data
    assert ("item", "Splitscreen", "Feed A", True) in calls, calls
    assert ("item", "Splitscreen", "Feed B", True) in calls, calls
    assert ("mute", "Feed B", False) in calls, calls       # on-air commentator stays live
    assert ("mute", "Feed B", True) not in calls, calls
    assert ("mute", "Feed A", True) in calls, calls
    assert ("mute", "Discord Audio Capture", True) in calls, calls


def t_console_obs_split_resolves_on_air_feed():
    # The director panel's SPLIT goes through /console and is director-gated. (#591)
    _assert_split_b_on_air(*_split_with_b_on_air(
        lambda port: _post(port, "/console/obs/split", _tok("bob"))))


def t_console_obs_split_forbidden_for_commentator():
    code, _body, calls = _split_with_b_on_air(
        lambda port: _post(port, "/console/obs/split", _tok("alice")))
    assert code == 403 and calls == [], (code, calls)


def t_obs_split_get_route_for_companion():
    # The Companion SPLIT button hits the tailnet-root GET route with no token. (#591)
    _assert_split_b_on_air(*_split_with_b_on_air(lambda port: _get(port, "/obs/split")))


class _GraphicFakeObs(_SplitFakeObs):
    def read_obs_state(self, sources, inputs):
        return {"sources": [{"scene": sc, "source": src, "enabled": True}
                            for sc, src in sources]}, ""


def _graphic_call(fire):
    srv = _serve(); port = srv.server_address[1]
    fake = _GraphicFakeObs()
    orig_obs, m._obs_ws = m._obs_ws, fake
    try:
        code, body = fire(port)
        return code, body, fake.calls
    finally:
        m._obs_ws = orig_obs
        srv.shutdown()


def t_obs_graphic_get_route_for_companion():
    # Companion's graphic buttons name only the source; an endurance relay picks
    # Stint and a toggle inverts what OBS reports. (#706)
    code, body, calls = _graphic_call(
        lambda port: _get(port, "/obs/graphic/toggle/Weekend%20Info"))
    assert code == 200, (code, body)
    assert json.loads(body) == {"ok": True, "scene": "Stint", "source": "Weekend Info",
                                "enabled": False}, body
    assert calls == [("item", "Stint", "Weekend Info", False)], calls


def t_obs_graphic_rejects_a_source_outside_the_graphics():
    code, body, calls = _graphic_call(lambda port: _get(port, "/obs/graphic/show/Feed%20A"))
    assert code == 400 and "unknown graphic" in json.loads(body)["error"], (code, body)
    assert calls == [], calls


def t_console_obs_graphic_is_director_gated():
    code, _body, calls = _graphic_call(
        lambda port: _get(port, "/console/obs/graphic/show/Standings", _tok("alice")))
    assert code == 403 and calls == [], (code, calls)
    code, body, calls = _graphic_call(
        lambda port: _get(port, "/console/obs/graphic/show/Standings", _tok("bob")))
    assert code == 200 and calls == [("item", "Stint", "Standings", True)], (code, body, calls)


def t_tests_never_reach_a_real_obs():
    # The relay routes a call through its persistent OBS connections only when
    # `_obs_ws` exposes route_kind; NoObs must not, and the real connect functions
    # must be tripped, so no test here can open a session to the machine's OBS.
    assert getattr(m._obs_ws, "route_kind", None) is None
    assert _obs_guard.is_tripped()
    assert m._OBS_WS_MODULE is _obs_guard._real          # one obs_ws module object
    # and a relay built here really takes the no-OBS path end to end
    srv = _serve(); port = srv.server_address[1]
    try:
        assert _get(port, "/console/status", _tok("bob"))[0] == 200
    finally:
        srv.shutdown()


def t_zz_no_test_reached_a_real_obs():
    # Sorted last: after every other test in this file has run, not one of them
    # may have attempted a real OBS connection (even one a helper swallowed).
    assert _obs_guard.CALLS == [], _obs_guard.CALLS[:3]


def t_rejected_post_is_answered_not_reset():
    # A /console POST the gate rejects (401/403) must still reach the client.
    # Answering without reading the body leaves unread bytes on the socket, and on
    # Windows closing it then sends a reset: the client saw "connection aborted"
    # (WinError 10053) instead of the 403, intermittently and more under load.
    # The race is narrow on Linux/macOS, so this guards the regression chiefly on
    # the Windows CI job.
    import http.client
    srv = _serve(); port = srv.server_address[1]
    body = json.dumps({"scene": "Stint", "pad": "x" * 60000}).encode()
    try:
        for token, want in ((None, 401), (_tok("alice"), 403)) * 10:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            try:
                path = "/console/obs/scene" + ("?t=" + token if token else "")
                conn.request("POST", path, body=body,
                             headers={"Content-Type": "application/json"})
                resp = conn.getresponse()
                assert resp.status == want, (resp.status, want)
                resp.read()
            finally:
                conn.close()
    finally:
        srv.shutdown()


def t_proxied_post_body_is_not_read_twice():
    # The gate also returns after serving a route itself: the Companion proxy under
    # /console/buttons reads the body to forward it. Draining it again would block
    # on bytes that never come and leave the connection open.
    import socket
    srv = _serve(companion_url="http://127.0.0.1:1"); port = srv.server_address[1]
    body = b'{"x": 1}'
    req = ("POST /console/buttons/api/x?t=%s HTTP/1.0\r\nHost: 127.0.0.1\r\n"
           "Content-Type: application/json\r\nContent-Length: %d\r\n\r\n"
           % (_tok("bob"), len(body))).encode() + body
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(req)
            sock.settimeout(3)
            data = b""
            while True:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    raise AssertionError(
                        "server kept the connection open: " + repr(data[:80])) from None
                if not chunk:
                    break                     # EOF: the handler finished and closed
                data += chunk
        assert data.startswith(b"HTTP/1."), data[:80]
    finally:
        srv.shutdown()


class _TakeFakeObs(_SplitFakeObs):
    """OBS with a fixed program scene; every scene item reports hidden."""

    def __init__(self, scene="Stint", visible=()):
        super().__init__()
        self.scene = scene
        self.visible = set(visible)

    def read_obs_state(self, sources, inputs):
        return {"scene": self.scene, "sources": [
            {"scene": sc, "source": src, "enabled": src in self.visible}
            for sc, src in sources]}, ""


def _take_call(fire, mode="direct", scene="Stint", visible=(), solo=False,
               graphics_dir=None):
    flags = []
    store = m.flag_graphic.FlagGraphicStore(
        os.path.join(tempfile.mkdtemp(), "flag.json"),
        apply_fn=lambda sc, src, on: flags.append((sc, src, on)) or (True, ""),
        graphics_dir=graphics_dir)
    srv = _serve(graphics_take=mode, flag_graphic_store=store, solo=solo)
    port = srv.server_address[1]
    fake = _TakeFakeObs(scene, visible)
    orig_obs, m._obs_ws = m._obs_ws, fake
    try:
        res = fire(port)
        return types.SimpleNamespace(res=res, calls=fake.calls, store=store, flags=flags)
    finally:
        m._obs_ws = orig_obs
        srv.shutdown()


def _take(port, who, source, on=True):
    return _post(port, "/console/cockpit/graphic-takes", _tok(who),
                 body={"source": source, "on": on})


def t_graphic_takes_off_by_default():
    t = _take_call(lambda p: _take(p, "alice", "Standings"),
                   mode="off")
    code, body = t.res
    calls = t.calls
    assert code == 403 and calls == [], (code, body, calls)


def t_graphic_takes_view_lists_rights_per_role():
    t = _take_call(
        lambda p: _get(p, "/console/cockpit/graphic-takes", _tok("alice")))
    code, body = t.res
    assert code == 200, (code, body)
    data = json.loads(body)
    assert data["mode"] == "direct" and data["program_scene"] == "Stint", data
    rights = {g["source"]: g["can_take"] for g in data["graphics"]}
    assert rights["Standings"] is True and rights["Flag Yellow"] is False, rights
    assert "Standby Cover" not in rights, "the RED FLAG cover stays director-only"


def t_commentator_takes_a_graphic():
    t = _take_call(lambda p: _take(p, "alice", "Standings"))
    code, body = t.res
    calls = t.calls
    assert code == 200, (code, body)
    assert calls == [("item", "Stint", "Standings", True)], calls


def t_take_posts_a_crew_chat_line():
    def fire(p):
        _take(p, "alice", "Standings")
        return _get(p, "/console/cockpit/chat/data", _tok("alice"))
    t = _take_call(fire)
    code, body = t.res
    texts = [msg["text"] for msg in json.loads(body)["messages"]]
    assert "Alice put Standings on air" in texts, texts


def t_take_is_refused_while_its_scene_is_off_air():
    t = _take_call(lambda p: _take(p, "alice", "Standings"),
                   scene="Splitscreen")
    code, body = t.res
    calls = t.calls
    assert code == 409 and calls == [], (code, body, calls)


def t_commentator_cannot_set_a_flag():
    t = _take_call(lambda p: _take(p, "alice", "Flag Yellow"))
    code, body = t.res
    store = t.store
    assert code == 403 and store.get() == "", (code, body)


def t_race_control_sets_a_flag_through_the_flag_store():
    t = _take_call(lambda p: _take(p, "dave", "Flag Yellow"))
    code, body = t.res
    store = t.store
    flags = t.flags
    assert code == 200, (code, body)
    assert store.get() == "yellow", store.get()
    assert ("Stint", "Flag Yellow", True) in flags, flags


def _flag_graphics_dir(*linked):
    """A graphics dir where only the flags in *linked* carry a real PNG."""
    d = tempfile.mkdtemp()
    with open(m.placeholders.graphic_placeholder_path(), "rb") as fh:
        blank = fh.read()
    for key, source in m.flag_graphic.FLAG_GRAPHIC_SOURCES.items():
        with open(os.path.join(d, source + ".png"), "wb") as fh:
            fh.write(b"\x89PNG real" if key in linked else blank)
    return d


def t_flag_takes_list_only_the_flags_the_sheet_links():
    t = _take_call(lambda p: _get(p, "/console/cockpit/graphic-takes", _tok("dave")),
                   graphics_dir=_flag_graphics_dir("yellow", "checkered"))
    code, body = t.res
    assert code == 200, (code, body)
    flags = [g["source"] for g in json.loads(body)["graphics"] if g["group"] == "flag"]
    assert flags == ["Flag Yellow", "Flag Checkered"], flags


def t_unlinked_flag_is_not_takeable():
    t = _take_call(lambda p: _take(p, "dave", "Flag Red"),
                   graphics_dir=_flag_graphics_dir("yellow"))
    code, body = t.res
    assert code == 404 and t.store.get() == "" and t.flags == [], (code, body)


def t_obs_flag_data_lists_the_available_flags():
    t = _take_call(lambda p: _get(p, "/console/obs/flag/data", _tok("bob")),
                   graphics_dir=_flag_graphics_dir("checkered"))
    code, body = t.res
    assert code == 200, (code, body)
    assert json.loads(body) == {"active": "", "available": [
        {"key": "checkered", "source": "Flag Checkered"}]}, body


def t_graphic_takes_are_rate_limited():
    def fire(p):
        _take(p, "alice", "Standings")
        return _take(p, "alice", "Schedule")
    t = _take_call(fire)
    code, body = t.res
    assert code == 429, (code, body)


def t_unknown_graphic_is_not_takeable():
    t = _take_call(lambda p: _take(p, "alice", "Standby Cover"))
    code, body = t.res
    calls = t.calls
    assert code == 404 and calls == [], (code, body, calls)


def t_obs_graphics_lists_every_graphic_for_the_director():
    t = _take_call(
        lambda p: _get(p, "/console/obs/graphics", _tok("bob")))
    code, body = t.res
    assert code == 200, (code, body)
    sources = {g["source"] for g in json.loads(body)["graphics"]}
    assert {"Standings", "Flag Red", "Post Race Interviews"} <= sources, sources
    t = _take_call(
        lambda p: _get(p, "/console/obs/graphics", _tok("alice")))
    code = t.res[0]
    assert code == 403, code


class _CountingTakeObs(_TakeFakeObs):
    def __init__(self):
        super().__init__()
        self.reads = 0

    def read_obs_state(self, sources, inputs):
        self.reads += 1
        return super().read_obs_state(sources, inputs)


def t_graphic_takes_view_shares_one_obs_read_between_polls():
    srv = _serve(graphics_take="direct"); port = srv.server_address[1]
    fake = _CountingTakeObs()
    orig_obs, m._obs_ws = m._obs_ws, fake
    try:
        for who in ("alice", "dave", "alice"):
            assert _get(port, "/console/cockpit/graphic-takes", _tok(who))[0] == 200
        assert fake.reads == 1, f"three polls within the window read OBS {fake.reads} times"
        _take(port, "alice", "Standings")
        reads = fake.reads
        _get(port, "/console/cockpit/graphic-takes", _tok("alice"))
        assert fake.reads == reads + 1, "a take must drop the cached state"
    finally:
        m._obs_ws = orig_obs
        srv.shutdown()

def _chat_texts(port):
    code, body = _get(port, "/console/cockpit/chat/data", _tok("alice"))
    return [msg["text"] for msg in json.loads(body)["messages"]]


def t_hide_takes_a_visible_graphic_off_air():
    def fire(p):
        return _take(p, "alice", "Standings", on=False), _chat_texts(p)
    t = _take_call(fire, visible={"Standings"})
    (code, body), texts = t.res
    calls = t.calls
    assert code == 200, (code, body)
    assert calls == [("item", "Stint", "Standings", False)], calls
    assert "Alice took Standings off air" in texts, texts


def t_hiding_a_hidden_graphic_posts_nothing():
    def fire(p):
        before = _chat_texts(p)
        return _take(p, "alice", "Standings", on=False), before, _chat_texts(p)
    t = _take_call(fire)
    (code, body), before, after = t.res
    calls = t.calls
    assert code == 200 and json.loads(body)["changed"] is False, (code, body)
    assert calls == [] and after == before, (calls, after[len(before):])


def t_solo_takes_land_in_program():
    t = _take_call(lambda p: _take(p, "alice", "Standings"),
                   scene="Program", solo=True)
    code, body = t.res
    calls = t.calls
    assert code == 200, (code, body)
    assert calls == [("item", "Program", "Standings", True)], calls


def t_crew_pages_carry_the_shared_frame():
    srv = _serve(); port = srv.server_address[1]
    try:
        for path, who in (("/console/cockpit", "alice"), ("/console/race-control", "dave"),
                          ("/cockpit", "alice")):
            code, body = _get(port, path, _tok(who))
            assert code == 200, (path, code)
            assert "__CREW_FRAME__" not in body, f"{path} still has the placeholder"
            assert 'id="crewTabs"' in body and "function crewSelectTab" in body, path
            assert "/cockpit/graphic-takes" in body, f"{path} lacks the graphic card"
            assert "function loadGraphics" not in body, f"{path} keeps its own graphics list"
    finally:
        srv.shutdown()



def _ask(port, who, source):
    return _post(port, "/console/cockpit/graphic-takes/request", _tok(who),
                 body={"source": source})


def _queue(port):
    code, body = _get(port, "/obs/graphics/requests")
    assert code == 200, (code, body)
    return json.loads(body)


def _answer(port, rid, action):
    return _post(port, f"/obs/graphics/request/{rid}", body={"action": action})


def _own_requests(port, who):
    code, body = _get(port, "/console/cockpit/graphic-takes", _tok(who))
    return {g["source"]: g.get("request") for g in json.loads(body)["graphics"]}


def t_request_mode_queues_a_request_for_the_director():
    def fire(p):
        return _ask(p, "alice", "Standings"), _queue(p), _chat_texts(p)
    t = _take_call(fire, mode="request")
    (code, body), queue, texts = t.res
    assert code == 200 and t.calls == [], (code, body, t.calls)
    assert [(r["source"], r["by"]) for r in queue["requests"]] == [("Standings", ["Alice"])], queue
    assert "Alice asked for Standings" in texts, texts


def t_request_mode_shows_request_rights_to_the_crew():
    t = _take_call(lambda p: _get(p, "/console/cockpit/graphic-takes", _tok("alice")),
                   mode="request")
    data = json.loads(t.res[1])
    standings = next(g for g in data["graphics"] if g["source"] == "Standings")
    assert data["mode"] == "request", data["mode"]
    assert standings["can_take"] is False and standings["can_request"] is True, standings


def t_request_is_refused_outside_request_mode():
    for mode in ("direct", "off"):
        t = _take_call(lambda p: _ask(p, "alice", "Standings"), mode=mode)
        assert t.res[0] == 403, (mode, t.res)


def t_flags_are_never_requested():
    t = _take_call(lambda p: _ask(p, "dave", "Flag Yellow"), mode="request")
    assert t.res[0] == 403, t.res


def t_race_control_sets_a_flag_directly_in_request_mode():
    t = _take_call(lambda p: _take(p, "dave", "Flag Yellow"), mode="request")
    assert t.res[0] == 200 and t.store.get() == "yellow", (t.res, t.store.get())


def t_a_request_may_be_sent_while_its_scene_is_off_air():
    t = _take_call(lambda p: _ask(p, "alice", "Standings"), mode="request",
                   scene="Splitscreen")
    assert t.res[0] == 200, t.res


def t_director_takes_a_request_in_the_requesters_name():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        return _answer(p, rid, "take"), _queue(p), _chat_texts(p), _own_requests(p, "alice")
    t = _take_call(fire, mode="request")
    (code, body), queue, texts, own = t.res
    assert code == 200, (code, body)
    assert t.calls == [("item", "Stint", "Standings", True)], t.calls
    assert queue["requests"] == [], queue
    assert "Alice put Standings on air" in texts, texts
    assert own["Standings"] == "taken", own


def t_a_request_taken_off_air_stays_queued():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        return _answer(p, rid, "take"), _queue(p)
    t = _take_call(fire, mode="request", scene="Splitscreen")
    (code, body), queue = t.res
    assert code == 409 and t.calls == [], (code, body, t.calls)
    assert [r["source"] for r in queue["requests"]] == ["Standings"], \
        "the director retries after the scene switch"


def t_director_declines_a_request():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        return _answer(p, rid, "decline"), _chat_texts(p), _own_requests(p, "alice")
    t = _take_call(fire, mode="request")
    (code, body), texts, own = t.res
    assert code == 200 and t.calls == [], (code, body, t.calls)
    assert "Director declined Standings" in texts, texts
    assert own["Standings"] == "declined", own


def t_an_answered_request_cannot_be_answered_again():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        _answer(p, rid, "decline")
        return _answer(p, rid, "take")
    t = _take_call(fire, mode="request")
    assert t.res[0] == 404 and t.calls == [], (t.res, t.calls)


def t_crew_hides_its_own_take_in_request_mode():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        _answer(p, rid, "take")
        m._obs_ws.visible.add("Standings")
        return _take(p, "dave", "Standings", on=False)
    t = _take_call(fire, mode="request")
    assert t.res[0] == 200, t.res
    assert t.calls[-1] == ("item", "Stint", "Standings", False), t.calls


def t_crew_cannot_hide_a_director_graphic_in_request_mode():
    t = _take_call(lambda p: _take(p, "alice", "Standings", on=False), mode="request",
                   visible={"Standings"})
    assert t.res[0] == 403 and t.calls == [], (t.res, t.calls)


def t_director_overrides_the_mode_per_role():
    def fire(p):
        _ask(p, "alice", "Standings")
        res = _post(p, "/obs/graphics/mode", body={"role": "commentator", "mode": "direct"})
        alice = _get(p, "/console/cockpit/graphic-takes", _tok("alice"))[1]
        return res, _queue(p), json.loads(alice), _take(p, "dave", "Standings")
    t = _take_call(fire, mode="request")
    (code, body), queue, alice, dave = t.res
    assert code == 200, (code, body)
    assert queue["modes"] == {"commentator": "direct", "race_control": "request"}, queue
    assert queue["league_mode"] == "request", queue
    assert queue["requests"] == [], "a mode switch drops the open requests"
    assert alice["mode"] == "direct", alice["mode"]
    assert next(g for g in alice["graphics"] if g["source"] == "Schedule")["can_take"] is True
    assert dave[0] == 403, "race control is still in request mode"


def t_mode_override_rejects_unknown_values():
    def fire(p):
        return (_post(p, "/obs/graphics/mode", body={"role": "director", "mode": "direct"}),
                _post(p, "/obs/graphics/mode", body={"role": "commentator", "mode": "x"}))
    t = _take_call(fire, mode="off")
    assert [r[0] for r in t.res] == [400, 400], t.res


def t_a_director_toggle_ends_the_crews_hide_right():
    def fire(p):
        rid = json.loads(_ask(p, "alice", "Standings")[1])["id"]
        _answer(p, rid, "take")
        _post(p, "/obs/source", body={"scene": "Stint", "source": "Standings", "on": True})
        m._obs_ws.visible.add("Standings")
        return _take(p, "dave", "Standings", on=False)
    t = _take_call(fire, mode="request")
    assert t.res[0] == 403, t.res


def t_request_queue_reports_the_time_left():
    def fire(p):
        _ask(p, "alice", "Standings")
        return _queue(p)
    t = _take_call(fire, mode="request")
    left = t.res["requests"][0]["left_s"]
    assert 55 <= left <= 60, left


def t_request_routes_are_director_only_under_console():
    def fire(p):
        return [(_get(p, "/console/obs/graphics/requests", _tok(who))[0],
                 _post(p, "/console/obs/graphics/mode", _tok(who),
                       body={"role": "commentator", "mode": "direct"})[0],
                 _post(p, "/console/obs/graphics/request/1", _tok(who),
                       body={"action": "take"})[0])
                for who in ("alice", "dave")]
    t = _take_call(fire, mode="request")
    assert t.res == [(403, 403, 403), (403, 403, 403)], t.res


def t_obs_graphics_carries_the_panel_catalog():
    # The tailnet /panel has no token; the root route serves the catalog to it.
    t = _take_call(lambda p: _get(p, "/obs/graphics"))
    code, body = t.res
    assert code == 200, (code, body)
    panel = json.loads(body)["panel"]
    assert panel["graphicsGrid"][0]["label"] == "STARTING GRID", panel["graphicsGrid"][0]
    assert panel["graphics"][0] == {"label": "HUD", "scene": "Stint", "source": "Stint HUD"}

def t_console_status_keeps_obs_and_feed_errors_from_non_directors():
    full = {"obs": {"reachable": False, "note": "connect 127.0.0.1:4455 refused"},
            "feeds": {"A": {"channel": "https://youtu.be/x", "last_error": "HTTP 403 for https://x"}}}
    crew = m.redact_console_status(full, ["commentator"])
    assert crew["obs"] == {"reachable": False}, "the OBS note can name the WebSocket host"
    assert "last_error" not in crew["feeds"]["A"], "a feed error can carry its stream URL"
    director = m.redact_console_status(full, ["director"])
    assert director["obs"]["note"] and director["feeds"]["A"]["last_error"]


def t_the_radio_routes_need_a_sign_in_and_no_role():
    cp = m.console_policy
    for seg, method in ((["driver-radio"], "GET"), (["driver-radio", "request"], "POST")):
        assert cp.decide(set(), seg, method) == cp.ALLOW, \
            "the profile's opt-in gates the radio, no Crew role does"
    assert cp.decide({"director"}, ["driver-radio", "nope"], "GET") == cp.NOT_FOUND



def _frame_headers(port, path):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
            h = r.headers
    except urllib.error.HTTPError as e:
        h = e.headers
    return h.get("X-Frame-Options"), " ".join(h.get_all("Content-Security-Policy") or [])


def t_no_foreign_page_can_frame_a_relay_answer():
    srv = _serve()
    try:
        port = srv.server_address[1]
        for path in ("/panel", "/status", "/console/race-control", "/hud", "/no-such-page"):
            xfo, csp = _frame_headers(port, path)
            assert xfo == "SAMEORIGIN" and "frame-ancestors 'self'" in csp, (path, xfo, csp)
    finally:
        srv.shutdown()


def t_a_request_that_stops_sending_its_body_is_closed():
    saved = m.REQUEST_READ_S
    m.REQUEST_READ_S = 0.5
    srv = _serve()
    try:
        port = srv.server_address[1]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(b"POST /cue HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
                      b"Content-Length: 100\r\n\r\n{" % port)
            began = time.monotonic()
            while _recv(s):
                pass
            assert time.monotonic() - began < 3, "the relay waits for a missing body no longer than its deadline"
    finally:
        m.REQUEST_READ_S = saved
        srv.shutdown()


def t_connections_past_the_cap_are_closed_at_once():
    hold = threading.Event()

    class Slow(m.BaseHTTPRequestHandler):
        def do_GET(self):
            hold.wait(10)
            self.send_response(204)
            self.end_headers()

        def log_message(self, *_a):
            pass

    saved = m.QuietThreadingHTTPServer.max_connections
    m.QuietThreadingHTTPServer.max_connections = 2
    srv = m.QuietThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    socks = []
    try:
        port = srv.server_address[1]
        for _ in range(2):
            s = socket.create_connection(("127.0.0.1", port), timeout=5)
            s.sendall(b"GET / HTTP/1.0\r\n\r\n")
            socks.append(s)
        time.sleep(0.3)
        extra = socket.create_connection(("127.0.0.1", port), timeout=5)
        socks.append(extra)
        extra.sendall(b"GET / HTTP/1.0\r\n\r\n")
        assert _recv(extra) == b"", "a connection past the cap is closed without an answer"
        hold.set()
        time.sleep(0.3)
        again = socket.create_connection(("127.0.0.1", port), timeout=5)
        socks.append(again)
        again.sendall(b"GET / HTTP/1.0\r\n\r\n")
        assert again.recv(4096).startswith(b"HTTP/1.0 204"), "a freed slot takes the next connection"
    finally:
        hold.set()
        m.QuietThreadingHTTPServer.max_connections = saved
        for s in socks:
            s.close()
        srv.shutdown()


BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


def t_a_browser_get_without_any_origin_triggers_no_relay_action():
    srv = _serve()
    try:
        port = srv.server_address[1]
        code, _ = _get(port, "/pov/show", headers={"User-Agent": BROWSER_UA})
        assert code == 403 and not srv.relay.pov_shown, "a foreign page's image request must not show the POV"
        code, _ = _get(port, "/status", headers={"User-Agent": BROWSER_UA})
        assert code == 200, "the status page stays readable from a browser's address bar"
        code, _ = _get(port, "/status", headers={"User-Agent": BROWSER_UA, "Host": "rebound.example"})
        assert code == 403, "a rebound name still cannot read the status"
        for headers in ({"User-Agent": BROWSER_UA, "Sec-Fetch-Site": "none"},
                        {"User-Agent": BROWSER_UA, "Referer": f"http://127.0.0.1:{port}/panel"},
                        {"User-Agent": "got (https://github.com/sindresorhus/got)"},
                        {"User-Agent": "node"}):
            code, _ = _get(port, "/pov/hide", headers=headers)
            assert code != 403, f"the panel, the address bar and Companion keep working: {headers}"
    finally:
        srv.shutdown()


OLD_SAFARI_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 15_7 like Mac OS X) AppleWebKit/605.1.15 Version/15.6 Mobile Safari/604.1"


def t_an_old_browser_reads_the_timing_and_invite_data_of_a_no_referrer_page():
    srv = _serve()
    try:
        port = srv.server_address[1]
        for path in ("/console/timing/data?l=x", "/console/timing/brand/a?l=x", "/console/drive/status?i=x",
                     "/console/drive/data?i=x", "/console/drive/sender.py?i=x"):
            code, body = _get(port, path, headers={"User-Agent": OLD_SAFARI_UA})
            assert "Cross-origin" not in body, \
                f"a browser without Sec-Fetch headers reads {path}, which its own link authorizes: {code} {body}"
        code, body = _get(port, "/pov/show", headers={"User-Agent": OLD_SAFARI_UA})
        assert code == 403 and not srv.relay.pov_shown, "a relay action stays refused"
    finally:
        srv.shutdown()


def t_a_body_that_trickles_in_is_closed_at_the_request_deadline():
    saved = m.REQUEST_READ_S, m.REQUEST_DEADLINE_S
    m.REQUEST_READ_S, m.REQUEST_DEADLINE_S = 0.6, 1.0
    srv = _serve()
    try:
        port = srv.server_address[1]
        with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
            s.sendall(b"POST /cue HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Type: application/json\r\n"
                      b"Content-Length: 100\r\n\r\n" % port)
            began = time.monotonic()
            closed = False
            while time.monotonic() - began < 4:
                try:
                    s.sendall(b" ")
                except OSError:
                    closed = True
                    break
                s.settimeout(0.3)
                try:
                    if _recv(s) == b"":
                        closed = True
                        break
                except TimeoutError:
                    pass  # no answer yet: send the next byte
            assert closed and time.monotonic() - began < 2.5, "one byte now and then does not hold the request open"
    finally:
        m.REQUEST_READ_S, m.REQUEST_DEADLINE_S = saved
        srv.shutdown()


def t_one_tailnet_device_cannot_take_every_connection():
    server = types.SimpleNamespace(max_connections=10, max_per_peer=2)
    slots = m.ConnectionSlots(server.max_connections, server.max_per_peer)
    peer, other = "100.64.0.7", "100.64.0.8"
    assert slots.take(peer) and slots.take(peer)
    assert not slots.take(peer), "a third connection of one device waits for one of its own to end"
    assert slots.take(other), "another device still gets in"
    slots.give(peer)
    assert slots.take(peer)
    for _ in range(20):
        slots.take("127.0.0.1")
    assert slots.held("127.0.0.1") <= 10, "loopback shares the overall cap only"


def t_a_body_length_that_is_no_count_is_refused_at_once():
    srv = _serve()
    try:
        port = srv.server_address[1]
        for length in (b"-1", b"1e3", b"10, 20"):
            with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
                s.sendall(b"POST /status HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nContent-Length: %s\r\n\r\n{"
                          % (port, length))
                assert s.recv(4096).startswith(b"HTTP/1.0 400"), f"Content-Length {length!r} gets a 400 at once"
    finally:
        srv.shutdown()

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
