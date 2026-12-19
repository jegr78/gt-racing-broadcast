#!/usr/bin/env python3
"""Stdlib unit checks for the race recording store. Run: python3 tests/test_race_recording.py"""
import json
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))

import race_recording as rr  # noqa: E402


def _row(entry, pos, **kw):
    r = {"pos": pos, "entry": entry, "driver": "D" + entry, "laps": 3,
         "gap_time_s": 1.5, "interval_time_s": 0.5, "lapped": False,
         "status": "running", "finished": False, "compound": "RH",
         "pit_stops": 1, "correction_m": 0.0, "rejoin": None,
         "gt7_position": pos, "position_mismatch": False}
    r.update(kw)
    return r


def _doc(*entries):
    return {"state": "racing", "red_flag": False,
            "rows": [_row(e, i + 1) for i, e in enumerate(entries)]}


def t_samples_round_trip_and_nearest_lookup():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 100.0)
        try:
            assert s.sample_at(100) is None and s.span() is None
            for t in (100, 101, 102):
                s.add_sample(t, _doc("1"))
            assert s.sample_at(101.4)["t"] == 101
            assert s.sample_at(50)["t"] == 100
            assert s.sample_at(500)["t"] == 102
            assert s.sample_at(101)["state"] == "racing"
            assert s.span() == (100, 102), s.span()
        finally:
            s.close()


def t_reopen_after_restart_appends_to_the_same_file():
    with tempfile.TemporaryDirectory() as d:
        a = rr.open_current(d, 1000.0)
        a.add_sample(1, _doc("1"))
        path = a.path
        a.close()
        b = rr.open_current(d, 2000.0)
        try:
            b.add_sample(2, _doc("1"))
            assert b.path == path
            assert b.span() == (1, 2)
        finally:
            b.close()


def t_rotate_starts_a_new_file():
    with tempfile.TemporaryDirectory() as d:
        rr.rotate(d)
        a = rr.open_current(d, 1000.0)
        old = a.path
        a.close()
        rr.rotate(d)
        b = rr.open_current(d, 2000.0)
        try:
            assert b.path != old
            assert os.path.exists(old)
        finally:
            b.close()


def t_events_update_and_list_newest_first():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            i1 = s.add_event({"kind": "disconnect", "entry": "1"})
            i2 = s.add_event({"kind": "disconnect", "entry": "2"})
            assert i2 > i1
            s.update_event(i1, resolved=True)
            evs = s.events()
            assert [e["id"] for e in evs] == [i2, i1], evs
            assert evs[1]["resolved"] is True and evs[1]["entry"] == "1"
            s.set_meta("a", "x")
            s.set_meta("a", "y")
            assert s.meta("a") == "y" and s.meta("b") is None
        finally:
            s.close()


def t_csv_has_header_and_one_row_per_car():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            s.add_sample(1700000000, _doc("1", "2"))
            s.add_sample(1700000001, _doc("1", "2"))
            rows = list(s.csv_rows())
        finally:
            s.close()
        head = rows[0]
        assert head[:5] == ["time_utc", "state", "red_flag", "safety_car", "pos"], head
        for col in ("finished", "position_mismatch"):
            assert col in head, f"{col} is a CSV column: {head}"
        assert len(rows) == 5, rows
        assert rows[1][0].startswith("2023-11-14T22:13:20"), rows[1][0]
        entry = head.index("entry")
        assert rows[1][entry] == "1" and rows[2][entry] == "2"
        assert rows[1][1] == "racing" and rows[1][2] == "", rows[1]


def t_csv_red_flag_column_is_short():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            for t, red in ((1, {"at": 5.0, "mode": "keep"}), (2, {"at": 5.0}), (3, None), (4, False)):
                doc = _doc("1")
                doc["red_flag"] = red
                s.add_sample(t, doc)
            got = [r[2] for r in list(s.csv_rows())[1:]]
        finally:
            s.close()
        assert got == ["keep", "on", "", ""], got


def t_csv_with_a_carless_sample_is_the_header_only():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            s.add_sample(1, {"state": "waiting", "red_flag": None, "rows": []})
            s.add_sample(2, {"state": "waiting", "red_flag": None})
            rows = list(s.csv_rows())
        finally:
            s.close()
        assert rows == [rr.CSV_HEADER], rows


class _Blocking:
    def __init__(self):
        self.gate = threading.Event()
        self.started = threading.Event()

    def add_sample(self, t, doc):
        self.started.set()
        self.gate.wait(5)


def t_full_writer_queue_drops_and_counts():
    store = _Blocking()
    w = rr.Writer(store, maxsize=2)
    try:
        job = lambda s: s.add_sample(0, {})  # noqa: E731
        assert w.put(job)
        assert store.started.wait(5)
        assert w.put(job) and w.put(job)
        assert w.put(job) is False
        assert w.dropped == 1, w.dropped
    finally:
        store.gate.set()
        w.stop()


def t_writer_runs_jobs_with_the_store():
    seen = []
    w = rr.Writer("store", maxsize=4)
    try:
        w.put(seen.append)
        assert w.flush(5)
        assert seen == ["store"]
    finally:
        w.stop()


def t_csv_neutralises_formula_cells():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            doc = _doc("1")
            doc["rows"][0].update(driver="=HYPERLINK(\"x\")", entry="+1", status="@a",
                                  gap_time_s=-1.5, compound="-x", rejoin="\tx")
            s.add_sample(1700000000, doc)
            row = list(s.csv_rows())[1]
        finally:
            s.close()
        col = {name: row[i] for i, name in enumerate(rr.CSV_HEADER)}
        assert col["entry"] == "'+1" and col["driver"] == "'=HYPERLINK(\"x\")", row
        assert col["status"] == "'@a", row
        assert col["compound"] == "'-x" and col["rejoin"] == "'\tx", row
        assert col["gap_time_s"] == -1.5, "numbers stay numbers: %r" % (col["gap_time_s"],)


def _srow(entry, quiet_s=0.5, distance_m=100.0, in_box=False, **kw):
    r = {"entry": entry, "driver": "D" + entry, "conn": "ok", "distance_m": distance_m,
         "laps": 2, "gap_time_s": 0.0, "interval_time_s": None, "lapped": False,
         "status": "running", "finished": False, "pit_stops": 0, "correction_m": 0.0,
         "rejoin": None, "gt7_position": 1, "position_mismatch": False,
         "quiet_s": quiet_s, "in_box": in_box}
    r.update(kw)
    return r


def _st(state="racing", rows=None, red_flag=None):
    return {"state": state, "red_flag": red_flag,
            "entries": rows if rows is not None else [_srow("7")]}


class _Rec:
    def __init__(self, d):
        self.store = rr.open_current(d, 1.0)
        self.writer = rr.Writer(self.store)
        self.rec = rr.Recorder(self.store, self.writer, lambda: 1.0)

    def flush(self):
        assert self.writer.flush(5)

    def reopen(self):
        self.flush()
        return rr.Recorder(self.store, self.writer, lambda: 2.0)

    def close(self):
        self.writer.stop()
        self.store.close()


