#!/usr/bin/env python3
"""Race Engineer desk: the reference precedence (shared source, personal pick, shared
pin, best lap), the live values from the shared dashboard engine, the steering readout and the
input-trace markup. The JS checks run under node when it is installed (skipped otherwise).
Run: python3 tests/test_engineer_live_trend.py"""
import os
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "src", "console", "race-engineer.html")
WIDGETS = os.path.join(os.path.dirname(HERE), "src", "ui", "telemetry-widgets.js")


def _html():
    with open(PAGE, encoding="utf-8") as fh:
        return fh.read()


def _func_src(html, name):
    """A top-level function: its line plus the indented continuation lines."""
    i = html.index(f"\nfunction {name}(") + 1
    lines = html[i:].split("\n")
    out = [lines[0]]
    for line in lines[1:]:
        if not line.startswith(" "):
            if line.startswith("}"):             # a closing brace on its own line
                out.append(line)
            break
        out.append(line)
    return "\n".join(out)


def _const_src(html, name):
    i = html.index(f"\nconst {name}=") + 1
    return html[i:html.index("\n", i)]


def _run_js(src):
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    return subprocess.run([node, "-"], input="const GUEST = null;\n" + src, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True, timeout=30).stdout


_HARNESS = r"""
let now = 0;
const performance = {now: () => now};
const mk = () => ({textContent: '', className: '', attrs: {}, checked: false, dataset: {}, classes: new Set(),
  setAttribute(k, v) { this.attrs[k] = v; },
  replaceChildren(...c) { this.children = c; this.textContent = c.map(x => typeof x === 'string' ? x : x.textContent).join(''); },
  get classList() { const c = this.classes; return {add: n => c.add(n), remove: n => c.delete(n), toggle: (n, on) => on ? c.add(n) : c.delete(n)}; }});
const els = {}; const $ = id => els[id] || (els[id] = mk());
const document = {querySelectorAll: () => [], createElement: mk};
const window = {devicePixelRatio: 1};
const options = () => {}, carLabel = r => String(r.car_id), referenceLabel = r => 'ref';
const NA = 'N/A';
const num = (v, d = 1) => typeof v === 'number' && Number.isFinite(v) ? v.toFixed(d) : NA;
const state = {follow: true, snapshot: null, laps: [], sessions: [], refs: [], refLaps: [],
  refSource: '', a: '', b: '', session: '', rejected: new Set(), newLaps: 0,
  pick: null, aKind: '', historyRevision: 1};
const lap = (n, time, eligible = true) => ({id: 'L' + n, session_id: 'S', lap: n, state: 'confirmed',
  time_s: time, comparison_eligible: eligible, car_id: 1, track_id: 'T'});
const live = n => ({id: 'L' + n, session_id: 'S', lap: n, state: 'provisional',
  provisional_comparison_eligible: true, car_id: 1, track_id: 'T'});
"""


def t_lap_clocks_use_minutes_and_round_across_boundaries():
    h = _html()
    src = _instruments_src(h) + "\n" + _func_src(h, "lapLabel")
    out = _run_js(_HARNESS + src + """
instruments({current: {lap: 2}, dash: {lap_clock_s: 125.678, best_s: 62.345}, theoretical_s: 59.9996});
console.log(['lap-time', 'best', 'theory'].map(id => $(id).textContent).join('|'));
console.log(lapLabel(lap(2, 62.345)));
console.log([0, .004, 3599.9996, null, NaN, Infinity, -1].map(lapTime).join('|'));
""")
    if out is not None:
        assert out.splitlines() == [
            '2:05.678|1:02.345|1:00.000', 'Lap 2 · 1:02.345',
            '0:00.000|0:00.004|60:00.000|N/A|N/A|N/A|N/A']


def _reference_src(h):
    return "\n".join(_func_src(h, n) for n in ("lapTime", "lapLabel", "sameCohort", "comparable",
                                              "usableRefs", "selections", "pinnableA", "pinControls"))


def _instruments_src(h):
    """instruments() with the shared widgets it formats with."""
    with open(WIDGETS, encoding="utf-8") as fh:
        widgets = fh.read()
    return widgets + "\n" + "\n".join(_func_src(h, n) for n in ("lapTime", "referenceText", "instruments"))


