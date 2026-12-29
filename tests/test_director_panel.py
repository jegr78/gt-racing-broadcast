#!/usr/bin/env python3
"""Stdlib structural checks for the Director Panel frame.
Run: python3 tests/test_director_panel.py

Most tests assert markup and presence-of-code anchors over the served HTML string; a
few run single page functions under node when it is installed. Runtime behavior is
verified in the render pass.

The panel is a fixed frame (#728): topic navigation, the live column, one workspace
area at a time and the chat rail. These tests guard that structure and that no
control of the old page was dropped."""
import json
import os
import re
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PANEL = os.path.join(ROOT, "src", "director", "director-panel.html")


def _html():
    with open(PANEL, encoding="utf-8") as fh:
        return fh.read()


def _order(html, *needles):
    """Assert each needle appears, in strictly increasing position."""
    last = -1
    for n in needles:
        i = html.find(n)
        assert i != -1, f"missing: {n}"
        assert i > last, f"out of order: {n} (at {i}) not after previous (at {last})"
        last = i



def t_the_panel_loads_nothing_from_another_host():
    h = _html()
    loads = re.findall(r'<link[^>]+href="(https?://[^"]+)"|<script[^>]+src="(https?://[^"]+)"|@import[^;]*?(https?://\S+)', h)
    assert not loads, f"the panel loads only from the relay: {loads}"
    assert "<!--__RC_PANEL_FONTS__-->" in h, "the relay puts the vendored fonts here"
    fonts = os.path.join(ROOT, "src", "director", "fonts")
    for family in ("IBMPlexMono", "SairaCondensed"):
        assert os.path.isfile(os.path.join(fonts, f"OFL-{family}.txt")), f"{family} ships with its licence"


def t_a_lost_feed_in_solo_is_not_told_to_cut_to_the_other_feed():
    html = _html()
    assert html.count("cut to the other feed/Standby") == 1, "one place words the advice"
    fn = html[html.index("function feedDownAdvice"):]
    fn = fn[:fn.index("\n}") + 2]
    assert 'classList.contains("solo")' in fn and '"RELOAD it"' in fn, "solo has no other feed to cut to"


def t_tabs_removed():
    # The PROGRAM/SETUP tab shell is gone; there is one content area.
    h = _html()
    assert h.count('role="tablist"') == 1 and 'id="deskTabs" role="tablist"' in h, \
        "only the Race area's desk parts are tabs"
    assert 'id="tabProgram"' not in h and 'id="tabSetup"' not in h
    assert 'id="tabBtnProgram"' not in h and 'id="tabBtnSetup"' not in h
    assert "function setTab(" not in h, "tab-switch JS must be gone"
    assert "TAB_PANELS" not in h and "TAB_BTNS" not in h
    assert 'id="setupBadge"' not in h, "the SETUP tab badge is gone with the tabs"





def t_no_control_dropped():
    # Every JS-populated container and static control that existed under the tabs
    # must still be present after the reflow.
    h = _html()
    for cid in ("previewSec", "pgmAudioBar", "pgmBus", "feedsBus", "feedQuality",
                "scnBus", "gfxBus", "gfxPreRaceBus", "gfxGridTopBus", "gfxGridBus",
                "flagGfxBus", "timerBus", "timerInfo", "audio", "txBar", "txDur",
                "obsRefreshBtn", "setupRow", "teamRow", "condRow", "setupInfo",
                "cuePresets", "cueTarget", "cueLevel", "cueText", "cueSend",
                "cueRecent", "cueBackWrap", "urlsBox", "subsBox", "subSec", "log"):
        assert f'id="{cid}"' in h, f"dropped control: #{cid}"
    # per-feed PAUSE toggles and quality tiers survive
    assert h.count('class="k pvtoggle"') == 3
    # both feeds keep their quality tiers; "emergency" also appears in a CSS rule
    assert h.count('data-tier="robust"') >= 2 and h.count('data-tier="emergency"') >= 2



def t_cues_two_column_body():
    # Cues compose and presets sit left, recent and cueback right, inside .cues2.
    h = _html()
    seg = _area(h, "cues")
    assert 'class="cues2"' in seg
    assert seg.count('class="cuescol"') == 2
    _order(seg, 'id="cueTarget"', 'id="cuePresets"', 'id="cueRecent"')


def t_graphics_grouped_into_one_card():
    # Gfx, Pre-Race, Grid and Flag-Gfx are one card with labelled sub-rows.
    h = _html()
    g = h.find('id="gfxBus"')
    end = h.find('</section>', h.find('id="flagGfxBus"'))
    seg = h[h.rfind('<section', 0, g):end]
    assert seg.count('class="grp"') >= 4
    for cid in ("gfxBus", "gfxPreRaceBus", "gfxGridTopBus", "gfxGridBus", "flagGfxBus"):
        assert f'id="{cid}"' in seg, f"#{cid} must live inside the merged Graphics card"




def t_setup_badge_is_safe_noop():
    # updateSetupBadge is kept for its callers, but its #setupBadge target is gone,
    # so it returns early as a safe no-op.
    h = _html()
    assert "function updateSetupBadge(" in h
    assert h.count("updateSetupBadge()") >= 2
    assert 'getElementById("subsCount")' in h
    assert 'getElementById("subSec")' in h


def t_preview_default_shown():
    # A new or unset install shows the preview by default, and an explicit "0" wins.
    h = _html()
    assert 'localStorage.getItem(PV_KEY) || "1"' in h


def t_final_part_confirmation_present():
    h = _html()
    # last-part detection in the modal and the final-confirm copy
    assert "d.index === d.count" in h or "d.index == d.count" in h
    assert "ends the broadcast" in h.lower()
    assert "res.final" in h


def t_mode_drives_section_visibility():
    # relayPoll delegates to applyMode(), which toggles the two mutually exclusive
    # mode regions and flips the single switch label.
    h = _html()
    assert "applyMode(" in h, "relayPoll must delegate mode handling to applyMode"
    assert '$("#raceSched").hidden = qualifying' in h
    assert '$("#qualSched").hidden = !qualifying' in h
    assert "switch → QUALIFYING" in h   # race-mode target
    assert "switch → RACE" in h          # qualifying-mode target


def t_single_merged_schedule_section():
    # The standalone Qualifying <details> is gone; there is one merged block.
    h = _html()
    assert 'id="qualBox"' not in h, "qualBox must be merged into the single #urlsBox block"
    assert h.count('id="urlsBox"') == 1


def t_mode_regions_and_switch_present():
    h = _html()
    assert 'id="raceSched"' in h    # race-only region
    assert 'id="qualSched"' in h    # qualifying-only region
    assert 'id="modeSwitch"' in h   # the single mode switch
    assert 'id="modeChip"' in h     # always-visible mode indicator


def t_pov_editor_shared_across_modes():
    # POV works in both modes, so its editor sits after both mode regions and is
    # never nested inside the race-only or qualifying-only region.
    h = _html()
    assert h.index('id="povUrl"') > h.index('id="schedBody"')   # after race region content
    assert h.index('id="povUrl"') > h.index('id="qualBody"')    # after qualifying region content


def t_old_mode_buttons_removed():
    h = _html()
    assert 'id="qualOn"' not in h
    assert 'id="qualOff"' not in h
    assert 'id="qualModeBadge"' not in h


def t_urls_section_honors_hidden_rule():
    # `details.urls{display:block}` is an author rule that overrides the UA
    # `[hidden]{display:none}`, so without an explicit override, setting
    # `#urlsBox`.hidden in qualifying mode leaves the race schedule editor visible
    # and the qualifying feed shown twice. A [hidden] guard must exist.
    h = _html()
    assert "details.urls[hidden]" in h, \
        "details.urls must honor the hidden attribute (else urlsBox stays shown in qualifying mode)"


def t_qualifying_submission_tag_present():
    h = _html()
    # subRow renders a QUALI tag when the pending entry is a qualifying submission
    assert 'QUALI' in h
    assert 'e.mode === "qualifying"' in h


def _func_body(html, name):
    """The source text of a top-level `function <name>(){ ... }`, sliced from its
    declaration to the next top-level `function ` (or EOF). Enough for presence
    checks inside one function without a JS parser."""
    start = html.find("function " + name + "(")
    assert start != -1, "missing function " + name
    nxt = html.find("\nfunction ", start + 1)
    return html[start: nxt if nxt != -1 else len(html)]


def t_program_preview_self_reschedules_no_wedge():
    # The PROGRAM preview uses the self-rescheduling `new Image()` probe, like the
    # cockpit and race-control `pollProgram`, not a `setInterval` re-assigning one
    # reused `<img>`. With a reused img, a poll that outruns the interval has its
    # pending request aborted by the next `img.src` assignment: the browser fires
    # neither onload nor onerror, so the tile sticks on "Program loading" with no
    # recovery. A fresh probe plus setTimeout after resolve cannot overlap. (#520)
    h = _html()
    assert "setInterval(pvSetProgram" not in h, \
        "program preview must not be driven by setInterval on a reused <img> (wedges on a slow poll)"
    body = _func_body(h, "pvSetProgram")
    assert "new Image()" in body, \
        "pvSetProgram must probe with a fresh new Image() each cycle (never abort a pending reused-img load)"
    assert "setTimeout(pvSetProgram" in body, \
        "pvSetProgram must self-reschedule via setTimeout after onload/onerror (auto-recover)"
    assert "pvHalt()" in _func_body(h, "pvStop") and "clearTimeout" in _func_body(h, "pvHalt"), \
        "pvStop must clearTimeout the program-preview poll handle (no leaked poll after HIDE)"


def t_preview_body_honors_hidden_rule():
    # `.preview .pvbody{display:grid}` is an author rule that beats the UA
    # `[hidden]{display:none}`: without an explicit override HIDE stops the polls
    # but leaves the frozen, dimmed tiles on screen.
    assert ".preview .pvbody[hidden]{display:none}" in _html()


_PV_HARNESS = r"""
const probes = [], timers = [];
class Image { constructor() { probes.push(this); } }
const setTimeout = (fn, ms) => { timers.push(fn); return timers.length; };
const clearTimeout = id => { if (id) timers[id - 1] = null; };
const setInterval = () => 1, clearInterval = () => {};
const el = () => ({hidden: true, textContent: '', classList: {add() {}, remove() {}},
                   querySelector: () => el()});
const nodes = {}; const $ = sel => nodes[sel] || (nodes[sel] = el());
const document = {querySelectorAll: () => []};
const RC_API = p => p, fetch = () => new Promise(() => {});
const PV_FEED_MS = 1000, pvFeedTimers = {}, pvStartFeed = () => {}, pvStopFeed = () => {};
let pvTimer = null, pvLevelTimer = null, pvGen = 0, audioStops = 0;
let pgmAudioStop = () => { audioStops++; };
const live = () => timers.filter(Boolean).length;
"""


def t_preview_hide_drops_an_in_flight_program_probe():
    # A /preview/program screenshot can take ~2 s. HIDE during that request used to
    # leave its onload free to schedule the next poll, so every HIDE/SHOW cycle
    # stacked one more program-poll loop behind a hidden preview.
    html = _html()
    funcs = "".join(_func_src(html, n) + "\n}\n" for n in
                    ("pvSetProgram", "pvHalt", "pvStart", "pvStop", "pvPollLevels"))
    out = _run_js(_PV_HARNESS + funcs + """
pvStart();
const inFlight = probes.at(-1);
pvStop();
inFlight.onload();
const afterHide = live();
pvStart(); pvStart();
probes.at(-1).onload(); probes.at(-2).onload();
console.log([afterHide, live(), $("#pvBody").hidden, audioStops].join(' '));""")
    if out is not None:
        assert out.strip() == "0 1 false 1", \
            f"hidden preview must not poll; repeated SHOW must run one loop; HIDE stops audio: {out!r}"


def t_stint_macro_resolves_the_on_air_feed_on_the_relay():
    # One STINT macro (#729): the relay's /obs/stint picks the on-air feed and sets
    # its visibility, audio and the producer's commentary mic. NEXT decides the feed.
    h = _html()
    endurance = _config_block(h, "CONFIG")
    assert 'label:"STINT A"' not in endurance and 'label:"STINT B"' not in endurance
    m = re.search(r'\{label:"STINT",[^}]*\}', endurance)
    assert m and 'scene:"Stint"' in m.group(0) and 'relayStint:"live"' in m.group(0), m
    assert '"Feed A"' not in m.group(0) and '"Feed B"' not in m.group(0), m.group(0)
    # The air light follows the relay's on-air feed.
    src = _func_src(h, "macroAirSources")
    assert 'const feed = m.relayStint === "live" ? liveFeed : m.relayStint;' in src
    assert "liveFeed = live;" in _func_src(h, "renderLive")
    # A relay-resolved step answers with a note when an input is missing, and that
    # note is logged rather than shown only as a red OBS LED.
    assert "function relayStep(what, path, body){" in h
    assert 'relayStep("stint " + m.relayStint, "stint",' in h
    assert 'relayStep("split (on-air)", "split", {})' in h
    assert "const why = d && (d.note || (!d.ok && d.error));" in h   # a bare error too
    assert 'if (why) log(`${what}: ${why}`, d.ok ? "warn" : "err");' in h
    assert "for (const [sc, src] of macroAirSources(m))" in h
    assert "if (air && req.length){" in h


