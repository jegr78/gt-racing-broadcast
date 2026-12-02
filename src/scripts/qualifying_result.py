"""The qualifying result of the last qualifying event: each entry's best lap across
the event's segments, with the layout pick. The relay merges each segment's ranking in
while it runs in qualifying mode; the result outlives the qualifying event's stop and
the race event's fresh start, so the race can take its grid from it. A fresh
qualifying event and the race event's stop clear it. Stdlib only."""
import json
import math
import os
import tempfile
import time

import atomic_replace

FILENAME = "qualifying-result.json"
MAX_QUALI = 200
MAX_ENTRY = 120
MAX_LAP_MS = 3_600_000
MAX_SEGMENTS = 20


def path_in(runtime_dir):
    return os.path.join(runtime_dir, FILENAME)


def _text(value):
    if not isinstance(value, str) or not value or len(value) > MAX_ENTRY:
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _lap(ms):
    return ms is None or (type(ms) is int and 0 < ms < MAX_LAP_MS)


def _segment(value):
    """The stored key of a segment: its name, "" for none."""
    return value if isinstance(value, str) else ""


def _rows(rows):
    """{entry: best ms or None} of `rows`, or None when one is invalid or an entry repeats."""
    if not isinstance(rows, list) or len(rows) > MAX_QUALI:
        return None
    out = {}
    for row in rows:
        if not isinstance(row, dict) or "best_ms" not in row:
            return None
        entry, ms = row.get("entry"), row["best_ms"]
        if not _text(entry) or not _lap(ms) or entry in out:
            return None
        out[entry] = ms
    return out


def _segments(raw):
    """{segment key: {entry: best ms or None}} validated, or None."""
    if not isinstance(raw, dict) or len(raw) > MAX_SEGMENTS:
        return None
    out = {}
    for key, times in raw.items():
        if not (key == "" or _text(key)) or not isinstance(times, dict) or len(times) > MAX_QUALI:
            return None
        if not all(_text(e) and _lap(ms) for e, ms in times.items()):
            return None
        out[key] = dict(times)
    return out


def _merged(segments):
    """[{entry, best_ms, segment}] in ranking order: each entry's best over all segments."""
    best = {}
    for key, times in segments.items():
        for entry, ms in times.items():
            cur = best.get(entry)
            if cur is None or (ms is not None and (cur[0] is None or ms < cur[0])):
                best[entry] = (ms, (key or None) if ms is not None else None)
    order = sorted(best.items(), key=lambda kv: (kv[1][0] is None, kv[1][0] or 0, kv[0]))
    return [{"entry": e, "best_ms": ms, "segment": seg} for e, (ms, seg) in order]


def write(path, pick_id, segment, rows, now=None, deleted=()):
    """Merge one segment's ranking `rows` into the result. A row with a time replaces
    that entry's time in the segment; a row without one keeps a saved time unless the
    entry is in `deleted`; an entry the rows lack keeps what it had. A result of another
    pick starts over. False, writing nothing, when the pick, the segment or a row would
    not read back."""
    rows = _rows(rows[:MAX_QUALI]) if isinstance(rows, list) else None
    if rows is None or not _text(pick_id) or not (segment is None or _text(segment)):
        return False
    saved = read(path)
    segments = saved["segments"] if saved and saved["pick"] == pick_id else {}
    key = _segment(segment)
    if key not in segments and len(segments) >= MAX_SEGMENTS:
        return False
    times = segments.setdefault(key, {})
    known = {e for t in segments.values() for e in t}
    for entry, ms in rows.items():
        if entry not in known and len(known) >= MAX_QUALI:
            continue
        known.add(entry)
        if ms is not None or entry in deleted or entry not in times:
            times[entry] = ms
    doc = {"v": 1, "pick": pick_id, "segment": segment,
           "at": time.time() if now is None else now, "segments": segments}
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".qualifying-result-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        atomic_replace.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return True


def read(path):
    """The validated result {v, pick, segment, at, segments, rows}: `rows` is
    [{entry, best_ms, segment}] in ranking order, each entry's best over the segments,
    `segment` the one it was driven in. None for a missing or invalid file."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("v") != 1 or not _text(doc.get("pick")):
        return None
    segment, at = doc.get("segment"), doc.get("at")
    if not (segment is None or _text(segment)):
        return None
    if not isinstance(at, (int, float)) or isinstance(at, bool) or not math.isfinite(at):
        return None
    segments = _segments(doc.get("segments"))
    if segments is None:
        return None
    rows = _merged(segments)
    if len(rows) > MAX_QUALI:
        return None
    return {"v": 1, "pick": doc["pick"], "segment": segment, "at": at,
            "segments": segments, "rows": rows}


def clear(path):
    try:
        atomic_replace.retry_windows_file_operation(lambda: os.remove(path))
    except FileNotFoundError:
        pass  # no result recorded
