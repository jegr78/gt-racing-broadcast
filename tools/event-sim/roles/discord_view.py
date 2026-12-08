"""A member of the CTC simulation's Discord guild, acting in the stand-in's view.

`role = "discord:<member>"` names a member of the checkout's `sim/discord_standin/guild.json`;
each member opens `/view?as=<id>` in a browser context of its own. A step acts the way a
person does in that view: it picks a channel, types a slash command, presses a button,
chooses from a select, fills a dialog, waits for a message or reads the latest ones."""
import re
import shlex
from urllib.parse import urlsplit

from roles import StepError, Unavailable, builtin, ctc_selectors, register
from roles.party import CONFIRM_S, Surface

INTERACT = "/sim/view/interact"
INTERACT_MS = 15000           # CTC answers within three seconds, the stand-in forwards for ten
FAILED = "This interaction failed"
THINKING = "CTC Manager is thinking..."   # the stand-in's placeholder until the first follow-up
WAIT_MAX_S = 600
CHANNEL_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}")
OPTION_RE = re.compile(r"[a-z][a-z0-9_]{0,31}")

READ_SCRIPT = """(s) => Array.from(document.querySelectorAll(s.message)).map(m => {
  const t = (n, sel) => { const e = n.querySelector(sel); return e ? e.textContent : ''; };
  return {author: t(m, '.author'), content: t(m, '.content'), marker: t(m, '.ephemeral'),
    embeds: Array.from(m.querySelectorAll(s.embed)).map(e => ({title: t(e, '.title'), description: t(e, '.description'),
      fields: Array.from(e.querySelectorAll('.field')).map(f => [t(f, '.field-name'), t(f, '.field-value')])})),
    attachments: Array.from(m.querySelectorAll('.attachment')).map(a => {
      const img = a.querySelector('img'); return img ? img.getAttribute('alt') || '' : t(a, 'a'); })};
})"""

# True once the stand-in holds the answer to a deferred interaction and the view shows exactly the
# stand-in's messages and components of the open channel. The view skips its refresh while a
# component has the focus, so the script takes the focus away.
SETTLED_SCRIPT = """async (s) => {
  const me = new URLSearchParams(location.search).get('as');
  const r = await fetch('/sim/view/state?as=' + encodeURIComponent(me));
  if (!r.ok) return false;
  const state = await r.json();
  const title = document.querySelector(s.title).textContent;
  const channel = state.channels.find(c => c.name === title);
  if (!channel) return false;
  const messages = state.messages[channel.id] || [];
  if (messages.some(m => m.content === s.placeholder)) return false;
  const focus = document.activeElement;
  if (focus && focus.closest('.components')) focus.blur();
  const shown = Array.from(document.querySelectorAll(s.message)).map(m => [m.getAttribute('data-message-id'),
    (m.querySelector('.content') || {textContent: ''}).textContent,
    Array.from(m.querySelectorAll('[data-testid^="component-"]')).map(c => c.getAttribute('data-testid'))]);
  const held = messages.map(m => [m.id, m.content || '', (m.components || []).flatMap(row => row.components || [])
    .filter(c => c.type === 2 || c.type === 3).map(c => 'component-' + c.custom_id)]);
  return JSON.stringify(shown) === JSON.stringify(held);
}"""


# The id and name of the newest thread whose messages hold the text, from the stand-in's state; a
# thread's name carries a case reference no scenario knows, and a staff thread may share it.
THREAD_SCRIPT = """async (s) => {
  const me = new URLSearchParams(location.search).get('as');
  const r = await fetch('/sim/view/state?as=' + encodeURIComponent(me));
  if (!r.ok) return null;
  const state = await r.json();
  const holds = m => [m.content || ''].concat((m.embeds || []).flatMap(e => [e.title || '', e.description || '']
    .concat((e.fields || []).map(f => f.value || '')))).some(t => t.includes(s.contains));
  const thread = state.channels.filter(c => [10, 11, 12].includes(c.type)).reverse()
    .find(c => (state.messages[c.id] || []).some(holds));
  return thread ? {id: thread.id, name: thread.name} : null;
}"""


def _line(text):
    return " ".join(str(text or "").split())


def _message(raw):
    return {"author": _line(raw.get("author")), "content": _line(raw.get("content")),
            "embeds": [{"title": _line(e.get("title")), "description": _line(e.get("description")),
                        "fields": [{"name": _line(n), "value": _line(v)} for n, v in e.get("fields") or []]}
                       for e in raw.get("embeds") or []],
            "attachments": [_line(a) for a in raw.get("attachments") or []],
            "ephemeral": bool(_line(raw.get("marker")))}


