"""The Telemetry Sender walkthrough (#1404): the real `racecast-sender.py` against a
simulated PS5 on loopback, each command in a terminal page the film can show.

`ps5` (replay, loop, from_s) starts the PS5. It replays `replay`, else `[event] replay`, else
RACECAST_SIM_GT7_REPLAY, else the probe's synthetic lap, to every sender's receive port. A
relative `replay` names a file beside the scenario. `from_s` starts a recording that many
seconds into the session; the synthetic lap ignores it.
`start` (name, mode "event" or "practice", entry, stint, tui, lan, forward, units, cols,
rows, title) runs a sender; in event mode it uploads with the code a driver page
registered for `entry` and `stint`, or the only one. `sink` (name) is the SimHub stand-in
a `forward` sender feeds, `check` (name, entry, stint) runs the sender's `--check` to its
end, `keys` (name, text) types into a terminal, `stop` (name) ends one. Each terminal
serves `term:<name>` and each sender's dashboard `dash:<name>` in `ctx.urls`, which the
`terminal` and `dashboard` page roles open. Every sender gets 127.0.0.1 as its console
and bind address, so no screen shows a real address. `lan: true` passes the sender's own
`--dashboard-lan`, so for that step the dashboard listens on 0.0.0.0 and refuses a network
request without its token."""
import http.client
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

import terminal
from roles import Role, StepError, builtin, party, probe, register, selectors

ROOT = probe.ROOT
SENDER = probe.SENDER
UDP_COUNT = os.path.join(ROOT, "tools", "event-sim", "fakes", "udp_count.py")
REPLAY_ENV = "RACECAST_SIM_GT7_REPLAY"
RESERVED_PORTS = {8088, 8089, 8090, 53001, 53002, 53003}   # the relay's control and feed ports
START_S = 15.0
CHECK_TIMEOUT_S = 60.0
HEAD_BYTES = 16384
SIZE = {"cols": (20, 300, 100), "rows": (5, 120, 34)}
SINK_SIZE = (60, 16)
_TOKEN = re.compile(r"dashboard on the network: [^\r\n]*?\?t=([A-Za-z0-9_-]+)\r?\n")
_RECEIVED = re.compile(r"received (\d+) packets")
_RESULT = re.compile(r"RESULT: [^\r\n]*(?=\r?\n)")
STOP_S = 3.0


def replay_source(args, event, env):
    """The recording the PS5 replays, or None for the synthetic lap."""
    for value in (args.get("replay"), event.get("replay"), env.get(REPLAY_ENV)):
        if isinstance(value, str) and value.strip():
            return value
    return None


def sender_argv(ps5_port, rx_port, dash_port, url=None, code=None, tui=False, lan=False,
                forward=None, units=None, check=False):
    argv = [sys.executable, SENDER, "--console", "127.0.0.1", "--bind", "127.0.0.1",
            "--receive-port", str(rx_port), "--console-port", str(ps5_port), "--no-browser"]
    if dash_port is not None:
        argv += ["--dashboard-port", str(dash_port)]
    if url:
        argv += ["--url", url, "--code", code]
    if check:
        argv.append("--check")
    if tui:
        argv.append("--tui")
    if lan:
        argv.append("--dashboard-lan")
    if forward is not None:
        argv += ["--forward", f"127.0.0.1:{forward}"]
    if units:
        argv += ["--units", units]
    return argv


def _free_tcp_port():
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        if port not in RESERVED_PORTS:
            return port


def _answers(port, path="/data"):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", path)
        return conn.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()



def start_offset(value):
    """`args.from_s` as seconds: a finite number, 0 or more."""
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise StepError(f"args.from_s is a number of seconds, 0 or more, not {value!r}")
    return float(value)


def replay_from(packets, start_s):
    """The packets from `start_s` on, their times counted from there: a film joins a
    recorded session after its first laps, so GT7's last and best lap show at once."""
    start = start_offset(start_s)
    if start <= 0:
        return packets
    rest = [(t - start, p) for t, p in packets if t >= start]
    if not rest:
        raise StepError(f"the replay ends before {start:g} s")
    return rest

