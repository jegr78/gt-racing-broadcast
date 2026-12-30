"""The relay's live race from driver telemetry (#1112): settings, the picked layout's
line and one `race_distance.Race`, behind a lock.

Event settings live in `runtime/<profile>/driver-race.json`: `formation` (default
on), `finish_mode` (`laps` or `time`) and `lap_count`. In endurance each stint has
its count in the Schedule's `Laps` cell and the race finishes by the last row's; the
relay passes the stint count and that count whatever row is on air (`set_stints`),
again whenever one changes. `lap_count` is the fallback for an empty last row. A changed layout pick starts a new race,
because distances along another line mean nothing.

Race Control actions (#1113): red flag, restart mode and release, rejoin marks,
corrections (an estimate set for a car that still sends is one, its held gap, #1439),
change overrides with their anchor, early box exit marks, estimates for quiet cars (in
memory only), retirements, driver names for entries without a sender and class lap counts.
Corrections, held gaps, early box exit marks and the early cars Race Control passed over,
rejoin marks, retirements, driver names and class lap counts persist in
`driver-race-actions.json` next to the settings and come back after a relay
restart; every action appends a line with identity and time to
`driver-race-audit.jsonl`. A red flag's crash (#1398) persists there too, with its
track: the restart grid, the restart point Race Control picks from the recording and
its hand order. A grid row's DC flag counts only a disconnect Race Control confirmed
before the press. A press after the restart began opens a question in memory, answered
once with a new crash or the same restart again. Before the race counts, the viewer
rows follow the starting grid (#1416): the qualifying result of the race's layout,
then the other roster entries. Race Control's GO countdowns (#1436, `go_countdown`)
persist there as `countdown` and end with a race reset or a new event. The red flag restart default is a
league rule and lives in the profile (`profiles/<name>/driver-race.json`, `restart`: `keep` or
`neutralise`; `last_lap_s`: how long the OBS tower shows a new lap), so it travels
with a profile export. Stdlib only.
"""
import collections
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import tempfile
import threading
import time

import atomic_replace
import driver_invite
import go_countdown
import quali_plan
import quali_ranking
import qualifying_result
import race_distance
import race_recording
import tyre_sets

FILENAME = "driver-race.json"
ACTIONS = "driver-race-actions.json"
AUDIT = "driver-race-audit.jsonl"
RESTART_MODES = ("keep", "neutralise")
KEEP_HISTORY_EVERY_S = 10.0    # how often the kept counting state takes a new distance history
LAST_LAP_S = 5                 # how long the OBS tower shows a car's new lap time
LAST_LAP_S_RANGE = (1, 30)
MAX_REASON = 200
MAX_ENTRY = 120
MAX_CORRECTION_M = 100_000.0
MAX_PIT_CORRECTION = 50
MAX_ESTIMATE_S = 3600.0
MAX_DC_EARLIER_S = 120.0   # how far back Race Control may date a DC by hand
DEFAULTS = {"formation": True, "finish_mode": "laps", "lap_count": None, "delay_s": 0,
            "public_delay_s": 30, "visible": False, "show_compound": True, "show_fuel": True, "class_laps": {}}
COMPOUNDS = tyre_sets.CODES
MAX_DELAY_S = 120
AUDIENCE_DELAY = {"live": None, "tower": "delay_s", "public": "public_delay_s"}
BROADCAST_BUFFER_S = 5.0   # margin above the measured broadcast latency, an assumption


def public_delay_floor(tower_s, floor_s, public_s, buffer_s=BROADCAST_BUFFER_S):
    """The smallest public delay that keeps the public timing behind the league's
    broadcast: the tower's delay, the broadcast's measured latency and a buffer, and
    whether `public_s` is below it. None without both delays. Pure."""
    if tower_s is None or floor_s is None:
        return None
    min_s = round(tower_s + floor_s + buffer_s, 1)
    return {"floor_s": round(floor_s, 1), "min_s": min_s, "buffer_s": buffer_s,
            "warn": public_s < min_s}
GLIDE_RATE = 0.25           # seconds of tower delay per second: replay at 75 %, run at 125 %
GLIDE_MAX_S = 30.0
GLIDE_JUMP_S = GLIDE_RATE * GLIDE_MAX_S
COUNTING = ("racing", "final_lap", "finishing")
GRID_STATES = ("waiting", "no_line")   # the race has not started counting: the starting grid shows
FASTEST = "driver-race-fastest.json"
SNAPSHOT_EVERY_S = 0.5
MAX_LAP_MS = 3_600_000
MAX_QUALI = 200             # qualifying corrections kept
MAX_CLASS = 24              # the roster caps a class name
MAX_CLASSES = 64            # classes with a stored lap count or fastest lap
LINE_POINTS = 600
MAX_LAPS = 999
LINE_RETRY_S = 10.0       # a pick without a downloaded line is looked up again this often
PICK_SLACK_S = 1.5        # a restart point takes the recorded sample at most this far away
MAX_ORDER = 200


def path_in(runtime_dir):
    return os.path.join(runtime_dir, FILENAME)


