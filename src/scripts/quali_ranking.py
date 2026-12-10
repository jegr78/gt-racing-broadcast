"""The knockout ranking of a qualifying segment plan (#1513).

A segment without an advance rule is stage 1 of its class; a `top N of ...` segment is
one stage after the deepest segment it names. Segments of one stage combine by lap
time. A later stage orders only the teams that reached it, a team without a time there
ranks last of them by its place in the stage before, and every team out earlier keeps
its place behind. Each class ranks within its own segments; the classes follow the
order of their first segment. With the cars' classes, a segment without a Class is
shared: a class's own segments take their cars from it and rank them ahead of the
rest of that class. Pure functions, stdlib only.
"""
import json

RESULT_TITLE = "Qualifying result"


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
    def __init__(self, segments, times, advanced, classes=None):
        self.segs = snapshot(segments)
        self.classes = None if classes is None else {e: label_key(c) for e, c in classes.items()}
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

    def _in(self, entry, cls):
        return cls is None or self.classes.get(entry, "") == cls

    def own_class(self, seg):
        """The class a segment takes its entries from: its Class, None without a class map."""
        return (label_key(seg["class"]) or None) if self.classes is not None else None

    def proposed(self, seg):
        rule = seg["entrants"]
        return self.combined(rule["of"], self.own_class(seg))[:rule["top"]]

    def members(self, key, cls=None):
        """The entries of class `cls` (any by default) that reached segment `key`."""
        if (key, cls) not in self._members:
            seg = self.by_key[key]
            rule = seg["entrants"]
            if seg["error"]:
                out = []
            elif rule and "top" in rule:
                confirmed = self.advanced.get(key)
                out = list(confirmed) if isinstance(confirmed, list) else self.proposed(seg)
            else:
                out = list(self.times.get(key) or ())
            self._members[(key, cls)] = [e for e in out if self._in(e, cls)]
        return self._members[(key, cls)]

    def best(self, keys, cls=None):
        """{entry: (ms, at, label)} of each reaching entry's best time over `keys`."""
        out = {}
        for key in keys:
            rows = self.times.get(key) or {}
            for entry in self.members(key, cls):
                ms, at = rows.get(entry, (None, None))
                cur = out.get(entry)
                if ms is not None and (cur is None or tie_key(ms, at, "") < tie_key(cur[0], cur[1], "")):
                    out[entry] = (ms, at, self.by_key[key]["label"])
        return out

    def combined(self, labels, cls=None):
        """The entries of class `cls` with a time in the named segments, fastest first."""
        best = self.best([label_key(n) for n in labels if label_key(n) in self.by_key], cls)
        return sorted(best, key=lambda e: tie_key(best[e][0], best[e][1], e))

    def rank_class(self, keys, cls=None):
        order, placed = [], {}
        for stage in sorted({self.stage[k] for k in keys}):
            segs = [k for k in keys if self.stage[k] == stage]
            reached = {e for k in segs for e in self.members(k, cls)}
            best = self.best(segs, cls)
            timed = sorted(best, key=lambda e: tie_key(best[e][0], best[e][1], e))
            prior = {e: i for i, e in enumerate(order)}
            untimed = sorted((e for e in reached if e not in best), key=lambda e: (prior.get(e, len(prior)), e))
            for e in timed:
                placed[e] = (best[e][0], best[e][2], stage)
            for e in untimed:
                placed[e] = (None, None, stage)
            order = timed + untimed + [e for e in order if e not in reached]
        return [(e,) + placed[e] for e in order]


def proposal(segment, segments, times, advanced=None, classes=None):
    """The entries a `top N of ...` segment would take: the top N with a time of the
    named segments combined, by `tie_key`, of the segment's Class only when `classes`
    {entry: class} is given. `times` maps a segment label to {entry: (ms, at)};
    `advanced` {label: [entries]} holds confirmed lists."""
    rule = segment.get("entrants") or {}
    if segment.get("error") or "top" not in rule:
        return []
    plan = _Plan(segments, times, advanced, classes)
    return plan.proposed(plan.by_key[label_key(segment["label"])])


def _blocks(plan):
    """[(segment keys, class or None)] in ranking order. Each Class ranks its own
    segments; with a class map a segment without a Class is shared by every class
    that has its own segments, and ranks the cars of no such class last."""
    groups = {}
    for seg in plan.segs:
        groups.setdefault(label_key(seg["class"]), []).append(label_key(seg["label"]))
    if plan.classes is None or "" not in groups or len(groups) < 2:
        return [(keys, None) for keys in groups.values()]
    shared = groups.pop("")
    order = [label_key(s["label"]) for s in plan.segs]
    return [([k for k in order if k in shared or k in keys], cls) for cls, keys in groups.items()] \
        + [(shared, None)]


