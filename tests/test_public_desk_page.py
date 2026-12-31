#!/usr/bin/env python3
"""The guests' page of the public Race Engineer desk (#1714): the build, and end to end the
real publisher, the real Worker code and a browser.
Run: python3 tests/test_public_desk_page.py"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import public_desk_page as page  # noqa: E402
import public_desk_publish as pp  # noqa: E402
import timing_host as th  # noqa: E402
import ws_client  # noqa: E402
from test_public_desk import _Rig  # noqa: E402

LINK, KEY = "linkAAAAAAAAAAAAAAAAAAAA", "publish-key-1-long-enough"


def _read(*parts):
    with open(os.path.join(ROOT, "src", *parts), encoding="utf-8") as fh:
        return fh.read()


def _page(source=None):
    return page.build(source or _read("console", "race-engineer.html"), _read("ui", "telemetry-widgets.js"),
                      _read("console", "public-desk.js"))


def t_the_guests_page_has_no_crew_parts():
    html = _page()
    ids = set(re.findall(r'id="([^"]+)"', html))
    assert not ids & {"chatlog", "chatin", "chat-form", "pin-toggle", "reference-source", "notes", "references",
                      "notesBtn"}, ids
    assert {"history-state", "lap-b", "chart", "map", "program", "pin-note"} <= ids
    assert 'href="/console"' not in html and "<script src" not in html, "one page, no way into the console"
    for route in ("/chat/data", "/chat/send", "/race-engineer/pin"):
        assert route not in html, route
    assert ".send(" not in _read("console", "public-desk.js"), "the page never sends anything"


def t_a_changed_desk_page_stops_the_deploy():
    source = _read("console", "race-engineer.html")
    for broken in (source.replace("<!--crew-->", ""), source.replace("telemetry-widgets.js", "other.js")):
        try:
            _page(broken)
        except ValueError:
            continue
        raise AssertionError("a page with crew parts must never be deployed")


class _Host:
    """The real Worker behind loopback sockets, and a publisher connected to it."""

    def __init__(self, feed, deno):
        self.dir = tempfile.TemporaryDirectory()
        path = os.path.join(self.dir.name, "page.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_page())
        self.proc = subprocess.Popen(
            [deno, "run", "--no-check", "--no-prompt", "--allow-net=127.0.0.1", f"--allow-read={self.dir.name}",
             os.path.join(HERE, "timing-host", "serve_worker.js"), KEY, path],
            stdout=subprocess.PIPE, text=True, errors="replace")
        self.url = "http://127.0.0.1:" + self.proc.stdout.readline().strip()
        self.link, self.stop, self.bytes, self.still = LINK, threading.Event(), 0, None

        def connect(url, headers, timeout):
            conn = ws_client.WsClient.connect(url.replace("wss://", "ws://"), headers, timeout)
            send = conn._send

            def counted(opcode, payload):
                self.bytes += len(payload)
                send(opcode, payload)
            conn._send = counted
            return conn
        self.pub = pp.DeskPublisher(lambda: th.Settings(self.url, KEY), lambda: self.link, lambda: feed,
                                    lambda: self.still, connect=connect)
        self.thread = threading.Thread(target=self.pub.run, args=(self.stop,), daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.pub.wake()
        self.thread.join(5)
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.dir.cleanup()


def _wait(check, what, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError(f"timed out: {what}")


def t_a_guest_sees_the_running_and_the_completed_laps():
    deno = shutil.which("deno")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        deno = None
    if not deno:
        print("  (Playwright or deno unavailable; the guests' page is not checked)")
        return
    with _Rig() as rig:
        host = _Host(rig.feed, deno)
        try:
            _wait(lambda: host.pub.status()["connected"] and host.pub._held, "the publisher fills the room")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                host.still = tab.screenshot(type="jpeg", quality=50)
                problems = []
                tab.on("pageerror", lambda e: problems.append(str(e)))
                tab.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
                tab.goto(f"{host.url}/e/{LINK}")
                _wait(lambda: tab.evaluate("document.querySelectorAll('#chart path[stroke=\"#ffd08a\"]').length === 1"), "the running lap is drawn")
                _wait(lambda: tab.evaluate("document.querySelectorAll('#lap-b option').length >= 3"), "the completed laps are listed")
                assert tab.locator("#lap-a").is_disabled(), "a guest reads the reference, the engineer sets it"
                done = next(r for r in rig.store.history()["laps"] if r["comparison_eligible"])
                tab.select_option("#lap-b", done["id"])
                _wait(lambda: tab.evaluate("document.querySelector('#selection-summary').textContent.includes('compared with A')"), "the comparison of a completed lap")
                assert tab.locator("#delta-chart path").count() >= 2, "a completed lap comes with its comparison"
                _wait(lambda: tab.evaluate("document.querySelector('#program').src.startsWith('data:image/jpeg')"), "the OBS still")
                shot = os.environ.get("PUBLIC_DESK_SHOT")
                if shot:
                    tab.screenshot(path=shot, full_page=True)
                host.link = None
                host.pub.wake()
                _wait(lambda: tab.evaluate("document.querySelector('#status').textContent.includes('has ended')"), "the end of the link")
                assert tab.locator("#protected").is_hidden(), "nothing stays on screen after the event"
                assert not problems, problems
                browser.close()
        finally:
            host.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
