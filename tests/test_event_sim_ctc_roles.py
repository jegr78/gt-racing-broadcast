#!/usr/bin/env python3
"""The roles that act on the CTC simulation instance: the Discord view role on a fake page with
the stand-in's test ids, its load checks, and the stand-in selectors against the ctc-manager
checkout's view when RACECAST_SIM_CTC_CHECKOUT names one.
Run: python3 tests/test_event_sim_ctc_roles.py"""
import contextlib
import datetime
import io
import json
import os
import re
import sys
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_event_sim_roles as fake  # noqa: E402  the fake page, context and browser
import ctc  # noqa: E402
import engine  # noqa: E402
import event_sim  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402

roles.default_registry()
ctc_admin, ctc_selectors, discord_view = roles.ctc_admin, roles.ctc_selectors, roles.discord_view
fake.Locator.last = property(lambda self: self)
MEMBERS = {"admin": "900000000000000100", "alpha-manager": "900000000000000110"}
SEL = ctc_selectors.STANDIN
INTERACT = "/sim/view/interact"


class Page(fake.Page):
    """A fake page that also answers the role's read script with `rows`."""

    def __init__(self, clock):
        super().__init__(clock)
        self.rows, self.read_args, self.settled, self.settle_args = [], [], True, []

    def evaluate(self, script, arg=None):
        if script == discord_view.SETTLED_SCRIPT:
            self.settle_args.append(arg)
            return self.settled
        if script == discord_view.THREAD_SCRIPT:
            self.thread_args = getattr(self, "thread_args", []) + [arg]
            return getattr(self, "thread", None)
        if script == discord_view.READ_SCRIPT:
            self.read_args.append(arg)
            return self.rows(self) if callable(self.rows) else self.rows
        return super().evaluate(script, arg)


def make(member="alpha-manager", members=MEMBERS):
    clock = fake.Clock()
    page = Page(clock)
    page.add(SEL["ready"])
    ctx = engine.RunContext(urls={"discord": fake.BASE}, browser=fake.Browser(page), discord_members=members)
    role = discord_view.DiscordViewRole(ctx, "discord:" + member)
    role.clock = clock
    role.open()
    return role, page, ctx


def on_channel(page, name):
    title = page.add(SEL["channel_title"], text="")
    page.add(SEL["channel"].format(name=name), on_click=lambda: setattr(title, "text", name))


def row(content="", author="CTC Manager", marker="", embeds=(), attachments=()):
    return {"author": author, "content": content, "marker": marker, "embeds": list(embeds),
            "attachments": list(attachments)}


def raises(fn, needle):
    try:
        fn()
    except roles.StepError as exc:
        assert needle in str(exc), (needle, str(exc))
        return str(exc)
    raise AssertionError(f"expected a step error with {needle!r}")


def t_each_member_gets_its_own_context_and_id():
    clock = fake.Clock()
    page = Page(clock)
    page.add(SEL["ready"])
    on_channel(page, "announcements")
    browser = fake.Browser(page)
    ctx = engine.RunContext(urls={"discord": fake.BASE}, browser=browser, discord_members=MEMBERS)
    for name in ("admin", "alpha-manager"):
        role = discord_view.DiscordViewRole(ctx, "discord:" + name)
        role.clock = clock
        role.open()
        role.do("channel", {"name": "announcements"})
    assert len(browser.contexts) == 2, "one browser context per member"
    assert page.gotos == [fake.BASE + "/view?as=900000000000000100",
                          fake.BASE + "/view?as=900000000000000110"], page.gotos
    role = discord_view.DiscordViewRole(ctx, "discord:nobody")
    role.open()
    raises(lambda: role.do("channel", {"name": "announcements"}), "nobody")


def t_a_command_types_its_text_and_options_and_returns_the_reply():
    role, page, _ = make()
    box = page.add(SEL["command_input"])
    box.on_change = lambda: page.respond(INTERACT, 200, {"type": "deferred"})
    out = role.do("command", {"text": "/stats driver", "options": {"name": "Test Alpha 1"}})
    assert box.value == "/stats driver 'name:Test Alpha 1'", box.value
    assert out == {"reply": "deferred"}, out


def t_a_deferred_reply_waits_until_the_view_shows_the_answer():
    role, page, _ = make()
    page.add(SEL["button"].format(label="Review lineup"),
             on_click=lambda: page.respond(INTERACT, 200, {"type": "deferred"}))
    page.settled = False
    page.after(2.0, lambda: setattr(page, "settled", True))
    begin = page.clock.t
    assert role.do("press", {"button": "Review lineup"}) == {"reply": "deferred"}
    assert page.clock.t - begin >= 2.0, "the next step must not act on the components the answer replaces"
    assert page.settle_args[-1] == {"message": SEL["message"], "title": SEL["channel_title"], "placeholder": discord_view.THINKING}, page.settle_args
    page.settled = False
    raises(lambda: role.do("press", {"button": "Review lineup"}), "the answer")


def t_read_waits_until_the_view_shows_the_standins_messages():
    role, page, _ = make()
    on_channel(page, "team-alpha")
    page.rows = [row("old")]
    page.settled = False

    def arrive():
        page.rows = [row("old"), row("", attachments=["provisional-race-1.png"])]
        page.settled = True
    page.after(3.0, arrive)
    out = role.do("read", {"channel": "team-alpha", "last": 1})
    assert out["attachments"] == ["provisional-race-1.png"], "read waits for the view's next refresh, it never reads a stale page"


def t_a_failed_interaction_fails_the_step():
    role, page, _ = make()
    box = page.add(SEL["command_input"])
    box.on_change = lambda: page.respond(INTERACT, 200, {"type": "failed"})
    raises(lambda: role.do("command", {"text": "/stats"}), "This interaction failed")
    box.on_change = lambda: page.respond(INTERACT, 400, {"message": "Unknown command /nope"})
    raises(lambda: role.do("command", {"text": "/nope"}), "Unknown command /nope")


def t_press_choose_and_modal_act_on_the_latest_message_and_the_dialog():
    role, page, _ = make()
    answer = lambda: page.respond(INTERACT, 200, {"type": "modal"})  # noqa: E731
    page.add(SEL["component"].format(prefix="picks:edit"), on_click=answer)
    assert role.do("press", {"button": "picks:edit"}) == {"reply": "modal"}
    page.add(SEL["button"].format(label="Submit pick"), on_click=answer)
    assert role.do("press", {"button": "Submit pick"}) == {"reply": "modal"}, "a label works as well"
    pick = page.add(SEL["select"].format(prefix="picks:track"), options=["Spa"], on_change=answer)
    role.do("choose", {"select": "picks:track", "values": ["Spa"]})
    assert pick.value == "Spa"
    page.add(SEL["modal"])
    page.add(SEL["modal_label"].format(label="Time"), attrs={"for": "field-time"})
    field = page.add(SEL["modal_field"].format(id="field-time"), attrs={"data-field-type": "text"})
    page.add(SEL["modal_submit"], on_click=lambda: page.respond(INTERACT, 200, {"type": "private"}))
    assert role.do("modal", {"fields": {"Time": "20:30"}}) == {"reply": "private"}
    assert field.value == "20:30"
    raises(lambda: role.do("modal", {"fields": {"Missing": "x"}}), "Missing")


