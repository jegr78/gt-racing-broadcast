"""The Twitch title follows the YouTube title while a solo profile streams to both.

A league turns it on with TWITCH_TITLE_SYNC in its profile.env, which is read at each use,
so a change needs no restart. `Sync.at_start` runs before OBS sends, `Sync.run` follows a
title changed during the stream. Nothing here stops or delays a running stream."""
import threading

import simulation
import timing_host

KEY = "TWITCH_TITLE_SYNC"
MAX_TITLE = 140          # Twitch's limit; YouTube allows 100
FOLLOW_EVERY_S = 60
_ON = ("1", "true", "yes", "on")


def enabled(env_path):
    """The profile's switch; off when unset, unknown or unreadable."""
    try:
        with open(env_path, encoding="utf-8") as fh:
            value = timing_host._parse_env(fh.read()).get(KEY, "")
    except (OSError, ValueError, TypeError):
        return False
    return value.strip().lower() in _ON


def pick(entries, live_only=False):
    """The title of the live stream in a YouTube streams list, else of the next planned
    one (the list names the latest planned stream first), else None."""
    titles = {"is_live": [], "is_upcoming": []}
    for entry in entries or ():
        if not isinstance(entry, dict) or not isinstance(entry.get("title"), str):
            continue
        title = " ".join(entry["title"].split())[:MAX_TITLE].strip()
        if title and entry.get("live_status") in titles:
            titles[entry["live_status"]].append(title)
    if titles["is_live"]:
        return titles["is_live"][0]
    return titles["is_upcoming"][-1] if titles["is_upcoming"] and not live_only else None


class Sync:
    """`channels()` gives the Channel tab rows, `entries(channel)` the YouTube streams list
    or None on a failure, `set_title(title, twitch_channel)` an error text or "", and
    `publishing()` whether OBS streams to both platforms now."""

    def __init__(self, env_path, *, channels, entries, set_title, publishing, log=None):
        self._env_path, self._channels, self._entries = env_path, channels, entries
        self._set_title, self._publishing, self._log = set_title, publishing, log
        self._lock = threading.Lock()
        self._sent = None        # the title Twitch last took from here
        self._error = ""

    def _on(self):
        return enabled(self._env_path) and not simulation.active()

    def _apply(self, live_only):
        rows = {}
        for platform, channel in self._channels() or ():
            rows.setdefault((platform or "").strip().lower(), channel)
        if not rows.get("youtube") or not rows.get("twitch"):
            return None, "the Channel tab does not name YouTube and Twitch"
        entries = self._entries(rows["youtube"])
        if entries is None:
            return None, "could not read the streams of the YouTube channel"
        title = pick(entries, live_only)
        if title is None:
            return None, "" if live_only else "no public live or planned stream on the YouTube channel"
        if live_only and title == self._sent:
            return title, ""
        error = self._set_title(title, rows["twitch"])
        if not error:
            self._sent = title
            if self._log:
                self._log.info("Twitch title set to the YouTube title: %s", title)
        return title, error

    def _run_once(self, live_only):
        with self._lock:
            try:
                title, error = self._apply(live_only)
            except Exception as exc:   # noqa: BLE001  a title never stops the stream
                title, error = None, "title sync failed: " + type(exc).__name__
            if error and error != self._error and self._log:
                self._log.warning("Twitch title not changed: %s", error)
            self._error = error
            return title, error

    def at_start(self):
        """Set the title before the stream starts: {ok, title} or {ok, error}; None when off."""
        if not self._on():
            return None
        title, error = self._run_once(live_only=False)
        return {"ok": False, "error": error} if error else {"ok": True, "title": title}

    def follow(self):
        """Pass a changed title of the live YouTube stream on; a refused one is tried again."""
        if self._on() and self._publishing():
            self._run_once(live_only=True)

    def run(self, stop_evt):
        while not stop_evt.wait(FOLLOW_EVERY_S):
            try:
                self.follow()
            except Exception as exc:   # noqa: BLE001  the next pass tries again
                if self._log:
                    self._log.debug("title sync pass failed: %s", exc)
