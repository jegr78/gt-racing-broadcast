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
import drive  # noqa: E402
import engine  # noqa: E402
import gt7_recording  # noqa: E402
import race_distance  # noqa: E402
import roles  # noqa: E402
import telemetry_probe  # noqa: E402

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


def role_with(event=None, codes=None, trace=None):
    ctx = engine.RunContext(urls={"relay": BASE}, event=dict({"track_length_m": 1200}, **(event or {})),
                            track_trace=trace)
    ctx.driver_codes.update(codes or {})
    role = sender.SenderRole(ctx, "sender")
    role.open()
    return ctx, role


def children(role):
    return [t.page.proc for t in role.terms.values() if t.page.proc is not None]


def t_the_role_kinds_are_registered():
    assert {"sender", "terminal", "dashboard"} <= set(REG), sorted(REG)
    assert set(REG["sender"].action_names()) == {"ps5", "session", "start", "sink", "check", "keys", "stop"}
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
    full = sender.sender_argv(40001, 40002, 40003, url=BASE + "/console/drive/ingest", code="D1:a.b", tui=True)
    assert full[full.index("--url") + 1] == BASE + "/console/drive/ingest"
    assert full[full.index("--code") + 1] == "D1:a.b"
    assert "--tui" in full and "--no-browser" in full
    assert not {"--dashboard-lan", "--forward", "--units"} & set(full), "settings come from the dashboard"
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
    fails(lambda: dash.act_settings({"lan": "yes"}), "args.lan", "true or false")
    fails(lambda: dash.act_settings({"forward": "SimHub"}), "running sink", "SimHub")
    fails(lambda: dash.act_settings({"speed": "mph", "back": 1}), "args.back")
    fails(lambda: dash.act_view({"view": "settings"}), "'full'", "'log'")
    fails(lambda: dash.act_open({"address": "10.0.0.5"}), "documentation address", "10.0.0.5")
    fails(lambda: dash.act_open({"network": "yes"}), "args.network")
    assert dash.pg is None, "no page was opened"
    assert sender.shown_address("192.0.2.10") == "192.0.2.10"
    fails(lambda: sender.shown_address("192.168.1.20"), "documentation address")


SCENARIO_CHAPTERS = ["Get your command", "Run it", "The dashboard opens", "Full and Simple",
                     "Speed and temperature", "Phone or tablet", "Send to another app", "The Log",
                     "Only an iPhone", "Android", "Practice", "On the broadcast"]
DECK = os.path.join(ROOT, "src", "docs", "slides", "telemetry-sender.html")
DRIVER_DECK = os.path.join(ROOT, "src", "docs", "slides", "driver.html")
CAPTION_WORDS = 12


def _sender_scenario():
    import scenario
    return scenario.load(scenario.find("sender", os.path.join(SIM, "scenarios")), REG)


def _step(scn, step_id):
    return next(s for s in scn.steps if s.id == step_id)


def t_the_sender_scenario_tells_the_decks_story_in_order():
    scn = _sender_scenario()
    opened = [s for s in scn.steps if s.chapter]
    assert [s.chapter for s in opened] == SCENARIO_CHAPTERS, [s.chapter for s in opened]
    for s in opened:
        assert s.card and s.card["title"] and s.card["subtitle"] and s.caption, f"{s.chapter} opens with a card"
    assert scn.intro == {"title": "Telemetry Sender", "subtitle": "Your own GT7 data, on every screen"}, scn.intro
    assert "Telemetry Sender" in scn.outro["subtitle"], scn.outro
    assert "replay" not in scn.event, "the maintainer passes the recording, the scenario names none"
    assert scn.event["track"] == "c2fd94", "the Grand Valley layout of the replay"


def t_every_sender_caption_is_short_and_names_the_views_it_is_about():
    scn = _sender_scenario()
    for s in scn.steps:
        if s.caption:
            assert s.focus, f"{s.id}: a terminal or dashboard view is on the stage only while a caption names it"
            assert len(s.caption.split()) <= CAPTION_WORDS, f"{s.id}: a caption reads in one glance: {s.caption!r}"
    named = {v for s in scn.steps for v in s.focus or ()}
    for view in ("terminal:PC", "dashboard:PC", "dashboard:Phone", "dashboard:Portrait", "terminal:SimHub",
                 "terminal:iPhone", "dashboard:Android", "terminal:Termux", "dashboard:Practice", "viewer",
                 "page:tower"):
        assert view in named, f"no caption shows {view}"


