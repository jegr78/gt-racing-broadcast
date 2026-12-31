"""The named roots of `expect` checks: relay, obs, sheet, webhook, race, league, with CTC ctc
and standin, and timing_host and ingest where the event has them (`page(role)` is the engine's). Each read is fresh; a service that does not
answer is `Unresolved`."""
import ast
import http.client
import json
import re
from urllib.parse import parse_qs, urlencode, urlsplit

import expect

Probe, Unresolved, View = expect.Probe, expect.Unresolved, expect.View

TIMEOUT_S = 3.0
# The relay GETs that only read; many other relay GETs are controls (`/next`, `/setup/set/...`).
RELAY_READS = frozenset({
    "/status", "/drivers/race", "/drivers/race/recording", "/drivers/data", "/setup/data", "/hud/data",
    "/splitscreen/data", "/intermission/data", "/timer/data", "/chat/data", "/cues/data",
    "/schedule/data", "/crew/data", "/qualifying/data", "/event-notes/data", "/league-widgets/data",
    "/health-monitor/data"})
RELAY_ROOTS = ("relay", "relay_b")
READ_ONLY = {"ctc": ("result", "event"), "standin": ("log", "messages")}
_WEBHOOK = re.compile(r"/webhooks/(\d+)/")
THREADS = (10, 11, 12)          # Discord's announcement, public and private thread types


def relay_read(path):
    """`path` when it is one of RELAY_READS, else ValueError."""
    if not isinstance(path, str) or path not in RELAY_READS:
        raise ValueError(f"relay.get reads only {', '.join(sorted(RELAY_READS))}, not {path!r}")
    return path


def check_relay_reads(tree):
    """ValueError unless every `relay.get(...)` or `relay_b.get(...)` in a compiled check names one of RELAY_READS
    as a literal and `ctc` and `standin` are used only through their READ_ONLY members."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in READ_ONLY \
                and node.attr not in READ_ONLY[node.value.id]:
            raise ValueError(f"{node.value.id} offers only {', '.join(READ_ONLY[node.value.id])}, not {node.attr!r}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" \
                and isinstance(node.func.value, ast.Name) and node.func.value.id in RELAY_ROOTS:
            if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant):
                raise ValueError("relay.get takes one path written as a string")
            relay_read(node.args[0].value)


def http_json(base, path, method="GET", body=None, timeout=TIMEOUT_S, headers=None):
    """(status, parsed JSON or {"body": text}) from a loopback service."""
    u = urlsplit(base)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost"):
        raise ValueError(f"only loopback http services, not {base!r}")
    data = None if body is None else json.dumps(body).encode()
    head = {"Content-Type": "application/json"} if data is not None else {}
    head.update(headers or {})
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    try:
        conn.request(method, path, body=data, headers=head)
        resp = conn.getresponse()
        raw = resp.read()
        status = resp.status
    finally:
        conn.close()
    try:
        return status, json.loads(raw) if raw else {}
    except ValueError:
        return status, {"body": raw.decode("utf-8", "replace")[:2000]}


def _get(base, path, headers=None):
    try:
        status, data = http_json(base, path, headers=headers)
    except (OSError, http.client.HTTPException) as exc:
        raise Unresolved(f"GET {path}: {exc}") from None
    if status != 200:
        raise Unresolved(f"GET {path}: HTTP {status}")
    return data


class RelayProbe(Probe):
    """`relay.status` (GET /status), `relay.up`, `relay.port`, `relay.get('/path')`. A check
    may poll many times, so `get` reads only RELAY_READS and refuses any other path
    before it sends a request."""
    fields = ("status", "up", "port")
    calls = ("get",)

    def __init__(self, base):
        self.base = base

    @property
    def status(self):
        return View(_get(self.base, "/status"))

    @property
    def port(self):
        return urlsplit(self.base).port

    @property
    def up(self):
        try:
            _get(self.base, "/status")
            return True
        except Unresolved:
            return False

    def get(self, path):
        try:
            return _get(self.base, relay_read(path))
        except ValueError as exc:
            raise Unresolved(str(exc)) from None


class CtcProbe(Probe):
    """CTC's racecast league service, read with the run's key: `ctc.result(ref, race)`
    (status, message, graphic_url) and `ctc.event(ref)`."""
    calls = ("result", "event")

    def __init__(self, base, key):
        self.base, self._key = base, key

    def _read(self, path, **query):
        return View(_get(self.base, f"{path}?{urlencode(query)}", {"Authorization": f"Bearer {self._key}"}))

    def result(self, ref, race):
        return self._read("/racecast/v1/result", ref=ref, race=race)

    def event(self, ref):
        return self._read("/racecast/v1/event", ref=ref)


def field_paths(docs, under=""):
    """The dotted paths of every field in `docs`, lists seen through: those of the rows below
    the top-level key `under`, or without it every path outside `entries` and `league`."""
    found = set()

    def walk(value, prefix):
        if isinstance(value, dict):
            for key, item in value.items():
                found.add(prefix + key)
                walk(item, f"{prefix}{key}.")
        elif isinstance(value, list):
            for item in value:
                walk(item, prefix)
    for doc in docs:
        walk(doc.get(under) if under else {k: v for k, v in doc.items() if k not in ("entries", "league")}, "")
    if not found:
        raise Unresolved(f"no field received{f' under {under}' if under else ''}")
    return sorted(found)


def first_laps(records):
    """{(entry or driver, laps): time} of the first record that shows a car with that many laps,
    lap 1 on. A public body's league table names its drivers with their laps too."""
    seen = {}
    for at, doc in records:
        cars = [(name, r.get("laps")) for r in doc.get("entries") or () for name in (r.get("entry"), r.get("driver"))]
        for widget in doc.get("league") or ():
            cars += [(r["name"], int(r["value"])) for r in (widget["value"].get("rows") or ()) if r["value"].isdigit()]
        for name, laps in cars:
            if name and (laps or 0) >= 1:
                seen.setdefault((name, laps), at)
    return seen


