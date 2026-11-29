# Sender dashboard implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The driver telemetry sender serves a local browser dashboard of the driver's own GT7 telemetry, next to the upload or on its own for practice.

**Architecture:** A new stdlib module `src/scripts/gt7_dash_engine.py` parses decrypted base packets and computes the dashboard values. A widget script `src/ui/telemetry-widgets.js` and a page `src/relay/sender-dashboard.html` render them. The single-file sender `src/relay/racecast-sender.py` carries byte-identical copies of `gt7_crypto.py`, `gt7_dash_engine.py`, the widget script and the page as raw string constants, loads the two Python copies as modules, decrypts every third packet on a worker thread and serves the page and a JSON snapshot from a `ThreadingHTTPServer`.

**Tech Stack:** Python 3.8+ stdlib only (the sender's floor), plain browser JS without a build step, stdlib test scripts under `tests/`.

**Spec:** `docs/superpowers/specs/2026-11-29-sender-dashboard.md` (copy of issue #1392).

## Global Constraints

- Sender and every copy it carries: Python 3.8 or newer, standard library only. No `zip(strict=)`, no `X | Y` types, no `match`, no `dict |`.
- Dashboard on by default, bound to `127.0.0.1` only. `--dashboard-lan` binds the LAN interface (`0.0.0.0` only when it is unknown) next to a loopback listener without token and requires a random token (`secrets.token_urlsafe(16)`) in the URL. `--no-dashboard` turns it off.
- Nothing of the dashboard goes through the relay or the Funnel.
- Without `--url` and `--code` (and without `--key`/`--name`) the sender runs the dashboard alone for practice.
- Packet format `A` stays. No steering angle anywhere on the page.
- Decrypt about every third packet (about 20 Hz); the page polls at 10 Hz. The upload always wins: the dashboard backs off first.
- Tyre colour bands: the HUD's thresholds `(70, 85, 95)` °C and band names `cold` / `optimal` / `hot` / `critical` (`gt7_telemetry._band`), the HUD's gradients from `src/obs/hud.html` `.tw[data-band=...]`.
- Units km/h or mph and °C or °F, set separately; units and hidden widgets stored per browser in `localStorage`, every access in `try/catch`.
- Copies in the sender are byte-identical to their sources; a test pins each one.
- Code and docs in English. argparse `help=` strings ASCII only. Minimal comments.
- New entry points call no `logsetup` (the sender is standalone); text-mode subprocess rules do not apply (no subprocess).

## Review Focus

1. A GT7 restart of the same track (lap counter back to 0 or 1) mid-practice: optimal lap, average, fuel use and the reference lap reset; old laps do not leak into the new session. Test in Task 1.
2. The dashboard port already taken by another program: the sender says so once and keeps uploading. Test in Task 3.
3. A browser on the LAN without the token, or with a wrong one, gets 403 for the page and `/data`; a request to the localhost server with a foreign `Host` header (DNS rebinding) gets 403. Test in Task 3.
4. A long upload outage that fills the queue: decryption drops to every twelfth packet while more than `MAX_BATCH` packets wait, and the queue's drop count does not rise because of the dashboard. Test in Task 3.
5. `localStorage` throwing (private window): the page still renders with km/h, °C and all widgets. Check in Task 4's visual step with storage blocked.

---

### Task 1: The dashboard engine

**Files:**
- Create: `src/scripts/gt7_dash_engine.py`
- Test: `tests/test_gt7_dash_engine.py` (stdlib runnable script like the other `tests/test_*.py`, functions named `t_*`, a `__main__` loop that runs them and prints `ALL PASS`)

**Interfaces:**
- Produces:
  - `parse(plain: bytes) -> Packet | None`: `Packet` is a `collections.namedtuple` with `speed_mps, rpm, rpm_alert_min, rpm_alert_max, gear, suggested_gear, throttle, brake, fuel_level, fuel_capacity, tyre_temp (4-tuple), lap, total_laps, best_ms, last_ms, position, car_count, on_track, paused, loading, pos_x, pos_z`. None for a buffer shorter than `0x128`.
  - `class DashEngine` with `update(pkt: Packet, now: float) -> None` and `snapshot() -> dict` (keys below).
  - Constants `TYRE_AVG_S = 30.0`, `TRACE_S = 5.0`, `SECTOR_M = 200.0`, `SLOW_LAP = 1.10`, `TYRE_BANDS = (70.0, 85.0, 95.0)`.

Offsets (all little endian): the ones in `gt7_telemetry.py` (`OFF_SPEED`, `OFF_RPM`, `OFF_FUEL_LEVEL`, `OFF_FUEL_CAP`, `OFF_TYRE_FL..RR`, `OFF_LAP`, `OFF_BEST_MS`, `OFF_LAST_MS`, `OFF_RACE_POSITION`, `OFF_FLAGS`, `OFF_GEAR`, `OFF_THROTTLE`, `OFF_BRAKE`, `OFF_POS`) plus `OFF_TOTAL_LAPS = 0x76` (int16), `OFF_RPM_ALERT = 0x88` (uint16 min, uint16 max at 0x8A). Gear byte: low nibble current gear, high nibble suggested gear (15 = none → None). Position and car count follow `gt7_telemetry.parse_packet` (None outside a race).

`snapshot()` keys: `speed_mps, gear, suggested_gear, rpm, rpm_max, shift (bool: rpm >= rpm_alert_min > 0), throttle, brake (0..1), tyre_now (4), tyre_avg (4, 30 s mean), tyre_band_now (4), tyre_band_avg (4), fuel {level, capacity, per_lap, laps_left, time_left_s}, lap, total_laps, position, car_count, lap_clock_s, predicted_s, delta_s, delta_trend ("up"|"down"|"flat"|None), last_s, best_s, avg_s, optimal_s, trace [[t_rel, throttle, brake], ...] over the last 5 s`.

Rules:
- A lap closes when the lap counter rises. Its time is GT7's `last_ms` from the first packet within 3 s after the line whose `last_ms` differs from the value before the line; else the accumulated on-track time.
- A closed lap is clean unless: it contains a standstill of 2 s or more (`speed < 0.5`) or a fuel rise over 0.05 L; it is the session's first lap or follows a lap with a pit stop or refuel (out lap); it contains a paused, loading or off-track packet or a gap over 2 s between packets; its time is over `1.10 ×` the session's best lap.
- `avg_s` and `fuel.per_lap` average clean laps only. `laps_left = level / per_lap`, `time_left_s = laps_left × avg_s`.
- `best_s` and `last_s` come from GT7 (`best_ms`, `last_ms`, None when -1).
- Reference for delta: the fastest clean lap's (distance, time) samples every 4 m. `delta_s = lap_clock_s − ref time at the same distance` (linear interpolation), `predicted_s = ref lap time + delta_s`, trend over 1.5 s with a 0.02 s dead band like `gt7_telemetry`.
- Optimal lap: for each clean lap, the time of each 200 m mini-sector (interpolated at the boundaries, the last partial sector by itself); best time per sector index; `optimal_s = min(sum of bests, fastest clean lap)`; None before the first clean lap.
- New session (lap counter goes down, or an on-track position jumps over 500 m between packets): clear laps, reference, optimal, fuel and average.
- Python 3.8 syntax: the test parses the file with `ast.parse(src, feature_version=(3, 8))`.

- [ ] **Step 1: Write the failing tests.** Build plaintext packets with a test helper `_plain(**fields) -> bytes` (a `bytearray(0x128)` with `struct.pack_into` at the offsets above). Tests and their key assertions:
  - `t_parse_reads_gear_shift_point_and_laps`: gear byte `0x43` → `gear == 3`, `suggested_gear == 4`; `rpm_alert_min == 7000`, `rpm_alert_max == 7800`; `total_laps == 12`; `parse(b"\0" * 0x100) is None`.
  - `t_shift_flashes_at_gt7s_point`: rpm 6999 → `shift is False`; rpm 7000 → `shift is True`.
  - `t_clean_laps_drive_the_average_and_fuel`: drive an out lap and three laps of 90 s, 3 L each (packets at 20 Hz, `last_ms` updated one packet after the line) → `avg_s == 90.0`, `fuel["per_lap"] == 3.0`, `laps_left == level / 3.0`, `time_left_s == laps_left * 90.0`.
  - `t_dirty_laps_stay_out`: one lap each with a 2.5 s standstill, a refuel, a paused packet, 100 s against a 90 s best (over 110 %) and the lap after the pit lap → `avg_s == 90.0` and the clean-lap count stays 3.
  - `t_optimal_lap_takes_the_best_sectors_capped_at_the_fastest`: two clean laps of 1000 m whose first and second halves trade the faster sector → `optimal_s` equals the sum of the faster sectors and is below both laps; a case where the sum would exceed the fastest lap returns the fastest lap.
  - `t_delta_and_prediction_follow_the_reference`: after a 90 s reference lap at constant speed, half a lap driven 1 s slower → `delta_s ≈ 1.0` (±0.1), `predicted_s ≈ 91.0`, `delta_trend == "up"`.
  - `t_a_new_session_resets_the_laps` (Review Focus 1): clean laps, then lap counter back to 1 → `avg_s`, `optimal_s`, `fuel["per_lap"]`, `delta_s` all None; a 600 m position jump does the same.
  - `t_tyres_average_over_30_s`: 40 s at 80 °C then 10 s at 100 °C → `tyre_avg[0] == 85.0` (±0.5), `tyre_band_now[0] == "critical"`, `tyre_band_avg[0] == "optimal"`.
  - `t_trace_keeps_five_seconds`: 8 s of packets → every `trace` entry has `t_rel >= -5.0`.
  - `t_runs_on_python_38`: `ast.parse(open(src).read(), feature_version=(3, 8))` succeeds and the file imports nothing outside `struct, math, collections, bisect`.
- [ ] **Step 2: Run** `python3 tests/test_gt7_dash_engine.py`. Expected: fails with `ModuleNotFoundError: gt7_dash_engine`.
- [ ] **Step 3: Implement** `parse`, `Packet`, `DashEngine` in `src/scripts/gt7_dash_engine.py` with the rules above. No `'''` anywhere in the file (Task 2 embeds it in a raw `'''` string).
- [ ] **Step 4: Run** `python3 tests/test_gt7_dash_engine.py` and `python3 tools/lint.py`. Expected: `ALL PASS`, `All checks passed!`.
- [ ] **Step 5: Falsify** each rule once with `snap=$(git stash create)` / `git restore --source="${snap:-HEAD}" -- src/scripts/gt7_dash_engine.py` (110 % factor, out-lap rule, sector cap, session reset); the named test fails on its assertion each time.
- [ ] **Step 6: Commit** `feat(sender): a stdlib dashboard engine for the driver's own GT7 telemetry`.

### Task 2: The copies the single-file sender carries

**Files:**
- Create: `tools/sync-sender-copies.py` (maintainer script: rewrites the copy blocks in the sender from their sources)
- Modify: `src/relay/racecast-sender.py` (copy blocks after the imports, a `_load_copy(name, src)` helper)
- Test: `tests/test_telemetry_sender.py`

**Interfaces:**
- Consumes: `src/scripts/gt7_crypto.py` (`decrypt_packet(data) -> bytes | None`), Task 1's `gt7_dash_engine`.
- Produces: module objects `gt7_crypto` and `gt7_dash_engine` at the sender's top level; string constants `TELEMETRY_WIDGETS_JS` and `DASHBOARD_HTML` (empty strings until Task 4 adds the sources; the sync tool fills them).

Block format, one per copy, in the sender:
```
# copy of src/scripts/gt7_crypto.py: tools/sync-sender-copies.py keeps it equal
_SRC_GT7_CRYPTO = r'''<file content verbatim>'''
```
`COPIES = (("src/scripts/gt7_crypto.py", "_SRC_GT7_CRYPTO"), ("src/scripts/gt7_dash_engine.py", "_SRC_GT7_DASH_ENGINE"), ("src/ui/telemetry-widgets.js", "TELEMETRY_WIDGETS_JS"), ("src/relay/sender-dashboard.html", "DASHBOARD_HTML"))` lives in `tools/sync-sender-copies.py`; the test imports it from there. `_load_copy(name, src)` builds a `types.ModuleType`, `exec`s `compile(src, "<racecast-sender:" + name + ">", "exec")` into it and registers it in `sys.modules[name]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_telemetry_sender.py`:
  - `t_every_copy_in_the_sender_equals_its_source`: for each `COPIES` entry, the sender module's constant equals the source file's text (`open(..., encoding="utf-8").read()`); message `"run python3 tools/sync-sender-copies.py"`.
  - `t_a_copy_has_no_triple_quote`: no source in `COPIES` contains `'''`.
  - `t_the_sender_decrypts_with_its_own_crypto_copy`: `sender.gt7_crypto.decrypt_packet(encrypt(plain, "A"))[:0x128] == plain[:0x128]` with `encrypt` from the repo's `gt7_crypto`.
  - `t_the_sender_and_its_copies_run_on_python_38`: `ast.parse(..., feature_version=(3, 8))` on the sender file and on each Python source in `COPIES`.
- [ ] **Step 2: Run** `python3 tests/test_telemetry_sender.py`. Expected: fails on the missing constants.
- [ ] **Step 3: Implement** the sync tool (replaces each block's string literal between `= r'''` and the closing `'''`, appends missing blocks after the import section, exits 1 with `--check` when anything differs) and the blocks plus `_load_copy`. Until Task 4 the two JS/HTML sources are empty files created in this task.
- [ ] **Step 4: Run** `python3 tools/sync-sender-copies.py && python3 tests/test_telemetry_sender.py && python3 tools/lint.py`. Expected: `ALL PASS`, lint clean.
- [ ] **Step 5: Falsify** by changing one byte in the sender's crypto copy; `t_every_copy_in_the_sender_equals_its_source` fails on its assertion. Restore from the stash snapshot.
- [ ] **Step 6: Commit** `feat(sender): the sender carries pinned copies of the crypto and the dashboard engine`.

### Task 3: Decrypting, serving and the switches

**Files:**
- Modify: `src/relay/racecast-sender.py` (`Uploader.queued()`, `DashboardFeed`, `DashboardServer`, `NullUploader`, `Sender.receive_once`, `main`, module docstring)
- Test: `tests/test_telemetry_sender.py`

**Interfaces:**
- Consumes: Task 2's `gt7_crypto`, `gt7_dash_engine`, `DASHBOARD_HTML`, `TELEMETRY_WIDGETS_JS`.
- Produces:
  - `Uploader.queued() -> int` (packets waiting).
  - `class DashboardFeed(uploader, clock=time.monotonic)`: `offer(data: bytes) -> None` (called for every received packet), `snapshot() -> dict | None`, `start() / stop()`; `stride` attribute: `DASH_STRIDE = 3`, `DASH_STRIDE_BUSY = 12` while `uploader.queued() > MAX_BATCH`. The worker thread decrypts and updates the engine from a `collections.deque(maxlen=2)`.
  - `class DashboardServer(feed, host="127.0.0.1", port=DASH_PORT, token=None)`: `start() -> str` (the URL, `http://127.0.0.1:<port>/` or `http://<LAN address>:<port>/?t=<token>`), `close()`. Routes: `GET /` the page (`DASHBOARD_HTML` with `TELEMETRY_WIDGETS_JS` inlined at the `<!--WIDGETS-->` marker), `GET /data` the snapshot JSON (`{"ok": false}` before the first packet), anything else 404. `Cache-Control: no-store`.
  - `DASH_PORT = 33780`.
  - `class NullUploader`: `put()` does nothing, `stats` dict with the counters `main` prints, `queued()` returns 0.
  - CLI: `--dashboard-lan`, `--no-dashboard`, `--dashboard-port PORT` (ASCII help strings). `--url` no longer required.

- [ ] **Step 1: Write the failing tests:**
  - `t_the_dashboard_decrypts_every_third_packet`: offer 30 packets with a fake uploader `queued() == 0` → the feed decrypted 10.
  - `t_the_dashboard_backs_off_while_the_upload_queue_waits` (Review Focus 4): fake `queued()` returns `MAX_BATCH + 1` → 1 of 12 packets decrypted; the uploader's `dropped` stays 0.
  - `t_the_dashboard_serves_localhost_only_by_default`: `DashboardServer(...).start()` URL starts with `http://127.0.0.1:`; `server.server_address[0] == "127.0.0.1"`; `GET /data` returns 200 JSON.
  - `t_a_foreign_host_header_is_refused` (Review Focus 3): `GET /data` with `Host: evil.example` → 403.
  - `t_the_lan_dashboard_needs_its_token` (Review Focus 3): with `token="abc"`: `/data?t=abc` 200, `/data` 403, `/data?t=abd` 403, `/?t=abc` 200 with `text/html`.
  - `t_a_taken_port_keeps_the_upload_running` (Review Focus 2): bind a socket on a port, start `main([... "--dashboard-port", str(port), "--duration", "0.2", "--listen", ...])` → return code 0 and one line containing `dashboard off: port`.
  - `t_practice_runs_without_url_or_code`: `main(["--listen", p, "--duration", "0.2"])` returns 0 and prints the dashboard URL; `main(["--no-dashboard", "--listen", p, "--duration", "0.2"])` exits with an argparse error naming `--url`.
  - `t_no_dashboard_switch_serves_nothing`: with `--no-dashboard` no line contains `dashboard:`.
- [ ] **Step 2: Run** `python3 tests/test_telemetry_sender.py`. Expected: the new tests fail on missing names.
- [ ] **Step 3: Implement.** `Sender.receive_once` calls `self.dash.offer(data)` after `self.up.put(data)` when a feed is set. In `main`: build the feed and server unless `--no-dashboard`; on `OSError` at bind print `dashboard off: port <N> is taken (<error>)` and go on; print `dashboard: <URL>` at start. The Host check accepts `127.0.0.1:<port>`, `localhost:<port>` and, in LAN mode, any host (the token guards it); token comparison with `hmac.compare_digest`. Update the module docstring's mode list with the three switches and the practice use.
- [ ] **Step 4: Run** `python3 tools/sync-sender-copies.py --check && python3 tests/test_telemetry_sender.py && python3 tools/lint.py`. Expected: pass.
- [ ] **Step 5: Falsify** the stride back-off, the Host check and the token check one at a time; each named test fails on its assertion.
- [ ] **Step 6: Commit** `feat(sender): the sender serves the driver's dashboard on localhost, on the LAN with a token, or not at all`.

### Task 4: Widgets and the page

**Files:**
- Create: `src/ui/telemetry-widgets.js` (content; Task 2 created it empty), `src/relay/sender-dashboard.html` (content)
- Modify: `src/relay/racecast-sender.py` (via `python3 tools/sync-sender-copies.py` only)
- Test: `tests/test_telemetry_sender.py`

**Interfaces:**
- Consumes: Task 1's snapshot keys, Task 3's `/data` and the `<!--WIDGETS-->` marker.
- Produces: `window.TelemetryWidgets` with `render(root: Element, snap: object, prefs: {speed: "kmh"|"mph", temp: "c"|"f", tyre: "both"|"avg"|"now", hidden: string[]}) -> void` and `WIDGETS` (the ids `rpm, speed, position, gear, pedals, tyres, fuel, laps, delta, trace`). Elements only through `document.createElement` / `textContent`, never `innerHTML` with data.

Page: dark background, large numbers, modelled on EzioDash. Two views, `Full` and `Simple`, switched by tabs and by a horizontal swipe (`touchstart`/`touchend`, 50 px). Full: rpm bar across the top that flashes while `shift`; left speed and position; centre gear and rpm between throttle and brake bars; right tyres 2×2; below fuel and lap times with a delta bar; bottom the 5 s trace on a `<canvas>`. Simple: big tyres, fuel in the middle, average lap and gear. Landscape is the main layout; under `(orientation: portrait)` the blocks stack in one column. Settings sheet: speed unit, temperature unit, the widget list with show/hide. A tap on the tyres cycles `both → avg → now`. Polls `/data` (keeping `?t=` from the page URL) every 100 ms with `fetch`, shows `waiting for GT7` while `ok` is false. No steering angle.

- [ ] **Step 1: Write the failing tests** (source checks, like `tests/test_console.py` does for desk JS; run the JS functions under `node` where a test already does so, else check the source):
  - `t_the_widgets_build_no_markup_from_data`: `telemetry-widgets.js` contains no `innerHTML`.
  - `t_the_page_has_no_steering_angle`: neither file contains `steer`.
  - `t_the_page_keeps_working_without_storage` (Review Focus 5): every `localStorage` access in the page is inside a `try` block (regex over the source: no `localStorage` outside `try {` … `}` spans).
  - `t_the_page_polls_ten_times_a_second`: page contains `100` as the poll interval passed to `setInterval` or `setTimeout` for `/data`.
  - `t_units_convert`: under `node`, `TelemetryWidgets.speed(27.78, "kmh") === "100"`, `speed(27.78, "mph") === "62"`, `temp(100, "f") === "212"`.
- [ ] **Step 2: Run** the tests; expected failures on the empty files.
- [ ] **Step 3: Implement** both files, then `python3 tools/sync-sender-copies.py`.
- [ ] **Step 4: Render and look** (skill `ui-visual-verification`): run the sender with `--listen <free port> --dashboard-port <free port>` and feed it synthetic packets from a short local script that encrypts `_plain()`-style packets with `gt7_crypto.encrypt` and sends them at 60 Hz; open the URL in the Playwright MCP at 1280×800 landscape and 390×844 portrait, both views, and once with `localStorage` blocked (`page.addInitScript` that makes `localStorage` throw). Read every screenshot back; fix and re-shoot until tyres, bars, numbers and the trace read correctly. Then `python3 .claude/hooks/record_ui_verified.py src/ui/telemetry-widgets.js src/relay/sender-dashboard.html`.
- [ ] **Step 5: Run** `python3 tests/test_telemetry_sender.py && python3 tools/lint.py`. Expected: pass.
- [ ] **Step 6: Commit** `feat(sender): the driver's dashboard page with full and simple views`.

### Task 5: Docs, invite page, wiki screenshot, slide

**Files:**
- Create: `tools/sender-dashboard-demo.py` (maintainer: the synthetic packet feeder from Task 4 step 4, kept for screenshots)
- Modify: `src/console/drive.html` (one sentence after registration), `src/docs/wiki/Driver-Telemetry.md` (a "Your own dashboard" section with the screenshot), `src/docs/slides/driver.html` (one slide), `src/relay/CLAUDE.md` (the sender paragraph: copies, sync tool, dashboard threads and routes), `src/docs/wiki/images/sender-dashboard.png` and `src/docs/slides/assets/img/sender-dashboard.png` (identical files)
- Test: `tests/test_telemetry_sender.py`, `tests/test_wiki.py`

- [ ] **Step 1: Write the failing test** `t_the_demo_feeder_sends_packets_the_sender_reads`: run `tools/sender-dashboard-demo.py --port <p> --seconds 0.5` against a `Sender(NullUploader(), listen=p)` → `stats["received"] > 0`.
- [ ] **Step 2: Implement** the demo tool (stdlib, `--port`, `--seconds`, a lap of synthetic driving with tyre, fuel and pedal changes).
- [ ] **Step 3: Write the docs.** Invite page sentence after the command block: "The sender also shows your own telemetry as a dashboard: open the address it prints at start." Wiki section: what it shows, the three switches, practice without a code, LAN token, units, and that nothing goes to the relay. Slide: the screenshot and the same three switches.
- [ ] **Step 4: Capture** `sender-dashboard.png` (Full view, landscape 1280×800) with the demo tool feeding the sender; write it to both image paths; read it back.
- [ ] **Step 5: Run** `python3 tests/test_telemetry_sender.py && python3 tests/test_wiki.py && python3 tools/lint.py`, then `python3 .claude/hooks/record_ui_verified.py src/console/drive.html`. Expected: pass.
- [ ] **Step 6: Commit** `docs(sender): the driver's dashboard in the wiki, the invite page and the driver slides`.

After the last task: `python3 tools/run-tests.py` and `python3 tools/build.py` (its verify step) on the final head, then code review and landing as the repo's CLAUDE.md describes.
