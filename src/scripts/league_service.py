"""Client for the league's own management service (#1253).

Spec: src/docs/design/league-service.md, contract league-service.openapi.yaml. The relay
and the CLI call the service; it never calls back. Every request carries the racecast
User-Agent (http_util) and the league's bearer key, follows no redirect and reads at
most MAX_BODY bytes. Incoming bodies are typed against the contract's limits: an element
beyond a limit is dropped, a body that does not parse raises ServiceError. The key never
appears in a message, a log line or a status. Stdlib only.

`Client` is the live-state sender: its own thread, bounded calls, backoff after a
failure. The event the producer loaded lives in runtime/<profile>/league-event.json.
"""
import collections
import contextlib
import datetime
import http.client
import json
import logging
import os
import re
import tempfile
import threading
import time
from urllib.parse import urlencode, urlsplit

import atomic_replace
import http_util
import league_slots
import simulation
import timing_host

V = 1
FILENAME = league_slots.EVENT_FILE
MAX_BODY = 256 * 1024
SOCKET_TIMEOUT_S = 5.0
READ_DEADLINE_S = 10.0          # one whole request, so a dripping answer cannot hold a call
READ_CHUNK = 16384
MAX_GRAPHIC = 4 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
TICK_S = 2.0
BACKOFF_MIN_S = 2.0
BACKOFF_MAX_S = 30.0
HOLD_S = 30.0                   # a widget value outlives its last good answer this long
MIN_GAP_S = 1.0                 # a wake on a position change sends no sooner after the last send
HISTORY_S = 150.0               # the public timing page's longest delay (120 s) plus HOLD_S

MAX_REF = league_slots.MAX_REF
MAX_RACES = league_slots.MAX_RACES
MAX_WIDGETS = 8
MAX_VALUES = 8
MAX_ROWS = 64
MAX_EVENT_TITLE = 80
MAX_EVENTS = 50
MAX_INSTANT = 40
MAX_TITLE = 60
MAX_LABEL = 40
MAX_VALUE = 16
MAX_RANK = 999
MAX_MESSAGE = 200
RACE_RE = league_slots.RACE_RE
WIDGET_ID_RE = re.compile(r"[a-z0-9-]{1,32}")
FORMS = ("score", "table")
STATUSES = ("stored", "pending")
MODES = ("race", "qualifying")

class Settings(collections.namedtuple("Settings", "url key")):
    """The service's base URL and its bearer key; the repr never shows the key."""
    __slots__ = ()

    def __repr__(self):
        return f"Settings(url={self.url!r}, key=<hidden>)"

    __str__ = __repr__

LOG = logging.getLogger("racecast.league_service")


class ServiceError(Exception):
    """A failed call, worded for the producer; it never carries the key. `code` is the
    HTTP status of a refusal, else None."""

    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


FINAL_CODES = (400, 401, 403, 404, 409, 422)   # a refusal a retry cannot change


def _reason(e):
    """The service's own `error` or `message` from a refusal's JSON body, or ""."""
    try:
        doc = json.loads(e.read(4096).decode("utf-8"))
    except (OSError, ValueError, http.client.HTTPException):
        return ""
    if not isinstance(doc, dict):
        return ""
    for key in ("error", "message"):
        text = _text(doc.get(key), MAX_MESSAGE)
        if text:
            return text
    return ""


def url_problem(url):
    """Why `url` cannot be the service's base URL, or "". The scheme, http or https, is the
    operator's choice."""
    try:
        u = urlsplit(url)
        u.port   # noqa: B018  raises on a malformed port
    except ValueError:
        return "LEAGUE_SERVICE_URL is not a URL"
    if u.scheme not in ("http", "https"):
        return "LEAGUE_SERVICE_URL must be an http:// or https:// URL"
    if not u.hostname:
        return "LEAGUE_SERVICE_URL has no host"
    if "@" in u.netloc or "?" in url or "#" in url:
        return "LEAGUE_SERVICE_URL must not carry user info, a query or a fragment"
    return ""


