#!/usr/bin/env python3
"""Shared live preparation uses the exact offline packets and numerical helpers."""
import concurrent.futures
import json
import math
import os
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'src', 'scripts'))
sys.path.insert(0, HERE)
import gt7_recording as gr
import gt7_telemetry as tm
import race_engineer_live as live
from test_gt7_laps import FakeCars, FakeTracks, _index, write_circle_recording


def feed(store, path):
    for wall, _kind, plain in gr.Recording(path).packets():
        store.put(tm.parse_packet(plain), wall)
    assert store.flush(10), 'worker did not drain accepted input'


def t_confirmed_matches_offline_and_provisional_stays_observed():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            feed(store, path)
            snap = store.snapshot()
            offline = _index(path)
            confirmed = [r for r in snap['laps'] if r['state'] == 'confirmed']
            assert [r['lap'] for r in confirmed] == [2, 3, 4]
            for row in confirmed:
                detail = store.detail(row['id'])['lap']
                expected = next(r for r in offline['laps'] if r['lap'] == row['lap'])
                assert detail['gt7_time_s'] == expected['gt7_time_s']
                assert detail['trace'] == expected['trace']
                assert detail['sectors'] == expected['sectors']
            current = snap['current']
            assert current['state'] == 'provisional' and current['time_s'] is None
            assert not current['pace_eligible']
            assert current['trace'][-1]['d'] <= current['distance_m']
            assert snap['best_s'] == 16.0
            shifts = snap['shifts']
            assert shifts['lap'] == snap['current']['lap'] and shifts['reference']['kind'] == 'unavailable', \
                'without a cached vehicle source the desk names no shift target'


def _shift_packets():
    from test_gt7_laps import _pkt
    from test_gt7_shifts import rows, live_tail
    base = tm.parse_packet(_pkt(3, 50, 0))
    for row in rows() + live_tail(.2):
        yield row['t'], base._replace(rpm=row['rpm'], gear=row['gear'],
            throttle=round(row['throttle_pct'] * 255 / 100),
            clutch_engagement=row['clutch_engagement'], best_ms=20000)


def t_shift_phases_use_packet_time_during_accelerated_replay():
    with live.Store(lambda: True, clock=lambda: 100.0) as store:
        for stamp, packet in _shift_packets():
            assert store.put(packet, 1700000000.0 + stamp)
        assert store.flush()
        [event] = store.snapshot()['shifts']['upshifts']
        assert event['pre_cut_rpm'] == 5660 and event['phase_status'] == 'measured'
        assert (event['from_gear'], event['to_gear']) == (2, 3)


def t_new_session_clears_shifts_even_with_the_same_car_and_lap_number():
    clock = [100.0]
    with live.Store(lambda: True, clock=lambda: clock[0]) as store:
        for stamp, packet in _shift_packets():
            clock[0] = 100 + stamp
            assert store.put(packet, 1700000000.0 + stamp)
        assert store.flush()
        assert len(store.snapshot()['shifts']['upshifts']) == 1
        previous_session = store._replay.eng.session
        clock[0] += .1
        assert store.put(packet._replace(lap=packet.lap - 1), 1700000000.0 + stamp + .1)
        assert store.flush()
        assert store._replay.eng.session == previous_session + 1, 'fixture must reset the GT7 session'
        assert store.snapshot()['shifts']['upshifts'] == [], 'new session inherited old lap upshifts'


def _rejected(store, lap_id):
    try:
        store.set_pin(lap_id, 'Alex')
    except live.PinError as exc:
        assert exc.code == 'pin_rejected' and 'pinned' in str(exc)
        return
    raise AssertionError(f'pin accepted for {lap_id!r}')


def t_pin_is_shared_validated_and_last_write_wins():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            feed(store, path)
            snap = store.snapshot()
            laps = {r['lap']: r for r in snap['laps']}
            assert [n for n, r in sorted(laps.items()) if r['state'] == 'confirmed'] == [2, 3, 4]
            assert snap['pin'] is None and snap['pin_revision'] == 0
            assert next(r for r in snap['laps'] if r['id'] == snap['best_id'])['time_s'] == snap['best_s']
            pin = store.set_pin(laps[3]['id'], 'Alex')
            assert pin == {'lap_id': laps[3]['id'], 'session_id': snap['session_id'], 'lap': 3,
                           'time_s': laps[3]['time_s'], 'by': 'Alex'}
            assert store.snapshot()['pin'] == pin and store.snapshot()['pin_revision'] == 1
            store.set_pin(laps[4]['id'], 'Sam')  # last write wins
            assert store.snapshot()['pin']['lap'] == 4 and store.snapshot()['pin_revision'] == 2
            assert not laps[1]['comparison_eligible'], 'fixture must keep an ineligible first lap'
            for bad in (snap['current']['id'], 'nope', 'r:x:1:2', laps[1]['id']):
                _rejected(store, bad)
            assert store.snapshot()['pin_revision'] == 2, 'a rejected pin changed the shared pin'
            assert store.snapshot()['pin']['lap'] == 4
            store.clear_pin()
            assert store.snapshot()['pin'] is None and store.snapshot()['pin_revision'] == 3


def t_pin_clears_on_new_session_and_generation():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            last = None
            for wall, _kind, plain in gr.Recording(path).packets():
                last = (wall, tm.parse_packet(plain))
                store.put(last[1], wall)
            assert store.flush(10)
            snap = store.snapshot()
            lap = next(r for r in snap['laps'] if r['state'] == 'confirmed' and r['comparison_eligible'])
            store.set_pin(lap['id'], 'Alex')
            revision = store.snapshot()['pin_revision']
            wall, packet = last
            # A lap counter that goes back starts a new GT7 session.
            assert store.put(packet._replace(lap=1), wall + .1)
            assert store.flush(10)
            after = store.snapshot()
            assert after['session_id'] != snap['session_id'], 'fixture must start a new session'
            assert after['pin'] is None, 'the pin outlived its session'
            assert after['pin_revision'] > revision
            fresh = next(r for r in after['laps'] if r['id'] == lap['id'])
            _rejected(store, fresh['id'])  # an old-session lap is no longer pinnable
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            feed(store, path)
            lap = next(r for r in store.snapshot()['laps'] if r['state'] == 'confirmed')
            store.set_pin(lap['id'], 'Alex')
            revision = store.snapshot()['pin_revision']
            store._reset_generation(new_source=True)
            store.flush()
            assert store.snapshot()['pin'] is None, 'the pin survived a new live generation'
            assert store.snapshot()['pin_revision'] > revision


