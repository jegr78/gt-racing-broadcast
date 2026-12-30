"""The Telemetry Sender walkthrough (#1404, #1409): the real `racecast-sender.py` against a
simulated PS5 on loopback, each command in a terminal page the film can show.

`ps5` (replay, loop, from_s, session, grid) starts the PS5. It replays `replay`, else
`[event] replay`, else RACECAST_SIM_GT7_REPLAY, else a synthetic race, to every sender's
receive port. A relative `replay` names a file beside the scenario. `from_s` starts a
recording that many seconds into the session; the synthetic race ignores it. The synthetic
race and a recording drive the relay's own line (`ctx.track_trace`), so their laps count; a
recording off that line is refused. `session: false` keeps the console in its menus: it
sends nothing until `session` starts the replay, as GT7 does at the race start. `grid: true`
starts the synthetic race on a grid slot: GT7's counter reads -1 while the race loads and 0
until the car crossed the line, and the car burns fuel; RACECAST_SIM_GT7_REPLAY is not read then.
`start` (name, mode "event" or "practice", entry, stint, tui, cols, rows, title, chrome)
runs a sender; in event mode it uploads with the code a driver page registered for `entry`
and `stint`, or the only one. `sink` (name) is the SimHub stand-in a dashboard's Send to
another app feeds, `check` (name, entry, stint) runs the sender's `--check` to its end,
`keys` (name, text) types into a terminal, `stop` (name) ends one. Each terminal serves
`term:<name>`, each sender's dashboard `dash:<name>` and each sink `udp:<name>` in
`ctx.urls`, which the `terminal` and `dashboard` page roles use. Every sender gets
127.0.0.1 as its console and bind address, so no screen shows a real address. Its saved
settings live in a file of the run (RACECAST_SENDER_SETTINGS), which `page()` reads."""
import http.client
import ipaddress
import json
import math
import os
import pathlib
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse

import terminal
from roles import NotSaveable, Role, StepError, builtin, party, probe, register, selectors

import gt7_telemetry  # noqa: E402  src/scripts, on the path once `probe` imported `drive`
import race_distance  # noqa: E402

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
_RECEIVED = re.compile(r"received (\d+) packets")
_RESULT = re.compile(r"RESULT: [^\r\n]*(?=\r?\n)")
STOP_S = 3.0
SESSION_S = 1800.0       # the synthetic race outlasts a film, so its counter never drops in a loop
SESSION_MPS = 50.0
SESSION_FUEL_L = 50.0
LOADING_S = 5.0          # GT7's counter reads -1 this long while a race from the grid loads
GRID_WAIT_S = 5.0        # ... and 0 this long before the car leaves its slot
GRID_SLOT = 8
LINE_SHARE = 0.98        # of a recording's sampled positions inside the relay's line area
LINE_EVERY = 60          # one position per second of a recording is checked
SHOWN_NETWORKS = ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24")   # documentation addresses
UNKNOWN_ADDRESS = "<this device's IP>"   # the sender's own name for an address it does not know
# In the page: every /status answer names `address` where the sender names an unknown one.
SHOW_ADDRESS = r"""([unknown, address]) => {
  const real = window.fetch;
  window.fetch = function (input, init) {
    return real.call(this, input, init).then((r) => {
      if (!/^\/status(\?|$)/.test(String(input))) return r;
      return r.clone().json().then((doc) => {
        const lan = doc && doc.lan;
        if (!lan || typeof lan.url !== "string" || lan.url.indexOf(unknown) < 0) return r;
        lan.url = lan.url.replace(unknown, address);
        return new Response(JSON.stringify(doc), {status: r.status, headers: r.headers});
      }, () => r);
    });
  };
}"""


def replay_source(args, event, env):
    """The recording the PS5 replays, or None for the synthetic lap."""
    for value in (args.get("replay"), event.get("replay"), env.get(REPLAY_ENV)):
        if isinstance(value, str) and value.strip():
            return value
    return None


