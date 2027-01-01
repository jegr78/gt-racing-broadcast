# If something goes wrong

Problem → fix. When in doubt, run `racecast preflight` first, it catches
most setup problems (tools, ports, cookies) before they bite you live.

## A feed won't show

| Problem | Fix |
|---------|-----|
| Feed says *"Sign in to confirm you're not a bot"* | Refresh cookies (`racecast cookies firefox`) and make sure **deno** is installed, the feeds need both. |
| Feed says *"Requested format is not available … the YouTube cookie jar has no login"* | The cookie jar was exported from a browser that is not logged in to YouTube, so yt-dlp finds no playable format. Log in to YouTube in that browser and re-run `racecast cookies firefox`. The relay also logs this as a WARNING when it starts. Without the cookie hint, a *(live_status post_live)* or *(live_status was_live)* suffix means the broadcast has ended. |
| Cookie export from Chrome/Edge/Brave says FAILED | On **Windows** these browsers cannot be exported at all, their cookies are app-bound encrypted (Chrome 127+). Log into YouTube in **Firefox** and run `racecast cookies firefox` (works even while Firefox is running). On macOS/Linux: close the browser completely first, it locks its cookie database while running, then re-run. |
| A feed just won't appear | First: is the commentator actually live right now? If their stream is live but the feed stays *connecting* or its log shows `403 Forbidden`, see [Keep the broadcast up when a feed fails mid-event](#keep-the-broadcast-up-when-a-feed-fails-mid-event). Update the tools before an event, not while it runs: see [Run an event](Run-an-event). |
| A feed shows a still picture for a moment after a cut to the Splitscreen or the Stint | That is the feed's **cover**: OBS needs about a second to open a feed source, and the relay covers that second with a current still of the same feed instead of black. It lowers itself once OBS plays the feed. If it ever stays up while the feed plays, check `/status` → `feeds.<X>.cover` and the relay log; `RACECAST_FEED_COVERS=0` in `.env` switches covers off after a relay restart. |
| The relay log says the feed covers are missing | The relay creates the image sources `Feed A Cover` and `Feed B Cover` in the Stint and Splitscreen scenes itself, directly above the feeds. It cannot when OBS is not running or the scenes have no `Feed A`/`Feed B` item; it retries every 30 s, and nothing else is affected. |
| Nothing happens when you open a feed's address in a browser | That's normal: each feed serves only OBS, not browsers. Not a fault. |
| A feed stays *connecting* and its log says *"Address already in use"* | A stale/orphaned process is holding that feed port. Run `racecast freeport` (or **Free feed ports** in the Control Center's Relay view) to clear ports 53001–53003, then start the relay. It refuses to touch a *running* relay/streams, so it's safe to run anytime. |
| The handover didn't switch feeds | Press **NEXT** (**Feeds Next**) once, when the next feed is `serving`. It cuts to the Stint scene with the new feed by itself; you do not cut first. While the feed is still *connecting* NEXT changes nothing. |
| POV PiP is black after **POV Toggle** | Shown too early: the pull wasn't ready yet. Open `http://<producer-tailscale-ip>:8088/status`: the `pov` block must say `serving` (`connecting` = still resolving, or the driver isn't live yet, the relay retries every 15 s on its own). Hide the PiP, wait for `serving`, toggle again. Full timing: [Director guide](Director#showing-a-driver-pov-plan-ahead). |
| `racecast update` says binaries are still building | The release was just cut and CI is still uploading: retry in a few minutes. |
| `racecast update` says it *could not read whether OBS is streaming* | The update restarts the relay, so it must be sure nothing is on air. Close OBS, or enable its WebSocket server and check the password in the Control Center, then run the update again. |
| The Control Center did not come back after an update | It waits up to 30 minutes for a running AI analysis. `runtime/logs/update.log` names the reason; quit the Control Center and open it again. |

## Keep the broadcast up when a feed fails mid-event

The single most important rule: **never restart the whole relay to fix one feed.**
Feed A (on air) and Feed B (preparing the next stint) are independent, a dead Feed B
does not touch what is on air. You have time. A panic relay-restart took down the first
live production that the failing feed alone would not have.

**What you control is the producer side, not the streamer.** You usually cannot tell a
commentator to switch platform or change their encoder, and a spare stream rarely
exists, so those are not real contingencies. The realistic levers are all on your side:

1. **Leave the on-air feed alone.** It keeps serving regardless of the other feed's state.
2. **Give the stuck feed time.** The relay re-resolves and retries on its own (escalating
   backoff). A transient YouTube hiccup often clears within a minute or two with no action.
3. **Reload, don't restart.** Press **Feeds Reload** (panel) / hit `/reload`: it re-reads
   the schedule and re-resolves the stuck feed *without* disturbing the on-air feed.
   A whole-relay restart is almost never the right move.
4. **Cut to Standby for dead air.** If a stint genuinely cannot be pulled, switch OBS to
   your **Standby** scene instead of showing a frozen/black feed, that keeps the stream
   alive and buys time. Hold the previous commentator longer if they are willing.
5. **Last resort: relay really wedged.** Only if the relay *process* itself is
   unresponsive: `racecast relay restart`. A relay that still answers comes back on the race stint that was on air (in
   qualifying: in qualifying mode). One that no longer answers resumes them only while an
   event runs (Start event pressed, Stop event not yet), from the event's record;
   otherwise it starts at stint 1, and `--stint <N>` sets the stint by hand. The running race comes back with it: distances, pit stops, drivers and lobbies, as the [driver race](Driver-Telemetry#new-event-or-continued-event) describes. With manual arm (General Settings → Feeds) the feeds start stopped until you arm them. If the restart then reports **control port 8088 already
   in use**, run `racecast freeport 8088`, then `racecast relay start`. (Free the feed
   ports separately with `racecast freeport`.)

> You cannot always rescue one specific feed in the moment, but you can always keep the
> rest of the broadcast on air. Decide fast: rescue, or route around it.

### A feed loads in testing but 403s live (YouTube)

Symptom: the feed resolves, then the log shows `403 Client Error: Forbidden` on every
attempt: on a stream that worked in your tests. This is a YouTube-side rejection, **not**
a network or bandwidth problem (a Twitch feed on the same line is unaffected, because it
never goes through yt-dlp).

- **Check the tools.** They should be current before every event, updated with enough lead time
  to pull a test stream afterwards. A `yt-dlp` version change minutes before going live once
  turned a working YouTube path into a wall of 403s.
- **For a stream you control yourself** (e.g. your own backup re-stream from a second PC):
  a **1080p60** source forces YouTube's `itag 301` live manifest, the most fragile
  rendition. Set that encoder to **1080p30 or 720p** to avoid it. This lever only applies
  to *your own* source: you cannot impose it on a guest commentator.
- Confirm cookies are fresh (`racecast cookies firefox`); a stale jar fails YouTube
  specifically. (The relay now hands streamlink the same User-Agent + cookies yt-dlp used,
  which closes the most common cause of this 403, but the freeze rule above still stands.)
- **`preflight` says the cookie age "cannot be judged".** The age comes from a stamp
  written when you export, because `yt-dlp` rewrites the jar itself on every resolve and
  its file date would only ever show the last handover. A jar exported before this
  existed has no stamp. Run `racecast cookies firefox` once and the warning goes.

## The HUD / overlay is blank or stale

| Problem | Fix |
|---------|-----|
| HUD is blank in OBS | The relay draws the HUD: make sure it's running (`racecast relay start`). |
| **ARM64 Linux:** OBS has **no "Browser" source type** (can't add the HUD at all) | The distro OBS ships without it and no prebuilt one exists for `aarch64`. Run **`racecast obs-browser`** once to build & install it. [Details](OBS-Setup). |
| **ARM64 Linux / VM:** Browser Source stays black or OBS crashes on it | No-GPU host: CEF's GPU subprocess can't open a DRM render node. Turn off **OBS → Settings → Advanced → Browser Source Hardware Acceleration**. |
| HUD text isn't updating | It updates within a few seconds. Check you're editing the **Overlay** tab of the sheet and that the sheet is still shared. |
| A flag or team logo is missing | The image file's name must match the text in the sheet (lowercase, spaces become `-`). Run `python3 tools/fetch-flags.py` to fetch any missing flags. Full detail: [OBS & scenes](OBS-Setup). |

## The director can't connect

| Problem | Fix |
|---------|-----|
| First triage | Director-side checks (right `/console` link, Funnel on, Tailscale app for the tailnet path) are on [Director setup → If you cannot connect](Director-Setup#if-you-cannot-connect): have the director run through those while you check below. The director never enters an OBS password; the relay holds it. |
| Director can't reach the buttons | Run `racecast tailscale status`, the process icon alone says nothing about being connected; the backend must be `Running`. If it shows `Stopped`, run `racecast tailscale up` first. Then check: Tailscale connected on both machines? Companion running with **GUI Interface = All Interfaces**? Using the **Tailscale** address (`100.x.y.z`), not a local one? |
| **Linux:** Connect says `Access denied: prefs write access denied` | `tailscale up`/`down` need root. Run **once**: `sudo tailscale set --operator=$USER`: afterwards the Control Center Connect/Disconnect buttons work without `sudo`. |
| **Linux:** status says `NeedsLogin` / Connect says *logged out* | There's no Tailscale app to "open" on Linux, sign in from a terminal: `sudo tailscale up`, then open the printed `https://login.tailscale.com/…` URL in a browser (one-time). See [Set up the broadcast PC → step 8](Set-up-the-broadcast-PC#8-connect-remote-directors-tailscale). |
| Buttons load but OBS shows disconnected | OBS open with the WebSocket server on (port `4455`) and the **same password** entered in Companion? |

## No Discord audio (interviews)

| Problem | Fix |
|---------|-----|
| No interview audio | Discord must run **windowed** (not fullscreen), and the producer must have **joined the voice channel locally**. |
| Discord source dead after switching machine/OS | `racecast setup` localizes the capture source per OS (macOS *App Audio Capture* · Windows *Application Audio Capture* on `Discord.exe` · Linux [PipeWire Audio Capture plugin](https://obsproject.com/forum/resources/pipewire-audio-capture.1458/)): re-run `racecast setup` and re-import. |
| **Linux:** no *Discord Audio Capture* / OBS has no PipeWire Application Capture source type | That plugin is **not** part of OBS core, install it for your distro/OBS first (packaging varies). The upstream way: extract the latest `linux-pipewire-audio-*.tar.gz` from the [plugin's releases](https://obsproject.com/forum/resources/pipewire-audio-capture.1458/) into `~/.config/obs-studio/plugins/`, then restart OBS. Sandboxed OBS (Flatpak/Snap) needs extra steps. |
| Interview audio doubled / echo | Capture Discord only through that audio-capture source, not *also* via desktop audio. |
| **ARM64 / no native Discord:** audio is silent or the capture source shows no target | Interview audio is captured from **Discord-web in a browser** on this platform. Make sure the browser is the one named by `RACECAST_DISCORD_WEB_BROWSER` (default Firefox), that Discord-web is open and in the voice channel, and that the **Discord Audio Capture** source's *TargetName* matches the browser's PipeWire node (check it in OBS → the source's properties). If still silent, try the other match (`RACECAST_DISCORD_WEB_BROWSER=Chromium`) or confirm the `obs-pipewire-audio-capture` plugin is installed. |

## The picture falls behind live

This is the runbook for a program that plays **later and later** behind the commentator's
stream: slow picture, stuttering, distorted sound. It matters most when the producer
machine runs remote (a [Linux producer](Linux-Producer)) with nobody in front of it, because
then everything below happens from the Director Panel.

### What a backlog is

The relay holds every feed about **3 s** behind its live edge on purpose, a reserve that
absorbs short gaps in the source (`RACECAST_FEED_PREBUFFER_S`). When OBS takes the feed
in slower than real time, usually because the producer machine cannot render the program
fast enough, the rest piles up in front of OBS. That pile is the **backlog**. It only
grows while the cause lasts, and the audience sees the picture drift further behind.

### Where it shows

| Where | What you see |
|---|---|
| Director Panel header | The **BEHIND LIVE** pill, e.g. `A 12.4 s`; amber once OBS is more than 5 s beyond the reserve (`RACECAST_FEED_BACKLOG_WARN_S`). See [Status strip and feed health](Director#status-strip-and-feed-health). |
| Health pill | A yellow line, e.g. `Feed A output 12 s behind live. OBS reads slower than real time; RESET A → LIVE drops it with a short black dropout`. The POV line names no control, because POV has no reset. |
| Commentator Cockpit | `Program is 12 s behind live. The delay is on the producer side, not your stream.` |
| Discord | **Nothing, on its own.** The backlog is uncalibrated, so it never pages. See [Escalation on a remote machine](#escalation-on-a-remote-machine). |
| Afterwards | The [Health Monitor](Health-Monitor#output-backlog) chart and the post-event report's backlog finding. |

### What to do

1. **Drop it with RESET.** **RESET A → LIVE** / **RESET B → LIVE** makes OBS reconnect to
   that feed at the 3 s reserve. The button shows the cost before you press it
   (`discards 12 s backlog`), and the audience sees a short black dropout. Details:
   [Dropping a backlog](Director#dropping-a-backlog).
2. **Watch whether it comes back.** A reset removes the backlog, not its cause. If the
   pill climbs again, the producer machine cannot keep up with the program.
3. **Know what a handover does.** At every stint change the incoming feed starts fresh
   at the reserve, so a backlog clears there by itself. A session without handovers
   (qualifying, solo) keeps it until someone resets.
4. **Check the machine before the next event.** `racecast obs benchmark` measures
   whether it keeps real time; see
   [Can this machine keep up?](Set-up-the-broadcast-PC#can-this-machine-keep-up-the-obs-benchmark).

The health line does not suggest **ROBUST** (720p) for a backlog. Whether 720p gives a
slow machine back enough render time is not measured yet, and a step-down buys delay of
its own: for YouTube, ROBUST starts two segments (about 10 s) further behind the live
edge than full quality, and it stays that far back for as long as the feed runs on
ROBUST. That distance is upstream of the relay, so no button here shortens it. The
restart itself needs nothing from you, because the relay reconnects OBS afterwards by
itself (next table).

### What the relay does on its own, and what it leaves to you

| Automation | Acts on | Leaves alone |
|---|---|---|
| Auto OBS rebuild | A **frozen** picture (OBS stops advancing the feed). Stands down after three rebuilds that did not help, with a **RE-ARM** button. See [Automatic OBS rebuild](Director#through-the-broadcast-scene--hud-cues). | A picture that plays, however late. |
| Rejoin after a restart | Any restart of a feed OBS still holds: **RELOAD**, a quality change, `FEEDS → STINT…` onto the on-air feed, and a pull that died on its own. The relay waits for the new connection's first burst to arrive, then rebuilds the OBS source, so the picture resumes near the live edge instead of at the burst's start. It costs the same short black dropout as a RESET, and you do not press anything. | The stint handover. OBS has already let go of the off-air feed, so there is nothing to rebuild and the swap shows no dropout. |
| Auto step-down to ROBUST | A **source** that keeps dropping (two dead serves at full quality). | A slow producer machine. |
| Standby cover and auto-failover | An on-air feed whose source is offline, not live yet or ended, or that stays down. | Everything that still delivers a picture. |

Nothing resets a feed because of a backlog. Shedding one is always a jump forward, and a
jump is a black dropout. The relay leaves that trade to the director, with the price on
the button.

### Why it cannot catch up the way YouTube or Twitch does

A YouTube or Twitch player stacks buffers too, aiming a little behind the live edge. The
difference is that the player owns both its playback clock and its download. When it
falls behind it can skip to the live edge, play slightly faster, or switch to a lower
quality until its buffer recovers.

racecast hands OBS a plain byte stream. OBS plays it at its own clock and has no catch-up
mode. A skip forward in that stream is not a seek: the decoder loses its place, and the
audience sees black. Playing faster is no way out either: the setting sits on the OBS
source, and changing it rebuilds the source, which is the same dropout, and a machine
that already renders too slowly cannot play faster anyway. So the remedy here is to
keep a backlog from building, and to drop one only when a director decides the dropout
is worth it.

### Escalation on a remote machine

- **Discord** posts go out only while an event runs, from `event start` or `event takeover`
  to `event stop`. An event nobody stopped counts as over after 36 hours. A relay started
  on its own posts nothing.
- **Discord** gets an `@here` post whenever the overall health **level** changes, from
  green to yellow (DEGRADED), to red (CRITICAL), or back. The post lists every current
  reason, so a backlog line rides along when something else changes the level, but a
  backlog alone never triggers one. `Feed A rebuild ineffective: …` does trigger one,
  and it is the usual sign that the producer machine is overloaded. Three events post
  their own `@here` outside the health level: an auto-failover to Intermission, a feed
  that keeps dropping and recovering (three times in 5 minutes), and an automatic
  step-down to ROBUST.
  After the final Part is deliberately ended, health-change pings stop while the
  report and service teardown finish. The stream-stop announcement remains, without
  `@here`; a refused stop or an unexpected off-air transition still raises an alert.
- **The Director Panel** is where the decision is made: the BEHIND LIVE pill, the health
  pill with the next step, the RESET cost, and the feed-health area with **RE-ARM**.
- **The [Health Monitor](Health-Monitor)** answers what happened afterwards: the backlog
  per feed over time, OBS render time and frame rate, and the incident list. It is
  reachable over the Funnel at `/console/health-monitor` by anyone signed in to the
  [Console](Console).

## Everything is laggy

| Problem | Fix |
|---------|-----|
| General lag / stutter | Memory is the usual limit (16 GB): **reboot before the event**, close other apps, run preflight. Make sure OBS uses your GPU to encode. |

## The "?" help button in the panel/cockpit opens a 404

An older build. The repo rename moved the onboarding decks to
<https://jegr78.github.io/gt-racing-broadcast/>; GitHub redirects repository URLs
permanently but **not** Pages sites, so the link baked into older binaries is dead.
`racecast update` fixes it: self-update itself still works, it goes through the
redirected API. Until then open the decks directly, or use the Control Center, whose
links follow the new name.

---

Deeper diagnostics for developers: [Architecture](Architecture),
[Relay: how the feeds work](Relay-Mode).
