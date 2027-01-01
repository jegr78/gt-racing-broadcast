#!/usr/bin/env python3
"""Solo simulcast daemon: OBS publishes to a loopback RTMP listener, and this process
copies the stream unchanged to YouTube and Twitch, one ffmpeg pusher per platform.
A pusher that fails restarts on its own while the other keeps sending.

    python3 src/scripts/simulcast.py serve --runtime-dir DIR

Keys arrive only over the token-guarded loopback control port (POST /targets) and
stay in memory. A pusher's stderr is redacted before it is logged or reported.
Stdlib only, like the relay: it never imports config.py or http_util."""
import argparse
import collections
import json
import logging
import os
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from urllib.parse import quote
from urllib.request import Request, urlopen

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import atomic_replace  # noqa: E402
from http_server import NumericThreadingHTTPServer  # noqa: E402
import services  # noqa: E402
import simulation  # noqa: E402

LOG = logging.getLogger("simulcast")

HOST = "127.0.0.1"
RTMP_PORT = 53005
CONTROL_PORT = 53006
APP = "live"
PLATFORMS = ("youtube", "twitch")
SERVERS = {"youtube": "rtmps://a.rtmps.youtube.com:443/live2",
           "twitch": "rtmps://ingest.global-contribute.live-video.net/app"}
TOKEN_HEADER = "X-Simulcast-Token"
INFO_FILE = "simulcast.json"
PID_FILE = "simulcast.pid"
LOG_FILE = "simulcast.log"
BUNDLE_DIR = "bundle-simulcast"   # its own folder: the relay's bundle pruning never reaches it
TS_PACKET = 188
READ_SIZE = TS_PACKET * 348
QUEUE_MAX_BYTES = 16 * 1024 * 1024    # about 20 s at 6 Mbps; a pusher further behind loses the backlog
STALL_S = 10.0          # input arrives but the platform takes no bytes: restart that pusher
FED_RECENT_S = 2.0
RW_TIMEOUT_US = "10000000"
BACKOFF_S = (1, 2, 5, 10, 20, 30)
LISTEN_RESTART_S = 0.5
END_GRACE_S = 5.0

IDLE, CONNECTING, LIVE, RETRYING = "idle", "connecting", "live", "retrying"


def redact(text, keys):
    """`text` with every key (and its URL-quoted form) replaced by ***."""
    out = text or ""
    for key in keys or ():
        if key:
            for form in {key, quote(key, safe="")}:
                out = out.replace(form, "***")
    return out


def listen_url(port):
    return f"rtmp://{HOST}:{port}/{APP}"


def platform_url(platform, key, environ=None):
    """The ingest URL with the key for `platform`. In a simulation it is the loopback
    sink (RACECAST_SIM_RTMP); without one it raises instead of reaching a platform."""
    if simulation.active(environ):
        sink = simulation.rtmp_target(environ)
        if not sink:
            raise ValueError("simulation without RACECAST_SIM_RTMP: no platform target")
        return f"{sink}/{platform}-{key}"
    return f"{SERVERS[platform]}/{key}"


def listener_argv(ffmpeg, port):
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "warning",
            "-listen", "1", "-i", listen_url(port) + "/obs",
            "-c", "copy", "-f", "mpegts", "pipe:1"]


def pusher_argv(ffmpeg, url):
    return [ffmpeg, "-hide_banner", "-loglevel", "warning", "-nostats",
            "-progress", "pipe:1", "-f", "mpegts", "-i", "pipe:0",
            "-c", "copy", "-f", "flv",
            # MPEG-TS carries no AAC setup, so without this the first one goes out empty.
            "-flvflags", "+aac_seq_header_detect", "-rw_timeout", RW_TIMEOUT_US, url]


def current_mode(environ=None):
    return "simulation" if simulation.active(environ) else "live"


def backoff(attempt):
    return BACKOFF_S[min(attempt, len(BACKOFF_S) - 1)]


def _popen(argv, **kw):
    return subprocess.Popen(argv, env=services.external_tool_env(),
                            **services.no_window_kwargs(), **kw)