class _Playstation:
    """The simulated console on loopback: one replay, each packet encrypted once and sent to
    every receive port `add` registered, since all senders heartbeat from 127.0.0.1."""

    def __init__(self, packets, loop=True):
        sim = probe._sim_module()
        self.packets = packets
        self.ports, self._lock = set(), threading.Lock()
        self.hb = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.hb.bind(("127.0.0.1", 0))
        self.hb.settimeout(0.2)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.console = sim.Console(packets, self._send)
        self.stop = threading.Event()
        self.threads = [threading.Thread(target=self._answer, daemon=True),
                        threading.Thread(target=self.console.run, args=(self.stop,), kwargs={"loop": loop},
                                         daemon=True)]
        for t in self.threads:
            t.start()

    @property
    def port(self):
        return self.hb.getsockname()[1]

    def add(self, port):
        with self._lock:
            self.ports.add(port)

    def remove(self, port):
        with self._lock:
            self.ports.discard(port)

    def _send(self, data, addr):
        with self._lock:
            ports = list(self.ports)
        for port in ports:
            try:
                self.tx.sendto(data, (addr[0], port))
            except OSError:
                pass  # a sender that went away

    def _answer(self):
        while not self.stop.is_set():
            try:
                data, addr = self.hb.recvfrom(64)
            except OSError:
                continue
            self.console.heartbeat(data, addr)

    def close(self):
        self.stop.set()
        for t in self.threads:
            t.join(2)
        self.hb.close()
        self.tx.close()


class _Transcript(terminal.Screen):
    """A screen that also keeps the start of the raw output, where a sender prints its
    dashboard's network URL before a TUI covers it."""

    def __init__(self, cols, rows):
        super().__init__(cols, rows)
        self.head = bytearray()

    def feed(self, data):
        room = HEAD_BYTES - len(self.head)
        if room > 0:
            self.head += data[:room]
        super().feed(data)


class _Term:
    def __init__(self, page, kind, rx=None, port=None, lan=False):
        self.page, self.kind, self.rx, self.port, self.lan = page, kind, rx, port, lan
        self.asked = kind == "check"     # keys, stop or a check's own end: an exit is expected
        self.result = None
        self.dash = None

    def head(self):
        return bytes(self.page.screen.head).decode("utf-8", "replace")

    def text(self):
        return "\n".join(self.page.screen.text())

    def running(self):
        return self.page.proc is not None and self.page.proc.poll() is None


