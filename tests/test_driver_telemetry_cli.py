#!/usr/bin/env python3
"""The driver telemetry switch in the CLI (#1572): event stop, `event telemetry` and the
invite and timing link it creates or ends.
Run: python3 tests/test_driver_telemetry_cli.py"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
spec = importlib.util.spec_from_file_location("racecast", os.path.join(ROOT, "src", "racecast.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
import driver_invite  # noqa: E402
import driver_telemetry as dt  # noqa: E402
import timing_link  # noqa: E402


class _Rc:
    def __init__(self, profile_dir):
        self.profile_dir = profile_dir


def _league(value):
    d = tempfile.mkdtemp(prefix="dtc-")
    with open(os.path.join(d, "profile.env"), "w", encoding="utf-8") as fh:
        fh.write(f"NAME=League\nDRIVER_TELEMETRY={value}\n")
    runtime = os.path.join(d, "runtime")
    os.makedirs(runtime)
    return _Rc(d), runtime


def _stop(rc, runtime):
    reviews = []
    saved = (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir, m._relay_is_alive,
             m._nudge_relay_timing_host, m._wait_timing_host_end, m._discord_autoleave, m._driver_invite_path,
             m._relay_schedule_mode, m._runtime_dir, m._active_config, m._event_stop_review, m._build_report_file)
    try:
        m._runtime_dir = lambda: runtime
        m._active_config = lambda: rc
        m._driver_invite_path = lambda: os.path.join(runtime, "driver-invite.json")
        m._relay_schedule_mode = lambda: "race"
        m._nudge_relay_timing_host = m._wait_timing_host_end = m._discord_autoleave = lambda: None
        m.relay_stop = m.companion_stop = m.streams_stop = lambda a: None
        m._streams_static_dir = lambda: "/nonexistent-streams-dir"
        m._relay_is_alive = lambda: True
        m._event_stop_review = lambda: reviews.append(dt.event_choice(runtime) is None or "kept")
        m._build_report_file = lambda: {"summary": "report"}
        with contextlib.redirect_stdout(io.StringIO()):
            m.event_stop([])
    finally:
        (m.relay_stop, m.companion_stop, m.streams_stop, m._streams_static_dir, m._relay_is_alive,
         m._nudge_relay_timing_host, m._wait_timing_host_end, m._discord_autoleave, m._driver_invite_path,
         m._relay_schedule_mode, m._runtime_dir, m._active_config, m._event_stop_review, m._build_report_file) = saved
    return reviews


def t_event_stop_writes_a_race_review_in_every_mode_and_drops_the_events_choice():
    rc, runtime = _league("on")
    assert _stop(rc, runtime) == [True], "a telemetry event gets its race review"
    rc, runtime = _league("off")
    dt.set_event(runtime, True)
    assert _stop(rc, runtime) == ["kept"], "the relay keeps recording until the review flushed its laps"
    rc, runtime = _league("off")
    assert _stop(rc, runtime) == [True], "an event without driver data gets its review too"
    rc, runtime = _league("off")
    dt.set_event(runtime, True)
    _stop(rc, runtime)
    assert dt.event_choice(runtime) is None, "the next event starts on the league's value"


def t_event_telemetry_sets_the_event_and_the_league_value():
    rc, runtime = _league("off")
    d = m.driver_telemetry_data(rc=rc, runtime=runtime, alive=False)
    assert (d["ok"], d["on"], d["league"], d["event"]) == (True, False, False, None), d
    d = m.driver_telemetry_data("on", rc=rc, runtime=runtime, alive=False)
    assert (d["on"], d["league"], d["event"]) == (True, False, True), f"this event runs with it: {d}"
    d = m.driver_telemetry_data("league", rc=rc, runtime=runtime, alive=False)
    assert (d["on"], d["event"]) == (False, None), f"league goes back to the league's value: {d}"
    d = m.driver_telemetry_data(league=True, rc=rc, runtime=runtime, alive=False)
    assert (d["on"], d["league"]) == (True, True), d
    with open(os.path.join(rc.profile_dir, "profile.env"), encoding="utf-8") as fh:
        text = fh.read()
    assert "DRIVER_TELEMETRY=on" in text and "NAME=League" in text, f"profile.env keeps its other keys: {text}"
    for bad in ({"choice": "maybe"}, {"league": "yes"}):
        d = m.driver_telemetry_data(rc=rc, runtime=runtime, alive=False, **bad)
        assert d["ok"] is False and d["error"], f"{bad} is refused: {d}"


def t_an_event_without_telemetry_keeps_its_invite_as_the_event_marker():
    rc, runtime = _league("off")
    invite, timing = os.path.join(runtime, "driver-invite.json"), timing_link.path_in(runtime)
    m._start_driver_invite(True, path=invite, links=False)
    assert driver_invite.current(invite) and timing_link.current(timing) is None, \
        "the invite marks the running event for a restart; no public timing link"
    first = driver_invite.current(invite)["id"]
    m.driver_telemetry_data("on", rc=rc, runtime=runtime, alive=True)
    assert driver_invite.current(invite)["id"] == first and timing_link.current(timing), \
        "turned on mid-event, the viewers get a timing link and the invite stays"
    m.driver_telemetry_data("off", rc=rc, runtime=runtime, alive=True)
    assert driver_invite.current(invite) and timing_link.current(timing), \
        "turned off, the relay refuses both routes; the event stays recognisable"


def t_turned_on_between_events_makes_no_link():
    rc, runtime = _league("off")
    m.driver_telemetry_data("on", rc=rc, runtime=runtime, alive=False)
    assert timing_link.current(timing_link.path_in(runtime)) is None, "without a running event no link is made"


def t_turned_on_beside_a_relay_without_an_event_starts_no_event():
    for change in ({"choice": "on"}, {"league": True}):
        rc, runtime = _league("off")
        d = m.driver_telemetry_data(rc=rc, runtime=runtime, alive=True, **change)
        assert d["on"] is True, d
        assert driver_invite.current(os.path.join(runtime, "driver-invite.json")) is None, \
            f"{change}: the invite marks a running event, only event start and takeover create it"
        assert timing_link.current(timing_link.path_in(runtime)) is None, f"{change}: no event, no timing link"
        assert not os.path.exists(os.path.join(runtime, "session.json")), f"{change}: nothing was taken over"


def t_a_bad_flag_value_stops_event_start():
    for argv in (["--driver-telemetry", "maybe"], ["--driver-telemetry=1"]):
        try:
            m._driver_telemetry_flag(argv)
        except SystemExit as exc:
            assert "on or off" in str(exc.code), exc.code
        else:
            raise AssertionError(f"{argv} must be refused")
    assert m._driver_telemetry_flag(["--qualifying"]) is None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
