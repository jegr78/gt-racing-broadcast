"""Load and validate an event-simulation scenario (TOML, read with tomllib).

A scenario has an optional `name`, `description`, `max_minutes` and `wait`, an `[event]`
table, an optional `[sheet.tabs]` table of extra or replaced tabs, optional `[tolerances]`
and a list of `[[step]]` tables. A step runs once its `at` trigger fires.
See tools/CLAUDE.md (Event simulation engine) for the format."""
import csv
import functools
import importlib.util
import io
import os
import re
import tomllib
from dataclasses import dataclass, field
from types import SimpleNamespace

import expect
import probes

NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")      # names that become file names
ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")          # no dot: `${id.key}` splits at the first
CHANNEL_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
ROLE_RE = re.compile(r"([a-z][a-z0-9_]{0,31})(?::([A-Za-z0-9][A-Za-z0-9 ._-]{0,63}))?")
TEMPLATE_RE = re.compile(r"\$\{([A-Za-z0-9._-]+)\}")
WINDOWS_DEVICES = {"con", "prn", "aux", "nul", *(f"com{n}" for n in range(1, 10)),
                   *(f"lpt{n}" for n in range(1, 10))}
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|h|m|s)")
_UNITS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}
_AFTER = re.compile(r"^after:([A-Za-z0-9._-]+)(?:\+(.+))?$")
_LAP = re.compile(r"^lap:leader=(\d{1,4})$")
_STATE = re.compile(r"^state:([a-z_]{1,32})$")
DEFAULT_CHECK_TIMEOUT = 5.0
DEFAULT_MAX_MINUTES = 12
MAX_MAX_MINUTES = 120              # the spec's CI timeout for the longest scenario, `full`
STEP_KEYS = {"id", "at", "role", "do", "args", "expect", "soft", "timeout", "usual", "wait", "shot",
             "caption", "chapter", "focus", "card", "named_only"}
PROGRAM_VIEW = "program"           # OBS's own recording, a view in every run
FOCUS_SIZES = (1, 2, 4)            # four views are the quarters of a driver swap
CARD_KEYS = {"title", "subtitle"}
TOP_KEYS = {"name", "description", "max_minutes", "wait", "event", "sheet", "tolerances", "step", "intro", "outro",
            "ctc", "cut_waits"}
PART_KEYS = {"description", "max_minutes", "part", "step"}   # what a part file sets itself
CTC_KEYS = {"catalog", "teams"}
CTC_TEAM_KEYS = {"name", "short", "drivers", "color", "brand"}
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
CTC_DRIVERS = (6, 12)              # a CTC lineup holds 6 to 12 drivers
EVENT_KEYS = {"league_widgets", "stints", "stint_laps", "track", "track_length_m", "start_line_m", "cars", "classes", "parts", "qualifying_part",
              "seed", "commentators", "probe", "replay", "profile", "entries", "hud_css", "drivers_css", "driver_telemetry",
              "flag_images", "second_producer", "manual_arm", "auto_failover",
              "league_graphic", "timing_host", "simulcast", "public_desk"}
# The overlay page each scenario CSS key restyles in the copied profile.
OVERLAY_CSS = {"hud_css": "hud", "drivers_css": "drivers"}
ENTRY_KEYS = {"entry", "driver"}
# Steps a solo relay cannot serve: it has no A/B feeds, no Schedule and one lobby.
SOLO_REFUSED = {("director", "next"), ("director", "approve_link"), ("commentator", "submit_link"),
                ("race_control", "restart_stint"), ("race_control", "stint_laps"), ("race_control", "restart_tyres"),
                ("race_control", "early_change"), ("race_control", "early_keep"),
                ("drivers", "next_lobby"), ("drivers", "leave_early"), ("drivers", "change"),
                ("drivers", "register_stint")}
# A relay the Control Center restarts binds GT7's real UDP port, not the run's.
TELEMETRY_REFUSED = {("producer", "relay_restart")}
TELEMETRY_ROLES = {"console"}      # roles that need the relay's own GT7 listener
COMMENTATOR_KEYS = {"name", "channel", "stint", "scheduled"}
# A root of the checks that exists only with this `[event]` key.
EVENT_ROOTS = {"relay_b": "second_producer", "timing_host": "timing_host", "ingest": "simulcast"}


class ScenarioError(ValueError):
    """A scenario that cannot run; the message names the step."""


def parse_duration(text):
    """Seconds from "500ms", "20s", "1m30s" or "2h"."""
    if not isinstance(text, str):
        raise ScenarioError(f"duration must be a string like '20s', not {text!r}")
    s = text.strip()
    pos, total = 0, 0.0
    for m in _DURATION_PART.finditer(s):
        if m.start() != pos:
            break
        total += float(m.group(1)) * _UNITS[m.group(2)]
        pos = m.end()
    if not s or pos != len(s):
        raise ScenarioError(f"not a duration: {text!r} (use e.g. '500ms', '20s', '1m30s')")
    return total


