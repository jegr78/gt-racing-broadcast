# Red flag restart (#1398 part 2) implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Race Control picks the restart point of a lobby crash from Show standings, sees and corrects the restart order, cars with a confirmed DC before the flag are placed by the league's restart rule, a second RED FLAG after the first box exit asks whether it is a new crash or the same restart repeated, a relay restart keeps all of it, and the desks keep the frozen gaps until the restart is under way.

**Architecture:** `race_distance.Race` gets one materialized **restart grid** per crash: one row per held car (raw distance, release delay, DC flag) plus the hand order of the DC cars. It is built at RED FLAG from the live race, replaced row by row by a restart point taken from the recorded sample Show standings displays, and read by `_anchor_of` and the waiting cars' desk gaps. Nothing else mutates per-car restart state. `driver_race.Service` wires it (confirmed DC set at the press, the crash question, the pick from the recording, persistence of the grid in `driver-race-actions.json`), `race_recording` keys the red flag event by a crash id that survives a relay restart, and `driver-desk.js` plus `race-snapshot.html` give Race Control the controls.

**Tech Stack:** Python 3 stdlib (relay, race model, recorder), vanilla JS (desks), tests as runnable stdlib scripts under `tests/`.

**Spec:** `gh issue view 1398` (body points 5, 7, 9 and the two comments: the part 2 scope and the four decisions). Binding procedure: the memories `red-flag-lobby-crash`, `driver-change-procedure`, `event-lifecycle-procedure`, `gt7-finish-countdown`, `gt7-lap1-flying-start`, `rc-hud-message-shortcuts`, restated below. Reference only, never merged: branch `feat/red-flag-lobby-crash` (worktree `gtrb-1398`), which did not converge because per-car state (`crash_d`, `back_d`, `slot_gap`, `_swaps`) was mutated in place and collided with retire/undo, estimates, corrections and a second flag. This plan replaces that with the grid.

## Global Constraints

Binding domain rules (from the user, never extend them):
- KISS, no automatism for the restart grid: the relay supports Race Control with positions and gaps; Race Control releases the cars itself by the league's rule.
- A DC counts as "before the red flag" only when Race Control confirmed it before the RED FLAG press. Every other quiet car is part of the crash (decision 1).
- RED FLAG pressed again after the first car left the restart box: the desk asks Race Control each time whether it is a **new crash** (new event, new frozen standings, new restart point) or the **same restart repeated** (decision 2).
- A relay restart under the red flag keeps the crash state: saved by the relay, loaded on start; the crash's quiet cars stay part of the crash, no new DC suspicions (decision 3).
- The desks keep the frozen gaps after Restart released until the last held car is sent or the restart lobby's first lap counts, then show live gaps again (decision 4). Viewer surfaces are unchanged: positions only from RED FLAG to Restart released (part 1).
- Restart point: every held car gets the race distance and laps it had at the picked moment; a car quiet before it keeps its last state before it. Without a pick the state at RED FLAG holds. Race Control may pick again until Restart released. Each pick is audited with person and moment, and the desk shows which point holds. Retirements, hand corrections and the fastest lap stay; the recording keeps the real data.
- Staggered release (`keep`): a car with a confirmed DC before the flag is released with its computed rejoin time, its gap at its last data before the DC, listed among the others. Release together (`neutralise`): it starts right behind the cars still running, in the order of their race distance at their DC. With several such cars Race Control corrects their order by hand before Restart released; each change is audited. A returning confirmed DC is no longer DC once it sends (existing).
- Stored restart values stay `keep` and `neutralise`; labels "Staggered release" and "Release together" (part 1).
- In a lobby after a red flag every driver pits at the end of lap 1; lap 1 there does not count for lap times (existing model, do not change).

Repo rules:
- Edit only under `src/`, `tests/`, `tools/event-sim/`, docs. English only. No dashes or parentheses as sentence separators in prose; minimal comments (one reason, one sentence).
- New Race Control POST routes go through `console_policy._DRIVER_DESK_POST` with a test; the race_control role must not reach anything else new.
- Every new or changed `race_control` action is audited with identity before the change (`Service._log`).
- Tests run on any machine and in CI, Windows included; no real IPs, no machine paths. TDD: failing test first.
- After a Python change: `python3 tools/lint.py`; after a relay change: `python3 tests/test_pov.py`; before the PR: `python3 tools/run-tests.py` and `python3 tools/build.py`.
- Changed UI surface: run the `ui-visual-verification` skill and refresh its wiki screenshot in the same task (`wiki-screenshots` skill, `cc-*.png` only from a dev build). Never run `tools/sync-wiki.py`.
- Event-sim scenario runs and recordings run on the Mac only, never on the Linux box; reuse the existing `red-flag.toml` setup.
- Reverting an experiment: `snap=$(git stash create)` before, `git restore --source="${snap:-HEAD}" -- <file>` after; never `git checkout --`/`git reset --hard`. Falsify each new guard with `PYTHONDONTWRITEBYTECODE=1`.

## Review Focus

