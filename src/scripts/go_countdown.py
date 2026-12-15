"""Race Control's GO countdowns (#1436): per car, the seconds after its class's reference
until Race Control gives the driver the GO. Display only: nothing here moves a car,
a distance or a gap.

Two kinds of rows:
- restart: under a staggered restart (`keep`) every held car of the crash's grid, its
  seconds prefilled with its grid delay behind its class's first car in the restart
  order. That car's box exit starts the class. Race Control's edits, starts and GO
  ticks belong to one crash and one run of it; the rows live while the grid holds.
- rejoin: a car Race Control enters a time for, shortly before the driver change. Its
  class starts when the class leader's car stands in its box; a row ends when a car of
  its team leaves a box on a fresh lobby counter. The stint switch plays no part.
  A manual row (`noref`) is a leader's rejoin: it has no reference and no time, and
  waits for Race Control's GO.

Either kind ends when its car leaves the box (`out`, early when clearly before zero)
or when Race Control ticks GO given. Every time is wall clock. Stdlib only.
"""
import math

EARLY_S = 1.0         # a box exit this far before zero counts as early
DONE_SHOW_S = 10.0    # an ended row stays on the desks this long
MAX_SECONDS = 3600.0
MAX_REJOIN = 64       # rejoin rows at once


def seconds_value(v):
    """`v` as countdown seconds; ValueError when it is not a number from 0 to MAX_SECONDS."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) \
            or not 0 <= v <= MAX_SECONDS:
        raise ValueError(f"seconds are a number from 0 to {int(MAX_SECONDS)}")
    return round(float(v), 1)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def _times(d):
    return {str(k): float(v) for k, v in (d or {}).items() if _num(v) is not None} \
        if isinstance(d, dict) else {}


class Board:
    def __init__(self, doc=None):
        self._rejoin = {}
        self._restart = None
        self._cars = []           # the restart rows of the last sync, in restart order
        self._changed = False
        if isinstance(doc, dict):
            self._load(doc)

    def _load(self, doc):
        for entry, row in (doc.get("rejoin") or {}).items() if isinstance(doc.get("rejoin"), dict) else ():
            if len(self._rejoin) >= MAX_REJOIN:
                break
            if not isinstance(row, dict) or _num(row.get("at")) is None:
                continue
            seconds = row.get("seconds")
            self._rejoin[str(entry)] = {
                "class": str(row.get("class") or ""), "seconds": _num(seconds), "at": float(row["at"]),
                "start": _num(row.get("start")), "out": _num(row.get("out")),
                "early": row.get("early") is True, "given": _num(row.get("given")),
                "noref": row.get("noref") is True}
        r = doc.get("restart")
        if isinstance(r, dict) and isinstance(r.get("key"), list) and len(r["key"]) == 2:
            self._restart = {"key": list(r["key"]), "edits": {k: v for k, v in _times(r.get("edits")).items()},
                             "starts": _times(r.get("starts")), "entry_starts": _times(r.get("entry_starts")),
                             "given": _times(r.get("given")), "ended": r.get("ended") is True,
                             "audited": [str(n) for n in r.get("audited") or [] if isinstance(n, str)]}

    def state(self):
        """The board for the actions file."""
        doc = {}
        if self._rejoin:
            doc["rejoin"] = {n: dict(r) for n, r in self._rejoin.items()}
        if self._restart is not None:
            doc["restart"] = {k: (list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v)
                              for k, v in self._restart.items()}
        return doc

    def take_changed(self):
        """Whether the board changed since the last call: then the actions file needs it."""
        changed, self._changed = self._changed, False
        return changed

    def sync(self, now, restart=None, change=None):
        """Follow the race. `restart`: None outside a staggered restart's grid, else
        {"key": [crash, run], "cars": [{"entry", "class", "delay_s", "sent"}], "ended"} in
        the restart order, `sent` its box exit, `ended` once the hold is over. `change`: {"refs": {class: when its standing
        leader began standing}, "out": {entry: its newest box exit in a fresh lobby}}.
        Returns the rows that ended by a box exit now: [(entry, early)]."""
        ended = self._sync_restart(restart)
        change = change or {}
        refs, outs = change.get("refs") or {}, change.get("out") or {}
        for entry, row in list(self._rejoin.items()):
            if row["out"] is None and row["given"] is None:
                if row["start"] is None and not row["noref"] and refs.get(row["class"]) is not None:
                    row["start"] = float(refs[row["class"]])
                    self._changed = True
                out = outs.get(entry)
                if out is not None and out >= row["at"]:
                    row["out"] = float(out)
                    row["early"] = self._early(row["start"], row["seconds"], out)
                    ended.append((entry, row["early"]))
                    self._changed = True
            end = row["out"] if row["out"] is not None else row["given"]
            if end is not None and now - end > DONE_SHOW_S:
                del self._rejoin[entry]
                self._changed = True
        return ended

    def _sync_restart(self, restart):
        if restart is None:
            self._cars = []
            if self._restart is not None:
                self._restart, self._changed = None, True
            return []
        key, over = list(restart["key"]), restart.get("ended") is True
        if self._restart is None or self._restart["key"] != key:
            self._restart = {"key": key, "edits": {}, "starts": {}, "entry_starts": {}, "given": {},
                             "audited": [], "ended": over}
            self._changed = True
        if self._restart["ended"]:
            self._cars = []
            return []
        first = {}
        for car in restart["cars"]:
            first.setdefault(car["class"], car)
        cars, ended = [], []
        for car in restart["cars"]:
            lead = first[car["class"]]
            prefill = None if car["delay_s"] is None or lead["delay_s"] is None \
                else round(max(0.0, car["delay_s"] - lead["delay_s"]), 1)
            cars.append(dict(car, prefill=prefill, ref=lead["sent"]))
            if car["sent"] is not None and car["entry"] not in self._restart["audited"]:
                self._restart["audited"].append(car["entry"])
                self._changed = True
                row = self._restart_row(cars[-1])
                ended.append((car["entry"], row["early"]))
        self._cars = [] if over else cars
        if over:
            self._restart["ended"], self._changed = True, True
        return ended

    def _restart_row(self, car):
        r = self._restart
        n = car["entry"]
        seconds = r["edits"].get(n, car["prefill"])
        start = r["entry_starts"].get(n, r["starts"].get(car["class"], car["ref"]))
        out, given = car["sent"], r["given"].get(n)
        if out is not None and given is not None:      # whichever came first ended it
            out, given = (out, None) if out < given else (None, given)
        return {"entry": n, "class": car["class"], "kind": "restart", "seconds": seconds,
                "prefill": car["prefill"], "edited": n in r["edits"], "start": start,
                "out": out, "given": given,
                "early": out is not None and self._early(start, seconds, out), "noref": False}

    @staticmethod
    def _early(start, seconds, out):
        if start is None:
            return True                       # it left before its class's reference
        return seconds is not None and out < start + seconds - EARLY_S

    def _restart_entries(self):
        return {c["entry"] for c in self._cars}

    def set_seconds(self, entry, seconds, cls, now):
        """Race Control's time for `entry`: a held car's own seconds (None goes back to the
        grid's), else a rejoin row (None removes it). ValueError when there is none to remove."""
        if seconds is not None:
            seconds = seconds_value(seconds)
        if entry in self._restart_entries():
            if seconds is None:
                self._restart["edits"].pop(entry, None)
            else:
                self._restart["edits"][entry] = seconds
            self._changed = True
            return
        row = self._rejoin.get(entry)
        if seconds is None:
            if row is None:
                raise ValueError("no countdown for this entry")
            del self._rejoin[entry]
        elif row is None or row["out"] is not None or row["given"] is not None:
            if row is None and len(self._rejoin) >= MAX_REJOIN:
                raise ValueError(f"at most {MAX_REJOIN} rejoin countdowns")
            self._rejoin[entry] = {"class": cls, "seconds": seconds, "at": now, "start": None,
                                   "out": None, "early": False, "given": None, "noref": False}
        else:
            row["seconds"] = seconds
        self._changed = True

    def set_manual(self, entry, cls, now):
        """A rejoin row for `entry` without a reference: it waits for Race Control's GO."""
        if entry in self._restart_entries():
            raise ValueError("a held car of the restart has its own countdown")
        row = self._rejoin.get(entry)
        if row is None and len(self._rejoin) >= MAX_REJOIN:
            raise ValueError(f"at most {MAX_REJOIN} rejoin countdowns")
        self._rejoin[entry] = {"class": cls, "seconds": None, "at": now, "start": None,
                               "out": None, "early": False, "given": None, "noref": True}
        self._changed = True

    def drop_rejoins(self):
        """Drop every rejoin row that has not ended; their entries."""
        gone = [e for e, r in self._rejoin.items() if r["out"] is None and r["given"] is None]
        for entry in gone:
            del self._rejoin[entry]
        self._changed = self._changed or bool(gone)
        return gone

    def manual(self, entry):
        """Whether `entry` has a manual rejoin row."""
        row = self._rejoin.get(entry)
        return row is not None and row["noref"]

    def start(self, now, cls=None, entry=None):
        """Start by hand the waiting rows of class `cls` or the row of `entry`, from `now`.
        ValueError when none waits."""
        started = 0
        for row in self.rows(now):
            if row["state"] != "pending" or (entry is not None and row["entry"] != entry) \
                    or (cls is not None and (row["class"] != cls or row["noref"])):
                continue
            if row["kind"] == "restart":
                if entry is not None:
                    self._restart["entry_starts"][entry] = now
                else:
                    self._restart["starts"][row["class"]] = now
            else:
                self._rejoin[row["entry"]]["start"] = now
            started += 1
        if not started:
            raise ValueError("no countdown waits to start")
        self._changed = True

    def give(self, entry, now):
        """Race Control gave `entry` the GO. ValueError when its row has ended or there is none."""
        row = next((r for r in self.rows(now) if r["entry"] == entry), None)
        if row is None or row["state"] not in ("pending", "running"):
            raise ValueError("no running countdown for this entry")
        if row["kind"] == "restart":
            self._restart["given"][entry] = now
        else:
            self._rejoin[entry]["given"] = now
        self._changed = True

    def rows(self, now):
        """The rows the desks show: running ones by time left, then waiting ones, then
        those ended in the last DONE_SHOW_S."""
        rows = [self._restart_row(c) for c in self._cars]
        for n, r in self._rejoin.items():
            rows.append({"entry": n, "class": r["class"], "kind": "rejoin", "seconds": r["seconds"],
                         "prefill": None, "edited": True, "start": r["start"], "out": r["out"],
                         "given": r["given"], "early": r["early"], "noref": r["noref"]})
        out = []
        for row in rows:
            end = row["out"] if row["out"] is not None else row["given"]
            if end is not None:
                if now - end > DONE_SHOW_S:
                    continue
                row["state"] = "out" if row["out"] is not None else "given"
            else:
                row["state"] = "pending" if row["start"] is None else "running"
            row["left_s"] = None if row["start"] is None or row["seconds"] is None \
                else round(row["seconds"] - (now - row["start"]), 1)
            out.append(row)
        rank = {"running": 0, "pending": 1, "out": 2, "given": 2}
        out.sort(key=lambda r: (rank[r["state"]],
                                r["left_s"] if r["state"] == "running" and r["left_s"] is not None
                                else (r["seconds"] if r["seconds"] is not None else math.inf)))
        return out