def t_pinned_and_best_laps_survive_detail_eviction():
    # Lap 1 is the partial first lap, so lap 2 (15 s) is the first confirmed eligible lap
    # and stays the best; lap 3 is pinned early; later laps are slower.
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=(20.0, 15.0) + tuple(20.0 + i * .1 for i in range(1, 10)), n=100)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), details_max=2, archive_max=0,
                        queue_max=4096) as store:
            pinned = None
            for i, (wall, _kind, plain) in enumerate(gr.Recording(path).packets()):
                store.put(tm.parse_packet(plain), wall)
                if pinned is None and i % 5 == 0:
                    assert store.flush(10)
                    lap3 = next((r for r in store.snapshot()['laps']
                                 if r['lap'] == 3 and r['state'] == 'confirmed'), None)
                    if lap3 is not None:
                        pinned = store.set_pin(lap3['id'], 'Alex')['lap_id']
            assert pinned is not None, 'lap 3 never confirmed'
            assert store.flush(10)
            snap = store.snapshot()
            laps = {r['lap']: r for r in snap['laps']}
            assert snap['best_id'] == laps[2]['id'] and snap['best_s'] == 15.0
            assert store.detail(snap['best_id'])['state'] == 'ready', 'best lap evicted'
            assert store.detail(pinned)['state'] == 'ready', 'pinned lap evicted'
            assert store.detail(laps[4]['id'])['state'] == 'evicted'
            assert store.stats()['details'] <= 3


def _after_line(throttle, pedal, seconds=3.0, pit=False, before=(255, 255), fuel=50.0):
    """GT7's verdict on the crossing into lap 2 with these values held after the line;
    `before`: the car's throttle and the pedal just before it."""
    from test_gt7_laps import _pkt
    watch = live.AfterLine()
    base = tm.parse_packet(_pkt(1, 60, 0))._replace(fuel_level=fuel)
    watch.feed(base._replace(throttle=before[0], throttle_input=None if pedal is None else before[1]), 100.0, False)
    for i in range(int(seconds * 60)):
        t = i / 60
        watch.feed(base._replace(lap=2, throttle=throttle(t) if callable(throttle) else throttle, throttle_input=pedal),
                   100.1 + t, pit)
    return watch.snapshot()


def _before_line(rows, pedals=True):
    """The verdict after each recorded packet of a lap-counter-0 phase, in order."""
    from test_gt7_laps import _pkt
    watch, base, seen = live.BeforeLine(), tm.parse_packet(_pkt(0, 0, 0)), []
    for t, speed, throttle, pedal, _position, loading in rows:
        watch.feed(base._replace(lap=0, speed_mps=speed, throttle=throttle, loading=bool(loading),
                                 throttle_input=pedal if pedals else None), 100.0 + t)
        seen.append(watch.snapshot()["kind"])
    return seen


def t_a_race_start_is_told_from_a_pit_exit_while_the_lap_counter_reads_zero():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "gt7-start-phases.json"), encoding="utf-8") as fh:
        real = json.load(fh)
    for name in ("practice_pit_exit", "qualifying_pit_exit"):
        seen = _before_line(real[name])
        assert "race" not in seen and seen[-1] == "pit_exit", (name, seen[-1])
    seen = _before_line(real["race_standing_start"])
    assert seen[-1] == "race" and "pit_exit" not in seen, "a car held on the grid starts a race"
    assert real["race_standing_start"][seen.index("race")][0] - real["race_standing_start"][0][0] < 12, "told while still on the grid"
    for name in ("race_rolling_start_a", "race_rolling_start_b", "race_rolling_start_timed"):
        seen = _before_line(real[name])
        assert seen[-1] == "race", (name, "GT7 drives the car to the line", seen[-1])
        assert real[name][seen.index("race")][0] - real[name][0][0] < 3, name
    lifted = [row[:3] + [0] + row[4:] if row[2] < 255 else row for row in real["race_rolling_start_timed"]]
    assert _before_line(lifted)[-1] == "race", "GT7 rolls the car without the driver's foot on the pedal as well"
    assert _before_line(real["race_standing_start"], pedals=False)[-1] == "race", "standing needs no pedal inputs"
    assert _before_line(real["race_rolling_start_a"], pedals=False)[-1] is None, "a roll without pedal inputs stays open"
    watch = live.BeforeLine()
    from test_gt7_laps import _pkt
    base = tm.parse_packet(_pkt(0, 0, 0))
    for i in range(400):
        watch.feed(base._replace(lap=0, speed_mps=0.0, throttle=0, throttle_input=0), 100 + i / 20)
    assert watch.snapshot()["kind"] == "race"
    box = live.BeforeLine()
    for i in range(300):
        box.feed(base._replace(lap=0, speed_mps=0.0, throttle=0, throttle_input=0), 100 + i / 20)
    for i in range(300):
        box.feed(base._replace(lap=0, speed_mps=30.0, throttle=255, throttle_input=255), 115 + i / 20)
    assert box.snapshot()["kind"] == "pit_exit", "a car that waited in its pit box and then drove a long way to the line"
    out = live.BeforeLine()
    for i in range(20 * 240):
        cut = i % 60 < 3
        out.feed(base._replace(lap=0, speed_mps=40.0, throttle=0 if cut else 255, throttle_input=255), 100 + i / 20)
    assert out.snapshot()["kind"] == "pit_exit", "gear changes on a long out-lap never add up to a race start"
    watch.feed(base._replace(lap=1, speed_mps=30.0), 121.0)
    assert watch.snapshot()["kind"] == "race", "the verdict stays through the race"
    watch.feed(base._replace(lap=0, speed_mps=0.0, throttle=0, throttle_input=0), 500.0)
    assert watch.snapshot()["kind"] is None, "a new session starts open"


def t_auto_drive_after_the_line_is_a_closed_throttle_under_a_held_pedal():
    assert _after_line(0, 255) == {'lap': 2, 'autopilot': True}
    assert _after_line(255, 255)['autopilot'] is False, 'the car follows the pedal'
    assert _after_line(lambda t: 0 if 1 <= t < 1.1 else 255, 255)['autopilot'] is False, 'a gear change cuts it briefly'
    assert _after_line(lambda t: 0 if t >= 2.5 else 255, 255)['autopilot'] is False, 'too late after the line'
    assert _after_line(0, 0)['autopilot'] is None, 'a lifted pedal shows no takeover'
    assert _after_line(0, None)['autopilot'] is None, 'packets without pedal inputs'
    assert _after_line(0, 255, pit=True)['autopilot'] is None, 'the pit lane drives the car too'
    assert _after_line(0, 255, seconds=.5)['autopilot'] is None, 'not held long enough yet'
    for before in ((0, 255), (255, 0), (0, 0)):
        assert _after_line(0, 255, before=before)['autopilot'] is None, ('the driver was not driving at the line', before)
        assert _after_line(255, 255, before=before)['autopilot'] is None, before
    assert _after_line(0, 255, fuel=0.0)['autopilot'] is None, 'out of fuel GT7 drives on, that is no finish'
    from test_gt7_laps import _pkt
    with live.Store(lambda: True) as store:
        packet = tm.parse_packet(_pkt(1, 60, 0))
        store.put(packet._replace(throttle=255, throttle_input=255), 100.0)
        for i in range(90):
            store.put(packet._replace(lap=2, throttle=0, throttle_input=255), 100.1 + i / 60)
        assert store.flush(10)
        assert store.snapshot()['after_line'] == {'lap': 2, 'autopilot': True}


