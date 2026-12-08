"""League result export (#1254): the final classification to the league's own service.

Spec: src/docs/design/league-service.md ("Result"). When the race state turns
`finished`, the relay builds the contract's Result from the race service (classification
with roster team and number, each car's best counted lap, the confirmed fastest lap) and
the steward events of the audit log and the recording, keeps it in the race recording
and sends it on its own thread with retries. Nothing waits for the answer.

The loaded event (league-event.json) names the reference and the current race. Only the
Director moves the current race; a further finish on a race that already has a result
waits for the Director to send it again or as another race. Each send's answer lands in
runtime/<profile>/league-results.json, a returned graphic (same scheme, host and port as
the service, PNG only, up to 4 MiB) in runtime/<profile>/league-graphics/. Stdlib only.
"""
import datetime
import hashlib
import http.client
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time

import atomic_replace
import http_util
import league_service

RESULTS = "league-results.json"
GRAPHICS = "league-graphics"
GRAPHIC_TARGET = "Race Results"        # the OBS source and Sheet graphic a take replaces
MAX_GRAPHIC = 4 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_DETAIL = 200
MAX_STATUSES = 64
RETRY_MIN_S = 2.0
RETRY_MAX_S = 60.0
FOLLOW_UP_S = 5.0          # a pending answer or one without a graphic is asked again this often
FOLLOW_UP_MAX_S = 900.0    # for at most this long after the send
COUNTING = ("racing", "final_lap", "finishing")
RACE_START_ACTIONS = ("reset", "new_event", "race_start")
EVENT_KINDS = ("red_flag", "disconnect", "correction")
ROW_KEYS = ("pos", "entry", "number", "driver", "team", "class", "class_pos", "laps", "gap_s",
            "interval_s", "lapped", "status", "pit_stops", "last_lap_ms", "best_ms", "finished")
NULLABLE = {"gap_s", "interval_s", "last_lap_ms", "best_ms"}
LAP_KEYS = ("entry", "driver", "team", "ms")

LOG = logging.getLogger("racecast.league_result")
_files_lock = threading.Lock()


def iso(t):
    """A wall time as UTC ISO 8601 with a Z."""
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read_audit(path, until):
    """The audit log's records with a time up to `until`, oldest first."""
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and _num(rec.get("ts")) and rec["ts"] <= until:
                    out.append(rec)
    except OSError:
        pass  # no audit log yet
    return out


def race_start(records, started_at=None):
    """When the race the result belongs to began: the latest of the recording's start
    and the last race start, reset or new event in the audit log."""
    marks = [r["ts"] for r in records if r.get("action") in RACE_START_ACTIONS]
    if _num(started_at):
        marks.append(started_at)
    return max(marks, default=0.0)


def _detail(text):
    return text if len(text) <= MAX_DETAIL else text[:MAX_DETAIL - 1] + "…"


def _correction_detail(rec):
    parts = []
    if _num(rec.get("metres")) and rec["metres"]:
        parts.append(f"{rec['metres']:+.1f} m")
    if _num(rec.get("pit_stops")) and rec["pit_stops"]:
        parts.append(f"{rec['pit_stops']:+d} pit stop{'s' if abs(rec['pit_stops']) != 1 else ''}")
    text = ", ".join(parts) or "correction"
    reason = rec.get("reason")
    return _detail(f"{text}: {reason}" if isinstance(reason, str) and reason.strip() else text)


def steward_events(records, disconnects, since, until):
    """The Result's events between `since` and `until`: each red flag once while it is
    held, Race Control's distance and pit stop corrections, confirmed disconnects and those
    Race Control recorded by hand. Never who acted."""
    out, held = [], False
    for rec in sorted(records, key=lambda r: r["ts"]):
        action = rec.get("action")
        if action in ("release",) + RACE_START_ACTIONS:
            held = False
            continue
        if action == "red_flag" and held:
            continue
        held = held or action == "red_flag"
        if not since <= rec["ts"] <= until:
            continue
        if action == "red_flag":
            mode = rec.get("mode") if isinstance(rec.get("mode"), str) and rec.get("mode") else ""
            out.append((rec["ts"], {"kind": "red_flag", "at": iso(rec["ts"]),
                                    "detail": _detail(f"red flag, restart {mode}" if mode else "red flag")}))
        elif action == "correct" and isinstance(rec.get("entry"), str):
            out.append((rec["ts"], {"kind": "correction", "at": iso(rec["ts"]), "entry": rec["entry"],
                                    "detail": _correction_detail(rec)}))
    for ev in disconnects or ():
        at = ev.get("last_packet") if _num(ev.get("last_packet")) else ev.get("opened")
        if not _num(at) or not since <= at <= until or not isinstance(ev.get("entry"), str):
            continue
        text = "disconnect recorded by Race Control" if ev.get("hand") else "confirmed disconnect"
        if _num(ev.get("dropout_s")):
            text += f", no data for {ev['dropout_s']:.0f} s"
        out.append((at, {"kind": "disconnect", "at": iso(at), "entry": ev["entry"], "detail": text}))
    return [e for _t, e in sorted(out, key=lambda x: x[0])]


