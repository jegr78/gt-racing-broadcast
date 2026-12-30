"""The race review page (#1440). `race_review.render` fills __TITLE__ (escaped) and
__DATA__ (base64 only). The page loads nothing: no network, no external file. The
`review-core` script holds the unpacking and lookups without any DOM use, so the tests
run it under node."""

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Race review: __TITLE__</title>
<style>
  :root { --ink: #1d2126; --muted: #5f6873; --edge: #d9dde2; --panel: #f4f6f8; --bad: #c62a37;
          --amb: #a85f00; --ok: #18794e; --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  * { box-sizing: border-box; }
  body { margin: 0; font: 15px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; color: var(--ink); background: #fff; }
  header, main { max-width: 1100px; margin: 0 auto; padding: 14px 18px; }
  header { border-bottom: 1px solid var(--edge); }
  h1 { margin: 0; font-size: 22px; }
  h2 { font-size: 18px; margin: 26px 0 8px; }
  h3 { font-size: 16px; margin: 18px 0 6px; }
  .sub { font-size: 16px; margin-top: 2px; }
  .muted { color: var(--muted); }
  .provisional { margin: 10px 0 4px; padding: 8px 11px; border-left: 4px solid var(--amb); background: #fff6e8; }
  .mono, td.num { font-family: var(--mono); }
  .races { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
  button { font: inherit; color: var(--ink); background: var(--panel); border: 1px solid var(--edge);
           border-radius: 6px; padding: 4px 11px; min-height: 32px; cursor: pointer; }
  button:hover { border-color: var(--muted); }
  button:focus-visible, input:focus-visible { outline: 2px solid #2b6cb0; outline-offset: 1px; }
  .slider { display: flex; align-items: center; gap: 8px; }
  input[type=range] { flex: 1 1 auto; min-width: 0; height: 28px; margin: 0; accent-color: var(--ink); }
  .track { position: relative; flex: 1 1 auto; min-width: 0; }
  .track input[type=range] { width: 100%; }
  #ticks { position: relative; height: 10px; margin: 0 7px; }
  .tick { position: absolute; top: 0; width: 2px; height: 10px; margin-left: -1px; background: var(--muted); }
  .tick.start, .tick.final_lap { background: var(--ok); height: 10px; width: 3px; }
  .tick.dc, .tick.red_flag { background: var(--bad); width: 3px; }
  .tick.sc, .tick.sc_in { background: var(--amb); width: 3px; }
  .moments-head { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 6px; }
  .moments-head select { font: inherit; padding: 4px 8px; border: 1px solid var(--edge); border-radius: 6px; }
  .readout { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 16px; margin: 6px 0 8px; }
  .clock { font-family: var(--mono); font-size: 22px; font-weight: 600; }
  .banner { border: 1px solid var(--bad); color: var(--bad); border-radius: 6px; padding: 5px 9px; margin-bottom: 8px; font-weight: 600; }
  .banner.sc { border-color: var(--amb); color: var(--amb); }
  .tbl { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th, td { text-align: left; padding: 4px 7px; border-bottom: 1px solid var(--edge); vertical-align: top; }
  th { color: var(--muted); font-weight: 500; font-size: 13px; }
  th.num, td.num { text-align: right; white-space: nowrap; }
  td.num { font-size: 14px; }
  tr.cls th { background: var(--panel); color: var(--ink); font-size: 14px; font-weight: 600; border-left: 4px solid var(--edge); }
  .pill { display: inline-block; border-radius: 9px; padding: 0 7px; font-size: 12px; border: 1px solid var(--edge); margin-right: 4px; }
  .pill.bad { border-color: var(--bad); color: var(--bad); }
  .pill.amb { border-color: var(--amb); color: var(--amb); }
  .pill.sc { border-color: var(--amb); color: var(--amb); font-weight: 600; }
  .pill.ok { border-color: var(--ok); color: var(--ok); }
  details { border: 1px solid var(--edge); border-radius: 6px; margin: 6px 0; }
  summary { cursor: pointer; padding: 6px 10px; }
  details table { margin: 0 0 6px; max-width: 720px; }
  #own-laps table { table-layout: fixed; }
  tr.best td { font-weight: 600; }
  tr.invalid td { color: var(--muted); }
  tr.gap td { color: var(--muted); font-style: italic; }
  .filter { display: flex; gap: 8px; align-items: center; margin-bottom: 6px; }
  .filter input { font: inherit; padding: 4px 8px; border: 1px solid var(--edge); border-radius: 6px; min-width: 16em; }
  #status { margin: 14px 0; }
  #status.err { color: var(--bad); }
  [hidden] { display: none !important; }
  @media print { button, .slider, .filter, .races, .moments-head { display: none; } details { break-inside: avoid; } }
</style>
</head>
<body>
<header>
  <h1>Race review</h1>
  <div class="sub">__TITLE__</div>
  <p class="provisional" id="provisional">This file is the stewards' material for reviewing the incidents, and every result in it stays provisional until the league publishes the final result in Discord.</p>
  <div class="muted" id="about"></div>
</header>
<main>
  <div id="status" role="status">Unpacking the file...</div>
  <div id="content" hidden>
    <p class="muted" id="norace" hidden>This event has no race recording, so this file has no standings, moments or lap times of a field.</p>
    <section aria-labelledby="h-own" id="own" hidden>
      <h2 id="h-own">The driver's laps</h2>
      <p class="muted">The laps of the driver's own car from the relay's telemetry recordings, per GT7 session. The position is GT7's at the line. A note says why a lap is left out of the best lap and the other pace figures.</p>
      <div id="own-laps"></div>
    </section>
    <section class="race" aria-labelledby="h-standings">
      <h2 id="h-standings">Standings</h2>
      <div class="races" id="races"></div>
      <div class="slider">
        <button type="button" id="back" aria-label="One second earlier">&#8249;</button>
        <div class="track">
          <input type="range" id="slider" min="0" max="0" step="1" value="0" aria-label="Time in the recording">
          <div id="ticks" aria-hidden="true"></div>
        </div>
        <button type="button" id="fwd" aria-label="One second later">&#8250;</button>
      </div>
      <div class="readout"><span class="clock" id="clock">-</span><span id="elapsed" class="muted"></span>
        <span id="state"></span></div>
      <div class="banner" id="red" hidden>Red flag</div>
      <div class="banner sc" id="sc" hidden></div>
      <div class="tbl"><table>
        <thead><tr><th class="num">Pos</th><th>Car</th><th class="num">Laps</th><th class="num">Gap</th>
          <th class="num">Int.</th><th>Status</th><th class="num">Pits</th><th class="num">Corr.</th><th>Tyre</th><th>Sets</th></tr></thead>
        <tbody id="rows"></tbody>
      </table></div>
    </section>
    <section class="race" aria-labelledby="h-moments">
      <h2 id="h-moments">Moments</h2>
      <div class="moments-head">
        <label for="moment-kind" class="muted">Show</label>
        <select id="moment-kind">
          <option value="">All moments</option><option value="start">Race starts</option>
          <option value="pit">Pit stops</option><option value="dc">DCs</option>
          <option value="red_flag">Red flags</option><option value="sc">Safety Car and VSC</option>
          <option value="final_lap">Final laps</option>
        </select>
        <span class="muted">The marks under the time slider show the same moments.</span>
      </div>
      <div class="tbl"><table>
        <thead><tr><th>Time</th><th>Moment</th><th>Car</th><th></th></tr></thead>
        <tbody id="moments"></tbody>
      </table></div>
    </section>
    <section class="race" aria-labelledby="h-events">
      <h2 id="h-events">Disconnects and red flags</h2>
      <div class="tbl"><table>
        <thead><tr><th>Time</th><th>Car</th><th>What</th><th>Decision</th><th></th></tr></thead>
        <tbody id="events"></tbody>
      </table></div>
    </section>
    <section class="race" aria-labelledby="h-laps">
      <h2 id="h-laps">Lap times</h2>
      <div id="laps"></div>
    </section>
    <section aria-labelledby="h-log">
      <h2 id="h-log">Decisions and corrections</h2>
      <div class="filter"><input type="search" id="filter" placeholder="Filter, e.g. a car or a name" aria-label="Filter the log">
        <span class="muted" id="logcount"></span></div>
      <div class="tbl"><table>
        <thead><tr><th>Time</th><th>Who</th><th>What</th><th>Details</th></tr></thead>
        <tbody id="log"></tbody>
      </table></div>
    </section>
  </div>
</main>
<script id="data" type="application/octet-stream">__DATA__</script>
<script id="review-core">
var ReviewCore = (function () {
  "use strict";
  var T_SCALE = 1e6, KEY_EVERY = 64, RACE_GAP_S = 120;

  async function unpack(text) {
    var bin = atob(String(text).replace(/\s+/g, ""));
    var bytes = new Uint8Array(bin.length);
    for (var i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    var stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    return JSON.parse(await new Response(stream).text());
  }

  // One sample from the one before it; a row that did not change is shared, never copied.
  function step(prev, frame, cols) {
    if (!Array.isArray(frame)) return {head: null, rows: null, order: null, raw: frame.raw};
    var head = Object.assign({}, (prev && prev.head) || {});
    if (frame[0]) {
      Object.assign(head, frame[0][0]);
      frame[0][1].forEach(function (k) { delete head[k]; });
    }
    var old = (prev && prev.rows) || {}, rows = {}, order = [];
    for (var j = 1; j < frame.length; j++) {
      var it = frame[j], ref = it[0], base = old[ref], row;
      if (it.length === 1 && base) row = base;
      else {
        row = Object.assign({}, base || {});
        for (var i = 1; i < it.length;) {
          var c = Math.floor(it[i] / 4), kind = it[i] % 4, name = cols[c];
          if (kind === 2) { delete row[name]; i += 1; continue; }
          var v = it[i + 1];
          if (kind === 1) v = (Math.round(row[name] * 1000) + v) / 1000;
          else if (kind === 3) v = row[name] + v;
          row[name] = v;
          i += 2;
        }
      }
      rows[ref] = row;
      order.push(row);
    }
    return {head: head, rows: rows, order: order};
  }

  function docOf(state) {
    if (state.order === null) return state.raw;
    return Object.assign({}, state.head, {rows: state.order});
  }

  // `starts`: the wall times the recording marked as race starts, null in an older one.
  function Samples(enc, starts) {
    var n = enc.frames.length, t = new Float64Array(n), prev = null, keys = [], states = new Array(n);
    var sc = new Uint8Array(n);
    var track = {};   // entry -> [[index, pit_stops, compound]] at each change
    for (var i = 0; i < n; i++) {
      var dt = enc.t[i];
      t[i] = Array.isArray(dt) ? dt[0] : (Math.round(t[i - 1] * T_SCALE) + dt) / T_SCALE;
      var s = step(prev, enc.frames[i], enc.cols);
      if (i % KEY_EVERY === 0) keys.push(s);
      var doc = docOf(s);
      states[i] = doc && typeof doc === "object" ? doc.state : undefined;
      sc[i] = !doc || !doc.safety_car ? 0 : doc.safety_car === "vsc" ? 2 : 1;   // an older sample says true
      ((doc && Array.isArray(doc.rows) && doc.rows) || []).forEach(function (r) {
        var e = String(r.entry), list = track[e] || (track[e] = []), last = list[list.length - 1];
        if (!last || last[1] !== r.pit_stops || last[2] !== r.compound) list.push([i, r.pit_stops, r.compound]);
      });
      prev = s;
    }
    this.enc = enc;
    this.t = t;
    this.n = n;
    this.keys = keys;
    this.states = states;
    this.sc = sc;
    this.track = track;
    this.starts = Array.isArray(starts) ? starts : null;
  }
  Samples.prototype.at = function (i) {
    var k = Math.floor(i / KEY_EVERY), s = this.keys[k];
    for (var j = k * KEY_EVERY + 1; j <= i; j++) s = step(s, this.enc.frames[j], this.enc.cols);
    return Object.assign({t: this.t[i]}, docOf(s));
  };
  // The index of the sample nearest `time`; a tie goes to the earlier one, like the relay.
  Samples.prototype.nearest = function (time) {
    var t = this.t, lo = 0, hi = this.n - 1;
    if (this.n === 0) return -1;
    if (time <= t[0]) return 0;
    if (time >= t[hi]) return hi;
    while (hi - lo > 1) {
      var mid = (lo + hi) >> 1;
      if (t[mid] <= time) lo = mid; else hi = mid;
    }
    return time - t[lo] <= t[hi] - time ? lo : hi;
  };
  Samples.prototype.sampleAt = function (time) {
    var i = this.nearest(time);
    return i < 0 ? null : this.at(i);
  };
  // [first, last] sample index of each race: a new one at a marked race start or after a
  // finished sample; an older recording without marks also splits at a long pause.
  Samples.prototype.races = function () {
    var out = [], start = 0, marks = this.starts, m = 0, t = this.t;
    if (marks) marks = marks.slice().sort(function (a, b) { return a - b; });
    for (var i = 1; i <= this.n; i++) {
      var marked = false;
      if (marks && i < this.n) {
        while (m < marks.length && marks[m] <= t[i - 1]) m++;
        if (m < marks.length && marks[m] <= t[i]) { marked = true; m++; }
      }
      if (i === this.n || marked || (!marks && t[i] - t[i - 1] > RACE_GAP_S) ||
          (this.states[i - 1] === "finished" && this.states[i] !== "finished")) {
        out.push([start, i - 1]);
        start = i;
      }
    }
    return this.n ? out : [];
  };
  // {pit_stops, compound} of `entry` in the sample nearest `time`.
  Samples.prototype.carAt = function (entry, time) {
    var list = this.track[String(entry)], i = this.nearest(time), pick = null;
    if (!list || i < 0) return null;
    for (var lo = 0, hi = list.length - 1; lo <= hi;) {
      var mid = (lo + hi) >> 1;
      if (list[mid][0] <= i) { pick = list[mid]; lo = mid + 1; } else hi = mid - 1;
    }
    return pick && {pit_stops: pick[1], compound: pick[2]};
  };

  // [out, in, kind] of each Safety Car ("sc") or VSC ("vsc") phase: out at the first sample
  // with it, in at the first without it or with the other kind, or at the last sample.
  Samples.prototype.scPhases = function () {
    var out = [], from = null, kind = 0;
    for (var i = 0; i <= this.n; i++) {
      var k = i < this.n ? this.sc[i] : 0;
      if (k === kind) continue;
      if (kind) out.push([from, i < this.n ? this.t[i] : this.t[this.n - 1], kind === 2 ? "vsc" : "sc"]);
      from = this.t[i];
      kind = k;
    }
    return out;
  };
  // "SC" or "VSC" when the lap from `start` to `end` touches a phase, the Safety Car first, else null.
  function underSc(phases, start, end) {
    var hit = phases.filter(function (p) { return start < p[1] && end > p[0]; });
    if (!hit.length) return null;
    return hit.some(function (p) { return p[2] === "sc"; }) ? "SC" : "VSC";
  }

  // What happened when, sorted by time: each race's start and final lap, every pit stop
  // (a pit stop count that rises), each DC that was not dismissed or withdrawn, and each
  // red flag, and each Safety Car out and in. `events` is the recording's DC and red flag list.
  var RUNNING = {racing: 1, final_lap: 1, finishing: 1, finished: 1};
  Samples.prototype.moments = function (events) {
    var out = [], self = this;
    this.races().forEach(function (r) {
      var started = false, last = false;
      for (var i = r[0]; i <= r[1]; i++) {
        var st = self.states[i];
        if (!started && RUNNING[st]) { out.push({t: self.t[i], kind: "start"}); started = true; }
        if (!last && st === "final_lap") { out.push({t: self.t[i], kind: "final_lap"}); last = true; }
      }
    });
    this.scPhases().forEach(function (p, k, all) {
      out.push({t: p[0], kind: "sc", sc: p[2]});
      var next = all[k + 1];
      if (next ? next[0] !== p[1] : !self.sc[self.n - 1]) out.push({t: p[1], kind: "sc_in", sc: p[2]});
    });
    Object.keys(this.track).forEach(function (entry) {
      var list = self.track[entry];
      for (var k = 1; k < list.length; k++) {
        var was = list[k - 1][1], now = list[k][1];
        if (typeof was === "number" && typeof now === "number" && now > was)
          out.push({t: self.t[list[k][0]], kind: "pit", entry: entry, stop: now, compound: list[k][2]});
      }
    });
    (events || []).forEach(function (ev) {
      var at = typeof ev.last_packet === "number" ? ev.last_packet : ev.opened;
      if (typeof at !== "number") return;
      if (ev.kind === "red_flag") out.push({t: at, kind: "red_flag", ev: ev});
      else if (ev.state !== "dismissed" && !ev.withdrawn_by)
        out.push({t: at, kind: "dc", entry: String(ev.entry), ev: ev});
    });
    return out.sort(function (a, b) { return a.t - b.t; });
  };

  // The fastest lap GT7 took as valid, or null: a lap without a verdict is never best.
  function bestLap(laps) {
    var best = null;
    laps.forEach(function (l) { if (l.valid === true && (best === null || l.ms < best)) best = l.ms; });
    return best;
  }
  return {unpack: unpack, Samples: Samples, bestLap: bestLap, underSc: underSc};
})();
</script>
<script>
(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var STATUS = {box: ["Box", "amb"], no_data: ["No data", "bad"], dc: ["DC", "bad"], est: ["Estimated", "amb"],
                waiting: ["Waiting", ""], red_flag: ["Red flag", "bad"], no_sender: ["No sender", ""],
                retired: ["DNF", "bad"]};
  var STATES = {waiting: "Waiting for the start", racing: "Racing", final_lap: "Final lap", finishing: "Finishing",
                finished: "Finished", no_line: "No distance"};
  var ACTIONS = {correct: "Correction", dc_confirm: "DC confirmed", dc_dismiss: "DC dismissed",
                 dc_hand: "DC recorded", red_flag: "Red flag", red_flag_end: "Race ended under the red flag",
                 red_flag_question: "Red flag asked", red_flag_cover_down: "Red flag cover down",
                 restart_point: "Restart point", restart_order: "Restart order", restart_stint: "Restart stint",
                 restart_mode: "Restart mode", release: "Release", retire: "Retirement", estimate: "Estimate",
                 estimate_end: "Estimate ended", rejoin: "Rejoin mark", rejoin_used: "Rejoin used",
                 compound: "Tyre", restart_tyres: "Restart tyres", tyre_set: "Tyre set", fastest: "Fastest lap", change: "Driver change override",
                 early_exit: "Early box exit", early_exit_dismiss: "Early box exit dismissed",
                 session_doubt: "Possible new session", session_new: "New session confirmed", session_same: "Same session confirmed",
                 driver_name: "Driver name", recording_start: "Recording started", recording_stop: "Recording stopped",
                 new_event: "New event", finish: "Finish", final_lap: "Final lap", reset: "Race reset",
                 race_start_arm: "Race start", race_start_unlock: "Race start unlocked", settings: "Race settings",
                 go_time: "GO countdown set", go_start: "GO countdown started", go_given: "GO given",
                 go_out: "GO countdown ended", hud_message: "HUD message", live_timing: "Live timing",
                 disconnect: "Sender disconnected", reassign: "Sender moved", stint_laps: "Stint laps",
                 quali: "Qualifying time", quali_lap: "Qualifying lap", quali_advance: "Segment entrants confirmed",
                 quali_advance_clear: "Segment entrants withdrawn", driver_approve: "Driver approved",
                 driver_reject_pending: "Drivers rejected", safety_car: "Safety Car", flag: "Flag"};
  var EVENT_END = {release: "released", "relay restart": "ended by a relay restart", finish: "ended at the finish",
                   "new crash": "ended by a new crash", "race reset": "ended by a race reset"};

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function none(body, text, cols) {
    var td = el("td", "muted", text), tr = el("tr");
    td.colSpan = cols;
    tr.append(td);
    body.replaceChildren(tr);
  }
  function pad(n, w) { return String(n).padStart(w, "0"); }
  function clock(t) {
    return new Date(t * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"});
  }
  function day(t) {
    return new Date(t * 1000).toLocaleDateString([], {weekday: "short", year: "numeric", month: "short", day: "numeric"});
  }
  function span(s) {
    s = Math.max(0, Math.round(s));
    return Math.floor(s / 3600) + ":" + pad(Math.floor(s / 60) % 60, 2) + ":" + pad(s % 60, 2);
  }
  function secs(v) {
    return typeof v !== "number" ? "" :
      (v < 60 ? v.toFixed(1) : Math.floor(v / 60) + ":" + (v % 60).toFixed(1).padStart(4, "0"));
  }
  function lapTime(ms) {
    return Math.floor(ms / 60000) + ":" + pad(Math.floor(ms / 1000) % 60, 2) + "." + pad(ms % 1000, 3);
  }
  function zone(t) {
    var m = -new Date(t * 1000).getTimezoneOffset();
    return "UTC" + (m < 0 ? "-" : "+") + pad(Math.floor(Math.abs(m) / 60), 2) + ":" + pad(Math.abs(m) % 60, 2);
  }
  function text(v) { return v == null ? "" : String(v); }

  var data, S, races = [], scPhases = [], shown = -1;

  function raceOf(i) {
    for (var k = 0; k < races.length; k++) if (i >= races[k][0] && i <= races[k][1]) return k;
    return 0;
  }

  // Rows under one header per class once the sample holds two named classes.
  function groupRows(s) {
    var rows = s.rows || [], order = [], by = {};
    rows.forEach(function (e) {
      var c = e.class == null ? "" : String(e.class);
      if (!by[c]) { by[c] = []; order.push(c); }
      by[c].push(e);
    });
    if (order.filter(Boolean).length < 2) return [{rows: rows, grouped: false}];
    if (order.indexOf("") >= 0) order.push(order.splice(order.indexOf(""), 1)[0]);
    var meta = {};
    (s.classes || []).forEach(function (c) { if (c && typeof c.name === "string") meta[c.name] = c; });
    return order.map(function (c) {
      var m = meta[c] || {};
      return {name: c, lap: m.lap, laps: m.laps, grouped: true,
              rows: by[c].slice().sort(function (a, b) { return (a.class_pos || 0) - (b.class_pos || 0); })};
    });
  }

  function standingRow(e, grouped) {
    var tr = el("tr"), st = STATUS[e.status];
    var lapped = grouped ? e.class_lapped : e.lapped;
    var first = grouped ? e.class_pos <= 1 : e.pos <= 1;
    var gapS = grouped ? (typeof e.class_gap_time_s === "number" ? e.class_gap_time_s : e.class_gap_s) : e.gap_time_s;
    var lappedTime = grouped ? e.class_gap_time_s : e.gap_time_s;
    var gap = lapped ? "+" + lapped + " L" + (typeof lappedTime === "number" ? " · " + secs(lappedTime) : "")
                     : (first ? "" : secs(gapS));
    var classInterval = typeof e.class_interval_time_s === "number" ? e.class_interval_time_s : e.class_interval_s;
    var car = el("td");
    car.append(el("div", "", text(e.entry)), el("div", "muted", text(e.driver)));
    var status = el("td");
    if (st) status.append(el("span", "pill " + st[1], st[0]));
    else if (e.status && e.status !== "racing" && e.status !== "running") status.append(el("span", "pill", String(e.status)));
    if (e.finished) status.append(el("span", "pill ok", "Finished"));
    if (e.rejoin) status.append(el("span", "pill amb", "Rejoin"));
    if (e.position_mismatch) status.append(el("span", "pill amb", "GT7 P" + e.gt7_position));
    tr.append(el("td", "num", text(grouped ? e.class_pos : e.pos)), car,
              el("td", "num", text(e.laps)), el("td", "num", gap),
              el("td", "num", first ? "" : secs(grouped ? classInterval : e.interval_time_s)), status,
              el("td", "num", text(e.pit_stops)),
              el("td", "num", e.correction_m ? (e.correction_m > 0 ? "+" : "") + e.correction_m + " m" : ""),
              el("td", "mono", text(e.compound)), el("td", "mono", text(e.tyre_sets)));
    return tr;
  }

  function show(i) {
    if (i < 0 || i >= S.n) return;
    shown = i;
    $("slider").value = String(i);
    var s = S.at(i), k = raceOf(i);
    $("clock").textContent = clock(s.t);
    $("elapsed").textContent = (races.length > 1 ? "Race " + (k + 1) + ", " : "") +
      span(s.t - S.t[races[k][0]]) + " elapsed";
    $("state").textContent = STATES[s.state] || "";
    $("red").hidden = !s.red_flag;
    $("sc").hidden = !s.safety_car;
    $("sc").textContent = s.safety_car === "vsc" ? "Virtual Safety Car" : "Safety Car";
    var rows = [];
    groupRows(s).forEach(function (g) {
      if (g.grouped) {
        var th = el("th", "", g.name || "Unclassed"), tr = el("tr", "cls");
        th.colSpan = 9;
        if (g.lap != null) th.append(el("span", "muted", "  Lap " + g.lap + (g.laps != null ? " of " + g.laps : "")));
        tr.append(th);
        rows.push(tr);
      }
      g.rows.forEach(function (e) { rows.push(standingRow(e, g.grouped)); });
    });
    if (!rows.length) return none($("rows"), "No cars in this sample.", 9);
    $("rows").replaceChildren.apply($("rows"), rows);
  }
  function showTime(t) {
    show(S.nearest(t));
    $("h-standings").scrollIntoView();
  }

  function eventText(ev) {
    var what;
    if (ev.kind === "red_flag") {
      what = "Red flag" + (ev.crash != null ? ", crash " + ev.crash : "");
      if (ev.repeats) what += ", restarted " + ev.repeats + (ev.repeats === 1 ? " time" : " times");
      if (ev.released_at != null) what += ", " + (EVENT_END[ev.ended_by] || "ended") + " at " + clock(ev.released_at);
      return what;
    }
    what = {suspected: "Suspected DC", dropout: "Dropout", confirmed: "DC", dismissed: "Not a DC"}[ev.state] || text(ev.state);
    if (ev.hand) what += " recorded by Race Control";
    if (ev.dropout_s != null) what += ", data back after " + secs(ev.dropout_s) + " s";
    if (ev.reset_at != null) what += ", race reset";
    return what;
  }
  function decisionText(ev) {
    if (ev.kind === "red_flag") return "";
    var verb = {confirmed: "Confirmed", dismissed: "Dismissed"}[ev.state] || "Decided", parts = [];
    if (ev.decided_by) parts.push(verb + " by " + ev.decided_by + (ev.decided_at != null ? " at " + clock(ev.decided_at) : ""));
    if (ev.withdrawn_by) parts.push("withdrawn by " + ev.withdrawn_by + (ev.withdrawn_at != null ? " at " + clock(ev.withdrawn_at) : ""));
    if (!parts.length && (ev.state === "suspected" || ev.state === "dropout")) parts.push("Not decided");
    return parts.join(", ");
  }
  function renderEvents() {
    function at(ev) { return typeof ev.last_packet === "number" ? ev.last_packet : ev.opened; }
    var list = (data.events || []).slice().sort(function (a, b) { return at(a) - at(b); });
    var rows = list.map(function (ev) {
      var tr = el("tr"), car = el("td"), go = el("td");
      if (ev.kind !== "red_flag") car.append(el("div", "", text(ev.entry)), el("div", "muted", text(ev.driver)));
      if (S.n && typeof at(ev) === "number") {
        var b = el("button", "", "Show standings");
        b.type = "button";
        b.addEventListener("click", function () { showTime(at(ev) - 10); });
        go.append(b);
      }
      tr.append(el("td", "mono", typeof at(ev) === "number" ? clock(at(ev)) : ""), car, el("td", "", eventText(ev)),
                el("td", "", decisionText(ev)), go);
      return tr;
    });
    if (!rows.length) return none($("events"), "None recorded.", 5);
    $("events").replaceChildren.apply($("events"), rows);
  }

  var MOMENT_NAMES = {start: "Race start", final_lap: "Final lap", red_flag: "Red flag", dc: "DC",
                      sc: "Safety Car out", sc_in: "Safety Car in"};
  var VSC_NAMES = {sc: "Virtual Safety Car out", sc_in: "Virtual Safety Car in"};
  function momentText(m) {
    if (m.kind === "pit") return "Pit stop " + m.stop + (m.compound ? ", " + m.compound : "");
    if (m.kind === "dc" || m.kind === "red_flag") return eventText(m.ev);
    return (m.sc === "vsc" && VSC_NAMES[m.kind]) || MOMENT_NAMES[m.kind] || m.kind;
  }
  function renderMoments() {
    var all = S.n ? S.moments(data.events) : [], ticks = $("ticks"), span = Math.max(1, S.n - 1);
    ticks.replaceChildren.apply(ticks, all.map(function (m) {
      var tick = el("span", "tick " + m.kind);
      tick.style.left = (100 * S.nearest(m.t) / span) + "%";
      tick.title = clock(m.t) + " " + momentText(m) + (m.entry ? ", " + m.entry : "");
      return tick;
    }));
    function list() {
      var kind = $("moment-kind").value;
      var rows = all.filter(function (m) { return !kind || m.kind === kind || (kind === "sc" && m.kind === "sc_in"); }).map(function (m) {
        var tr = el("tr"), go = el("td"), b = el("button", "", "Show");
        b.type = "button";
        b.addEventListener("click", function () { showTime(m.t); });
        go.append(b);
        tr.append(el("td", "mono", clock(m.t)), el("td", "", momentText(m)), el("td", "", text(m.entry)), go);
        return tr;
      });
      if (!rows.length) return none($("moments"), "None recorded.", 4);
      $("moments").replaceChildren.apply($("moments"), rows);
    }
    $("moment-kind").addEventListener("change", list);
    list();
  }

  function lapTable(entry, laps, best) {
    var table = el("table"), thead = el("thead"), head = el("tr"), body = el("tbody"), prevLap = null;
    ["Lap", "Time", "Driver", "Tyre", "Pit"].forEach(function (h, i) { head.append(el("th", i < 2 ? "num" : "", h)); });
    thead.append(head);
    laps.forEach(function (l) {
      if (typeof l.lap === "number" && typeof prevLap === "number" && l.lap > prevLap + 1) {
        var gap = el("tr", "gap"), td = el("td", "", (l.lap - prevLap === 2 ? "Lap " + (prevLap + 1) :
          "Laps " + (prevLap + 1) + " to " + (l.lap - 1)) + " not timed");
        td.colSpan = 5;
        gap.append(td);
        body.append(gap);
      }
      if (typeof l.lap === "number") prevLap = l.lap;
      var start = S.carAt(entry, l.t - l.ms / 1000), end = S.carAt(entry, l.t);
      var pit = !!(start && end && typeof start.pit_stops === "number" && typeof end.pit_stops === "number" &&
                   end.pit_stops > start.pit_stops);
      var tr = el("tr", l.valid === true && l.ms === best ? "best" : l.valid === false ? "invalid" : "");
      var time = el("td", "num", lapTime(l.ms));
      if (l.valid === false) time.prepend(el("span", "pill bad", "invalid"));
      var under = ReviewCore.underSc(scPhases, l.t - l.ms / 1000, l.t);
      if (under) time.prepend(el("span", "pill sc", under));
      tr.append(el("td", "num", text(l.lap)), time, el("td", "", text(l.driver)),
                el("td", "mono", text(start && start.compound)), el("td", "", pit ? "Pit stop" : ""));
      body.append(tr);
    });
    table.append(thead, body);
    return table;
  }
  function renderLaps() {
    var box = $("laps");
    if (!Array.isArray(data.laps)) {
      box.append(el("p", "muted", "This recording was made before lap times were recorded."));
      return;
    }
    if (!data.laps.length) { box.append(el("p", "muted", "No timed laps in this recording.")); return; }
    var starts = races.map(function (r) { return S.t[r[0]]; });
    var byRace = (starts.length ? starts : [0]).map(function () { return {}; });
    data.laps.forEach(function (lap) {
      var k = 0;
      for (var j = 1; j < starts.length; j++) if (lap.t >= starts[j]) k = j;
      var e = String(lap.entry);
      (byRace[k][e] = byRace[k][e] || []).push(lap);
    });
    byRace.forEach(function (cars, k) {
      var entries = Object.keys(cars), place = {};
      if (!entries.length) return;
      if (byRace.length > 1) box.append(el("h3", "", "Race " + (k + 1)));
      (races[k] ? S.at(races[k][1]).rows || [] : []).forEach(function (r, i) { place[String(r.entry)] = i; });
      entries.sort(function (a, b) { return (a in place ? place[a] : 1e9) - (b in place ? place[b] : 1e9) || (a < b ? -1 : 1); });
      entries.forEach(function (entry) {
        var laps = cars[entry].slice().sort(function (a, b) { return a.t - b.t; }), drivers = [];
        var best = ReviewCore.bestLap(laps);
        laps.forEach(function (l) { if (l.driver != null && drivers.indexOf(String(l.driver)) < 0) drivers.push(String(l.driver)); });
        var det = el("details"), sum = el("summary");
        sum.append(el("b", "", entry), document.createTextNode("  " + drivers.join(", ") + "  ·  " + laps.length +
          (laps.length === 1 ? " timed lap" : " timed laps") + (best === null ? "" : "  ·  best " + lapTime(best))));
        det.append(sum, lapTable(entry, laps, best));
        box.append(det);
      });
    });
  }

  function ownLaps(sessions) {
    sessions.forEach(function (s) {
      var det = el("details"), sum = el("summary"), table = el("table"), head = el("tr"), body = el("tbody");
      var bits = [text(s.track), text(s.car), s.laps.length + (s.laps.length === 1 ? " lap" : " laps")];
      if (typeof s.best_ms === "number") bits.push("best " + lapTime(s.best_ms));
      if (s.pit_stops) bits.push(s.pit_stops + (s.pit_stops === 1 ? " pit stop" : " pit stops"));
      if (typeof s.started === "number") bits.push("from " + clock(s.started));
      sum.append(el("b", "", "Session " + text(s.session)), document.createTextNode("  " + bits.filter(Boolean).join("  ·  ")));
      ["Lap", "Time", "Position", "Pit", "Note"].forEach(function (h, i) { head.append(el("th", i < 3 ? "num" : "", h)); });
      s.laps.forEach(function (l) {
        var tr = el("tr", l.counted && l.time_ms === s.best_ms ? "best" : l.counted ? "" : "invalid");
        var pos = typeof l.position !== "number" ? "" : l.position + (typeof l.cars === "number" ? " / " + l.cars : "");
        tr.append(el("td", "num", text(l.lap)), el("td", "num", typeof l.time_ms === "number" ? lapTime(l.time_ms) : ""),
                  el("td", "num", pos), el("td", "", l.pit ? "Pit stop" : ""),
                  el("td", "", l.counted ? "" : l.reason || "left out of the pace figures"));
        body.append(tr);
      });
      var thead = el("thead");
      thead.append(head);
      table.append(thead, body);
      det.open = true;
      det.append(sum, table);
      $("own-laps").append(det);
    });
  }
  function renderEvent() {
    var start = data.event.start, own = Array.isArray(data.own_laps) ? data.own_laps : [];
    var about = [];
    if (data.league && data.title) about.push(String(data.league));
    about.push(day(start) + ", event started " + clock(start));
    about.push("times in your local time, " + zone(start));
    about.push("no race recording");
    $("about").textContent = about.join("  ·  ");
    $("provisional").hidden = true;
    document.querySelectorAll("section.race").forEach(function (n) { n.hidden = true; });
    $("norace").hidden = false;
    if (own.length) {
      ownLaps(own);
      $("own").hidden = false;
    }
    renderLog();
    $("status").hidden = true;
    $("content").hidden = false;
  }

  function detailText(rec) {
    return Object.keys(rec).filter(function (k) { return k !== "ts" && k !== "who" && k !== "action"; })
      .map(function (k) {
        var v = rec[k];
        if (k === "time" && typeof v === "number") v = clock(v);
        if (typeof v === "boolean") v = v ? "yes" : "no";
        return k.replace(/_/g, " ") + " " + (v !== null && typeof v === "object" ? JSON.stringify(v) : String(v));
      }).join("  ·  ");
  }
  function renderLog() {
    var rows = (data.audit || []).slice().sort(function (a, b) { return a.ts - b.ts; }).map(function (rec) {
      var tr = el("tr");
      tr.append(el("td", "mono", clock(rec.ts)), el("td", "", text(rec.who)),
                el("td", "", ACTIONS[rec.action] || text(rec.action)), el("td", "", detailText(rec)));
      tr.dataset.text = tr.textContent.toLowerCase();
      return tr;
    });
    if (!rows.length) {
      $("filter").hidden = true;
      return none($("log"), "No decisions or corrections.", 4);
    }
    $("log").replaceChildren.apply($("log"), rows);
    function filter() {
      var q = $("filter").value.trim().toLowerCase(), seen = 0;
      rows.forEach(function (tr) { tr.hidden = !!q && tr.dataset.text.indexOf(q) < 0; if (!tr.hidden) seen++; });
      $("logcount").textContent = q ? seen + " of " + rows.length : rows.length + (rows.length === 1 ? " line" : " lines");
    }
    $("filter").addEventListener("input", filter);
    filter();
  }

  function renderRaces() {
    if (races.length < 2) return;
    races.forEach(function (r, k) {
      var b = el("button", "", "Race " + (k + 1) + ", " + clock(S.t[r[0]]) + " to " + clock(S.t[r[1]]));
      b.type = "button";
      b.addEventListener("click", function () { show(r[1]); });
      $("races").append(b);
    });
  }

  async function start() {
    if (typeof DecompressionStream === "undefined") {
      $("status").textContent = "This browser cannot open the file. Use a current Chrome, Edge, Firefox or Safari.";
      $("status").className = "err";
      return;
    }
    try {
      data = await ReviewCore.unpack($("data").textContent);
      S = new ReviewCore.Samples(data.samples, data.race_starts);
    } catch (e) {
      $("status").textContent = "The file is damaged and cannot be read.";
      $("status").className = "err";
      return;
    }
    if (data.event) return renderEvent();
    races = S.races();
    scPhases = S.scPhases();
    var about = [];
    if (data.league && data.title) about.push(String(data.league));
    if (S.n) about.push(day(S.t[0]) + ", " + clock(S.t[0]) + " to " + clock(S.t[S.n - 1]));
    about.push("times in your local time" + (S.n ? ", " + zone(S.t[0]) : ""));
    about.push("recording " + data.recording);
    $("about").textContent = about.join("  ·  ");
    var slider = $("slider");
    slider.max = String(Math.max(0, S.n - 1));
    slider.disabled = $("back").disabled = $("fwd").disabled = !S.n;
    slider.addEventListener("input", function () { show(parseInt(slider.value, 10)); });
    $("back").addEventListener("click", function () { show(Math.max(0, shown - 1)); });
    $("fwd").addEventListener("click", function () { show(Math.min(S.n - 1, shown + 1)); });
    renderRaces();
    if (S.n) show(S.n - 1);
    else none($("rows"), "No standings were recorded.", 9);
    renderMoments();
    renderEvents();
    renderLaps();
    renderLog();
    $("status").hidden = true;
    $("content").hidden = false;
  }
  start();
})();
</script>
</body>
</html>
"""
