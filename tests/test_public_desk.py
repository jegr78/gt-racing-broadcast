#!/usr/bin/env python3
"""What the public Race Engineer desk sends to the timing host (#1714).
Run: python3 tests/test_public_desk.py"""
import base64
import gzip
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import public_desk as pd  # noqa: E402
import race_engineer_api as api  # noqa: E402
import race_engineer_live as live  # noqa: E402
from test_race_engineer_live import FakeCars, FakeTracks, feed, write_circle_recording  # noqa: E402

SECRET = "INTERNAL-MARKER"


def opened(item):
    return json.loads(gzip.decompress(base64.b64decode(item.z)))


class _Rig:
    """A live store fed with a driven recording, and the feed on top of it."""

    def __enter__(self):
        self.dir = tempfile.TemporaryDirectory()
        rec = Path(self.dir.name) / "telemetry-recordings"
        rec.mkdir()
        self.store = live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(),
                                runtime_base=self.dir.name, queue_max=4096)
        feed(self.store, write_circle_recording(str(rec)))
        self.service = api.Service(self.store)
        self.store.api = self.service
        self.feed = pd.Feed(self.service)
        return self

    def __exit__(self, *_a):
        self.service.close()
        self.store.close()
        self.dir.cleanup()

    def settle(self, held=None):
        """The items once every lap and comparison is encoded and held by the room."""
        held = {} if held is None else held
        for _ in range(400):
            items = self.feed.items(held)
            new = {k: i.v for k, i in items.items()}
            if new == held:
                return items
            held.clear()
            held.update(new)
        raise AssertionError("the items never settle")


def _keys(value, out=None):
    out = set() if out is None else out
    if isinstance(value, dict):
        for k, v in value.items():
            out.add(k)
            _keys(v, out)
    elif isinstance(value, list):
        for v in value:
            _keys(v, out)
    return out


def t_the_switch_is_off_until_the_league_sets_it():
    with tempfile.TemporaryDirectory() as d:
        env = os.path.join(d, "profile.env")
        assert pd.league_on(env) is False, "no profile.env"
        for text, want in (("NAME=x\n", False), (f"{pd.KEY}=maybe\n", False), (f"{pd.KEY}=on\n", True)):
            Path(env).write_text(text, encoding="utf-8")
            assert pd.league_on(env) is want, text


def t_internal_fields_never_reach_a_guest():
    with _Rig() as r:
        row = next(x for x in r.store.history()["laps"] if x["comparison_eligible"])
        r.store.set_pin(row["id"], SECRET)
        raw = dict(r.store.detail(row["id"])["lap"], notes=[{"id": "n", "scope": "lap", "text": SECRET}],
                   recording=SECRET, new_field=SECRET)
        assert SECRET not in json.dumps(pd.guest_lap(raw)), "notes, sources and unknown lap fields stay home"
        snap = r.service.snapshot()
        snap.update(warnings=[SECRET], new_field=SECRET)
        for key in pd.NESTED:
            snap[key] = dict(snap.get(key) or {}, new_field=SECRET)
        snap["dash"]["fuel"] = {"level": 1.0, "new_field": SECRET}
        snap["shifts"] = {"reference": {"kind": "x", "new_field": SECRET, "targets": [{"gear": 1, "x": SECRET}]},
                          "upshifts": [{"from_gear": 1, "x": SECRET}]}
        assert SECRET not in json.dumps(pd.public_snapshot(snap)), "the pin's name and unknown fields stay home"
        sent = json.dumps([r.feed.live()] + [opened(i) for i in r.settle().values()])
        assert SECRET not in sent, "the pin is sent without the name behind it"
        assert not {"by", "notes", "rec", "recording_session", "references"} & _keys(json.loads(sent))


def t_guests_get_every_completed_lap_with_its_comparison():
    with _Rig() as r:
        items = r.settle()
        doc = opened(items["history"])
        laps = {x["id"]: x for x in doc["laps"]}
        assert laps and set(doc["index"]) == set(laps), "every completed lap can be opened"
        for lap_id, entry in doc["index"].items():
            assert opened(items[entry["lap"][0]])["trace"], "a lap comes with its trace"
            if laps[lap_id]["comparison_eligible"]:
                pair = opened(items[entry["cmp"][0]])
                best = min((x for x in laps.values() if x["comparison_eligible"]), key=lambda x: x["time_s"])
                assert (pair["a"], pair["kind"]) == (best["id"], "best"), pair["a"]
                assert entry["ref"] == [best["id"], "best"], "the page knows the reference before it loads the lap"


def t_the_pin_becomes_every_guests_reference():
    with _Rig() as r:
        rows = sorted((x for x in r.store.history()["laps"] if x["comparison_eligible"]), key=lambda x: x["time_s"])
        assert len(rows) >= 2, "the recording holds two comparable laps"
        r.store.set_pin(rows[-1]["id"], "Engineer")
        items = r.settle()
        index = opened(items["history"])["index"]
        pair = opened(items[index[rows[0]["id"]]["cmp"][0]])
        assert (pair["a"], pair["kind"]) == (rows[-1]["id"], "pinned"), pair["a"]


