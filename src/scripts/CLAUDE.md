# CLAUDE.md: `src/scripts/` helpers

Loaded when working under `src/scripts/`.

## Static mode (`src/scripts/`): the simpler alternative
`loopstream.py` keeps one streamlink server alive for one public channel (YouTube or
Twitch); `start-streams.py` / `stop-streams.py` manage a set of them with PID/log files
under `runtime/static/`. This is the fallback for **public** channels only, no yt-dlp
bot-check, no unlisted streams; the real unlisted-stream flow is the relay. YouTube is
served via Streamlink's direct HLS path; Twitch is served via Streamlink's Twitch plugin
(low-latency, same flags as the relay: `STREAMLINK_TWITCH` is **duplicated from
`racecast-feeds.py` and pinned byte-identical by a `getsource` cross-check in
`tests/test_streams.py`** to prevent drift). Gated Twitch feeds use the same machine-level
`twitch-cookies.txt` as the relay. Each feed entry may be a YouTube channel ID (UC…) or
a full `youtube.com`/`twitch.tv` URL; invalid channels are rejected at load time by
`is_channel()` (SSRF guard). Invoke via `racecast streams start/stop`,
`start-streams.py`/`stop-streams.py` are logic modules, not the operator entrypoint.
`stop-streams.py` validates a PID actually belongs to a feed process before killing.

