"""Race distance, order, gaps, driver changes and finish from driver telemetry (#1112).

Pure: the relay feeds every decoded sample of every driver connection with its
receive time on one clock, and reads `standings`. In a race GT7's lap counter reads 1
on the grid (0 where the grid lies behind the line) and steps once per lap, on track
at the finish line, but on a layout whose line runs through the pit lane also in the
pit lane or while the car stands in its box. The finish line's station on the picked
layout's line is learned per car from its own crossing: a counter step onto lap 1 or
later on track, on the line, moving, and within CROSSING_GAP_S of its last sample. The
step onto lap 1 happens at the start line, which on some layouts lies elsewhere, so the
first crossing onto lap 2 or later corrects it once. A car that has not crossed yet uses the
agreeing medoid of the counting cars of at least LINE_QUORUM entries, so one sender
cannot move it for everyone; once agreed it stays. Without either a car counts from
the reference line's start, where reference laps begin; its first own crossing moves
a distance counted from the line, and its history, once to the lap GT7's counter gives
there.
A car's distance is `anchor + (lap - lap0) * L + frac - frac0`, with `frac` its
position past the line:
the counter gives whole laps, the projection the fraction. Between samples close
enough that the car cannot have driven half a lap, the candidate nearest the predicted
distance decides the lap, so a counter step away from the line moves nothing; GT7's
counter may differ from that by one lap, never more. After a longer gap the counter,
corrected by that difference at the last sample, decides, and only near the line the
prediction may move a sample a lap.

- Start: with a formation lap a car's distance starts when its counter reaches 2,
  without one when it reaches 1; the crossing times form the starting gaps. A car
  without a line station on its start lap within START_BEHIND_M before the reference
  line's start may stand on the grid or roll to the line, so it starts once it passes
  that start. A sender that connects later starts from its counter, at most on the
  leader's lap.
- A counter that drops (a new GT7 session, such as practice before the race) restarts
  that entry in a single lobby; in endurance it holds the entry until Race Control
  rejoins it (#1113).
- Box: a car standing in the pits as `pit_stops` detects it. Until that has seen the car
  drive, or after a silence, a car standing (below BOX_SPEED_MPS) more than BOX_LATERAL_M
  off the line for BOX_HOLD_S. A car that does not count yet shows `waiting`, never `box`.
- Pit stops: every box stop the active counting car drives out of, once GT7 stepped it
  on (a car put back on the track is no stop; two within
  PIT_ROW_M of race distance are one pit lane visit), plus one per driver change (a
  change, a driver staying on, a rejoin or a change override), unless a box exit
  within PIT_ROW_M of where the old car stood already counted.
- Driver change (multi-lobby only, per team, whenever it happens): the active car
  standing in the box sets the team's anchor; another connection of the team that
  then leaves the box on a fresh lobby counter continues from it, in the team's next
  lobby. The same car driving out of its box again is a pit stop. One that left its
  box in the moment the stand began takes over from its box exit (`Race._early_exit`);
  one that left before the old car stood, while it still sends and is not standing,
  never does: the team is marked (`early`, the row's `early_exit`) and that car takes
  nothing over until Race Control decides with `override_change` or `dismiss_early`; a
  red flag or a retirement ends the mark. `early_marks` and `restore_early` keep it over
  a relay restart, where the registered driver names the car. A next car of a team whose active
  car went quiet takes over at its box exit from the team's shown distance (its
  estimate, else its last distance). A driver who stays on for the next stint keeps
  the connection: its counter drops in the new lobby, and leaving that lobby's box
  continues from the anchor too. Lap 1 of the follow-up lobby, driven before that car
  leaves the box, never counts. Each team counts its own lobby; the field lobby is the
  newest any team changed into, and it begins with that first change. Once both took
  over into one lobby, a gap leaves out the stand of the car ahead from its stop to
  its box exit; until then laps down are at least those at that stop, while the car
  still stops for its change.
- Quiet sender: a new connection of a team whose active car has been quiet for more
  than NO_DATA_S takes its place when it sends on track from a spot that continues the
  quiet car's lobby counter (a sender registered anew), unless it sends from a fresh
  lobby counter while the team's change runs (`Race._changing`).
- Plausibility: every field comes from a driver's machine. A sample with a non-finite
  value, a position far off the line's area or a time before the car's last sample is
  dropped; one whose distance step is faster than MAX_SPEED_MPS only keeps the
  connection live. Loading and paused samples only keep it live. A car takes over
  only with a lobby counter of at most MAX_CHANGE_LAP.
- Finish: single lobby when the leader completes `lap_count` laps of GT7's counter,
  lap 1 (a formation lap) included, counted in race distance so a red flag restart
  from the box keeps the count; `final_lap` ends it at the leader's next crossing.
  Endurance follows the final lobby on the road, as GT7 does: the first of its cars
  (each team's car in the lobby numbered as the event's stints, `set_stints`) to pass
  `lap_count` on that lobby's
  counter, or after `final_lap` the first to cross onto a counter no other of them
  shows (the road leader completing its lap), takes the flag, whoever leads in race
  distance. Every other car finishes at its next crossing, timed between its samples around the line, so a crossing after the
  flag that arrived before it still counts; `finish` freezes everything at once. The race timer never ends a race.
  From the first flag on the order is laps, then who reached that lap count first,
  so a lapped car taking the flag stays behind a lead-lap car still running. The first
  flag's car stays first when it led in race distance; no car counts more laps than
  the leader had at the flag, and a finished car's gap is measured at that lap count.
- Red flag (#1113): `red_flag` freezes every entry's distance. In the restart lobby
  (a new connection, or a counter that dropped) each car continues from its anchor
  when it leaves the box. Each lobby crash (`crash`) has one restart grid: every frozen
  car's raw distance, its release delay behind the grid's leader and whether Race
  Control confirmed its DC before the press, ranked by that distance (`restart_places`)
  until Race Control sets the order by hand (`set_restart_order`); under the red flag
  the table then lists the held cars in that order, each with its own delay. Before
  the first box exit a press keeps the grid while a held car still waits, else it is
  a new crash. After it Race Control names the press (`CrashChoiceNeeded`): a new
  crash, or the same restart again, which puts every car sent back on its grid row
  without its run since the box exit and keeps its pit stops. From Restart released
  until no grid car waits or the first car sent has driven a lap since its box exit
  (`hold`), the desks keep each waiting car's delay and the hand order. The DC
  flag is data only and moves no car. Anchors and the held cars' gaps read the grid.
  A car Race Control's restart point does not carry keeps its row, marked `estimated`.
  Race Control may restart in the next stint (`set_restart_stint`) until the first box
  exit: each team still waiting then restarts with any car but its old one and changes
  into that lobby at its box exit, one pit stop, never past the stint count.
  `crash_state` and `restore_crash` carry the crash across a relay restart; a held
  car still in its old session then restarts only from a lower counter.
  `keep` is a release staggered by the gaps: every car anchors at the leader's frozen
  distance less its whole laps behind, and its later box exit is its gap. `neutralise` anchors every car of a lap at that lap's best
  distance. Gaps leave out the stoppage, from the red flag to the first box exit. A car
  that resumed behind the restart point of the car it is compared with compares, up
  to a lap past that point, with that car's pass after the restart plus the time it
  took to its restart point before the red flag, so a box exit never meets a flying lap.
  `release` ends the mode: a car still in its old session counts on from where it
  is, one in a restart lobby still resumes at its box exit. In an endurance final
  lobby the cars a keep restart started rank at the flag by their crossing moments,
  each later by its corrections since the restart, short of whole laps, at its speed
  on the line, and count the flag car's race laps less the whole laps between their
  lines and those of their corrections since the restart. Once one car on track counts
  on from elsewhere (an undone DNF keeps its restart), every car compares by race
  distance again; the flag latches that choice for the finish.
  `end_red_flag` (#1443), until the first box exit of the restart, ends the race under
  the flag: the standings shown then are the result, every listed car with a distance
  classified, kept whole in `crash_state`. After the leader's flag the flag classifies
  instead, as without the red flag. `finish` under such a flag is the same end.
- Rejoin (endurance): a marked team's next car to leave the box on a fresh lobby
  counter joins the field lobby, or the next one when the team already races in it,
  and starts from the leader's distance where its car of the lobby before stopped
  (where the leader is, while it still runs there).
- Lap times (#1115): the relay times every lap of the active car between two steps
  of GT7's counter. A lap counts only when the car counted for all of it (not the
  formation lap, not lap 1 of a follow-up lobby, not a lap with a start, red flag,
  change or move in it), and GT7's `last_ms` for it is taken only when it agrees with
  the relay's own timing within LAP_TIME_TOLERANCE. GT7 marks no lap invalid in
  `last_ms`; its `best_ms` takes only valid laps, so a lap counts for the fastest lap
  only when `best_ms` equals its time within LAP_TIME_WAIT_S of the line. The fastest
  of those is the race's fastest lap.
- Corrections add metres and pit stops per entry; `override_change` makes a team's
  connection active at once, continuing from the current distance, or for the car of
  an early box exit from the old car's box stop or its box exit plus the metres it
  drove since (its way along
  the line, kept every ODO_STEP_S for HISTORY_S), a driver change that rewrites the
  team's history from that point. `gap_metres` measures the correction that puts a car
  that still sends S seconds behind or ahead of a reference car now.
- Estimate: Race Control puts a quiet car S seconds behind or ahead of a reference car.
  While it stays quiet it shows the reference's distance S seconds ago (behind) or the
  reference's distance plus what the reference covered in the last S seconds (ahead),
  frozen under a red flag (its restart anchor) and after the flag; its next data ends
  the estimate. Before the reference's history covers S, behind holds at the
  reference's first known distance and ahead adds what the reference covered since it.
  An estimated car never takes the flag and never keeps a real car from taking it.
- Roster: every entry of `set_roster` stands in the order; one that never sent reads
  `no_sender` at the end until a sender connects or an estimate places it.
- Names: Race Control may replace the shown name of one driver of an entry.
- Retirement: a retired car (DNF) stops counting and ranks below every running car,
  retired cars among themselves by distance; undoing it counts on from that distance.
"""
import bisect
import collections
import math
import types
from array import array

import pit_stops
from gt7_telemetry import session_boundary
from gt7_tracks import _Line

NO_DATA_S = 5.0
SENDING_S = 1.0             # Set estimate holds a gap only for a car whose last sample is this fresh
FINISH_REMIND_S = 30.0      # after the flag, this long without data from a car short of it: press Finish
BOX_SPEED_MPS = 1.0
BOX_LATERAL_M = 12.0
BOX_HOLD_S = 1.5
BOX_LEAVE_MPS = 2.0
HISTORY_S = 900.0
TRAIL_S = 180.0             # how far back an estimate keeps what it showed, for a DC dated back
TRAIL_NOTE_S = 0.5          # at most one such note per this many seconds
TRAIL_STEP_S = 0.1          # how finely a DC dated back reads the reference's history
MAX_HISTORY = 12000         # samples per entry, a hard cap next to HISTORY_S
COARSE_STEP_S = 1.0         # history older than the fine one keeps one point per second
MAX_COARSE = 86400          # 24 hours of coarse history per entry
MAX_SPEED_MPS = 120.0
STEP_SLACK_M = 20.0         # projection noise on top of MAX_SPEED_MPS over the sample's time
SNAP_M = 40.0               # around the line the counter may be a sample early or late
START_BEHIND_M = 500.0      # a car on its start lap this close before the reference start may be behind the line
CROSSING_GAP_S = 1.0        # a counter step after a longer silence is no crossing seen
AREA_MARGIN_M = 300.0
CAR_FORGET_S = 120.0        # a quiet connection that no entry follows is dropped
LAP_TIME_TOLERANCE = (1.0, 0.03)   # GT7's lap time vs the relay's: 1 s or 3 %, the larger
LAP_HOLD_MAX_S = 15.0       # a timed lap waits at most this long for GT7's verdict
LAP_TIME_WAIT_S = 6.0       # GT7 reports a lap's time shortly after the line
MAX_TIMED_LAPS = 2000       # timed laps kept for the recording between two drains
PRUNE_EVERY_S = 10.0
MAX_CHANGE_LAP = 2          # a car leaving a fresh lobby's box has driven at most lap 1
MAX_LOBBY = 999
LINE_QUORUM = 3
GAP_SPEED_MPS = 10.0        # below this a gap from distance and speed means nothing
PIT_ROW_M = 400.0           # past where the car ahead stopped it drove past its box; closer box exits are one visit
PIT_STEP_M = 800.0          # GT7 moves a car up to 660 m at once in the pit lane
PACE_S = 30.0               # a car's racing pace is its average over this long
PIT_PACE = 0.6              # below this share of its racing pace a car runs the pit lane
SYNC_S = 1.0                # cars' samples this far apart compare at the older one's time
ODO_STEP_S = 0.5            # a car's way along the line is kept at this step for a backdated change
CHANGE_ANCHORS = ("now", "stop", "exit")

# The counting state a rebuilt race takes back after a relay restart (#1542), by field and
# kind: "t" a race time, kept in wall time; "t0"/"tt"/"t1" tuples with race times at the
# first, the first two or the second place; "*last" only a history's newest point; "laps"
# only the KEPT_LAPS fastest. A None, False or empty value is left out.
ENTRY_STATE = {
    "entry": "s", "active": "s", "distance": "n", "ts": "tlast", "ds": "nlast", "cts": "tlast",
    "cds": "nlast", "change_anchor": "n", "change_stop": "t", "stall": "tt", "halted": "n",
    "lobby": "i", "ends": "ends", "held": "b", "relobby": "b", "since": "t", "frozen": "n",
    "waiting": "b", "pit_stops": "i", "tyre_log": "strs", "pit_at": "n", "finished_at": "t",
    "cut_at": "t", "last_lap_ms": "i?", "counted": "laps", "stint_laps": "i", "resume": "b",
    "crossed": "tt", "resumed": "t1", "road": "n", "base_adjust": "n", "cross_v": "n",
    "early": "early", "passed": "set", "passed_in": "i?", "doubt": "i?", "lead_fix": "n"}
ENTRY_NOT_KEPT = ("adjust", "pit_adjust", "rejoin",   # the actions file keeps them
                  "parked",                          # a parked team is not kept
                  "hist_rev")                        # the history goes by `history_state`
CAR_STATE = {
    "conn": "s", "name": "s", "t": "t", "lap": "i?", "s": "n", "lateral": "n", "speed": "n",
    "position": "i?", "still_since": "t", "in_box": "b", "left_box": "b", "box_exit": "t0",
    "box_since": "t", "counting": "b", "line": "n", "provisional": "b", "from_line": "b",
    "lap_off": "i", "anchor": "n", "f0": "n", "lap0": "i", "line_s": "n", "line_ok": "b", "entry": "s",
    "restart_ready": "b", "best": "i?", "track_pos": "pair", "left": "b", "retired_exit": "t0",
    "fuel": "n", "x": "n", "z": "n", "line_t": "t", "lap_ok": "b", "last_ms": "i?", "odo": "n",
    "odo_at": "t0", "odos": "odos"}
CAR_NOT_KEPT = ("pending",    # the running lap's timing starts over
                "pits", "pit_due", "pit_ok",   # until it drove again, the box beside the line tells a stop
                "odo_cut")    # set: the way before the restart is gone
RACE_STATE = {
    "_lobby": "i", "_lobby_at": "t", "_final_lap_at": "t", "_finishing_at": "t", "_flag_at": "t",
    "_winner_entry": "team", "_flag_entry": "team", "_flag_road": "b", "_flag_laps": "laps_inf",
    "_pauses": "pauses", "_shared_line": "n", "_red_flags": "i", "crash": "i", "_finished": "b",
    "_final_gaps": "gaps"}
RESULT_GAPS = ("lapped", "gap_s", "interval_s", "gap_time_s", "interval_time_s", "class_lapped",
               "class_gap_s", "class_interval_s", "class_gap_time_s", "class_interval_time_s")
RACE_NOT_KEPT = (
    "_line", "length", "_area", "formation", "multi_lobby", "finish_mode", "lap_count", "_cars",
    "_entries", "_stints", "_restored", "_lobbies_changed", "_pruned_at", "_red",
    "_stopped", "_restart_mode", "_preset", "_parked", "_lap_times", "fastest", "fastest_by_class",
    "_classes", "_class_laps", "_est", "_roster", "_retired", "_names", "_planned", "_ended_est",
    "_dropped_est", "_grid", "_silent_at", "_held_laps", "_crash_seen", "_ended", "_new_early", "_new_doubts",
    "_early_preset", "_passed_preset", "_used_rejoins", "_gaps_kept", "_rejoin_lead")
STATE_VERSION = 1
KEEP_HISTORY_S = HISTORY_S  # the distance history a restart keeps, one point per COARSE_STEP_S
KEPT_LAPS = 5               # a team's fastest counted laps a restart keeps, enough for a few voids
_EMPTY = {"b": False, "strs": [], "laps": [], "set": [], "ends": {}, "tlast": [], "nlast": [],
          "odos": [], "pauses": [], "gaps": {}}


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _state_value(kind, v, off):
    """`v` of `kind` as JSON, race times moved by `off` into wall time."""
    def t(x):
        return None if x is None else x + off
    if kind == "t":
        return t(v)
    if kind in ("t0", "tt", "t1"):
        if v is None:
            return None
        at = {"t0": (0,), "tt": (0, 1), "t1": (1,)}[kind]
        return [t(x) if i in at else x for i, x in enumerate(v)]
    if kind in ("tlast", "nlast"):
        return [t(v[-1]) if kind == "tlast" else v[-1]] if len(v) else []
    if kind == "ends":
        return {str(k): d for k, d in v.items()}
    if kind == "set":
        return sorted(v)
    if kind == "early":
        return None if v is None else dict(v, exit=_state_value("t0", v.get("exit"), off))
    if kind == "odos":
        return [[t(v[-1][0]), v[-1][1]]] if v else []
    if kind == "laps_inf":
        return None if v == math.inf else v
    if kind == "pauses":
        return [[t(a), t(b)] for a, b in v]
    if kind == "gaps":
        return {n: dict(g) for n, g in v.items()}
    if kind == "team":
        return None if v is None else v.entry
    if kind == "laps":
        return sorted((dict(c) for c in v), key=lambda c: c.get("ms", 0))[:KEPT_LAPS]
    return list(v) if kind in ("strs", "pair") and v is not None else v


def _kept(spec, obj, off):
    """The fields of `obj` in `spec` as JSON, without the empty ones."""
    out = {}
    for k, kind in spec.items():
        v = _state_value(kind, getattr(obj, k), off)
        if v is not None and v != _EMPTY.get(kind, ()):
            out[k] = v
    return out


def _taken(spec, kept, obj, off):
    """Set the fields of `spec` on `obj` from `kept`; a missing one takes its empty value."""
    for k, kind in spec.items():
        v = kept.get(k, _EMPTY.get(kind))
        setattr(obj, k, _restored_value(kind, None if v is None else v, off))


def _restored_value(kind, v, off):
    """The value of a kept `kind` back in race time; ValueError when malformed."""
    def t(x):
        if x is None:
            return None
        if not _num(x):
            raise ValueError("not a time")
        return x - off

    def tup(at):
        if v is None:
            return None
        if not isinstance(v, list) or len(v) not in (2, 3):
            raise ValueError("not a tuple")
        return tuple(t(x) if i in at else x for i, x in enumerate(v))
    ok = {
        "n": lambda: v is None or _num(v), "i": lambda: type(v) is int,
        "i?": lambda: v is None or type(v) is int, "b": lambda: type(v) is bool,
        "s": lambda: v is None or isinstance(v, str),
        "team": lambda: v is None or isinstance(v, str),
        "strs": lambda: isinstance(v, list) and all(isinstance(x, str) for x in v),
        "laps": lambda: isinstance(v, list) and all(isinstance(x, dict) for x in v),
        "pair": lambda: v is None or (isinstance(v, list) and len(v) == 2 and all(_num(x) for x in v)),
        "set": lambda: isinstance(v, list) and all(isinstance(x, str) for x in v),
        "laps_inf": lambda: v is None or _num(v),
        "ends": lambda: isinstance(v, dict) and all(k.isdigit() and _num(d) for k, d in v.items()),
        "early": lambda: v is None or isinstance(v, dict),
        "gaps": lambda: isinstance(v, dict) and all(
            isinstance(g, dict) and all(k in RESULT_GAPS and (x is None or _num(x)) for k, x in g.items())
            for g in v.values()),
    }
    if kind == "t":
        return t(v)
    if kind in ("t0", "tt", "t1"):
        return tup({"t0": (0,), "tt": (0, 1), "t1": (1,)}[kind])
    if kind in ("tlast", "nlast"):
        if not isinstance(v, list) or len(v) > 1:
            raise ValueError("not a history")
        pts = [t(x) if kind == "tlast" else x for x in v]
        if not all(_num(x) for x in pts):
            raise ValueError("not a history")
        return pts
    if kind == "odos":
        if not isinstance(v, list) or len(v) > 1 or not all(isinstance(p, list) and len(p) == 2 for p in v):
            raise ValueError("not a way")
        return collections.deque((t(a), b) for a, b in v)
    if kind == "pauses":
        if not isinstance(v, list) or not all(isinstance(p, list) and len(p) == 2 for p in v):
            raise ValueError("not pauses")
        return [(t(a), t(b)) for a, b in v]
    if not ok[kind]():
        raise ValueError(f"not {kind}")
    if kind == "ends":
        return {int(k): d for k, d in v.items()}
    if kind == "set":
        return set(v)
    if kind == "laps_inf":
        return math.inf if v is None else v
    if kind == "pair":
        return None if v is None else tuple(v)
    if kind == "early":
        return None if v is None else dict(v, exit=_restored_value("t0", v.get("exit"), off))
    if kind == "gaps":
        return {n: dict(g) for n, g in v.items()}
    return list(v) if kind in ("strs", "laps") else v


_PitPacket = collections.namedtuple("_PitPacket", "lap speed_mps on_track paused loading fuel_level tyre_temp "
                                    "pos_x pos_z car_id")


