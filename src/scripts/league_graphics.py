"""League graphics in the Sheet's graphic slots.

A league service names its graphics (league_service.GRAPHIC_NAMES). Each goes to the Sheet
row whose alias equals the name, else to the OBS-referenced graphic whose file stem equals
it; the HUD overlay always goes to Overlay.png. A mark per slot in MARK records which
event, race and name the slot shows, so a later load can say what is left over.
"""
import os
import tempfile

import asset_metadata
import atomic_replace
import league_service
from league_slots import LEGACY_MARK, MARK, OVERLAY, _write_marks, forget, loaded_ref, marks, safe_stem

__all__ = ["LEGACY_MARK", "MARK", "OVERLAY", "forget", "install", "loaded_files", "loaded_ref", "marks",
           "safe_stem", "slot_for"]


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


def loaded_files(graphics_dir):
    """The graphic file names the loaded league event fills."""
    ref = loaded_ref(graphics_dir)
    if not ref:
        return set()
    return {slot + ".png" for slot, mark in marks(graphics_dir).items() if mark["ref"] == ref}


def install(cfg, ref, race, graphics, graphics_dir, expected, fetch=None, reload_obs=None):
    """Install the league graphics of one race ({name: url}) in their slots. Returns
    {installed: {name: slot}, warnings: [str], obs: bool}; a refused graphic keeps the
    previous file and mark. `fetch` and `reload_obs` are test seams."""
    fetch = fetch or league_service.fetch_graphic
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
        except (league_service.GraphicError, ValueError, OSError) as exc:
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
