#!/usr/bin/env python3
"""What `racecast update` does with the running parts of this install: refuse while a program
may be live, stop them before the swap, start them from the new binary after it.
After the swap this process must not import anything new: a frozen build reads lazy imports
from the swapped executable, so every module used here is imported up front."""
import json
import os
import subprocess
import sys
import time
import urllib.error

import http_util
import services
import simulcast

SWAPPING = "RACECAST_UPDATE_SWAPPING"   # set for children while the old files must stay
FINISH = "_update-finish"          # hidden verbs of the new binary
RESUME_SIMULCAST = "_update-simulcast"
LOG_FILE = "update.log"
QUIT_WAIT_S = 30 * 60              # an AI analysis in the Control Center may finish first
CLEANUP_WAIT_S = 60


def process_path(pid, platform=None, run=subprocess.run):
    """The executable file of `pid`, "" when the OS does not tell."""
    platform = sys.platform if platform is None else platform
    try:
        if platform.startswith("win"):
            return _windows_process_path(int(pid))
        if platform.startswith("linux"):
            return os.readlink(f"/proc/{int(pid)}/exe").removesuffix(" (deleted)")
        out = run(["ps", "-o", "comm=", "-p", str(int(pid))], capture_output=True, text=True,
                  errors="replace", timeout=5)
        return out.stdout.strip()
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return ""


def _windows_process_path(pid):
    import ctypes.wintypes
    wintypes = ctypes.wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel32.QueryFullProcessImageNameW.argtypes = (
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))
    handle = kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        buf = ctypes.create_unicode_buffer(size.value)
        ok = kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size))
        return buf.value if ok else ""
    finally:
        kernel32.CloseHandle(handle)


def live_reason(*, relay, active_profile, streams, simulcast, outputs, obs_note, obs_running,
                part_live):
    """Why an update could cut a live program or lose the relay's place, "" when it cannot.
    `relay` is relay_status_data(), `outputs` OBS's stream or recording state (None unknown)."""
    if streams:
        return "static streams are serving feeds. Stop them first: racecast streams stop"
    if simulcast and simulcast.get("publishing"):
        return "OBS streams to YouTube and Twitch. End the stream first"
    if outputs is True:
        return "OBS is streaming or recording. Stop that first"
    if outputs is None and (obs_running or part_live):
        return ("could not read whether OBS is streaming or recording"
                + (f" ({obs_note})" if obs_note else "")
                + ". Close OBS, or fix its WebSocket connection, and retry")
    if relay["alive"]:
        if relay.get("mode") == "simulation":
            return "a simulation relay is running. Stop it first"
        if not relay.get("http_ok"):
            return ("the relay is still starting. Wait for it and retry" if relay.get("starting")
                    else "the relay does not answer. Restart or stop it first")
        if relay.get("profile") and active_profile and relay["profile"] != active_profile:
            return (f"the relay runs under the profile {relay['profile']}, but {active_profile} "
                    "is active. Stop the relay first")
    return ""


def ui_environ(environ, env_file_keys):
    """`environ` for the restarted Control Center: what the .env sets is read afresh, and the
    profile of this one command does not stick."""
    drop = set(env_file_keys) | {"RACECAST_PROFILE"}
    return {k: v for k, v in environ.items() if k not in drop}


