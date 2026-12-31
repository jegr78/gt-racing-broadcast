"""The relay's publisher of the public Race Engineer desk (#1714): one connection to the
league's timing host, whatever the number of guests, inside a fixed upload budget."""
import base64
import json
import re

import timing_host
import timing_publish

BUDGET_BYTES_S = 37500           # 300 kbit/s for everything together
BURST_BYTES = 2 * BUDGET_BYTES_S
LIVE_S = 0.5
IDLE_S = 5.0                     # without a guest only a sign of life
ITEMS_S = 3.0
STILL_S = 5.0
MAX_ITEM_BYTES = 1024 * 1024     # Cloudflare's storage takes 2 MB per value
FRAME_BYTES = 60                 # a frame's own header and its TLS record
KEY_RE = re.compile(r"[a-z0-9.]{1,64}")


def live_frame(seq, data):
    return json.dumps({"t": "live", "seq": seq, "data": data}, separators=(",", ":"))


def put_frame(key, item):
    return json.dumps({"t": "put", "key": key, "v": item.v, "z": item.z, "push": item.push},
                      separators=(",", ":"))


def drop_frame(keys):
    return json.dumps({"t": "drop", "keys": keys})


def still_frame(jpg):
    return json.dumps({"t": "still", "jpg": base64.b64encode(jpg).decode("ascii")})


def parse_have(text):
    """{key: version} of the room's items from its `have` frame, or None for another frame."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("t") != "have" or not isinstance(doc.get("items"), dict):
        return None
    return {k: v for k, v in doc["items"].items() if isinstance(v, str) and KEY_RE.fullmatch(k)}


class Budget:
    """A token bucket over the bytes on the publisher's socket."""

    def __init__(self, clock, rate=BUDGET_BYTES_S, burst=BURST_BYTES):
        self._clock, self._rate, self._burst = clock, rate, burst
        self._tokens, self._at = float(burst), clock()

    def left(self):
        now = self._clock()
        self._tokens = min(self._burst, self._tokens + (now - self._at) * self._rate)
        self._at = now
        return self._tokens

    def fits(self, nbytes):
        """Whether `nbytes` may go out now; a frame larger than the burst waits for a full
        bucket and is then paid back."""
        return self.left() >= min(nbytes, self._burst)

    def spend(self, nbytes):
        self.left()
        self._tokens -= nbytes


class DeskPublisher(timing_publish.Publisher):
    """settings_fn() -> timing_host.Settings | None; link_fn() -> link id | None;
    feed_fn() -> public_desk.Feed | None; still_fn() -> JPEG bytes | None."""
    RENEW = "racecast event public-desk --new"

    def __init__(self, settings_fn, link_fn, feed_fn, still_fn=lambda: None, **kw):
        super().__init__(settings_fn, link_fn, body_fn=None, served_fn=lambda: "hosted",
                         fallback_fn=lambda: None, **kw)
        self._feed_fn, self._still_fn = feed_fn, still_fn
        self._budget = Budget(self._clock)
        self._reset_room()

    def _reset_room(self):
        self._held = None               # {key: version} in the room, None until it says so
        self._owed = {}
        self._since = None              # newest input sample sent
        self._items_at = self._still_at = self._live_at = None

    def _publish_url(self, link):
        return timing_host.desk_publish_url(self._settings.url, link)

    def _open(self, link, now):
        self._reset_room()
        return super()._open(link, now)

    def _send(self, text):
        self._budget.spend(len(text) + FRAME_BYTES)
        return super()._send(text)

    def _fits(self, text):
        return self._budget.fits(len(text) + FRAME_BYTES)

    def _due(self, at, every, now):
        return at is None or now - at >= every

    def _deliver(self, now):
        feed = self._feed_fn()
        if feed is None:
            return None
        # A guest's page is empty without the live values: they go first.
        if self._due(self._live_at, LIVE_S if self._viewers else IDLE_S, now):
            self._send_live(feed, now)
        if self._conn is None or self._held is None:
            return LIVE_S
        if not self._owed and self._due(self._items_at, ITEMS_S if self._viewers else IDLE_S, now):
            self._items_at = now
            self._plan(feed)
        self._send_owed()
        if self._conn is not None and self._viewers and not self._owed and self._due(self._still_at, STILL_S, now):
            self._still_at = now
            self._send_still()
        return LIVE_S

    def _send_live(self, feed, now):
        try:
            data = feed.live(self._since)
        except Exception as e:  # noqa: BLE001  the desk's own page keeps working without its guests
            self._error(f"building the public desk failed: {e!r}")
            return
        text = live_frame(self._seq + 1, data)
        self._live_at = now
        if self._fits(text) and self._send(text):
            self._seq += 1
            self._last_sent = now
            samples = data["trace"]["samples"]
            self._since = samples[-1]["t"] if samples else self._since

    def _plan(self, feed):
        try:
            items = feed.items(self._held)
        except Exception as e:  # noqa: BLE001  see _send_live
            self._error(f"building the public desk failed: {e!r}")
            return
        gone = sorted(k for k in self._held if k not in items)
        if gone and self._send(drop_frame(gone)):
            for key in gone:
                del self._held[key]
        self._owed = {k: i for k, i in items.items()
                      if self._held.get(k) != i.v and len(i.z) <= MAX_ITEM_BYTES}

    def _send_owed(self):
        for key in list(self._owed):
            text = put_frame(key, self._owed[key])
            if self._conn is None or not self._fits(text) or not self._send(text):
                return
            self._held[key] = self._owed.pop(key).v

    def _send_still(self):
        jpg = self._still_fn()
        if jpg:
            text = still_frame(jpg)
            if self._fits(text):            # the first thing to give way to a tight budget
                self._send(text)

    def _read_frame(self, text):
        have = parse_have(text)
        if have is not None:
            self._held = have
            return None
        return super()._read_frame(text)