def t_auto_starts_on_the_first_counting_state_and_stops_at_finish():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("waiting"), {}, 100.0)
            assert h.rec.status()["running"] is False
            h.rec.observe(_st("racing"), {"7": "RM"}, 101.0)
            st = h.rec.status()
            assert st["running"] is True and st["started_by"] == "auto", st
            assert st["started_at"] == 101.0, st
            h.rec.observe(_st("finishing"), {}, 102.0)
            h.rec.observe(_st("finished", [_srow("7", finished=True)]), {}, 102.4)
            h.rec.observe(_st("finished"), {}, 103.5)
            h.flush()
            assert h.rec.status()["running"] is False
            assert h.store.span() == (101.0, 102.4), "the final classification is the last sample: %r" % (
                h.store.span(),)
            last = h.store.sample_at(102.4)
            assert last["state"] == "finished" and last["rows"][0]["finished"] is True, last
            doc = h.store.sample_at(101.0)
            assert doc["rows"][0]["pos"] == 1 and doc["rows"][0]["compound"] == "RM", doc
            assert h.store.meta("running") == "0"
        finally:
            h.close()


def t_manual_stop_is_not_undone_by_auto_start():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("racing"), {}, 100.0)
            h.rec.stop("rc")
            h.rec.observe(_st("racing"), {}, 101.0)
            assert h.rec.status()["running"] is False, "auto start runs once per event"
        finally:
            h.close()


def t_manual_start_before_the_green_flag_records_the_grid():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            grid = [_srow("7", quiet_s=None, distance_m=None)]
            res = h.rec.start("alice")
            assert res["running"] is True and res["started_by"] == "alice", res
            assert res["started_at"] == 1.0, "manual start uses the wall clock: %r" % res
            h.rec.observe(_st("waiting", grid), {}, 50.0)
            h.rec.observe(_st("racing"), {}, 51.0)
            h.flush()
            assert h.rec.status()["started_by"] == "alice"
            assert h.store.sample_at(50.0)["state"] == "waiting"
            assert h.store.meta("started_by") == "alice"
        finally:
            h.close()


def t_samples_once_per_second_not_per_tick():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            for i in range(4):
                h.rec.observe(_st(), {}, 100.0 + 0.5 * i)
            h.flush()
            n = sum(1 for _ in h.store.csv_rows()) - 1
            assert n == 2, "one car, two samples expected, got %d rows" % n
        finally:
            h.close()


def t_a_sample_keeps_each_cars_distance():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", distance_m=1234.5, correction_m=10.0)]), {}, 100.0)
            h.flush()
            row = h.store.sample_at(100.0)["rows"][0]
            assert (row.get("distance_m"), row.get("correction_m")) == (1234.5, 10.0), row
            assert next(iter(h.store.csv_rows())) == rr.CSV_HEADER, "the CSV columns stay as they are"
        finally:
            h.close()


def _events(h):
    return h.rec.status()["events"]


def t_quiet_car_becomes_a_suspicion_dated_by_its_last_packet():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.2)]), {}, 1000.0)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=7.2)]), {}, 1001.0)
            evs = _events(h)
            assert len(evs) == 1, evs
            ev = evs[0]
            assert ev["state"] == "suspected" and ev["entry"] == "7", ev
            assert abs(ev["last_packet"] - 993.8) < 1e-6, ev
            assert ev["opened"] == 1000.0 and ev["driver"] == "D7", ev
            h.flush()
            assert h.store.events()[0]["state"] == "suspected"
        finally:
            h.close()


def t_after_the_leaders_flag_a_quiet_car_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            for state in ("finishing", "finished"):
                st = _st(rows=[_srow("7", quiet_s=60.0)])
                st["state"] = state
                h.rec.observe(st, {}, 1000.0)
            assert _events(h) == [], "GT7's finish countdown ends the session: no disconnect"
        finally:
            h.close()


def t_a_red_flag_is_one_event_and_takes_over_the_crashs_suspicions():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0), _srow("8", quiet_s=6.0), _srow("9", quiet_s=0.5)]), {}, 1000.0)
            h.rec.observe(_st(rows=[_srow("6", quiet_s=6.0)]), {}, 1100.0)        # 6 goes quiet later
            assert sorted(e["entry"] for e in _events(h)) == ["6", "7", "8"]
            red = {"mode": "keep", "silent_wall": 1094.0, "silent_at": 94.0, "crash": 1}
            h.rec.observe(_st(rows=[], red_flag=red), {}, 1120.0)
            evs = {e.get("entry"): e for e in _events(h)}
            flag = evs[None]
            assert (flag["kind"], flag["state"], flag["last_packet"]) == ("red_flag", "red_flag", 1094.0), flag
            assert (flag.get("crash"), flag.get("repeats")) == (1, 0), flag
            assert "released_at" in flag and flag["released_at"] is None, f"an open red flag says it is open: {flag}"
            assert evs["6"]["red_flag_event"] == flag["id"] and evs["6"]["state"] == "suspected", \
                f"a suspicion of the crash points to the red flag and stays decidable: {evs['6']}"
            h.rec.observe(_st(rows=[], red_flag=dict(red, silent_wall=1097.0)), {}, 1125.0)   # the wall clock stepped
            assert len([e for e in _events(h) if e.get("kind") == "red_flag"]) == 1, \
                "a second RED FLAG press in the same stoppage is the same event"
            try:
                h.rec.decide("rc:A", flag["id"], "confirm")
            except ValueError:
                pass  # refused, as it should be
            else:
                raise AssertionError("a red flag takes no decision")
            assert h.rec.decide("rc:A", evs["6"]["id"], "confirm")["state"] == "confirmed"
            h.rec.observe(_st(rows=[]), {}, 1200.0)
            assert [e for e in _events(h) if e.get("kind") == "red_flag"][0]["released_at"] == 1200.0
            h.rec.observe(_st(rows=[], red_flag=dict(red, crash=2, silent_at=300.0, silent_wall=1300.0)), {}, 1300.0)
            assert len([e for e in _events(h) if e.get("kind") == "red_flag"]) == 2, "a new red flag is a new event"
        finally:
            h.close()


def t_short_silence_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=4.9)]), {}, 1000.0)
            assert _events(h) == []
        finally:
            h.close()


def t_unstarted_car_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=60.0, distance_m=None)]), {}, 1000.0)
            assert _events(h) == []
        finally:
            h.close()


def t_return_before_decision_is_a_dropout_and_stays_confirmable():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1003.0)
            ev = _events(h)[0]
            assert ev["state"] == "dropout", ev
            assert ev["returned"] == 1003.0 and abs(ev["dropout_s"] - 9.0) < 1e-6, ev
            out = h.rec.decide("rc", ev["id"], "confirm")
            assert out["state"] == "confirmed" and out["decided_by"] == "rc", out
            assert out["dropout_s"] is not None
            h.flush()
            assert h.store.events()[0]["state"] == "confirmed"
            h.rec.observe(_st(rows=[_srow("7", quiet_s=5.5)]), {}, 1020.0)
            assert len(_events(h)) == 2, "a new silence after the return is a new event"
        finally:
            h.close()


