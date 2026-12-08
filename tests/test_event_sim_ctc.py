#!/usr/bin/env python3
"""The CTC simulation instance as the event simulation's league service: the port check, the
prelude's order, its secrets, the roster from `[ctc] teams` and the checkout's source. Nothing
is started: `run`, the port lookup and the browser are fakes.
Run: python3 tests/test_event_sim_ctc.py"""
import base64
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(SIM, "fakes"), os.path.join(ROOT, "src", "scripts")):
    sys.path.insert(0, _p)
import ctc  # noqa: E402
import engine  # noqa: E402
import event_sim  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402
import stack  # noqa: E402

PASSWORD = "pw-" + "x" * 30
KEY = "rc_" + "k" * 40
TEAMS = [{"name": "Test Alpha", "short": "ALF", "drivers": [f"Test_Alpha_{n}" for n in range(1, 7)]},
         {"name": "Test Bravo", "short": "BRV", "drivers": [f"Test_Bravo_{n}" for n in range(1, 7)]}]
STEP = {"role": "api", "do": "get", "args": {"service": "relay", "path": "/status"}}


class _Run:
    """subprocess.run stand-in: records argv, answers `password` and `docker ps`."""

    def __init__(self, project="ctc-sim", docker_host="unix:///var/run/docker.sock"):
        self.argv = []
        self.project = project
        self.docker_host = docker_host

    def __call__(self, argv, **kw):
        self.argv.append(list(argv))
        out = ""
        if argv[-1] == "password":
            out = PASSWORD + "\n"
        elif argv[:2] == ["docker", "ps"]:
            out = self.project + "\n" if self.project else ""
        elif argv[:3] == ["docker", "context", "inspect"]:
            out = self.docker_host + "\n"
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")


class _Browser:
    def __init__(self):
        self.calls = []

    def __call__(self, url, password, catalog):
        self.calls.append((url, password, catalog))
        return KEY


def _checkout():
    d = tempfile.mkdtemp(prefix="event-sim-ctc-checkout-")
    os.makedirs(os.path.join(d, "sim"))
    open(os.path.join(d, "sim", "ctc-sim.sh"), "w").close()
    os.makedirs(os.path.join(d, "sim", "discord_standin"))
    with open(os.path.join(d, "sim", "discord_standin", "guild.json"), "w", encoding="utf-8") as fh:
        fh.write('{"id": "1", "application_id": "99", "members": [{"id": "100", "username": "admin"}]}')
    return d


def _instance(run=None, holders=None, catalog=None, environ=None):
    holders = holders or {}
    return ctc.CtcInstance(_checkout(), run=run or _Run(), ports=lambda port: holders.get(port, []),
                           browser_factory=_Browser(), catalog=catalog or __file__, environ=environ or {})


def _load(data):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(data)
        return scenario.load(path, roles.default_registry())


def _ctc_toml(extra_event=""):
    teams = "\n".join(f'[[ctc.teams]]\nname = "{t["name"]}"\nshort = "{t["short"]}"\n'
                      f'drivers = {t["drivers"]!r}'.replace("'", '"') for t in TEAMS)
    return (f'[event]\n{extra_event}\n[ctc]\n{teams}\n'
            '[[step]]\nrole = "api"\ndo = "get"\nargs = { service = "relay", path = "/status" }\n')


def t_league_only_belongs_to_a_caption_that_places_a_league_view():
    step = '[[step]]\nrole = "{role}"\ndo = "{do}"\nargs = {args}\ncaption = "After the race"\nleague_only = true\n'
    ctc_step = step.format(role="ctc_admin", do="results", args='{ match = "m" }')
    assert _load(_ctc_toml() + ctc_step).steps[-1].league_only is True, "a caption on CTC's admin may start it"
    try:
        _load(_ctc_toml() + step.format(role="director", do="view", args='{ area = "race" }'))
        raise AssertionError("a league_only caption on the Director Panel must be refused")
    except scenario.ScenarioError as exc:
        assert "league_only needs a caption on CTC's admin or a Discord view" in str(exc), exc


