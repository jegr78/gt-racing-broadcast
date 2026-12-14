#!/usr/bin/env python3
"""The league's Safety Car setting (#1579): what Race Control's Safety Car puts on air.
Run: python3 tests/test_safety_car.py"""
import os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import safety_car  # noqa: E402


def _env(text):
    path = os.path.join(tempfile.mkdtemp(), "profile.env")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def t_the_league_picks_graphic_chip_both_or_nothing_and_the_chip_is_the_default():
    for text, want in (("", "chip"), ("SAFETY_CAR_ON_AIR=\n", "chip"), ("SAFETY_CAR_ON_AIR=graphic\n", "graphic"),
                       ("SAFETY_CAR_ON_AIR = Both\n", "both"), ("SAFETY_CAR_ON_AIR=off\n", "off"),
                       ("SAFETY_CAR_ON_AIR=\"chip\"\n", "chip"), ("SAFETY_CAR_ON_AIR=banner\n", "chip"),
                       ("# SAFETY_CAR_ON_AIR=graphic\n", "chip")):
        assert safety_car.on_air(_env(text)) == want, f"{text!r} -> {safety_car.on_air(_env(text))}"
    assert safety_car.on_air(os.path.join(tempfile.mkdtemp(), "missing.env")) == "chip", \
        "an unreadable profile keeps the default"
    assert safety_car.on_air("") == "chip"


def t_each_setting_names_the_parts_it_shows():
    assert safety_car.parts("graphic") == ("graphic",)
    assert safety_car.parts("chip") == ("chip",)
    assert safety_car.parts("both") == ("graphic", "chip")
    assert safety_car.parts("off") == ()


def t_the_chip_uses_the_leagues_own_spelling_from_its_vocabulary():
    assert safety_car.chip_value(["Green Flag", "Safety Car", "Red Flag"]) == "Safety Car"
    assert safety_car.chip_value(["SC", "Green"]) == "SC"
    assert safety_car.chip_value(["Green Flag", "Virtual Safety Car"]) is None, \
        "a Virtual Safety Car is not the Safety Car"
    assert safety_car.chip_value([]) is None and safety_car.chip_value(None) is None



class _Rc:
    def __init__(self, profile_dir):
        self.profile_dir = profile_dir


def _racecast():
    import importlib.util
    spec = importlib.util.spec_from_file_location("racecast", os.path.join(ROOT, "src", "racecast.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def t_the_cli_shows_and_writes_what_the_league_puts_on_air():
    rcmod = _racecast()
    d = tempfile.mkdtemp()
    env = os.path.join(d, "profile.env")
    with open(env, "w", encoding="utf-8") as fh:
        fh.write("NAME=League\n")
    assert rcmod.safety_car_data(rc=_Rc(d)) == {"ok": True, "on_air": "chip"}, "unset reads as the default"
    assert rcmod.safety_car_data("graphic", rc=_Rc(d)) == {"ok": True, "on_air": "graphic"}
    assert "SAFETY_CAR_ON_AIR=graphic" in open(env, encoding="utf-8").read()
    assert "NAME=League" in open(env, encoding="utf-8").read(), "the other keys stay"
    assert rcmod.safety_car_data("flash", rc=_Rc(d)) == {"ok": False, "error": "choose graphic, chip, both or off"}
    assert safety_car.on_air(env) == "graphic", "a refused choice writes nothing"
    assert rcmod.safety_car_data(rc=_Rc(None))["ok"] is False
    assert rcmod.route(["event", "safety-car", "both"])["verb"] == "safety-car"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