class LeagueProbe(Probe):
    """The simulated league service: `league.live_count`, `league.unauthorized`, `league.rejected`,
    `league.paths('')` (every field path the live state ever carried outside its rows),
    `league.paths('entries')` (those of its rows) and `league.result('leg-1')` (the stored result's body)."""
    fields = ("live_count", "unauthorized", "rejected")
    calls = ("paths", "result")

    def __init__(self, sim):
        self.sim = sim

    def paths(self, under):
        return field_paths([c["body"] for c in self.sim.calls(call="live")], under)

    @property
    def live_count(self):
        return len(self.sim.calls(call="live"))

    @property
    def unauthorized(self):
        return self.sim.unauthorized

    @property
    def rejected(self):
        return self.sim.rejected

    def result(self, race):
        for (_ref, name), body in list(self.sim.results.items()):
            if name == race:
                return View(body)
        raise Unresolved(f"no result of {race!r}")


class TimingHostProbe(Probe):
    """The simulated timing host: `connections` (publisher connections so far), `connected`,
    `states`, `ended`, `unauthorized`, `problems` (frames off the protocol), `brands` (logo keys),
    `last` (the newest public body), `timing_host.paths('entries')` as `league.paths`, `timing_host.paths('league')` for the widget block, and
    `lag`: how many seconds after the undelayed live state the host first saw a car's lap
    count, in the timing or the league table, the shortest of all cars and laps. `desk` is the
    public Race Engineer desk's room (`TimingHostSim.desk`)."""
    fields = ("connections", "connected", "states", "ended", "unauthorized", "problems", "brands", "last", "lag")
    calls = ("paths",)

    def __init__(self, sim, league):
        self.sim, self.league = sim, league

    def resolve(self, name):
        if name in ("lag", *self.calls):
            return getattr(self, name)
        if name == "desk":
            return expect.wrap(self.sim.desk())
        if name not in self.fields:
            return super().resolve(name)
        value = self.sim.snapshot()[name]
        if value is None:
            raise Unresolved(f"the timing host has no {name} yet")
        return expect.wrap(value)

    def paths(self, under):
        return field_paths([b["data"] for b in self.sim.received()], under)

    @property
    def lag(self):
        live = first_laps((c["time"], c["body"]) for c in self.league.calls(call="live"))
        public = first_laps((b["time"], b["data"]) for b in self.sim.received())
        gaps = [public[key] - at for key, at in live.items() if key in public]
        if not gaps:
            raise Unresolved("the timing host has seen no lap yet")
        return round(min(gaps), 1)


