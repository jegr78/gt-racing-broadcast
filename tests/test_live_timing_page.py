#!/usr/bin/env python3
"""The on-air live timing page (src/obs/live-timing.html, #1416): header, phase badge,
row fit and paging, the red flag and the value formats it shares with the tower. The JS
checks run under node when it is installed (skipped otherwise).
Run: python3 tests/test_live_timing_page.py"""
import json
import os
import re
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import live_timing  # noqa: E402

PAGE_PATH = os.path.join(ROOT, "src", "obs", "live-timing.html")
with open(PAGE_PATH, encoding="utf-8") as _fh:
    PAGE = _fh.read()

# A DOM just large enough for the page's top-level code and its row builders.
_DOM = r"""
function node(tag) {
  return {tag: tag, className: "", textContent: "", style: {}, children: [], attrs: {}, hidden: false,
          classList: {add() {}, remove() {}, toggle() {}}, remove() { this.removed = true; },
          setAttribute(k, v) { this.attrs[k] = v; }, toggleAttribute() {},
          appendChild(c) { this.children.push(c); return c; },
          append(...c) { this.children.push(...c); }, prepend() {},
          replaceChildren(...c) { this.children = c; }};
}
const els = {};
const document = {getElementById: id => els[id] || (els[id] = node("div")),
                  createElement: node, body: node("body"),
                  createTextNode: t => Object.assign(node("#text"), {textContent: String(t)})};
function fetch() { return new Promise(() => {}); }
function setTimeout() {}
function flat(n) { return [n].concat(...(n.children || []).map(flat)); }
function text(n) { return flat(n).map(c => c.textContent).join(""); }
function cell(r, cls) { return flat(r).filter(c => (" " + c.className + " ").indexOf(" " + cls + " ") >= 0)[0]; }
"""


def _script():
    i = PAGE.rindex("<script>") + len("<script>")
    return PAGE[i:PAGE.index("</script>", i)]


def _run(body):
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    js = _DOM + _script() + "\n;(async function () {" + body + "})().then(r => console.log(JSON.stringify(r)));"
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=30)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip(), "the check never finished: a promise it awaits stays pending"
    return json.loads(out.stdout)


def _entry(i, **kw):
    row = {"pos": i, "entry": f"Team {i} #{i}", "number": str(i), "driver": f"Driver {i}", "team": f"Team {i}",
           "brand": "bmw", "brand_name": "BMW", "color": "#c00000", "text_color": "#ffffff", "status": "racing",
           "laps": 12, "gap_s": None if i == 1 else 1.44 * (i - 1), "interval_s": None if i == 1 else 1.44,
           "lapped": 0, "last_lap_ms": 118412, "best_lap_ms": 117900 + i, "pit_stops": 1, "finished": False,
           "fuel_l": 50.0, "compound": "RM", "x": 0.0, "z": 0.0}
    row.update(kw)
    return row


def _race(n=3, classes=0, **snap):
    entries = [_entry(i) for i in range(1, n + 1)]
    names = ["GT3", "GT4", "GR86"][:classes]
    for e in entries if names else ():
        e.update({"class": names[(e["pos"] - 1) % len(names)], "class_color": "#ffd23f"})
    for name in names:
        for k, e in enumerate([e for e in entries if e["class"] == name]):
            e["class_pos"] = k + 1
    base = {"mode": "race", "state": "racing", "track_name": "Suzuka", "stint": "Stint 2",
            "lap": {"leader": 12, "count": None}, "remaining": 3723.4, "remaining_running": True,
            "red_flag": False, "grid": False, "classes": [{"name": n} for n in names], "entries": entries}
    base.update(snap)
    return live_timing.view(base)


def _red(view):
    """A view as the relay sends it under a red flag: the viewer values hidden per row."""
    view = json.loads(json.dumps(view))
    view["red_flag"] = True
    for r in view["rows"]:
        if r["finished"]:
            continue
        r.update({k: None for k in ("gap_s", "interval_s", "last_lap_ms", "best_lap_ms", "quali_ms") if k in r})
        r["lapped"] = 0
        r["status"] = "red_flag"
    return view


_ROWS = """
  function rowsOf() { return $("lt-rows").children; }
  function cells(r) {
    return ["lt-pos", "lt-cls", "lt-laps", "lt-gap", "lt-int", "lt-last", "lt-best", "lt-pits"].map(function (c) {
      const n = cell(r, c);
      return n ? text(n) : null;
    });
  }
"""


