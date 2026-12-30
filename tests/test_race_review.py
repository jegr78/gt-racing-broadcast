#!/usr/bin/env python3
"""Stdlib checks for the race review file (#1440). The page's unpacking runs under node
when it is installed. Run: python3 tests/test_race_review.py"""
import json
import os
import html.parser
import random
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))

import profile_io  # noqa: E402
import race_recording as rr  # noqa: E402
import race_review as rv  # noqa: E402
import race_review_page  # noqa: E402

START = 1_796_493_605.123456   # five seconds after 2026-12-05 18:00:00 UTC, the file's stamp
LAP_M = 4200.0


def _row(i, entry, dist, t, rng, classes):
    laps = int(dist // LAP_M)
    row = {"pos": i + 1, "entry": entry, "driver": "Driver " + entry, "laps": laps,
           "gap_time_s": 0.0 if i == 0 else round(i * 1.7 + rng.random(), 2),
           "interval_time_s": None if i == 0 else round(0.4 + rng.random(), 2),
           "lapped": 0, "status": "box" if int(t) % 900 < 30 and i % 7 == 0 else "racing",
           "finished": False, "pit_stops": int(t // 1800), "correction_m": 0.0, "rejoin": False,
           "gt7_position": i + 1, "position_mismatch": False, "distance_m": round(dist, 1),
           "compound": "RM" if t < 3600 else "RH"}
    if classes:
        row.update({"class": "GT3" if i % 2 else "GT4", "class_pos": i // 2 + 1,
                    "class_gap_s": round(i * 0.9, 2), "class_interval_s": 0.5, "class_lapped": 0,
                    "class_gap_time_s": round(i * 0.9, 2), "class_interval_time_s": 0.5})
    return row


def make_event(d, races=2, cars=8, seconds=300, laps=True, classes=False, seed=7, start=START,
               name="race-recording-20261205-180000.sqlite"):
    """A recording of `races` races of `seconds` each, one sample per second, with DC and
    red flag events and every lap timed; returns its path."""
    rng = random.Random(seed)
    path = os.path.join(d, name)
    store = rr.Store(path)
    if not laps:
        store._conn.execute("DROP TABLE laps")
    entries = [str(n) for n in range(1, cars + 1)]
    t0 = start
    for _race in range(races):
        dist = {e: 50.0 * (cars - k) for k, e in enumerate(entries)}
        for k in range(seconds):
            t = t0 + k
            for e in entries:
                dist[e] += 48 + rng.random() * 4
            order = sorted(entries, key=lambda e: -dist[e])
            state = "finished" if k == seconds - 1 else "racing"
            red = {"mode": "keep", "crash": 1, "silent_wall": t - 3} if 100 <= k < 110 else None
            doc = {"state": state, "red_flag": red,
                   "rows": [_row(i, e, dist[e], k, rng, classes) for i, e in enumerate(order)]}
            if classes:
                doc["classes"] = [{"name": "GT4", "color": "#3a3", "lap": 3, "laps": 20},
                                  {"name": "GT3", "color": "#a33", "lap": 4, "laps": 22}]
            store.add_sample(t, doc)
        if laps:
            store.add_laps([{"entry": e, "driver": "Driver " + e, "ms": 84000 + rng.randrange(4000),
                             "lap": n, "t": round(t0 + n * 86.0 + j * 0.3, 3)}
                            for n in range(1, seconds // 86 + 1) for j, e in enumerate(entries)
                            if not (n == 2 and e == "3")])
        store.add_event({"entry": "2", "driver": "Driver 2", "state": "confirmed", "last_packet": t0 + 50.5,
                         "opened": t0 + 56, "returned": None, "dropout_s": None, "decided_by": "Anna RC",
                         "decided_at": t0 + 70})
        store.add_event({"kind": "red_flag", "entry": None, "driver": None, "state": "red_flag",
                         "last_packet": t0 + 97, "crash": 1, "repeats": 0, "opened": t0 + 100,
                         "released_at": t0 + 110, "ended_by": "release"})
        t0 += seconds + 1800
    store.set_meta("started_by", "auto")
    store.close()
    return path


def _audit(d, start=START, span=4000):
    lines = [{"ts": start - 7200, "who": "old", "action": "correct", "entry": "9", "metres": 5.0},
             {"ts": start - 600, "who": "producer", "action": "new_event"},
             {"ts": start - 300, "who": "rc:Anna", "action": "quali", "entry": "1", "ms": 83000},
             {"ts": start + 60, "who": "rc:Anna", "action": "dc_confirm", "event": 1, "entry": "2"},
             {"ts": start + 120, "who": "rc:Ben", "action": "correct", "entry": "4", "metres": -12.5,
              "pit_stops": 0, "reason": "track limits </script>"},
             {"ts": start + span, "who": "rc:Anna", "action": "retire", "entry": "5", "on": True},
             {"ts": start + span + 100, "who": "producer", "action": "new_event"},
             {"ts": start + span + 200, "who": "next", "action": "correct", "entry": "1", "metres": 1.0}]
    path = os.path.join(d, rv.AUDIT)
    with open(path, "w", encoding="utf-8") as fh:
        for rec in lines:
            fh.write(json.dumps(rec) + "\n")
        fh.write("{broken\n")
    return lines


def _data_of(page):
    m = re.search(r'<script id="data" type="application/octet-stream">([A-Za-z0-9+/=]*)</script>', page)
    assert m, "the page embeds its data as base64"
    return rv.unpack(m.group(1))


def _strict(v):
    return json.dumps(v, sort_keys=True)


EVENT = START - 600   # the `new_event` line of _audit: 2026-12-05 17:50:05 UTC
SESSIONS = [{"rec": "20261205-175500", "session": 1, "track": "Grand Valley - Highway 1 </script>",
             "car": "Porsche 911 RSR", "started": START, "best_ms": 91234, "pit_stops": 1,
             "laps": [{"lap": 1, "time_ms": 95000, "counted": False, "reason": "first lap", "position": 16,
                       "cars": 16, "pit": False},
                      {"lap": 2, "time_ms": 91234, "counted": True, "reason": "", "position": 14, "cars": 16,
                       "pit": True}]}]


def t_a_recordings_payload_keeps_its_keys():
    with tempfile.TemporaryDirectory() as d:
        data = rv.payload(make_event(d, races=1, cars=2, seconds=5))
        assert sorted(data) == ["audit", "events", "format", "laps", "league", "made", "race_starts",
                                "recording", "samples", "started_by", "title"], sorted(data)


def t_an_event_without_a_recording_gets_its_audit_lines_and_the_drivers_laps():
    with tempfile.TemporaryDirectory() as d:
        lines = _audit(d)
        records = rv.audit_records(d)
        assert rv.event_start(records) == START + 4100, "the last new_event starts the current event"
        assert rv.event_start(records[:2]) == EVENT and rv.event_start(records[:1], 5.0) == 5.0
        assert rv.event_start([], None) is None, "no mark and no fallback: no event"
        assert rv.event_start(records[:2], EVENT + 3) == EVENT, "the mark is written a moment before the start"
        assert rv.event_start(records[:2], EVENT + 3600) == EVENT + 3600, \
            "an event that wrote no mark of its own never takes the last event's"
        late = rv.event_payload(d, EVENT + 660)
        assert [r["ts"] for r in late["audit"]] == [x["ts"] for x in lines[3:6]], \
            f"such an event has only the lines from its own start: {late['audit']}"
        data = rv.event_payload(d, EVENT, sessions=SESSIONS, title="Solo night", league="Demo", made=START)
        assert [r["ts"] for r in data["audit"]] == [x["ts"] for x in lines[1:6]], \
            f"from the event's new_event up to the next one: {data['audit']}"
        assert rv.event_payload(d, EVENT + 2.5)["audit"] == data["audit"], \
            "a start read a moment after the mark still takes the mark"
        assert data["recording"] is None and data["event"] == {"start": EVENT} and data["own_laps"] == SESSIONS
        assert rv.decode_samples(data["samples"]) == [] and data["events"] == [] and data["laps"] == [], \
            "no invented standings, events or cars"
        assert rv.event_payload(d, EVENT)["own_laps"] == [], "an event without telemetry recordings has no laps"
        os.remove(os.path.join(d, rv.AUDIT))
        assert rv.event_payload(d, EVENT)["audit"] == [], "no audit file, no lines"


def t_the_event_review_lands_beside_the_others_and_lists_as_the_events():
    with tempfile.TemporaryDirectory() as tmp:
        runtime, share = os.path.join(tmp, "runtime"), os.path.join(tmp, "share")
        os.makedirs(runtime)
        os.makedirs(share)
        _audit(runtime)
        make_event(runtime, races=1, cars=2, seconds=5, start=START - 86400,
                   name="race-recording-20261204-180000.sqlite")
        newer = make_event(runtime, races=1, cars=2, seconds=5, start=START + 86400,
                           name="race-recording-20261206-180000.sqlite")
        rv.write(runtime, newer)
        rv.set_folder(runtime, share)
        got = rv.write_event(runtime, EVENT, sessions=SESSIONS, title="Solo night")
        name = "race-review-20261205-175005-event.html"
        assert got["path"] == os.path.join(runtime, "reviews", name) and got["size"] > 0, got
        assert got["copy"] == os.path.join(share, name) and not got["warning"], got
        assert rv.write_event(runtime, EVENT)["path"] == got["path"], "the same event writes the same file"
        assert rv.review_path(runtime, name) == got["path"], "the Control Center may download it"
        items = rv.listing(runtime)["items"]
        assert [(i["recording"], i["review"], i.get("event", False)) for i in items] == [
            ("race-recording-20261206-180000.sqlite", "race-review-20261206-180000.html", False),
            (None, name, True),
            ("race-recording-20261204-180000.sqlite", None, False)], f"newest first, whatever it is: {items}"
        with open(got["path"], encoding="utf-8") as fh:
            page = fh.read()
        assert "<title>Race review: Event of 2026-12-05 17:50 UTC</title>" in page, \
            "without a title the page names the event's start"
        assert page.count("<script") == 3 and page.count("</script>") == 3, "a track name never closes a script"
        for bad in ("http:", "https:", "fetch(", " src=", " href=", "<link", "url("):
            assert bad not in page, f"the page loads nothing: {bad}"


def t_the_page_says_plainly_what_an_event_without_a_recording_holds():
    page = race_review_page.PAGE
    for text in ("This event has no race recording, so this file has no standings, moments or lap times of a field.",
                 "The driver's laps", "No decisions or corrections."):
        assert text in page, text
    assert "innerHTML" not in page and "insertAdjacentHTML" not in page, "provider text only ever lands as text"


def t_a_long_event_of_several_races_round_trips_into_the_page():
    with tempfile.TemporaryDirectory() as d:
        path = make_event(d, races=3, cars=12, seconds=600, classes=True)
        lines = _audit(d)
        got = rv.write(d, path, title="Spa 6h", league="ERF")
        assert got["path"] == os.path.join(d, "reviews", "race-review-20261205-180000.html"), got
        assert got["copy"] is None and got["warning"] == "", got
        with open(got["path"], encoding="utf-8") as fh:
            data = _data_of(fh.read())
        stored = rr.read_recording(path)
        assert len(stored["samples"]) == 1800, len(stored["samples"])
        assert _strict(rv.decode_samples(data["samples"])) == _strict(stored["samples"]), \
            "every sample comes back exactly, numbers keep their type"
        assert data["laps"] == stored["laps"] and len(data["laps"]) > 100, len(data["laps"])
        assert data["events"] == stored["events"] and len(data["events"]) == 6, data["events"]
        assert data["audit"] == lines[1:6], f"only this event's lines, the line after its last sample too: {data['audit']}"
        assert data["title"] == "Spa 6h" and data["league"] == "ERF" and data["recording"] == os.path.basename(path)


def t_odd_samples_round_trip_exactly():
    samples = [
        (1.5, {"state": "racing", "red_flag": None, "rows": [
            {"entry": "1", "laps": 1, "gap_time_s": 0.0, "x": True, "n": None, "deep": {"a": [1, 2]}},
            {"entry": "1", "laps": 1, "gap_time_s": 0.25}]}),
        (2.5, {"state": "racing", "red_flag": {"mode": "keep"}, "rows": [
            {"entry": "1", "laps": 2, "gap_time_s": 0.1, "x": 1, "deep": {"a": [1, 3]}},
            {"entry": "1", "laps": 1.0, "gap_time_s": 1e-7, "new": "=x"},
            {"entry": None, "laps": 0}]}),
        (3.123456789, {"rows": "not a list"}),
        (4.0, {"state": "finished", "rows": [{"entry": "1", "laps": 3, "gap_time_s": 7}]}),
        (4.0000001, {"state": "finished", "extra": [1], "rows": [{"entry": "1", "laps": 2 ** 60}]}),
        (5.0, {"rows": [{"entry": "1", "laps": True, "gap_time_s": 7.5}]}),
    ]
    again = rv.unpack(rv.pack(rv.encode_samples(samples)))
    assert _strict(rv.decode_samples(again)) == _strict(samples), rv.decode_samples(again)


def t_the_tyre_sets_reach_the_review_table():
    samples = [(1.0, {"state": "racing", "rows": [{"entry": "A", "compound": "RM", "tyre_sets": "RM 1"}]}),
               (2.0, {"state": "racing", "rows": [{"entry": "A", "compound": "RH", "tyre_sets": "RM 1 · RH 1"}]})]
    again = rv.decode_samples(rv.unpack(rv.pack(rv.encode_samples(samples))))
    assert again[-1][1]["rows"][0]["tyre_sets"] == "RM 1 · RH 1", again
    assert "<th>Sets</th>" in race_review_page.PAGE and "text(e.tyre_sets)" in race_review_page.PAGE, \
        "the standings table has a Sets column from the sample's tyre_sets"


def _node(js):
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True, encoding="utf-8",
                         errors="replace", timeout=120)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


class _Scripts(html.parser.HTMLParser):
    """Every inline script of a page, keyed by its id ("" without one)."""

    def __init__(self):
        super().__init__()
        self.found, self._id = [], None

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            self._id = dict(attrs).get("id") or ""
            self.found.append((self._id, ""))

    def handle_endtag(self, tag):
        if tag == "script":
            self._id = None

    def handle_data(self, data):
        if self._id is not None:
            key, text = self.found[-1]
            self.found[-1] = (key, text + data)


def _page_scripts():
    parser = _Scripts()
    parser.feed(race_review_page.PAGE)
    return parser.found


def _core():
    return next(js for key, js in _page_scripts() if key == "review-core")


def t_every_page_script_parses():
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return
    scripts = [js for key, js in _page_scripts() if key != "data"]
    assert len(scripts) == 2, len(scripts)
    with tempfile.TemporaryDirectory() as d:
        for i, js in enumerate(scripts):
            path = os.path.join(d, f"s{i}.js")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(js)
            out = subprocess.run([node, "--check", path], capture_output=True, text=True, errors="replace", timeout=60)
            assert out.returncode == 0, out.stderr


def t_the_page_shows_what_the_relay_shows_for_every_asked_time():
    with tempfile.TemporaryDirectory() as d:
        path = make_event(d, races=2, cars=6, seconds=200, classes=True)
        page = rv.render(rv.payload(path))
        b64 = re.search(r'id="data" type="application/octet-stream">([^<]*)<', page).group(1)
        store = rr.Store(path)
        try:
            lo, hi = store.span()
            times = [lo - 50, lo, lo + 0.5, lo + 0.4, lo + 0.6, lo + 17, lo + 199, lo + 199.5,
                     lo + 900, lo + 1999.4, lo + 2000, lo + 2100.5, hi, hi + 10]
            want = [store.sample_at(t) for t in times]
        finally:
            store.close()
        got = _node(_core() + "\n(async function () {\n" +
                    "  const data = await ReviewCore.unpack(" + json.dumps(b64) + ");\n" +
                    "  const s = new ReviewCore.Samples(data.samples);\n" +
                    "  const out = " + json.dumps(times) + ".map(t => s.sampleAt(t));\n" +
                    "  out.push(s.races(), s.n, s.carAt('3', " + repr(lo + 1950) + "));\n" +
                    "  process.stdout.write(JSON.stringify(out));\n})();\n")
        if got is None:
            return
        races, n, car = got[-3:]
        assert got[:-3] == want, "the page's sample at each time is the relay's /drivers/recording/at"
        assert n == 400 and races == [[0, 199], [200, 399]], (n, races)
        assert car == {"pit_stops": 0, "compound": "RM"}, car


def t_the_moments_name_the_start_each_pit_stop_dc_red_flag_and_the_final_lap():
    def row(entry, pits, compound):
        return {"entry": entry, "pit_stops": pits, "compound": compound}
    samples = [(1.0, {"state": "waiting", "rows": [row("A", 0, "RM"), row("B", 0, "RM")]}),
               (2.0, {"state": "racing", "rows": [row("A", 0, "RM"), row("B", 0, "RM")]}),
               (3.0, {"state": "racing", "rows": [row("A", 1, "RH"), row("B", 0, "RM")]}),
               (4.0, {"state": "final_lap", "rows": [row("A", 1, "RH"), row("B", 0, "RM")]}),
               (5.0, {"state": "final_lap", "rows": [row("A", 1, "RH"), row("B", 1, "RM")]}),
               (6.0, {"state": "finished", "rows": [row("A", 1, "RH"), row("B", 1, "RM")]})]
    events = [{"kind": "dc", "state": "confirmed", "entry": "B", "last_packet": 3.5},
              {"kind": "dc", "state": "dismissed", "entry": "A", "last_packet": 2.2},
              {"kind": "dc", "state": "confirmed", "entry": "A", "last_packet": 2.4, "withdrawn_by": "RC"},
              {"kind": "red_flag", "opened": 2.5}]
    b64 = rv.pack({"samples": rv.encode_samples(samples)})
    got = _node(_core() + "\n(async function () {\n" +
                "  const data = await ReviewCore.unpack(" + json.dumps(b64) + ");\n" +
                "  const s = new ReviewCore.Samples(data.samples);\n" +
                "  const m = s.moments(" + json.dumps(events) + ").map(x => [x.t, x.kind, x.entry || null, x.stop || null]);\n" +
                "  process.stdout.write(JSON.stringify(m));\n})();\n")
    if got is None:
        return
    assert got == [[2.0, "start", None, None], [2.5, "red_flag", None, None], [3.0, "pit", "A", 1],
                   [3.5, "dc", "B", None], [4.0, "final_lap", None, None], [5.0, "pit", "B", 1]], got
    page = race_review_page.PAGE
    assert 'id="h-moments"' in page and 'id="ticks"' in page, "the page lists the moments and marks them on the slider"


def t_the_review_marks_each_safety_car_phase_and_every_lap_driven_under_it():
    def doc(state, sc=None):
        d = {"state": state, "rows": [{"entry": "A", "pit_stops": 0, "compound": "RM"}]}
        if sc is not None:
            d["safety_car"] = sc
        return d
    samples = [(1.0, doc("waiting")), (2.0, doc("racing", None)), (3.0, doc("racing", True)),
               (4.0, doc("racing", "sc")), (5.0, doc("racing", None)), (6.0, doc("racing", "vsc")),
               (7.0, doc("racing", "sc")), (8.0, doc("final_lap", "sc"))]
    b64 = rv.pack({"samples": rv.encode_samples(samples)})
    laps = [[1.0, 2.5], [2.5, 3.5], [4.2, 4.8], [5.2, 5.8], [5.8, 6.5], [6.5, 8.0]]
    got = _node(_core() + "\n(async function () {\n" +
                "  const data = await ReviewCore.unpack(" + json.dumps(b64) + ");\n" +
                "  const s = new ReviewCore.Samples(data.samples);\n" +
                "  const ph = s.scPhases();\n" +
                "  const m = s.moments([]).filter(x => x.kind.startsWith('sc')).map(x => [x.t, x.kind, x.sc]);\n" +
                "  const l = " + json.dumps(laps) + ".map(x => ReviewCore.underSc(ph, x[0], x[1]));\n" +
                "  process.stdout.write(JSON.stringify([ph, m, l]));\n})();\n")
    if got is None:
        return
    phases, moments, under = got
    assert phases == [[3.0, 5.0, "sc"], [6.0, 7.0, "vsc"], [7.0, 8.0, "sc"]], \
        f"out from the first sample with it, in at the first without it or with the other kind: {phases}"
    assert moments == [[3.0, "sc", "sc"], [5.0, "sc_in", "sc"], [6.0, "sc", "vsc"], [7.0, "sc", "sc"]], \
        f"a switch to the other kind is no 'in', nor is the end of the recording: {moments}"
    assert under == [None, "SC", "SC", None, "VSC", "SC"], f"a lap that touches a phase carries its kind: {under}"
    page = race_review_page.PAGE
    assert '<option value="sc">Safety Car and VSC</option>' in page, "the moment filter offers the Safety Car"
    assert '$("sc").hidden = !s.safety_car;' in page, "the standings say when the Safety Car is out"
    assert 'time.prepend(el("span", "pill sc", under))' in page, "the lap table marks a Safety Car lap"

def t_an_old_recording_without_lap_times_still_gives_a_review():
    with tempfile.TemporaryDirectory() as d:
        path = make_event(d, races=1, cars=3, seconds=30, laps=False)
        got = rv.write(d, path)
        with open(got["path"], encoding="utf-8") as fh:
            data = _data_of(fh.read())
        assert data["laps"] is None and len(rv.decode_samples(data["samples"])) == 30, data["laps"]
        with open(got["path"], encoding="utf-8") as fh:
            assert "Race recording of 2026-12-05 18:00 UTC" in fh.read(), "without a title the page names its recording"
        assert "This recording was made before lap times were recorded." in race_review_page.PAGE


def t_the_page_loads_nothing_and_escapes_its_title():
    with tempfile.TemporaryDirectory() as d:
        path = make_event(d, races=1, cars=2, seconds=5)
        _audit(d)
        page = rv.render(rv.payload(path, title='<img src=x onerror=alert(1)> __DATA__ "Spa"'))
        assert "<img" not in page and "&lt;img src=x" in page, "the title is text"
        assert "Content-Security-Policy" in page and "default-src 'none'" in page
        page = rv.render(rv.payload(path, title="Spa"))
        for bad in ("http:", "https:", "//cdn", "fetch(", "XMLHttpRequest", "import(", " src=", " href=",
                    "<link", "@import", "url("):
            assert bad not in page, f"the page loads nothing: {bad}"
        assert page.count("<script") == 3 and page.count("</script>") == 3, \
            "data, core and page scripts only, and a log line never closes one"


def t_the_review_copies_into_the_folder_and_a_missing_one_only_warns():
    with tempfile.TemporaryDirectory() as d:
        runtime = os.path.join(d, "runtime", "erf")
        os.makedirs(runtime)
        path = make_event(runtime, races=1, cars=2, seconds=5)
        share = os.path.join(d, "Shared drive", "Stewards")
        os.makedirs(share)
        assert rv.set_folder(runtime, share) == share and rv.folder(runtime) == share
        got = rv.write(runtime, path)
        assert got["copy"] == os.path.join(share, "race-review-20261205-180000.html") and not got["warning"], got
        with open(got["copy"], encoding="utf-8") as a, open(got["path"], encoding="utf-8") as b:
            assert a.read() == b.read(), "the copy is the same file"
        shutil.rmtree(share)
        got = rv.write(runtime, path)
        assert got["copy"] is None and "missing" in got["warning"] and got["path"] in got["warning"], got
        assert os.path.isfile(got["path"]) and not os.path.exists(share), "a missing folder is never created"
        os.makedirs(share)
        real = rv._write_text

        def refuse(target, text, where):
            if where == share:
                raise PermissionError("denied")
            real(target, text, where)
        rv._write_text = refuse
        try:
            got = rv.write(runtime, path)
        finally:
            rv._write_text = real
        assert got["copy"] is None and "not writable" in got["warning"] and os.path.isfile(got["path"]), got
        listed = rv.listing(runtime)
        assert listed["folder"] == share and listed["folder_ok"], listed
        assert listed["items"][0]["recording"] == os.path.basename(path), listed
        assert listed["items"][0]["review"] == "race-review-20261205-180000.html" and listed["items"][0]["size"] > 0
        assert rv.review_path(runtime, "race-review-20261205-180000.html") == got["path"]
        for bad in ("../x.html", "race-review-20261205-180001.html", "profile.env", None):
            assert rv.review_path(runtime, bad) is None, bad
        assert rv.set_folder(runtime, "") == "" and rv.folder(runtime) == ""
        for bad in ("relative/folder", "/tmp/a\nb"):
            try:
                rv.set_folder(runtime, bad)
            except ValueError:
                continue
            raise AssertionError(f"accepted {bad!r}")


def t_the_folder_never_travels_with_a_profile():
    with tempfile.TemporaryDirectory() as d:
        pdir = os.path.join(d, "profiles", "erf")
        os.makedirs(pdir)
        with open(os.path.join(pdir, "profile.env"), "w", encoding="utf-8") as fh:
            fh.write("NAME=ERF\n")
        runtime = os.path.join(d, "runtime", "erf")
        os.makedirs(runtime)
        rv.set_folder(runtime, os.path.join(d, "here"))
        bundle = profile_io.export_profile("erf", {"profile_dir": pdir, "graphics": None, "media": None,
                                                   "brands": None}, False, os.path.join(d, "out.zip"))
        with zipfile.ZipFile(bundle) as zf:
            assert not [n for n in zf.namelist() if rv.SETTINGS in n], zf.namelist()
        crafted = os.path.join(d, "crafted.zip")
        with zipfile.ZipFile(bundle) as src, zipfile.ZipFile(crafted, "w") as zf:
            for item in src.infolist():
                zf.writestr(item, src.read(item))
            zf.writestr("profile/" + rv.SETTINGS, json.dumps({"folder": "/elsewhere"}))
        roots = {"profiles_root": os.path.join(d, "p2"), "runtime_root": os.path.join(d, "r2")}
        try:
            profile_io.import_profile(crafted, roots)
        except ValueError:
            pass  # a bundle with stray files may be refused, which is fine too
        assert rv.folder(os.path.join(roots["runtime_root"], "erf")) == "", "an import never sets the folder"
        profile_io.import_profile(bundle, {"profiles_root": os.path.join(d, "profiles"),
                                           "runtime_root": os.path.join(d, "runtime")}, force=True)
        assert rv.folder(runtime) == os.path.join(d, "here"), "an import over the profile keeps this machine's folder"


def t_without_new_event_lines_the_audit_is_the_recordings_own_time_span():
    with tempfile.TemporaryDirectory() as d:
        make_event(d, races=1, cars=2, seconds=60, start=START - 86400,
                   name="race-recording-20261204-180000.sqlite")
        path = make_event(d, races=1, cars=2, seconds=60)
        with open(os.path.join(d, rv.AUDIT), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": START - 7 * 86400, "who": "rc:Anna", "action": "quali_lap",
                                 "entry": "#7", "ms": 90000}) + "\n")
            for ts in (START - 86400 + 30, START - 3600, START, START + 30, START + 59, START + 61):
                fh.write(json.dumps({"ts": ts, "who": "rc", "action": "correct"}) + "\n")
        data = rv.payload(path)
        assert [r["ts"] for r in data["audit"]] == [START, START + 30, START + 59], \
            f"only lines between the first and the last sample, never a week-old quali lap: {data['audit']}"


