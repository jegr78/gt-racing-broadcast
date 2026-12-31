"""The public read-only Race Engineer desk (#1714): the league's switch, the event's link
and the data the relay sends to the timing host, as an allowlist.

The room on the host holds keyed items. `Feed.items` names every item it should hold, most
urgent first; the publisher sends the ones the room lacks. Crew chat, notes, shared
recordings and the name behind the pin are never part of it. Stdlib only; the relay
imports it."""
import base64
import collections
import gzip
import hashlib
import json
import os
import time
import zlib

import driver_invite
import driver_telemetry
import gt7_comparison
from race_engineer_api import TRACE, project, public_lap

KEY = "RACE_ENGINEER_PUBLIC"
FILENAME = "public-desk-link.json"
WORK_S = 0.1                     # encoding completed laps, per call
CHUNK_ROWS = 100                 # trace rows per finished section of the running lap

SNAPSHOT = ("version", "generation", "session_id", "best_s", "best_id", "pin_revision",
            "theoretical_s", "theoretical_confirmed", "theoretical_sectors", "mini_sector_sum_s",
            "history", "history_revision", "track_recognition")
NESTED = {
    "instruments": ("position", "race_position", "car_count", "steer_rad"),
    "receipt": ("age_s", "received_at", "state", "packet_age_s", "packet_received_at"),
    "pin": ("lap_id", "session_id", "lap", "time_s"),
    "replay": ("active", "label", "speed", "live_gap"),
    "packets": ("loss_rate_10s", "lossy"),
    "dash": ("speed_mps", "gear", "rpm", "throttle", "brake", "lap_clock_s", "predicted_s", "best_s",
             "delta_s", "delta_trend", "ref_id", "ref_s", "tyre_now", "tyre_bands"),
}
FUEL = ("level", "per_lap", "laps_left", "time_left_s")
SESSION = ("id", "car_id", "car", "track_id", "track", "laps")
PAIR = ("compatible", "provisional", "warnings", "delta", "lap_delta_s", "mini_sectors",
        "definition_compatible")

Item = collections.namedtuple("Item", "v z push")


def league_on(env_path):
    """The league's RACE_ENGINEER_PUBLIC as a bool; off when unset, unknown or unreadable."""
    return driver_telemetry.env_on(env_path, KEY)


def path_in(runtime_dir):
    return os.path.join(runtime_dir, FILENAME)


def _rounded(value):
    if isinstance(value, float):
        return round(value, 3)
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_rounded(v) for v in value]
    return value


def encode(data, push):
    """The item for `data`: gzip in base64, with a version that changes with the content."""
    raw = json.dumps(_rounded(data), separators=(",", ":"), allow_nan=False).encode("utf-8")
    return Item(hashlib.sha256(raw).hexdigest()[:16],
                base64.b64encode(gzip.compress(raw, 6, mtime=0)).decode("ascii"), push)


def public_shifts(shifts):
    if not shifts:
        return None
    ref = shifts.get("reference") or {}
    return {"reference": dict(project(ref, ("kind", "ratio_source")),
                              targets=[project(t, ("gear", "rpm")) for t in ref.get("targets") or []]),
            "upshifts": [project(u, ("from_gear", "pre_cut_rpm", "deviation_rpm"))
                         for u in shifts.get("upshifts") or []]}


def public_snapshot(snap):
    """`race_engineer_api.Service.snapshot` as guests may see it."""
    out = project(snap, SNAPSHOT)
    for key, fields in NESTED.items():
        out[key] = project(snap[key], fields) if snap.get(key) else None
    if out["dash"] is not None:
        out["dash"]["fuel"] = project((snap["dash"].get("fuel") or {}), FUEL)
    out["shifts"] = public_shifts(snap.get("shifts"))
    out["current"] = public_lap(snap["current"], False) if snap.get("current") else None
    return out


def guest_lap(row, detailed=True):
    out = public_lap(row, detailed)
    for key in ("notes", "detail_state"):
        out.pop(key, None)
    return out