def _row(r):
    row = {k: r[k] for k in ROW_KEYS if k in r and (r[k] is not None or k in NULLABLE)
           and not isinstance(r[k], (dict, list))}
    row["driver_ref"] = ""
    return row


def body(ref, race, source, finished_at, events):
    """The contract's Result from a race service's result_source()."""
    out = {"v": league_service.V, "ref": ref, "race": race, "finished_at": iso(finished_at),
           "entries": [_row(r) for r in source.get("entries") or () if isinstance(r, dict)],
           "events": list(events)}
    if source.get("track_name"):
        out["track_name"] = source["track_name"]
    fl = source.get("fastest")
    out["fastest"] = {k: fl[k] for k in LAP_KEYS if fl.get(k) is not None} if isinstance(fl, dict) else None
    return out


def clean_body(doc):
    """A Result read back from a recording, cut to the contract's allowlist again."""
    doc = doc if isinstance(doc, dict) else {}
    out = {"v": league_service.V, "ref": doc.get("ref"), "race": doc.get("race"),
           "entries": [_row(r) for r in doc.get("entries") or () if isinstance(r, dict)],
           "events": [{k: e[k] for k in ("kind", "at", "entry", "detail") if isinstance(e.get(k), str)}
                      for e in doc.get("events") or ()
                      if isinstance(e, dict) and e.get("kind") in EVENT_KINDS and isinstance(e.get("at"), str)]}
    for key in ("finished_at", "track_name"):
        if isinstance(doc.get(key), str):
            out[key] = doc[key]
    fl = doc.get("fastest")
    out["fastest"] = {k: fl[k] for k in LAP_KEYS if fl.get(k) is not None} if isinstance(fl, dict) else None
    for e in out["events"]:
        if "detail" in e:
            e["detail"] = _detail(e["detail"])
    return out


def build(source, ref, race, finished_at, now):
    """(body, stored doc) of a race that finished at `finished_at`, with the steward
    events up to `now`, so a correction after the finish is in a resend."""
    records = read_audit(source.get("audit_path"), now) if source.get("audit_path") else []
    since = race_start([r for r in records if r["ts"] <= finished_at], source.get("started_at"))
    events = steward_events(records, source.get("disconnects"), since, now)
    doc = body(ref, race, source, finished_at, events)
    return doc, {"ref": ref, "race": race, "finished_at": finished_at, "body": doc}


# --- statuses ---------------------------------------------------------------------

def results_path(runtime_dir):
    return os.path.join(runtime_dir, RESULTS)


def read_statuses(path):
    """Every recorded send, newest first."""
    try:
        with open(path, encoding="utf-8") as fh:
            items = json.load(fh).get("items")
    except (OSError, ValueError, AttributeError):
        return []
    items = [i for i in items if isinstance(i, dict) and isinstance(i.get("race"), str)] \
        if isinstance(items, list) else []
    return sorted(items, key=lambda i: i.get("updated_at") or 0, reverse=True)


def status_of(path, ref, race):
    return next((i for i in read_statuses(path) if i.get("ref") == ref and i.get("race") == race), None)


