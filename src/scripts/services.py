"""Manage spawned background services (relay, streams) via a PID file + log file.
Pure decision logic (read_pid, pid_alive, status_line) is separated from process
side effects (start_detached, stop_pid, tail) so it unit-tests without spawning."""
import os, signal, subprocess, sys, time

import simulation


def read_pid(pid_path):
    """Int PID stored in pid_path, or None if missing/empty/garbage."""
    try:
        with open(pid_path) as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def spawn_kwargs(os_name):
    """Popen kwargs that launch a background daemon detached from our console per OS.

    Windows: CREATE_NO_WINDOW, NOT DETACHED_PROCESS. The frozen onefile relay is a
    two-process tree: the PyInstaller bootloader spawns the real app as a child.
    Under DETACHED_PROCESS the bootloader has NO console, so when it starts the
    inner app Windows allocates a FRESH, VISIBLE console for it that stays open for
    the entire event (the relay never exits). CREATE_NO_WINDOW instead gives the
    bootloader a HIDDEN console that the inner process inherits, so no window. The
    daemon still outlives us (Windows processes are independent) and
    CREATE_NEW_PROCESS_GROUP keeps it from catching the parent terminal's Ctrl+C.
    Mirrors no_window_kwargs' flag; kept separate because daemons also need the
    process-group isolation that one-shot probes do not."""
    if os_name == "posix":
        return {"start_new_session": True}
    if os_name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        return {"creationflags": CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP}
    return {}


def no_window_kwargs(os_name=None):
    """Popen/run kwargs that stop a console child from flashing its own terminal
    window on Windows. A frozen --windowed app (racecast-ui.exe) has NO console, so
    every console subprocess it spawns, such as tasklist, the tailscale CLI or the
    sibling racecast.exe, otherwise pops a transient terminal window, and the Control
    Center's 2-3 s status poll did it continuously (#23). CREATE_NO_WINDOW gives the
    child a hidden console instead; children of such a process inherit that hidden
    console, so applying it at the job root suppresses the whole tree. Harmless
    when a console already exists, and a no-op (empty kwargs) off Windows so the
    same call site stays cross-platform."""
    os_name = os.name if os_name is None else os_name
    if os_name == "nt":
        CREATE_NO_WINDOW = 0x08000000
        return {"creationflags": CREATE_NO_WINDOW}
    return {}


# The single source of truth: every spawn site imports this (relay scripts add
# src/scripts to sys.path; scripts/ siblings import it directly).
def external_tool_env(frozen=None, environ=None):
    """Environment for spawning an EXTERNAL native tool (yt-dlp, streamlink,
    ffmpeg, deno, the tailscale CLI) from a possibly PyInstaller-frozen process.

    The onefile bootloader prepends its private _MEIPASS extraction dir to
    LD_LIBRARY_PATH (DYLD_LIBRARY_PATH on macOS) so the BUNDLED interpreter finds
    its own shared libs. An external tool that links the SYSTEM libraries, such as
    yt-dlp or streamlink running under the system Python, whose _ssl needs the system
    libcrypto, then mis-loads our older bundled libcrypto and dies with
    "version `OPENSSL_x.y.z' not found". Strip every PyInstaller extraction dir from
    the path, this process's _MEIPASS AND any parent's: a frozen Control Center that
    re-invokes the frozen binary leaves the PARENT's _MEIPASS on the child's
    LD_LIBRARY_PATH, and the bootloader's <VAR>_ORIG points at THAT, so merely
    restoring _ORIG reintroduces a bundled libcrypto. Keep any genuinely external
    entries; drop the var when nothing remains. Returns None when not frozen, so the
    caller inherits os.environ unchanged and dev/source runs stay untouched."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    if not frozen:
        return None
    env = dict(os.environ if environ is None else environ)
    meipass = getattr(sys, "_MEIPASS", "")
    meipass = os.path.normpath(meipass) if meipass else ""
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        if var not in env:
            continue
        kept = []
        for part in env[var].split(os.pathsep):
            norm = os.path.normpath(part) if part else ""
            if not part or os.path.basename(norm).startswith("_MEI"):
                continue
            if meipass and norm == meipass:
                continue
            kept.append(part)
        if kept:
            env[var] = os.pathsep.join(kept)
        else:
            env.pop(var, None)
    return env


def daemon_bundle_env(env, bundle_dir, os_name=None):
    """Copy of *env* with the temp dir pointed at *bundle_dir*.

    A frozen onefile daemon unpacks src/ into the OS temp dir and reads from it
    for its whole life, but every OS reaps that dir on a schedule without
    checking whether anything is still using it (macOS after 3 days, Linux
    after 10). A relay left running between two events therefore loses its HUD
    pages while looking perfectly healthy.

    The bootloader honours TMPDIR/TMP/TEMP and reads them BEFORE Python starts,
    which is why this can only be done for a child we spawn, never for ourselves
    after the fact. It is free here: the child is starting anyway and unpacks
    exactly once either way.

    An empty bundle_dir returns the environment unchanged, so a source run keeps
    the OS default.
    """
    if not bundle_dir:
        return env
    out = dict(env)
    for var in (("TMP", "TEMP") if (os_name or os.name) == "nt" else ("TMPDIR",)):
        out[var] = bundle_dir
    return out


BUNDLE_PRUNE_MIN_AGE_S = 120


BUNDLE_HOLD_NAME = ".racecast-live"


class _BundleHold:
    """Holds this process's marker file; `fd` stays open until the process ends."""

    fd = None

    def take(self, path):
        self.fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(self.fd, str(os.getpid()).encode("ascii"))

    def drop(self):
        os.close(self.fd)
        self.fd = None


