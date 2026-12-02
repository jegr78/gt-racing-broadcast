#!/usr/bin/env python3
"""The Live Timing browser source tops the Stint scene and solo Program (#1416).
Run: python3 tests/test_obs_live_timing.py"""
import copy, importlib.util, json, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
URL = "http://127.0.0.1:8088/live-timing"
AUDIO_ONLY = {"Commentary Mic Device", "Commentary Mic"}   # nested audio, no picture


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


tool = _load("add_live_timing_source", os.path.join("tools", "add_live_timing_source.py"))


def _read(name):
    with open(os.path.join(ROOT, "src", "obs", name), encoding="utf-8") as fh:
        return json.load(fh)


END = _read("GT_Racing_Endurance.json")
SOLO_COMMENTARY = _read("GT_Racing_Solo_Commentary.json")
SOLO_POV = _read("GT_Racing_Solo_POV.json")


def _scene(collection, name):
    return next(s for s in collection["sources"] if s.get("id") == "scene" and s["name"] == name)


def layers(scene):
    return [i["name"] for i in scene["settings"]["items"] if not i.get("group_item_backup")]


def t_live_timing_is_the_top_visual_layer_of_stint():
    names = [n for n in layers(_scene(END, "Stint")) if n not in AUDIO_ONLY]
    assert names[-1] == "Live Timing", names


def t_live_timing_starts_hidden_and_full_frame():
    items = {i["name"]: i for i in _scene(END, "Stint")["settings"]["items"]}
    item, ref = items["Live Timing"], items["Driver Dashboard"]
    assert item["visible"] is False, "hidden until the relay takes it on air"
    for key in ("pos", "bounds", "bounds_type", "scale"):
        assert item.get(key) == ref.get(key), f"the dashboard's full frame: {key}"


def t_live_timing_points_at_the_relay_page():
    src = {s["name"]: s for s in END["sources"]}["Live Timing"]
    assert src["id"] == "browser_source" and src["settings"]["url"] == URL, src["settings"]
    assert src["uuid"] == tool.SOURCE_UUID == "bbbbbbb9-0000-4000-8000-000000000009"
    assert src["settings"].get("restart_when_active") is False, "no blank page at each cut"
    items = _scene(END, "Stint")["settings"]["items"]
    assert len({s["uuid"] for s in END["sources"]}) == len(END["sources"]), "source uuids stay unique"
    assert len({i["id"] for i in items}) == len(items), "scene item ids stay unique"


def t_solo_program_has_live_timing_on_top():
    for solo in (SOLO_COMMENTARY, SOLO_POV):
        names = [n for n in layers(_scene(solo, "Program")) if n not in AUDIO_ONLY]
        assert names[-1] == "Live Timing", names
        assert any(s["name"] == "Live Timing" and s["settings"]["url"] == URL for s in solo["sources"])


def t_the_stint_id_counter_covers_the_new_item():
    st = _scene(END, "Stint")["settings"]
    item_id = next(i["id"] for i in st["items"] if i["name"] == "Live Timing")
    assert st["id_counter"] >= max(i["id"] for i in st["items"]) >= item_id, \
        "OBS would hand the next new item an id that is already taken"


def t_the_tool_is_idempotent():
    c = copy.deepcopy(END)
    assert tool.add_live_timing_source(c) is False and c == END, "already present, nothing changes"


def t_the_tool_adds_it_to_a_collection_without_it():
    c = copy.deepcopy(END)
    c["sources"] = [s for s in c["sources"] if s["name"] != "Live Timing"]
    st = _scene(c, "Stint")["settings"]
    st["items"] = [i for i in st["items"] if i["name"] != "Live Timing"]
    st["id_counter"] = max(i["id"] for i in st["items"])
    assert tool.add_live_timing_source(c) is True
    assert c == END, "the committed collection is exactly what the tool writes"


def t_tokenize_round_trip_keeps_the_source():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "c.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(END, fh)
        subprocess.run([sys.executable, os.path.join(ROOT, "tools", "tokenize-obs.py"), path],
                       check=True, capture_output=True, text=True, errors="replace")
        with open(path, encoding="utf-8") as fh:
            out = json.load(fh)
    src = {s["name"]: s for s in out["sources"]}["Live Timing"]
    assert src["settings"]["url"] == URL, src["settings"]


def t_setup_assets_localizes_it_unchanged():
    with tempfile.TemporaryDirectory() as tmp:
        out_path = os.path.join(tmp, "import.json")
        subprocess.run([sys.executable, os.path.join(ROOT, "src", "setup-assets.py"),
                        "--template", os.path.join(ROOT, "src", "obs", "GT_Racing_Endurance.json"),
                        "--out", out_path, "--media", os.path.join(tmp, "media"),
                        "--graphics", os.path.join(tmp, "graphics"), "--sheet-id", "SHEET"],
                       check=True, capture_output=True, text=True, errors="replace")
        with open(out_path, encoding="utf-8") as fh:
            out = json.load(fh)
    src = {s["name"]: s for s in out["sources"]}["Live Timing"]
    assert src["settings"]["url"] == URL, src["settings"]
    item = next(i for i in _scene(out, "Stint")["settings"]["items"] if i["name"] == "Live Timing")
    assert item["visible"] is False, "the import keeps it hidden"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
