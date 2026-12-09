"""The knockout ranking of a qualifying segment plan (#1513).

A segment without an advance rule is stage 1 of its class; a `top N of ...` segment is
one stage after the deepest segment it names. Segments of one stage combine by lap
time. A later stage orders only the teams that reached it, a team without a time there
ranks last of them by its place in the stage before, and every team out earlier keeps
its place behind. Each class ranks within its own segments; the classes follow the
order of their first segment. Pure functions, stdlib only.
"""
import json


def label_key(text):
    return " ".join(str(text or "").split()).casefold()


def tie_key(ms, at, entry):
    """The sort key of a lap: faster first, no time last. The league default for equal
    times: the time set first (`at`, wall time) wins; without a set time, entry name."""
    return (ms is None, ms or 0, at is None, at or 0.0, entry)


def snapshot(segments):
    """The plan's ranking structure: [{label, class, entrants, error}], one per label;
    a broken segment keeps its label with entrants None and error True."""
    out, seen = [], set()
    for seg in segments or ():
        if label_key(seg["label"]) in seen:
            continue
        seen.add(label_key(seg["label"]))
        err = bool(seg.get("error"))
        rule = None if err else seg.get("entrants")
        out.append({"label": seg["label"], "class": seg.get("class") or "",
                    "entrants": None if rule is None else json.loads(json.dumps(rule)),
                    "error": err})
    return out


class _Plan:
    def __init__(self, segments, times, advanced):
        self.segs = snapshot(segments)
        self.by_key = {label_key(s["label"]): s for s in self.segs}
        self.times = {}
        for key, rows in (times or {}).items():
            self.times.setdefault(label_key(key), {}).update(rows)
        self.advanced = {label_key(k): v for k, v in (advanced or {}).items()}
        self._members, self.stage = {}, {}
        for seg in self.segs:
            rule = seg["entrants"]
            named = [self.stage.get(label_key(n), 1) for n in rule["of"]] if rule and "top" in rule else []
            self.stage[label_key(seg["label"])] = 1 + max(named) if named else 1

    def members(self, key):
        """The entries that reached segment `key`."""
        if key not in self._members:
            seg = self.by_key[key]
            rule = seg["entrants"]
            if seg["error"]:
                out = []
            elif rule and "top" in rule:
                confirmed = self.advanced.get(key)
                out = list(confirmed) if isinstance(confirmed, list) else self.combined(rule["of"])[:rule["top"]]
            else:
                out = list(self.times.get(key) or ())
            self._members[key] = out
        return self._members[key]

    def best(self, keys):
        """{entry: (ms, at, label)} of each reaching entry's best time over `keys`."""
        out = {}
        for key in keys:
            rows = self.times.get(key) or {}
            for entry in self.members(key):
                ms, at = rows.get(entry, (None, None))
                cur = out.get(entry)
                if ms is not None and (cur is None or tie_key(ms, at, "") < tie_key(cur[0], cur[1], "")):
                    out[entry] = (ms, at, self.by_key[key]["label"])
        return out

    def combined(self, labels):
        """The entries with a time in the named segments, fastest first."""
        best = self.best([label_key(n) for n in labels if label_key(n) in self.by_key])
        return sorted(best, key=lambda e: tie_key(best[e][0], best[e][1], e))

    def rank_class(self, keys):
        order, placed = [], {}
        for stage in sorted({self.stage[k] for k in keys}):
            segs = [k for k in keys if self.stage[k] == stage]
            reached = {e for k in segs for e in self.members(k)}
            best = self.best(segs)
            timed = sorted(best, key=lambda e: tie_key(best[e][0], best[e][1], e))
            prior = {e: i for i, e in enumerate(order)}
            untimed = sorted((e for e in reached if e not in best), key=lambda e: (prior.get(e, len(prior)), e))
            for e in timed:
                placed[e] = (best[e][0], best[e][2], stage)
            for e in untimed:
                placed[e] = (None, None, stage)
            order = timed + untimed + [e for e in order if e not in reached]
        return [(e,) + placed[e] for e in order]


def proposal(segment, segments, times, advanced=None):
    """The entries a `top N of ...` segment would take: the top N with a time of the
    named segments combined, by `tie_key`. `times` maps a segment label to
    {entry: (ms, at)}; `advanced` {label: [entries]} holds confirmed lists."""
    rule = segment.get("entrants") or {}
    if segment.get("error") or "top" not in rule:
        return []
    return _Plan(segments, times, advanced).combined(rule["of"])[:rule["top"]]


def rank(segments, times, advanced=None):
    """The qualifying result of a plan: [{entry, best_ms, segment, stage}] in grid
    order. `best_ms` and `segment` are the time and segment that placed the entry,
    None for a team that reached a stage without a time there. Entries only under a
    segment the plan does not name follow by their best time, stage None."""
    plan = _Plan(segments, times, advanced)
    classes = {}
    for seg in plan.segs:
        classes.setdefault(label_key(seg["class"]), []).append(label_key(seg["label"]))
    out, seen = [], set()
    for keys in classes.values():
        for entry, ms, label, stage in plan.rank_class(keys):
            if entry not in seen:
                seen.add(entry)
                out.append({"entry": entry, "best_ms": ms, "segment": label, "stage": stage})
    rest = {}
    for key, rows in (times or {}).items():
        if label_key(key) in plan.by_key and not plan.by_key[label_key(key)]["error"]:
            continue
        for entry, (ms, at) in rows.items():
            cur = rest.get(entry)
            if entry not in seen and (cur is None or tie_key(ms, at, "") < tie_key(cur[0], cur[1], "")):
                rest[entry] = (ms, at, (key or None) if ms is not None else None)
    for entry in sorted(rest, key=lambda e: tie_key(rest[e][0], rest[e][1], e)):
        out.append({"entry": entry, "best_ms": rest[entry][0], "segment": rest[entry][2], "stage": None})
    return out