def settings(url, key):
    """(Settings or None, problem). None without a configured service; a problem when
    only one of the two values is set or the URL is refused."""
    url, key = (url or "").strip(), (key or "").strip()
    if not url and not key:
        return None, ""
    if not url:
        return None, "LEAGUE_SERVICE_KEY is set but LEAGUE_SERVICE_URL is missing"
    problem = url_problem(url)
    if problem:
        return None, problem
    if not key:
        return None, "LEAGUE_SERVICE_URL is set but LEAGUE_SERVICE_KEY is missing"
    return Settings(url.rstrip("/"), key), ""


_has_control = league_slots.has_control
ref_problem = league_slots.ref_problem


def _text(v, limit, allow_empty=False):
    """`v` when it is a string within `limit` characters without control characters,
    else None."""
    if not isinstance(v, str) or len(v) > limit or (not allow_empty and not v) or _has_control(v):
        return None
    return v


_ABSENT = object()


def _optional(doc, key, limit):
    """An optional text field: "" when absent, the text when valid, _ABSENT when present
    but invalid, so the caller drops the whole element."""
    if key not in doc:
        return ""
    value = _text(doc[key], limit, allow_empty=True)
    return _ABSENT if value is None else value


def _int(v, minimum=None, maximum=None):
    if isinstance(v, bool) or not isinstance(v, int):
        return None
    return v if (minimum is None or v >= minimum) and (maximum is None or v <= maximum) else None


def parse_widget_value(doc, form=None):
    """A WidgetValue within its limits, or None when it is not an object or a field it
    carries is invalid. A list item with an invalid field is dropped, a list keeps its
    first allowed items. `form` keeps only that form's fields."""
    if not isinstance(doc, dict):
        return None
    out = {}
    if "provisional" in doc:
        if not isinstance(doc["provisional"], bool):
            return None
        out["provisional"] = doc["provisional"]
    if form in (None, "score") and "values" in doc:
        if not isinstance(doc["values"], list):
            return None
        values = []
        for item in doc["values"]:
            if not isinstance(item, dict):
                continue
            label, value = _text(item.get("label"), MAX_LABEL), _text(item.get("value"), MAX_VALUE, True)
            if label is not None and value is not None:
                values.append({"label": label, "value": value})
        out["values"] = values[:MAX_VALUES]
    if form in (None, "table"):
        if "rows" in doc:
            if not isinstance(doc["rows"], list):
                return None
            rows = []
            for item in doc["rows"]:
                if not isinstance(item, dict):
                    continue
                rank, name = _int(item.get("rank"), 1, MAX_RANK), _text(item.get("name"), MAX_LABEL)
                value = _text(item.get("value"), MAX_VALUE, True)
                if rank is not None and name is not None and value is not None:
                    rows.append({"rank": rank, "name": name, "value": value})
            out["rows"] = rows[:MAX_ROWS]
        if "value_title" in doc:
            title = _text(doc["value_title"], MAX_VALUE)
            if title is None:
                return None
            out["value_title"] = title
    return out


def _widget(doc):
    if not isinstance(doc, dict):
        return None
    wid, title, form = doc.get("id"), _text(doc.get("title"), MAX_TITLE), doc.get("form")
    if not (isinstance(wid, str) and WIDGET_ID_RE.fullmatch(wid)) or title is None or form not in FORMS:
        return None
    out = {"id": wid, "title": title, "form": form}
    if "sample" in doc:
        sample = parse_widget_value(doc["sample"], form)
        if sample is None:
            return None
        out["sample"] = sample
    return out


def _version_ok(doc):
    return isinstance(doc, dict) and _int(doc.get("v")) == V


def parse_event(doc):
    """EventInfo as {v, title, races, widgets}, or None when it does not parse: wrong
    version, or no usable race."""
    if not _version_ok(doc) or not isinstance(doc.get("races"), list):
        return None
    races, seen = [], set()
    for item in doc["races"]:
        if not isinstance(item, dict):
            continue
        race, title = item.get("race"), _optional(item, "title", MAX_TITLE)
        if not (isinstance(race, str) and RACE_RE.fullmatch(race)) or race in seen or title is _ABSENT:
            continue
        seen.add(race)
        races.append({"race": race, "title": title})
    races = races[:MAX_RACES]
    if not races:
        return None
    widgets, ids = [], set()
    for item in doc.get("widgets") if isinstance(doc.get("widgets"), list) else ():
        w = _widget(item)
        if w is not None and w["id"] not in ids:
            ids.add(w["id"])
            widgets.append(w)
    title = _optional(doc, "title", MAX_EVENT_TITLE)
    if title is _ABSENT:
        return None
    return {"v": V, "title": title, "races": races,
            "widgets": widgets[:MAX_WIDGETS]}


