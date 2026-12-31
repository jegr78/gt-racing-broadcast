#!/usr/bin/env python3
"""Stdlib unit checks for the /console authorization policy (#216 phase 2).
Run: python3 tests/test_console.py"""
import importlib.util, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import test_driver_tower as tower  # noqa: E402


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


cp = _load("console_policy", os.path.join("src", "scripts", "console_policy.py"))


def _cap(segs, method="GET"):
    r = cp.min_capability(segs, method)
    return None if r is None else (r.capability, r.step_up)


def t_driver_requests_are_desk_routes_only():
    for segs in (["drivers", "requests"], ["race-control", "drivers", "requests"]):
        assert _cap(segs) is not None, segs
    assert _cap(["drivers", "requests"]) == (cp.DIRECTOR, False)
    assert _cap(["race-control", "drivers", "requests"]) == (cp.RACE_CONTROL, False)
    for act in ("approve", "correct", "reject"):
        assert _cap(["drivers", "requests", act], "POST") == (cp.DIRECTOR, False), act
        assert _cap(["race-control", "drivers", "requests", act], "POST") == (cp.RACE_CONTROL, False), act
        assert _cap(["drivers", "requests", act]) is None, "GET never decides"
    for act in ("reject-pending", "approve-pending"):
        for segs, cap in ((["drivers", "requests", act], cp.DIRECTOR),
                          (["race-control", "drivers", "requests", act], cp.RACE_CONTROL)):
            assert _cap(segs, "POST") == (cap, False), f"who may reject all may approve all: {segs}"
    assert _cap(["drivers", "requests", "delete"], "POST") is None


def t_any_authenticated_reads():
    for segs in ([], ["status"], ["console"], ["data"], ["program"],
                 ["hud"], ["hud", "data"], ["hud", "override.css"],
                 ["hud", "preview"], ["hud", "assets", "flags", "de.png"],
                 ["preview", "program"], ["preview", "feed", "A"],
                 ["timer", "data"], ["setup", "data"],
                 ["chat", "data"], ["chat", "reload"],
                 ["cockpit"], ["cockpit", "data"], ["cockpit", "program"],
                 ["cockpit", "timer"], ["cockpit", "chat", "data"],
                 ["cockpit", "graphics"], ["cockpit", "graphics", "Standings.png"]):
        assert _cap(segs) == ("any", False), segs


def t_chat_send_is_any_authenticated():
    assert _cap(["chat", "send"], "POST") == ("any", False)


def t_submit_is_commentator():
    assert _cap(["submit"], "POST") == ("commentator", False)
    assert _cap(["cockpit", "submit"], "POST") == ("commentator", False)


def t_director_feed_and_schedule_control():
    for segs in (["next"], ["prev", "A"], ["reload"], ["reload", "A"],
                 ["set", "A", "3"], ["set", "B", "12"]):
        assert _cap(segs) == ("director", False), segs


def t_director_panel_setup_timer_pov_submissions():
    for segs in (["panel"], ["pov", "reload"], ["pov", "set"],
                 ["setup", "set", "stint", "Alice"],
                 ["timer", "start"], ["timer", "stop"], ["timer", "set", "1:00:00"],
                 ["schedule", "set"], ["qualifying", "set"], ["event", "title"],
                 ["submissions"], ["submissions", "approve"], ["submissions", "reject"],
                 ["telemetry", "show"], ["telemetry", "hide"], ["telemetry", "toggle"],
                 ["telemetry", "record", "start"], ["telemetry", "record", "stop"],
                 ["telemetry", "record", "toggle"]):
        assert _cap(segs) == ("director", False), segs


def t_sync_now_routes_are_director_only():
    # SYNC NOW re-pushes a panel save that is held in the relay (spec 2026-10-06).
    for segs in (["schedule", "sync"], ["qualifying", "sync"], ["pov", "sync"]):
        assert _cap(segs) == ("director", False), segs


def t_setup_data_and_timer_data_are_reads_not_director():
    # The read endpoints under setup/timer must stay "any", not escalate to director.
    assert _cap(["setup", "data"]) == ("any", False)
    assert _cap(["timer", "data"]) == ("any", False)


def t_schedule_and_qualifying_data_are_director_reads():
    # These return per-stint stream URLs, so over the Funnel they must not be
    # any-auth, or a commentator could read every feed's stream URL. Director-only,
    # matching their sole consumer, the director panel.
    assert _cap(["schedule", "data"]) == ("director", False)
    assert _cap(["qualifying", "data"]) == ("director", False)


def t_producer_stepup_irreversible_ops():
    for segs in (["set", "stint", "4"],
                 ["takeover", "status"], ["takeover", "chat"], ["takeover", "versions"],
                 ["cockpit", "versions"]):
        assert _cap(segs) == ("producer", True), segs


def t_mode_switch_is_director_no_stepup():
    # Switching race and qualifying is a Director-Panel control that runs auth-free on
    # the tailnet, so over the Funnel it is director tier, not producer plus step-up:
    # the panel's plain relayCall carries no X-Console-Secret and would get a 403.
    assert _cap(["mode", "race"]) == ("director", False)
    assert _cap(["mode", "qualifying"]) == ("director", False)
    assert cp.decide({"director"}, ["mode", "qualifying"]) == cp.ALLOW
    assert cp.decide({"director"}, ["mode", "race"], has_step_up=False) == cp.ALLOW
    assert cp.decide({"commentator"}, ["mode", "race"]) == cp.FORBIDDEN


def t_prod_page_is_producer_view_no_stepup():
    assert _cap(["prod"]) == ("producer", False)


def t_set_stint_not_confused_with_set_feed():
    # set/stint/<n> is producer+stepup; set/<feed>/<n> is director. Ordering matters.
    assert _cap(["set", "stint", "4"]) == ("producer", True)
    assert _cap(["set", "A", "4"]) == ("director", False)


def t_unknown_route_is_none():
    for segs in (["bogus"], ["timer"], ["set"], ["set", "A"],
                 ["cockpit", "nope"], ["mode"]):
        assert cp.min_capability(segs) is None, segs


def t_next_with_feed_is_director():
    assert _cap(["next", "A"]) == ("director", False)


def t_decide_any_allows_even_empty_roles():
    # A valid identity with no roles can still reach read-only monitors.
    assert cp.decide(set(), ["status"]) == cp.ALLOW
    assert cp.decide(set(), ["cockpit", "data"]) == cp.ALLOW


def t_decide_unknown_route_is_not_found():
    assert cp.decide({"director"}, ["bogus"]) == cp.NOT_FOUND


def t_decide_commentator_blocked_from_director_op():
    assert cp.decide({"commentator"}, ["next"]) == cp.FORBIDDEN


def t_decide_director_allowed_director_op():
    assert cp.decide({"director"}, ["next"]) == cp.ALLOW
    assert cp.decide({"commentator", "director"}, ["set", "A", "3"]) == cp.ALLOW


def t_decide_commentator_allowed_submit():
    assert cp.decide({"commentator"}, ["cockpit", "submit"], "POST") == cp.ALLOW
    assert cp.decide({"director"}, ["cockpit", "submit"], "POST") == cp.FORBIDDEN


def t_decide_producer_stepup_enforced():
    # Producer without the second factor is told to step up, not allowed.
    assert cp.decide({"producer"}, ["set", "stint", "4"]) == cp.STEP_UP_REQUIRED
    assert cp.decide({"producer"}, ["set", "stint", "4"], has_step_up=True) == cp.ALLOW


def t_decide_stepup_route_still_requires_the_role_first():
    # A director who is not a producer hitting a producer op is forbidden, step-up or not.
    assert cp.decide({"director"}, ["set", "stint", "4"]) == cp.FORBIDDEN
    assert cp.decide({"director"}, ["set", "stint", "4"], has_step_up=True) == cp.FORBIDDEN


def t_decide_prod_page_needs_producer_no_stepup():
    assert cp.decide({"producer"}, ["prod"]) == cp.ALLOW
    assert cp.decide({"director"}, ["prod"]) == cp.FORBIDDEN


def t_splitscreen_and_overlay_fonts_are_any_reads():
    for segs in (["splitscreen"], ["splitscreen", "data"],
                 ["splitscreen", "override.css"],
                 ["overlay", "fonts", "Inter.woff2"]):
        assert _cap(segs) == ("any", False), segs


def t_cockpit_chat_send_is_any_read():
    # cockpit.html POSTs /cockpit/chat/send; under /console any authenticated subject
    # may reach it, because the cockpit handler forces the identity server-side.
    assert _cap(["cockpit", "chat", "send"], "POST") == ("any", False)


def t_program_audio_endpoints_are_any():
    # Cockpit and Race Control desk stream, funnelled under /console/cockpit/...
    assert cp.min_capability(["cockpit", "program-audio"]) == cp.Requirement(cp.ANY, False)
    # Director Panel stream: tailnet /preview/... and /console/preview/... via the gate
    assert cp.min_capability(["preview", "program-audio"]) == cp.Requirement(cp.ANY, False)


def t_solo_input_previews_are_director_only():
    # A solo webcam or capture can be off program, so only the panel may see it (#730).
    for key in ("capture", "webcam", "tyres"):
        assert cp.min_capability(["preview", "source", key]) == cp.Requirement(cp.DIRECTOR, False), key
    assert cp.min_capability(["preview", "feed", "A"]) == cp.Requirement(cp.ANY, False)


def t_root_graphics_browser_is_any_authenticated():
    # The tailnet-open /graphics list and file endpoints are also reachable via
    # /console/graphics for any authenticated subject, so the console pages' graphics
    # widget works on the tailnet /panel and under the /console mount alike.
    assert _cap(["graphics"]) == ("any", False)
    assert _cap(["graphics", "Standings.png"]) == ("any", False)
    assert cp.decide(set(), ["graphics"]) == cp.ALLOW           # even with no roles
    assert cp.decide(set(), ["graphics", "Standings.png"]) == cp.ALLOW


def t_obs_routes_require_director():
    for seg in (["obs", "scene"], ["obs", "source"], ["obs", "audio"],
                ["obs", "state"], ["obs", "stream"], ["obs", "rebuild-rearm"]):
        assert cp.min_capability(seg) == cp.Requirement(cp.DIRECTOR, False), seg


def t_live_timing_on_air_is_director_only():
    for segs, method in ((["obs", "live-timing"], "POST"), (["obs", "live-timing", "toggle"], "GET")):
        assert cp.min_capability(segs, method) == cp.Requirement(cp.DIRECTOR, False), segs
        for roles in ({cp.RACE_CONTROL}, {cp.COMMENTATOR}):
            assert cp.decide(roles, segs, method) == cp.FORBIDDEN, (roles, segs)
        assert cp.decide({cp.DIRECTOR}, segs, method) == cp.ALLOW, segs
    for segs in (["live-timing"], ["live-timing", "data"]):
        assert cp.min_capability(segs) is None, f"/console{'/'.join([''] + segs)} is not funnelled"


