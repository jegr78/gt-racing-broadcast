#!/usr/bin/env python3
"""Stdlib unit checks for get-media.py. Run: python3 tests/test_media.py"""
import importlib.util, inspect, os, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "getmedia", os.path.join(ROOT, "src", "relay", "get-media.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def _load(name, rel):
    s = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(s)
    s.loader.exec_module(mod)
    return mod


import sys as _sys
_sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))  # for the graphics load
media = m
graphics = _load("get_graphics", os.path.join("src", "relay", "get-graphics.py"))
brands = _load("get_brands", os.path.join("src", "relay", "get-brands.py"))

DRIVE = "https://drive.google.com/file/d/ABC123def456/view?usp=sharing"
YT = "https://www.youtube.com/watch?v=abc12345"

# A modern Google-Drive large-file interstitial: a <form> that GETs the
# drive.usercontent.google.com/download endpoint with hidden inputs. It carries no
# `confirm=<token>` query param; `confirm` is a hidden input valued "t". (#386)
FORM_INTERSTITIAL = (
    b"<!DOCTYPE html><html><head><title>Google Drive - Virus scan warning</title>"
    b"</head><body>"
    b'<form id="download-form" action="https://drive.usercontent.google.com/download" '
    b'method="get">'
    b'<input type="hidden" name="id" value="FILEID123">'
    b'<input type="hidden" name="export" value="download">'
    b'<input type="hidden" name="authuser" value="0">'
    b'<input type="hidden" name="confirm" value="t">'
    b'<input type="hidden" name="uuid" value="abcd-uuid-1234">'
    b"</form></body></html>")


def t_urls_basic():
    rows = [["Intro Video", "https://youtu.be/AAA"],
            ["Outro Video", "https://youtu.be/BBB"]]
    assert m.media_urls_from_csv(rows) == {
        "intro": "https://youtu.be/AAA", "outro": "https://youtu.be/BBB"}, \
        m.media_urls_from_csv(rows)


def t_urls_label_case_and_gap():
    # The label match ignores case and spaces, and the URL is the next non-empty cell.
    rows = [["  intro video ", "", "https://youtu.be/AAA"]]
    assert m.media_urls_from_csv(rows) == {"intro": "https://youtu.be/AAA"}


def t_urls_label_without_value_omitted():
    rows = [["Intro Video", ""], ["Outro Video", "https://youtu.be/BBB"]]
    assert m.media_urls_from_csv(rows) == {"outro": "https://youtu.be/BBB"}


def t_urls_moved_columns():
    rows = [["foo", "bar", "Outro Video", "https://youtu.be/BBB"]]
    assert m.media_urls_from_csv(rows) == {"outro": "https://youtu.be/BBB"}


def t_urls_empty():
    assert m.media_urls_from_csv([]) == {}


def t_media_dir_repo():
    # Built with os.path.join because the separator differs on Windows.
    got = m.media_dir(os.path.join("/x", "src", "relay"))
    assert got == os.path.join("/x", "runtime", "media"), got


def t_media_dir_pkg():
    got = m.media_dir(os.path.join("/x/GT_Racecast_Package", "relay"))
    assert got == os.path.join("/x/GT_Racecast_Package", "media"), got


def t_resolve_priority_cli_then_env():
    cli = {"intro": "CLI", "outro": None}
    env = {"RACECAST_OUTRO_URL": "ENV"}
    csv_text = "Intro Video,SHEET_I\nOutro Video,SHEET_O\n"
    out = m.resolve_urls({"intro", "outro"}, cli, env, csv_text)
    assert out == {"intro": "CLI", "outro": "ENV"}, out


def t_resolve_sheet_fallback():
    out = m.resolve_urls({"intro"}, {"intro": None}, {}, "Intro Video,SHEET_I\n")
    assert out == {"intro": "SHEET_I"}, out


def t_resolve_missing_is_none():
    out = m.resolve_urls({"intro"}, {"intro": None}, {}, None)
    assert out == {"intro": None}, out


# Download argv separator and scheme guard.

