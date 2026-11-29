# Simpler Telemetry Sender implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development. Steps use checkbox (`- [ ]`) syntax.

**Goal:** A driver starts the sender with the one command from the invite page; the dashboard opens by itself, shows the sender's status and heartbeat, keeps a Log tab, and holds the settings that needed switches (phone or tablet, speed unit, send to another app). The terminal prints a few plain lines.

**Architecture:** The sender (`src/relay/racecast-sender.py`) gains a status model and a log ring buffer that the dashboard server serves next to `/data`, plus a settings store that it applies at runtime and saves for the next start. The dashboard page (`src/relay/sender-dashboard.html`, with its pinned copies kept by `tools/sync-sender-copies.py`) gets a status bar, a Log tab and the settings. Guides and the `sender` film scenario follow.

**Spec:** GitHub issue #1409 (`gh issue view 1409`). Background: #1392 (dashboard), #1395 (TUI), #1404 (guide and film).

## Global Constraints

- The sender stays stdlib-only and single-file for drivers; it runs on Windows, macOS, Linux, Android Termux and iPhone a-Shell (Python 3.8+ where it runs from source). Keep the pinned copies in sync (`python3 tools/sync-sender-copies.py --check` passes).
- Every existing switch keeps working with its current meaning; switches given on the command line win over saved settings for that run.
- Settings change only from the sender's own device: requests from a non-loopback peer are refused (403), and a POST must carry a per-run token that only the page served to loopback holds, plus a Host header naming the loopback address (no DNS rebinding, no cross-site form posts).
- The LAN dashboard stays token-guarded as today; switching it off at runtime closes the network socket.
- Outbound HTTP from the sender sets its own User-Agent as today (the sender is one of the self-contained scripts).
- ASCII argparse help; English; no dashes as sentence separators, no parentheses as substitutes in docs; minimal comments.
- Never TCP 8088, 8089, 8090 in tests or runs; tests run on any machine and in CI (Windows included).
- Plain terminal lines are words a gamer understands: no URL other than the dashboard address, no packet counts, no exception text. Details go to the Log tab and, with `--verbose`, to the terminal.

## Review Focus

1. A cross-site page in the driver's browser posts to `http://127.0.0.1:<port>/settings` to switch the network dashboard on: refused without the per-run token. Task 1 test.
2. A phone on the LAN with the view token tries to change settings: 403. Task 1 test.
3. Saved settings that cannot apply (port taken, bad forward target, unreadable file): the sender starts anyway with a plain line and the Log entry. Task 1 test.
4. The status bar when the relay's status answer fails or the sender runs in practice mode: shows that, never a stale "Live". Task 2 test.
5. A phone in landscape (844x390) and portrait (390x844): every widget and the status bar fit without horizontal scroll. Task 2 visual check.

---

### Task 1: Status, log and settings in the sender

