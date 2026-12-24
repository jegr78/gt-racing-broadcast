#!/usr/bin/env python3
"""Rewrite the pinned source copies inside src/relay/racecast-sender.py from their sources.

The sender is one downloadable file, so it carries the crypto, the pit stop detection, the dashboard engine,
the widget script and the dashboard page as string literals. Run this after editing
any of those sources; --check only reports a difference (exit code 1)."""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SENDER = os.path.join("src", "relay", "racecast-sender.py")
ANCHOR = "def _load_copy("
COPIES = (
    ("src/scripts/gt7_crypto.py", "_SRC_GT7_CRYPTO"),
    ("src/scripts/pit_stops.py", "_SRC_PIT_STOPS"),
    ("src/scripts/gt7_dash_engine.py", "_SRC_GT7_DASH_ENGINE"),
    ("src/ui/telemetry-widgets.js", "TELEMETRY_WIDGETS_JS"),
    ("src/relay/sender-dashboard.html", "DASHBOARD_HTML"),
)


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8", newline="") as fh:
        return fh.read()


def _block(rel, const, text):
    if "'''" in text or text.endswith(("\\", "'")):
        raise ValueError(rel + " cannot sit in a raw string literal")
    return ("# copy of %s: tools/sync-sender-copies.py keeps it equal\n" % rel
            + "%s = r'''%s'''\n" % (const, text))


def sync(sender_text, sources):
    """The sender text with every copy block equal to its source."""
    for rel, const in COPIES:
        block = _block(rel, const, sources[rel])
        pattern = re.compile(r"# copy of %s: [^\n]*\n%s = r'''.*?'''\r?\n" % (re.escape(rel), const), re.S)
        if pattern.search(sender_text):
            sender_text = pattern.sub(lambda _m, b=block: b, sender_text, count=1)
        else:
            at = sender_text.index(ANCHOR)
            sender_text = sender_text[:at] + block + "\n\n" + sender_text[at:]
    return sender_text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="report a difference and exit 1, write nothing")
    args = ap.parse_args(argv)
    path = os.path.join(ROOT, SENDER)
    old = _read(SENDER)
    new = sync(old, {rel: _read(rel) for rel, _ in COPIES})
    if new == old:
        print("sender copies are current")
        return 0
    if args.check:
        print("sender copies differ: run python3 tools/sync-sender-copies.py")
        return 1
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(new)
    print("sender copies updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