def _instant(v):
    """An ISO 8601 instant with its offset as UTC `YYYY-MM-DDTHH:MM:SSZ`, else None."""
    if not isinstance(v, str) or len(v) > MAX_INSTANT or _has_control(v):
        return None
    try:
        t = datetime.datetime.fromisoformat(v[:-1] + "+00:00" if v.endswith("Z") else v)
    except ValueError:
        return None
    if t.tzinfo is None:
        return None
    return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_events(doc):
    """EventList as [{ref, title, starts_at}], at most MAX_EVENTS in the service's order, or
    None when it does not parse. An entry with a field beyond its limit, or a ref seen
    before, is dropped whole; `title` and `starts_at` are "" when absent."""
    if not _version_ok(doc) or not isinstance(doc.get("events"), list):
        return None
    out, seen = [], set()
    for item in doc["events"]:
        if not isinstance(item, dict):
            continue
        ref, title = item.get("ref"), _optional(item, "title", MAX_EVENT_TITLE)
        starts = _instant(item["starts_at"]) if "starts_at" in item else ""
        if not isinstance(ref, str) or ref_problem(ref) or ref.strip() != ref or ref in seen \
                or title is _ABSENT or starts is None:
            continue
        seen.add(ref)
        out.append({"ref": ref, "title": title, "starts_at": starts})
    return out[:MAX_EVENTS]


def event_overlays(doc, service_url):
    """{race: overlay_url} of an EventInfo's races whose HUD overlay graphic lies on the
    service's own scheme, host and port."""
    out = {}
    for item in doc.get("races") if isinstance(doc, dict) and isinstance(doc.get("races"), list) else ():
        if not isinstance(item, dict):
            continue
        race, url = item.get("race"), same_origin(item.get("overlay_url"), service_url)
        if isinstance(race, str) and RACE_RE.fullmatch(race) and url and race not in out:
            out[race] = url
    return out


GRAPHIC_NAMES = ("Overlay", "Lineups", "Race Info", "Lobby Settings", "Matchups", "Schedule",
                 "Power Rankings", "Standings", "Race Results")
_GRAPHIC_KEYS = {name.casefold(): name for name in GRAPHIC_NAMES}


def graphic_name(name):
    """The canonical spelling of a league graphic name, ignoring case and surrounding spaces, or None."""
    return _GRAPHIC_KEYS.get(name.strip().casefold()) if isinstance(name, str) else None


def event_graphics(doc, service_url):
    """{race: {name: url}} of the graphics an EventInfo's races list on the service's own origin.
    A race without a `graphics` list that names an `overlay_url` gets it as its Overlay."""
    out = {}
    for item in doc.get("races") if isinstance(doc, dict) and isinstance(doc.get("races"), list) else ():
        if not isinstance(item, dict):
            continue
        race = item.get("race")
        if not (isinstance(race, str) and RACE_RE.fullmatch(race)) or race in out:
            continue
        found = {}
        for entry in item.get("graphics") if isinstance(item.get("graphics"), list) else ():
            if not isinstance(entry, dict):
                continue
            name, url = graphic_name(entry.get("name")), same_origin(entry.get("url"), service_url)
            if name and url and name not in found:
                found[name] = url
        overlay = same_origin(item.get("overlay_url"), service_url)
        if overlay and "Overlay" not in found:
            found["Overlay"] = overlay
        if found:
            out[race] = found
    return out


