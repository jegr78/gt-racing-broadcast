# CTC matchday film polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The CTC matchday film shows what happens: real graphics in the Discord channels they are posted to, the program view, the real Suzuka map with team colours, and no stretch the viewer cannot follow.

**Architecture:** The fixes go where their causes are. The Discord stand-in view, the admin font caching and the simulation's team data belong to ctc-manager. The scenario, the drivers role, OBS and the film planner belong to racecast. `tools/ctc-matchday.py` gains `--music` and `--obs real` as the default for `--record`.

**Tech Stack:** Python 3.12+, Playwright (sync), ffmpeg, the event-sim engine; ctc-manager Spring Boot, Thymeleaf, the `sim/discord_standin` Python server and view.

**Spec:** `~/Documents/github/ctc-manager/docs/superpowers/specs/2026-12-06-matchday-simulation-design.md`, plus the owner's film review of 2026-12-07 (this plan's Feedback section, verbatim decisions below).

## Owner decisions (2026-12-07)

- Music under the film, the tracks of `~/gtrb-film-run/film3.sh`, passed with `--music`.
- Program view: real OBS, as racecast's own film does (`--obs real`), with a placeholder in the comms capture input.
- Uncaptioned setup steps are cut from the film entirely.
- Incidents: one report and its ruling stay in the film; the second report and the dialog steps are cut.
- After the broadcast ends, only CTC Admin and Discord views stand on the stage.

## Global Constraints

- No test measures wall-clock time or races a delay against a timeout; wait on a state condition.
- The simulation never touches the bot lab, the box or the real Discord guild. No `csrf.disable()`. The admin password reaches curl only on stdin.
- ctc-manager: Flyway V54+ only if a migration is needed; CI-first, focused local tests only; commits English Conventional Commits.
- Real OBS: the run refuses while any OBS runs and restores the user's OBS configuration (existing `obs_real.py` behaviour, unchanged).

## Review Focus

- A stand-in channel with more posts than fit: the newest post is in view after every new message, also when a tall image loads late.
- A team colour that is too light or dark for its text on the timing tile (`text_colour`).
- A scenario whose track length does not match the host line: the run says so instead of silently falling back to the simulated lap.
- A step whose caption is removed but whose `expect` checks still run: checks stay in the run, only the film cuts the step.
- Music shorter than the film: the existing playlist repeat covers it.

---

### Task 1 (ctc-manager): The stand-in view shows the newest post and its graphic

Cause: `sim/discord_standin/view/view.js` renders a channel from its first message and never scrolls; the first post (a tall team card) fills the view, so the settings, lineup, provisional and final posts stay below the fold (owner images 2 and 3).

- [ ] Test: opening a channel and every new message scroll the message list to its end; an image that loads after the scroll keeps the end in view. Images keep their aspect ratio within the message column (max height of the view).
- [ ] Implement in `view.js`/`view.css`; run the stand-in tests.
- [ ] Commit `fix(sim): the Discord stand-in shows a channel's newest post`.

### Task 2: dropped

The "CTC Admin" flicker is no font effect: the brand corner stays drawn in the raw recording. The stage
was empty for a moment between two league pages, because a caption placed a view whose page was not open
yet. Fixed in the film planner (Task 6): the views on the stage stay until a placed view's page is open.

### Task 3 (racecast): Teams with logos and colours in CTC and in the sheet

- [ ] The scenario's team steps set logo, primary and secondary colour for Test Alpha and Test Bravo (CTC team editor, native upload), captioned once.
- [ ] The racecast sheet's team rows carry the same colour and brand, so every Alpha driver and every Bravo driver shares the team colour on the track map, the timing tiles and the live timing page. Test the roster/looks mapping for a two-team, six-driver roster.
- [ ] Commit `feat(event-sim): the CTC teams carry their logos and colours`.

### Task 4 (racecast): The real Suzuka line

Cause: `track_length_m = 1200` never fits the host's Suzuka line, so `write_track_data` falls back to the simulated lap.

- [ ] Test: with a host line of the scenario's track and its length, the drivers role uses it; a length outside the tolerance is a run finding, not a silent fallback.
- [ ] Set the scenario to Suzuka's host length and pass the host runtime; keep race duration via laps.
- [ ] Commit `fix(event-sim): the CTC match drives the real Suzuka line`.

### Task 5 (racecast): Broadcast steps the film must show

- [ ] Tick "League widgets on the public live timing page" in the league step and check it.
- [ ] Caption and focus: driver telemetry registration and Race Control's approval; the public live timing page as a view.
- [ ] Program view: `--obs real` default for `tools/ctc-matchday.py --record`; `neutralize_devices` turns every video capture input into an image input showing `tools/event-sim/assets/commentator-capture.png` (the bundled neutral clip is black, and this ffmpeg has no drawtext), audio devices stay empty media inputs.
- [ ] Commit `feat(event-sim): the CTC film shows the program, live timing and telemetry approval`.

### Task 6 (racecast): Focus and cuts

- [ ] Posting settings, lineups, provisional and final scores focus the Discord view on the channel that received the post, after the CTC Admin action.
- [ ] Graphics: every graphic step waits for the posted image and shows it (no placeholder, no team card instead of the scores graphic).
- [ ] After the broadcast ends, only CTC Admin and Discord views; the closing checks show CTC Admin and Discord, not the Director Panel.
- [ ] Incidents: the Bravo report and the dialog steps lose their captions; one report and its ruling stay.
- [ ] Film planner: a scenario's `cut_waits = true` gives uncaptioned stretches no film time instead of fast-forwarding them; the film opens on the first captioned step after the title card. A step's `league_only = true` leaves only CTC and Discord views on the stage from its caption on. Tests in `tests/test_event_video.py`.
- [ ] Commit `feat(event-video): the CTC film cuts what it does not explain`.

### Task 7: Music, record and render

- [ ] `tools/ctc-matchday.py --music TRACK` (repeatable) passes through to the film; test.
- [ ] Record with real OBS, build the film with the film3 tracks, read the contact sheet, scan the tiles and OCR for secrets, compare each owner point against the film.
- [ ] PRs: ctc-manager tasks 1–2 in one PR, racecast tasks 3–7 in one PR, landed one at a time per repo.
