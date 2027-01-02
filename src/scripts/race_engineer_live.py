"""One bounded live analysis worker and one shared local recording recovery worker."""

import collections
import copy
import hashlib
import json
import logging
import math
import os
import queue
import threading
import time
import uuid
import zlib

import gt7_context
import gt7_track_definitions
import gt7_track_pick
import gt7_laps
import gt7_recording
import gt7_shifts
import gt7_telemetry

LOG = logging.getLogger("racecast.relay.engineer")
PACKETS_MAX = 2048
SAMPLES_MAX = 20001
PENDING_MAX = 4
SESSIONS_MAX = 8
SUMMARIES_MAX = 4096             # a 24 h race on the shortest tracks stays below it
DETAILS_MAX = 16
DETAIL_BYTES_MAX = 16 * 1024 * 1024
ENTRY_BYTES_MAX = 1024 * 1024
RECOVERY_MAX = 8
ARCHIVE_BYTES_MAX = 256 * 1024 * 1024    # compressed older laps; 24 h need about 40 MB
STALE_S = 5.0
LOADING_MIN_S = 0.25  # GT7 flags `loading` for single packets while the car drives on
CHECK_S, CHECK_SHARE = 0.2, 0.1   # the file checks run this often, and take at most this share of the time
BEHIND_S, CAUGHT_UP_S = 5.0, 1.0   # when a backlog of the analysis is logged, and when it is over
AUTOPILOT_ONSET_S = 2.0  # GT7's auto drive takes the car over at most this long after the finish line
AUTOPILOT_HOLD_S = 1.0  # a gear change also cuts the throttle under a held pedal, far shorter
PEDAL_HELD = 200  # throttle input (0-255) that counts as a held pedal
EMPTY_TANK_L = 0.05
LINE_LEAD_S = 0.25  # the driver was on the throttle this shortly before the line
GRID_STAND_S = 10.0  # a pit box lets the car go after about 3 s, a grid holds it until the lights
ROLL_MPS = 5.0
AUTO_ROLL_S = 1.0  # a gear change parts throttle and pedal for about 0.1 s
PEDAL_ROLL_S = 2.0
GRID_RUN_S = 10.0  # the last grid slot reaches the line sooner than this
PEDAL_GAP = 40  # throttle and pedal (0-255) further apart than this: GT7 drives
SUMMARY_FIELDS = frozenset((
    "measurement_hash",
    "_context_source",
    "id",
    "session_id",
    "version",
    "context_revision",
    "_start_wall",
    "_end_wall",
    "recording_session",
    "session",
    "lap",
    "state",
    "detail_state",
    "gt7_time_s",
    "time_s",
    "relay_time_s",
    "status",
    "reason",
    "car_id",
    "car",
    "track_id",
    "track",
    "layout",
    "distance_m",
    "length_m",
    "sectors",
    "fuel_used_l",
    "fuel_burn_l",
    "top_speed_kmh",
    "line_position",
    "line_car_count",
    "lap_role",
    "pit_entry_lap",
    "after_service",
    "capture_complete",
    "trace_complete",
    "time_valid",
    "data_quality",
    "reasons",
    "pace_eligible",
    "comparison_eligible",
    "analysis_role",
    "compound",
    "elapsed_s",
    "observed_from_line",
    "provisional_comparison_eligible",
    "definition_fingerprint",
    "sector_variant_id",
    "larger_sectors",
    "track_definition_warnings",
    "context_confirmed",
    "context_warnings",
    "tyre_age_laps",
    "start_t_s",
    "end_t_s",
))


def _summary(row):
    result = {k: v for k, v in row.items() if k in SUMMARY_FIELDS}
    # Eligible laps have no contradictory known strategy values. Preserve just
    # those constraints for shared compatible(), without repeating free notes.
    strategy = {}
    for declared in row.get("strategies") or [row.get("strategy", {})]:
        strategy.update({
            k: declared[k]
            for k in ("fuel_map", "shortshift")
            if declared.get(k) is not None
        })
        if declared.get("targets"):
            strategy.setdefault("targets", {}).update(declared["targets"])
    result.update(
        context_settings={
            k: v
            for k, v in row.get("context_settings", {}).items()
            if k
            in (
                "bop",
                "fixed_setup",
                "tyre_x",
                "fuel_x",
                "time_progression",
                "time_of_day",
            )
        },
        settings_confirmed=row.get("settings_confirmed", False),
        strategy=strategy,
        strategies=[strategy],
    )
    return result