1. **A relay restart in the middle of the red flag**, after a pick and a hand order: the desk shows the same grid, point, order and delays, the red flag event stays open and one, and no held car raises a DC suspicion. Tests: Task 6 `t_crash_state_round_trips`, Task 7 `t_a_relay_restart_under_the_red_flag_keeps_the_grid_and_the_event`, Task 1 `t_a_red_flag_open_at_a_relay_restart_stays_open_for_the_same_crash`. The same after Restart released with one car out: the next RED FLAG still asks, and "repeat" puts the car that was out back on its grid place (Task 6 `t_a_restart_during_the_hold_still_knows_who_was_sent`). Cars already out rebuild after a relay restart like any running car today; that limit stays.
2. **A second RED FLAG after the first box exit, pressed or answered from two places**: the Director Panel key and both desks show one question; the first answer applies, a second answer gets 409 "already answered" and changes nothing; a press before any box exit asks nothing. Tests: Task 7 `t_the_crash_question_is_answered_once`, Task 8 route test.
3. **A car that rejoins late**: a held car whose sender connects only after Restart released, or after the hold ended for the others, still starts from its grid anchor, and a pick after the first box exit is refused instead of moving a car already out. Tests: Task 3 `t_a_pick_after_the_first_box_exit_is_refused`, Task 5 `t_a_car_sent_after_the_hold_still_starts_from_its_grid_place`.
4. **Two Race Control users editing at once**: two picks, last wins and both are audited; a hand order sent against an older revision gets 409 and leaves the order as the other user set it. Tests: Task 4 `t_a_hand_order_on_an_old_revision_is_refused`, Task 8 route test.
5. **A pick the recording cannot answer** (recording off, a gap in the samples, an older recording without `distance_m`, a moment before the lobby on air began or after the silence): refused with a plain message, grid unchanged. Test: Task 7 `t_a_pick_without_a_usable_sample_changes_nothing`.

## Open Questions

The plan builds the stated default until the user answers; each default is the smallest change and is named in the task that carries it, so a different answer touches one step.

1. Decision 1 versus issue point 5 ("a car gone over 60 s stays a DC"): the plan drops the 60 s window and links every open, unconfirmed suspicion at the press to the crash. Is that the intent?
2. A suspicion of the crash that Race Control confirms after the press: the plan keeps Confirm and Dismiss (part 1) but a confirm then only changes the label, never the restart placement. Right?
3. Release together, a DC car on the lead lap while lapped cars still ran: "right behind the cars still running" behind the whole field costs it laps; behind the running cars **of its own lap** keeps its lap count ("order and laps stay"). The plan builds the literal sentence, behind the whole field, and gates that step on the answer.
4. Hand correction: the plan lets Race Control reorder only the DC-before-the-flag cars (issue point 9). Should any two held cars be swappable? Under Staggered release each DC car keeps its own computed rejoin time (the literal rule), so the plan applies the hand order under Release together only. Should a hand order also change the release delays under Staggered release?
5. A car whose DC was confirmed before the flag but which was still sending at the picked restart point: the plan takes its distance and gap at the point like every car and keeps it a DC for placement. Right?

Gated steps: Task 2 `t_release_together_puts_dc_cars_right_behind_the_running_field` (OQ 3) and Task 4 under Staggered release (OQ 4). The executor builds the literal default, marks the test with the question number in its assertion message, and the PR names both.
6. "The restart lobby's first lap counts" (decision 4): the plan reads it as the first car out completing its first lap after its box exit. Right?
7. Same restart repeated: the plan drops each car's distance since its box exit; pit stops and lap times of the aborted restart stay, and so does a pit stop counted between the restart point and the silence. Should those pit stops go?
8. Decision 2 scope: the plan asks on every RED FLAG after any restart of the race began, and shows the question on both desks, so the director's panel key is answered there too. Right?

---

### Task 1: Recorder: crash id, distance in samples, decision 1 linking

**Files:**
- Modify: `src/scripts/race_recording.py` (`SAMPLE_FIELDS`, `Recorder.__init__`, `_red_flag`, `_detect`, drop `RED_FLAG_FOLD_S`)
- Test: `tests/test_race_recording.py`

**Interfaces:**
- Consumes: standings `red_flag` dict with the new key `crash` (int) and `silent_wall`. Task 2 emits `crash`; here the tests hand it in crafted standings.
- Produces: red flag events carry `crash` and `repeats` (int, default 0). A released event of the same crash is reopened, never duplicated. Samples carry `distance_m` per row (the CSV columns `_ROW_COLUMNS` stay unchanged).