def t_the_race_clock_stands_still_in_a_game_pause():
    from test_gt7_laps import _pkt
    with live.Store(lambda: True) as store:
        p = tm.parse_packet(_pkt(5, 30, 0))
        for wall, paused in ((100, False), (110, False), (110, True), (400, True), (400, False), (415, False)):
            store.put(p._replace(paused=paused), float(wall))
        assert store.flush()
        assert store.snapshot()['race_clock_s'] == 25


def t_a_single_loading_packet_while_driving_is_no_loading_screen():
    from test_gt7_laps import _pkt
    with live.Store(lambda: True) as store:
        p = tm.parse_packet(_pkt(1, 30, 0))
        states = []
        for wall, loading in ((100, False), (101, True), (101.02, False), (102, True), (102.1, True), (102.4, True)):
            store.put(p._replace(loading=loading), float(wall))
            assert store.flush()
            states.append(store._receipt[2])
        assert states == ['live'] * 5 + ['loading'], f'only a lasting loading flag counts: {states}'


def t_a_shared_snapshot_equals_the_copy_and_the_radio_leaves_it_alone():
    import copy
    import driver_radio_assessment
    from test_gt7_laps import _pkt
    with live.Store(lambda: True) as store:
        for i in range(5):
            store.put(tm.parse_packet(_pkt(1, 30, i)), 100.0 + i / 60)
        assert store.flush()
        store._last_packet = None   # its age would differ between the two reads
        shared, copied = store.snapshot(shared=True), store.snapshot()
        for doc in (shared, copied):
            doc['receipt'].pop('age_s')
        assert shared == copied and shared['current'] is store._published['current']
        assert copied['current'] is not store._published['current'], 'the default stays a copy'
        before = copy.deepcopy(shared)
        driver_radio_assessment.assess(shared, {'setup': {'session': 'race', 'laps': 9, 'opening_lap': 'box'}})
        assert shared == before, 'assess() changed the shared publication'


def t_definition_checks_touch_only_files_that_exist():
    class Tracks:
        def layouts(self):
            return [dict(id=f'{i:06x}', reverse=False) for i in range(50)]
    with tempfile.TemporaryDirectory() as root, live.Store(lambda: False, tracks=Tracks(), runtime_base=root) as store:
        store._stop.set()
        store._worker.join()
        path = store._definitions.path('000007', False)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('{}')
        asked, real = [], os.stat
        live.os.stat = lambda name, *a, **k: (asked.append(name), real(name, *a, **k))[1]
        try:
            store._refresh_definitions()
        finally:
            live.os.stat = real
        rows = {row[0]: row for row in store._definition_stamp}
        assert len(rows) == 100 and rows[path][3] == 2, 'every layout keeps its row'
        assert [a for a in asked if str(a).endswith('.json')] == [path], asked


def t_slow_file_checks_leave_the_time_to_the_packets():
    assert live._next_check(10.0, 10.001) == 10.001 + live.CHECK_S
    assert live._next_check(10.0, 10.5) == 15.5, 'half a second of checks waits five seconds'


def t_a_backlog_is_logged_once_and_when_it_is_over():
    records = []
    store = live.Store(lambda: False)
    saved = live.LOG.warning, live.LOG.info
    live.LOG.warning = live.LOG.info = lambda text, *args: records.append(text % args)
    try:
        for behind in (0.1, 6, 40, 3, 0.5, 0.2):
            store._log_backlog(behind)
    finally:
        live.LOG.warning, live.LOG.info = saved
        store.close()
    assert len(records) == 2 and '6 s behind' in records[0] and 'up to 40 s' in records[1], records


def t_stale_pause_generation_and_collection_switch():
    from test_gt7_laps import _pkt
    clock = [10.0]
    enabled = [True]
    with live.Store(lambda: enabled[0], clock=lambda: clock[0]) as store:
        p = tm.parse_packet(_pkt(1, 30, 0))
        store.put(p, 100.0)
        assert store.flush()
        a = store.snapshot()
        assert a['receipt']['state'] == 'live' and a['receipt']['age_s'] == 0
        clock[0] = 15.0
        b = store.snapshot()
        assert b['receipt']['state'] == 'stale' and b['instruments'] == a['instruments']
        store.put(p._replace(paused=True), 101)
        assert store.flush()
        assert store.snapshot()['receipt']['state'] == 'paused'
        store.put(p._replace(on_track=False, paused=False), 102)
        assert store.flush()
        assert store.snapshot()['receipt']['state'] == 'menu'
        enabled[0] = False
        store.refresh_enabled()
        assert not store.put(p, 103)
        assert store.snapshot()['current'] is None
        enabled[0] = True
        store.refresh_enabled()
        store.put(p, 104)
        assert store.flush()
        assert store.snapshot()['session_id'] != a['session_id']
        with live.Store(lambda: True) as restart:
            assert restart.generation != store.generation


def t_gt7_data_reload_reaches_the_running_analysis():
    class Tracks:
        def __init__(self, recognisable):
            self._recognisable = recognisable
        def recognisable(self):
            return self._recognisable
        def match(self, points, distance):
            return None
    old, new, cars = Tracks(False), Tracks(True), FakeCars()
    with live.Store(lambda: True, tracks=old) as store:
        assert store.snapshot()['track_recognition'] is False, 'missing recognition data was not reported'
        store.reload_data(cars, new)
        deadline = time.monotonic() + 5
        while store._tracks is not new and time.monotonic() < deadline:
            time.sleep(.05)
        assert store._tracks is new and store._cars is cars, 'reloaded GT7 data did not reach the analysis'
        assert store._replay.eng.track_db is new, 'the running lap engine kept the old track data'
        assert store.snapshot()['track_recognition'] is True, 'recognition state ignored the reloaded data'
    with live.Store(lambda: True) as store:
        assert store.snapshot()['track_recognition'] is False, 'no track data reported as recognisable'


