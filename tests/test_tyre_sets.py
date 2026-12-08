"""Unit checks for src/scripts/tyre_sets.py: each team's tyre sets per compound (#1476)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src", "scripts"))
import tyre_sets as ts  # noqa: E402


def _row(entry, log=(), distance=100.0):
    return {"entry": entry, "tyre_log": list(log), "distance_m": distance}


def _ledger(*rows, compounds=None, restart_new=True, counting=True, ledger=None):
    led = ledger or ts.Ledger()
    led.observe(list(rows), counting, compounds or {}, restart_new)
    return led


def t_the_start_set_counts_under_the_compound_on_the_desk():
    led = _ledger(_row("A"), _row("B"), compounds={"A": "RM"})
    assert led.summary("A") == {"sets": {"RM": 1}, "text": "RM 1", "pending": []}, led.summary("A")
    b = led.summary("B")
    assert b["sets"] == {} and b["pending"] == [{"index": 0, "kind": "start", "code": None}], \
        f"a start without a compound counts nothing until Race Control sets one: {b}"
    led.set_compound("B", "RS")
    assert led.summary("B")["text"] == "RS 1", led.summary("B")


def t_no_set_before_the_race_counts_or_for_a_car_without_distance():
    led = _ledger(_row("A"), compounds={"A": "RM"}, counting=False)
    led.observe([_row("B", distance=None)], True, {"B": "RM"}, True)
    assert led.summary("A")["sets"] == {} and led.summary("B")["sets"] == {}, \
        "the grid and a car that never counted carry no set"


def t_an_unconfirmed_stop_counts_nothing_until_race_control_decides():
    led = _ledger(_row("A"), compounds={"A": "RM"})
    led.observe([_row("A", ["box"])], True, {"A": "RM"}, True)
    s = led.summary("A")
    assert s["sets"] == {"RM": 1} and s["pending"] == [{"index": 1, "kind": "stop", "code": None}], \
        f"a detected stop waits for Race Control: {s}"
    led.set_compound("A", "RH")
    assert led.summary("A") == {"sets": {"RM": 1, "RH": 1}, "text": "RM 1 · RH 1", "pending": []}, \
        "entering the compound after the stop confirms a tyre change"


def t_a_stop_without_a_tyre_change_counts_nothing_and_rs_to_rs_counts_one():
    led = _ledger(_row("A"), compounds={"A": "RS"})
    led.observe([_row("A", ["box", "box"])], True, {"A": "RS"}, True)
    led.decide("A", 1, False)
    led.decide("A", 2, True, "RS")
    s = led.summary("A")
    assert s["sets"] == {"RS": 2} and s["pending"] == [], f"no change counts nothing, RS to RS one set: {s}"
    for bad in ((0, False, None), (2, True, "XX"), (7, False, None)):
        try:
            led.decide("A", *bad)
        except ValueError:
            continue
        raise AssertionError(f"decide{bad} is refused")


def t_a_lobby_change_counts_a_set_of_the_compound_confirmed_there():
    led = _ledger(_row("A"), compounds={"A": "RM"})
    led.observe([_row("A", ["change"])], True, {"A": "RM"}, True)
    assert led.summary("A")["sets"] == {"RM": 2}, "the new lobby's fresh tyres are one more set"
    led.set_compound("A", "RH")
    assert led.summary("A")["sets"] == {"RM": 1, "RH": 1}, \
        "the compound Race Control enters for the new driver relabels that set"


def t_a_dc_uses_up_the_set_and_its_rejoin_gets_the_compound_entered_meanwhile():
    led = _ledger(_row("A"), compounds={"A": "RH"})
    led.observe([_row("A")], True, {"A": "RH"}, True, dc={"A"})
    led.set_compound("A", "RM")
    assert led.summary("A")["text"] == "RH 1", \
        f"a compound entered during the DC leaves the used set alone: {led.summary('A')}"
    led.observe([_row("A", ["change"])], True, {"A": "RM"}, True)
    assert led.summary("A")["sets"] == {"RH": 1, "RM": 1}, \
        f"the rejoin is a new set under the compound entered meanwhile: {led.summary('A')}"
    led.set_compound("A", "RS")
    assert led.summary("A")["sets"] == {"RH": 1, "RS": 1}, "back in the race, an entry names the set on the car"


def t_a_box_stop_that_turns_out_to_be_the_change_is_one_set():
    led = _ledger(_row("A"), compounds={"A": "RM"})
    led.observe([_row("A", ["box"])], True, {"A": "RM"}, True)
    led.observe([_row("A", ["change"])], True, {"A": "RM"}, True)
    s = led.summary("A")
    assert s["sets"] == {"RM": 2} and s["pending"] == [], f"the change's stop is the lobby set only: {s}"


def t_a_restart_counts_a_new_set_or_none_by_the_switch():
    led = _ledger(_row("A"), _row("B"), compounds={"A": "RM", "B": "RH"})
    led.observe([_row("A", ["restart"])], True, {"A": "RM"}, True)
    led.observe([_row("B", ["restart"])], True, {"B": "RH"}, False)
    assert led.summary("A")["sets"] == {"RM": 2}, "new set: one more"
    assert led.summary("B")["sets"] == {"RH": 1}, "same set: none"


def t_the_ledger_survives_a_rebuilt_race_without_counting_again():
    led = _ledger(_row("A"), compounds={"A": "RM"})
    led.observe([_row("A", ["box"])], True, {"A": "RM"}, True)
    again = ts.Ledger(led.doc())
    again.observe([_row("A", [])], True, {"A": "RM"}, True)
    again.observe([_row("A", ["box"])], True, {"A": "RM"}, True)
    s = again.summary("A")
    assert [p["kind"] for p in s["pending"]] == ["stop", "stop"] and s["sets"] == {"RM": 1}, \
        f"a restored ledger keeps its sets and counts only stops after the restore: {s}"


def t_an_older_set_without_a_compound_is_named_by_its_index():
    led = _ledger(_row("A"))
    _ledger(_row("A", ["change"]), ledger=led)
    led.set_compound("A", "RM")
    assert led.summary("A")["pending"] == [{"index": 0, "kind": "start", "code": None}], \
        "the desk compound names the newest set only"
    led.decide("A", 0, True, "RS")
    assert led.summary("A") == {"sets": {"RS": 1, "RM": 1}, "text": "RS 1 · RM 1", "pending": []}, led.summary("A")
    for bad in ((0, False, None), (0, True, "XX"), (2, True, "RM"), ("0", True, "RM")):
        try:
            led.decide("A", *bad)
        except ValueError:
            continue
        raise AssertionError(f"refused: {bad}")


def t_a_compound_edit_after_no_change_names_the_set_on_the_car():
    led = _ledger(_row("A"), compounds={"A": "RM"})
    _ledger(_row("A", ["box"]), ledger=led)
    led.decide("A", 1, False)
    led.set_compound("A", "RH")
    assert led.summary("A") == {"sets": {"RH": 1}, "text": "RH 1", "pending": []}, \
        f"no change stays no change, the edit corrects the set on the car: {led.summary('A')}"


def t_the_restart_switch_is_asked_only_for_a_restart():
    asked = []

    def switch():
        asked.append(1)
        return False
    led = _ledger(_row("A"), compounds={"A": "RM"})
    _ledger(_row("A", ["box"]), ledger=led, restart_new=switch)
    assert not asked, "no restart, no question"
    _ledger(_row("A", ["box", "restart"]), ledger=led, restart_new=switch)
    assert asked == [1] and led.summary("A")["sets"] == {"RM": 1}, (asked, led.summary("A"))


def t_a_malformed_doc_is_skipped():
    doc = {"entries": {"A": [{"kind": "start", "code": "RM", "change": None},
                             {"kind": "bogus", "code": "RM"}, {"kind": "stop", "code": "ZZ", "change": True},
                             "x"],
                       "": [{"kind": "start", "code": "RM"}], "B": "nope"}}
    led = ts.Ledger(doc)
    assert led.summary("A")["sets"] == {"RM": 1} and led.entries() == ["A"], led.doc()


def t_text_follows_the_compound_order():
    led = _ledger(_row("A"), compounds={"A": "W"})
    led.observe([_row("A", ["box", "box"])], True, {"A": "W"}, True)
    led.decide("A", 1, True, "RH")
    led.decide("A", 2, True, "RS")
    assert led.summary("A")["text"] == "RS 1 · RH 1 · W 1", led.summary("A")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