def t_buttons_requires_director_no_stepup():
    assert cp.min_capability(["buttons"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["buttons", "tablet"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["buttons", "trpc"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["buttons", "health"]) == cp.Requirement(cp.DIRECTOR, False)


def t_buttons_commentator_forbidden_director_allowed():
    assert cp.decide({cp.COMMENTATOR}, ["buttons", "tablet"]) == cp.FORBIDDEN
    assert cp.decide({cp.DIRECTOR}, ["buttons", "tablet"]) == cp.ALLOW


def t_logo_is_any_authenticated():
    assert cp.min_capability(["logo"]) == cp.Requirement(cp.ANY, False)


def t_race_control_page_and_data_require_race_control():
    # The monitoring desk page and its one data endpoint are gated on the race_control
    # capability with no step-up, like the cockpit and panel pages. (#244)
    assert cp.min_capability(["race-control"]) == cp.Requirement(cp.RACE_CONTROL, False)
    assert cp.min_capability(["race-control", "data"]) == cp.Requirement(cp.RACE_CONTROL, False)


def t_decide_race_control_allowed_commentator_forbidden():
    assert cp.decide({cp.RACE_CONTROL}, ["race-control"]) == cp.ALLOW
    assert cp.decide({cp.RACE_CONTROL}, ["race-control", "data"]) == cp.ALLOW
    # A plain commentator, or any other role, may not reach the desk.
    assert cp.decide({cp.COMMENTATOR}, ["race-control"]) == cp.FORBIDDEN
    assert cp.decide({cp.DIRECTOR}, ["race-control", "data"]) == cp.FORBIDDEN
    # Additive roles: holding race_control alongside another role still allows it.
    assert cp.decide({cp.DIRECTOR, cp.RACE_CONTROL}, ["race-control"]) == cp.ALLOW


def t_race_control_cues_and_presets_require_race_control():
    # RC to commentator notes: the send and preset endpoints sit under the race-control
    # desk, gated on the race_control capability with no step-up. (#376)
    for seg in (["race-control", "cues"], ["race-control", "presets"]):
        assert cp.min_capability(seg) == cp.Requirement(cp.RACE_CONTROL, False), seg
        assert cp.decide({cp.RACE_CONTROL}, seg, "POST", False) == cp.ALLOW, seg
        assert cp.decide({cp.COMMENTATOR}, seg, "POST", False) == cp.FORBIDDEN, seg
        assert cp.decide({cp.DIRECTOR}, seg, "GET", False) == cp.FORBIDDEN, seg


def t_cue_back_send_any_auth_read_director():
    # Commentator to director cue-back: the commentator send is any-auth and
    # identity-scoped, and the director read sits under /cues, so it stays
    # director-gated. (#377)
    assert cp.min_capability(["cockpit", "cue-back"]) == cp.Requirement(cp.ANY, False)
    assert cp.decide({cp.COMMENTATOR}, ["cockpit", "cue-back"], "POST", False) == cp.ALLOW
    assert cp.decide(set(), ["cockpit", "cue-back"], "POST", False) == cp.ALLOW
    assert cp.min_capability(["cues", "back"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.decide({cp.DIRECTOR}, ["cues", "back"], "GET", False) == cp.ALLOW
    assert cp.decide({cp.COMMENTATOR}, ["cues", "back"], "GET", False) == cp.FORBIDDEN


def t_policy_cockpit_rc_notes_any_auth():
    # A commentator reads their RC notes via the identity-scoped cockpit endpoint, and
    # any authenticated subject may reach it because the read is target-scoped.
    seg = ["cockpit", "rc-notes"]
    assert cp.min_capability(seg) == cp.Requirement(cp.ANY, False)
    assert cp.decide({cp.COMMENTATOR}, seg, "GET", False) == cp.ALLOW
    assert cp.decide(set(), seg, "GET", False) == cp.ALLOW


def t_policy_cues_director_only():
    # A director may send and read cues; a bare commentator may not.
    for seg in (["cues", "send"], ["cues", "data"], ["cues", "presets"], ["cues", "reload"]):
        assert cp.decide({"director"}, seg, "POST", False) == cp.ALLOW, seg
        assert cp.decide({"commentator"}, seg, "POST", False) == cp.FORBIDDEN, seg


def t_policy_cockpit_cues_any_auth():
    # Any authenticated subject may read their cues and ack one.
    for seg in (["cockpit", "cues"], ["cockpit", "cues", "ack"]):
        assert cp.decide({"commentator"}, seg, "POST", False) == cp.ALLOW, seg
        assert cp.decide(set(), seg, "GET", False) == cp.ALLOW, seg


def t_policy_takeover_cues_producer_stepup():
    seg = ["takeover", "cues"]
    assert cp.decide({"producer"}, seg, "GET", True) == cp.ALLOW
    assert cp.decide({"producer"}, seg, "GET", False) == cp.STEP_UP_REQUIRED
    assert cp.decide({"director"}, seg, "GET", True) == cp.FORBIDDEN


def t_health_monitor_page_and_data_are_any_authenticated():
    assert cp.min_capability(["health-monitor"]) == cp.Requirement(cp.ANY, False)
    assert cp.min_capability(["health-monitor", "data"]) == cp.Requirement(cp.ANY, False)
    assert cp.min_capability(["health-monitor", "assets", "uPlot.min.css"]) == cp.Requirement(cp.ANY, False)


def t_decide_health_monitor_allows_any_role():
    for role in (cp.COMMENTATOR, cp.DIRECTOR, cp.PRODUCER, cp.RACE_CONTROL):
        assert cp.decide({role}, ["health-monitor"]) == cp.ALLOW
        assert cp.decide({role}, ["health-monitor", "data"]) == cp.ALLOW
    assert cp.decide(set(), ["health-monitor"]) == cp.ALLOW, \
        "an authenticated subject with no resolved role still reaches an any-auth route"


def t_takeover_health_is_producer_step_up():
    assert cp.min_capability(["takeover", "health"]) == cp.Requirement(cp.PRODUCER, True)
    assert cp.decide({cp.PRODUCER}, ["takeover", "health"], has_step_up=False) == cp.STEP_UP_REQUIRED
    assert cp.decide({cp.PRODUCER}, ["takeover", "health"], has_step_up=True) == cp.ALLOW


def t_substitution_is_director_gated():
    assert cp.min_capability(["substitution", "latest"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["substitution", "note"], "POST") == cp.Requirement(cp.DIRECTOR, False)


def t_event_notes_any_authenticated():
    # Any authenticated subject, even a role-less one, may read the notes
    assert cp.decide(set(), ["event-notes", "data"], "GET") == cp.ALLOW
    assert cp.decide({"commentator"}, ["event-notes", "data"], "GET") == cp.ALLOW
    # And it is not a recognized POST or write route.
    assert cp.decide({"director"}, ["event-notes", "send"], "GET") == cp.NOT_FOUND


def t_parts_requires_director():
    assert cp.min_capability(["parts", "data"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["parts", "start"]) == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["parts", "end"]) == cp.Requirement(cp.DIRECTOR, False)


def t_resync_stint_is_director_no_stepup():
    req = cp.min_capability(["resync", "stint", "4"], "GET")
    assert req == cp.Requirement(cp.DIRECTOR, False)


def t_feed_arm_is_director_no_stepup():
    for act in ("activate", "deactivate"):
        assert cp.min_capability(["feed", "A", act]) == cp.Requirement(cp.DIRECTOR, False), act
        assert cp.min_capability(["feed", "B", act]) == cp.Requirement(cp.DIRECTOR, False), act


def t_feed_quality_is_director_no_stepup():
    # Manual quality-profile control mirrors feed arm and disarm: director tier, no
    # step-up, so a plain director token can pin a feed's quality. (#493)
    assert cp.min_capability(["feed", "A", "quality"], "POST") == cp.Requirement(cp.DIRECTOR, False)
    assert cp.min_capability(["feed", "B", "quality"], "POST") == cp.Requirement(cp.DIRECTOR, False)



def t_feed_quality_get_form_not_funnelled():
    # The GET path form /feed/<A|B>/quality/<tier> is a Companion loopback route and
    # deliberately not a /console route, so min_capability returns None and it is not
    # reachable over the Funnel; there feed control stays the director-gated POST. (#493)
    assert cp.min_capability(["feed", "A", "quality", "robust"], "GET") is None
    assert cp.min_capability(["feed", "B", "quality", "auto"], "GET") is None

def t_driver_telemetry_controls_for_directors_and_race_control():
    for path, method in ((["drivers", "race"], "GET"), (["drivers", "race", "red-flag"], "POST"),
                         (["drivers", "readiness"], "GET"), (["drivers", "reassign"], "POST")):
        assert cp.decide({"director"}, path, method) == cp.ALLOW, path
        assert cp.decide({"race_control"}, path, method) == cp.FORBIDDEN, path
        assert cp.decide({"race_control"}, ["race-control"] + path, method) == cp.ALLOW, path
        assert cp.decide({"commentator"}, ["race-control"] + path, method) == cp.FORBIDDEN, path
    for tailnet_only, method in ((["drivers", "data"], "GET"), (["drivers", "race", "reset"], "POST"),
                                 (["drivers", "race"], "POST"), (["drivers", "readiness"], "POST")):
        assert cp.decide({"producer", "director"}, tailnet_only, method) == cp.NOT_FOUND, tailnet_only
        assert cp.decide({"producer", "race_control"}, ["race-control"] + tailnet_only, method) \
            == cp.NOT_FOUND, tailnet_only
    assert cp.decide({"race_control"}, ["race-control", "red-flag"], "POST") == cp.ALLOW
    assert cp.decide({"director"}, ["race-control", "red-flag"], "POST") == cp.FORBIDDEN


def t_race_control_reaches_the_restart_routes_and_nothing_else_new():
    for x in ("red-flag-answer", "restart-point", "restart-order", "restart-stint", "red-flag-end",
              "go-time", "go-start", "go-given", "go-manual", "dc", "early-exit-dismiss", "session-doubt", "restart-tyres",
              "tyre-set", "quali-advance", "tower-sync", "safety-car"):
        path = ["drivers", "race", x]
        assert cp.decide({"race_control"}, ["race-control"] + path, "POST") == cp.ALLOW, x
        assert cp.decide({"director"}, path, "POST") == cp.ALLOW, x
        assert cp.decide({"race_control"}, path, "POST") == cp.FORBIDDEN, x
        assert cp.decide({"commentator"}, ["race-control"] + path, "POST") == cp.FORBIDDEN, x
        assert cp.decide({"race_control"}, ["race-control"] + path, "GET") == cp.NOT_FOUND, x
    assert cp._DRIVER_DESK_POST == _DESK_POST_BEFORE | {
        ("race", x) for x in ("red-flag-answer", "restart-point", "restart-order", "restart-stint",
                              "red-flag-end", "go-time", "go-start", "go-given", "go-manual", "dc",
                              "early-exit-dismiss", "session-doubt", "restart-tyres", "tyre-set", "quali-advance",
                              "tower-sync", "safety-car")}, \
        "no other new desk route"
    for path in (["drivers", "race", "reset"], ["drivers", "race", "new-event"], ["drivers", "data"]):
        assert cp.decide({"producer", "race_control"}, ["race-control"] + path, "POST") == cp.NOT_FOUND, path


_DESK_POST_BEFORE = {("reassign",), ("disconnect",), ("race", "recording"), ("requests", "approve"),
                     ("requests", "correct"), ("requests", "reject"), ("requests", "reject-pending"),
                     ("requests", "approve-pending"), ("race", "recording", "event")} | {
    ("race", a) for a in ("settings", "start", "unlock-start", "final-lap", "finish", "red-flag", "restart-mode",
                          "release", "rejoin", "correct", "change", "fastest", "quali", "quali-lap", "compound",
                          "estimate", "retire", "driver-name", "stint-laps", "formation-lap", "hud-message")}


def t_class_lap_counts_go_through_the_stint_laps_route():
    assert cp.decide({"director"}, ["drivers", "race", "class-laps"], "POST") != cp.ALLOW, "the old route is gone"
    path = ["drivers", "race", "stint-laps"]
    assert cp.decide({"director"}, path, "POST") == cp.ALLOW
    assert cp.decide({"race_control"}, ["race-control"] + path, "POST") == cp.ALLOW
    assert cp.decide({"commentator"}, path, "POST") == cp.FORBIDDEN
    assert cp.decide({"commentator"}, ["race-control"] + path, "POST") == cp.FORBIDDEN


def t_an_added_qualifying_lap_is_a_desk_route():
    path = ["drivers", "race", "quali-lap"]
    assert cp.decide({"director"}, path, "POST") == cp.ALLOW
    assert cp.decide({"race_control"}, ["race-control"] + path, "POST") == cp.ALLOW
    assert cp.decide({"commentator"}, ["race-control"] + path, "POST") == cp.FORBIDDEN


def t_recording_routes_are_desk_routes():
    for path, method in ((["drivers", "race", "recording"], "GET"),
                         (["drivers", "race", "recording", "at"], "GET"),
                         (["drivers", "race", "recording", "csv"], "GET"),
                         (["drivers", "race", "recording"], "POST"),
                         (["drivers", "race", "recording", "event"], "POST"),
                         (["drivers", "snapshot"], "GET")):
        assert cp.decide({"director"}, path, method) == cp.ALLOW, path
        assert cp.decide({"race_control"}, ["race-control"] + path, method) == cp.ALLOW, path
        assert cp.decide({"commentator"}, path, method) == cp.FORBIDDEN, path
        assert cp.decide({"commentator"}, ["race-control"] + path, method) == cp.FORBIDDEN, path
    assert cp.decide({"director"}, ["drivers", "race", "recording", "event"], "GET") == cp.NOT_FOUND
    assert cp.decide({"director"}, ["drivers", "race", "recording", "at"], "POST") == cp.NOT_FOUND
    assert cp.decide({"director"}, ["drivers", "snapshot"], "POST") == cp.NOT_FOUND


def _js_fn(path, name, call, prelude=""):
    """Runs top-level functions of a page or script under node; None without node."""
    src = "\n".join(tower._function(path, n) for n in name.split(","))
    return tower._run(prelude + src + "\n;console.log(JSON.stringify(" + call + "));")


def _desk_fn(name, call):
    """Runs one top-level function of driver-desk.js under node; None without node."""
    return _js_fn(os.path.join(ROOT, "src", "console", "driver-desk.js"), name, call)


def t_the_desk_warns_that_the_qualifying_result_waits_for_a_layout():
    got = _desk_fn("qualiRaceNote", "[qualiRaceNote({quali_result_unsaved: 'no_layout'}), qualiRaceNote({})]")
    if got is None:
        return
    assert "not saved" in got[0] and "layout" in got[0], got[0]
    assert "not saved" not in got[1] and "Qualifying" in got[1], got[1]



def t_the_desk_says_which_delay_the_tower_serves():
    got = _desk_fn("towerDelayText", """[
      towerDelayText({served_s: 6.2, target_s: 6.2, feed: "A"}),
      towerDelayText({served_s: 5, target_s: 2, feed: "B"}),
      towerDelayText({served_s: 3, target_s: 3, feed: null}),
      towerDelayText({served_s: 7.5, target_s: 7.5, feed: "A", correction_s: 2.5}),
      towerDelayText({served_s: 3, target_s: 3, feed: "A", correction_s: -1}),
      towerDelayText({served_s: null, target_s: null, feed: null}),
      towerDelayText(undefined)]""")
    if got is None:
        return
    assert got[0] == "Tower follows Feed A: 6.2 s", got[0]
    assert got[1] == "Tower follows Feed B: 5.0 s, gliding to 2.0 s", got[1]
    assert got[2] == "Tower uses the set delay: 3.0 s", got[2]
    assert got[3] == "Tower follows Feed A: 7.5 s (synced +2.5 s)", got[3]
    assert got[4] == "Tower follows Feed A: 3.0 s (synced -1.0 s)", got[4]
    assert got[5] == "" and got[6] == "", f"nothing before the first tick: {got[5:]}"


def t_the_desk_names_the_broadcast_floor_beside_the_public_delay():
    got = _desk_fn("publicFloorText", """[
      publicFloorText({floor_s: 3.5, min_s: 14.5, buffer_s: 5, warn: true}),
      publicFloorText({floor_s: 3.5, min_s: 14.5, buffer_s: 5, warn: false}),
      publicFloorText(null)]""")
    if got is None:
        return
    assert got[0] == ("The public timing can run ahead of the broadcast: set the public delay to at least "
                      "14.5 s (tower 6.0 + broadcast 3.5 + buffer 5.0 s)."), got[0]
    assert got[1] == ("League broadcast latency 3.5 s; the public delay needs at least 14.5 s "
                      "(tower 6.0 + broadcast 3.5 + buffer 5.0 s)."), got[1]
    assert got[2] == "", "nothing without a live broadcast"


def t_the_desk_hides_the_tower_sync_row_where_the_relay_has_none():
    src = _src("console", "driver-desk.js")
    assert "syncRow.hidden = !dashboardToggle || r.tower_sync === false;" in src, \
        "the row goes only on the relay's explicit no, so an older relay keeps it"


def t_the_tower_sync_is_a_desk_route_the_relay_keeps_for_the_director():
    path = ["drivers", "race", "tower-sync"]
    assert cp.decide({"director"}, path, "POST") == cp.ALLOW
    assert cp.decide({"race_control"}, ["race-control"] + path, "POST") == cp.ALLOW, \
        "the desk route reaches the relay, which refuses Race Control itself"
    assert cp.decide({"commentator"}, path, "POST") == cp.FORBIDDEN


ADVANCE = {"segment": "SP", "top": 3, "of": ["Q1"], "class": "", "proposal": ["A", "B", "C"],
           "confirmed": None, "differs": False, "by": None, "entries": ["A", "B", "C", "D", "E"]}


def t_the_advance_box_drafts_the_proposal_and_flags_an_override():
    got = _desk_fn("advanceDiffers,advanceDraft,advanceView", """(() => {
      const item = @I, d = advanceDraft(item, null), fresh = advanceView(item, d);
      d.off.push("B"); d.list.push("D"); d.dirty = true;
      const edited = advanceView(item, d);
      const moved = advanceDraft(Object.assign({}, item, {proposal: ["A", "C", "B"]}), d);
      const untouched = advanceDraft(Object.assign({}, item, {proposal: ["A", "C", "B"]}), advanceDraft(item, null));
      const done = Object.assign({}, item, {confirmed: ["A", "D", "C"], differs: true, by: "race_control:dave"});
      const after = advanceView(done, advanceDraft(done, d.dirty ? null : d));
      return [fresh, edited, moved === d, untouched.list, after, advanceDiffers(["A", "C", "B"], item.proposal)];
    })()""".replace("@I", json.dumps(ADVANCE)))
    if got is None:
        return
    fresh, edited, kept, untouched, after, order = got
    assert fresh == {"rows": [{"entry": e, "on": True} for e in "ABC"], "add": ["D", "E"],
                     "picked": ["A", "B", "C"], "differs": False, "editing": True}, \
        f"the proposal comes pre-checked and the rest of the class can be added: {fresh}"
    assert edited["picked"] == ["A", "C", "D"] and edited["differs"] is True and edited["add"] == ["E"], \
        f"a team unchecked and one added differ from the proposal: {edited}"
    assert kept is True and untouched == ["A", "C", "B"], "an edited draft stays, an untouched one follows the proposal"
    assert after["editing"] is False and after["picked"] == ["A", "D", "C"] and after["differs"] is True, after
    assert order is True, "the same teams in another order differ too"
    src = _src("console", "driver-desk.js")
    box = src.split("function advanceBox(item) {", 1)[1].split("\n    function renderAdvance", 1)[0]
    assert '"/drivers/race/quali-advance", {segment: seg, entries: v.picked}' in box, "CONFIRM posts the checked list"
    assert '{segment: seg, clear: true}' in box and '"adv-undo-" + seg' in box, "Undo withdraws it, armed"
    assert "innerHTML" not in box and '"Confirmed by " + item.by' in box, "names go in as text, with who confirmed"
    render = src.split("function renderAdvance(r) {", 1)[1].split("\n    }\n", 1)[0]
    assert "advBox.hidden = !advLast.length;" in render, "the box shows only while the relay sends an advance segment"
    assert "qualifying: [advBox," in src, "the box heads the Qualifying area"


def t_a_changed_confirmation_keeps_its_draft_when_the_proposal_moves():
    got = _desk_fn("advanceDiffers,advanceDraft,advanceView", """(() => {
      const done = Object.assign({}, @I, {confirmed: ["A", "D", "C"], by: "race_control:dave"});
      const d = advanceDraft(done, null);
      d.editing = true;
      const moved = advanceDraft(Object.assign({}, done, {proposal: ["A", "C", "B"]}), d);
      return [moved === d, advanceView(done, moved).editing];
    })()""".replace("@I", json.dumps(ADVANCE)))
    if got is None:
        return
    assert got == [True, True], f"Change keeps the box editing while the proposal moves: {got}"


def t_the_go_window_counts_down_colours_the_last_seconds_and_flashes_go():
    rows = [{"state": "running", "left_s": 30.0, "seconds": 40.0}, {"state": "running", "left_s": 12.0, "seconds": 20.0},
            {"state": "running", "left_s": 1.0, "seconds": 20.0}, {"state": "pending", "left_s": None, "seconds": 8.0},
            {"state": "out", "early": True}, {"state": "out", "early": False}, {"state": "given"},
            {"state": "running", "left_s": None, "seconds": None},
            {"state": "pending", "left_s": None, "seconds": None, "noref": True}]
    got = _js_fn(os.path.join(ROOT, "src", "console", "driver-desk.js"), "secs,goLeft,goShow",
                 json.dumps(rows) + ".map(function (r) { var s = goShow(r, goLeft(r, 3)); return [s.text, s.phase]; })",
                 prelude="var GO_LAST_S = 10;\n")
    if got is None:
        return
    assert got == [["27.0", "run"], ["9.0", "last"], ["GO", "go"], ["8.0", "wait"], ["Out early", "early"],
                   ["Out", "done"], ["GO given", "done"], ["--", "wait"], ["Manual GO", "wait"]], got


def t_the_go_window_opens_again_only_for_a_countdown_it_has_not_shown():
    got = _desk_fn("goKey,goActive,goFresh",
                   "(function () { var a = goActive([{kind: 'restart', entry: 'A', state: 'pending'},"
                   " {kind: 'rejoin', entry: 'B', state: 'out'}]);"
                   " var b = goActive([{kind: 'restart', entry: 'A', state: 'running'}]);"
                   " var c = goActive([{kind: 'rejoin', entry: 'A', state: 'pending'}]);"
                   " return [Object.keys(a).length, goFresh(a, {}), goFresh(b, a), goFresh(c, b)]; })()")
    if got is None:
        return
    assert got == [1, True, False, True], got


def t_the_rejoin_form_shows_the_cars_last_gap_as_help():
    got = _desk_fn("secs,goGapHelp", "[goGapHelp({gap_time_s: 61.5, class_gap_time_s: null}),"
                   " goGapHelp({gap_time_s: 70, class_gap_time_s: 12.25, 'class': 'GT4'}), goGapHelp({}), goGapHelp(null)]")
    if got is None:
        return
    assert got[0].startswith("Last gap 1:01.5 s;") and "to the GT4 leader" in got[1] and "12.3" in got[1], got
    assert got[2] == "Show standings in Events gives its gap at the DC." and got[3] == "", got

def t_the_desk_lists_waiting_requests_first_and_hides_rejected_ones():
    reqs = [{"conn": "a", "status": "approved", "ts": 1}, {"conn": "b", "status": "rejected", "ts": 2},
            {"conn": "c", "status": "pending", "ts": 4}, {"conn": "d", "status": "pending", "ts": 3}]
    got = _desk_fn("requestRows", "requestRows(" + json.dumps(reqs) + ").map(function (r) { return r.conn; })")
    if got is None:
        return
    assert got == ["d", "c", "a"], got


def t_the_desk_marks_requests_with_the_same_name_entry_and_stint():
    reqs = [{"conn": "a", "name": "Max", "entry": "A", "segment": "S1", "status": "pending"},
            {"conn": "b", "name": "Max", "entry": "A", "segment": "S1", "status": "pending"},
            {"conn": "c", "name": "Max", "entry": "A", "segment": "S2", "status": "approved"},
            {"conn": "d", "name": "Ann", "entry": "A", "segment": "S2", "status": "pending"},
            {"conn": "e", "name": "Ann", "entry": "A", "segment": "S2", "status": "rejected"},
            {"conn": "f", "name": "Max", "entry": "A", "segment": "S2", "status": "approved", "disconnected": True}]
    got = _desk_fn("duplicates", "Object.keys(duplicates(" + json.dumps(reqs) + ")).sort()")
    if got is None:
        return
    assert got == ["a", "b"], got


def t_the_desk_marks_pending_and_approved_senders_apart():
    senders = [{"name": "Max", "live": True, "connected": True, "approval": "approved"},
               {"name": "Ann", "live": False, "connected": False, "approval": "pending"}]
    got = _desk_fn("fitName,readyPills", "[readyPills(" + json.dumps(senders) + "), readyPills(" +
                   json.dumps(senders[1:]) + "), readyPills([{name: 'Lea', live: false, connected: false, "
                   "approval: 'approved'}]), readyPills([{name: 'Ole', live: false, connected: true, "
                   "approval: 'approved'}]), readyPills([]), readyPills([{name: 'Eve', live: false, "
                   "connected: false, approval: 'disconnected'}])]")
    if got is None:
        return
    assert got == [[["Max", "ok"], ["Ann: pending", "amb"]], [["Ann: pending", "amb"]],
                   [["approved, no data", "amb"]], [["quiet", "amb"]], [["no sender", "bad"]],
                   [["disconnected", "bad"]]], got
    got = _desk_fn("senderState", "[" + ",".join("senderState(" + json.dumps(x) + ")" for x in (
        {"live": True, "connected": True, "approval": "approved"},
        {"live": False, "connected": True, "approval": "approved"},
        {"live": False, "connected": False, "approval": "pending"},
        {"live": False, "connected": False, "approval": "approved"},
        {"live": False, "connected": False, "approval": "disconnected"})) + "]")
    assert got == [["live", "ok"], ["quiet", "bad"], ["pending", "amb"], ["approved, no data", "amb"],
                   ["disconnected", "bad"]], got


def t_the_desk_marks_a_disconnected_request():
    got = _desk_fn("requestState", "[" + ",".join("requestState(" + json.dumps(x) + ")" for x in (
        {"status": "pending"}, {"status": "approved"}, {"status": "approved", "disconnected": True})) + "]")
    if got is None:
        return
    assert got == [["waiting", "amb"], ["approved", "ok"], ["disconnected", "bad"]], got


def t_the_desk_sends_the_corrected_request():
    rec = {"conn": "c1", "entry": "Team A #1", "segment": "Stint 1", "name": "Max"}
    got = _desk_fn("requestBody", "[requestBody(" + json.dumps(rec) + ", {name: 'Max P', entry: 'Team B #2'}, true),"
                   " requestBody(" + json.dumps(rec) + ", null, false)]")
    if got is None:
        return
    assert got == [{"conn": "c1", "entry": "Team B #2", "segment": "Stint 1", "name": "Max P"},
                   {"conn": "c1", "entry": "Team A #1", "name": "Max"}], got
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    for route in ('"/drivers/requests/approve"', '"/drivers/requests/correct"', '"/drivers/requests/reject"',
                  '"/drivers/requests/reject-pending"',
                  '"/drivers/requests"'):
        assert route in desk, route
    for call in ('decide(pend ? "/drivers/requests/approve"', 'decide("/drivers/requests/reject"',
                 'decide("/drivers/requests/reject-pending"'):
        assert call in desk, f"a decision drops the focus so its row re-renders: {call}"
    assert "document.activeElement.blur()" in desk


def t_the_live_column_says_that_drivers_wait_and_opens_drivers():
    reqs = [{"conn": "c1", "status": "approved"}, {"conn": "c2", "status": "pending"},
            {"conn": "c3", "status": "rejected"}, {"conn": "c4", "status": "pending"}]
    got = _desk_fn("waitingTitle", "[waitingTitle(%s), waitingTitle(%s), waitingTitle([]), waitingTitle(null)]"
                   % (json.dumps(reqs), json.dumps(reqs[:2])))
    if got is not None:
        assert got == ["2 drivers wait for approval", "1 driver waits for approval", "", ""], \
            f"only waiting requests count, no line without one: {got}"
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    live = desk[desk.index("var waitBox"):desk.index("function renderRequests(")]
    assert 'button("Open Drivers"' in live and "Approve" not in live, \
        "the Live notice opens Drivers and approves nobody: approval needs the comparison there"
    for page, call in (("src/racecontrol/race-control.html", "openDrivers: () => showArea('drivers')"),
                       ("src/director/director-panel.html", 'openDrivers: () => showDeskSub("drivers")')):
        with open(os.path.join(ROOT, *page.split("/")), encoding="utf-8") as fh:
            assert call in fh.read(), f"{page} opens its Drivers view from the Live notice"


def t_the_desk_says_what_approve_all_did_and_why_a_request_still_waits():
    one = {"conn": "c1", "name": "Ann"}
    got = _desk_fn("approveAllSummary", "[" + ",".join("approveAllSummary(" + json.dumps(d) + ")" for d in (
        {"approved": [one, one], "skipped": []}, {"approved": [one], "skipped": []},
        {"approved": [], "skipped": [{"name": "Lea", "reason": "pick an entry from the list"},
                                     {"name": "Zed", "reason": "pick a stint or segment from the list"}]})) + "]")
    if got is None:
        return
    waits = "No driver approved; 2 still waiting: Lea (pick an entry from the list), " \
        + "Zed (pick a stint or segment from the list)"
    assert got == ["2 drivers approved", "1 driver approved", waits], got
    reqs = [{"conn": "a", "status": "approved", "ts": 1, "entry": "T1", "segment": "S1", "name": "Old"},
            {"conn": "b", "status": "pending", "ts": 3, "entry": "T1", "segment": "S1", "name": "Ann"},
            {"conn": "c", "status": "pending", "ts": 2, "entry": "T2", "segment": "S2", "name": "Max"}]
    body = _desk_fn("requestRows,requestBody,approveAllBody",
                    "approveAllBody(" + json.dumps(reqs) + ", {b: {name: 'Ann K', entry: 'T2'}}, true)")
    assert body == {"requests": [{"conn": "c", "entry": "T2", "name": "Max", "segment": "S2"},
                                 {"conn": "b", "entry": "T2", "name": "Ann K", "segment": "S1"}]}, \
        f"the desk sends the waiting requests it shows, oldest first, with its edits: {body}"
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert 'button("Approve all waiting", "go", "app-all"' in desk, "approve all takes two clicks"
    assert 'decide("/drivers/requests/approve-pending"' in desk, "approve all drops the focus like every decision"
    bar = desk[desk.index("var reqBar"):desk.index("var okSummary")]
    assert "approveAll" in bar and "rejectAll" in bar, f"both bulk decisions sit in one bar: {bar}"


def t_the_desk_keeps_tyre_rows_in_place_so_a_focused_select_keeps_its_focus():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    fn = desk[desk.index("function renderTyres("):desk.index("function syncTyres(")]
    assert "replaceChildren" not in fn and "placeRows(tyreBody," in fn, \
        f"re-inserting every row blurs the focused compound select on each poll: {fn}"
    got = _desk_fn("placeRows", """(function () {
      var moves = 0;
      function tr(n) { return {n: n}; }
      var body = {children: [], insertBefore: function (node, ref) {
        var i = this.children.indexOf(node);
        if (i >= 0) { this.children.splice(i, 1); moves++; }
        var at = ref ? this.children.indexOf(ref) : -1;
        this.children.splice(at < 0 ? this.children.length : at, 0, node);
      }, removeChild: function (node) { this.children.splice(this.children.indexOf(node), 1); }};
      Object.defineProperty(body, "lastChild", {get: function () { return this.children[this.children.length - 1]; }});
      var a = tr("a"), b = tr("b"), c = tr("c");
      placeRows(body, [a, b, c]);
      moves = 0;
      placeRows(body, [a, b, c]);
      var same = moves;
      placeRows(body, [a, c]);
      var trimmed = body.children.map(function (x) { return x.n; });
      placeRows(body, [c, a, b]);
      var order = body.children.map(function (x) { return x.n; });
      moves = 0;
      placeRows(body, [a, b]);
      return [same, trimmed, order, moves, body.children.map(function (x) { return x.n; })];
    })()""")
    if got is None:
        return
    assert got[0] == 0, f"an unchanged table moves no row: {got}"
    assert got[1] == ["a", "c"] and got[2] == ["c", "a", "b"], f"rows follow the new order and extras go: {got}"
    assert got[3:] == [0, ["a", "b"]], f"a row whose neighbour goes keeps its node, so its focus stays: {got}"


def t_only_the_director_panel_mounts_the_unlock_and_the_desk_warns_a_counting_race():
    def read(*parts):
        with open(os.path.join(ROOT, "src", *parts), encoding="utf-8") as fh:
            return fh.read()
    rc, panel, desk = read("racecontrol", "race-control.html"), read("director", "director-panel.html"), \
        read("console", "driver-desk.js")
    rc_mount = rc[rc.index("DriverDesk.mount("):][:200]
    panel_mount = panel[panel.index("DriverDesk.mount("):][:200]
    assert "unlockStart" not in rc_mount and "unlockStart: true" in panel_mount, \
        "only the director's desk shows Unlock Race start"
    assert "unlockRow.hidden = !(unlockStart && lock)" in desk, "the unlock row shows only on a locked director desk"
    assert "r.timer_known === false" in desk and 'unlockTimer.value = "keep"' in desk, \
        "on an unread Sheet the unlock offers only keep"
    warn = desk[desk.index("var startCounting"):][:700]
    assert 'raceStart.classList.contains("armed")' in warn and "The race is counting" in warn \
        and "The race is finished" in warn, "the first Race start click warns a counting or finished race"


def t_both_desks_remind_to_press_finish_after_the_countdown():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    start = desk.index("live: [")
    live = desk[start:desk.index("race: [", start)]
    assert live.index("finish]") < live.index("finishDue") < live.index("classLapRow"), \
        "the reminder sits right under the Finish button, in the live part both desks mount"
    assert "finishDue.hidden = r.finish_due !== true;" in desk, "the relay's finish_due shows it"
    assert "Press Finish" in desk[desk.index("var finishDue"):][:300], "it names the button"


def t_the_desks_show_the_red_flag_event_and_hide_the_map():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert 'red_flag: ["Red flag", "bad"]' in desk and 'text: flag ? "RED FLAG" : ev.entry' in desk, \
        "the red flag is an event of its own"
    assert "r.confirm.hidden = r.dismiss.hidden = !undecided || flag;" in desk, "a red flag takes no decision"
    assert 'style.display = r.red_flag || r.driver_telemetry === false ? "none" : ""' in desk, \
        "the desk's map hides under the red flag and without driver telemetry"
    assert "if (undecided && !crashHeld(ev, race)) open++;" in desk, \
        "a suspicion of the crash counts as open only once no red flag is out"
    assert 'opt("keep", "Staggered restart"), opt("neutralise", "Restart together")' in desk


def t_the_nav_dot_counts_no_crash_suspicion_while_its_flag_is_out():
    rec = {"events": [{"id": 3, "kind": "red_flag", "state": "red_flag"},
                      {"id": 2, "state": "suspected", "red_flag_event": 3},
                      {"id": 1, "state": "suspected"}]}
    got = _desk_fn("requestRows,crashHeld,deskState", "[deskState({red_flag: {}}, " + json.dumps(rec) +
                   ", null, false).events, deskState({}, " + json.dumps(rec) + ", null, false).events]")
    if got is not None:
        assert got == [1, 2], f"a crash's suspicion counts once no red flag is out: {got}"
    with open(os.path.join(ROOT, "src", "obs", "drivers.html"), encoding="utf-8") as fh:
        assert "if (!d.red_flag) noteLaps(d.entries || []);" in fh.read(), \
            "no old lap time flashes as new after the red flag"
    with open(os.path.join(ROOT, "src", "console", "timing.html"), encoding="utf-8") as fh:
        assert "fl: d.red_flag && seen ? seen.fl :" in fh.read(), "the public feed calls no old fastest lap new"


def t_the_desk_arms_one_button_at_a_time():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert "state.armTimer" not in desk and "var armed = arming();" in desk, \
        "one shared timer lets a second armed button cancel the first one's reset"
    got = _desk_fn("arming", """(function () {
      var timers = [], fired = [];
      setTimeout = function (f) { timers.push(f); return timers.length; };
      clearTimeout = function (id) { if (id) timers[id - 1] = null; };
      function btn(label) {
        var b = {dataset: {label: label}, textContent: label, cls: {}, handlers: [],
                 classList: {add: function (c) { b.cls[c] = true; }, remove: function (c) { delete b.cls[c]; }},
                 addEventListener: function (t, f) { b.handlers.push(f); }};
        b.click = function () { b.handlers.forEach(function (f) { f(); }); };
        return b;
      }
      function look(b) { return [b.textContent, !!b.cls.armed]; }
      var armed = arming();
      var a = btn("Final lap"), b = btn("Finish"), r1 = btn("Reject"), r2 = btn("Reject");
      armed(a, "final", function () { fired.push("a"); });
      armed(b, "finish", function () { fired.push("b"); });
      armed(r1, "rej-c1", function () { fired.push("r1"); });
      armed(r2, "rej-c2", function () { fired.push("r2"); });
      a.click(); b.click();
      var afterB = [look(a), look(b)];
      a.click();
      var aOnce = fired.slice();
      b.click(); b.click();
      timers.forEach(function (f) { if (f) f(); });
      var timedOut = [look(a), look(b)];
      r1.click(); r2.click();
      var other = look(r2);
      var r2b = btn("Reject"), r3 = btn("Reject");
      armed(r2b, "rej-c2", function () { fired.push("r2b"); });
      armed(r3, "rej-c3", function () { fired.push("r3"); });
      var rebuilt = [look(r2b), look(r3)];
      var pending = timers.filter(Boolean).length;
      r2b.click();
      var r2c = btn("Reject");
      r2b.click();
      armed(r2c, "rej-c2", function () { fired.push("r2c"); });
      timers.forEach(function (f) { if (f) f(); });
      return {afterB: afterB, aOnce: aOnce, fired: fired, timedOut: timedOut, other: other,
              rebuilt: rebuilt, pending: pending, expired: [look(r2b), look(r2c)]};
    })()""")
    if got is None:
        return
    assert got["afterB"] == [["Final lap", False], ["Confirm Finish", True]], \
        f"arming a second button resets the first: {got}"
    assert got["aOnce"] == [], f"the reset button needs two clicks again: {got}"
    assert got["fired"][:1] == ["b"] and got["timedOut"] == [["Final lap", False], ["Finish", False]], \
        f"a confirmed button fires once, and a timer resets only its own button: {got}"
    assert got["other"] == ["Confirm Reject", True], f"another row's button never confirms the first: {got}"
    assert got["rebuilt"] == [["Confirm Reject", True], ["Reject", False]] and got["pending"] == 1, \
        f"a button rebuilt with the same key stays armed on the same timer, a new key does not: {got}"
    assert got["fired"] == ["b", "r2b"], f"the rebuilt button confirms with one more click: {got}"
    assert got["expired"] == [["Reject", False], ["Reject", False]], f"the timer disarms the rebuilt button: {got}"


def t_final_lap_takes_one_click_and_finish_keeps_its_confirm():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert 'button("Final lap", "warn", null, ' in desk, "Final lap only signals the last lap, one click sends it"
    assert 'button("Finish", "warn", "finish", ' in desk, "Finish still asks for the second click"


def t_the_desk_offers_a_lap_count_per_slower_class():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert '"/drivers/race/stint-laps", {row: row, class: cls, laps: ' in desk, \
        "each stint's class input posts its row and class to the stint laps route"
    assert '"/drivers/race/settings", {class_laps: change}' in desk, \
        "a single lobby keeps its class counts in the event settings, never the Sheet"
    assert "renderClassLaps(r, !laps.hidden)" in desk, "the class fields show only with the single lobby's lap count"
    got = _desk_fn("lapClasses,classValue", '[lapClasses({lap_classes: ["GT2", "GT3", ""]}), lapClasses({}), '
                   'classValue({"gt3  pro": 5}, "GT3 Pro"), classValue({}, "GT3")]')
    if got is None:
        return
    assert got == [["GT2", "GT3"], [], 5, None], \
        f"one field per named class in the relay's stable order, matched like a Sheet header: {got}"


def t_the_desk_adds_a_qualifying_lap_and_lists_the_corrections():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert '"/drivers/race/quali-lap", {entry: qEntry.value, ms: ms}' in desk, "Add lap posts to its route"
    assert 'quali_lap: "qualifying lap"' in desk, "the last change names an added lap"
    got = _desk_fn("lapTime,qualiNote", "[qualiNote({A: 90000, B: null}, {C: {best: 90500, last: 91000}}),"
                                        " qualiNote({}, {}), qualiNote(null, {C: {best: 90500, last: 90500}})]")
    if got is None:
        return
    assert got == ["Corrected: A 1:30.000, B deleted \u00b7 Added laps: C last 1:31.000, best 1:30.500", "",
                   "Added laps: C last 1:30.500, best 1:30.500"], got


def t_the_desk_estimates_a_quiet_car_behind_or_ahead_of_its_reference():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        desk = fh.read()
    assert 'opt("behind", "behind"' in desk and 'opt("ahead", "ahead of"' in desk, \
        "the estimate row offers behind (the default) and ahead of"
    assert '"/drivers/race/estimate", estimateBody(' in desk, "the row posts the direction it shows"
    got = _desk_fn("estimateBody,estimateText",
                   '[estimateBody("A", "B", 1.5, "behind"), estimateBody("A", "B", 2, "ahead"), '
                   'estimateText({ref: "B", seconds: 1.5, ahead: false}), '
                   'estimateText({ref: "B", seconds: 2, ahead: true})]')
    if got is None:
        return
    assert got == [{"entry": "A", "ref": "B", "seconds": 1.5, "ahead": False},
                   {"entry": "A", "ref": "B", "seconds": 2, "ahead": True},
                   "1.5 s behind B", "2 s ahead of B"], \
        f"the route gets an explicit direction and the desk names it: {got}"


DESK_RACE = {"entries": [{"entry": "A", "class": "GT3", "class_pos": 1}, {"entry": "B", "class": "GT4", "class_pos": 1},
                         {"entry": "C", "class": "GT3", "class_pos": 2}, {"entry": "D", "class": "", "class_pos": 1}],
             "classes": ["GT3", "GT4", ""], "class_lap": {"GT3": 7, "GT4": 6, "": 6},
             "class_laps": {"GT4": 18}, "lap": {"leader": 7, "count": 20},
             "class_lobby_lap": {"GT3": 5, "GT4": 4, "": None},
             "stints": [{"row": 2, "laps": 22}], "stint_row": 2, "lobby": 1,
             "class_colors": {"GT3": "#e10600", "GT4": "red;background:url(x)", "": ""},
             "class_counts": {"GT3": True, "GT4": True, "": True},
             "class_count": {"GT3": 20, "GT4": 18, "": None}}


def t_the_desk_groups_the_race_by_class():
    got = _desk_fn("lobbyCount,classGroups", "classGroups(" + json.dumps(DESK_RACE) + ").map(g => "
                   "[g.name, g.lap, g.laps, g.rows.map(e => e.entry), g.color, g.lobby, g.lobbyLaps])")
    if got is None:
        return
    assert [g[:4] for g in got] == [["GT3", 7, 20, ["A", "C"]], ["GT4", 6, 18, ["B"]], ["", 6, None, ["D"]]], \
        f"every class under its header, the first with the race's lap count: {got}"
    assert [g[5:] for g in got] == [[5, 22], [4, 18], [None, None]], \
        f"each class reads its lobby lap against its own count, the first against the stint's Laps: {got}"
    assert [g[4] for g in got] == ["#e10600", "", ""], f"a header takes its class colour, never a non-colour: {got}"


def t_the_desk_renders_one_class_as_today():
    race = {"entries": [{"entry": "A"}, {"entry": "B"}], "classes": [], "class_lap": {}, "class_laps": {},
            "lap": {"leader": 3, "count": 20}}
    got = _desk_fn("lobbyCount,classGroups", "classGroups(" + json.dumps(race) + ")")
    if got is None:
        return
    assert got == [{"name": None, "rows": [{"entry": "A"}, {"entry": "B"}]}], \
        f"outside class mode one group without a header, in overall order: {got}"


def t_the_desk_fastest_lap_form_takes_a_class():
    r = {"fastest": {"entry": "A", "ms": 60000}, "classes": ["GT3", "GT4", ""],
         "class_fastest": {"GT3": {"entry": "A", "ms": 60000}, "GT4": None, "": None}}
    got = _desk_fn("scopedFastest,fastestBody,flClasses",
                   "[scopedFastest(R, ''), scopedFastest(R, 'GT3'), scopedFastest(R, 'GT4'), scopedFastest(R, 'X'),"
                   " fastestBody('', {ms: 1}), fastestBody('GT4', {ms: 1}), flClasses(R), flClasses({classes: []})]"
                   .replace("R", json.dumps(r)))
    if got is None:
        return
    assert got[:4] == [{"entry": "A", "ms": 60000}, {"entry": "A", "ms": 60000}, None, None], \
        f"overall reads the race's lap, a class only its own: {got[:4]}"
    assert got[4:6] == [{"ms": 1}, {"class": "GT4", "ms": 1}], f"only a class scope sends the class: {got[4:6]}"
    assert got[6:] == [["GT3", "GT4"], []], f"the named classes, none outside class mode: {got[6:]}"


def t_the_desk_fastest_lap_entries_follow_the_class():
    r = {"entries": [{"entry": "A", "class": "GT3"}, {"entry": "B", "class": "GT4"}, {"entry": "C", "class": "GT3"}]}
    got = _desk_fn("flEntries", "[flEntries(R, ''), flEntries(R, 'GT3'), flEntries(R, 'GT4')]".replace("R", json.dumps(r)))
    if got is None:
        return
    assert got == [["A", "B", "C"], ["A", "C"], ["B"]], f"a class picks from its own entries, Overall from all: {got}"


def t_the_desk_class_header_count_follows_the_overall_rule():
    race = dict(DESK_RACE, class_count={"GT3": 20, "GT4": None, "": None})
    got = _desk_fn("lobbyCount,classGroups", "classGroups(" + json.dumps(race) + ").map(g => g.laps)")
    if got is None:
        return
    assert got == [20, None, None], f"the header shows the relay's class count in race laps, none where it is off: {got}"


def t_the_desk_lap_line_shows_the_race_lap_and_the_lobby_lap():
    got = _desk_fn("lobbyCount,lapText", '[lapText({lap: {leader: 4, count: 19}, lobby_lap: 5}), lapText({lap: {leader: 4, count: null}}),'
                              ' lapText({lap: {}, lobby_lap: null})]')
    if got is None:
        return
    assert got == ["Race lap 4 / 19 \u00b7 Lobby lap 5", "Race lap 4", ""], \
        f"the race lap against the count, then GT7's lap of the lobby on air: {got}"


def t_the_desk_lap_line_shows_the_field_lobby_against_its_stint_count():
    stints = '[{row: 2, stint: "Stint 1", laps: 14}, {row: 3, stint: "Stint 2", laps: null}]'
    got = _desk_fn("lobbyCount,lapText",
                   '[lapText({lap: {leader: 20}, lobby_lap: 6, stints: S, lobby: 1, stint_row: 3}),'
                   ' lapText({lap: {leader: 20}, lobby_lap: 6, stints: S, lobby: 2, stint_row: 2}),'
                   ' lapText({lap: {leader: 20}, lobby_lap: 6, stints: S, lobby: 3, stint_row: 2}),'
                   ' lapText({lap: {leader: 20}, lobby_lap: 6, stints: S, stint_row: 2})]'.replace("S", stints))
    if got is None:
        return
    assert got == ["Race lap 20 \u00b7 Lobby lap 6 / 14", "Race lap 20 \u00b7 Lobby lap 6",
                   "Race lap 20 \u00b7 Lobby lap 6", "Race lap 20 \u00b7 Lobby lap 6"], \
        f"the field lobby's stint brings its count whatever row is on air: {got}"


RESTART = {"crash": 1, "rev": 4, "open": True, "hold": False, "point_wall": None, "point_by": None,
           "places": [{"entry": "B", "distance_m": 12385.04, "laps": 4, "delay_s": 2.0, "dc": False, "estimated": False},
                      {"entry": "A", "distance_m": 12485.0, "laps": 4, "delay_s": 0.0, "dc": False, "estimated": False},
                      {"entry": "C", "distance_m": 9100.0, "laps": 3, "delay_s": None, "dc": True, "estimated": True}]}


def t_the_desk_lists_the_restart_order_with_each_cars_data():
    got = _desk_fn("secs,restartRows", "[restartRows(@R, 'keep'), restartRows(@R, 'neutralise'), restartRows(null, 'keep')]"
                   .replace("@R", json.dumps(RESTART)))
    if got is None:
        return
    keep, together, none = got
    assert [(r["place"], r["entry"], r["laps"], r["distance"]) for r in keep] == [
        (1, "B", "4", "12.385 km"), (2, "A", "4", "12.485 km"), (3, "C", "3", "9.100 km")], \
        f"the places follow Race Control's order with laps and distance: {keep}"
    assert [r["delay"] for r in keep] == ["+2.0", "+0.0", ""], f"staggered release shows each car's own delay: {keep}"
    assert [r["delay"] for r in together] == ["", "", ""], f"release together has no delays: {together}"
    assert [(r["dc"], r["estimated"]) for r in keep] == [(False, False), (False, False), (True, True)], \
        f"a DC before the flag and a car the pick did not carry are marked: {keep}"
    assert none == [], "no grid, no rows"


def t_a_swap_exchanges_only_the_two_cars():
    got = _desk_fn("swapOrder", '[swapOrder(["A","B","C","D"], "A", "D"), swapOrder(["A","B","C","D"], "A", "X"),'
                   ' swapOrder(["A","B","C","D"], "B", "B"), swapOrder(["A","B"], "", "B")]')
    if got is None:
        return
    assert got[0] == ["D", "B", "C", "A"], f"the two cars change places, the others stay: {got[0]}"
    assert got[1] == got[2] == ["A", "B", "C", "D"] and got[3] == ["A", "B"], \
        f"an unknown car or the same car twice leaves the order alone: {got}"


def t_the_desk_posts_an_order_only_after_a_real_swap():
    got = _desk_fn("swapOrder,swapBody", "[swapBody(@R, 'B', 'C'), swapBody(@R, 'A', 'A'), swapBody(@R, 'A', 'X'),"
                   " swapBody(Object.assign({}, @R, {open: false}), 'B', 'C'), swapBody(null, 'A', 'B')]"
                   .replace("@R", json.dumps(RESTART)))
    if got is None:
        return
    assert got[0] == {"order": ["C", "A", "B"], "rev": 4, "crash": 1}, \
        f"a swap sends the whole order with the grid's rev and its crash: {got[0]}"
    assert got[1:] == [None] * 4, f"no post for the same car, an unknown car, a fixed order or no grid: {got[1:]}"
    kept = _desk_fn("swapOrder,swapBody", "swapBody(@R, 'B', 'C', 3)".replace("@R", json.dumps(RESTART)))
    assert kept["rev"] == 3, f"the swap sends the rev the cars were picked on, so a later reorder answers 409: {kept}"


def t_a_pick_keeps_the_rev_it_was_made_on():
    got = _desk_fn("pickRev", "[pickRev(null, 'A', '', 5), pickRev(5, 'A', 'C', 6), pickRev(5, '', '', 6),"
                   " pickRev(0, 'A', '', 6), pickRev(undefined, '', 'B', 7)]")
    if got is None:
        return
    assert got == [5, 5, None, 0, 7], f"the first pick fixes the rev until both picks are cleared: {got}"
    src = _src("console", "driver-desk.js")
    assert "swapBody(restartNow, a, b, restartPickRev)" in src and "restartPickRev = pickRev(restartPickRev," in src, \
        "the restart swap posts the rev of the pick"


GRID = {"source": "qualifying", "order": ["B", "A", "C", "D"], "quali": {"B": 118412, "A": 119000}}


def t_the_grid_panel_lists_the_cars_with_their_qualifying_times_and_source():
    multi = {"classes": ["GT3", "GT4"], "class_colors": {"GT3": "#c00"},
             "entries": [{"entry": e, "class": c} for e, c in zip("BACD", ("GT3", "GT4", "GT4", "GT3"), strict=True)]}
    got = _desk_fn("lapTime,gridRows,gridTag",
                   "[gridRows(@G), gridRows(null), gridTag(@G), gridTag({source: 'none'}),"
                   " gridRows(@G, @M)]".replace("@G", json.dumps(GRID)).replace("@M", json.dumps(multi)))
    if got is None:
        return
    assert got[0] == [{"place": 1, "entry": "B", "quali": "1:58.412", "cls": "", "color": ""},
                      {"place": 2, "entry": "A", "quali": "1:59.000", "cls": "", "color": ""},
                      {"place": 3, "entry": "C", "quali": "", "cls": "", "color": ""},
                      {"place": 4, "entry": "D", "quali": "", "cls": "", "color": ""}], \
        f"the cars in grid order, each with its own qualifying time: {got[0]}"
    assert got[1] == [], "no grid, no rows"
    assert got[2:4] == [["Qualifying", "ok"], ["No qualifying", ""]], \
        f"the tag names where the order comes from: {got[2:4]}"
    assert [(x["entry"], x["cls"], x["color"]) for x in got[4]] == [
        ("B", "GT3", "#c00"), ("A", "GT4", ""), ("C", "GT4", ""), ("D", "GT3", "#c00")], \
        f"a multiclass grid names each car's class: {got[4]}"
    render = _src("console", "driver-desk.js").split("function renderGrid(r) {", 1)[1].split("\n    }\n", 1)[0]
    assert "gridRows(r.grid, r)" in render and "x.cls" in render, "the rows carry the class pill"


def t_the_grid_panel_shows_while_the_race_waits_and_only_shows_the_grid():
    cases = [{"grid": GRID, "track": "spa"}, {"grid": None, "track": "spa"}, {},
             {"grid": dict(GRID, order=[], quali={}), "track": "spa"},
             {"grid": GRID, "track": "spa", "red_flag": {"mode": "keep"}}]
    got = _desk_fn("gridShown", "[" + ",".join("gridShown(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert [(x["panel"], x["held"]) for x in got] == [(True, False), (False, False), (False, False),
                                                      (False, False), (True, True)], \
        f"the panel follows a grid with cars and notes a red flag before the start: {got}"
    src = _src("console", "driver-desk.js")
    render = src.split("function renderGrid(r) {", 1)[1].split("\n    }\n", 1)[0]
    assert "gridBox.hidden = !show.panel;" in render and "gridTag(r.grid)" in render \
        and "gridHeld.hidden = !show.held;" in render, "the panel, its tag and its red flag note follow the helpers"
    race = src.split("\n      race: [", 1)[1].split("],\n", 1)[0]
    assert "gridBox" in race, "the grid sits in the race part, which both desks show"
    assert "grid-order" not in src and "gridSwap" not in src, "the lobby host sets the grid: the desk has no grid control"


def t_the_restart_panel_shows_under_the_flag_and_through_the_hold():
    cases = [{"red_flag": {}, "restart": {"open": True, "hold": False}},
             {"red_flag": {}, "restart": {"open": False, "hold": False}},
             {"red_flag": None, "restart": {"open": True, "hold": True}},
             {"red_flag": None, "restart": {"open": False, "hold": False}},
             {"red_flag": {}, "restart": None}]
    got = _desk_fn("restartShown", "[" + ",".join("restartShown(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert [(x["panel"], x["swap"]) for x in got] == [(True, True), (True, False), (True, False), (False, False),
                                                     (False, False)], \
        f"swaps only under the flag with an open order, the panel also through the hold: {got}"
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read().split("function renderRestart(r) {", 1)[1].split("\n    }\n", 1)[0]
    assert "restartBox.hidden = !show.panel;" in src and "var open = show.swap;" in src \
        and "swapRow.hidden = !open;" in src, "the panel and its swap controls follow restartShown"


def t_the_end_race_control_shows_only_while_the_relay_offers_it():
    cases = [{"red_flag": {}, "restart": {"end_ok": True, "crash": 2}},
             {"red_flag": {}, "restart": {"end_ok": False, "crash": 2}},
             {"red_flag": None, "restart": {"end_ok": True, "crash": 2}},
             {"red_flag": {}, "restart": None}, None]
    got = _desk_fn("endShown", "[" + ",".join("endShown(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert got == [True, False, False, False, False], f"only under the flag while the relay offers it: {got}"
    src = _src("console", "driver-desk.js")
    assert 'button("End race: frozen result", "alarm", "red_end"' in src, "two clicks, like the other red flag actions"
    assert re.search(r'"/drivers/race/red-flag-end", \{crash: endCrash\}', src), "the end names the crash the desk shows"
    assert "endRace.hidden = !endShown(r);" in src and "endCrash = endRace.hidden ? null : r.restart.crash;" in src
    assert 'el("div", {cls: "row restart-choice"}, [release, endRace])' in src, "next to Restart released, on both desks"
    assert re.search(r'red_flag_end: "', src), "the last change names the end"


def t_red_flag_is_off_on_both_desks_after_the_frozen_end():
    cases = [{"result_frozen": True, "state": "finished"}, {"state": "finished"}, {"red_flag": {}}, None]
    got = _desk_fn("redFlagShown", "[" + ",".join("redFlagShown(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert got == [False, True, True, True], f"only the frozen end takes RED FLAG away: {got}"
    src = _src("console", "driver-desk.js")
    assert "redFlag.hidden = !redFlagShown(r);" in src and "frozenNote.hidden = redFlagShown(r);" in src, \
        "the desk says why RED FLAG is gone"
    assert 'el("div", {cls: "row red"}, [redFlag, safetyCar, vsc, frozenNote])' in src, \
        "on both desks, beside RED FLAG: the restart controls below keep their width"


def t_race_control_records_a_hand_dc_and_withdraws_it_in_the_events():
    cases = [{"hand": True, "state": "confirmed", "returned": None}, {"hand": True, "state": "dismissed"},
             {"hand": True, "state": "confirmed", "returned": 5.0}, {"hand": True, "state": "confirmed", "reset_at": 9.0},
             {"state": "confirmed", "returned": None}, None]
    got = _desk_fn("handOpen", "[" + ",".join("handOpen(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert got == [True, False, False, False, False, False], f"only an open hand DC can be withdrawn: {got}"
    src = _src("console", "driver-desk.js")
    assert re.search(r'button\("Record DC", "alarm", "dc-hand"', src), "recording a DC takes an armed confirm"
    assert re.search(r'd\.race\.dc_event == null \? "Estimate stopped: " : "DC recorded: "', src), \
        "a DC already confirmed only stops the estimate, and the desk says so"
    assert '"/drivers/race/dc", {entry: entry, seconds: parseInt(dcWhen.value, 10)}' in src, \
        "it sends the car and how many seconds ago"
    assert '[opt("0", "now", true)].concat(OFFSETS.map(' in src, "now or the event list's offsets earlier"
    assert 'r.withdraw.hidden = !handOpen(ev);' in src and \
        re.search(r'"Withdraw DC"[^;]*\{id: id, decision: "dismiss"\}', src, re.S), "withdrawing dismisses the event"


def t_the_desks_ask_for_each_early_box_exit_and_send_the_change_anchor():
    race = {"entries": [{"entry": "A", "early_exit": {"conn": "a2", "driver": "Lea", "anchors": ["exit", "now"]}},
                        {"entry": "B", "early_exit": None}, {"entry": "C"}]}
    got = _desk_fn("earlyMarks", "[earlyMarks(" + json.dumps(race) + "), earlyMarks({}), earlyMarks(null)]")
    if got is None:
        return
    assert got == [[{"entry": "A", "conn": "a2", "driver": "Lea", "anchors": ["exit", "now"]}], [], []], got
    src = _src("console", "driver-desk.js")
    assert '" left the box early"' in src and "earlyBox.hidden = !marks.length;" in src, \
        "one short line per mark, shown until Race Control decides"
    assert re.search(r'button\("Change now", "warn big", "early_change', src) and \
        re.search(r'button\("Keep old car", "big", "early_keep', src), "both answers take an armed confirm"
    assert '{entry: m.entry, conn: m.conn, anchor: from.value}' in src and \
        '"/drivers/race/early-exit-dismiss", {entry: m.entry}' in src
    assert 'var ANCHORS = [["exit", ' in src and "m.anchors.indexOf(a[0]) >= 0" in src and "i === 0" in src, \
        "the mark offers only the anchors that still place the car, the next car's box exit first"
    assert "from.hidden = change.hidden = !offered.length;" in src, "a mark without its car offers Keep old car only"
    assert 'document.activeElement.tagName === "SELECT"' in src and "key === earlyKey || picking" in src, \
        "only an open anchor select holds the box back, so a decided or a new mark shows at the next refresh"
    assert '{entry: v[0], conn: v[1]}, "Change applied"' in src and "changeSel, changeBtn" in src, \
        "the plain Change now in Corrections takes no anchor"
    assert "Hold gap" not in src and "/drivers/race/gap" not in src and \
        '"Gap held as a correction: " + entry : "Estimated: " + entry' in src, "Set estimate also holds a sending car's gap"
    assert "e.early_exit ? el(\"span\", {cls: \"pill bad\", text: \"Early box exit\"" in src, "the race table marks the team"


def t_the_desks_ask_whether_a_doubtful_signal_is_a_new_session():
    race = {"entries": [{"entry": "A", "session_doubt": {"lap": 7}}, {"entry": "B", "session_doubt": None}, {"entry": "C"}]}
    got = _desk_fn("sessionDoubts", "[sessionDoubts(" + json.dumps(race) + "), sessionDoubts(null)]")
    if got is None:
        return
    assert got == [[{"entry": "A", "lap": 7}], []], got
    src = _src("console", "driver-desk.js")
    assert re.search(r'button\("New session", "warn big", "session_new', src) and \
        re.search(r'button\("Same session", "big", "session_same', src), "both answers take an armed confirm"
    for new in ("true", "false"):
        assert '"/drivers/race/session-doubt", {entry: d.entry, new: %s}' % new in src


def t_every_render_function_of_the_desk_is_called():
    src = _src("console", "driver-desk.js")
    names = re.findall(r"function (render\w+)\(", src)
    unused = [n for n in names if len(re.findall(r"\b%s\b" % n, src)) < 2]
    assert names and not unused, "defined but never called: %s" % unused


def t_the_restart_stint_choice_names_both_stints_and_closes_at_the_first_box_exit():
    cases = [{"stint": 2, "next": False, "next_ok": True, "fixed": False},
             {"stint": 2, "next": True, "next_ok": True, "fixed": True},
             {"stint": 3, "next": False, "next_ok": False, "fixed": False},
             None]
    got = _desk_fn("stintChoice", "[" + ",".join("stintChoice(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    items = [["same", "Restart in stint 2"], ["next", "Restart in stint 3"]]
    assert got == [{"items": items, "value": "same", "open": True}, {"items": items, "value": "next", "open": False},
                   None, None], f"no choice in the last stint or a solo race, fixed once a car left its box: {got}"
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read()
    assert re.search(r'"/drivers/race/restart-stint", \{next: next, crash: restartNow\.crash\}', src), \
        "the choice names the crash the desk shows"
    assert re.search(r'restart_stint: "', src), "the last change names the restart stint"


def t_the_restart_point_says_which_moment_holds():
    got = _desk_fn("pointText", "[pointText({point_wall: null}, ''),"
                   " pointText({point_wall: 1234.5, point_by: 'race_control:dave'}, '20:15:04')]")
    if got is None:
        return
    assert got == ["Restart point: state at RED FLAG", "Restart point: 20:15:04 by race_control:dave"], got


def t_use_for_restart_shows_only_for_the_open_crash():
    page = os.path.join(ROOT, "src", "console", "race-snapshot.html")
    cases = [{"restart": {"open": True, "crash": 2}}, {"restart": {"open": False, "crash": 2}},
             {"restart": {"open": True, "crash": 1}}, {"restart": None}, {}, None]
    got = _js_fn(page, "useAllowed", json.dumps(cases) + ".map(function (r) { return useAllowed(r, 2); })")
    if got is None:
        return
    assert got == [True, False, False, False, False, False], \
        "only the link's own crash with its grid still open may take the restart point: %r" % got


def t_only_a_red_flag_rows_standings_link_names_its_crash():
    got = _desk_fn("snapshotLink", "[snapshotLink({kind: 'red_flag', crash: 3, last_packet: 1000}, 10),"
                   " snapshotLink({kind: 'dc', crash: 3, last_packet: 1000}, 5),"
                   " snapshotLink({kind: 'red_flag', last_packet: 1000.25}, 0)]")
    if got is None:
        return
    assert got == ["/drivers/snapshot?time=990.0&restart=3", "/drivers/snapshot?time=995.0",
                   "/drivers/snapshot?time=1000.3"], got
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read()
    assert 'href(snapshotLink(evRows[id].ev, parseInt(offset.value, 10)))' in src, \
        "Show standings opens the helper's link for the row's current event"


def t_the_crash_question_shows_on_both_desks():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read()
    assert "RED FLAG after the restart began: is it a new crash or the same restart again?" in src, \
        "the question names both answers"
    assert 'button("New crash"' in src and 'button("Same restart again"' in src, "one big button per answer"
    assert re.search(r'"/drivers/race/red-flag-answer", \{choice: choice, crash: q\.crash\}', src), \
        "an answer names the crash the desk asked about"
    assert '"Already answered"' in src and '"Order changed by someone else"' in src, "a 409 says why and re-polls"
    assert re.search(r"if \(r\.status === 409 && conflict\) \{\s*say\(conflict, true, where\);\s*refresh\(\);", src), \
        "a conflict answer names itself and polls the other desk's state"
    live = src.split("live: [", 1)[1].split("],\n", 1)[0]
    assert "askBox" in live, "the question sits in the live part, under RED FLAG, which both desks show"
    for action in ("red_flag_question", "restart_point", "restart_order"):
        assert re.search(action + r': "', src), f"the last change names {action}"
    got = _desk_fn("requestRows,crashHeld,deskState", "[deskState({crash_question: {crash: 2}}, null, null, false).question,"
                   " deskState({}, null, null, false).question]")
    if got is not None:
        assert got == [True, False], f"the page's navigation marks an open question: {got}"
    with open(os.path.join(ROOT, "src", "director", "director-panel.html"), encoding="utf-8") as fh:
        panel = fh.read()
    assert "Answer new crash or same restart in the Race area" in panel, "the panel's RED FLAG key points to the desk"


def t_the_desk_tables_keep_their_own_text_colour_in_the_panel():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        block = fh.read().split("var CSS = [", 1)[1].split("].join", 1)[0]
    css = "".join(re.findall(r'"([^"]*)"', block))
    with open(os.path.join(ROOT, "src", "director", "director-panel.html"), encoding="utf-8") as fh:
        panel = fh.read()
    assert re.search(r"\.urls td\{[^}]*color:", panel), "the panel greys the cells of its .urls sections"
    cells = re.search(r"\.dd th,\.dd td\{([^}]*)\}", css)
    assert cells and "color:" in cells.group(1), \
        f"desk cells set their own colour, else the panel's .urls td greys them: {cells and cells.group(1)}"


def t_the_senders_table_shrinks_its_move_choice_to_the_column():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read()
    css = "".join(re.findall(r'"([^"]*)"', src.split("var CSS = [", 1)[1].split("].join", 1)[0]))
    assert 'var sendTable = el("div", {cls: "tbl send"}' in src, "the senders table carries its own class"
    rule = re.search(r"\.dd \.send select\{([^}]*)\}", css)
    assert rule and "width:100%" in rule.group(1) and "min-width:0" in rule.group(1), \
        f"a long entry list must not widen the senders table past the panel column: {rule and rule.group(1)}"


def t_the_desk_names_a_qualifying_segment_once():
    got = _desk_fn("lobbyCount,lapText", '["Qualifying", "qualifying 2", "Q1", ""].map(function (s) {'
                              ' return lapText({mode: "qualifying", segment: s}); })')
    if got is None:
        return
    assert got == ["Qualifying", "qualifying 2", "Qualifying \u00b7 Q1", "Qualifying"], \
        f"a segment that names qualifying itself shows alone: {got}"


def t_the_desk_shows_qualifying_per_class_with_every_column():
    rows = [{"entry": "A", "pos": 1, "best_ms": 90000, "gap_ms": 0, "interval_ms": None, "last_lap_ms": 90000,
             "class": "GT3", "class_pos": 1, "class_gap_ms": 0, "class_interval_ms": None},
            {"entry": "B", "pos": 2, "best_ms": 95000, "gap_ms": 5000, "interval_ms": 5000, "last_lap_ms": 96000,
             "class": "GT4", "class_pos": 1, "class_gap_ms": 0, "class_interval_ms": None},
            {"entry": "C", "pos": 3, "best_ms": 95400, "gap_ms": 5400, "interval_ms": 400, "last_lap_ms": 95400,
             "class": "GT4", "class_pos": 2, "class_gap_ms": 400, "class_interval_ms": 400}]
    r = {"mode": "qualifying", "segment": "Q1", "qualifying": rows,
         "quali_classes": [{"name": "GT3", "color": "#f00"}, {"name": "GT4", "color": "red;x"}]}
    got = _desk_fn("lapTime,plusMs,lapText,qualiGroups,qualiCells",
                   f"[lapText({json.dumps(r)}), qualiGroups({json.dumps(r)}).map(function (g) {{"
                   "return [g.name, g.color, g.rows.map(function (e, k) { return qualiCells(e, true, k); })]; }), "
                   f"qualiCells({json.dumps(rows[2])}, false, 2)]")
    if got is None:
        return
    line, groups, flat = got
    assert line == "Qualifying \u00b7 Q1", f"the lap line names the segment: {line}"
    assert [(g[0], g[1]) for g in groups] == [("GT3", "#f00"), ("GT4", "")], f"classes, a bad colour dropped: {groups}"
    gt4 = groups[1][2]
    assert [(c["pos"], c["best"], c["gap"], c["interval"], c["last"], c["mark"]) for c in gt4] == [
        ("1", "1:35.000", "Pole", "", "1:36.000", ""), ("2", "1:35.400", "+0.400", "+0.400", "1:35.400", "pb")], \
        f"positions, gaps and intervals within the class, a personal best marked: {gt4}"
    assert groups[0][2][0]["mark"] == "fl" and groups[0][2][0]["bestFl"], "the class's fastest lap is purple"
    assert (flat["pos"], flat["gap"], flat["interval"]) == ("3", "+5.400", "+0.400"), f"overall without classes: {flat}"


def t_the_desk_class_gap_reads_laps_down_in_the_class():
    got = _desk_fn("secs,lappedText,gapCell",
                   "[gapCell({lapped: 1, class_lapped: 0, class_gap_s: 2.5, gap_time_s: 90}, true, 4, 1),"
                   " gapCell({lapped: 0, class_lapped: 1, class_gap_s: null}, true, 4, 1),"
                   " gapCell({lapped: 2, class_lapped: 1, class_gap_s: null, class_gap_time_s: 158.2, gap_time_s: 300},"
                   " true, 4, 1),"
                   " gapCell({lapped: 1, gap_time_s: 90}, false, 4, 1)]")
    if got is None:
        return
    assert got[0] == {"text": "2.5", "lap": False}, f"a car lapped overall but not in its class: {got[0]}"
    assert got[1] == {"text": "+1\u00a0L", "lap": True}, f"a car lapped in its class without a time: {got[1]}"
    assert got[2] == {"text": "+1\u00a0L \u00b7\u00a02:38.2", "lap": True}, \
        f"a car lapped in its class shows the exact time to its class leader: {got[2]}"
    assert got[3] == {"text": "+1\u00a0L \u00b7\u00a01:30.0", "lap": True}, f"overall as before: {got[3]}"



def t_the_desk_class_interval_keeps_the_exact_time():
    got = _desk_fn("intervalTime",
                   "[intervalTime({class_interval_s: null, class_interval_time_s: 153.7, interval_time_s: 9}, true),"
                   " intervalTime({class_interval_s: 1.5, interval_time_s: 9}, false)]")
    if got is None:
        return
    assert got == [153.7, 9], f"grouped rows read the exact class interval, a lap down too: {got}"


def _src(*rel):
    with open(os.path.join(ROOT, "src", *rel), encoding="utf-8") as fh:
        return fh.read()


def _desk_slots():
    return json.loads(re.search(r"var SLOTS = (\[[^\]]*\]);", _src("console", "driver-desk.js")).group(1))


def _between(text, start, end):
    i = text.index(start)
    return text[i:text.index(end, i)]


_SELECT_STUB = """
function option() { return {value: "", textContent: ""}; }
const sel = {options: [], value: "", set textContent(v) { this.options = []; },
             set innerHTML(v) { this.options = []; }, appendChild(o) { this.options.push(o); }};
const document = {createElement: option, getElementById: () => sel,
                  body: {classList: {contains: () => SOLO}}};
const $ = () => sel;
"""


def t_the_race_control_note_offers_on_air_only_with_a_schedule():
    fn = tower._function(os.path.join(ROOT, "src", "racecontrol", "race-control.html"), "rebuildTargets")
    got = tower._run("let SOLO = false;" + _SELECT_STUB + "let _targetSig = null;\n" + fn + """
const out = [];
rebuildTargets([], true); out.push(sel.options.map(o => o.value));
rebuildTargets(["Alice", "Bob", "Alice"], false); out.push(sel.options.map(o => o.value));
rebuildTargets([], false); out.push(sel.options.map(o => o.value));
console.log(JSON.stringify(out));""")
    html = _src("racecontrol", "race-control.html")
    assert "let _targetSig = null;" in html, "the first poll fills the select even with no streamer"
    assert "rebuildTargets(rows.map(s => s.streamer), d.solo === true);" in html
    assert "solo ? 'Solo broadcast, no schedule' : 'No stint on air'" in html \
        and "renderOnAir(d.on_air, d.solo === true);" in html, "a solo desk names no missing stint"
    assert "$('schedCard').hidden = d.solo === true;" in html and '<div class="card" id="schedCard">' in html, \
        "a solo relay has no schedule to show"
    if got is None:
        return
    assert got == [["all"], ["on-air", "all", "Alice", "Bob"], ["on-air", "all"]], \
        f"solo has nobody on air; an endurance desk keeps On air: {got}"


def t_the_panel_cue_target_offers_on_air_only_with_a_schedule():
    panel = os.path.join(ROOT, "src", "director", "director-panel.html")
    fn = tower._function(panel, "loadCueTargets")
    got = tower._run("let SOLO = true;" + _SELECT_STUB + """
async function fetch() { return {json: async () => ({rows: SOLO ? [] : [{name: "Alice"}]})}; }
async """ + fn + """
(async () => {
  const out = [];
  await loadCueTargets(); out.push(sel.options.map(o => o.value));
  SOLO = false;
  await loadCueTargets(); out.push(sel.options.map(o => o.value));
  console.log(JSON.stringify(out));
})();""")
    solo = tower._function(panel, "applySolo")
    assert "loadCueTargets();" in solo.split("if (isSolo && !window.__builtSolo){", 1)[1], \
        "the select is rebuilt once the panel knows the relay is solo"
    if got is None:
        return
    assert got == [["all"], ["all", "on-air", "Alice"]], f"solo has nobody on air: {got}"


def t_both_pages_give_every_desk_part_one_mount_point():
    slots = _desk_slots()
    assert slots[0] == "live" and len(set(slots)) == len(slots), slots
    for page in (("racecontrol", "race-control.html"), ("director", "director-panel.html")):
        html = _src(*page)
        for name in slots:
            assert html.count(f'data-desk="{name}"') == 1, f"{page[1]}: one mount point for the {name} part"
    desk = _src("racecontrol", "race-control.html")
    assert 'data-desk="live"' in _between(desk, '<section id="liveCol"', "</section>"), \
        "the desk's race controls sit in its live column"
    panel = _src("director", "director-panel.html")
    race = _between(panel, '<div class="area" data-area="race">', '<div class="area" data-area="broadcast">')
    assert race.index('data-desk="live"') < race.index('id="deskTabs"'), "the race controls sit above the parts"
    fault = _between(panel, '<div class="area" data-area="fault">', '<div id="log">')
    assert 'data-desk="trouble"' in fault, "the desk's connection line is under Troubleshoot"


def t_the_desk_mounts_every_part_where_the_page_put_it():
    got = _js_fn(os.path.join(ROOT, "src", "console", "driver-desk.js"), "deskSlots", """deskSlots(
      {querySelector: function (q) { return q.indexOf('"trouble"') < 0 ? {q: q} : null; }})""",
                 prelude='var SLOTS = ["live", "race", "trouble"];\n')
    if got is None:
        return
    assert got == {"live": {"q": '[data-desk="live"]'}, "race": {"q": '[data-desk="race"]'}}, \
        f"a part without a mount point is left to the end of the root: {got}"
    js = _src("console", "driver-desk.js")
    assert "if (slots[name]) slots[name].replaceChildren(box); else root.appendChild(box);" in js, \
        "a missing mount point never clears the page"


def t_the_desk_state_names_what_needs_attention():
    reqs = {"requests": [{"conn": "a", "status": "pending", "ts": 1}, {"conn": "b", "status": "approved", "ts": 2},
                         {"conn": "c", "status": "pending", "ts": 3}, {"conn": "d", "status": "rejected", "ts": 4}]}
    rec = {"events": [{"state": "suspected"}, {"state": "dropout"}, {"state": "dismissed"}], "dropped": 2}
    race = {"mode": "qualifying", "red_flag": {"mode": "keep"}, "settings": {"visible": True}}
    got = _desk_fn("requestRows,crashHeld,deskState", "[deskState(" + ",".join(json.dumps(x) for x in (race, rec, reqs)) +
                   ", false), deskState(null, null, null, true)]")
    if got is None:
        return
    assert got[0] == {"waiting": 2, "events": 2, "mode": "qualifying", "red": True, "dashboard": True,
                      "gaps": True, "stale": False, "question": False, "telemetry": True}, got[0]
    assert got[1] == {"waiting": 0, "events": 0, "mode": "race", "red": False, "dashboard": False,
                      "gaps": False, "stale": True, "question": False, "telemetry": True}, f"a dead relay marks only itself: {got[1]}"


def t_the_race_control_areas_match_the_nav_and_the_tab_bar():
    html = _src("racecontrol", "race-control.html")
    areas = re.findall(r'class="navbtn" data-area="([a-z]+)"', html)
    assert areas == ["race", "drivers", "corrections", "qualifying", "dashboard", "graphics", "note", "setup",
                     "trouble"], f"one nav button per area, in order: {areas}"
    assert re.findall(r'<div class="area" data-area="([a-z]+)" data-tab="([a-z]+)">', html) == \
        [(a, a) for a in areas], "each area is the tab of the same name below 820 px"
    tabs = [t[0] for t in json.loads(re.search(r"data-tabs='([^']*)'", html).group(1))]
    assert tabs == ["live"] + areas + ["chat"], f"the tab bar maps onto the areas: {tabs}"
    used = set(re.findall(r'data-tab="([a-z]+)"', html))
    assert used == set(tabs), f"every tab shows something and nothing hides behind an unknown tab: {used}"
    for cid in ("tally", "program", "pgmToggle", "raceCard", "liveTimer"):
        assert f'id="{cid}"' in _between(html, '<section id="liveCol"', "</section>"), f"#{cid} is live"


def t_a_short_window_scrolls_the_live_column_and_hide_lasts_one_session():
    html = _src("racecontrol", "race-control.html")
    assert "#liveCol > * { flex-shrink: 0; }" in _src("console", "crew-frame.html"), \
        "a flex child with overflow:hidden shrinks below its content and clips Restart released"
    assert "sessionStorage.getItem(PV_KEY)" in html and "localStorage.setItem(PV_KEY" not in html, \
        "a hidden preview never survives into the next event's first load"


def _cockpit_page():
    return _desk_page("cockpit", "cockpit.html")


def _desk_page(folder="racecontrol", name="race-control.html"):
    """A crew desk page as the relay serves it at the tailnet root."""
    page = _src(folder, name)
    for token, value in (("__RC_API_BASE__", ""), ("__RC_VERSION__", "dev"),
                         ("<!--__CREW_FRAME__-->", _src("console", "crew-frame.html")),
                         ("<!--__EVENT_INFO__-->", _src("console", "event-info.html"))):
        page = page.replace(token, value)
    return page


def t_a_parts_status_line_stays_in_view_while_its_area_scrolls():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the desk's status line is measured with visual acceptance)")
        return
    requests = {"requests": [{"conn": f"c{i}", "status": "pending", "ts": i, "name": f"Driver {i}",
                              "entry": "Team A", "segment": "Stint 1"} for i in range(14)]}

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path == "rc":
            return route.fulfill(body=_desk_page(), content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        if path == "race-control/drivers/requests":
            return route.fulfill(body=json.dumps(requests), content_type="application/json")
        if path == "race-control/drivers/readiness":
            return route.fulfill(body='{"rows": []}', content_type="application/json")
        if route.request.method == "POST":
            return route.fulfill(status=400, body=json.dumps({"error": "refused by the test"}),
                                 content_type="application/json")
        return route.fulfill(body="{}", content_type="application/json")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
            tab = browser.new_page(viewport={"width": 1440, "height": 900})
            tab.route("http://desk.test/**", serve)
            tab.goto("http://desk.test/rc")
            tab.click('.navbtn[data-area="drivers"]')
            reject = tab.locator('.dd-drivers button[data-label="Reject all waiting"]')
            reject.click()
            reject.click()
            line = tab.locator('.dd-drivers .msg.cur[role="status"]')
            line.wait_for()
            tab.evaluate("document.getElementById('workspace').scrollTop = 600")
            tab.wait_for_timeout(200)
            got = tab.evaluate("""() => {
              const w = document.getElementById('workspace'), m = document.querySelector('.dd-drivers .msg.cur');
              return {scrolled: w.scrollTop, line: m.getBoundingClientRect().top, top: w.getBoundingClientRect().top,
                      text: m.textContent};
            }""")
        finally:
            browser.close()
    assert got["scrolled"] > 300 and got["text"] == "refused by the test", got
    assert got["top"] <= got["line"] <= got["top"] + 80, \
        f"the answer stays at the top of the scrolled area, not {got['line'] - got['top']} px away: {got}"


def _panel_page():
    page = _src("director", "director-panel.html")
    for token, value in (("__RC_API_BASE__", ""), ("__RC_VERSION__", "dev"),
                         ("<!--__EVENT_INFO__-->", _src("console", "event-info.html"))):
        page = page.replace(token, value)
    return page


def t_disconnect_event_controls_fit_a_phone():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the event rows are measured with visual acceptance)")
        return
    events = [{"id": f"e{i}", "entry": f"Kestrel Sim Racing #{i}", "driver": "Driver 12-1", "state": "suspected",
               "last_packet": 1_800_000_000 + i} for i in range(3)]
    race = {"state": "racing", "mode": "race", "entries": [], "classes": [], "red_flag": None}

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path in ("rc", "panel"):
            return route.fulfill(body=_desk_page() if path == "rc" else _panel_page(), content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        path = path.removeprefix("race-control/")
        if path == "drivers/race/recording":
            return route.fulfill(body=json.dumps({"running": True, "started_at": 1_800_000_000, "started_by": "x",
                                                  "events": events}), content_type="application/json")
        if path == "drivers/race":
            return route.fulfill(body=json.dumps(race), content_type="application/json")
        return route.fulfill(body="{}", content_type="application/json")
    got = {}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
          for page, area in (("rc", '#crewTabs button[data-id="race"]'), ("panel", '.navbtn[data-area="race"]')):
            tab = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
            tab.route("http://desk.test/**", serve)
            tab.goto("http://desk.test/" + page)
            tab.click(area)
            tab.locator('.dd button:has-text("Confirm DC")').first.wait_for()
            got[page] = tab.evaluate("""() => [...document.querySelectorAll('.dd tbody button, .dd tbody select')]
              .filter(e => e.offsetParent && e.closest('tr').querySelector('button'))
              .filter(e => /Confirm DC|Dismiss|Show standings|before/.test(e.textContent))
              .map(e => { const r = e.getBoundingClientRect(), c = e.closest('.tbl').getBoundingClientRect();
                          return [e.textContent.slice(0, 14), Math.round(r.left), Math.round(r.right),
                                  Math.round(r.height), Math.round(c.left), Math.round(c.right)]; })""")
            tab.close()
        finally:
            browser.close()
    for page, rows in got.items():
        assert len(rows) == 12, f"{page}: each event shows Confirm DC, Dismiss, the offset and Show standings: {rows}"
        clipped = [g for g in rows if g[1] < g[4] or g[2] > g[5] or g[2] > 390]
        assert not clipped, f"{page}: no event control sticks out of its table on a 390 px phone: {clipped}"
        narrow = [g for g in rows if g[0].startswith(("Confirm DC", "5 s before")) and g[1] - g[4] > 24
                  or g[0].startswith("Show standings") and g[5] - g[2] > 24]
        assert not narrow, f"{page}: an event's controls span the table's width on a phone: {narrow}"
        small = [g for g in rows if g[3] < 44]
        assert not small, f"{page}: every event control is a 44 px touch target on a phone: {small}"


def _pressure_state():
    """A red flag with a held restart, open countdowns and a full field waiting for approval."""
    names = [f"Kestrel Sim Racing #{i}" for i in range(14)]
    places = [{"entry": n, "distance_m": 6000.0 - 9 * i, "laps": 5, "delay_s": 0.5 * i, "dc": False, "estimated": False}
              for i, n in enumerate(names)]
    rows = [{"kind": "restart", "entry": n, "class": "", "state": "pending", "seconds": 1.5 * i, "left_s": None,
             "prefill": 1.5 * i} for i, n in enumerate(names[:4])]
    entries = [{"entry": n, "laps": 5, "gap_s": 0.5 * i, "status": "racing", "pit_stops": 0} for i, n in enumerate(names)]
    race = {"state": "racing", "mode": "race", "entries": entries, "classes": [], "go": {"rows": rows},
            "hud_messages": ["Formation Lap", "Final Lap"], "hud_message": "",
            "red_flag": {"at": 1.0, "mode": "keep", "crash": 1, "silent_wall": 1_800_000_000},
            "restart": {"crash": 1, "point": 1.0, "point_by": "x", "rev": 2, "open": True, "hold": False, "stint": 1,
                        "next": False, "next_ok": False, "places": places, "end_ok": True, "point_wall": 1_800_000_000}}
    events = [{"id": "f1", "kind": "red_flag", "crash": 1, "entry": None, "state": "suspected",
               "last_packet": 1_800_000_000}]
    requests = [{"conn": f"c{i}", "name": f"Driver {i}-1", "entry": n, "segment": "Stint 1", "status": "pending",
                 "ts": 1_800_000_000 + i, "registered": {"name": f"Driver {i}-1", "entry": n, "segment": "Stint 1"}}
                for i, n in enumerate(names)]
    return {"drivers/race": race, "drivers/race/recording": {"running": True, "started_at": 1_800_000_000,
                                                             "started_by": "x", "events": events},
            "drivers/readiness": {"rows": [], "segments": [], "multi_lobby": True},
            "drivers/requests": {"requests": requests, "entries": names, "segments": ["Stint 1", "Stint 2"],
                                 "multi_lobby": True}}


def t_the_race_control_desk_keeps_what_is_needed_under_pressure_in_view():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the desk under pressure is measured with visual acceptance)")
        return
    state, shot = _pressure_state(), os.environ.get("RACECAST_TEST_SHOTS")

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path == "rc":
            return route.fulfill(body=_desk_page(), content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        return route.fulfill(body=json.dumps(state.get(path.removeprefix("race-control/"), {})),
                             content_type="application/json")
    box = """s => { const e = typeof s === 'string' ? document.querySelector(s) : s; const r = e.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, shown: !!e.offsetParent}; }"""
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
            tab = browser.new_page(viewport={"width": 1440, "height": 900})
            tab.route("http://desk.test/**", serve)
            tab.goto("http://desk.test/rc")
            tab.click('.navbtn[data-area="race"]')
            tab.locator(".ddgo:not([hidden]):not(.min)").wait_for()
            tab.locator('.dd button:has-text("Show standings")').first.wait_for()
            go, work = tab.evaluate(box, ".ddgo"), tab.evaluate(box, "#workspace")
            torn = tab.evaluate("""() => [...document.querySelectorAll('.ddgo tbody tr')].filter(tr =>
              tr.scrollWidth > tr.closest('.ddgo').clientWidth).length""")
            events, order = tab.evaluate(box, ".dd table.ev"), tab.evaluate(box, ".dd .restart")
            standings = tab.evaluate("""() => { const b = [...document.querySelectorAll('.dd button')]
              .find(b => b.textContent === 'Show standings').getBoundingClientRect(); return [b.top, b.bottom]; }""")
            below_ask = tab.evaluate("""() => !!(document.querySelector('#liveCol .ask').compareDocumentPosition(
              document.querySelector('#liveCol button[data-label="Race start"]')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
            pair = [tab.evaluate(box, f'#liveCol button[data-label="{b}"]') for b in ("Race start", "Formation Lap")]
            start_tip = tab.get_attribute('#liveCol button[data-label="Race start"]', "title")
            ev_shots = tab.locator('.area[data-area="race"] .evpart > .tbl').count()   # `full` takes its DC images there
            in_live = tab.locator('#liveCol button[data-label="Race start"]').count()
            if shot:
                tab.screenshot(path=os.path.join(shot, "desk-red-flag.png"))
            tab.click('.navbtn[data-area="drivers"]')
            tab.locator('.dd .req.waiting button:has-text("Approve")').nth(13).wait_for()
            approve = tab.evaluate("""() => [...document.querySelectorAll('.dd .req.waiting button')]
              .filter(b => b.textContent === 'Approve').map(b => b.getBoundingClientRect())
              .map(r => [Math.round(r.top), Math.round(r.right), Math.round(r.bottom)])""")
            cut = tab.evaluate("""() => { const c = document.createElement('canvas').getContext('2d');
              return [...document.querySelectorAll('.dd .req.waiting select')].filter(s => {
                const st = getComputedStyle(s); c.font = st.fontSize + ' ' + st.fontFamily;
                return c.measureText(s.value).width + parseFloat(st.paddingLeft) + 20 > s.clientWidth; }).map(s => s.value); }""")
            if shot:
                tab.screenshot(path=os.path.join(shot, "desk-requests.png"))
            state["drivers/race"].update(red_flag=None, restart=None, go={"rows": []}, start_locked=None)
            tab.click('.navbtn[data-area="race"]')
            tab.locator('#liveCol button[data-label="Race start"]').wait_for()
            start = tab.evaluate(box, '#liveCol button[data-label="Race start"]')
            tab.wait_for_function("() => document.querySelector('.dd .hud-msg button').textContent === 'Formation Lap'")
            tab.wait_for_function("() => !document.querySelector('.dd .evpart').nextSibling")
            if shot:
                tab.screenshot(path=os.path.join(shot, "desk-grid.png"))
            state["drivers/race"].update(start_locked="the race is counting", counting=True)
            tab.locator('#liveCol button[data-label="Race start"]').wait_for(state="hidden")
            tab.close()
        finally:
            browser.close()
    assert go["left"] >= work["right"], f"the GO window lies over the chats, not over the work: {go} {work}"
    assert torn == 0, "its rows fit the narrow window"
    assert pair[0]["top"] == pair[1]["top"] and pair[0]["right"] < pair[1]["left"] and "grid" in start_tip, \
        f"under the red flag Race start and Formation Lap share a line, the note is the tooltip: {pair} {start_tip!r}"
    assert ev_shots == 1, "one events table for the simulation's images"
    assert below_ask, "Race start never pushes the red flag's question out of view"
    assert in_live == 1 and start["shown"] and start["bottom"] <= 900, f"Race start stays in the live column: {start}"
    assert events["bottom"] <= order["top"], "under the red flag the events come before the restart order"
    assert work["top"] <= standings[0] and standings[1] <= 900, f"Show standings is in view: {standings}"
    assert cut == [], f"every request shows its whole entry with the number: {cut}"
    assert len(approve) == 14 and max(a[2] for a in approve) <= 900 and max(a[1] for a in approve) <= work["right"], \
        f"a full field's requests fit one screen: {approve}"


def t_another_desk_area_opens_at_its_top():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the area switch is measured with visual acceptance)")
        return

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path in ("rc", "panel", "cockpit"):
            body = {"rc": _desk_page, "panel": _panel_page, "cockpit": _cockpit_page}[path]()
            return route.fulfill(body=body, content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        return route.fulfill(body="{}", content_type="application/json")
    got = {}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
            for page, first, other in (("rc", "race", "drivers"), ("panel", "schedule", "hud"),
                                       ("cockpit", "timing", "graphics")):
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                tab.route("http://desk.test/**", serve)
                tab.goto("http://desk.test/" + page)
                got[page] = tab.evaluate("""([first, other]) => {
                  const work = document.getElementById('workspace');
                  const go = a => document.querySelector('.navbtn[data-area="' + a + '"]').click();
                  document.querySelectorAll('#workspace .area').forEach(a => {
                    const d = document.createElement('div'); d.style.cssText = 'height:3000px;flex:none'; a.appendChild(d); });
                  go(first); work.scrollTop = 900; const down = work.scrollTop;
                  go(first); const same = work.scrollTop;
                  go(other); return [down, same, work.scrollTop]; }""", [first, other])
                tab.close()
        finally:
            browser.close()
    for page, spots in got.items():
        assert spots == [900, 900, 0], f"{page}: the same area keeps its place, another one opens at its top: {spots}"


def t_the_open_go_window_leaves_every_event_control_reachable():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the GO window is measured with visual acceptance)")
        return
    names = [f"Kestrel Sim Racing #{i}" for i in range(4)]
    events = [{"id": f"e{i}", "entry": n, "driver": "Driver 12-1", "state": "suspected",
               "last_packet": 1_800_000_000 + i} for i, n in enumerate(names)]
    rows = [{"kind": "restart", "entry": n, "class": "", "state": "pending", "seconds": 1.5 * i, "left_s": None,
             "prefill": 1.5 * i} for i, n in enumerate(names)]
    race = {"state": "racing", "mode": "race", "entries": [], "classes": [], "red_flag": None, "go": {"rows": rows}}

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path in ("rc", "panel"):
            return route.fulfill(body=_desk_page() if path == "rc" else _panel_page(), content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        path = path.removeprefix("race-control/")
        body = {"drivers/race": race, "drivers/race/recording": {
            "running": True, "started_at": 1_800_000_000, "started_by": "x", "events": events}}.get(path, {})
        return route.fulfill(body=json.dumps(body), content_type="application/json")
    got = {}
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
            for page, area in (("rc", '.navbtn[data-area="race"]'), ("panel", '.navbtn[data-area="race"]')):
                tab = browser.new_page(viewport={"width": 1440, "height": 900})
                tab.route("http://desk.test/**", serve)
                tab.goto("http://desk.test/" + page)
                tab.click(area)
                tab.locator(".ddgo:not([hidden]):not(.min)").wait_for()
                tab.locator('.dd button:has-text("Confirm DC")').first.wait_for()
                got[page] = tab.evaluate("""() => {
                  const work = document.getElementById('workspace'), box = document.querySelector('.ddgo');
                  const pad = () => parseFloat(getComputedStyle(work).paddingBottom);
                  const over = (a, b) => { const p = a.getBoundingClientRect(), q = b.getBoundingClientRect();
                    return p.left < q.right - 1 && q.left < p.right - 1 && p.top < q.bottom - 1 && q.top < p.bottom - 1; };
                  work.scrollTop = work.scrollHeight;
                  const covered = [...document.querySelectorAll('#workspace .dd tbody button')]
                    .filter(e => e.offsetParent && e.textContent === 'Show standings')
                    .filter(e => over(e, box)).length;
                  const torn = [...box.querySelectorAll('tbody tr')].filter(tr => {
                    const t = tr.querySelector('td.t');
                    return [...tr.querySelectorAll('td.act button, td.act input')].some(e => e.offsetParent && over(e, t)); }).length;
                  const open = pad();
                  box.querySelector('.gohead button').click();
                  return {rows: box.querySelectorAll('tbody tr').length, covered, torn, open, min: pad(),
                          beside: box.getBoundingClientRect().left >= work.getBoundingClientRect().right}; }""")
                shot = os.environ.get("RACECAST_TEST_SHOTS")
                if shot:
                    tab.screenshot(path=os.path.join(shot, f"go-{page}-min.png"))
                    tab.click(".ddgo .gohead button")
                    tab.screenshot(path=os.path.join(shot, f"go-{page}.png"))
                tab.close()
        finally:
            browser.close()
    for page, g in got.items():
        assert g["rows"] == 4, (page, g)
        assert g["covered"] == 0, f"{page}: scrolled to the end, no Show standings sits under the GO window: {g}"
        assert g["torn"] == 0, f"{page}: a waiting row keeps its time clear of its buttons: {g}"
        assert g["beside"] and g["open"] < 60, f"{page}: over the chats the window takes no room from the work: {g}"


def t_the_desk_reports_the_driver_telemetry_switch():
    got = _js_fn(os.path.join(ROOT, "src", "console", "driver-desk.js"), "deskState,requestRows,crashHeld",
                 "[deskState({driver_telemetry: false}).telemetry, deskState({driver_telemetry: true}).telemetry,"
                 " deskState({}).telemetry]")
    if got is None:
        return
    assert got == [False, True, True], f"the pages read the switch from the desk's race poll: {got}"


def t_the_cockpit_without_driver_telemetry_opens_on_my_stint():
    got = _js_fn(os.path.join(ROOT, "src", "cockpit", "cockpit.html"), "followTelemetry",
                 "(function () { followTelemetry(false); var off = [shown.slice(), btn.style.display];"
                 " followTelemetry(true); return [off, shown, btn.style.display]; })()",
                 prelude="var deskArea = 'timing', shown = [], btn = {style: {display: ''}};"
                         "var SOLO = false, TELEMETRY = true;"
                         "var document = {querySelectorAll: function () { return [btn]; }};"
                         "function showArea(n) { shown.push(n); deskArea = n; }\n")
    if got is None:
        return
    assert got == [[["stint"], "none"], ["stint"], ""], f"no Timing area, My stint instead: {got}"


def t_race_control_without_driver_telemetry_keeps_off_the_driver_areas():
    path = os.path.join(ROOT, "src", "racecontrol", "race-control.html")
    got = _js_fn(path, "followTelemetry,followMode", """(function () {
      followTelemetry(false); var off = [shown.slice(), btns.map(function (b) { return b.style.display; })];
      followMode("qualifying");
      followTelemetry(true);
      return [off, shown, btns.map(function (b) { return b.style.display; })];
    })()""", prelude="var lastMode = null, deskArea = 'drivers', shown = [], storedArea = false;"
                     "var btns = ['race', 'graphics'].map(function (a) { return {dataset: {area: a}, style: {display: ''}}; });"
                     "var document = {querySelectorAll: function () { return btns; }};"
                     "function phoneTab() { return null; }"
                     "function editing() { return false; }"
                     "function showArea(n) { shown.push(n); deskArea = n; }"
                     "var TELE_AREAS = ['race', 'drivers', 'corrections', 'qualifying', 'dashboard', 'setup'];"
                     "var telemetryOn = true;\n")
    if got is None:
        return
    assert got == [[["graphics"], ["none", ""]], ["graphics"], ["", ""]], \
        f"off hides the driver areas, leaves them and a qualifying session opens none: {got}"


def t_qualifying_preselects_its_area_on_a_switch_only():
    path = os.path.join(ROOT, "src", "racecontrol", "race-control.html")
    got = _js_fn(path, "followMode", """(function () {
      var modes = ["qualifying", "qualifying", "race", "qualifying", "race", "qualifying", "race", "qualifying"];
      modes.forEach(function (m, i) {
        typing = i === 5;
        if (i === 6) deskArea = "note";
        followMode(m);
      });
      return {shown: shown, area: deskArea};
    })()""", prelude="var telemetryOn = true, lastMode = null, deskArea = 'race', shown = [], typing = false, storedArea = true;"
                     "function phoneTab() { return null; }"
                     "function editing() { return typing; }"
                     "function showArea(n) { shown.push(n); deskArea = n; }\n")
    if got is None:
        return
    first = [_js_fn(path, "followMode", "(function () { followMode('qualifying'); return shown; })()",
                    prelude=f"var telemetryOn = true, lastMode = null, deskArea = 'race', shown = [], storedArea = {stored};"
                            "function phoneTab() { return null; }"
                            "function editing() { return false; }"
                            "function showArea(n) { shown.push(n); deskArea = n; }\n")
             for stored in ("false", "true")]
    assert first == [["qualifying"], []], \
        f"a first load in qualifying opens Qualifying unless the browser kept an area: {first}"
    assert got == {"shown": ["qualifying", "race", "qualifying"], "area": "qualifying"}, \
        "the first poll keeps the stored area, typing holds the switch, back to Race only from " \
        f"Qualifying: {got}"
    assert "a.matches('input, select, textarea')" in _src("racecontrol", "race-control.html") and \
        "document.querySelector('dialog[open]')" in _src("racecontrol", "race-control.html")


def _frame_scripts(n=2):
    """The crew frame's first `n` inline scripts: the tab bar, then the desk areas."""
    frame, out, at = _src("console", "crew-frame.html"), [], 0
    for _ in range(n):
        at = frame.index("<script>", at) + 8
        out.append(frame[at:frame.index("</script>", at)])
    return "\n".join(out)


def _desk_tabs_run(phone, saved, body):
    """Runs the crew frame's tab bar and areas and the desk's mode code under node with a stub DOM."""
    path = os.path.join(ROOT, "src", "racecontrol", "race-control.html")
    page = _src("racecontrol", "race-control.html")
    tabs = re.search(r"data-tabs='([^']*)'", page).group(1)
    areas = json.dumps(re.findall(r'class="navbtn" data-area="([a-z]+)"', page))
    dom = r"""
var stored = %s, writes = [], buttons = [], areaEls = [], navBtns = [], scrolled = 0;
function el(extra) {
  var e = {attrs: {}, cls: {}, handlers: {}, offsetParent: null, textContent: "",
           setAttribute: function (k, v) { this.attrs[k] = String(v); },
           getAttribute: function (k) { return k in this.attrs ? this.attrs[k] : null; },
           addEventListener: function (t, f) { this.handlers[t] = f; },
           scrollIntoView: function () {},
           classList: {toggle: function (c, on) { e.cls[c] = !!on; }, add: function (c) { e.cls[c] = true; },
                       contains: function (c) { return !!e.cls[c]; }}};
  return Object.assign(e, extra || {});
}
var nav = el({appendChild: function (b) { buttons.push(b); },
              querySelectorAll: function () { return buttons; }});
nav.attrs["data-tabs"] = %s;
AREAS_.forEach(function (a) {
  areaEls.push(el({dataset: {area: a}}));
  navBtns.push(el({dataset: {area: a}, querySelector: function () { return {firstChild: {textContent: a}}; }}));
});
var areaNav = el({querySelectorAll: function () { return navBtns; }});
var body = el();
var document = {
  body: body, activeElement: null,
  getElementById: function (id) { return id === "crewTabs" ? nav : id === "areaNav" ? areaNav : null; },
  createElement: function () { return el(); },
  querySelectorAll: function (sel) { return sel === ".area" ? areaEls : sel === ".navbtn" ? navBtns : []; },
  querySelector: function (sel) {
    var m = /data-id="([a-z]+)"/.exec(sel);
    if (m) return buttons.filter(function (b) { return b.attrs["data-id"] === m[1]; })[0] || null;
    if (sel.indexOf('aria-selected="true"') >= 0)
      return buttons.filter(function (b) { return b.attrs["aria-selected"] === "true"; })[0] || null;
    return null;
  }
};
var window = globalThis;
window.matchMedia = function () { return {matches: %s}; };
window.scrollTo = function () { scrolled++; };
var location = {pathname: "/console/race-control"};
var localStorage = {getItem: function (k) { return stored; },
                    setItem: function (k, v) { writes.push(v); stored = v; }};
function tap(id) { buttons.filter(function (b) { return b.attrs["data-id"] === id; })[0].handlers.click(); }
function tab() { var b = document.querySelector('#crewTabs button[aria-selected="true"]'); return b && b.attrs["data-id"]; }
function area() { return areaEls.filter(function (a) { return a.cls.active; }).map(function (a) { return a.dataset.area; }).join(); }
""" % (json.dumps(saved), json.dumps(tabs), "true" if phone else "false")
    funcs = "\n".join(tower._function(path, n) for n in ("editing", "phoneTab", "followMode"))
    return tower._run("var AREAS_ = " + areas + ";" + dom + funcs + "\nlet lastMode = null, telemetryOn = true;\n" + _frame_scripts()
                      + "\n;console.log(JSON.stringify((function () {" + body + "})()));")


def t_a_phone_on_live_or_chat_never_leaves_it_by_itself():
    step = "followMode(m); return [tab(), area(), writes.slice()];"
    got = _desk_tabs_run(True, "live", """
      var out = [[tab(), writes.slice()]];
      ["qualifying", "race"].forEach(function (m) { out.push((function () { """ + step + """ })()); });
      return out;""")
    if got is None:
        return
    assert got == [["live", []], ["live", "race", []], ["live", "race", []]], \
        f"a phone kept on Live stays there when qualifying starts and ends, and stores nothing: {got}"
    back = _desk_tabs_run(True, None, """
      followMode("race"); followMode("qualifying"); tap("qualifying"); tap("chat");
      followMode("race");
      return [tab(), writes];""")
    assert back == ["chat", ["qualifying", "chat"]], \
        f"after Quali the phone stays on Chat when the race resumes, only taps are stored: {back}"


def t_an_automatic_area_is_shown_but_never_stored():
    got = _desk_tabs_run(False, None, """
      var out = [writes.slice()];
      followMode("qualifying"); out.push([area(), writes.slice()]);
      followMode("race"); out.push([area(), writes.slice()]);
      showArea("drivers"); out.push([area(), writes.slice()]);
      return out;""")
    if got is None:
        return
    assert got == [[], ["qualifying", []], ["race", []], ["drivers", ["drivers"]]], \
        f"a first load in qualifying opens it and the race brings Race back, storing neither; a click stores: {got}"


def t_the_phone_tab_bar_marks_the_running_qualifying():
    path = os.path.join(ROOT, "src", "racecontrol", "race-control.html")
    quiet = re.findall(r'data-area="([a-z]+)"[^>]*data-ok-quiet', _src("racecontrol", "race-control.html"))
    got = _js_fn(path, "deskDots", """(function () {
      deskDots({waiting: 0, events: 0, mode: "qualifying", dashboard: false, stale: false, gaps: false});
      var on = {};
      Object.keys(tabs).forEach(function (k) { on[k] = Object.keys(tabs[k].cls).filter(function (c) { return tabs[k].cls[c]; }); });
      return on;
    })()""", prelude="""var tabs = {};
function stub(area) { var cls = {}; return {cls: cls, textContent: "", firstChild: {textContent: "X"}, className: "",
  setAttribute: function () {}, querySelector: function () { return this; },
  hasAttribute: function (k) { return k === "data-ok-quiet" && QUIET.indexOf(area) >= 0; },
  classList: {toggle: function (c, v) { cls[c] = !!v; }}}; }
var document = {querySelector: function (sel) {
  var m = /data-(area|id)="([a-z]+)"/.exec(sel);
  if (m[1] === "area") return stub(m[2]);
  return tabs[m[2]] || (tabs[m[2]] = stub());
}};
function followTelemetry() {}
var QUIET = """ + json.dumps(quiet) + ";\n" + tower._function(os.path.join(ROOT, "src", "console", "crew-frame.html"),
                                                       "setDot") + "\n")
    if got is None:
        return
    assert got["qualifying"] == ["dot-ok"], f"the Quali tab carries the session's dot on a phone: {got}"
    assert got["trouble"] == [] and got["drivers"] == [], f"no dot where nothing is going on: {got}"


def t_a_failed_poll_keeps_the_last_known_mode():
    got = _desk_fn("requestRows,crashHeld,remember,deskState", """(function () {
      var seen = {race: null, rec: null, reqs: null}, modes = [];
      [{mode: "qualifying"}, null, {mode: "qualifying"}].forEach(function (race) {
        seen = remember(seen, race, null, race ? {requests: [{conn: "a", status: "pending", ts: 1}]} : null);
        modes.push([deskState(seen.race, seen.rec, seen.reqs, !race).mode, deskState(seen.race, seen.rec, seen.reqs).waiting]);
      });
      return modes;
    })()""")
    if got is None:
        return
    assert got == [["qualifying", 1], ["qualifying", 1], ["qualifying", 1]], \
        f"a 502 between two polls neither reads as race mode nor clears the waiting count: {got}"
    js = _src("console", "driver-desk.js")
    assert "seen = remember(seen, r, rec, rq);" in js and "deskState(seen.race, seen.rec, seen.reqs" in js


def t_the_page_hears_of_the_desk_only_after_a_good_answer():
    got = _desk_fn("requestRows,crashHeld,remember,deskState,deskReport", """(function () {
      var seen = {race: null, rec: null, reqs: null}, out = [];
      [null, {mode: "qualifying"}].forEach(function (race) {
        seen = remember(seen, race, null, null);
        var st = deskReport(seen, !race);
        out.push(st && st.mode);
      });
      return out;
    })()""")
    if got is None:
        return
    assert got == [None, "qualifying"], \
        f"a failed first poll reports nothing, so the first good one counts as the first: {got}"
    assert "var report = deskReport(seen, staleNote.hidden === false);" in _src("console", "driver-desk.js")


def t_an_answer_shows_in_the_part_it_was_asked_from():
    js = _src("console", "driver-desk.js")
    assert 'msgs[name] = el("div", {cls: "msg" + (name === "live" ? "" : " part"), role: "status"});' in js, \
        "every part has its own status line"
    act = js[js.index("async function act("):js.index("var armed = arming();")]
    assert "var where = part;" in act and "say(done || \"\", false, where)" in act, \
        "the answer goes to the part pressed in, even when the person moved on meanwhile"
    assert 'box.addEventListener("pointerdown", function () { part = name; }, true);' in js and \
        'box.addEventListener("focusin", function () { part = name; }, true);' in js
    assert ".dd>.msg.part{position:sticky;top:0" in js, "a long part keeps its line in view"


def t_a_first_poll_that_answers_while_the_desk_loads_finds_the_frame():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("  (Playwright unavailable; the desk's load order is measured with visual acceptance)")
        return
    page = _src("racecontrol", "race-control.html")
    i = page.index("</script>", page.index('pgmAudioInit("/cockpit/program-audio");')) + len("</script>")
    slow = tower.SlowScript()
    page = page[:i] + f'<script src="{slow.url}"></script>' + page[i:]
    for token, value in (("__RC_API_BASE__", ""), ("__RC_VERSION__", "dev"),
                         ("<!--__CREW_FRAME__-->", _src("console", "crew-frame.html")),
                         ("<!--__EVENT_INFO__-->", _src("console", "event-info.html"))):
        page = page.replace(token, value)

    def serve(route):
        path = route.request.url.split("://", 1)[1].split("/", 1)[1].split("?", 1)[0]
        if path == "slow.js":
            return route.continue_()
        if path == "rc":
            return route.fulfill(body=page, content_type="text/html")
        if path == "driver-desk.js":
            return route.fulfill(body=_src("console", "driver-desk.js"), content_type="application/javascript")
        if path == "race-control/data":
            return route.fulfill(body=json.dumps({"mode": "qualifying", "schedule": []}), content_type="application/json")
        if path == "race-control/drivers/readiness":
            return route.fulfill(body='{"rows": []}', content_type="application/json")
        return route.fulfill(body="{}", content_type="application/json")
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Exception as exc:  # noqa: BLE001  no browser binary on this machine
            print(f"  (no Chromium: {type(exc).__name__})")
            return
        try:
            tab = browser.new_page(viewport={"width": 1440, "height": 900})
            errors = []
            tab.on("pageerror", lambda e: errors.append(str(e) + " " + (e.stack or "")[:300]))
            tab.route(slow.base + "/**", serve)
            tab.goto(slow.base + "/rc", wait_until="load")
            tab.wait_for_timeout(1000)
            area = tab.evaluate("[...document.querySelectorAll('.area.active')].map(a => a.dataset.area)")
        finally:
            browser.close()
            slow.close()
    assert errors == [] and area == ["qualifying"], \
        f"a first poll answered before the page finished loading still opens Qualifying: {errors} {area}"


def t_an_armed_go_button_reads_like_every_armed_button():
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        js = fh.read()
    go, armed = js.index(".dd button.go{"), js.index(".dd button.go.armed{")
    assert armed > go and "color:#fff" in js[armed:js.index("}", armed)], \
        "an armed green button turns white on red like the other armed buttons"


def t_the_safety_car_and_vsc_buttons_say_what_one_click_does():
    sc = {"since": 1.0, "by": "race_control:dave", "kind": "sc", "shown": ["chip"]}
    vsc = dict(sc, kind="vsc")
    calls = [("null", "sc"), ("null", "vsc"), (json.dumps(sc), "sc"), (json.dumps(sc), "vsc"),
             (json.dumps(vsc), "sc"), (json.dumps({"by": "x"}), "sc")]
    got = _desk_fn("safetyCarView", "[" + ",".join(f"safetyCarView({a}, {json.dumps(k)})" for a, k in calls) + "]")
    if got is None:
        return
    assert got[0] == {"label": "SAFETY CAR", "on": False, "title": "Send the Safety Car out"}, got[0]
    assert got[1] == {"label": "VSC", "on": False, "title": "Send the VSC out"}, got[1]
    assert got[2] == {"label": "SAFETY CAR IN", "on": True, "title": "Safety Car out, sent by race_control:dave"}, got[2]
    assert got[3] == {"label": "VSC", "on": False, "title": "Send the VSC out, it replaces the Safety Car"}, got[3]
    assert got[4]["label"] == "SAFETY CAR" and not got[4]["on"], got[4]
    assert got[5]["on"] is True, "a state without a kind is the Safety Car"
    src = _src("console", "driver-desk.js")
    tele = src[src.index("// Without driver telemetry (#1572)"):]
    assert "safetyCar" not in tele[:tele.index("});")] and "vsc" not in tele[:tele.index("});")], \
        "SAFETY CAR and VSC stay on a desk without telemetry"
    assert '"/drivers/race/safety-car", {on: on, kind: kind}' in src, "one click sends the opposite of what the desk shows"


HINT = "no Safety Car in the Sheet's Configuration Flag column"


def t_a_safety_car_press_says_what_went_on_air_and_what_did_not():
    sc = lambda shown, kind="sc": {"since": 1.0, "by": "x", "kind": kind, "shown": shown}
    cases = [({"race": {"safety_car": sc(["chip"])}, "problems": []}, True, "sc"),
             ({"race": {"safety_car": sc(["graphic", "chip"], "vsc")}, "problems": []}, True, "vsc"),
             ({"race": {"safety_car": sc([])}, "problems": []}, True, "sc"),
             ({"race": {"safety_car": sc([])}, "problems": [], "hints": [HINT]}, True, "sc"),
             ({"race": {"safety_car": None}, "problems": []}, False, "vsc"),
             ({"race": {"safety_car": sc(["graphic"], "vsc")}, "problems": ["no VSC word"]}, True, "vsc"),
             ({"race": {"safety_car": None}, "problems": ["push failed"]}, False, "sc"),
             ({"race": {"safety_car": sc(["graphic"])}, "problems": [], "hints": [HINT]}, True, "sc")]
    got = _desk_fn("safetyCarNote", "[" + ",".join(
        f"safetyCarNote({json.dumps(d)}, {json.dumps(on)}, {json.dumps(k)})" for d, on, k in cases) + "]")
    if got is None:
        return
    assert got[0] == {"text": "Safety Car out: HUD flag", "error": False}, got[0]
    assert got[1] == {"text": "VSC out: flag graphic and HUD flag", "error": False}, got[1]
    assert got[2] == {"text": "Safety Car out: recorded, nothing on air by the league's choice", "error": False}, got[2]
    assert got[3] == {"text": "Safety Car out: recorded; " + HINT, "error": False}, \
        f"a word the Sheet lacks is a hint: {got[3]}"
    assert got[7] == {"text": "Safety Car out: flag graphic; " + HINT, "error": False}, got[7]
    assert got[4] == {"text": "VSC in", "error": False}, got[4]
    assert got[6] == {"text": "Safety Car in; green flag: push failed", "error": True}, got[6]
    assert got[5] == {"text": "VSC out: flag graphic; not on air: no VSC word", "error": True}, \
        f"a part that went on air is named next to the one that did not: {got[5]}"


def t_red_flag_and_restart_released_say_when_their_flag_did_not_go_on_air():
    got = _desk_fn("redFlagNote", "[redFlagNote(" + json.dumps(
        {"cover": True, "banner": "ok", "race": {}, "flag": "push failed"}) +
        ", true), redFlagNote(" + json.dumps({"cover": True, "banner": "ok", "race": {}, "flag": "ok"}) +
        ", true), redFlagNote(" + json.dumps({"cover": True, "banner": "ok", "race": {}, "flag": "ok",
                                              "flag_hint": "no Red Flag in the Sheet"}) + ", true)]")
    if got is None:
        return
    assert got[0]["error"] and "flag: push failed" in got[0]["text"], got[0]
    assert got[2] == {"text": "RED FLAG: banner, cover and race held; no Red Flag in the Sheet", "error": False}, \
        f"a word the Sheet lacks never reads as a failed red flag: {got[2]}"
    assert got[1] == {"text": "RED FLAG: banner, cover and race held", "error": False}, got[1]
    rel = _desk_fn("releaseNote", "[releaseNote(" + json.dumps({"cover": True, "banner": "ok", "flag": "push failed"}) + ")]")
    assert rel[0] == {"text": "Restart released; green flag: push failed", "error": True}, rel[0]

def t_both_desks_red_flag_presses_say_held_asked_or_refused():
    ask = {"crash_question": {"crash": 2}}
    cases = [({"race": {}}, False), ({"race": ask}, False),
             ({"cover": True, "banner": "ok", "race": {}}, True),
             ({"cover": True, "banner": "ok", "race": ask}, True),
             ({"cover": False, "note": "cover not changed", "banner": "ok", "race": ask}, True),
             ({"cover": False, "note": "cover not changed", "banner": "ok", "race": {}}, True),
             ({"cover": True, "banner": "ok", "race": None, "race_error": "it waits for the line"}, True)]
    got = _desk_fn("redFlagNote", "[" + ",".join(f"redFlagNote({json.dumps(d)}, {json.dumps(f)})" for d, f in cases) + "]")
    if got is None:
        return
    ask_note = "Answer below: new crash or same restart again"
    assert got[0] == {"text": "Race held for a red flag", "error": False}, got[0]
    assert got[1] == {"text": ask_note, "error": False}, f"the panel desk's Hold race points to the question: {got[1]}"
    assert got[2] == {"text": "RED FLAG: banner, cover and race held", "error": False}, got[2]
    assert got[3] == {"text": "RED FLAG: banner and cover up. " + ask_note, "error": False}, \
        f"Race Control's press after the restart began holds nothing yet: {got[3]}"
    assert got[4] == {"text": "RED FLAG: cover: cover not changed. " + ask_note, "error": True}, got[4]
    assert got[5] == {"text": "RED FLAG: cover: cover not changed; race held", "error": True}, got[5]
    assert got[6] == {"text": "RED FLAG: race not held: it waits for the line", "error": True}, \
        f"a refused hold says why and never claims the race held: {got[6]}"
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        src = fh.read()
    assert src.count("redFlagNote(d, false)") == 1 and src.count("redFlagNote(d, true)") == 1, \
        "both press sites say what the helper says"


def t_the_phone_tab_bar_marks_an_open_crash_question_on_live():
    path = os.path.join(ROOT, "src", "racecontrol", "race-control.html")
    assert '<button class="navbtn" data-area="live"' not in _src("racecontrol", "race-control.html"), \
        "Live is a phone tab only, without a navigation button"
    got = _js_fn(path, "deskDots", """(function () {
      var out = [];
      [true, false].forEach(function (q) {
        deskDots({waiting: 0, events: 0, mode: "race", dashboard: false, stale: false, gaps: false, question: q});
        out.push(Object.keys(tabs.live.cls).filter(function (c) { return tabs.live.cls[c]; }));
      });
      return out;
    })()""", prelude="""var tabs = {};
function stub() { var cls = {}; return {cls: cls, textContent: "", firstChild: {textContent: "X"}, className: "",
  setAttribute: function () {}, querySelector: function () { return this; }, hasAttribute: function () { return false; },
  classList: {toggle: function (c, v) { cls[c] = !!v; }}}; }
var document = {querySelector: function (sel) {
  var m = /data-(area|id)="([a-z]+)"/.exec(sel);
  if (m[1] === "area") return m[2] === "live" ? null : stub();
  return tabs[m[2]] || (tabs[m[2]] = stub());
}};
function followTelemetry() {}
""" + tower._function(os.path.join(ROOT, "src", "console", "crew-frame.html"), "setDot") + "\n")
    if got is None:
        return
    assert got == [["dot-alarm"], []], f"the Live tab, where the question sits, carries an alarm dot until the answer: {got}"


def t_a_clicked_button_never_freezes_the_senders_or_a_sets_cell():
    got = _js_fn(os.path.join(ROOT, "src", "console", "driver-desk.js"), "editing", """(function () {
      var inside = true;
      var box = {contains: function () { return inside; }};
      var out = [];
      [["BUTTON", true], ["SELECT", true], ["INPUT", true], ["SELECT", false]].forEach(function (c) {
        document.activeElement = {tagName: c[0]}; inside = c[1]; out.push(editing(box));
      });
      document.activeElement = null; out.push(editing(box));
      return out;
    })()""", prelude="var document = {activeElement: null};\n")
    if got is None:
        return
    assert got == [False, True, True, False, False], \
        f"only an open select or a typed input holds a part, a focused button never does: {got}"
    src = _src("console", "driver-desk.js")
    senders = src[src.index("function renderSenders("):src.index("function markStale(")]
    sets = src[src.index("function fillSets("):src.index("function tyreRow(")]
    for name, fn, box in (("senders", senders, "sendBody"), ("Sets cell", sets, "t.sets")):
        assert "contains(document.activeElement)" not in fn and f"editing({box})" in fn, \
            f"the {name} hold only for a select or an input: {fn}"
    assert "key === sendKey" in senders, "an unchanged senders table is not rebuilt under the pointer"
    pending = src[src.index("function pendingControls("):src.index("function fillSets(")]
    assert "name.blur()" in pending, "a named set's compound select gives up the focus so its Sets cell updates"


def t_the_desk_polls_one_round_at_a_time_and_renders_the_state_after_an_action():
    desk = os.path.join(ROOT, "src", "console", "driver-desk.js")
    got = tower._run("var console_ = console;\n" + tower._function(desk, "serial") + """
;(async function () {
  var rounds = [], gates = [];
  var refresh = serial(function () {
    var n = gates.length;
    rounds.push("start " + n);
    return new Promise(function (ok) { gates.push(function () { rounds.push("render " + n); ok(); }); });
  });
  refresh();                 // the 2 s tick
  refresh(); refresh();      // two actions while it runs
  var busy = refresh.busy();
  await new Promise(function (ok) { setTimeout(ok, 0); });
  gates[0]();
  await new Promise(function (ok) { setTimeout(ok, 0); });
  gates[1] && gates[1]();
  await new Promise(function (ok) { setTimeout(ok, 0); });
  var boom = serial(function () { throw new Error("render"); });
  console.error = function () {};
  await boom();
  console_.log(JSON.stringify({rounds: rounds, busy: busy, after: refresh.busy(), boomFree: !boom.busy()}));
})();""")
    if got is None:
        return
    assert got["rounds"] == ["start 0", "render 0", "start 1", "render 1"], \
        f"calls during a round queue exactly one later round, which renders last: {got}"
    assert got["busy"] and not got["after"], got
    assert got["boomFree"], "a round that throws still frees the poll"
    due = _js_fn(desk, "pollDue", "[pollDue(false, false, 1), pollDue(true, false, 3), pollDue(false, true, 1),"
                 " pollDue(false, true, 3)]")
    assert due == [True, False, False, True], f"a tick skips while a round runs and polls every 6 s once stale: {due}"
    src = _src("console", "driver-desk.js")
    call = src[src.index("async function call("):src.index("async function act(")]
    assert "new AbortController()" in call and "POLL_TIMEOUT_MS" in call and "clearTimeout(" in call, \
        f"a stalled poll is given up: {call}"
    assert "body === undefined ? new AbortController()" in call, "only a GET poll is aborted, never an action"
    cut = call.find("if (abort && abort.signal.aborted) throw")
    assert cut > call.index("r.json()"), \
        "a poll aborted during its body read is a failed poll, not an empty answer"
    assert "var POLL_TIMEOUT_MS = 4000;" in src
    assert "var refresh = serial(poll);" in src and "setInterval(refresh, 2000)" not in src and \
        "pollDue(refresh.busy(), state.fails >= STALE_POLLS, ++ticks)" in src, "the 2 s tick goes through the guard"


def t_restart_released_says_when_the_cover_or_banner_stayed():
    cases = [{"cover": True, "note": None, "banner": "ok"},
             {"cover": False, "note": "not raised from this desk", "banner": "not raised here"},
             {"cover": False, "note": "cover not changed", "banner": "ok"},
             {"cover": True, "note": None, "banner": "no Setup tab control"},
             None]
    got = _desk_fn("releaseNote", "[" + ",".join("releaseNote(" + json.dumps(c) + ")" for c in cases) + "]")
    if got is None:
        return
    assert got[0] == {"text": "Restart released", "error": False}, got[0]
    assert got[1] == {"text": "Restart released; cover: not raised from this desk, left as it is", "error": False}, \
        f"a cover this desk did not raise is named, not an error: {got[1]}"
    assert got[2] == {"text": "Restart released; cover: cover not changed", "error": True}, got[2]
    assert got[3] == {"text": "Restart released; banner: no Setup tab control", "error": True}, got[3]
    assert got[4]["error"] and got[4]["text"].startswith("Restart released; cover and banner"), got[4]
    src = _src("console", "driver-desk.js")
    rel = src[src.index('var release = button("Restart released"'):src.index("var endCrash")]
    assert 'call("/red-flag", {on: false}, true)' in rel and "releaseNote(await lower)" in rel, \
        f"the desk waits for the cover's answer before it says the restart is released: {rel}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