def t_emergency_feed_switch_lives_in_troubleshoot_with_a_confirm():
    h = _html()
    endurance = _config_block(h, "CONFIG")
    for feed in ("A", "B"):
        m = re.search(r'\{label:"FEED ' + feed + r' ON AIR",[^}]*\}', endurance)
        assert m and 'relayStint:"' + feed + '"' in m.group(0), feed
    assert 'id="emergencyBus"' in _area(h, "fault")
    keys = _block(_func_body(h, "buildControls"), "cfg.emergency.forEach", '$("#emergencyBus").appendChild(b);')
    assert "if (!confirm(" in keys and "return;" in keys, "the manual switch must be confirmed"
    assert "emergency: []," in _config_block(h, "CONFIG_SOLO")


def t_emergency_switch_moves_the_relay_too():
    h = _html()
    endurance = _config_block(h, "CONFIG")
    for feed in ("A", "B"):
        m = re.search(r'\{label:"FEED ' + feed + r' ON AIR",[^}]*\}', endurance)
        assert "take:true" in m.group(0), m.group(0)
    assert "m.take ? {feed: m.relayStint, take: true} : {feed: m.relayStint}" in _func_src(h, "runMacro")
    m = re.search(r'\{label:"STINT",[^}]*\}', endurance)
    assert "take" not in m.group(0), "the STINT macro never moves the relay"


def t_next_step_and_schedule_dot_read_handover_next():
    src = _func_src(_html(), "renderLive")
    assert "const ho = d.handover_next;" in src
    assert "const noLink = !qual && !end && ho && !ho.link;" in src
    assert "if (noLink)\n    setNav(\"schedule\", \"warn\"" in src, "only the next stint warns"
    assert "schedRows[of.index].url" not in src, "no client-side guess about the next link"


def t_solo_shows_the_mode_switch():
    h = _html()
    hidden = h[h.index("body.solo #feedsSec"):h.index("{ display: none !important; }", h.index("body.solo #feedsSec"))]
    assert "#modeSwitch" not in hidden and "#urlsBox > summary" not in hidden, "solo keeps the mode switch"
    assert "#schedLabel" in hidden and "#qualSched" in hidden, "solo hides the schedule label and the qualifying row"
    poll = _func_src(h, "relayPoll")
    assert "applyMode(!!(d.qualifying && d.qualifying.active));" in poll, "solo reads the mode from /status"


def t_solo_preview_tiles_follow_the_template():
    h = _html()
    assert 'const SOLO_TILES = {pov: [["capture", "CAPTURE"], ["webcam", "WEBCAM"]],' in h
    assert 'commentary: [["capture", "CAPTURE"], ["webcam", "WEBCAM"], ["tyres", "TYRES"]]};' in h
    src = _func_src(h, "soloLayout")
    assert "pvStopFeed(t); t.remove();" in src, "solo stops polling the A/B tiles it hides"
    assert "applySolo(solo, d.template);" in h and "soloLayout(template);" in _func_src(h, "applySolo")
    assert 'tile.dataset.src ? "/preview/source/" + tile.dataset.src' in _func_src(h, "pvPollFeed")


_PV_TILE_HARNESS = r"""
const requested = [], PV_BACKOFF_TICKS = 30;
let fail = false;
class Image { set src(u) { requested.push(u.split('?')[0]); fail ? this.onerror() : this.onload(); } }
const RC_API = p => p;
const tile = (feed, src) => {
  const cls = new Set(['loaded']), txt = {textContent: 'Load still'};
  const ph = {cls: new Set(), classList: {add: c => ph.cls.add(c), remove: c => ph.cls.delete(c)},
              querySelector: () => txt};
  const frame = {classList: {add: c => cls.add(c), remove: c => cls.delete(c)},
                 querySelector: sel => sel === 'img' ? {} : ph};
  return {dataset: src ? {feed, src} : {feed}, querySelector: () => frame,
          shown: () => [cls.has('loaded'), ph.cls.has('err'), txt.textContent].join('/')};
};
"""


def _pv_js(html, body):
    return _run_js(_PV_TILE_HARNESS + "let pvIdle = null;\n" + _func_src(html, "pvIdleFeeds") + "\n}\n"
                   + _func_src(html, "pvPollFeed") + "\n}\n" + body)


def t_idle_feed_tiles_request_no_still():
    html = _html()
    poll = _func_src(html, "pvPollFeed")
    assert "if(!pvIdle) return;" in poll and "pvIdle[feed]" in poll \
        and "pvIdle = pvIdleFeeds(d);" in _func_src(html, "relayPoll"), \
        "pvPollFeed asks /status before it asks for a still"
    out = _pv_js(html, """
const feeds = (a, ai, b, bi) => ({A: {state: a, index: ai}, B: {state: b, index: bi}});
const idle = [pvIdleFeeds({feeds: feeds('stopped', 0, 'stopped', 1), pov: {state: 'stopped', shown: false}}),
              pvIdleFeeds({feeds: feeds('stopped', 2, 'stopped', 1), pov: {state: 'stopped', shown: true}}),
              pvIdleFeeds({feeds: feeds('serving', 0, 'serving', 1), pov: {state: 'serving', shown: true}}),
              pvIdleFeeds({solo: true}), pvIdleFeeds({feeds: feeds('serving', 0, 'serving', 1)}),
              pvIdleFeeds({fanout: false, feeds: feeds('stopped', 0, 'stopped', 1), pov: {shown: false}}),
              pvIdleFeeds({fanout: true, feeds: feeds('stopped', 0, 'stopped', 1), pov: {shown: false}}),
              pvIdleFeeds({feeds: feeds('serving', 0, 'connecting', 1)}),
              pvIdleFeeds({fanout: false, feeds: feeds('serving', 0, 'connecting', 1)})];
const a = tile('A'), b = tile('B'), cap = tile('CAPTURE', 'capture');
pvPollFeed(a); pvPollFeed(b); pvPollFeed(cap);
const unknown = requested.splice(0), unknownTile = a.shown();
pvIdle = idle[0];
pvPollFeed(a); pvPollFeed(b); pvPollFeed(tile('POV')); pvPollFeed(cap);
const stopped = requested.splice(0), stoppedTile = b.shown();
pvIdle = idle[2];
pvPollFeed(b); pvPollFeed(tile('POV'));
console.log(JSON.stringify({idle, unknown, unknownTile, stopped, stoppedTile, running: requested}));""")
    if out is not None:
        d = json.loads(out)
        assert d["idle"] == [{"A": False, "B": True, "POV": True}, {"A": True, "B": False, "POV": False},
                             {"A": False, "B": False, "POV": False}, {},
                             {"A": False, "B": False, "POV": True},
                             {"A": False, "POV": True}, {"A": False, "B": True, "POV": True},
                             {"A": False, "B": True, "POV": True}, {"A": False, "POV": True}], \
            f"idle is the off-air feed that does not serve (unknown without fan-out, where the preview pulls on its own) " \
            f"and the POV that is not shown or not configured: {d['idle']}"
        assert d["unknown"] == ["/preview/source/capture"] and d["unknownTile"] == "true/false/Load still", \
            f"before the first /status a feed tile waits untouched: {d['unknown']} {d['unknownTile']}"
        assert d["stopped"] == ["/preview/feed/A", "/preview/source/capture"], \
            f"only the on-air feed and the OBS source tiles ask while everything is stopped: {d['stopped']}"
        assert d["stoppedTile"] == "false/true/Unavailable", \
            f"the skipped tile drops its last still: {d['stoppedTile']}"
        assert d["running"] == ["/preview/feed/B", "/preview/feed/POV"], \
            f"a feed that starts gets its still on the next tick: {d['running']}"


def t_a_feed_status_does_not_describe_backs_off_after_a_failed_load():
    out = _pv_js(_html(), """
pvIdle = {};
const ticks = (t, n) => { const at = []; for (let i = 0; i < n; i++) { pvPollFeed(t); if (requested.splice(0).length) at.push(i); } return at; };
fail = true;
const failing = ticks(tile('POV'), 100);
const pov = tile('POV');
const once = ticks(pov, 3);
fail = false;
const back = ticks(pov, 4);
pvIdle = {B: false};
fail = true;
const described = ticks(tile('B'), 5), source = ticks(tile('CAPTURE', 'capture'), 5);
console.log(JSON.stringify({failing, once, back, described, source}));""")
    if out is not None:
        d = json.loads(out)
        assert d["failing"] == [0, 3, 8, 17, 34, 65, 96], \
            f"each failed load doubles the wait up to PV_BACKOFF_TICKS: {d['failing']}"
        assert d["once"] == [0] and d["back"] == [0, 1, 2, 3], \
            f"a load that works ends the back-off: {d}"
        assert d["described"] == [0, 1, 2, 3, 4] and d["source"] == [0, 1, 2, 3, 4], \
            f"a feed /status describes and an OBS source tile keep the 1 s tick: {d}"


def t_removed_duplicate_keys():
    h = _html()
    for name in ("CONFIG", "CONFIG_SOLO"):
        cfg = _config_block(h, name)
        assert "STBY COVER" not in cfg, f"{name}: RED FLAG toggles the Standby Cover"
    vis = _config_block(h, "CONFIG")
    assert 'label:"FEED A"' not in vis and 'label:"FEED B"' not in vis, "the emergency switch replaces them"


def _macro_scenes(cfg):
    return set(re.findall(r'label:"[^"]+", scene:"([^"]+)"', cfg)) | \
        set(re.findall(r'soloMacro\("[^"]+",\s*"([^"]+)"', cfg))


def t_every_scene_has_a_macro():
    h = _html()
    for name in ("CONFIG", "CONFIG_SOLO"):
        cfg = _config_block(h, name)
        raw = re.findall(r'"([^"]+)"', re.search(r"\n  scenes: \[([^\]]*)\]", cfg).group(1))
        missing = set(raw) - _macro_scenes(cfg)
        assert not missing, f"{name}: scenes reachable only as a raw key: {missing}"


SOLO_AUDIO_TABLE = {   # macro: (unmuted, muted) of Game, Mic and Discord, from the spec
    "PROGRAM": ({"SOLO_GAME", "SOLO_MIC"}, {"SOLO_DISCORD"}),
    "INTERVIEW": ({"SOLO_MIC", "SOLO_DISCORD"}, {"SOLO_GAME"}),
    "STANDBY": ({"SOLO_MIC"}, {"SOLO_GAME", "SOLO_DISCORD"}),
    "INTERMISSION": ({"SOLO_MIC"}, {"SOLO_GAME", "SOLO_DISCORD"}),
    "INTRO": (set(), {"SOLO_GAME", "SOLO_MIC", "SOLO_DISCORD"}),
    "OUTRO": (set(), {"SOLO_GAME", "SOLO_MIC", "SOLO_DISCORD"}),
    "TRAILER": (set(), {"SOLO_GAME", "SOLO_MIC", "SOLO_DISCORD"}),
    "DISCORD": ({"SOLO_MIC", "SOLO_DISCORD"}, {"SOLO_GAME"}),
    "WEBCAM": ({"SOLO_GAME", "SOLO_MIC"}, {"SOLO_DISCORD"}),
    "CAPTURE": ({"SOLO_GAME", "SOLO_MIC"}, {"SOLO_DISCORD"}),
}


def t_solo_macros_follow_the_spec_audio_table():
    solo = _config_block(_html(), "CONFIG_SOLO")
    rows = re.findall(r'soloMacro\("([^"]+)",\s*"[^"]+",\s*\[([^\]]*)\],\s*\[([^\]]*)\]\)', solo)
    got = {label: ({x.strip() for x in on.split(",") if x.strip()},
                   {x.strip() for x in off.split(",") if x.strip()}) for label, on, off in rows}
    assert got == SOLO_AUDIO_TABLE, got


def t_solo_audio_inputs_exist_in_both_solo_collections():
    h = _html()
    names = dict(re.findall(r'(SOLO_GAME|SOLO_MIC|SOLO_DISCORD) = "([^"]+)"', h))
    assert set(names) == {"SOLO_GAME", "SOLO_MIC", "SOLO_DISCORD"}, names
    for filename in ("GT_Racing_Solo_POV.json", "GT_Racing_Solo_Commentary.json"):
        with open(os.path.join(ROOT, "src", "obs", filename), encoding="utf-8") as fh:
            sources = {s["name"] for s in json.load(fh)["sources"]}
        for const, name in names.items():
            assert name in sources, f"{filename}: no input {name!r} for {const}"


def t_endurance_macro_inputs_exist():
    cfg = _config_block(_html(), "CONFIG")
    with open(os.path.join(ROOT, "src", "obs", "GT_Racing_Endurance.json"), encoding="utf-8") as fh:
        sources = {s["name"] for s in json.load(fh)["sources"]}
    for group in re.findall(r"(?:un)?mute:\[([^\]]*)\]", cfg):
        for name in re.findall(r'"([^"]+)"', group):
            assert name in sources, f"macro input {name!r} is not in the endurance collection"
def t_feed_reset_is_labelled_as_the_backlog_resolution():
    # The one RESET button per feed doubles as the deliberate backlog fix. It jumps
    # OBS back to live, so it says so and shows the cost from /status on each poll,
    # and no second button calls the same endpoint under another name. (#587)
    h = _html()
    assert '"RESET "+f+"→OBS"' not in h, "old RESET x→OBS label must be gone"
    assert h.count('obsPost("feed-reset"') == 1, "exactly one control calls feed-reset"
    assert "function resetLabel(" in h, "RESET label renderer"
    poll = h[h.index("async function relayPoll("):]
    poll = poll[:poll.index("\n}\n")]
    assert "resetLabel(d);" in poll, "RESET labels re-rendered from every /status poll"
    assert "reset_discards_s" in h, "the label reads the relay's discard figure"
    assert "Math.floor(v)" in h, "floored: the button never overstates the cost"
    assert '"discards " + k.discards + " s backlog"' in h, "the cost is spelled out on the button"


