# Driver radio

A Solo POV profile has two separate AI features for its driver:

- **AI Race Engineer**: English fuel, pace, tyre-temperature and short-status
  answers, plus proactive fuel warnings and completed-lap pace notices. It runs
  whenever it is enabled and live telemetry is present. There is no start button.
- **AI Coach**: explicit personal training with one exercise at a time, progress,
  a debrief and a private history. Enabling it does not start training; only
  **Start training** does.

Neither is a Crew role. The human **Race Engineer** (the Crew role and its
read-only `/console/race-engineer` desk) is a different thing and is not changed
by either switch.

## Where each feature appears

| Output | AI Race Engineer | AI Coach |
|---|---|---|
| Text on a second device | **AI Race Engineer** section of the Console driver desk: presets and latest answer. All messages: **Radio messages** display | **AI Coach** section of the same desk: training controls, focus, review, debrief and private history. All messages: **Radio messages** display |
| Audio | Native voice on the relay PC, when the shared **Voice** settings enable it | The same native voice and the same single playback slot |
| Voice controls | **Voice** row above both sections (pause listening, reply mute, volume, input language), shown while either feature is on | The same row |
| Control Center | **AI Race Engineer** card (switch and agent) | **AI Coach** card (switch and agent) and **AI Coach training** below the settings |
| HUD in OBS | **Race engineer** slot with a headset in front of the text, off until its **Visible** is switched on in the overlay builder | **Coach** slot, off until its **Visible** is switched on |

Every message carries its source, shown on the **Radio messages** display. A message labelled **Feature off** is the hint a switched-off feature
gives when someone asks it something by voice. It appears in the **Voice** row,
because the switched-off feature's own section only says Off, and it stays there
until the next message arrives; it never reaches the HUD. The relay serves the
shared message lane and the native voice controls while either feature is on,
and sends each view only the messages of the features that are switched on
(plus those hints): with the AI Coach alone,
the **Radio messages** display shows the coach messages, and no engineer
messages; with the AI Race Engineer alone, no coach messages leave the relay.

## Radio messages display

**Radio messages** on the Console launcher opens
`/console/driver-radio/messages-view`: a read-only display for a tablet or a second
monitor. It lists the messages of the switched-on features, newest first and in
large type, each with its source (**AI Race Engineer** or **AI Coach**) and time. A
message past its validity (30 seconds, urgent ones 15) stays listed, small and dimmed,
because its values may no longer hold. A new session or saved settings dim the earlier
messages in the same way. The list keeps the last 32 messages and empties on a relay restart.
It has no controls and needs the same Console sign-in as the driver desk. Switching
both features off, or signing out, empties it at the next poll; after a connection
loss it keeps the last messages and retries.

![Radio messages display](images/console-driver-radio-messages.png)

## HUD slots

The HUD has two text slots for the broadcast picture, **Race engineer** and
**Coach**. Each is its own slot in the Control Center **Overlay Builder** (scene
**HUD / Program**) that you position and style like any other text slot. By
default both look like the **Race control** banner and sit above it.

- **Race engineer** shows the text of the current AI Race Engineer message: a
  preset answer, a voice-question answer, or a proactive fuel or pace notice. It
  never shows the spoken question or an AI explanation. The slot clears when the
  message expires, is replaced by a newer one, or becomes invalid (another
  session, car or setup, a pause in live telemetry).
- **Coach** shows the latest lap review of the running training as one line,
  `<focus>: <action>`, or the action alone until the training names a focus. It
  stays until the next review replaces it and clears on **Stop training**, when
  the training context becomes invalid, and before the first review. Calibration
  progress and the debrief are not shown.

