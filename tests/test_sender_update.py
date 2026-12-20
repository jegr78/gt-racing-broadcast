#!/usr/bin/env python3
"""The sender's update check and its installation (#1600).
Run: python3 tests/test_sender_update.py"""
import inspect
import hashlib, io, json, os, stat, sys, tempfile, threading, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import sender_release  # noqa: E402
import test_sender_settings as ss  # noqa: E402

snd = ss.snd
base = ss.base
API = snd.UPDATE_API
with open(os.path.join(os.path.dirname(HERE), "src", "relay", "racecast-sender.py"), encoding="utf-8") as _fh:
    SOURCE = _fh.read()


def t_an_event_caps_the_offer_at_its_relays_release():
    cases = [
        (("2.0.0", False, None, "v2.1.0"), "2.1.0"),
        (("2.0.0", False, None, "v2.0.0"), None),
        (("2.1.0", False, None, "v2.0.0"), None),
        (("2.0.0", False, None, "v2.1.0-preview.main.abc1234"), None),
        (("2.0.0", True, "2.1.0", "v2.2.0"), "2.1.0"),
        (("2.0.0", True, "2.0.0", "v2.2.0"), None),
        (("2.0.0", True, None, "v2.2.0"), None),
        (("2.0.0", True, "dev", "v2.2.0"), None),
        (("2.0.0", True, "2.1.0-preview.main.abc1234", "v2.2.0"), None),
        (("2.0.0-preview.main.abc1234", False, None, "v2.0.0"), "2.0.0"),
        (("dev", False, None, "v2.1.0"), None),
        (("2.0.0", False, None, 'v2.1.0"'), None),
    ]
    for args, want in cases:
        assert snd.update_target(*args) == want, (args, snd.update_target(*args), want)


def t_each_kind_of_sender_updates_from_its_own_release_file():
    assert snd.update_asset(frozen=False, platform="ios") == "racecast-sender.py"
    assert snd.update_asset(frozen=False, platform="linux") == "racecast-sender.py"
    assert snd.update_asset(frozen=True, platform="win32") == "racecast-sender-windows.exe"
    assert snd.update_asset(frozen=True, platform="darwin") == "racecast-sender-macos"
    assert snd.update_asset(frozen=True, platform="linux") is None, "no release ships a frozen Linux sender"


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _GitHub:
    """GitHub's release API and its download, as one opener."""

    def __init__(self, tag="v2.1.0", body=None, digest=None, size=None, latest="v2.1.0"):
        self.body = sender_release.stamp(SOURCE, tag).encode() if body is None else body
        self.digest = "sha256:" + hashlib.sha256(self.body).hexdigest() if digest is None else digest
        self.size = len(self.body) if size is None else size
        self.tag, self.latest, self.seen = tag, latest, []

    def release(self):
        return {"tag_name": self.tag, "assets": [
            {"name": "racecast-sender.py", "browser_download_url": "https://example.invalid/dl/racecast-sender.py",
             "digest": self.digest, "size": self.size}]}

    def __call__(self, req, timeout):
        url = req.full_url
        self.seen.append(url)
        if url == API + "latest":
            return _Resp(json.dumps({"tag_name": self.latest}).encode())
        if url == API + "tags/" + self.tag:
            return _Resp(json.dumps(self.release()).encode())
        if url.startswith("https://example.invalid/dl/"):
            return _Resp(self.body)
        raise urllib.error.HTTPError(url, 404, "not found", {}, None)


def _target(text="old"):
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "racecast-sender.py")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(path, 0o700)
    return path


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def t_an_update_replaces_the_script_with_the_checked_release():
    hub, target = _GitHub(), _target()
    snd.install_update("2.1.0", hub, target, "racecast-sender.py")
    assert sender_release.release_of(_read(target)) == "2.1.0", "the release's script is in place"
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o700, "it keeps the file's mode"
    assert os.listdir(os.path.dirname(target)) == ["racecast-sender.py"], "no download is left over"


