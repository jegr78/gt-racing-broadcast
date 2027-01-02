"""The parties of an event that work on a page: producer (Control Center), director
(Director Panel), Race Control (its desk), commentator (cockpit) and viewer (public
timing). Each acts in its own browser context on the controls a person would use: a
control that is missing, hidden or disabled is a hard failure, and an action returns
only after the page showed its result. Without a browser every action is skipped.

A driver (the invite page on a phone) is a party with a page too.

An action is a mechanism (click this, submit that); the scenario decides the order."""
import contextlib
import http.client
import pathlib
import re
from urllib.parse import quote, urlencode, urlsplit

import expect
import probes
from roles import Role, ShotUnavailable, StepError, Unavailable, builtin, register, selectors

CONTROL_MS = 8000
CONFIRM_S = 10.0
LEAGUE_GRAPHIC_S = 120.0  # CTC renders the graphic after the draft; the relay asks again every 5 s
SLOW_S = 2.0             # the spec's soft threshold for a page showing a new state
JOB_S = 240.0
SIMULCAST_START_S = 30.0  # Start Part of a simulcast answers once YouTube is live, after at most 20 s
FEED_S = 120.0
POLL_MS = 100
DESK = selectors.DESK
STALE_S = 1.0
SAFETY_CAR_MIN_S = 1.0    # the relay takes one Safety Car change per person and second
DETACHED = "not attached"   # Playwright's text for an element the page replaced
HUD_FIELDS = ("stint", "streamer", "session", "flag", "racecontrol")
URI_SAFE = "!'()*~"      # what the page's encodeURIComponent leaves as it is
MEDIA_PLAYING = "OBS_MEDIA_STATE_PLAYING"
MEDIA_SLACK_S = 10.0     # how long past its length a clip may take to end on air
ERROR_S = 2.0            # how long a page takes to show the reason of a refused request
POINTER_STEPS = 12       # mouse moves per pointer travel in a record run: visible motion, not a jump
HOLD_MAX_S = 300
STANDINGS_HOLD_S = 8
DURATION = re.compile(r"\d{1,2}:[0-5]\d:[0-5]\d")   # H:MM:SS as the panel's timer shows it
RADIO_SETTINGS, RADIO_SETUPS = "/api/driver-radio", "/api/driver-radio/setups"
# The Driver radio setup's switches by their label.
RADIO_SWITCHES = {"engineer": "Enable AI Race Engineer", "lap_updates": "Short status after every lap",
                  "race_reports": "Start and finish report", "pit_interview": "Ask for the compound after a tyre change",
                  "voice": "Enable native voice", "speech": "Speak answers"}
ANSWER_S = 60.0          # how long the driver desk may take to ask its next question
FLAG_SIGNALS, FLAG_ROUTE = ("chip", "graphic", "both", "off"), "/api/flag-signals"


def _feed_inputs(snapshot):
    """The media inputs of an OBS snapshot that read a relay feed: a network source on loopback."""
    return {name for name, inp in (snapshot.get("inputs") or {}).items()
            if inp.get("kind") == "ffmpeg_source" and not inp["settings"].get("is_local_file")
            and urlsplit(str(inp["settings"].get("input") or "")).hostname in ("127.0.0.1", "localhost")}


def _restart_state(resp):
    """The red flag part of the race a restart route answered: red_flag, crash_question, restart."""
    try:
        race = (resp.json() or {}).get("race") or {}
    except Exception:  # noqa: BLE001  an answer without JSON has no race
        race = {}
    return {key: race.get(key) for key in ("red_flag", "crash_question", "restart")}


def stint_label(value):
    """`2` or "2" -> "Stint 2"; any other text as it is (a Schedule label)."""
    text = str(value).strip()
    return f"Stint {text}" if text.isdigit() else text

ATTR_SCRIPT = "(els, name) => els.length ? els[0].getAttribute(name) : null"


class Surface(builtin.PageRole):
    """A party's page. Subclasses set `service`, `path`, `ready` (a selector visible once
    the page works), `crew` (whose console token opens it) and `selectors`."""
    page_scrolls = False      # a page built to scroll, such as a long form, has no viewport finding
    service, path, ready, crew = "relay", "/", "body", ""
    sources = ()             # the shipped files `selectors` comes from (see the drift test)
    selectors = {}
    masked = ()              # selector keys a screenshot blacks out: invite and timing links

    def open(self):
        super().open()
        self._noted = set()

    def target(self):
        return self.path

    def act_open(self, args):
        if self.ctx.browser() is None:
            raise Unavailable(f"{self.kind} needs a browser: {self.ctx.browser_problem()}")
        spec = {"service": self.service, "path": self.target(), "wait_for": self.ready}
        who = self.instance or self.crew
        if who:
            spec["as"] = who
        return super().act_open(spec)

    def do(self, action, args):
        if self.pg is None and action not in ("open", "close"):
            self.act_open({})
        return super().do(action, args)

    def act_hold(self, args):
        """Keep the page in view for `seconds`: the action lasts that long, so the film
        plays the moment in real time."""
        seconds = args.get("seconds")
        if type(seconds) not in (int, float) or not 0 < seconds <= HOLD_MAX_S:
            raise StepError(f"hold: seconds is a number above 0 and up to {HOLD_MAX_S}, not {seconds!r}")
        with self.timed("wait", f"hold {seconds:g}s", budget=None):
            self.pg.wait_for_timeout(seconds * 1000)
        return {"seconds": seconds}

    # -- acting on controls ---------------------------------------------------
    def sel(self, key, **values):
        return self.selectors[key].format(**values)

    def control(self, selector, what):
        """The visible, enabled control at `selector`, scrolled into view."""
        with self.timed("control", what):
            return self._control(selector, what)

    def _control(self, selector, what):
        loc = self.pg.locator(selector).first
        try:
            loc.wait_for(state="visible", timeout=CONTROL_MS)
        except Exception:
            raise StepError(f"{what}: the control is missing or hidden ({selector})") from None
        if not loc.is_enabled():
            raise StepError(f"{what}: the control is disabled ({selector})")
        self._note_outside(loc, what)
        # A desk re-renders its rows with every poll: a row replaced between finding and
        # scrolling is found again, the locator resolves to the new one.
        begin = self.clock()
        while True:
            try:
                loc.scroll_into_view_if_needed(timeout=CONTROL_MS)
                return loc
            except Exception as exc:
                if DETACHED not in str(exc):
                    raise
                if self.clock() - begin >= CONTROL_MS / 1000:
                    raise StepError(f"{what}: the page keeps replacing the control, {DETACHED}") from None
                self.pg.wait_for_timeout(POLL_MS)

    def _note_outside(self, loc, what):
        if self.page_scrolls:
            return
        box, view = loc.bounding_box(), self.viewport
        if not box or what in self._noted:
            return
        if box["y"] < 0 or box["x"] < 0 or box["y"] + box["height"] > view["height"] \
                or box["x"] + box["width"] > view["width"]:
            self._noted.add(what)
            self.ctx.finding("soft", f"{what}: the control is outside the {view['width']}x{view['height']} "
                                     "viewport, the page has to be scrolled")

    def point(self, loc):
        """In a record run, move the visible pointer to the control's centre; returns `loc`."""
        rec = getattr(self.ctx, "recorder", None)
        box = loc.bounding_box() if rec else None
        if box:
            self.pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=POINTER_STEPS)
        return loc

    def click(self, selector, what):
        with self.timed("click", what):
            self.point(self.control(selector, what)).click(timeout=CONTROL_MS)

    def fill(self, selector, text, what):
        with self.timed("fill", what):
            self.point(self.control(selector, what)).fill(str(text), timeout=CONTROL_MS)

    def choose(self, selector, what, label=None, value=None):
        with self.timed("choose", what):
            loc = self.point(self.control(selector, what))
            try:
                if label is not None:
                    loc.select_option(label=str(label), timeout=CONTROL_MS)
                else:
                    loc.select_option(value=[str(v) for v in value] if isinstance(value, list) else str(value),
                                      timeout=CONTROL_MS)
            except Exception:
                raise StepError(f"{what}: no option {label if label is not None else value!r}") from None

    def text(self, selector):
        """The first match's text on one line, "" when there is none."""
        found = self.texts(selector)       # one read: an element that goes away is never waited for
        return found[0] if found else ""

    def attr(self, selector, name):
        return self.pg.locator(selector).evaluate_all(ATTR_SCRIPT, name) or ""

    def texts(self, selector):
        return [" ".join(t.split()) for t in self.pg.locator(selector).all_inner_texts()]

    def count(self, selector):
        return self.pg.locator(selector).count()

    def until(self, test, what, timeout=CONFIRM_S, slow=SLOW_S):
        """Wait until `test()` is truthy: the page showing the result of an action."""
        with self.timed("wait", what, budget=None):
            return self._until(test, what, timeout, slow)

    def _until(self, test, what, timeout, slow):
        begin = self.clock()
        while True:
            try:
                value = test()
            except Exception as exc:  # a locator between two renders: not there yet
                value, detail = None, builtin.redact(exc)
            else:
                detail = ""
            waited = self.clock() - begin
            if value:
                if slow is not None and waited > slow:
                    self.ctx.finding("soft", f"{what}: the page took {waited:.1f}s to show it")
                return value
            if waited >= timeout:
                raise StepError(f"{what}: not shown within {timeout:g}s" + (f" ({detail})" if detail else ""))
            self.pg.wait_for_timeout(POLL_MS)

    def answered(self, act, path, what, method=None, page=None, timeout=CONTROL_MS / 1000, budget=...):
        """Run `act` and return the page's own request to a route ending in `path` once
        it is answered (a console page sends it below `/console`). The answer may come
        during `act` or up to CONTROL_MS after it; `act` keeps its own timeouts. `method`
        tells a write from the page's poll of the same route, `page` names a tab the role opened.
        `timeout` replaces CONTROL_MS for a route that is slow by nature, `budget` its slow threshold."""
        with self.timed("request", what, budget=budget):
            return self._answered(act, path, what, method, page, timeout)

    def _answered(self, act, path, what, method=None, page=None, timeout=CONTROL_MS / 1000):
        got, page = [], page or self.pg

        def seen(resp):
            if not got and urlsplit(resp.url).path.endswith(path) \
                    and (method is None or resp.request.method == method):
                got.append(resp)
        page.on("response", seen)
        try:
            act()
            begin = self.clock()
            while not got and self.clock() - begin < timeout:
                self.pg.wait_for_timeout(POLL_MS)
        except StepError:
            raise
        except Exception as exc:  # Playwright's text says what the act met
            detail = builtin.redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__, self.ctx.secrets)
            raise StepError(f"{what}: the page sent no request to {path} ({detail})") from None
        finally:
            page.remove_listener("response", seen)
        if not got:
            raise StepError(f"{what}: the page sent no request to {path} within {timeout:g}s "
                            "of the action")
        resp = got[0]
        if resp.status >= 400:
            raise StepError(f"{what}: {path} answered HTTP {resp.status}")
        return resp

    def shown(self, selector):
        """The first match's text when a person can see it, else ""."""
        loc = self.pg.locator(selector)
        return self.text(selector) if loc.count() and loc.first.is_visible() else ""

    def accepting(self, act, text=None):
        """Run `act`, answering the one native dialog it opens with OK (with `text` for a
        prompt). The answer is withdrawn when `act` ends, so no later dialog gets it."""
        answered = []

        def answer(dialog):
            if not answered:
                answered.append(True)
                dialog.accept() if text is None else dialog.accept(text)
        self.pg.on("dialog", answer)
        try:
            return act()
        finally:
            self.pg.remove_listener("dialog", answer)

    def toggle(self, key, what, route, args, poll=None, light="on"):
        """Press a toggle key whose light is the class `light`. With `on` in `args`, let the
        page finish its next `poll` and wait for the light to read the opposite first: the
        page sends the state its light shows, and the relay switches only from that state."""
        def lit():
            return light in self.attr(key, "class").split()
        if "on" in args:
            want = bool(args["on"])
            if poll:
                self.answered(lambda: None, poll, f"{what}: the page's next poll")
            self.until(lambda: lit() != want, f"{what} reading {'off' if want else 'on'} before the press", slow=None)
        was = lit()
        self.answered(lambda: self.click(key, what), route, what)
        self.until(lambda: lit() != was, f"the {what} light")
        return {"on": not was}

    def switch(self, key, what, route, on, poll, light="on"):
        """Bring a toggle key to `on`: once the page's next `poll` set its light, a key
        already there is kept and any other is pressed. Result `pressed`."""
        self.control(key, what)
        with self.timed("wait", f"{what}: the page's next poll", budget=None):
            self._answered(lambda: None, poll, f"{what}: the page's next poll")
        if (light in self.attr(key, "class").split()) == on:
            return {"on": on, "pressed": False}
        return dict(self.toggle(key, what, route, {}, light=light), pressed=True)

    def facts(self):
        return {}

    def page(self):
        base = super().page()
        if self.pg is not None:
            base.update(self.facts())
        return base

    def shot(self, path, element=""):
        if self.pg is None:
            raise ShotUnavailable(f"role {self.name!r} has no open page")
        self._screenshot(element, path, [self.pg.locator(self.sel(k)) for k in self.masked], CONTROL_MS)