def t_the_page_never_reads_the_tower_switch():
    assert "d.visible" not in PAGE and "data-hidden" not in PAGE, "OBS visibility decides, not the tower's switch"


def t_the_page_takes_the_league_styling():
    link = '<link rel="stylesheet" href="/drivers/override.css">'
    assert link in PAGE, "the league's tower override styles the table"
    assert PAGE.index(link) > PAGE.rindex("</style>") and PAGE.index(link) < PAGE.index("</head>"), \
        "the override comes last in <head> so it wins the cascade"


def t_the_page_is_opaque_and_no_builder_slot():
    assert re.search(r"--lt-bg: #0a0d12;", PAGE), "the page has its own opaque background variable"
    assert re.search(r"(?m)^\s*html \{[^}]*background: var\(--lt-bg\)", PAGE), \
        "html paints --lt-bg: an OBS browser source's default CSS sets the body background transparent"
    assert "data-edit" not in PAGE, "the table has no overlay builder entry"
    for name in re.findall(r'(?:class|id)="([^"]+)"', PAGE):
        assert not name.startswith(("dd-", "drivers-")), f"the tower's override rules must not reach {name}"


def t_the_page_polls_every_second_without_cache():
    assert 'fetch("/live-timing/data", {cache: "no-store", signal: ' in PAGE, "polls its own data route, uncached"
    assert "setTimeout(poll, 1000)" in PAGE, "polls every second"


def t_a_stalled_fetch_is_dropped_after_three_seconds():
    got = _run("""
      const timers = [];
      setTimeout = (f, ms) => { timers.push([f, ms]); };
      clearTimeout = () => {};
      fetch = (u, o) => new Promise((res, rej) => o.signal.addEventListener("abort", () => rej(new Error("abort"))));
      const done = poll();
      const abort = timers.filter(t => t[1] === 3000);
      abort.forEach(t => t[0]());
      await done;
      return [abort.length, timers.filter(t => t[0] === poll && t[1] === 1000).length];""")
    if got is None:
        return
    assert got == [1, 1], f"a stalled relay is aborted after 3 s and the next poll is scheduled: {got}"


def t_pages_flip_on_their_own_tick():
    got = _run(_ROWS + f"""
      Date.now = () => 1;
      take({json.dumps(_race(40))});
      const timers = [];
      setTimeout = (f, ms) => {{ timers.push([f, ms]); }};
      Date.now = () => 15001;
      tick();
      return [text(cell(rowsOf()[0], "lt-pos")), timers.filter(t => t[0] === tick && t[1] === 1000).length];""")
    if got is None:
        return
    assert got == ["21", 1], f"the page tick flips pages without waiting for the data: {got}"


def t_a_failing_tick_still_schedules_the_next():
    got = _run(_ROWS + f"""
      Date.now = () => 1;
      take({json.dumps(_race(3))});
      const timers = [];
      setTimeout = (f, ms) => {{ timers.push([f, ms]); }};
      Date.now = () => {{ throw new Error("render"); }};
      let threw = false;
      try {{ tick(); }} catch (e) {{ threw = true; }}
      return [threw, timers.filter(t => t[0] === tick && t[1] === 1000).length];""")
    if got is None:
        return
    assert got[1] == 1, f"a tick whose render throws still schedules exactly one next tick: {got}"


def t_a_stale_clock_leaves_the_air():
    got = _run(_ROWS + f"""
      const v = {json.dumps(_race(3))};
      Date.now = () => 1000; take(v);
      const on = $("lt-time").textContent;
      Date.now = () => 10999; tick();
      const still = $("lt-time").textContent;
      Date.now = () => 11001; tick();
      const off = [$("lt-time").textContent, rowsOf().length];
      Date.now = () => 12000; take(v);
      return [on, still, off, $("lt-time").textContent];""")
    if got is None:
        return
    assert got == ["1:02:03", "1:02:03", ["", 3], "1:02:03"], \
        f"10 s without fresh data hides the clock and keeps the table: {got}"


def t_the_header_keeps_lap_and_clock_inside():
    rule = re.search(r"#lt-stint \{([^}]*)\}", PAGE).group(1)
    assert "max-width" in rule and "text-overflow: ellipsis" in rule and "min-width: 0" in rule, \
        f"a long stint label shrinks before LAP and the clock: {rule}"
    assert re.search(r"#lt-phase \{[^}]*color: var\(--lt-bg\)", PAGE), "the badge ink follows the page background"