def t_a_download_that_does_not_match_its_release_changes_nothing():
    other = sender_release.stamp(SOURCE, "v2.1.0").encode()
    for hub, why in ((_GitHub(digest="sha256:" + "0" * 64), "checksum"),
                     (_GitHub(digest=""), "checksum"),
                     (_GitHub(size=10), "larger"),
                     (_GitHub(body=sender_release.stamp(SOURCE, "v2.0.9").encode()), "another release"),
                     (_GitHub(body=other.replace(b"import argparse", b"import argparse(")), "could not be installed")):
        target = _target()
        try:
            snd.install_update("2.1.0", hub, target, "racecast-sender.py")
        except snd.UpdateError as exc:
            assert why in str(exc), (why, str(exc))
        else:
            raise AssertionError("installed a download that fails its " + why)
        assert _read(target) == "old" and os.listdir(os.path.dirname(target)) == ["racecast-sender.py"], why

PREVIEW = "2.0.0-preview.main.abc1234"


class _PreviewHub(_GitHub):
    """GitHub with the rolling preview pre-release `preview-main` next to the latest release."""

    def __init__(self, stamped=PREVIEW, prerelease=True, **kw):
        super().__init__(tag="preview-main", body=sender_release.stamp(SOURCE, stamped).encode(), **kw)
        self.prerelease = prerelease

    def release(self):
        return dict(super().release(), prerelease=self.prerelease, name="Preview 2.0.0: main (abc1234)",
                    published_at="2026-12-19T14:40:24Z")

    def __call__(self, req, timeout):
        if req.full_url == snd.UPDATE_LIST:
            self.seen.append(req.full_url)
            stable = {"tag_name": "v1.15.0", "prerelease": False, "assets": self.release()["assets"]}
            mac_only = dict(self.release(), tag_name="preview-fix-x", assets=[
                dict(self.release()["assets"][0], name="racecast-sender-macos")])
            pr = dict(self.release(), tag_name="preview-pr-1622")
            return _Resp(json.dumps([self.release(), stable, mac_only, pr]).encode())
        return super().__call__(req, timeout)


def t_the_preview_list_names_the_previews_with_this_devices_file():
    hub = _PreviewHub()
    check = snd.UpdateCheck(opener=hub, current=PREVIEW, asset="racecast-sender.py", clock=lambda: 0.0)
    got = check.previews()
    assert got == {"rows": [{"tag": "preview-main", "title": "Preview 2.0.0: main (abc1234)",
                             "published": "2026-12-19T14:40:24Z"}], "failed": None, "joined": False}, \
        f"only dispatched pre-releases that carry this device's file, no PR preview: {got}"
    check.previews()
    assert hub.seen.count(snd.UPDATE_LIST) == 1, "the list is kept for a while instead of asked on every look"

    def offline(req, timeout):
        raise urllib.error.URLError("no network")

    got = snd.UpdateCheck(opener=offline, current=PREVIEW, asset="racecast-sender.py").previews()
    assert got["rows"] == [] and got["failed"] == "no network", got
    assert snd.UpdateCheck(opener=hub, current="dev", asset="racecast-sender.py").previews()["rows"] == [], \
        "a development copy installs nothing"


def t_a_preview_installs_its_checked_script_only_outside_an_event():
    hub, target, joined = _PreviewHub(), _target(), {"on": True}
    check = snd.UpdateCheck(event=lambda: (joined["on"], "2.0.0"), opener=hub, current="2.0.0",
                            asset="racecast-sender.py", target=target, tell=lambda _l: None)
    assert check.install("preview-main") == (False, "preview builds install outside an event only"), \
        "a joined sender installs no preview"
    assert _read(target) == "old" and not [u for u in hub.seen if "preview" in u], "no download in an event"
    assert check.previews() == {"rows": [], "failed": None, "joined": True} and hub.seen == [], \
        f"a joined sender asks its event, not GitHub: {hub.seen}"
    joined["on"] = False
    assert check.install("preview-main") == (True, "installed v" + PREVIEW), check.view()
    assert check.installed == PREVIEW and sender_release.release_of(_read(target)) == PREVIEW