def t_cookies_path_cli_override_wins():
    # In a frozen binary `here` points into the ephemeral PyInstaller bundle, so
    # the CLI's explicit --cookies path must win over the here-relative fallback.
    assert m.cookies_path("/real/runtime/yt-cookies.txt", "/bundle/src/relay") \
        == "/real/runtime/yt-cookies.txt"


def t_cookies_path_falls_back_to_runtime_jar():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        here = os.path.join(d, "src", "relay")          # media_dir(here) -> d/runtime/media
        rt = os.path.join(d, "runtime")
        os.makedirs(rt)
        open(os.path.join(rt, "yt-cookies.txt"), "w").close()
        assert m.cookies_path(None, here) == os.path.join(rt, "yt-cookies.txt")


def t_cookies_path_legacy_fallback():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        here = os.path.join(d, "src", "relay")
        rt = os.path.join(d, "runtime")
        os.makedirs(rt)
        open(os.path.join(rt, "cookies.txt"), "w").close()   # only legacy present
        assert m.cookies_path(None, here) == os.path.join(rt, "cookies.txt")


def t_download_cmd_separates_url():
    cmd = m.build_download_cmd("https://youtu.be/AAA", "/tmp/intro.mp4")
    assert cmd[-2:] == ["--", "https://youtu.be/AAA"], cmd
    assert "-o" in cmd and cmd[cmd.index("-o") + 1] == "/tmp/intro.mp4"
    assert "--cookies" not in cmd


def t_download_cmd_forces_overwrite():
    # yt-dlp skips an existing output file by default, which would freeze a stale
    # clip in place. --force-overwrites plus no partial resume keeps the on-disk
    # file matching the resolved URL.
    cmd = m.build_download_cmd("https://youtu.be/AAA", "/tmp/trailer.mp4")
    assert "--force-overwrites" in cmd, cmd
    assert "--no-continue" in cmd, cmd
    # The overwrite flags stay options, before the `--` URL separator.
    assert cmd.index("--force-overwrites") < cmd.index("--"), cmd


def t_download_cmd_cookies_before_separator():
    import tempfile, os as _os
    fd, ck = tempfile.mkstemp(); _os.close(fd)
    try:
        cmd = m.build_download_cmd("https://youtu.be/AAA", "/tmp/o.mp4", ck)
        assert cmd[-2:] == ["--", "https://youtu.be/AAA"], cmd
        assert cmd.index("--cookies") < cmd.index("--")    # cookies stay an option
    finally:
        _os.unlink(ck)


def t_download_rejects_non_http_url():
    for bad in ("--exec=evil", "file:///etc/passwd", "ftp://x/y", "-o/tmp/x"):
        raised = False
        try:
            m.download(bad, "/tmp/out.mp4")
        except ValueError:
            raised = True
        assert raised, bad


# The transient-403 retry loop. (#344)

class _Runner:
    """Fake subprocess.run: each call pops the next item from `results`. An
    Exception is raised, anything else is returned as a success."""
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def __call__(self, cmd, check=True, timeout=None, env=None):
        self.calls += 1
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


class _Sleeper:
    def __init__(self):
        self.calls = []

    def __call__(self, delay):
        self.calls.append(delay)


def t_run_download_first_try_no_retry():
    run, sl = _Runner(["OK"]), _Sleeper()
    assert m.run_download(["yt-dlp"], runner=run, sleeper=sl) == "OK"
    assert run.calls == 1 and sl.calls == [], (run.calls, sl.calls)


def t_run_download_retries_then_succeeds():
    err = subprocess.CalledProcessError(1, "yt-dlp")
    run, sl = _Runner([err, "OK"]), _Sleeper()
    assert m.run_download(["yt-dlp"], runner=run, sleeper=sl) == "OK"
    # One failed attempt means one retry and one backoff sleep.
    assert run.calls == 2 and len(sl.calls) == 1, (run.calls, sl.calls)


def t_run_download_gives_up_after_attempts():
    err = subprocess.CalledProcessError(1, "yt-dlp")
    run, sl = _Runner([err, err, err]), _Sleeper()
    raised = False
    try:
        m.run_download(["yt-dlp"], attempts=3, runner=run, sleeper=sl)
    except subprocess.CalledProcessError:
        raised = True
    # All attempts are used, with a sleep between each, and the error re-raised.
    assert raised and run.calls == 3 and len(sl.calls) == 2, (run.calls, sl.calls)


