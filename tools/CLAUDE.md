# CLAUDE.md: `tools/` (maintainer scripts, not shipped)

Loaded when working under `tools/`. `tools/` is maintainer-only (build, tokenize,
sync) and is never shipped to producers.

## Standalone binary (PyInstaller)
`tools/build-binary.py` freezes `src/racecast.py` into the `racecast` executable and
`src/racecast_ui.py` into the windowed `racecast-ui` (Control Center launcher), one
pair per OS; the whole `src/` tree ships as bundled data under `sys._MEIPASS/src/`, so
here-relative path resolution keeps working. In frozen mode (`sys.frozen`), `racecast`
runs bundled scripts **in-process** (importlib + patched argv, string `sys.exit`
payloads go to stderr) and daemons re-invoke the binary itself (`racecast relay run`,
hidden `racecast streams run-feed`) with `PYINSTALLER_RESET_ENVIRONMENT=1` so each
child extracts its own bundle and outlives the parent. `runtime/`, `profiles/` and
`.env` live next to the binary: keep it in its own folder.
`services.py`/`companion_common.py` carry the per-OS process control (Windows: ctypes
PID probe: `os.kill(pid, 0)` would TERMINATE the target there, taskkill/tasklist,
Companion.exe discovery + `RACECAST_COMPANION_EXE` override in `.env`; native Linux:
companion-pi systemd service via `companion_linux.py`; other Linux setups. WSL/Docker/
manual AppImage: remain manual, matching the pre-existing guidance).
Releases: merge the standing **release-please** Release PR (or push a `v*` tag manually,
both work). The `ci-gate` job of `.github/workflows/release.yml` holds the builds until
main's own CI run passed for the tagged commit (a pull request's run has no macOS and ARM64), for a release commit on its parent; a tag
off main or on a red commit publishes nothing and leaves a draft. `release.yml` then builds, smoke-tests and uploads
`racecast-windows.zip` / `racecast-macos.tar.gz` / `racecast-linux.tar.gz` /
`racecast-linux-arm64.tar.gz` (each contains the `racecast` binary + `.env.example`;
the Windows and macOS jobs also upload the driver sender as `racecast-sender-windows.exe`
and `racecast-sender-macos`, a separate stdlib-only one-file build with a `--help` smoke
that the invite page links by release tag, #1111;
on first run the frozen binary copies it to `.env`: see `ensure_env_file`). The two
Linux archives are built natively on the `ubuntu-latest` (x86-64) and
`ubuntu-24.04-arm` (ARM64) matrix runners; `update.asset_name()` picks the right one
per `platform.machine()` so a self-updating ARM64 binary never fetches the x86-64
archive. release-please tags with the `RELEASE_PLEASE_TOKEN` PAT, so the tag push starts
`release.yml`; without the secret it falls back to GITHUB_TOKEN, which cannot trigger
on-tag workflows, and `release-please.yml` then dispatches `release.yml` explicitly. `release.yml` fails at once on a ref that is not a `v*` tag, so a
dispatch from a branch cannot publish a release named after it. It creates the
GitHub release only when release-please has not already done so; any other create
failure stops the run before the builds. A hand-written `docs/releases/<tag>.md` (a summary
and upgrade steps, e.g. for a major release) goes above the generated notes of that
release, once; without the file the notes stay as release-please wrote them. Notes too
long for a PR body live in `release-notes.md` on `release-please--branches--main--release-notes`;
`release_notes_heal.py` rebuilds a missing one from the Release PR's `CHANGELOG.md` before each
release-please run. `ci.yml` runs the suite on
Windows and Linux x86-64 for every PR, and on main also on macOS and Linux ARM64. Neither
`release.yml` nor `preview.yml` runs it again. A PR whose diff touches only `CHANGELOG.md`, `version.txt` and
`.release-please-manifest.json` (the release-please PR) skips every `ci.yml` job but
`lint`: the `scope` job decides from the diff, never the branch name, which a fork can
choose. CodeQL always runs.
A skipped matrix job reports no check names, so `ci-ok` (`needs` every job, `if:
always()`, green only when every needed job ended `success` or `skipped`) is the fixed-name
result the ruleset requires. Any other result is red, including `abandoned`, which a matrix
reports when one of its jobs never got a runner.
`rerun-unacquired.py` ignores `ci-ok` when it judges a run, since it fails with the jobs
it needs. Under macOS arm64 capacity constraints GitHub cancels a job
after about 15 minutes with "The job was not acquired by Runner of type hosted even
after multiple attempts" (no runner, no step); `rerun-unacquired.yml` then reruns the
CI or Preview run through `tools/rerun-unacquired.py`, only when every failed job is of
that kind and at most twice, so a real failure stays red (#1080). GitHub reruns a job only
once its whole run ended, so a pull request runs no macOS job at all: the macOS test and
package and the Linux ARM64 test run on main, and `main-tested` holds the release PR until they passed there. Raising `timeout-minutes`
does not help: the test job was cancelled this way while it had no timeout at all.
The test job stops after 40 minutes, a release build after 30, and Windows runs the suite in two
halves (`run-tests.py --part N/2`);
`tools/run-tests.py` fails a test file that runs longer than 600 seconds and names it.
Unsigned binaries: SmartScreen/Gatekeeper show a one-time "run anyway" warning.

A separate **preview** channel (`.github/workflows/preview.yml`, helper
`tools/preview_meta.py`) publishes pre-release binaries for testing ahead of a
real release: triggered by the `preview` label on a PR or by `workflow_dispatch`
against a ref. Its tags are `preview-*` (never `v*`), so it never triggers
`release.yml` or release-please; `preview-cleanup.yml` deletes a PR's pre-release
on close. It runs no test suite, so a preview built right after a merge, or from a branch
without a PR, can be published before or without a green CI. The jobs that run the PR's code (`meta`, `build`) hold a read-only token
and keep no credentials; `publish` runs only when every build succeeded and creates
the tag and pre-release from the run's artifacts without checking out the PR and refuses any tag outside `preview-*`, since
the tag name comes from PR-head code. `comment` only writes the PR comment, which also
links the driver sender assets.

## End-to-end / regression harness (`tools/e2e.py` + `tools/e2e_checks.py`)
The integration **outer loop** (issue #199): it stands up the relay + Control Center
from `src/` as owned subprocesses and asserts the **live HTTP surface**, the class of
bug the unit suite (pure functions) can't catch. Maintainer-only (`tools/`, not shipped).
`tools/e2e_checks.py` is the pure, import-testable assertion core (free-port,
synthetic-CSV builder, tolerant `http_request`, the `CheckResult`/`run_checks` registry,
the `check_*` callables, `SYNTHETIC_CHECKS`/`REAL_LEAGUE_CHECKS`), unit-tested in
`tests/test_e2e.py`; `tools/e2e.py` owns process lifecycle (spawn, readiness-poll,
guaranteed `finally` teardown, no leaked relays/UI even on failure). Three modes:

Browser scripts pass `wait_for_function` a function (`'() => ...'`), never a bare expression: Playwright polls an expression with `eval`, which every page whose Content-Security-Policy lacks `unsafe-eval` (the Control Center) refuses once the first check is false. `tests/test_browser_waits.py` fails on any expression under `tools/` and `tests/`.

Local Linux runs automatically enter a single transient user service before
starting tools: two CPU cores, 512 tasks, 2 GiB RAM, fifteen minutes, and whole-cgroup
cleanup. Missing containment fails closed. Do not bypass it or run heavy local
verification in parallel. Each owned service also has an independent supervisor:
owner pipe closure or its finite lifetime stops its descendants, using owned
process groups or a Windows Job Object. `--keep` stays in the foreground, keeps
the synthetic CSV servers alive and always cleans up, including on failure.
Its default inspection lease is 300 seconds (`--keep-seconds`, at most600).
Ctrl+C ends inspection; never use broad `pkill` commands to stop test services.
- **Synthetic** (`tools/e2e.py`, the default, **CI-runnable**): an ephemeral temp profile +
  an in-process CSV schedule server via `--sheet-csv-url`; spawns an enabled relay + a
  cockpit-disabled relay + the Control Center on free `127.0.0.1` ports; runs `SYNTHETIC_CHECKS`.
  No real Sheet/cookies/OBS/Tailscale. Because the relay **hard-exits at startup without
  `yt-dlp`/`streamlink` on PATH** (`racecast-feeds.py`), synthetic mode writes **no-op
  stubs** for `yt-dlp`/`streamlink`/`ffmpeg`/`deno` into the temp dir and prepends them
  to the relay's PATH (the fake schedule URLs are never pulled). The dedicated **`e2e`
  CI job** (`.github/workflows/ci.yml`, ubuntu) runs exactly this; the matrix `test` job
  already runs `tests/test_e2e.py` via `run-tests.py`. After the checks it loads the league
  event in a `--simulation` app home of its own (`profiles/demo`) against the simulated
  league service: `racecast event league`, the Control Center routes and `event stop`.
  A relay of that home then finishes a race and sends the result, the Director's resend
  replaces it, and after the relay stops `racecast event result send` sends it from the
  race recording (#1254). Before the finish the same relay must post the live state every
  two seconds, and a widget the Director shows reaches `/league-widgets/data` and the
  Intermission page (#1255). Then a timing link carries no league block until
  `LEAGUE_WIDGETS_TIMING=1` lands in the profile, after which `/console/timing/data` lists
  every event widget while none is on air (#1256).
- **Solo coaching** (`--coach-only`, **CI-runnable on Linux, Windows and macOS**):
  copies the committed `solo-pov` profile into an owned temporary app home, clears inherited
  `RACECAST_*` configuration and uses a loopback OBS stand-in and synthetic replay.
  It uses no POSIX executable stubs. Signed HTTP exercises explicit Driver assignment,
  Start, replay exclusion, private owner history and stale-revision Stop through
  `tools/e2e_coach.py`. No audio/provider operation is enabled. `--build --coach-only`
  builds and drives the actual PyInstaller binary; `--binary --coach-only` uses the
  existing native binary. The `native-package` CI jobs build and run it on Windows
  and macOS; Linux's full source/frozen gates also run the coaching checks. It rejects
  real-league, keep and interactive browser modes before starting any services.
- **Real-league** (`--real-league NAME`, **local only, refuses under CI**): drives the
  copied real-league dev build (real Sheet/cookies/`CONSOLE_SECRET`), minting a token for
  a real streamer pulled live from `/schedule/data`. Runs a **non-mutating** subset
  (`REAL_LEAGUE_CHECKS`): it **excludes** `check_submission_pending` (a `POST
  /cockpit/submit` could ping the league's real Discord webhook) and
  `check_cockpit_404_when_disabled` (needs a second relay); `check_chat_round_trip` is
  included (the crew chat is relay-local).

The checks regression-guard the four #191 cockpit bugs (env-clobber via the real
`racecast._set_env_key`, timer `—`, double-"stint" tally, flat `/cockpit/data` shape)
and the #193 own-row submission. Optional **rendered checks** (`--playwright`: the
cockpit pills and the Director Panel's confirmed keyboard shortcut, #731; the shortcut
check presses NEXT, so `--real-league` leaves it out) use the
Playwright **Python library** (not the MCP) and SKIP when unavailable (CI omits the
flag). Visual helpers, all local-only: `--headed`/`--slowmo` (visible browser),
`--keep` (print live URLs and supervise the services in the foreground until the finite lease ends), and
`--shots DIR` (write a screenshot of each surface, a reproducible, MCP-free tour;
the Control Center shot shows the machine's Tailscale IP, so it is a **local artifact,
never committed**). The local real-league run (copy the deployed instance's
profile/runtime/cookies in, enable cockpit on the copy, set up a Playwright venv, run,
tear down) is captured in the **`racecast-e2e`** skill, which builds on the
**`racecast-local-uat`** skill's data copy-in. Spec/plan:
`docs/superpowers/{specs,plans}/2026-06-17-e2e-regression-harness*.md`.

**Visual acceptance run** (`--visual [--report DIR]`, #772): renders the 13 Control Center
views, the Director Panel, the cockpit, the Race Control desk and the public timing page (these
three also at 390 px; the timing page on a frozen fixture with the league block, #1256) against the synthetic run, which serves a Crew roster (`--crew-csv-url`) and runs
`tools/obs-sim.py`. The Telemetry view (`cc-telemetry`) exists only for a solo POV profile,
so a second Control Center serves it from its own app home in the temp dir: a copy of
`src/` or the binary, the committed `solo-pov` profile, a learned demo track and one indexed
`make-demo-recording.py` recording. Every other surface keeps the first one. `--keep`
prints the second Control Center's URL.
`tools/visual-probe.js` reads element facts in the page;
`tools/e2e_visual.py` applies six rules (page overflow, clipped text, a control left at the
browser default on a dark surface, overlapping controls, WCAG AA contrast, console errors)
and writes `DIR/report.html` plus screenshots. Any finding fails the run (exit 1); a missing
Playwright is exit 2, never a skip. Deliberate exceptions go in `tools/visual-allowlist.json`,
each with a reason; a real defect is allowlisted with reason "known defect, #N" pointing at
its own issue. `surface` and `selector` are full-match regexes; the optional `detail` is
searched, so anchor it with `^`/`$` when it must match exactly. The Control Center check
only sees what is visible inside its scrolling content area (its `<main>` scrolls; the
page itself does not). The CI `visual` job
runs it on every PR and uploads the report. Local setup:
`python3 -m venv runtime/pw-venv && runtime/pw-venv/bin/pip install playwright==1.63.0 &&
runtime/pw-venv/bin/python -m playwright install chromium`.

## Engineer recording replay (`tools/engineer-replay.py`)

Maintainer-only, Python 3.12+. It serves the production signed Engineer desk on a
free loopback port from temporary copies of a finalized recording and optional
labelled reference recordings. It starts no relay feeds, OBS or UDP listener.
Only Engineer analysis and temporary Crew chat routes are served; broadcast
control endpoints are unavailable.

```bash
python3 tools/engineer-replay.py recording.gt7rec --speed 1 --skip-minutes 5
python3 tools/engineer-replay.py recording.gt7rec --reference reference.gt7rec --reference-label "Morning practice"
python3 tools/engineer-replay.py --check
```

Open the printed signed desk URL. After playback completes the desk remains
available until Ctrl+C; packet receipt naturally becomes stale. Originals and
machine configuration remain untouched, and owned workers stop before temporary
copies are removed. Reference context sidecars are copied and explicitly granted
with the reference. Do not commit private captures or the printed access token.

Original packet timestamps drive analysis even at accelerated speed. Wall-clock
pacing uses the selected speed; skipped packets are pre-fed in bounded flushed
batches. The default reads valid files from `runtime/gt7/` and falls back to bundled
car/catalogue data. Use `--data-runtime DIR` for another existing runtime cache;
`--update-data` explicitly downloads into the temporary runtime only. Without
cached signatures, offline recognition may stay unknown, but measured geometry
and same-session comparison remain available.

`--check` uses real synthetic packets, a temporary learned circuit and signed HTTP.
It checks advancing snapshots, confirmed/offline-equal lap times and sectors,
plus available delta/A sectors on multiple growing provisional prefixes. The
CI e2e job runs it, and `tests/test_engineer_replay.py` covers pacing, large skipped
prefixes, private copies, route boundaries, updates and cancellation.

`tools/e2e-telemetry-replay.py` checks operator replay controls with real CLI jobs,
signed Engineer HTTP, on-air confirmation, import and the persisted HUD marker.
The visual CI job runs it. `--shots` refreshes the Control Center telemetry,
solo Director, replay Engineer and replay HUD wiki images from synthetic captures.
`tools/e2e.py` also starts a solo relay and checks that all replay consumers advance
without a replay-created recording. Source design: `src/docs/design/relay-telemetry-replay.md`.

For inspecting the real desk or capturing development screenshots, use the
printed URL with Playwright at 1440, 1024 and 390 px. The reproducible committed
wiki images continue to use synthetic data; see the wiki-screenshots skill.

## Driver telemetry probe (#1110)

Stage 1 of the driver dashboard probe measures what senders deliver. Start the relay
with `RACECAST_TELEMETRY_PROBE=1` (machine `.env`); `GET /telemetry/probe` on the
tailnet shows the key and, per sender, packets, loss, kinds, batch gaps and samples.

```bash
python3 src/relay/racecast-sender.py --url https://<host>/console/probe/ingest --key KEY --name "Mac"
python3 tools/gt7-sim-ps5.py REC.gt7rec --loop      # a simulated PS5 on UDP 33739, replays a recording
python3 tools/gt7-probe-load.py --url https://<host>/console/probe/ingest --key KEY \
    --senders 15 --duration 120 --status http://<tailnet-ip>:8088/telemetry/probe
```

The simulated PS5 answers heartbeats like the console (format per receiver, sends
from its own port, stops 16 seconds after the last heartbeat and takes a new format
only after such a lapse). The sender and the
simulated PS5 cannot share a host on the default ports: both need UDP 33740 or
33739; use `--bind`, `--port`, `--reply-port` and the sender's hidden
`--receive-port`/`--console-port` for a loopback run. The load tool posts through the
sender's own upload code; `--status` adds the relay's counts to its JSON report and
`--reset` clears the probe's counters first.

Stage 2 (#1116) runs in a league lobby; its runbook is
`docs/superpowers/plans/2026-11-24-telemetry-probe-stage2-runbook.md`. The driver's
side is the sender's `--check` (12 s of heartbeat and receive, three empty posts, OK or
FAIL per part, exit code 0 or 1; it never posts telemetry). The producer's side is
`tools/probe-stage2.py` (logic in `tools/probe_stage2.py`, covered by
`tests/test_probe_stage2.py`):

```bash
python3 tools/probe-stage2.py kit --out KIT          # one setup sheet per platform from the invite
python3 tools/probe-stage2.py watch --out RESULTS    # 1 s poll of /drivers/data, /drivers/race, /telemetry/probe
python3 tools/probe-stage2.py mark --out RESULTS "block D change"
python3 tools/probe-stage2.py race-reset --out RESULTS   # the race over between blocks (tailnet route)
python3 tools/probe-stage2.py collect --out RESULTS [--runtime runtime/<profile>]   # --runtime after event stop
python3 tools/probe-stage2.py save-check --out RESULTS LABEL FILE   # a check output without addresses or code
python3 tools/probe-stage2.py report RESULTS         # report.md + analysis.json
```

The sheets carry the invite link and stay out of the results; `collect --runtime` puts the
audit log and the race recording into `RESULTS/private/`, since both name connection ids
and crew members. The report splits its senders and 0x84 tables by block (marks starting
with `block`), and no lap or distance step or change counts across a `race reset` mark.
Rates count only the poll intervals in which a counter rose (`idle` minutes show the
rest), 0x84 agreement compares the order of GT7's positions among the cars that carry one
with the relay's order, and the watch writes driver names as `Driver N` with the names in
`private/names.json`; the race recording CSV goes to `private/` too. A results record carries
no driver code, probe key or invite id; a connection id becomes an 8-character hash that
still joins a sender to its race row. Rates come from counter deltas between polls,
since the relay's `packets_per_s` is a lifetime average; `dev/s` is the device's own
`received`, `relay/s` what reached the relay.

`tools/timing-viewer-load.py LINK --viewers N` runs simulated viewers of the public
timing page (#1128) against an event's timing link: one page load each, then the page's
own poll (gzip, `If-None-Match`, the wait from `X-Poll-After`). Its JSON report gives
the upload in kbit/s, the status counts, and how often a viewer's data refreshed
(`refresh_s`) and how old it was (`data_age_s`). Run it from outside the tailnet against
the Funnel link. It skips the brand logos, which a browser caches.

## Simulated OBS (`tools/event-sim/fakes/obs_sim.py`, #1229)

The event simulation's stand-in OBS (spec
`docs/superpowers/specs/2026-11-21-event-simulation-design.md`). `obs_state.py` holds the
state seeded from `src/obs/GT_Racing_Endurance.json` (or `--collection`): scenes, program
and preview, Cut and Fade, streaming and recording, inputs with settings, mute and
volume, scene item visibility and transforms (as in the collection), media cursors. It answers each request the way OBS does,
including OBS's error codes for a missing scene, item or input. OBS lists the loaded
collection under its own name and the demo profile's `OBS_COLLECTION`
(`--collection-name` adds more), so `event start` can switch to it. Each client gets the
events its `eventSubscriptions` asks for; `obs_ws` asks for none. `obs_render.py` draws
program screenshots at each item's canvas rect: per visible feed its newest frame, or
colour bars with the input name or its `/labels` text when there is none; a solid panel
per opaque item; the scene name on top. `program.feeds[].source` says which the last
screenshot used (`frame`, `synthetic`, or null for a hidden feed). `GetSourceScreenshot`
answers like OBS: `png`, `jpg` or `jpeg` (any other format is code 400). A JPEG of a
picture with a grabbed frame comes from ffmpeg, which works when frames do; otherwise
from a stdlib baseline encoder that writes one-colour 16x16 blocks without a DCT (a
synthetic 1920x1080 picture in well under a second). An unchanged picture reuses its
last JPEG. The picture is the canvas fitted inside `imageWidth`/`imageHeight` (8-4096, the
full 1920x1080 without either), at `imageCompressionQuality`. A fixed `--image` is sent
as it is, labelled with its own type. A screenshot is
planned under the state lock and drawn after it, so a feed read never holds up another
request.

`obs_grab.py` reads the frames only from the relay's feed URLs (http, loopback, ports
53001-53003 or `--feed-port`, path `/`). It makes the HTTP request itself, follows no
redirect and pipes the bytes into ffmpeg, which may only read its stdin (`pipe` is the
one allowed protocol, MPEG-TS demuxer forced, 1 s probe window since a live feed never
ends) and is killed after 4 s. Each feed is read in the
background at most once per `--grab-interval` (5 s); a screenshot waits only for a
feed's first frame, up to 1 s. `--no-grab` turns the reads off, `ObsSim.stop()` kills
running ones. A read is a short-lived consumer on the relay's fan-out port: while it
runs, `consumer_attached` is true (a relay restart in that moment rebuilds the feed
input, here in the simulated OBS), and `consumer_backlog`, the backlog floor and
`consumer_starved` count it like OBS. Opaque by default are the full-page
graphics of `obs_ws.GRAPHIC_SOURCES` except the transparent Grid Rows, plus the feed
covers, `Live Timing` and `Intermission Background` (`--opaque` replaces the list); `program.feeds` marks a feed such an item covers
as `occluded` and names it in `occluded_by`.

One loopback port carries the WebSocket and a JSON endpoint for checks: `GET /state`
(`scene` is the program scene), `/events?since=N`, `/requests?since=N` (state-changing
requests; `Get*` reads are only counted, under `reads` in the state), `/program.png`,
and `POST /request` (an operator acting in OBS), `/labels` (text a feed's pattern shows)
and `/freeze` (stop a feed's media cursor; `state` sets what OBS reports, PLAYING by
default as for a stalled stream). New input settings reopen the media and end a plain
freeze, including the relay's own `close_when_inactive` write; `"sticky": true` keeps it
through any rebuild until `"frozen": false`, for a source that stays stalled. As in
OBS, a transition reports `CurrentProgramSceneChanged` when it ends, and switching to
the scene already on air (or already faded to) starts nothing. The stream key never reaches the state or the
request log. A web page must not reach the port: a request needs `Host` 127.0.0.1 or
localhost with this port, no `Origin` (also on the WebSocket upgrade) and a POST
`application/json`. A handler failure answers code 400 instead of dropping the session,
and a WebSocket client that stops reading is closed once its queue fills. In-process use: `ObsSim(...).start()`, `.env()` gives
`RACECAST_SIMULATION=1` and `RACECAST_SIM_OBS_WS`, `obs_sim.fetch(url, path)` reads the endpoint.

```bash
python3 tools/event-sim/fakes/obs_sim.py --port 0 --ready-file obs.json
```

`tools/obs-sim.py` is its lenient mode for screenshots: a fixed image and the old fixed
answers (no inputs, any scene item exists and is visible, every other request succeeds
without effect). `tools/e2e.py` and the
wiki-screenshots skill use it. `tests/test_obs_sim.py` drives both through the real
`obs_ws` helpers.

## Simulated Sheet and Discord webhook (`tools/event-sim/fakes/`, #1230)

`sheet_sim.py` serves seeded tabs the way gviz exports them (every cell quoted, trailing
blank rows and columns trimmed, `headers=1` changes nothing) under
`/spreadsheets/d/sim/gviz/tq`; a tab nobody seeded is an empty 200, or the first seeded
tab with `unknown_tab="first"` (`--unknown-tab first`). Its
`/macros/s/sim/exec?key=sim` runs the v7 script of the Sheet-Webhook wiki page against
the same tabs: always HTTP 200, `{"ok":true,"action":...,"v":7}` or the script's own
`{"error": ...}` strings (`bad key`, `unknown action: x`, `row out of range: 9`, ...),
JavaScript coercion included (`"false"` is a true crew flag). The Overlay tab mirrors
the Setup tab like the league's formula: label in column B, value in C, `Team N` into
`Teams PN`; without a seeded Overlay it is built from the mirror labels. Script
Properties come from `stream_keys`; a `get_stream_key` (the relay's recovery probe too)
is only counted as `key_reads`, never logged with its key. Every other call lands in
`writes(since)` with seq, time, action, payload, response and `ok`.

`webhook_sink.py` takes any POST path outside `/_sim/` as a Discord webhook (JSON, or
multipart with `payload_json` and files as the report send posts) and answers 204. An
empty or unparseable message gets Discord's 400 body (50006, 50109); a field of the
wrong type or size (content not a string or over 2000 characters, username not a
string, embeds not a list of at most 10 objects) gets 400 50035 with the field under
`errors`; a file over Discord's documented 20 MiB per-file default a 413 40005. None of
them is recorded; `rejected` counts them. Each message keeps seq, time,
path, username, content, embeds, file names and sizes, and `text`: content, username and
the embeds' titles, descriptions, fields, footers. `count(needle)` matches `text`
without case.

Both use `loopback_http.py`, the shared loopback base: 127.0.0.1, port 0, `Host`
127.0.0.1 or localhost with this port, no `Origin`, POST `application/json` (the sink
also multipart). In-process: `SheetSim(tabs, stream_keys).start()` with `set_tab`,
`tab`, `records` (`records(tab)[i]` is physical row i+2) and `writes`;
`WebhookSink().start()` with `messages(since)` and `count`. `.env()` gives the
`RACECAST_SIM_SHEET_URL`/`_SHEET_PUSH_URL` and `RACECAST_SIM_DISCORD_WEBHOOK_URL`
values plus `RACECAST_SIMULATION=1`, so no caller reaches Google by forgetting the flag.
Over HTTP: `/_sim/state`, `/_sim/tab?name=`, `POST /_sim/tab` (`rows` or `csv`),
`/_sim/writes?since=N`, `/_sim/messages?since=N`.

Failure injection: a rule `{"target", "delay", "status", "error", "times"}` from the
constructor (`faults=[...]`), `.fail(target, ...)` or `POST /_sim/fail` (one rule or a
list; an empty body clears them, as `.clear_faults()` does). Targets: the Sheet's
`tab:<Tab>` and `read` for gviz reads, `action:<action>` and `push` for script calls;
the sink's `path:<path>` and `hook`. Every matching rule adds its `delay`, slept through
the `sleep` seam (tests pass a recorder, never the wall clock; the default wait ends on
`stop()`). The first matching rule with a status (400-599 only) or an error answers in
place of the request, and rules behind it are not hit: the Sheet's script error is HTTP
200 `{"error": ...}`, a read error needs a status and answers an HTML error page, the
sink's error is 400 `{"message": ..., "code": 0}`, a bare status gets `{"error":
"simulated failure"}`. A faulted request never reaches the tabs or the message log.
`times` spends a rule after that many hits; `faults_hit` in `/_sim/state` counts every
rule hit.

Script Properties can be seeded out of process with `--stream-keys FILE` (JSON
`{ref: key}`) or `POST /_sim/stream-keys`, which answers only the number of refs; no
route reads a key back. `redirect=True` (`--redirect`) answers the push URL the way
Apps Script does, with a 302 to a one-time echo URL that urllib follows as a GET.
Seeded cells are formatted like `setValue` writes them (`TRUE`/`FALSE`, null empty).
`stop()` refuses new requests with 503, wakes handlers in a delay and joins them for
at most 5 s. Bodies are capped (Sheet 1 MiB, sink 41 MiB so an oversized file still
reaches the per-file check); a refused body is drained up to 1 MiB first, so the
client receives the answer. The CLIs remove their ready-file on Ctrl+C or SIGTERM
(`obs_sim.py` too).

Unverified against the real services (from memory or chosen, not measured):
- gviz on an unknown `sheet=` name: the fake answers an empty 200. Forum reports of
  gviz answering with the first sheet exist but none tests a missing name, so
  `unknown_tab="first"` offers that instead.
- gviz without `headers=1` may merge leading rows into a header; the fake never does.
- Discord's `?wait=true` (200 with the message object) is ignored: the sink always
  answers 204.
- The Discord 400 and 413 bodies (50006, 50109, 50035, 40005) and the `errors` shapes
  are written from memory; no racecast caller reads them. The 20 MiB per-file limit is
  from Discord's API reference; Nitro and boost tiers raise it, the fake does not.
- gviz types each column by its majority and exports minority-type cells blank (why the
  script pins every written cell to text with `setNumberFormat('@')`); the fake keeps
  every cell as text.
- `/exec` answers a POST with a 302 to `script.googleusercontent.com`; the fake answers
  directly unless `redirect=True`, and its echo URL stays on loopback.

```bash
python3 tools/event-sim/fakes/sheet_sim.py --port 0 --tabs DIR --stream-keys keys.json --ready-file sheet.json
python3 tools/event-sim/fakes/webhook_sink.py --port 0 --ready-file sink.json
```

`tests/test_sheet_sim.py` and `tests/test_webhook_sink.py` drive them through the relay's
own readers and writers (`post_webhook`, `SetupControl`, `HudSource`, `CrewSource`,
`parse_timer_tab`, `apply_stream_service_for_ref` on the Channel tab, get-graphics on the
Assets tab, the Discord payload builders, the relay's own `Relay._discord_post`,
`http_util.post_multipart`).

## Simulated league service (`tools/event-sim/fakes/league_sim.py`, #1253)

`league_sim.py` answers every call of `src/docs/design/league-service.openapi.yaml` under
`/racecast`: `GET /v1/event?ref=` (one two-leg event, ref `SIM-MATCH-1`, a `score` and a
`table` widget), `POST /v1/live` (a stand-in league computation from the posted rows),
`POST /v1/result` (stores the draft, a resend replaces it), `GET /v1/result?ref=&race=`
and, with `graphic=True` (`--graphic`), a `graphic_url` in every status served as
`GET /v1/graphic/<race>.png` (`graphic_body`, call `graphic`). `graphic_after=N`
(`--graphic-after`) and `stored_after=M` (`--stored-after`) count status answers per
result: the first N name no graphic, the first M read `pending`, for the follow-up.
A wrong or missing bearer key gets 401 and counts in `unauthorized`; a body off the
contract gets 400 with the reason and counts in `rejected`. Accepted calls land in
`calls(since, call)` with the User-Agent and the body, never the key. `answer(call,
status, body | raw, location)` (or `POST /_sim/answer`) makes a call answer exactly that,
for redirects, oversized and broken answers; fault targets are `call:<event|live|result|
result-status>` and `service`. `.env()` gives `RACECAST_SIMULATION=1` and
`RACECAST_SIM_LEAGUE_SERVICE_URL`/`_KEY`, which `config_overrides` puts in place of the
profile's service. The event simulation's stack starts one with a random key. Tests:
`tests/test_league_sim.py`, `tests/test_league_service.py`.

```bash
python3 tools/event-sim/fakes/league_sim.py --port 0 --ready-file league.json [--result-status stored]
```

## Simulated timing host, streaming platforms and OBS output (`tools/event-sim/fakes/`)

`timing_host_sim.py` stands in for the league's Cloudflare Worker (`src/timing-host/worker.js`)
on the publisher's side: the relay's WebSocket on `/t/<link id>/publish?v=1` with the bearer
key (401, 400 for another version, 410 after `end`), an ack per `state`. It keeps every public
body with its arrival time, the brand logos and `problems` (a frame off the protocol, a logo
that is no PNG). The public desk's Worker is the same server under `/e/<link id>/publish?v=1`
(`[event] public_desk`): it answers `have` with the items it holds, acks each `live`, and its room
is `desk()`: `live`, `fast`, `items`, `peak_kbps` (the worst ten seconds of upload), `internal`
(crew field names it was sent) and `ended`. An item or `fast` frame the Worker would drop for its
size or form is a `problem`. `drop()` cuts the connection. No viewer page, no viewer socket, and a second
publisher does not replace the first. `.env()` gives `RACECAST_SIM_TIMING_HOST_URL`/`_KEY`.

`ingest_sim.py` is YouTube and Twitch behind one `RACECAST_SIM_RTMP` port. `rtmp_sink.py`
takes one publisher at a time, so this one hands each connection to an `ffmpeg -listen` of its
own, reads the platform from the stream name (`youtube-<key>`, `twitch-<key>`) and counts
connections, refusals, bytes and the video frames ffmpeg read. `drop(platform)` cuts one
platform and refuses its new streams before they are accepted, until `restore(platform)`.

`obs_publish.py` gives the simulated OBS a stream output (`ObsState.publisher`): ffmpeg sends a
test picture and tone, not the program, to the server OBS was set to, between StartStream and
StopStream. A server off 127.0.0.1 makes StartStream fail. Tests: `tests/test_timing_host_sim.py`,
`tests/test_ingest_sim.py`.

## CTC simulation instance (`tools/event-sim/ctc.py`)

A scenario with a `[ctc]` table runs against a real CTC Manager instead of `league_sim`. It
needs a ctc-manager checkout (`--ctc-checkout DIR` or `RACECAST_SIM_CTC_CHECKOUT`, never the
scenario file; without one only `--check` runs) and its catalog seed (`ctc.catalog`, default
`~/.ctc-sim/catalog-seed.zip`). `CtcInstance` refuses when 9096 or 8790 belongs to anything
but Compose project `ctc-sim`. A missing `catalog-seed.zip` it builds first with
`ctc-sim.sh seed-catalog` (`CTC_SIM_HOME` = the seed's folder, up to an hour: CTC's demo
profile imports every GT7 car and track from GT7), so the run needs no hand step; delete the
file to take a newer GT7 catalog. A missing seed under another name stops the run. It then runs
`ctc-sim.sh reset`, `up` and `password` (stdout only, stdin closed), restores the seed through
`/admin/backup` and issues a key labelled `Test-Profile Simulation` on `/admin/racecast`, in a
headless Chromium of its own that is never recorded. The relay gets
`RACECAST_SIM_LEAGUE_SERVICE_URL=http://127.0.0.1:9096/racecast` and the key; `ctx.url("ctc")`
and `ctx.url("discord")` (the stand-in on 8790) replace `league`, and the password and key are
run secrets. `ctc-sim.sh down` follows the run and keeps the data. `[ctc] teams` (two teams,
6-12 PSN IDs each) is the run's only name table: it becomes `event.entries`
(`{"entry": "<short> <n>", "driver": <PSN ID>}`), and `cars` or `entries` beside it are refused.
`tools/event-sim/ctc/probe.toml` loads a reference CTC does not know and expects
"unknown reference".

`discord:<member>` is a member of the checkout's `sim/discord_standin/guild.json` (checked at
load once the checkout is known; the role needs `[ctc]`). Each member opens the stand-in's view
at `/view?as=<id>` in a browser context of its own and acts as a person does there: `channel`
(name), `command` (text such as `/stats`, options {name: value}, optional channel), `press`
(button: a custom id prefix or a label, on the latest message that has it), `choose` (select:
a custom id prefix, values), `modal` (fields {label: text, or a list of option values or labels for a select}), `wait` (channel, or `thread = true` for the
newest thread whose messages hold the text, contains, ephemeral, timeout in seconds), `read` (channel, last: `messages` as {author, content, embeds
[{title, description, fields [{name, value}]}], attachments, ephemeral}, and `attachments` of them all, read once the view shows exactly the stand-in's messages) and `webhook` (channel, admin only:
`url`, a run secret). An answer "This interaction failed" or a refused interaction fails the
step with its text. The stand-in's selectors live in `roles/ctc_selectors.py`;
`tests/test_event_sim_ctc_roles.py` checks them against the checkout's view when
`RACECAST_SIM_CTC_CHECKOUT` names one.

`ctc_admin` acts on CTC's admin pages (the role needs `[ctc]`). Its browser context logs in with
the run's admin password as HTTP credentials, never typed into a page. Actions: `season` (name, year, number, lineup_size,
lobby_rules: `season_id`), `team` (season, name, short, drivers: the team joins the season and
each PSN ID becomes a driver assigned to it; `team_id`, `driver_ids`), `match` (season, home,
away, legs, matchday: on the season's first match its REGULAR phase, which CTC makes with the
season, gets `legs` races per match, and the phase gets `race_scoring` and `match_scoring` by
name; `match_id`, `race_id`, `race_ids`, `ref`, `matchday_id`), `race_scoring` (name, race and
quali point lists, fastest_lap, entered position by position through the points editor; returns
them as `race`, `quali`, `fastest_lap`),
`match_scoring` (name, win, draw, loss), `discord` (season, webhooks {channel: url}, roles {short:
role}, picks_channels {short: channel}, stewards {channel, roles}, category: names in the
stand-in's guild), `register` (command: picks, lineup or stats), `match_channel` (match:
`channel`), `open_picks` (matchday), `approve_pick` (race, reason), `pick_review` (race: the review page's
`comparison` rows {field, existing, submitted, same}, publication `state`, confirmed `version` and
`published` fields), `publish` (match, outputs,
teaser), `matchday_settings` (matchday: Post Matchday Schedule), `pairings` (matchday: Post Matchday
Pairings, the Matchups graphic), `power_rankings` (year, number: Power Rankings' Download PNG in the
initial rating order; `downloaded`), `overlay` (race: Generate Overlay
Graphic, the HUD overlay a league event load puts on air), `start_in` (race, minutes: the
stored UTC `start`), `apply_lineup` (race, team: `status`, `drivers`), `review_draft` (race:
racecast's draft as `rows` {team, driver, position, quali}, `teams` {short: drivers}, `notes`,
`totals` and as numbers `home` and `away`), `save_draft` (race), `publish_scores` (match, kind: provisional or final),
`incident_window` (match, minutes: binds the pairing and opens reporting until the next whole
minute, entered in Berlin time; `deadline`, `state`), `rule` (match, party, text, timeout: waits
for the case thread, then saves and publishes the ruling; `case`, `ruling`), `move_back` (race,
driver, places) and `results` (race), both answering like `review_draft`. A form waits up to 30 s for CTC's answer; a CTC error page, field error or
error flash fails the step with its text. The admin pages scroll by design, so a control below
the viewport is no finding (`page_scrolls`). `tools/event-sim/ctc/setup.toml` sets CTC up for a
match through these pages and asks `/stats` as a team manager. `tools/event-sim/ctc/matchday.toml`
plays a whole matchday: picks, lineups, the race on air, the racecast draft, two incident reports,
both rulings, the penalty in the results editor and the final scores. Its `check_*` steps
compare the numbers across CTC, racecast and Discord; nothing chains after them, so one run
reports every broken check.

## CTC matchday simulation (`tools/ctc-matchday.py`)

One command plays a whole CTC matchday against the local CTC simulation instance and its
Discord stand-in, and with `--record` films it:

```bash
~/.venvs/racecast-e2e/bin/python tools/ctc-matchday.py --ctc-checkout ../ctc-manager [--record DIR] [--obs sim|real] [--music MP3]... [--out DIR]
```

It refuses a directory without `sim/ctc-sim.sh` (exit 2), runs `event_sim.py --scenario
tools/event-sim/ctc/matchday.toml --no-skips` with that checkout and returns its exit code. With
`--record` a passing run then goes through `build-event-video.py DIR`, and the film lands under
`runtime/event-video/`. The report goes to `--out`, by default `runtime/ctc-matchday/`.
On the stage CTC's admin pages and each Discord view stand only around the captions of their
own steps, the racecast pages from the match on, and from "After the race" only CTC and Discord.
With `--record` the default is `--obs real`: the Mac's OBS records the program view, the
broadcast with CTC's graphic on air. That run takes over the user's OBS configuration for its
duration: `obs_real` refuses a running OBS, backs the configuration up and restores it at the
end. `--obs sim` records without a program view. `--music` (repeatable) gives the film its
soundtrack. A CTC run refuses `--trace`, because Playwright traces record the admin's Basic login.

Prerequisites: a ctc-manager checkout with Docker, the catalog seed (`ctc-sim.sh seed-catalog`
once, or the prelude builds it on the first run), Playwright with Chromium in the Python that
runs the command, and ffmpeg for the film. The prelude (see "CTC simulation instance") resets
and starts `ctc-sim`, restores the seed and issues the run's key, unrecorded.

The roles: `ctc_admin` (CTC's admin pages), `discord:admin`, `discord:alpha-manager` and
`discord:bravo-manager` (the stand-in's view), `drivers`, `race_control`, `director`, `producer`
and `api`. The film has three chapters: before race day (pools, picks, approval, lineups,
schedule and preview), the match (qualifying, the race with pit stops, the live-score widget
and CTC's provisional graphic on air) and after the race (draft review, provisional scores,
two incident reports, both rulings, the penalty and the final scores). A run takes about
15 minutes.

## League widgets browser run (`tools/e2e-league-widgets.py`, #1255)

Playwright Python, CI `visual` job. A synthetic profile loads the simulated league event;
the real Control Center builder places both widgets and saves; a relay handler with a
`league_widgets.Live` against `league_sim` serves the Director Panel and the HUD. It shows a
widget from the panel, checks that markup in a label stays text, then answers 503 and
waits for the 30 s hold to hide the widget and for the panel to name the reason (about
35 s). `--shots` refreshes `cc-league-widgets.png` and `director-panel-league.png`.

## League replay (`tools/league-replay.py`, #1253)

Plays a race recording (`race-recording-*.sqlite`, opened read-only) against a league
service as live state, one call per 2 s of race time (`--speed` faster), through
`league_service.post_live`, and prints the widget values it answers. A league builds its
endpoints against real race histories with it. The key comes from `LEAGUE_SERVICE_KEY`
or `--key-file`, never argv. A recording keeps no team, number or lap time; its time
gaps go out as `gap_s`/`interval_s` (`gap_s` null for a lapped car). `--dry-run` prints
the first body. `tests/test_league_replay.py` plays a synthetic recording against the
simulated service.

```bash
LEAGUE_SERVICE_KEY=... python3 tools/league-replay.py REC.sqlite --url https://league.example/racecast --ref M-12 --race leg-1 --speed 10
```

## Stream stub (`tools/event-sim/fakes/stream_stub.py`, #1231)

Stand-ins for `yt-dlp` and `streamlink` that serve `sim://<name>` channels and refuse
every other address; they open no connection. `StreamStub(dir).install()` writes them into
`dir`, and `.env()` gives `RACECAST_SIMULATION=1` and `RACECAST_SIM_STREAM_BIN=dir`.

- yt-dlp resolves a live channel to `http://sim.invalid/<name>/<height>.m3u8` and prints
  `rcq <height> 25`, the height being the `-f` cap and at most 360. `.invalid` never resolves, so the
  relay's one manifest probe per resolve fails at the network guard and reports nothing;
  that refused lookup is expected, not a leak. Offline,
  upcoming and ended exit 1 with the text `classify_source_state` reads; the live-status
  print answers `is_upcoming` or `was_live`. Downloads, `--cookies-from-browser` and real
  URLs exit 1, an unknown flag exits 2.
- streamlink maps only that URL or a bare `sim://<name>` back to a channel and writes
  MPEG-TS on `--stdout`. It reports version 8.2.0, and its help lists
  `--stream-segmented-queue-deadline`.
- `--player-external-http` behaves like streamlink's: one player at a time, each with a
  fresh pull, and after a stream ends or goes offline the server waits for the next player
  until it is killed. It binds `127.0.0.1` only, where the real tool binds every interface,
  and never shares the port with another listener (`SO_EXCLUSIVEADDRUSE` on Windows), so a
  busy port exits 1 at once, the relay's fast-exit case (#143). `SO_REUSEADDR` on POSIX lets
  a restart rebind a port a killed server left in TIME_WAIT.
- `tests/test_stream_stub.py` feeds every yt-dlp and streamlink argv the relay,
  `loopstream`, racecast's smoke probes, `get-media` and both cookie exports build through
  the stand-ins' parsers, so a new flag in `src/` fails there.

The picture comes from ffmpeg: `testsrc2` at 640x360 and 25 fps, mpeg2video and mp2 in
MPEG-TS. It carries stint, commentator and channel as drawtext from `label.txt` in
fontconfig's default font; if drawtext fails, the pull logs it and goes on without text.
An 18-cell strip, a band of a thirtieth of the picture (at least `STRIP_MIN` = 8 px) under
the demo Overlay's opaque lower panel (`OVERLAY_PANELS`) and above the HUD's team row, holds
the channel's `code` and stint, and the audio is a sine at `tone_hz(code)`. A stream's id is
`sim:<name>` (`video_id`), never one a YouTube id check accepts.
`decode_identity(rgb, w, h)` reads `(code, stint)` back from a grabbed frame. The stand-in
copies ffmpeg's output itself, so killing it leaves ffmpeg on a broken pipe. A freeze,
a stall's end or a text fallback starts a new ffmpeg; `TsSplicer` forwards whole 188-byte
packets only, continues each PID's continuity counter and gives the new run an
`-output_ts_offset` two frames past the last PTS sent (or the wall clock after a gap), so
PTS and PCR keep rising across the seam. Both are 33-bit 90 kHz values and would wrap after
about 26.5 hours of one pull, longer than any simulated event.

The `card` look (`StreamStub(look="card")`, `install --look card`, stored in `stub.json` so
the stand-in processes read it) is what a record run's feeds show: the demo overlay's
colours (`profiles/demo/overlay/hud.css`) with a slowly moving `gradients` source, and
overlaid the images in `DIR/cards/` (`card_paths`): `<channel>.png` with the stint and the
commentator's name, and a clock whose `hand.png` turns once a minute over `dial.png` from the
pull's offset, so a restarted ffmpeg does not reset it. The clock sits centred under the
title (`card_clock`), clear of the HUD's logo and lower third and the dashboard's map. A record run renders those images
with Playwright's Chromium before the relay starts; ffmpeg draws no text, because stock
builds such as Homebrew's lack `drawtext`. A channel the `stream` role creates during the
run, or whose stint or commentator it changes, gets its card rendered in the run's browser
before the stub serves it (written to a temporary file, then renamed). A channel without
images shows the bare card. A
frozen card is still and has no clock. The identity strip, the tone and one thread per stage
stay as in the pattern look.

Control for the scenario engine: each channel is `<dir>/channels/<name>.json`, which every
running pull reads every 0.2 s; an unreadable file keeps the last state, and a Windows
sharing violation is retried briefly. Names are case-insensitive (stored in lower case),
and the Windows device names `con`, `prn`, `aux`, `nul`, `com1`-`com9` and `lpt1`-`lpt9` are
refused. Every change runs under an `O_EXCL` lock file (`channels/.lock`; one older
than 10 s is renamed aside and removed only if it is still the file seen stale), so several controllers may share a directory. Times are epoch seconds; `at` defaults
to now, `until` to the next `clear`.

- `channel(name, stint=, commentator=, status=)` creates or updates a channel, and a new
  one is live. A directory holds at most 255 channels, since the identity strip carries an
  8-bit code; the 256th is refused. A status other than `live` ends the running pulls.
- `cut(name, at=None)`: the pulls running at `at` end like a finished stream (exit 0);
  later pulls play, so the relay recovers at once.
- `stall(name, at=None, until=None)`: pulls in the window send nothing. The relay's
  byte-stall watchdog kills a pull that had sent bytes; one that sent none, such as the
  re-pull inside the window, gives up after `stream_timeout` (60 s, streamlink's default
  `--stream-timeout`, set by `StreamStub(stream_timeout=)` or `install --stream-timeout`
  and stored in the directory) with a read timeout and exit 1.
- `freeze(name, at=None, until=None)`: pulls in the window send still colour bars with
  the identity and the tone at the normal rate, a freeze only the picture shows.
- `clear(name)` ends a stall and a freeze, running or scheduled.

```bash
python3 tools/event-sim/fakes/stream_stub.py DIR install
python3 tools/event-sim/fakes/stream_stub.py DIR set comms2 --stint 2 --commentator Ben
python3 tools/event-sim/fakes/stream_stub.py DIR freeze comms2 --until 1790000000
```

Windows: racecast starts the stand-in by its absolute path (`simulation.tool`), and a
stand-in there must be an `.exe`. Each stand-in there is distlib's console launcher, `t64.exe`, `t64-arm.exe` or `t32.exe`, the
one pip's own scripts use. The stub reads it from the pip wheel ensurepip bundles or from
an installed pip and appends `#!<python>` and a zip with `__main__.py`; the launcher runs
the interpreter on its own file. Elsewhere a stand-in is an sh/Python script, mode 0o700. `install()` may run again while
pulls run: it writes each stand-in to a temporary file and replaces it, moving a running
`.exe` aside on Windows (a later install removes it), and removes only the work dirs
(`pulls/<pid>-<thread>`) of stand-ins that have ended; a pull recreates its own if it goes
missing. A relative `--ffmpeg` path is made absolute.
The CI e2e job sets `OBS_SIM_REQUIRE_FFMPEG=1`, so the real-ffmpeg tests cannot skip there,
and only there do they also require drawtext to find a default font.
CI installs that ffmpeg through `.github/actions/apt-install`, which skips the runner's
regional apt mirror, reads only the image's Ubuntu sources and fails within its time limit instead of hanging.

## Event simulation engine (`tools/event-sim/event_sim.py`, #1232)

Runs a scenario against the fakes above plus the real relay and Control Center, and writes
`OUT/report.html`, `OUT/report.json`, `OUT/shots/` and `OUT/logs/` (spec
`docs/superpowers/specs/2026-11-21-event-simulation-design.md`). Exit 0: no hard finding;
1: a hard finding; 2: the scenario or the stack did not start. Ctrl+C, SIGTERM and SIGHUP
(unless nohup ignores it) stop a run the same way: teardown, work dir removed, the report so
far, exit 128 plus the signal. SIGTERM and a SIGINT that a background start ignored are
handled again. While the engine runs, a signal is only recorded (raising inside a sync
Playwright call breaks its dispatcher); the engine raises it between steps and in its waits,
within a poll. On local Linux the caller forwards them to the contained run through its stdin
(`e2e_safety.enter(..., stop_pipe=True)`) and waits up to `STOP_GRACE_SECONDS` for its
teardown (a second signal ends that wait). A signal during the teardown waits until the report
is written; a stop while the stack starts still writes one, and a stopped `--repeat` set still
writes its summary. Not in `tools/run-tests.py`;
`tests/test_event_sim_engine.py` covers the engine with in-process fakes and a fake clock.
Each page role's last JS heap, DOM node and event listener counts (Chromium's Performance
metrics, also `page(role)`'s `heap_mb`, `dom_nodes`, `listeners`) go into the report's
`pages` when it closes. Timing, failure snapshots and traces: see "Hunting a flake" below.

```bash
python3 tools/event-sim/event_sim.py --scenario smoke --out DIR   # bundled name or a .toml path
python3 tools/event-sim/event_sim.py --scenario smoke --check     # validate only, starts nothing
python3 tools/event-sim/event_sim.py --scenario smoke --out DIR --no-skips   # a skipped step fails the run
python3 tools/event-sim/event_sim.py --scenario desk-fit --out DIR --no-skips   # layout check, #1267
python3 tools/event-sim/event_sim.py --scenario red-flag --out DIR --no-skips --repeat 12 [--load cpu:2]
```

`desk-fit` runs the `fit` action of the Race Control desk, the Director Panel and the
Commentator Cockpit (no live-column control may need scrolling at 1440x900) with requests
waiting, a red flag with a class lap row (`[event] classes` gives the roster a Class column),
a graphic request under a two-row panel header, and in qualifying. Its 14 cars drive only
while the cockpit's fit with `rows = 14` asks for every timing row in view (ROWS_SCRIPT, `rows`
selector), then park; no step waits on a lap.

`--no-skips` is for a run that must have its browser (the workflow): every skipped step
and every missing screenshot becomes a hard finding. The generic `page` role is skipped
without a browser too.

`stack.Stack` runs the Sheet, sink, stream stub and OBS in process. It copies `src/` and
`profiles/demo` into a temporary app home and starts `racecast --simulation relay run` and
`racecast --simulation ui` there, so the relay.mode stamp, the console secret
(`secrets.token_hex`, passed as `RACECAST_CONSOLE_SECRET`) and every runtime file stay out of
the checkout. Inherited `RACECAST_*` values are dropped. Ports are free loopback ports,
never 8088, 8089 or 53001-53003: `RACECAST_SIM_RELAY_PORT` points the relay and the Control
Center at the same control port, `RACECAST_SIM_FEED_PORTS` gives every relay start of this
app home (also the Control Center's Restart) the run's feed ports, and the OBS collection's feed inputs and relay browser
sources are rewritten to this run's ports (`port_map`). Once the relay answers, the stack
writes `relay.pid` (the control port's holder) and the `relay.profile`/`relay.mode` stamps
into the temporary app home, as `relay start` would, so the Control Center reports it alive. `--keep-work` keeps the app home. Screenshots of pages use Playwright's
own Chromium, as `tools/e2e.py --visual` does (local setup there); without it they are soft
findings.

Lifetimes: a scenario's `max_minutes` (default 12, at most 120, the spec's CI timeout for
`full`) ends the run. Each service runs under `tools/e2e_child.py` and, on local Linux, the
whole run inside `e2e_safety` containment, both for `max_minutes` plus 10 minutes for start,
teardown and report. Only the event simulation opts into more than 900 s
(`e2e_safety.enter(..., long=True)`, `e2e_child.py SECONDS --long -- ...`), capped at
`e2e_safety.LONG_MAX_SECONDS` = 7800; everyone else keeps 900 s or the `MAX_SECONDS` they set.
A scenario with `[event] second_producer` gets a unit of 768 tasks (`stack.unit_limits`): its two
relays pull four feeds at once, which 512 tasks do not hold. Memory and CPU stay the default.
The unit's 2 GiB memory cap still applies: `full` does not fit into it and runs in the
`event-sim.yml` workflow, where the hosted runner is the boundary and no unit is used.
A check's timeout is cut at the end of the run, and a step that has not run by then fails,
so the report is written inside the lifetime.
It shares the one E2E unit: run it after, not beside, `tools/e2e.py`.

Scenario (`scenario.py`, TOML): `name`, `description`, `max_minutes`, `wait` (default
trigger timeout), `[event]` with `stints`, `stint_laps` (one count per stint for the Schedule's
`Laps` column, which is empty without it), `track` (a GT7 layout id), `track_length_m`, `cars`
(1-15), `classes`, `parts` (0-9), `qualifying_part`, `seed` and `[[event.commentators]]`
(`name`, `channel` for `sim://<channel>`, `stint`, `scheduled` = the Schedule row has the link
from the start); an unknown key or a value the stack would refuse fails the load (`--check`),
`[sheet.tabs]` (replaces tabs built from the event), `[tolerances] state_s` (default 2) and
`[[step]]`: `id` (default `do`, unique, letters, digits, `_` and `-`, no dot), `at`, `role`
(`kind` or `kind:instance`, the instance letters, digits, space, `.`, `_`, `-`), `do`, `args`,
`expect`, `soft`, `timeout` (per check, default 5 s), `usual` (the time the checks normally take,
above `state_s` and up to `timeout`), `wait`, `shot` (a name, or
`{name, role, element}`) and the walkthrough film's `caption` (the line shown while the step
runs), `chapter` (a chapter title starting here), `focus` (the views to enlarge: 1, 2 or 4
of the run's page roles and `program`; four are the quarters of a driver swap) and `card`
(`{title, subtitle}` of a title card before the chapter the step opens; needs `chapter` and `caption`).
The film's top-level `intro` and `outro` take the same table. Only a record run reads
these, into `timeline.json`. The stint of a `submit_link` or `approve_link` must be a
label of the served Configuration tab's Stints column, the event's stints plus the Qualifying
tab's labels, since the relay writes no other; the load refuses any other. `at` is a duration since the run started, `after:<id>[+dur]`
(after that step ended; skipped when it failed), `lap:leader=N` (`race.lap >= N`) or
`state:<name>` (`race.state`); the leader's lap is the relay's `race.lap.leader`. `${id.key}` in args reads an earlier step's result; such a
step waits for that step and is skipped when it failed. `after:` and `${...}` must name an
earlier step in the file (a typo, a forward or a mutual reference is refused at load).
A file with a `[part]` table plays a cut of another scenario: `of` names the whole beside it,
`from` and `to` the first and last step id of the cut. Only `description`, `max_minutes` and own
`[[step]]` tables stand beside it, everything else comes from the whole. The own steps run
before the cut: `copy = "<id>"` takes that step of the whole, and a step without `at` follows the
one before it.
Names that become files (scenario, shot) are letters, digits, `.`, `_`, `-`, start with a
letter or digit, and are no Windows device name (`con`, `nul`, `com1`, ...).

Scheduling: one executor, one action at a time. Each tick it runs the first step in file
order whose trigger fired, so a step that waits never holds back a later one whose trigger
fires first; `after:` gives an explicit order. A trigger is armed at its earliest moment:
its time, the referenced step's end plus the offset for `after:` (unarmed until that step
ran), or the run start for a race trigger. One that has not fired within `wait` of being
armed (default: until the run ends) fails the step hard. A step's own `expect` checks run
inside its action.

`expect` (`expect.py`) is a restricted expression over the roots `relay` (`status`, `up`,
`port`, `get(path)`), `relay_b` (the same reads on producer B's relay, a root only with
`[event] second_producer`), `obs` (`scene`, `preview`, `streaming`, `recording`, `state`,
`program_feeds`, `program_channels`: the stub channels whose identity strip the visible
program feeds show, `shown(scene, source)`: whether that scene's item of the source is
visible, unresolved for a scene or source the collection lacks, `covers(scene, source)`: the item is
shown and, under a real OBS, the scene's picture is the source's own, so an opaque full-frame
graphic's show fade is over), `sheet` (`tab(name)` or `sheet.<tab>`: records, index 0 is the first row
under the header; `writes`, `write_count(action)`), `webhook` (`count(text)`, `messages`,
`rejected`), `race` (the relay's `/drivers/race`), `page(role)` and `result(step_id)`; `league` (the simulated league
service, not with `[ctc]`: `live_count`, `rejected`, `unauthorized`, `result(race)`, and `paths('')`
or `paths('entries')`, every field path the live state ever carried outside or inside its rows),
`timing_host` (only with `[event] timing_host`: `connections`, `connected`, `states`, `ended`,
`problems`, `brands`, `last`, the same `paths` plus `paths('league')`, and `lag`, the shortest time in seconds a car's lap
reached the host after the undelayed live state, and `desk`, the public desk's room), `ingest` (only with `[event] simulcast`:
`youtube` and `twitch`, each `connected`, `connections`, `refused`, `bytes`, `frames`); with
`[ctc]` also `ctc` (`result(ref, race)`: status, message and graphic_url of the racecast
result, `event(ref)`, both read with the run's key) and `standin` (`log`: every write CTC sent
to the Discord stand-in as `{method, path, channel_id, place}`, the channel taken from the path, the
targeted thread or the channel its webhook posts landed in, `place` its name or a thread's
parent's name; `messages(name)`: a guild channel's
messages, oldest first). While a check waits out its `timeout`, `race`, `relay.get(path)`, `page` and the other roots are read again on each try, but `result(step_id)` stays what the step's action returned once: a check that waits for state to change reads it from `race` or `relay.get(path)`. Keys
match without case, spaces as `_`. Only comparisons, `and`/`or`/`not`, `+` and `-` on numbers, literals, attribute
and index access, probe methods, `len`, `sorted` and these helpers parse: `pluck(rows, key)` (the
key of every row, in order), `row(rows, key, value)` (the first row with that value),
`drift(before, after, key)` (the largest change of a number between rows of the same `entry`,
for gaps after a restart), `swaps(before, after, key, margin)` (the `[ahead, behind]` pairs
more than `margin` apart in `before` that `after` lists the other way round),
`unchanged(before, after, key)` (the entries whose value stayed, e.g. a driver after a
stint change), `having(texts, word, ...)` (the texts holding every word, e.g. a timing
row), `number(text)` (the whole number a text shows, e.g. a widget value) and
`outside(items, allowed)` (the items not in `allowed`). Helpers take positional arguments
only; anything else, a `_` name or an unknown root is refused at load. A value that cannot be read yet keeps the check pending until its timeout.
A probe, a method or a function is never a value or an argument. Checks are polled, so they
must have no side effects: `relay.get` takes one literal path from `probes.RELAY_READS`
(`/status`, `/drivers/race`, `/drivers/race/recording` and the read-only `.../data` routes
such as `/setup/data`, `/league-widgets/data` and `/health-monitor/data`). Any other path, a control such as `/next` or
`/setup/set/...`, is refused at load and again before a request is sent; so is any member of
`ctc` or `standin` beyond the reads above.

In a run with `[ctc]` every page role aborts the requests that leave the machine (anything but
`127.0.0.1` and `localhost`). `page(role).blocked` counts them per host, and the first request
to each host is one soft finding; the page's own "Failed to load resource" line for it is not
reported again. Only those requests are routed: Playwright holds a routed request until Python
next calls into it, so routed loopback polls stalled every page while the engine waited.
Runs without `[ctc]` load pages as before, external fonts included.

Findings (the report's legend says the same): hard is an action error, an `expect` still
false at its timeout, a trigger that never fires, a script error on a page, a traceback in a
service log (the captured output and the relay's own `runtime/demo/logs`). Soft is a `soft`
check, a check slower than `state_s` or its step's `usual`, a failed resource load on a page, an ERROR line in a
service log (each distinct line once, with its count), a missing screenshot. A wait over
`state_s` that stays within `usual` is no finding, the report lists it under "Waits within their
usual time". Set `usual` from passing runs, CI included, with half as much again on top.

Writing scenarios against the relay:
- A cockpit submission names the stint by its Schedule label: `stint = "Stint 2"`, not `2`.
- The stack pins auto-arm (`RACECAST_MANUAL_FEED_ARM=0`): a feed pulls its stint as soon as
  the link is in the Schedule, so no step arms one. Before a program check or a handover,
  wait for the feed with a check such as `relay.status.feeds.A.state == 'serving'`, or
  `relay.status.handover_next.stint == N` plus
  `relay.status.feeds[relay.status.handover_next.feed].state == 'serving'` for the incoming feed.
- The relay's feed cover hides a feed for about 25 s after it starts, so a program identity
  check needs a timeout of a minute or more.
- A new lobby's driver takes a team over only after standing in the box for the relay's box
  hold (1.5 s): release the cars a few seconds after `next_lobby`, never in the same moment.
- Start event parks OBS on Standby unless it streams: a scenario that restarts mid-event goes
  live with a Part first, as a real event does.
- `.class` is a Python keyword: read a row's class as `row(...)['class']`.

Roles (`roles/`): a class with `kind`, registered with `@roles.register`; a step's `role`
is `kind` or `kind:instance`, one instance per string, opened on first use and closed at
the end. `do = "x"` calls `act_x(args)`; a dict it returns is the step's result.
`StepError` is a hard failure, `ctx.finding("soft", text)` a soft one, `Unavailable` skips
the step, `page()` feeds
`page(role)`, `shot(path, element)` writes a PNG or raises `ShotUnavailable`, `close()`
returns late findings. `ctx` (`engine.RunContext`) has `url(service)` (`relay`, `ui`, `obs`,
`sheet`, `sink`, and `relay_b` with a second producer), `token(name)` (a console token for a crew name), `stub`, `obs`, `event`
(the scenario's `[event]`), `event_link(kind)` and `browser()` (a shared headless Chromium,
None without Playwright). Built in
(`roles/builtin.py`): `api` (`get`/`post` with `service`, `path`, `as`, `json`, `status`),
`obs` (`scene`, `request`, `opaque`; its shot is the program), `stream` (`channel`, `cut`, `stall`,
`freeze`, `clear`), `relay` (`kill`: ends the process that holds the run's control port and
that the app home's `relay.pid` names, as a crash would, nothing else) and `page` (`open`
with `service`, `path` starting with one `/` on that service, `as`, `wait_for`, `viewport`
[width, height] and `mobile` (a phone's touch browser, no desktop scrollbar) on the first open, e.g. an OBS page at 1920x1080; tokens are redacted from what it reports; the base of the party
roles below; `wait` with `selector`, `seconds` (default 30, at most 120) and `fresh`, which
first waits until the selector no longer shows, so a state the page turns over on its clock,
such as the tower's GAP and INT phase, is caught as it begins). A page's repeated console
error is one finding with its count, and its requests after its service stopped are one more.

### Hunting a flake: timing, failure snapshots, traces, `--repeat`

A flaky step is never fixed by a longer timeout or a retry. The run records what is
needed to explain a failure at the moment it happens.

- Timing. Every step's `actions` in `report.json` lists each page action with its
  seconds, nested by `depth`: `open`, `control` for a control found, visible, enabled
  and scrolled to, `click`, `fill`, `choose`, `request` for the page's own request until
  it is answered, `wait` for the page showing the result, and each `shot`. Calls inside a
  `wait` are its polls, not actions. An action over its budget, `roles/builtin.py`
  `BUDGETS` or else 2 s, is a soft `slow:` finding under the role that acted, a parent
  only when no inner action explains it. A `wait` has no budget: its older 2 s soft
  finding stays. The report lists the slowest actions of the run.
- Host state, `hoststate.py`, Linux only and None elsewhere. Each step's `host` says
  what the run got meanwhile: `cpu_s` of the unit, `unit_cpu_stall_s` and
  `cpu_stall_share` from the unit's `cpu.pressure`, `throttled_s` from the 200 % quota,
  the unit's IO and memory stall, the host's CPU, IO and memory stall, the host's swap-in
  and swap-out pages, new `oom`, `oom_kill`, `high` and `max` memory events and the
  unit's memory peak. The E2E unit runs at `CPUWeight=10`: other work on the machine
  starves it without any throttling, which the stall shows and `throttled_s` does not.
  A step during which this run's memory cgroup OOM-killed a process is a hard finding of
  its own with the kill, the `memory.max` events and the peak, because a killed renderer
  otherwise surfaces later as a timeout.
- Failure snapshot. A step that fails, and a screenshot that fails, also one a step
  takes of another role's page, leaves one in the step's `snapshots`: the host and unit
  state, the change since the step began, every process of the run's cgroup with its CPU
  seconds and major page faults, and for a page role `PageRole.diagnose()`. That is the
  URL, whether the page answers within 2 s and how fast in `alive` and `answered_s`,
  `visibility`, `focus`, `ready`, the title, Chromium's Performance metrics, the CPU
  seconds of each browser process and the last 30 console lines and failed requests. A
  hung page is asked nothing more. Then a picture of the whole page, `shots/fail-<step>.png`
  or `fail-<step>-shot.png` for a failed screenshot, with how long it took: a picture
  that takes 0.1 s right after an 8 s timeout says the page was alive.
- Long tasks and CPU. Each page records its long tasks, the main thread busy 50 ms or
  more, and its long animation frames with the scripts that ran in them,
  `LONG_TASK_OBSERVER`. A step that failed or was slow lists every page's within the
  step in `long_tasks`, and each process's CPU seconds and major faults over the step in
  `cpu`. Every shot carries its own `host` and `cpu`. A long task with about as much
  renderer CPU is page work, one with little CPU is waiting.
- Failure class. A failed step or screenshot whose window, up to the failure itself,
  the unit spent `engine.STARVED_SHARE` of or more waiting on IO or memory gets a class
  on its timeout or failed-check finding. `host starved` needs the host's own IO or
  memory stall over the same share; new `memory.max` or `memory.high` events of the unit
  make it `unit at its memory cap`. The finding stays hard and carries the values.
- Admission. `e2e_safety.enter` names a busy E2E unit and starts no unit while the host
  is short of memory. It needs MemAvailable of the unit's cap plus `MEMORY_MARGIN`, 512
  MiB, and memory PSI avg10 of at most `PSI_SOME_AVG10_MAX` some and
  `PSI_FULL_AVG10_MAX` full. Under more pressure it waits up to `PRESSURE_WAIT_SECONDS`,
  then refuses with "host under memory pressure:" and the values. A missing PSI file
  never blocks, and a hosted CI runner enters no unit and is not checked.
- Traces, off by default. `--trace fail` records a Playwright trace of every page, DOM
  snapshots and screencast, in one chunk per step and keeps the chunks of a step that
  failed, left a snapshot or had a slow action as `traces/<step>-<role>.zip`; `--trace
  all` keeps every step's. Tracing is heavy: Playwright keeps the session's screencast
  and resources in temporary files, which the run's memory pays for on tmpfs. Trace a
  short scenario, or a run outside the unit. Open a trace with `playwright show-trace
  FILE`. A zip holds what the page sent and received, the run's console tokens included:
  they die with the run's secret, but treat the zip as the report's private part.
- The long task observer and a trace's DOM snapshots run in every frame, so Chromium
  logs "Blocked script execution in 'about:blank'" for a sandboxed one, such as the
  Control Center's report preview. A page role keeps that line out of its script errors
  and reports how often it came as one soft finding.
- `--repeat N`, 1 to 50, runs the scenario N times into `DIR/run-NN/`, one contained E2E
  unit run after the other, and waits up to 30 min while another run holds the unit. A
  `DIR` that already holds a `run-NN` is refused. `DIR/summary.html` and `summary.json`
  give pass, fail or not run per run, the failed steps and hard findings, and
  min/median/p95/max of every step's duration and every top-level page action. A run
  passes only with exit code 0 and an ok report; one without `report.json` did not run.
  A shot's tail shows there long before it fails. `--load cpu:K`, K from 1 to 4, starts
  K busy workers inside the run once the stack is up, under `tools/e2e_child.py`: they
  share the unit's 2-CPU quota with the relay and the browser. Load outside the unit
  starves it through its weight instead and is not offered.

How to hunt: run the flaky scenario with `--repeat 12 --no-skips`. Read `summary.html`
for the failing step and the tail of its actions, then that run's report: the slow
action, its `host` and `cpu`, the failure class and the snapshot. A rare failure seen
once is not reproduced until a test forces its cause, and clean runs after a fix prove
nothing on their own. Do not edit `tools/event-sim/` while a set runs, because each run
imports it anew: hunt from a separate worktree.

Each run owns one work dir under `/tmp/racecast-sim-*`, with the app home and, through
`TMPDIR`, the browser's temporary files, and removes it at the end. While it exists,
`OUT/work-dir.txt` names it; an `OUT` that still names one is refused. After a killed
run, remove that path. Never clean up `/tmp/racecast-sim-*` or
`/tmp/playwright-artifacts-*` by pattern: another agent's run may be using its own.

### Role drivers (`roles/party.py`, `roles/drivers.py`, `drive.py`, #1233)

One class per party. A page role opens its page in its own browser context on its first
action and acts on the controls a person uses; the drivers have no page. Every page role
also has `close`. It ends the page and its recording, the film takes the view off the stage,
and the role's next action opens both anew. The full scenario closes the producer, the driver
page and each cockpit while the film does not need them, so a record run encodes fewer pages
at a time.

| Role (`role =`) | Surface | Actions (`do =`) |
|---|---|---|
| `producer` | Control Center `/` | `open`, `pick_track` (track), `race_settings` (formation, finish_mode, laps), `flag_signals` (on_air: chip, graphic, both or off in the Event Profile view's Flag signals select; a choice it already shows is `kept` and sends nothing), `start_event` (stint, qualifying), `stop_event` (its result also has what the stop left behind: `report` and `review` for a file written, `report_sent` for the Discord message, `relay_pid`, `invite`, `timing` and `simulcast` (its service) while they still exist, `feeds_released` with the feed inputs OBS was told to rebuild, which a real OBS cannot tell, and `scene_kept`), `relay_restart`, `race_setup` (name, laps, mandatory_stops: the Telemetry view's Race setups, a new setup in use with its Race session and Save to setup), `radio_settings` (engineer, lap_updates, race_reports, pit_interview, voice, speech: the named switches of the Driver radio setup, then Save profile radio settings; result every switch and `agent`), `recordings` (the Telemetry view's Refresh recordings; result `recordings`, `count`), `league` (ref, timing_page: loads the league service event on the Event Profile view; result `title`, `races`, `installed` {name: slot} and `warnings` when there are), `graphics_labels` (Event Profile, Assets, Refresh labels: the Sheet's aliases without downloading files), `report` (seconds, scroll: the Report view's Generate report, the preview scrolled by the wheel), `race_review` (seconds: Download of the newest race review, opened in a tab of its own, the view `producer:review`; result `moments`), `review_moment` (kind, n, seconds: the review's Show of that moment), `review_close` |
| `director` | Director Panel `/panel` | `open`, `approve_link` (stint; `area = "schedule"` approves it in the Schedule area's pending list, which also holds the stint on air and a qualifying link), `schedule_link` (stint, url: the link typed into that stint's Schedule row, then SAVE; result `in_sheet`, false while the row reads IN RELAY), `next`, `scene` (scene: a program key such as Stint, Split, Standby, Intermission), `graphic` (name, scene, on), `league_widget` (title, on: the Race area's SHOW or HIDE of that league widget, kept when it is already in that state), `league_take` (waits up to `timeout`, default 120 s, for the league result graphic, then USE AS RACE RESULTS), `pov` (on), `telemetry` and `rec` (on: the TELEMETRY and REC keys of a solo POV panel, pressed only when the key reads the other state after the panel's next poll; result `on`, `pressed`), `hud` (field, value), `mode` (mode), `start_part`, `end_part`, `red_flag` (on), `show_dashboard` (on), `cue` (text, target, level), `chat` (text, name), `play` (media: intro, trailer or outro; returns at the end of the loop the clip plays, from OBS's `mediaDuration` and `mediaCursor` read after the air light: the panel shows no media state and the clips loop), `timer` (duration H:MM:SS, typed into the Timer SET… prompt), `timer_key` (key: START, RESET, HIDE or SHOW), `live_timing` (on: the program bus's LIVE TIMING key, toggled from the light the panel polled), `quali_result` (on: the QUALI RESULT key under it in qualifying, toggled from the light the status poll lit), `display` (compound, fuel: the Race area's Dashboard tab switches, one already in that state kept), `arm` (on: ARM or STOP of the live column's key, which works the off-air feed; with `feed` A or B the ARM or STOP of that feed's Troubleshoot row, the only way to arm the feed on air; fails when the key offers the other press or the relay refuses; result `feed`, `on`), `pov_link` (url, name: the Schedule area's POV row, then SAVE; result `in_sheet`), `pov_feed` (key: RELOAD or STOP, the POV keys of the Troubleshoot area), `view` (area) |
| `producer_b` | the command line of producer B's install (`[event] second_producer = true` only); no page | `takeover` (`racecast --simulation event takeover 127.0.0.1 --port <producer A's control port>` in B's app home, without `--stint`, since the Control Center's takeover names no port; result `stint` and `source` from the CLI's "Taking over at stint" line, `exit`, and the CLI's `notes` and `warnings`, each a pull or a carry that did not work; fails without that line), `stop_event` (`event stop` in B's app home, fails on a non-zero exit) |
| `director_b` | Director Panel `/panel` of producer B's relay (`[event] second_producer = true` only) | the `director` actions |
| `race_control` | `/console/race-control` as `Sim Race Control` | `open`, `approve_driver` (name, entry), `approve_drivers` (one by one), `approve_all` (Approve all waiting; result `approved`, `skipped`, `names`), `reject_driver` (name), `correct_driver` (name, entry, stint: changed on the waiting request, then approved), `compound` (entry, code), `compounds` (code, skip: every entry of the tyre table; result `changed`, and `kept` for an entry already on it, whose select sends nothing), `change_compounds` (stint, code, by_entry, skip, field, timeout: enters each team's compound the moment its car leaves the box with its `stint` driver, which the `field` drivers role, default `drivers`, knows; result `order` and `kept`), `race_start`, `show_standings` (entry, seconds: the frozen standings tab of its disconnect event, kept in view `seconds` (default 8) once it lists rows, then closed; result `rows`), `final_lap`, `finish`, `red_flag`, `release`, `restart_point` (seconds: Show standings on the RED FLAG event row that many seconds before the lobby went silent, one of the row's choices and 10 by default, then Use for restart and Confirm in that tab), `restart_swap` (a, b: the two cars of the restart order's Swap, armed), `crash_answer` (choice: `new` or `repeat`, the armed answer to a RED FLAG after the restart began; these three return `race` with the relay's `red_flag`, `crash_question` and `restart`), `restart_stint` (next: true for the next stint, false for the crash's; the restart panel's select, kept without a request when it already holds it), `restart_tyres` (new: the live column's Tyres at the restart, kept the same way), `tyre_stop` (entry, change: the tyre table's Tyres changed or No change of an open pit stop, armed), `end_race` (End race: frozen result, armed: the frozen standings under the red flag are the result), `retire` (entry), `undo_retire` (entry: Undo DNF), `set_name` (entry, name, driver: the Corrections area's Set name, the driver by default the first the desk offers), `display` (compound, fuel: the Dashboard area's Show compound and Show fuel switches, one already in that state kept), `rejoin` (entry), `go_time` (entry, seconds: opens the GO countdowns window when it is closed), `go_open`, `go_minimize` (with no countdown left the same button closes the window), `estimate` (entry, ref, seconds, ahead: a car that still sends gets the gap as a held correction), `correction` (entry, metres, pits, reason), `set_time` and `add_lap` (entry, time; qualifying mode), `confirm_advance` (segment, add, remove: the Qualifying area's entrants box, unchecks `remove`, adds `add`, confirms; result `segment`, `entries`, `differs` from the relay's answer), `note` (text, target), `confirm_dc` (entry), `hand_dc` (entry, seconds: 0 for now or an event list offset, armed), `withdraw_dc` (entry: Withdraw DC on its open hand DC in the events), `early_change` (entry, anchor: exit by default, stop or now; the live column's Change now of its early box exit, armed), `early_keep` (entry: Keep old car, armed), `class_laps` (class, stint, laps: the class's column of the Race area's Stint laps), `stint_laps` (laps: `{label = count}` in the Race area's Stint laps), `view` (area) |
| `commentator:<crew name>` | `/cockpit` with that person's token; the name must be in `[[event.commentators]]` or a Commentator of a `[sheet.tabs] Crew`, checked at load | `open`, `submit_link` (url, stint), `chat` (text) |
| `viewer` | `/console/timing` on the event's timing link | `open`, `read` (cars, league, timeout: seconds for each wait, default 10; the page runs the public delay behind), `class_filter` (class; `""` for All classes) |
| `driver` | `/console/drive` on the event's invite link, 390x844, no console token | `open`, `register` (entry, name, stint when the event registers per stint: its number picks the invite's segment label, the key the `drivers` role uses too; the code the page shows goes to the `drivers` role through `ctx.driver_codes`, never into a result) |
| `radio:<crew name>` | `/console/driver-radio` with that person's token; the name is checked at load as a commentator's is | `open`, `answer` (value: the button of the question the desk asks, such as `yes`, `changed` or `RH`; timeout: seconds the question may take to show, default 60), `read` (count, timeout: returns once the radio holds that many messages). Its result and `page()` have the radio's `messages` (`preset`, `kind`, `text`, never a delivery state), `presets`, `kinds`, `texts`, the open `question` and `stops`, the mandatory stops the radio counted |
| `console` | the driver's own PlayStation of a solo POV event: one car's GT7 packets on the relay's UDP listener (`roles/console.py`); `[event] profile = "solo-pov"` only | `session` (the car stands on the grid of a new session; slot: its grid slot, loading: seconds GT7's counter reads -1 while the race loads, then 0; with either, the way from the slot to the line burns fuel), `start` (start: `standing` or `flying`; it waits until GT7 loaded the race), `laps` (n, timeout: returns once the car closed n laps of the session), `pit` (lap, seconds, tyres: new ones go on, default true), `leave` (back to GT7's menus), `stop`. Between sessions the console keeps sending with the on-track flag cleared, as GT7 does in its menus, so the relay reads no live session there |
| `probe` | `tools/probe-stage2.py` as the runbook runs it, and the real `racecast-sender.py` (#1116) | `watch`, `mark` (text), `kit` (sheets into the role's temporary folder), `race_reset`, `spectator` (name, position, cars: the sender with the probe key against a simulated PS5; needs `[event] probe = true`), `stop_spectator`, `check` (entry, segment, name: registers and runs `--check`), `report` (`collect` and `report`; its result is `probe_stage2.facts`) |
| `drivers` | API: invite registration and `/console/drive/ingest` | `register` (cars, stints or segment: one invite label such as `Qualifying`, each driver registering once for it and, under a qualifying plan, only the entries the invite offers it, pace: `{entry = m/s}` added to those cars' own pace, 0.1-5 either way, spread: how far each lap's pace lies either way around it, 0-0.45 m/s with 0.45 the default, fill: the litres every car refuels to at a driver change instead of its own amount in `NEXT_FILL_L`, now: the 1-based stints that register at once, the others with `register_stint` before their lobby, which `next_lobby` refuses to open without, positions: 0x84 from the road order, start: `standing` (default, GT7 marks lap 1 red) or `flying` (the cars leave the grid at racing speed and the first session's lap 1 counts as best lap), box: `before` (default) or `after`, the side of the finish line the boxes stand on, skip: `[{entry, stint}]` seats the `driver` page registers; such a seat sends with the code that page showed, and `start` or `next_lobby` fails while it has none), `register_stint` (stint: the drivers `register` left for later), `start` (laps: the race's lap count, at whose end GT7 shows the chequered flag itself, to the first car that completes them and to each other car at its next crossing of the finish line; without it the cars drive until `chequer`), `pit` (entry, seconds), `box` (order, leader_first: a car reaching the pit entry before the first of the order drives on another lap, laps: the lobby's lap count, so no car boxes before the end of its lap `laps - 1`), `end_session` (order as `box`: the host ends the race without the cars boxing, a red flag without a lobby crash; each running car lines up on the grid of a new session of the same room, its driver kept; after `start` each drives lap 1 and waits in the box for `release`), `crash` (the GT7 lobby crashes: every sending car goes quiet at once), `restart_lobby` (stint, order: the rows of a race reading from before the crash; the host's new race session with those cars on the grid in that order: a team with a DC comes back, a retired team does not; after `start` each drives lap 1 and waits in the box for `release`), `release` (gaps: the rows of a race reading, for a keep restart, or `go`: each held car leaves on its waiting restart GO countdown), `drop` (entry), `mute` (entry: its sender stops while the car drives on, also on the grid, where the car then reads `no_sender`; the team's next driver sends again), `unmute` (entry: the muted sender sends again where its car drives), `rejoin` (entry, seconds, or `go`: the next driver of a DC team, whom `next_lobby` started with `rejoin`, leaves the box after that time or on the zero of its running GO countdown), `stop` (entries), `next_lobby` (stint, rejoin: the entries of DC teams whose next driver starts there too and waits for `rejoin`; the next lobby opens while the current one races; each next driver starts with `NEXT_START_FUEL`, drives lap 1 and waits in the box; once its team's old car stands in the old lobby's box, its go signal, it changes tyres in `TYRE_CHANGE_S`, refuels to its own fill in `NEXT_FILL_L` at `REFUEL_LPS`, leaves and takes over, and the old sender stops, without waiting for the broadcast's switch), `change` (the broadcast switched stints: a dropped team's waiting next car goes; the stint moves on once every team changed, and `next_lobby` refuses while one still waits; `stop` and `chequer` end the waiting next cars, and 0x84 ranks each lobby on its own), `leave_early` (entry: its next car waiting in the box leaves before the old car stood and takes nothing over; the old car stops once it stands in its box), `chequer` (the cars `/drivers/race` counts finished stop sending at once; a car that crossed the line after the first of them took the flag has finished too, as in GT7; every other car finishes at its next crossing; a finishing car runs on and sends for three more seconds, so one lost sample never hides its finish; finished cars keep their place in the 0x84 order; returns `finished`), `race_session` (order: `qualifying`, `grid` or a list of entries; `grid` reads the relay's starting grid from the qualifying result, refused without one or with a car the field lacks; GT7 moves the room from qualifying to its race session: every car stands on lap 0 on a new grid with cleared lap times and waits for `start`, which is standing; `qualifying` takes the relay's qualifying ranking, the timed cars first, and needs the relay still in qualifying mode, since moving cars in race mode start its race and close the starting grid; returns `order` and `best_order`, the ranking by the best laps the cars drove themselves, which a check holds against the relay's grid), `hold_gap` (entry, behind, seconds: until the flag the car keeps that far behind `behind` at the line and never passes it; other cars may run between them), `push` (entry, mps: 0.1-5 m/s either way; the car drives that much faster, or slower when negative, until the flag, each lap's pace drawn around its new base) |
| `sender` | the real `racecast-sender.py` against a simulated PS5 on loopback, each command in a terminal page (`tools/event-sim/terminal.py`, #1404) | `ps5` (replay, loop, from_s, session, grid), `session`, `start` (name, mode `event` or `practice`, entry, stint, tui, cols, rows, title, chrome `mac` or `phone`), `sink` (name: the SimHub stand-in), `check` (name, entry, stint), `keys` (name, text), `stop` (name); each terminal is `term:<name>`, each sender's dashboard `dash:<name>`, each sink `udp:<name>`. Without a recording the PS5 drives a synthetic race on the relay's line, GT7's counter at 1 from the start; with `grid: true` it starts as GT7 loads a race, the car standing on grid slot 8 with the counter on -1 for 5 s, then on 0 until it crossed the line, and it burns fuel, a little on the way to the line and 2.6 l a lap (a recording of the step or the event refuses `grid`, which does not read `RACECAST_SIM_GT7_REPLAY`); a recording off that line is refused, because the relay drops every sample outside it (on a host without `runtime/gt7`, the line is the simulated lap). `session: false` keeps the console in its menus until `session`: start that with the field's green, since the relay counts a sender that starts late only up to the leader's lap. `from_s` starts a recording that many seconds into the session, and the synthetic race ignores it. A relative `replay` names a file beside the scenario. Settings come from the dashboard only; `page()` gives each sender's saved settings file (`settings`). |
| `sheet` | the simulated Sheet's service; no page | `down` (every tab read and script call answers 503, the tabs keep their content), `up` |
| `obs` | the simulated OBS or the one of `--obs real`; no page | `request` (type, data), `scene`, `opaque`, `down` (cuts the WebSocket sessions and refuses new ones, while scenes, outputs and the check endpoint go on; refused at a real OBS), `up` |
| `timing_host` | the simulated public timing host (`[event] timing_host = true` only); no page | `drop` (cuts the relay's connection as a lost network would; result `connections` so far) |
| `ingest` | the simulated YouTube and Twitch (`[event] simulcast = true` only); no page | `drop` (platform: `youtube` or `twitch`; ends its stream and refuses new ones), `restore` (platform); both answer the counters of both platforms at that moment |
| `terminal:<name>` | the terminal page `term:<name>` (or `service`) | `open` (viewport) |
| `dashboard:<name>` | the sender's dashboard `dash:<name>` (or `service`) | `open` (viewport, mobile, `network: true` for the network address with the view token as a scanned QR code, `address`: a documentation address the page shows in place of the sender's `<this device's IP>`, so the QR code draws), `view` (full, simple, log), `settings` (speed, temp, tyre, hide: widget ids, lan: the Phone or tablet switch, forward: a sink's name for Send to another app, back: default true; each change the sender saves waits for its answer). `page()` has `view`, the status bar's `chips` (`rc`, `hint`, `ps`, `up`), `qr`, `address`, `log`, `forward` and `fuel_per_lap`, the fuel widget's Per lap text in the Full or Simple view. |

`hold` keeps any page role's page in view for `seconds` (at most 300) inside the action, so
the film plays that stretch in real time under the step's caption.

An action is a mechanism. Which one follows which is the scenario's business, never a
role's: `box`, the director's `next`, `next_lobby` and `release` are four steps, not one "swap".

UI or API:
- Producer, director, Race Control, commentator, viewer and driver act through their page only.
  `Surface.control` requires a control to be visible and enabled (else `StepError`), notes
  one outside the 1440x900 viewport as a soft finding and scrolls it into view.
  `Surface.answered` waits for the page's own request to be answered (HTTP 400 and up is
  hard), `Surface.until` for the page to show the result (soft when slower than 2 s; a
  job or a feed start is slow by nature and exempt). The desk's armed buttons (Finish, RED FLAG, Restart released, Retire, Race start, Approve all waiting) get both clicks, and an error on the desk's
  status line fails the step.
- The panel's RED FLAG and graphic keys toggle from the OBS state the panel polled last
  (every 2 s), so a press right after a change, its own included, repeats the old command.
  `red_flag` and `graphic` with `on` wait for the panel's next `/obs/state` answer and for
  the light to read the opposite before they press. `pov` toggles on the relay and needs
  no wait.
- `scene` presses a program key, so Split, Standby and Intermission are scene steps.
  `hud` picks a value of the Configuration vocabulary (`""` clears), `mode` accepts the
  page's native confirm dialog.
- `start_part`/`end_part` type the phrase the panel shows. They need `[event] parts = N`
  (`qualifying_part = true` adds the Q Part): the stack then serves a Producer tab, a
  Channel tab and a made-up stream key per Part, without which the panel hides the Part
  control and shows OFFLINE/GO LIVE instead. Ending the last Part stops the event.
- `producer.start_event` on a stopped event starts a fresh relay. `relay_restart` and a
  fresh start are detached relays. A restart, and a plain Start event after a crash, comes
  back on the stint that was on air, on Feed A, which the relay shows in the Stint scene.
- `view` opens a desk or panel area, so a screenshot of an element in it can be taken.
- Not offered: switching the profile during a run. `[event] profile` picks `demo` (default),
  `solo-commentary` or `solo-pov`.
- Drivers act through the API, as `racecast-sender.py` does for a real driver. The
  `driver` role registers one driver through the invite page's form, so the page is seen. Each driver registers as its own
  device (`X-Forwarded-For` from 198.51.100.0/24, which the relay honours from loopback as
  behind Funnel), since one client may hold 8 waiting requests and register 30 times a
  minute. `register` only asks: Race Control approves on its desk.
- `api`, `obs` and `stream` stay for what no party does: probes, the simulated OBS
  operator, a channel's failure.
- A page a role just opened has not polled yet: `read`, `approve_driver`, `approve_drivers`
  and `scene` wait for the rows, requests or keys before they act.
- `producer.relay_restart` starts a detached relay, no child of the run: `Stack.stop`
  runs the app home's own `relay stop` first. A run killed hard leaves it to the local
  containment unit.

Without a browser a page role raises `roles.Unavailable`: the engine marks the step
`skipped`, records a soft finding and runs neither its checks nor its shot, and steps
chained to it with `after:` or `${...}` are skipped too. So chain every party step with
`after:`; `tests/test_event_sim_roles.py` holds `smoke.toml` to that.

Event data a scenario sets for the roles (`[event]`): `track` (a GT7 layout id), `track_length_m`
(default 1200, at least 860), `start_line_m` (GT7's start line in metres past the finish line, 0 by default:
the grids of the `drivers` and the `console` stand behind it and the counter steps onto lap 1 there, each
later lap at the finish line; more than 239 m, a full grid, and before the pit entry), `cars` (1-15, the roster in the Configuration tab's Teams
column, `drive.TEAMS`) or `[[event.entries]]` (1-15 `{entry, driver}`, each entry once: the roster
and the name each car registers with), `profile` (`demo` by default, `solo-commentary` or `solo-pov`: the app
home copies that committed profile, marked `SIMULATION=1` in the copy only, and OBS loads its
collection; a solo scenario has one stint and refuses steps that need A/B feeds, a Schedule or
stints, `scenario.SOLO_REFUSED`; the `solo-pov` relay reads GT7's telemetry on a free loopback
UDP port, which the `console` role sends to, and such a run refuses `relay_restart`, whose relay
would bind GT7's real port), `manual_arm` and `auto_failover` (true sets the relay's `RACECAST_MANUAL_FEED_ARM` or
`RACECAST_AUTO_FAILOVER` for the run; refused with a solo profile, which has no A/B feeds), `seed`, `parts` (0-9), `qualifying_part`, `probe` (the relay's
telemetry probe ingest on), `league_graphic` (the
league service answers the result pending without a graphic, its next status stored with one),
`timing_host` (the league has a public timing host, needs driver telemetry), `public_desk` (the
Race Engineer desk is open to the public; needs `solo-pov` and `timing_host`), `simulcast` (a solo
profile with `parts`: the Channel tab names YouTube and Twitch, the Producer tab has a Twitch
Stream Key, the simulated OBS really streams; the simulcast service binds its fixed ports 53005
and 53006, so the run refuses to start while they are taken), `second_producer` (a second install for a takeover on the same machine:
the stack builds a second app home `app-b` with five more free ports and its own simulated OBS,
which share producer A's Sheet, webhook sink, stream stub and console secret; the relays name
themselves `Producer A` and `Producer B`; nothing of B runs until `producer_b.takeover` starts its
detached relay, and the stack's teardown runs B's own `relay stop` like A's; B has no Control
Center; refused with a solo profile, `[ctc]` and `--record`; the CLI's output goes to
`logs/producer-b.log` and B's relay logs to `relay-b-*.log`, both under the log checks) and `[[event.league_widgets]]` (`id`, `title`, `form`, `left`, `top`, `width`,
`height`: league service widgets stored in the copied profile and placed in its HUD as the overlay
builder does, a hand-written `hud.css` kept in `customCss`, so `/hud` carries them from its first load) and
`hud_css` (a CSS file beside the scenario, appended to the copied profile's `hud.css` before the widgets
are placed; OBS takes its boxes and `display: none` from that copy too) and `drivers_css` (the same for the
driver dashboard's `drivers.css`, the timing tower and track map). The stack then gives the temporary app home a racing
line (`drive.write_track_data`, since the relay's race needs a downloaded line and the
network guard blocks `gt7-data update`): a copy of the checkout's own `runtime/gt7/signatures.json`,
else the repository's main checkout's (a fresh worktree has none), when it holds the layout's line within
3 % of `track_length_m` (never committed), else a stadium-shaped lap as the layout's row, which a
`--record` run refuses before it starts; the drivers drive the same line (`ctx.track_trace`).
It also gives one placeholder graphic (Start event refuses a machine without any), the RED
FLAG banner in the Race Control vocabulary, each team a brand of `src/assets/brands` and a
tile colour (`drive.TEAM_LOOKS`), the Setup tab's Team 1-3 and the Overlay tab's round
title and the layout's country. The Channel tab's `sim://broadcast` is a live stub
channel, and `fakes/chat_sim.py` stands in for its YouTube live chat
(`RACECAST_SIM_BROADCAST_CHAT_URL`): the relay's own reader shows a viewer message every 20 s. The run prints, and the report's `setup.track_line` keeps, which line the cars drive. `ctx.event_link("invite" |
"timing")` reads the ids Start event wrote into the app home. They are credentials.
`redaction.py` is the one filter for them: `Engine.data` passes everything the run writes
(step errors, results, check details, findings, and so the printed lines and both report
files) through `ctx.scrub`, which removes `t=`, `i=` and `l=` values and driver codes by
shape and every token, link id and the console secret of the run by value. It reads the
event's current invite and timing ids itself (`ctx.learn`, after every step and before a
scrub), so an id no role asked for, or one renewed mid-run, is covered too. So an
exception text, a navigation error or an `api` response body cannot carry one out. Every
page screenshot blacks out the link texts (`selectors.LINKS`).

`drive.py` is the driver library behind `tools/driver-replay.py`: `packet`, `Line`,
the synthetic track, `Field` (cars and their senders, stepped with `step(now, dt)` on the
caller's clock, so a seed fixes every packet), `Client` (loopback unless told otherwise) and
`Runner` (a field on real time in one thread, joined in `close`; it steps under its lock
and posts the tick's batches outside it, each post bounded by `Client.ingest_timeout`; a
slow tick catches up the lost wall time in tick-sized steps, up to `MAX_CATCH_UP_S`, and
builds a batch only on the last one, because the relay measures gaps in wall seconds).
`register` is all or nothing: on a failure the role holds no driver and names the
registrations the relay already took. A car's GT7 lap counter
reads 0 on the grid and steps at the line; a boxed car stands 22 m off the line. With a start
line past the finish line (`start_line_m`) every grid stands behind that line and the counter
steps onto lap 1 there. `start(laps)` lets GT7 flag the race itself at the finish line, and
`load` plays GT7's race loading for one standing car (the counter on -1, then 0, and fuel
burning from its grid slot to the line). GT7 starts no
car from the box: in every new session (`open_next`, `restart_lobby`, `end_session`) each car
starts on the grid and boxes at the end of lap 1. `release` sends held cars out in arrival
order, each by its arrival gap. `tests/test_event_sim_drive.py` feeds a field
into the relay's own `race_distance.Race`.

Every selector and desk label lives in `roles/selectors.py` (the desks are due for a
restructure, #1267: that change touches this one file); a test keeps selector fragments out
of the role code.
`t_every_selector_names_something_the_shipped_page_has` fails when a page renames an id,
class, label or button text a role uses, on every OS and without a browser.

`page(role)` facts: `producer` (`summary`, `relay`, `job`), `director` (`on_air`, `up_next`,
`next`, `next_ready`, `next_step`, `red_flag`, `banners`, the texts of the warning banners, `health`, the reasons behind the HEALTH pill, `simulcast`: the YT and TW chips' texts, `league_result`: the League service line), `race_control` (`waiting`, `status`,
`status_error`, `lap_line`), `commentator` (`tally`, `on_air`, `pending`, `message`), `viewer`
(`session`, `state`, `fastest`, `rows`, `cars`), `drivers` (`registered`, `cars` with `entry`,
`mode`, `lap`, `driver`, `sending`; `finished`, the entries GT7 flagged, in its order; `driving`, `standing`, `sending`, `ingest_errors`).

`scenarios/smoke.toml` plays each role once: the producer picks the track, sets the race
and starts the event (the relay's PID and port must stay the stack's), a commentator
submits a link in the cockpit, the director approves it, waits for Feed A to serve and cuts to Stint
(`'comms1' in obs.program_channels`), shows the Standings graphic, sets the HUD's Race
Control field, starts Part 1 (`obs.streaming`) and sends a cue, four drivers register, Race
Control approves them, they race, Race Control sends a note, a viewer reads the public timing,
Race Control calls the final lap, the director ends Part 1 and the producer stops the event:
its step checks the report written and sent, the race review, the links and `relay.pid` gone,
the feed inputs released and the scene kept, as every scenario's Stop event does for what
that event has. Stop event ends the relay, so it is the last step
(in `full` the director's end of the last Part, which stops the event).

### Bundled event scenarios (`scenarios/*.toml`, #1234)

The race events (`EVENT_SCENARIOS` in `tests/test_event_sim_roles.py`, which holds them to
it) play three stints in three lobbies with one commentator per stint (Comms 1, 2, 3), check
each commentator's picture on program at their stint, swap every driver in each new lobby and
end with Stop event or, in `full`, the end of the last Part. The others play what their name
says. CI plays every bundled scenario on each PR, `full` as its two parts. Run times on a maintainer machine, start and
teardown included:

- `quick` (4.5 min): Start event, qualifying mode, two Add lap times and one Set time
  ranked on the public timing, race mode, approval of 12 drivers, a DC confirmed on the desk and rejoined late,
  final lap in the third lobby; asserts the ranking, `no_data` then `dc` (the recording's
  event suspected, then confirmed, the pit stop the DC counts, and DC on the public timing),
  the rejoin mark, the swaps (driver and pit stop count) and the finish.
- `full` (about 36 min on GitHub's runner plus about 19 min of qualifying, real time): the
  deck's race day with 14 cars on a Suzuka-length lap, after a knockout qualifying event the day
  before (Start event with the Qualifying option, a Qualifying tab of `Q1` for every team and
  `Super Pole` with Entrants `top 7 of Q1`, Comms 1's Q1 link submitted and approved, the
  director's Q Part and Comms 1 on air, one driver on the invite page and the others as a second
  `drivers:quali` field registered for `Q1`, Approve all, Racing Soft entered for every car, the tower's tyre column hidden by the director until race day, a 7
  min timer the director sets before going on air and starts by hand as the cars go out, their
  laps timed by telemetry and, once five cars have a time, one added on the desk for the car whose
  sender sends nothing, Comms 1's link for the Super Pole row approved while Q1 runs so feed B
  runs warm, the cars in once the timer has run out, Race Control confirming the proposed top 7
  with one click, the 7 finalists registered as a third field `drivers:sp` and approved, the timer
  reset and set to 5 min, NEXT to the Super Pole, still on Racing Soft, QUALI RESULT once its cars
  are in, a viewer reading the result pages, LIVE TIMING off and the director's end of the Q
  Part, which stops the event). `register`'s `pace` and `spread` fix the knockout: the 7 Q1 finalists
  lie within a few tenths and at least 1.1 s ahead of P8, the Super Pole runs a few tenths
  quicker and Meridian takes its pole by 0.1 to 0.8 s, so the race grid's 7 first are the
  finalists with Meridian on pole. The race
  event starts in race mode with only the stint 1 drivers registered: one on the invite page, one request
  corrected and one rejected, Approve all for the other 14, Part 1 started, intro and trailer, crew chat, the finished qualifying timer reset and the
  race timer set to the race length, the starting grid from the qualifying result, the cars lined up on it (`race_session` with `grid`), shown briefly by the director as the live timing
  table, then taken off by hand before Race start, every stint lobby prefilled with the event's lap count, the crew's pages reloaded once the race event runs, Race
  start on the grid (the timer runs from the first race lap), every car's compound at the race start and at each car's driver change, formation with Formation Lap as the HUD's Race Control message (cleared at
  the start; Final Lap and Chequered Flag at the finish), a pit stop with its compound, a DC (a held suspected phase, its
  standings of before the drop), a sender that stops while its car drives on with an estimate until the stint 2 driver's sender takes over at the change, a DNF, a late stream link, before each swap
  the next stint's drivers registering with `register_stint` and Approve all, one of them
  on the invite page before swap 1, each car boxing at the end of
  the lobby's second to last lap, the
  splitscreen once the leader stands in the box, NEXT once half the field stood in the box,
  which cuts to the stint (the relay changes each team on its own cars, NEXT or not): the next stint's lobby opened as the old one's leader starts its second to last lap, its
  drivers drove lap 1 and wait in their box, and each leaves once its team's old car stands
  in the old lobby's box (`next_lobby`, `change`; every team within 5 min), each lobby's lap
  count set as it opens, Race Control naming each car's compound as its driver takes over, the DC team's rejoin time entered as a GO
  countdown before swap 1 and its stint 2 driver leaving the box on its zero (`rejoin` with `go`),
  a red flag as a lobby crash (`crash`): the host grids a new lobby in the order of before the
  flag (`restart_lobby`), every car drives lap 1 into the box, Race Control sets the lobby's
  lap count to the stint's time left after the stoppage and releases them one by one on its
  GO countdowns, a pit stop with a compound change in stint 3, the final lobby finishing by laps with the final lap
  called as the leader starts its last, the live timing table on air by itself at the finish
  until the director takes it off, the outro and the end of Part 1, its only Part, which
  stops the event, then the producer's post-event report and the race review's moments (start, a pit
  stop, a DC, the red flag, the final lap). `register`'s race `pace` spreads the field, so the cars
  reach the box one after another. Its steps carry
  the walkthrough film's sixteen chapters, captions and focus; `tests/test_event_sim_roles.py`
  holds the 69 shot names to their steps, roles and elements, not to their content. Four show the knockout and feed deck images under other names: the desk's advance box (`quali-advance-1`, `quali-advance-super-pole-entrants`), the panel's qualifying editor with its CONFIRMED badge (`quali-advance-director-1`, `quali-advance-director-panel`), and the result pages on program and on the public timing (`quali-result-program-1`, `quali-result-public-1`, the deck's `quali-result-program` and `quali-result-public-live-timing`). It
  runs in the workflow; locally it exceeds the 2 GiB E2E unit. Two of its screenshots show
  the live timing page (`live-timing-grid-1`, `live-timing-finish-1`) and have no deck image
  yet. Three show the program where the `obs` role's `opaque` checks the live timing table
  at the grid and the finish and the red flag's Standby Cover (`program-live-timing-grid-1`,
  `program-redflag-1`, `program-live-timing-finish-1`; the deck uses them as
  `formation-program-starting-grid`, `redflag-program` and `finished-program`), each a leaf that nothing waits for,
  so a false alarm fails the run but cuts no recording short. The other 60 carry deck image names (`<slide>-<n>`, e.g. `dc-tower-1`), the race-day subset of the deck's
  121. `deck-moments` and `multiclass` take further deck images, see below. Not produced
  anywhere: qualifying details (`quali-addlap-*`,
  `quali-flash-*`, `quali-director`, `quali-drivers`, `quali-tower-int`), the tyre table
  (`tyres`), the overlay builder itself (`style-builder-*`), `classes-everywhere-*`, lap flashes
  (`new-lap-flash`), `new-public-timing`, tower gap and
  interval (`new-tower-gap`, `new-tower-int`), the recording browser (`browse`,
  `new-snapshot`), approval variants (`approval-readiness`, `-correct`, `-dup`,
  `-director`), `pits-after-swap`, `dc-rejoin-mark`, `dc-rejoin-gap`, `swaps-2-early`, and
  further numbers of `dc-decided`, `dc-onair`, `dc-states`, `dc-tower`, `lapped`,
  `new-cockpit-timing`, `new-dnf` and `tower-full`.
- `full-qualifying` (about 17 min) and `full-race` (about 42 min): `full` as the two parts CI
  plays side by side, cut with `[part]`, so `full.toml` stays the only source and the film's
  storyboard. `full-qualifying` goes on past the race day's start to the starting grid, so the
  grid is checked against laps the cars drove. `full-race` starts with a fixture of about a
  minute: the qualifying event with lap times entered on the desk, whose result the relay itself
  writes and reads. A test holds the two to every step of `full`. Waiting for laps and timers in
  real time is nearly all of `full`'s run time, so its length follows its laps.
- `multiclass` (6 min): Hypercar and GT3 in one lobby; asserts the GT3 leader is
  P2 overall but P1 in its class with class gap 0, the public timing lists both, and a GT3
  lap count set on the desk. In stint 1 it takes four deck images: the overlay's tower with
  both classes (`classes-one-tower-two-categories`) and the map's ringed dots
  (`classes-map-obs-overlay`), a 260 px tower height saved through the overlay builder's
  route (`POST /api/overlay/layout` on the Control Center) on a second overlay page, which
  pages one class at a time (`classes-a-tower-with-a-set-height`, the GT3 page), and the
  public timing filtered to GT3 (`classes-map-public-live-timing`). After the GT3 lap
  count it takes the race table and the cockpit with both classes
  (`classes-everywhere-race-control`, `classes-everywhere-cockpit`). Six cars, where the
  deck's old images show fourteen.
- `late-link` (4 min): Comms 2 submits the stream link during stint 1; asserts it stays
  pending (empty Schedule row, no handover link), the approval writes the row and the
  webhook, and at the change Comms 2 is on program and Comms 1 is not.
- `hand-dc` (#1444): a sender stops in stint 1 while its car drives on, Race Control
  estimates it, then the car leaves the lobby and Race Control records the DC by hand 5 s
  ago (`hand_dc`); asserts `dc`, the estimate stopped and its distance unchanged 10 s later,
  the pit stop the DC counts, the DC withdrawn (`withdraw_dc`: no DC, no pit stop) and
  recorded again, the rejoin mark, and in stint 2 the team's new driver racing again. A muted car that drops
  and rejoins sends again.
- `change-hiccup` (#1439): two stints; in stint 1 the next driver of one team leaves its
  box before the old car stood (`leave_early`); asserts the `early_exit` mark with the old
  driver still counting, Set estimate on the sending old car as a held gap correction, the
  old car quiet after its box stop, the team `est` under an estimate, then `early_change`
  from the next car's box exit: the new driver racing in lobby 2 with one pit stop, the
  held gap removed and its distance counting on. A distance correction on another car
  (`correction`) ends it. Keep old car has no scenario: it needs a second early exit.
- `sender` (6 min): the Telemetry Sender film's story (#1404, #1409, the deck's chapters)
  with one driver on Grand Valley Highway 1 among five synthetic cars; asserts the status bar
  from Waiting through Approved to Live, the saved mph and degrees C, Phone or tablet with
  the QR code, the forwarded packets, the Log, the driver's laps in the race and the driver
  in the public timing. Between the PC and the iPhone the driver runs the sender's `--check`
  (`RESULT: OK`). One event sender uploads at a time; the practice sender runs beside
  the Termux one.
- `relay-crash` (5 min): the relay is killed in stint 2 while Part 1 streams; a plain
  Start event brings stint 2 back with the program untouched, and the same driver codes
  count again with no new approval; stint 3 runs to the finish.
- `red-flag` (5 min): the desk's RED FLAG in stint 2 (cover, banner, race held), a
  restart lobby and Restart released; the drivers leave the box by their gaps of before the
  flag (the relay shows no gaps while it holds); asserts every gap within 1 s (the exact order is soft: the paces differ, and cars closer than the 0.2 s driver tick may swap).
  The red flags without a lobby crash (the new crash and the same restart again) end the GT7
  session with `end_session` instead of boxing the field. Race Control works on the desk
  throughout: the restart point on the frozen standings (`restart_point`), the hand order
  (`restart_swap`), Same tyres (`restart_tyres`) and both crash answers (`crash_answer`).
- `red-flag-next` (#1442): a lobby crash late in stint 1 that Race Control restarts in
  stint 2 on its desk (`restart_stint`). The restart lobby seats the stint 2 drivers;
  asserts every team in lobby 2 with one pit stop and its stint 2 driver, the choice fixed
  after the first box exit and the gaps of before the flag, then stint 3 to the finish
  with two pit stops each.
- `red-flag-end` (#1443): a lobby crash in a one-stint race that Race Control ends under
  the red flag on its desk (`end_race`); asserts the finished race with the frozen order,
  laps, gaps and intervals, every car classified, cover and banner still up, the red flag
  event ended by `finish`, the stopped recording and the live timing table on air.

- `probe-stage2` (#1116): the stage 2 runbook's producer side. The watch records the
  run into `OUT/probe-stage2/`, a race reset opens block D, three teams change drivers
  twice with 0x84 in their packets and a red flag restart lobby in between, the real
  sender sends as the spectator (`[event] probe = true` sets `RACECAST_TELEMETRY_PROBE=1`)
  and runs its `--check` through the invite; the report step asserts six changes inside
  the window with the anchor carried, four blocks and the restart's session starts.

`deck-moments` (about 30 min, longer than the workflow's quick budget) is one stint of
`full`'s race day, 14 cars on the Suzuka-length lap, that takes 24 deck images `full` does
not, each named after the deck's image (`tests/test_event_sim_roles.py` pins them to their
steps). Every still is a page: it needs neither `--record` nor `--obs real`. Kestrel Sim
Racing #12's sender is muted on the grid, the car stands last with No sender and its
sender connects on lap 4 (`no-sender-*`). Race Control sets `Sam Okafor` for Apex Works
#11 (`names-*`) and the 24 characters `Alexandra Montgomery-Fox` for Granite GP #77, shot
on the public timing and on the race snapshot page that Browse recording opens
(`long-names-*`). The Dashboard area's Show compound and Show fuel switch the tower's
columns, each tower shot at the start of its GAP or INT phase, the public timing beside
them keeps its columns (`tower-notyre-*`, `tower-nofuel-*`,
`public-columns-public-live-timing-same-moment`). The default overlay is shot, a league
look (cyan accent, navy panels, tower on the right, map bottom left) is saved through the
overlay builder's route and shot on a second overlay page seconds later, since the first
keeps the stylesheet it loaded (`style-result-*`; Barlow is left out, the run has no
network for the font library). Race Control retires the wrong car and presses Undo DNF
(`dnf-undo-*`). The leader's sender goes quiet, Race Control sets it 1.8 s ahead of P2,
the tower shows EST, and the estimate ends when the sender is back (`est-ahead-*`; the
image names keep the deck's `-of-11` whichever car runs P2). The images show this race's
names, so deck captions that quote the old race's need new text. Each moment starts on
its own leader lap and its shots hang off its actions, so a failed shot skips only itself.

`sprint` (about 8 min) is one solo commentary event of twelve one-driver cars in one GT7
room: qualifying mode before the cars leave, 90 s of flying laps with a time for every car,
`race_session` on the qualifying grid, race mode with the Starting grid's source `Qualifying`,
Race start, a ten-lap race with two pit stops and their compounds, the first stop's tyre
change counted on the desk (`tyre_stop`), `ALF 3` held 3 s behind `BRV 2`, and the finish with
`ALF 3` behind `BRV 2` within a second of that. The grid check holds the relay's grid against
the cars' own best laps (`best_order`). Program shows the capture and
the driver dashboard, the live timing table follows at the finish, and Stop event ends it.

`solo-pov` (about 8 min) is one solo POV event with the Driver Radio. One person is driver,
producer, director and Race Control, so every panel and Control Center step runs while the
console sits in GT7's menus or the car stands on a grid. Two practice laps, qualifying mode
with two flying laps, race mode, then a race setup (Race, six laps, one mandatory stop), the
AI Race Engineer with lap status, start and finish report and the compound question after a stop, without
voice, speech or a live AI, and REC. The six-lap race stops in lap 3, and the driver answers the
question on `/console/driver-radio`. Checked: the public desk's upload and that no crew data reaches it, the HUD's telemetry block, the recording while
racing and in the replay list after it, one counted stop, and the radio's messages by preset,
kind and text in the product's order. `tests/test_event_sim_console.py` plays the same race
against the radio service in simulated time: when the product's order changes, it fails first.
The race loads from grid slot 8 with GT7's counter on -1, then 0, and after the six laps the
relay's fuel per lap (`/telemetry/data`, the HUD's fuel block) counts six laps of 2.6 l: the
way from the slot to the line is none (#1681).

`gt7-cases` (about 4 min) plays two GT7 behaviours in one solo commentary event of the `sprint`
field. A practice sender sees its console load a race from the grid (`ps5` with `grid`), and
after two laps its dashboard's Per lap reads `2.60 L`, the laps from the line without the
way to it (#1681). Then the twelve cars race five laps with `start_line_m = 300`: the grid
stands behind the start line, GT7 flags each car at the finish line (`start` with `laps`) and
its sender stops three seconds later, before the start line. Checked: Final Lap on the HUD
as the leader starts lap 5, every car finished with five laps, the relay's winner GT7's, and
Chequered Flag in place of Final Lap (#1675).

Three short scenarios cover what the race events leave out. `no-telemetry` (`[event]
driver_telemetry = false`, the default of a new league): two stints without any driver data,
the race timer set and started by hand, RED FLAG's cover and banner, NEXT and Stop event.
`feed-loss`: the on-air stream goes offline (`stream.channel` with a status), the relay's
auto-cover rises and falls by itself, then the stream ends for good twice and a new link in the
running stint's Schedule row plays after a reload: first one Comms 1 submits in the cockpit and
the director approves in the Schedule area, then one the director types into the row
(`schedule_link`). It tests the mechanics; the crew has no fixed
procedure (`docs/crew-roles.md`). `flag-signals`: Safety Car, VSC, green and the chequered flag
on a racing field under each `FLAG_ON_AIR` choice (`[event] flag_images = true` puts the six
flag images into the run's graphics).

`outages` (about 3.5 min, `auto_failover = true`, Part 1 streaming) takes three services away, one
after the other. The Sheet (`sheet.down`): HUD and program keep their last state, the panel shows
TIMER SHEET SYNC FAILED and the health reason, a link saved for stint 2 stays IN RELAY while Feed B
already plays it, and after `sheet.up` link and timer reach the Sheet and the banner goes. The
on-air stream: the relay cuts to Intermission once with one Discord post, stays there when the
stream is back, and the director returns to Stint. OBS (`obs.down`): banner and health reason, a
HUD message and the timer's HIDE still work, no false "stream stopped" post, and NEXT cuts again
after `obs.up`. NEXT during the OBS outage is left out: its fallback is the Companion board.

`arm-pov` (about 1 min, `manual_arm = true`) arms stint 1 in the feed's Troubleshoot row and stint
2 on the live column's key; NEXT stops the outgoing feed. The director types a driver's link and
name into the POV row, which pulls nothing before POV RELOAD, shows the POV (program, HUD box and
name), hides it, presses POV STOP, then arms stint 3 and stops it again.

`takeover` (about 1 min, `[event] second_producer = true`, no driver telemetry) is a producer
takeover between two relays on one machine. Producer A starts the event, the director sets and
starts the race timer, sends two crew chat messages and takes NEXT to stint 2 on A. Producer B
then runs `event takeover` against A's control port without `--stint`, A stops its event, the
director's NEXT on B's panel goes to stint 3, and B stops its event. Checked: the CLI read stint 2
from A's relay with no failed pull and no timer warning, B is on stint 2 with A's league id and
name, B's crew chat holds A's messages, B's timer runs with A's duration and end (B never set
one, both come from the Sheet's Timer tab) and keeps running after A's stop, B's Health Monitor
lists the `takeover` event with both producer names, and the webhook sink got the takeover post.
The broadcast output's switch is a crew procedure and not played.

`league` (about 3 min, one stint, 4 cars) is an event with the league's own service and public
timing host. The producer loads `SIM-MATCH-1` with its widgets on the timing page, the director
shows and hides the `Match` widget, the timing host's connection drops, and at the finish the
service answers pending, then stored with a graphic, which the director takes and puts on air as
RACE RESULTS. Checked: no field outside the contract
(`src/docs/design/league-service.openapi.yaml`) ever reached the service and none outside the
public view the host, the lists written out in the scenario; no lap reached the host less than
24 s after the live state (the public delay is 30 s, the live state goes out every 2 s, later
after a failed post); the reconnect, the brand logos, the stored order, and the room's `end` at
Stop event.

`simulcast` (about 1 min, `solo-commentary`, no driver telemetry) streams a Part to YouTube and
Twitch through the simulcast service. Twitch goes away until the health monitor warns (15 s),
then comes back. Checked: the panel's YT and TW chips, video frames at both platforms, one
unbroken YouTube connection throughout, the health reasons, both streams ended by End Part and
the service gone after Stop event. The run fails when a service log holds a stream key.

Besides the events above, `obs-check` (about 5 min, one stint, 4 cars) is the preflight of a
long record run: `event_sim.py --scenario obs-check --record DIR --obs real --out OUT` on the
recording machine before `full`. Over Comms 1's live feed the director puts each full-screen
element on program, and the `obs` role checks it with `opaque` and shoots the program
(`program-*`): the live timing table before the start, Standings, the Standby Cover of RED
FLAG, the Intermission scene and the live timing table the relay puts on air at the finish.
The driver dashboard is an overlay with a transparent page around its tower and map, so it
gets a program shot only. Each check is a leaf, so one failure still checks the rest. With
the simulated OBS it checks the plumbing only. `tests/test_event_sim_roles.py` holds it and
`full` to the leaf rules.

### Record mode (`--record`, `--obs real`, #1310)

Records a scenario for the event walkthrough video (spec
`docs/superpowers/specs/2026-11-24-event-walkthrough-video-design.md`). The renderer reads
only DIR.

```bash
python3 tools/event-sim/event_sim.py --scenario full --out OUT --record DIR              # simulated OBS
python3 tools/event-sim/event_sim.py --scenario full --out OUT --record DIR --obs real   # program from a real OBS
python3 tools/event-sim/event_sim.py --restore-obs   # macOS: put back the OBS configuration a killed run left
```

- Pages: each page role's browser context records its page as a Playwright video into
  `DIR/pages/<role>/` at the page's own viewport. Only in a record run, two init scripts go
  into each context: a pointer with a click mark (`pointer-events: none`, top frame only)
  and a stylesheet, adopted before the first paint, that paints the webhook URL fields
  black, since they carry a real token. The run's own invite, timing and sender links stay
  readable: their tokens die with the run's secret. The mask changes paint only, so the
  roles still read the masked text. A
  click, fill or choice first moves the mouse to the control in `POINTER_STEPS` moves.
  A `shot` hides the pointer and its click mark (`builtin.HIDE_POINTER`): they belong in
  the page videos, never in a still.
- `DIR/timeline.json`: `steps` (each step that ran: `id`, `role`, `action`, `status`,
  `start`, `acted`, `end`, plus `caption`, `chapter`, `focus` and `card` when the scenario
  step has them), the scenario's `intro` and `outro` when it has them and `recordings` (`view`, `kind` page or program, `file` relative to DIR, `size`,
  `start`) and `navigations` (each page load of an open page, `view`, `start`, `end`: the film
  shows the view's frame from before the load until `film_plan.NAV_SETTLE_S` after it, never
  the blank page). A tab a step opens is its own page recording: Race Control's Show standings tab
  is the view `race_control:standings`, which a scenario's `focus` may name. `acted` is when the action returned; from there to `end` the step waited for its
  expects, which the film treats as waiting time; a captioned `get` or `read` step, which only reads, gets its caption around its `end` instead. All times are seconds since the engine started; a recording started before has a negative
  start. It goes through the run's redaction.
- Chapter states (`chapters.py`, #1427): before the first step of each chapter, a record run
  saves its state into `DIR/states/NN/`, NN numbering the chapters from 1 in file order.
  - What it saves:
    - the engine's results and time;
    - the app home's `profiles/` and `runtime/`, without graphics, media, logs and the relay stamps;
    - the SQLite files, copied through SQLite's backup;
    - the stream stub's channels and cards;
    - the fakes' state;
    - OBS's program and preview scene, item visibility, mute, volume and streaming. Input settings stay out, since they name the run's ports;
    - each role's `saved()`, plus the pages that were open. The roles are kept after the stack,
      so a `drivers` field is never behind the relay's kept race: the cars are a little ahead,
      which the relay counts as a sender gap. The field keeps every car, its pit stop and next
      lobby's car, the senders and the random state, its runner-clock times as ages
      (`drive.FIELD_STATE`, `CAR_STATE`, `SENDER_STATE`), and drives on at the restore.
  - The state holds the run's secret and the driver codes. Its folder is `0700` and stays on the recording machine.
  - A state that cannot be written is a soft finding.

  `--from-chapter N` (needs `--record DIR`) starts a fresh stack from chapter N's state.
  - Right before the relay starts it moves the state's wall-clock stamps by the time since
    the save (`chapters.move_to_now`): the race timer in `timer.json` and the Sheet's Timer
    tab, the invite's `created`, `on-air.json`'s `alive` and the stub channels' stall and
    freeze windows. So a resume days later keeps the event within its continue window and
    the timer's time left, less the relay's own start. It also moves the race state the
    recording keeps (#1542), through the relay's own `Race.restore_state` and `state`, its
    distance history (`race_history`'s `base`), and
    the wall times of a kept red flag crash in the actions file, so the restarted relay counts
    on as after a short sender gap. The race recording's samples, the health history,
    `session.json` and message times keep their times, so a report or race review shows the
    break.
  - It runs with the same secret and fakes, puts OBS back, and starts the relay with
    `--stint N` or `--qualifying` from `on-air.json`. OBS starts with the saved scene items
    (`chapters.collection_with_items`). The relay shows its on-air feed at its start, Feed A
    for `--stint N`, as after a real restart; a real OBS starts after the relay and misses
    that, so once OBS is up the stack calls the relay's own STINT (`GET /obs/stint/live`,
    `Stack.align_feeds`). The restore leaves Feed A and Feed B to that and sets both to close
    when inactive, which `relay start` does and the stack's `relay run` does not. When the
    event was stopped at the seam, it starts no relay.
  - It reopens the open pages and runs the steps that had not run, on the old clock.
  - It saves the later chapters again.
  - `timeline.json` keeps the old steps, recordings, shots and page loads up to the seam, and the new ones after it. An old recording open at the seam plays on until its view's new recording starts, when that is within `SEAM_BRIDGE_S` (10 s), so the view stays on the stage while its page reopens. Otherwise it ends at the seam. The new OBS recording starts with black feeds, so the film shows the old program recording's last frame for its first `film_plan.PROGRAM_OPEN_S` (2 s). The old timeline stays as `timeline-before-chapter-NN.json`.
  - A role that cannot be kept raises `roles.NotSaveable`. A restore whose later steps need such a role is refused. Today that covers the sender and probe roles and CTC.
  - A seam after the finish works since the relay keeps a finished race over a restart (#1538, #1546).

  `--to-chapter M` (needs `--record DIR`, with or without `--from-chapter`) saves chapter M+1's
  state and ends the run before its first step. The timeline then ends after chapter M, so the
  film does too, until a run `--from-chapter M+1` records on. A state whose steps the timeline
  lacks, such as one an older run saved past that end, is refused with the chapter to record first.
- Feeds and clips: the stream stub runs the `card` look, and before the relay starts the
  run renders every title in one Chromium session (the cards of the scenario's
  commentators, the clip titles and a demo stand-in for every graphic the collection reads,
  into the app home's `runtime/demo/graphics`) and draws `intro.mp4`, `trailer.mp4` and `outro.mp4`
  (9 s, the title image over the card colours, silent audio) into the app home's
  `runtime/demo/media`, where the localized collection reads them.
- Limits: `record.py` states `RECORD_MEMORY` (6 GiB: on macOS `full` with page videos
  peaked at 2.75 GB for the whole tree and the second OBS at 0.74 GB, which `--obs real`
  starts as a descendant of the run), `RECORD_TASKS` and `RECORD_CPU_PERCENT`. Before the unit or the stack
  starts, the run is refused off Linux and macOS, without Playwright, with an ffmpeg that
  lacks one of `record.FILTERS` (all in a stock build; `drawtext` is not needed), on a Linux host whose MemAvailable is
  below the memory plus `e2e_safety.MEMORY_MARGIN`, and on a Mac with less memory. On local
  Linux the run's unit gets these limits (`e2e_safety.enter(..., limits=)`, carried to the
  owner watcher). Outside a verified unit (macOS, a hosted runner) a watchdog samples the
  run's whole process tree every `WATCH_INTERVAL_S`, walking ppid from the run, since
  Playwright's driver, the browsers and their ffmpeg run in their own process groups. Past
  the memory limit it sends the run a SIGINT (the report gets a hard finding, the cleanup
  still quits OBS and restores its configuration) and kills the descendants when the tree is
  still over the limit `WATCH_GRACE_S` later. Once the run is in its cleanup it is no longer interrupted,
  only killed past the grace. `--record` with `--repeat` is refused.
- `--obs real` (needs `--record`; `obs_real.py`): OBS as a second instance (`--multi
  --minimize-to-tray --disable-missing-files-check`, on macOS also
  `--disable-shutdown-check`) with the Sim profile (1920x1080, 30 fps, mkv into
  `DIR/program/`), the demo collection under the profile's `OBS_COLLECTION` name with its
  tokens pointing into the app home and every capture input turned into an empty media
  input of the same name, and its WebSocket on a free port with a random per-run password
  (obs-websocket listens on every interface; the run's client and the relay connect to
  127.0.0.1 with it, through `RACECAST_SIM_OBS_WS_PASSWORD`, and the report redacts it). OBS
  gets port and password on its command line (`--websocket_port`, `--websocket_password`,
  obs-websocket 5 turns authentication on and saves neither), so no file holds the password;
  OBS logs its command line, so the copied `obs.log` is redacted. Its
  stream target is the run's RTMP sink (`fakes/rtmp_sink.py`): an ffmpeg that listens on a
  free loopback port, reads a Part's stream and drops it, and listens again for the next
  Part. It runs under `e2e_child.py` like the services, starts before OBS and stops after it.
  The run sets `RACECAST_SIM_RTMP`, so a Part's start points OBS at the sink instead of the
  Channel tab's platform (`obs_ws.stream_service_payload`); nothing leaves loopback, and
  `obs.streaming` reads a real stream. On Linux its configuration lives under the work dir (`XDG_CONFIG_HOME`),
  so a running OBS of the user stays untouched. On macOS OBS ignores that: the run refuses
  while any OBS runs (`pgrep -x OBS`), copies `~/Library/Application Support/obs-studio` with
  `ditto` to a temporary copy, verifies it, renames it to `obs-studio.racecast-sim-backup`
  and only then writes `obs-studio.racecast-sim-backup.complete`; a copy that breaks off is
  removed. After the run it copies the backup next to the folder, verifies the copy, swaps
  it in (a folder already gone is just replaced) and compares every file by SHA-256. The
  backup is removed only when they match. The quit and the restore hold SIGINT, SIGTERM and
  SIGHUP until they finished; a restore that cannot finish prints the way back. A backup
  left over (a run killed from outside) refuses the next run and names the recovery:
  `event_sim.py --restore-obs` refuses while OBS runs and refuses a backup without its
  completion mark (the run that made it never changed the folder), restores the folder,
  verifies every file and removes the backup only when they match. Its WebSocket listens
  before OBS has loaded and answers 207 (not ready) meanwhile; the run asks again until the
  start timeout (60 s). The run starts the recording once the stack is up and stops it after
  the pages closed, each time until `GetRecordStatus` reports it; the program's start on
  the timeline is the moment OBS answered StartRecord. OBS starts only after the relay answers on its port, because a relay page that
  finds the relay down keeps Chromium's error page; after the start the run reloads every
  relay page once (`refreshnocache`) and notes it in `obs-state.json` (`refreshed`). The RTMP
  sink starts earlier. Evidence for a live run, in `OUT/logs`: `obs-state.json` (`when` start, and
  stint once the first `Stint` scene is on air: `program_scene`, its items with their
  visibility, each browser source's url, width and height), `hud-source-start.png` and
  `hud-source.png` (the HUD source alone at those moments) and `obs.log` (the log files this
  OBS wrote, copied before the restore removes them on macOS), all redacted. After the start the run checks that OBS's first relay page opens the run's
  URL and refuses an OBS that loaded another collection. Then OBS gets
  SIGINT on its own PID only (OBS 32.1 and later save and close on SIGINT; obs-websocket has
  no quit request), SIGTERM 30 s later, and only after that is its process group killed, as
  a finding. A signal to the whole group kills the browser's GPU process first. The probes
  and the `obs` role read OBS through `ObsMirror`, an `ObsState` of the same collection
  that follows OBS's program scene, item visibility and outputs. `program_channels` reads
  each visible feed from OBS's own BMP screenshot of that feed source (`source_frame`, at
  most every 0.5 s per source), never the relay's port: on program the Overlay's panel
  covers the identity strip, and a black or failed picture names no channel.
- Program shots and opacity (`opacity.py`): the `obs` role's shot is OBS's own PNG of its
  program scene (GetSourceScreenshot through `ObsMirror`), the stand-in's render without
  `--obs real`. Its `opaque` action (`source`, `points` as [x, y] fractions or `grid` [cols,
  rows], default 4 x 3, `tolerance` default 20, `wait` default 3 s) reads OBS afresh, needs
  the source shown in the program scene, then takes the program and the source alone at
  640 px and compares the mean of a 7 px block at each point. It fails hard where the
  source alone has alpha below 250 (OBS clears a screenshot to transparent, so a page
  whose background OBS's source CSS cleared shows there even over a black feed) or where
  the program differs from it by more than the tolerance in a channel, and keeps both
  pictures as `OUT/shots/opaque-<source>-program.png` and `-source.png`. Choose points
  where nothing lies above the source: the Standby Cover lies under the Overlay, the HUD
  and the driver dashboard. The stand-in paints its opaque list (see Simulated OBS) as
  opaque, so there the check proves the plumbing only, never skips.

### Event walkthrough video (`tools/build-event-video.py`, #1312, #1313)

The film is a maintainer run in two steps: record a scenario, then render the recording.
Spec: `docs/superpowers/specs/2026-11-24-event-walkthrough-video-design.md`.

```bash
python3 tools/event-sim/event_sim.py --scenario full --record DIR --obs real --out OUT
python3 tools/film-contact-sheet.py DIR [--out DIR2] [--workers N]   # look before the render
python3 tools/build-event-video.py DIR [--music TRACK]... [--workers N] [--from T] [--to T | --chapter N]
```

- Contact sheet: before the render, `film-contact-sheet.py` (logic in
  `event-video/contact_sheet.py`) writes `contact-sheet.html` and its JPEG frames (640 px
  wide) into the render's output dir. For each captioned step it shows one frame of the
  program recording and one of each view in the step's `focus` (else the step's role) at the
  step's `end`, with its chapter, caption, id, time and status; a step that did not pass has a red
  border. A view's frame is its recording at that engine time less the recording's `start`,
  the time base `film_plan.py` uses. One ffmpeg seek per distinct frame (`-ss` before `-i`,
  four at a time), so `full` takes a minute or two, not the render's hour. Exit 1 when a
  frame could not be made. `build-event-video.py` prints the command before it renders.

- Machine: recording runs on the maintainer Mac (Apple M3, 8 cores, 16 GB). The Linux box
  broke the CPU, task and memory limits of the local E2E unit in gate G4. Record mode
  limits itself to 6 GiB, 4096 tasks and 600 % CPU (`record.py`). `full` takes about
  43 minutes and writes about 1.2 GB of page videos.
- OBS: `--obs real` needs OBS 33 on macOS 27.2; OBS 32.2.2 crashes at launch there. Your
  own OBS stays closed for the whole run. On macOS the run refuses while any OBS runs, and
  it backs up `~/Library/Application Support/obs-studio` and restores it afterwards. A run
  killed from outside leaves the backup, and the next run refuses until
  `event_sim.py --restore-obs` puts it back. Without `--obs real` the OBS stand-in runs,
  nothing records the program, and the film leaves the program view out.
- Render: the renderer transcodes each recording once to all-keyframe VP8 (about 2.5 GB
  per recording of `full`, about 25 GB in all) and checks the free disk before it starts.
  `--from`/`--to` (seconds, `m:ss` or `h:mm:ss`) render a part of the film, named
  `event-walkthrough-<a>s-<b>s.mp4`. `--chapter N` renders chapter N alone as
  `event-walkthrough-chapter-NN.mp4`. Segments start at each chapter and are named after
  a hash of the frames they show, so a render reuses every segment whose frames did not
  change: a killed render resumes, a chapter rendered alone is part of the whole film, and
  a fix that touches one chapter renders only that chapter again. A changed stage page or
  encoding renders everything. Hashing the frames takes about 0.1 ms per frame. The whole
  film removes the segments it no longer uses. Render only after the recording has ended,
  never next to it: the recording needs the Mac's CPU.
  `--music` names one track and repeats for more: they play quietly in the given order,
  each crossfading into the next (3 s), and repeat until the film ends. The tracks are
  checked before the capture starts. Without it the film is silent.
- Title cards: the intro (5 s), a card before each chapter whose step has one (3 s) and
  the outro (6 s) add film time and play no source time. A recording whose timeline has no
  card takes them from `tools/event-sim/scenarios/<scenario>.toml`, so an older recording
  gets the current texts; a step card only lands on a recorded step that opens the same
  chapter.
- Outputs under `runtime/event-video/<name of DIR>/` (or `--out`): `event-walkthrough.mp4`,
  `chapters.txt` and `captions.vtt`, plus `work/` with the transcodes and segments.
- Films, clips and recordings are never committed; the user uploads the film.
- The Telemetry Sender film records `sender` without `--obs real`, so its stage shows the
  drivers overlay as `page:tower`. A GT7 recording replays as the PlayStation:
  `RACECAST_SIM_GT7_REPLAY=PATH.gt7rec python3 tools/event-sim/event_sim.py --scenario
  sender --record DIR --out OUT`, then `build-event-video.py DIR`. The recording is never
  committed and should be a Grand Valley Highway 1 race from its start, the scenario's
  layout, so its lap counter runs with the field's; without it the PS5 drives a synthetic
  race. The drivers follow the layout's line only when `runtime/gt7` of the checkout holds
  the downloaded data (`racecast gt7-data update`), and a recording needs that line: on the
  simulated lap its `ps5` step fails.
- Pipeline check: every dispatch of the manual Event simulation workflow also runs the
  `event-video` job. It records `smoke` with `--obs sim` and renders its first five
  seconds, then uploads the part, `chapters.txt`, `captions.vtt`, the timeline and the
  report. `tests/test_event_sim_workflow.py` pins that job.
- Stage page tests: the ones in `tests/test_event_video.py` need Playwright and ffmpeg and
  skip without them. CI's `visual` job runs the file with `EVENT_VIDEO_REQUIRE_STAGE=1`,
  which turns a skip into a failure.

## Driver replay (`tools/driver-replay.py`, #1115)

Up to 15 simulated senders for a running relay: they register on the event's invite,
approve themselves on the tailnet route `/drivers/requests/approve` (so the relay must
listen on the tailnet or loopback, as the default `--relay` does) and post encrypted GT7 packets along the picked layout's line through the real ingest
route, with lap times, best laps and fuel. `--gap` sets the start spacing (small values
give a dense pack for the track map). Needs a running event, whose `racecast event start`
creates the invite, and the same `racecast event track ID`. `event invite --new` only
renews the invite and otherwise refuses with "No event is running". The screenshots of the dashboard, desks and cockpit use it with
the demo profile. Never point it at a league during an event: its senders take real
entries and its laps reach the race and the fastest lap; a profile other than `demo`
needs `--force`. `--pending N` registers N more drivers for the second stint and leaves
them waiting for approval (the desks' Driver requests). Its cars and senders are the event
simulation's driver library (`tools/event-sim/drive.py`). `tests/test_driver_replay.py`
pins its packets to the GT7 layout.

```bash
python3 tools/driver-replay.py --profile demo --track 6e378b --cars 15 --gap 4
```

## Prove a text-only change (`tools/ast-gate.py` + `tools/html-gate.py`)
Two maintainer gates for a pass that is supposed to touch comments and prose only.
Both compare the working tree against a base ref and are read-only.

`ast-gate.py <base-ref> [paths]` parses each Python file, drops docstrings and blanks
prose string constants, then requires the rest to be identical. A changed string
without whitespace is never prose, so a mangled flag, digest or dict key counts as a
logic change rather than a rewording. Strings are compared positionally, so two
swapped ones cannot cancel out, and a file that mentions `__doc__` also reports
docstring changes, because there the module docstring is CLI output.

`html-gate.py <base-ref> <files>` does the same for a page: it strips HTML, CSS and JS
comments and requires everything else to be byte-identical, then syntax-checks every
inline `<script>` with `node --check`. Its comment stripper knows string and regex
literals. Without that it desynchronises on a class like `/[&<>"']/g` and reports every
later comment as a change, which once nearly cost a correct batch.

Neither gate judges wording. Both list what changed so a human reads it.

## Broadcast-asset renderer (`tools/render-assets.py` + `tools/assets_kit.py`)

Renders a league's stills (Standby, Intermission, …) and intro/outro clips from
an **asset kit** in its profile. `--help` documents the invocation and
`profiles/example/assets-src/README.md` the kit contract; what neither can tell
you:

- **Frames must depend only on `t`.** The renderer sets time explicitly per
  frame (`window.renderAt(scene, t)`) instead of letting CSS animate. A kit that
  reaches for a CSS animation, `requestAnimationFrame` or `Date.now()` renders
  differently on every run and breaks `--probe`, which jumps straight to second
  24 without rendering the 23 before it.
- **A music cut is coupled to the animation.** `audio.start` in `kit.json` and
  the beat the scene is built around are one decision: if the track's first beat
  is at 0:24 and the logo reveal sits at 23.5 s, `start` must be 0.5. Change one
  and the other has to move, or picture and sound drift apart, this was live
  once (the cut started at 4 s and the hit landed 3.5 s early).
- **League kits never enter the repo.** `profiles/*` is gitignored bar the
  committed `example`, `demo`, `solo-commentary` and `solo-pov` profiles, so a real kit (with its poster crops and league logos)
  stays machine-local and travels via `racecast profile export`. Licensed music
  is additionally gitignored; a missing track renders the scene silent instead
  of failing, so a kit still works for someone without the audio.
- Pure logic (manifest validation, filename guarding, ffmpeg argv, text merge)
  lives in `assets_kit.py` and is covered by `tests/test_assets_kit.py`; the
  browser/process layer stays in the script, the same split as
  `e2e_checks.py` vs `e2e.py`.

## Maintainer probes and scripts (moved from the root CLAUDE.md)
```bash
python3 tools/e2e.py --real-league NAME   # local-only: drive the copied real-league dev build (refuses under CI)
python3 tools/e2e.py --playwright [--headed] [--shots DIR]  # optional rendered checks / visible browser / MCP-free screenshot tour
runtime/pw-venv/bin/python tools/e2e.py --visual   # visual acceptance run -> runtime/visual-report/report.html

# Refresh the bundled GT7 reference data (src/assets/gt7/: car tables from
# ddm999/gt7info, MIT-0; track catalogue index.json from
# jbhoorasingh/gt7-datalogger-track-data, CC0) that name the telemetry car id (#713)
# and track (#787). Run before a release when GT7 added cars or tracks. The track
# signatures never ship; each install downloads them (gt7_data.RUNTIME_ONLY).
python3 tools/fetch-gt7-data.py         # --dry-run lists added/removed cars and layouts

# Fetch any missing HUD country flags from the sheet's Configuration tab
python3 tools/fetch-flags.py            # adds missing -> src/assets/flags/ (keeps old)

# Probe the broadcast-chat reader (#294) against a LIVE channel: standalone, no
# Sheet/relay/UI. YouTube: resolve the live videoId via yt-dlp + tail Innertube chat.
# Twitch: anonymous IRC (auto-detected for twitch.tv URLs, or --twitch for a bare name).
python3 tools/broadcast-chat-probe.py https://www.youtube.com/@SomeChannel  # --resolve-only / --cookies
python3 tools/broadcast-chat-probe.py https://www.twitch.tv/SomeChannel     # or: --twitch SomeChannel

# Probe GT7 UDP telemetry (#324) against a LIVE PS4/PS5: standalone, no relay/Sheet.
python3 tools/gt7-telemetry-probe.py --ps-ip 192.168.1.42   # heartbeat + decrypt + field dump
# Stop the relay first: only one listener can own UDP 33740. It requests the extended
# "~" format; a console still streaming "A" switches only after ~10 s of silence.
python3 tools/make-demo-recording.py --out runtime/solo-pov/telemetry-recordings   # synthetic GT7 recording for the Telemetry view (needs runtime/gt7/signatures.json; --mirror: unknown track)

# Publish the GitHub wiki from src/docs/wiki/ (maintainer; --dry-run to preview)
python3 tools/sync-wiki.py
```