def t_a_modal_list_selects_every_option_of_a_multi_select():
    role, page, _ = make()
    page.add(SEL["modal"])
    page.add(SEL["modal_label"].format(label="Available dry tyres"), attrs={"for": "field-available"})
    tyres = page.add(SEL["modal_field"].format(id="field-available"), options=["RS", "RM", "RH"],
                     attrs={"data-field-type": "select"})
    page.add(SEL["modal_submit"], on_click=lambda: page.respond(INTERACT, 200, {"type": "private"}))
    assert role.do("modal", {"fields": {"Available dry tyres": ["RS", "RM"]}}) == {"reply": "private"}
    assert tyres.value == ["RS", "RM"], tyres.value
    raises(lambda: role.do("modal", {"fields": {"Available dry tyres": ["RS", 2]}}), "Available dry tyres")


def t_a_modal_select_takes_option_labels_like_choose():
    role, page, _ = make()
    page.add(SEL["modal"])
    page.add(SEL["modal_label"].format(label="Involved drivers"), attrs={"for": "field-drivers"})
    drivers = page.add(SEL["modal_field"].format(id="field-drivers"), attrs={"data-field-type": "select"},
                       options=[("6f1c", "Test_Alpha_3 · ALF"), ("8a2d", "Test_Bravo_2 · BRV")])
    page.add(SEL["modal_submit"], on_click=lambda: page.respond(INTERACT, 200, {"type": "private"}))
    role.do("modal", {"fields": {"Involved drivers": ["Test_Alpha_3 · ALF", "Test_Bravo_2 · BRV"]}})
    assert drivers.value == ["6f1c", "8a2d"], drivers.value


def t_read_returns_embeds_and_marks_ephemeral_replies():
    role, page, _ = make()
    on_channel(page, "team-alpha")
    page.rows = [row("old"), row("  Hello \n world ", author="alpha-manager"),
                 row("", marker="Only you can see this",
                     embeds=[{"title": "Test_Alpha_1", "fields": [["Races", "4"], ["Wins", "1"]]}],
                     attachments=["card.png"])]
    out = role.do("read", {"channel": "team-alpha", "last": 2})
    assert out == {"messages": [
        {"author": "alpha-manager", "content": "Hello world", "embeds": [], "attachments": [], "ephemeral": False},
        {"author": "CTC Manager", "content": "", "ephemeral": True, "attachments": ["card.png"],
         "embeds": [{"title": "Test_Alpha_1", "description": "", "fields": [{"name": "Races", "value": "4"},
                                                          {"name": "Wins", "value": "1"}]}]}],
                   "attachments": ["card.png"]}, out
    arg = page.read_args[-1]
    assert arg["message"] == SEL["message"] and arg["embed"] == SEL["embed"], \
        "the script reads the stand-in's own test ids"


def t_wait_finds_a_private_reply_and_stops_on_a_failed_interaction():
    role, page, _ = make()
    on_channel(page, "team-alpha")
    page.rows = []
    page.after(3.0, lambda: setattr(page, "rows", [row("Driver stats", marker="Only you can see this")]))
    out = role.do("wait", {"channel": "team-alpha", "contains": "stats", "ephemeral": True, "timeout": 30})
    assert out["message"]["content"] == "Driver stats" and out["message"]["ephemeral"], out
    page.rows = [row("Driver stats", marker="Only you can see this")]
    raises(lambda: role.do("wait", {"channel": "team-alpha", "contains": "stats", "ephemeral": False,
                                    "timeout": 5}), "not shown within")
    page.rows = []
    page.after(1.0, lambda: setattr(page, "rows", [row("This interaction failed", marker="Only you can see this")]))
    raises(lambda: role.do("wait", {"channel": "team-alpha", "contains": "stats", "timeout": 30}),
           "This interaction failed")


def t_wait_opens_the_thread_whose_messages_hold_the_text():
    role, page, _ = make("admin")
    name = "Incident INC-7Q2M · MD1 ALF vs BRV"
    title = page.add(SEL["channel_title"], text="")
    page.add(SEL["channel"].format(name=name), on_click=lambda: setattr(title, "text", "the staff thread"))
    page.add(SEL["channel_id"].format(id="777"), on_click=lambda: setattr(title, "text", name))
    page.rows = [row(embeds=[{"title": "Ruling", "description": "5-second time penalty", "fields": []}])]
    page.after(2.0, lambda: setattr(page, "thread", {"id": "777", "name": name}))
    out = role.do("wait", {"thread": True, "contains": "5-second time penalty", "timeout": 30})
    assert out["message"]["embeds"][0]["description"] == "5-second time penalty" and out["channel"] == name, \
        "the wait reads an embed's description, as the thread search does"
    assert page.thread_args[-1] == {"contains": "5-second time penalty"}, page.thread_args
    page.thread = None
    raises(lambda: role.do("wait", {"thread": True, "contains": "acquitted", "timeout": 5}), "no thread")
    raises(lambda: role.do("wait", {"thread": True, "channel": "stewards", "contains": "x"}), "thread or a channel")
    raises(lambda: role.do("wait", {"thread": "yes", "contains": "x"}), "thread")


def t_a_webhook_is_made_by_an_admin_and_is_a_secret():
    role, page, ctx = make("admin")
    on_channel(page, "announcements")
    url = fake.BASE + "/api/webhooks/1/tok-secret"
    out_box = page.add(SEL["webhook_url"], value="")
    page.add(SEL["webhook_create"], on_click=lambda: setattr(out_box, "value", url))
    assert role.do("webhook", {"channel": "announcements"}) == {"url": url}
    assert url in ctx.secrets, "a webhook URL carries its token: the report scrubs it"
    other, page2, _ = make()
    on_channel(page2, "announcements")
    page2.add(SEL["webhook_create"], visible=False)
    raises(lambda: other.do("webhook", {"channel": "announcements"}), "admin")


def _load(steps, ctc_table=True):
    teams = ('[ctc]\n[[ctc.teams]]\nname = "Test Alpha"\nshort = "ALF"\ndrivers = ["A1", "A2", "A3", "A4", "A5", "A6"]\n'
             '[[ctc.teams]]\nname = "Test Bravo"\nshort = "BRV"\ndrivers = ["B1", "B2", "B3", "B4", "B5", "B6"]\n') if ctc_table else ""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "s.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("[event]\n" + teams + steps)
        return scenario.load(path, roles.default_registry())


def t_a_discord_role_names_a_member_and_needs_ctc():
    step = '[[step]]\nrole = "{role}"\ndo = "channel"\nargs = {{ name = "announcements" }}\n'
    _load(step.format(role="discord:admin"))
    for broken, needle in ((step.format(role="discord"), "member"),):
        try:
            _load(broken)
            raise AssertionError(needle)
        except scenario.ScenarioError as exc:
            assert needle in str(exc), str(exc)
    try:
        _load(step.format(role="discord:admin"), ctc_table=False)
        raise AssertionError("discord without [ctc]")
    except scenario.ScenarioError as exc:
        assert "[ctc]" in str(exc), str(exc)


