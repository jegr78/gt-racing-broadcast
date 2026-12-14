#!/usr/bin/env python3
"""The sender dashboard signs the same driver up for another stint or segment (#1575).
Run: python3 tests/test_sender_signup.py"""
import http.server, json, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_sender_settings as ss  # noqa: E402

snd, base = ss.snd, ss.base
OLD = "D1:eyJzIjoiUTEgQSJ9.b2xkc2lnbmF0dXJl"
NEW = "D1:eyJzIjoiU1AifQ.bmV3c2lnbmF0dXJlMQ"


class _Relay:
    """The relay's ingest, status and sign-up, with a state and an on-air flag per code."""

    def __init__(self):
        self.state = {OLD: "approved", NEW: "pending"}
        self.segment = {OLD: "Q1 A", NEW: "SP"}
        self.signup = (200, {"ok": True, "code": NEW, "pending": True, "v": 1})
        self.seen, relay = [], self

        class H(http.server.BaseHTTPRequestHandler):
            def _answer(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                code = self.headers.get("X-Driver-Code")
                relay.seen.append(("GET", self.path, code, None))
                self._answer(200, {"state": relay.state.get(code, "dropped"), "entry": "Team A #1",
                                   "segment": relay.segment.get(code), "name": "Max", "quiet_s": None,
                                   "segments": ["Q1 A", "SP"]})

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code = self.headers.get("X-Driver-Code")
                relay.seen.append(("POST", self.path, code, body))
                if self.path.endswith("/reregister"):
                    self._answer(*relay.signup)
                else:
                    self._answer(200, {"ok": True})

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]
        self.ingest = self.base + "/console/drive/ingest"

    def uploads_with(self, code):
        return any(m == "POST" and p.endswith("/ingest") and c == code for m, p, c, _b in self.seen)

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _sign_up(run, segment):
    return ss._request("POST", run.port, "/settings", body={"segment": segment},
                       headers={"X-Sender-Token": run.token()})


def _switch(run):
    return ss._request("POST", run.port, "/settings", body={"switch": True}, headers={"X-Sender-Token": run.token()})


def _signup_view(run):
    return ss._get(run.port, "/settings")[1]["signup"]


@ss._slow_poll
def t_a_command_line_run_signs_up_and_switches_by_hand_once_approved():
    relay, listen = _Relay(), base._free_udp_port()
    run = ss._Run(["--url", relay.ingest, "--code", OLD, "--listen", str(listen)], seconds=6.0, packets_to=listen)
    try:
        view = run.until(lambda: (lambda v: v if v and v["segments"] else None)(_signup_view(run)),
                         "the sign-up offer")
        assert view == {"segment": "Q1 A", "segments": ["Q1 A", "SP"], "next": None}, view
        st, text = _switch(run)
        assert st == 400 and "not approved" in text, f"nothing to switch to before an approval: {st} {text}"
        st, body = _sign_up(run, "SP")
        assert st == 200 and body["signup"]["next"] == {"segment": "SP", "state": "pending"}, (st, body)
        posted = [(c, json.loads(b)) for m, p, c, b in relay.seen if p.endswith("/reregister")]
        assert posted == [(OLD, {"segment": "SP"})], f"the sign-up carries the current code: {posted}"
        assert _switch(run)[0] == 400, "a waiting sign-up cannot be switched to"
        relay.state[NEW] = "approved"
        run.until(lambda: (_signup_view(run)["next"] or {}).get("state") == "approved", "the approval")
        time.sleep(0.6)
        assert not relay.uploads_with(NEW), "the sender keeps the current code until the driver switches"
        st, body = _switch(run)
        assert st == 200 and body["signup"]["next"] is None, (st, body)
        run.until(lambda: relay.uploads_with(NEW), "the upload with the SP code")
        run.until(lambda: _signup_view(run)["segment"] == "SP", "the status of the SP registration")
        for path in ("/settings", "/status", "/log"):
            assert NEW not in json.dumps(ss._get(run.port, path)[1]), "%s never carries the code" % path
    finally:
        _code, out = run.finish()
        relay.close()
    assert NEW not in out and OLD not in out, "the terminal never prints a code"


@ss._slow_poll
def t_a_rejected_sign_up_keeps_the_current_code():
    relay, listen = _Relay(), base._free_udp_port()
    run = ss._Run(["--url", relay.ingest, "--code", OLD, "--listen", str(listen)], seconds=4.0, packets_to=listen)
    try:
        run.until(lambda: _signup_view(run)["segments"], "the sign-up offer")
        assert _sign_up(run, "SP")[0] == 200
        relay.state[NEW] = "rejected"
        run.until(lambda: (_signup_view(run)["next"] or {}).get("state") == "rejected", "the rejection")
        assert run.status()["race_control"]["state"] == "approved", "the Q1 registration still counts"
        assert _switch(run)[0] == 400, "a rejected sign-up cannot be switched to"
        relay.state[NEW] = "dropped"
        assert _sign_up(run, "SP")[0] == 200
        run.until(lambda: (_signup_view(run)["next"] or {}).get("state") == "ended", "a dropped sign-up")
        assert not relay.uploads_with(NEW), "a rejected or dropped code is never used"
    finally:
        run.finish()
        relay.close()