class LiveColumn:
    """A page with a live column (its `live` selector): `fit` fails when a visible control
    there needs scrolling, the layout promise of the panel and the desk (#1267). It waits
    for the role's `live_required` controls plus `require` (labels) and fails without them.
    `viewport` ([width, height]) measures in that window; `reachable` then only asks that
    scrolling the column reaches every control, so nothing clips one. The page may still
    settle its layout (the panel's program tile shrinks a frame later), so it measures
    again until the controls fit or the time is up. `rows` (a count) also asks that the
    page shows at least that many of its `rows` (the cockpit's timing cars) and that every
    row it shows fits whole, every column included, without scrolling: the count proves
    the cars are there, and no shown car may hide. `view` (area) opens one of its areas, so a screenshot shows it."""
    live_required = ()

    def area(self, name):
        self.click(self.sel("area", area=name), f"area {name}")

    def act_view(self, args):
        """Open an area, and on the Director Panel a race desk tab, so a screenshot shows it."""
        self.area(str(args.get("area", "")))
        if args.get("desk"):
            self.click(self.sel("desk_tab", sub=str(args["desk"])), f"Race desk: {args['desk']}")
        self.pg.evaluate(builtin.TOP_SCRIPT)
        return {"area": str(args.get("area", ""))}

    def _labels_in(self, found, labels):
        names = [c["label"] for c in found]
        return [want for want in labels if not any(n == want or n.startswith(want) for n in names)]

    def act_fit(self, args):
        size = args.get("viewport")
        if size is not None and (not isinstance(size, list) or len(size) != 2
                                 or not all(type(v) is int and v > 0 for v in size)):
            raise StepError(f"fit: viewport is [width, height], not {size!r}")
        want = list(self.live_required) + [str(x) for x in args.get("require", [])]
        key = "clip" if args.get("reachable") else "cut"
        rows = args.get("rows")
        if rows is not None:
            if type(rows) is not int or rows < 1:
                raise StepError(f"fit: rows is a whole number of at least 1, not {rows!r}")
            if "rows" not in self.selectors:
                raise StepError(f"{self.kind}: the page has no rows to measure")
        if size:
            self.pg.set_viewport_size({"width": size[0], "height": size[1]})
        last = {}

        def settled():
            found = last["found"] = self.fit_report(self.sel("live"))
            if not found or self._labels_in(found, want):
                return None
            if rows:
                shown = last["rows"] = self.rows_report(self.sel("rows")) or []
                if len(shown) < rows:
                    return None
            last["cut"] = [(c["label"], c[key]) for c in found if c[key] > builtin.FIT_TOLERANCE_PX]
            last["rows_cut"] = [(c["label"], max(c["cut"], c.get("side", 0))) for c in last.get("rows", [])
                                if max(c["cut"], c.get("side", 0)) > builtin.FIT_TOLERANCE_PX]
            return not last["cut"] and not last["rows_cut"]
        try:
            try:
                self.until(settled, f"{self.kind}: the live controls", slow=None)
            except StepError:
                found = last.get("found")
                if found is None:
                    raise StepError(f"{self.kind}: the page has no live column ({self.sel('live')})") from None
                if not found:
                    raise StepError(f"{self.kind}: the live column shows no control") from None
                if self._labels_in(found, want):
                    raise StepError(f"{self.kind}: the live column lacks {', '.join(self._labels_in(found, want))}") \
                        from None
                if rows and len(last.get("rows", [])) < rows:
                    raise StepError(f"{self.kind}: the page shows {len(last.get('rows', []))} of {rows} rows "
                                    f"({self.sel('rows')})") from None
        finally:
            if size:
                self.pg.set_viewport_size(dict(self.viewport))
        found, cut = last["found"], last.get("cut", [])
        if cut:
            how = "are clipped" if key == "clip" else "need scrolling"
            raise StepError(f"{self.kind}: {len(cut)} of {len(found)} live controls {how}: " +
                            ", ".join(f"{label} {px}px" for label, px in cut[:8]))
        narrow = [(c["label"], c["narrow"]) for c in found if c.get("narrow")]
        if narrow:
            raise StepError(f"{self.kind}: {len(narrow)} of {len(found)} live selects are too narrow to read: " +
                            ", ".join(f"{label} {px}px" for label, px in narrow[:8]))
        if last.get("rows_cut"):
            raise StepError(f"{self.kind}: {len(last['rows_cut'])} of {len(last['rows'])} rows need scrolling: " +
                            ", ".join(f"{label} {px}px" for label, px in last["rows_cut"][:8]))
        return {"controls": len(found), "rows": len(last["rows"])} if rows else {"controls": len(found)}


class CrewChat:
    """`chat` (text, and `name` on a page with a name field, default `chat_as`): the
    message is sent once the crew chat shows it."""
    chat_as = ""

    def act_chat(self, args):
        text = str(args.get("text", ""))
        if "chat_name" in self.selectors:
            self.fill(self.sel("chat_name"), args.get("name", self.chat_as), "chat name")
        self.fill(self.sel("chat_text"), text, "chat message")
        self.click(self.sel("chat_send"), "chat send")
        self.until(lambda: text in self.text(self.sel("chat_log")), "the message in the crew chat")
        return {"text": text}


