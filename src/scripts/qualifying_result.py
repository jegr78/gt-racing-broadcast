"""The qualifying result of the last qualifying event: each entry's best lap across
the event's segments, kept per layout pick. The relay merges each segment's ranking in
while it runs in qualifying mode; the result outlives the qualifying event's stop and
the race event's fresh start, so the race can take its grid from the times on its
layout. A fresh qualifying event and the race event's stop clear it. A schedule without
stint labels gives every segment the same name, so its segments share one set of
times. Stdlib only."""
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
MAX_PICKS = 5
MAX_BYTES = 4_000_000   # the largest result in plain ASCII stays under 3 MB


class Refused(ValueError):
    """`write` stored nothing; the message names why."""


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
    """Merge one segment's ranking `rows` into the result of layout `pick_id`. A row
    with a time replaces that entry's time in the segment; a row without one keeps a
    saved time unless the entry is in `deleted`; an entry the rows lack keeps what it
    had. Other layouts keep their times; beyond MAX_PICKS the one written longest ago
    goes. True once written; Refused, writing nothing, when the pick, the segment or a
    row would not read back, or the result would outgrow its caps."""
    rows = _rows(rows[:MAX_QUALI]) if isinstance(rows, list) else None
    if rows is None:
        raise Refused("an entry or lap time would not read back")
    if not _text(pick_id):
        raise Refused("the layout id would not read back")
    if not (segment is None or _text(segment)):
        raise Refused(f"the segment name is not text of 1 to {MAX_ENTRY} characters")
    saved = _load(path)
    picks = saved[3] if saved else {}
    segments = picks.pop(pick_id, {})
    picks[pick_id] = segments                  # the layout written last goes last
    while len(picks) > MAX_PICKS:
        picks.pop(next(iter(picks)))
    key = _segment(segment)
    if key not in segments and len(segments) >= MAX_SEGMENTS:
        raise Refused(f"the layout already holds {MAX_SEGMENTS} segments")
    times = segments.setdefault(key, {})
    known = {e for t in segments.values() for e in t}
    for entry, ms in rows.items():
        if entry not in known and len(known) >= MAX_QUALI:
            continue
        known.add(entry)
        if ms is not None or entry in deleted or entry not in times:
            times[entry] = ms
    data = json.dumps({"v": 1, "pick": pick_id, "segment": segment,
                       "at": time.time() if now is None else now, "picks": picks}).encode("utf-8")
    if len(data) > MAX_BYTES:
        raise Refused(f"the result would be over {MAX_BYTES} bytes")
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".qualifying-result-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        atomic_replace.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return True


def _load(path):
    """(pick written last, its segment, at, {pick: segments}) validated, or None."""
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return None
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return _checked(doc)
    except (OSError, ValueError, RecursionError, OverflowError):
        return None


def _checked(doc):
    if not isinstance(doc, dict) or doc.get("v") != 1 or not _text(doc.get("pick")):
        return None
    segment, at = doc.get("segment"), doc.get("at")
    if not (segment is None or _text(segment)):
        return None
    if not (type(at) is float or type(at) is int) or not math.isfinite(at):
        return None
    raw = doc.get("picks")
    if not isinstance(raw, dict) or len(raw) > MAX_PICKS or doc["pick"] not in raw:
        return None
    picks = {}
    for pick, segments in raw.items():
        segments = _segments(segments) if _text(pick) else None
        if segments is None or len(_merged(segments)) > MAX_QUALI:
            return None
        picks[pick] = segments
    return doc["pick"], segment, at, picks


def read(path, pick_id=None):
    """The validated result of layout `pick_id`, by default the layout written last:
    {v, pick, segment, at, segments, rows}. `rows` is [{entry, best_ms, segment}] in
    ranking order, each entry's best over the segments, `segment` the one it was driven
    in; the top `segment` is the one last written, None for another layout. None for a
    missing or invalid file or a layout without times."""
    saved = _load(path)
    if saved is None:
        return None
    last, segment, at, picks = saved
    pick = last if pick_id is None else pick_id
    if pick not in picks:
        return None
    return {"v": 1, "pick": pick, "segment": segment if pick == last else None, "at": at,
            "segments": picks[pick], "rows": _merged(picks[pick])}


def clear(path):
    try:
        atomic_replace.retry_windows_file_operation(lambda: os.remove(path))
    except FileNotFoundError:
        pass  # no result recorded