def t_reference_prefers_source_pick_pin_then_best():
    h = _html()
    out = _run_js(_HARNESS + _reference_src(h) + """
const seen = [], show = () => { selections(); seen.push(state.a + '/' + state.aKind); };
state.laps = [lap(3, 90), lap(4, 92)]; state.snapshot = {current: live(5), pin: null, pin_revision: 0}; show();
state.pick = {id: 'L4', best: 'L3', pinRev: 0}; show();                        // personal pick
state.laps.push(lap(5, 95)); state.snapshot = {current: live(6), pin: null, pin_revision: 0}; show();
state.laps.push(lap(6, 88)); state.snapshot = {current: live(7), pin: null, pin_revision: 0}; show();  // new best drops the pick
const pin = {lap_id: 'L4', session_id: 'S', lap: 4};
state.snapshot = {current: live(7), pin, pin_revision: 1}; show();
state.laps.push(lap(7, 85)); state.snapshot = {current: live(8), pin, pin_revision: 1}; show();     // a pin outlasts a new best
state.pick = {id: 'L5', best: 'L7', pinRev: 1}; show();
state.snapshot = {current: live(8), pin: null, pin_revision: 2}; show();                          // a pin change drops the pick
state.follow = false; state.session = 'S0'; state.b = 'S0L1';
state.laps.push({...lap(1, 80), id: 'S0L1', session_id: 'S0'}, {...lap(2, 79), id: 'S0L2', session_id: 'S0'});
state.pick = {id: 'L5', best: 'L7', pinRev: 2}; show();                                        // a pick from another session
state.refSource = 'R'; state.a = 'r:x'; state.laps.push({...lap(3, 70), id: 'S0L3', session_id: 'S0'}); show();
console.log(seen.join('|'));
state.refSource = ''; state.follow = true; state.pick = null; state.laps = [lap(3, 90), lap(4, 92)];
state.snapshot = {current: live(5), pin: {lap_id: 'L2', session_id: 'S', lap: 2, by: 'Alex'}, pin_revision: 3};
selections(); console.log(state.a + '/' + state.aKind + '|' + $('pin-note').textContent);""")
    if out is not None:
        lines = out.splitlines()
        assert lines[0] == ("L3/best|L4/pick|L4/pick|L6/best|L4/pinned|L4/pinned|L5/pick|L7/best|"
                            "S0L2/best|r:x/source"), out
        assert lines[1] == "L2/pinned|Pinned lap detail no longer kept", out   # case gone


def t_old_snapshot_without_pin_keys_reads_as_no_pin():
    h = _html()
    out = _run_js(_HARNESS + _reference_src(h) + """
state.laps = [lap(3, 90), lap(4, 92)]; state.snapshot = {current: live(5)}; selections();
const before = state.a + '/' + state.aKind;
state.pick = {id: 'L4', best: 'L3', pinRev: 0}; selections();
console.log(before + '|' + state.a + '/' + state.aKind);""")
    if out is not None:
        assert out.strip() == "L3/best|L4/pick", out