@register
class ProducerRole(Surface):
    """The producer in the Control Center: `pick_track` (track), `race_settings`
    (formation, finish_mode, laps), `flag_signals` (on_air), `start_event` (qualifying, stint), `stop_event`,
    `relay_restart`, `league` (ref, timing_page), `graphics_labels`, `report` (seconds,
    scroll), `race_review` (seconds), `review_moment` (kind, n, seconds), `review_close`."""
    kind = "producer"
    service, ready = "ui", selectors.READY["PRODUCER"]
    sources = selectors.SOURCES["PRODUCER"]
    selectors = selectors.PRODUCER
    masked = ("invite", "timing")
    tabs = ("review",)       # a record run records the race review tab as `producer:review`
    JOBS = "/api/jobs/"

    def open(self):
        super().open()
        self.ended = set()       # paths of the job event streams the page saw end

    def act_open(self, args):
        fresh = self.pg is None
        out = super().act_open(args)
        if fresh:
            self.pg.on("requestfinished", self._finished)
        return out

    def _finished(self, request):
        path = urlsplit(request.url).path
        if path.startswith(self.JOBS):
            self.ended.add(path)

    def _requestfailed(self, request):
        # The page's done handler may close the stream before the server does.
        super()._requestfailed(request)
        self._finished(request)

    def view(self, name):
        self.click(self.sel("view", view=name), f"view {name}")

    def _no_error(self, name, what):
        loc = self.pg.locator(self.sel(name)).first
        if loc.count() and loc.is_visible():
            raise StepError(f"{what}: {self.text(self.sel(name))}")

    def act_pick_track(self, args):
        track = str(args.get("track") or self.ctx.event.get("track") or "")
        if not track:
            raise StepError("pick_track needs args.track or [event] track")
        self.view("home")
        self.until(lambda: self.count(self.sel("track_option", track=track)), f"layout {track} in the list")
        self.answered(lambda: self.choose(self.sel("track"), "Track layout", value=track),
                      "/api/event-track", "Track layout")
        self.until(lambda: self.control(self.sel("track"), "Track layout").input_value() == track,
                   "the picked layout")
        self._no_error("track_error", "Track layout")
        return {"track": track}

    def act_race_settings(self, args):
        done = {}
        self.view("home")
        if "formation" in args:
            box = self.control(self.sel("formation"), "Formation lap")
            if box.is_checked() != bool(args["formation"]):
                self.answered(lambda: box.set_checked(bool(args["formation"]), timeout=CONTROL_MS),
                              "/api/event-race", "Formation lap")
            done["formation"] = bool(args["formation"])
        if "finish_mode" in args:
            self.answered(lambda: self.choose(self.sel("finish_mode"), "How the race finishes",
                                              value=args["finish_mode"]), "/api/event-race", "Finish mode")
            done["finish_mode"] = args["finish_mode"]
        if "laps" in args:
            def enter():
                field = self.control(self.sel("laps"), "Lap count")
                field.fill(str(args["laps"]), timeout=CONTROL_MS)
                field.press("Tab", timeout=CONTROL_MS)
            self.answered(enter, "/api/event-race", "Lap count")
            done["laps"] = args["laps"]
        self._no_error("race_error", "Driver race")
        return done

    def _job(self, button, op, what, confirm=True):
        """Run the job behind `button` and wait for this job's result: once the page's
        event stream of this job (its id from the start answer) has ended, the chip shows
        it. The page hides the chip only while a job runs, which a quick job ends between
        two looks, so that is no sign of this job."""
        chip = self.sel("job")
        if confirm:
            self.click(self.sel(button), what)
        if confirm:
            resp = self.answered(lambda: self.click(self.sel("confirm"), f"{what}: confirm"), "/api/op/" + op, what)
        else:
            resp = self.answered(lambda: self.click(self.sel(button), what), "/api/op/" + op, what)
        try:
            job = resp.json().get("job_id")
        except Exception:  # noqa: BLE001  an answer without a job is checked below
            job = None
        if not job:
            raise StepError(f"{what}: the Control Center started no job")
        stream = f"{self.JOBS}{job}/stream"
        self.until(lambda: stream in self.ended, f"{what}: the job's end", timeout=JOB_S, slow=None)
        self.until(lambda: self.shown(chip), f"{what}: the job's result")
        result = self.text(chip)
        if result != "done":
            tail = builtin.redact(self.text(self.sel("job_log")), self.ctx.secrets)[-600:]
            raise StepError(f"{what}: the job ended {result!r}: {tail}")
        return {"job": result}

    def act_relay_restart(self, args):
        """Relay view, Restart: the relay comes back as a new process."""
        self.view("services")
        return self._job("relay_restart", "relay-restart", "Restart relay")

    def act_graphics_labels(self, args):
        """Event Profile, Assets, Refresh labels: the Sheet's aliases without downloading files."""
        self.view("profile")
        return self._job("graphics_labels", "graphics-metadata", "Refresh labels", confirm=False)

    def act_league(self, args):
        """Load the league service's event for `ref` on the Event Profile view; with `timing_page`,
        its widgets also go on the public live timing page. The result names the league graphics
        the load put in their slots ({name: slot}) and the load's warnings, when there are."""
        ref = args.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            raise StepError(f"league: ref is the league service's reference, not {ref!r}")
        timing = args.get("timing_page", False)
        if not isinstance(timing, bool):
            raise StepError(f"league: timing_page is true or false, not {timing!r}")
        self.view("profile")
        self.fill(self.sel("league_ref"), ref, "League service event reference")
        try:
            resp = self.answered(lambda: self.click(self.sel("league_load"), "Load"), "/api/league-event/load", "Load")
        except StepError:
            self._no_error("league_error", "league")
            raise
        body = resp.json() or {}
        if not body.get("ok"):
            raise StepError(f"league: {body.get('error') or 'loading failed'}")
        self.until(self.pg.locator(self.sel("league_event")).first.is_visible, "the loaded event")
        out = {"ref": ref, "title": self.text(self.sel("league_title")), "races": self.text(self.sel("league_races"))}
        out.update({k: body[k] for k in ("installed", "warnings") if body.get(k)})
        if timing:
            what = "League widgets on the public live timing page"
            box = self.control(self.sel("league_timing"), what)
            body = self.answered(lambda: box.set_checked(True, timeout=CONTROL_MS), "/api/league-event/timing",
                                 what).json() or {}
            if not body.get("ok"):
                raise StepError(f"league: {what}: {body.get('error') or 'switching failed'}")
            out["timing_page"] = True
        return out

    def act_flag_signals(self, args):
        """Event Profile, Flag signals: what Race Control's flags put on air (`on_air`: chip,
        graphic, both or off). A choice the select already shows is kept, since it would send nothing."""
        on_air, what = args.get("on_air"), "Flag signals"
        if on_air not in FLAG_SIGNALS:
            raise StepError(f"flag_signals: on_air is one of {', '.join(FLAG_SIGNALS)}, not {on_air!r}")
        field = self.sel("flag_signals")
        self.answered(lambda: self.view("profile"), FLAG_ROUTE, f"{what}: the stored choice", "GET")
        if self.control(field, what).input_value() == on_air:
            return {"on_air": on_air, "kept": True}
        resp = self.answered(lambda: self.choose(field, what, value=on_air), FLAG_ROUTE, what, "POST")
        self._no_error("flag_error", what)
        self.until(lambda: self.pg.locator(field).first.input_value() == on_air, f"{what}: the stored choice shown")
        return {"on_air": (resp.json() or {}).get("on_air"), "kept": False}

    def act_start_event(self, args):
        self.view("home")
        if args.get("stint"):
            self.fill(self.sel("stint"), args["stint"], "Stint number")
        if "qualifying" in args:
            self.control(self.sel("qualifying"), "Qualifying").set_checked(bool(args["qualifying"]),
                                                                           timeout=CONTROL_MS)
        return self._job("start", "event-start", "Start event")

    def act_stop_event(self, args):
        """Stop event on the Home view. The result also names what the stop left behind:
        `report` and `review` (a file written), `report_sent` (to Discord), `relay_pid`,
        `invite` and `timing` (still there), `feeds_released` (the feed inputs OBS was told
        to rebuild) and `scene_kept`. A run without an app home has only `job`, a real OBS
        no `feeds_released`."""
        before, obs = self.ctx.event_state(), self._obs_mark()
        self.view("home")
        out = self._job("stop", "event-stop", "Stop event")
        after = self.ctx.event_state()
        if before is not None and after is not None:
            out.update({kind: any(before[key].get(name) != stamp for name, stamp in after[key].items())
                        for kind, key in (("report", "reports"), ("review", "reviews"))})
            out["report_sent"] = after["report_messages"] > before["report_messages"]
            out.update({key: after[key] for key in ("relay_pid", "invite", "timing", "simulcast")})
        if obs is not None:
            state = self.ctx.obs.state
            snap = state.snapshot()
            out["scene_kept"] = snap["scene"] == obs["scene"]
            if obs["seq"] is not None:
                rebuilt = {r["requestData"].get("inputName") for r in state.requests_since(obs["seq"])
                           if r["requestType"] == "SetInputSettings"}
                out["feeds_released"] = sorted(rebuilt & _feed_inputs(snap))
        return out

    def _obs_mark(self):
        """The program scene and the request log's position before an action, None without an OBS."""
        state = getattr(self.ctx.obs, "state", None)
        if state is None:
            return None
        return {"scene": state.snapshot()["scene"], "seq": getattr(state, "request_seq", None)}

    def _no_problem(self, name, what):
        """Fail on the text of a status line that is always there and empty while all is well."""
        text = self.shown(self.sel(name))
        if text:
            raise StepError(f"{what}: {text}")

    def _box(self, key, what, on):
        box = self.control(self.sel(key), what)
        if box.is_checked() != on:
            box.set_checked(on, timeout=CONTROL_MS)

    def act_race_setup(self, args):
        """Telemetry view, Race setups: a new setup `name` under Manage setups, which is the
        one in use with its Race session, then that session's `laps` and `mandatory_stops`
        and Save to setup."""
        name, laps, stops = args.get("name"), args.get("laps"), args.get("mandatory_stops", 0)
        if not isinstance(name, str) or not name.strip():
            raise StepError(f"race_setup: name is the setup's name, not {name!r}")
        if type(laps) is not int or laps < 1 or type(stops) is not int or stops < 0:
            raise StepError(f"race_setup: laps is 1 or more and mandatory_stops 0 or more, not {laps!r}, {stops!r}")
        self.view("telemetry")
        self.click(self.sel("setup_manage"), "Manage setups")
        self.fill(self.sel("setup_name"), name, "Setup name")
        self.answered(lambda: self.click(self.sel("setup_create"), "New setup"), RADIO_SETUPS, "New setup", "POST")
        self.until(lambda: name in self.text(self.sel("setup_in_use")), f"the setup {name} in use")
        self.choose(self.sel("setup_mode"), "Session length", value="laps")
        self.fill(self.sel("setup_length"), laps, "Length")
        self.fill(self.sel("setup_stops"), stops, "Mandatory stops")
        self.answered(lambda: self.click(self.sel("setup_save"), "Save to setup"), RADIO_SETUPS, "Save to setup", "POST")
        self.until(lambda: not self.pg.locator(self.sel("setup_save")).first.is_enabled()
                   and self.pg.locator(self.sel("setup_length")).first.input_value() == str(laps),
                   f"the setup {name} saved")
        self._no_problem("setup_problem", "Race setups")
        return {"name": name, "session": self.text(self.sel("setup_session")).lower(), "laps": laps,
                "mandatory_stops": stops}

    def act_radio_settings(self, args):
        """Telemetry view, Driver radio setup: each named switch (engineer, lap_updates,
        race_reports, pit_interview, voice, speech) set as given, then Save profile radio
        settings. Result: every switch as the page shows it after the save, and `agent`."""
        want = {k: args[k] for k in RADIO_SWITCHES if k in args}
        if not want or not all(isinstance(v, bool) for v in want.values()) or set(args) - set(RADIO_SWITCHES):
            raise StepError(f"radio_settings: {', '.join(RADIO_SWITCHES)}, each true or false, not {args!r}")
        self.view("telemetry")
        for key, on in want.items():
            self._box("radio_" + key, RADIO_SWITCHES[key], on)
        self.answered(lambda: self.click(self.sel("radio_save"), "Save profile radio settings"),
                      RADIO_SETTINGS, "Save profile radio settings", "POST")

        def shown():
            return {k: self.pg.locator(self.sel("radio_" + k)).first.is_checked() for k in RADIO_SWITCHES}
        self.until(lambda: all(shown()[k] == on for k, on in want.items()), "the saved radio settings")
        self._no_problem("radio_problem", "Driver radio setup")
        return dict(shown(), agent=self.pg.locator(self.sel("radio_agent")).first.input_value())

    def act_recordings(self, args):
        """Telemetry view, Refresh recordings: the telemetry recordings the replay list offers."""
        self.view("telemetry")
        self.answered(lambda: self.click(self.sel("recordings_refresh"), "Refresh recordings"),
                      "/api/telemetry/recordings", "Refresh recordings")
        self._no_error("recordings_error", "Telemetry recordings")
        names = self.texts(self.sel("recordings"))
        return {"recordings": names, "count": len(names)}

    def act_report(self, args):
        """Report view: the newest post-event report, the one Stop event wrote, shows in the
        preview, which stays in view `seconds` (default 6) while the wheel scrolls it
        `scroll` times. Nothing is generated."""
        seconds, scroll = args.get("seconds", 6), args.get("scroll", 3)
        if type(seconds) not in (int, float) or not 0 < seconds <= HOLD_MAX_S or type(scroll) is not int or not 0 <= scroll <= 20:
            raise StepError(f"report: seconds is above 0 and up to {HOLD_MAX_S}, scroll 0-20, not {seconds!r}, {scroll!r}")
        self.view("report")
        preview = self.pg.locator(self.sel("report_frame"))
        self.until(preview.is_visible, "the report Stop event wrote", timeout=JOB_S, slow=None)
        box = preview.bounding_box()
        with self.timed("wait", f"hold {seconds:g}s", budget=None):
            self.pg.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=POINTER_STEPS)
            for _ in range(scroll):
                self.pg.wait_for_timeout(seconds * 1000 / (scroll + 1))
                self.pg.mouse.wheel(0, box["height"] * 0.6)
            self.pg.wait_for_timeout(seconds * 1000 / (scroll + 1))
        return {"written": True}

    def act_race_review(self, args):
        """Report view, Download of the newest race review, opened in a tab of its own that
        stays open for `review_moment`; a record run records it as `<role>:review`. The tab
        shows the moments `seconds` (default 4). Result `moments`: the list's rows."""
        seconds = args.get("seconds", 4)
        if type(seconds) not in (int, float) or not 0 < seconds <= HOLD_MAX_S:
            raise StepError(f"race_review: seconds is a number above 0 and up to {HOLD_MAX_S}, not {seconds!r}")
        self.view("report")
        link = self.sel("review_download")
        self.until(lambda: self.count(link), "a race review in the list")
        try:
            with self.pg.expect_download(timeout=CONTROL_MS) as info:
                self.click(link, "Download the race review")
            html = pathlib.Path(info.value.path()).read_text(encoding="utf-8")
        except StepError:
            raise
        except Exception as exc:  # noqa: BLE001  Playwright's text says why no file came
            raise StepError(f"race_review: no download ({builtin.redact(exc, self.ctx.secrets)})") from None
        self.review_close()
        tab = self.context.new_page()
        rec = getattr(self.ctx, "recorder", None)
        if rec:
            rec.page_opened(f"{self.name}:{self.tabs[0]}", tab, self.viewport)
        self.review = tab
        tab.set_content(html)
        with self.on_review():
            rows = self.until(lambda: self.count(self.sel("moments")), "the race review's moments")
            self.pg.locator(self.sel("moment_kind")).scroll_into_view_if_needed()
            with self.timed("wait", f"hold {seconds:g}s", budget=None):
                self.pg.wait_for_timeout(seconds * 1000)
        return {"moments": rows}

    def act_review_moment(self, args):
        """In the open race review: Show of the `n`th (default 1) moment of `kind` (start,
        pit, dc, red_flag, final_lap; "" for all), the standings at that time in view
        `seconds` (default 5)."""
        kind, n, seconds = str(args.get("kind") or ""), args.get("n", 1), args.get("seconds", 5)
        if type(n) is not int or n < 1 or type(seconds) not in (int, float) or not 0 < seconds <= HOLD_MAX_S:
            raise StepError(f"review_moment: n is 1 or more, seconds above 0 and up to {HOLD_MAX_S}")
        if getattr(self, "review", None) is None:
            raise StepError("review_moment: no race review is open (race_review first)")
        with self.on_review():
            box = self.sel("moment_kind")
            if self.control(box, "Show moments").input_value() != kind:
                self.choose(box, "Show moments", value=kind)
            show = self.sel("moment_show", n=n)
            try:
                self.control(show, f"moment {n} of {kind or 'all'}")
            except StepError:
                raise StepError(f"review_moment: the race review lists no moment {n} of {kind or 'all'}") from None
            self.click(show, f"Show moment {n} of {kind or 'all'}")
            with self.timed("wait", f"hold {seconds:g}s", budget=None):
                self.pg.wait_for_timeout(seconds * 1000)
        return {"kind": kind, "n": n}

    def act_review_close(self, args):
        """Close the race review's tab; `closed` is false when none was open."""
        return {"closed": self.review_close()}

    def review_close(self):
        tab, self.review = getattr(self, "review", None), None
        if tab is None:
            return False
        tab.close()
        rec = getattr(self.ctx, "recorder", None)
        if rec:
            rec.page_closed(f"{self.name}:{self.tabs[0]}")
        return True

    @contextlib.contextmanager
    def on_review(self):
        """The page actions inside act on the race review's tab."""
        desk, self.pg = self.pg, self.review
        try:
            yield
        finally:
            self.pg = desk

    def facts(self):
        return {"summary": self.text(self.sel("summary")), "relay": self.text(self.sel("relay")),
                "job": self.text(self.sel("job"))}