class Services:
    """The running parts of one install. `host` is the racecast module."""

    def __init__(self, host):
        self.host = host
        self.relay_args = None      # None: the relay did not run
        self.simulcast = False
        self.env = None
        self.ui_port = 0            # of a running Control Center of this install

    def refusal(self):
        return self.host._update_live_reason()

    def stop(self):
        """Stop the simulcast service and the relay. Raises RuntimeError when one stays."""
        host = self.host
        self.env = dict(host._frozen_child_env() or os.environ, **{SWAPPING: "1"})
        self.ui_port = host._own_ui_port()
        base = host._runtime_base_dir()
        relay = host._relay_is_alive()
        resume = host._restart_resume_args([])[0] if relay else None
        if simulcast.client_status(base) is not None:
            self.simulcast = True
            if not host._stop_simulcast() or not simulcast.wait_gone(base, 10):
                raise RuntimeError("the simulcast service did not stop")
        if relay:
            self.relay_args = resume
            try:
                host.relay_stop([])
            except SystemExit as exc:
                raise RuntimeError("the relay did not stop") from exc
            if host._relay_is_alive():
                raise RuntimeError("the relay did not stop")

    def _call(self, exe, *args):
        sys.stdout.flush()
        try:
            return subprocess.call([exe, *args], env=self.env, stdin=subprocess.DEVNULL)
        except OSError as exc:
            print(f"  {os.path.basename(exe)}: {exc}")
            return 1

    def check(self, exe, *args):
        """True when `exe` runs on this machine and accepts `args` (default --version)."""
        try:
            return subprocess.run([exe, *(args or ("--version",))], env=self.env or self.host._frozen_child_env(),
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                  **services.no_window_kwargs()).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def start(self, exe):
        """Start from `exe` what stop() stopped. False when the relay did not come up."""
        if self.relay_args is not None and not self.host._relay_is_alive():
            code = self._call(exe, "relay", "start", *self.relay_args)
            if code != 0 or not self.host._relay_is_alive():
                return False
        if self.simulcast and self._call(exe, RESUME_SIMULCAST) != 0:
            print("  WARNING: the simulcast service did not start. `racecast relay restart` "
                  "starts it.")
        return True

    def stop_started(self, exe):
        """Clear what a failed start() of `exe` left running, before the old binary returns."""
        if self.host._relay_is_alive():
            self._call(exe, "relay", "stop")

    def finish(self, exe):
        """Hand the rest to the new binary: it restarts the Control Center and deletes the old
        files once this process and the old Control Center are gone."""
        port = self.ui_port
        self.env.pop(SWAPPING, None)
        args = ["--wait", str(os.getpid())] + (["--ui-port", str(port)] if port else [])
        if not self.check(exe, FINISH, "--check"):      # a version from before this verb
            if port:
                print("Quit and reopen the Control Center to use the new version.")
            return
        env = ui_environ(self.env, self.host._read_env_file())
        log_path = os.path.join(self.host._ui_app_log_dir(), LOG_FILE)
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, "ab") as log:
                subprocess.Popen([exe, FINISH, *args], env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT,
                                 **services.spawn_kwargs(os.name))
        except OSError as exc:
            print(f"  WARNING: could not restart the Control Center ({exc}). Quit and reopen it.")
            return
        if port:
            print("The Control Center restarts now.")


def quit_ui(port, wait_s=QUIT_WAIT_S, post=None, clock=time.monotonic, sleep=time.sleep):
    """Stop the Control Center on `port`; a busy one (409) is asked again until `wait_s`."""
    post = post or (lambda url: http_util.post_json(url, {}, timeout=10))
    end = clock() + wait_s
    while True:
        try:
            post(f"http://127.0.0.1:{port}/api/quit")
            return True
        except urllib.error.HTTPError as exc:
            if exc.code != 409:
                return False
        except (OSError, json.JSONDecodeError):
            return True          # nobody answers any more
        if clock() >= end:
            return False
        sleep(5)


def wait_until(done, wait_s, clock=time.monotonic, sleep=time.sleep):
    end = clock() + wait_s
    while not done():
        if clock() >= end:
            return False
        sleep(0.5)
    return True


def finish_main(args, *, home, ui_argv, cleanup, port_free, log=print):
    """The new binary's last step (`_update-finish`). Returns an exit code."""
    if args == ["--check"]:
        return 0
    opts = dict(zip(args[::2], args[1::2], strict=True))
    pid, port = int(opts["--wait"]), int(opts.get("--ui-port") or 0)
    if not wait_until(lambda: not services.pid_alive(pid), 30):
        log(f"update: PID {pid} is still running")
    code = 0
    if port:
        time.sleep(3)            # the page still reads the end of the update's output
        if quit_ui(port) and wait_until(lambda: port_free(port), 60):
            subprocess.Popen(ui_argv, cwd=home, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             **services.spawn_kwargs(os.name))
            log("update: Control Center restarted")
        else:
            log("update: the Control Center did not stop. Quit and reopen it")
            code = 1
    if not wait_until(cleanup, CLEANUP_WAIT_S):
        log("update: an old program file is still in use; the next start deletes it")
    return code