def t_members_come_from_the_checkouts_guild():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "sim", "discord_standin"))
        with open(os.path.join(d, "sim", "discord_standin", "guild.json"), "w", encoding="utf-8") as fh:
            json.dump({"members": [{"id": "99", "username": "CTC Manager", "bot": True},
                                   {"id": "100", "username": "admin"}]}, fh)
        assert ctc.guild_members(d) == {"admin": "100"}, "the bot is no member a step acts as"
        scn = _load('[[step]]\nrole = "discord:admin"\ndo = "channel"\nargs = { name = "x" }\n'
                    '[[step]]\nid = "b"\nrole = "discord:ghost"\ndo = "channel"\nargs = { name = "x" }\n')
        try:
            scenario.check_members(scn, roles.default_registry(), ctc.guild_members(d))
            raise AssertionError("an unknown member")
        except scenario.ScenarioError as exc:
            assert "ghost" in str(exc) and "admin" in str(exc), str(exc)


def t_every_standin_test_id_exists_in_the_checkouts_view():
    checkout = os.environ.get(ctc.CHECKOUT_ENV)
    if not checkout:
        print("skip: no", ctc.CHECKOUT_ENV)
        return
    view = os.path.join(checkout, "sim", "discord_standin", "view")
    text = ""
    for name in ("index.html", "view.js"):
        with open(os.path.join(view, name), encoding="utf-8") as fh:
            text += fh.read()
    for key, selector in SEL.items():
        for testid in re.findall(r'data-testid\^?="([^"]*)"', selector):
            stem = testid.split("{")[0]
            assert f'"{stem}' in text, f"{key}: the stand-in's view has no test id {testid!r}"
        for attribute in re.findall(r'\[(data-(?!testid)[a-z-]+)=', selector):
            assert f'"{attribute}"' in text, f"{key}: the stand-in's view sets no {attribute}"
    for name in ctc_selectors.STANDIN_CLASSES:
        assert re.search(r'class(?:=|: )"' + re.escape(name) + '"', text), f"the view has no class {name!r}"
    assert set(ctc.guild_members(checkout)) >= set(MEMBERS), "the scenarios' members are in the guild"


def t_check_refuses_an_unknown_member_once_the_checkout_is_known():
    with tempfile.TemporaryDirectory() as d:
        os.makedirs(os.path.join(d, "sim", "discord_standin"))
        with open(os.path.join(d, "sim", "discord_standin", "guild.json"), "w", encoding="utf-8") as fh:
            json.dump({"members": [{"id": "100", "username": "admin"}]}, fh)
        path = os.path.join(d, "s.toml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write('[event]\n[ctc]\n[[ctc.teams]]\nname = "Test Alpha"\nshort = "ALF"\ndrivers = ["A1", "A2", "A3", "A4", "A5", "A6"]\n'
                     '[[ctc.teams]]\nname = "Test Bravo"\nshort = "BRV"\ndrivers = ["B1", "B2", "B3", "B4", "B5", "B6"]\n'
                     '[[step]]\nrole = "discord:ghost"\ndo = "channel"\nargs = { name = "x" }\n')
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            assert event_sim.main(["--scenario", path, "--check", "--ctc-checkout", d]) == 2
        assert "ghost" in err.getvalue(), err.getvalue()


# -- the CTC admin role ---------------------------------------------------------------------
PASSWORD = "pw-" + "q" * 30
CSEL = ctc_selectors.CTC
GUILD = {"id": "900000000000000001", "application_id": "900000000000000099",
         "channels": {"Matches": "900000000000000200", "announcements": "900000000000000201",
                      "race-results": "900000000000000202", "standings": "900000000000000203",
                      "team-alpha": "900000000000000206", "stewards": "900000000000000204"},
         "roles": {"Test-Alpha": "900000000000000013", "Test-Bravo": "900000000000000014",
                   "Stewards": "900000000000000012", "Admin": "900000000000000011"}}
SEASON = "11111111-1111-1111-1111-111111111111"
PHASE = "22222222-2222-2222-2222-222222222222"
MATCHDAY = "33333333-3333-3333-3333-333333333333"
MATCH = "44444444-4444-4444-4444-444444444444"
RACES = ["55555555-5555-5555-5555-555555555555", "66666666-6666-6666-6666-666666666666"]
TEAMS = {"ALF": "77777777-7777-7777-7777-777777777777", "BRV": "88888888-8888-8888-8888-888888888888"}


class AdminPage(Page):
    """A fake CTC page: `links` answers the role's link script, `routes` records the guard."""

    def __init__(self, clock):
        super().__init__(clock)
        self.links, self.fills, self.navigations, self.result_rows, self.downloads = [], [], [], [], []

    @contextlib.contextmanager
    def expect_navigation(self, timeout=None):
        self.navigations.append(timeout)
        yield

    @contextlib.contextmanager
    def expect_download(self, timeout=None):
        self.downloads.append(timeout)
        yield types.SimpleNamespace(value=types.SimpleNamespace(suggested_filename="Power Rankings.png"))

    def evaluate(self, script, arg=None):
        if script == ctc_admin.LINKS_SCRIPT:
            return self.links
        if script == ctc_admin.RESULT_ROWS_SCRIPT:
            return self.result_rows
        if script == ctc_admin.PICK_COMPARISON_SCRIPT:
            return self.pick_comparison
        if script == ctc_admin.LOCAL_TIME_SCRIPT:
            self.local_minutes = arg
            return "2027-03-06T21:05"
        return super().evaluate(script, arg)


def _click(self, timeout=None, no_wait_after=False):
    self.page.clicks.append((self.selector, "no wait") if no_wait_after else self.selector)
    if self._el().on_click:
        self._el().on_click()


fake.Locator.click = _click


class AdminBrowser(fake.Browser):
    def __init__(self, page=None):
        super().__init__(page)
        self.options = []

    def new_context(self, viewport=None, **options):
        self.options.append(options)
        self.contexts.append(fake.Context(self.page))
        return self.contexts[-1]


def admin(browser=True):
    clock = fake.Clock()
    page = AdminPage(clock)
    br = AdminBrowser(page if browser else None)
    ctx = engine.RunContext(urls={"ctc": fake.BASE}, browser=br, ctc_login=("admin", PASSWORD),
                            discord_guild=GUILD, secrets=[PASSWORD], keep_on_machine=True)
    role = ctc_admin.CtcAdminRole(ctx, "ctc_admin")
    role.clock = clock
    role.open()
    return role, page, br