def t_solo_telemetry_toggle():
    # Solo POV: a TELEMETRY key on the SCN-VIS bus toggles the HUD telemetry block
    # through the relay (no OBS item behind it) and lights from /status.
    html = _html()
    solo = _config_block(html, "CONFIG_SOLO")
    solo = solo[solo.index("vis:"):solo.index("audio:")]
    assert 'label:"TELEMETRY"' in solo and 'relay:"telemetry"' in solo
    assert 'relayCall(item.relay + "/toggle")' in html
    assert "teleVisBtn.classList.toggle(\"on\", !!(d.telemetry && d.telemetry.visible))" in html
    assert "teleVisBtn.hidden = !d.telemetry" in html


def t_solo_telemetry_record_toggle():
    html = _html()
    solo = _config_block(html, "CONFIG_SOLO")
    solo = solo[solo.index("vis:"):solo.index("audio:")]
    assert 'label:"REC"' in solo and 'relay:"telemetry/record"' in solo, \
        "the solo panel needs a REC key that drives /telemetry/record"
    assert "teleRecBtn.hidden = !rec" in html
    assert 'teleRecBtn.classList.toggle("air", !!(rec && rec.active && !rec.error))' in html
    assert 'teleRecBtn.classList.toggle("warn", !!(rec && rec.error))' in html
    assert "Date.now() / 1000 - rec.since" not in html, \
        "the elapsed time comes from the relay, a skewed browser clock must not change it"
    assert 'cost.textContent = rec && rec.active && rec.elapsed_s != null' in html
    assert 'fmtDur(rec.elapsed_s)' in html


def t_solo_status_strip_names_the_car():
    """The status strip shows the GT7 car from /status (telemetry.car), as text so a
    car name can never inject markup, and hides the pill without one. (#713)"""
    html = _html()
    assert '<span class="st" id="stCar" hidden>CAR <b></b></span>' in html
    poll = html[html.index("async function relayPoll"):]
    poll = poll[:poll.index("}catch(e){")]
    assert "const car = d.telemetry && d.telemetry.car;" in poll
    assert '$("#stCar").hidden = !car;' in poll
    assert '$("#stCar b").textContent = carLabel(car);' in poll
    assert "function carLabel(car)" in html


def t_solo_status_strip_names_the_track():
    """The strip shows the recognised GT7 track (telemetry.track) as text, '?' with the
    candidate ids as tooltip while ambiguous, and hides it when unknown or the relay is down."""
    html = _html()
    assert '<span class="st" id="stTrack" hidden>TRACK <b></b></span>' in html
    assert html.index('id="stCar"') < html.index('id="stTrack"'), "the track sits after the car"
    poll = html[html.index("async function relayPoll"):]
    down = poll[poll.index("}catch(e){"):]
    poll = poll[:poll.index("}catch(e){")]
    assert "const trk = trackOf(d.telemetry);" in poll
    assert '$("#stTrack").hidden = !trk;' in poll
    assert '$("#stTrack b").textContent = trackLabel(trk);' in poll
    assert '"Possible: " + trk.candidates.join(", ")' in poll
    assert '$("#stTrack").hidden = true;' in down[:down.index("\n}\n")], \
        "a stale track must not stay up while the relay is down"
    fn = _func_src(html, "trackLabel")
    assert 'if (t.candidates) return "?";' in fn
    assert '(t.reverse ? " (reverse)" : "")' in fn
    assert "#stTrack b{text-transform:none" in html, "track names keep their case"



def _config_block(html, name):
    """The source text of `const <name> = {...};`, up to the closing `};`."""
    start = html.index("const " + name + " = {")
    return html[start: html.index("\n};", start)]


def _collection_scenes(filename):
    """{scene name: set of its item names} of an OBS collection under src/obs/."""
    with open(os.path.join(ROOT, "src", "obs", filename), encoding="utf-8") as fh:
        d = json.load(fh)
    return {s["name"]: {i["name"] for i in s["settings"].get("items", [])}
            for s in d["sources"] if s.get("id") == "scene"}


def _assert_config_matches(cfg, filename):
    scenes = _collection_scenes(filename)
    listed = re.search(r"\n  scenes: \[([^\]]*)\]", cfg)
    assert listed, "config has no scenes list"
    for name in re.findall(r'"([^"]+)"', listed.group(1)):
        assert name in scenes, f"{filename}: scene key {name!r} has no scene"
    # Every OBS toggle and red-flag target; relay-driven items name no OBS item.
    pairs = re.findall(r'\{[^{}]*?scene:"([^"]+)",\s*source:"([^"]+)"[^{}]*\}', cfg)
    assert len(pairs) == cfg.count('source:"'), \
        "an OBS target is not written as {..., scene:..., source:...} and escapes this check"
    for scene, source in pairs:
        assert scene in scenes, f"{filename}: {source!r} targets missing scene {scene!r}"
        assert source in scenes[scene], \
            f"{filename}: scene {scene!r} has no item {source!r}"


def t_solo_config_targets_exist_in_both_solo_collections():
    solo = _config_block(_html(), "CONFIG_SOLO")
    for filename in ("GT_Racing_Solo_POV.json", "GT_Racing_Solo_Commentary.json"):
        _assert_config_matches(solo, filename)


def t_solo_scene_keys_cover_trailer_webcam_and_capture():
    solo = _config_block(_html(), "CONFIG_SOLO")
    listed = re.search(r"\n  scenes: \[([^\]]*)\]", solo).group(1)
    assert re.findall(r'"([^"]+)"', listed) == [
        "Program", "Interview", "Standby", "Intermission", "Intro", "Outro", "Trailer",
        "Discord", "Solo Webcam", "Solo Capture"], listed


def t_endurance_config_targets_exist_in_endurance_collection():
    _assert_config_matches(_config_block(_html(), "CONFIG"), "GT_Racing_Endurance.json")


def t_graphic_buses_come_from_the_relay_catalog():
    h = _html()
    assert "buildGraphicBuses();" in _func_body(h, "buildControls"), \
        "a rebuild of the other buses must rebuild the graphic keys too"
    body = _func_body(h, "buildGraphicBuses")
    for bus in ("gfxBus", "gfxPreRaceBus", "gfxGridTopBus", "gfxGridBus"):
        assert f'"#{bus}"' in body, f"{bus} is not built from the catalog"
    assert "Waiting for the relay" in body, "an unloaded catalog must say why the buses are empty"
    for name in ("CONFIG", "CONFIG_SOLO"):
        cfg = _config_block(h, name)
        for key in ("graphics:", "graphicsPreRace:", "graphicsGrid:"):
            assert key not in cfg, f"{name} still lists {key} next to the relay catalog"
    assert 'fetch("/obs/graphics"' in _func_body(h, "loadGraphicCatalog")


def t_graphic_requests_sit_in_the_live_column():
    h = _html()
    live = h[h.index('<section id="liveCol"'):h.index('<main id="workspace"')]
    assert 'id="gfxReqList"' in live, "requests must stay visible while another topic is open"
    body = _func_body(h, "renderRequests")
    assert "innerHTML" not in body and "textContent" in body, \
        "requester names come from the Sheet and must not reach innerHTML"
    for role in ("commentator", "race_control"):
        assert f'class="takemode" data-role="{role}"' in h, f"no take mode keys for {role}"
    assert "#gfxReqSec[hidden]{display:none}" in h, \
        ".bus sets display:flex, which beats the UA [hidden] rule on an empty queue"


AREAS = ("handover", "graphics", "hud", "intermission", "cues", "audio",
         "race", "broadcast", "schedule", "setup", "fault")

# Every id of the page before the frame (#728). Only the three layout wrappers the
# frame replaced may go; a missing id here is a control the reshuffle dropped.
OLD_IDS = (
    "audio", "backConsole", "banners", "bchatBox", "bchatCompose", "bchatLog",
    "bchatRefresh", "brandSub", "brandSubEdit", "brandSubInput", "brandSubText", "chatBox",
    "chatInput", "chatLog", "chatName", "chatSendBtn", "chatUnread", "condRow",
    "cueBackList", "cueBackWrap", "cueHint", "cueLevel", "cuePresets", "cueRecent",
    "cueSend", "cueTarget", "cueText", "cuesBus", "feedHealth", "feedQuality", "feedsBus",
    "feedsSec", "flagGfxBus", "gfxBrowseBox", "gfxBus", "gfxGridBus", "gfxGridTopBus",
    "gfxList", "gfxPreRaceBus", "gfxRefresh", "hudBus", "ledObs", "ledRelay", "log",
    "modeChip", "modeSwitch", "notesBody", "notesBtn", "notesModal", "obsRefreshBtn",
    "obsStreamBtn", "partActionBtn", "partControl", "partModal", "partModalBody",
    "partModalConfirm", "partModalInput", "partModalPhrase", "partModalTitle", "partStatus",
    "pgmAudio", "pgmAudioBar", "pgmAudioBtn", "pgmAudioVol", "pgmBus", "povActionsBus",
    "povName", "povSave", "povUrl", "previewSec", "pvBody", "pvProgram", "pvProgramFrame",
    "pvProgramLabel", "pvToggle", "qualAdd", "qualBody", "qualInfo",
    "qualSched", "raceSched", "rebuildRearm", "schedAdd",
    "schedBody", "scnBus", "scnVisBus", "setupInfo", "setupRow", "stA", "stAir", "stB",
    "stBehind", "stCar", "stHealth", "stPov", "stTimer", "subInfo", "subReason", "subSave",
    "subSec", "subsBody", "subsBox", "subsCount", "subsEmpty", "teamRow", "timerBus",
    "timerInfo", "toasts", "top3Apply", "top3BatchTgl", "txBar", "txDur", "urlsBox")


def _block(html, start, end_marker):
    i = html.index(start)
    return html[i:html.index(end_marker, i)]


def _area(html, name):
    """The markup of one workspace area, up to the next area or the action log."""
    i = html.index(f'<div class="area" data-area="{name}">')
    ends = [j for j in (html.find('<div class="area"', i + 1), html.find('<div id="log">', i))
            if j != -1]
    return html[i:min(ends)]


def _run_js(src):
    """stdout of `src` under node, or None where node is not installed."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    return subprocess.run([node, "-"], input=src, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True, timeout=30).stdout


def t_a_parts_poll_in_flight_never_brings_back_live_after_the_final_part_ends():
    html = _html()
    funcs = "".join("async " + _func_src(html, n) + "\n}\n" for n in ("partsPoll", "submitPart")) \
        + _func_src(html, "renderPartControl") + "\n}\n"
    out = _run_js("""
const els = {};
const $ = s => els[s] || (els[s] = {hidden: false, textContent: "", className: "", classList: {contains: () => false},
                                    value: "END", close() {}});
let lastStreamActive = null, partsEnabled = false, partsState = null, partModalData = null, partsFinal = false;
const normIntent = s => s, RC_API = p => p, log = () => {}, obsStatePoll = () => {};
const live = {enabled: true, action: "end", index: 1, count: 1};
let answerPoll;
const fetch = (path) => path.startsWith("/parts/data")
  ? new Promise(r => { answerPoll = () => r({json: async () => live}); })
  : Promise.resolve({json: async () => ({ok: true, final: true})});
""" + funcs + """
(async () => {
  const poll = partsPoll();
  partModalData = {action: "end", index: 1};
  await submitPart();
  answerPoll(); await poll;
  console.log(JSON.stringify([$("#partStatus").textContent, $("#partActionBtn").hidden]));
})();""")
    if out is not None:
        status, hidden = json.loads(out)
        assert status.startswith("Event ending") and hidden is True, \
            f"a poll answered after the final Part ended must not show it live again: {status!r}, hidden={hidden}"


def _pov_editor(solo, steps):
    """The fetches of the panel's POV editor after `steps` (JS), as JSON."""
    html = _html()
    i = html.index('$("#povSave").addEventListener("click"')
    save = html[i:html.index('$("#povSyncNow")', i)]
    out = _run_js("""
const els = {}, handlers = {}, posts = [];
const $ = s => els[s] || (els[s] = {dataset: {}, value: "", open: true, classList: {add() {}, remove() {}},
                                    addEventListener: (e, f) => { handlers[s + e] = f; }});
const document = {activeElement: null, body: {classList: {contains: c => c === "solo" && SOLO}},
                  querySelectorAll: () => []};
const SAVE_GUARD_MS = 30000, log = () => {}, toast = () => {}, applySync = () => {};
let relayMode = "race", schedOptions = {}, up = true;
const fetch = async (path, o) => {
  if (o && o.method === "POST") { posts.push(JSON.parse(o.body)); return {json: async () => ({ok: true})}; }
  if (!up) throw new Error("down");
  return {json: async () => path === "/status" ? {pov: {url: "https://youtu.be/p", name: "Kim"}} : {rows: []}};
};
""".replace("SOLO", "true" if solo else "false") + save + "".join(
        "async " + _func_src(html, n) + "\n}\n" for n in ("schedPoll", "povPoll")) + """
const type = (id, v) => { $(id).value = v; $(id).dataset.dirty = 1; };
(async () => {
""" + steps + """
  console.log(JSON.stringify({url: $("#povUrl").value, posts}));
})();""")
    return json.loads(out) if out is not None else None