def t_track_pick_names_the_open_lap_and_yields_to_a_clear_recognition():
    pick = {"id": "ring02", "track": "Other Ring", "layout": "Full", "reverse": False}
    for tracks, closed_ids in ((FakeTracks(known=False), {'ring02'}), (FakeTracks(), {'ring01'})):
        with tempfile.TemporaryDirectory() as d:
            path = write_circle_recording(d)
            packets = list(gr.Recording(path).packets())
            with live.Store(lambda: True, tracks=tracks, cars=FakeCars(), queue_max=4096) as store:
                store.set_track_pick(pick)
                deadline = time.monotonic() + 5
                while store._pick is None and time.monotonic() < deadline:
                    time.sleep(.05)
                wall, _kind, plain = packets[0]
                store.put(tm.parse_packet(plain), wall)
                assert store.flush(10)
                current = store.snapshot()['current']
                assert current is not None and current['track_id'] == 'ring02', \
                    f"the first lap must carry the picked layout: {current and current.get('track_id')}"
                for wall, _kind, plain in packets[1:]:
                    store.put(tm.parse_packet(plain), wall)
                assert store.flush(10)
                closed = {r['track_id'] for r in store.snapshot()['laps'] if r['state'] == 'confirmed'}
                assert closed == closed_ids, f"closed laps: {closed}, expected {closed_ids}"


def t_a_lap_recognised_as_another_layout_stays_in_its_race():
    class Flipping(FakeTracks):
        """The third lap matches another layout, as a clean lap after two pit laps did at Spa."""
        matches=0
        def match(self,points,length_m):
            found=super().match(points,length_m)
            if found:
                self.matches+=1
                if self.matches%2==0:found=dict(found,id='ring02',layout='Short')
            return found
    with tempfile.TemporaryDirectory() as d:
        packets=list(gr.Recording(write_circle_recording(d)).packets());seen=set()
        with live.Store(lambda:True,tracks=Flipping(),cars=FakeCars(),queue_max=4096) as store:
            for i,(wall,_kind,plain) in enumerate(packets):
                store.put(tm.parse_packet(plain),wall)
                if i%200==0:
                    assert store.flush(10);seen.add(store.snapshot()['session_id'])
            assert store.flush(10);snap=store.snapshot();seen.add(snap['session_id'])
            tracks={r['track_id'] for r in snap['laps'] if r['track_id']}
            assert {'ring01','ring02'}<=tracks,tracks
            assert len(seen-{None})==1 and len({r['session_id'] for r in snap['laps']})==1,(seen,'one race, one session')


def t_track_pick_rests_while_a_recording_is_replayed():
    pick = {"id": "ring02", "track": "Other Ring", "layout": "Full", "reverse": False}
    with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars()) as store:
        store.set_track_pick(pick)
        deadline = time.monotonic() + 5
        while store._pick is None and time.monotonic() < deadline:
            time.sleep(.05)
        assert store._replay.eng.track_pick["id"] == "ring02"
        store.reset(dict(active=True, label="old", speed=1.0, live_gap=False))
        assert store._replay.eng.track_pick is None, "a replay must not show the event's layout"
        store.reset(dict(active=False, label="", speed=1.0, live_gap=True))
        assert store._replay.eng.track_pick["id"] == "ring02", "live analysis must get the pick back"


def t_every_lap_of_a_long_race_stays_open_without_a_recording():
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=tuple(20.0 - i * .1 for i in range(12)), n=100)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), details_max=2,
                        queue_max=4096, runtime_base=d) as store:
            feed(store, path)
            laps = store.snapshot()['laps']
            assert len(laps) >= 11 and store.stats()['details'] <= 2
            assert {r['detail_state'] for r in laps} == {'ready'}
            for row in laps:
                got = store.detail(row['id'])
                assert got['state'] == 'ready' and got['lap']['trace'], row['lap']
                assert got['lap']['time_s'] == row['time_s'] and got['lap']['notes'] == []
            assert store.stats()['replays'] == 0, 'no recording is read again for an older lap'
            store.bind_recording(path)
            gt7_context.Store.for_recording(path).save({'notes': [], 'sessions': {'1': {'confirmed': True,
                'stints': [{'id': 'initial', 'start_lap': 1, 'confirmed': True, 'compound': 'RM'}]}}}, 0)
            store._read_context()
            now = store.snapshot()['laps'][1]
            assert store.detail(now['id'])['lap']['compound'] == now['compound'], 'later race settings reach it'


def t_bounds_eviction_concurrent_readers_and_async_recovery():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=tuple(20.0 - i * .1 for i in range(12)), n=100)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), details_max=2, archive_max=0,
                        summaries_max=8, queue_max=4096, runtime_base=d) as store:
            feed(store, path)
            snap = store.snapshot()
            assert len(snap['laps']) == 8 and store.stats()['details'] <= 2
            old = snap['laps'][0]
            assert store.detail(old['id'])['state'] == 'evicted'
            store.bind_recording(path)
            pending = store.detail(old['id'])
            assert pending['state'] in ('pending', 'ready')
            assert store.wait_recovery(10)
            recovered = store.detail(old['id'])
            assert recovered['state'] == 'ready' and recovered['lap']['id'] == old['id']
            assert store.snapshot()['current']['id'] == snap['current']['id']
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                reads = list(pool.map(lambda _: store.snapshot(), range(40)))
            versions = {}
            for result in reads:
                payload = json.dumps({k: v for k, v in result.items() if k != 'receipt'}, sort_keys=True)
                revision = result['revision']
                versions.setdefault(revision, payload)
                assert versions[revision] == payload, 'read mixed fields from different publications'
                assert result['generation'] == snap['generation']
                assert result['current']['id'] == snap['current']['id']
            assert store.stats()['replays'] == 1
            recovered['lap']['trace'].clear()
            assert store.detail(old['id'])['lap']['trace'], 'reader mutated shared history'
        # Background context reads may hold the file open on Windows. Stop the
        # readers before deleting the source, then recheck the cached lookup.
        os.unlink(path)
        assert store.detail(old['id'])['state'] == 'unavailable'


def t_ingestion_does_not_wait_for_analysis_and_overflow_is_visible():
    from test_gt7_laps import _pkt
    block, entered = threading.Event(), threading.Event()
    with live.Store(lambda: True, queue_max=2) as store:
        original = store._consume
        def slow(item):
            entered.set()
            assert block.wait(5)
            original(item)
        store._consume = slow
        p = tm.parse_packet(_pkt(1, 30, 0))
        store.put(p, 100)
        assert entered.wait(2)
        start = time.monotonic()
        accepted = [store.put(p, 101 + i) for i in range(10)]
        elapsed = time.monotonic() - start
        pending = store.snapshot()
        block.set()
        assert elapsed < .1 and not all(accepted), 'ingestion waited for preparation'
        assert pending['receipt']['state'] == 'preparing'
        assert pending['receipt']['packet_age_s'] < .1
        assert store.flush()
        assert store.stats()['dropped'] > 0
        assert not store.snapshot()['current']['pace_eligible']


