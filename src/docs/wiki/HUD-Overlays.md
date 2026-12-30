# HUD overlays

> New here? The visual [Overlay Package Designer deck ↗](https://jegr78.github.io/gt-racing-broadcast/overlay-designer.html) walks the builder + live preview; this page is the operator reference.

> Operator reference for restyling the on-screen HUD (including the race timer) per league.
> Profiles in general are covered in [League profiles](Profiles).

The relay serves the lower-third **HUD**, which **includes the race timer**, as one
shared page, the same `hud.html` for every league. A league can **restyle** it: reposition
elements, change fonts and colors: **without forking** the page, by shipping a small CSS
override (and optional fonts) in its profile.

Team names shrink between the slot's maximum and minimum font sizes to fit its
content width, including left, center and right alignment. Text that cannot fit at
the minimum remains clipped. The example below uses the same long name in all
three alignments.

![Team names fitted in left, center and right aligned slots](images/hud-team-name-fit.png)

Every other text box can fit the same way when the league opts in: set
**Auto-fit max (px)** and **Auto-fit min (px)** on the box in the overlay builder
(`--fit-max` / `--fit-min` in the page's CSS). This works on every page the builder
edits: the HUD, the Splitscreen labels and Split HUD, and the Intermission chat
panel. A long text then shrinks from max down to min whenever its content changes;
without an Auto-fit max the box keeps its fixed font size. The fit measures the width
of one line, so it suits single-line boxes (names, titles, labels). A hidden box keeps
its last size until it shows again. Picture and frame boxes (logos, flags, the POV
frame) have no font and no auto-fit.

Team names always fit and keep their own **Name max (px)** / **Name min (px)** pair
(defaults 30 / 16), so their box offers no separate Auto-fit pair.

## Where it lives

A league's overlay styling sits in its profile folder:

```
profiles/<name>/overlay/hud.css           # restyle the HUD (incl. the race timer)
profiles/<name>/overlay/intermission.css  # restyle the Intermission broadcast-chat panel
profiles/<name>/overlay/splitscreen.css   # independent Endurance feeds, labels and HUD
profiles/<name>/overlay/fonts/            # optional custom font files
```

`profiles/example/overlay/` ships as a commented template. All CSS files are **optional**:
an empty or missing file means the base look is used unchanged.

## How it works

The base `hud.html` and `intermission.html` stay shared. The relay serves the active
league's CSS at fixed paths:

- **`/hud/override.css`** ← `profiles/<name>/overlay/hud.css`
- **`/intermission/override.css`** ← `profiles/<name>/overlay/intermission.css`
- **`/splitscreen/override.css`** and **`/splitscreen/hud/override.css`** use the saved
  Split stylesheet; before its first save, the dedicated Split HUD inherits `hud.css`.

Each base page links its override **last** in `<head>`, so any rule in the league CSS
**wins the cascade** over the page's own styles. The CSS is read **per request**, so editor
saves apply without restarting the relay.

Custom fonts are served at **`/overlay/fonts/<file>`** from `profiles/<name>/overlay/fonts/`.
Reference them with a normal `@font-face`:

```css
@font-face { font-family: "League"; src: url(/overlay/fonts/League.woff2); }
```

## Overridable elements

The base HUD (`hud.html`, a 1920×1080 canvas, elements positioned from the top-left)
exposes these ids:

| Id | Element |
|---|---|
| `#stint` | the stint / label line |
| `#session` | the session line |
| `#streamer` | the commentator/streamer line |
| `#round-top` | the round header |
| `#round-flag` | the round country flag image |
| `#round-country` | the round country text |
| `#team1-…` `#team2-…` `#team3-…` | the three podium tiles, each is a group of independent slots: `-bar` (colour bar), `-logo` (brand logo image), `-num` (car number), `-name` (team name), `-brand` (brand/model text), `-quali` (qualifying best lap) |
| `#race-control` | the race-control line |
| `#flag-status` | the flag chip |
| `#league-logo` | the league logo |
| `#chat` | the stream chat |
| `#race-engineer` | the AI Race Engineer message ([Driver radio](Driver-Radio#hud-slots)) |
| `#coach` | the AI Coach review |
| `#tele-panel` and the `#tele-…` slots | the telemetry block of a solo POV profile: `-tyres`, `-delta`, `-pred`, `-fuel`, `-top`, `-clock`, `-avg`, `-dist`, `-car`, `-steer`, `-trace`, with a `-lbl` label slot for pred, fuel, top, avg and dist |
| `#clock` | the race-timer digits (merged into the HUD) |
| `#pov` | the POV picture-in-picture frame (position + background/border) |
| `#pov-name` | the POV on-screen name label (free text from the POV tab's `name` column) |

The POV box (frame + name) is shown only while the POV PiP is toggled on (driven by the
relay's `pov_shown`, via `/hud/data` `povActive`).

The HUD shows `#webcam` only on a solo relay (`/hud/data` `solo`), in a commentary and
in a POV profile; an endurance HUD never shows it and the builder does not offer the slot
there. In a solo profile, `#webcam` (the webcam frame) and `#tyres-capture` (the tyres/fuel
crop box) also drive OBS sources: their box sets the position and size of **Solo Webcam**
and **Solo Tyres/Fuel Capture** in the Program scene, and hiding the slot
(`display: none`, or hiding it in the builder) hides that OBS source too, so the choice
travels with `profile export`. `racecast setup` writes it into the OBS import in both
directions: a hidden slot's source is hidden, any other is shown. A relay start, an event
start, `racecast obs refresh` and a backup restore only **hide** a source whose slot is
hidden; they never show one, so a webcam the director switched off on air (the panel's
`WEBCAM` key) stays off. `#pov` only places Feed POV; showing
and hiding it stays with the director's POV toggle.

## Team colours and qualifying lap

Three more overrides, all optional and driven by Sheet data rather than columns in the
table above:

| Id / hook | Fed by | Meaning |
|---|---|---|
| `#team1-bar` `#team2-bar` `#team3-bar` | — | An empty box behind each tile's logo/number; the base HUD ships it with no background, a profile paints one |
| `#team1-quali` `#team2-quali` `#team3-quali` | [Quali Times tab](Sheet-Template#quali-times-tab) | The car's qualifying best lap text |
| `--team-bg` / `--team-fg` | Configuration tab `BG Color` / `Text Color` | Set on **every** slot of a tile (not just `-bar`), so one CSS rule colors the whole tile |
| `body[data-mode="race"]` / `body[data-mode="qualifying"]` | the relay's live mode | Gate any rule on race vs. qualifying |

```css
#team1-bar, #team2-bar, #team3-bar { background: var(--team-bg, #000); }
body[data-mode="qualifying"] #team1-quali { display: none; }
```

**Always give `var()` a fallback.** When a colour cell is blank or rejected the HUD
removes the property entirely, so a bare `var(--team-bg)` becomes invalid and the bar
renders **fully transparent**, the tile loses its chrome instead of degrading to a
neutral. Blank is the normal state for every league that does not fill the columns.

These publish data, not a new control surface, no panel field, no Companion button. The
colours are static per league/team; the lap times are maintained once between qualifying
and the race: see [Sheet-Template](Sheet-Template#quali-times-tab).

## Editing: the visual builder

In the Control Center's **Profile** view, the **Overlay Builder** lays out every HUD slot
visually on one canvas: the lower third, the **race timer** clock and the **POV** frame
together: no CSS required. Click a slot to select it, drag it to reposition, drag the
corner/edge handles to resize, and set position, font, color, background (and, for the POV
box, border style/color/width) in the property panel. The fields **pre-fill** with each
slot's current template values, so you always see real numbers to adjust from. **Pop out ↗**
opens the builder in a larger modal over the Control Center; **Save** writes the files;
**Apply in OBS** reloads the browser source (the same as `racecast obs refresh`);
**Preview ↗** opens the live HUD preview at `/hud/preview` (the real base page with
live Sheet data over your `Overlay.png` frame).

![Overlay Builder with the Webcam selected and aspect-ratio controls beside its dimensions](images/cc-overlay-builder.png)

### Keep proportions while resizing

**Lock aspect ratio** links Width and Height for both the resize handles and the
numeric fields. It starts enabled for Webcam and Capture frames and disabled for
other elements. Enabling it keeps the current shape; it does not assume every
capture is 16:9. The choice is saved separately for each element and scene.

Use **Aspect ratio** to repair a stretched frame with **16:9**, **4:3**, **1:1**,
or a **Custom ratio** such as `3:2`. A preset retains the width and position and
adjusts the height. **Keep current ratio** locks the existing shape without
resizing it. Hold **Shift** while dragging to temporarily switch the lock. After
a free resize, an enabled lock retains that new shape.

Undo/Redo includes the paired dimensions and lock setting. Grid snapping applies
to the leading dimension; the other follows the ratio. Save retains the setting;
**Apply in OBS** uses the resulting dimensions as usual.

### Splitscreen layouts

Endurance profiles also offer **Splitscreen** in the scene selector. Move and
resize **Feed A video** and **Feed B video** with the mouse or numeric bounds.
OBS fits each video inside its box while preserving its aspect ratio. The canvas
uses labeled placeholders and the profile's existing `Overlay.png` as a reference,
so you can design without feeds or OBS. Solo profiles keep their single-feed areas.

Each feed carries its own CURRENT/NEXT label. Select **Feed A label** or **Feed B
label** to style or hide it. **Right offset** moves a label left for positive values;
**Vertical offset** moves it down. Both start at zero relative to its existing
anchor. Moving or resizing a feed keeps that anchor at the feed's top-right edge.
The labels keep their usual slight overhang above the video.

Choose **Equal side by side** to restore the standard boxes, or **Large A +
secondary B** for an asymmetric starting point. Templates affect the draft and
support Undo. You choose the A/B geometry; CURRENT/NEXT updates change label text
and hide inactive NEXT, while retaining the chosen positions. Hiding a label
never hides its video.

The first edit copies your current HUD design and retains existing Splitscreen
CSS. **Save** writes `layout-splitscreen.json` and `splitscreen.css`; subsequent HUD
edits are independent. Existing label CSS stays verbatim and retains precedence
over generated styles. Its old top/right coordinates keep their meaning; the new
label offsets add to that anchor. The editor warns when advanced CSS overrides a
property. Profile export/import and Look backup/restore include the saved design.

**Apply in OBS** refreshes the two Splitscreen browser sources and updates only
that scene's A/B bounds, plus existing feed-cover bounds. It keeps the current
scene, feed visibility, ingest, handover state and audio routing. Stint and
Intermission keep their own layouts. Ordinary OBS refresh/startup also synchronizes
the saved Split geometry; the existing SPLIT live controls still own visibility
and audible commentary.

An older collection needs an updated import containing **Splitscreen HUD Overlay**
in the Split HUD group. Use Setup to export the updated collection, then import it
in OBS when appropriate for your production. Apply reports a missing browser/source
or disconnected OBS instead of claiming success. The additional browser shares the
existing race/timer data and introduces no extra video ingest. Before your first
Split save, it uses the existing HUD stylesheet to preserve the old appearance.

![Endurance Splitscreen builder with independent video bounds, labels and HUD](images/cc-splitscreen-builder.png)

### Intermission layouts

Choose **Intermission** in the builder's scene selector. In Endurance, position,
resize, style or hide the public broadcast-chat panel over `Intermission.png`.
Solo POV and Solo commentary also offer **Webcam** and **Capture** frames. These
reuse the configured OBS sources; the editor displays labeled placeholders and
does not open the camera. Capture is below webcam, and chat stays above both.

The stream chat in the HUD and the chat panel on the Intermission show whole messages
only: when the box is full, the oldest message leaves completely. The newest message
always stays. If it is taller than the box, its beginning shows. While YouTube and Twitch
messages mix, the Intermission panel puts the platform's logo ahead of each author.

Each scene has its own CSS and `layout-<page>.json`. Switching scenes preserves
unsaved drafts in the current browser session. **Save** persists only the selected
scene; HUD chat and Program video geometry stay independent. Existing
`intermission.css` imports into advanced CSS unchanged and keeps precedence over
the generated fields. Remove a conflicting advanced rule to let a field control it.

**Apply in OBS** applies saved Intermission video positions and visibility,
restores its saved chat visibility and refreshes its browser source. It does not switch scenes or change audio mutes.
Showing capture video does not unmute game audio. If OBS reports a missing source,
update/re-import the profile's scene collection. Automatic relay startup and
`racecast obs refresh` respect live visibility overrides and only hide video items;
they never reveal a camera an operator hid. **Preview** opens `/intermission` for a live chat check;
the complete video composition is visible in OBS.

Layouts travel with profile export/import and Look backups. Existing profiles
retain their appearance until edited: Solo POV initially shows webcam, Solo
commentary hides it, and capture starts hidden in both.

![Intermission builder with independent chat and Solo video frames](images/cc-intermission-builder.png)

The **Starter layout** picker offers **Background + chat** and **Break + goals**
in both profile kinds. Solo also offers **Webcam + chat** and
**Capture + webcam + chat**. Selection changes editable slot geometry/visibility
only and supports Undo. It preserves fonts, advanced CSS, profile assets and goal
values. Save the result, then use **Apply in OBS**. A conflicting advanced CSS
rule still wins over a template's fields. **Break + goals** hides chat and video;
it also works as a plain background when no goals are configured.

The Director Panel's **Intermission** area and Companion's **BREAK** buttons
change live visibility separately from this design. These overrides survive
scene changes, browser reloads and relay restarts on the same producer machine,
until **Restore saved defaults** or an explicit layout Apply. They live in
`runtime/<profile>/intermission-live.json`, outside profile exports and Look
backups. OBS remains the truth for video, including manual OBS edits. Automatic
refresh never turns a source on; a live show override prevents a hidden design
default from turning that video off. After a manually hidden source, a saved live
show override does not turn it back on. Manual OBS changes appear immediately in
the panel; automatic refresh still honors the last relay override. Explicit restore may reveal a camera
enabled in the saved design. Disconnected/missing sources report unknown instead
of a guessed enabled state. Chat hiding leaves the browser's video frames intact.

The canvas renders the real base page with **sample data** over your league's
`Overlay.png` frame, so you position against the actual broadcast graphic. The per-slot
**font** dropdown (and a global body font) offers the league's own uploaded fonts plus the
machine-wide **font library** (see below); a profile-specific font can also be uploaded
under **Fonts & advanced CSS**, where **advanced CSS** is a raw escape hatch appended
verbatim after the generated rules.

### Driver dashboard layout

Choose **Driver dashboard** in the builder's scene selector to place and style the
[driver dashboard](Race-Timing#on-air-and-in-the-cockpit): the lap and session
header, the timing tower, the fastest lap row and the track map. It has its own
`drivers.css` and `layout-drivers.json`; **Apply in OBS** reloads the page.

![Driver dashboard builder with the timing tower selected and its Brand logos toggle](images/cc-drivers-builder.png)

### Fonts: a machine-wide library

A curated set of broadcast-friendly Google Fonts **ships with every install** and is
offered in the Overlay Builder's font pickers, no download step. To use a family that
is not in the set, type its name in **General Settings → Overlay fonts** (or open the
**Browse Google Fonts** link to find the exact name); it is self-hosted once into the
machine-wide library (`runtime/fonts/`) shared across all leagues, no per-league
re-download. When a league's design uses a font, it is copied into that league's
`overlay/fonts/` on save, so the overlay works offline and **profile export** stays
self-contained.

An update never replaces a font file that is already on disk, so it does not repair a
bundled font that an older version shipped broken (for example, missing Latin letters
and falling back to a serif). **Restore bundled fonts** in **General Settings → Overlay
fonts**, or `racecast fonts restore --force`, overwrites the bundled fonts in the
library and the same-named copies in every league's `overlay/fonts/`. Fonts you added
under a name the bundle does not use stay untouched. Afterwards run `racecast obs
refresh` so OBS reloads them.

How it round-trips: the builder owns a `layout-<page>.json` model and **compiles** it into
the same `profiles/<name>/overlay/<page>.css` the relay serves, so everything below about
the cascade still holds. A profile's existing **hand-written** `<page>.css` is imported
verbatim into the advanced-CSS box the first time you open the builder (nothing is lost),
and your visual changes compile **above** it.

The relay keeps the profile's overlay path even before the first Save creates
the directory. Save and **Apply in OBS** therefore work on a new profile without
a relay restart.

> **CLI alternative:** edit `profiles/<name>/overlay/hud.css` in any text editor,
> drop fonts in `profiles/<name>/overlay/fonts/`, then `racecast obs refresh`. (Editing the
> CSS by hand and using the visual builder on the same profile both work, the builder
> imports your hand-written CSS into its advanced-CSS box, then owns the generated file.)

## Example `hud.css`

```css
/* Move the stint line and restyle race control */
#stint        { left: 800px; top: 30px; font-size: 44px; }
#race-control { background: #222a2f; }

/* Custom font (drop the file in overlay/fonts/ first) */
@font-face { font-family: "League"; src: url(/overlay/fonts/League.woff2); }
html, body { font-family: "League", "Arial Narrow", sans-serif; }
```

## OBS collection naming

Per-league overlay styling pairs naturally with a per-league OBS scene collection. The
default name is **`GT Racing Endurance — <NAME>`**, in a solo profile
**`GT Racing Solo — <NAME>`** (change it with the profile's `OBS_COLLECTION`); switch OBS to it with `racecast obs collection set`. See
[League profiles](Profiles) and [OBS & scenes](OBS-Setup).

## League service widgets

With a league service configured (see [Configuration](Configuration)), loading the
league's event also loads its **widgets**: values the service computes from the live
race, either a **score** (up to eight labelled values, for example two teams and their
points) or a **table** (ranked rows with a name and a value). racecast draws both itself
in the scene's look and shows every text from the service as plain text.

Open **Profile → Overlay Builder → League widgets** and click **Place in this scene** for
each widget the scene should carry. The canvas shows the widget with the sample values
the service sent with the event, so the layout works without a running race. Move,
resize and restyle it like any other slot (position, size, font, colours, border), then
**Save** and **Apply in OBS**. Each scene keeps its own placement: the HUD, Intermission
and the Split HUD can show the same widget in different places. The driver dashboard has
no league widgets.

The widget uses the scene's font. Its colours follow three variables a league sets in
the overlay CSS (**Fonts & advanced CSS**), for example
`:root { --league-widget-bg: #0b2545; --league-widget-accent: #f2c14e; }`
(`--league-widget-text` for the text). Without them it is white on translucent black
with a green border. A colour you set on the slot itself wins for that scene. A table
shows as many whole rows as its box holds and ends with a line such as "+11 more"; make
the box taller to show more rows.

A placed widget stays hidden on air until the Director shows it
([Director → League service](Director#league-service)). If the league service stops
listing a widget, the builder keeps it dimmed and marked "no longer listed": its placement
stays, and it stays hidden on air until the service lists it again. The widget list lives
in `profiles/<name>/league-widgets.json` and travels with a profile export.

![Overlay builder: the HUD with the league's Match score and Championship table placed, filled with the service's sample values](images/cc-league-widgets.png)

## Audience counters and goals

Open **Profile → Overlay Builder → Audience widgets**. Create a named manual
counter, optionally with a unit, range start, target and decimal places. For
example, use `Community challenge`, value `18`, unit `hours`, target `24`.
Manual widgets work without a platform account or Google Sheet.

![Shared audience widget editor](images/cc-audience-widgets.png)

Creating a widget places it in the current scene draft. Select it on the canvas
or in **Jump to slot** to choose **Number**, **Number with target** or **Labeled
progress bar**, then adjust its position, size, font, colors, border and number /
percentage visibility. Use **Save**, then **Apply in OBS** to activate the saved
placement and style. The Intermission builder works in Solo and Endurance;
Splitscreen is available in Endurance.

To reuse a value, select another scene and choose **Audience widgets → Place in
this scene** beside the existing widget. Each placement has its own design.
**Remove from this scene** edits that scene's draft and retains the shared
widget. **Delete shared widget** removes its definition for every scene; the
confirmation lists saved placements. Shared deletion hides existing live widgets
immediately. Undo covers scene design changes, not shared live data edits.

**Manual value (live)**, label, unit, target and formatting edits update all
already placed live widgets without a browser reload. They do not move the
placements. Builder preview fields are samples and never change these live
values. A newly placed widget needs Save and Apply before it appears on air.

A **Total** reset sets the manual value to its range start. **Net since captured
baseline** requires an explicit **Capture baseline / reset** action. It keeps the
raw manual value and target, and displays the change since that captured value.
Reloading a browser or restarting the relay never captures a new baseline.
Reaching a target does not raise the target or reset a value. Values above the
target remain visible; the bar stops at 100%. Without a target, the widget shows
its number and hides the target, bar and percentage.

Automatic platform values use the same data contract; connection and fetching
are handled by the platform integrations. Viewer and like widgets always stay on air:
without a count they show **0**. For every other metric, unknown or unavailable
values are never shown as zero. A transiently stale last-good automatic value can remain
visible for at most 120 seconds after its last successful update. It then hides, or shows 0 for viewers and likes,
including when the relay cannot be reached. Manual values retain their last
known value when the relay is briefly unavailable.

Shared definitions, manual values and captured baselines are stored in
`profiles/<name>/audience.json`. A **profile export/import** carries them to
another machine. A **Look backup/restore** restores scene designs only, so it
cannot rewind a live value or resurrect a deleted shared widget. Producer
handover does not transfer this local file automatically; transfer the profile
bundle when the receiving producer needs the same audience state. Credentials
for platform connections belong to machine runtime state, outside this
file and Look backups.


### YouTube output metrics

In **Audience widgets**, choose a source: **YouTube video likes**, **YouTube
concurrent viewers** or **YouTube channel subscribers**. Manual widgets continue
to work without a connection. The builder shows sample values.

Open **YouTube connection** while the relay is running for the active profile.
It needs a YouTube Data API key (see [YouTube Data API key](#youtube-data-api-key)).
This reads public video/channel counts; you do not need to log in with a Google
account or provide a client secret.

The dialog offers two modes. Incoming commentator feeds never change the selection
in either mode.

- **Follow the live broadcast of the Sheet channel.** Choose a YouTube channel
  from the league Sheet's **Channel** tab (the dialog lists its YouTube rows; the
  first is preselected). Verify pins that row to a concrete channel ID, and the
  connection then follows that channel: likes and concurrent viewers come from the
  channel's current live video, subscribers from the same channel. The relay looks
  up the live video every 30 seconds without API quota. When the set of live videos
  changes, one `videos.list` call picks the newer one (by its actual start time)
  and skips any video of another channel; an unchanged set costs no call. When the
  channel is not live, likes and viewers are unavailable and the dialog shows
  **Not live right now**; an earlier broadcast's values are never shown. A failed
  lookup keeps the current video while YouTube still reports it live. If the
  Channel tab no longer contains the pinned channel, the dialog shows **Channel tab
  changed; verify again** and likes/viewers stay unavailable until you verify
  again. The mode needs the Channel tab; without it (for example a custom schedule
  CSV URL), or when the tab has no YouTube row, only the fixed video mode is
  available. Right after a relay start the dialog shows **Loading the Sheet Channel
  tab…** until the relay has read the tab once; an active follow connection keeps
  following its channel meanwhile. A likes net goal is tied to one
  video: after the followed video changes, the widget shows "Source changed;
  capture a new baseline" until you capture a new baseline.
- **Fixed video.** Paste a concrete output video ID or URL for likes/viewers. For
  subscribers, select a channel ID, channel URL or `@handle` separately. A channel's
  dynamic `/live` shortcut is not a concrete video selection. Each new live
  broadcast has a new video ID: enter it, verify and activate before going live.
  Follow mode avoids that step.

Choose **Verify selected targets**, check the resolved titles and IDs, then
**Activate verified targets**. In fixed video mode the dialog shows the video owner
and subscriber channel separately; in follow mode it shows the followed channel and
its current live video. Both show cached availability and errors per metric.
Changing the mode, the Channel tab choice, a verified target or the key requires
verification again. Verification alone keeps the
current connection.
**Cancel verification** discards the candidate. A candidate expires after five
minutes. Leave the key field blank to reuse the current local key when changing
targets. **Disconnect and remove key** hides automatic values immediately and
removes the local key. Storage failures appear as errors; if disconnection cannot
be saved, fix permissions and retry before restarting the relay. A failed activation
keeps the verified candidate in RAM; retry activation after fixing storage without
re-entering the key or repeating verification before the candidate expires.

![Verified YouTube output targets](images/cc-audience-youtube.png)

Only metrics used by saved widget definitions are polled. One relay request reads
video likes and concurrent viewers every 30 seconds; channel subscribers refresh
every 60 seconds. Opening more browser sources or reading connection status does
not add provider requests. Quota/rate errors back off. A transient failure can
hold a last-good automatic value for at most 120 seconds from its successful
observation. The value then hides, including when the relay is unavailable.
Invalid authorization, disconnect, changed targets and missing/hidden counts hide
values immediately. A viewer widget shows **0** in all these cases instead of hiding. A real zero remains visible. If YouTube rejects the API key
(invalid key, restrictions, or the Data API not enabled), the relay checks it
again every 15 minutes, so a fix in Google Cloud recovers without any racecast
step. Only a new key needs you: enter it and choose **Verify selected targets**,
then **Activate verified targets**.

Concurrent viewers are available only while the selected broadcast is live.
YouTube sends no count while nobody watches, so the widget then shows **0**. It
also shows **0** if the channel hides its viewer count, because YouTube's answer
is the same in both cases.
Upcoming, ended and inaccessible broadcasts have no viewer count, even if an old
API field remains, and the widget shows **0** for them too. Likes can remain available after the broadcast ends. YouTube
public subscriber counts are rounded to three significant figures; the widget
shows the number as YouTube reports it, without a marker. They do not support exact
net goals. Video likes support **Net since
captured baseline** after **Capture baseline / reset** deliberately captures a
fresh exact cached value. A stale, missing or approximate value cannot become a
baseline. Restarting does not recapture it.

Public targets live in `profiles/<name>/audience-youtube.json` and travel with a
profile export. The API key stays in that producer's runtime profile directory;
profile bundles and Look backups exclude it. An imported profile retains its
selected output but requires a local key and verification on the receiving
machine. Look restore does not rewind targets, credentials or captured baselines.

### YouTube Data API key

1. Open the [Google Cloud console](https://console.cloud.google.com/) and create
   a project (or pick an existing one).
2. Under **APIs & Services → Library**, search for **YouTube Data API v3** and
   choose **Enable**.
3. Under **APIs & Services → Credentials**, choose **Create credentials → API
   key**.
4. Edit the new key: under **API restrictions**, choose **Restrict key** and
   select **YouTube Data API v3** only. Keep any application restriction
   compatible with the producer machine and its network.
5. Paste the key into **YouTube Data API key** in the dialog, then **Verify
   selected targets** and **Activate verified targets**.

Quota: each `videos.list` or `channels.list` call costs 1 unit. If both polls run
for 24 hours that is about 4,300 units per day, against the default daily quota of
10,000. Polling only runs while a saved widget uses the metric. The live broadcast
lookup in follow mode uses no API quota; a `videos.list` call to choose between
live videos runs only when the set of live videos changes.

### Combined viewers of YouTube and Twitch

**Combined viewers (YouTube + Twitch)** adds the concurrent viewers of both
platforms in one widget, for a [solo simulcast](Solo-Simulcast). Set up the
YouTube connection and the Twitch connection first; the widget uses the video or
channel selected there. A platform that is offline, not connected or without a
count for 120 seconds adds nothing, and the widget shows the other one alone. When
neither has a count, the widget shows **0**. Someone who watches on both platforms
counts twice. The widget shows a total only, without a net goal.

### Rotate several widgets in one place

**Rotation of other widgets** shows two to eight shared widgets one after the other in
one box, for example YouTube subscribers and Twitch followers. Create those widgets
first, then a new one with this source, tick the entries and set **Seconds per widget**
(5 to 600, default 30).

![Rotation of two widgets in the shared audience widget editor](images/cc-audience-rotation.png)

The box takes over label, value, unit and target of the entry on screen. Position and
style belong to the rotation widget. Every scene shows the same entry at the same time.
An entry without a value is skipped, and the box hides only when no entry has one. The
entries need no placement of their own: use **Remove from this scene** on them, or the
number appears twice. A widget that a rotation uses cannot be deleted before you take
it out of the rotation.

### Twitch output metrics

Choose **Twitch concurrent viewers**, **Twitch active paid subscriptions** or
**Twitch channel followers** in **Audience widgets**. Open **Twitch connection** with the relay running for the
active profile. In the [Twitch developer console](https://dev.twitch.tv/console),
choose **Applications**, then **Register Your Application**, and fill in the form:

| Field | Entry |
|---|---|
| **Name** | Any name that is still free on Twitch, for example `<your league> Racecast Widgets` |
| **OAuth Redirect URLs** | `https://localhost`, then **Add**. Twitch requires an entry; racecast does not use it |
| **Category** | `Broadcaster Suite` |
| **Client Type** | **Public**. The form preselects Confidential, and the type cannot be changed later |

Choose **Create**, open the application with **Manage** and copy its **Client ID**
into the **Twitch connection** dialog. The ID is public. Do not enter a client
secret. This desktop flow uses Twitch's hosted activation page and does not start a
local callback server.

Enter the output channel URL, login or numeric channel ID. A numeric login can
be entered with `@`, for example `@123`. This selection stays fixed when
Endurance switches input feeds. Choose **Start Twitch authorization**, open
**Approve on Twitch**, and enter the displayed approval code. Approve access
with the account that owns the selected channel to enable subscription totals.
The only requested scope is `channel:read:subscriptions`. With
[Twitch title follows the YouTube title](Solo-Simulcast#the-twitch-title-follows-youtube)
switched on, racecast also requests `channel:manage:broadcast`.

![Twitch hosted approval code](images/cc-audience-twitch-approval.png)

Check the resolved **Output channel**, **Authorized account** and **Granted
scopes**. The dialog shows whether each metric is permitted. Choose **Activate
verified channel** explicitly. Approval alone preserves the active connection.
Editing the client ID or channel requires authorization again. **Cancel
authorization** discards the candidate. Codes expire according to Twitch's
approval lifetime; a verified candidate expires after five minutes or when its
authorization expires, whichever comes first.

![Verified Twitch output and permissions](images/cc-audience-twitch.png)

Viewers refresh every 30 seconds, active subscriptions and followers every 60
seconds when used by saved widgets. Additional browser sources and status reads share the
relay cache. An offline channel shows zero viewers. Missing subscription scope or authorization for a
different broadcaster leaves viewers usable and subscriptions unavailable.
Anonymous public chat, capture and feed ingest need no new OAuth connection.

The subscription metric is the endpoint's active paid subscription **total**,
including funded subscription types as reported by Twitch. It is neither the
length of one results page nor subscription points or followers. The follower
metric is the channel's follower total. It works with any authorized account and
needs no further scope; racecast reads no follower names. **Net since
captured baseline** measures active change, including decreases when existing
subscriptions lapse. It does not count all new-sub events during the session.
Choose **Capture baseline / reset** to record a fresh exact cached total; stale
or missing data cannot become a baseline. Reconnect and restart preserve source
identity and do not recapture the baseline. Changing the target channel requires
a new baseline.

Rate limits and temporary failures back off. A last-good transiently stale value
hides at its original 120-second deadline. Offline, missing permission, revoked
authorization and disconnect hide affected values immediately; viewer widgets show
**0** instead. Tokens are
validated on startup and at least hourly, including when no widget is using
Twitch. The relay renews authorization by itself: shortly before expiry, after
the producer PC wakes from sleep, and whenever Twitch rejects a token early. It
retries the rejected request with the renewed token. A token refresh that
times out or fails on Twitch's side is retried with the same refresh token
until Twitch answers, and a relay restart during a refresh finishes it. If
saving a new pair fails, the relay retries local storage without reusing the
consumed refresh token.

Twitch needs you only when it rejects the refresh token itself (access revoked,
password changed, or the token was already used) or the authorization now
belongs to another account. The dialog then says so: choose **Start Twitch
authorization**, approve the new code on Twitch, and choose **Activate verified
channel**. Other audience widgets keep running meanwhile. During approval, a
lost or failed check of the code is retried until the code expires.

**Disconnect and remove tokens** immediately disables Twitch values and removes
local credentials without resetting manual goals. Durable cleanup failures are
reported; fix permissions and retry. Public client ID and target selection live
in `profiles/<name>/audience-twitch.json` and travel with profile bundles. Tokens
stay in the producer's runtime profile directory and are excluded from profile
exports and Look backups. An imported profile requires authorization on its new
producer machine. Look restore cannot rewind targets, credentials or baselines.

---

> This page is generated from `src/docs/wiki/` in the
> [main repository](https://github.com/jegr78/gt-racing-broadcast): don't edit it
> here by hand. See [Build & maintenance](Build-and-maintenance).
