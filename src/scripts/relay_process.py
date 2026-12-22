"""Which process is this install's relay, and who may start one. The relay writes a
record once it holds the control port; `racecast` reads it when relay.pid is missing or
names another process. A kernel file lock serialises relay starts. Stdlib only: the
relay imports it."""
import errno
import json
import os
import sys
import time

import atomic_replace
import services
import simulation

RECORD = "relay.bound.%d.json"      # one per control port: a simulation relay has its own
LOCK = "relay.start.lock"


class Owner:
    """The live relay a record names. `tracked` is the PID relay.pid holds for it: the
    frozen onefile launcher when there is one, else the relay itself."""

    def __init__(self, pid, launcher, runtime, mode, since=None):
        self.pid, self.launcher, self.runtime, self.mode = pid, launcher, runtime, mode
        self.since = since           # wall clock of the bind
        self.tracked = launcher or pid
        self.pids = {pid, launcher} - {None}


def record_path(base, port):
    return os.path.join(base, RECORD % port)


def _launcher(identity):
    """The PID of the onefile launcher that runs this frozen relay, or None. A launcher that
    died hands us to another parent, which must never be taken for the relay."""
    pid = os.getppid()
    return pid if pid > 1 and identity(pid) == "relay" else None


def write_record(base, port, runtime, frozen=None, started=simulation.process_started,
                 identity=services.relay_identity):
    """Called by the relay that just bound `port`. False when it could not be written."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    pid = os.getpid()
    launcher = _launcher(identity) if frozen else None
    doc = {"pid": pid, "started": started(pid), "launcher": launcher,
           "launcher_started": started(launcher) if launcher else None,
           "port": port, "since": time.time(), "runtime": os.path.abspath(runtime),
           "mode": "simulation" if simulation.active() else "live"}
    path = record_path(base, port)
    tmp = f"{path}.{pid}.tmp"
    try:
        os.makedirs(base, exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        atomic_replace.replace(tmp, path)
    except OSError:
        return False
    return True


def _pid(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def owner(base, port, started=simulation.process_started):
    """The Owner of the record for `port`, or None when there is no record or its process
    is gone. A record without a start marker proves nothing and counts as none."""
    try:
        with open(record_path(base, port), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("port") != port:
        return None
    pid, marker = _pid(doc.get("pid")), doc.get("started")
    if not pid or not marker or started(pid) != marker:
        return None
    launcher, launcher_marker = _pid(doc.get("launcher")), doc.get("launcher_started")
    if launcher and (not launcher_marker or started(launcher) != launcher_marker):
        launcher = None
    since = doc.get("since")
    return Owner(pid, launcher, str(doc.get("runtime") or ""), doc.get("mode") or "live",
                 since if isinstance(since, (int, float)) else None)


_BUSY = (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK)


class StartLock:
    """One relay start at a time on this install. The kernel releases it when its holder
    exits, so a killed start never leaves it behind."""

    def __init__(self, base):
        self.path = os.path.join(base, LOCK)
        self.fd = None
        self.unsupported = None   # the error of a file system that cannot lock

    def acquire(self, wait=0.0, on_wait=None, sleep=time.sleep):
        """True once held; False when another process keeps it past `wait` seconds.
        `on_wait()` runs once, before the first pause. Where the file system cannot lock,
        True with `unsupported` set: a relay start must not depend on it."""
        end = time.monotonic() + wait
        told = False
        while not self._try():
            if time.monotonic() >= end:
                return False
            if not told and on_wait:
                on_wait()
            told = True
            sleep(0.2)
        return True

    def _try(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as exc:
            self.unsupported = exc
            return True
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            os.close(fd)
            if exc.errno in _BUSY:
                return False
            self.unsupported = exc
            return True
        self.fd = fd
        return True

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
