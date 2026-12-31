"""The driver telemetry switch (#1572). A league turns the driver features on with
DRIVER_TELEMETRY in its profile.env (off when unset); the producer can choose differently
for one event, which the event start writes to the profile's runtime dir and the event
stop removes. Stdlib only: the relay reads it too."""
import json
import os
import threading
import time

KEY = "DRIVER_TELEMETRY"
EVENT_FILE = "driver-telemetry.json"
_ON = ("1", "on", "true", "yes")


def _env_value(env_path, key):
    """The value of `key`; the last line counts, as for every other profile.env key."""
    try:
        with open(env_path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, TypeError, ValueError):
        return ""
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == key:
            return v.strip().strip('"').strip("'")
    return ""


def env_on(env_path, key):
    """A profile.env switch as a bool; off when unset, unknown or unreadable."""
    return _env_value(env_path, key).strip().lower() in _ON


def league_on(env_path):
    """The league's DRIVER_TELEMETRY as a bool; off when unset, unknown or unreadable."""
    return env_on(env_path, KEY)


def event_choice(runtime_dir):
    """True or False when the running event chose for itself, else None."""
    try:
        with open(os.path.join(runtime_dir, EVENT_FILE), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, TypeError, ValueError):
        return None
    on = doc.get("on") if isinstance(doc, dict) else None
    return on if isinstance(on, bool) else None


def effective(env_path, runtime_dir):
    """Whether the driver features run for the event: its own choice, else the league's."""
    choice = event_choice(runtime_dir)
    return league_on(env_path) if choice is None else choice


def set_event(runtime_dir, on):
    os.makedirs(runtime_dir, exist_ok=True)
    path = os.path.join(runtime_dir, EVENT_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"on": bool(on)}, fh)
    os.replace(tmp, path)


def clear_event(runtime_dir):
    try:
        os.remove(os.path.join(runtime_dir, EVENT_FILE))
    except FileNotFoundError:
        pass  # no choice to drop


class Switch:
    """`effective` for a running relay, read again at most every TTL_S seconds."""
    TTL_S = 2.0

    def __init__(self, env_path, runtime_dir, clock=time.monotonic):
        self.env_path, self.runtime_dir, self.clock = env_path, runtime_dir, clock
        self._lock = threading.Lock()
        self._at, self._on = None, False

    def __call__(self):
        if not self.env_path and not self.runtime_dir:
            return False
        with self._lock:
            now = self.clock()
            if self._at is None or now - self._at >= self.TTL_S:
                self._on = effective(self.env_path, self.runtime_dir) if self.runtime_dir \
                    else league_on(self.env_path)
                self._at = now
            return self._on
