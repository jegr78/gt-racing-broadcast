#!/usr/bin/env python3
"""The qualifying segment plan (src/scripts/quali_plan.py, #1512).
Run: python3 tests/test_quali_plan.py"""
import os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import quali_plan as qp  # noqa: E402

ROSTER = {
    "Alpha #1": {"carClass": "GT3", "qualiGroup": "A"},
    "Bravo #2": {"carClass": "GT3", "qualiGroup": "B"},
    "Charlie #3": {"carClass": "Hyper", "qualiGroup": "a "},
    "Delta #4": {"carClass": "Hyper", "qualiGroup": "B"},
}


def _rows(*labels):
    return [("", "", label, line) for line, label in enumerate(labels, 2)]


def t_entrants_text_parses_to_a_group_or_an_advance_rule():
    assert qp.parse_entrants("") is None and qp.parse_entrants("  ") is None and qp.parse_entrants(None) is None
    assert qp.parse_entrants(" A ") == {"group": "A"}
    assert qp.parse_entrants("Group  North") == {"group": "Group North"}
    assert qp.parse_entrants("top 7 of Q1 A, Q1 B") == {"top": 7, "of": ["Q1 A", "Q1 B"]}
    assert qp.parse_entrants("TOP 3 OF Q2") == {"top": 3, "of": ["Q2"]}
    assert qp.parse_entrants("Top 99 of Q1,  Q1  B ,") == {"top": 99, "of": ["Q1", "Q1 B"]}
    assert qp.parse_entrants("Topaz") == {"group": "Topaz"}, "a group name starting with top stays a group"


def t_a_broken_advance_rule_says_how_to_write_it():
    for bad in ("top 0 of Q1", "top 100 of Q1", "top seven of Q1", "top 7 Q1", "top 7 of", "top 7 of , ,"):
        try:
            qp.parse_entrants(bad)
        except ValueError as exc:
            assert str(exc) and "top" in str(exc), f"{bad!r}: {exc}"
        else:
            raise AssertionError(f"{bad!r} must be refused")


def t_build_keeps_sheet_order_and_skips_rows_without_a_label():
    rows = [("u", "S", "Q1 A", 2), ("", "", "", 3), ("u", "S", "Q1 B", 4), ("u", "S", "SP", 5)]
    plan = {2: {"class": "", "entrants": "A"}, 4: {"class": "", "entrants": "B"},
            5: {"class": "GT3", "entrants": "top 7 of Q1 A, Q1 B"}}
    segs = qp.build(rows, plan)
    assert [(s["label"], s["line"], s["class"], s["entrants"], s["error"]) for s in segs] == [
        ("Q1 A", 2, "", {"group": "A"}, None),
        ("Q1 B", 4, "", {"group": "B"}, None),
        ("SP", 5, "GT3", {"top": 7, "of": ["Q1 A", "Q1 B"]}, None)], segs
    assert qp.has_plan(segs)


def t_an_advance_rule_names_only_earlier_segments():
    segs = qp.build(_rows("Q1", "SP", "Q3"), {3: {"entrants": "top 5 of Q3"}, 4: {"entrants": "top 3 of SP, Q9"}})
    assert segs[1]["error"] and "Q3" in segs[1]["error"], f"a later segment cannot feed SP: {segs[1]}"
    assert segs[2]["error"] and "Q9" in segs[2]["error"], f"an unknown segment cannot feed Q3: {segs[2]}"
    self_ref = qp.build(_rows("Q1"), {2: {"entrants": "top 5 of Q1"}})
    assert self_ref[0]["error"], "a segment cannot feed itself"


def t_a_label_used_twice_keeps_the_first_row():
    segs = qp.build(_rows("Q1", "Q1"), {})
    assert segs[0]["error"] is None and segs[1]["error"] and "Q1" in segs[1]["error"], segs


def t_a_broken_entrants_cell_is_an_error_of_its_row():
    segs = qp.build(_rows("Q1"), {2: {"entrants": "top x of Q0"}})
    assert segs[0]["error"] and segs[0]["entrants"] is None, segs
    assert qp.has_plan(segs), "a broken rule is still a plan, never every team"
    assert qp.entrants(segs[0], ROSTER) == [], "a broken segment admits nobody"


