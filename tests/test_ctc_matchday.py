#!/usr/bin/env python3
"""Checks for tools/ctc-matchday.py: the one command for the CTC matchday simulation.
Run: python3 tests/test_ctc_matchday.py"""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location("ctc_matchday", os.path.join(ROOT, "tools", "ctc-matchday.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Run:
    def __init__(self, codes):
        self.codes, self.calls = list(codes), []

    def __call__(self, cmd, cwd=None):
        self.calls.append(list(cmd))
        return self.codes.pop(0)


def _checkout(d):
    os.makedirs(os.path.join(d, "sim"))
    open(os.path.join(d, "sim", "ctc-sim.sh"), "w").close()
    return d


def t_the_command_passes_the_checkout_and_scenario():
    with tempfile.TemporaryDirectory() as d:
        checkout = _checkout(os.path.join(d, "ctc-manager"))
        run = Run([0])
        assert m.main(["--ctc-checkout", checkout, "--out", os.path.join(d, "out")], run=run) == 0
        cmd = run.calls[0]
        assert cmd[:2] == [sys.executable, os.path.join(ROOT, "tools", "event-sim", "event_sim.py")], cmd
        assert cmd[cmd.index("--scenario") + 1] == os.path.join(ROOT, "tools", "event-sim", "ctc", "matchday.toml")
        assert cmd[cmd.index("--ctc-checkout") + 1] == os.path.abspath(checkout), cmd
        assert cmd[cmd.index("--out") + 1] == os.path.join(d, "out") and "--no-skips" in cmd, cmd
        assert "--record" not in cmd and len(run.calls) == 1, run.calls
        assert cmd[cmd.index("--obs") + 1] == "sim", "the simulated OBS unless asked otherwise"
        run = Run([0])
        m.main(["--ctc-checkout", checkout, "--obs", "real"], run=run)
        assert run.calls[0][run.calls[0].index("--obs") + 1] == "real", "--obs real records the program view"
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            assert m.main(["--ctc-checkout", d], run=Run([])) == 2
        assert "sim/ctc-sim.sh" in err.getvalue(), "a directory without the simulation is no ctc-manager checkout"


def t_record_builds_the_film_after_a_passing_run_only():
    with tempfile.TemporaryDirectory() as d:
        checkout, rec = _checkout(os.path.join(d, "ctc-manager")), os.path.join(d, "rec")
        run = Run([0, 0])
        assert m.main(["--ctc-checkout", checkout, "--record", rec], run=run) == 0
        assert run.calls[0][run.calls[0].index("--record") + 1] == os.path.abspath(rec), run.calls[0]
        assert run.calls[1] == [sys.executable, os.path.join(ROOT, "tools", "build-event-video.py"),
                                os.path.abspath(rec)], run.calls[1]
        run = Run([1])
        assert m.main(["--ctc-checkout", checkout, "--record", rec], run=run) == 1, "the run's exit code"
        assert len(run.calls) == 1, "no film of a failed run"
        run = Run([0, 3])
        assert m.main(["--ctc-checkout", checkout, "--record", rec], run=run) == 3, "a failed film fails the command"


def t_a_recorded_run_uses_the_real_obs_and_its_film_takes_the_music():
    with tempfile.TemporaryDirectory() as d:
        checkout, rec = _checkout(os.path.join(d, "ctc-manager")), os.path.join(d, "rec")
        run = Run([0, 0])
        m.main(["--ctc-checkout", checkout, "--record", rec, "--music", "a.mp3", "--music", "b.mp3"], run=run)
        assert run.calls[0][run.calls[0].index("--obs") + 1] == "real", "a film shows the real program view"
        assert run.calls[1][-4:] == ["--music", os.path.abspath("a.mp3"), "--music", os.path.abspath("b.mp3")], \
            run.calls[1]
        run = Run([0, 0])
        m.main(["--ctc-checkout", checkout, "--record", rec, "--obs", "sim"], run=run)
        assert run.calls[0][run.calls[0].index("--obs") + 1] == "sim", "--obs sim still records with the simulated OBS"
        assert "--music" not in run.calls[1], "without music the film is silent"
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.suppress(SystemExit):
            m.main(["--ctc-checkout", checkout, "--music", "a.mp3"], run=Run([]))
            raise AssertionError("music without a film is refused")
        assert "--record" in err.getvalue(), err.getvalue()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
