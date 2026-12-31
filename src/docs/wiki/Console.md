# The Console launcher

> Run the Race Control desk? See the visual [Race Control onboarding deck ↗](https://jegr78.github.io/gt-racing-broadcast/race-control.html). All crew decks: the [onboarding decks ↗](https://jegr78.github.io/gt-racing-broadcast/).

`/console` is the **single page** every crew member opens. There are no separate URLs per
surface: one page adapts to the signed-in person's role and shows only the cards they are
allowed to use: nothing more.

![The /console launcher, role-adaptive cards: Commentator Cockpit, Race Control, Director Panel, Web Buttons, and the universal Health Monitor](images/console-landing.png)

## How it works

The producer shares **one Console link** (the same `/console` URL for everyone). Opening
it shows a **Login with Discord** button; after signing in, the relay matches the person's
Discord handle to the league's crew roster (the Crew tab ∪ the live schedule) and renders
their role's cards. Roles are resolved live on every request, so adding someone, or
changing their role on the roster: takes effect immediately, with no link to re-send.

> **Fallback: personal sign-in links.** A league that hasn't set up Discord login can
> instead hand out per-person signed links (`racecast links`): opening one signs that
> person in directly, no Discord needed. Setting up Discord login is the
> [League-Owner Setup](League-Owner-Setup) job; issuing/revoking the fallback links is in
> [Console & cockpit setup](Console-Setup#personal-sign-in-links-fallback-issue--revoke).

Either way the page works **over the tailnet** (e.g. a phone with the Tailscale app) **or
over the public Funnel** (`racecast funnel on`, no Tailscale account needed on the crew
member's side). See [Remote access & the Funnel boundary](Remote-access) for the full
security model.

## The cards

| Card | Path | Who sees it |
|---|---|---|
| **Commentator Cockpit** | `/console/cockpit` | commentators (on the schedule or flagged **Commentator**) |
| **Race Control** | `/console/race-control` | crew flagged **Race Control**, and every **producer** |
| **Director Panel** | `/console/panel` | directors: and every **producer** |
| **Web Buttons** | `/console/buttons` | directors / producers (requires Companion ≥ v4.1.0) |
| **Race Engineer** | `/console/race-engineer` | crew flagged **Race Engineer**, and every **producer**; it opens once the producer allows it ([below](#race-engineer-access)) |
| **Health Monitor** | `/console/health-monitor` | any authenticated person |

A **producer oversees the whole event**, so the **Producer** crew flag automatically
grants the **Director** and **Race Control** roles too: a producer always sees the
Director Panel, Web Buttons and Race Control cards and can both monitor and steer the
broadcast: without a separate Director or Race Control flag. (The producer-only
stint takeover still requires the shared producer step-up secret.)

Each card leads to the same page as its tailnet equivalent: `/cockpit`, `/panel`, and
the Companion Web Buttons board at `:8000/tablet` respectively, but reached through
the role-gated `/console` mirror, with API calls transparently routed to the correct
endpoints.

### Race Control desk

**Race Control** is the race desk: it raises the full **RED FLAG**, maintains the driver
race data (corrections, estimates, retirements, driver names, tyres) and shows a live
**program preview**, the **streamer / stint schedule**, the **race timer** and **crew
chat**. It switches **no scenes or feeds**; the director keeps every other program
control, including the driver dashboard's on-air switch. When the league allows graphic
takes, the desk can put graphics and flag graphics on air (see [Graphics](#graphics)
below). The **crew chat is two-way** and is the desk's working channel: the
operator is expected to **post race-control information** for the crew (e.g. a
drive-through / DSQ for a team, a car's rejoin time, a team that can't field a driver for
the next stint, a team retiring from the race) and to **direct the commentators** through
it (e.g. "cut to car #7, P3"). Messages post under the operator's own name. Flag a person
for it with the **Race Control** column on the Sheet's Crew tab (or the Control Center crew
editor); the role string is `race_control`. The schedule it shows is **redacted**: stream
URLs never leave the tailnet, the same boundary as the producer-takeover status, so the
desk is safe over the public Funnel.

The desk is a fixed frame of four columns, like the [Director Panel](Director#the-director-panel),
so the race controls never scroll away:

- **Areas** (left): **Race** (the [starting grid](Race-Timing#starting-grid) before the start, race order, gaps and disconnect events), **Drivers**
  (requests with Approve and Reject, approved drivers, readiness, senders with Move and
  Disconnect), **Corrections** (DNF and Undo DNF, a DC recorded by hand, rejoin and driver change, estimates,
  corrections, driver names, fastest lap), **Qualifying** (Set time, Add lap, Delete
  time), **Dashboard** (tower and public delay, tyres), **Graphics** (flag graphic, graphics,
  schedule; a solo profile has no schedule card, and its live column reads **Solo broadcast, no schedule**), **Note** (note to commentator; a solo
  profile has no **On air** target), **Setup** (track layout, invite and timing
  links, race recording, race timer) and **Troubleshoot** (the relay connection). A dot
  marks an area that needs attention, e.g. `3 waiting` on Drivers or an open disconnect
  on Race. In qualifying the desk opens **Qualifying** by itself, once per switch, and
  from there back to **Race** when qualifying ends. On a phone it never leaves the **Live** or
  **Chat** tab by itself; the dot on **Quali** marks the session. A reload shows the area
  you last picked, never one the desk opened by itself.
- **Live column**: a small program preview with **Hide** (hidden, the race controls move
  up), what is on air, and the race controls: the finish mode (in a single lobby also
  its lap count), **Final lap**, **Finish**, **RED FLAG**, **SAFETY CAR** and **VSC**
  (one click sends it out, the next brings it in, the other one replaces it; they work
  without driver telemetry too), the **HUD message** row
  (Race Control desk only: **Formation Lap**, any message of the league's Configuration
  list, **Clear message**; **Final lap** also shows `Final Lap` on the HUD, `Formation
  Lap` leaves by itself when the race starts counting, and `Final Lap` turns into
  `Chequered Flag` once the leader has the flag), and while the red flag is out
  the restart mode, **Restart released** and, until a car of the restart left its box,
  **End race: frozen result**. RED FLAG, SAFETY CAR and VSC put their flag on air as the
  league chose under [`FLAG_ON_AIR`](Configuration): the flag graphic, the HUD flag chip,
  both or nothing; **Restart released** and the Safety Car coming in show the green flag,
  and the leader's finish the chequered one. Without a green image or word, green takes
  the flag off air. The desk says when a part did not go on air, for example a missing
  word in the Flag column. A RED FLAG after the first box exit of a restart asks **New crash** or
  **Same restart again** right below it. A team whose next driver left the box before
  its old car stood gets a red box there too, one line per team with **Change now** from a picked point
  and **Keep old car**, until Race Control decides
  ([Driver telemetry](Race-Timing#driver-change-hiccups)). The lap line shows the field lobby, the newest one a team changed into, against its stint's lap count. The
  desk's status line and its last change sit below them.
- **GO countdowns**: a window over the chats, opened by itself for a staggered restart or a
  rejoin time, with one countdown per car until its GO. **GO countdowns** in the Fix area
  opens it by hand. Details: [Driver telemetry](Race-Timing#red-flag-rejoin-and-corrections).
- **Stint laps** in the Race area, in endurance: each stint's lap count from the
  Schedule's `Laps` cell and, with [classes](Race-Timing#classes), one column per
  class from its `Laps <Class>` cell. A change applies at once and reaches
  the Sheet in the background; a row the Sheet has not taken yet says so.
- **Track map** on top of the right column, above the crew chat: each car as a numbered
  dot on the layout's racing line, from the race table's own live data without the
  dashboard delay; in qualifying each car with a live sender. It stays hidden until the relay has the
  line for the picked layout, and dims with the tables while the relay does not answer.
  On a phone it sits in the **Chat** tab above the chats.
- **Race start** in the live column takes two clicks. While the red flag is out it shares a
  line with **Formation Lap**, and its note is the tooltip. Pressed once the cars stand on the
  grid, it clears the lobby laps and arms the race timer, which then starts by itself
  on the first race lap. It is locked, with the reason, while the race timer has
  started (**Reset** of the timer or the director's unlock releases it), while a
  Sheet-synced relay has not read the Timer tab yet (the Sheet answering or the
  director's unlock with the timer kept releases it, then the timer needs **Start** by
  hand; **Reset** does not), and once the armed race counts (a new
  event, the director's one-time unlock or a race reset from the tailnet releases it;
  a relay restart keeps it). While the race already counts or has finished, the first
  click warns that Race start drops the counted laps or the result, and the
  confirming click proceeds. Without a formation lap on a layout whose grid lies past the finish line,
  GT7 counts lap 1 on the grid, so Race Control presses **Race start** at the green flag.
  Details: [Race Timer](Race-Timer).
- **Selected area** (middle) and the **chats** (right): crew chat above the broadcast chat.

![Race Control desk: area navigation, the live column with program preview, on-air line and race controls, the race order in the Race area, and the track map above the crew and broadcast chats](images/console-race-control.png)

The schedule marks the stint on air with **ON AIR** and the stint already loaded on the
other feed with **NEXT**, each with its feed letter. The **Track layout** card shows the
event's GT7 layout and lets Race Control change it, for example when the card reports that
the first complete lap matched another layout (see [Telemetry](Telemetry)).

The driver telemetry controls are the same as in the Director Panel's **Race** area
([Director](Director#driver-telemetry)), except the dashboard's on-air switch: putting it
on air stays with the director. Its `RED FLAG` is the full one: it raises the
Standby Cover, sets the HUD banner *Red Flag - Race Suspended* and holds the race, and
it says when the cover or the banner could not be set. **Restart released** lowers the
cover when this desk raised it and puts back the banner its RED FLAG replaced (empty if
there was none); a cover or banner the director raised stays until the director lowers it.
Its message names a cover this desk did not raise, and in red a cover or banner it could not lower.
The relay saves which cover and banner this desk raised, so Restart released still lowers
and clears them after a relay restart. From RED FLAG until the
live gaps return after Restart released, the Race area shows the restart panel first:
the restart point, the restart stint, the restart order with each car's data and **Swap**
([Driver telemetry](Race-Timing#red-flag-rejoin-and-corrections)). Until a car of the
restart left its box, **End race: frozen result** ends the race instead: the standings
shown under the flag become the result. It lowers no cover and clears no banner. Every
action is logged with the person's name.

The **Drivers** area's **Driver requests** lists the drivers who registered on the invite
link and wait for approval, one line each. A second line shows up only when a request was
edited, is a duplicate or lost its connection. Compare each with the car in the GT7 lobby, correct the
name, team or stint if needed and press **Approve**, or **Reject** it. **Approve all
waiting** approves the waiting requests on screen exactly as **Approve** on each would,
including your edits, and names the ones that stay waiting, for example one whose team
left the roster. A request that arrived after the list was shown stays waiting. The
Live column shows a line with the number of waiting drivers and **Open Drivers**, which
opens this area. The relay uses no
telemetry of a driver before the approval. Details are in
[Driver telemetry](Race-Timing#approving-drivers).

![Race Control desk, Drivers area: fourteen waiting driver requests with Approve all waiting and Reject all waiting above them, each request with its name, entry and stint fields](images/console-race-control-drivers.png)

**Setup** holds the **race recording** (start and stop, a CSV download) and **Race** its
disconnect events: the event list with **Confirm DC** and **Dismiss**, and **Show
standings** with a choice of 5 to 30 seconds before the last packet, which opens the frozen
standings page. **Corrections** records a DC by hand for a car Race Control saw leave the
lobby, now or 5 to 30 seconds ago, with **Record DC** and a second click; the event list
shows it as **DC by hand at** its time and offers **Withdraw DC**. Race Control and the
director can use all of it. Details:
[Driver telemetry](Race-Timing#race-recording-and-disconnect-events).

### On a phone

The Commentator Cockpit and the Race Control desk share one frame: areas on the left, a live
column, the selected area and the chats. On a narrow screen (820 px and below) the on-air
banner, the race timer and a critical director cue stay at the top while you scroll. A tab
bar at the bottom shows one part of the page at a time:

| Page | Tabs |
|---|---|
| Commentator Cockpit | **Live** (program, Message director, Race Control notes), then one tab per area: **Timing**, **Stint** (stream-link submission and stint plan), **Graphics**, **Notes**, and **Chat** (crew and broadcast). The Stint tab carries the My stint dot |
| Race Control | **Live** (program, race controls), then one tab per area: **Race**, **Drivers**, **Fix** (Corrections), **Quali**, **Tyres** (Dashboard), **Gfx**, **Note**, **Setup**, **!** (Troubleshoot), and **Chat** (crew and broadcast). The bar scrolls sideways and carries the areas' attention dots |

The page remembers the last tab; the tab and the area are one choice. On a wider screen
both pages keep their multi-column layout.

### Graphics

Both pages show the league's broadcast stills as tiles. Tap a tile to see the graphic
large in the page. A tile with a red frame and **ON AIR** is in the broadcast right now.

The league decides whether the crew may put graphics on air, with `GRAPHICS_TAKE` in its
`profile.env` (see [Configuration](Configuration)). It is off unless the league sets it.
The director can change the mode per role during the event; it returns to the league
value when the relay restarts. With `GRAPHICS_TAKE=direct`:

- Commentators and Race Control get **Put on air** / **Take off air** on each graphic the
  broadcast can show. Graphics that exist only in the Sheet stay view-only.
- Only one graphic from the crew is on air at a time: a new one replaces the previous crew
  graphic. Graphics the director put on air are never touched.
- A graphic can only go on air while its scene is on air, so a Stint graphic is locked
  during the Splitscreen and the tile says why.
- Of the crew roles, only Race Control sets the **flag graphic** (Green, Yellow, Red, Safety Car, Virtual
  Safety Car, Checkered) in the **Graphics** area. The area offers only the flags whose
  `Flag …` row is linked in the Sheet **Assets** tab. One flag is shown at a time. The
  director has the same flags as **FLAG GFX** on the Director Panel.
- Every take posts a line in the crew chat, for example "RC 2 put Flag Yellow on air".

With `GRAPHICS_TAKE=request`:

- Each graphic gets **Request** instead of **Put on air**. The request goes to the
  director, who takes or declines it. A request may be sent while its scene is off air.
- The tile shows **REQUESTED** while the director decides, and afterwards "Declined by the
  director" or "Request expired" (after 60 s without an answer).
- A graphic the crew put on air, or the director took from a crew request, can be taken
  off air by the crew directly. Graphics the director put on air stay with the director.
- Race Control still sets the flag graphics directly.

The director keeps every control in the Panel and can take any graphic off air.

> **Naming note:** the role shares its label with the HUD **Race Control** banner (the
> Setup-tab `Race Control` field shown on the lower third, set by hand only by the
> director). They are different things: the role is `race_control` (Crew tab), the
> banner is `racecontrol` (Setup tab). The role sets that banner through its `RED FLAG`, to *Red Flag - Race
> Suspended*, and through its HUD message control (a message of the Configuration's Race
> Control column, **Formation Lap**, **Final lap**). **Restart released** puts back the
> previous banner when its own RED FLAG set it.

Every card opens **in the same tab**. Every destination carries a **`← Console`**
back link in its header that returns to this launcher, so there is clean
forward-and-back navigation without relying on the browser history. The Web Buttons card
opens a thin `/console/buttons` wrapper that embeds the Companion board in an iframe and
hosts that back link (Companion's own page can't carry it); the buttons themselves are
unchanged. The back link is shown only under the `/console` mount: at the tailnet
`/cockpit` and `/panel` URLs there is no launcher to return to, so it stays hidden.

A person can hold multiple roles (e.g. a commentator who is also a director); all
their cards appear on one landing page. Roles are resolved live from the Crew tab and
the active schedule on every request, so a role change takes effect immediately without
re-issuing the link.

## Race Engineer access

Assign the additive **Race Engineer** Crew checkbox, then redeploy the current
[Sheet webhook](Sheet-Webhook) so the new field persists. Producers inherit
Engineer capability. Directors, Commentators and Race Control need the explicit
checkbox; an Engineer alone receives no broadcast controls. Existing Crew chat
remains available and feedback uses the team's voice channel.

The producer enables **Allow Race Engineer** in the local Control Center's
**Telemetry** view of a solo POV profile. The switch defaults off. The Console
launcher shows availability; `/console/race-engineer` and its access check require
a valid current Console identity, current Engineer capability and current profile
opt-in on every request. Removing a role or disabling access clears an open
protected page on its next poll. No localhost Control Center API is funnelled.

Producers explicitly share historical references in the same Telemetry card. A
grant includes analysis context and notes, uses a stable recording identity and
never allows browsing the entire archive. Revoke a reference there to stop future
reads. Previously transmitted browser data cannot be recalled. Deletion or
replacement invalidates a grant; review and share a changed source explicitly.

The [Race Engineer desk](Race-Engineer) provides live instruments, current and prior
lap analysis, shared historical references, context and Crew chat. Select laps and
zoom independently of other Engineers; no operational controls are exposed.

![Race Engineer analysis desk](images/console-race-engineer-desktop.png)

The relay collects shared live analysis whenever the profile's Engineer switch
is enabled and accepted GT7 packets arrive. It does not wait for a browser and does
not start recording. Confirmed laps use GT7's lap time and the same validated traces
as recording analysis; unfinished laps stop at observed distance. Five seconds
without packets marks retained measurements stale. Game pause, loading and menu
states remain distinct.

Memory is finite: eight sessions, 512 lap summaries, sixteen detailed completed
laps and 16 MiB of serialized detail data, plus the protected active lap. Older
session details go first, then oldest completed details in a long current session.
Evicted details are explicit. With a matching recording, local background reads
can restore them; without recording, history is volatile and disappears on restart.
Recovered recordings remain history. Authorized analysis routes now provide thin current
values, version-aware history, asynchronous lap/reference detail and shared A/B metrics.
See the [Engineer guide](Race-Engineer) for selection, reconnect and compact-phone behavior, and the
[analysis API contract](https://github.com/jegr78/gt-racing-broadcast/blob/main/src/docs/design/race-engineer-api.md)
for identities, states and limits.

## Further reading

- [League-Owner Setup](League-Owner-Setup): how to configure Discord OAuth, register
  redirect URIs, and maintain the Crew tab so crew members can log in with Discord.
- [Remote access & the Funnel boundary](Remote-access): security model, the Funnel
  mount, and how roles are authorised.
- [Commentator Cockpit](Commentator-Cockpit), the commentator-facing cockpit in detail.
- [Director guide](Director): the full Director Panel reference.
- [Companion (button config)](Companion): the Web Buttons board and how to configure
  Companion buttons.

---

> This page is generated from `src/docs/wiki/` in the
> [main repository](https://github.com/jegr78/gt-racing-broadcast): don't edit it
> here by hand. See [Build & maintenance](Build-and-maintenance).