def _measurement_hash(row):
    keys = (
        "gt7_time_s",
        "trace",
        "sectors",
        "points",
        "fuel_used_l",
        "car_id",
        "capture_complete",
        "data_quality",
        "distance_m",
    )
    raw = json.dumps(
        {k: row.get(k) for k in keys}, sort_keys=True, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _finite(value):
    return value if isinstance(value, (int, float)) and math.isfinite(value) else None


def theoretical(laps):
    """The headline theoretical best (#813): the best larger-sector composition over
    `laps`, the eligible pool, via the same gt7_track_definitions.theoretical the
    report and workspace use. The newest lap's definition and variant decide, and only
    laps on exactly that variant compose. A dict {time_s, confirmed, sectors}, or None
    without larger sectors: the 200 m mini-sector sum never stands in for it."""
    rows = [r for r in laps if r.get("larger_sectors")]
    if not rows:
        return None
    larger, fingerprint = rows[-1]["larger_sectors"], rows[-1].get("definition_fingerprint")
    same = [r for r in rows if r.get("definition_fingerprint") == fingerprint
            and r["larger_sectors"].get("variant_id") == larger.get("variant_id")
            and r["larger_sectors"].get("bounds_m") == larger.get("bounds_m")]
    definition = {"fingerprint": fingerprint, "reviewed": bool(larger.get("reviewed")),
                  "version": None,
                  "variants": [{"id": larger.get("variant_id"), "name": larger.get("name"),
                                "kind": larger.get("kind"), "reviewed": bool(larger.get("reviewed")),
                                "bounds_m": larger.get("bounds_m"),
                                "sector_names": larger.get("names") or []}]}
    try:
        result = gt7_track_definitions.theoretical(same, definition, larger.get("variant_id"))
    except (ValueError, TypeError, KeyError):
        return None
    if _finite(result.get("time_s")) is None:
        return None
    times = [r["time_s"] for r in same if _finite(r.get("time_s")) is not None]
    # Rounding every sector can sum a few ms above the lap that set them all.
    value = round(min([result["time_s"]] + times), 3)
    return {"time_s": value, "confirmed": bool(result.get("confirmed")),
            "sectors": larger.get("name")}


def _carry_larger_sectors(new, old):
    """A retained summary has no trace, so re-annotating it (a context change) can
    rebuild no larger-sector times: the automatic provisional definition even needs a
    trace to exist. Keep the times measured earlier when the re-annotation produced
    no definition or the same one without times; a genuinely different definition
    stays empty until a lap with a trace measures it."""
    measured = old.get("larger_sectors")
    current = new.get("larger_sectors")
    if not measured or not measured.get("times_s") or all(t is None for t in measured["times_s"]):
        return new
    if current and current.get("times_s") and any(t is not None for t in current["times_s"]):
        return new
    if current and (new.get("definition_fingerprint") != old.get("definition_fingerprint")
                    or current.get("bounds_m") != measured.get("bounds_m")):
        return new
    return dict(new, larger_sectors=measured,
                definition_fingerprint=old.get("definition_fingerprint"),
                sector_variant_id=old.get("sector_variant_id"))


def mini_sector_sum(laps):
    """Diagnostic only: the best 200 m mini-sector times summed (#813)."""
    return gt7_laps.theoretical_best(laps)


def instruments(pkt):
    """Only measured channels; a missing/nonfinite channel stays unavailable."""
    x, z = _finite(pkt.pos_x), _finite(pkt.pos_z)
    return {
        "position": {"x": x, "z": z}
        if pkt.on_track and not pkt.loading and x is not None and z is not None
        else None,
        "race_position": pkt.race_position if pkt.on_track and not pkt.loading else None,
        "car_count": pkt.car_count if pkt.on_track and not pkt.loading else None,
        "speed_kmh": _finite(pkt.speed_mps * 3.6),
        "throttle": _finite(pkt.throttle / 255 * 100),
        "brake": _finite(pkt.brake / 255 * 100),
        "fuel_l": _finite(pkt.fuel_level),
        "tyres_c": [_finite(v) for v in pkt.tyre_temp],
        "steer_rad": _finite(pkt.steer_rad),
    }


def _record_stamp(source, path):
    st = os.stat(path)
    context_path = gt7_context._stem(path) + ".context.json"
    try:
        ctx = os.stat(context_path)
        context_stamp = (
            ctx.st_dev,
            ctx.st_ino,
            ctx.st_size,
            ctx.st_mtime_ns,
            ctx.st_ctime_ns,
        )
    except FileNotFoundError:
        context_stamp = (None, None, None, None, None)
    return (
        source,
        os.path.realpath(path),
        st.st_dev,
        st.st_ino,
        st.st_size,
        st.st_mtime_ns,
        context_stamp,
    )


def _prefix_digest(path, size, stopped=None):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        remaining = size
        while remaining:
            if stopped and stopped():
                raise ValueError("Recovery stopped")
            chunk = fh.read(min(65536, remaining))
            if not chunk:
                raise ValueError("Recording prefix truncated")
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def _bounded_recording(
    path, source, tracks, cars, targets, limit=None, stopped=None, definitions=None
):
    """Streaming local replay with finite retention, including explicitly requested laps."""
    replay = gt7_laps._Replay()
    replay.eng.track_db = tracks
    pick = gt7_track_pick.recording_pick(path)
    context = gt7_context.Store.for_recording(path).read()
    summaries, details = collections.OrderedDict(), collections.OrderedDict()
    previous = collections.OrderedDict()
    boundary_keys = {
        (int(session), stint["start_lap"])
        for session, declared in context["data"].get("sessions", {}).items()
        for stint in declared.get("stints", [])
    }
    boundaries = {}
    sizes = {}

    def drain(wall, final=False):
        while replay.laps:
            raw = replay.laps[0]
            if (
                not final
                and raw.get("gt7_time_s") is None
                and replay.times.waiting(raw, wall)
                and len(replay.laps) <= PENDING_MAX
            ):
                break
            replay.laps.pop(0)
            replay.times._waiting = [
                p for p in replay.times._waiting if p[0] is not raw
            ]
            samples, tyres = replay.lap_samples.pop(0), replay.lap_tyres.pop(0)
            found = gt7_recording.session_tracks([raw], tracks, pick=pick).get(
                raw["session"]
            )
            row = gt7_laps._indexed_lap(
                source,
                raw,
                samples,
                tyres,
                replay.first,
                tracks,
                cars,
                found,
                after_service=previous.get(raw["session"], (None, False))[1],
            )
            preceding = previous.get(raw["session"], (None, False))[0]
            previous[raw["session"]] = (raw["lap"], gt7_laps._serves_next(raw))
            while len(previous) > SESSIONS_MAX:
                previous.popitem(last=False)
            row["measurement_hash"] = _measurement_hash(row)
            key = (row["session"], row["lap"])
            if key in boundary_keys:
                # Retain only declared service boundaries, independently of the
                # bounded summary/detail caches. Later warmup laps need them.
                boundaries[key] = {
                    k: row[k] for k in ("start_t_s", "end_t_s", "capture_complete")
                }
            row = dict(
                gt7_context.annotate(context["data"], row, lap_lookup=boundaries,
                                     previous_lap=preceding),
                context_revision=context["revision"],
            )
            row = _decorate(row, context["data"], definitions, tracks)
            row.update(_start_wall=raw["start"], _end_wall=raw["end"])
            key = (row["session"], row["lap"])
            summaries[key] = _summary(row)
            while len(summaries) > SUMMARIES_MAX:
                summaries.popitem(last=False)
            size = len(json.dumps(row, allow_nan=False).encode("utf-8"))
            if size <= ENTRY_BYTES_MAX:
                details[key], sizes[key] = row, size
            while len(details) > DETAILS_MAX or sum(sizes.values()) > DETAIL_BYTES_MAX:

                def wanted(k):
                    return any(
                        k[1] == t[1]
                        and (
                            k[0] == t[0]
                            if t[2] is None
                            else abs(details[k]["_start_wall"] - t[2]) <= 0.2
                        )
                        for t in targets
                    )

                old = next((k for k in details if not wanted(k)), next(iter(details)))
                details.pop(old)
                sizes.pop(old)

    recording = gt7_recording.Recording(path)
    for wall, _kind, plain in recording.packets():
        if stopped and stopped():
            raise ValueError("Recovery stopped")
        if limit is not None and recording.pos > limit:
            break
        replay._feed(wall, gt7_telemetry.parse_packet(plain))
        if len(replay.cur) > SAMPLES_MAX:
            del replay.cur[SAMPLES_MAX:]
            replay.tail = None
            if replay.eng._acc is not None:
                replay.eng._acc._reject("Engineer active sample limit")
        drain(wall)
    drain(replay.last or 0, final=True)
    return {
        "laps": list(summaries.values()),
        "details": details,
        "requested": set(targets),
        "context_revision": context["revision"],
        "notes": context["data"].get("notes", []),
        "end_wall": replay.last,
    }


class _SteadyDefinitions:
    """The track-definition store as the live engineer reads it. The live store
    annotates one lap at a time, so without a saved definition the automatic
    provisional thirds were proposed anew from every lap's own trace: each lap got its
    own bounds and fingerprint and no two laps composed a theoretical best (#813). The
    first proposal from a regular complete lap is kept per layout, as the report and
    workspace keep one proposal per recording; a saved definition always wins."""

    _IRREGULAR = {"first", "pit", "warmup", "partial"}

    def __init__(self, store):
        self._store = store
        self._kept = {}
        self._lock = threading.Lock()

    def __getattr__(self, name):
        return getattr(self._store, name)

    def read(self, layout, reverse):
        saved = self._store.read(layout, reverse)
        if saved["definition"] is None:
            with self._lock:
                kept = self._kept.get((layout, reverse))
            if kept is not None:
                return dict(saved, definition=kept)
        return saved

    def keep(self, row, annotated):
        """Keep the provisional definition `annotated` (annotate_index's answer for
        the one lap `row`) when that lap is a regular complete lap."""
        if row.get("lap_role") in self._IRREGULAR or not row.get("trace_complete"):
            return
        for definition in annotated.get("track_definition_snapshots", {}).values():
            if definition.get("default_variant") != "provisional-3" or definition.get("reviewed"):
                continue
            with self._lock:
                self._kept.setdefault((definition["layout_id"], definition["reverse"]), definition)


def _notes(row, context):
    return [
        note
        for note in context.get("notes", [])
        if note["scope"] == "recording"
        or note.get("session") == row.get("recording_session", row["session"])
        and (note["scope"] == "session" or note.get("lap") == row["lap"])
    ]


def _decorate(row, context, definitions, tracks):
    result = dict(row)
    result["notes"] = _notes(row, context)
    if definitions is not None and tracks is not None:
        session = result["session"]
        measured = dict(result, session=result.get("recording_session", session))
        annotated = gt7_track_definitions.annotate_index(
            {"laps": [measured]}, context, definitions, tracks
        )
        if isinstance(definitions, _SteadyDefinitions):
            definitions.keep(measured, annotated)
        result = annotated["laps"][0]
        result["session"] = session
    return result


def _next_check(began, ended):
    """When the file checks run again: slow ones, on a busy disk, make room for the packets."""
    return ended + max(CHECK_S, (ended - began) / CHECK_SHARE)


class AfterLine:
    """Whether GT7's auto drive took the car over right after a line crossing, as it does at the
    finish: the throttle closes under a held pedal. None while undecided, or when the driver was
    not on the throttle at the line, the tank is empty or the packets carry no pedal inputs."""

    def __init__(self):
        self.lap = self.crossed = self.closed = self.autopilot = None
        self.driven = float("-inf")  # when the car's throttle last followed a held pedal

    def feed(self, pkt, wall, in_pit):
        if pkt.lap != self.lap:
            self.crossed = wall if self.lap is not None and wall - self.driven <= LINE_LEAD_S else None
            self.lap, self.closed, self.autopilot = pkt.lap, None, None
        if pkt.throttle_input is None or not pkt.on_track or pkt.paused or pkt.loading or in_pit:
            return
        if pkt.throttle > 0 and pkt.throttle_input >= PEDAL_HELD:
            self.driven = wall
        if self.crossed is None or self.autopilot is not None:
            return
        if pkt.throttle_input < PEDAL_HELD:
            self.closed = None
        elif pkt.throttle == 0:
            if self.closed is None and pkt.fuel_level <= EMPTY_TANK_L:
                self.crossed = None  # out of fuel GT7 drives the car as well
                return
            self.closed = wall if self.closed is None else self.closed
            if self.closed - self.crossed <= AUTOPILOT_ONSET_S and wall - self.closed >= AUTOPILOT_HOLD_S:
                self.autopilot = True
        else:
            self.closed = None
            if wall - self.crossed > AUTOPILOT_ONSET_S:
                self.autopilot = False

    def snapshot(self):
        return {"lap": self.lap, "autopilot": self.autopilot}


class BeforeLine:
    """What the car does while the lap counter reads 0: 'race' when it is held on a grid or
    GT7's auto drive rolls it to the line, 'pit_exit' when it drives off under the pedal as
    practice and qualifying begin, None while undecided."""

    def __init__(self):
        self.lap = self.kind = self.last = None
        self.stood = self.auto = self.pedal = 0.0

    def feed(self, pkt, wall):
        if pkt.lap == 0 and (self.lap != 0 or not pkt.on_track):
            self.kind, self.last, self.stood, self.auto, self.pedal = None, None, 0.0, 0.0, 0.0
        self.lap = pkt.lap
        if pkt.lap != 0 or not pkt.on_track or pkt.paused or pkt.loading:
            self.last = None
            return
        dt = min(1.0, wall - self.last) if self.last is not None else 0.0
        self.last = wall
        if pkt.speed_mps <= 0.5:
            self.stood += dt
            if self.stood >= GRID_STAND_S and self.kind is None:
                self.kind = "race"
            return
        self.stood = 0.0
        if pkt.speed_mps < ROLL_MPS or pkt.throttle_input is None:
            return
        if abs(pkt.throttle - pkt.throttle_input) > PEDAL_GAP:
            self.auto += dt
        else:
            self.auto = 0.0  # in one piece: gear changes add up over a long way to the line
            self.pedal += dt
        if self.auto >= AUTO_ROLL_S:
            self.kind = "race"
        elif self.pedal >= (PEDAL_ROLL_S if self.kind is None else GRID_RUN_S):
            self.kind = "pit_exit"  # also for a car that waited in its pit box like one on a grid

    def snapshot(self):
        return {"kind": self.kind}


class PinError(ValueError):
    """A rejected shared pin; the message is safe to show to an operator."""

    code = "pin_rejected"

    def __init__(self):
        super().__init__("Only a completed eligible lap of the live session can be pinned")


class Store:
    """All expensive work is shared. Readers receive copies of immutable publications."""

    def __init__(
        self,
        enabled,
        tracks=None,
        cars=None,
        runtime_base=None,
        bundled=None,
        clock=time.monotonic,
        queue_max=PACKETS_MAX,
        details_max=DETAILS_MAX,
        summaries_max=SUMMARIES_MAX,
        archive_max=ARCHIVE_BYTES_MAX,
        recording_source=None,
        context_source=None,
        fuel=None,
    ):
        self.generation = uuid.uuid4().hex
        # TelemetryStore.fuel: the shared engine's fuel values the driver radio reads.
        self.fuel = fuel
        self._enabled_source, self._clock = enabled, clock
        self._tracks, self._cars = tracks, cars
        self._pending_data = None
        self._pick, self._picks = None, queue.SimpleQueue()
        self._runtime_base, self._bundled = runtime_base, bundled
        self._definitions = (
            _SteadyDefinitions(gt7_track_definitions.Store(
                runtime_base,
                os.path.join(
                    bundled
                    or os.path.join(os.path.dirname(__file__), "..", "assets", "gt7"),
                    "track-definitions",
                ),
            ))
            if runtime_base
            else None
        )
        self._definition_stamp = ()
        self._definition_files = (None, ())
        self._history_revision = 0
        self._history_hash = None
        self._queue = queue.Queue(maxsize=queue_max)
        self._recovery_queue = queue.Queue(maxsize=16)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._enabled = False
        self._source_replay = dict(active=False, label="", speed=1.0)
        self._epoch, self._sequence, self._revision = 0, 0, 0
        self._dropped, self._seen_drops = 0, 0
        self._details_max, self._summaries_max = details_max, summaries_max
        self._race_clock, self._clock_at = 0.0, None   # seconds the game ran, across sessions
        self._theory = (None, None, None)       # (pool, theoretical best, mini-sector sum)
        self._archive, self._archive_max = {}, archive_max     # lap id -> compressed older detail
        self._details, self._summaries = (
            collections.OrderedDict(),
            collections.OrderedDict(),
        )
        self._sessions = collections.OrderedDict()
        self._identities, self._session_keys = {}, {}
        self._sizes = {}
        self._closed_previous = collections.OrderedDict()
        self._receipt = None
        self._loading_since = None
        self._last_packet = None
        self._values = {}
        self._shifts = self._new_shifts()
        self._after_line = AfterLine()
        self._before_line = BeforeLine()
        self._last_publish = None
        self._behind = None     # the largest backlog in s since it was logged
        self._recording = None
        self._recording_current = recording_source is None
        self._recording_source, self._context_source = recording_source, context_source
        self._bindings = {}
        self._session_offset = 0
        self._recording_started = None
        self._mapping_known = True
        self._context_key = None
        self._recovery, self._tasks = collections.OrderedDict(), {}
        self._recovery_sizes = {}
        self._replays = 0
        self._context_revision = 0
        self._context = {"notes": [], "sessions": {}}
        self._context_error = None
        self._replay = self._new_replay()
        # One shared reference pin per relay, scoped to the live session (under _lock).
        self._pin, self._pin_revision = None, 0
        self._published = self._empty()
        self._refresh_definitions()
        self.refresh_enabled()
        self._worker = threading.Thread(
            target=self._run, name="engineer-live", daemon=True
        )
        self._reader = threading.Thread(
            target=self._recover, name="engineer-recovery", daemon=True
        )
        self._worker.start()
        self._reader.start()

    def _new_shifts(self):
        base = self._runtime_base
        reader = gt7_shifts.Cache(base).read if base else (lambda _car: None)
        return gt7_shifts.LiveObserver(reader)

    def _new_replay(self):
        replay = gt7_laps._Replay()
        replay.eng.track_db = self._tracks
        replay.eng.set_track_pick(self._live_pick())
        return replay

    def _live_pick(self):
        """The event's pick, except while a recording is replayed."""
        return None if self._source_replay["active"] else self._pick

    def _empty(self):
        return {
            "version": 1,
            "generation": self.generation,
            "revision": self._revision,
            "context_revision": self._context_revision,
            "enabled": self._enabled,
            "session_id": None,
            "current": None,
            "instruments": {},
            "pit": None,
            "receipt": None,
            "sessions": [],
            "laps": [],
            "best_s": None,
            "best_id": None,
            "pin": None,  # the shared pin is filled in under _lock by the publishers
            "pin_revision": self._pin_revision,
            "shifts": None,
            "after_line": None,
            "before_line": None,
            "race_clock_s": self._race_clock,
            "theoretical_s": None,
            "theoretical_confirmed": False,
            "theoretical_sectors": None,
            "mini_sector_sum_s": None,
            "history": (
                "recording-backed"
                if self._recording and self._recording_current
                else "mixed"
                if self._bindings
                else "volatile"
            ),
            "warnings": [],
            "replay": dict(self._source_replay),
        }

    def refresh_enabled(self):
        """Worker-only in production; also an explicit synchronization point in tests."""
        try:
            enabled = self._enabled_source() is True
        except (OSError, ValueError, TypeError):
            enabled = False
        if enabled != self._enabled:
            self._enabled = enabled
            self._reset_generation()

    def _reset_generation(self, new_source=False):
        if new_source:
            self.generation = uuid.uuid4().hex
            self._recording = None
            self._recording_started = None
            self._recording_current = self._recording_source is None and not self._source_replay["active"]
        self._epoch += 1
        self._replay = self._new_replay()
        self._identities.clear()
        self._session_keys.clear()
        self._summaries.clear()
        self._details.clear()
        self._archive.clear()
        self._sessions.clear()
        self._sizes.clear()
        self._closed_previous.clear()
        self._bindings.clear()
        self._session_offset = 0
        self._mapping_known = self._recording is None
        self._context_key = None
        self._context = {"notes": [], "sessions": {}}
        self._context_revision = 0
        self._receipt = None
        self._loading_since = None
        self._last_packet = None
        self._values = {}
        self._shifts = self._new_shifts()
        self._after_line = AfterLine()
        self._before_line = BeforeLine()
        self._revision += 1
        with self._lock:
            if self._pin is not None:  # a new generation never inherits the pin
                self._pin, self._pin_revision = None, self._pin_revision + 1
            self._published = self._empty()
            self._detail_publication = {}

    def reload_data(self, cars, tracks):
        """Called from the GT7 data watcher; the worker swaps the tables between packets."""
        self._pending_data = (cars, tracks)

    def reference_outline(self, track_id):
        """The downloaded racing line of a layout as [{d, x, z}], or None. It draws the
        map before a lap of that layout has completed."""
        tracks = self._tracks
        try:
            return tracks.reference_trace(track_id) if tracks is not None else None
        except (AttributeError, ValueError):
            return None

    def set_track_pick(self, info):
        """The event's picked layout, or None; the worker applies it between packets."""
        self._picks.put(info)

    def _apply_data(self):
        pending, self._pending_data = self._pending_data, None
        if pending is not None:
            self._cars, self._tracks = pending
            self._replay.eng.track_db = self._tracks
        changed = False
        while True:
            try:
                self._pick = self._picks.get_nowait()
            except queue.Empty:
                break
            changed = True
        if changed:
            self._replay.eng.set_track_pick(self._live_pick())

    def reset(self, metadata, timeout=5):
        """Bound admission and acknowledgement; expired commands cannot publish later."""
        if self._stop.is_set():
            raise ValueError("Analysis worker is stopped")
        done, cancelled, failures = threading.Event(), threading.Event(), []
        end = time.monotonic() + timeout
        try:
            self._queue.put(("reset", dict(metadata), done, cancelled, failures), timeout=timeout)
        except queue.Full as exc:
            raise ValueError("Analysis reset queue is full") from exc
        if not done.wait(max(0, end - time.monotonic())):
            cancelled.set()
            raise ValueError("Analysis reset timed out")
        if failures:
            raise ValueError("Analysis reset failed")

    def put(self, pkt, wall_ts):
        """UDP path: no disk access, parsing, replay or blocking queue insertion."""
        if not self._enabled or self._stop.is_set() or not math.isfinite(wall_ts):
            return False
        self._last_packet = (wall_ts, self._clock())
        try:
            self._queue.put_nowait((self._epoch, pkt, wall_ts, self._last_packet[1]))
            return True
        except queue.Full:
            self._dropped += 1
            return False

    def _run(self):
        due = time.monotonic() + CHECK_S
        while not self._stop.is_set():
            began = time.monotonic()
            if began >= due:
                self._apply_data()
                self.refresh_enabled()
                self._sync_recording()
                self._refresh_definitions()
                self._read_context()
                due = _next_check(began, time.monotonic())
            try:
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                if not self._source_replay["active"] and self._receipt and self._replay.laps:
                    wall = self._receipt[1] + max(0.0, self._clock() - self._receipt[0])
                    if self._finish(wall):
                        self._publish()
                continue
            try:
                if item[0] == "reset":
                    try:
                        if not item[3].is_set():
                            self._source_replay = item[1]
                            self._reset_generation(new_source=True)
                    except (ValueError, TypeError, OSError, OverflowError):
                        item[4].append(True)
                        raise
                    finally:
                        item[2].set()
                elif item[0] == self._epoch and self._enabled:
                    self._consume(item)
            except (ValueError, TypeError, OSError, OverflowError):
                self._context_error = "Live preparation unavailable for this input"
            finally:
                self._queue.task_done()

    def _log_backlog(self, behind):
        if self._behind is None and behind >= BEHIND_S:
            self._behind = behind
            LOG.warning("live analysis is %.0f s behind the game: radio calls come late", behind)
        elif self._behind is not None:
            self._behind = max(self._behind, behind)
            if behind <= CAUGHT_UP_S:
                LOG.info("live analysis caught up, it was up to %.0f s behind", self._behind)
                self._behind = None

    def _consume(self, item):
        _epoch, pkt, wall, mono = item
        self._log_backlog(self._clock() - mono)
        replay = self._replay
        if (
            replay.first is None
            and self._recording
            and self._recording_started is not None
        ):
            self._mapping_known = abs(wall - self._recording_started) <= 0.2
            self._session_offset = 0
        replay._feed(wall, pkt)
        if self._clock_at is not None and not pkt.paused and not self._clock_at[1]:
            self._race_clock += max(0.0, wall - self._clock_at[0])
        self._clock_at = (wall, pkt.paused)
        if not pkt.loading:
            self._loading_since = None
        elif self._loading_since is None:
            self._loading_since = wall
        flash = (
            pkt.loading
            and wall - self._loading_since < LOADING_MIN_S
            and self._receipt is not None
            and self._receipt[2] == "live"
        )
        self._receipt = (
            mono,
            wall,
            "live"
            if flash
            else "loading"
            if pkt.loading
            else "paused"
            if pkt.paused
            else "menu"
            if not pkt.on_track
            else "live",
        )
        self._values = instruments(pkt)
        self._shifts.feed(pkt, wall, session=replay.eng.session)
        self._after_line.feed(pkt, wall, replay.eng._pits.visiting)
        self._before_line.feed(pkt, wall)
        if self._dropped != self._seen_drops:
            if replay.eng._acc is not None:
                replay.eng._acc._reject("Engineer preparation queue overflow")
            self._seen_drops = self._dropped
        if len(replay.cur) > SAMPLES_MAX:
            del replay.cur[SAMPLES_MAX:]
            replay.tail = None
            if replay.eng._acc is not None:
                replay.eng._acc._reject("Engineer active sample limit")
        finished = self._finish(wall)
        if finished or self._last_publish is None or mono - self._last_publish >= 0.5:
            self._publish()
            self._last_publish = mono

    def _finish(self, wall):
        replay = self._replay
        finished = False
        while replay.laps:
            lap = replay.laps[0]
            if (
                lap.get("gt7_time_s") is None
                and replay.times.waiting(lap, wall)
            ):
                if len(replay.laps) <= PENDING_MAX:
                    break
                replay.times._waiting = [
                    p for p in replay.times._waiting if p[0] is not lap
                ]
            samples = replay.lap_samples.pop(0)
            tyres = replay.lap_tyres.pop(0)
            replay.laps.pop(0)
            replay.times._waiting = [
                p for p in replay.times._waiting if p[0] is not lap
            ]
            found = gt7_recording.session_tracks(
                [lap], self._tracks,
                pick=self._live_pick()["id"] if self._live_pick() else None,
            ).get(
                lap["session"]
            )
            row = gt7_laps._indexed_lap(
                self.generation,
                lap,
                samples,
                tyres,
                replay.first,
                self._tracks,
                self._cars,
                found,
                after_service=self._closed_previous.get(lap["session"], (None, False))[
                    1
                ],
            )
            self._closed_previous[lap["session"]] = (lap["lap"], gt7_laps._serves_next(lap))
            while len(self._closed_previous) > SESSIONS_MAX:
                self._closed_previous.popitem(last=False)
            if row["gt7_time_s"] is None:
                row.update(time_s=None, pace_eligible=False, time_valid=False)
            row.update(
                state="confirmed" if row["gt7_time_s"] is not None else "unconfirmed"
            )
            row = self._identify(row, lap)
            if not self._mapping_known and self._recording and row["capture_complete"]:
                path, source = self._recording
                if not os.path.isfile(path) and path.endswith(".part"):
                    path = path[:-5]
                self.recording_detail(
                    source, path, row["recording_session"], row["lap"], identity=row
                )
            self._retain(row)
            finished = True
        return finished

    def _identify(self, row, raw):
        engine_session = raw["session"]
        key = (self._epoch, engine_session, row["car_id"])
        track = row.get("track_id")
        # The engine alone starts a session: a lap recognised as another layout stays in its race.
        sid = self._session_keys.get(key)
        if sid is None:
            self._sequence += 1
            sid = f"{self.generation}:s{self._sequence}"
            self._session_keys[key] = sid
            self._sessions[sid] = {
                "id": sid,
                "car_id": row["car_id"],
                "car": row.get("car"),
                "track_id": track,
                "track": row.get("track", ""),
                "laps": 0,
            }
            self._trim_sessions()
        elif track:
            self._sessions[sid] = dict(
                self._sessions[sid], track_id=track, track=row.get("track", "")
            )
        self._sessions[sid]["car"] = row.get("car")
        lap_key = (self._epoch, engine_session, raw["lap"], raw["start"])
        lid = self._identities.get(lap_key)
        if lid is None:
            self._sequence += 1
            lid = f"{self.generation}:l{self._sequence}"
            self._identities[lap_key] = lid
        return dict(
            row,
            id=lid,
            session_id=sid,
            version=1,
            context_revision=self._context_revision,
            recording_session=engine_session - self._session_offset,
            _start_wall=raw["start"],
            _end_wall=raw["end"],
            _context_source=self._recording[1] if self._recording else "prepared",
        )

    def _annotate(self, row):
        measured = dict(row, session=row.get("recording_session", row["session"]))
        lookup = {
            (r.get("recording_session", r["session"]), r["lap"]): r
            for r in self._summaries.values()
            if r.get("_context_source") == row.get("_context_source")
        }
        lookup[(measured["session"], measured["lap"])] = measured
        data = self._context if self._mapping_known or self._recording is None else {}
        preceding = max(
            (n for s, n in lookup if s == measured["session"] and n < measured["lap"]),
            default=None,
        )
        result = dict(
            gt7_context.annotate(
                data, measured, lap_lookup=lookup, previous_lap=preceding
            ),
            session=row["session"],
            context_revision=self._context_revision if data is self._context else None,
        )
        if data is not self._context:
            result["context_warnings"].append("Recording session mapping unavailable")
        return _decorate(result, data, self._definitions, self._tracks)

    def _retain(self, row):
        row["measurement_hash"] = _measurement_hash(row)
        row = self._annotate(row)
        lid, sid = row["id"], row["session_id"]
        if (
            self._recording
            and self._recording_current
            and self._recording_started is not None
            and row["start_t_s"] + self._replay.first >= self._recording_started
        ):
            self._bindings[lid] = self._recording
        size = len(json.dumps(row, allow_nan=False).encode("utf-8"))
        self._summaries[lid] = dict(
            _summary(row),
            detail_state="ready" if size <= ENTRY_BYTES_MAX else "unavailable",
        )
        if size <= ENTRY_BYTES_MAX:
            self._details[lid], self._sizes[lid] = row, size
        self._sessions[sid] = dict(
            self._sessions[sid], laps=self._sessions[sid]["laps"] + 1
        )
        while len(self._summaries) > self._summaries_max:
            self._drop_summary(next(iter(self._summaries)))
        self._trim_details(sid)

    def _trim_details(self, sid):
        for lid, row in list(self._details.items()):
            size = len(json.dumps(row, allow_nan=False).encode("utf-8"))
            if size > ENTRY_BYTES_MAX:
                self._details.pop(lid)
                self._sizes.pop(lid, None)
                self._summaries[lid] = dict(
                    self._summaries[lid], detail_state="unavailable"
                )
            else:
                self._sizes[lid] = size
        # Never evict the pinned lap or the best lap. best_id is the previous publication's:
        # a lap retained just now is the newest and so the last candidate anyway. The
        # protected set is re-read per eviction, so a pin set meanwhile is honoured. With
        # details_max=1 the only candidate can be the newest lap, whose detail then goes.
        while (
            len(self._details) > self._details_max
            or sum(self._sizes.values()) > DETAIL_BYTES_MAX
        ):
            with self._lock:
                protected = {self._published.get("best_id")}
                if self._pin is not None:
                    protected.add(self._pin["lap_id"])
            candidates = [n for n in self._details if n not in protected]
            if not candidates:
                break  # only the pinned and best laps remain over the limit
            old = next(
                (n for n in candidates if self._details[n]["session_id"] != sid),
                candidates[0],
            )
            row = self._details.pop(old)
            self._sizes.pop(old, None)
            if old in self._summaries and not self._keep(old, row):
                self._summaries[old] = dict(
                    self._summaries[old], detail_state="evicted"
                )

    def _keep(self, lid, row):
        """Move a detail out of the working set into the compressed archive, while there is room."""
        packed = zlib.compress(json.dumps(row, allow_nan=False).encode("utf-8"))
        if len(packed) + sum(map(len, self._archive.values())) > self._archive_max:
            return False
        self._archive[lid] = packed
        return True

    def _drop_summary(self, lid):
        self._summaries.pop(lid, None)
        self._archive.pop(lid, None)
        self._details.pop(lid, None)
        self._sizes.pop(lid, None)
        self._bindings.pop(lid, None)
        self._identities = {k: v for k, v in self._identities.items() if v != lid}

    def _trim_sessions(self):
        while len(self._sessions) > SESSIONS_MAX:
            expired, _ = self._sessions.popitem(last=False)
            for old in [
                n for n, r in self._summaries.items() if r["session_id"] == expired
            ]:
                self._drop_summary(old)
            self._session_keys = {
                k: v for k, v in self._session_keys.items() if v != expired
            }

    def _open_session(self):
        """The running session while its new lap has no sample yet, as when a pit stop
        crosses the line: GT7 then sends `loading` with the lap step. None before the first lap."""
        running = self._replay.eng.session
        return next(
            (r["session_id"] for r in reversed(self._summaries.values()) if r["session"] == running
             and (self._epoch, running, r["car_id"]) in self._session_keys),
            None,
        )

    def _publish(self):
        replay = self._replay
        raw = replay.eng.open_lap_record()
        current = None
        if raw is not None and (replay.cur or replay.tail):
            raw["service_events"] = list(replay.cur_events)
            samples = replay.cur if replay.tail is None else replay.cur + [replay.tail]
            current = gt7_laps._indexed_lap(
                self.generation,
                raw,
                samples,
                replay.tyre,
                replay.first,
                self._tracks,
                self._cars,
                replay.eng.track,
                open_lap=True,
                after_service=self._closed_previous.get(raw["session"], (None, False))[
                    1
                ],
            )
            current.update(
                state="provisional",
                elapsed_s=raw["elapsed"],
                observed_from_line=replay.eng._acc.started_at_boundary,
                lap_role="pit"
                if raw["pit"]
                else "regular"
                if replay.eng._acc.started_at_boundary
                else "partial",
                reason="Current lap is provisional",
                reasons=list(raw["reasons"][:-1]),
            )
            current = self._annotate(self._identify(current, raw))
            current["provisional_comparison_eligible"] = bool(
                current["observed_from_line"]
                and raw["data_quality"] == "ok"
                and current["analysis_role"] not in ("pit", "partial", "warmup")
                and "Mixed fuel strategy within lap" not in current["context_warnings"]
                and "Service time outside recorded lap"
                not in current["context_warnings"]
            )
            current["pace_eligible"] = False
            current["comparison_eligible"] = False
        self._revision += 1
        doc = self._empty()
        sid = current["session_id"] if current else self._open_session()
        eligible = [
            r
            for r in self._summaries.values()
            if r["session_id"] == sid
            and r.get("comparison_eligible")
            and r["state"] == "confirmed"
            and gt7_context.compatible(current or {}, r)
        ]
        best = min(eligible, key=lambda r: r["time_s"], default=None)
        laps = list(self._summaries.values())
        digest = hashlib.sha256(
            json.dumps([list(self._sessions.values()), laps], sort_keys=True, allow_nan=False).encode()
        ).hexdigest()
        pool = (digest, [r["id"] for r in eligible])
        if pool != self._theory[0]:     # published twice a second, changed once a lap
            self._theory = (pool, theoretical(eligible), mini_sector_sum(eligible))
        theory = self._theory[1]
        doc.update(
            revision=self._revision,
            current=current,
            session_id=sid,
            instruments=self._values,
            pit=replay.eng.pit_state(),
            receipt=self._receipt,
            sessions=list(self._sessions.values()),
            laps=laps,
            best_s=best["time_s"] if best else None,
            best_id=best["id"] if best else None,
            shifts=self._shifts.snapshot(),
            after_line=self._after_line.snapshot(),
            before_line=self._before_line.snapshot(),
            theoretical_s=theory["time_s"] if theory else None,
            theoretical_confirmed=bool(theory and theory["confirmed"]),
            theoretical_sectors=theory["sectors"] if theory else None,
            mini_sector_sum_s=self._theory[2],
            warnings=[self._context_error] if self._context_error else [],
        )
        if digest != self._history_hash:
            self._history_revision += 1
            self._history_hash = digest
        doc["history_revision"] = self._history_revision
        with self._lock:
            if self._pin is not None and current and self._pin["session_id"] != sid:
                self._pin, self._pin_revision = None, self._pin_revision + 1
            doc.update(
                pin=dict(self._pin) if self._pin else None,
                pin_revision=self._pin_revision,
            )
            self._published = doc
            self._detail_publication = dict(self._details)

    def set_pin(self, lap_id, by):
        """Pin a completed eligible lap of the live session for every desk; last write wins."""
        with self._lock:
            doc = self._published
            sid = doc["session_id"]
            row = next((r for r in doc["laps"] if r["id"] == lap_id), None)
            if (
                sid is None
                or row is None
                or row["session_id"] != sid
                or row.get("state") != "confirmed"
                or not row.get("comparison_eligible")
            ):
                raise PinError()
            self._pin = {
                "lap_id": row["id"],
                "session_id": sid,
                "lap": row["lap"],
                "time_s": row["time_s"],
                "by": by,
            }
            self._pin_revision += 1
            self._published = dict(
                doc, pin=dict(self._pin), pin_revision=self._pin_revision
            )
            return dict(self._pin)

    def clear_pin(self):
        """Remove the shared pin; every clear is a new pin revision."""
        with self._lock:
            self._pin, self._pin_revision = None, self._pin_revision + 1
            self._published = dict(
                self._published, pin=None, pin_revision=self._pin_revision
            )

    def snapshot(self, compact=False, shared=False):
        """*shared* skips the copy, whose cost grows with the running lap: the caller must not
        change what it gets."""
        with self._lock:
            doc = self._published
        if compact:
            doc = {k: v for k, v in doc.items() if k not in ("laps", "sessions")}
            if doc["current"]:
                doc = dict(doc, current=_summary(doc["current"]))
        result = dict(doc) if shared else copy.deepcopy(doc)
        receipt = doc["receipt"]
        packet = self._last_packet
        packet_age = max(0.0, self._clock() - packet[1]) if packet else None
        if receipt is None:
            result["receipt"] = {
                "age_s": None,
                "received_at": None,
                "state": "preparing" if packet else "waiting",
            }
        else:
            mono, wall, state = receipt
            age = max(0.0, self._clock() - mono)
            result["receipt"] = {
                "age_s": round(age, 3),
                "received_at": wall,
                "state": (
                    "stale"
                    if packet_age is None or packet_age >= STALE_S
                    else "delayed"
                    if age >= STALE_S
                    else state
                ),
            }
        result["receipt"].update(
            packet_age_s=round(packet_age, 3) if packet_age is not None else None,
            packet_received_at=packet[0] if packet else None,
        )
        if not compact:
            result["dash"] = {"fuel": self.fuel() if self.fuel is not None else None}
        recognisable = getattr(self._tracks, "recognisable", None)
        result["track_recognition"] = bool(recognisable()) if recognisable else False
        return result

    def history(self, since=None):
        with self._lock:
            doc = self._published
        revision = doc.get("history_revision", self._history_revision)
        result = dict(
            version=1,
            generation=self.generation,
            revision=revision,
            changed=since != revision,
        )
        if result["changed"]:
            result.update(
                laps=copy.deepcopy(doc["laps"]), sessions=copy.deepcopy(doc["sessions"])
            )
        return result

    def instruments_now(self):
        """The newest packet's instruments, ahead of the next publication."""
        return dict(self._values)

    def laps_begun_before(self, wall):
        """{lap id: session id} of the laps begun before `wall`, the running one included;
        every lap when `wall` is no time."""
        with self._lock:
            doc = self._published
        rows = doc["laps"] + ([doc["current"]] if doc["current"] else [])
        known = isinstance(wall, (int, float)) and not isinstance(wall, bool)

        def began(row):
            if row.get("_start_wall") is not None:
                return row["_start_wall"]
            return doc["receipt"][1] - row["elapsed_s"] if doc["receipt"] and row.get("elapsed_s") is not None else 0
        return {r["id"]: r["session_id"] for r in rows if not known or began(r) < wall}

    def kept_detail(self, lid, shared=False):
        """A lap with its trace while it is in memory, else None; never reads a recording.
        *shared* as in snapshot()."""
        taken = dict if shared else copy.deepcopy
        with self._lock:
            doc = self._published
            details = getattr(self, "_detail_publication", {})
        if doc["current"] and doc["current"]["id"] == lid:
            return taken(doc["current"])
        if lid in details:
            return taken(details[lid])
        packed = self._archive.get(lid)
        brief = next((r for r in doc["laps"] if r["id"] == lid), None)
        if packed is None or brief is None:
            return None
        # The summary carries what the race settings said since the lap was packed.
        row = dict(json.loads(zlib.decompress(packed)), **copy.deepcopy(brief))
        row["notes"] = _notes(row, self._context if self._mapping_known or self._recording is None else {})
        return row

    def detail(self, lid, shared=False):
        row = self.kept_detail(lid, shared)
        if row is not None:
            return {"state": "ready", "lap": row}
        with self._lock:
            doc = self._published
        brief = next((r for r in doc["laps"] if r["id"] == lid), None)
        if brief is None:
            return {"state": "unavailable", "lap": None}
        binding = self._bindings.get(lid)
        if binding is None:
            return {"state": brief["detail_state"], "lap": None}
        path, source = binding
        if not os.path.isfile(path) and path.endswith(".part"):
            path = path[:-5]
        return self.recording_detail(
            source, path, brief["recording_session"], brief["lap"], identity=brief
        )

    def bind_recording(self, path):
        """Local producer association, never a Console path selector."""
        source = gt7_context.source_identity(path)
        if (
            self._recording is None
            or self._recording_started is None
            or self._recording[1] != source
        ):
            self._session_offset = self._replay.eng.session - 1
            packet = next(gt7_recording.Recording(path).packets(), None)
            self._recording_started = packet[0] if packet else None
            self._mapping_known = (
                self._replay.first is None
                or self._recording_started is not None
                and self._recording_started >= self._replay.first
            )
            self._context_key = None
        self._recording = (os.path.realpath(path), source)
        if self._recording_started is not None and self._replay.first is not None:
            for lid, row in self._summaries.items():
                if row["start_t_s"] + self._replay.first >= self._recording_started:
                    self._bindings.setdefault(lid, self._recording)

    def _sync_recording(self):
        if self._source_replay["active"] or self._recording_source is None:
            return
        try:
            path = self._recording_source()
            self._recording_current = bool(path)
            if path:
                source = gt7_context.source_identity(path)
                if (
                    self._recording is None
                    or self._recording_started is None
                    or self._recording != (os.path.realpath(path), source)
                ):
                    self.bind_recording(path)
        except (OSError, ValueError, gt7_recording.RecordingError):
            pass  # The recorder may not have flushed its new header yet; try next tick.

    def _refresh_definitions(self):
        if not self._definitions or not self._tracks:
            return
        layouts = self._tracks.layouts() if hasattr(self._tracks, "layouts") else []
        key = tuple((row["id"], row["reverse"]) for row in layouts[:4096])
        if self._definition_files[0] != key:
            own = [self._definitions.path(*layout) for layout in key]
            self._definition_files = (key, [
                (filename, os.path.split(os.path.normcase(filename)))
                for path in own
                for filename in (path, os.path.join(self._definitions.bundled, os.path.basename(path)))
            ])
        # Almost no layout has a file. One stat per layout gives the interpreter lock away each
        # time, and beside busy threads that held up the packets this thread has to process.
        present, stamps = {}, []
        for filename, (folder, name) in self._definition_files[1]:
            if folder not in present:
                try:
                    present[folder] = {os.path.normcase(n) for n in os.listdir(folder)}
                except OSError:
                    present[folder] = ()
            row = (filename, None, None, None, None, None)
            if name in present[folder]:
                try:
                    stat = os.stat(filename)
                    row = (
                        filename,
                        stat.st_dev,
                        stat.st_ino,
                        stat.st_size,
                        stat.st_mtime_ns,
                        stat.st_ctime_ns,
                    )
                except OSError:
                    pass  # removed since the listing
            stamps.append(row)
        self._definition_stamp = tuple(stamps)

    def _record_stamp(self, source, path):
        stamp = _record_stamp(source, path)
        return stamp[:6] + (stamp[6] + (self._definition_stamp,),)

    def recording_detail(self, source, path, session, lap, identity=None):
        """Caller must authorize source on every read, including pending/cached reads."""
        try:
            if gt7_context.source_identity(path) != source:
                return {"state": "unavailable", "lap": None}
            stamp = self._record_stamp(source, path)
        except (OSError, ValueError, gt7_recording.RecordingError):
            return {"state": "unavailable", "lap": None}
        start = identity.get("_start_wall") if identity else None
        target = (session, lap, start)
        with self._lock:
            cached = self._cached_recording(stamp, path)
            if cached is not None:
                row = (
                    next(
                        (
                            r
                            for r in cached["details"].values()
                            if r["lap"] == lap and abs(r["_start_wall"] - start) <= 0.2
                        ),
                        None,
                    )
                    if start is not None
                    else cached["details"].get((session, lap))
                )
                if row is None and target in cached["requested"]:
                    if not (identity and path.endswith(".part")):
                        return {"state": "unavailable", "lap": None}
                    if (
                        cached["end_wall"] is not None
                        and identity.get("_end_wall") is not None
                        and cached["end_wall"]
                        > identity["_end_wall"] + gt7_recording.GT7_TIME_WINDOW_S + 2
                    ):
                        return {"state": "unavailable", "lap": None}
                    if stamp[4] == cached["prefix_size"]:
                        return {"state": "pending", "lap": None}
                if row is not None:
                    if identity and identity.get("measurement_hash") != row.get(
                        "measurement_hash"
                    ):
                        incomplete = (
                            row.get("gt7_time_s") is None
                            and cached["end_wall"] is not None
                            and cached["end_wall"]
                            <= row["_end_wall"] + gt7_recording.GT7_TIME_WINDOW_S + 2
                        )
                        if not (path.endswith(".part") and incomplete):
                            return {"state": "unavailable", "lap": None}
                        if stamp[4] == cached["prefix_size"]:
                            return {"state": "pending", "lap": None}
                        row = None
                if row is not None:
                    row = copy.deepcopy(row)
                    if identity is not None:
                        row.update({
                            k: identity[k]
                            for k in (
                                "id",
                                "session_id",
                                "version",
                                "state",
                                "recording_session",
                                "session",
                            )
                        })
                        row["rec"] = self.generation
                    return {
                        "state": "ready",
                        "lap": row,
                        "context_revision": cached["context_revision"],
                    }
            running = next(
                (
                    key
                    for key in self._tasks
                    if path.endswith(".part")
                    and key[:4] == stamp[:4]
                    and key[6] == stamp[6]
                ),
                stamp,
            )
            if running != stamp:
                if len(self._tasks[running]) < DETAILS_MAX:
                    self._tasks[running].add(target)
                    return {"state": "pending", "lap": None}
                return {"state": "unavailable", "lap": None}
            if stamp not in self._tasks:
                try:
                    self._recovery_queue.put_nowait((stamp, path))
                    self._tasks[stamp] = {target}
                except queue.Full:
                    return {"state": "unavailable", "lap": None}
            elif len(self._tasks[stamp]) < DETAILS_MAX:
                self._tasks[stamp].add(target)
            else:
                return {"state": "unavailable", "lap": None}
        return {"state": "pending", "lap": None}

    def _cached_recording(self, stamp, path):
        """Under _lock. Closed files use exact signatures; active files keep frozen prefixes."""
        if not path.endswith(".part"):
            return self._recovery.get(stamp)
        for key, cached in reversed(list(self._recovery.items())):
            if key[:4] != stamp[:4] or key[6] != stamp[6]:
                continue
            if (
                stamp[4] < cached["checked_size"]
                or stamp[4] == cached["checked_size"]
                and stamp[5] != cached["checked_mtime"]
            ):
                self._recovery.pop(key)
                self._recovery_sizes.pop(key, None)
                continue
            cached["checked_size"], cached["checked_mtime"] = stamp[4], stamp[5]
            return cached
        return None

    def recording_snapshot(self, source, path):
        """Bounded summaries, prepared once per current source/context signature."""
        try:
            if gt7_context.source_identity(path) != source:
                return {"state": "unavailable", "laps": []}
            stamp = self._record_stamp(source, path)
        except (OSError, ValueError, gt7_recording.RecordingError):
            return {"state": "unavailable", "laps": []}
        with self._lock:
            cached = self._cached_recording(stamp, path)
        if cached is None:
            status = self.recording_detail(source, path, 0, 0)
            return {"state": status["state"], "laps": []}
        return {
            "state": "ready",
            "laps": copy.deepcopy(cached["laps"]),
            "notes": copy.deepcopy(cached["notes"]),
            "context_revision": cached["context_revision"],
        }

    def _recover(self):
        while not self._stop.is_set():
            try:
                stamp, path = self._recovery_queue.get(timeout=0.1)
            except queue.Empty:
                continue
            try:
                self._replays += 1
                with self._lock:
                    targets = set(self._tasks[stamp])
                digest = _prefix_digest(path, stamp[4], self._stop.is_set)
                idx = _bounded_recording(
                    path,
                    stamp[0],
                    self._tracks,
                    self._cars,
                    targets,
                    limit=stamp[4],
                    stopped=self._stop.is_set,
                    definitions=self._definitions,
                )
                size = (
                    sum(
                        len(json.dumps(v).encode("utf-8"))
                        for v in idx["details"].values()
                    )
                    + len(json.dumps(idx["laps"]).encode("utf-8"))
                    + len(json.dumps(idx["notes"]).encode("utf-8"))
                )
                now = self._record_stamp(stamp[0], path)
                unchanged = now == stamp
                appended = (
                    path.endswith(".part")
                    and now[:4] == stamp[:4]
                    and now[6] == stamp[6]
                    and now[4] >= stamp[4]
                    and _prefix_digest(path, stamp[4], self._stop.is_set) == digest
                )
                idx.update(
                    prefix_size=stamp[4],
                    prefix_digest=digest,
                    checked_size=now[4],
                    checked_mtime=now[5],
                )
                if (
                    gt7_context.source_identity(path) == stamp[0]
                    and (unchanged or appended)
                    and size <= DETAIL_BYTES_MAX
                ):
                    with self._lock:
                        self._recovery[stamp] = idx
                        self._recovery_sizes[stamp] = size
                        while (
                            len(self._recovery) > RECOVERY_MAX
                            or sum(self._recovery_sizes.values()) > DETAIL_BYTES_MAX
                        ):
                            old, _ = self._recovery.popitem(last=False)
                            self._recovery_sizes.pop(old, None)
            except (OSError, ValueError, TypeError, gt7_recording.RecordingError):
                pass  # Missing/invalid local sources remain pending or unavailable to readers.
            finally:
                with self._lock:
                    self._tasks.pop(stamp, None)
                self._recovery_queue.task_done()

    def _read_context(self):
        if self._source_replay["active"]:
            return
        if self._recording is None and self._context_source is None:
            return
        try:
            path = self._recording[0] if self._recording else None
            if path and not os.path.isfile(path) and path.endswith(".part"):
                path = path[:-5]
            doc = (
                gt7_context.Store.for_recording(path).read()
                if path
                else self._context_source()
            )
            expected = self._recording[1] if self._recording else "prepared"
            if doc["source_id"] != expected:
                raise ValueError("Context source identity changed")
            if not self._mapping_known:
                with self._lock:
                    recovered = [
                        cache
                        for stamp, cache in self._recovery.items()
                        if stamp[0] == expected
                    ]
                for current in reversed(list(self._summaries.values())):
                    match = next(
                        (
                            row
                            for cache in recovered
                            for row in cache["details"].values()
                            if row["lap"] == current["lap"]
                            and abs(row["_start_wall"] - current["_start_wall"]) <= 0.2
                        ),
                        None,
                    )
                    if match is not None:
                        self._session_offset = current["session"] - match["session"]
                        self._mapping_known = True
                        self._context_key = None
                        self._details = collections.OrderedDict(
                            (
                                lid,
                                dict(
                                    row,
                                    recording_session=row["session"]
                                    - self._session_offset,
                                )
                                if row.get("_context_source") == expected
                                else row,
                            )
                            for lid, row in self._details.items()
                        )
                        self._summaries = collections.OrderedDict(
                            (
                                lid,
                                dict(
                                    row,
                                    recording_session=row["session"]
                                    - self._session_offset,
                                )
                                if row.get("_context_source") == expected
                                else row,
                            )
                            for lid, row in self._summaries.items()
                        )
                        break
            key = (doc["source_id"], doc["revision"], self._definition_stamp)
            self._context_error = None
            if key != self._context_key:
                self._context_key = key
                self._context, self._context_revision = doc["data"], doc["revision"]
                self._details = collections.OrderedDict(
                    (
                        lid,
                        self._annotate(row)
                        if row.get("_context_source") == key[0]
                        else row,
                    )
                    for lid, row in self._details.items()
                )
                self._summaries = collections.OrderedDict(
                    (
                        lid,
                        _summary(_carry_larger_sectors(self._annotate(row), row))
                        if row.get("_context_source") == key[0]
                        else row,
                    )
                    for lid, row in self._summaries.items()
                )
                self._trim_details(self._published["session_id"])
                self._publish()
        except (OSError, ValueError, TypeError, gt7_recording.RecordingError):
            error = "Context unavailable; comparison conditions unconfirmed"
            if self._context_error != error:
                self._context, self._context_revision = (
                    {"notes": [], "sessions": {}},
                    None,
                )
                self._context_key = None
                self._context_error = error
                self._details = collections.OrderedDict(
                    (lid, self._annotate(row)) for lid, row in self._details.items()
                )
                self._summaries = collections.OrderedDict(
                    (lid, _summary(_carry_larger_sectors(self._annotate(row), row)))
                    for lid, row in self._summaries.items()
                )
                self._trim_details(self._published["session_id"])
                self._publish()

    def flush(self, timeout=5):
        end = time.monotonic() + timeout
        while self._queue.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.005)
        if self._queue.unfinished_tasks:
            return False
        self._publish()
        return True

    def wait_recovery(self, timeout=5):
        end = time.monotonic() + timeout
        while self._recovery_queue.unfinished_tasks and time.monotonic() < end:
            time.sleep(0.005)
        return not self._recovery_queue.unfinished_tasks

    def stats(self):
        return {
            "details": len(self._details),
            "summaries": len(self._summaries),
            "sessions": len(self._sessions),
            "samples": len(self._replay.cur),
            "dropped": self._dropped,
            "replays": self._replays,
            "detail_bytes": sum(self._sizes.values()),
            "recovery_bytes": sum(self._recovery_sizes.values()),
        }

    def close(self):
        if getattr(self, "api", None) is not None:
            self.api.close()
        self._stop.set()
        self._worker.join(timeout=5)
        self._reader.join(timeout=5)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()
