#!/usr/bin/env python3
"""GT7 lap index: sector math, traces, the cache and the comparison pool.
Run: python3 tests/test_gt7_laps.py"""
import contextlib, json, math, os, struct, sys, tempfile, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import gt7_laps as gl
import gt7_packet_stats
import gt7_recording
import gt7_telemetry as tm

R = 1000.0 / (2 * math.pi)        # a 1000 m circle around the origin
CAR = 3424


class FakeTracks:
    """Recognises any lap of 900 to 1100 m as 'ring01', the 1000 m circle."""
    def __init__(self, assigned=None, known=True):
        self.assigned, self.known, self.keys, self.learned = assigned, known, [], []

    def match(self, points, length_m):
        if self.known and 900.0 < length_m < 1100.0:
            return {"id": "ring01", "track": "Test Ring", "layout": "Full",
                    "reverse": False, "score_m": 0.4}
        return None

    def name(self, oid):
        return {"id": oid, "track": "Test Ring" if oid == "ring01" else "Other Ring",
                "layout": "Full", "reverse": False, "country": "", "length_m": 1000.0,
                "official_name": "Test Ring"}

    def layouts(self):
        return [self.name("ring01")]

    def line_length(self, oid):
        return 1000.0

    def project(self, points, oid):
        return [(math.atan2(z, x) % (2 * math.pi)) * R for x, z in points]

    def assignment(self, key):
        self.keys.append(key)
        return self.assigned

    def learn(self, oid, points, length_m, key=None):
        self.learned.append((oid, len(points), round(length_m), key))


class FakeCars:
    def lookup(self, car_id):
        return {"id": car_id, "maker": "Mitsubishi", "name": "Lancer Evolution IX",
                "group": "N"}


def _pkt(lap, speed, angle, last_ms=-1, pid=0, slip=(1.0, 1.0, 1.0, 1.0), brake=0):
    b = bytearray(0x158)
    struct.pack_into("<I", b, 0, 0x47375330)
    struct.pack_into("<i", b, tm.OFF_PACKET_ID, pid)
    struct.pack_into("<4f", b, tm.OFF_WHEEL_RPS, *(speed * s / 0.36 for s in slip))
    struct.pack_into("<4f", b, tm.OFF_TYRE_RADIUS, *(0.36,) * 4)
    b[tm.OFF_BRAKE] = brake
    struct.pack_into("<3f", b, tm.OFF_POS, R * math.cos(angle), 0.0, R * math.sin(angle))
    struct.pack_into("<f", b, tm.OFF_SPEED, speed)
    struct.pack_into("<f", b, tm.OFF_FUEL_LEVEL, 50.0)
    struct.pack_into("<f", b, tm.OFF_FUEL_CAP, 100.0)
    for i, off in enumerate((tm.OFF_TYRE_FL, tm.OFF_TYRE_FR, tm.OFF_TYRE_RL, tm.OFF_TYRE_RR)):
        struct.pack_into("<f", b, off, 80.0 + i)
    struct.pack_into("<h", b, tm.OFF_LAP, lap)
    struct.pack_into("<i", b, tm.OFF_BEST_MS, -1)
    struct.pack_into("<i", b, tm.OFF_LAST_MS, last_ms)
    struct.pack_into("<H", b, tm.OFF_FLAGS, tm.FLAG_ON_TRACK)
    b[tm.OFF_THROTTLE] = 255
    struct.pack_into("<f", b, tm.OFF_RPM, 7000.0)
    b[tm.OFF_GEAR] = 4
    struct.pack_into("<i", b, tm.OFF_CAR_ID, CAR)
    struct.pack_into("<f", b, tm.OFF_STEER, 0.1)
    return bytes(b)


def write_circle_recording(rec_dir, lap_secs=(20.0, 20.0, 16.0, 20.0), t0=1_700_000_000.0,
                           n=400, ns=None, lost=(), slip=None, pause=None, stall=None, late=()):
    """One lap per entry of lap_secs around the circle, `n` packets each (or ns[i] for
    lap i); lap 1 is the engine's partial first lap. From the 6th packet of a lap GT7's
    last_ms reports the previous timed lap; 10 packets of one more lap close the last one.
    Packets are numbered from 1; the numbers in `lost` never reach the recording, those in
    `late` arrive right after the next packet.
    `slip(lap, k)` returns (per-wheel slip, brake byte) for packet k of a lap, or None.
    `pause` maps a packet number to seconds of silence before it. `stall=(pid, d)` blocks the
    real writer on packet pid until its queue is full and `d` more packets were dropped."""
    queue_max = 100 if stall else 0
    w = gt7_recording.RecordingWriter(rec_dir, "Solo", "dev", flush_s=0.05, queue_max=queue_max)
    gate, entered, put = threading.Event(), threading.Event(), w.put
    if stall:
        real_write = w._write

        def write(fh, data):
            if not gate.is_set() and len(data) >= 11 + 0x74 and struct.unpack_from("<i", data, 11 + 0x70)[0] == stall[0]:
                entered.set()
                gate.wait(10)
            real_write(fh, data)
        w._write = write

        def put(wall_ts, kind, plain):
            while (gate.is_set() or not entered.is_set()) and w._q.qsize() > queue_max // 2:
                time.sleep(0.001)                  # drops only during the stall
            w.put(wall_ts, kind, plain)
            if not gate.is_set() and w.dropped >= stall[1]:
                time.sleep(0.1)                    # past flush_s: the meta lands before the backlog
                gate.set()
                while not w._q.empty():
                    time.sleep(0.005)
    t, last_ms, pid, held = t0, -1, 0, []
    for li, secs in enumerate(list(lap_secs) + [lap_secs[-1]]):
        n = ns[li] if ns and li < len(ns) else n
        dt, speed = secs / n, 1000.0 / secs
        for k in range(n if li < len(lap_secs) else 10):
            if li >= 2 and k == 5:
                last_ms = round(lap_secs[li - 1] * 1000)
            pid += 1
            t += (pause or {}).get(pid, 0.0)
            extra = slip(li + 1, k) if slip else None
            packet = _pkt(li + 1, speed, 2 * math.pi * k / n, last_ms, pid, *(extra or ()))
            if pid in late:
                held.append(packet)
            elif pid not in lost:
                put(t, "~", packet)
                for packet in held:
                    put(t, "~", packet)
                held = []
            if stall and pid == stall[0]:
                assert entered.wait(10), "the writer must block on the stall packet"
            t += dt
    w.close()
    return w.path


@contextlib.contextmanager
def _data_version(version):
    real = gl.gt7_data.data_version
    gl.gt7_data.data_version = lambda base, bundled=None: version
    try:
        yield
    finally:
        gl.gt7_data.data_version = real