_bundle_hold = _BundleHold()


def hold_bundle(meipass=None):
    """Mark this frozen process's bundle dir as live until the process ends: a file
    kept open, which names its PID for whoever reads it. No-op in a source run."""
    meipass = getattr(sys, "_MEIPASS", "") if meipass is None else meipass
    if not meipass or _bundle_hold.fd is not None:
        return
    try:
        _bundle_hold.take(os.path.join(meipass, BUNDLE_HOLD_NAME))
    except OSError:
        pass  # an unwritable bundle dir must not stop the command


def _bundle_held(path):
    """True while a process keeps the bundle dir's marker open: Windows refuses to
    delete an open file. A marker nobody holds is removed."""
    try:
        os.remove(os.path.join(path, BUNDLE_HOLD_NAME))
    except FileNotFoundError:
        return False
    except OSError:
        return True
    return False


def prune_bundle_dirs(bundle_dir, os_name=None, rename=os.rename, now=None, held=None):
    """Windows: remove the _MEI* extraction dirs that force-killed daemons left in
    *bundle_dir*. A dir whose hold_bundle marker a process still holds open is never
    touched. A dir is renamed aside first, which Windows refuses while a file in it is
    open; loaded DLLs alone do not refuse it. A dir younger than BUNDLE_PRUNE_MIN_AGE_S
    is skipped: a sibling still unpacking has no marker yet. Returns the count."""
    if (os_name or os.name) != "nt":
        return 0
    import shutil
    now = time.time() if now is None else now
    held = held or _bundle_held
    removed = 0
    try:
        names = os.listdir(bundle_dir)
    except OSError:
        return 0
    for name in names:
        path = os.path.join(bundle_dir, name)
        if not name.startswith("_MEI") or not os.path.isdir(path):
            continue
        try:
            age = now - os.path.getmtime(path)  # read first: the marker probe touches the dir
        except OSError:
            continue
        if held(path):
            continue
        if not name.endswith(".stale"):         # a .stale dir is already set aside
            if age < BUNDLE_PRUNE_MIN_AGE_S:
                continue
            try:
                rename(path, path + ".stale")
            except OSError:
                continue
            path += ".stale"
        shutil.rmtree(path, ignore_errors=True)
        removed += 1
    return removed


def stop_commands(os_name, pid, force):
    """argv to stop a PID on Windows (taskkill), or None where POSIX signals apply.
    /T kills the child tree, so the relay's streamlink/yt-dlp children are not
    orphaned. The non-force form asks first (WM_CLOSE); console children usually
    ignore it, so stop_pid() falls through to the force form after the timeout."""
    if os_name != "nt":
        return None
    if force:
        return ["taskkill", "/F", "/T", "/PID", str(pid)]
    return ["taskkill", "/PID", str(pid)]


