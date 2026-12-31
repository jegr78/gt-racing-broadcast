"""The relay's publisher to the league's timing host (#1161).

One WebSocket per timing link: a state per tick, `end` when the link ends or changes,
`moved` when the producer switches the served path. A dead host never blocks the
caller: every socket call is bounded and failures back off up to BACKOFF_MAX_S.
"""
import logging
import threading
import time

import timing_host
import ws_client

TICK_S = 2.0
BRAND_GAP_S = 0.2               # between two logos: one per step keeps the acks flowing
BRAND_PAUSE_S = 60.0            # after a failed logo: a slow uplink must not loop on uploads
ACK_TIMEOUT_S = 15.0
BACKOFF_MIN_S = 2.0
BACKOFF_MAX_S = 30.0
SOCKET_TIMEOUT_S = 5.0
RECV_POLL_S = 0.05
# A connection that held this long after a replacement is no duel: two relays replace
# each other every BACKOFF_MAX_S.
STABLE_S = 2 * BACKOFF_MAX_S
# Workers Free serves 100,000 requests a day per account; past it the hosted page is a
# Cloudflare error page with no fallback, so viewers stay on Funnel from 90 % on.
QUOTA_REQUESTS = 100000
QUOTA_GUARD_REQUESTS = int(QUOTA_REQUESTS * 0.9)

LOG = logging.getLogger("racecast.timing_publish")

REPLACED = "another relay publishes to this timing link and took it over"


def _explain(error, renew="racecast event timing --new"):
    """A refused or closed connection as the producer's next step."""
    text = str(error)
    if "410" in text:
        return f"this link has ended on the host: renew it with `{renew}`"
    if "404" in text:
        return "the host runs an older version: run `racecast timing-host deploy` again"
    if "401" in text:
        return "the host refused the publish key: run `racecast timing-host deploy` again"
    if "replaced by a newer publisher" in text:
        return REPLACED
    return None