def t_a_preview_that_is_no_checked_preview_changes_nothing():
    for hub, tag, why in ((_PreviewHub(prerelease=False), "preview-main", "no preview build"),
                          (_PreviewHub(stamped="2.0.0"), "preview-main", "no preview build"),
                          (_PreviewHub(digest="sha256:" + "0" * 64), "preview-main", "checksum"),
                          (_PreviewHub(), "v2.1.0", "no preview build"),
                          (_PreviewHub(), "preview-x/../../latest", "no preview build"),
                          (_PreviewHub(), "preview-pr-1622", "no preview build")):
        target = _target()
        try:
            snd.install_preview(tag, hub, target, "racecast-sender.py")
        except Exception as exc:  # noqa: BLE001  the kind is part of the assertion
            assert isinstance(exc, snd.UpdateError) and why in str(exc), (why, repr(exc))
            if not tag.startswith("preview-main"):
                assert hub.seen == [], f"a tag that names no preview asks GitHub nothing: {hub.seen}"
        else:
            raise AssertionError("installed a preview that fails: " + why)
        assert _read(target) == "old" and os.listdir(os.path.dirname(target)) == ["racecast-sender.py"], why


def t_the_check_says_when_a_preview_runs():
    assert snd.UpdateCheck(opener=_GitHub(), current=PREVIEW, asset="racecast-sender.py").view()["preview"] is True
    assert snd.UpdateCheck(opener=_GitHub(), current="2.0.0", asset="racecast-sender.py").view()["preview"] is False


def t_only_the_drivers_own_browser_lists_and_installs_previews():
    dash = snd.Dashboard(snd.DashboardFeed(base._Queue(0)), port=0, path=ss._settings_file())
    hub, target, done = _PreviewHub(), _target(), threading.Event()
    dash.update = snd.UpdateCheck(opener=hub, current="2.0.0", asset="racecast-sender.py", target=target,
                                  tell=lambda _l: None)
    dash.on_updated = lambda version: done.set()
    try:
        dash.serve(lan=False)
        port = dash.server.server_address[1]
        st, answer = ss._request("GET", port, "/previews")
        assert st == 200 and [r["tag"] for r in answer["rows"]] == ["preview-main"], (st, answer)
        assert ss._request("POST", port, "/update", body={"tag": "preview-main"})[0] == 403, "no run token"
        st, answer = ss._request("POST", port, "/update", body={"tag": "preview-main"},
                                 headers={"X-Sender-Token": dash.run_token})
        assert st == 200 and answer == {"ok": True}, (st, answer)
        assert done.wait(10), "the run ends once the preview is in place"
        assert sender_release.release_of(_read(target)) == PREVIEW
    finally:
        dash.close()
    dash = snd.Dashboard(snd.DashboardFeed(base._Queue(0)), port=0, path=ss._settings_file())
    hub = _PreviewHub()
    dash.update = snd.UpdateCheck(event=lambda: (True, "2.0.0"), opener=hub, current="2.0.0",
                                  asset="racecast-sender.py", target=_target(), tell=lambda _l: None)
    try:
        dash.serve(lan=False)
        port = dash.server.server_address[1]
        assert ss._request("GET", port, "/previews")[1] == {"rows": [], "failed": None, "joined": True}
        st, answer = ss._request("POST", port, "/update", body={"tag": "preview-main"},
                                 headers={"X-Sender-Token": dash.run_token})
        assert st == 400 and "outside an event" in str(answer), (st, answer)
        assert hub.seen == [], f"a joined sender's dashboard asks GitHub nothing: {hub.seen}"
    finally:
        dash.close()


def t_windows_moves_the_running_program_aside_and_removes_it_later():
    folder = tempfile.mkdtemp()
    target, new = os.path.join(folder, "racecast-sender.exe"), os.path.join(folder, "new")
    for path, text in ((target, "running"), (new, "update")):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    snd.swap_in(new, target, platform="win32", frozen=True)
    assert _read(target) == "update" and _read(snd.old_copy(target)) == "running", \
        "the running program is renamed aside, not overwritten"
    script, new = os.path.join(folder, "racecast-sender.py"), os.path.join(folder, "new2")
    for path, text in ((script, "running"), (new, "update")):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    os.remove(snd.old_copy(target))
    snd.swap_in(new, script, platform="win32", frozen=False)
    assert _read(script) == "update" and not os.path.exists(snd.old_copy(target)), "a script is replaced in place"