def kill_tree(proc, os_name=os.name, run=subprocess.run):
    """Kill `proc` and, on Windows, its children: a package manager's ffmpeg.exe can be a
    launcher whose child is the real ffmpeg."""
    argv = services.stop_commands(os_name, proc.pid, force=True)
    if argv and proc.poll() is None:
        try:
            run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=END_GRACE_S, **services.no_window_kwargs())
        except (OSError, subprocess.SubprocessError) as exc:
            LOG.warning("taskkill failed: %s", type(exc).__name__)
    try:
        proc.kill()
    except OSError:
        pass  # already gone


class Pusher:
    """One platform: a queue fed by the listener and an ffmpeg that sends it on.
    feed() never blocks; a queue past QUEUE_MAX_BYTES is dropped whole."""

    def __init__(self, platform, key, ffmpeg="ffmpeg", popen=_popen, url_for=platform_url):
        self.platform, self.key, self.ffmpeg = platform, key, ffmpeg
        self._popen, self._url_for = popen, url_for
        self._cond = threading.Condition()
        self._queue = collections.deque()
        self._qbytes = 0
        self._active = False
        self._session = 0        # bumped per start, so a draining old thread never takes over
        self._proc = None
        self._thread = None
        self.state, self.error, self.bytes_out = IDLE, "", 0
        self.restarts, self.dropped, self.since = 0, 0, time.time()
        self._fed_at = self._progress_at = 0.0   # monotonic
        self.down_since = None   # wall clock since the target is not live in a session

    def _set(self, state, error=None):
        if state != self.state:
            LOG.info("%s: %s", self.platform, state)
            self.since = time.time()
            if state == LIVE or state == IDLE:
                self.down_since = None
            elif self.down_since is None:
                self.down_since = self.since
        self.state = state
        if error is not None:
            self.error = redact(error, [self.key])

    def status(self):
        with self._cond:
            return {"state": self.state, "error": self.error, "bytes": self.bytes_out,
                    "restarts": self.restarts, "dropped": self.dropped,
                    "since": round(self.since, 1),
                    "down_since": None if self.down_since is None else round(self.down_since, 1)}

    def feed(self, chunk):
        with self._cond:
            if not self._active:
                return
            self._queue.append(chunk)
            self._qbytes += len(chunk)
            self._fed_at = time.monotonic()
            if self._qbytes > QUEUE_MAX_BYTES:
                self._queue.clear()
                self._qbytes = 0
                self.dropped += 1
            self._cond.notify()

    def _live(self, session):
        return self._active and self._session == session

    def start(self):
        with self._cond:
            if self._active:
                return
            self._active = True
            self._session += 1
            session = self._session
            self._queue.clear()
            self._qbytes = 0
        self._thread = threading.Thread(target=self._run, args=(session,),
                                        name=f"push-{self.platform}", daemon=True)
        self._thread.start()

    def stop(self, wait=True):
        """End the session: the pusher closes its ffmpeg's input, which then exits."""
        with self._cond:
            self._active = False
            self._cond.notify_all()
        t = self._thread
        if wait and t is not None and t is not threading.current_thread():
            t.join(END_GRACE_S + 2)

    def _next_chunk(self, session):
        with self._cond:
            while self._live(session) and not self._queue:
                self._cond.wait(1.0)
            if not self._live(session):
                return None
            chunk = self._queue.popleft()
            self._qbytes -= len(chunk)
            return chunk

    def _pump_progress(self, proc):
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            if line.startswith("total_size="):
                try:
                    size = int(line.split("=", 1)[1])
                except ValueError:
                    continue
                with self._cond:
                    if size > self.bytes_out or proc is not self._proc:
                        self._progress_at = time.monotonic()
                    self.bytes_out = size
                    if size > 0 and self.state != LIVE and proc is self._proc:
                        self._set(LIVE, "")

    def _pump_stderr(self, proc):
        for raw in proc.stderr:
            line = redact(raw.decode("utf-8", "replace").rstrip(), [self.key])
            if "AAC sequence header:" in line:   # ffmpeg logs the setup it found as a warning
                LOG.info("[%s ffmpeg] %s", self.platform, line)
            elif line:
                LOG.warning("[%s ffmpeg] %s", self.platform, line)
                with self._cond:
                    self.error = line

    def _run(self, session):
        attempt = 0
        while True:
            with self._cond:
                if not self._live(session):
                    break
                self._set(CONNECTING)
            try:
                url = self._url_for(self.platform, self.key)
                proc = self._popen(pusher_argv(self.ffmpeg, url), stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            except (OSError, ValueError) as exc:
                proc = None
                with self._cond:
                    if self._live(session):
                        self._set(RETRYING, f"could not start ffmpeg: {exc}")
            if proc is not None:
                with self._cond:
                    self._proc = proc
                    self.bytes_out = 0
                    self._progress_at = time.monotonic()
                threading.Thread(target=self._pump_progress, args=(proc,), daemon=True).start()
                threading.Thread(target=self._pump_stderr, args=(proc,), daemon=True).start()
                threading.Thread(target=self._watch, args=(proc,), daemon=True).start()
                self._write_until_end(proc, session)
                with self._cond:
                    was_live = self.state == LIVE
                    if self._proc is proc:
                        self._proc = None
                if was_live:
                    attempt = 0
            with self._cond:
                if not self._live(session):
                    break
                self.restarts += 1
                self._set(RETRYING)
            self._wait(backoff(attempt), session)
            attempt += 1
            with self._cond:
                if self._live(session):
                    self._queue.clear()
                    self._qbytes = 0
        with self._cond:
            if self._session == session and not self._active:
                self._set(IDLE)

    def _write_until_end(self, proc, session):
        try:
            while proc.poll() is None:
                chunk = self._next_chunk(session)
                if chunk is None:
                    break
                proc.stdin.write(chunk)
                proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass  # ffmpeg exited; its exit code decides the retry
        try:
            proc.stdin.close()
        except (OSError, ValueError):
            pass  # already closed
        try:
            proc.wait(END_GRACE_S)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            proc.wait()

    def stalled(self, now=None):
        """True while input arrives but this pusher's ffmpeg has sent nothing for STALL_S."""
        now = time.monotonic() if now is None else now
        with self._cond:
            return (self._proc is not None and now - self._fed_at < FED_RECENT_S
                    and now - self._progress_at > STALL_S)

    def _watch(self, proc, interval=1.0):
        """Kill an ffmpeg stuck on a dead connection; the retry loop then reconnects.
        A blocked stdin write cannot see that by itself."""
        while proc.poll() is None:
            time.sleep(interval)
            if proc is not self._proc:
                return
            if self.stalled():
                with self._cond:
                    self._set(RETRYING, f"no data reached {self.platform} for {STALL_S:.0f} s")
                LOG.warning("%s: stalled, restarting its ffmpeg", self.platform)
                kill_tree(proc)
                return

    def _wait(self, seconds, session):
        with self._cond:
            end = time.monotonic() + seconds
            while self._live(session) and time.monotonic() < end:
                self._cond.wait(end - time.monotonic())


class Simulcast:
    """The listener and its pushers. Pushers run only while OBS publishes."""

    def __init__(self, rtmp_port=RTMP_PORT, ffmpeg="ffmpeg", popen=_popen, url_for=platform_url):
        self.rtmp_port, self.ffmpeg, self._popen = rtmp_port, ffmpeg, popen
        self._url_for = url_for
        self._lock = threading.Lock()
        self._pushers = {}
        self.publishing = False
        self.publishing_since = None
        self.mode = current_mode()
        self._running = True
        self._listener = None

    def set_targets(self, keys):
        """Replace the targets with {platform: key}; a changed key restarts its pusher."""
        keys = {p: k for p, k in (keys or {}).items() if p in PLATFORMS and k}
        with self._lock:
            old = self._pushers
            new = {}
            for platform, key in keys.items():
                cur = old.get(platform)
                if cur is not None and cur.key == key:
                    new[platform] = cur
                else:
                    new[platform] = Pusher(platform, key, self.ffmpeg, popen=self._popen,
                                           url_for=self._url_for)
                    if self.publishing:
                        new[platform].start()
            gone = [p for name, p in old.items() if new.get(name) is not p]
            self._pushers = new
        for p in gone:
            p.stop()
        LOG.info("targets: %s", ", ".join(sorted(keys)) or "none")

    def status(self):
        with self._lock:
            pushers = dict(self._pushers)
            publishing = self.publishing
            since = self.publishing_since
        return {"ok": True, "publishing": publishing, "mode": self.mode,
                "publishing_since": None if since is None else round(since, 1),
                "rtmp_url": listen_url(self.rtmp_port),
                "targets": {name: p.status() for name, p in pushers.items()}}

    def _each(self):
        with self._lock:
            return list(self._pushers.values())

    def serve_listener(self):
        while self._running:
            try:
                proc = self._popen(listener_argv(self.ffmpeg, self.rtmp_port),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE)
            except OSError as exc:
                LOG.error("could not start the listener: %s", exc)
                time.sleep(BACKOFF_S[-1])
                continue
            self._listener = proc
            threading.Thread(target=_log_lines, args=(proc.stderr, "listener"), daemon=True).start()
            self._read_publisher(proc)
            try:
                proc.wait(END_GRACE_S)
            except subprocess.TimeoutExpired:
                kill_tree(proc)
                proc.wait()
            time.sleep(LISTEN_RESTART_S)

    def _read_publisher(self, proc):
        rest = b""
        while True:
            data = proc.stdout.read1(READ_SIZE)
            if not data:
                break
            if not self.publishing:
                with self._lock:
                    self.publishing = True
                    self.publishing_since = time.time()
                LOG.info("OBS is publishing")
                for p in self._each():
                    p.start()
            data = rest + data
            cut = len(data) - len(data) % TS_PACKET
            rest = data[cut:]
            if cut:
                chunk = data[:cut]
                for p in self._each():
                    p.feed(chunk)
        if self.publishing:
            LOG.info("OBS stopped publishing")
        with self._lock:
            self.publishing = False
            self.publishing_since = None
        for p in self._each():
            p.stop(wait=False)

    def shutdown(self):
        self._running = False
        proc = self._listener
        if proc is not None and proc.poll() is None:
            kill_tree(proc)
        for p in self._each():
            p.stop()


def _log_lines(stream, tag):
    for raw in stream:
        line = raw.decode("utf-8", "replace").rstrip()
        if line:
            LOG.warning("[%s] %s", tag, line)


def make_handler(sim, token, on_stop):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self):
            given = self.headers.get(TOKEN_HEADER) or ""
            return secrets.compare_digest(given.encode(), token.encode())

        def do_GET(self):
            if not self._authorized():
                return self._send({"ok": False, "error": "unauthorized"}, 403)
            if self.path == "/status":
                return self._send(sim.status())
            return self._send({"ok": False, "error": "not found"}, 404)

        def do_POST(self):
            if not self._authorized():
                return self._send({"ok": False, "error": "unauthorized"}, 403)
            try:
                n = min(int(self.headers.get("Content-Length") or 0), 64 * 1024)
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, OSError):
                return self._send({"ok": False, "error": "bad request"}, 400)
            if self.path == "/targets":
                targets = body.get("targets") if isinstance(body, dict) else None
                if not isinstance(targets, dict):
                    return self._send({"ok": False, "error": "targets must be an object"}, 400)
                sim.set_targets({str(p): str(k) for p, k in targets.items()})
                return self._send(sim.status())
            if self.path == "/stop":
                self._send({"ok": True})
                threading.Thread(target=on_stop, daemon=True).start()
                return None
            return self._send({"ok": False, "error": "not found"}, 404)
    return Handler