def t_ctc_admin_logs_in_with_context_credentials_never_typed():
    role, page, br = admin()
    page.add(CSEL["register"].format(command="picks"))
    page.add(CSEL["flash_success"], text="Private picks command registered for the configured server.")
    assert role.do("register", {"command": "picks"}) == {"registered": "picks"}
    assert br.options[0]["http_credentials"] == {"username": "admin", "password": PASSWORD}, br.options
    assert not any(PASSWORD in str(el.value) for el in page.els.values()), "the password is never typed"
    assert page.gotos == [fake.BASE + "/admin/discord-config/picks"], page.gotos


def t_a_ctc_form_waits_for_its_answer_beyond_the_click_budget():
    role, page, _ = admin()
    page.add(CSEL["create_channel"])
    page.add(CSEL["channel_id"], text="Channel 900000000000000999")
    role.do("match_channel", {"match": MATCH})
    assert page.clicks == [(CSEL["create_channel"], "no wait")], page.clicks
    assert page.navigations and min(page.navigations) >= 30000, page.navigations


def t_a_long_ctc_admin_page_is_no_finding():
    role, page, _ = admin()
    page.add(CSEL["register"].format(command="picks"), box={"x": 300, "y": 2400, "width": 200, "height": 30})
    role.do("register", {"command": "picks"})
    assert not [f for f in role.ctx.findings if "viewport" in f[1]], role.ctx.findings


def t_a_non_loopback_request_is_blocked_and_counted():
    role, page, br = admin()
    page.add(CSEL["register"].format(command="stats"))
    role.do("register", {"command": "stats"})
    (_, guard), = br.contexts[0].guards
    seen = []

    class Request:
        def __init__(self, url):
            self.request = type("R", (), {"url": url})()

        def abort(self):
            seen.append(("abort", self.request.url))

        def continue_(self):
            seen.append(("go", self.request.url))
    guard(Request("http://127.0.0.1:9096/admin/teams"))
    guard(Request("https://fonts.example.com/x.woff"))
    assert seen == [("go", "http://127.0.0.1:9096/admin/teams"), ("abort", "https://fonts.example.com/x.woff")]
    assert role.page()["blocked"] == {"fonts.example.com": 1}


def t_a_ctc_validation_error_is_a_step_error_with_its_text():
    role, page, _ = admin()
    page.add(CSEL["register"].format(command="lineup"))
    page.add(CSEL["field_error"], texts=["", "Guild ID must be a Discord ID"])
    raises(lambda: role.do("register", {"command": "lineup"}), "Guild ID must be a Discord ID")
    del page.els[CSEL["field_error"]]
    page.add(CSEL["error_title"], text="Business Rule Violation")
    page.add(CSEL["error_message"], text="Channel creation requires both team Discord roles")
    raises(lambda: role.do("register", {"command": "lineup"}), "requires both team Discord roles")


def t_without_a_browser_every_ctc_action_is_unavailable():
    role, _, _ = admin(browser=False)
    for name in ctc_admin.CtcAdminRole.action_names():
        if name in ("open", "close", "hold"):
            continue
        try:
            role.do(name, {})
            raise AssertionError(name)
        except roles.Unavailable:
            pass


def t_season_and_team_read_their_ids_and_the_team_joins_the_season_with_its_drivers():
    role, page, _ = admin()
    for key in ("season_name", "season_year", "season_number", "lineup_size", "save", "save_lobby",
                "add_team_select", "add_team", "team_name", "team_short", "driver_psn", "driver_nickname",
                "assign_season", "assign_team", "assign"):
        page.add(CSEL[key], options=[SEASON, TEAMS["ALF"]])
    page.add(CSEL["lobby_profile"], options=["CTC_2027"])
    page.add(CSEL["season_link"].format(label="2027 | #1 | Test-Season 2027"), attrs={"href": "/admin/seasons/" + SEASON})
    page.add(CSEL["team_link"].format(short="ALF"), attrs={"href": "/admin/teams/" + TEAMS["ALF"]})
    for n in (1, 2):
        page.add(CSEL["driver_link"].format(psn=f"Test_Alpha_{n}"), attrs={"href": f"/admin/drivers/d{n}"})
    out = role.do("season", {"name": "Test-Season 2027", "year": 2027, "lineup_size": 2, "lobby_rules": "CTC_2027"})
    assert out == {"season_id": SEASON}, out
    assert page.els[CSEL["lineup_size"]].value == "2" and page.els[CSEL["lobby_profile"]].value == "CTC_2027"
    out = role.do("team", {"season": "Test-Season 2027", "name": "Test Alpha", "short": "ALF",
                           "drivers": ["Test_Alpha_1", "Test_Alpha_2"]})
    assert out == {"team_id": TEAMS["ALF"], "driver_ids": ["d1", "d2"]}, out
    assert page.els[CSEL["assign_team"]].value == TEAMS["ALF"] and page.els[CSEL["assign_season"]].value == SEASON
    assert fake.BASE + "/admin/drivers/d2/edit" in page.gotos, page.gotos
    raises(lambda: role.do("team", {"season": "Nope", "name": "X", "short": "X", "drivers": []}), "Nope")


def t_a_team_gets_its_brand_colours_and_logo_in_the_team_editor():
    role, page, _ = admin()
    for key in ("add_team_select", "add_team", "team_name", "team_short", "save", "team_primary", "team_secondary",
                "team_accent", "team_logo", "upload_logo"):
        page.add(CSEL[key], options=[TEAMS["ALF"]])
    page.add(CSEL["team_link"].format(short="ALF"), attrs={"href": "/admin/teams/" + TEAMS["ALF"]})
    role.seasons["Test-Season 2027"] = SEASON
    logo = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "event-sim", "ctc",
                        "logos", "alpha.png")
    role.do("team", {"season": "Test-Season 2027", "name": "Test Alpha", "short": "ALF", "drivers": [],
                     "colors": {"primary": "#c8102e", "secondary": "#1a1a1a", "accent": "#ffffff"}, "logo": logo})
    assert [page.els[CSEL[k]].value for k in ("team_primary", "team_secondary", "team_accent")] == \
        ["#c8102e", "#1a1a1a", "#ffffff"], "the editor takes the team's colours"
    assert page.els[CSEL["team_logo"]].value == logo and (CSEL["upload_logo"], "no wait") in page.clicks, \
        "the logo is uploaded"
    assert fake.BASE + "/admin/teams/" + TEAMS["ALF"] + "/edit" in page.gotos, page.gotos
    raises(lambda: role.do("team", {"season": "Test-Season 2027", "name": "X", "short": "ALF", "drivers": [],
                                    "colors": {"primary": "red"}}), "colors")