def t_the_page_keeps_its_last_render_without_a_snapshot():
    got = _run(_ROWS + f"""
      take({json.dumps(_race(3))});
      const before = rowsOf().length;
      take({{"v": 1, "ready": false, "phase": null, "label": "", "rows": []}});
      take(null);
      return [before, rowsOf().length, $("lt-phase").textContent];""")
    if got is None:
        return
    assert got == [3, 3, "Live Timing"], f"a snapshot gap or a failed fetch keeps the last render: {got}"


def t_a_gap_in_the_data_leaves_the_rows_untouched():
    got = _run(_ROWS + f"""
      Date.now = () => 1;
      take({json.dumps(_race(3))});
      const first = rowsOf()[0];
      take(null);
      take({{"v": 1, "ready": false, "rows": []}});
      const kept = rowsOf()[0] === first;
      const paged = {json.dumps(_race(40))};
      take(paged);
      const p1 = rowsOf()[0];
      Date.now = () => 15001;
      take(null);
      return [kept, rowsOf()[0] !== p1, text(cell(rowsOf()[0], "lt-pos"))];""")
    if got is None:
        return
    assert got[0], "without a new view the rows and their logos stay as they are"
    assert got[1:] == [True, "21"], f"a paged field still flips its page while the data pauses: {got}"


def t_the_header_reads_lap_time_track_and_stint():
    got = _run(f"""
      take({json.dumps(_race(3))});
      const on = [$("lt-lap").textContent, $("lt-time").textContent, $("lt-track").textContent,
                  $("lt-stint").textContent, $("lt-flag").hidden];
      take({json.dumps(_race(3, remaining_running=False, lap={"leader": 0}))});
      return [on, [$("lt-lap").textContent, $("lt-time").textContent]];""")
    if got is None:
        return
    assert got[0] == ["LAP 12", "1:02:03", "Suzuka", "Stint 2", True], f"LAP x without a count, h:mm:ss: {got}"
    assert got[1] == ["", ""], f"no lap yet and a stopped timer show nothing: {got}"


def t_phase_badges():
    got = _run(f"""
      const out = [];
      [{json.dumps(_race(2, state="waiting", grid=True))}, {json.dumps(_race(2, state="finished"))},
       {json.dumps(live_timing.view({"mode": "qualifying", "qualifying": []}))}].forEach(function (v) {{
        take(v); out.push([$("lt-phase").textContent, $("lt-phase").hidden]);
      }});
      take(Object.assign({json.dumps(_race(2))}, {{label: ""}}));
      out.push([$("lt-phase").textContent, $("lt-phase").hidden]);
      return out;""")
    if got is None:
        return
    assert got == [["Starting Grid", False], ["Provisional Classification", False], ["Qualifying", False],
                   ["", True]], f"the label renders as given, an empty one hides the badge: {got}"
    assert live_timing.PHASES["race"] == "Live Timing", "the race phase reads Live Timing"


def t_value_formats_follow_the_tower():
    view = _race(6)
    rows = view["rows"]
    rows[1].update(lapped=2)
    rows[2].update(status="retired")
    rows[3].update(status="dc")
    rows[4].update(status="box")
    rows[5].update(laps=0, pit_stops=0)
    got = _run(_ROWS + f"take({json.dumps(view)}); return rowsOf().map(cells);")
    if got is None:
        return
    pos, cls, laps, gap, interval, last, best, pits = zip(*got, strict=True)
    assert gap == ("Leader", "+2 L", "DNF", "DC", "Box", "+7.2"), f"gap column: {gap}"
    assert interval == ("", "+1.4", "+1.4", "+1.4", "+1.4", "+1.4"), f"interval column: {interval}"
    assert last[0] == "1:58.412" and best[0] == "1:57.901", f"lap times as the tower: {last} {best}"
    assert laps[5] == "0" and pits[5] == "0", f"zero laps and stops print 0: {laps} {pits}"
    assert pos == ("1", "2", "3", "4", "5", "6") and set(cls) == {None}, f"no class column without classes: {cls}"


