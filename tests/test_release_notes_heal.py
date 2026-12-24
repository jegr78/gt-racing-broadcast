#!/usr/bin/env python3
"""Checks for tools/release_notes_heal.py, which puts release-please's notes file back.
Run: python3 tests/test_release_notes_heal.py"""
import base64, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import release_notes_heal as h

HEAD = "release-please--branches--main"
NOTES = HEAD + "--release-notes"
LINK = ("This release is too large to preview in the pull request body. View the full release "
        f"notes here: https://github.com/o/r/blob/{NOTES}/release-notes.md")
SECTION = "## [2.0.0](https://x/compare/v1.15.0...v2.0.0) (2026-12-23)\n\n\n### Features\n\n* **a:** b\n"
CHANGELOG = "# Changelog\n\n" + SECTION + "\n## [1.15.0](https://x) (2026-11-10)\n\n\n### Bug Fixes\n\n* old\n"


def _pr(**kw):
    return dict({"number": 7, "state": "OPEN", "title": "chore(main): release 2.0.0",
                 "headRefName": HEAD, "headRefOid": "abc", "body": LINK,
                 "isCrossRepository": False}, **kw)


class Api:
    def __init__(self, prs, notes=None, error=None):
        self.prs, self.notes, self.error, self.written = prs, notes, error, []

    def pull_requests(self):
        return self.prs

    def read(self, path, ref):
        if path == "release-notes.md":
            assert ref == NOTES, ref
            if self.error:
                raise self.error
            return self.notes
        assert (path, ref) == ("CHANGELOG.md", "abc"), (path, ref)
        return CHANGELOG

    def write(self, path, branch, text):
        self.written.append((path, branch, text))


def t_a_missing_file_is_rebuilt_from_the_release_prs_changelog():
    api = Api([_pr()])
    assert h.heal(api) == [7]
    (path, branch, text), = api.written
    assert (path, branch) == ("release-notes.md", NOTES)
    assert text == (":robot: I have created a release *beep* *boop*\n---\n\n\n" + SECTION
                    + "\n---\nThis PR was generated with [Release Please]"
                      "(https://github.com/googleapis/release-please). See [documentation]"
                      "(https://github.com/googleapis/release-please#release-please)."), text
    assert "old" not in text, "only the released version's section belongs in the notes"


def t_a_merged_release_waiting_for_its_tag_is_healed_too():
    api = Api([_pr(state="MERGED")])
    assert h.heal(api) == [7] and api.written, "release-please reads the file again to tag"


def t_an_existing_file_is_left_alone():
    api = Api([_pr()], notes="kept")
    assert h.heal(api) == [] and not api.written


def t_a_release_that_fits_its_pr_body_needs_no_file():
    api = Api([_pr(body="## 2.0.0 notes")])
    assert h.heal(api) == [] and not api.written


def t_an_abandoned_or_foreign_pr_is_ignored():
    api = Api([_pr(state="CLOSED"), _pr(headRefName="someone/else"),
               _pr(isCrossRepository=True)])
    assert h.heal(api) == [] and not api.written, "a fork's changelog never becomes our notes"


def t_an_api_error_never_counts_as_a_missing_file():
    api = Api([_pr()], error=RuntimeError("HTTP 502"))
    try:
        h.heal(api)
    except RuntimeError as e:
        assert "502" in str(e)
    else:
        raise AssertionError("an unreadable branch must stop the step")
    assert not api.written


def t_a_changelog_without_the_version_writes_nothing():
    api = Api([_pr(title="chore(main): release 3.0.0")])
    try:
        h.heal(api)
    except ValueError as e:
        assert "3.0.0" in str(e)
    else:
        raise AssertionError("no section, no notes: the step must say so")
    assert not api.written


def t_gh_tells_a_missing_file_from_a_failed_read():
    calls = []

    def run(args, data=None):
        calls.append((args, data))
        return answers.pop(0)
    api = h.GhApi("o/r", run=run)
    answers = [(0, "[]", "")]
    assert api.pull_requests() == []
    assert "isCrossRepository" in calls[-1][0][-1], "heal() needs to know a fork's PR"
    answers = [(1, "", "gh: Not Found (HTTP 404)")]
    assert api.read("release-notes.md", NOTES) is None
    answers = [(1, "", "gh: Bad Gateway (HTTP 502)")]
    try:
        api.read("release-notes.md", NOTES)
    except RuntimeError as e:
        assert "502" in str(e)
    else:
        raise AssertionError("a 502 is not a missing file")
    answers = [(0, "", "")]
    api.write("release-notes.md", NOTES, "größer")
    args, data = calls[-1]
    assert "PUT" in args and "repos/o/r/contents/release-notes.md" in args
    assert base64.b64decode(data["content"]).decode("utf-8") == "größer"
    assert data["branch"] == NOTES


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
