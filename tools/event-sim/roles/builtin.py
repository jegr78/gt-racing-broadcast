"""Built-in roles that need no person's page: plain HTTP, the simulated OBS operator, the
stream channels, and a generic browser page. The party roles of #1233 build on these."""
import collections
import contextlib
import http.client
import os
import pathlib
import re
import time
from types import SimpleNamespace
from urllib.parse import quote, urlencode, urlsplit

import expect
import opacity
import probes
import redaction
import scenario
from ingest_sim import PLATFORMS
from stream_stub import channel_name
from roles import Role, ShotUnavailable, StepError, Unavailable, register, selectors

LOOPBACK = ("127.0.0.1", "localhost")
# Playwright holds a routed request until Python next calls into it, so loopback is never routed.
OFFSITE = re.compile(r"^(?!https?://(?:%s)(?:[:/]|$))" % "|".join(re.escape(h) for h in LOOPBACK))
_LOCATION = re.compile(r"\((\w+://[^)\s]+)\)$")

PAGE_TIMEOUT_MS = 15000
WAIT_MAX_S = 120
WAIT_POLL_MS = 200
# Pixels of the element that its scrolling ancestors or the window cut off.
CLIPPED_SCRIPT = """el => {
  const r = el.getBoundingClientRect();
  let top = 0, bottom = window.innerHeight;
  for (let p = el.parentElement; p; p = p.parentElement) {
    if (/(auto|scroll|hidden)/.test(getComputedStyle(p).overflowY)) {
      const q = p.getBoundingClientRect();
      top = Math.max(top, q.top); bottom = Math.min(bottom, q.bottom);
    }
  }
  return Math.max(0, Math.ceil(r.height - Math.max(0, bottom - top)));
}"""
SHOT_GROW_TRIES = 4
HIDE_GO_PILL = ".ddgo.min{visibility:hidden!important}"   # the desk's minimised GO countdowns float over every area
HIDE_POINTER = "#__simPointer,.__simClick{visibility:hidden!important}"   # a record run's pointer belongs in the film only
LOAD_FAILED = "Failed to load resource"
CONNECTION = "net::ERR_CONNECTION_"
BLOCKED = "net::ERR_FAILED"          # what the page logs for a request the guard aborted
_QUERY = re.compile(r"\?[^\s)]*")
redact = redaction.redact


def _ok(status, expected):
    return status == expected if expected else 200 <= status < 300


@register
class ApiRole(Role):
    """HTTP against a service: args `service` (relay, ui, obs, sheet, sink; default
    relay), `path`, optional `as` (a crew name: adds its console token as `t=`),
    `json` (POST body) and `status` (the expected code, default any 2xx)."""
    kind = "api"

    def _call(self, method, args):
        path = args.get("path")
        if not isinstance(path, str) or not path.startswith("/"):
            raise StepError("args.path must start with '/'")
        if args.get("as"):
            sep = "&" if "?" in path else "?"
            path += sep + urlencode({"t": self.ctx.token(str(args["as"]))})
        base = self.ctx.url(args.get("service", "relay"))
        try:
            status, data = probes.http_json(base, path, method, args.get("json") if method == "POST" else None,
                                            timeout=float(args.get("timeout", 10)))
        except (OSError, http.client.HTTPException) as exc:
            raise StepError(f"{method} {args['path']}: {exc}") from None
        if not _ok(status, args.get("status")):
            raise StepError(f"{method} {args['path']}: HTTP {status} {expect.short(data)}")
        return data if isinstance(data, dict) else {"data": data}

    def act_get(self, args):
        return self._call("GET", args)

    def act_post(self, args):
        return self._call("POST", args)


@register
class TimingHostRole(Role):
    """The league's public timing host: `drop` cuts the relay's connection, as a lost network would."""
    kind = "timing_host"
    needs_event = "timing_host"

    def act_drop(self, args):
        cut = self.ctx.timing_host.drop()
        if not cut:
            raise StepError("timing_host: the relay holds no connection to cut")
        return {"dropped": cut, "connections": self.ctx.timing_host.snapshot()["connections"]}


@register
class IngestRole(Role):
    """The streaming platforms of a simulcast: `drop` (platform: youtube or twitch) ends its
    stream and refuses new ones until `restore` (platform). Both answer the counters of
    both platforms at that moment."""
    kind = "ingest"
    needs_event = "simulcast"

    @staticmethod
    def check_args(do, args, _ctc):
        platform = args.get("platform")
        return "" if platform in PLATFORMS else f"ingest.{do}: platform is {' or '.join(PLATFORMS)}, not {platform!r}"

    def act_drop(self, args):
        if not self.ctx.ingest.drop(args["platform"]):
            raise StepError(f"ingest: {args['platform']} receives no stream to cut")
        return self.ctx.ingest.snapshot()

    def act_restore(self, args):
        self.ctx.ingest.restore(args["platform"])
        return self.ctx.ingest.snapshot()


