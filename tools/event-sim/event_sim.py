#!/usr/bin/env python3
"""Run an event-simulation scenario and write its report.

    python3 tools/event-sim/event_sim.py --scenario smoke --out DIR

Stands up the simulated Sheet, webhook sink, stream stub and OBS, then the relay and
the Control Center in simulation mode on the demo profile, runs the scenario's steps
and writes DIR/report.html, DIR/report.json, DIR/shots/ and DIR/logs/. Exit code 0:
every hard check passed; 1: a hard failure; 2: the scenario or the stack could not
start. Ctrl+C, SIGTERM or SIGHUP stop the run, tear the stack down, write the report so
far and exit 128 plus the signal number. `--check` only loads and validates the scenario.
`--repeat N` runs it N times, one contained run after the other, and writes
DIR/summary.html and DIR/summary.json over DIR/run-NN/ (tools/CLAUDE.md, hunting a flake). Maintainer tool, not shipped."""
import argparse
import contextlib
import dataclasses
import functools
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for _p in (HERE, os.path.join(HERE, "fakes"), os.path.join(ROOT, "src", "scripts"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import chapters  # noqa: E402
import ctc  # noqa: E402
import e2e_safety  # noqa: E402
import flake  # noqa: E402
import logsetup  # noqa: E402
import record  # noqa: E402
import redaction  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402
import stack  # noqa: E402

SCENARIOS = os.path.join(HERE, "scenarios")
MAX_REPEAT = 50
WORK_NOTE = "work-dir.txt"   # names the run's own work dir while it exists
TRACES = ("off", "fail", "all")
STOP_SIGNALS = ("SIGTERM", "SIGHUP")   # no SIGHUP on Windows


def setup_meta(load, trace, st):
    """The report's run setup: CPU load, tracing and where the drivers' line came from."""
    return {"load": load, "trace": trace, "track_line": st.track_line}


def _repeat_count(text):
    n = int(text)
    if not 1 <= n <= MAX_REPEAT:
        raise argparse.ArgumentTypeError(f"--repeat is 1 to {MAX_REPEAT}")
    return n


def _chapter(text):
    try:
        n = int(text)
    except ValueError:
        n = 0
    if n < 1:
        raise argparse.ArgumentTypeError("a chapter number from 1")
    return n


def _load(text):
    try:
        flake.parse_load(text)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None
    return text


def build_parser():
    ap = argparse.ArgumentParser(description="Run an event-simulation scenario and write its report.")
    ap.add_argument("--scenario", help="a bundled scenario name or a path to a .toml file (required)")
    ap.add_argument("--out", help="report directory (required unless --check)")
    ap.add_argument("--check", action="store_true", help="only load and validate the scenario")
    ap.add_argument("--ctc-checkout", metavar="DIR",
                    help=f"the ctc-manager checkout a [ctc] scenario starts (default: ${ctc.CHECKOUT_ENV})")
    ap.add_argument("--keep-work", action="store_true",
                    help="keep the temporary app home and fake state after the run")
    ap.add_argument("--headed", action="store_true", help="show the browser (local only)")
    ap.add_argument("--no-skips", action="store_true",
                    help="a skipped step is a hard failure (a run that must have its browser)")
    ap.add_argument("--trace", choices=TRACES, default="off",
                    help="Playwright traces: none (default), the failed and slow steps', or every step's")
    ap.add_argument("--repeat", type=_repeat_count, metavar="N",
                    help="run the scenario N times, one contained run after the other, and summarize")
    ap.add_argument("--load", type=_load, metavar="cpu:K",
                    help=f"K busy workers (1-{flake.MAX_LOAD}) inside the run, sharing its CPU quota")
    ap.add_argument("--record", metavar="DIR",
                    help="record every page, the program and timeline.json into DIR (the event video)")
    ap.add_argument("--obs", choices=("sim", "real"), default="sim",
                    help="sim: the simulated OBS (default); real: a separate OBS instance that records "
                         "the program into DIR (needs --record)")
    ap.add_argument("--from-chapter", type=_chapter, metavar="N",
                    help="record from chapter N on, from the state an earlier record run saved into the "
                         "--record DIR; the film keeps the chapters before N")
    ap.add_argument("--to-chapter", type=_chapter, metavar="M",
                    help="end the record run after chapter M, once chapter M+1's state is saved; the film "
                         "ends there until a run --from-chapter M+1 records on")
    ap.add_argument("--restore-obs", action="store_true",
                    help="macOS: restore the OBS configuration from the backup a killed --obs real run left")
    return ap


Stopped = e2e_safety.Stopped


def _watch_stop_pipe(fd, active):
    """SIGTERM to this process once `fd` (the contained run's stop pipe) reaches EOF."""
    try:
        while os.read(fd, 1024):
            pass
    except OSError:
        pass  # a broken pipe is an EOF too
    if active.is_set():
        os.kill(os.getpid(), signal.SIGTERM)


class Stopper:
    """The run's stop signal. Outside `deferred()` the first one raises Stopped at once; inside,
    the handler only records it (raising inside a sync Playwright call kills its dispatcher)
    and `check()` raises it from the run's own code. Later signals are ignored: they must not
    cut the teardown short."""

    def __init__(self):
        self.signum, self.polling = None, False

    def handle(self, signum, _frame):
        if self.signum is not None:
            return
        self.signum = signum
        if not self.polling:
            raise Stopped(signum)

    def check(self):
        if self.signum is not None:
            raise Stopped(self.signum)

    @contextlib.contextmanager
    def deferred(self):
        self.polling = True
        try:
            yield
        finally:
            self.polling = False


@contextlib.contextmanager
def stop_signals(stop_fd=None):
    """While the block runs, SIGTERM, SIGHUP (unless nohup ignored it) and SIGINT, even one a
    background start ignored, go to the yielded Stopper. EOF on `stop_fd` counts as a SIGTERM.
    The handlers before are restored at the end."""
    stopper = Stopper()
    if threading.current_thread() is not threading.main_thread():
        yield stopper
        return
    old, active = {}, threading.Event()
    for name in (*STOP_SIGNALS, "SIGINT"):
        num = getattr(signal, name, None)
        if num is not None and (name != "SIGHUP" or signal.getsignal(num) is not signal.SIG_IGN):
            old[num] = signal.signal(num, stopper.handle)
    active.set()
    if stop_fd is not None:
        threading.Thread(target=_watch_stop_pipe, args=(stop_fd, active), daemon=True, name="stop-pipe").start()
    try:
        yield stopper
    finally:
        active.clear()
        for num, handler in old.items():
            signal.signal(num, handler)


@contextlib.contextmanager
def owned_work(out, keep=False):
    """The run's own work dir: named in OUT/work-dir.txt while it exists, so a run that
    was killed is cleaned up by that path and never by a pattern (another run may be
    using its own). TMPDIR points into it, so the browser's temporary files go with it.
    Removed at the end unless `keep`. An OUT that already names a work dir is refused:
    that one belongs to an earlier run, which the caller removes by its path."""
    os.makedirs(out, exist_ok=True)
    note = os.path.join(out, WORK_NOTE)
    try:
        with open(note, encoding="utf-8") as fh:
            raise RuntimeError(f"{note} names {fh.read().strip()}, the work dir of an earlier run in this "
                               "out dir: remove that path and the note, or use a fresh --out")
    except FileNotFoundError:
        pass  # no earlier run left its work dir here
    before = os.environ.get("TMPDIR")
    work = tempfile.mkdtemp(prefix="racecast-sim-")
    try:
        with open(note, "w", encoding="utf-8") as fh:
            fh.write(work + "\n")
        tmp = os.path.join(work, "tmp")
        os.makedirs(tmp)
        os.environ["TMPDIR"] = tmp
        yield work
    finally:
        if before is None:
            os.environ.pop("TMPDIR", None)
        else:
            os.environ["TMPDIR"] = before
        if keep:
            print(f"event-sim: work dir kept at {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)
            with contextlib.suppress(FileNotFoundError):
                os.remove(note)


def run(scn, out, keep_work=False, headed=False, no_skips=False, trace="off", load=None, record_dir=None,
        obs="sim", ctc_checkout=None, from_chapter=None, to_chapter=None):
    stop_fd = 0 if os.environ.get(e2e_safety.STOP_PIPE_ENV) == "1" else None
    with stop_signals(stop_fd) as stopper, owned_work(out, keep=keep_work) as work:
        return _run(scn, out, work, no_skips=no_skips, headed=headed, trace=trace, load=load,
                    record_dir=record_dir, obs=obs, stopper=stopper, ctc_checkout=ctc_checkout,
                    from_chapter=from_chapter, to_chapter=to_chapter)


def _unchanged(value):
    return value


def _say(text, err=False):
    """Print `text`; a console that is gone (a hung-up terminal) must not change the outcome."""
    try:
        print(text, file=sys.stderr if err else sys.stdout, flush=True)
    except OSError:
        pass  # nobody is left to read it


def _stop_name(exc):
    return str(exc) if isinstance(exc, Stopped) else "SIGINT"


def _bare_data(scn):
    """The report data of a run whose engine never ran."""
    return {"scenario": scn.name, "description": scn.description, "ok": False, "duration": 0.0, "steps": [],
            "pages": {}, "findings": []}


def _interrupted(data, exc, dog):
    """`data` with why the run was interrupted as its first hard finding. -> (data, the stop to
    raise once the report is written, or None for the record watchdog's own interrupt)."""
    data["ok"] = False
    if dog is not None and dog.reason:
        reason, stop = dog.reason, None
    else:
        reason, stop = f"the run was stopped by {_stop_name(exc)}", exc
    data["findings"].insert(0, {"severity": "hard", "role": "", "step": "", "message": reason})
    return data, stop


def write_timeline(rec, eng, scrub, resumed=None):
    """DIR/timeline.json of a record run whose engine started; its path, or None. A run that
    `resumed` a chapter state ({"t", "results", "chapter"}) keeps the earlier timeline up to its
    seam and leaves that one beside it as timeline-before-chapter-NN.json."""
    if rec is None or eng is None or eng.start is None:
        return None
    if resumed is None:
        steps = [dataclasses.asdict(r) for r in eng.results.values()]
        return rec.write(scrub(rec.timeline(eng.scenario, steps, eng.start)))
    kept = {d["id"] for d in resumed["results"]}
    steps = [dataclasses.asdict(r) for r in eng.results.values() if r.id not in kept]
    new = rec.timeline(eng.scenario, steps, eng.start)
    path = os.path.join(rec.dir, record.TIMELINE)
    with open(path, encoding="utf-8") as fh:
        old = json.load(fh)
    shutil.copyfile(path, os.path.join(rec.dir, f"timeline-before-chapter-{resumed['chapter']:02d}.json"))
    return rec.write(scrub(chapters.merge_timeline(old, new, float(resumed["t"]), kept)))


def chapter_opener(scn, number):
    """The id of the step that opens chapter `number`, or None past the last chapter."""
    return next((sid for n, sid, _ in chapters.chapters(scn) if n == number), None)


def load_chapter(scn, record_dir, number):
    """(folder, state) of chapter `number` saved in `record_dir` for this scenario. StateError
    when there is none, it was saved for another scenario, or a step from the chapter on needs
    a role whose state it could not keep."""
    found = {n: sid for n, sid, _ in chapters.chapters(scn)}
    if number not in found:
        raise chapters.StateError(f"{scn.name} has {len(found)} chapters, no chapter {number}")
    folder = chapters.state_dir(record_dir, number)
    doc = chapters.read_state(folder)
    if doc.get("scenario") != scn.name or doc.get("step") != found[number]:
        raise chapters.StateError(f"the state in {folder} belongs to another scenario or chapter")
    timeline = os.path.join(record_dir, record.TIMELINE)
    try:
        with open(timeline, encoding="utf-8") as fh:
            filmed = {s.get("id") for s in json.load(fh).get("steps") or []}
    except (OSError, ValueError, AttributeError):
        raise chapters.StateError(f"{record_dir} has no timeline of the run that saved the state") from None
    ran = {d["id"] for d in doc["results"]}
    missing = [s.id for s in scn.steps if s.id in ran and s.id not in filmed]
    if missing:
        first = chapters.chapter_holding(scn, missing[0])
        raise chapters.StateError(f"the timeline in {record_dir} lacks steps this state ran ({', '.join(missing)}): "
                                  f"record chapter {first} first")
    later = {s.role for s in scn.steps if s.id not in ran}
    blocked = sorted(f"{n} ({r['unsaveable']})" for n, r in doc["roles"].items() if n in later and "unsaveable" in r)
    if blocked:
        raise chapters.StateError(f"chapter {number} needs roles the state could not keep: {', '.join(blocked)}")
    return folder, doc


def chapter_saver(scn, record_dir, st, ctx, skip=None, clock=time.time):
    """The engine's on_chapter hook of a record run, as save(engine, step): before each
    chapter's first step, the run's state into DIR/states/NN. A state that cannot be written
    is a soft finding."""
    def save(eng, step):
        number = chapters.chapter_of(scn, step.id)
        if number is None or number == skip:
            return
        folder = chapters.state_dir(record_dir, number)
        tmp = folder + ".tmp"
        shutil.rmtree(tmp, ignore_errors=True)
        try:
            chapters.private_dir(tmp)
            stack_state = st.save_state(tmp)      # first: the drivers are kept after the relay, never behind it
            doc = {"scenario": scn.name, "chapter": number, "step": step.id, "t": round(eng.now(), 3),
                   "wall": clock(), "results": eng.saved_results(), "roles": role_states(eng),
                   "driver_codes": [[k[0], k[1], code] for k, code in ctx.driver_codes.items()],
                   **stack_state}
            chapters.write_state(tmp, doc)
            shutil.rmtree(folder, ignore_errors=True)
            os.replace(tmp, folder)
        except Exception as exc:  # noqa: BLE001  a state never decides the run
            shutil.rmtree(tmp, ignore_errors=True)
            ctx.finding("soft", f"chapter {number} state not saved: {type(exc).__name__}: {exc}")
    return save


def role_states(eng):
    """{role: {"state": saved} or {"unsaveable": why}} of every role the run opened."""
    out = {}
    for name, role in eng.roles.items():
        try:
            out[name] = {"state": role.saved()}
        except roles.NotSaveable as exc:
            out[name] = {"unsaveable": str(exc)}
    return out


def restore_roles(eng, ctx, doc):
    """Open the roles a chapter state kept, take back their states and reopen their pages."""
    ctx.driver_codes.update({(e, s): code for e, s, code in doc.get("driver_codes", [])})
    for name, saved in doc["roles"].items():
        if saved.get("state") is None:
            continue
        eng._role(name).restore(saved["state"])
    for name, role in list(eng.roles.items()):
        reopen = getattr(role, "reopen_page", None)
        if reopen is None:
            continue
        try:
            reopen()
        except roles.StepError as exc:   # the relay was down at the seam: the page shows that, as it did
            ctx.finding("soft", f"{name} reopened on an error: {exc}")


def start_ctc(scn, checkout, instance=ctc.CtcInstance):
    """The CTC prelude of a [ctc] scenario: (instance, session), or (None, None) without one.
    A prelude that fails raises CtcError."""
    if not scn.ctc:
        return None, None
    inst = instance(checkout, catalog=scn.ctc["catalog"])
    try:
        return inst, inst.prelude()
    except ctc.CtcError:
        raise
    except Exception as exc:   # noqa: BLE001  any prelude failure ends the run with a CTC error
        raise ctc.CtcError(f"{type(exc).__name__}: {exc}") from exc


def _run(scn, out, work, headed=False, no_skips=False, trace="off", load=None, record_dir=None, obs="sim",
         stopper=None, ctc_checkout=None, from_chapter=None, to_chapter=None):
    import browser
    import engine
    import report
    try:
        ctc_inst, ctc_session = start_ctc(scn, ctc_checkout)
    except (ctc.CtcError, OSError, subprocess.SubprocessError) as exc:
        _say(f"event-sim: CTC did not start: {exc}", err=True)
        return 2
    try:
        restore = load_chapter(scn, record_dir, from_chapter) if from_chapter else None
    except chapters.StateError as exc:
        _say(f"event-sim: {exc}", err=True)
        return 2
    resumed = dict(t=restore[1]["t"], results=restore[1]["results"], chapter=from_chapter) if restore else None
    rec = record.Recorder(record_dir) if record_dir else None
    dog = record.Watchdog(record.LIMITS.memory).start() if rec and not record.in_unit() else None
    st = stack.Stack(scn, work, record=rec is not None, obs=obs, record_dir=record_dir,
                     evidence_dir=os.path.join(out, "logs"), ctc=ctc_session, restore=restore)
    eng = None
    br = browser.Browser(headless=not headed)
    busy = flake.Load(flake.parse_load(load)[1]) if load else None
    data = None
    stopped = None
    ctx = None
    try:
        try:
            st.start()
            if obs == "real":
                at = st.obs.start_record()
                rec.program_started(None, size=dict(zip(("width", "height"), stack.obs_real.CANVAS, strict=True)),
                                    at=at)
        except Exception as exc:
            _say(f"event-sim: the stack did not start: {exc}", err=True)
            return 2
        _say(f"event-sim: track line: {st.track_line}")
        if busy:
            busy.start(work, stack.lifetime(scn))
        ctx = engine.RunContext(urls=st.urls, token=st.token, stub=st.stub, obs=st.obs,
                                browser=br, out_dir=out, event=scn.event, event_link=st.event_link,
                                secrets=st.run_secrets(), kill_relay=st.kill_relay, trace=trace, recorder=rec,
                                event_state=st.event_state, timing_host=st.timing_host, ingest=st.ingest,
                                second_producer=st.run_second if scn.event.get("second_producer") else None,
                                track_trace=st.track_trace, gt7_port=st.gt7_port,
                                discord_members=ctc_session.members if ctc_session else None,
                                discord_guild=ctc_session.guild if ctc_session else None,
                                ctc_login=("admin", ctc_session.password) if ctc_session else None,
                                keep_on_machine=ctc_session is not None)
        track = stack.event_track(scn.event)
        missing_line = stack.drive.line_finding(st.track_line, *track) if track else None
        if missing_line:
            ctx.finding("soft", missing_line)
        eng = engine.Engine(scn, ctx, st.probes(), registry=roles.default_registry(),
                            shots_dir=os.path.join(out, "shots"), final_checks=[st.log_checks],
                            no_skips=no_skips, traces_dir=os.path.join(out, "traces"),
                            interrupted=stopper.check if stopper else None)
        if rec is not None:
            save = chapter_saver(scn, record_dir, st, ctx, skip=from_chapter)
            eng.on_chapter = functools.partial(save, eng)
            eng.stop_before = chapter_opener(scn, to_chapter + 1) if to_chapter else None
        try:
            with stopper.deferred() if stopper else contextlib.nullcontext():
                if restore is None:
                    data = eng.run()
                else:
                    data = eng.run(resume=resumed, prepare=functools.partial(restore_roles, eng, ctx, restore[1]))
            if stopper:
                stopper.check()     # a stop after the engine's last look
            if data.get("stopped_before"):
                _say(f"event-sim: stopped after chapter {to_chapter}; record on with --from-chapter {to_chapter + 1}")
        except KeyboardInterrupt as exc:
            data, stopped = _interrupted(eng.data(list(eng.results.values())), exc, dog)
        except Exception:
            data = eng.data([r for r in eng.results.values()])
            data["ok"] = False
            data["findings"].insert(0, {"severity": "hard", "role": "", "step": "",
                                        "message": ctx.scrub("engine error: " + traceback.format_exc(limit=3))})
    except KeyboardInterrupt as exc:     # before the engine ran: while the stack started
        data, stopped = _interrupted(_bare_data(scn), exc, dog)
    finally:
        # A stop signal now waits until the teardown and the report are done, OBS's quit included.
        with record.deferred_signals() as held:
            if dog is not None:
                dog.disarm()
            br.close()          # closing the contexts finishes the page videos
            problems = []
            if obs == "real" and getattr(st.obs, "recording", False):
                try:
                    rec.program_file(st.obs.stop_record())
                except Exception as exc:  # noqa: BLE001  OBS still quits with the stack
                    problems.append(f"OBS recording stop: {type(exc).__name__}: {exc}")
            try:
                write_timeline(rec, eng, ctx.scrub if eng is not None else _unchanged, resumed=resumed)
            except Exception as exc:  # noqa: BLE001  the stack still stops and the report is still written
                problems.append(f"timeline: {type(exc).__name__}: {exc}")
            try:
                problems += busy.stop() if busy else []
            except Exception as exc:  # noqa: BLE001  the stack still stops and the report is still written
                problems.append(f"load workers: {type(exc).__name__}: {exc}")
            problems += st.stop(logs_to=os.path.join(out, "logs"))
            if ctc_inst is not None:
                try:
                    ctc_inst.stop()
                except (ctc.CtcError, OSError, subprocess.SubprocessError) as exc:
                    problems.append(f"CTC stop: {exc}")
            if held and stopped is None and data is not None:
                data["ok"] = False
                data["findings"].insert(0, {"severity": "hard", "role": "", "step": "", "message":
                                            f"the run was stopped by {signal.Signals(held[0]).name} during its teardown"})
            if data is not None:
                scrub = ctx.scrub if ctx is not None else redaction.scrub
                data["setup"] = setup_meta(load, trace, st)
                for p in problems:
                    data["findings"].append({"severity": "soft", "role": "", "step": "", "message": scrub(p)})
                report.write(out, data)
            for p in problems:
                if "--restore-obs" in p:
                    _say(f"event-sim: {p}", err=True)
            if dog is not None:
                dog.stop()
    hard = [f for f in data["findings"] if f["severity"] == "hard"]
    soft = [f for f in data["findings"] if f["severity"] == "soft"]
    for s in data["steps"]:
        _say(f"  {s['status']:<8} {s['id']:<24} {s['role']}.{s['do']}" + (f"  {s['error']}" if s["error"] else ""))
    for f in hard:
        _say(f"  HARD  {f.get('step') or f.get('role') or 'run'}: {f['message']}")
    skipped = sum(1 for s in data["steps"] if s["status"] == "skipped")
    _say(f"event-sim: {scn.name} {'PASS' if data['ok'] else 'FAIL'}: {len(data['steps'])} steps "
          f"({skipped} skipped), {len(hard)} hard, {len(soft)} soft findings; "
          f"report {os.path.join(out, 'report.html')}")
    if stopped is not None:
        raise stopped
    return 0 if data["ok"] else 1


def _run_argv(scn, out, args):
    """The argv of one contained run."""
    return (["--scenario", scn.path, "--out", out] + ["--keep-work"] * args.keep_work
            + ["--headed"] * args.headed + ["--no-skips"] * args.no_skips + ["--trace", args.trace]
            + (["--load", args.load] if args.load else [])
            + (["--record", os.path.abspath(args.record)] if args.record else []) + ["--obs", args.obs]
            + (["--ctc-checkout", os.path.abspath(args.ctc_checkout)] if args.ctc_checkout else [])
            + (["--from-chapter", str(args.from_chapter)] if args.from_chapter else [])
            + (["--to-chapter", str(args.to_chapter)] if args.to_chapter else []))


def check_ctc_members(scn, checkout):
    """With a checkout known, refuse a Discord member its stand-in guild does not have."""
    if scn.ctc and checkout:
        scenario.check_members(scn, roles.default_registry(), ctc.guild_members(checkout))


def ctc_checkout(flag, env):
    """The ctc-manager checkout: the flag, else the environment variable; never the scenario file."""
    return flag or env.get(ctc.CHECKOUT_ENV) or None


def _sha():
    try:
        return subprocess.run(["git", "-C", ROOT, "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              errors="replace", timeout=10).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def repeat(scn, out, args, enter=e2e_safety.enter, wait=flake.wait_for_unit):
    """Run the scenario `args.repeat` times into out/run-NN, each in its own contained
    run after the one before, then write the summary. A run that wrote no report
    counts as not run. 0 when every run passed; 2 when OUT already holds a run-NN, whose
    report would pass for this set's."""
    taken = [d for d in (f"run-{i:02d}" for i in range(1, args.repeat + 1)) if os.path.exists(os.path.join(out, d))]
    if taken:
        print(f"event-sim: {out} already holds {', '.join(taken)}; use a fresh --out", file=sys.stderr)
        return 2
    runs, stop = [], None
    try:
        _repeat_runs(scn, out, args, enter, wait, runs)
    except KeyboardInterrupt as exc:     # the finished runs still get their summary
        stop = exc
    summary = flake.summarize(runs)
    meta = {"scenario": scn.name, "runs": args.repeat, "load": args.load, "trace": args.trace,
            "no_skips": args.no_skips, "sha": _sha(), "stopped": _stop_name(stop) if stop else None}
    path = flake.write(out, summary, meta)
    _say(f"event-sim: {scn.name} x{args.repeat}: {summary['counts']}; summary {path}")
    for sid, d in summary["steps"].items():
        if d["failed"]:
            _say(f"  {sid}: failed {d['failed']}x")
    if stop is not None:
        raise stop
    return 0 if summary["counts"]["pass"] == args.repeat else 1


def _limits(scn, args):
    """The `limits` argument of the run's containment unit: none for the default limits."""
    limits = record.LIMITS if getattr(args, "record", None) else stack.unit_limits(scn)
    return {"limits": limits} if limits else {}


def _repeat_runs(scn, out, args, enter, wait, runs):
    """The runs of `repeat`, each appended to `runs` as it ends."""
    for i in range(1, args.repeat + 1):
        run_out = os.path.join(out, f"run-{i:02d}")
        if not wait():
            print(f"event-sim: run {i}: the E2E unit stayed busy", file=sys.stderr)
            runs.append({"run": i, "code": None, "report": None})
            continue
        argv = _run_argv(scn, run_out, args)
        try:
            code = enter(__file__, argv, seconds=stack.lifetime(scn), long=True, stop_pipe=True, **_limits(scn, args))
        except RuntimeError as exc:      # the admission refused it, e.g. host memory pressure
            print(f"event-sim: run {i}: not started: {exc}", file=sys.stderr)
            runs.append({"run": i, "code": None, "report": None})
            continue
        if code is None:
            code = run(scn, run_out, keep_work=args.keep_work, headed=args.headed, no_skips=args.no_skips,
                       trace=args.trace, load=args.load)
        try:
            with open(os.path.join(run_out, "report.json"), encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            data = None
        runs.append({"run": i, "code": code, "report": data})
        _say(f"event-sim: run {i}/{args.repeat}: "
             f"{'no report' if data is None else ('PASS' if data.get('ok') and code == 0 else 'FAIL')} (exit {code})")


def main(argv=None):
    logsetup.harden_stdio()
    args = build_parser().parse_args(argv)
    if args.restore_obs:
        import obs_real
        code, text = obs_real.restore_obs()
        print(f"event-sim: {text}", file=sys.stderr if code else sys.stdout)
        return code
    if not args.scenario:
        print("event-sim: --scenario is required", file=sys.stderr)
        return 2
    try:
        scn = scenario.load(scenario.find(args.scenario, SCENARIOS), roles.default_registry())
    except (scenario.ScenarioError, OSError, ValueError) as exc:
        print(f"event-sim: {exc}", file=sys.stderr)
        return 2
    if scn.ctc and args.trace != "off":
        print("event-sim: a CTC run takes no --trace: Playwright traces record the admin's Basic login",
              file=sys.stderr)
        return 2
    if scn.ctc:
        args.ctc_checkout = ctc_checkout(args.ctc_checkout, os.environ)
        try:
            check_ctc_members(scn, args.ctc_checkout)
        except (scenario.ScenarioError, OSError, ValueError, KeyError) as exc:
            print(f"event-sim: {exc}", file=sys.stderr)
            return 2
    if args.check:
        print(f"event-sim: {scn.name} is valid ({len(scn.steps)} steps)")
        return 0
    if scn.ctc and not args.ctc_checkout:
        print(f"event-sim: no ctc-manager checkout (--ctc-checkout or ${ctc.CHECKOUT_ENV})", file=sys.stderr)
        return 2
    if not args.out:
        print("event-sim: --out DIR is required", file=sys.stderr)
        return 2
    out = os.path.abspath(args.out)
    if args.obs == "real" and not args.record:
        print("event-sim: --obs real records the program into the --record DIR", file=sys.stderr)
        return 2
    if args.record and scn.event.get("second_producer"):
        print("event-sim: a scenario with a second producer takes no --record: its second relay and OBS "
              "are in no film", file=sys.stderr)
        return 2
    if args.repeat and args.record:
        print("event-sim: --record makes one recording, not --repeat runs", file=sys.stderr)
        return 2
    if args.from_chapter and not args.record:
        print("event-sim: --from-chapter records into the --record DIR that holds the chapter states",
              file=sys.stderr)
        return 2
    if args.to_chapter and not args.record:
        print("event-sim: --to-chapter ends a record run; it needs --record DIR", file=sys.stderr)
        return 2
    count = len(chapters.chapters(scn))
    for flag, n in (("--from-chapter", args.from_chapter), ("--to-chapter", args.to_chapter)):
        if n and n > count:
            print(f"event-sim: {flag} {n}: {scn.name} has {count} chapters", file=sys.stderr)
            return 2
    if args.from_chapter and args.to_chapter and args.to_chapter < args.from_chapter:
        print(f"event-sim: --to-chapter {args.to_chapter} ends before --from-chapter {args.from_chapter}",
              file=sys.stderr)
        return 2
    if args.from_chapter and scn.ctc:
        print("event-sim: a CTC run cannot resume a chapter: CTC keeps its state in its own instance",
              file=sys.stderr)
        return 2
    try:
        return _start(scn, out, args)
    except KeyboardInterrupt as exc:
        _say(f"event-sim: stopped by {_stop_name(exc)}", err=True)
        return 128 + getattr(exc, "signum", signal.SIGINT)


def absolute_replay(env):
    """Make a relative RACECAST_SIM_GT7_REPLAY absolute, from the directory the run started in."""
    path = env.get("RACECAST_SIM_GT7_REPLAY")
    if path and path.strip():
        env["RACECAST_SIM_GT7_REPLAY"] = os.path.abspath(path)


def _start(scn, out, args):
    # The contained runs start in tools/, so they get absolute paths.
    absolute_replay(os.environ)
    if args.repeat:
        return repeat(scn, out, args)
    if args.record:
        problem = record.admission()
        if problem:
            print(f"event-sim: not started: {problem}", file=sys.stderr)
            return 2
    try:
        contained = e2e_safety.enter(__file__, _run_argv(scn, out, args), seconds=stack.lifetime(scn), long=True,
                                     stop_pipe=True, **_limits(scn, args))
    except RuntimeError as exc:          # no containment, or the host under memory pressure
        print(f"event-sim: not started: {exc}", file=sys.stderr)
        return 2
    if contained is not None:
        return contained
    try:
        return run(scn, out, keep_work=args.keep_work, headed=args.headed, no_skips=args.no_skips,
                   trace=args.trace, load=args.load,
                   record_dir=os.path.abspath(args.record) if args.record else None, obs=args.obs,
                   ctc_checkout=args.ctc_checkout, from_chapter=args.from_chapter, to_chapter=args.to_chapter)
    except RuntimeError as exc:          # the out dir names an earlier run's work dir
        print(f"event-sim: not started: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
