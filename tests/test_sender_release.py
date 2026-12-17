#!/usr/bin/env python3
"""The release version stamped into a copy of the driver sender (#1600).
Run: python3 tests/test_sender_release.py"""
import importlib.util, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import sender_release as sr  # noqa: E402

SENDER = os.path.join(ROOT, "src", "relay", "racecast-sender.py")


def _source():
    with open(SENDER, encoding="utf-8") as fh:
        return fh.read()


def t_a_checkout_sender_is_a_dev_build():
    assert sr.release_of(_source()) == "dev", "the source tree carries no release"


def t_the_stamp_sets_the_release_without_its_v():
    for given, want in (("v2.0.0", "2.0.0"), ("2.0.0", "2.0.0"), (" v2.1.3\n", "2.1.3"),
                        ("2.0.0-preview.main.96803fd", "2.0.0-preview.main.96803fd"), ("dev", "dev")):
        text = sr.stamp(_source(), given)
        assert sr.release_of(text) == want, (given, sr.release_of(text))
        assert len(text.splitlines()) == len(_source().splitlines()), "only the one line changes"


def t_the_stamp_never_breaks_the_line():
    for bad in ("", "   ", "v", "-x"):
        try:
            sr.stamp(_source(), bad)
        except ValueError:
            continue
        raise AssertionError("stamped %r" % bad)
    for given, want in (('2.0"; import os', "2.0---import-os"), ("2.0\\n0", "2.0-n0"),
                        ("2.0.0-preview.fix_x.ab12cd3", "2.0.0-preview.fix_x.ab12cd3"), ("x" * 200, "x" * 128)):
        text = sr.stamp(_source(), given)
        assert sr.release_of(text) == want, (given, sr.release_of(text))
        compile(text, "racecast-sender.py", "exec")


def t_the_stamp_needs_exactly_one_release_line():
    for text in ("print(1)\n", 'RELEASE = "dev"\nRELEASE = "dev"\n'):
        try:
            sr.stamp(text, "2.0.0")
        except ValueError:
            continue
        raise AssertionError("stamped a text without exactly one release line")


def t_a_relay_names_its_release_the_same_way():
    assert sr.normalize("v2.0.0") == "2.0.0" and sr.normalize("dev") == "dev"
    assert sr.normalize('2"') == "2-" and sr.normalize(None) is None and sr.normalize("") is None


def t_the_stamped_sender_reports_its_release():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "racecast-sender.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(sr.stamp(_source(), "v2.0.0"))
        out = subprocess.run([sys.executable, path, "--version"], capture_output=True, text=True,
                             errors="replace", timeout=60)
    assert out.returncode == 0 and out.stdout.strip() == "racecast-sender 2.0.0", (out.returncode, out.stdout,
                                                                                    out.stderr)


def t_the_binary_build_freezes_a_stamped_copy():
    spec = importlib.util.spec_from_file_location("build_binary", os.path.join(ROOT, "tools", "build-binary.py"))
    bb = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bb)
    with tempfile.TemporaryDirectory() as d:
        path = bb.stamped_sender(d, "v2.0.0")
        assert os.path.basename(path) == "racecast-sender.py", "PyInstaller names the program after the file"
        with open(path, encoding="utf-8") as fh:
            assert sr.release_of(fh.read()) == "2.0.0"


def t_the_release_tool_writes_a_stamped_copy():
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "racecast-sender.py")
        done = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "stamp-sender.py"),
                               "--version", "v2.0.0", "--out", out], capture_output=True, text=True,
                              errors="replace", timeout=60)
        assert done.returncode == 0, done.stderr
        with open(out, encoding="utf-8") as fh:
            assert sr.release_of(fh.read()) == "2.0.0"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