@register
class RelayRole(Role):
    """The producer's machine: `kill` ends the relay as a crash would, without `relay
    stop`, so nothing is cleaned up and the event stays unstopped."""
    kind = "relay"

    def act_kill(self, args):
        return {"pid": self.ctx.kill_relay()}


OPAQUE_WAIT_S = 3.0       # the two pictures are not taken at the same instant: compare again until then
OPAQUE_POLL_S = 0.5


def _outage_args(do, args):
    """The problem with an outage step's args, or None: `down` and `up` take none."""
    return f"{do} takes no args, not {', '.join(sorted(args))}" if do in ("down", "up") and args else None


@register
class SheetRole(Role):
    """The Google Sheet's service: `down` makes every tab read and every script call fail
    with HTTP 503, `up` ends that. The tabs keep their content."""
    kind = "sheet"
    DOWN = {"status": 503, "error": "Service Unavailable"}

    @staticmethod
    def check_args(do, args, ctc):
        return _outage_args(do, args)

    def _faults(self, rules):
        try:
            status, data = probes.http_json(self.ctx.url("sheet"), "/_sim/fail", "POST", rules,
                                            headers={"Content-Type": "application/json"})
        except (OSError, http.client.HTTPException) as exc:
            raise StepError(f"the simulated Sheet: {exc}") from None
        if status != 200:
            raise StepError(f"the simulated Sheet: HTTP {status} {expect.short(data)}")
        return {"failing": [rule["target"] for rule in data["faults"]]}

    def act_down(self, args):
        return self._faults([{"target": target, **self.DOWN} for target in ("read", "push")])

    def act_up(self, args):
        return self._faults(None)


