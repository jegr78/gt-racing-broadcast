# Race Engineer

Open **Console → Race Engineer** with your existing signed link or Discord login.
The producer enables **Allow Race Engineer** in the Control Center Telemetry controls. Assign the
additive Race Engineer Crew checkbox to each Engineer; Producers inherit access.
Directors, Commentators and Race Control require that explicit checkbox. Redeploy
the current Sheet webhook when adding the Crew field.

![Race Engineer analysis desk](images/console-race-engineer-desktop.png)

## Live values and analysis

The producer can replay a profile recording through the running relay. The desk
then reads **Replay · Recorded session and capture date · speed×** and receives the same source as
the broadcast HUD. It exposes a display label, never the producer's filename.

![Engineer desk receiving a replay](images/console-race-engineer-replay.png)

Every switch starts a separate pool, including stop and end of file. Live laps
driven during replay are absent from the live pool. With recording enabled their
details remain recoverable from the recording through the existing shared-reference
workflow. Without recording, those laps are lost. The desk states this limitation.

Lap and sector times use **m:ss.SSS** throughout the desk and Telemetry workspace
(for example, **2:05.678**). Time differences stay in seconds with a sign
(for example, **+0.125 s**); the live delta tile shows two decimals, as on the HUD.

Current lap, live delta, best completed time, race position and average fuel use lead
the desk. The live values come from the engine behind the broadcast HUD and the
driver dashboard, so all three show the same numbers. The live delta compares the
lap in progress with Lap A when someone chose it: your own pick, the shared pin or a
shared reference source. The tile names it (**Against pinned · Lap 17 · 1:30.000**).
Without such a choice it compares with the fastest clean lap of the session, as the
HUD does (**Against the fastest clean lap · 1:56.025**); a clean lap has no pit stop,
is not the out lap after one and has no gap in its data. A game pause does no harm: GT7 stops
the lap time meanwhile, and so does racecast. A chosen lap of
another car, of another or a not yet recognised track, or one whose detail is not
available, leaves the fastest clean lap in place. Before the first packet every live
value reads **N/A**. Under the current lap, **Predicted** is the lap time at the current pace:
the reference lap's time plus the live delta. Both read **N/A** until there is a
reference lap. **Best completed** is GT7's own best lap time; its note names the lap when
the session list holds it. **Avg fuel · L/lap** averages the fuel burned on every lap
driven from the line, in, out, pit and slow laps too; a refuel does not cancel it. This
is the value the HUD, the driver dashboard and the Driver Radio use. Below it, the tile estimates the laps left: the
current fuel level divided by that average (**≈ n laps left**). A second line gives the
time left (**≈ m:ss time left**, **h:mm:ss** from one hour): the laps left times the
average clean lap within 110 % of the best. Either line reads **N/A** when one of its inputs is
missing. Fuel, theoretical best and tyres follow, then large
speed/gear/RPM/throttle/brake/steering values. A tyre temperature takes the HUD's band
colour (cold, optimal, hot, critical) of the whole degree it shows.
Select the comparison before inspecting the charts; channel and distance controls
are attached to the chart. One line below the selection reports the comparison:
the distance the delta covers, the lap time difference, or why none is shown yet.
A loss carries a **+** sign, so gain and loss do not depend on color. As in the
broadcast HUD, an arrow next to the delta shows the trend over the last 1.5 s: **▲**
the gap grows (losing time now), **▼** it shrinks (gaining time now). Changes below
0.02 s show no arrow, and a new live lap starts the trend over.

**Shift points · lap in progress** lists each gear's reference RPM for the current car
next to the pre-cut RPM of its last upshift in the running lap, the difference and how
many upshifts were seen. The reference is the same full-throttle power-equality
estimate as in the Telemetry workspace, from the machine-local entry for the car;
ratios decoded from the car win over the stock source. It is not verified for the
event, and an early shift can be intentional (fuel, traction). An upshift whose phase
was not measurable reads **N/A**, never a number. Without a local entry the desk
names no target and points to **Telemetry → Data management → Shift references by
car**; the desk itself never downloads anything.

