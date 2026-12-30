"""The race review (#1440): one self-contained HTML file per race recording for Race
Control, the stewards, the director and the producer, readable without the relay. An
event without a race recording gets the same page from its audit lines and, where the
relay recorded the driver's own car, that car's laps.

The page embeds the whole recording (every sample, timed lap and DC or red flag
event) and the event's lines of `driver-race-audit.jsonl`, packed as JSON with
delta-encoded samples, gzipped and base64-encoded; the browser unpacks it with
`DecompressionStream`. Nothing is sent anywhere: the file lands under
`runtime/<profile>/reviews/` and, when the producer set one, as a copy in a
machine-local folder kept in `runtime/<profile>/race-review.json`. Stdlib only.
"""
import base64
import datetime
import gzip
import html
import json
import math
import os
import re
import tempfile

import atomic_replace
import race_recording
import race_review_page

REVIEWS = "reviews"
SETTINGS = "race-review.json"
AUDIT = "driver-race-audit.jsonl"
RECORDING_RE = re.compile(r"race-recording-(\d{8}-\d{6})(-\d+)?\.sqlite\Z")
REVIEW_RE = re.compile(r"race-review-(\d{8}-\d{6})(-\d+|-event)?\.html\Z")
FORMAT = 1
MARK_SLACK_S = 60     # an event start writes its `new_event` line this close before its own record
T_SCALE = 1_000_000   # sample times go as microsecond steps
_LITERAL, _DELTA, _ABSENT, _STEP = 0, 1, 2, 3   # a column change: index * 4 + kind


# -- packing -------------------------------------------------------------------------
def _scaled(v, scale=1000):
    """v in 1/scale units as the page rounds it (JS Math.round), or None when v is no
    plain number or does not come back exactly from that integer."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    n = math.floor(v * scale + 0.5)
    return n if abs(n) < 2 ** 53 and n / scale == v else None


def _same(a, b):
    return type(a) is type(b) and a == b if not isinstance(a, (dict, list)) else \
        json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _row_keys(rows):
    """(entry, occurrence) per row, so a duplicated entry still pairs with its own row."""
    seen, keys = {}, []
    for r in rows:
        e = r.get("entry")
        mark = json.dumps(e)
        seen[mark] = seen.get(mark, 0) + 1
        keys.append((mark, seen[mark]))
    return keys


def _valid_rows(doc):
    rows = doc.get("rows")
    return isinstance(rows, list) and all(isinstance(r, dict) for r in rows)


def encode_samples(samples):
    """Samples [(t, doc)] as {cols, keys, t, frames}: each frame lists the sample-level
    changes against the previous sample and, per row, only the columns that changed;
    a number that changed goes as its difference in thousandths when that is exact."""
    cols, col_ix, keys, key_ix, times, frames = [], {}, [], {}, [], []
    prev_t = prev_head = prev_rows = None
    for t, doc in samples:
        n, p = _scaled(t, T_SCALE), _scaled(prev_t, T_SCALE)
        if n is not None and p is not None:
            times.append(n - p)
        else:
            times.append([t])
        prev_t = t
        if not isinstance(doc, dict) or not _valid_rows(doc):
            frames.append({"raw": doc})
            prev_head = prev_rows = None
            continue
        head = {k: v for k, v in doc.items() if k != "rows"}
        before = prev_head or {}
        changed = {k: v for k, v in head.items() if k not in before or not _same(before[k], v)}
        gone = [k for k in before if k not in head]
        frame = [[changed, gone] if changed or gone or prev_head is None else 0]
        old = prev_rows or {}
        rows = {}
        for key, row in zip(_row_keys(doc["rows"]), doc["rows"], strict=True):
            if key not in key_ix:
                key_ix[key] = len(keys)
                keys.append([json.loads(key[0]), key[1]])
            was = old.get(key, {})
            out = [key_ix[key]]
            for c in list(was) + [c for c in row if c not in was]:
                if c not in col_ix:
                    col_ix[c] = len(cols)
                    cols.append(c)
                if c not in row:
                    out.append(col_ix[c] * 4 + _ABSENT)
                    continue
                v = row[c]
                if c in was and _same(was[c], v):
                    continue
                a, b = (_scaled(was[c]) if c in was else None), _scaled(v)
                if type(v) is int and type(was.get(c)) is int and abs(v - was[c]) < 2 ** 53:
                    out += [col_ix[c] * 4 + _STEP, v - was[c]]
                elif a is not None and b is not None and type(v) is float:
                    out += [col_ix[c] * 4 + _DELTA, b - a]
                else:
                    out += [col_ix[c] * 4 + _LITERAL, v]
            frame.append(out)
            rows[key] = row
        frames.append(frame)
        prev_head, prev_rows = head, rows
    return {"cols": cols, "keys": keys, "t": times, "frames": frames}


def decode_samples(enc):
    """encode_samples reversed; the page runs the same steps in JS."""
    cols = enc["cols"]
    out, t, head, rows = [], None, None, None
    for dt, frame in zip(enc["t"], enc["frames"], strict=True):
        t = dt[0] if isinstance(dt, list) else (math.floor(t * T_SCALE + 0.5) + dt) / T_SCALE
        if isinstance(frame, dict):
            out.append((t, frame["raw"]))
            head = rows = None
            continue
        head = dict(head or {})
        if frame[0]:
            head.update(frame[0][0])
            for k in frame[0][1]:
                head.pop(k, None)
        old, rows, ordered = rows or {}, {}, []
        for item in frame[1:]:
            ref = item[0]
            row = dict(old.get(ref, {}))
            i = 1
            while i < len(item):
                c, kind = divmod(item[i], 4)
                name = cols[c]
                if kind == _ABSENT:
                    row.pop(name, None)
                    i += 1
                    continue
                v = item[i + 1]
                if kind == _DELTA:
                    v = (math.floor(row[name] * 1000 + 0.5) + v) / 1000
                elif kind == _STEP:
                    v = row[name] + v
                row[name] = v
                i += 2
            rows[ref] = row
            ordered.append(row)
        out.append((t, dict(head, rows=ordered)))
    return out


def pack(data):
    """data as gzipped JSON in base64, the page's embedded payload."""
    raw = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)).decode("ascii")