def t_the_pov_editor_loads_in_solo_and_a_name_only_save_keeps_the_link():
    for solo in (True, False):
        got = _pov_editor(solo, 'await schedPoll(); type("#povName", "Lee"); await handlers["#povSaveclick"]();')
        if got is None:
            return
        assert got["url"] == "https://youtu.be/p", f"solo={solo}: the editor shows the Sheet's link: {got}"
        assert got["posts"] == [{"name": "Lee"}], f"solo={solo}: only the edited field is sent: {got}"


def t_a_pov_save_before_the_first_load_never_clears_the_link():
    got = _pov_editor(True, 'up = false; await schedPoll(); type("#povName", "Lee"); '
                            'await handlers["#povSaveclick"]();')
    if got is not None:
        assert got["posts"] == [{"name": "Lee"}], f"an untouched field is not sent: {got}"
    got = _pov_editor(True, 'await schedPoll(); type("#povUrl", ""); await handlers["#povSaveclick"]();')
    if got is not None:
        assert got["posts"] == [{"url": ""}], f"emptying the link on purpose clears it: {got}"
    got = _pov_editor(True, 'await schedPoll(); await handlers["#povSaveclick"]();')
    if got is not None:
        assert got["posts"] == [], f"a save without an edit writes nothing: {got}"


def t_an_unchanged_league_graphic_is_not_reloaded_every_poll():
    html = _html()
    funcs = _func_src(html, "leagueResultLine") + "\n}\n" + _func_src(html, "renderLeague") + "\n}\n"
    out = _run_js("""
let loads = 0;
const els = {};
function mk(s) {
  const n = {hidden: false, textContent: "", value: "", classList: {toggle() {}}, appendChild() {},
             dataset: new Proxy({}, {set(t, k, v) { t[k] = String(v); return true; }})};
  if (s === "#leagueGfxImg") Object.defineProperty(n, "src", {set() { loads++; }, get() { return ""; }});
  return n;
}
const $ = s => els[s] || (els[s] = mk(s));
const document = {activeElement: null};
function Option() { return {}; }
const RC_API = p => p;
let leagueGfxRace = null;
""" + funcs + """
const d = {configured: true, event: {ref: "E1", current: "R1", races: [{race: "R1"}]},
           results: [{race: "R1", state: "stored", graphic: true, updated_at: 1733750000.25}]};
renderLeague(d); renderLeague(d); renderLeague(d);
const first = loads;
d.results[0].updated_at = 1733750009.5; renderLeague(d);
console.log(JSON.stringify([first, loads]));""")
    if out is not None:
        assert json.loads(out) == [1, 2], f"the graphic reloads only when the result's time changes: {out}"


def t_a_submitted_link_opens_only_as_an_http_url():
    html = _html()
    row = _func_src(html, "subRow")
    assert 'if (httpLink(e.proposed_url)) window.open(e.proposed_url, "_blank", "noopener");' in row and \
        'tr.querySelector(".prev").disabled = !httpLink(e.proposed_url);' in row, \
        f"PREVIEW opens a commentator's link only as an http(s) URL: {row}"
    out = _run_js(_func_src(html, "httpLink") + "\n}\nconsole.log(JSON.stringify(" + json.dumps(
        ["https://www.youtube.com/watch?v=abc", "http://youtube.com/watch?v=abc", "javascript:alert(1)",
         "UCabcdefghijklmnopqrstuv", "data:text/html,x", "/relative"]) + ".map(httpLink)));")
    if out is not None:
        assert json.loads(out) == [True, True, False, False, False, False], \
            f"http and https open, a script, data, bare channel id or relative link does not: {out}"

def t_track_pill_treats_an_empty_candidate_list_as_no_track():
    html = _html()
    out = _run_js(_func_src(html, "trackOf") + "\n}\n" + _func_src(html, "trackLabel") + """
}
const r = [trackOf({track: {candidates: []}}), trackOf({track: {candidates: "x"}}),
           trackOf(null), trackLabel(trackOf({track: {candidates: ["a", "b"]}})),
           trackLabel(trackOf({track: {track: "Spa", layout: "Full"}}))];
console.log(JSON.stringify(r));""")
    if out is not None:
        assert out.strip() == '[null,null,null,"?","Spa - Full"]', out


def t_node_script_goes_through_stdin():
    seen = []
    real = subprocess.run
    subprocess.run = lambda args, **kw: seen.append((args, kw)) or real(args, **kw)
    try:
        out = _run_js("console.log('x'.repeat(40000).length)")
    finally:
        subprocess.run = real
    if out is not None:
        assert out.strip() == "40000" and seen[0][0][1:] == ["-"] and "input" in seen[0][1], \
            f"the script reaches node on stdin, so no command line grows with the page: {seen[0][0][1:]}"


_REC_HARNESS = r"""
class El {
  constructor() { this.hidden = false; this.title = ''; this.kids = []; this.cls = new Set();
                  this.textContent = ''; this.className = '';
                  this.classList = {toggle: (c, on) => on ? this.cls.add(c) : this.cls.delete(c),
                                    remove: (...c) => c.forEach(x => this.cls.delete(x))}; }
  querySelector(sel) { return this.kids.find(k => '.' + k.className === sel) || null; }
  appendChild(c) { this.kids.push(c); return c; }
}
const document = {createElement: () => new El()};
let teleRecBtn = new El();
const state = () => [teleRecBtn.hidden, [...teleRecBtn.cls].sort().join('+') || '-',
                     JSON.stringify(teleRecBtn.querySelector('.cost') ?
                                    teleRecBtn.querySelector('.cost').textContent : null)].join(' ');
"""


def t_rec_key_drops_its_live_state_when_the_relay_is_down():
    html = _html()
    out = _run_js(_REC_HARNESS + _func_src(html, "fmtDur") + "\n}\n"
                  + _func_src(html, "renderTeleRec") + """
}
renderTeleRec({active: true, elapsed_s: 125, file: 'a.gt7rec'});
const live = state();
renderTeleRec(null, true);
const down = state() + ' ' + JSON.stringify(teleRecBtn.title);
renderTeleRec({active: false, error: 'No space left on device'});
renderTeleRec(null, true);
const warnDown = state();
renderTeleRec(null);
console.log([live, down, warnDown, state()].join('|'));""")
    if out is not None:
        live, down, warn_down, gone = out.strip().split("|")
        assert live.startswith("false air ") and live != 'false air ""', live
        assert down == 'false - "" "relay unreachable"', \
            f"a down relay must not leave REC red with a frozen elapsed time: {down}"
        assert warn_down.startswith("false - "), f"nor amber: {warn_down}"
        assert gone.startswith("true "), f"a relay without telemetry hides REC: {gone}"


_TOGGLE_HARNESS = r"""
let obsState = {scene: '', sources: [{scene: 'Stint', source: 'Standings', enabled: false}],
                audio: [{input: 'Feed A', muted: false}]};
const sent = [], logs = [], setup = [], fetched = [], answers = [];
let hold = null;   // set to a promise to keep a request in flight
const obsPost = async (path, body) => {
  sent.push(path + ' ' + JSON.stringify(body));
  if (hold) await hold;
  return answers.shift();
};
const log = (msg, kind) => logs.push((kind || 'info') + ': ' + msg);
const toast = msg => logs.push('toast: ' + msg);
const setupSet = (field, value) => setup.push(field + '=' + value);
const fetch = async path => { fetched.push(path); };
const obsStatePoll = () => {};
const assetLabel = source => source;
const redFlagItem = {scene: 'Stint', source: 'Standby Cover'};
const liveTimingItem = {scene: 'Stint', source: 'Live Timing', onProgram: true};
const key = cls => {
  const k = {cls: new Set(), textContent: 'Mute', lit: () => k.cls.has(cls),
             classList: {toggle: (c, on) => on ? k.cls.add(c) : k.cls.delete(c), contains: c => k.cls.has(c)}};
  return k;
};
const btn = key('on'), redFlagBtn = key('on'), muteBtn = key('muted'), liveTimingBtn = key('on');
const qualiResultBtn = key('on');
const item = {scene: 'Stint', source: 'Standings'};
"""


def _toggle_js(html, body):
    names = ("keyOnce", "obsToggle", "redFlagPress", "toggleSource", "muteToggle", "liveTimingPress",
             "qualiResultPress")
    return _run_js(_TOGGLE_HARNESS + "".join("async " + _func_src(html, n) + "\n}\n" for n in names)
                   + "(async () => {" + body + "})();")


def t_graphic_keys_toggle_from_the_state_they_show():
    html = _html()
    assert "!last.enabled" not in html and "!last.muted" not in html, \
        "a press never derives its direction from the panel's last /obs/state poll"
    out = _toggle_js(html, """
  answers.push({ok: true, enabled: true, changed: true}, {ok: true, enabled: false, changed: true},
               {ok: true, enabled: true, changed: false}, {ok: false, error: 'obs unreachable'});
  const lit = [];
  for (let i = 0; i < 3; i++) { await toggleSource(item, btn); lit.push(btn.lit()); }
  const adopted = {state: obsState.sources[0].enabled, logs: logs.splice(0)};
  await toggleSource(item, btn);
  console.log(JSON.stringify({lit, adopted, refused: btn.lit(), sent, logs}));""")
    if out is not None:
        d = json.loads(out)
        body = 'source {"scene":"Stint","source":"Standings","toggle":true,"from":%s}'
        assert d["sent"] == [body % f for f in ("false", "true", "false", "true")], \
            f"each press names the state the key shows: {d['sent']}"
        assert d["lit"] == [True, False, True], d["lit"]
        assert d["adopted"]["state"] is True and len(d["adopted"]["logs"]) == 1 \
            and d["adopted"]["logs"][0].startswith("warn: ") and "already" in d["adopted"]["logs"][0], \
            f"a key that showed an old state takes the real one and says nothing was switched: {d['adopted']}"
        assert d["refused"] is True and d["logs"][0].startswith("err: ") \
            and d["logs"][1].startswith("toast: ") and "obs unreachable" in d["logs"][1], \
            f"a refused toggle leaves the key as it was and says why in a toast: {d}"


def t_a_double_tap_sends_one_toggle():
    out = _toggle_js(_html(), """
  let release;
  hold = new Promise(r => { release = r; });
  answers.push({ok: true, enabled: true, changed: true}, {ok: true, enabled: true, changed: true},
               {ok: true, muted: true, changed: true});
  const taps = [toggleSource(item, btn), toggleSource(item, btn), redFlagPress(), redFlagPress(),
                muteToggle('Feed A', muteBtn), muteToggle('Feed A', muteBtn)];
  release();
  await Promise.all(taps);
  hold = null;
  answers.push({ok: true, enabled: false, changed: true});
  await toggleSource(item, btn);
  console.log(JSON.stringify({sent: sent.map(s => s.split(' ')[0] + (s.includes('Cover') ? ' cover' : '')),
                              setup, lit: [btn.lit(), redFlagBtn.lit(), muteBtn.lit()]}));""")
    if out is not None:
        d = json.loads(out)
        assert d["sent"] == ["source", "source cover", "audio", "source"], \
            f"a second tap while the first request runs sends nothing, and the key works again after: {d['sent']}"
        assert d["setup"] == ["racecontrol=Red Flag - Race Suspended"] and d["lit"] == [False, True, True], d


def t_red_flag_follows_the_relays_answer():
    out = _toggle_js(_html(), """
  answers.push({ok: true, enabled: true, changed: false}, {ok: true, enabled: false, changed: true},
               {ok: true, enabled: true, changed: true}, {ok: true, enabled: false, changed: false});
  const step = async () => { await redFlagPress();
    return {lit: redFlagBtn.lit(), setup: setup.splice(0), fetched: fetched.splice(0), logs: logs.splice(0)}; };
  const desk = await step(), down = await step(), up = await step();
  const lowered = await step();
  console.log(JSON.stringify({desk, down, up, lowered, sent: sent.slice(0, 3)}));""")
    if out is not None:
        d = json.loads(out)
        body = 'source {"scene":"Stint","source":"Standby Cover","toggle":true,"from":%s}'
        assert d["sent"] == [body % f for f in ("false", "true", "false")], d["sent"]
        assert d["desk"]["lit"] is True and any("already" in line for line in d["desk"]["logs"]), \
            f"a cover that came up meanwhile is taken over, never lowered by the press: {d['desk']}"
        assert d["desk"]["setup"] == ["racecontrol=Red Flag - Race Suspended"] \
            and d["desk"]["fetched"] == ["/drivers/race/red-flag"], \
            f"the press meant a red flag: over a cover that is already up it still sets banner and race: {d['desk']}"
        assert d["lowered"]["lit"] is False and d["lowered"]["setup"] == ["racecontrol="] \
            and d["lowered"]["fetched"] == [], f"a cover lowered meanwhile still clears the banner: {d['lowered']}"
        assert not [line for part in d.values() if isinstance(part, dict) for line in part["logs"]
                    if line.startswith("toast")], "none of these is an error"
        assert d["down"]["lit"] is False and d["down"]["setup"] == ["racecontrol="] and d["down"]["fetched"] == [], \
            d["down"]
        assert d["up"]["lit"] is True and d["up"]["setup"] == ["racecontrol=Red Flag - Race Suspended"] \
            and d["up"]["fetched"] == ["/drivers/race/red-flag"], d["up"]