def t_a_team_brand_is_keyed_as_the_relay_keys_it():
    import importlib.util
    spec = importlib.util.spec_from_file_location("feeds", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
    feeds = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(feeds)
    for brand in ("Audi", " Aston  Martin ", "Alfa.", "../brands/audi", "Mercedes-AMG"):
        stem = os.path.splitext(os.path.basename(stack.brand_logo(brand)))[0]
        assert stem == feeds.asset_key(brand), f"{brand!r}: the sim checks {stem!r}, the relay shows {feeds.asset_key(brand)!r}"
    assert os.path.dirname(stack.brand_logo("../brands/audi")) == os.path.join(ROOT, "src", "assets", "brands")


def t_a_team_steps_colours_and_logo_are_checked_when_the_scenario_loads():
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, "alpha.png"), "wb") as fh:
            fh.write(b"png")
        top = _ctc_toml().replace('short = "ALF"', 'short = "ALF"\ncolor = "#c8102e"')

        def load(args):
            path = os.path.join(d, "s.toml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(top + f'[[step]]\nrole = "ctc_admin"\ndo = "team"\nargs = {{ season = "S", name = "Test Alpha", '
                               f'short = "ALF", drivers = ["Test_Alpha_1"], {args} }}\n')
            return scenario.load(path, roles.default_registry())

        assert load('colors = { primary = "#c8102e" }, logo = "alpha.png"').steps[-1].args["logo"] == \
            os.path.join(d, "alpha.png"), "matching colours and a logo beside the scenario load"
        for args, needle in (('colors = { primary = "red" }', "colors maps primary"),
                             ('colors = { primary = "#1c69d4" }', "the colour of ALF in [ctc] teams"),
                             ('logo = "missing.png"', "no file")):
            try:
                load(args)
                raise AssertionError(f"{args} must be refused at load")
            except scenario.ScenarioError as exc:
                assert needle in str(exc), (args, str(exc))


def t_a_prelude_that_breaks_after_the_check_stops_the_instance_and_reports_a_ctc_error():
    class KeyErrorBrowser:
        def __call__(self, url, password, catalog):
            raise KeyError("application_id")
    run = _Run()
    inst = ctc.CtcInstance(_checkout(), run=run, ports=lambda port: [], browser_factory=KeyErrorBrowser(),
                           catalog=__file__, environ={})
    scn = type("S", (), {"ctc": {"catalog": __file__}})()
    try:
        event_sim.start_ctc(scn, inst.checkout, instance=lambda checkout, catalog: inst)
        raise AssertionError("a broken prelude must raise")
    except ctc.CtcError as exc:
        assert "KeyError" in str(exc) and "application_id" in str(exc), str(exc)
    assert [a[-1] for a in run.argv if a[0].endswith("ctc-sim.sh")][-1] == "down", "the half-started instance is stopped"


def t_a_refused_docker_endpoint_runs_no_ctc_sim_command_at_all():
    run = _Run(docker_host="tcp://10.0.0.5:2376")
    inst = ctc.CtcInstance(_checkout(), run=run, ports=lambda port: [], browser_factory=_Browser(),
                           catalog=__file__, environ={})
    scn = type("S", (), {"ctc": {"catalog": __file__}})()
    try:
        event_sim.start_ctc(scn, inst.checkout, instance=lambda checkout, catalog: inst)
        raise AssertionError("a remote Docker must be refused")
    except ctc.CtcError:
        pass
    assert not [a for a in run.argv if a[0].endswith("ctc-sim.sh")], f"no down against a remote Docker: {run.argv}"


