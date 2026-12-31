/* Driver telemetry controls shared by the Race Control desk and the Director Panel
   (#1114, #1115). DriverDesk.mount(root, {base, fullRedFlag, dashboardToggle, onState})
   polls the relay and renders: the invite link, the race with its finish and red flag
   controls, the race recording with its disconnect events, corrections, estimates for
   quiet cars, retirements (DNF), shown driver names, rejoin and change overrides, the
   dashboard's delay, fastest lap and qualifying corrections (plus its on-air switch with
   dashboardToggle), and the senders with readiness, reassign and disconnect, and the
   drivers' registrations to approve. Each part (SLOTS) goes into root's
   [data-desk="<part>"] mount point (#1267); onState gets deskState() after every poll.
   `base` prefixes every route: "/race-control" on the desk (its fetch shim adds
   /console), "" on the panel. Every text goes in through textContent. */
(function () {
  "use strict";
  var CSS = [
    ".dd-notele .dd-tele{display:none!important}",
    ".dd{display:flex;flex-direction:column;gap:12px;padding:10px 12px;font-size:13px;color:var(--ink,#e8eaed)}",
    ".dd .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}",
    ".dd .grow{flex:1 1 auto;min-width:0}",
    ".dd .mono{font-family:var(--mono,ui-monospace,monospace);font-size:12px;overflow-wrap:anywhere}",
    ".dd .muted{color:var(--muted,#9aa0a6)}",
    ".dd .nowrap{white-space:nowrap}",
    ".dd button,.dd select,.dd input{background:var(--panel-2,#1b1f25);color:var(--ink,#e8eaed);border:1px solid var(--edge,#2a2f37);",
    "border-radius:6px;padding:5px 9px;font:inherit}",
    ".dd button{cursor:pointer}.dd button:hover{border-color:var(--ink,#e8eaed)}",
    ".dd button:disabled{opacity:.5;cursor:default}",
    ".dd button.warn{border-color:#ffb454;color:#ffb454}",
    ".dd button.alarm{border-color:#ff4d5e;color:#ff4d5e;font-weight:600}",
    ".dd button.armed{background:#ff4d5e;color:#fff}",
    ".dd button.sc{border-color:#ffd361;color:#ffd361;font-weight:600}",
    ".dd button.sc.on{background:#ffd361;color:#15181d}",
    ".dd .row.red .muted{flex:1 1 100%}",
    ".dd .row.restart-choice>*{flex:1 1 0;min-width:0}",
    ".dd .row.hud-msg .pick{flex:1 1 100%;display:flex;gap:8px}.dd .row.hud-msg .pick select{flex:1 1 0;min-width:0}",
    ".dd .due{border:1px solid #ffb454;color:#ffb454;border-radius:6px;padding:6px 9px}",
    ".dd .floorwarn{color:#ffb454}",
    ".dd input[type=number]{width:6.5em}",
    ".dd input[type=text]{width:9em}.dd input[type=text].wide{width:13em}",
    ".dd input[type=text].grow{width:auto;flex:1 1 12em}",
    ".dd input[type=checkbox]{width:auto;margin:0;padding:0}",
    ".dd label.check{display:inline-flex;align-items:center;gap:6px;cursor:pointer}",
    ".dd table{width:100%;border-collapse:collapse}",
    ".dd th,.dd td{text-align:left;padding:4px 6px;border-bottom:1px solid var(--edge,#2a2f37);vertical-align:middle;",
    "color:var(--ink,#e8eaed)}",
    ".dd th{color:var(--muted,#9aa0a6);font-weight:500;font-size:12px}",
    ".dd td.num{font-family:var(--mono,ui-monospace,monospace);text-align:right;white-space:nowrap}",
    ".dd td.num.lap{white-space:normal}",
    ".dd .tbl{overflow-x:auto}",
    ".dd .race th,.dd .race td{padding:4px}.dd .pills{display:flex;flex-wrap:wrap;gap:3px}",
    ".dd td.sets{padding-left:8px}.dd td.sets .pills{align-items:center;gap:2px 6px}",
    ".dd .pill{display:inline-block;white-space:nowrap;border-radius:9px;padding:1px 7px;font-size:11px;border:1px solid var(--edge,#2a2f37)}",
    ".dd .pill.ok{border-color:#3ecf6e;color:#3ecf6e}",
    ".dd .pill.bad{border-color:#ff4d5e;color:#ff4d5e}",
    ".dd .pill.amb{border-color:#ffb454;color:#ffb454}",
    ".dd .banner{border:1px solid #ff4d5e;color:#ff4d5e;border-radius:6px;padding:6px 9px}",
    ".dd .ask{display:flex;flex-direction:column;gap:8px;border:2px solid #ff4d5e;border-radius:8px;padding:10px 12px;",
    "background:rgba(255,77,94,.12)}.dd .ask strong{color:#ff4d5e;font-size:15px}",
    ".dd .big{min-height:44px;font-size:14px}.dd .ask button.big{flex:1 1 12em}",
    ".dd .ask .early{display:flex;flex-direction:column;gap:6px}.dd .ask .early button.big{flex:0 0 auto}",
    ".dd .restart{display:flex;flex-direction:column;gap:6px;border:1px solid #ff4d5e;border-radius:8px;padding:8px 10px}",
    ".dd .grid{display:flex;flex-direction:column;gap:6px;border:1px solid var(--edge,#2a2f37);border-radius:8px;padding:8px 10px}",
    ".dd .grid .swap select.big{min-width:0}.dd .grid th.num,.dd .restart th.num{text-align:right}.dd .swap select.big{flex:1 1 9em}.dd .swap button.big{flex:0 0 auto;min-width:7em}",
    ".dd .msg{min-height:1.2em;font-size:12px}.dd .msg.err{color:#ff4d5e}",
    ".dd>.msg.part{position:sticky;top:0;z-index:1;min-height:0;padding:4px 0;background:var(--panel,#14171c)}",
    ".dd>.msg.part:empty{display:none}",
    ".dd .stale{opacity:.45}",
    ".dd .req{display:flex;flex-direction:column;gap:4px;padding:6px 0;border-bottom:1px solid var(--edge,#2a2f37)}",
    ".dd .req .row{gap:6px}.dd .req .muted{font-size:12px}.dd .reqs-ok summary{cursor:pointer;padding:4px 0}",
    ".dd .req>.row>.grow{flex:1 1 0}.dd .evpart{display:flex;flex-direction:column;gap:inherit}",
    // A waiting request is one line; its label stays for screen readers.
    ".dd .req.waiting{padding-top:4px;padding-bottom:4px}.dd .req .sr{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}",
    ".dd .req.waiting>.edit{flex-wrap:nowrap;gap:4px}.dd .req.waiting>.edit input,.dd .req.waiting>.edit select{min-width:0;font-size:13px;padding-left:7px;padding-right:2px}",
    // The entry takes the room: its number at the end tells the teams apart.
    ".dd .req.waiting>.edit input{flex:0 1 92px}.dd .req.waiting>.edit select{flex:0 1 82px}.dd .req.waiting>.edit select:first-of-type{flex:1 1 170px}.dd .req.waiting>.edit button{flex:none;padding-left:8px;padding-right:8px}",
    "@media (max-width:600px){.dd .req.waiting>.edit{flex-wrap:wrap}.dd .req.waiting>.edit input,.dd .req.waiting>.edit select{flex:1 1 40%}}",
    ".dd .req.waiting{border-left:3px solid #ffb454;padding-left:8px}",
    ".dd div.wait{display:flex;align-items:center;gap:8px;border:2px solid #ffb454;border-radius:8px;padding:6px 10px;",
    "background:rgba(255,180,84,.12)}.dd div.wait strong{color:#ffb454;flex:1 1 0;min-width:0}",
    ".dd button.go{border-color:#3ecf6e;color:#3ecf6e}",
    ".dd button.go.armed{border-color:#ff4d5e;color:#fff}",
    ".dd [hidden]{display:none!important}",
    // The GO countdowns' window over the desk (#1436).
    ".dd.ddgo{position:fixed;right:12px;bottom:12px;z-index:60;width:min(540px,calc(100vw - 24px));max-height:70vh;",
    "overflow:auto;gap:8px;background:var(--panel,#14171c);border:2px solid #ffb454;border-radius:10px;",
    "box-shadow:0 8px 30px rgba(0,0,0,.55)}",
    ".dd.ddgo[hidden]{display:none!important}",
    ".ddgo.min{max-height:none;overflow:visible}.ddgo.min .gobody{display:none}",
    ".ddgo .gohead{display:flex;align-items:center;gap:8px}.ddgo .gohead strong{flex:1 1 auto;color:#ffb454;font-size:14px}",
    ".ddgo .gobody{display:flex;flex-direction:column;gap:8px}",
    ".ddgo td.t{font-family:var(--mono,ui-monospace,monospace);font-size:28px;font-weight:700;text-align:right;",
    "white-space:nowrap;min-width:3.6em}.ddgo td.t small{display:block;font-size:11px;font-weight:400;color:var(--muted,#9aa0a6)}",
    ".ddgo tr.last td.t{color:#ffb454}.ddgo tr.go td.t{color:#3ecf6e;animation:ddgoflash .5s steps(2) infinite}",
    ".ddgo tr.early td.t{color:#ff4d5e;font-size:16px}.ddgo tr.done td.t,.ddgo tr.wait td.t{color:var(--muted,#9aa0a6)}",
    ".ddgo tr.done td.t{font-size:16px}.ddgo td.act .row{gap:4px;justify-content:flex-end;flex-wrap:nowrap}",
    ".ddgo input[type=number]{width:6.5em}",
    ".ddgo td.act{width:1%;white-space:nowrap}.ddgo button{white-space:nowrap}.ddgo td.t small{white-space:normal}",
    "@keyframes ddgoflash{50%{opacity:.25}}",
    ".dd.ddgo{box-sizing:border-box}",
    // As wide as the chat column: the seconds beside the name, the controls below.
    ".ddgo.narrow table,.ddgo.narrow tbody{display:block}.ddgo.narrow tr{display:grid;",
    "grid-template-columns:minmax(0,1fr) auto;border-bottom:1px solid var(--edge,#2a2f37)}.ddgo.narrow td{border-bottom:0}",
    ".ddgo.narrow td.act{grid-column:1 / -1;width:auto;display:flex;flex-wrap:wrap;gap:4px}",
    ".ddgo.narrow td.act input[type=number]{width:4.5em}.ddgo.narrow button{padding-left:8px;padding-right:8px}",
    "@media (max-width:600px){.ddgo table,.ddgo tbody{display:block}.ddgo tr{display:grid;",
    "grid-template-columns:minmax(0,1fr) auto;border-bottom:1px solid var(--edge,#2a2f37)}.ddgo td{border-bottom:0}",
    ".ddgo td.act{grid-column:1 / -1;width:auto;white-space:normal}",
    ".ddgo td.act .row{justify-content:flex-start;display:inline-flex;flex-wrap:wrap}}",
    ".dd select{width:auto;max-width:100%}",
    ".dd .send select{width:100%;min-width:0}",
    ".dd a.btn{background:var(--panel-2,#1b1f25);color:var(--ink,#e8eaed);border:1px solid var(--edge,#2a2f37);",
    "border-radius:6px;padding:5px 9px;text-decoration:none}.dd a.btn:hover{border-color:var(--ink,#e8eaed)}",
    ".dd .rec{display:inline-block;width:9px;height:9px;border-radius:50%;background:var(--muted,#9aa0a6)}",
    ".dd .rec.on{background:#ff4d5e}",
    ".dd td.logo{width:30px;padding-right:0}.dd td.logo img{display:block;width:28px;height:20px;box-sizing:border-box;",
    "padding:1px;border-radius:3px;background:#f2f4f7;object-fit:contain}",
    ".dd tr.cls td{background:var(--panel-2,#1b1f25);font-weight:600}",
    ".dd tr.cls .lap{margin-left:8px;color:var(--muted,#9aa0a6);font-weight:400;font-family:var(--mono,ui-monospace,monospace)}",
    ".dd td.fl{color:#c49bff;font-weight:600}.dd td.pb{color:#4fdc74;font-weight:600}",
    ".dd .lapline{margin:4px 0;font-weight:600;font-family:var(--mono,ui-monospace,monospace)}.dd .lapline:empty{display:none}",
    ".dd h3{margin:4px 0 0;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted,#9aa0a6)}",
    // A phone stacks each disconnect event: entry and state, then its controls across the width.
    "@media (max-width:600px){.dd table.ev,.dd table.ev tbody{display:block}.dd table.ev thead{display:none}",
    ".dd table.ev tr{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);",
    "border-bottom:1px solid var(--edge,#2a2f37)}.dd table.ev td{border-bottom:0}",
    ".dd table.ev td.act,.dd table.ev td[colspan]{grid-column:1 / -1}",
    ".dd table.ev td.act .row>*{flex:1 1 0;min-height:44px}}"
  ].join("");

  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") n.textContent = attrs[k];
      else if (k === "cls") n.className = attrs[k];
      else if (k.slice(0, 2) === "on") n.addEventListener(k.slice(2), attrs[k]);
      else n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }
  function opt(value, label, sel) {
    var o = el("option", {value: value, text: label});
    if (sel) o.selected = true;
    return o;
  }
  function secs(v) { return typeof v !== "number" ? "" : (v < 60 ? v.toFixed(1) : Math.floor(v / 60) + ":" + (v % 60).toFixed(1).padStart(4, "0")); }
  // The whole name if it fits; else the first name as an initial; else cut with an ellipsis.
  function fitName(name, max) {
    var s = String(name || "").trim();
    if (s.length <= max) return s;
    var parts = s.split(/\s+/);
    if (parts.length > 1) {
      s = parts[0].charAt(0) + ". " + parts.slice(1).join(" ");
      if (s.length <= max) return s;
    }
    return s.slice(0, max - 1) + "\u2026";
  }
  var NAME_MAX = 10;       // the race table's driver line
  var NAME_LIST_MAX = 16;  // events, readiness, senders and the fastest lap
  var STATUS = {racing: ["", ""], box: ["Box", "amb"], no_data: ["No data", "bad"], dc: ["DC", "bad"],
                est: ["EST", "amb"], waiting: ["Waiting", ""], red_flag: ["Red flag", "bad"],
                no_sender: ["No sender", ""], retired: ["DNF", "bad"]};
  var ACTIONS = {correct: "correction", final_lap: "Final lap", finish: "Finish", reset: "reset",
                 race_start_arm: "Race start armed", race_start: "Race started (first race lap)",
                 race_start_unlock: "Race start unlocked",
                 red_flag: "RED FLAG", safety_car: "Safety Car", flag: "Flag", restart_mode: "restart mode", release: "restart released",
                 red_flag_question: "RED FLAG (new crash or same restart?)", restart_point: "restart point",
                 restart_stint: "restart stint", red_flag_end: "race ended under the red flag",
                 restart_order: "restart order", go_time: "GO countdown time", go_start: "GO countdown started",
                 go_given: "GO given", go_out: "box exit ending a GO countdown",
                 rejoin: "rejoin", change: "change override", settings: "settings",
                 early_exit: "early box exit", early_exit_dismiss: "early box exit dismissed",
                 session_doubt: "possible new session", session_new: "new session confirmed", session_same: "same session confirmed",
                 reassign: "reassign", disconnect: "disconnect", red_flag_cover_down: "cover down",
                 fastest: "fastest lap", quali: "qualifying time", quali_lap: "qualifying lap", compound: "tyre compound",
                 quali_advance: "segment entrants confirmed", quali_advance_clear: "segment entrants withdrawn",
                 restart_tyres: "restart tyres", tyre_set: "tyre set",
                 recording_start: "recording start", recording_stop: "recording stop",
                 dc_confirm: "DC confirmed", dc_dismiss: "DC dismissed", dc_hand: "DC recorded by hand",
                 estimate: "estimate", estimate_end: "estimate ended", retire: "retirement",
                 driver_name: "driver name", class_laps: "class lap count",
                 driver_approve: "driver approved", driver_correct: "driver corrected",
                 driver_reject: "driver rejected", driver_reject_pending: "all waiting drivers rejected"};
  var EVENT_STATES = {suspected: ["Suspected DC", "bad"], dropout: ["Dropout", "amb"],
                      confirmed: ["Confirmed DC", "bad"], dismissed: ["Dismissed", ""],
                      red_flag: ["Red flag", "bad"]};
  var OFFSETS = [5, 10, 15, 20, 30];
  var ANCHORS = [["exit", "from the next car's box exit"], ["stop", "from the old car's box stop"], ["now", "from now"]];
  var SOUND_KEY = "racecast.desk.dcSound";
  function loadSound() { try { return localStorage.getItem(SOUND_KEY) === "1"; } catch (e) { return false; } }
  function saveSound(on) { try { localStorage.setItem(SOUND_KEY, on ? "1" : "0"); } catch (e) { /* private mode */ } }
  var COMPOUNDS = [["", "—"], ["RS", "RS Racing Soft"], ["RM", "RM Racing Medium"], ["RH", "RH Racing Hard"],
                   ["I", "I Intermediate"], ["W", "W Wet"]];

  function lapTime(ms) {
    if (typeof ms !== "number" || ms <= 0) return "";
    var m = Math.floor(ms / 60000), s = (ms % 60000) / 1000;
    return m + ":" + s.toFixed(3).padStart(6, "0");
  }
  // "1:58.412" or "58.412" -> milliseconds; NaN when it is no lap time.
  function parseLap(text) {
    var t = String(text || "").trim().match(/^(?:(\d{1,2}):)?(\d{1,2}(?:\.\d{1,3})?)$/);
    if (!t) return NaN;
    return Math.round(((t[1] ? parseInt(t[1], 10) : 0) * 60 + parseFloat(t[2])) * 1000);
  }

  // The named classes whose lap count the desk sets: the first runs on the race's count, the unclassed on none.
  // The classes with a lap count field: every named class, in a stable order.
  function lapClasses(r) { return Array.isArray(r.lap_classes) ? r.lap_classes.filter(Boolean) : []; }
  // o[cls], matched like the relay matches a Sheet header: case and spacing do not count.
  function classValue(o, cls) {
    var want = String(cls).split(/\s+/).join(" ").toLowerCase();
    var key = Object.keys(o || {}).filter(function (k) { return k.split(/\s+/).join(" ").toLowerCase() === want; })[0];
    return key === undefined ? undefined : o[key];
  }
  // The named classes whose fastest lap the desk can set or clear; none outside class mode.
  function flClasses(r) { return (Array.isArray(r.classes) ? r.classes : []).filter(Boolean); }
  // The fastest lap of a desk scope: the race's, or with a class only that class's.
  function scopedFastest(r, cls) {
    if (!cls) return r.fastest || null;
    var f = r.class_fastest || {};
    return Object.prototype.hasOwnProperty.call(f, cls) && f[cls] ? f[cls] : null;
  }
  // The entries the fastest-lap form offers: a class only its own.
  function flEntries(r, cls) {
    return (r.entries || []).filter(function (e) { return !cls || e.class === cls; })
      .map(function (e) { return e.entry; });
  }
  function fastestBody(cls, body) { return cls ? Object.assign({class: cls}, body) : body; }
  // "+N L" and the exact time when there is one; a narrow desk wraps only between the two.
  function lappedText(laps, time) {
    return "+" + laps + "\u00a0L" + (typeof time === "number" ? " \u00b7\u00a0" + secs(time) : "");
  }
  // The estimate route's body; `side` is the row's "behind" or "ahead" choice.
  function estimateBody(entry, ref, seconds, side) {
    return {entry: entry, ref: ref, seconds: seconds, ahead: side === "ahead"};
  }
  function estimateText(est) {
    return est.seconds + " s " + (est.ahead ? "ahead of " : "behind ") + est.ref;
  }
  // A race row's exact interval, also for a car a lap behind the car ahead.
  function intervalTime(e, grouped) { return grouped ? e.class_interval_time_s : e.interval_time_s; }
  // A race row's Gap cell; grouped rows read laps down within the class.
  function gapCell(e, grouped, i, k) {
    if (grouped) {
      return {text: e.class_lapped ? lappedText(e.class_lapped, e.class_gap_time_s) : (k ? secs(e.class_gap_s) : ""),
              lap: !!e.class_lapped};
    }
    return {text: e.lapped ? lappedText(e.lapped, e.gap_time_s) : (i ? secs(e.gap_s) : ""),
            lap: !!e.lapped};
  }
  // The note over the qualifying table, with why the qualifying result is not saved.
  // GO countdowns (#1436): the seconds left `elapsed` seconds after the poll that gave the row.
  function goLeft(row, elapsed) {
    return row.state === "running" && typeof row.left_s === "number" ? row.left_s - elapsed : null;
  }
  var GO_LAST_S = 10;   // the last seconds before the GO are coloured
  // The big time of a row and its phase: wait, run, last, go, early, done.
  function goShow(row, left) {
    if (row.state === "out") return {text: row.early ? "Out early" : "Out", phase: row.early ? "early" : "done", sub: ""};
    if (row.state === "given") return {text: "GO given", phase: "done", sub: ""};
    if (row.noref && left === null) return {text: "Manual GO", phase: "wait", sub: "no reference car"};
    if (left === null) {
      return {text: typeof row.seconds === "number" ? secs(row.seconds) : "--", phase: "wait",
              sub: row.state === "running" ? "enter a time" : "waits for the reference"};
    }
    if (left <= 0) return {text: "GO", phase: "go", sub: "+" + secs(-left)};
    return {text: secs(left), phase: left <= GO_LAST_S ? "last" : "run", sub: "of " + secs(row.seconds)};
  }
  function goKey(row) { return row.kind + "\u0000" + row.entry; }
  // The countdowns still to run; a key the window has not seen opens it again.
  function goActive(rows) {
    var out = {};
    rows.forEach(function (r) { if (r.state === "pending" || r.state === "running") out[goKey(r)] = true; });
    return out;
  }
  function goFresh(active, before) {
    return Object.keys(active).some(function (k) { return !before[k]; });
  }
  // The help beside the rejoin form: the car's last gap to its class leader, else to the leader.
  function goGapHelp(row) {
    if (!row) return "";
    var gap = typeof row.class_gap_time_s === "number" ? row.class_gap_time_s : row.gap_time_s;
    return typeof gap === "number" ? "Last gap " + secs(gap) + " s" +
      (typeof row.class_gap_time_s === "number" && row["class"] ? " to the " + row["class"] + " leader" : "") +
      "; Show standings in Events gives it at the DC." : "Show standings in Events gives its gap at the DC.";
  }
  var GO_SOUND_KEY = "racecast.desk.goSound";

  function towerDelayText(td) {
    if (!td || typeof td.served_s !== "number") return "";
    var text = (td.feed ? "Tower follows Feed " + td.feed + ": " : "Tower uses the set delay: ") +
      td.served_s.toFixed(1) + " s";
    if (td.feed && typeof td.correction_s === "number")
      text += " (synced " + (td.correction_s >= 0 ? "+" : "") + td.correction_s.toFixed(1) + " s)";
    if (typeof td.target_s === "number" && td.target_s !== td.served_s) text += ", gliding to " + td.target_s.toFixed(1) + " s";
    return text;
  }

  function publicFloorText(pf) {
    if (!pf || typeof pf.floor_s !== "number" || typeof pf.min_s !== "number") return "";
    var tower = Math.max(0, pf.min_s - pf.floor_s - pf.buffer_s);
    var parts = "tower " + tower.toFixed(1) + " + broadcast " + pf.floor_s.toFixed(1) + " + buffer " +
      pf.buffer_s.toFixed(1) + " s";
    return pf.warn
      ? "The public timing can run ahead of the broadcast: set the public delay to at least " +
        pf.min_s.toFixed(1) + " s (" + parts + ")."
      : "League broadcast latency " + pf.floor_s.toFixed(1) + " s; the public delay needs at least " +
        pf.min_s.toFixed(1) + " s (" + parts + ").";
  }

  function qualiRaceNote(r) {
    var note = "Qualifying: the times are under Qualifying.";
    if (r.quali_result_unsaved === "no_layout") note += " Qualifying result not saved: pick the track layout to save it.";
    return note;
  }
  // The race laps driven against the count, and GT7's lap of the lobby on air; in qualifying the segment.
  function lapText(r) {
    if (r.mode === "qualifying") {
      if (/qualifying/i.test(r.segment || "")) return r.segment;   // the segment names it already
      return "Qualifying" + (r.segment ? " \u00b7 " + r.segment : "");
    }
    var lap = r.lap || {}, parts = [];
    if (typeof lap.leader === "number") parts.push("Race lap " + lap.leader + (typeof lap.count === "number" ? " / " + lap.count : ""));
    var count = lobbyCount(r);
    if (typeof r.lobby_lap === "number") parts.push("Lobby lap " + r.lobby_lap + (count ? " / " + count : ""));
    return parts.join(" \u00b7 ");
  }
  // The lap count of the field lobby's stint (lobby k runs stint k), or null.
  function lobbyCount(r) {
    var on = typeof r.lobby === "number" ? (r.stints || [])[r.lobby - 1] : null;
    return on && typeof on.laps === "number" ? on.laps : null;
  }
  // The restart panel's rows in Race Control's order; a delay only under staggered release.
  function restartRows(restart, mode) {
    var places = restart && Array.isArray(restart.places) ? restart.places : [];
    return places.map(function (p, i) {
      return {place: i + 1, entry: String(p.entry), laps: typeof p.laps === "number" ? String(p.laps) : "",
              distance: typeof p.distance_m === "number" ? (p.distance_m / 1000).toFixed(3) + " km" : "",
              delay: mode !== "neutralise" && typeof p.delay_s === "number" ? "+" + secs(p.delay_s) : "",
              dc: p.dc === true, estimated: p.estimated === true};
    });
  }
  // The whole order with `a` and `b` exchanged; unchanged for an unknown car or the same car twice.
  function swapOrder(order, a, b) {
    var out = (order || []).slice(), i = out.indexOf(a), j = out.indexOf(b);
    if (i < 0 || j < 0) return out;
    out[i] = b;
    out[j] = a;
    return out;
  }
  // The revision a swap was picked on: the first pick fixes it until both picks are cleared.
  function pickRev(prev, a, b, cur) {
    if (!a && !b) return null;
    return prev !== null && prev !== undefined ? prev : cur;
  }
  // The restart-order body for a swap, or null when nothing would change or the order is fixed;
  // `rev` is the revision the cars were picked on, so a reorder in between answers 409.
  function swapBody(restart, a, b, rev) {
    if (!restart || !restart.open || !Array.isArray(restart.places)) return null;
    var order = restart.places.map(function (p) { return p.entry; });
    var next = swapOrder(order, a, b);
    if (next.join("\n") === order.join("\n")) return null;
    return {order: next, rev: typeof rev === "number" ? rev : restart.rev, crash: restart.crash};
  }
  // The grid's rows; in a multiclass race (`r.classes`) each with its class and colour.
  function gridRows(grid, r) {
    var quali = (grid && grid.quali) || {}, cls = {};
    if (r && Array.isArray(r.classes) && r.classes.length) {
      (r.entries || []).forEach(function (e) { if (e.class) cls[e.entry] = e.class; });
    }
    var colors = (r && r.class_colors) || {};
    return (grid && Array.isArray(grid.order) ? grid.order : []).map(function (entry, i) {
      var c = cls[entry] || "";
      return {place: i + 1, entry: entry, quali: lapTime(quali[entry]), cls: c, color: (c && colors[c]) || ""};
    });
  }
  // Where the grid order comes from: [text, pill class].
  function gridTag(grid) {
    var source = grid && grid.source;
    return source === "qualifying" ? ["Qualifying", "ok"] : ["No qualifying", ""];
  }
  // The grid shows while the race waits with cars on the roster; under a red flag before the
  // start the restart order applies instead.
  function gridShown(r) {
    var g = r && r.grid, cars = g && Array.isArray(g.order) ? g.order.length : 0;
    return {panel: cars > 0, held: cars > 0 && !!r.red_flag};
  }
  // The restart panel shows under the flag and through the hold after it; swaps only while the order is open.
  function restartShown(r) {
    var g = r && r.restart;
    return {panel: !!(g && (r.red_flag || g.hold)), swap: !!(g && r.red_flag && g.open)};
  }
  // Race Control may end the race under the red flag until a car of the restart left its box.
  function endShown(r) {
    return !!(r && r.red_flag && r.restart && r.restart.end_ok === true);
  }
  // After the frozen end nothing is held, so RED FLAG goes; after a plain finish it stays.
  function redFlagShown(r) {
    return !(r && r.result_frozen === true);
  }
  // The restart's stint, its own or the next, while the next may be chosen; open until a car of the restart left its box.
  function stintChoice(restart) {
    if (!restart || typeof restart.stint !== "number" || !(restart.next_ok || restart.next)) return null;
    return {items: [["same", "Restart in stint " + restart.stint], ["next", "Restart in stint " + (restart.stint + 1)]],
            value: restart.next ? "next" : "same", open: !restart.fixed};
  }
  // Which moment the restart grid holds; `time` is the picked moment as the desk's clock reads it.
  function pointText(restart, time) {
    return restart && restart.point_wall != null ? "Restart point: " + time + " by " + restart.point_by
      : "Restart point: state at RED FLAG";
  }
  // What a RED FLAG press says, `full` on the Race Control desk: held, the crash question it opened, or why the race was not held.
  function redFlagNote(d, full) {
    var ask = "Answer below: new crash or same restart again";
    var asks = !!(d && d.race && d.race.crash_question);
    if (!full) return {text: asks ? ask : "Race held for a red flag", error: false};
    var miss = [];
    if (!d.cover) miss.push("cover: " + (d.note || "not raised"));
    if (d.banner !== "ok") miss.push("banner: " + d.banner);
    if (d.race_error) miss.push("race not held: " + d.race_error);
    if (d.flag && d.flag !== "ok") miss.push("flag: " + d.flag);
    var hint = d.flag_hint ? "; " + d.flag_hint : "";
    if (!miss.length) return {text: "RED FLAG: " + (asks ? "banner and cover up. " + ask : "banner, cover and race held") + hint, error: false};
    return {text: "RED FLAG: " + miss.join("; ") + (asks ? ". " + ask : d.race_error ? "" : "; race held"), error: true};
  }
  // The SAFETY CAR and VSC buttons (#1579): one click sends that kind out, the next brings it in.
  function safetyCarView(sc, kind) {
    var SC_NAMES = {sc: "Safety Car", vsc: "VSC"};
    var out = sc ? (sc.kind || "sc") : null, label = kind === "vsc" ? "VSC" : "SAFETY CAR";
    if (out === kind) return {label: label + " IN", on: true, title: SC_NAMES[kind] + " out, sent by " + sc.by};
    return {label: label, on: false,
            title: "Send the " + SC_NAMES[kind] + " out" + (out ? ", it replaces the " + SC_NAMES[out] : "")};
  }
  // What a SAFETY CAR or VSC press says: what went on air, what failed, and as a hint what the league's Sheet lacks.
  function safetyCarNote(d, on, kind) {
    var SC_NAMES = {sc: "Safety Car", vsc: "VSC"};
    var problems = (d && d.problems) || [], hints = (d && d.hints) || [], name = SC_NAMES[kind] || SC_NAMES.sc;
    if (!on) return {text: name + " in" + (problems.length ? "; green flag: " + problems.join("; ") : ""),
                     error: problems.length > 0};
    var shown = ((d.race && d.race.safety_car) || {}).shown || [];
    var names = shown.map(function (p) { return p === "graphic" ? "flag graphic" : "HUD flag"; });
    if (problems.length) return {text: name + " out" + (names.length ? ": " + names.join(" and ") + ";" : ",") +
                                       " not on air: " + problems.join("; "), error: true};
    if (hints.length) return {text: name + " out: " + (names.join(" and ") || "recorded") + "; " + hints.join("; "), error: false};
    return {text: name + " out: " + (names.length ? names.join(" and ") : "recorded, nothing on air by the league's choice"),
            error: false};
  }
  // What Restart released says on the Race Control desk once the relay answered the cover's lowering.
  function releaseNote(d) {
    if (!d) return {text: "Restart released; cover and banner unchanged: the relay refused or did not answer", error: true};
    var miss = [], error = false;
    if (!d.cover && d.note === "not raised from this desk") miss.push("cover: not raised from this desk, left as it is");
    else if (!d.cover) { miss.push("cover: " + (d.note || "not lowered")); error = true; }
    if (d.banner !== "ok" && d.banner !== "not raised here") { miss.push("banner: " + d.banner); error = true; }
    if (d.flag && d.flag !== "ok") { miss.push("green flag: " + d.flag); error = true; }
    return {text: "Restart released" + (miss.length ? "; " + miss.join("; ") : ""), error: error};
  }
  // True while a select or an input inside `box` has the focus; a button keeps the focus after a click and holds nothing.
  function editing(box) {
    var a = document.activeElement;
    return !!a && (a.tagName === "SELECT" || a.tagName === "INPUT") && box.contains(a);
  }
  // Runs `fn` one round at a time; calls during a round queue exactly one more round after it.
  function serial(fn) {
    var running = null, again = false;
    function run() {
      if (running) { again = true; return running; }
      running = Promise.resolve().then(fn).catch(function (e) { console.error(e); }).then(function () {
        running = null;
        if (again) { again = false; run(); }
      });
      return running;
    }
    run.busy = function () { return !!running; };
    return run;
  }
  // Whether a 2 s tick polls: never over a running round, every third tick while the relay stays away.
  function pollDue(busy, stale, tick) {
    return !busy && (!stale || tick % 3 === 0);
  }
  // The teams whose next car left its box before the old car stood: Race Control decides each.
  function earlyMarks(r) {
    return ((r && r.entries) || []).filter(function (e) { return e.early_exit; }).map(function (e) {
      return {entry: e.entry, conn: e.early_exit.conn, driver: e.early_exit.driver, anchors: e.early_exit.anchors || []};
    });
  }
  // The teams whose GT7 data looks like a new session without proof: Race Control decides each.
  function sessionDoubts(r) {
    return ((r && r.entries) || []).filter(function (e) { return e.session_doubt; }).map(function (e) {
      return {entry: e.entry, lap: e.session_doubt.lap};
    });
  }
  // A hand DC Race Control may still withdraw: confirmed, its car not back, its race not reset.
  function handOpen(ev) {
    return !!(ev && ev.hand && ev.state === "confirmed" && ev.returned == null && !ev.reset_at);
  }
  // The snapshot page `offset` seconds before an event; a red flag's link names its crash for Use for restart.
  function snapshotLink(ev, offset) {
    return "/drivers/snapshot?time=" + encodeURIComponent((ev.last_packet - offset).toFixed(1)) +
      (ev.kind === "red_flag" && Number.isInteger(ev.crash) ? "&restart=" + ev.crash : "");
  }
  // The race rows under their class: [{name, color, lap, laps, rows}] in class order; one group named null outside class mode.
  function classGroups(r) {
    var rows = r.entries || [], names = Array.isArray(r.classes) ? r.classes : [];
    if (!names.length) return [{name: null, rows: rows}];
    var lap = r.class_lap || {}, counts = r.class_count || {}, colors = r.class_colors || {};
    var lobby = r.class_lobby_lap || {}, lobbyLaps = r.class_laps || {}, first = names.filter(Boolean)[0];
    function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k) && typeof o[k] === "number" ? o[k] : null; }
    return names.map(function (n) {
      var c = Object.prototype.hasOwnProperty.call(colors, n) ? colors[n] : "";
      var count = own(lobbyLaps, n);
      return {name: n, lap: own(lap, n), laps: own(counts, n), lobby: own(lobby, n),
              lobbyLaps: count !== null || !n ? count : n === first ? lobbyCount(r) : null,
              color: typeof c === "string" && /^(#[0-9a-fA-F]{3,8}|(rgb|hsl)a?\([0-9a-zA-Z.,%\s\/]+\)|[a-zA-Z]{3,20})$/.test(c) ? c : "",
              rows: rows.filter(function (e) { return (e.class == null ? "" : e.class) === n; })};
    });
  }

  // The segment's qualifying corrections and added laps, for the line under the form.
  function qualiNote(fixed, added) {
    var q = fixed || {}, a = added || {}, parts = [];
    if (Object.keys(q).length) parts.push("Corrected: " + Object.keys(q).map(function (e) {
      return e + " " + (q[e] === null ? "deleted" : lapTime(q[e]));
    }).join(", "));
    if (Object.keys(a).length) parts.push("Added laps: " + Object.keys(a).map(function (e) {
      return e + " last " + lapTime(a[e].last) + ", best " + lapTime(a[e].best);
    }).join(", "));
    return parts.join(" \u00b7 ");
  }
  function plusMs(ms) { return typeof ms === "number" ? "+" + (ms / 1000).toFixed(3) : ""; }
  // Whether an advance list differs from the proposal, in its teams or their order.
  function advanceDiffers(list, proposal) {
    var a = list || [], b = proposal || [];
    return a.length !== b.length || a.some(function (e, i) { return e !== b[i]; });
  }
  // Race Control's draft of an advance list: the confirmed list, else the proposal, each team
  // checked. An untouched draft follows a new proposal; an edited one stays until it is confirmed.
  function advanceDraft(item, old) {
    var base = JSON.stringify([item.proposal || [], item.confirmed || null]);
    if (old && (old.base === base || old.dirty || old.editing)) return old;
    var list = (item.confirmed || item.proposal || []).slice();
    return {base: base, list: list, off: [], dirty: false, editing: false};
  }
  // What the box shows: the draft's teams in order, the teams of the class left to add, the
  // checked list it would confirm and whether that differs from the proposal.
  function advanceView(item, draft) {
    var picked = draft.list.filter(function (e) { return draft.off.indexOf(e) < 0; });
    return {rows: draft.list.map(function (e) { return {entry: e, on: draft.off.indexOf(e) < 0}; }),
            add: (item.entries || []).filter(function (e) { return draft.list.indexOf(e) < 0; }),
            picked: picked, differs: advanceDiffers(picked, item.proposal),
            editing: !item.confirmed || draft.editing};
  }
  // The qualifying rows under their class, as classGroups does for the race.
  function qualiGroups(r) {
    var rows = r.qualifying || [], list = Array.isArray(r.quali_classes) ? r.quali_classes : [];
    if (!list.length) return [{name: null, rows: rows}];
    return list.map(function (c) {
      var color = typeof c.color === "string" && /^(#[0-9a-fA-F]{3,8}|(rgb|hsl)a?\([0-9a-zA-Z.,%\s\/]+\)|[a-zA-Z]{3,20})$/.test(c.color) ? c.color : "";
      return {name: c.name, color: color, lap: null,
              rows: rows.filter(function (e) { return (e.class == null ? "" : e.class) === c.name; })};
    });
  }
  // A qualifying row's cells; `k` is its place in the group. The last lap's mark is "fl" for P1's
  // (its class's) best, "pb" for a personal best.
  function qualiCells(e, grouped, k) {
    var gap = grouped ? e.class_gap_ms : e.gap_ms, interval = grouped ? e.class_interval_ms : e.interval_ms;
    var best = typeof e.best_ms === "number";
    return {pos: String(grouped ? e.class_pos : e.pos), best: lapTime(e.best_ms), bestFl: best && !k,
            gap: k ? plusMs(gap) : best ? "Pole" : "", interval: k ? plusMs(interval) : "", last: lapTime(e.last_lap_ms),
            mark: best && e.last_lap_ms === e.best_ms ? (k ? "pb" : "fl") : ""};
  }

  var logoFailed = {};   // brand key -> when its logo last failed to load
  // The entry's brand logo; a missing one leaves the cell empty for a minute.
  function logoCell(e) {
    var td = el("td", {cls: "logo"});
    var key = /^[a-z0-9-]{1,64}$/.test(e.brand || "") ? e.brand : "";
    if (!key || Date.now() - (logoFailed[key] || -Infinity) < 60000) return td;
    var img = el("img", {alt: e.brand_name || "", title: e.brand_name || ""});
    img.onerror = function () { logoFailed[key] = Date.now(); img.remove(); };
    img.src = (window.RC_API ? window.RC_API("/drivers/brand/" + key) : "/drivers/brand/" + key);
    td.appendChild(img);
    return td;
  }

  // Waiting requests first, each group oldest first; rejected ones leave the list.
  function requestRows(reqs) {
    var rank = {pending: 0, approved: 1};
    return (reqs || []).filter(function (r) { return Object.prototype.hasOwnProperty.call(rank, r.status); })
      .sort(function (a, b) { return rank[a.status] - rank[b.status] || a.ts - b.ts; });
  }
  // The Live column's notice: how many registrations wait; they are compared and approved in Drivers.
  function waitingTitle(reqs) {
    var n = (reqs || []).filter(function (r) { return r.status === "pending"; }).length;
    return n ? n + (n === 1 ? " driver waits" : " drivers wait") + " for approval" : "";
  }
  // Requests that share name, entry and stint with another open one: {conn: true}.
  function duplicates(reqs) {
    var seen = Object.create(null), out = Object.create(null);
    (reqs || []).forEach(function (r) {
      if (r.status === "rejected" || r.disconnected) return;
      var k = [r.name, r.entry, r.segment || ""].join("\u0000");
      (seen[k] = seen[k] || []).push(r.conn);
    });
    Object.keys(seen).forEach(function (k) {
      if (seen[k].length > 1) seen[k].forEach(function (c) { out[c] = true; });
    });
    return out;
  }
  // A request's pill; a disconnected code is refused until the driver registers again.
  function requestState(r) {
    if (r.status === "pending") return ["waiting", "amb"];
    return r.disconnected ? ["disconnected", "bad"] : ["approved", "ok"];
  }
  // The approve or correct body: the desk's draft over what the request holds.
  function requestBody(rec, draft, multi) {
    var d = draft || {};
    var body = {conn: rec.conn, entry: d.entry || rec.entry,
                name: typeof d.name === "string" ? d.name.trim() : rec.name};
    if (multi) body.segment = d.segment || rec.segment;
    return body;
  }
  // The status line after Approve all waiting: the count and why each skipped request still waits.
  function approveAllSummary(d) {
    var n = (d.approved || []).length, skipped = d.skipped || [];
    var text = n ? n + (n === 1 ? " driver approved" : " drivers approved") : "No driver approved";
    if (!skipped.length) return text;
    return text + "; " + skipped.length + " still waiting: " + skipped.map(function (s) {
      return s.name + " (" + s.reason + ")";
    }).join(", ");
  }
  // The Approve all body: the waiting requests as listed, each as its Approve would send it.
  function approveAllBody(reqs, drafts, multi) {
    return {requests: requestRows(reqs).filter(function (r) { return r.status === "pending"; })
      .map(function (r) { return requestBody(r, drafts[r.conn], multi); })};
  }
  // A readiness cell as [text, pill class] pairs; a pending driver never counts as a sender.
  function readyPills(senders, max) {
    var live = senders.filter(function (s) { return s.live; });
    var waiting = senders.filter(function (s) { return s.approval === "pending"; });
    var pills = [];
    if (live.length) pills.push([live.map(function (x) { return fitName(x.name, max || 16); }).join(", "), "ok"]);
    else if (senders.some(function (s) { return s.connected; })) pills.push(["quiet", "amb"]);
    else if (senders.some(function (s) { return s.approval === "approved"; })) pills.push(["approved, no data", "amb"]);
    else if (senders.some(function (s) { return s.approval === "disconnected"; })) pills.push(["disconnected", "bad"]);
    else if (!waiting.length) pills.push(["no sender", "bad"]);
    waiting.forEach(function (s) { pills.push([fitName(s.name, max || 16) + ": pending", "amb"]); });
    return pills;
  }
  // Two clicks for anything that changes the race for everyone: the first arms the button
  // for 4 s and disarms any other, the second on the same key runs `fn`. A button rebuilt
  // with the armed key takes over the armed state, so a row re-render keeps the confirm.
  function arming() {
    var cur = null;   // {key, btn, timer}
    function show(btn, on) {
      if (on) btn.classList.add("armed"); else btn.classList.remove("armed");
      btn.textContent = (on ? "Confirm " : "") + btn.dataset.label;
    }
    function disarm() {
      if (!cur) return;
      clearTimeout(cur.timer);
      show(cur.btn, false);
      cur = null;
    }
    return function (btn, key, fn) {
      if (cur && cur.key === key) {
        show(cur.btn, false);
        cur.btn = btn;
        show(btn, true);
      }
      btn.addEventListener("click", function () {
        if (cur && cur.key === key) { disarm(); fn(); return; }
        disarm();
        show(btn, true);
        var mine = {key: key, btn: btn, timer: 0};
        mine.timer = setTimeout(function () { if (cur === mine) disarm(); }, 4000);
        cur = mine;
      });
    };
  }
  // Puts `rows` into `body` in order, moving only rows out of place, so a focused control keeps its focus.
  function placeRows(body, rows) {
    Array.prototype.slice.call(body.children).forEach(function (tr) {
      if (rows.indexOf(tr) < 0) body.removeChild(tr);
    });
    rows.forEach(function (tr, i) {
      if (body.children[i] !== tr) body.insertBefore(tr, body.children[i] || null);
    });
  }
  // A sender row's pill.
  function senderState(s) {
    if (s.live) return ["live", "ok"];
    if (s.connected) return ["quiet", "bad"];
    if (s.approval === "disconnected") return ["disconnected", "bad"];
    return s.approval === "pending" ? ["pending", "amb"] : ["approved, no data", "amb"];
  }

  // The track map's cars: the race rows in running order, in qualifying the rows by best lap.
  function mapCars(r) {
    if (r.mode === "qualifying") return r.qualifying || [];
    var colors = r.class_colors || {};
    return (r.entries || []).map(function (e, i) {
      return Object.assign({}, e, {pos: i + 1, class_color: colors[e.class] || ""});
    });
  }

  // The desk's parts, each rendered into the page's [data-desk="<part>"] mount point.
  var SLOTS = ["live", "race", "drivers", "corrections", "qualifying", "dashboard", "setup", "trouble"];
  var TELE_SLOTS = ["race", "drivers", "corrections", "qualifying", "dashboard", "setup"];
  function deskSlots(root) {
    var out = {};
    SLOTS.forEach(function (name) {
      var host = root.querySelector('[data-desk="' + name + '"]');
      if (host) out[name] = host;
    });
    return out;
  }
  // The last good answer of each poll; a failed poll (null) keeps it, so a relay hiccup never reads as the race mode.
  function remember(seen, race, rec, reqs) {
    return {race: race || seen.race, rec: rec || seen.rec, reqs: reqs || seen.reqs};
  }
  // A suspicion of a crash is no open disconnect while a red flag is out.
  function crashHeld(ev, race) {
    return !!(race && race.red_flag) && ev.red_flag_event != null;
  }

  // What the page's navigation marks: requests waiting, open disconnects, a stale relay.
  function deskState(race, rec, reqs, stale) {
    var r = race || {};
    var events = (rec && rec.events) || [];
    return {waiting: requestRows(reqs && reqs.requests).filter(function (q) { return q.status === "pending"; }).length,
            events: events.filter(function (ev) {
              return (ev.state === "suspected" || ev.state === "dropout") && !crashHeld(ev, race); }).length,
            mode: r.mode || "race", red: !!r.red_flag, dashboard: !!(r.settings && r.settings.visible),
            gaps: !!(rec && ((rec.dropped || 0) + (rec.failed || 0))), stale: !!stale, question: !!r.crash_question,
            telemetry: r.driver_telemetry !== false};
  }

  // What onState gets: nothing until the race answered once, so a failed first poll never
  // reads as race mode.
  function deskReport(seen, stale) {
    return seen.race ? deskState(seen.race, seen.rec, seen.reqs, stale) : null;
  }

  function mount(root, opts) {
    var base = (opts && opts.base) || "";
    var fullRedFlag = !!(opts && opts.fullRedFlag);
    var dashboardToggle = !!(opts && opts.dashboardToggle);
    var unlockStart = !!(opts && opts.unlockStart);   // the director's desk
    var onState = (opts && opts.onState) || null;
    var openDrivers = (opts && opts.openDrivers) || null;
    if (!document.getElementById("dd-style")) {
      document.head.appendChild(el("style", {id: "dd-style", text: CSS}));
    }
    var state = {race: null, ready: null, invite: null};
    // The track map (track-map.js), only on a page with an [data-track-map] SVG.
    var mapSvg = root.querySelector("[data-track-map]");
    var map = mapSvg && window.TrackMap ? window.TrackMap.create(mapSvg) : null;
    var seen = {race: null, rec: null, reqs: null};
    // A status line per part: an action's answer shows in the part it was pressed in.
    var msgs = {}, part = "live";
    SLOTS.forEach(function (name) { msgs[name] = el("div", {cls: "msg" + (name === "live" ? "" : " part"), role: "status"}); });
    // Shown after STALE_POLLS failed polls: decisions must not rest on frozen gaps.
    var staleNote = el("div", {cls: "msg err", role: "alert"});
    staleNote.hidden = true;
    var STALE_POLLS = 3;
    var PIT_HINT = "A stop counts once GT7 stepped the car on in the pit lane, a few seconds after its stand. " +
      "Correct it with the pit correction.";
    var SETS_HINT = "Tyre sets per compound: the start, each lobby change, a restart set to a new set and " +
      "each pit stop Race Control confirmed as a tyre change.";
    function say(text, err, where) {
      var to = msgs[where || part];
      SLOTS.forEach(function (name) { if (msgs[name] !== to) { msgs[name].classList.remove("cur"); msgs[name].textContent = ""; } });
      to.textContent = text || "";
      to.className = "msg cur" + (to === msgs.live ? "" : " part") + (err ? " err" : "");
    }

    // A GET poll gives up after this; an action waits for its answer, since a slow one may still succeed.
    var POLL_TIMEOUT_MS = 4000;
    async function call(path, body, quiet, where, conflict) {
      var abort = body === undefined ? new AbortController() : null;
      var timer = abort ? setTimeout(function () { abort.abort(); }, POLL_TIMEOUT_MS) : 0;
      try {
        var r = await fetch(base + path, {method: body === undefined ? "GET" : "POST",
          headers: body === undefined ? {} : {"Content-Type": "application/json"},
          body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store",
          signal: abort ? abort.signal : undefined});
        var d = await r.json().catch(function () { return {}; });
        clearTimeout(timer);
        if (abort && abort.signal.aborted) throw new Error("poll timed out");   // a body cut off mid-read is no answer
        if (r.status === 409 && conflict) {
          say(conflict, true, where);
          refresh();
          return null;
        }
        if (!r.ok || d.ok === false) {
          if (!quiet) say(d.error || ("request failed (" + r.status + ")"), true, where);
          return null;
        }
        return d;
      } catch (e) { clearTimeout(timer); if (!quiet) say("relay not reachable", true, where); return null; }
    }
    async function act(path, body, done, conflict) {
      var where = part;
      var d = await call(path, body || {}, false, where, conflict);
      if (d && typeof done === "function") done = done(d);
      if (d) { say(done || "", false, where); refresh(); }
      return d;
    }
    var armed = arming();
    function button(label, cls, key, fn) {
      var b = el("button", {type: "button", cls: cls || "", text: label});
      b.dataset.label = label;
      if (key) armed(b, key, fn); else b.addEventListener("click", fn);
      return b;
    }

    // -- invite and last change ---------------------------------------------------
    var inviteText = el("span", {cls: "mono grow", text: "-"});
    var copyBtn = button("Copy", "", null, function () {
      if (!state.invite) return;
      (navigator.clipboard ? navigator.clipboard.writeText(state.invite) : Promise.reject())
        .then(function () { say("Invite link copied"); }, function () { say("Copy it by hand", true); });
    });
    var timingText = el("span", {cls: "mono grow", text: "-"});
    var timingCopy = button("Copy", "", null, function () {
      if (!state.timing) return;
      (navigator.clipboard ? navigator.clipboard.writeText(state.timing) : Promise.reject())
        .then(function () { say("Timing link copied"); }, function () { say("Copy it by hand", true); });
    });
    var lastChange = el("div", {cls: "muted"});

    // -- race controls ------------------------------------------------------------
    var mode = el("select", {"aria-label": "How the race finishes"},
                  [opt("laps", "Finish after laps"), opt("time", "Timed: Final lap by hand")]);
    var laps = el("input", {type: "number", min: "1", max: "999", placeholder: "laps", "aria-label": "Lap count"});
    mode.addEventListener("change", function () { act("/drivers/race/settings", {finish_mode: mode.value}, "Finish mode saved"); });
    laps.addEventListener("change", function () {
      var n = parseInt(laps.value, 10);
      act("/drivers/race/settings", {lap_count: isFinite(n) ? n : null}, "Lap count saved");
    });
    // A single lobby's lap count per class after the first: an event setting, no Sheet.
    var classLapRow = el("div", {cls: "row", hidden: ""});
    var classLapIn = Object.create(null);
    var classLapKey = null;
    function renderClassLaps(r, show) {
      var names = show ? lapClasses(r) : [];
      classLapRow.hidden = !names.length;
      var key = JSON.stringify(names);
      if (key !== classLapKey && !classLapRow.contains(document.activeElement)) {
        classLapKey = key;
        classLapRow.replaceChildren.apply(classLapRow, [el("span", {cls: "muted", text: "Class laps"})].concat(
          names.map(function (n) {
            classLapIn[n] = classLapIn[n] || lapInput(n, function (v) {
              var change = {};
              change[n] = v;
              act("/drivers/race/settings", {class_laps: change}, n + " lap count saved");
            });
            return el("label", {cls: "check"}, [el("span", {text: n}), classLapIn[n]]);
          })));
      }
      var set = (r.settings && r.settings.class_laps) || {};
      names.forEach(function (n) {
        var input = classLapIn[n], v = classValue(set, n);
        if (input && document.activeElement !== input) input.value = typeof v === "number" ? v : "";
      });
    }
    var finalLap = button("Final lap", "warn", null, function () {
      act("/drivers/race/final-lap", {}, function (d) {
        return d.banner && d.banner !== "ok" ? "Final lap (HUD message not set: " + d.banner + ")" : "Final lap";
      });
    });
    // Race Control's HUD message (#1384): the shortcut, any message of the league's
    // vocabulary, and Clear. Formation Lap clears and Final Lap turns into Chequered
    // Flag by itself; the Director Panel keeps its own message controls.
    var formation = button("Formation Lap", "", null, function () {
      act("/drivers/race/formation-lap", {}, "Formation Lap on the HUD");
    });
    var hudMsg = el("select", {"aria-label": "HUD Race Control message"});
    var hudKey = null, hudOn = "";
    hudMsg.addEventListener("change", function () {
      act("/drivers/race/hud-message", {text: hudMsg.value}, hudMsg.value ? hudMsg.value + " on the HUD" : "HUD message cleared")
        .then(function (d) { if (!d) hudMsg.value = hudOn; hudMsg.blur(); });
    });
    var hudClear = button("Clear message", "", null, function () {
      act("/drivers/race/hud-message", {text: ""}, "HUD message cleared");
    });
    var hudLabel = el("span", {cls: "muted", text: "HUD message"}), hudPick = el("div", {cls: "pick"}, [hudMsg, hudClear]);
    var hudRow = el("div", {cls: "row hud-msg", hidden: ""}, [hudLabel, formation, hudPick]);
    function renderHudMessage(r) {
      var list = Array.isArray(r.hud_messages) ? r.hud_messages : null;
      hudRow.hidden = !fullRedFlag || !list;
      formation.hidden = hudRow.hidden || list.indexOf("Formation Lap") < 0;
      if (hudRow.hidden) return;
      var on = hudOn = typeof r.hud_message === "string" ? r.hud_message : "";
      if (document.activeElement === hudMsg) return;
      var extra = on && list.indexOf(on) < 0 ? [on] : [];
      var key = JSON.stringify([list, extra]);
      if (key !== hudKey) {
        hudKey = key;
        hudMsg.replaceChildren.apply(hudMsg, [opt("", "No message")].concat(list.concat(extra).map(function (m) { return opt(m, m); })));
      }
      hudMsg.value = on;
    }
    var finish = button("Finish", "warn", "finish", function () { act("/drivers/race/finish", {}, "Race finished"); });
    // GT7's finish countdown ended the session before every car took the flag (#1397).
    var finishDue = el("div", {cls: "due", hidden: "",
      text: "The cars short of the flag stopped sending, so GT7's finish countdown is over. Press Finish to freeze their gaps."});
    // The panel has its own RED FLAG for cover and banner; here it only holds the race.
    var redFlag = button(fullRedFlag ? "RED FLAG" : "Hold race (red flag)", "alarm", "red", async function () {
      if (!fullRedFlag) {
        return act("/drivers/race/red-flag", {}, function (d) { return redFlagNote(d, false).text; });
      }
      var d = await act("/red-flag", {on: true});
      if (!d) return;
      var note = redFlagNote(d, true);
      say(note.text, note.error, "live");
    });
    var scOut = null;   // the kind that is out, or null
    function scButton(kind) {
      var b = button(kind === "vsc" ? "VSC" : "SAFETY CAR", "sc", null, async function () {
        var on = scOut !== kind;
        var d = await call("/drivers/race/safety-car", {on: on, kind: kind}, false, part);
        if (!d) return;
        var note = safetyCarNote(d, on, kind);
        say(note.text, note.error, part);
        refresh();
      });
      b.dataset.kind = kind;
      return b;
    }
    var safetyCar = scButton("sc"), vsc = scButton("vsc");
    function renderSafetyCar(r) {
      scOut = r.safety_car ? (r.safety_car.kind || "sc") : null;
      [safetyCar, vsc].forEach(function (b) {
        var v = safetyCarView(r.safety_car || null, b.dataset.kind);
        b.dataset.label = b.textContent = v.label;
        b.title = v.title;
        b.classList.toggle("on", v.on);
        b.setAttribute("aria-pressed", String(v.on));
      });
    }
    var frozenNote = el("span", {cls: "muted", hidden: "",
      text: "The race ended under the red flag: no RED FLAG any more."});
    // A RED FLAG after the restart began asks Race Control before the race changes.
    var askMeta = el("div", {cls: "muted"});
    var askBox = el("div", {cls: "ask", role: "alert", hidden: ""}, [
      el("strong", {text: "RED FLAG after the restart began: is it a new crash or the same restart again?"}),
      askMeta,
      el("div", {cls: "row"}, [
        button("New crash", "alarm big", "crash_new", function () { answerCrash("new", "New crash: the race is held"); }),
        button("Same restart again", "warn big", "crash_repeat", function () {
          answerCrash("repeat", "Same restart again: every car back on its restart place"); })]),
      el("div", {cls: "muted", text: "New crash: a new red flag event, new frozen standings and a new restart point. " +
        "Same restart again: every car goes back to its restart place, the restart point and order stay."})]);
    var question = null;
    function answerCrash(choice, done) {
      var q = question;
      if (q) act("/drivers/race/red-flag-answer", {choice: choice, crash: q.crash}, done, "Already answered");
    }
    function renderQuestion(r) {
      question = r.crash_question || null;
      askBox.hidden = !question;
      askMeta.textContent = question ? "Pressed by " + question.by + " at " +
        new Date(question.at * 1000).toLocaleTimeString() + ". The race stays as it is until one answer is given." : "";
    }
    // A team's next car left its box before the old car stood: it waits until Race Control decides.
    var earlyList = el("div", {cls: "early"});
    var earlyBox = el("div", {cls: "ask", role: "alert", hidden: ""}, [earlyList]);
    var earlyKey = null;
    function renderEarly(r) {
      var marks = earlyMarks(r);
      earlyBox.hidden = !marks.length;
      var key = JSON.stringify(marks);
      var picking = document.activeElement && document.activeElement.tagName === "SELECT" &&
        earlyBox.contains(document.activeElement);
      if (key === earlyKey || picking) return;   // only an open anchor select holds the box
      earlyKey = key;
      earlyList.replaceChildren.apply(earlyList, marks.map(function (m) {
        var offered = ANCHORS.filter(function (a) { return m.anchors.indexOf(a[0]) >= 0; });
        var from = el("select", {"aria-label": "Count the change of " + m.entry},
                      offered.map(function (a, i) { return opt(a[0], a[1], i === 0); }));
        var change = button("Change now", "warn big", "early_change\u0000" + m.entry, function () {
          act("/drivers/race/change", {entry: m.entry, conn: m.conn, anchor: from.value}, "Change applied: " + m.entry);
        });
        from.hidden = change.hidden = !offered.length;
        return el("div", {cls: "row"}, [
          el("strong", {cls: "grow", text: m.entry + ": " + fitName(m.driver, NAME_MAX) + " left the box early"}),
          from, change,
          button("Keep old car", "big", "early_keep\u0000" + m.entry, function () {
            act("/drivers/race/early-exit-dismiss", {entry: m.entry}, "Early box exit dismissed: " + m.entry);
          })]);
      }));
    }
    // The team's standings run on until Race Control says otherwise.
    var doubtList = el("div", {cls: "early"});
    var doubtBox = el("div", {cls: "ask", role: "alert", hidden: ""}, [doubtList]);
    var doubtKey = null;
    function renderDoubts(r) {
      var doubts = sessionDoubts(r);
      doubtBox.hidden = !doubts.length;
      var key = JSON.stringify(doubts);
      if (key === doubtKey) return;
      doubtKey = key;
      doubtList.replaceChildren.apply(doubtList, doubts.map(function (d) {
        return el("div", {cls: "row"}, [
          el("strong", {cls: "grow", text: d.entry + ": new GT7 session? Its best lap was cleared in lap " + d.lap}),
          button("New session", "warn big", "session_new\u0000" + d.entry, function () {
            act("/drivers/race/session-doubt", {entry: d.entry, new: true}, "New session: " + d.entry);
          }),
          button("Same session", "big", "session_same\u0000" + d.entry, function () {
            act("/drivers/race/session-doubt", {entry: d.entry, new: false}, "Same session: " + d.entry);
          })]);
      }));
    }
    var restart = el("select", {"aria-label": "Restart after the red flag", title: "Restart after the red flag"},
                     [opt("keep", "Staggered restart"), opt("neutralise", "Restart together")]);
    restart.addEventListener("change", function () {
      act("/drivers/race/restart-mode", {mode: restart.value}, "Restart mode set");
    });
    // A red flag restart counts a new tyre set for every car, or none (#1476).
    var tyreCrash = null;
    var restartTyres = el("select", {"aria-label": "Tyres at the restart", title: "Tyres at the restart"},
                          [opt("new", "New tyres"), opt("same", "Same tyres")]);
    restartTyres.addEventListener("change", function () {
      if (tyreCrash !== null) act("/drivers/race/restart-tyres", {new: restartTyres.value === "new", crash: tyreCrash},
                                  "Restart tyres set");
    });
    var release = button("Restart released", "", "release", async function () {
      var where = part;
      var lower = fullRedFlag ? call("/red-flag", {on: false}, true) : null;
      var d = await act("/drivers/race/release", {}, "Restart released");
      if (!lower) return;
      var note = releaseNote(await lower);
      if (d) say(note.text, note.error, where);
    });
    // The standings shown under the flag become the result; cover and banner stay as they are.
    var endCrash = null;
    var endRace = button("End race: frozen result", "alarm", "red_end", function () {
      if (endCrash !== null) act("/drivers/race/red-flag-end", {crash: endCrash}, "Race ended: the frozen standings are the result");
    });
    endRace.title = "The standings shown under the red flag become the final result";
    endRace.hidden = true;
    var redBanner = el("div", {cls: "banner", hidden: ""});
    // Each stint lobby's lap count, and one per class after the first: the relay uses a change at
    // once, the Sheet's Laps and Laps <Class> cells follow.
    var stintHead = el("tr");
    var stintBody = el("tbody");
    var stintBox = el("div", {hidden: ""}, [el("h3", {text: "Stint laps"}),
      el("div", {cls: "tbl"}, [el("table", {}, [el("thead", {}, [stintHead]), stintBody])])]);
    var stintIn = Object.create(null);
    var stintKey = null;
    function lapInput(label, post) {
      var input = el("input", {type: "number", min: "1", max: "999", placeholder: "laps", "aria-label": "Lap count of " + label});
      input.addEventListener("change", function () {
        var n = parseInt(input.value, 10);
        post(isFinite(n) ? n : null);
      });
      return input;
    }
    function stintInput(row, label) {
      return lapInput(label, function (n) {
        act("/drivers/race/stint-laps", {row: row, laps: n}, label + " lap count saved");
      });
    }
    function classInput(row, label, cls) {
      return lapInput(cls + " in " + label, function (n) {
        act("/drivers/race/stint-laps", {row: row, class: cls, laps: n}, cls + " lap count of " + label + " saved");
      });
    }
    function syncText(sync) {
      return sync === "local" ? "not in the Sheet yet" : sync === "saving" ? "saving to the Sheet" : "";
    }
    function renderStints(r) {
      var stints = Array.isArray(r.stints) ? r.stints : null;
      stintBox.hidden = !stints;
      if (!stints) return;
      var classes = lapClasses(r);
      var key = JSON.stringify([classes, stints.map(function (x) { return [x.row, x.stint]; })]);
      if (key !== stintKey && !stintBox.contains(document.activeElement)) {
        stintKey = key;
        stintIn = Object.create(null);
        stintHead.replaceChildren.apply(stintHead, ["Stint", "Laps"].concat(classes, [""]).map(function (h) {
          return el("th", {text: h}); }));
        stintBody.replaceChildren.apply(stintBody, stints.map(function (x, i) {
          var label = x.stint || "Stint " + (i + 1);
          var cell = stintIn[x.row] = {input: stintInput(x.row, label), note: el("td", {cls: "muted"}),
                                       classes: Object.create(null)};
          classes.forEach(function (c) { cell.classes[c] = classInput(x.row, label, c); });
          return el("tr", {}, [el("td", {text: label}), el("td", {}, [cell.input])].concat(
            classes.map(function (c) { return el("td", {}, [cell.classes[c]]); }), [cell.note]));
        }));
      }
      stints.forEach(function (x) {
        var cell = stintIn[x.row];
        if (!cell) return;
        if (document.activeElement !== cell.input) cell.input.value = typeof x.laps === "number" ? x.laps : "";
        var set = x.class_laps || {}, sync = x.class_sync || {}, notes = [syncText(x.sync)];
        Object.keys(cell.classes).forEach(function (c) {
          var input = cell.classes[c], v = classValue(set, c);
          if (document.activeElement !== input) input.value = typeof v === "number" ? v : "";
          var t = syncText(classValue(sync, c));
          if (t) notes.push(c + " " + t);
        });
        cell.note.textContent = [x.row === r.stint_row ? "on air" : ""].concat(notes).filter(Boolean).join(" \u00b7 ");
      });
    }
    // -- race table -----------------------------------------------------------------
    var raceBody = el("tbody");
    var raceTable = el("div", {cls: "tbl"}, [el("table", {cls: "race"}, [el("thead", {}, [el("tr", {}, [
      "Pos", "", "Entry", "Laps", "Gap", "Int.", "Status", "Pits", "Sets", "Corr."].map(function (h) {
        return el("th", h === "Pits" ? {text: h, title: PIT_HINT} : h === "Sets" ? {text: h, title: SETS_HINT} : {text: h}); }))]),
      raceBody])]);
    var qualiBody = el("tbody");
    var qualiTable = el("div", {cls: "tbl", hidden: ""}, [el("table", {cls: "race"}, [el("thead", {}, [el("tr", {}, [
      "Pos", "", "Entry", "Best", "Gap", "Int.", "Last"].map(function (h) { return el("th", {text: h}); }))]),
      qualiBody])]);
    var raceNote = el("div", {cls: "muted"});
    // Race Control's restart order under the red flag: each held car's data, sorted by hand only.
    var restartHead = el("tr");
    var restartBody = el("tbody");
    var restartPoint = el("div", {cls: "lapline"});
    var swapA = el("select", {cls: "big", "aria-label": "First car to swap"});
    var swapB = el("select", {cls: "big", "aria-label": "Second car to swap"});
    var restartNow = null, restartPickRev = null;
    var swapBtn = button("Swap", "big", "swap", function () {
      var a = swapA.value, b = swapB.value, body = swapBody(restartNow, a, b, restartPickRev);
      if (!body) return;
      act("/drivers/race/restart-order", body, a + " and " + b + " swapped", "Order changed by someone else");
      swapA.value = swapB.value = "";
      restartPickRev = null;
      swapBtn.disabled = true;
    });
    function swapReady() { swapBtn.disabled = !swapBody(restartNow, swapA.value, swapB.value); }
    function swapPicked() {
      restartPickRev = pickRev(restartPickRev, swapA.value, swapB.value, restartNow && restartNow.rev);
      swapReady();
    }
    swapA.addEventListener("change", swapPicked);
    swapB.addEventListener("change", swapPicked);
    var swapRow = el("div", {cls: "row swap"}, [swapA, el("span", {cls: "muted", text: "with"}), swapB, swapBtn]);
    var swapFixed = el("div", {cls: "muted"});
    var dcNote = el("div", {cls: "muted", text: "DC: Race Control confirmed its disconnect before the RED FLAG. " +
      "Where it rejoins is the league's call: swap it by hand."});
    // Race Control's restart stint: the next stint's drivers restart every running team in its next lobby.
    var stintSel = el("select", {"aria-label": "Restart stint"});
    stintSel.addEventListener("change", function () {
      if (!restartNow) return;
      var next = stintSel.value === "next";
      var held = stintChoice(restartNow);
      act("/drivers/race/restart-stint", {next: next, crash: restartNow.crash},
          next ? "Restart in the next stint: its drivers take over" : "Restart in the same stint")
        .then(function (d) { if (!d && held) stintSel.value = held.value; });
    });
    var stintFixed = el("span", {cls: "muted"});
    var stintRow = el("div", {cls: "row", hidden: ""}, [stintSel, stintFixed]);
    var restartBox = el("div", {cls: "restart", hidden: ""}, [el("h3", {text: "Restart order"}), restartPoint, stintRow,
      el("div", {cls: "tbl"}, [el("table", {cls: "race"}, [el("thead", {}, [restartHead]), restartBody])]),
      dcNote, swapRow, swapFixed]);
    function renderRestart(r) {
      var g = r.restart;
      var show = restartShown(r);
      restartBox.hidden = !show.panel;
      if (restartBox.hidden) { restartNow = null; return; }
      restartNow = g;
      var at = g.point_wall != null ? new Date(g.point_wall * 1000).toLocaleTimeString([], {hourCycle: "h23"}) : "";
      restartPoint.textContent = pointText(g, at);
      var choice = stintChoice(g);
      stintRow.hidden = !choice;
      if (choice) {
        keepSelect(stintSel, choice.items);
        if (document.activeElement !== stintSel) stintSel.value = choice.value;
        stintSel.disabled = !choice.open;
        stintFixed.textContent = !choice.open ? "The restart has begun: the stint is fixed."
          : choice.value === "next" ? "Each running team's next driver restarts it, one pit stop per driver change." : "";
      }
      var together = r.restart_mode === "neutralise";
      restartHead.replaceChildren.apply(restartHead, ["Place", "Entry", "Laps", "Distance", together ? "" : "Delay", ""]
        .map(function (h, i) { return el("th", {text: h, cls: i > 1 && i < 5 ? "num" : ""}); }));
      var rows = restartRows(g, r.restart_mode);
      restartBody.replaceChildren.apply(restartBody, rows.map(function (x) {
        return el("tr", {}, [el("td", {text: String(x.place)}), el("td", {text: x.entry}),
          el("td", {cls: "num", text: x.laps}), el("td", {cls: "num", text: x.distance}),
          el("td", {cls: "num", text: x.delay}),
          el("td", {}, [el("span", {cls: "pills"}, [
            x.dc ? el("span", {cls: "pill bad", text: "DC", title: "Disconnect confirmed before the RED FLAG"}) : null,
            x.estimated ? el("span", {cls: "pill amb", text: "EST",
              title: "Not in the picked sample: its place at the RED FLAG"}) : null])])]);
      }));
      dcNote.hidden = !rows.some(function (x) { return x.dc; });
      var open = show.swap;
      swapRow.hidden = !open;
      swapFixed.textContent = open ? "" : "The restart has begun: the order is fixed.";
      var items = [["", "Pick a car"]].concat(rows.map(function (x) { return [x.entry, x.place + ". " + x.entry]; }));
      keepSelect(swapA, items);
      keepSelect(swapB, items);
      if (!swapA.value && !swapB.value) restartPickRev = null;
      swapReady();
    }
    // The starting grid while the race waits, from the qualifying result.
    var gridTagPill = el("span", {cls: "pill"});
    var gridBody = el("tbody");
    var gridHeld = el("div", {cls: "muted", text: "Red flag: the restart order applies."});
    var gridBox = el("div", {cls: "grid", hidden: ""}, [
      el("div", {cls: "row"}, [el("h3", {text: "Starting grid"}), gridTagPill]),
      el("div", {cls: "tbl"}, [el("table", {cls: "race"}, [el("thead", {}, [el("tr", {}, [
        el("th", {text: "Pos"}), el("th", {text: "Entry"}), el("th", {text: ""}),
        el("th", {cls: "num", text: "Qualifying"})])]), gridBody])]),
      gridHeld]);
    function renderGrid(r) {
      var show = gridShown(r);
      gridBox.hidden = !show.panel;
      if (gridBox.hidden) return;
      var tag = gridTag(r.grid);
      gridTagPill.textContent = tag[0];
      gridTagPill.className = "pill" + (tag[1] ? " " + tag[1] : "");
      var rows = gridRows(r.grid, r);
      gridBody.replaceChildren.apply(gridBody, rows.map(function (x) {
        var pill = x.cls ? el("span", {cls: "pill", text: x.cls}) : null;
        if (pill && x.color) pill.style.borderColor = pill.style.color = x.color;
        return el("tr", {}, [el("td", {text: String(x.place)}), el("td", {text: x.entry}), el("td", {}, [pill]),
          el("td", {cls: "num", text: x.quali})]);
      }));
      gridHeld.hidden = !show.held;
    }
    // Pressed with the cars on the grid: clears the lobby laps and arms the race timer's start.
    var startNote = el("span", {cls: "muted grow", style: "min-width: 0"});
    // Race start and its unlock answer in the Live column's status line, each replacing the last.
    var raceStart = button("Race start", "", "start", async function () {
      var d = await call("/drivers/race/start", {}, false, "live");
      if (!d) return;
      say(d.race && d.race.start_rearmed ? "Race start armed again: the lobby laps are cleared"
        : "Race start armed: the lobby laps are cleared", false, "live");
      refresh();
    });
    raceStart.style.flex = "none";
    raceStart.style.whiteSpace = "nowrap";
    // The first click on a counting or finished race warns; the confirming click proceeds.
    var startCounting = false, startFinished = false;
    raceStart.addEventListener("click", function () {
      if (!raceStart.classList.contains("armed")) return;
      if (startFinished)
        say("The race is finished: Race start drops the race result, the counted laps, corrections, " +
            "retirements and the fastest lap. Only press it with the cars on the grid.", true, "live");
      else if (startCounting)
        say("The race is counting: Race start drops all counted laps, corrections, retirements and the " +
            "fastest lap. Only press it with the cars on the grid.", true, "live");
    });
    var unlockTimer = el("select", {"aria-label": "The race timer after the unlock"},
                         [opt("fresh", "Timer starts fresh"), opt("keep", "Timer keeps running")]);
    var unlockBtn = button("Unlock Race start", "warn", "unlock", async function () {
      var fresh = unlockTimer.value === "fresh";
      var d = await call("/drivers/race/unlock-start", {timer: unlockTimer.value}, false, "live");
      if (!d) return;
      say(fresh ? "Race start unlocked once, the race timer is reset"
        : "Race start unlocked once, the race timer keeps running", false, "live");
      refresh();
    });
    var unlockRow = el("div", {cls: "row", hidden: ""}, [unlockTimer, unlockBtn]);
    var lapLine = el("div", {cls: "lapline"});

    // -- race recording and its disconnect events -------------------------------------
    // Links bypass the fetch shim, so they take the console prefix from RC_API themselves.
    function href(path) { var u = base + path; return window.RC_API ? window.RC_API(u) : u; }
    var recDot = el("span", {cls: "rec", "aria-hidden": "true"});
    var recText = el("span", {text: "Not recording"});
    var recStart = button("Start recording", "", null, function () {
      act("/drivers/race/recording", {action: "start"}, "Recording started");
    });
    var recStop = button("Stop recording", "warn", "rec-stop", function () {
      act("/drivers/race/recording", {action: "stop"}, "Recording stopped");
    });
    var recCsv = el("a", {cls: "btn", text: "Download CSV", href: href("/drivers/race/recording/csv"),
                          download: "race-recording.csv"});
    // Without a time the page opens at the end of the recording, with the slider over all of it.
    var recBrowse = el("a", {cls: "btn", text: "Browse recording", href: href("/drivers/snapshot"),
                             target: "_blank", rel: "noopener"});
    var recWarn = el("div", {cls: "msg err", role: "alert", hidden: ""});
    var evTitle = el("h3", {text: "Events (0)"});
    var evBody = el("tbody");
    var evTable = el("div", {cls: "tbl"}, [el("table", {cls: "ev"}, [el("thead", {}, [el("tr", {}, [
      "Entry", "State", ""].map(function (h) { return el("th", {text: h}); }))]),
      evBody])]);
    var soundBox = el("input", {type: "checkbox", "aria-label": "Sound on suspicion"});
    soundBox.checked = loadSound();
    var audio = null;
    // Browsers allow audio only after a gesture, so the context starts on this click.
    function wakeAudio() {
      var AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      try {
        audio = audio || new AC();
        if (audio.state === "suspended") audio.resume().catch(function () {});
      } catch (e) { audio = null; }
    }
    soundBox.addEventListener("change", function () {
      saveSound(soundBox.checked);
      if (soundBox.checked) wakeAudio();
    });
    function beep() {
      if (!soundBox.checked || !audio) return;
      try {
        var o = audio.createOscillator(), g = audio.createGain(), t0 = audio.currentTime;
        o.frequency.value = 880;
        g.gain.setValueAtTime(0.2, t0);
        g.gain.exponentialRampToValueAtTime(0.001, t0 + 0.25);
        o.connect(g); g.connect(audio.destination);
        o.start(t0); o.stop(t0 + 0.25);
      } catch (e) { /* no audio device */ }
    }
    var evEmpty = el("tr", {}, [el("td", {colspan: "3", cls: "muted", text: "No disconnects or red flags."})]);
    var evRows = Object.create(null);   // keyed by event id: an open offset choice survives the poll
    var evSeen = null;                  // ids seen so far; null until the first poll seeds it
    var suspected = Object.create(null);
    function evRow(ev) {
      var id = ev.id;
      var who = el("td"), what = el("td");
      var confirm = button("Confirm DC", "alarm", null, function () {
        act("/drivers/race/recording/event", {id: id, decision: "confirm"}, "DC confirmed");
      });
      var dismiss = button("Dismiss", "", null, function () {
        act("/drivers/race/recording/event", {id: id, decision: "dismiss"}, "DC dismissed");
      });
      var withdraw = button("Withdraw DC", "", null, function () {
        act("/drivers/race/recording/event", {id: id, decision: "dismiss"}, "DC withdrawn");
      });
      var offset = el("select", {"aria-label": "Seconds before the last packet"},
                      OFFSETS.map(function (n) { return opt(String(n), n + " s before", n === 10); }));
      var showBtn = button("Show standings", "", null, function () {
        window.open(href(snapshotLink(evRows[id].ev, parseInt(offset.value, 10))), "_blank", "noopener");
      });
      var tr = el("tr", {}, [who, what, el("td", {cls: "act"}, [el("div", {cls: "row"}, [confirm, dismiss, withdraw]),
        el("div", {cls: "row", style: "margin-top:4px"}, [offset, showBtn])])]);
      return evRows[id] = {tr: tr, who: who, what: what, confirm: confirm, dismiss: dismiss, withdraw: withdraw, ev: ev};
    }
    // Returns true when the set of suspected entries changed, so the race table re-marks them.
    function renderRecording(rec, race) {
      var before = Object.keys(suspected).sort().join("\n");
      suspected = Object.create(null);
      var running = !!(rec && rec.running);
      recDot.className = "rec" + (running ? " on" : "");
      recText.textContent = !rec ? "Recording unavailable." : running
        ? "Recording since " + new Date(rec.started_at * 1000).toLocaleTimeString() + " by " + rec.started_by
        : "Not recording";
      recStart.hidden = running;
      recStart.disabled = !rec;
      recStop.hidden = !running;
      recCsv.hidden = recBrowse.hidden = !(rec && rec.span);
      // Keep the last events on screen; the stale note covers a dead relay.
      if (!rec) return before !== "";
      var lost = (rec.dropped || 0) + (rec.failed || 0);
      recWarn.hidden = !lost;
      recWarn.textContent = lost ? "The recording has gaps: " + (rec.dropped || 0) + " samples dropped, " +
        (rec.failed || 0) + " writes failed." : "";
      var events = rec.events || [];
      var open = 0, fresh = false;
      var ids = events.map(function (ev) {
        var r = evRows[ev.id] || evRow(ev);
        r.ev = ev;
        var undecided = ev.state === "suspected" || ev.state === "dropout";
        if (undecided && !crashHeld(ev, race)) open++;
        if (ev.state === "suspected" && !ev.reset_at) {
          suspected[ev.entry] = true;
          if (evSeen && !evSeen[ev.id]) fresh = true;
        }
        var st = EVENT_STATES[ev.state] || [String(ev.state), ""];
        var label = ev.state === "dropout" && typeof ev.dropout_s === "number"
          ? "Dropout, " + Math.round(ev.dropout_s) + " s" : st[0];
        var flag = ev.kind === "red_flag";
        r.who.replaceChildren(el("div", {text: flag ? "RED FLAG" : ev.entry}),
          el("div", {cls: "muted", text: flag ? "Lobby silent" : fitName(ev.driver, NAME_LIST_MAX)}));
        r.what.replaceChildren.apply(r.what, [el("span", {cls: "pill " + st[1], text: label}),
          el("div", {cls: "muted", text: (flag ? "Silent since " : ev.hand ? "DC by hand at " : "Last packet ") +
            (typeof ev.last_packet === "number" ? new Date(ev.last_packet * 1000).toLocaleTimeString() : "-")}),
          !flag && ev.red_flag_event != null ? el("div", {cls: "muted", text: "Part of the red flag"}) : null,
          ev.decided_by ? el("div", {cls: "muted", text: "by " + ev.decided_by}) : null,
          ev.reset_at ? el("div", {cls: "muted", text: "Before the race reset"}) : null].filter(Boolean));
        r.confirm.hidden = r.dismiss.hidden = !undecided || flag;
        r.withdraw.hidden = !handOpen(ev);
        return ev.id;
      });
      evSeen = Object.create(null);
      ids.forEach(function (id) { evSeen[id] = true; });
      if (fresh) beep();
      evTitle.textContent = "Events (" + open + ")";
      var rows = ids.map(function (id) { return evRows[id].tr; });
      placeRows(evBody, rows.length ? rows : [evEmpty]);
      return Object.keys(suspected).sort().join("\n") !== before;
    }

    // -- correction / rejoin / change form ------------------------------------------
    var corrEntry = el("select", {"aria-label": "Entry to correct"});
    var corrM = el("input", {type: "number", step: "1", placeholder: "± metres", "aria-label": "Distance correction in metres"});
    var corrPit = el("input", {type: "number", step: "1", placeholder: "± pits", "aria-label": "Pit stop correction"});
    var corrWhy = el("input", {type: "text", maxlength: "200", placeholder: "reason", "aria-label": "Reason", cls: "grow"});
    var corrBtn = button("Apply correction", "", null, async function () {
      var m = parseFloat(corrM.value || "0"), p = parseInt(corrPit.value || "0", 10);
      var d = await act("/drivers/race/correct", {entry: corrEntry.value, metres: isFinite(m) ? m : 0,
                        pit_stops: isFinite(p) ? p : 0, reason: corrWhy.value}, "Correction applied");
      if (d) { corrM.value = ""; corrPit.value = ""; corrWhy.value = ""; }
    });
    var estEntry = el("select", {"aria-label": "Entry to estimate"});
    var estSide = el("select", {"aria-label": "Behind or ahead of the reference"},
                     [opt("behind", "behind", true), opt("ahead", "ahead of")]);
    var estRef = el("select", {"aria-label": "Reference entry"});
    var estSec = el("input", {type: "number", min: "0", step: "0.1", placeholder: "seconds",
                              "aria-label": "Seconds from the reference"});
    var estSet = button("Set estimate", "", null, async function () {
      var n = parseFloat(estSec.value);
      if (!isFinite(n) || n < 0) return say("Seconds as a number, 0 or more", true);
      var entry = estEntry.value;
      var d = await act("/drivers/race/estimate", estimateBody(entry, estRef.value, n, estSide.value), function (d) {
        var row = ((d.race && d.race.entries) || []).filter(function (e) { return e.entry === entry; })[0];
        return row && !row.estimate ? "Gap held as a correction: " + entry : "Estimated: " + entry;
      });
      if (d) estSec.value = "";
    });
    estSet.title = "A quiet car follows the reference until its data returns; a car that still sends gets this gap now as a correction";
    var estClear = button("Clear estimate", "", null, function () {
      act("/drivers/race/estimate", {entry: estEntry.value, clear: true}, "Estimate cleared");
    });
    var estList = el("div", {cls: "muted"});
    var retEntry = el("select", {"aria-label": "Entry to retire"});
    var retOn = button("Retire (DNF)", "alarm", "retire", function () {
      act("/drivers/race/retire", {entry: retEntry.value, on: true}, "Retired: " + retEntry.value);
    });
    var retOff = button("Undo DNF", "", null, function () {
      act("/drivers/race/retire", {entry: retEntry.value, on: false}, "Retirement undone");
    });
    var dcEntry = el("select", {"aria-label": "Car that disconnected"});
    var dcWhen = el("select", {"aria-label": "When the car disconnected"},
                    [opt("0", "now", true)].concat(OFFSETS.map(function (n) { return opt(String(n), n + " s ago"); })));
    var dcOn = button("Record DC", "alarm", "dc-hand", function () {
      var entry = dcEntry.value;
      act("/drivers/race/dc", {entry: entry, seconds: parseInt(dcWhen.value, 10)}, function (d) {
        return (d.race.dc_event == null ? "Estimate stopped: " : "DC recorded: ") + entry;
      });
    });
    // Shown names: one override per entry and registered driver ("" = no sender).
    var nameSrc = {race: [], ready: [], overrides: []};
    var nameEntry = el("select", {"aria-label": "Entry whose driver name to change"});
    var nameDriver = el("select", {"aria-label": "Driver whose name to change"});
    var nameText = el("input", {type: "text", maxlength: "24", placeholder: "shown name", cls: "wide",
                                "aria-label": "Shown driver name"});
    function nameDrivers() {
      var entry = nameEntry.value, out = [];
      function add(d) { if (out.indexOf(d) < 0) out.push(d); }
      nameSrc.race.forEach(function (e) { if (e.entry === entry) add(e.driver_registered || ""); });
      nameSrc.ready.forEach(function (r) {
        if (r.entry === entry) r.senders.forEach(function (s) { if (s.approval !== "pending") add(s.name); });
      });
      nameSrc.overrides.forEach(function (o) { if (o.entry === entry) add(o.driver); });
      if (!out.length) add("");
      return out.map(function (d) { return [d, d || "(no sender)"]; });
    }
    nameEntry.addEventListener("change", function () {
      nameDriver.replaceChildren.apply(nameDriver, nameDrivers().map(function (i) { return opt(i[0], i[1]); }));
    });
    function setName(name) {
      return act("/drivers/race/driver-name", {entry: nameEntry.value, driver: nameDriver.value, name: name},
                 name ? "Name set" : "Name cleared");
    }
    var nameSet = button("Set name", "", null, async function () {
      var name = nameText.value.trim();
      if (!/^[A-Za-z0-9 _.\-]{1,24}$/.test(name)) return say("Name: 1 to 24 letters, digits, spaces, _ . or -", true);
      if (await setName(name)) nameText.value = "";
    });
    var nameClear = button("Clear name", "", null, function () { setName(""); });
    var nameList = el("div", {cls: "muted"});
    var multiRow = el("div", {cls: "row", hidden: ""});
    var rejoinEntry = el("select", {"aria-label": "Team to rejoin"});
    var rejoinOn = button("Mark rejoin", "", null, function () {
      act("/drivers/race/rejoin", {entry: rejoinEntry.value, on: true}, "Rejoin marked");
    });
    var rejoinOff = button("Clear rejoin", "", null, function () {
      act("/drivers/race/rejoin", {entry: rejoinEntry.value, on: false}, "Rejoin cleared");
    });
    var changeSel = el("select", {"aria-label": "Sender to make active"});
    var changeBtn = button("Change now", "warn", "change", function () {
      var v = changeSel.value.split("\u0000");
      act("/drivers/race/change", {entry: v[0], conn: v[1]}, "Change applied");
    });
    multiRow.append(rejoinEntry, rejoinOn, rejoinOff, changeSel, changeBtn);

    // -- GO countdowns (#1436): a window over the desk ----------------------------------
    var go = {rows: [], at: 0, open: false, min: false, auto: false, active: {}, left: {}, els: {}, race: null};
    var goList = el("tbody");
    var goEmpty = el("tr", {}, [el("td", {colspan: "3", cls: "muted",
      text: "No countdown. Under a staggered restart every held car gets one; for a rejoin enter a time below, " +
            "or Manual GO for a leader that keeps its lead."})]);
    var goClasses = el("div", {cls: "row"});
    var goEntry = el("select", {"aria-label": "Car to count down"});
    var goSec = el("input", {type: "number", min: "0", step: "0.1", placeholder: "seconds",
                             "aria-label": "Seconds after the reference"});
    var goHelp = el("div", {cls: "muted"});
    goEntry.addEventListener("change", function () { goHelp.textContent = goGapHelp(goRaceRow(goEntry.value)); });
    var goSet = button("Set time", "", null, async function () {
      var n = parseFloat(goSec.value);
      if (!isFinite(n) || n < 0) return say("Seconds as a number, 0 or more", true);
      if (await act("/drivers/race/go-time", {entry: goEntry.value, seconds: n}, "Countdown time set")) goSec.value = "";
    });
    var goManual = button("Manual GO", "", null, function () {
      act("/drivers/race/go-manual", {entry: goEntry.value, on: true}, "Manual GO: " + goEntry.value);
    });
    goManual.title = "A leader keeping its lead: no reference car, GO given when Race Control decides";
    var goSound = el("input", {type: "checkbox", "aria-label": "Sound for the last 5 seconds and the GO"});
    try { goSound.checked = localStorage.getItem(GO_SOUND_KEY) === "1"; } catch (e) { goSound.checked = false; }
    goSound.addEventListener("change", function () {
      try { localStorage.setItem(GO_SOUND_KEY, goSound.checked ? "1" : "0"); } catch (e) { /* private mode */ }
      if (goSound.checked) wakeAudio();
    });
    var goMinBtn = button("Minimize", "", null, function () {
      if (Object.keys(go.active).length) go.min = !go.min; else go.open = false;
      goLayout();
    });
    var goBody = el("div", {cls: "gobody"}, [
      el("div", {cls: "tbl"}, [el("table", {}, [goList])]), goClasses,
      el("h3", {text: "Rejoin time"}), el("div", {cls: "row"}, [goEntry, goSec, goSet, goManual]), goHelp]);
    var goBox = el("div", {cls: "dd ddgo", role: "dialog", "aria-label": "GO countdowns", hidden: ""}, [
      el("div", {cls: "gohead"}, [el("strong", {text: "GO countdowns"}),
        el("label", {cls: "check"}, [goSound, el("span", {cls: "muted", text: "Sound"})]), goMinBtn]), goBody]);
    goBox.addEventListener("pointerdown", function () { part = "live"; }, true);
    goBox.addEventListener("click", function () { if (goSound.checked && !audio) wakeAudio(); });
    document.body.appendChild(goBox);
    var goOpenBtn = button("GO countdowns", "", null, function () {
      go.open = true; go.min = go.auto = false; goLayout();
    });
    function goRaceRow(entry) {
      return ((go.race && go.race.entries) || []).filter(function (e) { return e.entry === entry; })[0] || null;
    }
    function goLayout() {
      goBox.hidden = !go.open;
      goBox.classList.toggle("min", go.min);
      goPlace();
      goMinBtn.textContent = !Object.keys(go.active).length ? "Close" : go.min ? "Open" : "Minimize";
      goRoom();
    }
    // Over the chat column where the page has one beside the work, else the window's own width.
    function goPlace() {
      var rail = document.querySelector(".rail"), r = rail && rail.offsetParent ? rail.getBoundingClientRect() : null;
      var beside = !!r && r.width >= 280 && r.width <= 540 && r.left > window.innerWidth / 2;
      goBox.classList.toggle("narrow", beside && r.width < 480);
      goBox.style.width = beside ? r.width + "px" : "";
      goBox.style.right = beside ? document.documentElement.clientWidth - r.right + "px" : "";
    }
    // The area scrolls on by the height the window covers, so every row can be reached above it.
    function goRoom() {
      var work = document.getElementById("workspace");
      if (!work) return;
      var scrolls = getComputedStyle(work).overflowY !== "visible";
      var over = go.open && scrolls && goBox.getBoundingClientRect().left < work.getBoundingClientRect().right ? work.getBoundingClientRect().bottom - goBox.getBoundingClientRect().top : 0;
      work.style.paddingBottom = over > 0 ? Math.ceil(over) + 8 + "px" : "";
    }
    window.addEventListener("resize", goLayout);
    function goTone(freq, dur) {
      if (!goSound.checked || !audio) return;
      try {
        var o = audio.createOscillator(), g = audio.createGain(), t0 = audio.currentTime;
        o.frequency.value = freq;
        g.gain.setValueAtTime(0.25, t0);
        g.gain.exponentialRampToValueAtTime(0.001, t0 + dur);
        o.connect(g); g.connect(audio.destination);
        o.start(t0); o.stop(t0 + dur);
      } catch (e) { /* no audio device */ }
    }
    function goRowEls(row) {
      var key = goKey(row);
      if (go.els[key]) return go.els[key];
      var name = el("div"), info = el("div", {cls: "muted"}), time = el("td", {cls: "t"});
      var sec = el("input", {type: "number", min: "0", step: "0.1", "aria-label": "Seconds for " + row.entry});
      var set = button("Set", "", null, function () {
        var n = parseFloat(sec.value);
        if (!isFinite(n) || n < 0) return say("Seconds as a number, 0 or more", true);
        act("/drivers/race/go-time", {entry: row.entry, seconds: n}, "Countdown time set");
      });
      var clear = button(row.kind === "restart" ? "Grid time" : "Remove", "", null, function () {
        if (go.els[key].row && go.els[key].row.noref) {
          return act("/drivers/race/go-manual", {entry: row.entry, on: false}, "Manual GO removed");
        }
        act("/drivers/race/go-time", {entry: row.entry, seconds: null},
            row.kind === "restart" ? "Back to the grid's delay" : "Countdown removed");
      });
      var start = button("Start now", "", null, function () {
        act("/drivers/race/go-start", {entry: row.entry}, "Countdown started");
      });
      var given = button("GO given", "go", null, function () {
        act("/drivers/race/go-given", {entry: row.entry}, "GO given: " + row.entry);
      });
      var tr = el("tr", {}, [el("td", {}, [name, info]), time,
        el("td", {cls: "act"}, [el("div", {cls: "row"}, [sec, set]), el("div", {cls: "row"}, [clear, start, given])])]);
      return go.els[key] = {tr: tr, name: name, info: info, time: time, sec: sec, set: set, clear: clear, start: start,
                            given: given};
    }
    function renderGo(r) {
      go.race = r;
      go.rows = (r.go && r.go.rows) || [];
      go.at = performance.now();
      var active = goActive(go.rows);
      if (goFresh(active, go.active)) { go.open = true; go.min = false; go.auto = true; }
      if (go.auto && !go.rows.length) go.open = go.auto = false;   // it opened itself: it closes with its last row
      go.active = active;
      var keys = {};
      var trs = go.rows.map(function (row) {
        var e = goRowEls(row);
        keys[goKey(row)] = true;
        e.row = row;
        e.name.textContent = row.entry;
        var bits = [row["class"], row.kind === "restart" ? "restart" : row.noref ? "rejoin, leader" : "rejoin"];
        if (row.kind === "restart" && row.edited && typeof row.prefill === "number") bits.push("grid " + secs(row.prefill) + " s");
        e.info.textContent = bits.filter(Boolean).join(" · ");
        var live = row.state === "pending" || row.state === "running";
        e.sec.hidden = e.set.hidden = !live || !!row.noref;
        if (document.activeElement !== e.sec) e.sec.value = typeof row.seconds === "number" ? row.seconds : "";
        e.clear.hidden = !live || (row.kind === "restart" && !row.edited);
        e.start.hidden = row.state !== "pending" || !!row.noref;
        e.given.hidden = !live;
        return e.tr;
      });
      Object.keys(go.els).forEach(function (k) { if (!keys[k]) delete go.els[k]; });
      placeRows(goList, trs.length ? trs : [goEmpty]);
      var waiting = {};
      go.rows.forEach(function (row) { if (row.state === "pending" && !row.noref) waiting[row["class"]] = true; });
      goClasses.replaceChildren.apply(goClasses, Object.keys(waiting).sort().map(function (cls) {
        return button(cls ? "Start " + cls + " now" : "Start all now", "warn", null, function () {
          act("/drivers/race/go-start", {"class": cls}, "Countdowns started");
        });
      }));
      keepSelect(goEntry, (r.entries || []).map(function (e) { return [e.entry, e.entry]; }));
      goHelp.textContent = goGapHelp(goRaceRow(goEntry.value));
      goLayout();
      goTick();
    }
    function goTick() {
      var elapsed = (performance.now() - go.at) / 1000;
      Object.keys(go.els).forEach(function (k) {
        var e = go.els[k], row = e.row;
        if (!row) return;
        var left = goLeft(row, elapsed), show = goShow(row, left);
        e.time.replaceChildren(document.createTextNode(show.text), el("small", {text: show.sub}));
        e.tr.className = show.phase;
        var before = go.left[k];
        if (typeof left === "number" && typeof before === "number" && left < before) {
          if (left > 0 && left <= 5 && Math.ceil(left) !== Math.ceil(before)) goTone(660, 0.12);
          if (before > 0 && left <= 0) goTone(990, 0.6);
        }
        go.left[k] = left;
      });
    }
    setInterval(goTick, 100);

    // -- dashboard: on air, delay, fastest lap, qualifying ---------------------------
    var onAir = button("Show dashboard", "", null, function () {
      var show = onAir.dataset.on !== "1";
      act("/drivers/race/settings", {visible: show}, show ? "Dashboard on air" : "Dashboard off air");
    });
    onAir.hidden = !dashboardToggle;
    var delay = el("input", {type: "number", min: "0", max: "120", step: "1", placeholder: "delay s",
                             "aria-label": "Tower delay in seconds"});
    delay.addEventListener("change", function () {
      var n = parseInt(delay.value || "0", 10);
      act("/drivers/race/settings", {delay_s: isFinite(n) ? n : 0}, "Tower delay saved");
    });
    var towerNote = el("span", {cls: "muted"});
    var floorNote = el("span", {cls: "muted"});
    var syncEntry = el("select", {"aria-label": "Car to sync the tower on"});
    var syncBtn = button("Sync tower", "", null, function () {
      var entry = syncEntry.value;
      if (!entry) return;
      act("/drivers/race/tower-sync", {entry: entry}, function (d) {
        return "Tower synced on " + entry + ": Feed " + d.feed + " runs " + d.measured_s.toFixed(1) + " s behind the race";
      });
    });
    var syncClear = button("Clear sync", "", null, function () {
      act("/drivers/race/tower-sync", {clear: true}, "Tower sync cleared for the stint on air");
    });
    var syncRow = el("div", {cls: "row"}, [el("label", {cls: "muted", text: "Sync as the car crosses the line in the program"}),
                                           syncEntry, syncBtn, syncClear]);
    syncRow.hidden = !dashboardToggle;
    var publicDelay = el("input", {type: "number", min: "0", max: "120", step: "1", placeholder: "delay s",
                                   "aria-label": "Public timing delay in seconds"});
    publicDelay.addEventListener("change", function () {
      var n = parseInt(publicDelay.value || "0", 10);
      act("/drivers/race/settings", {public_delay_s: isFinite(n) ? n : 0}, "Public delay saved");
    });
    var flText = el("span", {cls: "grow"});
    var flClass = el("select", {"aria-label": "Fastest lap class", hidden: ""});
    var lastRace = {};
    flClass.addEventListener("change", function () { renderFastest(lastRace); });
    var flClear = button("Clear fastest lap", "warn", "fl-clear", function () {
      act("/drivers/race/fastest", fastestBody(flClass.value, {}),
          (flClass.value ? flClass.value + " fastest lap" : "Fastest lap") + " cleared");
    });
    var flEntry = el("select", {"aria-label": "Fastest lap entry"});
    var flDriver = el("input", {type: "text", maxlength: "24", placeholder: "driver", cls: "wide",
                                "aria-label": "Fastest lap driver"});
    var flTime = el("input", {type: "text", placeholder: "1:58.412", "aria-label": "Fastest lap time", size: "9"});
    var flSet = button("Set fastest lap", "", null, async function () {
      var ms = parseLap(flTime.value);
      if (!isFinite(ms) || ms <= 0) return say("Lap time as m:ss.mmm", true);
      var d = await act("/drivers/race/fastest",
                        fastestBody(flClass.value, {entry: flEntry.value, driver: flDriver.value.trim(), ms: ms}),
                        (flClass.value ? flClass.value + " fastest lap" : "Fastest lap") + " set");
      if (d) { flDriver.value = ""; flTime.value = ""; }
    });
    var qEntry = el("select", {"aria-label": "Qualifying entry"});
    var qTime = el("input", {type: "text", placeholder: "1:58.412", "aria-label": "Qualifying time", size: "9"});
    var qSet = button("Set time", "", null, function () {
      var ms = parseLap(qTime.value);
      if (!isFinite(ms) || ms <= 0) return say("Lap time as m:ss.mmm", true);
      act("/drivers/race/quali", {entry: qEntry.value, ms: ms}, "Qualifying time set");
    });
    var qLap = button("Add lap", "", null, function () {
      var ms = parseLap(qTime.value);
      if (!isFinite(ms) || ms <= 0) return say("Lap time as m:ss.mmm", true);
      act("/drivers/race/quali-lap", {entry: qEntry.value, ms: ms}, "Qualifying lap added");
    });
    var qDelete = button("Delete time", "warn", "q-del", function () {
      act("/drivers/race/quali", {entry: qEntry.value, ms: null}, "Qualifying time deleted");
    });
    var qRestore = button("GT7 time", "", null, function () {
      act("/drivers/race/quali", {entry: qEntry.value, clear: true}, "GT7's time restored");
    });
    var qList = el("div", {cls: "muted"});
    // The entrants of the next advance segment, shown only between the segments (#1514).
    var advBox = el("div", {cls: "adv-list", hidden: ""});
    var advDrafts = {}, advSig = "", advLast = [], advUnsaved = false;
    function advAgain() { advSig = ""; renderAdvance(null); }
    function advanceBox(item) {
      var d = advDrafts[item.segment], v = advanceView(item, d), seg = item.segment;
      var head = el("div", {cls: "row"}, [el("strong", {text: seg + " entrants"}),
        el("span", {cls: "muted", text: "top " + item.top + " of " + item.of.join(", ") + (item["class"] ? " \u00b7 " + item["class"] : "")}),
        v.differs ? el("span", {cls: "pill amb", text: "differs from proposal"}) : null]);
      var kids = [head];
      if (!v.editing) {
        kids.push(el("div", {text: item.confirmed.map(function (e, i) { return (i + 1) + ". " + e; }).join("  ")}));
        kids.push(el("div", {cls: "row"}, [
          el("span", {cls: "pill ok", text: item.by ? "Confirmed by " + item.by : "Confirmed"}),
          button("Change " + seg + " entrants", "", null, function () { d.editing = true; advAgain(); }),
          button("Undo " + seg + " confirmation", "warn", "adv-undo-" + seg, function () {
            act("/drivers/race/quali-advance", {segment: seg, clear: true}, seg + " entrants withdrawn");
          })]));
        return el("div", {cls: "grid adv"}, kids);
      }
      var list = el("div", {cls: "pills"});
      v.rows.forEach(function (row, i) {
        var box = el("input", {type: "checkbox", "aria-label": row.entry + " advances to " + seg});
        box.checked = row.on;
        box.addEventListener("change", function () {
          d.off = d.off.filter(function (e) { return e !== row.entry; });
          if (!box.checked) d.off.push(row.entry);
          d.dirty = true;
          advAgain();
        });
        list.appendChild(el("label", {cls: "check pill"}, [box, el("span", {text: (i + 1) + ". " + row.entry})]));
      });
      if (!v.rows.length) list.appendChild(el("span", {cls: "muted", text: "No times yet: add the teams by hand."}));
      kids.push(list);
      var add = el("select", {"aria-label": "Add a team to " + seg},
                   [opt("", "Add a team")].concat(v.add.map(function (e) { return opt(e, e); })));
      kids.push(el("div", {cls: "row"}, [add,
        button("Add to " + seg, "", null, function () {
          if (!add.value) return;
          d.list.push(add.value);
          d.dirty = true;
          advAgain();
        }),
        button("Confirm " + seg + " entrants", "big", null, async function () {
          var r = await act("/drivers/race/quali-advance", {segment: seg, entries: v.picked}, seg + " entrants confirmed");
          if (r) delete advDrafts[seg];
        }),
        item.confirmed ? button("Keep confirmed", "", null, function () {
          delete advDrafts[seg]; advAgain();
        }) : null]));
      if (advUnsaved) kids.push(el("div", {cls: "muted", text: "Not saved: pick the track layout, or a relay restart loses it."}));
      return el("div", {cls: "grid adv"}, kids);
    }
    function renderAdvance(r) {
      if (r) {
        advLast = Array.isArray(r.quali_advance) ? r.quali_advance : [];
        advUnsaved = r.quali_result_unsaved === "no_layout";
      }
      var keep = {};
      advLast.forEach(function (item) { keep[item.segment] = advDrafts[item.segment] = advanceDraft(item, advDrafts[item.segment]); });
      advDrafts = keep;
      var sig = JSON.stringify([advLast, advDrafts, advUnsaved]);
      if (sig === advSig) return;   // a poll that changed nothing keeps an open select
      advSig = sig;
      advBox.hidden = !advLast.length;
      advBox.replaceChildren.apply(advBox, advLast.map(advanceBox));
    }

    // -- tyres: compound per entry and the two display switches ----------------------
    function toggle(label, key) {
      var box = el("input", {type: "checkbox", "aria-label": label});
      box.addEventListener("change", function () {
        var body = {}; body[key] = box.checked;
        act("/drivers/race/settings", body, label + (box.checked ? " on" : " off"));
      });
      var text = el("span", {cls: "muted", text: label});
      return {box: box, label: el("label", {cls: "check"}, [box, text])};
    }
    var showTyre = toggle("Show compound", "show_compound");
    var showFuel = toggle("Show fuel", "show_fuel");
    var tyreBody = el("tbody");
    var tyreTable = el("div", {cls: "tbl"}, [el("table", {}, [el("thead", {}, [el("tr", {}, [
      "Entry", "Compound", "Sets", "Set by"].map(function (h) {
        return el("th", h === "Sets" ? {text: h, title: SETS_HINT} : {text: h}); }))]), tyreBody])]);
    var tyreRows = Object.create(null);   // keyed by entry name: no inherited keys
    var tyreEmpty = el("tr", {}, [el("td", {colspan: "4", cls: "muted", text: "No entries yet."})]);
    var tyreSets = Object.create(null);   // entry -> {sets, text, pending} of the race
    function setsCell(s) {
      var open = s && s.pending.length;
      // One part per compound, so a narrow desk wraps between compounds, never inside one.
      var parts = s ? Object.keys(s.sets).map(function (c) { return el("span", {cls: "mono nowrap", text: c + " " + s.sets[c]}); }) : [];
      return el("td", {cls: "sets", title: SETS_HINT}, [el("div", {cls: "pills"}, parts.concat(
        open ? [el("span", {cls: "pill amb", text: "?", title: "A set waits for Race Control in Tyres"})] : []))]);
    }
    // Each set still open: a pit stop waits for "tyres changed" or "no change", another set for its compound.
    function pendingControls(entry, s, sel) {
      return (s ? s.pending : []).map(function (p) {
        if (p.kind !== "stop") {
          var name = el("select", {"aria-label": "Compound of the " + p.kind + " set of " + entry},
                        [opt("", p.kind[0].toUpperCase() + p.kind.slice(1) + " set: compound?")].concat(
                          COMPOUNDS.slice(1).map(function (c) { return opt(c[0], c[1]); })));
          name.addEventListener("change", function () {
            name.blur();
            if (name.value) act("/drivers/race/tyre-set", {entry: entry, index: p.index, change: true, code: name.value},
                                "Tyre set named: " + entry);
          });
          return name;
        }
        var changed = button("Tyres changed", "", "tyre_changed\u0000" + entry + p.index, function () {
          act("/drivers/race/tyre-set", {entry: entry, index: p.index, change: true, code: sel.value},
              "Tyre change counted: " + entry);
        });
        changed.disabled = !sel.value;
        return el("span", {cls: "pills", style: "align-items: center"}, [el("span", {cls: "pill amb", text: "Pit stop: tyres?"}), changed,
          button("No change", "", "tyre_kept\u0000" + entry + p.index, function () {
            act("/drivers/race/tyre-set", {entry: entry, index: p.index, change: false}, "No tyre change: " + entry);
          })]);
      });
    }
    // A row's Sets cell, rebuilt only when its sets change and none of its controls has the focus.
    function fillSets(t, entry) {
      var s = tyreSets[entry], key = JSON.stringify(s || null) + t.sel.value;
      if (key === t.key || editing(t.sets)) return;
      t.key = key;
      t.sets.replaceChildren(el("div", {cls: "pills"}, [el("span", {cls: "mono nowrap", text: s ? s.text : ""})]
        .concat(pendingControls(entry, s, t.sel))));
    }
    function tyreRow(entry) {
      var sel = el("select", {"aria-label": "Tyre compound of " + entry},
                   COMPOUNDS.map(function (c) { return opt(c[0], c[1]); }));
      sel.addEventListener("change", function () {
        act("/drivers/race/compound", {entry: entry, code: sel.value || null}, "Compound set");
      });
      var by = el("td", {cls: "muted"});
      var sets = el("td", {cls: "sets"});
      var tr = el("tr", {}, [el("td", {text: entry}), el("td", {}, [sel]), sets, by]);
      return tyreRows[entry] = {tr: tr, sel: sel, by: by, sets: sets, key: null};
    }
    function renderTyres(entries, compounds) {
      var rows = entries.map(function (e) {
        var t = tyreRows[e] || tyreRow(e);
        var c = Object.prototype.hasOwnProperty.call(compounds, e) ? compounds[e] : null;
        if (document.activeElement !== t.sel) t.sel.value = c ? c.code : "";
        t.by.textContent = c ? c.who + " at " + new Date(c.ts * 1000).toLocaleTimeString() : "";
        fillSets(t, e);
        return t.tr;
      });
      placeRows(tyreBody, rows.length ? rows : [tyreEmpty]);
    }
    // Roster rows too: in qualifying the race has no entries.
    var tyreSrc = {roster: [], race: [], compounds: {}};
    function syncTyres() {
      var known = tyreSrc.roster.slice();
      tyreSrc.race.concat(Object.keys(tyreSrc.compounds)).forEach(function (e) {
        if (known.indexOf(e) < 0) known.push(e);
      });
      renderTyres(known, tyreSrc.compounds);
    }

    // -- readiness and senders -------------------------------------------------------
    var readyHead = el("tr");
    var readyBody = el("tbody");
    var readyTable = el("div", {cls: "tbl"}, [el("table", {}, [el("thead", {}, [readyHead]), readyBody])]);
    var sendBody = el("tbody");
    var sendTable = el("div", {cls: "tbl send"}, [el("table", {}, [el("thead", {}, [el("tr", {}, [
      "Sender", "Entry", "", ""].map(function (h) { return el("th", {text: h}); }))]), sendBody])]);

    // -- driver requests --------------------------------------------------------------
    // A waiting request opens with its fields; an approved one opens with Correct.
    var reqTitle = el("h3", {text: "Driver requests"});
    var reqList = el("div", {cls: "reqs"});
    // Clears a flood of registrations from a leaked link in one go.
    var rejectAll = button("Reject all waiting", "warn", "rej-all", function () {
      decide("/drivers/requests/reject-pending", {}, "Every waiting driver rejected");
    });
    // Approves the waiting requests on screen as Approve on each would; a skipped one keeps its edits.
    var approveAll = button("Approve all waiting", "go", "app-all", function () {
      if (!shownReq) return;
      decide("/drivers/requests/approve-pending", approveAllBody(shownReq.requests, reqDraft, shownMulti), function (d) {
        (d.approved || []).forEach(function (a) { delete reqDraft[a.conn]; delete reqOpen[a.conn]; });
        return approveAllSummary(d);
      });
    });
    var reqBar = el("div", {cls: "row", hidden: ""}, [approveAll, rejectAll,
      el("span", {cls: "muted", text: "Requests keep coming? Renew the invite link."})]);
    var okSummary = el("summary", {cls: "muted", text: "Approved drivers"});
    var okList = el("div", {cls: "reqs"});
    var okBox = el("details", {cls: "reqs-ok", open: ""}, [okSummary, okList]);
    var reqDraft = Object.create(null);   // conn -> unsaved name, entry and stint
    var reqOpen = Object.create(null);    // approved conns open for a correction
    var lastReq = null;
    var shownReq = null, shownMulti = false;   // the requests the list shows right now
    // A decided row re-renders only once the pressed button gives up the focus.
    function decide(path, body, done) {
      if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
      return act(path, body, done);
    }
    function choices(values, cur, label) {
      var list = values.indexOf(cur) < 0 && cur ? [cur].concat(values) : values;
      return el("select", {"aria-label": label}, list.map(function (v) { return opt(v, v, v === cur); }));
    }
    function requestEditor(r, d, multi) {
      var dr = reqDraft[r.conn] || (reqDraft[r.conn] = {});
      var pend = r.status === "pending";
      var name = el("input", {type: "text", maxlength: "24", "aria-label": "Driver name of " + r.name});
      name.value = typeof dr.name === "string" ? dr.name : r.name;
      name.addEventListener("input", function () { dr.name = name.value; });
      var entry = choices(d.entries || [], dr.entry || r.entry, "Entry of " + r.name);
      entry.addEventListener("change", function () { dr.entry = entry.value; });
      var seg = null;
      if (multi) {
        seg = choices(d.segments, dr.segment || r.segment, "Stint of " + r.name);
        seg.addEventListener("change", function () { dr.segment = seg.value; });
      }
      var save = button(pend ? "Approve" : "Save", pend ? "go" : "", null, async function () {
        var done = await decide(pend ? "/drivers/requests/approve" : "/drivers/requests/correct",
                             requestBody(r, dr, multi), pend ? "Driver approved" : "Driver corrected");
        if (done) { delete reqDraft[r.conn]; delete reqOpen[r.conn]; }
      });
      var cancel = pend ? null : button("Cancel", "", null, function () {
        delete reqDraft[r.conn]; delete reqOpen[r.conn];
        if (lastReq) renderRequests(lastReq, true);
      });
      return el("div", {cls: "row edit"}, [name, entry, seg, save, cancel, pend ? rejectBtn(r) : null]);
    }
    function rejectBtn(r) {
      return button("Reject", "warn", "rej-" + r.conn, function () {
        decide("/drivers/requests/reject", {conn: r.conn}, "Driver rejected: the code is revoked");
      });
    }
    // Race Control watches Live: one line says that drivers wait and opens Drivers.
    var waitTitle = el("strong", {cls: "grow"});
    var waitBox = el("div", {cls: "wait", hidden: ""}, [waitTitle].concat(openDrivers ? [
      button("Open Drivers", "", null, function () { openDrivers(); })] : []));
    function renderWaiting(d) {
      var title = waitingTitle(d.requests);
      waitBox.hidden = !title;
      waitTitle.textContent = title;
    }
    function renderRequests(d, force) {
      lastReq = d;
      renderWaiting(d);
      var rows = requestRows(d.requests);
      var dup = duplicates(d.requests);
      var waiting = rows.filter(function (r) { return r.status === "pending"; }).length;
      reqTitle.textContent = "Driver requests" + (waiting ? " (" + waiting + " waiting)" : "");
      reqBar.hidden = waiting < 2;
      if (!force && (reqList.contains(document.activeElement) || okList.contains(document.activeElement))) return;
      var multi = !!d.multi_lobby && (d.segments || []).length > 0;
      shownReq = d; shownMulti = multi;
      var keep = Object.create(null);
      var items = rows.map(function (r) {
        keep[r.conn] = true;
        var pend = r.status === "pending";
        var reg = r.registered || {};
        var changed = reg.name !== r.name || reg.entry !== r.entry || (reg.segment || null) !== (r.segment || null);
        var meta = pend ? "registered " + new Date(r.ts * 1000).toLocaleTimeString() : "approved by " + (r.who || "");
        if (changed) meta += "; registered as " + [reg.name, reg.entry, reg.segment].filter(Boolean).join(", ");
        if (r.disconnected) meta += "; disconnected: the driver registers again on the invite link";
        var open = pend || (reqOpen[r.conn] && !r.disconnected);
        var pill = requestState(r);
        var plain = pend && !changed && !r.disconnected && !dup[r.conn];
        var head = el("div", {cls: "row"}, [
          el("strong", {text: fitName(r.name, NAME_LIST_MAX), title: r.name}),
          el("span", {cls: "pill " + pill[1], text: pill[0]}),
          dup[r.conn] ? el("span", {cls: "pill bad", text: "duplicate",
            title: "Another request has the same name, entry and stint: approve only the driver's own"}) : null,
          el("span", {cls: "grow", text: [r.entry, multi ? r.segment : null].filter(Boolean).join(" \u00b7 ")}),
          open || r.disconnected ? null : button("Correct", "", null, function () {
            reqOpen[r.conn] = true; renderRequests(d, true);
          }),
          open ? null : rejectBtn(r)]);
        if (plain) head.className += " sr";
        return [pend, el("div", {cls: "req" + (pend ? " waiting" : ""), title: plain ? meta : ""}, [
          head, plain ? null : el("div", {cls: "muted", text: meta}), open ? requestEditor(r, d, multi) : null])];
      });
      Object.keys(reqDraft).forEach(function (c) { if (!keep[c]) delete reqDraft[c]; });
      var out = items.filter(function (i) { return i[0]; }).map(function (i) { return i[1]; });
      var ok = items.filter(function (i) { return !i[0]; }).map(function (i) { return i[1]; });
      if (!out.length) out = [el("div", {cls: "muted", text: ok.length ? "No registration waiting."
        : "No registrations yet: drivers register on the invite link."})];
      reqList.replaceChildren.apply(reqList, out);
      okSummary.textContent = "Approved drivers (" + ok.length + "): correct or reject";
      okBox.hidden = !ok.length;
      okList.replaceChildren.apply(okList, ok);
    }

    var connText = el("div", {cls: "muted", text: "Connecting to the relay…"});
    var startRow = el("div", {cls: "row", style: "flex-wrap: nowrap"}, [raceStart, startNote]);
    var evPart = el("div", {cls: "evpart"}, [evTitle,
      el("div", {cls: "row"}, [el("label", {cls: "check"}, [soundBox, el("span", {cls: "muted", text: "Sound on suspicion"})])]),
      evTable]);
    // The red flag's controls need the height: Race start and Formation Lap share one line there.
    function placeFormation(red) {
      var host = red && !startRow.hidden ? startRow : hudRow;
      if (formation.parentNode !== host) host.insertBefore(formation, host === hudRow ? hudPick : null);
      hudLabel.hidden = host === startRow;
      startNote.hidden = host === startRow && !raceStart.disabled;
      raceStart.style.flex = formation.style.flex = startNote.hidden ? "1 1 0" : "none";
      raceStart.title = startNote.hidden ? startNote.textContent : raceStart.title;
    }
    // Under the red flag the events lead: their Show standings gives the restart point.
    function placeEvents(red) {
      var host = evPart.parentNode, first = red ? restartBox : null;
      if (host && evPart.nextSibling !== first) host.insertBefore(evPart, first);
    }
    var parts = {
      live: [staleNote, waitBox, lapLine,
        el("div", {cls: "row finish"}, [mode, laps, finalLap, finish]),
        finishDue,
        classLapRow,
        el("div", {cls: "row red"}, [redFlag, safetyCar, vsc, frozenNote]),
        el("div", {cls: "row restart-choice"}, [restart, restartTyres]),
        el("div", {cls: "row restart-choice"}, [release, endRace]),
        askBox,
        earlyBox, doubtBox,
        startRow, unlockRow,
        hudRow,
        redBanner, msgs.live, lastChange],
      race: [restartBox, gridBox, raceNote, raceTable, stintBox, evPart],
      drivers: [reqTitle, reqBar, reqList, okBox, el("h3", {text: "Readiness"}), readyTable,
        el("h3", {text: "Senders"}), sendTable],
      corrections: [el("h3", {text: "Retirement"}),
        el("div", {cls: "row"}, [retEntry, retOn, retOff]),
        el("h3", {text: "Disconnect"}),
        el("div", {cls: "row"}, [dcEntry, dcWhen, dcOn]),
        el("div", {cls: "muted", text: "For a car Race Control saw leave the lobby. Withdraw it in the Race area's events."}),
        multiRow,
        el("h3", {text: "GO countdowns"}),
        el("div", {cls: "row"}, [goOpenBtn]),
        el("h3", {text: "Estimate"}),
        el("div", {cls: "row"}, [estEntry, estSide, estRef, estSec, estSet, estClear]),
        estList,
        el("h3", {text: "Correction"}),
        el("div", {cls: "row"}, [corrEntry, corrM, corrPit, corrWhy, corrBtn]),
        el("h3", {text: "Driver name"}),
        el("div", {cls: "row"}, [nameEntry, nameDriver, nameText, nameSet, nameClear]),
        nameList,
        el("h3", {text: "Fastest lap"}),
        el("div", {cls: "row"}, [flClass, flText, flClear]),
        el("div", {cls: "row"}, [flEntry, flDriver, flTime, flSet])],
      qualifying: [advBox, el("div", {cls: "row"}, [qEntry, qTime, qSet, qLap, qDelete, qRestore]),
        qList, qualiTable],
      dashboard: [el("h3", {text: "Dashboard"}),
        el("div", {cls: "row"}, [onAir, el("label", {cls: "muted", text: "Tower delay (s)"}), delay,
                                 el("label", {cls: "muted", text: "Public delay (s)"}), publicDelay]),
        el("div", {cls: "row"}, [towerNote]),
        el("div", {cls: "row"}, [floorNote]),
        syncRow,
        el("h3", {text: "Tyres"}),
        el("div", {cls: "row"}, [showTyre.label, showFuel.label]),
        tyreTable],
      setup: [el("div", {cls: "row"}, [el("strong", {text: "Invite"}), inviteText, copyBtn]),
        el("div", {cls: "row"}, [el("strong", {text: "Timing"}), timingText, timingCopy]),
        el("h3", {text: "Recording"}),
        el("div", {cls: "row"}, [recDot, recText, recStart, recStop, recCsv, recBrowse]),
        recWarn],
      trouble: [connText]
    };
    // Each part goes into its page's [data-desk] mount point; one without goes at the end of `root`.
    var slots = deskSlots(root);
    SLOTS.forEach(function (name) {
      var box = el("div", {cls: "dd dd-" + name}, name === "live" ? parts[name] : [msgs[name]].concat(parts[name]));
      if (slots[name]) slots[name].replaceChildren(box); else root.appendChild(box);
      box.addEventListener("click", function () { if (soundBox.checked && !audio) wakeAudio(); });
      box.addEventListener("pointerdown", function () { part = name; }, true);
      box.addEventListener("focusin", function () { part = name; }, true);
      if (TELE_SLOTS.indexOf(name) >= 0) box.classList.add("dd-tele");
    });
    // Without driver telemetry (#1572) the desk keeps the HUD message, Final lap, the red flag, SAFETY CAR and VSC.
    [lapLine, mode, laps, finish, finishDue, classLapRow, restart, restartTyres, release, endRace, frozenNote,
     askBox, earlyBox, doubtBox].concat(fullRedFlag ? [] : [redFlag]).forEach(function (e) { e.classList.add("dd-tele"); });

    function keepSelect(sel, items) {
      var cur = sel.value;
      if (document.activeElement === sel) return;
      sel.replaceChildren.apply(sel, items.map(function (i) { return opt(i[0], i[1], i[0] === cur); }));
    }

    // Overall, or in class mode one class: the lap shown is the one the form clears.
    function renderFastest(r) {
      lastRace = r;
      var names = flClasses(r);
      flClass.hidden = !names.length;
      keepSelect(flClass, [["", "Overall"]].concat(names.map(function (n) { return [n, n]; })));
      var cls = names.indexOf(flClass.value) >= 0 ? flClass.value : "";
      keepSelect(flEntry, flEntries(r, cls).map(function (e) { return [e, e]; }));
      var fl = scopedFastest(r, cls);
      flText.textContent = fl ? (cls ? cls + " fastest lap " : "Fastest lap ") + lapTime(fl.ms) + " · " +
        fitName(fl.driver, NAME_LIST_MAX) + " (" + fl.entry + ")" : "No fastest lap yet.";
      flClear.disabled = !fl;
    }
    function renderRace(r) {
      root.classList.toggle("dd-notele", r.driver_telemetry === false);
      var s = r.settings || {};
      onAir.dataset.on = s.visible ? "1" : "";
      onAir.textContent = s.visible ? "Hide dashboard" : "Show dashboard";
      onAir.className = s.visible ? "warn" : "";
      if (document.activeElement !== delay) delay.value = s.delay_s || 0;
      towerNote.textContent = towerDelayText(r.tower_delay);
      floorNote.textContent = publicFloorText(r.public_floor);
      floorNote.className = r.public_floor && r.public_floor.warn ? "floorwarn" : "muted";
      keepSelect(syncEntry, (r.entries || []).map(function (e) { return [e.entry, e.entry]; }));
      syncClear.disabled = !(r.tower_delay && typeof r.tower_delay.correction_s === "number");
      syncRow.hidden = !dashboardToggle || r.tower_sync === false;
      if (document.activeElement !== publicDelay) publicDelay.value = typeof s.public_delay_s === "number" ? s.public_delay_s : 30;
      showTyre.box.checked = s.show_compound !== false;
      showFuel.box.checked = s.show_fuel !== false;
      tyreSrc.race = (r.entries || []).map(function (e) { return e.entry; });
      tyreSrc.compounds = r.compounds || {};
      tyreSets = r.tyre_sets || Object.create(null);
      syncTyres();
      renderFastest(r);
      qList.textContent = qualiNote(r.quali_overrides, r.quali_laps);
      renderAdvance(r);
      if (document.activeElement !== mode) mode.value = s.finish_mode || "laps";
      if (document.activeElement !== laps) laps.value = s.lap_count || "";
      laps.hidden = mode.value !== "laps" || Array.isArray(r.stints);
      renderClassLaps(r, !laps.hidden);
      renderHudMessage(r);
      renderSafetyCar(r);
      finishDue.hidden = r.finish_due !== true;
      renderStints(r);
      renderQuestion(r);
      renderEarly(r);
      renderDoubts(r);
      renderRestart(r);
      renderGrid(r);
      var red = r.red_flag;
      if (document.activeElement !== restart) restart.value = r.restart_mode || "keep";
      restart.hidden = !red && !(r.entries || []).some(function (e) { return e.status === "red_flag"; });
      var tr = r.tyre_restart || {};
      tyreCrash = typeof tr.crash === "number" ? tr.crash : null;
      if (document.activeElement !== restartTyres) restartTyres.value = tr.new === false ? "same" : "new";
      restartTyres.hidden = restart.hidden || tyreCrash === null;
      release.hidden = !red;
      endRace.hidden = !endShown(r);
      redFlag.hidden = !redFlagShown(r);
      frozenNote.hidden = redFlagShown(r);
      endCrash = endRace.hidden ? null : r.restart.crash;
      redBanner.hidden = !red;
      redBanner.textContent = red ? "Red flag: each car continues from its anchor when it leaves the box of the restart lobby (" +
        (red.mode === "neutralise" ? "release together" : "staggered release") + ")." : "";
      var la = r.last_action;
      lastChange.textContent = la ? "Last change: " + (ACTIONS[la.action] || la.action) +
        (la.who === "race" ? "" : " by " + la.who) + " at " + new Date(la.ts * 1000).toLocaleTimeString() : "";
      var lock = r.start_locked ? r.start_locked.charAt(0).toUpperCase() + r.start_locked.slice(1) + "." : "";
      raceStart.disabled = !!lock;
      startRow.hidden = !!lock && !!r.counting && !unlockStart;   // a counting race needs the room
      placeEvents(!!red);
      startCounting = !!r.counting;
      startFinished = !!r.finished;
      unlockRow.hidden = !(unlockStart && lock);
      // An unread Timer tab allows only keep: a reset here could outrank another machine's timer.
      var freshOpt = unlockTimer.options[0];
      freshOpt.disabled = r.timer_known === false;
      freshOpt.title = freshOpt.disabled ? "The Timer tab is not readable: keep the timer, then START it by hand." : "";
      if (freshOpt.disabled) unlockTimer.value = "keep";
      raceStart.title = lock;
      var timed = r.start_timer !== false;
      startNote.textContent = r.start_pending ? "Race started: the timer starts once the Timer tab is readable."
        : lock ? "Locked: " + lock + (unlockStart && r.timer_known === false
          ? " Unlock with the timer kept, then START the timer by hand." : "")
        : r.start_armed ? (timed ? "Armed: the race timer starts on the first race lap."
          : "Armed: the race counts from the grid. Race start does not touch the race timer.")
        : r.start_unlock ? (r.start_unlock === "keep"
          ? "Unlocked once by the director. The race timer keeps running, Race start rebuilds the race only."
          : "Unlocked once by the director. The race timer starts fresh on the first race lap.")
        : timed ? "Press with the cars on the grid: clears the lobby laps, the race timer starts on the first race lap."
        : "Press with the cars on the grid: clears the lobby laps. Race start does not touch the race timer.";
      placeFormation(!!red);
      raceNote.textContent = {no_line: "No distance: pick a track layout with a downloaded racing line.",
        waiting: "Waiting for the start.", final_lap: "Final lap.", finishing: "Finishing.",
        finished: "Finished."}[r.state] || "";
      nameSrc.race = r.entries || [];
      nameSrc.overrides = r.driver_overrides || [];
      keepSelect(nameDriver, nameDrivers());
      nameList.textContent = nameSrc.overrides.length ? "Name overrides: " + nameSrc.overrides.map(function (o) {
        return o.entry + " " + (o.driver || "(no sender)") + " \u2192 " + o.name;
      }).join(", ") : "";
      var est = (r.entries || []).filter(function (e) { return e.estimate; });
      estList.textContent = est.length ? "Estimated: " + est.map(function (e) {
        return e.entry + " " + estimateText(e.estimate) +
          (e.status === "est" ? "" : " (waiting for its data to stop)");
      }).join(", ") : "";
      lapLine.textContent = lapText(r);
      var all = r.entries || [];
      function raceRow(e, grouped, k) {
        var i = all.indexOf(e);
        var st = STATUS[e.status] || [e.status, ""];
        var stPill = {cls: "pill " + st[1], text: st[0]};
        if (e.status === "est" && e.estimate) {
          stPill.title = "Estimated " + estimateText(e.estimate) + " until its data returns";
        }
        var gap = gapCell(e, grouped, i, k);
        var cells = [el("td", grouped ? {cls: "num", text: String(e.class_pos), title: "P" + (i + 1) + " overall"}
                                      : {cls: "num", text: String(i + 1)}), logoCell(e),
          el("td", {}, [el("div", {text: e.entry}), el("div", {cls: "muted nowrap", text: fitName(e.driver, NAME_MAX),
            title: e.driver + (e.driver_registered && e.driver !== e.driver_registered ? " (registered as " +
                               e.driver_registered + ")" : "")})]),
          el("td", {cls: "num", text: String(e.laps)}),
          el("td", {cls: "num" + (gap.lap ? " lap" : ""), text: gap.text}),
          el("td", {cls: "num", text: secs(intervalTime(e, grouped))}),
          el("td", {}, [el("div", {cls: "pills"}, [suspected[e.entry] ? el("span", {cls: "pill bad", text: "Suspected DC"}) : null,
                        st[0] ? el("span", stPill) : null,
                        e.finished ? el("span", {cls: "pill ok", text: "Finished"}) : null,
                        e.rejoin ? el("span", {cls: "pill amb", text: "Rejoin"}) : null,
                        e.early_exit ? el("span", {cls: "pill bad", text: "Early box exit",
                          title: fitName(e.early_exit.driver, NAME_MAX) + " left the box before its old car stood"}) : null,
                        e.session_doubt ? el("span", {cls: "pill amb", text: "New session?",
                          title: "GT7 cleared its best lap in lap " + e.session_doubt.lap}) : null,
                        e.position_mismatch ? el("span", {cls: "pill amb", text: "GT7 P" + e.gt7_position,
                                                           title: "GT7's position disagrees with the distance order"}) : null])]),
          el("td", {cls: "num", text: String(e.pit_stops), title: PIT_HINT}),
          setsCell(tyreSets[e.entry]),
          el("td", {cls: "num", text: e.correction_m ? (e.correction_m > 0 ? "+" : "") + e.correction_m + " m" : ""})];
        return el("tr", {}, cells);
      }
      var rows = [];
      classGroups(r).forEach(function (g) {
        if (g.name !== null) {
          var name = el("span", {text: g.name || "Unclassed"});
          if (g.color) name.style.color = g.color;
          rows.push(el("tr", {cls: "cls"}, [el("td", {colspan: "10"}, [name,
            g.lap !== null ? el("span", {cls: "lap", text: "Lap " + g.lap + (g.laps !== null ? " / " + g.laps : "")}) : null,
            g.lobby !== null ? el("span", {cls: "lap", text: "Lobby lap " + g.lobby +
                                                             (g.lobbyLaps !== null ? " / " + g.lobbyLaps : "")}) : null])]));
        }
        g.rows.forEach(function (e, k) { rows.push(raceRow(e, g.name !== null, k)); });
      });
      if (!rows.length) rows = [el("tr", {}, [el("td", {colspan: "10", cls: "muted", text: "No driver data yet."})])];
      raceBody.replaceChildren.apply(raceBody, rows);
      var quali = r.mode === "qualifying";
      raceTable.hidden = quali;
      qualiTable.hidden = !quali;
      if (quali) { raceNote.textContent = qualiRaceNote(r); renderQuali(r); }
    }
    function renderQuali(r) {
      var rows = [];
      qualiGroups(r).forEach(function (g) {
        if (g.name !== null) {
          var name = el("span", {text: g.name || "Unclassed"});
          if (g.color) name.style.color = g.color;
          rows.push(el("tr", {cls: "cls"}, [el("td", {colspan: "7"}, [name])]));
        }
        g.rows.forEach(function (e, k) {
          var c = qualiCells(e, g.name !== null, k);
          rows.push(el("tr", {}, [
            el("td", g.name !== null ? {cls: "num", text: c.pos, title: "P" + e.pos + " overall"} : {cls: "num", text: c.pos}),
            logoCell(e),
            el("td", {}, [el("div", {text: e.entry}), el("div", {cls: "muted nowrap", text: fitName(e.driver, NAME_MAX),
                                                                title: e.driver || ""})]),
            el("td", {cls: "num" + (c.bestFl ? " fl" : ""), text: c.best}),
            el("td", {cls: "num", text: c.gap}),
            el("td", {cls: "num", text: c.interval}),
            el("td", {cls: "num" + (c.mark ? " " + c.mark : ""), text: c.last})]));
        });
      });
      if (!rows.length) rows = [el("tr", {}, [el("td", {colspan: "7", cls: "muted", text: "No qualifying laps yet."})])];
      qualiBody.replaceChildren.apply(qualiBody, rows);
    }

    var sendKey = null;
    function renderSenders(rd) {
      var multi = !!rd.multi_lobby;
      var entries = Array.from(new Set(rd.rows.map(function (r) { return r.entry; })));
      tyreSrc.roster = entries;
      syncTyres();
      keepSelect(corrEntry, entries.map(function (e) { return [e, e]; }));
      keepSelect(estEntry, entries.map(function (e) { return [e, e]; }));
      keepSelect(estRef, entries.map(function (e) { return [e, e]; }));
      keepSelect(retEntry, entries.map(function (e) { return [e, e]; }));
      keepSelect(dcEntry, entries.map(function (e) { return [e, e]; }));
      keepSelect(nameEntry, entries.map(function (e) { return [e, e]; }));
      nameSrc.ready = rd.rows;
      keepSelect(nameDriver, nameDrivers());
      multiRow.hidden = !multi;
      keepSelect(rejoinEntry, entries.map(function (e) { return [e, e]; }));
      keepSelect(qEntry, entries.map(function (e) { return [e, e]; }));
      var conns = [];
      rd.rows.forEach(function (r) {
        r.senders.forEach(function (s) {
          if (s.connected) conns.push([r.entry + "\u0000" + s.conn, r.entry + ": " + s.name]);
        });
      });
      keepSelect(changeSel, conns);
      changeBtn.disabled = !conns.length;
      // Readiness: one row per entry; endurance shows the stint on air and the next one.
      var focus = multi ? (rd.focus || []).filter(Boolean) : [null];
      if (multi && !focus.length) focus = Array.from(new Set(rd.rows.map(function (r) { return r.segment; })));
      readyHead.replaceChildren.apply(readyHead, [el("th", {text: "Entry"})].concat(focus.map(function (f) {
        return el("th", {text: f || "Sender"}); })));
      var byKey = Object.create(null);
      rd.rows.forEach(function (r) { byKey[r.entry + "\u0000" + (multi ? r.segment : null)] = r; });
      var ready = entries.map(function (e) {
        return el("tr", {}, [el("td", {text: e})].concat(focus.map(function (f) {
          var r = byKey[e + "\u0000" + f];
          return el("td", {}, [el("div", {cls: "pills"}, readyPills(r ? r.senders : [], NAME_LIST_MAX).map(function (p) {
            return el("span", {cls: "pill " + p[1], text: p[0]}); }))]);
        })));
      });
      if (!ready.length) ready = [el("tr", {}, [el("td", {cls: "muted", text: "No entries known yet."})])];
      readyBody.replaceChildren.apply(readyBody, ready);

      var key = JSON.stringify([entries, rd.rows]);
      if (key === sendKey || editing(sendBody)) return;   // keep an open choice
      sendKey = key;
      var rows = [];
      rd.rows.forEach(function (r) {
        r.senders.forEach(function (s) {
          var state = senderState(s);
          var who = el("td", {}, [el("div", {text: fitName(s.name, NAME_LIST_MAX), title: s.name}),
                                  el("span", {cls: "pill " + state[1], text: state[0]})]);
          var where = el("td", {}, [el("div", {text: r.entry}), el("div", {cls: "muted", text: r.segment || ""})]);
          if (!s.connected) {
            rows.push(el("tr", {}, [who, where, el("td", {colspan: "2", cls: "muted",
              text: {pending: "Approve it under Driver requests",
                     disconnected: "Registers again on the invite link"}[s.approval] || "Not sending"})]));
            return;
          }
          var to = el("select", {"aria-label": "Move " + s.name + " to another entry"},
                      entries.filter(function (e) { return e !== r.entry; }).map(function (e) { return opt(e, e); }));
          rows.push(el("tr", {}, [who, where,
            el("td", {}, [el("div", {cls: "row"}, [to, button("Move", "", null, function () {
              act("/drivers/reassign", {conn: s.conn, entry: to.value}, "Sender moved");
            })])]),
            el("td", {}, [button("Disconnect", "warn", "disc-" + s.conn, function () {
              act("/drivers/disconnect", {conn: s.conn}, "Sender disconnected");
            })])]));
        });
      });
      if (!rows.length) rows = [el("tr", {}, [el("td", {colspan: "4", cls: "muted", text: "No sender connected."})])];
      sendBody.replaceChildren.apply(sendBody, rows);
    }

    function markStale(ok) {
      if (ok) { state.fails = 0; state.staleSince = null; }
      else { state.fails = (state.fails || 0) + 1; state.staleSince = state.staleSince || new Date(); }
      var stale = state.fails >= STALE_POLLS;
      staleNote.hidden = !stale;
      connText.textContent = ok ? "Relay reachable, updated " + new Date().toLocaleTimeString() + "."
        : "Relay not answering since " + state.staleSince.toLocaleTimeString() + ".";
      if (stale) staleNote.textContent = "Relay not reachable since " + state.staleSince.toLocaleTimeString() +
        ": the tables below are not current.";
      [raceTable, qualiTable, evTable, readyTable, sendTable, reqList, gridBox].concat(map ? [mapSvg] : []).forEach(function (t) {
        t.classList.toggle("stale", stale);
      });
    }
    async function poll() {
      // Both start at once; a slow recording call never holds back the race table.
      var raceCall = call("/drivers/race", undefined, true);
      var recCall = call("/drivers/race/recording", undefined, true);
      var reqCall = call("/drivers/requests", undefined, true);
      var r = await raceCall;
      markStale(!!r);
      if (r) renderRace(r);
      if (r) renderGo(r);
      if (r && map) map.sync(r.track || null).then(function () { map.draw(mapCars(r), {byPlace: r.mode === "qualifying"}); });
      // Under the red flag the map hides: the lobby is down and its dots would only stand.
      if (r && mapSvg) (mapSvg.closest(".mapcard") || mapSvg).style.display = r.red_flag || r.driver_telemetry === false ? "none" : "";
      var rec = await recCall;
      if (renderRecording(rec, r || (seen && seen.race)) && r) renderRace(r);
      var rd = await call("/drivers/readiness", undefined, true);
      if (rd) renderSenders(rd);
      var rq = await reqCall;
      if (rq) renderRequests(rq);
      seen = remember(seen, r, rec, rq);
      var report = deskReport(seen, staleNote.hidden === false);
      if (onState && report) onState(report);
    }
    async function refreshInvite() {
      var d = await call("/drivers/invite", undefined, true);
      if (!d) return;
      // Drivers reach the relay through the Funnel; the desk's own origin may be the tailnet.
      state.invite = d.active ? (d.base || location.origin) + "/console/drive?i=" + encodeURIComponent(d.id) : null;
      inviteText.textContent = state.invite || "No invite: it starts with the event.";
      copyBtn.disabled = !state.invite;
      var t = await call("/drivers/timing-link", undefined, true);
      if (!t) return;
      var funnel = t.active ? (t.funnel_url || location.origin + "/console/timing?l=" + encodeURIComponent(t.id)) : null;
      state.timing = t.active && t.served === "hosted" && t.hosted_url ? t.hosted_url : funnel;
      var note = "";
      if (t.active && t.hosted_url) {   // the league's timing host (#1161)
        var h = t.host || {};
        note = t.served === "hosted" ? " (hosted, " : " (Funnel; hosted page also live, ";
        note += h.connected ? h.viewers + " viewers on the host, about " +
          Math.round((h.requests_today || 0) + (h.msgs_today || 0) / 20) + " of 100000 requests today"
          : "host not reachable";
        note += (h.quota_low ? "; quota nearly used: viewers stay on Funnel" : "") + ")";
      }
      timingText.textContent = state.timing ? state.timing + note : "No timing link: it starts with the event.";
      timingCopy.disabled = !state.timing;
    }
    var refresh = serial(poll);
    var ticks = 0;
    refresh(); refreshInvite();
    setInterval(function () { if (pollDue(refresh.busy(), state.fails >= STALE_POLLS, ++ticks)) refresh(); }, 2000);
    setInterval(refreshInvite, 15000);
    return {refresh: refresh};
  }
  window.DriverDesk = {mount: mount};
})();
