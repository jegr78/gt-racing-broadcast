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
    assert doc == {"v": 1, "pick": "6e378b", "segment": "Q", "at": 1700000000.5,
                   "segments": {"Q": {r["entry"]: r["best_ms"] for r in ROWS}},
                   "rows": [dict(r, segment="Q" if r["best_ms"] else None) for r in ROWS]}, doc
    with open(path, encoding="utf-8") as fh:
        good = json.load(fh)
    for bad in ({"segments": {"Q": {"": -1}}}, {"segments": {"Q": {"A": 0}}},
                {"segments": {"Q": {"A": True}}}, {"segments": {"Q": {"A": 9.5}}},
                {"segments": {"Q": {"A": driver_race.MAX_LAP_MS}}},
                {"segments": {"Q": {"x" * (driver_race.MAX_ENTRY + 1): 1}}},
                {"segments": {"x" * (driver_race.MAX_ENTRY + 1): {"A": 1}}},
                {"segments": {"Q": ["A"]}}, {"segments": "A"}, {"segments": None},
                {"v": 2}, {"pick": ""}, {"pick": 7}, {"segment": 3}, {"at": "now"}, {"at": float("inf")},
                {"segments": {f"S{i}": {"A": 1} for i in range(qr.MAX_SEGMENTS + 1)}},
                {"segments": {"Q": {f"E{i}": 1 for i in range(driver_race.MAX_QUALI + 1)}}}):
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
    doc = qr.read(path)
    assert doc["segment"] is None and doc["rows"] == [{"entry": "Red Bulls", "best_ms": 90100, "segment": None}], doc


def _rows(path):
    return [(r["entry"], r["best_ms"], r["segment"]) for r in qr.read(path)["rows"]]


def t_each_car_keeps_its_best_time_across_segments():
    path = _path()
    for segment, rows in (("Q1", [{"entry": "A", "best_ms": 90100}, {"entry": "B", "best_ms": 90500}]),
                          ("Q2", [{"entry": "B", "best_ms": 90200}, {"entry": "A", "best_ms": 90300},
                                  {"entry": "C", "best_ms": 91000}, {"entry": "D", "best_ms": None}])):
        written = qr.write(path, "6e378b", segment, rows)
        assert written
    assert _rows(path) == [("A", 90100, "Q1"), ("B", 90200, "Q2"), ("C", 91000, "Q2"), ("D", None, None)], \
        f"a later segment never replaces an earlier one: {_rows(path)}"
    assert qr.read(path)["segment"] == "Q2", "the segment last on air"


def t_a_partial_ranking_keeps_the_cars_it_lacks():
    path = _path()
    written = qr.write(path, "6e378b", "Q", [{"entry": "A", "best_ms": 90100}, {"entry": "B", "best_ms": 90500},
                                             {"entry": "C", "best_ms": 91000}])
    assert written
    written = qr.write(path, "6e378b", "Q", [{"entry": "A", "best_ms": 89900}, {"entry": "C", "best_ms": None}])
    assert written
    assert _rows(path) == [("A", 89900, "Q"), ("B", 90500, "Q"), ("C", 91000, "Q")], \
        f"a relay restart's partial ranking drops nobody, and a lap without time keeps the saved one: {_rows(path)}"
    written = qr.write(path, "6e378b", "Q", [{"entry": "B", "best_ms": None}, {"entry": "C", "best_ms": 92000}],
                       deleted=("B",))
    assert written
    assert _rows(path) == [("A", 89900, "Q"), ("C", 92000, "Q"), ("B", None, None)], \
        f"Race Control's deletion and corrected time replace the saved ones: {_rows(path)}"


def t_another_layout_starts_the_result_over():
    path = _path()
    written = qr.write(path, "6e378b", "Q1", [{"entry": "A", "best_ms": 90100}])
    assert written
    written = qr.write(path, "a1b2c3", "Q1", [{"entry": "B", "best_ms": 95000}])
    assert written
    assert qr.read(path)["pick"] == "a1b2c3" and _rows(path) == [("B", 95000, "Q1")], \
        "times on another layout do not compare"


def t_write_refuses_what_read_would_reject():
    path = _path()
    written = qr.write(path, "6e378b", "Q", ROWS)
    assert written
    for pick, rows in (("6e378b", [{"entry": "", "best_ms": 1}]), ("", ROWS), (None, ROWS),
                       ("6e378b", [{"entry": "A", "best_ms": 1}] * 2)):
        written = qr.write(path, pick, "Q", rows) is False, (pick, rows)
        assert written
    assert [{k: r[k] for k in ("entry", "best_ms")} for r in qr.read(path)["rows"]] == ROWS, \
        "a refused write leaves the last result"


def t_write_keeps_at_most_max_quali_rows_and_only_entry_and_best_lap():
    path = _path()
    rows = [{"entry": f"E{i:03}", "best_ms": 60000 + i, "pos": i + 1, "driver": "x"}
            for i in range(driver_race.MAX_QUALI + 5)]
    written = qr.write(path, "6e378b", "Q", rows)
    assert written
    got = qr.read(path)["rows"]
    assert len(got) == driver_race.MAX_QUALI and got[0] == {"entry": "E000", "best_ms": 60000, "segment": "Q"}, got[:2]
    written = qr.write(path, "6e378b", "Q2", [{"entry": "NEW", "best_ms": 50000}])
    assert written
    got = qr.read(path)["rows"]
    assert len(got) == driver_race.MAX_QUALI and "NEW" not in {r["entry"] for r in got}, \
        "the result never holds more than MAX_QUALI cars"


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