@register
class ObsRole(Role):
    """An operator at OBS, the simulated one or the real one of `--obs real`. `request`
    sends any request (`type`, `data`); `scene` switches the program scene; `opaque` checks
    that a source hides what lies below it on program; `down` and `up` take the simulated
    OBS's WebSocket away and bring it back while its scenes and outputs go on. Its
    screenshot is the program."""
    kind = "obs"

    @staticmethod
    def check_args(do, args, ctc):
        return _outage_args(do, args)

    def _reachable(self, on):
        switch = getattr(self._sim(), "set_reachable", None)
        if switch is None:
            raise StepError("only the simulated OBS can go away and come back")
        switch(on)
        return {"reachable": on}

    def act_down(self, args):
        return self._reachable(False)

    def act_up(self, args):
        return self._reachable(True)

    def _sim(self):
        if self.ctx.obs is None:
            raise StepError("this run has no simulated OBS")
        return self.ctx.obs

    def act_request(self, args):
        import obs_state
        try:
            return self._sim().state.request(str(args.get("type")), dict(args.get("data") or {}),
                                             origin="http") or {}
        except obs_state.ObsError as exc:
            raise StepError(f"OBS {args.get('type')}: code {exc.code} {exc.comment}") from None

    def act_scene(self, args):
        return self.act_request({"type": "SetCurrentProgramScene",
                                 "data": {"sceneName": str(args.get("scene"))}})

    def act_opaque(self, args):
        """Fail when `source` lets the picture below it show through on program: OBS's
        program picture against its picture of the source alone, at `points` ([x, y]
        fractions) or a `grid` ([cols, rows], default 4 x 3), within `tolerance`. The source
        must be shown in the program scene within `wait` seconds (default 3). The simulated
        OBS paints every source of its opaque list as opaque, so there it checks only the plumbing."""
        source = str(args.get("source") or "")
        if not source:
            raise StepError("opaque needs args.source, the source that must hide what lies below it")
        try:
            points = opacity.check_points(args["points"]) if "points" in args \
                else opacity.grid_points(*args.get("grid", opacity.GRID))
            tolerance = float(args.get("tolerance", opacity.TOLERANCE))
            wait = float(args.get("wait", OPAQUE_WAIT_S))
        except (TypeError, ValueError) as exc:
            raise StepError(f"opaque: {exc}") from None
        state = self._sim().state
        deadline = time.monotonic() + wait
        while True:
            scene = self._shown_on_program(state, source)
            if scene is not None:
                pictures = {"program": self._picture(state, scene), "source": self._picture(state, source)}
                try:
                    failures, worst, least = opacity.compare(*(opacity.png_rgba(p) for p in pictures.values()),
                                                             points, tolerance)
                except ValueError as exc:
                    raise StepError(f"opaque {source}: {exc}") from None
                if not failures:
                    return {"source": source, "scene": scene, "points": len(points), "worst_diff": worst,
                            "least_alpha": least}
            if time.monotonic() >= deadline:
                break
            time.sleep(OPAQUE_POLL_S)
        if scene is None:
            raise StepError(f"opaque {source}: not shown in the program scene {self._program(state)!r}")
        kept = self._keep(source, pictures)
        raise StepError(f"opaque {source}: the picture below shows through at {len(failures)} of {len(points)} "
                        f"points, e.g. {failures[0]}" + (f"; pictures: {', '.join(kept)}" if kept else ""))

    @staticmethod
    def _program(state):
        return state.snapshot()["scene"]

    def _shown_on_program(self, state, source):
        """The program scene when it shows an item of `source`, None while it is hidden."""
        resync = getattr(state, "resync", None)
        if resync is not None:
            resync()
        snap = state.snapshot()
        scene = snap["scene"]
        mine = [i for i in (snap.get("scenes") or {}).get(scene, []) if i["source"] == source]
        if not mine:
            raise StepError(f"opaque {source}: the program scene {scene!r} has no item of it")
        return scene if any(i["enabled"] for i in mine) else None

    @staticmethod
    def _picture(state, source):
        try:
            image, fmt = state.screenshot(source, opacity.WIDTH)
        except Exception as exc:  # noqa: BLE001  OBS's own words say why
            raise StepError(f"OBS has no picture of {source}: {redact(exc)}") from None
        if fmt != "png":
            raise StepError(f"OBS answered a {fmt} picture of {source}, not png")
        return image

    def _keep(self, source, pictures):
        """Write the compared pictures next to the run's screenshots; their names."""
        if not self.ctx.out_dir:
            return []
        shots = os.path.join(self.ctx.out_dir, "shots")
        os.makedirs(shots, exist_ok=True)
        stem = "opaque-" + re.sub(r"[^A-Za-z0-9_.-]", "_", source)
        names = []
        for kind, image in pictures.items():
            name = f"{stem}-{kind}.png"
            pathlib.Path(shots, name).write_bytes(image)
            names.append("shots/" + name)
        return names

    def page(self):
        return self._sim().state.snapshot()

    def shot(self, path, element=""):
        state = self._sim().state
        image, fmt = state.screenshot(state.snapshot()["scene"], 1280)
        if fmt != "png":
            raise ShotUnavailable(f"OBS answered a {fmt} picture, not png")
        pathlib.Path(path).write_bytes(image)


@register
class StreamRole(Role):
    """The simulated stream channels: `channel` (name, stint, commentator, status),
    `cut`, `stall`/`freeze` (name, optional `for` duration) and `clear`."""
    kind = "stream"

    def _stub(self):
        if self.ctx.stub is None:
            raise StepError("this run has no stream stub")
        return self.ctx.stub

    def act_channel(self, args):
        try:
            self._card(args)
            return self._stub().channel(str(args.get("name")), stint=args.get("stint"),
                                        commentator=args.get("commentator"), status=args.get("status"))
        except ValueError as exc:
            raise StepError(str(exc)) from None

    def _card(self, args):
        """In a record run, render the channel's card before the stub serves the channel,
        when it is new or its stint or commentator changes."""
        rec = getattr(self.ctx, "recorder", None)
        if rec is None:
            return
        stub, name = self._stub(), str(args.get("name"))
        old = stub.get(name) if channel_name(name) else None
        stint = args.get("stint") if args.get("stint") is not None else (old or {}).get("stint")
        who = args.get("commentator") if args.get("commentator") is not None else (old or {}).get("commentator")
        if old is not None and (stint, who) == (old.get("stint"), old.get("commentator")):
            return
        browser = self.ctx.browser()
        if browser is None:
            self.ctx.finding("soft", f"no card for {name}: {self.ctx.browser_problem()}")
            return
        rec.channel_card(stub.directory, SimpleNamespace(channel=name, stint=stint, name=who), browser=browser)

    def _window(self, args):
        if "for" not in args:
            return None
        return self._stub().clock() + scenario.parse_duration(args["for"])

    def act_cut(self, args):
        self._stub().cut(str(args.get("name")))

    def act_stall(self, args):
        self._stub().stall(str(args.get("name")), until=self._window(args))

    def act_freeze(self, args):
        self._stub().freeze(str(args.get("name")), until=self._window(args))

    def act_clear(self, args):
        self._stub().clear(str(args.get("name")))


