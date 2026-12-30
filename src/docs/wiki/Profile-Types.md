# Profile types: endurance and solo

A profile is one league or one show. It has a type, chosen when you create it.

> New to solo? The [Solo broadcast deck ↗](https://jegr78.github.io/gt-racing-broadcast/solo.html) walks the
> profile, the stream target and the event.

| | Endurance | Solo commentary | Solo POV |
|---|---|---|---|
| For | a race in stints, one commentator per stint | one race, commentated from this PC | one race, broadcast by its driver |
| Main picture | the commentators' streams, Feed A and Feed B | your capture card | your console through the capture card |
| Program scene in OBS | Stint, Splitscreen at a handover | Program | Program |
| Schedule, link submissions, NEXT | yes | no | no |
| Practice, qualifying, race | endurance qualifying is an event of its own | one event, switched in the Director Panel | one event, switched in the Director Panel |
| Webcam, with its frame on the HUD | no | yes | yes |
| Tyres/fuel crop | no | yes | no |
| Your own GT7 telemetry, recording, [Race Engineer](Race-Engineer), [driver radio](Driver-Radio) | no | no | yes |
| [Driver telemetry](Driver-Telemetry) of the whole field, live timing | if the league switches it on | if switched on, one lobby | if switched on, one lobby |
| [YouTube and Twitch at once](Solo-Simulcast) | no | yes | yes |
| POV feed, a driver's stream shown small over the program | yes | yes | yes |

**POV means two things.** The *POV feed* is that small second picture, and the Sheet's `POV` tab
and the panel's `POV` key belong to it. A *solo POV profile* broadcasts your own console, and its
main picture is the capture card.

An endurance league starts as a copy of an existing profile, see [League profiles](Profiles), and
follows [Set up the broadcast PC](Set-up-the-broadcast-PC) and [Run an event](Run-an-event).

## Set up a solo profile

1. **Create it.** Control Center → **Profile** → **New profile**, Kind **Solo**, Template
   **Commentary** or **POV**. *CLI: `racecast profile new <name> --kind solo --template commentary|pov`,
   then `racecast profile use <name>`.*
2. **Sheet.** Put the Sheet's ID into `SHEET_ID`. A solo Sheet has the tabs of the
   [Sheet template](Sheet-Template) without `Schedule` and `Qualifying`. Flag the commentators in
   the `Crew` tab.
3. **Devices.** Start OBS, then **General Settings → Devices**: capture card, webcam and microphone,
   for commentary the tyres/fuel source, for POV the PlayStation. *CLI: `racecast device-scan`,
   `racecast gt7-discover`.*
4. **Assets and OBS.** **Profile → Assets → Download**, then the **Setup** view's `setup` step.
   Do it after step 3, because `setup` writes the devices into the OBS file. Import
   `runtime/<profile>/GT_Racing_Solo.import.json` in OBS (**Scene Collection → Import**). After a
   device change run `setup` again and import again.
5. **Stream target.** Set the platform in the Sheet's [Channel tab](Sheet-Template#channel-tab).

The devices belong to this PC, not to the profile.

## Run a solo event

1. **Start event** on Home. There is no Qualifying option: practice, qualifying and race run in the
   same event.
2. Open the Director Panel, take **PROGRAM** and start the stream.
3. When GT7 changes from qualifying to the race, press **switch → RACE** in the panel's Schedule
   area, and **switch → QUALIFYING** before a qualifying session. It only changes the timing: best
   laps in qualifying, positions in the race.
4. End the stream, then **Stop event**.

A solo profile has one producer, so there is no producer takeover: Home shows no stint field and
no **Take over**, and `racecast event takeover` refuses. The OBS benchmark and the
[smoke test](Smoke-Test) are for endurance profiles only.

The controls are described under [Solo mode](Director#solo-mode) in the Director guide.

---

> This page is generated from `src/docs/wiki/` in the main repository: don't edit it here by hand.