def t_run_download_does_not_retry_missing_ytdlp():
    run, sl = _Runner([FileNotFoundError()]), _Sleeper()
    raised = False
    try:
        m.run_download(["yt-dlp"], runner=run, sleeper=sl)
    except FileNotFoundError:
        raised = True
    assert raised and run.calls == 1 and sl.calls == [], (run.calls, sl.calls)


def t_run_download_does_not_retry_timeout():
    run, sl = _Runner([subprocess.TimeoutExpired("yt-dlp", 600)]), _Sleeper()
    raised = False
    try:
        m.run_download(["yt-dlp"], runner=run, sleeper=sl)
    except subprocess.TimeoutExpired:
        raised = True
    assert raised and run.calls == 1 and sl.calls == [], (run.calls, sl.calls)


# Unreachable YouTube cache node and the kept clip. (#1633)

NODE_A = "https://rr4---sn-aaaa-5c.googlevideo.com/videoplayback?expire=1&mn=sn-aaaa-5c%2Csn-bbbb-51&itag=399"
NODE_B = "https://rr4---sn-bbbb-51.googlevideo.com/videoplayback?expire=1&mn=sn-aaaa-5c%2Csn-bbbb-51&itag=399"


def t_fallback_node_url_swaps_to_the_second_node():
    assert m.fallback_node_url(NODE_A) == NODE_B, m.fallback_node_url(NODE_A)


def t_fallback_node_url_none_without_a_usable_second_node():
    for url in ("https://rr4---sn-aaaa-5c.googlevideo.com/videoplayback?mn=sn-aaaa-5c",
                NODE_B,                                   # already on the second node
                "https://example.com/videoplayback?mn=sn-aaaa-5c%2Csn-bbbb-51",
                "https://rr4---sn-aaaa-5c.googlevideo.com/videoplayback?mn=sn-aaaa-5c%2Cevil.example/x"):
        assert m.fallback_node_url(url) is None, url


def t_fallback_node_url_swaps_the_host_not_its_first_mention():
    upper = NODE_A.replace("rr4---sn-aaaa-5c.googlevideo.com", "RR4---SN-AAAA-5C.GOOGLEVIDEO.COM", 1)
    assert m.fallback_node_url(upper) == NODE_B, m.fallback_node_url(upper)
    named = "https://user@rr4---sn-aaaa-5c.googlevideo.com/videoplayback?mn=sn-aaaa-5c%2Csn-bbbb-51"
    assert m.fallback_node_url(named) is None, "a host with userinfo or a port is left alone"


def _rescue_offered(url, out):
    got = []

    def fake(cmd, **kw):
        got.append(kw.get("rescue") is not None)
        with open(cmd[cmd.index("-o") + 1], "wb") as fh:
            fh.write(b"clip")
    _with_run_download(fake, lambda: m.download(url, out))
    return got


def t_only_a_youtube_url_gets_the_node_rescue():
    import tempfile
    for url, wanted in (("https://youtu.be/AAA", True), ("https://www.youtube.com/watch?v=AAA", True),
                        ("https://vimeo.com/1", False), ("https://youtube.com.evil.example/x", False)):
        with tempfile.TemporaryDirectory() as d:
            got = _rescue_offered(url, os.path.join(d, "intro.mp4"))
            assert got == [wanted], (url, got)


def t_reroute_moves_only_formats_on_an_unreachable_node():
    other = "https://rr2---sn-cccc-7.googlevideo.com/videoplayback?mn=sn-cccc-7%2Csn-dddd-8"
    info = {"formats": [{"url": NODE_A}, {"url": other}],
            "requested_formats": [{"url": NODE_A}], "webpage_url": "https://youtu.be/AAA"}
    probed = []

    def reachable(host):
        probed.append(host)
        return host != "rr4---sn-aaaa-5c.googlevideo.com"
    swaps = m.reroute_unreachable(info, reachable)
    assert swaps == [("rr4---sn-aaaa-5c.googlevideo.com", "rr4---sn-bbbb-51.googlevideo.com")], swaps
    assert info["formats"][0]["url"] == NODE_B and info["requested_formats"][0]["url"] == NODE_B
    assert info["formats"][1]["url"] == other, "a reachable node keeps its URL"
    assert sorted(probed) == sorted(set(probed)), "each host is probed once"


