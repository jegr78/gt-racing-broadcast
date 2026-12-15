#!/usr/bin/env python3
"""The league's flag signal setting (#1579): what Race Control's flags put on air.
Run: python3 tests/test_flag_signal.py"""
import csv, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import flag_signal as fs  # noqa: E402


def _env(text):
    path = os.path.join(tempfile.mkdtemp(), "profile.env")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def t_the_league_picks_graphic_chip_both_or_nothing_and_the_chip_is_the_default():
    for text, want in (("", "chip"), ("FLAG_ON_AIR=\n", "chip"), ("FLAG_ON_AIR=graphic\n", "graphic"),
                       ("FLAG_ON_AIR = Both\n", "both"), ("FLAG_ON_AIR=off\n", "off"),
                       ("FLAG_ON_AIR=\"chip\"\n", "chip"), ("FLAG_ON_AIR=banner\n", "chip"),
                       ("# FLAG_ON_AIR=graphic\n", "chip")):
        assert fs.on_air(_env(text)) == want, f"{text!r} -> {fs.on_air(_env(text))}"
    assert fs.on_air(os.path.join(tempfile.mkdtemp(), "missing.env")) == "chip", \
        "an unreadable profile keeps the default"
    assert fs.on_air("") == "chip"


def t_each_setting_names_the_parts_it_shows():
    assert fs.parts("graphic") == ("graphic",)
    assert fs.parts("chip") == ("chip",)
    assert fs.parts("both") == ("graphic", "chip")
    assert fs.parts("off") == ()


def t_the_chip_uses_the_leagues_own_spelling_from_its_vocabulary():
    vocab = ["Green Flag", "Yellow Flag", "Safety Car", "Full Course Yellow", "Red Flag", "Chequered Flag"]
    assert fs.chip_value(vocab, "safety-car") == "Safety Car"
    assert fs.chip_value(vocab, "red") == "Red Flag"
    assert fs.chip_value(vocab, "green") == "Green Flag"
    assert fs.chip_value(vocab, "checkered") == "Chequered Flag"
    assert fs.chip_value(vocab, "virtual-safety-car") is None, "no VSC word, no chip"
    assert fs.chip_value(["SC", "VSC", "Green"], "virtual-safety-car") == "VSC"
    assert fs.chip_value(["Virtual Safety Car"], "safety-car") is None, "a Virtual Safety Car is not the Safety Car"
    assert fs.chip_value([], "red") is None and fs.chip_value(None, "red") is None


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
    assert rcmod.flag_signals_data(rc=_Rc(d)) == {"ok": True, "on_air": "chip"}, "unset reads as the default"
    assert rcmod.flag_signals_data("graphic", rc=_Rc(d)) == {"ok": True, "on_air": "graphic"}
    with open(env, encoding="utf-8") as fh:
        text = fh.read()
    assert "FLAG_ON_AIR=graphic" in text and "NAME=League" in text, f"the other keys stay: {text!r}"
    assert rcmod.flag_signals_data("flash", rc=_Rc(d)) == {"ok": False, "error": "choose graphic, chip, both or off"}
    assert fs.on_air(env) == "graphic", "a refused choice writes nothing"
    assert rcmod.flag_signals_data(rc=_Rc(None))["ok"] is False
    assert rcmod.route(["event", "flags", "both"])["verb"] == "flags"


def t_the_shipped_sheet_template_holds_every_word_the_desks_and_flag_signals_write():
    path = os.path.join(ROOT, "src", "docs", "sheet-template", "Configuration.csv")
    with open(path, encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    flags = [r["Flag"] for r in rows]
    lacking = [name for key, name in fs.NAMES.items() if fs.chip_value(flags, key) is None]
    assert not lacking, f"a league built from the template shows every flag signal: {lacking}"
    texts = {r["Race Control"] for r in rows}
    want = {"Red Flag - Race Suspended", "Driver Swaps", "Formation Lap", "Final Lap", "Chequered Flag"}
    assert want <= texts, f"the desks' fixed HUD messages are in the template: {want - texts}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