- [ ] **Step 1: Write the failing tests**
  - `t_a_sample_keeps_each_cars_distance`: observe a standings row with `distance_m: 1234.5` and `correction_m: 10.0`; `sample_at` row has both; `csv_rows()[0]` equals `CSV_HEADER` unchanged.
  - `t_a_red_flag_links_every_open_suspicion_of_the_crash`: suspicions for "7" at 1000 and "6" at 1100, a confirmed one for "5"; red `{crash: 1, silent_wall: 1094}` at 1120: "6" and "7" get `red_flag_event == flag id` and stay `suspected`; "5" stays `confirmed` with no link (OQ 1 default).
  - `t_the_same_restart_reopens_its_event`: red crash 1, then no red (released, `ended_by: "release"`), then red crash 1 again: still one red flag event, `released_at is None`, `repeats == 1`.
  - `t_a_new_crash_is_its_own_event`: red crash 1, then red crash 2 before a release: two events, the first `ended_by: "new crash"`.
  - `t_a_red_flag_open_at_a_relay_restart_stays_open_for_the_same_crash`: reopen the store with an open crash 1 event and observe red crash 1: same event, still open. Replaces `t_a_red_flag_open_at_a_relay_restart_ends_by_the_restart`, which pins the old behaviour; keep its half for a restart that comes back **without** a red flag (`ended_by: "relay restart"`).
  - `t_a_held_row_raises_no_suspicion_after_the_release`: a row with `waiting: True`, quiet 30 s, `red_flag: None`: no event. A pin: it passes on main and guards decision 3 through the hold.
  - Adjust to the crash id every test that pins `silent_race`: `t_a_red_flag_is_one_event_and_takes_over_the_crashs_suspicions`, `t_a_second_crash_before_the_release_is_an_event_of_its_own`, `t_a_new_crash_with_the_recording_stopped_keeps_the_open_flag_and_its_cars` (`grep -n silent_race tests/` for the rest).

- [ ] **Step 2: Run and see them fail**: `python3 tests/test_race_recording.py` fails on the new names.
- [ ] **Step 3: Implement**
  - `SAMPLE_FIELDS += ("distance_m",)`.
  - `_red_flag(red, now)`: identity is `red["crash"]`, stored as the event's `crash`. Open event with another crash: close `ended_by: "new crash"`, open a new one. No open event and the newest red flag event has the same crash with `ended_by == "release"`: reopen it (`released_at: None`, `ended_by: None`, `repeats + 1`). Otherwise as today. `_red_restored` only labels a restart that comes back without a red flag.
  - Linking: every entry in `self._silent` whose event is `suspected` and unlinked gets `red_flag_event` (no time window).
- [ ] **Step 4: Run**: `python3 tests/test_race_recording.py` passes; `python3 tools/lint.py`.
- [ ] **Step 5: Commit** `feat(recording): a red flag event follows its crash across a release and a relay restart, samples keep the distance`

### Task 2: Race model: the restart grid at RED FLAG

**Files:**
- Modify: `src/scripts/race_distance.py` (`Race.__init__`, `red_flag`, `_anchor_of`, `_time_behind` held branch, `retire` undo, `standings`, module docstring red flag paragraph)
- Test: `tests/test_race_distance.py`

**Interfaces:**
- Produces:
  - `Race.red_flag(now, mode, planned_laps=None, planned_row=None, dc=frozenset(), crash=None)`; `dc` is the confirmed set at the press (Task 7 passes it). `crash` is handled in Task 5; here only `None`.
  - `Race.crash -> int` (0 before the first flag; +1 on the first flag and on every new crash).
  - Grid on `self._grid`: `{"crash": int, "red": dict, "point": float|None, "point_by": str|None, "rows": {entry: {"d": float, "gap": float|None, "dc": bool}}, "dc_order": [entry], "sent": {entry: box exit time}, "rev": int, "open": bool, "hold": bool}`; `d` is the raw distance (without `adjust`); `red` is a copy of the crash's `_red` (mode, plan, `silent_at`), kept after `release` clears `_red`; `sent` gets each held car's box exit in `_restart`.
  - `Race.restart_places() -> list[dict]`: the held cars in restart order, each `{"entry", "anchor_m", "delay_s", "dc"}`; pure over the grid, `self._restart_mode`, `self.length` and each entry's `adjust`.
  - `standings()["restart"]`: `None` or `{"crash", "point", "point_by", "rev", "open", "hold", "places": restart_places()}`; `red_flag` also carries `crash`.
- Consumes: nothing new.

- [ ] **Step 1: Write the failing tests** (reuse `Car`, `_drive`, `_new_lobby`, `_row`):
  - `t_the_grid_holds_each_cars_frozen_distance_and_gap`: A, B, C as in `t_under_the_red_flag_the_desk_keeps_each_cars_frozen_gap`, flag with `dc={"C"}`: `standings()["restart"]["places"]` lists A, B, C with `delay_s` 0.0, about 2.0, about 7.7 and C `dc: True`; desk `gap_time_s` equal those delays.
  - `t_staggered_release_starts_a_dc_car_by_its_rejoin_time`: with mode `keep` C's `anchor_m` is the leader's distance less its whole laps behind (existing rule) and its `delay_s` its gap at its last data.
  - `t_release_together_puts_dc_cars_right_behind_the_running_field` (gated, OQ 3): D (running) and C, E (dc), C ahead of E at their DC: places order D, C, E; C and E anchored 1 m and 2 m behind the last running car's anchor.
  - `t_an_undone_retirement_takes_its_grid_place`: retire B before the flag, undo under the flag: B waits with its grid row.
  - Existing red flag tests stay green unchanged (`t_red_flag_anchors_and_each_car_continues_from_its_anchor`, the neutralise tests, `t_under_the_red_flag_the_desk_keeps_each_cars_frozen_gap`).
