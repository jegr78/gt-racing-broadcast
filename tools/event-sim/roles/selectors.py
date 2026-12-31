"""Every selector the page roles use, in one place: a page that moves a control changes this
file only. `{name}` parts are filled in by the role. `tests/test_event_sim_roles.py` checks
each id, class, label and button text against the shipped files in `SOURCES`."""

import re


def regex_literal(text):
    """`text` as a literal inside a quoted `text-matches("...")` selector."""
    pattern = re.sub(r"([.*+?^${}()|\[\]\\])", r"\\\1", text)
    return pattern.replace("\\", "\\\\").replace('"', '\\"')


PRODUCER = {
    "track": "#evt-track", "track_option": '#evt-track option[value="{track}"]',
    "track_error": "#evt-track-err",
    "formation": "#evt-race-formation", "finish_mode": "#evt-race-mode", "laps": "#evt-race-laps",
    "race_error": "#evt-race-err",
    "stint": "#stint", "qualifying": "#event-qualifying",
    "start": 'button:has-text("Start event")', "stop": 'button:has-text("Stop event")',
    "confirm": "#cmodal-ok", "confirm_text": "#cmodal-body",
    "job": "#jobchip", "job_log": "#joblog", "summary": "#home-summary", "relay": "#h-relay",
    "view": '.navitem[data-nav="{view}"]',
    "relay_restart": """[data-view="services"] button[onclick="op('relay-restart', true)"]""",
    "graphics_labels": """button[onclick="op('graphics-metadata')"]""",
    "invite": "#evt-invite-text", "timing": "#evt-timing-text",
    "flag_signals": "#prof-flags", "flag_error": "#prof-flags-err",
    "league_ref": "#ls-ref", "league_load": "#ls-load", "league_event": "#ls-event", "league_timing": "#ls-timing",
    "league_title": "#ls-title", "league_error": "#ls-err", "league_races": "#ls-races",
    "report_gen": "#report-gen", "report_frame": "#report-frame", "report_msg": "#report-msg",
    "review_download": "#rr-list a.linkbtn",
    # Telemetry view: the Driver radio setup (src/console/driver-radio.js, an open shadow root).
    "radio_engineer": "#driver-radio-admin #ai-engineer-enabled", "radio_agent": "#driver-radio-admin #ai-engineer-agent",
    "radio_lap_updates": "#driver-radio-admin #lap-updates", "radio_race_reports": "#driver-radio-admin #race-reports",
    "radio_pit_interview": "#driver-radio-admin #pit-interview", "radio_voice": "#driver-radio-admin #voice-enabled",
    "radio_speech": "#driver-radio-admin #speech", "radio_problem": "#driver-radio-admin #problem",
    "radio_save": '#driver-radio-admin #admin-form button[type="submit"]',
    "setup_manage": "#driver-radio-admin #setups summary", "setup_name": "#driver-radio-admin #setup-name",
    "setup_create": "#driver-radio-admin #setup-create",
    "setup_in_use": '#driver-radio-admin #setup-list button[aria-pressed="true"]',
    "setup_session": '#driver-radio-admin #setup-sessions button[aria-pressed="true"]',
    "setup_mode": "#driver-radio-admin #race-mode", "setup_length": "#driver-radio-admin #race-length",
    "setup_stops": "#driver-radio-admin #mandatory-stops", "setup_save": "#driver-radio-admin #setup-save",
    "setup_problem": "#driver-radio-admin #setup-problem",
    "recordings_refresh": 'button[onclick="tmLoad()"]', "recordings": "#tm-replay-recording option",
    "recordings_error": "#tm-err",
    # The race review file the producer opens from the Report view's download.
    "moments": "#moments tr", "moment_kind": "#moment-kind", "moment_show": "#moments tr:nth-child({n}) button",
}

