#!/usr/bin/env python3
"""Stdlib unit checks for solo relay mode (#302). Run: python3 tests/test_solo.py"""
import importlib.util, os, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LOGDIR = tempfile.mkdtemp(prefix="racecast-test-solo-")
spec = importlib.util.spec_from_file_location(
    "irofeeds_solo", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def _solo_relay():
    return m.Relay(None, [], LOGDIR, solo=True, sheet_id="abc", league_name="Solo")


def t_solo_relay_has_no_feeds():
    r = _solo_relay()
    assert r.solo is True
    assert r.feeds == {}
    assert r.race_source is None and r.qual_source is None
    assert r.pov is None                      # no pov_source passed


def t_endurance_relay_still_has_ab_and_solo_false():
    class _Src:
        def get(self): return ["u1", "u2"]
        def get_rows(self): return [("u1", "", "", 1), ("u2", "", "", 2)]
        def refresh(self, timeout=None): pass
        def health(self): return {"ok": True}
    r = m.Relay(_Src(), [53001, 53002], LOGDIR)
    assert r.solo is False
    assert set(r.feeds) == {"A", "B"}


def t_solo_status_is_feedless_and_shaped():
    r = _solo_relay()
    s = r.status()
    assert s["mode"] == "solo" and s["solo"] is True
    assert s["feeds"] == {}
    assert s["live"] == {"feed": None, "stint": None, "mode": "solo"}
    assert s["league"]["sheet_id"] == "abc"
    assert "health" in s and "obs" in s


def t_solo_feed_controls_are_guarded_not_crashing():
    r = _solo_relay()
    assert r.live_feed() is None
    assert r.on_air_row_idx() == 0
    assert r.live_row_map() == {}
    assert r.live_schedule_row() is None
    for call in (r.next_auto, r.reload, lambda: r.set_stint(2), lambda: r.resync_to_stint(2)):
        out = call()
        assert out.get("solo") is True and "error" in out


def t_solo_switches_to_qualifying_without_touching_feeds():
    r = _solo_relay()
    out = r.set_mode("qualifying")
    assert "error" not in out, out
    assert r.mode == "qualifying" and r.feeds == {}
    assert out["solo"] is True and out["qualifying"] == {"active": True}, out


def t_a_solo_relay_starts_in_qualifying_mode_when_asked():
    r = m.Relay(None, [], LOGDIR, solo=True, sheet_id="abc", league_name="Solo", mode="qualifying")
    assert r.mode == "qualifying", "a solo relay has no Qualifying tab and still resumes qualifying"


def t_a_solo_relay_records_qualifying_mode_for_a_restart():
    import json
    import tempfile
    r = _solo_relay()
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "on-air.json")
        state = {"stint": None, "at": None}
        r.set_mode("qualifying")
        m._on_air_tick(r, path, state, lambda: 100.0)
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh).get("mode") == "qualifying", "a silent solo relay resumes from the record"
        r.set_mode("race")
        m._on_air_tick(r, path, state, lambda: 101.0)
        with open(path, encoding="utf-8") as fh:
            assert "mode" not in json.load(fh)


def t_solo_switches_back_to_race():
    r = _solo_relay()
    r.set_mode("qualifying")
    out = r.set_mode("race")
    assert r.mode == "race" and out["qualifying"] == {"active": False}, out
    assert "error" in r.set_mode("bogus") and r.mode == "race"


def t_endurance_set_mode_is_unchanged():
    refreshed = []

    class _Src:
        def get(self): return ["u1", "u2"]
        def get_rows(self): return [("u1", "", "", 1), ("u2", "", "", 2)]
        def refresh(self, timeout=None): refreshed.append(timeout)
        def health(self): return {"ok": True}
    r = m.Relay(_Src(), [53001, 53002], LOGDIR)
    assert "error" in r.set_mode("qualifying"), "endurance without a Qualifying tab still refuses"
    r = m.Relay(_Src(), [53001, 53002], LOGDIR, qual_source=_Src())
    out = r.set_mode("qualifying")
    assert r.mode == "qualifying" and refreshed, "endurance still refreshes the qualifying schedule"
    assert out["qualifying"]["active"] is True


def t_solo_heartbeat_paths_never_crash():
    import time as _t
    r = _solo_relay()
    now = _t.time()
    # the heartbeat body constituents must not raise in solo, where there are no A/B feeds
    r._sample_connectivity()
    r._refresh_health(now)
    snap = r._health_snapshot(now)          # feed fields NULL, POV/system fields present
    assert snap["feed_a_state"] is None and snap["feed_b_state"] is None
    assert snap["live_feed"] is None
    r.auto_failover = True                   # even opted-in, solo must early-return
    r._maybe_auto_failover(now)              # must not KeyError on feeds[None]


def t_solo_auto_cover_is_a_noop():
    # Solo has no A/B feed to cover: the tick used to index feeds[None] and raise
    # a KeyError on every poll (swallowed at debug level by the loop).
    touched = []

    class _NoObs:
        def __getattr__(self, name):
            touched.append(name)
            raise AttributeError(name)
    saved = m._obs_ws
    m._obs_ws = _NoObs()
    try:
        r = _solo_relay()
        r._maybe_auto_cover(1000.0)
        assert touched == [], "solo auto-cover must not touch OBS: %s" % touched
        assert r._cover_fired is False and r._cover_auto_owned is False
    finally:
        m._obs_ws = saved