@register
class DirectorRole(LiveColumn, CrewChat, Surface):
    """The director on the Director Panel: `approve_link` (stint, area), `schedule_link` (stint, url), `next`, `scene`
    (scene: a program key such as Stint, Split, Standby, Intermission), `graphic` (name, scene, on), `pov` (on), `hud` (field, value), `mode`
    (mode), `start_part`, `end_part`, `red_flag` (on), `show_dashboard` (on), `cue` (text,
    target, level), `chat` (text, name), `play` (media: intro, trailer or outro), `timer`
    (duration as H:MM:SS), `timer_key` (key: START, RESET, HIDE or SHOW), `live_timing` (on), `quali_result`
    (on), `arm` (on, feed), `pov_link` (url, name), `pov_feed` (key: RELOAD or STOP), `view` (area), `fit`."""
    kind = "director"
    vocab_stint_actions = ("approve_link",)   # their `stint` is a label of the Configuration Stints column
    path, ready = "/panel", selectors.READY["DIRECTOR"]
    sources = selectors.SOURCES["DIRECTOR"]
    live_required = selectors.LIVE_REQUIRED["DIRECTOR"]
    selectors = selectors.DIRECTOR
    masked = ("links",)
    chat_as = "Director"

    def _classes(self, selector):
        return self.attr(selector, "class").split()

    def act_approve_link(self, args):
        """APPROVE a submitted link in the Handover area, or with `area = "schedule"` in the
        Schedule area's pending list, which also holds the links the handover never lists
        (the stint on air, qualifying)."""
        stint, area = stint_label(args.get("stint", "")), args.get("area", "handover")
        if area == "schedule":
            return self._approve_submission(stint)
        if area != "handover":
            raise StepError(f"approve_link: area is handover or schedule, not {area!r}")
        self.area("handover")
        row = self.sel("handover_row", stint=stint)
        self.answered(lambda: self.click(self.sel("approve", stint=stint), f"APPROVE {stint}"),
                      "/submissions/approve", f"APPROVE {stint}")
        self.until(lambda: "link ready" in self.text(row), f"{stint}: link ready")
        return {"stint": stint}

    def _approve_submission(self, stint):
        self.area("schedule")
        row = self.sel("submission", stint=stint)
        self.until(lambda: self.count(row) == 1, f"one pending submission for {stint}")
        self.answered(lambda: self.click(self.sel("submission_approve", stint=stint), f"APPROVE {stint}"),
                      "/submissions/approve", f"APPROVE {stint}")
        self.until(lambda: not self.count(row), f"{stint}: the submission approved")
        return {"stint": stint}

    def act_schedule_link(self, args):
        """Type a stream link (`url`) into the Schedule area's row of `stint` and press SAVE;
        the row keeps its streamer and stint. `in_sheet` is false while the link lives only in the relay."""
        stint, url = stint_label(args.get("stint", "")), str(args.get("url", ""))
        self.area("schedule")
        field, save = self.sel("schedule_url", stint=stint), self.sel("schedule_save", stint=stint)
        try:
            self.control(field, f"{stint}: stream link")
        except StepError:
            raise StepError(f"no Schedule row of {stint!r}") from None
        self.fill(field, url, f"{stint}: stream link")
        resp = self.answered(lambda: self.click(save, f"SAVE {stint}"), "/schedule/set", f"SAVE {stint}", "POST")
        error = (resp.json() or {}).get("error")
        if error:
            raise StepError(f"schedule_link: {error}")
        self.until(lambda: "syncing" not in self._classes(save), f"{stint}: the link saved")
        return {"stint": stint, "url": url, "in_sheet": "on" not in self._classes(self.sel("schedule_local", stint=stint))}

    @staticmethod
    def check_args(do, args, ctc):
        """The problem with a step's args that the scenario can show before the run, or None."""
        if do == "arm":
            if set(args) - {"on", "feed"} or type(args.get("on", True)) is not bool \
                    or args.get("feed", "A") not in ("A", "B"):
                return f"arm takes on (true or false) and feed (A or B), not {args!r}"
        if do == "pov_link" and not (set(args) == {"url", "name"}
                                     and all(isinstance(v, str) and v.strip() for v in args.values())):
            return f"pov_link needs url and name, both non-empty, not {args!r}"
        if do == "pov_feed" and not (set(args) == {"key"} and args["key"] in ("RELOAD", "STOP")):
            return f"pov_feed: key is RELOAD or STOP, not {args!r}"
        return None

    def _relay_answer(self, act, route, what, method=None):
        """Run `act` and return the relay's JSON answer; its `error` fails the step, since the
        relay refuses these with HTTP 200."""
        body = self.answered(act, route, what, method).json() or {}
        if body.get("error"):
            raise StepError(f"{what}: {body['error']}")
        return body

    def act_arm(self, args):
        """Manual arm: ARM (`on`, default true) or STOP of the live column's key, which always
        works the off-air feed, or with `feed` of that feed's row in the Troubleshoot area.
        A key that offers the other press fails the step."""
        on = args.get("on", True)
        word, offer = ("ARM", "1") if on else ("STOP", "0")
        if args.get("feed"):
            feed = args["feed"]
            self.area("fault")
            key, lit = self.sel("arm_feed", feed=feed, on=offer), self.sel("arm_feed", feed=feed, on="1")
            shows = lambda: ("armed" in self._classes(lit)) == on  # noqa: E731
        else:
            key = self.sel("arm")
            self.control(key, "the ARM key")
            try:
                self.until(lambda: self.attr(key, "data-on") == offer, f"the ARM key offering {word}", slow=None)
            except StepError:
                raise StepError(f"the ARM key reads {self.text(key)!r}, not {word}") from None
            feed = self.attr(key, "data-feed")
            shows = lambda: self.attr(key, "data-on") != offer  # noqa: E731
        what = f"{word} feed {feed}"
        self._relay_answer(lambda: self.click(key, what), f"/feed/{feed}/{'activate' if on else 'deactivate'}", what)
        self.until(shows, f"{what} shown")
        return {"feed": feed, "on": on}

    def act_pov_link(self, args):
        """Type the driver's stream link and name into the Schedule area's POV row and press
        SAVE; `in_sheet` is false while they live only in the relay."""
        self.area("schedule")
        self.fill(self.sel("pov_name"), args["name"], "POV name")
        self.fill(self.sel("pov_url"), args["url"], "POV link")
        save = self.sel("pov_save")
        self._relay_answer(lambda: self.click(save, "SAVE POV"), "/pov/set", "SAVE POV", "POST")
        self.until(lambda: "syncing" not in self._classes(save), "the POV row saved")
        return {"url": args["url"], "name": args["name"], "in_sheet": "on" not in self._classes(self.sel("pov_local"))}

    def act_pov_feed(self, args):
        """POV RELOAD or POV STOP in the Troubleshoot area's feed keys (`key`)."""
        self.area("fault")
        what = f"POV {args['key']}"
        self._relay_answer(lambda: self.click(self.sel("pov_feed", word=args["key"]), what),
                           f"/pov/{args['key'].lower()}", what)
        return {"key": args["key"]}

    def act_next(self, args):
        try:
            self.until(lambda: self.count(self.sel("next_ready")), "NEXT ready", timeout=FEED_S, slow=None)
        except StepError:
            raise StepError(f"NEXT is not ready: {self.text(self.sel('next_sub'))}") from None
        before = self.text(self.sel("on_air"))
        self.answered(lambda: self.click(self.sel("next"), "NEXT"), "/next", "NEXT")
        self.until(lambda: self.text(self.sel("on_air")) != before, "the next stint on air")
        return {"on_air": self.text(self.sel("on_air"))}

    def act_scene(self, args):
        scene = str(args.get("scene", "")).strip()
        key = self.sel("scene", scene=selectors.regex_literal(scene.upper()))
        try:
            self.until(lambda: scene and self.count(key) == 1, "the scene keys")
        except StepError:
            raise StepError(f"scene {scene!r}: {self.count(key) if scene else 0} matching scene keys") from None
        self.answered(lambda: self.click(key, f"scene {scene}"), "/obs/scene", f"scene {scene}")
        self.until(lambda: "air" in self._classes(key), f"scene {scene} on air")
        return {"scene": scene}

    def _clip(self, source):
        """OBS's (mediaState, mediaDuration, mediaCursor) of a clip in ms: the panel shows none."""
        try:
            status = self.ctx.obs.state.request("GetMediaInputStatus", {"inputName": source}, origin="http") or {}
        except Exception as exc:  # noqa: BLE001  OBS's own words say why
            raise StepError(f"{source}: OBS gives no media status ({builtin.redact(exc)})") from None
        return status.get("mediaState"), status.get("mediaDuration"), status.get("mediaCursor")

    def _playing(self, source):
        """(length, seconds left of the current loop) of a playing clip, else None. The
        clips loop, so OBS never reports their end: a cursor counts within its loop."""
        state, length, cursor = self._clip(source)
        if state != MEDIA_PLAYING or not isinstance(length, (int, float)) or length <= 0:
            return None
        at = cursor % length if isinstance(cursor, (int, float)) and cursor >= 0 else 0
        return length / 1000, (length - at) / 1000

    def act_play(self, args):
        """Take the Intro, Trailer or Outro key and return once the clip reached the end of
        the loop it plays. The panel shows no media state: OBS's cursor tells the end."""
        name = str(args.get("media", "")).strip().lower()
        source = selectors.MEDIA.get(name)
        if source is None:
            raise StepError(f"play: media is intro, trailer or outro, not {name!r}")
        if self.ctx.obs is None:
            raise StepError(f"play {name}: this run has no OBS to tell when the clip ends")
        key = self._one(self.sel("media", source=source), f"{name} key")
        self.answered(lambda: self.click(key, source), "/obs/scene", source)
        self.until(lambda: "air" in self._classes(key), f"{source} on air")
        length, left = self.until(lambda: self._playing(source), f"{source} playing", slow=None)
        begin = self.clock()
        self.until(lambda: self.clock() - begin >= left, f"{source}: its end", timeout=left + MEDIA_SLACK_S, slow=None)
        return {"media": name, "source": source, "length_s": round(length, 1), "left_s": round(left, 1)}

    def act_red_flag(self, args):
        """Press RED FLAG, a toggle from the cover state the key shows."""
        return self.toggle(self.sel("red_flag"), "RED FLAG", "/obs/source", args, poll="/obs/state")

    def _one(self, key, what):
        try:
            self.until(lambda: self.count(key) == 1, what)
        except StepError:
            raise StepError(f"{what}: {self.count(key)} matching keys ({key})") from None
        return key

    def act_league_take(self, args):
        """Wait for the league service's staged result graphic and press USE AS RACE RESULTS."""
        self.area("race")
        self.until(self.pg.locator(self.sel("league_graphic")).first.is_visible,
                   "the league result graphic", timeout=float(args.get("timeout", LEAGUE_GRAPHIC_S)), slow=None)
        resp = self.answered(lambda: self.click(self.sel("league_take"), "USE AS RACE RESULTS"),
                             "/league/graphic/take", "USE AS RACE RESULTS")
        body = resp.json() or {}
        if not body.get("ok"):
            raise StepError(f"league_take: {body.get('error') or 'refused'}")
        return {"taken": True}

    def act_league_widget(self, args):
        """SHOW or HIDE of the league widget `title` in the Race area; one already in that state is kept."""
        title = str(args.get("title") or "")
        if not title:
            raise StepError("league_widget: name the widget's title")
        want = bool(args.get("on", True))
        self.area("race")
        key = self.sel("league_widget", title=title)
        if (self.text(key) == "HIDE") == want:
            return {"on": want}
        action = "show" if want else "hide"
        resp = self.answered(lambda: self.click(key, f"{action.upper()} {title}"), f"/{action}", f"{action} {title}")
        body = resp.json() or {}
        if not body.get("ok"):
            raise StepError(f"league_widget: {body.get('error') or 'refused'}")
        self.until(lambda: (self.text(key) == "HIDE") == want, f"the {title} widget's {action.upper()} state")
        return {"on": want}

    def act_live_timing(self, args):
        """Press LIVE TIMING in the Overlays card, a toggle from the light the panel polled."""
        return self.toggle(self._one(self.sel("live_timing"), "LIVE TIMING"), "LIVE TIMING", "/obs/live-timing",
                           args, poll="/obs/state")

    def act_quali_result(self, args):
        """Press QUALI RESULT under LIVE TIMING, a toggle from the light the status poll lit."""
        return self.toggle(self._one(self.sel("quali_result"), "QUALI RESULT"), "QUALI RESULT",
                           "/obs/quali-result", args, poll="/status")

    def act_graphic(self, args):
        """Toggle a graphic key by its caption; `scene` (the key's tag) tells two apart."""
        name, scene = str(args.get("name", "")).upper(), str(args.get("scene", ""))
        self.area("graphics")
        key = self.sel("graphic_in", name=name, scene=scene) if scene else self.sel("graphic", name=name)
        out = self.toggle(self._one(key, f"graphic {name}"), f"graphic {name}", "/obs/source", args,
                          poll="/obs/state")
        return dict(out, name=name)

    def act_telemetry(self, args):
        """The TELEMETRY key of a solo POV panel: the HUD's telemetry block `on` (default
        true); a key already in that state is kept (result `pressed`)."""
        return self.switch(self._one(self.sel("telemetry"), "TELEMETRY"), "TELEMETRY", "/telemetry/toggle",
                           bool(args.get("on", True)), "/status")

    def act_rec(self, args):
        """The REC key of a solo POV panel: the telemetry recording `on` (default true)."""
        return self.switch(self._one(self.sel("rec"), "REC"), "REC", "/telemetry/record/toggle",
                           bool(args.get("on", True)), "/status", light="air")

    def act_pov(self, args):
        """Toggle the POV box's visibility."""
        return self.toggle(self._one(self.sel("pov"), "POV"), "POV", "/pov/toggle", args)

    def act_hud(self, args):
        """Set a HUD field (stint, streamer, session, flag, racecontrol); "" clears it."""
        field, value = str(args.get("field", "")), str(args.get("value", ""))
        if field not in HUD_FIELDS:
            raise StepError(f"hud field is one of {', '.join(HUD_FIELDS)}, not {field!r}")
        self.area("hud")
        box = self.sel("hud_field", field=field)
        route = f"/setup/set/{field}/{quote(value, safe=URI_SAFE)}" if value else f"/setup/clear/{field}"
        self.until(lambda: self.control(box, f"HUD {field}").is_enabled(), f"HUD {field} ready")
        self.answered(lambda: self.choose(box, f"HUD {field}", value=value), route, f"HUD {field}")
        self.until(lambda: self.control(box, f"HUD {field}").input_value() == value, f"HUD {field} = {value!r}")
        return {"field": field, "value": value}

    def act_mode(self, args):
        """Switch the relay between race and qualifying mode (Schedule, confirmed)."""
        mode = str(args.get("mode", "")).lower()
        if mode not in ("race", "qualifying"):
            raise StepError("mode is 'race' or 'qualifying'")
        self.area("schedule")
        switch = self.sel("mode_switch")
        self.control(switch, "mode switch")
        if mode.upper() not in self.text(switch).upper():
            raise StepError(f"the switch offers {self.text(switch)!r}, not {mode}")
        self.accepting(lambda: self.answered(lambda: self.click(switch, "mode switch"), "/mode/" + mode, "mode switch"))
        self.until(lambda: self.text(self.sel("mode_chip")).upper() == mode.upper(), f"{mode} mode")
        return {"mode": mode}

    def _part(self, verb, route, shows):
        self.area("broadcast")
        button = self.sel("part_button")
        self.control(button, f"{verb} Part")
        label = self.text(button)
        if not label.startswith(verb + " Part"):
            raise StepError(f"the Part button reads {label!r}, not {verb} Part")
        self.click(button, label)
        phrase = self.until(lambda: self.shown(self.sel("part_phrase")), "the confirmation phrase")
        self.fill(self.sel("part_input"), phrase, "confirmation phrase")
        slow = {"timeout": SIMULCAST_START_S, "budget": None} if self.ctx.event.get("simulcast") else {}
        self.answered(lambda: self.click(self.sel("part_confirm"), f"{label}: Confirm"), route, label, **slow)
        status = self.sel("part_status")
        self.until(lambda: any(word in self.text(status) for word in shows), f"{label}: the Part status")
        return {"part": label, "status": self.text(status)}

    def act_timer(self, args):
        """SET… in the HUD area's Timer keys: the race duration, typed into the panel's prompt."""
        duration = str(args.get("duration", ""))
        if not DURATION.fullmatch(duration):
            raise StepError(f"timer: duration is H:MM:SS, not {duration!r}")
        self.area("hud")
        # The prompt's answer stays armed until its request is answered, then never longer.
        self.accepting(lambda: self.answered(lambda: self.click(self.sel("timer_set"), "Timer SET"),
                                             "/timer/set/" + duration, "Timer SET"), duration)
        self.until(lambda: f"duration {duration}" in self.text(self.sel("timer_info")), f"the timer's duration {duration}")
        return {"duration": duration}

    TIMER_KEYS = {"START": "/timer/start", "RESET": "/timer/reset", "HIDE": "/timer/hide", "SHOW": "/timer/show"}

    def act_timer_key(self, args):
        """START, RESET, HIDE or SHOW in the HUD area's Timer keys."""
        key = args.get("key")
        if key not in self.TIMER_KEYS:
            raise StepError(f"timer_key: key is {' or '.join(self.TIMER_KEYS)}, not {key!r}")
        self.area("hud")
        self.answered(lambda: self.click(self.sel("timer_key", label=key), f"Timer {key}"),
                      self.TIMER_KEYS[key], f"Timer {key}")
        return {"key": key}

    def act_start_part(self, args):
        """Start the next broadcast Part: OBS goes live after the typed confirmation."""
        return self._part("Start", "/parts/start", ("LIVE",))

    def act_end_part(self, args):
        """End the live Part. Ending the last one stops the event, relay included."""
        return self._part("End", "/parts/end", ("ended", "complete", "ending"))

    def act_show_dashboard(self, args):
        on = bool(args.get("on", True))
        self.area("race")
        if not self.pg.locator(self.sel("dashboard")).first.is_visible():
            self.click(self.sel("desk_tab", sub="dashboard"), "Race desk: Dashboard")
        show, hide = DESK["dashboard_show"], DESK["dashboard_hide"]
        want, shown = (hide, show) if on else (show, hide)
        button = self.sel("dashboard")
        self.control(button, "Show dashboard")
        if self.text(button) != shown:
            raise StepError(f"the dashboard button does not read {shown!r}")
        self.answered(lambda: self.click(button, shown), "/drivers/race/settings", shown)
        self.until(lambda: self.text(button) == want, f"the button reading {want!r}")
        return {"on": on}

    def act_display(self, args):
        """The Race area's Dashboard tab: Show compound and Show fuel (`compound`, `fuel`:
        true or false); a switch already in that state is kept."""
        want = {k: args[k] for k in ("compound", "fuel") if k in args}
        if not want or not all(isinstance(v, bool) for v in want.values()):
            raise StepError("display needs args.compound or args.fuel, true or false")
        self.area("race")
        if not self.pg.locator(self.sel("dashboard")).first.is_visible():
            self.click(self.sel("desk_tab", sub="dashboard"), "Race desk: Dashboard")
        out = {}
        for key, on in want.items():
            label = DESK["show_" + key]
            box = self.sel("input", label=label)
            if self.control(box, label).is_checked() == on:
                out[key] = "kept"
                continue
            self.answered(lambda box=box, label=label: self.click(box, label), "/drivers/race/settings", label)
            self.until(lambda box=box, on=on: self.pg.locator(box).first.is_checked() == on,
                       f"{label} {'on' if on else 'off'}")
            out[key] = "on" if on else "off"
        return out

    def act_cue(self, args):
        text = str(args.get("text", ""))
        self.area("cues")
        if args.get("target"):
            self.choose(self.sel("cue_target"), "Cue target", label=args["target"])
        if args.get("level"):
            self.choose(self.sel("cue_level"), "Cue level", label=args["level"])
        self.fill(self.sel("cue_text"), text, "Cue text")
        self.answered(lambda: self.click(self.sel("cue_send"), "SEND CUE"), "/cues/send", "SEND CUE")
        return {"text": text}

    def facts(self):
        return {"on_air": self.text(self.sel("on_air")),
                "up_next": self.text(self.sel("up_next")), "next": self.text(self.sel("next_sub")),
                "next_ready": bool(self.count(self.sel("next_ready"))),
                "next_step": self.text(self.sel("next_step")),
                "banners": self.texts(self.sel("banner")), "health": self.attr(self.sel("health"), "title"),
                "red_flag": "on" in self._classes(self.sel("red_flag")),
                "simulcast": self.texts(self.sel("simulcast")),
                "league_result": self.text(self.sel("league_state"))}