def rank(segments, times, advanced=None, classes=None):
    """The qualifying result of a plan: [{entry, best_ms, segment, stage}] in grid
    order. `best_ms` and `segment` are the time and segment that placed the entry,
    None for a team that reached a stage without a time there. `classes` {entry:
    class} splits segments without a Class among the classes (`_blocks`). Entries
    with times only where the plan did not place them follow by their best time,
    stage None."""
    plan = _Plan(segments, times, advanced, classes)
    out, seen = [], set()
    for keys, cls in _blocks(plan):
        for entry, ms, label, stage in plan.rank_class(keys, cls):
            if entry not in seen:
                seen.add(entry)
                out.append({"entry": entry, "best_ms": ms, "segment": label, "stage": stage})
    rest = {}
    for key, rows in (times or {}).items():
        for entry, (ms, at) in rows.items():
            cur = rest.get(entry)
            if entry not in seen and (cur is None or tie_key(ms, at, "") < tie_key(cur[0], cur[1], "")):
                rest[entry] = (ms, at, (key or None) if ms is not None else None)
    for entry in sorted(rest, key=lambda e: tie_key(rest[e][0], rest[e][1], e)):
        out.append({"entry": entry, "best_ms": rest[entry][0], "segment": rest[entry][2], "stage": None})
    return out


def result_page(rows, title=RESULT_TITLE, kind="result", cls=""):
    """A result page {title, kind, class, rows: [{pos, entry, best_ms, gap_ms}]} of
    `rows` [{entry, best_ms, stage?}] in their order. The gap is to the first time of
    the row's own stage, rows without a `stage` sharing one; the first time of a later
    stage and a row of stage None (the plan did not place it) show none."""
    first, out = {}, []
    for i, r in enumerate(rows):
        ms, stage, gap = r["best_ms"], r.get("stage", 0), None
        if ms is not None and stage is not None:
            if stage in first:
                gap = ms - first[stage] if ms >= first[stage] else None
            else:
                gap = None if first else 0
                first[stage] = ms
        out.append({"pos": i + 1, "entry": r["entry"], "best_ms": ms, "gap_ms": gap})
    return {"title": title, "kind": kind, "class": cls, "rows": out}


def pages(segments, times, advanced=None, classes=None):
    """The result pages of a plan, per class in the order of its first segment: each
    segment with a time, each stage of more than one segment combined (titled by its
    labels joined with " + "), then the class's knockout result. With several classes
    each title starts with the class name. `classes` {entry: class} splits segments
    without a Class among the classes as `rank` does; such a segment has one page."""
    plan = _Plan(segments, times, advanced, classes)
    blocks = _blocks(plan)
    final = {r["entry"]: r for r in rank(segments, times, advanced, classes)}
    place = {e: i for i, e in enumerate(final)}
    out, placed, shown = [], set(), set()

    def ranked(keys, cls):
        reached = {e for k in keys for e in plan.members(k, cls)}
        best = plan.best(keys, cls)
        timed = sorted(best, key=lambda e: tie_key(best[e][0], best[e][1], e))
        # A team without a time follows by its place in the result, as on the grid.
        rest = sorted((e for e in reached if e not in best), key=lambda e: (place.get(e, len(place)), e))
        return [{"entry": e, "best_ms": best[e][0]} for e in timed] + [{"entry": e, "best_ms": None} for e in rest]
    named = len([1 for keys, _c in blocks if any(plan.by_key[k]["class"] for k in keys)]) > 1
    for n, (keys, cls) in enumerate(blocks):
        name = next((plan.by_key[k]["class"] for k in keys if plan.by_key[k]["class"]), "")
        prefix = f"{name} · " if named and name else ""
        for stage in sorted({plan.stage[k] for k in keys}):
            segs = [k for k in keys if plan.stage[k] == stage and plan.best([k])]
            for k in segs:
                if k in shown:
                    continue
                shown.add(k)
                shared = not plan.by_key[k]["class"]
                out.append(result_page(ranked([k], None if shared else cls),
                                       ("" if shared else prefix) + plan.by_key[k]["label"], "segment",
                                       plan.by_key[k]["class"]))
            shared = not any(plan.by_key[k]["class"] for k in segs)
            if len(segs) > 1 and tuple(segs) not in shown:
                shown.add(tuple(segs) if shared else None)
                title = " + ".join(plan.by_key[k]["label"] for k in segs)
                out.append(result_page(ranked(segs, None if shared else cls), ("" if shared else prefix) + title,
                                       "stage", "" if shared else name))
        rows = [final[e] for e, *_ in plan.rank_class(keys, cls) if e in final and e not in placed]
        if n == len(blocks) - 1:
            rows += [r for r in final.values() if r["stage"] is None and r["entry"] not in placed]
        if not rows and n:
            continue
        placed.update(r["entry"] for r in rows)
        out.append(result_page(rows, prefix + RESULT_TITLE, "result", name))
    return out
