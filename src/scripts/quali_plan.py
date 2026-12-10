"""The qualifying segment plan (#1512): which teams drive which segment.

The Qualifying tab lists the segments in running order; its optional `Class` and
`Entrants` columns restrict each one. Entrants is a roster group (`A`) or an advance
rule (`top 7 of Q1 A, Q1 B`) that names earlier segments. Pure functions, stdlib only.
"""
import re

MAX_TOP = 99
_TOP_RE = re.compile(r"^top\s+(\d+)\s+of\s+(.*)$", re.I)
_RULE_HINT = "write the advance rule as 'top N of Q1, Q2' with N from 1 to 99"


def _norm(text):
    return " ".join(str(text or "").split())


def _key(text):
    return _norm(text).casefold()


def parse_entrants(text):
    """An Entrants cell -> None (every team), {"group": name} or {"top": n, "of": [labels]}.
    Raises ValueError with an operator-readable message for a broken advance rule."""
    text = _norm(text)
    if not text:
        return None
    if not (text.lower().startswith("top ") or text.lower() == "top"):
        return {"group": text}
    mt = _TOP_RE.match(text)
    if not mt or not mt.group(1).isascii() or not 1 <= int(mt.group(1)) <= MAX_TOP:
        raise ValueError(_RULE_HINT)
    labels = []
    for part in mt.group(2).split(","):
        label = _norm(part)
        if label and label not in labels:
            labels.append(label)
    if not labels:
        raise ValueError(_RULE_HINT)
    return {"top": int(mt.group(1)), "of": labels}


def build(rows, plan):
    """The segments in sheet order: [{label, line, class, entrants, rule, error}].

    `rows` are the schedule's (url, name, stint, line) tuples, `plan` maps a sheet
    line to its {"class", "entrants"} cells. `rule` is the raw Entrants text."""
    out, seen = [], []
    for _url, _name, stint, line in rows:
        label = (stint or "").strip()
        if not label:
            continue
        cells = (plan or {}).get(line) or {}
        seg = {"label": label, "line": line, "class": _norm(cells.get("class")),
               "entrants": None, "rule": _norm(cells.get("entrants")), "error": None}
        try:
            seg["entrants"] = parse_entrants(seg["rule"])
        except ValueError as exc:
            seg["error"] = str(exc)
        if _key(label) in seen:
            seg["error"] = f"the label {label} is already used by an earlier row"
        elif seg["entrants"] and "top" in seg["entrants"]:
            unknown = [s for s in seg["entrants"]["of"] if _key(s) not in seen]
            if unknown:
                seg["error"] = "an advance rule names only earlier segments: " + ", ".join(unknown)
        seen.append(_key(label))
        out.append(seg)
    return out


def has_plan(segments):
    """True when any segment carries a class or an Entrants cell."""
    return any(s["class"] or s["rule"] for s in segments)


def entrants(segment, roster, advanced=None):
    """The roster entries allowed in `segment`, in roster order.

    `roster` maps entry -> details (`qualiGroup`, `carClass`); `advanced(label)`
    returns the confirmed entries of an advance segment, or None while unconfirmed."""
    if segment.get("error"):
        return []
    rule = segment.get("entrants")
    if rule is None:
        out = list(roster)
    elif "group" in rule:
        group = _key(rule["group"])
        out = [e for e, d in roster.items() if _key((d or {}).get("qualiGroup")) == group]
    else:
        confirmed = advanced(segment["label"]) if advanced else None
        allowed = set(confirmed) if isinstance(confirmed, list) else set()
        out = [e for e in roster if e in allowed]
    cls = _key(segment.get("class"))
    if cls:
        out = [e for e in out if _key((roster[e] or {}).get("carClass")) == cls]
    return out


def segments_for(entry, segments, roster, advanced=None):
    """The labels of the segments `entry` may register for, in sheet order."""
    return [s["label"] for s in segments if entry in entrants(s, roster, advanced)]
