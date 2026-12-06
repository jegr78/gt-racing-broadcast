# CTC matchday simulation (racecast side) implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** One command plays a complete CTC regular-season matchday, single leg, 6 vs 6, against a local CTC simulation instance and racecast's event simulation, fails on the first expectation or cross-station number that does not hold, and in a record run produces the walkthrough film.

**Architecture:** The event simulation gains an optional CTC part. Before the stack starts, a CTC prelude resets and starts the CTC simulation instance from a local ctc-manager checkout (`sim/ctc-sim.sh`). Through its admin pages it restores the catalog archive and issues a racecast key, so the relay starts with CTC as its league service (`RACECAST_SIM_LEAGUE_SERVICE_URL`/`_KEY`). Two new page roles act in the scenario: the CTC admin (HTTP Basic, CTC's own pages) and one Discord-view role per stand-in member. The relay's result export gains an automatic status follow-up, so CTC's graphic arrives without a click. The matchday scenario lives outside the bundled scenarios, because the hosted runner has no CTC. A bundled `sprint.toml` covers the CTC-free part: twelve one-driver cars, qualifying from telemetry, pit stops with tyre changes and a scripted finishing gap.

**Tech Stack:** Python 3 stdlib (relay, tools), Playwright Python (page roles), TOML scenarios, tests as runnable stdlib scripts under `tests/`.

**Spec:** ctc-manager repository, `docs/superpowers/specs/2026-12-06-matchday-simulation-design.md` (owner-approved 2026-12-06). The CTC side is merged (ctc-manager #496, #498). Read with it:
- here: root `CLAUDE.md`, `tools/CLAUDE.md` (sections "Simulated league service", "Event simulation engine", "Role drivers", the film), `docs/crew-roles.md`, `src/docs/design/league-service.md`, `src/scripts/CLAUDE.md` (league service);
- in ctc-manager: `sim/README.md`, `sim/discord_standin/view/index.html` and `view.js` for the test ids, and the CLAUDE.md paragraphs "racecast league service", "Discord lineups", "Incident reporting" and "Confidential picks".

## Global Constraints

From racecast's CLAUDE.md:
- Shipped code is edited under `src/` only; `tools/` is maintainer tooling. English only in code, docs and UI text.
- Outbound HTTP from `src/` goes through `src/scripts/http_util.py`.
- Tests are stdlib scripts (`def t_...()`, `python3 tests/test_x.py`) that run on any machine and in CI, including Windows. No real IPs, machine paths or environment-specific values.
- Run `python3 tools/lint.py` after every Python change. `python3 tools/run-tests.py` is the full suite.
- argparse help text stays ASCII. Every text-mode `subprocess` under `src/` passes `errors="replace"`.
- "Never invent domain rules or crew conventions." Read `docs/crew-roles.md` before writing a step order.
- A CTC match is a **solo commentary** broadcast (profile kind `solo`, template `commentary`), not an endurance event. Qualifying and race run directly one after the other in **one** event: the event is not stopped and restarted in between, so the league reference is loaded once. (Owner, 2026-12-06. The endurance convention of a separate qualifying event does not apply.)
- The relay's qualifying mode is the only source of CTC's qualifying positions. In a solo event the Director switches it on for the GT7 qualifying session and back to race before the race session (Task 10).
- A changed UI surface refreshes its wiki screenshot in the same change.
- Do not edit `tools/event-sim/` while a `--repeat` set runs.
- PR titles are Conventional Commits (the `pr-title-lint` workflow checks them).

From the spec (verbatim where quoted):
- "Every action a person takes in a browser is taken through that browser with Playwright". "Only what a machine does in reality is injected directly: GT7 telemetry from the drivers' senders and the lobby events of the host's game."
- Anti-goals: no scripted real Discord accounts; no state set "through the database or a test-only shortcut where a page or command exists"; "A green run while a number differs between two stations."
- The simulation "must not touch the bot lab (`~/.ctc-manager-test`), the box or the Playground guild". CTC runs only as Compose project `ctc-sim` on `127.0.0.1:9096`, and the stand-in runs on `127.0.0.1:8790`.
- Follow-up: "while its last answer for a race is `pending` or carries no `graphic_url`, it repeats `GET /v1/result` every 5 seconds, and stops once the status is `stored` with a graphic, or after 15 minutes." racecast "still never puts a league graphic on air by itself".
- Contract: "a later status answer may add `graphic_url` and that racecast asks again for it."
- Every service URL uses `127.0.0.1`, never `localhost`. CTC builds `graphic_url` from the request's context path, and `league_service.same_origin` compares scheme, host and port.
- The matchday scenario is a maintainer run on the Mac, not in CI. Its `max_minutes` stays at or below 120.

## Rulings made while planning

- **`/incidents` registration.** CTC has a page button for `/picks`, `/lineup` and `/stats`. `/incidents` is registered by the documented operator procedure (ctc-manager `docs/operations/discord-integration.md`, rollout checklist), which has no page. The scenario does exactly that through an `api` step against the stand-in's application command route. It is the run's only non-page human step. Cost if wrong: the owner wants a CTC button, a small ctc-manager follow-up, and this step then becomes a page step.
- **Prelude.** The catalog restore and the racecast key are a prelude before the stack, not filmed steps. The relay reads its league settings from its own environment, so the key must exist before the relay starts. Both still go through CTC's pages, in a short unrecorded Playwright session. Cost if wrong: the film lacks the key issuing; a later chapter can show `/admin/racecast` with the key masked.
- **One name table.** `[ctc] teams` in the scenario is the only place driver names appear. The CTC setup steps and the racecast roster both derive from it, because CTC matches PSN IDs exactly and a mismatch silently withholds the graphic.
- **Selectors.** The CTC and stand-in pages do not ship here, so their selectors live in `tools/event-sim/roles/ctc_selectors.py`. A test checks them against the ctc-manager checkout's templates when `RACECAST_SIM_CTC_CHECKOUT` names one and skips otherwise. The existing shipped-page selector test stays unchanged.
- **Race start time.** The admin sets the race start to now plus 65 minutes in the race editor right before the lineup chapter, not at season creation, so lineups are open and before their deadline. The matchday opens picks without a pick deadline, so the pick step has no cutoff race.

## Owner decisions after the first draft (2026-12-06)

- A CTC match is a solo commentary event. The GT7 lobby host runs the sessions in the order set in the lobby settings (Practice, Qualifying, Race). GT7 keeps the qualifying result and sets the grid at the race start; after a qualifying problem (a DC) the host enters the grid by hand in GT7 before the race. Race Control uses the standings to check that the grid is right.
- CTC takes qualifying positions only from live calls in qualifying mode (`RacecastQualifyingMemory`), and its scoring awards qualifying points. So the crew switches racecast to **qualifying mode and back within the solo event** (owner's choice over "starting grid as qualifying order" and "admin enters them by hand"). The relay refuses that in solo today (`set_mode`: "not available in solo mode") and the Director Panel hides the switch in solo. Task 10 adds it before Task 3.

## Review Focus

1. CTC answers `pending` with a `graphic_url` until the admin saves. The follow-up must download the PNG once per distinct URL, not every 5 s, and still show "Stored in CTC Manager" once saved. Task 1 pins this.
2. A follow-up GET that fails (CTC restarting, 401 after a key revocation) must not turn a `sent` result into `failed`, must not start the send retries and must end after 15 minutes. Task 1 pins this.
3. A resend, a Director race change or Stop event during a follow-up must end the old follow-up, and no graphic of the old race may be staged under the new race. Task 1 pins this.
4. A port 9096 or 8790 held by anything other than this run's `ctc-sim` project (the bot lab, the root Compose project) must make the prelude refuse before it resets anything. Task 2 pins this.
5. Off-machine requests from CTC or stand-in pages (`discord.com` links, web fonts) are blocked and counted once per host as a soft finding, never a hard page error, and the run lists them. Task 6 pins this.

---

### Task 1: Automatic result-status follow-up and the contract sentence

**Files:**
- Modify: `src/scripts/league_result.py` (Exporter, `_file_answer`)
- Modify: `tools/event-sim/fakes/league_sim.py` (late graphic mode)
- Modify: `src/docs/design/league-service.openapi.yaml` (`ResultStatus.graphic_url` description), `src/docs/design/league-service.md` ("Result"), `src/scripts/CLAUDE.md` (league service), root `CLAUDE.md` (league service bullet), `tools/CLAUDE.md` ("Simulated league service")
- Test: `tests/test_league_result.py`, `tests/test_league_sim.py`

**Interfaces:**
- Produces: `league_result.FOLLOW_UP_S = 5.0`, `league_result.FOLLOW_UP_MAX_S = 900.0`. `Exporter` keeps `self._follow = {(ref, race): {"until": t, "next": t}}`, served by the existing `step()` loop through `refresh()`. The status record gains `graphic_src` (the URL the staged graphic came from).
- Produces: `LeagueSim(graphic_after=N, stored_after=M)` and CLI `--graphic-after N --stored-after M`: the first N status answers carry no `graphic_url`, the first M answer `pending`.

- [ ] **Step 1: Write the failing tests** in `tests/test_league_result.py`, with the injected clock and `league_sim` (as the existing send tests do):
  - `t_a_pending_answer_is_asked_again_every_5_s_until_stored_with_a_graphic`: `graphic_after=2, stored_after=3`. After the send, advancing the clock by 5 s per `step()` gives exactly three `result-status` calls (`calls(call="result-status")`), the status turns `stored` with `graphic` set, and a further 60 s adds no call.
  - `t_the_follow_up_downloads_one_graphic_per_url`: `graphic_after=0, stored_after=4`. Five status answers give exactly one `graphic` call. `graphic_src` equals the URL.
  - `t_the_follow_up_ends_after_15_minutes`: a service that always answers `pending` without a graphic. No call after `FOLLOW_UP_MAX_S`, and the record's `state` stays `sent`.
  - `t_a_failed_follow_up_keeps_the_result_sent`: `answer("call:result-status", 503)`. Then `state == "sent"`, the send job queue is empty (`status()["queued"] == []`), and the follow-up asks again 5 s later.
  - `t_a_resend_or_race_change_ends_the_old_follow_up`: a follow-up for `leg-1`, then `set_race("leg-2")`. No further `leg-1` call. Then `resend()` starts exactly one follow-up for the resent race. After `league_service.clear` (Stop event) no call at all.
  - `t_a_relay_restart_does_not_resume_a_follow_up`: a new `Exporter` over the same runtime dir after `arm()` makes no status call.
- [ ] **Step 2:** Run `python3 tests/test_league_result.py`. Expected: the new tests fail (no follow-up exists), the old ones pass.
- [ ] **Step 3: Implement.** After `send()` or `refresh()` returns, the exporter schedules or ends the follow-up from the answer: it continues while `status == "pending"` or `graphic_url` is empty. `_file_answer` fetches a graphic only when `answer["graphic_url"] != old.get("graphic_src")`. A failed follow-up GET logs at INFO without the key and keeps `state`. `set_race`, `resend`, `_advance` and a cleared event file drop every follow-up of another `(ref, race)`. Add `graphic_after`/`stored_after` to `league_sim` with `tests/test_league_sim.py` cases for both counters.
- [ ] **Step 4:** Run `python3 tests/test_league_result.py`, `python3 tests/test_league_sim.py`, `python3 tests/test_league_service.py` and `python3 tools/lint.py`. Expected: all pass, lint clean.
- [ ] **Step 5: Docs.**
  - openapi: `graphic_url` gets "May be absent while the service renders; a later `GET /v1/result` may add it, and racecast asks again every 5 s while the status is `pending` or has no `graphic_url`, for at most 15 minutes."
  - `league-service.md` "Result": replace "a refresh action in the Control Center asks the service again" with the automatic follow-up; the action stays for a later look.
  - Update the two CLAUDE.md files and `tools/CLAUDE.md`.
  - The Control Center hint text is unchanged, so no screenshot is due. If it changes, refresh `cc-*.png`.
- [ ] **Step 6: Commit** `feat(league): ask the league service again until the result is stored with its graphic`.

### Task 2: CTC prelude and the stack seam

**Files:**
- Create: `tools/event-sim/ctc.py` (`CtcInstance`)
- Modify: `tools/event-sim/scenario.py` (`[ctc]` table), `tools/event-sim/stack.py` (prelude before the relay, `urls["ctc"]`, `urls["discord"]`, league env), `tools/event-sim/event_sim.py` (`--ctc-checkout`), `tools/event-sim/engine.py` (secrets)
- Test: `tests/test_event_sim_ctc.py` (new), `tests/test_event_sim_engine.py` (scenario load)

**Interfaces:**
- Scenario `[ctc]`:
  - `checkout_env = "RACECAST_SIM_CTC_CHECKOUT"` (fixed name; the path comes from `--ctc-checkout` or that variable, never from the file);
  - `catalog = "~/.ctc-sim/catalog-seed.zip"` (default; expanded at run time);
  - `teams = [{name, short, drivers = [6-12 PSN IDs]}]`, exactly two teams.
  
  A scenario with `[ctc]` derives the roster: `cars` = the driver count; each car's entry is `"<short> <n>"` and its driver the PSN ID. Setting `cars` or `[[event.entries]]` beside `[ctc]` is refused at load.
- `CtcInstance(checkout, run=subprocess.run, ports=ports.pids_on_port, browser_factory=...)` with:
  - `check()`: raises `CtcError` naming the holder when 9096 or 8790 is held by anything but Compose project `ctc-sim`;
  - `prelude()`: `ctc-sim.sh reset`, then `up`, then `password` (from stdout, never argv or logs). Then, through `/admin/backup` with HTTP Basic, it imports the catalog archive. Through `/admin/racecast` it issues a key labelled `Test-Profile Simulation`. It returns `CtcSession(url="http://127.0.0.1:9096", discord="http://127.0.0.1:8790", password, key)`;
  - `stop()`: `ctc-sim.sh down` (keeps data for a look after the run).
- `Stack` with a CTC session: no `league_sim`. The env has `RACECAST_SIM_LEAGUE_SERVICE_URL=http://127.0.0.1:9096/racecast` and `_KEY=<key>`. `ctx.url("ctc")` and `ctx.url("discord")` work, and `ctx.secrets` holds the password and key.

- [ ] **Step 1: Write the failing tests** in `tests/test_event_sim_ctc.py`. Fake `run`, ports and browser; no CTC needed.
  - `t_a_foreign_holder_of_9096_is_refused_before_any_reset`: a holder outside `ctc-sim` makes `check()` raise with the PID, and `run` saw no `reset`.
  - `t_the_prelude_runs_reset_up_password_in_order_and_keeps_the_password_off_argv`: recorded argv lists are `[..., "reset"]`, `[..., "up"]`, `[..., "password"]`. No argv contains the password.
  - `t_the_key_and_password_are_run_secrets`: after `Stack` takes the session, `ctx.scrub("x " + key)` holds no key.
  - `t_a_ctc_scenario_derives_its_roster_from_the_teams_table`: two teams of six give 12 entries, `"ALF 1"` with driver `Test_Alpha_1`.
  - `t_cars_beside_ctc_is_refused_at_load`: `scenario.load` raises naming `cars`.
  - `t_the_checkout_comes_from_the_flag_or_env_only`: without both, `--check` passes and a real run exits 2 with "no ctc-manager checkout".
- [ ] **Step 2:** Run `python3 tests/test_event_sim_ctc.py`. Expected: fails on import (`ctc` missing).
- [ ] **Step 3: Implement** `ctc.py` and the scenario, stack and engine changes. The Playwright part of the prelude uses its own headless Chromium with `http_credentials`, not `ctx.browser()`, so it is never recorded. The key is read from the page's one-time key field and never printed.
- [ ] **Step 4:** Run `python3 tests/test_event_sim_ctc.py`, `python3 tests/test_event_sim_engine.py` and `python3 tools/lint.py`. Expected: pass.
- [ ] **Step 5: Live check** (Mac). Run `python3 tools/event-sim/event_sim.py --scenario tools/event-sim/ctc/probe.toml --ctc-checkout ../ctc-manager --out OUT`. The probe has one `api` step that loads a reference unknown to CTC and expects the relay's league status error "unknown reference" (`relay.get('/status')` league block). Expected: exit 0. `/sim/log` (stand-in) has no call. CTC holds the restored catalog.
- [ ] **Step 6: Commit** `feat(event-sim): run a CTC simulation instance as the league service`.

### Task 3: Sprint lobby

**Files:**
- Modify: `tools/event-sim/roles/drivers.py`, `tools/event-sim/drive.py` (`hold_gap`), `tools/event-sim/scenario.py` (`[[event.entries]]`)
- Modify: `tools/event-sim/stack.py` and `tools/event-sim/scenario.py` (`[event] profile = "solo-commentary"`: the stack copies that committed profile into the app home instead of `demo`; without the key it stays `demo`)
- Create: `tools/event-sim/scenarios/sprint.toml`; add `sprint` to `.github/workflows/event-sim.yml` options
- Test: `tests/test_event_sim_drive.py`, `tests/test_event_sim_roles.py`

**Interfaces:**
- `[[event.entries]]` gives `{entry, driver}` per car, 1 to 15, entries unique. It replaces `drive.roster(cars)` and the per-stint `driver_name` for a one-stint event. `[ctc]` (Task 2) writes the same structure.
- `[event] profile`: `demo` (default) or `solo-commentary`. A solo run has no A/B feeds, Schedule or Qualifying tab, so steps that need them are refused at load for a solo scenario.
- `drivers.race_session` (order: a list of entries or `"qualifying"`): GT7 moves the same room from qualifying to its race session; every car stands on the grid in that order with lap 0 and waits for `start`. Result `{order}`.
- `drivers.hold_gap` (args `entry`, `behind`, `seconds`): from now until `chequer`, the car keeps `seconds` behind `behind` on the relay's line and never overtakes it. Result `{entry, behind, seconds}`.
- Already present and used as is: `register` with `segment = "Qualifying"` and `start = "flying"`, `pit` (entry, seconds), Race Control `compound` (entry, code), producer `start_event` with `qualifying`, the director's `end_part`.

- [ ] **Step 1: Write the failing tests.**
  - `t_hold_gap_keeps_the_car_behind_within_half_a_second` (`test_event_sim_drive.py`, synthetic clock): after 3 laps the time gap at the line is `seconds ± 0.5`, and the order never flips.
  - `t_entries_name_each_car_and_its_driver` (`test_event_sim_roles.py`): `register` posts `{"entry": "ALF 1", "name": "Test_Alpha_1"}`.
- [ ] **Step 2:** Run both files. Expected: the new tests fail.
- [ ] **Step 3: Implement**, then write `sprint.toml`: 12 entries, `stints = 1`, `qualifying_part = true`. The chapters, in order:
  1. One solo commentary event with a picked track layout. Practice laps in the lobby. The director's `mode` switches to `qualifying`; the cars drive flying laps; expect `relay.get('/qualifying/data')` to hold a time for each of the 12 entries.
  2. The director's `mode` switches back to `race`. `drivers.race_session` (order: the qualifying order) starts GT7's race session in the same room with the cars on the grid, lap counter at 0. Race Control's Starting grid box lists that order with source `Qualifying`; then Race Control's `race_start`.
  3. Two `pit` stops, each followed by Race Control `compound` to `RM`.
  4. `hold_gap` (entry `ALF 3`, behind `BRV 2`, 3.0 s) from lap 2.
  5. `chequer`. Expect `race.state == 'finished'` and the classification has `ALF 3` directly behind `BRV 2` with `0 < gap < 5`.
- [ ] **Step 4:** Run the tests above, `python3 tests/test_event_sim_workflow.py` and `python3 tools/event-sim/event_sim.py --scenario sprint --out OUT --no-skips`. Expected: tests pass, run exit 0.
- [ ] **Step 5: Commit** `feat(event-sim): a sprint lobby with twelve one-driver cars, qualifying and a held gap`.

### Task 4: CTC admin page role

**Files:**
- Create: `tools/event-sim/roles/ctc.py` (`CtcAdminRole`, kind `ctc_admin`), `tools/event-sim/roles/ctc_selectors.py`
- Test: `tests/test_event_sim_ctc_roles.py`

**Interfaces:**
- `ctc_admin` opens `ctx.url("ctc")` in its own context with `http_credentials` (user `admin`, the session password). The context blocks every non-loopback request (counted, see Task 6).
- Actions, each through CTC's labelled controls and returning a dict:

| Action | Page | Result |
|---|---|---|
| `season` (name, year, lineup_size, lobby_rules, pool: {label, category}) | `/admin/seasons` and the pool editor, freeze | `season_id` |
| `team` (season, name, short, drivers) | `/admin/teams`, `/admin/drivers` | `team_id`, `driver_ids` |
| `match` (season, home, away) | phase, matchday, match | `match_id`, `race_id`, `ref` (`match-<uuid>`) |
| `discord` (guild, webhooks {channel: url}, roles {team: role id}, picks_channels {team: channel id}) | `/admin/discord-config`, `/admin/discord-config/picks` | `saved` |
| `register` (command: picks or lineup) | `/admin/discord-config/picks` buttons | `registered` |
| `match_channel` (match) | match page | `channel` |
| `open_picks` (matchday) | `/admin/pick-windows` | `open` |
| `approve_pick` and `publish` (race, outputs) | `/admin/matchday-picks`, `/admin/pick-publications` | the setup fields `{track, car, tyres, weather, ...}` |
| `matchday_settings` (matchday) | matchday publish | `posted` |
| `start_in` (race, minutes) | race editor | `start` (ISO) |
| `apply_lineup` (race, team) | `/admin/matchday-lineups` | `drivers` |
| `review_draft` (race) | `/admin/races/{id}/results?draft=` | `{rows, home, away}` |
| `save_draft` (race) | same page | `saved` |
| `publish_scores` (match, kind: provisional or final) | match page | `posted` |
| `incident_window` (match, minutes) | match incident binding and deadline | `deadline` |
| `rule` (case, decision, text) | `/admin/incidents/{reportId}`, save and publish | `published` |
| `move_back` (race, driver, places) | results editor, save | `{rows, home, away}` |

- Selector tokens in `ctc_selectors.py` name labels and roles, not CSS paths. Exact page paths and labels come from the checkout's templates. That is the builder's reading, not a guess.

- [ ] **Step 1: Write the failing tests** with a fake page (the pattern of `t_a_role_opens_its_own_page_with_its_token`):
  - `t_ctc_admin_logs_in_with_context_credentials_never_typed`: no `fill` of the password, and `new_context` got `http_credentials`.
  - `t_every_ctc_selector_names_a_label_in_the_checkouts_templates`: skipped without `RACECAST_SIM_CTC_CHECKOUT`, else every token is found under `src/main/resources/templates/admin/`.
  - `t_a_ctc_validation_error_is_a_step_error_with_its_text`: a page showing `.field-error` text fails the step with that text.
  - `t_without_a_browser_every_ctc_action_is_unavailable`.
- [ ] **Step 2:** Run `python3 tests/test_event_sim_ctc_roles.py`. Expected: fails (no role).
- [ ] **Step 3: Implement** the role and its selectors.
- [ ] **Step 4:** Run the test file (also with `RACECAST_SIM_CTC_CHECKOUT` pointing at the checkout) and lint. Expected: pass.
- [ ] **Step 5: Live check.** Run `tools/event-sim/ctc/setup.toml`: `season`, two `team`, `match`, `discord` (webhook URLs from the `discord:admin` role's `webhook` action of Task 5, which therefore runs before this live check), `register` picks and lineup, `match_channel`. Expected: exit 0 with `--no-skips`, and the stand-in's `/sim/log` shows the channel creation in category `Matches`.
- [ ] **Step 6: Commit** `feat(event-sim): a CTC admin role that acts through CTC's pages`.

### Task 5: Discord view role

**Files:**
- Create: `tools/event-sim/roles/discord_view.py` (`DiscordViewRole`, kind `discord`); extend `ctc_selectors.py` with the stand-in's test ids
- Test: `tests/test_event_sim_ctc_roles.py`

**Interfaces:**
- `role = "discord:<member name>"`: the name is a member of the checkout's `sim/discord_standin/guild.json` (checked at load when the checkout is known), opened at `/view?as=<id>`, one context per member.
- Actions:
  - `channel` (name);
  - `command` (text such as `/picks`, options {name: value}): types into `command-input` and submits;
  - `press` (custom id prefix or button label);
  - `choose` (custom id prefix, values);
  - `modal` (fields {label: text}): fills and presses `modal-submit`;
  - `wait` (channel, contains, ephemeral: bool, timeout);
  - `read` (channel, last): returns `messages` as `[{author, content, embeds: [{title, fields}], attachments: [name], ephemeral}]`;
  - `webhook` (channel): admin only, via `webhook-create`/`webhook-url`, returns `url`.
- A reply reading "This interaction failed" is a step error with that text.

- [ ] **Step 1: Write the failing tests:**
  - `t_each_member_gets_its_own_context_and_id`;
  - `t_a_failed_interaction_fails_the_step`;
  - `t_read_returns_embeds_and_marks_ephemeral_replies`, from a fake DOM with the stand-in's test ids;
  - `t_every_standin_test_id_exists_in_the_checkouts_view`: skipped without a checkout.
- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the tests and lint. Expected: pass.
- [ ] **Step 5: Live check.** In `tools/event-sim/ctc/setup.toml`, `discord:admin` creates webhooks for `announcements`, `race-results` and `standings`; then `discord:alpha-manager` runs `/stats` and `wait`s for its private answer. Expected: exit 0.
- [ ] **Step 6: Commit** `feat(event-sim): a Discord view role per stand-in member`.

### Task 6: Read roots and the off-machine guard

**Files:**
- Modify: `tools/event-sim/expect.py` (roots `ctc`, `standin`), `tools/event-sim/probes.py` (`RELAY_READS` gains `/league-widgets/data`), `tools/event-sim/roles/builtin.py` (`PageRole` off-machine route), `tools/event-sim/engine.py`
- Test: `tests/test_event_sim_engine.py`, `tests/test_event_sim_roles.py`

**Interfaces:**
- `ctc.result(ref, race)` is `GET /racecast/v1/result` with the run's key and gives `{status, message, graphic_url}`. `ctc.event(ref)` is `GET /racecast/v1/event`. Both are read-only and polled like `relay.get`.
- `standin.log`: the stand-in's `/sim/log` entries `{method, path, channel_id}`. `standin.messages(channel)` gives the messages of one channel name. `standin.offsite` gives the requests CTC sent to a host other than the stand-in (expected empty).
- Every page role routes non-`127.0.0.1` requests to `abort`. `page(role).blocked` is `{host: count}`, and one soft finding per host names it.

- [ ] **Step 1: Write the failing tests:**
  - `t_ctc_and_standin_are_roots_and_refuse_writes`: `ctc.post(...)` is refused at load;
  - `t_relay_reads_the_league_widget_values`;
  - `t_an_offsite_request_is_aborted_and_counted_once_per_host` (fake route): two `discord.com` requests give `blocked == {"discord.com": 2}`, one soft finding and no hard one.
- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3: Implement.**
- [ ] **Step 4:** Run the two test files and lint. Expected: pass.
- [ ] **Step 5: Commit** `feat(event-sim): read CTC and the Discord stand-in in checks and keep pages on the machine`.

### Task 7: Matchday scenario

**Files:**
- Create: `tools/event-sim/ctc/matchday.toml` (outside `scenarios/`, so the workflow test does not offer it)
- Test: `tests/test_event_sim_ctc.py` (`--check` of the scenario)

**Interfaces:**
- `[ctc] teams`: `Test-Alpha` (`ALF`) with `Test_Alpha_1` to `_6`, and `Test-Bravo` (`BRV`) with `Test_Bravo_1` to `_6`. The stand-in members `alpha-manager` and `bravo-manager` act for the teams, `admin` for management and `steward-1` for the stewards. `max_minutes = 110`.
- Steps 1 to 18 of the spec, in three chapters with `chapter`, `caption` and `card`:
  - **Before race day:** setup (Task 4), `match_channel`, `/picks` by `alpha-manager` through the dialogs, `approve_pick` and `publish`, `matchday_settings`, then `start_in 65`, `/lineup` by both managers, `apply_lineup` twice.
  - **The match** (one solo commentary event, never stopped in between): producer loads the CTC reference once (`ls-ref`, **Load**). Practice laps; the director's `mode qualifying`; flying laps (CTC's live calls now carry `mode: qualifying`); `mode race`; `drivers.race_session` in qualifying order; Race Control checks the Starting grid box, then `race_start`. Race Control approves twelve senders (`approve_all`) and assigns them. Race start, pits with `compound`, `hold_gap` (penalised `ALF 3` behind `BRV 2`, 3.0 s), `chequer`. The Director waits for the staged graphic (`page(director)` league block) and presses **USE AS RACE RESULTS**, then **RACE RESULTS**.
  - **After the race:** `review_draft`, `save_draft`. Expect "Stored in CTC Manager" on the Control Center without a click (`ctc.result(...).status == 'stored'` and the Director Panel's league state text).
    - `publish_scores provisional`, `incident_window 4`, two `/incidents` reports (one per manager), `hold` until the deadline (the film compresses it).
    - Case 1 `no further action`. Case 2 `5-second time penalty` with the reason "forcing another driver off the track". Both rulings `publish`ed.
    - `move_back` `Test_Alpha_3` by one place, `publish_scores final`.
- The `/incidents` registration step is the `api` step of the rulings above: `POST {discord}/api/v10/applications/<app id>/guilds/<guild>/commands` with the ctc-manager documented payload, `status = 200`.

- [ ] **Step 1: Write the failing test** `t_the_matchday_scenario_loads_and_every_party_step_is_chained`. `scenario.load` passes, and every party step has `after:` (as `smoke.toml` is held to).
- [ ] **Step 2:** Run. Expected: fails (file missing).
- [ ] **Step 3:** Write the scenario, chapter by chapter. After each chapter, do a live run with the later chapters cut (`--check` first, then `--out OUT --no-skips`). Do not move on while a chapter fails.
- [ ] **Step 4:** Run the full scenario live. Expected: exit 0 and `report.html` without a hard finding.
- [ ] **Step 5: Commit** `feat(event-sim): the CTC matchday scenario`.

### Task 8: Consistency checks

**Files:**
- Modify: `tools/event-sim/ctc/matchday.toml` (`expect` on the steps named below), `tools/event-sim/expect.py` only if a helper is missing
- Test: `tests/test_event_sim_ctc.py`

**Interfaces (each one `expect` line, read from results and roots):**
- Pick: the `approve_pick` result's setup = the `publish` result = the setup fields in the `standin.messages('announcements')` embeds of the settings post.
- Lineups: the drivers of both `apply_lineup` results = the drivers of the final `/v1/live` widget (relay `/league-widgets/data` table rows) = `pluck(review_draft.rows, 'driver')`.
- Score: the live widget's final value = `review_draft` home and away = the provisional post's score in `standin.messages('race-results')`. The staged graphic exists (`ctc.result(...).graphic_url` non-empty and the Director block shows it).
- Final: `move_back` home and away = the provisional score recalculated with `Test_Alpha_3` and the driver behind swapped, using CTC's race scoring points from the `season` result = the final post's score. Provisional and final differ.
- Case 1: the rows before and after its ruling are equal (`unchanged(...)`).
- Machine: `standin.offsite == []`, and every `standin.log` message's channel is one of the expected channels.

- [ ] **Step 1: Write the failing test** `t_every_chain_check_of_the_spec_is_in_the_scenario`: the loaded scenario has the steps `check_pick`, `check_lineups`, `check_score`, `check_final`, `check_case1` and `check_machine`, each with at least one `expect`.
- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3:** Add the checks. Falsify each once live: change one expected value and watch the run fail on that step. Then restore it through `snap=$(git stash create)` and `git restore --source="${snap:-HEAD}" -- tools/event-sim/ctc/matchday.toml`.
- [ ] **Step 4:** Run the full scenario live. Expected: exit 0.
- [ ] **Step 5: Commit** `feat(event-sim): check every number across CTC, racecast and Discord`.

### Task 9: One command, film and docs

**Files:**
- Create: `tools/ctc-matchday.py`
- Modify: `tools/CLAUDE.md` (new section "CTC matchday simulation"), `src/docs/wiki/` only if a published page names the simulation; ctc-manager `sim/README.md` (one line pointing here, in its own PR)
- Test: `tests/test_ctc_matchday.py`

**Interfaces:**
- `python3 tools/ctc-matchday.py --ctc-checkout PATH [--record DIR] [--out DIR]`: checks the checkout (`sim/ctc-sim.sh` exists), runs `event_sim.py --scenario tools/event-sim/ctc/matchday.toml`, and with `--record` then runs `tools/build-event-video.py` on the record dir. Output goes under `runtime/event-video/`. Exit codes are those of `event_sim.py`.

- [ ] **Step 1: Write the failing tests:** `t_the_command_passes_the_checkout_and_scenario`, and `t_record_builds_the_film_after_a_passing_run_only` (fake `run`).
- [ ] **Step 2:** Run. Expected: fail.
- [ ] **Step 3: Implement**, and document in `tools/CLAUDE.md`: prerequisites (ctc-manager checkout, `seed-catalog` once, Playwright, ffmpeg), the prelude, the roles and the three chapters.
- [ ] **Step 4:** Do a record run on the Mac: `python3 tools/ctc-matchday.py --ctc-checkout ../ctc-manager --record DIR`. Expected:
  - exit 0;
  - a film with the three chapters under `runtime/event-video/`;
  - no key or password visible in any frame (`/admin/racecast` is not filmed, and the prelude is unrecorded).

  Watch the chapter starts and note the timestamps in the PR.
- [ ] **Step 5:** Run `python3 tools/run-tests.py` and `python3 tools/lint.py`. Expected: pass.
- [ ] **Step 6: Commit** `feat(tools): one command for the CTC matchday simulation and its film`.

### Task 10: Qualifying mode in a solo event

**Files:**
- Modify: `src/relay/racecast-feeds.py` (`Relay.set_mode`), `src/director/director-panel.html` (the `#modeSwitch` in solo)
- Modify: `src/docs/wiki/Director.md` (Solo mode), `src/docs/wiki/Driver-Telemetry.md` (Starting grid, "From qualifying"), `src/relay/CLAUDE.md` (Qualifying mode); refresh `src/docs/wiki/images/director-panel-solo.png`
- Test: the relay's mode tests (`grep -ln "set_mode" tests/`), `tests/test_league_service.py` (live state)

**Interfaces:**
- In solo, `set_mode("qualifying" | "race")` switches `relay.mode` and nothing else: no schedule refresh, no feed re-pointing, no `_reflect`, since solo has no feeds. It needs no Qualifying tab. The answer is `status()`. Endurance keeps today's behaviour unchanged.
- The Director Panel shows the mode chip and its switch in solo too, with the same confirm text minus the feed sentence. The qualifying row editor stays hidden in solo.
- Everything downstream exists already and is only verified: the driver race ranks by best lap in qualifying mode, the qualifying result is saved per layout, `league_service.live_state` posts `mode: qualifying` rows, and the grid takes the qualifying order.

- [ ] **Step 1: Write the failing tests:**
  - `t_solo_switches_to_qualifying_without_touching_feeds`: a solo relay's `set_mode("qualifying")` sets `mode`, the feeds' indices are unchanged, and no source refresh happened.
  - `t_solo_switches_back_to_race`.
  - `t_endurance_set_mode_is_unchanged`: the existing behaviour, pinned.
  - `t_a_solo_qualifying_live_state_posts_mode_qualifying_rows`: `league_service.live_state` of a solo snapshot in qualifying mode.
- [ ] **Step 2:** Run. Expected: the solo tests fail with "not available in solo mode".
- [ ] **Step 3: Implement** the relay branch and the panel change (`body.solo #modeSwitch` no longer hidden; `qualPoll` keeps its solo return for the row editor).
- [ ] **Step 4:** Run the relay mode tests, `python3 tests/test_league_service.py`, `python3 tests/test_pov.py` and `python3 tools/lint.py`. Expected: pass.
- [ ] **Step 5:** Refresh `director-panel-solo.png` with the `wiki-screenshots` skill and update the docs above.
- [ ] **Step 6: Commit** `feat(relay): a solo event switches to qualifying mode and back`.

## Execution order and PRs

Order 1, 10, 2, 3, 5, 4, 6, 7, 8, 9, one PR each. Tasks 1 and 10 are the only product changes and land first. Tasks 2 to 8 change only `tools/` and `tests/`. The Discord view role (Task 5) comes before the CTC admin role (Task 4), whose live check needs its webhooks. Task 9 closes with the film.