def t_context_revision_and_session_limits():
    import gt7_context
    from test_gt7_laps import _pkt
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            store.bind_recording(path)
            feed(store, path)
            old = store.snapshot()
            context = gt7_context.Store.for_recording(path)
            doc = context.read()
            data = {'notes': [], 'sessions': {'1': {'settings': {'bop': True},
                    'confirmed': True, 'stints': [], 'lap_roles': {'3': 'pit'}}}}
            context.save(data, doc['revision'])
            store._read_context()
            new = store.snapshot()
            assert new['context_revision'] > old['context_revision']
            changed = next(r for r in new['laps'] if r['lap'] == 3)
            assert changed['analysis_role'] == 'pit' and not changed['comparison_eligible']
            assert new['current']['id'] == old['current']['id']
            assert new['best_s'] == 20.0
            with open(context.path, 'w', encoding='utf-8') as f:
                f.write('{invalid')
            store._read_context()
            invalid = store.snapshot()
            assert invalid['context_revision'] is None and invalid['warnings']
            assert not any(r['context_confirmed'] for r in invalid['laps'])
            assert not invalid['current']['context_confirmed']
            os.unlink(context.path)
            context.save(data, 0)
            store._read_context()
            assert store.snapshot()['context_revision'] == 1
            assert store.snapshot()['best_s'] == 20.0
    with live.Store(lambda: True, queue_max=4096) as store:
        p = tm.parse_packet(_pkt(1, 30, 0))
        for i in range(30):
            store.put(p._replace(car_id=100 + i), 100 + i * 5)
        assert store.flush()
        snap = store.snapshot()
        assert len(snap['sessions']) <= live.SESSIONS_MAX
        assert len({r['id'] for r in snap['laps']}) == len(snap['laps'])
        assert len({r['session_id'] for r in snap['laps']}) > 1


def t_unconfirmed_time_never_becomes_a_confirmed_best():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            for wall, _kind, plain in gr.Recording(path).packets():
                store.put(tm.parse_packet(plain)._replace(last_ms=-1), wall)
            assert store.flush()
            snap = store.snapshot()
            assert snap['best_s'] is None
            assert all(r['state'] == 'unconfirmed' and r['time_s'] is None
                       and not r['pace_eligible'] for r in snap['laps'])


def t_disabled_collection_clears_published_details_and_missing_channels():
    enabled = [True]
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: enabled[0], queue_max=4096) as store:
            feed(store, path)
            lid = store.snapshot()['laps'][0]['id']
            assert store.detail(lid)['state'] == 'ready'
            enabled[0] = False
            store.refresh_enabled()
            assert store.detail(lid)['state'] == 'unavailable'
    from test_gt7_laps import _pkt
    pkt = tm.parse_packet(_pkt(1, 30, 0))._replace(rpm=None, gear=None, steer_rad=None,
                                               speed_mps=float('nan'))
    values = live.instruments(pkt)
    assert values['speed_kmh'] is None and values['steer_rad'] is None


def t_recovery_source_replacement_and_deleted_context_fail_closed():
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        source = gt7_context.source_identity(path)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars()) as store:
            store.bind_recording(path)
            store.recording_snapshot(source, path)
            assert store.wait_recovery(10)
            assert store.recording_snapshot(source, path)['state'] == 'ready'
            with open(path, 'rb') as f:
                data = f.read()
            st = os.stat(path)
            with open(path, 'wb') as f:
                f.write(data.replace(source.encode(), ('0' * len(source)).encode(), 1))
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
            assert store.recording_detail(source, path, 1, 2)['state'] == 'unavailable'
            assert store.recording_snapshot(source, path)['state'] == 'unavailable'
            os.unlink(path)
            store._read_context()
            time.sleep(.25)
            assert store._worker.is_alive(), 'missing context stopped telemetry preparation'


def t_late_recovery_target_is_not_declared_exhausted():
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=(20.0,) * 24, n=100)
        source = gt7_context.source_identity(path)
        original = live._bounded_recording
        reached, release = threading.Event(), threading.Event()
        def held(*args, **kwargs):
            result = original(*args, **kwargs)
            reached.set()
            assert release.wait(5)
            result['requested'] = set(args[4])  # EOF barrier, before the replay seals its targets.
            return result
        live._bounded_recording = held
        try:
            with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars()) as store:
                assert store.recording_detail(source, path, 1, 2)['state'] == 'pending'
                assert reached.wait(5)
                assert store.recording_detail(source, path, 1, 3)['state'] == 'pending'
                release.set()
                assert store.wait_recovery(10)
                assert store.recording_detail(source, path, 1, 2)['state'] == 'ready'
                assert store.recording_detail(source, path, 1, 3)['state'] == 'pending'
                assert store.wait_recovery(10)
                assert store.recording_detail(source, path, 1, 3)['state'] == 'ready'
        finally:
            release.set()
            live._bounded_recording = original


