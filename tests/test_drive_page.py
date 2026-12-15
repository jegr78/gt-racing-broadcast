#!/usr/bin/env python3
"""The driver invite page's sender command (src/console/drive.html), run under node.
Run: python3 tests/test_drive_page.py"""
import json, os, shutil, subprocess, urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(ROOT, "src", "console", "drive.html")


def _call(expr):
    """Evaluate `expr` beside the page's senderArgs; None where node is missing."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    i = html.index("function consoleProblem(")
    j = html.index("function senderArgs(")
    src = html[i:html.index("\n  }\n", j) + 4]
    out = subprocess.run([node, "-"], input=f"{src}\nconsole.log(JSON.stringify({expr}));",
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=True, timeout=30).stdout
    return json.loads(out)


BASE = "--url https://h.example/console/drive/ingest --code C1"


def t_without_a_console_address_the_command_is_unchanged():
    got = _call("senderArgs('https://h.example', 'C1', '')")
    if got is not None:
        assert got == BASE, f"an empty field must leave the command as registered: {got}"


def t_a_console_address_goes_into_the_command():
    got = _call("senderArgs('https://h.example', 'C1', ' 192.168.1.20 ')")
    if got is not None:
        assert got == BASE + " --console 192.168.1.20", \
            f"the PlayStation IP must reach the command for a-Shell: {got}"


def t_only_a_plain_ipv4_address_reaches_the_shell():
    for bad in ("192.168.1.256", "192.168.1", "1.2.3.4; rm -rf ~", "ps5.local", "01.2.3.4",
                "0.0.0.0", "255.255.255.255", "127.0.0.1", "224.0.0.1"):
        got = _call(f"senderArgs('https://h.example', 'C1', {json.dumps(bad)})")
        if got is None:
            return
        assert got is False, f"{bad!r} must never be pasted into a shell command: {got}"


def t_the_iphone_command_carries_the_terminal_dashboard():
    got = _call("['ios', 'android', 'linux'].map(p => senderCommand(p, 'ARGS'))")
    if got is None:
        return
    assert got[0] == "python3 racecast-sender.py ARGS --tui", f"a-Shell must stay in front, so the iPhone gets --tui: {got[0]}"
    assert not any("--tui" in c for c in got[1:]), f"only the iPhone draws in the terminal: {got[1:]}"


def t_the_android_command_keeps_termux_awake():
    got = _call("senderCommand('android', 'ARGS')")
    if got is not None:
        assert got == "termux-wake-lock; python3 racecast-sender.py ARGS", \
            f"Android pauses Termux without the wake lock, as the setup page runs it: {got}"


def t_a_phone_gets_python_and_the_script_with_one_command():
    url = "https://h.example/console/drive/sender.py?i=INV"
    got = _call(f"['android', 'ios', 'linux', 'win', 'mac'].map(p => setupCommand(p, {json.dumps(url)}))")
    if got is None:
        return
    android, ios, *others = got
    get = f'curl -fLo racecast-sender.py "{url}"'
    assert android == "pkg install -y python curl && " + get, f"Termux ships without Python: {android}"
    assert ios == get, f"a-Shell has Python and curl, it only needs the script: {ios}"
    assert others == [None, None, None], f"a computer downloads in its browser: {others}"


def t_a_non_lan_address_says_why_it_is_refused():
    got = _call("[consoleProblem('127.0.0.1'), consoleProblem('224.0.0.1'), "
                "consoleProblem('192.168.1'), consoleProblem('192.168.1.20')]")
    if got is not None:
        loop, multicast, short, ok = got
        assert "home network" in loop and loop == multicast, f"a non-LAN address needs its reason: {got}"
        assert "four numbers" in short and ok == "", f"a malformed address keeps its own hint: {got}"


def _view(code, body):
    """statusView(code, body) of the page under node; None where node is missing."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    i = html.index("  function statusView(")
    src = html[i:html.index("\n  }\n", i) + 4]
    out = subprocess.run([node, "-"], input=f"{src}\nconsole.log(JSON.stringify(statusView({code}, {json.dumps(body)})));",
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=True, timeout=30).stdout
    return json.loads(out)


def t_the_status_shows_each_state_of_the_registration():
    got = _view(200, {"state": "quiet", "entry": "Team A #1", "segment": "Stint 2", "name": "Max", "quiet_s": 42})
    if got is None:
        return
    assert got["label"] == "No data" and "for 42 s" in got["text"] and got["who"] == "Team A #1 · Stint 2 · Max", got
    assert not got["stop"], "a quiet sender may come back, so the page keeps asking"
    for state, label in (("pending", "Waiting"), ("approved", "Approved"), ("receiving", "Live")):
        assert _view(200, {"state": state})["label"] == label, state


def t_a_final_state_ends_the_polling_and_forgets_the_code():
    for code, body in ((200, {"state": "rejected"}), (200, {"state": "disconnected"}), (403, {"error": "x"})):
        got = _view(code, body)
        if got is None:
            return
        assert got["stop"] and got["forget"] and got["cls"] == "bad", (code, body, got)


def t_an_answer_the_page_cannot_read_never_shows_as_waiting():
    for code, body in ((429, {"error": "too many"}), (500, None), (404, {"error": "not found"}),
                       (0, None), (200, {"state": "new-thing"})):
        got = _view(code, body)
        if got is None:
            return
        assert got["error"] and got["label"] == "Unknown" and not got["stop"], (code, body, got)


def _segments(data, entry):
    """segmentsFor(data, entry) from the page; None where node is missing."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    i = html.index("function segmentsFor(")
    src = html[i:html.index("\n  }\n", i) + 4]
    out = subprocess.run([node, "-"], input=f"{src}\nconsole.log(JSON.stringify(segmentsFor({json.dumps(data)}, "
                                             f"{json.dumps(entry)})));",
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=True, timeout=30).stdout
    return json.loads(out)


def t_a_qualifying_plan_lists_only_the_entrys_segments():
    data = {"segments": ["Q1 A", "Q1 B", "SP"], "entry_segments": {"Team A #1": ["Q1 A"], "Team B #2": []}}
    got = _segments(data, "Team A #1")
    if got is None:
        return
    assert got == ["Q1 A"], f"the select offers the team's own segments: {got}"
    assert _segments(data, "Team B #2") == [], "a team without a segment gets none"
    assert _segments(data, "Unknown") == [], "an entry the plan does not name gets none"
    assert _segments({"segments": ["Stint 1", "Stint 2"]}, "Team A #1") == ["Stint 1", "Stint 2"], \
        "without a plan every listed label stays on offer"


def _js(fns, expr):
    """Evaluate `expr` beside the page's functions `fns`; None where node is missing."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    src = ""
    for fn in fns:
        i = html.index(f"function {fn}(")
        src += html[i:html.index("\n  }\n", i) + 4]
    out = subprocess.run([node, "-"], input=f"{src}\nconsole.log(JSON.stringify({expr}));",
                         capture_output=True, text=True, encoding="utf-8", errors="replace",
                         check=True, timeout=30).stdout
    return json.loads(out)


def t_an_entry_without_segments_shows_a_message_instead_of_the_select():
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    assert 'id="segNone"' in html, "the page names why an entry cannot sign up"
    plan = {"entry_segments": {"A": ["Q1"], "B": []}}
    got = _js(("segmentsFor", "noSegments"), f"[noSegments({json.dumps(plan)}, true, 'B'), noSegments({json.dumps(plan)}, true, 'A'),"
                            f" noSegments({json.dumps(plan)}, true, ''), noSegments({{}}, true, 'B'),"
                            f" noSegments({json.dumps(plan)}, false, 'B')]")
    if got is None:
        return
    assert got == [True, False, False, False, False], \
        f"only a picked entry without segments under a plan gets the note: {got}"


_FAKE_DOM = r"""
const els = {};
function el(id) {
  if (!els[id]) els[id] = {id, value: '', hidden: false, disabled: false, textContent: '', className: '',
    options: [], dataset: {}, handlers: {},
    appendChild(o) { this.options.push(o); },
    replaceChildren(...xs) { this.options = xs; this.value = ''; },
    addEventListener(t, f) { this.handlers[t] = f; }, scrollIntoView() {}};
  return els[id];
}
globalThis.Option = function (text, value) { this.text = text; this.value = value; };
globalThis.document = {getElementById: el, hidden: false, addEventListener() {}};
globalThis.location = {search: '?i=INV', origin: 'https://h.example'};
globalThis.localStorage = {getItem() { return null; }, setItem() {}, removeItem() {}};
globalThis.navigator = {userAgent: 'Linux', maxTouchPoints: 0};
const answers = ANSWERS;
let calls = 0;
globalThis.fetch = async url => {
  const d = answers[Math.min(calls, answers.length - 1)];
  if (String(url).startsWith('/console/drive/data')) calls++;
  return {ok: true, status: 200, json: async () => d};
};
"""


def _page_after_forget(answers, pick):
    """Run the whole page under a fake DOM: load, pick `pick`, press Register again."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    script = html[html.index("(() => {"):html.rindex("})();") + 5]
    tick = "await new Promise(r => setTimeout(r, 0));"
    js = (_FAKE_DOM.replace("ANSWERS", json.dumps(answers)) + "(async () => {\n" + script + "\n" + tick
          + f"el('entry').value = {json.dumps(pick)}; el('entry').handlers.change();"
          + "el('forget').handlers.click();" + tick + tick
          + "console.log(JSON.stringify({calls, entry: el('entry').value,"
          + " entries: el('entry').options.map(o => o.value), segments: el('segment').options.map(o => o.value)}));"
          + "})();")
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def t_register_again_reloads_the_segments_the_team_may_sign_up_for():
    base = {"entries": ["A #1", "B #2"], "multi_lobby": True, "mode": "qualifying",
            "segments": ["Q1 A", "Q1 B", "SP"]}
    q1 = dict(base, entry_segments={"A #1": ["Q1 A"], "B #2": ["Q1 B"]})
    sp = dict(base, entry_segments={"A #1": ["Q1 A", "SP"], "B #2": ["Q1 B"]})
    got = _page_after_forget([q1, sp], "A #1")
    if got is None:
        return
    assert got["calls"] == 2, f"Register again asks the relay for the invite data again: {got}"
    assert got["segments"] == ["", "Q1 A", "SP"], f"the Super Pole confirmed since Q1 is on offer: {got}"
    assert got["entries"] == ["", "A #1", "B #2"], f"the entry list is rebuilt, not appended to: {got}"
    assert got["entry"] == "A #1", f"the driver's entry stays picked: {got}"



def t_the_page_hands_the_command_to_a_sender_on_this_device():
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    assert 'id="handover"' in html and "Open in my running sender" in html, "the page offers the handover next to Copy"
    cmd = "python3 racecast-sender.py " + BASE + " --console 192.168.1.20"
    got = _js(("handoverLink",), f"[handoverLink('linux', {json.dumps(cmd)}), handoverLink('ios', 'python3 x --tui')]")
    if got is None:
        return
    assert got[0] == "http://127.0.0.1:33780/#join=" + urllib.parse.quote(cmd, safe=""), \
        f"the command travels in the fragment, which never reaches a server: {got[0]}"
    assert got[1] is None, "an iPhone runs the terminal dashboard, so it gets no link"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