def _index(path, tracks=None, version="v1"):
    with _data_version(version):
        return gl.index(path, tracks or FakeTracks(), FakeCars(), os.path.dirname(path),
                        key="solo/x")


def _lap(idx, n):
    return [lap for lap in idx["laps"] if lap["lap"] == n][0]


def t_index_laps_status_time_car_and_track():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        idx = _index(path)
        assert [(lap["lap"], lap["status"]) for lap in idx["laps"]] == [
            (1, "not counted"), (2, "reference"), (3, "reference"), (4, "counted")], \
            "a partial first lap, two new references, then a slower counted lap"
        assert _lap(idx, 1)["gt7_time_s"] is None, "GT7 sends no time for the partial lap"
        assert (_lap(idx, 2)["gt7_time_s"], _lap(idx, 3)["time_s"]) == (20.0, 16.0), \
            "GT7's last_ms is the lap time"
        assert abs(_lap(idx, 2)["relay_time_s"] - 19.95) < 1e-6, \
            "the gap to the edge packet belongs to neither lap"
        lap2 = _lap(idx, 2)
        assert lap2["car"] == "Mitsubishi Lancer Evolution IX" and lap2["car_id"] == CAR, \
            "the car is named from the car tables"
        assert (lap2["track_id"], lap2["track"], lap2["layout"]) == \
            ("ring01", "Test Ring", "Full"), "the matched layout labels the lap"
        assert lap2["tyre_avg_c"] == [80.0, 81.0, 82.0, 83.0], "the mean of each tyre's samples"
        assert len(lap2["points"]) >= 10, "the learn flow needs the 20 m positions"
        assert idx["rec"] == gt7_recording.recording_stem(path), "rec is the recording stem"
        assert idx["start_ts"] == 1_700_000_000.0 and idx["end_ts"] > idx["start_ts"], \
            "start_ts and end_ts are the first and last packet"
        assert lap2["start_t_s"] == 20.0, "counted from the first packet"
        assert idx["track"] == {"id": "ring01", "track": "Test Ring", "layout": "Full",
                                "reverse": False}, "the display track is the session's layout"
        assert idx["sessions"] == {"1": idx["track"]}, "one session, keyed as a string"


def t_trace_follows_the_racing_line_every_5_m():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d))
        lap2 = _lap(idx, 2)
        tr = lap2["trace"]
        assert [p["d"] for p in tr[:3]] == [0.0, 5.0, 10.0] and tr[-2]["d"] == 995.0, tr[-2]
        assert (tr[-1]["d"], tr[-1]["t"]) == (1000.0, 20.0), \
            f"a counted lap's trace closes at the line length with the lap time: {tr[-1]}"
        mid = tr[100]
        assert abs(mid["t"] - 10.0) < 0.002 and mid["speed_kmh"] == 180.0, mid
        assert (mid["throttle"], mid["brake"], mid["gear"]) == (100.0, 0.0, 4), mid
        assert mid["steer_deg"] == 5.7, "0.1 rad of steering, positive to the left"
        assert abs(math.hypot(mid["x"], mid["z"]) - R) < 0.2, "positions stay on the circle"
        assert lap2["sectors"] == [4.0, 4.0, 4.0, 4.0, 4.0], lap2["sectors"]
        assert _lap(idx, 1)["trace"][-1]["d"] == 995.0, \
            "a lap that is not counted keeps its own trace end"


def t_trace_normalizes_the_whole_lap_clock_not_only_the_finish():
    samples = [(0.017 + d * 110.191 / 5006.4, d, 180.0, 100.0, 0.0,
                0.0, 4, d, 0.0) for d in (0.0, 1000.0, 3000.0, 5000.0, 5006.4)]
    tr = gl._trace(samples, FakeTracks(known=False), None, 5006.4,
                   close=(5006.4, 110.104))
    assert tr[0]["t"] == 0.0, "a delayed first sample must not lose the start of the lap"
    assert tr[-1]["t"] == 110.104, "GT7 remains the authoritative full-lap duration"
    assert all(a["t"] <= b["t"] for a, b in zip(tr, tr[1:], strict=False)), \
        "replacing only the endpoint makes the last stations run backwards"
    assert abs(tr[200]["t"] - 110.104 * 1000 / 5006.4) < .001, \
        "reconcile the entire clock, not just clamp the final sector"
    secs = gl.sectors(tr, 5006.4)
    assert min(secs) >= 0 and abs(sum(secs) - 110.104) < .001


def t_corrupt_open_distance_is_visible_without_unbounded_resampling():
    with tempfile.TemporaryDirectory() as d:
        w = gt7_recording.RecordingWriter(d, "Solo", "dev", queue_max=0)
        w.put(100.0, "~", _pkt(1, 100_000_000.0, 0.0))
        w.put(101.0, "~", _pkt(1, 100_000_000.0, .1))
        w.close()
        real = gl._station
        calls = []
        def bounded(*args):
            calls.append(1)
            assert len(calls) <= 10, "unsafe distance entered an unbounded station loop"
            return real(*args)
        gl._station = bounded
        try:
            idx = _index(w.path, tracks=FakeTracks(known=False))
        finally:
            gl._station = real
        assert not idx['laps'] and idx['open_lap']['lap'] == 1
        assert not idx['open_lap']['trace'] and not idx['open_lap']['pace_eligible']
        assert not calls, "reject the implausible distance before allocating stations"


def t_geometric_trace_coverage_is_separate_from_clock_validity():
    with tempfile.TemporaryDirectory() as d:
        replay = gl._Replay()
        replay.run(gt7_recording.Recording(write_circle_recording(d)))
        lap = replay.laps[1]
        samples = [(t, dist, 100.0, 100.0, 0.0, 0.0, 3, dist, 0.0)
                   for t, dist in ((0.0, 0.0), (5.0, 100.0), (4.0, 200.0), (10.0, 300.0))]
        row = gl._indexed_lap('test', lap, samples, [0, 0, 0, 0, 0], 0,
                              FakeTracks(known=False), FakeCars(), None)
        assert row['trace_complete'], "every distance station is present despite the backwards clock"
        assert not row['time_valid'] and not row['pace_eligible']


