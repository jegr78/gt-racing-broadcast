#!/usr/bin/env python3
"""Stdlib checks for the Control Center job manager.
Run: python3 tests/test_ui_jobs.py"""
import io, os, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "ui"))
import ui_jobs


class FakeProc:
    """Minimal Popen stand-in: canned stdout, fixed exit code."""
    def __init__(self, out=b"line1\nline2\n", code=0):
        self.stdout = io.BytesIO(out)
        self._code = code
        self.returncode = None
    def wait(self):
        self.returncode = self._code
        return self._code
    def terminate(self):
        pass


class FakeLogger:
    """Captures (level, formatted-message) tuples, no disk IO."""
    def __init__(self):
        self.calls = []
    def _rec(self, level, msg, args):
        self.calls.append((level, msg % args if args else msg))
    def info(self, msg, *args):
        self._rec("INFO", msg, args)
    def warning(self, msg, *args):
        self._rec("WARNING", msg, args)


def _wait_done(jm, job_id, timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        snap = jm.snapshot(job_id)
        if snap and snap["exit_code"] is not None:
            return snap
        time.sleep(0.05)
    raise AssertionError("job did not finish in time")


def t_start_collects_lines_and_exit():
    jm = ui_jobs.JobManager(lambda a: ["ignored"], spawn=lambda argv: FakeProc())
    job_id, err = jm.start("echo", ["x"])
    assert err is None and job_id
    snap = _wait_done(jm, job_id)
    assert snap["op"] == "echo" and snap["exit_code"] == 0
    lines, nxt, code = jm.lines_since(job_id, 0)
    assert lines == ["line1", "line2"] and nxt == 2 and code == 0


def t_lines_since_resumes_at_index():
    jm = ui_jobs.JobManager(lambda a: ["ignored"], spawn=lambda argv: FakeProc())
    job_id, _ = jm.start("echo", [])
    _wait_done(jm, job_id)
    lines, nxt, _ = jm.lines_since(job_id, 1)
    assert lines == ["line2"] and nxt == 2
    lines, nxt, _ = jm.lines_since(job_id, 2)
    assert lines == [] and nxt == 2


def t_duplicate_op_refused_while_running():
    class NeverEnds(FakeProc):
        def __init__(self):
            super().__init__()
            self.stdout = io.BufferedReader(io.BytesIO(b""))  # immediate EOF...
        def wait(self):
            time.sleep(0.3)                                    # ...but slow exit
            self.returncode = 0
            return 0
    jm = ui_jobs.JobManager(lambda a: ["ignored"], spawn=lambda argv: NeverEnds())
    job_id, err = jm.start("slow", [])
    assert err is None
    _id2, err2 = jm.start("slow", [])
    assert _id2 == job_id and "already running" in err2, "a refused start names the running job"
    _wait_done(jm, job_id)
    job_id3, err3 = jm.start("slow", [])      # finished -> may run again
    assert err3 is None and job_id3 != job_id


def t_trim_keeps_since_semantics():
    out = b"".join(b"l%d\n" % i for i in range(10))
    jm = ui_jobs.JobManager(lambda a: ["ignored"],
                            spawn=lambda argv: FakeProc(out=out), max_lines=4)
    job_id, _ = jm.start("big", [])
    _wait_done(jm, job_id)
    lines, nxt, _ = jm.lines_since(job_id, 0)
    assert lines == ["l6", "l7", "l8", "l9"] and nxt == 10   # head trimmed, indices stable


def t_unknown_job_id():
    jm = ui_jobs.JobManager(lambda a: ["ignored"])
    assert jm.snapshot("nope") is None
    assert jm.lines_since("nope", 0) == (None, 0, None)


def t_real_subprocess_lifecycle():
    code = "print('hello'); import sys; sys.exit(3)"
    jm = ui_jobs.JobManager(lambda a: [sys.executable, "-c", code])
    job_id, err = jm.start("real", ["unused"])
    assert err is None
    snap = _wait_done(jm, job_id, timeout=15)
    assert snap["exit_code"] == 3
    lines, _, _ = jm.lines_since(job_id, 0)
    assert lines == ["hello"]


def t_cancel_running_job():
    code = "import time; print('started', flush=True); time.sleep(30)"
    jm = ui_jobs.JobManager(lambda a: [sys.executable, "-c", code])
    job_id, _ = jm.start("sleepy", [])
    deadline = time.time() + 10            # wait until the child is really up
    while time.time() < deadline:
        lines, _n, _c = jm.lines_since(job_id, 0)
        if lines:
            break
        time.sleep(0.05)
    assert jm.cancel(job_id) is True
    snap = _wait_done(jm, job_id, timeout=10)
    assert snap["exit_code"] is not None and snap["exit_code"] != 0
    assert snap["cancelled"] is True


def t_cancel_finished_and_unknown():
    jm = ui_jobs.JobManager(lambda a: ["ignored"], spawn=lambda argv: FakeProc())
    job_id, _ = jm.start("echo", [])
    _wait_done(jm, job_id)
    assert jm.cancel(job_id) is False      # already finished
    assert jm.cancel("nope") is None       # unknown id
    assert jm.snapshot(job_id)["cancelled"] is False


def t_logs_start_lines_and_exit():
    log = FakeLogger()
    jm = ui_jobs.JobManager(lambda a: ["racecast", "relay", "start"],
                            spawn=lambda argv: FakeProc(), logger=log)
    job_id, err = jm.start("relay-start", ["relay", "start"])
    assert err is None
    _wait_done(jm, job_id)
    msgs = [m for _lvl, m in log.calls]
    assert any(x.startswith("[relay-start] action started")
               and "racecast relay start" in x for x in msgs)
    assert "[relay-start] line1" in msgs
    assert "[relay-start] line2" in msgs
    assert ("INFO", "[relay-start] action finished, exit 0") in log.calls


def t_logs_nonzero_exit_is_warning():
    log = FakeLogger()
    jm = ui_jobs.JobManager(lambda a: ["x"],
                            spawn=lambda argv: FakeProc(code=3), logger=log)
    job_id, _ = jm.start("op", [])
    _wait_done(jm, job_id)
    assert ("WARNING", "[op] action finished, exit 3") in log.calls


def t_no_logger_is_silent():
    # Default logger=None must not crash and must keep the full output.
    jm = ui_jobs.JobManager(lambda a: ["x"], spawn=lambda argv: FakeProc())
    job_id, err = jm.start("op", [])
    assert err is None
    snap = _wait_done(jm, job_id)
    assert snap["exit_code"] == 0
    lines, _nxt, _code = jm.lines_since(job_id, 0)
    assert lines == ["line1", "line2"]


def t_a_callable_env_is_built_again_for_every_job():
    calls = []
    jm = ui_jobs.JobManager(lambda a: ["ignored"], env=lambda: calls.append(1) or {"K": str(len(calls))})
    assert jm._child_env() == {"K": "1"} and jm._child_env() == {"K": "2"}, \
        "a later settings edit must reach the next job"
    assert ui_jobs.JobManager(lambda a: ["x"], env={"K": "v"})._child_env() == {"K": "v"}
    assert ui_jobs.JobManager(lambda a: ["x"])._child_env() is None


class _Running(FakeProc):
    def __init__(self):
        super().__init__(out=b"")
        self.done = threading.Event()

    def wait(self):
        self.done.wait(10)
        return super().wait()


def t_one_relay_action_at_a_time_but_a_stop_always_runs():
    procs = []

    def spawn(argv):
        procs.append(_Running())
        return procs[-1]
    jm = ui_jobs.JobManager(argv_for=lambda a: a, spawn=spawn)
    try:
        first, err = jm.start("relay-start", ["--profile", "a", "relay", "start"])
        assert err is None
        for op in ("relay-restart", "kill-relay"):
            got, err = jm.start(op, ["--profile", "b", op])
            assert got == first and "relay-start is still running" in err, (op, err)
        assert len(procs) == 1, "a refused relay action starts nothing"
        _job, err = jm.start("relay-stop", ["relay", "stop"])
        assert err is None, "a stop aborts a start, so it is never refused"
        for op in ("graphics", "event-takeover"):
            _job, err = jm.start(op, [op])
            assert err is None, f"{op} is not held back: the CLI's start lock guards the relay"
        procs[0].done.set()
        _wait_done(jm, first)
        got, err = jm.start("relay-restart", ["relay", "restart"])
        assert "relay-stop is still running" in err, err
        procs[1].done.set()
        _wait_done(jm, got)
        _job, err = jm.start("relay-restart", ["relay", "restart"])
        assert err is None, "free again once the relay actions finished"
    finally:
        for proc in procs:
            proc.done.set()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