@register
class DirectorBRole(DirectorRole):
    """The director on the Director Panel of producer B's relay, after a takeover."""
    kind = "director_b"
    service = "relay_b"
    needs_event = "second_producer"


TAKING_OVER = re.compile(r"^Taking over at stint (\d+) \(from A's (\w+)\)", re.M)


@register
class ProducerBRole(Role):
    """Producer B at the command line of a second install on the same machine: `takeover`
    (`racecast event takeover` against producer A's relay, without `--stint`) and
    `stop_event`. The Control Center's takeover names no port, so it cannot reach a second
    relay on one machine."""
    kind = "producer_b"
    needs_event = "second_producer"

    def act_takeover(self, args):
        port = urlsplit(self.ctx.url("relay")).port
        code, output = self.ctx.second_producer(["event", "takeover", "127.0.0.1", "--port", str(port)])
        found = TAKING_OVER.search(output)
        if not found:
            raise StepError(f"takeover: no stint taken over (exit {code}): {output.strip()[-400:]}")
        lines = [line.strip() for line in output.splitlines()]
        return {"stint": int(found.group(1)), "source": found.group(2), "exit": code,
                "notes": [line for line in lines if line.startswith("note:")],
                "warnings": [line for line in lines if line.startswith("WARNING")]}

    def act_stop_event(self, args):
        code, output = self.ctx.second_producer(["event", "stop"])
        if code:
            raise StepError(f"stop_event: exit {code}: {output.strip()[-400:]}")
        return {"exit": code}


