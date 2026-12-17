#!/usr/bin/env python3
"""Write a copy of the driver sender script with a release version stamped in (#1600).

  python3 tools/stamp-sender.py --version v2.0.0 --out stamped/racecast-sender.py

The release workflow uploads that copy, so the downloaded script names its release."""
import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import sender_release  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description="Stamp a release version into a copy of racecast-sender.py.")
    ap.add_argument("--version", required=True, help="the release tag, e.g. v2.0.0")
    ap.add_argument("--out", required=True, help="where to write the stamped copy")
    a = ap.parse_args(argv)
    with open(os.path.join(ROOT, "src", "relay", "racecast-sender.py"), encoding="utf-8") as fh:
        try:
            text = sender_release.stamp(fh.read(), a.version)
        except ValueError as exc:
            sys.exit("stamp-sender: %s" % exc)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)
    print("stamped %s into %s" % (sender_release.release_of(text), a.out))


if __name__ == "__main__":
    main()