def t_the_restart_runs_the_same_command_without_a_second_browser():
    cmd = snd.restart_command(["--update", "--url", "U", "--code", "C"], frozen=False, executable="py",
                              target="/x/racecast-sender.py")
    assert cmd == ["py", "/x/racecast-sender.py", "--url", "U", "--code", "C", "--no-browser"], cmd
    cmd = snd.restart_command(["--no-browser"], frozen=True, target="/x/racecast-sender")
    assert cmd == ["/x/racecast-sender", "--no-browser"], cmd
    cmd = snd.restart_command(["--code", "OLD", "--url", "U"], frozen=True, target="/x/s", code="NEW")
    assert cmd == ["/x/s", "--code", "NEW", "--url", "U", "--no-browser"], "the restart sends with the current code"
    assert snd.restart_command(["--code=OLD"], frozen=True, target="/x/s", code="NEW")[1] == "--code=NEW"
    assert snd.restart_hint("ios") == "Tap the up arrow, then the keyboard's return key, to start it again.", \
        "the terminal has no >_ to tap"
    assert snd.restart_hint("win32") == snd.restart_hint("darwin") == "Run the start command again."


def t_a_development_copy_never_asks_github():
    hub = _GitHub()
    check = snd.UpdateCheck(opener=hub, current="dev", asset="racecast-sender.py")
    assert not check.enabled and check.view()["available"] is None
    assert not snd.UpdateCheck(opener=hub, current="2.0.0", asset="racecast-sender.py", enabled=False).enabled
    assert hub.seen == []


def t_the_check_says_once_what_is_out_and_installs_it_on_request():
    hub, target, told = _GitHub(), _target(), []
    joined = {"on": False, "relay": None}
    check = snd.UpdateCheck(event=lambda: (joined["on"], joined["relay"]), opener=hub, current="2.0.0",
                            asset="racecast-sender.py", target=target, tell=told.append)
    check.check_once()
    view = check.view()
    assert view["available"] == "2.1.0" and view["source"] == "github", view
    check.announce("Settings, Sender installs it")
    check.announce("Settings, Sender installs it")
    assert told == ["racecast-sender v2.1.0 is out: Settings, Sender installs it"], told
    joined.update(on=True, relay="2.0.0")
    assert check.view()["available"] is None, "the event runs 2.0.0, so the sender stays"
    joined.update(relay="2.1.0")
    assert check.install() == (True, "installed v2.1.0") and check.installed == "2.1.0"
    assert sender_release.release_of(_read(target)) == "2.1.0"


def t_a_failed_check_or_install_keeps_the_sender_and_says_why():
    def offline(req, timeout):
        raise urllib.error.URLError("no network")

    told = []
    check = snd.UpdateCheck(opener=offline, current="2.0.0", asset="racecast-sender.py", tell=told.append)
    check.check_once()
    assert check.view()["failed"] == "no network" and check.view()["available"] is None, check.view()
    target = _target()
    check = snd.UpdateCheck(opener=_GitHub(digest=""), current="2.0.0", asset="racecast-sender.py",
                            target=target, tell=told.append)
    check.check_once()
    ok, message = check.install()
    assert not ok and "checksum" in message and check.view()["state"] == "failed", (ok, message)
    assert _read(target) == "old" and told[-1].startswith("The update failed"), told


def t_only_the_drivers_own_browser_starts_an_update():
    dash = snd.Dashboard(snd.DashboardFeed(base._Queue(0)), port=0, path=ss._settings_file())
    hub, target, done = _GitHub(), _target(), threading.Event()
    dash.update = snd.UpdateCheck(opener=hub, current="2.0.0", asset="racecast-sender.py", target=target,
                                  tell=lambda _l: None)
    dash.update.check_once()
    dash.on_updated = lambda version: done.set()
    try:
        dash.serve(lan=False)
        port = dash.server.server_address[1]
        assert ss._request("POST", port, "/update", body={})[0] == 403, "no run token, no update"
        assert ss._request("POST", port, "/update", body={}, headers={
            "X-Sender-Token": dash.run_token, "Origin": "http://evil.example"})[0] == 403, "a foreign page cannot"
        st, answer = ss._request("POST", port, "/update", body={}, headers={"X-Sender-Token": dash.run_token})
        assert st == 200 and answer == {"ok": True}, (st, answer)
        assert done.wait(10), "the run ends once the update is in place"
        assert sender_release.release_of(_read(target)) == "2.1.0"
    finally:
        dash.close()


class _Once:
    """A stop event that lets a loop run one round."""

    def __init__(self):
        self.rounds = 0

    def is_set(self):
        self.rounds += 1
        return self.rounds > 1

    def wait(self, _timeout):
        return True