@register
class RaceControlRole(LiveColumn, Surface):
    """Race Control on its desk: `approve_driver` (name, entry), `approve_drivers` (one by
    one), `approve_all` (Approve all waiting), `reject_driver` (name), `correct_driver`
    (name, entry, stint), `compound` (entry, code), `compounds` (code, skip), `race_start`,
    `show_standings` (entry), `final_lap`, `finish`, `red_flag`, `release`,
    `safety_car` (kind, on), `restart_point` (seconds), `restart_swap` (a, b), `crash_answer` (choice),
    `restart_stint` (next), `restart_tyres` (new), `tyre_stop` (entry, change),
    `end_race` (the frozen standings under the red flag are the result),
    `retire` (entry), `undo_retire` (entry), `rejoin` (entry), `set_name` (entry, name, driver),
    `display` (compound, fuel: the dashboard's Show compound and Show fuel),
    `estimate` (entry, ref, seconds, ahead), `correction` (entry, metres, pits, reason),
    `set_time` and `add_lap` (entry, time; qualifying), `confirm_advance` (segment, add,
    remove: the Qualifying area's entrants box), `note` (text, target), `confirm_dc`
    (entry), `hand_dc` (entry, seconds ago: 0 or an event list offset), `withdraw_dc` (entry),
    `early_change` (entry, anchor: exit, stop or now) and `early_keep` (entry) for an early
    box exit, `class_laps` (class, stint, laps), `view` (area), `fit`. An
    action first opens the desk area that holds its controls; the race controls stay in
    the live column."""
    kind = "race_control"
    path, ready, crew = "/console/race-control", selectors.READY["RACE_CONTROL"], "Sim Race Control"
    base = "/race-control"
    sources = selectors.SOURCES["RACE_CONTROL"]
    live_required = selectors.LIVE_REQUIRED["RACE_CONTROL"]
    selectors = selectors.RACE_CONTROL
    masked = ("links",)
    tabs = ("standings",)    # a record run records the Show standings tab as `race_control:standings`

    def _line(self):
        status = self.sel("status")
        return self.text(status), "err" in self.attr(status, "class").split()

    def _status(self, what, expect, before):
        """The desk's status line after an action; an error line fails the step. The
        line `before` the click counts only once it outlived STALE_S: the desk writes
        the new one a moment after its request is answered."""
        begin = self.clock()

        def settled():
            line = self._line()
            return line if line[0] and (line != before or self.clock() - begin >= STALE_S) else None
        text, error = self.until(settled, f"{what}: the desk's status line")
        if error:
            raise StepError(f"{what}: {text}")
        if not text.startswith(expect):
            raise StepError(f"{what}: the desk says {text!r}, not {expect!r}")
        return text

    def _press(self, label, route, done, armed=False, key="button", restart=False):
        """Click the desk button `label`; an armed one asks for a second click. With `restart`
        the result carries the red flag state the relay answered."""
        button = self.sel(key, label=label)
        before = self._line()
        if armed:
            self.click(button, label)
            self.until(lambda: self.text(button) == DESK["confirm_prefix"] + label, f"{label}: the confirm state")
        resp = self.answered(lambda: self.click(button, label), self.base + route, label)
        out = {"status": self._status(label, done, before)}
        return dict(out, race=_restart_state(resp)) if restart else out

    def _waiting(self, name):
        """The waiting request of `name` and how many of that name wait."""
        self.area("drivers")
        row = self.sel("request", name=name)
        try:
            return row, self.until(lambda: self.count(row), "the request")
        except StepError:
            raise StepError(f"no waiting request of {name!r}") from None

    def _approve(self, name, row, before):
        self.answered(lambda: self.click(self.sel("request_approve", name=name), f"Approve {name}"),
                      self.base + "/drivers/requests/approve", f"Approve {name}")
        self.until(lambda: self.count(row) < before, f"{name} approved")

    def act_approve_driver(self, args):
        name = str(args.get("name", ""))
        row, before = self._waiting(name)
        if args.get("entry"):
            self.choose(self.sel("request_entry", name=name), f"Entry of {name}", value=args["entry"])
        self._approve(name, row, before)
        return {"name": name}

    def act_correct_driver(self, args):
        """Change a waiting request's entry or stint (a multi-lobby event), then approve it."""
        name, entry = str(args.get("name", "")), str(args.get("entry") or "")
        stint = stint_label(args["stint"]) if args.get("stint") else ""
        if not entry and not stint:
            raise StepError("correct_driver needs args.entry or args.stint")
        row, before = self._waiting(name)
        if entry:
            self.choose(self.sel("request_entry", name=name), f"Entry of {name}", value=entry)
        if stint:
            self.choose(self.sel("request_stint", name=name), f"Stint of {name}", value=stint)
        approved = self.sel("approved", name=name)

        def matching():
            rows = [t.split(" \u00b7 ") for t in self.texts(approved)]
            return sum(1 for r in rows if (not entry or r[0] == entry) and (not stint or r[-1] == stint))
        had, line = matching(), self._line()
        self._approve(name, row, before)
        status = self._status(f"Approve {name}", "Driver approved", line)
        self.until(lambda: matching() > had, f"{name} approved as {' '.join(filter(None, [entry, stint]))}")
        return {"name": name, "entry": entry, "stint": stint, "status": status}

    def act_reject_driver(self, args):
        """Reject a waiting request: Reject is armed, a second click confirms it."""
        name = str(args.get("name", ""))
        row, before = self._waiting(name)
        button, what = self.sel("request_reject", name=name), f"Reject {name}"
        line = self._line()
        self.click(button, what)
        self.until(lambda: self.text(button) == DESK["confirm_prefix"] + DESK["reject"], f"{what}: the confirm state")
        self.answered(lambda: self.click(button, what), self.base + "/drivers/requests/reject", what)
        self.until(lambda: self.count(row) < before, f"{name} rejected")
        return {"name": name, "status": self._status(what, "Driver rejected", line)}

    def act_compound(self, args):
        """Set an entry's tyre compound (`code` such as RM, "" clears it) in the tyre table."""
        entry, code = str(args.get("entry", "")), str(args.get("code") or "")
        self.area("dashboard")
        box, what = self.sel("compound", entry=entry), f"compound of {entry}"
        line = self._line()

        def pick():
            self.control(box, what).focus(timeout=CONTROL_MS)   # the desk answers in the part with the focus
            self.choose(box, what, value=code)
        self.answered(pick, self.base + "/drivers/race/compound", what)
        return {"entry": entry, "code": code, "status": self._status(what, "Compound set", line)}

    def act_approve_drivers(self, args):
        """Approve every waiting request, top to bottom; none waiting is a failure."""
        self.area("drivers")
        self.until(lambda: self.count(self.sel("waiting")), "a waiting driver request")
        names = []
        while self.count(self.sel("waiting")):
            name = self.text(self.sel("waiting_name"))
            self.act_approve_driver({"name": name})
            names.append(name)
        return {"approved": len(names), "names": names}

    def act_approve_all(self, args):
        """Approve all waiting: one confirmed press approves the requests the desk lists."""
        self.area("drivers")
        try:
            self.until(lambda: self.count(self.sel("waiting")), "a waiting driver request")
        except StepError:
            raise StepError("approve_all: no waiting driver request") from None
        label = DESK["approve_all"]
        button, before = self.sel("button", label=label), self._line()
        self.click(button, label)
        self.until(lambda: self.text(button) == DESK["confirm_prefix"] + label, f"{label}: the confirm state")
        resp = self.answered(lambda: self.click(button, label), self.base + "/drivers/requests/approve-pending", label)
        try:
            body = resp.json() or {}
        except Exception:  # noqa: BLE001  an answer without a body approved nothing the step can name
            body = {}
        approved, skipped = list(body.get("approved") or []), list(body.get("skipped") or [])
        done = f"{len(approved)} driver" if approved else "No driver approved"
        return {"approved": len(approved), "skipped": len(skipped), "names": [a.get("name") for a in approved],
                "status": self._status(label, done, before)}

    def act_compounds(self, args):
        """Enter `code` as the compound of every entry the tyre table lists, except `skip`;
        `by_entry` ({entry: code}) gives single entries their own. An entry already on its
        compound is kept, since its select would send nothing."""
        code, skip = str(args.get("code") or ""), list(args.get("skip") or [])
        by_entry = {str(k): str(v) for k, v in dict(args.get("by_entry") or {}).items()}
        self.area("dashboard")
        try:
            entries = self.until(lambda: self.texts(self.sel("tyre_entries")), "the tyre table's entries")
        except StepError:
            raise StepError("compounds: the tyre table lists no entry") from None
        unknown = [e for e in skip if e not in entries]
        if unknown:
            raise StepError(f"compounds: skip: no entry {unknown[0]!r} in the tyre table")
        unknown = [e for e in by_entry if e not in entries]
        if unknown:
            raise StepError(f"compounds: by_entry: no entry {unknown[0]!r} in the tyre table")
        changed, kept = [], []
        for entry in entries:
            if entry in skip:
                continue
            want = by_entry.get(entry, code)
            if self.control(self.sel("compound", entry=entry), f"compound of {entry}").input_value() == want:
                kept.append(entry)
                continue
            self.act_compound({"entry": entry, "code": want})
            changed.append(entry)
        return {"code": code, "changed": changed, "kept": kept}

    def act_change_compounds(self, args):
        """Enter each team's compound the moment its car leaves the box with its `stint`
        driver (the `field` drivers role, default `drivers`, knows), one team after the
        other, until every entry but `skip` has or `timeout` seconds (default 600) pass.
        `code` for all, `by_entry` ({entry: code}) for single entries; a team already on
        its compound is kept. Result `order` (as they left) and `kept`."""
        code, skip = str(args.get("code") or ""), set(args.get("skip") or [])
        by_entry = {str(k): str(v) for k, v in dict(args.get("by_entry") or {}).items()}
        stint, timeout = args.get("stint"), args.get("timeout", 600)
        field = self.ctx.fields.get(str(args.get("field") or "drivers"))
        if type(stint) is not int or stint < 1:
            raise StepError(f"change_compounds: stint is the 1-based stint the drivers change to, not {stint!r}")
        if type(timeout) not in (int, float) or not 0 < timeout <= 1800:
            raise StepError(f"change_compounds: timeout is 1-1800 seconds, not {timeout!r}")
        if field is None:
            raise StepError("change_compounds: no drivers role has registered a field")
        self.area("dashboard")
        entries = self.until(lambda: self.texts(self.sel("tyre_entries")), "the tyre table's entries")
        unknown = [e for e in list(skip) + list(by_entry) if e not in entries]
        if unknown:
            raise StepError(f"change_compounds: no entry {unknown[0]!r} in the tyre table")
        todo, order, kept, end = [e for e in entries if e not in skip], [], [], self.clock() + timeout
        while todo:
            try:
                ready = self.until(lambda: [e for e in field.out_of_box(stint) if e in todo],
                                   "a car out of the box", timeout=max(0.0, end - self.clock()), slow=None)
            except StepError:
                raise StepError(f"change_compounds: {', '.join(todo)} did not leave the box with the stint "
                                f"{stint} driver within {timeout:g}s") from None
            for entry in ready:
                want = by_entry.get(entry, code)
                if self.control(self.sel("compound", entry=entry), f"compound of {entry}").input_value() != want:
                    self.act_compound({"entry": entry, "code": want})
                else:
                    kept.append(entry)
                todo.remove(entry)
                order.append(entry)
        return {"code": code, "order": order, "kept": kept}

    def act_race_start(self, args):
        """Race start in the live column, pressed with the cars on the grid."""
        self.area("race")
        return self._press(DESK["race_start"], "/drivers/race/start", "Race start armed", armed=True)

    def act_show_standings(self, args):
        """Show standings of `entry`'s disconnect event: the desk opens the frozen standings
        of before its last packet in a new tab, which stays in view for `seconds` once it
        lists its rows, then closes. A record run records the tab as `<role>:standings`."""
        entry, seconds = str(args.get("entry", "")), args.get("seconds", STANDINGS_HOLD_S)
        if type(seconds) not in (int, float) or not 0 < seconds <= HOLD_MAX_S:
            raise StepError(f"show_standings: seconds is a number above 0 and up to {HOLD_MAX_S}, not {seconds!r}")
        with self._standings(entry) as (tab, rows):
            with self.timed("wait", f"hold {seconds:g}s", budget=None):
                self.pg.wait_for_timeout(seconds * 1000)
        return {"entry": entry, "rows": rows}

    @contextlib.contextmanager
    def _standings(self, entry):
        """The tab Show standings opens from the event row of `entry` and its row count,
        once it lists its rows; closed at the end."""
        self.area("race")
        key, what = self.sel("dc_standings", entry=entry), f"Show standings of {entry}"
        try:
            self.control(key, what)
        except StepError:
            raise StepError(f"no event of {entry!r} to show the standings of") from None
        try:
            with self.context.expect_page(timeout=CONTROL_MS) as info:
                self.click(key, what)
            tab = info.value
        except StepError:
            raise
        except Exception as exc:  # noqa: BLE001  Playwright's text says why no tab opened
            raise StepError(f"{what}: no tab opened ({builtin.redact(exc, self.ctx.secrets)})") from None
        rec = getattr(self.ctx, "recorder", None)
        if rec:
            rec.page_opened(f"{self.name}:{self.tabs[0]}", tab, self.viewport)
        try:
            tab.wait_for_load_state(timeout=CONTROL_MS)
            yield tab, self.until(lambda: tab.locator(self.sel("snapshot_rows")).count(), "the frozen standings")
        finally:
            tab.close()
            if rec:
                rec.page_closed(f"{self.name}:{self.tabs[0]}")

    def _tab_click(self, tab, key, what):
        """Click a control of a tab the desk opened: missing, hidden or disabled fails."""
        loc = tab.locator(self.sel(key)).first
        try:
            loc.wait_for(state="visible", timeout=CONTROL_MS)
        except Exception:
            raise StepError(f"{what}: the control is missing or hidden ({self.sel(key)})") from None
        if not loc.is_enabled():
            raise StepError(f"{what}: the control is disabled ({self.sel(key)})")
        loc.click(timeout=CONTROL_MS)

    @staticmethod
    def _receipt(note):
        """The snapshot page's note once it answers a pick: its receipt or an error, not an older hint."""
        text = " ".join(note.inner_text().split())
        return text if text.startswith("Restart point set") or "err" in (note.get_attribute("class") or "").split() else ""

    def act_restart_point(self, args):
        """Set the red flag's restart point: Show standings on the RED FLAG event row,
        `seconds` before the lobby went silent (one of the row's choices, default 10), then
        Use for restart and Confirm on the frozen standings. Returns the relay's red flag state."""
        seconds = args.get("seconds", 10)
        self.area("race")
        before = self.text(self.sel("restart_point"))
        self.choose(self.sel("event_offset", entry=DESK["flag_event"]), "Seconds before the last packet", value=seconds)
        with self._standings(DESK["flag_event"]) as (tab, rows):
            self._tab_click(tab, "snapshot_use", "Use for restart")
            self.until(tab.locator(self.sel("snapshot_ask")).first.is_visible, "the restart point's confirm question")
            resp = self.answered(lambda: self._tab_click(tab, "snapshot_yes", "Confirm"),
                                 self.base + "/drivers/race/restart-point", "Use for restart", "POST", page=tab)
            note = tab.locator(self.sel("snapshot_note")).first
            text = self.until(lambda: self._receipt(note), "the restart point's receipt")
            if "err" in (note.get_attribute("class") or "").split():
                raise StepError(f"restart_point: {text}")
            race = _restart_state(resp)     # a closed tab's answer has no body left
        # The desk holds the order's old revision until its next poll, a swap before that answers 409.
        self.until(lambda: self.text(self.sel("restart_point")) not in ("", before, DESK["restart_at_flag"]),
                   "the new restart point on the desk")
        return {"rows": rows, "note": text, "race": race}

    def act_restart_swap(self, args):
        """Swap two held cars (`a`, `b`) in the Race area's restart order under the red flag."""
        a, b = str(args.get("a", "")), str(args.get("b", ""))
        self.area("race")
        self.choose(self.sel("select", label=DESK["swap_first"]), "First car to swap", value=a)
        self.choose(self.sel("select", label=DESK["swap_second"]), "Second car to swap", value=b)
        return self._press(DESK["swap"], "/drivers/race/restart-order", f"{a} and {b} swapped", armed=True, restart=True)

    def act_crash_answer(self, args):
        """Answer the question a RED FLAG after the restart began asks: `choice` new (a new
        crash) or repeat (the same restart again)."""
        choice = args.get("choice")
        if choice not in ("new", "repeat"):
            raise StepError(f"crash_answer: choice is new or repeat, not {choice!r}")
        label, done = (DESK["crash_new"], "New crash: the race is held") if choice == "new" else \
            (DESK["crash_repeat"], "Same restart again: every car back on its restart place")
        return self._press(label, "/drivers/race/red-flag-answer", done, armed=True, restart=True)

    def act_final_lap(self, args):
        return self._press(DESK["final_lap"], "/drivers/race/final-lap", "Final lap")

    def act_formation_lap(self, args):
        return self._press(DESK["formation_lap"], "/drivers/race/formation-lap", "Formation Lap on the HUD")

    def act_finish(self, args):
        return self._press(DESK["finish"], "/drivers/race/finish", "Race finished", armed=True)

    def act_red_flag(self, args):
        return self._press(DESK["red_flag"], "/red-flag", "RED FLAG", armed=True)

    def act_release(self, args):
        return self._press(DESK["release"], "/drivers/race/release", "Restart released", armed=True)

    def act_safety_car(self, args):
        """Send the Safety Car or the VSC (`kind` sc or vsc) out, or bring it in (`on` false)."""
        kind, on = str(args.get("kind", "sc")), args.get("on", True) is not False
        if kind not in ("sc", "vsc"):
            raise StepError("safety_car: kind is sc or vsc")
        label = DESK["vsc" if kind == "vsc" else "safety_car"] + ("" if on else DESK["bring_in"])
        done = ("VSC" if kind == "vsc" else "Safety Car") + (" out" if on else " in")
        last = getattr(self, "_sc_at", None)
        if last is not None:
            self.until(lambda: self.clock() - last > SAFETY_CAR_MIN_S, "the relay's pause between two presses", slow=None)
        out = self._press(label, "/drivers/race/safety-car", done)
        self._sc_at = self.clock()
        return out

    def act_end_race(self, args):
        return self._press(DESK["end_race"], "/drivers/race/red-flag-end",
                           "Race ended: the frozen standings are the result", armed=True)

    def act_restart_stint(self, args):
        """Choose the red flag's restart stint in the Race area's restart panel: the next
        stint with `next`, else the stint of the crash; a choice the select already holds is
        kept, since it would send nothing."""
        nxt = args.get("next")
        if not isinstance(nxt, bool):
            raise StepError("restart_stint needs args.next, true or false")
        self.area("race")
        field, value = self.sel("select", label=DESK["restart_stint"]), "next" if nxt else "same"
        if self.control(field, "Restart stint").input_value() == value:
            return {"kept": True}
        before = self._line()
        self.answered(lambda: self.choose(field, "Restart stint", value=value), self.base + "/drivers/race/restart-stint",
                      "Restart stint")
        return {"status": self._status("Restart stint", "Restart in the", before)}

    def act_restart_tyres(self, args):
        """Choose whether the red flag restart counts a new tyre set (`new`) in the live
        column's restart controls; a choice the select already holds is kept, since it would
        send nothing."""
        new = args.get("new")
        if not isinstance(new, bool):
            raise StepError("restart_tyres needs args.new, true or false")
        field, value = self.sel("select", label=DESK["restart_tyres"]), "new" if new else "same"
        if self.control(field, "Tyres at the restart").input_value() == value:
            return {"kept": True}
        before = self._line()
        self.answered(lambda: self.choose(field, "Tyres at the restart", value=value),
                      self.base + "/drivers/race/restart-tyres", "Tyres at the restart")
        return {"status": self._status("Tyres at the restart", "Restart tyres set", before)}

    def act_tyre_stop(self, args):
        """Decide the open pit stop of `entry` in the tyre table: `change` true is Tyres
        changed (the compound on its select), false is No change; both armed."""
        entry, change = str(args.get("entry", "")), args.get("change")
        if not isinstance(change, bool):
            raise StepError("tyre_stop needs args.change, true or false")
        self.area("dashboard")
        key, label = ("tyre_changed", "Tyres changed") if change else ("tyre_kept", "No change")
        button = self.sel(key, entry=entry)
        try:
            self.control(button, f"{label} of {entry}")
        except StepError:
            raise StepError(f"no open pit stop of {entry!r} to decide") from None
        before = self._line()
        self.click(button, label)
        self.until(lambda: self.text(button) == DESK["confirm_prefix"] + label, f"{label}: the confirm state")
        self.answered(lambda: self.click(button, label), self.base + "/drivers/race/tyre-set", f"{label} of {entry}")
        return {"status": self._status(label, "Tyre change counted" if change else "No tyre change", before)}

    def act_retire(self, args):
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["retire_entry"]), "Entry to retire", value=args.get("entry"))
        return self._press(DESK["retire"], "/drivers/race/retire", "Retired", armed=True)

    def act_undo_retire(self, args):
        """Undo DNF of `entry`: it counts on from the distance it had."""
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["retire_entry"]), "Entry to retire", value=args.get("entry"))
        return self._press(DESK["undo_retire"], "/drivers/race/retire", "Retirement undone")

    def act_set_name(self, args):
        """Set name: the shown `name` of `entry`'s driver (`driver`: the registered name, default
        the first the desk offers) in the Corrections area."""
        entry, name = str(args.get("entry") or ""), str(args.get("name") or "")
        if not entry or not name:
            raise StepError("set_name needs args.entry and args.name")
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["name_entry"]), "Entry whose driver name to change", value=entry)
        if args.get("driver"):
            self.choose(self.sel("select", label=DESK["name_driver"]), "Driver whose name to change",
                        value=args["driver"])
        self.fill(self.sel("input", label=DESK["name_text"]), name, "Shown driver name")
        return self._press(DESK["set_name"], "/drivers/race/driver-name", "Name set")

    def act_display(self, args):
        """The dashboard's Show compound and Show fuel switches (`compound`, `fuel`: true or
        false); a switch already in that state is kept, since a click would turn it over."""
        want = {k: args[k] for k in ("compound", "fuel") if k in args}
        if not want or not all(isinstance(v, bool) for v in want.values()):
            raise StepError("display needs args.compound or args.fuel, true or false")
        self.area("dashboard")
        out = {}
        for key, on in want.items():
            label = DESK["show_" + key]
            box = self.sel("input", label=label)
            if self.control(box, label).is_checked() == on:
                out[key] = "kept"
                continue
            before = self._line()
            self.answered(lambda box=box, label=label: self.click(box, label), self.base + "/drivers/race/settings",
                          label)
            out[key] = self._status(label, f"{label} {'on' if on else 'off'}", before)
        return out

    def act_rejoin(self, args):
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["rejoin_entry"]), "Team to rejoin", value=args.get("entry"))
        return self._press(DESK["rejoin"], "/drivers/race/rejoin", "Rejoin marked")

    def act_go_time(self, args):
        """Enter a car's GO countdown seconds in the GO countdowns window, opened from the
        Corrections area when it is closed or minimised."""
        self.area("corrections")
        if not self.count(self.sel("go_window")):
            self.click(self.sel("button", label=DESK["go_open"]), "GO countdowns")
        self.choose(self.sel("select", label=DESK["go_entry"]), "Car to count down", value=args.get("entry"))
        self.fill(self.sel("input", label=DESK["go_seconds"]), args.get("seconds", ""), "Seconds")
        return self._press(DESK["go_set"], "/drivers/race/go-time", "Countdown time set", key="go_button")

    def act_go_open(self, args):
        """Open the GO countdowns window from the Corrections area, as Race Control does when
        a countdown starts."""
        self.area("corrections")
        if not self.count(self.sel("go_window")):
            self.click(self.sel("button", label=DESK["go_open"]), "GO countdowns")
            self.until(lambda: self.count(self.sel("go_window")), "the GO countdowns window open")
        return {"open": True}

    def act_go_minimize(self, args):
        """Minimise the open GO countdowns window, so it stops covering the desk; with no
        countdown left the same button closes it."""
        if not self.count(self.sel("go_window")):
            raise StepError("the GO countdowns window is not open")
        self.click(self.sel("go_button", label=DESK["go_minimize"]), "Minimize")
        self.until(lambda: not self.count(self.sel("go_window")), "the GO countdowns window minimised")
        return {"minimised": True}

    def act_confirm_dc(self, args):
        """Confirm the open disconnect event of `entry` in the Race area's events list."""
        entry = str(args.get("entry", ""))
        self.area("race")
        key = self.sel("dc_confirm", entry=entry)
        try:
            self.control(key, f"Confirm DC of {entry}")
        except StepError:
            raise StepError(f"no open event of {entry!r} to confirm") from None
        before = self._line()
        self.answered(lambda: self.click(key, f"Confirm DC of {entry}"), self.base + "/drivers/race/recording/event",
                      f"Confirm DC of {entry}")
        return {"status": self._status("Confirm DC", "DC confirmed", before)}

    def act_hand_dc(self, args):
        """Record the DC of `entry` by hand, `seconds` ago (default now), in the Corrections area."""
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["dc_entry"]), "Car that disconnected", value=args.get("entry"))
        self.choose(self.sel("select", label=DESK["dc_when"]), "When the car disconnected",
                    value=args.get("seconds", 0))
        return self._press(DESK["dc"], "/drivers/race/dc", "DC recorded", armed=True)

    def act_withdraw_dc(self, args):
        """Withdraw the open hand DC of `entry` in the Race area's events list."""
        entry = str(args.get("entry", ""))
        self.area("race")
        key = self.sel("dc_withdraw", entry=entry)
        try:
            self.control(key, f"Withdraw DC of {entry}")
        except StepError:
            raise StepError(f"no hand DC of {entry!r} to withdraw") from None
        before = self._line()
        self.answered(lambda: self.click(key, f"Withdraw DC of {entry}"), self.base + "/drivers/race/recording/event",
                      f"Withdraw DC of {entry}")
        return {"status": self._status("Withdraw DC", "DC withdrawn", before)}

    def act_class_laps(self, args):
        """Set the lap count of a class after the first one in one stint lobby (its column of
        the Race area's Stint laps); a count the field already holds is kept, since its input
        would send nothing."""
        cls, stint = str(args.get("class", "")), str(args.get("stint", ""))
        if not cls or not stint:
            raise StepError("class_laps needs args.class and args.stint, e.g. { class = \"GT3\", stint = \"Stint 3\" }")
        name = f"{cls} in {stint}"
        self.area("race")
        field = self.sel("input", label=DESK["class_laps"] + name)
        if self.control(field, f"Lap count of {name}").input_value() == str(args.get("laps", "")):
            return {"kept": True}
        before = self._line()

        def enter():
            box = self.control(field, f"Lap count of {name}")
            box.fill(str(args.get("laps", "")), timeout=CONTROL_MS)
            box.press("Tab", timeout=CONTROL_MS)
        self.answered(enter, self.base + "/drivers/race/stint-laps", f"Lap count of {name}")
        return {"status": self._status(f"Lap count of {name}", f"{cls} lap count of {stint} saved", before)}

    def act_stint_laps(self, args):
        """Set the lap count of each stint lobby ({label: laps}) in the Race area's Stint laps;
        a count its field already holds is kept, since its input would send nothing."""
        counts = args.get("laps")
        if not isinstance(counts, dict) or not counts:
            raise StepError("stint_laps needs args.laps, e.g. { \"Stint 1\" = 7 }")
        for label, laps in counts.items():
            if type(laps) is not int or laps < 1:
                raise StepError(f"the lap count of {label} is a whole number from 1, not {laps!r}")
        self.area("race")
        changed, kept = {}, []
        for label, laps in counts.items():
            field = self.sel("input", label=DESK["class_laps"] + label)
            if self.control(field, f"Lap count of {label}").input_value() == str(laps):
                kept.append(label)
                continue
            before = self._line()

            def enter(field=field, label=label, laps=laps):
                box = self.control(field, f"Lap count of {label}")
                box.fill(str(laps), timeout=CONTROL_MS)
                box.press("Tab", timeout=CONTROL_MS)
            self.answered(enter, self.base + "/drivers/race/stint-laps", f"Lap count of {label}")
            self._status(f"Lap count of {label}", f"{label} lap count saved", before)
            changed[label] = laps
        return {"set": changed, "kept": kept}

    def act_estimate(self, args):
        """Set estimate: a quiet car follows `ref`, a car that still sends gets the gap as a correction."""
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["estimate_entry"]), "Entry to estimate", value=args.get("entry"))
        self.choose(self.sel("select", label=DESK["estimate_side"]), "Behind or ahead",
                    label=DESK["side_ahead"] if args.get("ahead") else DESK["side_behind"])
        self.choose(self.sel("select", label=DESK["estimate_ref"]), "Reference entry", value=args.get("ref"))
        self.fill(self.sel("input", label=DESK["estimate_seconds"]), args.get("seconds", ""), "Seconds")
        return self._press(DESK["estimate"], "/drivers/race/estimate", ("Estimated", "Gap held as a correction"))

    def _early(self, entry, key, label, route, done):
        """Answer the live column's early box exit question of `entry` with its armed button."""
        button = self.sel(key, entry=entry)
        try:
            self.control(button, f"{label} of {entry}")
        except StepError:
            raise StepError(f"no early box exit of {entry!r} to decide") from None
        before = self._line()
        self.click(button, label)
        self.until(lambda: self.text(button) == DESK["confirm_prefix"] + label, f"{label}: the confirm state")
        self.answered(lambda: self.click(button, label), self.base + route, f"{label} of {entry}")
        return {"status": self._status(label, done, before)}

    def act_early_change(self, args):
        """Change now for an early box exit, counted from `anchor` (default the next car's box exit)."""
        entry = str(args.get("entry", ""))
        anchor = args.get("anchor", "exit")
        if anchor not in ("exit", "stop", "now"):
            raise StepError(f"early_change: anchor is exit, stop or now, not {anchor!r}")
        try:
            self.control(self.sel("early_change", entry=entry), f"Change now of {entry}")
        except StepError:
            raise StepError(f"no early box exit of {entry!r} to decide") from None
        self.choose(self.sel("early_anchor", entry=entry), "Count the change", value=anchor)
        return self._early(entry, "early_change", "Change now", "/drivers/race/change", "Change applied")

    def act_early_keep(self, args):
        """Keep the team of an early box exit on its old car."""
        entry = str(args.get("entry", ""))
        return self._early(entry, "early_keep", "Keep old car", "/drivers/race/early-exit-dismiss",
                           "Early box exit dismissed")

    def act_correction(self, args):
        """Correct an entry's distance (`metres`) or pit stop count (`pits`), with a reason."""
        self.area("corrections")
        self.choose(self.sel("select", label=DESK["correct_entry"]), "Entry to correct", value=args.get("entry"))
        if "metres" in args:
            self.fill(self.sel("input", label=DESK["correct_metres"]), args["metres"], "metres")
        if "pits" in args:
            self.fill(self.sel("input", label=DESK["correct_pits"]), args["pits"], "pit stops")
        self.fill(self.sel("input", label=DESK["correct_reason"]), args.get("reason", ""), "Reason")
        return self._press(DESK["correct"], "/drivers/race/correct", "Correction applied")

    def act_set_time(self, args):
        """Set an entry's qualifying time (`time` as m:ss.mmm)."""
        self.area("qualifying")
        self.choose(self.sel("select", label=DESK["quali_entry"]), "Qualifying entry", value=args.get("entry"))
        self.fill(self.sel("input", label=DESK["quali_time"]), args.get("time", ""), "Qualifying time")
        return self._press(DESK["set_time"], "/drivers/race/quali", "Qualifying time set")

    def act_note(self, args):
        """Send a note to the commentators (`target`: the Send to label, default as shown)."""
        self.area("note")
        text = str(args.get("text", ""))
        if args.get("target"):
            self.choose(self.sel("note_target"), "Send to", label=args["target"])
        self.fill(self.sel("note_text"), text, "note")
        message = self.sel("note_message")
        self.answered(lambda: self.click(self.sel("note_send"), "Send"), "/race-control/cues", "Send")
        self.until(lambda: self.text(message), "the note's receipt")
        if "err" in self.attr(message, "class").split():
            raise StepError(f"note: {self.text(message)}")
        return {"text": text}

    def act_add_lap(self, args):
        self.area("qualifying")
        self.choose(self.sel("select", label=DESK["quali_entry"]), "Qualifying entry", value=args.get("entry"))
        self.fill(self.sel("input", label=DESK["quali_time"]), args.get("time", ""), "Qualifying time")
        return self._press(DESK["add_lap"], "/drivers/race/quali-lap", "Qualifying lap added")

    def act_confirm_advance(self, args):
        """Confirm who drives the advance segment `segment` in the Qualifying area's
        entrants box: uncheck each team of `remove`, add each of `add`, then confirm.
        Returns the list the relay stored and whether it differs from the proposal."""
        segment = str(args.get("segment") or "")
        if not segment:
            raise StepError("confirm_advance needs args.segment")
        self.area("qualifying")
        for entry in args.get("remove") or ():
            box = self.sel("input", label=DESK["advance_entry"].format(entry=entry, segment=segment))
            with self.timed("check", f"{entry} in {segment}"):
                self.point(self.control(box, f"{entry} in {segment}")).set_checked(False, timeout=CONTROL_MS)
        for entry in args.get("add") or ():
            label = DESK["advance_add"].format(segment=segment)
            self.choose(self.sel("select", label=label), label, value=entry)
            add = DESK["advance_add_button"].format(segment=segment)
            self.click(self.sel("button", label=add), add)
        label = DESK["advance_confirm"].format(segment=segment)
        before = self._line()
        resp = self.answered(lambda: self.click(self.sel("button", label=label), label),
                             self.base + "/drivers/race/quali-advance", label)
        self._status(label, f"{segment} entrants confirmed", before)
        try:
            race = (resp.json() or {}).get("race") or {}
        except Exception:
            race = {}
        item = next((a for a in race.get("quali_advance") or () if a.get("segment") == segment), {})
        return {"segment": segment, "entries": item.get("confirmed"), "differs": item.get("differs")}

    def facts(self):
        text, error = self._line()
        return {"waiting": self.count(self.sel("waiting")), "status": text, "status_error": error,
                "lap_line": self.text(self.sel("lap_line"))}