def parse_widget_values(doc, forms=None):
    """WidgetValues as {id: value}, or None when it does not parse. `forms` ({id: form})
    keeps only the widgets the event listed, each cut to its form."""
    if not _version_ok(doc) or not isinstance(doc.get("widgets"), dict):
        return None
    out = {}
    for wid, value in doc["widgets"].items():
        if len(out) >= MAX_WIDGETS:
            break
        if not WIDGET_ID_RE.fullmatch(wid) or (forms is not None and wid not in forms):
            continue
        parsed = parse_widget_value(value, (forms or {}).get(wid))
        if parsed is not None:
            out[wid] = parsed
    return out


def _origin(url):
    """(scheme, host, port) of `url` with the scheme's default port, or None."""
    try:
        u = urlsplit(url)
        port = u.port or {"https": 443, "http": 80}.get(u.scheme)
    except ValueError:
        return None
    if not u.hostname or "@" in u.netloc or port is None:
        return None
    return u.scheme, u.hostname.lower(), port


def _https_link(v):
    if not isinstance(v, str) or len(v) > 2048 or _has_control(v):
        return None
    origin = _origin(v)
    return v if origin is not None and origin[0] == "https" else None


def same_origin(url, service_url):
    """`url` when it has the service URL's own scheme, host and port, else None."""
    if not isinstance(url, str) or len(url) > 2048 or _has_control(url):
        return None
    origin = _origin(url)
    return url if origin is not None and origin == _origin(service_url) else None


def parse_result_status(doc, service_url):
    """ResultStatus as {status, message, link, graphic_url}, or None. The graphic is
    kept only on the service's own scheme, host and port."""
    if not _version_ok(doc) or doc.get("status") not in STATUSES:
        return None
    message = _optional(doc, "message", MAX_MESSAGE)
    if message is _ABSENT:
        return None
    return {"status": doc["status"], "message": message,
            "link": _https_link(doc.get("link")),
            "graphic_url": same_origin(doc.get("graphic_url"), service_url)}


def _explain_http(code):
    if 300 <= code < 400:
        return "the league service answered with a redirect; racecast follows none"
    if code in (401, 403):
        return f"the league service refused the key (HTTP {code}): check LEAGUE_SERVICE_KEY"
    if code == 404:
        return "the league service does not know this (HTTP 404)"
    return f"the league service answered HTTP {code}"


def _read_bounded(r, deadline):
    """At most MAX_BODY + 1 bytes of `r`, read in chunks until `deadline` (monotonic)."""
    raw = bytearray()
    while len(raw) <= MAX_BODY:
        if time.monotonic() > deadline:
            raise ServiceError("the league service's answer took too long")
        chunk = r.read1(READ_CHUNK) if hasattr(r, "read1") else r.read(READ_CHUNK)
        if not chunk:
            break
        raw += chunk
    return bytes(raw)


