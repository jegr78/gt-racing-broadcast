#!/usr/bin/env python3
"""The simulated public timing host and its probe. Run: python3 tests/test_timing_host_sim.py"""
import base64, gzip, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for sub in ("src/scripts", "tools/event-sim", "tools/event-sim/fakes"):
    sys.path.insert(0, os.path.join(ROOT, *sub.split("/")))
import expect  # noqa: E402
import league_sim  # noqa: E402
import probes  # noqa: E402
import timing_host as th  # noqa: E402
import timing_host_sim  # noqa: E402
import timing_publish  # noqa: E402
import ws_client  # noqa: E402

KEY = "fixture-timing-key"
LINK = "linkAAAAAAAAAAAAAAAAAAAA"
PNG = b"\x89PNG\r\n\x1a\nlogo"


def _connect(sim, key=KEY, link=LINK, v="1"):
    return ws_client.WsClient.connect(f"ws://127.0.0.1:{sim.port}/t/{link}/publish?v={v}",
                                      {"Authorization": f"Bearer {key}"}, timeout=5)


def _wait(test, what):
    end = time.monotonic() + 5
    while not test():
        assert time.monotonic() < end, what
        time.sleep(0.02)


def _refused(sim, needle, **kw):
    try:
        _connect(sim, **kw).close()
    except (OSError, ValueError) as exc:
        assert needle in str(exc), exc
        return
    raise AssertionError(f"the host must answer {needle}")


def t_it_takes_the_publishers_frames_and_acks_each_state():
    with timing_host_sim.TimingHostSim(key=KEY) as sim:
        conn = _connect(sim)
        conn.send_text(th.moved_frame(None))
        conn.send_text(th.state_frame(1, 0.4, b'{"v": 1, "entries": []}', None))
        ack = th.parse_host_frame(conn.recv_text(5))
        assert ack == {"t": "ack", "seq": 1, "viewers": 0, "requests_today": 0}, ack
        conn.send_text(th.brand_frame("bmw", PNG))
        conn.send_text(th.end_frame())
        _wait(lambda: sim.snapshot()["ended"] == 1, "the room's end")
        got = sim.snapshot()
        assert (got["brands"], got["problems"], got["states"]) == (["bmw"], [], 1), got
        assert got["last"] == {"v": 1, "entries": []}
        conn.close()
        _refused(sim, "410")
        _wait(lambda: sim.snapshot()["connected"] == 0, "the closed connection")


def t_it_refuses_a_wrong_key_and_another_protocol():
    with timing_host_sim.TimingHostSim(key=KEY) as sim:
        _refused(sim, "401", key="other")
        _refused(sim, "400", v="2")
        got = sim.snapshot()
        assert got["unauthorized"] == 1 and got["connections"] == 0 and KEY not in str(got), got


def t_a_frame_off_the_protocol_is_a_problem():
    with timing_host_sim.TimingHostSim(key=KEY) as sim:
        conn = _connect(sim)
        for bad in ("nonsense", '{"t": "chat"}', '{"t": "end", "why": 1}', th.brand_frame("bmw", b"<svg>"),
                    '{"t": "state", "seq": "1", "age_s": 0, "fallback": null, "data": {}}'):
            conn.send_text(bad)
        _wait(lambda: len(sim.snapshot()["problems"]) == 5, "every bad frame counted")
        assert sim.snapshot()["states"] == 0 and sim.snapshot()["brands"] == []
        conn.close()


def t_a_desk_frame_the_worker_would_drop_is_a_problem():
    z = base64.b64encode(gzip.compress(b"{}")).decode()
    put = {"t": "put", "key": "run.t0", "v": "a" * 16, "z": z, "push": True}
    fast = {"t": "fast", "dash": None, "instruments": None, "trace": {"samples": []}}
    bad = [dict(put, key="Bad Key!"), dict(put, key="k" * 65), dict(put, v="v" * 65), dict(put, v=1),
           dict(put, z="no base64!"), dict(put, z="A" * ((1 << 20) + 4)),
           dict(fast, trace={"samples": ["x" * 17000]})]
    for msg in (put, fast):
        assert not timing_host_sim.frame_problem(msg, timing_host_sim.DESK_FRAMES), msg["t"]
    for msg in bad:
        assert timing_host_sim.frame_problem(msg, timing_host_sim.DESK_FRAMES), f"the Worker drops it: {str(msg)[:90]}"
    with open(os.path.join(ROOT, "src", "timing-host", "worker.js"), encoding="utf-8") as fh:
        worker = fh.read()
    for line in ("const ITEM_KEY = /^[a-z0-9.]{1,64}$/;", "msg.v.length > 64", "const ITEM_MAX_CHARS = 1024 * 1024;",
                 "const FAST_MAX_CHARS = 16 * 1024;", "const BASE64 = /^[A-Za-z0-9+/]+={0,2}$/;"):
        assert line in worker, f"the Worker's limit changed, so must the fake's: {line}"