def unpack(text):
    return json.loads(gzip.decompress(base64.b64decode(text)).decode("utf-8"))


# -- the event's audit lines -----------------------------------------------------------
def _audit_records(path):
    out = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and isinstance(rec.get("ts"), (int, float)) \
                        and not isinstance(rec.get("ts"), bool):
                    out.append(rec)
    except OSError:
        pass  # no audit log yet
    return out


def audit_records(runtime):
    """The audit lines of the profile's runtime folder."""
    return _audit_records(os.path.join(runtime, AUDIT))


def event_start(records, known=None):
    """When the current event began: its `new_event` line, or `known` (the start this
    machine has on record) when the last line is older and so another event's."""
    mark = max((r["ts"] for r in records if r.get("action") == "new_event"), default=None)
    return mark if mark is not None and (known is None or known - mark < MARK_SLACK_S) else known


def _event_audit(records, start):
    """The lines of the event that began at `start`, up to the next `new_event`."""
    marks = [r["ts"] for r in records if r.get("action") == "new_event"]
    lo = max((t for t in marks if start - MARK_SLACK_S < t <= start), default=start)
    hi = min((t for t in marks if t > start), default=math.inf)
    return [r for r in records if lo <= r["ts"] < hi]


def _recordings(runtime):
    try:
        names = os.listdir(runtime)
    except OSError:
        return []
    return sorted((n for n in names if RECORDING_RE.match(n)), key=_stamp_order)


def _stamp_order(name):
    """A recording's or a review's stamp and number, the order of the files in time."""
    m = RECORDING_RE.match(name) or REVIEW_RE.match(name)
    return (m.group(1), int(m.group(2)[1:]) if (m.group(2) or "")[1:].isdigit() else 0)