- [ ] **Step 2: Run**: `python3 tests/test_race_distance.py` fails on the new names.
- [ ] **Step 3: Implement**
  - At a first flag or new crash `red_flag` builds the grid from the frozen entries as today (estimated cars from `est["held"]`, retired cars from their distance) with `gap` from the existing held-gap computation at that moment (`_time_at`/`_passed`, the code now in the `_time_behind` red branch, moved into a helper `_frozen_gap(ent, lead)`), `dc` from the argument, `dc_order` the DC cars by distance descending, `rev` 1, `open` True, `hold` False. A second press before any box exit leaves the grid as it is (today's "keeps the first anchor").
  - `_anchor_of(ent)` reads `self._grid["rows"]`: `keep` as today over grid distances; `neutralise` levels each lap over its non-DC rows as today, and the DC rows follow in `dc_order` 1 m apart below the last running car's anchor (OQ 3 default; the other answer places them below the level of their own lap instead, one function, `_dc_anchor`).
  - The held branch of `_time_behind` returns `max(0, delay(ent) - delay(ahead))` from `restart_places()` for two held cars.
  - `crash` increments on the first flag; `self._red["crash"] = self.crash`.
- [ ] **Step 4: Run**: `python3 tests/test_race_distance.py` passes; lint.
- [ ] **Step 5: Commit** `feat(race): one restart grid per crash places every held car, a confirmed DC by the league's restart rule`

### Task 3: Race model: the restart point

**Files:**
- Modify: `src/scripts/race_distance.py` (`restart_point`, `_restart`, `_cut_history`)
- Test: `tests/test_race_distance.py`

**Interfaces:**
- Consumes: the grid (Task 2).
- Produces: `Race.restart_point(t, rows, who) -> None`; `t` on the race clock, `rows` `{entry: (raw_distance, gap_s or None)}`; raises `ValueError` with a plain message when there is no red flag, the grid is not `open`, `t > self._red["silent_at"]`, or `self._lobby_at is not None and t < self._lobby_at`.

- [ ] **Step 1: Write the failing tests**
  - `t_a_restart_point_moves_every_held_car_back`: flag, then `restart_point(t0, {"A": (dA, 0.0), "B": (dB, 3.1)}, "rc:Anna")`: A's and B's `distance_m` are `dA`/`dB` plus their corrections, B's delay 3.1; `standings()["restart"]["point"] == t0`, `point_by == "rc:Anna"`; `rev` grew.
  - `t_a_pick_without_a_gap_takes_it_from_the_history_never_the_flags`: a row with gap None (a quiet car, or a sample whose leader was quiet) gets `_frozen_gap` at its new distance; with no history there (after a relay restart) its delay is None, never the delay from RED FLAG next to a moved distance.
  - `t_a_new_pick_replaces_the_old_one`: two picks, the second wins for every row it carries.
  - `t_a_car_quiet_before_the_point_keeps_its_last_state`: a row whose distance equals its last distance before the point is applied as given (the Service hands the sample's value; the model applies, never recomputes).
  - `t_a_pick_after_the_first_box_exit_is_refused`: after one car leaves the restart box `restart_point` raises and the grid is unchanged.
  - `t_a_pick_after_restart_released_is_refused`.
  - `t_a_pick_after_the_silence_or_before_the_lobby_is_refused`.
  - `t_corrections_and_retirements_survive_a_pick`: a correction set under the flag still adds to the anchor; a retired car stays retired, the pick updates only its grid row, never its own `distance`.
  - `t_a_car_undone_after_the_first_box_exit_takes_its_picked_place`: retire B, flag, pick, A leaves the box, undo B: B waits at its picked grid row and starts from its anchor.
  - `t_an_estimated_car_goes_back_with_the_pick`: an estimated car's shown distance after the pick is its row's distance plus its correction, and its data returning ends the estimate as today.
  - `t_the_first_box_exit_drops_what_each_car_drove_after_the_point`: after the exit each held car's history ends at the point, and the stoppage starts at the point (`_pauses[-1][0] == t0`), so gaps after the restart never cross the dropped stretch.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement** `restart_point`: validate, overwrite `rows[entry]["d"]` for grid entries and set `gap` from the row, else from `_frozen_gap` at the new distance, else None, set `point`, `point_by`, `rev += 1`, set `self._stopped = t`, re-freeze held entries (`frozen` and, when not estimated, `distance`; an estimated car's `est["held"] = d + adjust`). In `_restart`, the first box exit under this crash sets `grid["open"] = False` and, when `point` is set, cuts each grid entry's history after the point (`_cut_history(ent, t)`, fine and coarse lists). `release` sets `open = False`. Pit stops untouched (OQ 7 default).
- [ ] **Step 4: Run**: passes; lint.
- [ ] **Step 5: Commit** `feat(race): Race Control's restart point moves every held car to that moment`

### Task 4: Race model: hand order of the DC cars

**Files:**
- Modify: `src/scripts/race_distance.py` (`set_restart_order`)
- Test: `tests/test_race_distance.py`

**Interfaces:**
- Produces: `Race.set_restart_order(order: list[str], rev: int) -> None`; `order` must be exactly the grid's DC cars in a new sequence. Raises `ValueError` ("the restart order changed meanwhile") when `rev != grid["rev"]`, and `ValueError` for another set of entries, a closed grid or no red flag. On success `dc_order = order`, `rev += 1`.

- [ ] **Step 1: Write the failing tests**
  - `t_a_hand_order_moves_the_dc_cars`: under `neutralise` with DC cars C, E, `set_restart_order(["E", "C"], rev)`: places list E before C and their anchors swap their 1 m steps.
  - `t_a_hand_order_changes_no_release_delay_under_staggered_release` (gated, OQ 4): under `keep` the order is accepted and stored, each DC car keeps its own delay and the places stay ordered by delay.
  - `t_a_hand_order_on_an_old_revision_is_refused`: two calls with the same `rev`: the second raises, the first order stands.
  - `t_a_hand_order_needs_exactly_the_dc_cars`: a running car in the list raises.
  - `t_a_new_pick_keeps_the_hand_order`.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement** in the grid only; `restart_places` reads `dc_order` under `neutralise` only.
- [ ] **Step 4: Run**: passes; lint.
- [ ] **Step 5: Commit** `feat(race): Race Control orders the cars with a DC before the flag by hand`

### Task 5: Race model: a second RED FLAG after the first box exit, and the hold after the release

**Files:**
- Modify: `src/scripts/race_distance.py` (`restart_begun`, `red_flag` `crash` argument, `release`, `update` hold end, held gaps)
- Test: `tests/test_race_distance.py`

**Interfaces:**
- Produces:
  - `Race.restart_begun() -> bool`: a grid exists and `grid["sent"]` is not empty (it survives a relay restart, `ent.resumed` does not).
  - `Race.red_flag(..., crash=None)`: when `restart_begun()` and `crash not in ("new", "repeat")` raise `CrashChoiceNeeded(ValueError)` (module-level class). When not begun, `crash` is ignored (a plain second press).
    - `"new"`: `self.crash += 1`, a new grid from the live race (Task 2 rules; cars still held from the last grid keep their old distance), a new `_red` with a new plan and a new silence.
    - `"repeat"`: same `crash`, same grid (point, order, delays, rev + 1, `open` True again, `sent` emptied); every entry in `sent` drops its history after its box exit and waits again at its grid row; `_red` comes back from `grid["red"]` (crash, `silent_at`, plan); a new stoppage starts at the field's last sample.
  - `standings()["restart"]["hold"]`: True from Restart released while a grid entry still waits, until no grid entry waits or the first resumed car completes its first lap after its box exit (OQ 6 default); while `hold`, each held car keeps its grid delay as `gap_time_s` and the difference to the held car ahead as `interval_time_s` on the desks, even when the leader is already out; `red_flag` is `None`.

- [ ] **Step 1: Write the failing tests**
  - `t_a_red_flag_after_the_first_box_exit_needs_a_choice`: raises `CrashChoiceNeeded`; nothing changed (`standings` before equals after).
  - `t_a_second_press_before_any_box_exit_asks_nothing`.
  - `t_same_restart_repeated_puts_every_car_back_on_its_grid_place`: A out and driven 300 m, flag `crash="repeat"`: A waits at its grid distance, `crash` unchanged, point and hand order unchanged.
  - `t_a_repeat_after_restart_released_brings_back_the_crashs_plan`: release, A out, RED FLAG `"repeat"`: `red_flag` has the crash's `silent_at`, `planned_row` and `planned_laps`.
  - `t_a_red_flag_after_restart_released_with_no_car_out_asks_nothing`: release, no box exit, RED FLAG: no `CrashChoiceNeeded`, the same grid holds again.
  - `t_a_new_crash_freezes_the_field_where_it_is_now`: `crash` grows, the grid holds A's current distance, point None.
  - `t_the_desks_keep_the_grid_gaps_after_restart_released`: release, A out, B still held: `red_flag is None`, `restart.hold` True, B's `gap_time_s` is its delay.
  - `t_the_hold_ends_when_the_first_car_completes_its_first_lap` and `t_the_hold_ends_when_the_last_car_is_sent`.
  - `t_a_car_sent_after_the_hold_still_starts_from_its_grid_place`: B leaves the box after the hold ended: its anchor is its grid anchor.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement** as specified; keep the grid until a new crash or a race rebuild, so "repeat" works after the hold too.
- [ ] **Step 4: Run**: passes; `python3 tests/test_race_distance.py` whole file green; lint.
- [ ] **Step 5: Commit** `feat(race): a red flag after the first box exit is a new crash or the same restart again, the desks keep the grid gaps until the restart runs`

### Task 6: Race model: crash state for a relay restart

**Files:**
- Modify: `src/scripts/race_distance.py` (`crash_state`, `restore_crash`, `take_crash_changed`)
- Test: `tests/test_race_distance.py`

**Interfaces:**
- Produces:
  - `Race.crash_state(wall_offset: float) -> dict | None`: `None` without a grid; else `{"crash", "red_flags", "mode", "red": {...} | None, "stopped_wall", "grid": {..., "red", "point_wall", "sent_wall": {entry: exit}}, "waiting": [entry]}` with every race-clock time `+ wall_offset` (`at`, `silent_at`, `point`, `stopped`, each exit).
  - `Race.restore_crash(doc: dict, wall_offset: float) -> None`: rebuilds `_red`, `crash`, `_red_flags`, restart mode, the grid and `_stopped`; each entry in `waiting` is adopted (`_adopt`) with `distance = frozen = grid d`, `waiting = True`, so its first sample marks its car `restart_ready`. A malformed doc raises `ValueError` and leaves the race untouched.
  - `Race.take_crash_changed() -> bool`: True once after any change of the crash state, including a box exit and the hold's end (the Service saves then).

- [ ] **Step 1: Write the failing tests**
  - `t_crash_state_round_trips`: flag, pick, hand order; `doc = race.crash_state(1000.0)`; a new `Race` with `restore_crash(doc, 2000.0)` (another clock): same `restart` block except times shifted by the offsets, same `red_flag` mode and plan, held rows at their grid distances, `standings()["entries"]` status `red_flag` for each.
  - `t_a_restored_car_restarts_from_its_grid_anchor`: after the restore a new connection of A in a restart lobby leaves the box and starts at its anchor.
  - `t_a_restart_during_the_hold_still_knows_who_was_sent`: release, A out, `crash_state`, restore into a new `Race`: `restart_begun()` is True, and RED FLAG `"repeat"` puts A back on its grid row.
  - `t_a_broken_crash_state_is_ignored`: `restore_crash({"grid": 3}, 0)` raises `ValueError`; the race has no red flag.
  - `t_the_crash_state_reports_each_change_once`.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement**; validate types the way `_saved_actions` does (finite floats, known modes, strings for entries).
- [ ] **Step 4: Run**: passes; lint.
- [ ] **Step 5: Commit** `feat(race): the crash state goes out and comes back across a relay restart`

### Task 7: Service: confirmed DCs, the crash question, the pick from the recording, persistence

**Files:**
- Modify: `src/scripts/driver_race.py` (`red_flag`, new `answer_crash`, `restart_point`, `restart_order`, `_build`, `update`, `_restart` drop list, `standings`, `_wall_red`, module docstring)
- Test: `tests/test_driver_race.py`

**Interfaces:**
- Consumes: Tasks 1 to 6.
- Produces:
  - `Service.red_flag(who, mode=None)`: reads `self._confirmed_dc()` **before** taking `self._lock`, passes it as `dc`. When the race raises `CrashChoiceNeeded` it sets `self._crash_question = {"crash": race.crash, "by": who, "at": wall, "mode": mode, "dc": the confirmed set read at this press}`, audits `red_flag_question`, and returns standings (no exception).
  - `Service.answer_crash(who, choice, crash) -> dict`: `choice` in `("new", "repeat")` else `ValueError`; raises `CrashAnswered(ValueError)` when no question is open or `crash` differs; else calls `race.red_flag(..., dc=question["dc"], crash=choice)` with the question's mode, so a Confirm between press and answer does not count, clears the question, audits `red_flag` with `crash=choice`, saves, returns standings.
  - `Service.restart_point(who, t_wall, crash) -> dict`: `ValueError` unless the race's `crash == crash`; reads `self.recording_at(t_wall)`; refuses (`ValueError`, plain text) without a sample, with `abs(sample["t"] - t_wall) > 1.5`, or when no row carries `distance_m`; builds `rows = {entry: (distance_m - correction_m, gap_time_s)}` from rows with both numbers; calls `race.restart_point(sample["t"] - (wall() - clock()), rows, who)`; audits `restart_point` with `time` and `crash`; saves.
  - `Service.restart_order(who, order, rev) -> dict`: validates a list of entry names (`_entry_name`), calls `race.set_restart_order`, audits `restart_order` with `order`, saves.
  - `standings()` adds `crash_question` (the dict or None) and, in `red_flag` and `restart`, wall times (`silent_wall`, `point_wall`) through `_wall_red`.
  - Persistence: key `crash` in `driver-race-actions.json` with `track` = pick id; written after every crash command and when `race.take_crash_changed()` is True in `update`; `_build` restores it after corrections, rejoins, retirements and names when `track` matches the pick (a mismatch or a `ValueError` drops the key); `_restart` (reset, Race start) and `new_event` drop it with the other race keys.

- [ ] **Step 1: Write the failing tests** (use `_recording_service`):
  - `t_only_a_dc_confirmed_before_the_press_counts_before_the_flag`: confirmed "A", suspected "B" at the press: grid `dc` True for A only; confirming B afterwards leaves B's `dc` False (OQ 2 default).
  - `t_the_crash_question_is_answered_once`: race with a box exit, `red_flag("rc:Anna")`: `crash_question` set, race not held; `answer_crash("director:Ben", "repeat", n)` holds it; a second `answer_crash("rc:Cleo", "new", n)` raises `CrashAnswered`; audit has `red_flag_question` and one `red_flag` with `crash: "repeat"`.
  - `t_a_confirm_between_press_and_answer_does_not_count`: question open, confirm "B", answer "new": B's grid `dc` is False.
  - `t_a_pick_takes_the_moment_show_standings_shows`: recording with samples, flag, `restart_point("rc:Anna", t, crash)`: each held car's desk `distance_m` equals the sample's, and the audit's last line is `{"who": "rc:Anna", "action": "restart_point", "time": <sample t>, "crash": n}`.
  - `t_viewers_never_see_the_restart_grid_or_the_question`: with a pick, an order and an open question, `dashboard()` and `public_view(dashboard())` carry no `restart`, `crash_question` or delay field.
  - `t_a_pick_without_a_usable_sample_changes_nothing`: recording off; a time in a 10 s gap; a sample without `distance_m`: each raises `ValueError`, `restart` block unchanged.
  - `t_a_relay_restart_under_the_red_flag_keeps_the_grid_and_the_event`: flag, pick, order; a second `Service` on the same files and a new clock offset: same `restart` block in wall times, `red_flag` out, one open red flag event after a `tick`, no new suspicion for the quiet held cars after 30 s.
  - `t_a_race_reset_and_a_new_pick_drop_the_crash`.
- [ ] **Step 2: Run**: `python3 tests/test_driver_race.py` fails on the new names.
- [ ] **Step 3: Implement** as specified; the question lives in memory (a relay restart drops it; Race Control presses again).
- [ ] **Step 4: Run**: passes; lint.
- [ ] **Step 5: Commit** `feat(race): the service asks new crash or same restart, takes the restart point from the recording and keeps the crash across a relay restart`

### Task 8: Relay routes and policy

**Files:**
- Modify: `src/relay/racecast-feeds.py` (the Race Control actions table near `"red-flag": lambda: svc.red_flag(...)`, the `ValueError` to HTTP mapping), `src/scripts/console_policy.py` (`_DRIVER_DESK_POST`), `CLAUDE.md` (race_control paragraph: restart point and order are race data like corrections, audited, no program change), `src/relay/CLAUDE.md` (the "Red flag as a lobby crash" paragraph)
- Test: `tests/test_driver_routes.py`, `tests/test_console.py`

**Interfaces:**
- Produces: `POST /drivers/race/red-flag-answer {choice, crash}` (409 with `error` on `CrashAnswered`, 400 on a bad choice), `POST /drivers/race/restart-point {time, crash}` (400 on `ValueError`), `POST /drivers/race/restart-order {order, rev}` (409 on a stale revision, 400 otherwise). All three under `/console/drivers/*` (director) and `/console/race-control/drivers/*` (race_control) through `_DRIVER_DESK_POST`. `/console/race-control/red-flag` answers `race` with `crash_question` when one opened.

- [ ] **Step 1: Write the failing tests**
  - Route tests: each route reaches the service with the desk identity; stale `rev` gives 409; a second answer gives 409; a bad `time` gives 400.
  - `t_race_control_reaches_the_restart_routes_and_nothing_else_new` in `tests/test_console.py`: `cp.decide({"race_control"}, ["race-control", "drivers", "race", x], "POST") == cp.ALLOW` for the three, and the existing denials hold.
  - The RC RED FLAG route after a box exit raises the cover and banner as today and answers `race.crash_question`.
- [ ] **Step 2: Run**: `python3 tests/test_driver_routes.py`, `python3 tests/test_console.py` fail.
- [ ] **Step 3: Implement**; route the two error classes before the generic `ValueError`.
- [ ] **Step 4: Run**: both pass; `python3 tests/test_pov.py`; lint.
- [ ] **Step 5: Commit** `feat(relay): routes for the crash answer, the restart point and the restart order`

### Task 9: Desks: the crash question and the restart panel

**Files:**
- Modify: `src/console/driver-desk.js` (red flag row, new restart panel in the `race` slot, `ACTIONS` labels `red_flag_question`, `restart_point`, `restart_order`), `src/director/director-panel.html` (the RED FLAG key: a toast pointing to the desk's question when the hold answer carries `crash_question`)
- Modify: `src/docs/wiki/images/console-race-control-drivers.png`, `src/docs/wiki/images/director-panel-drivers.png` (and the slide copies under `src/docs/slides/assets/img/` where they exist)
- Test: `tests/test_console.py`

**Interfaces:**
- Consumes: `standings()` `crash_question`, `restart`, `red_flag.silent_wall`; routes of Task 8.
- Produces: pure helpers in `driver-desk.js` reachable through `_desk_fn`: `restartRows(restart, entries)` (rows for the panel: entry, place, delay text, DC marker) and `moveDc(order, entry, step)` (the new DC order after one step up or down, unchanged at an end).

- [ ] **Step 1: Write the failing tests** in `tests/test_console.py`:
  - `t_the_desk_lists_the_restart_order_with_delays_and_dc_cars`: `restartRows` over a `restart` block gives the places in order, `+2.0` style delays under `keep`, none under `neutralise`, and the DC marker.
  - `t_moving_a_dc_car_changes_only_its_place`: `moveDc(["C","E","F"], "E", -1) == ["E","C","F"]`, at the ends unchanged.
  - `t_the_crash_question_shows_on_both_desks`: the desk source renders `crash_question` with "New crash" and "Same restart again" buttons posting `/drivers/race/red-flag-answer` with the question's `crash`.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement**
  - A banner under the RED FLAG row while `crash_question` is set: "RED FLAG after the restart began: is it a new crash or the same restart again?" with the two buttons; a 409 answer says "Already answered" and re-polls.
  - The restart panel (while `restart` is set and the race is held or `hold`): "Restart point: hh:mm:ss by <who>" or "Restart point: state at RED FLAG"; the places with entry, delay and a "DC" pill; up/down buttons on DC rows while `restart.open`, posting `restart-order` with `restart.rev`; a 409 says "Order changed by someone else" and re-polls.
  - The banner text names the release rule as today.
  - The panel key: when the `/drivers/race/red-flag` answer carries `crash_question`, toast "Answer new crash or same restart in the Race area".
- [ ] **Step 4: Run**: `python3 tests/test_console.py` passes.
- [ ] **Step 5: Visual check**: run the `ui-visual-verification` skill on the Race Control desk and the Director Panel Race area with the demo profile under a held race with a DC car, a pick and an open question (desktop and the narrow width the desk supports). Then the `wiki-screenshots` skill recaptures `console-race-control-drivers.png` and `director-panel-drivers.png` in the state they show today, so the changed desk shows in them; add a red flag figure only if Task 11's wiki text needs one.
- [ ] **Step 6: Commit** `feat(console): the desks ask new crash or same restart and show the restart order with its DC cars`

### Task 10: Show standings: Use for restart

**Files:**
- Modify: `src/console/race-snapshot.html`, `src/console/driver-desk.js` (the red flag event row's Show standings link adds `&restart=<crash>`)
- Test: `tests/test_console.py`, `tests/test_driver_routes.py` (snapshot page served under all three paths, unchanged)

**Interfaces:**
- Consumes: `./race` (GET, existing) for `restart.open`, `restart.crash`, `restart.point_wall`; `POST ./race/restart-point {time, crash}`.
- Produces: page helper `useAllowed(race, crash)` (true when `race.restart` is open and its `crash` equals the link's).

- [ ] **Step 1: Write the failing tests**: `t_use_for_restart_shows_only_for_the_open_crash` over `useAllowed` (open and same crash true; closed, other crash or no restart false); the desk link carries `restart=` for red flag rows only; the page posts the slider's sample time `t` (from the loaded sample, not the slider value) and shows the answer's error text.
- [ ] **Step 2: Run**: fails.
- [ ] **Step 3: Implement** a **Use for restart** button next to the time stamp, a confirm step showing "Restart from hh:mm:ss: every held car goes back to this moment", the current point named under it ("Restart point now: ..."), and a re-check of `./race` before the post.
- [ ] **Step 4: Run**: passes.
- [ ] **Step 5: Visual check**: `ui-visual-verification` on the snapshot page opened from the desk's red flag row (button visible, after Restart released hidden). No wiki screenshot shows this page today; if `Driver-Telemetry.md` gains a figure, capture it with `wiki-screenshots`.
- [ ] **Step 6: Commit** `feat(console): Use for restart takes the moment Show standings shows`

### Task 11: Docs and the scenario

**Files:**
- Modify: `src/docs/wiki/Driver-Telemetry.md` (red flag section: restart point, order, DC placement, the question, the hold, relay restart), `src/docs/slides/race-control.html` (the red flag slide, still within 720 px), `src/docs/design/driver-telemetry-dashboard.md` if it describes the held gaps, `tools/event-sim/scenarios/red-flag.toml`
- Test: the scenario on the Mac

- [ ] **Step 1: Docs** describe mechanisms only (what each button and route does), using the Global Constraints wording; no invented procedure. Check the slide at 720 px with `ui-visual-verification`.
- [ ] **Step 2: Scenario**: extend `red-flag.toml` on its existing setup (no new cars, track or data) with the existing verbs: `drivers` `drop` and `race_control` `confirm_dc` for one car before `red_flag`; `api` `post` with `as = <the race_control person>` to `/console/race-control/drivers/race/restart-point` (time from a `get` of the recording span) and later to `.../red-flag-answer`; the producer's `relay_restart` (`roles/party.py` `act_relay_restart`) under the flag; `lobby`, `box`, `release` as today; a second `red_flag` after the first box exit. Expectations: `race.restart` unchanged across the relay restart, one red flag event with `repeats == 1`, the DC car's place per the league's restart rule. No new verb is needed; if `post` cannot read a value from an earlier step, add that as a small `scenario.py` change in this step.
- [ ] **Step 3: Run on the Mac** (idle host first): the scenario passes. Never on the Linux box.
- [ ] **Step 4: Gates**: `python3 tools/run-tests.py`, `python3 tools/lint.py`, `python3 tools/build.py` green; integrate the current `origin/main` before the build as the root CLAUDE.md asks.
- [ ] **Step 5: Commit** `docs(race): the red flag restart point, order and crash question`
