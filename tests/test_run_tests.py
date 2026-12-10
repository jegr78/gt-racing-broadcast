#!/usr/bin/env python3
"""Checks for tools/run-tests.py. Run: python3 tests/test_run_tests.py"""
import importlib.util, os, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location(
    "run_tests", os.path.join(ROOT, "tools", "run-tests.py"))
rt = importlib.util.module_from_spec(spec); spec.loader.exec_module(rt)


def _write(directory, name, body):
    path = os.path.join(directory, name)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(body)
    return path


def t_default_timeout_is_ten_minutes():
    assert rt.FILE_TIMEOUT_SECONDS == 600, rt.FILE_TIMEOUT_SECONDS


def t_hanging_file_fails_and_is_named():
    with tempfile.TemporaryDirectory() as d:
        ok = _write(d, "test_ok.py", "pass\n")
        slow = _write(d, "test_slow.py", "import time\ntime.sleep(60)\n")
        try:
            rt.main([ok, slow], timeout=5)
        except SystemExit as exc:
            message = str(exc.code)
        else:
            raise AssertionError("a file over the timeout must fail the run")
    assert "test_slow.py" in message and "timed out" in message, message
    assert "test_ok.py" not in message, message


def t_failing_file_is_named():
    with tempfile.TemporaryDirectory() as d:
        bad = _write(d, "test_bad.py", "raise SystemExit(1)\n")
        try:
            rt.main([bad], timeout=30)
        except SystemExit as exc:
            message = str(exc.code)
        else:
            raise AssertionError("a failing file must fail the run")
    assert "test_bad.py" in message, message


def t_leaked_temp_dirs_are_removed_after_the_run():
    with tempfile.TemporaryDirectory() as d:
        report = os.path.join(d, "child-tmp.txt")
        leak = _write(d, "test_leak.py",
                      "import os, tempfile\n"
                      "p = tempfile.mkdtemp()\n"
                      "open(os.path.join(p, 'f'), 'w').close()\n"
                      f"open({report!r}, 'w').write(tempfile.gettempdir())\n")
        rt.main([leak], timeout=30)
        with open(report, encoding="utf-8") as fh:
            child_tmp = fh.read()
    assert os.path.realpath(child_tmp) != os.path.realpath(tempfile.gettempdir()), \
        "each run must hand its test files a private temp dir"
    assert not os.path.exists(child_tmp), f"the run's temp dir must be gone after it: {child_tmp}"


def t_temp_dir_is_removed_after_a_failing_run():
    with tempfile.TemporaryDirectory() as d:
        report = os.path.join(d, "child-tmp.txt")
        bad = _write(d, "test_bad.py",
                     "import tempfile\n"
                     f"open({report!r}, 'w').write(tempfile.gettempdir())\n"
                     "raise SystemExit(1)\n")
        try:
            rt.main([bad], timeout=30)
        except SystemExit:
            pass  # the failure itself is checked in t_failing_file_is_named
        with open(report, encoding="utf-8") as fh:
            child_tmp = fh.read()
    assert not os.path.exists(child_tmp), f"a failing run must not leave its temp dir: {child_tmp}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