@dataclass(frozen=True)
class Trigger:
    """When a step may start: `kind` is "now", "time", "after" or "race"."""
    kind: str
    seconds: float = 0.0
    ref: str = ""
    condition: str = ""


def parse_at(text):
    if text is None or text == "":
        return Trigger("now")
    if not isinstance(text, str):
        raise ScenarioError(f"at must be a string, not {text!r}")
    m = _AFTER.match(text)
    if m:
        return Trigger("after", parse_duration(m.group(2)) if m.group(2) else 0.0, ref=m.group(1))
    m = _LAP.match(text)
    if m:
        return Trigger("race", condition=f"race.lap.leader >= {int(m.group(1))}")
    m = _STATE.match(text)
    if m:
        return Trigger("race", condition=f"race.state == '{m.group(1)}'")
    return Trigger("time", parse_duration(text))


@dataclass(frozen=True)
class Shot:
    name: str
    role: str = ""
    element: str = ""


@dataclass
class Step:
    index: int
    id: str
    role: str
    do: str
    at: Trigger
    args: dict = field(default_factory=dict)
    expect: list = field(default_factory=list)
    soft: list = field(default_factory=list)
    timeout: float = DEFAULT_CHECK_TIMEOUT
    wait: float = None                 # seconds a trigger may take to fire; None: until the run ends
    shot: Shot = None
    caption: str = None                # the film's keys, read only by a record run
    chapter: str = None
    focus: list = None
    card: dict = None                  # a title card shown before the chapter this step opens
    usual: float = None                # seconds the checks normally take; None: the tolerance
    named_only: bool = False           # from this caption on, the film's stage holds only the views each caption names

    @property
    def label(self):
        return f"step {self.index + 1} ({self.id})"


@dataclass
class Commentator:
    name: str
    channel: str
    stint: int
    scheduled: bool


@dataclass
class Scenario:
    name: str
    description: str
    max_minutes: int
    event: dict
    commentators: list
    tabs: dict
    tolerances: dict
    steps: list
    path: str = ""
    intro: dict = None                 # the film's opening and closing title cards
    outro: dict = None
    ctc: dict = None                   # the CTC simulation instance as league service, None without it
    cut_waits: bool = False            # the film cuts what no caption explains instead of speeding it up

    @property
    def run_seconds(self):
        return self.max_minutes * 60.0


def name_ok(name, pattern=NAME_RE):
    """A whole-string match that Windows can also use as a file name."""
    return (isinstance(name, str) and bool(pattern.fullmatch(name))
            and name.split(".", 1)[0].lower() not in WINDOWS_DEVICES)


def template_refs(value):
    """The step ids that `${id.key}` placeholders in `value` refer to."""
    if isinstance(value, dict):
        return set().union(set(), *(template_refs(v) for v in value.values()))
    if isinstance(value, list):
        return set().union(set(), *(template_refs(v) for v in value))
    if isinstance(value, str):
        return {m.group(1).split(".", 1)[0] for m in TEMPLATE_RE.finditer(value)}
    return set()


def role_kind(role):
    return role.split(":", 1)[0]


