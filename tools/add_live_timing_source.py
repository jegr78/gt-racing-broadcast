#!/usr/bin/env python3
"""Add the 'Live Timing' browser source as the top layer of the Stint scene (idempotent).

It deep-copies the 'Driver Dashboard' browser source and its Stint item, so the result
matches OBS's schema: the same full frame, pointed at the relay's /live-timing page and
hidden until the relay takes it on air. The item goes last in Stint, above every other
layer. Solo 'Program' inherits it through tools/derive-solo-templates.py. Re-running is
a no-op once 'Live Timing' exists.

Usage: python3 tools/add_live_timing_source.py <collection.json>
"""
import copy, json, sys

SOURCE_NAME = "Live Timing"
SOURCE_UUID = "bbbbbbb9-0000-4000-8000-000000000009"
SOURCE_URL = "http://127.0.0.1:8088/live-timing"
TEMPLATE = "Driver Dashboard"


def add_live_timing_source(d):
    """Mutate the collection dict in place. Return True if changed, False if already present."""
    srcs = d["sources"]
    if any(s.get("name") == SOURCE_NAME for s in srcs):
        return False
    tmpl_src = next(s for s in srcs if s.get("name") == TEMPLATE)
    stint = next(s for s in srcs if s.get("id") == "scene" and s.get("name") == "Stint")
    items = stint["settings"]["items"]

    src = copy.deepcopy(tmpl_src)
    src["name"] = SOURCE_NAME
    src["uuid"] = SOURCE_UUID
    src["settings"] = dict(src.get("settings", {}))
    src["settings"]["url"] = SOURCE_URL
    src["settings"]["restart_when_active"] = False
    srcs.append(src)

    tmpl_item = next(it for it in items if it.get("name") == TEMPLATE and not it.get("group_item_backup"))
    item = copy.deepcopy(tmpl_item)
    item["name"] = SOURCE_NAME
    item["source_uuid"] = SOURCE_UUID
    item["visible"] = False
    st = stint["settings"]
    # id_counter can lag the highest item id; take the larger.
    item["id"] = max([int(st.get("id_counter", 0))] + [int(it["id"]) for it in items]) + 1
    items.append(item)
    st["id_counter"] = item["id"]
    return True


def main(path):
    with open(path, encoding="utf-8") as fh:
        d = json.load(fh)
    if not add_live_timing_source(d):
        print(f"{path}: '{SOURCE_NAME}' already present, skip"); return
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=4)
        fh.write("\n")
    print(f"{path}: added '{SOURCE_NAME}' (hidden full frame, top layer of Stint)")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: add_live_timing_source.py <collection.json>")
    main(sys.argv[1])
