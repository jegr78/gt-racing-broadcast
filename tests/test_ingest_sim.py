#!/usr/bin/env python3
"""The simulated streaming platforms and the simulated OBS's stream output.
Run: python3 tests/test_ingest_sim.py
The end-to-end check needs ffmpeg; it skips without one unless SIMULCAST_REQUIRE_FFMPEG=1."""
import os, shutil, socket, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
for sub in ("src/scripts", "tools/event-sim", "tools/event-sim/fakes"):
    sys.path.insert(0, os.path.join(ROOT, *sub.split("/")))
import ingest_sim  # noqa: E402
import obs_publish  # noqa: E402
import obs_state  # noqa: E402
import probes  # noqa: E402
import expect  # noqa: E402
import simulcast as sc  # noqa: E402


def _wait(test, seconds, what):
    end = time.monotonic() + seconds
    while not test():
        assert time.monotonic() < end, what() if callable(what) else what
        time.sleep(0.1)


def t_the_simulated_obs_streams_to_loopback_only():
    ok = {"server": "rtmp://127.0.0.1:53005/live", "key": "obs"}
    assert obs_publish.target(ok) == "rtmp://127.0.0.1:53005/live/obs"
    for server in ("rtmps://a.rtmps.youtube.com:443/live2", "rtmp://192.0.2.1/live", "rtmp://127.0.0.1@evil.example/live",
                   "rtmp://127.0.0.1.evil.example/live", "", "http://127.0.0.1/live"):
        try:
            obs_publish.target({"server": server, "key": "k"})
            raise AssertionError(f"{server!r} must be refused")
        except ValueError as exc:
            assert "127.0.0.1" in str(exc), exc


class _Publisher:
    def __init__(self):
        self.calls = []

    def start(self, settings):
        self.calls.append(obs_publish.target(settings))

    def stop(self):
        self.calls.append("stop")


def t_start_and_stop_stream_run_the_publisher():
    st = obs_state.ObsState()
    st.publisher = _Publisher()
    try:
        st.request("StartStream")
        raise AssertionError("a service off loopback must not start")
    except obs_state.ObsError as exc:
        assert exc.code == obs_state.INVALID_FIELD, exc.code
    assert not st.snapshot()["stream"]["active"], "a refused start leaves OBS off air"
    st.request("SetStreamServiceSettings", {"streamServiceType": "rtmp_common", "streamServiceSettings": {
        "server": "rtmp://127.0.0.1:1/live", "key": "obs"}})
    st.request("StartStream")
    st.request("StopStream")
    assert st.publisher.calls == ["rtmp://127.0.0.1:1/live/obs", "stop"], st.publisher.calls


class _Proc:
    """An ffmpeg that listens on nothing and never ends by itself."""
    def __init__(self, *_a, **_k):
        self.stdout, self.dead = [], False

    def poll(self):
        return 0 if self.dead else None

    def kill(self):
        self.dead = True

    def wait(self, timeout=None):
        return 0


def t_a_dropped_platform_is_refused_before_it_is_accepted():
    backend = socket.create_server(("127.0.0.1", 0))
    sim = ingest_sim.IngestSim(popen=_Proc)
    sim._connect = lambda port, proc: socket.create_connection(backend.getsockname())
    sim.start()
    try:
        first = socket.create_connection(("127.0.0.1", sim.port))
        first.sendall(b"\x03 connect releaseStream twitch-k1")
        _wait(lambda: sim.snapshot()["twitch"]["connected"], 5, "the named stream")
        assert sim.drop("twitch") == 1 and first.recv(10) == b"", "the running stream is cut"
        second = socket.create_connection(("127.0.0.1", sim.port))
        second.sendall(b"\x03 releaseStream twi")
        time.sleep(0.1)
        second.sendall(b"tch-k1")
        assert second.recv(10) == b"", "a name split over two reads is refused too"
        other = socket.create_connection(("127.0.0.1", sim.port))
        other.sendall(b"youtube-k2")
        _wait(lambda: sim.snapshot()["youtube"]["connected"], 5, "the other platform is not touched")
        sim.restore("twitch")
        third = socket.create_connection(("127.0.0.1", sim.port))
        third.sendall(b"twitch-k1")
        _wait(lambda: sim.snapshot()["twitch"]["connections"] == 2, 5, "back after restore")
        got = sim.snapshot()
        assert (got["twitch"]["refused"], got["youtube"]["connections"]) == (1, 1), got
        assert expect.truth("ingest.twitch.connected and ingest.youtube.refused == 0",
                            {"ingest": probes.IngestProbe(sim)})[0]
        for s in (first, second, other, third):
            s.close()
    finally:
        sim.stop()
        backend.close()


def t_two_platforms_receive_the_simulcast_and_one_drops_alone():
    if not shutil.which("ffmpeg"):
        assert os.environ.get("SIMULCAST_REQUIRE_FFMPEG") != "1", "ffmpeg is required here"
        print("  skip: no ffmpeg on PATH")
        return
    sc.LOG.disabled = True      # the pushers' ffmpeg complains about the drop at length
    ing, pub = ingest_sim.IngestSim().start(), obs_publish.RtmpPublisher()
    port = ingest_sim._free_port()
    sim = sc.Simulcast(port, url_for=lambda platform, key: f"{ing.url}/{platform}-{key}")
    sim.set_targets({"youtube": "a" * 16, "twitch": "b" * 16})
    threading.Thread(target=sim.serve_listener, daemon=True).start()
    try:
        pub.start({"server": f"rtmp://127.0.0.1:{port}/live", "key": "obs"})
        _wait(lambda: all(s["frames"] > 0 for s in ing.snapshot().values()), 40, lambda: str(ing.snapshot()))
        assert ing.drop("twitch") == 1
        before = ing.snapshot()
        _wait(lambda: ing.snapshot()["twitch"]["refused"] > 0, 30, "a retry is refused")
        now = ing.snapshot()
        assert now["youtube"]["frames"] > before["youtube"]["frames"], "YouTube keeps receiving video"
        assert now["youtube"]["connections"] == 1 and now["twitch"]["frames"] == before["twitch"]["frames"], now
        ing.restore("twitch")
        _wait(lambda: ing.snapshot()["twitch"]["frames"] > before["twitch"]["frames"], 60, "Twitch receives again")
    finally:
        pub.stop(wait=True)
        sim.shutdown()
        ing.stop()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