def _event(event):
    """Refuse an `[event]` key or value that the stack would refuse or ignore at start."""
    import stack  # its validators; importing it starts nothing
    unknown = set(event) - EVENT_KEYS
    if unknown:
        raise ScenarioError(f"unknown event key(s) {', '.join(sorted(unknown))} "
                            f"(known: {', '.join(sorted(EVENT_KEYS))})")
    stints = event.get("stints", 1)
    if type(stints) is not int or not 1 <= stints <= 255:
        raise ScenarioError(f"event.stints is a whole number 1-255, not {stints!r}")
    laps = event.get("stint_laps")
    if laps is not None and not (isinstance(laps, list) and len(laps) == stints
                                 and all(type(n) is int and 0 < n <= 999 for n in laps)):
        raise ScenarioError(f"event.stint_laps is one whole number 1-999 per stint, not {laps!r}")
    if type(event.get("seed", 7)) is not int:
        raise ScenarioError(f"event.seed is a whole number, not {event['seed']!r}")
    if not isinstance(event.get("probe", False), bool):
        raise ScenarioError(f"event.probe is true or false, not {event['probe']!r}")
    for key in ("driver_telemetry", "flag_images", "second_producer", "manual_arm", "auto_failover",
                "league_graphic", "timing_host", "simulcast", "public_desk"):
        if not isinstance(event.get(key, False), bool):
            raise ScenarioError(f"event.{key} is true or false, not {event[key]!r}")
    if "replay" in event and not (isinstance(event["replay"], str) and event["replay"].strip()):
        raise ScenarioError(f"event.replay is the path of a .gt7rec recording, not {event['replay']!r}")
    for key in OVERLAY_CSS:
        if key in event and not (isinstance(event[key], str) and event[key].strip()):
            raise ScenarioError(f"event.{key} is the path of a CSS file, not {event[key]!r}")
    if not isinstance(event.get("qualifying_part", False), bool):
        raise ScenarioError(f"event.qualifying_part is true or false, not {event['qualifying_part']!r}")
    if "entries" in event:
        _entries(event)
    try:
        if stack.PROFILES[stack.event_profile(event)].solo and stints != 1:
            raise ScenarioError(f"a solo event has one stint, not event.stints {stints}")
        if stack.PROFILES[stack.event_profile(event)].solo and event.get("second_producer"):
            raise ScenarioError("event.second_producer: a solo event has one producer, no takeover")
        for key in ("manual_arm", "auto_failover"):
            if stack.PROFILES[stack.event_profile(event)].solo and event.get(key):
                raise ScenarioError(f"event.{key}: a solo event has no A/B feeds")
        if event.get("timing_host") and not event.get("driver_telemetry", True):
            raise ScenarioError("event.timing_host: the relay publishes nothing without driver telemetry")
        if event.get("public_desk") and not (stack.event_profile(event) == "solo-pov" and event.get("timing_host")):
            raise ScenarioError("event.public_desk needs the solo-pov profile and event.timing_host")
        if event.get("simulcast") and not (stack.PROFILES[stack.event_profile(event)].solo and event.get("parts")):
            raise ScenarioError("event.simulcast needs a solo profile and event.parts: Start Part starts it")
        stack.event_classes(event, stack.event_roster(event))
        stack.event_parts(event)
        stack.event_track(event)
        stack.event_start_line(event)
        stack.event_league_widgets(event)
    except ValueError as exc:
        raise ScenarioError(str(exc)) from None


def _entries(event):
    """`[[event.entries]]`: one {entry, driver} per car, 1 to MAX_CARS, every entry once."""
    import drive  # the simulated field's limit; importing it starts nothing
    entries = event["entries"]
    if "cars" in event:
        raise ScenarioError("event.entries and event.cars both name the roster: keep one")
    if not (isinstance(entries, list) and 1 <= len(entries) <= drive.MAX_CARS):
        raise ScenarioError(f"event.entries lists 1-{drive.MAX_CARS} cars, not {entries!r}"[:200])
    seen = set()
    for i, e in enumerate(entries):
        if not (isinstance(e, dict) and set(e) == ENTRY_KEYS
                and all(isinstance(e[k], str) and e[k].strip() for k in ENTRY_KEYS)):
            raise ScenarioError(f"event.entries[{i}] is {{entry, driver}} with non-empty strings, not {e!r}")
        if e["entry"] in seen:
            raise ScenarioError(f"event.entries[{i}]: entry {e['entry']!r} appears twice")
        seen.add(e["entry"])


def _event_roles(event, steps, registry):
    """A role whose party runs only with an `[event]` switch (`needs_event`) needs that switch."""
    for step in steps:
        for role in (step.role, step.shot.role if step.shot else ""):
            key = getattr(registry.get(role_kind(role)), "needs_event", "") if role else ""
            if key and not event.get(key):
                raise ScenarioError(f"{step.label}: {role!r} acts on what only a scenario with "
                                    f"[event] {key} = true runs")


def _ctc_roles(ctc, steps, registry):
    """A role that acts on CTC needs [ctc]; a member role names its member."""
    for step in steps:
        for role in (step.role, step.shot.role if step.shot else ""):
            cls = registry.get(role_kind(role)) if role else None
            if cls is None:
                continue
            if getattr(cls, "needs_ctc", False) and not ctc:
                raise ScenarioError(f"{step.label}: {role!r} acts on CTC, which only a scenario with [ctc] runs")
            if getattr(cls, "by_member", False) and ":" not in role:
                raise ScenarioError(f"{step.label}: {role!r} is `{role_kind(role)}:<member>`, a member of "
                                    "the stand-in's guild")


def check_members(scn, registry, members):
    """Refuse a member role (`discord:<member>`) whose member the stand-in's guild does not have."""
    for step in scn.steps:
        for role in (step.role, step.shot.role if step.shot else ""):
            cls = registry.get(role_kind(role)) if role else None
            if not getattr(cls, "by_member", False):
                continue
            name = role.split(":", 1)[1]
            if name not in members:
                raise ScenarioError(f"{step.label}: {name!r} is no member of the stand-in's guild "
                                    f"(known: {', '.join(sorted(members))})")