def t_a_finished_row_shows_the_flag_and_its_gap():
    view = _race(3, state="finished")
    view["rows"][0]["finished"] = True
    view["rows"][1]["finished"] = True
    view["rows"][2]["status"] = "retired"
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return rowsOf().map(function (r) {{ return [cells(r)[3], !!cell(r, "lt-flag-mark")]; }});""")
    if got is None:
        return
    assert got == [["Leader", True], ["+1.4", True], ["DNF", False]], f"chequered flag and final gap, DNF: {got}"


def t_red_flag_shows_positions_only():
    view = _red(_race(3, state="finished"))
    view["rows"][2]["finished"] = True   # a car classified before the flag keeps its result
    view["rows"][2].update(gap_s=2.88, interval_s=1.44)
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return [rowsOf().map(cells), $("lt-flag").hidden, $("lt-flag").textContent];""")
    if got is None:
        return
    rows, hidden, label = got
    assert [r[3] for r in rows] == ["Red flag", "Red flag", "+2.9"], f"P1 too reads Red flag, a finish stays: {rows}"
    for r in rows[:2]:
        assert r[4:7] == ["", "", ""], f"interval, last and best stay empty: {r}"
        assert r[2] == "12" and r[7] == "1", f"laps and pit stops show as the tower shows them: {r}"
    assert (hidden, label) == (False, "RED FLAG"), "the header carries the red flag marker"


def t_the_grid_is_a_pre_race_board():
    view = _race(4, state="waiting", grid=True)
    for r, ms, st in zip(view["rows"], (95123, 95711, None, 95500), ("no_sender", "dc", "box", "retired"),
                         strict=True):
        r.update(quali_ms=ms, status=st)
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return [rowsOf().map(cells), text($("lt-cols")), rowsOf().map(r => r.className)];""")
    if got is None:
        return
    rows, heads, kinds = got
    assert [r[6] for r in rows] == ["1:35.123", "1:35.711", "", "1:35.500"], f"the qualifying time column: {rows}"
    assert [r[3] for r in rows] == ["Pole", "+0.588", "", "+0.377"], f"the gap to pole as qualifying reads it: {rows}"
    assert all(r[2] is None and r[4] is None and r[5] is None and r[7] is None for r in rows), \
        f"laps, interval, last lap and pit stops fold away on the grid: {rows}"
    assert all(k == "lt-row lt-grid" for k in kinds), f"no dimmed or status rows on the grid: {kinds}"
    assert heads == "POSDRIVERQUALIGAP", f"the grid's headings: {heads}"


def t_the_grid_pole_is_its_first_car_after_a_knockout():
    view = _race(3, state="waiting", grid=True)
    for r, ms in zip(view["rows"], (95500, 95600, 95300), strict=True):
        r.update(quali_ms=ms)
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return rowsOf().map(cells);""")
    if got is None:
        return
    assert [r[3] for r in got] == ["Pole", "+0.100", ""], \
        f"pole is the first car on the grid; a knockout faster than pole shows no gap: {got}"


