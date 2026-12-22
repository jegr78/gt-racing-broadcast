"""Chapter states of a record run (#1427): what a run saves before each chapter of its film
and what a later run restores to record from that chapter on.

A state lives in `DIR/states/NN/` (NN the chapter's number, from 1): `state.json` with the
engine's results and time, the run's secret, the fakes and the roles, plus copies of the app
home's profile and runtime and of the stream stub's channels. It holds the run's
credentials, so the folder is private to the user and never leaves the recording machine."""
import copy
import datetime
import json
import math
import os
import shutil
import sqlite3
import stat

STATES = "states"
STATE_FILE = "state.json"
VERSION = 1
HOME_PARTS = ("profiles", "runtime")      # the app home folders a state keeps
RUNTIME_SKIP = ("graphics", "media", "logs")          # rebuilt by every run, or its own
TOP_SKIP = ("relay.pid", "relay.profile", "relay.mode", "relay.started",   # the stack stamps its own relay
            "relay.start.lock")
TOP_SKIP_PREFIX = "relay.bound."          # the relay's record of itself, one per control port
SQLITE = (".sqlite", ".db")
SQLITE_SIDE = ("-wal", "-shm", "-journal")


class StateError(Exception):
    """A state that cannot be saved or restored, with the reason."""


def chapters(scenario):
    """[(number, step id, title)] of the scenario's chapters in file order, from 1."""
    return [(n, s.id, s.chapter) for n, s in enumerate((s for s in scenario.steps if s.chapter), start=1)]


def chapter_of(scenario, step_id):
    """The number of the chapter `step_id` opens, or None."""
    for n, sid, _ in chapters(scenario):
        if sid == step_id:
            return n
    return None


def chapter_holding(scn, step_id):
    """The number of the chapter `step_id` lies in by file order, 0 before the first."""
    number = 0
    for s in scn.steps:
        if s.chapter:
            number += 1
        if s.id == step_id:
            return number
    return None


def state_dir(record_dir, number):
    return os.path.join(record_dir, STATES, f"{number:02d}")


def private_dir(path):
    """`path` as a folder only the user can enter, its parent `states` folder too."""
    os.makedirs(path, mode=stat.S_IRWXU, exist_ok=True)
    os.chmod(path, stat.S_IRWXU)
    if os.path.basename(os.path.dirname(path)) == STATES:
        os.chmod(os.path.dirname(path), stat.S_IRWXU)


def _skip(rel_parts):
    """Whether a path under the app home (as its parts) stays out of a state."""
    if rel_parts[0] != "runtime":
        return False
    if len(rel_parts) == 2 and (rel_parts[1] in TOP_SKIP or rel_parts[1].startswith(TOP_SKIP_PREFIX)):
        return True
    if len(rel_parts) >= 3 and rel_parts[2] in RUNTIME_SKIP:
        return True
    return rel_parts[-1].endswith(SQLITE_SIDE)


def copy_sqlite(src, dst):
    """A consistent copy of a database another process may be writing, through SQLite's backup."""
    source = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    try:
        target = sqlite3.connect(dst)
        try:
            source.backup(target)
        finally:
            target.close()
    finally:
        source.close()


def copy_home(home, dst):
    """Copy the app home's profiles and runtime into `dst`, without what `_skip` names.
    A file that vanished while it was copied is left out."""
    for part in HOME_PARTS:
        top = os.path.join(home, part)
        for root, dirs, files in os.walk(top):
            rel = os.path.relpath(root, home).split(os.sep)
            dirs[:] = [d for d in dirs if not _skip(rel + [d])]
            out = os.path.join(dst, *rel)
            os.makedirs(out, exist_ok=True)
            for name in files:
                if _skip(rel + [name]):
                    continue
                src = os.path.join(root, name)
                try:
                    if name.endswith(SQLITE):
                        copy_sqlite(src, os.path.join(out, name))
                    else:
                        shutil.copy2(src, os.path.join(out, name))
                except (FileNotFoundError, sqlite3.Error):
                    continue