def _solo_steps(event, steps):
    profile = stack_profile(event)
    for step in steps:
        kind = role_kind(step.role)
        if profile.solo and (kind, step.do) in SOLO_REFUSED:
            raise ScenarioError(f"{step.label}: {step.role}.{step.do} needs A/B feeds or stints, "
                                "which a solo profile has none of")
        if profile.telemetry and (kind, step.do) in TELEMETRY_REFUSED:
            raise ScenarioError(f"{step.label}: {step.role}.{step.do} starts a relay on GT7's own telemetry "
                                "port, which a run of a solo POV profile must not bind")
        if kind in TELEMETRY_ROLES and not profile.telemetry:
            raise ScenarioError(f"{step.label}: {step.role} sends GT7 telemetry to the relay, which only "
                                "a solo POV profile reads")


def stack_profile(event):
    import stack  # its profile table; importing it starts nothing
    return stack.PROFILES[stack.event_profile(event)]


def _ctc(raw, event):
    """`[ctc]`: two teams whose PSN IDs are the run's only driver names. -> (table, entries)."""
    if raw is None:
        return None, None
    if not isinstance(raw, dict):
        raise ScenarioError("ctc must be a table")
    unknown = set(raw) - CTC_KEYS
    if unknown:
        raise ScenarioError(f"ctc: unknown key(s) {', '.join(sorted(unknown))} (known: {', '.join(sorted(CTC_KEYS))})")
    for key in ("cars", "entries"):
        if key in event:
            raise ScenarioError(f"event.{key} beside [ctc]: the roster comes from ctc.teams")
    catalog = raw.get("catalog", "~/.ctc-sim/catalog-seed.zip")
    if not isinstance(catalog, str) or not catalog.strip():
        raise ScenarioError("ctc.catalog is the path of the catalog seed archive")
    teams = raw.get("teams")
    if not isinstance(teams, list) or len(teams) != 2:
        raise ScenarioError("ctc.teams holds exactly two teams")
    entries, seen = [], set()
    for i, team in enumerate(teams):
        where = f"ctc.teams[{i}]"
        if not isinstance(team, dict):
            raise ScenarioError(f"{where} must be a table")
        if set(team) - CTC_TEAM_KEYS:
            raise ScenarioError(f"{where}: unknown key(s) {', '.join(sorted(set(team) - CTC_TEAM_KEYS))}")
        for key in ("name", "short"):
            if not isinstance(team.get(key), str) or not team[key].strip():
                raise ScenarioError(f"{where}.{key} must be a non-empty string")
        looks = {}
        import stack  # its brand table; importing it starts nothing
        if "color" in team:
            if not (isinstance(team["color"], str) and COLOR_RE.fullmatch(team["color"])):
                raise ScenarioError(f"{where}.color is a #rrggbb colour, not {team['color']!r}")
            looks["color"] = team["color"]
        if "brand" in team:
            if not (isinstance(team["brand"], str) and os.path.isfile(stack.brand_logo(team["brand"]))):
                raise ScenarioError(f"{where}.brand names a brand of src/assets/brands, not {team['brand']!r}")
            looks["brand"] = team["brand"]
        drivers = team.get("drivers")
        if not (isinstance(drivers, list) and CTC_DRIVERS[0] <= len(drivers) <= CTC_DRIVERS[1]
                and all(isinstance(d, str) and d.strip() for d in drivers)):
            raise ScenarioError(f"{where}.drivers lists {CTC_DRIVERS[0]}-{CTC_DRIVERS[1]} PSN IDs")
        for n, driver in enumerate(drivers, 1):
            if driver in seen:
                raise ScenarioError(f"{where}: driver {driver!r} appears twice")
            seen.add(driver)
            entries.append({"entry": f"{team['short']} {n}", "driver": driver, **looks})
    if len(entries) > stack_max_cars():
        raise ScenarioError(f"ctc.teams hold {len(entries)} drivers, more than {stack_max_cars()} cars")
    return {"catalog": catalog, "teams": [dict(t, drivers=list(t["drivers"])) for t in teams]}, entries


def stack_max_cars():
    import drive  # the simulated field's limit; importing it starts nothing
    return drive.MAX_CARS


def _scenario_path(value, path, where):
    """`value` as an absolute path: a relative one names a file beside the scenario."""
    if os.path.isabs(value):
        return value
    if not path:
        raise ScenarioError(f"{where} is a relative path, but this scenario has no file to resolve it from: "
                            "give an absolute path")
    return os.path.join(os.path.dirname(path), value)


