# Live timing on air (#1416) implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A full-screen live timing table the Director toggles in the program scene (`Stint`, solo `Program`), which also goes on air by itself when the race reaches `finished` while `Stint` or `Splitscreen` is the program, and goes off by itself when a new race starts counting. Before the start every viewer surface (tower, public timing, live timing) shows the starting grid that the qualifying result sets and Race Control can adjust by hand.

**Architecture:** A new relay-served overlay page `/live-timing` (`src/obs/live-timing.html`) renders `/live-timing/data`, a server-side view of the same delayed snapshot the tower reads (`driver_race_svc.dashboard()`), cut by a pure module `src/scripts/live_timing.py` (phase, header, rows). The page is always opaque; whether it is on air is the visibility of a new OBS browser source `Live Timing`, the top layer of `Stint` (solo: `Program`), read and switched like the Standby Cover. One relay function `set_live_timing` serves the Director Panel (POST), Companion (GET) and the race-end automatic; the automatic runs on its own loop with a seeded edge detector, so a relay restart never switches anything. The starting grid comes from a small persisted qualifying result (`runtime/<profile>/qualifying-result.json`) that the qualifying event writes and the following race event reads, plus a revision-guarded hand order kept with the race's actions; `driver_race.Service._viewer` puts a race that has not started counting in that order, so the tower and the public page follow it without changes of their own.

**Execution order:** 1, 11, 12, 13, 2, 3, 4, 5, 6, 7, 8, 9, 10. Tasks 11 to 13 (the grid) were added after the first draft and keep their numbers so the cross references stay valid.

**Tech Stack:** Python 3 stdlib (relay, pure module, tools), vanilla JS (page, Director Panel), OBS scene collection JSON, Companion config JSON, tests as runnable stdlib scripts under `tests/` (JS checks under node when installed, as `tests/test_driver_tower.py` does).

**Spec:** `gh issue view 1416` (every decision there is binding). Read with it: root `CLAUDE.md` (security boundaries), `src/relay/CLAUDE.md` (sections "Relay-mediated OBS control", "Driver race (#1112)", "Driver dashboard data (#1115)", "Feed covers", the auto-cover in `_maybe_auto_cover`), `src/obs/CLAUDE.md`, `src/ui/CLAUDE.md` (overlay override, wiki screenshot rule), the `obs_ws` part of `src/scripts/CLAUDE.md`, the event-sim part of `tools/CLAUDE.md`, and the `companion-buttons` skill.

## Global Constraints

