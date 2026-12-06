#!/usr/bin/env python3
"""The splitscreen shows no driver dashboard; the Stint scene does. Run: python3 tests/test_obs_split_dashboard.py"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _collection():
    with open(os.path.join(ROOT, "src", "obs", "GT_Racing_Endurance.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _items(collection, scene):
    return next(s for s in collection["sources"]
                if s.get("id") == "scene" and s["name"] == scene)["settings"]["items"]


def t_the_splitscreen_hides_tower_and_track_map():
    c = _collection()
    dashboards = {s["uuid"] for s in c["sources"] if "/drivers" in s.get("settings", {}).get("url", "")}
    split = [i["name"] for i in _items(c, "Splitscreen") if i.get("source_uuid") in dashboards]
    assert split == [], f"no driver dashboard source in the Splitscreen scene: {split}"
    stint = [i for i in _items(c, "Stint") if i.get("source_uuid") in dashboards]
    assert [i["name"] for i in stint] == ["Driver Dashboard"] and stint[0]["visible"], \
        f"NEXT cuts back to the Stint scene, whose dashboard shows tower and map: {stint}"
    urls = sorted(s["settings"]["url"] for s in c["sources"] if s["uuid"] in dashboards)
    assert urls == ["http://127.0.0.1:8088/drivers"], f"one dashboard page, with its map: {urls}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
