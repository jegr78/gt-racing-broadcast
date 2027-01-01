#!/usr/bin/env python3
"""Stdlib checks for the `racecast update` decision helpers. Run: python3 tests/test_update.py"""
import importlib.util, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "update", os.path.join(ROOT, "src", "scripts", "update.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def t_parse_version_good():
    assert m.parse_version("v0.1.0") == (0, 1, 0)
    assert m.parse_version("v12.34.56") == (12, 34, 56)


def t_parse_version_bad():
    for bad in ("dev", "", None, "0.1.0", "v1.2", "v1.2.3.4", "va.b.c", "v1.2.x"):
        assert m.parse_version(bad) is None, bad


def t_asset_name_per_platform():
    assert m.asset_name("win32") == "racecast-windows.zip"
    assert m.asset_name("darwin") == "racecast-macos.tar.gz"
    # Linux splits by arch (explicit machine -> host-independent in CI and on ARM):
    assert m.asset_name("linux", "x86_64") == "racecast-linux.tar.gz"
    assert m.asset_name("linux", "amd64") == "racecast-linux.tar.gz"
    assert m.asset_name("linux", "aarch64") == "racecast-linux-arm64.tar.gz"
    assert m.asset_name("linux", "arm64") == "racecast-linux-arm64.tar.gz"


REL = {"tag_name": "v0.2.0",
       "assets": [{"name": "racecast-macos.tar.gz", "browser_download_url": "https://x/m"},
                  {"name": "racecast-windows.zip", "browser_download_url": "https://x/w"}]}


def t_classify_dev_refused():
    # repo mode (not frozen): the verb stays git-pull-only
    assert m.classify(REL, "darwin", "dev") == ("dev", None, None)
    assert m.classify(REL, "darwin", "dev", frozen=False) == ("dev", None, None)


def t_classify_frozen_dev_offers_latest():
    # a locally built frozen binary (version 'dev') jumps to the latest release
    assert m.classify(REL, "darwin", "dev", frozen=True) == ("update", "v0.2.0", "https://x/m")
    assert m.classify(REL, "win32", "dev", frozen=True) == ("update", "v0.2.0", "https://x/w")


def t_classify_frozen_dev_building_window():
    assert m.classify(REL, "linux", "dev", frozen=True) == ("building", "v0.2.0", None)


def t_classify_frozen_dev_bad_tag_is_error():
    assert m.classify({"tag_name": "nightly", "assets": []}, "darwin", "dev", frozen=True)[0] == "error"


def t_classify_up_to_date_equal_and_newer_current():
    assert m.classify(REL, "darwin", "v0.2.0") == ("up-to-date", "v0.2.0", None)
    assert m.classify(REL, "darwin", "v0.3.0") == ("up-to-date", "v0.2.0", None)


def t_classify_update_with_url():
    assert m.classify(REL, "darwin", "v0.1.0") == ("update", "v0.2.0", "https://x/m")
    assert m.classify(REL, "win32", "v0.1.0") == ("update", "v0.2.0", "https://x/w")


def t_classify_building_window():
    assert m.classify(REL, "linux", "v0.1.0") == ("building", "v0.2.0", None), \
        "newer release exists but the platform asset is not uploaded yet"


def t_classify_bad_tag_is_error():
    assert m.classify({"tag_name": "nightly", "assets": []}, "darwin", "v0.1.0")[0] == "error"


def _versioned_release(tag, with_assets=True):
    return {"tag_name": tag, "assets": [
        {"name": name, "browser_download_url": "https://example.test/" + name}
        for name in ("racecast-windows.zip", "racecast-macos.tar.gz", "racecast-linux.tar.gz", "racecast-linux-arm64.tar.gz")
    ] if with_assets else []}


def t_versioned_preview_does_not_offer_an_older_release():
    for current in ("1.15.0-preview.main.8508c3e", "1.15.0-preview.pr1066.abcdef0",
                    "1.15.0-preview.feature_branch.more.abcdef0123456789"):
        for platform in ("win32", "darwin", "linux"):
            for tag in ("v1.14.1", "v1.9.9", "v0.99.9"):
                for assets in (True, False):
                    got = m.classify(_versioned_release(tag, assets), platform, current, frozen=True)
                    assert got == ("up-to-date", tag, None), (current, platform, assets, got)


def t_versioned_preview_can_promote_to_matching_or_newer_release():
    current = "1.15.0-preview.main.8508c3e"
    for tag in ("v1.15.0", "v1.15.1", "v1.16.0", "v2.0.0"):
        for platform in ("win32", "darwin", "linux"):
            kind, offered, url = m.classify(_versioned_release(tag), platform, current, frozen=True)
            assert kind == "update" and offered == tag and url.startswith("https://example.test/"), (kind, offered, url)
            assert m.classify(_versioned_release(tag, False), platform, current, frozen=True) == ("building", tag, None)


def t_incomparable_preview_versions_keep_the_latest_release_fallback():
    for current in ("dev", "preview-main-8508c3e", "1.15.0-preview.main.",
                    "1.15.0-preview..8508c3e", "1.15.0-preview.main.notasha", "1.15.0-preview.main.abc"):
        got = m.classify(_versioned_release("v1.14.1"), "darwin", current, frozen=True)
        assert got == ("update", "v1.14.1", "https://example.test/racecast-macos.tar.gz"), (current, got)


def t_preview_cli_check_and_implicit_install_do_not_download_an_older_release():
    import contextlib, io
    from unittest.mock import patch
    current = "1.15.0-preview.main.8508c3e"
    for args in (["--check"], ["--yes"]):
        out = io.StringIO()
        with patch.object(m.sys, "frozen", True, create=True), \
             patch.object(m.sys, "argv", ["update", "--current", current, *args]), \
             patch.object(m, "fetch_latest", return_value=_versioned_release("v1.14.1")), \
             patch.object(m, "_download_and_swap") as download, \
             patch("builtins.input", side_effect=AssertionError("No downgrade prompt")), \
             contextlib.redirect_stdout(out):
            m.main()
        assert "up to date" in out.getvalue() and "update available" not in out.getvalue(), out.getvalue()
        download.assert_not_called()


def t_preview_cli_offers_a_matching_final_release():
    import contextlib, io
    from unittest.mock import patch
    out = io.StringIO()
    current = "1.15.0-preview.main.8508c3e"
    with patch.object(m.sys, "frozen", True, create=True), \
         patch.object(m.sys, "argv", ["update", "--current", current, "--check"]), \
         patch.object(m, "fetch_latest", return_value=_versioned_release("v1.15.0")), \
         patch.object(m, "_download_and_swap") as download, contextlib.redirect_stdout(out):
        m.main()
    assert "update available: " + current + " -> v1.15.0" in out.getvalue(), out.getvalue()
    download.assert_not_called()


def t_explicit_tag_can_still_install_an_older_release_from_a_preview():
    import contextlib, io
    from unittest.mock import patch
    with patch.object(m.sys, "frozen", True, create=True), \
         patch.object(m.sys, "platform", "darwin"), \
         patch.object(m.sys, "argv", ["update", "--current", "1.15.0-preview.main.8508c3e", "--tag", "v1.14.1", "--yes"]), \
         patch.object(m, "fetch_release_by_tag", return_value=_versioned_release("v1.14.1")) as fetch, \
         patch.object(m, "_download_and_swap") as download, contextlib.redirect_stdout(io.StringIO()):
        m.main()
    fetch.assert_called_once_with("v1.14.1")
    download.assert_called_once_with("https://example.test/racecast-macos.tar.gz", "v1.14.1", None, None)


def t_safe_member():
    assert m.safe_member("racecast") and m.safe_member(".env.example")
    assert m.safe_member("sub/racecast")
    assert not m.safe_member("/etc/passwd")
    assert not m.safe_member("..\\racecast.exe")
    assert not m.safe_member("a/../../b")
    assert not m.safe_member("C:\\evil")
    assert not m.safe_member("")


def t_fetch_latest_parses_json():
    import io, json
    body = json.dumps(REL).encode()
    rel = m.fetch_latest(opener=lambda req, timeout: io.BytesIO(body))
    assert rel["tag_name"] == "v0.2.0"


def t_ui_asset_name_per_platform():
    assert m.ui_asset_name("win32") == "racecast-ui.exe"
    assert m.ui_asset_name("darwin") == "racecast-ui.app"
    assert m.ui_asset_name("linux") == "racecast-ui"


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _install_dir(root):
    """(files, trash): an old and a new pair of binaries, ready for m._install."""
    new, home, trash = (os.path.join(root, d) for d in ("new", "home", "trash"))
    os.makedirs(trash)
    for name in ("racecast-ui", "racecast"):
        _write(os.path.join(new, name), "new")
        _write(os.path.join(home, name), "old")
    return [(os.path.join(new, n), os.path.join(home, n)) for n in ("racecast-ui", "racecast")], trash


class _Services:
    """Records the calls; `starts` are the answers of start()."""

    def __init__(self, starts=(True,), stop_error=None):
        self.calls, self.starts, self.stop_error = [], list(starts), stop_error

    def stop(self):
        self.calls.append("stop")
        if self.stop_error:
            raise self.stop_error

    def start(self, exe):
        self.calls.append("start " + _read(exe))
        return self.starts.pop(0)

    def stop_started(self, exe):
        self.calls.append("stop_started " + _read(exe))


def _run_install(services, files, trash):
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        try:
            m._install(files, services, trash)
        except SystemExit as exc:
            return str(exc.code)
    return ""


def t_an_update_replaces_both_files_and_starts_the_services_from_the_new_one():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        files, trash = _install_dir(root)
        services = _Services()
        assert _run_install(services, files, trash) == ""
        assert services.calls == ["stop", "start new"]
        assert sorted(os.listdir(os.path.join(root, "home"))) == ["racecast", "racecast-ui"], "no old file stays"
        assert [_read(dst) for _new, dst in files] == ["new", "new"]


def t_a_relay_that_fails_on_the_new_version_brings_the_old_one_back():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        files, trash = _install_dir(root)
        services = _Services(starts=(False, True))
        text = _run_install(services, files, trash)
        assert "old version is installed." in text, text
        assert services.calls == ["stop", "start new", "stop_started new", "start old"]
        assert [_read(dst) for _new, dst in files] == ["old", "old"]
        assert sorted(os.listdir(os.path.join(root, "home"))) == ["racecast", "racecast-ui"]


def t_a_service_that_does_not_stop_leaves_the_files_alone():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        files, trash = _install_dir(root)
        services = _Services(stop_error=RuntimeError("the relay did not stop"))
        assert "the relay did not stop" in _run_install(services, files, trash)
        assert services.calls == ["stop", "start old"], "what was stopped comes back"
        assert [_read(dst) for _new, dst in files] == ["old", "old"]


def t_a_failed_second_swap_undoes_the_first():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        files, trash = _install_dir(root)
        os.remove(files[1][0])                       # the new racecast is missing
        services = _Services()
        assert "old version is installed" in _run_install(services, files, trash)
        assert services.calls == ["stop", "start old"]
        assert [_read(dst) for _new, dst in files] == ["old", "old"]


def t_a_held_old_file_gets_a_free_name():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        dst = os.path.join(root, "racecast.exe")
        _write(os.path.join(root, "racecast-old.exe"), "held")

        def held(path):
            raise PermissionError("in use by a running process")
        assert m.aside_path(dst, held) == os.path.join(root, "racecast-old-2.exe")
        assert m.aside_path(dst) == os.path.join(root, "racecast-old.exe"), "a free leftover is reused"
        assert not os.path.exists(os.path.join(root, "racecast-old.exe"))


def t_a_mac_app_bundle_is_swapped_as_a_directory():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        inner = os.path.join("racecast-ui.app", "Contents", "MacOS", "racecast-ui")
        _write(os.path.join(root, "new", inner), "new")
        _write(os.path.join(root, "home", inner), "old")
        swap = m.Swap()
        swap.place(os.path.join(root, "new", "racecast-ui.app"), os.path.join(root, "home", "racecast-ui.app"))
        swap.drop_old()
        assert _read(os.path.join(root, "home", inner)) == "new"
        assert os.listdir(os.path.join(root, "home")) == ["racecast-ui.app"]


def t_a_live_program_refuses_before_the_download():
    from unittest.mock import Mock, patch
    services = Mock(refusal=lambda: "OBS is streaming or recording")
    with patch.object(m, "download") as download:
        try:
            m._download_and_swap("https://example.com/a.zip", "v9.9.9", None, services)
            raise AssertionError("an update during a live program must be refused")
        except SystemExit as exc:
            assert "OBS is streaming" in str(exc.code) and "Nothing was changed" in str(exc.code)
    assert not download.called and not services.stop.called


# classify_tag installs exactly one named release, with no semver compare.
TAGREL = {"tag_name": "preview-pr-42",
          "assets": [{"name": "racecast-macos.tar.gz", "browser_download_url": "https://x/m"},
                     {"name": "racecast-windows.zip", "browser_download_url": "https://x/w"}]}


def t_classify_tag_install_when_asset_present():
    assert m.classify_tag(TAGREL, "darwin") == ("install", "preview-pr-42", "https://x/m")
    assert m.classify_tag(TAGREL, "win32") == ("install", "preview-pr-42", "https://x/w")


def t_classify_tag_building_when_platform_asset_missing():
    assert m.classify_tag(TAGREL, "linux") == ("building", "preview-pr-42", None)


def t_classify_tag_error_on_missing_tag():
    assert m.classify_tag({"assets": []}, "darwin") == ("error", "release has no tag_name", None)


def t_fetch_release_by_tag_parses_json():
    import io, json
    body = json.dumps(TAGREL).encode()
    rel = m.fetch_release_by_tag("preview-pr-42", opener=lambda req, timeout: io.BytesIO(body))
    assert rel["tag_name"] == "preview-pr-42"


# classify_prereleases builds the UI's installable-previews list.
RELEASES = [
    {"tag_name": "v1.2.2", "prerelease": False, "name": "1.2.2",
     "assets": [{"name": "racecast-macos.tar.gz", "browser_download_url": "https://x/stable"}]},
    {"tag_name": "preview-pr-42", "prerelease": True, "name": "Preview: PR #42 (abc1234)",
     "target_commitish": "abc1234deadbeef", "published_at": "2026-06-10T08:00:00Z",
     "body": "notes for 42",
     "assets": [{"name": "racecast-macos.tar.gz", "browser_download_url": "https://x/p42"}]},
    {"tag_name": "preview-main", "prerelease": True, "name": "Preview: main (deadbee)",
     "target_commitish": "", "published_at": "2026-06-09T08:00:00Z", "body": "notes main",
     "assets": []},   # still building, no platform asset yet
]


def t_classify_prereleases_filters_stable_and_shapes_rows():
    rows = m.classify_prereleases(RELEASES, "darwin")
    assert [r["tag"] for r in rows] == ["preview-pr-42", "preview-main"]
    r0 = rows[0]
    assert r0["title"] == "Preview: PR #42 (abc1234)"
    assert r0["commit"] == "abc1234deadbeef"
    assert r0["published_at"] == "2026-06-10T08:00:00Z"
    assert r0["notes"] == "notes for 42"
    assert r0["asset_url"] == "https://x/p42"


def t_classify_prereleases_marks_building_with_none_asset():
    rows = m.classify_prereleases(RELEASES, "darwin")
    building = [r for r in rows if r["tag"] == "preview-main"][0]
    assert building["asset_url"] is None


def t_classify_prereleases_commit_falls_back_to_name_sha():
    # No target_commitish -> _commit_of falls back to the SHA tail of `name`
    # (GitHub releases carry `name`/`tag_name`, never a `version` field).
    rel = [{"tag_name": "preview-pr-9", "prerelease": True,
            "name": "preview-pr9-cafef00", "target_commitish": "",
            "assets": []}]
    assert m.classify_prereleases(rel, "linux")[0]["commit"] == "cafef00"


def t_classify_prereleases_commit_rejects_non_sha_tail():
    rel = [{"tag_name": "preview-main", "prerelease": True, "name": "preview-main",
            "target_commitish": "", "assets": []}]
    assert m.classify_prereleases(rel, "linux")[0]["commit"] == ""


def t_classify_prereleases_empty():
    assert m.classify_prereleases([], "darwin") == []


def t_commit_of_rejects_branch_name_target_commitish():
    # GitHub sets target_commitish to a branch name for branch-targeted releases,
    # which is not a commit SHA. Fall back to the SHA embedded in the name instead
    # of showing 'main' as the commit.
    rel = {"target_commitish": "main", "name": "preview-main-cafe123",
           "tag_name": "preview-main"}
    assert m._commit_of(rel) == "cafe123"


def t_commit_of_accepts_full_sha_target_commitish():
    rel = {"target_commitish": "abc1234deadbeefabc1234deadbeefabc1234dee",
           "name": "x", "tag_name": "preview-pr-1"}
    assert m._commit_of(rel) == "abc1234deadbeefabc1234deadbeefabc1234dee"


def t_find_asset_url():
    rel = {"assets": [{"name": "racecast-macos.tar.gz", "browser_download_url": "https://x/m"},
                      {"name": "racecast-windows.zip", "browser_download_url": "https://x/w"}]}
    assert m._find_asset_url(rel, "darwin") == "https://x/m"
    assert m._find_asset_url(rel, "win32") == "https://x/w"
    assert m._find_asset_url(rel, "linux") is None


def t_expected_digest_reads_sha256():
    rel = {"assets": [{"name": "racecast-macos.tar.gz", "digest": "sha256:" + "a" * 64},
                      {"name": "racecast-windows.zip", "digest": "SHA256:" + "B" * 64}]}
    assert m.expected_digest(rel, "darwin") == "a" * 64
    assert m.expected_digest(rel, "win32") == "b" * 64          # case-normalized


def t_expected_digest_missing_or_malformed_is_none():
    base = "racecast-macos.tar.gz"
    assert m.expected_digest({"assets": [{"name": base}]}, "darwin") is None          # no field
    assert m.expected_digest({"assets": [{"name": base, "digest": "md5:abc"}]},
                             "darwin") is None                                        # wrong algo
    assert m.expected_digest({"assets": [{"name": base, "digest": "sha256:xyz"}]},
                             "darwin") is None                                        # not 64 hex
    assert m.expected_digest({"assets": []}, "darwin") is None                        # no asset


def t_archive_sha256_matches_hashlib():
    import hashlib, tempfile, os as _os
    fd, p = tempfile.mkstemp(); _os.write(fd, b"racecast-bytes"); _os.close(fd)
    try:
        assert m.archive_sha256(p) == hashlib.sha256(b"racecast-bytes").hexdigest()
    finally:
        _os.unlink(p)


def t_download_rejects_non_https():
    raised = False
    try:
        m.download("http://example.com/x.tar.gz", "/tmp/x")     # plain HTTP -> refused
    except ValueError:
        raised = True
    assert raised


def _http_error(code):
    import urllib.error
    return urllib.error.HTTPError("https://example.com/a.zip", code, f"HTTP {code}", {}, None)


def _flaky_opener(failures):
    """An opener that raises each of *failures* in turn, then serves the archive."""
    import io
    calls = []

    def opener(req, timeout):
        calls.append(req.full_url)
        if len(calls) <= len(failures):
            raise failures[len(calls) - 1]
        return io.BytesIO(b"archive-bytes")
    return opener, calls


def t_download_retries_a_transient_server_error():
    # #1098: GitHub's release CDN answered 504 twice in a row; a retry rides it out.
    import tempfile, os as _os
    opener, calls = _flaky_opener([_http_error(504), _http_error(502)])
    slept = []
    with tempfile.TemporaryDirectory() as td:
        dst = _os.path.join(td, "a.zip")
        try:
            m.download("https://example.com/a.zip", dst, opener=opener, sleep=slept.append)
        except OSError as exc:
            raise AssertionError(f"a transient 5xx was not retried: {exc}") from exc
        with open(dst, "rb") as fh:
            assert fh.read() == b"archive-bytes"
    assert len(calls) == 3 and len(slept) == 2 and all(s > 0 for s in slept), (calls, slept)


def t_download_does_not_retry_a_client_error():
    import tempfile, os as _os
    opener, calls = _flaky_opener([_http_error(404)])
    with tempfile.TemporaryDirectory() as td:
        try:
            m.download("https://example.com/a.zip", _os.path.join(td, "a.zip"),
                       opener=opener, sleep=lambda s: None)
        except Exception as exc:  # noqa: BLE001  the type is asserted below
            assert getattr(exc, "code", None) == 404, exc
        else:
            raise AssertionError("a 404 must not be retried into a success")
    assert len(calls) == 1, calls


def t_download_gives_up_after_its_bounded_attempts():
    import tempfile, os as _os
    opener, calls = _flaky_opener([_http_error(504)] * 10)
    with tempfile.TemporaryDirectory() as td:
        try:
            m.download("https://example.com/a.zip", _os.path.join(td, "a.zip"),
                       opener=opener, sleep=lambda s: None)
        except Exception as exc:  # noqa: BLE001  the type is asserted below
            assert getattr(exc, "code", None) == 504, exc
        else:
            raise AssertionError("an endless 504 must fail")
    assert len(calls) == m.DOWNLOAD_ATTEMPTS == 3, calls


def t_a_refused_https_downgrade_is_never_retried():
    import tempfile, os as _os
    opener, calls = _flaky_opener([m._InsecureRedirect("update: refusing non-HTTPS redirect")] * 3)
    with tempfile.TemporaryDirectory() as td:
        try:
            m.download("https://example.com/a.zip", _os.path.join(td, "a.zip"),
                       opener=opener, sleep=lambda s: None)
        except OSError as exc:
            assert "non-HTTPS" in str(exc), exc
        else:
            raise AssertionError("a refused downgrade must fail")
    assert len(calls) == 1, f"a refused downgrade was retried: {calls}"


def t_a_download_cut_off_midway_is_retried():
    import http.client, io, tempfile, os as _os
    calls = []

    class Cut(io.BytesIO):
        def read(self, *a):
            raise http.client.IncompleteRead(b"par", 10)

    def opener(req, timeout):
        calls.append(1)
        return Cut() if len(calls) == 1 else io.BytesIO(b"archive-bytes")
    with tempfile.TemporaryDirectory() as td:
        dst = _os.path.join(td, "a.zip")
        try:
            m.download("https://example.com/a.zip", dst, opener=opener, sleep=lambda s: None)
        except http.client.HTTPException as exc:
            raise AssertionError(f"a cut-off download was not retried: {exc!r}") from exc
        with open(dst, "rb") as fh:
            assert fh.read() == b"archive-bytes", "the retry must rewrite the partial file"
    assert len(calls) == 2, calls


def t_a_failed_download_ends_with_a_message_not_a_traceback():
    # #1098: the 504 escaped _download_and_swap as an unhandled exception.
    import contextlib, io, tempfile
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as td, \
         patch.object(m, "staging_dir", lambda parent, prefix: tempfile.mkdtemp(dir=td)), \
         patch.object(m, "download", side_effect=_http_error(504)), \
         patch.object(m, "_install") as install, contextlib.redirect_stdout(io.StringIO()):
        try:
            m._download_and_swap("https://example.com/a.zip", "preview-main")
        except SystemExit as exc:
            text = str(exc.code)
        except OSError as exc:
            raise AssertionError(f"the download error escaped: {exc!r}") from exc
        else:
            raise AssertionError("a failed download must stop the update")
        assert "504" in text and "unchanged" in text and "retry" in text, text
        assert not install.called, "nothing may be swapped"
    with tempfile.TemporaryDirectory() as td, \
         patch.object(m, "staging_dir", lambda parent, prefix: tempfile.mkdtemp(dir=td)), \
         patch.object(m, "download", side_effect=OSError(28, "No space left on device")), \
         contextlib.redirect_stdout(io.StringIO()):
        try:
            m._download_and_swap("https://example.com/a.zip", "preview-main")
        except SystemExit as exc:
            text = str(exc.code)
        assert "No space left" in text and "retry" not in text, \
            f"a local write error is no reason to retry: {text}"
    import urllib.error
    with tempfile.TemporaryDirectory() as td, \
         patch.object(m, "staging_dir", lambda parent, prefix: tempfile.mkdtemp(dir=td)), \
         patch.object(m, "download", side_effect=urllib.error.URLError("timed out")), \
         contextlib.redirect_stdout(io.StringIO()):
        try:
            m._download_and_swap("https://example.com/a.zip", "preview-main")
        except SystemExit as exc:
            assert "timed out" in str(exc.code) and "unchanged" in str(exc.code), exc.code
        else:
            raise AssertionError("a connection error must stop the update")
    import http.client
    with tempfile.TemporaryDirectory() as td, \
         patch.object(m, "staging_dir", lambda parent, prefix: tempfile.mkdtemp(dir=td)), \
         patch.object(m, "download", side_effect=http.client.IncompleteRead(b"x", 9)), \
         contextlib.redirect_stdout(io.StringIO()):
        try:
            m._download_and_swap("https://example.com/a.zip", "preview-main")
        except SystemExit as exc:
            assert "unchanged" in str(exc.code), exc.code
        except http.client.HTTPException as exc:
            raise AssertionError(f"a cut-off download escaped: {exc!r}") from exc
        else:
            raise AssertionError("a cut-off download must stop the update")


# Extraction hardening: symlink members and decompression caps. (#99)
def _raises_value_error(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def t_check_extract_budget_ok():
    m._check_extract_budget([10, 20, 30])           # well under caps -> no raise


def t_check_extract_budget_member_cap():
    over = [1] * (m.MAX_EXTRACT_MEMBERS + 1)
    assert _raises_value_error(lambda: m._check_extract_budget(over))


def t_check_extract_budget_byte_cap():
    assert _raises_value_error(
        lambda: m._check_extract_budget([m.MAX_EXTRACT_BYTES + 1]))


def t_check_extract_budget_tolerates_none_sizes():
    m._check_extract_budget([None, None, 5])        # tar dirs report size 0/None


def t_extract_binary_drops_tar_symlink_member():
    """A tar symlink member must never be recreated (it could let a following
    member escape dest_dir on pre-3.12 interpreters). Regular files still extract."""
    import io, tarfile, tempfile, os as _os
    d = tempfile.mkdtemp()
    arch = _os.path.join(d, "racecast-linux.tar.gz")
    payload = b"#!/bin/sh\n"
    with tarfile.open(arch, "w:gz") as tf:
        ti = tarfile.TarInfo("racecast"); ti.size = len(payload)
        tf.addfile(ti, io.BytesIO(payload))
        link = tarfile.TarInfo("evil"); link.type = tarfile.SYMTYPE
        link.linkname = "../../escape-target"
        tf.addfile(link)
    out = _os.path.join(d, "out")
    path = m.extract_binary(arch, out)
    assert path == _os.path.join(out, "racecast")
    assert _os.path.isfile(_os.path.join(out, "racecast"))
    assert not _os.path.lexists(_os.path.join(out, "evil"))   # link member dropped


def t_extract_binary_enforces_byte_cap_tar():
    import io, tarfile, tempfile, os as _os
    d = tempfile.mkdtemp()
    arch = _os.path.join(d, "racecast-linux.tar.gz")
    payload = b"x" * 1000
    with tarfile.open(arch, "w:gz") as tf:
        ti = tarfile.TarInfo("racecast"); ti.size = len(payload)
        tf.addfile(ti, io.BytesIO(payload))
    orig = m.MAX_EXTRACT_BYTES
    m.MAX_EXTRACT_BYTES = 100
    try:
        assert _raises_value_error(lambda: m.extract_binary(arch, _os.path.join(d, "out")))
    finally:
        m.MAX_EXTRACT_BYTES = orig


def t_extract_binary_enforces_byte_cap_zip():
    import tempfile, zipfile, os as _os
    d = tempfile.mkdtemp()
    arch = _os.path.join(d, "racecast-windows.zip")
    with zipfile.ZipFile(arch, "w") as zf:
        zf.writestr("racecast.exe", b"y" * 1000)
    orig = m.MAX_EXTRACT_BYTES
    m.MAX_EXTRACT_BYTES = 100
    try:
        assert _raises_value_error(lambda: m.extract_binary(arch, _os.path.join(d, "out")))
    finally:
        m.MAX_EXTRACT_BYTES = orig


def t_download_and_swap_stages_via_staging_dir():
    # A TemporaryDirectory stages the new binaries under a private Windows ACL
    # they keep after the swap. After an update run over SSH (elevated token)
    # that locked the desktop user out of racecast.exe.
    import inspect
    src = inspect.getsource(m._download_and_swap)
    assert "staging_dir(" in src
    assert "TemporaryDirectory" not in src and "mkdtemp" not in src


def t_a_download_with_the_wrong_checksum_leaves_the_binary_alone():
    import tempfile
    with tempfile.TemporaryDirectory() as root:
        exe = os.path.join(root, "racecast")
        with open(exe, "wb") as fh:
            fh.write(b"old")

        def fake_download(url, dst, **kw):
            with open(dst, "wb") as fh:
                fh.write(b"tampered")

        def refused(*a, **kw):
            raise AssertionError("a tampered archive must not be unpacked or swapped in")
        fakes = {"download": fake_download, "extract_binary": refused, "_install": refused}
        saved = {k: getattr(m, k) for k in fakes}
        saved_exe = m.sys.executable
        for k, v in fakes.items():
            setattr(m, k, v)
        m.sys.executable = exe
        try:
            m._download_and_swap("https://example.com/a.tar.gz", "v9.9.9", "a" * 64)
            raise AssertionError("a wrong checksum must stop the update")
        except SystemExit as exc:
            assert "checksum mismatch" in str(exc.code), exc.code
        finally:
            m.sys.executable = saved_exe
            for k, v in saved.items():
                setattr(m, k, v)
        with open(exe, "rb") as fh:
            assert fh.read() == b"old", "the installed binary is unchanged"
        assert os.listdir(root) == ["racecast"], f"no staged download stays behind: {os.listdir(root)}"


def t_windows_swapped_binary_inherits_install_acl():
    if os.name != "nt":
        return
    import shutil, subprocess, tempfile, uuid

    def aces(path):
        out = subprocess.run(["icacls", path], capture_output=True, text=True,
                             errors="replace").stdout
        lines = [ln for ln in out.splitlines() if ":(" in ln]
        lines[0] = lines[0][len(path):]
        return sorted(ln.strip() for ln in lines)

    # A plain root inheriting %TEMP%'s ACL: a mkdtemp root would hide the bug.
    root = os.path.join(tempfile.gettempdir(), "rc-acl-" + uuid.uuid4().hex[:8])
    os.mkdir(root)
    try:
        placed = os.path.join(root, "racecast.exe")
        with open(placed, "w") as fh:
            fh.write("old")
        td = m.staging_dir(root, ".racecast-update-")
        staged = os.path.join(td, "racecast.exe")
        with open(staged, "w") as fh:
            fh.write("new")
        m.Swap().place(staged, placed)
        fresh = os.path.join(root, "fresh.txt")
        with open(fresh, "w") as fh:
            fh.write("x")
        assert aces(placed) == aces(fresh), (aces(placed), aces(fresh))
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
