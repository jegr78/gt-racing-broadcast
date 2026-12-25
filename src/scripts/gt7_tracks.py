#!/usr/bin/env python3
"""GT7 track recognition: name the layout from one lap of car positions.

A lap's (x, z) points every 20 m are compared with the racing lines in
signatures.json (plus learned rows for layouts without one): length within 3 %,
inside the bounding box, close to the line, and the driving direction separates a
layout from its reverse.
"""
import bisect
import json
import math
import os
import tempfile
import threading

import gt7_data
from gt7_telemetry import MIN_TRACK_POINTS as MIN_POINTS

LENGTH_TOL = 0.03
BOX_MARGIN_M = 50.0
MAX_SCORE_M = 15.0
AMBIGUOUS_M = 3.0
# Layouts that share most of a lap (a chicane variant) can score within AMBIGUOUS_M on
# the mean. A point this far from a candidate's line shows the lap never drove that
# layout; among close candidates the one with the fewest such points wins. A real tie
# still names one layout (producer decision) and lists the others as alternatives.
OFFLINE_M = 15.0
GRID_M = 50.0
# Layouts that differ only in the pit lane, id -> the layout whose downloaded line they
# use: Spa 24h's own misses La Source.
SAME_LINE = {"d60ebc": "3c4be1"}
LEARNED_FORMAT = "racecast-gt7-learned"
_LEARN_LOCK = threading.Lock()   # TrackDBs of one process share learned-tracks.json


class _Line:
    """A closed racing line with cumulative distance and a grid for nearest-point lookups."""

    def __init__(self, path):
        self.pts = []
        for p in path:
            try:
                self.pts.append((float(p[0]), float(p[1])))
            except (IndexError, TypeError, ValueError, OverflowError):
                continue                    # a short or non-numeric point is skipped
        self.cum = [0.0]
        for (x0, z0), (x1, z1) in zip(self.pts, self.pts[1:], strict=False):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, z1 - z0))
        (xa, za), (xb, zb) = self.pts[-1], self.pts[0]
        self.length = self.cum[-1] + math.hypot(xb - xa, zb - za)
        self.grid = {}
        for i, (x, z) in enumerate(self.pts):
            self.grid.setdefault((int(x // GRID_M), int(z // GRID_M)), []).append(i)

    def point_at(self, station):
        """(x, z) at a station along the closed line; (None, None) for a non-finite
        station or a line of zero length."""
        if not self.length > 0 or not math.isfinite(station):
            return None, None
        st = station % self.length
        i = bisect.bisect_right(self.cum, st)
        (x0, z0) = self.pts[i - 1]
        (x1, z1), c1 = (self.pts[i], self.cum[i]) if i < len(self.pts) else (self.pts[0], self.length)
        f = (st - self.cum[i - 1]) / (c1 - self.cum[i - 1]) if c1 > self.cum[i - 1] else 0.0
        return x0 + (x1 - x0) * f, z0 + (z1 - z0) * f

    def _nearest_index(self, x, z):
        """Index of the closest vertex, via the grid (not a scan of the whole path)."""
        cx, cz = int(x // GRID_M), int(z // GRID_M)
        for r in (1, 2, 4, 8):
            best = None
            for gx in range(cx - r, cx + r + 1):
                for gz in range(cz - r, cz + r + 1):
                    for i in self.grid.get((gx, gz), ()):
                        d = math.hypot(self.pts[i][0] - x, self.pts[i][1] - z)
                        if best is None or d < best[1]:
                            best = (i, d)
            if best is not None and best[1] <= r * GRID_M:   # nothing closer outside the ring
                return best[0]
        return min(range(len(self.pts)),
                   key=lambda i: math.hypot(self.pts[i][0] - x, self.pts[i][1] - z))

    def locate(self, x, z):
        """(vertex index, distance to the line, station) of (x, z)'s projection onto
        the two segments next to the nearest vertex."""
        i = self._nearest_index(x, z)
        n = len(self.pts)
        best = None
        for a, b in (((i - 1) % n, i), (i, (i + 1) % n)):
            (ax, az), (bx, bz) = self.pts[a], self.pts[b]
            dx, dz = bx - ax, bz - az
            seg2 = dx * dx + dz * dz
            u = 0.0 if seg2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (z - az) * dz) / seg2))
            d = math.hypot(x - (ax + u * dx), z - (az + u * dz))
            s = self.cum[a] + u * math.sqrt(seg2)
            if best is None or d < best[0]:
                best = (d, s % self.length)
        d, s = best
        return i, d, s

    def station(self, x, z):
        """Distance along the line from its first point to the projection of (x, z)."""
        return self.locate(x, z)[2]


def _direction(indices, n):
    """Positive when the indices mostly rise along the line (forward), negative when they fall."""
    total = 0
    for a, b in zip(indices, indices[1:], strict=False):
        step = (b - a) % n
        total += step - n if step > n / 2 else step
    return total


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, TypeError):
        return None