def t_a_sender_caption_starts_only_once_the_state_it_names_is_on_screen():
    sys.path.insert(0, os.path.join(ROOT, "tools", "event-video"))
    import film_plan
    scn = _sender_scenario()
    for s in scn.steps:
        if not s.caption:
            continue
        before = _step(scn, s.at.ref) if s.at.kind == "after" else None
        if before is not None and before.expect:
            assert s.at.seconds >= film_plan.LEAD_IN_S, \
                f"{s.id}: its caption leads in {film_plan.LEAD_IN_S}s early, so it waits that long after {before.id}"
        if s.do in ("hold", "get", "read") and s.expect:
            missing = set(s.expect) - set(before.expect if before else ())
            assert not missing, f"{s.id} only looks, so the step before it must already wait for {sorted(missing)}"


def t_the_tower_opens_only_once_the_practice_chapter_has_ended():
    sys.path.insert(0, os.path.join(ROOT, "tools", "event-video"))
    import film_plan
    scn = _sender_scenario()
    order = [s.id for s in scn.steps]
    away = _step(scn, "practice_dash_away").at
    assert (away.ref, away.seconds >= film_plan.HOLD_S) == ("practice_dash_shown", True), \
        f"the practice dashboard stays open through its caption's hold: {away}"
    on = _step(scn, "tower_on").at
    assert (on.ref, on.seconds >= film_plan.HOLD_S) == ("practice_away", True), \
        f"the tower opens after the last practice step, clear of its caption: {on}"
    last = max(n for n, s in enumerate(scn.steps) if "Practice" in s.role)
    for sid in ("tower_open", "timing_open"):
        assert order.index(sid) > last, f"{sid} opens before the practice chapter ended"


def t_every_sender_shot_is_an_image_of_the_deck():
    deck = set()
    for path in (DECK, DRIVER_DECK):
        with open(path, encoding="utf-8") as fh:
            deck |= set(re.findall(r'src="assets/img/(?:sender/)?([\w-]+)\.png"', fh.read()))
    shots = {s.shot.name for s in _sender_scenario().steps if s.shot}
    assert shots and shots <= deck, f"shots neither driver deck uses: {sorted(shots - deck)}"


def t_the_sender_status_bar_goes_from_waiting_through_approved_to_live():
    scn = _sender_scenario()
    order = [s.id for s in scn.steps]
    assert _step(scn, "ps5").args.get("session") is False, "the PS5 sends nothing before the race starts"
    assert order.index("pc_start") < order.index("approve") < order.index("green") < order.index("session"), \
        "the sender runs before Race Control approves, and GT7 sends only from the race start"
    at = _step(scn, "session").at
    assert (at.kind, at.ref, at.seconds) == ("after", "green", 0.0), f"the PS5's race starts with the field's: {at}"
    rc = {sid: [e for e in _step(scn, sid).expect if "chips.rc" in e] for sid in ("dash_open", "approved", "live")}
    for sid, word in (("dash_open", "Waiting"), ("approved", "Approved"), ("live", "Live")):
        assert any(f"'Race Control: {word}'" in e for e in rc[sid]), f"{sid} checks the {word} chip: {rc[sid]}"
    assert "page('dashboard:PC').chips.hint == 'Start a session in GT7'" in _step(scn, "approved").expect, \
        "before the race GT7 sends nothing, and the bar says what to do"
    assert "'PlayStation: ' not in page('dashboard:PC').chips.ps" in _step(scn, "live").expect


def t_phones_show_in_landscape_with_one_upright_shot_and_their_own_terminals():
    scn = _sender_scenario()
    opens = {s.role: s.args for s in scn.steps if s.do == "open" and s.role.startswith(("dashboard:", "terminal:"))}
    assert opens["dashboard:Phone"]["viewport"] == [844, 390] and opens["dashboard:Phone"]["mobile"] is True
    assert opens["dashboard:Android"]["viewport"] == [915, 412] and opens["dashboard:Android"]["mobile"] is True
    assert opens["dashboard:Portrait"]["viewport"] == [390, 844], "the one upright shot"
    assert [r for r, a in opens.items() if a.get("viewport", [1, 0])[0] < a.get("viewport", [0, 1])[1]] \
        == ["dashboard:Portrait"], "every other phone view is sideways"
    starts = {s.args["name"]: s.args for s in scn.steps if s.role == "sender" and s.do == "start"}
    assert starts["iPhone"]["tui"] is True and starts["iPhone"]["chrome"] == "phone"
    assert starts["Termux"]["chrome"] == "phone" and not starts["Termux"].get("tui")
    terminals = {s.role for s in scn.steps if s.role.startswith("terminal:") and s.do == "open"}
    assert terminals == {"terminal:PC", "terminal:iPhone", "terminal:Termux", "terminal:Practice",
                         "terminal:SimHub"}, f"a terminal shows only where the driver types: {sorted(terminals)}"
    for args in starts.values():
        assert not {"lan", "forward", "units"} & set(args), f"settings come from the dashboard: {args}"