From the issue (verbatim where quoted):
- Columns: "Pos, Class/Pos, brand, number, driver and team, laps, gap, interval, last lap, best lap, pit stops". All cars by overall position with a class badge and class position.
- Header: track, lap, stint. During the race the lap reads `LAP x` (no count) plus the remaining race time from the race timer while one runs. Phase labels exactly `Qualifying`, `Starting Grid`, `Live Timing` (during the race), `Provisional Classification`.
- Red flag: "positions only, like every viewer surface".
- "Same data and delay as the tower (`driver_race_svc.dashboard()`, the desk's `delay_s`)".
- It covers feeds, tower, HUD and graphics completely: the page background is opaque and the source is the top visual layer.
- The toggle always switches the program to `Stint` (solo `Program`) and puts the table on. Director only. No Overlay builder entry.
- Automatic on at `finished` only while `Stint` or `Splitscreen` is the program (Splitscreen switches to Stint); never over any other scene; a running stream keeps running (no stream call anywhere in this feature).
- Off: by the Director, and automatically "when a new race starts counting".
- The automatic is the only program change without a Director click.
- Starting Grid: the qualifying result (the telemetry qualifying times of the event) sets the grid; Race Control can adjust it by hand (a hand order on the desk, reachable by director and Race Control, audited, persisted, revision-guarded like the restart order of #1398). The tower and the public timing page show the same grid before the start.
- Qualifying is its own event (`event start --qualifying`), usually the day before; the director's End Part of the `Q` part stops it, and qualifying times come from telemetry automatically (memory `event-lifecycle-procedure`). So the qualifying result must outlive the qualifying event's stop and the race event's fresh start (`clear_actions`).

Rulings on the planning questions (issue comment, binding):
- Overflow at 1080p: rows shrink to 26 px, then pages cycle every 15 s.
- The solo toggle mirrors the panel's PROGRAM macro audio: unmute `Solo Capture Device` and `Commentary Mic Device`, mute `Discord Audio Capture`.
- The toggle leaves the Race Control HUD message alone.
- The solo automatic acts only while `Program` is the program scene.
- Event start does not hide the table; a new race starting to count does.
- No retry time limit while the `finished` state holds.
- A collection without the source answers 409 with re-import advice, as #1387 did.
- A press cuts to Stint (solo Program) with the table on, and hides it only while Stint (solo Program) is the program.
- Under a red flag the table follows the existing viewer rule: gaps, interval and lap times hidden, laps and pit stops kept.
- The Companion LIVE TIMING button goes on page 3 (FLAGS & GRAPHICS).

Repo rules:
- Edit only under `src/`, `tests/`, `tools/` (maintainer tools and event-sim), docs. English only. Prose without dashes or parentheses as sentence separators; comments one reason, one sentence.
- `Live Timing` must NOT enter `obs_ws.GRAPHIC_SOURCES`: crew graphic takes and `GET /obs/graphic/*` derive from it, which would hand the table to commentators and Race Control.
- No new route under `/console` except what `/console/obs/*` already maps (director). `/live-timing` and `/live-timing/data` stay tailnet/loopback only; nothing new is funnelled.
- Every text-mode subprocess passes `errors="replace"`; argparse help stays ASCII (only relevant if a tool gains flags).
- Tests run on any machine and in CI, Windows included; no real IPs or machine paths. TDD: failing test first. Falsify each new guard with `PYTHONDONTWRITEBYTECODE=1`; revert experiments with `snap=$(git stash create)` and `git restore --source="${snap:-HEAD}" -- <file>`, never `git checkout --` or `git reset --hard`.
- After a Python change `python3 tools/lint.py`; after a relay change `python3 tests/test_pov.py`; before the PR `python3 tools/run-tests.py` and `python3 tools/build.py`.
- A changed rendered surface runs the `ui-visual-verification` skill (its Stop hook blocks completion otherwise). Wiki screenshots in the same change: `wiki-screenshots` skill for `director-panel.png` and the Race Control desk image, `companion-screenshots` for `companion-page3-*.png`. Never run `tools/sync-wiki.py`, never render the walkthrough film.
- Event-sim scenario runs only on the Mac, never on the Linux box; reuse the existing `full.toml` setup (one category, 14 cars).

## Review Focus

1. **Automatic over a deliberate scene.** `finished` arrives while Interview, Standby, Outro, Intermission or Intro is the program: nothing switches, the item stays as it is, and no later tick puts it on (the decision is made once per edge). The Director switching it off after an automatic on is never undone. Tests: Task 4 `t_finish_over_a_deliberate_scene_changes_nothing`, `t_a_director_off_after_the_automatic_stays_off`.
2. **A relay restart while the table is on air.** The visibility lives in OBS, so the table stays; the restarted relay's first observation only seeds the detector (no off mid-race, no second on after `finished`); the page keeps its last render while the relay is down or answers without a snapshot (`ready: false`). Tests: Task 4 `t_the_first_observation_after_a_restart_only_seeds`, Task 5 `t_the_page_keeps_its_last_render_without_a_snapshot`.
3. **OBS not connected.** A Director press answers 503 with the note and changes nothing; the automatic retries the pending edge on every tick while the delayed state still matches it, and gives up on the edge once the state moves on; the dashboard snapshots never wait for OBS (own loop). Tests: Task 3 `t_obs_unreachable_answers_503`, Task 4 `t_an_unreachable_obs_keeps_the_edge_pending_while_the_state_holds`.
4. **A stale collection or a stale browser source.** A collection imported before this change has no `Live Timing` item: the press answers 409 naming the re-import, never a silent success; `/live-timing` is in `OBS_PAGE_PATHS`, so relay and event start reload it with `refreshnocache`. Tests: Task 3 `t_a_collection_without_the_source_answers_409`, Task 2 `t_obs_page_paths_include_live_timing`.
5. **Multiclass overflow at 1080p and a second race.** 32 cars in three classes fit the 1080 px frame without clipping a row (rows shrink to 26 px, then pages cycle every 15 s); after a second `finished` the automatic fires again, and the second race's start takes the table off. Tests: Task 5 `t_thirty_two_rows_fit_the_frame`, Task 4 `t_a_second_race_fires_both_edges_again`.
6. **A grid that is stale or edited twice.** A qualifying result from another layout, or left over from an earlier race event, never sets a grid (pick id check, cleared by the race event's stop and by a fresh qualifying event); two desks swapping at once: the second gets 409 and the order stays as the first set it; a hand order sent after the race counts is refused. Tests: Task 11 `t_a_race_event_stop_clears_the_qualifying_result`, Task 12 `t_a_result_from_another_layout_sets_no_grid`, `t_a_hand_order_on_an_old_revision_is_refused`, `t_the_grid_is_fixed_once_the_race_counts`.

---

### Task 1: Best lap in the delayed race rows

**Files:**
- Modify: `src/scripts/driver_race.py` (`_RED_FLAG_HIDDEN`, `Service._viewer`)
- Test: `tests/test_driver_race.py`

**Interfaces:**
- Produces: each race row of a dashboard snapshot carries `best_lap_ms` (int ms or None), the entry's best counted lap from `_best_lap(race.best_laps(), race.fastest, entry)`; None for an unfinished row under the red flag. It is a NEW key on purpose: `best_ms` is in `_PUBLIC_ROW`, `best_lap_ms` is not, so `public_view` (public timing page, timing host) stays unchanged.

- [ ] **Step 1: Write the failing tests**

```python
def t_the_dashboard_rows_carry_each_cars_best_lap():
    # build a Service with two counted laps for one entry (reuse this file's race fixture helpers)
    row = next(r for r in svc.dashboard()["entries"] if r["entry"] == "Alpha #1")
    assert row["best_lap_ms"] == 118412, row

def t_the_best_lap_hides_under_the_red_flag_like_the_gaps():
    svc.red_flag("tailnet")
    svc.tick()
    row = next(r for r in svc.newest()["entries"] if r["entry"] == "Alpha #1")
    assert row["best_lap_ms"] is None, "positions only under the red flag"

def t_the_public_view_does_not_gain_the_race_best_lap():
    out = driver_race.public_view(svc.newest())
    assert all("best_lap_ms" not in r for r in out["entries"]), out["entries"][0]
```

- [ ] **Step 2: Run and see them fail** `python3 tests/test_driver_race.py` (KeyError `best_lap_ms`).
- [ ] **Step 3: Implement.** In `_viewer`, read `best = race.best_laps()` once before the row loop and set `row["best_lap_ms"]`; add `"best_lap_ms"` to `_RED_FLAG_HIDDEN` (finished rows keep theirs, as the loop already skips them).
- [ ] **Step 4: Run** `python3 tests/test_driver_race.py` and `python3 tests/test_driver_routes.py`: PASS.
- [ ] **Step 5: Commit** `feat(race): the delayed dashboard rows carry each car's best lap`.

### Task 2: The live timing view and its page route

**Files:**
- Create: `src/scripts/live_timing.py`
- Modify: `src/relay/racecast-feeds.py` (`OBS_PAGE_PATHS`, page path lookup next to `drivers_path`, GET routes beside `["drivers"]`), `src/racecast.py` (`OBS_PAGE_PATHS` mirror), `tools/build.py` (copy `obs/live-timing.html`; add a verify entry like "splitscreen page shipped"), `tools/build-binary.py` (add `--hidden-import live_timing` beside `driver_race`; the `obs` dir is bundled whole). A `/live-timing` 404 in a build would make `relay_serves_pages` hold back the OBS refresh of every page, so the page must ship wherever `OBS_PAGE_PATHS` does
- Test: `tests/test_live_timing.py` (new), `tests/test_racecast.py` (the tuple pin near line 4841)

**Interfaces:**
- Produces in `live_timing.py`:
  - `PHASES = {"qualifying": "Qualifying", "grid": "Starting Grid", "race": "Live Timing", "classification": "Provisional Classification"}`.
  - `phase(snap: dict | None) -> str | None`: None without a snapshot; `"qualifying"` when `snap["mode"] == "qualifying"`; `"classification"` for state `finished`; `"race"` for a state in `driver_race.COUNTING`; `"grid"` otherwise (`waiting`, `no_line`).
  - `view(snap: dict | None) -> dict`: `{"v": 1, "ready": bool, "phase", "label", "track": snap["track_name"], "stint", "lap": int | None, "remaining_s": int | None, "red_flag": bool, "rows": [...]}`. `lap` is `snap["lap"]["leader"]` in race mode (never a count); `remaining_s` is `snap["remaining"]` only while `snap["remaining_running"]` is true, else None. Each row: `pos, class, class_pos, class_color, brand, brand_name, number, color, text_color, driver, team, laps, gap_s, interval_s, lapped, last_lap_ms, best_lap_ms, quali_ms, pit_stops, status, finished`; `quali_ms` is the grid phase's qualifying time from Task 12 (None when absent or in other phases). Qualifying rows come from `snap["qualifying"]`: `gap_s = gap_ms / 1000`, `interval_s = interval_ms / 1000`, `best_lap_ms = best_ms`, `laps` and `pit_stops` None. Class fields only when `snap["classes"]` is non-empty. No fuel, no compound, no `x`/`z`.
- Produces in the relay: `GET /live-timing` serves the page file (plain `_send_file`, no audience widgets); `GET /live-timing/data` answers `live_timing.view(driver_race_svc.dashboard())` with `no_store=True`, and `live_timing.view(None)` when `driver_race_svc` is None (one shape for both). `OBS_PAGE_PATHS` gains `"/live-timing"` at the end in both files. The page links `/drivers/override.css` (the league's tower styling and fonts), so there is no `/live-timing/override.css` and no `OVERLAY_PAGES` entry.

- [ ] **Step 1: Write the failing tests** in `tests/test_live_timing.py`:

```python
def t_the_phase_follows_mode_and_race_state():
    assert lt.phase(None) is None
    assert lt.phase({"mode": "qualifying"}) == "qualifying"
    for state, want in (("waiting", "grid"), ("no_line", "grid"), ("racing", "race"),
                        ("final_lap", "race"), ("finishing", "race"), ("finished", "classification")):
        assert lt.phase({"mode": "race", "state": state}) == want, state

def t_the_view_carries_the_issue_columns_and_nothing_private():
    v = lt.view(RACE_SNAP)          # a fixture dict shaped like driver_race._viewer output, two classes
    assert v["ready"] and v["label"] == "Live Timing" and v["track"] == "Suzuka"
    row = v["rows"][0]
    assert set(row) == {"pos", "class", "class_pos", "class_color", "brand", "brand_name", "number", "color",
                        "text_color", "driver", "team", "laps", "gap_s", "interval_s", "lapped",
                        "last_lap_ms", "best_lap_ms", "quali_ms", "pit_stops", "status", "finished"}, row

def t_finished_reads_provisional_classification():
    assert lt.view(dict(RACE_SNAP, state="finished"))["label"] == "Provisional Classification"

def t_the_race_header_shows_the_lap_and_the_running_timer():
    v = lt.view(dict(RACE_SNAP, lap={"leader": 7, "count": 20}, remaining=1834, remaining_running=True))
    assert (v["lap"], v["remaining_s"]) == (7, 1834), v
    assert lt.view(dict(RACE_SNAP, remaining=1834, remaining_running=False))["remaining_s"] is None

def t_the_grid_phase_carries_the_qualifying_times():
    v = lt.view(dict(RACE_SNAP, state="waiting"))     # rows with quali_ms from Task 12
    assert v["label"] == "Starting Grid" and v["rows"][0]["quali_ms"] == 118412, v["rows"][0]

def t_qualifying_rows_take_their_gaps_from_the_best_laps():
    row = lt.view(QUALI_SNAP)["rows"][1]
    assert (row["gap_s"], row["best_lap_ms"], row["laps"]) == (0.412, 118824, None), row

def t_no_snapshot_is_not_ready():
    assert lt.view(None) == {"v": 1, "ready": False, "phase": None, "label": "", "rows": []}
```

and, in the same file, a relay handler test (built the way `tests/test_driver_routes.py` builds one) `t_live_timing_data_serves_the_delayed_view` asserting `/live-timing/data` equals `lt.view(svc.dashboard())`, plus `t_obs_page_paths_include_live_timing` asserting `"/live-timing" in feeds.OBS_PAGE_PATHS`. Update the exact tuple in `tests/test_racecast.py`.
- [ ] **Step 2: Run** `python3 tests/test_live_timing.py`: FAIL (module missing).
- [ ] **Step 3: Implement** `live_timing.py` (stdlib only, imports `driver_race.COUNTING` or repeats the tuple with a test pinning equality) and the relay routes. The page file may be a placeholder until Task 5; the route 404s with a log warning when the file is missing, as `/drivers` does.
- [ ] **Step 4: Run** `python3 tests/test_live_timing.py`, `python3 tests/test_racecast.py`, `python3 tests/test_pov.py`, `python3 tools/lint.py`: PASS.
- [ ] **Step 5: Commit** `feat(relay): a live timing view of the delayed dashboard`.

### Task 3: One relay function puts the table on or off, and its routes

**Files:**
- Modify: `src/scripts/obs_ws.py` (constant), `src/relay/racecast-feeds.py` (`set_live_timing`, POST and GET routes, `_console_gate` identity), `src/scripts/console_policy.py` (comment only if the existing `/obs/*` rule needs none)
- Create: `tests/live_timing_fakes.py`
- Test: `tests/test_live_timing.py`, `tests/test_console.py` (holds the `min_capability` tests)

**Interfaces:**
- Produces: `obs_ws.LIVE_TIMING_SOURCE = "Live Timing"`, outside `GRAPHIC_SOURCES`.
- Produces: `set_live_timing(relay, obs_ws, on: bool | None, expect: bool | None = None, who: str = "tailnet", race_svc=None) -> tuple[dict, int]` in `racecast-feeds.py`. `on=None` flips the state OBS reports; `expect` is the panel's `from` (flip only while OBS still reports it, else `changed: false`). Scene: `obs_ws.graphic_scene(relay.solo)`.
  - Reads `[(scene, LIVE_TIMING_SOURCE)]` with `read_obs_state` and enables or hides the item under `_ITEM_SWITCH_LOCK` (a plain, non-reentrant `threading.Lock`): call `obs_ws.read_obs_state` and `obs_ws.set_scene_item_enabled` directly inside it, never `switch_scene_item` (it takes the same lock), and release it before `apply_stint_state` and the cut.
  - Toggle rule (ruling): `on=None` resolves to ON whenever the program scene is not `scene`, even with the item enabled, so a press while Interview or Splitscreen is the program always cuts to the table; it resolves to OFF only when the item is enabled AND `scene` is the program. `expect` compares against that same "on air" reading (item enabled and `scene` on program). OBS unreachable: `({"ok": False, "error": note}, 503)`. Item missing (`enabled` None): `({"ok": False, "error": "no Live Timing source in <scene>: re-import the OBS collection"}, 409)`.
  - On: enable the item first; then, when the program scene is not `scene`: endurance runs `apply_stint_state(relay, obs_ws, "live")` and then `set_current_program_scene("Stint")` (so the feed never flashes and the audio matches a STINT press); solo runs `set_current_program_scene("Program")` and the PROGRAM macro audio (`set_input_mute` False for `Solo Capture Device` and `Commentary Mic Device`, True for `Discord Audio Capture`). The Race Control message is never touched.
  - Off: hide the item; no scene change.
  - Answer `({"ok": True, "enabled": bool, "changed": bool, "scene": <program scene after>, "switched": bool, "note"?}, 200)`. A failed cut after a successful enable answers 200 with `switched: False` and the note.
  - Every change logs `LOG.warning("LIVE TIMING %s by %s (program %s)", ...)` and, when `race_svc` is set, `race_svc.log(who, "live_timing", on=enabled, switched=...)`.
  - A call with `who != "auto"` (panel or Companion) clears `relay.live_timing_auto.pending` when that attribute exists (Task 4).
- Produces for tests (`tests/live_timing_fakes.py`, imported by Tasks 3 and 4): `FakeObs(program="Splitscreen", items={("Stint", "Live Timing"): False}, up=True)` exposing the obs_ws functions the relay calls (`read_obs_state`, `set_scene_item_enabled`, `set_current_program_scene`, `set_input_mute`, `graphic_scene`, `STINT_SCENE`, `SPLIT_DISCORD_INPUT`, `feed_state_intents`), attributes `program`, `up`, `items`, `calls` (tuples `("read",)`, `("enable", scene, source, bool)`, `("scene", name)`, `("mute", input, bool)`), and helpers `calls_of(kind) -> list`, `enabled(scene, source) -> bool`. `up=False` makes every call return `(None, "obs down")` or `(False, "obs down")`; a missing item reads `enabled: None`. `FakeRace` records `log(who, action, **fields)` into `logged`. `apply_stint_state` in the tests runs against `FakeObs` and shows up as its `enable`/`mute` calls on Feed A/B; the order test checks the Live Timing enable comes before any feed call and the `scene` call last.
- Routes: `POST /obs/live-timing` body `{"on": bool}` or `{"toggle": true, "from": bool}` (who = `self._race_who or "tailnet"`); `GET /obs/live-timing/<on|off|toggle>` for Companion (who `"companion"`, bad verb 400). `_console_gate` sets `self._race_who = f"director:{subject}"` for `sub[:2] == ["obs", "live-timing"]`. No stream call anywhere.

- [ ] **Step 1: Write the failing tests** with a fake obs module (pattern: the fakes in `tests/test_obsws.py` / `tests/test_standby.py`) that records calls:

```python
def t_on_from_splitscreen_enables_then_applies_the_stint_then_cuts():
    payload, status = feeds.set_live_timing(relay, fake, True, who="director:ann")
    assert status == 200 and payload["switched"] and payload["scene"] == "Stint", payload
    i_table = fake.calls.index(("enable", "Stint", "Live Timing", True))
    i_feed = next(i for i, c in enumerate(fake.calls) if c[0] in ("enable", "mute") and "Feed" in c[-2])
    assert i_table < i_feed < fake.calls.index(("scene", "Stint")), fake.calls

def t_on_while_stint_is_program_does_not_cut():
    ...; assert not any(c[0] == "scene" for c in fake.calls)

def t_off_hides_the_item_and_leaves_the_scene():
    ...; assert fake.calls == [("read",), ("enable", "Stint", "Live Timing", False)]

def t_a_toggle_while_another_scene_is_program_cuts_to_the_table():
    fake = FakeObs(program="Interview", items={("Stint", "Live Timing"): True})
    payload, _ = feeds.set_live_timing(relay, fake, None)
    assert payload["enabled"] and payload["switched"] and fake.program == "Stint", payload

def t_a_toggle_with_a_stale_from_changes_nothing():
    payload, _ = feeds.set_live_timing(relay, fake_shown, None, expect=False)
    assert payload["changed"] is False and payload["enabled"] is True

def t_obs_unreachable_answers_503():
    assert feeds.set_live_timing(relay, fake_down, True)[1] == 503

def t_a_collection_without_the_source_answers_409():
    payload, status = feeds.set_live_timing(relay, fake_missing, True)
    assert status == 409 and "re-import" in payload["error"]

def t_solo_switches_to_program_with_the_program_macro_audio():
    ...; assert ("scene", "Program") in fake.calls and not any("Feed" in str(c) for c in fake.calls)
    assert {c for c in fake.calls if c[0] == "mute"} == {("mute", "Solo Capture Device", False),
        ("mute", "Commentary Mic Device", False), ("mute", "Discord Audio Capture", True)}

def t_the_race_control_message_is_never_touched():
    ...; assert setup_ctl.set_field_calls == []

def t_no_stream_call():
    ...; assert not hasattr(fake, "stream_calls") or fake.stream_calls == []   # FakeObs.set_stream records into stream_calls

def t_a_companion_press_clears_a_pending_automatic_edge():
    relay.live_timing_auto = types.SimpleNamespace(pending="finish")
    feeds.set_live_timing(relay, FakeObs(), True, who="companion")
    assert relay.live_timing_auto.pending is None

def t_every_change_is_audited_with_the_person():
    ...; assert race.logged[-1] == ("director:ann", "live_timing", {"on": True, "switched": True})

def t_live_timing_is_no_crew_graphic():
    assert obs_ws.LIVE_TIMING_SOURCE not in obs_ws.GRAPHIC_SOURCES
```

Policy tests: `min_capability(["obs", "live-timing"], "POST") == Requirement(DIRECTOR, False)`, a `race_control`-only and a `commentator`-only subject get `FORBIDDEN` from `decide`, and `min_capability(["live-timing", "data"])` is None (not reachable under `/console`). Route tests: the GET verb form and the POST forms reach `set_live_timing` with the right arguments; a bad verb answers 400.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** as specified.
- [ ] **Step 4: Run** `python3 tests/test_live_timing.py`, `python3 tests/test_console.py`, `python3 tests/test_obsws.py`, `python3 tests/test_pov.py`, `python3 tools/lint.py`: PASS.
- [ ] **Step 5: Commit** `feat(relay): the Director puts live timing on air in the program scene`.

### Task 4: The race-end automatic

**Files:**
- Modify: `src/scripts/live_timing.py` (pure edge logic), `src/relay/racecast-feeds.py` (`LiveTimingAuto`, its loop, start next to the `dashboard_ticks` thread)
- Test: `tests/test_live_timing.py`

**Interfaces:**
- Consumes: `set_live_timing` and `tests/live_timing_fakes.py` (`FakeObs`, `FakeRace`) from Task 3. `make_auto(program, states)` is a local helper in this task's tests: a `LiveTimingAuto` over a `FakeObs` and a race stub whose `dashboard()` returns `{"state": s}` for each `s` in turn, with `run_ticks(n)`.
- Produces in `live_timing.py`:
  - `class Edges`: `observe(state: str | None) -> str | None` returns `"finish"` when the state becomes `finished`, `"start"` when it enters `COUNTING` from a state outside it, else None. The first observation (and the first after a None) only seeds and returns None.
  - `finish_action(program_scene: str, solo: bool) -> bool`: True for `Stint` and `Splitscreen` in endurance; in solo True only for `Program`.
- Produces in the relay: `class LiveTimingAuto(relay, race_svc, obs)` with `tick()`; `LIVE_TIMING_POLL_S = 1.0`; a daemon loop like `_auto_cover_loop` (its own thread, so an unreachable OBS never delays `race_svc.tick()`); `tick()` reads the DELAYED state `(race_svc.dashboard() or {}).get("state")` so the table follows what viewers see.
  - `"finish"` sets `pending = "finish"`; a pending finish reads the program scene once per tick: OBS unreachable keeps it pending; `finish_action` False clears it with a `LOG.info` naming the scene; True calls `set_live_timing(relay, obs, True, who="auto", race_svc=race_svc)` and clears it on a 200 (a 409 clears it with a warning).
  - `"start"` sets `pending = "start"`, which calls `set_live_timing(..., False, who="auto")` only when OBS reports the item enabled, and stays pending while OBS is unreachable.
  - A pending edge is dropped when the delayed state leaves the edge's state (finish: no longer `finished`; start: no longer counting) and when a Director press reaches `set_live_timing` (the route clears `relay.live_timing_auto.pending`).

- [ ] **Step 1: Write the failing tests:**

```python
def t_the_first_observation_after_a_restart_only_seeds():
    e = lt.Edges()
    assert e.observe("finished") is None and e.observe("finished") is None

def t_edges_fire_on_finish_and_on_a_new_start():
    e = lt.Edges(); e.observe("waiting")
    assert [e.observe(s) for s in ("racing", "final_lap", "finishing", "finished")] == ["start", None, None, "finish"]

def t_a_second_race_fires_both_edges_again():
    e = lt.Edges(); [e.observe(s) for s in ("waiting", "racing", "finished")]
    assert [e.observe(s) for s in ("waiting", "racing", "finished")] == [None, "start", "finish"]

def t_finish_over_a_deliberate_scene_changes_nothing():
    auto, fake = make_auto(program="Interview", states=["racing", "finished", "finished"])
    auto.run_ticks(3)
    assert fake.calls_of("enable") == [] and fake.calls_of("scene") == []

def t_finish_from_splitscreen_cuts_to_stint_with_the_table_on():
    auto, fake = make_auto(program="Splitscreen", states=["racing", "finished"]); auto.run_ticks(2)
    assert fake.program == "Stint" and fake.enabled("Stint", "Live Timing")

def t_a_director_off_after_the_automatic_stays_off():
    ...  # automatic on, then set_live_timing(..., False, who="director:ann"), 10 more finished ticks
    assert not fake.enabled("Stint", "Live Timing")

def t_an_unreachable_obs_keeps_the_edge_pending_while_the_state_holds():
    ...  # OBS down on the finish tick, up on the next: on air; down until the state goes "waiting": nothing

def t_a_new_race_counting_takes_the_table_off():
    ...  # enabled, states finished -> waiting -> racing: item hidden, scene unchanged, audited as "auto"

def t_the_automatic_reads_the_delayed_state():
    ...  # newest() says finished, dashboard() still racing: nothing happens
```
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement** as specified; start the loop only when `driver_race_svc` and `_obs_ws` exist, after the control port is bound (where `dashboard_ticks` starts).
- [ ] **Step 4: Run** `python3 tests/test_live_timing.py`, `python3 tests/test_pov.py`, `python3 tools/lint.py`: PASS.
- [ ] **Step 5: Commit** `feat(relay): live timing goes on air by itself at the finish and off at the next race start`.

### Task 5: The overlay page

**Files:**
- Create: `src/obs/live-timing.html`
- Test: `tests/test_live_timing_page.py` (node checks skipped without node, DOM stub as in `tests/test_driver_tower.py`)

**Interfaces:**
- Consumes: `/live-timing/data` (Task 2), `/drivers/brand/<key>` for logos, `/overlay-fit.js`.
- Produces: a 1920x1080 page with an opaque background `--lt-bg` (default `#0a0d12`) reusing the tower's `--dd-*` variables, `<link rel="stylesheet" href="/drivers/override.css">` last in `<head>`, ids `#lt-header` (track, `#lt-phase` badge, `#lt-lap` reading `LAP x` plus `#lt-time` with the remaining time as `h:mm:ss` while `remaining_s` is set, stint, red flag marker), `#lt-rows`. In the grid phase the best lap column shows `quali_ms`. It never reads `d.visible` (the tower's switch); OBS visibility decides. Polls every 1000 ms with `cache: "no-store"`. A response with `ready: false` or a failed fetch keeps the last render.
  - Value formats from `drivers.html`: `lapTime`, `+1.4`, `+2 L`, `Leader` for P1, `DNF` for `retired`, `DC`, `Box`, a chequered flag mark for `finished`. Under `red_flag` the gap column shows `Red flag` and the hidden values stay empty.
  - Row fit (ruling): rows share the space below the header; row height `min(48, floor(space / rows))` but never under 26 px; beyond what 26 px fits, pages cycle every 15 s with a `1/2` marker in the header.
  - Class/Pos: a badge in `class_color` with the class name and `class_pos`; without classes the column folds away.

- [ ] **Step 1: Write the failing tests:**

```python
def t_the_page_never_reads_the_tower_switch():
    assert "d.visible" not in PAGE and "data-hidden" not in PAGE

def t_the_page_takes_the_league_styling():
    assert '<link rel="stylesheet" href="/drivers/override.css">' in PAGE

def t_the_page_keeps_its_last_render_without_a_snapshot():   # node
    # render a ready view, then feed {"ready": false}: the rows stay

def t_thirty_two_rows_fit_the_frame():                       # node
    # 32 rows, three classes: every row's top + height <= 1080 on one page or pages of equal size

def t_red_flag_shows_positions_only():                        # node
    # gap cell text "Red flag"; interval, last and best cells empty; laps and pit stops
    # show as the tower and public page show them (ruling)

def t_phase_badges():                                         # node
    # "Starting Grid", "Qualifying", "Provisional Classification" render as given; "" hides the badge
```
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement the page.**
- [ ] **Step 4: Run** `python3 tests/test_live_timing_page.py`; then the `ui-visual-verification` skill against a relay with the demo profile (grid, race, red flag, classification and a 32-car multiclass fixture) and look at each.
- [ ] **Step 5: Commit** `feat(obs): a full-screen live timing page in the tower's look`.

### Task 6: The OBS source in Stint and solo Program

**Files:**
- Create: `tools/add_live_timing_source.py` (idempotent, in the style of `tools/add_standby_cover.py`: deep-copy the `Driver Dashboard` browser source and its Stint item)
- Modify: `src/obs/GT_Racing_Endurance.json` (by running the tool), `src/obs/GT_Racing_Solo_Commentary.json`, `src/obs/GT_Racing_Solo_POV.json` (by `python3 tools/derive-solo-templates.py`), `tools/event-sim/fakes/obs_state.py` (`OPAQUE_DEFAULT` gains `Live Timing`)
- Test: `tests/test_obs_live_timing.py` (model: `tests/test_obs_split_dashboard.py`), `tests/test_obs_sim.py`

**Interfaces:**
- Produces: source `Live Timing`, kind `browser_source`, fixed uuid `bbbbbbb9-0000-4000-8000-000000000009` (unused in all three collections today), settings copied from `Driver Dashboard` with `url = "http://127.0.0.1:8088/live-timing"`, `restart_when_active: false`. Its Stint item copies the `Driver Dashboard` item's full-frame transform, `visible: false`, appended last in Stint's items (the top layer; `Commentary Mic Device` before it has no picture). Solo `Program` inherits it from the derivation, above every visual item.

- [ ] **Step 1: Write the failing tests:**

```python
AUDIO_ONLY = {"Commentary Mic Device", "Commentary Mic"}   # nested audio, no picture

def layers(scene):
    return [i["name"] for i in scene["settings"]["items"] if not i.get("group_item_backup")]

def t_live_timing_is_the_top_visual_layer_of_stint():
    names = [n for n in layers(_scene(END, "Stint")) if n not in AUDIO_ONLY]
    assert names[-1] == "Live Timing", names

def t_live_timing_starts_hidden_and_full_frame():
    items = {i["name"]: i for i in _scene(END, "Stint")["settings"]["items"]}
    item, ref = items["Live Timing"], items["Driver Dashboard"]
    assert item["visible"] is False
    for key in ("pos", "bounds", "bounds_type", "scale"):
        assert item.get(key) == ref.get(key), key

def t_live_timing_points_at_the_relay_page():
    src = {s["name"]: s for s in END["sources"]}["Live Timing"]
    assert src["id"] == "browser_source" and src["settings"]["url"] == "http://127.0.0.1:8088/live-timing"
    assert src["settings"].get("restart_when_active") is False
    assert len({s["uuid"] for s in END["sources"]}) == len(END["sources"])
    assert len({i["id"] for i in _scene(END, "Stint")["settings"]["items"]}) == len(_scene(END, "Stint")["settings"]["items"])

def t_solo_program_has_live_timing_on_top():
    for solo in (SOLO_COMMENTARY, SOLO_POV):
        names = [n for n in layers(_scene(solo, "Program")) if n not in AUDIO_ONLY]
        assert names[-1] == "Live Timing", names

def t_the_tool_is_idempotent():
    c = copy.deepcopy(END)
    assert tool.add_live_timing_source(c) is False and c == END

def t_tokenize_round_trip_keeps_the_source():
    out = tokenize.tokenize(copy.deepcopy(END))     # the function tools/tokenize-obs.py applies
    assert {s["name"]: s for s in out["sources"]}["Live Timing"]["settings"]["url"] == "http://127.0.0.1:8088/live-timing"

def t_setup_assets_localizes_it_unchanged():
    out = localize(END, graphics_dir, media_dir)     # src/setup-assets.py's localize on a temp copy
    src = {s["name"]: s for s in out["sources"]}["Live Timing"]
    assert src["settings"]["url"] == "http://127.0.0.1:8088/live-timing"
    item = next(i for i in _scene(out, "Stint")["settings"]["items"] if i["name"] == "Live Timing")
    assert item["visible"] is False
```
plus in `tests/test_obs_sim.py`: a visible `Live Timing` hides the feeds below it in `program.feeds`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Run** `python3 tools/add_live_timing_source.py src/obs/GT_Racing_Endurance.json` then `python3 tools/derive-solo-templates.py`; `git diff --stat` shows insertions in the three collections only for this source and item. Add the opaque default.
- [ ] **Step 4: Run** `python3 tests/test_obs_live_timing.py`, `python3 tests/test_obs_split_dashboard.py`, `python3 tests/test_split_layouts.py`, `python3 tests/test_solo_obs.py`, `python3 tests/test_obs_sim.py`, `python3 tools/build.py`: PASS.
- [ ] **Step 5: Commit** `feat(obs): a Live Timing browser source on top of Stint and solo Program`.

### Task 7: Director Panel key

**Files:**
- Modify: `src/director/director-panel.html` (`CONFIG.liveTiming`, `CONFIG_SOLO.liveTiming`, `buildControls`, the key's press)
- Test: `tests/test_director_panel.py`
- Screenshot: `src/docs/wiki/images/director-panel.png` (and its slides copy if the skill names one)

**Interfaces:**
- Consumes: `POST /obs/live-timing {"toggle": true, "from": <lit>}` (Task 3).
- Produces: a `LIVE TIMING` key in `#pgmBus` right after RED FLAG, a toggle key (in `toggleKeys`, `_item = {scene: "Stint" | "Program", source: "Live Timing"}`), so `obsStatePoll` reads it from OBS; it lights only while the item is enabled AND the program scene is its scene (ruling), and `from` sends that same reading. The press holds the key while the request runs (as RED FLAG does), logs `LIVE TIMING on, program cut to Stint` when `switched`, and toasts the `error` on 409/503.

- [ ] **Step 1: Write the failing tests** (string and node checks as the file already does): the key exists after RED FLAG in both configs with the right scene; the press posts `toggle` with `from`; a 409 answer reaches `toast`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python3 tests/test_director_panel.py`; `ui-visual-verification` skill on the panel (endurance and solo); recapture `director-panel.png` with the `wiki-screenshots` skill.
- [ ] **Step 5: Commit** `feat(director): a LIVE TIMING key on the program bus`.

### Task 8: Companion button on page 3

**Files:**
- Modify: `src/companion/racecast-buttons.companionconfig` (via the `companion-buttons` skill: 1-space indent, insertions only)
- Test: `tests/test_companion.py`
- Screenshot: `src/docs/wiki/images/companion-page3-*.png` (`companion-screenshots` skill)

**Interfaces:**
- Consumes: `GET http://127.0.0.1:8088/obs/live-timing/toggle` (Task 3).
- Produces: one button, text `LIVE\nTIMING`, cloned from page 1 `Telemetry Toggle` (a GET, no feedback), on page 3 `FLAGS & GRAPHICS` at row 0, column 6 (the first free slot, right of `CLEAR FLAG`).

- [ ] **Step 1: Write the failing test:** page 3 `controls["0"]["6"]` is the only button in the file whose action URL ends with `/obs/live-timing/toggle`, labelled `LIVE\nTIMING`.
- [ ] **Step 2: Run and see it fail.**
- [ ] **Step 3: Author, import and click-test** per the `companion-buttons` skill.
- [ ] **Step 4: Run** `python3 tests/test_companion.py`, `python3 tests/test_strip_companion_pass.py`; recapture page 3 with `companion-screenshots`.
- [ ] **Step 5: Commit** `feat(companion): a LIVE TIMING button on page 3`.

### Task 9: Event-sim steps for the film

**Files:**
- Modify: `tools/event-sim/probes.py` (`ObsProbe.calls` gains `shown`), `tools/event-sim/roles/party.py` (director `act_live_timing`, race_control `act_grid_swap`), `tools/event-sim/scenarios/full.toml`, and every other scenario that reaches `finished` and later expects program feeds (`quick`, `multiclass`, `red-flag`, `dc-rejoin`, `relay-crash`, `smoke`, `late-link`; read each)
- Test: `tests/test_event_sim_roles.py`, `tests/test_event_sim_engine.py`

**Interfaces:**
- Produces: `obs.shown(scene, source) -> bool`; director action `live_timing` (args `{}`) presses the panel's LIVE TIMING key; a page role for `/live-timing` wherever `page:overlay` resolves (find it in `engine.py`/`record.py`).
- `full.toml` after step `finished`: `live_timing_auto` (role `api`, get `/status`, expect `obs.scene == 'Stint'` and `obs.shown('Stint', 'Live Timing')`, timeout `30s`, caption "At the finish the live timing goes on air by itself", focus `["program", "director"]`), a shot of the live timing page, and before `outro` a director `live_timing` step expecting `not obs.shown('Stint', 'Live Timing')`, caption "The director takes the live timing off air". Before the race start (after the race event's start and the drivers' registration, before `race_start`): an `api` step expecting `race.grid.source == 'qualifying'`; a race_control `grid_swap` step (args `{a, b}`, two adjacent cars of the qualifying order) expecting `race.grid.source == 'hand'`, caption "Race Control swaps two cars on the starting grid"; a director `live_timing` step expecting `obs.shown('Stint', 'Live Timing')`, caption "The director puts the starting grid on air", with a shot of the live timing page; after `race_start` counts, an `api` step expecting `not obs.shown('Stint', 'Live Timing')`, caption "The race starts counting and the live timing goes off air by itself". Captions describe the mechanism only.

- [ ] **Step 1: Write the failing tests** for `obs.shown` and `act_live_timing` (unit level, as the existing role tests do).
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement**, then fix expectations in the other scenarios that a covered program would break.
- [ ] **Step 4: Run** `python3 tests/test_event_sim_roles.py`, `python3 tests/test_event_sim_engine.py`; on the Mac only: `full` is the workflow's job, run `quick` and `multiclass` there.
- [ ] **Step 5: Commit** `test(event-sim): the finish puts live timing on air in the full scenario`.

### Task 10: Docs

**Files:**
- Modify: `src/relay/CLAUDE.md` (a "Live timing on air (#1416)" paragraph: page, data, `set_live_timing`, the automatic and its seeded edges, no `GRAPHIC_SOURCES`), `src/obs/CLAUDE.md` (the source, the tool, re-import), `src/docs/wiki/Director.md` (program bus key, Companion page 3 table, the automatic), `src/docs/wiki/OBS-Setup.md` (re-import for the new source), `src/docs/wiki/Driver-Telemetry.md` (the live timing page next to the tower; the starting grid from the qualifying result and Race Control's hand order), root `CLAUDE.md` security paragraph (one sentence: the race-end automatic is the only program change without a Director click besides the auto-cover)
- Test: `python3 tools/check-wiki-links.py`

- [ ] **Step 1: Write the docs** (mechanism only, no crew procedure).
- [ ] **Step 2: Run** `python3 tools/check-wiki-links.py`, `python3 tools/run-tests.py`, `python3 tools/build.py`: PASS.
- [ ] **Step 3: Commit** `docs: live timing on air`.

### Task 11: The qualifying result outlives the qualifying event

**Files:**
- Create: `src/scripts/qualifying_result.py`
- Modify: `src/scripts/driver_race.py` (`Service.tick` in qualifying mode), `src/racecast.py` (`event_start` for a fresh qualifying event, `event_stop` for a race event), `tools/build-binary.py` (`--hidden-import qualifying_result`)
- Test: `tests/test_qualifying_result.py` (new), `tests/test_driver_race.py`, `tests/test_racecast.py`

**Interfaces:**
- Produces in `qualifying_result.py` (stdlib only, written through the atomic replace the other runtime JSON files use):
  - `FILENAME = "qualifying-result.json"`; `path_in(runtime_dir) -> str`.
  - `write(path, pick_id: str, segment: str | None, rows: list[dict]) -> bool`: `{"v": 1, "pick", "segment", "at": wall time, "rows": [{"entry", "best_ms"}]}` in ranking order, at most `driver_race.MAX_QUALI` rows.
  - `read(path) -> dict | None`: the validated document (entry text up to `MAX_ENTRY`, `best_ms` int in `(0, MAX_LAP_MS)` or None), None for a missing or invalid file.
  - `clear(path) -> None`.
- Produces in `driver_race.Service`: in qualifying mode each `tick` writes the undelayed qualifying ranking of the segment on air (entry and best lap, in the order `qualifying()` gives) when it differs from what it last wrote, with the current pick id. `clear_actions` does not touch this file.
- Produces in `racecast.py`: a fresh `event start --qualifying` clears the file before the relay starts; `event stop` clears it when the stopping relay is in race mode (`_relay_schedule_mode()`, read while the relay is alive, as the report title does). The last-part auto-stop spawns `racecast event stop`, so both stop paths clear it. A stop of a qualifying event keeps it.

- [ ] **Step 1: Write the failing tests:**

```python
def t_the_result_round_trips_and_rejects_garbage():
    assert qr.write(path, "6e378b", "Q", ROWS) and qr.read(path)["rows"] == ROWS
    corrupt(path, rows=[{"entry": "", "best_ms": -1}]); assert qr.read(path) is None

def t_qualifying_ticks_write_the_ranking_on_change():
    # two ticks with the same ranking write once; a new best lap rewrites with the new order and the pick id
    assert writes == 1 and qr.read(path)["pick"] == "6e378b"

def t_clear_actions_keeps_the_qualifying_result():
    driver_race.clear_actions(runtime)
    assert qr.read(qr.path_in(runtime)) is not None

def t_a_fresh_qualifying_event_clears_the_result():
    # event_start(["--qualifying"]) on a fresh event with the start seams stubbed
    assert not os.path.exists(qr.path_in(runtime))

def t_a_race_event_stop_clears_the_qualifying_result():
    # event_stop with _relay_schedule_mode stubbed to "race"
    assert not os.path.exists(qr.path_in(runtime))

def t_a_qualifying_event_stop_keeps_the_result():
    # the same with "qualifying"
    assert qr.read(qr.path_in(runtime)) is not None
```
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the three test files, `python3 tests/test_pov.py`, `python3 tools/lint.py`: PASS.
- [ ] **Step 5: Commit** `feat(race): the qualifying result outlives the qualifying event`.

### Task 12: The starting grid and Race Control's hand order

**Files:**
- Modify: `src/scripts/driver_race.py` (`Service.grid`, `Service.set_grid_order`, `GridOrderStale`, `_viewer`, `standings`), `src/scripts/console_policy.py` (`_DRIVER_DESK_POST` gains `("race", "grid-order")`), `src/relay/racecast-feeds.py` (the `grid-order` action beside `restart-order`, 409 on `GridOrderStale`)
- Test: `tests/test_driver_race.py`, `tests/test_driver_routes.py`, `tests/test_console.py`

**Interfaces:**
- Consumes: `qualifying_result.read(qualifying_result.path_in(<the race service's runtime dir>))` (Task 11).
- Produces:
  - `Service.grid() -> {"rev": int, "source": "qualifying" | "hand" | "none", "order": [entry], "quali": {entry: best_ms}}`. Base order: the qualifying result's rows with a time, in their order, then every other roster entry in roster order. A result whose `pick` is not the race's pick id is ignored (`source: "none"`, roster order). A stored hand order (actions file key `grid_order`: `{"pick", "order"}`) wins when its pick matches; roster entries missing from it follow in base order, entries no longer in the roster drop out. `rev = zlib.crc32("\n".join(order).encode())`, so it survives a relay restart and changes whenever the shown order does.
  - `Service.set_grid_order(who: str, order: list[str], rev: int) -> dict` returns the new `grid()`. Raises `GridOrderStale` when `rev` is not the current one; `ValueError` when `order` is not a permutation of the current order or when the race state is not `waiting`/`no_line` ("the grid is fixed once the race counts"). Audited `self._log(who, "grid_order", order=order)` before the write. A race reset keeps the hand order; `clear_actions` (a fresh event) drops it.
  - `_viewer` in race mode while the state is `waiting` or `no_line`: rows follow `grid()["order"]`, `pos` renumbered 1..n, `class_pos` renumbered within each class, each row gains `quali_ms` (None without a time). Counting and later states are unchanged and carry no `quali_ms`.
  - `standings()` (both desks, undelayed) carries `grid` while the state is `waiting` or `no_line`.
  - Route: `POST /drivers/race/grid-order {order, rev}` on both desks (director `/drivers/race/grid-order`, Race Control `/console/race-control/drivers/race/grid-order`); 409 `{"error": "the grid changed meanwhile"}` on `GridOrderStale`, 400 on `ValueError`.

- [ ] **Step 1: Write the failing tests:**

```python
def t_the_qualifying_result_sets_the_grid():
    # result rows B, A (C without a time), roster A, B, C, D
    assert svc.grid()["order"] == ["B", "A", "C", "D"] and svc.grid()["source"] == "qualifying"

def t_a_result_from_another_layout_sets_no_grid():
    assert svc_other_pick.grid()["source"] == "none" and svc_other_pick.grid()["order"] == ["A", "B", "C", "D"]

def t_the_tower_and_the_public_page_show_the_grid_before_the_start():
    svc.tick(); snap = svc.newest()
    assert [r["entry"] for r in snap["entries"]] == svc.grid()["order"]
    assert [r["entry"] for r in driver_race.public_view(snap)["entries"]] == svc.grid()["order"]
    assert snap["entries"][0]["pos"] == 1 and snap["entries"][0]["quali_ms"] == 118412

def t_a_hand_order_wins_and_is_audited():
    g = svc.set_grid_order("race_control:rc", ["A", "B", "C", "D"], svc.grid()["rev"])
    assert g["source"] == "hand" and audit_tail()["action"] == "grid_order"

def t_a_hand_order_on_an_old_revision_is_refused():
    rev = svc.grid()["rev"]; svc.set_grid_order("director:ann", ["A", "B", "C", "D"], rev)
    try:
        svc.set_grid_order("race_control:rc", ["B", "A", "C", "D"], rev); assert False, "stale rev accepted"
    except driver_race.GridOrderStale:
        pass
    assert svc.grid()["order"] == ["A", "B", "C", "D"]

def t_the_grid_is_fixed_once_the_race_counts(): ...  # state racing -> ValueError, order unchanged
def t_a_relay_restart_keeps_the_hand_order(): ...  # a new Service on the same files: same order and rev
def t_counting_rows_carry_no_qualifying_time(): ...  # state racing: no quali_ms key, order by distance as before
```
Route tests: both desk paths reach `set_grid_order` with the identity (`director:<subject>`, `race_control:<subject>`); 409 and 400 as specified. Policy: `("race", "grid-order")` is in `_DRIVER_DESK_POST`; a commentator gets `FORBIDDEN`.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `python3 tests/test_driver_race.py`, `python3 tests/test_driver_routes.py`, `python3 tests/test_console.py`, `python3 tests/test_driver_tower.py`, `python3 tests/test_pov.py`, `python3 tools/lint.py`: PASS.
- [ ] **Step 5: Commit** `feat(race): the qualifying result sets the starting grid and Race Control can reorder it`.

### Task 13: The grid on the desks

**Files:**
- Modify: `src/console/driver-desk.js` (a Grid part beside the restart panel); the desk pages only if the part needs a new `[data-desk]` mount (`src/racecontrol/race-control.html`, `src/director/director-panel.html`)
- Test: the test file that covers `swapBody` in `driver-desk.js` (grep `swapBody` under `tests/`)
- Screenshot: the Race Control desk image and `director-panel.png` (`wiki-screenshots` skill)

**Interfaces:**
- Consumes: `grid` in `GET <base>/drivers/race` and `POST <base>/drivers/race/grid-order` (Task 12).
- Produces: while `grid` is present, a Grid panel lists the cars in grid order with the qualifying time and a source tag (`Qualifying`, `Hand order`, `No qualifying`). Two selected cars swap through the restart panel's `swapOrder`; `gridSwapBody(grid, a, b) -> {order, rev} | null` builds the body; a 409 shows "Grid changed by someone else" and reloads. The panel disappears once the race counts.

- [ ] **Step 1: Write the failing tests** (node, DOM stub): `gridSwapBody` returns the two cars exchanged with the grid's `rev`, and null for the same car twice; the panel renders the source tag; the 409 text reaches the desk's message line.
- [ ] **Step 2: Run and see them fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the desk test file; `ui-visual-verification` on the Race Control desk and the Director Panel; recapture both images with `wiki-screenshots`.
- [ ] **Step 5: Commit** `feat(desk): Race Control reorders the starting grid`.