def _row(raw, provenance=None):
    path = raw.get("path")
    if not isinstance(path, list) or len(path) < MIN_POINTS:
        return None
    rev = raw.get("reverse")
    rev_id = rev.get("official_id") if isinstance(rev, dict) else None
    # only a str/int id names a usable twin; a list/dict would break the twin map
    reverse_id = str(rev_id) if isinstance(rev_id, (str, int)) and not isinstance(rev_id, bool) else None
    try:
        line = _Line(path)
        if len(line.pts) < MIN_POINTS or line.length <= 0:
            return None                # too few points parsed, or a degenerate (zero-length) line
        return {"id": str(raw["official_id"]), "length_m": max(float(raw["length_m"]), line.length),   # a capture's leaves out the closing gap
                "box": (float(raw["min_x"]), float(raw["max_x"]),
                        float(raw["min_z"]), float(raw["max_z"])),
                "line": line,
                "reverse": reverse_id,
                "official_name": raw.get("official_name") or "",
                "provenance": provenance or raw.get("provenance") or ""}
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return None


class TrackDB:
    """Track catalogue plus recognisable signatures; never raises on bad data files."""

    def __init__(self, index_path, signatures_path, learned_path=None):
        self._learned_path = learned_path
        self._catalog = {}
        doc = _read_json(index_path)
        cfgs = doc.get("configurations") if isinstance(doc, dict) else None
        for c in cfgs if isinstance(cfgs, list) else []:
            if isinstance(c, dict) and c.get("official_id"):
                self._catalog[str(c["official_id"])] = {
                    "id": str(c["official_id"]), "track": str(c.get("track") or ""),
                    "layout": str(c.get("layout") or ""), "reverse": bool(c.get("reverse")),
                    "country": c.get("country") or "", "length_m": c.get("length_m"),
                    "official_name": c.get("official_name") or ""}
        self._shipped = {}
        doc = _read_json(signatures_path)
        sigs = doc.get("signatures") if isinstance(doc, dict) else None
        for raw in sigs if isinstance(sigs, list) else []:
            row = _row(raw) if isinstance(raw, dict) else None
            if row:
                self._shipped[row["id"]] = row
        for oid, source in SAME_LINE.items():
            if source in self._shipped:
                name = self._catalog.get(oid, self._shipped.get(oid, {})).get("official_name", "")
                self._shipped[oid] = dict(self._shipped[source], id=oid, official_name=name, reverse=None)
        self._reload_learned()

    @classmethod
    def load(cls, runtime_base, bundled=None):
        return cls(gt7_data.resolve("index.json", runtime_base, bundled),
                   gt7_data.resolve("signatures.json", runtime_base, bundled),
                   gt7_data.learned_path(runtime_base) if runtime_base else None)

    def _read_learned(self):
        doc = _read_json(self._learned_path) if self._learned_path else None
        if not isinstance(doc, dict) or doc.get("format") != LEARNED_FORMAT:
            return {"signatures": [], "assignments": {}}
        sigs = doc.get("signatures")
        assigns = doc.get("assignments")
        return {"signatures": sigs if isinstance(sigs, list) else [],
                "assignments": assigns if isinstance(assigns, dict) else {}}

    def _reload_learned(self):
        doc = self._read_learned()
        learned = {}
        for raw in doc["signatures"]:
            row = _row(raw, "learned") if isinstance(raw, dict) else None
            if row:
                learned[row["id"]] = row
        self._assign = {k: v for k, v in doc["assignments"].items() if isinstance(v, str)}
        downloaded = self._downloaded_ids()
        self._rows = dict(self._shipped)
        # A downloaded line always wins; its learned row stays in the file for when it goes.
        self._rows.update({k: v for k, v in learned.items() if k not in downloaded})
        self._twins = {r["reverse"]: r["id"] for r in self._rows.values() if r["reverse"]}

    def recognisable(self):
        """True when at least one downloaded or learned signature can name a lap."""
        return bool(self._rows)

    def name(self, official_id):
        info = self._catalog.get(official_id)
        if info is not None:
            return dict(info)
        row = self._rows.get(official_id)
        if row is None:
            return None
        return {"id": official_id, "track": row["official_name"], "layout": "",
                "reverse": False, "country": "", "length_m": row["length_m"],
                "official_name": row["official_name"]}

    def layouts(self):
        return sorted((dict(c) for c in self._catalog.values()),
                      key=lambda c: (c["track"], c["layout"], c["reverse"]))

    def _line_for(self, official_id):
        """(line, reversed) for a layout id, or (None, False)."""
        row = self._rows.get(official_id)
        if row is not None:
            return row["line"], False
        fwd = self._twins.get(official_id)
        if fwd is not None:
            return self._rows[fwd]["line"], True
        return None, False

    def line_length(self, official_id):
        line, _rev = self._line_for(official_id)
        return line.length if line is not None else None

    def reference_trace(self, official_id):
        """Closed d/x/z geometry in the layout's direction, downloaded lines only."""
        if not self.has_downloaded_line(official_id):
            return None
        line, reverse = self._line_for(official_id)
        if line is None:
            return None
        indices = [0] + list(range(len(line.pts)-1, 0, -1)) if reverse else range(len(line.pts))
        trace = []
        for i in indices:
            distance = (line.length-line.cum[i]) if reverse and i else line.cum[i]
            if trace and distance <= trace[-1]['d']:
                continue
            x, z = line.pts[i]
            trace.append({'d': distance, 'x': x, 'z': z})
        if trace[-1]['d'] < line.length:
            trace.append(dict(trace[0], d=line.length))
        return trace

    def project(self, points, official_id):
        line, rev = self._line_for(official_id)
        if line is None:
            return None
        out = []
        for x, z in points:
            try:
                finite = math.isfinite(x) and math.isfinite(z)
            except TypeError:
                finite = False
            if not finite:
                out.append(None)
                continue
            s = line.station(x, z)
            out.append((line.length - s) % line.length if rev else s)
        return out

    def assignment(self, key):
        return self._assign.get(key)

    def _downloaded_ids(self):
        """Layout ids with a downloaded racing line: shipped rows and their reverse twins."""
        return set(self._shipped) | {r["reverse"] for r in self._shipped.values() if r["reverse"]}

    def has_downloaded_line(self, official_id):
        """True when learn would only assign a recording to this layout."""
        return official_id in self._downloaded_ids()

    def learn(self, official_id, points, length_m, key=None):
        """Assign recording `key` to `official_id`; store `points` as its learned line
        only when the layout has no downloaded line (its own or one it reverses).
        Returns True when a line was learned, False when only `key` was assigned.

        A user-triggered write: a write failure (OSError) propagates to the caller
        instead of being swallowed, unlike the read paths elsewhere in this class."""
        with _LEARN_LOCK:
            return self._learn(official_id, points, length_m, key)

    def _learn(self, official_id, points, length_m, key):
        if not self._learned_path:
            raise ValueError("no learned-tracks file configured")
        doc = self._read_learned()
        if official_id in self._downloaded_ids():
            if not key:
                raise ValueError("this layout has a downloaded racing line, "
                                 "so only a recording can be assigned to it")
            doc["assignments"][key] = official_id
            self._write_learned(doc)
            return False
        finite = []
        for x, z in points:
            try:
                ok = math.isfinite(x) and math.isfinite(z)
            except TypeError:
                ok = False
            if ok:
                finite.append((x, z))
        if len(finite) < MIN_POINTS:
            raise ValueError("a lap needs at least %d finite position points" % MIN_POINTS)
        xs, zs = [p[0] for p in finite], [p[1] for p in finite]
        info = self.name(official_id) or {}
        prev = self._rows.get(official_id)
        row = {"official_id": official_id,
               "official_name": info.get("official_name") or official_id,
               "length_m": round(float(length_m), 1),
               "min_x": min(xs), "max_x": max(xs), "min_z": min(zs), "max_z": max(zs),
               "provenance": "learned",
               "reverse": {"official_id": prev["reverse"]} if prev and prev["reverse"] else None,
               "ambiguous_with": [], "flags": [],
               "path": [[round(x, 1), round(z, 1)] for x, z in finite]}
        doc["signatures"] = [r for r in doc["signatures"]
                             if not (isinstance(r, dict) and r.get("official_id") == official_id)]
        doc["signatures"].append(row)
        if key:
            doc["assignments"][key] = official_id
        self._write_learned(doc)
        return True

    def _write_learned(self, doc):
        doc["format"], doc["version"] = LEARNED_FORMAT, 1
        learned_dir = os.path.dirname(self._learned_path)
        os.makedirs(learned_dir, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=learned_dir, prefix="learned-tracks.json.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            os.replace(tmp, self._learned_path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass  # already gone
            raise
        self._reload_learned()

    def match(self, points, length_m):
        if not points or len(points) < MIN_POINTS or not length_m:
            return None
        scored = {}              # official_id -> lowest score_m seen, forward or reverse
        offline = {}             # official_id -> driven points farther than OFFLINE_M
        via_reverse = set()
        for row in self._rows.values():
            ref = row["length_m"]
            if abs(ref - length_m) > LENGTH_TOL * ref:
                continue
            x0, x1, z0, z1 = row["box"]
            m = BOX_MARGIN_M
            if any(not (x0 - m <= x <= x1 + m and z0 - m <= z <= z1 + m) for x, z in points):
                continue
            located = [row["line"].locate(x, z) for x, z in points]
            score = sum(d for _i, d, _s in located) / len(located)
            if score > MAX_SCORE_M:
                continue
            forward = _direction([i for i, _d, _s in located], len(row["line"].pts)) >= 0
            if forward:
                oid = row["id"]
            elif row["reverse"]:
                oid = row["reverse"]
                via_reverse.add(oid)
            else:
                continue
            if oid not in scored or score < scored[oid]:
                scored[oid] = score
                offline[oid] = sum(1 for _i, d, _s in located if d > OFFLINE_M)
        if not scored:
            return None
        best_id, best_score = min(scored.items(), key=lambda kv: kv[1])
        close = [oid for oid, s in scored.items() if s - best_score <= AMBIGUOUS_M]
        alternatives = []
        if len(close) > 1:
            # The layout with the fewest off-line points; a real tie still names one
            # (the closest line, then the lowest id), the rest stay as alternatives.
            best_id = min(close, key=lambda oid: (offline[oid], scored[oid], oid))
            best_score = scored[best_id]
            alternatives = sorted(oid for oid in close if oid != best_id
                                  and offline[oid] == offline[best_id])
        info = self.name(best_id)
        reverse = info["reverse"] if info is not None else best_id in via_reverse
        track = info["track"] if info is not None else best_id
        layout = info["layout"] if info is not None else ""
        found = {"id": best_id, "track": track, "layout": layout,
                 "reverse": reverse, "score_m": round(best_score, 2)}
        if alternatives:
            found["alternatives"] = alternatives
        return found