def t_the_field_takes_a_flying_start_like_the_recording():
    scn = _sender_scenario()
    assert _step(scn, "field").args.get("start") == "flying", \
        "the recorded race had a flying start, so the field's lap 1 counts beside the driver's"
    assert "field_laps" not in [s.id for s in scn.steps], "the tower needs no wait for the field's second lap"


def t_the_sender_scenario_counts_the_drivers_laps_on_the_broadcast():
    tower = _step(_sender_scenario(), "tower_shown")
    assert "row(race.entries, 'entry', 'Falcon Engineering #66').laps > 0" in tower.expect, tower.expect


def t_start_refuses_what_it_cannot_run_before_spawning():
    _ctx, role = role_with(codes={("A #1", ""): "D1:a.b", ("B #2", ""): "D1:c.d"})
    try:
        fails(lambda: role.do("start", {"name": "PC", "mode": "practice"}), "ps5 first")
        role.do("ps5", {})
        fails(lambda: role.do("start", {"name": "PC", "mode": "race"}), "event", "practice")
        fails(lambda: role.do("start", {"mode": "practice"}), "name")
        fails(lambda: role.do("start", {"name": "PC", "mode": "event"}), "entry")
        fails(lambda: role.do("start", {"name": "PC", "mode": "event", "entry": "C #3"}), "C #3")
        fails(lambda: role.do("start", {"name": "PC", "mode": "practice", "chrome": "android"}), "'mac'", "'phone'")
        fails(lambda: role.do("sink", {"name": "SimHub", "chrome": "android"}), "'phone'")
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
        role.do("start", {"name": "Tablet", "mode": "practice", "cols": 96, "rows": 36, "chrome": "phone"})
        procs = children(role)
        until(lambda: "practice: no upload" in screen(role, "PC"), "practice line on the screen")
        status, body = get(ctx.url("term:PC") + "/screen")
        assert status == 200 and json.loads(body)["cols"] == 80
        until(lambda: data_ok(ctx.url("dash:PC")), "dashboard data from the first sender")
        until(lambda: data_ok(ctx.url("dash:Tablet")), "dashboard data from the second sender: one PS5 feeds both")
        assert role.terms["Tablet"].page.chrome == "phone" and role.terms["PC"].page.chrome == "mac"
        facts = role.page()
        assert facts["sender"]["PC"]["started"] and facts["sender"]["PC"]["settings"] == {}, facts
    finally:
        left = role.close()
    assert left == [], left
    assert procs and all(p.poll() is not None for p in procs), "every sender ended"
    assert ps5 and not any(t.is_alive() for t in ps5.threads), "the PS5 threads ended"
    assert not any(k.startswith(("term:", "dash:")) for k in ctx.urls), ctx.urls


def _post_settings(dash_url, doc):
    port = int(dash_url.split(":")[2].split("/")[0])
    status, body = get(f"http://127.0.0.1:{port}/settings")
    assert status == 200, status
    req = urllib.request.Request(f"http://127.0.0.1:{port}/settings", data=json.dumps(doc).encode(),
                                 headers={"Content-Type": "application/json",
                                          "X-Sender-Token": json.loads(body)["token"]})
    with urllib.request.urlopen(req, timeout=3) as resp:
        return resp.status


def t_dashboard_settings_reach_the_senders_saved_file_and_a_sink():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        out = role.do("sink", {"name": "SimHub", "cols": 60, "rows": 12})
        assert ctx.url("udp:SimHub") == f"udp://127.0.0.1:{out['port']}", "the dashboard role finds the sink here"
        role.do("start", {"name": "PC", "mode": "practice"})
        until(lambda: data_ok(ctx.url("dash:PC")), "the dashboard")
        target = f"127.0.0.1:{out['port']}"
        assert _post_settings(ctx.url("dash:PC"), {"speed_unit": "mph", "forward": [target]}) == 200
        until(lambda: role.page()["sink"]["SimHub"]["received"] > 0, "forwarded packets at the sink")
        saved = role.page()["sender"]["PC"]["settings"]
        assert saved.get("speed_unit") == "mph" and saved.get("forward") == [target], \
            f"the page reads the sender's own saved file: {saved}"
        assert "packets per second" in screen(role, "SimHub"), screen(role, "SimHub")
    finally:
        left = role.close()
        assert left == [], left
    assert "udp:SimHub" not in ctx.urls, ctx.urls