def call(cfg, method, path, query=None, body=None, opener=None, timeout=SOCKET_TIMEOUT_S,
         deadline_s=READ_DEADLINE_S):
    """One bounded request; the decoded JSON answer. Raises ServiceError."""
    opener = opener or http_util.open_url
    url = cfg.url + path + ("?" + urlencode(query) if query else "")
    headers = {"Authorization": f"Bearer {cfg.key}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        headers["Content-Type"] = "application/json"
    deadline = time.monotonic() + deadline_s
    try:
        with opener(url, data=data, headers=headers, method=method, timeout=min(timeout, deadline_s),
                    allow_redirects=False) as r:
            raw = _read_bounded(r, deadline)
    except http_util.HTTPError as e:
        reason = _reason(e) if 400 <= e.code < 500 else ""
        e.close()
        raise ServiceError(_explain_http(e.code) + (f": {reason}" if reason else ""), e.code) from None
    except http_util.URLError as e:
        raise ServiceError(f"cannot reach the league service: {e.reason}") from None
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise ServiceError(f"cannot reach the league service: {type(e).__name__}") from None
    if len(raw) > MAX_BODY:
        raise ServiceError(f"the league service answered more than {MAX_BODY // 1024} KiB")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise ServiceError("the league service answered something that is not JSON") from None


def fetch_event(cfg, ref, **kw):
    """GET /v1/event?ref=: the parsed EventInfo with `overlays` ({race: url}) and `graphics`
    ({race: {name: url}}). Raises ServiceError."""
    problem = ref_problem(ref)
    if problem:
        raise ServiceError(problem)
    doc = call(cfg, "GET", "/v1/event", {"ref": ref.strip()}, **kw)
    event = parse_event(doc)
    if event is None:
        raise ServiceError("the league service's event does not match the contract (v1, at least one race)")
    return dict(event, overlays=event_overlays(doc, cfg.url), graphics=event_graphics(doc, cfg.url))


def fetch_events(cfg, **kw):
    """GET /v1/events: the events the service can load, [{ref, title, starts_at}]. Raises
    ServiceError, with code 404 from a service that has no list."""
    events = parse_events(call(cfg, "GET", "/v1/events", **kw))
    if events is None:
        raise ServiceError("the league service's event list does not match the contract (v1, events)")
    return events


def post_live(cfg, body, forms=None, **kw):
    """POST /v1/live: the parsed widget values. Raises ServiceError."""
    values = parse_widget_values(call(cfg, "POST", "/v1/live", body=body, **kw), forms)
    if values is None:
        raise ServiceError("the league service's widget values do not match the contract")
    return values


def post_result(cfg, body, **kw):
    """POST /v1/result: the parsed status. Raises ServiceError."""
    status = parse_result_status(call(cfg, "POST", "/v1/result", body=body, **kw), cfg.url)
    if status is None:
        raise ServiceError("the league service's result status does not match the contract")
    return status


def fetch_result(cfg, ref, race, **kw):
    """GET /v1/result?ref=&race=: the parsed status. Raises ServiceError."""
    status = parse_result_status(call(cfg, "GET", "/v1/result", {"ref": ref, "race": race}, **kw),
                                 cfg.url)
    if status is None:
        raise ServiceError("the league service's result status does not match the contract")
    return status


LIVE_TOP = ("state", "red_flag", "remaining", "track_name")
LIVE_ROW = ("pos", "entry", "number", "driver", "team", "class", "class_pos", "laps", "gap_s",
            "interval_s", "gap_ms", "interval_ms", "lapped", "status", "pit_stops", "last_lap_ms",
            "best_ms", "finished")
LIVE_LAP = ("entry", "driver", "team", "ms")
GAME_POS_MAX = 16               # a GT7 lobby's cars
LIVE_NULLABLE = {"state", "track_name", "stint", "lap", "remaining", "fastest", "gap_s", "interval_s", "gap_ms", "interval_ms",
                 "last_lap_ms", "best_ms"}


def _present(doc, keys):
    """The `keys` of `doc` it holds, a None only where the contract allows null."""
    return {k: doc[k] for k in keys if k in doc and (doc[k] is not None or k in LIVE_NULLABLE)}


def _live_row(r):
    row = dict(_present(r, LIVE_ROW), driver_ref="")
    game_pos = r.get("game_pos")
    if type(game_pos) is int and 1 <= game_pos <= GAME_POS_MAX:
        row["game_pos"] = game_pos
    return row


def live_state(ref, race, snap):
    """The LiveState body: an allowlist cut from an undelayed dashboard snapshot. The
    rows are `entries` in qualifying too. Without a snapshot it is an empty race, the
    keep-alive."""
    snap = snap or {}
    mode = snap.get("mode") if snap.get("mode") in MODES else "race"
    out = {"v": V, "ref": ref, "race": race, "mode": mode}
    out.update(_present(snap, LIVE_TOP))
    out.update({k: snap.get(k) for k in ("state", "track_name")})   # null until known
    out["red_flag"] = bool(snap.get("red_flag"))
    if "lap" in snap:
        lap = snap["lap"]               # the dashboard's {leader, count}
        out["lap"] = _int(lap.get("leader") if isinstance(lap, dict) else lap)
    stint = snap.get("stint")
    out["stint"] = stint if _int(stint) is not None else None
    fl = snap.get("fastest")
    out["fastest"] = _present(fl, LIVE_LAP) if isinstance(fl, dict) else None
    rows = snap.get("qualifying") if mode == "qualifying" else snap.get("entries")
    out["entries"] = [_live_row(r) for r in rows or () if isinstance(r, dict)]
    return out


class Client:
    """The live-state sender. settings_fn() -> Settings | None; body_fn() -> LiveState
    or None while there is nothing to send; forms_fn() -> {widget id: form}."""

    def __init__(self, settings_fn, body_fn, forms_fn, post=post_live,
                 clock=time.monotonic, log=LOG, history_cut=None):
        self._settings_fn, self._body_fn, self._forms_fn = settings_fn, body_fn, forms_fn
        self._history_cut = history_cut     # (form, value) -> the part delayed() hands out
        self._post, self._clock, self._log = post, clock, log
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._reload = True
        self._settings = None
        self._values = {}               # widget id -> (value, monotonic time of the answer)
        self._history = {}              # widget id -> deque of [first answer, last answer, value]
        self._backoff = 0.0
        self._next_attempt = 0.0
        self._last_sent = None
        self._last_ok = None
        self._last_error = None
        self._logged_error = None

    def reload(self):
        """Re-read the settings on the next step and run it now."""
        self._reload = True
        self._wake.set()

    def wake(self):
        """Send now, e.g. on a position change, but no sooner than MIN_GAP_S after the last send."""
        self._wake.set()

    def forget(self):
        """Drop every value, e.g. when another event is loaded."""
        with self._lock:
            self._values, self._history = {}, {}

    def values(self):
        """{widget id: value} answered within the last HOLD_S."""
        now = self._clock()
        with self._lock:
            return {k: v for k, (v, t) in self._values.items() if now - t <= HOLD_S}

    def held(self):
        """{widget id: (value, seconds it may still be shown)} within the hold."""
        now = self._clock()
        with self._lock:
            return {k: (v, HOLD_S - (now - t)) for k, (v, t) in self._values.items() if now - t <= HOLD_S}

    def delayed(self, delay_s):
        """{widget id: value} as held `delay_s` seconds ago: the newest answer at least that
        old, while its hold lasted then. Nothing before an answer is that old."""
        if not 0 <= delay_s <= HISTORY_S - HOLD_S:
            return {}
        at = self._clock() - delay_s
        out = {}
        with self._lock:
            for wid, answers in self._history.items():
                for first, last, value in reversed(answers):
                    if first <= at:
                        if at - min(last, at) <= HOLD_S:
                            out[wid] = value
                        break
        return out

    def status(self):
        with self._lock:
            now = self._clock()
            return {"configured": self._settings is not None,
                    "last_ok_age_s": None if self._last_ok is None else round(now - self._last_ok, 1),
                    "last_error": self._last_error, "backoff_s": self._backoff}

    def run(self, stop):
        while not stop.is_set():
            try:
                wait = self.step()
            except Exception as e:      # a client bug must never take the relay down
                self._error(f"league service client: {type(e).__name__}")
                wait = TICK_S
            self._wake.wait(wait)
            self._wake.clear()

    def step(self):
        """One iteration; returns the seconds until the next one is due."""
        if self._reload:
            self._reload = False
            cfg = self._settings_fn()
            with self._lock:
                if cfg != self._settings:
                    self._values, self._history, self._backoff, self._next_attempt = {}, {}, 0.0, 0.0
                self._settings = cfg
        if self._settings is None:
            return TICK_S
        now = self._clock()
        if now < self._next_attempt:
            return self._next_attempt - now
        if self._last_sent is not None and now - self._last_sent < MIN_GAP_S:
            return round(self._last_sent + MIN_GAP_S - now, 6)
        body = self._body_fn()
        if body is None:
            return TICK_S
        self._last_sent = now
        try:
            forms = self._forms_fn()
            values = self._post(self._settings, body, forms)
        except ServiceError as e:
            self._fail(str(e), now)
            return self._backoff
        with self._lock:
            done = self._clock()
            for wid, value in values.items():
                self._values[wid] = (value, done)
                self._remember(wid, self._history_cut(forms.get(wid), value) if self._history_cut else value, done)
            self._last_ok, self._backoff, self._last_error = done, 0.0, None
        if self._logged_error:
            self._log.info("league service: reachable again")
            self._logged_error = None
        return max(0.1, self._last_sent + TICK_S - self._clock())

    def _remember(self, wid, value, done):
        answers = self._history.get(wid)
        if answers is None:
            answers = self._history[wid] = collections.deque(maxlen=int(HISTORY_S / MIN_GAP_S) + 1)
        # An unchanged value only moves its last answer while the hold never lapsed in between.
        if answers and answers[-1][2] == value and done - answers[-1][1] <= HOLD_S:
            answers[-1][1] = done
        else:
            answers.append([done, done, value])
        while done - answers[0][1] > HISTORY_S:
            answers.popleft()

    def _fail(self, message, now):
        self._backoff = min(BACKOFF_MAX_S, max(BACKOFF_MIN_S, self._backoff * 2))
        self._next_attempt = now + self._backoff
        self._error(message)

    def _error(self, message):
        with self._lock:
            self._last_error = message
        if message != self._logged_error:
            self._logged_error = message
            self._log.warning("league service: %s", message)


def path_in(runtime_dir):
    return os.path.join(runtime_dir, FILENAME)


LOCK_WAIT_S = 2.0
LOCK_STALE_S = 10.0       # a lock older than this was left by a crashed process
# Windows refuses to create a file another handle still holds while it is being deleted.
_DELETE_PENDING = (PermissionError,) if os.name == "nt" else ()


def _create_lock(lock):
    os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))


