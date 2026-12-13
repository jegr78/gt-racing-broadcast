#!/usr/bin/env python3
"""Race Control's GO countdowns (#1436). Run: python3 tests/test_go_countdown.py"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import go_countdown as gc  # noqa: E402


def _grid(sent=None, key=(1, 0)):
    sent = sent or {}
    cars = [("A", "GT3", 0.0), ("B", "GT3", 4.0), ("X", "GT4", 6.0), ("C", "GT3", 9.5), ("Y", "GT4", 8.0)]
    return {"key": list(key), "cars": [{"entry": n, "class": c, "delay_s": d, "sent": sent.get(n)}
                                       for n, c, d in cars]}


def _row(board, now, entry):
    return next(r for r in board.rows(now) if r["entry"] == entry)


def t_restart_rows_prefill_each_cars_delay_behind_its_class_first():
    b = gc.Board()
    b.sync(100.0, restart=_grid())
    rows = {r["entry"]: r for r in b.rows(100.0)}
    assert {n: r["seconds"] for n, r in rows.items()} == {"A": 0.0, "B": 4.0, "C": 9.5, "X": 0.0, "Y": 2.0}, rows
    assert all(r["state"] == "pending" and r["kind"] == "restart" for r in rows.values()), rows


def t_the_class_first_box_exit_starts_its_class_only():
    b = gc.Board()
    ended = b.sync(200.0, restart=_grid({"A": 200.0}))
    assert ended == [("A", False)], f"the reference itself leaves on time: {ended}"
    b.sync(203.0, restart=_grid({"A": 200.0}))
    assert _row(b, 203.0, "B")["state"] == "running" and _row(b, 203.0, "B")["left_s"] == 1.0
    assert _row(b, 203.0, "Y")["state"] == "pending", "GT4 waits for its own first car"
    assert _row(b, 203.0, "A")["state"] == "out"


def t_a_box_exit_clearly_before_zero_is_early_and_on_time_is_not():
    b = gc.Board()
    b.sync(200.0, restart=_grid({"A": 200.0}))
    ended = b.sync(203.5, restart=_grid({"A": 200.0, "B": 203.5}))
    assert ended == [("B", False)], f"half a second before zero is on time: {ended}"
    ended = b.sync(205.0, restart=_grid({"A": 200.0, "B": 203.5, "C": 205.0}))
    assert ended == [("C", True)] and _row(b, 205.0, "C")["early"], "C left 4.5 s before its zero"


def t_edits_hold_for_their_crash_run_and_a_new_run_resets_them():
    b = gc.Board()
    b.sync(10.0, restart=_grid())
    b.set_seconds("B", 7.25, "GT3", 10.0)
    b.sync(11.0, restart=_grid())
    row = _row(b, 11.0, "B")
    assert row["seconds"] == 7.2 and row["edited"] and row["prefill"] == 4.0, row
    b.set_seconds("B", None, "GT3", 11.0)
    assert _row(b, 11.0, "B")["seconds"] == 4.0, "clearing goes back to the grid's delay"
    b.set_seconds("B", 6.0, "GT3", 11.0)
    b.sync(12.0, restart=_grid(key=(1, 1)))
    assert _row(b, 12.0, "B")["seconds"] == 4.0, "the same restart again starts fresh"


def t_the_rows_end_with_the_hold():
    b = gc.Board()
    b.sync(10.0, restart=_grid())
    b.sync(11.0, restart=None)
    assert b.rows(11.0) == [] and "restart" not in b.state()


def t_the_last_exit_that_ends_the_hold_is_still_reported_once():
    b = gc.Board()
    b.sync(10.0, restart=_grid({"A": 10.0}))
    sent = {"A": 10.0, "B": 14.0, "X": 20.0, "C": 17.0, "Y": 22.0}
    ended = b.sync(23.0, restart=dict(_grid(sent), ended=True))
    assert sorted(ended) == [("B", False), ("C", True), ("X", False), ("Y", False)], ended
    assert b.rows(23.0) == [], "the rows end with the hold"
    assert b.sync(30.0, restart=dict(_grid(sent), ended=True)) == [] and b.rows(30.0) == []
    again = gc.Board(b.state())
    assert again.sync(31.0, restart=dict(_grid(sent), ended=True)) == [], "a relay restart reports nothing again"
    assert gc.Board().sync(40.0, restart=dict(_grid(sent), ended=True)) == [], \
        "a restart that ended before this board saw it reports nothing"


def t_start_now_starts_a_class_or_one_car():
    b = gc.Board()
    b.sync(10.0, restart=_grid())
    b.start(20.0, cls="GT4")
    assert _row(b, 21.0, "Y")["left_s"] == 1.0 and _row(b, 21.0, "B")["state"] == "pending"
    b.start(30.0, entry="B")
    assert _row(b, 31.0, "B")["left_s"] == 3.0 and _row(b, 31.0, "C")["state"] == "pending"
    try:
        b.start(31.0, entry="B")
        raise AssertionError("a running row cannot start again")
    except ValueError:
        pass


def t_a_manual_go_row_never_starts_on_the_reference_and_ends_at_the_go():
    b = gc.Board()
    b.set_manual("D", "GT3", 10.0)
    b.sync(20.0, change={"refs": {"GT3": 15.0}})
    row = _row(b, 20.0, "D")
    assert row["noref"] and row["state"] == "pending" and row["start"] is None, \
        f"a leader's rejoin has no reference to start from: {row}"
    assert gc.Board(b.state())._rejoin["D"]["noref"] is True, "the row survives a relay restart"
    b.set_seconds("E", 20.0, "GT3", 20.0)
    b.start(21.0, cls="GT3")
    assert _row(b, 21.0, "D")["state"] == "pending", "Start GT3 now leaves the manual row waiting"
    b.give("D", 30.0)
    assert _row(b, 30.0, "D")["state"] == "given"


def t_go_given_ends_a_row():
    b = gc.Board()
    b.sync(10.0, restart=_grid())
    b.give("C", 12.0)
    assert _row(b, 12.0, "C")["state"] == "given"
    assert all(r["entry"] != "C" for r in b.rows(12.0 + gc.DONE_SHOW_S + 1)), "an ended row leaves the desk"


def t_rejoin_rows_start_on_the_class_leaders_box_stop_and_end_on_the_teams_box_exit():
    b = gc.Board()
    b.set_seconds("D", 50.0, "GT3", 100.0)
    b.sync(100.0, change={"refs": {"GT4": 90.0}})
    assert _row(b, 100.0, "D")["state"] == "pending", "another class's leader starts nothing"
    b.sync(105.0, change={"refs": {"GT3": 98.0}})
    assert _row(b, 105.0, "D")["left_s"] == 43.0, "the countdown runs from when the leader stood"
    b.sync(110.0, change={"refs": {"GT3": 110.0}})
    assert _row(b, 110.0, "D")["start"] == 98.0, "the first reference holds"
    ended = b.sync(149.0, change={"refs": {"GT3": 98.0}, "out": {"D": 148.5}})
    assert ended == [("D", False)] and _row(b, 149.0, "D")["state"] == "out"
    b.sync(149.0 + gc.DONE_SHOW_S + 1)
    assert b.rows(160.0) == [] and b.state() == {}, "an ended rejoin row goes"


def t_a_rejoin_car_out_before_its_reference_is_early_and_an_exit_before_the_entry_ends_nothing():
    b = gc.Board()
    b.set_seconds("D", 50.0, "GT3", 100.0)
    b.sync(101.0, change={"out": {"D": 99.0}})
    assert _row(b, 101.0, "D")["state"] == "pending", "an exit from before Race Control's entry is another one"
    assert b.sync(102.0, change={"out": {"D": 102.0}}) == [("D", True)]


def t_a_rejoin_row_is_removed_and_bad_seconds_refused():
    b = gc.Board()
    b.set_seconds("D", 30.0, "", 1.0)
    b.set_seconds("D", None, "", 2.0)
    assert b.rows(2.0) == []
    for bad in (-1, gc.MAX_SECONDS + 1, float("nan"), True, "5"):
        try:
            b.set_seconds("D", bad, "", 3.0)
            raise AssertionError(f"{bad!r} was taken")
        except ValueError:
            pass
    try:
        b.set_seconds("D", None, "", 3.0)
        raise AssertionError("removing nothing is refused")
    except ValueError:
        pass


def t_the_rejoin_rows_have_a_cap():
    b = gc.Board()
    for n in range(gc.MAX_REJOIN):
        b.set_seconds(f"E{n}", 10.0, "", 1.0)
    b.set_seconds("E0", 12.0, "", 1.0)
    try:
        b.set_seconds("one too many", 10.0, "", 1.0)
        raise AssertionError("a rejoin row past the cap was taken")
    except ValueError:
        pass


def t_running_rows_sort_by_time_left_before_waiting_ones():
    b = gc.Board()
    b.set_seconds("E", 40.0, "", 0.0)
    b.set_seconds("F", 20.0, "", 0.0)
    b.set_seconds("G", 5.0, "", 0.0)
    b.start(10.0, entry="E")
    b.start(25.0, entry="F")
    assert [r["entry"] for r in b.rows(26.0)] == ["F", "E", "G"], b.rows(26.0)


def t_the_board_survives_a_relay_restart():
    b = gc.Board()
    b.sync(10.0, restart=_grid({"A": 10.0}))
    b.set_seconds("B", 6.0, "GT3", 10.0)
    b.give("C", 11.0)
    b.set_seconds("D", 30.0, "GT3", 11.0)
    b.start(12.0, entry="D")
    again = gc.Board(b.state())
    assert again.sync(13.0, restart=_grid({"A": 10.0})) == [], "a car already out is not reported again"
    assert again.rows(13.0) == b.rows(13.0)
    assert b.take_changed() and not again.take_changed()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
