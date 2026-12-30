#!/usr/bin/env python3
"""Stdlib unit checks for broadcast Part control (src/scripts/parts.py + relay
PartStore/ProducerSource/apply). Run: python3 tests/test_parts.py"""
import importlib.util, json, os, sys, tempfile, threading, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import parts as m  # pure module
import producer as pm  # pure Producer-tab classifier (same sys.path as parts)

# The relay module has a hyphenated filename, so it is loaded by path.
_rspec = importlib.util.spec_from_file_location(
    "irofeeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
R = importlib.util.module_from_spec(_rspec); _rspec.loader.exec_module(R)

ROWS3 = [{"part": "Part 1", "producer": "A", "magicdns": "a", "stream_key": "key1"},
         {"part": "Part 2", "producer": "B", "magicdns": "b", "stream_key": "key2"},
         {"part": "Part 3", "producer": "C", "magicdns": "c", "stream_key": "key3"}]


def t_parts_intent_phrase():
    assert m.parts_intent_phrase("start", "1") == "START PART 1"
    assert m.parts_intent_phrase("end", "3") == "END PART 3"
    assert m.parts_intent_phrase("start", "Q") == "START PART Q"
    assert m.parts_intent_phrase("start", 1) == "START PART 1"  # int back-compat


def t_normalize_intent():
    assert m.normalize_intent("  end   part 2 ") == "END PART 2"
    assert m.normalize_intent("Start Part 1") == "START PART 1"
    assert m.normalize_intent(None) == ""


def t_part_confirm_token():
    assert m.part_confirm_token("Part 1") == "1"
    assert m.part_confirm_token("part 2") == "2"
    assert m.part_confirm_token("Q") == "Q"
    assert m.part_confirm_token("Part Q") == "Q"
    assert m.part_confirm_token("  Part   3 ") == "3"


def t_view_model_qualifying_confirm_phrase():
    # A single Q row, ready to start -> confirm phrase reads START PART Q.
    q = [{"part": "Q", "producer": "A"}]
    vm = m.parts_view_model(q, {"index": 1, "live": False}, stream_active=False)
    assert vm["action"] == "start" and vm["confirm_phrase"] == "START PART Q"
    vm2 = m.parts_view_model(q, {"index": 1, "live": False}, stream_active=True)
    assert vm2["action"] == "end" and vm2["confirm_phrase"] == "END PART Q"


def t_stream_active_param():
    # The client passes the OBS truth it already polled, so /parts/data skips its own
    # obs-ws read. Absent or unknown gives None and the relay reads OBS itself.
    assert m.stream_active_param("1") is True
    assert m.stream_active_param("true") is True
    assert m.stream_active_param("0") is False
    assert m.stream_active_param("false") is False
    assert m.stream_active_param(None) is None
    assert m.stream_active_param("") is None
    assert m.stream_active_param("maybe") is None


def t_view_model_ready_offers_start():
    vm = m.parts_view_model(ROWS3, {"index": 1, "live": False}, stream_active=False)
    assert vm["enabled"] and vm["count"] == 3
    assert vm["action"] == "start" and vm["index"] == 1
    assert vm["confirm_phrase"] == "START PART 1" and vm["complete"] is False
    assert len(vm["parts"]) == 3 and vm["parts"][1]["label"] == "Part 2"


def t_view_model_live_offers_end_from_obs():
    # file says not live, OBS says active -> OBS wins, it is authoritative
    vm = m.parts_view_model(ROWS3, {"index": 1, "live": False}, stream_active=True)
    assert vm["live"] is True and vm["action"] == "end"
    assert vm["confirm_phrase"] == "END PART 1"


def t_view_model_after_end_offers_next():
    vm = m.parts_view_model(ROWS3, {"index": 2, "live": False}, stream_active=False)
    assert vm["action"] == "start" and vm["index"] == 2
    assert vm["confirm_phrase"] == "START PART 2" and vm["next_index"] == 3


def t_view_model_last_part_complete():
    vm = m.parts_view_model(ROWS3, {"index": 4, "live": False}, stream_active=False)
    assert vm["complete"] is True and vm["action"] is None


def t_view_model_no_parts_disabled():
    vm = m.parts_view_model([], {"index": 1, "live": False}, stream_active=False)
    assert vm["enabled"] is False and vm["action"] is None


def t_view_model_falls_back_to_file_live():
    vm = m.parts_view_model(ROWS3, {"index": 2, "live": True}, stream_active=None)
    assert vm["live"] is True and vm["action"] == "end" and vm["index"] == 2


def t_validate_start_ok():
    ok, res = m.validate_start({"index": 1, "intent": "START PART 1"},
                               ROWS3, {"index": 1, "live": False})
    assert ok and res == 1


def t_validate_start_bad_phrase():
    ok, res = m.validate_start({"index": 1, "intent": "go"},
                               ROWS3, {"index": 1, "live": False})
    assert not ok and res[1] == 403


def t_validate_start_wrong_index():
    ok, res = m.validate_start({"index": 2, "intent": "START PART 2"},
                               ROWS3, {"index": 1, "live": False})
    assert not ok and res[1] == 409


def t_validate_start_bad_index_type():
    ok, res = m.validate_start({"index": "x", "intent": "START PART x"},
                               ROWS3, {"index": 1, "live": False})
    assert not ok and res[1] == 400


def t_validate_start_qualifying_token():
    q = [{"part": "Q"}]
    ok, res = m.validate_start({"index": 1, "intent": "START PART Q"},
                               q, {"index": 1, "live": False})
    assert ok and res == 1
    bad, r2 = m.validate_start({"index": 1, "intent": "START PART 1"},
                               q, {"index": 1, "live": False})
    assert not bad and r2[1] == 403          # numeric phrase rejected for a Q part


def t_validate_end_ok():
    ok, res = m.validate_end({"intent": "END PART 2"}, ROWS3, {"index": 2, "live": True})
    assert ok and res == 2


def t_validate_end_bad_phrase():
    ok, res = m.validate_end({"intent": "nope"}, ROWS3, {"index": 2, "live": True})
    assert not ok and res[1] == 403


def t_validate_end_qualifying_token():
    q = [{"part": "Q"}]
    ok, res = m.validate_end({"intent": "END PART Q"}, q, {"index": 1, "live": True})
    assert ok and res == 1


def t_partstore_default_and_transitions():
    d = tempfile.mkdtemp()
    ps = R.PartStore(os.path.join(d, "part.json"))
    assert ps.get() == {"index": 1, "live": False}
    assert ps.mark_live(1) == {"index": 1, "live": True}
    assert ps.end() == {"index": 2, "live": False}
    # persisted -> a fresh store reloads the advanced pointer
    ps2 = R.PartStore(os.path.join(d, "part.json"))
    assert ps2.get() == {"index": 2, "live": False}


def t_partstore_records_the_mode_of_its_index():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "part.json")
    ps = R.PartStore(p)
    ps.mode = lambda: "qualifying"
    ps.mark_live(2)
    with open(p, encoding="utf-8") as fh:
        assert json.load(fh) == {"index": 2, "live": True, "mode": "qualifying"}, \
            "the file names the mode its Part index belongs to"
    assert ps.get() == {"index": 2, "live": True}, "the state stays index and live"