def t_the_admin_pages_browser_keeps_every_request_on_the_machine():
    routes, aborted, continued = [], [], []

    class Stop(Exception):
        pass

    class Context:
        def route(self, pattern, handler):
            routes.append((pattern, handler))

        def new_page(self):
            raise Stop

    class Browser:
        def new_context(self, **_kw):
            return Context()

        def close(self):
            pass

    class Pw:
        chromium = type("C", (), {"launch": staticmethod(lambda **_kw: Browser())})()

    class Route:
        def __init__(self, url):
            self.request = type("R", (), {"url": url})()

        def abort(self):
            aborted.append(self.request.url)

        def continue_(self):
            continued.append(self.request.url)
    sync_api = types.ModuleType("playwright.sync_api")
    sync_api.sync_playwright = lambda: contextlib.nullcontext(Pw())
    fakes = {"playwright": types.ModuleType("playwright"), "playwright.sync_api": sync_api}
    real = {name: sys.modules.get(name) for name in fakes}
    sys.modules.update(fakes)
    try:
        ctc.admin_pages(ctc.URL, PASSWORD, __file__)
        raise AssertionError("the fake page stops the flow")
    except Stop:
        pass
    finally:
        for name, module in real.items():
            if module is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
    assert [p for p, _h in routes] == [roles.builtin.OFFSITE], f"the context routes every offsite request: {routes}"
    handler = routes[0][1]
    for url in ("https://fonts.googleapis.com/css", "http://127.0.0.1:9096/admin"):
        handler(Route(url))
    assert aborted == ["https://fonts.googleapis.com/css"] and continued == ["http://127.0.0.1:9096/admin"], \
        (aborted, continued)


def t_a_foreign_holder_of_9096_is_refused_before_any_reset():
    run = _Run(project="")
    inst = _instance(run=run, holders={9096: [4242]})
    try:
        inst.check()
        raise AssertionError("a foreign holder must be refused")
    except ctc.CtcError as exc:
        assert "4242" in str(exc) and "9096" in str(exc), exc
    assert not any(a[-1] == "reset" for a in run.argv), run.argv


def t_a_docker_that_is_not_on_this_machine_is_refused_before_any_reset():
    for run, environ, host in ((_Run(docker_host="tcp://10.0.0.5:2376"), {}, "tcp://10.0.0.5:2376"),
                               (_Run(), {"DOCKER_HOST": "ssh://box"}, "ssh://box")):
        try:
            _instance(run=run, environ=environ).prelude()
            raise AssertionError(f"{host} must be refused")
        except ctc.CtcError as exc:
            assert host in str(exc) and "this machine" in str(exc), str(exc)
        assert not any(a[-1] == "reset" for a in run.argv), run.argv
    _instance(environ={"DOCKER_HOST": "unix:///run/user/501/docker.sock"}).check()


def t_the_ctc_sim_project_may_hold_its_own_ports():
    _instance(holders={9096: [11], 8790: [12]}).check()


def t_the_prelude_runs_reset_up_password_in_order_and_keeps_the_password_off_argv():
    run = _Run()
    inst = _instance(run=run)
    session = inst.prelude()
    script = [a for a in run.argv if a[0].endswith("ctc-sim.sh")]
    assert [a[-1] for a in script] == ["reset", "up", "password"], script
    assert not any(PASSWORD in " ".join(a) for a in run.argv), "the password never reaches an argv"
    assert (session.url, session.discord, session.password, session.key, session.members) == (
        "http://127.0.0.1:9096", "http://127.0.0.1:8790", PASSWORD, KEY, {"admin": "100"}), session
    assert inst._browser.calls == [("http://127.0.0.1:9096", PASSWORD, __file__)]


class _Seeding(_Run):
    """Writes the catalog seed when `seed-catalog` runs, unless `writes` is False."""

    def __init__(self, writes=True):
        super().__init__()
        self.writes, self.calls = writes, []

    def __call__(self, argv, **kw):
        if argv[-1] == "seed-catalog":
            self.calls.append(kw)
            if self.writes:
                with open(os.path.join(kw["env"]["CTC_SIM_HOME"], "catalog-seed.zip"), "wb") as fh:
                    fh.write(b"zip")
        return super().__call__(argv, **kw)


