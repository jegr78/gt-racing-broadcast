#!/usr/bin/env python3
"""The on-air live timing table's data (#1416): a pure cut of the delayed dashboard
snapshot (`driver_race.Service.dashboard()`) into a phase, a header and table rows.

The snapshot already hides what viewers must not see under a red flag, so this module
passes its values through and never masks again. Stdlib only."""

from driver_race import COUNTING

PHASES = {"qualifying": "Qualifying", "grid": "Starting Grid", "race": "Live Timing",
          "classification": "Provisional Classification"}

_ROW = ("pos", "entry", "brand", "brand_name", "number", "color", "text_color", "driver", "team",
        "laps", "gap_s", "interval_s", "lapped", "last_lap_ms", "best_lap_ms", "pit_stops",
        "status", "finished")
_CLASS = ("class", "class_pos", "class_color")


def phase(snap):
    """The table's phase for a dashboard snapshot; None without one. A race that waits
    reads "grid" only while the snapshot's grid gate is open."""
    if not snap:
        return None
    if snap.get("mode") == "qualifying":
        return "qualifying"
    state = snap.get("state")
    if state == "finished":
        return "classification"
    return "grid" if state not in COUNTING and snap.get("grid") else "race"


def _ms_to_s(ms):
    return None if ms is None else ms / 1000


def _quali_row(r, classes):
    row = {k: r.get(k) for k in _ROW}
    row.update(gap_s=_ms_to_s(r.get("gap_ms")), interval_s=_ms_to_s(r.get("interval_ms")),
               best_lap_ms=r.get("best_ms"), laps=None, pit_stops=None, quali_ms=None)
    if classes:
        row.update({k: r.get(k) for k in _CLASS})
    return row


def _race_row(r, classes, grid):
    row = {k: r.get(k) for k in _ROW}
    row["quali_ms"] = r.get("quali_ms") if grid else None
    if grid and "quali_stage" in r:
        row["quali_stage"] = r["quali_stage"]
    if classes:
        row.update({k: r.get(k) for k in _CLASS})
    return row


_RESULT = ("pos", "entry", "number", "driver", "color", "text_color", "brand", "brand_name", "team")


def _result_page(page):
    """A result page for the table: its title and rows, the class only on a page of several classes."""
    mixed = len({r.get("class") for r in page["rows"]}) > 1
    rows = []
    for r in page["rows"]:
        row = {k: r.get(k) for k in _RESULT}
        row.update(best_lap_ms=r.get("best_ms"), gap_s=_ms_to_s(r.get("gap_ms")))
        if mixed:
            row.update({"class": r.get("class"), "class_color": r.get("class_color")})
        rows.append(row)
    return {"title": page["title"], "rows": rows}


def view(snap, result=False):
    """The table's payload for a dashboard snapshot; `ready` False without one. With
    `result`, the Director's qualifying result switch, a qualifying view also carries
    the snapshot's result pages."""
    ph = phase(snap)
    if ph is None:
        return {"v": 1, "ready": False, "phase": None, "label": "", "rows": []}
    classes = bool(snap.get("classes"))
    lap = snap.get("lap")
    remaining = snap.get("remaining")
    out = {"v": 1, "ready": True, "phase": ph, "label": PHASES[ph], "track": snap.get("track_name"),
           "stint": snap.get("stint"),
           "lap": lap.get("leader") if ph != "qualifying" and isinstance(lap, dict) else None,
           "remaining_s": int(remaining) if snap.get("remaining_running") and isinstance(remaining, (int, float))
           and not isinstance(remaining, bool) else None,
           "red_flag": bool(snap.get("red_flag"))}
    if ph == "qualifying":
        out["rows"] = [_quali_row(r, classes) for r in snap.get("qualifying") or ()]
        if result and snap.get("result_pages"):
            out["result"] = {"pages": [_result_page(p) for p in snap["result_pages"]]}
    else:
        out["rows"] = [_race_row(r, classes, ph == "grid") for r in snap.get("entries") or ()]
    return out


FINISH_SCENES = ("Stint", "Splitscreen")   # endurance: the race scenes the finish takes over
SOLO_FINISH_SCENES = ("Program",)


class Edges:
    """The race-end automatic's edges in the delayed race state: "finish" when it becomes
    `finished`, "start" when it enters COUNTING from outside it. The first observation,
    and the first after a None, only seeds, so a relay restart never fires one."""

    def __init__(self):
        self._prev = None

    @property
    def last(self):
        """The state observed last; None before one."""
        return self._prev

    def observe(self, state):
        prev, self._prev = self._prev, state
        if prev is None or state is None:
            return None
        if state == "finished" and prev != "finished":
            return "finish"
        if state in COUNTING and prev not in COUNTING:
            return "start"
        return None


def finish_action(program_scene, solo):
    """Whether the finish puts the table on air over this program scene."""
    return program_scene in (SOLO_FINISH_SCENES if solo else FINISH_SCENES)
