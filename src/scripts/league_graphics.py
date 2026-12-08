"""League graphics in the Sheet's graphic slots.

A league service names its graphics (league_service.GRAPHIC_NAMES). Each goes to the Sheet
row whose alias equals the name, else to the OBS-referenced graphic whose file stem equals
it; the HUD overlay always goes to Overlay.png. A mark per slot in MARK records which
event, race and name the slot shows, so a later load can say what is left over.
"""
import contextlib
import json
import os
import tempfile

import asset_metadata
import atomic_replace
import league_result
import league_service

MARK = ".league-graphics.json"
LEGACY_MARK = ".league-overlay.json"
OVERLAY = "Overlay"


def safe_stem(label):
    """The graphic file stem a Sheet label names: trimmed of spaces and dots, or None when it
    is empty or holds a path separator or a control character. get-graphics uses the same rule."""
    name = (label or "").strip().strip(".")
    if not name or "/" in name or "\\" in name or any(ord(c) < 32 for c in name):
        return None
    return name


def _alias_rows(name, data):
    aliases = data.get("aliases")
    if not isinstance(aliases, dict):
        return []
    key = asset_metadata.norm(name)
    return [row for row, alias in aliases.items()
            if isinstance(row, str) and isinstance(alias, str) and asset_metadata.norm(alias) == key
            and asset_metadata.norm(row) not in asset_metadata.MEDIA]


def _slot(name, data, expected):
    """(slot or None, other aliased rows, unsafe rows)."""
    if asset_metadata.norm(name) == asset_metadata.norm(OVERLAY):
        return OVERLAY, [], []
    rows = _alias_rows(name, data)
    safe = [safe_stem(row) for row in rows if safe_stem(row)]
    unsafe = [row for row in rows if not safe_stem(row)]
    if safe:
        return safe[0], safe[1:], unsafe
    key = asset_metadata.norm(name)
    stem = next((os.path.splitext(f)[0] for f in expected if asset_metadata.norm(os.path.splitext(f)[0]) == key), None)
    return stem, [], unsafe


def slot_for(name, graphics_dir, expected):
    """The graphic slot (file stem) a league graphic named `name` fills, or None."""
    return _slot(name, asset_metadata.read(graphics_dir), expected)[0]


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


def loaded_ref(graphics_dir):
    """The reference of the league event loaded in the runtime folder that holds
    `graphics_dir`, or None."""
    event = league_service.read(league_service.path_in(os.path.dirname(os.path.abspath(graphics_dir))))
    return event["ref"] if event else None


def loaded_files(graphics_dir):
    """The graphic file names the loaded league event fills."""
    ref = loaded_ref(graphics_dir)
    if not ref:
        return set()
    return {slot + ".png" for slot, mark in marks(graphics_dir).items() if mark["ref"] == ref}


def forget(graphics_dir, slots):
    """Drop the marks of `slots` (file stems), for example after a Sheet download replaced them."""
    current = marks(graphics_dir)
    kept = {slot: mark for slot, mark in current.items() if slot not in set(slots)}
    if kept != current:
        _write_marks(graphics_dir, kept)


def install(cfg, ref, race, graphics, graphics_dir, expected, fetch=None, reload_obs=None):
    """Install the league graphics of one race ({name: url}) in their slots. Returns
    {installed: {name: slot}, warnings: [str], obs: bool}; a refused graphic keeps the
    previous file and mark. `fetch` and `reload_obs` are test seams."""
    fetch = fetch or league_result.fetch_graphic
    if reload_obs is None:
        import obs_ws
        reload_obs = obs_ws.set_input_file
    os.makedirs(graphics_dir, exist_ok=True)
    data = asset_metadata.read(graphics_dir)
    current = marks(graphics_dir)
    installed, warnings, obs_ok, obs_note = {}, [], True, ""
    for name in league_service.GRAPHIC_NAMES:
        url = graphics.get(name)
        if not url:
            continue
        slot, others, unsafe = _slot(name, data, expected)
        warnings.extend(f"{name}: the Sheet row {row!r} is no safe file name" for row in unsafe)
        if slot is None:
            if not unsafe:
                warnings.append(f"{name}: no Sheet row is named or aliased so")
            continue
        if others:
            warnings.append(f"{name}: aliased on {slot} and {', '.join(others)}, the first row is used")
        taken = next((n for n, s in installed.items() if s == slot), None)
        if taken:
            warnings.append(f"{name}: {slot} already shows the {taken}")
            continue
        dest = os.path.join(graphics_dir, slot + ".png")
        fd, staged = tempfile.mkstemp(dir=graphics_dir, prefix=".league-graphic-", suffix=".tmp")
        os.close(fd)
        try:
            fetch(cfg, url, staged)
            atomic_replace.replace(staged, dest)
        except (league_result.GraphicError, ValueError, OSError) as exc:
            warnings.append(f"{name}: not loaded, {exc}")
            continue
        finally:
            if os.path.exists(staged):
                os.remove(staged)
        installed[name] = slot
        current[slot] = {"ref": ref, "race": race, "name": name}
        if obs_ok:
            ok, obs_note = reload_obs(slot, dest)
            obs_ok = bool(ok)
        if not obs_ok:
            warnings.append(f"{name}: saved, but OBS did not read it again: {obs_note}")
    if installed:
        _write_marks(graphics_dir, current)
    for slot, mark in current.items():
        if slot in installed.values() or (mark["ref"] == ref and mark.get("race") in (race, None)):
            continue
        source = mark["ref"] if mark["ref"] != ref else mark.get("race")
        warnings.append(f"{slot} still shows the {mark.get('name') or slot} of {source}")
    return {"installed": installed, "warnings": warnings, "obs": obs_ok}
