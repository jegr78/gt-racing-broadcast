#!/usr/bin/env python3
"""The sender dashboard page's own logic: the status bar, the upload heartbeat, the speed unit
and the QR code of the network address (#1409).
Run: python3 tests/test_sender_dashboard_page.py"""
import json, os, re, shutil, subprocess, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "src", "relay", "sender-dashboard.html")
INVITE = os.path.join(ROOT, "src", "console", "drive.html")
QR_VECTORS = os.path.join(ROOT, "tests", "fixtures", "qr-byte-m.json")


def _text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _logic():
    m = re.search(r'<script id="sender-logic">(.*?)</script>', _text(PAGE), re.S)
    assert m, "the page keeps its pure logic in <script id=\"sender-logic\">"
    return m.group(1)


def _run(expr):
    """The JSON value of `expr` with window.SenderPage as P, or None without node."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    js = "var window = {};\n" + _logic() + "\nvar P = window.SenderPage;\nconsole.log(JSON.stringify(" + expr + "));"
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _event(rc="receiving", ps=None, upload=None):
    return {"mode": "event", "race_control": {"state": rc, "entry": "Team A #1", "since_s": 3},
            "playstation": ps or {"state": "receiving", "rate_hz": 59.8, "address_known": True},
            "upload": upload or {"last_ok_s": 0.4, "failing_s": None, "queued": 0},
            "forward": [], "lan": {"on": False, "url": None}, "units": "metric", "version": "1"}


def t_without_a_status_answer_the_bar_says_so_and_never_live():
    got = _run("[P.bar(null, 0), P.bar(undefined, 0), P.bar(%s, 6)]" % json.dumps(_event()))
    if got is None:
        return
    for items in got:
        assert items == [{"key": "none", "tone": "bad", "text": "Status not available"}], \
            "a failed or stale /status shows only that: %r" % items


def t_a_network_switch_reads_as_switching_not_as_a_failure():
    got = _run("P.bar(null, 0, true)")
    if got is None:
        return
    assert [i["text"] for i in got] == ["Switching phone and tablet access"] and got[0]["tone"] == "info", got


def t_practice_says_nothing_is_uploaded():
    st = dict(_event(), mode="practice", upload={"last_ok_s": None, "failing_s": None, "queued": 0})
    got = _run("P.bar(%s, 0)" % json.dumps(st))
    if got is None:
        return
    assert [i["text"] for i in got] == ["Practice: nothing is uploaded", "PlayStation 60/s"], \
        "practice shows no Race Control state and no heartbeat: %r" % got


def t_race_control_reads_as_on_the_invite_page():
    found = re.findall(r"(\w+): \['(\w+)', '([^']+)'", _text(INVITE))
    tones, words = {k: t for k, t, _w in found}, {k: w for k, _t, w in found}
    assert set(words) == {"pending", "approved", "receiving", "quiet", "rejected", "disconnected", "dropped"}, found
    states = sorted(words) + ["unknown"]
    got = _run("[%s]" % ",".join("P.bar(%s, 0)[0]" % json.dumps(_event(rc=s)) for s in states))
    if got is None:
        return
    for state, item in zip(states, got, strict=True):
        if state == "unknown":
            assert item == {"key": "rc", "tone": "off", "text": "Race Control: checking"}, \
                "an unknown state is neither Live nor Dropped: %r" % item
        else:
            assert item["text"] == "Race Control: " + words[state] and item["tone"] == tones[state], \
                "%s reads %r with the colour %r like the invite page: %r" % (state, words[state], tones[state], item)


def t_the_upload_heartbeat_turns_amber_at_10_s_and_red_at_30_s():
    cases = [({"last_ok_s": 2.4}, 0), ({"last_ok_s": 9.9}, 0), ({"last_ok_s": 10.0}, 0), ({"last_ok_s": 29.9}, 0),
             ({"last_ok_s": 30.0}, 0), ({"last_ok_s": 8.0}, 3), ({"last_ok_s": 150.0}, 0),
             ({"last_ok_s": None, "failing_s": None}, 0), ({"last_ok_s": None, "failing_s": 12.0}, 0),
             ({"last_ok_s": None, "failing_s": 30.0}, 0)]
    got = _run("[%s]" % ",".join("P.heartbeat(%s, %s)" % (json.dumps(u), a) for u, a in cases))
    if got is None:
        return
    assert [g["tone"] for g in got] == ["ok", "ok", "wait", "wait", "bad", "wait", "bad", "off", "wait", "bad"], got
    assert got[0]["text"] == "Last upload 2 s ago", got[0]
    assert got[5]["text"] == "Last upload 11 s ago", "the time since the status answer ages the heartbeat: %r" % got[5]
    assert got[6]["text"] == "Last upload 2 min ago", got[6]
    assert got[7]["text"] == "No upload yet" and got[8]["text"] == "Upload problem", got[7:]


def t_the_bar_shows_race_control_playstation_and_upload_in_an_event():
    got = _run("[P.bar(%s, 0), P.bar(%s, 0), P.bar(%s, 0), P.bar(%s, 0)]" % (
        json.dumps(_event()),
        json.dumps(_event(ps={"state": "searching", "rate_hz": 0.0, "address_known": False})),
        json.dumps(_event(ps={"state": "quiet", "rate_hz": 0.0, "address_known": True})),
        json.dumps(_event(ps={"state": "receiving", "rate_hz": 0.0, "address_known": True}))))
    if got is None:
        return
    assert [i["key"] for i in got[0]] == ["rc", "ps", "up"], got[0]
    assert [(i["tone"], i["text"]) for i in got[0]] == [
        ("ok", "Race Control: Live"), ("ok", "PlayStation 60/s"), ("ok", "Last upload 0 s ago")], got[0]
    ps = [next(i for i in items if i["key"] == "ps") for items in got]
    assert (ps[1]["tone"], ps[1]["text"]) == ("wait", "PlayStation: searching"), got[1]
    assert (ps[2]["tone"], ps[2]["text"]) == ("bad", "PlayStation: no data"), got[2]
    assert ps[3]["text"] == "PlayStation found", "the rate reads 0 in the first second: %r" % got[3]


def t_a_mac_blocked_from_the_local_network_shows_the_setting_instead_of_searching():
    hint = "macOS blocks the sender from the local network: turn on Terminal"
    ps = {"state": "searching", "rate_hz": 0.0, "address_known": False, "hint": hint}
    got = _run("P.bar(%s, 0)" % json.dumps(_event(rc="approved", ps=ps)))
    if got is None:
        return
    assert [(i["key"], i["tone"], i["text"]) for i in got if i["key"] in ("ps", "hint")] == [
        ("ps", "bad", hint)], "the setting replaces searching and the GT7 session hint: %r" % got


def t_live_needs_the_playstation_too_else_the_bar_says_approved_and_what_to_do():
    quiet = [{"state": "searching", "rate_hz": 0.0, "address_known": False},
             {"state": "quiet", "rate_hz": 0.0, "address_known": True}]
    cases = [_event(rc="receiving", ps=ps) for ps in quiet] + [_event(rc="approved", ps=quiet[0]), _event()]
    got = _run("[%s]" % ",".join("P.bar(%s, 0)" % json.dumps(c) for c in cases))
    if got is None:
        return
    for items in got[:3]:
        assert [(i["key"], i["tone"], i["text"]) for i in items if i["key"] in ("rc", "hint")] == [
            ("rc", "info", "Race Control: Approved"), ("hint", "wait", "Start a session in GT7")], \
            "the relay takes keepalives, but without GT7 data the broadcast receives nothing: %r" % items
    assert [i["text"] for i in got[3]][0] == "Race Control: Live" and "hint" not in [i["key"] for i in got[3]], got[3]


def t_a_final_state_says_what_the_invite_page_advises_and_nothing_else():
    advice = {k: text.rsplit(". ", 1)[-1].rstrip(".") for k, _t, _w, text in
              re.findall(r"(\w+): \['(\w+)', '([^']+)', '([^']+)'\]", _text(INVITE))}
    states = ["rejected", "disconnected", "dropped"]
    got = _run("[%s]" % ",".join("P.bar(%s, 0)" % json.dumps(_event(rc=s)) for s in states))
    if got is None:
        return
    for state, items in zip(states, got, strict=True):
        assert [i["key"] for i in items] == ["rc", "hint"] and items[1]["tone"] == "bad", \
            "the sender sends no more, so only Race Control and what to do: %r" % items
        assert items[1]["text"] == advice[state] + " on the invite page", \
            "%s gives the invite page's advice %r: %r" % (state, advice[state], items[1])


def t_speed_and_temperature_follow_the_sender_each_on_its_own():
    got = _run('[P.units({speed_unit: "mph", temp_unit: "c"}), P.units({speed_unit: "kmh", temp_unit: "f"}),'
               ' P.units({}), P.units(null)]')
    if got is None:
        return
    assert got[0] == {"speed": "mph", "temp": "c"}, "mph with degrees C, as in the UK: %r" % got[0]
    assert got[1] == {"speed": "kmh", "temp": "f"}, got[1]
    assert got[2] == got[3] == {"speed": None, "temp": None}, "no answer keeps this screen's last units: %r" % got
    src = _text(PAGE)
    assert 'data-pref="speed"' in src and 'data-pref="temp"' in src and 'data-pref="units"' not in src, \
        "Settings offers Speed and Temperature as two choices"
    assert 'var SENT = {speed: "speed_unit", temp: "temp_unit"};' in src, "both choices are sender settings"


def t_settings_name_the_senders_release():
    got = _run('[P.versionText({version: "2.0.0"}), P.versionText({version: "2.0.0-preview.main.96803fd"}),'
               ' P.versionText({version: "dev"}), P.versionText(null), P.versionText({})]')
    if got is None:
        return
    assert got == ["racecast-sender v2.0.0", "racecast-sender v2.0.0-preview.main.96803fd",
                   "racecast-sender, development copy", "", ""], got

def _upd(**kw):
    view = {"current": "2.0.0", "enabled": True, "available": None, "source": "github", "state": "idle",
            "note": "", "failed": None}
    view.update(kw)
    return json.dumps({"version": "2.0.0", "update": view})


def t_settings_offer_an_update_only_on_the_drivers_device():
    got = _run("[" + ", ".join([
        "P.updateBlock(%s, true)" % _upd(available="2.1.0"),
        "P.updateBlock(%s, false)" % _upd(available="2.1.0"),
        "P.updateBlock(%s, true)" % _upd(available="2.1.0", source="event"),
        "P.updateBlock(%s, true)" % _upd(),
        "P.updateBlock(%s, true)" % _upd(failed="no network"),
        "P.updateBlock(%s, true)" % _upd(available="2.1.0", state="installing", note="Installing v2.1.0"),
        "P.updateBlock(%s, true)" % _upd(available="2.1.0", state="failed", note="no checksum"),
        "P.updateBlock(%s, true)" % _upd(state="installed", note="Installed v2.1.0"),
        "P.updateBlock(%s, true)" % _upd(enabled=False),
        "P.updateBlock(null, true)"]) + "]")
    if got is None:
        return
    offer, remote, event, current, offline, busy, failed, done, off, none = got
    assert offer == {"text": "racecast-sender v2.1.0 is out.", "button": True, "tone": "",
                     "note": "Installing it restarts the sender."}, offer
    assert remote["button"] is False and "device that runs the sender" in remote["note"], remote
    assert event["button"] and "joined event runs v2.1.0" in event["text"] and "pauses" in event["note"], event
    assert current == {"text": "Up to date.", "button": False, "tone": "", "note": ""}, current
    assert offline["text"] == "" and offline["note"] == "The update check failed: no network", offline
    assert busy == {"text": "Installing v2.1.0", "button": False, "tone": "wait", "note": ""}, busy
    assert failed["button"] and failed["tone"] == "bad" and failed["note"] == "The update failed: no checksum", failed
    assert done["text"] == "Installed v2.1.0. The sender starts again." and not done["button"], done
    hint = "Tap >_ at the top left, then the up arrow and the keyboard's return key, to start it again."
    ios = _run("P.updateBlock(%s, true)" % _upd(state="installed", note="Installed v2.1.0", restart_hint=hint))
    assert ios["text"] == "Installed v2.1.0. " + hint, ios
    assert off == none == {"text": "", "button": False, "tone": "", "note": ""}, (off, none)


def t_a_preview_sender_says_so_instead_of_up_to_date():
    got = _run("[P.updateBlock(%s, true), P.updateBlock(%s, true)]" % (
        _upd(current="2.0.0-preview.main.abc1234", preview=True),
        _upd(current="2.0.0-preview.main.abc1234", preview=True, available="2.0.0")))
    if got is None:
        return
    assert got[0]["text"] == "This is a preview build: releases replace it once they are out." \
        and not got[0]["button"], got[0]
    assert got[1]["text"] == "racecast-sender v2.0.0 is out." and got[1]["button"], "a release still replaces it"


def t_the_preview_list_installs_only_outside_an_event_on_this_device():
    rows = [{"tag": "preview-main", "title": "Preview 2.0.0: main (abc1234)", "published": "2026-12-19T14:40:24Z"}]
    got = _run("[" + ", ".join("P.previewList(%s, %s)" % (json.dumps(d), local) for d, local in (
        ({"rows": rows, "failed": None, "joined": False}, "true"),
        ({"rows": [], "failed": None, "joined": True}, "true"),
        ({"rows": rows, "failed": None, "joined": False}, "false"),
        ({"rows": [], "failed": None, "joined": False}, "true"),
        ({"rows": [], "failed": "no network", "joined": False}, "true"),
        (None, "true"))) + "]")
    if got is None:
        return
    free, joined, remote, empty, offline, none = got
    assert free == {"rows": [{"tag": "preview-main", "title": "Preview 2.0.0: main (abc1234)", "day": "2026-12-19"}],
                    "install": True, "note": "Installing one restarts the sender."}, free
    assert joined == {"rows": [], "install": False,
                      "note": "Preview builds install outside an event only: Leave event first."}, joined
    assert remote["install"] is False and "device that runs the sender" in remote["note"], remote
    assert empty == {"rows": [], "install": False, "note": "No preview builds right now."}, empty
    assert offline["note"] == "GitHub did not answer: no network" and offline["rows"] == [], offline
    assert none == {"rows": [], "install": False, "note": ""}, none
    src = _text(PAGE)
    assert 'id="preview-opt"' in src and "Show preview builds (for testing)" in src, "the opt-in sits in Settings"
    assert 'save("previews", ' in src and 'load("previews") === "1"' in src, "the opt-in stays on this device"


def t_the_qr_code_matches_the_reference_encoders():
    cases = json.loads(_text(QR_VECTORS))["cases"]
    expr = "[%s]" % ",".join("P.qr(%s, %s)" % (json.dumps(c["text"]), -1 if c["mask"] is None else c["mask"])
                             for c in cases)
    got = _run(expr + ".map(function (m) { return m.map(function (r) {"
               " return r.map(function (b) { return b ? '1' : '0'; }).join(''); }); })")
    if got is None:
        return
    assert {c["version"] for c in cases} == set(range(1, 11)), "the vectors cover versions 1 to 10"
    for case, rows in zip(cases, got, strict=True):
        assert len(rows) == 17 + 4 * case["version"], "%d bytes take version %d" % (len(case["text"]), case["version"])
        bad = [y for y, (a, b) in enumerate(zip(rows, case["rows"], strict=True)) if a != b]
        assert not bad, "version %d, mask %s: rows %s differ from the reference" % (case["version"], case["mask"], bad[:5])


def t_an_address_too_long_for_version_10_gets_no_code():
    got = _run('[P.qr(new Array(215).join("a")), P.qr(new Array(214).join("a")).length]')
    if got is None:
        return
    assert got == [None, 57], "213 bytes fit version 10, 214 get no code: %r" % got


def t_an_unknown_network_address_gets_no_qr_code():
    got = _run('[P.scannable("http://192.0.2.10:33780/?t=abc"), P.scannable("http://phone-box.local:33780/?t=a"),'
               ' P.scannable("http://<this device\'s IP>:33780/?t=abc"), P.scannable(null)]')
    if got is None:
        return
    assert got == [True, True, False, False], "a placeholder address is typed, never scanned: %r" % got


def t_the_network_switch_is_judged_only_from_a_later_status_answer():
    on, off = {"lan": {"on": True, "url": "u"}}, {"lan": {"on": False, "url": None}}
    got = _run("[P.switched(true, 100, 104, null, 105), P.switched(true, 100, 104, %s, 99),"
               " P.switched(true, 100, 104, %s, 101), P.switched(true, 100, 104, %s, 102),"
               " P.switched(true, 100, 104, %s, 104), P.switched(false, 100, 104, %s, 104)]"
               % (json.dumps(on), json.dumps(on), json.dumps(off), json.dumps(off), json.dumps(on)))
    if got is None:
        return
    assert got == [None, None, True, None, False, False], \
        "no answer or an older one decides nothing; the old state fails only after the deadline: %r" % got


def t_a_busy_machine_gets_ten_seconds_to_switch_phone_and_tablet_access():
    off = {"lan": {"on": False, "url": None}}
    got = _run("[P.switchDeadline(100), P.switched(true, 100, P.switchDeadline(100), %s, 9100),"
               " P.switched(true, 100, P.switchDeadline(100), %s, 10100)]" % (json.dumps(off), json.dumps(off)))
    if got is None:
        return
    assert got == [10100, None, False], "a switch still off after 9 s is in progress, after 10 s it failed: %r" % got
    src = _text(PAGE)
    assert re.search(r'timed\("/settings", \{method: "POST"[^;]*SETTINGS_TIMEOUT_MS\)', src), \
        "a settings post waits as long as a switch may take, not the 2 s of a data poll"
    assert re.search(r"var SETTINGS_TIMEOUT_MS = 10000;", src)
    click = src[src.index('$("lan-switch").addEventListener'):]
    click = click[:click.index("});\n  function addTarget")]
    assert "Switching on" in click and 0 <= click.find('note("lan-note", text, "wait")') < click.index("send({lan: want}"), \
        "the page says it is switching before it posts, so a slow answer never reads as no answer"


def t_the_switch_is_usable_again_as_soon_as_its_result_shows():
    src = _text(PAGE)
    draw = src[src.index("function drawSettings()"):]
    judged = draw[draw.index("if (result !== null) {"):]
    judged = judged[:judged.index("lanWanted = null;")]
    assert "switching = 0;" in judged, "a judged switch frees the toggle at once, not at the 10 s deadline"
    assert draw.index("if (result !== null) {") < draw.index("sw.disabled ="), \
        "the toggle's state is drawn after the result is judged"


def t_the_page_sends_one_request_at_a_time():
    src = _text(PAGE)
    assert "pollStatus().then(next, next)" in src and "pollLog().then(next, next)" in src, \
        "status and log take turns with /data in the one poll chain"
    assert src.count("setTimeout(poll, 100)") == 1 and "setTimeout(pollStatus" not in src \
        and "setTimeout(pollLog" not in src, "no second poll chain, so a phone stays within two connections"


def t_a_failing_data_poll_backs_off_and_an_answer_resets_it():
    got = _run("[100, 200, 400, 800, 1600, 2000].map(P.retryDelay)")
    if got is not None:
        assert got == [200, 400, 800, 1600, 2000, 2000], f"each failure doubles the wait up to 2 s: {got}"
    src = _text(PAGE)
    assert "fetchData().then(show, lost).then(later, later)" in src and "setTimeout(poll, dataWait)" in src, \
        "a /data poll waits the backoff before the next one"
    show = re.search(r"function show\(data\) \{(.*?)\n  \}", src, re.S).group(1)
    lost = re.search(r"function lost\(\) \{(.*?)\n  \}", src, re.S).group(1)
    assert "dataWait = P.retryDelay(dataWait);" in lost and "dataWait = DATA_POLL_MS;" in show, \
        "a failure grows the wait and any answer of the sender resets it"


def t_only_a_refusal_makes_the_settings_read_only():
    src = _text(PAGE)
    assert "remote = r.status === 403;" in src, "a 403 from /settings means another device"
    assert "var local = !!settings && !remote;" in src and '$("readonly").hidden = !remote;' in src, \
        "a timeout or a refused connection keeps the driver's own settings editable"


def t_the_page_builds_no_markup_from_data():
    src = _text(PAGE)
    for call in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write"):
        assert call not in src, "the page builds elements and sets textContent, never %s" % call


def t_settings_go_only_with_the_run_token_and_status_keeps_the_view_token():
    src = _text(PAGE)
    assert '"X-Sender-Token": runToken' in src, "a settings change carries the run token in its header"
    assert 'timed("/settings")' in src, "the page reads /settings without the view token in the URL"
    assert 'timed("/status" + query)' in src and 'timed("/log" + query)' in src, \
        "a phone with the view token reads the status and the log"
    assert "setInterval" not in src, "every poll waits for the last one"



def t_the_stop_button_ends_the_run_only_from_the_drivers_device():
    src = _text(PAGE)
    assert 'id="stop-go"' in src and ">Stop sender<" in src, "the Sender card has a Stop sender button"
    assert re.search(r'timed\("/quit", \{method: "POST".*?"X-Sender-Token": runToken', src, re.S), \
        "Stop sender posts /quit with the run token, as --stop does"
    assert '$("stop-go").hidden = !local || stopped;' in src, \
        "a phone on the network gets no Stop sender, and a stopped run hides it"


def t_the_event_block_shows_only_on_the_device_that_runs_a_practice_start():
    ev = {"joined": False, "host": None, "ended": None}
    joined = {"joined": True, "host": "race.example.ts.net", "ended": None}
    ended = {"joined": False, "host": None, "ended": "Race Control rejected your registration"}
    got = _run("[P.eventBlock(false, %s, null), P.eventBlock(true, null, null), P.eventBlock(true, %s, null),"
               " P.eventBlock(true, %s, %s), P.eventBlock(true, %s, %s), P.eventBlock(true, %s, null)]" % (
                   json.dumps(joined), json.dumps(ev), json.dumps(joined), json.dumps(_event(rc="pending")),
                   json.dumps(joined), json.dumps(dict(_event(), race_control={"state": "unknown", "entry": ""})),
                   json.dumps(ended)))
    if got is None:
        return
    assert got[0] == {"hidden": True} and got[1] == {"hidden": True}, \
        "a phone, or a run with --url and --code or --tui, shows no Event block: %r" % got[:2]
    assert got[2] == {"hidden": False, "joined": False, "text": ""}, got[2]
    assert got[3] == {"hidden": False, "joined": True,
                      "text": "Sending to the event at race.example.ts.net for Team A #1."}, got[3]
    assert got[4]["text"] == "Sending to the event at race.example.ts.net.", "no entry before the first answer: %r" % got[4]
    assert got[5]["joined"] is False and "Race Control rejected your registration" in got[5]["text"] \
        and "invite page" in got[5]["text"], "an ended code says why and what to do: %r" % got[5]


def t_the_event_block_pastes_the_command_and_hides_on_a_phone():
    src = _text(PAGE)
    for needle in ('id="event-card"', 'id="event-input"', 'id="event-join"', 'id="event-leave"', 'id="event-note"',
                   "Paste the command from the invite page", ">Join<", ">Leave event<"):
        assert needle in src, "the Settings Event block has %s" % needle
    assert "hidden" in src[src.index('id="event-card"'):src.index('id="event-card"') + 40], \
        "the block starts hidden, so a phone never shows it before the settings answer"
    assert 'send({join: ' in src and 'send({leave: true}' in src, "join and leave go through the settings POST"
    assert 'note("event-note", String(settings.note), "wait")' in src, \
        "the page shows the join's note, such as an unused PlayStation address"
    assert 'P.eventBlock(local, settings && settings.event, status)' in src, \
        "the block is drawn from the local settings answer only"


def t_the_signup_block_offers_the_other_segments_and_says_what_waits():
    su = {"segment": "Q1 A", "segments": ["Q1 A", "SP"], "next": None}
    got = _run("[P.signupBlock(false, %s), P.signupBlock(true, null), P.signupBlock(true, %s),"
               " P.signupBlock(true, %s), P.signupBlock(true, %s), P.signupBlock(true, %s),"
               " P.signupBlock(true, %s), P.signupBlock(true, %s)]" % (
                   json.dumps(su), json.dumps(su),
                   json.dumps(dict(su, next={"segment": "SP", "state": "pending"})),
                   json.dumps(dict(su, next={"segment": "SP", "state": "approved"})),
                   json.dumps(dict(su, next={"segment": "SP", "state": "rejected"})),
                   json.dumps(dict(su, segments=[], segment=None)),
                   json.dumps(dict(su, next={"segment": "SP", "state": "ended"}))))
    if got is None:
        return
    assert got[0] == {"hidden": True} and got[1] == {"hidden": True}, \
        "a phone, or a run without an event code, shows no sign-up: %r" % got[:2]
    assert got[2] == {"hidden": False, "text": "Registered for Q1 A.", "options": ["SP"], "note": "", "tone": "",
                      "canSwitch": False}, got[2]
    assert got[3]["note"] == "Signed up for SP: waiting for Race Control." and not got[3]["canSwitch"], got[3]
    assert got[4]["note"] == "Race Control approved SP. Press Switch now once Q1 A is over." \
        and got[4]["tone"] == "ok" and got[4]["canSwitch"], "only an approved sign-up offers the switch: %r" % got[4]
    assert got[5]["note"] == "Race Control rejected the sign-up for SP." and got[5]["tone"] == "bad", got[5]
    assert got[6] == {"hidden": True}, "an event without stints or segments offers no sign-up: %r" % got[6]
    assert got[7]["note"] == "The sign-up for SP no longer counts: sign up again." and got[7]["tone"] == "bad", got[7]


def t_the_signup_block_posts_the_segment_through_the_settings():
    src = _text(PAGE)
    for needle in ('id="signup-card"', 'id="signup-where"', 'id="signup-pick"', 'id="signup-go"', 'id="signup-note"',
                   ">Sign up<", 'id="signup-switch"', ">Switch now<"):
        assert needle in src, "the Settings sign-up block has %s" % needle
    assert "hidden" in src[src.index('id="signup-card"'):src.index('id="signup-card"') + 40], \
        "the block starts hidden, so a phone never shows it"
    assert "send({segment: " in src and "send({switch: true}" in src, "sign-up and switch go through the settings POST"
    assert "P.signupBlock(local, settings && settings.signup)" in src, \
        "the block is drawn from the local settings answer only"


def t_a_handed_command_fills_the_join_with_the_host_the_sender_reads_and_never_joins_by_itself():
    cmd = "python3 racecast-sender.py --url https://race.example.ts.net/console/drive/ingest --code D1:a.b"
    joined = {"joined": True, "host": "old.example.ts.net", "ended": None}
    free = {"joined": False, "host": None, "ended": None}
    got = _run("[P.handoverCommand(%s), P.handoverCommand('#view'), P.handoverCommand('#join=%%E0%%A4%%A'),"
               " P.handoverCommand('#full#join=x'), P.handoverAdvice(true, %s, 'race.example.ts.net'),"
               " P.handoverAdvice(true, %s, 'race.example.ts.net'), P.handoverAdvice(false, null, null)]" % (
                   json.dumps("#join=" + urllib.parse.quote(cmd, safe="")), json.dumps(free), json.dumps(joined)))
    if got is None:
        return
    assert got[0] == cmd and got[1] is None and got[2] is None, "only a readable #join= fragment hands over: %r" % got[:3]
    assert got[3] is None, "#join= counts only at the start of the fragment"
    assert got[4] == {"fill": True, "text": "A link put a command for the event at race.example.ts.net here. "
                                            "Press Join only if it comes from your invite page."}, got[4]
    assert got[5]["fill"] and "instead of the one at old.example.ts.net" in got[5]["text"], got[5]
    assert got[6]["fill"] is False and "device that runs the sender" in got[6]["text"], got[6]
    src = _text(PAGE)
    assert "invite page:" not in src.lower(), "any web page can set the link, so the page never claims it came from the invite page"
    assert "send({check: " in src and "settings.check.host" in src, \
        "the host shown is the one the sender's own join parser reads, not one the page guesses"
    shown = src[src.index("if (handoverShown) {"):][:400]
    assert 'if (handoverShown.fill) $("event-out").hidden = false;' in shown, \
        "a run already in an event shows the Join box the note asks for"
    assert "handoverShown = null;" in src[src.index('$("event-leave").addEventListener'):][:200], \
        "Leave drops the handed command's note"
    assert "history.replaceState" in src, "the fragment leaves the address bar, so a reload does not hand over again"
    assert 'send({join: ' in src and "handover" in src[src.index('$("event-join").addEventListener'):][:600], \
        "the handed command joins only through the Join button"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")


def t_the_bar_says_to_start_the_updated_sender_instead_of_no_status():
    got = _run("[P.bar(null, 0, false, true), P.bar(null, 0, false, false)]")
    if got is None:
        return
    updated, gone = got
    assert updated == [{"key": "none", "tone": "wait", "text": "Updated: start the sender again"}], updated
    assert gone == [{"key": "none", "tone": "bad", "text": "Status not available"}], gone
    assert "Date.now() < switching, !!installed)" in _text(PAGE), "the bar knows the sender was updated"


def t_a_preview_rows_date_never_breaks_apart():
    src = _text(PAGE)
    assert ".prow .day{white-space:nowrap" in src, "the date keeps one line"
    assert 'day.className = "day"' in src, "the row puts its date in the nowrap span"