def t_lap_coverage_precedes_trace_normalization():
    with tempfile.TemporaryDirectory() as directory:
        replay = gl._Replay()
        replay.run(gt7_recording.Recording(write_circle_recording(directory)))
        raw = replay.laps[1]
    found = {'id': 'ring01', 'track': 'Test Ring', 'layout': 'Full'}
    for start, covered in ((300, 700), (60, 1000), (0, 900)):
        distances = [covered * i / 100 for i in range(101)]
        samples = _samples(distances, dt=.2, at=[start + d for d in distances])
        lap = dict(raw, status='reference', capture_complete=True, distance_m=covered)
        row = gl._indexed_lap('test', lap, samples, [0, 0, 0, 0, 0], 0,
                              FakeTracks(), FakeCars(), found)
        assert not row['trace_complete'], (start, covered, 'normalization invented coverage')
        assert not row['capture_complete'] and not row['pace_eligible'] and not row['is_reference']
        assert row['status'] != 'reference' and row['lap_role'] == 'partial'
    for start, covered in ((0, 1000), (5, 995), (995, 1000)):
        distances = [covered * i / 100 for i in range(101)]
        row = gl._indexed_lap('test', dict(raw, distance_m=covered),
            _samples(distances, dt=.2, at=[start+d for d in distances]), [0, 0, 0, 0, 0], 0,
            FakeTracks(), FakeCars(), found)
        assert row['capture_complete'] and row['trace_complete'] and row['pace_eligible'], (start, covered)


def t_old_normalized_coverage_cache_is_rebuilt():
    with tempfile.TemporaryDirectory() as directory:
        path = write_circle_recording(directory)
        _index(path)
        old = gl._load_cache(path)
        old['version'] = 8
        gl._write_cache(gl.cache_path(path), old)
        with _data_version('v1'):
            assert gl.cached(path, directory) is None, 'old invented-coverage indexes must be invalidated'
        assert _index(path)['laps'], 'a legacy cache must rebuild from its recording'


def t_joined_lap_is_not_a_reference_and_the_next_complete_lap_can_be_one():
    real_packet = globals()['_pkt']
    def joined_packet(lap, speed, angle, last_ms=-1, pid=0):
        if lap == 2:
            speed, angle = speed * .7, .3 * 2 * math.pi + angle * .7
        return real_packet(lap, speed, angle, last_ms, pid)
    globals()['_pkt'] = joined_packet
    try:
        with tempfile.TemporaryDirectory() as directory:
            index = _index(write_circle_recording(directory, lap_secs=(20, 16, 20, 22)))
    finally:
        globals()['_pkt'] = real_packet
    joined, complete = _lap(index, 2), _lap(index, 3)
    assert abs(joined['distance_m']-700) < 5, joined['distance_m']
    assert not joined['trace_complete'] and not joined['pace_eligible'] and not joined['is_reference']
    assert joined['status'] == 'not counted' and joined['lap_role'] == 'partial'
    assert complete['is_reference'] and complete['status'] == 'reference'
    assert [lap['lap'] for lap in gl.pool([index], 'ring01', CAR)] == [3, 4]


def t_possible_tyre_service_is_an_unconfirmed_timestamped_proposal():
    real = globals()['_pkt']
    def tyres(lap, speed, angle, last_ms=-1, pid=0):
        b = bytearray(real(lap, speed, angle, last_ms, pid))
        if lap == 2 and angle >= math.pi:
            for off in (tm.OFF_TYRE_FL, tm.OFF_TYRE_FR, tm.OFF_TYRE_RL, tm.OFF_TYRE_RR):
                struct.pack_into('<f', b, off, 60.0)
        return bytes(b)
    globals()['_pkt'] = tyres
    try:
        with tempfile.TemporaryDirectory() as d:
            idx = _index(write_circle_recording(d))
    finally:
        globals()['_pkt'] = real
    lap = _lap(idx, 2)
    events = lap['service_events']
    assert events and events[0]['kind'] == 'tyre_reset' and events[0]['source'] == 'inferred'
    assert abs(events[0]['t_s'] - 30.0) < .1, 'use recording time, not a whole-lap guess'
    assert lap['lap_role'] == 'regular' and lap['pace_eligible'], \
        'a temperature proposal is not a confirmed service/compound assignment'


def t_index_separates_capture_pace_reference_and_the_open_tail():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d))
        assert not _lap(idx, 1)["capture_complete"]
        for n in (2, 3, 4):
            lap = _lap(idx, n)
            assert lap["capture_complete"] and lap["trace_complete"] and lap["pace_eligible"]
            assert lap["is_reference"] == (lap["status"] == "reference")
        tail = idx["open_lap"]
        assert tail["lap"] == 5 and tail["gt7_time_s"] is None and tail["time_s"] is None
        assert not tail["capture_complete"] and not tail["pace_eligible"]
        assert tail["relay_time_s"] > 0 and tail["trace"]
        assert tail not in gl.pool([idx], "ring01", CAR)


def t_degenerate_clock_cannot_manufacture_a_complete_trace():
    samples = [(1.0, d, 100.0, 100.0, 0.0, 0.0, 3, d, 0.0) for d in (0.0, 100.0)]
    tr = gl._trace(samples, FakeTracks(known=False), None, 100.0, close=(100.0, 20.0))
    assert not tr or tr[-1]["t"] != 20.0, "no captured time span means no invented full lap"


def t_trace_uses_driven_distance_without_track():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d), tracks=FakeTracks(known=False))
        lap2 = _lap(idx, 2)
        assert lap2["track_id"] is None and lap2["track"] == "" and idx["track"] is None
        assert abs(lap2["trace"][100]["t"] - 10.0) < 0.002, lap2["trace"][100]
        assert abs(lap2["distance_m"] - 997.5) < 0.1, lap2["distance_m"]
        assert lap2["trace"][-1]["d"] == 1000.0 and len(lap2["sectors"]) == 5, \
            "without a track the trace includes the distance to the closing boundary packet"


def t_counted_laps_close_at_the_line_so_sectors_add_up():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d, lap_secs=(20.0, 20.0, 19.0, 18.0),
                                            ns=(400, 400, 200, 100)))
        laps = [_lap(idx, n) for n in (2, 3, 4)]
        assert all(lap["trace"][-2]["d"] == 995.0 for lap in laps), \
            "the boundary packet completes the final grid even for sparse captures"
        for lap in laps:
            tr = lap["trace"]
            assert tr[-1]["d"] == 1000.0 and gl.lap_length_m(lap) == 1000.0, tr[-1]
            ds, ts = [p["d"] for p in tr], [p["t"] for p in tr]
            assert ds == sorted(set(ds)) and ts == sorted(ts), "d strictly rises, t never falls"
            assert abs(sum(lap["sectors"]) - lap["time_s"]) <= 0.001, \
                f"lap {lap['lap']}: sectors {lap['sectors']} must add up to {lap['time_s']}"
        assert {len(lap["sectors"]) for lap in laps} == {5}, "same boundaries on every lap"
        best = gl.best_sectors(laps)
        assert best == [3.6, 3.6, 3.6, 3.6, 3.6], f"the 18 s lap owns every sector: {best}"
        assert gl.theoretical_best(laps) == round(sum(best), 3) == 18.0, \
            "the theoretical best equals the fastest lap when it owns every sector"