def t_decided_silence_is_not_raised_again_while_quiet():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.decide("rc", _events(h)[0]["id"], "dismiss")
            h.rec.observe(_st(rows=[_srow("7", quiet_s=7.0)]), {}, 1001.0)
            evs = _events(h)
            assert len(evs) == 1 and evs[0]["state"] == "dismissed", evs
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.1)]), {}, 1002.0)
            assert _events(h)[0]["state"] == "dismissed"
            assert _events(h)[0]["returned"] == 1002.0
        finally:
            h.close()


def t_only_the_old_car_standing_for_its_teams_change_goes_quiet_unflagged():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            rows = [_srow("old", quiet_s=9.0, in_box=True, change_stand=True),
                    _srow("pit", quiet_s=9.0, in_box=True, change_stand=False),
                    _srow("track", quiet_s=9.0)]
            h.rec.observe(_st(rows=rows), {}, 1000.0)
            assert sorted(e["entry"] for e in _events(h)) == ["pit", "track"], \
                f"a regular stop or a solo box and a car on track are suspect, the changing old car not: {_events(h)}"
            rows[0]["change_stand"] = False                  # the next car took over
            h.rec.observe(_st(rows=rows), {}, 1001.0)
            assert sorted(e["entry"] for e in _events(h)) == ["old", "pit", "track"], _events(h)
        finally:
            h.close()


def t_finished_car_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            rows = [_srow("1", quiet_s=9.0, finished=True), _srow("2", quiet_s=9.0, status="no_data")]
            h.rec.observe(_st("finishing", rows), {}, 1000.0)
            assert [e["entry"] for e in _events(h)] == ["2"], \
                f"a car already quiet before the flag reads no_data and is still a suspicion: {_events(h)}"
        finally:
            h.close()


def t_retired_and_senderless_cars_raise_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            rows = [_srow("1", quiet_s=9.0, status="retired"), _srow("2", quiet_s=9.0),
                    _srow("3", quiet_s=None, distance_m=None, status="no_sender")]
            h.rec.observe(_st("racing", rows), {}, 1000.0)
            assert [e["entry"] for e in _events(h)] == ["2"], _events(h)
        finally:
            h.close()


def t_a_second_crash_before_the_release_is_an_event_of_its_own():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "silent_at": 90.0, "crash": 1}), {}, 1000.0)
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 1490.0, "silent_at": 590.0, "crash": 2}), {}, 1500.0)
            flags = sorted((e for e in _events(h) if e.get("kind") == "red_flag"), key=lambda e: e["id"])
            assert [f["last_packet"] for f in flags] == [990.0, 1490.0], f"each crash dated by its silence: {flags}"
            assert flags[0]["released_at"] == 1500.0 and flags[1].get("released_at") is None, flags
        finally:
            h.close()


def t_a_folded_car_still_quiet_after_the_release_is_the_same_suspicion():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=26.0)],
                              red_flag={"mode": "keep", "silent_wall": 1010.0, "silent_at": 10.0, "crash": 1}), {}, 1020.0)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=46.0)]), {}, 1040.0)        # released, 7 still quiet
            evs = [e for e in _events(h) if e.get("entry") == "7"]
            assert len(evs) == 1 and evs[0]["state"] == "suspected" and evs[0]["red_flag_event"] is not None, \
                f"one silence, one decidable event: {evs}"
        finally:
            h.close()


def t_a_relay_restart_without_the_red_flag_ends_it_by_the_restart():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "crash": 1}), {}, 1000.0)
            rec = h.reopen()
            rec.observe(_st(rows=[]), {}, 1100.0)
            flag = [e for e in rec.status()["events"] if e.get("kind") == "red_flag"][0]
            assert flag["ended_by"] == "relay restart", flag
        finally:
            h.close()


def t_a_relay_restart_that_returns_with_another_crash_ends_by_the_restart():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "crash": 1}), {}, 1000.0)
            rec = h.reopen()
            rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 1090.0, "crash": 2}), {}, 1100.0)
            flags = sorted((e for e in rec.status()["events"] if e.get("kind") == "red_flag"), key=lambda e: e["id"])
            assert [f.get("crash") for f in flags] == [1, 2], flags
            assert flags[0]["ended_by"] == "relay restart", f"the relay restart ended it, not the new crash: {flags}"
        finally:
            h.close()


def t_a_red_flag_open_at_a_relay_restart_stays_open_for_the_same_crash():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "crash": 1}), {}, 1000.0)
            rec = h.reopen()
            rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "crash": 1}), {}, 1100.0)
            flags = [e for e in rec.status()["events"] if e.get("kind") == "red_flag"]
            assert len(flags) == 1, f"the crash keeps its one event across a relay restart: {flags}"
            assert flags[0].get("released_at") is None and flags[0].get("ended_by") is None, flags
            assert flags[0].get("repeats") == 0, f"a relay restart is no repeated restart: {flags}"
        finally:
            h.close()


def t_the_same_restart_reopens_its_event():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            red = {"mode": "keep", "silent_wall": 990.0, "crash": 1}
            h.rec.observe(_st(rows=[], red_flag=red), {}, 1000.0)
            h.rec.observe(_st(rows=[]), {}, 1100.0)
            flags = [e for e in _events(h) if e.get("kind") == "red_flag"]
            assert flags[0]["ended_by"] == "release", flags
            h.rec.observe(_st(rows=[], red_flag=dict(red, silent_wall=1190.0)), {}, 1200.0)
            flags = [e for e in _events(h) if e.get("kind") == "red_flag"]
            assert len(flags) == 1, f"the same restart repeated is the same event: {flags}"
            assert flags[0].get("released_at") is None and flags[0].get("ended_by") is None, flags
            assert flags[0].get("repeats") == 1, flags
            h.flush()
            stored = [e for e in h.store.events() if e.get("kind") == "red_flag"]
            assert stored[0].get("repeats") == 1 and stored[0]["released_at"] is None, stored
        finally:
            h.close()


def t_a_new_crash_is_its_own_event():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "crash": 1}), {}, 1000.0)
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 1190.0, "crash": 2}), {}, 1200.0)
            flags = sorted((e for e in _events(h) if e.get("kind") == "red_flag"), key=lambda e: e["id"])
            assert [f.get("crash") for f in flags] == [1, 2], flags
            assert flags[0].get("ended_by") == "new crash" and flags[1].get("released_at") is None, flags
        finally:
            h.close()


def t_a_crash_of_the_next_race_opens_a_new_event():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            red = {"mode": "keep", "silent_wall": 990.0, "crash": 1}
            h.rec.observe(_st(rows=[], red_flag=red), {}, 1000.0)
            h.rec.observe(_st(rows=[]), {}, 1100.0)
            h.rec.new_race(1150.0)
            rec = h.reopen()
            rec.observe(_st(rows=[], red_flag=dict(red, silent_wall=1290.0)), {}, 1300.0)
            flags = [e for e in rec.status()["events"] if e.get("kind") == "red_flag"]
            assert len(flags) == 2, f"a race reset starts the crash count again, never the old event: {flags}"
        finally:
            h.close()