def pid_alive(pid):
    """True iff a process with this PID currently exists."""
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        return _pid_alive_windows(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _pid_alive_windows(pid):
    """ctypes probe: os.kill(pid, 0) is NOT safe on Windows, where any signal other
    than CTRL_C/CTRL_BREAK unconditionally TerminateProcess()es the target."""
    import ctypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    ERROR_ACCESS_DENIED = 5
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = ctypes.c_void_p
    k32.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k32.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    k32.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        return ctypes.get_last_error() == ERROR_ACCESS_DENIED  # exists, no access
    try:
        code = ctypes.c_ulong()
        if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == STILL_ACTIVE
    finally:
        k32.CloseHandle(handle)


def status_line(name, pid, alive, extra=""):
    """One formatted line: 'relay          RUNNING (pid 1234)  <extra>'.
    Pad width 14 keeps the longest name (e.g. 'streams:53002') aligned."""
    state = f"RUNNING (pid {pid})" if alive else "stopped"
    return f"{name:<14} {state}  {extra}".rstrip()


BOOT_LOG_CAP = 256 * 1024   # bytes; a larger boot log moves to <name>.1 at the next start


def open_boot_log(path, cap=BOOT_LOG_CAP, now=time.time):
    """Open a daemon's boot log (raw stdout/stderr) for appending, ready for a new
    start. Every start appends to the same file, so its mtime never ages and
    prune_old_logs never deletes it: past `cap` it moves to <path>.1 first
    (best-effort; a held file stays in place). A stamped "=== start ... ===" header
    then separates this start's output from older starts'."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        if os.path.getsize(path) > cap:
            os.replace(path, path + ".1")
    except OSError:
        pass   # absent (first start) or held open: keep appending
    fh = open(path, "ab")  # noqa: SIM115  returned: the caller's `with` closes it
    stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now()))
    fh.write(f"=== start {stamp} ===\n".encode("ascii"))
    fh.flush()
    return fh


def start_detached(argv, log_path, pid_path, env=None):
    """Spawn argv detached, stdout/stderr -> log_path, write pid_path. Returns PID.
    Caller must verify it is not already running first.
    env: optional full environment dict for the child (defaults to inherited)."""
    os.makedirs(os.path.dirname(pid_path), exist_ok=True)
    kwargs = spawn_kwargs(os.name)
    # Open the log in a `with` so the parent's fd is closed after Popen dups it
    # into the child, avoiding a parent-side fd leak that would also pin the file.
    with open_boot_log(log_path) as log:
        proc = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, env=env, **kwargs)
    with open(pid_path, "w") as fh:
        fh.write(str(proc.pid))
    return proc.pid


def _reap_zombie(pid):
    """Attempt waitpid(WNOHANG) to reap a zombie child; silently ignore if not our child."""
    if os.name != "posix":
        return
    try:
        os.waitpid(pid, os.WNOHANG)
    except ChildProcessError:
        pass  # not our child, nothing to reap
    except OSError:
        pass  # already reaped or gone


def looks_like_relay(probe_output, windows=False):
    """True iff a ps/tasklist probe line describes our relay daemon: the frozen
    binary running `relay run`, or python running racecast-feeds.py. Guards a
    stale/recycled PID file from making stop_pid signal an unrelated process,
    mirroring stop-streams.py's looks_like_feed. On Windows tasklist returns only
    the image name (no argv), so we accept the binary and the python host."""
    text = probe_output.lower()
    if "racecast-feeds" in text:              # repo mode: python racecast-feeds.py
        return True
    if "relay" in text and "run" in text:     # frozen: racecast relay run
        return True
    if windows:
        return "racecast.exe" in text or "python" in text
    return False


def _pid_probe(pid):
    """(ok, text) for `pid`: the full command line on POSIX, the tasklist CSV (image
    name only) on Windows. ok is False when the probe itself failed."""
    if os.name == "nt":
        argv = ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV"]
        kwargs = no_window_kwargs()
    else:
        argv, kwargs = ["ps", "-p", str(pid), "-o", "command="], {}
    try:
        return True, subprocess.check_output(argv, stderr=subprocess.DEVNULL, text=True,
                                             errors="replace", **kwargs)
    except subprocess.CalledProcessError as exc:
        return exc.returncode == 1 and os.name != "nt", ""   # ps exits 1 for a gone PID
    except (subprocess.SubprocessError, OSError):
        return False, ""


def _pid_cmdline(pid):
    """Lowercase-able process text for `pid`; '' when the probe fails / PID gone."""
    return _pid_probe(pid)[1]


def relay_identity(pid, recorded_start=None, started=None, probe=None, windows=None):
    """"relay", "other" or "unknown" for the process `pid`. A start marker recorded when
    the relay started decides when the OS still reports one; otherwise the command line
    does, and a probe that fails is "unknown"."""
    windows = os.name == "nt" if windows is None else windows
    if recorded_start:
        now = (started or simulation.process_started)(pid)
        if now is not None:
            return "relay" if now == recorded_start else "other"
    ok, text = (probe or _pid_probe)(pid)
    if not ok:
        return "unknown"
    return "relay" if looks_like_relay(text, windows=windows) else "other"


def pid_is_relay(pid, recorded_start=None):
    """True only if `pid` is actually our relay daemon. Guards stop_pid against a
    stale/recycled PID file the same way stop-streams.py's pid_is_feed does."""
    return relay_identity(pid, recorded_start) == "relay"


def _signal_stop(pid, force):
    cmd = stop_commands(os.name, pid, force)
    if cmd is not None:
        subprocess.run(cmd, capture_output=True, **no_window_kwargs(os.name))
        return
    try:
        os.kill(pid, signal.SIGKILL if force else signal.SIGTERM)
    except OSError:
        pass  # process already exited between the alive-check and the kill


def stop_pid(pid, pid_path=None, timeout=10, is_target=None):
    """Graceful stop, wait up to timeout, then force; remove pid_path. True if gone.

    `is_target(pid) -> bool`, when given, verifies the live PID is really our
    process before signalling it: a stale/recycled PID file naming an unrelated
    process is dropped (pid file removed, reported gone) without ever killing the
    impostor. Without it, behaviour is unchanged."""
    if pid_alive(pid):
        if is_target is not None and not is_target(pid):
            # Recycled or foreign PID: our daemon is already gone, never kill it.
            if pid_path and os.path.exists(pid_path):
                os.remove(pid_path)
            return True
        _signal_stop(pid, force=False)
        for _ in range(timeout * 2):
            _reap_zombie(pid)
            if not pid_alive(pid):
                break
            time.sleep(0.5)
        if pid_alive(pid):
            _signal_stop(pid, force=True)
            time.sleep(0.5)
            _reap_zombie(pid)
    if pid_path and os.path.exists(pid_path):
        os.remove(pid_path)
    return not pid_alive(pid)


def tail(log_path, follow=False, lines=40):
    """Print the last `lines` of log_path; if follow, stream new output until Ctrl+C.
    Pure Python and cross-platform, with no system `tail`."""
    if not os.path.exists(log_path):
        print(f"(no log yet at {log_path})")
        return
    with open(log_path, encoding="utf-8", errors="replace") as fh:
        for line in fh.readlines()[-lines:]:
            sys.stdout.write(line)
        if not follow:
            return
        try:
            while True:
                line = fh.readline()
                if line:
                    sys.stdout.write(line); sys.stdout.flush()
                else:
                    time.sleep(0.3)
        except KeyboardInterrupt:
            pass  # Ctrl+C ends an interactive tail cleanly


def tail_merged(paths, follow=False, lines=40, label_of=None):
    """Tail several files into one stream, each line prefixed with its source
    (`[basename] line`). Non-follow: print the last `lines` of each file, source
    order. Follow: poll all files and emit new lines as they arrive (arrival order).
    `label_of(path) -> str` overrides the source label (default: basename w/o .log)."""
    paths = [p for p in paths if p and os.path.exists(p)]
    if not paths:
        print("(no log yet)")
        return
    def lbl(p):
        return label_of(p) if label_of else os.path.basename(p).split(".log")[0]
    # Re-open per read inside a `with` block, tracking a byte offset per file.
    # CodeQL's py/file-not-closed cannot trace a close through a handle list OR
    # through contextlib.ExitStack (#217), so a `with open()` is the only pattern it
    # accepts as definitely-closed.
    pos = {}
    for p in paths:
        with open(p, "rb") as fh:
            data = fh.read()
            pos[p] = fh.tell()
        for line in data.decode("utf-8", "replace").splitlines()[-lines:]:
            sys.stdout.write(f"[{lbl(p)}] {line}\n")
    if not follow:
        return
    try:
        while True:
            quiet = True
            for p in paths:
                with open(p, "rb") as fh:
                    fh.seek(pos[p])
                    chunk = fh.read()
                    pos[p] = fh.tell()
                if chunk:
                    for line in chunk.decode("utf-8", "replace").splitlines():
                        sys.stdout.write(f"[{lbl(p)}] {line}\n")
                    sys.stdout.flush()
                    quiet = False
            if quiet:
                time.sleep(0.3)
    except KeyboardInterrupt:
        pass  # Ctrl+C ends an interactive tail cleanly
