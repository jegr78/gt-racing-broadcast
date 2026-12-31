# Configuration

> Technical reference. The setup steps are in [Set up the broadcast PC](Set-up-the-broadcast-PC).

Config splits in two and is **never** hardcoded or committed:

- **League config**, the **Google Sheet ID** (schedule + HUD data), the optional
  **sheet-write webhook URL**, and the league's intro/outro/logo. This lives **per league**
  in `profiles/<name>/profile.env`, not in `.env`. One machine can hold several leagues.
- **Machine config**, a handful of optional, machine-only switches (OBS-WebSocket
  password, Control Center port, the Windows Companion path). This lives in a gitignored
  `.env` at the repo (or package) root.

Then `setup-assets.py` localizes the OBS collection for this machine using the **active**
profile's values.

## League profiles (`profiles/<name>/profile.env`)

Each league is a folder under `profiles/` with a `profile.env`. `profiles/example/` is the
template: copy it (or use `racecast profile new`) and fill in your values. For the wider
profile model (machine vs. league config, the active-profile rules, adding a second league),
see [League profiles](Profiles); for per-league overlay styling see [HUD overlays](HUD-Overlays).

```bash
racecast profile new myleague --from example   # copies profiles/example/ -> profiles/myleague/
racecast profile use myleague                  # make it the active league
racecast profile list                          # which leagues exist (* = active)
racecast profile show                          # the active league's resolved config
```

`profiles/<name>/profile.env` uses **un-prefixed** keys (the file *is* the league: real
environment variables and the machine `.env` do **not** override these):

```ini
# profiles/myleague/profile.env  (gitignored values you fill in)
NAME=My League
SHEET_ID=your_google_sheet_id_here
SHEET_PUSH_URL=https://script.google.com/macros/s/…/exec?key=your_secret
INTRO_URL=
OUTRO_URL=
TRAILER_URL=
LOGO=
OBS_COLLECTION=
# profile type, written by `racecast profile new` (blank | solo, commentary | pov)
KIND=
TEMPLATE=
# written by the first relay start, never by hand
CONSOLE_SECRET=
# optional: default event title
EVENT_TITLE=
# optional Discord integration
DISCORD_CLIENT_ID=
DISCORD_CLIENT_SECRET=
DISCORD_WEBHOOK_URL=
DISCORD_VOICE_URL=
# optional: crew graphic takes (off | direct | request)
GRAPHICS_TAKE=
# optional: the league's own management service
LEAGUE_SERVICE_URL=
LEAGUE_SERVICE_KEY=
LEAGUE_WIDGETS_TIMING=
# optional: public live timing through a Cloudflare Worker
TIMING_HOST_ACCOUNT_ID=
TIMING_HOST_API_TOKEN=
TIMING_HOST_URL=
TELEMETRY_HOST_URL=
RACE_ENGINEER_PUBLIC=
TIMING_HOST_PUBLISH_KEY=
# optional: driver telemetry features (on | off, default off)
DRIVER_TELEMETRY=
# optional: what flag signals put on air (chip | graphic | both | off, default chip)
FLAG_ON_AIR=
# optional: 1 lets the Twitch title follow the YouTube title (solo simulcast, default off)
TWITCH_TITLE_SYNC=
# optional: GT7 telemetry recording (solo POV)
TELEMETRY_RECORD=
```

- **`NAME`**: display name shown in the CLI / Control Center / docs (not the HUD).
- **`SHEET_ID`**, the long ID from your HUD/schedule sheet URL:
  `https://docs.google.com/spreadsheets/d/`**`<THIS>`**`/edit`. Drives the relay:
  the schedule, the POV tab, and the HUD overlay (Overlay + Configuration tabs, served
  at `/hud`). The full tab/column layout the relay expects is in
  [Sheet template](Sheet-Template). Once set, reopen the sheet anytime with
  **Open Sheet ↗** (Profile view) or `racecast sheet open`, both rebuild the link from
  this `SHEET_ID`.
- **`SHEET_PUSH_URL`** *(optional)*, the Apps Script write webhook shared by the
  relay-hosted race timer **and** the director panel's sheet controls. The race timer uses
  it to sync start/stop/show/hide/correct actions to the Sheet's `Timer` tab (so a second
  producer machine takes over with the same countdown). The panel's **HUD row**
  (Stint label / Streamer / Session / Race Control) and **URLs section** (Schedule + POV URL)
  use it to write changes back to the sheet: without it those panel controls are read-only.
  Unset = timer works on this machine only (no sheet sync); panel sheet controls become read-only. See [Sheet-Webhook](Sheet-Webhook)
  for setup.