def t_a_season_adds_its_tracks_and_freezes_its_category_pool():
    role, page, _ = admin()
    for key in ("season_name", "season_year", "season_number", "lineup_size", "save", "add_tracks",
                "pool_mode", "save_pool_mode", "pool_label", "pool_category", "save_pool_entry", "freeze_pool"):
        page.add(CSEL[key], options=["CATEGORY_POOL", "GR_3"])
    page.add(CSEL["season_link"].format(label="2027 | #1 | S"), attrs={"href": "/admin/seasons/" + SEASON})
    boxes = {n: page.add(CSEL["track_box"].format(name=n)) for n in ("Suzuka Circuit", "Monza")}
    page.add(CSEL["flash_success"], text="Pool frozen.")
    out = role.do("season", {"name": "S", "year": 2027, "tracks": ["Suzuka Circuit", "Monza"],
                             "pool": [{"label": "Gr.3", "category": "GR_3"}]})
    assert out == {"season_id": SEASON}, out
    assert all(b.checked for b in boxes.values()), "every named track is ticked"
    assert page.els[CSEL["pool_mode"]].value == "CATEGORY_POOL"
    assert (page.els[CSEL["pool_label"]].value, page.els[CSEL["pool_category"]].value) == ("Gr.3", "GR_3")
    order = [c[0] for c in page.clicks if isinstance(c, tuple)]
    assert order.index(CSEL["freeze_pool"]) > order.index(CSEL["save_pool_entry"]), order
    page.add(CSEL["season_link"].format(label="2027 | #1 | T"), attrs={"href": "/admin/seasons/" + SEASON})
    raises(lambda: role.do("season", {"name": "T", "year": 2027, "tracks": ["Nowhere"]}), "Nowhere")
    raises(lambda: role.do("season", {"name": "U", "year": 2027, "pool": [{"label": "X"}]}), "category")


def t_match_makes_its_phase_matchday_and_match_and_reads_its_legs():
    role, page, _ = admin()
    role.seasons["Test-Season 2027"] = SEASON
    role.teams.update(TEAMS)
    page.add(CSEL["edit_phase"], attrs={"href": f"/admin/seasons/{SEASON}/phases/{PHASE}/edit"})
    for key in ("phase_legs", "save_phase", "matchday_label", "matchday_sort",
                "save_matchday", "home", "away", "create_match"):
        page.add(CSEL[key], options=["LEAGUE", TEAMS["ALF"], TEAMS["BRV"]])
    page.add(CSEL["matchday_link"].format(label="Matchday 1"), attrs={"href": "/admin/matchdays/" + MATCHDAY})
    page.add(CSEL["match_link"].format(home="ALF", away="BRV"), attrs={"href": "/admin/matches/" + MATCH})
    page.add(CSEL["match_link"].format(home="BRV", away="ALF"), attrs={"href": "/admin/matches/" + MATCH})
    page.links = ["/admin/races/" + r for r in RACES]
    page.goto = lambda url, timeout=None: (page.gotos.append(url), setattr(page, "url", url),
                                           fake.Response(url))[2]
    out = role.do("match", {"season": "Test-Season 2027", "home": "ALF", "away": "BRV", "legs": 2})
    assert out == {"match_id": MATCH, "race_id": RACES[0], "race_ids": RACES, "ref": "match-" + MATCH,
                   "matchday_id": MATCHDAY}, out
    assert page.els[CSEL["phase_legs"]].value == "2"
    assert page.els[CSEL["home"]].value == TEAMS["ALF"] and page.els[CSEL["away"]].value == TEAMS["BRV"]
    assert f"{fake.BASE}/admin/seasons/{SEASON}/phases/{PHASE}/edit" in page.gotos, page.gotos
    assert not any("/phases/new" in u for u in page.gotos), "CTC made the REGULAR phase with the season"
    role.do("match", {"season": "Test-Season 2027", "home": "BRV", "away": "ALF"})
    edits = [u for u in page.gotos if u.endswith("/edit") and "/phases/" in u]
    assert len(edits) == 1, "the phase's legs are set once per season"


def t_race_scoring_enters_each_position_through_the_points_editor():
    role, page, _ = admin()
    for key in ("scoring_name", "fastest_lap", "save_scoring"):
        page.add(CSEL[key])
    for kind in ("racePoints", "qualiPoints"):
        page.add(CSEL["points_add"].format(kind=kind))
        for i in (1, 2, 3):
            page.add(CSEL["points_position"].format(kind=kind, n=i))
    out = role.do("race_scoring", {"name": "CTC Standard", "race": [20, 17, 14], "quali": [3, 2, 1],
                                   "fastest_lap": 2})
    assert out == {"name": "CTC Standard", "race": [20, 17, 14], "quali": [3, 2, 1], "fastest_lap": 2}, out
    assert page.gotos == [f"{fake.BASE}/admin/race-scorings/new"], page.gotos
    assert page.els[CSEL["scoring_name"]].value == "CTC Standard"
    assert [page.els[CSEL["points_position"].format(kind="racePoints", n=i)].value for i in (1, 2, 3)] == ["20", "17", "14"]
    assert [page.els[CSEL["points_position"].format(kind="qualiPoints", n=i)].value for i in (1, 2, 3)] == ["3", "2", "1"]
    assert page.clicks.count(CSEL["points_add"].format(kind="racePoints")) == 3, page.clicks
    assert page.els[CSEL["fastest_lap"]].value == "2"


def t_race_scoring_refuses_points_that_are_not_whole_numbers():
    role, page, _ = admin()
    try:
        role.do("race_scoring", {"name": "x", "race": ["20"], "fastest_lap": 0})
    except roles.StepError as e:
        assert "race" in str(e), e
    else:
        raise AssertionError("text points are refused")
    assert page.gotos == [], "nothing is opened for a bad step"


def t_match_scoring_fills_win_draw_and_loss():
    role, page, _ = admin()
    for key in ("scoring_name", "points_win", "points_draw", "points_loss", "save_scoring"):
        page.add(CSEL[key])
    out = role.do("match_scoring", {"name": "Standard 3-1-0", "win": 3, "draw": 1, "loss": 0})
    assert out == {"name": "Standard 3-1-0"}, out
    assert page.gotos == [f"{fake.BASE}/admin/match-scorings/new"], page.gotos
    assert [page.els[CSEL[k]].value for k in ("points_win", "points_draw", "points_loss")] == ["3", "1", "0"]


def t_match_sets_the_phase_scorings_by_name():
    role, page, _ = admin()
    role.seasons["Test-Season 2027"] = SEASON
    role.teams.update(TEAMS)
    page.add(CSEL["edit_phase"], attrs={"href": f"/admin/seasons/{SEASON}/phases/{PHASE}/edit"})
    for key in ("phase_legs", "save_phase", "matchday_label", "matchday_sort",
                "save_matchday", "home", "away", "create_match"):
        page.add(CSEL[key], options=["LEAGUE", TEAMS["ALF"], TEAMS["BRV"]])
    page.add(CSEL["phase_race_scoring"], options=["No race scoring", "CTC Standard"])
    page.add(CSEL["phase_match_scoring"], options=["No match scoring", "Standard 3-1-0"])
    page.add(CSEL["matchday_link"].format(label="Matchday 1"), attrs={"href": "/admin/matchdays/" + MATCHDAY})
    page.add(CSEL["match_link"].format(home="ALF", away="BRV"), attrs={"href": "/admin/matches/" + MATCH})
    page.links = ["/admin/races/" + r for r in RACES]
    role.do("match", {"season": "Test-Season 2027", "home": "ALF", "away": "BRV",
                      "race_scoring": "CTC Standard", "match_scoring": "Standard 3-1-0"})
    assert page.els[CSEL["phase_race_scoring"]].value == "CTC Standard"
    assert page.els[CSEL["phase_match_scoring"]].value == "Standard 3-1-0"


