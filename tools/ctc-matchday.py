#!/usr/bin/env python3
"""One command for the CTC matchday simulation: runs tools/event-sim/ctc/matchday.toml
against a ctc-manager checkout and, with --record, builds the film of a passing run
under runtime/event-video/. Exit codes are those of event_sim.py.

  python3 tools/ctc-matchday.py --ctc-checkout ../ctc-manager [--record DIR [--music TRACK]...] [--obs sim|real] [--out DIR]

A recorded run uses the Mac's real OBS for the program view unless --obs sim is given.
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
    ap.add_argument("--obs", choices=("sim", "real"),
                    help="real: the Mac's OBS records the program view for the film (see tools/CLAUDE.md); "
                         "default real with --record, else sim")
    ap.add_argument("--music", action="append", metavar="TRACK", help="a music track under the film, once per track")
    ap.add_argument("--out", default=DEFAULT_OUT, help=f"report directory (default {DEFAULT_OUT})")
    args = ap.parse_args(argv)
    if args.music and not args.record:
        ap.error("--music needs --record: only a recorded run gets a film")
    obs = args.obs or ("real" if args.record else "sim")
    checkout = os.path.abspath(args.ctc_checkout)
    if not os.path.isfile(os.path.join(checkout, "sim", "ctc-sim.sh")):
        print(f"ctc-matchday: {checkout} has no sim/ctc-sim.sh; name a ctc-manager checkout", file=sys.stderr)
        return 2
    cmd = [sys.executable, EVENT_SIM, "--scenario", SCENARIO, "--ctc-checkout", checkout,
           "--out", args.out, "--no-skips", "--obs", obs]
    if args.record:
        cmd += ["--record", os.path.abspath(args.record)]
    code = run(cmd, cwd=ROOT)
    if code or not args.record:
        return code
    film = [sys.executable, FILM, os.path.abspath(args.record)]
    for track in args.music or ():
        film += ["--music", os.path.abspath(track)]
    return run(film, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