def record_status(path, ref, race, **fields):
    """Merge `fields` into the status of (ref, race) and keep the newest MAX_STATUSES."""
    with _files_lock, league_service.file_lock(path):
        items = read_statuses(path)
        old = next((i for i in items if i.get("ref") == ref and i.get("race") == race), {})
        new = dict(old, ref=ref, race=race, updated_at=time.time(), **fields)
        items = [new] + [i for i in items if i is not old][:MAX_STATUSES - 1]
        folder = os.path.dirname(os.path.abspath(path))
        os.makedirs(folder, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".league-results-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump({"items": items}, fh, indent=1)
            atomic_replace.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return new


# --- graphic ----------------------------------------------------------------------

def graphic_name(ref, race):
    """A file name for the graphic of (ref, race) that holds no path character;
    ValueError for a race outside the contract's charset."""
    if not isinstance(race, str) or not league_service.RACE_RE.fullmatch(race):
        raise ValueError("the race id is not a contract race id")
    slug = re.sub(r"[^A-Za-z0-9_-]", "_", ref)[:40]
    return f"{slug}-{hashlib.sha256(ref.encode('utf-8')).hexdigest()[:8]}-{race}.png"


class GraphicError(Exception):
    """A refused or failed graphic fetch, worded for the producer."""


def fetch_graphic(cfg, url, dest, opener=None, deadline_s=league_service.READ_DEADLINE_S):
    """Fetch the result graphic at `url` into `dest`: only from the service's own scheme,
    host and port, no redirect, PNG only, at most MAX_GRAPHIC bytes. Raises GraphicError."""
    if league_service.same_origin(url, cfg.url) is None:
        raise GraphicError("the graphic is not on the league service's own host and port")
    opener = opener or http_util.open_url
    deadline = time.monotonic() + deadline_s
    raw = bytearray()
    try:
        with opener(url, headers={"Authorization": f"Bearer {cfg.key}", "Accept": "image/png"},
                    timeout=min(league_service.SOCKET_TIMEOUT_S, deadline_s), allow_redirects=False) as r:
            ctype = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            while len(raw) <= MAX_GRAPHIC:
                if time.monotonic() > deadline:
                    raise GraphicError("the graphic took too long")
                chunk = r.read1(league_service.READ_CHUNK) if hasattr(r, "read1") else \
                    r.read(league_service.READ_CHUNK)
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


def install_graphic(staged, graphics_dir, slot=GRAPHIC_TARGET):
    """Copy a staged result graphic over the graphic `slot` (a file stem); its path."""
    if not os.path.isfile(staged):
        raise FileNotFoundError(staged)
    dest = os.path.join(graphics_dir, slot + ".png")
    os.makedirs(graphics_dir, exist_ok=True)
    # A plain new file gets the user's umask, like the Sheet download it replaces.
    tmp = os.path.join(graphics_dir, f".race-results-{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        shutil.copyfile(staged, tmp)
        atomic_replace.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dest


# --- one send ---------------------------------------------------------------------

def send(cfg, doc, runtime_dir, post=None, fetch=None):
    """POST one Result and file the answer and its graphic. The status record; raises
    league_service.ServiceError after recording the failure."""
    ref, race = doc["ref"], doc["race"]
    path = results_path(runtime_dir)
    try:
        answer = (post or league_service.post_result)(cfg, doc)
    except league_service.ServiceError as e:
        old = status_of(path, ref, race) or {}
        record_status(path, ref, race, state="failed", error=str(e), final=is_final(e),
                      attempts=(old.get("attempts") or 0) + 1)
        raise
    try:
        return _file_answer(cfg, ref, race, answer, runtime_dir, fetch, state="sent", sent_at=time.time(),
                            attempts=0, error="", final=False)
    except OSError as e:
        # The service has the result; only this machine could not keep its answer.
        return dict(answer, ref=ref, race=race, state="sent", local_error=f"answer not saved here: {e}")


def is_final(error):
    """Whether a failed send is a refusal that a retry cannot change."""
    return getattr(error, "code", None) in league_service.FINAL_CODES


def refresh(cfg, ref, race, runtime_dir, get=None, fetch=None):
    """GET the status of a result sent earlier and file it. Raises ServiceError."""
    answer = (get or league_service.fetch_result)(cfg, ref, race)
    return _file_answer(cfg, ref, race, answer, runtime_dir, fetch, error="")


def _file_answer(cfg, ref, race, answer, runtime_dir, fetch, **fields):
    fields.update(status=answer["status"], message=answer["message"], link=answer["link"])
    graphic, problem = None, ""
    old = status_of(results_path(runtime_dir), ref, race) or {}
    source = old.get("graphic_src") or ""
    url = answer.get("graphic_url")
    if url and (url != source or not old.get("graphic")):
        try:
            dest = os.path.join(runtime_dir, GRAPHICS, graphic_name(ref, race))
            (fetch or fetch_graphic)(cfg, url, dest)
            graphic, source = os.path.basename(dest), url
        except (GraphicError, ValueError) as e:
            problem = str(e)
    if graphic is None and not problem:
        graphic = old.get("graphic")
    return record_status(results_path(runtime_dir), ref, race, graphic=graphic, graphic_error=problem,
                         graphic_src=source, **fields)


# --- relay ------------------------------------------------------------------------

class Exporter:
    """The relay's result export. `source` is the race service (race_state,
    result_source, store_result, recording_results); `settings_fn()` gives the league
    service Settings or None. observe() runs on the dashboard tick, run() on its own
    thread."""

    def __init__(self, runtime_dir, settings_fn, source, wall=time.time, clock=time.monotonic,
                 log=LOG, post=None, fetch=None, armed=True, get=None):
        self._dir = runtime_dir
        self._event_path = league_service.path_in(runtime_dir)
        self._settings_fn, self._source = settings_fn, source
        self._wall, self._clock, self._log = wall, clock, log
        self._post, self._fetch, self._get = post, fetch, get
        self._follow = {}              # (ref, race) -> {"next", "until"}: status asked again until final
        self._follow_gen = 0           # raised when follow-ups end, so an answer in flight adds none
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._jobs = {}                # (ref, race) -> {"doc", "next", "tries"}
        self._unsaved = {}             # (ref, race) -> a sent answer this machine could not keep
        self._last = None
        self._armed = armed

    def arm(self):
        """Start acting on the race state; the relay arms it once it owns its port. A
        send the previous relay left unfinished is marked as such, never resumed."""
        self._armed = True
        path = results_path(self._dir)
        for item in read_statuses(path):
            if item.get("state") == "sending" or (item.get("state") == "failed" and not item.get("final")):
                record_status(path, item.get("ref"), item["race"], state="failed", final=True,
                              error="not sent: the relay restarted before it went out; send it again")

    # The tick ---------------------------------------------------------------------

    def observe(self, state):
        """Act on the race state of one tick: a finish exports. Only the Director moves the
        event to another race. The first state seen is the baseline, so a relay restart
        never sends again."""
        if state is None or not self._armed:
            return
        last = self._last
        if state in COUNTING and last not in COUNTING and last is not None:
            self._source.mark_race_start()
        elif state == "finished" and last not in (None, "finished"):
            self._finished()
        self._last = state      # only after the action, so a failed one runs again next tick

    def _finished(self):
        now = self._wall()
        ev = league_service.read(self._event_path)
        held = ev is not None and ev["finished"]
        ref, race = (ev["ref"], ev["current"]) if ev is not None else (None, None)
        # Until the Director decides, a held finish belongs to no race of the event.
        doc, stored = build(self._source.result_source(), ref, None if held else race, now, now)
        if not self._source.store_result(stored):
            self._log.warning("league result: the race recording could not keep the result")
        if ev is None:
            return
        if held:
            league_service.update(self._event_path, held=True, finished_at=now)
            self._log.info("league result: %s already has a result, the new finish waits for the Director",
                           race)
            return
        self._queue(doc)
        league_service.update(self._event_path, finished=True, held=False, finished_at=now)

    # Operator actions -------------------------------------------------------------

    def resend(self, race=None):
        """Send the result of `race` (default the current one) again: rebuilt from the
        live race while it still stands finished, else the copy in the recording."""
        ev = league_service.read(self._event_path)
        if ev is None:
            return {"ok": False, "error": "no league event loaded"}
        race = race or ev["current"]
        if race not in [r["race"] for r in ev["races"]]:
            return {"ok": False, "error": f"the event does not list race {race}"}
        live = race == ev["current"] and ev["finished"] and self._source.race_state() == "finished"
        if live:
            at = ev["finished_at"] if ev["finished_at"] is not None else self._wall()
            doc, stored = build(self._source.result_source(), ev["ref"], race, at, self._wall())
            self._source.store_result(stored)
            league_service.update(self._event_path, held=False)
        else:
            kept = [r for r in self._source.recording_results() if (r.get("ref"), r.get("race")) == (ev["ref"], race)]
            if not kept:
                return {"ok": False, "error": f"race {race} has no result in the race recording yet; "
                                             "a race finished before the event was loaded goes from Recording"}
            doc = dict(clean_body(kept[-1]["body"]), ref=ev["ref"], race=race)
        self._queue(doc)
        return {"ok": True, "ref": ev["ref"], "race": race, "rebuilt": live}

    def assign_finished(self, race):
        """Send the live finished race as the result of `race` and make it current: the
        Director's answer to a finish on a race that already had a result."""
        ev = league_service.read(self._event_path)
        if ev is None:
            return {"ok": False, "error": "no league event loaded"}
        if race not in [r["race"] for r in ev["races"]]:
            return {"ok": False, "error": f"the event does not list race {race}"}
        if not ev["held"]:
            return {"ok": False, "error": "no held finish to send"}
        if race == ev["current"]:
            return {"ok": False, "error": f"{race} is the race that already has a result"}
        if self._source.race_state() != "finished":
            return {"ok": False, "error": "no finished race to send"}
        at = ev["finished_at"] if ev["finished_at"] is not None else self._wall()
        doc, stored = build(self._source.result_source(), ev["ref"], race, at, self._wall())
        self._source.store_result(stored)
        league_service.update(self._event_path, current=race, finished=True, held=False, done=False,
                              finished_at=at)
        self._queue(doc)
        return {"ok": True, "ref": ev["ref"], "race": race}

    def discard_held(self):
        """Drop a held finish: the current race keeps its result and nothing is sent."""
        ev = league_service.read(self._event_path)
        if ev is None or not ev["held"]:
            return {"ok": False, "error": "no held finish to discard"}
        league_service.update(self._event_path, held=False)
        return {"ok": True}

    def set_race(self, race):
        """The Director sets the current race; it counts as not finished yet. Refused while a
        finish is held, which the Director sends or discards first."""
        ev = league_service.read(self._event_path)
        if ev is not None and ev["held"]:
            return {"ok": False, "error": "a finish waits for your choice: SEND AGAIN, SEND AS or DISCARD first"}
        try:
            ev = league_service.update(self._event_path, current=race, finished=False, done=False,
                                       held=False, finished_at=None)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        if ev is None:
            return {"ok": False, "error": "no league event loaded"}
        self._end_follow_ups()
        return {"ok": True, "current": ev["current"]}

    def install_leg_graphics(self, graphics_dir, expected, reload_obs):
        """Put the current race's league graphics in their slots, as the event load does.
        {installed, warnings, obs}."""
        import league_graphics
        ev = league_service.read(self._event_path)
        if ev is None:
            return {"installed": {}, "warnings": [], "obs": True}
        graphics = league_service.read_graphics(league_service.graphics_path_in(self._dir), ev["ref"])
        current = graphics.get(ev["current"], {})
        cfg, problem = self._settings_fn()
        if cfg is None and current:
            return {"installed": {}, "warnings": [f"league graphics not loaded: {problem or 'no league service'}"],
                    "obs": True}
        return league_graphics.install(cfg, ev["ref"], ev["current"], current, graphics_dir, expected,
                                       fetch=self._fetch or fetch_graphic, reload_obs=reload_obs)

    def status(self):
        """The panel's view: the event, where it stands, the result statuses and the
        sends still waiting. Never the key."""
        cfg, problem = self._settings_fn()
        ev = league_service.read(self._event_path)
        out = {"configured": cfg is not None, "problem": problem, "event": None, "results": [],
               "queued": [], "note": "", "watching": self._armed and self._last is not None}
        if ev is None:
            return out
        out["event"] = {k: ev[k] for k in ("ref", "title", "races", "current", "finished", "done", "held")}
        out["results"] = [i for i in read_statuses(results_path(self._dir)) if i.get("ref") == ev["ref"]]
        with self._lock:
            unsaved = {race: a for (ref, race), a in self._unsaved.items() if ref == ev["ref"]}
        out["results"] = [i for i in out["results"] if i["race"] not in unsaved] + list(unsaved.values())
        with self._lock:
            out["queued"] = [{"race": race, "tries": job["tries"]} for (ref, race), job in self._jobs.items()
                             if ref == ev["ref"]]
        return out

    def staged_graphic(self, race):
        """The fetched graphic of `race` in the loaded event, or None."""
        ev = league_service.read(self._event_path)
        if ev is None or not isinstance(race, str) or race not in [r["race"] for r in ev["races"]]:
            return None
        path = os.path.join(self._dir, GRAPHICS, graphic_name(ev["ref"], race))  # listed races match RACE_RE
        return path if os.path.isfile(path) else None

    # The sender -------------------------------------------------------------------

    def _queue(self, doc):
        key = (doc["ref"], doc["race"])
        self._end_follow_ups()
        with self._lock:
            self._jobs[key] = {"doc": doc, "next": 0.0, "tries": 0}
        record_status(results_path(self._dir), doc["ref"], doc["race"], state="sending", error="")
        self._wake.set()

    def run(self, stop):
        while not stop.is_set():
            try:
                wait = self.step()
            except Exception as e:      # noqa: BLE001  the sender never takes the relay down
                self._log.warning("league result sender: %s", type(e).__name__)
                wait = RETRY_MIN_S
            self._wake.wait(wait)
            self._wake.clear()

    def step(self):
        """Send the jobs that are due; the seconds until the next one."""
        now = self._clock()
        with self._lock:
            due = [(k, j) for k, j in self._jobs.items() if j["next"] <= now]
        for key, job in due:
            self._attempt(key, job)
        self._follow_up(now)
        with self._lock:
            waits = [j["next"] - self._clock() for j in self._jobs.values()]
            waits += [f["next"] - self._clock() for f in self._follow.values()]
        return max(0.1, min(waits)) if waits else RETRY_MAX_S

    def _end_follow_ups(self):
        with self._lock:
            self._follow.clear()
            self._follow_gen += 1

    def _keep_following(self, key, answer, now, gen, until=None):
        """Ask again while the answer is pending or names no graphic, within FOLLOW_UP_MAX_S,
        unless the follow-ups ended (generation `gen`) or this one did while its answer ran."""
        with self._lock:
            if gen != self._follow_gen or (until is not None and key not in self._follow):
                return
            until = until if until is not None else now + FOLLOW_UP_MAX_S
            if (answer.get("status") == "stored" and answer.get("graphic")) or now + FOLLOW_UP_S > until:
                self._follow.pop(key, None)
            else:
                self._follow[key] = {"next": now + FOLLOW_UP_S, "until": until}

    def _follow_up(self, now):
        with self._lock:
            due = [(k, dict(f)) for k, f in self._follow.items() if f["next"] <= now]
            gen = self._follow_gen
        if not due:
            return
        ev = league_service.read(self._event_path)
        if ev is None:
            self._end_follow_ups()
            return
        for key, follow in due:
            if ev["ref"] != key[0]:
                with self._lock:
                    self._follow.pop(key, None)
                continue
            cfg, _problem = self._settings_fn()
            try:
                if cfg is None:
                    raise league_service.ServiceError("no league service configured")
                answer = refresh(cfg, key[0], key[1], self._dir, get=self._get, fetch=self._fetch)
            except (league_service.ServiceError, OSError) as e:
                self._log.info("league result %s: status not read yet (%s)", key[1], type(e).__name__)
                answer = {}
            self._keep_following(key, answer, self._clock(), gen, follow["until"])

    def _attempt(self, key, job):
        with self._lock:
            gen = self._follow_gen
        cfg, problem = self._settings_fn()
        try:
            if cfg is None:
                raise league_service.ServiceError(problem or "no league service configured")
            answer = send(cfg, job["doc"], self._dir, post=self._post, fetch=self._fetch)
        except (league_service.ServiceError, OSError) as e:
            if cfg is None or isinstance(e, OSError):
                try:
                    record_status(results_path(self._dir), key[0], key[1], state="failed", error=str(e))
                except OSError:
                    pass  # the retry below still runs
            with self._lock:
                if self._jobs.get(key) is job and is_final(e):
                    del self._jobs[key]
                    self._log.warning("league result %s: %s (not retried)", key[1], e)
                    return
                if self._jobs.get(key) is job:
                    job["tries"] += 1
                    job["next"] = self._clock() + min(RETRY_MAX_S, RETRY_MIN_S * 2 ** (job["tries"] - 1))
            self._log.warning("league result %s: %s (retrying)", key[1], e)
            return
        self._keep_following(key, answer, self._clock(), gen)
        with self._lock:
            if self._jobs.get(key) is job:
                del self._jobs[key]
            if answer.get("local_error"):
                self._unsaved[key] = answer
            else:
                self._unsaved.pop(key, None)
        if answer.get("local_error"):
            self._log.warning("league result %s sent, %s", key[1], answer["local_error"])
        else:
            self._log.info("league result %s sent", key[1])