@contextlib.contextmanager
def file_lock(path):
    """Serialize a read-modify-write of `path` across processes with an O_EXCL lock
    file next to it. OSError when another holder keeps it past LOCK_WAIT_S."""
    lock = path + ".lock"
    os.makedirs(os.path.dirname(os.path.abspath(lock)), exist_ok=True)
    deadline = time.monotonic() + LOCK_WAIT_S
    while True:
        try:
            _create_lock(lock)
            break
        except _DELETE_PENDING:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
            continue
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - os.path.getmtime(lock) > LOCK_STALE_S:
                    os.remove(lock)
                    continue
            if time.monotonic() >= deadline:
                raise OSError(f"{lock} is held by another process") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            os.remove(lock)


def _stored(doc):
    """A league-event.json document checked again, or None. `finished` says the current
    race has finished and waits for the next one to start counting, `done` that the
    event's last race lay behind it then, `held` that a further finish on the current race
    waits for the Director to say which race it is. `held_at` is the time of that further
    finish; it stays after a discard, so the live race is then no source for the current
    race's result."""
    if not isinstance(doc, dict) or ref_problem(doc.get("ref")):
        return None
    event = parse_event(dict(doc, v=V))
    if event is None or doc.get("current") not in [r["race"] for r in event["races"]]:
        return None
    loaded = doc.get("loaded_at")
    at, held_at = doc.get("finished_at"), doc.get("held_at")
    return dict(event, ref=doc["ref"], current=doc["current"],
                loaded_at=loaded if isinstance(loaded, str) and len(loaded) <= 40 else "",
                finished=doc.get("finished") is True, done=doc.get("done") is True,
                held=doc.get("held") is True,
                finished_at=at if _num(at) else None, held_at=held_at if _num(held_at) else None)


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read(path):
    """The loaded event {ref, title, races, widgets, current, loaded_at, finished, done,
    held, finished_at, held_at}, or None."""
    try:
        with open(path, encoding="utf-8") as fh:
            return _stored(json.load(fh))
    except (OSError, ValueError, RecursionError):
        return None


