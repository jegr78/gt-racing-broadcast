#!/usr/bin/env python3
"""Synthetic GT7 driver for the sender dashboard (maintainer tool, screenshots and demos).

Sends encrypted type-A packets at 60 Hz to 127.0.0.1:PORT: a 600 m loop with tyre, fuel,
gear and pedal changes, and a lap counter that stays within the race's lap count.

  python3 tools/sender-dashboard-demo.py --port 33740 [--seconds 30]

--serve PORT serves the dashboard page itself on 127.0.0.1:PORT with the same drive and a
made-up sender behind it: /status, /log and /settings answer as the sender's do, with a
documentation address (192.0.2.10) for phones. GET /demo?KEY=VALUE changes what it tells:
state (pending, approved, receiving, quiet, rejected, disconnected, dropped, unknown,
practice, down), ps (searching, receiving, quiet), last_ok (seconds), failing (seconds),
lan (1 or 0), remote (1: Settings answers as on a phone), lanfail (1: the switch fails),
say (adds a Log line). In practice Settings offers Event: a pasted command with --url and
--code joins it, Leave event goes back.

  python3 tools/sender-dashboard-demo.py --serve 33791 [--state receiving] [--lan] [--remote]
"""
import argparse
import http.server
import json
import math
import os
import socket
import struct
import sys
import threading
import time
import urllib.parse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import gt7_crypto  # noqa: E402

TRACK_M = 600.0
RADIUS = TRACK_M / (2 * math.pi)
HZ = 60.0
TOTAL_LAPS = 12


def speed_at(d, lap):
    """Speed along the lap: two straights and two slow corners, a little slower on some laps."""
    v = 42.0 + 20.0 * math.cos(4 * math.pi * d / TRACK_M)
    return v * (1.0 - 0.012 * ((lap * 7) % 3))


def plain(t, d, lap, last_ms, best_ms, fuel, accel):
    v = speed_at(d % TRACK_M, lap)
    gear = max(1, min(6, int(v / 11.0) + 1))
    rpm = 3500 + (v - (gear - 1) * 11.0) / 11.0 * 4400
    suggested = gear + 1 if rpm > 7400 and gear < 6 else 15
    throttle = 255 if accel > 0 else max(0, int(255 * (0.3 + accel / 30)))
    brake = int(min(255, max(0, -accel * 12))) if accel < -3 else 0
    tyres = (84 + 8 * math.sin(t / 6.0), 92 + 4 * math.sin(t / 5.0), 66 + 3 * math.sin(t / 7.0),
             90 + 9 * math.sin(t / 4.0))
    ang = 2 * math.pi * (d % TRACK_M) / TRACK_M
    b = bytearray(0x128)
    struct.pack_into("<I", b, 0, gt7_crypto.MAGIC)
    struct.pack_into("<fff", b, 0x04, RADIUS * math.cos(ang), 0.0, RADIUS * math.sin(ang))
    struct.pack_into("<f", b, 0x3C, rpm)
    struct.pack_into("<ff", b, 0x44, fuel, 100.0)
    struct.pack_into("<f", b, 0x4C, v)
    struct.pack_into("<4f", b, 0x60, *tyres)
    struct.pack_into("<hh", b, 0x74, lap, TOTAL_LAPS)
    struct.pack_into("<ii", b, 0x78, best_ms, last_ms)
    struct.pack_into("<hh", b, 0x84, 3, 16)
    struct.pack_into("<HH", b, 0x88, 7000, 7800)
    struct.pack_into("<H", b, 0x8E, 1)
    b[0x90], b[0x91], b[0x92] = (gear & 0x0F) | (suggested << 4), throttle, brake
    return bytes(b)


def _args():
    parser = argparse.ArgumentParser(description="Feed synthetic GT7 packets to a sender on this machine.")
    parser.add_argument("--port", type=int, default=33740, help="UDP port the sender listens on (default 33740)")
    parser.add_argument("--seconds", type=float, default=0.0, help="stop after this long (default: run until stopped)")
    parser.add_argument("--serve", type=int, metavar="PORT",
                        help="serve the dashboard page on 127.0.0.1:PORT with a made-up sender behind it")
    parser.add_argument("--state", default="receiving", choices=sorted(STATES),
                        help="what the status bar starts with (--serve)")
    parser.add_argument("--lan", action="store_true", help="start open for phones and tablets (--serve)")
    parser.add_argument("--remote", action="store_true", help="answer Settings as on a phone (--serve)")
    return parser.parse_args()


STATES = {"pending", "approved", "receiving", "quiet", "rejected", "disconnected", "dropped", "unknown",
          "practice", "down"}
DEMO_RUN_TOKEN = "demo-run-token"
DEMO_LAN_URL = "http://192.0.2.10:33780/?t=demo-view-token-4f2a9c"
DEMO_EVENT_HOST = "league-host.example.ts.net"
DEMO_LOG = (
    "dashboard: http://127.0.0.1:33780/",
    "started: press Ctrl+C to stop",
    "discovering the console: heartbeat to 192.0.2.255:33739",
    "PlayStation found, telemetry arrives",
    "console found at 192.0.2.20",
    "Waiting for Race Control to approve you",
    "registration pending: Race Control has not approved this code yet. Trying again every 5 s",
    "Approved by Race Control",
    "approved: sending telemetry",
    "Sending your telemetry to the broadcast",
)