def t_a_red_flag_links_every_open_suspicion_of_the_crash():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0), _srow("5", quiet_s=6.0)]), {}, 1000.0)
            h.rec.decide("rc:A", [e["id"] for e in _events(h) if e["entry"] == "5"][0], "confirm")
            h.rec.observe(_st(rows=[_srow("6", quiet_s=6.0)]), {}, 1100.0)
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "crash": 1, "silent_wall": 1094.0}), {}, 1120.0)
            evs = {e.get("entry"): e for e in _events(h)}
            flag = evs[None]["id"]
            for entry in ("6", "7"):
                assert evs[entry].get("red_flag_event") == flag and evs[entry]["state"] == "suspected", \
                    f"every open suspicion at the press is part of the crash: {evs[entry]}"
            assert evs["5"]["state"] == "confirmed" and evs["5"].get("red_flag_event") is None, \
                f"a DC confirmed before the press stays its own: {evs['5']}"
        finally:
            h.close()


def t_a_held_row_raises_no_suspicion_after_the_release():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=30.0, waiting=True)]), {}, 1000.0)
            assert _events(h) == [], "a car held for the restart is no disconnect"
        finally:
            h.close()


def t_a_race_reset_ends_an_open_red_flag_as_a_reset():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0, "silent_at": 90.0}), {}, 1000.0)
            h.rec.new_race(1050.0)
            flag = [e for e in _events(h) if e.get("kind") == "red_flag"][0]
            assert flag["ended_by"] == "race reset", flag
        finally:
            h.close()


def t_a_new_crash_with_the_recording_stopped_keeps_the_open_flag_and_its_cars():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=16.0)], red_flag={"mode": "keep", "silent_wall": 1005.0, "silent_at": 5.0, "crash": 1}), {}, 1010.0)
            h.rec.stop("rc:A")
            h.rec.observe(_st(rows=[_srow("7", quiet_s=506.0)], red_flag={"mode": "keep", "silent_wall": 1490.0, "silent_at": 490.0, "crash": 2}), {}, 1500.0)
            flag = [e for e in _events(h) if e.get("kind") == "red_flag"]
            assert len(flag) == 1 and flag[0].get("released_at") is None, f"the open flag still holds 7: {flag}"
        finally:
            h.close()


def t_a_red_flag_outside_a_recording_leaves_no_event():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[]), {}, 890.0)
            h.rec.stop("rc:A")
            h.rec.observe(_st(rows=[], red_flag={"mode": "keep", "silent_wall": 990.0}), {}, 1000.0)
            assert _events(h) == [], "nothing is recorded while the recording is stopped"
        finally:
            h.close()


def t_red_flag_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=9.0)], red_flag={"at": 1}), {}, 1000.0)
            assert [e.get("kind") for e in _events(h)] == ["red_flag"], "only the red flag's own event"
        finally:
            h.close()


def t_no_events_without_a_recording():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("waiting", [_srow("7", quiet_s=9.0)]), {}, 1000.0)
            assert _events(h) == []
        finally:
            h.close()


def t_open_suspicion_survives_a_restart():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            rec2 = h.reopen()
            st = rec2.status()
            assert st["running"] is True and st["started_by"] == "auto", st
            assert [e["state"] for e in st["events"]] == ["suspected"], st
            rec2.observe(_st(rows=[_srow("7", quiet_s=8.0)]), {}, 1002.0)
            assert len(rec2.status()["events"]) == 1, "no duplicate after restart"
            rec2.observe(_st(rows=[_srow("7", quiet_s=0.1)]), {}, 1003.0)
            assert rec2.status()["events"][0]["state"] == "dropout"
            rec2.observe(_st(rows=[_srow("8", quiet_s=6.0)]), {}, 1004.0)
            ids = [e["id"] for e in rec2.status()["events"]]
            assert len(set(ids)) == 2, "new ids continue after the stored ones: %r" % ids
        finally:
            h.close()


def t_a_hand_dc_is_a_confirmed_event_dated_by_race_control_and_survives_a_restart():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            ev = h.rec.record_dc("race_control:Anna", "7", "D7", 990.0)
            assert h.rec.status()["running"] is False, "a hand DC needs no running recording"
            assert (ev["state"], ev["hand"], ev["entry"], ev["driver"], ev["last_packet"], ev["decided_by"]) == \
                ("confirmed", True, "7", "D7", 990.0, "race_control:Anna"), ev
            assert ev["opened"] == 1.0 and ev["decided_at"] == 1.0, ev
            assert h.rec.confirmed_silent() == {"7"}, "the hand DC marks the car like a confirmed suspicion"
            rec2 = h.reopen()
            assert rec2.confirmed_silent() == {"7"}, "a relay restart keeps the hand DC"
            assert rec2.status()["events"][0]["hand"] is True, rec2.status()["events"]
        finally:
            h.close()


def t_a_hand_dc_takes_over_the_open_suspicion_and_withdrawing_gives_it_back():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            sid = _events(h)[0]["id"]
            ev = h.rec.record_dc("race_control:Anna", "7", "D7", 991.0)
            assert ev["id"] == sid and len(_events(h)) == 1, f"the suspicion becomes the hand DC: {_events(h)}"
            assert (ev["state"], ev["last_packet"]) == ("confirmed", 994.0), f"the real last packet stays: {ev}"
            back = h.rec.decide("race_control:Bo", sid, "dismiss")
            assert (back["state"], back["last_packet"], back["hand"]) == ("suspected", 994.0, False), \
                f"withdrawing gives the suspicion back as it was: {back}"
            assert back["withdrawn_by"] == "race_control:Bo", back
            assert h.rec.confirmed_silent() == set() and h.rec._silent == {"7": sid}, h.rec._silent
            rec2 = h.reopen()
            assert rec2._silent == {"7": sid}, "the given-back suspicion stays open after a restart"
        finally:
            h.close()


def t_a_hand_dc_recorded_again_after_its_withdrawal_holds_and_withdraws_again():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            sid = _events(h)[0]["id"]
            h.rec.record_dc("rc", "7", "D7", 991.0)
            h.rec.decide("rc", sid, "dismiss")
            h.rec.record_dc("rc", "7", "D7", 992.0)
            rec2 = h.reopen()
            assert rec2.confirmed_silent() == {"7"}, f"a relay restart keeps the DC recorded again: {_events(h)}"
            assert rec2.decide("rc", sid, "dismiss")["state"] == "suspected", "and it can be withdrawn again"
        finally:
            h.close()


def t_a_hand_dc_whose_car_came_back_or_whose_race_was_reset_is_not_withdrawn():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            back = h.rec.record_dc("rc", "7", "D7", 990.0)["id"]
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1000.0)
            reset = h.rec.record_dc("rc", "8", "D8", 990.0)["id"]
            h.rec.new_race(1001.0)
            for eid, why in ((back, "came back"), (reset, "race reset")):
                try:
                    h.rec.decide("rc", eid, "dismiss")
                except ValueError:
                    continue
                raise AssertionError(f"a hand DC whose {why} is history, not withdrawn")
            assert all(e["state"] == "confirmed" for e in _events(h)), _events(h)
        finally:
            h.close()