def t_epoch_recovery_and_context_bindings_require_the_actual_source():
    import gt7_context
    from test_gt7_laps import _pkt
    enabled = [True]
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        source = gt7_context.source_identity(path)
        with live.Store(lambda: enabled[0], tracks=FakeTracks(), cars=FakeCars(),
                        queue_max=4096, details_max=2, archive_max=0) as store:
            p = tm.parse_packet(_pkt(1, 30, 0))
            for i in range(3):
                store.put(p._replace(car_id=i + 1), 100 + i * 5)
            assert store.flush()
            store.bind_recording(path)
            assert store._session_offset > 0
            enabled[0] = False
            store.refresh_enabled()
            enabled[0] = True
            store.refresh_enabled()
            feed(store, path)
            old = next(r for r in store.snapshot()['laps'] if r['lap'] == 2)
            assert old['recording_session'] >= 1
            assert store.detail(old['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(old['id'])['state'] == 'ready'
            with open(path, 'rb') as f:
                raw = f.read()
            with open(path, 'wb') as f:
                f.write(raw.replace(source.encode(), ('1' * len(source)).encode(), 1))
            replacement = gt7_context.Store.for_recording(path)
            replacement.save({'notes': [], 'sessions': {'1': {'confirmed': True,
                'stints': [{'id': 'new', 'start_lap': 1, 'confirmed': True,
                            'compound': 'RH'}]}}}, 0)
            store._read_context()
            snap = store.snapshot()
            assert snap['warnings'] and snap['context_revision'] is None
            assert snap['current']['compound'] is None


def t_telemetry_consumer_is_additive_and_failures_do_not_stop_the_store():
    from test_gt7_laps import _pkt
    class Consumer:
        def __init__(self):
            self.values = []
        def put(self, pkt, wall):
            self.values.append((pkt, wall))
    consumer = Consumer()
    store = tm.TelemetryStore(engineer=consumer)
    p = tm.parse_packet(_pkt(1, 30, 0))
    store.update(p, 100)
    assert consumer.values == [(p, 100)]
    assert store.recorder is None
    class Broken:
        def put(self, *_args):
            raise ValueError('synthetic preparation failure')
    store.engineer = Broken()
    store.update(p, 101)
    assert store.data()['lap'] == 1


def t_relay_collection_follows_the_profile_without_a_browser_or_recording():
    import test_console_gate as fixture
    import race_engineer_access
    from test_gt7_laps import _pkt
    with tempfile.TemporaryDirectory() as d:
        access = race_engineer_access.Store(d, available=True)
        telemetry = tm.TelemetryStore()
        store = fixture.m.engineer_live_for(access, telemetry, os.path.join(d, 'telemetry-recordings'), d, None)
        try:
            pkt = tm.parse_packet(_pkt(1, 30, 0))
            assert not store.put(pkt, 100)
            access.update(enabled=True, expected=0)
            store.refresh_enabled()
            telemetry.update(pkt, 100)
            assert store.flush()
            assert store.snapshot()['current'] is not None
            assert telemetry.recorder is None, 'Engineer opt-in started a recording'
            tracks = FakeTracks()
            telemetry.reload_data(FakeCars(), tracks)
            deadline = time.monotonic() + 5
            while store._tracks is not tracks and time.monotonic() < deadline:
                time.sleep(.05)
            assert store._tracks is tracks, 'a relay GT7 data reload skipped the Engineer analysis'
            access.update(enabled=False, expected=1)
            store.refresh_enabled()
            assert not store.put(pkt, 101)
        finally:
            store.close()


def t_active_recording_prefix_survives_appends_and_detects_changed_measurements():
    import struct
    from test_gt7_laps import _pkt
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        part = path + '.part'
        os.rename(path, part)
        original = live._bounded_recording
        reached, release = threading.Event(), threading.Event()
        def held(*args, **kwargs):
            result = original(*args, **kwargs)
            reached.set()
            assert release.wait(5)
            return result
        live._bounded_recording = held
        try:
            with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(),
                            queue_max=4096, details_max=2, archive_max=0) as store:
                store.bind_recording(part)
                feed(store, part)
                brief = next(r for r in store.snapshot()['laps'] if r['lap'] == 2)
                assert store.detail(brief['id'])['state'] == 'pending'
                assert reached.wait(5)
                with open(part, 'ab') as f:
                    f.write(gr._encode(1_700_000_080.6, ord('~'), _pkt(5, 50, .2, 20000)))
                release.set()
                assert store.wait_recovery(10)
                assert store.detail(brief['id'])['state'] == 'ready'
                with open(part, 'ab') as f:
                    f.write(gr._encode(1_700_000_080.65, ord('~'), _pkt(5, 50, .21, 20000)))
                assert store.detail(brief['id'])['state'] == 'ready'
                assert store.stats()['replays'] == 1, 'reader replayed after a normal append'
                rec = gr.Recording(part)
                offset = None
                for _wall, _kind, plain in rec.packets():
                    if tm.parse_packet(plain).lap == 2:
                        offset = rec.record_start + gr._REC.size + tm.OFF_SPEED
                        break
                assert offset is not None, 'fixture has no timed lap to modify'
                with open(part, 'r+b') as f:
                    f.seek(offset)
                    f.write(struct.pack('<f', 55.0))
                assert store.detail(brief['id'])['state'] == 'pending'
                assert store.wait_recovery(10)
                assert store.detail(brief['id'])['state'] == 'unavailable'
                with open(part, 'r+b') as f:
                    f.truncate(100)
                assert store.detail(brief['id'])['state'] != 'ready'
        finally:
            release.set()
            live._bounded_recording = original


def t_active_samples_and_context_revisions_respect_byte_budgets():
    import gt7_context
    from test_gt7_laps import _pkt
    from unittest.mock import patch
    with patch.object(live, 'SAMPLES_MAX', 8):
        with live.Store(lambda: True, queue_max=4096) as store:
            pkt = tm.parse_packet(_pkt(1, 50, 0))
            for i in range(100):
                store.put(pkt, 100 + i * .1)
            assert store.flush()
            assert store.stats()['samples'] <= 8
            assert store.snapshot()['current']['data_quality'] == 'interrupted'
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            store.bind_recording(path)
            feed(store, path)
            before = store.stats()['detail_bytes']
            context = gt7_context.Store.for_recording(path)
            with patch.object(live, 'DETAIL_BYTES_MAX', before + 1):
                context.save({'notes': [], 'sessions': {'1': {'confirmed': True,
                    'stints': [{'id': 'initial', 'start_lap': 1, 'confirmed': True,
                                'compound': 'RM', 'strategy': {'fuel_map': 1,
                                'note': 'Synthetic economy context ' * 40}}]}}}, 0)
                store._read_context()
                assert store.stats()['detail_bytes'] <= before + 1


def t_context_revision_rechecks_the_individual_entry_budget():
    import gt7_context
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            store.bind_recording(path)
            feed(store, path)
            count = store.stats()['details']
            cap = max(store._sizes.values()) + 1
            context = gt7_context.Store.for_recording(path)
            with patch.object(live, 'ENTRY_BYTES_MAX', cap):
                context.save({'notes': [], 'sessions': {'1': {'confirmed': True,
                    'stints': [{'id': 'initial', 'start_lap': 1, 'confirmed': True,
                                'compound': 'RM', 'strategy': {'fuel_map': 1,
                                'note': 'Synthetic economy context ' * 40}}]}}}, 0)
                store._read_context()
                assert store.stats()['details'] < count
                assert all(size <= cap for size in store._sizes.values())


def t_recovery_refuses_a_prefix_changed_during_preparation():
    import gt7_context
    from test_gt7_laps import _pkt
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        part = path + '.part'
        os.rename(path, part)
        source = gt7_context.source_identity(part)
        original = live._bounded_recording
        reached, release = threading.Event(), threading.Event()
        def held(*args, **kwargs):
            result = original(*args, **kwargs)
            reached.set()
            assert release.wait(5)
            return result
        live._bounded_recording = held
        try:
            with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars()) as store:
                store.recording_detail(source, part, 1, 2)
                assert reached.wait(5)
                with open(part, 'r+b') as f:
                    f.seek(-8, os.SEEK_END)
                    old = f.read(1)
                    f.seek(-1, os.SEEK_CUR)
                    f.write(bytes([old[0] ^ 1]))
                    f.seek(0, os.SEEK_END)
                    f.write(gr._encode(1_700_000_080.6, ord('~'), _pkt(5, 50, .2, 20000)))
                release.set()
                assert store.wait_recovery(10)
                assert not store._recovery, 'changed prefix was published as verified'
        finally:
            release.set()
            live._bounded_recording = original