def audit_window(data, records):
    """(from, to), both inclusive, of the audit lines that belong to this recording's event: from the last
    `new_event` at or before its first sample up to the next `new_event`. Without a
    `new_event` before it, only the lines inside its own time span."""
    times = [t for t, _d in data["samples"]] or [e.get("opened") for e in data["events"]]
    times = [t for t in times if isinstance(t, (int, float)) and not isinstance(t, bool)]
    if not times:
        return (math.inf, -math.inf)
    first, last = min(times), max(times)
    marks = sorted(r["ts"] for r in records if r.get("action") == "new_event")
    lo = max((t for t in marks if t <= first), default=None)
    nxt = min((t for t in marks if t > first), default=None)
    if lo is None:
        return (first, last if nxt is None else min(last, nxt))
    return (lo, math.inf if nxt is None else math.nextafter(nxt, -math.inf))


# -- the page --------------------------------------------------------------------------
def review_name(recording_path):
    m = RECORDING_RE.match(os.path.basename(recording_path))
    if not m:
        raise ValueError(f"not a race recording: {os.path.basename(recording_path)}")
    return "race-review-%s%s.html" % (m.group(1), m.group(2) or "")


def payload(recording_path, audit_path=None, title="", league="", made=None):
    """Everything the page shows, unpacked."""
    data = race_recording.read_recording(recording_path)
    records = _audit_records(audit_path or os.path.join(os.path.dirname(os.path.abspath(
        recording_path)), AUDIT))
    lo, hi = audit_window(data, records)
    meta = data["meta"]
    return {"format": FORMAT, "title": title, "league": league,
            "recording": os.path.basename(recording_path),
            "made": made if made is not None else datetime.datetime.now(datetime.timezone.utc).timestamp(),
            "started_by": meta.get("started_by"),
            "samples": encode_samples(data["samples"]),
            "events": data["events"], "laps": data["laps"],
            "race_starts": _race_starts(meta),
            "audit": [r for r in records if lo <= r["ts"] <= hi]}


def event_review_name(start):
    stamp = datetime.datetime.fromtimestamp(start, datetime.timezone.utc)
    return "race-review-%s-event.html" % stamp.strftime("%Y%m%d-%H%M%S")


def event_payload(runtime, start, sessions=None, title="", league="", made=None):
    """What the page shows for an event without a race recording: its audit lines and
    `sessions`, the driver's own laps (report_telemetry.session_laps)."""
    return {"format": FORMAT, "title": title, "league": league, "recording": None,
            "event": {"start": start},
            "made": made if made is not None else datetime.datetime.now(datetime.timezone.utc).timestamp(),
            "started_by": None, "samples": encode_samples([]), "events": [], "laps": [],
            "race_starts": None, "audit": _event_audit(audit_records(runtime), start),
            "own_laps": list(sessions or [])}


def _race_starts(meta):
    """The wall times the recording marked as race starts, or None for an older one."""
    try:
        starts = json.loads(meta.get("race_starts") or "null")
    except ValueError:
        return None
    if not isinstance(starts, list):
        return None
    return [t for t in starts if isinstance(t, (int, float)) and not isinstance(t, bool)]


def _recording_label(name):
    m = RECORDING_RE.match(name)
    if not m:
        return "Race recording"
    stamp = datetime.datetime.strptime(m.group(1), "%Y%m%d-%H%M%S")
    return "Race recording of " + stamp.strftime("%Y-%m-%d %H:%M") + " UTC"


def _event_label(start):
    stamp = datetime.datetime.fromtimestamp(start, datetime.timezone.utc)
    return "Event of " + stamp.strftime("%Y-%m-%d %H:%M") + " UTC"


def render(doc):
    heading = doc.get("title") or doc.get("league") or (
        _event_label(doc["event"]["start"]) if doc.get("event") else _recording_label(doc.get("recording") or ""))
    # The data first: base64 never holds the title marker, a title may hold the data marker.
    return (race_review_page.PAGE
            .replace("__DATA__", pack(doc))
            .replace("__TITLE__", html.escape(str(heading))))


