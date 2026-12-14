#!/usr/bin/env python3
"""Chapter states of a record run (#1427): what is saved before a chapter and taken back by
a run that records from it. Nothing is spawned.
Run: python3 tests/test_event_sim_chapters.py"""
import atexit
import inspect
import json
import os
import shutil
import sqlite3
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(SIM, "fakes"), os.path.join(ROOT, "src", "scripts")):
    sys.path.insert(0, _p)
import chapters  # noqa: E402
import chat_sim  # noqa: E402
import engine  # noqa: E402
import event_sim  # noqa: E402
import league_sim  # noqa: E402
import obs_state  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402
import sheet_sim  # noqa: E402
import stack  # noqa: E402
import webhook_sink  # noqa: E402
import roles.builtin  # noqa: E402
import roles.drivers  # noqa: E402

REG = roles.default_registry()
POSIX = os.name != "nt"     # Windows keeps no POSIX modes


def _tmp():
    path = tempfile.mkdtemp(prefix="event-sim-chapters-")
    atexit.register(shutil.rmtree, path, True)
    return path


def _write(path, text="x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += max(s, 0.001)


class Rec(roles.Role):
    kind = "rec"
    log = []

    def act_go(self, args):
        Rec.log.append((self.name, args.get("n")))
        return {"n": args.get("n")}


class Keeper(roles.Role):
    """A role that keeps a value, or refuses to be kept."""
    kind = "keeper"
    value = None

    def act_set(self, args):
        self.value = args["v"]

    def saved(self):
        if self.value == "moving":
            raise roles.NotSaveable("it moves")
        return {"v": self.value}

    def restore(self, doc):
        self.value = doc["v"]


def _reg():
    return dict(REG, rec=Rec, keeper=Keeper)


def _scn(steps, name="t"):
    return scenario.from_dict({"step": steps}, _reg(), name=name)


STEPS = [{"id": "a", "role": "rec", "do": "go", "args": {"n": 1}},
         {"id": "b", "at": "after:a+2s", "role": "rec", "do": "go", "args": {"n": 2},
          "chapter": "Two", "caption": "the second"},
         {"id": "c", "at": "after:b+1s", "role": "rec", "do": "go", "args": {"n": "${b.n}"}},
         {"id": "d", "at": "after:c", "role": "rec", "do": "go", "args": {"n": 4},
          "chapter": "Three", "caption": "the third"}]


def _engine(steps=STEPS, clock=None):
    clock = clock or Clock()
    return engine.Engine(_scn(steps), engine.RunContext(), {}, registry=_reg(), clock=clock, sleep=clock.sleep)


# -- the scenario's chapters ---------------------------------------------------------
def t_chapters_are_numbered_from_one_in_file_order():
    scn = _scn(STEPS)
    assert chapters.chapters(scn) == [(1, "b", "Two"), (2, "d", "Three")], chapters.chapters(scn)
    assert chapters.chapter_of(scn, "d") == 2
    assert chapters.chapter_of(scn, "c") is None, "a step that opens no chapter has no number"
    assert chapters.state_dir("/r", 2) == os.path.join("/r", "states", "02")


# -- the engine ------------------------------------------------------------------------
def t_the_engine_saves_before_each_chapter_with_the_steps_that_ran():
    eng = _engine()
    seen = []
    eng.on_chapter = lambda step: seen.append((step.id, sorted(eng.results), round(eng.now(), 1)))
    Rec.log = []
    eng.run()
    assert [s[0] for s in seen] == ["b", "d"], seen
    assert seen[0][1] == ["a"], f"chapter b is saved before it runs, with only a done: {seen[0]}"
    assert seen[1][1] == ["a", "b", "c"], seen[1]
    assert seen[0][2] >= 2.0, f"b's state is taken once its trigger fired, 2 s after a: {seen[0]}"


def t_an_engine_told_to_stop_before_a_chapter_saves_it_and_stops():
    eng = _engine()
    eng.stop_before = "d"
    seen = []
    eng.on_chapter = lambda step: seen.append(step.id)
    Rec.log = []
    data = eng.run()
    assert seen == ["b", "d"], f"d's state is still saved, for the next run to start from: {seen}"
    assert [s["id"] for s in data["steps"]] == ["a", "b", "c"], data["steps"]
    assert data["stopped_before"] == "d", data.get("stopped_before")
    assert _engine().run().get("stopped_before") is None, "a run to the end names no stop"


def t_the_stop_is_the_step_that_opens_the_next_chapter():
    scn = _scn(STEPS)
    assert [event_sim.chapter_opener(scn, n) for n in (1, 2, 3)] == ["b", "d", None]


def t_a_resumed_engine_runs_only_the_steps_after_the_seam_on_the_old_clock():
    first = _engine()
    states = {}
    first.on_chapter = lambda step: states.setdefault(step.id, {"t": first.now(), "results": first.saved_results()})
    Rec.log = []
    first.run()
    saved = json.loads(json.dumps(states["b"]))     # as state.json carries it
    Rec.log = []
    again = _engine()
    prepared = []
    data = again.run(resume=saved, prepare=lambda: prepared.append(round(again.now(), 1)))
    assert [n for _, n in Rec.log] == [2, 2, 4], f"a ran before the seam; c reads b's new result: {Rec.log}"
    assert [s["id"] for s in data["steps"]] == ["b", "c", "d"], data["steps"]
    assert prepared == [round(saved["t"], 1)], f"prepare runs once the clock stands at the seam: {prepared}"
    b = next(s for s in data["steps"] if s["id"] == "b")
    assert b["started"] >= saved["t"], f"the resumed clock goes on from the seam: {b['started']} < {saved['t']}"


def t_saved_results_hold_what_later_steps_read_and_nothing_heavy():
    eng = _engine()
    Rec.log = []
    eng.run()
    keys = set(eng.saved_results()[0])
    assert keys == set(engine.SAVED_RESULT_KEYS), keys
    assert "actions" not in keys and "snapshots" not in keys, "diagnostics stay in the report"


# -- the app home ------------------------------------------------------------------------
def t_the_home_copy_keeps_the_event_and_leaves_rebuilt_files_out():
    home, out = _tmp(), _tmp()
    run = os.path.join(home, "runtime", "demo")
    _write(os.path.join(home, "profiles", "demo", "profile.env"), "NAME=Demo\n")
    _write(os.path.join(run, "driver-race-actions.json"), "{}")
    _write(os.path.join(run, "graphics", "big.png"))
    _write(os.path.join(run, "media", "intro.mp4"))
    _write(os.path.join(run, "logs", "relay.log"))
    _write(os.path.join(home, "runtime", "relay.pid"), "123")
    _write(os.path.join(home, "runtime", "relay.started"), "then")
    _write(os.path.join(home, "runtime", "gt7", "signatures.json"), "{}")
    db = os.path.join(run, "race-recording-1.sqlite")
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("create table t (v)")
    con.execute("insert into t values (42)")
    con.commit()                                     # still open: the rows sit in the WAL
    chapters.copy_home(home, out)
    con.close()
    got = {os.path.relpath(os.path.join(r, f), out) for r, _, fs in os.walk(out) for f in fs}
    assert os.path.join("runtime", "demo", "driver-race-actions.json") in got, got
    assert os.path.join("profiles", "demo", "profile.env") in got, got
    assert os.path.join("runtime", "gt7", "signatures.json") in got, got
    for left in ("graphics", "media", "logs", "relay.pid", "relay.started", "-wal", "-shm"):
        assert not any(left in g for g in got), f"{left} stays out of a state: {got}"
    copy = sqlite3.connect(os.path.join(out, "runtime", "demo", "race-recording-1.sqlite"))
    tables = [r[0] for r in copy.execute("select name from sqlite_master where type = 'table'")]
    rows = copy.execute("select v from t").fetchall() if "t" in tables else []
    copy.close()
    assert rows == [(42,)], f"the backup takes rows still in the WAL: {tables} {rows}"


def t_a_restored_home_overlays_the_fresh_one():
    saved, home = _tmp(), _tmp()
    _write(os.path.join(saved, "runtime", "demo", "timer.json"), "old")
    _write(os.path.join(home, "runtime", "demo", "timer.json"), "fresh")
    _write(os.path.join(home, "runtime", "demo", "graphics", "g.png"), "kept")
    chapters.restore_home(saved, home)
    with open(os.path.join(home, "runtime", "demo", "timer.json"), encoding="utf-8") as fh:
        assert fh.read() == "old"
    assert os.path.isfile(os.path.join(home, "runtime", "demo", "graphics", "g.png")), "the run's own graphics stay"


def t_a_later_resume_moves_the_wall_clock_stamps_by_the_time_since_the_save():
    d = _tmp()
    _write(os.path.join(d, "timer.json"), json.dumps({"end": 1000.0, "duration": 600, "remaining": None,
                                                      "visible": True, "updated": 400.0}))
    _write(os.path.join(d, "driver-invite.json"), json.dumps({"id": "i", "created": 300.0, "key": "k"}))
    _write(os.path.join(d, "on-air.json"), json.dumps({"stint": 2, "alive": 450.0}))
    chapters.shift_stamps(d, 86400.0)
    with open(os.path.join(d, "timer.json"), encoding="utf-8") as fh:
        timer = json.load(fh)
    assert (timer["end"], timer["updated"], timer["duration"]) == (87400.0, 86800.0, 600), \
        f"a running race timer shows the time it had left at the seam: {timer}"
    with open(os.path.join(d, "driver-invite.json"), encoding="utf-8") as fh:
        assert json.load(fh)["created"] == 86700.0, "the event is as old as it was at the seam"
    with open(os.path.join(d, "on-air.json"), encoding="utf-8") as fh:
        assert json.load(fh) == {"stint": 2, "alive": 86850.0}
    _write(os.path.join(d, "timer.json"), json.dumps({"end": None, "remaining": 300, "updated": 400.0}))
    chapters.shift_stamps(d, 10.0)
    with open(os.path.join(d, "timer.json"), encoding="utf-8") as fh:
        assert json.load(fh) == {"end": None, "remaining": 300, "updated": 410.0}, "no end stays no end"
    chapters.shift_stamps(_tmp(), 10.0)     # a runtime without these files


def t_a_later_resume_moves_the_kept_race_state_onto_the_new_relays_clock():
    import test_race_restart as rr
    day = 86400.0

    def restored(gap, seam=None, red=False):
        race = rr._Race()
        race.change()
        if red:
            race.svc.red_flag("rc:Anna")
            race.drive(3)
            race.svc.release("rc:Anna")
            race.drive(10)
        race.quiet(8, restart=True, gap=gap, seam=seam)
        race.svc.tick()
        hist = {n: list(e.cts) for n, e in race.svc._race._entries.items()}
        return (race.svc._race.state(0.0), race.svc._race.crash_state(0.0), hist), race

    def shift(d):
        chapters.move_to_now(0.0, day, d)
    want, _ = restored(0.0, red=True)
    got, _ = restored(day, shift, red=True)
    assert got[1] is not None and got[1] == want[1], \
        f"a released red flag's crash comes back on the new clock:\n got {got[1]}\nwant {want[1]}"
    assert got[0] == want[0], "so does the counting state after it"
    want, _ = restored(0.0)
    got, race = restored(day, shift)
    assert all(len(h) > 5 for h in want[2].values()), f"the restart keeps a distance history: {want[2]}"
    assert got[2] == want[2], "so does the kept distance history"
    assert got == want, "a seam a day later restores every race time as a seam right away would"
    race.drive(30)
    assert {r["entry"]: r["status"] for r in race.svc.standings()["entries"]} == \
        {"A": "racing", "B": "racing", "C": "racing", "E": "racing"}, "the field races on after the seam"
    chapters.move_to_now(0.0, day, _tmp())      # a runtime without a recording


def t_a_later_resume_moves_the_sheets_timer_too():
    rows = [["Field", "Value"], ["Race End (UTC)", "2026-12-10T21:00:00.000Z"], ["Duration", "1:00:00"],
            ["Visible", "TRUE"], ["Updated (UTC)", "2026-12-10T20:00:00Z"], ["Remaining", ""]]
    got = chapters.shift_timer_tab(rows, 3600.0)
    assert got[1] == ["Race End (UTC)", "2026-12-10T22:00:00Z"], got[1]
    assert got[4] == ["Updated (UTC)", "2026-12-10T21:00:00Z"], got[4]
    assert got[2:4] == rows[2:4] and got[5] == rows[5], "durations and flags stay"
    assert rows[1][1] == "2026-12-10T21:00:00.000Z", "the saved rows are not changed in place"
    assert chapters.shift_timer_tab([["Race End (UTC)", ""]], 5.0) == [["Race End (UTC)", ""]]


class _Sheet:
    def __init__(self, tabs):
        self.tabs = tabs

    def tab(self, name):
        return self.tabs.get(name)

    def set_tab(self, name, rows):
        self.tabs[name] = rows


def t_a_resume_moves_runtime_channels_and_timer_tab_by_the_time_since_the_save():
    d, ch = _tmp(), _tmp()
    _write(os.path.join(d, "on-air.json"), json.dumps({"stint": 1, "alive": 100.0}))
    _write(os.path.join(ch, "comms1.json"), json.dumps({"status": "live", "cuts": [90.0],
                                                         "stall": {"at": 90.0, "until": 130.0}, "freeze": None}))
    sheet = _Sheet({"Timer": [["Updated (UTC)", "1970-01-01T00:01:40Z"]]})
    assert chapters.move_to_now(100.0, 160.0, d, ch, sheet) == 60.0
    with open(os.path.join(d, "on-air.json"), encoding="utf-8") as fh:
        assert json.load(fh)["alive"] == 160.0
    with open(os.path.join(ch, "comms1.json"), encoding="utf-8") as fh:
        got = json.load(fh)
    assert got["stall"] == {"at": 150.0, "until": 190.0}, f"a stall running at the seam runs on: {got}"
    assert got["cuts"] == [90.0] and got["freeze"] is None, got
    assert sheet.tabs["Timer"] == [["Updated (UTC)", "1970-01-01T00:02:40Z"]], sheet.tabs
    assert chapters.move_to_now(200.0, 160.0, d, ch, sheet) == 0.0, "a clock behind the save moves nothing"
    with open(os.path.join(d, "on-air.json"), encoding="utf-8") as fh:
        assert json.load(fh)["alive"] == 160.0


def t_the_stack_moves_the_stamps_just_before_the_relay_starts():
    src = inspect.getsource(stack.Stack.start)
    moved, relay = src.find("chapters.move_to_now("), src.find('"relay", "run"')
    assert 0 < moved < relay, "the stack shifts the restored stamps right before it starts the relay"
    assert src.count("chapters.move_to_now(") == 1, "the stamps move once"


def t_the_relay_comes_back_in_the_mode_and_stint_it_had():
    d = _tmp()
    assert chapters.resume_args(d) == [], "no on-air record: a plain start"
    for doc, want in (({"mode": "qualifying", "stint": 1}, ["--qualifying"]),
                      ({"mode": "race", "stint": 3}, ["--stint", "3"]),
                      ({"mode": "race", "stint": True}, []), ({"mode": "race"}, []), ([1], [])):
        _write(os.path.join(d, "on-air.json"), json.dumps(doc))
        assert chapters.resume_args(d) == want, (doc, chapters.resume_args(d))


# -- the fakes ---------------------------------------------------------------------------
def t_the_sheet_takes_back_its_tabs_writes_and_keys():
    a = sheet_sim.Sheet({"Schedule": [["Stint", "Link"], ["1", "sim://x"]]}, stream_keys={"P1": "k1"})
    a.set_tab("Timer", [["End"], ["123"]])
    a._writes.append({"seq": 1, "action": "set_timer"})
    a.write_seq = 1
    b = sheet_sim.Sheet({"Schedule": [["Stint"]]}, stream_keys={"P1": "other"})
    b.load_state(json.loads(json.dumps(a.state())))
    assert b.tab("Schedule") == a.tab("Schedule") and b.tab("Timer") == [["End"], ["123"]]
    assert b.writes() == a.writes() and b.write_seq == 1
    assert b.stream_keys == {"P1": "k1"}, "the Part keys of the saved run, which the relay already read"


def t_the_sink_league_and_chat_take_back_their_state():
    sink = webhook_sink.WebhookSink()
    sink._messages.append({"seq": 1, "text": "Comms 2 submitted"})
    sink.seq = 1
    other = webhook_sink.WebhookSink()
    other.load_state(json.loads(json.dumps(sink.state())))
    assert other.count("submitted") == 1 and other.seq == 1, "a later webhook.count counts the earlier ones"

    league = league_sim.LeagueSim(key="a")
    league.results[("REF", "leg-1")] = {"ref": "REF", "race": "leg-1"}
    league._answered[("REF", "leg-1")] = 2
    league._calls.append({"seq": 1, "call": "result"})
    league.seq = 1
    copy = league_sim.LeagueSim(key="b")
    copy.load_state(json.loads(json.dumps(league.state())))
    assert copy.results == league.results and copy._answered == {("REF", "leg-1"): 2}
    assert copy.calls() == league.calls() and copy.key == "b", "the new run keeps its own key"

    clock = Clock()
    chat = chat_sim.ChatSim(clock=clock)
    clock.t += 45
    later = Clock()
    later.t = 5000.0
    resumed = chat_sim.ChatSim(clock=later)
    resumed.load_state(json.loads(json.dumps(chat.state())))
    assert resumed.released() == chat.released() == 3, "the chat goes on where it was, not from its start"


# -- OBS ---------------------------------------------------------------------------------
def _obs():
    with open(stack.COLLECTION, encoding="utf-8") as fh:
        return obs_state.ObsState(json.load(fh))


def t_obs_is_put_back_as_the_state_saw_it():
    a = _obs()
    snap = a.snapshot()
    scenes = [s for s in snap["scene_order"] if snap["scenes"][s]]
    program = scenes[-1]
    item = snap["scenes"][program][0]
    a.request("SetCurrentProgramScene", {"sceneName": program})
    a.request("SetSceneItemEnabled", {"sceneName": program, "sceneItemId": item["id"],
                                      "sceneItemEnabled": not item["enabled"]})
    name = next(iter(snap["inputs"]))
    a.request("SetInputMute", {"inputName": name, "inputMuted": not snap["inputs"][name]["muted"]})
    a.request("StartStream", {})
    doc = json.loads(json.dumps(chapters.obs_doc(a.snapshot())))
    assert not any("settings" in i for i in doc["inputs"].values()), "settings name the old run's ports"
    b = _obs()
    for kind, data in chapters.obs_requests(doc, b.snapshot()):
        b.request(kind, data)
    want, got = a.snapshot(), b.snapshot()
    assert got["scene"] == program, got["scene"]
    assert got["scenes"] == want["scenes"], "every item's visibility comes back"
    assert got["inputs"][name]["muted"] == want["inputs"][name]["muted"]
    assert got["stream"]["active"], "a run that streamed at the seam streams again"
    assert chapters.obs_requests(doc, got) == [], "an OBS in the saved state needs no request"


def t_obs_requests_skip_what_the_running_collection_lacks():
    snap = _obs().snapshot()
    doc = chapters.obs_doc(snap)
    doc["items"].append(["No Such Scene", 1, True])
    doc["inputs"]["No Such Input"] = {"muted": True, "volume_db": 0.0}
    doc["program"] = "No Such Scene"
    assert chapters.obs_requests(doc, snap) == [], chapters.obs_requests(doc, snap)


def t_a_restore_leaves_the_feed_pair_to_the_restarted_relay():
    snap = _obs().snapshot()
    doc = chapters.obs_doc(snap)
    ids = {(sc, i["source"]): i["id"] for sc, items in snap["scenes"].items() for i in items}
    flip = {("Stint", ids[("Stint", "Feed A")]): False, ("Stint", ids[("Stint", "Feed B")]): True}
    doc["items"] = [[sc, i, flip.get((sc, i), not on if (sc, i) == ("Stint", ids[("Stint", "Standby Cover")]) else on)]
                    for sc, i, on in doc["items"]]
    doc["inputs"]["Feed A"]["muted"] = not snap["inputs"]["Feed A"]["muted"]
    every = chapters.obs_requests(doc, snap)
    kept = chapters.obs_requests(doc, snap, keep=("Feed A", "Feed B"))
    touched = lambda reqs: {(d.get("sceneName"), d.get("sceneItemId"), d.get("inputName")) for _k, d in reqs}
    feed_items = {("Stint", ids[("Stint", "Feed A")], None), ("Stint", ids[("Stint", "Feed B")], None),
                  (None, None, "Feed A")}
    assert feed_items <= touched(every), every
    assert not feed_items & touched(kept), f"the relay shows its on-air feed itself: {kept}"
    assert ("Stint", ids[("Stint", "Standby Cover")], None) in touched(kept), "the rest is put back"


def t_a_restore_with_a_relay_sets_the_feeds_to_close_when_inactive_as_relay_start_does():
    class Obs:
        def __init__(self):
            self.state = _obs()

    for relay_up, expect in ((True, True), (False, None)):
        st = object.__new__(stack.Stack)
        st.obs = Obs()
        snap = st.obs.state.snapshot()
        st.restore = ("dir", {"relay_up": relay_up, "obs": chapters.obs_doc(snap)})
        st.restore_obs(st.restore[1]["obs"])
        got = {name: st.obs.state.snapshot()["inputs"][name]["settings"].get("close_when_inactive")
               for name in ("Feed A", "Feed B")}
        if expect:
            assert got == {"Feed A": True, "Feed B": True}, \
                f"OBS lets go of the off-air feed after a restart, as after relay start: {got}"
        else:
            assert True not in got.values(), f"no relay started, nothing set: {got}"


def t_a_restore_shows_the_relays_on_air_feed_once_obs_is_up():
    asked = []

    def get(base, path, **_kw):
        asked.append((base, path))
        return 200, {"ok": True, "feed": "A"}

    st = object.__new__(stack.Stack)
    st.urls = {"relay": "http://127.0.0.1:1"}
    st.restore = ("dir", {"relay_up": True})
    st.align_feeds(get=get)
    assert asked == [("http://127.0.0.1:1", "/obs/stint/live")], \
        f"a real OBS starts after the relay, so the relay's own STINT shows its on-air feed: {asked}"

    asked.clear()
    st.restore = ("dir", {"relay_up": False})
    st.align_feeds(get=get)
    assert asked == [], "no relay started, nothing to show"

    st.restore = ("dir", {"relay_up": True})
    try:
        st.align_feeds(get=lambda *_a, **_k: (503, {"ok": False, "error": "obs refused"}))
    except chapters.StateError as exc:
        assert "obs refused" in str(exc), exc
    else:
        raise AssertionError("a refused STINT is a StateError, not a silent wrong picture")


def t_the_stack_aligns_the_feeds_after_a_real_obs_started():
    src = inspect.getsource(stack.Stack.start)
    assert "self.align_feeds()" in src, "the restore shows the relay's on-air feed"
    assert src.index("self.obs.start()") < src.index("self.align_feeds()"), \
        "only an OBS that runs can take the relay's STINT"


def t_a_restored_collection_starts_obs_with_the_saved_feed_in_the_picture():
    snap = _obs().snapshot()
    doc = chapters.obs_doc(snap)
    flip = {("Stint", 1): False, ("Stint", 2): True}
    doc["items"] = [[sc, i, flip.get((sc, i), on)] for sc, i, on in doc["items"]]
    with open(stack.COLLECTION, encoding="utf-8") as fh:
        collection = json.load(fh)
    before = json.dumps(collection, sort_keys=True)
    fresh = obs_state.ObsState(chapters.collection_with_items(collection, doc)).snapshot()
    stint = {i["source"]: i["enabled"] for i in fresh["scenes"]["Stint"]}
    assert (stint["Feed A"], stint["Feed B"]) == (False, True), \
        "OBS shows the saved feed from its first moment, before the relay first reads it"
    assert not [r for r in chapters.obs_requests(doc, fresh) if r[0] == "SetSceneItemEnabled"], \
        "no item is left to set"
    assert json.dumps(collection, sort_keys=True) == before, "the collection given is not changed"


# -- the timeline --------------------------------------------------------------------------
def t_the_film_keeps_the_old_recording_up_to_the_seam_and_the_new_one_after():
    old = {"scenario": "full", "steps": [{"id": "a", "start": 0.0}, {"id": "b", "start": 50.0},
                                         {"id": "c", "start": 70.0}],
           "recordings": [{"view": "director", "kind": "page", "file": "p/old.webm", "start": -2.0},
                          {"view": "driver", "kind": "page", "file": "p/d.webm", "start": 10.0, "end": 20.0},
                          {"view": "program", "kind": "program", "file": "program/old.mkv", "start": 0.5},
                          {"view": "viewer", "kind": "page", "file": "p/late.webm", "start": 60.0}],
           "shots": [{"view": "director", "start": 5.0, "end": 6.0}, {"view": "director", "start": 65.0, "end": 66.0}]}
    new = {"scenario": "full", "intro": {"title": "x"},
           "steps": [{"id": "b", "start": 50.2}, {"id": "c", "start": 61.0}],
           "recordings": [{"view": "director", "kind": "page", "file": "p/new.webm", "start": 50.0}],
           "shots": [{"view": "director", "start": 58.0, "end": 59.0}],
           "navigations": [{"view": "director", "start": 50.0, "end": 51.5}]}
    old["navigations"] = [{"view": "viewer", "start": 3.0, "end": 4.0}, {"view": "viewer", "start": 62.0, "end": 63.0}]
    got = chapters.merge_timeline(old, new, 50.0, {"a"})
    assert [s["id"] for s in got["steps"]] == ["a", "b", "c"], got["steps"]
    assert next(s for s in got["steps"] if s["id"] == "c")["start"] == 61.0, "the new run's steps replace the old"
    rec = {r["file"]: r for r in got["recordings"]}
    assert rec["p/old.webm"]["end"] == 50.0, "a page open at the seam ends there"
    assert rec["program/old.mkv"]["end"] == 50.0, "so does the old program"
    assert rec["p/d.webm"]["end"] == 20.0, "a page closed before the seam keeps its end"
    assert "p/late.webm" not in rec, "a recording the old run started after the seam is not in the film"
    assert rec["p/new.webm"]["start"] == 50.0 and "end" not in rec["p/new.webm"]
    assert [s["start"] for s in got["shots"]] == [5.0, 58.0], got["shots"]
    assert [n["start"] for n in got["navigations"]] == [3.0, 50.0], \
        f"the page loads before the seam and after it both reach the film: {got['navigations']}"
    assert got["intro"] == {"title": "x"}, "the film's texts come from the current scenario"


def t_a_view_open_at_the_seam_plays_on_until_its_new_recording_starts():
    old = {"steps": [], "recordings": [
        {"view": "director", "kind": "page", "file": "p/a.webm", "start": 0.0},
        {"view": "producer", "kind": "page", "file": "p/b.webm", "start": 0.0, "end": 50.1},
        {"view": "program", "kind": "program", "file": "program/a.mkv", "start": 0.0},
        {"view": "viewer", "kind": "page", "file": "p/c.webm", "start": 0.0}]}
    new = {"steps": [], "recordings": [
        {"view": "director", "kind": "page", "file": "p/d.webm", "start": 50.3},
        {"view": "producer", "kind": "page", "file": "p/e.webm", "start": 50.4},
        {"view": "program", "kind": "program", "file": "program/b.mkv", "start": 51.0},
        {"view": "viewer", "kind": "page", "file": "p/f.webm", "start": 50.0 + chapters.SEAM_BRIDGE_S + 1}]}
    ends = {r["file"]: r.get("end") for r in chapters.merge_timeline(old, new, 50.0, set())["recordings"]}
    assert ends["p/a.webm"] == 50.3, f"no gap on the stage while the page reopens: {ends}"
    assert ends["program/a.mkv"] == 51.0, ends
    assert ends["p/b.webm"] == 50.1, "a page that closed in the gap keeps its own end"
    assert ends["p/c.webm"] == 50.0, "a view that comes back much later is off the stage meanwhile"


def t_a_resumed_run_writes_the_merged_timeline_and_keeps_the_old_one():
    d = _tmp()
    old = {"scenario": "t", "steps": [{"id": "a", "role": "rec", "action": "go", "status": "ok",
                                       "start": 0.0, "acted": 0.0, "end": 0.0}],
           "recordings": [{"view": "rec", "kind": "page", "file": "pages/rec/1.webm", "size": None, "start": 0.0}]}
    with open(os.path.join(d, "timeline.json"), "w", encoding="utf-8") as fh:
        json.dump(old, fh)
    eng = _engine()
    Rec.log = []
    states = {}
    eng.on_chapter = lambda step: states.setdefault(step.id, {"t": eng.now(), "results": eng.saved_results()})
    eng.run()
    again = _engine()
    resumed = dict(states["b"], chapter=1)
    again.run(resume=resumed)
    import record
    path = event_sim.write_timeline(record.Recorder(d), again, lambda v: v, resumed=resumed)
    with open(path, encoding="utf-8") as fh:
        got = json.load(fh)
    assert [s["id"] for s in got["steps"]] == ["a", "b", "c", "d"], got["steps"]
    assert got["recordings"][0]["end"] == round(states["b"]["t"], 3), got["recordings"]
    with open(os.path.join(d, "timeline-before-chapter-01.json"), encoding="utf-8") as fh:
        assert json.load(fh) == old, "the timeline before the re-recording stays beside it"


# -- roles and states ----------------------------------------------------------------------
def _state_doc(scn_name="t", step="b", roles_doc=None, results=()):
    return {"scenario": scn_name, "chapter": 1, "step": step, "t": 2.0, "results": list(results),
            "roles": roles_doc or {}, "secret": "s", "fakes": {}, "obs": {}}


def _save(record_dir, doc, number=1):
    chapters.write_state(chapters.state_dir(record_dir, number), doc)
    with open(os.path.join(record_dir, "timeline.json"), "w", encoding="utf-8") as fh:
        json.dump({"steps": [{"id": r["id"]} for r in doc.get("results", ())], "recordings": []}, fh)


def t_a_state_is_private_to_the_user():
    d = _tmp()
    folder = chapters.state_dir(d, 1)
    chapters.write_state(folder, {"secret": "s"})
    if POSIX:
        assert os.stat(folder).st_mode & 0o077 == 0, oct(os.stat(folder).st_mode)
        assert os.stat(os.path.dirname(folder)).st_mode & 0o077 == 0, "the states folder is private too"
        assert os.stat(os.path.join(folder, "state.json")).st_mode & 0o077 == 0
    assert chapters.read_state(folder)["version"] == chapters.VERSION


def t_a_chapter_loads_only_for_its_own_scenario_and_step():
    d = _tmp()
    scn = _scn(STEPS)
    try:
        event_sim.load_chapter(scn, d, 1)
        raise AssertionError("a missing state must be refused")
    except chapters.StateError as exc:
        assert "no chapter state" in str(exc), exc
    _save(d, _state_doc(scn_name="other"))
    for number, needle in ((1, "another scenario"), (3, "no chapter 3")):
        try:
            event_sim.load_chapter(scn, d, number)
            raise AssertionError(f"chapter {number} must be refused")
        except chapters.StateError as exc:
            assert needle in str(exc), (needle, str(exc))
    _save(d, _state_doc())
    folder, doc = event_sim.load_chapter(scn, d, 1)
    assert folder == chapters.state_dir(d, 1) and doc["step"] == "b"


def t_a_state_from_past_the_timeline_is_refused():
    d = _tmp()
    scn = _scn(STEPS)
    ran = [{"id": i, "role": "rec", "do": "x", "status": "ok", "started": 0.0, "duration": 0.0, "acted": 0.0,
            "error": "", "result": None} for i in ("a", "b", "c")]
    _save(d, _state_doc(step="d", results=ran), number=2)
    event_sim.load_chapter(scn, d, 2)
    with open(os.path.join(d, "timeline.json"), "w", encoding="utf-8") as fh:
        json.dump({"steps": [{"id": "a"}, {"id": "b"}], "recordings": []}, fh)
    try:
        event_sim.load_chapter(scn, d, 2)
        raise AssertionError("a state whose steps the timeline lacks must be refused")
    except chapters.StateError as exc:
        assert "record chapter 1 first" in str(exc) and "c" in str(exc), exc


def t_a_chapter_that_needs_a_role_the_state_could_not_keep_is_refused():
    d = _tmp()
    steps = STEPS + [{"id": "e", "at": "after:d", "role": "keeper", "do": "set", "args": {"v": 1}}]
    scn = _scn(steps)
    _save(d, _state_doc(roles_doc={"keeper": {"unsaveable": "it moves"}}))
    try:
        event_sim.load_chapter(scn, d, 1)
        raise AssertionError("a role used after the seam with no state must be refused")
    except chapters.StateError as exc:
        assert "keeper (it moves)" in str(exc), exc
    done = [{"id": s["id"], "role": s["role"], "do": s["do"], "status": "ok", "started": 0.0, "duration": 0.0,
             "acted": 0.0, "error": "", "result": None} for s in steps if s["id"] == "e"]
    _save(d, _state_doc(roles_doc={"keeper": {"unsaveable": "it moves"}}, results=done))
    event_sim.load_chapter(scn, d, 1)      # the role acted only before the seam


def t_role_states_keep_what_they_can_and_name_what_they_cannot():
    eng = _engine([{"id": "a", "role": "keeper", "do": "set", "args": {"v": 5}},
                   {"id": "b", "role": "keeper:x", "do": "set", "args": {"v": "moving"}, "at": "after:a"}])
    eng.run()
    got = event_sim.role_states(eng)
    assert got == {"keeper": {"state": {"v": 5}}, "keeper:x": {"unsaveable": "it moves"}}, got
    ctx = engine.RunContext()
    again = engine.Engine(_scn([{"id": "a", "role": "keeper", "do": "set", "args": {"v": 5}}]), ctx, {},
                          registry=_reg())
    event_sim.restore_roles(again, ctx, {"roles": got, "driver_codes": [["#11", "Stint 1", "CODE"]]})
    assert again.roles["keeper"].value == 5, "a kept role comes back with its state"
    assert "keeper:x" not in again.roles, "one that could not be kept is not opened"
    assert ctx.driver_codes == {("#11", "Stint 1"): "CODE"}


def t_drivers_keep_their_waiting_seats_and_a_field_on_track():
    import drive

    class Client:
        made = []

        def __init__(self, base):
            self.base, self.posts = base, []
            Client.made.append(self)

        def ingest(self, code, body):
            self.posts.append(code)

    class Runner:
        def __init__(self, field):
            self.field, self.started, self.lock = field, False, __import__("threading").Lock()
            self.clock = lambda: 100.0

        def start(self):
            self.started = True

    ctx = engine.RunContext(urls={"relay": "http://127.0.0.1:1"}, event={"track_length_m": 1200})
    a = roles.drivers.DriversRole(ctx, "drivers")
    a.open()
    a.registered = 3
    a.waiting = {("#11", 1): ("#11", "Stint 2")}
    a.later = {("#22", 2): (4, "")}
    doc = json.loads(json.dumps(a.saved()))
    b = roles.drivers.DriversRole(ctx, "drivers")
    b.client_factory, b.runner_factory = Client, Runner
    b.open()
    b.restore(doc)
    assert (b.registered, b.waiting, b.later) == (3, a.waiting, a.later), (b.waiting, b.later)
    assert b.field is None and b.runner is None, "no field before the drivers registered"

    field = drive.Field(drive.trace(drive.synthetic_path(1200)), lambda code, body: None)
    for k, entry in enumerate(("#11", "#22")):
        field.add(entry, [f"D{k}"])
        field.set_code(entry, 0, f"c{k}")
    field.start()
    for i in range(1, 200):
        field.step(i * drive.TICK_S, drive.TICK_S)
    a.field, a.runner = field, Runner(field)
    a.runner.clock = lambda: 199 * drive.TICK_S
    doc = json.loads(json.dumps(a.saved()))
    c = roles.drivers.DriversRole(ctx, "drivers")
    c.client_factory, c.runner_factory = Client, Runner
    c.open()
    c.restore(doc)
    assert c.field is not None and c.field.snapshot() == field.snapshot(), "the cars stand where they were"
    assert c.runner is not None and c.runner.started, "a field that drove drives on"
    assert c.client.base == "http://127.0.0.1:1" and c.field.send == c.client.ingest, \
        "the restored cars post to this run's relay"
    a.runner = None
    doc = json.loads(json.dumps(a.saved()))
    d = roles.drivers.DriversRole(ctx, "drivers")
    d.client_factory, d.runner_factory = Client, Runner
    d.open()
    d.restore(doc)
    assert d.field is not None and d.runner is None, "a field still on the grid waits for its start"


def t_a_page_keeps_how_it_was_opened_only_while_it_is_open():
    role = roles.builtin.PageRole(engine.RunContext(), "page:overlay")
    role.open()
    assert role.saved() is None, "a closed page is not opened again"
    role.opened_with = {"service": "relay", "path": "/hud"}
    role.pg = object()
    doc = role.saved()
    assert doc == {"page": {"service": "relay", "path": "/hud"}}, doc
    again = roles.builtin.PageRole(engine.RunContext(), "page:overlay")
    again.open()
    assert again.reopen_page() is False, "nothing to reopen without a state"

    class Wired(roles.builtin.PageRole):
        def act_open(self, args):
            self.wired = dict(args)

    wired = Wired(engine.RunContext(), "page:wired")
    wired.open()
    wired.restore(doc)
    assert wired.reopen_page() is True
    assert getattr(wired, "wired", None) == {"service": "relay", "path": "/hud"}, \
        "a reopen goes through the role's own open, where the producer listens for its jobs"


def t_the_saver_replaces_a_chapter_and_a_failure_is_soft():
    d = _tmp()
    scn = _scn(STEPS)
    ctx = engine.RunContext()

    order = []

    class FakeStack:
        fail = False

        def save_state(self, folder):
            order.append("stack")
            if self.fail:
                raise OSError("disk full")
            self.mode = os.stat(folder).st_mode
            os.makedirs(os.path.join(folder, "home"), exist_ok=True)
            return {"secret": "s", "relay_up": True, "fakes": {}, "obs": {}}

    st = FakeStack()
    eng = _engine()
    real = event_sim.role_states
    event_sim.role_states = lambda e: order.append("roles") or real(e)
    save = event_sim.chapter_saver(scn, d, st, ctx, skip=2, clock=lambda: 77.0)
    eng.on_chapter = lambda step: save(eng, step)
    Rec.log = []
    try:
        eng.run()
    finally:
        event_sim.role_states = real
    assert order[:2] == ["stack", "roles"], f"the relay is kept before the drivers, never after: {order}"
    doc = chapters.read_state(chapters.state_dir(d, 1))
    assert (doc["step"], doc["wall"], doc["scenario"]) == ("b", 77.0, "t"), doc
    assert [r["id"] for r in doc["results"]] == ["a"], doc["results"]
    assert not os.path.exists(chapters.state_dir(d, 2)), "the chapter the run resumed from is not saved again"
    assert not os.path.exists(chapters.state_dir(d, 1) + ".tmp")
    assert not POSIX or st.mode & 0o077 == 0, f"the copy goes into a private folder: {oct(st.mode)}"
    st.fail = True
    save(eng, scn.steps[1])
    assert ctx.findings and ctx.findings[-1][0] == "soft" and "disk full" in ctx.findings[-1][1], ctx.findings
    assert chapters.read_state(chapters.state_dir(d, 1))["step"] == "b", "a failed save leaves the last good state"


def t_from_chapter_needs_a_record_dir():
    rec = _tmp()
    for argv, needle in ((["--scenario", "smoke", "--out", _tmp(), "--from-chapter", "2"], "--record DIR"),
                         (["--scenario", "smoke", "--out", _tmp(), "--to-chapter", "2"], "--record DIR"),
                         (["--scenario", "full", "--out", _tmp(), "--record", rec, "--to-chapter", "99"],
                          "full has 16 chapters"),
                         (["--scenario", "full", "--out", _tmp(), "--record", rec, "--from-chapter", "3",
                           "--to-chapter", "2"], "--to-chapter 2 ends before --from-chapter 3"),
                         (["--scenario", "full", "--out", _tmp(), "--from-chapter", "0"], "a chapter number from 1")):
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                code = event_sim.main(argv)
            except SystemExit as exc:      # argparse refuses a bad value itself
                code = exc.code
        assert code == 2 and needle in err.getvalue(), (code, err.getvalue())


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
