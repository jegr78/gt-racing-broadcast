#!/usr/bin/env python3
"""League graphics in the Sheet's graphic slots.
Run: python3 tests/test_league_graphics.py"""
import json, os, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import asset_metadata  # noqa: E402
import league_graphics as lg  # noqa: E402
import league_service  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\nleague graphic"
EXPECTED = ["Overlay.png", "Race Results.png", "Schedule.png", "Starting Grid.png", "Weekend Info.png"]
URL = "http://league.example/racecast/v1/graphics/leg-1/"


class _Obs:
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []

    def __call__(self, source, path):
        self.calls.append((source, path))
        return self.ok, "" if self.ok else "OBS is not running"


def _fetch(fetched=None, body=PNG):
    def run(cfg, url, dest):
        if fetched is not None:
            fetched.append(url)
        with open(dest, "wb") as fh:
            fh.write(body + url.encode())
    return run


def _dir(aliases=None):
    d = tempfile.mkdtemp()
    if aliases is not None:
        asset_metadata.write(d, {"aliases": aliases})
    return d


def _install(d, graphics, ref="match-1", race="leg-1", fetch=None, obs=None):
    return lg.install(None, ref, race, graphics, d, EXPECTED, fetch=fetch or _fetch(), reload_obs=obs or _Obs())


def _read(d, slot):
    with open(os.path.join(d, slot + ".png"), "rb") as fh:
        return fh.read()


def t_alias_matches_ignoring_case_and_spaces():
    d = _dir({"Starting Grid": " lineups "})
    assert lg.slot_for("Lineups", d, EXPECTED) == "Starting Grid"
    obs = _Obs()
    r = _install(d, {"Lineups": URL + "lineups.png"}, obs=obs)
    assert r["installed"] == {"Lineups": "Starting Grid"} and r["warnings"] == [], r
    assert _read(d, "Starting Grid").startswith(PNG), "the league's lineups replace the aliased row's graphic"
    assert obs.calls == [("Starting Grid", os.path.join(d, "Starting Grid.png"))], "OBS reads the new file at once"
    assert lg.marks(d) == {"Starting Grid": {"ref": "match-1", "race": "leg-1", "name": "Lineups"}}
    assert sorted(os.listdir(d)) == [lg.MARK, "Starting Grid.png", "manifest.json"], "no staging file stays behind"


def t_a_stem_matches_without_alias():
    d = _dir()
    assert lg.slot_for("schedule", d, EXPECTED) == "Schedule"
    assert _install(d, {"Schedule": URL + "schedule.png"})["installed"] == {"Schedule": "Schedule"}


def t_an_unmatched_name_is_reported_and_not_installed():
    d = _dir({"Starting Grid": "Lineups"})
    fetched = []
    r = _install(d, {"Matchups": URL + "matchups.png"}, fetch=_fetch(fetched))
    assert r["installed"] == {} and fetched == [], r
    assert r["warnings"] == ["Matchups: no Sheet row is named or aliased so"], r
    assert not os.path.exists(os.path.join(d, "Matchups.png")), "no slot means no new file"


def t_overlay_always_installs_to_overlay_png():
    d = _dir({"Starting Grid": "Overlay"})
    assert lg.slot_for("overlay", d, []) == "Overlay", "the HUD overlay has its fixed OBS source"
    assert _install(d, {"Overlay": URL + "overlay.png"})["installed"] == {"Overlay": "Overlay"}


def t_a_second_alias_for_one_name_warns():
    d = _dir({"Weekend Info": "Matchups", "Starting Grid": "matchups"})
    r = _install(d, {"Matchups": URL + "matchups.png"})
    assert r["installed"] == {"Matchups": "Weekend Info"}, "the first row in Sheet order takes it"
    assert r["warnings"] == ["Matchups: aliased on Weekend Info and Starting Grid, the first row is used"], r


def t_a_refused_fetch_keeps_the_previous_graphic_and_its_mark():
    d = _dir({"Starting Grid": "Lineups"})
    _install(d, {"Lineups": URL + "lineups.png"}, ref="match-1")

    def refuse(cfg, url, dest):
        raise league_service.GraphicError("not a PNG")
    r = _install(d, {"Lineups": URL + "other.png"}, ref="match-2", fetch=refuse)
    assert r["installed"] == {} and r["warnings"][0] == "Lineups: not loaded, not a PNG", r
    assert _read(d, "Starting Grid").endswith(b"lineups.png"), "a refused fetch replaces nothing"
    assert lg.marks(d)["Starting Grid"]["ref"] == "match-1", "the slot still names what it shows"
    assert "Starting Grid still shows the Lineups of match-1" in r["warnings"], r


def t_a_slot_the_new_event_does_not_fill_is_named():
    d = _dir({"Starting Grid": "Lineups"})
    _install(d, {"Lineups": URL + "lineups.png", "Schedule": URL + "schedule.png"}, ref="match-1")
    r = _install(d, {"Schedule": URL + "schedule2.png"}, ref="match-2")
    assert r["warnings"] == ["Starting Grid still shows the Lineups of match-1"], r
    r = _install(d, {"Schedule": URL + "schedule3.png"}, ref="match-2", race="leg-2")
    assert r["warnings"] == ["Starting Grid still shows the Lineups of match-1"], \
        f"a leg of the same event lists only slots another event or leg still fills: {r}"


def t_a_leg_without_its_own_graphic_names_the_other_legs():
    d = _dir({"Starting Grid": "Lineups"})
    _install(d, {"Lineups": URL + "lineups.png"}, race="leg-1")
    r = _install(d, {}, race="leg-2")
    assert r["warnings"] == ["Starting Grid still shows the Lineups of leg-1"], r