def _write(path, doc):
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".league-event-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=1)
        atomic_replace.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return _stored(doc)


GRAPHICS_FILENAME = "league-graphics.json"


def graphics_path_in(runtime_dir):
    return os.path.join(runtime_dir, GRAPHICS_FILENAME)


def store_graphics(path, ref, graphics):
    """Write the loaded event's graphics {race: {name: url}} for the Director's leg switch."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".league-graphics-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"ref": ref, "races": graphics}, fh, indent=1)
        atomic_replace.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def read_graphics(path, ref):
    """{name: url} per race of the event `ref`, or {} when the file names another event."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(doc, dict) or doc.get("ref") != ref or not isinstance(doc.get("races"), dict):
        return {}
    return {race: {name: url for name, url in names.items() if graphic_name(name) == name and isinstance(url, str)}
            for race, names in doc["races"].items() if isinstance(race, str) and isinstance(names, dict)}


def store(path, ref, event, now=None):
    """Write the loaded event. The current race and its finished and done marks stay
    when the reloaded event still lists it, else it is the first race. Returns what was
    written."""
    with file_lock(path):
        old = read(path)
        races = [r["race"] for r in event["races"]]
        keep = old is not None and old["ref"] == ref and old["current"] in races
        stamp = datetime.datetime.fromtimestamp(time.time() if now is None else now, datetime.timezone.utc)
        doc = dict(event, ref=ref, current=old["current"] if keep else races[0],
                   loaded_at=stamp.strftime("%Y-%m-%dT%H:%M:%SZ"))
        if keep:
            doc.update({k: old[k] for k in ("finished", "done", "held", "finished_at", "held_at")})
        return _write(path, doc)


