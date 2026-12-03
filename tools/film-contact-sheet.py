#!/usr/bin/env python3
"""The contact sheet of a record run (maintainer tool): one HTML page with a frame of the
program recording and of each focused view for every captioned step, so a wrong picture
shows before the film's render of over an hour.

Reads the recording directory that `event_sim.py --record DIR` wrote (timeline.json,
pages/, program/) and writes contact-sheet.html with its frames into runtime/event-video/
<name of DIR>/ (or --out), next to the film. Needs ffmpeg on PATH.

    python3 tools/film-contact-sheet.py RECORD_DIR
"""
import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(HERE, "event-video"))
sys.path.insert(0, os.path.join(REPO_ROOT, "src", "scripts"))
import contact_sheet  # noqa: E402


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Write the contact sheet of a record run's directory: a frame of "
                                             "the program and of each focused view per captioned step.")
    ap.add_argument("dir", help="the record dir (event_sim.py --record DIR) with timeline.json")
    ap.add_argument("--out", help="output dir (default runtime/event-video/<name of DIR>)")
    ap.add_argument("--workers", type=int, default=contact_sheet.WORKERS,
                    help=f"parallel ffmpeg seeks (default {contact_sheet.WORKERS})")
    args = ap.parse_args(argv)
    if args.workers < 1:
        ap.error("--workers is at least 1")
    return args


def out_dir(args):
    if args.out:
        return os.path.abspath(args.out)
    name = os.path.basename(os.path.normpath(os.path.abspath(args.dir)))
    return os.path.join(REPO_ROOT, "runtime", "event-video", name)


def main(argv=None, ffmpeg=("ffmpeg",)):
    import logsetup
    logsetup.harden_stdio()
    args = parse_args(sys.argv[1:] if argv is None else argv)
    try:
        with open(os.path.join(args.dir, "timeline.json"), encoding="utf-8") as fh:
            timeline = json.load(fh)
    except (OSError, ValueError) as exc:
        print(f"cannot read the timeline: {exc}", file=sys.stderr)
        return 2
    if shutil.which(ffmpeg[0]) is None:
        print(f"{ffmpeg[0]} not found on PATH", file=sys.stderr)
        return 2
    out = out_dir(args)
    os.makedirs(out, exist_ok=True)
    began = time.monotonic()
    path, frames, problems = contact_sheet.build(timeline, os.path.abspath(args.dir), out, ffmpeg, args.workers)
    print(f"{path}: {frames} frames in {time.monotonic() - began:.0f} s"
          + (f", {len(problems)} missing" if problems else ""))
    for name, why in sorted(problems.items()):
        print(f"  {name}: {why}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
