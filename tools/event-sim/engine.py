"""The step runner: triggers, actions, checks, screenshots and findings.

`Engine(scenario, ctx, probes).run()` runs each step once its `at` trigger fires, one
action at a time, and returns the report data (see report.py). It never spawns anything:
`stack.Stack` builds the context and the probes, tests pass fakes and a fake clock."""
import os
import re
import time
from dataclasses import asdict, dataclass, field

import expect
import hoststate
import redaction
import roles
import roles.builtin
from scenario import TEMPLATE_RE as _TEMPLATE, template_refs

HARD, SOFT = "hard", "soft"
EVENT_LINKS = ("invite", "timing")
LEARN_EVERY_S = 1.0
scrub = redaction.scrub
POLL_S = 0.25
STALL_S = 120.0           # after a failure, a race that moves no lap for this long never will
# A failure whose window the unit spent this share or more waiting on IO or memory gets
# a class: still a hard failure, the report says why. "host starved" needs the host's own
# stall over the same share; memory.max or memory.high events of the unit make it the
# run's own memory instead.
STARVED_SHARE = 0.2
STARVED_MIN_S = 1.0       # a shorter window turns one stalled page-in into a large share
STARVED = "host starved"
AT_CAP = "unit at its memory cap"


@dataclass
class Finding:
    severity: str
    message: str
    step: str = ""
    role: str = ""
    cause: str = ""          # STARVED when the host starved the unit in the failure's window


def classify(h):
    """(class, text) of a failure window's hoststate.delta: STARVED, AT_CAP or ("", "")."""
    seconds = (h or {}).get("seconds")
    if not seconds or seconds < STARVED_MIN_S:
        return "", ""
    io, mem = h.get("unit_io_stall_s") or 0.0, h.get("unit_memory_stall_s") or 0.0
    share = max(io, mem) / seconds
    if share < STARVED_SHARE:
        return "", ""
    waited = f"the unit waited {io:.1f}s on IO and {mem:.1f}s on memory in {seconds:.1f}s ({share:.0%})"
    if (h.get("max") or 0) + (h.get("high") or 0) > 0:
        return AT_CAP, f"{AT_CAP}: {waited}; memory.max {h.get('max')}, memory.high {h.get('high')} events"
    host_io, host_mem = h.get("host_io_stall_s") or 0.0, h.get("host_memory_stall_s") or 0.0
    if max(host_io, host_mem) / seconds < STARVED_SHARE:
        return "", ""
    return STARVED, (f"{STARVED}: {waited}; the host waited {host_io:.1f}s on IO and {host_mem:.1f}s on memory, "
                     f"swap-in {h.get('swap_in_pages')} pages, CPU throttled {h.get('throttled_s')}s")


@dataclass
class Check:
    expr: str
    ok: bool
    soft: bool
    elapsed: float
    detail: str = ""
    usual: float = None    # set on a wait over the tolerance that stayed within the step's usual time


SAVED_RESULT_KEYS = ("id", "role", "do", "status", "started", "duration", "acted", "error", "result")


@dataclass
class StepResult:
    id: str
    role: str
    do: str
    status: str = "pending"          # ok, failed, skipped
    started: float = None            # seconds since the run started
    duration: float = 0.0
    acted: float = None              # when the action returned, before the expects were awaited
    error: str = ""
    checks: list = field(default_factory=list)
    shot: str = ""
    fail_shot: str = ""              # the role's page when the step failed
    result: object = None
    actions: list = field(default_factory=list)    # each page action and shot with its seconds
    host: dict = field(default_factory=dict)       # hoststate.delta over the step
    snapshots: list = field(default_factory=list)  # the state at a failure
    traces: list = field(default_factory=list)     # Playwright trace zips kept of this step
    long_tasks: dict = field(default_factory=dict) # role -> its page's long tasks, for a slow or failed step
    cpu: list = None                               # each process's CPU seconds over a slow or failed step


