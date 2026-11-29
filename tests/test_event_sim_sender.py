#!/usr/bin/env python3
"""The event simulation's sender role: the real Telemetry Sender against a simulated PS5 on
loopback, each in a terminal page. The tests that spawn a sender skip on Windows.
Run: python3 tests/test_event_sim_sender.py"""
import json
import os
import re
import sys
import tempfile
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(SIM, "fakes"), os.path.join(ROOT, "src", "scripts")):
    sys.path.insert(0, _p)
import engine  # noqa: E402
import gt7_recording  # noqa: E402
import roles  # noqa: E402

os.environ.pop("RACECAST_SIM_GT7_REPLAY", None)   # the tests replay the synthetic lap
REG = roles.default_registry()
sender = roles.sender
BASE = "http://127.0.0.1:9"
POSIX = os.name != "nt"


def fails(fn, *needles):
    try:
        fn()
    except roles.StepError as exc:
        for needle in needles:
            assert needle in str(exc), f"{needle!r} not in {exc}"
        return str(exc)
    raise AssertionError("a StepError was expected")


def until(fn, what, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = fn()
        if got:
            return got
        time.sleep(0.1)
    raise AssertionError(f"no {what} within {timeout:.0f} s")


def get(url, host=None):
    req = urllib.request.Request(url, headers={"Host": host} if host else {})
    try:
        with urllib.request.urlopen(req, timeout=3) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()
    except OSError:
        return None, b""


def data_ok(url):
    base = url.split("?")[0].rstrip("/")
    status, body = get(base + "/data")
    return status == 200 and json.loads(body).get("ok") is True


def screen(role, name):
    return "\n".join(role.terms[name].page.screen.text())


def role_with(event=None, codes=None):
    ctx = engine.RunContext(urls={"relay": BASE}, event=dict({"track_length_m": 1200}, **(event or {})))
    ctx.driver_codes.update(codes or {})
    role = sender.SenderRole(ctx, "sender")
    role.open()
    return ctx, role


def children(role):
    return [t.page.proc for t in role.terms.values() if t.page.proc is not None]


def t_the_role_kinds_are_registered():
    assert {"sender", "terminal", "dashboard"} <= set(REG), sorted(REG)
    assert set(REG["sender"].action_names()) == {"ps5", "start", "sink", "check", "keys", "stop"}
    assert REG["terminal"].recorded and REG["dashboard"].recorded, "the film records both page kinds"


def t_the_replay_comes_from_the_step_then_the_event_then_the_environment():
    env = {"RACECAST_SIM_GT7_REPLAY": "env.gt7rec"}
    pick = sender.replay_source
    assert pick({"replay": "step.gt7rec"}, {"replay": "event.gt7rec"}, env) == "step.gt7rec"
    assert pick({}, {"replay": "event.gt7rec"}, env) == "event.gt7rec"
    assert pick({}, {}, env) == "env.gt7rec"
    assert pick({}, {}, {}) is None, "no replay anywhere: the synthetic lap"
    assert pick({"replay": ""}, {}, {"RACECAST_SIM_GT7_REPLAY": ""}) is None, "an empty value is no replay"


def t_a_recording_replays_from_its_first_packet_and_a_missing_one_names_only_its_file():
    plain = sender.probe.synthetic_packets(1200.0, seconds=1.0)[0][1]
    with tempfile.TemporaryDirectory() as d:
        w = gt7_recording.RecordingWriter(d, "Demo", "dev", flush_s=0.05)
        for ts in (1000.0, 1000.5, 1001.0):
            w.put(ts, "A", plain)
        w.close()
        assert w.error is None, w.error
        _ctx, role = role_with()
        try:
            out = role.do("ps5", {"replay": w.path})
            assert out["source"] == "recording" and out["packets"] == 3, out
            assert [round(t, 3) for t, _p in role.ps5.packets] == [0.0, 0.5, 1.0], "seconds from the first packet"
            assert role.page()["ps5"]["port"] == role.ps5.port > 0
            fails(lambda: role.do("ps5", {}), "runs already")
        finally:
            left = role.close()
            assert left == [], left
        _ctx, role = role_with()
        try:
            msg = fails(lambda: role.do("ps5", {"replay": os.path.join(d, "gone.gt7rec")}), "gone.gt7rec")
            assert d not in msg, "the error names the file, not the folder"
        finally:
            role.close()


def t_the_sender_always_names_loopback_and_takes_the_code_in_event_mode():
    practice = sender.sender_argv(ps5_port=40001, rx_port=40002, dash_port=40003)
    assert practice[practice.index("--console") + 1] == "127.0.0.1"
    assert practice[practice.index("--bind") + 1] == "127.0.0.1"
    assert practice[practice.index("--console-port") + 1] == "40001"
    assert practice[practice.index("--receive-port") + 1] == "40002"
    assert practice[practice.index("--dashboard-port") + 1] == "40003"
    assert "--url" not in practice and "--code" not in practice, "practice uploads nothing"
    full = sender.sender_argv(40001, 40002, 40003, url=BASE + "/console/drive/ingest", code="D1:a.b",
                              tui=True, lan=True, forward=40004, units="imperial")
    assert full[full.index("--url") + 1] == BASE + "/console/drive/ingest"
    assert full[full.index("--code") + 1] == "D1:a.b"
    assert full[full.index("--forward") + 1] == "127.0.0.1:40004"
    assert full[full.index("--units") + 1] == "imperial"
    assert "--tui" in full and "--dashboard-lan" in full
    check = sender.sender_argv(40001, 40002, None, url=BASE, code="D1:a.b", check=True)
    assert "--check" in check and "--dashboard-port" not in check


def t_a_service_url_with_its_own_query_keeps_it_after_the_path():
    join = roles.builtin.service_url
    assert join("http://127.0.0.1:5", "/") == "http://127.0.0.1:5/"
    assert join("http://127.0.0.1:5/", "/") == "http://127.0.0.1:5/", "no double slash"
    assert join("http://127.0.0.1:5/?t=abc", "/") == "http://127.0.0.1:5/?t=abc"
    assert join("http://127.0.0.1:5/?t=abc", "/x?a=1") == "http://127.0.0.1:5/x?a=1&t=abc"
    assert join("http://127.0.0.1:5/base", "/x") == "http://127.0.0.1:5/base/x"


def t_the_page_kinds_open_their_own_service_by_instance():
    ctx = engine.RunContext(urls={"relay": BASE})
    term = REG["terminal"](ctx, "terminal:iPhone")
    dash = REG["dashboard"](ctx, "dashboard:Tablet")
    assert term.own_service() == "term:iPhone" and dash.own_service() == "dash:Tablet"
    fails(lambda: REG["terminal"](ctx, "terminal").open(), "terminal:<name>")


def t_the_dashboard_actions_refuse_what_the_page_does_not_offer_before_touching_it():
    dash = REG["dashboard"](engine.RunContext(urls={"relay": BASE}), "dashboard:PC")
    dash.open()
    fails(lambda: dash.act_view({"view": "wide"}), "full", "simple")
    fails(lambda: dash.act_settings({}), "speed")
    fails(lambda: dash.act_settings({"speed": "knots"}), "kmh", "mph")
    fails(lambda: dash.act_settings({"temp": "k"}), "'c'", "'f'")
    fails(lambda: dash.act_settings({"hide": ["map"]}), "map", "trace")
    assert dash.pg is None, "no page was opened"


SCENARIO_CHAPTERS = ["Sign up", "Start and check", "Dashboard on the PC", "Tablet at the rig",
                     "Only an iPhone", "Android", "Keep other apps", "Practice without an event",
                     "On the broadcast"]


def _sender_scenario():
    import scenario
    return scenario.load(scenario.find("sender", os.path.join(SIM, "scenarios")), REG)


def t_the_sender_scenario_tells_the_nine_chapters_of_the_story_in_order():
    scn = _sender_scenario()
    opened = [s for s in scn.steps if s.chapter]
    assert [s.chapter for s in opened] == SCENARIO_CHAPTERS, [s.chapter for s in opened]
    for s in opened:
        assert s.card and s.card["title"] and s.card["subtitle"] and s.caption, f"{s.chapter} opens with a card"
    assert scn.intro == {"title": "Telemetry Sender", "subtitle": "Your own GT7 data, on every screen"}, scn.intro
    assert "Telemetry Sender" in scn.outro["subtitle"], scn.outro
    assert "replay" not in scn.event, "the maintainer passes the recording, the scenario names none"
    assert scn.event["track"] == "c2fd94", "the Grand Valley layout of the replay"


def t_every_sender_caption_names_the_views_it_is_about():
    scn = _sender_scenario()
    for s in scn.steps:
        if s.caption:
            assert s.focus, f"{s.id}: a terminal or dashboard view is on the stage only while a caption names it"
    named = {v for s in scn.steps for v in s.focus or ()}
    for view in ("terminal:PC", "dashboard:PC", "dashboard:Tablet", "terminal:iPhone", "dashboard:Android",
                 "terminal:Termux", "terminal:SimHub", "viewer", "page:tower"):
        assert view in named, f"no caption shows {view}"


def t_start_refuses_what_it_cannot_run_before_spawning():
    _ctx, role = role_with(codes={("A #1", ""): "D1:a.b", ("B #2", ""): "D1:c.d"})
    try:
        fails(lambda: role.do("start", {"name": "PC", "mode": "practice"}), "ps5 first")
        role.do("ps5", {})
        fails(lambda: role.do("start", {"name": "PC", "mode": "race"}), "event", "practice")
        fails(lambda: role.do("start", {"mode": "practice"}), "name")
        fails(lambda: role.do("start", {"name": "PC", "mode": "event"}), "entry")
        fails(lambda: role.do("start", {"name": "PC", "mode": "event", "entry": "C #3"}), "C #3")
        fails(lambda: role.do("start", {"name": "PC", "mode": "practice", "forward": True}), "sink")
        fails(lambda: role.do("check", {"name": "PC", "entry": "C #3"}), "C #3")
        fails(lambda: role.do("keys", {"name": "PC", "text": "x"}), "no terminal 'PC'")
        fails(lambda: role.do("stop", {"name": "PC"}), "no terminal 'PC'")
        assert role.terms == {}, "nothing was started"
    finally:
        left = role.close()
        assert left == [], left
    _ctx, role = role_with()
    try:
        role.do("ps5", {})
        fails(lambda: role.do("start", {"name": "PC", "mode": "event"}), "no driver code")
    finally:
        role.close()


def t_two_practice_senders_show_their_screens_and_dashboards_and_close_leaves_no_child():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        ps5 = role.ps5
        out = role.do("start", {"name": "PC", "mode": "practice", "cols": 80, "rows": 24})
        assert out["started"] is True
        role.do("start", {"name": "Tablet", "mode": "practice", "lan": True, "cols": 96, "rows": 36})
        procs = children(role)
        until(lambda: "practice: no upload" in screen(role, "PC"), "practice line on the screen")
        status, body = get(ctx.url("term:PC") + "/screen")
        assert status == 200 and json.loads(body)["cols"] == 80
        until(lambda: data_ok(ctx.url("dash:PC")), "dashboard data from the first sender")
        until(lambda: data_ok(ctx.url("dash:Tablet")), "dashboard data from the second sender: one PS5 feeds both")
        lan = ctx.url("dash:Tablet")
        token = re.search(r"\?t=([A-Za-z0-9_-]+)$", lan)
        assert lan.startswith("http://127.0.0.1:") and token, lan
        port = lan.split(":")[2].split("/")[0]
        away = f"192.0.2.10:{port}"
        assert get(lan.replace("/?", "/data?"), host=away)[0] == 200, "the token the screen showed opens it"
        wrong = ("y" if token.group(1)[0] == "x" else "x") + token.group(1)[1:]
        assert get(lan.replace(token.group(1), wrong), host=away)[0] == 403, "a wrong token is refused"
        facts = role.page()
        assert facts["sender"]["PC"]["started"] and facts["sender"]["Tablet"]["lan"], facts
        assert facts["sender"]["Tablet"]["dash"] == lan and "?t=" not in facts["sender"]["PC"]["dash"], facts
        assert "<this device's IP>" in screen(role, "Tablet"), "no real address on the screen"
    finally:
        left = role.close()
    assert left == [], left
    assert procs and all(p.poll() is not None for p in procs), "every sender ended"
    assert ps5 and not any(t.is_alive() for t in ps5.threads), "the PS5 threads ended"
    assert not any(k.startswith(("term:", "dash:")) for k in ctx.urls), ctx.urls


def t_a_tui_sender_on_the_network_still_publishes_its_token():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        role.do("start", {"name": "iPhone", "mode": "practice", "tui": True, "lan": True, "cols": 40, "rows": 46})
        assert re.search(r"/\?t=[A-Za-z0-9_-]{16,}$", ctx.url("dash:iPhone")), ctx.url("dash:iPhone")
        until(lambda: "dashboard on the network" not in screen(role, "iPhone")
              and screen(role, "iPhone").strip(), "the TUI over the printed URL")
    finally:
        left = role.close()
        assert left == [], left


def t_a_check_against_a_relay_that_is_down_fails_only_its_upload():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    _ctx, role = role_with(codes={("A #1", ""): "D1:a.b"})
    try:
        role.do("ps5", {})
        t0 = time.monotonic()
        out = role.do("check", {"name": "Check", "cols": 20, "rows": 40})   # the RESULT line wraps here
        assert time.monotonic() - t0 < sender.CHECK_TIMEOUT_S - 20, "the check ends on its own"
        assert out == {"ok": False, "result": "RESULT: FAIL (relay)"}, "the PS5 fed the check, only the relay is down: " \
            + out["result"]
        assert role.page()["check"]["Check"] == out
    finally:
        left = role.close()
        assert left == [], left


def t_a_sink_counts_what_a_sender_forwards():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        role.do("sink", {"name": "SimHub", "cols": 60, "rows": 12})
        role.do("start", {"name": "PC", "mode": "practice", "forward": True})
        until(lambda: role.page()["sink"]["SimHub"]["received"] > 0, "forwarded packets at the sink")
        assert "packets per second" in screen(role, "SimHub"), screen(role, "SimHub")
        assert "term:SimHub" in ctx.urls
    finally:
        left = role.close()
        assert left == [], left


def t_keys_reach_the_sender_and_an_unasked_exit_is_a_hard_finding():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        role.do("start", {"name": "PC", "mode": "practice"})
        role.do("start", {"name": "Lost", "mode": "practice"})
        until(lambda: "practice: no upload" in screen(role, "PC"), "the first sender")
        role.do("keys", {"name": "PC", "text": "\u0003"})
        until(lambda: role.terms["PC"].page.proc.poll() is not None, "the sender's exit on Ctrl+C")
        assert " stopped" in screen(role, "PC"), f"the plain stop line: {screen(role, 'PC')}"
        lost = role.terms["Lost"].page.proc
        fails(lambda: role.do("start", {"name": "Lost", "mode": "practice"}), "runs already")
        lost.kill()
        lost.wait(5)
        out = role.do("stop", {"name": "PC"})
        assert out["exit"] == 0, out
        assert "dash:PC" not in ctx.urls, "the sender's dashboard ended with it"
        assert get(ctx.url("term:PC") + "/screen")[0] == 200, "the terminal page shows the last screen until close"
    finally:
        left = role.close()
    assert [s for s, _t in left] == ["hard"] and "Lost" in left[0][1], left


def t_a_terminal_that_ended_unasked_is_a_hard_finding_also_when_a_new_one_replaces_it():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    _ctx, role = role_with()
    try:
        role.do("ps5", {})
        role.do("start", {"name": "Lost", "mode": "practice"})
        lost = role.terms["Lost"].page.proc
        lost.kill()
        lost.wait(5)
        role.do("start", {"name": "Lost", "mode": "practice"})
    finally:
        left = role.close()
    assert [s for s, _t in left] == ["hard"] and "'Lost' ended early" in left[0][1], \
        f"the replaced terminal's unasked exit is still reported: {left}"


def t_a_replay_can_start_inside_the_session():
    packets = [(0.0, b"a"), (5.0, b"b"), (12.5, b"c")]
    assert sender.replay_from(packets, 5) == [(0.0, b"b"), (7.5, b"c")], "the replay starts at from_s"
    assert sender.replay_from(packets, 0) is packets, "no offset keeps the replay"
    try:
        sender.replay_from(packets, 20)
        raise AssertionError("an offset past the end is a step error")
    except sender.StepError as exc:
        assert "ends before" in str(exc), exc

def t_from_s_is_checked_also_for_the_synthetic_lap_which_ignores_it():
    for bad in (True, "5", float("nan"), float("inf"), -1, None):
        _ctx, role = role_with()
        try:
            fails(lambda r=role, b=bad: r.do("ps5", {"from_s": b}), "args.from_s")
            assert role.ps5 is None, f"a bad from_s {bad!r} starts no PS5"
        finally:
            role.close()
    _ctx, role = role_with()
    try:
        out = role.do("ps5", {"from_s": 600})
        first = sender.probe.synthetic_packets(1200.0)[0][0]
        assert out["source"] == "synthetic" and role.ps5.packets[0][0] == first, \
            f"the synthetic lap starts at its first packet whatever from_s says: {out}"
    finally:
        role.close()


def t_the_port_picker_skips_the_relays_ports():
    handed = iter([53001, 8088, 53002, 8089, 53003, 8090, 41234])

    class Fake:
        def __init__(self, *_a):
            self.port = next(handed)

        def bind(self, _addr):
            pass

        def getsockname(self):
            return ("127.0.0.1", self.port)

        def close(self):
            pass

    real = sender.socket.socket
    sender.socket.socket = Fake
    try:
        assert sender._free_tcp_port() == 41234, "the feed and control ports of the relay stay free"
    finally:
        sender.socket.socket = real


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
