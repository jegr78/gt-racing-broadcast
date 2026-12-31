#!/usr/bin/env python3
"""GT7 telemetry recording: the relay's decrypted packets on disk and read back.

Stdlib only and no relay imports, so the CLI reads recordings without a relay.
File: one JSON header line, then records of float64 wall ts, uint8 kind, uint16
length and the payload. Kind 0x00 is a meta record carrying {"dropped": n} and, from a
relay that counts them, the GT7 packet counters of the current stream as "packets". A
flush writes one only when the drops or a counter other than "received" changed.
"""
import datetime
from functools import lru_cache
import json
import logging
import math
import os
import queue
import struct
import tempfile
import threading
import time
import uuid

import gt7_telemetry

LOG = logging.getLogger("racecast.relay.telemetry")

FORMAT = "racecast-gt7rec"
PACKET_META_KEYS = ("stream", "received", "lost", "reordered", "decrypt_failed", "parse_failed")
VERSION = 1
SUFFIX = ".gt7rec"
PART = ".part"


QUEUE_MAX = 600               # about 10 s of packets at 60 Hz
FLUSH_S = 1.0
RENAME_TRIES = 3
RENAME_WAIT_S = 0.2
_REC = struct.Struct("<dBH")
_META = 0x00
_MIN_PAYLOAD = gt7_telemetry.OFF_BRAKE + 1    # the shortest payload parse_packet can read
_DONE = object()              # close() sentinel: wakes the writer without waiting FLUSH_S


def file_signature(path):
    """Detect replacement and in-place rewrites, including preserved size/mtime."""
    st = os.stat(path)
    # On Windows Python 3.12, st_ctime is creation time, not NTFS ChangeTime.
    changed = _windows_change_time(path) if os.name == 'nt' else st.st_ctime_ns
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, changed)


def _windows_change_time(path):
    """Read metadata ChangeTime while permitting concurrent readers/writers/rename."""
    import ctypes as ct
    import ctypes.wintypes as wt

    class BasicInfo(ct.Structure):
        _fields_ = [(name, ct.c_int64) for name in
                    ('CreationTime', 'LastAccessTime', 'LastWriteTime', 'ChangeTime')]
        _fields_.append(('FileAttributes', wt.DWORD))

    kernel = ct.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID,
                                  wt.DWORD, wt.DWORD, wt.HANDLE]
    kernel.CreateFileW.restype = wt.HANDLE
    kernel.GetFileInformationByHandleEx.argtypes = [wt.HANDLE, ct.c_int, wt.LPVOID, wt.DWORD]
    kernel.GetFileInformationByHandleEx.restype = wt.BOOL
    kernel.CloseHandle.argtypes = [wt.HANDLE]
    kernel.CloseHandle.restype = wt.BOOL
    # FILE_READ_ATTRIBUTES, shared read/write/delete, OPEN_EXISTING.
    handle = kernel.CreateFileW(os.fsdecode(path), 0x80, 0x7, None, 3, 0, None)
    if handle == ct.c_void_p(-1).value:
        raise ct.WinError(ct.get_last_error())
    try:
        info = BasicInfo()
        # FileBasicInfo is class 0. Failure must invalidate rather than reuse a cache.
        if not kernel.GetFileInformationByHandleEx(handle, 0, ct.byref(info), ct.sizeof(info)):
            raise ct.WinError(ct.get_last_error())
        return info.ChangeTime * 100  # FILETIME ticks are 100 ns.
    finally:
        kernel.CloseHandle(handle)


class RecordingError(Exception):
    """A file that is not a readable racecast telemetry recording; `reason` says why
    without the path."""

    def __init__(self, message, reason=None):
        super().__init__(message)
        self.reason = reason


def _encode(wall_ts, kind_byte, payload):
    return _REC.pack(wall_ts, kind_byte, len(payload)) + payload


def _local_dt(ts):
    """ts as a local-timezone datetime; the explicit UTC step avoids Windows' localtime(),
    which raises for small ts."""
    return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone()


def _header(profile, relay_version, started_ts, recording_id=None):
    started = _local_dt(started_ts).isoformat(timespec="seconds")
    return (json.dumps({"format": FORMAT, "version": VERSION, "profile": profile,
                        "started": started, "relay_version": relay_version,
                        "recording_id": recording_id or uuid.uuid4().hex})
            + "\n").encode("utf-8")


def _sanitize_error(e):
    """A /status-safe message without the OS path an OSError carries."""
    return (e.strerror or type(e).__name__) if isinstance(e, OSError) else type(e).__name__


