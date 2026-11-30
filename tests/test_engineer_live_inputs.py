#!/usr/bin/env python3
"""The Race Engineer desk's throttle/brake trace: the shared dashboard engine's samples,
the HUD's trace, served read-only through the gated `trace` route.
Run: python3 tests/test_engineer_live_inputs.py"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src/scripts'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import console_policy
import gt7_dash_engine
import gt7_telemetry as tm
import race_engineer_api as api
import race_engineer_live as live
from race_engineer_access import AccessError
from test_gt7_laps import _pkt


def _drive(telemetry, seconds):
    base = tm.parse_packet(_pkt(1, 30, 0))
    for i in range(int(seconds * 60)):              # GT7 sends 60 packets per second
        telemetry.update(base._replace(throttle=255 if i % 2 else 0, brake=51), 1000 + i / 60)
    assert telemetry.engineer.flush(10), 'worker did not drain accepted input'


def _stores():
    store = live.Store(lambda: True, queue_max=4096)
    return store, tm.TelemetryStore(engineer=store, dash=gt7_dash_engine)


def t_the_trace_is_the_huds():
    store, telemetry = _stores()
    with store:
        _drive(telemetry, 10)
        service = api.Service(store, telemetry=telemetry)
        try:
            samples = service.request('trace', {}, None)['samples']
            assert samples == telemetry.trace(), 'the desk draws the samples the HUD draws'
            assert samples[-1]['t'] - samples[0]['t'] > 4.9 and set(samples[0]) == {'t', 'throttle', 'brake'}
            assert all(0 <= s['throttle'] <= 1 and s['brake'] == .2 for s in samples)
        finally:
            service.close()


def t_without_the_shared_engine_the_trace_is_empty():
    with live.Store(lambda: True) as store:
        service = api.Service(store)
        try:
            assert service.request('trace', {}, None)['samples'] == [], 'no engine, no samples'
            assert service.snapshot()['dash'] is None, 'no engine, no live values'
        finally:
            service.close()


def t_a_replay_start_clears_the_trace():
    store, telemetry = _stores()
    with store:
        _drive(telemetry, 1)
        service = api.Service(store, telemetry=telemetry)
        try:
            assert service.request('trace', {}, None)['samples']
            telemetry.reset_analysis({'active': True})
            assert service.request('trace', {}, None)['samples'] == [], 'a replay starts without inputs'
        finally:
            service.close()


def t_trace_route_is_engineer_gated_and_validates_since():
    allowed = console_policy.decide({console_policy.RACE_ENGINEER}, ['race-engineer', 'trace'])
    assert allowed == console_policy.ALLOW
    assert console_policy.decide(set(), ['race-engineer', 'trace']) != console_policy.ALLOW
    assert 'trace' in api.ROUTES
    store, telemetry = _stores()
    with store:
        _drive(telemetry, 1)
        service = api.Service(store, telemetry=telemetry)
        try:
            full = service.request('trace', {}, None)
            assert full['samples'] and full['generation'] == store.generation and full['version'] == 1
            since = str(full['samples'][-3]['t'])
            assert len(service.request('trace', {'since': [since]}, None)['samples']) == 2
            for bad in ({'since': ['abc']}, {'since': ['1', '2']}, {'id': ['x']}):
                try:
                    service.request('trace', bad, None)
                except AccessError as exc:
                    assert exc.code == 'invalid_query'
                else:
                    raise AssertionError(f'{bad} must be rejected')
        finally:
            service.close()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
