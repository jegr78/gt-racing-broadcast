#!/usr/bin/env python3
"""Put release-please's `release-notes.md` back when it is missing. CI-only helper for
.github/workflows/release-please.yml, not shipped.

Release notes too long for a PR body live in that file on `<release branch>--release-notes`.
release-please resets the branch and writes the file in two steps, so a run that stops in
between leaves no file, and every later run fails on reading it. The Release PR's
CHANGELOG.md holds the same text.

Usage: python tools/release_notes_heal.py --repo OWNER/NAME   (needs GH_TOKEN)
"""
import argparse
import base64
import json
import re
import subprocess
import sys

from preview_meta import parse_release_pr_version

HEAD_BRANCH = "release-please--branches--main"
NOTES_BRANCH = HEAD_BRANCH + "--release-notes"
NOTES_FILE = "release-notes.md"
HEADER = ":robot: I have created a release *beep* *boop*\n---\n\n\n"
FOOTER = ("\n---\nThis PR was generated with [Release Please]"
          "(https://github.com/googleapis/release-please). See [documentation]"
          "(https://github.com/googleapis/release-please#release-please).")


class GhApi:
    def __init__(self, repo, run=None):
        self.repo, self._run = repo, run or _gh

    def pull_requests(self):
        code, out, err = self._run(
            ["pr", "list", "--repo", self.repo, "--state", "all", "--base", "main",
             "--label", "autorelease: pending", "--json",
             "number,state,title,body,headRefName,headRefOid,isCrossRepository"])
        if code:
            raise RuntimeError(f"cannot list the release PRs: {err.strip()}")
        return json.loads(out)

    def read(self, path, ref):
        """The file's text, None when it does not exist."""
        code, out, err = self._run(
            ["api", f"repos/{self.repo}/contents/{path}?ref={ref}",
             "-H", "Accept: application/vnd.github.raw"])
        if code and "HTTP 404" in err:
            return None
        if code:
            raise RuntimeError(f"cannot read {path} on {ref}: {err.strip()}")
        return out

    def write(self, path, branch, text):
        code, _out, err = self._run(
            ["api", "-X", "PUT", f"repos/{self.repo}/contents/{path}", "--input", "-"],
            {"message": "Saving release notes", "branch": branch,
             "content": base64.b64encode(text.encode("utf-8")).decode("ascii")})
        if code:
            raise RuntimeError(f"cannot write {path} on {branch}: {err.strip()}")


def _gh(args, data=None):
    r = subprocess.run(["gh", *args], input=json.dumps(data) if data else None,
                       capture_output=True, encoding="utf-8", errors="replace", timeout=60)
    return r.returncode, r.stdout, r.stderr


def build_notes(changelog, version):
    """The file release-please writes, from the version's CHANGELOG.md section."""
    m = re.search(rf"^## \[?{re.escape(version)}\b.*?(?=^## |\Z)", changelog or "", re.M | re.S)
    if not m:
        raise ValueError(f"CHANGELOG.md has no section for {version}")
    return HEADER + m.group(0).strip("\n") + "\n" + FOOTER


def heal(api):
    """Restore the missing notes file; the numbers of the PRs it was restored for."""
    healed = []
    for pr in api.pull_requests():
        if (pr["state"] not in ("OPEN", "MERGED") or pr["headRefName"] != HEAD_BRANCH
                or pr["isCrossRepository"]
                or f"/blob/{NOTES_BRANCH}/{NOTES_FILE}" not in pr["body"]
                or api.read(NOTES_FILE, NOTES_BRANCH) is not None):
            continue
        version = parse_release_pr_version(pr["title"])
        if not version:
            raise ValueError(f"no version in the title of #{pr['number']}")
        text = build_notes(api.read("CHANGELOG.md", pr["headRefOid"]), version)
        api.write(NOTES_FILE, NOTES_BRANCH, text)
        healed.append(pr["number"])
    return healed


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", required=True)
    healed = heal(GhApi(ap.parse_args().repo))
    print(f"restored {NOTES_FILE} for {healed}" if healed else f"{NOTES_FILE}: nothing to restore")
    return 0


if __name__ == "__main__":
    sys.exit(main())