def t_download_cmd_bounds_timeout_and_retries():
    cmd = m.build_download_cmd("https://youtu.be/AAA", "/tmp/intro.mp4")
    assert cmd[cmd.index("--socket-timeout") + 1] == str(m.SOCKET_TIMEOUT_S), cmd
    assert cmd[cmd.index("--retries") + 1] == str(m.YTDLP_RETRIES), cmd
    assert cmd.index("--retries") < cmd.index("--"), cmd


def t_download_cmd_from_info_json_passes_no_url():
    cmd = m.build_download_cmd("https://youtu.be/AAA", "/tmp/intro.mp4", info_json="/tmp/i.json")
    assert cmd[cmd.index("--load-info-json") + 1] == "/tmp/i.json", cmd
    assert "--" not in cmd and "https://youtu.be/AAA" not in cmd, cmd


def t_run_download_rescue_replaces_the_remaining_attempts():
    err = subprocess.CalledProcessError(1, "yt-dlp")
    run, sl, asked = _Runner([err, "OK"]), _Sleeper(), []
    got = m.run_download(["yt-dlp"], runner=run, sleeper=sl,
                         rescue=lambda: asked.append(1) or True)
    assert got is None, got
    assert run.calls == 1 and sl.calls == [] and asked == [1], (run.calls, sl.calls, asked)


def t_run_download_asks_the_rescue_once_then_retries():
    err = subprocess.CalledProcessError(1, "yt-dlp")
    run, sl, asked = _Runner([err, err, "OK"]), _Sleeper(), []
    got = m.run_download(["yt-dlp"], runner=run, sleeper=sl,
                         rescue=lambda: asked.append(1) and False)
    assert got == "OK", got
    assert run.calls == 3 and asked == [1], (run.calls, asked)


def _with_run_download(fake, fn):
    real = m.run_download
    m.run_download = fake
    try:
        return fn()
    finally:
        m.run_download = real


def t_a_failed_download_keeps_the_existing_clip():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "intro.mp4")
        with open(out, "wb") as fh:
            fh.write(b"old clip")

        def fake(cmd, **kw):
            with open(cmd[cmd.index("-o") + 1], "wb") as fh:
                fh.write(b"half")
            raise subprocess.CalledProcessError(1, "yt-dlp")
        raised = False
        try:
            _with_run_download(fake, lambda: m.download("https://youtu.be/AAA", out))
        except subprocess.CalledProcessError:
            raised = True
        assert raised
        assert _read(out) == b"old clip", "a failed download must not touch the clip on disk"
        assert os.listdir(d) == ["intro.mp4"], os.listdir(d)


def t_a_finished_download_replaces_the_clip():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "intro.mp4")
        with open(out, "wb") as fh:
            fh.write(b"old clip")
        seen = []

        def fake(cmd, **kw):
            target = cmd[cmd.index("-o") + 1]
            seen.append(target)
            with open(target, "wb") as fh:
                fh.write(b"new clip")
        _with_run_download(fake, lambda: m.download("https://youtu.be/AAA", out))
        assert seen and seen[0] != out and seen[0].endswith(".mp4"), seen
        assert _read(out) == b"new clip"
        assert os.listdir(d) == ["intro.mp4"], os.listdir(d)


class _Done:
    def __init__(self, returncode=0, stdout=""):
        self.returncode, self.stdout = returncode, stdout


