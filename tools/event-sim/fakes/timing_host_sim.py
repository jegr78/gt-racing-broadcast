#!/usr/bin/env python3
"""Simulated public timing host: the publisher's side of the league's Cloudflare Worker
(src/timing-host/worker.js) on loopback.

    GET  /t/<link id>/publish?v=1   the relay's WebSocket; needs `Authorization: Bearer <key>`
    GET  /_sim/state                counters, open publishers, the last public body
    POST /_sim/drop                 cut the open publisher connections

The public Race Engineer desk's room (`/e/<link id>/publish`, #1714) keeps its items and the
upload it cost, and reports one guest, so the relay publishes at its full pace.

A wrong key gets 401, another protocol version 400, an ended room 410. Every `state` frame is
acked as the Worker does. It serves no viewer page and no viewer socket.

    python3 tools/event-sim/fakes/timing_host_sim.py --port 0 --ready-file host.json

Maintainer tool, not shipped."""
import argparse
import base64
import gzip
import hmac
import json
import os
import re
import socket
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import loopback_http  # noqa: E402
import logsetup  # noqa: E402
import obs_sim  # noqa: E402
import obs_ws  # noqa: E402

FLAG_ENV = "RACECAST_SIMULATION"                   # simulation.FLAG
URL_ENV = "RACECAST_SIM_TIMING_HOST_URL"           # simulation.TIMING_HOST_URL
KEY_ENV = "RACECAST_SIM_TIMING_HOST_KEY"           # simulation.TIMING_HOST_KEY
DEFAULT_KEY = "sim-timing-host-key"
PROTOCOL_V = "1"
ROUTE = re.compile(r"/([te])/([A-Za-z0-9_-]{16,64})/publish")
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_FRAME = 1 << 20                                # Cloudflare's limit for one WebSocket message
READ_POLL_S = 0.5
FRAMES = {"state": {"t", "seq", "age_s", "fallback", "data"}, "brand": {"t", "key", "png"},
          "moved": {"t", "to"}, "end": {"t"}}
DESK_FRAMES = {"live": {"t", "seq", "data"}, "fast": {"t", "dash", "instruments", "trace"},
               "put": {"t", "key", "v", "z", "push"}, "drop": {"t", "keys"}, "end": {"t"}}
ITEM_KEY = re.compile(r"[a-z0-9.]{1,64}")          # these four: worker.js drops what exceeds them
ITEM_VERSION_MAX = 64
ITEM_MAX_CHARS = 1 << 20
FAST_MAX_CHARS = 16 * 1024
INTERNAL = {"by", "notes", "references", "messages", "recording_session", "rec"}   # never on the public desk


def names_in(value):
    """Every field name inside `value`."""
    if isinstance(value, dict):
        return set(value).union(*(names_in(v) for v in value.values()))
    return set().union(*(names_in(v) for v in value)) if isinstance(value, list) else set()


def frame_problem(msg, frames=FRAMES):
    """Why `msg` is no frame of the publish protocol, or ""."""
    if not isinstance(msg, dict) or msg.get("t") not in frames:
        return "unknown frame"
    kind = msg["t"]
    if set(msg) != frames[kind]:
        return f"{kind} frame with fields {sorted(msg)}"
    if kind == "state" and not (type(msg["seq"]) is int and isinstance(msg["data"], dict)):
        return "state frame without a number and a body"
    if kind == "brand":
        try:
            png = base64.b64decode(msg["png"], validate=True)
        except (TypeError, ValueError):
            png = b""
        if not png.startswith(PNG_MAGIC):
            return f"brand {msg['key']!r} is no PNG"
    if kind == "put":
        return put_problem(msg)
    if kind == "fast" and len(json.dumps(msg, separators=(",", ":"))) > FAST_MAX_CHARS:
        return "fast frame over 16 KiB"
    return ""


def put_problem(msg):
    """Why the Worker drops the item `msg`, or ""."""
    key, version, value = msg["key"], msg["v"], msg["z"]
    if not (isinstance(key, str) and ITEM_KEY.fullmatch(key)):
        return f"put with the key {str(key)[:80]!r}"
    if not (isinstance(version, str) and len(version) <= ITEM_VERSION_MAX):
        return f"put {key} with a bad version"
    if not (isinstance(value, str) and len(value) <= ITEM_MAX_CHARS):
        return f"put {key} over 1 MiB"
    try:
        gzip.decompress(base64.b64decode(value, validate=True))
    except (ValueError, OSError, EOFError):
        return f"put {key} is no gzip in base64"
    return ""