@register
class CommentatorRole(LiveColumn, CrewChat, Surface):
    """A commentator in the cockpit (`commentator:<crew name>`): `submit_link` (url,
    stint; it opens My stint), `chat` (text), `view` (area), `fit` (with `rows`, the
    timing cars). `page(role)` reads the tally and counts the timing rows."""
    kind = "commentator"
    vocab_stint_actions = ("submit_link",)   # their `stint` is a label of the Configuration Stints column
    by_commentator = True
    path, ready = "/cockpit", selectors.READY["COMMENTATOR"]
    sources = selectors.SOURCES["COMMENTATOR"]
    live_required = selectors.LIVE_REQUIRED["COMMENTATOR"]
    selectors = selectors.COMMENTATOR

    def open(self):
        super().open()
        if not self.instance:
            raise StepError("a commentator is `commentator:<crew name>`")

    def act_submit_link(self, args):
        url, stint = str(args.get("url", "")), stint_label(args.get("stint", ""))
        self.area("stint")
        self.choose(self.sel("stint"), "Your stint", value=stint)   # the label gains "(replace)" on a row with a link
        self.fill(self.sel("url"), url, "stream link")
        resp = self.answered(lambda: self.click(self.sel("submit"), "Submit for approval"),
                             "/cockpit/submit", "Submit for approval")
        self.until(lambda: "Submitted" in self.text(self.sel("message")), "the submission's receipt")
        try:
            data = resp.json()
        except Exception:
            data = {}
        return {"id": data.get("id") if isinstance(data, dict) else None, "stint": stint}

    def facts(self):
        tally = self.sel("tally")
        return {"tally": self.text(tally),
                "on_air": "onair" in self.attr(tally, "class").split(),
                "pending": self.text(self.sel("pending")), "message": self.text(self.sel("message")),
                "timing_rows": self.count(self.sel("rows"))}