**Files:** Modify `src/relay/racecast-sender.py` (and its pinned copies through `tools/sync-sender-copies.py`), `tools/build-binary.py` only if a new stdlib import needs a hidden import; Test `tests/test_sender*.py` (find the sender's test files with `ls tests | grep -i sender`).

**Produces (Task 2 relies on these exact names):**
- `GET /status` (loopback and LAN view, same token rule as `/data`): JSON `{"mode": "event"|"practice", "race_control": {"state": "<invite page state or unknown>", "entry": str, "since_s": int}, "playstation": {"state": "searching"|"receiving"|"quiet", "rate_hz": float, "address_known": bool}, "upload": {"last_ok_s": float|null, "failing_s": float|null, "queued": int}, "forward": [{"target": str, "ok": bool}], "lan": {"on": bool, "url": str|null}, "version": str}`. `race_control` comes from polling the relay's `/console/drive/status` with the driver's code every 10 s in event mode; read how `src/console/drive.html` and the relay's handler call it and what the sender knows (`--url`, `--code`); if the endpoint needs the invite id the sender does not have, add the smallest relay change that lets the code alone read its own status, with a relay test, keeping the driver routes' authorization model (`src/relay/CLAUDE.md`).
- `GET /log`: JSON `{"lines": [{"t": epoch, "text": str}]}`, the last 200 `_say` messages including the detailed ones.
- `GET /settings` (loopback only): `{"units", "lan", "forward": [str], "token": <per-run CSRF token>}`; `POST /settings` (loopback only, JSON body, header `X-Sender-Token`): applies `units`, `lan` (start or stop the network dashboard), `forward` (list of HOST:PORT) at once and saves them to the settings file; answers the new settings or 400 with a plain message.
- Settings file: `racecast-sender-settings.json` in the user's config directory (`%APPDATA%\racecast` on Windows, `~/Library/Application Support/racecast` on macOS, `$XDG_CONFIG_HOME/racecast` or `~/.config/racecast` elsewhere); a broken file is ignored with a Log line.
- Opens the dashboard in the default browser at start (`webbrowser.open`) when a dashboard runs, the run is not `--tui`, not `--check`, stdout is a terminal, and `--no-browser` is not given (new switch, ASCII help). On Termux use `termux-open-url` when present.
- `--verbose`: the terminal prints every message as today. Without it, the terminal prints only the plain lines: the dashboard address, PlayStation found / lost, waiting for Race Control / approved / rejected, sending, upload problems and recoveries in plain words, practice mode, stopped.

- [ ] Tests first: each Review Focus item 1 to 3 as a test; `/status` shape in event and practice mode against a fake relay; `/log` keeps 200 lines; plain mode prints no URL but the dashboard's and no packet counts; `--verbose` prints the details; LAN on and off at runtime opens and closes the socket; settings survive a restart; command-line switches win over saved settings.
- [ ] Implement, run the sender tests, `tools/sync-sender-copies.py --check`, lint, falsify each guard once, commit.

### Task 2: The dashboard page

**Files:** Modify `src/relay/sender-dashboard.html` (and copies), `src/ui/telemetry-widgets.js` only if a widget must change for the landscape layout; Test the dashboard's existing test files and `tools/sender-dashboard-demo.py` for the visual check.

- Status bar on every view, always visible: Race Control state with the invite page's words and colours, PlayStation state with packets per second, the upload heartbeat ("last upload 2 s ago", amber after 10 s, red after 30 s), "Practice: nothing is uploaded" in practice mode, "Status not available" when `/status` fails.
- Tabs: Dashboard (Full or Simple as today), Log (the `/log` lines, newest at the bottom, auto-scroll), Settings.
- Settings: Speed unit; Phone or tablet (switch; when on, the address and a QR code of the address with token, drawn by a small self-contained QR encoder in the page, byte mode, ECC M, versions 1 to 10); Send to another app (address field with an Add and a Remove per entry, a short hint naming SimHub's default port only if the repo already documents it). On a network view, Settings shows the values read-only.
- Layout for phones: landscape 844x390 and 915x412 fit without scrolling the Simple view; portrait 390x844 works.

- [ ] Tests first where the page logic is testable (status bar state from a `/status` answer, heartbeat colour thresholds, QR encoder against known vectors), then implement; render with `tools/sender-dashboard-demo.py` at 1440x900, 1180x820, 844x390, 915x412, 390x844 and look at each (Playwright MCP); sync copies, lint, commit.

### Task 3: Guides

**Files:** `src/docs/slides/telemetry-sender.html` (+ images), `src/docs/slides/driver.html`, `src/docs/wiki/Driver-Telemetry.md` (and images), `src/console/drive.html` only for text that names a switch the guides no longer use.

- The guide's story: one command; the dashboard opens; status bar and what each state means; phone or tablet with the QR code; speed unit; send to another app; the Log tab when something is wrong; iPhone only with `--tui` as today (the invite page already builds that command if it does); Android with Termux in the background; practice. Switches only in a short "Advanced" slide and wiki subsection.
- Screenshots from the dashboard demo or a box run, phones in landscape, one portrait shot. Read every image back: no real IP, path or name.

- [ ] Write, capture, run `tests/test_slides.py`, `tests/test_wiki.py`, every test scanning `src/docs`, lint, commit.

### Task 4: The film scenario

**Files:** `tools/event-sim/scenarios/sender.toml`, `tools/event-sim/roles/sender.py` (settings through the dashboard instead of switches), `tests/test_event_sim_sender.py`, `tools/CLAUDE.md`.

- The story follows Task 3; iPhone and Android dashboards in landscape (844x390 and 915x412), one portrait shot; the status bar visible in the dashboard chapters; one short Log tab moment; the phone pairing through Settings with the QR code; the terminal shown only where the driver needs it (start, iPhone TUI, Termux).
- Find and fix why car 66, whose replay starts in the session's tenth minute, shows 0 laps in the tower and the public timing; the fix goes where the cause is, with a test.
- [ ] Tests first for the role changes and the lap fix; run the scenario on the box with and without the replay; commit. The Mac record is the controller's step.
