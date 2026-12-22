#!/usr/bin/env python3
"""End-to-end / regression harness: stand up the relay + Control Center from
src/ and assert the live HTTP surface. Synthetic mode is the default and runs in
CI with no real Sheet, cookies, OBS or Tailscale; --real-league NAME is local-only.

Maintainer tool, not shipped. Stdlib only."""
import argparse, contextlib, importlib.util, json, os, shutil, signal, socket, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import e2e_checks as E
import e2e_visual as V
from http_server import NumericThreadingHTTPServer as ThreadingHTTPServer
import console_auth
import gt7_data
import e2e_safety


def _csv_server(files):
    """Serve each {path: csv_text} entry over loopback HTTP; returns (server, base_url)."""
    bodies = {p: t.encode() for p, t in files.items()}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            body = bodies.get(self.path.split("?", 1)[0])
            if body is None:
                self.send_response(404); self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/csv"); self.end_headers()
            self.wfile.write(body)
    srv = ThreadingHTTPServer(("127.0.0.1", E.free_port()), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def _spawn(argv, env, log, cwd=ROOT):
    """Spawn a child in its own process group so teardown kills the tree.
    stdout and stderr are captured to the file path *log*. *cwd* is ROOT for the
    src/ dev path; binary mode runs from the copied binary's isolated app dir."""
    fh = open(log, "wb")  # noqa: SIM115  handle outlives this fn; closed in _kill
    kw = {}
    if os.name == "posix":
        kw["start_new_session"] = True
    try:
        command=[sys.executable,os.path.join(ROOT,'tools','e2e_child.py'),str(e2e_safety.MAX_SECONDS),'--',*argv]
        p = subprocess.Popen(command, cwd=cwd, env=env, stdin=subprocess.PIPE,
                             stdout=fh, stderr=subprocess.STDOUT, **kw)
    except BaseException:
        fh.close()
        raise
    p._group = p.pid if os.name == "posix" else None
    p._supervised = True
    p._logfh = fh  # keep the handle so teardown can close it
    return p


def _resolve_binary(args, tmp):
    """Locate, and optionally build, the frozen racecast binary and copy it into
    an isolated temp app-home so its side-effect files (.env, the seeded
    profiles/example, runtime/) land in the throwaway dir rather than dist/bin.
    Returns the copied executable's path. The binary uses dirname(exe) as its app
    home (racecast._app_home), which is why the copy is what gets driven."""
    src = args.binary or E.default_binary_path(ROOT)
    if args.build:
        print("building the binary (tools/build-binary.py)...", flush=True)
        rc = subprocess.call([sys.executable,
                              os.path.join(ROOT, "tools", "build-binary.py"),
                              "--version", "e2e"])
        if rc != 0:
            raise RuntimeError("tools/build-binary.py failed")
        src = args.binary or E.default_binary_path(ROOT)
    if not os.path.exists(src):
        raise RuntimeError(
            f"binary not found: {src}\n"
            "  Build it first: python3 tools/build-binary.py  (or pass --build).")
    app = os.path.join(tmp, "app")
    os.makedirs(app, exist_ok=True)
    dst = os.path.join(app, E.binary_name())
    shutil.copy2(src, dst)
    os.chmod(dst, 0o700)   # owner rwx only; the harness spawns it as this user
    return dst


def _kill(p):
    """Stop only our owned process tree, then reap the leader and close its log."""
    if p is None:
        return
    if type(p.pid) is not int or p.pid<=1 or os.name=='posix' and p.pid==os.getpgrp():
        raise RuntimeError('Refusing an unsafe E2E process identity')
    if getattr(p,'_supervised',False) is True:
        try:
            if p.stdin is not None and not p.stdin.closed:p.stdin.close()
            code=p.wait(timeout=15)
            if code not in (0,124):raise RuntimeError('E2E supervisor reported failure; logs retained')
        finally:
            if getattr(p,'_logfh',None):p._logfh.close()
        return
    group = getattr(p, "_group", None)
    if os.name=='posix' and group is not None and (type(group) is not int or group!=p.pid):
        raise RuntimeError('Refusing an unowned E2E process group')
    try:
        if os.name == "posix" and group is not None:
            # The leader can already have exited while descendants still hold sockets.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(group, signal.SIGTERM)
        elif p.poll() is None:
            if os.name == "nt":
                # A venv python.exe can be a redirector whose child owns the relay.
                # Kill the tree while its leader still exists, before waiting on it.
                result = subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                        timeout=10, check=False)
                if result.returncode and p.poll() is None:
                    raise RuntimeError("taskkill could not stop the owned process tree")
            else:
                p.terminate()
        try:
            p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait(timeout=5)
    finally:
        if os.name == "posix" and group is not None:
            # SIGTERM may end the leader before a stubborn grandchild releases ports.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(group, signal.SIGKILL)
        if getattr(p, "_logfh", None):
            p._logfh.close()


def _cleanup(procs, servers, tmp):
    """Attempt every owner's teardown, retaining diagnostics if any stop failed."""
    failures = []
    for proc in reversed(procs):
        try:
            _kill(proc)
        except Exception as exc:  # one failed stop must not leak the remaining trees
            failures.append(type(exc).__name__ + ": " + str(exc))
    for server in servers:
        try:
            server.shutdown()
            server.server_close()
        except Exception as exc:  # still try the remaining owned servers
            failures.append(type(exc).__name__ + ": " + str(exc))
    if failures:
        raise RuntimeError("e2e teardown failed; logs retained at " + str(tmp) + ": " + "; ".join(failures))
    shutil.rmtree(tmp, ignore_errors=True)


def _wait_ready(url, timeout, proc=None, log=None):
    """Poll *url* until HTTP 200 or timeout. On timeout, dump *log* and raise."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            break
        try:
            st, _, _ = E.http_request(url, timeout=2)
            if st == 200:
                return
        except Exception:
            pass  # not up yet; keep polling
        time.sleep(0.3)
    detail = ""
    if log and os.path.exists(log):
        with open(log, "rb") as fh:
            detail = fh.read()[-2000:].decode("utf-8", "replace")
    raise RuntimeError(f"service not ready at {url} within {timeout}s\n--- child log ---\n{detail}")


def _wait_port(port, timeout):
    """Block until 127.0.0.1:*port* accepts a TCP connection or *timeout* seconds pass."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", port), 0.5):
            return
        time.sleep(0.1)
    raise RuntimeError(f"port {port} not ready after {timeout}s")


SCHEDULE_ROWS = [
    ("https://www.youtube.com/watch?v=aaaaaaaaaaa", "Alice", "Stint 1"),
    ("https://www.twitch.tv/bobcaster", "Bob", "Stint 2"),
]

# Rita is crew only, so her token carries race_control and nothing else.
CREW_ROWS = [("Rita", "", "", "", "x")]

PROBE_JS = os.path.join(ROOT, "tools", "visual-probe.js")
ALLOWLIST = os.path.join(ROOT, "tools", "visual-allowlist.json")
PLAYWRIGHT_HINT = ("pip install playwright==1.63.0 && python -m playwright install chromium "
                   "(see tools/CLAUDE.md)")


# The rendered checks load the cockpit page in a real browser and assert its state
# pills render, which the stdlib HTTP checks cannot see. Playwright is never a hard
# dependency: CI runs tools/e2e.py without --playwright, and when Playwright is
# unavailable the block degrades to SKIP results via E.classify_capability, so the
# exit code stays governed by the API checks alone.

def _playwright_available():
    """True only when Playwright's sync API imports and a Chromium browser
    launches. A missing package, a missing browser binary or any launch failure
    all read as unavailable, so the rendered checks skip."""
    try:
        from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    except Exception:
        return False
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            browser.close()
        return True
    except Exception:
        return False