DIRECTOR = {
    "area": '.navbtn[data-area="{area}"]',
    "approve": '#hoUpcoming .hrow:has-text("{stint}") button:has-text("APPROVE")',
    "handover_row": '#hoUpcoming .hrow:has-text("{stint}")',
    "submission": '#subsBody tr:has(td.rn:text-is("{stint}"))',
    "submission_approve": '#subsBody tr:has(td.rn:text-is("{stint}")) button.approve',
    "schedule_url": '#schedBody tr:has(select.st option:checked[value="{stint}"]) input.u',
    "schedule_save": '#schedBody tr:has(select.st option:checked[value="{stint}"]) button.save',
    "schedule_local": '#schedBody tr:has(select.st option:checked[value="{stint}"]) .syncbadge',
    "up_next": "#hoNext .hk", "next": "#nextBtn", "next_ready": "#nextBtn.ready", "next_sub": "#nextSub",
    "on_air": "#liveOnAir", "next_step": "#nextStepText",
    "scene": '#pgmBus button.k:text-matches("(^|[a-z]){scene}$")',
    "media": '#pgmBus button.k[title="{source}"]',   # the caption is the asset's label, the title its source
    "red_flag": "#pgmBus button.redflag", "live": "#liveCol",
    "arm": "#armBtn", "arm_feed": '#feedQuality button.armbtn[data-feed="{feed}"][data-on="{on}"]',
    "banner": "#banners .banner", "health": "#stHealth",
    "pov_name": "#povName", "pov_url": "#povUrl", "pov_save": "#povSave", "pov_local": "#povSync",
    "pov_feed": '#feedsBus button.k:has-text("POV {word}")',
    "live_timing": '#scnVisBus button.k:has-text("LIVE TIMING")',
    "quali_result": '#scnVisBus button.k:has-text("QUALI RESULT")',
    "desk_tab": '#deskTabs button[data-sub="{sub}"]', "links": "#driverBox .mono.grow",
    "dashboard": '#driverBox button[data-label="Show dashboard"]',   # data-label keeps the first text
    "input": '#driverBox input[aria-label="{label}"]',
    "cue_target": "#cueTarget", "cue_level": "#cueLevel", "cue_text": "#cueText", "cue_send": "#cueSend",
    "chat_name": "#chatName", "chat_text": "#chatInput", "chat_send": "#chatSendBtn", "chat_log": "#chatLog",
    "graphic": ':is(#gfxBus, #gfxPreRaceBus, #gfxGridTopBus, #gfxGridBus) button.k:has-text("{name}")',
    "graphic_in": ':is(#gfxBus, #gfxPreRaceBus, #gfxGridTopBus, #gfxGridBus) '
                  'button.k:has(.tag:text-is("{scene}")):has-text("{name}")',
    "pov": '#scnVisBus button.k:has-text("POV")',
    "telemetry": '#scnVisBus button.k:has-text("TELEMETRY")', "rec": '#scnVisBus button.k:has-text("REC")',
    "hud_field": 'select[data-setup="{field}"]',
    "simulcast": "#partSimulcast .simchip", "league_state": "#leagueState",
    "league_graphic": "#leagueGfx", "league_take": "#leagueTake",
    "league_widget": '#leagueWidgets .lwrow:has(.lwname:has-text("{title} (")) button',
    "mode_switch": "#modeSwitch", "mode_chip": "#modeChip",
    "part_button": "#partActionBtn", "part_status": "#partStatus", "part_phrase": "#partModalPhrase",
    "part_input": "#partModalInput", "part_confirm": "#partModalConfirm",
    "timer_set": '#timerBus button.k:has-text("SET…")', "timer_info": "#timerInfo",
    "timer_key": '#timerBus button.k:has-text("{label}")',
}