def t_pin_controls_follow_the_pin_and_the_eligible_reference():
    h = _html()
    out = _run_js(_HARNESS + _reference_src(h) + """
const seen = [], show = () => { selections(); const b = $('pin-toggle');
  seen.push(b.textContent + '/' + (b.disabled ? 'off' : 'on') + '/' + $('pin-note').textContent); };
const ready = (n, t) => ({...lap(n, t), detail_state: 'ready'});
state.laps = [ready(3, 90), ready(4, 92)]; state.snapshot = {session_id: 'S', current: live(5), pin: null, pin_revision: 0}; show();
state.snapshot = {...state.snapshot, pin: {lap_id: 'L3', session_id: 'S', lap: 3, by: 'Alex'}, pin_revision: 1}; show();
state.laps[0].detail_state = 'evicted'; show();
state.snapshot = {session_id: 'S', current: live(5), pin: null, pin_revision: 2}; state.pinFail = 2; show();
state.pinFail = null; state.laps = [ready(3, 90)]; state.snapshot = {...state.snapshot, current: live(1)};
state.laps[0].comparison_eligible = false; show();                                         // no eligible A
state.laps = [ready(3, 90), ready(4, 92)]; state.snapshot = {session_id: 'S', current: live(5),
  pin: {lap_id: 'L3', session_id: 'S', lap: 3, by: 'Alex'}, pin_revision: 3};
state.pick = {id: 'L4', best: 'L3', pinRev: 3}; show();                     // a pick other than the pin re-pins directly
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == ("Pin lap A/on/|Unpin lap 3/on/Pinned by Alex · Lap 3|"
                               "Unpin lap 3/on/Pinned lap detail no longer kept|"
                               "Pin lap A/on/Pin could not be saved|Pin lap A/off/|"
                               "Pin lap A/on/Pinned by Alex · Lap 3"), out


def t_lap_a_choice_and_pin_button_send_the_shown_reference():
    h = _html()
    src = _reference_src(h) + "\n" + _func_src(h, "pickA") + "\n" + "async " + _func_src(
        h.replace("\nasync function togglePin(", "\nfunction togglePin("), "togglePin")
    out = _run_js(_HARNESS + "let changes = 0; const changed = () => changes++; let ticks = 0; const tick = () => ticks++;\n"
                  + "class AccessLost extends Error {}\nconst sent = []; let fail = false;\n"
                  + "const request = async (route, q, method, body) => { sent.push(method + ' ' + route + ' ' + JSON.stringify(body)); if (fail) throw new Error('409'); return {ok: true}; };\n"
                  + src + """
(async () => {
  const seen = [];
  state.laps = [lap(3, 90), lap(4, 92)]; state.snapshot = {session_id: 'S', current: live(5), pin: null, pin_revision: 4};
  selections();
  $('lap-a').value = 'L4'; pickA(); seen.push(JSON.stringify(state.pick) + '/' + changes);
  $('lap-a').value = ''; pickA(); seen.push(String(state.pick));
  state.pick = null; selections(); await togglePin();                           // no pin: pin the best A
  state.snapshot = {...state.snapshot, pin: {lap_id: 'L3', session_id: 'S', lap: 3, by: 'Alex'}, pin_revision: 5};
  state.pick = {id: 'L4', best: 'L3', pinRev: 5}; selections(); await togglePin();   // re-pin your pick
  state.pick = null; selections(); await togglePin();                           // A is the pin: unpin
  fail = true; await togglePin(); seen.push(String(state.pinFail) + '/' + ticks);
  console.log(seen.join('|')); console.log(sent.join('|'));
})();""")
    if out is not None:
        first, second = out.splitlines()
        assert first == '{"id":"L4","best":"L3","pinRev":4}/1|null|5/3', out
        assert second == ('POST /race-engineer/pin {"lap_id":"L3"}|POST /race-engineer/pin {"lap_id":"L4"}|'
                          'POST /race-engineer/pin {"lap_id":null}|POST /race-engineer/pin {"lap_id":null}'), out


def t_live_best_follows_the_server_best_lap():
    h = _html()
    out = _run_js(_HARNESS + _reference_src(h) + """
const seen = [];
state.laps = [lap(3, 90), lap(4, 92)];
state.snapshot = {session_id: 'S', current: live(5), best_id: 'L4', pin: null, pin_revision: 0};
selections(); seen.push(state.a + '/' + state.aKind);                // the server's compatible best, not the raw fastest
state.snapshot = {...state.snapshot, best_id: 'gone'}; selections(); seen.push(state.a);     // unknown id: fastest usable
state.snapshot = {...state.snapshot, best_id: 'L4'}; state.follow = false; state.b = 'L4'; selections();
seen.push(state.a);                                                   // B is not the live lap: fastest of B's pool
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == "L4/best|L3|L3", out


def t_live_delta_predicted_and_trend_are_the_shared_engines():
    h = _html()
    assert "live=await request('/race-engineer/compare'" not in h and "showDelta" not in h, \
        "the headline delta comes from the shared engine, not a lap comparison"
    assert "request('/race-engineer/snapshot',chosenRef())" in h, "the desk sends its chosen Lap A"
    out = _run_js(_HARNESS + _instruments_src(h) + """
const seen = [], show = d => { instruments({dash: d}); const e = $('delta');
  seen.push([e.textContent, [...e.classes].join(' ') || '-', $('delta-trend').textContent || '-', $('predicted').textContent,
             $('delta-note').textContent].join(' / ')); };
show({delta_s: 1.234, delta_trend: 'up', predicted_s: 91.234, ref_s: 90});
show({delta_s: -0.004, delta_trend: 'down', predicted_s: 89.996, ref_s: 90});
show({delta_s: -0.006, delta_trend: 'flat', predicted_s: 89.994, ref_s: 90});
show({delta_s: null, delta_trend: 'up', predicted_s: null, ref_s: null});
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == (
            "+1.23 / loss / ▲ / 1:31.234 / Against the fastest clean lap · 1:30.000|"
            "0.00 / - / ▼ / 1:29.996 / Against the fastest clean lap · 1:30.000|"
            "-0.01 / gain / - / 1:29.994 / Against the fastest clean lap · 1:30.000|"
            "N/A / - / - / N/A / Against the fastest clean lap"), out


def t_a_chosen_lap_a_drives_the_live_delta_with_its_label():
    h = _html()
    out = _run_js(_HARNESS + _instruments_src(h) + "\n" + _func_src(h, "chosenRef") + """
const seen = [];
state.laps = [lap(17, 90)]; state.a = 'L17';
for (const k of ['best', 'pinned', 'pick', 'source', '']) { state.aKind = k; seen.push(JSON.stringify(chosenRef())); }
state.snapshot = {pin: {lap_id: 'L17', lap: 17}};
instruments({dash: {delta_s: .5, ref_id: 'L17', ref_s: 90}}); seen.push($('delta-note').textContent);
state.snapshot = {pin: null}; state.a = 'L3';            // the desk moved on; the echo still names L17
instruments({dash: {delta_s: .5, ref_id: 'L17', ref_s: 90}}); seen.push($('delta-note').textContent);
state.refLaps = [{...lap(4, 88), id: 'r:x:1:4', session_id: 'r:x:1'}];
instruments({dash: {delta_s: .5, ref_id: 'r:x:1:4', ref_s: 88}}); seen.push($('delta-note').textContent);
instruments({dash: {delta_s: .5, ref_s: 89}}); seen.push($('delta-note').textContent);
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == ('{}|{"ref":"L17"}|{"ref":"L17"}|{"ref":"L17"}|{}|'
                               'Against pinned · Lap 17 · 1:30.000|Against your pick · Lap 17 · 1:30.000|'
                               'Against ref · Lap 4 · 1:28.000|Against the fastest clean lap · 1:29.000'), \
            "only a chosen A is sent, the label names the lap the relay echoed: " + out


def t_pin_note_waits_for_the_first_history():
    h = _html()
    out = _run_js(_HARNESS + _reference_src(h) + """
state.historyRevision = null; state.snapshot = {current: live(5), pin: {lap_id: 'L3', session_id: 'S', lap: 3, by: 'Alex'}, pin_revision: 1};
selections(); console.log(state.a + '/' + state.aKind + '|' + $('pin-note').textContent + '|');""")
    if out is not None:
        assert out.strip() == "L3/pinned||", out


def t_incompatible_pinned_reference_is_kept_not_rejected():
    h = _html()
    src = _func_src(h.replace("\nasync function selection(", "\nfunction selection("), "selection")
    out = _run_js(_HARNESS + _func_src(h, "comparable") + "\n" + """
const notices = []; const say = t => notices.push(t); const recognising = () => false; const render = () => {};
const referenceOutline = async () => null;
const clearPlots = () => {};
const B = {...live(5), id: 'L5'}, A = lap(3, 90);
let request = async (route, q) => route === '/race-engineer/compare'
  ? {state: 'ready', compatible: false, a: A, b: B, delta: []} : {state: 'ready', lap: route === '/race-engineer/lap' && q.id === 'L5' ? B : A};
""" + "async " + src + """
(async () => {
  state.laps = [A]; state.session = 'S'; state.b = 'L5'; state.a = 'L3'; state.aKind = 'pinned';
  await selection();
  const pinned = [state.a, state.rejected.size, notices.length, state.pair?.compatible].join('/');
  state.aKind = 'best'; state.pair = null; await selection();
  console.log(pinned + '|' + [state.a || '-', state.rejected.size, notices.length].join('/'));
})();""")
    if out is not None:
        assert out.strip() == "L3/0/0/false|-/1/1", out


def t_render_drops_a_pair_for_another_reference():
    h = _html()
    src = "\n".join(_func_src(h, n) for n in ("lapTime", "comparable", "render"))
    out = _run_js(_HARNESS + """
const signed = (v, d = 3) => (Number.isFinite(v) && v > 0 ? '+' : '') + num(v, d);
const clearPlots = () => {}, graph = () => {}, renderMarker = () => {}, renderSections = () => {};
const miniRows = () => [], fullSectors = () => ({}), readableContext = () => '', cellValue = () => {};
for (const id of ['sectors']) els[id] = {tBodies: [{insertRow() {}}]};
els.notes = {replaceChildren() {}, append() {}};
""" + src + """
const B = {...live(5), trace: [{d: 400}]}, pair = {compatible: true, a: {...lap(3, 90)}, b: B, delta: [{d: 400, delta: 0.5}]};
state.snapshot = {current: live(5)}; state.laps = [lap(3, 90), lap(4, 88)]; state.detail = B;
$('delta').textContent = '+0.12';
state.pair = pair; state.a = 'L3'; state.aKind = 'best'; render();
const kept = state.pair === pair;
state.pair = pair; state.a = 'L4'; render();
console.log([kept, state.pair === null, $('delta').textContent].join('|'));""")
    if out is not None:
        assert out.strip() == "true|true|+0.12", "a pair for another A is dropped, the live delta stays: " + out


def t_steering_reads_degrees_with_direction():
    h = _html()
    out = _run_js(_HARNESS + _instruments_src(h) + """
const seen = [];
for (const steer_rad of [0.2, -0.2, 0.001, null]) {
  instruments({instruments: {steer_rad}}); seen.push($('steer').textContent); }
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == "11° L|11° R|0°|N/A", out


def t_fuel_use_and_what_is_left_are_the_shared_engines():
    h = _html()
    assert 'id="fuel-avg"' in h and h.index('id="instruments"') < h.index('id="fuel-avg"') < h.index('id="input-trace"')
    out = _run_js(_HARNESS + _instruments_src(h) + """
const seen = [];
for (const fuel of [{level: 85.71, per_lap: 3.0612, laps_left: 27.99, time_left_s: 2519.6},
                    {level: 85.71, per_lap: 3.0612, laps_left: 27.99, time_left_s: null},
                    {level: 40, per_lap: null, laps_left: null, time_left_s: null},
                    {level: 100, per_lap: 1, laps_left: 100, time_left_s: 9000}, {}]) {
  instruments({dash: {fuel}});
  seen.push([$('fuel').textContent, $('fuel-avg').textContent, $('fuel-avg-note').textContent, $('fuel-time-note').textContent].join('/')); }
console.log(seen.join('|'));""")
    if out is not None:
        assert out.strip() == ("85.7/3.06/≈ 28.0 laps left/≈ 42:00 time left|85.7/3.06/≈ 28.0 laps left/N/A|"
                               "40.0/N/A/No lap with fuel use/N/A|100.0/1.00/≈ 100.0 laps left/≈ 2:30:00 time left|"
                               "N/A/N/A/No lap with fuel use/N/A"), out


def t_a_missing_gt7_best_reads_na_and_only_theory_names_the_empty_pool():
    h = _html()
    out = _run_js(_HARNESS + _instruments_src(h) + """
state.laps = [];
instruments({current: {lap: 2, session_id: 'S'}, dash: {best_s: null}, theoretical_s: null});
console.log($('best').textContent + '|' + $('theory').textContent);""")
    if out is not None:
        assert out.strip() == "N/A|No eligible lap", "GT7's best has no eligibility: " + out


def t_instruments_and_tyres_use_the_shared_formats():
    h = _html()
    out = _run_js(_HARNESS + _instruments_src(h) + """
instruments({dash: {speed_mps: 50.1, gear: 0, rpm: 6999.5, throttle: 1.2, brake: 0.004, tyre_now: [69.6, 95.3, 85.4, null],
                    tyre_bands: [70, 85, 95]}});
const front = $('tyres-front').children, rear = $('tyres-rear').children;
console.log(['speed', 'gear', 'rpm', 'throttle', 'brake', 'tyres-front', 'tyres-rear'].map(id => $(id).textContent).join('|'));
console.log([front[0].dataset.band, front[2].dataset.band, rear[0].dataset.band, rear[2].dataset.band || '-'].join('|'));
instruments({}); console.log(['speed', 'gear', 'tyres-front'].map(id => $(id).textContent).join('|'));""")
    if out is not None:
        assert out.splitlines() == ["180|N|7000|100|0|70 / 95|85 / N/A", "optimal|hot|optimal|-", "N/A|N/A|N/A"], out


def t_shift_points_compare_the_lap_in_progress_with_the_vehicle_reference():
    h = _html()
    assert h.index('id="input-trace"') < h.index('id="shift-table"') < h.index('id="live-side"')
    harness = _HARNESS + """
const rowsOut = []; const table = {tBodies: [{replaceChildren() { rowsOut.length = 0; },
  insertRow() { const r = []; rowsOut.push(r); return {insertCell() { const c = {textContent: '', className: ''}; r.push(c); return c; }}; }}]};
els['shift-table'] = table;
const signed = (v, d = 3) => (Number.isFinite(v) && v > 0 ? '+' : '') + num(v, d);
"""
    out = _run_js(harness + _func_src(h, "renderShifts") + """
const show = () => rowsOut.map(r => r.map(c => c.textContent).join(',')).join(' / ') + ' | ' + $('shift-note').textContent;
renderShifts({shifts: {car_id: 1, lap: 3, reference: {kind: 'external', ratio_source: 'decoded transmission', warnings: [],
  targets: [{gear: 1, rpm: 6800.4}, {gear: 2, rpm: 7012}, {gear: 3, rpm: null}]},
  upshifts: [{from_gear: 2, to_gear: 3, pre_cut_rpm: 6950, deviation_rpm: -62, phase_status: 'measured'},
             {from_gear: 1, to_gear: 2, pre_cut_rpm: null, deviation_rpm: null, phase_status: 'ambiguous/missing'},
             {from_gear: 2, to_gear: 3, pre_cut_rpm: 7100, deviation_rpm: 88, phase_status: 'measured'}]}});
console.log(show());
renderShifts({shifts: {car_id: 1, lap: 4, reference: {kind: 'unavailable', targets: [], warnings: []}, upshifts: []}});
console.log(show());
renderShifts({shifts: null}); console.log(show());""")
    if out is not None:
        first, missing, none = out.strip().split("\n")
        assert first.startswith("1,6800,N/A,N/A,1 / 2,7012,7100,+88,2 / 3,N/A,N/A,N/A,0"), first
        assert "Telemetry" in missing and "Data management" in missing and missing.startswith(" |"), missing
        assert none.endswith("Waiting for a car"), none


def t_stop_clears_a_pending_pin_failure():
    body = _func_src(_html(), "stop")
    assert "state.pinFail=null" in body, body[:200]


def t_desk_shows_na_for_every_missing_value():
    h = _html()
    for prose in ("Shared reference unavailable", "Live analysis unavailable", "Analysis temporarily unavailable",
                  "Telemetry source unavailable", "Program unavailable", "Crew chat temporarily unavailable"):
        h = h.replace(prose, "")
    assert "Unavailable" not in h.replace("SourceUnavailable", ""), "a missing value still reads Unavailable"
    assert h.count(">N/A<") >= 14, h.count(">N/A<")
    assert "const NA='N/A'" in h
    assert "#fuel-avg-note,#fuel-time-note{display:block}" in h, "the fuel notes must stack on two lines"
    for stale in ("Unknown track", "Unknown car", "'unknown'", "'Not timed'"):
        assert stale not in h, f"{stale} stands in for a missing value"
    assert "button:disabled{opacity:.5;cursor:default}" in h, "a disabled button must look disabled"


def t_input_trace_sits_with_the_live_values_and_uses_the_gated_route():
    h = _html()
    i, steer, trace, pgm = (h.index('id="instruments"'), h.index('id="steer"'),
                            h.index('id="input-trace"'), h.index('id="program-card"'))
    assert i < steer < trace < pgm, "steering and the trace belong to the live values"
    body = _func_src(h.replace("\nasync function trcPoll(", "\nfunction trcPoll("), "trcPoll")
    assert "request('/race-engineer/trace'" in body and "trcWanted()" in body
    assert 'id="delta-trend"' in h and h.index('id="delta-trend"') < h.index('id="delta"')


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