def t_a_knockout_grid_counts_each_gap_within_its_own_stage():
    view = _race(5, state="waiting", grid=True)
    for r, ms, stage in zip(view["rows"], (89000, 89500, 90000, 90300, 88000), (2, 2, 1, 1, None), strict=True):
        r.update(quali_ms=ms, quali_stage=stage)
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return rowsOf().map(cells);""")
    if got is None:
        return
    assert [r[3] for r in got] == ["Pole", "+0.500", "", "+0.300", ""], \
        f"a gap counts from the first time of its own stage; a car the plan did not place has none: {got}"


def t_the_stint_reads_stint_n():
    got = _run(f"""
      return [3, "4", "Stint 5", null, ""].map(function (st) {{
        take(Object.assign({json.dumps(_race(1))}, {{stint: st}}));
        return $("lt-stint").textContent;
      }});""")
    if got is None:
        return
    assert got == ["Stint 3", "Stint 4", "Stint 5", "", ""], f"a bare stint number gets its word: {got}"


def t_qualifying_gaps_read_pole_and_thousandths():
    snap = {"mode": "qualifying", "track_name": "Suzuka",
            "qualifying": [_entry(1, best_ms=95123, gap_ms=None, interval_ms=None),
                           _entry(2, best_ms=95167, gap_ms=44, interval_ms=44)]}
    got = _run(_ROWS + f"""
      take({json.dumps(live_timing.view(snap))});
      return [rowsOf().map(cells), text($("lt-cols")), $("lt-lap").textContent];""")
    if got is None:
        return
    rows, heads, lap = got
    assert [r[3] for r in rows] == ["Pole", "+0.044"], f"the tower's qualifying gaps: {rows}"
    assert [r[2] for r in rows] == [None, None] and [r[7] for r in rows] == [None, None], \
        f"qualifying folds laps and pit stops away: {rows}"
    assert "LAPS" not in heads and "PITS" not in heads and lap == "", (heads, lap)


def t_class_badge_carries_name_and_class_position():
    got = _run(_ROWS + f"""
      take({json.dumps(_race(4, classes=2))});
      return [rowsOf().map(r => cells(r)[1]), text($("lt-cols"))];""")
    if got is None:
        return
    badges, heads = got
    assert badges == ["GT31", "GT41", "GT32", "GT42"], f"class name and class position in each badge: {badges}"
    assert "CLASS" in heads, heads


def t_thirty_two_rows_fit_the_frame():
    got = _run(_ROWS + f"""
      take({json.dumps(_race(32, classes=3))});
      return [rowsOf().map(r => [parseFloat(r.style.top), parseFloat(r.style.height)]), ROWS_TOP,
              $("lt-page").textContent, $("lt-page").hidden];""")
    if got is None:
        return
    rows, top, marker, hidden = got
    assert len(rows) == 32 and hidden and marker == "", f"32 cars sit on one page: {len(rows)} {marker}"
    assert {h for _t, h in rows} == {rows[0][1]} and rows[0][1] >= 26, f"one row height, at least 26 px: {rows[0]}"
    assert rows[0][0] >= top and all(t + h <= 1080 for t, h in rows), f"no row leaves the frame: {rows[-1]}"


def t_a_field_beyond_the_frame_pages_every_fifteen_seconds():
    got = _run(_ROWS + f"""
      const v = {json.dumps(_race(40, classes=3))};
      return [0, 15000, 30000].map(function (t) {{
        Date.now = () => t + 1;
        take(v);
        return [rowsOf().map(r => [text(cell(r, "lt-pos")), parseFloat(r.style.top) + parseFloat(r.style.height)]),
                $("lt-page").textContent, $("lt-page").hidden];
      }});""")
    if got is None:
        return
    first, second, third = got
    assert len(first[0]) == len(second[0]) == 20, f"two even pages: {len(first[0])} {len(second[0])}"
    assert first[0][0][0] == "1" and second[0][0][0] == "21", "the second page continues the order"
    assert [first[1], second[1], third[1]] == ["1/2", "2/2", "1/2"] and not first[2], "the header marks the page"
    assert all(b <= 1080 for _p, b in first[0] + second[0]), "paged rows stay in the frame"


def t_class_ink_reads_rgb_and_names():
    got = _run("""
      return ["#ffd23f", "#e10600", "rgb(255, 210, 63)", "rgba(10, 20, 30, 0.5)", "yellow", "navy"].map(inkOn);""")
    if got is None:
        return
    assert got[:4] == ["var(--lt-bg)", "#fff", "var(--lt-bg)", "#fff"], f"hex and rgb() pick their ink: {got}"
    assert got[4:] == [None, None], f"a named colour without a browser to resolve it gets the outlined default: {got}"


def t_names_and_numbers_are_text():
    view = _race(1)
    view["rows"][0].update(driver="<b>x</b>", team="<i>y</i>", color="red;background:url(x)")
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      const r = rowsOf()[0];
      return [text(r), cell(r, "lt-num").style.background];""")
    if got is None:
        return
    assert "<b>x</b>" in got[0] and "<i>y</i>" in got[0], f"names render as text: {got}"
    assert got[1] == "#39414d", f"an unsafe colour falls back: {got}"


def _result_view(*pages):
    """A qualifying view with the Director's result pages: (title, n rows) each."""
    snap = {"mode": "qualifying", "track_name": "Suzuka", "stint": "Super Pole", "qualifying": [_entry(1, best_ms=95000)],
            "result_pages": [{"title": title, "kind": "segment", "class": "", "rows": [
                {"pos": i + 1, "entry": f"T{i + 1}", "number": str(i + 1), "team": f"Team {i + 1}", "color": "#c00000",
                 "text_color": "#fff", "brand": "", "brand_name": "", "best_ms": 90000 + 400 * i if i < n - 1 else None,
                 "gap_ms": 400 * i if i < n - 1 else None} for i in range(n)]} for title, n in pages]}
    return live_timing.view(snap, result=True)