Beside the live values (below them on narrower screens) the **Track map** shows the
complete reference outline with the live car marker, and the **Program · OBS** tile
below it shows a still of the running OBS
program, refreshed about every 1.5 s, the same still Race Control shows. **Hide**
folds it to a small bar and the browser remembers the choice. The still is only
fetched while the tile is open and the tab is visible, and it stops with the access.

The desk reads the existing single GT7 source of a solo POV profile. Speed, gear,
RPM, throttle/brake, steering angle (degrees with **L**/**R**), race position, observed lap time, fuel and tyre temperatures refresh roughly
twice per second. Below them, an input trace draws throttle (green) and brake (red)
over the last five seconds, like the HUD trace. Every missing value reads **N/A**, without its unit (a single unreadable packet keeps the last reading, as on the HUD); explanatory status sentences stay prose. The observed lap clock
and live delta describe received data; neither advances without new packets.
Race position reads **P15/15**, for example, from GT7's own-car position and field
size. Missing or inconsistent readings read **N/A**. Completed lap options
include the position measured at the line when GT7 provided it. No gaps to
other cars are inferred. Receipt time (24-hour) and age of the last telemetry packet remain
visible. During a replay the line shows the recorded time in UTC instead.

Select **Session** and **Lap B** to inspect retained current or prior-session laps.
Sessions show the track, vehicle name and lap count; unknown names fall back to
the car ID. Shared session and reference-lap options include the producer's label.
Lap A is chosen by this precedence, highest first: a producer-shared **Reference
source**; your own pick in **Lap A**; the shared pin; the best lap. For the live lap the
best is the fastest comparison-eligible lap of the live session (same car and track,
and no known compound or settings contradiction); for an older lap B it is the fastest
eligible lap of B's session with the same car and track (or from the same session while
the track is unknown).

**Pin lap A** shares the lap currently shown as A with every Engineer on the desk. Only
a completed, comparison-eligible lap of the live session can be pinned. Race Engineer
crew and Producers can pin; the last write wins. The pin survives page reloads and ends
with its session, and when a replay starts or stops. Its detail is protected from
eviction; if the lap's detail is no longer kept the note reads **Pinned lap detail no
longer kept**. The note under the button reads **Pinned by name · Lap N**. While A is
the pinned lap the button reads **Unpin lap N**; while A is another pinnable lap (your
own pick) it reads **Pin lap A** and replaces the pin directly. A pin applies to Lap B
in the pinned session.

Your own pick is local to your browser. It is dropped when a new best lap appears, when
the pin changes, when it is no longer usable for lap B, and on page reload; A then
falls back along the precedence above. With **Follow live**, every new live lap becomes
B; A follows the precedence and is no longer set to the previous lap. When no
comparable lap is available the desk shows **No reference**. While lap B is
an out lap, pit lap or first lap of a stint, or while its track is still being
recognised in the first lap of a session, it chooses none and says so; a chosen
reference source stays selected. The charts use the same validated distance stations, sector
and context rules as the local Telemetry workspace. Blue is A, orange is B, delta is
B minus A. The current lap is provisional; future curve sections and incomplete
200 m sectors say **Not yet driven** in muted text. Missing measurements remain
**N/A**, and untimed lap zero reads **Out lap**. Confirmed best and theoretical values exclude it.
While the lap grows, comparison retains the latest completed observed prefix and
refreshes it in the background. Its displayed distance identifies that prefix.
The map uses the complete selected reference lap as its outline, or the latest
confirmed session lap when no reference is available. Before any lap of the session
completes, the downloaded racing line of the event's picked layout draws the outline
(see [Telemetry](Telemetry)). Its outline and full-distance
chart range stay stable while the live trace grows, including during preparation.
The displayed best uses retained eligible summaries. The theoretical best composes the
best **larger sectors** over the same retained pool, not an unlimited full-session
archive: the layout's selected sector variant, or the automatic provisional thirds
when no reviewed track definition exists. The desk proposes those thirds once per layout,
from the first regular complete lap, so every later lap is cut at the same points. It reads **unconfirmed** until reviewed
sectors and confirmed context back it. The tooltip also shows the 200 m mini-sector
sum; that is a diagnostic only, since picking the best of every 200 m runs below what
a driven lap allows.

Change the chart channel or distance limits to inspect braking, throttle, speed,
steering or gear. **Full distance** resets zoom. The map uses measured world
coordinates. The car marker comes from the latest measured snapshot, independently of
the selected lap endpoint. Missing coordinates and unrelated historical tracks
do not show a current car. Reviewed larger sections show named A/B times and gain or loss in separate groups
when both laps use the same confirmed definition. Expand each group to inspect its
diagnostic mini-sectors, or open the full diagnostic table below. A segment that
spans a section boundary appears in both affected groups; each section gain uses
its exact reviewed boundaries. Each group shows its distance range and the number
of its mini-sectors. On a lap in progress, the group the car is in says **Still driving**
and later groups say **Not reached**. Unconfirmed definitions retain their status.
A short trailing mini-sector is grouped with its predecessor for display; shared
analysis values are unchanged. Curves show their channel units, delta has a zero
line, and an empty comparison has a message, retains known distance and omits artificial axes. Turn labels
sit on the complete reference outline, also ahead of the car, avoid overlaps and have a textual legend. Declared settings and strategy use named
values rather than raw JSON. When the producer's relay has no track recognition data yet, the
desk says so next to the track, which reads **N/A**. Unknown tracks compare only within the same source and session; known
car, compound or strategy contradictions prevent the default comparison.

**Follow live** selects the newest active lap. Manually choosing a session or lap
turns it off. While it is off, new completed-lap notifications continue without
changing your chosen lap or zoom. Following live again or selecting the newest
current/completed lap clears the notice. Each browser has its own selection. Producer context revisions,
shared notes and limitations update without resetting that selection.

## Connection, history and access

Pause, menu, loading, preparation delay, stale telemetry and browser disconnection
have distinct labels. Five seconds without packets dims retained values.
A single failed request does not: the desk dims after three seconds without an answer, and the
receipt line names the last failed request with its time and reason.

GT7 numbers its packets and sends about 60 per second, so the relay counts the ones that
never arrive. The connection line shows `packets lost: x % (10 s)`, the share of packets
missing over the last ten seconds. When that share stays at 5 % or more for 20 seconds while
packets still arrive, the status reads **Lossy network** instead of **Telemetry live**, and
the Health Monitor shows a yellow `GT7 telemetry losing ... of its packets` line. Both point
at the console's Wi-Fi or LAN, not at racecast. The warning never pages Discord. No packets at
all stays **Telemetry stale**. `/telemetry/data` and the relay `/status` carry the counters
(received, lost, out of order or repeated, undecryptable, unparseable). A new GT7 stream (the
packet number jumps back, jumps ahead by more than ten seconds of packets, or packets return
after five seconds of silence) starts a new count. Recordings keep the counters, and the lap
index notes `N packets lost` on every lap that missed packets, so a gap in a trace can be told
apart from a driving gap. Such a lap still counts. The lap index uses the same five-second
silence rule, and packets the recorder itself had to drop on a busy machine do not count
as lost.

A browser
connection interruption keeps selection and zoom while it retries. A relay restart, and a
replay starting or ending, starts a new generation and clears the live selection and zoom.
The notice names which of them happened. A selected shared reference stays selected. Explicitly
shared recordings remain selectable historical sources and never replace live values.

Collection starts with the profile opt-in and incoming packets, without waiting for
an Engineer browser and without starting permanent recording. Without recording,
history is volatile and disappears on relay restart. Memory retains at most eight
sessions and 4096 completed laps. The newest sixteen are kept ready for use, at most
16 MiB, plus the protected current lap. Older laps stay available in compressed form, up to
256 MiB, far more than a 24 h race needs. **Evicted**, **pending** and **unavailable** detail
states are visible. Matching recorded detail is recovered locally in the background
once for all readers; discarded summaries no longer supply selectable live IDs.

The producer shares finalized reference recordings and context explicitly from
**Telemetry → Race Engineer access**, using a readable label. Engineers cannot
browse the archive. Revocation, deletion or source replacement clears a selected
reference with a notice. Role removal or disabling the profile opt-in clears the
protected desk and stops further polling. Already transmitted browser data cannot
be recalled. Reload after the producer restores access.

The desk cannot start recording, edit context, assign tracks, delete, export or
download full recordings, invoke AI or change broadcast controls. Use existing
**Crew chat** and your team's voice channel for feedback. No driver-message channel,
shared Engineer notes, video monitor or extra driver ingestion is added.

## Public desk

A league can open this desk to anyone with a link, without a login. It is off by default
and runs only on the league's [timing host](Race-Timing#hosted-live-timing-optional), a
Cloudflare Worker on the free plan. The relay sends the data there once, and Cloudflare
serves every guest, so the number of guests changes nothing for the streaming PC. Without a
timing host there is no public desk, and it has no Funnel page to fall back to. The desk has
a Worker and an address of its own, `telemetry-<profile>.<subdomain>.workers.dev`, apart from
the public timing's.

1. Set up the timing host once, or run `racecast timing-host deploy` again after an update.
2. Turn on **Telemetry → Race Engineer access → Open the desk to the public** in the Control
   Center, or run `racecast event public-desk on`. Both set `RACE_ENGINEER_PUBLIC=on` in the
   league profile.
3. **Start event** creates the link, **Stop event** ends it. **New link** or
   `racecast event public-desk --new` replaces it, and the old one stops working.

Guests see the live values, the input trace, the shift points, the track map, the running
lap and every completed lap of the event, however long the race is. Every lap is compared with the engineer's pin, or with the best lap while nothing is pinned. Guests
choose the lap, the chart channel and the zoom, but not the reference lap.

![Public desk without the crew parts](images/console-race-engineer-public.png)

**The public desk is live.** Fuel, tyres, compound and lap comparisons show before the
stream does, so opponents can read them too.

Guests never see the OBS program, the Crew chat, notes, shared reference recordings or the name of the person
who pinned a lap, and the page has no way to send anything. A guest's connection that sends
data is closed.

Speed, gear, inputs, delta and the car on the map move five times a second, the running
lap's charts follow every one to two seconds.

The relay holds the desk to 300 kbit/s of upload. A measured race on a 6 km track needed about 70 kbit/s, the same with one guest
and with 500. Without a guest it sends far less.

Each guest costs two requests of the free plan's 100,000 a day, plus two for every completed
lap they open. If the league also hosts the public timing on the same account, both share
the plan's daily limits, and the relay counts them together. For a 24 h event the free plan
carries only one of the two around the clock, the public timing or the public desk.

Guests see laps begun after **Start event**. Laps driven before it stay private, and while
the producer replays a recording, guests see no data. If nobody stops the event, the link
closes after 36 hours. Guests need a current browser, on an iPhone or iPad iOS 16.4 or newer.

## Smaller screens

Desktop and tablet place the charts beside the map. Smartphone stacks them while
keeping comparison feedback, source/lap selection, channel/zoom controls and
reviewed section summaries available. Its main values use two columns. Context,
notes, shared references and Crew chat follow the analysis on every screen.

![Compact phone view](images/console-race-engineer-phone.png)

See [Control Center activation and sharing](Control-Center#race-engineer-activation-and-reference-sharing)
and the [Console access mechanism](Console#race-engineer-access).

Live shift phases use packet timestamps, including accelerated replay. A new GT7
session clears its lap observations even when the car and lap number stay the same.
