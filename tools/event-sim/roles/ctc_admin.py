"""CTC's admin, acting through CTC's own pages as a person does.

`ctc_admin` opens `ctx.url("ctc")` in a browser context that logs in with the run's admin
credentials (never typed into a page); like every page role it aborts requests that leave the
machine. Each action fills CTC's labelled controls, submits and reads the result from the
page it lands on. A CTC error page, a field error or an error flash fails the step with its text."""
import datetime
import os
import re
from urllib.parse import urlsplit

from roles import NotSaveable, Role, StepError, Unavailable, builtin, ctc_selectors, register
from roles.party import CONTROL_MS, Surface

LINKS_SCRIPT = "(sel) => Array.from(document.querySelectorAll(sel)).map(a => a.getAttribute('href') || '')"
# The browser's own local time `minutes` from now, as a datetime-local input takes it.
LOCAL_TIME_SCRIPT = ("(m) => { const d = new Date(Date.now() + m * 60000); const p = n => String(n).padStart(2, '0');"
                     " return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`; }")
SUBMIT_MS = 30000             # a form that calls Discord, such as Create Discord Channel, answers in seconds
COMMANDS = ("picks", "lineup", "stats")
POSTS = (("post_settings", "settings"), ("post_lobby", "lobby settings"), ("post_preview", "match preview"),
         ("post_lineups", "lineups"))
WEBHOOKS = {"announcements": ("hook_announcements", None), "race-results": ("hook_results", "results_channel"),
            "standings": ("hook_standings", "standings_channel")}
RESULT_ROWS_SCRIPT = """(sel) => Array.from(document.querySelectorAll(sel)).map(r => ({
  team: r.querySelector('.results-team-name').textContent.trim(),
  driver: r.querySelector('.results-driver-name').textContent.trim(),
  position: r.querySelector('.pos-input').value, quali: r.querySelector('.quali-input').value}))"""
PICK_COMPARISON_SCRIPT = """(sel) => Array.from(document.querySelectorAll(sel)).map(r => {
  const cells = Array.from(r.querySelectorAll('td')).map(c => c.textContent.trim());
  return {field: r.querySelector('th').textContent.trim(), existing: cells[0], submitted: cells[1], same: cells[2]};
})"""
SCORES = {"provisional": "post_provisional", "final": "post_match_results"}
TOTAL = re.compile(r"\d+")
VERSION = re.compile(r"^Confirmed content version: (\d+)$")


CET, CEST = datetime.timezone(datetime.timedelta(hours=1)), datetime.timezone(datetime.timedelta(hours=2))


def _last_sunday(year, month):
    day = datetime.date(year, month + 1, 1) - datetime.timedelta(days=1)
    return day - datetime.timedelta(days=(day.weekday() + 1) % 7)


def berlin(instant):
    """`instant` in Berlin time by the EU rule (summer time from the last Sunday of March to the
    last Sunday of October, 01:00 UTC each), so no host needs time zone data."""
    utc = instant.astimezone(datetime.timezone.utc)
    start, end = (datetime.datetime.combine(_last_sunday(utc.year, m), datetime.time(1), datetime.timezone.utc)
                  for m in (3, 10))
    return utc.astimezone(CEST if start <= utc < end else CET)
RULING_WAIT_S = 120


def now():
    return datetime.datetime.now(datetime.timezone.utc)


def _number(text):
    return int(text) if str(text).strip().isdigit() else None


TEAM_COLORS = ("primary", "secondary", "accent")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")


def _last(href):
    return urlsplit(href).path.rstrip("/").rsplit("/", 1)[-1]