RACE_CONTROL = {
    "area": '.navbtn[data-area="{area}"]', "live": "#liveCol",
    "waiting": ".dd .req.waiting",
    "waiting_name": ".dd .req.waiting strong",
    "request": '.dd .req.waiting:has(strong[title="{name}"])',
    "request_entry": '.dd .req.waiting select[aria-label="Entry of {name}"]',
    "request_stint": '.dd .req.waiting select[aria-label="Stint of {name}"]',
    "request_approve": '.dd .req.waiting:has(strong[title="{name}"]) button[data-label="Approve"]',
    "request_reject": '.dd .req.waiting:has(strong[title="{name}"]) button[data-label="Reject"]',
    "approved": '.dd .reqs-ok .req:has(strong[title="{name}"]) span.grow',   # "entry · stint"
    "compound": '.dd select[aria-label="Tyre compound of {entry}"]',
    "tyre_changed": '.dd tr:has(select[aria-label="Tyre compound of {entry}"]) button[data-label="Tyres changed"]',
    "tyre_kept": '.dd tr:has(select[aria-label="Tyre compound of {entry}"]) button[data-label="No change"]',
    "dc_confirm": '.dd tr:has(div:text-is("{entry}")) button[data-label="Confirm DC"]:not([hidden])',
    "dc_withdraw": '.dd tr:has(div:text-is("{entry}")) button[data-label="Withdraw DC"]:not([hidden])',
    "dc_standings": '.dd tr:has(div:text-is("{entry}")) button[data-label="Show standings"]',
    "early_anchor": '.dd .early select[aria-label="Count the change of {entry}"]',
    "early_change": '.dd .early .row:has(select[aria-label="Count the change of {entry}"]) button[data-label="Change now"]',
    "early_keep": '.dd .early .row:has(select[aria-label="Count the change of {entry}"]) button[data-label="Keep old car"]',
    "event_offset": '.dd tr:has(div:text-is("{entry}")) select[aria-label="Seconds before the last packet"]',
    "snapshot_rows": "#rows tr",   # the frozen standings Show standings opens in a new tab
    "snapshot_use": "#use", "snapshot_ask": "#ask", "snapshot_yes": "#yes", "snapshot_note": "#note",
    "tyre_entries": '.dd tr:has(select[aria-label^="Tyre compound of "]) > td:first-child',
    "button": '.dd button[data-label="{label}"]',
    "select": '.dd select[aria-label="{label}"]',
    "input": '.dd input[aria-label="{label}"]',
    "status": '.dd .msg.cur[role="status"]',
    "go_window": ".ddgo:not([hidden]):not(.min)",   # the GO countdowns window, open
    "go_button": '.ddgo button[data-label="{label}"]',   # the Qualifying area has a Set time too
    "restart_point": ".dd .restart .lapline",
    "lap_line": ".dd .lapline", "links": ".dd .mono.grow",
    "note_target": "#rcTarget", "note_text": "#rcText", "note_send": "#rcSend", "note_message": "#rcMsg",
}

COMMENTATOR = {
    "area": '.navbtn[data-area="{area}"]', "live": "#liveCol", "rows": "#timing tbody tr:not(.cls)",
    "tally": "#tally", "card": "#submitCard", "stint": "#subStint", "url": "#subUrl",
    "submit": "#subBtn", "message": "#subMsg", "pending": "#subPending",
    "chat_text": "#chatin", "chat_send": "#chatsend", "chat_log": "#chatlog",
}

# The Driver Radio desk (src/console/driver-radio.js): the question after a pit stop.
RADIO = {"question": "#driver-radio #ask p", "answer": '#driver-radio #ask button[data-answer="{value}"]'}

VIEWER = {"rows": "#timing tbody tr", "session": "#session", "state": "#state",
             "fastest": "#fastest", "class_filter": "#class-filter", "league": "#league"}

DRIVER = {"entry": "#entry", "entry_option": '#entry option[value="{entry}"]', "segment": "#segment",
          "segments": '#segment option:not([value=""])',
          "name": "#name", "register": "#register", "error": "#err", "command": "#cmd",
          "commands": "#runSec code"}

# The Telemetry Sender's dashboard page (src/relay/sender-dashboard.html).
DASHBOARD = {"tab": '.tabs button[data-view="{view}"]', "status": "#status",
             "chip": '#status .chip[data-key="{chip}"]', "sheet": "#sheet", "done": "#close-settings",
             "pref": '.seg[data-pref="{pref}"] button[data-value="{value}"]',
             "widget": '#widget-list button[data-id="{id}"]',
             "lan": "#lan-switch", "lan_box": "#lan-box", "qr": "#lan-qr", "lan_url": "#lan-url",
             "fwd_input": "#fwd-input", "fwd_add": "#fwd-button", "fwd_targets": "#fwd-list .fwd-target",
             "log_lines": "#log-lines > div",
             "fuel_per_lap": '#{view} .fuel .tw-stat:has-text("Per lap") .tw-v',
             "units_note": "#units-note", "lan_note": "#lan-note", "fwd_note": "#fwd-note"}

# The OBS media source each Intro, Trailer and Outro key plays (the panel's MEDIA_SCENE_ASSETS).
MEDIA = {"intro": "Intro Video", "trailer": "Trailer Video", "outro": "Outro Video"}

