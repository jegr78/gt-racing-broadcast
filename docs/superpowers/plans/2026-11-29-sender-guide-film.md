# Telemetry Sender guide and film implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Telemetry Sender deck on the Pages and an event-sim scenario that records the sender's story as a walkthrough film.

**Architecture:** A maintainer terminal page (`tools/event-sim/terminal.py`) runs a command in a pseudo-terminal, keeps its screen with a small VT emulator and serves it as a browser page, so record mode films terminals like any other page. A new event-sim role `sender` starts the simulated PlayStation (`tools/gt7-sim-ps5.py`) replaying a `.gt7rec` and the real `racecast-sender.py` inside terminal pages, and publishes their URLs for page roles. A scenario `sender.toml` tells the nine-chapter story; the film renderer gets labels for the new views. The deck reuses the same setup for its screenshots.

**Tech Stack:** Python 3 stdlib (pty, os, select, http.server), the existing event-sim engine and film renderer, Reveal deck markup of `src/docs/slides/`.

**Spec:** GitHub issue #1404 (`gh issue view 1404`).

## Global Constraints

- POSIX only for the terminal page (the record runs on the maintainer Mac); its tests skip on Windows.
- The replay recording is passed in (`[event] replay` path or `RACECAST_SIM_GT7_REPLAY`), never committed; without one the PS5 replays the role's synthetic packets.
- No real LAN IP may appear in any frame: the sender gets `--console 127.0.0.1`, so its network URL names the placeholder.
- Never TCP 8088, 8089, 8090; every port is picked free on loopback.
- Films, page videos and recordings are never committed.
- English in repo files; no dashes as sentence separators, no parentheses as substitutes; minimal comments; ASCII argparse help.
- Heavy record runs only on the Mac (`ssh mac`, worktree under `~/gtrb-1404`).

## Review Focus

1. The terminal page must show the sender's TUI exactly: alternate screen, cursor positioning, erase, 256-colour SGR, UTF-8 box characters. Task 1 feeds the real `Tui.render` output through the emulator and compares the text grid.
2. A sender or PS5 left running after a step failure or Ctrl+C: every child process ends when the role closes. Task 2 test.
3. The film labels and stage order must name the new views, or they render unlabelled. Task 3 test.
4. A scenario run without a replay file still works (synthetic packets). Task 3 test runs the scenario without `--record` on the box.
5. The deck's screenshots must not show a real IP, path or the user's name. Task 4 checks every image by eye.

---

### Task 1: The terminal page

**Files:** Create `tools/event-sim/terminal.py`; Test `tests/test_event_sim_terminal.py`.

**Interfaces (Produces):**
- `class Screen(cols: int, rows: int)`: `feed(data: bytes) -> None`; `grid() -> list[list[tuple[str, int|None, int|None, bool]]]` (char, fg 0-255 or None, bg, bold) for the visible screen (the alternate one while active); `text() -> list[str]`.
- `class TerminalPage(argv: list[str], title: str, cols: int, rows: int, env: dict|None = None)`: `start() -> str` (the page URL `http://127.0.0.1:<port>/`), `send(data: bytes)` (keys into the pty), `wait(timeout) -> int|None`, `close()` (SIGTERM, then SIGKILL after 3 s, server down, pty closed). Sets `TERM=xterm-256color`, the pty size with TIOCSWINSZ.
- Routes: `GET /` the page (a terminal window with a title bar showing `title`, monospace, 256-colour palette, polling `/screen` every 100 ms), `GET /screen` JSON `{cols, rows, lines: [[[text, fg, bg, bold], ...], ...]}` (runs of equal style).

Emulator scope (what the sender writes): printable UTF-8, CR, LF (scroll at the bottom of the main screen), BS, TAB; CSI `H`/`f`, `A B C D`, `J` (0, 2), `K` (0, 2), `m` (0, 1, 22, 39, 49, 30-37, 90-97, 38;5;n, 48;5;n), `?1049h/l`, `?25h/l`, `?7h/l`; anything else is ignored.

- [ ] Tests first: plain lines and scrolling; CUP and erase; SGR 38;5;n and reset; alternate screen enter, draw, leave restores the main screen text; the sender's real `Tui` (load `src/relay/racecast-sender.py` as the other tests do) rendered for a full snapshot at 40x22 and fed through `Screen(40, 22)` gives `text()` equal to the TUI's visible lines; `TerminalPage` running `printf 'hello\n'` serves `/screen` with `hello` on line 0 and `close()` leaves no child (check with `os.waitpid` / `poll`).
- [ ] Implement, run `python3 tests/test_event_sim_terminal.py`, lint, falsify two guards, commit `feat(event-sim): a terminal page that films a command's screen`.

### Task 2: The sender role

**Files:** Create `tools/event-sim/roles/sender.py`; Modify `tools/event-sim/roles/__init__.py` (import it), `tools/event-sim/stack.py` only if a URL key must be registered there; Test `tests/test_event_sim_roles.py`.

