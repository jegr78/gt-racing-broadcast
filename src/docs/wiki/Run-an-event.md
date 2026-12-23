# Run an event

> New here? Start with the visual [Producer onboarding deck ↗](https://jegr78.github.io/gt-racing-broadcast/producer.html), then come back for the detail below.

The producer's checklist from go-live to wrap, written for an **endurance** event. A solo event
has no stints, feeds or NEXT: see [Profile types](Profile-Types#run-a-solo-event). Assumes the machine is already set up,
if not, do [Set up the broadcast PC](Set-up-the-broadcast-PC) first.

## The shape of an event

```mermaid
flowchart LR
  A["Prepare<br/>reboot, update, cookies"] --> B["Go live<br/>start on Standby, cut to Intro"]
  B --> C["Race<br/>stints and driver changes"]
  C --> D["Interviews<br/>at the end"]
  D --> E["Outro<br/>cut to the Outro clip"]
  E --> F["Wrap up<br/>stop stream and relay"]
```

## One-click bring-up

On the event day, open the **[Control Center](Control-Center)** (double-click
`racecast-ui`), confirm the **active league profile** in the sidebar (switch in the
**Profile** view if you run several leagues), and press **Start event** on the **Home**
dashboard.

![The Control Center Home dashboard](images/cc-home.png)

This launches Tailscale, Discord, the relay, OBS and Companion (in that order).
The dashboard then shows each one's state at a glance, plus tiles for Preflight,
Assets and Cookies readiness: so you can see what's still missing and fix it from
the matching view.

> **Page updates:** starting the event re-loads the HUD/overlay browser sources
> automatically when an update changed them. If a page ever looks stale,
> `racecast obs refresh` (or right-click the source → Refresh) forces it.

After the broadcast, press **Stop event**, it stops the relay and Companion;
OBS, Discord and Tailscale stay running. If OBS is still open, the stop also asks
it (via the OBS WebSocket, port 4455) to drop its connections to the dead feeds,
otherwise OBS would pin the feed ports until it restarts and the next preflight
would warn "port in use". The feed sources reconnect automatically the next time
their scene goes active.

> **CLI alternative:** `racecast event start` (bring-up), `racecast event status`
> (readiness report: names the exact fix command for anything missing),
> `racecast event stop` (wind-down). All act on the active league profile; run one
> against another league with `racecast --profile <name> event …`.
>
> Add `--title "GTEC - 2026 - Round 4 - Nürburgring 24h"` to label this round in
> the Director Panel, the Commentator Cockpit and Discord (also editable live in
> the panel; see [Director](Director#event-title)). At a producer takeover, the
> incoming machine pulls the on-air title from producer A automatically.

## Rehearse in simulation mode

`racecast --simulation event start` (or `RACECAST_SIMULATION=1` in the environment or
the machine `.env`) runs the same bring-up, relay, Control Center and console pages
against simulated parties instead of the real ones. A Control Center started with
`racecast --simulation ui` passes the mode on to its Start event, Stop event and
Takeover buttons, and shows a SIMULATION badge under its title while the mode is on.

A rehearsal needs the simulated parties as well: the event-sim tool under
`tools/event-sim/` in a source checkout of the repository provides them. The tool does
not ship in the release package, and without its endpoints simulation mode refuses to
start.

- Event start, stop and takeover do not launch OBS, Discord or Companion and do not
  touch Tailscale or the Funnel. Each step prints `skipped (simulation)` in the job log,
  and the readiness report lists those rows as INFO.
- The relay leaves the machine alone: it does not block idle sleep, does not read OBS's
  own log for A/V sync and does not refresh cookies from a browser. `racecast cookies`
  exports nothing either. The Control Center's
  log viewer shows no OBS or Companion log.
- Every external endpoint comes from a loopback variable. An endpoint that is unset is
  off, it never falls back to the real one:

  | Variable | Stands in for | Required |
  |---|---|---|
  | `RACECAST_SIM_SHEET_URL` | `https://docs.google.com/spreadsheets/d/<SHEET_ID>`; tabs are read from `<url>/gviz/tq?tqx=out:csv&sheet=<Tab>` | yes |
  | `RACECAST_SIM_STREAM_BIN` | a directory holding stand-ins for `yt-dlp` and `streamlink` (`.exe` on Windows); racecast starts them by their path there, never a `yt-dlp` found elsewhere | yes |
  | `RACECAST_SIM_OBS_WS` | the OBS WebSocket, as `ws://127.0.0.1:<port>` | no |
  | `RACECAST_SIM_OBS_WS_PASSWORD` | that WebSocket's password, when the OBS behind it requires one | no |
  | `RACECAST_SIM_RTMP` | the stream target OBS gets when a Part starts, as `rtmp://127.0.0.1:<port>/<app>`, in place of the Channel tab's platform | no |
  | `RACECAST_SIM_SHEET_PUSH_URL` | the league `SHEET_PUSH_URL` | no |
  | `RACECAST_SIM_DISCORD_WEBHOOK_URL` | the league `DISCORD_WEBHOOK_URL` | no |
  | `RACECAST_SIM_LEAGUE_SERVICE_URL` / `RACECAST_SIM_LEAGUE_SERVICE_KEY` | the league `LEAGUE_SERVICE_URL` and its key (`http://` on loopback is allowed here only) | no |
  | `RACECAST_SIM_BROADCAST_CHAT_URL` | `https://www.youtube.com`, the origin the broadcast chat reader reads a live chat from; unset = the reader is off | no |
  | `RACECAST_SIM_RELAY_PORT` | the relay control port 8088 on `127.0.0.1`, as a port number | yes |
  | `RACECAST_SIM_FEED_PORTS` | the relay feed ports 53001-53003 (Feed A, Feed B, POV), as three port numbers separated by commas | yes |

  Each value must point at `127.0.0.1` or `localhost`, and it replaces the league value
  whichever file or shell set that. The relay, every `racecast` command and the Control
  Center use `RACECAST_SIM_RELAY_PORT`, so a rehearsal never reaches a live relay on 8088.
  Every relay start uses the `RACECAST_SIM_FEED_PORTS` instead of 53001-53003, and the OBS
  feed sources have to point at them. The static streams do not start in simulation
  mode. A missing or invalid port refuses to start. The Control Center's Driver invite and Public timing
  rows show loopback links in simulation mode.
- Off in simulation mode: the league's Discord login and voice channel, the timing
  host, the Director's Companion buttons, the update check, Driver Radio's cloud speech
  (the Google text-to-speech and speech-to-text keys are blanked), the AI agent CLIs
  (analysis, Race Engineer and Live AI answers) and every model download.
- The racecast Python processes (CLI, Control Center, relay, the scripts they start and
  the Driver Radio workers) refuse any connection that is not loopback. External programs
  such as ffmpeg, the stream stand-ins and the local speech models are outside that
  guard and get no network endpoint from racecast.
- A simulation relay and a live relay never replace each other: `relay start` and
  `event start` refuse while the other kind runs from the same installation, whatever its
  port, and a simulated `relay stop` or `event stop` refuses a live relay. Stop the other
  one first. In simulation, `freeport` and the Control Center's Kill relay only stop this
  installation's own simulation relay; a process on a port that they cannot prove is
  theirs is left alone.
- The relay's default `--bind auto` binds `127.0.0.1` only, so a rehearsal relay is
  never reachable on the tailnet. The one local exception is read-only: the relay and
  the Control Center status rows still run `tailscale status`/`tailscale ip` to read
  this machine's state, and never change it.
- A Schedule cell may name a simulated stream as `sim://<name>`; outside simulation
  mode that value is invalid.
- The mode runs on the `demo` profile or on a profile whose `profile.env` sets
  `SIMULATION=1`. Any other profile needs `--force` in the global position,
  `racecast --simulation --force <command>`, because the run writes that profile's
  runtime state (driver codes, chat, timing). The processes it starts inherit the pass
  for that one profile, and only while the forcing command, the Control Center or the
  relay it started runs; a
  `RACECAST_SIM_FORCE` from the machine `.env` or a shell export does not count. A command's own `--force`
  (`event start --force` skips the pre-flight gate) keeps its usual meaning and does not
  override the profile check.

## Before you go live

Plan **about 30 minutes** for these steps before the broadcast slot. Do them from
the Control Center; the CLI alternative is in italics.

1. **Pick the league.** Confirm the active league in the sidebar; if this machine
   serves several leagues, switch in the **Profile** view. Every following step acts
   on the active league. *CLI: `racecast profile use <name>`.*
2. **Update the tool.** The Control Center flags an available update in the
   sidebar. Apply it (skip if the team froze the version for the event).
   *CLI: `racecast update`.*
3. **Reboot** the PC (frees memory) and close heavy apps.
4. **Tools up to date?** Outdated tools are the #1 cause of a feed not starting, so
   **Tools → Update all** belongs before every event. Do it with some lead time and pull a test
   stream afterwards, since a new version can bring a problem of its own. The producer picks the day.
   *CLI: `racecast install-tools --update`* (manual: `brew upgrade streamlink yt-dlp` on
   macOS/Linux · `winget upgrade yt-dlp.yt-dlp Streamlink.Streamlink` on Windows).
5. **General Settings → Cookies → Refresh**. Pick the browser and log in to YouTube in it first.
   If any stint uses a gated Twitch feed, also refresh the Twitch login:
   *CLI: `racecast cookies firefox` (YouTube, required) and
   `racecast cookies twitch firefox` (Twitch, if needed).*
6. **Refresh the intro/outro clips** (only if their URLs changed): **Profile →
   Assets → Media → Download**: pulls the URLs from the Sheet **Assets** tab into the active
   profile's `runtime/<profile>/media/intro.mp4` / `outro.mp4`. *CLI: `racecast media`.*
7. **Refresh the graphics:** **Profile → Assets → Graphics → Download**: pulls every graphic
   from the Sheet **Assets** tab into the active profile's `runtime/<profile>/graphics/`
   (Standings, Schedule, Race/Quali Results, the three weather overlays, Standby, …). Run
   it whenever the sheet graphics changed. The **weather** graphics are then available as
   full-screen toggles during the race (see [Director guide](Director)). *CLI: `racecast graphics`.*
8. **Refresh the brand logos** (only if the league uses per-team logo overrides):
   **Profile → Assets → Brands → Download**: pulls the per-league logo overrides from the Sheet
   **Brands** tab into the active profile's `runtime/<profile>/brands/`, where they win
   over the bundled defaults on the HUD. Run it whenever the Brands tab changed. *CLI:
   `racecast brands`.*
9. **Preflight → Run**, fix anything it flags. *CLI: `racecast preflight`.*
10. **Home → Start event** brings up Tailscale, Discord, the relay, OBS and
   Companion in one go. If Tailscale's backend is stopped, this connects it
   automatically: no click in the Tailscale GUI needed. (Or start them individually
   from **Relay** and **Apps**.) Confirm each live feed shows up in OBS. *CLI:
   `racecast event start`, or `racecast relay start` then `racecast companion start`.*
11. On the **Home** dashboard, make sure **Companion** is connected and a director
   can reach the Web Buttons page (`http://<producer-tailscale-ip>:8000/tablet`) (first-time directors:
   [Director setup](Director-Setup)).
12. **Enter the league's stream key** in OBS (**Settings → Stream**). Only without a
   Producer tab: with one, the director's **Start Part** sets the key and starts the
   stream (see [Broadcast Parts](#broadcast-parts-director-panel)).

## Go live

Start OBS on the **Standby** scene, then click **Start Streaming**, or leave that to the
director's **Start Part** when the league has a Producer tab. From here the
**director runs the show**: you just keep an eye on the machine. The director opens with
the **Intro**: pressing **INTRO** (Companion) plays the looping intro clip with its own
audio. When the field is ready they cut into the race look (**STINT A** / **Splitscreen**).

**You should now see:** OBS sitting on **Standby** with the stream running,
the **Start Streaming** button now reads **Stop Streaming**.

## The director panel (remote control)

Directors without a Stream Deck, or anyone on a tablet, can drive the same
show from the **director panel** the relay serves at
`http://<producer-tailscale-ip>:8088/panel` (`racecast event start` prints both
director URLs ready to forward; first-time directors:
[Director setup](Director-Setup)).

![Director panel](images/director-panel.png)

The page is a fixed frame: topic navigation on the left, a live column with the
program preview, the PGM keys, the transition and **ARM**/**NEXT**, the picked area in
the middle and both chats on the right ([layout](Director#the-director-panel)). Its
busses mirror the Companion pages, so the Stream Deck and the panel share one muscle
memory:

| Bus | What it does |
|---|---|
| **PGM** | one-press program switches (scene + feed visibility + mutes), one per scene ([Scene macros](Director#scene-macros)). STINT (the on-air feed), SPLIT, INTERVIEW, STANDBY, INTRO, OUTRO, TRAILER, INTERMISSION, RED FLAG. SPLIT also sets Race Control to *Driver Swaps*, STINT clears it, and RED FLAG toggles the Standby Cover together with the *Red Flag* message ([Director guide](Director#the-companion-web-buttons-board)); these Race Control writes need the sheet-write webhook |
| **ARM / NEXT** (live column) | ARM pulls the off-air feed (manual arm only; with auto-arm it runs warm by itself); NEXT is the driver change: cuts back to Stint and clears Race Control with the cut |
| **FEEDS** (Troubleshoot) | relay control: per-feed ARM/STOP (manual arm only), feed reloads, POV reload/stop, FEEDS → STINT… |
| **HUD** | the Stint HUD label, Streamer, Session and Race Control dropdowns: changes show on the HUD immediately and are written back to the Setup tab ([Director guide](Director)) |
| **Overlays** | picture-in-picture toggles (POV; solo also webcam and telemetry), then LIVE TIMING, the full-screen timing table, see [Live timing on air](Director#live-timing-on-air) |
| **Raw scenes** (Troubleshoot) | scene switches that leave the audio as it is |
| **GFX** | graphics toggles (HUD, Standings, Schedule, results, weather, covers) |
| **TIMER** | the race timer (see [Race Timer](Race-Timer)) |
| **AUDIO** | per-input dB sliders, 0 dB reset and mutes |
| **Schedule** | one collapsible, mode-aware editor. Its header shows the mode (**RACE** / **QUALIFYING**) and a single **switch → QUALIFYING / RACE** button. Race mode: per-stint Streamer + Stint label dropdowns + URL (rows live on a feed marked A/B); qualifying mode: one row per segment, alternating Feed A and B like stints. The **POV** URL row shows in both modes. Saves write the sheet; feeds pick changes up on RELOAD/NEXT; on handover the on-air row's Streamer + Stint label auto-fill the HUD. Bring the stack up already in qualifying with `racecast event start --qualifying` ([Director guide](Director#director-panel-qualifying)) |

The status strip at the top shows what is on air, which stint each feed
carries, the POV state and the race timer. **Every control works relay-only**,
scenes, sources and audio included: the panel calls the relay, and the relay
drives the producer's local OBS, so the director needs **no OBS IP, port or
password**. HUD and URLs additionally need the sheet-write webhook (see
[Sheet-Webhook](Sheet-Webhook); without it they are display-only). Because the
panel holds no OBS credential, it also works in full over the public Funnel at
`/console/panel`: see [Remote access](Remote-access).

> **The HUD/PGM "Race Control" here is the on-screen banner** (the `RED FLAG` /
> `Driver Swaps` overlay message, written to the Setup tab), **not** the
> [Race Control desk](Console#race-control-desk) crew role. Same name, different things:
> the banner's dropdown is director-only; the desk sets it through its own
> `RED FLAG` and its HUD message control.

**Ports at a glance** (the producer's machine; directors just open the links above):

| Port | Surface |
|---|---|
| `8088` | the relay: Director Panel (`/panel`), HUD (`/hud`), `/console`, timer/chat APIs |
| `8000` | Companion: Web Buttons (`/tablet`) |
| `4455` | OBS-WebSocket (local only: never funnelled; the relay uses it to drive OBS) |
| `8089` | the Control Center (`racecast-ui`, local only) |

All ports, the feeds included: [Architecture](Architecture#ports-at-a-glance).

### Broadcast Parts (Director Panel)

Long races are split into **Parts** (each a separate YouTube broadcast with its
own stream key, from the Sheet **Producer** tab). The Director Panel drives them,
no producer machine access needed:

1. `racecast event start` resets to **Part 1** (offline). Recovery after a mid-event
   restart: a plain Start event on an event that was not stopped continues it
   ([new or continued event](Driver-Telemetry#new-event-or-continued-event)): it
   resumes the Part and the race stint the relay last had on air and keeps the driver
   codes and the timing link. `racecast event start --part N` or `--stint N` sets
   one of them by hand; the other is still resumed. After an upgrade, the first
   continued event resumes Part 1, since the older Part pointer has no mode.
   A relay restart alone (`racecast relay restart`, the Control Center's relay
   **Restart**) keeps the Part and comes back on the race stint that was on air, or in
   qualifying mode when the relay ran in it.
2. In the panel, click **Start Part N** → type the confirmation phrase
   (`START PART N`) → the relay sets that Part's stream key and goes live.
3. **End Part N** (type `END PART N`) stops the broadcast. If a next Part exists the
   panel offers **Start Part N+1**; the last (or only) Part also stops the event, like
   Stop event.

Every go-live / end requires the typed phrase, a stray tap can't change the live
state. A league with no Producer tab keeps the plain **GO LIVE** button.

## During the race: driver changes

About every two hours the driver/commentator changes. Two feeds take turns so the picture
on air never drops:

```mermaid
flowchart LR
  subgraph nowair["On air"]
    F1["Feed A<br/>current commentator"]
  end
  subgraph ready["Getting ready"]
    F2["Feed B<br/>next commentator"]
  end
  F1 -->|"driver change: press Feeds Next"| F2
  F2 -.->|"next change, roles swap"| F1
```

At each change the director waits for the incoming feed to be *serving*. With auto-arm
(the default) it pulls as soon as its link is in the Schedule; with manual arm the
director **arms the incoming feed** a few minutes ahead (**ARM** in the panel's live
column). Then the director cuts to **Splitscreen** (the combo sets **Race Control** to *Driver Swaps*
with it), then, with the incoming feed warm, presses **Feeds Next**. The relay hands
the feed over, cuts the program back to **Stint** on the incoming feed for you (no
**STINT A/B** press needed), **clearing Race Control** with the cut, sets the HUD's
**Stint** label and **Streamer** from the on-air **Schedule row** automatically (sourced
from the Configuration vocab; a blank or off-vocab row leaves the field as-is), and moves
the outgoing feed on to the stint after next. With manual arm it **stops the outgoing
feed's pull**, so only one commentator stream is pulled at a time.
This is the **same workflow whether you produce in the cloud or at home**: the director
arms then cuts, everywhere.
The panel's **HUD row** provides the Stint / Streamer / Race Control dropdowns
as a live correction (the next handover re-asserts the schedule's values); editing
the sheet's Setup tab directly is the equivalent fallback.
Full step-by-step: [Director guide](Director#at-a-driver-change). (Why two feeds:
[Relay: how the feeds work](Relay-Mode).)

## During the race: driver POV (optional)

The director can show a driver's stream as a small PiP in the Stint scene. It needs a
**few minutes of lead time**, the driver goes live, the URL goes into the sheet, the
director presses **POV Reload**, and only once the relay reports the pull as `serving`
is there a picture to show. The director drives all of it; on the producer side nothing
is needed beyond the relay already running. Steps and timing:
[Director guide](Director#showing-a-driver-pov-plan-ahead).

## Producer handover (12h/24h multi-part events)

Long events are split into broadcast parts run by different producers, each on
their own machine with their own stream key. Viewers follow via the channel's
end-of-stream redirect; plan a few minutes of deliberate overlap.

The relay does **not** need the previous producer's Feed A/B order, the
ping-pong works from any starting point. `--stint <N>` puts stint N on
Feed A and preloads stint N+1 on Feed B; from there `/next` works as usual.
Which feed carries which stint may therefore differ between the parts, that
is fine.

1. Incoming producer: on the Control Center **Home**, type the stint into the
   field next to **Start event** and press it (*CLI: `racecast event start --stint <N>`*).
   N is the stint **on air right now** (1-based, from the schedule sheet / Discord).
   The **outgoing producer's** panel status strip (or their `/status`) shows the
   stint each feed carries and which is on air: anyone with that panel open can
   read N off it. Taking over right at a stint change (e.g. a part boundary like
   "end of stint 3"): pass the stint that is starting.
2. Verify Feed A shows the expected commentator (`/status` or the OBS
   preview).
3. Start your OBS stream with this part's stream key, the overlap begins.
4. Share your panel/tablet URLs with the directors (`racecast event start` prints
   them: just forward).
5. Outgoing producer: stop the stream (the YouTube redirect takes over), then
   `racecast event stop`.

> **Taking over without a Tailscale account?** If the incoming producer is **not** on
> the tailnet, they can still pull the handover state over the outgoing producer's public
> Funnel: `racecast event takeover <A-magicdns-host> --funnel [--stint N]`. It reads A's
> on-air stint, chat and revocations over `/console` (authenticated with the shared league
> `CONSOLE_SECRET`) and brings the station up at that stint. Feed stream URLs never leave
> A's tailnet. The tailnet form `racecast event takeover <A-tailscale-ip>` is unchanged.
> Details: [Remote access](Remote-access#producer-takeover-over-the-funnel).

> **A local stint cannot be taken over.** A Schedule row marked `local:` is read from the
> outgoing producer's own capture card ([local capture stint](Relay-Mode#local-capture-stint)).
> That picture exists only on that machine: if it dies during the local stint, the stint
> goes down with it and no successor can pull it again. On the incoming machine the same
> row means *its* capture card; without `RACECAST_CAPTURE` in its `.env` the feed stays
> idle with *local capture: RACECAST_CAPTURE is not set in .env*. This is a deliberate
> limit of the local setup, not a takeover fault.

> **Takeover announcement.** A `racecast event takeover` posts a **Discord** alert (with an
> `@here` ping) naming the incoming and outgoing producer and the stint, and drops a
> **takeover** marker on the [Health Monitor](Health-Monitor#events) timeline of the
> incoming machine. Producer names come from the league Sheet's **`Producer`** tab
> (`Part | Producer | MagicDNS`): each machine reverse-resolves its own MagicDNS name to a
> display name, falling back to the hostname when the tab has no matching row. The same
> mechanism also posts a Discord alert + Health-Monitor marker when **OBS starts or stops
> streaming**.

Typo, or forgot `--stint`? Fix it **before going live**:
`http://127.0.0.1:8088/set/stint/<N>` repositions both feeds. Like the other
`/set` endpoints it tears a running feed off its stream, not for mid-program
use.

**Same producer runs the next part:** just stop the OBS stream and start it
again with the next part's stream key: the relay keeps running, no `--stint`
needed.

## Interviews (at the end)

Interviews run at the very end over Discord voice. The producer who is on air for the last
part must **join the Discord "Interviews" voice channel personally, before race end**, the
OBS audio is captured from your local Discord, so the director can't join for you. You stay
muted until the director cuts to the Interview scene, so joining early is harmless. (On
12 h / 24 h events only the final-part producer does this.)

The conversation itself is moderated from **inside the voice channel** by one of its
participants: usually the streamer of the final stint. The director can take that
role, but does not have to.

## Outro &amp; wrap up

When the interviews and the on-air wrap-up are done, the director presses **OUTRO**, the
looping outro clip plays (with its own audio) and stays on air. After that you can **Stop
Streaming** in OBS at any time, then wind everything down with **Stop event**
(`racecast event stop`). With a Producer tab, the director's final **End Part** stops the
stream and runs Stop event for you. Stop event also writes the post-event report and
sends it to the league's Discord channel, `--no-report` skips that. It also writes the
[race review](Driver-Telemetry#race-review), the stewards' file with the standings, lap
times and decisions of the whole event, and copies the review into the league's shared
folder when the Profile view sets one. (`Ctrl+C` only applies to the foreground `racecast relay run`
debug mode: the normal relay runs as a background service.)

---

Something looks wrong? → [If something goes wrong](If-something-goes-wrong).
