# Director guide

> New here? Start with the visual [Director onboarding deck ↗](https://jegr78.github.io/gt-racing-broadcast/director.html), then come back for the detail below.

You direct the show **from a browser**, no OBS, no software on your machine.
You never touch the producer's PC. Several directors can take turns, and the
producer can also direct locally.

First time? [Director setup](Director-Setup) gets your device connected in
about 5 minutes. From there you have two ways to drive the show:

## Panel or Companion buttons?

Both control the same broadcast. The **director panel** is the primary surface,
one page with every control, plus the Schedule/POV/chat editors, live status and
health warnings; the **Companion buttons** are a hardware-style alternative (the
same layout a Stream Deck uses) for those who prefer large physical buttons. The
practical differences:

| | Director panel (`…:8088/panel`) | Web Buttons (`…:8000/tablet`) |
|---|---|---|
| What it is | one page with everything: program switches, feeds, HUD, graphics, timer, audio, plus live status and health warnings | the big-button board (same layout as a Stream Deck) |
| Needs | nothing beyond the tailnet (or Funnel `/console/panel` link): no OBS IP, port, or password; the relay talks to the producer's local OBS on your behalf | nothing, the OBS connection lives on the producer's machine |
| Strengths | one-tab overview; shows problems early (banners, feed health); works fully over Funnel | muscle memory; very large touch targets |

Asset buttons and previews can use a league's optional Sheet **Alias** instead of
these default names. The tooltip or Companion button editor retains the fixed
asset identity, and clicks keep their original action. Open crew requests keep
the label used when first requested. See [Asset aliases](Sheet-Template#optional-display-aliases)
for setup and refresh behavior.

## The director panel

**Open it the way the producer set you up:**

- **Standard: the Console link.** Open the personal `/console` link the producer sent
  you, sign in with **Discord** (or your personal sign-in link), and tap the
  **Director Panel** card. This works over the internet with **no Tailscale account, IP
  or password**: see [Director setup](Director-Setup) and [the Console launcher](Console).
- **Fallback: direct on the tailnet.** If you joined the producer's tailnet, open
  `http://<producer-tailscale-ip>:8088/panel` directly.

The page is a fixed frame of four columns, so nothing you need on air scrolls away:

- **Navigation** (left): the topic areas. **On air**: Handover, Graphics, HUD,
  Intermission, Cues, Audio. **Operations**: Race, Broadcast, Schedule, Setup,
  Troubleshoot. Each entry carries a
  status dot and a one-line reason, e.g. `stint 4 ready`, `Feed B down`, `stream live`.
  The order is not a procedure; open whichever area you need. The panel remembers the
  last area per browser.
- **Live column**: the program preview with the feed tiles, what is on air, the handover
  keys **ARM** (manual arm only) and **NEXT** side by side, the PGM scene keys, and the overlays beside the
  transition (stacked in solo). Graphic requests from the crew appear here too, under
  what is on air (see below). At 1440x900 every key row fits without scrolling: when
  the column runs short, for example with a pending graphic request while the header
  pills take a second row, the program tile shrinks, down to 40 % of its width.
- **Workspace** (middle): the area you picked. Above it a "next step" line names the
  next handover step from the relay's state: a missing or submitted link for the next
  stint first, then ARM (manual arm only), then the cut. Only the next stint's missing link turns the
  Schedule dot amber. The action log sits below the area.
- **Chat rail** (right): crew chat above the broadcast chat, always visible. Drag the
  divider between them (or focus it and use the arrow keys) to share the height; the
  panel remembers the split.

The header status pills shorten or move to their own row as available space changes,
including when the event title or other header controls grow.

Below 1600 px width the navigation collapses to letters; the `«`/`»` key does the same
on a wide screen. Below 1280 px the chats move into a drawer opened by the **Chats**
button in the header, which also counts unread crew messages. Below 900 px (a phone)
the page becomes one column: live column, navigation, area, chats.

![The director panel: navigation on the left, the live column with program preview, NEXT (and ARM under manual arm), scene, overlay and transition keys, the Handover area in the middle, and the crew and broadcast chats on the right](images/director-panel.png)

Where each bus lives:

| Bus | What's on it |
|---|---|
| **PGM** (live column) | one-press program looks: `STINT`, `SPLIT`, `INTERVIEW`, `STANDBY`, `INTRO`, `OUTRO`, `TRAILER`, `INTERMISSION`, `RED FLAG` (same behavior as the Companion combos below) |
| **FEEDS** (Troubleshoot) | **`ARM A/B` / `STOP A/B`** per feed (manual arm only), per-feed reloads, `RESET A/B → LIVE` (reconnect OBS to one feed, see [Dropping a backlog](#dropping-a-backlog)), POV reload/stop, `FEEDS → STINT…` |
| **HUD** (HUD area) | the Stint label, Streamer, Session and Race Control dropdowns, they update the HUD live and write back to the Setup tab |
| **Intermission** | live Chat visibility in Endurance and Solo, Webcam/Capture in Solo, and **Restore saved defaults**. Reads actual OBS item state and targets Intermission even while another scene is on air. Audio and Program PiP stay unchanged |
| **Overlays** (live column) | picture-in-picture toggles: `POV`; in solo also `WEBCAM` and, for a POV profile, `TELEMETRY`, plus the `REC` recording key (solo POV); then `LIVE TIMING` and, in qualifying mode, `QUALI RESULT`, see [Live timing on air](#live-timing-on-air) |
| **Raw scenes** (Troubleshoot) | scene switches without audio (the audio stays as it is) |
| **TRANS** (live column) | transition selector for the next scene switch. **Cut**, **Fade** (default), or **Stinger** |
| **GFX** (Graphics area) | graphics toggles (HUD, standings, schedule, results, weather, covers) |
| **FLAG GFX** | mutually exclusive flag-status graphic overlays, exactly one active at a time (or none); distinct from the flag-text chip in the HUD |
| **CREW GRAPHIC TAKES** (bottom of the Graphics area) | the live take mode per crew role, **Commentator** and **Race Control**: `OFF` (no takes), `REQUEST` (the crew asks, you take or decline) or `DIRECT` (the crew takes graphics itself). Each key explains its mode on hover. It starts from the league's `GRAPHICS_TAKE` and returns to it when the relay restarts. Changing a mode drops the open requests |
| **TIMER** (HUD area) | the race timer ([Race Timer](Race-Timer)). After **Race start** on the driver desk the relay starts it by itself on the first race lap; **START** stays the manual way. Race start is locked while the timer has started (**RESET** releases it), while the Timer tab was never read (the Sheet answering or your unlock with the timer kept releases it, then START by hand; RESET does not) and once the armed race counts (a new event or a race reset from the tailnet releases it). **Unlock Race start** on your driver desk releases both once at any time, with the timer starting fresh or kept running, until the new race counts ([Race Timer](Race-Timer)) |
| **AUDIO** (Audio area) | per-source dB sliders, 0 dB reset and mutes; includes an **Intermission Music** fader for the music track in the Intermission scene |
| **URLs** (Schedule area) | the editor for the schedule and POV URLs, next to the commentators' link submissions |

The **Handover** area shows the on-air stint, the next stint with its feed state and the
arming mode under both cards (auto-arm: waiting for its link, warming up, running warm;
manual arm: not armed, starting, ready), and the three stints after it: `link ready`, `no link yet`, or a
commentator's pending link submission. One submission shows its link with an **APPROVE**
key; two or more for the same stint point to the Schedule area, where each link is listed. **Setup** holds the
graphics library, **Broadcast** the stream key and the substitution card, and
**Troubleshoot** the raw feed controls, the emergency feed switch, the raw scenes and the OBS
page refresh.

The **Intermission** area shows **shown**, **hidden** or **unknown** for each
supported source. Unknown controls are disabled; start/reconnect OBS or update an
older scene collection when the item is missing. Live choices are retained across
scene changes, browser reloads and relay restart on this machine. **Restore saved
defaults** and the builder's **Apply in OBS** return to the saved profile design
and may reveal a camera enabled there. Showing capture does not unmute game audio;
existing scene macros and music controls keep their audio behavior. See
[Intermission layouts](HUD-Overlays#intermission-layouts) for persistence and templates.

![Solo Intermission controls with separate live Chat, Webcam and Capture state](images/director-intermission.png)

### Graphic requests

In `REQUEST` mode commentators and Race Control ask for a graphic instead of putting it on
air themselves. Each request shows in the live column as "Standings, requested by
Comms 1", with the seconds left and **TAKE** and **DECLINE**. Two people asking for the same graphic share one
entry. A request expires after 60 s.

**TAKE** follows the crew rules: the graphic replaces the previous crew graphic and goes
on air in the requester's name. While its scene is not on air the relay refuses the take
and the request stays, so you can switch the scene and press **TAKE** again. **DECLINE**
posts a line in the crew chat. Race Control flag graphics never queue: Race Control sets
them directly in `REQUEST` mode too.

### Scene macros

Every scene has a macro on the PGM bus that sets the scene and its audio in one press.
The raw scene keys in Troubleshoot switch only the scene.

Endurance:

| Macro | Scene | Audio |
|---|---|---|
| `STINT` | Stint | the on-air feed (and the producer's mic on a local stint) on, the other feed and Discord off. The relay picks the on-air feed; NEXT decides which one that is. Clears Race Control |
| `SPLIT` | Splitscreen | both feeds visible, the on-air feed audible, the other feed and Discord off. Sets Race Control to *Driver Swaps* |
| `INTERVIEW` | Interview | Discord on, Feed A and B off |
| `STANDBY`, `INTRO`, `OUTRO`, `TRAILER` | same name | Feed A, Feed B and Discord off |
| `INTERMISSION` | Intermission | unchanged (the feeds are not in this scene) |

Solo (Game is the capture card, Mic the commentary microphone):

| Macro | Scene | Game | Mic | Discord |
|---|---|---|---|---|
| `PROGRAM` | Program | on | on | off |
| `INTERVIEW` | Interview | off | on | on |
| `STANDBY`, `INTERMISSION` | same name | off | on | off |
| `INTRO`, `OUTRO`, `TRAILER` | same name | off | off | off |
| `DISCORD` | Discord | off | on | on |
| `WEBCAM`, `CAPTURE` | Solo Webcam, Solo Capture (full frame) | on | on | off |

The **emergency feed switch** in Troubleshoot (`FEED A ON AIR`, `FEED B ON AIR`) shows
one feed in the Stint scene with its audio after a confirmation. It is for the case where
NEXT cannot hand over. The relay then takes that feed as on air: its stint becomes the
on-air stint, the HUD follows it, and the other feed moves to the next stint (stopped,
like after a NEXT). The next NEXT hands over from there. Switching to a feed that is
already on air changes nothing on the relay.

All controls: scenes, sources, audio, feeds, timer, HUD, and URLs, work
relay-only. The relay calls the producer's local OBS on your behalf; no OBS
IP, port, or password is needed in the browser. HUD and URLs additionally need
the sheet-write webhook (see [Sheet-Webhook](Sheet-Webhook)); without it they
are display-only.

### Live timing on air

**LIVE TIMING** in the Overlays card puts a full-screen timing table over the program: every
car by overall position with class badge and class position, brand, number, driver and
team, laps, gap, interval, last lap, best lap and pit stops. It covers the feeds, the
tower, the HUD and the graphics, while the feed audio stays on air. It shows the same
data with the same delay as the on-air [driver dashboard](Race-Timing#on-air-and-in-the-cockpit),
and under a red flag positions only. The panel's own Race area stays live. The header names the phase:

| Phase | When |
|---|---|
| **Qualifying** | in qualifying mode: best lap, gap to P1 and interval, P1 reads `Pole` |
| **Starting Grid** | while the race waits for its start: the [starting grid](Race-Timing#starting-grid) with each car's qualifying time and gap to pole |
| **Live Timing** | while the race counts: `LAP x` and the race timer's remaining time |
| **Provisional Classification** | once the race is `finished`, with the final order |

Up to 33 cars fit one frame; a larger field splits into even pages that change every
15 seconds. The table takes the league's overlay font and the colour variables of the
tower (`--dd-*`, plus `--lt-bg` for its background) from the overlay CSS. Edits to the
tower's own boxes in the overlay builder do not reach it, and it has no builder entry of
its own. It is a different thing from the `Starting Grid` graphic on Companion page 3,
which shows the grid image from the Sheet's Assets tab.

The key is a toggle and lights while the table is on air, meaning the source is visible
and its scene is the program. Pressed while the table is off air, it shows the table and
cuts to **Stint** with the on-air feed, unless Stint already is the program. A solo
profile cuts to **Program** instead and sets the `PROGRAM` macro audio. Pressed while the
table is on air, it only hides the table; the program scene stays. Neither press touches
the stream or the Race Control message. When the cut fails, the table is shown in Stint
and the panel says that the program audio was switched while the old scene stays on air.
A cut to another scene leaves the table shown in its scene, so the next cut there brings
it back on air. While another scene is the program the key stays unlit, and a press cuts
back with the table. A collection imported before the table existed answers with
re-import advice, see [OBS setup](OBS-Setup#the-live-timing-table). Every row names the driver
and the team; without a `Cup Team` in the Configuration tab the entry name stands for the
team, without its car number. The Companion button
`LIVE TIMING` on page 3 does the same as the key.

**The qualifying result.** In qualifying mode a **QUALI RESULT** key sits under LIVE
TIMING. It turns the table from the live segment ranking to the qualifying result, and
one press also puts the table on air the way LIVE TIMING does. The table then shows one
result page at a time and turns to the next every 15 seconds, starting with the first.
Each class follows the order of its first segment, and its pages come in this order:

1. one page per segment that has times, ranked by that segment's best laps;
2. one page per stage that ran several groups side by side, titled by their labels, for
   example `Q1 A + Q1 B`;
3. `Qualifying result`: the knockout ranking that also orders the
   [starting grid](Race-Timing#starting-grid).

With several classes each title starts with the class name. Without a segment plan
there is one page, the best lap of each team across the segments. A page names the driver
who set the time and the team, then the time and the gap to the page's P1. A result
saved before the drivers were stored names the team only. On the result page a car knocked out earlier keeps
the time that placed it, and its gap counts from the best time of its own stage, so the
best Q1 knockout shows none, like a car the plan did not place. The result page marks no
best time as the fastest. A page longer than
the frame splits as above, and the header shows the page title and `n/m`.
Pressing the key again goes back to the live ranking and leaves the table on air.
LIVE TIMING off hides the table and ends the result too, so the next QUALI RESULT press
puts the result on air again. Before the picked layout has a stored qualifying lap the
key refuses with a toast and stays dark. The relay keeps the switch, so a reloaded panel
or a second director sees the lit key. It ends when the relay leaves qualifying mode, a
new event starts or the relay restarts. Nothing shows the result by itself: you decide when qualifying has
ended. The [public live timing](Race-Timing#public-live-timing) page offers the same
pages while the key is on. Race Control and the commentators cannot press it; the press
is logged with your name. There is no Companion button for it.

**At the race end the relay shows it by itself.** The delayed race reaches `finished`
when every car is through or a desk pressed **Finish**. If **Stint** or **Splitscreen** is
the program then, the relay shows the table and, from Splitscreen, cuts to Stint. A solo
profile does this only while **Program** is the program. Over any other scene, such as
Interview, Standby or Intermission, it does nothing. Under a red flag the table goes on
air above the Standby Cover. When the next race starts counting, the relay hides the
table again. While OBS is unreachable or refuses, the relay keeps retrying as long as
the race still reads `finished`. Any press of the key or the button cancels a pending
automatic switch. A press after the live finish but before the delayed one means the
delayed finish no longer shows the table. A relay restart in a finished or running race
never fires the automatic by itself.

### Solo mode

For a **solo** profile (a single-race commentary or driver-POV broadcast: local
capture + webcam, no A/B feeds) the panel adapts automatically: the Handover area,
ARM and NEXT are hidden, Graphics is the default area, the PGM bus carries the solo
macros (see [Scene macros](#scene-macros)), and the FEEDS bus, the emergency feed switch,
the A/B feed pills, the stint schedule and the qualifying editor are hidden. The
Schedule header keeps the mode chip and **switch → QUALIFYING** / **switch → RACE**:
in solo it only switches the timing, for a GT7 lobby that runs its qualifying session
before the race in the same event. Switch to qualifying when the lobby host starts
qualifying and back to race before the race session. The live
column previews `CAPTURE` and `WEBCAM` (a commentary profile also `TYRES`) next to
`POV` instead of the A/B tiles, and the POV editor stands on its own card with its own POV
RELOAD / POV STOP. The OBS control busses retarget to the solo scene collection.
The Overlays card in the live column toggles the `WEBCAM` and `POV`
picture-in-picture (the `WEBCAM` toggle acts on the webcam in the **Program** scene
only; the one in the solo POV **Intermission** scene is not affected). The Gfx, Pre-race and Grid keys toggle
their graphics in the **Program** scene, and the
AUDIO bus exposes the solo mixer: **Game**, **Webcam**, **Mic** (the commentator's
microphone on the producer machine), **POV**, **Discord** and **Intermission**.
In a solo **POV** profile Overlays also carries `TELEMETRY`: it shows or hides the
HUD's whole GT7 telemetry block (panel, tyres, trace, values, delta, time of day),
for example while waiting in the lobby or watching a replay. The webcam frame stays.
A solo relay has no feed and nobody on air, so the Cues target list has no **On air**
and the Dashboard area has no **Sync tower** row; the tower uses the set delay.
The relay keeps the choice across restarts; the key lights while the block is shown.
`REC` (solo POV) starts and stops the telemetry recording. It lights red with the
elapsed time while recording, and amber when writing failed, for example on a full disk.
In a solo **POV** profile the status strip also names the car the driver is in, e.g.
`CAR Alfa Romeo 155 2.5 V6 TI '93 · Gr.4`, read from the GT7 telemetry. The pill
appears once the console sends telemetry and follows a car change.
`TRACK` names the recognised track and layout after the first full lap. `?` means
several layouts fit; hover for their ids.

![The Director Panel in solo POV mode with its replay status and telemetry controls](images/director-panel-solo.png)

A producer-started telemetry replay shows **REPLAY** in the status strip. The
**REPLAY MARKER** key toggles the HUD's REPLAY text independently of telemetry
visibility. This choice persists per profile and defaults to on. Replay may be
on air only after the producer confirms it in the CLI or Control Center.

![Broadcast telemetry with the replay marker enabled](images/hud-telemetry-replay.png)

> **"Race Control" here is the on-screen HUD banner** (the `RED FLAG`/`Driver Swaps`
> dropdown you set, written to the Setup tab), **not** the
> [Race Control desk](Console#race-control-desk) crew role. They share a name. The
> dropdown stays director-only. The desk sets the banner through its own `RED FLAG`, which
> sets *Red Flag - Race Suspended*, and through its HUD message control. **Restart
> released** puts back the previous banner when its own RED FLAG set it.

### Going live: Start/Stop the stream

The **Broadcast** area carries the broadcast button. It shows **OFFLINE** when
OBS is not streaming and turns into **● LIVE HH:MM:SS** (with the running
broadcast time) once on air; while OBS is reconnecting it reads **RECONNECTING…**.
Starting the stream is one click; **stopping asks for confirmation** (ending a live
broadcast mid-event is high-consequence). Like every other control it is
relay-mediated: it drives the producer's local OBS over the same path as the
scene/source/audio controls, so no OBS IP, port, or password is needed in the
browser, and it works over Funnel (`/console/panel`) with only your token. If the
panel cannot reach OBS the button shows **STREAM ?**.

In a **solo simulcast** (YouTube and Twitch, see [Solo simulcast](Solo-Simulcast)) the
Part control shows a **YT** and a **TW** chip next to the Part status: green when that
platform receives the stream, grey while it connects, red while it retries. Start Part
reports an error when YouTube has not accepted the stream within 20 s; OBS stays live.

### Status strip and feed health

The strip at the top shows what is on air, the race timer, and one pill per
feed with its stint and state: `A S3 · LIVE` (green: serving), `B S4 · CONN`
(amber: still connecting), `IDLE`, or `STOPPED`. The FEEDS bus (Troubleshoot) adds a
health line per feed, e.g. `A · serving stint 3 (since 1:32:08)`. When a feed has
been connecting for more than ~30 seconds the line turns amber and warns
`stream may not be live yet`: usually the streamer simply hasn't started;
the exact error from the producer's machine is appended when there is one.
The POV feed joins the line while it is connecting or serving.

A serving YouTube or Twitch feed's line also shows its **feed offset**, e.g.
`A · serving stint 3 (since 1:32:08) · feed offset ~7.9 s`: how far the program picture
of that feed runs behind the moment the platform received it. The relay reads the time
the platform stamps in the stream's playlist every few seconds and adds the delay OBS
plays the feed with. The commentator's own capture, encoding and upload come on top and
are not in the number, so the picture is later than the race by at least this much.
Local stints show no offset. The timing tower on air follows the offset of the feed on
air, so its rows match the picture; on a change to a feed with another offset it moves
by at most a quarter second per second, a gap above 7.5 s it jumps. **Sync tower** in
the Dashboard area adds the part the estimate cannot see, see
[Race timing](Race-Timing#on-air-and-in-the-cockpit).

A feed pill turns amber with **`ULL`** (`A S3 · LIVE · ULL`) when the commentator's
YouTube stream runs in *ultra-low latency*: its HLS segments are 1 s long, and such
streams drop and stall more often (hover the pill for the details). It shows as soon as
the feed serves, so for the next stint it already appears while that feed runs warm, while there is
still time to ask the commentator to switch the stream's latency setting. Twitch and
local stints never show it.

**SIGNAL HOLD** (amber, e.g. `SIGNAL HOLD A`) appears while the relay covers the on-air
feed because the commentator's source stalled long enough for OBS to stop playing it
(OBS bridges short gaps from its own buffer, which you never see). Instead of a
stuttering picture, viewers see the feed's last good picture, the feed's sound is
muted, and the HUD's Race Control slot shows the text from the **Signal Hold** column of
the Sheet's Configuration tab (no text when that column is empty). Once the source
delivers steadily again, the relay rejoins the feed at the live edge and keeps the still
until OBS plays the new picture smoothly; then picture, sound and the HUD text return
together and the pill disappears. The stalled seconds are skipped, so the delay stays
what it was. A hold ends after at most one minute. A handover or a RESET ends it at once.
Each hold is listed in the post-event report under *Signal holds*. A mute you set
yourself stays: the relay only undoes its own, and if you mute or unmute the feed from
the panel while a hold runs, the relay leaves its sound to you (a click directly in OBS
is not seen by the relay). The pill stays until the live picture is back; its tooltip
says when the source has returned and the relay waits for a smooth picture. If you listen to the feed through OBS's
own audio monitoring, you may hear OBS catching up the stalled audio during the hold;
that never reaches the stream or a recording.

**BEHIND LIVE** shows how far OBS is behind the live edge of the feeds it plays, worst
feed first (`A 3.1 s`; hover for every feed). It appears once a feed is serving OBS. About 3 s is normal: the relay holds that
reserve on purpose. The pill turns amber when OBS falls more than 5 s behind that,
which means OBS plays the feed slower than real time and the audience sees a growing
delay with stuttering picture and distorted sound. The health pill then names the
feed and the next step, e.g. `Feed A output 12 s behind live. OBS reads slower than real
time; RESET A → LIVE drops it with a short black dropout` (with feed covers on, viewers
see a brief still of the feed instead of black; POV has no reset, so its line
states only the delay). A handover clears the delay because the incoming feed
starts fresh; a single-feed session (qualifying, solo) keeps it until the cause is
fixed. Nothing acts on this value automatically. The full runbook, including why the
line does not suggest ROBUST and what reaches Discord, is
[The picture falls behind live](If-something-goes-wrong#the-picture-falls-behind-live).

#### Dropping a backlog

**RESET A → LIVE** / **RESET B → LIVE** (FEEDS bus) makes OBS reconnect to that one
feed. OBS rejoins at the normal ~3 s reserve behind the live edge, so everything it had
fallen behind beyond that is gone at once. The relay never resets a feed because of a
backlog: the only way to shed one is a jump forward, and a jump is a short black dropout
on air. You decide when that trade is worth it.

The button shows the cost before you press it, rounded down: once the reset would throw
away at least a second, a second line appears, e.g. `discards 12 s backlog`. That is the part of the
program the audience will never see. The number follows the live value and can move a
little between polls on a bursty source. After the press the log records what was
discarded. The same button also clears a frozen or stuttering picture on that feed; there
is no separate control for that. A reset does not fix the cause: if OBS still reads slower
than real time, the backlog builds up again.

### Event title

The header subtitle shows the **event title**, a free-text label for this
round, e.g. `GTEC - 2026 - Round 4 - Nürburgring 24h`. It is the same title
shown in the [Commentator Cockpit](Commentator-Cockpit) and on every Discord
message, so the whole crew sees one consistent name. Click the **✎** next to it
to edit it live (Enter saves, Esc cancels); the change applies immediately and
is remembered across a relay restart. The producer can also preset it with
`racecast event start --title "…"` or the league's `EVENT_TITLE` default. It is
**producer-side runtime state**, it is never written to the Google Sheet (see
[Sheet-Webhook](Sheet-Webhook)). Leave it blank and the header keeps its static
text.

### Track layout

The **Setup** area has a **Track layout** card with the event's GT7 layout. The telemetry
uses it to name the track and draw the map from the first metre. When the first complete
lap matches another layout, the card says which one and the health pill turns yellow;
pick the right layout here. The producer usually sets it before the event (see
[Telemetry](Telemetry)).

### Driver telemetry

The **Race** area holds the race from the drivers' own telemetry
([Race timing](Race-Timing)), with the same controls as the Race Control desk. It
shows the race live, as the Race Control desk and the Commentator Cockpit do; only the
tower and the timing table on air run with the delay. On
top sit the race controls (finish mode, in a single lobby its lap count, **Final lap**,
**Finish**, the red flag hold); below them tabs split the rest the way the desk's areas do: **Race**,
**Drivers**, **Corrections**, **Qualifying**, **Dashboard** and **Links** (invite and
timing links, race recording). A dot marks waiting requests, an open disconnect or the
running qualifying, and qualifying opens its tab by itself once per switch. That
automatic choice is not remembered: a reload shows the tab you last picked. The
**Race** entry in the area list also says `relay not answering` or `recording gaps` when the
desk data is stale or the race recording lost samples. The
connection line sits under **Troubleshoot**. In short:

- the invite link with **Copy** (on the public Funnel address while Funnel serves the
  console, even when you opened the panel over the tailnet), and who made the last
  change and when
- **Driver requests**, where each registration waits until you or Race Control approve
  it, with name, entry and stint to correct first. **Reject** revokes its code.
  **Approve all waiting** approves the waiting requests on screen exactly as **Approve**
  on each would, including your edits; a request that arrived after the list was shown
  stays waiting, and so does one **Approve** would refuse, with the reason in the status
  line.
  **Reject all waiting** clears every waiting request at once. The approved drivers are
  listed under **Approved drivers** with **Correct** and **Reject**. See
  [approving drivers](Race-Timing#approving-drivers).
- the finish mode, in a single lobby the lap count, **Final lap** and **Finish**; in
  endurance each stint's lap count under **Stint laps** (with classes one column per
  class)
- **SAFETY CAR** and **VSC**, the same buttons as on the Race Control desk, with the
  flag the league chose under `FLAG_ON_AIR`.
- **Hold race (red flag)**, the restart mode and **Restart released**. The panel's own
  `RED FLAG` button holds the race as well when it raises the cover. Over a race already
  held it keeps the restart mode Race Control chose. Pressed after the first box exit of
  a restart, any of them asks **New crash** or **Same restart again** below the red
  flag row, and a banner with **Open Race** stays up until someone answers.
- from RED FLAG until the live gaps return, the restart panel: the restart point, the restart
  stint, the restart order with each car's data and **Swap**
  ([Driver telemetry](Race-Timing#red-flag-rejoin-and-corrections))
- under the red flag, until a car of the restart left its box, **End race: frozen
  result** next to **Restart released**: the standings shown under the flag become the
  result. The Standby Cover and the banner stay until you lower them
- while the race waits for its start, the **Starting grid** box with the grid order
  and each car's qualifying time, see
  [starting grid](Race-Timing#starting-grid)
- the race order with gaps, status, pit stops and corrections; a correction needs a
  reason
- in endurance, rejoin marks and a change override per team
- in qualifying, the segment's ranking in place of the race order: best lap, gap to P1,
  interval to the car ahead and last lap, grouped by class with
  [classes](Race-Timing#classes); between two segments of a plan the entrants box
  of the next advance segment, the same as on the Race Control desk
  ([confirming who advances](Race-Timing#confirming-who-advances))
- with [classes](Race-Timing#classes), the order grouped by class with each class's
  lobby lap, and a lap count per class (in endurance per stint under **Stint laps**)
- the [driver dashboard](Race-Timing#on-air-and-in-the-cockpit): **Show
  dashboard** / **Hide dashboard** puts it on air (Director Panel only), the **Tower
  delay** and the **Public delay** in seconds, the fastest lap with **Clear fastest lap** and a form to set it (with
  classes, a class selector narrows both to one class's lap), and
  qualifying corrections per entry: **Set time**, **Add lap** (one completed lap, as
  GT7 would send it, also for an entry whose driver does not send), **Delete time** (for
  example after a track limits penalty) and **GT7 time** to undo the correction and the
  added laps
- the tyre compound per entry and the dashboard's **Show compound** / **Show fuel**
  switches
- readiness per entry (in endurance for the stint on air and the next one) and every
  sender with **Move** (to another entry; moving it back resumes the team with its
  distance and corrections) and **Disconnect**. Drivers still waiting for approval show
  as *pending* in both.

Buttons that change the race for everyone (Finish, the red flag, a change, a disconnect,
a rejection) ask for a second press within four seconds. **Final lap** takes one press:
it only signals the last lap, the last GT7 lobby decides when the race ends.

![Director Panel: the Race area with the race controls, the desk tabs and the race order](images/director-panel-drivers.png)

### League service

With a league event loaded from the league service, the **Race** area shows a **League
service** card under the race desk. The relay sends the race's result when it finishes;
the card shows what the service answered and **SEND AGAIN** sends it once more after a
correction (it replaces the draft). The select is the current race, and only you change
it: picking a race puts that race's league graphics in their slots and names the next race
to send. When the lobby finishes again on a race that already has a result, nothing is sent
until you choose: **SEND AGAIN FOR** the current race replaces its draft, **SEND AS** the
next race sends the finish there and makes it current, **DISCARD** sends nothing (a later
**SEND AGAIN** sends the current race's result as it was sent, not the discarded finish). The race
select waits for that choice. When the service returns a result graphic, the card shows it;
**USE AS RACE RESULTS** copies it over the Race Results graphic and the **RACE RESULTS**
key then puts it on air. The graphic never goes on air by itself.

The card also lists the event's **widgets**, for example a team score or a championship
table that the league service computes from the live race. Each one starts hidden;
**SHOW** puts it on air and **HIDE** takes it off. A widget appears only in the scenes
where the producer placed it in the Overlay builder, and only while the service answers:
30 seconds after the last good answer it hides by itself, and the card says why (for
example "no good answer from the league service for 31 s" with the service's error). A
widget the service no longer lists stays in the list without a switch. A relay restart
or loading the event again hides every widget. On the Companion board, **LEAGUE WIDGET 1** and **LEAGUE
WIDGET 2** (page 3) switch the first and second widget of the event's list, by position:
if the service reorders its list, the buttons follow the new order.

![Director Panel: the League service card with the current race, the result line and the two widgets, one on air](images/director-panel-league.png)

### Warning banners

Ongoing problems show as banners directly under the header, they appear
while the condition holds and disappear on their own when it is resolved:

| Banner | Meaning | Who acts |
|---|---|---|
| **RELAY UNREACHABLE** (red) | the panel cannot reach the producer's relay: buttons in FEEDS/TIMER will not work | tell the producer (`racecast status` on their side names the problem) |
| **SHEET SYNC FAILED** (red) | the sheet webhook's Apps Script is outdated, or a HUD field / team write did not reach the sheet (that value falls back to the sheet after 60 s). A Schedule, Qualifying or POV save never raises it: such a save is held in the relay instead (see [Schedule section](#director-panel-schedule-section)). The relay checks the webhook every 30 s and clears the banner as soon as it answers again. | re-try the HUD change once the banner is gone; if it stays, tell the producer (the relay log names each failed `sheet push` and logs `sheet sync recovered` when it clears) |
| **TIMER SHEET SYNC FAILED** (red) | the race timer's state is not reaching the sheet, a producer handover would not pick up the correct remaining time. The relay checks the webhook every 30 s and writes the timer again as soon as it answers | tell the producer; details in [Race Timer](Race-Timer) |
| **FEED A / B / POV DOWN** (red) | that feed lost its live stream | press **RELOAD** for it, or cut to the other feed or Standby |
| **PING-PONG DESYNC** (red) | the on-air feed is not delivering while the other feed serves stint N | press **Resync to stint N** in the banner |
| **OBS NOT REACHABLE** (amber) | the relay cannot reach OBS, so NEXT cannot cut by itself | cut with the Companion buttons (see the break-glass fallback below); tell the producer |
| **COOKIES N H OLD** (amber) | the producer's YouTube cookies are stale while a Schedule, Qualifying or POV source is on YouTube, so the **next handover may fail** (no banner when no feed uses YouTube) | tell the producer: `racecast cookies firefox` on the producer machine |

A Sheet the relay cannot read raises no banner, because everything already read stays in
use. After 2 minutes the health pill turns yellow with `Sheet not readable for 3 min:
changes made there do not arrive`. Changes made in the panel still take effect.

One-off action failures (a button press that didn't take) show as short
toasts in the top-right corner and are also logged in the log box below the
workspace area.

### Keyboard shortcuts

The panel has shortcuts for **NEXT** (`N`) and the scene macros on the PGM bus (`1` to
`9`, in the order of the keys). They are **off** until you press **KEYS OFF** in the
header; the button then reads **KEYS ON**, and each key shows its number. The setting
is kept per browser.

Every shortcut needs two presses of the same key within 1.5 seconds. The first press
only outlines the key and the header reads, for example, **PRESS N AGAIN**. The second
press acts. Any other key, or waiting, cancels it. No shortcut acts while you type in a
text field, and keys combined with Ctrl, Alt or Cmd are ignored. RED FLAG and the
graphics have no shortcut, and in solo the tenth macro (`CAPTURE`) has none.

### Guarded buttons

- `RELOAD A` / `RELOAD B` / `RELOAD ALL` ask for confirmation, a reload
  tears the feed's pull and means a brief interruption if that feed is on
  air.
- `NEXT` locks for 3 seconds after a press, so a double-tap cannot advance
  two stints. If the incoming feed is stopped or still starting, the relay keeps
  the current feed and stint on air. Arm the incoming feed, wait until it is ready,
  then press `NEXT` again. Pressing it after the last stint also keeps the current
  stream. Consecutive stints sharing one stream still advance the label without a cut.

> **Two things are called "stint".** `FEEDS → STINT…` (FEEDS bus) re-targets
> the actual feeds to a stint number: it interrupts running pulls and is for
> corrections/takeovers. **STINT LABEL** (HUD bus) only changes the text
> viewers see on the overlay: harmless. Advancing to the next commentator
> stream is `NEXT`.

### Transition

The **TRANS** bar sets the OBS transition used the next time the panel or a
macro switches the active scene. It is **sticky**, the choice persists across
takes until you change it (a page reload resets it to the default, Fade).

| Choice | Behaviour |
|---|---|
| **Cut** | Instant: no transition effect |
| **Fade** | Cross-fade; the duration field (in ms) controls how long it lasts: **default** |
| **Stinger** | Plays the Stinger transition configured in OBS; falls back to a cut if no Stinger is configured, with a note in the log |

The transition applies to **scene switches** only: buttons on the **PGM** and
**Raw scenes** busses and the scene-switch step inside macros. It does **not**
apply to **source toggles** (show/hide on the GFX, FLAG GFX, or Overlays rows),
an OBS-WebSocket limitation.

**Cut and Fade always work.** Stinger requires the producer to have a Stinger
transition configured in OBS (with a media file set in the transition's
settings); if none is present the take falls back to a cut.

## Director panel: HUD row

The **HUD bus** has four dropdowns: **Stint label**, **Streamer**,
**Session**, and **Race Control** (plus a **CLEAR RC** button). The options
come from the Configuration tab of the sheet: any new streamers or messages
added there are picked up automatically without changing the panel.

Each change takes effect on the HUD immediately and is written to the sheet's
Setup tab in the background. An amber outline on the dropdown means the write
is pending; the HUD status line shows the sync state. The panel is the primary
way to set these fields; editing the Setup-tab dropdowns in the sheet directly
is an equivalent fallback when you don't have the panel open.

The panel HUD row needs the sheet-write webhook (the profile's `SHEET_PUSH_URL`);
without it the panel dropdowns are read-only. (The sheet's own dropdowns work
either way: they never need the webhook.) See [Sheet-Webhook](Sheet-Webhook).

## Director panel: Schedule section

The **Schedule** area holds one **mode-aware Schedule** section. Its header carries a mode chip (**RACE** / **QUALIFYING**) and a single
switch button (**switch → QUALIFYING** / **switch → RACE**): see
[Qualifying](#director-panel-qualifying). The body follows the mode: in **race**
mode it shows the Schedule tab entries (one per stint: **Streamer** + **Stint**
label dropdowns + stream URL; rows currently assigned to a live feed are marked A
or B); in **qualifying** mode it shows the Qualifying tab's rows instead. The
**POV** URL field sits below and is shown in **both** modes (POV is a separate,
mode-independent feed). The Streamer and Stint dropdowns draw from the **same**
Configuration vocabulary as the HUD row dropdowns, so a row's values can never
drift out of vocab.

![The panel's mode-aware Schedule section in race mode: a SCHEDULE header with a RACE mode chip and a "switch → QUALIFYING" button, the per-stint Streamer/Stint/URL rows (live rows marked A/B), + ADD ROW, and the shared POV row below](images/director-panel-schedule.png)

Saving a change writes it to the sheet: **no feed reconnects
automatically**. A new stream URL takes effect at the next **RELOAD A/B** /
**NEXT** for that feed (POV: **POV RELOAD**). Editing the Schedule tab in the
sheet directly has the same effect and is the fallback when you don't have the
panel open.

**SAVE answers at once.** The relay uses the saved value immediately (RELOAD,
NEXT and the mode switch pick it up) and writes it to the sheet in the
background, so a slow Google Sheet never blocks the panel:

| Row shows | Meaning |
|---|---|
| **SYNCING…** (amber button) | the relay is writing the value to the sheet |
| **SAVED ✓** | the sheet has the value |
| **IN RELAY** (amber badge) + **SYNC NOW** | the sheet has not got the value yet; the relay keeps using it and retries automatically whenever the webhook answers again. **SYNC NOW** retries at once; the badge's tooltip shows the last error |

The **HUD** line counts rows that are still **IN RELAY**. Such a value exists
only in this relay: a producer taking over on another machine reads the sheet,
so the counter shows whether the sheet is complete. A relay restart drops values
that were still **IN RELAY**: check the counter before restarting the relay.

**Handover auto-fills the HUD.** When a stint goes on air via **NEXT** (or a
**FEEDS → STINT** takeover), the relay sets the HUD's **Streamer** and **Stint
label** from that Schedule row automatically, no manual HUD-row change per
stint. The HUD-row dropdowns remain available as a live correction; the next
handover re-asserts the schedule's values. A row whose Streamer/Stint is blank
or not in the Configuration vocab simply leaves the HUD field unchanged.

Each row also has a **CLEAR** button: it empties the row's Streamer + Stint +
URL in the sheet (after a confirmation). The row itself stays and can be
refilled later: rows are never deleted, because removing a row would shift the
stint numbering of everything after it.

The Schedule section also needs the profile's `SHEET_PUSH_URL`: without it the fields are
read-only.

## Director panel: Qualifying

Endurance qualifying usually runs on its own day, with one row per segment in the
**Qualifying** tab. It is handled
by the same [Schedule section](#director-panel-schedule-section), one mode-aware
block, not a separate one:

- The Schedule header's single **switch → QUALIFYING** / **switch → RACE** button
  switches the relay's *active schedule*. In qualifying mode the relay serves the
  **Qualifying** sheet tab like the race schedule: the first segment on **Feed A**,
  the next one waiting on **Feed B** (with a single row Feed B idles), so OBS needs
  no scene change, and the mode chip turns **QUALIFYING**.
  The switch re-points the feeds (it interrupts a running pull, so it is a
  between-session action, like the FEEDS → STINT takeover, and asks for
  confirmation) and, on switch, the HUD's Streamer + Stint label follow the
  qualifying row: same mechanism as a race handover.
- In qualifying mode the body shows one editor row per Qualifying-tab row, one per
  segment in running order (**Q1**, **Q2**, …): **Streamer** + segment label
  dropdowns from the Configuration vocab + stream **URL**, the row's live badge
  (**A** while it is on air) and the same **SAVE**, **SYNC NOW** and **IN RELAY**
  states as the race rows. **+ ADD ROW** adds a segment below the last one, and
  **CLEAR URL** removes only the stream link. Two read-only cells show the row's
  **Class** and **Entrants** from the Sheet, with the error of a broken
  [segment plan](Sheet-Template#qualifying-tab) below them; edit them in the
  Sheet. An advance segment's row adds **AWAITING RC** until Race Control
  [confirms its entrants](Race-Timing#confirming-who-advances), then
  **CONFIRMED** with the number of teams.
- **NEXT** shows in qualifying while a next segment exists and puts it on air. When
  that segment is an advance segment Race Control has not confirmed yet, NEXT first asks
  `Race Control has not confirmed the <segment> entrants yet. Go on air anyway?`; the
  relay itself never holds NEXT back. The POV row stays available in both modes.

The relay can also be brought up directly in qualifying mode with
`racecast event start --qualifying` (or `racecast relay start --qualifying`).
Start event on a relay that is already running switches it to the mode it asks
for (with Qualifying ticked to qualifying, without it back to race), but only
while OBS is not streaming. If OBS streams, or neither the relay nor OBS can tell,
the relay keeps its mode and Start event prints a warning naming it: use the
switch above between sessions. A Part the relay still records as live while OBS
is not streaming (stopped in OBS, or OBS crashed) does not block the switch;
the output says so. The Control Center's Qualifying box shows
the running relay's mode.
Qualifying editing needs the profile's `SHEET_PUSH_URL`; serving and
mode-switching work read-only. If the sheet has no **Qualifying** tab the switch
is hidden and the qualifying controls are disabled. See
[Sheet-Webhook](Sheet-Webhook) for the one-time Apps Script redeploy that enables
qualifying write-back.

## Crew chat

The panel has a collapsible **Crew chat** section, a quick text channel for
everyone connected to the relay over the tailnet (directors, the producer, anyone
on the tailnet whose browser has the panel open). It is separate from Discord and
needs no setup beyond being on the tailnet.

**To use it:** type your name once into the Name field (the browser remembers it),
write a message, and press Enter or **Send**. Messages from all participants appear
in the chat box in order. A badge on the section header counts unread messages while
the section is collapsed: the count is keyed on the server timestamp, so it survives
a producer handover without re-firing.

Messages are visible to everyone whose browser can reach the relay. The relay holds
up to 200 messages in memory and persists them to `runtime/<profile>/chat.json` on
the producer's machine.

**Producer actions** (terminal or Control Center):
- `racecast chat clear`: wipe the history (also available as **Clear chat** in the
  Control Center). There is no HTTP endpoint that clears chat, this is a
  producer-only operation.
- `racecast chat export`: save the current history to `chat-export.json` (or `--out PATH`).
- `racecast chat pull <tailscale-ip>`: fetch another producer's relay history and
  adopt it locally, writing the file and signalling the relay to reload. This works
  at any time, including while the new producer's relay is already running. Use it at
  a producer handover to carry the conversation forward.
- `racecast chat import <file>`: load a previously exported JSON file into the relay.

## Cues

The panel has a collapsible **Cues** section, a director→commentator text-cue channel
(a text-only stand-in for an earpiece). It lets you send a short on-screen message
directly to one or more commentators without leaving the panel.

**Sending a cue:**

1. Pick a **target** from the dropdown:
   - a specific commentator by name (from the Crew/schedule roster),
   - **All commentators**: sent to every commentator's cockpit, or
   - **On air**, the relay resolves this server-side to whoever is currently on the
     live feed at the moment you press Send.
2. Pick a **level**:
   - **Info**: appears as a brief auto-fading toast in the cockpit; expires after 30 s
     with no action needed from the commentator.
   - **Critical**, a large sticky banner that stays up until the commentator clicks
     **Acknowledge**. Once they do, your panel shows a **✓ seen** stamp with the time.
3. Pick or type the cue text. **Presets** (quick-cue buttons) come from the
   `Cue Preset` column in the sheet's **Configuration** tab: managed by the
   sheet admin, picked up automatically, no panel change needed. Free text is
   always available and is the only option when the Configuration tab cannot be
   reached.
4. Press **Send**.

The commentator sees the cue scoped to them (their own name or "all"), they never
see cues addressed to other individuals. The cue panel needs no sheet-write webhook;
it works read-only regardless of `SHEET_PUSH_URL` (presets may be unavailable if
the Configuration tab is unreachable, but free text is always there).

## The Companion Web Buttons board

The same show as big buttons: open the Web Buttons page at
`http://<producer-tailscale-ip>:8000/tablet`. **Three pages**: **show control**
(scenes & feeds), **race timer & audio**, and **flags & graphics**. There is no
on-screen page switch: open all three together at
`http://<producer-tailscale-ip>:8000/tablet?pages=1,2,3` and scroll (or swipe on a
tablet) between them. Everything is a single tap.

### Page 1: show control

Scenes, feeds and per-feed quality: the live production controls.

| Row | Buttons |
|-----|---------|
| **Combos** | `STINT A`, `STINT B`, `SPLIT`, `INTERVIEW`, `STANDBY`, `INTRO`, `OUTRO`, `TRAILER`, `INTERMISSION`, `RED FLAG`, one press sets a whole look (the scene **and** the right feeds and audio). `SPLIT` shows both feeds side by side, keeps the **on-air** feed's commentator audible and mutes the other feed and Discord. The button names no feed itself: the relay reads which feed is on air and sets the Splitscreen's visibility and audio in one call (`/obs/split`), so this holds whether A or B is live. It also sets **Race Control → *Driver Swaps***; `STINT A` / `STINT B` also end with one relay call (`/obs/stint/A` or `/B`): it shows the picked feed, keeps its audio live and mutes the rest, and on a [local stint](Relay-Mode#local-capture-stint) it opens the producer's commentary mic only when the picked feed is the local one. The Director Panel's STINT A/B make the same call. `STINT A` / `STINT B` **clear Race Control** on the way back, unconditionally, whatever it currently shows, as does the `Feeds Next` handover when it cuts the program back to **Stint**. `INTRO` / `OUTRO` / `TRAILER` cut to the looping intro/outro/trailer clip (with its own audio) and mute the live feeds; they light while on air. `INTERMISSION` cuts to the **Intermission** scene (the full-screen background graphic, looping music track, and read-only broadcast-chat panel; in the solo POV collection also the driver's webcam), a pure scene switch that leaves the audio mixer untouched (the feeds aren't in this scene, so their audio stops on its own; nothing to un-mute on the way back); when to use it is up to the team. `RED FLAG` is a toggle: first press shows the Standby Cover in the Stint scene (Program in solo) **and** sets Race Control to *Red Flag - Race Suspended*; second press hides the cover and clears Race Control. It lights red while the cover is up |
| **Scenes + relay** | `Stint Scene`, `Split Scene`, `Interview Scene`, `Standby Scene`, `Feeds Next` (the handover), `Feeds Reload` |
| **Feeds & reloads** | `Feed A Toggle`, `Feed B Toggle`, `POV Toggle`, `Telemetry Toggle` (solo POV: shows or hides the HUD's GT7 telemetry block → `/telemetry/toggle`; the button does not light, the panel's `TELEMETRY` key shows the state), `Feed A Reload` (reconnect only Feed A → `/reload/A`), `Feed B Reload` (→ `/reload/B`), `POV Reload`, `POV Stop` |
| **Feed quality** | `FEED A ROBUST` / `FEED A AUTO`, `FEED B ROBUST` / `FEED B AUTO`: a per-feed **quality profile** for a struggling source: **ROBUST** drops that feed to a sustainable 720p; **AUTO** releases it back to the managed default (full quality, with the relay's automatic step-down re-armed). The sub-720p **Emergency** profile and the per-feed **Preview** stay Director-Panel-only, the deck keeps the two most-used switches. The same control lives on the panel's **Feeds** card |
| **Intermission visibility** | `BREAK CHAT`, `BREAK WEBCAM`, `BREAK CAPTURE` toggle only the corresponding Intermission item. `BREAK DEFAULTS` restores saved visibility and may reveal a saved camera. No scene cut or audio change. Endurance profile exports omit Webcam/Capture. These static buttons do not display live state; use the Director Panel for that state and error details |

![Companion page 1, show control: combos, scene switches, feeds & reloads, and the per-feed ROBUST / AUTO quality switches](images/companion-page1-show-control.png)

### Page 2: race timer & audio

| Row | Buttons |
|-----|---------|
| **Race timer** | `TIMER START` (starts, or resumes a paused timer), `TIMER PAUSE` (freezes the remaining time on screen), `TIMER SHOW` / `TIMER HIDE` (overlay visibility), `TIMER +1 MIN` / `TIMER -1 MIN` (correction: shifts the running countdown, a paused remainder, or: before start, the race duration), `TIMER RESET` (blanks the timer until SET, an adjust, START or the race start; START runs the kept duration). Stopwatch logic; details in [Race-Timer](Race-Timer) |
| **Mute** | `MUTE A`, `MUTE B`, `MUTE POV`, `MUTE DISC`, each source's `MUTE` and its three `VOL` keys share a colour (Feed A blue, Feed B green, POV amber, Discord violet); a muted source lights **red** |
| **Volume A / B** | `VOL A DOWN` / `VOL A UP` / `VOL A RESET`, `VOL B DOWN` / `VOL B UP` / `VOL B RESET` |
| **Volume POV / Discord** | `VOL POV DOWN` / `VOL POV UP` / `VOL POV RESET`, `VOL DISC DOWN` / `VOL DISC UP` / `VOL DISC RESET` |

> `VOL … UP` / `DOWN` nudge a source by ±3 dB (relative, they drift over a
> session); `VOL … RESET` snaps that source back to **0 dB** (its original
> level). Reset only touches the level, not the mute state: use the `MUTE …`
> buttons for that.

![Companion page 2: race timer (start/pause/show/hide/correct/reset), mute and per-source volume for the feeds, POV and Discord](images/companion-page2-timer-audio.png)

> Tip: for the everyday moves, use the **combo** buttons on page 1 (`STINT A`,
> `SPLIT`, `INTERVIEW`, …): they set the scene and the audio in one tap.

### Page 3: flags & graphics

Every graphic overlay in one place: the race-condition flags, the live timing table, the flag graphics,
the pre-race info and starting-grid boards, the standings/results/weather overlays,
the league widget switches and the per-row grid reveals. The flag rows are colour-coded; the overlay toggles
stay dark and light up while their graphic is on air.

| Row | Buttons |
|-----|---------|
| **Flag** | `FLAG GREEN`, `FLAG YELLOW`, `SAFETY CAR`, `FCY` (Full Course Yellow), `RED FLAG`, `CLEAR FLAG`, each sets (or clears) the colour-coded **race-condition flag** HUD element (`/setup/set/flag/<state>`, `CLEAR FLAG` → `/setup/clear/flag`). The flag's vocabulary comes from the sheet's Configuration **Flag** column; these buttons cover the canonical states |
| **Live timing** (end of the Flag row) | `LIVE TIMING`: the panel key's toggle (`/obs/live-timing/toggle`, see [Live timing on air](#live-timing-on-air)). The button does not light |
| **Flag Gfx** | `GFX GREEN`, `GFX YELLOW`, `GFX SC`, `GFX VSC`, `GFX RED`, `GFX CLEAR`: toggles a full-screen flag-status **graphic overlay** in the Stint and Splitscreen scenes, or in Program in solo (`/obs/flag/set/<key>`, `GFX CLEAR` → `/obs/flag/clear`). Exactly one is active at a time; pressing a new one hides the previous. These are the *graphic* alternative to the Flag row above, the two controls are independent |
| **League widgets** (end of the Flag Gfx row) | `LEAGUE WIDGET 1`, `LEAGUE WIDGET 2`: show or hide the first and second widget of the loaded league event (`/league/widget/<n>/toggle`), like **SHOW**/**HIDE** in the Director Panel's League service card. Without a loaded event or that many widgets the key does nothing |
| **Info + grid** | `Weekend Info`, `Race Info`, `Next Event`: pre-race full-screen Stint graphics, each an independent toggle like Standings, plus `Starting Grid`, the full starting-grid board |
| **Graphics & weather** | `Standings`, `Schedule`, `Race Results`, `Quali Results`, `Standby Toggle` (incident cover: see [The race](#through-the-broadcast-scene--hud-cues)), `Weather Race (1) Toggle`, `Weather Race (2) Toggle`, `Weather Quali Toggle`, the three weather buttons are full-screen Stint overlays, each an independent toggle like Standings/Results. Every button in this row and the next two goes through the relay (`/obs/graphic/toggle/<source>`), which picks the Stint scene, or Program in solo |
| **Grid rows** | `Grid R1`…`Grid R8`: one full-screen graphic per starting-grid row, each an independent toggle. Each shows the two cars of its row on its own; the `Starting Grid` board shows the whole field |

> The **Flag** row (text chip) is a **separate** element from the page-1 `RED FLAG` combo (which drives the
> Race Control banner + the Standby cover). The race-condition flag text chip is shown
> color-coded in the HUD, is hidden until set, and **persists across stint
> handovers** until you clear it. Same text control is on the panel's **FLAG** dropdown.
>
> The **Flag Gfx** row drives relay-mediated OBS source visibility (`/obs/flag/*`) and
> requires the optional `Flag …` PNGs from the Sheet **Assets** tab
> (see [Sheet template](Sheet-Template#assets-tab)). A flag whose PNG the Sheet does not
> link answers an error and OBS stays unchanged. The panel's **Flag Gfx** row is the
> equivalent control; it shows only the linked flags, Checkered included.

![Companion page 3, flags & graphics: the race-condition flag row with the LIVE TIMING key, the flag-graphic row with the two league widget keys, the pre-race info and starting-grid toggles, the standings/results/weather overlays, and the per-row grid reveals](images/companion-page3-flags-graphics.png)

How the board is imported and built: [Companion](Companion).

## Through the broadcast (scene + HUD cues)

The steps below name the Companion buttons; the panel has the same controls,
the combos sit on the **PGM** bus and **Feeds Next** is **NEXT** in the live
column.

As director you drive two things: the **scenes** (Companion or panel) and
three **HUD fields**: **Stint**, **Session**, and **Race Control**, from the
panel's **HUD** bus (Companion carries the same dropdowns; editing the sheet's
Setup tab directly is the fallback). Each is a dropdown: pick the listed value,
or clear it to show nothing. The whole run, in order:

**At go-live (intro)**
- The producer starts streaming on **Standby**. Press **INTRO** to play the looping intro
  clip full-screen (with its own audio). Leave it running until the field is ready, then cut
  into the show (**STINT A** / **Splitscreen** for the formation lap). This is the **Intro
  video scene**: separate from the **Stint → Intro** HUD label below.

**Before the start**
- HUD: **Stint → Intro**, **Session → Warmup**.

**Formation lap**, the race always begins with a manual formation lap.
- HUD: **Race Control → Formation Lap**. Set it **after** the cut: the combos write
  Race Control too (**SPLIT** stamps *Driver Swaps*, **STINT** and the **Feeds Next**
  handover clear it), so a combo or handover afterwards would wipe the *Formation Lap*
  message.
- As the formation lap starts: **Stint → Stint 1**, **Session → Race**.
- Just before the green flag: **clear Race Control**.

**The race**
- Keep the **Stint** scene on the active feed.
- Need to show a weather graphic? Press **Weather Race (1) Toggle**, **Weather Race (2) Toggle** or **Weather Quali Toggle**, each
  drops a full-screen weather overlay onto the Stint scene and is an independent toggle
  (press again to hide), exactly like the Standings/Results graphics.
- At each commentator change, run the [driver-change steps](#at-a-driver-change) below.
- Want a driver's onboard as a small PiP? It needs a **few minutes of lead time**: see
  [Showing a driver POV](#showing-a-driver-pov-plan-ahead) below.
- Incident? Set **Race Control → Red Flag** or **Technical Difficulties** and press
  **Standby Toggle** to hold the picture, it hides the feeds and the POV but keeps the
  Race Control banner and timer visible (the button lights while it's active). When it's
  resolved, press **Standby Toggle** again and **clear Race Control**.
  For a red flag specifically, **RED FLAG** does both in one press (cover + Race
  Control *Red Flag - Race Suspended*); pressing it again ends the phase (cover
  hidden, Race Control cleared). The Race Control write needs the sheet-write
  webhook ([Sheet-Webhook](Sheet-Webhook)): without it only the cover toggles.
- **Automatic cover on an offline source (#495).** The Standby Cover also raises **on its
  own** when the **on-air** feed's source goes offline, is not live yet, or has ended
  (after a ~12 s settle), so the broadcast shows the standby slate instead of black, the
  HUD (Race Control banner + timer) stays on top. It lowers again automatically once the
  source is live. A `⚠ On-air source offline. Standby Cover auto-raised` note appears in
  the panel's feed-health area; press **RED FLAG** to override (auto never fights a cover
  you raised or lowered by hand). This is the gentler rung below **auto-failover** (which
  switches to Intermission and loses the HUD). Disable only the automation with
  `RACECAST_OBS_AUTO_COVER=0`; the manual button is unaffected.
- **Automatic OBS rebuild and its stand-down (#582).** When OBS stops advancing the
  on-air feed (a frozen or stuttering picture), the relay rebuilds that feed's OBS input on
  its own, like **RESET A → LIVE** / **RESET B → LIVE**. Each rebuild is a short black dropout.
  If three rebuilds in a row leave the picture stalled, the relay stops rebuilding: the
  health pill turns yellow (`Feed A rebuild ineffective: …`, with the frame rate OBS
  renders) and the feed-health area shows `⚠ Feed A · auto-rebuild paused` with a
  **RE-ARM** button. Repeating the rebuild would only add more dropouts; the cause is
  usually the producer machine not keeping up. The automation re-arms by itself at the next
  stint change; **RE-ARM** resumes it immediately. The manual RESET buttons always work.

**Final lap**, once you're in the last stint and the leader starts the final lap:
- HUD: **Race Control → Final Lap**. **Clear it** as soon as the race finishes.

**After the race: interviews**
- HUD: **Stint → Moderator**, **Session → Interviews**: set these **before** you cut.
- Confirm the producer has joined Discord (see [Interviews](#interviews) below), then cut to
  the **Interview** scene.

**Wrap up**
- When the interviews end, cut back to **Stint** and set **Stint → Outro**,
  **Session → Wrapup**.
- For the close, press **OUTRO**, the looping outro clip plays full-screen (with its own
  audio) and stays on air. The producer can then stop streaming at any time. (**OUTRO** is
  the **video scene**; **Stint → Outro** above is the HUD label.)

## At a driver change

Every ~2 hours the commentator changes. You do this from your browser with the
buttons (Companion or panel). How the incoming feed starts depends on the producer's
**Feed arming** setting (Control Center, **General Settings → Feeds**):

- **Auto-arm** (the default): the off-air feed pulls the next stint as soon as its link
  is in the Schedule, so it runs warm before the swap. Both feeds pull between
  handovers. The Handover area says so under its cards, and the ARM key is hidden.
- **Manual arm**: a link in the Schedule does **not** start pulling until you arm its
  feed, and **NEXT stops the feed it cuts away from**, so only one commentator stream is
  pulled between handovers (see *Why manual arm?* below).

A producer machine set up before auto-arm became the default still runs **manual arm**:
its `.env` keeps the old template's value until the producer switches it under **General
Settings → Feeds**, which shows the current mode. The Handover area always names the mode
the relay runs.

Per swap:

1. **Enter the next link early**: ~20–30 min ahead, from the panel's **Schedule**
   area (or the sheet's Schedule tab as a fallback). With auto-arm the off-air feed
   starts pulling it at once (a cold start of ~10–30 s) and the **Up next** card reads
   `warming up`, then `running warm`. With manual arm it just sits there.
2. **Manual arm only: arm the incoming (off-air) feed** a few minutes before the swap:
   press **ARM** in the panel's live column (it reads `ARM → STINT 4 (FEED B)` and
   always targets the off-air feed), or **ARM A** / **ARM B** in the Troubleshoot
   area's feed rows. The relay resolves and pulls it, a cold start of ~10–30 s, like
   POV Reload. The key turns amber while the feed starts and green once it is
   **serving**. (Arming onto a stream the other feed already pulls is refused, so a
   same-URL back-to-back can never double-pull.)
3. Wait for **NEXT** to turn green: the incoming feed is **serving**, your "ready to
   cut" signal. Then **cut to Splitscreen** with the **SPLIT** combo (covers the
   handover window; also sets **Race Control → Driver Swaps** for you).
4. **Press NEXT once.** The relay hands over to the incoming feed, shows the new
   commentator in the **Stint** scene, switches the audio, cuts the program to
   **Stint** (from the panel with the transition armed in the live column; the
   Companion's **Feeds Next** cuts hard), sets the HUD **Stint** / **Streamer** from the on-air Schedule row,
   and clears Race Control. The feed it cut away from moves to the stint after next:
   with auto-arm it starts pulling that stint once its link is in the Schedule, with
   manual arm it **stops** until you arm it. You do not pick Feed A or Feed B; correct
   the HUD from the panel's **HUD** bus if needed.

If you press **NEXT** before the incoming feed is **serving**, nothing is cut and
nothing is stopped. The current program stays on air; wait for the feed (with manual
arm, arm it first) and press **NEXT** again.

> **Why manual arm?** It saves the producer's bandwidth: arming just before the cut,
> plus the stop on NEXT, keeps it to one commentator stream between handovers, where
> auto-arm pulls two. Either way you check yourself that the commentators really send
> and react if one does not. `RACECAST_MANUAL_FEED_ARM` in the producer's machine `.env` holds the setting
> (`off` or `0` auto, `on` or `1` manual); a value set in the environment wins over the `.env`.

The relay also handles the audio (it mutes the off-air feed, unmutes the on-air one).
The Companion's **STINT A / STINT B**, **MUTE A / MUTE B** and **Feed A/B Toggle** are a
**break-glass fallback**: if the panel shows **OBS NOT REACHABLE** (the relay
cannot reach OBS on the producer machine), NEXT can't auto-cut, then use
**STINT A / STINT B** (and, if needed, the manual FEED/MUTE buttons) to cut by
hand; `/status` shows which feed is live. The panel cannot help here, because all its
OBS control goes through the relay; its emergency feed switch in Troubleshoot is for the
case where OBS is reachable but NEXT cannot hand over. The Companion STINT buttons switch the feeds and
their audio directly in OBS before they ask the relay, so they still work here; only the
producer's commentary mic of a local stint is left as it was, because only the relay
switches it.

## Showing a driver POV (plan ahead)

You can show a driver's own stream as a small picture-in-picture (bottom-right) over the
active feed in the **Stint** scene ([how it works](Relay-Mode#driver-pov-pip-optional)).
The one thing to know: **it is not instant.** Between "driver goes live" and "PiP ready
on the producer's machine" the relay still has to resolve and pull the stream, so start
the chain **a few minutes before** you want it on air:

1. **Order it early:** ask the driver to start their (unlisted) live stream and send you
   the watch URL: roughly **5 minutes ahead** is comfortable.
2. **Schedule it:** paste the watch URL into the shared sheet, tab **POV** (row 2),
   or use the POV row in the panel's **URLs** section, which also has a **name** field
   (free text, ≤20) for the on-screen POV label; one SAVE writes both URL and name.
3. **Pull it:** press **POV Reload**. The relay re-reads the cell and starts pulling.
   Resolving a live stream takes ~10–30 seconds; if the driver is **not live yet**, the
   relay simply keeps retrying every 15 seconds until they are, no harm, but nothing to
   show either.
4. **Verify it's ready:** the panel's FEEDS health line shows the POV state,
   wait until it says **serving**. (Still *connecting*. `CONN` on the strip
   pill, means it's resolving or the driver isn't live yet: don't show it;
   the PiP would be black.) No panel open?
   `http://<producer-tailscale-ip>:8088/status` shows the same: the `pov`
   block must say `"state": "serving"`.
5. **Show it:** press **POV Toggle**, a relay action (panel and Companion both call the
   relay, not OBS directly): the relay shows/hides the PiP in OBS and the whole HUD POV
   box (frame + name) follows it. Allow a couple of seconds for OBS to connect the first
   time. Audio is muted by default; **MUTE POV** / **VOL POV …** (page 2) if you want it
   audible.
6. **Done:** **POV Toggle** to hide, then **POV Stop** (frees the pull / bandwidth).

Two rules: **Reload before Toggle**, and **hide + POV Stop when done**. The PiP lives only
in the Stint scene (Program in solo): switching to Splitscreen/Interview/Standby auto-hides and
auto-silences it.

## Interviews

Interviews are over Discord voice. **Before** you cut to the Interview scene, confirm the
**producer has joined the Discord "Interviews" voice channel**, the audio comes from the
producer's local machine, so you can't join for them. Then switch to **Interview**: the key
brings in the Discord audio and mutes Feed A and B by itself. Show the lower-third. The conversation itself is moderated
from inside the voice channel by one of its participants: usually the final-stint
streamer. You can take that role, but it isn't yours by default: your job is the scene
and the broadcast audio.

---

New to the team? → [Who does what](Who-does-what). Something off? →
[If something goes wrong](If-something-goes-wrong).