- **`INTRO_URL` / `OUTRO_URL` / `TRAILER_URL`** *(optional)*: override the
  Intro/Outro/Trailer clip URLs that normally come from the Sheet **Assets** tab
  (used by `racecast media`).
- **`LOGO`** *(optional)*, a logo image (relative to the profile dir) for the Control Center.
- **`OBS_COLLECTION`** *(optional)*, the OBS scene-collection name this league uses, so
  several leagues can keep separate collections in OBS on one machine. `racecast setup`
  writes this name into the import JSON; blank = `GT Racing Endurance — <NAME>`, in a solo
  profile `GT Racing Solo — <NAME>`.
- **`KIND`** / **`TEMPLATE`**, the [profile type](Profile-Types): `endurance` (blank) or `solo`,
  and for solo `commentary` or `pov`. `racecast profile new` writes them. A solo profile
  with a blank or unknown `TEMPLATE` runs as `commentary`.
- **`CONSOLE_SECRET`** *(auto-managed, do not set by hand)*, the per-league HMAC secret
  that signs the `/console` identity tokens (commentator/director/producer) and acts as the
  step-up secret for irreversible producer ops. It is **generated automatically** on the
  first `racecast relay start` / `event start` and travels with `racecast profile export`/
  import, so every producer of a league shares one secret. Keep it gitignored like the rest
  of `profile.env`; if it leaks, rotate it (delete the line and restart to regenerate, then
  re-export to the other producers). See [Remote access](Remote-access#one-identity-every-role).
- **`DISCORD_CLIENT_ID` / `DISCORD_CLIENT_SECRET`** *(optional)*, the per-league Discord
  **OAuth app** credentials. When both are set, the relay activates `/console/login` +
  `/console/oauth/callback`, so crew can sign in to the [Console](Console) with Discord
  (matched against the Crew tab's `Discord` column). When absent, OAuth is off and the
  signed `racecast links` are the only entry path. Setup: [Console & cockpit setup](Console-Setup).
- **`DISCORD_WEBHOOK_URL`** *(optional)*, a Discord **channel webhook** (not the OAuth app).
  When set, the relay posts commentator stream-link submissions and health alerts to that
  channel while an event runs (`event start` or `event takeover` to `event stop`); when absent those notifications are simply no-ops. Setup:
  [Console & cockpit setup](Console-Setup).
- **`DISCORD_VOICE_URL`** *(optional)*, the link of the league's Discord voice channel that
  `racecast discord join` joins. A `Discord Voice` column in the Sheet's Configuration tab
  wins over it.
- **`EVENT_TITLE`** *(optional)*, the default event title for the Director Panel, the
  Commentator Cockpit and the Discord messages. `racecast event start --title "…"` or the
  panel's title field override it for one event, see [Director](Director).
- **`TIMING_HOST_ACCOUNT_ID` / `TIMING_HOST_API_TOKEN`** *(optional)*, the Cloudflare account
  and API token for the [public timing host](Race-Timing#public-live-timing).
  `racecast timing-host deploy` fills in **`TIMING_HOST_URL`** and
  **`TIMING_HOST_PUBLISH_KEY`**, for solo POV also **`TELEMETRY_HOST_URL`** of the public Race Engineer desk. Treat the token like a password, it travels with
  `profile export`.
- **`RACE_ENGINEER_PUBLIC`** *(optional, solo POV)*: `on` opens the Race Engineer desk to
  anyone with the event's link, read-only and live, on that timing host. Default off. See
  [Public desk](Race-Engineer#public-desk).
- **`GRAPHICS_TAKE`** *(optional)*: may commentators and Race Control put broadcast
  graphics on air from their pages? `off` (default, view only), `request` (they ask, the
  director takes or declines) or `direct`. Flag graphics are Race Control only and go on
  air directly in `request` mode too. The director keeps full control either way and can
  change the mode per role live from the panel until the relay restarts. See
  [Console → Graphics](Console#graphics).
- **`LEAGUE_SERVICE_URL` / `LEAGUE_SERVICE_KEY`** *(optional)*: the league's own
  management service (for example CTC Manager or CLR) and the key it issued. The URL is
  `http://` or `https://`, the operator's choice; over `http://` the key travels
  unencrypted, the answers can be altered on the way, and a system `HTTP_PROXY` sees every
  request unless the service host is in `NO_PROXY`. The Control Center refuses any other scheme. Treat the key like a password:
  racecast never shows it in a status or a log, and it travels with `profile export`.
  In the Control Center's **Profile** view, **League service** lists the service's upcoming
  events under **Upcoming**; picking one fills the reference, and **Load** fetches the event's
  races and widgets (`racecast event league REF` does the same, `racecast event league` alone
  lists the events). A service without the list leaves the reference field, which takes the
  reference the service shows on its match or event page. `racecast event stop` clears the
  loaded event. Without these keys nothing changes. While an event is loaded, the relay
  sends the live race state every two seconds and at once when a position changes, in
  race and qualifying mode: positions, drivers and teams as the Sheet roster names them,
  laps, gaps, pit stops and lap times, never fuel, tyres or stream links. The service
  answers with the widget values the Director can put on air
  ([HUD overlays](HUD-Overlays#league-service-widgets)). When a race finishes, the relay sends
  its result to the service: the classification with teams, best laps and pit stops, the
  fastest lap, and the red flags, corrections and confirmed disconnects. The section shows
  the service's answer per race; see [Control Center](Control-Center).

  ![Control Center. Profile view: the League service section with the Upcoming event list, a loaded event, its races and widgets, the Timing page switch and the result picker](images/cc-profile-league-service.png)

- **`LEAGUE_WIDGETS_TIMING`** *(optional)*: `1` shows the league service's widgets above
  the table of the [public live timing](Race-Timing#public-live-timing) page, each
  value with the timing's delay, whatever the Director has on air. Default off. The
  Control Center's League service section switches it with **Timing page**, and a
  running relay picks the change up within seconds.

- **`DRIVER_TELEMETRY`** *(optional)*: `on` when the league's drivers send their GT7
  telemetry through the event's [invite link](Driver-Telemetry). Default off: an event then
  runs the way it did before the driver features: the invite link does not open, there is
  no public timing link,
  no Race start, no timing tower, no LIVE TIMING or QUALI RESULT on air, no Timing area in
  the cockpit, and the race review holds only the event's log. The race timer starts by hand on the Director Panel, and
  Race Control keeps the program, the RED FLAG, Final lap and the HUD message. Home in the
  Control Center or `racecast event start --driver-telemetry on|off` changes it for one
  event, and Stop event drops that choice. `racecast event telemetry` shows and sets both
  values; the Control Center's Profile view has the league switch.

- **`FLAG_ON_AIR`** *(optional)*: what Race Control's flag signals put on air: `graphic`
  (the flag image from the Sheet Assets: `Flag Red`, `Flag Safety Car`, `Flag Virtual
  Safety Car`, `Flag Checkered`, `Flag Green`), `chip` (the HUD flag chip with the
  league's word from the Configuration Flag column), `both` or `off`. Default `chip`. The
  signals are RED FLAG, SAFETY CAR and VSC on the [Race Control desk](Console), green at
  **Restart released** and when the Safety Car comes in, and the chequered flag at the
  leader's finish. Green takes the flag off air where the league has neither a green image
  nor a green word. RED FLAG keeps its Standby Cover and HUD message either way. `racecast
  event flags graphic|chip|both|off` and the Control Center's Profile view set it; a
  running relay uses the new value at the next signal.

- **`TWITCH_TITLE_SYNC`** *(optional, solo)*: `1` sets the Twitch title to the YouTube
  title at Start Part and follows it during a
  [simulcast](Solo-Simulcast#the-twitch-title-follows-youtube). Default off. `racecast
  simulcast title on|off` and the Control Center's Profile view set it.

- **`TELEMETRY_RECORD`** *(optional, solo POV)*: `1` records the GT7 telemetry trace from
  relay start. The Director Panel `REC` key and `racecast telemetry record` toggle it live.
  See [Relay mode](Relay-Mode).

**Which profile is active** (resolution order): a global `--profile <name>` flag wins;
then the machine `RACECAST_PROFILE` (or `.env`) value; then the `runtime/active-profile`
pointer (set by `racecast profile use`); and if you keep exactly one profile, it is
selected implicitly. Run one command against a non-active league with
`racecast --profile <name> <command>`.

## The machine `.env` file

At the repository (or package) root there is a tracked template, `.env.example`. Copy
it and fill in only what you need, all keys are optional:

```bash
cp .env.example .env
```

```ini
# .env  (gitignored: never commit this; league config is NOT here)
RACECAST_OBS_WS_PASSWORD=
RACECAST_COMPANION_EXE=
RACECAST_UI_PORT=
RACECAST_PROFILE=
```

- **`RACECAST_OBS_WS_PASSWORD`** *(optional)*. OBS-WebSocket password for the feed-port
  release on `racecast … stop`. Normally **not** needed: auto-read from OBS's own
  obs-websocket config; set it only for portable / non-standard OBS installs.
- **`RACECAST_COMPANION_EXE`** *(optional, Windows)*: full path to `Companion.exe` for
  `racecast companion start/stop`. Only needed when Companion sits in a non-standard
  location; the standard install paths are found automatically, e.g. the
  winget / `racecast install-apps` default:
  `RACECAST_COMPANION_EXE=C:\Program Files\Companion\Companion.exe`
- **`RACECAST_UI_PORT`** *(optional)*: port of the local Control Center web app
  (`racecast ui`); set only when another app already occupies the default `8089`.
- **`RACECAST_PROFILE`** *(optional)*, the default active league when neither `--profile`
  nor the `runtime/active-profile` pointer applies. Leave unset if you keep one profile.
- **`RACECAST_COOKIES_BROWSER`** *(optional, default off)*: the browser the relay
  re-exports the cookie jars from while it runs, e.g. `firefox`. While a Schedule,
  Qualifying or POV source is on YouTube, `yt-cookies.txt` is refreshed once its export
  is an hour old; `twitch-cookies.txt` likewise for Twitch sources, if that jar exists.
  The 12 h "cookies stale" warning then stays away during a long event. Stay logged in
  to YouTube/Twitch in that browser; a failed export keeps the old jar, logs a warning
  and is retried an hour later.
- **`RACECAST_AUTO_FAILOVER`** *(optional, default off)*: when set to `1`, the relay
  automatically switches OBS to the **Intermission** scene once the **on-air** feed is down
  for 30 to 35 seconds, so viewers see a clean holding card instead of a frozen
  or black frame. It fires **once** and pings Discord (`@here`); the **return is manual**,
  the producer/director re-takes the feed when it recovers. It only fires while OBS is still
  on the on-air feed scene (it never yanks a program you already cut to Intermission/Intro).
- **`RACECAST_CAPTURE`**, **`RACECAST_CAPTURE_AUDIO`**, **`RACECAST_MIC`** *(optional)*,
  the capture card, its game-audio override and the commentary microphone of this
  machine. Solo profiles use the capture card and mic for their OBS device sources; on an
  endurance machine all three drive a
  [local capture stint](Relay-Mode#local-capture-stint). `racecast device-scan` writes
  the capture card and the mic.
- **`RACECAST_MIC_NAME`** *(optional)*: the microphone's device name, written together
  with `RACECAST_MIC` by `racecast device-scan --mic` and the Control Center. When the
  operating system gives the same microphone a new id (common for USB mics without a
  serial number on Windows), the relay uses the name to find it again
  ([details](Relay-Mode#the-commentary-microphone)). On Windows and macOS it is also the
  device the relay mixes into a local stint's capture (Linux uses the PulseAudio source
  in `RACECAST_MIC`), so voice and picture stay in sync.
- **`RACECAST_MIC_GAIN_DB`** *(optional)*: the mic's level in that mix relative to the
  game sound, in dB (default `0`, range -20 to +20).
- **`RACECAST_RADIO_OUTPUT`** *(optional)*: the name of the playback device for the driver
  radio's spoken replies ([details](Driver-Radio#send-the-replies-to-the-broadcast)). Empty
  or `default` plays them on the system's default output. The relay reads it at start.
- **`RACECAST_SIMULATION`** *(optional, default off)*: `1` turns on
  [simulation mode](Run-an-event#rehearse-in-simulation-mode), a rehearsal against
  simulated parties, configured with the `RACECAST_SIM_*` variables listed there
  (`RACECAST_SIM_RELAY_PORT` keeps the rehearsal's relay off 8088). On is
  `1`, `true`, `yes` or `on`, off is empty, `0`, `false`, `no` or `off`; any other value
  stops racecast with an error instead of running for real.
- **`RACECAST_UI_PASSWORD`** *(reserved)*: for the future Control-Center-over-Tailscale
  feature; not read by any current version, leave commented out.

Real environment variables take precedence over `.env`. The loader only reads a `.env`
from the script directory or the project root (marked by `.git` / `.env.example`),
never an unrelated parent directory.

> **Security:** `.env` and `profiles/<name>/profile.env` are gitignored and must stay
> that way. A profile's `SHEET_PUSH_URL` contains a shared secret: if it ever leaks,
> redeploy the Apps Script with a new key and update the URL in that league's
> `profile.env` on every producer machine.

## Localize the OBS collection (`setup-assets.py`)

The OBS scene collection in git is deliberately **path- and secret-free**: it stores
tokens instead of real paths and URLs. `setup-assets.py` injects the real values for the
**active** profile and writes an importable collection (per-league, under
`runtime/<profile>/`, named after the profile's `OBS_COLLECTION`):

```bash
racecast setup      # -> runtime/<profile>/GT_Racing_Endurance.import.json, solo: GT_Racing_Solo.import.json
```

The tokens in the collection:

| Token | Resolves to |
|-------|-------------|
| `__RACECAST_GRAPHICS__` | the active profile's `runtime/<profile>/graphics/` (package: `graphics/`), the Sheet-driven broadcast graphics, `__RACECAST_GRAPHICS__/<Label>.png` |
| `__RACECAST_MEDIA__` | the active profile's `runtime/<profile>/media/`, the Intro/Outro clips |

(The HUD overlay and the race timer are both served by the relay at fixed loopback URLs,
the collection embeds neither the sheet ID nor any external service URL; no token is
needed for them.)

So `setup-assets.py`:
- rewrites the broadcast-graphic image paths (`__RACECAST_GRAPHICS__`) to the active
  profile's graphics folder. Those PNGs are **not** committed: download them first with
  `racecast graphics` (see [Sheet-driven graphics](#sheet-driven-graphics)
  below); a graphic still missing prints a warning and OBS shows that source black.

(The HUD overlay and race timer need no injection, both are served by the relay;
the profile's `SHEET_ID` is read by the relay, not the collection.)

> `src/assets/` holds **only** the bundled HUD `flags/` + `brands/` logos, they stay
> committed and are served by the relay HUD, not by the OBS collection.

> **Import the `.import.json`, not the `.template.json`.** And **do not move the folder
> after importing into OBS**. OBS stores absolute image paths. If you move it, re-run
> `setup-assets.py` and re-import.

## Google Sheet: Configuration tab columns

The relay reads the sheet's **Configuration** tab for the vocabulary that populates
the Director Panel dropdowns and the HUD (Streamer names, Session labels, Race
Control messages, team names, brand text). Most of these columns come pre-populated
by the league sheet template. The following column is optional and specific to the
cue channel:

### `Cue Preset` column

Add a column headed **`Cue Preset`** in the Configuration tab to provide quick-cue
buttons in the Director Panel's **Cues** section. Each non-empty cell in that column
becomes one preset button: clicking it fills the cue text field instantly. The column
is **optional**: leave it out (or keep it empty) and directors compose all cues as free
text. Add, remove, or rename presets by editing the column in the sheet; the panel
picks up the change on the next poll without any relay restart.

This is the same admin-managed, read-only-in-the-panel model as the **Race Control**
column. For the full list of Configuration tab columns (Streamer, Session, Race
Control, Teams, Brand) and how the relay validates values against them, see
[Sheet-Webhook](Sheet-Webhook#configuration-tab-team-name-and-number-columns).

## Sheet-driven graphics

The broadcast still-graphics (Overlay, Standings, Schedule, Race/Quali Results, the three
weather overlays, Standby, …) are **pure-runtime**: they are driven from the Google Sheet
**Assets** tab and **never committed**, the same model as the Intro/Outro clips. Each
Assets row that points at a graphic is downloaded as the active profile's
`runtime/<profile>/graphics/<Label>.png`: the Sheet label *is* the filename (no mapping
table; the Intro/Outro YouTube rows are skipped):

```bash
racecast graphics       # -> the active profile's runtime/<profile>/graphics/<Label>.png
```

Run it before `setup-assets.py` (and again before an event when the sheet graphics
changed). `setup-assets.py` then resolves `__RACECAST_GRAPHICS__` to this folder; a graphic
that is still missing only prints a warning (it never fails) and OBS shows that source
black until you fetch it.

Next: [OBS Setup](OBS-Setup).
