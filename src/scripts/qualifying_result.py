"""The qualifying result of the last qualifying event: each entry's best lap across
the event's segments, kept per layout pick. The relay merges each segment's ranking in
while it runs in qualifying mode; the result outlives the qualifying event's stop and
the race event's fresh start, so the race can take its grid from the times on its
layout. A fresh qualifying event and the race event's stop clear it. A schedule without
stint labels gives every segment the same name, so its segments share one set of
times. With a segment plan (#1513) the result stores the plan it ranks with, and the
ranking follows its knockouts (quali_ranking). Stdlib only."""
import json
import math
import os
import tempfile
import time

import atomic_replace
import quali_plan
import quali_ranking

FILENAME = "qualifying-result.json"
MAX_QUALI = 200
MAX_ENTRY = 120
MAX_DRIVER = 32          # the longest driver name the invite ever took
MAX_LAP_MS = 3_600_000
MAX_SEGMENTS = 20
MAX_PICKS = 5
MAX_PAGE_ROWS = 3 * MAX_QUALI   # the rows of all result pages together
MAX_BYTES = 4_000_000   # the largest result without a plan, a driver per time, stays under 3.8 MB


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


def _driver(value):
    return isinstance(value, str) and _text(value) and len(value) <= MAX_DRIVER


def _rows(rows):
    """({entry: best ms or None}, {entry: driver}) of `rows`, or None when one is
    invalid or an entry repeats. A driver name is cut to MAX_DRIVER; a row without a
    usable name names none."""
    if not isinstance(rows, list) or len(rows) > MAX_QUALI:
        return None
    out, drivers = {}, {}
    for row in rows:
        if not isinstance(row, dict) or "best_ms" not in row:
            return None
        entry, ms = row.get("entry"), row["best_ms"]
        if not _text(entry) or not _lap(ms) or entry in out:
            return None
        out[entry] = ms
        name = row.get("driver")
        if isinstance(name, str) and _driver(name[:MAX_DRIVER].strip()):
            drivers[entry] = name[:MAX_DRIVER].strip()
    return out, drivers


def _set_at(value):
    return (type(value) is float or type(value) is int) and math.isfinite(value) and value >= 0


def _time(value):
    """A stored time -> (ms or None, wall time it was set or None, driver or None), or
    None when invalid. A time is stored as [ms, at, driver], [ms, at] without a driver,
    and as the bare ms from before #1513."""
    if isinstance(value, list):
        if len(value) in (2, 3) and value[0] is not None and _lap(value[0]) and _set_at(value[1]) \
                and (len(value) == 2 or _driver(value[2])):
            return value[0], value[1], value[2] if len(value) == 3 else None
        return None
    return (value, None, None) if _lap(value) else None


def _stored(ms, at, driver=None):
    if ms is None or at is None:
        return ms
    return [ms, at, driver] if driver else [ms, at]


def _pairs(segments):
    """{segment key: {entry: (ms, at)}}: the times without their drivers, as quali_ranking reads them."""
    return {k: {e: t[:2] for e, t in seg.items()} for k, seg in segments.items()}


def _segments(raw):
    """{segment key: {entry: (best ms or None, set at or None, driver or None)}} validated, or None."""
    if not isinstance(raw, dict) or len(raw) > MAX_SEGMENTS:
        return None
    out = {}
    for key, times in raw.items():
        if not (key == "" or _text(key)) or not isinstance(times, dict) or len(times) > MAX_QUALI:
            return None
        got = {e: _time(v) for e, v in times.items() if _text(e)}
        if len(got) != len(times) or None in got.values():
            return None
        out[key] = got
    return out


def _plan(raw):
    """A stored plan {segments: quali_ranking.snapshot, advanced: {label: [entries]},
    classes: {entry: class}} validated, or None; a plan from before the classes has none."""
    if not isinstance(raw, dict) or not isinstance(raw.get("segments"), list) \
            or not 1 <= len(raw["segments"]) <= MAX_SEGMENTS:
        return None
    seen, tops = set(), set()
    for seg in raw["segments"]:
        if not isinstance(seg, dict) or not _text(seg.get("label")) or quali_ranking.label_key(seg["label"]) in seen:
            return None
        if not (seg.get("class") == "" or _text(seg.get("class"))) or type(seg.get("error")) is not bool:
            return None
        rule = seg.get("entrants")
        if rule is None:
            pass
        elif isinstance(rule, dict) and set(rule) == {"group"}:
            if not _text(rule["group"]):
                return None
        elif isinstance(rule, dict) and set(rule) == {"top", "of"} and not seg["error"]:
            if type(rule["top"]) is not int or not 1 <= rule["top"] <= quali_plan.MAX_TOP \
                    or not isinstance(rule["of"], list) or not 1 <= len(rule["of"]) <= MAX_SEGMENTS \
                    or not all(_text(n) and quali_ranking.label_key(n) in seen for n in rule["of"]):
                return None
            tops.add(quali_ranking.label_key(seg["label"]))
        else:
            return None
        seen.add(quali_ranking.label_key(seg["label"]))
    advanced = _advanced(raw.get("advanced"), tops)
    if advanced is None:
        return None
    out = {"segments": raw["segments"], "advanced": advanced}
    if "classes" in raw:
        classes = raw["classes"]
        if not isinstance(classes, dict) or len(classes) > MAX_QUALI \
                or not all(_text(e) and _text(c) for e, c in classes.items()):
            return None
        out["classes"] = dict(classes)
    return out