def t_a_joined_sender_asks_its_event_not_github():
    hub = _GitHub()
    joined = {"on": True}
    check = snd.UpdateCheck(event=lambda: (joined["on"], "2.1.0"), opener=hub, current="2.0.0",
                            asset="racecast-sender.py", tell=lambda _l: None)
    check.run(_Once(), "Settings, Sender installs it")
    assert hub.seen == [], "in an event only the event's release counts"
    assert check.view()["available"] == "2.1.0", check.view()
    joined["on"] = False
    check.run(_Once(), "Settings, Sender installs it")
    assert hub.seen == [API + "latest"], "after the event the sender asks GitHub again"


def t_a_github_failure_in_an_event_is_no_update_failure():
    def offline(req, timeout):
        raise urllib.error.URLError("no network")

    joined = {"on": False}
    check = snd.UpdateCheck(event=lambda: (joined["on"], "2.0.0"), opener=offline, current="2.0.0",
                            asset="racecast-sender.py", tell=lambda _l: None)
    check.check_once()
    joined["on"] = True
    assert check.view()["failed"] is None, "the event, not GitHub, says what to install"


def t_the_run_names_the_event_it_sends_to():
    poll = object()
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:a.b", say=lambda _l: None)
    assert snd.run_event(up, poll) == ("https://h/console/drive/ingest", "D1:a.b", poll)
    assert snd.run_event(up, None) is None, "no Race Control poll, no event"
    probe = snd.Uploader("https://h/console/probe/ingest", "KEY", "Car 7", say=lambda _l: None)
    assert snd.run_event(probe, poll) is None, "a probe run joins no event"
    assert snd.run_event(snd.EventSwitch(say=lambda _l: None, tell=lambda _l: None), poll) is None


def t_an_outdated_protocol_points_at_the_updater():
    told = []
    up = snd.Uploader("http://x/ingest", code="D1:a.b", say=lambda _l: None, tell=told.append,
                      opener=lambda req, timeout: _Resp(b'{"ok": true, "sender": %d}' % (snd.PROTOCOL + 1)))
    up.update_how = "Settings, Sender installs it"
    up.put(b"p")
    up.post_once()
    assert told[-1] == "A newer racecast-sender is out: Settings, Sender installs it", told


def _relay(answer):
    def opener(req, timeout):
        if answer is None:
            raise urllib.error.URLError("refused")
        if isinstance(answer, int):
            raise urllib.error.HTTPError(req.full_url, answer, "refused", {}, None)
        return _Resp(json.dumps(answer).encode())
    return opener


def _update_now(relay, args=None, latest="v2.1.0"):
    hub, target, told = _GitHub(latest=latest), _target(), []
    if args is None:
        args = type("A", (), {"url": "https://h/console/drive/ingest?i=x", "code": "D1:a.b"})()

    def make(**kw):
        return snd.UpdateCheck(opener=hub, current="2.0.0", asset="racecast-sender.py", target=target,
                               tell=told.append, **kw)

    saved = snd._tell
    snd._tell = told.append
    try:
        code = snd._update_now(args, make_check=make, poll_opener=_relay(relay))
    finally:
        snd._tell = saved
    return code, told, _read(target), hub


def t_update_from_the_terminal_takes_the_events_release():
    code, told, text, hub = _update_now({"state": "approved", "release": "2.1.0"}, latest="v2.2.0")
    assert code == 0 and sender_release.release_of(text) == "2.1.0", (code, told)
    assert API + "latest" not in hub.seen, "the event caps the release"


def t_update_from_the_terminal_says_when_the_event_does_not_answer():
    code, told, text, _hub = _update_now(None)
    assert code == 1 and text == "old", (code, told)
    assert any("did not answer" in line for line in told), told


def t_update_from_the_terminal_says_when_the_event_names_no_release():
    code, told, text, _hub = _update_now({"state": "approved", "release": "dev"})
    assert code == 0 and text == "old", (code, told)
    assert any("names no release" in line for line in told), told


