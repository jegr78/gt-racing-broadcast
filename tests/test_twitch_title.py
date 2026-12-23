#!/usr/bin/env python3
"""Twitch title sync: the Twitch title follows the YouTube title in the simulcast.
Run: python3 tests/test_twitch_title.py"""
import importlib.util, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import twitch_title as tt  # noqa: E402

LIVE = {"id": "a", "title": "Race night", "live_status": "is_live"}
LATER = {"id": "b", "title": "Next month", "live_status": "is_upcoming"}
NEXT = {"id": "c", "title": "Tomorrow", "live_status": "is_upcoming"}
OLD = {"id": "d", "title": "Last week", "live_status": "was_live"}


def _env(text):
    path = os.path.join(tempfile.mkdtemp(), "profile.env")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


class Rig:
    def __init__(self, entries, switch="1"):
        self.entries, self.set, self.error, self.publishing, self.reads = entries, [], "", True, 0
        self.sync = tt.Sync(_env(f"TWITCH_TITLE_SYNC={switch}\n"),
                            channels=lambda: [("youtube", "@me"), ("twitch", "twitch.tv/me")],
                            entries=self._entries, set_title=self._set, publishing=lambda: self.publishing)

    def _entries(self, channel):
        assert channel == "@me"
        self.reads += 1
        return self.entries

    def _set(self, title, channel):
        assert channel == "twitch.tv/me"
        if not self.error:
            self.set.append(title)
        return self.error


def t_the_switch_is_off_unless_the_profile_turns_it_on():
    for text, want in (("", False), ("TWITCH_TITLE_SYNC=\n", False), ("TWITCH_TITLE_SYNC=0\n", False),
                       ("TWITCH_TITLE_SYNC=1\n", True), ("TWITCH_TITLE_SYNC = on\n", True)):
        assert tt.enabled(_env(text)) is want, text
    assert tt.enabled("") is False and tt.enabled("/nowhere/profile.env") is False


def t_the_live_stream_wins_then_the_next_planned_one():
    assert tt.pick([LATER, NEXT, LIVE, OLD]) == "Race night"
    assert tt.pick([LATER, NEXT, OLD]) == "Tomorrow", "YouTube lists the latest planned stream first"
    assert tt.pick([LATER, NEXT, OLD], live_only=True) is None
    assert tt.pick([OLD]) is None and tt.pick(None) is None and tt.pick(["x", {}]) is None
    assert tt.pick([{**LIVE, "title": " A\nB  "}]) == "A B"
    assert len(tt.pick([{**LIVE, "title": "x" * 200}])) == 140, "Twitch takes at most 140 characters"


def t_switched_off_nothing_is_read_or_changed():
    rig = Rig([LIVE], switch="0")
    assert rig.sync.at_start() is None
    rig.sync.follow()
    assert rig.reads == 0 and rig.set == []


def t_start_part_sets_the_planned_title():
    rig = Rig([LATER, NEXT])
    assert rig.sync.at_start() == {"ok": True, "title": "Tomorrow"}
    assert rig.set == ["Tomorrow"]


def t_a_problem_at_the_start_is_a_note_and_never_raises():
    rig = Rig([OLD])
    assert rig.sync.at_start()["ok"] is False and rig.set == []
    rig = Rig(None)
    assert "YouTube" in rig.sync.at_start()["error"]
    rig = Rig([NEXT])
    rig.error = "Twitch said no"
    assert rig.sync.at_start() == {"ok": False, "error": "Twitch said no"}
    rig = Rig([NEXT])
    rig.sync._entries = lambda _c: 1 / 0
    assert rig.sync.at_start()["ok"] is False


def t_during_the_stream_only_a_changed_live_title_is_followed():
    rig = Rig([NEXT])
    rig.sync.at_start()
    rig.sync.follow()
    assert rig.set == ["Tomorrow"], "a planned stream is not followed"
    rig.entries = [{**LIVE, "title": "Tomorrow"}]
    rig.sync.follow()
    assert rig.set == ["Tomorrow"], "the same title is not sent again"
    rig.entries = [LIVE]
    rig.sync.follow()
    rig.sync.follow()
    assert rig.set == ["Tomorrow", "Race night"]
    rig.publishing, rig.entries, reads = False, [{**LIVE, "title": "Other"}], rig.reads
    rig.sync.follow()
    assert rig.reads == reads and rig.set[-1] == "Race night", "nothing happens while OBS does not stream"


def t_a_refused_title_is_tried_again():
    rig = Rig([LIVE])
    rig.error = "Twitch rate limit reached"
    rig.sync.at_start()
    rig.error = ""
    rig.sync.follow()
    assert rig.set == ["Race night"]


def t_simulation_never_touches_twitch():
    rig = Rig([LIVE])
    old = tt.simulation.active
    tt.simulation.active = lambda *a: True
    try:
        assert rig.sync.at_start() is None
        rig.sync.follow()
    finally:
        tt.simulation.active = old
    assert rig.reads == 0 and rig.set == []


def _racecast():
    spec = importlib.util.spec_from_file_location("racecast_tt", os.path.join(ROOT, "src", "racecast.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Rc:
    def __init__(self, d):
        self.profile_dir = d


def t_the_cli_shows_and_writes_the_switch():
    m = _racecast()
    env = _env("NAME=League\n")
    rc = _Rc(os.path.dirname(env))
    assert m.twitch_title_data(rc=rc) == {"ok": True, "on": False}
    assert m.twitch_title_data(True, rc=rc) == {"ok": True, "on": True}
    with open(env, encoding="utf-8") as fh:
        text = fh.read()
    assert "TWITCH_TITLE_SYNC=1" in text and "NAME=League" in text, text
    assert m.twitch_title_data("yes", rc=rc)["ok"] is False and tt.enabled(env)
    assert m.twitch_title_data(False, rc=rc) == {"ok": True, "on": False}
    assert m.twitch_title_data(rc=_Rc(None))["ok"] is False
    assert m.route(["simulcast", "title", "on"])["verb"] == "title"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_"):
            fn()
            print("PASS", name)
    print("ALL PASS")