@register
class SenderRole(Role):
    """`ps5` (replay, loop, from_s), `start` (name, mode, entry, stint, tui, lan, forward, units,
    cols, rows, title), `sink` (name), `check` (name, entry, stint), `keys` (name, text),
    `stop` (name). `from_s` skips that many seconds of a recording and is ignored by the
    synthetic lap."""
    kind = "sender"
    path_args = {"ps5": ("replay",)}   # the loader resolves these against the scenario's folder

    def open(self):
        self.ps5 = None
        self.source = None
        self.terms = {}
        self.early = []     # hard findings of terminals replaced after an unasked exit
        self.settings = tempfile.mkdtemp(prefix="sender-settings-")   # never this machine's saved settings

    # -- checks before anything runs ------------------------------------------------
    def _name(self, args):
        name = args.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9 _.-]{1,32}", name):
            raise StepError(f"args.name is up to 32 letters, digits, spaces, _ . -, not {name!r}")
        term = self.terms.get(name)
        if term is not None and term.running():
            raise StepError(f"the terminal {name!r} runs already")
        return name

    def _size(self, args, default=None):
        out = []
        for key, (low, high, fallback) in SIZE.items():
            value = args.get(key, default[len(out)] if default else fallback)
            if type(value) is not int or not low <= value <= high:
                raise StepError(f"args.{key} is a whole number {low}-{high}, not {value!r}")
            out.append(value)
        return out

    def _needs_ps5(self):
        if self.ps5 is None:
            raise StepError("no PS5 runs: start it with ps5 first")

    def _code(self, args):
        codes = self.ctx.driver_codes
        entry = args.get("entry")
        if entry is None:
            if not codes:
                raise StepError("no driver code: a `driver` step registers first")
            if len(codes) > 1:
                raise StepError("several drivers registered: name the sender's entry (and stint)")
            return next(iter(codes.values()))
        key = (str(entry), str(args.get("stint") or ""))
        if key not in codes:
            raise StepError(f"no driver code for entry {key[0]!r}" + (f" stint {key[1]!r}" if key[1] else ""))
        return codes[key]

    def _sink_port(self, forward):
        sinks = {n: t for n, t in self.terms.items() if t.kind == "sink" and t.running()}
        if forward is True:
            if len(sinks) != 1:
                raise StepError("forward: true needs exactly one running sink, or name it")
            return next(iter(sinks.values())).port
        if forward not in sinks:
            raise StepError(f"forward names no running sink: {forward!r}")
        return sinks[forward].port

    def _term(self, args):
        name = args.get("name")
        if name not in self.terms:
            raise StepError(f"no terminal {name!r}")
        return name, self.terms[name]

    # -- running --------------------------------------------------------------------
    def _spawn(self, name, kind, argv, args, size, **extra):
        old = self.terms.pop(name, None)
        if old is not None:
            self.early += self._ended_early(name, old)
            self._end(name, old)
        page = terminal.TerminalPage(argv, str(args.get("title") or name), *size, env={
            "RACECAST_SENDER_SETTINGS": os.path.join(self.settings, name + ".json")})
        page.screen = _Transcript(*size)
        term = self.terms[name] = _Term(page, kind, **extra)
        if term.rx is not None:
            self.ps5.add(term.rx)
        try:
            url = page.start()
        except OSError as exc:
            raise StepError(f"the {kind} {name!r} did not start: {exc.strerror or exc}") from None
        self.ctx.urls["term:" + name] = url.rstrip("/")
        return term

    def _until(self, term, fn, what, timeout=START_S):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            got = fn()
            if got:
                return got
            if not term.running():
                last = [line for line in term.page.screen.text() if line.strip()][-3:]
                raise StepError(f"{what}: the command ended with {term.page.proc.returncode}: " + " | ".join(last))
            time.sleep(0.1)
        raise StepError(f"{what} within {timeout:.0f} s")

    def act_ps5(self, args):
        if self.ps5 is not None:
            raise StepError("the PS5 runs already")
        path = replay_source(args, self.ctx.event, os.environ)
        from_s = start_offset(args.get("from_s", 0))   # the synthetic lap ignores it
        if path is None:
            length = float(self.ctx.event.get("track_length_m", probe.drive.DEFAULT_TRACK_M))
            packets, self.source = probe.synthetic_packets(length), "synthetic"
        else:
            sim = probe._sim_module()
            try:
                packets = sim.load(path)
            except (OSError, ValueError, sim.gt7_recording.RecordingError) as exc:
                why = getattr(exc, "strerror", None) or type(exc).__name__
                raise StepError(f"the replay {os.path.basename(path)} cannot be read: {why}") from None
            if not packets:
                raise StepError(f"the replay {os.path.basename(path)} holds no packets")
            self.source = "recording"
            packets = replay_from(packets, from_s)
        self.ps5 = _Playstation(packets, loop=args.get("loop", True) is not False)
        return {"source": self.source, "packets": len(packets), "seconds": round(packets[-1][0], 1),
                "port": self.ps5.port}

    def act_start(self, args):
        name = self._name(args)
        mode = args.get("mode", "event")
        if mode not in ("event", "practice"):
            raise StepError(f"args.mode is 'event' or 'practice', not {mode!r}")
        self._needs_ps5()
        code = self._code(args) if mode == "event" else None
        forward = self._sink_port(args["forward"]) if args.get("forward") else None
        units = args.get("units")
        if units not in (None, "metric", "imperial"):
            raise StepError(f"args.units is 'metric' or 'imperial', not {units!r}")
        size = self._size(args)
        lan = bool(args.get("lan"))
        rx, dash = probe._free_udp_port(), _free_tcp_port()
        url = self.ctx.url("relay") + "/console/drive/ingest" if code else None
        argv = sender_argv(self.ps5.port, rx, dash, url=url, code=code, tui=bool(args.get("tui")),
                           lan=lan, forward=forward, units=units)
        term = self._spawn(name, "sender", argv, args, size, rx=rx, port=dash, lan=lan)
        dash_url = f"http://127.0.0.1:{dash}/"
        if lan:
            token = self._until(term, lambda: _TOKEN.search(term.head()), "the dashboard's network URL").group(1)
            dash_url += "?t=" + token
        self._until(term, lambda: _answers(dash), "the dashboard")
        self.ctx.urls["dash:" + name] = term.dash = dash_url
        return {"started": True, "term": self.ctx.urls["term:" + name], "dash": dash_url}

    def act_sink(self, args):
        name = self._name(args)
        size = self._size(args, SINK_SIZE)
        port = probe._free_udp_port()
        term = self._spawn(name, "sink", [sys.executable, UDP_COUNT, "--port", str(port)], args, size, port=port)
        self._until(term, lambda: "listening on UDP" in term.text(), "the sink")
        return {"port": port}

    def act_check(self, args):
        name = self._name(args)
        self._needs_ps5()
        code = self._code(args)
        size = self._size(args)
        rx = probe._free_udp_port()
        argv = sender_argv(self.ps5.port, rx, None, url=self.ctx.url("relay") + "/console/drive/ingest",
                           code=code, check=True)
        term = self._spawn(name, "check", argv, args, size, rx=rx)
        rc = term.page.wait(CHECK_TIMEOUT_S)
        self.ps5.remove(rx)
        if rc is None:
            raise StepError(f"the check {name!r} did not end within {CHECK_TIMEOUT_S:.0f} s")
        found = self._until_line(term, _RESULT)
        term.result = {"ok": rc == 0, "result": found.group(0).strip() if found else ""}
        return dict(term.result)

    def act_keys(self, args):
        name, term = self._term(args)
        text = args.get("text")
        if not isinstance(text, str) or not text:
            raise StepError("keys needs args.text")
        term.asked = True
        try:
            term.page.send(text.encode("utf-8"))
        except OSError as exc:
            raise StepError(f"the terminal {name!r} takes no keys: {exc.strerror or exc}") from None
        return {"sent": len(text)}

    @staticmethod
    def _until_line(term, pattern, timeout=2.0):
        """The pattern in the raw output, read on while the pty still drains after an exit."""
        deadline = time.monotonic() + timeout
        while True:
            found = pattern.search(term.head())
            if found or time.monotonic() >= deadline:
                return found
            time.sleep(0.05)

    def act_stop(self, args):
        """End the command; its terminal page keeps showing the last screen until the role
        closes, so an open page never polls a dead server."""
        name, term = self._term(args)
        term.asked = True
        proc = term.page.proc
        if term.rx is not None and self.ps5 is not None:
            self.ps5.remove(term.rx)
        self.ctx.urls.pop("dash:" + name, None)
        if proc is not None and proc.poll() is None:
            self._killpg(proc, signal.SIGTERM)
            try:
                proc.wait(STOP_S)
            except subprocess.TimeoutExpired:
                self._killpg(proc, signal.SIGKILL)
                proc.wait()
        return {"exit": proc.returncode if proc is not None else None}

    @staticmethod
    def _killpg(proc, sig):
        try:
            os.killpg(proc.pid, sig)
        except (ProcessLookupError, PermissionError):
            pass   # the session has already ended

    @staticmethod
    def _ended_early(name, term):
        proc = term.page.proc
        if term.asked or proc is None or proc.poll() is None:
            return []
        return [("hard", f"the {term.kind} {name!r} ended early with exit code {proc.returncode}")]

    def _end(self, name, term):
        if term.rx is not None and self.ps5 is not None:
            self.ps5.remove(term.rx)
        self.ctx.urls.pop("term:" + name, None)
        self.ctx.urls.pop("dash:" + name, None)
        term.page.close()

    def page(self):
        out = {"ps5": {"port": self.ps5.port, "source": self.source, "packets": len(self.ps5.packets)}
               if self.ps5 is not None else {}, "sender": {}, "sink": {}, "check": {}}
        for name, term in self.terms.items():
            if term.kind == "sender":
                out["sender"][name] = {"started": term.dash is not None, "running": term.running(),
                                       "lan": term.lan, "dash": term.dash}
            elif term.kind == "sink":
                counts = _RECEIVED.findall(term.text())
                out["sink"][name] = {"received": int(counts[-1]) if counts else 0, "running": term.running()}
            elif term.result is not None:
                out["check"][name] = dict(term.result)
        return out

    def close(self):
        out, self.early = self.early, []
        for name, term in list(self.terms.items()):
            out += self._ended_early(name, term)
            try:
                self._end(name, term)
            except Exception as exc:  # noqa: BLE001  the other terminals still close
                out.append(("hard", f"the terminal {name!r} did not close: {exc}"))
        self.terms.clear()
        if self.ps5 is not None:
            self.ps5.close()
            self.ps5 = None
        shutil.rmtree(self.settings, ignore_errors=True)
        return out