class RunContext:
    """What roles see of the run. `urls` maps service names (relay, ui, obs, sheet,
    sink) to base URLs; `token(name)` mints a console token for a crew member."""

    def __init__(self, urls=None, token=None, stub=None, obs=None, browser=None, out_dir="",
                 event=None, event_link=None, secrets=(), clock=time.monotonic, kill_relay=None,
                 trace="off", recorder=None, track_trace=None, discord_members=None,
                 discord_guild=None, ctc_login=None, keep_on_machine=False, gt7_port=None,
                 second_producer=None, event_state=None, timing_host=None, ingest=None):
        self.urls = dict(urls or {})
        self._event_state = event_state  # callable -> what the event left in the app home and at the sink
        self.timing_host = timing_host   # the simulated timing host, or None
        self.ingest = ingest             # the simulated streaming platforms, or None
        self.gt7_port = gt7_port         # the relay's own GT7 UDP listener (solo POV), else None
        self.discord_members = dict(discord_members or {})   # stand-in member name -> user id
        self.discord_guild = dict(discord_guild or {})       # the stand-in guild's id, application_id, channels and roles by name
        self.ctc_login = ctc_login                           # (user, password) of CTC's admin pages, or None
        self.keep_on_machine = keep_on_machine               # pages abort every request that leaves the machine
        self.track_trace = track_trace   # the line the relay reads (d/x/z), None: the drivers' synthetic lap
        self.recorder = recorder         # record.Recorder in a record run, else None
        self.trace = trace               # Playwright tracing: "off", "fail" (keep failed steps) or "all"
        self._token = token
        self.stub = stub
        self.obs = obs
        self._browser = browser
        self.out_dir = out_dir
        self.event = dict(event or {})
        self._event_link = event_link
        self._kill_relay = kill_relay
        self._second_producer = second_producer
        self.secrets = set(secrets)      # every credential of the run, for `scrub`
        self.driver_codes = {}           # (entry, stint label or "") -> the code a driver page showed
        self.fields = {}                 # drivers role name -> that role, for who left the box
        self._clock, self._learned_at = clock, None
        self.findings = []

    def learn(self, force=False):
        """Note the event's current invite and timing ids as credentials, whoever read
        them: an `api` answer carries them bare. A renewed link is learned too and the
        old one kept. Read at most once per LEARN_EVERY_S unless `force`."""
        now = self._clock()
        if self._event_link is None or (not force and self._learned_at is not None
                                        and now - self._learned_at < LEARN_EVERY_S):
            return
        self._learned_at = now
        for kind in EVENT_LINKS:
            try:
                link = self._event_link(kind)
            except Exception:
                continue  # no readable link is no credential to hide
            if isinstance(link, str) and link:
                self.secrets.add(link)

    def scrub(self, value):
        """`value` without credentials: the one filter for everything the run writes."""
        self.learn()
        return redaction.scrub(value, self.secrets)

    def url(self, service):
        if service not in self.urls:
            raise roles.StepError(f"unknown service {service!r} (known: {', '.join(sorted(self.urls))})")
        return self.urls[service]

    def token(self, name):
        if self._token is None:
            raise roles.StepError("this run mints no console tokens")
        token = self._token(name)
        self.secrets.add(token)
        return token

    def event_link(self, kind):
        """The id of the event's driver invite ("invite") or public timing link
        ("timing"). It is a credential: never put it into a result or a finding."""
        link = self._event_link(kind) if self._event_link is not None else None
        if not link:
            raise roles.StepError(f"the event has no {kind} link yet (Start event creates it)")
        self.secrets.add(link)
        return link

    def event_state(self):
        """What the event left behind (`stack.Stack.event_state`), or None in a run without an app home."""
        return self._event_state() if self._event_state is not None else None

    def kill_relay(self):
        """Kill the run's relay as a crash would; returns its PID."""
        if self._kill_relay is None:
            raise roles.StepError("this run cannot kill its relay")
        try:
            return self._kill_relay()
        except (RuntimeError, OSError) as exc:
            raise roles.StepError(str(exc)) from None

    def second_producer(self, args):
        """Run `racecast <args>` in producer B's install; returns (exit code, output)."""
        if self._second_producer is None:
            raise roles.StepError("this run has no second producer")
        try:
            return self._second_producer(list(args))
        except (RuntimeError, OSError) as exc:
            raise roles.StepError(str(exc)) from None

    def browser(self):
        """The shared headless browser (`browser.Browser`), or None without Playwright."""
        return self._browser.get() if self._browser is not None else None

    def browser_problem(self):
        if self._browser is None:
            return "this run has no browser"
        return self._browser.problem or "the browser did not start"

    def finding(self, severity, message):
        self.findings.append((severity, message))