@register
class CtcAdminRole(Surface):
    """`season` (name, year, number, lineup_size, lobby_rules, tracks, pool [{label, category}]), `team` (season, name, short,
    drivers, colors {primary, secondary, accent}, logo), `match` (season, home, away, legs, matchday), `discord` (season, webhooks, roles,
    picks_channels, category), `register` (command), `match_channel` (match), `open_picks`
    (matchday), `approve_pick` (race), `publish` (match, outputs, teaser), `overlay` (race), `start_in` (race,
    minutes), `apply_lineup` (race, team)."""
    kind = "ctc_admin"
    needs_ctc = True
    service = "ctc"
    selectors = ctc_selectors.CTC
    page_scrolls = True
    path_args = {"team": ("logo",)}   # the loader resolves these against the scenario's folder

    @staticmethod
    def check_args(do, args, ctc):
        """The problem with a step's args that the scenario can show before the run, or None."""
        if do != "team":
            return None
        colors = args.get("colors") or {}
        if not (isinstance(colors, dict) and set(colors) <= set(TEAM_COLORS)
                and all(isinstance(v, str) and COLOR_RE.fullmatch(v) for v in colors.values())):
            return f"team: colors maps {', '.join(TEAM_COLORS)} to #rrggbb, not {colors!r}"
        team = next((t for t in (ctc or {}).get("teams", []) if t.get("short") == args.get("short")), {})
        if colors.get("primary") and team.get("color") and colors["primary"].lower() != team["color"].lower():
            return (f"team: colors.primary {colors['primary']} is not the colour of {team['short']} in [ctc] teams "
                    f"({team['color']}), which the sheet shows")
        logo = args.get("logo")
        if logo is not None and not os.path.isfile(logo):
            return f"team: logo {logo} is no file"
        return None

    def open(self):
        super().open()
        self.seasons, self.teams, self.phases, self.matchdays = {}, {}, {}, {}

    def saved(self):
        raise NotSaveable("CTC's state lives in its own instance")

    def do(self, action, args):
        if self.ctx.browser() is None:
            raise Unavailable(f"{self.kind} needs a browser: {self.ctx.browser_problem()}")
        if not getattr(self.ctx, "ctc_login", None):
            raise StepError("ctc_admin: the run has no CTC login (a scenario with [ctc] starts CTC)")
        return Role.do(self, action, args)

    def context_options(self):
        user, password = self.ctx.ctc_login
        return {"http_credentials": {"username": user, "password": password}}

    # -- pages ----------------------------------------------------------------
    def _go(self, path):
        builtin.PageRole.act_open(self, {"service": self.service, "path": path})
        self._errors(f"open {path.split('?')[0]}")

    def _errors(self, what):
        if self.shown(self.sel("error_title")):
            raise StepError(f"{what}: {self.text(self.sel('error_title'))}: {self.text(self.sel('error_message'))}")
        problems = [t for t in self.texts(self.sel("field_error")) if t]
        if problems:
            raise StepError(f"{what}: {'; '.join(problems)}")
        if self.shown(self.sel("flash_error")):
            raise StepError(f"{what}: {self.text(self.sel('flash_error'))}")

    def _submit(self, key, what, **values):
        loc = self.control(self.sel(key, **values), what)
        with self.timed("request", what):
            with self.pg.expect_navigation(timeout=SUBMIT_MS):
                self.point(loc).click(timeout=CONTROL_MS, no_wait_after=True)
        self._errors(what)

    def _href(self, key, what, **values):
        sel = self.sel(key, **values)
        return self.until(lambda: self.attr(sel, "href"), what, slow=None)

    def _season(self, season):
        if season in self.seasons.values():
            return season
        if season not in self.seasons:
            raise StepError(f"no season {season!r} made by this role (made: {', '.join(self.seasons) or 'none'})")
        return self.seasons[season]

    def _team(self, short):
        if short not in self.teams:
            raise StepError(f"no team {short!r} made by this role (made: {', '.join(self.teams) or 'none'})")
        return self.teams[short]

    @staticmethod
    def _text(args, key, what):
        value = args.get(key)
        if not isinstance(value, str) or not value.strip():
            raise StepError(f"{what}: {key} is required text, not {value!r}")
        return value

    # -- actions --------------------------------------------------------------
    def act_season(self, args):
        name = self._text(args, "name", "season")
        year, number = args.get("year"), args.get("number", 1)
        size, rules = args.get("lineup_size", 6), args.get("lobby_rules")
        tracks, pool = args.get("tracks", []), args.get("pool", [])
        if type(year) is not int or type(number) is not int or type(size) is not int:
            raise StepError(f"season: year, number and lineup_size are whole numbers, not {args!r}")
        if not isinstance(tracks, list) or not all(isinstance(t, str) and t.strip() for t in tracks):
            raise StepError(f"season: tracks is a list of track names, not {tracks!r}")
        if not isinstance(pool, list) or not all(isinstance(e, dict) and isinstance(e.get("label"), str)
                                                 and isinstance(e.get("category"), str) for e in pool):
            raise StepError(f"season: pool is a list of {{label, category}}, not {pool!r}")
        self._go("/admin/seasons/new")
        self.fill(self.sel("season_name"), name, "Name")
        self.fill(self.sel("season_year"), year, "Year")
        self.fill(self.sel("season_number"), number, "Number")
        self.fill(self.sel("lineup_size"), size, "Drivers per team")
        self._submit("save", f"save season {name}")
        sid = _last(self._href("season_link", f"season {name} in the list", label=f"{year} | #{number} | {name}"))
        self.seasons[name] = sid
        if rules:
            self._go(f"/admin/seasons/{sid}/edit")
            self.choose(self.sel("lobby_profile"), "Rules profile", value=rules)
            self._submit("save_lobby", "Save lobby rules")
        if tracks:
            self._go(f"/admin/seasons/{sid}/edit")
            for name in tracks:
                if not self.count(self.sel("track_box", name=name)):
                    raise StepError(f"season: the catalog has no track {name!r}")
                self.control(self.sel("track_box", name=name), f"track {name}").set_checked(True, timeout=CONTROL_MS)
            self._submit("add_tracks", "add the tracks to the season")
        if pool:
            self._go(f"/admin/seasons/{sid}/edit")
            self.choose(self.sel("pool_mode"), "Car pool mode", value="CATEGORY_POOL")
            self._submit("save_pool_mode", "Save pool mode")
            for entry in pool:
                self.fill(self.sel("pool_label"), entry["label"], "Entry label")
                self.choose(self.sel("pool_category"), "Required category", value=entry["category"])
                self._submit("save_pool_entry", f"save pool entry {entry['label']}")
            self._submit("freeze_pool", "Freeze complete pool")
        return {"season_id": sid}

    def act_team(self, args):
        sid = self._season(self._text(args, "season", "team"))
        name, short = self._text(args, "name", "team"), self._text(args, "short", "team")
        drivers = args.get("drivers", [])
        if not isinstance(drivers, list) or not all(isinstance(d, str) and d.strip() for d in drivers):
            raise StepError(f"team: drivers is a list of PSN IDs, not {drivers!r}")
        colors, logo = args.get("colors") or {}, args.get("logo")
        problem = self.check_args("team", args, None)
        if problem:
            raise StepError(problem)
        self._go("/admin/teams/new")
        self.fill(self.sel("team_name"), name, "Name")
        self.fill(self.sel("team_short"), short, "Short Name")
        self._submit("save", f"save team {short}")
        tid = _last(self._href("team_link", f"team {short} in the list", short=short))
        self.teams[short] = tid
        if colors:
            self._go(f"/admin/teams/{tid}/edit")
            for key, value in colors.items():
                self.fill(self.sel("team_" + key), value, f"{key.title()} color")
            self._submit("save", f"save the colours of {short}")
        if logo:
            self._go(f"/admin/teams/{tid}/edit")
            with self.timed("fill", "Logo file"):
                self.point(self.control(self.sel("team_logo"), "Logo file")).set_input_files(logo, timeout=CONTROL_MS)
            self._submit("upload_logo", f"upload the logo of {short}")
        self._go(f"/admin/seasons/{sid}/edit")
        self.choose(self.sel("add_team_select"), "Team to add", value=tid)
        self._submit("add_team", f"add {short} to the season")
        ids = []
        for psn in drivers:
            self._go("/admin/drivers/new")
            self.fill(self.sel("driver_psn"), psn, "PSN ID")
            self.fill(self.sel("driver_nickname"), psn, "Nickname")
            self._submit("save", f"save driver {psn}")
            did = _last(self._href("driver_link", f"driver {psn} in the list", psn=psn))
            self._go(f"/admin/drivers/{did}/edit")
            self.choose(self.sel("assign_season"), "Season", value=sid)
            self.choose(self.sel("assign_team"), "Team", value=tid)
            self._submit("assign", f"assign {psn} to {short}")
            ids.append(did)
        return {"team_id": tid, "driver_ids": ids}

    def act_race_scoring(self, args):
        """A race scoring as an admin enters it: each position through the points editor."""
        name = self._text(args, "name", "race_scoring")
        points = {"racePoints": args.get("race"), "qualiPoints": args.get("quali", [])}
        fastest = args.get("fastest_lap", 0)
        for arg, values in (("race", points["racePoints"]), ("quali", points["qualiPoints"]),
                            ("fastest_lap", [fastest])):
            if not isinstance(values, list) or not all(type(v) is int and v >= 0 for v in values):
                raise StepError(f"race_scoring: {arg} takes whole numbers from 0, not {values!r}")
        if not points["racePoints"]:
            raise StepError("race_scoring: race needs at least one position")
        self._go("/admin/race-scorings/new")
        self.fill(self.sel("scoring_name"), name, "Name")
        for kind, values in points.items():
            for n, value in enumerate(values, 1):
                self.click(self.sel("points_add", kind=kind), f"{kind}: + Add position")
                self.fill(self.sel("points_position", kind=kind, n=n), value, f"{kind}: Position {n}")
        self.fill(self.sel("fastest_lap"), fastest, "Fastest lap bonus points")
        self._submit("save_scoring", f"save race scoring {name}")
        return {"name": name, "race": points["racePoints"], "quali": points["qualiPoints"], "fastest_lap": fastest}

    def act_match_scoring(self, args):
        name = self._text(args, "name", "match_scoring")
        values = {k: args.get(k) for k in ("win", "draw", "loss")}
        if not all(type(v) is int and v >= 0 for v in values.values()):
            raise StepError(f"match_scoring: win, draw and loss are whole numbers from 0, not {values!r}")
        self._go("/admin/match-scorings/new")
        self.fill(self.sel("scoring_name"), name, "Name")
        for key, value in values.items():
            self.fill(self.sel("points_" + key), value, key.capitalize())
        self._submit("save_scoring", f"save match scoring {name}")
        return {"name": name}

    def act_match(self, args):
        """On the season's first match its REGULAR phase, which CTC made with the season, gets
        `legs` races per match; the matchday is made once; the match's legs come with it."""
        sid = self._season(self._text(args, "season", "match"))
        home, away = self._text(args, "home", "match"), self._text(args, "away", "match")
        hid, aid = self._team(home), self._team(away)
        legs, label = args.get("legs", 1), args.get("matchday", "Matchday 1")
        if type(legs) is not int or not 1 <= legs <= 12:
            raise StepError(f"match: legs is a whole number 1-12, not {legs!r}")
        if sid not in self.phases:
            self._go(f"/admin/seasons/{sid}")
            edit = urlsplit(self._href("edit_phase", "the season's Edit Phase link")).path
            self._go(edit)
            self.fill(self.sel("phase_legs"), legs, "Races per match")
            for key, arg, what in (("phase_race_scoring", "race_scoring", "Race scoring"),
                                   ("phase_match_scoring", "match_scoring", "Match scoring")):
                if args.get(arg) is not None:
                    self.choose(self.sel(key), what, label=self._text(args, arg, "match"))
            self._submit("save_phase", "Save Phase")
            self.phases[sid] = edit.split("/phases/", 1)[1].split("/", 1)[0]
        if (sid, label) not in self.matchdays:
            self._go(f"/admin/matchdays/new?seasonId={sid}")
            self.fill(self.sel("matchday_label"), label, "Label")
            self.fill(self.sel("matchday_sort"), sum(1 for s, _ in self.matchdays if s == sid), "Sort order")
            self._submit("save_matchday", f"save {label}")
            self.matchdays[(sid, label)] = _last(self._href("matchday_link", f"{label} in the list", label=label))
        mdid = self.matchdays[(sid, label)]
        self._go(f"/admin/matches/new?matchdayId={mdid}")
        self.choose(self.sel("home"), "Home team", value=hid)
        self.choose(self.sel("away"), "Away team", value=aid)
        self._submit("create_match", f"create {home} vs {away}")
        mid = _last(self._href("match_link", f"{home} vs {away} on the matchday", home=home, away=away))
        self._go(f"/admin/matches/{mid}")
        races = [_last(h) for h in self.pg.evaluate(LINKS_SCRIPT, self.sel("leg_links")) or [] if h]
        if not races:
            raise StepError(f"match {home} vs {away}: CTC lists no legs")
        return {"match_id": mid, "race_id": races[0], "race_ids": races, "ref": "match-" + mid,
                "matchday_id": mdid}

    def act_discord(self, args):
        """The guild, bot, match category, webhooks and forum channels on /admin/discord-config,
        each team's role on its team form and the private picks channel bindings. Channels and
        roles are names in the stand-in's guild."""
        guild = getattr(self.ctx, "discord_guild", None) or {}
        channels, roles = guild.get("channels", {}), guild.get("roles", {})
        hooks, team_roles = args.get("webhooks", {}), args.get("roles", {})
        picks, category = args.get("picks_channels", {}), args.get("category", "Matches")
        stewards = args.get("stewards")
        if stewards is not None and not (isinstance(stewards, dict) and isinstance(stewards.get("channel"), str)
                                         and isinstance(stewards.get("roles"), list) and stewards["roles"]
                                         and all(isinstance(r, str) for r in stewards["roles"])):
            raise StepError(f"discord: stewards is {{channel, roles}} by name, not {stewards!r}")
        if not guild:
            raise StepError("discord: the run knows no stand-in guild")
        for what, table in (("webhooks", hooks), ("roles", team_roles), ("picks_channels", picks)):
            if not isinstance(table, dict) or not all(isinstance(v, str) for v in table.values()):
                raise StepError(f"discord: {what} is a table of names, not {table!r}")
        unknown = ([f"webhook channel {k!r}" for k in hooks if k not in WEBHOOKS]
                   + [f"category {category!r}"] * (category not in channels)
                   + [f"role {r!r}" for r in team_roles.values() if r not in roles]
                   + [f"channel {c!r}" for c in picks.values() if c not in channels]
                   + ([f"channel {stewards['channel']!r}"] * (stewards["channel"] not in channels)
                      + [f"role {r!r}" for r in stewards["roles"] if r not in roles] if stewards else []))
        if unknown:
            raise StepError(f"discord: the stand-in's guild has no {', '.join(unknown)}")
        targets = {short: self._team(short) for short in (*team_roles, *picks)}
        sid = self._season(self._text(args, "season", "discord")) if picks else None
        self._go("/admin/discord-config")
        self.fill(self.sel("guild"), guild["id"], "Guild ID")
        self.fill(self.sel("bot_app"), guild["application_id"], "Bot Application ID")
        self.fill(self.sel("category"), channels[category], "Current Match Category ID")
        for channel, url in hooks.items():
            hook, channel_id = WEBHOOKS[channel]
            self.ctx.secrets.add(url)
            self.fill(self.sel(hook), url, f"{channel} webhook")
            if channel_id:
                self.fill(self.sel(channel_id), channels[channel], f"{channel} channel ID")
        if stewards:
            self.fill(self.sel("stewards_channel"), channels[stewards["channel"]], "Stewards parent channel ID")
            self.fill(self.sel("staff_roles"), ",".join(roles[r] for r in stewards["roles"]),
                      "Stewards and management role IDs")
        self._submit("save", "save the Discord configuration")
        for short, role in team_roles.items():
            self._go(f"/admin/teams/{targets[short]}/edit")
            if self.count("select" + self.sel("team_role")):
                self.choose(self.sel("team_role"), "Discord role", value=roles[role])
            else:
                self.fill(self.sel("team_role"), roles[role], "Discord Role ID")
            self._submit("save", f"save {short}'s role")
        for short, channel in picks.items():
            self._go("/admin/discord-config/picks")
            self.choose(self.sel("pick_season"), "Season", value=sid)
            self.choose(self.sel("pick_team"), "Team", value=targets[short])
            self.fill(self.sel("pick_channel"), channels[channel], "Private text channel ID")
            self._submit("save_binding", f"bind {short} to {channel}")
        return {"saved": True}

    def act_register(self, args):
        command = args.get("command")
        if command not in COMMANDS:
            raise StepError(f"register: command is one of {', '.join(COMMANDS)}, not {command!r}")
        self._go("/admin/discord-config/picks")
        self._submit("register", f"Register /{command}", command=command)
        return {"registered": command}

    def act_match_channel(self, args):
        match = self._text(args, "match", "match_channel").removeprefix("match-")
        self._go(f"/admin/matches/{match}")
        self._submit("create_channel", "Create Discord Channel")
        shown = self.until(lambda: re.search(r"\d{5,}", self.text(self.sel("channel_id"))), "the channel ID")
        return {"channel": shown.group(0)}

    def act_open_picks(self, args):
        matchday = self._text(args, "matchday", "open_picks")
        self._go(f"/admin/matchdays/{matchday}/edit-pairings")
        self.control(self.sel("picks_open"), "Open picks for this matchday").set_checked(True, timeout=CONTROL_MS)
        self._submit("save_pairings", "Save picks settings and event window")
        return {"open": self.text(self.sel("picks_state")) == "Open"}

    def act_approve_pick(self, args):
        race = self._text(args, "race", "approve_pick")
        self._go(f"/admin/matchday-picks/{race}")
        self.choose(self.sel("pick_action"), "Decision", value="APPROVE")
        self.fill(self.sel("pick_reason"), args.get("reason") or "Approved.", "Decision reason")
        revision = self.attr(self.sel("pick_revision"), "value")
        self._submit("save_decision", "Save review decision")
        return {"approved": int(revision) if revision and revision.isdigit() else revision}

    def act_pick_review(self, args):
        """The race's pick review: each field's stored and approved value and the confirmed publication."""
        race = self._text(args, "race", "pick_review")
        self._go(f"/admin/matchday-picks/{race}")
        rows = [dict(r, same=r["same"] == "Same")
                for r in self.pg.evaluate(PICK_COMPARISON_SCRIPT, self.sel("pick_comparison")) or []]
        lines = self.texts(self.sel("pick_publication"))
        versions = [int(m.group(1)) for m in map(VERSION.match, lines) if m]
        return {"comparison": rows, "state": lines[0] if lines else None,
                "version": versions[0] if versions else None, "published": self.texts(self.sel("pick_published_fields"))}

    def act_publish(self, args):
        """The named `outputs` of the match page; the match preview saves its `teaser` first."""
        match = self._text(args, "match", "publish").removeprefix("match-")
        outputs, known = args.get("outputs"), dict((what, key) for key, what in POSTS)
        if not isinstance(outputs, list) or not outputs or any(o not in known for o in outputs):
            raise StepError(f"publish: outputs is a list of {', '.join(known)}, not {outputs!r}")
        if "match preview" in outputs:
            teaser = self._text(args, "teaser", "publish")
            self._go(f"/admin/matches/{match}/edit")
            self.fill(self.sel("teaser"), teaser, "Discord teaser")
            self._submit("save_match", "save the match")
        for what in outputs:
            self._go(f"/admin/matches/{match}")
            self._submit(known[what], f"Post {what}")
        return {"posted": list(outputs)}

    def _draft(self, race):
        self._go("/admin/racecast")
        self._go(self._href("draft_review", f"the racecast draft of race {race}", race=race))

    def act_review_draft(self, args):
        """The race's racecast draft in CTC's results editor: the prefilled rows and CTC's notes."""
        self._draft(self._text(args, "race", "review_draft"))
        rows = [dict(r, position=_number(r["position"]), quali=_number(r["quali"]))
                for r in self.pg.evaluate(RESULT_ROWS_SCRIPT, self.sel("result_rows")) or []]
        teams = {}
        for r in rows:
            teams.setdefault(r["team"], []).append(r["driver"])
        return dict({"rows": rows, "teams": {t: sorted(d) for t, d in teams.items()},
                     "notes": self.texts(self.sel("draft_notes"))}, **self._totals())

    def _totals(self):
        """The editor's team totals as shown, and home and away by the editor's marks: it
        lists the teams in the order their first row appears, not home first."""
        text = self.text(self.sel("team_totals"))
        home, away = self.text(self.sel("total_home")), self.text(self.sel("total_away"))
        if not (TOTAL.fullmatch(home or "") and TOTAL.fullmatch(away or "")):
            raise StepError(f"the results editor shows no home and away totals: {text!r}")
        return {"totals": text, "home": int(home), "away": int(away)}

    def act_save_draft(self, args):
        self._draft(self._text(args, "race", "save_draft"))
        self._submit("save_results", "Save Results")
        return {"saved": True}

    def act_publish_scores(self, args):
        """The match page's Post Provisional Scores or Post Match Results (`kind` final)."""
        match = self._text(args, "match", "publish_scores").removeprefix("match-")
        kind = args.get("kind")
        if kind not in SCORES:
            raise StepError(f"publish_scores: kind is provisional or final, not {kind!r}")
        self._go(f"/admin/matches/{match}")
        self._submit(SCORES[kind], f"Post {kind} scores")
        return {"posted": kind}

    def act_matchday_settings(self, args):
        """The matchday page's Post Matchday Schedule: the graphic and announcement with every start."""
        matchday = self._text(args, "matchday", "matchday_settings")
        self._go(f"/admin/matchdays/{matchday}")
        self._submit("post_schedule", "Post Matchday Schedule")
        return {"posted": "matchday schedule"}

    def act_pairings(self, args):
        """The matchday page's Post Matchday Pairings: the Matchups graphic racecast loads with the event."""
        matchday = self._text(args, "matchday", "pairings")
        self._go(f"/admin/matchdays/{matchday}")
        self._submit("post_pairings", "Post Matchday Pairings")
        return {"posted": "matchday pairings"}

    def act_power_rankings(self, args):
        """Power Rankings' Download PNG for the season `year` and `number`, in the initial rating order:
        CTC keeps the graphic for racecast."""
        year, number = args.get("year"), args.get("number", 1)
        if type(year) is not int or type(number) is not int:
            raise StepError(f"power_rankings: year and number are whole numbers, not {args!r}")
        self._go(f"/admin/tools/power-rankings?year={year}&number={number}")
        loc = self.control(self.sel("download_rankings"), "Download PNG")
        with self.timed("request", "Download PNG"):
            with self.pg.expect_download(timeout=SUBMIT_MS) as download:
                self.point(loc).click(timeout=CONTROL_MS)
        return {"downloaded": download.value.suggested_filename}

    def act_overlay(self, args):
        """The race page's Generate Overlay Graphic: the HUD overlay racecast loads with the event."""
        race = self._text(args, "race", "overlay")
        self._go(f"/admin/races/{race}")
        self._submit("generate_overlay", "Generate Overlay Graphic")
        return {"generated": "overlay"}

    def act_start_in(self, args):
        """The race starts `minutes` from now. The form converts the browser's local time to the
        UTC instant CTC stores; the result is that stored start, read back."""
        race, minutes = self._text(args, "race", "start_in"), args.get("minutes")
        if type(minutes) not in (int, float) or minutes <= 0:
            raise StepError(f"start_in: minutes is a number above 0, not {minutes!r}")
        self._go(f"/admin/races/{race}/edit")
        self.fill(self.sel("race_start"), self.pg.evaluate(LOCAL_TIME_SCRIPT, minutes), "Date & Time")
        self._submit("save_race", "Save Race")
        self._go(f"/admin/races/{race}/edit")
        stored = self.attr(self.sel("race_start"), "data-utc-time")
        if not stored:
            raise StepError("start_in: CTC shows no start for the race")
        start = datetime.datetime.fromisoformat(stored).astimezone(datetime.timezone.utc)
        return {"start": start.isoformat(), "minutes_ahead": round((start - now()).total_seconds() / 60, 1)}

    def act_incident_window(self, args):
        """Reporting for the match opens until the first whole minute `minutes` from now; the
        form takes that deadline in Berlin time with its UTC offset."""
        match, minutes = self._text(args, "match", "incident_window"), args.get("minutes")
        if type(minutes) not in (int, float) or minutes <= 0:
            raise StepError(f"incident_window: minutes is a number above 0, not {minutes!r}")
        due = now() + datetime.timedelta(minutes=minutes)
        due = due.replace(second=0, microsecond=0) + (datetime.timedelta(minutes=1) if due.second or due.microsecond
                                                      else datetime.timedelta())
        berlin_due = berlin(due)
        self._go(f"/admin/matches/{match}/incidents")
        if self.count(self.sel("incident_bind")):
            self._submit("incident_bind", "Bind pairing")
        self.fill(self.sel("incident_deadline"), berlin_due.strftime("%Y-%m-%dT%H:%M"), "Reporting deadline")
        offset = berlin_due.strftime("%z")
        self.fill(self.sel("incident_offset"), f"{offset[:3]}:{offset[3:]}", "Berlin UTC offset")
        self._submit("incident_open", "Open reporting")
        return {"deadline": due.isoformat(), "state": self.text(self.sel("incident_state"))}

    def act_rule(self, args):
        """The stewards' ruling on the case `party` reported for the match: once the case's
        thread is delivered, the text is saved as a draft version and published."""
        match, party = self._text(args, "match", "rule"), self._text(args, "party", "rule")
        text, timeout = self._text(args, "text", "rule"), args.get("timeout", RULING_WAIT_S)
        self._go(f"/admin/matches/{match}/incidents")
        case = urlsplit(self._href("case_link", f"the case {party} reported", party=party)).path

        def shows(key, want):
            self._go(case)
            return self.text(self.sel(key)).startswith(want)
        self.until(lambda: shows("thread_state", "SENT"), f"the case thread of {party}'s report", timeout=timeout,
                   slow=None)
        self.fill(self.sel("ruling_text"), text, "Public ruling text")
        self._submit("save_ruling", "Save draft version")
        self._submit("publish_ruling", "Publish saved ruling version")
        self.until(lambda: shows("ruling_state", "Published version"), f"the ruling on {party}'s report",
                   timeout=timeout, slow=None)
        return {"case": self.text(self.sel("case_reference")), "ruling": self.text(self.sel("ruling_state"))}

    def act_move_back(self, args):
        """The race's results editor moves `driver` back by `places`; the drivers it passes move up one."""
        race, driver, places = self._text(args, "race", "move_back"), self._text(args, "driver", "move_back"), args.get("places", 1)
        if type(places) is not int or places < 1:
            raise StepError(f"move_back: places is a whole number from 1, not {places!r}")
        self._go(f"/admin/races/{race}/results")
        rows = {r["driver"]: _number(r["position"]) for r in self.pg.evaluate(RESULT_ROWS_SCRIPT, self.sel("result_rows")) or []}
        if rows.get(driver) is None:
            raise StepError(f"move_back: the results show no position for {driver}")
        start = rows[driver]
        passed = sorted((p, d) for d, p in rows.items() if p is not None and start < p <= start + places)
        if len(passed) != places:
            raise StepError(f"move_back: {driver} has fewer than {places} placed drivers behind")
        for p, d in passed:
            self.fill(self.sel("result_position", driver=d), p - 1, f"{d}'s position")
        self.fill(self.sel("result_position", driver=driver), start + places, f"{driver}'s position")
        self._submit("save_results", "Save Results")
        return self.act_results({"race": race})

    def act_results(self, args):
        """The race's stored results as the results editor shows them."""
        self._go(f"/admin/races/{self._text(args, 'race', 'results')}/results")
        rows = [dict(r, position=_number(r["position"]), quali=_number(r["quali"]))
                for r in self.pg.evaluate(RESULT_ROWS_SCRIPT, self.sel("result_rows")) or []]
        return dict({"rows": rows}, **self._totals())

    def act_apply_lineup(self, args):
        race = self._text(args, "race", "apply_lineup")
        team = self._team(self._text(args, "team", "apply_lineup"))
        self._go(f"/admin/matchday-lineups/{race}/{team}")
        self._submit("apply_revision", f"apply {args['team']}'s lineup")
        return {"status": self.text(self.sel("lineup_status")), "drivers": self.texts(self.sel("applied_lines"))}