def _resolve_paths(event, steps, registry, path):
    """Make the replay and overlay css paths of the event and the steps' path args absolute."""
    if "replay" in event:
        event["replay"] = _scenario_path(event["replay"], path, "event.replay")
    for key in OVERLAY_CSS:
        if key in event:
            event[key] = _scenario_path(event[key], path, f"event.{key}")
            if not os.path.isfile(event[key]):
                raise ScenarioError(f"event.{key} names no file: {event[key]}")
    for step in steps:
        for key in getattr(registry[role_kind(step.role)], "path_args", {}).get(step.do, ()):
            if key not in step.args:
                continue
            value = step.args[key]
            if not (isinstance(value, str) and value.strip()):
                raise ScenarioError(f"{step.label}: args.{key} is a file path, not {value!r}")
            step.args[key] = _scenario_path(value, path, f"{step.label}: args.{key}")


def _commentators(event):
    out, seen = [], set()
    for i, raw in enumerate(event.get("commentators") or []):
        where = f"event.commentators[{i}]"
        if not isinstance(raw, dict):
            raise ScenarioError(f"{where} must be a table")
        if set(raw) - COMMENTATOR_KEYS:
            raise ScenarioError(f"{where}: unknown key(s) {', '.join(sorted(set(raw) - COMMENTATOR_KEYS))}")
        name = raw.get("name")
        channel = raw.get("channel")
        stint = raw.get("stint", i + 1)
        if not isinstance(name, str) or not name.strip():
            raise ScenarioError(f"{where}.name must be a non-empty string")
        if not name_ok(channel, CHANNEL_RE):
            raise ScenarioError(f"{where}.channel must match {CHANNEL_RE.pattern}")
        if not isinstance(stint, int) or not 1 <= stint <= 255:
            raise ScenarioError(f"{where}.stint must be an integer 1-255")
        if channel.lower() in seen:
            raise ScenarioError(f"{where}.channel {channel!r} is used twice")
        seen.add(channel.lower())
        out.append(Commentator(name.strip(), channel, stint, bool(raw.get("scheduled", False))))
    return out


def _tabs(sheet):
    tabs = (sheet or {}).get("tabs") or {}
    if not isinstance(tabs, dict):
        raise ScenarioError("sheet.tabs must be a table of tab name -> rows")
    for name, rows in tabs.items():
        if not (isinstance(rows, list) and all(isinstance(r, list) for r in rows)):
            raise ScenarioError(f"sheet.tabs.{name} must be a list of rows (lists of strings)")
        if not all(isinstance(c, (str, int, float, bool)) for r in rows for c in r):
            raise ScenarioError(f"sheet.tabs.{name} cells must be strings, numbers or booleans")
    return {name: [[str(c) for c in r] for r in rows] for name, rows in tabs.items()}


def _checks(raw, where, key, roots):
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not (isinstance(raw, list) and all(isinstance(e, str) for e in raw)):
        raise ScenarioError(f"{where}: {key} must be a list of expressions")
    for text in raw:
        try:
            probes.check_relay_reads(expect.compile_expr(text, roots))
        except (expect.ExpectError, ValueError) as exc:
            raise ScenarioError(f"{where}: {key} {text!r}: {exc}") from None
    return list(raw)