@register
class RadioRole(Surface):
    """The Driver Radio desk of `radio:<crew name>`: `answer` (value: the button of the
    question the desk asks, such as RH after a tyre change or yes for the final lap; timeout: seconds
    the question may take to show) and `read` (count, timeout: the radio's messages, oldest
    first, once it holds that many)."""
    kind = "radio"
    by_commentator = True
    path, ready = "/console/driver-radio", selectors.READY["RADIO"]
    sources = selectors.SOURCES["RADIO"]
    selectors = selectors.RADIO
    MESSAGES, SNAPSHOT = "/console/driver-radio/messages", "/console/driver-radio/snapshot"

    def open(self):
        super().open()
        if not self.instance:
            raise StepError("the driver desk is `radio:<crew name>`")

    def _read(self, path):
        """A route the desk polls, read with its person's console token."""
        status, doc = probes.http_json(self.ctx.url(self.service), path + "?" + urlencode({"t": self.ctx.token(self.instance)}))
        if status != 200 or not isinstance(doc, dict):
            raise StepError(f"{path} answered HTTP {status}: {expect.short(doc)}")
        return doc

    def facts(self):
        try:
            doc, snapshot = self._read(self.MESSAGES), self._read(self.SNAPSHOT)
        except (OSError, http.client.HTTPException, StepError) as exc:   # a check may read this after the relay ended
            return {"error": str(exc)}
        rows = [{k: m.get(k) for k in ("preset", "kind", "text")} for m in doc.get("messages") or []]
        mandatory = (snapshot.get("assessment") or {}).get("mandatory") or {}
        return {"messages": rows, "presets": [r["preset"] for r in rows], "kinds": [r["kind"] for r in rows],
                "texts": [r["text"] for r in rows], "question": (doc.get("question") or {}).get("text"),
                "stops": mandatory.get("stops_done")}

    def act_read(self, args):
        """The radio's messages once it holds `count` of them (default 0: at once), waited
        for up to `timeout` seconds."""
        count, timeout = args.get("count", 0), args.get("timeout", CONFIRM_S)
        if type(count) is not int or count < 0:
            raise StepError(f"read: count is a whole number of messages, not {count!r}")
        if type(timeout) not in (int, float) or not 0 < timeout <= HOLD_MAX_S:
            raise StepError(f"read: timeout is a number above 0 and up to {HOLD_MAX_S}, not {timeout!r}")
        seen = [self.facts()]

        def enough():
            seen[0] = self.facts()
            return len(seen[0].get("messages", ())) >= count
        if count:
            self.until(enough, f"{count} radio messages", timeout=timeout, slow=None)
        if "error" in seen[0]:
            raise StepError(seen[0]["error"])
        return seen[0]

    def act_answer(self, args):
        value, timeout = str(args.get("value") or ""), args.get("timeout", ANSWER_S)
        if not value:
            raise StepError("answer: value is the button's answer, such as yes, changed or RH")
        if type(timeout) not in (int, float) or not 0 < timeout <= HOLD_MAX_S:
            raise StepError(f"answer: timeout is a number above 0 and up to {HOLD_MAX_S}, not {timeout!r}")
        button = self.sel("answer", value=value)
        self.until(self.pg.locator(button).first.is_visible, f"the question with the answer {value}",
                   timeout=timeout, slow=None)
        question = self.text(self.sel("question"))
        self.answered(lambda: self.click(button, f"answer {value}"), "/console/driver-radio/answer", f"answer {value}")
        return {"question": question, "value": value}


@register
class ViewerRole(Surface):
    """A viewer on the public timing page: `read` (cars, league, timeout) returns what the page shows,
    `class_filter` (class) picks a class."""
    kind = "viewer"
    ready = selectors.READY["VIEWER"]
    sources = selectors.SOURCES["VIEWER"]
    selectors = selectors.VIEWER
    MAX_ROWS = 20

    def target(self):
        return "/console/timing?l=" + quote(self.ctx.event_link("timing"), safe="")

    def facts(self):
        rows = self.texts(self.sel("rows"))[:self.MAX_ROWS]
        return {"session": self.text(self.sel("session")),
                "state": self.shown(self.sel("state")), "fastest": self.shown(self.sel("fastest")),
                "rows": rows, "cars": len(rows), "league": self.shown(self.sel("league"))}

    def act_read(self, args):
        """What the page shows once it lists `cars` rows (default 1; 0 reads at once) and, with
        `league`, the league widgets above the timing. `timeout` (seconds, default CONFIRM_S)
        bounds each wait: the public page runs the relay's public delay behind."""
        cars = int(args.get("cars", 1))
        timeout = args.get("timeout", CONFIRM_S)
        if type(timeout) not in (int, float) or not 1 <= timeout <= 120:
            raise StepError(f"read: timeout is 1-120 seconds, not {timeout!r}")
        self.until(lambda: self.count(self.sel("rows")) >= cars, f"{cars} cars in the timing", timeout=timeout,
                   slow=None)
        if args.get("league"):
            self.until(lambda: self.shown(self.sel("league")), "the league widgets above the timing",
                       timeout=timeout, slow=None)
        return self.facts()

    def act_class_filter(self, args):
        """Pick a class in the page's class filter (`class`; "" for All classes)."""
        label = str(args.get("class") or "") or "All classes"
        self.choose(self.sel("class_filter"), "Class", label=label)
        return {"class": label}


@register
class DriverRole(Surface):
    """A driver on the event's invite page in a phone viewport: `register` (entry, name,
    stint when the event registers per stint). The page takes no console identity. The
    code the page shows goes to `ctx.driver_codes` for the drivers' field, never a result."""
    kind = "driver"
    ready = selectors.READY["DRIVER"]
    sources = selectors.SOURCES["DRIVER"]
    selectors = selectors.DRIVER
    masked = ("commands",)
    viewport = {"width": 390, "height": 844}

    def open(self):
        super().open()
        if self.instance:
            raise StepError("a driver is `driver`: the invite page has no console identity to open it as")

    def target(self):
        return "/console/drive?i=" + quote(self.ctx.event_link("invite"), safe="")

    def act_register(self, args):
        entry, name = str(args.get("entry", "")), str(args.get("name", ""))
        if not entry or not name:
            raise StepError("register needs args.entry and args.name")
        try:
            self.until(lambda: self.count(self.sel("entry_option", entry=entry)), f"entry {entry} in the list")
        except StepError:
            why = self.shown(self.sel("error"))
            raise StepError(f"the invite page offers no entry {entry!r}" + (f": {why}" if why else "")) from None
        self.choose(self.sel("entry"), "Entry", value=entry)
        stint = ""
        if self.pg.locator(self.sel("segment")).first.is_visible():
            if not args.get("stint"):
                raise StepError("the event registers per stint: register needs args.stint")
            stint = self._segment(args["stint"])
            self.choose(self.sel("segment"), "Stint or qualifying segment", value=stint)
        elif args.get("stint"):
            raise StepError("the invite page asks for no stint")
        self.fill(self.sel("name"), name, "Your name")
        try:
            resp = self.answered(lambda: self.click(self.sel("register"), "Get my sender command"),
                                 "/console/drive/register", "Get my sender command")
        except StepError as exc:
            try:
                why = self.until(lambda: self.shown(self.sel("error")), "the page's reason", timeout=ERROR_S, slow=None)
            except StepError:
                raise exc from None
            raise StepError(f"{exc}: {why}") from None
        try:
            code = (resp.json() or {}).get("code")
        except Exception:  # noqa: BLE001  an answer without a body is checked below
            code = None
        if not isinstance(code, str) or not code:
            raise StepError("register: the relay issued no sender code")
        self.ctx.secrets.add(code)
        # The commands of an earlier registration stay on screen: wait for this code.
        self.until(lambda: self.shown(self.sel("error")) or code in self.text(self.sel("command")),
                   "the sender command")
        if self.shown(self.sel("error")):
            raise StepError(f"register: {self.shown(self.sel('error'))}")
        self.ctx.driver_codes[(entry, stint)] = code
        return {"entry": entry, "name": name, "stint": stint}

    def _segment(self, stint):
        """The invite's label of `stint` (counted from 1, or a label), as the drivers role keys it."""
        labels = self.texts(self.sel("segments"))
        if type(stint) is int or str(stint).isdigit():
            n = int(stint)
            if not 1 <= n <= len(labels):
                raise StepError(f"the invite page has no stint {n} (it offers {', '.join(labels)})")
            return labels[n - 1]
        if stint not in labels:
            raise StepError(f"the invite page has no stint {stint!r} (it offers {', '.join(labels)})")
        return stint

    def facts(self):
        return {"registered": bool(self.shown(self.sel("command"))), "error": self.shown(self.sel("error"))}