def t_a_missing_catalog_seed_is_built_before_the_reset():
    run = _Seeding()
    catalog = os.path.join(tempfile.mkdtemp(prefix="event-sim-ctc-home-"), "catalog-seed.zip")
    inst = _instance(run=run, catalog=catalog)
    inst.prelude()
    script = [a[-1] for a in run.argv if a[0].endswith("ctc-sim.sh")]
    assert script == ["seed-catalog", "reset", "up", "password"], script
    assert run.calls[0]["timeout"] >= ctc.SEED_TIMEOUT_S, run.calls[0]["timeout"]
    assert run.calls[0]["stdin"] is subprocess.DEVNULL, "an older interactive seed-catalog ends instead of waiting"
    assert inst._browser.calls[0][2] == catalog, "the new seed is restored"


def t_a_seed_run_that_writes_no_seed_stops_before_the_reset():
    run = _Seeding(writes=False)
    inst = _instance(run=run, catalog=os.path.join(tempfile.mkdtemp(), "catalog-seed.zip"))
    try:
        inst.prelude()
        raise AssertionError("no catalog, no run")
    except ctc.CtcError as exc:
        assert "seed-catalog" in str(exc), exc
    assert not any(a[-1] == "reset" for a in run.argv), run.argv


def t_a_missing_seed_under_another_name_is_not_built():
    run = _Seeding()
    inst = _instance(run=run, catalog="/no/such/other.zip")
    try:
        inst.prelude()
        raise AssertionError("no catalog, no run")
    except ctc.CtcError as exc:
        assert "other.zip" in str(exc), exc
    assert not run.calls and not any(a[-1] == "reset" for a in run.argv), run.argv


def t_the_key_and_password_are_run_secrets():
    session = ctc.CtcSession("http://127.0.0.1:9096", "http://127.0.0.1:8790", PASSWORD, KEY)
    env = stack.ctc_env(session)
    assert env["RACECAST_SIM_LEAGUE_SERVICE_URL"] == "http://127.0.0.1:9096/racecast", env
    assert env["RACECAST_SIM_LEAGUE_SERVICE_KEY"] == KEY and env["RACECAST_SIMULATION"] == "1"
    st = stack.Stack(_load(_ctc_toml()), tempfile.mkdtemp(prefix="event-sim-ctc-"), ctc=session)
    ctx = engine.RunContext(secrets=st.run_secrets())
    basic = base64.b64encode(f"admin:{PASSWORD}".encode()).decode()
    scrubbed = ctx.scrub(f"x {KEY} {PASSWORD} Authorization: Basic {basic}")
    assert KEY not in scrubbed and PASSWORD not in scrubbed and basic not in scrubbed, scrubbed


def t_a_ctc_scenario_derives_its_roster_from_the_teams_table():
    scn = _load(_ctc_toml())
    entries = scn.event["entries"]
    assert len(entries) == 12, entries
    assert entries[0] == {"entry": "ALF 1", "driver": "Test_Alpha_1"}, entries[0]
    assert entries[11] == {"entry": "BRV 6", "driver": "Test_Bravo_6"}, entries[11]
    assert scn.ctc["teams"][1]["short"] == "BRV"
    assert stack.event_roster(scn.event) == [e["entry"] for e in entries]


def t_every_driver_of_a_ctc_team_carries_the_team_colour_and_brand_in_the_sheet():
    looks = _ctc_toml().replace('short = "ALF"', 'short = "ALF"\ncolor = "#c8102e"\nbrand = "Audi"') \
        .replace('short = "BRV"', 'short = "BRV"\ncolor = "#1c69d4"\nbrand = "Audi"')
    scn = _load(looks)
    roster = scenario._relay().parse_config_roster(scenario._csv(stack.sheet_tabs(scn)["Configuration"]))
    for short, colour in (("ALF", "#c8102e"), ("BRV", "#1c69d4")):
        mine = {e: i for e, i in roster.items() if e.startswith(short + " ")}
        assert len(mine) == 6 and {i["bgColor"].lower() for i in mine.values()} == {colour}, \
            f"all six {short} drivers share the team colour on the map and the timing: {mine}"
        assert {i["brandKey"] for i in mine.values()} == {"audi"}, f"{short} drives the team's brand: {mine}"
    for bad, needle in (('color = "red"', "color"), ('brand = "Nobody"', "brand")):
        try:
            _load(_ctc_toml().replace('short = "ALF"', 'short = "ALF"\n' + bad))
            raise AssertionError(needle)
        except scenario.ScenarioError as exc:
            assert needle in str(exc), (needle, str(exc))