def _advanced(raw, tops):
    """{label of an advance segment: [entries]} validated against the plan's `tops`, or None."""
    if not isinstance(raw, dict):
        return None
    out = {}
    for label, entries in raw.items():
        if not _text(label) or quali_ranking.label_key(label) not in tops or not isinstance(entries, list) \
                or len(entries) > MAX_QUALI or not all(_text(e) for e in entries) \
                or len(set(entries)) != len(entries):
            return None
        out[label] = list(entries)
    return out


def _merged(segments):
    """[{entry, best_ms, segment}] in ranking order: each entry's best over all segments."""
    best = {}
    for key, times in segments.items():
        for entry, (ms, at, _driver) in times.items():
            cur = best.get(entry)
            if cur is None or quali_ranking.tie_key(ms, at, "") < quali_ranking.tie_key(cur[0], cur[2], ""):
                best[entry] = (ms, (key or None) if ms is not None else None, at)
    order = sorted(best.items(), key=lambda kv: quali_ranking.tie_key(kv[1][0], kv[1][2], kv[0]))
    return [{"entry": e, "best_ms": ms, "segment": seg} for e, (ms, seg, _at) in order]


def write(path, pick_id, segment, rows, now=None, deleted=(), plan=None, advanced=None, classes=None,
          set_at=None):
    """Merge one segment's ranking `rows` into the result of layout `pick_id`. A row
    with a time replaces that entry's time in the segment; a row without one keeps a
    saved time unless the entry is in `deleted`; an entry the rows lack keeps what it
    had. A changed time is stamped with the moment it was set, `set_at` {entry: wall
    time}, else `now`; that moment breaks a tie. `plan`, the
    quali_plan segments, and `advanced` {label: [entries]}, Race Control's confirmed
    lists, replace the layout's stored plan; None drops it. `classes` {entry: class},
    the roster's, go with the plan for the entries with times. Other layouts keep their
    times; beyond MAX_PICKS the one written longest ago goes. True once written;
    Refused, writing nothing, when the pick, the segment, the plan or a row would not
    read back, or the result would outgrow its caps."""
    parsed = _rows(rows[:MAX_QUALI]) if isinstance(rows, list) else None
    if parsed is None:
        raise Refused("an entry or lap time would not read back")
    rows, drivers = parsed
    if not _text(pick_id):
        raise Refused("the layout id would not read back")
    if not (segment is None or _text(segment)):
        raise Refused(f"the segment name is not text of 1 to {MAX_ENTRY} characters")
    stored_plan = None
    if plan:
        stored_plan = _plan({"segments": quali_ranking.snapshot(plan), "advanced": {}})
        if stored_plan is None:
            raise Refused(f"the segment plan would not read back: at most {MAX_SEGMENTS} segments, "
                          f"labels, classes and groups of 1 to {MAX_ENTRY} characters")
        tops = {quali_ranking.label_key(s["label"]) for s in stored_plan["segments"]
                if s["entrants"] and "top" in s["entrants"]}
        stored_plan["advanced"] = _advanced(advanced or {}, tops)
        if stored_plan["advanced"] is None:
            raise Refused("an advance list names a segment without an advance rule or repeats an entry")
    now = time.time() if now is None else now
    saved = _load(path)
    picks = saved[3] if saved else {}
    plans = saved[4] if saved else {}
    segments = picks.pop(pick_id, {})
    picks[pick_id] = segments                  # the layout written last goes last
    plans.pop(pick_id, None)
    if stored_plan:
        plans[pick_id] = stored_plan
    while len(picks) > MAX_PICKS:
        plans.pop(next(iter(picks)), None)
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
            old = times.get(entry, (None, None, None))
            at = (set_at or {}).get(entry)
            at = round(at if _set_at(at) else now, 3)
            driver = None if ms is None else drivers.get(entry) or (old[2] if old[0] == ms else None)
            times[entry] = (old[0], old[1], driver) if old[0] == ms else (ms, None if ms is None else at, driver)
    if stored_plan and classes is not None:
        stored_plan["classes"] = {e: c for e, c in classes.items() if e in known and _text(c)}
    _save(path, pick_id, segment, now, picks, plans)
    return True


