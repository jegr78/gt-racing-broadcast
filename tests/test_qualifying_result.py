#!/usr/bin/env python3
"""The qualifying result file that outlives the qualifying event (#1416).
Run: python3 tests/test_qualifying_result.py"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import driver_race  # noqa: E402
import qualifying_result as qr  # noqa: E402
import quali_plan  # noqa: E402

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
    def segs(segments):
        return {"picks": {"6e378b": segments}}
    for bad in (segs({"Q": {"": -1}}), segs({"Q": {"A": 0}}), segs({"Q": {"A": True}}), segs({"Q": {"A": 9.5}}),
                segs({"Q": {"A": driver_race.MAX_LAP_MS}}),
                segs({"Q": {"x" * (driver_race.MAX_ENTRY + 1): 1}}),
                segs({"x" * (driver_race.MAX_ENTRY + 1): {"A": 1}}),
                segs({"Q": ["A"]}), segs("A"), segs(None), {"picks": None}, {"picks": {"": {"Q": {"A": 1}}}},
                {"v": 2}, {"pick": ""}, {"pick": 7}, {"pick": "absent"}, {"segment": 3}, {"at": "now"},
                {"at": float("inf")}, {"at": 10 ** 400},
                segs({f"S{i}": {"A": 1} for i in range(qr.MAX_SEGMENTS + 1)}),
                segs({"Q": {f"E{i}": 1 for i in range(driver_race.MAX_QUALI + 1)}}),
                {"picks": {f"p{i}": {"Q": {"A": 1}} for i in range(qr.MAX_PICKS + 1)}}):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(good, fh)
        _corrupt(path, **bad)
        assert qr.read(path) is None, f"a damaged result is no result: {str(bad)[:80]}"
    for text, what in (("{not json", "a broken file"), ("[" * 100000 + "]" * 100000, "a file nested too deep"),
                       (json.dumps(good) + " " * qr.MAX_BYTES, "a valid result over the size cap")):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        assert qr.read(path) is None, f"{what} is no result"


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


def t_a_wrong_layout_never_deletes_another_layouts_times():
    path = _path()
    for pick, segment, entry in (("6e378b", "Q1", "A"), ("a1b2c3", "Q2", "C"), ("6e378b", "Q2", "B")):
        written = qr.write(path, pick, segment, [{"entry": entry, "best_ms": 90000 + ord(entry)}])
        assert written
    good = [(r["entry"], r["segment"]) for r in qr.read(path, "6e378b")["rows"]]
    assert good == [("A", "Q1"), ("B", "Q2")], f"a misclicked layout keeps the right one's times: {good}"
    wrong = qr.read(path, "a1b2c3")
    assert [r["entry"] for r in wrong["rows"]] == ["C"] and wrong["pick"] == "a1b2c3", \
        "times on another layout do not compare: each layout keeps its own"
    assert qr.read(path)["pick"] == "6e378b", "without a pick, the layout written last"
    assert qr.read(path, "ffffff") is None, "a layout without times has no result"


def t_the_oldest_layout_makes_room_and_the_largest_result_fits():
    path = _path()
    rows = [{"entry": "x" * (driver_race.MAX_ENTRY - 3) + f"{i:03}", "best_ms": driver_race.MAX_LAP_MS - 1 - i,
             "driver": "d" * qr.MAX_DRIVER} for i in range(driver_race.MAX_QUALI)]
    for p in range(qr.MAX_PICKS + 1):
        for s in range(qr.MAX_SEGMENTS):
            written = qr.write(path, f"pick{p}", f"S{s:02}" + "y" * (driver_race.MAX_ENTRY - 3), rows)
            assert written, (p, s)
    kept = [p for p in range(qr.MAX_PICKS + 1) if qr.read(path, f"pick{p}") is not None]
    assert kept == list(range(1, qr.MAX_PICKS + 1)), f"the layout written longest ago makes room: {kept}"
    assert os.path.getsize(path) <= qr.MAX_BYTES, "the largest result stays under the size cap"


def t_write_refuses_what_read_would_reject():
    path = _path()
    written = qr.write(path, "6e378b", "Q", ROWS)
    assert written
    for pick, rows in (("6e378b", [{"entry": "", "best_ms": 1}]), ("", ROWS), (None, ROWS),
                       ("6e378b", [{"entry": "A", "best_ms": 1}] * 2)):
        try:
            qr.write(path, pick, "Q", rows)
        except qr.Refused as exc:
            assert str(exc), "a refusal names its cause"
        else:
            raise AssertionError(f"refused: {pick!r} {rows!r}")
    assert [{k: r[k] for k in ("entry", "best_ms")} for r in qr.read(path)["rows"]] == ROWS, \
        "a refused write leaves the last result"


def t_a_refusal_names_its_cause():
    path = _path()
    for i in range(qr.MAX_SEGMENTS):
        written = qr.write(path, "6e378b", f"S{i:02}", ROWS)
        assert written
    cases = (("6e378b", "S99", ROWS, f"the layout already holds {qr.MAX_SEGMENTS} segments"),
             ("", "Q", ROWS, "the layout id"),
             ("6e378b", "x" * (qr.MAX_ENTRY + 1), ROWS, "the segment name"),
             ("6e378b", "S00", [{"entry": "", "best_ms": 1}], "an entry or lap time"))
    for pick, segment, rows, cause in cases:
        try:
            qr.write(path, pick, segment, rows)
        except qr.Refused as exc:
            assert cause in str(exc), f"{cause!r} in {exc}"
        else:
            raise AssertionError(f"refused: {pick!r} {segment!r}")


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


def _write(*args, **kwargs):
    written = qr.write(*args, **kwargs)
    assert written, "the qualifying result is stored"

def _plan(*rows):
    """quali_plan.build over (label, class, entrants) rows."""
    sched = [("u", "n", label, i + 2) for i, (label, _c, _e) in enumerate(rows)]
    return quali_plan.build(sched, {i + 2: {"class": c, "entrants": e} for i, (_l, c, e) in enumerate(rows)})


def t_an_old_file_without_a_plan_reads_as_before():
    path = _path()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "pick": "6e378b", "segment": "Q2", "at": 5.0,
                   "picks": {"6e378b": {"Q1": {"A": 90100, "B": 90500}, "Q2": {"B": 90200, "C": None}}}}, fh)
    assert qr.read(path) == {
        "v": 1, "pick": "6e378b", "segment": "Q2", "at": 5.0,
        "segments": {"Q1": {"A": 90100, "B": 90500}, "Q2": {"B": 90200, "C": None}},
        "rows": [{"entry": "A", "best_ms": 90100, "segment": "Q1"}, {"entry": "B", "best_ms": 90200, "segment": "Q2"},
                 {"entry": "C", "best_ms": None, "segment": None}]}, \
        "a result written before the segment plan reads exactly as before"


def t_the_stored_plan_ranks_the_knockout_after_the_sheet_changed():
    path = _path()
    plan = _plan(("Q1", "", "A"), ("SP", "", "top 2 of Q1"))
    q1 = [{"entry": e, "best_ms": 90000 + i * 100} for i, e in enumerate("ABCD")]
    _write(path, "6e378b", "Q1", q1, now=10.0, plan=plan)
    _write(path, "6e378b", "SP", [{"entry": "B", "best_ms": 89000}, {"entry": "A", "best_ms": 89500},
                                           {"entry": "C", "best_ms": 80000}], now=20.0, plan=plan)
    plan[1]["entrants"], plan[1]["label"] = {"top": 4, "of": ["Q1"]}, "Final"
    doc = qr.read(path)
    assert [(r["entry"], r["best_ms"], r["segment"]) for r in doc["rows"]] == [
        ("B", 89000, "SP"), ("A", 89500, "SP"), ("C", 90200, "Q1"), ("D", 90300, "Q1")], \
        f"the stored plan ranks the Super Pole over Q1, whatever the Sheet says now: {doc['rows']}"
    assert doc["plan"]["segments"][1] == {"label": "SP", "class": "", "entrants": {"top": 2, "of": ["Q1"]},
                                          "error": False}, doc["plan"]
    _write(path, "6e378b", "SP", [{"entry": "A", "best_ms": 89400}], now=30.0)
    assert "plan" not in qr.read(path) and qr.read(path)["rows"][0]["entry"] == "C", \
        "a write without a plan drops the stored one: the flat best lap again"


def t_equal_times_rank_the_time_set_first():
    path = _path()
    _write(path, "6e378b", "Q", [{"entry": "Zulu", "best_ms": 90000}], now=10.0)
    _write(path, "6e378b", "Q", [{"entry": "Alpha", "best_ms": 90000}, {"entry": "Zulu", "best_ms": 90000}],
                    now=20.0)
    _write(path, "6e378b", "Q", [{"entry": "Alpha", "best_ms": 90000}, {"entry": "Zulu", "best_ms": 90000}],
                    now=30.0)
    assert [r["entry"] for r in qr.read(path)["rows"]] == ["Zulu", "Alpha"], \
        "equal times: the time set first wins, a later write of the same time keeps its moment"
    _write(path, "6e378b", "Q", [{"entry": "Zulu", "best_ms": 89000}], now=40.0)
    _write(path, "6e378b", "Q", [{"entry": "Zulu", "best_ms": 90000}], now=50.0, deleted=("Zulu",))
    assert [r["entry"] for r in qr.read(path)["rows"]] == ["Alpha", "Zulu"], \
        "a changed time counts from the write that changed it"


def t_equal_times_in_one_write_rank_by_the_moment_each_lap_was_set():
    path = _path()
    _write(path, "6e378b", "Q", [{"entry": "Alpha", "best_ms": 90000}, {"entry": "Zulu", "best_ms": 90000}],
           now=30.0, set_at={"Zulu": 10.0, "Alpha": 20.0})
    assert [r["entry"] for r in qr.read(path)["rows"]] == ["Zulu", "Alpha"], \
        "one write stamps each time with the moment its lap was set, not the write's"


def t_a_damaged_plan_or_set_time_is_no_result():
    path = _path()
    plan = _plan(("Q1", "", "A"), ("SP", "", "top 2 of Q1"))
    _write(path, "6e378b", "Q1", ROWS, now=10.0, plan=plan, advanced={"SP": ["Red Bulls"]})
    assert qr.read(path)["plan"]["advanced"] == {"SP": ["Red Bulls"]}
    with open(path, encoding="utf-8") as fh:
        good = json.load(fh)
    seg = {"label": "Q1", "class": "", "entrants": None, "error": False}
    top = {"label": "SP", "class": "", "entrants": {"top": 2, "of": ["Q1"]}, "error": False}

    def plans(value):
        return {"plans": {"6e378b": value}}

    def segs(*items, advanced=None):
        return plans({"segments": list(items), "advanced": advanced or {}})
    for bad in (plans(None), plans({"segments": []}), plans({"segments": [seg], "advanced": None}),
                plans({"segments": [seg]}),
                {"plans": {"absent": {"segments": [seg], "advanced": {}}}}, {"plans": []},
                segs(dict(seg, label="")), segs(dict(seg, label="x" * (qr.MAX_ENTRY + 1))), segs(seg, seg),
                segs(dict(seg, **{"class": 3})), segs(dict(seg, error="no")), segs(dict(seg, entrants="A")),
                segs(dict(seg, entrants={"group": ""})), segs(dict(seg, entrants={"group": "A", "top": 1})),
                segs(seg, dict(top, entrants={"top": 0, "of": ["Q1"]})),
                segs(seg, dict(top, entrants={"top": True, "of": ["Q1"]})),
                segs(seg, dict(top, entrants={"top": 2, "of": []})),
                segs(seg, dict(top, entrants={"top": 2, "of": ["Later"]})),
                segs(seg, dict(top, entrants={"top": 2, "of": ["SP"]})),
                segs(*[dict(seg, label=f"S{i}") for i in range(qr.MAX_SEGMENTS + 1)]),
                segs(seg, top, advanced={"Q1": ["A"]}), segs(seg, top, advanced={"SP": ["A", "A"]}),
                segs(seg, top, advanced={"SP": [""]}), segs(seg, top, advanced={"SP": "A"}),
                segs(seg, top, advanced={"SP": [f"E{i}" for i in range(qr.MAX_QUALI + 1)]}),
                {"picks": {"6e378b": {"Q1": {"A": [90000, "now"]}}}},
                {"picks": {"6e378b": {"Q1": {"A": [90000, float("inf")]}}}},
                {"picks": {"6e378b": {"Q1": {"A": [None, 1.0]}}}},
                {"picks": {"6e378b": {"Q1": {"A": [90000, 1.0, 2]}}}},
                {"picks": {"6e378b": {"Q1": {"A": [90000, True]}}}}):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(good, fh)
        _corrupt(path, **bad)
        assert qr.read(path) is None, f"a damaged plan or set time is no result: {str(bad)[:100]}"
    for given, advanced, cause in (
            (_plan(("x" * (qr.MAX_ENTRY + 1), "", "A")), None, "plan"),
            (_plan(*[(f"S{i}", "", "") for i in range(qr.MAX_SEGMENTS + 1)]), None, "plan"),
            (plan, {"SP": ["A", "A"]}, "advance list"),
            (plan, {"Q1": ["A"]}, "advance list")):
        try:
            qr.write(path, "6e378b", "Q1", ROWS, plan=given, advanced=advanced)
        except qr.Refused as exc:
            assert cause in str(exc), f"{cause!r} in {exc}"
        else:
            raise AssertionError(f"refused: {given!r} {advanced!r}")


def t_the_oldest_layout_takes_its_plan_along():
    path = _path()
    plan = _plan(("Q1", "", "A"), ("SP", "", "top 2 of Q1"))
    for p in range(qr.MAX_PICKS + 1):
        _write(path, f"pick{p}", "Q1", ROWS, plan=plan)
    kept = [p for p in range(qr.MAX_PICKS + 1) if "plan" in (qr.read(path, f"pick{p}") or {})]
    assert kept == list(range(1, qr.MAX_PICKS + 1)), f"the layout that makes room drops its plan too: {kept}"


def t_times_keep_the_moment_each_time_was_set():
    path = _path()
    _write(path, "good", "Q1", ROWS[:2], now=100.0)
    _write(path, "good", "Q2", [{"entry": "Grey Team", "best_ms": 91000}], now=200.0)
    assert qr.times(path, "good") == {"Q1": {"Red Bulls": (90100, 100.0), "Blue Cats": (90500, 100.0)},
                                      "Q2": {"Grey Team": (91000, 200.0)}}, \
        f"the ranking's tie data, per segment: {qr.times(path, 'good')}"
    assert qr.times(path, "other") == {} and qr.times(_path(), "good") == {}, "no layout, no times"


def t_an_advance_list_is_stored_with_the_layouts_plan():
    path = _path()
    plan = _plan(("Q1", "", ""), ("SP", "", "top 2 of Q1"))
    _write(path, "good", "Q1", ROWS, plan=plan)
    assert qr.set_advanced(path, "good", {"SP": ["Blue Cats", "Grey Team"]}) is True
    got = qr.read(path, "good")
    assert got["plan"]["advanced"] == {"SP": ["Blue Cats", "Grey Team"]}, got["plan"]
    assert [r["entry"] for r in got["rows"]][:2] == ["Blue Cats", "Grey Team"], \
        f"the confirmed list ranks the result: {got['rows']}"
    assert qr.read(path, "good")["segments"] == {"Q1": {r["entry"]: r["best_ms"] for r in ROWS}}, \
        "an advance list leaves the times alone"
    for pick, advanced in (("other", {"SP": ["Blue Cats"]}), ("good", {"Q1": ["Blue Cats"]}),
                           ("good", {"SP": ["Blue Cats", "Blue Cats"]})):
        try:
            qr.set_advanced(path, pick, advanced)
        except qr.Refused:
            continue
        raise AssertionError(f"a layout without a plan, a segment without an advance rule or a repeat is refused: "
                             f"{pick} {advanced}")
    assert qr.read(path, "good")["plan"]["advanced"] == {"SP": ["Blue Cats", "Grey Team"]}, "a refusal stores nothing"
    assert qr.set_advanced(path, "good", {}) is True and qr.read(path, "good")["plan"]["advanced"] == {}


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


def t_the_result_pages_follow_the_stored_plan():
    path = _path()
    assert qr.pages(path, "6e378b") == [], "no result: no pages"
    plan = _plan(("Q1", "", "A"), ("SP", "", "top 2 of Q1"))
    _write(path, "6e378b", "Q1", [{"entry": e, "best_ms": 90000 + i * 100} for i, e in enumerate("ABCD")],
           now=10.0, plan=plan)
    _write(path, "6e378b", "SP", [{"entry": "B", "best_ms": 89000}, {"entry": "A", "best_ms": 89500}],
           now=20.0, plan=plan)
    pages = qr.pages(path, "6e378b")
    assert [p["title"] for p in pages] == ["Q1", "SP", "Qualifying result"], pages
    assert [r["entry"] for r in pages[2]["rows"]] == ["B", "A", "C", "D"], pages[2]
    assert qr.pages(path, "other") == [], "another layout has no pages"


def t_the_result_pages_split_a_shared_q1_by_the_stored_classes():
    path = _path()
    plan = _plan(("Q1", "", ""), ("SP GT3", "GT3", "top 1 of Q1"), ("SP HY", "HY", "top 1 of Q1"))
    classes = {"A": "HY", "B": "HY", "C": "GT3", "D": "GT3"}
    for seg, rows in (("Q1", [("A", 85000), ("B", 85100), ("C", 95000), ("D", 95100)]),
                      ("SP GT3", [("C", 94000)]), ("SP HY", [("A", 84000)])):
        _write(path, "6e378b", seg, [{"entry": e, "best_ms": ms} for e, ms in rows], now=10.0, plan=plan,
               classes=classes)
    pages = qr.pages(path, "6e378b")
    assert [(p["title"], [r["entry"] for r in p["rows"]]) for p in pages if p["kind"] == "result"] == \
        [("GT3 · Qualifying result", ["C", "D"]), ("HY · Qualifying result", ["A", "B"])], \
        f"each class's result holds its own cars after a shared Q1: {pages}"


def t_a_result_without_a_plan_is_one_page_of_the_merged_ranking():
    path = _path()
    _write(path, "6e378b", "Q", ROWS, now=1.0)
    pages = qr.pages(path, "6e378b")
    assert [(p["title"], p["kind"]) for p in pages] == [("Qualifying result", "result")], pages
    assert [r["entry"] for r in pages[0]["rows"]] == [r["entry"] for r in ROWS], pages


def t_the_result_pages_stay_within_their_row_cap():
    path = _path()
    labels = [f"Q{i}" for i in range(1, qr.MAX_SEGMENTS)]
    plan = _plan(*[(label, "", "") for label in labels], ("SP", "", "top 99 of " + ", ".join(labels)))
    for n, label in enumerate(labels):
        rows = [{"entry": f"{label}-{i}", "best_ms": 90000 + i} for i in range(10)]
        _write(path, "6e378b", label, rows, now=float(n), plan=plan)
    finalists = [{"entry": f"{label}-{i}", "best_ms": 89000 + i} for label in labels for i in range(5)]
    _write(path, "6e378b", "SP", finalists, now=99.0, plan=plan)
    pages = qr.pages(path, "6e378b")
    assert sum(len(p["rows"]) for p in pages) <= qr.MAX_PAGE_ROWS, "the pages hold at most MAX_PAGE_ROWS rows"
    assert pages[-1]["kind"] == "result" and len(pages[-1]["rows"]) == 190, \
        "the cap drops segment pages, never the result"


def t_each_time_keeps_the_driver_who_set_it():
    path = _path()
    plan = _plan(("Q1", "", ""), ("SP", "", "top 2 of Q1"))
    _write(path, "6e378b", "Q1", [{"entry": "A", "best_ms": 90000, "driver": "Ann"},
                                  {"entry": "B", "best_ms": 90100, "driver": "Bob"},
                                  {"entry": "C", "best_ms": None, "driver": "Cid"}], now=10.0, plan=plan)
    _write(path, "6e378b", "SP", [{"entry": "B", "best_ms": 89000, "driver": "Ben"},
                                  {"entry": "A", "best_ms": 89500, "driver": "Ann"}], now=20.0, plan=plan)
    pages = {p["title"]: {r["entry"]: r.get("driver") for r in p["rows"]} for p in qr.pages(path, "6e378b")}
    assert pages["Q1"] == {"A": "Ann", "B": "Bob", "C": None}, \
        f"a segment page names the driver of that segment's time, none without a time: {pages}"
    assert pages["SP"] == {"B": "Ben", "A": "Ann"}, f"the Super Pole names its own drivers: {pages}"
    assert pages["Qualifying result"] == {"B": "Ben", "A": "Ann", "C": None}, \
        f"the result names the driver of the time that placed the car: {pages}"
    _write(path, "6e378b", "SP", [{"entry": "B", "best_ms": 89000, "driver": "Renamed"}], now=30.0, plan=plan)
    assert {r["entry"]: r["driver"] for r in qr.pages(path, "6e378b")[1]["rows"]}["B"] == "Renamed", \
        "a driver renamed on the desk renames the stored time"
    _write(path, "6e378b", "Q1", [{"entry": "A", "best_ms": 90000}], now=40.0, plan=plan)
    assert {r["entry"]: r.get("driver") for r in qr.pages(path, "6e378b")[0]["rows"]}["A"] == "Ann", \
        "a row without a driver keeps the stored one"


def t_a_time_stored_without_a_driver_still_reads():
    path = _path()
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "pick": "6e378b", "segment": "Q", "at": 1.0,
                   "picks": {"6e378b": {"Q": {"A": [90000, 1.0], "B": 90500}}}}, fh)
    assert [(r["entry"], r.get("driver")) for r in qr.pages(path, "6e378b")[0]["rows"]] == [("A", None), ("B", None)], \
        "a result from before the drivers reads with no driver"
    for bad in ([90000, 1.0, ""], [90000, 1.0, 7], [90000, 1.0, "x" * (qr.MAX_DRIVER + 1)], [90000, None, "Ann"]):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"v": 1, "pick": "6e378b", "segment": "Q", "at": 1.0, "picks": {"6e378b": {"Q": {"A": bad}}}}, fh)
        assert qr.read(path) is None, f"a damaged driver is no result: {bad}"
    long = "L" * (qr.MAX_DRIVER + 5)
    _write(path, "6e378b", "Q", [{"entry": "A", "best_ms": 90000, "driver": long}], now=2.0)
    assert qr.pages(path, "6e378b")[0]["rows"][0]["driver"] == long[:qr.MAX_DRIVER], "a longer name is cut"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
