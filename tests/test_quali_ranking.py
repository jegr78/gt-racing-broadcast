#!/usr/bin/env python3
"""The knockout ranking of a qualifying segment plan (#1513).
Run: python3 tests/test_quali_ranking.py"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import quali_plan  # noqa: E402
import quali_ranking as qk  # noqa: E402


def _plan(*rows):
    """quali_plan.build over (label, class, entrants) rows."""
    sched = [("u", "n", label, i + 2) for i, (label, _c, _e) in enumerate(rows)]
    cells = {i + 2: {"class": c, "entrants": e} for i, (_l, c, e) in enumerate(rows)}
    return quali_plan.build(sched, cells)


def _order(plan, times, advanced=None):
    return [r["entry"] for r in qk.rank(plan, times, advanced)]


def _teams(prefix, n):
    return [f"{prefix}{i:02}" for i in range(1, n + 1)]


def _timed(entries, base=90000, step=100):
    """{entry: (ms, None)}, the first entry fastest."""
    return {e: (base + i * step, None) for i, e in enumerate(entries)}


T14 = _teams("T", 14)
SP14 = _plan(("Q1", "", "A"), ("SP", "", "top 7 of Q1"))


def t_fourteen_teams_and_a_super_pole_of_seven():
    q1 = _timed(T14)
    assert _order(SP14, {"Q1": q1}) == T14, "before the Super Pole runs, the Q1 order is the grid"
    sp = _timed(list(reversed(T14[:7])), base=89000)
    sp["T08"] = (80000, None)
    rows = qk.rank(SP14, {"Q1": q1, "SP": sp})
    expect = list(reversed(T14[:7])) + T14[7:]
    assert [r["entry"] for r in rows] == expect, \
        f"the Super Pole orders places 1 to 7, Q1 fixes 8 to 14, a time of a team out in Q1 does not count: {rows}"
    assert rows[0] == {"entry": "T07", "best_ms": 89000, "segment": "SP", "stage": 2}, rows[0]
    assert rows[7] == {"entry": "T08", "best_ms": 90700, "segment": "Q1", "stage": 1}, \
        f"a Q1 knockout keeps its Q1 time: {rows[7]}"


def t_two_q1_groups_combine_by_time_and_feed_the_super_pole():
    a, b = _teams("A", 14), _teams("B", 14)
    plan = _plan(("Q1 A", "", "A"), ("Q1 B", "", "B"), ("SP", "", "top 7 of Q1 A, Q1 B"))
    times = {"Q1 A": {e: (90200 + 200 * i, None) for i, e in enumerate(a)},
             "Q1 B": {e: (90300 + 200 * i, None) for i, e in enumerate(b)}}
    combined = [x for pair in zip(a, b, strict=True) for x in pair]
    assert qk.proposal(plan[2], plan, times) == combined[:7], "the proposal is the top 7 of both groups combined"
    finalists = combined[:7]
    times["SP"] = _timed(list(reversed(finalists)), base=89000)
    assert _order(plan, times) == list(reversed(finalists)) + combined[7:], \
        "places 8 to 28 come from the combined Q1 times"


def t_f1_style_knockouts_over_three_stages():
    f = _teams("F", 20)
    plan = _plan(("Q1", "", ""), ("Q2", "", "top 15 of Q1"), ("Q3", "", "top 10 of Q2"))
    q2_order = list(reversed(f[:15]))
    times = {"Q1": _timed(f), "Q2": _timed(q2_order, base=89500), "Q3": _timed(q2_order[:10][::-1], base=89000)}
    expect = q2_order[:10][::-1] + q2_order[10:] + f[15:]
    assert _order(plan, times) == expect, \
        "Q3 orders 1 to 10, Q2 orders 11 to 15, Q1 orders 16 to 20"
    assert [r["stage"] for r in qk.rank(plan, times)] == [3] * 10 + [2] * 5 + [1] * 5


def t_a_finalist_without_a_time_ranks_last_of_the_finalists():
    q1 = _timed(T14)
    sp = _timed([e for e in reversed(T14[:7]) if e != "T03"], base=89000)
    rows = qk.rank(SP14, {"Q1": q1, "SP": sp})
    assert [r["entry"] for r in rows][:8] == ["T07", "T06", "T05", "T04", "T02", "T01", "T03", "T08"], \
        f"a finalist without a time is last of the finalists, ahead of every Q1 knockout: {rows}"
    assert rows[6] == {"entry": "T03", "best_ms": None, "segment": None, "stage": 2}, rows[6]
    sp = _timed(["T07", "T06", "T04", "T03", "T01"], base=89000)
    sp["T02"] = (None, None)
    assert _order(SP14, {"Q1": q1, "SP": sp})[:8] == ["T07", "T06", "T04", "T03", "T01", "T02", "T05", "T08"], \
        "several finalists without a time keep their Q1 order"


def t_each_class_ranks_within_its_own_segments():
    g, h = _teams("G", 4), _teams("H", 4)
    plan = _plan(("Q1 GT3", "GT3", ""), ("Q1 HY", "Hypercar", ""),
                 ("SP GT3", "GT3", "top 2 of Q1 GT3"), ("SP HY", "Hypercar", "top 2 of Q1 HY"))
    times = {"Q1 GT3": _timed(g, base=95000), "Q1 HY": _timed(h, base=85000),
             "SP GT3": _timed(["G02", "G01"], base=94000), "SP HY": _timed(["H02", "H01"], base=84000)}
    assert _order(plan, times) == ["G02", "G01", "G03", "G04", "H02", "H01", "H03", "H04"], \
        "each class ranks within itself, the classes in the order of their first segment"
    flipped = _plan(("Q1 HY", "Hypercar", ""), ("Q1 GT3", "GT3", ""),
                    ("SP GT3", "GT3", "top 2 of Q1 GT3"), ("SP HY", "Hypercar", "top 2 of Q1 HY"))
    assert _order(flipped, times)[:4] == ["H02", "H01", "H03", "H04"], \
        "the league orders the classes by the row order of their first segment"


def t_class_super_poles_after_a_shared_q1_rank_each_class():
    g, h = _teams("G", 4), _teams("H", 4)
    plan = _plan(("Q1", "", ""), ("SP GT3", "GT3", "top 2 of Q1"), ("SP HY", "Hypercar", "top 2 of Q1"))
    classes = {**{e: "GT3" for e in g}, **{e: "hypercar" for e in h}}
    times = {"Q1": {**_timed(h, base=85000), **_timed(g, base=95000)}}
    assert qk.proposal(plan[1], plan, times, classes=classes) == ["G01", "G02"], \
        "a class Super Pole proposes the top of its own class only"
    assert qk.proposal(plan[2], plan, times, classes=classes) == ["H01", "H02"], \
        "the class compares in any case"
    times["SP GT3"] = _timed(["G02", "G01"], base=94000)
    times["SP HY"] = _timed(["H02", "H01"], base=84000)
    rows = qk.rank(plan, times, classes=classes)
    assert [r["entry"] for r in rows] == ["G02", "G01", "G03", "G04", "H02", "H01", "H03", "H04"], \
        f"each class's Super Pole orders its top, the shared Q1 the rest of the class: {rows}"
    assert [r["stage"] for r in rows] == [2, 2, 1, 1, 2, 2, 1, 1], rows


def t_a_time_in_a_segment_the_car_did_not_reach_still_places_it():
    times = {"Q1": _timed(T14[1:]), "SP": {"T01": (80000, None)}}
    rows = qk.rank(SP14, times, {"SP": T14[1:8]})
    assert rows[-1] == {"entry": "T01", "best_ms": 80000, "segment": "SP", "stage": None}, \
        f"a car withdrawn after it drove follows the plan with its best time: {rows}"


def t_equal_times_the_one_set_first_wins():
    plan = _plan(("Q1", "", "A"), ("SP", "", "top 1 of Q1"))
    times = {"Q1": {"Alpha": (90000, 200.0), "Bravo": (90000, 100.0), "Charlie": (90500, 50.0)}}
    assert _order(plan, times) == ["Bravo", "Alpha", "Charlie"], "equal times: the time set first wins"
    assert qk.proposal(plan[1], plan, times) == ["Bravo"], "the proposal cuts a tie the same way"
    times = {"Q1": {"Bravo": (90000, None), "Alpha": (90000, None)}}
    assert _order(plan, times) == ["Alpha", "Bravo"], "without set times a tie falls back to the entry name"
    assert qk.tie_key(90000, 100.0, "Z") < qk.tie_key(90000, 200.0, "A") < qk.tie_key(90001, 1.0, "A")


def t_a_confirmed_advance_list_replaces_the_proposal():
    q1 = _timed(T14)
    sp = {"T08": (89000, None), "T01": (89500, None)}
    advanced = {"SP": ["T01", "T08"]}
    assert _order(SP14, {"Q1": q1, "SP": sp}, advanced)[:3] == ["T08", "T01", "T02"], \
        "Race Control's list decides who reached the Super Pole"


def t_labels_match_in_any_case_and_renamed_segments_keep_their_cars():
    plan = _plan(("q1", "", "A"), ("SP", "", "top 1 of Q1"))
    times = {"Q1": {"A": (91000, None), "B": (90000, None)}, "SP": {"B": (95000, None)},
             "Old": {"C": (80000, None)}}
    rows = qk.rank(plan, times)
    assert [r["entry"] for r in rows] == ["B", "A", "C"], \
        f"a stored key matches its label in any case; a car only under an unplanned key follows the plan: {rows}"
    assert rows[2] == {"entry": "C", "best_ms": 80000, "segment": "Old", "stage": None}, rows[2]


def t_a_broken_segment_ranks_nobody():
    plan = _plan(("Q1", "", "A"), ("SP", "", "top x of Q1"))
    assert plan[1]["error"], "the rule is broken"
    times = {"Q1": {"A": (91000, None), "B": (90000, None)}, "SP": {"A": (80000, None)}}
    assert _order(plan, times) == ["B", "A"], "a broken segment's times decide nothing"


def _titles(pages):
    return [p["title"] for p in pages]


def _page_rows(page):
    return [(r["pos"], r["entry"], r["best_ms"], r["gap_ms"]) for r in page["rows"]]


def t_result_pages_of_q1_and_a_super_pole():
    q1 = _timed(T14)
    sp = _timed(list(reversed(T14[:7])), base=91000)   # a slower track than in Q1
    pages = qk.pages(SP14, {"Q1": q1, "SP": sp})
    assert _titles(pages) == ["Q1", "SP", "Qualifying result"], _titles(pages)
    assert [p["kind"] for p in pages] == ["segment", "segment", "result"], pages
    assert _page_rows(pages[0])[:2] == [(1, "T01", 90000, 0), (2, "T02", 90100, 100)], \
        f"a segment page ranks its own times with the gap to its P1: {pages[0]['rows'][:2]}"
    assert [r["entry"] for r in pages[1]["rows"]] == list(reversed(T14[:7])), "the Super Pole page holds its finalists"
    final = pages[2]["rows"]
    assert [r["entry"] for r in final] == list(reversed(T14[:7])) + T14[7:], "the result page is the knockout ranking"
    assert final[0]["gap_ms"] == 0 and final[6]["gap_ms"] == 600, final[:7]
    assert final[7]["best_ms"] == 90700 and final[7]["gap_ms"] is None, \
        f"a Q1 time faster than the Super Pole's P1 shows no gap: {final[7]}"


def t_the_result_page_counts_each_gap_within_its_own_stage():
    q1 = _timed(T14)
    sp = _timed(list(reversed(T14[:7])), base=89000)
    final = qk.pages(SP14, {"Q1": q1, "SP": sp, "Old": {"X": (80000, None)}})[-1]["rows"]
    assert [r["gap_ms"] for r in final[:9]] == [0, 100, 200, 300, 400, 500, 600, None, 100], \
        f"the Super Pole counts from its P1, the Q1 knockouts from the best of them, who shows none: {final[:9]}"
    assert final[-1]["entry"] == "X" and final[-1]["gap_ms"] is None, \
        f"a car the plan did not place shows no gap: {final[-1]}"


def t_result_pages_of_two_q1_groups_and_a_super_pole():
    a, b = _teams("A", 14), _teams("B", 14)
    plan = _plan(("Q1 A", "", "A"), ("Q1 B", "", "B"), ("Super Pole", "", "top 7 of Q1 A, Q1 B"))
    times = {"Q1 A": {e: (90200 + 200 * i, None) for i, e in enumerate(a)},
             "Q1 B": {e: (90300 + 200 * i, None) for i, e in enumerate(b)}}
    combined = [x for pair in zip(a, b, strict=True) for x in pair]
    times["Super Pole"] = _timed(list(reversed(combined[:7])), base=89000)
    pages = qk.pages(plan, times)
    assert _titles(pages) == ["Q1 A", "Q1 B", "Q1 A + Q1 B", "Super Pole", "Qualifying result"], _titles(pages)
    assert [p["kind"] for p in pages] == ["segment", "segment", "stage", "segment", "result"], pages
    assert [r["entry"] for r in pages[2]["rows"]] == combined, "the combined page ranks both groups by time"
    assert pages[2]["rows"][1]["gap_ms"] == 100, pages[2]["rows"][:2]
    assert len(pages[4]["rows"]) == 28, "the result page holds the whole field"


def t_result_pages_follow_the_class_order_with_class_titles():
    g, h = _teams("G", 4), _teams("H", 4)
    plan = _plan(("Q1 HY", "Hypercar", ""), ("Q1 GT3", "GT3", ""),
                 ("SP GT3", "GT3", "top 2 of Q1 GT3"), ("SP HY", "Hypercar", "top 2 of Q1 HY"))
    times = {"Q1 GT3": _timed(g, base=95000), "Q1 HY": _timed(h, base=85000),
             "SP GT3": _timed(["G02", "G01"], base=94000), "SP HY": _timed(["H02", "H01"], base=84000)}
    pages = qk.pages(plan, times)
    assert _titles(pages) == ["Hypercar · Q1 HY", "Hypercar · SP HY", "Hypercar · Qualifying result",
                              "GT3 · Q1 GT3", "GT3 · SP GT3", "GT3 · Qualifying result"], _titles(pages)
    assert [r["entry"] for r in pages[2]["rows"]] == ["H02", "H01", "H03", "H04"], "each class has its own result"
    assert [p["class"] for p in pages] == ["Hypercar"] * 3 + ["GT3"] * 3, pages


def t_result_pages_of_class_super_poles_after_a_shared_q1():
    g, h = _teams("G", 3), _teams("H", 3)
    plan = _plan(("Q1", "", ""), ("SP GT3", "GT3", "top 2 of Q1"), ("SP HY", "HY", "top 2 of Q1"))
    times = {"Q1": dict(_timed(h, base=85000), **_timed(g, base=95000)),
             "SP GT3": _timed(["G02", "G01"], base=94000), "SP HY": _timed(["H02", "H01"], base=84000)}
    classes = dict({e: "GT3" for e in g}, **{e: "HY" for e in h})
    pages = qk.pages(plan, times, classes=classes)
    assert _titles(pages) == ["Q1", "GT3 · SP GT3", "GT3 · Qualifying result", "HY · SP HY",
                              "HY · Qualifying result"], _titles(pages)
    assert [r["entry"] for r in pages[2]["rows"]] == ["G02", "G01", "G03"], \
        f"the GT3 result holds only GT3 cars, its Super Pole first: {pages[2]['rows']}"
    assert [r["entry"] for r in pages[4]["rows"]] == ["H02", "H01", "H03"], pages[4]["rows"]
    assert [r["entry"] for r in pages[0]["rows"]] == h + g, "the shared Q1 page holds the whole field"


def t_a_segment_without_times_has_no_page():
    pages = qk.pages(SP14, {"Q1": _timed(T14)})
    assert _titles(pages) == ["Q1", "Qualifying result"], f"the Super Pole has not run yet: {_titles(pages)}"


def t_a_team_without_a_time_closes_its_page_without_a_gap():
    times = {"Q1": dict(_timed(["A", "B"]), C=(None, None))}
    rows = qk.pages(_plan(("Q1", "", "")), times)[0]["rows"]
    assert _page_rows({"rows": rows}) == [(1, "A", 90000, 0), (2, "B", 90100, 100), (3, "C", None, None)], rows


def t_a_result_without_a_plan_is_one_page():
    page = qk.result_page([{"entry": "B", "best_ms": 90000}, {"entry": "A", "best_ms": 90250},
                           {"entry": "C", "best_ms": None}])
    assert page["title"] == "Qualifying result" and page["kind"] == "result", page
    assert _page_rows(page) == [(1, "B", 90000, 0), (2, "A", 90250, 250), (3, "C", None, None)], page


def t_untimed_finalists_read_the_same_order_on_every_page():
    q1 = _timed(list(reversed(T14)))                    # T14 fastest: names and places disagree
    sp = {"T05": (89000, None)}
    advanced = {"SP": ["T03", "T05", "T07"]}
    pages = qk.pages(SP14, {"Q1": q1, "SP": sp}, advanced)
    sp_page, final = pages[1]["rows"], pages[2]["rows"]
    assert [r["entry"] for r in sp_page] == ["T05", "T07", "T03"], \
        f"finalists without a time follow by their Q1 place, as on the grid: {sp_page}"
    assert [r["entry"] for r in final[:3]] == ["T05", "T07", "T03"], final[:3]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
