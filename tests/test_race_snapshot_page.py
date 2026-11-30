#!/usr/bin/env python3
"""The race snapshot page (src/console/race-snapshot.html): class grouping of a recorded sample.
Runs under node when it is installed (skipped otherwise). Run: python3 tests/test_race_snapshot_page.py"""
import json
import os
import re
import shutil
import subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(os.path.dirname(HERE), "src", "console", "race-snapshot.html")

_DOM = r"""
function node(tag) {
  return {tag: tag, className: "", textContent: "", style: {}, children: [], colSpan: 1, hidden: false,
          disabled: false, on: {}, addEventListener(k, f) { this.on[k] = f; },
          append(...c) { this.children.push(...c); }, replaceChildren(...c) { this.children = c; }};
}
const els = {};
const document = {getElementById: id => els[id] || (els[id] = node("div")), createElement: node};
const location = {pathname: "/x", search: __SEARCH__};
const urls = [];
const history = {replaceState(s, t, u) { urls.push(u); }};
const SAMPLE = __SAMPLE__;
const RACES = __RACES__;
let raceN = 0;
const ANSWER = __ANSWER__;
const calls = [];
async function fetch(path, opts) {
  calls.push({path: path, method: (opts && opts.method) || "GET",
              body: opts && opts.body ? JSON.parse(opts.body) : null});
  if (path.indexOf("/restart-point") >= 0) {
    return {ok: ANSWER.status === 200, status: ANSWER.status, json: async () => ANSWER.body};
  }
  const body = path.indexOf("/at") >= 0 ? SAMPLE : path === "./race" ? RACES[Math.min(raceN++, RACES.length - 1)] : {span: [100, 100]};
  return {ok: true, status: 200, json: async () => body};
}
const intervals = [];
function setInterval(f) { intervals.push(f); }
function flat(n) { return [n].concat(...(n.children || []).map(flat)); }
"""
_TAIL = r"""
;setTimeout(() => {
  const rows = els["rows"].children;
  console.log(JSON.stringify(rows.map(tr => ({cls: tr.className,
    cells: tr.children.map(c => flat(c).map(x => x.textContent).join("|")),
    colors: tr.children.map(c => c.style.color || "")}))));
}, 20);
"""


def _render(sample):
    return _run(sample, _TAIL)


def _run(sample, tail, search="?time=100", races=(None,), answer=None):
    """Runs the page's script under the stub DOM, then `tail`; None without node."""
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(PAGE, encoding="utf-8") as fh:
        html = fh.read()
    i = html.rindex("<script>") + len("<script>")
    # Elements the markup hides start hidden in the stub too.
    dom = _DOM + "".join('els[%s] = Object.assign(node("div"), {hidden: true});\n' % json.dumps(m)
                         for m in re.findall(r'id="([\w-]+)" hidden', html))
    for key, value in (("__SEARCH__", search), ("__RACES__", list(races)), ("__ANSWER__", answer or {}),
                       ("__SAMPLE__", sample)):
        dom = dom.replace(key, json.dumps(value))
    js = dom + html[i:html.index("</script>", i)] + tail
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _row(entry, pos, cls=None, class_pos=None, **kw):
    r = {"pos": pos, "entry": entry, "driver": "Driver " + entry, "laps": 5, "status": "racing",
         "gap_time_s": 99.0, "interval_time_s": 98.0}
    if cls is not None:
        r.update({"class": cls, "class_pos": class_pos, "class_gap_s": None, "class_interval_s": None,
                  "class_lapped": 0})
    r.update(kw)
    return r