def t_red_flag_without_the_cover_still_sets_banner_and_race():
    out = _toggle_js(_html(), """
  answers.push({ok: false, error: 'obs unreachable', red_flag: true, changed: true},
               {ok: false, error: 'obs unreachable', red_flag: true, changed: false},
               {ok: false, error: 'obs unreachable', red_flag: false, changed: true},
               {ok: false, error: 'bad response'});
  const step = async () => { await redFlagPress();
    return {lit: redFlagBtn.lit(), setup: setup.splice(0), fetched: fetched.splice(0), logs: logs.splice(0)}; };
  const up = await step();
  redFlagBtn.classList.toggle('on', false);       // a second panel that still shows it down
  const other = await step(), down = await step(), lost = await step();
  console.log(JSON.stringify({up, other, down, lost}));""")
    if out is not None:
        d = json.loads(out)
        assert d["up"]["setup"] == ["racecontrol=Red Flag - Race Suspended"] \
            and d["up"]["fetched"] == ["/drivers/race/red-flag"] and d["up"]["lit"] is True, \
            f"a red flag the relay decided without OBS still sets the banner and holds the race: {d['up']}"
        assert d["other"] == dict(d["other"], lit=True, setup=["racecontrol=Red Flag - Race Suspended"],
                                  fetched=["/drivers/race/red-flag"]), \
            f"a second panel takes the raised state over and repeats banner and hold: {d['other']}"
        assert d["down"]["setup"] == ["racecontrol="] and d["down"]["fetched"] == [], d["down"]
        for part in (d["up"], d["other"], d["down"]):
            assert any(line.startswith("toast: ") and "Standby Cover was not switched" in line
                       and "obs unreachable" in line for line in part["logs"]), part["logs"]
        assert d["lost"]["setup"] == [] and d["lost"]["fetched"] == [] \
            and any(line.startswith("toast: RED FLAG not switched") for line in d["lost"]["logs"]), \
            f"an answer without a direction changes nothing and says so: {d['lost']}"


def t_live_timing_key_follows_the_overlay_toggles():
    h = _html()
    assert 'liveTiming: {scene:"Stint", source:"Live Timing"}' in _config_block(h, "CONFIG"), \
        "the endurance table sits on Stint"
    assert 'liveTiming: {scene:"Program", source:"Live Timing"}' in _config_block(h, "CONFIG_SOLO"), \
        "the solo table sits on Program"
    build = _func_src(h, "buildControls")
    _order(build, "cfg.vis.forEach(", "toggleKeys.push(liveTimingBtn);",
           '$("#scnVisBus").appendChild(liveTimingBtn);', "buildGraphicBuses();")
    assert '$("#pgmBus").appendChild(liveTimingBtn);' not in build, "the table key left the Scenes bus"
    assert "liveTimingItem.scene = cfg.liveTiming.scene;" in build, "a solo build retargets the key to Program"
    assert 'mkKey("LIVE TIMING", ' in h and "liveTimingBtn._item = liveTimingItem;" in h


def t_live_timing_key_lights_only_while_the_table_is_on_air():
    h = _html()
    poll = _func_src(h, "obsStatePoll")
    assert "const lit = toggleLit(b._item, visState, programScene);" in poll \
        and 'b.classList.toggle("on", lit)' in poll, "the state poll lights every OBS toggle key through toggleLit"
    out = _run_js(_func_src(h, "toggleLit") + "\n}\n" + """
const lt = {scene: 'Stint', source: 'Live Timing', onProgram: true}, gfx = {scene: 'Stint', source: 'Standings'};
const vis = on => ({'Stint/Live Timing': on, 'Stint/Standings': on});
console.log(JSON.stringify([toggleLit(lt, vis(true), 'Stint'), toggleLit(lt, vis(true), 'Splitscreen'),
  toggleLit(lt, vis(false), 'Stint'), toggleLit(gfx, vis(true), 'Splitscreen'), toggleLit(lt, {}, 'Stint')]));""")
    if out is not None:
        assert json.loads(out) == [True, False, False, True, None], \
            f"LIVE TIMING lights only while its item is shown AND its scene is the program, a graphic key " \
            f"follows its item alone, an unreported item leaves the key as it is: {out}"


def t_live_timing_press_toggles_from_the_lit_state_and_says_what_happened():
    out = _toggle_js(_html(), """
  answers.push({ok: true, enabled: true, changed: true, scene: 'Stint', switched: true},
               {ok: true, enabled: false, changed: true, scene: 'Stint', switched: false},
               {ok: true, enabled: true, changed: false, scene: 'Stint', switched: false},
               {ok: false, error: 'no Live Timing source in Stint: re-import the OBS collection'},
               {ok: false, error: 'obs unreachable'},
               {ok: true, enabled: true, changed: true, scene: 'Splitscreen', switched: false,
                note: 'cut refused; the program audio was switched while Splitscreen stays on program'});
  const step = async () => { await liveTimingPress(); return {lit: liveTimingBtn.lit(), logs: logs.splice(0)}; };
  const cut = await step(), off = await step(), other = await step(), stale = await step(),
        down = await step();
  liveTimingBtn.classList.toggle('on', false);
  const refused = await step();
  console.log(JSON.stringify({cut, off, other, stale, down, refused, sent}));""")
    if out is not None:
        d = json.loads(out)
        body = 'live-timing {"toggle":true,"from":%s}'
        assert d["sent"] == [body % f for f in ("false", "true", "false", "true", "true", "false")], \
            f"each press names the on-air state the key shows: {d['sent']}"
        assert d["cut"]["lit"] is True and "info: LIVE TIMING on, program cut to Stint" in d["cut"]["logs"], d["cut"]
        assert d["off"]["lit"] is False and not any(x.startswith("toast") for x in d["off"]["logs"]), d["off"]
        assert d["other"]["lit"] is True and any(x.startswith("warn: ") and "already on air" in x
                                                 for x in d["other"]["logs"]), \
            f"a table another desk put on air is taken over, not hidden: {d['other']}"
        assert d["stale"]["lit"] is True and any(x.startswith("toast: ") and "re-import the OBS collection" in x
                                                 for x in d["stale"]["logs"]), \
            f"a 409 leaves the key as it was and toasts the relay's advice: {d['stale']}"
        assert d["down"]["lit"] is True and any(x.startswith("toast: ") and "obs unreachable" in x
                                                for x in d["down"]["logs"]), d["down"]
        assert d["refused"]["lit"] is False and any(x.startswith("toast: ") and "cut refused" in x
                                                    for x in d["refused"]["logs"]), \
            f"a table shown under another program scene is not on air, and the refused cut is toasted: {d['refused']}"


def t_a_double_tap_on_live_timing_sends_one_request():
    out = _toggle_js(_html(), """
  let release;
  hold = new Promise(r => { release = r; });
  answers.push({ok: true, enabled: true, changed: true, scene: 'Stint', switched: true});
  const taps = [liveTimingPress(), liveTimingPress()];
  release();
  await Promise.all(taps);
  console.log(JSON.stringify({sent, lit: liveTimingBtn.lit()}));""")
    if out is not None:
        d = json.loads(out)
        assert d == {"sent": ['live-timing {"toggle":true,"from":false}'], "lit": True}, \
            f"the key holds while its request runs: {d}"


def t_quali_result_key_sits_beside_live_timing_in_qualifying_only():
    h = _html()
    build = _func_src(h, "buildControls")
    _order(build, '$("#scnVisBus").appendChild(liveTimingBtn);', '$("#scnVisBus").appendChild(qualiResultBtn);',
           "buildGraphicBuses();")
    assert "toggleKeys.push(qualiResultBtn)" not in build, "the key follows the relay's switch, not an OBS item"
    assert 'mkKey("QUALI RESULT", ' in h, h.count("QUALI RESULT")
    assert 'qualiResultBtn.hidden = !qualifying || (!driverTelemetry && !qualiResultBtn.classList.contains("on"));' \
        in _func_src(h, "applyMode"), \
        "the key shows in qualifying only, and only with driver telemetry"
    assert 'qualiResultBtn.classList.toggle("on", d.quali_result === true)' in h, \
        "the status poll lights the key from the relay's switch, so a reload or a second director sees it"


def t_quali_result_press_toggles_from_the_lit_state_and_says_what_happened():
    out = _toggle_js(_html(), """
  answers.push({ok: true, shown: true, changed: true,
                live_timing: {ok: true, enabled: true, changed: true, scene: 'Stint', switched: true}},
               {ok: true, shown: false, changed: true},
               {ok: true, shown: true, changed: true, note: 'the result is set, but the table is not on air: x',
                live_timing: {ok: false, error: 'x'}},
               {ok: false, error: 'the qualifying result shows only in qualifying mode'});
  const step = async () => { await qualiResultPress();
    return {lit: qualiResultBtn.lit(), table: liveTimingBtn.lit(), logs: logs.splice(0)}; };
  const on = await step(), off = await step(), noObs = await step(), refused = await step();
  console.log(JSON.stringify({on, off, noObs, refused, sent}));""")
    if out is not None:
        d = json.loads(out)
        body = 'quali-result {"toggle":true,"from":%s}'
        assert d["sent"] == [body % f for f in ("false", "true", "false", "true")], \
            f"each press names the state the key shows: {d['sent']}"
        assert d["on"]["lit"] and d["on"]["table"] and "info: QUALI RESULT on, program cut to Stint" in d["on"]["logs"], \
            f"one press shows the result and lights LIVE TIMING with the table on air: {d['on']}"
        assert not d["off"]["lit"] and d["off"]["table"] and "info: QUALI RESULT off" in d["off"]["logs"], \
            f"off goes back to the live ranking and leaves the table on air: {d['off']}"
        assert d["noObs"]["lit"] and any(x.startswith("toast: ") and "not on air" in x for x in d["noObs"]["logs"]), \
            d["noObs"]
        assert d["refused"]["lit"] and any(x.startswith("toast: ") and "qualifying mode" in x
                                           for x in d["refused"]["logs"]), \
            f"a refusal leaves the key as it was and toasts why: {d['refused']}"


def t_mute_key_toggles_from_the_state_it_shows():
    out = _toggle_js(_html(), """
  answers.push({ok: true, muted: true, changed: true}, {ok: true, muted: false, changed: true},
               {ok: true, muted: true, changed: false}, {ok: false, error: 'obs unreachable'});
  const shown = [];
  for (let i = 0; i < 3; i++) { await muteToggle('Feed A', muteBtn); shown.push(muteBtn.lit() + ' ' + muteBtn.textContent); }
  const adopted = {state: obsState.audio[0].muted, logs: logs.splice(0)};
  await muteToggle('Feed A', muteBtn);
  console.log(JSON.stringify({shown, adopted, refused: muteBtn.lit(), sent, logs}));""")
    if out is not None:
        d = json.loads(out)
        body = 'audio {"input":"Feed A","toggle":true,"from":%s}'
        assert d["sent"] == [body % f for f in ("false", "true", "false", "true")], d["sent"]
        assert d["shown"] == ["true Muted", "false Mute", "true Muted"], d["shown"]
        assert d["adopted"]["state"] is True and any("already" in line for line in d["adopted"]["logs"]), d["adopted"]
        assert d["refused"] is True and any(line.startswith("toast: ") for line in d["logs"]), \
            f"a refused toggle leaves the key as it was and says why: {d}"


def t_relay_driven_keys_start_hidden():
    html = _html()
    out = _run_js(_func_src(html, "relayGated") + """
}
console.log([relayGated({relay: 'telemetry'}), relayGated({relay: 'telemetry/record'}),
             relayGated({relay: 'pov'}), relayGated({source: 'Solo Webcam'})].join(' '));""")
    if out is not None:
        assert out.strip() == "true true false false", \
            f"only keys relayPoll reveals start hidden, POV stays visible: {out!r}"
    build = _func_src(html, "buildControls")
    assert "b.hidden = relayGated(item)" in build, \
        "TELEMETRY and REC are created hidden, so a solo commentary profile never flashes them"


def _func_src(html, name):
    """One top-level function: up to its closing brace or the next declaration."""
    i = html.index(f"function {name}(")
    ends = [j for j in (html.find(m, i + 1) for m in ("\n}\n", "\nfunction ", "\nasync function "))
            if j != -1]
    return html[i:min(ends)]



def t_a_flag_graphic_obs_did_not_show_is_reported_and_its_key_still_lights():
    out = _run_js("""
const logs = [];
const log = (m, k) => logs.push((k || "") + ":" + m), toast = m => logs.push("toast:" + m);
let lit = null;
const flagGfxRender = a => { lit = a; };
const fetch = async () => ({json: async () => ({ok: true, active: "red", obs_error: "OBS did not show it"})});
async """ + _func_src(_html(), "flagGfxSet") + """
}
flagGfxSet("red").then(() => console.log(JSON.stringify({lit, logs})));""")
    if out is not None:
        d = json.loads(out)
        assert d["lit"] == "red", f"the store holds the flag, so its key lights: {d}"
        assert any(line.startswith("toast:") and "OBS did not show it" in line for line in d["logs"]), \
            f"the director learns that OBS showed nothing: {d}"


def t_old_controls_survive_the_frame():
    h = _html()
    # Notes now live in the relay-injected component. Keep checking every old
    # control against the composed document, including the injection marker.
    assert '<!--__EVENT_INFO__-->' in h
    with open(os.path.join(ROOT, 'src', 'console', 'event-info.html'), encoding='utf-8') as fh:
        h = h.replace('<!--__EVENT_INFO__-->', fh.read())
    missing = [i for i in OLD_IDS if f'id="{i}"' not in h]
    assert not missing, f"controls dropped by the frame: {missing}"
    for gone in ("ctlCols", "feedsCol", "txArmed"):
        assert f'id="{gone}"' not in h, f"#{gone} belongs to the old layout"


