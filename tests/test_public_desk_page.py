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
                      "notesBtn", "program", "program-card"}, ids
    assert {"history-state", "lap-b", "chart", "map", "pin-note"} <= ids
    assert 'href="/console"' not in html and "<script src" not in html, "one page, no way into the console"
    for route in ("/chat/data", "/chat/send", "/race-engineer/pin", "/cockpit/program"):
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


# Rows of tiles whose right edge or neighbouring column ends short of its row.
GAPS = """() => {
  const box = (e) => e.getBoundingClientRect(), out = [];
  const shown = (e) => [...e.children].filter((c) => box(c).height > 0);
  for (const id of ['.live-grid', '.headline', '#plots', '#context-grid']) {
    const row = document.querySelector(id), kids = shown(row);
    const last = Math.max(...kids.map((k) => box(k).bottom));
    const foot = kids.filter((k) => Math.abs(box(k).bottom - last) < 3);
    if (Math.abs(Math.max(...foot.map((k) => box(k).right)) - box(row).right) > 3) out.push(id + ' ends short');
  }
  const side = shown(document.querySelector('#live-side')).at(-1), left = shown(document.querySelector('.live-main')).at(-1);
  if (innerWidth > 1100 && Math.abs(box(side).bottom - box(left).bottom) > 12) out.push('columns differ by ' + Math.round(box(side).bottom - box(left).bottom));
  return out;
}"""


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
        self.link, self.stop, self.bytes = LINK, threading.Event(), 0

        def connect(url, headers, timeout):
            conn = ws_client.WsClient.connect(url.replace("wss://", "ws://"), headers, timeout)
            send = conn._send

            def counted(opcode, payload):
                self.bytes += len(payload)
                send(opcode, payload)
            conn._send = counted
            return conn
        self.pub = pp.DeskPublisher(lambda: th.Settings(self.url, KEY), lambda: self.link, lambda: feed,
                                    connect=connect)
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


def _dress(rig):
    """Dashboard values, inputs and shift points for a screenshot."""
    import math
    dash = {"speed_mps": 61.4, "gear": 5, "rpm": 7240, "throttle": .92, "brake": 0.0, "lap_clock_s": 9.412,
            "predicted_s": 15.83, "best_s": 16.0, "delta_s": -.17, "delta_trend": "down", "ref_s": 16.0,
            "tyre_now": [78.2, 81.4, 76.9, 79.3], "tyre_bands": [70, 85, 95],
            "fuel": {"level": 62.4, "per_lap": 3.21, "laps_left": 19.4, "time_left_s": 2140}}
    snap = rig.service.snapshot
    shifts = {"reference": {"kind": "estimate", "ratio_source": "decoded transmission",
                            "targets": [{"gear": g, "rpm": 7600 - 60 * g} for g in range(1, 6)]},
              "upshifts": [{"from_gear": g, "pre_cut_rpm": 7480 - 55 * g, "deviation_rpm": -120 + 5 * g} for g in range(1, 5)]}

    def dressed(*a):
        s = snap(*a)
        s["instruments"] = dict(s["instruments"], race_position=3, car_count=16)
        s["receipt"] = dict(s["receipt"], state="live", packet_age_s=.02)
        return dict(s, dash=dash, shifts=shifts)
    rig.service.snapshot = dressed

    def trace(since):
        now = time.monotonic()
        ts = [round(now - 5 + i / 30, 3) for i in range(150)]
        return {"samples": [{"t": t, "throttle": max(0, min(1, .6 + .6 * math.sin(t * 2))),
                             "brake": max(0, -math.sin(t * 2) - .2)} for t in ts if since is None or t > since]}
    rig.service.trace = trace


def t_a_guest_sees_the_running_and_the_completed_laps():
    deno = shutil.which("deno")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        deno = None
    if not deno:
        assert not os.environ.get("PUBLIC_DESK_REQUIRE_BROWSER"), "the guests' page needs Playwright and deno here"
        print("  (Playwright or deno unavailable; the guests' page is not checked)")
        return
    with _Rig() as rig:
        if os.environ.get("PUBLIC_DESK_SHOT"):
            _dress(rig)
        host = _Host(rig.feed, deno)
        try:
            _wait(lambda: host.pub.status()["connected"] and host.pub._held, "the publisher fills the room")
            with sync_playwright() as p:
                browser = p.chromium.launch()
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                problems = []
                asked = []
                tab.on("request", lambda r: asked.append(r.url))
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
                shot = os.environ.get("PUBLIC_DESK_SHOT")
                if shot:
                    tab.check("#follow"); time.sleep(3)
                    for name, w in (("", 1440), ("-1100", 1100), ("-390", 390)):
                        tab.set_viewport_size({"width": w, "height": 900}); time.sleep(1)
                        tab.screenshot(path=shot.replace(".png", name + ".png"), full_page=True)
                for width in (1440, 1100, 390):
                    tab.set_viewport_size({"width": width, "height": 900})
                    gaps = tab.evaluate(GAPS)
                    assert not gaps, f"{width} px: the crew parts leave no hole: {gaps}"
                host.link = None
                host.pub.wake()
                _wait(lambda: tab.evaluate("document.querySelector('#status').textContent.includes('has ended')"), "the end of the link")
                assert tab.locator("#protected").is_hidden(), "nothing stays on screen after the event"
                assert not problems, problems
                assert not [u for u in asked if "favicon" in u], "each guest costs no request for an icon"
                browser.close()
        finally:
            host.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