def t_unconfirmed_recorded_prefix_retries_after_confirming_append():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        rec = gr.Recording(path)
        prefix = None
        for _wall, _kind, plain in rec.packets():
            if tm.parse_packet(plain).lap == 3:
                prefix = rec.pos
                break
        assert prefix is not None, 'fixture has no closing lap boundary'
        with open(path, 'rb') as f:
            raw = f.read()
        part = path + '.part'
        with open(part, 'wb') as f:
            f.write(raw[:prefix])
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(),
                        queue_max=4096, details_max=2, archive_max=0) as store:
            store.bind_recording(part)
            feed(store, path)
            brief = next(r for r in store.snapshot()['laps'] if r['lap'] == 2)
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.stats()['replays'] == 1
            with open(part, 'ab') as f:
                f.write(raw[prefix:])
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(brief['id'])['state'] == 'ready'
            assert store.stats()['replays'] == 2


def t_confirmed_best_and_theory_respect_known_strategy_changes():
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=(20.0, 16.0, 20.0, 20.0))
        context = gt7_context.Store.for_recording(path)
        context.save({'notes': [], 'sessions': {'1': {'confirmed': True,
            'stints': [{'id': 'initial', 'start_lap': 1, 'confirmed': True,
                        'compound': 'RM', 'strategy': {'fuel_map': 1},
                        'strategy_changes': [{'lap': 3, 'recording_s': 36.0,
                                              'strategy': {'fuel_map': 2}}]}]}}}, 0)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        runtime_base=d) as store:
            store.bind_recording(path)
            store._read_context()
            feed(store, path)
            snap = store.snapshot()
            assert snap['current']['strategy']['fuel_map'] == 2
            assert snap['best_s'] == 20.0, 'known incompatible fuel strategy contaminated best'
            assert snap['theoretical_s'] == 20.0
            assert snap['mini_sector_sum_s'] == 20.0, 'the diagnostic shares the filtered pool'


def t_prefix_byte_boundary_excludes_later_packets():
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        rec = gr.Recording(path)
        prefix = None
        for _wall, _kind, plain in rec.packets():
            if tm.parse_packet(plain).lap == 3:
                prefix = rec.pos
                break
        assert prefix is not None, 'fixture has no closing lap boundary'
        result = live._bounded_recording(path, gt7_context.source_identity(path),
                                        FakeTracks(), FakeCars(), {(1, 2, None)}, limit=prefix)
        assert {r['lap'] for r in result['laps']} <= {1, 2}
        lap = result['details'][(1, 2)]
        assert lap['gt7_time_s'] is None


def t_recorded_confirmation_expiry_is_unavailable_not_endless_pending():
    import struct
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        part = path + '.part'
        with open(path, 'rb') as src, open(part, 'wb') as dst:
            dst.write(src.readline())
            for wall, kind, plain in gr.Recording(path).packets():
                packet = bytearray(plain)
                struct.pack_into('<i', packet, tm.OFF_LAST_MS, -1)
                dst.write(gr._encode(wall, ord(kind), packet))
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        details_max=2, archive_max=0) as store:
            store.bind_recording(part)
            feed(store, path)
            brief = next(r for r in store.snapshot()['laps'] if r['lap'] == 2)
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(brief['id'])['state'] == 'unavailable'


def t_recording_header_and_stop_do_not_misbind_future_laps():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        part = path + '.part'
        with open(path, 'rb') as f:
            header, remaining = f.readline(), f.read()
        with open(part, 'wb') as f:
            f.write(header)
        active = [part]
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        recording_source=lambda: active[0]) as store:
            store._sync_recording()
            assert store._recording_started is None
            with open(part, 'ab') as f:
                f.write(remaining)
            store._sync_recording()
            assert store._recording_started == 1_700_000_000.0
            active[0] = None
            store._sync_recording()
            feed(store, path)
            assert not store._bindings, 'stopped recording claimed later live laps'
            assert store.snapshot()['history'] == 'volatile'


def t_recorded_prefix_ending_midlap_waits_until_the_known_lap_end():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        rec = gr.Recording(path)
        prefix = None
        for wall, _kind, _plain in rec.packets():
            if wall >= 1_700_000_030.0:
                prefix = rec.pos
                break
        assert prefix is not None, 'fixture ends before the requested mid-lap prefix'
        with open(path, 'rb') as f:
            raw = f.read()
        part = path + '.part'
        with open(part, 'wb') as f:
            f.write(raw[:prefix])
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        details_max=2, archive_max=0) as store:
            store.bind_recording(part)
            feed(store, path)
            brief = next(r for r in store.snapshot()['laps'] if r['lap'] == 2)
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(brief['id'])['state'] == 'pending'
            with open(part, 'ab') as f:
                f.write(raw[prefix:])
            assert store.detail(brief['id'])['state'] == 'pending'
            assert store.wait_recovery(10)
            assert store.detail(brief['id'])['state'] == 'ready'


def _theory_row(lap, time_s, mini, larger, fp='fp1', variant='provisional-3'):
    return {'lap': lap, 'time_s': time_s, 'track_id': 'ring01', 'car_id': 1, 'sectors': mini,
            'pace_eligible': True, 'comparison_eligible': True, 'capture_complete': True,
            'trace_complete': True, 'time_valid': True, 'analysis_role': 'regular',
            'definition_fingerprint': fp,
            'larger_sectors': {'variant_id': variant, 'name': 'Provisional thirds',
                               'kind': 'provisional', 'reviewed': False,
                               'bounds_m': [0.0, 400.0, 800.0, 1200.0],
                               'names': ['Section 1', 'Section 2', 'Section 3'],
                               'times_s': larger}}


def t_theory_headline_composes_larger_sectors_not_mini_sectors():
    # #813: the headline theoretical best is the larger-sector composition; the
    # 200 m mini-sector best sum stays a diagnostic. Lap 1 wins sectors 1 and 3
    # by tiny mini-sector margins, lap 2 wins the middle mini-sectors: the mini
    # sum picks the best of every 200 m and lands below what any section allows.
    a = _theory_row(1, 30.0, [5.0, 4.8, 5.2, 5.0, 4.9, 5.1], [9.8, 10.2, 10.0])
    b = _theory_row(2, 30.1, [5.1, 4.9, 5.0, 5.1, 5.0, 5.0], [10.0, 10.1, 10.0])
    theory = live.theoretical([a, b])
    assert theory['time_s'] == 29.9, theory          # 9.8 + 10.1 + 10.0
    assert theory['confirmed'] is False and theory['sectors'] == 'Provisional thirds', theory
    assert live.mini_sector_sum([a, b]) == 29.7       # 5.0+4.8+5.0+5.0+4.9+5.0: below every section
    # laps on another definition or variant never mix into one composition
    other = _theory_row(3, 29.0, [4.0] * 6, [9.0, 9.0, 9.0], fp='fp-other')
    assert live.theoretical([a, b, other])['time_s'] == 27.0, 'the newest definition decides'
    assert live.theoretical([other, a, b])['time_s'] == 29.9
    # without larger sectors there is no headline value, never a mini-sector stand-in
    bare = {k: v for k, v in a.items() if k != 'larger_sectors'}
    assert live.theoretical([bare]) is None