# Each visible control under a root: its label, how many px the viewport or a clipping
# ancestor cuts off it (`cut`: 0 means it works without scrolling) and how many px an
# ancestor that cannot scroll cuts off it (`clip`: 0 means scrolling reaches it), and `side`,
# what the viewport or a clipping ancestor cuts off its left or right edge. `narrow` is the
# width of a select too narrow to read its choice, else 0.
_MEASURE = """(el) => {
    const r = el.getBoundingClientRect();
    if (el.offsetParent === null || !r.width || !r.height) return null;
    let top = 0, bottom = window.innerHeight, ctop = -Infinity, cbottom = Infinity;
    let left = 0, right = window.innerWidth;
    for (let p = el.parentElement; p; p = p.parentElement) {
      const st = getComputedStyle(p), o = st.overflowY, b = p.getBoundingClientRect();
      if (st.overflowX !== 'visible') { left = Math.max(left, b.left); right = Math.min(right, b.right); }
      if (o === 'visible') continue;
      top = Math.max(top, b.top); bottom = Math.min(bottom, b.bottom);
      if (o === 'hidden' || o === 'clip') { ctop = Math.max(ctop, b.top); cbottom = Math.min(cbottom, b.bottom); }
    }
    const name = el.dataset.label || el.getAttribute('aria-label') || el.textContent || el.id || el.tagName;
    return {label: name.trim().replace(/\\s+/g, ' ').slice(0, 40),
            cut: Math.max(0, Math.ceil(r.bottom - bottom), Math.ceil(top - r.top)),
            clip: Math.max(0, Math.ceil(r.bottom - cbottom), Math.ceil(ctop - r.top)),
            side: Math.max(0, Math.ceil(r.right - right), Math.ceil(left - r.left)),
            narrow: el.tagName === 'SELECT' && r.width < 80 ? Math.floor(r.width) : 0};
  }"""
TOP_SCRIPT = "() => { for (const e of document.querySelectorAll('*')) if (e.scrollTop) e.scrollTop = 0; }"
FIT_SCRIPT = """(root) => {
  const box = document.querySelector(root);
  if (!box) return null;
  const measure = """ + _MEASURE + """;
  return [...box.querySelectorAll('button, select, input, textarea, a.btn')].map(measure).filter(Boolean);
}"""
# The same measure for every visible match of a selector, such as the rows of a table.
ROWS_SCRIPT = """(selector) => {
  const measure = """ + _MEASURE + """;
  return [...document.querySelectorAll(selector)].map(measure).filter(Boolean);
}"""
# Sub-pixel layout: a control 1 px past its box still shows and takes clicks.
FIT_TOLERANCE_PX = 1
# Seconds a page action may take before the report flags it (soft); a kind not listed
# gets ACTION_BUDGET_S, the spec's threshold for a page showing a new state.
ACTION_BUDGET_S = 2.0
BUDGETS = {"open": 5.0}
# The long task observer (an init script) and a trace's DOM snapshots run in every
# frame; a sandboxed about:blank or srcdoc frame refuses them and Chromium logs this.
SANDBOX_BLOCKED = "Blocked script execution in 'about:blank' because the document's frame is sandboxed"
SANDBOX_BLOCKED_SRCDOC = "Blocked script execution in 'about:srcdoc' because the document's frame is sandboxed"
RECENT = 30              # console lines and failed requests a failure snapshot shows
DIAG_MS = 2000           # how long a failure snapshot waits for the page to answer
STATE_SCRIPT = ("() => ({visibility: document.visibilityState, focus: document.hasFocus(), "
                "ready: document.readyState, title: document.title})")
# Each page keeps its last long tasks (main thread busy 50 ms or more) and long animation
# frames (with the scripts that ran in them); LONG_TASKS reads those that started within
# `arg` ms. Neither changes what the page does.
LONG_TASK_OBSERVER = """(() => {
  const keep = window.__simLongTasks = [];
  const add = (kind, e, scripts) => { keep.push([e.startTime, e.duration, kind, scripts]); if (keep.length > 300) keep.shift(); };
  try {
    new PerformanceObserver(l => l.getEntries().forEach(e => add('task', e, []))).observe({type: 'longtask', buffered: true});
    new PerformanceObserver(l => l.getEntries().forEach(e => add('frame', e, (e.scripts || [])
      .filter(s => s.duration >= 20).slice(0, 4)
      .map(s => `${s.invoker || s.invokerType} ${s.sourceFunctionName || ''}@${(s.sourceURL || '').split('?')[0].split('/').pop()}:${s.sourceCharPosition} ${Math.round(s.duration)}ms`))))
      .observe({type: 'long-animation-frame', buffered: true});
  } catch (e) { /* a browser without them */ }
})()"""
LONG_TASKS = """(ms) => ({tasks: (window.__simLongTasks || [])
  .filter(t => performance.now() - t[0] <= ms)
  .map(t => ({ago_s: Math.round(performance.now() - t[0]) / 1000, ms: Math.round(t[1]), kind: t[2], scripts: t[3]}))})"""