def t_partstore_keeps_the_event_mode_written_beside_it():
    d = tempfile.mkdtemp()
    p = os.path.join(d, "part.json")
    ps = R.PartStore(p, mode=lambda: "race")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"index": 1, "live": False, "mode": "qualifying", "event_mode": "qualifying"}, fh)
    ps.reset()
    ps.mark_live(1)
    ps.end()
    with open(p, encoding="utf-8") as fh:
        assert json.load(fh) == {"index": 2, "live": False, "mode": "race", "event_mode": "qualifying"}, \
            "the relay keeps the mode event start recorded"


def t_partstore_ignores_corrupt_file():
    d = tempfile.mkdtemp(); p = os.path.join(d, "part.json")
    with open(p, "w", encoding="utf-8") as fh:
        fh.write("{not json")
    assert R.PartStore(p).get() == {"index": 1, "live": False}


def t_partstore_type_checks_load():
    d = tempfile.mkdtemp(); p = os.path.join(d, "part.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"index": "x", "live": "yes"}, fh)
    assert R.PartStore(p).get() == {"index": 1, "live": False}


def t_partstore_reset():
    d = tempfile.mkdtemp()
    ps = R.PartStore(os.path.join(d, "part.json"))
    ps.mark_live(3)
    assert ps.get() == {"index": 3, "live": True}
    assert ps.reset() == {"index": 1, "live": False}
    # persisted -> a fresh store reloads the reset pointer
    assert R.PartStore(os.path.join(d, "part.json")).get() == {"index": 1, "live": False}


def t_apply_stream_service_for_ref_happy():
    calls, seen = {}, {}
    def fetch(u):
        return "Platform,Channel\nyoutube,@x\n"
    def post(u, o):
        calls["ref"] = o["ref"]
        return b'{"ok":true,"action":"get_stream_key","key":"SECRET"}'
    def set_service(platform, key):
        seen["p"] = platform; seen["k"] = key; return True, "ok"
    ok, note = R.apply_stream_service_for_ref("key2", "http://chan", "http://push",
                                              set_service, fetch=fetch, post=post)
    assert ok and calls["ref"] == "key2" and seen["p"] == "youtube" and seen["k"] == "SECRET"
    assert "SECRET" not in note   # key never leaks into the note


def t_apply_stream_service_for_ref_webhook_error():
    def fetch(u):
        return "Platform,Channel\nyoutube,@x\n"
    def post(u, o):
        return b'{"ok":false,"error":"bad ref"}'
    ok, note = R.apply_stream_service_for_ref("keyX", "c", "p",
                                              lambda a, b: (True, ""),
                                              fetch=fetch, post=post)
    assert not ok and note == "bad ref"


def t_apply_stream_service_for_ref_no_push_url():
    ok, note = R.apply_stream_service_for_ref("k", "c", "",
                                              lambda a, b: (True, ""))
    assert not ok and "SHEET_PUSH_URL" in note


DUAL_CSV = "Platform,Channel\nyoutube,@x\ntwitch,https://twitch.tv/x\n"


class _Obs:
    def __init__(self):
        self.calls = []

    def set_stream_service(self, platform, key):
        self.calls.append(("service", platform))
        return True, ""

    def set_stream_loopback(self, url):
        self.calls.append(("loopback", url))
        return True, ""


def _key_post(u, o):
    return json.dumps({"ok": True, "action": "get_stream_key", "key": "K-" + o["ref"]}).encode()


def t_part_target_solo_dual_goes_through_simulcast():
    obs, handed = _Obs(), {}
    class Sim:
        PLATFORMS = ("youtube", "twitch")
        @staticmethod
        def apply_dual(refs, fetch_key, runtime_dir, set_loopback):
            handed["keys"] = {pf: fetch_key(r)[0] for pf, r in refs.items()}
            handed["dir"] = runtime_dir
            return set_loopback("rtmp://127.0.0.1:53005/live")[0], "set on both"
    row = {"stream_key": "yt", "twitch_stream_key": "tw"}
    ok, note, dual = R.apply_part_stream_target(
        row, True, "c", "p", obs, "/runtime", fetch=lambda u: DUAL_CSV, post=_key_post, sc=Sim)
    assert ok and dual and handed == {"keys": {"youtube": "K-yt", "twitch": "K-tw"}, "dir": "/runtime"}, handed
    assert obs.calls == [("loopback", "rtmp://127.0.0.1:53005/live")], obs.calls


def t_part_target_endurance_with_both_rows_stays_direct():
    obs = _Obs()
    ok, note, dual = R.apply_part_stream_target(
        {"stream_key": "yt"}, False, "c", "p", obs, "/runtime", fetch=lambda u: DUAL_CSV, post=_key_post)
    assert ok and not dual and obs.calls == [("service", "youtube")], obs.calls
    assert "K-yt" not in note


def t_part_target_solo_dual_without_twitch_ref_is_refused():
    obs = _Obs()
    ok, note, dual = R.apply_part_stream_target(
        {"stream_key": "yt"}, True, "c", "p", obs, "/runtime", fetch=lambda u: DUAL_CSV, post=_key_post)
    assert not ok and dual and "Twitch Stream Key" in note and not obs.calls, (note, obs.calls)


def t_part_target_solo_single_platform_stays_direct():
    obs = _Obs()
    ok, note, dual = R.apply_part_stream_target(
        {"stream_key": "tw"}, True, "c", "p", obs, "/runtime",
        fetch=lambda u: "Platform,Channel\ntwitch,https://twitch.tv/x\n", post=_key_post)
    assert ok and not dual and obs.calls == [("service", "twitch")], obs.calls


def t_simulcast_view_names_states_only():
    st = {"targets": {"youtube": {"state": "live", "error": ""},
                      "twitch": {"state": "retrying", "error": "Connection refused"}}}
    assert R.simulcast_view(st) == {"youtube": {"state": "live", "error": ""},
                                    "twitch": {"state": "retrying", "error": "Connection refused"}}
    assert R.simulcast_view(None) == {"youtube": {"state": "offline", "error": ""},
                                      "twitch": {"state": "offline", "error": ""}}


def t_producer_source_empty_when_no_url():
    assert R.ProducerSource(None).get() == []


def t_producer_source_parses_on_refresh():
    ps = R.ProducerSource("http://x")
    ps._fetch_text = lambda timeout=15: (
        "Part,Producer,MagicDNS,Stream Key\nPart 1,A,a,key1\nPart 2,B,b,key2\n")
    assert ps.refresh() is True
    assert ps.get() == [
        {"part": "Part 1", "producer": "A", "magicdns": "a", "stream_key": "key1"},
        {"part": "Part 2", "producer": "B", "magicdns": "b", "stream_key": "key2"}]


def t_last_part_condition():
    # The relay's /parts/end branch detects "this was the last part" from live plus
    # index == count, which decides whether to spawn `event stop`.
    rows = [{"part": "P1"}, {"part": "P2"}]
    vm = m.parts_view_model(rows, {"index": 2, "live": True}, stream_active=True)
    assert vm["live"] and vm["index"] == vm["count"]      # last part is live
    vm1 = m.parts_view_model(rows, {"index": 1, "live": True}, stream_active=True)
    assert not (vm1["index"] == vm1["count"])             # not the last part


def t_part_kind_classifies_q_vs_numeric():
    assert pm.part_kind("Q") == "qualifying"
    assert pm.part_kind("q") == "qualifying"
    assert pm.part_kind(" Qualifying ") == "qualifying"
    assert pm.part_kind("Q1") == "qualifying"
    assert pm.part_kind("Part 1") == "race"
    assert pm.part_kind("1") == "race"
    assert pm.part_kind("") == "race"
    assert pm.part_kind(None) == "race"
    assert pm.part_kind("Part Q1") == "race"  # contains but doesn't START with Q


def t_active_producer_rows_filters_by_mode():
    rows = [{"part": "Part 1"}, {"part": "Q"}, {"part": "Part 2"}]
    race = pm.active_producer_rows(rows, "race")
    assert [r["part"] for r in race] == ["Part 1", "Part 2"]
    qual = pm.active_producer_rows(rows, "qualifying")
    assert [r["part"] for r in qual] == ["Q"]
    # unknown mode -> race subset; empty or None -> []
    assert [r["part"] for r in pm.active_producer_rows(rows, "x")] == ["Part 1", "Part 2"]
    assert pm.active_producer_rows([], "race") == []
    assert pm.active_producer_rows(None, "qualifying") == []


def t_start_part_sets_the_twitch_title_before_obs_sends():
    import test_console_gate as gate
    steps = []

    class Store:
        def get(self): return {"index": 1, "live": False}
        def mark_live(self, _i): steps.append("marked")

    class Sync:
        def at_start(self):
            steps.append("title")
            return {"ok": False, "error": "no public stream"}

    class Obs:
        def read_obs_state(self, *_a): return {"stream": {"active": False}}, ""

    G = gate.m
    relay = G.Relay(gate._FakeSource(gate._URLS8, [("https://youtu.be/a", "Alice", "1", 2)]),
                    [53001, 53002], gate.LOGDIR)
    relay._obs, relay.twitch_title_sync, relay.simulcast_dir = Obs(), Sync(), gate.LOGDIR
    relay._set_obs_stream = lambda *_a, **_k: (steps.append("stream") or True, "")
    source = type("S", (), {"get": lambda self: ROWS3})()
    handler = G.make_handler(relay, part_store=Store(), producer_source=source)
    keep = G.apply_part_stream_target, G.simulcast.wait_live, G.simulcast.client_status
    G.simulcast.wait_live = lambda *_a: {"state": G.simulcast.LIVE}
    G.simulcast.client_status = lambda *_a, **_k: {}
    server = G.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for dual, want in ((True, ["title", "stream", "marked"]), (False, ["stream", "marked"])):
            del steps[:]
            G.apply_part_stream_target = lambda *_a, d=dual, **_k: (True, "", d)
            req = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}/parts/start",
                data=json.dumps({"intent": "START PART 1", "index": 1}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                body = json.load(r)
            assert steps == want, steps
            assert body["ok"], "a title problem never fails the start"
            assert ("twitch_title" in body) is dual, body
    finally:
        G.apply_part_stream_target, G.simulcast.wait_live, G.simulcast.client_status = keep
        server.shutdown()
        server.server_close()


def t_start_part_takes_a_health_sample_at_once():
    import test_console_gate as gate
    G = gate.m
    with tempfile.TemporaryDirectory() as directory:
        store = G.HealthStore(os.path.join(directory, "health.db"))
        relay = G.Relay(gate._FakeSource(gate._URLS8, [("https://youtu.be/a", "Alice", "1", 2)]),
                        [53001, 53002], gate.LOGDIR)
        relay._obs = type("Obs", (), {"read_obs_state": lambda self, *_a: ({"stream": {"active": False}}, "")})()
        relay._set_obs_stream = lambda *_a, **_k: (True, "")
        parts = type("P", (), {"get": lambda self: {"index": 1, "live": False}, "mark_live": lambda self, _i: None})()
        source = type("S", (), {"get": lambda self: ROWS3})()
        handler = G.make_handler(relay, part_store=parts, producer_source=source, health_store=store)
        keep = G.apply_part_stream_target
        G.apply_part_stream_target = lambda *_a, **_k: (True, "", False)
        server = G.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{server.server_address[1]}/parts/start",
                data=json.dumps({"intent": "START PART 1", "index": 1}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as r:
                assert json.load(r)["ok"]
            started = [e["ts"] for e in store.events(0, 1e12) if e["type"] == "part_start"]
            assert [s["ts"] for s in store.query(0, 1e12)] == started and started, \
                "a broadcast shorter than the heartbeat still needs a sample for its report"
        finally:
            G.apply_part_stream_target = keep
            server.shutdown()
            server.server_close()
            store.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