def t_obs_unreachable_still_installs_and_says_so():
    d = _dir()
    r = _install(d, {"Schedule": URL + "schedule.png"}, obs=_Obs(ok=False))
    assert r["installed"] == {"Schedule": "Schedule"} and r["obs"] is False, r
    assert r["warnings"] == ["Schedule: saved, but OBS did not read it again: OBS is not running"], r


def t_the_old_overlay_mark_becomes_a_slot_mark():
    d = _dir()
    with open(os.path.join(d, ".league-overlay.json"), "w", encoding="utf-8") as fh:
        json.dump({"ref": "match-old"}, fh)
    assert lg.marks(d) == {"Overlay": {"ref": "match-old", "race": None, "name": "Overlay"}}
    assert not os.path.exists(os.path.join(d, ".league-overlay.json")), "the old mark is read once"


def t_an_alias_row_that_is_no_safe_file_name_or_a_media_row_is_skipped():
    d = _dir({"../outside": "Lineups", "/abs/x": "Lineups", "Intermission Music": "Schedule", "Weekend Info.": "Matchups"})
    r = _install(d, {"Lineups": URL + "l.png", "Schedule": URL + "s.png", "Matchups": URL + "m.png"})
    assert "Lineups" not in r["installed"], r
    assert "Lineups: the Sheet row '../outside' is no safe file name" in r["warnings"], r
    assert r["installed"]["Matchups"] == "Weekend Info", "the trailing dot goes, as in a Sheet download"
    assert r["installed"]["Schedule"] == "Schedule", "a media row never names a graphic slot"
    assert not os.path.exists(os.path.join(os.path.dirname(d), "outside.png")), "nothing is written outside graphics/"
    assert not os.path.exists(os.path.join(d, "Intermission Music.png"))


def t_a_second_name_for_a_filled_slot_is_refused():
    d = _dir({"Overlay": "Lineups"})
    r = _install(d, {"Overlay": URL + "overlay.png", "Lineups": URL + "lineups.png"})
    assert r["installed"] == {"Overlay": "Overlay"}, r
    assert "Lineups: Overlay already shows the Overlay" in r["warnings"], r
    assert _read(d, "Overlay").endswith(b"overlay.png"), "the first graphic keeps its slot"


def t_obs_down_is_asked_only_once():
    d = _dir()
    obs = _Obs(ok=False)
    r = _install(d, {"Schedule": URL + "schedule.png", "Race Results": URL + "results.png"}, obs=obs)
    assert len(obs.calls) == 1, f"an unreachable OBS is not waited for per graphic: {obs.calls}"
    assert r["installed"] == {"Schedule": "Schedule", "Race Results": "Race Results"} and r["obs"] is False, r
    assert any(w.startswith("Race Results: saved, but OBS did not read it again") for w in r["warnings"]), r


def t_get_graphics_league_helpers_load_neither_http_util_nor_config():
    import subprocess
    probe = r"""
import importlib.util, json, os, sys, tempfile
root = sys.argv[1]
sys.path.insert(0, os.path.join(root, "src", "scripts"))
spec = importlib.util.spec_from_file_location("get_graphics", os.path.join(root, "src", "relay", "get-graphics.py"))
gg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gg)
run = tempfile.mkdtemp()
out = os.path.join(run, "graphics")
os.makedirs(out)
with open(os.path.join(run, "league-event.json"), "w", encoding="utf-8") as fh:
    json.dump({"ref": "M-1", "current": "leg-1", "races": [{"race": "leg-1"}]}, fh)
with open(os.path.join(out, ".league-graphics.json"), "w", encoding="utf-8") as fh:
    json.dump({"Schedule": {"ref": "M-1", "race": "leg-1", "name": "Schedule"}}, fh)
ref = gg.loaded_event_ref(out)
owned = gg.league_owned(out, ref)
gg.take_back(out, "Schedule.png")
print(json.dumps({"ref": ref, "owned": sorted(owned), "left": sorted(gg.league_owned(out, ref)),
                  "loaded": sorted(m for m in ("http_util", "config", "league_service") if m in sys.modules)}))
"""
    r = subprocess.run([sys.executable, "-c", probe, ROOT], capture_output=True, text=True, errors="replace",
                       timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout.strip().splitlines()[-1])
    assert got["loaded"] == [], f"get-graphics' league helpers stay stdlib-only, loaded: {got['loaded']}"
    assert (got["ref"], got["owned"], got["left"]) == ("M-1", ["Schedule.png"], []), got


def t_the_light_event_ref_matches_league_service_read():
    import league_slots
    cases = {
        "valid": {"ref": "M-1", "current": "leg-2", "races": [{"race": "leg-1"}, {"race": "leg-2"}]},
        "current not listed": {"ref": "M-1", "current": "leg-9", "races": [{"race": "leg-1"}]},
        "empty ref": {"ref": " ", "current": "leg-1", "races": [{"race": "leg-1"}]},
        "control ref": {"ref": "M\x1b1", "current": "leg-1", "races": [{"race": "leg-1"}]},
        "long ref": {"ref": "M" * 200, "current": "leg-1", "races": [{"race": "leg-1"}]},
        "bad race id": {"ref": "M-1", "current": "leg 1", "races": [{"race": "leg 1"}]},
        "no races": {"ref": "M-1", "current": "leg-1", "races": []},
        "not a dict": ["M-1"],
    }
    for name, doc in list(cases.items()) + [("not json", None), ("missing", ...)]:
        d = tempfile.mkdtemp()
        path = league_service.path_in(d)
        if doc is None:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not json")
        elif doc is not ...:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
        full = league_service.read(path)
        assert league_slots.loaded_ref(os.path.join(d, "graphics")) == (full["ref"] if full else None), \
            f"{name}: the light reader agrees with league_service.read"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