DIAG_METRICS = ("JSHeapUsedSize", "JSHeapTotalSize", "Nodes", "JSEventListeners", "Documents", "Frames",
                "LayoutCount", "RecalcStyleCount", "LayoutDuration", "RecalcStyleDuration",
                "ScriptDuration", "TaskDuration")


def budget_for(kind):
    return BUDGETS.get(kind, ACTION_BUDGET_S)


def service_url(base, path):
    """`path` on the service at `base`; a query `base` carries (a token in a dashboard's URL)
    follows the path's own."""
    parts = urlsplit(base)
    url = parts.scheme + "://" + parts.netloc + parts.path.rstrip("/") + path
    if parts.query:
        url += ("&" if "?" in path else "?") + parts.query
    return url


def _host_of(error):
    """The host of the URL a console error names at its end, or None."""
    found = _LOCATION.search(error)
    return urlsplit(found.group(1)).hostname if found else None


@register
class PageRole(Role):
    """A page in its own browser context: `open` (service, path, optional `as` for a
    console token, `wait_for` a selector, `viewport` [width, height] and `mobile` (a phone's
    touch browser, without a desktop scrollbar) on the first open),
    `close` (ends the page and its recording until the next `open`), `wait` (selector, seconds,
    fresh). A script error on the page is a hard finding
    when the role closes, a failed resource load a soft one. Without Playwright, `open`
    is skipped. A screenshot blacks out the invite and timing links of any page."""
    kind = "page"
    recorded = True
    viewport = {"width": 1440, "height": 900}
    clock = staticmethod(time.monotonic)

    def open(self):
        self.opened_with = None
        self.context = self.pg = self.cdp = None
        self.errors = []
        self.actions, self._open_actions = [], []
        self.recent = collections.deque(maxlen=RECENT)
        self.network = collections.deque(maxlen=RECENT)
        self.tracing = self.chunk = False
        self.sandboxed = 0       # SANDBOX_BLOCKED lines: our scripts, not the page's
        self.blocked = {}        # host -> requests the page tried to send off the machine

    # -- timing ---------------------------------------------------------------------
    @contextlib.contextmanager
    def timed(self, kind, what, budget=...):
        """Record how long the block took as one action {kind, what, s, ok, depth,
        budget}. Calls inside a `wait` are its polls, not actions. A parent whose child
        ran over its own budget is `covered`: the child is the slow one."""
        if any(r["kind"] == "wait" for r in self._open_actions):
            yield
            return
        rec = {"kind": kind, "what": redact(what, self.ctx.secrets), "s": None, "ok": False,
               "depth": len(self._open_actions), "budget": budget_for(kind) if budget is ... else budget,
               "covered": False}
        self.actions.append(rec)
        self._open_actions.append(rec)
        begin = self.clock()
        try:
            yield
            rec["ok"] = True
        finally:
            self._open_actions.pop()
            rec["s"] = round(self.clock() - begin, 3)
            if rec["covered"] or (rec["budget"] is not None and rec["s"] > rec["budget"]):
                for parent in self._open_actions:
                    parent["covered"] = True

    def take_actions(self):
        """The actions recorded since the last call."""
        out, self.actions = self.actions, []
        return out

    # -- tracing --------------------------------------------------------------------
    def _trace_start(self):
        if getattr(self.ctx, "trace", "off") == "off":
            return
        try:
            self.context.tracing.start(screenshots=True, snapshots=True)
            self.context.tracing.start_chunk()
            self.tracing = self.chunk = True
        except Exception as exc:  # an older browser: the run goes on without a trace
            self.ctx.finding("soft", f"no trace of {self.name}: {redact(exc)}")

    def trace_begin(self):
        """Start a trace chunk for the next step."""
        if self.tracing and not self.chunk:
            self.context.tracing.start_chunk()
            self.chunk = True

    def trace_end(self, path=None):
        """End the step's chunk: written to `path`, or dropped without one. True when written."""
        if not self.chunk:
            return False
        self.chunk = False
        if not path:
            self.context.tracing.stop_chunk()
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.context.tracing.stop_chunk(path=path)
        return True

    def context_options(self):
        """Extra options of the role's browser context, such as its credentials."""
        return {}

    def prepare_context(self, context):
        """Set up a new browser context before its first page: in a run that keeps pages on the
        machine (`ctx.keep_on_machine`), every request that leaves it is aborted."""
        if getattr(self.ctx, "keep_on_machine", False):
            context.route(OFFSITE, self._guard)
            self.routed = True

    def _guard(self, route):
        host = urlsplit(route.request.url).hostname
        if host is None or host in LOOPBACK:
            route.continue_()
            return
        route.abort()
        if host not in self.blocked:
            self.ctx.finding("soft", f"{self.name} tried to reach {host}, blocked")
        self.blocked[host] = self.blocked.get(host, 0) + 1

    def act_open(self, args):
        browser = self.ctx.browser()
        if browser is None:
            raise Unavailable(f"a page needs a browser: {self.ctx.browser_problem()}")
        if self.context is None:
            size = args.get("viewport")
            if size is not None:
                if not (isinstance(size, list) and len(size) == 2 and all(type(v) is int and v > 0 for v in size)):
                    raise StepError(f"open: viewport is [width, height], not {size!r}")
                self.viewport = {"width": size[0], "height": size[1]}
            mobile = args.get("mobile", False)
            if type(mobile) is not bool:
                raise StepError(f"open: mobile is true or false, not {mobile!r}")
            rec = getattr(self.ctx, "recorder", None)
            options = {"locale": "en-US"}   # English dates and times on every machine
            options.update(rec.context_options(self.name, self.viewport) if rec else {})
            if mobile:
                options.update(is_mobile=True, has_touch=True)
            options.update(self.context_options())
            self.context = browser.new_context(viewport=dict(self.viewport), **options)
            self.prepare_context(self.context)
            self.context.add_init_script(LONG_TASK_OBSERVER)
            for script in rec.init_scripts() if rec else ():
                self.context.add_init_script(script)
            self._trace_start()
            self.pg = self.context.new_page()
            if rec:
                rec.page_opened(self.name, self.pg, self.viewport)
            self.pg.on("console", self._console)
            self.pg.on("pageerror", self._pageerror)
            self.pg.on("requestfailed", self._requestfailed)
            self.pg.on("response", self._response)
        self.opened_with = dict(args)
        path = args.get("path", "/")
        if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") \
                or any(c in path for c in "\\\r\n\t"):
            raise StepError(f"args.path must be a path on the service starting with '/', not {path!r}")
        if args.get("as"):
            path += ("&" if "?" in path else "?") + "t=" + quote(self.ctx.token(str(args["as"])))
        base = self.ctx.url(args.get("service", "relay"))
        if urlsplit(base).hostname not in ("127.0.0.1", "localhost"):
            raise StepError(f"pages open on loopback only, not {base}")
        loading = rec.navigating(self.name) if (rec := getattr(self.ctx, "recorder", None)) else contextlib.nullcontext()
        with self.timed("open", redact(path.split("?")[0])), loading:
            try:
                resp = self.pg.goto(service_url(base, path), timeout=PAGE_TIMEOUT_MS)
            except Exception as exc:  # Playwright's text names the whole URL, token included
                why = redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__, self.ctx.secrets)
                raise StepError(f"open {redact(path, self.ctx.secrets)}: {why}") from None
            if resp is not None and resp.status >= 400:
                raise StepError(f"open {redact(path)}: HTTP {resp.status}")
            if args.get("wait_for"):
                try:
                    self.pg.wait_for_selector(str(args["wait_for"]), state="visible", timeout=PAGE_TIMEOUT_MS)
                except Exception as exc:
                    raise StepError(f"{args['wait_for']} not visible: {redact(exc)}") from None
        return {"url": redact(self.pg.url), "title": self.pg.title()}

    def saved(self):
        """An open page is opened again where the next run resumes."""
        return {"page": self.opened_with} if self.pg is not None else None

    def restore(self, doc):
        self.reopen = doc.get("page") if isinstance(doc, dict) else None

    def reopen_page(self):
        """Open the page a chapter state had open; False when it had none."""
        spec = getattr(self, "reopen", None)
        if spec is None:
            return False
        self.act_open(spec)
        return True

    def act_wait(self, args):
        """Wait until `selector` shows, up to `seconds` (default 30); with `fresh`, first until
        it does not, so a state the page cycles on its clock is caught at its start."""
        selector, seconds, fresh = args.get("selector"), args.get("seconds", 30), args.get("fresh", False)
        if not isinstance(selector, str) or not selector:
            raise StepError("wait needs args.selector")
        if type(seconds) not in (int, float) or not 0 < seconds <= WAIT_MAX_S:
            raise StepError(f"wait: seconds is a number above 0 and up to {WAIT_MAX_S}, not {seconds!r}")
        if type(fresh) is not bool:
            raise StepError(f"wait: fresh is true or false, not {fresh!r}")
        if self.pg is None:
            if self.ctx.browser() is None:
                raise Unavailable(f"a page needs a browser: {self.ctx.browser_problem()}")
            raise StepError("wait: the page is not open")
        begin = self.clock()
        with self.timed("wait", f"wait for {selector}", budget=None):
            for want in ((False, True) if fresh else (True,)):
                while self.pg.locator(selector).first.is_visible() != want:
                    if self.clock() - begin >= seconds:
                        raise StepError(f"wait: {selector} {'not shown' if want else 'still shown'} within {seconds:g}s")
                    self.pg.wait_for_timeout(WAIT_POLL_MS)
        return {"waited_s": round(self.clock() - begin, 1)}

    def act_close(self, args):
        """The page closes, which ends its recording; a later `open` starts both anew. Its
        script errors so far are still reported when the role closes."""
        if self.context is None:
            if self.ctx.browser() is None:
                raise Unavailable(f"a page needs a browser: {self.ctx.browser_problem()}")
            raise StepError("close: the page is not open")
        if self.tracing:
            try:
                self.context.tracing.stop()
            except Exception:  # noqa: BLE001  a browser that went away keeps no trace
                pass
        self._close_context()
        rec = getattr(self.ctx, "recorder", None)
        if rec:
            rec.page_closed(self.name)
        self.context = self.pg = self.cdp = None
        self.tracing = self.chunk = False
        return {"closed": True}

    def _console(self, msg):
        where = (msg.location or {}).get("url") or ""
        text = redact(f"{msg.text} ({where})" if where else msg.text)
        self.recent.append({"t": self.clock(), "type": msg.type, "text": text})
        if msg.type == "error" and msg.text.startswith((SANDBOX_BLOCKED, SANDBOX_BLOCKED_SRCDOC)):
            self.sandboxed += 1
        elif msg.type == "error":
            self.errors.append(text)

    def _pageerror(self, error):
        text = redact(error)
        self.recent.append({"t": self.clock(), "type": "pageerror", "text": text})
        self.errors.append(text)

    def _requestfailed(self, request):
        self.network.append({"t": self.clock(), "method": request.method, "url": redact(request.url),
                             "failure": str(request.failure or "")})

    def _response(self, response):
        if response.status >= 400:
            self.network.append({"t": self.clock(), "url": redact(response.url), "status": response.status})

    def long_tasks(self, seconds):
        """The page's long tasks that started within the last `seconds`: [{ago_s, ms}].
        A page that does not answer within DIAG_MS raises."""
        got = self.pg.wait_for_function(LONG_TASKS, arg=round(seconds * 1000), timeout=DIAG_MS).json_value()
        return got["tasks"]

    def diagnose(self):
        """The page at a failure: URL, whether it answers within DIAG_MS (and how fast),
        its visibility, focus and title, Chromium's Performance metrics, the browser's
        processes' CPU seconds, and its last RECENT console lines and failed requests.
        A page that does not answer is not asked again."""
        now = self.clock()

        def aged(entries):
            return [{**{k: v for k, v in e.items() if k != "t"}, "age_s": round(now - e["t"], 3)} for e in entries]
        out = {"url": redact(self.pg.url, self.ctx.secrets), "console": aged(self.recent),
               "network": aged(self.network)}
        try:
            state = self.pg.wait_for_function(STATE_SCRIPT, timeout=DIAG_MS).json_value()
            out.update(alive=True, **{k: state.get(k) for k in ("visibility", "focus", "ready", "title")})
        except Exception as exc:  # a hung renderer times out here, and nothing else is asked of it
            out.update(alive=False, error=redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__))
        out["answered_s"] = round(self.clock() - now, 3)
        if out["alive"]:
            try:
                got = self._metrics()
                out["metrics"] = {k: got.get(k) for k in DIAG_METRICS}
            except Exception as exc:  # noqa: BLE001  a page without metrics
                out["metrics_error"] = redact(exc)
        try:
            session = self.context.browser.new_browser_cdp_session()
            try:
                info = session.send("SystemInfo.getProcessInfo")["processInfo"]
            finally:
                session.detach()
            out["processes"] = [{"type": p.get("type"), "id": p.get("id"), "cpu_s": p.get("cpuTime")} for p in info]
        except Exception as exc:  # noqa: BLE001  another browser has no process info
            out["processes_error"] = redact(exc)
        return out

    def page(self):
        if self.pg is None:
            return {"open": False, "console_errors": list(self.errors)}
        return {"open": True, "url": redact(self.pg.url), "title": self.pg.title(),
                "console_errors": list(self.errors), "blocked": dict(self.blocked), **self._memory()}

    def _metrics(self):
        """Chromium's Performance metrics of the page as {name: value}."""
        if self.cdp is None:
            cdp = self.context.new_cdp_session(self.pg)
            cdp.send("Performance.enable")
            self.cdp = cdp
        return {m["name"]: m["value"] for m in self.cdp.send("Performance.getMetrics")["metrics"]}

    def _memory(self):
        """The page's exact JS heap in MB, DOM nodes and event listeners from Chromium's
        Performance metrics; None for what the browser cannot tell."""
        try:
            got = self._metrics()
        except Exception:  # noqa: BLE001  a crashed page or another browser has no metrics
            return {"heap_mb": None, "dom_nodes": None, "listeners": None}
        heap = got.get("JSHeapUsedSize")
        return {"heap_mb": round(heap / 1048576, 1) if isinstance(heap, (int, float)) else None,
                "dom_nodes": got.get("Nodes"), "listeners": got.get("JSEventListeners")}

    def memory(self):
        return self._memory() if self.pg is not None else None

    def shot(self, path, element=""):
        if self.pg is None:
            raise ShotUnavailable(f"role {self.name!r} has no open page")
        self._screenshot(element, path, [self.pg.locator(s) for s in selectors.LINKS], PAGE_TIMEOUT_MS)

    def _screenshot(self, element, path, mask, timeout):
        """The page or its `element` into `path`; a record run notes an element shot's window."""
        if not element:
            self.pg.screenshot(path=path, mask=mask, timeout=timeout, style=HIDE_POINTER)
            return
        target = self.pg.locator(element).first
        rec = getattr(self.ctx, "recorder", None)
        with rec.shooting(self.name) if rec is not None else contextlib.nullcontext():
            size = dict(self.pg.viewport_size or {})
            grown = bool(size) and self._grow_for(target, size)
            try:
                style = HIDE_POINTER if element.startswith(".ddgo") else HIDE_POINTER + HIDE_GO_PILL
                target.screenshot(path=path, mask=mask, timeout=timeout, style=style)
            finally:
                if grown:
                    self.pg.set_viewport_size(size)

    def _grow_for(self, target, size):
        """Make the window tall enough that no scrolling column cuts `target` off; True
        when it changed the window's size."""
        height, grown = size["height"], False
        for _ in range(SHOT_GROW_TRIES):
            hidden = target.evaluate(CLIPPED_SCRIPT)
            if not hidden:
                break
            height += hidden
            self.pg.set_viewport_size({"width": size["width"], "height": height})
            grown = True
        return grown

    def fit_report(self, root):
        """FIT_SCRIPT's measure of the visible controls under `root`; None without `root`."""
        return self.pg.evaluate(FIT_SCRIPT, root)

    def rows_report(self, selector):
        """ROWS_SCRIPT's measure of every visible match of `selector`."""
        return self.pg.evaluate(ROWS_SCRIPT, selector)

    def close(self):
        # A failed image or fetch (an idle feed's preview answers 503) is the browser's
        # network log, not a script error. A polled resource fails once per poll, and
        # every poll fails once its service stopped.
        counts, gone = {}, 0
        for e in self.errors:
            if e.startswith(LOAD_FAILED) and BLOCKED in e and _host_of(e) in self.blocked:
                continue
            if e.startswith(LOAD_FAILED) and CONNECTION in e:
                gone += 1
                continue
            key = _QUERY.sub("", e)
            counts[key] = counts.get(key, 0) + 1
        out = [("soft" if e.startswith(LOAD_FAILED) else "hard",
                f"console error: {e}" + (f" ({n}x)" if n > 1 else "")) for e, n in counts.items()]
        if gone:
            out.append(("soft", f"{gone} requests of the page found its service stopped"))
        if self.sandboxed:
            out.append(("soft", f"{self.sandboxed} lines \"{SANDBOX_BLOCKED}\": the run's own scripts "
                                "(long task observer, trace snapshots) refused in a sandboxed frame"))
        if self.tracing:
            try:
                self.context.tracing.stop()
            except Exception:  # noqa: BLE001  a browser that went away keeps no trace
                pass
        if self.context is not None:
            self._close_context()
        return out

    def _close_context(self):
        if getattr(self, "routed", False):
            self.context.unroute_all(behavior="ignoreErrors")
            self.routed = False
        self.context.close()