class Publisher:
    """settings_fn() -> timing_host.Settings | None; link_fn() -> link id | None;
    body_fn() -> (public JSON bytes, age_s); served_fn() -> "hosted" | "funnel";
    fallback_fn() -> Funnel page URL | None; brands_fn() -> {brand key: PNG bytes}."""
    RENEW = "racecast event timing --new"
    QUOTA_LOW = "daily request quota nearly used, viewers stay on Funnel"
    other_use = staticmethod(lambda: 0)     # what the league's other room on the account used today

    def __init__(self, settings_fn, link_fn, body_fn, served_fn, fallback_fn,
                 brands_fn=dict, connect=ws_client.WsClient.connect, clock=time.monotonic,
                 wall=time.time, log=LOG):
        self._settings_fn, self._link_fn, self._body_fn = settings_fn, link_fn, body_fn
        self._served_fn, self._fallback_fn, self._brands_fn = served_fn, fallback_fn, brands_fn
        self._connect, self._clock, self._wall, self._log = connect, clock, wall, log
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._settings = None
        self._reload = True
        self._conn = None
        self._conn_link = None
        self._room = None               # the link this publisher last opened: it owes it an end
        self._opened_at = None
        self._seq = 0
        self._last_sent = None
        self._last_ack = None
        self._moved = None
        self._brands_sent = {}          # what this connection's room holds
        self._brands_paused_until = 0.0
        self._backoff = 0.0
        self._next_attempt = 0.0
        self._last_error = None
        self._logged_error = None
        self._viewers = 0
        self._requests_today = 0        # the current room's count, from its acks
        self._requests_base = 0         # rooms this publisher left today; the quota is per account
        self._msgs_today = 0
        self._day = None
        self._quota_low = False

    def reload(self):
        """Re-read the host settings on the next step and run it now."""
        self._reload = True
        self._wake.set()

    def wake(self):
        """Run the next step now, e.g. to notice a stop."""
        self._wake.set()

    def host_url(self):
        """The configured host URL, or None without a host."""
        settings = self._settings
        return settings.url if settings is not None else None

    def status(self):
        other = round(self.other_use())     # takes the other publisher's lock, so never under our own
        with self._lock:
            now = self._clock()
            return {"configured": self._settings is not None,
                    "connected": self._conn is not None,
                    "last_ack_age_s": None if self._conn is None or self._last_ack is None
                    else round(now - self._last_ack, 1),
                    "viewers": self._viewers, "requests_today": self._requests_base + self._requests_today + other,
                    "msgs_today": self._msgs_today, "last_error": self._last_error,
                    "room": self._room is not None, "quota_low": self._quota_low}

    def run(self, stop):
        while not stop.is_set():
            try:
                wait = self.step()
            except Exception as e:      # a publisher bug must never take the relay down
                self._error(f"publisher: {e!r}")
                wait = TICK_S
            self._wake.wait(wait)
            self._wake.clear()
        self._close()                   # the room stays open for the next relay start

    def step(self):
        """One iteration; returns the seconds until the next one is due."""
        if self._reload:
            self._reload = False
            settings = self._settings_fn()
            if settings != self._settings:
                self._close()
                self._room = None       # a room on another host, or the event's room kept
            with self._lock:
                self._settings = settings
        if self._settings is None:
            return TICK_S
        self._roll_day()
        link = self._link_fn()
        if self._room is not None and self._room != link:
            self._end_room(self._room)
        self._check_quota()
        if link is None:
            return TICK_S
        now = self._clock()
        if self._conn is None:
            if now < self._next_attempt:
                return self._next_attempt - now
            if not self._open(link, now):
                return self._backoff
        pending = self._deliver(now)
        self._read_acks()
        if self._conn is not None and now - self._last_ack > ACK_TIMEOUT_S:
            self._close()
            self._fail(f"no ack from the timing host for {ACK_TIMEOUT_S:.0f} s", now)
        if self._conn is None:
            return max(BACKOFF_MIN_S, self._next_attempt - now)
        if self._last_sent is None:
            return TICK_S
        if pending:
            return pending
        return max(0.1, self._last_sent + TICK_S - self._clock())

    def _publish_url(self, link):
        return timing_host.publish_url(self._settings.url, link)

    def _deliver(self, now):
        """Send what is due; returns the seconds until the next step when more is owed."""
        self._send_moved()
        if self._conn is not None and (self._last_sent is None or now - self._last_sent >= TICK_S):
            self._send_state(now)
        if self._conn is not None and self._last_sent is not None and self._send_brand():
            return BRAND_GAP_S
        return None

    def _open(self, link, now):
        url = self._publish_url(link)
        try:
            conn = self._connect(url, {"Authorization": f"Bearer {self._settings.key}"},
                                 timeout=SOCKET_TIMEOUT_S)
        except (OSError, ValueError) as e:
            self._fail(_explain(e, self.RENEW) or f"cannot reach the timing host: {e}", now)
            return False
        with self._lock:
            self._conn, self._conn_link, self._room, self._opened_at = conn, link, link, now
            self._last_ack, self._last_sent, self._moved = now, None, None
            self._brands_sent = {}
            replaced = self._logged_error == REPLACED
            self._backoff = BACKOFF_MAX_S if replaced else 0.0
            self._last_error = None
        if self._logged_error and not replaced:
            self._log.info("timing host: connected")
            self._logged_error = None
        return True

    def _end_room(self, link):
        """Send `end` to a room this publisher left: on the open socket, else with one
        bounded connection of its own. A room left without it ends itself after 30 min."""
        with self._lock:
            self._requests_base += self._requests_today
            self._requests_today = 0    # the next room starts its own count
        if self._conn is not None and self._conn_link == link:
            if self._send(timing_host.end_frame()):
                self._close()
                self._room = None
                return
        self._close()
        try:
            self._end_over_own_connection(link)
        finally:
            self._room = None           # only now: event stop waits on it before the relay stops

    def _end_over_own_connection(self, link):
        try:
            conn = self._connect(self._publish_url(link),
                                 {"Authorization": f"Bearer {self._settings.key}"},
                                 timeout=SOCKET_TIMEOUT_S)
        except (OSError, ValueError) as e:
            if "410" not in str(e):
                self._log.warning("timing host: the old timing link was not ended (%s); "
                                  "the host ends it after 30 minutes", e)
            return
        try:
            conn.send_text(timing_host.end_frame())
            self._count()
        except (OSError, ConnectionError) as e:
            self._log.warning("timing host: the old timing link was not ended (%s); "
                              "the host ends it after 30 minutes", e)
        finally:
            try:
                conn.close()
            except OSError:
                pass  # already gone

    def _fail(self, message, now):
        self._backoff = BACKOFF_MAX_S if message == REPLACED else \
            min(BACKOFF_MAX_S, max(BACKOFF_MIN_S, self._backoff * 2))
        self._next_attempt = now + self._backoff
        self._error(message)

    def _error(self, message):
        with self._lock:
            self._last_error = message
        if message != self._logged_error:
            self._logged_error = message
            self._log.warning("timing host: %s", message)

    def _roll_day(self):
        """A new UTC day starts both counts; the next ack brings the room's own."""
        day = int(self._wall() // 86400)
        with self._lock:
            if day != self._day:
                self._day, self._msgs_today = day, 0
                self._requests_today = self._requests_base = 0

    def _count(self):
        self._roll_day()
        with self._lock:
            self._msgs_today += 1

    def _used(self):
        return self._requests_base + self._requests_today + self._msgs_today / 20

    def used(self):
        """This room's share of the account's daily requests."""
        self._roll_day()
        return self._used()

    def _check_quota(self):
        """The Control Center's estimate (requests today plus messages / 20) against the guard."""
        other = self.other_use()            # as in status()
        with self._lock:
            used = self._used() + other
            low = used >= QUOTA_GUARD_REQUESTS
            changed, self._quota_low = low != self._quota_low, low
        if changed and low:
            self._log.warning("timing host: %s", self.QUOTA_LOW)
        elif changed:
            self._log.info("timing host: request estimate below the quota guard again")

    def quota_low(self):
        return self._quota_low

    def _send(self, text):
        if self._conn is None:
            return False
        try:
            self._conn.send_text(text)
        except (OSError, ConnectionError) as e:
            self._close()
            self._fail(f"sending to the timing host failed: {e}", self._clock())
            return False
        self._count()
        return True

    def _send_moved(self):
        served = "funnel" if self._quota_low else self._served_fn()
        if served == self._moved:
            return
        # Also on every fresh connection: the room may still hold a redirect from before.
        to = self._fallback_fn() if served == "funnel" else None
        if served == "funnel" and not to:
            return                    # no Funnel URL yet: keep trying, never move viewers to nowhere
        if self._send(timing_host.moved_frame(to)):
            self._moved = served

    def _send_state(self, now):
        try:
            body, age_s = self._body_fn()
        except Exception as e:
            self._error(f"building the public timing data failed: {e!r}")
            return
        if self._send(timing_host.state_frame(self._seq + 1, age_s, body, self._fallback_fn())):
            self._seq += 1
            self._last_sent = now

    def _send_brand(self):
        """Send the first logo the room lacks; True while more are owed."""
        if self._clock() < self._brands_paused_until:
            return False
        try:
            brands = self._brands_fn()
        except Exception as e:
            self._error(f"reading the brand logos failed: {e!r}")
            return False
        owed = sorted(k for k, png in brands.items() if self._brands_sent.get(k) != png)
        if not owed:
            return False
        if not self._send(timing_host.brand_frame(owed[0], brands[owed[0]])):
            self._brands_paused_until = self._clock() + BRAND_PAUSE_S
            return False
        self._brands_sent[owed[0]] = brands[owed[0]]
        return len(owed) > 1

    def _read_acks(self):
        while self._conn is not None:
            try:
                text = self._conn.recv_text(timeout=RECV_POLL_S)
            except (OSError, ConnectionError) as e:
                self._close()
                self._fail(_explain(e, self.RENEW) or f"the timing host closed the connection: {e}", self._clock())
                return
            if text is None:
                return
            ack = self._read_frame(text)
            if ack is not None:
                now = self._clock()
                with self._lock:
                    self._last_ack = now
                    self._viewers, self._requests_today = ack["viewers"], ack["requests_today"]
                if self._logged_error == REPLACED and now - self._opened_at >= STABLE_S:
                    self._backoff = 0.0
                    self._logged_error = None
                    self._log.info("timing host: connected")

    def _read_frame(self, text):
        """The ack in a frame from the host, or None."""
        return timing_host.parse_host_frame(text)

    def _close(self):
        conn = self._conn
        with self._lock:
            self._conn = self._conn_link = None
            self._viewers = 0
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass  # already gone
