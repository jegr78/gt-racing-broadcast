#!/usr/bin/env python3
"""The driver telemetry switch (#1572): the league's DRIVER_TELEMETRY in profile.env,
overridden for one event by the event's own choice.
Run: python3 tests/test_driver_telemetry_switch.py"""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import driver_telemetry as dt  # noqa: E402


def _dirs(profile_text=None):
    base = tempfile.mkdtemp(prefix="dt-")
    env = os.path.join(base, "profile.env")
    if profile_text is not None:
        with open(env, "w", encoding="utf-8") as fh:
            fh.write(profile_text)
    runtime = os.path.join(base, "runtime")
    os.makedirs(runtime)
    return env, runtime


def t_a_league_without_the_key_runs_without_driver_telemetry():
    for text in (None, "NAME=League\n", "DRIVER_TELEMETRY=\n", "DRIVER_TELEMETRY=maybe\n"):
        env, runtime = _dirs(text)
        assert dt.league_on(env) is False, f"{text!r} leaves the league off"
        assert dt.effective(env, runtime) is False, f"{text!r}: the event runs the 1.x way"


def t_a_league_turns_it_on_in_profile_env():
    for value in ("1", "on", "true", "yes", "ON", " On "):
        env, runtime = _dirs(f"DRIVER_TELEMETRY={value}\n")
        assert dt.league_on(env) is True, f"{value!r} turns it on"
        assert dt.effective(env, runtime) is True
    env, _ = _dirs("DRIVER_TELEMETRY=off\n")
    assert dt.league_on(env) is False, "off is off"


def t_a_doubled_key_reads_like_the_rest_of_the_profile():
    import config
    text = "DRIVER_TELEMETRY=on\nNAME=X\nDRIVER_TELEMETRY=off\n"
    env, _ = _dirs(text)
    assert config.parse_env_text(text)["DRIVER_TELEMETRY"] == "off"
    assert dt.league_on(env) is False, "the last line counts"


def t_an_event_choice_overrides_the_league_until_it_is_cleared():
    env, runtime = _dirs("DRIVER_TELEMETRY=on\n")
    dt.set_event(runtime, False)
    assert dt.event_choice(runtime) is False and dt.effective(env, runtime) is False, \
        "the event runs without telemetry although the league has it on"
    dt.clear_event(runtime)
    assert dt.event_choice(runtime) is None and dt.effective(env, runtime) is True, "then the league value counts again"
    env, runtime = _dirs("")
    dt.set_event(runtime, True)
    assert dt.effective(env, runtime) is True, "a test event turns it on for a league that has it off"
    dt.clear_event(runtime)
    dt.clear_event(runtime)   # nothing to clear is fine


def t_a_broken_event_file_counts_as_no_choice():
    env, runtime = _dirs("DRIVER_TELEMETRY=on\n")
    for text in ("{", "[]", '{"on": "yes"}', "null"):
        with open(os.path.join(runtime, dt.EVENT_FILE), "w", encoding="utf-8") as fh:
            fh.write(text)
        assert dt.event_choice(runtime) is None, f"{text!r} is no choice"
        assert dt.effective(env, runtime) is True, f"{text!r}: the league value counts"


def t_the_switch_reads_a_change_of_either_file():
    env, runtime = _dirs("DRIVER_TELEMETRY=off\n")
    now = [100.0]
    sw = dt.Switch(env, runtime, clock=lambda: now[0])
    assert sw() is False
    with open(env, "w", encoding="utf-8") as fh:
        fh.write("DRIVER_TELEMETRY=on\n")
    now[0] += dt.Switch.TTL_S + 0.1
    assert sw() is True, "a profile change reaches a running relay"
    dt.set_event(runtime, False)
    now[0] += dt.Switch.TTL_S + 0.1
    assert sw() is False, "and so does the event's choice"
    assert dt.Switch(None, None)() is False, "without a profile it is off"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