def _cohort(row, lap):
    """race-engineer.html's sameCohort: same car and track, or the same session without a track."""
    if row.get("car_id") != lap.get("car_id"):
        return False
    if lap.get("track_id"):
        return row.get("track_id") == lap["track_id"]
    return not row.get("track_id") and row.get("session_id") == lap.get("session_id")


def reference_for(lap, laps, snap):
    """(lap id, "pinned" | "best") every guest compares `lap` with, or (None, None): the
    engineer's pin in its session, else the best lap."""
    pin = snap.get("pin")
    if pin and pin.get("session_id") == lap.get("session_id"):
        return pin["lap_id"], "pinned"
    live = lap.get("state") == "provisional"
    if lap.get("provisional_comparison_eligible" if live else "comparison_eligible") is False:
        return None, None
    usable = [r for r in laps if r.get("session_id") == lap.get("session_id") and r.get("comparison_eligible")
              and r.get("time_s") is not None and _cohort(r, lap)]
    if live and any(r["id"] == snap.get("best_id") for r in usable):
        return snap["best_id"], "best"
    best = min(usable, key=lambda r: r["time_s"], default=None)
    return (best["id"], "best") if best else (None, None)


def _name(prefix, lap_id):
    return prefix + "." + hashlib.sha256(lap_id.encode("utf-8")).hexdigest()[:20]