# -- files -----------------------------------------------------------------------------
def reviews_dir(runtime):
    return os.path.join(runtime, REVIEWS)


def folder(runtime):
    """The machine-local copy folder of this profile, or ""."""
    try:
        with open(os.path.join(runtime, SETTINGS), encoding="utf-8") as fh:
            value = json.load(fh).get("folder")
    except (OSError, ValueError, AttributeError):
        return ""
    return value if isinstance(value, str) else ""


def set_folder(runtime, path):
    """Keep `path` as the copy folder ("" clears it); ValueError for a relative path.
    A folder that is missing now is kept: it may be a drive that is not mounted."""
    path = os.path.expanduser((path or "").strip())
    if path and not os.path.isabs(path):
        raise ValueError("the race review folder must be an absolute path")
    if any(ord(c) < 0x20 for c in path):
        raise ValueError("the race review folder contains a control character")
    os.makedirs(runtime, exist_ok=True)
    _write_text(os.path.join(runtime, SETTINGS), json.dumps({"folder": path}) + "\n", runtime)
    return path


def _write_text(path, text, where):
    fd, tmp = tempfile.mkstemp(prefix=".race-review-", suffix=".tmp", dir=where)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        atomic_replace.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass  # already gone
        raise


def write(runtime, recording_path, title="", league="", audit_path=None, made=None):
    """Write the review of `recording_path` under runtime/reviews/ and copy it into the
    profile's folder when one is set: {path, size, copy, warning}. OSError when the
    recording cannot be read or the runtime file not written; a failed copy is only a
    warning."""
    return _store(runtime, review_name(recording_path),
                  render(payload(recording_path, audit_path, title, league, made)))


def write_event(runtime, start, sessions=None, title="", league="", made=None):
    """Write the review of the event that began at `start` and has no race recording;
    the result and the copy as `write`."""
    return _store(runtime, event_review_name(start),
                  render(event_payload(runtime, start, sessions, title, league, made)))


def _store(runtime, name, page):
    out = reviews_dir(runtime)
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, name)
    _write_text(path, page, out)
    result = {"path": path, "size": os.path.getsize(path), "copy": None, "warning": ""}
    target = folder(runtime)
    if not target:
        return result
    if not os.path.isdir(target):
        result["warning"] = f"race review folder {target} is missing: the review stays at {path}"
        return result
    try:
        _write_text(os.path.join(target, name), page, target)
        result["copy"] = os.path.join(target, name)
    except OSError as e:
        result["warning"] = f"race review folder {target} is not writable ({e}): the review stays at {path}"
    return result


def listing(runtime):
    """{folder, folder_ok, items}: every recording with its review and every review
    without a recording, newest first; a review item has its name and size, and `event`
    marks the review of an event that had no recording."""
    try:
        reviews = {n for n in os.listdir(reviews_dir(runtime)) if REVIEW_RE.match(n)}
    except OSError:
        reviews = set()
    items = []
    for name in _recordings(runtime):
        review = review_name(name)
        items.append({"recording": name, "review": review if review in reviews else None})
        reviews.discard(review)
    for n in sorted(reviews):
        item = {"recording": None, "review": n}
        if REVIEW_RE.match(n).group(2) == "-event":
            item["event"] = True
        items.append(item)
    items.sort(key=lambda i: _stamp_order(i["recording"] or i["review"]), reverse=True)
    for item in items:
        if item["review"]:
            try:
                st = os.stat(os.path.join(reviews_dir(runtime), item["review"]))
                item.update(size=st.st_size, made=st.st_mtime)
            except OSError:
                item["review"] = None
    target = folder(runtime)
    return {"folder": target, "folder_ok": bool(target) and os.path.isdir(target), "items": items}


def review_path(runtime, name):
    """The review file `name` in runtime/reviews/, or None: only a listed file name."""
    if not isinstance(name, str) or not REVIEW_RE.match(name):
        return None
    try:
        listed = next((n for n in os.listdir(reviews_dir(runtime)) if n == name), None)
    except OSError:
        return None
    return None if listed is None else os.path.join(reviews_dir(runtime), listed)