def info_path(runtime_dir):
    return os.path.join(runtime_dir, INFO_FILE)


def write_info(runtime_dir, info):
    path = info_path(runtime_dir)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(info, fh)
    atomic_replace.replace(tmp, path)


def read_info(runtime_dir):
    try:
        with open(info_path(runtime_dir), encoding="utf-8") as fh:
            info = json.load(fh)
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and info.get("token") else None


def _request(info, method, path, payload=None, timeout=3.0):
    url = f"http://{HOST}:{int(info['control_port'])}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, method=method,
                  headers={TOKEN_HEADER: info["token"], "Content-Type": "application/json",
                           "User-Agent": "racecast-simulcast/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def client_status(runtime_dir, timeout=2.0):
    """The daemon's status, or None when it does not run or answer."""
    info = read_info(runtime_dir)
    if not info:
        return None
    try:
        return _request(info, "GET", "/status", timeout=timeout)
    except Exception:  # noqa: BLE001  a dead daemon is "not running"
        return None


def client_set_targets(runtime_dir, keys, timeout=3.0):
    """Hand {platform: key} to the daemon. Returns (status, "") or (None, note)."""
    info = read_info(runtime_dir)
    if not info:
        return None, "simulcast is not running"
    try:
        return _request(info, "POST", "/targets", {"targets": keys}, timeout=timeout), ""
    except Exception as exc:  # noqa: BLE001
        return None, f"simulcast did not answer: {type(exc).__name__}"


def client_stop(runtime_dir, timeout=3.0):
    """Ask the daemon to exit; a daemon that does not answer is stopped by its PID.
    True when one was running."""
    info = read_info(runtime_dir)
    if info:
        try:
            _request(info, "POST", "/stop", {}, timeout=timeout)
            return True
        except Exception:  # noqa: BLE001  fall through to the PID
            pass
    pid_path = os.path.join(runtime_dir, PID_FILE)
    pid = services.read_pid(pid_path)
    if pid and services.pid_alive(pid):
        return services.stop_pid(pid, pid_path, is_target=_is_daemon)
    return False


def _is_daemon(pid):
    return "simulcast" in (services._pid_cmdline(pid) or "").lower()


def daemon_argv(runtime_dir, frozen=None, executable=None):
    """argv that runs the daemon: the frozen binary re-invokes itself, else python3."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    executable = executable or sys.executable
    if frozen:
        return [executable, "simulcast", "run", "--runtime-dir", runtime_dir]
    return [executable, os.path.join(HERE, "simulcast.py"), "serve", "--runtime-dir", runtime_dir]


def daemon_env(runtime_dir, frozen=None, environ=None):
    """Environment for the detached daemon. A frozen binary re-invoking itself needs its
    own extraction dir, or it dies with its parent (see racecast._frozen_child_env)."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if not frozen:
        return None
    env = dict(os.environ if environ is None else environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    bundle = os.path.join(runtime_dir, BUNDLE_DIR)
    try:
        os.makedirs(bundle, exist_ok=True)
    except OSError:
        return env
    services.prune_bundle_dirs(bundle)   # only called when no daemon answers
    return services.daemon_bundle_env(env, bundle)


def wait_gone(runtime_dir, wait_s, sleep=time.sleep):
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        if client_status(runtime_dir, timeout=0.5) is None:
            return True
        sleep(0.2)
    return False


def ensure_running(runtime_dir, argv=None, wait_s=10.0, start=services.start_detached,
                   sleep=time.sleep, stop=None):
    """Start the daemon when it does not answer, and wait until it does. A daemon of the
    other mode (simulation or live) is replaced unless OBS publishes to it.
    Returns (status, "") or (None, note)."""
    stop = stop or client_stop
    st = client_status(runtime_dir)
    if st is not None and st.get("mode", "live") == current_mode():
        return st, ""
    if st is not None:
        if st.get("publishing"):
            return None, (f"a {st.get('mode', 'live')} simulcast is still streaming. "
                          "Stop it before this one starts")
        stop(runtime_dir)
        if not wait_gone(runtime_dir, wait_s, sleep):
            return None, f"the {st.get('mode', 'live')} simulcast did not stop"
    try:
        start(argv or daemon_argv(runtime_dir), os.path.join(runtime_dir, LOG_FILE),
              os.path.join(runtime_dir, PID_FILE), env=daemon_env(runtime_dir))
    except OSError as exc:
        return None, f"could not start simulcast: {exc}"
    end = time.monotonic() + wait_s
    while time.monotonic() < end:
        sleep(0.2)
        st = client_status(runtime_dir)
        if st is not None:
            return st, ""
    return None, f"simulcast did not start within {wait_s:.0f} s. Check {LOG_FILE}"


def apply_dual(refs, fetch_key, runtime_dir, set_loopback, ensure=None, push=None):
    """Fetch both keys, hand them to the daemon (started when missing) and point OBS
    at its listener. `refs` is {platform: key reference}; fetch_key(ref) gives
    (key, error); set_loopback(url) gives (ok, note). Returns (ok, note) without a key."""
    ensure = ensure or ensure_running
    push = push or client_set_targets
    keys = {}
    for platform in PLATFORMS:
        key, err = fetch_key(refs.get(platform) or "")
        if err:
            return False, f"{platform}: {err}"
        keys[platform] = key
    st, note = ensure(runtime_dir)
    if st is None:
        return False, note
    if st.get("publishing"):
        return False, ("OBS is streaming through simulcast. Stop the broadcast before "
                       "changing the stream target.")
    st, note = push(runtime_dir, keys)
    keys.clear()
    if st is None:
        return False, note
    ok, note = set_loopback(st.get("rtmp_url") or "")
    if not ok:
        return False, note
    return True, "stream target set on YouTube and Twitch (simulcast)"


def wait_live(runtime_dir, platform, timeout_s, sleep=time.sleep, status=client_status):
    """Poll until `platform` reports live. Returns its last status dict (or None)."""
    end = time.monotonic() + timeout_s
    last = None
    while True:
        st = status(runtime_dir)
        last = ((st or {}).get("targets") or {}).get(platform)
        if last and last.get("state") == LIVE:
            return last
        if time.monotonic() >= end:
            return last
        sleep(0.5)


def serve(runtime_dir, rtmp_port=RTMP_PORT, control_port=CONTROL_PORT, ffmpeg="ffmpeg"):
    os.makedirs(runtime_dir, exist_ok=True)
    sim = Simulcast(rtmp_port, ffmpeg)
    token = secrets.token_urlsafe(24)
    done = threading.Event()
    server = NumericThreadingHTTPServer((HOST, control_port), make_handler(sim, token, done.set))
    server.daemon_threads = True
    write_info(runtime_dir, {"pid": os.getpid(), "control_port": server.server_address[1],
                             "rtmp_url": listen_url(rtmp_port), "token": token,
                             "mode": sim.mode})
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=sim.serve_listener, daemon=True).start()
    LOG.info("simulcast listening on %s, control on %s:%s", listen_url(rtmp_port), HOST,
             server.server_address[1])
    try:
        while not done.wait(1.0):
            pass
    except KeyboardInterrupt:
        pass  # Ctrl+C is a normal stop
    finally:
        LOG.info("simulcast stopping")
        server.shutdown()      # first, so nobody adopts a daemon whose pushers are ending
        try:
            if (read_info(runtime_dir) or {}).get("token") == token:
                os.remove(info_path(runtime_dir))
        except OSError:
            pass  # already removed
        sim.shutdown()
    return 0


def main(argv=None):
    import logsetup
    logsetup.harden_stdio()
    ap = argparse.ArgumentParser(description="Solo simulcast: copy the OBS stream to YouTube and Twitch.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="run the daemon in the foreground")
    s.add_argument("--runtime-dir", required=True, help="where the status file and log live")
    s.add_argument("--rtmp-port", type=int, default=RTMP_PORT, help="loopback port OBS publishes to")
    s.add_argument("--control-port", type=int, default=CONTROL_PORT, help="loopback control port")
    s.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg binary (default: on PATH)")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s %(levelname)s %(message)s")
    return serve(a.runtime_dir, a.rtmp_port, a.control_port, a.ffmpeg)


if __name__ == "__main__":
    sys.exit(main())
