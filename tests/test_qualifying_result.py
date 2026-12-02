#!/usr/bin/env python3
"""The qualifying result file that outlives the qualifying event (#1416).
Run: python3 tests/test_qualifying_result.py"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import driver_race  # noqa: E402
import qualifying_result as qr  # noqa: E402

ROWS = [{"entry": "Red Bulls", "best_ms": 90100}, {"entry": "Blue Cats", "best_ms": 90500},
        {"entry": "Grey Team", "best_ms": None}]


def _path():
    return qr.path_in(tempfile.mkdtemp())


def _corrupt(path, **changes):
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    doc.update(changes)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def t_the_result_round_trips_and_rejects_garbage():
    path = _path()
    assert os.path.basename(path) == qr.FILENAME == "qualifying-result.json"
    assert qr.read(path) is None, "no file: no result"
    written = qr.write(path, "6e378b", "Q", ROWS, now=1700000000.5)
    assert written
    doc = qr.read(path)
    assert doc == {"v": 1, "pick": "6e378b", "segment": "Q", "at": 1700000000.5, "rows": ROWS}, doc
    with open(path, encoding="utf-8") as fh:
        good = json.load(fh)
    for bad in ({"rows": [{"entry": "", "best_ms": -1}]}, {"rows": [{"entry": "A", "best_ms": 0}]},
                {"rows": [{"entry": "A", "best_ms": True}]}, {"rows": [{"entry": "A", "best_ms": 9.5}]},
                {"rows": [{"entry": "A", "best_ms": driver_race.MAX_LAP_MS}]},
                {"rows": [{"entry": "x" * (driver_race.MAX_ENTRY + 1), "best_ms": 1}]},
                {"rows": [{"entry": "A", "best_ms": 1}, {"entry": "A", "best_ms": 2}]},
                {"rows": [{"entry": "A"}]}, {"rows": "A"}, {"v": 2}, {"pick": ""}, {"pick": 7},
                {"segment": 3}, {"at": "now"}, {"at": float("inf")},
                {"rows": [{"entry": f"E{i}", "best_ms": 1} for i in range(driver_race.MAX_QUALI + 1)]}):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(good, fh)
        _corrupt(path, **bad)
        assert qr.read(path) is None, f"a damaged result is no result: {bad}"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    assert qr.read(path) is None, "a broken file is no result"


def t_a_result_without_a_segment_reads_back():
    path = _path()
    written = qr.write(path, "6e378b", None, ROWS[:1])
    assert written
    assert qr.read(path)["segment"] is None


def t_write_refuses_what_read_would_reject():
    path = _path()
    written = qr.write(path, "6e378b", "Q", ROWS)
    assert written
    for pick, rows in (("6e378b", [{"entry": "", "best_ms": 1}]), ("", ROWS), (None, ROWS),
                       ("6e378b", [{"entry": "A", "best_ms": 1}] * 2)):
        written = qr.write(path, pick, "Q", rows) is False, (pick, rows)
        assert written
    assert qr.read(path)["rows"] == ROWS, "a refused write leaves the last result"


def t_write_keeps_at_most_max_quali_rows_and_only_entry_and_best_lap():
    path = _path()
    rows = [{"entry": f"E{i:03}", "best_ms": 60000 + i, "pos": i + 1, "driver": "x"}
            for i in range(driver_race.MAX_QUALI + 5)]
    written = qr.write(path, "6e378b", "Q", rows)
    assert written
    got = qr.read(path)["rows"]
    assert len(got) == driver_race.MAX_QUALI and got[0] == {"entry": "E000", "best_ms": 60000}, got[:2]


def t_clear_removes_the_file_and_tolerates_none():
    path = _path()
    qr.clear(path)
    written = qr.write(path, "6e378b", "Q", ROWS) and os.path.exists(path)
    assert written
    qr.clear(path)
    assert not os.path.exists(path) and qr.read(path) is None


def t_the_bounds_match_the_race_service():
    assert (qr.MAX_QUALI, qr.MAX_ENTRY, qr.MAX_LAP_MS) == (
        driver_race.MAX_QUALI, driver_race.MAX_ENTRY, driver_race.MAX_LAP_MS), \
        "the result keeps what the qualifying ranking can hold"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