# The driver desk's button and field labels (src/console/driver-desk.js), by what they do.
DESK = {
    "final_lap": "Final lap",
    "formation_lap": "Formation Lap",
    "finish": "Finish",
    "red_flag": "RED FLAG",
    "release": "Restart released",
    "safety_car": "SAFETY CAR",
    "vsc": "VSC",
    "bring_in": " IN",
    "end_race": "End race: frozen result",
    "flag_event": "RED FLAG",
    "swap_first": "First car to swap",
    "swap_second": "Second car to swap",
    "swap": "Swap",
    "crash_new": "New crash",
    "crash_repeat": "Same restart again",
    "restart_at_flag": "Restart point: state at RED FLAG",
    "restart_stint": "Restart stint",
    "restart_tyres": "Tyres at the restart",
    "retire_entry": "Entry to retire",
    "retire": "Retire (DNF)",
    "undo_retire": "Undo DNF",
    "name_entry": "Entry whose driver name to change",
    "name_driver": "Driver whose name to change",
    "name_text": "Shown driver name",
    "set_name": "Set name",
    "show_compound": "Show compound",
    "show_fuel": "Show fuel",
    "dc_entry": "Car that disconnected",
    "dc_when": "When the car disconnected",
    "dc": "Record DC",
    "rejoin_entry": "Team to rejoin",
    "rejoin": "Mark rejoin",
    "go_open": "GO countdowns",
    "go_entry": "Car to count down",
    "go_seconds": "Seconds after the reference",
    "go_set": "Set time",
    "go_minimize": "Minimize",
    "class_laps": "Lap count of ",
    "estimate_entry": "Entry to estimate",
    "estimate_side": "Behind or ahead of the reference",
    "estimate_ref": "Reference entry",
    "estimate_seconds": "Seconds from the reference",
    "estimate": "Set estimate",
    "correct_entry": "Entry to correct",
    "correct_metres": "Distance correction in metres",
    "correct_pits": "Pit stop correction",
    "correct_reason": "Reason",
    "correct": "Apply correction",
    "quali_entry": "Qualifying entry",
    "quali_time": "Qualifying time",
    "set_time": "Set time",
    "add_lap": "Add lap",
    "advance_entry": "{entry} advances to {segment}",
    "advance_add": "Add a team to {segment}",
    "advance_add_button": "Add to {segment}",
    "advance_confirm": "Confirm {segment} entrants",
    "approve": "Approve",
    "approve_all": "Approve all waiting",
    "reject": "Reject",
    "race_start": "Race start",
    "show_standings": "Show standings",
    "dashboard_show": "Show dashboard",
    "dashboard_hide": "Hide dashboard",
    "confirm_prefix": "Confirm ",
    "side_ahead": "ahead of",
    "side_behind": "behind",
}

# The live-column controls `fit` waits for and fails without, by label (a label may run on).
LIVE_REQUIRED = {"DIRECTOR": ("NEXT", "CUT", "FADE", "STINGER"),
                 "RACE_CONTROL": (DESK["red_flag"], DESK["final_lap"], DESK["finish"]),
                 "COMMENTATOR": ("Hide", "Ready", "Wrap me up?", "Send")}

# What a screenshot of any page blacks out: the invite and timing links, a driver's sender commands.
LINKS = ("#evt-invite-text", "#evt-timing-text", ".dd .mono.grow", "#runSec code")

# Visible once the page works.
# The solo panel hides the Next step, so it is ready once its live column shows.
READY = {"PRODUCER": "#evt-track", "DIRECTOR": "body:not(.solo) #nextBtn, body.solo #liveCol", "RACE_CONTROL": "#liveCol",
         "COMMENTATOR": "#tally", "VIEWER": "#timing", "DRIVER": "#register", "RADIO": "#driver-radio #engineer-body",
         "DASHBOARD": "#status", "TERMINAL": "#screen"}

SOURCES = {
    "PRODUCER": ("src/ui/control-center.html", "src/scripts/race_review_page.py", "src/console/driver-radio.js"),
    "DIRECTOR": ("src/director/director-panel.html", "src/console/driver-desk.js"),
    "RACE_CONTROL": ("src/racecontrol/race-control.html", "src/console/driver-desk.js",
                     "src/console/race-snapshot.html"),
    "COMMENTATOR": ("src/cockpit/cockpit.html",),
    "VIEWER": ("src/console/timing.html",),
    "RADIO": ("src/console/driver-radio.html", "src/console/driver-radio.js"),
    "DRIVER": ("src/console/drive.html",),
    "DASHBOARD": ("src/relay/sender-dashboard.html", "src/ui/telemetry-widgets.js"),
    "TERMINAL": ("tools/event-sim/terminal.py",),
}