def _free_path(rec_dir, stem):
    """`<stem>.gt7rec` in rec_dir, or `<stem>-N.gt7rec` when that name (or its .part) exists."""
    n = 1
    while True:
        name = stem + ("" if n == 1 else f"-{n}") + SUFFIX
        path = os.path.join(rec_dir, name)
        stem_path = path[:-len(SUFFIX)]
        if not any(os.path.exists(p) for p in (path, path + PART, stem_path + ".context.json",
                                               stem_path + ".track.json",
                                               stem_path + ".context.json.lock",
                                               stem_path + ".context-history")):
            return path
        n += 1


def recording_stem(path):
    name = os.path.basename(path)
    if name.endswith(PART):
        name = name[:-len(PART)]
    return name[:-len(SUFFIX)] if name.endswith(SUFFIX) else name


class RecordingWriter:
    """Writes packets to `<rec_dir>/<start>.gt7rec.part` from its own thread and
    renames the file on close. put() never blocks: a full queue drops the packet.
    `on_open(path, rec_dir, recording_id)` runs once on its own thread after the
    header is on disk; its failure is logged and never stops recording. `packet_stats()`
    returns the relay's packet counters for the meta records, or None."""

    def __init__(self, rec_dir, profile, relay_version, queue_max=QUEUE_MAX,
                 flush_s=FLUSH_S, on_open=None, packet_stats=None):
        self._dir = rec_dir
        self._packet_stats = packet_stats
        self._on_open = on_open
        self._profile = profile
        self._relay_version = relay_version
        self._flush_s = flush_s
        self._q = queue.Queue(maxsize=queue_max)
        self._stop = threading.Event()
        self.path = None
        self.started = None
        self.bytes = 0
        self.dropped = 0
        self.error = None
        self.recording_id = uuid.uuid4().hex
        self._open_thread = None
        self._thread = threading.Thread(target=self._run, name="gt7-recorder", daemon=True)
        self._thread.start()

    def put(self, wall_ts, kind, plain):
        if self.error is not None or self._stop.is_set():
            return
        try:
            self._q.put_nowait((wall_ts, kind, plain))
        except queue.Full:
            self.dropped += 1

    def close(self, timeout=5.0):
        self._stop.set()
        if self._thread.is_alive():
            try:
                self._q.put(_DONE, timeout=min(timeout, self._flush_s))
            except queue.Full:
                pass  # the writer still ends after its next empty get() timeout
        self._thread.join(timeout)
        if not self._thread.is_alive():
            self._drain()             # a writer that died early leaves the sentinel behind
        if self._open_thread is not None:
            self._open_thread.join(min(timeout, 2.0))

    def _open(self, first_ts):
        os.makedirs(self._dir, exist_ok=True)
        stem = _local_dt(first_ts).strftime("%Y%m%d-%H%M%S")
        path = _free_path(self._dir, stem)
        fh = open(path + PART, "wb")  # noqa: SIM115  kept open across the writer loop
        head = _header(self._profile, self._relay_version, first_ts, self.recording_id)
        fh.write(head)
        self.started = first_ts
        self.bytes = len(head)
        self.path = path              # last: a visible path always has a start time
        fh.flush()  # the header identity is readable before on_open's independent worker starts
        if self._on_open is not None:
            self._open_thread = threading.Thread(target=self._run_on_open, args=(path,),
                                                 name="gt7-on-open", daemon=True)
            self._open_thread.start()
        return fh

    def _run_on_open(self, path):
        try:
            self._on_open(path, self._dir, self.recording_id)
        except Exception as exc:  # noqa: BLE001  an optional companion must never stop recording
            LOG.warning("telemetry recording start hook %s failed: %s",
                        getattr(self._on_open, "__name__", "on_open"), _sanitize_error(exc))

    def _write(self, fh, data):
        fh.write(data)
        self.bytes += len(data)

    def _drain(self):
        """Every packet still queued behind the close() sentinel."""
        items = []
        while True:
            try:
                item = self._q.get_nowait()
            except queue.Empty:
                return items
            if item is not _DONE:
                items.append(item)

    def _rename(self):
        """Drop the .part suffix, retrying while another process (Windows AV,
        indexer) still holds the file; a lasting failure waits for finalize_partials."""
        for attempt in range(RENAME_TRIES):
            try:
                os.replace(self.path + PART, self.path)
                return
            except OSError as e:
                err = e
            if attempt + 1 < RENAME_TRIES:
                time.sleep(RENAME_WAIT_S)
        self.error = _sanitize_error(err)
        LOG.warning("could not finalise telemetry recording %s: %s; the next relay "
                    "start finishes it", os.path.basename(self.path) + PART, err.strerror)

    def _meta(self):
        """The meta record's payload: the queue drops plus the packet counters, if any."""
        meta = {"dropped": self.dropped}
        try:
            stats = self._packet_stats() if self._packet_stats else None
        except Exception:  # noqa: BLE001  counters are optional, recording goes on
            stats = None
        if isinstance(stats, dict):
            meta["packets"] = {k: stats[k] for k in PACKET_META_KEYS if k in stats}
        return meta

    def _run(self):
        fh = None
        written_key = _meta_key({"dropped": 0})
        last_flush = time.monotonic()
        try:
            while True:
                try:
                    item = self._q.get(timeout=self._flush_s)
                except queue.Empty:
                    item = None
                done = item is _DONE or (item is None and self._stop.is_set())
                if item is _DONE:
                    batch = self._drain()
                else:
                    batch = [] if item is None else [item]
                for wall_ts, kind, plain in batch:
                    if fh is None:
                        fh = self._open(wall_ts)
                    self._write(fh, _encode(wall_ts, ord(kind), plain))
                now = time.monotonic()
                if fh is not None and (done or now - last_flush >= self._flush_s):
                    meta = self._meta()
                    if _meta_key(meta) != written_key:
                        written_key = _meta_key(meta)
                        self._write(fh, _encode(time.time(), _META, json.dumps(meta).encode("utf-8")))
                    fh.flush()
                    last_flush = now
                if done:
                    break
        except Exception as e:  # noqa: BLE001  any writer failure must stop recording, not die silently
            self.error = _sanitize_error(e)
            LOG.warning("telemetry recording stopped: %s", e)
        finally:
            if fh is not None:
                try:
                    fh.close()
                except OSError as e:
                    self.error = self.error or _sanitize_error(e)
                if self.error is None:
                    self._rename()


