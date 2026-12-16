#!/usr/bin/env python3
"""Flag-status graphics, parallel to the flag-text chip: a pure value->OBS-source
mapping, mutual-exclusion intents and a small persisted store. No relay imports;
the relay wires obs_ws in as the store's apply_fn.

Canonical keys are the slugified flag conditions; the OBS source name equals the
Sheet Assets label equals the PNG basename (e.g. key 'safety-car' -> 'Flag Safety
Car' -> 'Flag Safety Car.png'). Flags are mutually exclusive: at most one graphic
is visible, in every flag scene of the collection (Stint and Splitscreen in
endurance, Program in solo), or none."""

import json
import logging
import os
import threading

import placeholders   # sibling in src/scripts (sys.path injected by the relay/tests)

# Scenes that carry the flag-graphic scene items (each gets every flag, kept in
# sync so a scene switch preserves the shown flag). Mirrors the OBS collections.
FLAG_GRAPHIC_SCENES = ("Stint", "Splitscreen")
FLAG_GRAPHIC_SCENES_SOLO = ("Program",)

# Canonical key -> OBS source name (== Sheet Assets label == PNG basename).
FLAG_GRAPHIC_SOURCES = {
    "green": "Flag Green",
    "yellow": "Flag Yellow",
    "red": "Flag Red",
    "safety-car": "Flag Safety Car",
    "virtual-safety-car": "Flag Virtual Safety Car",
    "checkered": "Flag Checkered",
}

# Input aliases accepted by normalize_flag_value (parity with the HUD flag chip).
FLAG_GRAPHIC_ALIASES = {"sc": "safety-car", "vsc": "virtual-safety-car",
                        "chequered": "checkered", "checkered-flag": "checkered",
                        "chequered-flag": "checkered"}


def flag_graphic_scenes(solo):
    """The flag scenes of the endurance or the solo collection."""
    return FLAG_GRAPHIC_SCENES_SOLO if solo else FLAG_GRAPHIC_SCENES


def normalize_flag_value(raw):
    """Canonical key for *raw*, or '' for empty/clear, or None for an unknown
    non-empty value. Lowercases, trims and slugifies spaces to dashes, then
    applies the alias map, so 'Safety Car', 'safety-car' and 'sc' all map to
    'safety-car'."""
    if raw is None:
        return ""
    slug = "-".join(str(raw).strip().lower().split())
    if not slug:
        return ""
    slug = FLAG_GRAPHIC_ALIASES.get(slug, slug)
    return slug if slug in FLAG_GRAPHIC_SOURCES else None


def available_flags(graphics_dir):
    """Catalog keys, in catalog order, whose PNG in *graphics_dir* is a real Sheet
    asset rather than the transparent placeholder. No *graphics_dir* means every
    flag is available."""
    if not graphics_dir:
        return list(FLAG_GRAPHIC_SOURCES)
    out = []
    for key, source in FLAG_GRAPHIC_SOURCES.items():
        path = os.path.join(graphics_dir, source + ".png")
        if os.path.isfile(path) and not placeholders.is_graphic_placeholder(path):
            out.append(key)
    return out


def flag_graphic_intents(active, scenes=FLAG_GRAPHIC_SCENES):
    """[(scene, source, enabled), …] for every flag source in every scene of *scenes*;
    enabled is True only for *active*'s source. active '' / None / unknown -> all
    hidden. Deterministic order (scenes outer, sources inner)."""
    shown = FLAG_GRAPHIC_SOURCES.get(active)
    out = []
    for scene in scenes:
        for source in FLAG_GRAPHIC_SOURCES.values():
            out.append((scene, source, source == shown))
    return out


LOG = logging.getLogger("racecast.relay")
OBS_NOT_SHOWN = "OBS did not show it (see the relay log)"


def _noop_apply(scene, source, enabled):
    return False, "obs unavailable"


def _one_line(text):
    """`text` without CR or LF, so it cannot forge a log line."""
    return str(text).replace("\r", " ").replace("\n", " ")


class FlagGraphicStore:
    """Active flag-graphic state: in memory, in a restart-safe JSON file, and
    applied to OBS through an injected apply_fn (the relay passes
    obs_ws.set_scene_item_enabled). There is NO sheet sync, because this is OBS
    source visibility rather than a HUD value. Selecting a flag shows its source
    and hides the others in every scene of *scenes*; clear hides all. Best-effort
    throughout: an OBS failure degrades to a note and the state is still stored."""

    def __init__(self, path, apply_fn=None, scenes=FLAG_GRAPHIC_SCENES, graphics_dir=None):
        self.path = path
        self.graphics_dir = graphics_dir
        self.apply_fn = apply_fn or _noop_apply
        self.scenes = tuple(scenes)
        self.lock = threading.Lock()
        self.active = ""                         # canonical key or ""
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        except OSError:
            pass  # fresh layout; _save_file degrades per-write if the dir is missing
        self._load_file()

    def _load_file(self):
        try:
            with open(self.path, encoding="utf-8") as fh:
                saved = json.load(fh)
        except (OSError, ValueError):
            return  # no/corrupt file -> keep default ""
        if isinstance(saved, dict) and saved.get("active") in FLAG_GRAPHIC_SOURCES:
            self.active = saved["active"]

    def _save_file(self):
        try:
            with open(self.path, "w", encoding="utf-8") as fh:
                json.dump({"active": self.active}, fh)
        except OSError:
            pass  # best-effort, same contract as the timer/event caches

    def get(self):
        with self.lock:
            return self.active

    def available(self):
        """The flags the league links in its Sheet Assets, read fresh per call."""
        return available_flags(self.graphics_dir)

    def data(self):
        return {"active": self.get(),
                "available": [{"key": k, "source": FLAG_GRAPHIC_SOURCES[k]}
                              for k in self.available()]}

    def set(self, raw):
        key = normalize_flag_value(raw)
        if key is None:
            return {"error": f"unknown flag graphic: {raw!r} "
                             f"(one of {', '.join(FLAG_GRAPHIC_SOURCES)})"}
        if key and key not in self.available():
            return {"error": f"flag graphic not in the Sheet Assets: "
                             f"{FLAG_GRAPHIC_SOURCES[key]!r}"}
        with self.lock:
            self.active = key
            self._save_file()
            problem = self._apply_locked()
            out = {"ok": True, "active": self.active}
            if problem:
                out["obs_error"] = problem
            return out

    def clear(self):
        return self.set("")

    def reassert(self):
        """Re-push the persisted active flag to OBS. Best-effort."""
        with self.lock:
            self._apply_locked()

    def _apply_locked(self):
        """Push the state to OBS; why the active flag reached no scene, or ""."""
        shown, notes = False, []
        for scene, source, enabled in flag_graphic_intents(self.active, self.scenes):
            result = self.apply_fn(scene, source, enabled)
            if enabled:
                ok, note = result if isinstance(result, tuple) and len(result) == 2 else (False, "")
                shown = shown or bool(ok)
                if not ok and note:
                    notes.append(note)
        if not self.active or shown:
            return ""
        note = "; ".join(dict.fromkeys(notes)) or "no answer"
        LOG.warning("flag graphic %s not shown: %s", _one_line(self.active), _one_line(note))
        return OBS_NOT_SHOWN   # the note can name the OBS host: it stays in the log