class _ServicePage(party.Surface):
    """A page on one terminal or dashboard of the sender role, named by the instance. It
    takes no console identity; `open` passes its args on, viewport included."""
    prefix = ""

    def open(self):
        super().open()
        if not self.instance:
            raise StepError(f"a {self.kind} page is `{self.kind}:<name>`, the name of the sender's terminal")

    def own_service(self):
        return self.prefix + self.instance

    def act_open(self, args):
        spec = dict(args)
        spec.setdefault("service", self.own_service())
        spec.setdefault("wait_for", self.ready)
        return builtin.PageRole.act_open(self, spec)


@register
class TerminalRole(_ServicePage):
    """A terminal page of the sender role: `open` shows `term:<instance>`, `hold` keeps it in view."""
    kind = "terminal"
    prefix = "term:"
    ready = selectors.READY["TERMINAL"]
    sources = selectors.SOURCES["TERMINAL"]


@register
class DashboardRole(_ServicePage):
    """A sender's dashboard page: `open` shows `dash:<instance>`, `view` (full or simple)
    clicks its tab, `settings` (speed, temp, tyre, hide: widget ids) sets them in its
    Settings sheet, `hold` keeps it in view."""
    kind = "dashboard"
    prefix = "dash:"
    ready = selectors.READY["DASHBOARD"]
    sources = selectors.SOURCES["DASHBOARD"]
    selectors = selectors.DASHBOARD
    VIEWS = ("full", "simple")
    PREFS = {"speed": ("kmh", "mph"), "temp": ("c", "f"), "tyre": ("both", "avg", "now")}
    WIDGETS = ("rpm", "speed", "position", "gear", "pedals", "tyres", "fuel", "laps", "delta", "trace")

    def act_view(self, args):
        view = args.get("view")
        if view not in self.VIEWS:
            raise StepError(f"view: args.view is 'full' or 'simple', not {view!r}")
        self._page()
        tab = self.sel("tab", view=view)
        self.click(tab, f"the {view.capitalize()} tab")
        self.until(lambda: self.attr(tab, "aria-selected") == "true", f"the {view.capitalize()} view")
        return {"view": view}

    def act_settings(self, args):
        prefs = {k: args[k] for k in self.PREFS if k in args}
        hide = args.get("hide", [])
        for key, value in prefs.items():
            if value not in self.PREFS[key]:
                raise StepError(f"settings: args.{key} is one of {', '.join(map(repr, self.PREFS[key]))}, "
                                f"not {value!r}")
        if not isinstance(hide, list) or any(w not in self.WIDGETS for w in hide):
            raise StepError(f"settings: hide lists widgets of {', '.join(self.WIDGETS)}, not {hide!r}")
        if not prefs and not hide:
            raise StepError("settings needs speed, temp, tyre or hide")
        self._page()
        self.click(self.sel("open"), "Settings")
        self.until(lambda: self.pg.locator(self.sel("sheet")).is_visible(), "the Settings sheet")
        for key, value in prefs.items():
            button = self.sel("pref", pref=key, value=value)
            self.click(button, f"{key} {value}")
            self.until(lambda b=button: self.attr(b, "aria-pressed") == "true", f"{key} set to {value}")
        for widget in hide:
            button = self.sel("widget", id=widget)
            if self.attr(button, "aria-pressed") != "false":
                self.click(button, f"widget {widget}")
            self.until(lambda b=button: self.attr(b, "aria-pressed") == "false", f"{widget} hidden")
        self.click(self.sel("done"), "Done")
        self.until(lambda: not self.pg.locator(self.sel("sheet")).is_visible(), "the Settings sheet closed")
        return dict(prefs, hide=hide)

    def _page(self):
        if self.pg is None:
            raise StepError(f"{self.name}: open the dashboard first")

    def facts(self):
        view = next((v for v in self.VIEWS if self.attr(self.sel("tab", view=v), "aria-selected") == "true"), "")
        return {"view": view, "status": self.text(self.sel("status"))}