def t_solo_health_never_crashes_with_auto_feed_arm():
    # RACECAST_MANUAL_FEED_ARM=0 (machine .env) turned off the early return in
    # _compute_desync; solo then indexed feeds[None], killed the heartbeat
    # thread and turned /status into a 500 ("relay not responding").
    import time as _t
    r = _solo_relay()
    r.manual_feed_arm = False
    now = _t.time()
    r._desync_active, r._desync_since = True, now - 60   # stale state must be cleared
    r._refresh_health(now)
    assert r._desync == {"active": False}
    assert r._desync_active is False and r._desync_since is None
    s = r.status()                           # the /status payload, was a 500
    assert s["mode"] == "solo" and set(s["health"]) == {"level", "reasons", "since_s"}


def _get_json(srv, path, body=None):
    import json, urllib.error, urllib.request
    url = "http://127.0.0.1:%d%s" % (srv.server_address[1], path)
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def _solo_server(**kw):
    import threading
    srv = m.ThreadingHTTPServer(("127.0.0.1", 0), m.make_handler(_solo_relay(), **kw))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def t_solo_schedule_rows_are_empty():
    assert m.schedule_rows(_solo_relay()) == [], "solo has no schedule source, so no rows"


def t_solo_schedule_data_is_an_empty_schedule_not_a_500():
    srv = _solo_server()
    try:
        status, body = _get_json(srv, "/schedule/data")
    finally:
        srv.shutdown()
    assert status == 200, (status, body)
    assert body["rows"] == [] and body["source"] is None, body


def t_solo_cue_send_reaches_the_store_not_a_500():
    store = m.CueStore(os.path.join(tempfile.mkdtemp(), "cues.json"))
    srv = _solo_server(cue_store=store)
    try:
        status, body = _get_json(srv, "/cues/send",
                                 {"target": "all", "level": "info", "text": "wrap up"})
    finally:
        srv.shutdown()
    assert status == 200, (status, body)
    assert "error" not in body, body


def t_handlers_read_the_schedule_through_the_solo_safe_accessor():
    with open(os.path.join(ROOT, "src", "relay", "racecast-feeds.py"), encoding="utf-8") as fh:
        src = fh.read()
    assert "relay.source.get_rows()" not in src, \
        "relay.source is None in solo; handlers must call schedule_rows(relay)"


def _reflected_pov_scene(solo):
    import time as _t
    r = _solo_relay() if solo else m.Relay(None, [], LOGDIR, solo=True)
    r.solo = solo
    seen = []

    class _Obs:
        def set_scene_item_enabled(self, scene, source, enabled):
            seen.append((scene, source, enabled))
            return True, ""
    r._obs = _Obs()
    r._reflect_pov(True)
    for _ in range(100):
        if seen:
            break
        _t.sleep(0.01)
    return seen


def t_pov_toggle_targets_program_in_solo():
    assert _reflected_pov_scene(True) == [("Program", "Feed POV", True)], \
        "Feed POV lives in the Program scene of the solo collections"


def t_pov_toggle_targets_stint_in_endurance():
    assert _reflected_pov_scene(False) == [("Stint", "Feed POV", True)]


def t_solo_status_carries_the_template():
    # The panel tells solo POV from solo commentary (#730), e.g. for the tyres tile.
    r = _solo_relay()
    old = os.environ.get("RACECAST_TEMPLATE")
    os.environ["RACECAST_TEMPLATE"] = "commentary"
    try:
        assert r.status().get("template") == "commentary", r.status()
    finally:
        if old is None:
            os.environ.pop("RACECAST_TEMPLATE", None)
        else:
            os.environ["RACECAST_TEMPLATE"] = old



def t_solo_status_reads_a_blank_template_as_commentary():
    r = _solo_relay()
    old = os.environ.pop("RACECAST_TEMPLATE", None)
    try:
        assert r.status().get("template") == "commentary", r.status()
    finally:
        if old is not None:
            os.environ["RACECAST_TEMPLATE"] = old


def t_solo_preview_source_allowlist_per_template():
    q = m.solo_preview_source
    assert q("capture", "pov") == "Solo Capture Device"
    assert q("webcam", "commentary") == "Solo Webcam Device"
    assert q("tyres", "commentary") == "Solo Tyres Capture Device"
    assert q("tyres", "pov") is None, "the POV collection has no tyres capture"
    assert q("Discord Audio Capture", "pov") is None, "only the allowlist reaches OBS"


def t_solo_preview_source_route_screenshots_the_input():
    import urllib.error, urllib.request

    class FakeObs:
        def __init__(self): self.asked = []
        def get_source_screenshot(self, name, width=640, **kw):
            self.asked.append(name); return b"\xff\xd8jpeg", ""

    fake = FakeObs()
    old_obs, old_tpl = m._obs_ws, os.environ.get("RACECAST_TEMPLATE")
    m._obs_ws = fake
    os.environ["RACECAST_TEMPLATE"] = "pov"
    srv = _solo_server()
    try:
        port = srv.server_address[1]
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/preview/source/webcam", timeout=5)
        assert r.headers["Content-Type"] == "image/jpeg" and r.read() == b"\xff\xd8jpeg"
        assert fake.asked == ["Solo Webcam Device"], fake.asked
        for bad in ("tyres", "nope"):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/preview/source/{bad}", timeout=5)
                raise AssertionError(f"expected 404 for {bad}")
            except urllib.error.HTTPError as e:
                assert e.code == 404, (bad, e.code)
        assert fake.asked == ["Solo Webcam Device"], "a refused key never reaches OBS"
    finally:
        srv.shutdown()
        m._obs_ws = old_obs
        if old_tpl is None:
            os.environ.pop("RACECAST_TEMPLATE", None)
        else:
            os.environ["RACECAST_TEMPLATE"] = old_tpl


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