def restore_home(src, home):
    """Put a state's copy back into a fresh app home, over what the stack made."""
    for part in HOME_PARTS:
        top = os.path.join(src, part)
        if os.path.isdir(top):
            shutil.copytree(top, os.path.join(home, part), dirs_exist_ok=True)


# Wall-clock stamps a resumed run moves by the time since the save: {file under runtime/<profile>: keys}.
WALL_STAMPS = {"timer.json": ("end", "updated"), "driver-invite.json": ("created",), "on-air.json": ("alive",)}
TIMER_TAB_STAMPS = ("race end (utc)", "updated (utc)")


def shift_stamps(runtime_dir, seconds):
    """Move the wall-clock stamps of a restored runtime by `seconds`, so a timer runs on with
    the time it had left and the event is as old as it was at the seam."""
    for name, keys in WALL_STAMPS.items():
        path = os.path.join(runtime_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict):
            continue
        for key in keys:
            if finite(doc.get(key)):
                doc[key] = doc[key] + seconds
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)


def shift_race_state(runtime_dir, seconds):
    """Move the race state and distance history the current race recording keeps by
    `seconds`, the state through the relay's own restore and keep, so the restarted
    relay counts on from the seam."""
    import race_distance
    import race_recording
    path = race_recording.current_path(runtime_dir)
    if path is None or not os.path.isfile(path):
        return
    store = race_recording.Store(path)
    try:
        text = store.meta("race_state")
        if not text:
            return
        doc = json.loads(text)
        race = race_distance.Race(None)
        if not race.restore_state(doc, 0.0):
            raise ValueError("the kept race state is malformed")
        doc.update(race.state(seconds))
        store.set_meta("race_state", json.dumps(doc, separators=(",", ":")))
        hist = json.loads(store.meta("race_history") or "null")
        if isinstance(hist, dict) and isinstance(hist.get("history"), dict) and finite(hist["history"].get("base")):
            hist["history"]["base"] += seconds
            store.set_meta("race_history", json.dumps(hist, separators=(",", ":")))
    finally:
        store.close()


def _moved_crash(crash, seconds):
    """A copy of the relay's kept crash with its wall times moved by `seconds`: the keys
    ending in `_wall` and each red flag's `at` and `silent_at`."""
    def move(v):
        return v + seconds if finite(v) else v

    def red(r):
        return dict(r, at=move(r.get("at")), silent_at=move(r.get("silent_at"))) if isinstance(r, dict) else r

    def walls(d):
        out = dict(d)
        for k, v in d.items():
            if k.endswith("_wall"):
                out[k] = {n: move(t) for n, t in v.items()} if isinstance(v, dict) else move(v)
        if "red" in out:
            out["red"] = red(out["red"])
        return out
    out = walls(crash)
    if isinstance(out.get("grid"), dict):
        out["grid"] = walls(out["grid"])
    return out


