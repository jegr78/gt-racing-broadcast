#!/usr/bin/env python3
"""Pure authorization policy for the funnelled /console namespace (#216).

Identity is not authorization: a verified token proves *who* (see console_auth),
the live roster resolves *roles* (see resolve_roles in the relay), and THIS module
decides whether a given role set may reach a given /console subpath. No I/O, no
token or crypto logic, no routes. The _console_auth handler wires identity to
roles to decide().

The matrix mirrors the relay's real segment-list routes (do_GET/do_POST in
src/relay/racecast-feeds.py); keep the two in sync. Spec: the
role-based-funnel-access design, sections C (matrix) and D (step-up).
"""

import collections

# Capabilities. A resolved role set is a subset of {COMMENTATOR, DIRECTOR,
# PRODUCER}. ANY is the policy keyword for "any authenticated identity, whatever
# its roles"; it is never a member of a role set.
COMMENTATOR = "commentator"
DIRECTOR = "director"
PRODUCER = "producer"
# Race Control (#244): the race desk (red flag, driver race data). The role string is
# "race_control" and the director-only HUD Setup banner is "racecontrol", so the
# two never collide.
RACE_CONTROL = "race_control"
RACE_ENGINEER = "race_engineer"
ANY = "any"

# Decision outcomes returned by decide().
ALLOW = "allow"
FORBIDDEN = "forbidden"
STEP_UP_REQUIRED = "step_up_required"
NOT_FOUND = "not_found"

Requirement = collections.namedtuple("Requirement", ("capability", "step_up"))


# The driver telemetry desk routes (#1114), reached as /console/drivers/* by directors
# and /console/race-control/drivers/* by Race Control. /drivers/data and the race
# reset stay on the tailnet. Race start (`race/start`) is a race rebuild that Race Control and
# directors reach under /console; the relay locks it once a race is under way. A counting
# race that was never armed and has no started timer can still be rebuilt from there; the
# desk warns before that press, by design.
_DRIVER_DESK_GET = {("race",), ("readiness",), ("requests",), ("invite",), ("timing-link",), ("snapshot",),
                    ("race", "recording"), ("race", "recording", "at"), ("race", "recording", "csv")}
_DRIVER_DESK_POST = {("reassign",), ("disconnect",), ("race", "recording"),
                     ("requests", "approve"), ("requests", "correct"), ("requests", "reject"),
                     ("requests", "reject-pending"), ("requests", "approve-pending"),
                     ("race", "recording", "event")} | {
    ("race", a) for a in ("settings", "start", "unlock-start", "final-lap", "finish", "red-flag", "restart-mode",
                          "release", "rejoin", "correct", "change", "fastest", "quali", "quali-lap", "compound",
                          "estimate", "retire", "driver-name", "stint-laps",
                          "formation-lap", "hud-message", "safety-car", "red-flag-answer", "restart-point", "restart-order", "restart-stint",
                          "red-flag-end", "restart-tyres", "tyre-set",
                          "go-time", "go-start", "go-given", "go-manual", "dc", "early-exit-dismiss", "session-doubt",
                          "quali-advance", "tower-sync")}


def _driver_desk_route(rest, method):
    return tuple(rest) in (_DRIVER_DESK_GET if method == "GET" else _DRIVER_DESK_POST)