def t_a_hand_dc_on_a_confirmed_dc_is_refused():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.decide("rc", _events(h)[0]["id"], "confirm")
            try:
                h.rec.record_dc("rc", "7", "D7", 995.0)
            except ValueError:
                pass  # expected
            else:
                raise AssertionError("a second DC on a confirmed one must be refused")
            assert len(_events(h)) == 1 and _events(h)[0].get("hand") is None, _events(h)
        finally:
            h.close()


def t_a_hand_dc_on_a_sending_car_ends_only_when_data_returns_after_a_silence():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.record_dc("rc", "7", "D7", 999.0, sending=True)
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.3)]), {}, 1000.0)
            assert _events(h)[0]["returned"] is None, "data still flowing at the DC does not end it"
            rec2 = h.reopen()
            rec2.observe(_st(rows=[_srow("7", quiet_s=0.3)]), {}, 1001.0)
            assert rec2.confirmed_silent() == {"7"}, "nor after a relay restart"
            rec2.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1007.0)
            rec2.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1020.0)
            ev = rec2.status()["events"][0]
            assert ev["returned"] == 1020.0 and ev["state"] == "confirmed", f"the car came back: {ev}"
        finally:
            h.close()


def t_withdrawing_a_hand_dc_closes_it_for_good():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.start("pit")
            eid = h.rec.record_dc("rc", "7", "D7", 990.0)["id"]
            ev = h.rec.decide("rc:Bo", eid, "dismiss")
            assert ev["state"] == "dismissed" and ev["withdrawn_by"] == "rc:Bo", ev
            assert h.rec.confirmed_silent() == set() and "7" not in h.rec._silent, h.rec._silent
            try:
                h.rec.decide("rc", eid, "confirm")
            except ValueError:
                pass  # expected
            else:
                raise AssertionError("a withdrawn hand DC takes no decision")
            assert h.reopen()._silent == {}, "a restart does not reopen it"
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            assert [e["state"] for e in _events(h)] == ["suspected", "dismissed"], \
                f"a later silence is a suspicion of its own: {_events(h)}"
        finally:
            h.close()


def t_a_race_reset_ends_the_old_races_silences():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0), _srow("8", quiet_s=6.0)]), {}, 1000.0)
            h.rec.decide("rc", [e["id"] for e in _events(h) if e["entry"] == "8"][0], "confirm")
            h.rec.new_race(1010.0)
            assert h.rec.confirmed_silent() == set(), "an old race's confirmed DC never marks the new race"
            evs = {e["entry"]: e for e in _events(h)}
            assert evs["7"]["state"] == "suspected" and evs["7"]["reset_at"] == 1010.0, evs
            assert evs["8"]["state"] == "confirmed" and evs["8"]["reset_at"] == 1010.0, evs
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1020.0)
            assert _events(h)[-1]["returned"] is None, "data in the new race closes no old event"
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1030.0)
            assert [e["entry"] for e in _events(h)] == ["7", "8", "7"], "a new silence is a new event"
            rec2 = h.reopen()
            assert rec2._silent == {"7": 3}, "a restart keeps only the new race's silences: %r" % rec2._silent
        finally:
            h.close()


def t_decide_rejects_unknown_decision_and_id():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            eid = _events(h)[0]["id"]
            for bad in ("approve", "", None):
                try:
                    h.rec.decide("rc", eid, bad)
                except ValueError:
                    pass  # expected
                else:
                    raise AssertionError("decision %r accepted" % (bad,))
            try:
                h.rec.decide("rc", eid + 99, "confirm")
            except KeyError:
                pass  # expected
            else:
                raise AssertionError("unknown event id accepted")
            assert _events(h)[0]["state"] == "suspected"
        finally:
            h.close()


def t_status_reports_writer_counters():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            st = h.rec.status()
            assert st["dropped"] == 0 and st["failed"] == 0 and st["span"] is None, st
        finally:
            h.close()


def t_an_existing_file_name_gets_a_suffix():
    with tempfile.TemporaryDirectory() as d:
        a = rr.open_current(d, 1000.0)
        a.close()
        rr.rotate(d)
        b = rr.open_current(d, 1000.0)
        try:
            assert b.path != a.path, "the same second must not reopen the old recording"
            assert b.path.endswith("-2.sqlite"), b.path
        finally:
            b.close()


def t_a_corrupt_or_foreign_pointer_starts_a_new_file():
    with tempfile.TemporaryDirectory() as d:
        for text in ("not json", '{"file": "../elsewhere.sqlite"}', '["x"]', '{"file": 3}'):
            with open(os.path.join(d, rr.POINTER), "w", encoding="utf-8") as fh:
                fh.write(text)
            s = rr.open_current(d, 1000.0)
            try:
                assert os.path.dirname(s.path) == d and s.path.endswith(".sqlite"), (text, s.path)
                assert ".." not in s.path, s.path
            finally:
                s.close()
            rr.rotate(d)


def t_update_event_on_a_missing_id_changes_nothing():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            s.update_event(42, state="confirmed")
            assert s.events() == []
        finally:
            s.close()


class _Failing:
    def add_sample(self, t, doc):
        raise OSError("disk full")


def t_writer_counts_failures_and_logs_the_first_once():
    import logging
    seen = []

    class _H(logging.Handler):
        def emit(self, record):
            seen.append(record.getMessage())
    log = logging.getLogger("racecast.relay")
    h = _H()
    log.addHandler(h)
    w = rr.Writer(_Failing(), maxsize=8)
    try:
        for _ in range(3):
            w.put(lambda s: s.add_sample(0, {}))
        assert w.flush(5)
        assert w.failed == 3, w.failed
        assert len(seen) == 1 and "disk full" in seen[0], seen
    finally:
        log.removeHandler(h)
        w.stop()


def t_writer_stop_ends_the_thread_with_a_full_queue():
    store = _Blocking()
    w = rr.Writer(store, maxsize=2)
    job = lambda s: s.add_sample(0, {})  # noqa: E731
    w.put(job)
    assert store.started.wait(5)
    w.put(job)
    w.put(job)
    stopper = threading.Thread(target=w.stop, daemon=True)
    stopper.start()
    stopper.join(2.5)              # longer than any wait for a free queue slot
    store.gate.set()
    stopper.join(10)
    assert not stopper.is_alive(), "stop() returned"
    w._thread.join(10)
    assert not w._thread.is_alive(), "the writer thread must end although the queue was full"
    assert w.put(job) is False, "a stopped writer takes no jobs"


def _count_samples(h):
    h.flush()
    return sum(1 for _ in h.store.csv_rows()) - 1


