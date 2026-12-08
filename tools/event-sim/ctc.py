"""The CTC Manager simulation instance as the run's league service.

`CtcInstance` drives ctc-manager's `sim/ctc-sim.sh`: it resets and starts Compose project
`ctc-sim` (CTC on 127.0.0.1:9096, its Discord stand-in on 127.0.0.1:8790), restores the GT7
catalog seed through `/admin/backup` and issues a racecast key on `/admin/racecast`. Both
pages are driven by a short headless Chromium of its own, so the prelude is never recorded.
The admin password is read from the script's stdout and never reaches an argv or a log."""
import dataclasses
import json
import os
import subprocess
from urllib.parse import urlsplit

import ports

CHECKOUT_ENV = "RACECAST_SIM_CTC_CHECKOUT"
PROJECT = "ctc-sim"
URL = "http://127.0.0.1:9096"
DISCORD = "http://127.0.0.1:8790"
PORTS = (9096, 8790)
LOCAL_DOCKER = ("unix://", "npipe://")
DEFAULT_CATALOG = "~/.ctc-sim/catalog-seed.zip"
KEY_LABEL = "Test-Profile Simulation"
UP_TIMEOUT_S = 900          # the first `up` builds the image
SEED_TIMEOUT_S = 3600       # seed-catalog builds the image and imports every GT7 car and track
SEED_NAME = "catalog-seed.zip"
PAGE_TIMEOUT_MS = 120000    # a catalog restore copies every car and track image


class CtcError(RuntimeError):
    pass


@dataclasses.dataclass(frozen=True)
class CtcSession:
    url: str
    discord: str
    password: str = dataclasses.field(repr=False)
    key: str = dataclasses.field(repr=False)
    members: dict = dataclasses.field(default_factory=dict)   # stand-in member name -> user id
    guild: dict = dataclasses.field(default_factory=dict)     # guild_ids() of the stand-in's guild


def _guild(checkout):
    with open(os.path.join(checkout, "sim", "discord_standin", "guild.json"), encoding="utf-8") as fh:
        return json.load(fh)


def guild_ids(checkout):
    """The stand-in guild's id, application_id, and its channels and roles {name: id}."""
    guild = _guild(checkout)
    return {"id": guild["id"], "application_id": guild["application_id"],
            "channels": {c["name"]: c["id"] for c in guild.get("channels", [])},
            "roles": {r["name"]: r["id"] for r in guild.get("roles", [])}}


def guild_members(checkout):
    """{username: id} of the people in the checkout's stand-in guild; the bot is none of them."""
    return {m["username"]: m["id"] for m in _guild(checkout).get("members", []) if not m.get("bot")}


