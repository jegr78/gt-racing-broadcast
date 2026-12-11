"""Each team's tyre sets per compound (#1476), for Race Control, the stewards and the
commentators; never on the public timing.

A set counts for the car's start, for every lobby change, for a red flag restart set to
"new set" and for a pit stop Race Control confirmed as a tyre change. A DC uses up the set
on the car: its rejoin is a lobby change, so a new set. The race's tyre
log (`race_distance`, row `tyre_log`) names the events; the ledger keeps the sets in the
actions file, so they survive a relay restart."""

CODES = ("RS", "RM", "RH", "I", "W")   # Racing Soft/Medium/Hard, Intermediate, Wet
KINDS = ("start", "stop", "lobby", "restart")
MAX_ENTRIES = 200
MAX_ITEMS = 200
_EVENT_KIND = {"box": "stop", "change": "lobby", "restart": "restart"}


def _item(raw):
    """A stored item, or None when malformed."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    code, change = raw.get("code"), raw.get("change")
    if code is not None and code not in CODES:
        return None
    if raw["kind"] == "stop":
        if change not in (True, False, None) or (change is True and code is None):
            return None
    else:
        change = None
    return {"kind": raw["kind"], "code": code, "change": change}


class Ledger:
    def __init__(self, doc=None):
        self._items = {}
        raw = doc.get("entries") if isinstance(doc, dict) else None
        for entry, items in (raw.items() if isinstance(raw, dict) else ()):
            if not isinstance(entry, str) or not entry or not isinstance(items, list) \
                    or len(self._items) >= MAX_ENTRIES:
                continue
            kept = [i for i in (_item(x) for x in items[:MAX_ITEMS]) if i is not None]
            if kept:
                self._items[entry] = kept
        self._seen = {}        # entry -> tyre log length already taken
        self._from_log = {}    # entry -> {log index: item index}
        self._dc = set()       # entries out with a DC at the last observe

    def doc(self):
        return {"entries": {e: [dict(i) for i in items] for e, items in self._items.items()}}

    def entries(self):
        return sorted(self._items)

    def taken(self, lengths):
        """{entry: tyre log length} a restored race's logs already had: those events are
        in the saved sets, the ones after them count."""
        for entry, n in lengths.items():
            if isinstance(entry, str) and type(n) is int and n >= 0:
                self._seen[entry], self._from_log[entry] = n, {}

    def observe(self, rows, counting, compounds, restart_new, dc=()):
        """Take the race rows' new tyre events. `counting` is whether the race counts,
        `compounds` {entry: code} the desk's compounds, `restart_new` whether a restart
        counts a new set, or a callable asked only when a restart comes, `dc` the entries
        out with a confirmed DC. True when a set was added or changed."""
        self._dc = set(dc)
        changed = False
        for row in rows:
            entry, log = row.get("entry"), row.get("tyre_log")
            if not isinstance(entry, str) or not entry or not isinstance(log, list):
                continue
            seen = self._seen.get(entry)
            if seen is None or len(log) < seen:
                self._seen[entry], self._from_log[entry] = len(log), {}
                seen = len(log)
            items = self._items.get(entry)
            if items is None:
                if not counting or row.get("distance_m") is None or len(self._items) >= MAX_ENTRIES:
                    continue
                items = self._items[entry] = [{"kind": "start", "code": compounds.get(entry), "change": None}]
                changed = True
            changed |= self._convert(entry, log, compounds)
            for index in range(seen, len(log)):
                kind = _EVENT_KIND.get(log[index])
                if kind == "restart" and callable(restart_new):
                    restart_new = restart_new()
                if kind is None or len(items) >= MAX_ITEMS or (kind == "restart" and not restart_new):
                    continue
                code = None if kind == "stop" else compounds.get(entry)
                items.append({"kind": kind, "code": code, "change": None})
                self._from_log[entry][index] = len(items) - 1
                changed = True
            self._seen[entry] = len(log)
        return changed

    def _convert(self, entry, log, compounds):
        """A counted box stop that turned out to be a driver change is the lobby set."""
        changed = False
        for index, at in self._from_log.get(entry, {}).items():
            item = self._items[entry][at]
            if index < len(log) and log[index] == "change" and item["kind"] == "stop":
                code = item["code"] if item["change"] else compounds.get(entry)
                item.update(kind="lobby", code=code, change=None)
                changed = True
        return changed

    def set_compound(self, entry, code):
        """Race Control entered `code` for `entry`: it confirms a tyre change at an
        undecided newest stop, or names the compound of the set on the car. False
        without a set, and during a DC, whose set is used up: the rejoin's set takes the
        desk's compound."""
        if entry in self._dc:
            return False
        items = [i for i in self._items.get(entry) or () if i["kind"] != "stop" or i["change"] is not False]
        if not items or code not in CODES:
            return False
        items[-1].update(code=code, change=True if items[-1]["kind"] == "stop" else None)
        return True

    def decide(self, entry, index, change, code=None):
        """Race Control's decision on set `index` of `entry`: a stop's tyre change to
        `code` or no change, another set's compound `code`. ValueError for anything else."""
        items = self._items.get(entry) or []
        if type(index) is not int or not 0 <= index < len(items):
            raise ValueError("no tyre set of that entry at that index")
        if items[index]["kind"] != "stop" and change is not True:
            raise ValueError("a start, lobby or restart set counts: name its compound")
        if change is True:
            if code not in CODES:
                raise ValueError("a tyre change names its compound: " + ", ".join(CODES))
            items[index].update(change=True, code=code)
        elif change is False:
            items[index].update(change=False, code=None)
        else:
            raise ValueError("change is true or false")

    def summary(self, entry):
        """{sets: {code: n}, text, pending: [{index, kind, code}]} of `entry`."""
        sets, pending = {}, []
        for index, item in enumerate(self._items.get(entry) or ()):
            if item["kind"] == "stop" and item["change"] is None or item["kind"] != "stop" and item["code"] is None:
                pending.append({"index": index, "kind": item["kind"], "code": item["code"]})
            elif item["code"] is not None and (item["kind"] != "stop" or item["change"]):
                sets[item["code"]] = sets.get(item["code"], 0) + 1
        ordered = {c: sets[c] for c in CODES if c in sets}
        return {"sets": ordered, "text": " · ".join(f"{c} {n}" for c, n in ordered.items()),
                "pending": pending}

    def summaries(self):
        return {e: self.summary(e) for e in self._items}