def _digest(row):
    """What a lap's summary says; whether the desk still holds its detail is no part of it."""
    said = {k: v for k, v in row.items() if k != "detail_state"}
    return hashlib.sha256(json.dumps(said, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _pack(row):
    return zlib.compress(json.dumps(row, default=str).encode("utf-8"), 6)


Lap = collections.namedtuple("Lap", "digest item packed")


class Feed:
    """What the guests' room holds, built from the Engineer desk's own service. Not thread
    safe: the publisher's thread is its only caller. It keeps every completed lap itself, so it
    never uses the engineer's comparison queue nor reads a recording."""

    def __init__(self, service):
        self._service = service
        self._live = service.live
        self._generation = None
        self._laps = {}                            # lap id -> Lap
        self._pairs = {}                           # lap id -> (inputs, Item | None)
        self._outline = (None, None)               # (track id, Item | None)

    def _refuse(self, _source):
        raise ValueError("guests have no shared references")

    def live(self, since=None):
        """The live values and the input samples newer than `since`."""
        snap = self._live.snapshot(compact=True)
        pin = snap.get("pin")
        full = self._service.snapshot(pin["lap_id"], self._refuse) if pin else self._service.snapshot()
        return _rounded({"snap": public_snapshot(full), "trace": self._service.trace(since)})

    def _raw(self, lap_id):
        """A lap with its trace from memory: the desk's, else the one kept here."""
        row = self._live.kept_detail(lap_id)
        if row is None and lap_id in self._laps:
            row = json.loads(zlib.decompress(self._laps[lap_id].packed))
        return row

    def _pair(self, a, b, kind):
        return dict(project(gt7_comparison.compare(a, b), PAIR), a=a["id"], kind=kind)

    def _refresh(self, laps, snap):
        """Encode what is new or changed, newest first, for WORK_S; the rest follows on the
        next call."""
        until = time.monotonic() + WORK_S
        for row in reversed(laps):
            digest, held = _digest(row), self._laps.get(row["id"])
            if held and held.digest == digest:
                continue
            raw = self._raw(row["id"])
            if raw is None:
                continue
            raw.update((k, v) for k, v in row.items() if k != "detail_state")
            self._laps[row["id"]] = Lap(digest, encode(guest_lap(raw), False), _pack(raw))
            if time.monotonic() >= until:
                return
        references = {}
        for row in reversed(laps):
            held = self._laps.get(row["id"])
            if held is None:
                continue
            pool = (row.get("session_id"), row.get("car_id"), row.get("track_id"), row.get("comparison_eligible"))
            if pool not in references:
                references[pool] = reference_for(row, laps, snap)
            ref, kind = references[pool]
            base = self._laps.get(ref)
            inputs = (kind, ref, base and base.digest, held.digest)
            if self._pairs.get(row["id"], (None,))[0] == inputs:
                continue
            if base is None:
                self._pairs[row["id"]] = (inputs, None)
                continue
            pair = self._pair(self._raw(ref), self._raw(row["id"]), kind)
            self._pairs[row["id"]] = (inputs, encode(pair, False))
            if time.monotonic() >= until:
                return

    def _running(self, laps, snap):
        """The running lap: finished sections as items of their own, so each is sent once."""
        lap_id = (snap.get("current") or {}).get("id")
        raw = self._raw(lap_id) if lap_id else None
        if raw is None:
            return {}
        ref, kind = reference_for(raw, laps, snap)
        base = self._raw(ref) if ref else None
        pair = self._pair(base, raw, kind) if base is not None else None
        lap = guest_lap(raw)
        rows = {"t": [project(p, TRACE) for p in lap.pop("trace", [])],
                "d": pair.pop("delta") if pair else []}
        out, doc = {}, {"lap": lap, "pair": pair}
        for part, points in rows.items():
            sections = [encode(points[i:i + CHUNK_ROWS], True)
                        for i in range(0, len(points) - CHUNK_ROWS + 1, CHUNK_ROWS)]
            out.update({f"run.{part}{i}": item for i, item in enumerate(sections)})
            doc[part] = {"parts": [item.v for item in sections], "tail": points[len(sections) * CHUNK_ROWS:]}
        return {**out, "run": encode(doc, True)}

    def _track_outline(self, snap):
        """The downloaded racing line, for the map before the first complete lap."""
        track = (snap.get("current") or {}).get("track_id")
        if track != self._outline[0]:
            trace = self._live.reference_outline(track) if track else None
            self._outline = (track, encode({"track_id": track, "trace": trace}, True) if trace else None)
        return self._outline[1]

    def items(self, held):
        """{key: Item} the room should hold, most urgent first; `held` is what it holds as
        {key: version}."""
        snap = self._live.snapshot(compact=True)
        if snap["generation"] != self._generation:
            self._generation = snap["generation"]
            self._laps.clear()
            self._pairs.clear()
        history = self._live.history()
        laps = [r for r in history["laps"] if r.get("state") == "confirmed"]
        listed = {r["id"] for r in laps}
        for lap_id in [i for i in self._laps if i not in listed]:
            del self._laps[lap_id]
            self._pairs.pop(lap_id, None)
        self._refresh(laps, snap)
        out = dict(self._running(laps, snap))
        outline = self._track_outline(snap)
        if outline is not None:
            out["outline"] = outline
        stored = {}
        for row in reversed(laps):
            lap, pair = self._laps.get(row["id"]), self._pairs.get(row["id"], (None, None))[1]
            for prefix, item in (("lap", lap and lap.item), ("cmp", pair)):
                if item is not None:
                    stored[_name(prefix, row["id"])] = item
        index = {}
        for row in laps:
            entry = {}
            for prefix in ("lap", "cmp"):
                key = _name(prefix, row["id"])
                if key in stored and held.get(key) == stored[key].v:
                    entry[prefix] = [key, stored[key].v]
            if "cmp" in entry:
                entry["ref"] = self._pairs[row["id"]][0][1::-1]
            if entry:
                index[row["id"]] = entry
        doc = {"generation": self._generation, "revision": history["revision"],
               "sessions": [project(s, SESSION) for s in history["sessions"]],
               "laps": [dict(guest_lap(r, False), detail_state="ready" if r["id"] in self._laps else r["detail_state"])
                        for r in laps], "index": index}
        return {"history": encode(doc, True), **out, **stored}


Cache = driver_invite.Cache
current = driver_invite.current
create = driver_invite.create
clear = driver_invite.clear
