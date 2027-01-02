#!/usr/bin/env python3
"""Run every tests/test_*.py as its own process, the project's no-pytest
convention, and exit non-zero if any fails or exceeds its time limit. This is
exactly what CI runs."""
import glob, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE_TIMEOUT_SECONDS = 600


def part(paths, spec):
    """The files of part `spec`, "2/3" the second of three: every third file, so the
    slow neighbours of one name spread over the parts."""
    n, _, of = spec.partition("/")
    if not (n.isdigit() and of.isdigit() and 1 <= int(n) <= int(of)):
        sys.exit(f"--part takes N/M with N from 1 to M, not {spec}")
    return paths[int(n) - 1::int(of)]


def main(paths=None, timeout=FILE_TIMEOUT_SECONDS, only=None):
    if paths is None:
        paths = sorted(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))
    if only:
        paths = part(paths, only)
    failures = []
    for path in paths:
        name = os.path.basename(path)
        print(f"== {name}", flush=True)
        # Each file gets a temp dir of its own, removed afterwards: the tests'
        # mkdtemp() calls would otherwise pile up in a RAM-backed /tmp.
        tmp = tempfile.mkdtemp(prefix="racecast-test-")
        env = dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)
        try:
            rc = subprocess.call([sys.executable, path], timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            print(f"== {name} timed out after {timeout}s", flush=True)
            failures.append(f"{name} (timed out after {timeout}s)")
            continue
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if rc != 0:
            failures.append(name)
    if failures:
        sys.exit("FAILED: " + ", ".join(failures))
    print("ALL TEST FILES PASS")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Run the test suite, one process per file.")
    ap.add_argument("--part", metavar="N/M", help="run only part N of M; the parts together are the suite")
    main(only=ap.parse_args().part)