def t_the_matchday_drives_its_track_at_the_length_of_the_hosts_line():
    import tomllib
    with open(os.path.join(SIM, "ctc", "matchday.toml"), "rb") as fh:
        ctc_event = tomllib.load(fh)["event"]
    with open(os.path.join(SIM, "scenarios", "full.toml"), "rb") as fh:
        full_event = tomllib.load(fh)["event"]
    assert ctc_event["track"] == full_event["track"], "the CTC match and racecast's film share Suzuka"
    assert ctc_event["track_length_m"] == full_event["track_length_m"], \
        "the match drives Suzuka's own line, so the track map shows Suzuka instead of a simulated lap"


def t_cars_beside_ctc_is_refused_at_load():
    try:
        _load(_ctc_toml("cars = 4"))
        raise AssertionError("cars beside [ctc] must be refused")
    except scenario.ScenarioError as exc:
        assert "cars" in str(exc), exc


def t_the_teams_table_is_checked_at_load():
    one = _ctc_toml().split("[[ctc.teams]]")
    for broken, needle in ((one[0] + "[[ctc.teams]]" + one[1], "two teams"),
                           (_ctc_toml().replace('"Test_Alpha_6"]', '"Test_Alpha_6", "Test_Bravo_1"]'), "twice"),
                           (_ctc_toml().replace('short = "BRV"', 'short = "BRV"\ncolour = "red"'), "colour")):
        try:
            _load(broken)
            raise AssertionError(needle)
        except scenario.ScenarioError as exc:
            assert needle in str(exc), (needle, str(exc))


def t_the_matchday_scenario_loads_and_every_party_step_is_chained():
    path = os.path.join(os.path.dirname(ctc.__file__), "ctc", "matchday.toml")
    loaded = scenario.load(path, roles.default_registry())
    assert loaded.max_minutes == 110, loaded.max_minutes
    unchained = [s.id for s in loaded.steps[1:] if s.at.kind not in ("after", "race")]
    assert not unchained, f"every step waits for the one before it or for the race: {unchained}"
    chapters = [s.chapter for s in loaded.steps if s.chapter]
    assert chapters[0] == "Before race day", chapters


def t_every_chain_check_of_the_spec_is_in_the_scenario():
    path = os.path.join(os.path.dirname(ctc.__file__), "ctc", "matchday.toml")
    steps = {s.id: s for s in scenario.load(path, roles.default_registry()).steps}
    for name in ("check_pick", "check_lineups", "check_score", "check_final", "check_case1", "check_machine"):
        assert name in steps, f"the scenario lacks the chain check {name}"
        assert steps[name].expect, f"{name} checks nothing"


def t_a_ctc_run_refuses_playwright_traces_that_would_carry_the_admin_login():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_ctc_toml())
        for trace in ("fail", "all"):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = event_sim.main(["--scenario", path, "--trace", trace, "--out", os.path.join(d, "out")])
            assert code == 2 and "--trace" in err.getvalue(), \
                f"a CTC run with --trace {trace} is refused before anything starts: {code} {err.getvalue()!r}"


def t_the_checkout_comes_from_the_flag_or_env_only():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(_ctc_toml())
        old = os.environ.pop(ctc.CHECKOUT_ENV, None)
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert event_sim.main(["--scenario", path, "--check"]) == 0
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                assert event_sim.main(["--scenario", path, "--out", os.path.join(d, "out")]) == 2
            assert "no ctc-manager checkout" in err.getvalue(), err.getvalue()
            assert event_sim.ctc_checkout(None, {ctc.CHECKOUT_ENV: "/x/ctc-manager"}) == "/x/ctc-manager"
            assert event_sim.ctc_checkout("/flag", {ctc.CHECKOUT_ENV: "/env"}) == "/flag"
        finally:
            if old is not None:
                os.environ[ctc.CHECKOUT_ENV] = old


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