def t_half_second_ticks_give_exactly_one_sample_per_second():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            jitter = (0.0, 0.02, -0.02, 0.01)
            for i in range(20):                     # 10 s of ticks that wander around 0.5 s
                h.rec.observe(_st(), {}, 100.0 + 0.5 * i + jitter[i % 4])
            assert _count_samples(h) == 10, "one car: 10 samples in 10 s, got %d" % _count_samples(h)
        finally:
            h.close()


def t_sampling_resyncs_after_the_clock_jumps():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(), {}, 1000.0)
            h.rec.observe(_st(), {}, 900.0)        # the wall clock went back
            h.rec.observe(_st(), {}, 900.5)
            h.rec.observe(_st(), {}, 901.0)
            assert _count_samples(h) == 3, "back jump: sample at once, then each second: %d" % _count_samples(h)
            h.rec.observe(_st(), {}, 2000.0)       # and far ahead
            h.rec.observe(_st(), {}, 2000.5)
            h.rec.observe(_st(), {}, 2001.0)
            assert _count_samples(h) == 5, "no burst of catch-up samples: %d" % _count_samples(h)
        finally:
            h.close()


def t_status_span_never_waits_for_the_store_lock():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(), {}, 100.0)
            h.rec.observe(_st(), {}, 101.0)
            h.flush()
            got = []
            with h.store._lock:                    # the writer holds it through a commit
                t = threading.Thread(target=lambda: got.append(h.rec.status()), daemon=True)
                t.start()
                t.join(2)
                assert got, "status() blocked on the store lock"
            assert tuple(got[0]["span"]) == (100.0, 101.0), got[0]
        finally:
            h.close()


def t_span_survives_a_reopen():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(), {}, 100.0)
            rec2 = h.reopen()
            assert tuple(rec2.status()["span"]) == (100.0, 100.0), rec2.status()
            rec2.observe(_st(), {}, 105.0)
            assert tuple(rec2.status()["span"]) == (100.0, 105.0), rec2.status()
        finally:
            h.close()


def t_release_with_cars_still_waiting_raises_nothing():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            rows = [_srow("1", quiet_s=9.0, waiting=True), _srow("2", quiet_s=9.0, waiting=True)]
            h.rec.observe(_st(rows=rows), {}, 1000.0)
            assert _events(h) == [], "cars parked for the restart are no disconnects"
            rows = [_srow("1", quiet_s=9.0, waiting=False), _srow("2", quiet_s=9.0, waiting=True)]
            h.rec.observe(_st(rows=rows), {}, 1001.0)
            assert [e["entry"] for e in _events(h)] == ["1"], _events(h)
        finally:
            h.close()


def t_auto_start_rearms_after_an_auto_stop():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("racing"), {}, 100.0)
            h.rec.observe(_st("finished"), {}, 101.0)
            assert h.rec.status()["running"] is False
            h.rec.observe(_st("waiting"), {}, 200.0)
            h.rec.observe(_st("racing"), {}, 201.0)
            st = h.rec.status()
            assert st["running"] is True and st["started_by"] == "auto", "a second race records too: %r" % st
        finally:
            h.close()


def t_auto_start_rearm_survives_a_restart():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("racing"), {}, 100.0)
            h.rec.observe(_st("finished"), {}, 101.0)
            rec2 = h.reopen()
            rec2.observe(_st("racing"), {}, 201.0)
            assert rec2.status()["running"] is True, "the re-armed auto start is stored"
        finally:
            h.close()


def t_a_restart_in_a_finished_race_keeps_a_manual_recording():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st("racing"), {}, 100.0)
            h.rec.observe(_st("finished"), {}, 101.0)
            h.rec.start("rc")
            rec2 = h.reopen()
            rec2.observe(_st("finished"), {}, 200.0)
            assert rec2.status()["running"] is True, "the first observe after a restart is a baseline"
        finally:
            h.close()


def t_dropout_time_ends_when_data_returns_while_stopped():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            h.rec.stop("rc")
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1010.0)
            h.rec.start("rc")
            h.rec.observe(_st(rows=[_srow("7", quiet_s=0.2)]), {}, 1100.0)
            ev = _events(h)[0]
            assert ev["state"] == "dropout" and ev["dropout_s"] == 16.0, ev
            h.rec.stop("rc")
            h.rec.observe(_st(rows=[_srow("8", quiet_s=9.0)]), {}, 1200.0)
            assert len(_events(h)) == 1, "no new suspicion while stopped"
        finally:
            h.close()


def t_decide_rejects_a_decision_that_is_no_string():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(rows=[_srow("7", quiet_s=6.0)]), {}, 1000.0)
            eid = _events(h)[0]["id"]
            for bad in ([], {}, 1):
                try:
                    h.rec.decide("rc", eid, bad)
                except ValueError:
                    pass  # expected
                else:
                    raise AssertionError("decision %r accepted" % (bad,))
        finally:
            h.close()


def _class_st(classed=True):
    cx = {"class_gap_s": 2.5, "class_interval_s": 1.5, "class_lapped": 1, "class_gap_time_s": 97.25,
          "class_interval_time_s": 96.5}
    rows = [_srow("1", **({"class": "GT3", "class_pos": 1, **cx} if classed else {})),
            _srow("2", **({"class": "GT4", "class_pos": 1, **cx} if classed else {}))]
    st = _st(rows=rows)
    st["classes"] = ["GT3", "GT4"] if classed else []
    return st


def t_samples_and_csv_carry_the_class():
    meta = [{"name": "GT3", "color": "#f00", "lap": 4, "laps": 30, "x": 1},
            {"name": "GT4", "color": "#0f0", "lap": 3, "laps": None}]
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_class_st(), {}, 100.0, meta)
            h.flush()
            doc = h.store.sample_at(100.0)
            assert doc["rows"][0]["class"] == "GT3" and doc["rows"][0]["class_pos"] == 1, doc
            assert doc["rows"][1]["class"] == "GT4", doc
            assert (doc["rows"][0]["class_gap_s"], doc["rows"][0]["class_interval_s"],
                    doc["rows"][0]["class_lapped"]) == (2.5, 1.5, 1), doc
            assert (doc["rows"][0]["class_gap_time_s"], doc["rows"][0]["class_interval_time_s"]) == (97.25, 96.5), \
                f"the snapshot page shows the exact class gap and interval: {doc}"
            assert doc["classes"][0] == {"name": "GT3", "color": "#f00", "lap": 4, "laps": 30}, doc
            rows = list(h.store.csv_rows())
            assert rows[0] == rr.CSV_HEADER + ["class", "class_pos"], rows[0]
            col = rows[0].index("class")
            assert rows[1][col:col + 2] == ["GT3", 1], rows[1]
        finally:
            h.close()


def t_a_single_class_recording_stays_as_before():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_class_st(classed=False), {}, 100.0, [{"name": "GT3"}])
            h.flush()
            doc = h.store.sample_at(100.0)
            assert "classes" not in doc, doc
            assert not {"class", "class_pos", "class_gap_s", "class_interval_s", "class_lapped",
                        "class_gap_time_s", "class_interval_time_s"} & set(doc["rows"][0]), doc
            rows = list(h.store.csv_rows())
            assert rows[0] == rr.CSV_HEADER and "class" not in rows[0], f"the CSV as before: {rows[0]}"
            assert len(rows[1]) == len(rr.CSV_HEADER), rows[1]
        finally:
            h.close()