def _network(url):
    try:
        return sender.network_url(url)
    except roles.StepError:
        return None


def t_the_network_address_carries_the_view_token_only_while_phone_or_tablet_is_on():
    if not POSIX:
        print("skip: no pty on Windows")
        return
    ctx, role = role_with()
    try:
        role.do("ps5", {})
        role.do("start", {"name": "PC", "mode": "practice"})
        until(lambda: data_ok(ctx.url("dash:PC")), "the dashboard")
        fails(lambda: sender.network_url(ctx.url("dash:PC")), "Phone or tablet")
        assert _post_settings(ctx.url("dash:PC"), {"lan": True}) == 200
        lan = until(lambda: _network(ctx.url("dash:PC")), "the dashboard on the network")
        token = re.search(r"^http://127\.0\.0\.1:\d+/\?t=([A-Za-z0-9_-]{16,})$", lan)
        assert token, lan
        port = lan.split(":")[2].split("/")[0]
        away = f"192.0.2.10:{port}"
        assert get(lan.replace("/?", "/data?"), host=away)[0] == 200, "the scanned token opens it from the network"
        wrong = ("y" if token.group(1)[0] == "x" else "x") + token.group(1)[1:]
        assert get(lan.replace(token.group(1), wrong), host=away)[0] == 403, "a wrong token is refused"
        assert role.page()["sender"]["PC"]["settings"].get("lan") is True
    finally:
        left = role.close()
        assert left == [], left


def _counted(trace, feeds, seconds, hz=10):
    """The race rows after feeding each (entry, packets) into one race on `trace`, as the
    relay's hub does with what a sender uploads."""
    race = race_distance.Race(trace, formation=False)
    step = max(1, round(sender.probe.HZ / hz))
    streams = [(entry, [p for p in packets if p[0] <= seconds][::step]) for entry, packets in feeds]
    for n in range(max(len(p) for _e, p in streams)):
        for entry, packets in streams:
            if n < len(packets):
                t, plain = packets[n]
                race.update(entry, entry.lower(), entry, telemetry_probe._sample("A", n, plain, t))
    return {r["entry"]: r for r in race.standings(seconds)["entries"]}


def t_the_ps5s_synthetic_race_counts_laps_beside_a_field_that_starts_with_it():
    trace = drive.trace(drive.synthetic_path(5099))
    _ctx, role = role_with(event={"track_length_m": 5099}, trace=trace)
    try:
        role.do("ps5", {"session": False})
        field = sender.session_packets(trace, seconds=400, mps=45.0)
        rows = _counted(trace, [("PS5", role.ps5.packets), ("Field", field)], 330)
    finally:
        role.close()
    assert rows["Field"]["laps"] >= 2, rows["Field"]
    assert rows["PS5"]["status"] == "racing" and rows["PS5"]["laps"] >= 3, \
        f"the PS5's car counts its laps on the relay's line from the first one: {rows['PS5']}"


def t_the_synthetic_race_drives_the_runs_line_with_gt7s_counter_from_lap_one():
    trace = [{"d": 0.0, "x": 1000.0, "z": 0.0}, {"d": 500.0, "x": 1500.0, "z": 0.0},
             {"d": 1000.0, "x": 1500.0, "z": 500.0}, {"d": 1500.0, "x": 1000.0, "z": 0.0}]
    _ctx, role = role_with(trace=trace)
    try:
        role.do("ps5", {})
        laps = [sender.gt7_telemetry.parse_packet(p) for _t, p in role.ps5.packets[:3 * 60 * 30]]
    finally:
        role.close()
    assert laps[0].lap == 1 and laps[0].last_ms == -1, "GT7 reads lap 1 from the start, with no lap time yet"
    assert all(900 <= p.pos_x <= 1600 for p in laps), "the car drives the run's line, not the synthetic one"
    second = next(p for p in laps if p.lap == 2)
    assert second.last_ms == second.best_ms == 30000, f"a lap of 1500 m at 50 m/s: {second.last_ms}"
    assert role.ps5 is None


def _heartbeat(port):
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.sendto(b"A", ("127.0.0.1", port))
    s.close()


