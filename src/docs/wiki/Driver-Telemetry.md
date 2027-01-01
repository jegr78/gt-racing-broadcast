# Driver telemetry: the driver guide

Drivers can send their own GT7 telemetry to the broadcast. A small program, the
**sender**, runs on a device on the same network as the PlayStation, receives the
console's telemetry and passes it to the producer's relay. It sends nothing else, and
it does not change what the PlayStation or your other apps do.

![The invite page](images/driver-invite-page.png)

## Set up before race day

Set the sender up any day before the race with the
[sender setup page](https://jegr78.github.io/gt-racing-broadcast/sender-setup.html). It
needs no invite link: pick the device, download the sender from the latest release and
start it without `--url` and `--code`. The sender then runs in practice mode and uploads
nothing. Once its dashboard shows the PlayStation in green, the device is ready. On race
day you only get your command from the invite page below.

## Get your command

1. Open the invite link the producer shares for the event.
2. Pick your entry and, in an endurance race, your stint. In qualifying the list offers
   the qualifying segments, in the race only the stints. With a
   [segment plan](#qualifying-segments) it offers only your entry's segments.
3. Type your name (up to 24 letters, digits, spaces, `_ . -`; your PSN Online ID fits) and
   press **Get my sender command**.
4. Pick the device the sender runs on. The page preselects the one you opened it on and
   shows what to download, with the store link for Termux or a-Shell, and one command
   with your personal code.

The page then shows where your registration stands: **Waiting**, **Approved** (no data
from the sender yet), **Live**, **No data** (the sender went quiet), **Rejected** or
**Disconnected**. The browser remembers the registration, so the page shows it again
after a reload; **Register again** forgets it and fetches the entries and segments anew, so
a segment Race Control confirmed since you opened the page, like the Super Pole, is on offer
without a reload. Your registration is a request.
Race Control or the director compares it with the car in the GT7 lobby and approves it,
and only then does the relay use your telemetry. Start the sender right away anyway.
Until the approval it says `Waiting for Race Control to approve you` and asks again every
ten seconds. Once approved, it says `Approved by Race Control` and starts sending. Race Control may correct your
name, entry or stint when it approves. A rejected registration stops working: the
sender says to register again and sends no more. Its dashboard stays open with the reason
until you stop the sender. If you register twice, Race Control sees both
requests marked as duplicates and approves the one it trusts, so keep using the newest
code and tell Race Control.

The code works for the whole event once approved, also after a relay restart. When the
producer renews the invite link, open the new link and register again. Every approval
starts over.

Driving the next stint or segment too, like the Super Pole after Q1? The running sender
signs you up for it without the invite page: see
**Next stint or segment** in its [Settings](#settings). Every segment needs its own approval.


## Qualifying segments

A qualifying event can run in several segments one after another, such as two Q1
groups and a Super Pole. The league lists them as rows of the Sheet's
[Qualifying tab](Sheet-Template#qualifying-tab), and each row's optional `Class` and
`Entrants` cells say who drives it. In an endurance event in qualifying mode the invite
page then offers each entry only its own segments:

- a segment without `Class` and `Entrants` is open to every entry;
- a `Class` limits it to the entries of that class;
- a group name such as `A` limits it to the entries whose Configuration `Quali Group`
  is `A`;
- an advance rule such as `top 7 of Q1 A, Q1 B` opens it only to the entries Race
  Control [confirmed](Race-Timing#confirming-who-advances) as advancing from those segments. Until
  then nobody can sign up for it, and sign-up opens with the confirmation.

An entry without a segment sees a note in place of the segment list. A registration for
a segment the entry does not drive is refused with `your team does not drive <segment>`.
When the Configuration's `Quali Driver Change` says `no`, a team keeps the driver of its
first segment: a later segment refuses another name with `your league keeps one driver
per team through qualifying: <name> drove <segment>`. The names are compared ignoring
case and extra spaces, and a rejected registration does not count. In the race, and in
qualifying without the two columns, sign-up works as before.

## New event or continued event

**Start event** (`racecast event start`) decides whether it starts a new event or
continues the current one. It continues when **Stop event** has not ended the
profile's event, the invite or the relay's last sign of life is younger than 12 hours,
and the invite is younger than 36 hours. While the event's invite exists, the relay
refreshes its sign of life every minute and records the race stint on air, also after
a `racecast relay restart`. That covers a relay that died mid-race and a plain Start
event afterwards. A
continued event keeps the invite with every driver code and approval, the public timing
link, the race corrections, the race recording and the report window, the same as
`--stint` or `--part`. It also resumes the broadcast where the relay left it: the
race stint that was on air and the broadcast Part (`resuming stint 5, Part 2`).
`--stint` or `--part` sets that value by hand and the start still resumes the other
one, so a stint typed into the Control Center's Start event field keeps the Part. A Part resumes only in the mode it was saved in,
so `--qualifying` resumes a qualifying Part and never a race stint. A Start event
while the event's relay still runs keeps all of this as well and leaves the relay's
stint and Part alone. A relay restart (`racecast relay restart`, the Control Center's
relay **Restart**) comes back on the race stint that was on air as well: it reads the
stint from the running relay, or from the event's record when the relay no longer
answers, and says `resuming stint 5`. A relay in qualifying mode comes back in
qualifying mode instead (`resuming qualifying mode`); when it no longer answers, the
event's record decides, which follows a live mode switch within a second. The Part pointer survives a restart on its own.

The running race survives a relay restart too. Every second the relay keeps each team's
and each car's counting state in the event's race recording, and a restarted relay
takes it back before the first car sends: the distance across every stint lobby, the
pit stops, the active car and its driver, the stint lobby and stint laps, the tyre log
and the counted laps. The cars then count on from their own GT7 counters, as after a
short gap in their data. The gaps come back once each car has passed where the car
ahead of it was. What happened while the relay was down, such as a pit stop or a driver
change, the race reads only from the cars' data after the restart; Race Control
corrects anything it missed by hand. A running estimate and the lap a car was on when
the relay stopped are not kept. A race reset, a new event and another layout leave
nothing to take back. A finished race comes back finished, with its classification and
its gaps, and the finish does not count again: the league result is not sent a second
time and the live timing table is not put on air again. A correction or a retirement
after the restart clears the kept gaps, since they no longer match the result.
A relay whose schedule is empty takes the stint from the event's record too. The feeds
start stopped, as on every relay start with manual arm. `--stint N` sets the stint by
hand and means a race stint, so it ends qualifying unless `--qualifying` is given as well. On a relay that runs without an unstopped event (none, or one
past the limits above) Start event begins a new event: a new invite and timing link
and a new report window. It also asks that relay to drop the last race's data, as a
new event does, and to start a new race recording. The first continued event after upgrading to this version
resumes Part 1, because the Part pointer saved by an older version has no mode.
Otherwise it is a new event: a new invite and timing link, the
last event's corrections cleared and a new race recording. The command output and the
Control Center job log say which one applied (`continuing today's event: driver codes
and timing link kept` or `new event: new driver codes and timing link`). To start a new
event within the 12 hours, press Stop event first.

## Which setup

GT7 sends telemetry to every device that asks for it, but on one device only one
program can receive it. Pick the line that matches what you already run:

- **Nothing else receives your telemetry:** run the command as shown, on a PC, laptop,
  tablet or phone.
- **A dashboard on your phone:** the sender has its own, with speed, gear, fuel, lap
  times and the delta, and shows it on a phone or tablet in the same Wi-Fi (see [Your own
  dashboard](#your-own-dashboard)). No second device is needed for that.
- **Another dashboard app on your phone, or any app not listed below:** run the sender on a
  second device on the same network. GT7 sends to both devices. gt7dashboard, AI Race
  Engineer, Sim Dashboard, Telemetry Racing, Victory Dash, D-BOX and GT7Proxy document
  no way to pass GT7 packets on or take them in, so they need this setup.
- **SimHub on the same PC:** SimHub's GT7 game configuration has a **Game telemetry UDP
  port** and **Forward UDP packets to**, and no heartbeat switch. Two setups work:
  - The sender forwards to SimHub: in the dashboard's **Settings, Send to another app**,
    add `127.0.0.1:PORT`, set SimHub's game telemetry port to the same port, then restart
    SimHub so it takes the new port. The sender keeps 33740 and passes every packet on.
  - The sender reads what SimHub forwards: add `--listen PORT` with the port SimHub
    forwards to on this PC at `127.0.0.1`, a switch from [Advanced](#advanced). The sender sends
    no heartbeat, and a SimHub that already forwards stays as it is.
- **GT Race Engineer on the same device:** its forwarding setting, labelled "Telemetrie
  Forwarding" in the German app, makes it receive forwarded telemetry. Its console entry
  then reads "FORWARDED". It does not forward. Add `127.0.0.1:PORT` under **Send to
  another app** and enter the same address and port in GT Race Engineer.
- **Coach Dave Delta on the same PC:** turn on "Enable Custom Port" in Delta and enter a
  port, then add `127.0.0.1:PORT` with that port under **Send to another app**.
- **Sim-to-Motec on the same PC:** start it on a port other than 33740, which makes it
  wait for forwarded packets, and add `127.0.0.1:PORT` under **Send to another app**.
- **EzioDash on the same iPhone or iPad:** the app documents an experimental listening
  port for forwarded packets. This was not tested with the sender, so prefer a second
  device.
- **Several of these apps on the same device:** add one address per app, for example
  `127.0.0.1:20777` and `127.0.0.1:33741`. Every app gets every packet unchanged. A name
  is looked up when you add it, and a repeated app counts once. An app that is closed
  costs nothing else: the relay and the other apps keep getting everything, and the
  settings mark that address with "cannot send".

On every device, the iPhone included, the sender finds the PlayStation on the network by
itself. Where the network refuses its search broadcast, as on an iPhone ("No route to
host"), it sends the request to every other address of the device's network instead (the
254 addresses that share its first three numbers) and takes the PlayStation that answers.
Entering the PlayStation's IP is a fallback for any device: only if the sender reports "no
console found", type the IP into the invite page, and the command ends with
`--console <PlayStation IP>`. The PlayStation's network settings show the address.

## Your platform

The console sends from a port of its own, so its packets do not count as an answer to
the sender, and a firewall that filters inbound UDP drops them. Whether you have to do
anything depends on the platform. Windows asks when the sender first listens, and you
allow it. macOS asks only with its firewall switched on. Only Linux with an active
firewall needs a rule for UDP 33740. A sender that takes packets another device forwards
needs `--listen PORT --bind 0.0.0.0` and the same rule for that port. The upload to the relay is one outgoing HTTPS connection, which the
sender keeps open through Funnel and opens again after an error. A proxy set in the
system or in `HTTPS_PROXY` carries it through a tunnel, and the sender still checks the
relay's certificate.

- **Windows.** Download the Windows program and run the `.\racecast-sender-windows.exe ...`
  command in its folder. With Python 3.8 or newer from python.org you can run the script
  instead: pick **Linux PC** on the invite page for its link and command, then run that
  command with `py` in place of `python3`.
  The program is not signed: SmartScreen shows
  "Windows protected your PC", choose **More info → Run anyway**. When Windows asks
  whether to allow the program on networks, allow **private networks**.
- **macOS.** The macOS program runs on Apple silicon (M1 and later) only: the page's
  command runs `chmod +x racecast-sender-macos` and then the program. An Intel Mac, or
  any Mac with Python 3 from python.org, picks **Linux PC** for the script and its
  `python3 racecast-sender.py ...` command instead. The program is not signed: macOS refuses the
  first start, then open **System Settings → Privacy & Security** and choose **Open
  Anyway**. With the macOS firewall on, allow incoming connections when it asks. With
  it off, nothing asks. macOS also needs Local Network access for the app the sender
  runs in, usually Terminal. When it is missing, the sender and its dashboard say "macOS
  blocks the sender from the local network": turn Terminal on under **System Settings →
  Privacy & Security → Local Network**. If it is on already, restart the Mac.
- **Linux.** Run the Python command. Only an active firewall needs a rule, with ufw:
  `sudo ufw allow 33740/udp`.
- **Android (Termux).** Install Termux and run the setup command the invite page shows
  once, `pkg install -y python curl && curl -fLo racecast-sender.py "<script link>"`
  (the quotes matter), then the Python command. Run `termux-wake-lock` first so Android does not
  pause Termux. After the race `termux-wake-unlock` in Termux releases it.
- **iPhone (a-Shell).** Run the setup command the invite page shows once,
  `curl -fLo racecast-sender.py "<script link>"`, then the Python command. a-Shell needs
  Local Network access (iOS asks at the first start, Settings, a-Shell otherwise): the
  sender then finds the PlayStation address by address, since iOS refuses its broadcast.
  An iPad was not tested. iOS runs a-Shell only in the
  foreground: keep a-Shell in front and the device charging. a-Shell keeps the screen on
  while the sender runs, so Auto-Lock needs no change. The probe ran 15 minutes this way
  at 59.9 packets per second without a loss.

## Your own dashboard

When the broadcast runs a newer sender than yours, the sender says so once: "A newer
racecast-sender is out" and how to install it (see [Updates](#updates)). A copy that
cannot update itself says "download it again from the invite page". It keeps sending
meanwhile.

> Step by step with screenshots: the [Telemetry Sender deck ↗](https://jegr78.github.io/gt-racing-broadcast/telemetry-sender.html).

The sender also shows your own telemetry as a dashboard. At start it opens the page in
the browser by itself. No browser came up? Type the address from its first line,
`http://127.0.0.1:33780/`, into a browser on the device the sender runs on.
On an iPhone or iPad the sender opens the page in a-Shell's own browser, because Safari
in front would pause a-Shell: see [Only an iPhone](#only-an-iphone). a-Shell's back
button closes that browser and shows the sender's lines; tap that screen, then the keyboard's return key, to open
the dashboard again. On Linux without a desktop it opens none.

![The sender dashboard, Full view](images/sender-dashboard.png)

- **What it shows.** Speed, gear, rpm, throttle and brake, your position, tyre
  temperature, fuel with the laps left (`~` marks a projection before the first whole lap; the fuel per lap averages every lap driven from
  the line, pit and slow laps too), the lap times (last, best, average and optimal),
  the delta to your best clean lap with that lap's time, the predicted lap and a trace
  of throttle and brake. In an event the sender keeps your best clean lap at the
  broadcast. When you switch to another device in the same session, the new one takes
  that lap and shows the delta from its first lap that starts at the line.
- **Four tabs.** **Full** shows everything. **Simple** shows the few numbers you need
  while driving. Switch between them with the tabs or by swiping. On a phone, Simple reads
  best. A phone held sideways fits Full on one screen without the pedal trace; held
  upright, Full scrolls. **Log** and **Settings** follow below.
- **Tyres.** A tap on the tyres cycles between both, the average and the current
  temperature. Both shows the 30 second average big and the current value below it.
- **No data.** When no packet arrived for 2 seconds, the page shows "waiting for GT7".
- **Screen.** The page asks the browser to keep the screen awake, where the browser
  allows it: on `localhost` and over HTTPS.

### Status bar

The status bar at the top right of every tab shows how the sender runs. Green means all
is well. An amber or red chip says what to check.

| Chip | Colour | What it means and what to do |
|---|---|---|
| Race Control: Waiting | amber | Race Control has your registration. Leave the sender running, it waits by itself. |
| Race Control: Approved | blue | Approved, the broadcast has no data from GT7 yet. |
| Start a session in GT7 | amber | Shows beside Approved while GT7 sends nothing. Drive out, on track or in the pits. |
| Race Control: Live | green | The broadcast receives your telemetry from GT7. |
| Race Control: No data | amber | No data from your sender for a while. Look at the PlayStation chip and the Log. |
| Race Control: Rejected | red | Check your entry and stint on the invite page and register again. |
| Race Control: Disconnected | red | Race Control disconnected this code. Register again. |
| Race Control: Dropped | red | This registration is no longer valid. Register again. |
| Register again on the invite page | red | Shows beside Rejected (with "Check your entry and stint"), Disconnected and Dropped, in place of the other chips: the sender sends no more. Press Ctrl+C, register again and run the new command. |
| Race Control: checking | grey | The sender has not read the answer yet. It works on regardless. |
| PlayStation 60/s | green | Telemetry arrives, with the packets per second. |
| PlayStation: searching | amber | No console found yet. Start a session in GT7, on track or in the pits. Still searching? Enter the PlayStation's IP on the invite page and use the new command. |
| PlayStation: no data | red | No packet for a while. Menus and replays send nothing, it comes back on track. |
| Last upload N s ago | green, amber from 10 s, red from 30 s | When the last upload went through. |
| Upload problem | amber, red from 30 s | No upload went through and uploads fail. Check the internet connection. The Log says why. |
| No upload yet | grey | Nothing sent yet, for example while you wait for the approval. |
| Status not available | red | The page lost the sender. Is its window still open? Run the command again. |

The Race Control chip uses the invite page's words. In practice mode the bar shows
**Practice: nothing is uploaded** and the PlayStation chip, and no upload chip.

### Settings

**Settings** changes the sender itself, and the sender saves it for the next start. Only
the browser on the device that runs the sender can change it. A phone or tablet shows the
settings but cannot change them.

- **Speed.** km/h or mph.
- **Temperature.** °C or °F. Speed and temperature are two choices, so mph with °C works
  too. Every screen and the full-screen terminal dashboard follow them.
- **Phone or tablet.** Turn on the switch to show the dashboard on a phone or tablet in
  the same Wi-Fi. The settings say "Switching on for phones and tablets..." for up to
  10 seconds, then a QR code appears with the address beside it. Scan the code with the
  camera of the phone or tablet, or type the address into its browser. The address ends
  in `?t=` and a key that changes at every start, so scan again after a restart. Without
  that key the page refuses and shows "forbidden". Turning the switch off closes the page
  for the network at once. If another app uses the port, the settings say so and the Log
  names it.
- **Event.** Set the sender up before race day in practice mode. On race day, copy the
  command the invite page shows, paste it into the box and press **Join**. When the sender
  runs on the device with the invite page, **Open in my running sender** under the command
  opens the dashboard with the command already in the box and names the event it joins:
  press **Join** only if the link came from your invite page. The link never joins by itself, and a run started with `--url` and `--code` takes no
  other command. It reaches only a dashboard on the default port 33780. On an iPhone it is
  missing, because Safari in front would pause a-Shell: paste the command in the
  dashboard inside a-Shell instead. The sender
  then sends to the event without a restart, and the status bar shows Race Control, the
  PlayStation and the upload as after a start with that command. Settings then names the
  event's address and your entry. **Leave event** returns to practice. The sender keeps
  the joined event for the next start, so a restart with the dashboard joins it again by
  itself. A start with `--tui` or without the dashboard page stays in practice, keeps the
  event saved and says so in one line. After 36 hours the sender forgets a joined event at
  its next start, because no invite lasts longer. When the broadcast ends your code,
  because Race Control rejected or disconnected it or the producer renewed the invite
  link, the sender returns to practice and forgets the event. Settings says why: register
  again and paste the new command. A `--console` address in the pasted command is not
  used by the running sender, and Settings says so. Starting the sender with the invite
  page's command works as before. Such a run offers no Event box and leaves the joined
  event saved for the next practice start.
- **Next stint or segment.** While the sender sends to
  an event with your code, from a pasted command or one started from the invite page,
  this box names the stint or segment you are registered for and offers the event's
  others for your entry, like the Super Pole once Race Control confirmed your team
  advances. Pick one and press **Sign up**. Your entry and name stay the same; to change
  them, register again on the invite page. Race Control approves the sign-up like a
  registration on the invite page. The box says `Signed up for SP: waiting for Race
  Control`, then `Race Control approved SP. Press Switch now once Q1 A is over.` The
  sender keeps sending for the current one until you press **Switch now**, so nothing of
  it is lost; switch before your next session starts. A rejected sign-up says so and the
  current registration goes on. Signing up again drops the earlier sign-up that still
  waits, and so does leaving or joining another event. A joined event saves the new
  code, so the next start uses it. The box shows only in the browser on the device that runs the
  sender, and only for an event with stints or segments.
- **Send to another app.** For SimHub, GT Race Engineer or a similar app: type the
  address that app receives on, like `127.0.0.1:20777`, press **Add** and enter the same
  port in that app. **Remove** stops one. See [Which setup](#which-setup) for each app.
- **This screen.** What the tyres show and which widgets this screen hides. Each screen
  keeps its own choice, so the tablet can show Simple while the PC shows Full.
- **Sender.** The racecast release this copy of the sender came from, like
  `racecast-sender v2.0.0`. A copy from the source tree says `development copy`.
  `--version` prints the same. When a newer sender is out, the Settings tab shows a dot and
  this card offers **Install and restart**. See [Updates](#updates).

![Settings: the phone or tablet switch with its QR code](images/sender-settings-qr.png)

![Settings: Send to another app with one app address](images/sender-settings-forward.png)

![Settings: Event in practice mode, with a pasted command before Join](images/sender-settings-event.png)

![Settings: Next stint or segment, the Super Pole approved with Switch now](images/sender-settings-signup.png)

### Updates

Without an event the sender asks GitHub for a newer release when it starts and every 6
hours after that, and offers the latest release. Joined to an event it asks the event's
broadcast instead and offers only the release that broadcast runs, so your sender matches the broadcast on race day and
is never newer than it. A preview build of the broadcast offers nothing.

- In the dashboard: **Settings**, **Sender**, **Install and restart**. The sender downloads
  the new file, checks it against the checksum GitHub states for it and puts it in place of
  the running one. It then starts again with the same command, on Windows in a new
  terminal window. In an event the upload pauses for a few seconds and the sender goes on with the
  event and your current code, also after a **Switch now**. The open page reloads itself. A
  phone or tablet shows the offer but cannot install it, and a network dashboard needs its
  new QR code after the restart.
- If the new sender does not start, the terminal says so: run the start command again. In
  a-Shell tap the up arrow, then the keyboard's return key.
- In a terminal: `--update` installs the offered release and ends; start the sender again
  after it. The plain terminal lines and the full-screen dashboard name a new release once.
- `--no-update-check`, or `RACECAST_UPDATE_CHECK=0` in the environment, turns the check
  off. A copy from the source tree never checks.
- On Windows the update renames the running program to `racecast-sender-old.exe` and
  removes it at the next start.
- Preview builds, for testing: **Settings**, **Sender**, **Show preview builds (for
  testing)** lists the preview builds a maintainer started on GitHub that carry this
  device's sender file, each with **Install**. A pull request's preview is never offered. The choice stays on this device. A preview installs only while the sender has
  joined no event, from GitHub only and checked against its checksum like a release. A
  preview sender says so instead of **Up to date**, and the next release replaces it.

### Log

The **Log** tab lists the sender's last 200 messages with their time, newest at the
bottom. It holds more than the terminal: addresses, retries and the reason of an error.
When a chip turns amber or red, look here first. You can select the lines and send them
to the producer.

![The Log tab](images/sender-log.png)

### Only an iPhone

iOS pauses a-Shell as soon as Safari comes to the front, and the upload stops with it.
So on an iPhone the sender opens its dashboard in a-Shell's own browser
(`internalbrowser`): the same page as on every other device, while a-Shell stays in
front and keeps uploading. Keep a-Shell in front and the phone charging, as the invite
page says. Hold the phone the way you will use it before you start the sender: a-Shell
can move its browser partly off the screen when the phone turns, and a reload does not
bring it back.

To stop the sender, tap **Stop sender** under **Settings**, **Sender** in the dashboard; the
sender's start line says the same. Ctrl+C in a-Shell (the **^** button, then `c`) can give
the prompt back while the sender runs on. Then simply start the sender again: the new start
stops the old one. Never start a second copy beside a running one in some other way,
because a-Shell runs both in one app and its Python can crash; closing a-Shell in the app
switcher ends everything. The browser button in a-Shell's
toolbar shows the dashboard again. When iOS takes the sender's network socket while
a-Shell was in the background, the sender opens it again and says so.

If a-Shell's browser does not open, the sender says so once. Start it with `--tui`
instead: it then opens no browser and shows gear, speed, delta, fuel, tyres, lap times
and position full screen in the terminal. `--tui` works in every terminal that takes VT
sequences. Elsewhere the sender prints its plain lines.

![The full-screen terminal dashboard](images/sender-tui.png)

### Android

Run `termux-wake-lock` in Termux, then the command. The dashboard opens in the phone's
browser by itself. Keep the browser in front and Termux in the background, and turn the
phone sideways for Simple. After the race `termux-wake-unlock` releases the lock.

### Practice

To try it without a race, start the sender without `--url` and `--code`, for example
`python3 racecast-sender.py`. It then runs the dashboard alone, in practice mode, and
uploads nothing. The numbers come from your PlayStation as usual, so a practice session
in GT7 fills the page. To send to an event from there, paste the invite page's command under
**Settings**, **Event**.

Every start first stops a sender that already runs on this device, then starts with its own
command line. That holds in practice and in an event, also when the running sender sends
with another driver's code: on a shared device the last start wins. Saved settings such as
units and app addresses stay, because they live in the settings file.

- **Settings**, **Sender**, **Stop sender** in the dashboard stops the sender. Only the
  device that runs it shows the button.
- `--stop` stops the sender that runs on this device and starts none.
- `--replace` still works and changes nothing, since every start replaces.

The sender finds a running sender only on its dashboard port, so one started with
`--no-dashboard` or another `--dashboard-port` is not stopped. A start with `--check` or
`--no-dashboard` stops no running sender either. When a port is taken by
another app, the sender says so.

The dashboard reads the packets on your device only. Nothing of it goes to the relay,
and it does not slow the upload: the sender decrypts every second packet for the
page, 30 updates a second, and decrypts fewer packets while uploads wait. The page gets
them as one stream that reconnects every 30 seconds. The page serves at most 8 connections, 2 for each
address other than the device itself and 6 for all of them together, so the device's own browser always gets in, and ends a request that takes longer than 3
seconds; only the data stream runs longer.

### Advanced

A race needs none of these switches. Add them to the end of the command. A switch
counts for that run only and never changes the saved settings.

| Switch | What it does |
|---|---|
| `--check` | tests the heartbeat, the packets and the upload for 12 s or `--duration`, sends no telemetry and prints OK or FAIL. It lists every app target with its sent and failed packets. |
| `--console IP` | the PlayStation's address, wherever the sender does not find it |
| `--tui` | the dashboard full screen in this terminal |
| `--forward HOST:PORT` | passes every packet to another app, like **Send to another app**. Repeat it once per app. |
| `--listen PORT` | sends no heartbeat and reads what another app forwards to PORT. Apps from **Send to another app** are skipped while it runs. |
| `--bind ADDRESS` | the local address to receive on |
| `--dashboard-lan` | the dashboard for phones and tablets, like the switch |
| `--dashboard-port PORT` | the dashboard's port, 33780 by default |
| `--no-dashboard` | serves no dashboard page |
| `--no-browser` | does not open the browser at start |
| `--units metric` or `imperial` | km/h and °C, or mph and °F |
| `--speed-unit kmh` or `mph`, `--temp-unit c` or `f` | one of the two, over `--units` |
| `--duration SECONDS` | stops after that many seconds |
| `--verbose` | prints every Log line in the terminal too, with addresses, counts and errors |

The sender keeps its settings in `racecast-sender-settings.json`: under `%APPDATA%\racecast`
on Windows, `~/Library/Application Support/racecast` on macOS and `~/.config/racecast`
elsewhere. It holds your code while you joined an event, so on macOS and Linux only your user can read
it. A file it cannot read is skipped with a line in the terminal, and the sender
starts with its defaults.

## While it runs

The terminal shows a few plain lines: the dashboard address, `PlayStation found,
telemetry arrives`, `Waiting for Race Control to approve you`, `Approved by Race
Control`, `Sending your telemetry to the broadcast`, and problems in plain words such as
`PlayStation lost: no telemetry for 10 s (menu, replay or network?)` or `Upload problem:`
with the reason. It catches up after a short outage. Leave the window open, because
closing it stops the sender. Stop it with Ctrl+C. In a-Shell tap **ctrl** in the bar above the
keyboard, then `c`, or close the app.

The relay accepts one sender per entry in a single-lobby race and two per team in an
endurance race (the driver on track and the one waiting for the next stint). If the
sender says someone else sends for your entry, ask the producer. While the console is
quiet the sender keeps its place with a short message every five seconds.

## For Race Control and the director

Approving drivers, the race order, the starting grid, live timing, red flag and rejoin, the
recording and the race review are on [Race timing](Race-Timing).