class Demo:
    """A made-up sender: the drive's dashboard numbers plus status, log and settings."""

    def __init__(self, args):
        import gt7_dash_engine
        self.engine, self.parse = gt7_dash_engine.DashEngine(), gt7_dash_engine.parse
        self.lock = threading.Lock()
        self.snap = None
        self.started = time.time()
        self.conf = {"state": args.state, "ps": "receiving", "last_ok": 0.4, "failing": None,
                     "lan": args.lan, "remote": args.remote, "lanfail": False}
        self.settings = {"speed_unit": "kmh", "temp_unit": "c", "lan": args.lan, "forward": []}
        self.joined = False       # a practice start joined an event from Settings
        self.next = None          # a sign-up for another segment: {segment, state}
        self.log = [{"t": self.started - 60 + i * 5, "text": text} for i, text in enumerate(DEMO_LOG)]

    def drive(self):
        for _tick, packet in _drive():
            pkt = self.parse(packet)
            if pkt is not None:
                self.engine.update(pkt, time.monotonic())
                with self.lock:
                    self.snap = self.engine.snapshot()

    def say(self, text):
        with self.lock:
            self.log.append({"t": time.time(), "text": text})
            del self.log[:-200]

    def status(self):
        c = self.conf
        practice = c["state"] == "practice"
        rc = "unknown" if practice else c["state"]
        forward = [{"target": t, "ok": True} for t in self.settings["forward"]]
        return {"mode": "practice" if practice else "event",
                "race_control": {"state": rc, "entry": "Team Demo #7", "since_s": 12},
                "playstation": {"state": c["ps"], "rate_hz": 59.8 if c["ps"] == "receiving" else 0.0,
                                "address_known": True},
                "upload": {"last_ok_s": None if practice else c["last_ok"],
                           "failing_s": None if practice else c["failing"], "queued": 0},
                "forward": forward, "lan": {"on": c["lan"], "url": DEMO_LAN_URL if c["lan"] else None},
                "speed_unit": self.settings["speed_unit"], "temp_unit": self.settings["temp_unit"],
                "version": "1"}

    def event(self):
        """What the sender's Settings show about an event: only a practice start can join one."""
        if self.conf["state"] != "practice" and not self.joined:
            return None
        return {"joined": self.joined, "host": DEMO_EVENT_HOST, "ended": None}

    def signup(self):
        """The sign-up box of a run that sends with a code: registered for Q1 A, the Super Pole on offer."""
        if self.conf["state"] == "practice":
            return None
        return {"segment": "Q1 A", "segments": ["Q1 A", "SP"], "next": self.next}

    def view(self):
        return dict(self.settings, token=DEMO_RUN_TOKEN, event=self.event(), signup=self.signup())

    def apply(self, doc):
        if not isinstance(doc, dict):
            return 400, "send the settings as a JSON object"
        if "join" in doc:
            if "--url" not in str(doc["join"]) or "--code" not in str(doc["join"]):
                return 400, "paste the whole command from the invite page, with --url and --code"
            self.joined, self.conf["state"] = True, "pending"
            self.say("joined the event at " + DEMO_EVENT_HOST)
            return 200, self.view()
        if "segment" in doc:
            if self.signup() is None or doc["segment"] not in ("SP",):
                return 400, "pick a stint or segment from the list"
            self.next = {"segment": doc["segment"], "state": "pending"}
            self.say("Signed up for %s: waiting for Race Control" % doc["segment"])
            return 200, self.view()
        if doc.get("leave"):
            self.joined, self.conf["state"], self.next = False, "practice", None
            self.say("left the event: practice")
            return 200, self.view()
        speed = doc.get("speed_unit", self.settings["speed_unit"])
        temp = doc.get("temp_unit", self.settings["temp_unit"])
        forward = doc.get("forward", self.settings["forward"])
        if speed not in ("kmh", "mph"):
            return 400, "the speed unit is kmh or mph"
        if temp not in ("c", "f"):
            return 400, "the temperature unit is c or f"
        for value in forward:
            host, _, port = str(value).rpartition(":")
            if not host or not port.isdigit() or not 0 < int(port) < 65536:
                return 400, "%s is not an app address: use HOST:PORT, for example 127.0.0.1:20777" % value
        if list(forward) != self.settings["forward"]:
            self.say("forward: " + (", ".join(forward) or "none"))
        self.settings.update(speed_unit=speed, temp_unit=temp, forward=list(forward))
        if "lan" in doc and doc["lan"] != self.conf["lan"]:
            want = bool(doc["lan"])
            self.settings["lan"] = want

            def switch():
                time.sleep(1.0)
                if not self.conf["lanfail"]:
                    self.conf["lan"] = want
                    self.say("dashboard on the network: " + (DEMO_LAN_URL if want else "off"))
                else:
                    self.settings["lan"] = self.conf["lan"]
                    self.say("The dashboard cannot open for phones and tablets: another app uses port 33780")
            threading.Thread(target=switch, daemon=True).start()
        return 200, self.view()

    def page(self):
        def read(rel):
            with open(os.path.join(ROOT, *rel.split("/")), encoding="utf-8") as fh:
                return fh.read()
        widgets = "<script>" + read("src/ui/telemetry-widgets.js").replace("</script", "<\\/script") + "</script>"
        return read("src/relay/sender-dashboard.html").replace("<!--WIDGETS-->", widgets)