class _Car:
    def __init__(self, conn, name):
        self.conn, self.name = conn, name
        self.t = self.lap = self.s = self.lateral = None
        self.speed = 0.0
        self.position = None
        self.still_since = None
        self.in_box = False
        self.left_box = False      # this sample left the box
        self.box_exit = None       # (t, lap, s) where it last left the box
        self.box_since = None      # when its current stand in the box began
        self.pits = pit_stops.Detector()
        self.pit_due = False       # it left the box; the stop counts once `pits` confirms it
        self.pit_ok = False        # `pits` confirmed the current stop, or cannot tell
        self.counting = False
        self.line = None           # the line station this car counts from
        self.provisional = False   # it counts from the reference line's start until its own crossing
        self.from_line = True      # its distance counts from the line, not from an anchor where it started
        self.lap_off = 0           # laps its distance was off GT7's counter at its last sample
        self.anchor = self.f0 = 0.0
        self.lap0 = 0
        self.line_s = None         # the finish line's station, from this car's own crossing
        self.line_ok = False       # a crossing onto lap 2 or later marked it; lap 1 may begin at a start line elsewhere
        self.entry = None
        self.restart_ready = False # red flag: this car is in the restart lobby
        self.best = None           # GT7's best lap in its last located sample
        self.track_pos = None      # (x, z) of its last located sample on track
        self.left = False          # a sample off the track came after it
        self.retired_exit = None   # red flag: (t, lap, s) of a restart box exit while retired
        self.fuel = self.x = self.z = None
        self.line_t = None         # relay time of the last counter step while counting
        self.lap_ok = False        # the running lap has been counted from its line
        self.pending = None        # [relay lap time, line time, GT7's lap time once it agrees] waiting for GT7
        self.last_ms = None        # the last last_ms seen
        self.odo = 0.0             # metres along the line it drove, signed
        self.odo_at = None         # (t, s) of its last located sample
        self.odos = collections.deque()   # (t, odo) every ODO_STEP_S for HISTORY_S
        self.odo_cut = False       # its oldest way was dropped


_NO_CAR = _Car(None, "")      # stands in for the car of an entry that never sent


class CrashChoiceNeeded(ValueError):
    """A RED FLAG after the restart began: Race Control names it a new crash or the same restart again."""


class RestartOrderStale(ValueError):
    """A restart order sent against an older grid revision than the one in force."""


def _interpolate(values, keys, k):
    """The value at key k in one history (time at a distance, or the reverse); None
    outside it."""
    if not keys or k < keys[0] or k > keys[-1]:
        return None
    i = bisect.bisect_left(keys, k)
    if i == 0 or keys[i] == k:
        return values[i]
    k0, k1, v0, v1 = keys[i - 1], keys[i], values[i - 1], values[i]
    return v0 + (v1 - v0) * (k - k0) / (k1 - k0) if k1 > k0 else v1


def _across(values, keys, cvalues, ckeys, k):
    """The value at key k over the coarse and the fine history and the step between
    them; None outside both."""
    if keys and k >= keys[0]:
        return _interpolate(values, keys, k)
    if not ckeys or k < ckeys[0]:
        return None
    if k <= ckeys[-1] or not keys:
        return _interpolate(cvalues, ckeys, k)
    k0, k1, v0, v1 = ckeys[-1], keys[0], cvalues[-1], values[0]
    return v0 + (v1 - v0) * (k - k0) / (k1 - k0) if k1 > k0 else v1


RESTART_MODES = ("keep", "neutralise")
RESULT_FROZEN = "the race ended under the red flag: its result is the frozen standings"


def _parse_crash(doc, offset):
    """A `crash_state` doc checked and moved to the race clock `offset` behind the wall;
    ValueError on anything malformed."""
    try:
        return _parse_crash_doc(doc, offset)
    except (TypeError, OverflowError) as exc:
        raise ValueError(f"malformed crash state: {exc}") from None


def _parse_crash_doc(doc, offset):
    def bad(what):
        raise ValueError(f"malformed crash state: {what}")

    def num(v, what, none=False):
        if v is None and none:
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            bad(what)
        return float(v)

    def whole(v, what, none=False):
        if v is None and none:
            return None
        if type(v) is not int:
            bad(what)
        return v

    def flag(v, what):
        if not isinstance(v, bool):
            bad(what)
        return v

    def name(v, what):
        if not isinstance(v, str) or not v:
            bad(what)
        return v

    def obj(v, what):
        if not isinstance(v, dict):
            bad(what)
        return v

    def red(r, what):
        if r is None:
            return None
        r = obj(r, what)
        if r.get("mode") not in RESTART_MODES:
            bad(what + " mode")
        out = {"at": num(r.get("at"), what + " at") - offset, "mode": r["mode"],
               "silent_at": num(r.get("silent_at"), what + " silence") - offset}
        out["crash"] = whole(r.get("crash"), what + " crash", none=True)
        return out
    doc = obj(doc, "doc")
    g = obj(doc.get("grid"), "grid")
    if doc.get("mode") not in RESTART_MODES:
        bad("mode")
    rows = {}
    for n, r in obj(g.get("rows"), "rows").items():
        r = obj(r, "row")
        rows[name(n, "row entry")] = {"d": num(r.get("d"), "row distance"),
                                      "gap": num(r.get("gap"), "row gap", none=True),
                                      "dc": flag(r.get("dc"), "row dc")}
        for k in ("conn", "driver"):
            if r.get(k) is not None:
                if not isinstance(r[k], str) or len(r[k]) > 200:
                    bad("row " + k)
                rows[n][k] = r[k]
    order = g.get("order")
    if not isinstance(order, list) or not all(isinstance(n, str) for n in order) \
            or len(order) != len(rows) or set(order) != set(rows):
        bad("order")
    sent = {name(n, "sent entry"): num(t, "box exit") - offset
            for n, t in obj(g.get("sent_wall"), "sent").items()}
    waiting = doc.get("waiting")
    if not isinstance(waiting, list) or not all(isinstance(n, str) and n in rows for n in waiting) \
            or len(set(waiting)) != len(waiting):
        bad("waiting")
    laps = {name(n, "held entry"): whole(v, "held lap")
            for n, v in obj(doc.get("held_laps", {}), "held laps").items()}
    unpicked = g.get("unpicked", [])
    if not isinstance(unpicked, list) or not all(isinstance(n, str) and n in rows for n in unpicked):
        bad("unpicked")
    if not set(sent) <= set(rows) or not set(laps) <= set(waiting):
        bad("entries outside the grid")
    point = num(g.get("point_wall"), "point", none=True)
    lobby = num(g.get("lobby_wall"), "lobby", none=True)
    stopped = num(doc.get("stopped_wall"), "stoppage", none=True)
    point_by = g.get("point_by")
    if point_by is not None and not isinstance(point_by, str):
        bad("point_by")
    stint = whole(g.get("stint"), "stint", none=True)
    if stint is not None and not 1 <= stint <= MAX_LOBBY:
        bad("stint")
    ended = num(doc.get("ended_wall"), "end", none=True)
    return {"ended": None if ended is None else ended - offset, "crash": whole(doc.get("crash"), "crash"), "red_flags": whole(doc.get("red_flags"), "red flags"),
            "mode": doc["mode"], "red": red(doc.get("red"), "red"),
            "stopped": None if stopped is None else stopped - offset,
            "waiting": set(waiting), "held_laps": laps,
            "grid": {"crash": whole(g.get("crash"), "grid crash"), "red": red(obj(g.get("red"), "grid red"), "grid red"),
                     "point": None if point is None else point - offset, "point_by": point_by,
                     "rows": rows, "order": list(order), "sent": sent, "rev": whole(g.get("rev"), "rev"),
                     "open": flag(g.get("open"), "open"), "hold": flag(g.get("hold", False), "hold"),
                     "hand": flag(g.get("hand", False), "hand"), "unpicked": sorted(set(unpicked)),
                     "repeats": whole(g.get("repeats", 0), "repeats"),
                     "lobby": None if lobby is None else lobby - offset,
                     "stint": stint, "next": flag(g.get("next", False), "next")}}


class _Entry:
    def __init__(self, entry, conn):
        self.entry, self.active = entry, conn
        self.distance = None
        self.ts, self.ds = [], []
        self.cts, self.cds = array("d"), array("d")
        self.hist_rev = 0          # bumped when its history is cut or moved, not only appended to
        self.change_anchor = None  # its distance where its active car stands in the box
        self.change_stop = None    # when that stand began
        self.stall = None          # (stop, box exit) of its latest change
        self.halted = None         # the shown distance where its car last drove out of the box
        self.lobby = 1             # endurance: the stint lobby its active car races in
        self.ends = {}             # endurance: lobby -> its shown distance where it took over into it
        self.held = False          # endurance: the counter dropped, waiting for a rejoin
        self.relobby = False       # endurance: the same driver moved on to the next lobby
        self.since = None          # when the active car began counting
        self.frozen = None         # red flag: the distance when it was shown
        self.waiting = False       # red flag: not yet resumed in the restart lobby
        self.rejoin = False
        self.adjust = 0.0          # corrections in metres
        self.pit_adjust = 0
        self.pit_stops = 0
        self.tyre_log = []         # "box", "change" or "restart" per tyre event, in order (#1476)
        self.pit_at = None         # its distance at the box exit its last pit stop counted
        self.finished_at = None
        self.cut_at = None          # its last data, when GT7 ended the session short of its flag
        self.last_lap_ms = None
        self.counted = []          # its laps that counted for the fastest lap, kept for a void
        self.stint_laps = 0        # race laps since the active car began counting
        self.parked = None         # (conn, counting state) of the car moved away from it
        self.resume = False        # an undone retirement: count on from `distance`
        self.crossed = None        # (interpolated time, sample time, line distance or None) of its last crossing
        self.resumed = None        # restart: (red flag number, box exit time, anchor distance)
        self.road = None           # its correction when a keep restart started it: the road then matches its race
        self.base_adjust = 0.0     # its correction when it last began counting
        self.cross_v = 0.0         # its speed at its last crossing
        self.early = None          # {conn, exit, driver, old, old_driver}: its next car left its box before the old car stood
        self.passed = set()        # connections Race Control passed over for the old car: no quiet takeover
        self.passed_in = None      # the field lobby in which Race Control passed them over
        self.doubt = None          # the lap in which GT7 cleared the best lap without a lower lap counter
        self.lead_fix = None       # a leader's rejoin: its anchor until the lobby end is known

    def restart(self):
        self.distance, self.ts, self.ds = None, [], []
        self.cts, self.cds = array("d"), array("d")
        self.hist_rev += 1
        self.pit_stops, self.finished_at, self.since, self.pit_at = 0, None, None, None
        self.tyre_log = []
        self.resumed = self.road = self.doubt = None