def t_the_index_names_only_what_the_room_holds():
    with _Rig() as r:
        items = r.settle()
        assert opened(r.feed.items({})["history"])["index"] == {}, "no link to a lap still on its way"
        assert opened(items["history"])["index"]


class _LongRace:
    """A store after `count` laps: like the real one it keeps the detail of the newest 16 only."""
    KEPT = 16

    def __init__(self, store, count):
        self._store, self.opened_recording = store, 0
        doc = store.history()
        row = next(x for x in doc["laps"] if x["comparison_eligible"])
        full = store.detail(row["id"])["lap"]
        self.count, self.pin, self.details, rows = 0, None, {}, []
        for n in range(1, count + 1):
            facts = {"id": f"race:l{n}", "lap": n, "time_s": 90.0 if n == 3 else 100 + n / 1000}
            rows.append(dict(row, **facts, detail_state="ready"))
            self.details[facts["id"]] = dict(full, **facts)
        self.rows, self.doc = rows, doc

    def drive(self, laps):
        self.count = min(len(self.rows), self.count + laps)

    def history(self, since=None):
        rows = [dict(r, detail_state="ready" if n >= self.count - self.KEPT else "evicted")
                for n, r in enumerate(self.rows[:self.count])]
        return dict(self.doc, laps=rows, revision=self.count)

    def snapshot(self, compact=False):
        return dict(self._store.snapshot(compact=compact), best_id="race:l3", pin=self.pin)

    def kept_detail(self, lap_id):
        n = int(lap_id.rsplit("l", 1)[1]) if lap_id.startswith("race:") else None
        if n is None:
            return self._store.kept_detail(lap_id)
        return dict(self.details[lap_id]) if n > self.count - self.KEPT else None

    def detail(self, lap_id):
        raise AssertionError("the public desk reads a lap from the recording")

    def reference_outline(self, track):
        return None


def _drive_long_race(r, count):
    race = _LongRace(r.store, count)
    r.feed._live = race
    held = {}
    while race.count < count:
        race.drive(8)
        items = r.settle(held)
    return race, held, items


def t_a_race_of_any_length_keeps_every_lap():
    with _Rig() as r:
        race, held, items = _drive_long_race(r, 250)
        doc = opened(items["history"])
        assert [x["lap"] for x in doc["laps"]] == list(range(1, 251)), "the list starts at lap 1"
        assert len(doc["index"]) == 250 and all({"lap", "cmp"} <= set(e) for e in doc["index"].values())
        assert {x["detail_state"] for x in doc["laps"]} == {"ready"}, "a lap the room holds can be opened"
        assert {tuple(e["ref"]) for e in doc["index"].values()} == {("race:l3", "best")}, \
            "lap 3 stays the reference of every later lap"
        race.pin = {"lap_id": "race:l5", "session_id": race.rows[0]["session_id"], "lap": 5}
        doc = opened(r.settle(held)["history"])
        assert {tuple(e["ref"]) for e in doc["index"].values()} == {("race:l5", "pinned")}, \
            "a pin on an early lap reaches every lap, also those the desk no longer holds"


def t_a_lap_the_desk_never_held_is_marked():
    with _Rig() as r:
        race = _LongRace(r.store, 40)
        r.feed._live = race
        race.drive(40)
        doc = opened(r.settle()["history"])
        states = [x["detail_state"] for x in doc["laps"]]
        assert states == ["evicted"] * 24 + ["ready"] * 16, states


def t_the_running_lap_puts_together_again():
    with _Rig() as r:
        saved, pd.CHUNK_ROWS = pd.CHUNK_ROWS, 5
        try:
            items = r.settle()
        finally:
            pd.CHUNK_ROWS = saved
        run = opened(items["run"])
        parts = [items[f"run.t{i}"] for i in range(len(run["t"]["parts"]))]
        assert [i.v for i in parts] == run["t"]["parts"], "the lap names the sections it is made of"
        rows = [p for i in parts for p in opened(i)] + run["t"]["tail"]
        want = r.store.detail(run["lap"]["id"])["lap"]["trace"]
        assert parts and len(rows) == len(want), (len(parts), len(rows), len(want))
        assert [p["d"] for p in rows] == [round(p["d"], 3) for p in want]


def t_a_finished_section_keeps_its_version_while_the_lap_grows():
    points = [{"d": float(i), "t": i / 10} for i in range(25)]
    first = pd.encode(points[:10], True)
    assert pd.encode([dict(p) for p in points[:10]], True).v == first.v, "the room is never sent it again"


def t_the_streaming_pc_serves_no_guest():
    import console_policy as cp
    for route in ("access", "snapshot", "history", "lap", "compare", "trace", "outline"):
        assert cp.min_capability(["race-engineer", route]) == cp.Requirement(cp.RACE_ENGINEER, False), \
            "the desk under /console still asks for the role"
    assert cp.min_capability(["engineer", "public-desk"]) is None, "the link's status never leaves the tailnet"


def t_the_engineers_comparison_queue_stays_empty():
    with _Rig() as r:
        def refuse(*_a):
            raise AssertionError("the public desk took a place in the engineer's queue")
        r.service._queue.put_nowait = refuse
        r.settle()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