def t_fallback_download_runs_from_the_rerouted_info():
    import json, tempfile
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, "intro.download.mp4")
        calls = []

        def runner(cmd, **kw):
            calls.append(cmd)
            if "-J" in cmd:
                assert kw.get("errors") == "replace", "text-mode subprocess must be lenient"
                return _Done(0, json.dumps({"id": "AAA", "formats": [{"url": NODE_A}]}))
            with open(cmd[cmd.index("--load-info-json") + 1], encoding="utf-8") as fh:
                assert json.load(fh)["formats"][0]["url"] == NODE_B
            with open(out, "wb") as fh:
                fh.write(b"clip")
            return _Done(0)
        assert m.fallback_download("https://youtu.be/AAA", out, runner=runner,
                                   reachable=lambda host: False) is True
        assert len(calls) == 2 and calls[0][-2:] == ["--", "https://youtu.be/AAA"], calls
        assert os.listdir(d) == ["intro.download.mp4"], "the info file is removed again"


def t_fallback_download_declines_when_the_node_answers():
    import json
    calls = []

    def runner(cmd, **kw):
        calls.append(cmd)
        return _Done(0, json.dumps({"formats": [{"url": NODE_A}]}))
    assert m.fallback_download("https://youtu.be/AAA", "/tmp/x.mp4", runner=runner,
                               reachable=lambda host: True) is False
    assert len(calls) == 1, "no second download without a rerouted format"


def t_fallback_download_declines_when_extraction_fails():
    assert m.fallback_download("https://youtu.be/AAA", "/tmp/x.mp4",
                               runner=lambda cmd, **kw: _Done(1, ""),
                               reachable=lambda host: False) is False


def t_music_cmd_stem_follows_the_output_name():
    argv = media.build_music_cmd(YT, "/out/intermission.download.mp3")
    assert os.path.basename(argv[argv.index("-o") + 1]) == "intermission.download.%(ext)s", argv


# Intermission-music helpers.

def t_music_url_from_csv_picks_value():
    rows = [["Overlay", "https://drive.google.com/file/d/x/view"],
            ["Intermission Music", DRIVE],
            ["Intro Video", YT]]
    assert media.music_url_from_csv(rows) == DRIVE


def t_internal_checkbox_is_not_a_media_link():
    # Assets tab: Label | URL | Internal checkbox. An intentionally empty URL
    # must not pick up the checkbox's gviz value as the link.
    rows = [["Intro Video", YT, "TRUE"],
            ["Trailer Video", "", "TRUE"],
            ["Outro Video", "", "false"],
            ["Intermission Music", "", "TRUE"]]
    assert m.media_urls_from_csv(rows) == {"intro": YT}
    assert media.music_url_from_csv(rows) is None


def t_music_download_kind():
    assert media.music_download_kind(DRIVE) == "drive"
    assert media.music_download_kind(YT) == "ytdlp"
    assert media.music_download_kind("file:///etc/passwd") == "invalid"
    assert media.music_download_kind("ftp://x/y") == "invalid"


def t_build_music_cmd_is_audio_extract_and_guarded():
    argv = media.build_music_cmd(YT, "/out/intermission.mp3")
    assert argv[0] == "yt-dlp"
    assert "-x" in argv
    i = argv.index("--audio-format"); assert argv[i + 1] == "mp3"
    assert "--" in argv and argv.index("--") < argv.index(YT)   # flag-injection guard
    assert argv[-1] == YT


def t_build_music_cmd_output_stem_is_intermission():
    argv = media.build_music_cmd(YT, "/out/intermission.mp3")
    o = argv.index("-o")
    assert os.path.basename(argv[o + 1]).startswith("intermission.")


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def t_reset_unlinked_media_overwrites_stale_clip():
    # A stale intro.mp4 must be replaced by the neutral placeholder once the Sheet
    # stops linking it, while a clip nobody asked for is left alone. (#387)
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "intro.mp4"), "wb") as fh:
            fh.write(b"STALE-INTRO")
        written = media.reset_unlinked_media(tmp, {"intro"}, want_music=False)
        assert written == ["intro.mp4"]
        neutral = _read(media.placeholders.media_placeholder_for("intro.mp4"))
        assert _read(os.path.join(tmp, "intro.mp4")) == neutral
        assert not os.path.exists(os.path.join(tmp, "outro.mp4"))


