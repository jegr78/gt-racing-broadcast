#!/usr/bin/env python3
"""The publisher of the public Race Engineer desk (#1714).
Run: python3 tests/test_public_desk_publish.py"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import public_desk as pd  # noqa: E402
import public_desk_publish as pp  # noqa: E402
import timing_host as th  # noqa: E402
from test_timing_publish import LINK_A, LINK_B, SETTINGS, _Clock, _Log  # noqa: E402


class _Room:
    """The host's room as the publisher sees it: `have` first, then an ack per live frame."""

    def __init__(self, rig, url):
        self.rig, self.url, self.closed = rig, url, False
        self.frames, self.queue = [], [json.dumps({"t": "have", "items": dict(rig.held)})]

    def send_text(self, text):
        if self.closed:
            raise ConnectionError("closed")
        doc = json.loads(text)
        self.frames.append((self.rig.clock.t, len(text), doc))
        if doc["t"] == "live":
            self.queue.append(json.dumps({"t": "ack", "seq": doc["seq"], "viewers": self.rig.viewers,
                                          "requests_today": 1}))

    def recv_text(self, timeout):
        return self.queue.pop(0) if self.queue else None

    def close(self):
        self.closed = True


class _Feed:
    def __init__(self):
        self.data = {"history": {"n": 1}}
        self.pad = ""
        self.since = []

    def live(self, since):
        self.since.append(since)
        return {"snap": {"pad": self.pad}, "trace": {"samples": [{"t": (since or 0) + 1}]}}

    def fast(self, since):
        self.since.append(since)
        return {"dash": {"gear": 4}, "trace": {"samples": [{"t": (since or 0) + 1}]}}

    def running(self):
        return {k: i for k, i in self.items({}).items() if k.startswith("run")}

    def items(self, held):
        return {k: pd.Item(json.dumps(v)[:40], v if isinstance(v, str) else "z", True) for k, v in self.data.items()}


class _Rig:
    def __init__(self, viewers=1, held=(), fail=None):
        self.clock, self.log, self.feed = _Clock(), _Log(), _Feed()
        self.viewers, self.held, self.link, self.settings = viewers, dict(held), LINK_A, SETTINGS
        self.fail, self.rooms = fail, []
        self.pub = pp.DeskPublisher(lambda: self.settings, lambda: self.link, lambda: self.feed,
                                    connect=self._connect, clock=self.clock,
                                    wall=lambda: 86400 * 3 + self.clock.t, log=self.log)

    def _connect(self, url, headers, timeout):
        if self.fail:
            raise OSError(self.fail)
        room = _Room(self, url)
        self.rooms.append(room)
        return room

    def run(self, seconds):
        end = self.clock.t + seconds
        while self.clock.t < end:
            self.clock.t += self.pub.step()

    def sent(self, kind, room=-1):
        return [d for _t, _n, d in self.rooms[room].frames if d["t"] == kind]


def t_the_desk_has_a_room_of_its_own_on_the_leagues_host():
    r = _Rig()
    r.run(1)
    assert r.rooms[0].url == f"wss://h.example.workers.dev/e/{LINK_A}/publish?v=1"
    assert th.desk_viewer_url(SETTINGS.url, LINK_A) == f"https://h.example.workers.dev/e/{LINK_A}"


def t_each_item_goes_out_once():
    r = _Rig()
    r.run(30)
    assert len(r.sent("put")) == 1, "an unchanged item is never repeated"
    r.feed.data["history"] = {"n": 2}
    r.run(6)
    assert len(r.sent("put")) == 2


def t_a_reconnect_sends_only_what_the_room_lacks():
    r = _Rig(held={"history": json.dumps({"n": 1}), "old": "1"})
    r.feed.data["run"] = {"n": 1}
    r.run(6)
    assert [p["key"] for p in r.sent("put")] == ["run"], "the room kept the rest"
    assert r.sent("drop")[0]["keys"] == ["old"]