def t_discord_resolves_channel_and_role_names_from_the_guild():
    role, page, _ = admin()
    role.seasons["Test-Season 2027"] = SEASON
    role.teams.update(TEAMS)
    for key in ("guild", "bot_app", "category", "hook_announcements", "hook_results", "results_channel",
                "hook_standings", "standings_channel", "save", "team_role", "pick_season", "pick_team",
                "pick_channel", "save_binding"):
        page.add(CSEL[key], options=[SEASON, TEAMS["ALF"]])
    out = role.do("discord", {"season": "Test-Season 2027",
                              "webhooks": {"announcements": "http://127.0.0.1:8790/api/webhooks/1/a",
                                           "race-results": "http://127.0.0.1:8790/api/webhooks/2/b",
                                           "standings": "http://127.0.0.1:8790/api/webhooks/3/c"},
                              "roles": {"ALF": "Test-Alpha"}, "picks_channels": {"ALF": "team-alpha"}})
    assert out == {"saved": True}, out
    value = lambda key: page.els[CSEL[key]].value  # noqa: E731
    assert (value("guild"), value("bot_app"), value("category")) == (GUILD["id"], GUILD["application_id"],
                                                                     "900000000000000200")
    assert (value("results_channel"), value("standings_channel")) == ("900000000000000202", "900000000000000203")
    assert value("team_role") == "900000000000000013" and value("pick_channel") == "900000000000000206"
    assert all(u in role.ctx.secrets for u in ("http://127.0.0.1:8790/api/webhooks/1/a",
                                               "http://127.0.0.1:8790/api/webhooks/3/c")), \
        "a webhook URL carries its token: the run scrubs it from timeline and report"
    raises(lambda: role.do("discord", {"season": "Test-Season 2027", "roles": {"ALF": "Nobody"}}), "Nobody")


def t_discord_sets_the_private_stewards_channel_and_the_staff_roles():
    role, page, _ = admin()
    for key in ("guild", "bot_app", "category", "save", "stewards_channel", "staff_roles"):
        page.add(CSEL[key])
    role.do("discord", {"stewards": {"channel": "stewards", "roles": ["Stewards", "Admin"]}})
    assert page.els[CSEL["stewards_channel"]].value == "900000000000000204"
    assert page.els[CSEL["staff_roles"]].value == "900000000000000012,900000000000000011"
    raises(lambda: role.do("discord", {"stewards": {"channel": "stewards", "roles": ["Nobody"]}}), "Nobody")
    raises(lambda: role.do("discord", {"stewards": {"channel": "stewards"}}), "stewards")


def t_match_channel_returns_the_channel_ctc_made():
    role, page, _ = admin()
    page.add(CSEL["create_channel"])
    page.add(CSEL["channel_id"], text="Channel 900000000000000999")
    assert role.do("match_channel", {"match": MATCH}) == {"channel": "900000000000000999"}
    assert page.gotos == [f"{fake.BASE}/admin/matches/{MATCH}"], page.gotos


def t_open_picks_opens_the_matchdays_pick_collection():
    role, page, _ = admin()
    box = page.add(CSEL["picks_open"])
    page.add(CSEL["save_pairings"])
    page.add(CSEL["picks_state"], text="Open")
    assert role.do("open_picks", {"matchday": MATCHDAY}) == {"open": True}
    assert box.checked and page.gotos[0] == f"{fake.BASE}/admin/matchdays/{MATCHDAY}/edit-pairings", page.gotos


def t_approve_pick_approves_the_current_revision_with_a_reason():
    role, page, _ = admin()
    action = page.add(CSEL["pick_action"], options=["APPROVE", "RETURN"])
    reason = page.add(CSEL["pick_reason"])
    page.add(CSEL["pick_revision"], attrs={"value": "1"})
    page.add(CSEL["save_decision"])
    assert role.do("approve_pick", {"race": RACES[0]}) == {"approved": 1}
    assert action.value == "APPROVE" and reason.value, "a decision always carries a reason"
    assert page.gotos == [f"{fake.BASE}/admin/matchday-picks/{RACES[0]}"], page.gotos


def t_pick_review_reads_the_settings_comparison_and_the_confirmed_publication():
    role, page, _ = admin()
    page.pick_comparison = [{"field": "Track", "existing": "Tokyo", "submitted": "Tokyo", "same": "Same"},
                            {"field": "Car", "existing": "", "submitted": "GR86", "same": "Different"}]
    page.add(CSEL["pick_publication"], texts=["Published", "Confirmed content version: 2"])
    page.add(CSEL["pick_published_fields"], texts=["Track", "Car"])
    out = role.do("pick_review", {"race": RACES[0]})
    assert out == {"comparison": [{"field": "Track", "existing": "Tokyo", "submitted": "Tokyo", "same": True},
                                  {"field": "Car", "existing": "", "submitted": "GR86", "same": False}],
                   "state": "Published", "version": 2, "published": ["Track", "Car"]}, out
    assert page.gotos == [f"{fake.BASE}/admin/matchday-picks/{RACES[0]}"], page.gotos
    page.add(CSEL["pick_publication"], texts=["Not published"])
    assert role.do("pick_review", {"race": RACES[0]})["version"] is None, "no confirmed version yet"


def t_publish_posts_the_named_outputs_and_saves_the_teaser_before_the_preview():
    role, page, _ = admin()
    teaser = page.add(CSEL["teaser"])
    for key in ("save_match", "post_settings", "post_lobby", "post_preview"):
        page.add(CSEL[key])
    out = role.do("publish", {"match": "match-" + MATCH, "outputs": ["settings", "lobby settings"]})
    assert out == {"posted": ["settings", "lobby settings"]}, out
    assert not any("/edit" in u for u in page.gotos), "no teaser without the preview"
    out = role.do("publish", {"match": MATCH, "outputs": ["match preview"], "teaser": "Alpha hosts Bravo."})
    assert out == {"posted": ["match preview"]} and teaser.value == "Alpha hosts Bravo.", out
    assert f"{fake.BASE}/admin/matches/{MATCH}/edit" in page.gotos, page.gotos
    raises(lambda: role.do("publish", {"match": MATCH, "outputs": ["match preview"]}), "teaser")
    raises(lambda: role.do("publish", {"match": MATCH, "outputs": ["poster"]}), "poster")
    page.add(CSEL["post_lineups"])
    assert role.do("publish", {"match": MATCH, "outputs": ["lineups"]}) == {"posted": ["lineups"]}
    assert (CSEL["post_lineups"], "no wait") in page.clicks, "Post Lineups is pressed on the match page"