def t_assignment_for_the_recording_wins():
    with tempfile.TemporaryDirectory() as d:
        ft = FakeTracks(assigned="ring02")
        idx = _index(write_circle_recording(d), tracks=ft)
        assert "solo/x" in ft.keys, "the learned assignment is looked up by <profile>/<stem>"
        assert {lap["track_id"] for lap in idx["laps"]} == {"ring02"}, "the assignment beats matching"


def t_index_raises_recording_error_for_an_unreadable_file():
    with tempfile.TemporaryDirectory() as d:
        junk = os.path.join(d, "junk.gt7rec")
        with open(junk, "w", encoding="utf-8") as fh:
            fh.write("junk\n")
        for path in (os.path.join(d, "missing.gt7rec"), junk):
            try:
                _index(path)
            except gt7_recording.RecordingError:
                continue
            raise AssertionError(f"{path} must raise RecordingError")


def t_index_cache_is_reused_until_something_changes():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        builds = []
        real = gl._build

        def counting(*args):
            builds.append(1)
            return real(*args)
        gl._build = counting
        try:
            _index(path)
            assert os.path.basename(gl.cache_path(path)) == \
                gt7_recording.recording_stem(path) + ".laps.json", "<stem>.laps.json"
            assert os.path.exists(gl.cache_path(path)), "the build writes the cache"
            _index(path)
            assert len(builds) == 1, "an unchanged recording reads the cache"
            _index(path, version="v2")
            assert len(builds) == 2, "new track data or a learned track rebuilds"
            with open(path, "ab") as fh:
                fh.write(b"\x00")                  # a truncated record the reader skips
            _index(path, version="v2")
            assert len(builds) == 3, "a grown recording rebuilds"
            st = os.stat(path)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
            _index(path, version="v2")
            assert len(builds) == 4, "a rewritten recording of the same size rebuilds"
            with open(gl.cache_path(path), "w", encoding="utf-8") as fh:
                fh.write("{broken")
            assert _index(path, version="v2")["laps"] and len(builds) == 5, \
                "a broken cache file rebuilds"
            with _data_version("v2"):
                assert gl.cached(path, d) is not None, "cached() reads a valid cache"
        finally:
            gl._build = real


def _grow(src, part, upto):
    """Copy src's bytes [current size of part, upto) onto part, as the relay appends."""
    have = os.path.getsize(part) if os.path.exists(part) else 0
    with open(src, "rb") as a, open(part, "ab") as b:
        a.seek(have)
        b.write(a.read(upto - have))


def _without_stamp(idx):
    return {k: v for k, v in idx.items() if k not in ("size", "mtime", "source_file")}


@contextlib.contextmanager
def _packet_starts():
    starts = []
    real = gt7_recording.Recording.packets

    def spy(self, start=None):
        starts.append(start)
        return real(self, start)
    gt7_recording.Recording.packets = spy
    try:
        yield starts
    finally:
        gt7_recording.Recording.packets = real


def t_a_growing_recording_replays_only_its_tail():
    with tempfile.TemporaryDirectory() as d:
        src = write_circle_recording(os.path.join(d, "src"),
                                     lap_secs=(20.0, 20.0, 16.0, 20.0, 18.0, 19.0))
        size = os.path.getsize(src)
        cold = _without_stamp(_index(src))
        part_dir = os.path.join(d, "live")
        os.makedirs(part_dir)
        part = os.path.join(part_dir, os.path.basename(src) + gt7_recording.PART)
        for cut in (0.35, 0.6, 0.6, 0.83):
            _grow(src, part, int(size * cut) + 7)    # +7 also tears a record in half
            _index(part)
        with _packet_starts() as starts:
            _grow(src, part, size)
            warm = _without_stamp(_index(part))
        assert starts and starts[0] and starts[0] > size * 0.6, \
            f"the replay must start at the cached resume point, not at 0: {starts}"
        assert warm == dict(cold, name=os.path.basename(part)), \
            "a resumed index must equal a cold build of the whole file"


def t_the_index_flags_laps_that_lost_packets():
    # Lap 3 holds packets 801..1200; five of them never arrive.
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d, lost=set(range(900, 905))))
        assert [_lap(idx, n)["packets_lost"] for n in (1, 2, 3, 4)] == [0, 0, 5, 0], \
            [(lap["lap"], lap["packets_lost"]) for lap in idx["laps"]]
        assert "5 packets lost" in _lap(idx, 3)["reasons"], _lap(idx, 3)["reasons"]
        clean = _index(write_circle_recording(os.path.join(d, "clean")))
        assert (_lap(idx, 3)["status"], _lap(idx, 3)["pace_eligible"]) == \
            (_lap(clean, 3)["status"], _lap(clean, 3)["pace_eligible"]), "a lost packet flags the lap, it does not reject it"
        assert "packets lost" not in " ".join(_lap(idx, 2)["reasons"])


def _with_meta_after(path, after_pid, meta):
    """Rewrite the recording with a meta record right after packet `after_pid`."""
    rec = gt7_recording.Recording(path)
    with open(path, "rb") as fh:
        raw = fh.read()
    out, prev = [raw[:rec._offset]], rec._offset
    for wall_ts, _kind, plain in rec.packets():
        out.append(raw[prev:rec.pos])
        prev = rec.pos
        if gt7_packet_stats.packet_id(plain) == after_pid:
            out.append(gt7_recording._encode(wall_ts, gt7_recording._META, json.dumps(meta).encode()))
    out.append(raw[prev:])
    with open(path, "wb") as fh:
        fh.write(b"".join(out))


def t_recorder_queue_drops_are_not_network_loss():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lost=set(range(900, 905)))
        _with_meta_after(path, 910, {"dropped": 5})
        lap3 = _lap(_index(path), 3)
        assert lap3["packets_lost"] == 0, \
            f"ids the recorder queue dropped (meta 'dropped') must not count as lost: {lap3['packets_lost']}"


def t_real_recorder_drops_are_not_network_loss():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d, stall=(500, 7)))
        assert [lap["packets_lost"] for lap in idx["laps"]] == [0] * len(idx["laps"]), \
            ("the writer records its drop before the backlog, so the gap follows the meta record",
             [(lap["lap"], lap["packets_lost"]) for lap in idx["laps"]])


def t_a_silent_stretch_starts_a_new_count():
    with tempfile.TemporaryDirectory() as d:
        pause = {900: gt7_packet_stats.STREAM_IDLE_S + 1}
        idx = _index(write_circle_recording(d, lost=set(range(895, 900)), pause=pause))
        assert _lap(idx, 3)["packets_lost"] == 0, \
            ("ids missing across STREAM_IDLE_S of silence are a paused console, not loss",
             _lap(idx, 3)["packets_lost"])