def t_live_values_flow_five_times_a_second_only_while_someone_watches():
    r = _Rig(viewers=3)
    r.run(10)
    assert 9 <= len(r.sent("live")) <= 12, len(r.sent("live"))
    assert 47 <= len(r.sent("live")) + len(r.sent("fast")) <= 53, len(r.sent("fast"))
    assert r.feed.since[1] == 1, "each frame carries only the input samples since the last"
    r = _Rig(viewers=0)
    r.run(30)
    assert len(r.sent("live")) <= 8 and not r.sent("fast"), "without guests only a sign of life"


def t_the_upload_never_passes_the_budget():
    r = _Rig()
    r.feed.pad = "p" * 6000
    r.feed.data = {f"k{i}": chr(97 + i % 26) * 30000 for i in range(60)}
    start = r.clock.t
    r.run(120)
    frames = r.rooms[0].frames
    for at in range(int(start), int(start) + 110, 5):
        used = sum(n + pp.FRAME_BYTES for t, n, _d in frames if at <= t < at + 10)
        assert used <= 10 * pp.BUDGET_BYTES_S + pp.BURST_BYTES + 40000, (at, used)
    total = sum(n for _t, n, _d in frames)
    assert total <= 120 * pp.BUDGET_BYTES_S + pp.BURST_BYTES, total
    assert len(r.sent("live")) + len(r.sent("fast")) > 500, "the live values keep their pace beside a large backlog"
    assert len(r.sent("put")) == 60


def t_an_oversized_item_never_blocks_the_rest():
    r = _Rig()
    r.feed.data = {"big": "x" * (pp.MAX_ITEM_BYTES + 1), "run": {"n": 1}}
    r.run(6)
    assert [p["key"] for p in r.sent("put")] == ["run"]


def t_a_long_lap_goes_out_while_guests_watch():
    r = _Rig(viewers=5)
    r.run(5)
    r.feed.data["lap.long"] = "x" * 400000
    r.run(20)
    assert [p["key"] for p in r.sent("put")][-1] == "lap.long", "a lap larger than the burst never waits forever"
    r.run(10)
    at = [t for t, _n, d in r.rooms[0].frames if d["t"] in ("live", "fast")][5:]
    assert max(b - a for a, b in zip(at, at[1:], strict=False)) <= 0.3, "the live values keep flowing meanwhile"


def t_a_new_link_never_stalls_the_running_lap():
    r = _Rig(viewers=5)
    r.feed.data = {"run": "r0", **{f"lap.{i}": "x" * 50000 for i in range(200)}}
    calls, items = [0], r.feed.items

    def moving(held):
        calls[0] += 1
        r.feed.data["run"] = f"r{calls[0]}"
        return items(held)
    r.feed.items = moving
    r.run(400)
    at = [t for t, _n, d in r.rooms[0].frames if d.get("key") == "run"]
    assert max(b - a for a, b in zip(at, at[1:], strict=False)) <= 6, "the running lap goes before 200 old ones"
    assert len({d["key"] for d in r.sent("put")}) == 201, "the old laps still arrive"


def t_the_old_room_ends_with_its_link():
    r = _Rig()
    r.run(2)
    r.link = LINK_B
    r.run(2)
    assert r.sent("end", 0) and f"/e/{LINK_B}/" in r.rooms[-1].url
    r.link = None
    r.run(4)
    assert r.sent("end", -1), "Stop event or the switch ends the room"


def t_an_old_host_asks_for_a_deploy():
    r = _Rig(fail="handshake refused: HTTP/1.1 404 Not Found")
    r.run(1)
    assert "timing-host deploy" in r.pub.status()["last_error"], r.pub.status()


def t_a_failing_build_keeps_the_relay_and_the_connection():
    r = _Rig()

    def broken(*_a):
        raise ValueError("no lap")
    r.feed.items = broken
    r.run(10)
    assert r.pub.status()["connected"] and len(r.log.warnings) == 1, r.log.warnings


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