def t_recordings_sort_by_their_stamp_then_their_number():
    with tempfile.TemporaryDirectory() as d:
        for n in ("race-recording-20261205-180000-2.sqlite", "race-recording-20261205-180000.sqlite",
                  "race-recording-20261205-180000-10.sqlite", "race-recording-20261204-230000-3.sqlite"):
            open(os.path.join(d, n), "w").close()
        got = [i["recording"] for i in rv.listing(d)["items"]]
        assert got == ["race-recording-20261205-180000-10.sqlite", "race-recording-20261205-180000-2.sqlite",
                       "race-recording-20261205-180000.sqlite", "race-recording-20261204-230000-3.sqlite"], got


def t_a_relay_pause_inside_a_race_keeps_one_race():
    with tempfile.TemporaryDirectory() as d:
        path = make_event(d, races=1, cars=3, seconds=40)
        store = rr.Store(path)
        try:
            store.add_race_start(START)
            last = store.span()[1]
            store.add_sample(last + 180, {"state": "finished", "red_flag": None, "rows": []})
        finally:
            store.close()
        old = make_event(d, races=1, cars=3, seconds=40, name="race-recording-20261205-190000.sqlite")
        store = rr.Store(old)
        try:
            store.add_sample(store.span()[1] + 180, {"state": "finished", "red_flag": None, "rows": []})
        finally:
            store.close()
        got = []
        for p in (path, old):
            b64 = rv.pack(rv.payload(p))
            got.append(_node(_core() + "\n(async function () {\n" +
                             "  const data = await ReviewCore.unpack(" + json.dumps(b64) + ");\n" +
                             "  const s = new ReviewCore.Samples(data.samples, data.race_starts);\n" +
                             "  process.stdout.write(JSON.stringify(s.races()));\n})();\n"))
        if got[0] is None:
            return
        assert got[0] == [[0, 40]], f"the recording's race start rules, a 3 min pause is no new race: {got[0]}"
        assert got[1] == [[0, 39], [40, 40]], f"an old recording splits at a pause over 2 min: {got[1]}"


def t_the_best_lap_is_the_fastest_valid_one():
    laps = [{"ms": 80000, "valid": False}, {"ms": 85000, "valid": True}, {"ms": 84000},
            {"ms": 86000, "valid": True}]
    got = _node(_core() + "\nprocess.stdout.write(JSON.stringify([" +
                "ReviewCore.bestLap(" + json.dumps(laps) + "), ReviewCore.bestLap(" +
                json.dumps([{"ms": 80000}, {"ms": 81000}]) + ")]));\n")
    if got is None:
        return
    assert got == [85000, None], f"an invalid lap is never best, laps without a verdict mark none: {got}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