def _slips(lap, k):
    # Lap 3: the front right locks for 40 packets from packet 100 under the brake.
    if lap == 3 and 100 <= k < 140:
        return (1.0, 0.2, 1.0, 1.0), 200
    return None


def t_the_index_reports_lockups_and_wheelspin_per_lap():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d, slip=_slips))
        lap3 = _lap(idx, 3)
        assert [(e["kind"], e["wheel"]) for e in lap3["wheel_events"]] == [("lockup", "FR")], lap3["wheel_events"]
        e = lap3["wheel_events"][0]
        assert abs(e["duration_s"] - 40 * 16 / 400) < 1e-3, e
        assert abs(e["distance_m"] - 250.0) <= 10.0, f"packet 100 of 400 is a quarter into a 1000 m lap: {e}"
        assert (lap3["lockups"], lap3["wheelspins"]) == (1, 0), lap3
        assert _lap(idx, 2)["wheel_events"] == [] and _lap(idx, 4)["lockups"] == 0


def t_a_lap_stores_a_bounded_event_list_with_exact_counts():
    events = [dict(kind="wheelspin", wheel="RL", start_s=i * .2, duration_s=.1, extreme=1.5)
              for i in range(gl.MAX_WHEEL_EVENTS + 30)]
    trace = [{"d": float(d), "t": d / 100} for d in range(0, 1000, 5)]
    placed = gl._placed(events, trace)
    assert len(placed["events"]) == gl.MAX_WHEEL_EVENTS, len(placed["events"])
    assert placed["wheelspins"] == gl.MAX_WHEEL_EVENTS + 30 and placed["lockups"] == 0, \
        "the counts cover every event, the stored list is bounded"


def t_a_resumed_index_keeps_an_open_wheel_event():
    with tempfile.TemporaryDirectory() as d:
        def slips(lap, k):
            if lap == 4 and 2 <= k < 300:
                return (1.0, 1.0, 1.6, 1.0), 0
            return None
        src = write_circle_recording(os.path.join(d, "src"), lap_secs=(20.0, 20.0, 16.0, 20.0, 18.0), slip=slips)
        size = os.path.getsize(src)
        cold = _without_stamp(_index(src))
        part_dir = os.path.join(d, "live")
        os.makedirs(part_dir)
        part = os.path.join(part_dir, os.path.basename(src) + gt7_recording.PART)
        for cut in (0.62, 0.7):
            _grow(src, part, int(size * cut) + 7)
            _index(part)
        _grow(src, part, size)
        assert _without_stamp(_index(part)) == dict(cold, name=os.path.basename(part)), \
            "a resume point inside a wheel event keeps it open"
        assert [(e["kind"], e["wheel"]) for e in _lap(cold, 4)["wheel_events"]] == [("wheelspin", "RL")], \
            _lap(cold, 4)["wheel_events"]


def t_a_late_packet_is_no_lost_packet():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d, late={900, 901}, lost={1300}))
        assert [_lap(idx, n)["packets_lost"] for n in (3, 4)] == [0, 1], \
            f"ids that arrive late are not lost, a missing one still is: {[(lap['lap'], lap['packets_lost']) for lap in idx['laps']]}"


def t_a_resumed_index_counts_lost_packets_like_a_cold_build():
    with tempfile.TemporaryDirectory() as d:
        src = write_circle_recording(os.path.join(d, "src"), lap_secs=(20.0, 20.0, 16.0, 20.0, 18.0),
                                     lost=set(range(1150, 1160)) | {1202, 1203, 1500})
        size = os.path.getsize(src)
        cold = _without_stamp(_index(src))
        part_dir = os.path.join(d, "live")
        os.makedirs(part_dir)
        part = os.path.join(part_dir, os.path.basename(src) + gt7_recording.PART)
        for cut in (0.45, 0.62):
            _grow(src, part, int(size * cut) + 7)
            _index(part)
        _grow(src, part, size)
        warm = _without_stamp(_index(part))
        assert warm == dict(cold, name=os.path.basename(part)), "a resume point keeps the last packet id"
        assert [lap["packets_lost"] for lap in cold["laps"]] == [0, 0, 10, 3, 0], \
            [(lap["lap"], lap["packets_lost"]) for lap in cold["laps"]]


def _cold_copy(part, d, version):
    """A cold index of part's current bytes under the same name in a fresh directory."""
    import shutil
    fresh = os.path.join(d, "cold")
    shutil.rmtree(fresh, ignore_errors=True)
    os.makedirs(fresh)
    shutil.copyfile(part, os.path.join(fresh, os.path.basename(part)))
    return _without_stamp(_index(os.path.join(fresh, os.path.basename(part)), version=version))


