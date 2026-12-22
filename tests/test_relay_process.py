#!/usr/bin/env python3
"""Checks for the relay's own record and the relay start lock.
Run: python3 tests/test_relay_process.py"""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "src", "scripts")
sys.path.insert(0, SCRIPTS)
import relay_process as rp

STARTS = {10: "a", 20: "b"}.get


def _record(d, **over):
    doc = dict({"pid": 20, "started": "b", "launcher": 10, "launcher_started": "a",
                "port": 8088, "runtime": os.path.join(d, "demo"), "mode": "live"}, **over)
    with open(rp.record_path(d, 8088), "w", encoding="utf-8") as fh:
        json.dump(doc, fh)


def t_the_bound_relay_records_itself():
    with tempfile.TemporaryDirectory() as d:
        wrote = rp.write_record(d, 8088, os.path.join(d, "demo"), frozen=False)
        assert wrote
        o = rp.owner(d, 8088)
        assert (o.pid, o.tracked, o.mode) == (os.getpid(), os.getpid(), "live"), vars(o)
        assert o.runtime == os.path.abspath(os.path.join(d, "demo"))
        assert os.listdir(d) == [os.path.basename(rp.record_path(d, 8088))], "no temporary file stays"


def t_the_first_relay_of_an_install_records_itself():
    with tempfile.TemporaryDirectory() as d:
        base = os.path.join(d, "runtime")
        assert rp.write_record(base, 8088, os.path.join(base, "demo"), frozen=False), \
            "a fresh install has no runtime folder yet"
        assert rp.owner(base, 8088).pid == os.getpid()


def t_a_frozen_relay_is_tracked_by_its_launcher():
    with tempfile.TemporaryDirectory() as d:
        rp.write_record(d, 8088, d, frozen=True, identity=lambda pid: "relay")
        o = rp.owner(d, 8088)
        assert o.tracked == os.getppid() and o.pids == {os.getpid(), os.getppid()}, vars(o)
        rp.write_record(d, 8088, d, frozen=True, identity=lambda pid: "other")
        o = rp.owner(d, 8088)
        assert o.pids == {os.getpid()}, "the parent that adopted an orphan is never the relay"


def t_each_control_port_has_its_own_record():
    with tempfile.TemporaryDirectory() as d:
        rp.write_record(d, 8088, os.path.join(d, "live"), frozen=False)
        rp.write_record(d, 9100, os.path.join(d, "sim"), frozen=False)
        assert rp.owner(d, 8088).runtime.endswith("live") and rp.owner(d, 9100).runtime.endswith("sim")


def t_a_record_of_a_dead_or_reused_pid_names_nobody():
    with tempfile.TemporaryDirectory() as d:
        assert rp.owner(d, 8088, started=STARTS) is None, "no record"
        _record(d)
        assert rp.owner(d, 8088, started=STARTS).tracked == 10
        assert rp.owner(d, 9000, started=STARTS) is None, "another control port"
        _record(d, started="older")
        assert rp.owner(d, 8088, started=STARTS) is None, "the PID was reused"
        _record(d, pid=30)
        assert rp.owner(d, 8088, started=STARTS) is None, "the process is gone"
        _record(d, started=None)
        assert rp.owner(d, 8088, started=STARTS) is None, "no marker proves nothing"
        _record(d, launcher_started="older")
        assert rp.owner(d, 8088, started=STARTS).tracked == 20, "a reused launcher PID is not tracked"


def t_a_broken_record_names_nobody():
    with tempfile.TemporaryDirectory() as d:
        for text in ("", "[]", "{", '{"pid": true, "port": 8088, "started": "x"}'):
            with open(rp.record_path(d, 8088), "w", encoding="utf-8") as fh:
                fh.write(text)
            assert rp.owner(d, 8088, started=lambda pid: "x") is None, text


HOLDER = ("import sys, time; sys.path.insert(0, sys.argv[1]); import relay_process as rp; "
          "l = rp.StartLock(sys.argv[2]); print(l.acquire(), flush=True); time.sleep(60)")


def t_the_start_lock_excludes_another_process_until_it_dies():
    with tempfile.TemporaryDirectory() as d:
        proc = subprocess.Popen([sys.executable, "-c", HOLDER, SCRIPTS, d], stdout=subprocess.PIPE)
        lock, told = rp.StartLock(d), []
        try:
            assert proc.stdout.readline().strip() == b"True"
            got = lock.acquire()
            assert got is False, "held by the other process"
            got = lock.acquire(wait=0.5, on_wait=lambda: told.append(1))
            assert got is False and told == [1], f"refused, the wait announced once: {told}"
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()
        got = lock.acquire(wait=5)
        assert got, "a killed holder leaves no lock behind"
        lock.release()
        again = rp.StartLock(d)
        got = again.acquire()
        assert got, "released"
        again.release()


def t_a_file_system_without_locks_does_not_block_a_start():
    with tempfile.TemporaryDirectory() as d:
        blocker = os.path.join(d, "file")
        with open(blocker, "w", encoding="utf-8"):
            pass
        lock = rp.StartLock(os.path.join(blocker, "runtime"))   # not a directory
        got = lock.acquire()
        assert got and lock.unsupported and lock.fd is None, vars(lock)


def t_a_detached_child_does_not_keep_the_lock():
    with tempfile.TemporaryDirectory() as d:
        lock = rp.StartLock(d)
        got = lock.acquire()
        assert got
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            time.sleep(0.2)
            lock.release()
            other = rp.StartLock(d)
            got = other.acquire()
            assert got, "the spawned relay must not inherit the start lock"
            other.release()
        finally:
            child.kill()
            child.wait()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