def t_hidden_bus_cards_stay_hidden():
    # `.bus{display:flex}` beats the browser's [hidden] rule, so a card the markup or the
    # script hides (the empty graphics-request list) showed on every profile. Every
    # hidden-capable .bus needs an author [hidden] rule.
    h = _html()
    hidden_bus = re.findall(r'<section class="bus" id="([^"]+)"[^>]*\bhidden\b', h)
    assert "gfxReqSec" in hidden_bus, hidden_bus
    css = re.sub(r"/\*.*?\*/", "", h[:h.index("</style>")], flags=re.S)
    assert re.search(r"\.bus\[hidden\]\s*\{\s*display\s*:\s*none", css), \
        "a hidden .bus card must not be shown by .bus{display:flex}"


def t_no_driver_radio_card():
    # Driver radio lives in the Control Center (controls), the Console driver page (text),
    # the HUD (broadcast) and the Race Engineer desk (crew); the panel card was redundant.
    h = _html()
    assert "driver-radio-card" not in h, "the Director Panel has no driver radio card"
    assert "driver-radio-ui.js" not in h, "the Director Panel does not load the radio component"
    assert "__RC_RADIO_ACCESS__" not in h, "the panel needs no radio access placeholder"


def t_frame_columns_in_order():
    _order(_html(), '<div class="frame">', '<nav id="areaNav"', '<section id="liveCol"',
           '<main id="workspace">', '<aside class="rail" id="chatRail"')


def t_nav_and_areas_match_the_spec_topics():
    h = _html()
    nav = re.findall(r'class="navbtn" data-area="([a-z]+)"', h)
    assert tuple(nav) == AREAS, nav
    areas = re.findall(r'<div class="area" data-area="([a-z]+)">', h)
    assert tuple(areas) == AREAS, areas
    assert '<span class="navhead">On air</span>' in h and '<span class="navhead">Operations</span>' in h


def t_cards_sit_in_their_area():
    h = _html()
    homes = {
        "handover": ("handoverSec", "hoOnAir", "hoNext", "hoUpcoming"),
        "graphics": ("gfxBus", "gfxPreRaceBus", "gfxGridTopBus", "gfxGridBus", "flagGfxBus"),
        "hud": ("hudBus", "setupRow", "teamRow", "condRow", "timerBus"),
        "cues": ("cuesBus", "cueText", "cueRecent"),
        "audio": ("audio",),
        "broadcast": ("streamSec", "obsStreamBtn", "partControl", "subSec"),
        "schedule": ("urlsBox", "subsBox"),
        "race": ("driverBox", "deskTabs"),
        "setup": ("trackSec", "gfxBrowseBox"),
        "fault": ("feedsSec", "feedsBus", "feedQuality", "emergencySec", "emergencyBus", "scnVisSec", "deskTroubleSec",
                  "obsToolsSec", "obsRefreshBtn"),
    }
    for area, ids in homes.items():
        seg = _area(h, area)
        for cid in ids:
            assert f'id="{cid}"' in seg, f"#{cid} is not in the {area} area"


def t_live_column_holds_what_acts_on_air():
    h = _html()
    live = _block(h, '<section id="liveCol"', '<main id="workspace">')
    _order(live, 'id="previewSec"', 'id="liveOnAir"', 'id="armBtn"', 'id="nextBtn"',
           'id="pgmBus"', 'id="overlaySec"', 'id="scnVisBus"', 'id="txBar"')
    for cid in ("obsRefreshBtn", "obsStreamBtn", "partControl"):
        assert f'id="{cid}"' not in live, f"#{cid} is not a live control"
    assert 'data-tx="cut"' in live and 'id="txDur"' in live
    assert '<div class="liveair" id="liveOnAir">' in live and "  .onair{" not in h, \
        "the on-air card must not reuse .onair, which styles the on-air preview tile"


def t_race_area_tabs_are_the_desk_parts():
    h = _html()
    with open(os.path.join(ROOT, "src", "console", "driver-desk.js"), encoding="utf-8") as fh:
        slots = json.loads(re.search(r"var SLOTS = (\[[^\]]*\]);", fh.read()).group(1))
    parts = [p for p in slots if p not in ("live", "trouble")]
    tabs = re.findall(r'<button type="button" role="tab" id="deskTab-([a-z]+)" aria-controls="deskPane-([a-z]+)" '
                      r'data-sub="([a-z]+)">', h)
    panes = re.findall(r'<div class="desksub" id="deskPane-([a-z]+)" data-sub="([a-z]+)" role="tabpanel" '
                       r'aria-labelledby="deskTab-([a-z]+)"><div data-desk="([a-z]+)">', h)
    subs = json.loads(re.search(r"var DESK_SUBS = (\[[^\]]*\])", h).group(1))
    assert subs == parts and tabs == [(p, p, p) for p in parts] and panes == [(p, p, p, p) for p in parts], \
        f"each tab names its panel and each panel its tab: {tabs} {panes} {subs}"
    assert "if (!DESK_SUBS.includes(name)) name = " in _func_src(h, "showDeskSub"), \
        "a stale stored tab never reaches a selector"


def _desk_tabs_js(h, body):
    subs = re.search(r"var DESK_SUBS = (\[[^\]]*\])", h).group(1)
    return _run_js("var DESK_SUBS = " + subs + r""", DESK_SUB_KEY = "k", deskSub = "race", deskMode = null,
    deskSubStored = false, typing = false, kept = {}, writes = [], nav = [];
function store(k, v){ writes.push(v); kept[k] = v; }
function recall(k){ return k in kept ? kept[k] : null; }
function setNav(a, level, why){ if (a === "race") nav.push([level, why]); }
function deskDot(){}
const banners = {};
function setBanner(id, level, msg){ banners[id] = [level, msg]; }
function clearBanner(id){ delete banners[id]; }
function deskEditing(){ return typing; }
const tabs = DESK_SUBS.map(s => ({dataset: {sub: s}, attrs: {}, tabIndex: 0, setAttribute(k, v){ this.attrs[k] = v; }}));
const panes = DESK_SUBS.map(s => ({dataset: {sub: s}, hidden: false}));
const document = {querySelectorAll: sel => sel.includes("button") ? tabs : panes};
const deskTabsEl = {style: {display: ""}};
const $ = sel => sel === "#deskTabs" ? deskTabsEl : null;
const shownSub = () => panes.filter(p => !p.hidden).map(p => p.dataset.sub).join();
const st = (mode, extra) => Object.assign({waiting: 0, events: 0, mode: mode, red: false, dashboard: false,
                                           gaps: false, stale: false}, extra);
""" + "".join(_func_src(h, n) + "\n}\n" for n in ("showDeskSub", "deskState", "deskTabKey")) + body)


def t_the_panel_desk_hides_its_tabs_without_driver_telemetry():
    out = _desk_tabs_js(_html(), """
    deskState(st("race", {telemetry: false})); const off = deskTabsEl.style.display;
    deskState(st("race", {telemetry: true})); console.log(JSON.stringify([off, deskTabsEl.style.display]));""")
    assert json.loads(out) == ["none", ""], f"only the live part stays without driver telemetry: {out}"


def t_the_panel_desk_preselects_qualifying_on_a_switch_only():
    h = _html()
    out = _desk_tabs_js(h, """
const seen = [];
deskState(st("qualifying")); seen.push(shownSub()); deskState(st("race")); seen.push(shownSub());
const fresh = {seen: seen.splice(0), writes: writes.splice(0)};
deskMode = null; deskSubStored = true; kept.k = "corrections"; showDeskSub("corrections", true);
deskState(st("qualifying")); seen.push(shownSub()); deskState(st("race")); seen.push(shownSub());
deskState(st("qualifying")); seen.push(shownSub());
typing = true; deskState(st("race")); seen.push(shownSub()); typing = false;
const auto = writes.splice(0);
showDeskSub("drivers");
console.log(JSON.stringify({fresh, seen, auto, clicked: writes, kept: kept.k,
                            selected: tabs.filter(t => t.attrs["aria-selected"] === "true").map(t => t.dataset.sub),
                            focusable: tabs.filter(t => t.tabIndex === 0).map(t => t.dataset.sub)}));""")
    if out is None:
        return
    got = json.loads(out)
    assert got["fresh"] == {"seen": ["qualifying", "race"], "writes": []}, \
        f"a first load in qualifying without a kept tab opens Qualifying and goes back, storing neither: {got}"
    assert got["seen"] == ["corrections", "corrections", "qualifying", "qualifying"], \
        f"the first poll keeps the stored tab, typing holds the switch: {got['seen']}"
    assert got["auto"] == [] and got["clicked"] == ["drivers"] and got["kept"] == "drivers", \
        f"only the operator's own choice is stored: {got}"
    assert got["selected"] == got["focusable"] == ["drivers"], got
    assert 'a.matches("input, select, textarea")' in _func_src(h, "deskEditing") and \
        'document.querySelector("dialog[open]")' in _func_src(h, "deskEditing")


def t_the_panel_race_label_says_when_the_desk_data_is_stale():
    out = _desk_tabs_js(_html(), """
[st("race", {waiting: 2}), st("race", {red: true}), st("race", {stale: true, red: true}),
 st("race", {gaps: true}), st("race", {gaps: true, waiting: 1}), st("race", {events: 2}), st("race")]
  .forEach(s => deskState(s));
console.log(JSON.stringify({nav}));""")
    if out is None:
        return
    got = json.loads(out)
    assert got["nav"] == [["warn", "2 waiting"], ["live", "red flag"], ["live", "relay not answering"],
                          ["warn", "recording gaps"], ["warn", "1 waiting"], ["", "2 disconnects open"], ["", ""]], \
        f"the Race label shows a stale relay and recording gaps like the desk's trouble dot: {got['nav']}"


def t_the_panel_keeps_the_crash_question_in_view_until_it_is_answered():
    out = _desk_tabs_js(_html(), """
const seen = [];
deskState(st("race", {question: true})); seen.push(JSON.stringify(banners));
deskState(st("race")); seen.push(JSON.stringify(banners));
console.log(JSON.stringify({nav, seen}));""")
    if out is None:
        return
    got = json.loads(out)
    assert got["nav"][0] == ["live", "new crash or same restart?"], f"the Race label asks while the question is open: {got}"
    assert "answer new crash or same restart in the Race area" in got["seen"][0] and got["seen"][1] == "{}", \
        f"a red banner holds until the answer, then clears: {got['seen']}"


def t_the_panel_desk_tabs_follow_the_arrow_keys():
    out = _desk_tabs_js(_html(), """
console.log(JSON.stringify([deskTabKey("race", "ArrowRight"), deskTabKey("setup", "ArrowRight"),
  deskTabKey("race", "ArrowLeft"), deskTabKey("drivers", "Home"), deskTabKey("race", "End"),
  deskTabKey("race", "Enter"), deskTabKey("race", "ArrowRight", true), deskTabKey("race", "End", true)]));""")
    if out is None:
        return
    assert json.loads(out) == ["drivers", "race", "setup", "race", "setup", None, None, None], \
        f"arrows, Home and End move the tab; with Alt, Ctrl or Meta they stay the browser's: {out}"
    h = _html()
    assert 'getElementById("deskTabs").addEventListener("keydown"' in h, "the tab list takes the arrow keys"
    assert "deskTabKey(deskSub, e.key, e.altKey || e.ctrlKey || e.metaKey)" in h, \
        "the handler hands the modifiers over, so Alt+Arrow stays the browser's"


def t_the_program_tile_gives_way_to_the_live_keys():
    out = _run_js(_func_src(_html(), "liveShrink") + """
}
console.log(JSON.stringify([liveShrink(700, 650, 336), liveShrink(700, 700, 336), liveShrink(700, 745, 336),
                            liveShrink(700, 1200, 336), liveShrink(700, 1200, 336, 150)]));""")
    if out is None:
        return
    assert json.loads(out) == [0, 0, 256, 134.4, 150], \
        "no overflow keeps the full tile, an overflow takes its height off, down to 40 % of the width " \
        f"and never below a feed tile: {out}"
    h = _html()
    assert "new ResizeObserver(fitLiveSoon).observe($(\"#liveCol\"));" in h and \
        'document.querySelectorAll("#liveCol > *").forEach(el => new ResizeObserver(fitLiveSoon).observe(el));' in h, \
        "a header row, ARM or a graphic request refits the column"


def t_chat_rail_holds_both_chats_as_sections():
    h = _html()
    rail = _block(h, '<aside class="rail" id="chatRail"', "</aside>")
    _order(rail, 'id="chatBox"', 'id="railSplit"', 'id="bchatBox"')
    assert "<details" not in rail, "a <details> passes no height to its children"
    assert '$("#chatBox").open' not in h, "chat visibility goes through chatVisible()"
    assert h.count("chatVisible()") >= 2
    assert '<button type="button" id="chatDrawerBtn"' in h and 'id="drawerUnread"' in h
    assert '$("#drawerUnread")' in _func_src(h, "chatUpdateBadge"), "the drawer button shows unread too"
    assert 'e.key === "Escape" && document.body.classList.contains("chats-open")) setDrawer(false);' in h, \
        "the open drawer covers its own button, so Escape must close it"
    assert '!e.target.closest("#chatRail, #chatDrawerBtn")' in h, "a click beside the drawer closes it"