class Race:
    def __init__(self, trace, formation=True, multi_lobby=False, finish_mode="laps",
                 lap_count=None):
        pts = [(p["x"], p["z"]) for p in trace] if trace else None
        self._line = _Line(pts) if pts and len(pts) >= 3 else None
        self.length = self._line.length if self._line else None
        self._area = None
        if self._line is not None:
            xs, zs = [p[0] for p in pts], [p[1] for p in pts]
            self._area = (min(xs) - AREA_MARGIN_M, max(xs) + AREA_MARGIN_M,
                          min(zs) - AREA_MARGIN_M, max(zs) + AREA_MARGIN_M)
        self.formation = formation
        self.multi_lobby = multi_lobby
        self.finish_mode = finish_mode
        self.lap_count = lap_count
        self._cars, self._entries = {}, {}
        self._stints = None         # endurance: the event's stint lobbies; the last is the final lobby
        self._lobby = 1             # endurance: the newest lobby a team changed into
        self._restored = {}         # entry -> its lobby before the race was rebuilt
        self._lobbies_changed = False
        self._final_lap_at = None
        self._finishing_at = None
        self._flag_at = None        # when the first flag's car passed the line
        self._winner_entry = None   # the first flag's car when it led in race distance
        self._flag_entry = None     # the first flag's car
        self._flag_road = False     # the finish follows the road (`_road_field` when the flag fell)
        self._flag_laps = math.inf
        self._finished = False
        self._final_gaps = {}       # entry -> its gaps in the finished race's last standings
        self._gaps_kept = False     # a restored finished race shows its kept gaps
        self._pruned_at = None
        self._red = None            # {"at", "mode"} while the red flag mode runs
        self._stopped = None        # red flag: when the stoppage began, until the first restart
        self._pauses = []           # (from, to) of each stoppage, left out of every gap
        self._restart_mode = "keep"
        self._preset = {}           # entry -> [metres, pit stops, rejoin] for entries not seen yet
        self._parked = {}           # entries whose only car was moved to another entry
        self._used_rejoins = []     # entries whose rejoin mark a change consumed
        self._rejoin_lead = set()   # rejoin marks counted from the lobby end: a leader on a manual GO
        self._lap_times = collections.deque(maxlen=MAX_TIMED_LAPS)   # laps timed since `take_laps`
        self.fastest = None         # {entry, driver, ms}
        self.fastest_by_class = {}  # class name -> {entry, driver, ms}
        self._classes = {}          # entry -> class name
        self._class_laps = {}       # class name -> the lap count Race Control set
        self._est = {}              # entry -> {ref, seconds, ahead, held, lag, on}
        self._roster = []           # the Configuration entries, in order
        self._retired = set()
        self._names = {}            # (entry, registered driver or "") -> the name Race Control set
        self._planned = {}          # entry -> the approved driver of the stint on air
        self._ended_est = []        # entries whose estimate their returning data ended
        self._dropped_est = []      # entries whose armed estimate their car's data dropped
        self._shared_line = None    # the line station a quorum of counting cars agreed on
        self._red_flags = 0
        self.crash = 0              # the lobby crash the red flag holds; 0 before the first
        self._grid = None           # the restart grid of the latest crash
        self._silent_at = None      # when the lobby of the open stoppage went silent
        self._lobby_at = None       # when the newest lobby began: its first change or its restart
        self._held_laps = {}        # restored held entry -> its counter in the session it raced in
        self._crash_seen = None     # the crash state `take_crash_changed` last reported
        self._ended = None          # when the race ended under the red flag; its view stays held there
        self._new_doubts = []       # entries with a new doubtful session signal since the last report
        self._new_early = []        # entries whose next car left its box early since the last report
        self._early_preset = {}     # entry -> {conn, old, driver, old_driver} of an early box exit kept over a relay restart
        self._passed_preset = {}    # entry -> (field lobby, connections) passed over for the old car, kept over a relay restart

    # -- commands ------------------------------------------------------------------
    def set_roster(self, entries):
        """The Configuration entries in order; each stands in the standings, with or
        without a sender."""
        self._roster = [e for e in entries if isinstance(e, str)]

    def set_classes(self, classes):
        """Each entry's class name; an entry missing or mapped to "" has none."""
        self._classes = {e: c for e, c in classes.items() if isinstance(e, str) and isinstance(c, str) and c}

    def set_class_laps(self, laps):
        """Each class's lap count as Race Control set it; display only, it never
        finishes a car."""
        self._class_laps = dict(laps)

    def class_of(self, entry):
        """The entry's class name, "" without one."""
        return self._classes.get(entry, "")

    def set_driver_name(self, entry, driver, name):
        """Show `name` for the driver registered as `driver` ("" for an entry without a
        sender); a falsy name removes it."""
        if name:
            self._names[(entry, driver)] = name
        else:
            self._names.pop((entry, driver), None)

    def display_name(self, entry, driver):
        return self._names.get((entry, driver), driver)

    def set_planned_drivers(self, names):
        """{entry: name} of the driver Race Control approved for the stint on air, shown
        while the entry's car has no driver from telemetry."""
        self._planned = dict(names)

    def _driver(self, entry, name):
        if name:
            return self.display_name(entry, name)
        planned = self._planned.get(entry, "")
        own = self.display_name(entry, planned) if planned else ""
        return own if own != planned else self.display_name(entry, "") or planned

    def retire(self, entry, on, now):
        """Mark a car retired (DNF), or undo it: the car then counts on from its last
        distance, under a red flag from the restart like every other car. Returns the entries whose estimate followed the retired car and ended."""
        self._advance(now)
        self._gaps_kept = False                    # the kept result's gaps no longer hold
        ent = self._entries.get(entry)
        ended = []
        grid = self._grid
        moved = grid is not None and entry in grid["rows"] and on != (entry in self._retired)
        if moved:
            grid["rev"] += 1                       # the held cars changed: a desk's order is stale
            lead = self._grid_lead({n: r["d"] for n, r in grid["rows"].items()})
        if on:
            self._retired.add(entry)
            self._est.pop(entry, None)
            self._early_preset.pop(entry, None)
            self._passed_preset.pop(entry, None)
            ended = [e for e, est in self._est.items() if est["ref"] == entry and not est.get("dc")]
            for e in ended:
                del self._est[e]
            if ent is not None:
                ent.resume, ent.waiting, ent.frozen, ent.early = False, False, None, None
                ent.passed = set()
                car = self._cars.get(ent.active)
                if car is not None:
                    car.counting, car.lap_ok, car.pending = False, False, None
        elif entry in self._retired:
            self._retired.discard(entry)
            if ent is not None and self._finished and self._ended is None and ent.finished_at is None:
                ent.finished_at = now              # a finish by hand classifies it where it stopped
            elif ent is not None and ent.distance is not None and self._red is not None \
                    and ent.finished_at is None \
                    and (ent.resumed is None or ent.resumed[0] != self._red_flags):   # not restarted yet
                row = self._grid["rows"].get(entry)
                if row is None:
                    row = self._add_row(ent, ent.distance)
                else:
                    self._insert(ent)
                ent.frozen = ent.distance = row["d"]
                ent.waiting = True
                if self._ended is None:            # after the end it stays on its grid row
                    self._restart_reinstated(ent)
            elif ent is not None and ent.distance is not None:
                ent.resume = True
        if moved and (self._red is not None or self._holding()) \
                and lead is not self._grid_lead({n: r["d"] for n, r in grid["rows"].items()}):
            self._regap([n for n in grid["rows"] if n in self._entries], keep=True)   # delays from the new leader
        self._settle_stoppage()
        return ended

    def _restart_reinstated(self, ent):
        """Count a reinstated car on: from the box exit it took while retired, else from
        where its car is."""
        out = next((c for c in self._cars.values() if c.entry == ent.entry
                    and c.retired_exit is not None and self._restart_car(ent, c)), None)
        car = self._cars.get(ent.active)
        exit_ = None
        if out is not None:
            exit_, out.retired_exit = out.retired_exit, None   # one exit restarts the car once
        if exit_ is not None and self._restart(ent, out, *exit_):
            ent.distance = self._raw(out, out.lap, out.s)   # the metres since the box exit
            ent.ts.append(out.t)
            ent.ds.append(ent.distance)
        elif car is not None and car.lap is not None and car.s is not None \
                and self._start(ent, car, car.t, ent.distance, car.lap, car.s, from_line=False):
            car.counting = False           # a release counts on from here

    def _out(self, ent):
        return ent.entry in self._retired

    def _restart(self, ent, car, t, lap, s):
        """Start a waiting entry from its anchor with `car` leaving the restart box at `t`."""
        old = self._cars.get(ent.active)
        stays = self._stays(ent, car)
        if old is not None and old is not car:
            old.counting = False
        if not self._start(ent, car, t, self._anchor_of(ent), lap, s, from_line=False):
            return False
        self._close_grid()                         # the first box exit fixes the restart point
        ent.distance = self._raw(car, lap, s)      # at the exit, though the car may have crossed since
        ent.active, ent.waiting, ent.held = car.conn, False, False
        ent.resumed = (self._red_flags, t, ent.distance)
        self._held_laps.pop(ent.entry, None)
        if self._grid is not None and ent.entry in self._grid["rows"]:
            self._grid["sent"][ent.entry] = t
        ent.road = ent.adjust if self._restart_mode == "keep" else None
        if self._stopped is not None:              # the first car out ends the stoppage
            self._close_stoppage(t)
            self._lobby_at = t
        into = self._restart_into()
        ent.tyre_log.append("restart")
        if into is not None and ent.lobby < into:
            self._changed(ent, t, lobby=into, stop=not stays, tyres=False)   # its next driver took over during the red flag
        else:
            ent.ts.append(t)
            ent.ds.append(ent.distance)
        return True

    def _restart_into(self):
        """The lobby a restart in the next stint moves every restarting team into; None
        for a restart in its own stint."""
        grid = self._grid
        return self._capped(grid["stint"] + 1) if grid is not None and grid["next"] else None

    def _restart_car(self, ent, car):
        """Whether `car` may restart the waiting team: a car of the restart lobby, or in a
        restart in the next stint any car of the team but the one it raced at the crash."""
        if car.restart_ready:
            return True
        if self._restart_into() is None:
            return False
        row = self._grid["rows"].get(ent.entry) or {}
        return car.conn != row.get("conn", ent.active) and car.conn != ent.active

    def _stays(self, ent, car):
        """Whether `car` carries the driver the team raced with at the crash."""
        row = self._grid["rows"].get(ent.entry) if self._grid is not None else None
        if row is not None and "conn" in row:
            return car.conn == row["conn"] or (bool(car.name) and car.name == row.get("driver"))
        old = self._cars.get(ent.active)
        return old is not None and (old is car or (bool(car.name) and old.name == car.name))

    def _close_grid(self):
        """Fix the restart point and order: each grid car's history after the point goes."""
        grid = self._grid
        if grid is None or not grid["open"]:
            return
        grid["open"] = False
        if grid["point"] is not None:
            for n in grid["rows"]:
                if n in self._entries:
                    self._cut_history(self._entries[n], grid["point"])

    def _restarting(self, ent):
        """A new session now is the restart lobby; a car retired under the red flag may be undone."""
        return ent.waiting or (self._out(ent) and self._red is not None)

    def _ghost(self, entry):
        """A row for a roster entry the race has not seen, with its preset corrections."""
        ent = _Entry(entry, None)
        ent.adjust, ent.pit_adjust, ent.rejoin = self._preset.get(entry, [0.0, 0, False])
        ent.lobby = self._restored.get(entry, 1)
        return ent

    @property
    def finished(self):
        return self._finished

    @property
    def lobby(self):
        """The field lobby: the newest stint lobby a team changed into."""
        return self._lobby

    def set_stints(self, count, final_laps):
        """Endurance: the event races `count` stint lobbies (None: not known), the last
        over `final_laps` laps of its counter (None: no count). Lobbies past the count,
        restored before it was known, are capped to it."""
        self._stints = count if type(count) is int and count > 0 else None
        self.lap_count = final_laps
        if self._stints is not None:
            self._restored = {n: self._capped(k) for n, k in self._restored.items()}
            for ent in list(self._entries.values()) + list(self._parked.values()):
                ent.lobby = self._capped(ent.lobby)
            self._lobby = self._capped(self._lobby)

    def lobbies(self):
        """{entry: lobby} of every team seen or restored, for `restore_lobbies` after a rebuild."""
        return dict(self._restored, **{e.entry: e.lobby for e in list(self._entries.values())
                                       + list(self._parked.values())})

    @property
    def lobby_start(self):
        """When the field lobby began, on this race's clock (None: not known)."""
        return self._lobby_at

    def restore_lobby_start(self, t):
        """Take back `lobby_start` after a rebuild; a non-number restores nothing."""
        if not isinstance(t, bool) and isinstance(t, (int, float)) and math.isfinite(t):
            self._lobby_at = float(t)

    def restore_lobbies(self, doc):
        """Take back `lobbies()` in a rebuilt race: each team keeps its lobby, capped at
        the stint count, a team seen later starts in lobby 1. A malformed doc restores
        nothing."""
        if not isinstance(doc, dict) or not all(
                isinstance(n, str) and n and type(k) is int and 1 <= k <= MAX_LOBBY for n, k in doc.items()):
            return
        self._restored = {n: self._capped(k) for n, k in doc.items()}
        self._lobby = max(self._restored.values(), default=1)
        for ent in list(self._entries.values()) + list(self._parked.values()):
            ent.lobby = self._restored.get(ent.entry, 1)

    def _capped(self, lobby):
        """`lobby`, never past the stint count, so no team's changes pass the final lobby."""
        return lobby if self._stints is None else min(lobby, self._stints)

    def take_lobbies_changed(self):
        """True once after a team changed lobby, so the service can keep `lobbies()`."""
        changed, self._lobbies_changed = self._lobbies_changed, False
        return changed

    def restart_begun(self):
        """Whether a car left the restart box since the latest crash's grid was built."""
        return self._grid is not None and bool(self._grid["sent"])

    def end_red_flag(self, now):
        """Race Control ends the race under the red flag: the standings shown now are the
        result, each listed car with a distance classified where they put it. ValueError,
        with nothing changed, outside a red flag, once a car of the restart left its box
        or after the finish."""
        if self._finished:
            raise ValueError("the race has finished")
        if self._red is None:
            raise ValueError("no red flag is on")
        if self.restart_begun():
            raise ValueError("the restart has begun: the race goes on from it")
        if self._finishing_at is not None:
            # After the leader's flag the held cars show no gaps: the flag classifies, as without the red flag.
            self._end_hold()
            self._finish(now)
            return
        self._advance(now)
        self._ended, self._finished = now, True

    def _end_hold(self):
        self._red = None
        for ent in self._entries.values():
            ent.waiting = False
        self._grid["open"] = self._grid["hold"] = False

    @property
    def result_frozen(self):
        """Whether the race ended under the red flag: the hold stays inside, no sample
        moves it, and retirements and corrections change it by the red flag rules."""
        return self._ended is not None

    def _not_ended(self):
        if self._ended is not None:
            raise ValueError("the race has finished")

    def red_flag(self, now, mode, dc=frozenset(), crash=None):
        """Freeze every entry; each continues from its anchor in the restart lobby. `dc`
        are the entries Race Control confirmed as disconnected before this press; a new
        crash records them on its grid. Once the restart began, `crash` must be "new" (a
        new grid from the race as it is now) or "repeat" (every car back on the crash's
        grid), else CrashChoiceNeeded and nothing changes."""
        if self._ended is not None:
            raise ValueError(RESULT_FROZEN)
        begun = self.restart_begun()
        if begun and crash not in ("new", "repeat"):
            raise CrashChoiceNeeded("the restart has begun: a new crash or the same restart again")
        choice = crash if begun else None
        self._advance(now)
        # Cars already held keep their restart lobby: a held car boxed at lap 0 shows no new
        # GT7 session (no counter drop), and GT7's loading flag also blinks at pit stops.
        boxed = {e.active for e in self._entries.values() if e.waiting}
        if choice == "repeat":
            self._repeat()
        elif choice == "new":
            self._red = None
        if self._red is None:
            self._red = {"at": now, "mode": mode}
        else:
            self._red["mode"] = mode
        self._red_flags += 1
        self._restart_mode = mode
        if self._stopped is None:                  # a second red flag keeps the first stoppage
            self._stopped = max((c.t for c in self._cars.values() if c.t is not None), default=now)
            self._silent_at = self._stopped
        self._red["silent_at"] = self._silent_at    # when the lobby went silent
        fresh = []
        self._early_preset.clear()
        self._passed_preset.clear()
        # The restart is every team's rejoin, and an open manual GO lapses unsettled.
        self._rejoin_lead.clear()
        for preset in self._preset.values():
            preset[2] = False
        for ent in list(self._entries.values()) + list(self._parked.values()):
            ent.rejoin, ent.lead_fix = False, None
        for ent in self._entries.values():
            ent.change_anchor = ent.change_stop = ent.early = None   # the restart lobby begins anew
            ent.passed = set()
            ent.relobby = False
            if ent.waiting or self._out(ent):
                continue                           # a second red flag keeps the first anchor
            ent.frozen = None                      # the restart decides the laps down
            est = self._est.get(ent.entry)
            if est is not None and est["on"] and ent.finished_at is None:
                ent.frozen, ent.waiting = est["held"] - ent.adjust, True
            elif ent.distance is not None and ent.finished_at is None:
                ent.frozen, ent.waiting = ent.distance, True
            if ent.frozen is not None:
                fresh.append(ent)
            car = self._cars.get(ent.active)
            if car is not None:
                car.counting = False
        for entry in self._est:
            self._rebase_estimate(entry)
        for car in self._cars.values():
            if car.conn not in boxed:
                car.restart_ready, car.retired_exit = False, None
            car.lap_ok, car.pending = False, None
        if not self._place_grid(fresh, dc, choice) and self._grid["red"] is not None:
            self._red = dict(self._grid["red"], mode=mode)   # the same crash keeps its plan
            self._grid["open"] = True
        self._grid["hold"] = False
        self._red["crash"] = self.crash
        self._grid["red"] = dict(self._red)

    def _place_grid(self, fresh, dc, choice=None):
        """A press while a grid car still waits and none counts again keeps the grid, and
        the cars frozen now join it; any other press is a new crash, built from every
        frozen entry. Race Control's `choice` overrides that. True for a new crash."""
        grid = self._grid
        rows = grid["rows"] if grid is not None else {}
        held = any(n in self._entries and n not in self._retired and self._entries[n].waiting
                   and self._entries[n] not in fresh for n in rows)
        new = not held or any(e.entry in rows and e.entry not in self._retired for e in fresh)
        if choice == "new" or (new and choice != "repeat"):
            self.crash += 1
            rows = {e.entry: e.frozen for e in self._entries.values() if e.frozen is not None}
            rows.update({e.entry: e.distance for e in self._entries.values()
                         if self._out(e) and e.distance is not None})
            lead = self._grid_lead(rows, skip=())
            self._grid = {"crash": self.crash, "red": None, "point": None, "point_by": None,
                          "rows": {n: {"d": d, "gap": self._frozen_gap(self._entries[n], lead, d),
                                       "dc": n in dc, **self._crash_car(self._entries[n])}
                                   for n, d in rows.items()},
                          "order": sorted(rows, key=lambda n: (-(rows[n] + self._entries[n].adjust), n)),
                          "sent": {}, "rev": (grid["rev"] if grid is not None else 0) + 1,   # never a desk's old one
                          "open": True, "hold": False, "hand": False, "repeats": 0,
                          "lobby": self._lobby_at, "stint": self._lobby, "next": False}
            return True
        for ent in fresh:
            if ent.entry not in grid["rows"]:
                self._add_row(ent, ent.frozen)
        return False

    def _repeat(self):
        """The same restart again: every car sent goes back to its grid row, its run since
        its box exit dropped, and the crash's stoppage and lobby hold again. Its pit stops
        stay counted."""
        grid = self._grid
        for n, out in grid["sent"].items():
            ent = self._entries.get(n)
            if ent is None:
                continue
            self._cut_history(ent, out, keep_t=False)
            ent.distance = grid["rows"][n]["d"]     # the freeze that follows holds it there
            ent.road = ent.pit_at = None            # a stop in the next restart is a new pit lane visit
        grid["sent"] = {}
        grid["rev"] += 1
        grid["repeats"] += 1
        self._reopen_stoppage(grid["red"]["silent_at"])   # the pause before the silence stays
        self._lobby_at = grid["lobby"]

    @staticmethod
    def _held_from(red):
        """When the crash stopped the race data: the silence, or the press while the field
        still sent."""
        return min(red["silent_at"], red["at"])

    def _crash_car(self, ent):
        """The connection and driver the team raced with when the crash put it on the grid."""
        car = self._cars.get(ent.active)
        return {"conn": ent.active, "driver": car.name if car is not None and car.name else None}

    def _add_row(self, ent, d):
        """Put `ent` on the grid at raw distance `d`, in the order where its distance puts it."""
        grid = self._grid
        lead = self._grid_lead({n: r["d"] for n, r in grid["rows"].items()})
        grid["rows"][ent.entry] = {"d": d, "gap": self._frozen_gap(ent, lead, d), "dc": False,
                                   **self._crash_car(ent)}
        self._insert(ent)
        return grid["rows"][ent.entry]

    def _insert(self, ent):
        """Put `ent`'s grid row in the order ahead of the first car its distance beats."""
        grid = self._grid
        order = [n for n in grid["order"] if n != ent.entry]
        shown = grid["rows"][ent.entry]["d"] + ent.adjust
        at = next((i for i, n in enumerate(order)
                   if n in self._entries and grid["rows"][n]["d"] + self._entries[n].adjust < shown),
                  len(order))
        order.insert(at, ent.entry)
        grid["order"] = order
        grid["rev"] += 1

    def _grid_lead(self, rows, skip=None):
        """The grid's leader for the delays: the furthest car racing with data, not one
        the restart point left at another moment (`skip`, the grid's unpicked cars)."""
        skip = set(self._grid.get("unpicked", ()) if self._grid else ()) if skip is None else skip
        held = [n for n in rows if n in self._entries and n not in self._retired and n not in skip
                and not self._estimated(self._entries[n])]
        if not held:
            return None
        return self._entries[max(held, key=lambda n: (rows[n] + self._entries[n].adjust, n))]

    def _frozen_gap(self, ent, lead, d):
        """Seconds `ent` at raw distance `d` was behind where `lead` passed that distance,
        Race Control's release delay; None outside their histories."""
        if lead is None:
            return None
        if ent is lead:
            return 0.0
        mine, theirs = self._time_at(ent, d), self._passed(lead, ent, d + ent.adjust)
        return None if mine is None or theirs is None else max(0.0, self._racing(mine) - theirs)

    def _regap(self, names, keep=False):
        """Each grid row in `names` takes its delay from the history at its distance, with
        the corrections as they are now; with `keep` a row the history cannot answer keeps
        its delay."""
        rows = self._grid["rows"]
        lead = self._grid_lead({n: r["d"] for n, r in rows.items()})
        for n in names:
            gap = self._frozen_gap(self._entries[n], lead, rows[n]["d"])
            if gap is not None or not keep:
                rows[n]["gap"] = gap

    def restart_point(self, t, rows, who):
        """Race Control's restart point at race clock `t`: each grid car in `rows`
        {entry: (raw distance, gap or None)} goes back to that distance and delay. The
        gaps may count from any car: the grid leader's own gap is taken off. A gap None,
        or every gap when the grid leader has none, comes from the history there.
        ValueError when no pick applies."""
        self._not_ended()
        grid, red = self._grid, self._red
        if red is None or grid is None:
            raise ValueError("no red flag is on")
        if not grid["open"]:
            raise ValueError("the restart has begun, the restart point is fixed")
        if t > self._held_from(red):
            raise ValueError("the restart point lies after the lobby went silent or the red flag")
        if self._lobby_at is not None and t < self._lobby_at:
            raise ValueError("the restart point lies before the lobby on air began")
        # The crash's stoppage starts at the point now: the pauses it recorded in its lobby go.
        self._pauses = [p for p in self._pauses if self._lobby_at is not None and p[0] < self._lobby_at]
        self._stopped = t
        picked = [n for n in rows if n in grid["rows"] and n in self._entries]
        for n in picked:
            grid["rows"][n]["d"] = float(rows[n][0])
        grid["unpicked"] = sorted(set(grid["rows"]) - set(picked))   # they keep their row, shown as estimated
        lead = self._grid_lead({n: r["d"] for n, r in grid["rows"].items()})
        base = rows[lead.entry][1] if lead is not None and lead.entry in picked else None
        self._regap([n for n in picked if base is None or rows[n][1] is None])
        for n in picked:
            if base is not None and rows[n][1] is not None:
                grid["rows"][n]["gap"] = max(0.0, float(rows[n][1]) - float(base))
        grid["point"], grid["point_by"] = t, who
        grid["rev"] += 1
        for n in picked:
            ent, d = self._entries[n], grid["rows"][n]["d"]
            if not ent.waiting:
                continue                           # a retired car keeps its own distance
            ent.frozen = d
            if self._estimated(ent):
                self._est[n]["held"] = d + ent.adjust
                self._rebase_estimate(n)
            else:
                ent.distance = d

    def set_restart_order(self, order, rev):
        """Race Control's restart order: exactly the cars `restart_places` lists, in a new
        sequence, against the grid revision `rev` the desk saw. Each car keeps its own
        delay and anchor. ValueError when the order does not apply."""
        self._not_ended()
        grid = self._grid
        if self._red is None or grid is None:
            raise ValueError("no red flag is on")
        if not grid["open"]:
            raise ValueError("the restart has begun, the restart order is fixed")
        if rev != grid["rev"]:
            raise RestartOrderStale("the restart order changed meanwhile")
        held = [p["entry"] for p in self.restart_places()]
        if len(order) != len(held) or set(order) != set(held):
            raise ValueError("the restart order must list every held car once")
        grid["order"] = list(order) + [n for n in grid["order"] if n not in held]
        grid["hand"] = True
        grid["rev"] += 1

    def set_restart_stint(self, next_stint):
        """Race Control's restart stint for the latest crash: its own stint N, or with
        `next_stint` stint N+1, where each team still running restarts with its next
        driver at its box exit, one pit stop for the change (none for a driver staying on).
        It may change until the first car of the restart left its box, and again for a
        repeat of a restart in its own stint. ValueError when it does not apply."""
        self._not_ended()
        grid = self._grid
        if grid is None or (self._red is None and not self._holding()):
            raise ValueError("no red flag is on")
        if self._stint_fixed():
            raise ValueError("the restart has begun, its stint is fixed")
        if next_stint:
            if not self.multi_lobby:
                raise ValueError("a single-lobby race restarts in its stint")
            if self._stints is None:
                raise ValueError("the stint count is not known yet")
            if grid["stint"] >= self._stints:
                raise ValueError("the last stint restarts in itself")
        grid["next"] = bool(next_stint)

    @property
    def restart_stint(self):
        """The stint lobby the latest crash restarts in; None without a crash."""
        if self._grid is None:
            return None
        return self._restart_into() or self._grid["stint"]

    def _stint_fixed(self):
        """A car of the crash's restart left its box, or a repeat follows a restart that
        moved teams into the next stint: the restart's stint stays."""
        return bool(self._grid["sent"]) or (self._grid["repeats"] > 0 and self._grid["next"])

    def _next_ok(self):
        grid = self._grid
        return self.multi_lobby and self._stints is not None and grid["stint"] < self._stints

    def _restart_order(self):
        """The grid's entries in Race Control's order, or by shown distance until it set one."""
        grid = self._grid
        if grid["hand"]:
            return grid["order"]
        adjust = {n: e.adjust for n, e in self._entries.items()}
        return sorted(grid["order"], key=lambda n: (-(grid["rows"][n]["d"] + adjust.get(n, 0.0)), n))

    def _hand_order(self, rows, ranked):
        """Under the red flag the held cars take the table slots they hold in Race
        Control's order; an interval to a new neighbour is the difference of the gaps,
        also when the car ahead has the longer one."""
        grid = self._grid
        if (self._red is None and not self._holding()) or grid is None or not grid["hand"] \
                or self._finishing_at is not None:
            return
        rank = {n: i for i, n in enumerate(grid["order"])}
        slots = [i for i in range(ranked) if rows[i]["waiting"] and rows[i]["entry"] in rank]
        before = [r["entry"] for r in rows]
        for i, row in zip(slots, sorted((rows[i] for i in slots), key=lambda r: rank[r["entry"]]), strict=True):
            rows[i] = row
        self._reinterval(rows, before, ranked, ("interval_s", "gap_s"), ("interval_time_s", "gap_time_s"))
        if rows and rows[0]["class"] is not None:
            seen = {}
            for row in rows:
                seen[row["class"]] = row["class_pos"] = seen.get(row["class"], 0) + 1
            cls_of = {r["entry"]: r["class"] for r in rows}
            for cls in seen:
                members = [r for r in rows[:ranked] if r["class"] == cls]
                self._reinterval(members, [n for n in before[:ranked] if cls_of[n] == cls], len(members),
                                 ("class_interval_s", "class_gap_s"),
                                 ("class_interval_time_s", "class_gap_time_s"))

    @staticmethod
    def _reinterval(rows, before, ranked, *pairs):
        """Recompute each interval in `pairs` of a row whose car ahead changed."""
        for i in range(ranked):
            if rows[i]["entry"] == before[i] and (not i or rows[i - 1]["entry"] == before[i - 1]):
                continue
            for key, by in pairs:
                a, b = rows[i][by], rows[i - 1][by] if i else None
                rows[i][key] = None if a is None or b is None else round(abs(a - b), 2)

    @staticmethod
    def _cut_history(ent, t, keep_t=True):
        """Drop `ent`'s history after time `t`, and its sample at `t` without `keep_t`."""
        cut = bisect.bisect_right if keep_t else bisect.bisect_left
        i, j = cut(ent.ts, t), cut(ent.cts, t)
        del ent.ts[i:], ent.ds[i:], ent.cts[j:], ent.cds[j:]
        ent.hist_rev += 1

    def restart_places(self):
        """The grid's cars in the restart order, retired cars left out: each with its
        shown distance, its laps and its own release delay."""
        if self._grid is None:
            return []
        out = []
        for n in self._restart_order():
            ent, row = self._entries.get(n), self._grid["rows"][n]
            if ent is None or n in self._retired:
                continue
            shown = row["d"] + ent.adjust
            out.append({"entry": n, "distance_m": round(shown, 1),
                        "laps": max(0, math.floor(shown / self.length)),
                        "delay_s": None if row["gap"] is None else round(row["gap"], 2), "dc": row["dc"],
                        "estimated": n in self._grid.get("unpicked", ())})
        return out

    def restart_go(self):
        """The GO countdowns' view of a staggered restart (#1436), from RED FLAG to the end
        of the hold: the crash and its run, and the held cars in the restart order with
        their class, delay and box exit. After the hold `ended`, so the exit that ended it
        still counts. None without a staggered restart's grid."""
        grid = self._grid
        if grid is None or self._restart_mode != "keep":
            return None
        return {"key": [grid["crash"], grid["repeats"]], "ended": self._ended is not None or self._red is None and not grid["hold"],
                "cars": [{"entry": p["entry"], "class": self.class_of(p["entry"]), "delay_s": p["delay_s"],
                          "sent": grid["sent"].get(p["entry"])} for p in self.restart_places()]}

    def change_go(self, now, skip=()):
        """The GO countdowns' view of a driver change (#1436), apart from the stint switch:
        per class, while its leader's car stands in its box, when it began standing; per
        entry, the newest box exit of its cars on a fresh lobby counter. The leader is the
        standing car no other car of its class was ahead of when it stopped; `skip`, quiet
        and retired cars do not count, and nothing stands under a red flag."""
        out = {}
        for c in self._cars.values():
            if c.entry is not None and c.box_exit is not None and c.box_exit[1] <= MAX_CHANGE_LAP:
                out[c.entry] = max(out.get(c.entry, c.box_exit[0]), c.box_exit[0])
        if self._red is not None:
            return {"refs": {}, "out": out}
        live = [e for e in self._entries.values() if e.entry not in skip and not self._out(e)
                and e.distance is not None and not self._estimated(e)]
        refs = {}
        for ent in live:
            car = self._cars.get(ent.active)
            stop = car.box_since if car is not None and car.in_box else None
            d = None if stop is None else self._distance_at(ent, stop)
            if d is None:
                continue
            cls = self.class_of(ent.entry)
            ahead = False
            for o in live:
                if o is not ent and self.class_of(o.entry) == cls and not self._quiet(o, now):
                    at = self._distance_at(o, stop)
                    ahead = ahead or (at is not None and at + o.adjust > d + ent.adjust)
            if not ahead and (cls not in refs or stop < refs[cls]):
                refs[cls] = stop
        return {"refs": refs, "out": out}

    def state(self, wall_offset):
        """The counting state of every team and car for a relay restart, each race time
        plus `wall_offset`; the crash state keeps the red flag and its grid."""
        return {"v": STATE_VERSION, "race": _kept(RACE_STATE, self, wall_offset),
                "entries": {n: _kept(ENTRY_STATE, e, wall_offset) for n, e in self._entries.items()},
                "cars": {c: _kept(CAR_STATE, car, wall_offset) for c, car in self._cars.items()}}

    def history_state(self, wall_offset):
        """Each team's distance history of the last KEEP_HISTORY_S before its newest point,
        one point per COARSE_STEP_S, for a relay restart: a red flag soon after it still
        finds where the leader passed a lapped car. Times relative to `base`, which is a
        race time plus `wall_offset`."""
        teams, base = {}, None
        for n, e in self._entries.items():
            last = self._last(e)
            if last is None:
                continue
            base = last[0] if base is None else min(base, last[0])
            pts, start = [], last[0] - KEEP_HISTORY_S
            i, j = bisect.bisect_left(e.cts, start), bisect.bisect_left(e.ts, start)
            for t, d in zip(list(e.cts[i:]) + e.ts[j:], list(e.cds[i:]) + e.ds[j:], strict=True):
                if t >= start and (not pts or t - pts[-1][0] >= COARSE_STEP_S):
                    pts.append((t, d))
            teams[n] = pts
        if base is None:
            return None
        return {"base": base + wall_offset,
                "teams": {n: [[round(t - base, 2) for t, _d in pts], [round(d, 2) for _t, d in pts]]
                          for n, pts in teams.items() if pts}}

    def history_rev(self):
        """Changes when a team's history was cut or moved, or a team came or went."""
        return tuple((n, e.hist_rev) for n, e in self._entries.items())

    @staticmethod
    def _kept_history(doc, wall_offset, entries):
        """{entry: (times, distances)} in race time from `history_state`'s doc; ValueError
        when malformed."""
        if doc is None:
            return {}
        if not isinstance(doc, dict) or not _num(doc.get("base")) or not isinstance(doc.get("teams"), dict):
            raise ValueError("not a history")
        out = {}
        for n, pts in doc["teams"].items():
            if n not in entries:
                continue                   # a team the state left out, such as a parked one
            if not isinstance(pts, list) or len(pts) != 2 \
                    or not all(isinstance(x, list) for x in pts) or len(pts[0]) != len(pts[1]) \
                    or not all(_num(x) for x in pts[0] + pts[1]) \
                    or any(b <= a for a, b in zip(pts[0], pts[0][1:], strict=False)):
                raise ValueError("not a history")
            out[n] = ([doc["base"] + t - wall_offset for t in pts[0]], list(pts[1]))
        return out

    def restore_state(self, doc, wall_offset):
        """Take back `state()` in a rebuilt race before any car sends; each race time is
        wall time minus `wall_offset`. The actions file's corrections and rejoin marks,
        already given to this race, go to the teams it restores. False, with nothing
        restored, for a malformed doc."""
        try:
            if not isinstance(doc, dict) or doc.get("v") != STATE_VERSION or not all(
                    isinstance(doc.get(k), dict) for k in ("race", "entries", "cars")):
                raise ValueError("not a race state")
            race = types.SimpleNamespace()
            _taken(RACE_STATE, doc["race"], race, wall_offset)
            entries, cars = {}, {}
            for n, kept in doc["entries"].items():
                if not isinstance(kept, dict):
                    raise ValueError("not a team")
                ent = entries[n] = _Entry(n, None)
                _taken(ENTRY_STATE, kept, ent, wall_offset)
                ent.cts, ent.cds = array("d", ent.cts), array("d", ent.cds)
            for c, kept in doc["cars"].items():
                if not isinstance(kept, dict):
                    raise ValueError("not a car")
                car = cars[c] = _Car(c, "")
                _taken(CAR_STATE, kept, car, wall_offset)
                car.odo_cut = True
            for n, (ts, ds) in self._kept_history(doc.get("history"), wall_offset, entries).items():
                ent = entries[n]
                end = ent.ts[0] if ent.ts else ent.cts[-1] if ent.cts else math.inf
                pts = {t: d for t, d in zip(ts, ds, strict=True) if t < end}
                pts.update(zip(ent.cts, ent.cds, strict=True))   # the state's own newest coarse point
                ent.cts = array("d", sorted(pts))
                ent.cds = array("d", (pts[t] for t in ent.cts))
        except (ValueError, TypeError, AttributeError):
            return False
        teams = {**self._entries, **entries}
        if any(getattr(race, k) not in (None, *teams) for k, kind in RACE_STATE.items() if kind == "team"):
            return False
        for k, kind in RACE_STATE.items():
            v = getattr(race, k)
            setattr(self, k, teams.get(v) if kind == "team" and v is not None else v)
        self._gaps_kept = self._finished and bool(self._final_gaps)
        for n, ent in entries.items():
            ent.adjust, ent.pit_adjust, ent.rejoin = self._preset.pop(n, [0.0, 0, False])
            self._early_preset.pop(n, None)
            self._passed_preset.pop(n, None)
            self._restored[n] = ent.lobby
        self._entries.update(entries)
        self._cars.update(cars)
        return True

    def crash_state(self, wall_offset):
        """The crash for a relay restart: the red flag, the grid and the held cars, every
        time as race clock plus `wall_offset`; None without a grid."""
        grid = self._grid
        if grid is None:
            return None

        def wall(t):
            return None if t is None else t + wall_offset

        def red(r):
            return None if r is None else dict(r, at=wall(r["at"]), silent_at=wall(r["silent_at"]))
        held = [n for n in grid["order"] if n in self._entries and self._entries[n].waiting
                and n not in self._retired]
        laps = {}
        for n in held:
            car = self._cars.get(self._entries[n].active)
            if car is not None and car.restart_ready:
                continue
            if car is not None and car.lap is not None:
                laps[n] = car.lap                  # still in its old session: a lower counter is the new one
            elif n in self._held_laps:
                laps[n] = self._held_laps[n]       # no counter seen since the last restore
        return {"crash": self.crash, "red_flags": self._red_flags, "mode": self._restart_mode,
                "red": red(self._red), "stopped_wall": wall(self._stopped),
                "grid": {"crash": grid["crash"], "red": red(grid["red"]), "point_wall": wall(grid["point"]),
                         "point_by": grid["point_by"],
                         "rows": {n: dict(r) for n, r in grid["rows"].items()}, "order": list(grid["order"]),
                         "sent_wall": {n: wall(t) for n, t in grid["sent"].items()}, "rev": grid["rev"],
                         "open": grid["open"], "hold": grid["hold"], "hand": grid["hand"],
                         "repeats": grid["repeats"],
                         "lobby_wall": wall(grid["lobby"]), "unpicked": list(grid.get("unpicked", ())),
                         "stint": grid["stint"], "next": grid["next"]},
                "waiting": held, "held_laps": laps, "ended_wall": wall(self._ended)}

    def restore_crash(self, doc, wall_offset):
        """Take back a `crash_state` after a relay restart, its times on this race's clock
        `wall_offset` behind the wall. Each held car waits at its grid row for its restart
        session; ValueError, with nothing changed, when the doc is malformed."""
        c = _parse_crash(doc, wall_offset)
        if self.length is None:
            raise ValueError("the crash needs the track's line")
        grid = c["grid"]
        if grid["stint"] is None:
            grid["stint"] = self._lobby            # an older state: the field lobby restored before it
        self.crash, self._red_flags, self._restart_mode = c["crash"], c["red_flags"], c["mode"]
        self._red, self._stopped, self._grid = c["red"], c["stopped"], grid
        self._silent_at = (c["red"] or grid["red"] or {}).get("silent_at")
        if self._lobby_at is None or grid["stint"] >= self._lobby:   # a later lobby keeps its own start
            self._lobby_at = min(grid["sent"].values()) if grid["sent"] else grid["lobby"]
        for n, row in grid["rows"].items():
            ent = self._entries.get(n) or self._adopt(n)
            if n in c["waiting"]:
                ent.distance = ent.frozen = row["d"]
                ent.waiting = True
            elif n in self._retired and ent.distance is None:
                ent.distance = row["d"]            # an undone retirement takes its grid row
        self._held_laps = dict(c["held_laps"])
        self._settle_hold()
        if c["ended"] is not None:
            self._ended, self._finished = c["ended"], True
        self._crash_seen = self._crash_key()

    def take_crash_changed(self):
        """True once after each change of `crash_state`, but for the silence following a
        car still in its session, which moves with every sample."""
        key = self._crash_key()
        changed, self._crash_seen = key != self._crash_seen, key
        return changed

    def _crash_key(self):
        state = self.crash_state(0.0)
        if state is not None:
            for red in (state["red"], state["grid"]["red"]):
                if red is not None:
                    red["silent_at"] = None
        return state

    @property
    def red_flagged(self):
        return self._red is not None and self._ended is None

    @property
    def restart_mode(self):
        return self._restart_mode

    def set_restart_mode(self, mode):
        """Override the restart for entries still waiting to resume."""
        self._not_ended()
        self._restart_mode = mode
        if self._red is not None:
            self._red["mode"] = mode
            self._grid["red"] = dict(self._red)

    def release(self, now):
        """End the red flag mode. An entry whose car is still in the session it raced in
        (a mis-press, or a suspension the lobby drove through) counts on from where it
        is; one waiting in a restart lobby resumes when it leaves the box."""
        self._not_ended()
        self._red = None
        self._close_grid()
        for ent in self._entries.values():
            car = self._cars.get(ent.active)
            if ent.waiting and car is not None and not car.restart_ready and car.lap is not None \
                    and not self._quiet(ent, now):   # a quiet sender may still join the restart lobby
                if car.line is None and not self._start(ent, car, car.t, ent.distance, car.lap, car.s,
                                                        from_line=False):
                    continue                       # a relay restart left it no count: on from its grid row
                car.counting, ent.waiting = True, False
                self._held_laps.pop(ent.entry, None)
        if self._grid is not None:
            self._grid["hold"] = any(ent.waiting for ent in self._grid_cars())
        self._settle_stoppage()

    def _grid_cars(self):
        """The grid's entries still racing."""
        return [self._entries[n] for n in self._grid["rows"] if n in self._entries and n not in self._retired]

    def _holding(self):
        return self._grid is not None and self._grid["hold"]

    def _settle_hold(self):
        """The hold after Restart released ends once no grid car waits or the first car
        sent has driven a lap since its box exit; a sent car a relay restart brought back
        without that exit ends it too."""
        if not self._holding():
            return
        cars = self._grid_cars()
        sent = [e for e in cars if e.entry in self._grid["sent"] and not e.waiting]
        first = min((e for e in sent if e.distance is not None), key=lambda e: self._grid["sent"][e.entry],
                    default=None)
        if not any(e.waiting for e in cars) or any(e.resumed is None for e in sent) or (
                first is not None and first.distance - first.resumed[2] >= self.length):
            self._grid["hold"] = False

    def _reopen_stoppage(self, t):
        """A stoppage from `t` on, in place of what the recorded ones held after it."""
        self._pauses = [(a, min(b, t)) for a, b in self._pauses if a < t]
        self._stopped = t

    def _settle_stoppage(self, end=None):
        """Drop an open stoppage that no car in a restart lobby waits out: the field
        raced on in its own lobby. `end` (a finish) closes one still running there."""
        if self._stopped is None:
            return
        waited = self._red is not None or any(
            e.waiting and not self._out(e) and c is not None and c.restart_ready
            for e in self._entries.values() for c in [self._cars.get(e.active)])
        if end is not None and waited:
            self._close_stoppage(end)
        elif not waited:
            self._stopped = None

    def _close_stoppage(self, t):
        """End the stoppage at sample time `t`, the time base it began on."""
        if t > self._stopped:
            self._pauses.append((self._stopped, t))
        self._stopped = None

    def take_laps(self, now=None):
        """The timed laps not handed out yet: {entry, driver, ms, lap, t, valid?}, `t` the
        race clock at the line. `valid` is True once GT7 took the lap as best lap, False
        when GT7 kept a slower best lap or none, absent for a slower lap. A lap waits for
        that verdict until the car's own samples closed its window, at most LAP_HOLD_MAX_S
        after its line at `now`; without `now` every lap is handed out."""
        laps, keep = [], []
        for lap in self._lap_times:
            ready = now is None or "valid" in lap or lap.get("_closed") or now - lap["t"] > LAP_HOLD_MAX_S
            (laps if ready else keep).append(lap)
        self._lap_times.clear()
        self._lap_times.extend(keep)
        return [{k: v for k, v in lap.items() if k != "_closed"} for lap in laps]

    def take_used_rejoins(self):
        """The entries whose rejoin mark was consumed since the last call."""
        used, self._used_rejoins = self._used_rejoins, []
        return used

    def rejoin(self, entry, on):
        self._not_ended()
        ent = self._entries.get(entry) or self._parked.get(entry)
        if ent is None:
            self._preset.setdefault(entry, [0.0, 0, False])[2] = bool(on)
        else:
            ent.rejoin = bool(on)

    def rejoin_lead(self, entry, on):
        """A rejoin of the leader on Race Control's GO: the team counts from the lobby end,
        where the first other team's car stops, also when it leaves its box before that."""
        (self._rejoin_lead.add if on else self._rejoin_lead.discard)(entry)

    def correct(self, entry, metres=0.0, pit_stops=0):
        """Add metres and pit stops; an entry without data yet gets them on arrival. Under
        the red flag the grid delays follow the metres."""
        self._gaps_kept = False                    # the kept result's gaps no longer hold
        ent = self._entries.get(entry) or self._parked.get(entry)
        if ent is None:
            preset = self._preset.setdefault(entry, [0.0, 0, False])
            preset[0] += metres
            preset[1] += pit_stops
        else:
            grid = self._grid
            moves = metres and (self._red is not None or self._holding()) and grid is not None \
                and entry in grid["rows"]
            if moves:
                dists = {n: r["d"] for n, r in grid["rows"].items()}
                before = self._grid_lead(dists)
            ent.adjust += metres
            ent.pit_adjust += pit_stops
            if moves:
                lead = ent in (before, self._grid_lead(dists))
                self._regap([n for n in (grid["rows"] if lead else [entry]) if n in self._entries], keep=True)
                grid["rev"] += 1                   # its place may move: a desk's order is stale

    def estimate(self, entry, ref, seconds, now, ahead=False):
        """Show the quiet `entry` `seconds` behind `ref`, or ahead of it, until its data
        returns; setting it again replaces it. ValueError when it cannot apply."""
        ent, other = self._entries.get(entry), self._entries.get(ref)
        if entry == ref:
            raise ValueError("an entry cannot follow itself")
        self._not_dc(entry)
        if ent is None and entry not in self._roster and entry not in self._parked:
            raise ValueError("that entry is not in the race")
        if entry in self._retired or ref in self._retired:
            raise ValueError("no estimate for or behind a retired car")
        if other is None or other.distance is None or self._quiet(other, now):
            raise ValueError("the reference needs a car with data")
        if self._red is not None:
            raise ValueError("no estimate under a red flag")
        if self._finished or (ent is not None and ent.finished_at is not None) \
                or other.finished_at is not None:
            raise ValueError("no estimate after the flag")
        if ent is None:
            ent = self._adopt(entry)
        self._est[entry] = {"ref": ref, "seconds": float(seconds), "ahead": bool(ahead),
                            "held": None, "lag": float(seconds), "on": False}
        self._advance(now)
        if self._quiet(ent, now) and not self._est[entry]["on"]:
            del self._est[entry]
            raise ValueError("the reference has no distance to follow yet")

    def _adopt(self, entry):
        """The entry, created or taken back from the parked ones, without a car yet."""
        if entry in self._parked:
            ent = self._entries[entry] = self._parked.pop(entry)
            ent.active = None
        else:
            ent = self._entries[entry] = _Entry(entry, None)
            ent.adjust, ent.pit_adjust, ent.rejoin = self._preset.pop(entry, [0.0, 0, False])
            ent.lobby = self._restored.get(entry, 1)
            kept = self._early_preset.pop(entry, None)
            if kept is not None:
                ent.early = dict(kept, exit=None)
            ent.passed_in, passed = self._passed_preset.pop(entry, (None, ()))
            ent.passed = set(passed)
        return ent

    def clear_estimate(self, entry):
        """Remove an entry's estimate; False when it had none. ValueError after the end
        under the red flag."""
        if self._ended is not None:
            raise ValueError("no estimate after the flag")
        self._not_dc(entry)
        return self._est.pop(entry, None) is not None

    def _not_dc(self, entry):
        if (self._est.get(entry) or {}).get("dc"):
            raise ValueError("that car is disconnected: withdraw its DC first")

    def dc_estimate(self, entry, at, now):
        """Stop the estimate of the disconnected `entry` where it showed the car at time
        `at`, at the earliest where it took over or a red flag or restart point last put
        it, with the reference's corrections as they are now; under a red flag where it holds. One still
        waiting for the car to go quiet stays off. False without an estimate."""
        self._advance(now)
        est = self._est.get(entry)
        if est is None:
            return False
        if est.get("dc"):
            raise ValueError("that car's estimate is already stopped")
        if est["on"]:
            est["pre_dc"] = est["held"]                # a DC leaves the lag alone
        if est["on"] and est.get("trail") and at < now and self._red is None:
            est["held"] = self._least_shown(est, at, now) + self._ref_adjust(est)
        est["dc"] = True
        return True

    def _least_shown(self, est, at, now):
        """The least the estimate showed from `at` to `now`, less the reference's
        corrections: between notes that follow the reference, its history on a fixed grid,
        so an earlier `at` never gives more."""
        trail, ref = list(est["trail"]), self._entries.get(est["ref"])
        i = bisect.bisect_right([p[0] for p in trail], at) - 1
        least = est["held"] - self._ref_adjust(est)          # what it shows now
        for j in range(max(i, 0), len(trail)):
            t0, raw, follow = trail[j]
            if not (j == i and follow):                 # a following note before `at` was passed by then
                least = min(least, raw)
            if not follow or ref is None:
                continue
            end = trail[j + 1][0] if j + 1 < len(trail) else now
            k = math.ceil(t0 / TRAIL_STEP_S)
            if j == i:
                k = max(k, math.floor(at / TRAIL_STEP_S))
            while k * TRAIL_STEP_S <= end:
                x = k * TRAIL_STEP_S
                d = self._distance_at(ref, self._wall(self._racing(x) - est["seconds"]))
                if d is not None and est["ahead"]:
                    mid = self._distance_at(ref, x)
                    d = None if mid is None else 2 * mid - d
                if d is not None:
                    least = min(least, d)
                k += 1
        return least

    def thaw_dc(self, entry):
        """The withdrawn DC of `entry`: its estimate shows what it showed at the DC, under
        a red flag or after one its frozen grid distance, and follows its reference again
        where it can."""
        est = self._est.get(entry) or {}
        est.pop("dc", None)
        pre = est.pop("pre_dc", None)
        if pre is not None:
            est["held"] = pre

    def thaw_refusal(self, entry):
        """Why the DC of `entry` cannot be withdrawn, None when it can."""
        est = self._est.get(entry)
        if est is not None and est.get("dc") and est["ref"] in self._retired:
            return "no estimate for or behind a retired car"
        return None

    def _ref_adjust(self, est):
        ref = self._entries.get(est["ref"])
        return ref.adjust if ref is not None else 0.0

    def _keep_trail(self, est, now, follow):
        """Note what the estimate shows now, less the reference's corrections, and whether
        it follows the reference's history, for TRAIL_S."""
        raw = est["held"] - self._ref_adjust(est)
        trail = est.get("trail")
        if trail is None:
            trail = est["trail"] = self._new_trail()
        if not trail or now - trail[-1][0] >= TRAIL_NOTE_S:
            trail.append((now, raw, follow))
        while len(trail) > 1 and trail[1][0] <= now - TRAIL_S:
            trail.popleft()

    @staticmethod
    def _new_trail():
        return collections.deque()

    def _rebase_estimate(self, entry):
        """A red flag or restart point put the estimate of `entry` anew: a DC dated earlier
        stops it where it shows now, and a withdrawal no longer restores the old distance."""
        est = self._est[entry]
        est.pop("pre_dc", None)
        if est["held"] is not None:
            est["trail"] = self._new_trail()
            est["trail"].append((-math.inf, est["held"] - self._ref_adjust(est), False))

    def _dc_stopped(self, ent):
        """An estimated car whose DC stopped its estimate."""
        return self._estimated(ent) and bool(self._est[ent.entry].get("dc"))

    def take_ended_estimates(self):
        """The entries whose estimate their returning data ended since the last call."""
        ended, self._ended_est = self._ended_est, []
        return ended

    def take_dropped_estimates(self):
        """The entries whose armed estimate their car's data dropped since the last call:
        the car sent again before it ever went quiet."""
        dropped, self._dropped_est = self._dropped_est, []
        return dropped

    def _advance(self, now):
        """Move each estimate of a quiet car with its reference; it holds under a red
        flag, after the flag and while the reference is quiet or waiting to restart."""
        for entry, est in list(self._est.items()):
            ent, ref = self._entries.get(entry), self._entries.get(est["ref"])
            follow = False
            if ent is not None and est["held"] is not None and not self._quiet(ent, now):
                del self._est[entry]                   # its data returned, on any connection
                self._ended_est.append(entry)
                continue
            if ent is None or not self._quiet(ent, now):
                est["on"] = False
                continue
            if est.get("dc"):
                continue
            if ref is not None and ref.distance is not None and self._red is None \
                    and not self._finished and ent.finished_at is None \
                    and ref.finished_at is None and not ref.waiting and not self._quiet(ref, now):
                at = self._follow(ref, est["seconds"], est["ahead"], now)
                if at is not None:
                    est["held"], est["lag"] = at[0], at[1]
                    follow = True
            est["on"] = est["held"] is not None
            if est["on"]:
                self._keep_trail(est, now, follow)

    def _follow(self, ref, seconds, ahead, now):
        """(shown distance, lag, whole) of a car `seconds` behind `ref`, or ahead of it,
        now; before `ref`'s history covers `seconds` it holds at its first distance and
        `whole` is False. None without a history."""
        d = self._distance_at(ref, self._wall(self._racing(now) - seconds))
        lag, whole = seconds, d is not None
        first = self._first(ref)
        if d is None and first is not None:
            d, lag = first[1], now - first[0]
        if d is None:
            return None
        if ahead:
            d = 2 * ref.distance - d
        return d + ref.adjust, lag, whole

    def sending(self, entry, now):
        """Whether `entry` counts from a car whose last sample came within SENDING_S."""
        ent = self._entries.get(entry)
        car = self._cars.get(ent.active) if ent is not None else None
        return car is not None and ent.distance is not None and car.t is not None and now - car.t <= SENDING_S

    def gap_metres(self, entry, ref, seconds, now, ahead=False):
        """The distance correction that puts `entry`, a car that still sends, `seconds`
        behind `ref` now, or ahead of it. It changes nothing; ValueError where an estimate
        could not apply either."""
        ent, other = self._entries.get(entry), self._entries.get(ref)
        if entry == ref:
            raise ValueError("an entry cannot follow itself")
        if self._finished or (ent is not None and ent.finished_at is not None) \
                or (other is not None and other.finished_at is not None):
            raise ValueError("no estimate after the flag")
        if self._red is not None:
            raise ValueError("no estimate under a red flag")
        if entry in self._retired or ref in self._retired:
            raise ValueError("no estimate for or behind a retired car")
        if ent is None or ent.distance is None or self._quiet(ent, now):
            raise ValueError("that car sends no data: give it an estimate as a quiet car")
        if other is None or other.distance is None or self._quiet(other, now):
            raise ValueError("the reference needs a car with data")
        at = self._follow(other, float(seconds), ahead, now)
        if at is None or not at[2]:
            raise ValueError("the reference's history does not reach that far back yet")
        return at[0] - (ent.distance + ent.adjust)

    def take_early_exits(self):
        """The entries whose next car left its box before the old car stood, since the last call."""
        new, self._new_early = self._new_early, []
        return new

    def dismiss_early(self, entry):
        """Race Control keeps the team on its old car; False when it has no early box exit.
        An old driver who stayed on into the next lobby meanwhile changes there now, like
        `override_change` onto the old car."""
        ent = self._entries.get(entry)
        if ent is None or ent.early is None:
            kept = self._early_preset.pop(entry, None)
            if kept is not None and kept["conn"] is not None:
                self._passed_preset[entry] = (self._lobby, {kept["conn"]})
            return kept is not None
        passed = self._early_conns(ent)
        ent.early = None
        car = self._cars.get(ent.active)
        if ent.relobby and car is not None and car.t is not None:
            self.override_change(entry, car.conn, car.t)
        ent.passed, ent.passed_in = passed, self._lobby
        return True

    def _early_conns(self, ent):
        """The connections of the team's open mark's early car, as saved and as found."""
        return {c for c in (ent.early["conn"], getattr(self._early_car(ent), "conn", None)) if c is not None}

    def _passed_over(self, ent):
        """The connections Race Control passed over for the team's old car, while the
        field is still in the lobby it decided in; the next lobby drops them."""
        if ent.passed and self._lobby > ent.passed_in:
            ent.passed = set()
        return ent.passed

    def early_marks(self):
        """{entry: {conn, old, driver, old_driver}} of every open early box exit, to keep
        over a relay restart: the early and the old car's connections and drivers' names."""
        marks = {e.entry: {k: e.early[k] for k in ("conn", "old", "driver", "old_driver")}
                 for e in self._entries.values() if e.early is not None}
        return dict(self._early_preset, **marks)

    def restore_early(self, doc):
        """Take back `early_marks()` in a rebuilt race, before any car sends: the early car
        stays inactive until Race Control decides. A bare driver name, an older relay's
        mark, has no connections. A malformed doc restores nothing."""
        def text(v, empty=False):
            return isinstance(v, str) and (bool(v) or empty) or (empty and v is None)
        if not isinstance(doc, dict):
            return
        doc = {n: {"driver": m} if isinstance(m, str) else m for n, m in doc.items()}
        if not all(text(n) and isinstance(m, dict) and text(m.get("driver"))
                   and all(text(m.get(k), True) for k in ("conn", "old", "old_driver")) for n, m in doc.items()):
            return
        self._early_preset.update({n: {k: m.get(k) for k in ("conn", "old", "driver", "old_driver")}
                                   for n, m in doc.items()})

    def _team(self, ent):
        return [c for c in self._cars.values() if c.entry == ent.entry]

    def _is_old(self, ent, car):
        """Whether `car` is the old car of the team's open mark: the active car, else the
        old connection, else, while no car counts, or while the counting one was quiet at
        the car's last sample and the car's spot continues it, the one other car carrying
        the old driver's name that is not the early car. A name shared with the early driver tells only once
        the early connection sends; a mark without the old name takes, once the early
        driver sends, the one other car."""
        e = ent.early
        if car.conn in (e["old"], ent.active):
            return True
        if e["old_driver"] is not None and e["old_driver"] == e["driver"] and e["conn"] not in self._cars:
            return False
        if ent.active is not None:
            old = self._cars.get(ent.active)
            if car.t is None or car.s is None or e["old_driver"] is None or not self._quiet(ent, car.t) \
                    or not self._continues(ent, old, car.t, car.lap, car.s):
                return False
            return [c for c in self._team(ent) if c.conn != ent.active and c.name == e["old_driver"]
                    and not self._is_early(ent, c)] == [car]
        others = [c for c in self._team(ent) if c.conn != e["conn"]]
        if e["old_driver"] is not None:
            named = [c for c in others if c.name == e["old_driver"]]
        elif any(c.name == e["driver"] for c in others):
            named = [c for c in others if c.name != e["driver"]]
        else:
            return False
        return named == [car]

    def passed_marks(self):
        """{entry: {lobby, conns}} of the early cars Race Control passed over for the old
        car in the field lobby `lobby`, while the field is still in it, to keep over a
        relay restart."""
        marks = {e.entry: {"lobby": e.passed_in, "conns": sorted(self._passed_over(e))}
                 for e in self._entries.values() if self._passed_over(e)}
        kept = {n: {"lobby": lobby, "conns": sorted(c)} for n, (lobby, c) in self._passed_preset.items()
                if lobby >= self._lobby}
        return dict(kept, **marks)

    def restore_passed(self, doc):
        """Take back `passed_marks()` in a rebuilt race after `restore_lobbies`, before any
        car sends. An older relay's list of connections, or {connection: lap}, counts for
        the current field lobby. A malformed doc restores nothing."""
        def conns(c):
            if isinstance(c, dict) and set(c) == {"lobby", "conns"}:
                return conns(c["conns"]) if type(c["lobby"]) is int else None
            if isinstance(c, dict) and all(v is None or (type(v) is int and v >= 0) for v in c.values()):
                c = list(c)
            ok = isinstance(c, list) and c and all(isinstance(x, str) and x for x in c)
            return set(c) if ok else None
        if not isinstance(doc, dict) or not all(isinstance(n, str) and n and conns(c) for n, c in doc.items()):
            return
        self._passed_preset.update({n: (min(c["lobby"], self._lobby) if isinstance(c, dict) and "conns" in c else self._lobby, conns(c))
                                    for n, c in doc.items()})

    def _by_name(self, ent):
        """The team's cars that may be the early car by its driver's name: the early
        connection unseen, not the old car's connection."""
        e = ent.early
        if e["conn"] in self._cars:
            return []
        return [c for c in self._team(ent) if c.name == e["driver"] and c.conn not in (e["old"], ent.active)]

    def _is_early(self, ent, car):
        """Whether `car` is the team's early car: its connection, else the one car of the
        team that carries its driver's name."""
        e = ent.early
        if e is None:
            return False
        if car.conn == e["conn"]:
            return True
        named = self._by_name(ent)
        return len(named) == 1 and named[0] is car

    def _waits(self, ent, car):
        """Whether `car` takes nothing over while the team's mark is open: every car but
        the old one, until Race Control decides."""
        return ent.early is not None and not self._is_old(ent, car)

    def _early_car(self, ent):
        """The team's early car as `_is_early` knows it, None while it cannot be told."""
        return next((c for c in self._cars.values() if c.entry == ent.entry and self._is_early(ent, c)), None)

    def _anchors(self, ent):
        """The Change now anchors that still place the team's early car, the box exit first."""
        car = self._early_car(ent)
        if car is None:
            return []
        out = []
        for anchor in ("exit", "stop"):
            try:
                self._backdate(ent, car, anchor)
            except ValueError:
                continue
            out.append(anchor)
        return out + ["now"]

    def override_change(self, entry, conn, now, anchor="now"):
        """Make `conn` the team's active connection; False (nothing changed) when it is no
        car of the team or has sent no position. `anchor` says from where it counts: "now"
        from the current distance; only the car of an early box exit takes "stop" (where
        the old car stood in its box) or "exit" (the team's distance at its box exit),
        each plus the metres it drove since then, up to the team's flag. A backdated
        anchor rewrites the team's history from there. Without one it is a
        driver change into the team's next lobby when the active car's counter dropped,
        when it is the car of an early box exit, or when another connection runs a fresh
        lobby counter or one below the active car's; else it only counts on from here.
        While the team's mark is open any pick but the old car is the driver change and
        the old car keeps the team as it is, the mark gone. ValueError for an anchor it
        cannot place."""
        if anchor not in CHANGE_ANCHORS:
            raise ValueError("anchor is now, stop or exit")
        ent, car = self._entries.get(entry), self._cars.get(conn)
        if self._ended is not None or ent is None or car is None or car.entry != entry or car.s is None:
            return False
        if anchor != "now" and not self._is_early(ent, car):
            raise ValueError("only the car of an early box exit counts from a box stop or exit")
        keep = ent.early is not None and self._is_old(ent, car)
        marked = ent.early is not None and not keep
        passed = self._early_conns(ent) if keep else set()
        if ent.distance is None:
            if ent.early is None or ent.active is not None:
                return False
            ent.active, ent.early = conn, None     # no distance to carry: it counts like a late sender
            if marked:
                ent.lobby, ent.pit_stops = self._capped(ent.lobby + 1), ent.pit_stops + 1
                ent.tyre_log.append("change")
                self._lobbies_changed = True
            return True
        old = self._cars.get(ent.active)
        change = ent.relobby or ent.held or marked or (not keep and conn != ent.active and car.lap is not None and (
            car.lap <= MAX_CHANGE_LAP or (old is not None and old.lap is not None and car.lap < old.lap)))
        base, since = ent.distance, None
        if anchor != "now":
            base, since, way = self._backdate(ent, car, anchor)
            change = True
        if not self._start(ent, car, now, base, car.lap, car.s, from_line=False):
            return False
        if old is not None and old is not car:
            old.counting = False
        ent.active = conn
        if keep:
            ent.early = None
        if since is not None:
            self._cut_history(ent, since)
            for t, d in way:
                last = self._last(ent)
                if (last is None or last[0] < t) and t < now:
                    ent.ts.append(t)
                    ent.ds.append(d)
        if change:
            out = car.box_exit[0] if anchor == "stop" and car.box_exit is not None \
                and car.box_exit[0] > since else None
            self._changed(ent, now, box_exit=out)
            if since is not None and out is None:
                ent.stall = None                   # no stand between the anchor and the car's way
        ent.passed, ent.passed_in = passed, self._lobby
        return True

    def _backdate(self, ent, car, anchor):
        """(distance now, anchor time, [(time, distance)] since) of a change counted from
        the old car's box stop or the early car's box exit, up to the team's flag."""
        if self._red is not None:
            raise ValueError("no backdated change under a red flag")
        if anchor == "stop":
            if ent.change_anchor is None:
                raise ValueError("the old car has not stood in its box")
            since, base = ent.change_stop, ent.change_anchor
        else:
            exit_ = ent.early["exit"]
            if exit_ is None:
                raise ValueError("that car has not left its box")
            since, base = exit_[0], self._distance_at(ent, exit_[0])
            if base is None:
                raise ValueError("the team has no distance at that box exit")
        way = self._odo_since(car, since, ent.finished_at)
        if way is None:
            raise ValueError("that car's way back to that point is no longer kept")
        return base + way[-1][1], since, [(t, base + m) for t, m in way]

    def _odometer(self, car, t, s):
        """Add the metres along the line since the car's last located sample; a jump no
        car can drive, such as a session load, adds none."""
        if car.odo_at is not None:
            half = self.length / 2
            step = (s - car.odo_at[1] + half) % self.length - half
            if abs(step) <= MAX_SPEED_MPS * (t - car.odo_at[0]) + STEP_SLACK_M:
                car.odo += step
        car.odo_at = (t, s)
        trail = car.odos
        if not trail or t - trail[-1][0] >= ODO_STEP_S:
            trail.append((t, car.odo))
        while trail[0][0] < t - HISTORY_S:
            trail.popleft()
            car.odo_cut = True

    @staticmethod
    def _odo_since(car, since, until=None):
        """[(time, metres driven since `since`)] up to the car's last sample, or to `until`;
        a car that sent nothing before counts from its first sample. None once that way
        was dropped."""
        way = list(car.odos)
        if car.odo_at is not None and (not way or way[-1][0] < car.odo_at[0]):
            way.append((car.odo_at[0], car.odo))
        if not way or (car.odo_cut and since < way[0][0]):
            return None
        times, metres = [p[0] for p in way], [p[1] for p in way]

        def at(t):
            return _interpolate(metres, times, min(max(t, times[0]), times[-1]))
        start = at(since)
        if until is None or until > times[-1]:
            return [(since, 0.0)] + [(t, m - start) for t, m in way if t > since]
        until = max(until, since)
        return [(since, 0.0)] + [(t, m - start) for t, m in way if since < t < until] + [(until, at(until) - start)]

    def _anchor_of(self, ent):
        """Where an entry continues after the red flag, corrections included. Keep
        starts every car from the leader's frozen distance less its whole laps behind,
        since Race Control releases the cars by their gaps. Neutralise levels the cars
        the tower shows on one lap."""
        rows = self._grid["rows"]
        frozen = [r["d"] + self._entries[n].adjust for n, r in rows.items()
                  if n in self._entries and n not in self._retired]
        own = rows[ent.entry]["d"] + ent.adjust
        if self._restart_mode == "neutralise":
            lap = math.floor(own / self.length)
            level = max(f for f in frozen if math.floor(f / self.length) == lap)
            return level - ent.adjust
        leader = self._grid_lead({n: r["d"] for n, r in rows.items()})   # never an estimated row
        lead = rows[leader.entry]["d"] + leader.adjust if leader is not None else max(frozen)
        return lead - max(0, math.floor((lead - own) / self.length)) * self.length - ent.adjust

    def final_lap(self, now):
        if self._final_lap_at is None and not self._finished:
            self._final_lap_at = now

    def finish(self, now):
        """Freeze the race; under a red flag before the restart began it is
        `end_red_flag`, so the frozen standings are the result. After that end it
        changes nothing."""
        if self._ended is not None:
            return
        if self._red is not None and not self.restart_begun() and not self._finished:
            self.end_red_flag(now)
            return
        self._finish(now)

    def _finish(self, now):
        self._advance(now)
        self._cut_quiet(now)
        for ent in self._entries.values():
            if ent.finished_at is None and not self._out(ent) \
                    and (ent.active is not None or self._estimated(ent)):
                ent.finished_at = now
        self._finished = True
        self._settle_stoppage(max((c.t for c in self._cars.values() if c.t is not None), default=now))

    # -- samples -------------------------------------------------------------------
    @staticmethod
    def _finite(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

    def in_area(self, x, z):
        """True for a finite place inside the line's area (any finite place without a line)."""
        a = self._area
        return self._finite(x) and self._finite(z) and (a is None or (a[0] <= x <= a[1] and a[2] <= z <= a[3]))

    def _valid(self, sample):
        """The sample's checked (t, lap, speed m/s, x, z); None drops it."""
        t, lap = sample.get("t"), sample.get("lap")
        speed, x, z = sample.get("speed_kmh") or 0.0, sample.get("x"), sample.get("z")
        if not self._finite(t) or not self._finite(speed) or speed < 0:
            return None
        if lap is not None and type(lap) is not int:
            return None
        if (x is not None or z is not None) and not self.in_area(x, z):
            return None
        return t, lap, speed / 3.6, x, z

    def _prune(self, now, keep):
        if self._pruned_at is not None and now - self._pruned_at < PRUNE_EVERY_S:
            return
        self._pruned_at = now
        active = {e.active for e in self._entries.values()} | {keep}
        for conn in [c for c, car in self._cars.items()
                     if c not in active and car.t is not None and now - car.t > CAR_FORGET_S]:
            del self._cars[conn]

    def _circ(self, a, b):
        d = abs(a - b) % self.length
        return min(d, self.length - d)

    def _line_of(self, car):
        """This car's line station, before its own finish crossing the field's shared one (`_agree`)."""
        if car.line_ok:
            return car.line_s
        shared = self._agree()
        return car.line_s if shared is None else shared

    def _agree(self):
        """The medoid of the counting cars of at least LINE_QUORUM entries when most of
        them agree within SNAP_M. Once found it stays the fallback, because a driver
        change swaps every counting car for one without a crossing of its own; None
        before any quorum agreed."""
        known = []
        for e in self._entries.values():
            c = self._cars.get(e.active)
            if c is not None and c.counting and c.line_s is not None:
                known.append(c.line_s)
        if len(known) < LINE_QUORUM:
            return self._shared_line
        medoid = min(known, key=lambda a: sum(self._circ(a, b) for b in known))
        close = sum(1 for b in known if self._circ(medoid, b) <= SNAP_M)
        if 2 * close > len(known):
            self._shared_line = medoid
        return self._shared_line

    def _move(self, car, entry):
        """The producer moved this connection to `entry`: it stops counting for the old
        entry. An old entry with no other car known is parked with its distance,
        corrections and this car's counting state, so moving the car back resumes it."""
        old = self._entries.get(car.entry)
        state = (car.counting, car.anchor, car.lap0, car.f0, car.line, car.provisional,
                 car.from_line, car.lap_off)
        car.entry, car.counting = entry, False
        car.lap_ok, car.pending = False, None
        if old is not None and old.active == car.conn:
            others = [c.conn for c in self._cars.values() if c.entry == old.entry]
            if others:
                old.active = others[0]
            else:
                old.parked = (car.conn, state)
                self._parked[old.entry] = self._entries.pop(old.entry)

    def _frac(self, car, s):
        return (s - car.line) % self.length

    def _raw(self, car, lap, s):
        return car.anchor + (lap - car.lap0) * self.length + self._frac(car, s) - car.f0

    def _next_distance(self, ent, car, t, lap, s):
        """The counting car's distance at this sample."""
        raw = self._raw(car, lap, s)
        if not ent.ts:
            return raw
        dt = max(0.0, t - ent.ts[-1])
        predicted = ent.distance + car.speed * dt
        if MAX_SPEED_MPS * dt + STEP_SLACK_M < self.length / 2:
            # Between close samples its own way along the line decides the lap: GT7's
            # counter may step away from the line, in the pit lane or standing in the box.
            return raw + round((predicted - raw) / self.length) * self.length
        raw += car.lap_off * self.length         # a counter that stepped in the box stays a lap off
        frac = self._frac(car, s)
        if SNAP_M < frac < self.length - SNAP_M:
            return raw
        # Just before the line the counter may have flipped already, just after not yet.
        other = raw - self.length if frac > self.length / 2 else raw + self.length
        return min((raw, other), key=lambda v: abs(v - predicted))

    def _start(self, ent, car, t, anchor, lap0, s, from_line=True):
        """Count from here; False while it waits. `from_line`: the distance counts from the
        race start line (a fresh start or a late sender); otherwise from `anchor` at this
        spot (a driver change). Without a known line station it counts from the reference
        line's start until its own crossing; on its start lap just before that start it
        may stand on the grid or roll to the line, so it waits until it passes it."""
        line = self._line_of(car)
        if line is None and from_line and car.lap == lap0 \
                and s % self.length > self.length - START_BEHIND_M:
            return False
        car.provisional, car.from_line, car.lap_off = line is None, from_line, 0
        car.line = 0.0 if line is None else line
        frac = self._frac(car, s)
        car.counting, car.anchor, car.lap0 = True, anchor, lap0
        car.f0 = 0.0 if from_line else frac
        car.lap_ok, car.line_t, car.pending = False, None, None   # the running lap is partial
        ent.stint_laps, ent.road, ent.base_adjust = 0, None, ent.adjust
        ent.distance, ent.since = self._raw(car, car.lap, s), t
        if from_line and car.lap == lap0 and frac > self.length - SNAP_M:
            ent.distance -= self.length    # the counter flipped: a few metres short is past it
        self._agree()
        return True

    def _rebase(self, ent, car, lap, s):
        """The car's crossing on track replaces the reference line's start or the start line
        it counted from. Counted from the line, its distance and every distance kept for it move once,
        to the lap GT7's counter gives at that crossing; counted from an anchor, only the
        lap's start moves."""
        half = self.length / 2
        moved = ((s - car.line + half) % self.length) - half
        car.line, car.provisional, car.lap_off = s, False, 0
        if not car.from_line:
            car.f0 = (car.f0 - moved) % self.length
            return
        at_line = car.anchor + (lap - car.lap0) * self.length - car.f0
        shift = min((-moved + k * self.length for k in (-1, 0, 1)),
                    key=lambda v: abs(ent.distance + v - at_line))
        self._shift(ent, shift)

    def _late_start_ok(self, ent, lap, lap0):
        """A sender may start past the start lap only up to the leader's lap. With no
        entry counting yet (a race rebuilt mid-race: relay restart, new pick, reset)
        the bound is the lap that min(LINE_QUORUM - 1, known) other entries report, one
        lap per entry, so no entry lifts it alone."""
        ahead = [math.floor(e.distance / self.length) for e in self._entries.values()
                 if e is not ent and e.distance is not None]
        if ahead:
            return lap - lap0 <= max(ahead)
        if lap <= lap0:
            return True
        best = {}
        for c in self._cars.values():
            if c.entry != ent.entry and c.lap is not None:
                best[c.entry] = max(best.get(c.entry, c.lap), c.lap)
        laps = sorted(best.values(), reverse=True)
        return bool(laps) and lap <= laps[min(LINE_QUORUM - 1, len(laps)) - 1]

    def update(self, entry, conn, name, sample):
        if self._ended is not None:
            return                                 # the result ended under the red flag takes no sample
        checked = self._valid(sample)
        if checked is None:
            return
        t, lap, speed, x, z = checked
        self._prune(t, conn)
        car = self._cars.get(conn)
        if car is not None:
            car.name = name                       # an approval may correct it, whatever the sample's time
        if car is not None and car.t is not None and t <= car.t:
            return                                # not newer than what this car already sent
        if car is not None and car.entry != entry:
            self._move(car, entry)
        ent = self._entries.get(entry) or self._adopt(entry)
        resumed = None
        if car is None:
            car = self._cars[conn] = _Car(conn, name)
            car.entry = entry
            car.restart_ready = self._restarting(ent) and entry not in self._held_laps   # it joined the restart lobby
        if ent.active is None and not self._waits(ent, car):
            ent.active, resumed, ent.parked = conn, ent.parked, None
        if entry in self._est and conn == ent.active and (car.t is None or t - car.t > NO_DATA_S):
            del self._est[entry]                           # the car is back: its own distance
            self._ended_est.append(entry)
        if entry in self._est and not self._est[entry]["on"] and conn == ent.active and car.t is not None \
                and t - car.t <= SENDING_S:
            del self._est[entry]                           # it sends again before it went quiet
            self._dropped_est.append(entry)
        if resumed is not None and resumed[0] == conn and resumed[1][0]:
            car.counting = True                            # moved back: its own laps go on
            _, car.anchor, car.lap0, car.f0, car.line, car.provisional, car.from_line, \
                car.lap_off = resumed[1]
        if sample.get("on_track") is False:
            car.left = True
        self._pit_sample(car, t, lap, speed, x, z, sample)
        if sample.get("loading") or sample.get("paused") or self._line is None \
                or x is None or lap is None:
            car.t = t
            return
        _i, lateral, s = self._line.locate(x, z)
        self._odometer(car, t, s)
        if conn != ent.active:
            self._take_quiet(ent, car, t, lap, s, lateral)
        active = conn == ent.active
        prev_lap = car.lap
        seen = self._held_laps.get(entry) if prev_lap is None else prev_lap
        best = sample.get("best_ms") if type(sample.get("best_ms")) is int else None
        kind = None if seen is None else session_boundary(
            seen, lap, None if best is None else car.best, 0 if best is None else best,
            left_at=car.track_pos if car.left else None, on_track=sample.get("on_track") is not False,
            pos=(x, z))
        new = kind is not None
        if best is not None:
            car.best = best
        if sample.get("on_track") is not False:
            car.track_pos, car.left = (x, z), False
        if new and self._restarting(ent):
            car.restart_ready, ent.doubt = True, None   # the restart lobby after a red flag
            self._held_laps.pop(entry, None)
        elif active and prev_lap is not None and kind == "line" and ent.finished_at is None \
                and not self._out(ent):
            if lap < prev_lap:
                self._new_session(ent, car)
            elif car.counting and ent.doubt is None:
                ent.doubt = lap                   # no real session change keeps the counter: Race Control decides
                self._new_doubts.append(entry)
        red = self._red
        if red is not None and not car.restart_ready and entry not in self._grid["sent"] and t > self._silent_at:
            # Still in its session under the flag: the field stops when the host ends it.
            self._silent_at = red["silent_at"] = self._grid["red"]["silent_at"] = t
        stepped = prev_lap is not None and lap == prev_lap + 1
        # Only a step on track marks the line: GT7 also steps it in the pit lane, in the box
        # or when a session loads.
        crossing = stepped and lap >= 1 and sample.get("on_track") is not False \
            and lateral <= BOX_LATERAL_M and speed >= BOX_LEAVE_MPS \
            and car.t is not None and t - car.t <= CROSSING_GAP_S
        at_finish = crossing and lap >= 2 and not car.line_ok and not car.pits.visiting
        distance = None
        if active and car.counting and ent.finished_at is None:
            distance = self._next_distance(ent, car, t, lap, s)
            allowed = MAX_SPEED_MPS * (t - ent.ts[-1]) + STEP_SLACK_M if ent.ts else math.inf
            if car.pits.visiting or car.pit_ok and car.pits.known:
                allowed += PIT_STEP_M
            # GT7's counter may be a lap off the car's own count, never more.
            if abs(distance - ent.distance) > allowed \
                    or abs(self._raw(car, lap, s) - distance) > self.length + allowed:
                car.t = t                         # implausible: live, but nothing moves
                return
            if crossing and car.provisional or at_finish and self._circ(car.line, s) > SNAP_M:
                self._rebase(ent, car, lap, s)
                distance = self._next_distance(ent, car, t, lap, s)
            if SNAP_M < self._frac(car, s) < self.length - SNAP_M:   # at the line the counter may be a sample off
                car.lap_off = round((distance - self._raw(car, lap, s)) / self.length)
        if crossing and (car.line_s is None or at_finish and self._circ(car.line_s, s) > SNAP_M):
            car.line_s = s                        # this car's own crossing marks the line
            self._agree()
        car.line_ok = car.line_ok or at_finish
        car.t, car.lap, car.speed, car.lateral, car.s = t, lap, speed, lateral, s
        car.position = sample.get("race_position")
        car.x, car.z = x, z
        fuel = sample.get("fuel_l")
        car.fuel = fuel if self._finite(fuel) and 0 <= fuel <= 1000 else None
        last_ms = sample.get("last_ms")
        new_lap_time = type(last_ms) is int and last_ms > 0 and last_ms != car.last_ms
        if type(last_ms) is int:
            car.last_ms = last_ms
        self._box(car, t)
        car.pit_due = car.left_box or car.pit_due and (car.pit_ok or car.pits.visiting)
        counts, car.pit_due = car.pit_due and car.pit_ok, car.pit_due and not car.pit_ok
        if active and counts and car.counting and (
                ent.pit_at is None or abs(ent.distance - ent.pit_at) > PIT_ROW_M):
            ent.pit_stops += 1                    # standing twice in one pit lane visit is one stop
            ent.tyre_log.append("box")
            ent.pit_at = ent.distance
        if self._out(ent):
            if self._restart_car(ent, car) and car.left_box and lap <= MAX_CHANGE_LAP and car.retired_exit is None:
                car.retired_exit = (t, lap, s)
            return
        if ent.waiting:
            if self._restart_car(ent, car) and car.left_box and lap <= MAX_CHANGE_LAP:
                self._restart(ent, car, t, lap, s)
            return
        if self.multi_lobby:
            self._change(ent, car, t)
            self._fix_leads()
            if conn != ent.active or not active:
                return
        if not active or ent.finished_at is not None or ent.held or (ent.relobby and ent.early is not None):
            return
        before, before_t = ent.distance, ent.ts[-1] if ent.ts else None
        if not car.counting and ent.resume:
            road = ent.road
            if not self._start(ent, car, t, ent.distance, lap, s, from_line=False):
                return
            ent.resume, ent.road = False, road     # an undone DNF counts on in the same session
        elif not car.counting:
            lap0 = 2 if self.formation else 1
            if lap < lap0 or (self.multi_lobby and ent.ends) \
                    or not self._late_start_ok(ent, lap, lap0) \
                    or not self._start(ent, car, t, 0.0, lap0, s):
                return
        elif distance is not None:
            ent.distance = distance
        ent.ts.append(t)
        ent.ds.append(ent.distance)
        self._trim(ent, t)
        self._settle_hold()
        self._lap_timing(ent, car, t, prev_lap is not None and lap > prev_lap,
                         last_ms if new_lap_time else None, sample.get("best_ms"))
        # A single lobby counts laps in race distance: after a red flag restart from the
        # box the restart lobby's line no longer sits on a whole lap of it.
        if self.multi_lobby:
            crossed = prev_lap is not None and lap > prev_lap
        else:
            crossed = before is not None and ent.distance is not None and \
                math.floor(ent.distance / self.length) > math.floor(before / self.length)
        if crossed:
            self._crossing(ent, car, t, self._crossed_at(ent, car, s, before, before_t, t))

    def _crossed_at(self, ent, car, s, before, before_t, t):
        """When the car passed the line between its previous sample and this one."""
        if before is None or before_t is None or ent.distance is None or ent.distance <= before:
            return t
        if self.multi_lobby:
            frac = self._frac(car, s)
            line = ent.distance - frac if frac < self.length / 2 else ent.distance + self.length - frac
        else:
            line = math.floor(ent.distance / self.length) * self.length
        return before_t + (t - before_t) * min(1.0, max(0.0, (line - before) / (ent.distance - before)))

    def min_lap_s(self):
        """The shortest believable lap: the line at MAX_SPEED_MPS."""
        return self.length / MAX_SPEED_MPS if self.length else math.inf

    def _lap_timing(self, ent, car, t, line, last_ms, best_ms):
        """Time the active counting car's laps, show GT7's time when it agrees and count
        it for the fastest lap once GT7 takes it as the car's best lap."""
        if line:
            if car.lap_ok:
                ent.stint_laps += 1               # a lap counted from its own line
            if car.lap_ok and car.line_t is not None:
                self._lap_unmatched(car, best_ms)
                car.pending = [t - car.line_t, t, None]
            car.line_t, car.lap_ok = t, True
        if car.pending is not None and t - car.pending[1] > LAP_TIME_WAIT_S:
            self._lap_unmatched(car, best_ms)
            car.pending = None
        if car.pending is None:
            return
        if car.pending[2] is None:
            if last_ms is None:
                return
            measured = car.pending[0]
            if measured < self.min_lap_s() or abs(last_ms / 1000 - measured) > \
                    max(LAP_TIME_TOLERANCE[0], LAP_TIME_TOLERANCE[1] * measured):
                car.pending = None                # faster than the line allows, or not this lap's time
                return
            ent.last_lap_ms = car.pending[2] = last_ms
            laps = self._ranked_laps(ent)
            timed = {"entry": ent.entry, "driver": self._driver(ent.entry, car.name),
                     "ms": last_ms, "lap": None if laps is None else max(0, laps), "t": car.pending[1]}
            self._lap_times.append(timed)
            car.pending.append(timed)
        # GT7 keeps only a valid lap as best lap, so an invalid one never matches.
        if best_ms != car.pending[2]:
            return
        if len(car.pending) > 3:
            car.pending[3]["valid"] = True
        last_ms, car.pending = car.pending[2], None
        lap = {"entry": ent.entry, "driver": car.name, "ms": last_ms}
        ent.counted.append(dict(lap))
        if self.fastest is None or last_ms < self.fastest["ms"]:
            self.fastest = dict(lap)
        cls = self._classes.get(ent.entry, "")
        if cls not in self.fastest_by_class or last_ms < self.fastest_by_class[cls]["ms"]:
            self.fastest_by_class[cls] = lap

    @staticmethod
    def _lap_unmatched(car, best_ms):
        """The timed lap of `car` that GT7 did not take as best lap: invalid when GT7 kept
        a slower best lap or has none."""
        if car.pending is None or len(car.pending) < 4 or "valid" in car.pending[3]:
            return
        car.pending[3]["_closed"] = True
        if type(best_ms) is int and (best_ms <= 0 or car.pending[3]["ms"] < best_ms):
            car.pending[3]["valid"] = False

    def best_laps(self):
        """{entry: ms} of each entry's fastest lap that counted for the fastest lap."""
        out = {}
        for e in list(self._entries.values()) + list(self._parked.values()):
            for c in e.counted:
                out[e.entry] = min(out.get(e.entry, c["ms"]), c["ms"])
        return out

    def void_fastest(self, cls=None):
        """Race Control voids the fastest lap, or with `cls` that class's: the fastest of
        the other counted laps takes its place, in every class that held the voided lap."""
        lap = self.fastest if cls is None else self.fastest_by_class.get(cls)
        if lap is None:
            return
        ents = list(self._entries.values()) + list(self._parked.values())
        for e in ents:
            e.counted = [c for c in e.counted if c != lap]

        def best(name=None):
            laps = [c for e in ents for c in e.counted
                    if name is None or self._classes.get(e.entry, "") == name]
            return min(laps, key=lambda c: c["ms"], default=None)
        names = [cls] if cls is not None else [n for n, f in self.fastest_by_class.items() if f == lap]
        if cls is None:
            self.fastest = best()
        for name in names:
            found = best(name)
            if found is None:
                self.fastest_by_class.pop(name, None)
            else:
                self.fastest_by_class[name] = dict(found)

    def _new_session(self, ent, car):
        """The active car is in a new GT7 session: its team waits for its change, for a
        rejoin, or in a single lobby starts over."""
        car.counting, ent.doubt = False, None
        if self.multi_lobby and ent.change_anchor is not None:
            ent.relobby = True
        elif self.multi_lobby:
            ent.held = ent.distance is not None
        else:
            ent.restart()

    def take_session_doubts(self):
        """The entries with a new doubtful session signal since the last call."""
        new, self._new_doubts = self._new_doubts, []
        return new

    def decide_session(self, entry, new):
        """Race Control's answer to a doubtful session signal: `new` treats it as a new GT7
        session, else the team's standings run on. False when none is open."""
        ent = self._entries.get(entry)
        if ent is None or not self._doubtful(ent):
            return False
        ent.doubt = None
        car = self._cars.get(ent.active)
        if new and car is not None:
            self._new_session(ent, car)
        return True

    def _doubtful(self, ent):
        return ent.doubt is not None and ent.finished_at is None and self._red is None and not self._out(ent)

    @staticmethod
    def _pit_sample(car, t, lap, speed, x, z, sample):
        """Fold one sample into the car's pit stop detection."""
        if lap is None or x is None:
            return
        if car.t is not None and t - car.t > pit_stops.MAX_GAP_S and not car.pits.visiting:
            car.pits = pit_stops.Detector()       # it may have entered the pits unseen
        stop = car.pits.update(_PitPacket(lap, speed, sample.get("on_track") is not False, bool(sample.get("paused")),
                                   bool(sample.get("loading")), 0.0, (0.0,) * 4, x, z, None), t)
        car.pit_ok = stop is not None or car.pits.confirmed or not car.pits.known

    def _box(self, car, t):
        car.left_box = False
        # Beside the line may be a run-off area: it tells the box only until the detection can.
        lane = car.pits.in_lane if car.pits.known else car.lateral > BOX_LATERAL_M
        if car.speed < BOX_SPEED_MPS and lane:
            car.still_since = t if car.still_since is None else car.still_since
            if not car.in_box and (car.pits.standing or t - car.still_since >= BOX_HOLD_S):
                car.in_box, car.box_since = True, car.still_since
        else:
            car.still_since = None
            if car.in_box and car.speed >= BOX_LEAVE_MPS:
                car.in_box, car.left_box, car.box_since = False, True, None
                car.box_exit = (t, car.lap, car.s)

    def _change(self, ent, car, t):
        """A team's driver change from its own cars: its active car standing in the box,
        then another of its cars, or the same one after its counter dropped, leaving its
        box on a fresh lobby counter."""
        if ent.early is not None and car.conn != ent.active:
            return                                 # only Race Control resolves the mark
        lobby = self._rejoin_lobby(ent)
        anchor = self._rejoin_anchor(ent, lobby) if ent.rejoin and ent.early is None and car.left_box \
            and car.lap <= MAX_CHANGE_LAP else None
        if anchor is not None:
            old = self._cars.get(ent.active)
            if old is not None and old is not car:
                old.counting = False
            if self._start(ent, car, t, anchor - ent.adjust, car.lap, car.s, from_line=False):
                ent.active, ent.rejoin = car.conn, False
                self._used_rejoins.append(ent.entry)
                if ent.entry in self._rejoin_lead and not self._lobby_ended(ent, lobby):
                    ent.lead_fix = anchor
                self._rejoin_lead.discard(ent.entry)
                self._changed(ent, t, lobby=lobby)
            return
        if car.conn == ent.active:
            if car.in_box and ent.change_anchor is None and ent.distance is not None:
                ent.change_anchor, ent.change_stop = ent.distance, car.box_since
                self._early_exit(ent, t)
            elif car.left_box and ent.relobby and ent.early is not None:
                pass                               # it stays on: Race Control decides the mark
            elif car.left_box and ent.relobby and car.lap <= MAX_CHANGE_LAP:
                if self._start(ent, car, t, ent.change_anchor, car.lap, car.s, from_line=False):
                    self._changed(ent, t)
            elif car.left_box:
                ent.change_anchor = ent.change_stop = None   # it drove on: a pit stop, not a change
                ent.halted = None if ent.distance is None else ent.distance + ent.adjust
            return
        if car.left_box and ent.change_anchor is None and car.lap <= MAX_CHANGE_LAP \
                and ent.distance is not None and self._quiet(ent, t) \
                and ent.finished_at is None and not self._short_of_flag(ent):
            # The old car's sender went quiet: it takes over where the team is shown.
            old = self._cars.get(ent.active)
            if old is not None:
                old.counting = False
            if self._start(ent, car, t, self._shown(ent) - ent.adjust, car.lap, car.s, from_line=False):
                ent.active = car.conn
                self._end_estimate(ent)
                self._changed(ent, t)
            return
        old = self._cars.get(ent.active)
        if car.left_box and ent.change_anchor is None and car.lap <= MAX_CHANGE_LAP \
                and ent.distance is not None and ent.finished_at is None and not ent.held \
                and old is not None and old.still_since is None:
            ent.early = {"conn": car.conn, "exit": car.box_exit, "driver": car.name, "old": ent.active,
                         "old_driver": old.name}
            self._new_early.append(ent.entry)
            return
        if car.left_box and ent.change_anchor is not None and car.lap <= MAX_CHANGE_LAP \
                and self._start(ent, car, t, ent.change_anchor, car.lap, car.s, from_line=False):
            ent.active = car.conn
            self._changed(ent, t)

    def _take_quiet(self, ent, car, t, lap, s, lateral):
        """A new connection on track of a team whose counting car went quiet, such as a
        sender registered anew, counts on in that car's place when its counter and spot
        continue the quiet car's in the same GT7 session."""
        old = self._cars.get(ent.active)
        if old is None or self._waits(ent, car) or car.conn in self._passed_over(ent) or not old.counting or old.t is None or t - old.t <= NO_DATA_S \
                or ent.distance is None or lateral > BOX_LATERAL_M or old.lap is None or lap < old.lap \
                or ent.finished_at is not None or self._short_of_flag(ent) or ent.held or ent.relobby or ent.waiting or self._out(ent) \
                or self._red is not None \
                or (lap <= MAX_CHANGE_LAP and self._changing(ent, t, skip=car.conn, fresh=ent.early is None)) \
                or not self._continues(ent, old, t, lap, s):
            return
        car.counting = True
        car.anchor, car.lap0, car.f0, car.line, car.provisional, car.from_line, car.lap_off, car.line_s, car.line_ok = \
            old.anchor, old.lap0, old.f0, old.line, old.provisional, old.from_line, old.lap_off, old.line_s, old.line_ok
        old.counting = False
        ent.active = car.conn
        self._end_estimate(ent)

    def _continues(self, ent, old, t, lap, s):
        """Whether a car at `lap` and `s` at `t` continues the quiet counting car `old`'s
        counter and spot in the same GT7 session."""
        if old is None or old.t is None or old.lap is None or ent.distance is None or lap is None or lap < old.lap:
            return False
        d = self._raw(old, lap, s) + old.lap_off * self.length
        return ent.distance - STEP_SLACK_M <= d <= ent.distance + MAX_SPEED_MPS * (t - old.t) + STEP_SLACK_M

    def _end_estimate(self, ent):
        if self._est.pop(ent.entry, None) is not None:
            self._ended_est.append(ent.entry)

    def _changing(self, ent, now, skip=None, fresh=True):
        """Whether the team's driver change runs: its driver moved on to the next lobby,
        the field changed into a lobby it has not, or, with `fresh`, another of its cars
        (not `skip`) sends from a fresh lobby counter."""
        if not self.multi_lobby or self._out(ent):
            return False
        if ent.relobby or ent.lobby < self._lobby:
            return True
        return fresh and any(c.entry == ent.entry and c.conn not in (ent.active, skip) and c.t is not None
                   and now - c.t <= NO_DATA_S and c.lap is not None and c.lap <= MAX_CHANGE_LAP
                   for c in self._cars.values())

    def _early_exit(self, ent, t):
        """A team's next car that left its box once the old car's stand began, before the
        stand set the anchor, takes over from its box exit."""
        if ent.change_stop is None or ent.early is not None:
            return
        left = [c for c in self._cars.values() if c.entry == ent.entry and c.conn != ent.active
                and c.box_exit is not None and c.box_exit[0] >= ent.change_stop
                and c.box_exit[1] <= MAX_CHANGE_LAP and c.s is not None]
        if not left:
            return
        other = max(left, key=lambda c: c.box_exit[0])
        exit_t, exit_lap, exit_s = other.box_exit
        if self._start(ent, other, exit_t, ent.change_anchor, exit_lap, exit_s, from_line=False):
            ent.distance = self._raw(other, other.lap, other.s)     # it drove on since its exit
            ent.active = other.conn
            self._changed(ent, t, box_exit=exit_t)

    def _change_stand(self, ent, car, now):
        """Whether `car`, the team's active car, stands in its box for the team's driver
        change: in the box while the team's change runs, until the next car takes over."""
        return bool(car.in_box and self._changing(ent, now))

    def _rejoin_lobby(self, ent):
        """The lobby a rejoin joins: a rejoin car only ever appears in a lobby that is
        starting, so the next one while a team of the field lobby stands in its box (its
        change into that lobby may come after the rejoin's box exit), else the field lobby;
        never past the stint count."""
        standing = any(e is not ent and not self._out(e) and e.lobby == self._lobby
                       and e.change_anchor is not None for e in self._entries.values())
        return self._capped(max(ent.lobby + 1, self._lobby + 1 if standing else self._lobby))

    def _rejoin_anchor(self, ent, lobby):
        """The leader's distance where its car of the lobby before `lobby` stopped: where
        a team that changed into `lobby` took over, else where the team's car is now
        (standing in the box, or still on track); estimated cars move with another team
        and never count. None before any car counts."""
        return max((e.ends[lobby] if e.lobby >= lobby and lobby in e.ends else self._shown(e)
                    for e in self._entries.values()
                    if e is not ent and e.distance is not None and not self._out(e)
                    and not self._estimated(e)), default=None)

    def _lobby_ended(self, ent, lobby):
        """Whether another team's car stands at the end of the lobby before `lobby`, or
        took over into it."""
        return any(e is not ent and not self._out(e) and not self._estimated(e)
                   and (e.lobby >= lobby or (e.lobby == lobby - 1 and e.change_anchor is not None))
                   for e in self._entries.values())

    def _fix_leads(self):
        """Move a leader's rejoin onto the lobby end once the first other team stops there."""
        for ent in self._entries.values():
            if ent.lead_fix is None or not self._lobby_ended(ent, ent.lobby):
                continue
            end = self._rejoin_anchor(ent, ent.lobby)
            shift, ent.lead_fix = end - ent.lead_fix, None
            car = self._cars.get(ent.active)
            if car is not None and car.counting:
                car.anchor += shift
            self._shift(ent, shift)

    @staticmethod
    def _shift(ent, shift):
        """Move `ent`'s distance and every distance kept for it by `shift` metres."""
        ent.distance += shift
        ent.ds = [d + shift for d in ent.ds]
        ent.cds = array("d", (d + shift for d in ent.cds))
        ent.hist_rev += 1
        for name in ("pit_at", "halted", "change_anchor", "frozen"):
            if getattr(ent, name) is not None:
                setattr(ent, name, getattr(ent, name) + shift)
        ent.ends = {k: v + shift for k, v in ent.ends.items()}
        if ent.crossed is not None and ent.crossed[2] is not None:
            ent.crossed = ent.crossed[:2] + (ent.crossed[2] + shift,)
        if ent.resumed is not None:
            ent.resumed = ent.resumed[:2] + (ent.resumed[2] + shift,)

    def _changed(self, ent, t, box_exit=None, lobby=None, stop=True, tyres=True):
        """The team took over in its next lobby (`lobby`, when a rejoin joins the field's):
        one pit stop, unless a box exit within PIT_ROW_M of where the old car stood already
        counted or `stop` is False. `box_exit` is when the new car left its box, when that
        was before `t`. Without `tyres` the change logs no tyre event (a restart logs its own)."""
        out = t if box_exit is None else box_exit
        stood = ent.change_anchor
        if stop and (stood is None or ent.pit_at is None or abs(stood - ent.pit_at) > PIT_ROW_M):
            ent.pit_stops += 1
            if tyres:
                ent.tyre_log.append("change")
        elif tyres and ent.tyre_log and ent.tyre_log[-1] == "box":
            ent.tyre_log[-1] = "change"           # the counted box exit was this change's stop
        elif tyres:
            ent.tyre_log.append("change")
        ent.pit_at = ent.distance
        ent.lobby = self._capped(ent.lobby + 1 if lobby is None else lobby)
        ent.ends[ent.lobby] = ent.distance + ent.adjust
        ent.stall = None if ent.change_stop is None else (ent.change_stop, out)
        ent.change_anchor = ent.change_stop = ent.halted = ent.early = None
        ent.held = ent.relobby = False
        ent.doubt = None
        ent.passed = set()
        ent.ts.append(max(t, ent.ts[-1]) if ent.ts else t)   # the new car's clock may run behind the old one's
        ent.ds.append(ent.distance)
        self._lobbies_changed = True
        if ent.lobby > self._lobby:
            self._lobby, self._lobby_at = ent.lobby, ent.since

    def _final_car(self, ent):
        return self._stints is not None and ent.lobby >= self._stints

    def _crossing(self, ent, car, t, at):
        """`at`: when the car passed the line, between its previous sample and `t`."""
        # A lobby's counter may step a few metres before the car's own line station.
        line = car.anchor + (car.lap - car.lap0) * self.length - car.f0 if self.multi_lobby else None
        ent.crossed, ent.cross_v = (at, t, line), car.speed
        if self._finished:
            return
        if self._finishing_at is not None:
            if ent.finished_at is None and at > self._flag_at:
                self._to_line(ent)
                ent.finished_at = t
                self._finished = all(e.finished_at is not None or self._quiet(e, t) or self._out(e)
                                     for e in self._entries.values())
                if self._finished:
                    self._cut_quiet(t)
            return
        if self.multi_lobby and self._final_car(ent):
            # GT7 ends the final lobby on the road, which after a red flag restart need
            # not follow race distance.
            by_laps = self.finish_mode == "laps" and self.lap_count and car.lap > self.lap_count
            # After Final lap the road leader's crossing ends it, not a car crossing onto its lap.
            by_flag = self._final_lap_at is not None and t > self._final_lap_at \
                and car.lap > self._lobby_lead_lap(t, [e for e in self._entries.values() if e is not ent])
            if by_laps or by_flag:
                self._to_line(ent)
                self._flag(ent, t, at)
            return
        # The order Race Control's corrections set is the order that takes the flag.
        shown, leader = self._shown(ent), self._race_lead(real=True)
        if shown is None or (leader is not None and shown < leader):
            return
        by_laps = not self.multi_lobby and self.finish_mode == "laps" and self.lap_count \
            and shown >= (self.lap_count - (1 if self.formation else 0)) * self.length - SNAP_M
        by_flag = self._final_lap_at is not None and t > self._final_lap_at
        if by_laps or by_flag:
            self._to_line(ent)
            self._flag(ent, t, at)

    @staticmethod
    def _to_line(ent):
        """A car that finishes at a lobby line it just crossed has covered that line."""
        line = ent.crossed[2] if ent.crossed else None
        if line is not None and ent.distance is not None and ent.distance < line:
            ent.distance = line
            if ent.ds:
                ent.ds[-1] = line

    def _road_finish(self, ent):
        """When a car a keep restart started took the flag at a final lobby's line, its
        corrections since the restart short of whole laps counted at its speed there;
        None otherwise."""
        if not self._flag_road or ent.finished_at is None \
                or ent.crossed is None or ent.crossed[1] != ent.finished_at:
            return None
        return ent.crossed[0] - self._road_part(ent) / max(ent.cross_v, GAP_SPEED_MPS)

    def _road_part(self, ent):
        """`_road_post` short of its whole laps: the metres that count as time."""
        return self._road_post(ent) - self._road_laps(ent) * self.length

    def _road_field(self):
        """Every car on track in a final lobby was started by a keep restart, so the road
        matches the race; one that counts on from elsewhere puts the whole finish back
        on race distance. The flag latches it for the rest of the finish."""
        return self.multi_lobby and all(
            e.road is not None for e in self._entries.values()
            if e.distance is not None and e.active is not None and not e.waiting
            and not self._out(e) and not self._estimated(e))

    @staticmethod
    def _road_post(ent):
        """Its corrections since the keep restart, or since it began counting after it."""
        return ent.adjust - (ent.road if ent.road is not None else ent.base_adjust)

    def _road_laps(self, ent):
        """The whole laps of a car's corrections in `_road_post`."""
        post = self._road_post(ent)
        # Laps are whole, so a step at some length is unavoidable; it sits SNAP_M short of
        # each lap, so a lap typed as a rounded line length still counts as that lap.
        return math.trunc((post + math.copysign(SNAP_M, post)) / self.length)

    def _race_lead(self, real=False):
        """The leading shown distance, None before any car counts; `real` leaves out
        estimated cars."""
        return max((self._shown(e) for e in self._entries.values()
                    if e.distance is not None and not self._out(e)
                    and not (real and self._estimated(e))), default=None)

    def _flag(self, ent, t, at=None):
        """`ent` takes the first flag, passing the line at `at`. It is the winner when it
        leads in race distance; no car is classified with more race laps than the leader
        has now. A car whose crossing after `at` arrived first finishes there."""
        lead, shown = self._race_lead(), self._shown(ent)
        self._winner_entry = ent if shown is not None and shown >= lead else None
        self._flag_entry = ent
        self._flag_road = self._road_field()
        self._flag_laps = math.floor(lead / self.length) if lead is not None else math.inf
        ent.finished_at = self._finishing_at = t
        at = self._flag_at = t if at is None else at
        late = [e for e in self._entries.values()
                if e is not ent and e.finished_at is None and not self._out(e)
                and e.crossed is not None and e.crossed[0] > at]
        for e in late:
            self._to_line(e)
            e.finished_at = e.crossed[1]
        self._finished = sum(1 for e in self._entries.values()
                             if e.active is not None and not self._out(e)) == 1 \
            or bool(late) and all(e.finished_at is not None or self._quiet(e, t) or self._out(e)
                                  for e in self._entries.values())

    def _lobby_lead_lap(self, now, entries=None):
        """The highest GT7 counter among the final lobby's running cars (of `entries`)."""
        laps = [c.lap for e in (self._entries.values() if entries is None else entries)
                if not self._out(e) and not e.waiting and self._final_car(e) and not self._quiet(e, now)
                for c in [self._cars.get(e.active)] if c.counting and c.lap is not None]
        return max(laps, default=0)

    def _shown(self, ent):
        est = self._est.get(ent.entry)
        if est is not None and est["on"]:
            return est["held"]
        return None if ent.distance is None else ent.distance + ent.adjust

    def _est_xy(self, ent):
        """Map position of an estimated car: its reference's spot, moved by the gap."""
        ref = self._entries.get(self._est[ent.entry]["ref"])
        car = self._cars.get(ref.active) if ref is not None else None
        shown, ahead = self._shown(ent), self._shown(ref) if ref is not None else None
        if car is None or car.s is None or shown is None or ahead is None:
            last = self._cars.get(ent.active)
            return (last.x, last.z) if last is not None else (None, None)
        return self._line.point_at(car.s - (ahead - shown))

    def _estimated(self, ent):
        est = self._est.get(ent.entry)
        return est is not None and est["on"]

    def _silent(self, ent):
        """True while `ent`'s running car has sent nothing since its last distance."""
        car, last = self._cars.get(ent.active), self._last(ent)
        return ent.finished_at is None and car is not None and last is not None \
            and car.t is not None and car.t <= last[0]

    def _quiet(self, ent, now):
        car = self._cars.get(ent.active)
        return car is None or car.t is None or now - car.t > NO_DATA_S

    def _short_of_flag(self, ent):
        """A car still sending when the leader took the flag that has not taken its own:
        when it goes quiet, GT7's finish countdown ended the session, not a disconnect."""
        last = self._last(ent)
        return self._finishing_at is not None and ent.finished_at is None and ent.distance is not None \
            and not self._estimated(ent) and not ent.held and not ent.waiting \
            and last is not None and last[0] >= self._flag_at - NO_DATA_S

    def _cut_quiet(self, now):
        """Freeze the quiet cars short of the flag where their counted data ends."""
        for e in self._entries.values():
            if not self._out(e) and self._short_of_flag(e) and now - self._last(e)[0] > NO_DATA_S:
                e.cut_at, e.finished_at = self._last(e)[0], now

    def _cut_laps(self, ent):
        """The laps the order counts; a car the countdown cut short also completes the lap
        it was on, so it is not one lap more behind than on the road."""
        laps = self._ranked_laps(ent)
        if ent.cut_at is None or laps is None:
            return laps
        winner = self._winner()
        cap = math.floor(self._shown(winner) / self.length) if winner is not None else self._flag_laps
        return min(laps + 1, cap)

    def finish_due(self, now):
        """After the leader's flag: no car short of its flag has sent for FINISH_REMIND_S."""
        if self._finishing_at is None or self._finished:
            return False
        short = [self._last(e)[0] for e in self._entries.values()
                 if not self._out(e) and self._short_of_flag(e)]
        return bool(short) and all(now - t >= FINISH_REMIND_S for t in short)

    # -- reading -------------------------------------------------------------------
    def _state(self):
        if self._line is None:
            return "no_line"
        if self._finished:
            return "finished"
        if self._finishing_at is not None:
            return "finishing"
        if self._final_lap_at is not None:
            return "final_lap"
        if all(e.distance is None for e in self._entries.values()):
            return "waiting"
        return "racing"

    @staticmethod
    def _trim(ent, t):
        """Keep HISTORY_S at full rate; older samples move to the coarse history."""
        cut = bisect.bisect_left(ent.ts, t - HISTORY_S) if ent.ts[0] < t - HISTORY_S else 0
        cut = max(cut, len(ent.ts) - MAX_HISTORY)
        if cut <= 0:
            return
        for ts, d in zip(ent.ts[:cut], ent.ds[:cut], strict=True):
            if not ent.cts or ts - ent.cts[-1] >= COARSE_STEP_S:
                ent.cts.append(ts)
                ent.cds.append(d)
        del ent.ts[:cut], ent.ds[:cut]
        if len(ent.cts) > MAX_COARSE:
            del ent.cts[:len(ent.cts) - MAX_COARSE], ent.cds[:len(ent.cds) - MAX_COARSE]

    @staticmethod
    def _time_at(ent, d):
        """When `ent` reached distance d, interpolated; None outside its history."""
        return _across(ent.ts, ent.ds, ent.cts, ent.cds, d)

    def _racing(self, t):
        """`t` on the racing clock: a red flag stoppage, until the first car leaves the
        restart lobby's box, does not count."""
        open_ = t - self._stopped if self._stopped is not None and t > self._stopped else 0.0
        return t - open_ - sum(min(t, b) - a for a, b in self._pauses if t > a)

    def _wall(self, r):
        """The time at which the racing clock read `r`."""
        for a, b in self._pauses:
            if r > a:
                r += b - a
        return r

    @staticmethod
    def _first(ent):
        """(time, distance) where `ent`'s history begins; None without one."""
        if ent.cts:
            return ent.cts[0], ent.cds[0]
        return (ent.ts[0], ent.ds[0]) if ent.ts else None

    @staticmethod
    def _last(ent):
        """(time, distance) where `ent`'s history ends; None without one."""
        if ent.ts:
            return ent.ts[-1], ent.ds[-1]
        return (ent.cts[-1], ent.cds[-1]) if ent.cts else None

    @staticmethod
    def _distance_at(ent, t):
        """`ent`'s distance at time t, interpolated; its last one after its history,
        None before it."""
        last = ent.ts[-1] if ent.ts else (ent.cts[-1] if ent.cts else None)
        if last is not None and t >= last:
            return ent.ds[-1] if ent.ds else ent.cds[-1]
        return _across(ent.ds, ent.ts, ent.cds, ent.cts, t)

    def _behind(self, ahead, ent):
        """(laps behind, seconds behind) of `ent` relative to `ahead`."""
        if ahead.distance is None or ent.distance is None:
            return None, None
        laps = self._laps_behind(ahead, ent)
        if laps >= 1:
            return laps, None
        return 0, self._time_behind(ahead, ent)

    def _laps_behind(self, ahead, ent):
        """Whole laps `ent` is behind `ahead`; for a car that took the flag the laps the
        order counts, since a frozen finish distance overshoots the line by chance; in the
        change, until both took over into its lobby, at least the laps when `ahead` stopped."""
        if ent.finished_at is not None and self._finishing_at is not None:
            return max(0, self._cut_laps(ahead) - self._cut_laps(ent))
        shown = self._shown(ent)
        if ahead.finished_at is not None and not self._estimated(ent):
            # Against a frozen finish the laps at that moment, not a distance it closes on.
            then = self._distance_at(ent, ahead.finished_at)
            shown = shown if then is None else then + ent.adjust
        laps = math.floor((self._shown(ahead) - shown) / self.length)
        stop = self._change_stop(ahead, ent)
        taken = ent.lobby > ahead.lobby if ahead.change_anchor is not None else ent.lobby >= ahead.lobby
        if stop is not None:
            # A car driving on to its box while `ahead` stands closes in by distance only.
            a, b = self._distance_at(ahead, stop), self._distance_at(ent, stop)
            held = None if a is None or b is None else \
                math.floor((a + ahead.adjust - b - ent.adjust) / self.length)
            # Past its box without standing, the stand of the car ahead was its gain.
            if held is not None and held > laps:
                past = shown - (a + ahead.adjust - held * self.length)
                # A car that drove out of its box may only queue in the pit lane: count from there.
                queued = ent.halted is not None and shown - ent.halted < PIT_ROW_M
                # Slow further on is a pit lane only within its length, else a spin or a stop on track.
                if taken or ent.change_anchor is not None or past < PIT_ROW_M or queued \
                        or (past < PIT_ROW_M + self._pit_in(ahead, stop) and self._pit_pace(ent, stop)):
                    laps = held
        return laps

    def _pit_in(self, ent, at):
        """The metres `ent` ran below its racing pace into the stand it began at `at`."""
        end = self._distance_at(ent, at)
        start = self._distance_at(ent, at - PACE_S)
        if end is None or start is None:
            return 0.0
        slow, entry = PIT_PACE * (end - start) / PACE_S, end
        for k in range(1, int(PACE_S) + 1):
            d = self._distance_at(ent, at - k)
            if d is None or entry - d >= slow:
                break
            entry = d
        return end - entry

    def _pit_pace(self, ent, at):
        """Whether `ent` now runs well below its racing pace before `at`: in the pit lane."""
        car = self._cars.get(ent.active)
        d0, d1 = self._distance_at(ent, at - PACE_S), self._distance_at(ent, at)
        if car is None or d0 is None or d1 is None:
            return False
        pace = (d1 - d0) / PACE_S
        return pace > GAP_SPEED_MPS and car.speed < PIT_PACE * pace

    def _change_stop(self, ahead, ent):
        """When `ahead` began standing in its box: its stand now, else the stand of its
        latest change while `ent` has not taken over into that lobby; None otherwise."""
        car = self._cars.get(ent.active)
        if self._estimated(ent) or car is None or car.t is None:
            return None
        if ahead.change_anchor is not None:
            return ahead.change_stop
        if ahead.stall is not None and ent.lobby < ahead.lobby:
            return ahead.stall[0]
        return None

    def _time_behind(self, ahead, ent, now=None):
        """Seconds `ent` is behind `ahead` by distance history, also when lapped; None
        without a running time (red flag) or history for that distance, and with `now`
        also while `ahead` is quiet (its history is stale), unless it finished or GT7's
        finish countdown cut it short."""
        if ahead.distance is None or ent.distance is None:
            return None
        if ent.cut_at is not None:
            # Frozen where its data stopped: the gap as it was then.
            reached = self._passed(ahead, ent, ent.distance + ent.adjust)
            return None if reached is None else max(0.0, self._racing(ent.cut_at) - reached)
        if ent.finished_at is not None:
            mine, theirs = self._road_finish(ent), self._road_finish(ahead)
            if mine is not None and theirs is not None and self._ranked_laps(ent) == self._ranked_laps(ahead):
                return max(0.0, self._racing(mine) - self._racing(theirs))
            # At the lap count the order compares: a car ranked ahead can take the flag later.
            laps = self._ranked_laps(ent)
            if laps is not None and laps > 0:
                mine = self._time_at(ent, laps * self.length - ent.adjust)
                theirs = self._passed(ahead, ent, laps * self.length)
                if mine is not None and theirs is not None:
                    return max(0.0, self._racing(mine) - theirs)
            reached = self._passed(ahead, ent, ent.distance + ent.adjust)
            return None if reached is None else max(0.0, self._racing(ent.finished_at) - reached)
        if self._red is not None and ent.waiting and ahead.waiting:
            # Held by the red flag: the difference of their release delays on the grid.
            mine, theirs = self._delay(ent), self._delay(ahead)
            return None if mine is None or theirs is None else max(0.0, mine - theirs)
        if ent.waiting or ahead.waiting:
            return None                            # no running time while only one of them is held
        if now is not None and self._quiet(ahead, now) \
                and ahead.finished_at is None and not self._short_of_flag(ahead):
            return None
        at = ent.distance + ent.adjust - ahead.adjust
        last = self._last(ahead) if ahead.finished_at is not None else None
        if last is not None and at >= last[1]:
            # Past a finished car's last point: the gap where this car passed it.
            mine = self._time_at(ent, last[1] + ahead.adjust - ent.adjust)
            if mine is not None:
                return max(0.0, self._racing(mine) - self._racing(last[0]))
        mine_t, dist = self._cars[ent.active].t, ent.distance
        theirs = self._last(ahead)
        if theirs is not None and 0.0 < mine_t - theirs[0] <= (NO_DATA_S if self._silent(ahead) else SYNC_S):
            # `ahead`'s last sample is older: compare where this car was at that moment.
            then = self._distance_at(ent, theirs[0])
            if then is not None:
                mine_t, dist = theirs[0], then
        reached = self._passed(ahead, ent, dist + ent.adjust)
        if reached is None:
            return self._gap_by_speed(ahead, ent)
        return max(0.0, self._racing(mine_t) - reached)

    def _delay(self, ent):
        row = self._grid["rows"].get(ent.entry) if self._grid is not None else None
        return None if row is None else row["gap"]

    def _synced(self, ents, now):
        """Each running car's shown distance at one moment: the oldest last sample of
        the cars within SYNC_S of the newest, so a fresher sample does not rank a car
        ahead of one it trails on the road. A car silent for longer that was moving keeps
        its distance to the nearest running car, the one ahead first, until it is quiet;
        quiet, held and standing cars keep their last distance."""
        lasts = {e.entry: self._last(e) for e in ents
                 if e.distance is not None and not e.waiting and not e.held and not self._estimated(e)
                 and e.finished_at is None and not self._quiet(e, now)}
        lasts = {k: v for k, v in lasts.items() if v is not None}
        if len(lasts) < 2:
            return {}
        newest = max(v[0] for v in lasts.values())
        at = min(v[0] for v in lasts.values() if v[0] >= newest - SYNC_S)
        out = {}
        for e in ents:
            last = lasts.get(e.entry)
            if last is not None and last[0] > at:
                d = self._distance_at(e, at)
                if d is not None:
                    out[e.entry] = d + e.adjust
        silent = [e for e in ents if e.entry in lasts and lasts[e.entry][0] < at and self._silent(e)]
        running = [e for e in ents if e.entry in lasts and e not in silent]
        for e in silent:
            car = self._cars[e.active]
            if car.speed < GAP_SPEED_MPS:
                continue                       # standing, also in the box: it stays there
            then, mine = lasts[e.entry][0], lasts[e.entry][1] + e.adjust
            near = []
            for r in running:
                d, now_d = self._distance_at(r, then), out.get(r.entry, self._shown(r))
                if d is not None and now_d is not None:
                    near.append((d + r.adjust - mine < 0, abs(d + r.adjust - mine), now_d - (d + r.adjust)))
            if near:
                out[e.entry] = mine + min(near)[2]
        for e in ents:
            # An estimate moves back with its reference.
            ref = self._entries.get(self._est[e.entry]["ref"]) if self._estimated(e) else None
            if ref is not None and ref.entry in out and self._shown(e) is not None:
                out[e.entry] = self._shown(e) - (self._shown(ref) - out[ref.entry])
        return out

    def _passed(self, ahead, ent, at):
        """The racing time `ahead` passed the shown distance `at` that `ent` compares with
        it; None outside its history. A car that resumed from a red flag behind the
        restart point of `ahead` compares, up to a lap past that point, with `ahead`'s
        pass after the restart plus the time `ahead` took to its restart point before
        the red flag, so neither car's way out of the box meets the other's flying lap."""
        mine, theirs = ent.resumed, ahead.resumed
        if mine is not None and theirs is not None and mine[0] == theirs[0]:
            own, lead = mine[2] + ent.adjust, theirs[2] + ahead.adjust
            behind = lead - own
            if behind > 1.0 and own <= at < lead + self.length:
                after = self._time_at(ahead, at + behind - ahead.adjust)
                before = self._racing_at(ahead, own - ahead.adjust)   # where `ent` restarted
                if after is not None and before is not None:
                    return self._racing(after) - (self._racing(theirs[1]) - before)
        reached = self._time_at(ahead, at - ahead.adjust)
        if reached is None:
            return None
        end = ent.ends.get(ent.lobby)
        if ahead.stall is not None and ent.lobby == ahead.lobby and end is not None \
                and at >= end and reached < ahead.stall[1]:
            # Both took over in the next lobby: `ahead`'s stand for the change is no gap.
            stop, out = ahead.stall
            return self._racing(min(reached, stop)) + self._racing(out) - self._racing(stop)
        return self._racing(reached)

    def _racing_at(self, ent, d):
        """The racing time `ent` passed raw distance d; None outside its history. Between
        its last distance before a restart and its anchor it moves on the racing clock,
        so it never lands in the stoppage."""
        t = self._time_at(ent, d)
        if t is None or ent.resumed is None:
            return None if t is None else self._racing(t)
        _, exit_t, anchor = ent.resumed
        i = bisect.bisect_left(ent.ts, exit_t)
        if i:
            t0, d0 = ent.ts[i - 1], ent.ds[i - 1]
        else:
            j = bisect.bisect_left(ent.cts, exit_t)
            if not j:
                return self._racing(t)
            t0, d0 = ent.cts[j - 1], ent.cds[j - 1]
        if not d0 < d < anchor:
            return self._racing(t)
        r0, r1 = self._racing(t0), self._racing(exit_t)
        return r0 + (r1 - r0) * (d - d0) / (anchor - d0)

    def _gap_by_speed(self, ahead, ent):
        """The distance to `ahead` at `ent`'s speed: an estimate while `ahead`'s history
        does not reach back to `ent` (both started counting mid-lap); None when slow."""
        car = self._cars.get(ent.active)
        if car is None or car.speed < GAP_SPEED_MPS:
            return None
        return max(0.0, self._shown(ahead) - self._shown(ent)) / car.speed

    def _winner(self):
        """The car classified first after the flag regardless of laps: the first flag's
        car when it led in race distance. An endurance flag can fall on the road ahead
        of the distance leader after a red flag restart; then the order alone decides."""
        e = self._winner_entry
        if self._finishing_at is None or e is None or e.distance is None or self._out(e) \
                or (e.active is None and not self._estimated(e)):
            return None
        return e

    def _ranked_laps(self, ent):
        """The race laps the order counts for `ent`; after the flag never more than the
        winner's, or without one the leader's when the flag fell."""
        shown = self._shown(ent)
        if shown is None or not self.length:
            return None
        laps = math.floor(shown / self.length)
        if self._finishing_at is None:
            return laps
        ref = self._flag_entry
        if ref is not ent and self._road_finish(ent) is not None and self._road_finish(ref) is not None:
            # Both lines sit on the road: the whole laps between them, whatever the box
            # offsets; corrections since the restart count only by their whole laps.
            lead = self._shown(ref)
            between = (lead - self._road_post(ref)) - (shown - self._road_post(ent))
            laps = math.floor(lead / self.length) - round(between / self.length) \
                - self._road_laps(ref) + self._road_laps(ent)
        winner = self._winner()
        cap = math.floor(self._shown(winner) / self.length) if winner is not None else self._flag_laps
        return min(laps, cap)

    def _listed(self, e):
        """Whether `e` ranks in the standings: a car racing, held or estimated."""
        return not self._out(e) and (e.active is not None or self._estimated(e) or e.waiting)

    def _ended_view(self):
        """The standings under the red flag at the end, each listed car with a distance
        classified where they put it."""
        st = self._standings(self._ended)
        listed = {e.entry for e in self._entries.values() if self._listed(e)}
        rows = self._grid["rows"]
        for r in st["entries"]:
            r["waiting"] = False
            row = rows.get(r["entry"])
            if not r["driver_registered"] and row is not None and row.get("driver"):
                # After a relay restart no sample comes back: the name the team crashed with stays.
                r["driver_registered"] = row["driver"]
                r["driver"] = self.display_name(r["entry"], row["driver"])
            if r["entry"] in listed and r["distance_m"] is not None:
                r["finished"], r["status"] = True, "est" if r["status"] == "est" else "racing"
        return dict(st, red_flag=None, finish_due=False, result_frozen=True,
                    restart=dict(st["restart"], open=False, hold=False))

    def standings(self, now):
        if self._ended is not None:
            return self._ended_view()
        st = self._standings(now)
        if not self._finished:
            return st
        if self._gaps_kept:
            for row in st["entries"]:
                row.update(self._final_gaps.get(row["entry"], {}))
        else:
            self._final_gaps = {r["entry"]: {k: r[k] for k in RESULT_GAPS} for r in st["entries"]}
        return st

    def _standings(self, now):
        self._advance(now)
        place = {n: i for i, n in enumerate(self._roster)}
        live = [e for e in self._entries.values() if not self._out(e)]
        ents = [e for e in live if self._listed(e)]
        idle = [e for e in live if e.active is None and not self._estimated(e) and not e.waiting] + \
            [self._ghost(n) for n in self._roster if n not in self._entries and n not in self._retired]
        idle.sort(key=lambda e: place.get(e.entry, len(place)))
        out = [e for e in self._entries.values() if self._out(e)] + \
            [self._ghost(n) for n in self._roster if n in self._retired and n not in self._entries]
        out.sort(key=lambda e: (-self._shown(e) if e.distance is not None else math.inf, e.entry))
        winner = self._winner()
        synced = self._synced(ents, now)

        def key(e):
            shown = self._shown(e)
            dist = synced.get(e.entry, shown if shown is not None else -math.inf)
            if self._finishing_at is None:
                # On a tie an estimate stays on its side of its reference.
                side = (-1.0 if self._est[e.entry]["ahead"] else 1.0) if self._estimated(e) else 0.0
                return (0, -dist, side, 0.0, "")
            if e is winner:
                return (-1, 0, 0.0, 0.0, "")
            if e.cut_at is not None:
                # Behind the cars that took the flag on its lap, in road order among the cut.
                laps = self._cut_laps(e)
                return (0, -(-1 if laps is None else laps), math.inf, -dist, e.entry)
            laps = self._ranked_laps(e)
            laps = -1 if laps is None else laps
            # Whoever reached that lap count first is ahead, finished or still running.
            reached = self._time_at(e, laps * self.length - e.adjust) if laps >= 0 else None
            est = self._est.get(e.entry) if self._estimated(e) else None
            ref = self._entries.get(est["ref"]) if est else None
            if ref is not None and laps >= 0:
                at = self._time_at(ref, laps * self.length - ref.adjust)
                if est["ahead"] and at is None and self._shown(ref) is not None:
                    # The reference is not there yet: it was this far behind.
                    at = self._time_at(ref, laps * self.length - (est["held"] - self._shown(ref)) - ref.adjust)
                    reached = at
                else:
                    reached = None if at is None else at + (-est["lag"] if est["ahead"] else est["lag"])
            road = self._road_finish(e)
            if road is not None:
                reached = road
            elif self._flag_road and e.finished_at is None and est is None \
                    and self._flag_entry is not None and laps == self._ranked_laps(self._flag_entry):
                # On the road it completes the flag car's laps at its flag, not before now.
                car = self._cars.get(e.active) or _NO_CAR
                reached = now - self._road_part(e) / max(car.speed or 0.0, GAP_SPEED_MPS)
            if reached is None:
                reached = e.finished_at if e.finished_at is not None else math.inf
            return (0, -laps, reached, -dist, e.entry)
        keys = {e.entry: key(e) for e in ents}
        if self._finishing_at is not None:
            self._road_order(ents, keys)
        ents.sort(key=lambda e: keys[e.entry])
        mismatch = self._mismatches(ents)
        lap = self._lap_display(ents, now)
        ranked = len(ents)
        # Gaps are measured from the first car with data; an estimated leader shifts them later.
        base = next((k for k, e in enumerate(ents) if not self._estimated(e)), 0)
        ents += idle + out
        rows = []
        for i, e in enumerate(ents):
            car = self._cars.get(e.active) or _NO_CAR
            quiet, retired = self._quiet(e, now), self._out(e)
            lapped = gap = interval = gap_time = interval_time = None
            if self._timed(e, now):
                lapped, gap = self._behind(ents[base], e) if i != base else (0, 0)
                interval = self._behind(ents[i - 1], e)[1] if i else None
                gap_time = self._time_behind(ents[base], e, now) if i != base else 0.0
                interval_time = self._time_behind(ents[i - 1], e, now) if i else None
            shown = self._shown(e)
            est = self._est.get(e.entry)
            rows.append({
                "entry": e.entry, "conn": e.active,
                "driver": self._driver(e.entry, car.name), "driver_registered": car.name,
                "distance_m": None if shown is None else round(shown, 1),
                "laps": max(0, self._ranked_laps(e)) if shown is not None else 0,
                "gap_s": None if lapped else (None if gap is None else round(gap, 2)),
                "interval_s": None if interval is None else round(interval, 2),
                "gap_time_s": None if gap_time is None else round(gap_time, 2),
                "interval_time_s": None if interval_time is None else round(interval_time, 2),
                "quiet_s": None if car.t is None else round(max(0.0, now - car.t), 1),
                "in_box": bool(car.in_box),
                "lapped": lapped or 0,
                "status": "retired" if retired else
                          ("est" if self._estimated(e) else
                           "no_sender" if e.active is None else "no_data")
                          if quiet and (e.finished_at is None or self._estimated(e)) and not self._short_of_flag(e) else
                          "waiting" if e.distance is None else
                          "box" if car.in_box else
                          "red_flag" if e.waiting else "racing",
                "finished": e.finished_at is not None and not retired,
                "waiting": e.waiting,
                "pit_stops": max(0, e.pit_stops + e.pit_adjust),
                "tyre_log": list(e.tyre_log),
                "correction_m": round(e.adjust, 1),
                "last_lap_ms": e.last_lap_ms, "stint_laps": e.stint_laps,
                "fuel_l": None if car.fuel is None or retired else round(car.fuel, 1),
                **dict(zip(("x", "z"), (None, None) if retired else
                           self._est_xy(e) if self._estimated(e) and quiet
                           else (car.x, car.z), strict=True)),
                "rejoin": e.rejoin, "rejoin_lead": e.entry in self._rejoin_lead,
                "lobby": e.lobby, "changing": self._changing(e, now),
                "change_stand": self._change_stand(e, car, now),
                "gt7_position": car.position,
                "position_mismatch": e.entry in mismatch,
                "estimate": None if est is None else {"ref": est["ref"], "seconds": est["seconds"],
                                                      "ahead": est["ahead"], "frozen": bool(est.get("dc"))},
                "early_exit": None if e.early is None else {
                    "conn": getattr(self._early_car(e), "conn", None), "driver": self.display_name(e.entry, e.early["driver"]),
                    "anchors": self._anchors(e)},
                "session_doubt": {"lap": e.doubt} if self._doubtful(e) else None,
                "class": None, "class_pos": None, "class_gap_s": None, "class_interval_s": None,
                "class_lapped": None, "class_gap_time_s": None, "class_interval_time_s": None})
        self._estimate_gaps(ents, rows, now)
        classes = self._class_pass(ents, rows, ranked, now)
        self._hand_order(rows, ranked)
        self._hold_gaps(rows, ranked)
        shown = {name: self._lap_display([e for e in ents[:ranked] if self._classes.get(e.entry, "") == name], now)
                 for name in classes}
        # A class count shows only with the overall one; in endurance on the class leader's final lobby counter.
        class_counts = {name: lap["count"] is not None and (not self.multi_lobby or d["count"] is not None)
                        for name, d in shown.items()}
        first = next((name for name in classes if name), None)
        class_lap = {}
        class_count = {}
        for name, d in shown.items():
            members = [e for e in ents[:ranked] if self._classes.get(e.entry, "") == name]
            lead = members[0] if members else None
            real = next((e for e in members if not self._estimated(e)), lead)
            # The first class runs the overall count, which `_lap_display` already caps.
            count = self._race_count(real, self._class_laps.get(name)) \
                if name and name != first and class_counts[name] else None
            leader = d["leader"]
            if leader is not None and count and (self._finishing_at is not None
                                                 or (lead is not None and self._estimated(lead))):
                leader = min(leader, count)
            class_lap[name] = leader
            class_count[name] = d["count"] if name == first else count
        runners = self._lobby_runners(now)
        class_lobby_lap = {name: max((c.lap for e, c in runners if self._classes.get(e.entry, "") == name),
                                     default=None) for name in classes}
        red = None if self._red is None else dict(self._red, repeats=self._grid["repeats"])
        return {"state": self._state(), "line_length_m": self.length, "red_flag": red,
                "restart_mode": self._restart_mode, "restart": self._restart_view(),
                "lobby": self._lobby,
                "fastest": self.fastest,
                "lap": lap, "lobby_lap": self._lobby_lap(now), "classes": classes, "class_lap": class_lap,
                "class_counts": class_counts, "class_count": class_count, "class_lobby_lap": class_lobby_lap,
                "finish_due": self.finish_due(now), "entries": rows}

    def _hold_gaps(self, rows, ranked):
        """In the hold after Restart released each waiting grid car keeps its delay as
        its desk gap, and the difference to the waiting car ahead as its interval; per
        class, its delay behind the class leader's when that leader is a grid car."""
        if not self._holding():
            return
        delay = {e.entry: self._grid["rows"][e.entry]["gap"] for e in self._grid_cars()}

        def held(row):
            return row["waiting"] and row["entry"] in delay

        def diff(row, ahead, interval=False):
            a, b = delay[row["entry"]], delay.get(ahead["entry"])
            if a is None or b is None:
                return None
            return round(abs(a - b) if interval else max(0.0, a - b), 2)   # a hand order may put a longer delay ahead
        lead = {}
        for i in range(ranked):
            row = rows[i]
            lead.setdefault(row["class"], row)
            if not held(row):
                continue
            mine = delay[row["entry"]]
            row["gap_time_s"] = None if mine is None else round(mine, 2)
            row["interval_time_s"] = diff(row, rows[i - 1], True) if i and held(rows[i - 1]) else None
            if row["class"] is not None:
                prev = next((r for r in reversed(rows[:i]) if r["class"] == row["class"]), None)
                row["class_gap_time_s"] = diff(row, lead[row["class"]])
                row["class_interval_time_s"] = diff(row, prev, True) if prev is not None and held(prev) else None

    def _restart_view(self):
        grid = self._grid
        if grid is None:
            return None
        return dict({k: grid[k] for k in ("crash", "point", "point_by", "rev", "open", "hold", "stint", "next")},
                    next_ok=self._next_ok(), fixed=self._stint_fixed(), places=self.restart_places(),
                    end_ok=self._red is not None and not self.restart_begun() and not self._finished)

    def _road_order(self, ents, keys):
        """After the flag, cars still running on one ranked lap follow the road: each car
        of that lap, a finished one at its frozen distance too, takes the earliest time
        at that lap of the running cars behind it."""
        groups = {}
        for e in ents:
            k = keys[e.entry]
            shown = self._shown(e)
            if k[0] == 0 and not self._estimated(e) and shown is not None \
                    and math.floor(shown / self.length) == -k[1]:
                groups.setdefault(k[1], []).append(e)
        for group in groups.values():
            group.sort(key=lambda e: keys[e.entry][3])
            # Finished cars keep their flag order: they swap road places among themselves.
            done = [e for e in group if e.finished_at is not None]
            places = [keys[e.entry][3] for e in done]
            for e, d in zip(sorted(done, key=lambda e: e.finished_at), places, strict=True):
                k = keys[e.entry]
                keys[e.entry] = (k[0], k[1], k[2], d, k[4])
            group.sort(key=lambda e: keys[e.entry][3])
            earliest = math.inf
            for e in reversed(group):
                k = keys[e.entry]
                if e.finished_at is None:
                    earliest = min(earliest, k[2])
                keys[e.entry] = (k[0], k[1], min(k[2], earliest), k[3], k[4])

    def _estimate_gaps(self, ents, rows, now):
        """An estimated car's gaps are its reference's plus the seconds behind, minus
        them ahead. An estimated leader puts every gap relative to itself; the
        intervals next to an estimate follow from the gaps."""
        by_entry = {r["entry"]: r for r in rows}
        keys = ("gap_s", "gap_time_s")
        for e, row in zip(ents, rows, strict=True):
            if self._estimated(e):
                est = self._est[e.entry]
                ref = by_entry.get(est["ref"]) or {}
                lag = -est["lag"] if est["ahead"] else est["lag"]
                row.update({k: None if ref.get(k) is None else ref[k] + lag for k in keys})
        led = bool(ents) and self._estimated(ents[0]) and not self._dc_stopped(ents[0])
        lead = self._shown(ents[0]) if ents else None
        # A lapped reference has no gap_s; its time gap places the leader then.
        lead_gap = next((rows[0][k] for k in keys if rows[0][k] is not None), None) if led else 0.0
        shift = {k: rows[0][k] if led and rows[0][k] is not None else lead_gap for k in keys}
        for i, (e, row) in enumerate(zip(ents, rows, strict=True)):
            if self._dc_stopped(e):
                row.update({k: None for k in keys})     # a disconnected car has no gap, like any quiet car
            elif self._estimated(e) or (led and self._timed(e, now)):
                for k in keys:
                    row[k] = 0.0 if not i else None if row[k] is None or shift[k] is None \
                        else round(max(0.0, row[k] - shift[k]), 2)
                shown = self._shown(e)
                lapped = self._laps_behind(ents[0], e) if i and None not in (lead, shown) else 0
                row["lapped"] = max(0, lapped)
                if lapped >= 1:
                    row["gap_s"] = None
            elif not (i and self._estimated(ents[i - 1])):
                continue
            if i:
                # Like behind a quiet DC car, the interval goes to the car ahead of a stopped estimate.
                j = i - 1
                while j > 0 and self._dc_stopped(ents[j]):
                    j -= 1
                prev = rows[j]
                for key, by in (("interval_s", "gap_s"), ("interval_time_s", "gap_time_s")):
                    a, b = row[by], prev[by]
                    row[key] = None if a is None or b is None else round(max(0.0, a - b), 2)

    def _timed(self, e, now):
        """Whether a row's gaps are measured: a running car with data, or a finished one
        (a finish is final)."""
        return e.distance is not None and not self._out(e) \
            and (not self._quiet(e, now) or e.finished_at is not None or self._short_of_flag(e)
                 or (e.waiting and self._red is not None))

    def _class_pass(self, ents, rows, ranked, now):
        """Fill each row's class fields like the overall ones, within its class, and
        return the class names in order; [] with fewer than two named classes."""
        names = list(dict.fromkeys(self._classes.get(e.entry, "") for e in ents))
        if len([n for n in names if n]) < 2:
            return []
        if "" in names:
            names.remove("")
            names.append("")
        members = {}
        for i, e in enumerate(ents):
            cls = self._classes.get(e.entry, "")
            members.setdefault(cls, []).append(i)
            rows[i].update({"class": cls, "class_pos": len(members[cls])})
        for idx in members.values():
            # Retired and no_sender rows rank behind; a stopped estimate is measured like a quiet DC car.
            refs = [i for i in idx if i < ranked and not self._dc_stopped(ents[i])]
            for i in idx:
                if i < ranked and self._dc_stopped(ents[i]):
                    rows[i].update(class_lapped=0, class_gap_s=None, class_gap_time_s=None, class_interval_s=None,
                                   class_interval_time_s=None)
            for k, i in enumerate(refs):
                lead, e, row = ents[refs[0]], ents[i], rows[i]
                prev = ents[refs[k - 1]] if k else None
                live = self._timed(e, now)
                lapped = gap = interval = gap_time = None
                if not k:
                    lapped, gap = (0, 0) if live or self._estimated(e) else (None, None)
                    gap_time = 0.0 if gap is not None else None
                elif self._estimated(e) or self._estimated(lead):
                    if live or self._estimated(e):
                        lapped, gap = self._class_gap_from_rows(rows[refs[0]], row, lead, e)
                        gap_time = self._row_time_gap(rows[refs[0]], row)
                elif live:
                    lapped, gap = self._behind(lead, e)
                    gap_time = self._time_behind(lead, e, now)
                gap = None if lapped or gap is None else round(gap, 2)
                row["class_gap_time_s"] = None if gap_time is None else round(gap_time, 2)
                interval_time = None
                if k and (self._estimated(e) or self._estimated(prev)):
                    ahead = rows[refs[k - 1]]["class_gap_s"]
                    interval = None if gap is None or ahead is None else round(max(0.0, gap - ahead), 2)
                    a, b = rows[refs[k - 1]]["class_gap_time_s"], row["class_gap_time_s"]
                    interval_time = None if a is None or b is None else max(0.0, b - a)
                elif k and live:
                    interval = self._behind(prev, e)[1]
                    interval = None if interval is None else round(interval, 2)
                    interval_time = self._time_behind(prev, e, now)
                row.update(class_lapped=lapped or 0, class_gap_s=gap, class_interval_s=interval,
                           class_interval_time_s=None if interval_time is None else round(interval_time, 2))
        return names

    def _class_gap_from_rows(self, lead_row, row, lead, e):
        """(laps, seconds) of `e` behind its class leader from their overall rows: the
        rule for estimated cars, whose own history is stale."""
        if self._shown(lead) is None or self._shown(e) is None:
            return None, None
        laps = self._laps_behind(lead, e)
        if laps >= 1:
            return laps, None
        return 0, self._row_time_gap(lead_row, row)

    @staticmethod
    def _row_time_gap(lead_row, row):
        """Seconds between two overall rows' time gaps; None without both."""
        t0, t1 = lead_row["gap_time_s"], row["gap_time_s"]
        return None if t0 is None or t1 is None else max(0.0, t1 - t0)

    def _lap_display(self, ordered, now):
        """{leader, count}: the leader's running race lap (the formation lap is no race
        lap) against the lap count in race laps (`_race_count`), never past it; after the
        flag a finished leader's race laps."""
        count = self.lap_count if self.finish_mode == "laps" else None
        lead = ordered[0] if ordered and self._shown(ordered[0]) is not None else None
        if lead is None:
            return {"leader": None, "count": None if self.multi_lobby else self._race_count(None, count)}
        real = next((e for e in ordered if not self._estimated(e)), lead)   # an estimate has no counter
        leader = max(0, math.floor(self._shown(lead) / self.length)) + 1
        if lead.finished_at is not None and self._finishing_at is not None:
            leader = min(leader, max(1, self._ranked_laps(lead)))   # a finished leader runs no further lap
        count = self._race_count(real, count)
        return {"leader": leader if count is None else min(leader, count), "count": count}

    def _race_count(self, ent, count):
        """A lap count of GT7's counter in race laps. A single lobby counts the formation
        lap; in endurance it is the final lobby's count for `ent`'s car there: the race
        laps it has completed when its counter passes `count`, where the flag falls.
        None without a count, or in endurance before `ent` runs in the final lobby; never below 1."""
        if not count:
            return None
        if not self.multi_lobby:
            return max(1, count - (1 if self.formation else 0))
        car = self._cars.get(ent.active) if ent is not None else None
        if car is None or car.line is None or not self._final_car(ent):
            return None
        return max(1, math.floor((car.anchor + ent.adjust - car.f0) / self.length) + count + 1 - car.lap0)

    def _lobby_runners(self, now):
        """(entry, car) of each running car of the field lobby that counted since it began
        or restarted."""
        return [(e, c) for e in self._entries.values()
                if not self._out(e) and not e.waiting and e.finished_at is None and e.since is not None
                and e.lobby == self._lobby
                and (self._lobby_at is None or e.since >= self._lobby_at) and not self._quiet(e, now)
                for c in [self._cars.get(e.active)] if c is not None and c.counting and c.lap is not None]

    def _lobby_lap(self, now):
        """GT7's counter of the field lobby: the highest among its running cars that
        counted since it began or restarted; None before one does."""
        return max((c.lap for _e, c in self._lobby_runners(now)), default=None)

    def _mismatches(self, ordered):
        """Entries whose GT7 positions contradict the distance order (single lobby only)."""
        if self.multi_lobby:
            return set()
        known = [(e.entry, self._cars[e.active].position) for e in ordered
                 if e.distance is not None and e.active in self._cars and self._cars[e.active].position]
        out = set()
        for i, (a, pa) in enumerate(known):
            for b, pb in known[i + 1:]:
                if pb < pa:
                    out.update((a, b))
        return out