def read_settings(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    out = dict(DEFAULTS, class_laps={})
    for key, value in doc.items():
        try:
            out.update(validate({key: value}))
        except ValueError:
            pass  # a hand-edited bad value keeps its default, the others stay
    return out


def validate(changes):
    """The recognised, checked settings of `changes`; ValueError on a bad value."""
    out = {}
    if "formation" in changes:
        if not isinstance(changes["formation"], bool):
            raise ValueError("formation is true or false")
        out["formation"] = changes["formation"]
    if "finish_mode" in changes:
        if changes["finish_mode"] not in ("laps", "time"):
            raise ValueError("finish_mode is laps or time")
        out["finish_mode"] = changes["finish_mode"]
    for key in ("show_compound", "show_fuel"):
        if key in changes:
            if not isinstance(changes[key], bool):
                raise ValueError(f"{key} is true or false")
            out[key] = changes[key]
    if "visible" in changes:
        if not isinstance(changes["visible"], bool):
            raise ValueError("visible is true or false")
        out["visible"] = changes["visible"]
    for key in ("delay_s", "public_delay_s"):
        if key in changes:
            n = changes[key]
            if type(n) is not int or not 0 <= n <= MAX_DELAY_S:
                raise ValueError(f"{key} is 0 to {MAX_DELAY_S} seconds")
            out[key] = n
    if "lap_count" in changes:
        n = changes["lap_count"]
        if n is not None and (type(n) is not int or not 1 <= n <= MAX_LAPS):
            raise ValueError(f"lap_count is 1 to {MAX_LAPS}, or none")
        out["lap_count"] = n
    if "class_laps" in changes:
        raw = changes["class_laps"]
        if not isinstance(raw, dict) or len(raw) > MAX_CLASSES:
            raise ValueError("class_laps is {class: lap count or null}")
        for cls, n in raw.items():
            if not _text(cls, MAX_CLASS) or (n is not None and (type(n) is not int or not 1 <= n <= MAX_LAPS)):
                raise ValueError(f"class_laps is {{class: 1 to {MAX_LAPS}, or null}}")
        out["class_laps"] = dict(raw)
    return out


def _write_json(path, doc):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".driver-race-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        atomic_replace.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return {}
    return doc if isinstance(doc, dict) else {}


def write_settings(path, changes):
    """Merge `changes` in; `class_laps` changes one class at a time, null clears it."""
    current = read_settings(path)
    checked = validate(changes)
    if "class_laps" in checked:
        merged = dict(current["class_laps"])
        for cls, n in checked.pop("class_laps").items():
            if n is None:
                merged.pop(cls, None)
            else:
                merged[cls] = n
        if len(merged) > MAX_CLASSES:
            raise ValueError(f"at most {MAX_CLASSES} classes carry a lap count")
        current["class_laps"] = merged
    current.update(checked)
    _write_json(path, current)
    return current


def _lap_seconds(n):
    return type(n) is int and LAST_LAP_S_RANGE[0] <= n <= LAST_LAP_S_RANGE[1]


def read_league(path):
    """The league's red flag restart default and how long the tower shows a new lap;
    the defaults when unset or unreadable."""
    doc = _read_json(path) if path else {}
    restart, seconds = doc.get("restart"), doc.get("last_lap_s")
    return {"restart": restart if restart in RESTART_MODES else "keep",
            "last_lap_s": seconds if _lap_seconds(seconds) else LAST_LAP_S}


def validate_league(changes):
    """The league keys of `changes` (`restart`, `last_lap_s`); ValueError on a bad value."""
    out = {k: changes[k] for k in ("restart", "last_lap_s") if k in changes}
    if "restart" in out and out["restart"] not in RESTART_MODES:
        raise ValueError("restart is keep or neutralise")
    if "last_lap_s" in out and not _lap_seconds(out["last_lap_s"]):
        raise ValueError("last_lap_s is %d to %d seconds" % LAST_LAP_S_RANGE)
    return out


def write_league(path, changes):
    """Change `restart` and/or `last_lap_s`; ValueError on a bad or missing value."""
    changes = validate_league(changes)
    if not changes:
        raise ValueError("nothing to change")
    doc = _read_json(path)
    doc.update(changes)
    _write_json(path, doc)
    return read_league(path)


def audit_path_for(settings_path):
    return os.path.join(os.path.dirname(os.path.abspath(settings_path)), AUDIT)


def _actions_path_for(settings_path):
    return os.path.join(os.path.dirname(os.path.abspath(settings_path)), ACTIONS)


def _last_audited(path):
    """{ts, who, action} of the audit log's last line, or None."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 4096))
            lines = fh.read().decode("utf-8", "replace").splitlines()
        record = json.loads(lines[-1]) if lines else None
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or not {"ts", "who", "action"} <= record.keys():
        return None
    return {k: record[k] for k in ("ts", "who", "action")}


def append_audit(runtime_dir, who, action, now=None, **fields):
    """Audit an action taken while no relay runs (best-effort)."""
    record = dict({"ts": time.time() if now is None else now, "who": str(who)[:80], "action": action}, **fields)
    try:
        with open(os.path.join(runtime_dir, AUDIT), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the audit log never blocks an event start


def clear_actions(runtime_dir):
    """A fresh event: drop every action (corrections, rejoin marks, retirements, driver
    names, tyre compounds, qualifying corrections) and the fastest lap; the audit log stays."""
    for name in (ACTIONS, FASTEST):
        path = os.path.join(runtime_dir, name)
        try:
            atomic_replace.retry_windows_file_operation(lambda p=path: os.remove(p))
        except FileNotFoundError:
            pass  # nothing recorded


def _text(value, most, empty=False):
    """A stored string of at most `most` characters that encodes as UTF-8."""
    if not isinstance(value, str) or len(value) > most or not (value or empty):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _saved_lap(doc):
    """{entry, driver, ms} of a stored lap, or None when any part is invalid."""
    if not isinstance(doc, dict):
        return None
    entry, driver, ms = doc.get("entry"), doc.get("driver"), doc.get("ms")
    if _text(entry, MAX_ENTRY) and _text(driver, MAX_ENTRY) and type(ms) is int and ms > 0 \
            and _valid_name(driver, rule=driver_invite.KNOWN_NAME):
        return {"entry": entry, "driver": driver, "ms": ms}
    return None


def _saved_fastest(doc, track):
    """The fastest lap of this track layout in the fastest-lap file's `doc`, or None."""
    return _saved_lap(doc) if doc.get("track") == track else None


def _saved_fastest_by_class(doc, track):
    """The fastest lap of each class on this track layout in the fastest-lap file's `doc`."""
    saved = doc.get("by_class") if doc.get("track") == track else None
    out = {}
    for cls, item in (saved.items() if isinstance(saved, dict) else ()):
        lap = _saved_lap(item)
        if lap and _text(cls, MAX_CLASS, empty=True) and len(out) < MAX_CLASSES:
            out[cls] = lap
    return out


# The relay's ASSET_KEY_RE, capped: a brand key names a logo file, never a path.
BRAND_KEY_RE = re.compile(r"[a-z0-9-]{1,64}")


def _brand(info):
    """(key, name) of a roster entry's brand; a key outside the asset-key charset is ""."""
    key = info.get("brandKey")
    key = key if isinstance(key, str) and BRAND_KEY_RE.fullmatch(key) else ""
    name = info.get("brandName")
    return key, name[:MAX_ENTRY] if isinstance(name, str) else ""


def _best_lap(best, fastest, entry):
    """A car's best counted lap; a fastest lap Race Control set by hand counts as its own."""
    own = best.get(entry)
    if fastest and fastest["entry"] == entry and (own is None or fastest["ms"] < own):
        own = fastest["ms"]
    return own


def _viewer_entry(row, roster):
    info = roster.get(row["entry"]) or {}
    brand, brand_name = _brand(info)
    return {"entry": row["entry"], "number": info.get("number") or "",
            "driver": row["driver"], "team": info.get("cupTeam") or "",
            "color": info.get("bgColor") or "", "text_color": info.get("textColor") or "",
            "brand": brand, "brand_name": brand_name}


def crew_view(snap):
    """The dashboard payload for the overlay pages and the cockpit: the snapshot
    without the result pages, which reach a page only through the Director's switch."""
    if not snap:
        return {"v": 1, "entries": []}
    return {k: v for k, v in snap.items() if k != "result_pages"}


def public_brands(view, has_logo):
    """A copy of the public view whose rows name a brand only when `has_logo(key)`:
    a viewer's page asks for every named logo, and a missing one again later."""
    def rows(items):
        return [r if not r.get("brand") or has_logo(r["brand"]) else dict(r, brand="") for r in items or ()]
    out = dict(view)
    for key in ("entries", "qualifying"):
        if key in out:
            out[key] = rows(out[key])
    if "result_pages" in out:
        out["result_pages"] = [dict(p, rows=rows(p.get("rows"))) for p in out["result_pages"] or ()]
    return out


def with_brands(standings, roster):
    """A copy of `standings` whose entries carry their roster brand, number and colours, for the desks."""
    def one(e):
        info = roster.get(e.get("entry")) or {}
        brand, name = _brand(info)
        return dict(e, brand=brand, brand_name=name, number=info.get("number") or "",
                    color=info.get("bgColor") or "", text_color=info.get("textColor") or "")
    return dict(standings, entries=[one(e) for e in standings.get("entries") or ()])


_PUBLIC_TOP = ("v", "mode", "stint", "remaining", "remaining_running", "delay_s", "track_name", "state",
               "red_flag", "lap", "grid")
_CLASS_ROW = ("class", "class_pos", "class_gap_s", "class_interval_s", "class_lapped")
_PUBLIC_ROW = ("pos", "entry", "number", "driver", "team", "color", "text_color", "laps",
               "stint_laps", "gap_s", "interval_s", "lapped", "status", "pit_stops",
               "last_lap_ms", "finished", "best_ms", "gap_ms", "interval_ms", "class_gap_ms",
               "class_interval_ms", "compound", "fuel_l", "brand", "brand_name", "class_color",
               "quali_ms") + _CLASS_ROW
_PUBLIC_LAP = ("entry", "driver", "team", "ms")
_PUBLIC_RESULT_ROW = ("pos", "entry", "number", "driver", "team", "color", "text_color", "brand", "brand_name",
                      "best_ms", "gap_ms", "class", "class_color")
QUIET_STATUSES = ("no_sender", "no_data", "est", "dc", "retired")     # their last GT7 position is old
_RED_FLAG_HIDDEN = ("gap_s", "interval_s", "last_lap_ms", "best_lap_ms", "quali_ms", "fuel_l", "compound", "x", "z",
                    "class_gap_s", "class_interval_s", "class_lapped")


# The pages' own colour rule: a hex colour, rgb/rgba numbers or a colour name.
CLASS_COLOR_RE = re.compile(r"#[0-9a-fA-F]{3,8}|rgba?\([0-9., ]{1,40}\)|[a-zA-Z]{3,20}")


def _class_colors(roster):
    """Each class's colour: the first valid one set for it in roster order, else ""."""
    out = {}
    for info in roster.values():
        if isinstance(info, dict) and not out.get(info.get("carClass") or ""):
            color = info.get("classColor")
            out[info.get("carClass") or ""] = color if isinstance(color, str) and CLASS_COLOR_RE.fullmatch(color) else ""
    return out


def public_view(snap):
    """The public live timing page's data (#1128): a dashboard snapshot cut to an
    allowlist. The display switches hide compound and fuel on OBS only. The qualifying
    result pages come only while the snapshot says the Director shows them."""
    if not snap:
        return {"v": 1, "mode": "race", "entries": []}

    def rows(items):
        return [{k: r[k] for k in _PUBLIC_ROW if k in r} for r in items or ()]
    out = {k: snap[k] for k in _PUBLIC_TOP if k in snap}
    multi = snap.get("multi_lobby") is True      # its lap counts come from the stint lobbies, a crew matter
    if multi and isinstance(snap.get("lap"), dict):
        out["lap"] = {"leader": snap["lap"].get("leader")}
    fl = snap.get("fastest")
    if fl:
        out["fastest"] = {k: fl.get(k) for k in _PUBLIC_LAP}
    elif "fastest" in snap:
        out["fastest"] = None
    if snap.get("classes"):
        out["classes"] = [{"name": c.get("name"), "color": c.get("color"), "lap": c.get("lap"),
                           **({} if multi else {"laps": c.get("laps")}),
                           "fastest": {k: c["fastest"].get(k) for k in _PUBLIC_LAP} if c.get("fastest") else None}
                          for c in snap["classes"]]
    if "qualifying" in snap:
        out["qualifying"] = rows(snap["qualifying"])
        if snap.get("result_shown") and snap.get("result_pages"):
            out["result_pages"] = [{"title": p["title"], "kind": p["kind"],
                                    "rows": [{k: r[k] for k in _PUBLIC_RESULT_ROW if k in r} for r in p["rows"]]}
                                   for p in snap["result_pages"]]
    else:
        out["entries"] = rows(snap.get("entries"))
    return out


def qualifying(connections, segment, roster, min_ms=0, overrides=None, seen=None, laps=None, now=0.0,
               known=None, in_area=None):
    """Rank the running segment's entries by GT7 best lap: [{pos, entry, number,
    driver, team, color, text_color, best_ms, gap_ms, interval_ms, last_lap_ms}];
    entries without a lap last. Only live senders count, and a lap under `min_ms`
    (faster than the line allows) is ignored. `laps` {entry: {best, last, ts}} are
    the laps Race Control added: the best counts with GT7's, the last is the last lap
    while it is newer than GT7's. `overrides` {entry: ms or None} are Race Control's
    corrections: a set time replaces the best lap, None deletes it. `seen` {entry:
    (best ms, name, last ms, wall time GT7's last lap changed)} carries earlier calls
    and is updated in place at wall time `now`, so a lap stays after its sender goes
    quiet or GT7 starts a new session. `known` {entry: (last ms, changed at)} is what
    `seen` held before a relay restart: a sender's first lap dates from it, or from
    after the restart's last known moment when GT7's last lap changed meanwhile. Each row's
    `x`/`z` is its newest live sample's place, None off the line's area (`in_area`, by
    default any finite place)."""
    best = seen if seen is not None else {}

    def lap(ms):
        return ms if type(ms) is int and max(0, min_ms) < ms < MAX_LAP_MS else None
    place = {}
    in_area = in_area or race_distance.Race(None).in_area
    for c in connections:
        if not c.get("live", True):
            continue
        if segment is not None and c.get("segment") not in (segment, None):
            continue
        latest = c.get("latest")
        if latest and in_area(latest.get("x"), latest.get("z")):
            t = latest.get("t") if race_distance.Race._finite(latest.get("t")) else float("-inf")
            if t >= place.get(c["entry"], (None, None, float("-inf")))[2]:
                place[c["entry"]] = (latest["x"], latest["z"], t)
        cur = best.get(c["entry"])
        if cur is None and len(best) >= MAX_QUALI:
            continue
        if not latest:
            if cur is None:
                best[c["entry"]] = (None, c.get("name") or "", None, None)   # no sample yet
            continue
        ms, last = lap(latest.get("best_ms")), lap(latest.get("last_ms"))
        if cur is None or cur[3] is None:
            cur = (ms, c.get("name") or "", last, _first_at(c["entry"], last, known, laps))
        elif ms is not None and (cur[0] is None or ms < cur[0]):
            cur = (ms, c.get("name") or "", cur[2], cur[3])
        if last is not None and last != cur[2]:
            cur = (cur[0], cur[1], last, now)
        best[c["entry"]] = cur
    ranked = {e: (lap(ms), name, lap(last), at or 0.0) for e, (ms, name, last, at) in best.items()}
    for entry, added in (laps or {}).items():
        ms, name, last, at = ranked.get(entry, (None, "", None, 0.0))
        ms = added["best"] if ms is None else min(ms, added["best"])
        if last is None or added["ts"] >= at:
            last, at = added["last"], added["ts"]
        ranked[entry] = (ms, name, last, at)
    for entry, ms in (overrides or {}).items():
        _ms, name, last, at = ranked.get(entry, (None, "", None, 0.0))
        ranked[entry] = (ms, name, last, at)
    order = sorted(ranked.items(), key=lambda kv: (kv[1][0] is None, kv[1][0] or 0, kv[0]))
    pole = order[0][1][0] if order else None
    rows = []
    for i, (e, (ms, name, last, at)) in enumerate(order):
        ahead = order[i - 1][1][0] if i else None
        x, z, _t = place.get(e, (None, None, None))
        rows.append(dict(_viewer_entry({"entry": e, "driver": name}, roster), pos=i + 1, best_ms=ms,
                         gap_ms=None if ms is None or pole is None else ms - pole,
                         interval_ms=None if ms is None or ahead is None else ms - ahead,
                         last_lap_ms=last, last_lap_at=at, x=x, z=z))
    return rows


def _first_at(entry, last, known, laps):
    """When a sender's first last lap was driven: 0.0 (before anything the relay saw)
    unless the relay knew the entry's GT7 lap before a restart."""
    rec = (known or {}).get(entry)
    if rec is None or last is None:
        return 0.0
    if rec[0] == last:
        return rec[1]
    added = (laps or {}).get(entry)
    return max(rec[1], added["ts"] if added else 0.0) + 0.001   # driven while the relay was down


def quali_classes(rows, roster):
    """Fill the qualifying rows' class fields (class, class_pos, class_gap_ms,
    class_interval_ms, class_color) and return (rows, [{name, color}]) with the
    classes in the order of their fastest car; ([] without two named classes, rows
    untouched)."""
    if len(_named_classes(roster)) < 2:
        return rows, []
    colors = _class_colors(roster)
    members = {}
    for row in rows:
        cls = (roster.get(row["entry"]) or {}).get("carClass") or ""
        cls = cls if isinstance(cls, str) else ""
        group = members.setdefault(cls, [])
        lead = group[0]["best_ms"] if group else row["best_ms"]
        ahead = group[-1]["best_ms"] if group else None
        ms = row["best_ms"]
        row.update({"class": cls, "class_pos": len(group) + 1, "class_color": colors.get(cls, ""),
                    "class_gap_ms": None if ms is None or lead is None else ms - lead,
                    "class_interval_ms": None if ms is None or ahead is None else ms - ahead})
        group.append(row)
    names = [n for n in members if n] + ([""] if "" in members else [])
    return rows, [{"name": n, "color": colors.get(n, "")} for n in names]


def _saved_leads(path):
    """The entries whose rejoin counts from the lobby end, from the actions file."""
    raw = _read_json(path).get("rejoin_lead")
    return [e for e in (raw if isinstance(raw, list) else ()) if _text(e, MAX_ENTRY)]


def _saved_actions(path):
    """(corrections {entry: (metres, pit stops)}, rejoin entries) from the actions file;
    anything malformed is skipped, never raised."""
    doc = _read_json(path)
    corrections, rejoins = {}, []
    raw = doc.get("corrections")
    for entry, value in (raw.items() if isinstance(raw, dict) else ()):
        if _text(entry, MAX_ENTRY) and isinstance(value, list) \
                and len(value) == 2 and isinstance(value[0], (int, float)) \
                and not isinstance(value[0], bool) and math.isfinite(value[0]) \
                and type(value[1]) is int:
            corrections[entry] = (float(value[0]), value[1])
    raw = doc.get("rejoin")
    for entry in (raw if isinstance(raw, list) else ()):
        if _text(entry, MAX_ENTRY):
            rejoins.append(entry)
    return corrections, rejoins


def _saved_gap(path, entry):
    """The metres of `entry`'s open held gap in the actions file, 0.0 for none or a malformed one."""
    gaps = _read_json(path).get("gaps")
    value = gaps.get(entry) if isinstance(gaps, dict) else None
    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    return float(value) if ok else 0.0


def _file_key(path):
    """What changes when the file at `path` is replaced or rewritten; None without one."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return st.st_ino, st.st_mtime_ns, st.st_size


def _saved_retired(path):
    raw = _read_json(path).get("retired")
    return [e for e in (raw if isinstance(raw, list) else ())
            if _text(e, MAX_ENTRY)][:MAX_QUALI]


def _valid_name(name, empty=False, rule=driver_invite.NAME):
    """A desk-entered driver name follows the sender registration rule; `rule`
    KNOWN_NAME also takes names stored before the 24 character cap."""
    return isinstance(name, str) and ((empty and name == "") or bool(rule.match(name)))


def _saved_overrides(path):
    """[[entry, registered driver or "", shown name]] from the actions file; anything
    malformed is dropped."""
    return _overrides_of(_read_json(path))


def _overrides_of(doc):
    """The driver names of the actions document `doc`, as _saved_overrides."""
    raw = doc.get("driver_names")
    out = []
    for item in (raw if isinstance(raw, list) else ()):
        if isinstance(item, list) and len(item) == 3 and _text(item[0], MAX_ENTRY) \
                and _valid_name(item[1], True, driver_invite.KNOWN_NAME) \
                and _valid_name(item[2], rule=driver_invite.KNOWN_NAME) and len(out) < MAX_QUALI:
            out.append(item)
    return out


def _override_list(saved):
    return sorted(({"entry": e, "driver": d, "name": n} for e, d, n in saved),
                  key=lambda o: (o["entry"], o["driver"]))


def _saved_compounds(path):
    """{entry: {code, who, ts}} from the actions file; anything malformed is skipped."""
    raw = _read_json(path).get("compounds")
    out = {}
    for entry, value in (raw.items() if isinstance(raw, dict) else ()):
        if _text(entry, MAX_ENTRY) and isinstance(value, dict) \
                and value.get("code") in COMPOUNDS and _text(value.get("who"), math.inf, empty=True) \
                and isinstance(value.get("ts"), (int, float)) and math.isfinite(value["ts"]) \
                and len(out) < MAX_QUALI:
            out[entry] = {"code": value["code"], "who": value["who"][:80], "ts": float(value["ts"])}
    return out


def _segment_key(segment):
    return segment if isinstance(segment, str) else ""


def _saved_quali(path, segment):
    """{entry: best lap ms, or None for a deleted time} of one qualifying segment."""
    raw = _read_json(path).get("qualifying")
    raw = raw.get(_segment_key(segment)) if isinstance(raw, dict) else None
    out = {}
    for entry, ms in (raw.items() if isinstance(raw, dict) else ()):
        if _text(entry, MAX_ENTRY) and (
                ms is None or (type(ms) is int and 0 < ms < MAX_LAP_MS)) and len(out) < MAX_QUALI:
            out[entry] = ms
    return out


def _saved_quali_laps(path, segment):
    """{entry: {best, last, ts}} of the laps Race Control added in one qualifying segment."""
    return _quali_laps_of(_read_json(path), segment)


def _quali_laps_of(doc, segment):
    """_saved_quali_laps of an actions file already read."""
    raw = doc.get("quali_laps")
    raw = raw.get(_segment_key(segment)) if isinstance(raw, dict) else None
    out = {}

    def lap(ms):
        return type(ms) is int and 0 < ms < MAX_LAP_MS
    for entry, v in (raw.items() if isinstance(raw, dict) else ()):
        if _text(entry, MAX_ENTRY) and isinstance(v, dict) and lap(v.get("best")) and lap(v.get("last")) \
                and isinstance(v.get("ts"), (int, float)) and not isinstance(v["ts"], bool) \
                and math.isfinite(v["ts"]) and len(out) < MAX_QUALI:
            out[entry] = {"best": v["best"], "last": v["last"], "ts": float(v["ts"])}
    return out


def _saved_quali_gt7(path, segment):
    """{entry: (last ms, changed at)} of the GT7 last laps seen in one qualifying segment."""
    raw = _read_json(path).get("quali_gt7")
    raw = raw.get(_segment_key(segment)) if isinstance(raw, dict) else None
    out = {}
    for entry, v in (raw.items() if isinstance(raw, dict) else ()):
        if _text(entry, MAX_ENTRY) and isinstance(v, list) and len(v) == 2 and type(v[0]) is int \
                and 0 < v[0] < MAX_LAP_MS and isinstance(v[1], (int, float)) and not isinstance(v[1], bool) \
                and math.isfinite(v[1]) and len(out) < MAX_QUALI:
            out[entry] = (v[0], float(v[1]))
    return out


def _result_row(row, roster, colors):
    """A result page row with the entry's number, the driver who set its time, team,
    colours and brand; with the roster's `colors` of several classes also its class."""
    out = _viewer_entry(dict(row, driver=row.get("driver") or ""), roster)
    out.update(pos=row["pos"], best_ms=row["best_ms"], gap_ms=row["gap_ms"])
    if colors is not None:
        cls = (roster.get(row["entry"]) or {}).get("carClass")
        cls = cls if isinstance(cls, str) else ""
        out.update({"class": cls, "class_color": colors.get(cls, "")})
    return out


def _named_classes(roster):
    return {info.get("carClass") for info in roster.values()
            if isinstance(info, dict) and isinstance(info.get("carClass"), str) and info.get("carClass")}


def _class_name(cls):
    if not isinstance(cls, str) or not cls.strip() or len(cls) > MAX_CLASS:
        raise ValueError(f"class is 1 to {MAX_CLASS} characters")
    try:
        cls.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("class is not valid text") from None
    return cls.strip()


def _entry_name(entry):
    if not isinstance(entry, str) or not entry.strip() or len(entry) > MAX_ENTRY:
        raise ValueError(f"entry is 1 to {MAX_ENTRY} characters")
    try:
        entry.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("entry is not valid text") from None
    return entry.strip()


def _advance_entries(entries, seg, roster):
    """The confirmed list of advance segment `seg`, checked against the roster and its class."""
    if not isinstance(entries, list) or len(entries) > MAX_QUALI:
        raise ValueError(f"entries is a list of at most {MAX_QUALI} entries")
    names = [_entry_name(e) for e in entries]
    if len(set(names)) != len(names):
        raise ValueError("an entry is listed twice")
    unknown = [e for e in names if e not in roster]
    if unknown:
        raise ValueError("not in the roster: " + ", ".join(unknown))
    allowed = set(quali_plan.entrants(dict(seg, entrants=None), roster))
    other = [e for e in names if e not in allowed]
    if other:
        raise ValueError(f"not in class {seg.get('class')}: " + ", ".join(other))
    return names


def _roster_classes(roster):
    """{entry: class} of the roster entries that name a car class."""
    return {e: info.get("carClass") for e, info in (roster or {}).items()
            if isinstance(info, dict) and isinstance(info.get("carClass"), str) and info.get("carClass")}


def _plan_lists(segments, lists):
    """The advance `lists` whose label is an advance segment of `segments`, keyed by its label."""
    out = {}
    for seg in segments or ():
        if seg.get("error") or "top" not in (seg.get("entrants") or {}):
            continue
        hit = next((v for k, v in lists.items()
                    if quali_ranking.label_key(k) == quali_ranking.label_key(seg["label"])), None)
        if hit is not None:
            out[seg["label"]] = list(hit)
    return out


def _mode(mode):
    if mode not in RESTART_MODES:
        raise ValueError("mode is keep or neutralise")
    return mode


LOG = logging.getLogger("racecast.relay")   # the relay attaches its log file to this logger
RECORDING_RETRY_S = 30.0
_STORE_ERRORS = (OSError, sqlite3.Error)


_RESULT_ROW = ("laps", "gap_s", "interval_s", "lapped", "status", "pit_stops", "last_lap_ms", "finished")


RESULT_FROZEN = race_distance.RESULT_FROZEN
RACE_UNDER_WAY = "a race is under way, a new event or the director's unlock opens Race start again"
UNLOCK_TIMER = ("fresh", "keep")


class RaceStartLocked(Exception):
    """Race start refused; the message says why."""


class CrashAnswered(ValueError):
    """No crash question about that crash is open: answered already or never asked."""


RestartOrderStale = race_distance.RestartOrderStale


class NotRaceMode(Exception):
    """A manual recording start while the relay is not in race mode."""


def glide(served, target, dt):
    """The tower delay `dt` seconds on from `served` toward `target`: at most GLIDE_RATE
    per second, at once when nothing was served yet or the gap is above GLIDE_JUMP_S. Pure."""
    if served is None or abs(target - served) > GLIDE_JUMP_S:
        return target
    step = GLIDE_RATE * max(0.0, dt)
    if abs(target - served) <= step:
        return target
    return served + step if target > served else served - step


class Service:
    """Thread-safe holder of the live race."""

    def __init__(self, settings_path, pick, trace_for, multi_lobby, clock=time.monotonic,
                 enabled=lambda: True, league_path=None, wall=time.time, context=None, recording_dir=None):
        """`enabled()` False (the relay in qualifying mode) ignores samples.
        `league_path` holds the profile's restart default; `wall` dates the audit log.
        `context()` gives the dashboard {roster, stint, remaining, mode, segment,
        connections}; every key optional. `recording_dir` holds the per-event
        race recording; nothing opens it before open_recording(), which the relay
        calls once it owns its control port."""
        self._path = settings_path
        self._pick, self._trace_for = pick, trace_for
        self._multi_lobby = multi_lobby
        self._clock = clock
        self._wall = wall
        self._context = context or (lambda: {})
        self._snapshots = collections.deque(maxlen=int(MAX_DELAY_S / SNAPSHOT_EVERY_S) + 4)
        self._tower_offset = lambda: None
        self._tower = None          # the tower delay served now, gliding toward _tower_goal
        self._tower_at = None
        self._tower_goal, self._tower_feed = None, None
        self._tower_corr = None     # the Director's sync correction inside the feed's offset
        self._broadcast_floor = None   # callable -> the league broadcast's latency in s, or None
        self._saved_fastest = None
        self._saved_by_class = {}
        self._fastest_lock = threading.Lock()   # one fastest lap write at a time, newest snapshot last
        self._class_map = {}       # entry -> class, from the last roster seen
        self._line_cache = None
        self._settings_cache = None
        self._league = league_path
        self._last_action = _last_audited(audit_path_for(settings_path))
        self._enabled = enabled
        self._lock = threading.Lock()
        self._recording_dir = recording_dir
        self._rec_lock = threading.Lock()
        self._event_epoch = 0   # bumped by new_event; standings carry the one they were read under
        self._rec = None
        self._rec_retry = 0.0
        self._rec_failing = False
        self._rec_allowed = False   # set by open_recording()
        self._race = None
        self._tyres = tyre_sets.Ledger()
        self._tyres_unsaved = self._tyres_failing = False
        self._orphan_laps = []
        self._race_pick = object()
        self._line_tried = None
        self._state_pending = True  # the recording may keep the counting state of a race the relay left
        self._state_kept = None     # (race time, text) of the counting state kept last
        self._history_kept = None   # (race time, race, history_rev) of the distance history kept last
        self._state_id = None       # the race's id in the actions file, which a reset drops
        self._stints = None         # endurance: the Schedule's stint rows, one lobby each
        self._final_laps = None     # endurance: the final lobby's lap count
        self._stint_class_laps = []  # endurance: each stint lobby's class lap counts
        self._quali_seen = {}      # (pick, segment) -> {entry: (best ms, driver, last ms, changed at)}
        self._quali_set_at = {}    # (segment, entry) -> (best ms, wall time it was set), across picks
        self._quali_written = None  # (pick, segment, ranking, deleted) last written to the qualifying result
        self._quali_refused_key = None  # the same key, last refused by the qualifying result
        self._quali_failing = False
        self._quali_refused = False
        self._quali_unsaved = None  # why the qualifying result is not saved: "no_layout"
        self._quali_no_layout_logged = False
        self._quali_deleted = frozenset()   # Race Control's deleted times in the segment on air
        self._quali_file_lock = threading.Lock()   # orders result writes against a new event's clear
        self._quali_advanced = {}   # pick -> Race Control's confirmed advance lists {label: [entries]}
        self._quali_result_on = False   # the Director shows the qualifying result pages (#1515)
        self._pages_cache = None        # (raw pages, roster json, pages with the roster's fields)
        self._quali_advanced_by = {}   # (pick, label key) -> who confirmed it, until a relay restart
        self._requests = lambda: ()
        self._start_armed = False   # Race start pressed, the first counting snapshot not yet seen
        self._start_due = False
        self._start_gen = 0         # changes with every arm, reset and new event
        saved = _read_json(_actions_path_for(settings_path))
        self._race_started = saved.get("race_started") is True
        self._race_counted = saved.get("race_counted") is True   # the grid is over until a reset or new event
        self._counted_unsaved = self._counted_failing = False
        self._file_cache = {}   # (path, pick) -> ((inode, mtime_ns, size), value)
        unlock = saved.get("start_unlock")
        self._unlock = unlock if unlock in UNLOCK_TIMER else None   # the director's, until a race counts
        self._start_timer = self._unlock != "keep"   # the armed race starts the race timer
        self._crash_question = None   # a press after the restart began, until Race Control answers
        self._crash_dirty = False     # a crash change not yet written
        self._crash_failing = False
        self._lobbies_dirty = self._lobbies_failing = False
        self._go_dirty = self._go_failing = False
        self._early_saved = ({}, {})
        self._go = go_countdown.Board(saved.get("countdown"))   # Race Control's GO countdowns (#1436)

    def use_broadcast_floor(self, floor):
        """`floor()` returns the measured latency of the league's live broadcast, or None."""
        self._broadcast_floor = floor

    def _floor_s(self):
        fn = self._broadcast_floor
        try:
            v = fn() if fn else None
        except Exception:   # noqa: BLE001  a bonus reading never breaks the standings
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
                or not 0 <= v <= MAX_DELAY_S:
            return None
        return float(v)

    def use_tower_offset(self, offset):
        """`offset()` names the on-air feed, its offset estimate and whether it serves,
        `{feed, offset_s, serving}`, or None; the tower follows the estimate, holds the
        last one while that feed reconnects and otherwise takes the `delay_s` setting."""
        self._tower_offset = offset

    def _tower_target(self, settings):
        try:
            off = self._tower_offset()
        except Exception:   # noqa: BLE001  a feed read never stops the dashboard
            off = None
        value = off.get("offset_s") if isinstance(off, dict) else None
        if type(value) in (int, float) and math.isfinite(value):
            self._tower_corr = off.get("correction_s")
            return min(float(MAX_DELAY_S), max(0.0, float(value))), off.get("feed")
        if isinstance(off, dict) and off.get("serving") is False and off.get("feed") is not None \
                and off.get("feed") == self._tower_feed:
            return self._tower_goal, self._tower_feed   # a reconnect holds the feed's last offset
        return float(settings["delay_s"]), None

    def since_line(self, entry):
        """Seconds since `entry` last crossed the line on the service clock, None without
        a crossing; the Director's tower sync measures the on-air feed's offset with it."""
        with self._lock:
            ent = self._current()._entries.get(entry)
            crossed = getattr(ent, "crossed", None)
            return None if not crossed else self._clock() - crossed[0]

    def use_requests(self, requests):
        """`requests()` lists the driver requests (`driver_requests.Store.all`); in
        qualifying an approved one names an entry whose driver never sent."""
        self._requests = requests

    def _request_names(self, segment):
        """{entry: name} of the latest approved, still connected request per entry for `segment`."""
        out, at = {}, {}
        try:
            reqs = list(self._requests() or ())
        except Exception:
            return {}
        for r in reqs:
            if not isinstance(r, dict) or r.get("status") != "approved" or r.get("disconnected"):
                continue
            if r.get("segment") not in (segment, None) or not _valid_name(r.get("name")):
                continue
            when = r.get("decided") if isinstance(r.get("decided"), (int, float)) else r.get("ts") or 0
            if r.get("entry") not in at or when >= at[r["entry"]]:
                out[r["entry"]], at[r["entry"]] = r["name"], when
        return out

    def _current(self):
        pick = self._pick()
        pick_id = pick["id"] if pick else None
        if self._race is None or pick_id != self._race_pick:
            self._replace_race(pick_id)
        elif pick_id and self._race.length is None \
                and self._clock() - self._line_tried >= LINE_RETRY_S:
            self._replace_race(pick_id)           # the line may have been downloaded since
        return self._race

    @staticmethod
    def _wall_laps(laps, offset):
        return [dict(lap, t=round(lap["t"] + offset, 3)) for lap in laps]

    def recording_flush(self):
        """Write every lap still waiting for GT7's verdict now, without it: the race review
        at event stop reads the recording while the relay still runs. {ok, error?}."""
        with self._lock:
            rec, race = self._rec, self._race
            if rec is None:
                return {"ok": True}
            laps = self._orphan_laps + (race.take_laps() if race is not None else [])
            self._orphan_laps = []
            laps = self._wall_laps(laps, self._wall() - self._clock())
            try:
                queued = rec.add_laps(laps)
            except Exception as e:  # noqa: BLE001  reported to the caller
                return {"ok": False, "error": f"the held laps could not be queued: {e}"}
        if not queued:
            return {"ok": False, "error": "the recording dropped the held laps"}
        if not rec._writer.flush():
            return {"ok": False, "error": "the recording did not finish writing in time"}
        return {"ok": True}

    def _replace_race(self, pick_id):
        """A new race; the old one's timed laps still go to the recording."""
        if self._race is not None:
            self._orphan_laps.extend(self._race.take_laps())
        self._race = self._build(pick_id)

    def _build(self, pick_id):
        s = read_settings(self._path)
        multi = bool(self._multi_lobby())
        self._race_pick = pick_id
        self._line_tried = self._clock()
        trace = self._trace_for(pick_id) if pick_id else None
        race = race_distance.Race(
            trace, formation=s["formation"], multi_lobby=multi, finish_mode=s["finish_mode"],
            lap_count=None if multi else s["lap_count"])
        if multi:
            race.set_stints(self._stints, self._final_laps)
            saved = _read_json(_actions_path_for(self._path))
            race.restore_lobbies(saved.get("lobbies"))
            since = saved.get("lobby_since")
            if not isinstance(since, bool) and isinstance(since, (int, float)):
                race.restore_lobby_start(since - (self._wall() - self._clock()))
        corrections, rejoins = _saved_actions(_actions_path_for(self._path))
        for entry, (metres, pits) in corrections.items():
            race.correct(entry, metres, pits)
        for entry in rejoins:
            race.rejoin(entry, True)
        for entry in _saved_leads(_actions_path_for(self._path)):
            race.rejoin_lead(entry, True)
        for entry in _saved_retired(_actions_path_for(self._path)):
            race.retire(entry, True, self._clock())
        for entry, driver, name in _saved_overrides(_actions_path_for(self._path)):
            race.set_driver_name(entry, driver, name)
        actions = _read_json(_actions_path_for(self._path))
        self._tyres = tyre_sets.Ledger(actions.get("tyre_sets"))
        self._tyres_unsaved = False
        race.restore_early(actions.get("early"))
        race.restore_passed(actions.get("passed"))
        self._early_saved = (actions.get("early") or {}, actions.get("passed") or {})   # a stale or older entry is rewritten
        self._crash_question = None
        self._restore_state(race, pick_id)
        self._restore_crash(race, pick_id)
        race.set_classes(self._class_map)
        saved = _read_json(self._fastest_path())
        race.fastest = _saved_fastest(saved, pick_id)
        race.fastest_by_class = _saved_fastest_by_class(saved, pick_id)
        self._saved_fastest = race.fastest
        self._saved_by_class = {c: dict(f) for c, f in race.fastest_by_class.items()}
        return race

    def _restore_state(self, race, pick_id):
        """Take back, once per relay start, the counting state the recording kept for the
        race the relay left: the same race and layout, before any car sends and before
        its saved crash."""
        if not self._state_pending or self._rec is None or pick_id is None or race.length is None:
            return
        self._state_pending = False
        try:
            text = self._rec.kept_state()
        except _STORE_ERRORS as e:
            LOG.warning("race state not restored: %s", e)
            return
        if not text:
            return
        actions = _read_json(_actions_path_for(self._path))
        try:
            doc = json.loads(text)
        except ValueError:
            doc = None
        if not isinstance(doc, dict) or doc.get("id") != actions.get("race_state"):
            LOG.info("race state not restored: it belongs to a race since reset")
            return
        if doc.get("track") != pick_id:
            LOG.warning("race state not restored: it belongs to another layout")
            return
        try:
            hist = json.loads(self._rec.kept_state("race_history") or "null")
        except (ValueError, *_STORE_ERRORS):
            hist = None
        done = False
        if isinstance(hist, dict) and hist.get("id") == doc["id"] and hist.get("track") == pick_id:
            done = race.restore_state(dict(doc, history=hist.get("history")), self._wall() - self._clock())
        if not done and not race.restore_state(doc, self._wall() - self._clock()):
            LOG.warning("race state not restored: malformed")
            return
        self._tyres.taken({n: len(e.tyre_log) for n, e in race._entries.items()})
        LOG.info("race state restored: %d teams", len(race._entries))

    def _keep_state(self, race, rec, offset):
        """Keep the race's counting state in the recording, at most once a second; an
        empty value while the race keeps none, so no older state outlives a red flag or
        the finish."""
        now = self._clock()
        if self._state_pending or (self._state_kept is not None and now - self._state_kept[0] < 1.0):
            return
        doc = race.state(offset)
        if doc is not None:
            if self._state_id is None:
                self._state_id = _read_json(_actions_path_for(self._path)).get("race_state")
            if not isinstance(self._state_id, str):
                self._state_id = secrets.token_hex(8)
                try:
                    self._save_actions(lambda d: d.update(race_state=self._state_id))
                except OSError as e:
                    self._state_id = None
                    LOG.warning("race state not kept: %s", e)
                    return
            doc["track"], doc["id"] = self._race_pick, self._state_id
        text = "" if doc is None else json.dumps(doc, separators=(",", ":"))
        if self._state_kept is not None and self._state_kept[1] == text == "":
            return
        self._state_kept = (now, text)
        self._guarded(lambda: rec.keep_state(text))
        kept = self._history_kept
        rev = race.history_rev() if doc is not None else None
        if doc is not None and (kept is None or kept[1] is not race or kept[2] != rev
                                or now - kept[0] >= KEEP_HISTORY_EVERY_S):
            self._history_kept = (now, race, rev)
            hist = race.history_state(offset)
            if hist is not None:
                hist = json.dumps({"id": doc["id"], "track": doc["track"], "history": hist}, separators=(",", ":"))
                self._guarded(lambda: rec.keep_state(hist, key="race_history"))

    def _restore_crash(self, race, pick_id):
        """Take back the crash saved before a relay restart. One of another track or a
        malformed one is dropped; one waiting for the pick or its line stays."""
        saved = _read_json(_actions_path_for(self._path)).get("crash")
        if saved is None or pick_id is None:
            return                                 # restored once a layout is picked
        if isinstance(saved, dict) and saved.get("track") == pick_id and race.length is None:
            return                                 # restored once its line is downloaded
        try:
            if not isinstance(saved, dict) or saved.get("track") != pick_id:
                raise ValueError("it belongs to another track")
            race.restore_crash(saved, self._wall() - self._clock())
        except ValueError as exc:
            LOG.warning("saved red flag crash dropped: %s", exc)

            def drop(doc):
                doc.pop("crash", None)
            try:
                self._save_actions(drop)
            except OSError:
                pass  # dropped again at the next build

    def cover_claim(self):
        """Race Control's saved claim on the Standby Cover and the HUD banner its RED FLAG
        raised, {cover, banner, prev}; None without a valid one."""
        claim = _read_json(_actions_path_for(self._path)).get("rc_claim")
        if not isinstance(claim, dict) or not isinstance(claim.get("cover"), bool) \
                or not isinstance(claim.get("banner"), bool) or not isinstance(claim.get("prev"), str):
            return None
        return {k: claim[k] for k in ("cover", "banner", "prev")}

    def keep_cover_claim(self, claim):
        """Save the claim so Restart released lowers and clears after a relay restart;
        a failed write is logged and the claim stays in memory."""
        doc = {"cover": bool(claim["cover"]), "banner": bool(claim["banner"]), "prev": str(claim["prev"])[:200]}

        def update(saved):
            saved["rc_claim"] = doc
        try:
            with self._lock:
                self._save_actions(update)
        except OSError as exc:
            LOG.warning("red flag claim not saved: %s", exc)

    def _saved_crash_waits(self):
        """Whether a crash saved before a relay restart waits for this track's line."""
        saved = _read_json(_actions_path_for(self._path)).get("crash")
        return isinstance(saved, dict) and self._race_pick is not None and saved.get("track") == self._race_pick

    def _keep_crash(self, race):
        """Write the crash state after it changed (under the lock); a failed write is
        taken again at the next check."""
        if race.take_crash_changed():
            self._crash_dirty = True
        if not self._crash_dirty:
            return
        state = race.crash_state(self._wall() - self._clock())
        if state is not None:
            def update(doc):
                doc["crash"] = dict(state, track=self._race_pick)
            try:
                self._save_actions(update)
            except OSError as exc:
                if not self._crash_failing:
                    LOG.warning("red flag crash not saved: %s", exc)
                self._crash_failing = True
                return
        self._crash_dirty = self._crash_failing = False

    def _recorded_crash(self):
        """The highest crash id of a red flag in the open recording; 0 without one."""
        rec = self._rec
        try:
            events = rec.status()["events"] if rec is not None else ()
        except Exception:  # noqa: BLE001
            return 0
        return max((e["crash"] for e in events if e.get("kind") == "red_flag" and type(e.get("crash")) is int),
                   default=0)

    def _set_planned(self, race, ctx):
        """Name each entry's car without a sender after the approved driver of the stint on air."""
        stint = ctx.get("stint")
        race.set_planned_drivers(self._request_names(stint.strip() or None if isinstance(stint, str) else None))

    def _set_roster(self, race, roster):
        """Give the race the Configuration entries and their classes."""
        self._class_map = {e: info.get("carClass") or "" for e, info in roster.items()
                           if isinstance(info, dict)}
        race.set_roster(list(roster))
        race.set_classes(self._class_map)

    def _fastest_path(self):
        return os.path.join(os.path.dirname(os.path.abspath(self._path)), FASTEST)

    def save_fastest(self):
        """Persist the race's fastest lap and each class's with its layout when they
        changed (they survive a relay restart); none at all removes the file. Runs
        outside the race lock; a failed write is taken again at the next call."""
        with self._fastest_lock:
            with self._lock:
                race = self._race
                fastest = None if race is None or race.fastest is None else dict(race.fastest)
                by_class = {c: dict(f) for c, f in race.fastest_by_class.items()} if race is not None else {}
                track = self._race_pick
            if fastest == self._saved_fastest and by_class == self._saved_by_class:
                return
            try:
                if fastest is None and not by_class:
                    os.remove(self._fastest_path())
                else:
                    _write_json(self._fastest_path(), dict(fastest or {}, track=track,
                                                           **({"by_class": by_class} if by_class else {})))
            except FileNotFoundError:
                pass  # nothing to remove is the state wanted
            except OSError:
                return
            self._saved_fastest, self._saved_by_class = fastest, by_class

    def set_fastest(self, who, entry=None, driver=None, ms=None, cls=None):
        """Race Control's correction: clear the fastest lap (no entry) or set it; with
        `cls` only that class's fastest lap, never the overall one."""
        if entry is not None:
            entry = _entry_name(entry)
            if not _valid_name(driver):
                raise ValueError("driver is 1 to 24 letters, digits, spaces, _ . or -")
            if type(ms) is not int or not 0 < ms < 3_600_000:
                raise ValueError("ms is a lap time in milliseconds")
        roster = self._context().get("roster") or {}
        if cls is not None:
            cls = _class_name(cls)
            if cls not in _named_classes(roster):
                raise ValueError("unknown class")
        with self._lock:
            race = self._current()
            self._set_roster(race, roster)
            if cls is not None and entry is not None and race.class_of(entry) != cls:
                raise ValueError("the entry is not in that class")
            void = entry is None and (race.fastest_by_class.get(cls) if cls is not None else race.fastest) is None
            if not void:
                self._apply_fastest(who, race, cls, entry, driver, ms)
        if not void:
            self.save_fastest()
        return self.standings()

    def _apply_fastest(self, who, race, cls, entry, driver, ms):
        """Audit, then change the fastest lap; the caller holds the lock."""
        self._log(who, "fastest", **({"class": cls} if cls is not None else {}),
                  **({"entry": entry, "ms": ms} if entry else {"cleared": True}))
        if entry is None:
            race.void_fastest(cls)
            return
        lap = {"entry": entry, "driver": driver, "ms": ms}
        if cls is not None:
            race.fastest_by_class[cls] = lap
        else:
            race.fastest_by_class = {c: f for c, f in race.fastest_by_class.items() if f != race.fastest}
            race.fastest = lap
            race.fastest_by_class[race.class_of(entry)] = dict(lap)

    def _viewer(self, ctx):
        """The dashboard payload: an allowlist, safe for viewers and the public page."""
        roster = ctx.get("roster") or {}
        pick = self._pick() or {}
        out = {"v": 1, "mode": ctx.get("mode") or "race", "stint": ctx.get("stint"),
               "remaining": ctx.get("remaining"), "remaining_running": bool(ctx.get("remaining_running")),
               "timer_shown": bool(ctx.get("timer_shown")),
               "track": pick.get("id"), "track_name": pick.get("track") or None,
               "visible": self._settings()["visible"]}
        race = self._current()
        self._set_roster(race, roster)
        self._set_planned(race, ctx)
        settings = self._settings()
        out["delay_s"] = settings["delay_s"]
        out["show"] = self._show(settings)
        compounds = _saved_compounds(_actions_path_for(self._path))
        if out["mode"] == "qualifying":
            out["qualifying"], out["classes"] = self._quali(ctx, race, roster, compounds)
            out["result_shown"] = self._quali_result_on
            out["result_pages"] = self._result_pages(roster)
            return out
        self._quali_result_on = False
        race.set_class_laps(self._class_counts(roster, race))
        st = race.standings(self._clock())
        self._take_tyres(race, st, compounds)
        colors = _class_colors(roster)
        best = race.best_laps()
        rows = []
        for i, r in enumerate(st["entries"]):
            row = _viewer_entry(r, roster)
            row.update({k: r[k] for k in ("laps", "stint_laps", "gap_s", "interval_s", "lapped",
                                          "status", "pit_stops", "last_lap_ms", "fuel_l",
                                          "finished", "x", "z")})
            if st["classes"]:
                row.update({k: r[k] for k in _CLASS_ROW})
                row["class_color"] = colors.get(r["class"], "")
            row["pos"] = i + 1
            row["compound"] = (compounds.get(r["entry"]) or {}).get("code")
            row["tyre_sets"] = self._tyres.summary(r["entry"])["text"]   # crew only, never public
            row["best_lap_ms"] = _best_lap(best, race.fastest, r["entry"])
            rows.append(row)
        self._mark_dc(rows, {r["entry"] for r in st["entries"] if (r["estimate"] or {}).get("frozen")})
        for row, r in zip(rows, st["entries"], strict=True):
            if row["status"] not in QUIET_STATUSES and r["gt7_position"] is not None:
                row["game_pos"] = r["gt7_position"]      # before the red flag relabels a quiet car
        out["grid"] = self._grid_open(st["state"])
        if out["grid"]:
            rows = self._grid_rows(rows, self._grid(roster), bool(st["classes"]))
        if st["red_flag"] is not None:
            for row in rows:
                if row.get("finished"):
                    continue                       # a classified car keeps its result
                if row["status"] == "retired":
                    row.update({k: None for k in ("last_lap_ms", "best_lap_ms", "compound", "quali_ms") if k in row})
                    continue
                # Under the red flag viewers get the order only; the desks keep the frozen gaps.
                row.update({k: None for k in _RED_FLAG_HIDDEN if k in row})
                row["lapped"] = 0
                if row["status"] not in ("dc", "no_sender"):   # a confirmed DC and a silent slot keep their label
                    row["status"] = "red_flag"
        red = st["red_flag"] is not None               # no lap time on air under the red flag
        fl = race.fastest
        out.update({
            "state": st["state"], "red_flag": st["red_flag"] is not None, "lap": st["lap"],
            "lobby_lap": st["lobby_lap"], "multi_lobby": bool(race.multi_lobby),
            "fastest": None if red else self._shown_lap(race, fl, roster),
            "classes": [{"name": name, "color": colors.get(name, ""),
                         "lap": st["class_lap"][name],
                         "laps": st["class_count"][name],
                         "lobby_lap": st["class_lobby_lap"][name],
                         "fastest": None if red else self._shown_lap(race, race.fastest_by_class.get(name), roster)}
                        for name in st["classes"]],
            "entries": rows})
        return out

    @staticmethod
    def _grid_rows(rows, grid, classes):
        """The rows in starting grid order, each with its qualifying time and on a
        knockout grid the stage of that time; rows outside the grid keep their order
        behind it."""
        rank = {e: i for i, e in enumerate(grid["order"])}
        rows = sorted(rows, key=lambda r: rank.get(r["entry"], len(rank)))
        seen = {}
        for i, row in enumerate(rows):
            row["pos"] = i + 1
            row["quali_ms"] = grid["quali"].get(row["entry"])
            if "stage" in grid:
                row["quali_stage"] = grid["stage"].get(row["entry"])
            if classes:
                seen[row["class"]] = row["class_pos"] = seen.get(row["class"], 0) + 1
        return rows

    def _quali(self, ctx, race, roster, compounds):
        """(rows, classes) of the qualifying segment on air; under the lock."""
        pick = self._pick() or {}
        path = _actions_path_for(self._path)
        seen = self._quali_seen.setdefault((pick.get("id"), _segment_key(ctx.get("segment"))), {})
        known = _saved_quali_gt7(path, ctx.get("segment"))
        overrides = _saved_quali(path, ctx.get("segment"))
        self._quali_deleted = frozenset(e for e, ms in overrides.items() if ms is None)
        rows = qualifying(
            ctx.get("connections") or [], ctx.get("segment"), roster,
            min_ms=0 if race.length is None else int(race.min_lap_s() * 1000),
            overrides=overrides, seen=seen,
            laps=_saved_quali_laps(path, ctx.get("segment")), now=self._wall(), known=known,
            in_area=race.in_area)
        self._keep_gt7_laps(seen, known, _segment_key(ctx.get("segment")))
        named = self._request_names(ctx.get("segment"))
        window = read_league(self._league)["last_lap_s"]
        segment = _segment_key(ctx.get("segment"))
        for row in rows:
            at = row.pop("last_lap_at")
            held = self._quali_set_at.get((segment, row["entry"]))
            if row["best_ms"] is not None and (held is None or held[0] != row["best_ms"]):
                # A best lap that is the last lap was set when that lap was driven; 0.0 means unknown.
                own = at if at and row["last_lap_ms"] == row["best_ms"] else self._wall()
                self._quali_set_at[(segment, row["entry"])] = (row["best_ms"], own)
            # The tower flashes a row it has not seen before only for a lap driven just now.
            row["lap_fresh"] = row["last_lap_ms"] is not None and self._wall() - at <= window
            row["compound"] = (compounds.get(row["entry"]) or {}).get("code")
            if row["entry"] in seen:
                row["driver"] = race.display_name(row["entry"], row["driver"])
            else:
                # No sender: the approved driver's override, the no-sender one, the request's name.
                reg = named.get(row["entry"], "")
                own = race.display_name(row["entry"], reg) if reg else ""
                row["driver"] = own if own != reg else race.display_name(row["entry"], "") or reg
        return quali_classes(rows, roster)

    def _keep_gt7_laps(self, seen, known, segment):
        """Store each sender's last GT7 lap and when it changed, so their order against
        added laps survives a relay restart; under the lock, written only on a change."""
        fresh = {e: (cur[2], cur[3]) for e, cur in seen.items()
                 if type(cur[2]) is int and cur[3] is not None and known.get(e) != (cur[2], cur[3])}
        if not fresh:
            return

        def update(doc):
            raw = doc.get("quali_gt7") if isinstance(doc.get("quali_gt7"), dict) else {}
            done = raw.get(segment) if isinstance(raw.get(segment), dict) else {}
            for entry, (last, at) in fresh.items():
                if entry in done or len(done) < MAX_QUALI:
                    done[entry] = [last, at]
            raw[segment] = done
            doc["quali_gt7"] = raw
        try:
            self._save_actions(update)
        except OSError:
            pass  # the order falls back to "GT7's lap is older" after a restart

    @staticmethod
    def _shown_lap(race, fl, roster):
        """A fastest lap as viewers see it: with the team and the driver name override."""
        return None if fl is None else dict(
            fl, team=(roster.get(fl["entry"]) or {}).get("cupTeam") or "",
            driver=race.display_name(fl["entry"], fl["driver"]))

    def _confirmed_dc(self):
        """The entries whose quiet Race Control confirmed as a disconnect; none on a recorder failure."""
        try:
            return self._rec.confirmed_silent() if self._rec is not None else set()
        except Exception:
            return set()

    def _dc_stops(self):
        try:
            return self._rec.dc_stops() if self._rec is not None else {}
        except Exception:
            return {}

    def _mark_dc(self, rows, frozen=None):
        """A quiet car whose disconnect Race Control confirmed reads "dc" instead of
        "no_data" or "no_sender" and leaves the track map until it sends again, as does an
        estimated car whose estimate its DC stopped (`frozen`, else read from the rows).
        Each confirmed DC of the race adds one to the car's pit stops. A recorder failure
        only costs the label and the stop, never the tick."""
        if frozen is None:
            frozen = {r.get("entry") for r in rows if (r.get("estimate") or {}).get("frozen")}
        dc = self._confirmed_dc()
        stops = self._dc_stops()
        for row in rows:
            if "pit_stops" in row and row.get("entry") in stops:
                row["pit_stops"] = (row["pit_stops"] or 0) + stops[row["entry"]]
            status, entry = row.get("status"), row.get("entry")
            if entry in dc and (status in ("no_data", "no_sender") or (status == "est" and entry in frozen)):
                row["status"] = "dc"
                row["x"] = row["z"] = None

    def line(self):
        """The picked layout's line for the track map, at most LINE_POINTS points;
        None without a pick or a downloaded line."""
        with self._lock:
            race, pick_id = self._current(), self._race_pick
            if not isinstance(pick_id, str) or race.length is None:
                return None
            if self._line_cache is None or self._line_cache["track"] != pick_id:
                pts = race._line.pts
                step = max(1, math.ceil(len(pts) / LINE_POINTS))
                self._line_cache = {"track": pick_id, "length_m": round(race.length, 1),
                                    "points": [[round(x, 1), round(z, 1)] for x, z in pts[::step]]}
            return self._line_cache

    def event_lap_count(self):
        """The event setting's lap count, None without one."""
        return self._settings()["lap_count"]

    def _settings(self):
        """read_settings, re-read only when the file changed."""
        try:
            stamp = os.stat(self._path).st_mtime_ns
        except OSError:
            stamp = None
        if self._settings_cache is None or self._settings_cache[0] != stamp:
            self._settings_cache = (stamp, read_settings(self._path))
        return self._settings_cache[1]

    def tick(self):
        """Take a dashboard snapshot (the relay calls this every SNAPSHOT_EVERY_S)."""
        quali_epoch = self._event_epoch    # the connections read next may predate a new event
        ctx = self._context()
        goal, feed = self._tower_target(self._settings())
        with self._lock:
            now = self._clock()
            dt = 0.0 if self._tower_at is None else now - self._tower_at
            on_setting = feed is None and self._tower_feed is None and self._tower == self._tower_goal
            self._tower = goal if on_setting else glide(self._tower, goal, dt)   # a hand change applies at once
            self._tower_at = now
            self._tower_goal, self._tower_feed = goal, feed
            snap = self._viewer(ctx)
            self._snapshots.append((self._clock(), snap))
            if ctx.get("mode") != "qualifying":
                self._go_sync(self._current())
            if not self._race_counted and snap.get("state") in COUNTING + ("finished",):
                self._race_counted = self._counted_unsaved = True
            if self._counted_unsaved:
                self._save_counted()
            if self._start_armed and snap.get("state") in COUNTING:
                self._start_armed, self._start_due, self._race_started = False, True, True
                self._unlock = None
                self._save_start_state()
            recording = self._recording_dir and self._enabled()
            standings = self._current().standings(self._clock()) if recording else None
            offset = self._wall() - self._clock()
            race = self._current()
            laps, self._orphan_laps = self._orphan_laps + race.take_laps(self._clock()), []
            laps = self._wall_laps(laps, offset)
            rec = self._rec
            if self._state_pending and race._cars:
                self._state_pending = False        # too late: the race already counts on its own
            if recording and rec is not None:
                self._keep_state(race, rec, offset)
            if recording and rec is not None and laps:
                # Queued under the lock: a new event closes this recorder only after them.
                self._guarded(lambda: rec.add_laps(laps))
                laps = []
            generation = rec.generation if rec is not None else None
            epoch = self._event_epoch
            deleted = self._quali_deleted
            segment = _segment_key(ctx.get("segment"))
            set_at = {e: at for (s, e), (_ms, at) in self._quali_set_at.items() if s == segment}
            sets = {e: s["text"] for e, s in self._tyres.summaries().items()} if recording else None
        self._keep_quali_result(snap, ctx.get("segment"), quali_epoch, deleted, ctx.get("quali_segments"),
                                ctx.get("roster"), set_at)
        if recording:
            self._mark_dc(standings["entries"])
            self._wall_red(standings)
            standings["safety_car"] = self.safety_car_state()
            self._observe(standings, snap.get("classes"), generation=generation, epoch=epoch, laps=laps, sets=sets)
        self.save_fastest()

    def _keep_quali_result(self, snap, segment, epoch, deleted, segments=None, roster=None, set_at=None):
        """Merge the qualifying ranking of `snap` into the qualifying result when it
        changed, with Race Control's `deleted` times, the segment plan `segments`
        (quali_plan.build), the `roster`'s classes and `set_at` {entry: wall time its
        best lap was set}; a snapshot from before a new event (`epoch`) changes
        nothing. Without a layout pick nothing is stored."""
        segment = segment if isinstance(segment, str) and segment else None
        rows = [{"entry": r["entry"], "best_ms": r["best_ms"], "driver": r.get("driver")}
                for r in snap.get("qualifying") or []]
        plan = segments if segments and quali_plan.has_plan(segments) else None
        classes = _roster_classes(roster)
        pick = snap.get("track")
        path = self._quali_result_path()
        with self._quali_file_lock:
            if epoch != self._event_epoch:
                return
            if snap.get("mode") != "qualifying":
                self._quali_written = self._quali_unsaved = self._quali_refused_key = None
                return
            if not isinstance(pick, str) or not pick:
                self._quali_unsaved = "no_layout"
                if not self._quali_no_layout_logged:
                    self._quali_no_layout_logged = True
                    LOG.warning("qualifying result not saved: no layout picked")
                return
            self._quali_unsaved = None
            advanced = _plan_lists(plan, self._advance_lists(pick))
            key = (pick, segment, rows, deleted, json.dumps([plan, advanced, classes], sort_keys=True))
            if key in (self._quali_written, self._quali_refused_key) or not rows:
                return
            try:
                qualifying_result.write(path, pick, segment, rows, now=self._wall(), deleted=deleted, plan=plan,
                                        classes=classes, set_at=set_at, advanced=advanced)
            except qualifying_result.Refused as e:
                self._quali_refused_key = key        # an unchanged ranking would be refused again
                if not self._quali_refused:
                    self._quali_refused = True
                    LOG.warning("qualifying result not saved: %s", e)
                return
            except OSError as e:
                if not self._quali_failing:
                    self._quali_failing = True
                    LOG.warning("qualifying result not written: %s", e)
                return
            self._quali_failing = False
            self._quali_written, self._quali_refused = key, False

    def _quali_result_path(self):
        return qualifying_result.path_in(os.path.dirname(os.path.abspath(self._path)))

    def set_quali_result(self, who, on):
        """Show or hide the qualifying result pages on the live timing table; audited.
        True when it changed. Leaving qualifying mode and a new event hide them."""
        with self._lock:
            changed = bool(on) != self._quali_result_on
            self._quali_result_on = bool(on)
            if changed:
                self._log(who, "quali_result", on=bool(on))
        return changed

    def quali_result_shown(self):
        return self._quali_result_on

    def has_result_pages(self):
        """Whether the picked layout has a qualifying result to show."""
        with self._lock:
            pick = self._pick_id()
            if not pick:
                return False
            path = self._quali_result_path()
            return bool(self._cached(path, ("pages", pick), lambda: qualifying_result.pages(path, pick)))

    def _result_pages(self, roster):
        """The result pages of the picked layout with each row's roster fields; under the lock."""
        pick = self._pick_id()
        if not pick:
            return []
        path = self._quali_result_path()
        raw = self._cached(path, ("pages", pick), lambda: qualifying_result.pages(path, pick))
        key = json.dumps(roster, sort_keys=True, default=str)
        if self._pages_cache is None or self._pages_cache[0] is not raw or self._pages_cache[1] != key:
            classes = len(_named_classes(roster)) >= 2
            colors = _class_colors(roster) if classes else {}
            pages = [dict(p, rows=[_result_row(r, roster, colors if classes else None) for r in p["rows"]])
                     for p in raw]
            self._pages_cache = (raw, key, pages)
        return self._pages_cache[2]

    def _advance_lists(self, pick):
        """The confirmed advance lists of layout `pick` (None: no layout), read from the
        qualifying result once per pick; a layout without stored lists takes the ones
        confirmed before any layout was picked. Under _quali_file_lock."""
        if pick not in self._quali_advanced:
            stored = qualifying_result.read(self._quali_result_path(), pick) if pick else None
            lists = ((stored or {}).get("plan") or {}).get("advanced") or {}
            if pick and not lists and self._quali_advanced.get(None):
                lists = self._quali_advanced.pop(None)
                for (p, label) in [k for k in self._quali_advanced_by if k[0] is None]:
                    self._quali_advanced_by[(pick, label)] = self._quali_advanced_by.pop((p, label))
            self._quali_advanced[pick] = {k: list(v) for k, v in lists.items()}
        return self._quali_advanced[pick]

    def _pick_id(self):
        pick = self._pick()
        return pick["id"] if pick else None

    def quali_advanced(self, label):
        """Race Control's confirmed entries of the advance segment `label` (case and
        spaces ignored), None while unconfirmed. Reads memory only after the first call."""
        key = quali_ranking.label_key(label)
        with self._quali_file_lock:
            lists = self._advance_lists(self._pick_id())
            return next((list(v) for k, v in lists.items() if quali_ranking.label_key(k) == key), None)

    def quali_advance(self, who, segment, entries=None, clear=False):
        """Race Control confirms the `entries` that drive the advance segment `segment`,
        or withdraws the confirmation with `clear`. Stored with the layout's qualifying
        result, in memory without a layout. ValueError when it does not apply."""
        ctx = self._context()
        segments = ctx.get("quali_segments") or []
        if ctx.get("mode") != "qualifying" or not quali_plan.has_plan(segments):
            raise ValueError("an advance list needs the qualifying segment plan")
        if not isinstance(segment, str):
            raise ValueError("segment is a segment label")
        seg = next((s for s in segments if quali_ranking.label_key(s["label"]) == quali_ranking.label_key(segment)),
                   None)
        if seg is None:
            raise ValueError("unknown segment")
        if seg.get("error") or "top" not in (seg.get("entrants") or {}):
            raise ValueError(f"{seg['label']} has no advance rule")
        names = None if clear else _advance_entries(entries, seg, ctx.get("roster") or {})
        label, pick = seg["label"], self._pick_id()
        with self._lock:
            proposal = self._proposal(seg, segments, pick, None, ctx.get("roster"))
            with self._quali_file_lock:
                lists = self._advance_lists(pick)
                for k in [k for k in lists if quali_ranking.label_key(k) == quali_ranking.label_key(label)]:
                    del lists[k]
                by_key = (pick, quali_ranking.label_key(label))
                if clear:
                    self._quali_advanced_by.pop(by_key, None)
                else:
                    lists[label] = names
                    self._quali_advanced_by[by_key] = str(who)[:80]
                self._store_lists(pick, segments, lists)
            if clear:
                self._log(who, "quali_advance_clear", segment=label)
            else:
                self._log(who, "quali_advance", segment=label, entries=names, differs=names != proposal)
        return self.standings()

    def _store_lists(self, pick, segments, lists):
        """Write the advance lists into the layout's stored plan; without one yet the
        next result write takes them. Under _quali_file_lock."""
        if not pick:
            return
        try:
            qualifying_result.set_advanced(self._quali_result_path(), pick, _plan_lists(segments, lists))
        except qualifying_result.Refused:
            pass  # no stored plan yet: the next qualifying result write carries the lists
        except OSError as e:
            LOG.warning("advance list not saved: %s", e)

    def _proposal(self, seg, segments, pick, live, roster):
        """quali_ranking.proposal over the stored times of `pick` and the `roster`'s
        classes; the segment on air takes the `live` ranking {label: rows} while the
        result has none. Under the lock."""
        path = self._quali_result_path()
        times = self._cached(path, ("times", pick), lambda: qualifying_result.times(path, pick)) if pick else {}
        times = dict(times)
        for label, rows in (live or {}).items():
            if not any(quali_ranking.label_key(k) == quali_ranking.label_key(label) for k in times):
                times[label] = {r["entry"]: (r["best_ms"], None) for r in rows}
        with self._quali_file_lock:
            lists = dict(self._advance_lists(pick))
        return quali_ranking.proposal(seg, segments, times, lists, _roster_classes(roster))

    def _advance_view(self, ctx, live_rows):
        """The desks' `quali_advance`: each advance segment that follows the segment on
        air or one before it and is not on air yet, with its proposal and the confirmed
        list. Under the lock."""
        segments = ctx.get("quali_segments") or []
        if ctx.get("mode") != "qualifying" or not quali_plan.has_plan(segments) or not ctx.get("segment"):
            return []
        keys = [quali_ranking.label_key(s["label"]) for s in segments]
        on = quali_ranking.label_key(ctx["segment"])
        if on not in keys:
            return []
        ran = set(keys[:keys.index(on) + 1])
        roster, pick = ctx.get("roster") or {}, self._pick_id()
        out = []
        for seg in segments[keys.index(on) + 1:]:
            rule = seg.get("entrants") or {}
            if seg.get("error") or "top" not in rule \
                    or not any(quali_ranking.label_key(n) in ran for n in rule["of"]):
                continue
            proposal = self._proposal(seg, segments, pick, {ctx["segment"]: live_rows or []}, roster)
            with self._quali_file_lock:
                lists = self._advance_lists(pick)
                confirmed = next((list(v) for k, v in lists.items()
                                  if quali_ranking.label_key(k) == quali_ranking.label_key(seg["label"])), None)
            out.append({"segment": seg["label"], "top": rule["top"], "of": list(rule["of"]),
                        "class": seg.get("class") or "", "proposal": proposal, "confirmed": confirmed,
                        "differs": confirmed is not None and confirmed != proposal,
                        "by": self._quali_advanced_by.get((pick, quali_ranking.label_key(seg["label"])))
                        if confirmed is not None else None,
                        "entries": quali_plan.entrants(dict(seg, entrants=None), roster)})
        return out

    def open_recording(self):
        """Open the recording off the tick path, in race mode only; a failure backs off."""
        self._rec_allowed = True
        if self._recording_dir and self._enabled():
            self._guarded(self._recorder)
        with self._lock:
            if self._state_pending and self._race is not None and not self._race._cars:
                self._race = None                  # rebuilt with the kept state at its next use

    def _wall_red(self, standings):
        """Add `silent_wall`, when the lobby went silent, to the red flag of `standings`
        and `point_wall`, the restart point, to its restart grid, both in wall time: the
        desks and the recording speak wall time, the race its own clock."""
        offset = self._wall() - self._clock()
        red, grid = standings.get("red_flag"), standings.get("restart")
        if red and red.get("silent_at") is not None:
            red["silent_wall"] = round(red["silent_at"] + offset, 1)
        if grid:
            grid["point_wall"] = None if grid.get("point") is None else round(grid["point"] + offset, 1)

    def _observe(self, standings, classes=None, generation=None, epoch=None, laps=(), sets=None):
        """Feed the recorder its standings and the timed `laps`; a recording failure never
        stops the tick. Standings read before a new event (`epoch`) never reach its recorder."""
        if self._rec is None and (not self._rec_allowed or self._clock() < self._rec_retry):
            return

        def feed():
            rec = self._recorder()
            if epoch is None or epoch == self._event_epoch:
                rec.observe(standings, self._compound_codes, self._wall(), classes, generation, sets)
                rec.add_laps(laps)
        self._guarded(feed)

    def _guarded(self, fn):
        """Run fn; any failure is logged once and backs off RECORDING_RETRY_S."""
        try:
            fn()
            self._rec_failing = False
        except Exception as e:
            self._rec_retry = self._clock() + RECORDING_RETRY_S
            if not self._rec_failing:
                self._rec_failing = True
                LOG.warning("race recording unavailable: %s", e.__cause__ or e)

    def _compound_codes(self):
        saved = _saved_compounds(_actions_path_for(self._path))
        return {e: v.get("code") for e, v in saved.items() if isinstance(v, dict)}

    def _recorder(self):
        """The open recorder, opening it when needed; RuntimeError when that fails."""
        if not self._recording_dir or not self._rec_allowed:
            raise RuntimeError("recording unavailable")
        with self._rec_lock:
            if self._rec is None:
                try:
                    store = race_recording.open_current(self._recording_dir, self._wall())
                    self._rec = race_recording.Recorder(
                        store, race_recording.Writer(store), self._wall)
                except _STORE_ERRORS as e:
                    raise RuntimeError("recording unavailable") from e
            return self._rec

    def _open_recorder(self):
        """The recorder for a read: None while none is open (never opens one here);
        RuntimeError while opening it fails."""
        if not self._recording_dir:
            raise RuntimeError("recording unavailable")
        if self._rec is None and self._rec_failing:
            raise RuntimeError("recording unavailable")
        return self._rec

    def _acting_recorder(self):
        """The recorder for an action: opened in race mode, else only when already open."""
        rec = self._open_recorder()
        if rec is None and self._enabled():
            rec = self._recorder()
        return rec

    def recording_status(self):
        rec = self._open_recorder()
        if rec is None:
            return {"running": False, "available": True, "started_by": None,
                    "started_at": None, "span": None, "events": [], "dropped": 0, "failed": 0}
        return rec.status()

    def recording_start(self, who):
        """Start by hand; NotRaceMode outside race mode."""
        if not self._recording_dir:
            raise RuntimeError("recording unavailable")
        if not self._enabled():
            raise NotRaceMode("recording runs in race mode only")
        out = self._recorder().start(who)
        self._audit(who, "recording_start")
        return out

    def recording_stop(self, who):
        rec = self._acting_recorder()
        out = rec.stop(who) if rec else {"running": False, "started_by": None, "started_at": None}
        self._audit(who, "recording_stop")
        return out

    def recording_decide(self, who, event_id, decision):
        """Confirm or dismiss a disconnect event; ValueError for a bad id or decision."""
        if isinstance(event_id, bool) or (isinstance(event_id, float) and not event_id.is_integer()):
            raise ValueError("event id must be a whole number")
        try:
            event_id = int(event_id)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("event id must be a whole number") from None
        if not isinstance(decision, str):
            raise ValueError("decision must be confirm or dismiss")
        rec = self._acting_recorder()
        if rec is None:
            raise KeyError(event_id)
        if decision == "dismiss":
            ev = rec.event(event_id)
            if ev is not None and ev.get("state") == "confirmed":     # it would let a stopped estimate go
                with self._lock:
                    why = self._current().thaw_refusal(ev.get("entry"))
                if why:
                    raise ValueError(why)
        ev = rec.decide(who, event_id, decision)
        self._audit(who, "dc_" + decision, event=event_id, entry=ev.get("entry"))
        if decision == "dismiss":
            dc = self._confirmed_dc()
            with self._lock:
                if ev.get("entry") not in dc:
                    self._current().thaw_dc(ev.get("entry"))
        return ev

    def hand_dc(self, who, entry, seconds=0):
        """Race Control's DC of `entry`, `seconds` before now: a confirmed recording event
        like a confirmed suspicion, and an estimated car's distance stops there. Dismissing
        the event withdraws it. On a car whose DC is already confirmed it only stops a
        running estimate, as after a relay restart, which loses the stopped distance."""
        entry = _entry_name(entry)
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
                or not math.isfinite(seconds) or not 0 <= seconds <= MAX_DC_EARLIER_S:
            raise ValueError(f"seconds is a number from 0 to {int(MAX_DC_EARLIER_S)}")
        seconds = float(seconds)
        rec = self._acting_recorder()
        if rec is None:
            raise RuntimeError("recording unavailable")
        roster = self._context().get("roster") or {}
        confirmed = entry in self._confirmed_dc()
        with self._lock:
            self._unfrozen()
            race = self._current()
            self._set_roster(race, roster)
            now = self._clock()
            row = next((r for r in race.standings(now)["entries"] if r["entry"] == entry), None)
            if row is None:
                raise ValueError("that entry is not in the race")
            if row["status"] == "retired":
                raise ValueError("a retired car takes no DC")
            if row["finished"]:
                raise ValueError("a finished car takes no DC")
            if confirmed and row["estimate"] is not None and row["estimate"]["frozen"]:
                raise ValueError("that car's DC is recorded and its estimate stopped")
            event = None
            if not (confirmed and row["estimate"] is not None and not row["estimate"]["frozen"]):
                sending = row["quiet_s"] is not None and row["quiet_s"] <= race_distance.NO_DATA_S
                event = rec.record_dc(who, entry, row["driver"], self._wall() - seconds, sending=sending)["id"]
            race.dc_estimate(entry, now - seconds, now)
            self._log(who, "dc_hand", entry=entry, seconds=seconds, event=event)
        return {**self.standings(), "dc_event": event}

    def _audit(self, who, action, **fields):
        with self._lock:
            self._log(who, action, **fields)

    def recording_at(self, t_wall):
        rec = self._open_recorder()
        try:
            return rec.sample_at(t_wall) if rec else None
        except _STORE_ERRORS as e:
            raise RuntimeError("recording unavailable") from e

    def recording_csv(self):
        """The whole CSV as a list of rows (read here, so a store error is a RuntimeError)."""
        rec = self._open_recorder()
        try:
            return list(rec.csv_rows()) if rec else [list(race_recording.CSV_HEADER)]
        except _STORE_ERRORS as e:
            raise RuntimeError("recording unavailable") from e

    def dashboard(self, audience="tower"):
        """The newest snapshot at least the audience's delay old: none for the cockpit
        (`live`), `delay_s` for the tower and the on-air pages, `public_delay_s` for the
        public timing. While the delay has not passed yet the public timing is empty and the
        others get the oldest one. The display settings are the current ones."""
        if audience not in AUDIENCE_DELAY:
            raise ValueError("audience is live, tower or public")
        settings = self._settings()
        delay = settings[AUDIENCE_DELAY[audience]] if AUDIENCE_DELAY[audience] else 0
        with self._lock:
            if audience == "tower" and self._tower is not None \
                    and not (self._tower_feed is None and self._tower == self._tower_goal):
                delay = round(self._tower, 1)   # gliding or following a feed; else the setting as set
            if not self._snapshots:
                return None
            cutoff = self._clock() - delay
            if audience == "public" and self._snapshots[0][0] > cutoff:
                return {"v": 1, "mode": self._snapshots[0][1].get("mode"), "entries": [], "delay_s": delay}
            chosen = self._snapshots[0][1]
            for t, snap in self._snapshots:
                if t <= cutoff:
                    chosen = snap
                else:
                    break
        return dict(chosen, visible=settings["visible"], delay_s=delay, show=self._show(settings))

    def _show(self, settings):
        return {"compound": settings["show_compound"], "fuel": settings["show_fuel"],
                "last_lap_s": read_league(self._league)["last_lap_s"]}

    def log(self, who, action, **fields):
        """Audit an action taken outside the race (a disconnect, a cover change)."""
        with self._lock:
            self._log(who, action, **fields)
        return self.standings()

    def _log(self, who, action, **fields):
        """Audit one action (best-effort) and remember it for the desks."""
        record = dict({"ts": self._wall(), "who": str(who)[:80], "action": action}, **fields)
        self._last_action = {k: record[k] for k in ("ts", "who", "action")}
        try:
            with open(audit_path_for(self._path), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError:
            pass  # the audit log never blocks a race action

    def _save_actions(self, update):
        path = _actions_path_for(self._path)
        self._file_cache.clear()
        doc = _read_json(path)
        update(doc)
        _write_json(path, doc)

    def update(self, reg, sample):
        if not self._enabled():
            return
        with self._lock:
            race = self._current()
            race.update(reg["entry"], reg["conn"], reg["name"],
                        dict(sample, t=sample.get("mono", self._clock())))
            used = race.take_used_rejoins()
            if used:
                def update(doc):
                    doc["rejoin"] = sorted(set(doc.get("rejoin") or []) - set(used))
                    doc["rejoin_lead"] = sorted(set(doc.get("rejoin_lead") or []) - set(used))
                self._save_actions(update)
                for entry in used:
                    self._log("race", "rejoin_used", entry=entry)
            for entry in race.take_ended_estimates():
                self._log("race", "estimate_end", entry=entry)
            for entry in race.take_dropped_estimates():
                self._log("race", "estimate_end", entry=entry, reason="car_sending")
            for entry in race.take_early_exits():
                self._log("race", "early_exit", entry=entry)
            for entry in race.take_session_doubts():
                self._log("race", "session_doubt", entry=entry)
            self._keep_crash(race)
            self._keep_lobbies(race)
            self._keep_early(race)

    def _keep_early(self, race):
        """Keep the open early box exits and the early cars passed over for the old car in
        the actions file once they changed (under the lock), so a relay restart keeps
        each team waiting for Race Control; a failed write is taken again at the next check."""
        marks = (race.early_marks(), race.passed_marks())
        if marks == self._early_saved:
            return

        def update(doc):
            for key, value in zip(("early", "passed"), marks, strict=True):
                if value:
                    doc[key] = value
                else:
                    doc.pop(key, None)
        try:
            self._save_actions(update)
        except OSError as exc:
            LOG.warning("early box exits not saved: %s", exc)
            return
        self._early_saved = marks

    def _keep_lobbies(self, race):
        """Keep each team's lobby in the actions file once a change moved one (under the
        lock), so a rebuilt race keeps the final lobby; a failed write is taken again at
        the next check."""
        if race.take_lobbies_changed():
            self._lobbies_dirty = True
        if not self._lobbies_dirty:
            return
        lobbies = race.lobbies()
        start = race.lobby_start
        since = None if start is None else start + self._wall() - self._clock()

        def update(doc):
            doc["lobbies"] = lobbies
            doc["lobby_since"] = since
        try:
            self._save_actions(update)
        except OSError as exc:
            if not self._lobbies_failing:
                LOG.warning("driver change lobbies not saved: %s", exc)
            self._lobbies_failing = True
            return
        self._lobbies_dirty = self._lobbies_failing = False

    def standings(self):
        ctx = self._context()
        with self._lock:
            race = self._current()
            self._set_roster(race, ctx.get("roster") or {})
            self._set_planned(race, ctx)
            class_laps = self._class_counts(ctx.get("roster") or {}, race)
            race.set_class_laps(class_laps)
            named = _named_classes(ctx.get("roster") or {})
            out = race.standings(self._clock())
            if out["classes"]:
                colors = _class_colors(ctx.get("roster") or {})
                out["class_colors"] = {name: colors.get(name, "") for name in out["classes"]}
                out["class_fastest"] = {name: self._shown_lap(race, race.fastest_by_class.get(name), ctx.get("roster") or {})
                                        for name in out["classes"]}
            if out["fastest"]:
                fl = out["fastest"]
                out["fastest"] = dict(fl, driver=race.display_name(fl["entry"], fl["driver"]))
            advance = []
            if ctx.get("mode") == "qualifying":
                out["mode"], out["segment"] = "qualifying", ctx.get("segment")
                out["qualifying"], out["quali_classes"] = self._quali(
                    ctx, race, ctx.get("roster") or {}, _saved_compounds(_actions_path_for(self._path)))
                advance = self._advance_view(ctx, out["qualifying"])
            pick_id = self._race_pick
            self._lapse_question(race)
            question = self._crash_question
            if ctx.get("mode") != "qualifying":
                self._go_sync(race)
                out["go"] = {"rows": self._go.rows(self._wall()), "early_s": go_countdown.EARLY_S}
            grid = self._grid(ctx.get("roster") or {}) \
                if self._grid_open(out["state"]) and ctx.get("mode") != "qualifying" else None
        self._mark_dc(out["entries"])
        if (out.get("restart") or {}).get("hold"):
            for row in out["entries"]:             # the desks' Gap column keeps the frozen gap; viewers read the dashboard
                if row["waiting"]:
                    for gap, frozen in (("gap_s", "gap_time_s"), ("class_gap_s", "class_gap_time_s")):
                        if row[gap] is None and row[frozen] is not None:
                            row[gap] = row[frozen]
        self._wall_red(out)
        out["crash_question"] = None if question is None else {k: question[k] for k in ("crash", "by", "at", "mode")}
        with self._lock:
            served, goal, feed, corr = self._tower, self._tower_goal, self._tower_feed, self._tower_corr
        out["tower_delay"] = {"served_s": None if served is None else round(served, 1),
                              "target_s": None if goal is None else round(goal, 1), "feed": feed,
                              "correction_s": corr if feed else None}
        public_s = read_settings(self._path).get("public_delay_s", 30)
        out["public_floor"] = public_delay_floor(None if goal is None else round(goal, 1),
                                                 self._floor_s(), public_s)
        out.update(settings=read_settings(self._path), track=pick_id,
                   compounds=_saved_compounds(_actions_path_for(self._path)),
                   tyre_sets=self._tyres.summaries(), tyre_restart=self._tyre_restart(race),
                   driver_overrides=_override_list(_saved_overrides(_actions_path_for(self._path))),
                   quali_overrides=_saved_quali(_actions_path_for(self._path), ctx.get("segment")),
                   quali_laps=_saved_quali_laps(_actions_path_for(self._path), ctx.get("segment")),
                   class_laps=class_laps,
                   lap_classes=sorted(named, key=str.lower) if len(named) >= 2 else [],
                   league=read_league(self._league), last_action=self._last_action,
                   start_armed=self._start_armed, race_started=self._race_started,
                   start_unlock=self._unlock, start_timer=self._start_timer, grid=grid,
                   safety_car=self.safety_car_state(),
                   quali_result_unsaved=self._quali_unsaved if ctx.get("mode") == "qualifying" else None,
                   quali_advance=advance)
        return out

    def newest(self):
        """The newest dashboard snapshot as it was taken; None before the first tick."""
        with self._lock:
            return self._snapshots[-1][1] if self._snapshots else None

    def live(self):
        """The newest dashboard snapshot, undelayed, each race row with its best counted
        lap; None before the first tick. The league service's live state is cut from it."""
        with self._lock:
            if not self._snapshots:
                return None
            snap = self._snapshots[-1][1]
            if snap.get("mode") == "qualifying":
                return snap
            best = self._current().best_laps()
            fastest = self._race.fastest
        held = bool(snap.get("red_flag"))          # the order only under the red flag, here too
        return dict(snap, entries=[dict({k: v for k, v in r.items() if k != "best_lap_ms"},
                                        best_ms=None if held and not r.get("finished")
                                        else _best_lap(best, fastest, r["entry"]))
                                   for r in snap.get("entries") or ()])

    def race_state(self):
        """The race state of the newest dashboard snapshot; None before one or in qualifying."""
        with self._lock:
            return self._snapshots[-1][1].get("state") if self._snapshots else None

    def result_source(self):
        """What a league result is built from (#1254): the classification now with the
        roster's number and team and each car's best counted lap, the confirmed fastest
        lap with its team, the track, the recording's start and its confirmed disconnects."""
        st = self.standings()
        roster = self._context().get("roster") or {}
        with self._lock:
            best = self._current().best_laps()
            fastest = self._race.fastest
        shown = None
        if st["fastest"]:
            shown = dict(st["fastest"], team=(roster.get(st["fastest"]["entry"]) or {}).get("cupTeam") or "")
        rows = []
        for i, r in enumerate(st["entries"]):
            info = roster.get(r["entry"]) or {}
            row = {"pos": i + 1, "entry": r["entry"], "number": info.get("number") or "",
                   "driver": r["driver"], "team": info.get("cupTeam") or "",
                   "best_ms": _best_lap(best, fastest, r["entry"])}
            row.update({k: r.get(k) for k in _RESULT_ROW})
            if st["classes"]:
                row.update({"class": r.get("class"), "class_pos": r.get("class_pos")})
            rows.append(row)
        try:
            rec = self.recording_status()
        except RuntimeError:
            rec = {"started_at": None, "events": []}
        pick = self._pick() or {}
        return {"state": st["state"], "track_name": pick.get("track") or None, "entries": rows,
                "fastest": shown, "started_at": rec["started_at"],
                "disconnects": [e for e in rec["events"] if e.get("state") == "confirmed"],
                "audit_path": audit_path_for(self._path)}

    def start_unlock(self):
        """The director's pending unlock ("fresh" or "keep"), else None."""
        with self._lock:
            return self._unlock

    def unlock_start(self, who, timer):
        """The director opens Race start once, also while a race is under way. `timer`:
        "fresh" (the caller resets the race timer, the next race starts it again) or
        "keep" (the next Race start passes a started timer and leaves it alone)."""
        if timer not in UNLOCK_TIMER:
            raise ValueError("timer is fresh or keep")
        with self._lock:
            self._log(who, "race_start_unlock", timer=timer)
            self._race_started, self._unlock, self._start_timer = False, timer, timer != "keep"
            self._start_gen += 1
            self._save_start_state()
        return self.standings()

    def _save_counted(self):
        """Persist that the race counted (under the lock); a failed write is taken again at the next tick."""
        def update(doc):
            doc["race_counted"] = True
        try:
            self._save_actions(update)
        except OSError as exc:
            if not self._counted_failing:
                self._counted_failing = True
                LOG.warning("race counted mark not saved: %s", exc)
            return
        self._counted_unsaved = self._counted_failing = False

    def _save_start_state(self):
        """Keep the race lock and a pending unlock with the race actions (under the lock)."""
        def update(doc):
            doc.pop("race_started", None)
            doc.pop("start_unlock", None)
            if self._race_started:
                doc["race_started"] = True
            if self._unlock:
                doc["start_unlock"] = self._unlock
        self._save_actions(update)

    def race_started(self):
        """True once the race armed by Race start counts, until a reset or new event."""
        with self._lock:
            return self._race_started

    def start_generation(self):
        """Changes with every Race start, race reset and new event: a start taken
        under an older generation is void."""
        with self._lock:
            return self._start_gen

    def take_race_start(self):
        """(starts the timer, start generation) once when the race counts for the first
        time after Race start, else None; read under one lock."""
        with self._lock:
            due, self._start_due = self._start_due, False
            return (self._start_timer, self._start_gen) if due else None

    def mark_race_start(self):
        """Note in the audit log that a race starts counting; a league result's steward
        events begin here."""
        self._audit("race", "race_start")

    def recording_results(self):
        """The league results the open recording keeps; [] without one."""
        try:
            rec = self._open_recorder()
            return rec.results() if rec else []
        except (RuntimeError, *_STORE_ERRORS):
            return []

    def store_result(self, doc):
        """Keep a league result in the open recording; False without one or when it failed."""
        try:
            rec = self._open_recorder()
            return bool(rec and rec.store_result(doc))
        except RuntimeError:
            return False

    def safety_car_state(self):
        """The Safety Car Race Control sent out, {since, by, shown}, or None (#1579)."""
        sc = _read_json(_actions_path_for(self._path)).get("safety_car")
        return sc if isinstance(sc, dict) else None

    def safety_car(self, who, on, shown=(), kind="sc"):
        """Race Control's Safety Car (`kind` "sc") or Virtual Safety Car ("vsc") out or in.
        `shown` names what went on air with it. A press of the other kind while one is out
        replaces it; a press that changes nothing is not logged."""
        if kind not in ("sc", "vsc"):
            raise ValueError("kind is sc or vsc")
        with self._lock:
            cur = self.safety_car_state()
            if (cur is not None) != bool(on) or (on and cur.get("kind", "sc") != kind):
                def update(doc):
                    if on:
                        doc["safety_car"] = {"since": self._wall(), "by": str(who)[:80], "kind": kind,
                                             "shown": list(shown)}
                    else:
                        doc.pop("safety_car", None)
                self._save_actions(update)
                self._log(who, "safety_car", on=bool(on), **({"kind": kind, "shown": list(shown)} if on else {}))
        return self.standings()

    def red_flag(self, who, mode=None):
        """Hold the race. Without `mode` a race already held keeps its restart mode;
        otherwise the league default applies. Once the restart began the press only asks
        (`crash_question`): a new crash or the same restart again, see answer_crash."""
        mode = _mode(mode) if mode is not None else None
        league = read_league(self._league)["restart"]
        dc = sorted(self._confirmed_dc())      # before the lock: a DC confirmed after the press does not count
        top = self._recorded_crash()
        with self._lock:
            race = self._current()
            self._unfrozen()
            if race.crash_state(0.0) is None and self._saved_crash_waits():
                raise ValueError("the red flag of the relay restart waits for the track's line; "
                                 "press RED FLAG again once it is back")
            mode = mode or (race.restart_mode if race.red_flagged else league)
            if race.restart_begun():
                self._crash_question = {"crash": race.crash, "by": str(who)[:80], "at": self._wall(),
                                        "mode": mode, "dc": dc, "lobby": race.lobby}
                self._log(who, "red_flag_question", mode=mode, crash=race.crash)
            else:
                if race.crash_state(0.0) is None:
                    race.crash = max(race.crash, top)   # a lost crash state never reuses a recorded crash id
                self._log(who, "red_flag", mode=mode)
                race.red_flag(self._clock(), mode, dc=frozenset(dc))
                self._crash_question = None
                self._keep_crash(race)
                self._keep_early(race)
                self._lapse_rejoins(race, who)
        return self.standings()

    def _lapse_rejoins(self, race, who):
        """A red flag restart is every team's rejoin: open rejoin marks, manual GOs and
        rejoin countdowns lapse unsettled (under the lock)."""
        doc = _read_json(_actions_path_for(self._path))
        lapsed = set(doc.get("rejoin") or []) | set(doc.get("rejoin_lead") or []) | set(self._go.drop_rejoins())
        if not lapsed:
            return
        try:
            self._save_actions(lambda d: d.update(rejoin=[], rejoin_lead=[]))
        except OSError as exc:
            LOG.warning("the lapsed rejoin marks were not saved: %s", exc)
        for entry in sorted(lapsed):
            self._log(who, "rejoin_lapsed", entry=entry)
        self._go_sync(race)

    def _lapse_question(self, race):
        """The crash question ends unanswered when the next stint lobby begins or the race
        finishes (under the lock)."""
        question = self._crash_question
        if question is None:
            return
        if not race.finished and race.lobby == question.get("lobby", race.lobby):
            return
        self._crash_question = None
        self._log("race", "crash_question_lapsed", crash=question["crash"])

    def answer_crash(self, who, choice, crash):
        """Race Control's answer to the open crash question, "new" or "repeat", with
        the press's mode and the DCs confirmed before the press. CrashAnswered when no
        question about `crash` is open."""
        if choice not in ("new", "repeat"):
            raise ValueError("choice is new or repeat")
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        with self._lock:
            race = self._current()
            self._lapse_question(race)
            question = self._crash_question
            if question is None or question["crash"] != crash:
                raise CrashAnswered("the crash question is already answered")
            self._log(who, "red_flag", mode=question["mode"], crash=choice)
            race.red_flag(self._clock(), question["mode"], dc=frozenset(question["dc"]), crash=choice)
            self._crash_question = None
            self._keep_crash(race)
            self._keep_early(race)
            self._lapse_rejoins(race, who)
        return self.standings()

    def restart_point(self, who, t_wall, crash):
        """Race Control's restart point: every held car of crash `crash` goes back to the
        recorded standings nearest the wall time `t_wall`. ValueError, with nothing
        changed, without a usable sample there or for another crash."""
        if isinstance(t_wall, bool) or not isinstance(t_wall, (int, float)) or not math.isfinite(t_wall):
            raise ValueError("time is a number")
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        sample = self.recording_at(t_wall)
        if sample is None or abs(sample["t"] - t_wall) > PICK_SLACK_S:
            raise ValueError("the recording has no standings at that moment")

        def num(v):
            return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)
        rows = {}
        for r in sample.get("rows") or ():
            if isinstance(r, dict) and isinstance(r.get("entry"), str) and num(r.get("distance_m")):
                fix = r.get("correction_m") if num(r.get("correction_m")) else 0.0
                rows[r["entry"]] = (r["distance_m"] - fix, r["gap_time_s"] if num(r.get("gap_time_s")) else None)
        if not rows:
            raise ValueError("that sample carries no race distance")
        with self._lock:
            race = self._current()
            if race.crash != crash:
                raise ValueError("that crash is not the red flag on now")
            race.restart_point(sample["t"] - (self._wall() - self._clock()), rows, who)
            self._log(who, "restart_point", time=sample["t"], crash=crash)
            self._keep_crash(race)
        return self.standings()

    def restart_order(self, who, order, rev, crash):
        """Race Control's restart order of the held cars of crash `crash` against the
        grid revision `rev` the desk saw; RestartOrderStale for another crash or an older
        revision, ValueError when it does not apply."""
        if not isinstance(order, list) or len(order) > MAX_ORDER:
            raise ValueError(f"order is a list of at most {MAX_ORDER} entries")
        names = [_entry_name(e) for e in order]
        if type(rev) is not int:
            raise ValueError("rev is a whole number")
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        with self._lock:
            race = self._current()
            if race.crash != crash:
                raise RestartOrderStale("that crash is not the red flag on now")
            race.set_restart_order(names, rev)
            self._log(who, "restart_order", order=names)
            self._keep_crash(race)
        return self.standings()

    def restart_stint(self, who, next_stint, crash):
        """Race Control's restart stint of crash `crash`: its own stint, or with
        `next_stint` the next one, where each running team's next driver takes over at
        the restart. ValueError, with nothing changed, when it does not apply."""
        if not isinstance(next_stint, bool):
            raise ValueError("next is true or false")
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        with self._lock:
            race = self._current()
            if race.crash != crash:
                raise ValueError("that crash is not the red flag on now")
            race.set_restart_stint(next_stint)
            self._log(who, "restart_stint", stint=race.restart_stint, crash=crash)
            self._keep_crash(race)
        return self.standings()

    def end_red_flag(self, who, crash):
        """Race Control ends the race under the red flag of crash `crash`: the standings
        shown under the flag are the result. ValueError, with nothing changed, outside
        that red flag or once its restart began."""
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        with self._lock:
            race = self._current()
            if race.crash != crash or not race.red_flagged:
                if race.result_frozen:
                    raise ValueError("the race has finished")
                raise ValueError("that crash is not the red flag on now")
            race.end_red_flag(self._clock())
            self._log(who, "red_flag_end", crash=crash)
            self._keep_crash(race)
        return self.standings()

    def red_flag_out(self):
        """Whether a red flag holds the race now."""
        with self._lock:
            return self._current().red_flagged

    def result_frozen(self):
        """Whether the race ended under the red flag."""
        with self._lock:
            return self._current().result_frozen

    def _unfrozen(self):
        """ValueError once the race ended under the red flag; under the lock."""
        if self._current().result_frozen:
            raise ValueError(RESULT_FROZEN)

    def grid(self):
        """The starting grid: {source, order, quali}. The qualifying result of the
        race's layout orders the cars with a time and the finalists without one, the
        other roster entries follow in roster order. `quali` is the time that placed
        each car."""
        roster = self._context().get("roster") or {}
        with self._lock:
            self._current()
            return self._grid(roster)

    def _grid_open(self, state):
        """Whether the viewers show the starting grid: the race waits and has not counted since its last reset."""
        return state in GRID_STATES and not self._race_counted

    def _cached(self, path, pick, load):
        """`load()` again only when the file at `path` changed; under the lock."""
        key = _file_key(path)
        hit = self._file_cache.get((path, pick))
        if hit is not None and hit[0] == key:
            return hit[1]
        value = load()
        self._file_cache[(path, pick)] = (key, value)
        return value

    def _grid(self, roster):
        """`grid()` under the lock, after `_current()`."""
        pick_id = self._race_pick if isinstance(self._race_pick, str) else None
        quali_path = qualifying_result.path_in(os.path.dirname(os.path.abspath(self._path)))
        result = self._cached(quali_path, pick_id, lambda: qualifying_result.read(quali_path, pick_id)) \
            if pick_id else None
        # A finalist without a time keeps its place; a car without any time follows in roster order.
        placed = [r for r in (result or {}).get("rows") or ()
                  if r["entry"] in roster and (r["best_ms"] is not None or (r.get("stage") or 1) > 1)]
        quali = {r["entry"]: r["best_ms"] for r in placed if r["best_ms"] is not None}
        head = [r["entry"] for r in placed]
        order = list(head)
        knockout = any(r.get("stage") for r in placed)
        for e in roster:
            if e in head:
                continue
            cls = (roster[e] or {}).get("carClass") if knockout else None
            # A knockout grid ranks each class on its own, so a car without a time closes its class.
            at = max((i for i, o in enumerate(order) if cls and (roster[o] or {}).get("carClass") == cls), default=None)
            order.insert(len(order) if at is None else at + 1, e)
        out = {"source": "qualifying" if head else "none", "order": order, "quali": quali}
        if knockout:
            out["stage"] = {r["entry"]: r.get("stage") for r in placed}
        return out

    def set_restart_mode(self, who, mode):
        mode = _mode(mode)
        with self._lock:
            race = self._current()
            race.set_restart_mode(mode)
            self._log(who, "restart_mode", mode=mode)
            self._keep_crash(race)
        return self.standings()

    def release(self, who):
        with self._lock:
            race = self._current()
            race.release(self._clock())
            self._log(who, "release")
            self._keep_crash(race)
        return self.standings()

    def set_compound(self, who, entry, code):
        """Set an entry's tyre compound (one of COMPOUNDS) or clear it with None. It
        holds through driver changes; the last change wins and carries its author."""
        entry = _entry_name(entry)
        if code is not None and code not in COMPOUNDS:
            raise ValueError("compound is one of " + ", ".join(COMPOUNDS) + " or null")
        now = self._wall()

        def update(doc):
            done = doc.get("compounds") if isinstance(doc.get("compounds"), dict) else {}
            if code is None:
                done.pop(entry, None)
            elif entry in done or len(done) < MAX_QUALI:
                done[entry] = {"code": code, "who": str(who)[:80], "ts": now}
            else:
                raise ValueError(f"at most {MAX_QUALI} entries carry a compound")
            doc["compounds"] = done
        with self._lock:
            self._save_actions(update)
            self._log(who, "compound", entry=entry, code=code)
            self._current()
            if self._tyres.set_compound(entry, code):
                self._tyres_unsaved = True         # a failed write is taken again at the next tick
                self._save_tyres()
                self._tyres_unsaved = False
        return self.standings()

    def _take_tyres(self, race, st, compounds):
        """Count the tyre sets of the race's new tyre events into the ledger."""
        codes = {e: v["code"] for e, v in compounds.items()}
        rows = [{"entry": r["entry"], "status": r["status"], "estimate": r.get("estimate")} for r in st["entries"]]
        self._mark_dc(rows)
        if self._tyres.observe(st["entries"], st["state"] in COUNTING, codes,
                               lambda: self._tyre_restart(race)["new"],
                               {r["entry"] for r in rows if r["status"] == "dc"}):
            self._tyres_unsaved = True
        if not self._tyres_unsaved:
            return
        try:
            self._save_tyres()
        except OSError as exc:
            if not self._tyres_failing:
                self._tyres_failing = True
                LOG.warning("tyre sets not saved: %s", exc)
            return                                 # taken again at the next tick
        self._tyres_unsaved = self._tyres_failing = False

    def _save_tyres(self):
        doc = self._tyres.doc()
        self._save_actions(lambda d: d.__setitem__("tyre_sets", doc))

    def _tyre_restart(self, race):
        """{crash, new}: whether the red flag restart on now counts a new tyre set (the default)."""
        saved = _read_json(_actions_path_for(self._path)).get("tyre_restart")
        same = isinstance(saved, dict) and saved.get("crash") == race.crash and saved.get("new") is False
        return {"crash": race.crash, "new": not same}

    def set_restart_tyres(self, who, new, crash):
        """Race Control's tyre choice for the restart of crash `crash`: a new set (the
        default) or the same set. ValueError, with nothing changed, when it does not apply."""
        if not isinstance(new, bool):
            raise ValueError("new is true or false")
        if type(crash) is not int:
            raise ValueError("crash is a whole number")
        with self._lock:
            race = self._current()
            if race.crash != crash:
                raise ValueError("that crash is not the red flag on now")
            self._save_actions(lambda d: d.__setitem__("tyre_restart", {"crash": crash, "new": new}))
            self._log(who, "restart_tyres", new=new, crash=crash)
        return self.standings()

    def decide_tyres(self, who, entry, index, change, code=None):
        """Race Control's decision on tyre set `index` of `entry`: a stop's tyre change to
        `code` or no change, another set's compound. ValueError, with nothing changed, otherwise."""
        entry = _entry_name(entry)
        with self._lock:
            self._current()
            self._tyres.decide(entry, index, change, code)
            self._tyres_unsaved = True
            self._save_tyres()
            self._tyres_unsaved = False
            self._log(who, "tyre_set", entry=entry, index=index, change=change, code=code)
        return self.standings()

    def set_quali(self, who, entry, ms=None, clear=False):
        """Correct an entry's time in the running qualifying segment: `ms` replaces
        its best lap, None deletes it, `clear` drops the correction and the added
        laps, so only GT7's laps count."""
        entry = _entry_name(entry)
        if not clear and ms is not None and (type(ms) is not int or not 0 < ms < MAX_LAP_MS):
            raise ValueError("ms is a lap time in milliseconds, or null to delete it")
        segment = _segment_key(self._context().get("segment"))

        def update(doc):
            raw = doc.get("qualifying") if isinstance(doc.get("qualifying"), dict) else {}
            done = raw.get(segment) if isinstance(raw.get(segment), dict) else {}
            if clear:
                done.pop(entry, None)
                added = doc.get("quali_laps")
                if isinstance(added, dict) and isinstance(added.get(segment), dict):
                    added[segment].pop(entry, None)
            elif entry in done or len(done) < MAX_QUALI:
                done[entry] = ms
            else:
                raise ValueError(f"at most {MAX_QUALI} qualifying corrections per segment")
            raw[segment] = done
            doc["qualifying"] = raw
        with self._lock:
            self._save_actions(update)
            self._log(who, "quali", entry=entry, **({"cleared": True} if clear else {"ms": ms}))
        return self.standings()

    def add_quali_lap(self, who, entry, ms):
        """Add one completed lap for an entry in the running qualifying segment, as GT7
        would send it: it is the last lap and, when faster, the best. A set or deleted
        time takes it when it is faster or the time was deleted."""
        entry = _entry_name(entry)
        if type(ms) is not int or not 0 < ms < MAX_LAP_MS:
            raise ValueError("ms is a lap time in milliseconds")
        segment = _segment_key(self._context().get("segment"))
        now = self._wall()

        def update(doc):
            raw = doc.get("quali_laps") if isinstance(doc.get("quali_laps"), dict) else {}
            done = raw.get(segment) if isinstance(raw.get(segment), dict) else {}
            cur = _quali_laps_of(doc, segment).get(entry)
            if cur is None and len(done) >= MAX_QUALI:
                raise ValueError(f"at most {MAX_QUALI} entries with added laps per segment")
            done[entry] = {"best": ms if cur is None else min(cur["best"], ms), "last": ms, "ts": now}
            raw[segment] = done
            doc["quali_laps"] = raw
            fixed = doc.get("qualifying")
            fixed = fixed.get(segment) if isinstance(fixed, dict) else None
            if isinstance(fixed, dict) and entry in fixed and not (type(fixed[entry]) is int and fixed[entry] <= ms):
                fixed[entry] = ms
        with self._lock:
            self._save_actions(update)
            self._log(who, "quali_lap", entry=entry, ms=ms)
        return self.standings()

    def _go_sync(self, race):
        """Follow the race on the GO countdowns (under the lock): audit each box exit that
        ends one, and keep the board in the actions file when it changed; a failed write
        is taken again at the next check."""
        wall = self._wall()
        off = wall - self._clock()
        restart = race.restart_go()
        if restart is not None:
            restart["cars"] = [dict(c, sent=None if c["sent"] is None else c["sent"] + off) for c in restart["cars"]]
        skip = {r["entry"] for r in self._go.rows(wall) if r["kind"] == "rejoin" and r["state"] in ("pending", "running")}
        change = race.change_go(self._clock(), skip)
        change = {k: {n: t + off for n, t in v.items()} for k, v in change.items()}
        for entry, early in self._go.sync(wall, restart, change):
            self._log("race", "go_out", entry=entry, early=early)
        if self._go.take_changed():
            self._go_dirty = True
        if not self._go_dirty:
            return
        state = self._go.state()

        def update(doc):
            if state:
                doc["countdown"] = state
            else:
                doc.pop("countdown", None)
        try:
            self._save_actions(update)
        except OSError as exc:
            if not self._go_failing:
                LOG.warning("GO countdowns not saved: %s", exc)
            self._go_failing = True
            return
        self._go_dirty = self._go_failing = False

    def go_time(self, who, entry, seconds):
        """Race Control's GO countdown time for `entry`: a held car's own seconds under a
        staggered restart (None: back to its grid delay), else a rejoin countdown (None
        removes it). Display only."""
        entry = _entry_name(entry)
        if seconds is not None:
            seconds = go_countdown.seconds_value(seconds)
        with self._lock:
            race = self._current()
            self._go_sync(race)
            self._go.set_seconds(entry, seconds, race.class_of(entry), self._wall())
            self._log(who, "go_time", entry=entry, seconds=seconds)
            self._go_sync(race)
        return self.standings()

    def go_manual(self, who, entry, on):
        """A leader's rejoin on Race Control's manual GO (`on`), or not: a GO row without a
        reference, and the team's rejoin counted from the lobby end. On also marks the rejoin."""
        entry = _entry_name(entry)
        if not isinstance(on, bool):
            raise ValueError("on is true or false")

        def update(doc):
            leads = set(doc.get("rejoin_lead") or [])
            (leads.add if on else leads.discard)(entry)
            doc["rejoin_lead"] = sorted(leads)
            if on:
                doc["rejoin"] = sorted(set(doc.get("rejoin") or []) | {entry})
        with self._lock:
            race = self._current()
            self._unfrozen()
            self._go_sync(race)
            if on:
                self._go.set_manual(entry, race.class_of(entry), self._wall())
            elif self._go.manual(entry):
                self._go.set_seconds(entry, None, race.class_of(entry), self._wall())
            self._save_actions(update)
            race.rejoin_lead(entry, on)
            if on:
                race.rejoin(entry, True)
            self._log(who, "go_manual", entry=entry, on=on)
            self._go_sync(race)
        return self.standings()

    def go_start(self, who, cls=None, entry=None):
        """Start by hand the waiting GO countdowns of class `cls` ("" without classes) or
        of `entry`, for a reference car whose telemetry is missing."""
        if (cls is None) == (entry is None):
            raise ValueError("start a class or an entry")
        if entry is not None:
            entry = _entry_name(entry)
        elif not isinstance(cls, str) or len(cls) > MAX_CLASS:
            raise ValueError(f"class is up to {MAX_CLASS} characters")
        with self._lock:
            self._go_sync(self._current())
            self._go.start(self._wall(), cls=cls, entry=entry)
            self._log(who, "go_start", **({"entry": entry} if entry is not None else {"class": cls}))
            self._go_sync(self._current())
        return self.standings()

    def go_given(self, who, entry):
        """Race Control gave `entry` the GO: its countdown ends."""
        entry = _entry_name(entry)
        with self._lock:
            self._go_sync(self._current())
            self._go.give(entry, self._wall())
            self._log(who, "go_given", entry=entry)
            self._go_sync(self._current())
        return self.standings()

    def rejoin(self, who, entry, on):
        entry = _entry_name(entry)
        if not isinstance(on, bool):
            raise ValueError("on is true or false")

        def update(doc):
            marks = set(doc.get("rejoin") or [])
            (marks.add if on else marks.discard)(entry)
            doc["rejoin"] = sorted(marks)
            if not on:
                doc["rejoin_lead"] = sorted(set(doc.get("rejoin_lead") or []) - {entry})
        with self._lock:
            self._unfrozen()
            self._save_actions(update)
            self._current().rejoin(entry, on)
            if not on:
                self._current().rejoin_lead(entry, False)
            self._log(who, "rejoin", entry=entry, on=on)
        return self.standings()

    def correct(self, who, entry, metres=0.0, pit_stops=0, reason=""):
        entry = _entry_name(entry)
        if isinstance(metres, bool) or not isinstance(metres, (int, float)) \
                or not math.isfinite(metres) or abs(metres) > MAX_CORRECTION_M:
            raise ValueError(f"metres is a number up to {int(MAX_CORRECTION_M)} either way")
        if type(pit_stops) is not int or abs(pit_stops) > MAX_PIT_CORRECTION:
            raise ValueError(f"pit_stops is a whole number up to {MAX_PIT_CORRECTION} either way")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > MAX_REASON:
            raise ValueError(f"a correction needs a reason of 1 to {MAX_REASON} characters")
        with self._lock:
            self._correct(who, entry, float(metres), pit_stops, reason.strip())
        return self.standings()

    def _correct(self, who, entry, metres, pit_stops, reason, held=None, **fields):
        """Save, apply and audit one correction; under the lock. `held` True adds it to the
        entry's open held gap, False closes that gap."""
        race = self._current()     # built before the save, or it takes the new correction from the file too
        def update(doc):
            done = doc.setdefault("corrections", {})
            prev = done.get(entry, [0.0, 0])
            done[entry] = [prev[0] + metres, prev[1] + pit_stops]
            gaps = doc.get("gaps") if isinstance(doc.get("gaps"), dict) else {}
            open_gap = _saved_gap(_actions_path_for(self._path), entry)
            if held:
                gaps[entry] = round(open_gap + metres, 1)
            elif held is False:
                gaps.pop(entry, None)
            elif open_gap and metres and (open_gap > 0) != (metres > 0):
                left = round(open_gap + metres, 1)   # a hand correction against the held gap uses it up
                if left and (left > 0) == (open_gap > 0):
                    gaps[entry] = left
                else:
                    gaps.pop(entry, None)
            if gaps or "gaps" in doc:
                doc["gaps"] = gaps
        self._save_actions(update)
        if held is not None:
            fields["held_gap"] = held
        race.correct(entry, metres, pit_stops)
        self._log(who, "correct", entry=entry, metres=metres, pit_stops=pit_stops, reason=reason, **fields)
        self._keep_crash(race)

    def estimate(self, who, entry, ref=None, seconds=None, clear=False, ahead=False):
        """Show the quiet `entry` `seconds` behind `ref`, or `ahead` of it, until its
        data returns, or `clear` it. Not persisted: a relay restart drops it. For a car
        that still sends, the metres that gap takes now become its held gap: a distance
        correction, saved and audited like any other, that Change now removes."""
        entry = _entry_name(entry)
        if clear:
            with self._lock:
                if not self._current().clear_estimate(entry):
                    raise ValueError("that entry has no estimate")
                self._log(who, "estimate", entry=entry, cleared=True)
            return self.standings()
        ref = _entry_name(ref)
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
                or not math.isfinite(seconds) or not 0 <= seconds <= MAX_ESTIMATE_S:
            raise ValueError(f"seconds is a number from 0 to {int(MAX_ESTIMATE_S)}")
        if not isinstance(ahead, bool):
            raise ValueError("ahead is true or false")
        seconds = float(seconds)
        roster = self._context().get("roster") or {}
        with self._lock:
            race = self._current()
            self._set_roster(race, roster)
            if race.sending(entry, self._clock()):
                self._hold_gap(who, race, entry, ref, seconds, ahead)
            else:
                race.estimate(entry, ref, seconds, self._clock(), ahead=ahead)
                self._log(who, "estimate", entry=entry, ref=ref, seconds=seconds, ahead=ahead)
        return self.standings()

    def _hold_gap(self, who, race, entry, ref, seconds, ahead):
        metres = round(race.gap_metres(entry, ref, seconds, self._clock(), ahead=ahead), 1)
        if abs(metres) > MAX_CORRECTION_M:
            raise ValueError(f"that gap moves the car more than {int(MAX_CORRECTION_M)} m")
        side = "ahead of" if ahead else "behind"
        self._correct(who, entry, metres, 0, f"{seconds:g} s {side} {ref}", held=True,
                      ref=ref, seconds=seconds, ahead=ahead)

    def retire(self, who, entry, on):
        """Mark a car retired (DNF) or undo it; persisted until a race reset."""
        entry = _entry_name(entry)
        if not isinstance(on, bool):
            raise ValueError("on is true or false")

        def update(doc):
            marks = set(_saved_retired(_actions_path_for(self._path)))
            if on and entry not in marks and len(marks) >= MAX_QUALI:
                raise ValueError(f"at most {MAX_QUALI} retirements")
            (marks.add if on else marks.discard)(entry)
            doc["retired"] = sorted(marks)
        with self._lock:
            self._log(who, "retire", entry=entry, on=on)
            self._save_actions(update)
            race = self._current()
            ended = race.retire(entry, on, self._clock())
            for other in ended:
                self._log(who, "estimate_end", entry=other, reason="reference_retired")
            self._keep_crash(race)
            self._keep_early(race)
        return self.standings()

    def set_driver_name(self, who, entry, name, driver=""):
        """Show `name` for the driver of `entry` registered as `driver` ("" for an entry
        without a sender); "" removes it. Names follow the sender registration rule."""
        entry = _entry_name(entry)
        if not _valid_name(driver, True, driver_invite.KNOWN_NAME):
            raise ValueError("driver is the registered name, or empty for an entry without a sender")
        name = name.strip() if isinstance(name, str) else name
        if not _valid_name(name, empty=True):
            raise ValueError("name is up to 24 letters, digits, spaces, _ . or -")

        def update(doc):
            saved = [o for o in _overrides_of(doc) if o[:2] != [entry, driver]]
            if name and len(saved) >= MAX_QUALI:
                raise ValueError(f"at most {MAX_QUALI} driver names")
            self._log(who, "driver_name", entry=entry, driver=driver, name=name)
            doc["driver_names"] = saved + ([[entry, driver, name]] if name else [])
        with self._lock:
            self._save_actions(update)
            self._current().set_driver_name(entry, driver, name)
        return self.standings()

    def override_change(self, who, entry, conn, anchor="now"):
        """Race Control's Change now: `anchor` "now", "stop" (the old car's box stop) or
        "exit" (the car's box exit) says from where the car counts."""
        entry = _entry_name(entry)
        with self._lock:
            self._unfrozen()
            race = self._current()
            held = _saved_gap(_actions_path_for(self._path), entry)
            done = race.override_change(entry, conn, self._clock(), anchor=anchor)
            if not done:
                raise ValueError("that connection is not a sender of this entry, "
                                 "or no finish line is known for it yet")
            self._log(who, "change", entry=entry, conn=conn, anchor=anchor)
            if held:
                self._correct(who, entry, -held, 0, "held gap removed by Change now", held=False)
            self._keep_lobbies(race)
            self._keep_early(race)
        return self.standings()

    def dismiss_early(self, who, entry):
        """Race Control keeps a team whose next car left its box early on its old car."""
        entry = _entry_name(entry)
        with self._lock:
            self._unfrozen()
            race = self._current()
            if not race.dismiss_early(entry):
                raise ValueError("that team has no early box exit to decide")
            self._log(who, "early_exit_dismiss", entry=entry)
            self._keep_early(race)
        return self.standings()

    def decide_session(self, who, entry, new):
        """Race Control's answer to a doubtful session signal of a team: `new` counts it as a
        new GT7 session, else its standings run on."""
        entry = _entry_name(entry)
        if type(new) is not bool:
            raise ValueError("new is true or false")
        with self._lock:
            self._unfrozen()
            if not self._current().decide_session(entry, new):
                raise ValueError("that team has no session change to decide")
            self._log(who, "session_new" if new else "session_same", entry=entry)
        return self.standings()

    def set_settings(self, changes, who="tailnet"):
        """Persist and apply; formation only matters before a car starts counting. A class
        lap count names a class of the event's roster."""
        if isinstance(changes, dict) and isinstance(changes.get("class_laps"), dict):
            named = {}
            for cls, n in changes["class_laps"].items():
                known = self.known_class(cls)
                if known is None:
                    raise ValueError("unknown class")
                named[known] = n
            changes = dict(changes, class_laps=named)
        saved = write_settings(self._path, changes)
        with self._lock:
            self._log(who, "settings", **validate(changes))
            race = self._current()
            race.formation = saved["formation"]
            race.finish_mode = saved["finish_mode"]
            if not race.multi_lobby:
                race.lap_count = saved["lap_count"]
        return saved

    @staticmethod
    def _clean_class_laps(counts):
        clean = {}
        for cls, laps in (counts.items() if isinstance(counts, dict) else ()):
            if isinstance(cls, str) and _text(cls.strip(), MAX_CLASS) and type(laps) is int \
                    and 0 < laps <= MAX_LAPS and len(clean) < MAX_CLASSES:
                clean[cls.strip()] = laps
        return clean

    def set_stints(self, count, final_laps, class_laps=()):
        """Endurance: the Schedule's `count` stint rows, one lobby each, whatever is on air:
        the last lobby is the final lobby over `final_laps` laps (None: no count), and
        `class_laps` holds each row's class lap counts ({class: GT7 lap count}). The relay
        passes them every tick."""
        rows = [self._clean_class_laps(c) for c in list(class_laps or ())[:race_distance.MAX_LOBBY]]
        with self._lock:
            self._stints = count if type(count) is int and count > 0 else None
            self._final_laps = final_laps if type(final_laps) is int and 0 < final_laps <= MAX_LAPS else None
            self._stint_class_laps = rows
            race = self._current()
            if race.multi_lobby:
                race.set_stints(self._stints, self._final_laps)

    def _class_counts(self, roster, race):
        """The class lap counts under the roster's class names, none outside class mode: in
        endurance the field lobby's stint row's, in a single lobby (and solo) the event setting's."""
        named = {" ".join(c.split()).lower(): c for c in _named_classes(roster)}
        if len(named) < 2:
            return {}
        if race.multi_lobby:
            rows = self._stint_class_laps
            counts = rows[race.lobby - 1] if race.lobby <= len(rows) else {}
        else:
            counts = self._settings()["class_laps"]
        return {named[k]: n for c, n in counts.items() for k in [" ".join(c.split()).lower()] if k in named}

    def known_class(self, cls):
        """`cls` as the roster names it, or None when it is no class of the event."""
        roster = self._context().get("roster") or {}
        named = {" ".join(c.split()).lower(): c for c in _named_classes(roster)} \
            if len(_named_classes(roster)) >= 2 else {}
        return named.get(" ".join(cls.split()).lower()) if isinstance(cls, str) else None

    def final_lap(self, who="tailnet"):
        with self._lock:
            self._current().final_lap(self._clock())
            self._log(who, "final_lap")

    def finish(self, who="tailnet"):
        """Freeze the race; under a red flag before its restart it is the end with the
        frozen standings as the result, saved like `end_red_flag`."""
        with self._lock:
            race = self._current()
            race.finish(self._clock())
            self._log(who, "finish")
            self._keep_crash(race)

    def new_event(self, who="tailnet", qualifying=False):
        """A new event while the relay runs: drop every action and the fastest lap like
        `clear_actions`, start the race over and close the recording, so the next one
        opens a new file. A new `qualifying` event also clears the qualifying result."""
        with self._lock:
            self._log(who, "new_event", **({"qualifying": True} if qualifying else {}))
            old_laps = self._orphan_laps + (self._race.take_laps() if self._race is not None else [])
            old_laps, self._orphan_laps = self._wall_laps(old_laps, self._wall() - self._clock()), []
            with self._rec_lock:   # no recorder can reopen the old pointer in between
                rec, self._rec = self._rec, None
                if self._recording_dir:
                    race_recording.rotate(self._recording_dir)
            with self._quali_file_lock:   # no result write of the old event lands after this
                self._event_epoch += 1
                if qualifying:
                    try:
                        qualifying_result.clear(qualifying_result.path_in(
                            os.path.dirname(os.path.abspath(self._path))))
                    except OSError as e:
                        LOG.warning("qualifying result not cleared: %s", e)
                self._quali_written, self._quali_refused, self._quali_refused_key = None, False, None
                self._quali_seen, self._quali_no_layout_logged = {}, False
                self._quali_set_at = {}
                if qualifying:
                    self._quali_advanced, self._quali_advanced_by = {}, {}
            self._quali_result_on = False
            self._snapshots.clear()
            self._start_armed, self._start_due, self._race_started = False, False, False
            self._race_counted = self._counted_unsaved = False
            self._start_gen += 1
            self._unlock, self._start_timer = None, True
            clear_actions(os.path.dirname(_actions_path_for(self._path)))
            self._go = go_countdown.Board()
            self._file_cache.clear()
            self._state_pending, self._state_kept, self._state_id = False, None, None
            self._race = self._build(self._pick()["id"] if self._pick() else None)
        if rec is not None:   # outside the locks: a flush can take seconds
            self._guarded(lambda: rec.add_laps(old_laps))   # the old event's laps stay with its recording
            rec._writer.flush()
            rec._writer.stop()
            rec._store.close()

    def reset(self, who="tailnet"):
        """Start the race over: its corrections, rejoin marks, retirements, fastest lap
        and open disconnects go with it; tyre compounds, driver names, qualifying
        corrections and the recording stay; every team goes back to lobby 1. A pending
        Race start stays armed."""
        self._restart(who, "reset")

    def race_start(self, who, locked=None):
        """Race start, pressed with the cars on the grid: a race reset that drops what
        lobby laps counted, line stations included, and arms the race timer's start for
        the first counting lap. Pressed again it arms again. Raises RaceStartLocked
        while an armed race counts or `locked()` (the race timer's lock) names a reason,
        both checked under the race lock."""
        rearmed = self._restart(who, "race_start_arm", arm=True, locked=locked)
        return dict(self.standings(), start_rearmed=rearmed)

    def _restart(self, who, action, arm=False, locked=None):
        def drop_race(doc):
            for key in ("corrections", "rejoin", "rejoin_lead", "retired", "crash", "rc_claim", "race_counted", "countdown",
                        "lobbies", "lobby_since", "gaps", "early", "passed", "tyre_sets", "tyre_restart", "race_state"):
                doc.pop(key, None)
        if self._recording_dir and self._rec is None and self._rec_allowed and self._enabled():
            self._guarded(self._recorder)
        with self._lock:
            if arm:
                keep = self._unlock == "keep"
                why = RACE_UNDER_WAY if self._race_started else (
                    None if keep or locked is None else locked())
                if why:
                    raise RaceStartLocked(why)
                self._start_timer = not keep
            else:
                # A reset keeps a pending arm, so it keeps that arm's timer choice too.
                self._unlock, self._start_timer = None, self._start_timer or not self._start_armed
            self._log(who, action)
            self._save_actions(drop_race)
            self._go = go_countdown.Board()
            try:
                atomic_replace.retry_windows_file_operation(lambda: os.remove(self._fastest_path()))
            except FileNotFoundError:
                pass  # no fastest lap recorded
            self._state_pending, self._state_kept, self._state_id = False, None, None
            self._replace_race(self._pick()["id"] if self._pick() else None)
            # Under the lock, so a tick reads the new race and the new generation together.
            rec = self._rec
            if rec is not None:
                self._guarded(lambda: rec.new_race(self._wall()))
            rearmed = self._start_armed
            self._race_started, self._start_due, self._start_gen = False, False, self._start_gen + 1
            self._race_counted = self._counted_unsaved = False
            self._save_start_state()
            if arm:
                self._start_armed = True
        return rearmed
