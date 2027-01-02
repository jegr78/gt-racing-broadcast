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


def t_the_parts_cover_every_file_once():
    files = [f"test_{n}.py" for n in range(7)]
    parts = [rt.part(files, f"{n}/3") for n in (1, 2, 3)]
    assert sorted(sum(parts, [])) == files, parts
    assert max(map(len, parts)) - min(map(len, parts)) <= 1, parts
    for bad in ("0/2", "3/2", "1", "a/b", "1/0"):
        try:
            rt.part(files, bad)
        except SystemExit:
            continue
        raise AssertionError(f"{bad} names no part")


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


def t_each_file_gets_its_own_temp_dir_and_it_is_removed():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "dirs.txt")
        probe = _write(d, "test_leak.py",
                       "import os, tempfile\n"
                       "left = tempfile.mkdtemp()\n"
                       "open(os.path.join(left, 'f'), 'w').close()\n"
                       f"open({log!r}, 'a').write(tempfile.gettempdir() + '\\n')\n")
        rt.main([probe, probe], timeout=30)
        with open(log, encoding="utf-8") as fh:
            used = fh.read().split()
    assert len(used) == 2 and used[0] != used[1], f"each file needs a temp dir of its own: {used}"
    assert all(os.path.dirname(u) == tempfile.gettempdir() for u in used), used
    assert not any(os.path.exists(u) for u in used), \
        f"a file's temp dir and what the file left in it are removed after it ran: {used}"


def t_a_timed_out_file_s_temp_dir_is_removed_too():
    with tempfile.TemporaryDirectory() as d:
        log = os.path.join(d, "dir.txt")
        slow = _write(d, "test_slow.py",
                      "import tempfile, time\n"
                      f"open({log!r}, 'w').write(tempfile.mkdtemp())\n"
                      "time.sleep(60)\n")
        try:
            rt.main([slow], timeout=5)
        except SystemExit as exc:
            assert "timed out" in str(exc.code), exc.code
        with open(log, encoding="utf-8") as fh:
            left = fh.read()
    assert left and not os.path.exists(os.path.dirname(left)), f"a timeout still cleans up: {left}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
