"""The qualifying result of the last qualifying event: each entry's best lap in ranking
order, with the layout pick and the segment it was driven on. The relay writes it in
qualifying mode; it outlives the qualifying event's stop and the race event's fresh
start, so the race can take its grid from it. A fresh qualifying event and the race
event's stop clear it. Stdlib only."""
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


def _rows(rows):
    """The rows as [{entry, best_ms}], or None when one is invalid or an entry repeats."""
    if not isinstance(rows, list) or len(rows) > MAX_QUALI:
        return None
    out, seen = [], set()
    for row in rows:
        if not isinstance(row, dict) or "best_ms" not in row:
            return None
        entry, ms = row.get("entry"), row["best_ms"]
        if not _text(entry) or not _lap(ms) or entry in seen:
            return None
        seen.add(entry)
        out.append({"entry": entry, "best_ms": ms})
    return out


def write(path, pick_id, segment, rows, now=None):
    """Replace the result with the first MAX_QUALI `rows`; False, writing nothing,
    when the pick, the segment or a row would not read back."""
    rows = _rows(rows[:MAX_QUALI]) if isinstance(rows, list) else None
    if rows is None or not _text(pick_id) or not (segment is None or _text(segment)):
        return False
    doc = {"v": 1, "pick": pick_id, "segment": segment,
           "at": time.time() if now is None else now, "rows": rows}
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
    """The validated result {v, pick, segment, at, rows}, or None for a missing or
    invalid file."""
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
    rows = _rows(doc.get("rows"))
    if rows is None:
        return None
    return {"v": 1, "pick": doc["pick"], "segment": segment, "at": at, "rows": rows}


def clear(path):
    try:
        atomic_replace.retry_windows_file_operation(lambda: os.remove(path))
    except FileNotFoundError:
        pass  # no result recorded