def t_matchday_settings_posts_the_matchday_schedule_graphic_and_announcement():
    role, page, _ = admin()
    page.add(CSEL["post_schedule"])
    out = role.do("matchday_settings", {"matchday": MATCHDAY})
    assert out == {"posted": "matchday schedule"}, out
    assert page.gotos[-1] == f"{fake.BASE}/admin/matchdays/{MATCHDAY}", page.gotos
    raises(lambda: role.do("matchday_settings", {}), "matchday")


def t_pairings_posts_the_matchdays_pairings_graphic():
    role, page, _ = admin()
    page.add(CSEL["post_pairings"])
    assert role.do("pairings", {"matchday": MATCHDAY}) == {"posted": "matchday pairings"}
    assert page.gotos[-1] == f"{fake.BASE}/admin/matchdays/{MATCHDAY}", page.gotos
    assert (CSEL["post_pairings"], "no wait") in page.clicks, "Post Matchday Pairings is pressed"
    raises(lambda: role.do("pairings", {}), "matchday")


def t_power_rankings_downloads_the_seasons_rankings_graphic():
    role, page, _ = admin()
    page.add(CSEL["download_rankings"])
    out = role.do("power_rankings", {"year": 2027, "number": 1})
    assert out == {"downloaded": "Power Rankings.png"}, out
    assert page.gotos[-1] == f"{fake.BASE}/admin/tools/power-rankings?year=2027&number=1", page.gotos
    assert page.downloads and CSEL["download_rankings"] in [c if isinstance(c, str) else c[0] for c in page.clicks]
    raises(lambda: role.do("power_rankings", {"year": "2027"}), "year")


def t_overlay_generates_the_races_hud_overlay_graphic_on_the_race_page():
    role, page, _ = admin()
    page.add(CSEL["generate_overlay"])
    out = role.do("overlay", {"race": RACES[0]})
    assert out == {"generated": "overlay"}, out
    assert page.gotos[-1] == f"{fake.BASE}/admin/races/{RACES[0]}", page.gotos
    assert (CSEL["generate_overlay"], "no wait") in page.clicks, "Generate Overlay Graphic is pressed"
    raises(lambda: role.do("overlay", {}), "race")


def t_start_in_sets_the_start_in_the_browsers_time_and_reads_back_what_ctc_stored():
    role, page, _ = admin()
    field = page.add(CSEL["race_start"], attrs={"data-utc-time": "2027-07-06T20:05:00Z"})
    page.add(CSEL["save_race"])
    ctc_admin.now = lambda: datetime.datetime(2027, 7, 6, 19, 0, tzinfo=datetime.timezone.utc)
    out = role.do("start_in", {"race": RACES[0], "minutes": 65})
    assert page.local_minutes == 65 and field.value == "2027-03-06T21:05", "typed in the browser's own time"
    assert out == {"start": "2027-07-06T20:05:00+00:00", "minutes_ahead": 65.0}, out
    raises(lambda: role.do("start_in", {"race": RACES[0], "minutes": 0}), "minutes")


def t_apply_lineup_applies_the_teams_current_revision_and_returns_its_drivers():
    role, page, _ = admin()
    role.teams.update(TEAMS)
    page.add(CSEL["apply_revision"])
    page.add(CSEL["lineup_status"], text="APPLIED")
    page.add(CSEL["applied_lines"], texts=["Test_Alpha_1", "Test_Alpha_2"])
    out = role.do("apply_lineup", {"race": RACES[0], "team": "ALF"})
    assert out == {"status": "APPLIED", "drivers": ["Test_Alpha_1", "Test_Alpha_2"]}, out
    assert page.gotos[0] == f"{fake.BASE}/admin/matchday-lineups/{RACES[0]}/{TEAMS['ALF']}", page.gotos


def t_berlin_time_follows_the_eu_summer_time_rule_without_time_zone_data():
    utc = datetime.timezone.utc
    cases = [(datetime.datetime(2027, 3, 28, 0, 59, tzinfo=utc), "2027-03-28T01:59+0100"),
             (datetime.datetime(2027, 3, 28, 1, 0, tzinfo=utc), "2027-03-28T03:00+0200"),
             (datetime.datetime(2027, 10, 31, 0, 59, tzinfo=utc), "2027-10-31T02:59+0200"),
             (datetime.datetime(2027, 10, 31, 1, 0, tzinfo=utc), "2027-10-31T02:00+0100")]
    for instant, want in cases:
        assert ctc_admin.berlin(instant).strftime("%Y-%m-%dT%H:%M%z") == want, (instant, want)


def t_incident_window_binds_the_pairing_and_opens_reporting_until_a_whole_berlin_minute():
    role, page, _ = admin()
    page.add(CSEL["incident_bind"])
    deadline, offset = page.add(CSEL["incident_deadline"]), page.add(CSEL["incident_offset"])
    page.add(CSEL["incident_open"])
    page.add(CSEL["incident_state"], text="Open")
    ctc_admin.now = lambda: datetime.datetime(2027, 7, 6, 19, 0, 20, tzinfo=datetime.timezone.utc)
    out = role.do("incident_window", {"match": MATCH, "minutes": 4})
    assert out == {"deadline": "2027-07-06T19:05:00+00:00", "state": "Open"}, out
    assert (deadline.value, offset.value) == ("2027-07-06T21:05", "+02:00"), "Berlin summer time"
    assert page.clicks == [(CSEL["incident_bind"], "no wait"), (CSEL["incident_open"], "no wait")], page.clicks
    assert page.gotos[0] == f"{fake.BASE}/admin/matches/{MATCH}/incidents", page.gotos
    raises(lambda: role.do("incident_window", {"match": MATCH, "minutes": 0}), "minutes")


def t_incident_window_skips_binding_a_pairing_that_is_bound():
    role, page, _ = admin()
    deadline, offset = page.add(CSEL["incident_deadline"]), page.add(CSEL["incident_offset"])
    page.add(CSEL["incident_open"])
    page.add(CSEL["incident_state"], text="Open")
    ctc_admin.now = lambda: datetime.datetime(2027, 1, 6, 19, 0, tzinfo=datetime.timezone.utc)
    out = role.do("incident_window", {"match": MATCH, "minutes": 4})
    assert out["deadline"] == "2027-01-06T19:04:00+00:00", out
    assert (deadline.value, offset.value) == ("2027-01-06T20:04", "+01:00"), "Berlin winter time"
    assert page.clicks == [(CSEL["incident_open"], "no wait")], page.clicks


CASE = "99999999-9999-9999-9999-999999999999"