def update(path, **fields):
    """Change the loaded event's `current`, `finished`, `done`, `held`, `finished_at` or
    `held_at`; the stored event, or None without one. ValueError for a race the event does not list."""
    with file_lock(path):
        old = read(path)
        if old is None:
            return None
        if "current" in fields and fields["current"] not in [r["race"] for r in old["races"]]:
            raise ValueError("the event does not list that race")
        return _write(path, dict(old, **fields))


def relay_settings(profile_env_path, environ=None):
    """(Settings or None, problem) for the relay: the simulated service in simulation
    mode, else LEAGUE_SERVICE_URL and LEAGUE_SERVICE_KEY from the league's profile.env,
    read on every call so an edit applies without a restart."""
    environ = os.environ if environ is None else environ
    if simulation.active(environ):
        url = simulation.endpoint(simulation.LEAGUE_SERVICE_URL, environ)
        return settings(url, environ.get(simulation.LEAGUE_SERVICE_KEY, "") if url else "")
    env = {}
    if profile_env_path:
        try:
            with open(profile_env_path, encoding="utf-8") as fh:
                env = timing_host._parse_env(fh.read())
        except OSError:
            env = {}
    return settings(env.get("LEAGUE_SERVICE_URL", ""), env.get("LEAGUE_SERVICE_KEY", ""))


def clear(path):
    try:
        atomic_replace.retry_windows_file_operation(lambda: os.remove(path))
    except FileNotFoundError:
        pass  # no event loaded


class GraphicError(Exception):
    """A refused or failed graphic fetch, worded for the producer."""


def fetch_graphic(cfg, url, dest, opener=None, deadline_s=READ_DEADLINE_S):
    """Fetch the result graphic at `url` into `dest`: only from the service's own scheme,
    host and port, no redirect, PNG only, at most MAX_GRAPHIC bytes. Raises GraphicError."""
    if same_origin(url, cfg.url) is None:
        raise GraphicError("the graphic is not on the league service's own host and port")
    opener = opener or http_util.open_url
    deadline = time.monotonic() + deadline_s
    raw = bytearray()
    try:
        with opener(url, headers={"Authorization": f"Bearer {cfg.key}", "Accept": "image/png"},
                    timeout=min(SOCKET_TIMEOUT_S, deadline_s), allow_redirects=False) as r:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            while len(raw) <= MAX_GRAPHIC:
                if time.monotonic() > deadline:
                    raise GraphicError("the graphic took too long")
                chunk = r.read1(READ_CHUNK) if hasattr(r, "read1") else \
                    r.read(READ_CHUNK)
                if not chunk:
                    break
                raw += chunk
    except http_util.HTTPError as e:
        e.close()
        raise GraphicError(f"the graphic answered HTTP {e.code}") from None
    except (http_util.URLError, OSError, ValueError, http.client.HTTPException) as e:
        raise GraphicError(f"cannot fetch the graphic: {type(e).__name__}") from None
    if len(raw) > MAX_GRAPHIC:
        raise GraphicError(f"the graphic is larger than {MAX_GRAPHIC // (1024 * 1024)} MB")
    if ctype != "image/png" or not raw.startswith(PNG_MAGIC):
        raise GraphicError("the graphic is not a PNG")
    folder = os.path.dirname(os.path.abspath(dest))
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".graphic-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw)
        atomic_replace.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest
