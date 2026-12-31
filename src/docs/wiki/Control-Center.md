# The Control Center

The **Control Center** is a local web app that runs the whole producer station,
first-time setup, event-day bring-up, service control, logs: from your browser,
no terminal needed. It is the recommended way to drive the station. Everything it
does is also available as a `racecast …` command (shown as a *CLI alternative*
throughout the operator guides), so the terminal stays a first-class option for
Linux, scripting, and remote sessions.

It is shipped in the same release archive as the CLI: alongside the `racecast` binary
you get **`racecast-ui`**, the Control Center launcher.

## Launch it

| Platform | How |
|---|---|
| **Windows** | Double-click **`racecast-ui.exe`**. |
| **macOS** | Double-click **`racecast-ui.app`**. |
| **Linux** | Run `./racecast-ui` (or `./racecast ui`): most Linux desktops don't launch a plain binary on double-click. |

It opens your default browser at `http://127.0.0.1:8089/`. Keep `racecast-ui` in the
same folder as `racecast`, your `.env` and `profiles/`, the two binaries sit side by
side and share the `runtime/` folder next to them.

- **Already running?** Launching again just reopens the browser: there is only
  ever one Control Center per machine.
- **Closing the tab** leaves it running in the background. Use the **Quit**
  button (bottom-left) to stop the server. Stopping the Control Center does *not*
  stop the relay, Companion, or streams: those are independent and keep running.
- **Port busy?** Set `RACECAST_UI_PORT` in `.env` to a free port and relaunch.

> **CLI alternative:** `racecast telemetry export <name>` writes samples/laps CSV with a current
> `context.json` snapshot, excluding drafts/history. `--diagnostics` adds `diagnostics.csv`.
> Existing `samples.csv` columns remain at the start; confirmed channels and `__state` columns follow.
> `channels.json` documents schema version, units, offsets, sentinels and compatibility columns.
> Missing, unset and nonfinite values have blank numerical cells and distinct state values; genuine zero remains zero.
> The historical `throttle_input_pct` and `brake_input_pct` names remain for compatibility, with their disputed
> driver/filter interpretation documented. Neither represents a newly verified driver-input sensor.
> `racecast telemetry index` builds the missing lap caches ahead of time.

## Security: keep it local

The Control Center listens on `127.0.0.1` only (this machine). Its API is
unauthenticated and can start installs and stop services, so it is deliberately
**not** reachable from the LAN or the tailnet. Don't put it behind a proxy or
forward its port. (The director's panel and Companion Web Buttons *are* reached over
Tailscale: those are separate, see [Director setup](Director-Setup).)

## A tour of the views

The left sidebar holds every view. The docked **Console** at the bottom streams
the live output of any action you run.

### Home

![Control Center: Home dashboard](images/cc-home.png)