Both slots start **hidden**: **Visible** is off by default, so nothing reaches the
stream until the producer switches it on for that slot. With **Visible** on, a slot
still hides while it has nothing to show, and it stays empty while its feature is
switched off or on a profile that is not Solo POV. A long line shrinks to fit the
slot (from 28px down to 14px by default; the builder's fit bounds change that).
The relay serves both lines with the rest of the HUD data, so a refreshed OBS
browser source shows the current text again.

## Enable the features

Start the relay for the Solo POV profile, then open **Telemetry** in the Control
Center. **Driver radio setup** shows the [race setups](#race-setups) and three cards:

- **AI Race Engineer**: **Enable AI Race Engineer** and its own **Optional live AI**
  agent.
- **AI Coach**: **Enable AI Coach** and its own **Optional live AI** agent.
- **Voice**: native voice, microphone override, input language, wake phrase,
  transcription and Google speech. Both features use this one voice
  configuration.

Choose **Save profile radio settings**. The two switches are independent. A
switched-off feature's section in every view shows **Off · enable it in the
Control Center**, while the other feature's section keeps working.

There is no driver list. Anyone signed in to this profile's Console can use an
enabled feature, whatever their Crew role (commentators, Race Control, Race
Engineer desk users and Discord sign-ins included). Console sign-in is still
required for every driver radio page and request. Switching a feature off refuses
its next request and removes its data from open views. The existing Engineer
archive and producer permissions remain separate.

![Driver radio setup: race setups, AI Race Engineer, AI Coach and Voice cards](images/cc-telemetry.png)

While either feature is on, every signed-in Console shows **Driver radio**, which
opens the driver desk. The Director Panel has no driver radio card: the switches and
the training controls live in the Control Center, the driver reads the text on the
Console driver desk, the broadcast shows the HUD slots, and the crew follows along on
the human **Race Engineer** desk.

![Driver-only Console launcher](images/console-driver-radio-launcher.png)

## Race setups

A race setup is a name with up to three sessions: **Practice**, **Qualifying** and **Race**. Each
session has its own length in laps or minutes, lap 1, starting compound, fuel reserve, mandatory
stops and mandatory compounds. A profile keeps up to 50 setups, one per league event or one per
daily race for example. The driver desk and the Control Center show the same list. The Control
Center also works on it while the relay is off.

- **Choose** a setup and its session with one click each, before a GT7 session runs or during it.
  A dashed session is not part of the setup yet, choosing it adds it.
- **Use these values** applies the form to the setup in use only. **Save to setup** also stores
  it. Values that are not saved are dropped when you choose another setup or run a new event start.
- **Manage setups** creates, copies, renames and deletes. **Delete setup** asks with a second click.

No GT7 session start changes the setup. Restarting a race, driving the next one or restarting
the relay keeps the chosen setup and session. When a session with at least one completed lap is
followed by a new one, a setup with several sessions reads **Session not confirmed**: the last
choice stays in use until you choose **Confirm session** or another session. With voice and spoken
answers on, Jeff asks once before the first lap is complete, for example `ERF round 3, qualifying,
confirm?`:

| Answer | English | German |
|---|---|---|
| The named session is right | `yes` | `ja` |
| Another session | `race`, `no, race` | `Rennen`, `nein, Rennen` |
| No, ask again which one | `no` | `nein` |
| Another setup | `next setup`, `setup two` | `nächstes Setup`, `Setup zwei` |

An unclear answer is asked for once more. Without an answer the last choice stays in use. Clear
**Ask which session runs when a new one starts** in the **AI Race Engineer** card to switch the
question off. `Hey Jeff, next setup`, `Hey Jeff, setup two` and `Hey Jeff, qualifying` work at any
time. The number is the one in front of the setup's name.

A fresh `event start` keeps every setup and the last choice, as stored and not confirmed. A
confirmed tyre change belongs to its GT7 session and ends with it.

From the command line: `racecast telemetry setups list` and
`racecast telemetry setups use "Daily A" race`.

## Lap updates

**Short status after every lap** in the **AI Race Engineer** card is off by default. With
it on, each confirmed lap produces one short message, spoken and shown like any other, for
example `Lap 13, P3, last lap was a 1:32.415, your fastest lap, 4 to go, fuel for 9.5 laps.` The position, like the one in **Short
status**, appears only while GT7 reports one. The update comes about two seconds after
the line, because GT7 settles the new position only after it. Fuel is left out until a range is measured.
**Short status** answers in the same format, with the laps left even between the marks.
When a lap beats every earlier one of the session, the update and the **Short status**
answer name it as your fastest lap. A tyre stop does not reset this. Out laps, pit laps
and cut laps do not count.

The fuel warning is part of this update, the **Short status** and the status after a pit stop:

- `box this lap`: the fuel lasts for the running lap, but not for the next one.
- `box next lap at the latest`: it lasts for the next lap, but not for the one after it.
- `not enough to finish this lap`: it ends before the running lap does.

For example `Lap 6, P1, last lap was a 1:48.146, 3 to go, fuel for 1.8 laps, box this lap.` With
the updates off, the warning comes on its own after the line: `Fuel for 1.8 laps, box this lap.`
Jeff says nothing when the fuel reaches the finish. That needs the race length in the
[race setup](#race-setups). When the fuel turns out too short in the middle of a lap, Jeff calls
it at once, ahead of any other message: `Urgent fuel. Fuel for 0.4 laps, not enough to finish this lap.`

The same switch also calls position changes within a lap, for example `Gained 2 positions,
now P4.` or `Lost 1 position, now P7.` The count runs from the last position Jeff named,
in a lap update, the start report or an earlier position call, or else from the first
position seen after the radio started listening. A change is called once it
has held for three seconds, so a swap undone at once stays quiet, and at most every
15 seconds, so a long fight ends in one call with the net result. Only races get position
calls: in qualifying the rank moves with the other drivers' times, not with overtakes.

With a race length in laps in the [race setup](#race-setups), the update also counts down at
`10 to go`, `5 to go`, `4 to go`, `3 to go`, `2 to go` and `final lap`, and **Short status**
always names the laps left.

GT7 counts every lap of a session, including laps that are not race laps. **Lap 1** in
the race setup says which kind the first lap is:

- **Race lap** (the default): every GT7 lap is a race lap.
- **Formation lap**: a manual formation lap before the start. GT7 calls it lap 1, so the
  first race lap is GT7 lap 2.
- **Lap to the box (follow-up lobby)**: in an endurance event each stint runs in its own
  lobby. The race starts normally, every driver comes into the box at the end of lap 1 and
  waits for the GO from the team mate, so GT7 lap 2 is the first race lap again.

Declare the race length in race laps, not GT7 laps. Example: a 12-lap race with a
formation lap is declared as `12 laps` and **Lap 1: Formation lap**. The start report says
`12 laps`. The update after the formation lap names no lap number. Every later update
counts race laps, so the one after GT7 lap 12 says `Lap 12, ..., final lap`, and the finish
report replaces the update after GT7 lap 13, at the real flag. **Short status** and the
laps-to-go answer count race laps too. The non-race lap never sets the fastest lap, never
enters the pace comparison and is no pit stop for the mandatory stops.

**Start and finish report** in the same card is a separate switch, off by default, and
needs that race length. It announces `Starting P5, 12 laps. Let's go!` at a race start
the radio saw itself, and replaces the update of the last lap with
`Started P5, finished P3, best lap: 1:22.015.` The radio saw the start when it read GT7's
lap counter at 0 with a race position and the car was held on the grid for 10 seconds or
GT7 rolled it to the line. Practice and qualifying show a position at counter 0 as well, but
there the driver drives out of the pit lane, so they get no start report even with a race
length declared. A rolling start shows in the pedal inputs, so a telemetry stream another
tool opened without them gets a start report only from a standing grid.
In a race on time the switch also calls the time left at every full hour and at 30, 15, 10 and
5 minutes, for example `2 hours to go.` A call that falls into a pit stop follows after it, with
the time left by then.
A race on time gets `Starting P5, 60 minutes. Let's go!`. Its finish is the first line
crossing more than 2 seconds after the time ran out, counted in the lap times since the start,
because GT7 still grants another lap up to about there; the lap before it is called `final lap`.
The radio's clock starts a few seconds after GT7's, so a crossing that close to the limit gets
neither call at the line: the finish report then follows when the car leaves the track, or at
the next crossing if the race went on. GT7's auto drive settles such a crossing at once when it
takes the car over after the line while the driver still holds the throttle.
When the clock cannot tell whether the lap that just began is the last one, Jeff asks
`Final lap?` after the lap status, answered with `yes` or `no` by voice or with the buttons in
the **Driver Radio** panel, as after a pit stop. `yes` makes the next crossing the finish and
`no` makes the lap after it the final lap, and without an answer Jeff decides as above.
With a formation lap or a lap to the box declared, a race on time gets neither call.
Practice and qualifying setups get no start report. Switching the radio on or saving a
race setup once the car has crossed the line gives none either, and the finish report
then names no start position. A driver who is lapped and flagged before reaching
the declared lap count gets no closing message.

GT7 telemetry does not say which session runs, so the session type is declared in the setup:

| Session | Laps to go and start/finish report | Position in the calls |
|---|---|---|
| Practice | off | left out |
| Qualifying | off | the qualifying rank GT7 reports in this field |
| Race, or not declared | on, as above | race position |

Asked directly (`What's my position?`), Jeff names the position in every session.

With mandatory stops or compounds declared, the update and **Short status** end with what
is still open, for example `1 mandatory stop left, racing hard still required.` Each pit
stop counts once, with or without service, also where the finish line runs through the pit
lane. A spin with a standstill, a car GT7 puts back on the track or a return to the garage is no stop. A compound counts once it is the starting compound
or a confirmed tyre change. There are no separate reminders.

## After a pit stop

From the pit lane until the status after the stop, Jeff names no lap status and no position
change, and in the pit lane no fuel warning either. After the exit an urgent fuel warning still
speaks at once, for a car that left without enough fuel. About 5 seconds after the pit exit one status
follows, with the position, the laps to go and the fuel, for example
`P5, 4 to go, fuel for 9.5 laps.` It has no lap time, because the pit lap says nothing about the
pace, and it leaves out the laps to go while no race length in laps is set. Without the
question below it needs **Short status after every lap**. From the next lap on the lap update comes as usual.

**Ask for the compound after a tyre change** in the **AI Race Engineer** card is off by default.
With it on, Jeff asks `Which compound?` before that status when the stop brought new tyres.
GT7 does not send the compound, while the stop and the tyre change are measured and need no
answer. Say `racing hard`, `Rennreifen weich`, ... A plain `hard` means the racing tyre. The answer
does the same as **Confirm a tyre change**. After a stop without new tyres only the status follows.

![The question after a tyre change in the Driver Radio panel](images/console-driver-radio-pit-interview.png)

No wake phrase is
needed: answer after the radio signal behind the question. Noise does not end the 5 seconds.
The compounds are buttons in the **Driver Radio** panel, so the question also works
without voice or with a closed microphone. Without a clear answer Jeff asks once more. Then
the compound stays unknown, and the status follows. The fuel is never
asked, only reported. The stop at the end of a **Lap to the box** gets the status only.

While a telemetry recording runs, its radio journal keeps every stop with the measured values and
the compound you named, so a stop that was detected wrongly can be examined later.

## Pace comparison

The first flying lap after a pit stop is compared with the last three clean laps before it,
as long as the compound did not change. Without laps before it, the second lap is compared
with the first. Such an early comparison only answers your question and never triggers a
notice on its own.

The full pace trend is available after three comparable completed laps: two as the baseline and
one as the current lap. The out lap and pit laps do not count. With more laps the windows
grow to three laps each. A single slow lap shows in the status answer, but the automatic
pace notice waits for a second slow lap, so one spin or traffic does not trigger it. Once
the newest lap is back on pace, the trend is no longer reported as slower.

## Use the AI Race Engineer

The four buttons request **Fuel status**, **Pace**, **Tyre temperatures** and
**Short status**. With speech on, the answer's text appears when its audio starts, in
the desk, the **Radio messages** display and the HUD. If no audio can follow (speech
off, reply mute, paused listening, failed synthesis), the text appears at once; it
never waits longer than 10 seconds. The desk
adds measurement evidence and the [race setups](#race-setups).
Missing setup limits finish estimates and
strategy conclusions; it does not prevent measured status answers.

Confirm a tyre change only after it has happened. An inferred stop does not
confirm a new tyre stint, the [compound question after a tyre change](#after-a-pit-stop) does. Pace comparisons use completed eligible laps and show their sample basis.

![Driver desk with the AI Race Engineer and AI Coach sections](images/console-driver-radio-desktop.png)

If another view changes the race setups while you edit them, the save is refused. Choose
**Reload race setups**, review the values and enter your changes again. Session/context
changes clear obsolete work. Switching the AI Race Engineer off empties its
section in open views and leaves the AI Coach section running.

![AI Race Engineer switched off, AI Coach section still shown](images/console-driver-radio-access.png)

## Train with the AI Coach

Choose **Practice** or **Time trial**, select **Balanced**, **Consistency** or
**Pace**, then explicitly choose **Start training**. Opening a view does not start
training. Calibration counts suitable completed laps after Start; earlier laps and
the partly driven start lap do not become the new personal baseline.

The view distinguishes the original baseline from the working reference. It shows
one exercise, provisional versus reviewed geometry, repeated progress and measured
lap IDs. A faster lap alone does not establish why it improved. Unsuitable laps
retain the exercise without adding a technique score. **View measured evidence**
shows the observation, interpretation, action and checks behind the current review.

Apply a skill constraint, **Skip exercise** or **Keep exercise** deliberately. A
constraint unsupported by current evidence waits for suitable data. An optional
reference must match current context; shared archives additionally require the
separate Engineer role and producer grant. Replay and stale data are not offered
as current live references or scored as live training.

**Stop training** remains available while another change waits or the displayed
revision has become old. Closing the browser does not stop relay-owned training.
Changed car, track, definition or corrected evidence can reset the comparison basis.
If a form conflicts, reload its current values before applying your draft.

Training explanations use the agent chosen in the **AI Coach** card only when
**Optional AI explanation** is explicitly checked for that training. It defaults
off. Deterministic feedback does not wait for the agent, and private training
history is not uploaded as AI context.

## Private history and the next drive

**Private training history** contains compact checkpoints and end summaries:
worked focus, observed change, interpretation and the next exercise. It keeps the
original provenance and distinguishes provisional results from repeated measured
improvement. Cause remains unknown. A failed final write or interrupted relay
produces a partial summary from the last stored checkpoint.

A Solo POV profile has one driver, so it has one training and one history.
Control Center, native voice and every signed-in Console view show the same
active training and the same history, and any of them can stop it. Histories
that older builds kept per Console identity are merged into the profile's
history once, when the relay starts the coach.

The limit is 32 recent segments and 90 days per profile, pruned on reads and
writes. Raw audio, traces and transcripts are not kept in this journal, and
keeping a recording is not required. **Delete this summary** and **Delete all
private history** affect the profile's history in every view. Deleting active
training also prevents its later checkpoints from restoring that history until
an explicit fresh Start.

A previous skill may be suggested after fresh accepted calibration in a known
compatible car, track, definition and conditions. **Apply suggested skill** is
explicit. Historical times never replace the new baseline. Corrected sources or
unavailable archive permissions remove unproven details from historical views.

## Enable native voice

Native voice runs on the same PC as the relay. The initial topology has the driver
microphone and output on that PC. A phone or another browser can control it and
read text; it does not become a remote microphone or speaker.

1. Install FFmpeg and FFplay on the relay PC. The existing tool setup normally
   provides FFmpeg; ensure FFplay is also available on the executable search path.
2. Explicitly install the pinned local wake and transcription models: **Install
   voice models** in the **Voice** card, or `racecast radio provision`. Provisioning
   verifies checksums and the prepared phrase fixtures. A relay start downloads
   nothing.
3. In the **Voice** card of **Driver radio setup**, deliberately enable native voice for the profile.
   It uses the microphone selected in Control Center unless you enter a
   **Microphone override**. On Windows/macOS the override is the native device name; on Linux it
   is the PulseAudio source identifier.
4. Choose a validated prepared wake phrase and English or German input. Output
   remains English. Arbitrary typed wake-model generation is unavailable.
5. Configure the optional speech/transcription services described below. Without
   speech configuration, the same answers remain available as text.

Once enabled, native voice starts with that profile's relay and keeps working
with all browser/Control Center views closed and OBS stopped. **Pause listening**
is temporary. Clearing **Enable native voice** persistently disables it for the
profile. The desk and card also expose reply mute, volume and session input
language. Closing a view does not change any of these native settings.

A short, quiet two-way radio signal tells you where you stand. A click with a beep means that
you can speak now, a click alone announces a message:

| Signal | Meaning |
|---|---|
| Click with a beep, right after your wake phrase | Jeff heard it and listens, for up to 5 seconds. No signal: say the wake phrase again |
| Click, before a message | An AI Race Engineer message follows |
| Click with a beep, after a question | Jeff listens now: answer without the wake phrase, for up to 5 seconds. Wait for this signal |

Stray speech in the room, such as a video, can still sound like the wake phrase. Jeff then clicks with
a beep and nothing follows; the relay log notes `radio voice woke, but no question followed`.

It uses the same output device and volume as the voice. AI Coach messages have no such signal.
You can pause between the wake phrase and the question. When nothing clear follows, Jeff says
`Say again.` While Jeff speaks he does not listen.

Say the wake phrase for every new question. You can continue directly into the
question, such as "Hey Jeff, will the fuel last at this pace?" A short context
supports follow-ups such as "And if I stay out one more lap?" Each answer uses
refreshed facts. Known questions keep their fixed answers (see the table below). Other questions use
the **Optional live AI** agent selected in the AI Race Engineer card: a short answer
of one sentence and its values, spoken through the configured speech engine. A missing
agent, a hung agent or an invalid result leaves a fixed unavailable answer. Vehicle and
broadcast-control commands are refused. The initial
version does not listen for spoken interruptions while it plays a reply.

Frequent questions get fixed answers at once, without the live agent:

| Question (examples) | Answer (example) |
|---|---|
| `What's my position?` / `Wo liege ich?` | `P3.` |
| `Laps`, `estimated laps`, `How many laps to go?` / `Wie viele Runden noch?` | `Fuel for 8.7 laps, box in 8 laps. About 134 laps to go.` |
| `Do I have enough fuel?` / `Reicht der Sprit?` | `Fuel for 5.0 laps, about 8 minutes, 4 to go, you are fine.` |
| `What's my fuel per lap?` / `Verbrauch` | `3.0 litres per lap.` |
| `How old are my tyres?` / `Wie alt sind die Reifen?` | `Racing medium, 7 laps old.` |
| `How long is my stint?` / `seit dem letzten Stopp` | `2 laps since your last stop.` |
| `What's my fastest lap?` / `schnellste Runde` | `Your fastest lap is 1:23.250, lap 1.` |

The laps to the box follow the fuel range less the reserve, not the tyres, because GT7 sends no
tyre wear. In a race in laps the laps to go are exact. In a race on time they are an estimate: the
time left at the pace of the comparable laps, plus the lap that is finished after the clock ran
out. Stops still to come are not counted in, so it can be a little less. A game pause stops the
clock. When racecast saw the race from lap 1, the minutes are the race's whole length. When it
joins later, enter the **time left**: it counts down from the moment you enter it, and
`race 90 minutes` sets it again at any time. After a restart of the relay enter it once more.

The fuel per lap is the one the HUD and the Race Engineer desk show: every lap driven from the line, pit laps too. Until the first whole lap is measured, it is projected from about a third of a lap on, and Jeff says `about`. The projection was up to 17 percent off on a long track and needs a known track. After a relay restart the laps measured before count on, when car, track, lap counter and best lap still match and the counter moved as far as the time allows. A projection never triggers a fuel warning. The fuel time comes from the median of the last three comparable laps. Tyre age and stint
count from the confirmed tyre change; the stint also counts from a pit lap. Any other
question goes to the live agent: `Copy, checking.` at once, the answer when it is ready.

The race setup can be set by voice too, so no mouse or keyboard is needed before a start.
Jeff reads every setting back in English, so a misrecognition is caught and can be repeated:

| Setting | English | German | Read-back |
|---|---|---|---|
| Session type | `practice session`, `qualifying`, `race` | `Training`, `Qualifying`, `Rennen` | `Copy, qualifying.` |
| Race length in laps | `race 12 laps` | `Rennen 12 Runden` | `Copy, 12 laps.` |
| Race length in time | `race 30 minutes` | `Rennen 30 Minuten` | `Copy, 30 minutes.` |
| Lap 1 is a formation lap | `formation lap`, `we have a formation lap` | `Einführungsrunde`, `mit Formationsrunde` | `Copy, formation lap first.` |
| Lap 1 runs to the box | `box start`, `follow-up lobby` | `Boxenstart`, `Folgelobby` | `Copy, first lap to the box.` |
| Lap 1 is a race lap | `no formation lap`, `normal start` | `keine Einführungsrunde` | `Copy, lap 1 is a race lap.` |
| Starting compound | `starting on racing medium` | `Start auf Rennreifen mittel` | `Copy, starting on racing medium.` |
| Fuel reserve | `reserve 2 litres` | `Reserve 2 Liter` | `Copy, reserve 2 litres.` |
| Tyre change after a stop | `now on racing hard` | `jetzt auf Rennreifen hart` | `Copy, now on racing hard.` |
| Mandatory stops | `two mandatory stops` | `zwei Pflichtstopps` | `Copy, 2 mandatory stops.` |
| Mandatory compounds | `mandatory racing medium and racing hard` | `Pflicht Rennreifen mittel und Rennreifen hart` | `Copy, mandatory racing medium and racing hard.` |

Natural forms work too: `current session is the race`, `this is qualifying`, `die aktuelle Session ist das Rennen`, `current session is the race, six laps` (session and length at once), `the race is 20 minutes`, `we have no mandatory pit stops`, `wir haben zwei Pflichtstopps`. The transcription often repeats a misheard wake phrase (`hey sheriff race`, `hey chair of race`, `hade have no mandatory pit stops`); a leading `hey`-like word with up to two following words that start no command or question is dropped before any question or command is routed, and **You asked** shows the text the radio acted on.

Numbers can be digits or words (`twelve`, `zwölf`, `fünfundzwanzig`). Compound names
accept racing, sports and comfort in soft, medium and hard, plus intermediate and wet; in
German `Rennen`/`Rennreifen`, `Sport`/`Sportreifen` and `Komfort`/`Komfortreifen` with
`weich`, `mittel` or `hart`, plus `Intermediate` and `Regenreifen`. English names also work
with German input. One command sets one value; a race length in laps replaces one in
minutes and the other way round. `race 12 laps` always sets the race's length, also while
qualifying runs. The commands work before a session runs; only a tyre change needs one, without it Jeff answers
`No telemetry session yet. Say it again once you are on track.` These commands change only
the setup in use, not the stored one; vehicle and broadcast controls stay refused. The driver desk shows and
edits the same values.

Once confirmed, the setup also reaches the telemetry recording: it fills the empty fields of the
recording's context (see [Telemetry](Telemetry)). While no race setup is in use, a context
prepared in the Control Center serves as the radio setup. Values entered in the context
of the running session win. Every radio message, with the driver's question, is kept in a journal next to
the recording.

Instead of one command per value, say `Hey Jeff, ask me for the session info` (German: `Hey Jeff, frag mich nach den Session Infos`). The radio also accepts the common mishearings of that request, such as `asked me about the session`. Jeff then asks one question at a time: session type, race length, lap 1 (`Is lap 1 a formation lap or a lap to the box?`), starting compound, mandatory stops, mandatory compounds and fuel reserve. The microphone opens with the radio signal behind each question (the radio prepares it while the question plays) and listens **5 seconds** for the answer without a wake phrase, so answer right away. Answer with the value only: `race`, `12 laps` or `30 minutes`, `formation`, `box` or `none`, `racing medium`, `two` or `none`, `racing medium and racing hard` or `none`, `2 litres`. Say `skip` (`weiter`) to move on or `stop` (`abbrechen`) to end. While it listens for an answer, the recognition only knows the interview vocabulary, so short answers like `two` or `race` are not misheard as other words. Without an answer, with an unclear one or with one the recognition is unsure of, Jeff asks once more (`Say again. ...`) and then ends the interview. At the end he reads everything back in one line, for example `Copy, race, 12 laps, formation lap first, starting on racing medium, 1 mandatory stop, mandatory racing hard, reserve 2 litres.` The answers take the same path as single commands, including the recording context.

Wake-gated coaching vocabulary is deliberately narrow:

| Request | English | German |
|---|---|---|
| Start / stop | `start training` / `stop training` | `Training starten` / `Training stoppen` |
| Time trial | `start time trial training` | `Zeitfahren starten` |
| Objective | `objective balanced`, `objective consistency`, `objective pace` | `Ziel ausgewogen`, `Ziel Konstanz`, `Ziel Tempo` |
| Skill | `focus on braking` or another supported skill | `Fokus Bremsen` or another supported skill |
| Skip / keep | `skip focus` / `keep focus` | `Übung überspringen` / `Fokus behalten` |
| Current state | `training status`, `current focus`, `training evidence` | `Trainingsstatus`, `aktueller Fokus`, `Trainingsbelege` |

Supported English/German skills are braking/Bremsen, throttle/Gas,
steering/Lenken, gear/Schalten, speed/Geschwindigkeit, line/Linie, pace/Tempo and
consistency/Konstanz. Use `any skill` / `alle Techniken` to remove the constraint. Ambiguous
coaching requests ask for clarification and do not guess an action. Output stays
English and uses the shared radio queue; urgent Engineer output has priority.

OBS software mute does not pause listening. A hardware microphone mute
removes its input signal too. Questions may remain audible through your normal
broadcast microphone. Radio does not alter OBS sources, microphone filters or
routing.

### Send the replies to the broadcast

The replies play on the system's default output unless you choose a device. To put them
on air without capturing all PC sound, play them into a virtual audio cable that OBS
captures:

1. In the Control Center under **General Settings > Devices**, set **Radio voice** to the
   cable's playback side and **Save**, or run
   `racecast device-scan --radio-output "<name>"`. Both need OBS running and list devices
   on Windows. Elsewhere, enter the device name as `RACECAST_RADIO_OUTPUT` in `.env`.
2. Restart the relay.
3. In OBS, add an audio input capture of the cable's recording side. Set its audio
   monitoring to **Monitor and Output** so the driver hears the replies too.
4. In OBS under **Settings > Audio > Advanced**, set **Monitoring Device** to the
   headphones, not to **Default**. If the default output is ever the cable, OBS plays its
   monitoring into the cable it records, and the sound feeds back into a constant roar.

If the chosen device is missing, the reply stays text only, the voice status shows
`playback_failed` and the relay log names the device.

## Speech and transcription services

Check **Speak answers** in the **Voice** card and choose one **Speech engine**. There is
no fallback between engines and no silent voice substitution: if the chosen engine
fails, the text appears without audio. Speech output is English.

**Local Kokoro** is the default. It runs on the relay PC, needs no key and sends nothing to a service. The
voices are Michael (default), Fenrir, Heart and George. Choose **Install Kokoro voices**
(`racecast radio provision --kokoro`) once. It downloads about 400 MB: a private Python
runtime, hash-pinned packages and the model. **Test Kokoro** (`racecast radio smoke
--kokoro`) measures the model load and the speed. Each synthesis uses four CPU
cores, six on a CPU with 12 or more logical cores, at normal priority; check OBS and your game under real load before relying
on it during a broadcast. An answer starts as soon as its first sentence is ready; the
next ones are synthesized while it plays. On a busy PC a pause between two sentences can
follow. An answer that is being spoken ends normally when the game is paused; nothing new
starts until it runs again. The status after a lap is synthesized while the radio waits two
seconds for GT7 to settle the position, so it can start right after that wait. The relay's log names how long it took. Intel macOS is not supported. The runtime contains GPL components (eSpeak NG, phonemizer), is downloaded
separately and runs as its own process: see [Third-party licenses](Third-Party-Licenses).

**Google Studio-Q** must be selected deliberately. It uses Google Cloud Text-to-Speech **en-US-Studio-Q**. Configure the
existing machine setting `RACECAST_GCLOUD_TTS_KEY`. Credentials stay on the relay. Only
answer text is sent for synthesis.

**Test Google speech** in the **Voice** card (`racecast radio smoke --allow-cloud`)
makes two configured synthesis requests and measures cold, warm and cached latency
without playing audio. It incurs normal
provider usage. Run it deliberately; ordinary tests never make paid calls.

Transcription choices are independent:

- **Local Vosk** is the lightweight default after model provisioning. Recognition
  can miss free questions, especially in noise. Repeat the wake and question, or
  use a preset if the transcript is wrong.
- **Local whisper.cpp** uses its separately installed `whisper-cli`. Run
  **Install with whisper.cpp weights** (`racecast radio provision --whisper`) to download pinned multilingual tiny
  weights. Optional machine settings `RACECAST_RADIO_WHISPER_EXE` and
  `RACECAST_RADIO_WHISPER_MODEL` select an installed executable/model. Synthetic
  English checks worked with tiny/base; the first German synthetic phrase was
  unreliable. Verify recognition with your own voice before relying on it live.
- **Google Speech** requires explicit profile selection and the separate machine
  key `RACECAST_GCLOUD_STT_KEY`. Only the wake-gated utterance, including at most
  two seconds of pre-roll, is uploaded. Ambient listening is never uploaded
  continuously. There is no automatic local/cloud fallback.

Microphone buffers are bounded to 16 seconds and are not written as raw recordings.
Transcription and synthesis have separate short work budgets. Recognized questions
and answers stay in bounded volatile session history. Session/context changes and
relay shutdown invalidate pending work and old playback.

Optional live AI uses the isolated agent chosen in the feature's own card. Its small fact package
contains the current allowed telemetry and short question context. Busy, missing,
invalid or late AI leaves deterministic text intact. Numerical claims are checked
against supplied facts. A measured answer of the AI Race Engineer stands alone, without an AI
interpretation. The optional AI Coach explanation remains labelled separately. A question the
fixed answers do not cover is acknowledged at once with `Copy, checking.`; the answer
follows when the agent has it, after up to 60 seconds, and is valid for 30 seconds from
its arrival. If a lap ended meanwhile, it starts with `As of lap N.` A hung or failed
agent gives the fixed reply instead. An urgent warning still comes first, and agent
prose does not enter the deterministic HUD.

## When voice is unavailable

The visible native state distinguishes disabled, paused, listening, transcribing,
responding and error conditions. Missing models, device permissions, unplugged
microphones, failed providers or playback do not remove preset text. The service
retries device/worker failures with bounded backoff. Failed cleanup retains the
old playback slot until termination succeeds, preventing a second output owner.

When the local recognition is unsure of a wake request, Jeff answers `Say again.` and
the message shows what was heard as `You asked: ...`. To see what the radio recognised,
including interview answers, read the relay log (`racecast relay logs`): every
transcription is one line, for example
`radio voice heard 'race' (confidence 1.0, interview answer)` or
`radio voice unsure, heard 'two' (confidence 0.55, wake request)`.

Shared microphone access with OBS/Discord and real acoustic wake accuracy depend
on the OS, device and environment. Verify them on the producer PC. Synthetic CI
covers the software lifecycle; live microphone capture, paid-service latency and
hardware coexistence are separate deliberate checks.