def t_reset_unlinked_media_music():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        with open(os.path.join(tmp, "intermission.mp3"), "wb") as fh:
            fh.write(b"STALE-MUSIC")
        written = media.reset_unlinked_media(tmp, set(), want_music=True)
        assert written == ["intermission.mp3"]
        loop = _read(media.placeholders.media_placeholder_for("intermission.mp3"))
        assert _read(os.path.join(tmp, "intermission.mp3")) == loop


def t_drive_helpers_match_get_graphics():
    for fn in ("is_drive_url", "drive_id", "to_download_url", "drive_confirm_url"):
        assert inspect.getsource(getattr(media, fn)) == inspect.getsource(getattr(graphics, fn)), \
            f"{fn} drifted between get-media and get-graphics"


def t_drive_helpers_match_get_brands():
    for fn in ("is_drive_url", "drive_id", "to_download_url", "drive_confirm_url"):
        assert inspect.getsource(getattr(media, fn)) == inspect.getsource(getattr(brands, fn)), \
            f"{fn} drifted between get-media and get-brands"


def t_drive_confirm_url_form_interstitial():
    """The modern <form> interstitial resolves to a usercontent GET with every
    hidden input carried through. (#386)"""
    from urllib.parse import urlparse, parse_qs
    url = media.to_download_url("FILEID123")
    got = media.drive_confirm_url(url, FORM_INTERSTITIAL)
    p = urlparse(got)
    assert (p.scheme, p.netloc, p.path) == (
        "https", "drive.usercontent.google.com", "/download"), got
    q = parse_qs(p.query)
    assert q["id"] == ["FILEID123"]
    assert q["export"] == ["download"]
    assert q["confirm"] == ["t"]
    assert q["uuid"] == ["abcd-uuid-1234"]


def t_drive_confirm_url_legacy_token():
    """The legacy inline `confirm=<token>` link still resolves."""
    url = media.to_download_url("XYZ")
    body = b'<a href="/uc?export=download&confirm=AbC_9-tok&id=XYZ">Download</a>'
    assert media.drive_confirm_url(url, body) == url + "&confirm=AbC_9-tok"


def t_drive_confirm_url_none_when_neither():
    assert media.drive_confirm_url("u", b"<html><body>nothing here</body></html>") is None


def t_drive_confirm_url_input_attr_order_independent():
    """A value-before-name input still parses, so attribute order does not matter."""
    from urllib.parse import urlparse, parse_qs
    body = (
        b'<form action="https://drive.usercontent.google.com/download">'
        b'<input value="ID9" name="id" type="hidden">'
        b'<input type="hidden" name="confirm" value="t"></form>')
    got = media.drive_confirm_url("u", body)
    q = parse_qs(urlparse(got).query)
    assert q["id"] == ["ID9"] and q["confirm"] == ["t"]


def t_urls_trailer_label():
    rows = [["Trailer Video", "https://youtu.be/TTT"]]
    assert m.media_urls_from_csv(rows) == {"trailer": "https://youtu.be/TTT"}, \
        m.media_urls_from_csv(rows)


def t_urls_all_three_media_labels():
    rows = [["Intro Video", "https://youtu.be/AAA"],
            ["Outro Video", "https://youtu.be/BBB"],
            ["Trailer Video", "https://youtu.be/TTT"]]
    assert m.media_urls_from_csv(rows) == {
        "intro": "https://youtu.be/AAA", "outro": "https://youtu.be/BBB",
        "trailer": "https://youtu.be/TTT"}


def t_resolve_trailer_priority_cli_then_env():
    cli = {"trailer": "CLI"}
    env = {"RACECAST_TRAILER_URL": "ENV"}
    assert m.resolve_urls({"trailer"}, cli, env, None) == {"trailer": "CLI"}
    assert m.resolve_urls({"trailer"}, {"trailer": None}, env, None) == {"trailer": "ENV"}


def t_graphics_skip_set_includes_trailer():
    assert "trailer video" in graphics.MEDIA_LABELS, \
        "get-graphics must skip the Trailer row so it is not downloaded as a PNG"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print(f"ok  {name}")
    print("ALL PASS")
