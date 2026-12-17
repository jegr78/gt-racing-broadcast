#!/usr/bin/env python3
"""The sender's update check and its installation (#1600).
Run: python3 tests/test_sender_update.py"""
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
    os.chmod(path, 0o750)
    return path


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def t_an_update_replaces_the_script_with_the_checked_release():
    hub, target = _GitHub(), _target()
    snd.install_update("2.1.0", hub, target, "racecast-sender.py")
    assert sender_release.release_of(_read(target)) == "2.1.0", "the release's script is in place"
    if os.name != "nt":
        assert stat.S_IMODE(os.stat(target).st_mode) == 0o750, "it keeps the file's mode"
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
    for platform, hint in (("ios", "tap >_"), ("win32", "in the terminal")):
        assert snd.relaunch(["x"], platform=platform) is False, platform
        assert hint in snd.restart_hint(platform), platform
    assert snd.restart_hint("darwin") == "" and snd.restart_hint("linux") == ""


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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
