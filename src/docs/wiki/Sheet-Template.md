# Sheet-Template: the Google Sheet that drives a league

Every league is driven by **one Google Sheet**. The relay reads it over the public
CSV export (no API key, no login): you only need the long `SHEET_ID` from the URL
in your profile's `profile.env` (see [League profiles](Profiles)). This page is the
**read contract**: every tab, its columns, and a sample row. The **write** path (the
optional Apps Script that lets the Director Panel and race timer write back) is the
separate [Sheet-Webhook](Sheet-Webhook) page.

> **Just want to try it?** The shipped `demo` profile already points at a public,
> read-only demo Sheet built to this spec: `racecast profile use demo` and you are
> running. To build your own, copy that Sheet (**File → Make a copy**) or recreate the
> tabs below, then put your copy's ID in `profile.env`.

CSV stubs for most tabs live next to this page under
[`src/docs/sheet-template/`](https://github.com/jegr78/gt-racing-broadcast/tree/main/src/docs/sheet-template),
import them as a starting point.

## How the relay reads it

Each tab is fetched as CSV from:

```
https://docs.google.com/spreadsheets/d/<SHEET_ID>/gviz/tq?tqx=out:csv&sheet=<TabName>
```

The **gviz CSV export maps physical sheet rows 1:1**, so a tab must **start at row 1**
with **no leading blank rows**. Most tabs locate their columns **by header text**
(case-insensitive), so you may reorder columns; the exceptions are called out below.

| Tab | Default name | CLI override | Read by | Purpose |
|---|---|---|---|---|
| [Overlay](#overlay-tab) | `Overlay` | `--overlay-tab` | relay (`/hud`) | Live HUD values (stint, streamer, teams, race control) |
| [Configuration](#configuration-tab) | `Configuration` | `--config-tab` | relay | Team roster, brand/flag keys, panel dropdown vocabulary, cue presets |
| [Schedule](#schedule-tab) | `Schedule` | `--sheet-tab` | relay | One row per stint: stream URL + commentator |
| [Qualifying](#qualifying-tab) | `Qualifying` | `--qualifying-tab` | relay | Same shape as Schedule, used in qualifying mode |
| [Quali Times](#quali-times-tab) | `Quali Times` | `--quali-times-tab` | relay | Each car's qualifying best lap for the race tiles (optional) |
| [POV](#pov-tab) | `POV` | `--pov-tab` | relay | The optional driver picture-in-picture stream |
| [Setup](#setup-tab) | `Setup` | *(fixed)* | webhook | Director-Panel write target (mirrored read-only into Overlay) |
| [Timer](#timer-tab) | `Timer` | `--timer-tab` | relay | Race-countdown state (see [Race Timer](Race-Timer)) |
| [Crew](#crew-tab) | `Crew` | `--crew-tab` | relay | Director / producer / commentator / race-control roster |
| [Producer](#producer-tab) | `Producer` | `--producer-tab` | Control Center, relay | Producer-handover schedule with one-click Funnel takeover, and the broadcast Parts |
| [Channel](#channel-tab) | `Channel` | `--channel-tab` | relay, Control Center | The platform and channel the broadcast streams to |
| [Assets](#assets-tab) | `Assets` | `--assets-tab` | `racecast graphics` / `media` | Links to the broadcast graphics + intro/outro/trailer clips |
| [Brands](#brands-tab) | `Brands` | — | `racecast brands` | Per-league brand-logo overrides for the HUD (optional) |
| [Event Notes](#event-notes-tab) | `Event Notes` | `--event-notes-tab` | relay | League-owner notes shown as a modal in the console pages (optional) |
| [Documents](#documents-tab) | `Documents` | `--documents-tab` | relay | Public document links in the existing Notes dialog (optional) |

A **solo** profile uses the same tabs without `Schedule` and `Qualifying`. Give its commentators
the Commentator flag in the [Crew](#crew-tab) tab, because no Schedule names them.

---

## Overlay tab

The live lower-third values. Read **by label**: column **B** holds the label, and the
value is the **first non-empty cell from column C onward** (column A is unused). In a
league with the write webhook the Director Panel writes the Setup tab and the Overlay
tab mirrors it with a formula: but the relay only ever **reads** Overlay.

| Label (col B) | Meaning |
|---|---|
| `Stint` | Current stint number/label shown on the HUD |
| `Streamer` | Current commentator name |
| `Session` | Session label (e.g. `Race: Hour 3`) |
| `Round Top` | Event / round title (top line) |
| `Round Bottom` | Country name (bottom line; normalised to look up the flag) |
| `Race Control` | Text for the race-control banner |
| `Flag` | Current race-condition flag (Green / Yellow / Safety Car / FCY / Red / …); blank hides it |
| `Teams P1` / `Teams P2` / `Teams P3` | The three podium-slot team names |

Sample:

```
(A) | (B)           | (C)
    | Stint         | 5
    | Streamer      | Sample Commentator
    | Session       | Race: Hour 3
    | Round Top     | Demo Series: Round 1
    | Round Bottom  | Germany
    | Race Control  | GREEN
    | Flag          | Green Flag
    | Teams P1      | Sample Team Alpha #11
    | Teams P2      | Sample Team Bravo #22
    | Teams P3      | Sample Team Charlie #33
```

The team name and country resolve to a bundled logo/flag by a normalised key
(lowercase, spaces → `-`): `Germany` → `germany.png`, `Sample Team Alpha` →
`sample-team-alpha`: matched against the team's **brand key** (next tab) and the
bundled `flags/`/`brands/` images. See [HUD overlays](HUD-Overlays).

---

## Configuration tab

A header row (row 1) plus one row per team. Columns are located **by header text**
(case-insensitive); extra columns are ignored.

| Column header | Required? | Meaning |
|---|---|---|
| `Teams` *(or `Team Name`)* | yes | Team label; a trailing `#NNN` is stripped to a car number |
| `Number` | optional | Car number (wins over an embedded `#NNN`) |
| `Brand Key` *(or `Brand Name` / `Brand`)* | optional | Manufacturer key → brand logo on the HUD; its text is also the team's **Brand Name** HUD element unless overridden below |
| `Brand Name Override` | optional | Text shown as the team's **Brand Name** HUD element instead of the `Brand Key`/`Brand Name`/`Brand` value. Does **not** change which brand **logo** is used. Leave blank to show the brand text verbatim |
| `Stints` | optional | Dropdown options for the panel's **Stint** field |
| `Streamers` | optional | Dropdown options for the panel's **Streamer** field |
| `Session` | optional | Dropdown options for the panel's **Session** field |
| `Race Control` | optional | Dropdown options for the panel's **Race Control** field. `RED FLAG` and `SPLIT` write fixed texts that must be listed here, see [below](#texts-the-product-writes) |
| `Flag` | optional | Dropdown options for the panel/Companion **race-condition flag** (Green/Yellow/Safety Car/Full Course Yellow/Red/…). Shown color-coded in the HUD; hidden when unset. Distinct from the country flag (which derives from `Round Bottom`/Country) |
| `Cue Preset` | optional | Quick-cue presets for the director text-cue channel |
| `BG Color` *(or `BG Colour`/`Background Color`/`Background Colour`)* | optional | Per-team tile background colour: any plain CSS colour (`#C00000`, `rgb(0,80,160)`, `white`); implausible values are ignored |
| `Text Color` *(or `Text Colour`/`FG Color`/`FG Colour`)* | optional | Per-team tile text colour, same rules as `BG Color` |
| `Cup Team` | optional | Team-vs-team leagues: the team a driver's entry races for. The [driver dashboard](Driver-Telemetry#dashboard) shows it with the row's `BG Color`, so give every driver of a team the same colour |
| `Class` | optional | Car class of the entry (e.g. `GT3`, `GT4`). With at least two named classes the [driver telemetry](Driver-Telemetry#classes) ranks each car within its class; an empty cell joins a group without a name at the end |
| `Class Color` *(or `Class Colour`)* | optional | Colour of the entry's class on the timing screens, same rules as `BG Color`; the first entry of a class with a colour sets it |
| `Quali Group` *(or `Qualifying Group`)* | optional | The entry's qualifying group (up to 24 characters), e.g. `A`. A [Qualifying tab](#qualifying-tab) row with this name in `Entrants` is driven by the entries of the group; case and extra spaces do not matter |
| `Quali Driver Change` | optional | One setting for the league: the first non-empty cell counts. `no`, `off`, `false` or `0` means a team keeps the driver of its first qualifying segment in every later one; anything else, or no such column, lets a team send another driver. The [sign-up page](Driver-Telemetry#qualifying-segments) refuses a second driver |

Sample:

```
Teams                  | Number | Brand Key | Stints  | Streamers          | Session       | Race Control | Cue Preset     | Flag
Sample Team Alpha #11  | 11     | porsche   | Stint 1 | Sample Commentator | Practice      | GREEN        | Stand by       | Green Flag
Sample Team Bravo #22  | 22     | bmw       | Stint 2 | Second Commentator | Qualifying    | YELLOW       | Wrap in 30s    | Yellow Flag
Sample Team Charlie #33| 33     | ferrari   | Stint 3 |                    | Race          | SAFETY CAR   | Throw to break | Safety Car
                       |        |           |         |                    |               | Red Flag - Race Suspended |   | Full Course Yellow
                       |        |           |         |                    |               | Driver Swaps |                | Red Flag
```

The vocabulary columns (`Stints`/`Streamers`/`Session`/`Race Control`/`Flag`/`Cue Preset`)
are independent lists: blanks are skipped and duplicates dropped. See
[Configuration](Configuration#google-sheet-configuration-tab-columns).

#### Texts the product writes

The relay refuses a Setup value that the matching vocabulary column does not list
(`not in the Configuration vocabulary`). Some buttons write a fixed text, so the column
must contain it exactly as spelled here:

| Column | Text | Written by |
|---|---|---|
| `Race Control` | `Red Flag - Race Suspended` | `RED FLAG` on the Director Panel, the Companion board and the Race Control desk |
| `Race Control` | `Driver Swaps` | `SPLIT` on the Director Panel and the Companion board |
| `Race Control` | `Formation Lap`, `Final Lap` | the same buttons on the Race Control desk |
| `Race Control` | `Chequered Flag` | the relay, when the leader takes the flag while `Final Lap` shows |
| `Flag` | `Green Flag`, `Yellow Flag`, `Safety Car`, `Full Course Yellow`, `Red Flag` | the Companion flag buttons |
| `Flag` | `Red Flag`, `Safety Car`, `Virtual Safety Car`, `Green Flag`, `Checkered Flag` | Race Control's flag signals and the leader's finish, when the league's [`FLAG_ON_AIR`](Configuration) shows the HUD flag chip |

A missing text does not stop the rest of the press: the Standby Cover or the Splitscreen
still switches, only the banner or flag write fails with that error. Clearing a banner
needs no entry. For Race Control's flag signals a missing word is only a hint on the desk:
the red flag, the Safety Car and the finish go on without the flag on air, and any
spelling of the flag counts (`Red`, `VSC`, `Chequered Flag`). The template's
`Configuration.csv` lists all of these.

The canonical flag states ship default HUD colors: `Green Flag`, `Yellow Flag`,
`Double Yellow`, `Safety Car`, `Virtual Safety Car`, `Full Course Yellow`, `Code 60`,
`Red Flag`, `Checkered Flag`. The abbreviations `FCY`/`VSC`/`SC` map onto those. Any other value
renders in a neutral default style and can be colored per-league via the overlay
`customCss`.

`BG Color`/`Text Color` publish as the `--team-bg`/`--team-fg` custom properties on the
HUD's team tiles: a per-league overlay decides what to do with them. See
[HUD overlays](HUD-Overlays#team-colours-and-qualifying-lap).

---

## Schedule tab

One row per stint, in stint order. A header row is **optional**: with headers, columns
are found by name; without one, fixed positions apply (**A** = URL, **B** = Streamer,
**C** = Stint).

| Column header | Fallback col | Meaning |
|---|---|---|
| `URL` | A | The stint's live stream: a `youtube.com`/`twitch.tv` URL, or a bare YouTube channel id (`UC…`, public `/live` only), or `local:` for a stint read from the producer machine's capture card ([local capture stint](Relay-Mode#local-capture-stint)) |
| `Streamer` *(or `Name`)* | B | Commentator name (matched to the Crew/Configuration roster) |
| `Stint` | C | Stint label shown on the HUD (optional) |
| `Laps` | none | Lap count of that stint lobby on GT7's counter (optional, header mode only). Race Control sees and changes each stint's count on the desk: the relay uses a desk change at once and writes it into this cell in the background (Apps Script v8). The desk shows the lobby on air against its count, and the last row's count finishes the [driver telemetry race](Driver-Telemetry#race-order-and-gaps) when the leader completes it in the final lobby; empty falls back to `racecast event race --laps`. With [classes](Driver-Telemetry#classes) it is the lap count of the first class |
| `Laps <Class>` *(e.g. `Laps GT4`)* | none | Lap count of that class in this row's stint lobby, on GT7's counter (optional, header mode only, 1 to 999), one per class. Fill it in every stint row, like `Laps`; the first class of the overall order reads `Laps` for its race lap count, and its own cell only for the lobby lap on the desks. Race Control sees and changes each stint's class count on the desk under **Race → Stint laps**: the relay uses a change at once and writes it into this cell in the background (Apps Script v9). The desks and the cockpit show each class's lap of the lobby on air against it; in the final lobby it also gives the class header its lap count |

Sample:

```
URL                                          | Streamer           | Stint
https://www.youtube.com/watch?v=SAMPLE00001  | Sample Commentator | Stint 1
https://www.twitch.tv/sample_channel         | Second Commentator | Stint 2
UCSAMPLECHANNELID0000000  | Third Commentator | Stint 3
local:                                       | Fourth Commentator | Stint 4
```

Feed A serves the odd stints, Feed B the even ones; at each handover the off-air feed
advances to the next row. See [Relay: how the feeds work](Relay-Mode). Edits apply on
the next `/next` or `/reload`: a running stint is never cut mid-feed.

---

## Qualifying tab

**Same structure** as the Schedule tab (`URL` / `Streamer` / `Stint`), one row per
qualifying segment in running order. The segments alternate Feed A and Feed B like
stints: the next row waits on the off-air feed and **NEXT** puts it on air. With a single
row Feed A serves it and Feed B idles. Switch with
`racecast event start --qualifying` or live via the panel's Qualifying section. Keep at
least one sample row so the tab parses. The `Stint` label names the segment.

Two optional columns (header mode only) make the rows a **segment plan**:

| Column header | Meaning |
|---|---|
| `Class` | The class that drives this segment, matched against the Configuration `Class` column whatever its case. Empty: the whole field |
| `Entrants` | Who drives this segment. Empty: every entry. A group name such as `A`: the entries whose `Quali Group` is `A`. An advance rule such as `top 7 of Q1 A, Q1 B`: the entries that advance from those segments, which must be rows **above** this one. Advance rules take `top N of` with N from 1 to 99 and the segment labels separated by commas, so a group name never starts with `top` |

The [sign-up page](Driver-Telemetry#qualifying-segments) offers each driver only the
segments of their entry. A segment with an advance rule stays closed until the teams
that advance are confirmed. A broken rule, a rule that names a later or unknown
segment, or a label used by two rows shows as an error in the Director Panel's
qualifying editor, and nobody can sign up for that row. Without both columns, or with
them empty, qualifying works as before: every entry may drive every segment.

```
URL                                          | Streamer           | Stint | Class | Entrants
https://www.youtube.com/watch?v=SAMPLE0QUAL  | Sample Commentator | Q1 A  |       | A
https://www.youtube.com/watch?v=SAMPLE0QUAL  | Sample Commentator | Q1 B  |       | B
https://www.youtube.com/watch?v=SAMPLE0QUAL  | Sample Commentator | SP    |       | top 7 of Q1 A, Q1 B
```

Per class, give each segment its `Class`, e.g. `Q1 GT3` with `Class` `GT3` and `SP GT3`
with `top 5 of Q1 GT3`. A shared `Q1` without a `Class` can also feed class finals:
`SP GT3` with `Class` `GT3` and `top 5 of Q1` takes the top 5 GT3 cars of Q1. The row
order also sets the order of the classes on the starting
grid: the class whose first segment comes first leads. How the plan ranks the grid:
[Qualifying knockouts](Driver-Telemetry#qualifying-knockouts).

---

## Quali Times tab

Optional. One row per car, giving that car's qualifying best lap for display on the race
tiles: **not** the `Qualifying` tab above, which is the qualifying *schedule*
(URL/Streamer/Stint). Maintained **once** between qualifying and the race; no live typing
during the show.

| Column header | Required? | Meaning |
|---|---|---|
| `Team` *(or `Teams` / `Team Name`)* | yes | Matched to a car by the **exact** label first, then by the team name with a trailing `#NNN` stripped. So `Tavernello Racing #6` and `Tavernello Racing` both match that car, and a team fielding **two** cars gives each its own lap by writing both rows with their numbers (`… #14`, `… #54`) |
| `Best Lap` *(or `Best-Lap` / `Bestlap` / `Quali Time`)* | yes | The car's qualifying best lap |

**Format the `Best Lap` column as plain text** (`Format → Number → Plain text`) before
typing lap times, otherwise Google Sheets parses `1:38.973` as a duration (38.973
*minutes*), and the CSV export the relay reads already carries the mangled value. A
single already-mangled cell can be rescued with a leading apostrophe: `'1:38.973`.

| Sheet cell | HUD shows |
|---|---|
| `1:38.973` | `1:38.973` |
| `1:38,973` | `1:38.973` |
| `0:01:38,973` | `1:38.973` |
| `1:01:38.973` *(a non-zero hour)* | `1:01:38.973`: passed through unchanged; a >1h lap is nonsense, but showing the cell beats guessing |
| *(empty, or team not found)* | *(lap slot stays hidden)* |

Sample:

```
Team                   | Best Lap
Tavernello Racing #6   | 1:38.973
```

Because the laps are entered once and never change during the show, the relay reads this
tab on **its own slow cycle** (once at startup, then about once a minute): completely
separate from the HUD's own refresh. Nothing on air ever waits for it: whether the tab is
missing, present, or unreachable, the lower third and the panel's write-confirmations
carry on at full speed.

This tab can fail to show a lap in three different ways, and the relay handles each
differently:

- **The tab was never created**: every lap slot stays empty; nothing was ever fetched.
- **The tab exists, but the `Team` or `Best Lap` header is gone** (e.g. renamed or
  deleted): the whole map is replaced with empty, so every lap slot blanks.
- **The fetch itself fails** (a transient network blip, or a tab that existed and was
  removed mid-event): the **last successfully fetched** lap times keep showing; the
  relay logs a warning once and keeps retrying on the next cycle.

---

## POV tab

The optional driver picture-in-picture. Only **row 2** is read. A header row is
optional; with one, columns are found by name (`URL`, `Name`), otherwise A = URL,
B = Name.

```
URL                                          | Name
https://www.youtube.com/watch?v=SAMPLE00POV  | Driver Cam
```

---

## Setup tab

The Director Panel's **write** target (it needs the webhook: see
[Sheet-Webhook](Sheet-Webhook)). The relay does not read it; the Overlay tab mirrors it
read-only. Header row in row 1, values written in the cell **below** each header
(located by text):

| Header | Value below |
|---|---|
| `Stint` | Current stint label |
| `Streamer` | Current commentator |
| `Session` | Session label |
| `Race Control` | Race-control banner text |
| `Flag` | Race-condition flag (must be in the script's `SETUP_FIELDS`; the Overlay tab mirrors it) |
| `Team 1` / `Team 2` / `Team 3` | The three podium team names |

```
Stint | Streamer           | Session | Race Control | Flag       | Team 1                | Team 2                 | Team 3
5     | Sample Commentator | Race    | GREEN        | Green Flag | Sample Team Alpha #11 | Sample Team Bravo #22  | Sample Team Charlie #33
```

---

## Timer tab

Two columns: a label in **A**, the value in **B**. Drives the on-screen race countdown;
fully documented on the [Race Timer](Race-Timer) page.

| Label (col A) | Value (col B) | Meaning |
|---|---|---|
| `Race End (UTC)` | ISO-8601 UTC (`2026-06-21T18:00:00Z`) | Absolute end-time anchor (wins over `Remaining`) |
| `Duration` | `H:MM:SS` | Total race length |
| `Remaining` | `M:SS` or `RESET` | Paused remainder (mutually exclusive with `Race End`); `RESET` after a timer reset, the overlay then shows no time |
| `Visible` | `TRUE` / `FALSE` | Show/hide the HUD timer |
| `Updated (UTC)` | ISO-8601 UTC | Last-write timestamp (newest write wins across producers) |

```
Race End (UTC) | 2026-06-21T18:00:00Z
Duration       | 6:00:00
Remaining      |
Visible        | TRUE
Updated (UTC)  | 2026-06-21T16:30:00Z
```

---

## Crew tab

The roster behind the `/console` crew roles. Header row in row 1, located **by text**
(any order, extra columns ignored). Boolean cells accept `TRUE`/`FALSE` (also `x`,
`yes`, `1`, `✓`).

| Column header | Meaning |
|---|---|
| `Name` *(or `Crew` / `Person`)* | Person's name (required) |
| `Commentator` | Can use the Commentator Cockpit (also implied by a Schedule entry) |
| `Director` | Reaches the Director Panel via `/console` |
| `Producer` | Can take over / produce |
| `Race Control` *(or `RC`)* | Reaches the Race Control desk (red flag, driver race data, crew chat) |
| `Discord` | Discord username for the `/console` login match |
| `Race Engineer` | Reaches the Race Engineer desk once the producer allows it (producers inherit it) |

```
Name               | Commentator | Director | Producer | Race Control | Discord         | Race Engineer
Sample Commentator | TRUE        | FALSE    | FALSE    | FALSE        | sample_caster   | FALSE
Sample Director    | FALSE       | TRUE     | TRUE     | FALSE        | sample_director | FALSE
Sample Marshal     | FALSE       | FALSE    | FALSE    | TRUE         | sample_marshal  | FALSE
```

Roles are additive (a person can hold several). Without a Crew tab, commentators still
work from the Schedule and the other roles resolve empty. The `crew` write action (the
Control Center crew editor) is detailed in [Sheet-Webhook](Sheet-Webhook).

---

## Producer tab

The producer-handover schedule shown on the **Control Center Home** view. Each row
represents one production segment and identifies the producer responsible for it by their
machine's Tailscale MagicDNS name. The Control Center renders each row as a one-click
**Funnel takeover** button: except your own machine's row, which is shown but
disabled (the Control Center matches the row's MagicDNS against this machine's own full
FQDN, displayed as "Your MagicDNS: …" so you know exactly what to enter). The
Control Center reads the tab on demand; the relay reads it for the broadcast Parts.

The tab is **read-only / admin-owned**: the league owner maintains it per event directly
in the Sheet: no write-back from the app.

| Column header | Meaning |
|---|---|
| `Part` | Human label for the segment (e.g. `1`, `2`, `Night 1`) |
| `Producer` | The producer's name |
| `MagicDNS` | That producer's machine's **full Tailscale MagicDNS FQDN** (e.g. `producer-a.tailXXXX.ts.net`). Must be the full `*.ts.net` name, a bare hostname will not match the self-guard |
| `Stream Key` | **Optional.** A short reference label (e.g. `key1`) for the OBS stream key to use during this Part: the real key is stored as a Script Property, never in a cell. See [Sheet-Webhook, Stream keys](Sheet-Webhook#stream-keys-per-producer-part). |
| `Twitch Stream Key` | **Optional, solo only.** The Twitch reference when the Channel tab names YouTube and Twitch; `Stream Key` then holds the YouTube one. See [Solo simulcast](Solo-Simulcast). |

Duplicate rows are allowed and meaningful: a producer covering two consecutive segments
→ repeat the row with the same Producer and MagicDNS.

```
Part    | Producer          | MagicDNS
1       | Sample Producer A | producer-a.tailnet-demo.ts.net
2       | Sample Producer B | producer-b.tailnet-demo.ts.net
3       | Sample Producer A | producer-a.tailnet-demo.ts.net
```

---

## Channel tab

Where the broadcast streams to. **Start Part** and **Set target** need the platform, and the
on-air chat and the audience widgets follow the channel.

| Column header | Meaning |
|---|---|
| `Platform` | `youtube` or `twitch`; without the column the relay reads it from the link |
| `Channel` (or `URL`) | the channel: a handle, a channel link or a watch link |

```
Platform | Channel
youtube  | @your-channel
```

One row per platform. An endurance event streams to the first row's platform. A solo profile with
a YouTube and a Twitch row streams to both, see [Solo simulcast](Solo-Simulcast).

---

## Assets tab

Where the broadcast **graphics** and **intro/outro/trailer clips** are linked: read by
`racecast graphics` and `racecast media`, **not** the relay. Each row: a **label** in
column A and a link in the first non-empty cell to its right.

- A **Google-Drive** share link is downloaded by `racecast graphics` as
  `runtime/<profile>/graphics/<Label>.png`: **the label is the filename**, so keep it
  filesystem-clean and matching the OBS scene's image name.
- The rows labelled **`Intro Video`** / **`Outro Video`** / **`Trailer Video`** hold a
  **YouTube** URL and are downloaded by `racecast media` into `runtime/<profile>/media/`
  (the relay skips them for graphics).
- The row labelled **`Intermission Music`** holds a Google-Drive MP3 link **or** a
  YouTube/URL and is downloaded by `racecast media` into
  `runtime/<profile>/media/intermission.mp3`. A synthetic ambient-loop placeholder
  plays in the OBS scene if the row is absent or the file has not been downloaded yet.

The OBS scene collection expects these graphic labels:

```
Overlay              | <Drive link>
Standings            | <Drive link>
Schedule             | <Drive link>
Standby              | <Drive link>
Standby Cover        | <Drive link>
Race Results         | <Drive link>
Quali Results        | <Drive link>
Race Weather 1       | <Drive link>
Race Weather 2       | <Drive link>
Quali Weather        | <Drive link>
Post Race Interviews | <Drive link>
Intermission         | <Drive link>
Flag Green           | <Drive link>
Flag Yellow          | <Drive link>
Flag Red             | <Drive link>
Flag Safety Car      | <Drive link>
Flag Virtual Safety Car | <Drive link>
Flag Checkered       | <Drive link>
Intro Video          | https://www.youtube.com/watch?v=SAMPLE0INTRO
Outro Video          | https://www.youtube.com/watch?v=SAMPLE0OUTRO
Trailer Video        | https://www.youtube.com/watch?v=SAMPLE0TRAILER
Intermission Music   | <Drive link or YouTube URL>
```

The six **`Flag …`** rows are **optional**. Each is a full-screen transparent 1080p PNG
placed as an image source in the **Stint** and **Splitscreen** OBS scenes. The Director
Panel and the Race Control desk show a flag button only for a row that links a PNG, so
leave out the flags your league does not use. They are the
*graphic* alternative to the flag-status **text** chip in the HUD (`Flag` field in the
Setup tab): the text chip and the graphic overlay are independent controls: you can use
one, both, or neither depending on your broadcast design. Exactly one flag graphic is
active at a time (or none); switching to a new one hides the previous. The director
controls them from the panel's **Flag Gfx** row or the Companion **FLAGS** page's
graphic row (see [Director](Director#the-companion-web-buttons-board)). A missing
graphic file is non-fatal: OBS shows a transparent placeholder until you fetch it.

### Optional display aliases

Add an optional **Alias** column to the header-based Assets tab. Keep column A
as the existing technical name. Alias, URL/Link and Internal columns may appear
in any order after it. The downloadable sample includes blank aliases.

| Name | Link | Internal | Alias |
| --- | --- | --- | --- |
| Standings | Drive link | FALSE | Championship standings |
| Race Results | Drive link | FALSE | Sponsor board |
| Trailer Video | Video URL | FALSE | League presentation |
| Intermission Music | Audio URL | FALSE | Break playlist |

A non-empty trimmed Alias becomes the displayed asset name. Missing columns,
blank cells and spaces retain each control's previous label. Unicode and
identical aliases are allowed. Tooltips and producer details retain the canonical
name; Companion's button editor retains the canonical actions and source names.
An alias never changes a filename, OBS source, request identity, permission or
macro side effect. Renaming a flag graphic does not change what its flag control
does. A music alias does not rename the Intermission scene.

After editing the Sheet, use **Profile → Assets → Refresh labels** for graphics
or media, or run:

```text
racecast graphics --metadata-only
racecast media --metadata-only
```

Normal downloads refresh the same metadata. Label-only refreshes leave asset
bytes untouched, including rows with blank links. The open crew desks, Director
Panel and local Profile view read the updated local cache on their normal
three-second poll. They need no Sheet access or relay restart. A blank/removed
alias reverts to the old label. An unreadable Sheet or invalid HTML/error response
retains the last good metadata. Internal assets keep their visibility rules:
the Director Panel and Companion show their alias too, but their aliases are not
distributed to crew controls or the crew Graphics browser.

Open graphic requests retain their first human label even if an administrator
renames the asset. Every requester and the director use that snapshot until the
request is answered or expires. A new direct take uses the current label.

The caches are `runtime/<profile>/graphics/manifest.json` and
`runtime/<profile>/media/manifest.json`. Graphics-only and media-only refreshes
retain metadata owned by the other downloader. Profile export **with assets**
transfers the metadata; export without assets needs a metadata refresh at the
receiving machine. A Look backup/restoration includes the metadata with its
asset files. An older Look without manifests falls back to the original labels
until refreshed. Producer takeover uses the receiving machine's existing asset
cache; it does not transfer these files. Import an asset-inclusive profile bundle
or refresh the new producer's labels before takeover when needed.

#### Companion and Web Buttons

The updated board uses one non-persistent custom variable,
`racecast_asset_labels`, and a **Racecast asset labels** trigger. Its HTTP GET
reads the relay's local `/obs/asset-labels` every three seconds, stores the parsed
JSON object, and changes only button captions. The same captions appear on
physical buttons and in the native Web Buttons iframe. Existing feedbacks,
colors, actions and button locations remain intact. Alias values are literal
text, including text resembling a Companion variable.

For an existing installation, export the updated board and import only the
required pages while preserving connections as described in [Director](Director).
Page-only imports do not add custom variables or triggers. Add these separately
in Companion's existing configuration:

1. Create custom variable `racecast_asset_labels`. Set its startup value to an
   empty JSON object `{}` and leave **Persist value** off.
2. Create an enabled trigger named **Racecast asset labels**, with a fixed
   three-second interval.
3. Add the existing HTTP connection's **GET** action for
   `http://127.0.0.1:8088/obs/asset-labels`. Select `racecast_asset_labels` as its
   **JSON Response Data Variable**, turn **JSON Stringify Result** off, and leave
   the response-status variable empty.

This adds no OBS connection and does not replace existing connections or other
triggers. A new disposable installation can import the full exported
configuration instead. Without the variable/trigger, or before the first response,
updated buttons keep their exact previous captions. Older imported static boards
retain their static captions until their pages are re-imported. Cached captions
remain during a relay interruption; restarting Companion begins with empty labels
until a new response arrives. Button editor details identify the canonical asset
if two aliases look the same.

### Hiding OBS-only assets from the crew Graphics browser (optional)

The **cockpit**, **Director Panel**, and **Race Control** pages each show a read-only
**Graphics** browser, a click-to-open list of the downloaded still-graphics so the crew
can reference them on air. Some assets are **OBS-internal** (the `Overlay` HUD frame, the
weather overlays, backgrounds, the flag graphics) and only clutter that list. Mark them
with an **`Internal`** column so they are hidden from the browser but **still downloaded
for OBS**.

To use it, give the Assets tab a **header row** and add an `Internal` column, a
Google-Sheets **checkbox** (`Insert → Checkbox`), the same style as the Crew-tab role
boxes:

```
Name                 | Link          | Internal
Standings            | <Drive link>  | ☐
Overlay              | <Drive link>  | ☑
Flag Green           | <Drive link>  | ☑
```

- A **ticked** box = internal → the asset downloads to OBS as before but is **omitted**
  from the crew Graphics browser. Unticked/empty = shown to the crew.
- The `Internal` flag is read **independently of the link**, so you can tick a row that
  has **no link** (e.g. a placeholder-seeded weather overlay) purely to hide it.
- Accepted header names: `Internal`, `OBS only`, `OBS-only`. Column A stays the label
  (`Name`/`Label`).
- Fully optional and backward compatible: an Assets tab with **no header row / no
  `Internal` column** shows **every** graphic in the browser (the previous behaviour).
- Use `racecast graphics --metadata-only` after changing the column, or download
  normally. The flag is captured into `runtime/<profile>/graphics/manifest.json`;
  open desks pick up the local metadata on their normal poll.

A missing graphic is non-fatal: `racecast setup` warns and OBS shows black until you
run `racecast graphics`. The graphics/clips are **never committed**; they always come
from the Sheet. See [Configuration](Configuration#sheet-driven-graphics).

---

## Brands tab

**Optional.** Overrides or adds manufacturer (brand) logos shown in the HUD. Without this tab the committed base logos in `src/assets/brands/` serve for all leagues. Add rows only for manufacturers you want to override or that the base set does not include.

Header row in row 1, two columns:

| Column header | Meaning |
|---|---|
| `Brand` | Manufacturer name; normalized the same way as the Configuration tab's `Brand Key`/`Brand Name`/`Brand` column: lowercased, runs of whitespace replaced by a single hyphen, and any character outside `a–z 0–9 -` removed. So `BMW` → `bmw`, `Aston Martin` → `aston-martin`, `Mercedes-AMG` → `mercedes-amg`; `BMW` overrides the built-in `bmw` logo and a new `Cupra` adds `cupra` |
| `Logo` | A Google-Drive **share link** to the logo image (`File → Share → Copy link`), the same format as the Assets-tab graphics |

```
Brand   | Logo
BMW     | https://drive.google.com/file/d/<ID>/view?usp=sharing
Cupra   | https://drive.google.com/file/d/<ID>/view?usp=sharing
```

`racecast brands` downloads each logo into `runtime/<profile>/brands/<key>.png`. The relay serves `/hud/assets/brands/<key>` from that directory first; if a key is not found there it falls back to the committed `src/assets/brands/` base set. Run `racecast brands` (or the Control Center **Profile** view → **Brands → Download**) before an event whenever logos change.

---

## Event Notes tab

**Optional.** League-owner notes shown through the existing **Notes** button in the Director Panel, Commentator Cockpit, Race Control and Race Engineer desks. Its dialog separates **Notes** and **Documents** into two tabs, keeping one entry in the desk header. The league owner maintains the read-only Sheet tabs. When both lists are empty, the button hides.

Header row in row 1, three columns:

| Column header | Required? | Meaning |
|---|---|---|
| `Heading` | optional | A bold label line shown above its note |
| `Note` | required | The note text; rows with an empty Note are skipped |
| `Priority` | optional | `Important` highlights the note with accent styling and a left border; empty / `Info` / anything else = normal styling |

```
Heading        | Note                                    | Priority
Safety Brief   | Check brake temps before first stint   | Important
Pit Strategy   | Box on even hours for driver swap      |
Weather        | Rain expected after hour 2             | Info
```

The relay reads this tab via `--event-notes-tab` (default `Event Notes`). Disable this reader with `--no-event-notes`; document links remain independent. A custom `--sheet-csv-url` disables both readers, like the Channel and Crew tabs.

## Documents tab

**Optional.** Public document references, kept separate from broadcast graphics and media. Use two header-located columns:

| Column header | Required? | Meaning |
|---|---|---|
| `Title` | yes | Link label, such as Rulebook or Event Document; `Name` and `Label` also work |
| `URL` | yes | Public HTTP(S) link; `Link` also works |

Google Docs share links, published Google Docs HTML links and PDF URLs are all ordinary links. Clicking one opens the original in a new browser tab. The relay reads only this Sheet list; it never downloads or converts the documents. Blank/incomplete rows and unsupported URL schemes are skipped. Sheet order is retained.

Use **Notes → Documents** in any crew desk. If only documents are configured, the same Notes button opens that tab directly. Existing notes-only Sheets keep working. An empty tab shows its empty-state message. The dialog supports keyboard tab switching and Escape to close.

![Existing Notes dialog with separate Notes and Documents tabs](images/event-info-documents.png)

The default tab name is `Documents`, configurable with `--documents-tab`. `--no-documents` disables only document links. Edits are picked up on the normal Sheet/dialog polling cycle. A temporary network failure retains the last received list.

Start with [Documents.csv](https://github.com/jegr78/gt-racing-broadcast/blob/main/src/docs/sheet-template/Documents.csv), then replace its placeholders with your public links. This tab needs no Sheet write-back script changes.

---

## See also

- [League profiles](Profiles), where `SHEET_ID` lives and how leagues switch
- [Configuration & secrets](Configuration): the full `profile.env` key reference
- [Sheet-Webhook](Sheet-Webhook): the optional Apps Script **write** path
- [HUD overlays](HUD-Overlays): how Overlay/Configuration values become the lower-third
- [Race Timer](Race-Timer): the Timer tab in depth