def t_resume_falls_back_to_a_full_build_when_it_cannot_continue():
    with tempfile.TemporaryDirectory() as d:
        src = write_circle_recording(os.path.join(d, "src"))
        size = os.path.getsize(src)
        live = os.path.join(d, "live")
        part = os.path.join(live, os.path.basename(src) + gt7_recording.PART)
        spoils = {"blob": lambda r, data: r.update(eng={"garbage": True}),
                  "invalid file identity": lambda r, data: data.update(source_file=None),
                  "invalid size": lambda r, data: data.update(size=None),
                  "inside the header": lambda r, data: r.update(offset=0, check=""),
                  "fewer cached laps": lambda r, data: data.update(laps=data["laps"][:1]),
                  "lap count": lambda r, data: r.update(laps=r["laps"] + 1),
                  "another recording": lambda r, data: r.update(started="2001-01-01T00:00:00")}
        for spoil in ("data", "prefix", *spoils):
            if os.path.isdir(live):
                for name in os.listdir(live):
                    os.remove(os.path.join(live, name))
            else:
                os.makedirs(live)
            _grow(src, part, int(size * 0.7))
            _index(part)
            _grow(src, part, size)
            with open(gl.cache_path(part), encoding="utf-8") as fh:
                data = json.load(fh)
            if spoil == "prefix":
                with open(part, "r+b") as fh:
                    fh.seek(data["resume"]["offset"] - 12)
                    fh.write(b"\x01" * 4)        # a byte the cache already covered changed
            elif spoil in spoils:
                spoils[spoil](data["resume"], data)
                with open(gl.cache_path(part), "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
            version = "v2" if spoil == "data" else "v1"
            with _packet_starts() as starts:
                got = _without_stamp(_index(part, version=version))
            assert starts[0] is None, f"{spoil}: a full replay from the start: {starts}"
            assert got == _cold_copy(part, d, version), spoil


def t_index_names_the_layout_picked_while_recording():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with open(os.path.splitext(path)[0] + ".track.json", "w", encoding="utf-8") as fh:
            fh.write('{"id": "ring02"}')
        idx = _index(path, FakeTracks(known=False))
        ids = {lap["track_id"] for lap in idx["laps"]}
        assert ids == {"ring02"}, f"an unrecognised recording must take the picked layout: {ids}"


def t_resume_state_covers_every_engine_attribute():
    track = {"track", "track_check", "_track_miss_logged"}
    wiring = {"on_lap", "track_db", "track_pick", "_log"}
    attrs = set(vars(tm.TelemetryEngine()))
    assert attrs == set(tm.TelemetryEngine.RESUMED_ATTRS) | track | wiring, \
        f"classify new engine attributes as resumed, track state or wiring: {attrs ^ (set(tm.TelemetryEngine.RESUMED_ATTRS) | track | wiring)}"
    eng = tm.TelemetryEngine()
    for k in range(600):
        eng.update(tm.parse_packet(_pkt(1 + k // 200, 50.0, 2 * math.pi * (k % 200) / 200)),
                   1000.0 + k * 0.1)
    back = tm.TelemetryEngine()
    back.restore(json.loads(json.dumps(eng.resume_state())))
    norm = lambda v: json.loads(json.dumps(v, default=lambda o: {k: getattr(o, k) for k in o.__slots__}))
    for name in tm.TelemetryEngine.RESUMED_ATTRS:
        assert norm(getattr(back, name)) == norm(getattr(eng, name)), f"{name} survives the resume"


def t_a_resume_point_still_carries_six_totals_for_older_builds():
    eng = tm.TelemetryEngine()
    eng.update(tm.parse_packet(_pkt(1, 50.0, 0.0)), 1000.0)
    totals = eng.resume_state()["totals"]
    assert totals[:4] == [0, 0, 0, 0] and len(totals) == 6, totals


def t_a_resume_point_from_before_1393_still_restores():
    eng = tm.TelemetryEngine()
    for k in range(300):
        eng.update(tm.parse_packet(_pkt(1 + k // 200, 50.0, 2 * math.pi * (k % 200) / 200)),
                   1000.0 + k * 0.1)
    state = json.loads(json.dumps(eng.resume_state()))
    state["totals"] = [181.0, 2, 6.2, 2] + state["totals"]
    back = tm.TelemetryEngine()
    back.restore(state)
    assert (back._session_dist_m, back._top_speed) == (eng._session_dist_m, eng._top_speed), \
        "an older lap index keeps resuming: the lap time and fuel sums it carries are ignored"


def _session_pkt(lap, speed, angle, radius, last_ms, best_ms, flags):
    b = bytearray(_pkt(lap, speed, angle, last_ms))
    struct.pack_into("<3f", b, tm.OFF_POS, radius * math.cos(angle), 0.0, radius * math.sin(angle))
    struct.pack_into("<i", b, tm.OFF_BEST_MS, best_ms)
    struct.pack_into("<H", b, tm.OFF_FLAGS, flags)
    return bytes(b)


def _write_sessions(rec_dir, rng):
    """Session 1 starts on an unknown layout and moves onto the ring (its track changes),
    session 2 resets the lap counter on the ring, session 3 is unknown; 1 % paused packets
    and jittered timestamps."""
    w = gt7_recording.RecordingWriter(rec_dir, "Solo", "dev", flush_s=0.05, queue_max=0)
    plan = [(1200.0 / (2 * math.pi), [20.0, 21.0]), (R, [20.0, 19.0, 18.5]),
            (R, [20.0, 19.5, 19.0]), (1500.0 / (2 * math.pi), [25.0, 24.0])]
    t, lap, last_ms, best = 1_700_000_000.0, 1, -1, -1
    for si, (radius, secs_list) in enumerate(plan):
        if si >= 2:
            lap, last_ms, best = 1, -1, -1
        tail = si == len(plan) - 1
        for li, secs in enumerate(secs_list + ([secs_list[-1]] if tail else [])):
            n = rng.randint(120, 160)
            dt, speed = secs / n, 2 * math.pi * radius / secs
            for k in range(15 if tail and li == len(secs_list) else n):
                if k == 5 and li >= 1:
                    last_ms = round(secs_list[li - 1] * 1000)
                    best = last_ms if best < 0 else min(best, last_ms)
                flags = tm.FLAG_ON_TRACK | (tm.FLAG_PAUSED if rng.random() < 0.01 else 0)
                w.put(t, "~", _session_pkt(lap, speed, 2 * math.pi * k / n, radius, last_ms,
                                           best, flags))
                t += dt * (1 + rng.uniform(-0.05, 0.05))
            lap += 1
    w.close()
    return w.path


def t_resume_matches_a_cold_build_across_sessions_and_a_track_change():
    import random
    rng = random.Random(7)
    calls = {"resumed": 0, "fallback": 0}
    real = gl._build

    def spy(path, track_db, cars, key, old=None):
        try:
            out = real(path, track_db, cars, key, old)
        except Exception:
            calls["fallback"] += old is not None
            raise
        calls["resumed"] += old is not None
        return out
    with tempfile.TemporaryDirectory() as d:
        src = _write_sessions(os.path.join(d, "src"), rng)
        size = os.path.getsize(src)
        live = os.path.join(d, "live")
        os.makedirs(live)
        part = os.path.join(live, os.path.basename(src) + gt7_recording.PART)
        gl._build = spy
        try:
            for cut in (0.12, 0.21, 0.3, 0.47, 0.55, 0.71, 0.86, 1.0):
                _grow(src, part, int(size * cut) - (3 if cut < 1 else 0))
                got = _without_stamp(_index(part))
                gl._build = real
                want = _cold_copy(part, d, "v1")
                gl._build = spy
                assert got == dict(want, name=got["name"]), f"resumed != cold at {cut:.0%}"
        finally:
            gl._build = real
        assert {len({lap["session"] for lap in got["laps"]})} == {3}, "three GT7 sessions"
        assert calls["resumed"] >= 4 and calls["fallback"] >= 1, \
            f"both the tail replay and the track-change fallback ran: {calls}"


def t_index_computes_the_data_version_once():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        calls = []
        real = gl.gt7_data.data_version

        def counting(base, bundled=None):
            calls.append(1)
            return "v1"
        gl.gt7_data.data_version = counting
        try:
            for _ in range(2):        # a miss, then a hit
                calls.clear()
                gl.index(path, FakeTracks(), FakeCars(), d)
                assert len(calls) == 1, f"one data_version per index() call, got {len(calls)}"
        finally:
            gl.gt7_data.data_version = real


def t_write_cache_leaves_no_temp_file_on_failure():
    with tempfile.TemporaryDirectory() as d:
        target = os.path.join(d, "x.laps.json")
        try:
            gl._write_cache(target, {"bad": object()})
        except TypeError:
            pass  # expected: the dump rejects it
        else:
            raise AssertionError("a non-JSON value must not be written silently")
        assert os.listdir(d) == [], f"the temp file is removed: {os.listdir(d)}"


def t_pool_compares_counted_laps_of_the_same_track_and_car():
    with tempfile.TemporaryDirectory() as d:
        a = _index(write_circle_recording(d))
        b = _index(write_circle_recording(d, lap_secs=(20.0, 19.0, 18.0), t0=1_700_007_200.0))
        laps = gl.pool([a, b], "ring01", CAR)
        assert [lap["time_s"] for lap in laps] == [16.0, 18.0, 19.0, 20.0, 20.0], laps
        assert all(lap["status"] in gl.COUNTED for lap in laps), "only counted laps pool"
        assert gl.pool([a, b], "ring01", 1) == [], "another car never pools"
        unknown = _index(write_circle_recording(d, t0=1_700_014_400.0),
                         tracks=FakeTracks(known=False))
        assert gl.pool([a, unknown], None, CAR) == [], "an unknown track needs its session"
        mine = gl.pool([a, unknown], None, CAR, rec=unknown["rec"], session=1)
        assert {lap["rec"] for lap in mine} == {unknown["rec"]} and len(mine) == 3, \
            "the unknown track pools its own session's counted laps"
        brief = gl.summary(mine[0])
        assert "trace" not in brief and "points" not in brief and "sectors" in brief, \
            "a summary drops the trace and the points"


class _NoneTracks(FakeTracks):
    """Projects onto the circle but returns None for the sample indexes in `missing`."""
    def __init__(self, missing):
        super().__init__()
        self.missing = missing

    def project(self, points, oid):
        out = super().project(points, oid)
        return [None if i in self.missing else v for i, v in enumerate(out)]


def _samples(ds, dt=0.1, at=None):
    """Trace samples (t, d, kmh, thr, brk, steer, gear, x, z) at driven ds, placed on the
    circle at the arc lengths `at` (default ds)."""
    at = ds if at is None else at
    return [(i * dt, d, 100.0, 50.0, 0.0, 0.0, 3, R * math.cos(a / R), R * math.sin(a / R))
            for i, (d, a) in enumerate(zip(ds, at, strict=True))]


def t_trace_distance_strictly_rises_for_a_stop_and_a_step_back():
    stopped = _samples([0.0, 3.0, 6.0, 6.0, 6.0, 6.0, 9.0, 12.0, 15.0, 18.0, 21.0])
    for tracks, oid, length in ((FakeTracks(), "ring01", 1000.0),
                                (FakeTracks(known=False), None, None)):
        tr = gl._trace(stopped, tracks, oid, length)
        ds = [p["d"] for p in tr]
        assert ds == [0.0, 5.0, 10.0, 15.0, 20.0], ds
        assert all(b["t"] >= a["t"] for a, b in zip(tr, tr[1:], strict=False)), tr
    back = list(stopped)
    x, z = R * math.cos(1.0 / R), R * math.sin(1.0 / R)
    back[7] = back[7][:7] + (x, z)                 # a projection that falls back to 1 m
    tr = gl._trace(back, FakeTracks(), "ring01", 1000.0)
    ds = [p["d"] for p in tr]
    assert ds == sorted(set(ds)) and ds[-1] == 20.0, ds
    assert tr[2]["t"] == 0.633, f"10 m lies between the 9 m and 15 m samples, the step back is dropped: {tr[2]}"
    assert gl.sectors(tr, gl.lap_length_m({"trace": tr}), step_m=10.0), "sector math accepts it"


def t_trace_closes_off_grid_below_and_beyond_its_samples():
    drv = [0.0, 3.0, 6.0, 9.0, 12.0, 15.0, 18.0, 21.0]
    short = gl._trace(_samples(drv), FakeTracks(known=False), None, None, close=(12.34, 9.9))
    assert [p["d"] for p in short] == [0.0, 5.0, 10.0, 12.3] and short[-1]["t"] == 9.9, \
        f"stations past the lap length go, the closing point sits at it: {short}"
    long = gl._trace(_samples(drv), FakeTracks(known=False), None, None, close=(30.0, 9.9))
    assert [p["d"] for p in long][-2:] == [20.0, 30.0] and long[-1]["speed_kmh"] == 100.0, \
        f"a closing point past the last sample keeps that sample's values: {long[-1]}"
    assert gl._trace(_samples(drv), FakeTracks(known=False), None, None, close=(0.0, 1.0)) \
        == gl._trace(_samples(drv), FakeTracks(known=False), None, None), "no length, no closing"


def t_trace_none_projection_continues_from_the_last_projected_distance():
    drv = [0.0, 10.0, 20.0, 30.0, 40.0, 50.0]
    tr = gl._trace(_samples(drv, at=[1.1 * d for d in drv]), _NoneTracks({3}), "ring01", 1000.0)
    assert tr[6]["t"] == 0.28, \
        f"22 m projected plus 10 m driven puts the unprojected sample at 32 m: {tr[6]}"


def t_trace_ignores_a_projection_onto_another_branch_of_the_line():
    ds = [i * 10.0 for i in range(100)]
    for jump in (400.0, -300.0):
        at = list(ds)
        at[20] += jump
        tr = gl._trace(_samples(ds, dt=0.2, at=at), FakeTracks(), "ring01", 1000.0)
        got = gl.sectors(tr, gl.lap_length_m({"trace": tr}))
        assert got == [4.0, 4.0, 4.0, 4.0, 3.8], \
            f"one sample projected {jump:+} m away must not distort the lap: {got}"


def _trace(*sector_secs, sector=200.0, step=5.0):
    """Stations every 5 m; sector i of 200 m takes sector_secs[i] s at constant speed."""
    pts, t = [], 0.0
    for i, secs in enumerate(sector_secs):
        v = sector / secs
        for k in range(0 if i == 0 else 1, int(sector / step) + 1):
            pts.append({"d": i * sector + k * step, "t": round(t + k * step / v, 3),
                        "speed_kmh": round(v * 3.6, 1), "throttle": 100.0, "brake": 0.0,
                        "steer_deg": 0.0, "gear": 4, "x": 0.0, "z": 0.0})
        t += secs
    return pts


def t_sectors_every_200_m_from_the_line():
    tr = _trace(4.0, 4.0, 4.0, 4.0, 4.0)
    assert tr[0]["d"] == 0.0 and tr[-1]["d"] == 1000.0
    assert gl.lap_length_m({"trace": tr}) == 1000.0
    assert gl.sectors(tr, 1000.0) == [4.0, 4.0, 4.0, 4.0, 4.0]


def t_sectors_short_last_sector():
    tr = _trace(4.0, 4.0, 4.0, 4.0, 4.0)
    assert gl.sectors(tr, 1000.0, step_m=300.0) == [6.0, 6.0, 6.0, 2.0], \
        "boundaries 0/300/600/900 and the line at 1000"
    short = tr[:-1]                                # the trace ends at 995 m
    assert gl.sectors(short, gl.lap_length_m({"trace": short})) == [4.0, 4.0, 4.0, 4.0, 3.9]


def t_sectors_interpolates_between_stations():
    tr = _trace(4.0, 4.0, 4.0, 4.0, 4.0)
    assert gl.sectors(tr, 1000.0, step_m=203.0) == [4.06, 4.06, 4.06, 4.06, 3.76], \
        "boundaries at 203/406/609/812 fall between 5 m stations and must be interpolated"


def t_sectors_beyond_the_trace_have_no_time():
    tr = _trace(4.0, 4.0, 4.0, 4.0, 4.0)[:-4]     # ends at 980 m
    assert gl.sectors(tr, 1000.0)[-1] is None, "no time is invented past the trace"
    assert gl.sectors([], 1000.0) == [] and gl.sectors(tr, 0.0) == []
    assert gl.lap_length_m({"trace": []}) == 0.0 and gl.lap_length_m({}) == 0.0


def t_best_sectors_and_theoretical_best():
    a = {"trace": _trace(4.0, 4.0, 4.0, 4.0, 4.0)}
    b = {"trace": _trace(3.5, 4.5, 4.0, 4.2, 3.8)}
    assert gl.best_sectors([a, b]) == [3.5, 4.0, 4.0, 4.0, 3.8]
    assert gl.theoretical_best([a, b]) == 19.3
    assert gl.best_sectors([{"trace": []}]) == [] and gl.theoretical_best([]) is None
    assert gl.theoretical_best([{"trace": []}]) is None, "a lap without trace adds nothing"
    short = {"trace": _trace(4.0, 4.0, 4.0, 4.0, 4.0)[:-4]}      # ends at 980 m
    assert gl.best_sectors([short])[-1] == 3.6, "its own trace end closes the last sector"


def t_theoretical_best_clamped_to_the_fastest_lap_time():
    """Rounding each sector to the millisecond can sum above the lap that set every
    one of them; the theoretical best must never beat the actual fastest lap."""
    lap = {"sectors": [4.445] * 10, "time_s": 44.446}
    assert gl.theoretical_best([lap]) == 44.446, \
        "the rounded sector sum (44.450) must clamp to the lap's own time"
    assert gl.theoretical_best([{"trace": []}]) is None, "a lap without a time still clamps nothing"
    assert gl.theoretical_best([{"sectors": [4.445] * 10}]) == 44.45, \
        "a lap without time_s is tolerated and left unclamped"


def t_best_sectors_reads_the_sectors_of_a_summary():
    a = {"trace": _trace(4.0, 4.0, 4.0, 4.0, 4.0)}
    b = {"trace": _trace(3.5, 4.5, 4.0, 4.2, 3.8)}
    for lap in (a, b):
        lap["sectors"] = gl.sectors(lap["trace"], gl.lap_length_m(lap))
    brief = [gl.summary(a), gl.summary(b)]
    assert gl.best_sectors(brief) == gl.best_sectors([a, b]) == [3.5, 4.0, 4.0, 4.0, 3.8], \
        "a lap without its trace still has its sector times"
    assert gl.theoretical_best(brief) == 19.3


def t_unequal_sector_counts_blank_every_sector_from_the_shortest_stub_on():
    a = {"trace": _trace(4.0, 4.0, 4.0, 4.0, 4.0)}
    b = {"trace": _trace(3.5, 3.5, 3.5, 3.0, 3.0)[:-4 - 40]}  # ends at 780 m: 4 sectors, a 180 m stub
    for lap in (a, b):
        lap["sectors"] = gl.sectors(lap["trace"], gl.lap_length_m(lap))
        lap["length_m"] = gl.lap_length_m(lap)
    assert len(b["sectors"]) == 4 and b["length_m"] == 780.0, b["length_m"]
    assert gl.best_sectors([a, b]) == [3.5, 3.5, 3.5, None, None], \
        "the 180 m stub must not count as the best of a full 200 m sector"


def t_unequal_lap_lengths_blank_the_last_sector_and_the_theoretical_best():
    a = {"trace": _trace(4.0, 4.0, 4.0, 4.0, 4.0)}
    b = {"trace": _trace(3.5, 4.5, 4.0, 4.2, 3.8)[:-4]}      # ends at 980 m
    for lap in (a, b):
        lap["sectors"] = gl.sectors(lap["trace"], gl.lap_length_m(lap))
        lap["length_m"] = gl.lap_length_m(lap)
    brief = [gl.summary(a), gl.summary(b)]
    assert gl.best_sectors(brief)[-1] is None, "a last sector of unequal length is not comparable"
    assert gl.best_sectors(brief)[:4] == [3.5, 4.0, 4.0, 4.0]
    assert gl.theoretical_best(brief) is None, \
        "the Control Center pool (summaries) must agree with the report: no theoretical best"


def t_index_laps_carry_their_length_for_the_summary_form():
    with tempfile.TemporaryDirectory() as d:
        idx = _index(write_circle_recording(d))
        lap = _lap(idx, 2)
        assert lap["length_m"] == gl.lap_length_m(lap) == lap["trace"][-1]["d"]
        assert gl.lap_length_m(gl.summary(lap)) == lap["length_m"], "summary keeps the length"


def t_write_cache_temp_file_carries_the_recording_stem():
    with tempfile.TemporaryDirectory() as d:
        target = os.path.join(d, "rec1.laps.json")
        seen = []
        real = gl.os.replace
        gl.os.replace = lambda src, dst: seen.append(os.path.basename(src)) or real(src, dst)
        try:
            gl._write_cache(target, {"a": 1})
        finally:
            gl.os.replace = real
        assert seen and seen[0].startswith("rec1.laps-") and seen[0].endswith(".tmp"), \
            f"a leftover temp file names its recording: {seen}"


def t_index_retains_measured_start_and_end_fuel_load():
    with tempfile.TemporaryDirectory() as td:
        path = write_circle_recording(td)
        idx = gl.index(path, FakeTracks(), None, td)
        row = idx['laps'][1]
        assert row['fuel_start_l'] is not None and row['fuel_end_l'] is not None
        assert abs(row['fuel_start_l'] - row['fuel_end_l'] - row['fuel_used_l']) < .02


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