@functools.cache
def _relay():
    """The relay module for its Sheet parsers and role rule; loading it starts nothing."""
    import stack  # puts src/scripts on sys.path, which the relay imports from
    path = os.path.join(stack.ROOT, "src", "relay", "racecast-feeds.py")
    spec = importlib.util.spec_from_file_location("racecast_feeds_rules", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _csv(rows):
    out = io.StringIO()
    csv.writer(out).writerows(rows)
    return out.getvalue()


def _final_commentators(event, comms, tabs):
    """{asset key: name} of everyone the relay makes a commentator from the Sheet the run
    serves (the event's tabs after `[sheet.tabs]`): a Schedule or Qualifying streamer or a
    Crew row with a truthy Commentator flag."""
    import stack
    relay = _relay()
    final = {k.lower(): v for k, v in stack.sheet_tabs(SimpleNamespace(event=event, commentators=comms,
                                                                        tabs=tabs)).items()}
    names = [n for tab in ("schedule", "qualifying")
             for (_u, n, _s, _l) in relay.ScheduleSource._parse_rows(_csv(final.get(tab) or [])) or [] if n.strip()]
    names += [m[0] for m in relay.CrewSource._parse_full(_csv(final.get("crew") or [])) if m[3]]
    return {relay.asset_key(n): n.strip() for n in names}


def _check_commentator(role, registry, commentators, where):
    """Refuse a commentator role without a crew name or with one the scenario does not have."""
    cls = registry.get(role_kind(role))
    if cls is None or not getattr(cls, "by_commentator", False):
        return
    name, commentators = (role.split(":", 1)[1] if ":" in role else ""), commentators or {}
    if not name:
        raise ScenarioError(f"{where}: {role!r} is `{role_kind(role)}:<crew name>`")
    if _relay().asset_key(name) not in commentators:
        raise ScenarioError(f"{where}: {name!r} is no commentator of the Schedule, Qualifying or Crew tab "
                            f"(known: {', '.join(sorted(commentators.values())) or 'none'})")


def _shot(raw, where):
    if raw is None:
        return None
    if isinstance(raw, str):
        raw = {"name": raw}
    if not isinstance(raw, dict) or set(raw) - {"name", "role", "element"}:
        raise ScenarioError(f"{where}: shot must be a name or a table with name, role, element")
    name = raw.get("name")
    if not name_ok(name):
        raise ScenarioError(f"{where}: shot name {name!r} must match {NAME_RE.pattern} "
                            "and not be a Windows device name")
    return Shot(name, str(raw.get("role") or ""), str(raw.get("element") or ""))


def _text(raw, key, where):
    value = raw.get(key)
    if value is not None and not (isinstance(value, str) and value.strip()):
        raise ScenarioError(f"{where}: {key} must be a non-empty string")
    return value


def _card(raw, key, where):
    card = raw.get(key)
    if card is None:
        return None
    if not (isinstance(card, dict) and set(card) == CARD_KEYS
            and all(isinstance(v, str) and v.strip() for v in card.values())):
        raise ScenarioError(f"{where}{key} must be a table with a non-empty title and subtitle")
    return {"title": card["title"], "subtitle": card["subtitle"]}


def _focus(raw, where):
    focus = raw.get("focus")
    if focus is None:
        return None
    if not (isinstance(focus, list) and focus and all(isinstance(v, str) for v in focus)):
        raise ScenarioError(f"{where}: focus must be a list of view names")
    for view in focus:
        if focus.count(view) > 1:
            raise ScenarioError(f"{where}: focus names {view!r} twice")
    if len(focus) not in FOCUS_SIZES:
        raise ScenarioError(f"{where}: focus names 1, 2 or 4 views, not {len(focus)}")
    return list(focus)


def _check_focus(steps, registry):
    """Refuse a focus on a view the run never records: a page role of a step, a tab such a
    role opens (`<role>:<tab>`), or program."""
    views = {PROGRAM_VIEW}
    for s in steps:
        cls = registry[role_kind(s.role)]
        if getattr(cls, "recorded", False):
            views |= {s.role} | {f"{s.role}:{tab}" for tab in getattr(cls, "tabs", ())}
    for step in steps:
        for view in step.focus or ():
            if view not in views:
                raise ScenarioError(f"{step.label}: focus {view!r} is no view of this run "
                                    f"(views: {', '.join(sorted(views))})")


def _check_stint_labels(steps, registry, event, comms, tabs):
    """Refuse a link step whose stint the relay would refuse to write: a label outside the
    Configuration tab's Stints column."""
    import stack
    from roles.party import stint_label
    config = {k.lower(): v for k, v in stack.sheet_tabs(SimpleNamespace(event=event, commentators=comms,
                                                                         tabs=tabs)).items()}["configuration"]
    vocab = _relay().parse_config_vocab(_csv(config))["stint"]
    for step in steps:
        if step.do in getattr(registry[role_kind(step.role)], "vocab_stint_actions", ()) and "stint" in step.args:
            label = stint_label(step.args["stint"])
            if label not in vocab:
                raise ScenarioError(f"{step.label}: {label!r} is not in the Configuration stint vocabulary "
                                    f"(it has: {', '.join(vocab) or 'none'})")


def _step(i, raw, registry, roots, default_wait=None, commentators=None):
    where = f"step {i + 1}"
    if not isinstance(raw, dict):
        raise ScenarioError(f"{where} must be a table")
    unknown = set(raw) - STEP_KEYS
    if unknown:
        raise ScenarioError(f"{where}: unknown key(s) {', '.join(sorted(unknown))}")
    role, do = raw.get("role"), raw.get("do")
    if not isinstance(role, str) or not ROLE_RE.fullmatch(role):
        raise ScenarioError(f"{where}: role {role!r} must be `kind` or `kind:instance` "
                            f"({ROLE_RE.pattern})")
    if not isinstance(do, str) or not do:
        raise ScenarioError(f"{where}: do is required")
    sid = raw.get("id", do)
    if not name_ok(sid, ID_RE):
        raise ScenarioError(f"{where}: id {sid!r} must match {ID_RE.pattern} "
                            "and not be a Windows device name")
    where = f"step {i + 1} ({sid})"
    cls = registry.get(role_kind(role))
    if cls is None:
        raise ScenarioError(f"{where}: unknown role {role!r} (known: {', '.join(sorted(registry))})")
    _check_commentator(role, registry, commentators, where)
    if do not in cls.action_names():
        raise ScenarioError(f"{where}: role {role_kind(role)!r} has no action {do!r} "
                            f"(has: {', '.join(cls.action_names())})")
    args = raw.get("args", {})
    if not isinstance(args, dict):
        raise ScenarioError(f"{where}: args must be a table")
    timeout = parse_duration(raw["timeout"]) if "timeout" in raw else DEFAULT_CHECK_TIMEOUT
    usual = parse_duration(raw["usual"]) if "usual" in raw else None
    if usual is not None and usual > timeout:
        raise ScenarioError(f"{where}: usual {usual:g}s is longer than the step's timeout {timeout:g}s")
    wait = parse_duration(raw["wait"]) if "wait" in raw else default_wait
    shot = _shot(raw.get("shot"), where)
    if shot and shot.role and not ROLE_RE.fullmatch(shot.role):
        raise ScenarioError(f"{where}: shot role {shot.role!r} must be `kind` or `kind:instance`")
    if shot and shot.role and role_kind(shot.role) not in registry:
        raise ScenarioError(f"{where}: shot role {shot.role!r} is unknown")
    if shot and shot.role:
        _check_commentator(shot.role, registry, commentators, where)
    try:
        at = parse_at(raw.get("at"))
    except ScenarioError as exc:
        raise ScenarioError(f"{where}: {exc}") from None
    chapter, card = _text(raw, "chapter", where), _card(raw, "card", where + ": ")
    if card and not (chapter and raw.get("caption")):
        raise ScenarioError(f"{where}: a card opens a chapter: the step needs a chapter and a caption")
    named_only = raw.get("named_only", False)
    if not isinstance(named_only, bool):
        raise ScenarioError(f"{where}: named_only must be true or false")
    if named_only and not raw.get("caption"):
        raise ScenarioError(f"{where}: named_only needs a caption")
    return Step(i, sid, role, do, at, args, _checks(raw.get("expect"), where, "expect", roots),
                _checks(raw.get("soft"), where, "soft", roots), timeout, wait, shot,
                _text(raw, "caption", where), chapter, _focus(raw, where), card, usual, named_only)


def from_dict(data, registry, name="scenario", path="", roots=expect.ROOTS):
    if not isinstance(data, dict):
        raise ScenarioError("a scenario is a TOML table")
    unknown = set(data) - TOP_KEYS
    if unknown:
        raise ScenarioError(f"unknown top-level key(s) {', '.join(sorted(unknown))}")
    name = data.get("name", name)
    if not name_ok(name):
        raise ScenarioError(f"name {name!r} must match {NAME_RE.pattern} and not be a Windows device name")
    event = data.get("event") or {}
    if not isinstance(event, dict):
        raise ScenarioError("event must be a table")
    _event(event)
    event = dict(event)
    ctc, entries = _ctc(data.get("ctc"), event)
    if entries is not None:
        event["entries"] = entries
    if ctc and event.get("second_producer"):
        raise ScenarioError("event.second_producer beside [ctc]: a CTC run has one producer")
    for key in ("league_graphic", "timing_host"):
        if ctc and event.get(key):
            raise ScenarioError(f"event.{key} beside [ctc]: it needs the simulated league service")
    roots = tuple(r for r in roots if r not in EVENT_ROOTS or event.get(EVENT_ROOTS[r]))
    if ctc:
        roots = tuple(r for r in roots if r != "league")
    max_minutes = data.get("max_minutes", DEFAULT_MAX_MINUTES)
    if type(max_minutes) is not int or not 1 <= max_minutes <= MAX_MAX_MINUTES:
        raise ScenarioError(f"max_minutes must be a whole number 1-{MAX_MAX_MINUTES}, not {max_minutes!r}")
    default_wait = parse_duration(data["wait"]) if "wait" in data else None
    raw_steps = data.get("step") or []
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ScenarioError("a scenario needs at least one [[step]]")
    comms, tabs = _commentators(event), _tabs(data.get("sheet"))
    names = _final_commentators(event, comms, tabs)
    for i, c in enumerate(comms):
        if _relay().asset_key(c.name) not in names:
            raise ScenarioError(f"event.commentators[{i}]: {c.name!r} is no commentator of the final "
                                "Schedule, Qualifying or Crew tab ([sheet.tabs] replaced them)")
    steps, ids = [], {}
    for i, raw in enumerate(raw_steps):
        step = _step(i, raw, registry, roots, default_wait, names)
        if step.id in ids:
            raise ScenarioError(f"{step.label}: id {step.id!r} is not unique "
                                f"(also step {ids[step.id] + 1}); give one of them an id")
        if step.at.kind == "after" and step.at.ref not in ids:
            raise ScenarioError(f"{step.label}: at refers to {step.at.ref!r}, which is not an "
                                "earlier step")
        for ref in sorted(template_refs(step.args)):
            if ref not in ids:
                raise ScenarioError(f"{step.label}: args refers to {ref!r}, which is not an "
                                    "earlier step")
        ids[step.id] = i
        steps.append(step)
    _solo_steps(event, steps)
    _ctc_roles(ctc, steps, registry)
    _event_roles(event, steps, registry)
    _check_focus(steps, registry)
    _resolve_paths(event, steps, registry, path)
    for step in steps:
        check = getattr(registry[role_kind(step.role)], "check_args", None)
        problem = check(step.do, step.args, ctc) if check else None
        if problem:
            raise ScenarioError(f"{step.label}: {problem}")
    _check_stint_labels(steps, registry, event, comms, tabs)
    cut_waits = data.get("cut_waits", False)
    if not isinstance(cut_waits, bool):
        raise ScenarioError("cut_waits must be true or false")
    tolerances = data.get("tolerances") or {}
    if not isinstance(tolerances, dict):
        raise ScenarioError("tolerances must be a table")
    slow = tolerances.get("state_s", 2.0)
    if not isinstance(slow, (int, float)) or slow < 0:
        raise ScenarioError("tolerances.state_s must be a non-negative number")
    for step in steps:
        if step.usual is not None and step.usual <= slow:
            raise ScenarioError(f"step {step.id}: usual {step.usual:g}s is not above tolerances.state_s {slow:g}s")
    return Scenario(name, str(data.get("description") or ""), max_minutes, event,
                    comms, tabs, {"state_s": float(slow)},
                    steps, path, _card(data, "intro", ""), _card(data, "outro", ""), ctc, cut_waits)


def _part(data, path):
    """The scenario of a part file: the steps `from`-`to` of the scenario `of` beside it, after
    the part's own [[step]] tables. Everything but PART_KEYS comes from the whole. An own step
    with `copy = "<id>"` is that step of the whole, and one without `at` follows the one before it."""
    part = data["part"]
    if not isinstance(part, dict) or set(part) - {"of", "from", "to"} or not name_ok(part.get("of")):
        raise ScenarioError("part is a table with `of`, a scenario beside this one, and `from` or `to`, step ids")
    if set(data) - PART_KEYS:
        raise ScenarioError(f"a part takes {', '.join(sorted(set(data) - PART_KEYS))} from {part['of']!r}")
    with open(os.path.join(os.path.dirname(os.path.abspath(path)), part["of"] + ".toml"), "rb") as fh:
        whole = tomllib.load(fh)
    if "part" in whole:
        raise ScenarioError(f"part.of names {part['of']!r}, which is a part itself")
    whole.pop("name", None)      # a part is named after its own file
    steps = whole.get("step") or []
    index = {s.get("id", s.get("do")): i for i, s in enumerate(steps)}

    def at(sid, where):
        if not isinstance(sid, str) or sid not in index:
            raise ScenarioError(f"{where} names {sid!r}, no step of {part['of']!r}")
        return index[sid]
    cut = steps[at(part["from"], "part.from") if "from" in part else 0:
                at(part["to"], "part.to") + 1 if "to" in part else len(steps)]
    if not cut or len(cut) == len(steps):
        raise ScenarioError(f"the part holds {len(cut)} of the {len(steps)} steps of {part['of']!r}")
    own = []
    for raw in data.get("step") or []:
        raw = dict(raw)
        if "copy" in raw:
            if set(raw) - {"copy", "at"}:
                raise ScenarioError(f"the copied step {raw['copy']!r} takes only its own `at`")
            source = steps[at(raw.pop("copy"), "copy")]
            raw = {**{k: v for k, v in source.items() if k != "at"}, **raw}
        if own and "at" not in raw:
            raw["at"] = f"after:{own[-1].get('id', own[-1].get('do'))}"
        own.append(raw)
    return {**whole, **{k: v for k, v in data.items() if k not in ("part", "step")}, "step": own + cut}


def load(path, registry):
    with open(path, "rb") as fh:
        data = tomllib.load(fh)
    if "part" in data:
        data = _part(data, path)
    stem = os.path.splitext(os.path.basename(path))[0]
    return from_dict(data, registry, name=stem, path=os.path.abspath(path))


def find(name_or_path, directory):
    """A bundled scenario by name, or a path to a TOML file."""
    if os.path.isfile(name_or_path):
        return name_or_path
    if not name_ok(name_or_path):
        raise ScenarioError(f"no scenario {name_or_path!r}")
    path = os.path.join(directory, name_or_path + ".toml")
    if not os.path.isfile(path):
        known = sorted(f[:-5] for f in os.listdir(directory) if f.endswith(".toml"))
        raise ScenarioError(f"no scenario {name_or_path!r} (bundled: {', '.join(known)})")
    return path