class TimingHostSim(loopback_http.LoopbackServer):
    def __init__(self, port=0, key=DEFAULT_KEY, clock=time.time):
        super().__init__(port)
        self.key, self.clock = key, clock
        self.lock = threading.Lock()
        self._open = {}                 # handler thread -> its socket
        self.ended = set()              # link ids whose room got `end`
        self.connections = self.unauthorized = self.states = 0
        self.problems = []
        self.brands = {}                # key -> PNG bytes
        self.bodies = []                # [{"time", "connection", "data"}] per state frame
        self.desk_items, self.desk_sent = {}, []   # key -> version; (time, bytes, kind) per frame
        self.desk_internal = set()
        self.desk_ended = False

    def env(self):
        """The simulation-mode environment that points the relay's publisher here."""
        return {FLAG_ENV: "1", URL_ENV: self.http_url, KEY_ENV: self.key}

    def snapshot(self):
        with self.lock:
            return {"connections": self.connections, "connected": len(self._open), "states": self.states,
                    "unauthorized": self.unauthorized, "ended": len(self.ended), "problems": list(self.problems),
                    "brands": sorted(self.brands), "last": self.bodies[-1]["data"] if self.bodies else None}

    def desk(self):
        """The public desk's room: `live` and `fast` frames, the `items` it holds, the worst ten
        seconds of upload in kbit/s, internal field names it was sent, and whether it ended."""
        with self.lock:
            sent = list(self.desk_sent)
            worst = max((sum(n for t, n, _k in sent if at <= t < at + 10) for at, _n, _k in sent[::20]), default=0)
            kinds = [k for _t, _n, k in sent]
            return {"live": kinds.count("live"), "fast": kinds.count("fast"), "items": sorted(self.desk_items),
                    "peak_kbps": round(worst * 8 / 10000), "internal": sorted(self.desk_internal),
                    "ended": self.desk_ended}

    def _take_desk(self, msg, nbytes):
        kind = msg["t"]
        with self.lock:
            self.desk_sent.append((self.clock(), nbytes, kind))
            if kind == "put":
                self.desk_items[msg["key"]] = msg["v"]
                self.desk_internal |= names_in(json.loads(gzip.decompress(base64.b64decode(msg["z"])))) & INTERNAL
            elif kind == "drop":
                for key in msg["keys"]:
                    self.desk_items.pop(key, None)
            elif kind == "end":
                self.desk_ended = True
            elif kind == "fast":
                self.desk_internal |= names_in(msg) & INTERNAL
            elif kind == "live":
                self.desk_internal |= names_in(msg["data"]) & INTERNAL
                return {"t": "ack", "seq": msg["seq"], "viewers": 1, "requests_today": 0}
        return None

    def received(self):
        """Every public body so far, oldest first."""
        with self.lock:
            return list(self.bodies)

    def drop(self):
        """Cut the open publisher connections, as a lost network does; returns how many."""
        with self.lock:
            socks = list(self._open.values())
            self._open.clear()              # ends the read loops: on Windows a shutdown wakes no select
        for sock in socks:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # already gone
        return len(socks)

    def route(self, method, path, query, headers, body):
        if method == "GET" and path == "/_sim/state":
            return loopback_http.json_reply(self.snapshot())
        if method == "POST" and path == "/_sim/drop":
            return loopback_http.json_reply({"dropped": self.drop()})
        return loopback_http.json_reply({"error": "not found"}, 404)

    def _handle(self, req, method):
        u = urlsplit(req.path)
        found = ROUTE.fullmatch(u.path) if method == "GET" else None
        if not found or (req.headers.get("Upgrade") or "").lower() != "websocket":
            super()._handle(req, method)
            return
        room = found.group(2) if found.group(1) == "t" else "e:" + found.group(2)
        refused = self._refuse_publisher(room, u, req.headers)
        if refused:
            self._send(req, *loopback_http.json_reply({"error": refused[1]}, refused[0]))
            return
        req.close_connection = True
        self._serve_publisher(req, room)

    def _refuse_publisher(self, link, url, headers):
        if self._stopping.is_set():
            return 503, "stopped"
        refused = self.refusal("GET", headers)
        if refused:
            return refused
        given = (headers.get("Authorization") or "").encode()
        if not hmac.compare_digest(given, f"Bearer {self.key}".encode()):
            with self.lock:
                self.unauthorized += 1
            return 401, "unauthorized"
        if parse_qs(url.query).get("v") != [PROTOCOL_V]:
            return 400, "unsupported protocol version"
        if link in self.ended:
            return 410, "this timing link has ended"
        return None

    def _serve_publisher(self, req, link):
        sock, me = req.connection, threading.current_thread()
        desk = link.startswith("e:")
        with self.lock:
            if not desk:
                self.connections += 1
            number = self.connections
            self._open[me] = sock
        try:
            sock.settimeout(READ_POLL_S)
            sock.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Accept: {obs_ws.accept_key(req.headers.get('Sec-WebSocket-Key', ''))}"
                          "\r\n\r\n").encode())
            if desk:
                with self.lock:
                    have = {"t": "have", "items": dict(self.desk_items)}
                sock.sendall(obs_sim.frame(json.dumps(have).encode()))
            self._read_frames(sock, link, number)
        except OSError:
            pass  # the publisher went away
        finally:
            with self.lock:
                self._open.pop(me, None)

    def _read_frames(self, sock, link, number):
        buf = b""
        me = threading.current_thread()
        while me in self._open and not self._stopping.is_set():
            parsed = obs_ws.decode_frame(buf)
            if parsed is None:
                if len(buf) > MAX_FRAME:
                    self._problem("frame over 1 MiB")
                    return
                try:
                    chunk = sock.recv(65536)
                except socket.timeout:
                    continue
                if not chunk:
                    return
                buf += chunk
                continue
            opcode, payload, buf = parsed
            if opcode == 0x8:
                sock.sendall(obs_sim.frame(payload[:2], 0x8))
                return
            if opcode == 0x9:
                sock.sendall(obs_sim.frame(payload, 0xA))
            elif opcode == 0x1:
                answer = self._take(payload, link, number)
                if answer:
                    sock.sendall(obs_sim.frame(json.dumps(answer).encode()))

    def _problem(self, text):
        with self.lock:
            self.problems.append(text)

    def _take(self, payload, link, number):
        """Record one text frame; returns the ack of a state."""
        try:
            msg = json.loads(payload)
        except ValueError:
            msg = None
        desk = link.startswith("e:")
        problem = frame_problem(msg, DESK_FRAMES if desk else FRAMES)
        if problem:
            self._problem(problem)
            return None
        if desk:
            answer = self._take_desk(msg, len(payload))
            if msg["t"] == "end":
                with self.lock:
                    self.ended.add(link)
            return answer
        with self.lock:
            if msg["t"] == "brand":
                self.brands[msg["key"]] = base64.b64decode(msg["png"])
            elif msg["t"] == "end":
                self.ended.add(link)
            elif msg["t"] == "state":
                self.states += 1
                self.bodies.append({"time": self.clock(), "connection": number, "data": msg["data"]})
                return {"t": "ack", "seq": msg["seq"], "viewers": 0, "requests_today": 0}
        return None


def main(argv=None):
    logsetup.harden_stdio()
    ap = argparse.ArgumentParser(description="Simulated public timing host for the relay's publisher.")
    ap.add_argument("--port", type=int, default=0, help="listen port, 0 picks a free one (default)")
    ap.add_argument("--key", default=DEFAULT_KEY, help="the publish key it accepts")
    ap.add_argument("--ready-file", help="write {port, url, env} here once listening")
    args = ap.parse_args(argv)
    sim = TimingHostSim(port=args.port, key=args.key).start()
    loopback_http.serve_cli(sim, args.ready_file, {"port": sim.port, "url": sim.http_url, "env": sim.env()},
                            f"timing-host-sim: {sim.http_url}")


if __name__ == "__main__":
    main()
