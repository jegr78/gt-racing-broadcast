#!/usr/bin/env python3
"""The relay with the driver telemetry switch off (#1572): the driver and timing routes
answer for nobody, the race service's data controls and the on-air takes are refused,
the 1.x Race Control controls still work.
Run: python3 tests/test_driver_telemetry_off.py"""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import driver_invite  # noqa: E402
import timing_link  # noqa: E402
import test_driver_routes as dr  # noqa: E402

OFF = "driver telemetry is off for this event"


def _server(on, **extra):
    d = tempfile.mkdtemp()
    link_path = os.path.join(d, "timing-link.json")
    invite_path = os.path.join(d, "driver-invite.json")
    srv, port, _path, _hub = dr._serve(solo=False, timing_link_path=link_path, invite_path=invite_path,
                                       timing_page_path=os.path.join(ROOT, "src", "console", "timing.html"), **extra)
    srv.relay.driver_telemetry = lambda: on
    return srv, port, driver_invite.create(invite_path)["id"], timing_link.create(link_path)["id"]


def _post(port, path, body):
    return dr._req(port, path, json.dumps(body).encode(), {"Content-Type": "application/json"}, "POST")


def t_with_the_switch_off_the_driver_and_timing_links_reach_nothing():
    srv, port, invite, link = _server(False)
    try:
        for path in (f"/console/drive?i={invite}", f"/console/drive/data?i={invite}", "/console/drive/status"):
            st, text, _h = dr._req(port, path)
            assert st == 503 and OFF in text, f"{path} waits until the switch is on again: {st} {text[:120]}"
        st, text, _h = dr._req(port, "/console/drive/ingest", b"x", {"X-Driver-Code": "c"}, "POST")
        assert st == 503 and OFF in text, (st, text[:120])
        st, text, _h = dr._req(port, "/console/drive/reregister", b'{"segment": "SP"}',
                               {"X-Driver-Code": "c", "Content-Type": "application/json"}, "POST")
        assert st == 503 and OFF in text, f"the sign-up for the next segment waits like the rest: {st} {text[:120]}"
        for path in (f"/console/timing?l={link}", f"/console/timing/data?l={link}"):
            st, text, _h = dr._req(port, path)
            assert st == 404 and OFF in text, f"{path}: no public timing: {st} {text[:120]}"
    finally:
        srv.shutdown()


def t_with_the_switch_on_the_same_links_work():
    srv, port, invite, link = _server(True)
    try:
        assert dr._req(port, f"/console/drive?i={invite}")[0] == 200, "the invite page"
        assert dr._req(port, f"/console/timing/data?l={link}")[0] == 200, "the public timing data"
    finally:
        srv.shutdown()


def t_with_the_switch_off_race_control_keeps_the_hud_message_and_loses_race_start():
    hud = dr._MsgHud()
    srv, port, _invite, _link = _server(False, hud_source=hud, setup_ctl=dr._MsgCtl(hud))
    rc = dr.g._tok("dave")
    limit, dr.g.m.HUD_MESSAGE_MIN_S = dr.g.m.HUD_MESSAGE_MIN_S, 0.0
    try:
        st, text, _h = _post(port, "/drivers/race/start", {})
        assert st == 409 and OFF in text, f"Race start needs telemetry to start the timer: {st} {text[:120]}"
        for action, body in (("compound", {"entry": dr.ENTRIES[0], "code": "RS"}), ("settings", {"visible": True})):
            st, text, _h = _post(port, f"/drivers/race/{action}", body)
            assert st == 409 and OFF in text, f"{action} is driver data: {st} {text[:120]}"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/formation-lap?t={rc}", {})
        assert st == 200 and hud.msg == "Formation Lap", f"the desk's shortcut stays: {st} {text[:160]}"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/hud-message?t={rc}", {"text": ""})
        assert st == 200 and hud.msg == "", f"and Race Control clears it by hand: {st} {text[:160]}"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/final-lap?t={rc}", {})
        assert st == 200 and hud.msg == "Final Lap", f"Final lap sets the HUD text: {st} {text[:160]}"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/safety-car?t={rc}", {"on": True})
        assert st == 200 and json.loads(text)["race"]["safety_car"]["by"] == "race_control:dave", \
            f"the Safety Car stays too: {st} {text[:160]}"
        race = json.loads(dr._req(port, "/drivers/race")[1])
        assert race.get("driver_telemetry") is False, f"the desk reads the switch from its race poll: {sorted(race)[:12]}"
    finally:
        dr.g.m.HUD_MESSAGE_MIN_S = limit
        srv.shutdown()


def t_with_the_switch_off_nothing_driver_made_goes_on_air():
    srv, port, _invite, _link = _server(False)
    try:
        srv.race_svc.set_settings({"visible": True})
        srv.race_svc.tick()
        st, text, _h = dr._req(port, "/drivers/dashboard")
        assert st == 200 and json.loads(text).get("visible") is False, f"the tower stays hidden: {text[:160]}"
        for path in ("/obs/live-timing", "/obs/quali-result"):
            st, text, _h = _post(port, path, {"on": True})
            assert st == 409 and OFF in text, f"{path} shows no driver table: {st} {text[:120]}"
            st, text, _h = _post(port, path, {"toggle": True, "from": False})
            assert st == 409 and OFF in text, f"{path} toggled on is refused too: {st} {text[:120]}"
        live = json.loads(dr._req(port, "/drivers/dashboard/live")[1])
        assert live.get("driver_telemetry") is False, "the cockpit drops its Timing area on this flag"
        status = json.loads(dr._req(port, "/status")[1])
        assert status.get("driver_telemetry") is False, f"the desks read the switch from /status: {status.keys()}"
    finally:
        srv.shutdown()


def t_a_solo_relay_reports_the_switch_too():
    srv, port, _path, _hub = dr._serve(solo=True)
    srv.relay.driver_telemetry = lambda: False
    try:
        status = json.loads(dr._req(port, "/status")[1])
        assert status.get("solo") is True and status.get("driver_telemetry") is False, \
            f"the Director hides LIVE TIMING on a solo relay as well: {sorted(status)}"
    finally:
        srv.shutdown()


def t_with_the_switch_on_the_tower_and_status_follow_the_settings():
    srv, port, _invite, _link = _server(True)
    try:
        srv.race_svc.set_settings({"visible": True})
        srv.race_svc.tick()
        assert json.loads(dr._req(port, "/drivers/dashboard")[1]).get("visible") is True
        assert json.loads(dr._req(port, "/status")[1]).get("driver_telemetry") is True
    finally:
        srv.shutdown()


def t_with_the_switch_off_the_timing_host_gets_no_settings():
    m = dr.g.m
    got = []

    class _Pub:
        def __init__(self, settings, **_k):
            got.append(settings)

        def run(self, stop):
            pass
    env = os.path.join(tempfile.mkdtemp(), "profile.env")
    with open(env, "w", encoding="utf-8") as fh:
        fh.write("TIMING_HOST_URL=https://timing.example.test\nTIMING_HOST_PUBLISH_KEY=k\n")
    on = [False]
    real, m.timing_publish.Publisher = m.timing_publish.Publisher, _Pub
    real_env, m._timing_host_env_file = m._timing_host_env_file, lambda: env
    try:
        m._start_timing_publisher(dr.threading.Event(), dr.threading.Event(), enabled=lambda: on[0],
                                  link_fn=lambda: None)
    finally:
        m.timing_publish.Publisher, m._timing_host_env_file = real, real_env
    assert got[0]() is None, "the host stays idle while the event runs without driver telemetry"
    on[0] = True
    assert got[0]() is not None, "and connects once it runs with it"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