def t_two_classes_group_under_coloured_headers():
    got = _render({"t": 100, "state": "racing",
                   "rows": [_row("A", 1, "GT3", 1), _row("B", 2, "GT4", 1),
                            _row("C", 3, "GT3", 2, class_gap_s=4.5, class_interval_s=4.5),
                            _row("D", 4, "GT3", 3, class_gap_s=None, class_lapped=2, class_gap_time_s=158.2,
                                 class_interval_time_s=153.7),
                            _row("E", 5, "", 1)],
                   "classes": [{"name": "GT3", "color": "#ff0000", "lap": 5, "laps": 30},
                               {"name": "GT4", "color": "#00ff00", "lap": 4, "laps": None}]})
    if got is None:
        return
    kinds = [r["cls"] for r in got]
    assert kinds == ["cls", "", "", "", "cls", "", "cls", ""], kinds
    assert got[0]["cells"] == ["GT3|LAP 5 / 30"] and got[0]["colors"] == ["#ff0000"], got[0]
    assert got[4]["cells"] == ["GT4|LAP 4"], got[4]
    assert got[6]["cells"][0].startswith("Unclassed"), got[6]
    assert [r["cells"][0] for r in got if not r["cls"]] == ["1", "2", "3", "1", "1"], "class_pos is shown"
    gap = lambda i: (got[i]["cells"][3], got[i]["cells"][4])
    assert gap(1) == ("", ""), "class leader reads like the overall leader: %r" % (gap(1),)
    assert gap(2) == ("4.5", "4.5"), "class gap, not the overall 99.0: %r" % (gap(2),)
    assert gap(3) == ("+2\u00a0L\u00a0\u00b7\u00a02:38.2", "2:33.7"), \
        "lapped in the class reads +n L, the class time and the exact class interval: %r" % (gap(3),)
    assert gap(5) == ("", ""), gap(5)
    assert "|C|" in got[2]["cells"][1], "C is GT3's second car"


def t_a_class_gap_reads_the_exact_time_like_the_overall_gap():
    got = _render({"t": 100, "state": "racing",
                   "rows": [_row("A", 1, "GT3", 1), _row("B", 2, "GT4", 1),
                            _row("C", 3, "GT3", 2, class_gap_s=4.5, class_gap_time_s=4.2),
                            _row("D", 4, "GT4", 2, class_gap_s=6.0)],
                   "classes": [{"name": "GT3", "color": "#ff0000", "lap": 5, "laps": None},
                               {"name": "GT4", "color": "#00ff00", "lap": 5, "laps": None}]})
    if got is None:
        return
    gaps = {r["cells"][1].split("|")[1]: r["cells"][3] for r in got if not r["cls"]}
    assert gaps["C"] == "4.2", "the exact class gap, not the rounded 4.5: %r" % gaps
    assert gaps["D"] == "6.0", "a recording without the exact class gap falls back to the rounded one: %r" % gaps


def t_the_lapped_gap_cell_stays_on_one_line():
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    assert "td.num { font-family: var(--mono); font-size: 13px; text-align: right; white-space: nowrap; }" in page, \
        "the gap cell never wraps between +1 L, the dot and the time"


def t_one_class_or_none_stays_flat():
    for rows in ([_row("A", 1), _row("B", 2)], [_row("A", 1, "GT3", 1), _row("B", 2, "GT3", 2)]):
        got = _render({"t": 100, "state": "racing", "rows": rows, "classes": []})
        if got is None:
            return
        assert [r["cls"] for r in got] == ["", ""], got
        assert [r["cells"][0] for r in got] == ["1", "2"], "overall pos stays"


_USE = r"""
;setTimeout(async () => {
  const $e = id => document.getElementById(id);
  const seen = {use: !$e("use").hidden, pick: !$e("pick").hidden, point: $e("point").textContent};
  if ($e("use").on.click) $e("use").on.click();
  seen.ask = $e("ask").hidden ? null : $e("askText").textContent;
  const before = calls.length;
  if ($e("yes").on.click) await $e("yes").on.click();
  await new Promise(r => setTimeout(r, 20));
  console.log(JSON.stringify(Object.assign(seen, {calls: calls, after: calls.slice(before), urls: urls,
    note: $e("note").textContent, err: $e("note").className.indexOf("err") >= 0,
    useAfter: !$e("use").hidden, pointAfter: $e("point").textContent})));
}, 20);
"""
_OPEN = {"restart": {"open": True, "crash": 2, "point_wall": None, "point_by": None}}
_SAMPLE = {"t": 101.3, "state": "racing", "rows": [_row("A", 1)]}