def t_a_ps5_in_its_menus_sends_nothing_until_the_session_starts():
    _ctx, role = role_with()
    try:
        fails(lambda: role.do("session", {}), "ps5 first")
        fails(lambda: role.do("ps5", {"session": "no"}), "args.session")
        assert role.ps5 is None
        out = role.do("ps5", {"session": False})
        assert out["session"] is False
        role.ps5.add(9)
        _heartbeat(role.ps5.port)
        time.sleep(0.5)
        assert role.ps5.console.sent == 0, "in its menus the console sends no packet"
        assert role.do("session", {}) == {"session": True}
        until(lambda: role.ps5.console.sent > 0, "packets once the session runs", timeout=5)
        fails(lambda: role.do("session", {}), "runs already")
    finally:
        role.close()
    _ctx, role = role_with()
    try:
        role.do("ps5", {})
        fails(lambda: role.do("session", {}), "runs already")
    finally:
        role.close()


def t_a_replay_off_the_relays_line_is_refused_with_what_to_do():
    plain = drive.plain_packet(1, 1, 50.0, 20000.0, 20000.0, -1, -1, 50.0)
    with tempfile.TemporaryDirectory() as d:
        w = gt7_recording.RecordingWriter(d, "Far", "dev", flush_s=0.05)
        for ts in range(120):
            w.put(1000.0 + ts / 60, "A", plain)
        w.close()
        _ctx, role = role_with()
        try:
            fails(lambda: role.do("ps5", {"replay": w.path}), "off the relay's line", "gt7-data update")
            assert role.ps5 is None, "no PS5 replays a recording no lap of which counts"
        finally:
            role.close()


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

def t_from_s_is_checked_also_for_the_synthetic_race_which_ignores_it():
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
        first = sender.session_packets(role._line(), seconds=1)[0][0]
        assert out["source"] == "synthetic" and role.ps5.packets[0][0] == first, \
            f"the synthetic race starts at its first packet whatever from_s says: {out}"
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


def t_the_synthetic_race_from_the_grid_shows_gt7s_counter_before_the_line_and_burns_fuel():
    import gt7_dash_engine
    trace = drive.trace(drive.synthetic_path(1200))
    _ctx, role = role_with(trace=trace)
    try:
        fails(lambda: role.do("ps5", {"grid": "yes"}), "args.grid")
        fails(lambda: role.do("ps5", {"grid": True, "replay": "race.gt7rec"}), "a recording starts as it was recorded")
        assert role.ps5 is None
        os.environ[sender.REPLAY_ENV] = "film.gt7rec"
        assert role.do("ps5", {"grid": True, "session": False})["source"] == "synthetic", \
            "the grid start is the synthetic race also on a machine that replays a recording"
        packets = role.ps5.packets[:100 * 60]
    finally:
        os.environ.pop(sender.REPLAY_ENV, None)
        role.close()
    eng, seen = gt7_dash_engine.DashEngine(), []
    for t, plain in packets:
        pkt = gt7_dash_engine.parse(plain)
        eng.update(pkt, t)
        if not seen or seen[-1][0] != pkt.lap:
            seen.append((pkt.lap, t, pkt.speed_mps, pkt.fuel_level))
    assert [lap for lap, *_ in seen] == [-1, 0, 1, 2, 3, 4], f"GT7's counter from the loading on: {seen}"
    assert seen[0][2] == 0 and seen[1][1] > sender.LOADING_S and seen[1][2] == 0, \
        f"the car stands while the race loads and when the counter turns 0: {seen[:2]}"
    rolled = [gt7_dash_engine.parse(p) for t, p in packets if t < seen[2][1]][-1]
    assert seen[2][1] - seen[1][1] > 5 and rolled.lap == 0 and 0.3 < seen[0][3] - rolled.fuel_level < 0.4, \
        f"the way to the line takes more than five seconds and burns a little fuel: {rolled.fuel_level}"
    fuel = eng.fuel()
    assert fuel["laps"] == 3 and abs(fuel["per_lap"] - drive.LAP_FUEL_L) < 0.01, \
        f"the dashboard engine counts three laps from the line, the way to it is none: {fuel}"
    plain_race = sender.session_packets(trace, seconds=30)
    assert gt7_dash_engine.parse(plain_race[0][1]).lap == 1 and \
        {gt7_dash_engine.parse(p).fuel_level for _t, p in plain_race} == {sender.SESSION_FUEL_L}, \
        "without the option the race starts on lap 1 and burns nothing"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