def min_capability(segments, method="GET"):
    """Map a /console request to its minimum Requirement, or None if the route is
    not a recognized console route. *segments* is the path AFTER the /console
    prefix (e.g. /console/set/stint/4 -> ["set","stint","4"]). Ordering is
    most-specific-first, matching the relay's own dispatch."""
    p = list(segments)

    # Producer plus step-up: irreversible broadcast-control ops (spec D).
    if len(p) == 3 and p[:2] == ["set", "stint"]:
        return Requirement(PRODUCER, True)
    # takeover/* are the producer-takeover PULL endpoints (spec section H). They
    # are console-only, not relay routes; the live takeover is /set/stint/<n>.
    if p and p[0] == "takeover" and len(p) >= 2:
        return Requirement(PRODUCER, True)
    if p == ["cockpit", "versions"]:
        return Requirement(PRODUCER, True)

    # Producer view; opening the page alone needs no step-up.
    if p == ["prod"]:
        return Requirement(PRODUCER, False)

    # Director: feed, schedule, timer, setup and pov control.
    # Switching race against qualifying is a Director-Panel control, auth-free on the
    # tailnet, so over the Funnel it is director-tier without step-up: as
    # producer plus step-up the panel's plain relayCall got a 403. `["mode"]` alone
    # is not a route and falls through to NOT_FOUND.
    if len(p) == 2 and p[0] == "mode":
        return Requirement(DIRECTOR, False)
    if p == ["next"]:
        return Requirement(DIRECTOR, False)
    if len(p) == 2 and p[0] == "next":
        return Requirement(DIRECTOR, False)
    if len(p) == 2 and p[0] == "prev":
        return Requirement(DIRECTOR, False)
    if p == ["reload"] or (len(p) == 2 and p[0] == "reload"):
        return Requirement(DIRECTOR, False)
    if len(p) == 3 and p[0] == "set":          # ["set", A|B, n]; stint handled above
        return Requirement(DIRECTOR, False)
    if len(p) == 3 and p[:2] == ["resync", "stint"]:   # in-session director recovery
        return Requirement(DIRECTOR, False)
    if p == ["panel"]:
        return Requirement(DIRECTOR, False)
    if p and p[0] == "pov":                     # all /pov/* are control
        return Requirement(DIRECTOR, False)
    if len(p) == 2 and p[0] == "telemetry" and p[1] in ("show", "hide", "toggle"):
        return Requirement(DIRECTOR, False)   # HUD telemetry block show/hide
    if len(p) == 3 and p[0] == "telemetry" and p[1] in ("record", "replay-marker", "replay"):
        return Requirement(DIRECTOR, False)   # telemetry recording start/stop/toggle
    if len(p) == 3 and p[0] == "feed" and p[2] in ("activate", "deactivate", "quality"):
        return Requirement(DIRECTOR, False)   # feed arm/disarm (#492) + quality profile (#493)
    if p and p[0] == "obs":                     # all /obs/* are relay-mediated OBS control
        return Requirement(DIRECTOR, False)
    if p and p[0] == "parts":                   # relay-mediated broadcast Part control (#395)
        return Requirement(DIRECTOR, False)
    if p and p[0] == "buttons":                 # /console/buttons/* -> Companion proxy (#236)
        return Requirement(DIRECTOR, False)
    if p and p[0] == "setup" and p != ["setup", "data"]:
        return Requirement(DIRECTOR, False)
    if len(p) >= 2 and p[0] == "timer" and p[1] != "data":
        return Requirement(DIRECTOR, False)
    if p in (["schedule", "set"], ["qualifying", "set"],
             ["schedule", "sync"], ["qualifying", "sync"]):
        return Requirement(DIRECTOR, False)
    if p == ["schedule", "data"] or p == ["qualifying", "data"]:
        # These carry per-stint stream URLs, so a commentator must not read them
        # over the Funnel. The panel is the sole consumer.
        return Requirement(DIRECTOR, False)
    if p in (["event", "title"], ["event", "track"]):
        return Requirement(DIRECTOR, False)
    if p and p[0] == "league":                  # league result status and actions (#1254)
        return Requirement(DIRECTOR, False)
    # Driver telemetry: connections, readiness and the race with its actions (#1114).
    # The dashboard, live or with the tower's delay, and its track line: the cockpit's view, no controls.
    if method == "GET" and (p in (["drivers", "dashboard"], ["drivers", "dashboard", "live"], ["drivers", "line"])
                            or len(p) == 3 and p[:2] == ["drivers", "brand"]):
        return Requirement(ANY, False)
    if p and p[0] == "drivers" and _driver_desk_route(p[1:], method):
        return Requirement(DIRECTOR, False)
    if p == ["submissions"] or (len(p) == 2 and p[0] == "submissions"):
        return Requirement(DIRECTOR, False)
    if p and p[0] == "cues":                    # /cues/send|data|presets|reload
        return Requirement(DIRECTOR, False)
    if p and p[0] == "substitution":            # /substitution/latest (GET) + /note (POST)
        return Requirement(DIRECTOR, False)

    # Exact radio routes only. Any verified sign-in may use them; the relay then
    # requires the profile's opt-in (driver_radio_access), no role grants them.
    if method == "GET" and p in (["driver-radio"], ["driver-radio", "messages-view"]):
        return Requirement(ANY, False)
    if (method == "GET" and p in (["driver-radio", "access"], ["driver-radio", "setup"], ["driver-radio", "setups"], ["driver-radio", "snapshot"], ["driver-radio", "messages"], ["driver-radio", "native"], ["driver-radio", "coach"])) or (
            method == "POST" and p in (["driver-radio", "setup"], ["driver-radio", "setups"], ["driver-radio", "service"], ["driver-radio", "answer"], ["driver-radio", "request"], ["driver-radio", "native"], ["driver-radio", "coach"])):
        return Requirement(ANY, False)

    if method == "GET" and (p == ["race-engineer"] or len(p) == 2 and p[0] == "race-engineer" and p[1] in ("access", "snapshot", "history", "lap", "reference", "compare", "trace", "outline")):
        return Requirement(RACE_ENGINEER,False)
    # The one shared write on the Engineer desk: the reference pin.
    if method == "POST" and p == ["race-engineer", "pin"]:
        return Requirement(RACE_ENGINEER, False)

    # Race control: the page, its redacted-schedule data endpoint, and the
    # quick-note send plus presets (#244, #376). The desk reuses the ANY cockpit
    # monitors below; only these are race_control-gated.
    if p == ["race-control"] or (len(p) == 2 and p[0] == "race-control"
                                 and p[1] in ("data", "cues", "presets", "track", "red-flag")):
        return Requirement(RACE_CONTROL, False)
    # The same driver telemetry controls as the Director Panel's /drivers/* (#1114).
    if len(p) >= 2 and p[:2] == ["race-control", "drivers"] and _driver_desk_route(p[2:], method):
        return Requirement(RACE_CONTROL, False)

    # Health monitor: the page and its combined data endpoint. It carries no stream
    # URLs, so any authenticated console subject may view it, the same tier as the
    # cockpit monitors. takeover/health is the producer step-up pull, already
    # matched above.
    if p == ["health-monitor"] or p == ["health-monitor", "data"] or \
       (len(p) == 3 and p[:2] == ["health-monitor", "assets"]):
        return Requirement(ANY, False)

    # Event notes and public document links: shared read-only crew information.
    # No stream URLs, so the same tier as the cockpit monitors.
    if p == ["event-notes", "data"]:
        return Requirement(ANY, False)

    # Commentator: own-row stream-link submission.
    if p == ["submit"] or p == ["cockpit", "submit"]:
        return Requirement(COMMENTATOR, False)

    # Any authenticated subject: read-only monitors and identity-forced chat.
    # ["console"], ["data"] and ["program"] are console-only shell and landing
    # pages, not relay-route mirrors.
    if p == ["logo"]:
        return Requirement(ANY, False)
    if p in ([], ["status"], ["console"], ["data"], ["program"]):
        return Requirement(ANY, False)
    if len(p) == 3 and p[:2] == ["preview", "source"]:   # solo inputs, maybe off program
        return Requirement(DIRECTOR, False)
    if p and p[0] in ("hud", "preview", "splitscreen"):
        return Requirement(ANY, False)
    if len(p) == 3 and p[:2] == ["overlay", "fonts"]:
        return Requirement(ANY, False)
    if p in (["timer", "data"], ["setup", "data"]):
        return Requirement(ANY, False)
    if p in (["chat", "data"], ["chat", "reload"], ["chat", "send"]):
        return Requirement(ANY, False)
    if p in (["cockpit"], ["cockpit", "data"], ["cockpit", "program"],
             ["cockpit", "program-audio"],  # on-air program-audio MP3 stream
             ["cockpit", "timer"], ["cockpit", "chat", "data"],
             ["cockpit", "chat", "send"],
             ["cockpit", "cues"], ["cockpit", "cues", "ack"],
             ["cockpit", "rc-notes"],      # RC->commentator notes read (#376)
             ["cockpit", "cue-back"]):     # commentator->director cue-back send (#377)
        return Requirement(ANY, False)

    # Cockpit graphics browser: read-only list plus file serve, the same tier as
    # /cockpit/program. The file route is 3 segments; resolve_graphic validates
    # the filename server-side, not here.
    if p == ["cockpit", "graphics"]:
        return Requirement(ANY, False)
    # Crew graphic takes: the handler checks role and GRAPHICS_TAKE per graphic.
    if p in (["cockpit", "graphic-takes"], ["cockpit", "graphic-takes", "request"]):
        return Requirement(ANY, False)
    if len(p) == 3 and p[:2] == ["cockpit", "graphics"]:
        return Requirement(ANY, False)

    # Root graphics browser: the same read-only list and file serve as
    # /cockpit/graphics, reached without the /cockpit prefix so the Director Panel
    # widget also loads on the token-less tailnet /panel. Under /console it must be
    # ANY so the gate's generic ALLOW fall-through serves any authenticated
    # subject. The file route is 2 segments, validated by resolve_graphic.
    if p == ["graphics"]:
        return Requirement(ANY, False)
    if len(p) == 2 and p[0] == "graphics":
        return Requirement(ANY, False)

    return None


def decide(roles, segments, method="GET", has_step_up=False):
    """Policy decision for a /console request. Identity is assumed already
    verified by the caller; *roles* is the resolved capability set (possibly
    empty), *has_step_up* the caller's shared-producer-secret check result.
    Returns ALLOW / FORBIDDEN / STEP_UP_REQUIRED / NOT_FOUND."""
    req = min_capability(segments, method)
    if req is None:
        return NOT_FOUND
    if req.capability != ANY and req.capability not in roles:
        return FORBIDDEN
    if req.step_up and not has_step_up:
        return STEP_UP_REQUIRED
    return ALLOW