@ss._slow_poll
def t_the_relays_refusal_reaches_the_page_in_its_own_words():
    relay, listen = _Relay(), base._free_udp_port()
    relay.signup = (400, {"error": "your team does not drive SP"})
    run = ss._Run(["--url", relay.ingest, "--code", OLD, "--listen", str(listen)], seconds=3.0, packets_to=listen)
    try:
        run.until(lambda: _signup_view(run)["segments"], "the sign-up offer")
        st, text = _sign_up(run, "SP")
        assert st == 400 and text == "your team does not drive SP", (st, text)
        st, text = _sign_up(run, 5)
        assert st == 400 and "stint or segment" in text, (st, text)
        assert _signup_view(run)["next"] is None, "a refused sign-up leaves nothing waiting"
    finally:
        run.finish()
        relay.close()


@ss._slow_poll
def t_a_joined_practice_run_saves_the_new_code_once_it_switches():
    relay, listen = _Relay(), base._free_udp_port()
    run = ss._Run(["--listen", str(listen)], seconds=5.0, packets_to=listen)
    try:
        assert ss._event_off_settings(run)["signup"] is None, "practice signs up for nothing"
        st, text = _sign_up(run, "SP")
        assert st == 400 and "join an event" in text, (st, text)
        st, _b = ss._request("POST", run.port, "/settings", body={"join": ss._cmd(relay, OLD).replace(" --tui", "")},
                             headers={"X-Sender-Token": run.token()})
        assert st == 200
        run.until(lambda: (_signup_view(run) or {}).get("segments"), "the sign-up offer")
        relay.state[NEW] = "approved"
        assert _sign_up(run, "SP")[0] == 200
        run.until(lambda: (_signup_view(run)["next"] or {}).get("state") == "approved", "the approval")
        assert _switch(run)[0] == 200
        run.until(lambda: relay.uploads_with(NEW), "the upload with the SP code")
        with open(run.settings, encoding="utf-8") as fh:
            saved = json.load(fh)["event"]
        assert saved["code"] == NEW and saved["url"] == relay.ingest, "a restart rejoins with the new code"
        ss._request("POST", run.port, "/settings", body={"leave": True}, headers={"X-Sender-Token": run.token()})
        assert _signup_view(run) is None, "leaving drops the offer"
    finally:
        run.finish()
        relay.close()


@ss._slow_poll
def t_leaving_the_event_drops_a_waiting_sign_up():
    relay, listen = _Relay(), base._free_udp_port()
    run = ss._Run(["--listen", str(listen)], seconds=5.0, packets_to=listen)
    join = {"join": ss._cmd(relay, OLD).replace(" --tui", "")}
    try:
        ss._event_off_settings(run)
        assert ss._request("POST", run.port, "/settings", body=join, headers={"X-Sender-Token": run.token()})[0] == 200
        run.until(lambda: (_signup_view(run) or {}).get("segments"), "the sign-up offer")
        assert _sign_up(run, "SP")[0] == 200
        ss._request("POST", run.port, "/settings", body={"leave": True}, headers={"X-Sender-Token": run.token()})
        assert ss._request("POST", run.port, "/settings", body=join, headers={"X-Sender-Token": run.token()})[0] == 200
        relay.state[NEW] = "approved"
        time.sleep(0.8)
        assert _signup_view(run)["next"] is None, "nothing waits after the leave"
        assert _switch(run)[0] == 400 and not relay.uploads_with(NEW), \
            "a sign-up from before the leave never switches the new join"
    finally:
        run.finish()
        relay.close()


def t_an_answer_about_the_code_before_a_switch_never_counts_for_the_new_one():
    import contextlib, io as _io
    poll = None

    @contextlib.contextmanager
    def opener(req, timeout=None):
        poll.use_code(NEW)                    # the driver switched while this answer was on its way
        yield _io.BytesIO(json.dumps({"state": "rejected", "entry": "Team A #1", "segment": "Q1 A"}).encode())
    poll = snd.RaceControlPoll("https://h/console/drive/status", OLD, snd.NullUploader(), opener=opener)
    poll.poll_once()
    assert poll.view()["state"] == "unknown" and poll.signup_view()["segment"] is None, \
        "the old code's answer is dropped: %r" % (poll.view(),)


@ss._slow_poll
def t_a_sign_up_never_crosses_into_an_event_joined_after_the_broadcast_ended_the_old_one():
    relay, listen = _Relay(), base._free_udp_port()
    other = "D1:eyJzIjoiUTEgQiJ9.b3RoZXJzaWduYXR1cmU"
    relay.state[other], relay.segment[other] = "approved", "Q1 B"
    run = ss._Run(["--listen", str(listen)], seconds=6.0, packets_to=listen)
    try:
        ss._event_off_settings(run)
        join = {"join": ss._cmd(relay, OLD).replace(" --tui", "")}
        assert ss._request("POST", run.port, "/settings", body=join, headers={"X-Sender-Token": run.token()})[0] == 200
        run.until(lambda: (_signup_view(run) or {}).get("segments"), "the sign-up offer")
        relay.state[NEW] = "approved"
        assert _sign_up(run, "SP")[0] == 200
        run.until(lambda: (_signup_view(run)["next"] or {}).get("state") == "approved", "the approval")
        relay.state[OLD] = "rejected"
        run.until(lambda: (run.status() or {}).get("mode") == "practice", "the broadcast ends the old code")
        join = {"join": ss._cmd(relay, other).replace(" --tui", "")}
        assert ss._request("POST", run.port, "/settings", body=join, headers={"X-Sender-Token": run.token()})[0] == 200
        run.until(lambda: (_signup_view(run) or {}).get("segment") == "Q1 B", "the new join's registration")
        assert _signup_view(run)["next"] is None, "the old event's sign-up does not show for the new one"
        st, text = _switch(run)
        assert st == 400 and not relay.uploads_with(NEW), \
            f"the old event's code never goes into the new join: {st} {text}"
    finally:
        run.finish()
        relay.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