def _render_pill(ctx, name, selector, what, headed=False, slowmo=0):
    """Load the authenticated cockpit page in Chromium and assert *selector* is
    attached and visible. Returns a CheckResult. Only ever called when
    _playwright_available() is True, so this body is dead code in a browserless
    environment. *headed* makes the browser a visible window and *slowmo* slows
    each action in milliseconds so the run is watchable. When headed, the page is
    held briefly so it is seen before the browser closes."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    url = ctx.relay_url + "/cockpit?t=" + ctx.token
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
            try:
                page = browser.new_page()
                page.goto(url, wait_until="domcontentloaded")
                # The page polls /cockpit/data, then fills the pill in, so wait
                # for the element to be attached and visible.
                page.wait_for_selector(selector, state="visible", timeout=10000)
                if headed:
                    page.wait_for_timeout(2500)   # let a human see the rendered pill
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001  a render failure is a check failure
        return E.CheckResult(name, "fail", f"{what}: {type(exc).__name__}: {exc}")
    return E.CheckResult(name, "pass", "")


def render_tally_pill(ctx, headed=False, slowmo=0):
    """The ON-AIR / UP-NEXT tally pill (#tally) renders on the cockpit page."""
    return _render_pill(ctx, "render_tally_pill", "#tally", "tally pill", headed, slowmo)


def render_funnel_pill(ctx, headed=False, slowmo=0):
    """The funnel-delivered identity pill (#who) renders on the cockpit page,
    confirming the token auth resolved a streamer. The page only shows it once
    /cockpit/data has authenticated the session Funnel delivered."""
    return _render_pill(ctx, "render_funnel_pill", "#who", "funnel-state pill", headed, slowmo)


def render_cockpit_phone(ctx, headed=False, slowmo=0):
    """At phone width the cockpit fits the viewport on every tab, every tab shows a card
    and the crew chat keeps its height."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    name = "render_cockpit_phone"
    url = ctx.relay_url + "/cockpit?t=" + ctx.token
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
            try:
                page = browser.new_page(viewport={"width": 390, "height": 844})
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector("#tally", state="visible", timeout=10000)
                scroll_w = page.evaluate("document.documentElement.scrollWidth")
                chat_h = page.evaluate(
                    "document.getElementById('chat').closest('.card').getBoundingClientRect().height")
                empty_tabs = []
                for tab in page.evaluate(
                        "[...document.querySelectorAll('#crewTabs button')].map(b => b.dataset.id)"):
                    page.click(f"#crewTabs button[data-id='{tab}']")
                    shown = page.evaluate("[...document.querySelectorAll('[data-tab]')]"
                                          ".filter(e => e.offsetParent !== null).length")
                    if not shown:
                        empty_tabs.append(tab)
                    scroll_w = max(scroll_w, page.evaluate("document.documentElement.scrollWidth"))
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001  a render failure is a check failure
        return E.CheckResult(name, "fail", f"{type(exc).__name__}: {exc}")
    if scroll_w > 390:
        return E.CheckResult(name, "fail", f"page is {scroll_w} px wide in a 390 px viewport")
    if chat_h < 100:
        return E.CheckResult(name, "fail", f"crew chat card is {chat_h:.0f} px high")
    if empty_tabs:
        return E.CheckResult(name, "fail", f"tabs show no card: {empty_tabs}")
    return E.CheckResult(name, "pass", "")


class _NextRecorder:
    """Collects the /next requests a page sends; the browser fills it from a callback."""

    def __init__(self):
        self.urls = []

    def on_request(self, request):
        if "/next" in request.url.split("?")[0]:
            self.urls.append(request.url)

    def sent(self):
        return list(self.urls)


def render_panel_shortcut_confirm(ctx, headed=False, slowmo=0):
    """Director Panel keyboard shortcuts (#731): with the keys switched on, one N
    press sends no /next, a confirmed second press sends exactly one, and N typed
    into a text field sends none."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    name = "render_panel_shortcut_confirm"
    nexts = _NextRecorder()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
            try:
                page = browser.new_page()
                page.on("request", nexts.on_request)
                page.goto(ctx.relay_url + "/panel", wait_until="domcontentloaded")
                page.wait_for_selector("#nextBtn", state="visible", timeout=10000)
                page.click("#kbdBtn")
                page.keyboard.press("n")
                page.wait_for_timeout(2000)                  # past the confirm window
                if nexts.sent():
                    return E.CheckResult(name, "fail", f"a single N press sent {nexts.sent()}")
                page.focus("#chatInput")                     # always visible in the rail
                if page.evaluate("document.activeElement.id") != "chatInput":
                    return E.CheckResult(name, "fail", "could not focus the chat input")
                page.keyboard.press("n")
                page.keyboard.press("n")
                page.wait_for_timeout(500)
                if nexts.sent():
                    return E.CheckResult(name, "fail", f"N typed into a text field sent {nexts.sent()}")
                page.evaluate("document.activeElement.blur()")
                page.keyboard.press("n")
                page.wait_for_timeout(200)
                page.keyboard.press("n")
                page.wait_for_timeout(1500)
                if len(nexts.sent()) != 1:
                    return E.CheckResult(name, "fail",
                                         f"a confirmed N sent {len(nexts.sent())} /next calls")
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001  a render failure is a check failure
        return E.CheckResult(name, "fail", f"{type(exc).__name__}: {exc}")
    return E.CheckResult(name, "pass", "")


def render_cockpit_graphics(ctx, headed=False, slowmo=0):
    """The cockpit's graphic card shows tiles, a tap previews in the page instead of a
    new tab, and with GRAPHICS_TAKE unset there is no take button."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    name = "render_cockpit_graphics"
    url = ctx.relay_url + "/cockpit?t=" + ctx.token
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
            try:
                context = browser.new_context(viewport={"width": 1280, "height": 900})
                page = context.new_page()
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_selector("#gfxList .gtile", state="visible", timeout=10000)
                buttons = page.locator("#gfxList .gtake").count()
                page.click("#gfxList .gthumb")
                page.wait_for_selector("dialog.gpreview[open] img", timeout=5000)
                pages = len(context.pages)
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001  a render failure is a check failure
        return E.CheckResult(name, "fail", f"{type(exc).__name__}: {exc}")
    if buttons:
        return E.CheckResult(name, "fail", f"{buttons} take buttons with GRAPHICS_TAKE off")
    if pages != 1:
        return E.CheckResult(name, "fail", f"the preview opened {pages - 1} extra tab(s)")
    return E.CheckResult(name, "pass", "")


RENDERED_CHECKS = [render_tally_pill, render_funnel_pill, render_cockpit_phone,
                   render_cockpit_graphics, render_panel_shortcut_confirm]
# A real league's relay can reach the producer's OBS, so no check that sends /next.
REAL_LEAGUE_RENDERED_CHECKS = [render_tally_pill, render_funnel_pill, render_cockpit_phone,
                               render_cockpit_graphics]


def run_rendered_checks(ctx, headed=False, slowmo=0, checks=None):
    """Run the gated Playwright rendered checks for *ctx*. Returns a list of
    CheckResults to append after the API results. Without Playwright or a browser
    every rendered check is reported as a skip, so a browserless run never fails
    here and the exit code is decided by the API checks alone. *headed* and
    *slowmo* drive a visible, watchable browser, local only."""
    available = _playwright_available()
    results = []
    for fn in RENDERED_CHECKS if checks is None else checks:
        skipped = E.classify_capability(available, fn.__name__)
        if skipped is not None:
            results.append(skipped)
            continue
        try:
            results.append(fn(ctx, headed=headed, slowmo=slowmo))
        except Exception as exc:  # noqa: BLE001  a crashing check is a failure
            results.append(E.CheckResult(fn.__name__, "fail",
                                         f"{type(exc).__name__}: {exc}"))
    return results


def _stub_tools_bin(tmp):
    """A bin dir of no-op stubs for the external tools the relay checks at
    startup. The relay hard-exits if `yt-dlp` or `streamlink` are not on PATH, and
    `ffmpeg`/`deno` are invoked by a feed pull. The synthetic schedule's URLs are
    fake, so no real stream is pulled; the stubs let the startup tool-check pass
    and make feed threads fail instantly on a runner without the real tools. They
    are prepended to PATH so the run is deterministic on a dev box that has them.
    POSIX-only: the synthetic run targets the Linux CI job, and real-league mode
    uses the operator's real PATH."""
    bindir = os.path.join(tmp, "bin")
    os.makedirs(bindir, exist_ok=True)
    for name in ("yt-dlp", "streamlink", "ffmpeg", "deno"):
        p = os.path.join(bindir, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 0\n")
        os.chmod(p, 0o700)   # owner-only: the harness spawns the relay as this user
    return bindir


def _capture_shots(ctx, outdir, headed=False, slowmo=0):
    """Write a screenshot of each visual surface to *outdir* using the same
    Playwright library the rendered checks use, a reproducible MCP-free visual
    tour of a run. Best-effort: a shot failure warns but never fails the run.
    Returns the list of written paths.

    The Control Center Home shows this machine's Tailscale IP, so the output is a
    local artifact and must not be committed."""
    if not _playwright_available():
        print(f"--shots: Playwright/browser unavailable, nothing written to {outdir}.")
        return []
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    os.makedirs(outdir, exist_ok=True)
    surfaces = [
        ("control-center", ctx.ui_url + "/"),
        ("cockpit", ctx.relay_url + "/cockpit?t=" + ctx.token),
        ("director-panel", ctx.relay_url + "/panel"),
        ("hud", ctx.relay_url + "/hud"),
    ]
    written = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
        try:
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            for name, url in surfaces:
                path = os.path.join(outdir, f"{name}.png")
                try:
                    page.goto(url, wait_until="domcontentloaded")
                    page.wait_for_timeout(1500)   # let the SPA poll its data in
                    page.screenshot(path=path, full_page=True)
                    written.append(path)
                    print(f"--shots: wrote {path}")
                except Exception as exc:  # noqa: BLE001  best-effort artifact
                    print(f"--shots: WARN could not capture {name}: "
                          f"{type(exc).__name__}: {exc}")
        finally:
            browser.close()
    return written


def _wait_until(page, expr, timeout_ms):
    """Poll *expr* from Python until it is truthy. wait_for_function's in-page poller uses
    eval, which the Control Center's CSP blocks once the first check comes back false."""
    deadline = time.monotonic() + timeout_ms / 1000
    while not page.evaluate(expr):
        if time.monotonic() > deadline:
            raise TimeoutError(f"not ready after {timeout_ms} ms: {expr}")
        page.wait_for_timeout(200)


def _visual_one(browser, surface, viewport, urls, outdir, probe, allow, used):
    """Render one surface in one viewport, screenshot it and judge it. Returns a SurfaceResult."""
    w, h = V.VIEWPORTS[viewport]
    shot = f"{surface.name}-{viewport}.png"
    errors = []

    def on_console(msg):
        if msg.type == "error":
            # A failed resource load names no URL in its text, only in its location.
            url = (msg.location or {}).get("url")
            errors.append(f"console.error: {msg.text}" + (f" ({url})" if url else ""))

    page = browser.new_page(viewport={"width": w, "height": h})
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    page.on("console", on_console)
    try:
        page.goto(V.surface_url(surface, urls), wait_until="domcontentloaded")
        if surface.path.startswith("/telemetry"):
            page.wait_for_function("() => tmState.loaded && !!tmState.profile", timeout=30000)
            task = surface.path.partition("#")[2] or "archive"
            page.wait_for_function("task => currentView === task", arg=task, timeout=30000)
        if surface.prep:
            page.evaluate(surface.prep)
        _wait_until(page, surface.ready, surface.timeout_ms)
        page.wait_for_timeout(V.SETTLE_MS)
        page.screenshot(path=os.path.join(outdir, shot), full_page=True)
        facts = page.evaluate(probe)
    except Exception as exc:  # noqa: BLE001  a surface that does not render is a failure
        return V.SurfaceResult(surface.name, viewport, None, [], 0, f"{type(exc).__name__}: {exc}")
    finally:
        page.close()
    try:
        findings = V.evaluate(facts, errors)
        kept, hit = V.apply_allowlist(findings, allow, surface.name, viewport)
    except Exception as exc:  # noqa: BLE001  facts the rules cannot read fail only this surface
        return V.SurfaceResult(surface.name, viewport, shot, [], 0, f"{type(exc).__name__}: {exc}")
    used.update(hit)
    return V.SurfaceResult(surface.name, viewport, shot, kept, len(findings) - len(kept), None)


def run_visual(urls, outdir, headed=False, slowmo=0):
    """Render every surface of the visual acceptance run, write DIR/report.html and the
    screenshots, print a summary. Returns 0 when clean, 1 on a finding or a broken surface."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415  optional, lazy
    with open(PROBE_JS, encoding="utf-8") as fh:
        probe = fh.read()
    allow = V.load_allowlist(ALLOWLIST)
    os.makedirs(outdir, exist_ok=True)
    results, used = [], set()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed, slow_mo=slowmo)
        try:
            import hud_fit_check
            results.append(hud_fit_check.check(browser, outdir))
            import radio_browser_check
            results.extend(radio_browser_check.check(browser, outdir))
            import coach_browser_check
            results.extend(coach_browser_check.check(browser, outdir))
            for surface in V.SURFACES:
                for viewport in surface.viewports:
                    results.append(_visual_one(browser, surface, viewport, urls, outdir,
                                               probe, allow, used))
        finally:
            browser.close()
    unused = [e for n, e in enumerate(allow) if n not in used]
    report = os.path.join(outdir, "report.html")
    with open(report, "w", encoding="utf-8") as fh:
        fh.write(V.render_report(results, unused))
    print("visual acceptance:\n" + V.summarize(results, unused))
    print(f"--visual: report at {report}")
    return V.result_code(results)


# Named like the shipped profile, so a --keep screenshot shows the usual sidebar.
POV_PROFILE = "solo-pov"


def _pov_home(tmp, binary):
    """An app home of its own for the solo POV Control Center, so its profile and runtime
    stay out of the repo and the main Control Center keeps its profile. Returns (launcher, home)."""
    home = os.path.join(tmp, "pov-app")
    if binary:
        os.makedirs(home)
        dst = os.path.join(home, os.path.basename(binary))
        shutil.copy2(binary, dst)
        launcher = E.service_launcher(dst)
    else:
        # In src/ mode the CLI's profiles and runtime sit next to its src/ dir.
        shutil.copytree(os.path.join(ROOT, "src"), os.path.join(home, "src"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        launcher = E.service_launcher(None, sys.executable,
                                      os.path.join(home, "src", "racecast.py"))
    shutil.copytree(os.path.join(ROOT, "profiles", "solo-pov"),
                    os.path.join(home, "profiles", POV_PROFILE))
    return launcher, home


def _seed_telemetry(home):
    """Write a learned demo track and one demo recording into the POV app home."""
    runtime = os.path.join(home, "runtime")
    row = V.demo_track_row()
    learned = gt7_data.learned_path(runtime)
    os.makedirs(os.path.dirname(learned), exist_ok=True)
    with open(learned, "w", encoding="utf-8") as fh:
        json.dump(V.demo_learned_tracks(row), fh)
    spec = importlib.util.spec_from_file_location(
        "make_demo_recording", os.path.join(ROOT, "tools", "make-demo-recording.py"))
    demo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(demo)
    demo.build(os.path.join(runtime, POV_PROFILE, "telemetry-recordings"), row, laps=4,
               start=V.DEMO_REC_START, profile=POV_PROFILE)


def _free_feed_ports(avoid=()):
    """Three free loopback ports, distinct from each other, from `avoid` and from the
    production feed ports."""
    ports = []
    while len(ports) < 3:
        port = E.free_port()
        if port not in ports and port not in avoid and port not in (53001, 53002, 53003):
            ports.append(port)
    return ports


def _synthetic_relay_args():
    """Each synthetic relay owns ephemeral feed sockets and loopback-only GT7 UDP."""
    ports = _free_feed_ports()
    return ["--ports", ",".join(map(str, ports[:2])), "--pov-port", str(ports[2]),
            "--gt7-bind", "127.0.0.1", "--gt7-port", "0", "--gt7-ps-ip", "127.0.0.1"]


def _check_track_pick(base):
    """The event's layout reaches the live telemetry before any packet (#1129)."""
    status, doc = E._get_json(base + "/event/track?layouts=1")
    assert status == 200 and doc["layouts"], (status, doc)
    layout = next(row for row in doc["layouts"] if row["line"]) if any(
        row["line"] for row in doc["layouts"]) else doc["layouts"][0]
    status, body, _h = E.http_request(base + "/event/track", method="POST",
                                      headers={"Content-Type": "application/json"},
                                      data=json.dumps({"id": layout["id"]}).encode())
    assert status == 200, (status, body)
    status, st = E._get_json(base + "/status")
    track = st["telemetry"].get("track") or {}
    assert track.get("id") == layout["id"] and track.get("picked"), track
    assert st["track_pick"]["pick"]["id"] == layout["id"], st["track_pick"]
    print("  [PASS] relay names the picked track layout before the first packet")


def _check_relay_replay(launcher, env, tmp, cookies, run_cwd, procs, servers, timeout):
    """Real solo relay, synthetic capture, signed Engineer and advancing consumers."""
    from pathlib import Path
    import race_engineer_access
    runtime = Path(tmp) / "runtime-replay"
    runtime.mkdir()
    _seed_telemetry(tmp)
    seeded = Path(tmp) / "runtime" / POV_PROFILE / "telemetry-recordings"
    directory = runtime / "telemetry-recordings"
    shutil.copytree(seeded, directory)
    access = race_engineer_access.Store(runtime, available=True)
    access.update(enabled=True, expected=0)
    crew, crew_base = _csv_server({"/crew.csv": "Name,Director,Producer,Commentator,Race Control,Discord,Race Engineer\nEngineer,,,,,,x\n", "/schedule.csv": "URL,Streamer,Stint\n"})
    servers.append(crew)
    port = E.free_port()
    local_env = dict(env, RACECAST_TEMPLATE="pov", RACECAST_TELEMETRY="1",
                     RACECAST_TELEMETRY_RECORD="0", RACECAST_GT7_DATA_UPDATE="0", RACECAST_GT7_PS_IP="127.0.0.1")
    log = os.path.join(tmp, "relay-replay.log")
    proc = _spawn(launcher + ["relay", "run"] + _synthetic_relay_args() + ["--solo", "--bind", "127.0.0.1",
                              "--http-port", str(port), "--cookies", cookies,
                              "--sheet-csv-url", crew_base + "/schedule.csv",
                              "--crew-csv-url", crew_base + "/crew.csv",
                              "--runtime-dir", str(runtime)], local_env, log, cwd=run_cwd)
    procs.append(proc)
    base = f"http://127.0.0.1:{port}"
    _wait_ready(base + "/status", timeout, proc, log)
    _check_track_pick(base)
    recording = next(directory.glob("*.gt7rec"))
    from urllib.parse import urlencode
    start = base + "/telemetry/replay/start?" + urlencode({"name":recording.name,"speed":2})
    status, doc = E._get_json(start)
    assert status == 200 and doc["active"], (status, doc)
    token = console_auth.mint_token(env["RACECAST_CONSOLE_SECRET"], console_auth.streamer_key("Engineer"))
    end = time.monotonic() + timeout
    initial = None
    advanced = False
    while time.monotonic() < end:
        status, st = E._get_json(base + "/status")
        ts, telemetry = E._get_json(base + "/telemetry/data")
        es, engineer = E._get_json(base + "/console/race-engineer/snapshot?t=" + token)
        assert status == ts == es == 200, (status,ts,es,engineer)
        position = st["telemetry"]["replay"]["position_s"]
        if initial is None:
            initial = position
        if position > initial + .5 and telemetry["speed"] > 0 and engineer.get("current"):
            assert telemetry["replay"]["active"] and engineer["replay"]["active"]
            assert recording.name not in json.dumps(engineer)
            advanced = True
            break
        time.sleep(.1)
    assert advanced, "Replay did not advance HUD, status and signed Engineer"
    import e2e_coach
    coaching=e2e_coach.check(base,runtime.name,token,timeout)
    assert coaching['status']=='pass' and coaching['scored_laps']==0
    print(f"  [PASS] source/frozen private coach controls, replay exclusion and journal debrief ({coaching['elapsed_s']:.3f}s)")
    status, st = E._get_json(base + "/status")
    assert status == 200 and not (st["telemetry"].get("track") or {}).get("picked"), \
        f"a replay must run without the event's layout: {st['telemetry'].get('track')}"
    status, stopped = E._get_json(base + "/telemetry/replay/stop")
    assert status == 200 and not stopped["active"]
    status, st = E._get_json(base + "/status")
    assert (st["telemetry"].get("track") or {}).get("picked"), "the live telemetry must get the pick back"
    assert len(list(directory.glob("*.gt7rec"))) == 1 and not list(directory.glob("*.part"))
    print("  [PASS] relay telemetry replay advances all consumers and stops without recording")


def _check_league_service(binary, tmp, stub_bin, sheet_url, procs, timeout):
    """The league event loads from the simulated league service through `racecast event
    league` and the Control Center, and `event stop` clears it (#1253)."""
    import subprocess as sp
    sys.path.insert(0, os.path.join(ROOT, "tools", "event-sim", "fakes"))
    import league_sim
    home = os.path.join(tmp, "league-app")
    if binary:
        os.makedirs(home)
        launcher = E.service_launcher(shutil.copy2(binary, os.path.join(home, os.path.basename(binary))))
    else:
        shutil.copytree(os.path.join(ROOT, "src"), os.path.join(home, "src"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        launcher = E.service_launcher(None, sys.executable, os.path.join(home, "src", "racecast.py"))
    shutil.copytree(os.path.join(ROOT, "profiles", "demo"), os.path.join(home, "profiles", "demo"))
    stored = os.path.join(home, "runtime", "demo", "league-event.json")
    with league_sim.LeagueSim(key="e2e-league-key") as sim:
        # Picked once the service holds its port, so the OS cannot hand that port out twice.
        ui_port = relay_port = sim.port
        while ui_port == sim.port:
            ui_port = E.free_port()
        while relay_port in (ui_port, sim.port):
            relay_port = E.free_port()
        feeds = _free_feed_ports(avoid=(ui_port, relay_port, sim.port))
        env = {k: v for k, v in os.environ.items() if not k.startswith("RACECAST_")}
        env.update(sim.env(), RACECAST_PROFILE="demo", RACECAST_UPDATE_CHECK="0",
                   RACECAST_UI_PORT=str(ui_port), RACECAST_SIM_SHEET_URL=sheet_url,
                   RACECAST_SIM_STREAM_BIN=stub_bin, RACECAST_SIM_RELAY_PORT=str(relay_port),
                   RACECAST_SIM_FEED_PORTS=",".join(map(str, feeds)))

        def cli(*args):
            r = sp.run(launcher + ["--simulation", *args], cwd=home, env=env, capture_output=True,
                       text=True, errors="replace", timeout=timeout)
            return r.returncode, r.stdout + r.stderr
        code, out = cli("event", "league", league_sim.DEFAULT_REF)
        assert code == 0 and "<- current" in out and "match-score" in out, out
        assert sim.key not in out, "the key reached the CLI output"
        with open(stored, encoding="utf-8") as fh:
            doc = json.load(fh)
        assert doc["current"] == "leg-1" and [r["race"] for r in doc["races"]] == ["leg-1", "leg-2"], doc
        assert sim.calls(call="event")[0]["user_agent"].startswith("racecast/"), sim.calls()
        print("  [PASS] racecast event league loads the event from the simulated league service")
        log = os.path.join(tmp, "ui-league.log")
        ui = _spawn(launcher + ["--simulation", "ui", "--no-browser"], env, log, cwd=home)
        procs.append(ui)
        ui_url = f"http://127.0.0.1:{ui_port}"
        _wait_ready(ui_url + "/api/ping", timeout, ui, log)
        status, d = E._get_json(ui_url + "/api/league-event")
        assert status == 200 and d["configured"] and d["event"]["ref"] == league_sim.DEFAULT_REF, d
        assert sim.key not in json.dumps(d), "the key reached a status response"
        st, body, _h = E.http_request(ui_url + "/api/league-event/load", method="POST",
                                      headers={"Content-Type": "application/json"},
                                      data=json.dumps({"ref": "NO-SUCH", "expectedProfile": "demo"}).encode())
        assert st == 400 and "404" in json.loads(body)["error"], (st, body)
        st, body, _h = E.http_request(ui_url + "/api/league-event/load", method="POST",
                                      headers={"Content-Type": "application/json"},
                                      data=json.dumps({"ref": league_sim.DEFAULT_REF,
                                                       "expectedProfile": "demo"}).encode())
        assert st == 200 and json.loads(body)["event"]["current"] == "leg-1", (st, body)
        env_file = os.path.join(home, "profiles", "demo", "profile.env")
        with open(env_file, encoding="utf-8") as fh:
            before = fh.read()
        st, body, _h = E.http_request(ui_url + "/api/profile/env", method="POST",
                                      headers={"Content-Type": "application/json"},
                                      data=json.dumps({"expectedProfile": "demo", "entries": [
                                          {"key": "LEAGUE_SERVICE_URL", "value": "ftp://league.example/r"}]}).encode())
        with open(env_file, encoding="utf-8") as fh:
            assert st == 400 and "http://" in json.loads(body)["error"] and fh.read() == before, (st, body)
        print("  [PASS] the profile editor refuses a league service URL that is neither http nor https")
        print("  [PASS] the Control Center loads the league event and never shows the key")
        _check_league_result(launcher, home, env, cli, sim, sheet_url, ui_url, procs, timeout)
        code, out = cli("event", "stop", "--no-report")
        assert code == 0 and not os.path.exists(stored), out
        code, out = cli("event", "league")
        assert code == 0 and "No league event loaded" in out, out
        logs = [log] + [os.path.join(dp, f) for dp, _d, fs in os.walk(os.path.join(home, "runtime"))
                        for f in fs if f.endswith(".log")]
        for path in logs:
            with open(path, encoding="utf-8", errors="replace") as fh:
                assert sim.key not in fh.read(), f"the key reached {path}"
        print("  [PASS] event stop clears the loaded league event")


def _check_league_live(base, sim, home, until):
    """The relay keeps posting the live state, the Director shows a widget and the
    Intermission page carries the placed one (#1255). The two-second pacing is
    tests/test_league_service.py's t_client_paces_its_sends_at_the_tick."""
    import league_sim
    until("the relay never kept sending the live state", lambda: len(sim.calls(call="live")) >= 3)
    calls = sim.calls(call="live")
    body = calls[-1]["body"]
    assert (body["ref"], body["race"], body["mode"]) == (league_sim.DEFAULT_REF, "leg-1", "race"), body
    assert body["entries"] == [] and body["track_name"] == "Simulated circuit", \
        f"no roster here: the allowlist rows are checked in tests/test_league_widgets.py: {body}"
    assert calls[-1]["user_agent"].startswith("racecast/"), calls[-1]
    print(f"  [PASS] the relay keeps posting the live state ({len(calls)} calls)")
    status, d = E._get_json(base + "/league/widgets")
    assert status == 200 and [(w["id"], w["shown"]) for w in d["widgets"]] == \
        [("match-score", False), ("standings", False)], d
    assert E._get_json(base + "/league-widgets/data")[1]["widgets"] == [], "default hidden"
    status, d = E._get_json(base + "/league/widget/1/show")
    assert status == 200 and d["id"] == "match-score", d
    until("the shown widget never reached the pages",
          lambda: [w["id"] for w in E._get_json(base + "/league-widgets/data")[1]["widgets"]] == ["match-score"])
    overlay = os.path.join(home, "profiles", "demo", "overlay")
    assert os.path.isfile(os.path.join(home, "profiles", "demo", "league-widgets.json")), \
        "loading the event keeps its widgets in the profile"
    os.makedirs(overlay, exist_ok=True)
    with open(os.path.join(overlay, "layout-intermission.json"), "w", encoding="utf-8") as fh:
        json.dump({"version": 1, "page": "intermission", "slots": {"league-widget-match-score": {"left": 40}}}, fh)
    st, raw, _h = E.http_request(base + "/intermission")
    page = raw.decode("utf-8", "replace")
    assert st == 200 and 'data-league-widget="match-score"' in page and "/league-widgets.js" in page, st
    assert E._get_json(base + "/league/widget/match-score/hide")[0] == 200
    print("  [PASS] the Director shows and hides a league widget and the Intermission page carries the placed one")
    _check_league_timing(base, home, until)


def _check_league_timing(base, home, until):
    """The profile switch puts every league widget on the public timing page, none of
    them on air (#1256)."""
    import league_widgets
    import timing_link
    link = timing_link.create(timing_link.path_in(os.path.join(home, "runtime", "demo")))["id"]

    def timing():
        status, d = E._get_json(base + f"/console/timing/data?l={link}")
        assert status == 200, (status, d)
        return d
    assert "league" not in timing(), "default off: the timing body carries no league block"
    st, body, _h = E.http_request(base + "/drivers/race/settings", method="POST",
                                  headers={"Content-Type": "application/json"},
                                  data=json.dumps({"public_delay_s": 0}).encode())
    assert st == 200, (st, body)    # the public delay (default 30 s) would hold the widgets back
    with open(os.path.join(home, "profiles", "demo", "profile.env"), "a", encoding="utf-8") as fh:
        fh.write(f"\n{league_widgets.TIMING_KEY}=1\n")
    until("the timing page never carried the league widgets",
          lambda: [w["id"] for w in timing().get("league", [])] == ["match-score", "standings"])
    assert E._get_json(base + "/league-widgets/data")[1]["widgets"] == [], "the timing page switch puts nothing on air"
    print("  [PASS] the profile switch puts the league widgets on the public timing page, none on air")


def _check_league_result(launcher, home, env, cli, sim, sheet_url, ui_url, procs, timeout):
    """A relay of the league-app home sends the result when the race finishes, the
    Director's resend replaces it, and after the relay stops the CLI sends it again from
    the race recording (#1254)."""
    import league_sim
    sys.path.insert(0, os.path.join(ROOT, "tools", "event-sim"))
    import drive
    drive.write_track_data(os.path.join(home, "runtime"), "e2e-league-track", 3000.0)
    runtime = os.path.join(home, "runtime", "demo")
    cookies = os.path.join(home, "yt-cookies.txt")
    with open(cookies, "w", encoding="utf-8") as fh:
        fh.write("# Netscape HTTP Cookie File\n")
    port = env["RACECAST_SIM_RELAY_PORT"]
    log = os.path.join(home, "relay-league.log")
    relay = _spawn(launcher + ["--simulation", "relay", "run"] + _synthetic_relay_args()
                   + ["--bind", "127.0.0.1", "--http-port", port, "--sheet-csv-url", sheet_url + "/schedule.csv",
                      "--cookies", cookies, "--runtime-dir", runtime], env, log, cwd=home)
    procs.append(relay)
    base = f"http://127.0.0.1:{port}"
    _wait_ready(base + "/status", timeout, relay, log)
    st, _b, _h = E.http_request(base + "/event/track", method="POST", headers={"Content-Type": "application/json"},
                                data=json.dumps({"id": "e2e-league-track"}).encode())
    assert st == 200, (st, _b)

    def post(path, body=None):
        st, raw, _h = E.http_request(base + path, method="POST", headers={"Content-Type": "application/json"},
                                     data=json.dumps(body or {}).encode())
        return st, json.loads(raw or b"{}")

    def relay_log():
        with open(log, encoding="utf-8", errors="replace") as fh:
            return fh.read()[-3000:]

    def results(n):
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            calls = sim.calls(call="result")
            if len(calls) >= n:
                return calls
            time.sleep(0.2)
        _st, panel = E._get_json(base + "/league/status")
        raise AssertionError(f"the league service got {len(sim.calls(call='result'))} results, not {n}; "
                             f"panel {panel}\n{relay_log()}")

    def until(what, check):
        deadline = time.monotonic() + 15
        while not check():
            assert time.monotonic() < deadline, f"{what}\n{relay_log()}"
            time.sleep(0.2)
    until("the relay never watched the race state", lambda: E._get_json(base + "/league/status")[1]["watching"])
    _check_league_live(base, sim, home, until)
    for action in ("final-lap", "finish"):
        st, body = post("/drivers/race/" + action)
        assert st == 200 and body.get("ok"), (action, st, body)
    until("the race never stood finished", lambda: E._get_json(base + "/drivers/race")[1].get("state") == "finished")
    (first,) = results(1)
    body = first["body"]
    assert (body["ref"], body["race"]) == (league_sim.DEFAULT_REF, "leg-1") and "finished_at" in body, body
    assert first["user_agent"].startswith("racecast/"), first
    print("  [PASS] the relay sends the result to the league service when the race finishes")
    deadline = time.monotonic() + 10
    while True:
        _st, panel = E._get_json(base + "/league/status")
        mine = [r for r in panel["results"] if r["race"] == "leg-1"]
        if mine and mine[0]["state"] == "sent" or time.monotonic() > deadline:
            break
        time.sleep(0.2)
    assert mine and mine[0]["status"] == "pending" and panel["event"]["finished"], panel
    assert sim.key not in json.dumps(panel), "the key reached the panel status"
    st, body = post("/league/result/send", {})
    assert st == 200 and body["rebuilt"] is True, (st, body)
    results(2)
    print("  [PASS] the Director's resend replaces the draft from the live race")
    code, out = cli("event", "result")
    assert code == 0 and "leg-1: pending" in out, out
    _kill(relay)
    procs.remove(relay)
    code, out = cli("event", "result", "send", "leg-1")
    assert code == 0 and "Sent leg-1" in out and "from race-recording-" in out, out
    assert len(sim.calls(call="result")) == 3 and sim.key not in out
    status, d = E._get_json(ui_url + "/api/league-event")
    assert d["recordings"] and d["recordings"][0]["results"][0]["race"] == "leg-1", d["recordings"]
    st, raw, _h = E.http_request(ui_url + "/api/league-result/refresh", method="POST",
                                 headers={"Content-Type": "application/json"},
                                 data=json.dumps({"race": "leg-1", "expectedProfile": "demo"}).encode())
    assert st == 200 and json.loads(raw)["status"]["status"] == "pending", (st, raw)
    print("  [PASS] after the relay stopped, racecast event result sends from the race recording")


def _start_pov_ui(binary, tmp, env, timeout):
    """Seed and index the demo telemetry, then start the solo POV Control Center.
    Returns (process, url)."""
    launcher, home = _pov_home(tmp, binary)
    _seed_telemetry(home)
    port = E.free_port()
    envp = dict(env)
    envp.update(RACECAST_PROFILE=POV_PROFILE, RACECAST_UI_PORT=str(port))
    envp.pop("RACECAST_CONSOLE_SECRET", None)
    # Indexed up front, so the view shows laps instead of the index job's progress.
    r = subprocess.run(launcher + ["telemetry", "index"], env=envp, cwd=home,
                       capture_output=True, text=True, errors="replace", timeout=timeout * 4)
    if r.returncode != 0:
        raise RuntimeError(f"racecast telemetry index failed: {(r.stdout + r.stderr).strip()}")
    log = os.path.join(tmp, "ui-pov.log")
    proc = _spawn(launcher + ["ui", "--no-browser"], envp, log, cwd=home)
    url = f"http://127.0.0.1:{port}"
    try:
        _wait_ready(url + "/api/ping", timeout, proc, log)
    except BaseException:
        _kill(proc)
        raise
    return proc, url


def _relay_record_result(base, port, frozen=False):
    """The relay on `port` recorded itself as its holder, a frozen one with its onefile
    launcher (#1632)."""
    import ports
    import relay_process
    owner, holders = relay_process.owner(base, port), ports.pids_on_port(port)
    ok = owner is not None and holders == [owner.pid] and bool(owner.launcher) is frozen
    return E.CheckResult("relay_record", "pass" if ok else "fail",
                         f"port {port} held by {holders}, record {owner and vars(owner)}, "
                         f"frozen {frozen}")


def _print_live_urls(relay_url, ui_url, token, pov_url=None, pids=None):
    """With --keep the spawned relay and Control Center are left running: they
    started in their own session, so they outlive this process. Print the live
    surfaces so they can be opened in a browser for a visual walk-through."""
    print("\n--- live services (left up by --keep, open these in a browser) ---")
    print(f"  relay status (JSON): {relay_url}/status")
    print(f"  director panel:      {relay_url}/panel")
    print(f"  lower-third HUD:     {relay_url}/hud")
    print(f"  commentator cockpit: {relay_url}/cockpit?t={token}")
    print(f"  Control Center:      {ui_url}/")
    if pov_url:
        print(f"  solo POV Control Center (Telemetry): {pov_url}/")
    print('  Keep this command running; Ctrl+C stops only its owned services.')


def run_synthetic(args):
    os.environ["RACECAST_UPDATE_CHECK"] = "0"   # every child inherits it: the run stays offline
    tmp = tempfile.mkdtemp(prefix="racecast-e2e-")
    procs, servers = [], []
    try:
        # 1. synthetic profile (scaffold from profiles/example) + cockpit secret
        prof_root = os.path.join(tmp, "profiles")
        shutil.copytree(os.path.join(ROOT, "profiles", "example"),
                        os.path.join(prof_root, "e2e"))
        secret = "e2e-secret-0123456789abcdef"
        key = console_auth.streamer_key("Alice")
        token = console_auth.mint_token(secret, key, version=1)
        rc_token = console_auth.mint_token(secret, console_auth.streamer_key("Rita"), version=1)

        # The CLI always injects --cookies <runtime>/yt-cookies.txt and the relay
        # hard-exits if that path is missing. Synthetic runs have no real YouTube
        # session, so hand it an empty jar in the temp dir, appended last so it
        # wins over the CLI-injected path. Feed pulls then fail in best-effort
        # threads, which is fine: only the HTTP control surface is asserted.
        dummy_cookies = os.path.join(tmp, "yt-cookies.txt")
        with open(dummy_cookies, "w", encoding="utf-8") as fh:
            fh.write("# Netscape HTTP Cookie File\n")
        # Isolate all relay state in the temp dir. The CLI injects --runtime-dir
        # <repo>/runtime/..., and this last-wins override keeps a synthetic run out
        # of the real runtime tree.
        relay_runtime = os.path.join(tmp, "runtime")
        os.makedirs(relay_runtime, exist_ok=True)
        # One still for the crew graphic card; any real PNG will do.
        os.makedirs(os.path.join(relay_runtime, "graphics"), exist_ok=True)
        shutil.copy(os.path.join(ROOT, "src", "assets", "brands", "audi.png"),
                    os.path.join(relay_runtime, "graphics", "Standings.png"))

        # Stub the external stream tools so the relay's startup tool-check passes
        # on a clean machine or CI runner.
        stub_bin = _stub_tools_bin(tmp)

        # A stand-in OBS, so the program monitors render a picture instead of their offline state.
        obs_port = E.free_port()
        procs.append(_spawn([sys.executable, os.path.join(ROOT, "tools", "obs-sim.py"),
                             "--image", os.path.join(relay_runtime, "graphics", "Standings.png"),
                             "--port", str(obs_port)],
                            dict(os.environ), os.path.join(tmp, "obs-sim.log")))
        _wait_port(obs_port, args.timeout)

        # Launcher: the frozen binary, or `python src/racecast.py`. Binary mode
        # guards the bugs the src/ dev build hides, a file or import missing from
        # the PyInstaller bundle and frozen path resolution. The subcommand surface
        # is identical, so the same checks run against whichever is driven.
        if args.binary is not None:
            binary = _resolve_binary(args, tmp)
            launcher, run_cwd = E.service_launcher(binary), os.path.dirname(binary)
            print(f"binary mode: driving the frozen binary at {binary}", flush=True)
        else:
            launcher = E.service_launcher(
                None, sys.executable, os.path.join(ROOT, "src", "racecast.py"))
            run_cwd = ROOT

        # 2. schedule + crew CSV server
        csv_srv, csv_base = _csv_server({
            "/schedule.csv": E.build_schedule_csv(SCHEDULE_ROWS),
            "/crew.csv": E.build_crew_csv(CREW_ROWS)})
        servers.append(csv_srv)
        csv_url, crew_url = csv_base + "/schedule.csv", csv_base + "/crew.csv"

        # 3. cockpit relay: a secret in the env makes /cockpit/* served and token-gated
        relay_port = E.free_port()
        env = dict(os.environ)
        # Fan-out is the product default, but the two cockpit relays below share the
        # host default feed ports, so two fan-out relays would collide binding them.
        # Pinning them to direct-serve keeps the fallback path exercised and binds no
        # feed ports; step 6's relay overrides this on its own free ports. It also
        # neutralizes a RACECAST_FEED_FANOUT leaked from the operator's shell.
        env.update(RACECAST_CONSOLE_SECRET=secret, RACECAST_PROFILE="e2e",
                   RACECAST_FEED_FANOUT="0", RACECAST_OBS_WS_HOST="127.0.0.1",
                   RACECAST_OBS_WS_PORT=str(obs_port), RACECAST_OBS_WS_PASSWORD="")
        env["PATH"] = stub_bin + os.pathsep + env.get("PATH", "")
        relay_log = os.path.join(tmp, "relay.log")
        import driver_telemetry
        driver_telemetry.set_event(relay_runtime, True)   # the run covers the driver surfaces, off by default
        relay = _spawn(launcher + ["relay", "run"] + _synthetic_relay_args() + ["--bind", "127.0.0.1",
                        "--http-port", str(relay_port), "--sheet-csv-url", csv_url,
                        "--crew-csv-url", crew_url,
                        "--cookies", dummy_cookies, "--runtime-dir", relay_runtime],
                       env, relay_log, cwd=run_cwd)
        procs.append(relay)
        relay_url = f"http://127.0.0.1:{relay_port}"
        _wait_ready(relay_url + "/status", args.timeout, relay, relay_log)

        # 4. secret-less relay, where every /cockpit/* must 404. The cockpit is
        # zero-config, so "no cockpit" means "no secret": this relay runs the shipped
        # 'example' profile, the one profile auto-provisioning never touches.
        dis_port = E.free_port()
        env2 = dict(os.environ); env2.update(RACECAST_PROFILE="example")
        env2.pop("RACECAST_CONSOLE_SECRET", None)
        env2["PATH"] = stub_bin + os.pathsep + env2.get("PATH", "")
        dis_log = os.path.join(tmp, "relay-disabled.log")
        dis = _spawn(launcher + ["relay", "run"] + _synthetic_relay_args() + ["--bind", "127.0.0.1",
                      "--http-port", str(dis_port), "--sheet-csv-url", csv_url,
                      "--cookies", dummy_cookies,
                      "--runtime-dir", os.path.join(tmp, "runtime-disabled")],
                     env2, dis_log, cwd=run_cwd)
        procs.append(dis)
        dis_url = f"http://127.0.0.1:{dis_port}"
        _wait_ready(dis_url + "/status", args.timeout, dis, dis_log)

        # 5. Control Center
        ui_port = E.free_port()
        env3 = dict(env); env3["RACECAST_UI_PORT"] = str(ui_port)
        ui_log = os.path.join(tmp, "ui.log")
        ui = _spawn(launcher + ["ui", "--no-browser"], env3, ui_log, cwd=run_cwd)
        procs.append(ui)
        ui_url = f"http://127.0.0.1:{ui_port}"
        _wait_ready(ui_url + "/api/ping", args.timeout, ui, ui_log)

        # 6. fan-out relay: a third relay with RACECAST_FEED_FANOUT=1 on explicit
        #    free feed ports. In fan-out mode the relay itself binds the feed ports,
        #    so once /status is up the feed-A port is already serving HTTP. The two
        #    relays above never bind feed ports, so fresh free ports cannot collide.
        fanout_feed_a, fanout_feed_b, fanout_pov = _free_feed_ports()
        fanout_http = E.free_port()
        fanout_runtime = os.path.join(tmp, "runtime-fanout")
        os.makedirs(fanout_runtime, exist_ok=True)
        env4 = dict(env); env4["RACECAST_FEED_FANOUT"] = "1"
        fanout_log = os.path.join(tmp, "relay-fanout.log")
        fanout_relay = _spawn(
            launcher + ["relay", "run"] + _synthetic_relay_args() + ["--bind", "127.0.0.1",
                        "--http-port", str(fanout_http),
                        "--sheet-csv-url", csv_url,
                        "--cookies", dummy_cookies,
                        "--runtime-dir", fanout_runtime,
                        "--ports", f"{fanout_feed_a},{fanout_feed_b}",
                        "--pov-port", str(fanout_pov)],
            env4, fanout_log, cwd=run_cwd)
        procs.append(fanout_relay)
        _wait_ready(f"http://127.0.0.1:{fanout_http}/status",
                    args.timeout, fanout_relay, fanout_log)

        # 7. run checks
        ctx = E.Ctx(relay_url=relay_url, disabled_relay_url=dis_url, ui_url=ui_url,
                    token=token, streamer_key=key, own_stint="Stint 1",
                    expect={"schedule_len": 2, "live_stint": 1},
                    fanout_feed_port=fanout_feed_a,
                    fanout_relay_url=f"http://127.0.0.1:{fanout_http}",
                    rc_token=rc_token)
        results, code = E.run_checks(E.SYNTHETIC_CHECKS, ctx)
        record = _relay_record_result(os.path.join(run_cwd, "runtime"), relay_port,
                                      frozen=args.binary is not None)
        results.append(record)
        code = code or int(record.status == "fail")
        if args.playwright:
            # Append the rendered-check results after the API results. A
            # browserless run yields skips that do not touch the exit code; only a
            # real rendered failure can bump it.
            rendered = run_rendered_checks(ctx, headed=args.headed, slowmo=args.slowmo)
            results = results + rendered
            if any(r.status == "fail" for r in rendered):
                code = 1
        print(E.summarize(results))
        _check_relay_replay(launcher, env, tmp, dummy_cookies, run_cwd, procs, servers, args.timeout)
        _check_league_service(binary if args.binary is not None else None, tmp, stub_bin, csv_base,
                              procs, args.timeout)
        pov_url = None
        if args.visual:
            pov_ui, pov_url = _start_pov_ui(binary if args.binary is not None else None,
                                            tmp, env3, args.timeout)
            procs.append(pov_ui)
            import timing_link
            urls = {"ui": ui_url, "ui_pov": pov_url, "relay": relay_url, "token": token,
                    "rc_token": rc_token,
                    "timing_link": timing_link.create(timing_link.path_in(relay_runtime))["id"]}
            code = max(code, run_visual(urls, args.report, headed=args.headed, slowmo=args.slowmo))
        if args.shots:
            _capture_shots(ctx, args.shots, headed=args.headed, slowmo=args.slowmo)
        if args.keep:
            _print_live_urls(relay_url, ui_url, token, pov_url, [p.pid for p in procs])
            e2e_safety.inspect_for(args.keep_seconds)
        return code
    finally:
        _cleanup(procs, servers, tmp)


def run_coach_only(args):
    """Source/frozen Solo acceptance on every producer OS, without POSIX tool stubs."""
    tmp=tempfile.mkdtemp(prefix='racecast-coach-e2e-');procs=[];servers=[]
    try:
        binary=_resolve_binary(args,tmp) if args.binary is not None else None
        launcher,home=_pov_home(tmp,binary)
        secret='coach-e2e-secret-0123456789abcdef'
        profile=os.path.join(home,'profiles',POV_PROFILE,'profile.env')
        with open(profile,encoding='utf8') as stream:lines=stream.readlines()
        values={'CONSOLE_SECRET':secret,'SHEET_ID':'','SHEET_PUSH_URL':''}
        with open(profile,'w',encoding='utf8') as stream:
            for line in lines:
                name=line.split('=',1)[0]
                stream.write(name+'='+values[name]+'\n' if name in values else line)
        cookies=os.path.join(tmp,'synthetic-cookies.txt')
        with open(cookies,'w',encoding='utf8') as stream:stream.write('# Netscape HTTP Cookie File\n')
        env={key:value for key,value in os.environ.items() if not key.startswith('RACECAST_')}
        obs_port=E.free_port()
        procs.append(_spawn([sys.executable,os.path.join(ROOT,'tools','obs-sim.py'),
                             '--image',os.path.join(ROOT,'src','assets','brands','audi.png'),'--port',str(obs_port)],
                            env,os.path.join(tmp,'obs-sim.log')))
        _wait_port(obs_port,args.timeout)
        env.update(RACECAST_PROFILE=POV_PROFILE,RACECAST_CONSOLE_SECRET=secret,RACECAST_SHEET_ID='',
                   RACECAST_SHEET_PUSH_URL='',RACECAST_UPDATE_CHECK='0',RACECAST_FEED_FANOUT='0',
                   RACECAST_OBS_WS_HOST='127.0.0.1',RACECAST_OBS_WS_PORT=str(obs_port),RACECAST_OBS_WS_PASSWORD='')
        _check_relay_replay(launcher,env,tmp,cookies,home,procs,servers,args.timeout)
        return 0
    finally:
        _cleanup(procs,servers,tmp)


def _resolve_real_profile(name):
    """Resolve the league profile *name* via src/scripts/config.py against the
    repo's profiles/ tree. Returns a ResolvedConfig, or None when the profile is
    absent so the caller can skip gracefully. Every repo profile but example is
    gitignored, so the operator copies it in per the racecast-local-uat skill."""
    sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
    import config as cfg
    if name not in cfg.list_profiles(ROOT):
        return None
    try:
        return cfg.resolve_config(ROOT, override=name)
    except cfg.ProfileError:
        return None


def run_real_league(args):
    """Drive the relay and Control Center against a real copied league profile and
    run the non-mutating REAL_LEAGUE_CHECKS subset. Local only: it refuses under CI
    and returns 0 when the profile is not present in the repo. It never writes to
    the deployed instance, and uses run_synthetic's teardown discipline."""
    if os.environ.get("CI"):
        print("real-league mode is local-only; refusing under CI.")
        return 0

    name = args.real_league
    rc = _resolve_real_profile(name)
    if rc is None:
        print(f"real-league: profile {name!r} not found under {ROOT}/profiles/.")
        print("  Copy it in first (see the racecast-local-uat skill); this is a "
              "graceful skip, not a failure.")
        return 0
    if not rc.console_secret:
        print(f"real-league: profile {name!r} has no CONSOLE_SECRET in profile.env.")
        print("  Start the relay once for that league (it auto-provisions the secret), "
              "then re-run; skipping.")
        return 0

    tmp = tempfile.mkdtemp(prefix="racecast-e2e-real-")
    procs = []
    try:
        # Spawn the relay via the normal CLI path against the real profile, so the
        # CLI injects the league's real runtime-dir, cookie jar and overlay. Only
        # --bind and --http-port are overridden, the latter to a free port so a
        # relay the operator already runs is never disturbed.
        relay_port = E.free_port()
        env = dict(os.environ)
        env["RACECAST_PROFILE"] = name   # /cockpit is served whenever the league has a secret
        relay_log = os.path.join(tmp, "relay.log")
        relay = _spawn([sys.executable, os.path.join(ROOT, "src", "racecast.py"),
                        "relay", "run", "--bind", "127.0.0.1",
                        "--http-port", str(relay_port)],
                       env, relay_log)
        procs.append(relay)
        relay_url = f"http://127.0.0.1:{relay_port}"
        _wait_ready(relay_url + "/status", args.timeout, relay, relay_log)

        # Mint a token for a real streamer from the live schedule. /schedule/data
        # is unauthenticated and reflects the league's actual roster, so no name is
        # hardcoded. The decode and first-streamer pick live in the unit-tested
        # E.first_roster_streamer so this byte-decoding path cannot regress unseen.
        st, sched_body, _ = E.http_request(relay_url + "/schedule/data", timeout=10)
        streamer = E.first_roster_streamer(st, sched_body)
        if not streamer:
            print("real-league: the live schedule is empty (no Sheet/network?).")
            print("  Cockpit-token checks need a real streamer; skipping the run.")
            return 0
        key = console_auth.streamer_key(streamer)
        token = console_auth.mint_token(rc.console_secret, key, version=1)

        # Control Center against the same real profile.
        ui_port = E.free_port()
        env_ui = dict(env)
        env_ui["RACECAST_UI_PORT"] = str(ui_port)
        ui_log = os.path.join(tmp, "ui.log")
        ui = _spawn([sys.executable, os.path.join(ROOT, "src", "racecast.py"),
                     "ui", "--no-browser"], env_ui, ui_log)
        procs.append(ui)
        ui_url = f"http://127.0.0.1:{ui_port}"
        _wait_ready(ui_url + "/api/ping", args.timeout, ui, ui_log)

        print(f"real-league {name!r}: minting cockpit token for {streamer!r} "
              "(first roster streamer from the live schedule).")
        ctx = E.Ctx(relay_url=relay_url, disabled_relay_url=relay_url, ui_url=ui_url,
                    token=token, streamer_key=key, own_stint=None, expect={})
        results, code = E.run_checks(E.REAL_LEAGUE_CHECKS, ctx)
        if args.playwright:
            # Gated: skips without a browser. --headed gives a visible window.
            rendered = run_rendered_checks(ctx, headed=args.headed, slowmo=args.slowmo,
                                           checks=REAL_LEAGUE_RENDERED_CHECKS)
            results = results + rendered
            if any(r.status == "fail" for r in rendered):
                code = 1
        print(E.summarize(results))
        if args.shots:
            _capture_shots(ctx, args.shots, headed=args.headed, slowmo=args.slowmo)
        if args.keep:
            _print_live_urls(relay_url, ui_url, token)
            e2e_safety.inspect_for(args.keep_seconds)
        return code
    finally:
        _cleanup(procs, [], tmp)


def main(argv=None):
    ap = argparse.ArgumentParser(description="racecast e2e/regression harness")
    ap.add_argument("--real-league", metavar="NAME", default=None,
                    help="drive the copied real-league dev build (local only, never CI)")
    ap.add_argument("--binary", nargs="?", const="", default=None, metavar="PATH",
                    help="drive the frozen binary instead of src/, the regression "
                         "guard for binary-only bugs (missing bundled file/import, "
                         "frozen path resolution). PATH defaults to "
                         "dist/bin/racecast; pair with --build to build it first")
    ap.add_argument("--build", action="store_true",
                    help="build the binary (tools/build-binary.py) before a --binary run")
    ap.add_argument('--coach-only',action='store_true',
                    help='run owned synthetic Solo replay/coaching acceptance without platform shell stubs')
    ap.add_argument("--playwright", action="store_true",
                    help="also run gated rendered checks (skip if unavailable)")
    ap.add_argument("--headed", action="store_true",
                    help="run the --playwright rendered checks in a visible browser "
                         "window (local only; a visual walk-through of the cockpit page)")
    ap.add_argument("--slowmo", type=int, default=0, metavar="MS",
                    help="slow each Playwright action by MS ms so a --headed run is watchable")
    ap.add_argument("--shots", metavar="DIR", default=None,
                    help="write a screenshot of each surface (cockpit/panel/hud/Control "
                         "Center) to DIR via Playwright, a reproducible MCP-free visual "
                         "tour (local only; the Control Center shot shows your Tailscale IP)")
    ap.add_argument("--visual", action="store_true",
                    help="visual acceptance run: render Control Center, Director Panel, cockpit "
                         "and Race Control, apply the layout rules, fail on a finding "
                         "(synthetic mode only, needs Playwright)")
    ap.add_argument("--report", metavar="DIR",
                    default=os.path.join(ROOT, "runtime", "visual-report"),
                    help="where --visual writes report.html and the screenshots "
                         "(default runtime/visual-report)")
    ap.add_argument("--timeout", type=float, default=30.0,
                    help="per-service readiness timeout (s)")
    ap.add_argument("--keep", action="store_true",
                    help="keep this command and its services alive for a finite inspection lease")
    ap.add_argument('--keep-seconds',type=e2e_safety.keep_seconds,default=300,
                    help='foreground inspection lease with --keep (default300, maximum600 seconds)')
    args = ap.parse_args(argv)
    # --build implies binary mode even without an explicit --binary.
    if args.build and args.binary is None:
        args.binary = ""
    if args.coach_only and (args.real_league or args.visual or args.playwright or args.shots or args.keep):
        ap.error('--coach-only uses owned synthetic services and cannot be combined with interactive or real-league modes')
    contained=e2e_safety.enter(__file__,list(sys.argv[1:] if argv is None else argv))
    if contained is not None:return contained
    if args.coach_only:
        if args.real_league or args.visual or args.playwright or args.shots or args.keep:
            ap.error('--coach-only uses owned synthetic services and cannot be combined with interactive or real-league modes')
        return run_coach_only(args)
    if args.real_league:
        if args.binary is not None:
            ap.error("--binary is synthetic-only; not supported with --real-league")
        if args.visual:
            ap.error("--visual is synthetic-only; not supported with --real-league")
        return run_real_league(args)
    if args.visual and not _playwright_available():
        print(f"--visual: Playwright + Chromium required: {PLAYWRIGHT_HINT}")
        return 2
    return run_synthetic(args)


if __name__ == "__main__":
    sys.exit(main())