The dashboard. At a glance: how many core services are up, the state of Tailscale,
Discord, OBS, the relay, Companion and the static streams, the race-timer state,
and tiles for Preflight / Assets / Cookies readiness. **Start event** brings the
station up (optional stint number for a mid-event takeover). In an endurance profile
**Qualifying** starts it in qualifying mode. A solo event has no such option: practice,
qualifying and race run in one event, and the Director Panel switches between them.
**Stop event** winds the `racecast` services down. The sidebar also shows the **active league profile**
(click it to jump to the Profile view). From here you also open the Director panel
and copy the director / Web Buttons links. Under the event title, **Track layout** picks
the event's GT7 layout for the telemetry (see [Telemetry](Telemetry)); a layout marked
"no line" has no downloaded racing line and shows a warning. **Telemetry** says
whether this event runs the driver features and lets you set it for this event: **League
setting** follows the league's `DRIVER_TELEMETRY` (Profile view), **On** or **Off for this
event** overrides it until Stop event. Off hides the driver rows below: the invite link
does not open and the event has no public timing link. Turned on while the event runs,
the drivers' invite opens and the timing link appears ([Configuration](Configuration)). **Driver invite** shows the
link drivers open to send their telemetry ([driver guide](Driver-Telemetry)): **Start
event** creates it or keeps it for a
[continued event](Driver-Telemetry#new-event-or-continued-event), **Stop event** ends
it, **Copy** copies it and **New link** replaces it, after which every driver registers again.
**Driver race** sets how the telemetry race order starts and finishes: **Formation
lap** (distance starts on lap 2), and **Finish after laps** with the lap count or
**Timed**, where Race Control or the director triggers Final lap
([race order and gaps](Race-Timing#race-order-and-gaps)), and the league's
**Red flag** restart rule, saved in the profile. Same as `racecast event race`.
In a solo profile that streams to YouTube and Twitch at once, a **Simulcast** row under
the Producer schedule shows each platform's state while the simulcast service runs, with
**Refresh** and **Stop**, which asks first and ends both platform streams
(`racecast simulcast status|stop --force`, see
[Solo simulcast](Solo-Simulcast)).

#### System

A live machine-resource card shows the producer machine's **CPU %**, **RAM** (used /
total and a percentage), **Network ↑/↓**, and **Disk free**. Readings are color-coded:
CPU turns yellow above 75 % and red at 90 % or above; RAM turns yellow above 80 % and
red at 92 % or above; Disk free turns yellow below 5 GB and red below 2 GB. Network
throughput is informational and carries no color. The card updates whenever the Control
Center is open, whether or not the relay is running, the machine-resource history charts
in the [Health Monitor](Health-Monitor), by contrast, are recorded by the relay.

> **CLI alternative:** `racecast status`, `racecast event start [--stint N] [--driver-telemetry on|off]`,
> `racecast event stop`, `racecast event telemetry [on|off|league] [--league on|off]`,
> `racecast event track [ID|--clear|--list]`, `racecast event invite [--new]`,
> `racecast event review [make|folder]`.

### Profile

![Control Center: Profile](images/cc-profile.png)

Everything that belongs to a **league**, gathered in one view (the model behind it is in
[League profiles](Profiles)):

- **Active profile**, a switcher to change the active league (every other view then
  acts on it), and a **New profile** dialog ([which type do I need?](Profile-Types)). Pick the **Kind**: an *Endurance* profile
  copies an existing one (e.g. `example`) into a new league; a *Solo* profile (single-race
  commentary or driver POV: local capture + webcam, no feeds) generates a fresh profile
  from a **Template** (Commentary or POV) instead of copying. Selecting *Solo* swaps the
  *Copy from* control for the *Template* picker.
- **`profile.env` editor**, the active league's config (Sheet ID, push URL,
  intro/outro, logo, and the OBS scene-collection name `OBS_COLLECTION`). Secret values
  are **masked**: click the eye to reveal one. **Open Sheet ↗** opens this league's Google
  Sheet (built from `SHEET_ID`) in a new tab, no need to keep the raw link around. Changes
  apply the next time you (re)start the relay.
- **Driver telemetry**: whether the league's drivers use the sender setup, written to
  `DRIVER_TELEMETRY` in `profile.env` (default off). It is every event's default; Home
  changes it for one event. Same as `racecast event telemetry --league on|off`.
- **League service** *(optional)*: with `LEAGUE_SERVICE_URL` and `LEAGUE_SERVICE_KEY` set,
  pick the event under **Upcoming** (shown when the league's own service lists its events) or
  enter the reference it shows, and **Load** the event's races and widgets. The URL may be `http://` or `https://`, the operator's choice; under an
  `http://` URL the League config editor notes that the key and the standings travel
  unencrypted, and it saves the URL anyway. See [Configuration](Configuration). **Timing page** puts the league widgets
  above the [public live timing](Race-Timing#public-live-timing) table, with the
  timing's delay and independent of the Director's on-air switch (default off). The relay
  sends each race's result to the service when the race finishes and retries after a failure. The section lists what the
  service answered per race: its status, message and an **Open ↗** link, with
  **Refresh** while the status is `pending`. A refusal (for example an unknown race) is
  final and shows the service's reason; a timeout or server error is retried. **Send result** sends the picked race again
  and replaces the draft on the service; **Recording** sends the result a race recording
  keeps, also after the event. Same as `racecast event result send` and
  `racecast event result refresh`.
- **Race review folder** *(optional)*: a folder on this machine that gets a copy of every
  [race review](Race-Timing#race-review), for example in the sync folder of Google
  Drive for desktop, so the file reaches the stewards without anyone sending it. A
  missing folder gives a warning and the review stays under `runtime/<profile>/reviews/`.
  The setting lives in `runtime/<profile>/race-review.json`: a profile export leaves it
  out and an import never sets it. Empty stops the copy. Same as `racecast event review
  folder PATH`.

  ![Control Center. Profile view: the Race review folder section](images/cc-profile-race-review.png)
- **Flag signals**: what Race Control's RED FLAG, SAFETY CAR, VSC, the green flag at a
  release and the chequered flag at the leader's finish put on air: the HUD flag chip, the
  flag graphics from the Sheet, both, or nothing (`FLAG_ON_AIR`, see
  [Configuration](Configuration)). Same as `racecast event flags`.

  ![Control Center. Profile view: the Flag signals section](images/cc-profile-flags.png)
- **Twitch title**: in a solo simulcast, the Twitch title follows the YouTube title
  (`TWITCH_TITLE_SYNC`, default off, see
  [Solo simulcast](Solo-Simulcast#the-twitch-title-follows-youtube)). Same as `racecast
  simulcast title on|off`.

  ![Control Center. Profile view: the Twitch title section](images/cc-profile-twitch-title.png)
- **Overlay CSS**: per-profile CSS for the relay-served **HUD** (race timer included), **Intermission**,
  **Splitscreen** and **drivers** pages
  (`profiles/<active>/overlay/`; see [HUD overlays](HUD-Overlays)). **Save** writes the file;
  **Apply in OBS** reloads the browser sources (same as `obs refresh`). Edits apply live.
- **Crew editor**: reads the league Sheet's `Crew` tab
  (`Name | Commentator | Director | Producer | Race Control | Discord | Race Engineer`) via the relay and
  lets the producer set the per-person role flags; changes are written back to the Sheet
  via the `crew` webhook action. **Race Control** flags a person for the
  [Race Control desk](Console#race-control-desk). The Crew tab and the redeployed Apps Script
  `crew` action are a league Sheet-side coordination item (see [Sheet-Webhook](Sheet-Webhook));
  without them roles degrade gracefully.

![Control Center. Crew editor: per-person Commentator/Director/Producer/Race Control roster for /console access](images/cc-crew-editor.png)

- **Assets**, the active profile's broadcast graphics and intro/outro media. Thumbnails
  show which graphics are present; **Download** fetches them from the Sheet's Assets tab;
  **Check vs sheet** compares what's on disk against what the Sheet lists.

> **CLI alternative:** `racecast profile list|show|use|new`, `racecast graphics`,
> `racecast media`, `racecast sheet open` (or `sheet url`). Edit
> `profiles/<name>/profile.env` and `profiles/<name>/overlay/{hud,intermission,splitscreen,drivers}.css` in any
> text editor.

### Setup

![Control Center: Setup wizard](images/cc-setup.png)

The first-time-setup **wizard**. It detects what is already done and marks each
step `done` or `pending`, with a running "*X of N complete*" summary. Run the
pending steps in order: creating/selecting a league profile, installs, YouTube
cookies, broadcast graphics, intro/outro media, the OBS scene collection, the
Companion config: each streams its
output in the Console. **Re-check all** re-reads the state (e.g. after you fill in
the active profile's `SHEET_ID`). The closing **Manual next steps** list covers the
imports no script can do (importing the OBS collection and Companion config, signing in
to Tailscale).

> **CLI alternative:** `racecast init` runs the same steps in the terminal.

### Preflight

![Control Center: Preflight checks](images/cc-preflight.png)

A read-only hardware and tooling check: RAM, CPU, disk, swap; the four command-
line tools (`yt-dlp`, `streamlink`, `ffmpeg`, `deno`) with versions; and the four
apps (OBS, Companion, Tailscale, Discord). Each line is `PASS` / `WARN` / `INFO` /
`FAIL`. **Run** re-checks.

In a [solo profile](Profile-Types) a missing `yt-dlp` or `streamlink` is a `WARN`: the
relay starts without them, and only the POV feed and the live lookups use them. The Sheet
check reads the `Overlay` tab there, since a solo Sheet has no `Schedule` tab.

> **CLI alternative:** `racecast preflight`.

### Relay & Static Streams

![Control Center: Relay](images/cc-relay.png)

**Relay** starts / stops / restarts the commentator-feed relay (the normal mode;
**Restart** comes back on the race stint that was on air, or in qualifying mode)
and shows its live status. It reads its schedule and HUD data from the **active
profile's** Google Sheet, and applies that profile's overlay CSS; there are no local
relay knobs: ports and bind mode use safe defaults.

The same view opens the Director panel, HUD and relay status. Crew chat can be
pulled from another producer or imported/exported as a local JSON file. Health
history can also be pulled, imported or exported. Transfers use the active profile.

![Control Center: Static Streams](images/cc-streams.png)

**Static Streams** is the **fallback** for plain public channels when the relay
mode can't be used. Edit the channel/port list here and start, stop or restart the set.

> **CLI alternative:** `racecast relay start|stop|restart|status|logs`,
> `racecast streams start|stop`.

### Apps & Tools

![Control Center: Apps](images/cc-apps.png)

**Apps** installs, launches, quits and shows the status of OBS, Companion,
Tailscale and Discord. **Tools** does the same for the command-line tools
(`yt-dlp`, `streamlink`, `ffmpeg`, `deno`), with **Install all** / **Update all**.
Companion also offers Restart, Web buttons and Admin. On Linux, the installation
actions use the same job/output workflow as Install all and retain the existing
installer authorization requirements.

OBS launch waits up to 30 seconds for an existing OBS process to exit. If it is
still running, or its status cannot be checked, Racecast refuses to start another
instance. OBS quit also waits for confirmed process exit and reports a timeout
if shutdown is still in progress. It never forces OBS to terminate. The same
launch check applies to `racecast event start`.

![Control Center: Tools](images/cc-tools.png)

Tools also provides the OBS benchmark with bounded sample/settle durations, and
the post-update smoke test. The smoke test asks for the typed
`CLEAR SCHEDULE <profile>` confirmation before changing the Sheet. It runs through
the existing job console with the selected profile fixed in its command.

> **CLI alternative:** `racecast install-apps`, `racecast install-tools` (add `--update` to
> upgrade), `racecast app launch|quit obs|discord|tailscale`.

### General Settings

![Control Center: General Settings (.env)](images/cc-settings.png)

Machine-wide (not league) configuration:

- A safe editor for the local `.env` (this machine only. OBS-WebSocket password,
  Control Center port, the Windows Companion path). Secret values are **masked**: click
  the eye to reveal one. Comments in the file are preserved. Changes apply the next time
  you (re)start the affected service.
- **YouTube cookies**: freshness status, re-exported with **Refresh** (pick the browser). Shows **NOT NEEDED** instead of a warning when no feed uses YouTube (a solo profile, or a running relay whose Schedule, Qualifying and POV hold no YouTube source).
- **Devices**: **Reload** lists the video and audio devices OBS sees; pick the **capture
  card** (what a [local capture stint](Relay-Mode#local-capture-stint) puts on air) and the
  **commentary mic**, then **Save** (writes `RACECAST_CAPTURE`, `RACECAST_MIC` and
  `RACECAST_MIC_NAME`). **Radio voice** (listed on Windows only) picks the playback device
  of the [driver radio's spoken replies](Driver-Radio#send-the-replies-to-the-broadcast)
  and writes `RACECAST_RADIO_OUTPUT`; restart the relay afterwards. A solo profile adds the webcam; a solo commentary profile also
  the tyres/fuel capture, a solo POV profile the GT7 PlayStation IP and the apps the
  relay forwards GT7 packets to (**Forward GT7 to**, see
  [Telemetry](Telemetry#other-telemetry-apps-next-to-the-relay)).
- **GT7 data** shows when the car and track data were last checked and how many cars and
  layouts it knows. **Update now** fetches the latest copy in the background (the row says
  "updating…" until it ends, a failed file opens a message); a running relay uses it
  within a minute.
- **Feeds** (endurance profiles): **Feed arming** picks how Feed A and Feed B start their
  stints, then **Save** (writes `RACECAST_MANUAL_FEED_ARM`, `off` auto, `on` manual).
  **Auto-arm** (the default) pulls the off-air feed's next stint as soon as its link is in
  the Schedule, so it runs warm before the handover. **Manual arm** pulls a stint only
  after the Director presses **ARM**, and **NEXT** stops the outgoing feed, which saves
  the producer's bandwidth (one commentator stream between handovers instead of two). A value set
  in the environment wins over the `.env`. The relay reads it when it starts, so restart
  a running relay to apply it. See [At a driver change](Director#at-a-driver-change).
  A machine set up before auto-arm became the default keeps manual arm: its `.env` still
  holds the old template's `RACECAST_MANUAL_FEED_ARM=1` until you switch it here. The
  select shows the current mode, and a line under it says when the value comes from that
  older template.

> **CLI alternative:** edit `.env` in any text editor; `racecast cookies <browser>`;
> `racecast device-scan`.

### Crew Console

![Control Center. Crew Console: per-person /console links and the public-access (Funnel) switch](images/cc-crew-console.png)

Where you hand out crew access. The relay serves a **role-adaptive `/console`** launcher;
crew **sign in with Discord** (the standard) or via a per-person link (the fallback), and
land on the surface their roles allow (commentator cockpit, director panel, Race Control
desk). The per-league secret behind it is generated automatically on the first relay start,
so this view is **zero-config**.

- **Public access (Tailscale Funnel)**: `/console` is reachable over the tailnet by default;
  flip the **Funnel ON** to also expose **only** `/console` publicly (so crew off the tailnet
  can open their link). **Auto-enable on event start** turns it on with every event, and is
  **checked by default** (opt-out), since the Funnel is the preferred produce path; uncheck it
  to keep a machine tailnet/loopback-only. **Copy Link** / **Post to Discord** distribute the
  shared launcher link in one click.
- **Crew links**, one row per person (the Crew tab ∪ the live schedule), for the per-person
  fallback (leagues without Discord login). **Copy funnel link** copies their public HTTPS
  link, **Copy internal link** the tailnet/loopback one, and **Revoke** rotates a single
  person's link (bumps their version), which also invalidates their Discord session, without
  touching anyone else.

The Funnel setup controls inspect prerequisites or, after confirmation, apply
missing prerequisites. Pull revoked-link versions imports the active profile's
revocation state from another producer.

Roles per person come from the [Crew editor](#profile) (and the Schedule). Start the relay
first: links and the secret only exist once it is running.

> **CLI alternative:** `racecast links` (add `--post` to drop them into crew chat),
> `racecast funnel on|off`, `racecast console token revoke <streamer>`. See [Console](Console)
> and [Commentator Cockpit](Commentator-Cockpit) for what the crew sees.

### Logs

![Control Center: Logs](images/cc-logs.png)

Live tail of the relay, Companion and static-stream logs: pick a source from the
dropdown. The example above shows a healthy relay startup: the schedule loaded from
the Google Sheet and both feeds bound, with the HUD and Director-panel URLs listed.

> **CLI alternative:** `racecast relay logs -f` (and `companion` / `streams`).

### Post-Event Report

![Control Center: Post-Event Report](images/cc-report.png)

The view opens with the newest report. **Stop event** writes one while the relay still
runs, so it names each commentator from the schedule. **Generate report** writes a new
one; after the relay has stopped it names the stints instead of the commentators.

A summary of the last broadcast session: commentators per stint, Feed A / Feed B
activity, incidents and quality metrics: generated from the relay's health history.
After a race it also lists each team's [tyre sets](Race-Timing#on-air-and-in-the-cockpit) per compound.
The artifact is a **self-contained HTML file** (all assets inline) that opens in any
browser without a server.

Click **Generate** to build the report. It runs `racecast report` as a background job;
for a solo POV profile that also indexes the GT7 recordings in the report window, about
16 s per 3 h of recording not yet indexed. The preview panel then shows the report.
**Download .html** saves the file to your machine; **Send to Discord** posts the HTML
file as an attachment to the league's Discord webhook channel. Discord shows it as a
downloadable attachment that recipients open in a browser.

> **CLI alternative:** `racecast report` (generate into `runtime/<profile>/reports/`),
> `racecast report send [FILE]` (send the newest or a given file to Discord).

**Race reviews** lists every race recording of the active profile and the review of
every event that had no recording, newest first. A
recording with a review has **Download** and **Make again**, one without has **Make**.
**Make for this event** writes the review of the current event, of its recording or,
without one, of the event itself.
The [race review](Race-Timing#race-review) is a self-contained HTML file for the
stewards with the standings over the whole event, the lap times, the disconnects and
every decision. **Stop event** makes it on its own; **Make** is for an older recording or
a second copy after a correction. The note under the list names the copy folder the
Profile view sets.

![Control Center. Report view: the Race reviews list](images/cc-report-race-reviews.png)

> **CLI alternative:** `racecast event review` (list), `racecast event review make
> [RECORDING]`.

### Telemetry controls

The view opens with **Driver radio setup**: the race setups and the cards for the AI Race
Engineer, the AI Coach and the voice ([Driver radio](Driver-Radio#enable-the-features)). The
controls below follow under it.

![Control Center Telemetry view: Driver radio setup with the race setups on top](images/cc-telemetry.png)

**Open Telemetry workspace** opens the dedicated local [archive and analysis
workspace](Telemetry). It shares the UI service, but its selected analysis profile
does not switch the active broadcast profile.

The Control Center retains **Race Engineer access** and historical reference sharing.
It also retains **Broadcast replay**: select a finalized recording, speed and start
minute. Replay reaches the streaming HUD, Director and Engineer. Confirm on-air
replay when prompted; the relay checks fresh OBS state too. **Stop replay** returns
the consumers to live UDP. Recording continues to capture the original live packets.

![Control Center: live GT7 recording controls](images/cc-telemetry-recording.png)

**Live GT7 recording** starts, stops or queries recording for the active broadcast
profile. It records live packets independently of Broadcast replay.

Archive import/export/deletion, lap comparisons, context, track/sector edits, vehicle
references and AI are in the Telemetry workspace. Closing either browser tab leaves
the shared service running. **Stop UI service** disconnects both interfaces and warns
about an active AI run; relay/Companion/streams continue unless explicitly stopped.

### Help & Docs

![Control Center: Help & Docs](images/cc-help.png)

**Start here** opens the visual [onboarding decks](https://jegr78.github.io/gt-racing-broadcast/),
one short walkthrough per role plus the printable cheat sheet, all in one central place.
**On this machine** lists the bundled setup guides (rendered offline, no internet needed),
and the guide links open the always-current pages on this wiki.

## Where to go next

- **Setting up a machine?** → [Set up the broadcast PC](Set-up-the-broadcast-PC)
- **Running a show today?** → [Run an event](Run-an-event)
- **The remote director?** → [Director setup](Director-Setup), then the
  [Director guide](Director)

### Optional AI telemetry analysis

AI configuration, explicit preview/start and saved reports are now in the local
[Telemetry workspace](Telemetry). It uses this same UI service and can analyse
an archive while the relay is stopped. The analysis profile is independent of
the active broadcast profile.

## Race Engineer activation and reference sharing

In a solo POV profile, **Telemetry → Race Engineer access** controls the
profile-owned opt-in. **Allow Race Engineer** starts disabled. Save access changes
explicitly. Assigned Engineers and Producers then use their existing Console
identity; other roles do not receive Engineer access automatically.

Choose a historical recording and **Share recording and context** to grant that
one source's analysis data, context and notes. A readable shared label replaces
the producer's filename in the Console. **Revoke** stops future reads. Already
transmitted data cannot be recalled. Changed, replaced or deleted sources require
producer review; a filename never transfers permission to an unrelated recording.
The profile retains at most 128 explicit grants.

Use **Reload access settings** after a conflicting save or an external change.
**Public desk** below it opens the desk to anyone with a link, without a login and
read-only. The checkbox sets `RACE_ENGINEER_PUBLIC` in the league profile. While an event
runs the card shows the link with **Copy** and **New link**, and how many people watch.
It needs the league's [timing host](Race-Timing#hosted-live-timing-optional). Same as
`racecast event public-desk`. What guests see: [Public desk](Race-Engineer#public-desk).

The Control Center stays local; Engineer Console routes cannot change recording,
context, track assignment or broadcast state. See the [Race Engineer desk](Race-Engineer) and [Console access](Console#race-engineer-access).

---

> This page is generated from `src/docs/wiki/` in the
> [main repository](https://github.com/jegr78/gt-racing-broadcast): don't edit it
> here by hand. See [Build & maintenance](Build-and-maintenance).
