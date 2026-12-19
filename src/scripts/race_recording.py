"""Per-event race recording: one SQLite file per event plus a bounded writer thread.

Stdlib only. A pointer file names the current recording; `rotate` clears it so the
next `open_current` starts a fresh file. Samples are one JSON document per second.
The meta key `results` holds each finished race's league result (#1254), so a result
can be sent again from the file after the event. The `laps` table holds each lap the
relay timed (#1440); a recording made before it has no such table."""
import datetime
import json
import logging
import os
import pathlib
import queue
import sqlite3
import threading

import atomic_replace
from race_distance import NO_DATA_S

POINTER = "race-recording.json"
_SAMPLE_COLUMNS = ["state", "red_flag", "safety_car"]
_ROW_COLUMNS = ["pos", "entry", "driver", "laps", "gap_time_s", "interval_time_s", "lapped",
                "status", "finished", "compound", "pit_stops", "correction_m", "rejoin",
                "gt7_position", "position_mismatch"]
_CLASS_COLUMNS = ["class", "class_pos"]
CSV_HEADER = ["time_utc"] + _SAMPLE_COLUMNS + _ROW_COLUMNS
SAMPLE_EVERY_S = 1.0
COUNTING_STATES = ("racing", "final_lap", "finishing")
SAMPLE_FIELDS = ("entry", "driver", "laps", "gap_time_s", "interval_time_s", "lapped",
                 "status", "finished", "pit_stops", "correction_m", "rejoin",
                 "gt7_position", "position_mismatch", "distance_m")
DECISIONS = {"confirm": "confirmed", "dismiss": "dismissed"}
_FORMULA_LEAD = ("=", "+", "-", "@", "\t", "\r")
_log = logging.getLogger("racecast.relay")   # the relay attaches its log file to this logger

_SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (t REAL PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS laps (id INTEGER PRIMARY KEY, t REAL NOT NULL, doc TEXT NOT NULL);
"""


RESULTS_KEY = "results"


def _result_key(doc):
    return (doc.get("ref"), doc.get("race")) if doc.get("race") else ("", doc.get("finished_at"))


def _results(raw):
    try:
        docs = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [d for d in docs if isinstance(d, dict)] if isinstance(docs, list) else []


def merged_results(raw, doc):
    """The results meta value with `doc` added; it replaces the result of its own race."""
    docs = [d for d in _results(raw) if _result_key(d) != _result_key(doc)] + [doc]
    return json.dumps(sorted(docs, key=lambda d: d.get("finished_at") or 0))


def _read_only(path, read):
    """`read(conn)` on the recording file opened read-only, in one transaction; OSError
    when it cannot be read."""
    if not os.path.isfile(path):
        raise OSError(f"no such recording: {path}")
    # A closed recording opens immutable, so the read leaves no -wal or -shm file behind.
    mode = "?mode=ro" if os.path.exists(path + "-wal") else "?mode=ro&immutable=1"
    try:
        conn = sqlite3.connect(pathlib.Path(path).resolve().as_uri() + mode, uri=True)
        try:
            conn.execute("BEGIN")
            return read(conn)
        finally:
            conn.close()
    except (sqlite3.Error, ValueError) as e:
        raise OSError(f"cannot read the recording: {e}") from None


def stored_results(path):
    """The league results a recording file holds, oldest first. Opens the file read-only;
    OSError when it cannot be read."""
    row = _read_only(path, lambda c: c.execute("SELECT value FROM meta WHERE key=?",
                                               (RESULTS_KEY,)).fetchone())
    return _results(row[0] if row else None)


def read_recording(path):
    """The whole recording, read-only: {samples: [(t, doc)] oldest first, events oldest
    first, laps oldest first or None for a file without a laps table, meta: {key: value}}.
    OSError when it cannot be read."""
    def read(conn):
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        samples = [(t, json.loads(doc)) for t, doc in
                   conn.execute("SELECT t, doc FROM samples ORDER BY t")] if "samples" in tables else []
        events = [{**json.loads(doc), "id": i} for i, doc in
                  conn.execute("SELECT id, doc FROM events ORDER BY id")] if "events" in tables else []
        laps = [json.loads(doc) for (doc,) in
                conn.execute("SELECT doc FROM laps ORDER BY t, id")] if "laps" in tables else None
        meta = dict(conn.execute("SELECT key, value FROM meta")) if "meta" in tables else {}
        return {"samples": samples, "events": events, "laps": laps, "meta": meta}
    return _read_only(path, read)


def rotate(runtime_dir):
    """Forget the current recording so the next open_current starts a new file."""
    try:
        os.remove(os.path.join(runtime_dir, POINTER))
    except FileNotFoundError:
        pass  # no current recording


def _read_pointer(runtime_dir):
    try:
        with open(os.path.join(runtime_dir, POINTER), encoding="utf-8") as f:
            name = json.load(f).get("file")
    except (OSError, ValueError, AttributeError):
        return None
    if isinstance(name, str) and name == os.path.basename(name):
        return name
    return None


def current_path(runtime_dir):
    """The path of the recording the pointer names, or None."""
    name = _read_pointer(runtime_dir)
    return os.path.join(runtime_dir, name) if name else None


def open_current(runtime_dir, wall):
    """Open the recording the pointer names, or create a new file and pointer."""
    os.makedirs(runtime_dir, exist_ok=True)
    name = _read_pointer(runtime_dir)
    if name is None:
        stamp = datetime.datetime.fromtimestamp(wall, datetime.timezone.utc)
        stem = "race-recording-%s" % stamp.strftime("%Y%m%d-%H%M%S")
        name, n = stem + ".sqlite", 1
        while os.path.exists(os.path.join(runtime_dir, name)):
            n += 1
            name = "%s-%d.sqlite" % (stem, n)
        tmp = os.path.join(runtime_dir, POINTER + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"file": name}, f)
        atomic_replace.replace(tmp, os.path.join(runtime_dir, POINTER))
    return Store(os.path.join(runtime_dir, name))


class Store:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=5.0)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def add_sample(self, t_wall, doc):
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO samples (t, doc) VALUES (?,?)",
                               (t_wall, json.dumps(doc)))
            self._conn.commit()

    def sample_at(self, t_wall):
        """The sample nearest t_wall as {"t": ..., **doc}, or None when empty."""
        with self._lock:
            below = self._conn.execute(
                "SELECT t, doc FROM samples WHERE t<=? ORDER BY t DESC LIMIT 1",
                (t_wall,)).fetchone()
            above = self._conn.execute(
                "SELECT t, doc FROM samples WHERE t>? ORDER BY t ASC LIMIT 1",
                (t_wall,)).fetchone()
        if below is None and above is None:
            return None
        if below is None:
            pick = above
        elif above is None or t_wall - below[0] <= above[0] - t_wall:
            pick = below
        else:
            pick = above
        return {"t": pick[0], **json.loads(pick[1])}

    def span(self):
        with self._lock:
            lo, hi = self._conn.execute("SELECT MIN(t), MAX(t) FROM samples").fetchone()
        return None if lo is None else (lo, hi)

    def add_event(self, ev):
        """Insert ev and return its row id; an "id" key in ev picks the id."""
        with self._lock:
            cur = self._conn.execute("INSERT INTO events (id, doc) VALUES (?,?)",
                                     (ev.get("id"), json.dumps(ev)))
            self._conn.commit()
            return cur.lastrowid

    def update_event(self, id, **fields):
        with self._lock:
            row = self._conn.execute("SELECT doc FROM events WHERE id=?", (id,)).fetchone()
            if row is None:
                return
            doc = json.loads(row[0])
            doc.update(fields)
            self._conn.execute("UPDATE events SET doc=? WHERE id=?", (json.dumps(doc), id))
            self._conn.commit()

    def events(self):
        """All events, newest first, each with its row id as "id"."""
        with self._lock:
            rows = self._conn.execute("SELECT id, doc FROM events ORDER BY id DESC").fetchall()
        return [{**json.loads(doc), "id": i} for i, doc in rows]

    def add_laps(self, laps):
        with self._lock:
            self._conn.executemany("INSERT INTO laps (t, doc) VALUES (?,?)",
                                   [(lap["t"], json.dumps(lap)) for lap in laps])
            self._conn.commit()

    def add_race_start(self, t):
        """Note that a race began at wall time `t`: its start or a race reset."""
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key='race_starts'").fetchone()
            try:
                starts = json.loads(row[0]) if row else []
            except ValueError:
                starts = []
            starts = (starts if isinstance(starts, list) else []) + [t]
            self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('race_starts',?)",
                               (json.dumps(starts),))
            self._conn.commit()

    def set_meta(self, key, value):
        with self._lock:
            self._conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?,?)",
                               (key, value))
            self._conn.commit()

    def meta(self, key):
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return None if row is None else row[0]

    def csv_rows(self):
        """Header, then one row per (sample, entry), oldest sample first; the class
        columns only when a sample was taken in class mode."""
        with self._lock:
            cur = self._conn.execute("SELECT t, doc FROM samples ORDER BY t")
            samples = cur.fetchall()
        columns = _ROW_COLUMNS + (_CLASS_COLUMNS if any(_classed(raw) for _t, raw in samples) else [])
        yield ["time_utc"] + _SAMPLE_COLUMNS + columns
        for t, raw in samples:
            stamp = datetime.datetime.fromtimestamp(t, datetime.timezone.utc)
            when = stamp.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            doc = json.loads(raw)
            head = [when, _cell(doc.get("state")), _red_flag_cell(doc.get("red_flag")),
                    _safety_car_kind(doc.get("safety_car")) or ""]
            for r in doc.get("rows") or []:
                yield head + [_cell(r.get(c)) for c in columns]

    def close(self):
        with self._lock:
            self._conn.close()


def _classed(raw):
    rows = json.loads(raw).get("rows")
    return any(isinstance(r, dict) and "class" in r for r in (rows if isinstance(rows, list) else ()))


def _red_flag_cell(red):
    """The red flag mode, "on" for a flag without one, empty without a flag."""
    if not red:
        return ""
    mode = red.get("mode") if isinstance(red, dict) else None
    return _cell(mode) if isinstance(mode, str) and mode else "on"


def _cell(v):
    """Prefix text a spreadsheet would run as a formula; names come from driver machines."""
    if isinstance(v, str) and v.startswith(_FORMULA_LEAD):
        return "'" + v
    return v


def _noop(_store):
    pass


class Writer:
    """Daemon thread that runs queued jobs `fn(store)` in order. put() never blocks:
    a full queue drops the job and counts it in `dropped`. The first failed job is
    logged, every one counts in `failed`."""

    def __init__(self, store, maxsize=120):
        self.store = store
        self.dropped = 0
        self.failed = 0
        self._q = queue.Queue(maxsize)
        self._latest, self._latest_lock = {}, threading.Lock()   # key -> the newest job put_latest gave
        self._stopping = threading.Event()
        self._thread = threading.Thread(target=self._run, name="race-recording", daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stopping.is_set():
            fn = self._q.get()
            try:
                if fn is None:
                    return
                self._job(fn)
                with self._latest_lock:
                    latest, self._latest = list(self._latest.values()), {}
                for job in latest:
                    self._job(job)
            finally:
                self._q.task_done()

    def _job(self, fn):
        try:
            fn(self.store)
        except Exception as e:
            self.failed += 1
            if self.failed == 1:
                _log.warning("race recording write failed: %s", e)

    def put(self, fn):
        if self._stopping.is_set():
            return False
        try:
            self._q.put_nowait(fn)
            return True
        except queue.Full:
            self.dropped += 1
            return False

    def put_latest(self, key, fn):
        """Run `fn(store)` after the current job; a later call with the same `key` replaces it.
        A full queue never drops it, so the newest value of each key is always written."""
        if self._stopping.is_set():
            return False
        with self._latest_lock:
            woken = bool(self._latest)   # a pending one already has a job that runs it
            self._latest[key] = fn
        if not woken:
            try:
                self._q.put_nowait(_noop)
            except queue.Full:
                pass  # a full queue means a busy thread, which runs it after its current job
        return True

    def flush(self, timeout=5.0):
        """Wait until queued jobs are done; True when they finished in time. A stopped
        writer finishes nothing: False at once."""
        if self._stopping.is_set() or not self._thread.is_alive():
            return False
        done = threading.Event()
        threading.Thread(target=lambda: (self._q.join(), done.set()), daemon=True).start()
        return done.wait(timeout)

    def stop(self):
        """End the thread after its current job; queued jobs are dropped."""
        self._stopping.set()
        try:
            self._q.put_nowait(None)   # wakes a thread waiting on an empty queue
        except queue.Full:
            pass  # the thread is busy and sees the flag after this job
        self._thread.join(timeout=5.0)


class Recorder:
    """Turns live standings into one sample per second and disconnect events.

    `wall` is a clock callable for manual actions. Called from the tick thread and
    from request threads; every store write goes through the Writer."""

    def __init__(self, store, writer, wall):
        self._store = store
        self._writer = writer
        self._lock = threading.Lock()
        self._running = store.meta("running") == "1"
        self._started_by = store.meta("started_by")
        started_at = store.meta("started_at")
        self._started_at = float(started_at) if started_at else None
        self._auto_done = store.meta("auto_started") == "1"
        self._race_marked = store.meta("race_marked") == "1"   # a reset marked the coming race
        self._span = store.span()
        self._last_sample = None
        self._last_state = None   # None until the first observe, which is a baseline
        self._events = {e["id"]: e for e in store.events()}
        self._next_id = max(self._events, default=0) + 1
        # The event of each entry whose silence has not ended yet.
        self._silent = {e.get("entry"): e["id"] for e in self._events.values()
                        if e.get("returned") is None and e.get("reset_at") is None
                        and e.get("kind") != "red_flag" and not _withdrawn(e)}
        # A red flag still open: the first observe keeps it for the same crash, and ends it
        # as ended by the restart when the race came back without a red flag.
        self._red_id = next((i for i, e in self._events.items()
                             if e.get("kind") == "red_flag" and e.get("released_at") is None), None)
        self._red_restored = self._red_id is not None
        starts = _race_starts(store.meta("race_starts"))
        self._race_from = starts[-1] if starts else None   # wall time the current race began
        self._wall = wall
        self.generation = 0   # bumped by new_race; standings carry the one they were read under

    def _meta(self, key, value):
        self._writer.put_latest("meta:" + key, lambda s: s.set_meta(key, value))

    def _begin(self, who, now):
        self._running = True
        self._started_by = who
        self._started_at = now
        self._meta("running", "1")
        self._meta("started_by", who)
        self._meta("started_at", repr(now))

    def _end(self):
        self._running = False
        self._meta("running", "0")

    def start(self, who):
        """Start recording by hand; a recording that already runs keeps its starter."""
        with self._lock:
            if not self._running:
                self._begin(who, self._wall())
            return self._status_head()

    def stop(self, who):
        with self._lock:
            if self._running:
                self._end()
                self._meta("stopped_by", who)
            return self._status_head()

    def keep_state(self, text, key="race_state"):
        """Keep the race's counting state (or another value under `key`) for a relay
        restart; one value per key, replaced. A busy writer skips states, never the last one."""
        self._writer.put_latest(key, lambda store: store.set_meta(key, text))

    def kept_state(self, key="race_state"):
        """The value kept last under `key`, "" or None for none."""
        return self._store.meta(key)

    def new_race(self, now):
        """A race reset: each silence still open ends with the old race and its event,
        decided or not, stays listed with `reset_at`, like its red flags, which the new
        race's crash numbers never reopen."""
        with self._lock:
            self.generation += 1
            self._race_from = now
            self._writer.put(lambda s: s.add_race_start(now))
            self._race_marked = True
            self._meta("race_marked", "1")
            for eid in self._silent.values():
                self._update(self._events[eid], {"reset_at": now})
            self._silent.clear()
            if self._red_id is not None:
                self._update(self._events[self._red_id], {"released_at": now, "ended_by": "race reset"})
                self._red_id = None
            for ev in list(self._events.values()):
                if ev.get("kind") == "red_flag" and ev.get("reset_at") is None:
                    self._update(ev, {"reset_at": now})

    def observe(self, standings, compounds, now_wall, classes=None, generation=None, sets=None):
        """`compounds` is {entry: code} or a callable giving it, read only when a sample is due.
        `classes` is the viewer's [{name, color, lap, laps}], kept only in class mode.
        `sets` is {entry: tyre set text}, for the crew's race review.
        Standings read under an older `generation` than the current one are ignored."""
        with self._lock:
            if generation is not None and generation != self.generation:
                return
            state = standings.get("state")
            if state in COUNTING_STATES and not self._auto_done:
                self._auto_done = True
                self._meta("auto_started", "1")
                if not self._race_marked:
                    self._race_from = now_wall
                    self._writer.put(lambda s: s.add_race_start(now_wall))
                if not self._running:
                    self._begin("auto", now_wall)
            final = (state == "finished" and self._last_state not in (None, "finished")
                     and self._running)
            self._last_state = state
            # The final classification is sampled off the grid, then the recording stops.
            if self._running and (final or self._sample_due(now_wall)):
                self._add_sample(standings, compounds, classes, now_wall, sets)
            if final:
                self._end()
                self._auto_done = False          # the next race starts recording again
                self._meta("auto_started", "0")
            if final or (state == "finished" and self._race_marked):
                self._race_marked = False        # the next race marks its own start
                self._meta("race_marked", "0")
            # Returns close first, so the fold and the release judge only cars still quiet.
            self._detect(standings, now_wall)
            self._red_flag(standings.get("red_flag"), now_wall, state == "finished")

    def _add_sample(self, standings, compounds, classes, now_wall, sets=None):
        doc = _sample(standings, (compounds() if callable(compounds) else compounds) or {}, classes, sets)
        if self._writer.put(lambda s: s.add_sample(now_wall, doc)):
            lo, hi = self._span or (now_wall, now_wall)
            self._span = (min(lo, now_wall), max(hi, now_wall))

    def _sample_due(self, now):
        """Keep a one-second grid; a clock that went back or jumped ahead starts a new one."""
        last = self._last_sample
        if last is None or now < last or now - last > 2 * SAMPLE_EVERY_S:
            self._last_sample = now
            return True
        if now - last >= SAMPLE_EVERY_S:
            self._last_sample = last + SAMPLE_EVERY_S
            return True
        return False

    def _detect(self, standings, now):
        """Close silences whose data came back; only a running recording opens new ones."""
        may_suspect = self._running and standings.get("red_flag") is None
        # After the leader's flag only a car already quiet before it reads no_data; the
        # rest went quiet when GT7's finish countdown ended the session.
        flagged = standings.get("state") in ("finishing", "finished")
        for row in standings.get("entries") or []:
            entry, quiet = row.get("entry"), row.get("quiet_s")
            if quiet is None:
                continue
            eid = self._silent.get(entry)
            if eid is not None:
                ev = self._events[eid]
                if quiet > NO_DATA_S:
                    if ev.get("sending"):
                        self._update(ev, {"sending": False})
                elif not ev.get("sending"):      # a hand DC of a car still sending waits for its silence
                    self._returned(eid, entry, now)
                continue
            if (quiet > NO_DATA_S and may_suspect and row.get("distance_m") is not None
                    and not row.get("finished") and not row.get("waiting")
                    and row.get("status") != "retired"
                    and (not flagged or row.get("status") == "no_data")
                    and not row.get("change_stand")):
                self._suspect(row, quiet, now)

    def _red_flag(self, red, now, finished=False):
        """One event per crash, dated by when the lobby went silent; the same crash after
        its release reopens its event and counts `repeats`, like each step of the race's
        own count (`red_flag.repeats`, kept as `race_repeats`). Every open suspicion at the
        press points to it with `red_flag_event`; it stays a suspicion Race Control may
        decide, and the desks count it as open only while no red flag is out. A race that
        finishes under it ends it as `finish`."""
        restored, self._red_restored = self._red_restored, False
        if not red:
            if self._red_id is not None:
                self._update(self._events[self._red_id],
                             {"released_at": now, "ended_by": "relay restart" if restored else
                              "finish" if finished else "release"})
            self._red_id = None
            return
        crash = red.get("crash")
        if self._red_id is not None and self._events[self._red_id].get("crash") != crash:
            if not self._running:
                return                             # nothing new is recorded; the open flag stays
            self._update(self._events[self._red_id],
                         {"released_at": now, "ended_by": "relay restart" if restored else "new crash"})
            self._red_id = None
        count = red.get("repeats") if type(red.get("repeats")) is int else None
        if self._red_id is None:
            if not self._running:
                return                             # like a DC, a red flag is recorded only while recording
            last = max((e for e in self._events.values() if e.get("kind") == "red_flag"),
                       key=lambda e: e["id"], default=None)
            if (crash is not None and last is not None and last.get("crash") == crash
                    and last.get("ended_by") in ("release", "relay restart") and last.get("reset_at") is None):
                # The race's own count tells a repeat after the release; without one the press is one.
                # A crash a relay restart brought back later is no repeat.
                seen = last.get("race_repeats", 0)
                more = count - seen if count is not None and count > seen else int(last["ended_by"] == "release")
                self._update(last, {"released_at": None, "ended_by": None,
                                    "repeats": last.get("repeats", 0) + more,
                                    **({} if count is None else {"race_repeats": count})})
                self._red_id = last["id"]
            else:
                self._open_red_flag(red, crash, now)
        ev = self._events[self._red_id]
        if count is not None and count > ev.get("race_repeats", 0):
            self._update(ev, {"repeats": ev.get("repeats", 0) + count - ev.get("race_repeats", 0),
                              "race_repeats": count})   # the same restart again while the flag stayed out
        for eid in self._silent.values():
            ev = self._events[eid]
            if ev["state"] == "suspected" and ev.get("red_flag_event") is None:
                self._update(ev, {"red_flag_event": self._red_id})

    def _open_red_flag(self, red, crash, now):
        ev = {"id": self._next_id, "kind": "red_flag", "entry": None, "driver": None,
              "state": "red_flag", "last_packet": red.get("silent_wall"), "crash": crash, "repeats": 0,
              "race_repeats": red.get("repeats") if type(red.get("repeats")) is int else 0,
              "opened": now, "returned": None, "dropout_s": None, "decided_by": None, "decided_at": None,
              "released_at": None, "ended_by": None}
        self._next_id += 1
        self._events[ev["id"]] = ev
        self._red_id = ev["id"]
        snapshot = dict(ev)
        self._writer.put(lambda s: s.add_event(snapshot))

    def _suspect(self, row, quiet, now):
        ev = {"id": self._next_id, "entry": row.get("entry"), "driver": row.get("driver"),
              "state": "suspected", "last_packet": round(now - quiet, 3), "opened": now,
              "returned": None, "dropout_s": None, "decided_by": None, "decided_at": None}
        self._next_id += 1
        self._events[ev["id"]] = ev
        self._silent[ev["entry"]] = ev["id"]
        snapshot = dict(ev)
        self._writer.put(lambda s: s.add_event(snapshot))

    def _returned(self, eid, entry, now):
        del self._silent[entry]
        ev = self._events[eid]
        fields = {"returned": now, "dropout_s": round(now - ev["last_packet"], 3)}
        if ev["state"] == "suspected":
            fields["state"] = "dropout"
        self._update(ev, fields)

    def _update(self, ev, fields):
        ev.update(fields)
        self._writer.put(lambda s: s.update_event(ev["id"], **fields))

    def decide(self, who, event_id, decision):
        """Confirm or dismiss an event; ValueError for a bad decision, KeyError for an unknown id.
        Dismissing a hand DC withdraws it: a suspicion it took over is open again as it was,
        any other hand DC ends for good."""
        if not isinstance(decision, str) or decision not in DECISIONS:
            raise ValueError("decision must be confirm or dismiss")
        with self._lock:
            ev = self._events.get(event_id)
            if ev is None:
                raise KeyError(event_id)
            if ev.get("kind") == "red_flag":
                raise ValueError("a red flag takes no decision")
            if _withdrawn(ev):
                raise ValueError("a withdrawn DC takes no decision: record it again")
            now = self._wall()
            if ev.get("hand") and ev["state"] == "confirmed" and decision == "dismiss":
                if ev.get("returned") is not None or ev.get("reset_at") is not None:
                    raise ValueError("this DC is over: its car came back or the race was reset")
                gone = {"withdrawn_by": who, "withdrawn_at": now, "sending": False}
                if ev.get("prev"):
                    self._update(ev, {**ev["prev"], **gone, "hand": False, "prev": None})
                else:
                    self._update(ev, {**gone, "state": "dismissed", "decided_by": who, "decided_at": now})
                    if self._silent.get(ev["entry"]) == ev["id"]:
                        del self._silent[ev["entry"]]
                return dict(ev)
            self._update(ev, {"state": DECISIONS[decision], "decided_by": who, "decided_at": now})
            return dict(ev)

    def record_dc(self, who, entry, driver, at, sending=False):
        """Race Control's disconnect of `entry` at wall time `at`, `sending` while its data
        still flows: a confirmed event like a confirmed suspicion, dated `at`. It takes over
        the car's open suspected or dismissed event, which keeps its last packet; ValueError
        when its DC is already confirmed."""
        with self._lock:
            now = self._wall()
            fields = {"state": "confirmed", "hand": True, "last_packet": round(at, 3), "decided_by": who,
                      "decided_at": now, "sending": bool(sending)}
            eid = self._silent.get(entry)
            if eid is not None:
                ev = self._events[eid]
                if ev["state"] == "confirmed":
                    raise ValueError("that car's DC is already confirmed")
                prev = {k: ev.get(k) for k in ("state", "last_packet", "decided_by", "decided_at")}
                fields.pop("last_packet")              # the suspicion's real last packet stays
                self._update(ev, {**fields, "prev": prev, "sending": False, "withdrawn_by": None,
                                  "withdrawn_at": None})
                return dict(ev)
            ev = {"id": self._next_id, "entry": entry, "driver": driver, "opened": now,
                  "returned": None, "dropout_s": None, **fields}
            self._next_id += 1
            self._events[ev["id"]] = ev
            self._silent[entry] = ev["id"]
            snapshot = dict(ev)
            self._writer.put(lambda s: s.add_event(snapshot))
            return dict(ev)

    def event(self, event_id):
        """A copy of one event, None for an unknown id."""
        with self._lock:
            ev = self._events.get(event_id)
            return None if ev is None else dict(ev)

    def dc_stops(self):
        """{entry: confirmed disconnects of the current race}: each counts as a pit stop."""
        with self._lock:
            out = {}
            for ev in self._events.values():
                if ev.get("kind") == "red_flag" or ev.get("state") != "confirmed":
                    continue
                if self._race_from is not None and (ev.get("opened") or 0) < self._race_from:
                    continue
                out[ev["entry"]] = out.get(ev["entry"], 0) + 1
            return out

    def confirmed_silent(self):
        """Entries still quiet whose silence Race Control confirmed as a disconnect."""
        with self._lock:
            return {e for e, i in self._silent.items() if self._events[i]["state"] == "confirmed"}

    def sample_at(self, t_wall):
        return self._store.sample_at(t_wall)

    def csv_rows(self):
        return self._store.csv_rows()

    def add_laps(self, laps):
        """Keep timed laps {entry, driver, ms, lap, t} (`t` in wall time), also while the
        recording is stopped: a lap is timed only in a counting race. False when the
        writer dropped them."""
        laps = [dict(lap) for lap in laps]
        return not laps or self._writer.put(lambda s: s.add_laps(laps))

    def store_result(self, doc):
        """Keep a finished race's league result {ref, race, finished_at, body}; False
        when the write queue was full."""
        return self._writer.put(lambda s: s.set_meta(RESULTS_KEY, merged_results(s.meta(RESULTS_KEY), doc)))

    def results(self):
        """The league results this recording keeps, oldest first."""
        return _results(self._store.meta(RESULTS_KEY))

    def _status_head(self):
        return {"running": self._running, "started_by": self._started_by,
                "started_at": self._started_at}

    def status(self):
        with self._lock:
            out = self._status_head()
            out["available"] = True
            out["events"] = [dict(self._events[i]) for i in sorted(self._events, reverse=True)]
            out["span"] = self._span
        out["dropped"] = self._writer.dropped
        out["failed"] = self._writer.failed
        return out


def _race_starts(text):
    try:
        starts = json.loads(text) if text else []
    except ValueError:
        return []
    return [t for t in starts if isinstance(t, (int, float)) and not isinstance(t, bool)] \
        if isinstance(starts, list) else []


def _withdrawn(ev):
    """A hand DC Race Control withdrew that took over no suspicion: closed for good."""
    return bool(ev.get("hand")) and ev.get("withdrawn_at") is not None


def _safety_car_kind(value):
    """"sc" or "vsc" while a Safety Car is out, else None; an older sample's True is "sc"."""
    if value is True:
        return "sc"
    if isinstance(value, dict):
        return "vsc" if value.get("kind") == "vsc" else "sc"
    return value if value in ("sc", "vsc") else None


def _sample(standings, compounds, classes=None, sets=None):
    in_classes = bool(standings.get("classes"))
    rows = []
    for i, r in enumerate(standings.get("entries") or []):
        row = {"pos": i + 1, **{k: r.get(k) for k in SAMPLE_FIELDS}}
        row["compound"] = compounds.get(r.get("entry"))
        if sets:
            row["tyre_sets"] = sets.get(r.get("entry")) or ""
        if in_classes:
            row["class"] = r.get("class")
            for k in ("class_pos", "class_gap_s", "class_interval_s", "class_lapped", "class_gap_time_s",
                      "class_interval_time_s"):
                row[k] = r.get(k)
        rows.append(row)
    doc = {"state": standings.get("state"), "red_flag": standings.get("red_flag"),
           "safety_car": _safety_car_kind(standings.get("safety_car")), "rows": rows}
    if in_classes and classes:
        doc["classes"] = [{k: c.get(k) for k in ("name", "color", "lap", "laps")} for c in classes]
    return doc