def t_snapshot_reports_larger_sector_theory_and_the_mini_diagnostic():
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=(20.0, 16.0, 20.0, 20.0))
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        runtime_base=d) as store:
            feed(store, path)
            snap = store.snapshot()
            assert snap['theoretical_s'] is not None, snap['theoretical_s']
            assert snap['theoretical_sectors'] == 'Provisional thirds', snap.get('theoretical_sectors')
            assert snap['theoretical_confirmed'] is False
            assert snap['mini_sector_sum_s'] is not None


def t_larger_sector_times_survive_a_context_reannotation_without_detail():
    # A context change re-annotates retained summaries, which carry no trace. Their
    # measured larger-sector times must survive it, as the mini-sector times do.
    import gt7_context
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d, lap_secs=(20.0, 16.0, 20.0, 20.0))
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        details_max=1, archive_max=0, runtime_base=d) as store:
            store.bind_recording(path)
            feed(store, path)
            before = store.snapshot()['theoretical_s']
            assert before == 16.0, before
            context = gt7_context.Store.for_recording(path)
            context.save({'notes': [], 'sessions': {'1': {'confirmed': False, 'stints': []}}}, 0)
            store._read_context()
            snap = store.snapshot()
            times = [(r.get('larger_sectors') or {}).get('times_s') for r in store._summaries.values()
                     if r.get('state') == 'confirmed']
            assert times and all(t and None not in t for t in times), times
            assert snap['theoretical_s'] == before, snap['theoretical_s']


def _thirds_recording(d, laps):
    """One lap per (t1, t2, t3) entry around the 1000 m circle, each third driven in its
    own time on a slightly different line; lap 1 is the engine's partial lap."""
    import struct
    import gt7_recording
    from test_gt7_laps import R, _pkt
    w = gt7_recording.RecordingWriter(d, "Solo", "dev", flush_s=0.05, queue_max=0)
    t, last_ms, plan = 1_700_000_000.0, -1, list(laps) + [laps[-1]]
    for li, thirds in enumerate(plan):
        k = 0
        for part, secs in enumerate(thirds):
            n = 90 + 7 * part + 3 * li                       # a distinct sampling per lap
            for i in range(n if li < len(laps) else 4):
                if li >= 2 and k == 5:
                    last_ms = round(sum(plan[li - 1]) * 1000)
                angle = 2 * math.pi * (part + i / n) / 3
                pkt = bytearray(_pkt(li + 1, (1000.0 / 3) / secs, angle, last_ms))
                r = R + 0.7 * li                             # each lap drives its own line
                struct.pack_into("<3f", pkt, tm.OFF_POS, r * math.cos(angle), 0.0, r * math.sin(angle))
                w.put(t, "~", bytes(pkt))
                t += secs / n
                k += 1
    w.close()
    return w.path


def t_theory_composes_sectors_of_different_laps_on_the_automatic_thirds():
    # The live store annotates one lap at a time. Proposing the automatic thirds from
    # every lap's own trace gave each lap its own bounds and fingerprint, so the
    # headline was always just the newest lap's time.
    with tempfile.TemporaryDirectory() as d:
        path = _thirds_recording(d, [(7.0, 7.0, 7.0), (6.0, 7.0, 7.0), (7.0, 7.0, 6.0),
                                     (7.0, 7.0, 7.0)])
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096,
                        runtime_base=d) as store:
            feed(store, path)
            snap = store.snapshot()
            fps = {r.get('definition_fingerprint') for r in store._summaries.values()
                   if r.get('state') == 'confirmed'}
            assert len(fps) == 1, f"one automatic definition for the layout: {fps}"
            assert snap['best_s'] == 20.0, snap['best_s']
            assert snap['theoretical_s'] is not None and snap['theoretical_s'] < 19.5, \
                f"lap 2's first and lap 3's last third compose below the best lap: {snap['theoretical_s']}"


def t_steady_definitions_keep_one_regular_proposal_and_yield_to_a_saved_one():
    class Saved:
        definition = None

        def read(self, layout, reverse):
            return {'definition': self.definition, 'source': 'none'}
    store = Saved()
    steady = live._SteadyDefinitions(store)
    proposal = lambda fp: {'track_definition_snapshots': {fp: {
        'layout_id': 'L1', 'reverse': False, 'reviewed': False,
        'default_variant': 'provisional-3', 'mark': fp}}}
    regular = {'lap_role': 'regular', 'trace_complete': True}
    steady.keep(dict(regular, lap_role='first'), proposal('out'))
    steady.keep(dict(regular, trace_complete=False), proposal('cut'))
    assert steady.read('L1', False)['definition'] is None, 'an irregular lap seeds nothing'
    steady.keep(regular, proposal('one'))
    steady.keep(regular, proposal('two'))
    assert steady.read('L1', False)['definition']['mark'] == 'one', 'the first proposal stays'
    assert steady.read('L1', True)['definition'] is None, 'per direction'
    store.definition = {'mark': 'saved'}
    assert steady.read('L1', False)['definition'] == {'mark': 'saved'}, 'a saved definition wins'


def t_a_lap_that_opens_loading_or_off_track_keeps_its_session():
    """A pit stop across the line: GT7 sends `loading` with the lap step."""
    for closed in (dict(loading=True), dict(on_track=False)):
        _opens_closed(closed)


def _opens_closed(closed):
    with tempfile.TemporaryDirectory() as d:
        path = write_circle_recording(d)
        with live.Store(lambda: True, tracks=FakeTracks(), cars=FakeCars(), queue_max=4096) as store:
            seen, held = [], 0
            for wall, _kind, plain in gr.Recording(path).packets():
                packet = tm.parse_packet(plain)
                if packet.lap == 3 and held < 60:
                    packet, held = packet._replace(**closed), held + 1
                    store._last_publish = None      # publish on this very packet
                    store.put(packet, wall)
                    assert store.flush(10)
                    seen.append(store.snapshot())
                    continue
                store.put(packet, wall)
            assert store.flush(10)
            assert held == 60 and any(s['current'] is None for s in seen), 'fixture must open lap 3 without a sample'
            assert {s['session_id'] for s in seen} == {store.snapshot()['session_id']}, \
                'the stop must not end the session'


if __name__ == '__main__':
    for name, fn in sorted(list(globals().items())):
        if name.startswith('t_'):
            fn()
            print('ok', name)
    print('ALL PASS')