def admin_pages(url, password, catalog, headless=True):
    """Restore `catalog` through /admin/backup, then issue a racecast key; returns the key.
    Every request that leaves the machine is aborted and fails the prelude."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise CtcError("Playwright is not installed (see tools/CLAUDE.md, e2e visual run)") from None
    from roles.builtin import LOOPBACK, OFFSITE
    blocked = set()

    def keep_on_machine(route):
        host = urlsplit(route.request.url).hostname
        if host is None or host in LOOPBACK:
            route.continue_()
            return
        blocked.add(host)
        route.abort()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=headless)
        try:
            context = browser.new_context(http_credentials={"username": "admin", "password": password})
            context.route(OFFSITE, keep_on_machine)
            page = context.new_page()
            page.set_default_timeout(PAGE_TIMEOUT_MS)
            page.goto(url + "/admin/backup")
            page.set_input_files("#backupZip", catalog)
            page.get_by_role("button", name="Import Backup").click()
            page.get_by_role("button", name="Proceed to Confirm").click()
            page.check("#acknowledged")
            page.once("dialog", lambda dialog: dialog.accept())   # "Replace all operational data?"
            with page.expect_navigation():
                page.get_by_role("button", name="Execute Import").click()
            if "Import completed." not in page.inner_text("body"):
                raise CtcError("the catalog restore did not complete: " + _flash(page))
            page.goto(url + "/admin/racecast")
            page.fill("#racecast-label", KEY_LABEL)
            page.get_by_role("button", name="Issue key").click()
            key = page.input_value("#racecast-issued-key")
            if not key:
                raise CtcError("CTC showed no racecast key: " + _flash(page))
            if blocked:
                raise CtcError(f"CTC's admin pages tried to reach {', '.join(sorted(blocked))}, blocked")
            return key
        finally:
            browser.close()


def _flash(page):
    texts = page.locator(".alert, .field-error").all_inner_texts()
    return " / ".join(t.strip() for t in texts if t.strip())[:300] or "no message on the page"


class CtcInstance:
    def __init__(self, checkout, run=subprocess.run, ports=ports.pids_on_port, browser_factory=admin_pages,
                 catalog=DEFAULT_CATALOG, environ=os.environ):
        self.checkout = os.path.abspath(checkout)
        self.script = os.path.join(self.checkout, "sim", "ctc-sim.sh")
        self.catalog = os.path.expanduser(catalog)
        self._run, self._ports, self._browser = run, ports, browser_factory
        self._environ = environ

    def _sh(self, command, timeout=120, env=None):
        done = self._run([self.script, command], capture_output=True, text=True, errors="replace",
                         timeout=timeout, cwd=self.checkout, env=env, stdin=subprocess.DEVNULL)
        if done.returncode != 0:
            raise CtcError(f"ctc-sim.sh {command} failed ({done.returncode}): {(done.stderr or '').strip()[-300:]}")
        return done.stdout or ""

    def _project(self, port):
        try:
            done = self._run(["docker", "ps", "--filter", f"publish={port}", "--format",
                              '{{.Label "com.docker.compose.project"}}'],
                             capture_output=True, text=True, errors="replace", timeout=30)
        except (OSError, subprocess.SubprocessError):
            return ""
        return (done.stdout or "").strip().splitlines()[0] if (done.stdout or "").strip() else ""

    def _docker_host(self):
        if self._environ.get("DOCKER_HOST"):
            return self._environ["DOCKER_HOST"]
        try:
            done = self._run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
                             capture_output=True, text=True, errors="replace", timeout=30)
        except (OSError, subprocess.SubprocessError) as exc:
            raise CtcError(f"the Docker endpoint is unknown: {exc}") from None
        return (done.stdout or "").strip()

    def check(self):
        """Refuse a Docker endpoint that is not on this machine, and 9096 or 8790 held by
        anything but Compose project ctc-sim."""
        host = self._docker_host()
        if not host.startswith(LOCAL_DOCKER):
            raise CtcError(f"Docker points to {host or 'nothing'}, not to this machine; "
                           "the simulation runs only on a local Docker socket")
        for port in PORTS:
            holders = self._ports(port)
            if not holders:
                continue
            project = self._project(port)
            if project != PROJECT:
                raise CtcError(f"port {port} is held by PID(s) {', '.join(map(str, holders))}"
                               f" ({'Compose project ' + project if project else 'not Compose project ' + PROJECT});"
                               " the simulation never starts next to it")

    def prelude(self):
        if not os.path.isfile(self.script):
            raise CtcError(f"no sim/ctc-sim.sh in {self.checkout}")
        members, guild = guild_members(self.checkout), guild_ids(self.checkout)
        self.check()
        try:
            if not os.path.isfile(self.catalog):
                self._seed()
            self._sh("reset")
            self._sh("up", timeout=UP_TIMEOUT_S)
            password = self._sh("password").strip()
            if not password:
                raise CtcError("ctc-sim.sh password printed nothing")
            key = self._browser(URL, password, self.catalog)
        except Exception as exc:   # noqa: BLE001  a half-started instance is stopped whatever broke
            problem = str(exc) if isinstance(exc, CtcError) else f"{type(exc).__name__}: {exc}"
            try:
                self.stop()
            except (CtcError, OSError, subprocess.SubprocessError) as stop_exc:
                problem += f"; stopping it failed too: {stop_exc}"
            raise CtcError(problem) from exc
        return CtcSession(URL, DISCORD, password, key, members, guild)

    def _seed(self):
        """Build the missing catalog seed with `ctc-sim.sh seed-catalog`, which writes
        catalog-seed.zip into CTC_SIM_HOME."""
        if os.path.basename(self.catalog) != SEED_NAME:
            raise CtcError(f"no catalog seed at {self.catalog}; only {SEED_NAME} is built by sim/ctc-sim.sh seed-catalog")
        os.makedirs(os.path.dirname(self.catalog), exist_ok=True)
        self._sh("seed-catalog", timeout=SEED_TIMEOUT_S,
                 env=dict(os.environ, CTC_SIM_HOME=os.path.dirname(self.catalog)))
        if not os.path.isfile(self.catalog):
            raise CtcError(f"sim/ctc-sim.sh seed-catalog wrote no seed at {self.catalog}")

    def stop(self):
        """Stop the instance and keep its data for a look after the run."""
        self._sh("down")