def t_rail_split_is_draggable_and_remembered():
    h = _html()
    assert "grid-template-rows:minmax(140px,var(--crew,58fr)) 12px minmax(140px,var(--bcast,42fr))" in h
    assert 'role="separator"' in h and 'tabindex="0"' in _block(h, 'id="railSplit"', "</div>")
    src = _func_src(h, "applySplit")
    assert "Math.min(0.8, Math.max(0.2, r))" in src, "the split is clamped"
    assert 'SPLIT_KEY = "rc_chat_split"' in h


def t_area_and_nav_state_are_remembered_per_browser():
    h = _html()
    assert 'AREA_KEY = "rc_area"' in h and 'NAV_KEY = "rc_nav_collapsed"' in h
    store, recall = _func_src(h, "store"), _func_src(h, "recall")
    assert "try{" in store and "try{" in recall, "storage access must survive private mode"
    assert "store(AREA_KEY, name)" in _func_src(h, "showArea")


def t_area_falls_back_when_hidden():
    h = _html()
    assert "if (!AREAS.includes(name)) return false;" in _func_src(h, "areaAvailable"), \
        "a stored area name must be checked before it reaches a selector"
    src = _func_src(h, "showArea")
    assert 'if (!areaAvailable(name)) name = document.body.classList.contains("solo") ? "graphics" : "handover";' in src


def t_next_moved_into_the_live_column():
    h = _html()
    assert 'FEED_ACTIONS.filter(([label]) => label !== "NEXT")' in h or \
           'FEED_ACTIONS.filter(([label])=>label !== "NEXT")' in h, "NEXT left the feeds bus"
    handler = _block(h, '$("#nextBtn").addEventListener("click"', "});")
    assert 'relayCall(`next?transition=${activeTransition}&duration=' in handler, \
        "the handover cut uses the transition armed in the live column"
    assert "setTimeout(() => { b.disabled = false; }, 3000)" in handler, "double-press guard"


def t_arm_targets_the_off_air_feed_only_in_manual_mode():
    src = _func_src(_html(), "renderLive")
    assert 'd.feeds.A.index <= d.feeds.B.index ? "A" : "B"' in src, "live feed = lower index"
    assert "arm.hidden = !manual || qual || end;" in src
    assert "renderHandover(lf, live, of, off, manual, noLink, end);" in src
    assert ": manual && !armed ? `arm stint ${of.stint}`" in src, "only manual arm asks for ARM in the nav"
    assert "arm.dataset.feed = off;" in src
    assert '$("#nextBtn").classList.toggle("ready", serving && !end);' in src


_HO_HARNESS = r"""
const el = () => ({className: '', textContent: '', hidden: false, kids: [],
                   replaceChildren(...k) { this.kids = k; }, appendChild(k) { this.kids.push(k); },
                   append(...k) { this.kids.push(...k); }, addEventListener() {},
                   get children() { return this.kids; }});
const nodes = {}; const $ = sel => nodes[sel] || (nodes[sel] = el());
const document = {createElement: el};
const schedRows = [], lastPending = [], stintName = () => "";
const lf = {stint: 1, index: 0};
const off = (state, armed) => ({stint: 2, index: 1, state, armed});
const seen = [];
const look = () => seen.push([$("#hoNext").kids[0].textContent, $("#hoArmMode").textContent]);
"""


def t_handover_shows_the_incoming_feed_running_warm_under_auto_arm():
    html = _html()
    assert '<div class="hint" id="hoArmMode"></div>' in _area(html, "handover")
    funcs = "".join(_func_src(html, n) + "\n}\n" for n in ("hoCard", "renderHandover"))
    out = _run_js(_HO_HARNESS + funcs + """
for (const [of, manual, noLink] of [[off('serving', true), false, false], [off('connecting', true), false, false],
                                    [off('idle', true), false, true], [off('serving', true), true, false],
                                    [off('stopped', false), true, false], [off('connecting', true), true, false]]) {
  renderHandover(lf, 'A', of, 'B', manual, noLink, false); look();
}
renderHandover(lf, 'A', off('idle', true), 'B', false, false, true); look();
console.log(JSON.stringify(seen));""")
    if out is None:
        return
    got = json.loads(out)
    auto = "Auto-arm: the next stint's feed runs warm as soon as its link is in the Schedule."
    manual = "Manual arm: ARM the next stint's feed a few minutes before the swap."
    assert got == [["Up next · running warm", auto], ["Up next · warming up", auto],
                   ["Up next · waiting for its link", auto], ["Up next · ready", manual],
                   ["Up next · not armed", manual], ["Up next · starting", manual],
                   ["Up next · end of the schedule", auto]], \
        f"auto-arm names the warm incoming feed, manual keeps its arm states: {got}"


def t_handover_matches_a_submission_by_sheet_row():
    src = _func_src(_html(), "renderHandover")
    assert 'e.target_line === r.sheetRow' in src, "stint labels can repeat; the sheet row cannot"
    assert "const pend = subs.length === 1 ? subs[0] : null;" in src, \
        "two submissions for one row must not be approvable with one click"
    assert "st.textContent = pend ? pend.proposed_url" in src, "the director sees the link before approving"


def t_handover_renders_text_only():
    h = _html()
    for fn in ("renderHandover", "hoCard", "renderLive", "setNav"):
        assert "innerHTML" not in _func_src(h, fn), f"{fn} must not build markup from relay data"


def t_live_column_follows_every_status_poll():
    poll = _func_src(_html(), "relayPoll")
    assert "renderLive(d);" in poll and "renderLive(null);" in poll


def t_solo_hides_handover_and_the_feed_switch():
    h = _html()
    hide = h[h.index("Kind-conditional cut (#307)"):]
    hide = hide[:hide.index("{ display: none !important; }")]
    for sel in ("body.solo #handoverCtl", "body.solo #nextStep", "body.solo #feedsSec"):
        assert sel in hide, f"solo must hide {sel}"
    assert "body.solo #emergencySec" in hide, "solo has no feed pair to switch"
    assert "scnVisSec" not in _func_src(h, "soloLayout"), "solo scenes are macros, raw keys stay in Troubleshoot"
    assert "soloLayout(template);" in _func_src(h, "applySolo")


def t_frame_fills_the_window_without_banners():
    h = _html()
    assert "#banners:empty{display:none}" in h
    assert "grid-row:3}" in _block(h, "  .frame{display:grid", "\n  .frame>"), \
        "with no banner the frame would fall into the auto row and leave the 1fr row empty"


def t_keyboard_shortcuts_are_off_by_default_and_shown_in_the_header():
    h = _html()
    assert '<button type="button" id="kbdBtn" class="kbdbtn" aria-pressed="false"' in h
    assert 'KEYS_KEY = "rc_keys"' in h
    assert _func_src(h, "keysOn").count('recall(KEYS_KEY) === "1"') == 1, "on only after an explicit opt-in"


def t_keyboard_shortcuts_cover_next_and_the_scene_macros_only():
    src = _func_src(_html(), "kbdTarget")
    assert 'if (key === "n")' in src
    assert "/^[1-9]$/.test(key)" in src
    assert 'filter(b => b._m)' in src, "RED FLAG and other toggles get no key"


def t_keyboard_shortcut_needs_a_confirming_second_press():
    h = _html()
    src = _block(h, 'document.addEventListener("keydown", e => {\n  if (!keysOn()', "\n});")
    assert "if (!keysOn() || e.repeat || e.ctrlKey || e.metaKey || e.altKey) return;" in src
    assert 'closest("input, textarea, select, [contenteditable]")' in src, "never while typing"
    assert "kbdArmed.key === key && now - kbdArmed.at <= KEY_CONFIRM_MS" in src
    # The first press only arms; the click happens solely on the confirmed branch.
    assert src.count("btn.click()") == 1
    confirmed = src[src.index("kbdArmed.key === key"):src.index("btn.click()")]
    assert "kbdArm(" not in confirmed


def t_breakpoints():
    h = _html()
    assert 'matchMedia("(min-width:900px) and (max-width:1599px)")' in h, "nav collapses below 1600"
    assert "@media(max-width:1279px)" in h, "chats become a drawer below 1280"
    assert "@media(max-width:899px)" in h, "one column below 900"


def t_scroll_containers_use_a_dark_scrollbar():
    h = _html()
    m = re.search(r"\n  html\{([^}]*)\}", h)
    assert m and "scrollbar-color:var(--edge) var(--panel)" in m.group(1), \
        "every scroll container inherits a dark scrollbar from html, never the light default"


def t_obs_poll_survives_an_input_missing_from_obs():
    html = _html()
    poll = html[html.index("async function obsStatePoll"):]
    poll = poll[:poll.index("renderAir(visState)")]
    assert re.search(r'if \(!a \|\| typeof a\.volumeDb !== "number"\) continue;', poll), \
        "an input OBS lacks (volumeDb null) must be skipped, not throw and paint the OBS LED red"


def t_collapsed_nav_buttons_carry_their_name_as_tooltip():
    html = _html()
    assert re.search(r'\.navbtn"\)\.forEach\(b\s*=>\s*navTitle\(b\)\)', html), \
        "every nav button needs its title set on load"
    fn = html[html.index("function setNav("):]
    fn = fn[:fn.index("\n}\n")]
    assert "navTitle(b)" in fn, "a status reason must reach the tooltip too"
    nt = html[html.index("function navTitle("):]
    nt = nt[:nt.index("\n}\n")]
    assert "aria-label" in nt and "b.title" in nt, "the tooltip doubles as the accessible name"


def t_status_pills_shorten_instead_of_clipping():
    html = _html()
    assert re.search(r"\.strip\.compact \.stl\{display:none\}", html), "compact mode hides the long text"
    assert re.search(r"\.strip:not\(\.compact\) \.sts\{display:none\}", html), "full mode hides the short text"
    assert re.search(r'stopped:\["STOPPED",\s*"",\s*"STOP"\]', html), "each feed state needs a short form"
    assert "new ResizeObserver(fitStrip)" in html, "the strip re-fits when the header width changes"
    levels = re.search(r"const STRIP_LEVELS = (\[.*?\]);\n", html).group(1)
    assert json.loads(levels) == [[], ["compact"], ["compact", "tight"], ["wrap"], ["wrap", "compact"]], \
        "the strip steps down short forms, then tighter pills, then its own row"
    assert re.search(r"header\.stripwrap \.strip\{[^}]*flex:1 0 100%", html), "the last step gives the strip a full row"
    for pill in ('"#stPov"', "statePill("):
        assert pill in html


def t_crew_take_modes_explain_themselves():
    html = _html()
    assert "Crew graphic takes" in html, "the take-mode group needs a heading that says what it controls"
    modes = html[html.index("const TAKE_MODES"):]
    modes = modes[:modes.index("];")]
    assert modes.count("[") == 4 and modes.count('"') >= 18, \
        "each mode needs a key label, a short meaning and a tooltip"
    assert "b.title = help" in html, "the long meaning goes into the key tooltip"


def t_save_clears_a_stale_syncing_state():
    # A save started while the row still shows SYNCING... must drop that state, or
    # the next poll turns a rejected correction into SAVED (review of #async-saves).
    html = _html()
    assert html.count('btn.classList.remove("ok", "syncing")') == 3


def t_the_qualifying_editor_is_a_table_of_every_row():
    h = _html()
    region = _block(h, 'id="qualSched"', "<!-- POV")
    assert 'id="qualBody"' in region and 'id="qualAdd"' in region, "one tr per Qualifying-tab row plus ADD ROW"
    assert 'id="qualRow"' not in h, "the single-row editor is gone"
    row = _func_src(h, "qualRow")
    assert 'tr.dataset.sheetRow = sheetRow' in row and 'data-sheet-row=' in row, \
        "rows are keyed by their physical sheet row, never by position"
    assert 'class="qcls"' in row and 'class="qent"' in row, "Class and Entrants show read-only"
    assert "<input" not in row.split('class="qplan"')[1].split('class="act"')[0], "the plan line is not editable"
    assert "edit them in the" in region and "Sheet" in region, "the hint says where the plan is edited"
    save = _func_src(h, "qualSave")
    assert '"/qualifying/set"' in save and "Number(tr.dataset.sheetRow)" in save, save


def t_the_qualifying_poll_shows_class_entrants_and_the_plan_error():
    out = _run_js(_qual_dom_js() + """
qualPoll().then(() => {
  const rows = [...document.querySelectorAll("#qualBody tr")];
  console.log(JSON.stringify(rows.map(tr => [String(tr.dataset.sheetRow), tr.querySelector(".qn").textContent,
    tr.querySelector(".qcls").textContent, tr.querySelector(".qent").textContent,
    (tr.querySelector(".planerr") || {}).textContent || "", tr.querySelector(".u").value])));
});
""")
    if out is None:
        return
    got = json.loads(out)
    assert got == [["2", "Q1", "GT3", "A", "", "u1"],
                   ["4", "Q2", "", "top 7 of Q9", "an advance rule names only earlier segments: Q9", "u2"]], \
        f"each Qualifying-tab row shows its number, Class, Entrants and plan error: {got}"


def t_the_qualifying_editor_badges_an_advance_row_confirmed_or_awaiting_rc():
    out = _run_js(_qual_dom_js(advance=True) + """
qualPoll().then(() => {
  const rows = [...document.querySelectorAll("#qualBody tr")];
  console.log(JSON.stringify(rows.map(tr => { const b = tr.querySelector(".advbadge");
    return [b.textContent, b.hidden, b.className]; })));
});
""")
    if out is None:
        return
    got = json.loads(out)
    assert got[0][:2] == ["", True], f"a segment without an advance rule has no badge: {got[0]}"
    assert got[1][:2] == ["AWAITING RC", False] and "wait" in got[1][2], got[1]
    assert got[2][:2] == ["CONFIRMED 7", False] and "ok" in got[2][2], got[2]
    assert 'class="advbadge"' in _func_src(_html(), "qualRow"), "the badge sits beside the live badge"