def t_the_result_pages_cycle_with_their_title_and_count():
    got = _run(_ROWS + f"""
      const v = {json.dumps(_result_view(("Q1", 3), ("Qualifying result", 2)))};
      return [0, 15000, 30000].map(function (t) {{
        Date.now = () => 22000 + t;   // mid-cycle by the wall clock
        take(v);
        return [$("lt-stint").textContent, $("lt-page").textContent, $("lt-page").hidden, rowsOf().length];
      }});""")
    if got is None:
        return
    assert got == [["Q1", "1/2", False, 3], ["Qualifying result", "2/2", False, 2], ["Q1", "1/2", False, 3]], \
        f"the result starts at its first page and turns every 15 s, the header names it: {got}"


def t_a_long_result_page_pages_its_own_rows():
    got = _run(_ROWS + f"""
      const v = {json.dumps(_result_view(("Q1", 40), ("Qualifying result", 2)))};
      return [0, 15000, 30000].map(function (t) {{
        Date.now = () => 5 + t;
        if (t === 0) take(v); else tick();
        return [$("lt-stint").textContent, $("lt-page").textContent, text(cell(rowsOf()[0], "lt-pos"))];
      }});""")
    if got is None:
        return
    assert got == [["Q1", "1/2 · 1/2", "1"], ["Q1", "1/2 · 2/2", "21"], ["Qualifying result", "2/2", "1"]], \
        f"a page over the frame splits, the tick flips without new data: {got}"


def t_a_result_row_reads_team_time_and_gap():
    got = _run(_ROWS + f"""
      take({json.dumps(_result_view(("Qualifying result", 3)))});
      return [rowsOf().map(r => [text(cell(r, "lt-driver")), text(cell(r, "lt-best")), text(cell(r, "lt-gap"))]),
              text($("lt-cols")), $("lt-page").hidden];""")
    if got is None:
        return
    rows, heads, hidden = got
    assert rows == [["Team 1", "1:30.000", ""], ["Team 2", "1:30.400", "+0.400"], ["Team 3", "", ""]], \
        f"the team names the row, its time and the gap to P1 follow: {rows}"
    assert "DRIVERTIME" in heads and "INT" not in heads and hidden, (heads, hidden)


def t_a_result_row_names_the_driver_and_the_team():
    view = _result_view(("Qualifying result", 3))
    rows = view["result"]["pages"][0]["rows"]
    rows[0]["driver"], rows[1]["driver"] = "Ann", "Ben"
    rows[1]["team"] = ""
    rows[1]["entry"] = "Apex Works #11"
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return rowsOf().map(r => [text(cell(r, "lt-driver")), text(cell(r, "lt-team"))]);""")
    if got is None:
        return
    assert got == [["Ann", "Team 1"], ["Ben", "Apex Works"], ["Team 3", ""]], \
        f"driver first, the team beside it, the entry without its number when the team is empty: {got}"


def t_the_grid_names_the_team_without_a_cup_team():
    view = _race(2, state="waiting", grid=True)
    view["rows"][0]["team"] = ""
    got = _run(_ROWS + f"""
      take({json.dumps(view)});
      return rowsOf().map(r => [text(cell(r, "lt-driver")), text(cell(r, "lt-team"))]);""")
    if got is None:
        return
    assert got == [["Driver 1", "Team 1"], ["Driver 2", "Team 2"]], \
        f"the entry name stands in for an empty Cup Team: {got}"


def t_the_result_off_brings_the_live_ranking_back():
    got = _run(_ROWS + f"""
      Date.now = () => 1;
      take({json.dumps(_result_view(("Q1", 3)))});
      const on = $("lt-stint").textContent;
      take({json.dumps(live_timing.view({"mode": "qualifying", "stint": "Super Pole",
                                         "qualifying": [_entry(1, best_ms=95000)]}))});
      return [on, $("lt-stint").textContent, rowsOf().length, text($("lt-cols")).indexOf("INT") >= 0];""")
    if got is None:
        return
    assert got == ["Q1", "Super Pole", 1, True], f"without the result the live ranking is back: {got}"


def t_the_result_starts_at_its_first_page_each_time_it_comes_on():
    got = _run(_ROWS + f"""
      const v = {json.dumps(_result_view(("Q1", 3), ("Qualifying result", 2)))};
      Date.now = () => 1000; take(v);
      Date.now = () => 2000; take({json.dumps(live_timing.view({"mode": "qualifying", "qualifying": []}))});
      Date.now = () => 16000; take(v);
      return $("lt-stint").textContent;""")
    if got is None:
        return
    assert got == "Q1", f"shown again, the result starts over at its first page: {got}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