def _meta_key(meta):
    """What a new meta record must differ in: a received count alone writes none, because
    a reader takes every meta record as the place of the recorder's queue drops."""
    packets = meta.get("packets")
    rest = {k: v for k, v in packets.items() if k != "received"} if isinstance(packets, dict) else packets
    return meta["dropped"], rest


class Recording:
    """Read access to one recording file (finished or .part)."""

    def __init__(self, path):
        self.path = path
        self.dropped = 0
        self.meta_records = 0      # meta records read so far
        self.packet_stats = None   # the newest packet counters a meta record carried
        try:
            with open(path, "rb") as fh:
                line = fh.readline()
                self._offset = fh.tell()
        except OSError as e:
            raise RecordingError(f"{path}: {e}", _sanitize_error(e)) from e
        self.header_end = self._offset
        try:
            header = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            header = None
        if not isinstance(header, dict) or header.get("format") != FORMAT:
            raise RecordingError(f"{path}: not a racecast telemetry recording",
                                 "not a racecast telemetry recording")
        version = header.get("version")
        if not isinstance(version, int) or version > VERSION:
            reason = (f"format version {version} is newer than this racecast reads "
                      f"({VERSION}); update racecast")
            raise RecordingError(f"{path}: {reason}", reason)
        self.header = header

    def packets(self, start=None):
        """Yield (wall_ts, kind, plain) per packet from the first record or from byte
        offset `start`; a truncated last record ends it and a record too short to parse
        is skipped. `pos` is the offset after the record just yielded."""
        self.pos = self._offset if start is None else start
        with open(self.path, "rb") as fh:
            fh.seek(self.pos)
            while True:
                self.record_start = self.pos
                head = fh.read(_REC.size)
                if len(head) < _REC.size:
                    return
                wall_ts, kind, n = _REC.unpack(head)
                payload = fh.read(n)
                if len(payload) < n:
                    return
                self.pos += _REC.size + n
                if kind == _META:
                    self.meta_records += 1
                    try:
                        meta = json.loads(payload.decode("utf-8"))
                        self.dropped = int(meta["dropped"])
                        if isinstance(meta.get("packets"), dict):
                            self.packet_stats = meta["packets"]
                    except (ValueError, KeyError, TypeError, AttributeError, UnicodeDecodeError):
                        pass  # a damaged meta record only loses its counts
                    continue
                if n < _MIN_PAYLOAD:
                    continue
                yield wall_ts, chr(kind), payload