def t_next_asks_before_an_advance_segment_race_control_has_not_confirmed():
    h = _html()
    gate = "async " + _func_src(h, "qualNextOk")
    out = _run_js("""
let relayMode = "qualifying", liveFeed = "A", asked = [], answer = false, served = null, fetched = 0;
const confirm = q => { asked.push(q); return answer; };
const fetch = async () => { fetched++; if (!served) throw new Error("offline"); return {json: async () => served}; };
const sp = (confirmed) => ({stint: "SP", live: "B", advance: {confirmed, count: confirmed ? 7 : 0}});
let qualRows = [{stint: "Q1", live: "A"}, sp(false)];
""" + gate + """
}
(async () => {
  const out = [await qualNextOk()];
  answer = true; out.push(await qualNextOk());
  served = {rows: [{stint: "Q1", live: "A"}, sp(true)]}; answer = false; out.push(await qualNextOk());
  served = {rows: [{stint: "Q1", live: "A"}, sp(false)]}; relayMode = "race"; out.push(await qualNextOk());
  console.log(JSON.stringify([out, asked, fetched]));
})();
""")
    if out is None:
        return
    got, asked, fetched = json.loads(out)
    assert got == [False, True, True, True], f"only an unconfirmed advance row on the off-air feed asks: {got}"
    assert asked == ["Race Control has not confirmed the SP entrants yet. Go on air anyway?"] * 2, asked
    assert fetched == 3, f"each qualifying NEXT reads the rows fresh, race mode reads nothing: {fetched}"
    click = h.split('$("#nextBtn").addEventListener("click", async () => {', 1)[1].split("});", 1)[0]
    assert click.index("b.disabled = true") < click.index("if (!await qualNextOk()){ b.disabled = false; return; }") \
        < click.index("relayCall("), "the question comes before the handover, a No sends nothing"
    assert '$("#nextBtn").hidden = qual && end;' in h, "NEXT shows in qualifying while a next row exists"


def t_the_on_air_label_names_the_qualifying_segment():
    out = _run_js("""
let schedRows = [{name: "Opening"}, {name: "Middle"}];
let qualRows = [{stint: "Q1", live: "A"}, {stint: "Super Pole", live: null}];
""" + _func_src(_html(), "stintName") + "\n" + _func_src(_html(), "onAirLabel") + """
}
const a0 = {index: 0, stint: 1};
console.log(JSON.stringify([onAirLabel(true, a0, "A", 1), onAirLabel(true, a0, "A", 2),
                            onAirLabel(true, {index: 5, stint: 6}, "B", 6), onAirLabel(false, a0, "A", 2),
                            onAirLabel(false, {index: 1, stint: 2}, "B")]));
""")
    if out is None:
        return
    got = json.loads(out)
    assert got[:2] == ["Qualifying · Q1 · Feed A", "Qualifying · Super Pole · Feed A"], \
        f"a segment that continues on the same feed still changes the label: {got}"
    assert got[2] == "Qualifying · Feed B", f"no row, no segment name and no race stint name: {got}"
    assert got[3] == "Stint 2 · Feed A · Middle", f"a race continuation names the stint on air: {got}"
    assert got[4] == "Stint 2 · Feed B · Middle", f"without live_stint the feed's row counts: {got}"
    assert '$("#liveOnAir b").textContent = onAirLabel(qual, lf, live, d.live && d.live.stint);' in _html(), \
        "the row on air is /status live.stint (tests/test_pov.py pins it on a continuation)"


def _qual_dom_js(advance=False):
    """qualRow, qualName, qualSave and qualPoll over a minimal DOM and one /qualifying/data answer;
    with `advance` three rows, the last two of them advance segments."""
    h = _html()
    funcs = "".join(("async " if n in ("qualSave", "qualPoll") else "") + _func_src(h, n) + "\n}\n"
                    for n in ("qualRow", "qualName", "qualSave", "qualPoll"))
    funcs = funcs.replace("function qualName(tr){ return tr.querySelector(\".qn\").textContent || \"row \" + tr.dataset.sheetRow; }\n}\n",
                          "function qualName(tr){ return tr.querySelector(\".qn\").textContent || \"row \" + tr.dataset.sheetRow; }\n")
    return """
class El {
  constructor(tag){ this.tag = tag; this.children = []; this.dataset = {}; this.textContent = ""; this.value = "";
    this.classList = {add(){}, remove(){}, toggle(){}, contains(){ return false; }}; this.hidden = false; this.parent = null; }
  set innerHTML(html){
    this.children = [];
    for (const m of html.matchAll(/<(td|span|select|input|button)[^>]*class="([^"]*)"/g)){
      const c = new El(m[1]); c.className = m[2]; c.parent = this; this.children.push(c);
    }
  }
  appendChild(c){ c.parent = this; this.children.push(c); return c; }
  remove(){ const p = this.parent; if (p) p.children = p.children.filter(x => x !== this); }
  addEventListener(){}
  all(){ return this.children.flatMap(c => [c, ...c.all()]); }
  querySelector(sel){ return this.querySelectorAll(sel)[0] || null; }
  querySelectorAll(sel){
    if (sel === "input,select" || sel === "input,select,button")
      return this.all().filter(c => sel.split(",").includes(c.tag));
    const cls = sel.slice(1);
    return this.all().filter(c => (c.className || "").split(" ").includes(cls));
  }
  contains(){ return false; }
}
const body = new El("tbody"), add = new El("button"), info = new El("div"), sw = new El("button"), box = {open: true};
const document = {
  body: {classList: {contains: () => false}}, activeElement: null,
  createElement: t => new El(t),
  querySelector(sel){ const m = sel.match(/data-sheet-row="(\\d+)"/); return m ? body.children.find(t => t.dataset.sheetRow == m[1]) || null : null; },
  querySelectorAll(sel){ return sel === "#qualBody tr" ? [...body.children] : []; },
};
const $ = s => ({"#qualBody": body, "#qualAdd": add, "#qualInfo": info, "#modeSwitch": sw, "#urlsBox": box})[s];
let qualAvailable = false;
const schedOptions = {streamer: [], stint: []}, SAVE_GUARD_MS = 2500;
const fillSchedSelect = () => {}, applySync = () => {}, log = () => {}, toast = () => {}, syncNow = () => {};
const rowBusy = tr => !!tr.dataset.dirty;
const fetch = async () => ({json: async () => ({available: true, rows: """ + (
        """[{sheetRow: 2, url: "u1", name: "", stint: "Q1", class: "", entrants: "", error: null},
  {sheetRow: 3, url: "u2", name: "", stint: "Q2", class: "", entrants: "top 9 of Q1", error: null,
   advance: {confirmed: false, count: 0}},
  {sheetRow: 4, url: "u3", name: "", stint: "SP", class: "", entrants: "top 7 of Q2", error: null,
   advance: {confirmed: true, count: 7}}]""" if advance else """[
  {sheetRow: 2, url: "u1", name: "", stint: "Q1", class: "GT3", entrants: "A", error: null},
  {sheetRow: 4, url: "u2", name: "", stint: "SP", class: "", entrants: "top 7 of Q9",
   error: "an advance rule names only earlier segments: Q9"}]""") + """, sync_rows: {}})});
let qualRows = [];
""" + funcs


def t_sync_state_reads_sync_rows_and_skips_race_rows_in_qualifying():
    html = _html()
    assert "d.sync_rows" in html                       # rows a save emptied
    assert 'relayMode !== "qualifying"' in html          # race-row states only in race


def t_strip_refits_when_adjacent_content_changes_its_available_width():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('  (Playwright unavailable; rendered strip check runs with visual acceptance)')
        return
    page = _html()
    css = re.search(r'<style>(.*?)</style>', page, re.S).group(1)
    header = re.search(r'<header>.*?</header>', page, re.S).group(0)
    start = page.index('const STRIP_LEVELS')
    end = page.index('/* Event title', start)
    code = 'const $=s=>document.querySelector(s);' + page[start:end]
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            tab = browser.new_page(viewport={'width': 1280, 'height': 800})
            errors = []
            tab.on('pageerror', lambda error: errors.append(str(error)))
            tab.set_content('<style>' + css + '</style><div class="app">' + header + '</div>'
                            '<script>' + code + '</script>')
            tab.evaluate("() => {const b=$('.brand');b.style.flex='0 0 200px';fitStrip();}")
            tab.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            assert tab.evaluate("() => $('.strip').scrollWidth <= $('.strip').clientWidth")
            tab.evaluate("() => {$('.brand').style.flex='0 0 450px';}")
            tab.evaluate("() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
            assert tab.evaluate("() => $('.strip').scrollWidth <= $('.strip').clientWidth"), \
                'status pills must refit when adjacent content shrinks their box without resizing header'
            fitted = tab.evaluate("() => $('header').className + '|' + $('.strip').className")
            tab.evaluate("() => {$('.brand').style.flex='0 0 200px';fitStrip();}")
            assert tab.evaluate("() => $('header').className + '|' + $('.strip').className") == fitted, \
                'more room inside the same window must not step the strip back, or a coming and going pill moves the panel'
            tab.set_viewport_size({'width': 1281, 'height': 800})
            tab.evaluate("() => fitStrip()")
            assert tab.evaluate("() => $('header').className + '|' + $('.strip').className") != fitted, \
                'a window resize fits the strip afresh'
            assert not errors, 'resizing must not create observer loops or script errors'
        finally:
            browser.close()


def t_state_pill_flags_an_ultra_low_latency_feed():
    # Spec 2026-10-17 Part A: an ultra-low-latency source turns its feed pill amber
    # with a ULL tag and a tooltip that says what to ask the commentator. A DOWN
    # feed stays red: the outage outranks the hint.
    html = _html()
    src = _const_line(html, "FEED_STATE") + "\n" + _func_src(html, "statePill") + "\n}\n"
    out = _run_js(src + """
const mk = () => ({className: '', innerHTML: '', title: ''});
const a = mk(), b = mk(), c = mk();
statePill(a, "A", "S3", 3, "serving", false, {ultra_low_latency: true, target_duration_s: 1});
statePill(b, "B", "S4", 3, "serving", false, {ultra_low_latency: false});
statePill(c, "A", "S3", 3, "serving", true, {ultra_low_latency: true, target_duration_s: 1});
console.log(JSON.stringify([a, b, c]));""")
    if out is not None:
        a, b, c = json.loads(out)
        assert a["className"] == "st warn" and "ULL" in a["innerHTML"], a
        assert "Low latency" in a["title"], a
        assert b["className"] == "st ok" and "ULL" not in b["innerHTML"] and b["title"] == "", b
        assert c["className"] == "st air", c


def t_signal_hold_pill_names_the_held_feed():
    # Spec 2026-10-17 Part B: the director sees when the relay covers a stalled feed.
    html = _html()
    _order(html, 'id="stBehind"', 'id="stHold"', 'id="stA"')
    out = _run_js(_func_src(html, "holdPill") + "\n}\n" + """
const el = {hidden: false, b: {textContent: ''}, querySelector() { return this.b; }};
const $ = () => el;
const seen = [];
holdPill({feeds: {A: {signal_hold: {active: true}}, B: {signal_hold: {active: false}}}});
seen.push([el.hidden, el.b.textContent]);
holdPill({feeds: {A: {signal_hold: {active: false}}, B: {}}});
seen.push([el.hidden, el.b.textContent]);
holdPill({solo: true});
seen.push([el.hidden]);
console.log(JSON.stringify(seen));""")
    if out is not None:
        assert json.loads(out) == [[False, "A"], [True, "A"], [True]], out


def t_signal_hold_pill_stays_through_the_settle_and_names_it():
    # #923: the relay keeps the still up after its rejoin until OBS plays smoothly;
    # the pill must not clear while viewers still see the still.
    html = _html()
    out = _run_js(_func_src(html, "holdPill") + "\n}\n" + """
const el = {hidden: true, title: '', b: {textContent: ''}, querySelector() { return this.b; }};
const $ = () => el;
holdPill({feeds: {A: {signal_hold: {active: true, phase: "settling"}}, B: {}}});
console.log(JSON.stringify([el.hidden, el.b.textContent, el.title]));""")
    if out is not None:
        hidden, text, title = json.loads(out)
        assert hidden is False and text == "A" and "returning" in title.lower(), (hidden, text, title)


def _const_line(html, name):
    i = html.index(f"const {name} =")
    return html[i:html.index(";", i) + 1]


def t_the_panels_red_flag_key_points_to_the_question_or_says_why_the_race_was_not_held():
    path = os.path.join(ROOT, "src", "director", "director-panel.html")
    import test_driver_tower as tower
    cases = [{"ok": True, "race": {"crash_question": {"crash": 2}}}, {"ok": True, "race": {"crash_question": None}},
             {"ok": False, "error": "it waits for the line"}, None]
    got = tower._run(tower._function(path, "raceHoldNote") + "\n;console.log(JSON.stringify("
                     + json.dumps(cases) + ".map(raceHoldNote)));")
    if got is None:
        return
    assert got == [["Answer new crash or same restart in the Race area", "warn"], None,
                   ["RED FLAG: race not held: it waits for the line", "err"], None], got
    with open(path, encoding="utf-8") as fh:
        assert "raceHoldNote(d)" in fh.read(), "the RED FLAG key says what the helper says"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
