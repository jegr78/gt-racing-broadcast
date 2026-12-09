"""League graphic slot marks and the loaded league event's reference.

A mark per slot in MARK records which event, race and name a graphic slot shows. The
standalone get-graphics script reads the marks so a Sheet download leaves the loaded
event's slots alone. Stdlib only, plus atomic_replace: get-graphics must not pull in
league_service, http_util or config.
"""
import contextlib
import json
import os
import re
import tempfile

import atomic_replace

MARK = ".league-graphics.json"
LEGACY_MARK = ".league-overlay.json"
OVERLAY = "Overlay"
EVENT_FILE = "league-event.json"
MAX_REF = 128
MAX_RACES = 16
RACE_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


def has_control(s):
    """Whether `s` holds a C0 or C1 control character or DEL."""
    return any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in s)


def ref_problem(ref):
    """Why `ref` cannot name an event, or ""."""
    if not isinstance(ref, str) or not ref.strip():
        return "the reference is empty"
    if len(ref) > MAX_REF:
        return f"the reference is longer than {MAX_REF} characters"
    if has_control(ref):
        return "the reference holds control characters"
    return ""


def safe_stem(label):
    """The graphic file stem a Sheet label names: trimmed of spaces and dots, or None when it
    is empty or holds a path separator or a control character. get-graphics uses the same rule."""
    name = (label or "").strip().strip(".")
    if not name or "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
        return None
    return name


def _write_marks(graphics_dir, data):
    fd, tmp = tempfile.mkstemp(dir=graphics_dir, prefix=".league-graphics-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        atomic_replace.replace(tmp, os.path.join(graphics_dir, MARK))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def marks(graphics_dir):
    """{slot: {ref, race, name}} of the slots a league graphic fills. A mark of the former
    overlay-only format is taken over once."""
    out = {}
    try:
        with open(os.path.join(graphics_dir, MARK), encoding="utf-8") as fh:
            got = json.load(fh)
        if isinstance(got, dict):
            out = {slot: mark for slot, mark in got.items()
                   if isinstance(slot, str) and isinstance(mark, dict) and isinstance(mark.get("ref"), str)}
    except (OSError, ValueError):
        pass  # no readable mark file means no slot is marked
    legacy = os.path.join(graphics_dir, LEGACY_MARK)
    if os.path.exists(legacy):
        try:
            with open(legacy, encoding="utf-8") as fh:
                ref = json.load(fh).get("ref")
        except (OSError, ValueError, AttributeError):
            ref = None
        if isinstance(ref, str) and OVERLAY not in out:
            out[OVERLAY] = {"ref": ref, "race": None, "name": OVERLAY}
            _write_marks(graphics_dir, out)
        with contextlib.suppress(FileNotFoundError):
            os.remove(legacy)
    return out


def forget(graphics_dir, slots):
    """Drop the marks of `slots` (file stems), for example after a Sheet download replaced them."""
    current = marks(graphics_dir)
    kept = {slot: mark for slot, mark in current.items() if slot not in set(slots)}
    if kept != current:
        _write_marks(graphics_dir, kept)


def loaded_ref(graphics_dir):
    """The reference of the league event loaded in the runtime folder that holds
    `graphics_dir`, or None. Checks the reference and the current race like
    league_service.read, not the rest of the event."""
    path = os.path.join(os.path.dirname(os.path.abspath(graphics_dir)), EVENT_FILE)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(doc, dict) or ref_problem(doc.get("ref")) or not isinstance(doc.get("races"), list):
        return None
    races = list(dict.fromkeys(r["race"] for r in doc["races"] if isinstance(r, dict)
                               and isinstance(r.get("race"), str) and RACE_RE.fullmatch(r["race"])))
    return doc["ref"] if doc.get("current") in races[:MAX_RACES] else None