def _has_header_line(path):
    with open(path, "rb") as fh:
        return b"\n" in fh.read(4096)


def finalize_partials(rec_dir):
    """Rename every leftover `.gt7rec.part` in rec_dir to `.gt7rec` and remove one that
    never got its header line (no reader would list it); returns the new names."""
    try:
        names = sorted(os.listdir(rec_dir))
    except OSError:
        return []
    done = []
    for name in names:
        if not name.endswith(SUFFIX + PART):
            continue
        try:
            if not _has_header_line(os.path.join(rec_dir, name)):
                os.remove(os.path.join(rec_dir, name))
                LOG.info("removed empty telemetry recording %s", name)
                continue
        except OSError as e:
            LOG.warning("could not check telemetry recording %s: %s", name, e)
            continue
        target = os.path.join(rec_dir, name[:-len(PART)])
        if os.path.exists(target):    # _free_path alone would count this .part as taken
            target = _free_path(rec_dir, name[:-len(SUFFIX + PART)])
        try:
            os.replace(os.path.join(rec_dir, name), target)
            done.append(os.path.basename(target))
        except OSError as e:
            LOG.warning("could not finalise telemetry recording %s: %s", name, e)
    return done


@lru_cache(maxsize=4096)
def _capture_duration(path, offset, stamp):
    """First-to-last complete packet time, without payload decoding or a lap index.

    The size and filesystem identity/stamps bound this snapshot and invalidate the
    cache after append, replacement or copy. A truncated final record is ignored.
    """
    size = stamp[0]
    first = last = None
    with open(path, "rb") as stream:
        stream.seek(offset)
        while stream.tell() + _REC.size <= size:
            head = stream.read(_REC.size)
            if len(head) != _REC.size:
                break
            wall_ts, kind, length = _REC.unpack(head)
            if stream.tell() + length > size:
                break
            stream.seek(length, os.SEEK_CUR)
            if kind == _META or length < _MIN_PAYLOAD or not math.isfinite(wall_ts):
                continue
            if first is None:
                first = wall_ts
            last = wall_ts
    duration = last - first if first is not None else 0.0
    return duration if math.isfinite(duration) and duration > 0 else 0.0


def list_recordings(rec_dir, count_laps=False):
    """One dict per readable recording in rec_dir, sorted by name. count_laps replays
    every packet through the engine and reports the laps gt7_export.export_csv would write.
    The default only scans record headers for duration and memoizes unchanged files."""
    try:
        names = sorted(os.listdir(rec_dir))
    except OSError:
        return []
    rows = []
    for name in names:
        if not (name.endswith(SUFFIX) or name.endswith(SUFFIX + PART)):
            continue
        path = os.path.join(rec_dir, name)
        try:
            r = Recording(path)
            size = os.path.getsize(path)
            stamp = os.stat(path)
            duration = _capture_duration(path, r.header_end,
                                         (size, stamp.st_mtime_ns, stamp.st_ctime_ns, stamp.st_ino)) if not count_laps else None
        except (RecordingError, OSError):    # e.g. the relay finalised a .part meanwhile
            continue
        if not count_laps:
            rows.append({"name": name, "path": path, "size": size,
                         "started": r.header.get("started", ""),
                         "duration_s": duration,
                         "laps": None, "partial": name.endswith(PART)})
            continue
        laps, first, last = _replay(r)
        rows.append({"name": name, "path": path, "size": size,
                     "started": r.header.get("started", ""),
                     "duration_s": (last - first) if first is not None else 0.0,
                     "laps": len(laps), "partial": name.endswith(PART)})
    return rows


def _replay(r):
    """(laps, first wall time, last wall time): every lap the engine closes, the same lap
    records gt7_export.export_csv writes."""
    first = last = None
    laps = []
    eng = gt7_telemetry.TelemetryEngine()
    eng.on_lap = laps.append
    for wall_ts, _kind, plain in r.packets():
        first = wall_ts if first is None else first
        last = wall_ts
        eng.update(gt7_telemetry.parse_packet(plain), wall_ts)
    return laps, first, last


def replay_counts(path):
    """(laps, duration_s) of one recording by replaying every packet."""
    laps, first, last = _replay(Recording(path))
    return len(laps), (last - first) if first is not None else 0.0


GT7_TIME_WINDOW_S = gt7_telemetry.GT7_TIME_WINDOW_S
PROJECT_TOL_M = 50.0          # corner cutting moves the projection metres, another branch of the line far more