**Interfaces:**
- Consumes: Task 1's `TerminalPage`; `roles/probe.py`'s `_Ps5` pattern (load `tools/gt7-sim-ps5.py`, `Console(packets, ...)`); the registration result of the `driver` role (`page('driver').code` or the field it exposes: read `roles/party.py`).
- Produces actions on role `sender`:
  - `ps5 {replay?: path, loop: true}`: starts the simulated PS5 on loopback, replaying the `.gt7rec` from `args.replay`, else `[event] replay`, else env `RACECAST_SIM_GT7_REPLAY`, else synthetic packets; facts `ps5.port`.
  - `start {name, mode: "event"|"practice", tui?: bool, lan?: bool, forward?: bool, units?: str, cols, rows, title}`: runs `racecast-sender.py` with `--console 127.0.0.1 --bind 127.0.0.1 --receive-port <free> --console-port <ps5> --dashboard-port <free>`, plus `--url <relay>/console/drive/ingest --code <driver's code>` in event mode, `--tui`, `--dashboard-lan`, `--forward 127.0.0.1:<sink>` and `--units` as asked, inside a `TerminalPage`; registers `ctx.urls["term:<name>"]` and `ctx.urls["dash:<name>"]` (the dashboard URL, with `?t=<token>` read from the sender's output in LAN mode); fact `sender.<name>.started`.
  - `sink {name}`: a "SimHub" stand-in in a `TerminalPage` that prints packets per second received on a free UDP port (a small script under `tools/event-sim/fakes/udp_count.py`); its port feeds `forward`.
  - `check {name}`: runs `racecast-sender.py --check --url ... --code ...` in a `TerminalPage` and waits for its exit; fact `check.<name>.ok`.
  - `keys {name, text}`: types into a terminal (for the film, e.g. Ctrl+C at the end).
  - `stop {name}`; `close()` ends every terminal, the sink and the PS5.
- Page roles that show them: the existing generic page role with `open {service: "term:<name>" | "dash:<name>", viewport}`; role kinds `terminal` and `dashboard` with instances (`terminal:PC`, `terminal:iPhone`, `terminal:Termux`, `terminal:SimHub`, `dashboard:PC`, `dashboard:Tablet`, `dashboard:Android`).

- [ ] Tests first (no browser): `ps5` with synthetic packets plus `start` in practice mode yields a terminal whose screen shows `practice: no upload` and a dashboard URL that answers `/data` with `ok: true` within 10 s; `close()` leaves no child process; `sink` counts forwarded packets; the LAN URL fact carries `?t=`.
- [ ] Implement, run the role tests, lint, falsify two guards, commit `feat(event-sim): a sender role that runs the real sender against a replayed PlayStation`.

### Task 3: The scenario and the film labels

**Files:** Create `tools/event-sim/scenarios/sender.toml`; Modify `tools/event-video/film_plan.py` (`STAGE_ORDER`, `LABELS` for `terminal` and `dashboard`, instance labels like `Terminal: iPhone`), `tools/CLAUDE.md` (a short paragraph in the event-video section: how to record the sender film with a replay); Test `tests/test_event_sim_scenarios.py` or the existing scenario test file, `tests/test_event_video.py` (or the file testing `film_plan`).

Scenario: `[event]` with one stint, the Grand Valley layout of the replay as `track` (look up its id with `gt7_tracks.TrackDB` from the replay's first lap or the downloaded index; the id goes in the TOML), a small synthetic field from the `drivers` role so the tower has cars around ours, `replay` unset in the file (the maintainer passes it). Intro "Telemetry Sender" / "Your own GT7 data, on every screen". Nine chapters exactly as in #1404, each with a card, captions per step, `focus` on the views that chapter is about (PC: `terminal:PC` + `dashboard:PC`; tablet: `dashboard:Tablet` 1180x820; iPhone: `terminal:iPhone` 390x844 with `tui`, `cols` 40; Android: `dashboard:Android` 412x915 in front, `terminal:Termux` 412x915 beside it with the caption that it runs in the background after `termux-wake-lock`; SimHub: `terminal:SimHub` + `terminal:PC`; practice: a second sender in practice mode; broadcast: the `viewer` tower and the public timing page). Outro with the Pages guide name.

- [ ] Tests first: the scenario parses and `_check_focus` accepts every focus; every chapter has a card; the film plan labels every view of the scenario (no `None` label).
- [ ] Implement; run the scenario on the box WITHOUT `--record` and without a replay (`python3 tools/event-sim/event_sim.py --scenario sender --out <scratch>`), then once with `RACECAST_SIM_GT7_REPLAY=runtime/replays/grand-valley.gt7rec`; both must pass every expect. Run the test files, lint, falsify one guard, commit `feat(event-sim): the sender walkthrough scenario`.

### Task 4: The deck

**Files:** Create `src/docs/slides/telemetry-sender.html`, images `src/docs/slides/assets/img/sender/*.png`; Modify `src/docs/slides/index.html` (card), `src/docs/slides/driver.html` (one line on the "Your own dashboard" slide pointing to the new deck), `src/docs/wiki/Driver-Telemetry.md` (one link); Test `tests/test_slides.py` and every test scanning `src/docs/slides`.

One slide per chapter plus cover and recap, the speaker notes in the repo's notes format (the walkthrough-videos skill's rules), English, the Driver deck's accent. Screenshots from a box run of the scenario with the replay (Playwright MCP, never the Mac): the PC dashboard Full and Simple, the tablet, the iPhone TUI terminal page, Android dashboard plus Termux terminal, the SimHub sink beside the sender, practice, the tower.

- [ ] Write the deck, capture and read back every image (no real IP, path or name), run the slide tests and lint, record the UI marker if a watched surface changed, commit `docs(sender): the Telemetry Sender guide on the Pages`.

### Task 5: Record and render on the Mac (controller, not a subagent)

- [ ] Push the branch, check it out in `~/gtrb-1404` on the Mac, copy nothing: the replay lives at `~/UTM-Share/Racecast-Analysen/2026-10-10-Grand-Valley/20261010-091511.gt7rec`.
- [ ] Check the Mac is idle, then `RACECAST_SIM_GT7_REPLAY=<that path> python3 tools/event-sim/event_sim.py --scenario sender --record ~/sender-film --out ~/sender-out` and `python3 tools/build-event-video.py ~/sender-film --music <the six tracks>`.
- [ ] Look at frames from every chapter (ffmpeg stills), fix and re-record if a view is wrong; hand the film path to the user; clean the Mac work dirs after the user has it.