def t_the_updated_sender_starts_with_the_current_code():
    ran, told = [], []
    saved = snd.relaunch, snd._tell
    snd.relaunch, snd._tell = (lambda command: ran.append(command) or True), told.append
    try:
        assert snd._start_updated("2.1.0", ["--code", "D1:old.x"], code="D1:new.y") == 0
    finally:
        snd.relaunch, snd._tell = saved
    assert ran and ran[0][-3:] == ["--code", "D1:new.y", "--no-browser"], ran
    assert told == ["Updated to v2.1.0: the sender starts again"], told


def t_an_updated_sender_that_did_not_start_says_how():
    told = []

    def fail(command):
        raise OSError("no console")
    saved = snd.relaunch, snd.restart_hint, snd._tell, snd._say
    snd.relaunch, snd.restart_hint, snd._tell, snd._say = fail, (lambda: "Tap the up arrow."), told.append, told.append
    try:
        assert snd._start_updated("2.1.0", [], code=None) == 0
    finally:
        snd.relaunch, snd.restart_hint, snd._tell, snd._say = saved
    assert told[-1] == "Updated to v2.1.0, but it did not start. Tap the up arrow.", told


def t_a_joined_event_points_at_the_updater_too():
    made = []

    class _Up:
        url, code, ended = "https://h/console/drive/ingest", "D1:a.b", None

        def __init__(self, url, **kw):
            made.append(self)

        def run(self, stop):
            stop.wait(5)

    class _Poll:
        def __init__(self, *a):
            pass

        def poll_once(self):
            pass

        def view(self):
            return {"state": "unknown"}

    switch = snd.EventSwitch(say=lambda _l: None, tell=lambda _l: None, uploader=_Up, poll=_Poll)
    switch.update_how = "Settings, Sender installs it"
    switch.join("https://h/console/drive/ingest", "D1:a.b")
    try:
        assert made[0].update_how == "Settings, Sender installs it", vars(made[0])
    finally:
        switch.close()


def t_update_from_the_terminal_says_when_the_event_refuses_the_code():
    for status in (403, 410):
        code, told, text, _hub = _update_now(status)
        assert code == 1 and text == "old", (status, code, told)
        assert any("invite page" in line for line in told) and not any("did not answer" in line for line in told), told


def t_the_updated_sender_lets_its_page_read_that_it_is_in_place():
    slept = []
    snd.hold_for_page(sleep=slept.append)
    assert slept == [snd.UPDATED_SHOW_S] and snd.UPDATED_SHOW_S >= 2, "the page polls each second: %s" % slept
    src = inspect.getsource(snd._main)
    body = src[src.index("def restart(version):"):src.index("dash.on_updated = restart")]
    assert "hold_for_page()" in body and body.index("hold_for_page()") < body.index("stop.set()"), \
        "the run ends after the page read that the update is in place"


def t_the_updated_sender_starts_itself_on_an_iphone_and_on_windows():
    ran = []
    def run_copy(command):
        ran.append(("copy", command))
    def popen(command, env=None, creationflags=0):
        ran.append(("console", command, creationflags, (env or {}).get("PYINSTALLER_RESET_ENVIRONMENT")))
    assert snd.relaunch(["py", "/x/s.py", "--no-browser"], platform="ios", environ={}, run_copy=run_copy,
                        popen=popen) is True
    assert snd.relaunch(["C:/x/s.exe", "--no-browser"], platform="win32", environ={}, popen=popen) is True
    assert ran == [("copy", ["py", "/x/s.py", "--no-browser"]),
                   ("console", ["C:/x/s.exe", "--no-browser"], snd.NEW_CONSOLE, "1")], \
        "a-Shell runs the copy in this process, Windows in a console of its own: %s" % ran
    assert snd.NEW_CONSOLE == 0x10


def t_the_copy_runs_in_this_process_with_this_runs_arguments():
    with tempfile.TemporaryDirectory() as d:
        script = os.path.join(d, "racecast-sender.py")
        with open(script, "w", encoding="utf-8") as f:
            f.write("def main(argv=None):\n    return argv\n"
                    "if __name__ == '__main__':\n    raise SystemExit('ran as a script')\n")
        got = snd._run_copy(["py", script, "--code", "C", "--no-browser"])
        assert got == ["--code", "C", "--no-browser"], "the copy's main gets this run's arguments: %s" % got


def t_the_page_names_no_steps_since_the_sender_starts_itself():
    assert "restart_hint" not in inspect.getsource(snd.UpdateCheck.view), "the view carries no restart steps"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
