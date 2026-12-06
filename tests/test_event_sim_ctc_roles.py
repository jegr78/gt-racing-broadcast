#!/usr/bin/env python3
"""The roles that act on the CTC simulation instance: the Discord view role on a fake page with
the stand-in's test ids, its load checks, and the stand-in selectors against the ctc-manager
checkout's view when RACECAST_SIM_CTC_CHECKOUT names one.
Run: python3 tests/test_event_sim_ctc_roles.py"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_event_sim_roles as fake  # noqa: E402  the fake page, context and browser
import ctc  # noqa: E402
import engine  # noqa: E402
import event_sim  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402

roles.default_registry()
ctc_selectors, discord_view = roles.ctc_selectors, roles.discord_view
fake.Locator.last = property(lambda self: self)
MEMBERS = {"admin": "900000000000000100", "alpha-manager": "900000000000000110"}
SEL = ctc_selectors.STANDIN
INTERACT = "/sim/view/interact"


class Page(fake.Page):
    """A fake page that also answers the role's read script with `rows`."""

    def __init__(self, clock):
        super().__init__(clock)
        self.rows, self.read_args = [], []

    def evaluate(self, script, arg=None):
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
         "embeds": [{"title": "Test_Alpha_1", "fields": [{"name": "Races", "value": "4"},
                                                          {"name": "Wins", "value": "1"}]}]}]}, out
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


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