def set_advanced(path, pick_id, advanced):
    """Replace Race Control's confirmed advance lists {label: [entries]} of layout
    `pick_id`'s stored plan; times and the layout written last stay. True once
    written; Refused, writing nothing, without a stored plan or for a list the plan
    does not take."""
    saved = _load(path)
    if saved is None or pick_id not in saved[4]:
        raise Refused("the layout has no stored segment plan")
    last, segment, at, picks, plans = saved
    tops = {quali_ranking.label_key(s["label"]) for s in plans[pick_id]["segments"]
            if s["entrants"] and "top" in s["entrants"]}
    checked = _advanced(advanced, tops)
    if checked is None:
        raise Refused("an advance list names a segment without an advance rule or repeats an entry")
    plans[pick_id] = dict(plans[pick_id], advanced=checked)
    _save(path, last, segment, at, picks, plans)
    return True


def _save(path, pick_id, segment, at, picks, plans):
    doc = {"v": 1, "pick": pick_id, "segment": segment, "at": at,
           "picks": {p: {k: {e: _stored(*t) for e, t in seg.items()} for k, seg in segs.items()}
                     for p, segs in picks.items()}}
    if plans:
        doc["plans"] = plans
    data = json.dumps(doc).encode("utf-8")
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


def _load(path):
    """(pick written last, its segment, at, {pick: segments}, {pick: plan}) validated, or None."""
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
    raw = doc.get("plans", {})
    if not isinstance(raw, dict) or not set(raw) <= set(picks):
        return None
    plans = {pick: _plan(plan) for pick, plan in raw.items()}
    if None in plans.values():
        return None
    return doc["pick"], segment, at, picks, plans


def read(path, pick_id=None):
    """The validated result of layout `pick_id`, by default the layout written last:
    {v, pick, segment, at, segments, rows}. `rows` is [{entry, best_ms, segment}] in
    ranking order, each entry's best over the segments, `segment` the one it was driven
    in; the top `segment` is the one last written, None for another layout. With a
    stored plan the result also holds `plan` and `rows` follow quali_ranking.rank, each
    with its `stage`. None for a missing or invalid file or a layout without times."""
    saved = _load(path)
    if saved is None:
        return None
    last, segment, at, picks, plans = saved
    pick = last if pick_id is None else pick_id
    if pick not in picks:
        return None
    out = {"v": 1, "pick": pick, "segment": segment if pick == last else None, "at": at,
           "segments": {k: {e: t[0] for e, t in seg.items()} for k, seg in picks[pick].items()},
           "rows": _merged(picks[pick])}
    if pick in plans:
        out["plan"] = plans[pick]
        out["rows"] = quali_ranking.rank(plans[pick]["segments"], _pairs(picks[pick]), plans[pick]["advanced"],
                                         plans[pick].get("classes"))
    return out


def pages(path, pick_id):
    """The result pages of layout `pick_id` (quali_ranking.pages), one page of the
    merged ranking without a stored plan; [] without times. Beyond MAX_PAGE_ROWS rows
    the last segment and stage pages go, the result pages stay. Each row names the
    `driver` who set its time, None without a time or a stored name."""
    saved = _load(path)
    if saved is None or pick_id not in saved[3]:
        return []
    picks, plans = saved[3], saved[4]
    if pick_id in plans:
        out = quali_ranking.pages(plans[pick_id]["segments"], _pairs(picks[pick_id]), plans[pick_id]["advanced"],
                                  plans[pick_id].get("classes"))
    else:
        out = [quali_ranking.result_page(_merged(picks[pick_id]))]
    while sum(len(p["rows"]) for p in out) > MAX_PAGE_ROWS:
        extra = [i for i, p in enumerate(out) if p["kind"] != "result"]
        if not extra:
            break
        del out[extra[-1]]
    drivers = {}
    for times in picks[pick_id].values():
        for entry, (ms, _at, driver) in times.items():
            if ms is not None and driver:
                drivers.setdefault((entry, ms), driver)
    for page in out:
        for row in page["rows"]:
            row["driver"] = drivers.get((row["entry"], row["best_ms"]))
    return out


def times(path, pick_id):
    """{segment key: {entry: (best ms or None, wall time it was set or None)}} of
    layout `pick_id`, the tie data quali_ranking ranks with; {} without one."""
    saved = _load(path)
    if saved is None or pick_id not in saved[3]:
        return {}
    return _pairs(saved[3][pick_id])


def clear(path):
    try:
        atomic_replace.retry_windows_file_operation(lambda: os.remove(path))
    except FileNotFoundError:
        pass  # no result recorded
