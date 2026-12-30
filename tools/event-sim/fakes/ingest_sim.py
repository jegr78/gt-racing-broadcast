"""The YouTube and Twitch ingest of a solo simulcast on one loopback RTMP port
(RACECAST_SIM_RTMP), each publisher read to the end by an ffmpeg of its own.

The simulcast service names its streams `youtube-<key>` and `twitch-<key>`. This port hands
every connection to a fresh `ffmpeg -listen` and reads the platform from the publisher's first
commands. `drop(platform)` cuts that platform's stream and refuses its next ones until
`restore(platform)`, always before the publisher is accepted. No key is kept.

Maintainer tool, not shipped."""
import re
import socket
import subprocess
import threading
import time

HOST = "127.0.0.1"
APP = "live"
PLATFORMS = ("youtube", "twitch")
STREAM_NAME = re.compile(rb"(youtube|twitch)-")
HEAD_MAX = 16384           # the publisher names its stream within its first commands
BACKEND_WAIT_S = 10.0
FLV_PROBE = ("-probesize", "32768", "-analyzeduration", "0")


def sink_argv(ffmpeg, port):
    return [ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error", "-nostats", "-progress", "pipe:1",
            "-threads", "1", *FLV_PROBE, "-listen", "1", "-i", f"rtmp://{HOST}:{port}/{APP}/sim",
            "-c", "copy", "-f", "null", "-"]


def _free_port():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


def _close(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass  # already gone
    sock.close()


class _Link:
    """One publisher's connection with the ffmpeg behind it."""

    def __init__(self, sock):
        self.sock, self.backend, self.proc, self.platform = sock, None, None, ""
        self.dropped = False       # a frame count ffmpeg still held back at the cut no longer counts

    def cut(self):
        for sock in (self.sock, self.backend):
            if sock is not None:
                _close(sock)
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()


class IngestSim:
    def __init__(self, ffmpeg="ffmpeg", popen=subprocess.Popen):
        self.ffmpeg, self._popen = ffmpeg, popen
        self.lock = threading.Lock()
        self.port = None
        self._server = None
        self._links = []
        self._blocked = set()
        self._stats = {p: {"connections": 0, "refused": 0, "bytes": 0, "frames": 0} for p in PLATFORMS}

    @property
    def url(self):
        return f"rtmp://{HOST}:{self.port}/{APP}"

    def env(self):
        return {"RACECAST_SIMULATION": "1", "RACECAST_SIM_RTMP": self.url}

    def start(self):
        self._server = socket.create_server((HOST, 0))
        self.port = self._server.getsockname()[1]
        threading.Thread(target=self._accept, args=(self._server,), daemon=True).start()
        return self

    def stop(self):
        server, self._server = self._server, None
        if server is not None:
            _close(server)
        with self.lock:
            links = list(self._links)
        for link in links:
            link.cut()

    def snapshot(self):
        """{platform: connected, connections, refused, bytes, frames}."""
        with self.lock:
            on = {link.platform for link in self._links}
            return {p: dict(s, connected=p in on) for p, s in self._stats.items()}

    def drop(self, platform):
        """The platform goes away: its stream is cut and every new one refused."""
        with self.lock:
            self._blocked.add(platform)
            links = [link for link in self._links if link.platform == platform]
            for link in links:
                link.dropped = True
        for link in links:
            link.cut()
        return len(links)

    def restore(self, platform):
        with self.lock:
            self._blocked.discard(platform)

    def _accept(self, server):
        while self._server is server:
            try:
                sock, _ = server.accept()
            except OSError:
                return  # stopped
            threading.Thread(target=self._serve, args=(_Link(sock),), daemon=True).start()

    def _serve(self, link):
        with self.lock:
            self._links.append(link)
        try:
            port = _free_port()
            link.proc = self._popen(sink_argv(self.ffmpeg, port), stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            link.backend = self._connect(port, link.proc)
            threading.Thread(target=self._answers, args=(link,), daemon=True).start()
            threading.Thread(target=self._frames, args=(link,), daemon=True).start()
            self._forward(link)
        except OSError:
            pass  # one side went away
        finally:
            link.cut()
            with self.lock:
                self._links.remove(link)
            if link.proc is not None:
                link.proc.wait()

    @staticmethod
    def _connect(port, proc):
        end = time.monotonic() + BACKEND_WAIT_S
        while time.monotonic() < end and proc.poll() is None:
            try:
                return socket.create_connection((HOST, port), timeout=None)
            except OSError:
                time.sleep(0.05)
        raise ConnectionError("the sink's ffmpeg does not listen")

    def _forward(self, link):
        """Publisher to ffmpeg, once named only while the platform is up."""
        head = b""
        while True:
            data = link.sock.recv(65536)
            if not data:
                return
            if not link.platform:
                head = (head + data)[-HEAD_MAX:]
                found = STREAM_NAME.search(head)
                if found and not self._name(link, found.group(1).decode()):
                    return
            else:
                with self.lock:
                    self._stats[link.platform]["bytes"] += len(data)
            link.backend.sendall(data)

    def _name(self, link, platform):
        with self.lock:
            if platform in self._blocked:
                self._stats[platform]["refused"] += 1
                return False
            link.platform = platform
            self._stats[platform]["connections"] += 1
            return True

    @staticmethod
    def _answers(link):
        try:
            while data := link.backend.recv(65536):
                link.sock.sendall(data)
        except OSError:
            pass  # one side went away
        _close(link.sock)

    def _frames(self, link):
        """Add up the video frames ffmpeg read from this publisher."""
        last = 0
        for raw in link.proc.stdout:
            if raw.startswith(b"frame=") and link.platform:
                n = int(raw[6:].strip() or 0)
                with self.lock:
                    if not link.dropped:
                        self._stats[link.platform]["frames"] += max(0, n - last)
                last = max(last, n)