def car_name(cars, car_id):
    """"<maker> <name>" from the car tables; "" without a car id or tables."""
    car = cars.lookup(car_id) if cars is not None and car_id is not None else None
    if car is None:
        return ""
    return f"{car['maker']} {car['name']}" if car.get("maker") else car["name"]


def nearest_station(s, driven, length):
    """The projected distance s, s - L or s + L closest to the driven distance."""
    return min((s, s - length, s + length), key=lambda v: abs(v - driven))


def follow_station(s, expected, length):
    """The station of projection s nearest `expected`, or `expected` itself when s is
    None or lies more than PROJECT_TOL_M away (another branch of the line)."""
    if s is None:
        return expected
    s = nearest_station(s, expected, length)
    return s if abs(s - expected) <= PROJECT_TOL_M else expected


class LapTimeMatcher:
    """Sets gt7_time_s on each closed lap from GT7's last_ms, which arrives shortly
    after the line."""

    def __init__(self):
        self._waiting = []
        self._prev_last_ms = None

    def settled(self):
        """True while no closed lap still waits for its GT7 time."""
        return not self._waiting

    def resume_state(self):
        """JSON-safe state for restore(); only complete while settled()."""
        return {"prev_last_ms": self._prev_last_ms}

    def restore(self, state):
        self._waiting = []
        self._prev_last_ms = state["prev_last_ms"]

    def lap_closed(self, lap, wall_ts):
        """Register a lap the engine closed on this packet; call before update()."""
        lap["gt7_time_s"] = None
        gap = max(lap.get("max_packet_gap_s", 0.0), wall_ts - lap["end"])
        repeated = (lap.get("capture_complete") and lap.get("data_quality") == "ok"
                    and gt7_telemetry.repeated_time_matches(
                        self._prev_last_ms, wall_ts - lap["start"] - lap.get("paused_s", 0.0), gap))
        self._waiting.append((lap, wall_ts + GT7_TIME_WINDOW_S, self._prev_last_ms, repeated))

    def waiting(self, lap, wall_ts):
        """Keep a closed lap pending through its actual publication deadline."""
        # The idle worker must not evict a compatible tie just before its next
        # packet arrives. Actual packets still expire changed/invalid values at
        # the publication deadline; the grace is bounded by the packet-gap rule.
        return any(item[0] is lap and wall_ts < item[1] + (
            gt7_telemetry.MAX_PACKET_GAP_S if item[3] else 0.0)
            for item in self._waiting)

    def update(self, pkt, wall_ts):
        for item in list(self._waiting):
            lap, deadline, before, repeated = item
            value = gt7_telemetry.reported_lap_time(
                pkt, before, deadline, wall_ts, lap["lap"] + 1, lap["car_id"], repeated)
            if value is not None:
                lap["gt7_time_s"] = value
                self._waiting.remove(item)
            elif wall_ts >= deadline:
                self._waiting.remove(item)
        self._prev_last_ms = pkt.last_ms


def replay_laps(path):
    """(header, laps, dropped): every lap the engine closes in one recording."""
    r = Recording(path)
    laps = _replay(r)[0]
    return r.header, laps, r.dropped


def brief_track(found):
    """A matched or named layout as {"id", "track", "layout", "reverse"}."""
    return {k: found[k] for k in ("id", "track", "layout", "reverse")}


def session_key(key, session):
    """The learned-assignment key of one GT7 session of the recording `key`."""
    return f"{key}#{session}"


def session_tracks(laps, tracks, key=None, pick=None):
    """The track of each GT7 session: the session's learned assignment, else the
    recording's, else the longest lap that matches. The event's picked layout id `pick`
    names a session unless its longest matching lap names another layout and the pick
    is not one of the close alternatives."""
    if tracks is None:
        return {}
    whole = tracks.assignment(key) if key else None
    picked = tracks.name(pick) if pick else None
    out = {}
    for session in sorted({lap["session"] for lap in laps}):
        assigned = (tracks.assignment(session_key(key, session)) if key else None) or whole
        info = tracks.name(assigned) if assigned else None
        if info:
            out[session] = brief_track(info)
            continue
        found, matched = None, None
        ranked = sorted((lap for lap in laps if lap["session"] == session and lap["points"]),
                        key=lambda lap: lap["distance_m"], reverse=True)
        for lap in ranked:
            m = tracks.match(lap["points"], lap["distance_m"])
            if m and "id" in m:
                found, matched = brief_track(m), m
                break
            found = found or m
        if picked and (matched is None or matched["id"] == picked["id"]
                       or picked["id"] in matched.get("alternatives", ())):
            found = brief_track(picked)
        out[session] = found
    return out