class IngestProbe(Probe):
    """The simulated YouTube and Twitch ingest: `ingest.youtube.connected`, `.connections`,
    `.refused`, `.bytes`, `.frames` (video frames read)."""
    fields = ("youtube", "twitch")

    def __init__(self, sim):
        self.sim = sim

    def resolve(self, name):
        return View(self.sim.snapshot()).resolve(name) if name in self.fields else super().resolve(name)


class StandinProbe(Probe):
    """The Discord stand-in: `standin.log` (every write CTC sent, {method, path, channel_id, place};
    the channel is the one the path names, the thread a webhook post targets, or the channel
    the webhook's messages landed in; `place` is its name, a thread's that of its parent) and `standin.messages('announcements')` (a channel's
    messages, oldest first)."""
    fields = ("log",)
    calls = ("messages",)

    def __init__(self, base, channels):
        self.base, self.channels = base, dict(channels)

    @property
    def log(self):
        writes = [e for e in _get(self.base, "/sim/log") if e.get("method") != "GET"]
        hooks = self._webhook_channels() if any(_WEBHOOK.search(e.get("path", "")) for e in writes) else {}
        out = []
        for entry in writes:
            path = entry.get("path", "")
            channel, hook = re.search(r"/channels/(\d+)", path), _WEBHOOK.search(path)
            thread = parse_qs(entry.get("query") or "").get("thread_id", [None])[0]
            if channel:
                channel_id = channel.group(1)
            elif hook:
                channel_id = thread or hooks.get(hook.group(1))
            else:
                channel_id = None
            out.append({"method": entry.get("method"), "path": path, "channel_id": channel_id})
        places = {}
        for entry in out:
            cid = entry["channel_id"]
            if cid is not None and cid not in places:
                places[cid] = self._place(cid)
            entry["place"] = places.get(cid)
        return View(out)

    def _place(self, channel_id):
        """The channel's name, or for a thread the name of its parent channel."""
        channel = _get(self.base, f"/api/v10/channels/{channel_id}")
        if channel.get("type") in THREADS and channel.get("parent_id"):
            channel = _get(self.base, f"/api/v10/channels/{channel['parent_id']}")
        return channel.get("name")

    def _webhook_channels(self):
        """{webhook id: channel id} from the messages each webhook posted in a guild channel."""
        found = {}
        for channel_id in self.channels.values():
            for message in _get(self.base, f"/api/v10/channels/{channel_id}/messages?limit=100"):
                if message.get("webhook_id"):
                    found.setdefault(message["webhook_id"], message.get("channel_id"))
        return found

    def messages(self, channel):
        if channel not in self.channels:
            raise Unresolved(f"no stand-in channel {channel!r}")
        return View(list(reversed(_get(self.base, f"/api/v10/channels/{self.channels[channel]}/messages?limit=100"))))


class RaceProbe(Probe):
    """The relay's driver race (GET /drivers/race): `race.state`, `race.lap`, `race.entries`."""

    def __init__(self, base):
        self.base = base

    def resolve(self, name):
        return View(_get(self.base, "/drivers/race")).resolve(name)


class SheetProbe(Probe):
    """`sheet.tab('Schedule')` or `sheet.schedule`: the tab's records (dicts by header,
    index 0 is the first row under the header); `sheet.writes` the script calls,
    `sheet.write_count('schedule_set')` those of one action."""
    fields = ("writes",)
    calls = ("tab", "write_count")

    def __init__(self, sim):
        self.sim = sim

    def tab(self, name):
        for tab in self.sim.sheet.tab_names():
            if tab.lower() == str(name).lower().replace("_", " "):
                return self.sim.records(tab)
        raise Unresolved(f"no tab {name!r}")

    @property
    def writes(self):
        return View(self.sim.writes())

    def write_count(self, action=None):
        return sum(1 for w in self.sim.writes() if action is None or w.get("action") == action)

    def resolve(self, name):
        if name in self.fields or name in self.calls:
            return getattr(self, name)
        return View(self.tab(name))