## Companion remote-access helpers (`src/scripts/`)
`companion_common.py` (tests `tests/test_companion.py`) contains the pure logic that binds
**Bitfocus Companion**'s admin/web-buttons server to this machine's Tailscale IP so a tablet
can open `http://<tailscale-ip>:<port>/tablet` over the tailnet, same plug-&-play model as
the relay's `--bind auto`, and likewise **not** the LAN. It auto-detects the Tailscale IP
(Tailscale detection/control lives in `src/scripts/tailscale.py`; its `detect_tailscale_ip` is duplicated in the standalone relay: keep those two in sync), and, only while Companion
is stopped and with a `.racecast-bak` backup, sets `bind_ip` in Companion's `config.json`
(`~/Library/Application Support/companion/config.json` on macOS; the GUI launcher reads
it as `--admin-address`). Windows + macOS automated (Windows: Companion.exe discovery +
`RACECAST_COMPANION_EXE` override in `.env`); native Linux: companion-pi **systemd
service**, controlled by `companion_linux.py`: `racecast companion start/stop` invoke
`systemctl` via a root bind helper that pins `--admin-address` to the Tailscale IP, or
`127.0.0.1` when the tailnet is down (never `0.0.0.0`, matching the relay's `--bind
auto` rule). This requires a one-time `racecast companion enable-control` (installs a
systemd `ExecStart` drop-in, the `/usr/local/sbin/racecast-companion-bind` root helper,
and a visudo-validated NOPASSWD sudoers rule); `install-apps` runs it automatically
after a Linux Companion install. Re-run `enable-control` after a structural
`sudo companion-update` that changes the node launch line. Other Linux setups
(WSL/Docker on the host, manual AppImage) keep the manual path. Tests:
`tests/test_companion_linux.py`. Invoke via `racecast companion start/stop`. **Important:**
binding only controls *where* Companion listens. Companion serves `/tablet` and the admin
GUI on one port + one shared socket API (its admin password is a casual deterrent, not a
boundary), so isolating the admin from directors is a **Tailscale-ACL** job (restrict who
reaches the port), not something these scripts can do. Editing `config.json` is
unsupported-but-stable; re-check after Companion upgrades.

## Profiles + config (`src/scripts/config.py`), the multi-profile model
Config comes from **two layers** and one resolver:
- **Machine `.env`** (gitignored, repo root or next to the binary; template
  `.env.example`) holds ONLY machine-local knobs, never league secrets:
  `RACECAST_OBS_WS_PASSWORD`, `RACECAST_COMPANION_EXE`, `RACECAST_UI_PORT`,
  `RACECAST_UI_PASSWORD` (reserved/unused), and `RACECAST_PROFILE` (default active
  profile when no `--profile` is given).
- **`profiles/<name>/profile.env`** is the **league**: un-prefixed keys `NAME`,
  `SHEET_ID` (Google Sheet driving schedule + HUD), `SHEET_PUSH_URL` (optional Apps
  Script webhook that lets the relay write to the Sheet: race-timer state + the
  panel's HUD/Schedule/POV controls), `INTRO_URL`, `OUTRO_URL`, `TRAILER_URL`, `LOGO`,
  `OBS_COLLECTION`, `CONSOLE_SECRET` (signs per-person console tokens; auto-provisioned
  on first relay start), and optionally `DISCORD_CLIENT_ID` / `DISCORD_CLIENT_SECRET`
  (per-league Discord OAuth app: when present, `/console/login` + `/console/oauth/callback`
  are activated; when absent, OAuth is off and signed links remain the only entry path).
  Optional `TIMING_HOST_ACCOUNT_ID` / `TIMING_HOST_API_TOKEN` enable the league's public
  timing host (#1161); `racecast timing-host deploy` writes `TIMING_HOST_URL` and
  `TIMING_HOST_PUBLISH_KEY`, for solo POV also `TELEMETRY_HOST_URL` of the public desk's Worker (`timing_host_deploy`, Cloudflare REST, no Wrangler). The CLI
  also injects `RACECAST_PROFILE_ENV_FILE` so the relay re-reads those keys live.
  Optional `LEAGUE_SERVICE_URL` (`http://` or `https://`, any other URL refused on save) and
  `LEAGUE_SERVICE_KEY` (a secret like `CONSOLE_SECRET`, never injected into children)
  name the league's own service (#1252). `league_service.py` is its stdlib client: typed
  parsers that drop what exceeds the contract's limits, `fetch_event`/`post_live`/
  `post_result`/`fetch_result` over `http_util` without redirects, with a 256 KiB answer
  cap and a 10 s deadline per request, the `live_state` allowlist, the `Client` sender thread (2 s tick, backoff to 30 s,
  values held 30 s) and `runtime/<profile>/league-event.json` (`racecast event league REF`,
  Control Center Profile view, cleared by `event stop` in `_stop_driver_invite`). In
  simulation `RACECAST_SIM_LEAGUE_SERVICE_URL`/`_KEY` replace both values. The relay
  reads both from `RACECAST_PROFILE_ENV_FILE` per send (`league_service.relay_settings`).
  Optional `LEAGUE_WIDGETS_TIMING` (`1` on, default off, #1256) puts the league widgets on
  the public timing page; the relay re-reads it when `profile.env` changes
  (`league_widgets.timing_switch`), and `racecast.league_timing_data` sets it for the
  Control Center.
  `league_widgets.py` (#1255) keeps the event's widget list in
  `profiles/<name>/league-widgets.json` (an unlisted widget stays, marked), injects placed
  widgets into the overlay pages and holds the relay's `Live` sender and on-air switch.
  `league_result.py` (#1254) is the result export: `Exporter` watches the race state on
  the dashboard tick (`finished` builds and queues the Result, a race that starts counting
  after a finish moves `league-event.json` to the next race or marks it `done`), keeps the
  Result in the race recording's `meta` `results` (`race_recording.stored_results`), sends
  on its own thread (a refusal, `league_service.FINAL_CODES`, is final with the service's
reason, a 3xx is final as racecast follows no redirect; 408, 429, 5xx and network failures retry 2 s doubling to 60 s), files every answer in
  `league-results.json` (both JSON files under `league_service.file_lock`, an O_EXCL lock
file) and a returned PNG (same scheme, host and port as the service,
  4 MB) under `league-graphics/`, once per URL (`graphic_src`). While an answer is
  `pending` or names no graphic the sender thread asks again (`refresh`) every
  `FOLLOW_UP_S` (5 s) for at most `FOLLOW_UP_MAX_S` (15 min); a failed follow-up keeps
  `state`, and another send, `set_race` or a cleared event ends it; a restart never
  resumes it. `racecast event result [send|refresh]` sends through
  the running relay for the current event, else from a recording
  (`league_result_send_data`). Spec: `src/docs/design/league-service.md` ("Result").
  `race_review.py` (#1440) writes the race review, one self-contained HTML page per race
  recording (`race_review_page.PAGE`): `race_recording.read_recording` reads the file
  read-only in one transaction, `encode_samples` delta-encodes the rows (per changed column:
  a literal, an int step, an exact thousandths difference or absent; `decode_samples` is the
  page's decoder in Python, tests compare them exactly), the payload goes in gzipped base64
  and the page unpacks it with `DecompressionStream`, loading nothing. The audit lines are
  the event's: from the last `new_event` before the recording up to the next one, without
  a mark only those between its first and last sample. Races split at the recording's
  `race_starts` meta (a race start or reset), an older recording at a pause over 2 min. Output
  `runtime/<profile>/reviews/race-review-<stamp>.html`, a copy into the folder kept in
  `runtime/<profile>/race-review.json` (never in a profile export; a missing folder is
  never created, only warned about). An event without a race recording (no car joined,
  telemetry off, solo) gets `race-review-<event start>-event.html` from `write_event`: the
  audit lines from the event's start (`event_start`: the last `new_event`, or the later `start` or
  takeover `joined` of `session.json` when that line is over 60 s older) and, on a solo POV profile, the driver's own laps per GT7 session
  (`report_telemetry.session_laps` over `_report_telemetry`'s block, up to the `stop` that
  `event stop` writes into `session.json`). `event stop` makes it before the teardown in
  every mode (skipped with `--no-report`), `racecast event review make|list|folder` and the Report and Profile
  views reach the rest.
  The shipped `profiles/example/` is a template, excluded from the usable-league list.
  One install hosts several leagues this way.

`src/scripts/config.py` is the resolver: it parses the machine `.env` + the selected
`profiles/<name>/profile.env`, picks the active profile (precedence: `--profile` >
`RACECAST_PROFILE` env > `runtime/active-profile` pointer file > the sole profile when
exactly one exists), and returns a `ResolvedConfig`. The CLI then **injects** the
active league's values into child processes as **prefixed** env vars
(`RACECAST_SHEET_ID`, `RACECAST_SHEET_PUSH_URL`, `RACECAST_INTRO_URL`,
`RACECAST_OUTRO_URL`, `RACECAST_TRAILER_URL`, `RACECAST_OBS_COLLECTION`: see `_profile_env_vars` /
`_apply_active_profile_env` in `src/racecast.py`), so the relay and the asset
downloaders read a flat environment and stay profile-agnostic. The injection is a
**replace, not a merge** (`_apply_profile_env`, #768): a key the new profile leaves empty
is dropped (or reset to the machine `.env` value) when an earlier profile injected it.
`RACECAST_PROFILE_ENV_KEYS` lists the injected keys and travels with the environment, so
a `racecast relay start` child of a long-running Control Center does not inherit the
previous league's `CONSOLE_SECRET`, Discord webhook or sheet webhook. `racecast profile
list|show|use|new|export|import [--from/--no-assets/--out/--force]` manages profiles;
global `--profile NAME` runs one command against a non-active profile. `racecast
profile export NAME` packages the entire `profiles/<name>/` tree (including
`SHEET_PUSH_URL` in `profile.env`) plus the optional runtime `graphics/`, `media/`, and `brands/`
into a single zip that can be imported on another machine with `racecast profile
import FILE`: this is the onboarding path for handing a league to a new producer.
This is distinct from `racecast backup …` (`backup_admin.py`), which is a
profile-internal named snapshot of the overlay CSS + graphics + media only and never
crosses machines.

A small bounded `load_dotenv()` is **duplicated** in the five self-contained scripts
that can run standalone: `src/relay/racecast-feeds.py`, `src/setup-assets.py`,
`src/relay/get-media.py`, `src/relay/get-graphics.py`, and `src/relay/get-brands.py`
(`get-brands.py` also duplicates `asset_key`): reading a `.env` only from
the script dir or the project root (marker: `.git`/`.env.example`), never an unrelated
parent; real environment variables take precedence. These deliberately do NOT import
`config.py` (the relay stays dependency-light), but the canonical loader for everything
else is `src/scripts/config.py`. Keep the five `load_dotenv` copies in sync if you
touch one. A sixth copy of the line parser is `timing_host._parse_env`, which the relay uses to
re-read the league's `profile.env` for the timing host keys; it follows
`config.parse_env_text` and `tests/test_timing_host.py`
(`t_profile_env_parser_matches_the_cli`) pins the two to the same result.

## Unified `racecast` CLI (`src/racecast.py`)
`src/racecast.py` is the single shipped entrypoint for operators. It resolves the
active profile (via `src/scripts/config.py`) and injects its league values into the
environment before dispatching to:
- **`src/scripts/services.py`**, daemon helper for the relay and static-streams: spawns
  subprocesses, writes PID + log files under `runtime/`, and provides start/stop/restart/
  status/logs for both. `racecast relay run` is the foreground/debug mode (no daemon).
- **Companion adapter** (over `src/scripts/companion_common.py`): `racecast companion
  start/stop/restart/status/logs` wraps the Companion bind logic (Windows + macOS
  automated; native Linux companion-pi systemd service controlled; other Linux setups
  (WSL, Docker, manual AppImage) are manual).
- **`src/scripts/obs_ws.py`**: minimal obs-websocket v5 client (stdlib only). After
  `relay stop`/`streams stop` kill the feeds, `_release_obs_feeds()` re-applies the
  feed media inputs' own settings via `SetInputSettings`, the one request that makes
  OBS rebuild the ffmpeg source and close its socket (media STOP/RESTART actions are
  ignored for inactive sources). Without it OBS pins the feed ports in FIN_WAIT_1
  until it restarts and preflight warns "port in use". Must run AFTER the kill (a
  rebuild against a live relay would just reconnect). Password auto-discovered from
  OBS's obs-websocket config.json (`RACECAST_OBS_WS_PASSWORD` in `.env` overrides). Fully
  best-effort: any failure prints one notice and the stop continues.
  It also exposes a scene-collection check/switch (`GetSceneCollectionList` / `SetCurrentSceneCollection`): `racecast obs collection [set]`, a warning during `racecast event start`, a line in `racecast event status`, and the Control Center's OBS row. `racecast event start` auto-switches OBS to the active profile's collection by default (`RACECAST_OBS_COLLECTION_SWITCH=0` restores the old warn-only behaviour), safe because `set_scene_collection` reads the stream and record status first and never switches under a live output; `event takeover` inherits it. The switch runs before the page-refresh hook (it rebuilds every source). The manual `racecast obs collection set` and the Control Center OBS-row button remain the explicit fallback. `racecast event start` also parks OBS on the **Standby** scene after the collection check and the forced page-refresh (Director Guide: start on Standby, then Start Streaming), default-on (`RACECAST_OBS_STANDBY_ON_START=0` opts out); it is best-effort and **never cuts a live program**, the switch is skipped when OBS output is already active (`obs_ws.switch_to_scene_if_idle`), which also makes a mid-event `event takeover` onto a streaming OBS a no-op. The canonical product name is `EXPECTED_SCENE_COLLECTION` (`GT Racing Endurance`), which mirrors the `name` field of `src/obs/GT_Racing_Endurance.json`; a localized per-league collection defaults to `GT Racing Endurance — <league>` (`PRODUCT_COLLECTION_PREFIX` + the profile name, unless the profile sets `OBS_COLLECTION`), so several leagues keep separate collections in one OBS. `racecast obs collection set` switches to the active profile's expected name.

## Self-update (`update.py`, `update_services.py`, #1725)

`racecast update` replaces the files and every running part of this install. Order: refuse
(`live_reason`: OBS streams or records, or cannot be read while it runs; static streams; a
relay whose place cannot be restored), download, verify, test-run the new binary, stop the
simulcast service and the relay, swap by renaming (`Swap`), start the relay from the **new**
binary with its stint or qualifying mode. A failure undoes the swap and starts the old version.

- After the swap the old process must import nothing new: a frozen build reads lazy imports
  from the swapped exe. `update_services` therefore imports everything up front, and whatever
  starts afterwards runs in the new binary.
- The Control Center goes last, through the new binary's hidden `_update-finish`: the update
  may be a job of that Control Center, and its output must reach the page first. The same step
  deletes the `*-old` files once nobody runs from them. Its log is `runtime/logs/update.log`.
- `RACECAST_UPDATE_SWAPPING` keeps `cleanup_old_binary` of the children away from the old files
  while the way back is open.
- A target version from before these verbs is installed too; the Control Center then has to be
  reopened by hand.

## Solo simulcast (`simulcast.py`, #1636)
A solo profile whose Channel tab names YouTube and Twitch (`stream_target.stream_mode`)
streams through a separate daemon: OBS publishes to `ffmpeg -listen` on
`rtmp://127.0.0.1:53005/live`, the daemon remuxes to MPEG-TS and feeds one `ffmpeg -c
copy` pusher per platform, each with its own backoff restart. Keys arrive only over the
loopback control port (53006, token in `runtime/simulcast.json`, mode 0600) and stay in
memory; pusher stderr goes through `redact` before any log or status. `relay start`
starts it (`_ensure_simulcast_for_profile`), so on Windows it is not a child of the relay
and survives `taskkill /T`; Start Part starts it only when it is missing. `event stop`
stops it unless OBS still streams through it (`simulcast stop --force` overrides). A
watchdog restarts a pusher whose platform takes no bytes (`STALL_S`). The daemon records
its mode, and a live start replaces a simulation daemon. In simulation a pusher targets
`RACECAST_SIM_RTMP` or refuses. Spec:
`docs/superpowers/specs/2026-12-21-solo-simulcast-design.md`.

**Twitch title sync (`twitch_title.py`).** With `TWITCH_TITLE_SYNC=1` Start Part reads the
YouTube channel's public streams list (live first, else the next planned) and sets that
title through `audience_twitch_connection.Service.set_title` before OBS sends; a thread
follows a changed live title every 60 s while the daemon reports `publishing`. A failure is
a note in the `/parts/start` answer (`twitch_title`), never a failed start. The device
approval asks for `channel:manage:broadcast` only while the switch is on; an older approval
keeps serving the widgets. The call is refused when the connected channel is not the
Channel tab's Twitch channel or not the approving account. Off in simulation.

## Simulation mode (`simulation.py`, #1228)
`RACECAST_SIMULATION=1` or the global `racecast --simulation` (consumed in `_bootstrap` by
`_apply_simulation_flag`, which also copies `RACECAST_SIMULATION`/`RACECAST_SIM_*` from the
machine `.env`) is a rehearsal of the shipped product against simulated parties; the
event-sim tool (#1227) builds on it. `simulation.py` is stdlib-only because the relay and
the `get-*` scripts import it. It fails closed: an unset or non-loopback endpoint is off,
never the real one.
- Endpoints: `RACECAST_SIM_SHEET_URL` (required) replaces the origin
  `https://docs.google.com/spreadsheets/d/<id>` of every fetched Sheet URL
  (`sheet_base`/`sheet_csv_url`; `tests/test_simulation.py` fails on a Sheet URL built
  anywhere else); `RACECAST_SIM_STREAM_BIN` (required) holds the
  `yt-dlp`/`streamlink` stand-ins (`stand_in_present`: `.exe` on Windows). Every argv starts
  them as `simulation.tool(name)`, their absolute path in simulation, because Windows'
  CreateProcess searches the program's own folder and the working directory before `PATH`
  (`tests/test_simulation.py` fails on a bare `["yt-dlp"` or `["streamlink"` under `src/`);
  the directory is also put first on `PATH`; `RACECAST_SIM_OBS_WS` (`ws://127.0.0.1:<port>`,
  read in `obs_ws._connect`, no password; unset = OBS off, `wait_until_ready` returns at
  once; `RACECAST_SIM_OBS_WS_PASSWORD` is its password when it requires one);
  `RACECAST_SIM_RTMP` (`rtmp://127.0.0.1:<port>/<app>`, read in
  `obs_ws.stream_service_payload`) makes a Part's stream target that loopback sink instead
  of the platform, for a real OBS in a simulation; a value off loopback raises instead of
  falling back; `RACECAST_SIM_SHEET_PUSH_URL` and `RACECAST_SIM_DISCORD_WEBHOOK_URL` replace the
  league values in `config.resolve_config` (`config_overrides`), which also blanks Discord
  OAuth/voice and the Cloudflare account; `RACECAST_SIM_TIMING_HOST_URL` (loopback http) and
  `_KEY` replace `TIMING_HOST_URL`/`TIMING_HOST_PUBLISH_KEY` (`timing_host`, read by the relay's
  `_timing_host_settings`), off when either is unset, and the only host `timing_host.publish_url`
  reaches over `ws://` instead of `wss://`; `RACECAST_SIM_LEAGUE_SERVICE_URL` (loopback http)
  and `_KEY` replace `LEAGUE_SERVICE_URL`/`_KEY`, off when unset; `RACECAST_SIM_BROADCAST_CHAT_URL`
  (loopback http, `youtube_origin`) replaces `https://www.youtube.com` for the relay's broadcast
  chat reader, off when unset, and a `sim://` Channel row reaches the yt-dlp stand-in as it is;
  `env_overrides` does the same for the env vars
  (`_apply_profile_env`, `_bootstrap`, the relay's `simulation_startup`), so a value from
  the shell or the machine `.env` cannot leak through.
  `RACECAST_SIM_RELAY_PORT` (required, a port) moves the relay control port:
  `simulation.relay_port` feeds `racecast._relay_port()`, the only reader of
  `RELAY_PORT` (`tests/test_simulation_cli.py` counts the uses), the relay's
  `--http-port` default (`control_port`), preflight and the Control Center's Kill relay.
  An unset or invalid value is a `problems()` entry and `relay_port` raises
  `simulation.PortError` (a `ValueError`; `racecast.main` prints it), never 8088.
  `RACECAST_SIM_FEED_PORTS` (required, three different ports `A,B,POV`; none of 8088, 53001-53003,
  the Control Center's port, the simulated control port, preflight's service ports 4455 and
  8000 or a port of another `RACECAST_SIM_*` endpoint) moves the feed ports. The relay reads
  it itself (`feed_ports` beside `control_port`) when `--ports`/`--pov-port` are not given,
  so every way of starting it agrees, and in simulation it refuses an explicit 53001-53003,
  8088, Control Center port or simulated control port. `--ports` takes exactly two numbers
  (anything else is a start error), and an empty `--ports` means the defaults. Unset,
  `feed_ports` raises like `relay_port`: two relays would share the product feed ports (on
  Windows `SO_REUSEADDR` lets both bind). `racecast._feed_ports()`
  feeds the busy-port warning, preflight's `relay_ports`, the stop-time
  `release_feed_inputs` and `freeport`'s default ports. A simulated start reports no
  `feed_pids`, since it cannot prove who holds a feed port: a heal kills the control
  port's holder only. `streams start` refuses in simulation (it serves on 53001/53002).
  The OBS collection still names 53001-53003: whoever sets the variable points OBS's feed
  inputs at the new ports (the event simulation rewrites its simulated collection).
  In simulation `_invite_hosts` answers the loopback address without asking Tailscale, so
  the Control Center's Driver invite and Public timing rows show the links the simulated
  relay serves (`http://127.0.0.1:<port>/console/...`).
- Skips print `<what>: skipped (simulation).` at the leaves, so CLI and Control Center
  jobs report alike: `_event_launch`, `app launch|quit`, `_tailscale_connect`,
  `tailscale down`, `_tailscale_ip`/`_tailscale_magicdns` (None), `companion_start/stop`,
  `funnel_cmd`, Discord join/leave and auto-join/leave, the update check, `racecast cookies`
  (the machine-wide `runtime/yt-cookies.txt`), and the relay's
  host integrations: the A/V sync watcher on the OBS log, the keep-awake block
  (`systemd-inhibit`, `caffeinate`, `SetThreadExecutionState`) and the cookie refresh from
  the browser; the log viewer lists no OBS or Companion log. `_gui_spawn`
  refuses outright. `_obs_up` replaces the OBS process check with the simulated
  WebSocket, and `_event_sections` lists OBS/Discord/Tailscale/Companion as INFO. A
  takeover in simulation accepts only a loopback host, never `--funnel`; it and `chat pull`,
  `health pull` and `console pull-versions` (`_remote_relay_port`) refuse a `--port` that
  `simulation.control_port_problem` names (8088, 53001-53003, service and endpoint ports).
- `_simulation_gate` refuses a missing endpoint and a profile other than `demo` or one
  with `SIMULATION=1` in its `profile.env`. Only a `--force` before the command
  (`racecast --simulation --force <group> ...`, consumed by `_apply_simulation_flag`)
  passes it. `_grant_simulation_force` writes `runtime/simulation-force/<nonce>.json`
  (profile + holders, each a pid with its process start time where the OS gives one) and
  sets `RACECAST_SIM_FORCE=<profile>:<nonce>`; a child passes only while that record
  matches and a holder is alive (`_simulation_forced_profile`), so a stale export or a
  reused pid does not. The granting run drops itself at exit (`atexit`), `relay start`
  adds the relay it spawned (`_hold_simulation_force`) so the relay's own `event stop`
  still passes, and every check prunes records without a live holder. Every
  read-modify-write runs under `_force_lock` (an `O_CREAT|O_EXCL` lock file, broken after
  `FORCE_LOCK_STALE_S`), `os.replace` retries a Windows sharing violation, and the gate
  ignores prune failures but refuses the pass when the record cannot be read. A grant that
  cannot take the lock is a gate refusal; `relay start` checks the record before it spawns
  (`_force_pass_problem`) and a hold that still fails after the spawn is a warning. The machine `.env` never supplies it. A subcommand's own `--force`
  keeps its old meaning. `profile`, `help`
  and `--version` are exempt.
- Driver Radio and AI: `env_overrides` blanks `RACECAST_GCLOUD_TTS_KEY`/`STT_KEY` and
  `RACECAST_TS_API_KEY`, `_radio_tts_key` never falls back to the `.env` file,
  `ai_agents.Adapter.probe` reports `simulation` and `invocation` raises, and
  `driver_radio_models.download` refuses. `ai_agents.execution_env` keeps
  `RACECAST_SIMULATION`, and `driver_radio_process.run_process` and
  `driver_radio_voice_process.Owned` start Python workers through `guard_python_argv`; the
  frozen `_radio-*` entrypoints install the guard before they dispatch.
- `relay_process.py` (#1632) says which process is this install's relay. The relay writes
  `runtime/relay.bound.<port>.json` once it holds the control port (PID, the frozen onefile
  launcher's PID, their start markers, runtime dir, mode). `racecast._relay_pid()` is the
  only reader of the relay's PID outside the start itself: `relay.pid`, unless the recorded
  relay is another process; the record also beats the profile and mode stamps. In a frozen
  install `relay.pid` names the launcher while its child listens, so never compare the PID
  file with a port holder directly. A relay without its PID file shows as untracked, and
  `relay start` tracks it again when it runs the active profile. A kernel lock on
  `runtime/relay.start.lock` lets one start run at a time (`_relay_start_turn`): a second
  `relay start` or `event start` waits, and starts nothing when the first one was stopped or
  failed; with `--stint` (a takeover) it stops the relay still coming up and starts its own.
  `relay restart` and `freeport` on a relay port refuse. `relay stop` never takes the lock,
  since it aborts a start: a start whose PID file is gone never respawns. The Control Center
  refuses a relay start, restart or kill while another relay action runs
  (`ui_jobs.RELAY_OPS`).
- `runtime/relay.mode` (`simulation`|`live`) sits next to `relay.profile`; both modes share
  `relay.pid` and the stamps. `relay_start_plan` answers `starting` (wait, never heal) for
  our own active-profile relay that still answers the boot reply (#1266, `src/relay/CLAUDE.md`
  "Start order"), and `refuse` (no kill, no reuse) while
  the PID file names a live relay process of the other mode, on any control port (a
  simulation relay may run on `RACECAST_SIM_RELAY_PORT`), so neither start overwrites the
  other's PID file and stamps. `runtime/relay.started` holds the relay's
  `simulation.process_started` marker (also on Windows, from `GetProcessTimes`), written
  after a verified start and dropped with the stamps; `services.relay_identity` compares it
  first and falls back to the command line, so a recycled PID is "other" (the start heals,
  `relay stop` never signals it) and a failed probe is "unknown" (it still blocks a start
  across modes, but `relay stop` does not signal it). When the check rejects a live PID,
  `relay stop` asks the control port: the same PID there is the relay and is stopped; another
  holder is named and the stop exits 1 without touching the stamps; no holder removes the
  stale PID file and says the relay is not running. On macOS the marker is `ps -o lstart=`
  run with `LC_ALL=C`, `LANG=C` and `TZ=UTC`, so the locale never changes it. A
  simulation start also refuses an unstamped port holder and never kills it; a stale stamp
  with a dead relay heals as before, and a heal in simulation kills the control port's holder
  only, never a feed port's (`_relay_start_signals` reports no `feed_pids` there). `event start` runs the same plan before it launches
  anything; `_refuse_live_relay_in_simulation` stops a simulated `relay stop`/`event stop`
  before it touches a live relay. In simulation `freeport` and the Control Center's Kill
  relay (`_simulated_freeport`) only stop this install's own simulation relay through its
  PID file and never kill a port holder they cannot prove is theirs. `relay_status_data`
  carries `mode`.
- `install_network_guard` patches `socket` in the process (connect, connect_ex, sendto,
  sendmsg, getaddrinfo, gethostbyname, gethostbyname_ex, gethostbyaddr) to refuse anything
  that is not loopback (`OutboundRefused`, an `OSError`). It also makes urllib ignore
  proxies (`getproxies` answers none, the global opener has an empty `ProxyHandler`), since a
  loopback proxy would carry a request past the socket check; `update` builds its opener
  per download for the same reason.
  It runs in `_bootstrap` and the relay's `main`, and `_script_invocation` starts every
  subprocess script through `guarded_argv` so the one-shots run behind it too. It covers
  Python only: ffmpeg and the stream stand-ins are outside it. The one documented local
  exception is read-only `tailscale status`/`tailscale ip` probes (relay funnel watch and
  bind detection, Control Center status rows); `--bind auto` still binds 127.0.0.1 only. Real parties on loopback (OBS 4455, Companion, the
  Discord client) are kept out by the skips above, `obs_ws._connect` and the relay's
  `_companion_off`, not by the guard.

## GT7 telemetry modules (solo POV, epic #785)
`gt7_track_definitions` stores validated machine-wide world-anchor overrides separately
from supplied definitions. Derived analysis joins the current snapshot without changing
raw lap indexes; reports and exports freeze its fingerprint/version. Larger-sector
composition uses eligible, pairwise context-compatible sources; mini-sector sums remain
diagnostics. HTTP edits use recording/profile identity and revision guards.

`gt7_shifts` independently calculates normalized power-equality references and brackets
original upshift phases. Fixed-source explicit updates use bounded HTTP and atomically
replace machine-local caches; analysis never requests the network. Recorded ratios,
external curves, manual event tables and stint economy targets remain distinct.
Context/templates retain manual provenance, while reports/exports freeze the values used.
CLI: `telemetry shifts <name> --lap N [--session N]` and `telemetry shift-update CAR_ID`.
These stdlib modules back the telemetry recording and analysis; the mechanisms live next to
their callers, so read those sections first:
- `gt7_recording` (recorder, reader, CSV export), `gt7_data` (car and track reference
  files, `update`, `data_version`, `fingerprint`) and `gt7_tracks` (`TrackDB`: track
  recognition, racing-line projection, learned tracks): `src/relay/CLAUDE.md`, paragraphs
  "Telemetry recording" and "GT7 data and track recognition".
- `gt7_laps` (cached lap index per recording, sectors, theoretical best):
  `src/ui/CLAUDE.md`, the Telemetry view.
- `report_telemetry` builds the report's Telemetry section from the lap indexes of the
  recordings in the report window (`_report_telemetry` in `src/racecast.py`). It also
  reads the recording the relay is still writing, because `event stop` builds the report
  before the teardown.

CLI groups: `racecast telemetry record|list|export|delete|index` and `racecast gt7-data
update|status`. Spec: `docs/superpowers/specs/2026-10-07-gt7-telemetry-recording-design.md`.

## Console text encoding (full background, moved from the root CLAUDE.md)
- **Console text encoding: the test matrix is not enough, the producer host is German
  Windows.** Python picks the *locale* codepage for text I/O, which is `cp1252` there
  (and plain ASCII under `LANG=C` on Linux). Two failure modes, both of which have cost
  a live debugging session, twice within two days:
  - **Encoding ours.** One non-ASCII character in an argparse `help=` string kills
    `--help` with `UnicodeEncodeError` *before the program does anything*: argparse
    assembles the whole text first. Keep help strings ASCII (`->`, not `→`); a guard test
    enforces it.
  - **Decoding a child's.** A text-mode `subprocess` call without `errors=` dies on the
    first byte cp1252 cannot decode, and because subprocess reads pipes in a THREAD the
    exception never reaches the caller's `except`: you get a traceback and silently lose
    the output. Every text-mode call under `src/` must pass `errors="replace"`.

  The net under both is `logsetup.harden_stdio()` (issue #24's `_force_utf8_io`, moved
  out of `racecast.py` so the relay and the scripts can reach it: living there is why
  only the CLI was protected). It reconfigures stdout/stderr to `utf-8`/`replace`. UTF-8
  rather than the console's own encoding because a Control Center job's stdout is a PIPE
  whose bytes are rendered in a UTF-8 web UI, and sets `PYTHONIOENCODING` so **every
  child inherits the leniency whatever spawn site created it**. That one env var is what
  covers all 17 entrypoints and the 124 `LOG`/`print` lines carrying non-ASCII without
  editing any of them. Call it first in any new entrypoint's `main()`.

  Three guard tests live in `tests/test_logs.py` and scan the whole of `src/`. An earlier
  version covered only `racecast-feeds.py` and only `subprocess.run`; five call sites in
  three other files slipped through and one bit again the next day. **Do not narrow
  their scope.**

## CLI behaviour `--help` does not tell you (full text)
```bash
# Non-obvious bits that `--help` does NOT tell you:
# - cookies: Firefox is the recommended browser. Windows Chrome/Edge exports are blocked
#   by app-bound encryption. `cookies twitch <browser>` is only needed for gated
#   (sub/follower-only) Twitch feeds.
# - install-tools: deno has no apt package, so it is a pinned, SHA-256-verified
#   GitHub-release download into runtime/bin (racecast adds that to PATH); brew is
#   bootstrapped on macOS; Linux apt runs via sudo. Windows: a winget/UniGetUI upgrade
#   can drop a portable tool's WinGet\Links alias; _ensure_tool_path then APPENDS the
#   tool's %LOCALAPPDATA%\Microsoft\WinGet\Packages dir (install_tools.winget_tool_dirs).
# - obs-browser: Linux/aarch64 only: no distro/PPA ships obs-browser there and the relay
#   HUD/timer need a Browser Source. Pins CEF per OBS version (obs_browser_linux.py).
#   On no-GPU/VM hosts also disable OBS Browser Source Hardware Acceleration.
# - freeport: refuses a running relay/streams (it would cut a live feed) unless --force.
#   Per-process kill (NOT the session-group kill of #133's stop path); port→PID lookup is
#   cross-platform in src/scripts/ports.py.
# - console: the per-league CONSOLE_SECRET is auto-provisioned on first relay start
#   (zero-config): there is no enable/disable command.
# - event takeover --funnel: authenticated with the shared league CONSOLE_SECRET (step-up
#   X-Console-Secret header); /console/takeover/status is REDACTED: feed stream URLs
#   never leave the tailnet.
# - --profile NAME runs ONE command against a non-active profile.
```

## Optional AI telemetry inputs (epic #816)

`ai_package` prepares immutable inputs for one completed GT7 session. It freezes
selected effective context, source/index/calculation identities and selected
track/shift references; profile-local reference suggestions are never implicit
selections. Racecast computes facts and comparison deltas before the agent runs.
Templates distinguish evidence from interpretation and avoid strategy advice.
Packages require good complete trace timing and have provider-specific size limits.
The manifest shows all included context/notes and cloud transmission before start.
Detailed contracts and evidence: `src/docs/design/ai-analysis-packages.md`.


`ai_control` shares explicit preview/fingerprint confirmation between `telemetry
analyze` and same-origin `/api/ai/*` callbacks. `ai_jobs` owns a machine-wide OS
lease, freezes the profile destination, and runs one isolated provider invocation.
Windows uses a suspended process assigned to a kill-on-close Job Object before
execution; POSIX uses an owned process group. Both clean descendants on normal
exit, timeout and cancellation; on POSIX `interrupt_on_termination` turns a SIGTERM or
SIGHUP of `racecast ui` or `telemetry analyze --start` into that same cleanup. Provider
probes run with the same allowlisted environment as the analysis. Output is bounded and remains incomplete until a
report validator accepts it. Run artifacts retain input, diagnostics and the same
restricted manual invocation for deliberate retry. Settings preferences use a
locked reload/update so concurrent agent edits are preserved.
Details: `src/docs/design/ai-analysis-jobs.md`.


`ai_reports` validates the strict result schema, existing selected lap/location
references and exact supplied facts. It attaches safe telemetry targets, distinct
exercise priorities and source provenance; interpretation truth is unproven.
Normal reports require a valid frozen output plus unchanged input/prompt hashes.
Profile-owned history derives stale/interrupted status without rewriting artifacts.
Relevant staleness rebuilds the same selection, ignoring unrelated context-revision
increments. HTML escapes all provider text and Markdown escapes active link/image
syntax and writes bare URLs and e-mail addresses as code spans. HTTP exports use the current loopback origin; report links validate the
profile and recording identity before opening the existing lap comparison.
Recording deletion shares machine admission with jobs and removes owned artifacts
and every run that copied the recording as a reference;
references are revalidated under that lease before a new run can begin. Machine
agent settings survive deletion. See `src/docs/design/ai-analysis-reports.md`.

Audience definitions/manual values/explicit baselines live in the profile's
`audience.json`, outside `overlay/`. `audience_widgets` validates bounded stable
identities and finite ranges, merges edits under a per-path lock and atomically
replaces the file. Profile bundles include it; Look restore deliberately does not.

## Asset display metadata (#936)

`asset_metadata` parses optional header-based Alias/Internal fields separately
from URLs and canonical column-A names. Headerless media retains its legacy
any-column label search. Internal header recognition keeps the legacy first-
column fallback even for unrecognized header captions. Each downloader owns
its kind's entries in its local manifest; atomic unique temporary writes retain
unknown and other-kind fields. Failed Sheet reads never clear metadata.
No alias may become a filename, URL, source, action or executable expression.
The manifest and audience writers replace through `atomic_replace.replace`: on
Windows `os.replace` fails with WinError 5 while the relay has the target open.
`atomic_replace.retry_windows_file_operation` (moved from `gt7_context`, #877) retries
only WinError 5/32/33 on Windows, with a 2 s deadline; one helper for every writer.


## Audience provider connections

`audience_youtube.py` parses concrete output targets and calls only fixed official
YouTube Data API endpoints through `http_util` with redirects disabled. API keys
are headers, never URLs. Public subscriber totals always carry three-significant-
figure approximate precision and cannot support exact net goals.

`audience_youtube_connection.Service` is relay-owned. Construction is offline;
main starts its one worker only after the mandatory control-server bind succeeds.
Pending verification remains RAM-only until explicit activation. Separate setup
and active generations fence cancellation, replacement and disconnect. Fetches
run outside state locks. Snapshot readers never fetch. Used video metrics poll
at 30 seconds, channel subscribers at 60 seconds, with quota/rate/error backoff.
Observation age includes response parsing, state/cache lock waits and local RPC
transit. Repeated failures cannot extend the shared 120-second hold deadline.

The Service has two modes (`mode` in `audience-youtube.json`; a missing mode is
`"video"`, the fixed target). `"follow"` stores a Sheet Channel tab row and the
channel ID verify pinned it to, never a video ID. The relay passes six hooks
(`audience_follow_hooks` in `racecast-feeds.py`; contract in the `Service`
docstring): the Channel tab's YouTube rows, `channels_loaded()` (optional, False
until `ChannelSource` read the tab once from the Sheet or its
`channel.cache.txt`, so a fresh relay's `[]` is not "row removed": the pinned
row is still followed, verify answers "still loading" and
`status()["channelsLoaded"]` tells the dialog), `channels_error()` (optional,
the last read error while unloaded, `status()["channelsError"]`, shown in the
dialog instead of an endless loading note; unloaded retries run every 5 s for
30 s, then every 30 s), `channels_stale()` (optional, the Sheet read error while
the cached tab stands in, `status()["channelsStale"]`; a failed read logs one
WARNING until a read succeeds), a quota-free live-ID lookup
(`LiveVideoTracker`, shared with the broadcast chat, `None` on a failed lookup vs.
`[]` for not live) and a yt-dlp channel-ID resolver for `/c/` URLs. Without the
first three `status()["channels"]` is `None` and follow verify fails with "Follow
mode needs the Sheet Channel tab". The follow cycle runs every 30 s; a
`videos.list` runs only when the live-ID set changes (`follow_memo` remembers the
last decided set and its outcome; `follow_dead` keeps IDs the video poll saw end
while yt-dlp still lists them; a video that ends re-runs the cycle at once). It picks the newest live video of the pinned
channel ID by `actualStartTime`, and a changed video invalidates likes/viewers at
once. `status()["follow"]["state"]` is
`unknown|live|not-live|lookup-failed|channel-changed|no-channel-tab`; the Control
Center dialog renders it. Tests: `tests/test_audience_youtube_connection.py`,
`tests/test_audience_follow_live.py`, `tools/e2e-youtube-audience.py` (Playwright).

`audience_connections.ConnectionFiles` pairs public profile-root targets with
private runtime-profile credentials using a connection identity. Atomic private
writes use mode 0600; failed public commits roll back the private file. A mismatch
requires reconnection on restart. Disconnect invalidates RAM before storage work
and reports partial cleanup, including the restart risk if both writes fail.
Look snapshots do not own this state. Profile bundles carry public targets only.

`audience_admin.UserError` marks fixed operator-safe setup messages that the relay
admin route passes through verbatim; other ValueErrors keep a generic rejection.
`audience_admin` requires the actual loopback peer, exact server Host port,
matching Origin/Referer and acceptable Fetch Metadata. Provider administration is
outside Console/Funnel routing. `audience_proxy.Client` checks the relay protocol
and owned profile slug before credential POSTs. The UI preflight also checks the
local PID/profile stamp. Automatic net baseline capture reads only a cached raw
Sample, rechecks profile after RPC, and checks source under the definition lock.


`audience_twitch_connection.Service` owns a separate bounded worker using the
shared cache and provider admin/proxy. `audience_twitch_device.Attempt` keeps
public approval and private device codes separate and requires explicit
activation after account/target validation. `audience_twitch_refresh.Rotation`
serializes one-use exchanges; `audience_twitch_storage.CredentialFiles` atomically
writes a connection-bound refreshing phase (keeping the pair) before exchange.
Recovery is automatic wherever Twitch allows it (#954): a 401 on a metric or
validation triggers a refresh and one retry of the call; every exchange failure
except a definitive refresh rejection (`auth`: 400/401/403) retries the SAME
refresh token with bounded backoff; a restart mid-refresh resumes the staged
pair; a rejected fresh token rotates again with its unspent refresh token.
Reconnect remains only for a rejected refresh token, an identity change or a
staged file without a pair, and its text names the Control Center buttons
(`tw.reauthorize`). Failed persistence retries the new RAM pair without
repeating exchange. Ready tokens rotate proactively before expiry without
blanking cached samples. Validation is startup/hourly even when unused;
scheduling and backoff use monotonic time, token expiry is the earlier of the
monotonic and wall-clock deadline (monotonic stops in macOS/Linux sleep). The
device-code poll retries ambiguous exchange failures until the code expires.
YouTube re-checks a rejected API key every 15 minutes. Viewers need
valid authorization; subscriptions additionally require the granted scope and
selected broadcaster ownership. Count subscriptions.total, never page length or
points. Source identities contain canonical channel ID/metric only. Provider
proxy replies verify protocol, profile and provider before use. Details and
fixture coverage: `src/docs/design/twitch-audience-metrics.md`.