def t_without_plan_columns_there_is_no_plan():
    assert not qp.has_plan(qp.build(_rows("Q1", "Q2"), {}))
    assert not qp.has_plan(qp.build(_rows("Q1"), {2: {"class": "", "entrants": ""}}))
    assert not qp.has_plan([])


def t_entrants_follow_the_rule_and_the_class():
    segs = qp.build(_rows("Q1", "Q1 A", "SP", "SP GT3"),
                    {3: {"entrants": "a"}, 4: {"entrants": "top 2 of Q1"},
                     5: {"class": "gt3", "entrants": "top 2 of Q1"}})
    q1, q1a, sp, spg = segs
    assert qp.entrants(q1, ROSTER) == list(ROSTER), "no rule: every team"
    assert qp.entrants(q1a, ROSTER) == ["Alpha #1", "Charlie #3"], "the group, case and spaces ignored"
    assert qp.entrants(sp, ROSTER) == [], "nobody advanced yet"
    assert qp.entrants(sp, ROSTER, advanced=lambda _l: None) == []
    seen = []

    def adv(label):
        seen.append(label)
        return ["Delta #4", "Alpha #1", "Ghost #9"]
    assert qp.entrants(sp, ROSTER, advanced=adv) == ["Alpha #1", "Delta #4"], \
        "the confirmed list in roster order, only roster entries"
    assert seen == ["SP"], f"the hook is asked for the segment's own label: {seen}"
    assert qp.entrants(spg, ROSTER, advanced=adv) == ["Alpha #1"], "the class narrows the advance list"
    cls_only = qp.build(_rows("Q1 H"), {2: {"class": "HYPER"}})[0]
    assert qp.entrants(cls_only, ROSTER) == ["Charlie #3", "Delta #4"]


def t_segments_for_lists_an_entrys_segments_per_class():
    segs = qp.build(_rows("Q1 GT3", "Q1 Hyper", "SP GT3", "SP Hyper"),
                    {2: {"class": "GT3"}, 3: {"class": "Hyper"},
                     4: {"class": "GT3", "entrants": "top 1 of Q1 GT3"},
                     5: {"class": "Hyper", "entrants": "top 1 of Q1 Hyper"}})
    assert qp.segments_for("Alpha #1", segs, ROSTER) == ["Q1 GT3"]
    assert qp.segments_for("Delta #4", segs, ROSTER) == ["Q1 Hyper"]
    adv = {"SP GT3": ["Bravo #2"], "SP Hyper": ["Delta #4"]}.get
    assert qp.segments_for("Bravo #2", segs, ROSTER, adv) == ["Q1 GT3", "SP GT3"]
    assert qp.segments_for("Charlie #3", segs, ROSTER, adv) == ["Q1 Hyper"]
    assert qp.segments_for("Nobody", segs, ROSTER, adv) == []


def t_labels_keep_the_sheet_spelling_and_rules_match_them_loosely():
    segs = qp.build([("", "", " Q1  A ", 2), ("", "", "SP", 3)], {3: {"entrants": "top 3 of q1 a"}})
    assert segs[0]["label"] == "Q1  A", "the label stays as the relay lists it, only trimmed"
    assert segs[1]["error"] is None, f"the rule finds Q1  A whatever its case and spacing: {segs[1]}"


def t_two_groups_and_a_super_pole():
    segs = qp.build(_rows("Q1 A", "Q1 B", "SP"),
                    {2: {"entrants": "A"}, 3: {"entrants": "B"}, 4: {"entrants": "top 7 of Q1 A, Q1 B"}})
    assert qp.segments_for("Bravo #2", segs, ROSTER) == ["Q1 B"]
    assert qp.segments_for("Charlie #3", segs, ROSTER) == ["Q1 A"]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("t_") and callable(v)]
    for fn in fns:
        fn()
        print("ok", fn.__name__)
    print(f"{len(fns)} passed")