class WebhookProbe(Probe):
    """`webhook.count('text')` (messages whose text contains it, without case),
    `webhook.messages`, `webhook.rejected`."""
    fields = ("messages", "rejected")
    calls = ("count",)

    def __init__(self, sink):
        self.sink = sink

    @property
    def messages(self):
        return View(self.sink.messages())

    @property
    def rejected(self):
        return self.sink.snapshot().get("rejected", 0)

    def count(self, needle=None):
        return self.sink.count(needle)


COVER_TOLERANCE = 2.0      # mean difference per colour value between a covered program and its graphic


class ObsProbe(Probe):
    """`obs.scene`, `obs.preview`, `obs.streaming`, `obs.recording`, `obs.state` (the
    whole snapshot), `obs.program_feeds` (each visible feed on program with the
    channel and stint its picture carries), `obs.program_channels` (their names),
    `obs.shown('Stint', 'Live Timing')` (whether a scene's item of that source is visible),
    `obs.covers('Program', 'Race Results')` (whether an opaque full-frame graphic's item is
    shown and its show transition is over)."""
    fields = ("scene", "preview", "streaming", "recording", "state", "program_feeds",
              "program_channels")
    calls = ("shown", "covers")

    def __init__(self, sim, stub=None, decode=None):
        self.sim = sim
        self.stub = stub
        self.decode = decode

    @property
    def state(self):
        return View(self.sim.state.snapshot())

    @property
    def scene(self):
        return self.sim.state.snapshot()["scene"]

    @property
    def preview(self):
        return self.sim.state.snapshot()["preview"]

    @property
    def streaming(self):
        return self.sim.state.snapshot()["stream"]["active"]

    @property
    def recording(self):
        return self.sim.state.snapshot()["record"]["active"]

    def shown(self, scene, source):
        """Whether an item of `source` in `scene` is visible; a scene or source the
        collection lacks is unresolved, so a misspelt name never reads as hidden."""
        items = self.sim.state.snapshot().get("scenes", {}).get(scene)
        if items is None:
            raise Unresolved(f"no scene {scene!r}")
        mine = [i for i in items if i["source"] == source]
        if not mine:
            raise Unresolved(f"scene {scene!r} has no {source!r}")
        return any(i["enabled"] for i in mine)

    def covers(self, scene, source):
        """Whether `scene`'s picture is `source`'s own picture, so a show transition no
        longer blends what lies below. An OBS without pictures answers `shown`."""
        if not self.shown(scene, source):
            return False
        frame = getattr(self.sim.state, "source_frame", None)
        if frame is None:
            return True
        mine, theirs = frame(scene, fresh=True), frame(source, fresh=True)
        if mine is None or theirs is None or mine[1:] != theirs[1:] or not mine[0]:
            return False
        return sum(abs(a - b) for a, b in zip(mine[0], theirs[0], strict=True)) / len(mine[0]) <= COVER_TOLERANCE

    def _identity(self, feed):
        """The (code, stint) a feed's picture carries: a real OBS's own picture of the feed
        source, else the grabber's read of the relay's feed URL."""
        state = self.sim.state
        if self.decode is None:
            return None
        if hasattr(state, "source_frame"):
            frame = state.source_frame(feed["input"])
        elif state.grabber is not None:
            frame = state.grabber.frames([feed["url"]]).get(feed["url"])
        else:
            return None
        return self.decode(*frame) if frame else None

    @property
    def program_feeds(self):
        snap = self.sim.state.snapshot()
        codes = {}
        if self.stub is not None:
            codes = {c.get("code"): name for name, c in self.stub.channels().items()}
        out = []
        for feed in snap["program"]["feeds"]:
            url = feed.get("url") or ""
            row = {"input": feed["input"], "url": url, "occluded": feed["occluded"],
                   "channel": None, "stint": None}
            if url and not feed["occluded"]:
                ident = self._identity(feed)
                if ident:
                    row["channel"], row["stint"] = codes.get(ident[0]), ident[1]
            out.append(row)
        return View(out)

    @property
    def program_channels(self):
        return [f["channel"] for f in expect.raw(self.program_feeds) if f["channel"]]