def t_rule_waits_for_the_case_thread_then_saves_and_publishes_the_ruling():
    role, page, _ = admin()
    page.add(CSEL["case_link"].format(party="Test Bravo"), attrs={"href": f"/admin/incidents/{CASE}"})
    page.add(CSEL["case_reference"], text="INC-4DE0C711")
    thread = page.add(CSEL["thread_state"], text="PENDING")
    ruling = page.add(CSEL["ruling_state"], text="No ruling published")
    text = page.add(CSEL["ruling_text"])
    page.add(CSEL["save_ruling"])
    page.add(CSEL["publish_ruling"], on_click=lambda: setattr(ruling, "text", "Published version 1"))
    visits = []

    def goto(url, timeout=None):
        visits.append(url)
        if url.endswith(CASE) and visits.count(url) == 3:
            thread.text = "SENT"
        page.gotos.append(url)
        return fake.Response(url)
    page.goto = goto
    out = role.do("rule", {"match": MATCH, "party": "Test Bravo",
                           "text": "5-second time penalty for forcing another driver off the track."})
    assert out == {"case": "INC-4DE0C711", "ruling": "Published version 1"}, out
    assert text.value == "5-second time penalty for forcing another driver off the track."
    assert page.clicks == [(CSEL["save_ruling"], "no wait"), (CSEL["publish_ruling"], "no wait")], page.clicks
    assert visits[0] == f"{fake.BASE}/admin/matches/{MATCH}/incidents", visits
    raises(lambda: role.do("rule", {"match": MATCH, "party": "Test Bravo", "text": ""}), "text")


def t_move_back_swaps_the_driver_with_the_one_behind_and_saves():
    role, page, _ = admin()
    rows = [{"team": "ALF", "driver": "Test_Alpha_3", "position": "10", "quali": "3"},
            {"team": "BRV", "driver": "Test_Bravo_2", "position": "11", "quali": "9"},
            {"team": "BRV", "driver": "Test_Bravo_4", "position": "12", "quali": "12"}]
    page.result_rows = rows
    alpha = page.add(CSEL["result_position"].format(driver="Test_Alpha_3"))
    bravo = page.add(CSEL["result_position"].format(driver="Test_Bravo_2"))
    page.add(CSEL["save_results"])
    page.add(CSEL["team_totals"], text="38 : 40")
    page.add(CSEL["total_home"], text="40")
    page.add(CSEL["total_away"], text="38")
    out = role.do("move_back", {"race": RACES[0], "driver": "Test_Alpha_3", "places": 1})
    assert (alpha.value, bravo.value) == ("11", "10"), (alpha.value, bravo.value)
    assert page.gotos[0] == f"{fake.BASE}/admin/races/{RACES[0]}/results", page.gotos
    assert out["totals"] == "38 : 40" and len(out["rows"]) == 3, out
    assert (out["home"], out["away"]) == (40, 38), "home and away by CTC's marks, not by their order on the page"
    raises(lambda: role.do("move_back", {"race": RACES[0], "driver": "Test_Bravo_4", "places": 1}), "behind")
    raises(lambda: role.do("move_back", {"race": RACES[0], "driver": "Nobody", "places": 1}), "Nobody")


DRAFT_ROWS = [{"team": "ALF", "driver": "Test_Alpha_1", "position": "1", "quali": "2"},
              {"team": "BRV", "driver": "Test_Bravo_1", "position": "2", "quali": ""}]


def t_results_without_home_and_away_marks_are_refused():
    role, page, _ = admin()
    page.add(CSEL["team_totals"], text="40 : 38")
    page.result_rows = DRAFT_ROWS
    raises(lambda: role.do("results", {"race": RACES[0]}), "no home and away totals")


def t_review_draft_opens_the_racecast_draft_of_the_race_and_reads_its_rows():
    role, page, _ = admin()
    href = f"/admin/races/{RACES[0]}/results?draft=99"
    page.add(CSEL["draft_review"].format(race=RACES[0]), attrs={"href": href})
    page.add(CSEL["draft_notes"], texts=["Test_Bravo_7 is not in the lineup"])
    page.add(CSEL["team_totals"], text="ALF 40 : 38 BRV")
    page.add(CSEL["total_home"], text="40")
    page.add(CSEL["total_away"], text="38")
    page.result_rows = DRAFT_ROWS
    out = role.do("review_draft", {"race": RACES[0]})
    numbers = [{"team": "ALF", "driver": "Test_Alpha_1", "position": 1, "quali": 2},
               {"team": "BRV", "driver": "Test_Bravo_1", "position": 2, "quali": None}]
    assert out == {"rows": numbers, "teams": {"ALF": ["Test_Alpha_1"], "BRV": ["Test_Bravo_1"]},
                   "notes": ["Test_Bravo_7 is not in the lineup"], "totals": "ALF 40 : 38 BRV",
                   "home": 40, "away": 38}, out
    assert page.gotos == [f"{fake.BASE}/admin/racecast", fake.BASE + href], page.gotos
    raises(lambda: role.do("review_draft", {}), "race")


def t_save_draft_saves_the_reviewed_draft_through_save_results():
    role, page, _ = admin()
    href = f"/admin/races/{RACES[0]}/results?draft=99"
    page.add(CSEL["draft_review"].format(race=RACES[0]), attrs={"href": href})
    page.add(CSEL["save_results"])
    assert role.do("save_draft", {"race": RACES[0]}) == {"saved": True}
    assert page.clicks[-1] == (CSEL["save_results"], "no wait"), page.clicks


def t_publish_scores_posts_provisional_or_final_scores_of_the_match():
    role, page, _ = admin()
    page.add(CSEL["post_provisional"])
    page.add(CSEL["post_match_results"])
    assert role.do("publish_scores", {"match": MATCH, "kind": "provisional"}) == {"posted": "provisional"}
    assert page.clicks[-1] == (CSEL["post_provisional"], "no wait"), page.clicks
    assert role.do("publish_scores", {"match": "match-" + MATCH, "kind": "final"}) == {"posted": "final"}
    assert page.clicks[-1] == (CSEL["post_match_results"], "no wait"), page.clicks
    assert page.gotos[-1] == f"{fake.BASE}/admin/matches/{MATCH}", page.gotos
    raises(lambda: role.do("publish_scores", {"match": MATCH, "kind": "maybe"}), "kind")


def t_every_ctc_selector_names_something_the_checkouts_templates_have():
    checkout = os.environ.get(ctc.CHECKOUT_ENV)
    if not checkout:
        print("skip: no", ctc.CHECKOUT_ENV)
        return
    text = ""
    for root, _dirs, files in os.walk(os.path.join(checkout, "src", "main", "resources", "templates", "admin")):
        for name in files:
            with open(os.path.join(root, name), encoding="utf-8") as fh:
                text += fh.read()
    for key, selector in CSEL.items():
        for token in re.findall(r"#([A-Za-z][\w-]*)", selector):
            assert f'id="{token}"' in text or f"*{{{token}}}" in text, f"{key}: no element #{token}"
        for word in re.findall(r':text-is\("([^"]*)"\)', selector):
            stem = word.split("{")[0]
            assert stem in text, f"{key}: no text {word!r}"
        for testid in re.findall(r'data-testid="([^"]*)"', selector):
            assert f'data-testid="{testid}"' in text, f"{key}: no test id {testid!r}"
        for cls in re.findall(r"\.([a-z][a-z-]+)", selector):
            assert re.search(r'class="[^"]*\b' + re.escape(cls) + r'\b', text) or \
                re.search(r"classList\.add\(.*['\"]" + re.escape(cls) + r"['\"]", text), f"{key}: no class {cls!r}"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