def sender_argv(ps5_port, rx_port, dash_port, url=None, code=None, tui=False, check=False):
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
    return argv


def _free_tcp_port():
    while True:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        if port not in RESERVED_PORTS:
            return port


def _get(port, path):
    """(status, body) of a GET to a dashboard on this device, (None, b"") when it does not answer."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        return resp.status, resp.read()
    except (OSError, http.client.HTTPException):
        return None, b""
    finally:
        conn.close()


def _answers(port, path="/data"):
    return _get(port, path)[0] == 200


def network_url(dash_url):
    """The dashboard's network address on this device, `dash_url` with the view token a phone
    or tablet scans; a StepError while Phone or tablet is off."""
    parts = urllib.parse.urlsplit(dash_url)
    status, body = _get(parts.port, "/status")
    try:
        lan = json.loads(body).get("lan") or {} if status == 200 else None
    except ValueError:
        lan = None
    if lan is None:
        raise StepError(f"the dashboard's status did not answer (HTTP {status})")
    token = urllib.parse.parse_qs(urllib.parse.urlsplit(str(lan.get("url") or "")).query).get("t")
    if not lan.get("on") or not token:
        raise StepError("the dashboard is not on the network: turn on Phone or tablet in its Settings first")
    return f"http://127.0.0.1:{parts.port}/?t={token[0]}"


def shown_address(value):
    """`args.address` as a documentation address (RFC 5737), the only kind a film may show."""
    try:
        ip = ipaddress.ip_address(value) if isinstance(value, str) else None
    except ValueError:
        ip = None
    if ip is None or not any(ip in ipaddress.ip_network(n) for n in SHOWN_NETWORKS):
        raise StepError(f"args.address is a documentation address ({', '.join(SHOWN_NETWORKS)}), not {value!r}")
    return str(ip)


def session_packets(trace, seconds=SESSION_S, mps=SESSION_MPS, grid=False):
    """A synthetic race on `trace` for the PS5, [(seconds, plain packet)]: GT7's counter reads
    1 from the line on and steps at each crossing, with the last and best lap from lap 2.
    With `grid` the race starts as GT7 loads it: the car stands on grid slot GRID_SLOT with the
    counter on -1 for LOADING_S, then on 0 until it crossed the line, and it burns fuel, a
    little on the way to the line and LAP_FUEL_L a lap."""
    drive = probe.drive
    line = drive.Line(trace)
    lap_ms = round(line.length / mps * 1000)
    back = drive.GRID_FRONT_M + drive.GRID_GAP_M * (GRID_SLOT - 1) if grid else 0.0
    wait = LOADING_S + GRID_WAIT_S if grid else 0.0
    out = []
    for i in range(1, int(seconds * probe.HZ) + 1):
        t = i / probe.HZ
        odo = mps * max(0.0, t - wait) - back if grid else mps * i / probe.HZ
        lap = int(odo // line.length) + 1
        x, z = line.at(odo)
        ms = lap_ms if lap > 1 else -1
        speed, fuel = mps, SESSION_FUEL_L
        if grid:
            speed = mps if t > wait else 0.0
            fuel = max(drive.MIN_FUEL_L, fuel - drive.ROLL_FUEL_LPM * (back + min(odo, 0.0)) - drive.LAP_FUEL_L * lap)
            lap = -1 if t <= LOADING_S else lap
        out.append((t, drive.plain_packet(i, lap, speed, x, z, ms, ms, fuel)))
    return out


def on_line(packets, trace):
    """The share of the recording's positions, one a second, that the relay's line area holds:
    the relay drops every sample outside it."""
    race = race_distance.Race(trace)
    seen = inside = 0
    for _t, plain in packets[::LINE_EVERY]:
        pkt = gt7_telemetry.parse_packet(plain)
        seen += 1
        inside += bool(race.in_area(pkt.pos_x, pkt.pos_z))
    return inside / seen if seen else 0.0



def _json_file(path):
    """The JSON object in `path`, {} when there is none."""
    try:
        doc = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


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

    def __init__(self, packets, loop=True, session=True):
        sim = probe._sim_module()
        self.packets = packets
        self.ports, self._lock = set(), threading.Lock()
        self.hb = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.hb.bind(("127.0.0.1", 0))
        self.hb.settimeout(0.2)
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.console = sim.Console(packets, self._send)
        self.stop = threading.Event()
        self.loop = loop
        self.threads = [threading.Thread(target=self._answer, daemon=True)]
        self.threads[0].start()
        if session:
            self.start_session()

    @property
    def in_session(self):
        return len(self.threads) > 1

    def start_session(self):
        """The replay starts, to every sender that heartbeats."""
        t = threading.Thread(target=self.console.run, args=(self.stop,), kwargs={"loop": self.loop}, daemon=True)
        self.threads.append(t)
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
    """A screen that also keeps the start of the raw output, where a check's RESULT line
    stays readable after a narrow screen wrapped it."""

    def __init__(self, cols, rows):
        super().__init__(cols, rows)
        self.head = bytearray()

    def feed(self, data):
        room = HEAD_BYTES - len(self.head)
        if room > 0:
            self.head += data[:room]
        super().feed(data)


class _Term:
    def __init__(self, page, kind, rx=None, port=None):
        self.page, self.kind, self.rx, self.port = page, kind, rx, port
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
    """`ps5` (replay, loop, from_s, session, grid), `session`, `start` (name, mode, entry, stint, tui,
    cols, rows, title, chrome), `sink` (name), `check` (name, entry, stint), `keys` (name,
    text), `stop` (name). `from_s` skips that many seconds of a recording and is ignored by
    the synthetic race. `grid` starts the synthetic race from a grid slot behind the line, GT7's
    counter on -1 and 0 before the line, with fuel burning."""
    kind = "sender"
    path_args = {"ps5": ("replay",)}   # the loader resolves these against the scenario's folder

    def open(self):
        self.ps5 = None
        self.source = None
        self.terms = {}
        self.early = []     # hard findings of terminals replaced after an unasked exit
        self.settings = tempfile.mkdtemp(prefix="sender-settings-")   # never this machine's saved settings

    def saved(self):
        raise NotSaveable("its simulated PS5 and terminals belong to this run")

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

    @staticmethod
    def _chrome(args):
        chrome = args.get("chrome", "mac")
        if chrome not in terminal.CHROMES:
            raise StepError(f"args.chrome is one of {', '.join(map(repr, terminal.CHROMES))}, not {chrome!r}")
        return chrome

    def _term(self, args):
        name = args.get("name")
        if name not in self.terms:
            raise StepError(f"no terminal {name!r}")
        return name, self.terms[name]

    # -- running --------------------------------------------------------------------
    def _settings_file(self, name):
        return os.path.join(self.settings, name + ".json")

    def _spawn(self, name, kind, argv, args, size, chrome="mac", **extra):
        old = self.terms.pop(name, None)
        if old is not None:
            self.early += self._ended_early(name, old)
            self._end(name, old)
        page = terminal.TerminalPage(argv, str(args.get("title") or name), *size, chrome=chrome,
                                     env={"RACECAST_SENDER_SETTINGS": self._settings_file(name)})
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
        grid = args.get("grid", False)
        if type(grid) is not bool:
            raise StepError(f"args.grid is true or false, not {grid!r}")
        path = replay_source(args, self.ctx.event, {} if grid else os.environ)
        if grid and path is not None:
            raise StepError("args.grid starts the synthetic race from its grid: a recording starts as it was recorded")
        from_s = start_offset(args.get("from_s", 0))   # the synthetic race ignores it
        session = args.get("session", True)
        if type(session) is not bool:
            raise StepError(f"args.session is true or false, not {session!r}")
        trace = self._line()
        if path is None:
            packets, self.source = session_packets(trace, grid=grid), "synthetic"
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
            share = on_line(packets, trace)
            if share < LINE_SHARE:
                raise StepError(f"the replay {os.path.basename(path)} drives off the relay's line "
                                f"({share:.0%} inside it), so no lap of it counts: give the run the "
                                "layout's data (`racecast gt7-data update`) or replay a recording of it")
        self.ps5 = _Playstation(packets, loop=args.get("loop", True) is not False, session=session)
        return {"source": self.source, "packets": len(packets), "seconds": round(packets[-1][0], 1),
                "port": self.ps5.port, "session": session}

    def _line(self):
        """The line the relay counts laps on: the run's, else the drivers' synthetic lap."""
        if self.ctx.track_trace:
            return self.ctx.track_trace
        length = float(self.ctx.event.get("track_length_m", probe.drive.DEFAULT_TRACK_M))
        return probe.drive.trace(probe.drive.synthetic_path(length))

    def act_session(self, args):
        """The race starts on the console: a PS5 started with `session: false` begins its replay."""
        self._needs_ps5()
        if self.ps5.in_session:
            raise StepError("the PS5's session runs already")
        self.ps5.start_session()
        return {"session": True}

    def act_start(self, args):
        name = self._name(args)
        mode = args.get("mode", "event")
        if mode not in ("event", "practice"):
            raise StepError(f"args.mode is 'event' or 'practice', not {mode!r}")
        self._needs_ps5()
        code = self._code(args) if mode == "event" else None
        size = self._size(args)
        chrome = self._chrome(args)
        rx, dash = probe._free_udp_port(), _free_tcp_port()
        url = self.ctx.url("relay") + "/console/drive/ingest" if code else None
        argv = sender_argv(self.ps5.port, rx, dash, url=url, code=code, tui=bool(args.get("tui")))
        term = self._spawn(name, "sender", argv, args, size, chrome, rx=rx, port=dash)
        dash_url = f"http://127.0.0.1:{dash}/"
        self._until(term, lambda: _answers(dash), "the dashboard")
        self.ctx.urls["dash:" + name] = term.dash = dash_url
        return {"started": True, "term": self.ctx.urls["term:" + name], "dash": dash_url}

    def act_sink(self, args):
        name = self._name(args)
        size = self._size(args, SINK_SIZE)
        port = probe._free_udp_port()
        term = self._spawn(name, "sink", [sys.executable, UDP_COUNT, "--port", str(port)], args, size,
                           self._chrome(args), port=port)
        self._until(term, lambda: "listening on UDP" in term.text(), "the sink")
        self.ctx.urls["udp:" + name] = f"udp://127.0.0.1:{port}"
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
        for prefix in ("term:", "dash:", "udp:"):
            self.ctx.urls.pop(prefix + name, None)
        term.page.close()

    def page(self):
        out = {"ps5": {"port": self.ps5.port, "source": self.source, "packets": len(self.ps5.packets)}
               if self.ps5 is not None else {}, "sender": {}, "sink": {}, "check": {}}
        for name, term in self.terms.items():
            if term.kind == "sender":
                out["sender"][name] = {"started": term.dash is not None, "running": term.running(),
                                       "dash": term.dash, "settings": self._saved(name)}
            elif term.kind == "sink":
                counts = _RECEIVED.findall(term.text())
                out["sink"][name] = {"received": int(counts[-1]) if counts else 0, "running": term.running()}
            elif term.result is not None:
                out["check"][name] = dict(term.result)
        return out

    def _saved(self, name):
        """The sender's saved settings, {} before it saved any."""
        return _json_file(self._settings_file(name))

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
    """A sender's dashboard page, as its browser shows it. `open` shows `dash:<instance>` (or
    `service`): `network: true` opens its network address with the view token, as a phone
    that scanned the QR code; `address` (a documentation address) stands in for the
    `<this device's IP>` the sender names on a loopback-only run, so the QR code draws;
    `mobile: true` opens it as a phone. `view` (full, simple, log) clicks a tab; `settings`
    (speed, temp, tyre, hide: widget ids, lan: the Phone or tablet switch, forward: the name
    of a running sink for Send to another app, back: default true) sets them in its Settings
    tab and waits until the sender took each change it sends; `hold` keeps it in view."""
    kind = "dashboard"
    prefix = "dash:"
    ready = selectors.READY["DASHBOARD"]
    sources = selectors.SOURCES["DASHBOARD"]
    selectors = selectors.DASHBOARD
    VIEWS = ("full", "simple", "log")
    TABS = VIEWS + ("settings",)
    PREFS = {"speed": ("kmh", "mph"), "temp": ("c", "f"), "tyre": ("both", "avg", "now")}
    SENT = ("speed", "temp")     # the units the sender saves; the rest stays with this screen
    WIDGETS = ("rpm", "speed", "position", "gear", "pedals", "tyres", "fuel", "laps", "delta", "trace")
    CHIPS = ("rc", "hint", "ps", "up")

    def act_open(self, args):
        spec = dict(args)
        address = shown_address(spec.pop("address")) if "address" in spec else None
        network = spec.pop("network", False)
        if type(network) is not bool:
            raise StepError(f"open: args.network is true or false, not {network!r}")
        if network:
            base = self.ctx.url(spec.get("service", self.own_service()))
            spec["service"] = "net:" + self.instance
            self.ctx.urls[spec["service"]] = network_url(base)
        out = super().act_open(spec)
        if address is not None:
            self.pg.evaluate(SHOW_ADDRESS, [UNKNOWN_ADDRESS, address])
        return out

    def act_view(self, args):
        view = args.get("view")
        if view not in self.VIEWS:
            raise StepError(f"view: args.view is one of {', '.join(map(repr, self.VIEWS))}, not {view!r}")
        self._page()
        self._tab(view)
        return {"view": view}

    def _tab(self, view):
        tab = self.sel("tab", view=view)
        self.click(tab, f"the {view.capitalize()} tab")
        self.until(lambda: self.attr(tab, "aria-selected") == "true", f"the {view.capitalize()} view")

    def _checked(self, args):
        prefs = {k: args[k] for k in self.PREFS if k in args}
        for key, value in prefs.items():
            if value not in self.PREFS[key]:
                raise StepError(f"settings: args.{key} is one of {', '.join(map(repr, self.PREFS[key]))}, "
                                f"not {value!r}")
        hide = args.get("hide", [])
        if not isinstance(hide, list) or any(w not in self.WIDGETS for w in hide):
            raise StepError(f"settings: hide lists widgets of {', '.join(self.WIDGETS)}, not {hide!r}")
        for key in ("lan", "back"):
            if key in args and type(args[key]) is not bool:
                raise StepError(f"settings: args.{key} is true or false, not {args[key]!r}")
        target = None
        if "forward" in args:
            sink = args["forward"]
            url = self.ctx.urls.get(f"udp:{sink}") if isinstance(sink, str) else None
            if url is None:
                raise StepError(f"settings: args.forward names a running sink, not {sink!r}")
            target = url.split("//", 1)[1]
        if not prefs and not hide and "lan" not in args and target is None:
            raise StepError("settings needs speed, temp, tyre, hide, lan or forward")
        return prefs, hide, target

    def _refused(self, note, what):
        """Fail when the page tells the driver that the change did not reach the sender."""
        if self.attr(self.sel(note), "data-tone") == "bad":
            raise StepError(f"{what}: the page says {self.text(self.sel(note))!r}")

    def _sent(self, act, what):
        """Run `act`, a click that posts to the sender, and fail unless the sender took it. The
        page posts once more after a 403 with a fresh run token, so the last answer counts."""
        got = []

        def seen(resp):
            if resp.request.method == "POST" and urllib.parse.urlsplit(resp.url).path == "/settings":
                got.append(resp.status)
        self.pg.on("response", seen)
        try:
            act()
            self.until(lambda: any(code != 403 for code in got), f"{what}: the sender's answer")
        finally:
            self.pg.remove_listener("response", seen)
        code = next(code for code in got if code != 403)
        if code != 200:
            raise StepError(f"{what}: the sender answered HTTP {code}")

    def act_settings(self, args):
        prefs, hide, target = self._checked(args)
        self._page()
        self._tab("settings")
        self.until(lambda: self.pg.locator(self.sel("sheet")).is_visible(), "the Settings tab")
        for key, value in prefs.items():
            button = self.sel("pref", pref=key, value=value)
            if key in self.SENT:
                self._sent(lambda b=button, k=key, v=value: self.click(b, f"{k} {v}"), f"{key} {value}")
                self._refused("units_note", f"{key} {value}")
            else:
                self.click(button, f"{key} {value}")
            self.until(lambda b=button: self.attr(b, "aria-pressed") == "true", f"{key} set to {value}")
        for widget in hide:
            button = self.sel("widget", id=widget)
            if self.attr(button, "aria-pressed") != "false":
                self.click(button, f"widget {widget}")
            self.until(lambda b=button: self.attr(b, "aria-pressed") == "false", f"{widget} hidden")
        if "lan" in args:
            self._lan(args["lan"])
        if target is not None:
            self.fill(self.sel("fwd_input"), target, "the app's address")
            self._sent(lambda: self.click(self.sel("fwd_add"), "Add"), f"send to {target}")
            self.until(lambda: target in self.texts(self.sel("fwd_targets")), f"{target} in the list")
            self._refused("fwd_note", f"send to {target}")
        if args.get("back", True):
            self.click(self.sel("done"), "Back to the dashboard")
            self.until(lambda: not self.pg.locator(self.sel("sheet")).is_visible(), "the dashboard")
        return dict(prefs, hide=hide, **({"lan": args["lan"]} if "lan" in args else {}),
                    **({"forward": target} if target else {}))

    def _lan(self, on):
        switch = self.sel("lan")
        want = "true" if on else "false"
        if self.attr(switch, "aria-checked") != want:
            self._sent(lambda: self.click(switch, "Phone or tablet"), "Phone or tablet")
        self.until(lambda: self.attr(switch, "aria-checked") == want
                   and self.pg.locator(self.sel("lan_box")).is_visible() == on, f"Phone or tablet {want}",
                   timeout=15)
        self._refused("lan_note", "Phone or tablet")

    def _page(self):
        if self.pg is None:
            raise StepError(f"{self.name}: open the dashboard first")

    def facts(self):
        view = next((v for v in self.TABS if self.attr(self.sel("tab", view=v), "aria-selected") == "true"), "")
        chips = {k: self.text(self.sel("chip", chip=k)) for k in self.CHIPS}
        return {"view": view, "status": self.text(self.sel("status")), "chips": chips,
                "qr": self.pg.locator(self.sel("qr")).is_visible(),
                "address": self.text(self.sel("lan_url")), "log": self.count(self.sel("log_lines")),
                "forward": self.texts(self.sel("fwd_targets")), "fits": self._fits(),
                "fuel_per_lap": self.text(self.sel("fuel_per_lap", view=view)) if view in ("full", "simple") else ""}

    def _fits(self):
        """Whether the shown view needs no scrolling and no widget cuts its content off."""
        return self.pg.evaluate("""() => {
          const view = [...document.querySelectorAll('.view')].find(v => v.offsetParent !== null);
          if (!view) return false;
          const page = document.scrollingElement;
          if (page.scrollHeight > innerHeight + 1) return false;
          return [...view.querySelectorAll('.cell')].filter(c => c.offsetParent !== null).every(c =>
            c.getBoundingClientRect().bottom <= innerHeight + 1 && c.scrollHeight <= c.clientHeight + 1);
        }""")