_TRUTHY = {"1", "true", "yes", "on"}


def record_default(environ):
    """The profile's TELEMETRY_RECORD default as injected by the CLI."""
    return str(environ.get("RACECAST_TELEMETRY_RECORD", "")).strip().lower() in _TRUTHY


class RecordControl:
    """The live recording switch plus the open writer. A valid `state_path`
    ({"active": bool}) wins over `default`; every set/toggle rewrites it. `on_open`
    goes to every writer the default factory opens."""

    def __init__(self, rec_dir, state_path, default, profile="", relay_version="dev",
                 writer_factory=None, on_open=None):
        self._lock = threading.Lock()
        self._state_path = state_path
        self._active = self._load(default)
        self._writer = None
        self._error = None
        self._state_error = None
        self._closed = False
        self.packet_stats = None   # callable: the relay's packet counters, for the meta records
        self._factory = writer_factory or (
            lambda: RecordingWriter(rec_dir, profile, relay_version, on_open=on_open,
                                    packet_stats=lambda: self.packet_stats() if self.packet_stats else None))

    def _load(self, default):
        try:
            with open(self._state_path, encoding="utf-8") as fh:
                v = json.load(fh).get("active")
            return v if isinstance(v, bool) else bool(default)
        except (OSError, ValueError, AttributeError):
            return bool(default)

    def _save(self):
        """Persist the switch atomically; a failure shows as `state_error` in status()
        and never stops the live switch."""
        tmp = None
        try:
            state_dir = os.path.dirname(self._state_path) or "."
            os.makedirs(state_dir, exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=state_dir, prefix="telemetry-record.", suffix=".tmp")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"active": self._active}, fh)
            os.replace(tmp, self._state_path)
            tmp = None
            self._state_error = None
        except OSError as e:
            if self._state_error is None:
                LOG.warning("could not save the telemetry recording switch: %s", e.strerror or e)
            self._state_error = _sanitize_error(e)
        finally:
            if tmp is not None:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass  # already gone

    def put(self, wall_ts, kind, plain):
        bad = None
        with self._lock:
            if self._closed or not self._active or self._error is not None:
                return
            if self._writer is None:
                try:
                    self._writer = self._factory()
                except Exception as e:  # noqa: BLE001  a bad writer must never reach the UDP loop
                    self._error = _sanitize_error(e)
                    return
            w = self._writer
            if w.error is not None:
                self._error = w.error
                bad = self._detach_writer()
        if bad is not None:
            bad.close()   # outside the lock: close() can block on its writer thread
            return
        w.put(wall_ts, kind, plain)

    def _detach_writer(self):
        """Pop the open writer so a slow close() runs outside `self._lock`."""
        w, self._writer = self._writer, None
        return w

    def set_active(self, on):
        with self._lock:
            self._active = bool(on)
            self._error = None
            w = self._detach_writer() if not self._active else None
            self._save()
            brief = self._brief()
        if w is not None:
            w.close()
        return brief

    def toggle(self):
        with self._lock:
            self._active = not self._active
            self._error = None
            w = self._detach_writer() if not self._active else None
            self._save()
            brief = self._brief()
        if w is not None:
            w.close()
        return brief

    def _brief(self):
        w = self._writer
        return {"active": self._active,
                "file": os.path.basename(w.path) if w is not None and w.path else None,
                "since": w.started if w is not None else None}

    def status(self, now=None):
        """now overrides the relay wall clock for elapsed_s (tests only)."""
        with self._lock:
            out = self._brief()
            w = self._writer
            out["bytes"] = w.bytes if w is not None else 0
            out["dropped"] = w.dropped if w is not None else 0
            out["error"] = self._error or (w.error if w is not None else None)
            out["state_error"] = self._state_error
            since = out["since"]
            out["elapsed_s"] = None if since is None else max(
                0.0, (time.time() if now is None else now) - since)
            return out

    def close(self):
        """Terminal: stop accepting packets for good (the relay is exiting). Unlike
        set_active(False), this never flips `active` or rewrites the state file, so
        the next relay start resumes recording if it was on."""
        with self._lock:
            self._closed = True
            w = self._detach_writer()
        if w is not None:
            w.close()