def _finite(value):
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {k: _finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_finite(v) for v in value]
    return value


def _handler(demo):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _send(self, code, ctype, body):
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, value):
            self._send(200, "application/json", json.dumps(value))

        def do_GET(self):
            path, _, query = self.path.partition("?")
            if path == "/":
                self._send(200, "text/html; charset=utf-8", demo.page())
            elif path == "/data":
                with demo.lock:
                    snap = demo.snap
                self._json({"ok": False} if snap is None else dict(_finite(snap), ok=True))
            elif path == "/status":
                if demo.conf["state"] == "down":
                    self._send(503, "text/plain", "down")
                else:
                    self._json(demo.status())
            elif path == "/log":
                with demo.lock:
                    self._json({"lines": list(demo.log)})
            elif path == "/settings":
                if demo.conf["remote"]:
                    self._send(403, "text/plain", "settings change only on the device that runs the sender")
                else:
                    self._json(demo.view())
            elif path == "/demo":
                for key, value in urllib.parse.parse_qsl(query, keep_blank_values=True):
                    if key == "say":
                        demo.say(value)
                    elif key in ("state", "ps"):
                        demo.conf[key] = value
                    elif key == "signup":
                        demo.next = {"segment": "SP", "state": value} if value else None
                    elif key in ("last_ok", "failing"):
                        demo.conf[key] = float(value) if value else None
                    elif key in ("lan", "remote", "lanfail"):
                        demo.conf[key] = value == "1"
                        if key == "lan":
                            demo.settings["lan"] = demo.conf["lan"]
                self._json(demo.conf)
            else:
                self._send(404, "text/plain", "not found")

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if 0 < length <= 4096 else b""
            if self.path != "/settings" or demo.conf["remote"] or \
                    self.headers.get("X-Sender-Token") != DEMO_RUN_TOKEN:
                self._send(403, "text/plain", "forbidden")
                return
            try:
                doc = json.loads(body.decode("utf-8"))
            except ValueError:
                doc = None
            code, answer = demo.apply(doc)
            if code == 200:
                self._json(answer)
            else:
                self._send(code, "text/plain; charset=utf-8", answer)
    return Handler


def serve(args):
    demo = Demo(args)
    threading.Thread(target=demo.drive, daemon=True).start()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.serve), _handler(demo))
    print("dashboard demo: http://127.0.0.1:%d/" % server.server_address[1], flush=True)
    try:
        if args.seconds:
            threading.Timer(args.seconds, server.shutdown).start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass  # Ctrl+C ends the demo
    finally:
        server.server_close()


def _drive(deadline=0.0):
    """(tick, plain packet) at 60 Hz along the loop, paced in real time."""
    d, lap, lap_t, last_ms, best_ms, fuel = 0.0, 1, 0.0, -1, -1, 45.0
    t0 = time.monotonic()
    tick = 0
    v_prev = speed_at(0.0, lap)
    pending = None
    while not deadline or time.monotonic() - t0 < deadline:
        t = tick / HZ
        v = speed_at(d % TRACK_M, lap)
        accel = (v - v_prev) * HZ
        v_prev = v
        d += v / HZ
        lap_t += 1.0 / HZ
        fuel -= 1.8 * v / HZ / TRACK_M
        if fuel < 3.0:
            fuel = 45.0
        if d >= lap * TRACK_M and lap >= TOTAL_LAPS:
            d -= lap * TRACK_M
            lap, lap_t, last_ms, best_ms, pending, fuel = 1, 0.0, -1, -1, None, 45.0
        elif d >= lap * TRACK_M:
            lap += 1
            pending = int(round(lap_t * 1000))
            lap_t = 0.0
        elif pending is not None:
            last_ms, pending = pending, None
            best_ms = last_ms if best_ms < 0 else min(best_ms, last_ms)
        yield tick, plain(t, d, lap, last_ms, best_ms, fuel, accel)
        tick += 1
        delay = t0 + tick / HZ - time.monotonic()
        if delay > 0:
            time.sleep(delay)


def main():
    args = _args()
    if args.serve is not None:
        serve(args)
        return
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for tick, packet in _drive(args.seconds):
        sock.sendto(gt7_crypto.encrypt(packet, "A", tick), ("127.0.0.1", args.port))


if __name__ == "__main__":
    main()