@register
class DiscordViewRole(Surface):
    """`channel` (name), `command` (text, options, channel), `press` (button: a custom id prefix
    or a label), `choose` (select: a custom id prefix, values), `modal` (fields {label: text}),
    `wait` (channel or thread, contains, ephemeral, timeout), `read` (channel, last), `webhook` (channel,
    admin only; returns `url`). A reply "This interaction failed" fails the step."""
    kind = "discord"
    needs_ctc = True
    by_member = True
    service = "discord"
    selectors = ctc_selectors.STANDIN
    ready = ctc_selectors.STANDIN["ready"]
    masked = ("webhook_url",)

    def target(self):
        members = getattr(self.ctx, "discord_members", None) or {}
        if self.instance not in members:
            raise StepError(f"{self.instance!r} is no member of the stand-in's guild "
                            f"(known: {', '.join(sorted(members)) or 'none'})")
        return "/view?as=" + members[self.instance]

    def act_open(self, args):
        if self.ctx.browser() is None:
            raise Unavailable(f"{self.kind} needs a browser: {self.ctx.browser_problem()}")
        return builtin.PageRole.act_open(self, {"service": self.service, "path": self.target(),
                                                "wait_for": self.ready})

    def facts(self):
        return {"channel": self.text(self.sel("channel_title"))}

    # -- helpers --------------------------------------------------------------
    def _channel(self, name):
        if not isinstance(name, str) or not CHANNEL_RE.fullmatch(name):
            raise StepError(f"channel: a channel name such as 'announcements', not {name!r}")
        self.click(self.sel("channel", name=name), f"channel {name}")
        self.until(lambda: self.text(self.sel("channel_title")) == name, f"channel {name} open")

    def _latest(self, choices, what):
        """The last match of the first selector in `choices` the page shows."""
        found = self.until(lambda: next((s for s in choices if self.count(s)), None), what, slow=None)
        loc = self.pg.locator(found).last
        if not loc.is_enabled():
            raise StepError(f"{what}: the control is disabled")
        return self.point(loc)

    def _interact(self, act, what):
        """Run `act` and return the stand-in's answer to the interaction it sends."""
        with self.timed("request", what):
            try:
                with self.pg.expect_response(lambda r: urlsplit(r.url).path == INTERACT, timeout=INTERACT_MS) as got:
                    act()
            except StepError:
                raise
            except Exception as exc:
                why = builtin.redact(str(exc).splitlines()[0] if str(exc) else type(exc).__name__, self.ctx.secrets)
                raise StepError(f"{what}: the view sent no interaction ({why})") from None
        resp = got.value
        try:
            body = resp.json() or {}
        except Exception:  # noqa: BLE001  an answer without JSON names only its status
            body = {}
        if resp.status >= 400:
            raise StepError(f"{what}: {body.get('message') or f'HTTP {resp.status}'}")
        if body.get("type") == "failed":
            raise StepError(f"{what}: {FAILED}")
        if body.get("type") in ("deferred", "private"):
            self._settled(f"{what}: the answer")
        return {"reply": str(body.get("type", ""))}

    def _settled(self, what):
        """Wait until the view shows exactly the stand-in's messages of the open channel."""
        arg = {"message": self.sel("message"), "title": self.sel("channel_title"), "placeholder": THINKING}
        self.until(lambda: self.pg.evaluate(SETTLED_SCRIPT, arg), what, timeout=INTERACT_MS / 1000, slow=None)

    def _rows(self, last=None):
        rows = self.pg.evaluate(READ_SCRIPT, {"message": self.sel("message"), "embed": self.sel("embed")}) or []
        rows = [_message(r) for r in rows]
        return rows[-last:] if last else rows

    # -- actions --------------------------------------------------------------
    def act_channel(self, args):
        self._channel(args.get("name"))
        return {"channel": args["name"]}

    def act_command(self, args):
        text, options = args.get("text"), args.get("options") or {}
        if not isinstance(text, str) or not text.startswith("/") or "\n" in text:
            raise StepError(f"command: text is a slash command such as '/picks', not {text!r}")
        if not isinstance(options, dict) or not all(isinstance(k, str) and OPTION_RE.fullmatch(k)
                                                    and type(v) in (str, int, float, bool)
                                                    for k, v in options.items()):
            raise StepError(f"command: options are {{name: value}}, not {options!r}")
        if args.get("channel"):
            self._channel(args["channel"])
        line = text + "".join(" " + shlex.quote(f"{k}:{v}") for k, v in options.items())
        self.fill(self.sel("command_input"), line, f"command {text}")
        box = self.pg.locator(self.sel("command_input")).first
        return self._interact(lambda: box.press("Enter", timeout=INTERACT_MS), f"command {text}")

    def act_press(self, args):
        button = args.get("button")
        if not isinstance(button, str) or not button.strip():
            raise StepError(f"press: button is a custom id prefix or a label, not {button!r}")
        loc = self._latest([self.sel("component", prefix=button), self.sel("button", label=button)],
                           f"button {button}")
        return self._interact(lambda: loc.click(timeout=INTERACT_MS), f"press {button}")

    def act_choose(self, args):
        select, values = args.get("select"), args.get("values")
        if not isinstance(select, str) or not select.strip():
            raise StepError(f"choose: select is a custom id prefix, not {select!r}")
        if not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values):
            raise StepError(f"choose: values is a list of option values or labels, not {values!r}")
        loc = self._latest([self.sel("select", prefix=select)], f"select {select}")
        pick = values[0] if len(values) == 1 else values
        return self._interact(lambda: loc.select_option(pick, timeout=INTERACT_MS), f"choose {select}")

    def act_modal(self, args):
        fields = args.get("fields")
        if not isinstance(fields, dict) or not fields:
            raise StepError(f"modal: fields is {{label: text}}, not {fields!r}")
        self.until(self.pg.locator(self.sel("modal")).first.is_visible, "the dialog", slow=None)
        for label, value in fields.items():
            if isinstance(value, list) and not (value and all(isinstance(v, str) for v in value)):
                raise StepError(f"modal: field {label!r} takes text or a list of option values, not {value!r}")
            if not self.count(self.sel("modal_label", label=label)):
                raise StepError(f"modal: the dialog has no field {label!r}")
            target = self.sel("modal_field", id=self.attr(self.sel("modal_label", label=label), "for"))
            if self.attr(target, "data-field-type") == "select":
                self.choose(target, f"field {label}", value=value)
            elif isinstance(value, list):
                raise StepError(f"modal: field {label!r} is text, not a list")
            else:
                self.fill(target, value, f"field {label}")
        return self._interact(lambda: self.click(self.sel("modal_submit"), "Submit"), "modal submit")

    def act_wait(self, args):
        contains, ephemeral = args.get("contains"), args.get("ephemeral")
        timeout = args.get("timeout", CONFIRM_S * 3)
        if not isinstance(contains, str) or not contains:
            raise StepError(f"wait: contains is the text to wait for, not {contains!r}")
        if ephemeral is not None and type(ephemeral) is not bool:
            raise StepError(f"wait: ephemeral is true or false, not {ephemeral!r}")
        if type(timeout) not in (int, float) or not 0 < timeout <= WAIT_MAX_S:
            raise StepError(f"wait: timeout is seconds above 0 and up to {WAIT_MAX_S}, not {timeout!r}")
        thread = args.get("thread")
        if thread is not None and type(thread) is not bool:
            raise StepError(f"wait: thread is true or false, not {thread!r}")
        if thread and args.get("channel"):
            raise StepError("wait: name a thread or a channel, not both")
        if thread:
            found = self.until(lambda: self.pg.evaluate(THREAD_SCRIPT, {"contains": contains}),
                               f"no thread with {contains!r}", timeout=timeout, slow=None)
            name = found["name"]
            self.click(self.sel("channel_id", id=found["id"]), f"thread {name}")
            self.until(lambda: self.text(self.sel("channel_title")) == name, f"thread {name} open")
            args = dict(args, channel=name)
        else:
            self._channel(args.get("channel"))

        def failed(rows):
            return sum(1 for r in rows if r["ephemeral"] and r["content"] == FAILED)
        before = failed(self._rows())

        def seen():
            rows = self._rows()
            if failed(rows) > before:
                return {"failed": True}
            hit = next((r for r in reversed(rows) if contains in " ".join(
                [r["content"]] + [e["title"] for e in r["embeds"]] + [e["description"] for e in r["embeds"]]
                + [f["value"] for e in r["embeds"] for f in e["fields"]])
                and (ephemeral is None or r["ephemeral"] == ephemeral)), None)
            return {"message": hit} if hit else None
        found = self.until(seen, f"a message with {contains!r} in {args['channel']}", timeout=timeout, slow=None)
        if found.get("failed"):
            raise StepError(f"wait: {FAILED}")
        return dict(found, channel=args["channel"]) if thread else found

    def act_read(self, args):
        last = args.get("last", 10)
        if type(last) is not int or not 1 <= last <= 50:
            raise StepError(f"read: last is a whole number 1-50, not {last!r}")
        self._channel(args.get("channel"))
        self._settled(f"read: channel {args.get('channel')} as the stand-in holds it")
        messages = self._rows(last)
        return {"messages": messages, "attachments": [a for m in messages for a in m["attachments"]]}

    def act_webhook(self, args):
        self._channel(args.get("channel"))
        if not self.pg.locator(self.sel("webhook_create")).first.is_visible():
            raise StepError(f"webhook: {self.instance} is no admin; only an admin has the Webhook URL button")
        self.click(self.sel("webhook_create"), "Webhook URL")
        url = self.until(self.pg.locator(self.sel("webhook_url")).first.input_value, "the webhook URL")
        self.ctx.secrets.add(url)
        return {"url": url}