def shift_crash(runtime_dir, seconds):
    """Move the wall times of the crash the relay keeps in its actions file by `seconds`."""
    import driver_race
    path = os.path.join(runtime_dir, driver_race.ACTIONS)
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return
    if not isinstance(doc, dict) or not isinstance(doc.get("crash"), dict):
        return
    doc["crash"] = _moved_crash(doc["crash"], seconds)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def _utc(text):
    try:
        stamp = datetime.datetime.strptime(text.strip().rstrip("Zz").split(".", 1)[0].replace("T", " "),
                                           "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return stamp.replace(tzinfo=datetime.timezone.utc)


def shift_timer_tab(rows, seconds):
    """A copy of the Sheet's Timer tab rows with its UTC stamps moved by `seconds`."""
    out = [list(r) for r in rows]
    for r in out:
        if len(r) >= 2 and str(r[0]).strip().lower() in TIMER_TAB_STAMPS:
            stamp = _utc(str(r[1] or ""))
            if stamp is not None:
                r[1] = (stamp + datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return out


def move_to_now(wall, now, runtime_dir, channels_dir=None, sheet=None):
    """Move a restored state's wall-clock stamps by the time since it was saved at `wall`:
    the runtime files, the stub channels' stall and freeze windows and the Sheet's Timer tab.
    Returns those seconds. The race recording's samples and the health history keep their
    times; its kept race state and crash move."""
    gap = now - wall if finite(wall) else 0.0
    if gap <= 0:
        return 0.0
    shift_stamps(runtime_dir, gap)
    shift_race_state(runtime_dir, gap)
    shift_crash(runtime_dir, gap)
    if channels_dir:
        shift_channels(channels_dir, gap)
    rows = sheet.tab("Timer") if sheet is not None else None
    if rows is not None:
        sheet.set_tab("Timer", shift_timer_tab(rows, gap))
    return gap


def shift_channels(channels_dir, seconds):
    """Move the stall and freeze windows of the stub's channel files by `seconds`."""
    try:
        names = sorted(n for n in os.listdir(channels_dir) if n.endswith(".json"))
    except OSError:
        return
    for name in names:
        path = os.path.join(channels_dir, name)
        try:
            with open(path, encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        for key in ("stall", "freeze"):
            window = doc.get(key) if isinstance(doc, dict) else None
            if isinstance(window, dict):
                for edge in ("at", "until"):
                    if finite(window.get(edge)):
                        window[edge] += seconds
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)


def copy_channels(stub_dir, dst):
    """The stream stub's channel files and rendered cards."""
    for part in ("channels", "cards"):
        top = os.path.join(stub_dir, part)
        if os.path.isdir(top):
            shutil.copytree(top, os.path.join(dst, part), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns(".lock*", "*.tmp"))


def write_state(folder, doc):
    """`doc` as the state's state.json, readable only by the user."""
    private_dir(folder)
    path = os.path.join(folder, STATE_FILE)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(dict(doc, version=VERSION), fh)
    os.replace(path + ".tmp", path)
    return path


def read_state(folder):
    """The state.json of `folder`; StateError when it is missing or of another version."""
    try:
        with open(os.path.join(folder, STATE_FILE), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError) as exc:
        raise StateError(f"no chapter state in {folder}: {exc}") from None
    if not isinstance(doc, dict) or doc.get("version") != VERSION:
        raise StateError(f"the chapter state in {folder} is of another version")
    return doc


SEAM_BRIDGE_S = 10.0    # the longest wait for a view's new recording that its old one covers


def merge_timeline(old, new, seam, kept_steps):
    """One timeline from the run that recorded up to the seam (`old`) and the run that
    recorded from it (`new`), both in the old run's time base. From `old` it keeps the steps
    in `kept_steps` (those that ran before the seam), the recordings and shots that started
    before `seam`, each recording ended at the seam at the latest; everything of `new`
    follows. A recording open at the seam plays on until its view's new recording starts,
    when that is within SEAM_BRIDGE_S, so the view stays on the stage while its page reopens.
    Intro, outro and scenario come from `new`."""
    reopened = {}
    for r in new.get("recordings", []):
        if seam <= r["start"] <= seam + SEAM_BRIDGE_S:
            reopened[r["view"]] = min(r["start"], reopened.get(r["view"], r["start"]))

    def cut(r):
        end, until = r.get("end"), reopened.get(r["view"], seam)
        return dict(r, end=round(until if end is None else min(end, until), 3))
    steps = [s for s in old.get("steps", []) if s["id"] in kept_steps] + list(new.get("steps", []))
    recordings = [cut(r) for r in old.get("recordings", []) if r["start"] < seam] + list(new.get("recordings", []))
    shots = [s for s in old.get("shots", []) if s["start"] < seam] + list(new.get("shots", []))
    navs = [n for n in old.get("navigations", []) if n["start"] < seam] + list(new.get("navigations", []))
    out = {k: v for k, v in new.items() if k not in ("steps", "recordings", "shots", "navigations")}
    out.update(steps=sorted(steps, key=lambda s: s["start"]), recordings=recordings)
    if shots:
        out["shots"] = shots
    if navs:
        out["navigations"] = navs
    return out


def resume_args(runtime_dir):
    """The relay flags that bring a restored relay back where it was, from the on-air record
    an event relay keeps (`on-air.json`): --qualifying, --stint N or none."""
    try:
        with open(os.path.join(runtime_dir, "on-air.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(doc, dict):
        return []
    if doc.get("mode") == "qualifying":
        return ["--qualifying"]
    stint = doc.get("stint")
    if isinstance(stint, int) and not isinstance(stint, bool) and stint >= 1:
        return ["--stint", str(stint)]
    return []


def obs_doc(snapshot):
    """What a state keeps of OBS from its `snapshot()`: the program and preview scene, every
    scene item's visibility, each input's mute and volume, and whether it streams. Input
    settings stay out: they name this run's ports."""
    return {"program": snapshot["scene"], "preview": snapshot.get("preview"),
            "studio_mode": bool(snapshot.get("studio_mode")),
            "items": [[scene, i["id"], bool(i["enabled"])] for scene, items in snapshot["scenes"].items()
                      for i in items],
            "inputs": {n: {"muted": bool(i["muted"]), "volume_db": i["volume_db"]}
                       for n, i in snapshot["inputs"].items()},
            "streaming": bool(snapshot["stream"]["active"])}


def collection_with_items(collection, doc):
    """A copy of the scene `collection` whose items show as the saved OBS `doc` had them, so
    OBS starts with the saved picture: a restarted relay reads once which feed it shows."""
    out = copy.deepcopy(collection)
    saved = {(scene, item): on for scene, item, on in doc["items"]}
    for source in out.get("sources", []):
        if source.get("id") != "scene":
            continue
        for item in (source.get("settings") or {}).get("items", []):
            key = (source.get("name"), item.get("id"))
            if key in saved:
                item["visible"] = saved[key]
    return out


def obs_requests(doc, snapshot, keep=()):
    """The obs-websocket requests that turn an OBS showing `snapshot` into the saved `doc`.
    Scenes and inputs the running collection lacks are left out, and so are the items and
    inputs of the sources in `keep`: a restarted relay set those itself."""
    out = []
    scenes = {scene: {i["id"]: bool(i["enabled"]) for i in items} for scene, items in snapshot["scenes"].items()}
    kept = {(scene, i["id"]) for scene, items in snapshot["scenes"].items() for i in items if i["source"] in keep}
    for scene, item, enabled in doc["items"]:
        if item in scenes.get(scene, {}) and scenes[scene][item] != enabled and (scene, item) not in kept:
            out.append(("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item, "sceneItemEnabled": enabled}))
    for name, inp in doc["inputs"].items():
        now = snapshot["inputs"].get(name)
        if now is None or name in keep:
            continue
        if bool(now["muted"]) != inp["muted"]:
            out.append(("SetInputMute", {"inputName": name, "inputMuted": inp["muted"]}))
        if finite(inp["volume_db"]) and now["volume_db"] != inp["volume_db"]:
            out.append(("SetInputVolume", {"inputName": name, "inputVolumeDb": inp["volume_db"]}))
    if doc["studio_mode"] != bool(snapshot.get("studio_mode")):
        out.append(("SetStudioModeEnabled", {"studioModeEnabled": doc["studio_mode"]}))
    if doc["studio_mode"] and doc["preview"] in scenes and doc["preview"] != snapshot.get("preview"):
        out.append(("SetCurrentPreviewScene", {"sceneName": doc["preview"]}))
    if doc["program"] in scenes and doc["program"] != snapshot["scene"]:
        out.append(("SetCurrentProgramScene", {"sceneName": doc["program"]}))
    if doc["streaming"] and not snapshot["stream"]["active"]:
        out.append(("StartStream", {}))
    return out


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