def t_the_products_publisher_comes_back_after_a_drop():
    with timing_host_sim.TimingHostSim(key=KEY) as sim:
        clock = [0.0]
        pub = timing_publish.Publisher(
            lambda: th.Settings(sim.http_url, KEY), lambda: LINK, lambda: (b'{"v": 1}', 0.0), lambda: "hosted",
            lambda: None, clock=lambda: clock[0],
            connect=lambda url, headers, timeout: ws_client.WsClient.connect(
                url.replace("wss://", "ws://"), headers, timeout))
        pub.step()
        _wait(lambda: sim.snapshot()["states"] == 1, "the first state")
        assert sim.drop() == 1
        _wait(lambda: sim.snapshot()["connected"] == 0, "the cut connection")
        for _ in range(4):
            clock[0] += timing_publish.BACKOFF_MIN_S
            pub.step()
        _wait(lambda: sim.snapshot()["connections"] == 2 and sim.snapshot()["states"] >= 2, "a new connection")
        pub._close()
        assert timing_host_sim.TimingHostSim().drop() == 0, "nothing to cut"


def t_a_cut_ends_the_connection_even_when_shutdown_wakes_no_reader():
    class Deaf:   # select on Windows does not report a local shutdown
        def shutdown(self, _how):
            pass

    with timing_host_sim.TimingHostSim(key=KEY) as sim:
        conn = _connect(sim)
        _wait(lambda: sim.snapshot()["connected"] == 1, "the connection")
        with sim.lock:
            sim._open = dict.fromkeys(sim._open, Deaf())
        assert sim.drop() == 1
        try:
            conn.recv_text(5)
        except ConnectionError:
            pass  # closed by the host
        else:
            raise AssertionError("the host must close a cut connection")
        assert sim.snapshot()["connected"] == 0


def _bodies(sim, *items):
    sim.bodies = [{"time": t, "connection": 1, "data": d} for t, d in items]


def t_the_probe_measures_the_shortest_delay_behind_the_live_state():
    host, league = timing_host_sim.TimingHostSim(), league_sim.LeagueSim()
    probe = probes.TimingHostProbe(host, league)

    def row(entry, laps):
        return {"entry": entry, "driver": entry + " d", "laps": laps}
    league._calls = [{"seq": i, "call": "live", "time": t, "body": {"entries": rows}} for i, (t, rows) in enumerate(
        [(0, [row("a", 0)]), (10, [row("a", 1)]), (12, [row("a", 1), row("b", 1)])], 1)]
    try:
        probe.lag  # noqa: B018
        raise AssertionError("no lap at the host yet")
    except expect.Unresolved:
        pass
    _bodies(host, (1, {"entries": [row("a", 0)]}), (40, {"entries": [row("a", 1)]}),
            (43, {"entries": [row("a", 1), row("b", 1)]}))
    assert probe.lag == 30, "lap 0 of the grid is no measure"
    table = {"id": "standings", "value": {"rows": [{"rank": 1, "name": "b d", "value": "1"}]}}
    _bodies(host, (14, {"entries": [], "league": [table]}), (40, {"entries": [row("a", 1)]}))
    assert probe.lag == 2, "a league table that runs ahead of the timing shows too"


def t_field_paths_name_every_field_ever_seen():
    docs = [{"v": 1, "lap": {"leader": 2}, "entries": [{"pos": 1}]}, {"v": 1, "x": [{"y": 1}], "entries": [{"fuel": 2}]}]
    assert probes.field_paths(docs) == ["lap", "lap.leader", "v", "x", "x.y"]
    assert probes.field_paths(docs, "entries") == ["fuel", "pos"], "one late field in one row counts"
    try:
        probes.field_paths([])
        raise AssertionError("nothing received is no clean allowlist")
    except expect.Unresolved:
        pass


def t_the_league_probe_reads_calls_and_results():
    sim = league_sim.LeagueSim()
    probe = probes.LeagueProbe(sim)
    names = {"league": probe}
    assert expect.truth("league.live_count == 0 and league.rejected == 0 and league.unauthorized == 0", names)[0]
    sim._calls = [{"seq": 1, "call": "live", "time": 0, "body": {"v": 1, "entries": [{"pos": 1}]}}]
    sim.results[("R", "leg-1")] = {"entries": [{"entry": "a"}]}
    assert expect.truth("league.paths('entries') == ['pos']", names)[0]
    assert expect.truth("pluck(league.result('leg-1').entries, 'entry') == ['a']", names)[0]
    try:
        expect.truth("league.result('leg-2').entries == []", names)
        raise AssertionError("no result yet")
    except expect.Unresolved:
        pass


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