def t_a_recording_with_one_class_sample_carries_the_class_columns():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_class_st(classed=False), {}, 100.0)
            h.rec.observe(_class_st(), {}, 102.0, [{"name": "GT3"}, {"name": "GT4"}])
            h.flush()
            rows = list(h.store.csv_rows())
        finally:
            h.close()
        assert rows[0][-2:] == ["class", "class_pos"] and all(len(r) == len(rows[0]) for r in rows), rows
        assert rows[1][-2:] == [None, None] and rows[3][-2:] == ["GT3", 1], \
            f"a sample before class mode leaves the class cells empty: {rows}"


def _result(ref, race, finished_at, laps=3):
    return {"ref": ref, "race": race, "finished_at": finished_at,
            "body": {"v": 1, "ref": ref, "race": race, "entries": [{"pos": 1, "entry": "7", "laps": laps}]}}


def t_results_are_kept_per_race_and_a_resend_replaces_its_own():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            assert h.rec.store_result(_result("M", "leg-1", 100.0)) is True
            assert h.rec.store_result(_result("M", "leg-2", 200.0))
            assert h.rec.store_result(_result("M", "leg-1", 100.0, laps=4))
            assert h.rec.store_result(_result(None, None, 300.0))
            assert h.rec.store_result(_result(None, None, 400.0))
            h.flush()
            path = h.store.path
        finally:
            h.close()
        got = rr.stored_results(path)
        assert [(r["ref"], r["race"], r["finished_at"]) for r in got] == [
            ("M", "leg-1", 100.0), ("M", "leg-2", 200.0), (None, None, 300.0), (None, None, 400.0)], got
        assert got[0]["body"]["entries"][0]["laps"] == 4, "the newer result of a race replaces its draft"


def t_stored_results_of_an_old_or_broken_recording_are_empty():
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        s.add_sample(1, _doc("1"))
        path = s.path
        s.set_meta("results", "{not json")
        s.close()
        assert rr.stored_results(path) == [], "a broken results value reads as none"
        try:
            rr.stored_results(os.path.join(d, "missing.sqlite"))
        except OSError:
            pass  # expected
        else:
            raise AssertionError("a missing recording is an OSError, never a new empty file")
        assert not os.path.exists(os.path.join(d, "missing.sqlite")), "the read never creates a file"


def t_a_full_writer_queue_reports_a_result_it_could_not_store():
    with tempfile.TemporaryDirectory() as d:
        store = rr.open_current(d, 1.0)
        gate, busy = threading.Event(), threading.Event()
        w = rr.Writer(store, maxsize=1)
        w.put(lambda _s: (busy.set(), gate.wait(5)))
        assert busy.wait(5)
        assert w.put(lambda _s: None), "the queue's one place"
        rec = rr.Recorder(store, w, lambda: 1.0)
        try:
            assert rec.store_result(_result("M", "leg-1", 1.0)) is False, "a dropped write says so"
        finally:
            gate.set()
            w.stop()
            store.close()


def t_a_full_writer_queue_still_keeps_the_newest_race_state():
    with tempfile.TemporaryDirectory() as d:
        store = rr.open_current(d, 1.0)
        gate, busy = threading.Event(), threading.Event()
        w = rr.Writer(store, maxsize=1)
        w.put(lambda _s: (busy.set(), gate.wait(5)))
        assert busy.wait(5)
        assert w.put(lambda _s: None), "the queue's one place"
        rec = rr.Recorder(store, w, lambda: 1.0)
        try:
            rec.keep_state("old")
            rec.keep_state("new")
            rec.keep_state("hist", key="race_history")
            gate.set()
            assert w.flush(5), "the writer finished"
            assert rec.kept_state() == "new", "a full queue keeps the newest state: %r" % rec.kept_state()
            assert rec.kept_state("race_history") == "hist", "each key keeps its own value"
            assert w.dropped == 0, "a kept state is never counted as dropped"
        finally:
            gate.set()
            w.stop()
            store.close()


def t_kept_states_take_no_place_from_the_samples_and_events():
    with tempfile.TemporaryDirectory() as d:
        store = rr.open_current(d, 1.0)
        gate, busy = threading.Event(), threading.Event()
        w = rr.Writer(store, maxsize=2)
        w.put(lambda _s: (busy.set(), gate.wait(5)))
        assert busy.wait(5)
        rec = rr.Recorder(store, w, lambda: 1.0)
        try:
            for i in range(10):
                rec.keep_state("state %d" % i)
                rec.keep_state("hist %d" % i, key="race_history")
            assert w.put(lambda _s: None), "a sample still finds a place in the queue"
            gate.set()
            assert w.flush(5), "the writer finished"
            assert rec.kept_state() == "state 9" and rec.kept_state("race_history") == "hist 9"
            assert w.dropped == 0, w.dropped
        finally:
            gate.set()
            w.stop()
            store.close()


def t_a_full_writer_queue_still_keeps_that_the_recording_stopped():
    with tempfile.TemporaryDirectory() as d:
        store = rr.open_current(d, 1.0)
        gate, busy = threading.Event(), threading.Event()
        w = rr.Writer(store, maxsize=1)
        rec = rr.Recorder(store, w, lambda: 1.0)
        try:
            rec.start("rc:Anna")
            assert w.flush(5) and store.meta("running") == "1"
            w.put(lambda _s: (busy.set(), gate.wait(5)))
            assert busy.wait(5)
            assert w.put(lambda _s: None), "the queue's one place"
            rec.stop("rc:Anna")
            gate.set()
            assert w.flush(5), "the writer finished"
            assert store.meta("running") == "0" and store.meta("stopped_by") == "rc:Anna", \
                "a restart must not find a stopped recording running"
        finally:
            gate.set()
            w.stop()
            store.close()


def t_reading_a_closed_recording_leaves_no_wal_or_shm():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        h.rec.store_result(_result("M", "leg-1", 1.0))
        h.flush()
        path = h.store.path
        h.close()
        for ext in ("-wal", "-shm"):
            if os.path.exists(path + ext):
                os.remove(path + ext)
        assert rr.stored_results(path)[0]["race"] == "leg-1"
        assert not [ext for ext in ("-wal", "-shm") if os.path.exists(path + ext)], \
            "a read of a closed recording writes nothing next to it"


