"""Every test file runs its tests from a main block at its end; a test below that block never runs."""
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def t_no_test_stands_below_the_main_block():
    late = []
    for path in sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py"))):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        main = re.search(r"^if __name__ == .__main__.:", text, re.M)
        if main and re.search(r"^def t_", text[main.end():], re.M):
            late.append(os.path.basename(path))
    assert not late, "tests below the main block never run: %s" % late


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