def resolve_args(value, results):
    """`value` with every `${step.key.sub}` replaced from earlier step results. A string
    that is exactly one placeholder keeps the value's type."""
    if isinstance(value, dict):
        return {k: resolve_args(v, results) for k, v in value.items()}
    if isinstance(value, list):
        return [resolve_args(v, results) for v in value]
    if not isinstance(value, str):
        return value

    def lookup(path):
        head, *rest = path.split(".")
        if head not in results:
            raise roles.StepError(f"${{{path}}}: no earlier step {head!r} with a result")
        cur = results[head]
        for part in rest:
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
                cur = cur[int(part)]
            else:
                raise roles.StepError(f"${{{path}}}: {part!r} is not in the result of {head!r}")
        return cur

    whole = _TEMPLATE.fullmatch(value)
    if whole:
        return lookup(whole.group(1))
    return _TEMPLATE.sub(lambda m: str(lookup(m.group(1))), value)


class Engine:
    def __init__(self, scenario, ctx, probes, registry=None, clock=time.monotonic,
                 sleep=time.sleep, poll=POLL_S, shots_dir=None, final_checks=(), no_skips=False,
                 traces_dir=None, host=hoststate.sample, processes=hoststate.processes, interrupted=None,
                 on_chapter=None):
        self.scenario = scenario
        self.on_chapter = on_chapter     # called with a step that opens a film chapter, before it runs
        self.stop_before = None          # a chapter's opening step: saved, then the run ends before it
        self.stopped_before = None
        self.ctx = ctx
        self.probes = dict(probes)
        self.registry = registry if registry is not None else roles.default_registry()
        self.clock, self.sleep, self.poll = clock, sleep, poll
        self.interrupted = interrupted or (lambda: None)   # raises once the run must stop
        self.shots_dir = shots_dir
        self.final_checks = list(final_checks)
        self.no_skips = no_skips
        self.traces_dir = traces_dir
        self._host = host
        self._processes = processes
        self.unit_processes = None       # the run's processes and their CPU at the end
        self._step_sample = {}
        self.roles = {}
        self.pages = {}                  # each page role's memory when it closed
        self.findings = []
        self.results = {}
        self.start = None

    # -- helpers ------------------------------------------------------------
    def now(self):
        return self.clock() - self.start

    def _names(self):
        names = dict(self.probes)
        names["page"] = expect.Func(self._page)
        names["result"] = expect.Func(self._result)
        return names

    def _result(self, step_id):
        res = self.results.get(step_id)
        if res is None or res.result is None:
            raise expect.Unresolved(f"step {step_id!r} has no result yet")
        return res.result

    def _page(self, role):
        if role not in self.roles:
            raise expect.Unresolved(f"role {role!r} has not acted yet")
        return self.roles[role].page()

    def _role(self, name):
        if name not in self.roles:
            cls = self.registry[name.split(":", 1)[0]]
            role = cls(self.ctx, name)
            self.roles[name] = role
            role.open()
        return self.roles[name]

    def _take_findings(self, step):
        for severity, message in self.ctx.findings:
            self.findings.append(Finding(severity, message, step.id, step.role))
        self.ctx.findings.clear()

    def wait_for(self, text, timeout):
        """(ok, elapsed, detail): poll `text` until it is true or `timeout` passes."""
        begin = self.clock()
        tree = expect.compile_expr(text)
        detail = ""
        while True:
            try:
                value = expect.raw(expect.evaluate(tree, self._names()))
                if value:
                    return True, self.clock() - begin, ""
                detail = expect.explain(tree, self._names())
            except expect.Unresolved as exc:
                detail = str(exc)
            except Exception as exc:  # a role's page() mid-navigation: not true yet
                detail = f"{type(exc).__name__}: {exc}"
            elapsed = self.clock() - begin
            if elapsed >= timeout:
                return False, elapsed, detail
            self.interrupted()
            self.sleep(min(self.poll, timeout - elapsed))

    # -- triggers -----------------------------------------------------------
    def _check_once(self, text):
        try:
            return bool(expect.raw(expect.evaluate(expect.compile_expr(text), self._names())))
        except Exception:  # unresolved or a page mid-navigation: not fired yet
            return False

    def _trigger_state(self, step, now):
        """("run", ""), ("wait", ""), ("skip", why) or ("fail", why) for a pending step.
        A trigger is armed at its earliest moment (its time, the referenced step's end
        plus the offset, or the run start); `wait` counts from then."""
        end, at = self.scenario.run_seconds, step.at
        refs = template_refs(step.args) | ({at.ref} if at.kind == "after" else set())
        failed = sorted(r for r in refs if r in self.results and self.results[r].status != "ok")
        if failed:
            return "skip", f"skipped: {', '.join(failed)} did not succeed"
        if at.kind == "after" and at.ref not in self.results:
            armed, origin = None, ""
        elif at.kind == "after":
            ref = self.results[at.ref]
            armed, origin = ref.started + ref.duration + at.seconds, f"the end of {at.ref}"
        elif at.kind == "time":
            armed, origin = at.seconds, f"{at.seconds:g}s"
        else:
            armed, origin = 0.0, "the run start"
        if armed is not None and armed > end:
            return "fail", f"trigger at {armed:.1f}s is past the end of the run ({end:g}s)"
        if now >= end:
            return "fail", f"the run ended ({self.scenario.max_minutes} min) before the step ran"
        unfinished = [r for r in refs if r not in self.results]
        if armed is None or now < armed:
            return "wait", ""
        if not unfinished and (at.kind != "race" or self._check_once(at.condition)):
            return "run", ""
        if step.wait is not None and now >= armed + step.wait:
            what = at.condition if at.kind == "race" else f"after {', '.join(sorted(unfinished))}"
            return "fail", f"trigger {what!r} did not fire within {step.wait:g}s of {origin}"
        return "wait", ""

    def _race_position(self):
        out = []
        for text in ("race.lap.leader", "race.state"):
            try:
                out.append(expect.raw(expect.evaluate(expect.compile_expr(text), self._names())))
            except Exception:  # no race probe or no race yet
                out.append(None)
        return tuple(out)

    def _settle_standing_race(self, pending):
        """Skip the race-triggered steps once a step failed and neither a step nor the race
        moved for STALL_S: nothing left can start the race."""
        failed = sorted(r.id for r in self.results.values() if r.status != "ok")
        waiting = {s.id for s in pending}
        if not failed or any(s.at.kind != "race" and not (s.at.kind == "after" and s.at.ref in waiting)
                             for s in pending):
            return []
        why = f"skipped: the race stood still for {STALL_S:g}s after {', '.join(failed)} did not succeed"
        settled = [self._settle(s, "skipped", why) for s in list(pending) if s.at.kind == "race"]
        for s in [s for s in pending if s.at.kind == "race"]:
            pending.remove(s)
        return settled

    def _settle(self, step, status, why):
        res = StepResult(step.id, step.role, step.do, status=status, error=why,
                         started=round(self.now(), 3))
        self.results[step.id] = res
        if status == "failed":
            self.findings.append(Finding(HARD, why, step.id, step.role))
        return res

    def _shoot(self, step, res):
        shot = step.shot
        if not shot:
            return
        role_name = shot.role or step.role
        if self.shots_dir is None:
            self.findings.append(Finding(HARD if self.no_skips else SOFT,
                                         f"shot {shot.name}: no shots directory", step.id, role_name))
            return
        os.makedirs(self.shots_dir, exist_ok=True)
        path = os.path.join(self.shots_dir, shot.name + ".png")
        host, procs = self._sample(), self._unit_processes()
        begin = self.clock()
        rec = {"role": role_name, "kind": "shot", "what": shot.name, "s": None, "ok": False, "depth": 0,
               "budget": roles.builtin.budget_for("shot"), "covered": False}
        res.actions.append(rec)
        try:
            self._role(role_name).shot(path, shot.element)
            res.shot = f"shots/{shot.name}.png"
            rec["ok"] = True
        except Exception as exc:  # ShotUnavailable or a broken page: a screenshot never decides the run
            rec["s"] = round(self.clock() - begin, 3)
            self._shot_load(rec, host, procs)
            why = f"shot {shot.name}: {exc}"
            cause, text = classify(rec["host"])
            # A run that must have its browser (--no-skips) must have its pictures too.
            self.findings.append(Finding(HARD if self.no_skips else SOFT, why + (f" [{text}]" if cause else ""),
                                         step.id, role_name, cause))
            if not isinstance(exc, roles.ShotUnavailable):
                self._snapshot(step, res, role_name, why, f"fail-{step.id}-shot.png")
        if rec["s"] is None:
            rec["s"] = round(self.clock() - begin, 3)
            self._shot_load(rec, host, procs)

    def _shot_load(self, rec, host, procs):
        """What the unit got during the shot itself: a step's figures dilute it."""
        rec["host"] = hoststate.delta(host, self._sample())
        rec["cpu"] = hoststate.cpu_delta(procs, self._unit_processes(), top=8)

    def _sample(self):
        try:
            return self._host() or {}
        except Exception:  # noqa: BLE001  a diagnostic never decides the run
            return {}

    def _unit_processes(self):
        try:
            return self._processes()
        except Exception:  # noqa: BLE001  a diagnostic never decides the run
            return None

    def _snapshot(self, step, res, role_name, why, picture):
        """The state at a failure: the host and the unit, and for a page role its page
        (`PageRole.diagnose`) and a picture of the whole page as `picture`. Never decides the run."""
        host = self._sample()
        snap = {"role": role_name, "why": why, "at": round(self.now(), 3), "host": host,
                "since_step": hoststate.delta(self._step_sample, host), "processes": self._unit_processes(),
                "page": None,
                "picture": "", "picture_s": None, "picture_error": ""}
        res.snapshots.append(snap)
        role = self.roles.get(role_name)
        if not isinstance(role, roles.builtin.PageRole) or role.pg is None:
            return
        try:
            snap["page"] = role.diagnose()
        except Exception as exc:  # noqa: BLE001  a page that broke with the step
            snap["page"] = {"error": f"{type(exc).__name__}: {exc}"}
        if self.shots_dir is None:
            return
        os.makedirs(self.shots_dir, exist_ok=True)
        begin = self.clock()
        try:
            role.shot(os.path.join(self.shots_dir, picture))
            snap["picture"] = f"shots/{picture}"
            res.fail_shot = res.fail_shot or snap["picture"]
        except Exception as exc:  # a page that broke with the step
            snap["picture_error"] = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
            self.findings.append(Finding(SOFT, f"no picture of the failure: {exc}", step.id, role_name))
        snap["picture_s"] = round(self.clock() - begin, 3)

    def _page_roles(self):
        return [(n, r) for n, r in self.roles.items() if isinstance(r, roles.builtin.PageRole)]

    def _trace_begin(self, step):
        for name, role in self._page_roles():
            try:
                role.trace_begin()
            except Exception as exc:  # noqa: BLE001  a trace never decides the run
                self.findings.append(Finding(SOFT, f"trace of {name}: {exc}", step.id, name))

    def _trace_end(self, step, res):
        """End every page's chunk; kept as traces/<step>-<role>.zip for a step that
        failed, left a snapshot or had a slow action (a flake's tail), or for every step
        with trace "all"."""
        keep = self.traces_dir is not None and (self.ctx.trace == "all" or self._noteworthy(res))
        for name, role in self._page_roles():
            file = f"{step.id}-{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}.zip"
            try:
                if role.trace_end(os.path.join(self.traces_dir, file) if keep else None):
                    res.traces.append(f"traces/{file}")
            except Exception as exc:  # noqa: BLE001  a trace never decides the run
                self.findings.append(Finding(SOFT, f"trace of {name}: {exc}", step.id, name))

    @staticmethod
    def _noteworthy(res):
        """A step that failed, left a snapshot or had a slow action: its diagnostics are kept."""
        return res.status == "failed" or bool(res.snapshots) or any(a.get("slow") for a in res.actions)

    def _long_tasks(self, res, seconds):
        """Each open page's long tasks during a step that failed, left a snapshot or was slow."""
        if not self._noteworthy(res):
            return
        for name, role in self._page_roles():
            if role.pg is None:
                continue
            try:
                res.long_tasks[name] = role.long_tasks(seconds)
            except Exception as exc:  # noqa: BLE001  a page that does not answer
                res.long_tasks[name] = [{"error": str(exc).splitlines()[0] if str(exc) else type(exc).__name__}]

    def _take_actions(self, res):
        for name, role in self._page_roles():
            res.actions.extend(dict(a, role=name) for a in role.take_actions())

    def _flag_slow(self, step, res):
        """A soft finding for each action over its budget whose slowness no inner action explains."""
        for a in res.actions:
            if a["budget"] is not None and a["s"] is not None and a["s"] > a["budget"] and not a["covered"]:
                a["slow"] = True
                self.findings.append(Finding(SOFT, f"slow: {a['role']} {a['kind']} {a['what']!r} took "
                                                   f"{a['s']:.1f}s (budget {a['budget']:g}s)", step.id, a["role"]))

    def _checks(self, step, res):
        slow = self.scenario.tolerances.get("state_s", 2.0)
        for soft, exprs in ((False, step.expect), (True, step.soft)):
            for text in exprs:
                left = max(0.0, self.scenario.run_seconds - self.now())
                ok, elapsed, detail = self.wait_for(text, min(step.timeout, left))
                if not ok and left < step.timeout:
                    detail += " (cut at the end of the run)"
                res.checks.append(Check(text, ok, soft, round(elapsed, 3), detail))
                if not ok:
                    sev = SOFT if soft else HARD
                    self.findings.append(Finding(sev, f"expect {text!r} still false after "
                                                 f"{step.timeout:g}s: {detail}", step.id, step.role))
                elif elapsed > slow and elapsed <= (step.usual or 0):
                    res.checks[-1].usual = step.usual
                elif elapsed > slow:
                    limit = f"usually up to {step.usual:g}s" if step.usual else f"more than {slow:g}s"
                    self.findings.append(Finding(SOFT, f"expect {text!r} took {elapsed:.1f}s ({limit})",
                                                 step.id, step.role))

    def run_step(self, step):
        res = StepResult(step.id, step.role, step.do, started=round(self.now(), 3))
        self.results[step.id] = res
        begin = self.clock()
        self._step_sample = self._sample()
        step_procs = self._unit_processes()
        self._trace_begin(step)
        first = len(self.findings)
        try:
            args = resolve_args(step.args, {k: r.result for k, r in self.results.items()
                                            if r.result is not None})
            res.result = self._role(step.role).do(step.do, args)
            res.status = "ok"
        except roles.Unavailable as exc:
            res.status, res.error = "skipped", str(exc)
            self.findings.append(Finding(SOFT, f"skipped: {exc}", step.id, step.role))
        except roles.StepError as exc:
            res.status, res.error = "failed", str(exc)
        except Exception as exc:  # a role bug must not hide the rest of the report
            res.status, res.error = "failed", f"{type(exc).__name__}: {exc}"
        res.acted = round(self.now(), 3)
        if res.status == "failed":
            self.findings.append(Finding(HARD, res.error, step.id, step.role))
        elif res.status == "ok":
            self._checks(step, res)
            if any(not c.ok and not c.soft for c in res.checks):
                res.status = "failed"
        if res.status == "failed":
            # The window up to the failure: what the shot and the snapshot take after it is not its cause.
            cause, text = classify(hoststate.delta(self._step_sample, self._sample()))
            for f in self.findings[first:]:
                if cause and f.severity == HARD and not f.cause:
                    f.message, f.cause = f"{f.message} [{text}]", cause
        self._take_actions(res)
        if res.status != "skipped":
            self._shoot(step, res)
        if res.status == "failed":
            self._snapshot(step, res, step.role, res.error or "a check failed", f"fail-{step.id}.png")
        self._take_findings(step)
        self._flag_slow(step, res)
        self._long_tasks(res, self.clock() - begin)
        if self._noteworthy(res):
            res.cpu = hoststate.cpu_delta(step_procs, self._unit_processes())
        res.host = hoststate.delta(self._step_sample, self._sample())
        if res.host.get("oom_kill"):
            # A killed renderer or service surfaces later as a timeout; name the kill itself.
            self.findings.append(Finding(HARD, f"this run's memory cgroup OOM-killed {res.host['oom_kill']} "
                                               f"process(es) during this step (memory.max reached "
                                               f"{res.host.get('max')} times, peak {res.host.get('memory_peak_mb')} MB)",
                                         step.id, step.role))
        self._trace_end(step, res)
        self.ctx.learn(force=True)      # a link this step created or renewed
        res.duration = round(self.clock() - begin, 3)
        return res

    # -- the run ------------------------------------------------------------
    def saved_results(self):
        """The results so far, as a chapter state keeps them: what triggers, `${...}` and
        `result(...)` read later."""
        return [{k: getattr(r, k) for k in SAVED_RESULT_KEYS} for r in self.results.values()]

    def run(self, resume=None, prepare=None):
        """One executor: each tick runs the first pending step (file order) whose trigger
        fired, settles the ones that can no longer run, and otherwise waits a poll.
        `resume` ({"t", "results"} of a chapter state) continues a saved run: its steps count
        as run and the run's clock goes on from `t`. `prepare()` runs once the clock is set,
        before the first step."""
        self.start = self.clock()
        if resume is not None:
            self.start -= float(resume["t"])
            self.results = {d["id"]: StepResult(**d) for d in resume["results"]}
        if prepare is not None:
            prepare()
        pending, out = [s for s in self.scenario.steps if s.id not in self.results], []
        moved, race = self.now(), self._race_position()
        try:
            while pending:
                self.interrupted()
                now = self.now()            # one moment per tick, so steps on one trigger keep file order
                for step in pending:
                    state, why = self._trigger_state(step, now)
                    if state == "wait":
                        continue
                    pending.remove(step)
                    if state == "run":
                        if step.chapter and self.on_chapter is not None:
                            self.on_chapter(step)
                        if step.id == self.stop_before:
                            self.stopped_before = step.id
                            pending = []
                            break
                        out.append(self.run_step(step))
                    else:
                        out.append(self._settle(step, "skipped" if state == "skip" else "failed", why))
                    moved = self.now()
                    break
                else:
                    position = self._race_position()
                    if position != race:
                        moved, race = self.now(), position
                    elif self.now() - moved >= STALL_S:
                        out.extend(self._settle_standing_race(pending))
                        moved = self.now()
                        continue
                    self.sleep(self.poll)
        finally:
            self.unit_processes = self._unit_processes()
            for name, role in reversed(list(self.roles.items())):
                memory = role.memory()          # catches the browser's errors itself
                if memory is not None:
                    self.pages[name] = memory
                try:
                    for severity, message in role.close() or []:
                        self.findings.append(Finding(severity, message, role=name))
                except Exception as exc:  # close every role
                    self.findings.append(Finding(SOFT, f"close failed: {exc}", role=name))
        for check in self.final_checks:
            for severity, message in check():
                self.findings.append(Finding(severity, message))
        return self.data(out)

    def data(self, steps):
        findings = list(self.findings)
        if self.no_skips:
            findings += [Finding(HARD, f"skipped, and this run allows no skips: {s.error}", s.id, s.role)
                         for s in steps if s.status == "skipped"]
        hard = [f for f in findings if f.severity == HARD]
        failed = [s for s in steps if s.status == "failed"]
        return self.ctx.scrub({
            "scenario": self.scenario.name, "description": self.scenario.description,
            "ok": not hard and not failed, "duration": round(self.now(), 3),
            "steps": [asdict(s) for s in steps], "pages": dict(self.pages),
            "unit_processes": self.unit_processes, "stopped_before": self.stopped_before,
            "findings": [asdict(f) for f in sorted(findings, key=lambda f: f.severity != HARD)]})
