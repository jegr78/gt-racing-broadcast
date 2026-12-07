#!/usr/bin/env python3
"""One command for the CTC matchday simulation: runs tools/event-sim/ctc/matchday.toml
against a ctc-manager checkout and, with --record, builds the film of a passing run
under runtime/event-video/. Exit codes are those of event_sim.py.

  python3 tools/ctc-matchday.py --ctc-checkout ../ctc-manager [--record DIR] [--obs sim|real] [--out DIR]
"""
import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENT_SIM = os.path.join(ROOT, "tools", "event-sim", "event_sim.py")
SCENARIO = os.path.join(ROOT, "tools", "event-sim", "ctc", "matchday.toml")
FILM = os.path.join(ROOT, "tools", "build-event-video.py")
DEFAULT_OUT = os.path.join(ROOT, "runtime", "ctc-matchday")


def _run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd).returncode


def main(argv=None, run=_run):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ctc-checkout", required=True, metavar="DIR", help="the ctc-manager checkout")
    ap.add_argument("--record", metavar="DIR", help="record the run and build its film")
    ap.add_argument("--obs", choices=("sim", "real"), default="sim",
                    help="real: the Mac's OBS records the program view for the film (see tools/CLAUDE.md)")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"report directory (default {DEFAULT_OUT})")
    args = ap.parse_args(argv)
    checkout = os.path.abspath(args.ctc_checkout)
    if not os.path.isfile(os.path.join(checkout, "sim", "ctc-sim.sh")):
        print(f"ctc-matchday: {checkout} has no sim/ctc-sim.sh; name a ctc-manager checkout", file=sys.stderr)
        return 2
    cmd = [sys.executable, EVENT_SIM, "--scenario", SCENARIO, "--ctc-checkout", checkout,
           "--out", args.out, "--no-skips", "--obs", args.obs]
    if args.record:
        cmd += ["--record", os.path.abspath(args.record)]
    code = run(cmd, cwd=ROOT)
    if code or not args.record:
        return code
    return run([sys.executable, FILM, os.path.abspath(args.record)], cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