def t_a_repeat_answered_while_the_flag_is_out_counts():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            red = {"mode": "keep", "silent_wall": 990.0, "crash": 1, "repeats": 0}
            h.rec.observe(_st(rows=[], red_flag=red), {}, 1000.0)
            h.rec.observe(_st(rows=[], red_flag=dict(red, repeats=1)), {}, 1100.0)
            h.rec.observe(_st(rows=[], red_flag=dict(red, repeats=1)), {}, 1101.0)
            flags = [e for e in _events(h) if e.get("kind") == "red_flag"]
            assert len(flags) == 1 and flags[0].get("repeats") == 1, f"the race's count moved once: {flags}"
            h.rec.observe(_st(rows=[]), {}, 1200.0)
            h.rec.observe(_st(rows=[], red_flag=dict(red, repeats=2)), {}, 1300.0)
            flags = [e for e in _events(h) if e.get("kind") == "red_flag"]
            assert len(flags) == 1 and flags[0].get("repeats") == 2, \
                f"a repeat after the release reopens the event and counts once: {flags}"
            rec = h.reopen()
            rec.observe(_st(rows=[], red_flag=dict(red, repeats=3)), {}, 1400.0)
            flags = [e for e in rec.status()["events"] if e.get("kind") == "red_flag"]
            assert flags[0].get("repeats") == 3, f"the count seen survives a relay restart: {flags}"
        finally:
            h.close()


def t_a_crash_a_relay_restart_brings_back_later_reopens_its_event():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            red = {"mode": "keep", "silent_wall": 990.0, "crash": 1, "repeats": 0}
            h.rec.observe(_st(rows=[], red_flag=red), {}, 1000.0)
            rec = h.reopen()
            rec.observe(_st(rows=[]), {}, 1100.0)                 # the saved crash waits for the line
            rec.observe(_st(rows=[], red_flag=red), {}, 1110.0)
            flags = [e for e in rec.status()["events"] if e.get("kind") == "red_flag"]
            assert len(flags) == 1 and flags[0]["released_at"] is None and flags[0]["ended_by"] is None, \
                f"the same crash keeps its one event: {flags}"
            assert flags[0]["repeats"] == 0, f"a relay restart is no repeat: {flags}"
        finally:
            h.close()



def t_laps_are_kept_and_the_whole_recording_reads_back_read_only():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(), {}, 10.0)
            h.rec.add_laps([{"entry": "7", "driver": "D7", "ms": 91234, "lap": 1, "t": 12.5},
                            {"entry": "8", "driver": "D8", "ms": 92000, "lap": 1, "t": 13.0}])
            h.rec.record_dc("rc", "7", "D7", 11.0)
            h.flush()
            path = h.store.path
        finally:
            h.close()
        for ext in ("-wal", "-shm"):
            if os.path.exists(path + ext):
                os.remove(path + ext)
        got = rr.read_recording(path)
        assert [t for t, _doc in got["samples"]] == [10.0], got["samples"]
        assert got["samples"][0][1]["rows"][0]["entry"] == "7", got["samples"]
        assert [(x["entry"], x["ms"], x["t"]) for x in got["laps"]] == [("7", 91234, 12.5), ("8", 92000, 13.0)], got["laps"]
        assert [e["entry"] for e in got["events"]] == ["7"] and got["events"][0]["decided_by"] == "rc", got["events"]
        assert got["meta"]["started_by"] == "auto", got["meta"]
        assert not [ext for ext in ("-wal", "-shm") if os.path.exists(path + ext)], "the read writes nothing"


def t_each_race_start_and_race_reset_is_kept_as_a_race_boundary():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.observe(_st(), {}, 10.0)
            h.rec.observe(_st(), {}, 400.0)            # a long pause in the same race
            h.rec.new_race(500.0)
            h.rec.observe(_st(), {}, 510.0)
            h.rec.observe(_st("finished"), {}, 600.0)
            h.rec.observe(_st(), {}, 900.0)            # the next race counts
            h.flush()
            path = h.store.path
        finally:
            h.close()
        starts = json.loads(rr.read_recording(path)["meta"]["race_starts"])
        assert starts == [10.0, 500.0, 900.0], f"a race start or reset, never a pause: {starts}"


def t_a_race_start_press_is_its_races_only_mark():
    with tempfile.TemporaryDirectory() as d:
        h = _Rec(d)
        try:
            h.rec.start("director")
            h.rec.observe(_st("grid"), {}, 5.0)
            h.rec.new_race(8.0)                         # Race start pressed on the grid
            h.rec.observe(_st("grid"), {}, 9.0)
            h.rec.observe(_st(), {}, 30.0)              # the first counting lap
            h.rec.observe(_st("finished"), {}, 600.0)
            h.rec.observe(_st(), {}, 900.0)             # the next race, without a press
            h.flush()
            path = h.store.path
        finally:
            h.close()
        starts = json.loads(rr.read_recording(path)["meta"]["race_starts"])
        assert starts == [8.0, 900.0], f"one mark per race, the press or else its first counting lap: {starts}"


def t_a_stopped_writer_answers_a_flush_at_once():
    import threading
    import time
    with tempfile.TemporaryDirectory() as d:
        store = rr.Store(os.path.join(d, "r.sqlite"))
        w = rr.Writer(store)
        try:
            assert w.flush() is True
            w.stop()
            before, t0 = threading.active_count(), time.monotonic()
            assert w.flush() is False, "a stopped writer never finishes a flush"
            assert time.monotonic() - t0 < 0.5 and threading.active_count() <= before, \
                "the flush answers at once and leaves no thread behind"
        finally:
            store.close()


def t_an_old_recording_without_a_laps_table_reads_with_laps_none():
    import sqlite3
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "race-recording-20240101-120000.sqlite")
        conn = sqlite3.connect(path)
        conn.executescript("CREATE TABLE samples (t REAL PRIMARY KEY, doc TEXT NOT NULL);"
                           "CREATE TABLE events (id INTEGER PRIMARY KEY, doc TEXT NOT NULL);"
                           "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);")
        conn.execute("INSERT INTO samples VALUES (?, ?)", (5.0, '{"state": "racing", "rows": []}'))
        conn.commit()
        conn.close()
        got = rr.read_recording(path)
        assert got["laps"] is None and len(got["samples"]) == 1 and got["events"] == [], got
        try:
            rr.read_recording(os.path.join(d, "missing.sqlite"))
        except OSError:
            pass  # expected
        else:
            raise AssertionError("a missing recording is an OSError")


def t_each_sample_and_csv_row_says_which_safety_car_is_out():
    def kind(sc):
        return rr._sample({"state": "racing", "red_flag": None, "entries": [], "safety_car": sc}, {})["safety_car"]
    assert kind({"since": 5.0, "by": "race_control:Anna", "kind": "vsc", "shown": ["chip"]}) == "vsc"
    assert kind({"since": 5.0, "by": "race_control:Anna", "shown": []}) == "sc", "a state without a kind is the Safety Car"
    assert kind(None) is None
    with tempfile.TemporaryDirectory() as d:
        s = rr.open_current(d, 1.0)
        try:
            for t, sc in ((1, "sc"), (2, "vsc"), (3, True), (4, None)):
                doc = _doc("1")
                doc["safety_car"] = sc
                s.add_sample(t, doc)
            s.add_sample(5, _doc("1"))
            rows = list(s.csv_rows())
        finally:
            s.close()
        col = rows[0].index("safety_car")
        assert [r[col] for r in rows[1:]] == ["sc", "vsc", "sc", "", ""], "the kind while one is out, empty otherwise"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