def t_use_for_restart_posts_the_loaded_samples_time_and_shows_the_refusal():
    refusal = "the recording has no standings at that moment"
    got = _run(_SAMPLE, _USE, "?time=100&restart=2", [_OPEN],
               {"status": 400, "body": {"ok": False, "error": refusal}})
    if got is None:
        return
    assert got["use"] and got["pick"], "the open crash of the link shows the button: %r" % got
    assert got["point"] == "Restart point now: state at RED FLAG", got["point"]
    assert re.fullmatch(r"Restart from \d\d:\d\d:\d\d: every held car goes back to this moment", got["ask"] or ""), \
        got["ask"]
    after = [(c["method"], c["path"]) for c in got["after"]]
    assert after == [("GET", "./race"), ("POST", "./race/restart-point")], \
        "the confirm re-checks the race, then posts: %r" % after
    assert got["after"][1]["body"] == {"time": 101.3, "crash": 2}, \
        "the post names the loaded sample's time, not the slider's 100: %r" % got["after"][1]
    assert got["note"] == refusal and got["err"], "the answer's error text shows as an error: %r" % got["note"]
    assert got["urls"] and all(u.endswith("&restart=2") for u in got["urls"]), \
        "a reload of the page keeps the crash: %r" % got["urls"]


def t_use_for_restart_shows_the_new_point_from_the_answer():
    picked = {"restart": {"open": True, "crash": 2, "point_wall": 101.3, "point_by": "race_control:dave"}}
    got = _run(_SAMPLE, _USE, "?time=100&restart=2", [_OPEN],
               {"status": 200, "body": {"ok": True, "race": picked}})
    if got is None:
        return
    assert re.fullmatch(r"Restart point now: \d\d:\d\d:\d\d by race_control:dave", got["pointAfter"]), \
        got["pointAfter"]
    assert not got["err"] and got["note"].startswith("Restart point set"), got["note"]


def t_use_for_restart_stays_hidden_and_silent_without_the_open_crash():
    closed = {"restart": {"open": False, "crash": 2, "point_wall": None, "point_by": None}}
    for search, races in (("?time=100&restart=2", [closed]), ("?time=100&restart=3", [_OPEN]),
                          ("?time=100", [_OPEN]), ("?time=100&restart=x", [_OPEN])):
        got = _run(_SAMPLE, _USE, search, races, {"status": 200, "body": {"ok": True}})
        if got is None:
            return
        assert not got["use"] and not got["pick"], (search, got)
        posts = [c for c in got["calls"] if c["method"] == "POST"]
        assert not posts, "no pick without the open crash of the link: %r" % ((search, posts),)
        if "restart=2" not in search and "restart=3" not in search:
            assert all(c["path"] != "./race" for c in got["calls"]), "a plain link never asks for the race"


def t_use_for_restart_refuses_once_the_restart_began_meanwhile():
    began = {"restart": {"open": False, "crash": 2, "point_wall": None, "point_by": None}}
    got = _run(_SAMPLE, _USE, "?time=100&restart=2", [_OPEN, began], {"status": 200, "body": {"ok": True}})
    if got is None:
        return
    assert got["use"], got
    assert not [c for c in got["calls"] if c["method"] == "POST"], "the re-check stops the pick"
    assert got["err"] and got["note"], "the page says why: %r" % got["note"]
    assert not got["useAfter"], "and hides the button"



def t_moving_the_slider_drops_an_open_confirm():
    tail = r"""
;setTimeout(async () => {
  const $e = id => document.getElementById(id);
  $e("use").on.click();
  const asked = !$e("ask").hidden;
  $e("slider").value = "100";
  $e("slider").on.input();
  await $e("yes").on.click();
  await new Promise(r => setTimeout(r, 20));
  console.log(JSON.stringify({asked: asked, ask: !$e("ask").hidden, posts: calls.filter(c => c.method === "POST")}));
}, 20);
"""
    got = _run(_SAMPLE, tail, "?time=100&restart=2", [_OPEN], {"status": 200, "body": {"ok": True}})
    if got is None:
        return
    assert got["asked"] and not got["ask"] and not got["posts"], \
        "a confirm armed for one sample never posts after the slider moved: %r" % got


def t_a_page_left_open_hides_use_for_restart_once_the_restart_began():
    began = {"restart": {"open": False, "crash": 2, "point_wall": None, "point_by": None}}
    tail = r"""
;setTimeout(async () => {
  const $e = id => document.getElementById(id);
  const before = !$e("use").hidden;
  for (const f of intervals) await f();
  await new Promise(r => setTimeout(r, 20));
  console.log(JSON.stringify({before: before, after: !$e("use").hidden}));
}, 20);
"""
    got = _run(_SAMPLE, tail, "?time=100&restart=2", [_OPEN, began])
    if got is None:
        return
    assert got == {"before": True, "after": False}, "the page polls the race and hides the button: %r" % got


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
