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
  Control [confirmed](#confirming-who-advances) as advancing from those segments. Until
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
  temperature, fuel with the laps left (the fuel per lap averages every lap driven from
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

### Approving drivers

This part is for Race Control and the director. Every registration lands as a request
under **Driver requests**, in the Race Control desk's **Drivers** area and on the
Director Panel's **Race** area **Drivers** tab alike. A request shows only what the driver typed and
when: name, entry and stint. It shows no telemetry, so match it by eye against the car
in the GT7 lobby.

- **Approve** takes the request with the name, entry and stint in its fields, so fix a
  typo or a wrong team there first. A corrected request shows what was registered.
- The Race Control desk's **Live** column shows how many requests wait, with **Open
  Drivers** to get there. Approving happens in **Drivers** only.
- **Reject** takes two presses and revokes the code for good. The sender is refused at
  once, also while it is sending.
- A **duplicate** pill marks requests with the same name, entry and stint. Someone may
  have registered in another driver's name, or the driver registered twice. Approve only
  the one the driver confirms, for example by the registration time.
- **Approve all waiting** shows from two waiting requests and takes two presses. It
  approves the waiting requests on screen exactly as **Approve** on each would, oldest
  first, including your edits in their fields. A request that arrived after the list was
  shown stays waiting. It checks nothing that a single **Approve** does not, so look for
  duplicates first. A request stays waiting when **Approve** would refuse it: its entry
  or stint is no longer on the list, or its name breaks the name rule. The status line
  counts the approvals and names each request still waiting with the reason, and that
  request keeps your edits, so correct it and approve it on its own.
- **Reject all waiting** shows from two waiting requests and rejects every one of them,
  for example after the invite link leaked. Approved drivers keep their approval. If
  requests keep coming, renew the invite link: every code and request of the old one
  ends, and the drivers register again on the new link.
- Approved drivers sit under **Approved drivers**. **Correct** opens the same fields to
  change the name, team or stint later, and **Reject** revokes the code. **Move** in the
  Senders table changes the team the same way.
- **Disconnect** in the Senders table refuses the code until the driver registers again,
  also after a relay restart. The request stays under **Approved drivers** with a
  *disconnected* pill, and Readiness and the Senders table show it as *disconnected*.

Each device that registers keeps at most three waiting requests per entry and stint
and eight in all. A further registration from it drops its own oldest waiting request,
never someone else's, so a flood from one device cannot push out a real driver. A
sender whose request was dropped says so once and sends no more. Its dashboard stays open
with the reason until you stop the sender. Register again. A
device can register at most 30 times a minute; beyond that the invite page asks it to
try again in a minute. The relay holds at most 200 waiting requests. A new registration
beyond that drops the oldest waiting request of the device that holds the most, so a
newcomer always lands and a flood displaces only itself.

A rejection stops new data at once. It does not erase what the driver sent before, which
stays in the race and the recording. A rejected driver can no longer be moved or set as
the active car of a change.

Until a request is approved, nothing of that driver reaches the race, the recording,
the dashboard or the public timing. Readiness shows a waiting driver as *pending*, and
the Senders table lists it with a *pending* pill. Every decision is logged with the
person's name and the time in `driver-race-audit.jsonl`. The same applies to
single-lobby and endurance races.

For other client developers: the ingest is a versioned HTTP contract,
[`src/docs/design/driver-telemetry-ingest.md`](https://github.com/jegr78/gt-racing-broadcast/blob/main/src/docs/design/driver-telemetry-ingest.md).

## Race order and gaps

From the drivers' telemetry the relay computes the race order, the gap to the leader
and the interval to the car ahead. It needs the event's track layout (Control Center
Home, **Track layout**) with a downloaded racing line; without one it shows no distance
and says so. Changing the layout mid-event starts the race over.

- **Distance** counts GT7's lap counter plus the car's position along the racing line.
  GT7 shows lap 0 on the grid. With **Formation lap** on (Home, **Driver race**),
  distance starts when a car crosses the line the second time; off, at the first
  crossing. The crossing times form the starting gaps. Laps driven before the race in
  the same lobby are dropped when GT7 resets the lap counter, and nothing counts while
  the relay is in qualifying mode.
- **Race start** (Race area of both desks, two clicks) is pressed once the cars stand on
  the grid. It starts the race over like a race reset: what lobby laps counted goes,
  including the finish line each car learned, and so do corrections, rejoin marks,
  retirements, the fastest lap and open disconnects; the recording starts a new race.
  A car standing on a grid behind the line does not count until it passes it. It also
  arms the [race timer](Race-Timer), which then starts by itself on the first race lap,
  after the formation lap when the event has one. The desk shows **Armed** until that
  lap. Pressed again, it clears the lobby laps once more and arms again, and the desk
  says so. The button is locked, with the reason, while the race timer has started
  (**Reset** of the timer or the director's unlock releases it) and once the armed
  race counts (a new event, the director's one-time **Unlock Race start** or a race
  reset from the tailnet releases it, see [Race Timer](Race-Timer)). The relay saves
  the race lock with the race actions, so a relay restart keeps it. While the race
  already counts or has finished without a lock, the first click warns that the
  counted laps or the result go. When Race start does not touch the timer (no race
  timer on the relay, or the director's unlock kept it running) the desk says so.
- **Gap and interval** are the time the car ahead needed from the same point. A car a
  full lap or more down shows `+N L`. Senders post a moment apart, so the order and the
  intervals compare the cars where they were at the older of their last samples (up to
  one second back): a fresher sample never ranks a car ahead of one it trails. When a
  sender stops outright while its car is moving, the car keeps its distance to the
  running car just ahead, or just behind when it leads, and its last gap until it
  shows **No data** five seconds later. A car that stood still or in the box when its
  sender stopped keeps its last distance, so the field passes it.
- **Timing tower** (the on-air `drivers.html`): the gap column shows the gap to the leader. The desks show exact gaps for lapped cars too, as `+1 L · 1:02.5`, also for a car many laps down: the relay keeps the last ten minutes at full rate and everything older at one point per second, up to 24 hours. The public timing page and the cockpit are unchanged, and exact gaps never reach the public view.
- **Box** shows while a car stands off the racing line for a moment. **No data** shows
  while its sender has been quiet for five seconds. The entry keeps its last distance,
  so the running cars pass it and it sinks down the order; an **estimate** keeps it
  where Race Control places it (see below). Once Race
  Control confirms the silence as a disconnect, every screen shows **DC** instead (desks,
  tower, cockpit, public timing page, the recording and its frozen standings), until the
  car sends data again. A confirmed DC also leaves the track maps of the overlay, the
  cockpit and the desks, where its dot would otherwise stand on the line while the field
  passes; it comes back with the car's next data, at its rejoin. A car Race Control
  placed with an **estimate** shows **EST**
  instead of either (see below).
- **No sender**: every entry of the Configuration roster stands in the order from the
  start. One whose driver never ran a sender sits at the end with no gap, before the
  start at its place on the [starting grid](#starting-grid): **No sender**
  on the desks, **No data** on the tower, the cockpit and the public timing page. A
  sender that connects later takes the entry over. Race Control can place such a car
  with an estimate and give it a driver name (see below); without a name the screens
  show the team.
- **Driver name**: Race Control and the director can change the name every screen shows
  for any driver, also one with a sender, to fix a questionable name. Pick the entry and
  the driver (the one in the car is preselected; "(no sender)" for an entry without
  one), type the name and press **Set name**; **Clear name** removes it. The change
  belongs to that driver of that entry, so the next driver of the same car keeps their
  own name. The desk lists every active change. Names follow the sender rule.
- **Long names**: a screen that shows a full name shows it whole when it fits, else the
  first name as an initial (`A. Fitzgerald`), else cut with `…`; a one-word ID (a PSN
  Online ID) is cut directly. The timing tower shows the surname only, cut with `…`.
- **DNF**: Race Control or the director retire a car on the desk (**Retire (DNF)**, two
  clicks). It stops counting, drops below every running car and shows **DNF** on every
  screen, the recording and its CSV included; its dot leaves the track map. Several
  retired cars rank by the distance they covered. A retired car raises no disconnect
  event, ends its estimate and cannot be an estimate's reference; an estimate that
  followed it ends too, so Race Control attaches that car to another one. **Undo DNF** takes
  back a mis-press: the car counts on from its last distance. Under a red flag it
  stays frozen there and restarts with the field.
- **Pit stops** count every box stop the car drives out of. In an endurance race each
  driver change counts as one pit stop too: the team's car that leaves the next lobby's
  box and takes over adds one, whether a new driver takes over, the driver stays on or
  the team rejoins. A **change override** to a car on a fresh lap counter counts that
  change once. A box stop where the old car stood for the change is part of that pit
  stop. The box exit of a restart lobby after a red flag adds none. Each disconnect Race
  Control confirmed or recorded by hand adds one, on top of the driver change of the
  rejoin: the league reads a DC as damage the team repairs in the garage. Dismissing or
  withdrawing the DC takes the stop back, and a race reset drops it. The relay reads a stop
  from the way GT7 steps a car through the pit lane: the step in, the stand, the step on.
  The stop counts with that last step, a few seconds after the car left its box. Standing
  in a run-off area, a spin or a car GT7 puts back on the track is no stop, wherever the
  boxes of the track lie. For the first 500 m of a session and after a silence of its
  sender the relay cannot tell yet; a car standing more than 12 m off the racing line then
  reads as in its box. Correct a wrong count with the pit stop correction.
- **New session or not**: a lower lap counter is a new GT7 session, nothing else is. When
  GT7 only clears a car's best lap, the car's standings run on and the live column asks
  (`<team>: new GT7 session?`), with a **New session?** pill in the race table, until Race
  Control decides. **Same session** closes the question. **New session** treats it like a
  lower lap counter: in an endurance race the team holds its place until its rejoin, in a
  single lobby its race starts over. The question is logged as `session_doubt` by `race`,
  the answer as `session_new` or `session_same` with who gave it.
- **Finish after laps**: in a single lobby the leader finishes on completing the lap
  count on GT7's lap counter, lap 1 included, so a formation lap counts as in the
  lobby's own setting; every other car at its next crossing of the line. **Timed**: Race
  Control or the director triggers **Final lap** (which also shows `Final Lap` on the
  HUD), and the race ends at the leader's next crossing. An endurance final lobby ends on the road, see below. Each crossing is
  timed between the car's two samples around the line, and the flag goes to every car
  that crosses after the leader's crossing moment, in whatever order the data reaches
  the relay. A car that crossed just before the leader runs one more lap. The race timer never ends a race. **Finish** freezes the order at once.
  Once the leader has the flag, GT7 runs the lobby's race finish countdown (30 to 180 s)
  and then ends the session, so cars still on their last lap may never see the flag.
  From the leader's flag on, a car that goes quiet is no disconnect. No suspicion opens,
  and every screen keeps its last gap and lap instead of `No data`. A car already quiet
  before the flag stays a disconnect suspicion. When no car short of the flag has sent
  for 30 s, both desks remind you to press **Finish**. It freezes those cars where their
  data stopped, with their laps and their gap, and on the lead lap when they were on it.
  A race that ends by itself, when the last running car takes its flag, freezes them
  the same way. After the
  leader's flag the order is laps first, then who completed them first, so a lapped
  car that takes the flag stays behind a car on the lead lap that is still running.
  Cars still running on the same lap keep following the road until each finishes,
  compared at one moment as while racing.
  No car shows more laps than the leader had when the flag fell, and a finished car's
  gap is the time it completed that many laps after the car ahead. A finished car with
  fewer laps than the car it is compared with reads lapped (`+1 L`).

In an endurance race each team changes drivers on its own cars, whatever the broadcast
shows: NEXT only switches the commentary feeds. When the team's car stands in the box
and the next driver's car then leaves the box of the next lobby, on lap 1 or 2 of that
lobby, the team continues from where the old car stopped and counts from the box exit.
This works however late a team changes. A next car that left its box before the old car
stood takes nobody over: see [Driver change hiccups](#driver-change-hiccups). A driver who stays on for the next stint does the same with
one sender. Lap 1 of the new lobby before that never counts. Each team counts its own
lobby: its first stint runs in lobby 1, and every change moves it one lobby on. The
first team to change into a lobby begins that lobby for the lobby lap count. Gaps leave out the time the car ahead stood for its change. A lapped
car's own pit lane shows in its gap until it passes where the car ahead lost the same,
as at any pit stop. Until both cars have taken over, a car's laps down count from the
moment the car ahead stopped, so a lapped car driving on to its box while the leader
stands stays `+1 L`. A car that drives past its box, leaves it without a change or
waits under a red flag counts its laps down by distance again. Every stint lobby has
its lap count, the `Laps` cell of its row in the [Schedule tab](Sheet-Template#schedule-tab).
A team far behind may change early, when Race Control brings its swap forward so the old
lobby can close: its old car stops in the box or leaves the lobby, and its next driver
leaves the box of the next lobby as at any change. The team counts on from where its old
car stopped, so the laps it did not drive read as laps down (`+2 L`). The tool needs no
mark for this.
Race Control sees and changes them on the desk under **Race → Stint laps**: the relay
uses a change at once and writes the cell in the background, and the live column shows
the lobby the first team changed into as `Lobby lap 7 / 14`. The final lobby is the one
whose number equals the Schedule's stint row count. The race finishes by its count, on
GT7's counter, from the cars of the teams that changed into it; an empty last row falls
back to the event setting. A changed count applies at once. Each team's lobby survives
a relay restart and a red flag restart. Race start and a race reset put every team back
in lobby 1. In a single lobby the desk keeps its own lap count field.
The final lobby's flag follows the road, as in GT7: the first of its cars to complete
the count takes it, or after **Final lap** the leader on the road at its next crossing,
even when another car leads in race distance. A car behind that crosses onto the
leader's lap after the call does not take the flag. Every other car
finishes at its next crossing, a car a lap down on the road too, and the order after
the flag stays laps first, then who completed them first. After a restart that keeps
the gaps, who completed them first is who crossed the line first (see
[Red flag](#red-flag-rejoin-and-corrections)).

The header's lap (tower, desks, cockpit, public page) is the leader's running race lap:
the race laps really driven plus one, the formation lap excluded, across every stint, so
it is the desk's `Laps` of the leader plus one. A lap count shows in race laps too: in a
single lobby the count less the formation lap, in the final lobby the race laps the
leader will have completed when its lobby counter passes the count, which is where the
flag falls. A count of 20 with a formation lap therefore reads `/ 19`; the desk's lap
count, the class lap inputs and the Schedule `Laps` cells stay GT7 counts. The header never
reads a lap past the count, and once the leader has taken the flag it reads the leader's
race laps, also in a timed race. GT7's own lap of the lobby on
air (**Lobby lap**, the lobby's counter on the road) shows only to the crew: next to the
race lap on the Race Control and director desks and in the cockpit's Timing area. The
tower, the public timing page and the league timing host never carry it.

### Starting grid

While the race waits for its start, the tower, the public timing page, the desks and the
[live timing table](Director#live-timing-on-air) list the cars in starting grid order.

- **From qualifying.** While the relay runs in qualifying mode (in solo too, through
  the Director's mode switch) with a track layout picked, it saves each car's best lap per layout in
  `runtime/<profile>/qualifying-result.json`. Without a
  [segment plan](#qualifying-segments) each car keeps its best time across the
  segments; a schedule without stint labels names every segment the same, so they share
  one set of times. With a plan the result stores the plan and ranks by it, see
  [Qualifying knockouts](#qualifying-knockouts). Race Control's corrections count,
  and a deleted time leaves the result. Within one segment the saved time follows the
  tower's, so after a relay restart a slower re-run replaces a faster saved time. A
  relay restart mid-qualifying otherwise adds to the saved result. Without a picked layout nothing is saved and the qualifying note on
  the desks says so. The result outlives Stop event of the qualifying event and the
  race event's Start event. A fresh qualifying event and Stop event of a race event
  clear it.
- **The grid** takes the timed cars of the race's layout in qualifying order, and with a
  segment plan a finalist without a time in its place, then every other roster entry in
  roster order; with a plan each of those closes its own class. Without a qualifying result on that layout
  the grid is the roster order. A car retired before the start keeps its grid place.
- **On the desks.** The **Starting grid** box in the Race area of both desks lists the
  grid with each car's qualifying time and a pill for its source: `Qualifying` or `No
  qualifying`. The lobby host sets the grid in GT7, so the desks only show it. Under a
  red flag before the start the [restart order](#red-flag-rejoin-and-corrections)
  applies.
- **Once the race counts** the grid is over: the order follows the race and the box
  hides. A relay restart mid-race keeps it that way, until a race reset, Race start or
  a new event.
- **Qualifying times on the grid.** While the grid shows, the desks' box, the live
  timing table and the public timing page show each car's qualifying time; the tower
  shows the grid order without times. The public page then reads `Starting grid` and
  adds a `Quali` column; a [timing host](#hosted-live-timing-optional) deployed before
  this shows the column only after a redeploy. The live timing table's gap reads `Pole`
  for the first car on the grid with a time and counts the others from it. After a
  knockout each car's gap counts from the fastest time of its own stage and class: the
  Q1 knockouts count from the best of them, who shows no gap, and a car the plan did not
  place shows none either. Under a red flag the
  times hide like the gaps.

### Qualifying knockouts

With a [segment plan](#qualifying-segments) the qualifying result follows the plan's
stages. A segment without an advance rule is stage 1 of its class; a `top N of ...`
segment is one stage after the deepest segment it names.

- Segments of one stage, such as `Q1 A` and `Q1 B`, combine by lap time.
- A later stage orders only the teams that reached it. A team out in a later stage ranks
  ahead of every team out earlier, by its time in the stage where it went out. With Q1
  for 14 teams and a Super Pole for the top 7, the Super Pole orders places 1 to 7 and
  Q1 fixes 8 to 14. Q1, Q2 and Q3 knockouts work the same way.
- Who reached a stage: the teams Race Control [confirmed](#confirming-who-advances),
  else the top N times of the named segments combined. A lap of a team that did not reach
  a segment does not count; a team with times only there, such as one Race Control
  withdrew after it drove, follows the planned teams by its best time.
- A team that reached a segment and set no time there ranks last of that segment's
  teams. Several such teams keep their order from the stage before.
- Equal times: the time set first wins. This is the tool's default for leagues. The
  relay records when each time was set: the moment its lap was driven when that lap is
  the best, else when the relay first saw the time, also before a late layout pick. Two
  times with the same moment fall back to the entry name.
- Each class ranks within its own segments, so a class's advance rule names segments of
  that class. The grid lists the classes in the order of their first segment in the
  Qualifying tab. That order is the tool's choice; the league sets it by the row order.
- A shared Q1 without a `Class` can feed class finals: `SP GT3` with `Class` `GT3` and
  `top 2 of Q1` takes the top 2 GT3 cars of Q1, by each entry's roster class. The class
  final orders its cars ahead of the rest of that class, which keep their Q1 order. The
  classes follow the row order of their finals; cars of a class without a final follow
  by their Q1 time.
- The result keeps the plan it ranked with, so the grid after Stop event is the one the
  desks showed, even when the Sheet changes later. The grid's qualifying time is the
  time that placed each car, none for a finalist without a time. A result saved before
  the plan existed ranks by best lap as before.

### Confirming who advances

Between two segments of a plan, the **Qualifying** area of both desks shows a box for
each advance segment that follows the segment on air, such as **SP entrants** while Q1
runs or after it ended. It shows nothing in the race, without a segment plan and once
that segment is on air.

- The box lists the proposal: the top N times of the named segments combined, ranked
  like the [knockouts](#qualifying-knockouts), each team pre-checked. Without a saved
  time the list is empty and Race Control adds the teams by hand.
- Race Control unchecks a team or adds one of the segment's class with **Add a team**,
  for example after a penalty. A list that differs from the proposal shows **differs
  from proposal**.
- **Confirm SP entrants** stores the list. Only then can the confirmed teams sign up for
  the segment, and the Director Panel shows the segment as confirmed. The box then reads
  **Confirmed by** and the person, with **Change** and an armed **Undo** that withdraws
  the confirmation and closes sign-up again.
- Every confirmation and withdrawal is audited with the person's identity.
- The list is stored with the layout's qualifying result, so it survives a relay restart
  and ranks the result. Without a picked layout the relay keeps it in memory only and
  the box says so; once the layout is picked, the list moves to that layout's result
  if it has none of its own. A new qualifying event clears it.

The confirmation never moves the stream: the Director puts the segment on air with NEXT.

### Classes

A league that runs several car classes in one lobby names each entry's class in the
`Class` column of the [Configuration tab](Sheet-Template#configuration-tab), with an
optional `Class Color`. With at least two named classes every screen ranks the cars
within their class. With one class or none everything stays as described above. Entries
with an empty `Class` cell form a group at the end, labelled **Unclassed** everywhere
except on the tower.

- **Order**: the relay keeps one overall order, and it decides when each car takes the
  flag. Each car also gets its class position, the gap to its class leader and the
  interval to the class car ahead, from the same timing. A car lapped by a faster class
  is not lapped in its own. The class of the overall leader comes first, the others
  follow by the best position each holds.
- **Lap count per class**: the first class takes the lap count above. The first class is
  the first named class in the current overall order (an unclassed leader does not
  count), so the count can move to another class during the race. Every class has its own
  lap count in every stint lobby, the `Laps <Class>` cell of that stint's row in
  the [Schedule tab](Sheet-Template#schedule-tab). Race Control or the director see and
  change each stint's class count on the desk under **Race → Stint laps**, one column per
  class in alphabetical order (1 to 999, empty clears it): the relay uses a change at once and writes the cell
  in the background. A single lobby and a solo broadcast have no stint list: there the
  desk's **Class laps** row next to the lap count sets each class's count, kept with the
  event settings like the lap count and never written to the Sheet. A class count never
  finishes a car. In every lobby the desks and
  the cockpit show each class's **Lobby lap** (the highest GT7 counter of its cars on the
  road) next to its race lap, on the desks against the class's count of the field lobby's stint;
  the first class reads its lobby lap against its own count, else the stint's `Laps`. The tower and the
  public page never show a lobby lap. The class header's count in race laps shows only
  while the overall count shows, so never in a timed race, and in an endurance event
  only once the final lobby's cars are on the line, from the final lobby's class count.
  Like the overall count it is GT7's lobby count and shows converted to race laps for
  the class leader. Until a count shows, the header shows the class leader's lap only.
  Once the overall leader has taken the flag, the class header on the tower, the desks,
  the public page and the cockpit never reads a lap past the class count, the same rule
  as the overall lap.
- **Fastest lap**: the relay keeps one per class next to the overall one. On the desk's
  fastest lap form a class picked in the class selector narrows **Clear fastest lap**
  and **Set fastest lap** to that class's lap; the overall lap stays. A race reset
  clears them all.
- **Timing tower**: each class sits under a header with its name in the class colour and
  its leader's lap against the class lap count. The rows show class position, gap and
  interval. When all classes fit in the tower's rows, headers included, the tower shows them
  together and the fastest lap box cycles through the classes every 15 seconds. When
  they do not fit, the tower shows one class per page for one gap and one interval
  phase (30 seconds), and the box shows the fastest lap of that page's class. A class
  with more cars than the tower has rows below its header shows its first cars (19 in
  the default 20 rows).
- **Track map**: each dot keeps its entry colour inside a ring in the class colour. An
  estimate's dashed amber ring replaces it.
- **Public timing page, desks and cockpit** group the same way with a coloured header
  per class. The public page lists each class's fastest lap and adds a filter (all
  classes or one), kept per browser. A [timing host](#hosted-live-timing-optional)
  deployed before classes existed shows them only after a redeploy. The
  desks show the class position, with the overall position on hover. A car lapped
  within its class reads `+1 L · 1:02.5` on the desks, the exact time to its class
  leader, like the overall gap outside class mode. Its interval to the class car ahead
  keeps its time too, also a lap down. After the flag the class gaps follow the overall
  rule: a car that finished with fewer laps than its class leader reads lapped, even
  when the class count keeps the class header below its laps. An estimated car's class times come from the
  overall gaps, so its EST mark applies there as well. The public page and the cockpit
  show the laps only.
- **Recording**: samples carry each car's class and class position, and the frozen
  standings page groups by class with the class gaps, a car lapped in its class with
  the exact time and interval as on the desks. The CSV adds `class` and
  `class_pos` columns only when the recording holds samples from class mode.

### Dashboard

The relay keeps a viewer version of the race for the broadcast dashboard, the
Commentator Cockpit and the public live timing page: order, entry number and
colour, driver, the `Cup Team` from the [Configuration tab](Sheet-Template), gaps, status,
pit stops, race laps (in endurance also the laps of the current stint lobby), the last
completed lap time, fuel, each car's position for the track map, the leader's race lap
against the lap count in race laps (in endurance once the final lobby's car counts; never
past the count), the remaining time of the race timer and the fastest race lap. In an
endurance race the lap counts come from the stint lobbies, so the public page shows the
leader's lap without them. While the HUD shows the race timer, the tower's header line
shows the leader's race lap instead of the time, so the time is on air once.
It never carries connection ids, corrections or who made them.

- **Lap times** are timed by the relay between two crossings of the line and taken
  from GT7 only when both agree within a second (3 % on long laps). The formation lap,
  lap 1 of a follow-up lobby and any lap with a start, red flag, change or move in it
  do not count.
- **The fastest race lap** takes only a lap GT7 accepted: GT7 sends no validity flag,
  but it makes only a valid lap the car's best lap, so a lap counts when GT7's best lap
  takes its time within 6 seconds of the line. A red lap still shows as last lap, also
  when it is faster than the fastest lap. Tests saw GT7 mark lap 1 of a race red, and
  laps into the pit lane on Spa. A valid lap
  slower than the car's own GT7 best never counts, which only matters when that best was
  a lap the race left out, such as a lap with a red flag in it, a lap lost in a sender
  gap or a lap before a race reset in the same GT7 session; then correct it by hand.
  Voiding the fastest lap brings back the fastest of the other laps that counted.
  It is kept across stints and survives a relay restart on the same
  track layout; the next [new event](#new-event-or-continued-event) or a race reset clears it. A lap faster than the
  line allows at 120 m/s never counts. Race Control and the director can clear or set it
  (`POST /drivers/race/fastest`, with an optional `class` for one class's lap).
- **Delay**: each audience gets its own. The on-air dashboard, the stint it shows and the
  on-air live timing table follow the [feed offset](Director#status-strip-and-feed-health) of the
  commentator feed on air, so they match its picture. On a feed change the delay glides
  at most a quarter second per second toward the new offset, a gap above 7.5 seconds
  jumps. **Tower delay** (up to 120 seconds) is used while the feed on air has no offset:
  a local stint, a solo event or a feed that does not serve yet. The Dashboard area says
  which one the tower uses. The estimate leaves out the commentator's own capture and
  upload, so the director can sync it: pick a car under **Sync tower** and press it the
  moment that car crosses the line in the program picture. The relay knows when it saw
  that crossing, so the time since then is the feed's whole offset; the difference to the
  estimate is kept for the stint row on air and the tower follows the estimate plus it.
  It belongs to that row's stream link and is dropped when the row gets another one or a new event starts;
  **Clear sync** drops it by hand. Race Control sees the sync but cannot press it. **Public delay** does the same for the public timing page, a
  timing host and the league widgets there; it defaults to 30 seconds so the page never
  shows a pass before the stream does. While the league's own broadcast from the Channel
  tab is live, the relay reads its playlist every 30 seconds and the Dashboard area names
  its latency under the delays: the public delay should be at least the tower's delay
  plus that latency plus 5 seconds of buffer, and the line turns amber when it is lower.
  It only advises; the public delay stays what you set. Race Control, the director and the Commentator
  Cockpit keep the live race. **Show dashboard**, **Hide dashboard** and the display
  switches act at once, never after a delay.
- **Qualifying**: in qualifying mode the dashboard ranks the running segment by GT7's
  best lap. Each row carries the best lap, the gap to P1, the interval to the car
  ahead (both from the best laps) and the last lap GT7 reported. A best or last lap set
  while the sender was live stays when the sender closes, loses its connection or
  starts a new GT7 session, until the relay restarts; a lap faster than the line allows
  is ignored. With [classes](#classes) each class ranks on its own: class position,
  gap and interval within the class. Qualifying has no race laps: the header names the
  segment and, with the race timer set, the remaining time. There is no fastest lap in
  qualifying: the best lap column holds each driver's best.
- **Qualifying without a sender**: Race Control and the director can time any roster
  entry by hand, whether its driver sends or not. **Add lap** enters one completed lap
  as GT7 would: it becomes the entry's last lap, and its best lap when faster, and the
  tower shows it purple, green or white like a sent lap. With a live sender GT7's laps
  keep counting next to it: the best lap is the faster of both, the last lap the newer
  one. **Set time** sets the best lap outright and **Delete time** removes it; GT7's
  later laps then no longer change the best lap, but a lap added afterwards does when it
  is faster or the time was deleted. **GT7 time** drops the correction and the added
  laps, so only GT7's laps count again. An entry without a sender gets its row with the
  first time entered for it. Its name is a **Driver name** override when one is set:
  first the one for the driver of its approved request, then the one for the entry
  without a sender (`(no sender)`). Without an override it shows the approved request's
  name.

### On air and in the cockpit

![Driver dashboard overlay with timing tower, fastest lap and track map](images/driver-dashboard.png)

- **OBS overlay** `http://127.0.0.1:8088/drivers`: the browser source **Driver
  Dashboard** in the Stint scene (Program in the solo collections); the Splitscreen scene
  shows no dashboard, and NEXT cuts back to the Stint scene with tower and map. It shows a timing
  tower of up to 20 entries (see **Tower rows** below), the lap against the lap count (or the race timer's
  remaining time), the fastest lap and a track map with each car as a numbered dot in
  its entry colour. A car that has finished leaves the map, although GT7 keeps it driving; this holds for
  every track map, on the Race Control desk and in the Commentator Cockpit too. An estimated
  car stays, as it does on the tower. Dots sit on the racing line; in a close pack a dot slides back
  along the line to stay readable, never past the car behind, and otherwise lies under
  the dot ahead. Without a racing line for the layout the map stays empty, and the
  overlay asks again every 10 seconds, so a line downloaded later appears without a
  reload. While the red flag is out, from **RED FLAG** until **Restart released**, the
  map hides and the tower stays. Once Race Control sorts the restart order by hand, the
  tower lists the held cars in that order. The value column switches every 15 seconds between
  the gap to the leader and the interval to the car ahead, and a white badge on the header's lap line,
  right above the value column, names the current one: `GAP TO LEADER` or `INTERVAL`. On class pages
  the gap is to the class leader. The badge is `#dd-phase` with `data-phase="gap"` or
  `"interval"`, so a league's overlay CSS can restyle each phase. When a car completes a
  lap, its row shows the new lap time for 5 seconds, purple if it is the fastest lap of the race, then returns to the
  gap; a lap that does not count shows nothing. The seconds are a league setting
  (Control Center Home, **Lap time**, or `racecast event race --last-lap-seconds N`,
  1 to 30) that the relay applies at once. A reloaded overlay does not replay the laps
  it already had; in qualifying a row that appears later shows its lap when it was just driven, as
  with Race Control's first lap for a car without a sender. A car in the box shows `Box`. Right of the tyre ring a bar
  and a percentage show each car's fuel (GT7 reports the tank in percent); both turn
  amber at 10 % or less, and a car without data shows none. A car that took the
  chequered flag shows a flag in place of ring and fuel, and its final gap.
- **Qualifying on the tower**: the best lap has a column of its own, empty until the
  entry's first lap, P1's in purple. P1's value cell reads `Pole` (with classes each
  class's P1). For the others the value column switches every 15 seconds between
  the gap to P1 and the interval to the car ahead, and the badge reads `GAP TO P1` or
  `INTERVAL` (`data-phase` `gap` or `interval` as in the race). A completed lap shows for
  the league's lap time seconds: purple when it is P1's best lap (in class mode its
  class's P1), green when it is the driver's own best, white otherwise; a lap faster
  than the line allows shows nothing. With classes the tower pages and groups as in
  the race. The fastest lap box, fuel and pit stops do not show in qualifying.
- **Brand logos**: between position and number each entry shows the logo of its
  Configuration tab brand, on a light plate. The logo is the HUD's PNG: the league's
  override in `runtime/<profile>/brands/<key>.png` first, then the bundled one. An entry
  without a brand, or whose brand has no PNG, shows an empty cell. The overlay builder's
  **Brand logos** switch on the Timing tower hides the column and the rows close up; it
  is on by default. The desks, the cockpit and the public timing page always show the
  logos (the public page lets each reader fold them away like any column).
- **Tower rows**: without a height of its own the tower grows down the page, one row
  per car, and the fastest lap box follows 16 px under its last row. On 1080p it holds
  up to 20 rows, so the fastest lap box keeps a 64 px bottom margin. The fastest lap box
  follows only while it sits under the tower; moved elsewhere in the overlay builder it
  stays put, and the tower may reach the bottom margin (21 rows). Set the Timing tower's
  height in the builder (Driver dashboard scene) and the tower holds the rows that height
  fits, never less than 5, and the fastest lap box stays where the layout puts it. A
  height up to 128 px, the builder's sample tower, counts as no height, so an untouched
  Save, or a layout saved by an older version, keeps the growing tower. A class header
  takes one row, so on a paged class tower the fastest lap box moves with each page. The
  page measures on every update; a new layout applies once **Apply in OBS** reloads it.
- **Live timing table**: beside the tower the director can put a full-screen table of
  the same delayed data on air, which the relay also shows by itself at the finish, see
  [Live timing on air](Director#live-timing-on-air). It shows every car with the best
  lap column, on the grid each car's qualifying time and gap to pole. At the end of
  qualifying the director's **QUALI RESULT** key turns it to the qualifying result pages.
- **On air only when switched on.** The page stays empty until the race settings say
  `visible`; a new install starts off air. The director puts it on air with **Show
  dashboard** in the panel's **Race** area (Dashboard tab); Race Control cannot, because it
  is a program change.
- **Tyre compound**: GT7 sends none, so Race Control and the director set it per entry
  in the desks' **Tyres** section: Racing Soft `RS` (red), Racing Medium `RM` (yellow),
  Racing Hard `RH` (white), Intermediate `I` (green) or Wet `W` (blue). It stays through
  driver changes and applies to the race and qualifying; the last change wins and the
  desks show who made it. **Show compound** and **Show fuel** switch those two columns
  on the on-air dashboard for every entry; name and number always show. The cockpit and
  the public timing page always show both, without fuel for a car that sends no live
  data (`EST`, `No data`, `DC`, `DNF`); both mark a finished car with a chequered
  flag next to its final gap, which stays when the car parks or its sender goes quiet.
- **Tyre sets**: the desks count each team's sets per compound, for
  example `RM 2 · RH 1`, in the **Sets** column of the race table and the Tyres section;
  the cockpit shows the counts as rings in the compound colours. The start set counts under the compound set for
  the start, each driver change in a new lobby counts one set of the compound set there,
  and a red flag restart counts one set for every car when Race Control leaves
  **New tyres** next to the restart mode, none for **Same tyres**; a restart
  straight into the next stint counts no extra set for the lobby change. A confirmed DC
  uses up the set on the car: its rejoin counts a new set like a driver change, under
  the compound set while the team was out, and a red flag in that stint follows the
  restart tyres setting. A pit stop
  counts only once a desk confirms it: setting the compound after the stop, or
  **Tyres changed**, counts one set, also for the same compound again (`RS` to `RS`);
  **No change** counts none. Until then the stop shows **Pit stop: tyres?** in its
  row and a `?` next to the count. The counts survive a relay restart, a race reset
  clears them, and they show in the race review and the post-event report, never on
  the public timing page, the league timing host or the league service.
- **Corrections** from both desks: clear or set the fastest lap, and in qualifying set
  or delete an entry's time or add a lap (**GT7 time** undoes both, see
  [Qualifying without a sender](#dashboard)). Corrections and
  added laps belong to their segment, are audited and survive a relay restart. A race
  reset clears the fastest lap; qualifying times, added laps and tyre compounds stay
  until the next [new event](#new-event-or-continued-event).
- **Style** it like the HUD: pick **Driver dashboard** in the overlay builder's scene
  selector ([HUD Overlays](HUD-Overlays#driver-dashboard-layout)).
- **Commentator Cockpit**: the **Timing** area, its default, shows the race live, like the
  desks, since the commentators spectate the lobby live; every column at once, logos
  included; in qualifying best lap, gap, interval and last lap, per class with classes.
- **Track map on the desks**: the Race Control desk shows the overlay's track map as the
  first card of the right column, above the crew chat, from its race table's live data
  without the delay. In the cockpit, **Map** in the crew chat's header lays it over the
  crew chat, from the same live data as its timing; it starts hidden. Both show the
  qualifying's cars with a live sender too, as the overlay does, and stay hidden until the layout's racing line
  is there.

### Public live timing

Viewers and team mates can follow the race in a browser without the stream. Each event
gets a public timing link, separate from the drivers' invite: `racecast event start`
creates it for a [new event](#new-event-or-continued-event) and `racecast event stop`
ends it. The Control Center's Home view shows it
under **Public timing** with **Copy** and **New link**, and both desks show it
next to the invite. From the command line, `racecast event timing` prints it and
`--new` replaces it; the old link then stops working.

The page needs no login and shows timing only: order, brand logo, number and colour,
driver and team, gaps, last lap, pit stops, the fastest lap, the remaining time, and compound and
fuel. The display switches hide those two on the broadcast only. In qualifying it shows best lap, gap to P1,
interval and last lap, grouped by class with the class filter as in the race; the best
lap column always shows and P1 reads `Pole`. Neither the page nor its activity list
shows a fastest lap in qualifying. While the director shows the
[qualifying result](Director#live-timing-on-air), a **Result** selector above the table
offers the same pages as the on-air table, with the public delay. It starts at the final
`Qualifying result`, and each page lists team, time and gap. A timing host deployed
before this needs a redeploy to show them. A [timing host](#hosted-live-timing-optional) deployed before
these columns existed shows them only after a redeploy. It has the
public delay (30 s by default, see **Delay** above). Readers can switch columns on and off, and an
activity list notes new fastest laps, red flags and the chequered flag.

The remaining time of the [race timer](Race-Timer) shows as a clock at the right of the
title, counting down while the timer runs and standing while it is paused.
Unlike the HUD clock it shows no preset duration before the start. It has the same delay as the table, so the clock is never
ahead of the order it stands next to. Without a race timer, after a reset, with the
clock hidden on air or once it has run out, the page shows no time. A
[timing host](#hosted-live-timing-optional) deployed before this keeps `0:00 left`
standing at the end until the next update; a redeploy blanks it like the relay's page.

With a [league service](Configuration) a league can also show its widgets above the
table, for example a team score or a championship table. The switch is
`LEAGUE_WIDGETS_TIMING=1` in the profile, or **Timing page** in the Control Center's
League service section; it is off by default. The page then shows every widget of the
loaded event, whatever the Director has on air, and each value appears with the same
delay as the timing, so the score never shows an overtake before the table does. A
[timing host](#hosted-live-timing-optional) deployed before this needs a redeploy to
show the widgets. The page shows the first 20 rows of a table, and a table longer than
its card scrolls inside it.

![The public live timing page with a league score and a championship table above it](images/public-timing-league.png)

![The public live timing page on a phone](images/public-timing.png)

All viewers together share an upload budget (`RACECAST_TIMING_BUDGET_KBPS` in the
machine `.env`, default 1000 kbit/s). With more viewers the page refreshes less often,
at least every 30 s, and shows how old its data is; nobody is turned away. At the
default budget that holds roughly 4000 viewers; beyond them the page stays at 30 s and
the upload grows again. Race
Control, the desks and the stream overlay never slow down for it. The brand logos are
not part of the refresh budget: each viewer loads each logo once and its browser keeps it
for a day. The relay holds the logo uploads to the same rate, so a crowd arriving at once
gets its logos over the following minutes while the timing itself stays current.

### Hosted live timing (optional)

A league can hand the public page to a Cloudflare Worker on the free Workers plan.
The relay then sends one update every 2 s over a single connection, and Cloudflare
serves every viewer, so the viewer count no longer costs upload. Without a timing host
everything stays as above.

Set it up once per league:

1. Create a Cloudflare account and set its workers.dev subdomain once: **Workers &
   Pages**, **Account details**, **Subdomain**.
2. Create an API token under **My Profile**, **API Tokens**, **Create Token**, **Start
   from scratch**, **Account policy**, with **Workers Scripts: Edit** and **Account
   Settings: Read**.
3. Put the account id and the token into the league profile as
   `TIMING_HOST_ACCOUNT_ID` and `TIMING_HOST_API_TOKEN` (Profile view or
   `profile.env`). Treat the token like a password; it travels with `profile export`.
4. Run `racecast timing-host deploy`, or **Deploy** under **Public timing host** in the
   Profile view. It fills in `TIMING_HOST_URL` and `TIMING_HOST_PUBLISH_KEY`. Deploy
   again after a racecast update; `racecast timing-host status` (**Check**) says when
   the code is out of date.

![Control Center. Profile view: the Public timing host section with Check and Deploy](images/cc-profile-timing-host.png)

With a host, both pages run side by side. The Home row and the desks show the link to
hand out (hosted by default) with the number of viewers on the host, and the other link
below it. `racecast event timing --serve funnel` (or **Serve Funnel** in the Home row)
switches to the Funnel link and moves the viewers on the hosted page there; it needs
Funnel switched on (`racecast funnel on`). `--serve hosted` moves the Funnel viewers to
the host. Switching back to `hosted` brings the moved viewers back. If the host itself
becomes unreachable, its viewers move to the Funnel page on their own after about 12 s,
as long as Funnel is on, and return a minute later once the host serves again. If the
relay restarts or its machine drops off, they stay on the hosted page and see "relay
reconnecting". A hosted page that cannot reach its link for a while says "timing link
unavailable" and stops trying after 30 minutes.

The free plan allows 100,000 requests a day per Cloudflare account (reset at 00:00
UTC). Each viewer costs two (the page and its live connection); the relay's updates cost
about 2,200 for a 24 h event. That leaves room for roughly 48,000 viewers a day. The
brand logos cost nothing extra: the relay sends them to the host once per connection, and
the host hands them to each viewer over the live connection, so the hosted page shows the
same logos as Funnel. A host deployed before brand logos existed shows none until
`racecast timing-host deploy` runs again (**Check** says it is out of date). The Home row and
the desks show an estimate of today's use. It includes earlier timing links of the same day,
but starts again at 0 after a relay restart, and it does not count other Workers on the same
account, so use one Cloudflare account per league. Above the limit Cloudflare stops serving
the hosted page. From about 90 % of the limit by that estimate the relay keeps Funnel viewers
on Funnel and moves the hosted viewers there (when Funnel is on); the Home row and the desks
then say "quota nearly used: viewers stay on Funnel". Only the next UTC day lifts it.

### Red flag, rejoin and corrections

- **Red flag** freezes every entry's distance. Every restart runs in a new GT7 session,
  a new lobby or the same room after the host ended the race. There each car continues
  from its anchor when it leaves the box; lap 1 there does not count. A box exit inside
  the session that was running at the flag is no restart. The
  league's rule (Control Center Home, **Red flag**, or `racecast event race
  --restart`) says how Race Control releases the cars: **Staggered release** (`keep`)
  or **Release together** (`neutralise`). The rule only tells the timing how the cars
  count on; Race Control gives each driver the GO. A second red flag before **Restart
  released** freezes the field again and keeps the restart mode Race Control picked.
- **A red flag is a lobby crash or Race Control's call.** In a lobby crash every driver
  drops at once, or in stages. Race Control may also raise it while every car keeps
  sending, for example after a mass crash. Then the race data holds from the press. Under
  the red flag:
  - The tower, the cockpit and the public timing page show the order only, with no
    gaps, lap times (the fastest lap too), fuel or tyres, and every track map hides. A
    classified car keeps its result, and the league service's live state gets the order
    only too. While the red flag is
    out, the desks keep each car's frozen gap. Restart released ends it.
  - The red flag is an event in the desk's list, dated by when the lobby went silent, or
    by the press while the cars keep sending. Every DC suspicion still open at the press
    reads "Part of the red flag": it makes no sound and does not count as open while a
    red flag is out, and Race Control can still confirm or dismiss it. A confirm after
    the press changes only its label. Only a DC that Race Control confirmed before the
    press stays a DC of its own. **Show standings** opens the frozen standings around
    that moment.
- **Restart grid.** From RED FLAG the desk's restart panel lists every held car in the
  restart order: place, entry, laps, race distance and, under Staggered release, its
  delay after the leader. A car whose DC Race Control confirmed before the press carries
  a **DC** pill. It stands where its frozen race distance puts it, the running order the
  desk showed before the flag. The relay places no car by a rule: where a car with its
  own DC rejoins is the league's own rejoin calculation, and Race Control sorts the order
  by hand.
  - **Restart point.** The red flag event's **Show standings** has **Use for restart**
    until Restart released or the first box exit. Its confirm moves every held car back to the
    race distance and laps it had at the shown moment. A car already quiet then keeps its
    last state before it, and a car missing from that sample keeps its place at the RED
    FLAG with an **EST** pill. Without a pick the state at RED FLAG holds. Race Control
    may pick again until Restart released or the first box exit, and the panel says
    which point holds and who set it. A pick after that is refused. A moment before the lobby went on air, after the
    silence or the press, or with no recorded sample nearby is refused with the reason.
    Retirements, corrections and the fastest lap stay, and the recording keeps the real
    data. The delays count from the grid's leader at that moment, whichever car led the
    race in the sample.
  - **Swap.** Two car selects and **Swap** exchange any two held cars in the restart
    order, until Restart released or the first box exit. Under Staggered release each
    car keeps its own delay. Until the first swap the order follows the race distances,
    so a pick or a correction moves it; after it only Race Control moves it. A swap sent
    against an order another desk changed meanwhile is refused, and the desk shows the
    current order. Under the red flag the tower and the desks' race table list the held
    cars in that order. A car's interval is then the difference to the delay of the car
    listed ahead of it, also when that car has the longer delay.
  - **Restart stint.** A red flag near the end of a stint may restart in the next
    stint. The restart panel's select offers **Restart in stint N**, the stint of the
    crash and the default, and **Restart in stint N+1**. With N+1 the host's restart
    lobby seats the next stint's drivers: each running team's next driver takes over at
    its box exit from the restart anchor, the change counts one pit stop, and every
    running team races in lobby N+1 from there. A driver who stays on for stint N+1
    moves to lobby N+1 with no pit stop. A car still sending from lobby N restarts no
    team. A retired team stays where it is. The
    restart itself is the same: restart point, order, release mode and GO countdowns.
    The final lobby, the lobby lap count and **Lobby lap / N** follow the new lobby.
    Race Control may change the choice until the first car of the restart left its box.
    When the same restart runs again, the choice opens again if the restart stayed in
    stint N; after a restart into N+1 it stays. In the last stint and in a single-lobby race the
    panel offers no choice.
  - Every pick, every swap and every restart stint choice lands in the audit log with
    the person.
- **The crash question.** RED FLAG pressed after the first car of a restart left its box
  does not hold the race by itself. The Race Control desk and the Director Panel ask
  **New crash** or **Same restart again**, wherever the key was pressed, and the panel
  shows a banner until it is answered. On a phone the Race Control desk's **Live** tab
  carries a red dot until then. The Race Control desk's RED FLAG still raises the
  cover and the banner.
  - **New crash** freezes the field where it is now: a new red flag event, new frozen
    standings and no restart point yet.
  - **Same restart again** puts every car of the crash back on its grid place, the cars
    already out too, and the crash's red flag event counts the repeat, whether the flag
    was still out or Restart released had ended it.
    Race Control may pick and swap again until the next box exit. The restart again
    runs in a new GT7 session. Pit stops and the fastest lap of the
    aborted restart stay; Race Control corrects them by hand with the corrections.
  - The first answer applies, a later one is refused. A press before any box exit asks
    nothing. An unanswered question goes when the next stint lobby begins or the race
    finishes, whichever comes first.
- **End race under the red flag.** Race Control may decide that the race does not go
  on, for example after a crash late in the last stint. Under the red flag, until a car
  of the restart left its box, both desks offer **End race: frozen result** next to
  **Restart released**, armed like the other red flag keys. It applies to a single-lobby
  race too.
  - The standings shown under the flag are the result: the order, Race Control's hand
    order included, the laps, gaps and intervals. A retired car stays DNF, and a car
    with a confirmed DC is classified where the frozen standings put it.
  - The race reads finished: the hold ends and every classified car reads finished.
    The recording takes its last sample and stops, and the red flag event ends with the
    finish. The league result and the live timing table's race-end automatic see a
    finish like any other.
  - The result is provisional, like every result during the event: the league
    publishes the final one after it reviewed the incidents. Race Control may still
    retire or reinstate a car and correct a distance or pit stops. These follow the red
    flag rules: a new leader re-gaps every car from it, a distance correction re-gaps
    that car, and a hand order keeps its places. A reinstated car goes back to its
    place on the restart grid, even if it already left its restart box. Setting or
    clearing an estimate and a rejoin mark are refused. A driver name set afterwards
    shows in the result.
  - Both desks hide RED FLAG and say the race ended under the red flag. The Race
    Control desk's RED FLAG is refused before it raises the cover or the banner.
  - A relay restart brings back the finished race, never the red flag. It keeps each
    car's delay as it was saved. The relay no longer has the history a change re-gaps
    from, so after the restart a correction moves only the distance and a retirement
    of the leader does not shift the others' delays. A race reset or a new event
    starts over.
  - A later **Finish** changes nothing.
  - **Finish** under the red flag before the restart is the same end with the same
    result. After the leader's flag the held cars short of it show no gaps, so there
    both end the hold and classify them as **Finish** does without a red flag.
  - The Standby Cover and the HUD banner stay. The director lowers them as after any
    red flag.
  - The end lands in the audit log with the person.
- **After Restart released** the desks keep the grid's delays and Race Control's order
  until the last held car left its box or the first car sent completed its first lap
  after its box exit. Then the live gaps return.
- **Relay restart under the red flag.** The relay saves the crash: its grid, the restart
  point, the hand order, the restart stint, the delays, the cars already sent and the open
  red flag event. A relay restart loads it, and the quiet cars of the crash stay part of it without a DC
  suspicion. An open crash question is not saved: press RED FLAG again. The desk's claim
  on the cover and the banner is saved too, so after a relay restart **Restart released**
  still lowers the cover and clears the banner this desk raised. While the saved crash
  waits for the track's line, RED FLAG raises cover and banner but does not hold the race
  and says so; press it again once the line is back.
- **Restart lobby laps** (endurance): the stoppage costs time, so the host sizes the restart
  lobby to the stint's time left: the lobby's planned laps minus the laps driven and minus
  the laps the stoppage cost, the slower in-lap included. Race Control types that count, as
  the host set it in GT7, under **Stint laps** before **Restart released**. racecast takes
  any count from 1 to 999.
  - **Staggered release** (`keep`): Race Control releases each car from
    the restart lobby's box its frozen gap after the leader. Every car starts from
    the leader's frozen distance (an estimated leader's too), a car laps down that many whole laps behind it, so
    its lap count stays right. The gap after the restart is the release delay. A
    lapped car's exact time is its release delay plus the leader's last lap before
    the red flag, and its own way out of the box is compared with the leader's way out,
    never with a flying lap.
  - **Release together** (`neutralise`): order and laps stay, cars on the same lap start
    level.

  Gaps count racing time only: the stoppage from the red flag until the first car
  leaves the restart lobby's box never counts, also not in a lapped car's exact time
  (`+1 L · 1:02.5`) or an estimate. Race Control or the director can switch the rule
  for one restart. **Restart released** ends the mode. A car still in the
  lobby it raced in (a red flag pressed by mistake, or a suspension the lobby drove
  through) counts on from where it is; a car in a restart lobby still resumes when it
  leaves the box. In a single lobby a lap count is counted in race distance, so a
  restart from the box does not shift it, and each car finishes where its race laps
  end, not on the restart lobby's line. In an endurance final lobby the count stays on
  GT7's counter: after a staggered release a car can lead on the road but
  not in race distance (a correction, or a box further up the pit lane), and the
  flag still falls on the road. The classification follows the road there too: a car
  that left the restart lobby's box ranks by the moment it crossed the line, and its
  gap is that moment after the leader's. A correction made after the restart still
  counts: its whole laps as laps, the rest as the time the car needs for those metres
  at the line. A car that crosses
  on the leader's lap on the road keeps the leader's race laps, even when its box
  put its race lap line just past the lobby's. When a car on track did not restart
  from the restart lobby's box (a change override, a car still in the lobby it raced
  in), its race no longer matches the road, and the whole finish compares race
  distance again. The flag settles which rule applies; a car retired after the restart
  and undone keeps its restart.
- **Rejoin** (endurance): a team marked for rejoin starts its next stint from the
  leader's distance where its car of the old lobby stopped, however early the stint
  switch was pressed, so its later departure from the box becomes its deficit. A rejoin
  car that leaves the box while the leader is still on track starts from the leader's
  distance at that moment. A red flag restart uses up every open rejoin mark: the
  team starts from the restart grid with its deficit, and its next driver change gives
  no laps back.
- **GO countdowns.** A window over the Race Control desk and the Director Panel counts
  down, per car, the seconds until Race Control gives its driver the GO. It is display
  only: it moves no car, distance or gap. Both desks share it, act without a step-up,
  and every change lands in the audit log with the person.
  - Under **Staggered release** every held car gets a row from RED FLAG, prefilled with
    its delay after its class's first car in the restart order and editable per car
    (**Grid time** goes back to that delay). The box exit of the class's first car
    starts the class. The rows end with the hold, after Restart released. Release
    together runs no countdown.
  - For a **rejoin** Race Control enters the seconds for a car under **Rejoin time**,
    usually shortly before the driver change; the help beside it shows the car's last
    gap. The row starts when its class leader's car stands in its box and ends when a
    car of the team leaves a box in a fresh lobby. NEXT plays no part: it switches the
    commentary feeds only. A red flag during a stint is the restart case: the DC car
    gets a restart row, and Race Control types its rejoin time over the prefill.
  - **Manual GO** is the rejoin of a leader whose lead outlasts its DC: no car is its
    reference, so Race Control tells the next lobby's driver when to leave the box.
    Pick the car under **Rejoin time** and press **Manual GO**. The row reads Manual GO,
    never starts by itself and has no Start now; it ends at **GO given** or the team's
    box exit, and **Remove** takes it back. It also marks the team for rejoin, and the
    timing counts it from the lobby end: where the first other team's car stops for its
    change. When the team leaves its box before that car stops, the team counts from that
    car's distance at its box exit and moves onto the stop point once the car stands
    there. So a GO 30 s before that car stops keeps those 30 s, plus any shorter work in
    the box. RED FLAG ends an open Manual GO without settling it: the gap the desk shows
    at the red flag counts, and Race Control corrects it by hand.

    ![GO countdowns window: a leader's rejoin row reading Manual GO with no reference car, Remove and GO given, above the Rejoin time form with Set time and Manual GO](images/console-go-manual.png)
  - The class leader is the car standing in its box that no other car of its class
    was ahead of when it stopped. A car with its own rejoin row, a quiet car and a
    retired one do not count.
  - **Start now** starts one car or a whole class by hand. A row ends at its car's box
    exit (marked **Out early** when it left more than a second before zero) or when
    Race Control presses **GO given**. The window opens by itself for a new row and can
    be minimised; the last ten seconds turn amber and GO flashes at zero. **Sound**
    beeps in the last five seconds and at GO, per browser, off by default. A relay
    restart keeps every row; a race reset and a new event clear them.

  ![GO countdowns window: four held cars of a staggered restart with their grid delays, waiting for the first car's box exit, with Start all now and the Rejoin time form](images/console-go-countdowns.png)
- **Corrections** add or remove metres and pit stops per entry, always with a reason.
  A **change override** makes a team's other sender the active one at once, from the
  team's distance now. **Change now** also removes the team's held gap (see Estimate).
- **Estimate** keeps a car without data in the order: pick the quiet entry, **behind**
  or **ahead of**, the reference car and the seconds, then **Set estimate**. Behind is
  the default. While the car stays quiet, behind shows it where the reference car was
  that many seconds ago (right after the start, before the reference has driven that
  long, it waits at the reference's first known distance, just behind it on the grid),
  and its gap is the reference's gap plus the seconds. Ahead of places it in front by
  the distance the reference covered in the last that many seconds, at the reference's
  own recent pace (right after the start it adds what the reference covered so far),
  and the reference's gap is the car's gap plus the seconds. Use ahead of for a quiet
  leader, which has no car in front of it: as the leader every other car's gap is to
  it, so the reference reads the seconds and every other car its gap to the reference
  plus the seconds. Every screen marks the car **EST** (desks, tower, cockpit, public
  timing page, the recording and its CSV). On the track map its dot moves with the
  reference, moved back or forward by the gap, inside a dashed amber ring. The
  reference must send data. Set it
  again to change it, **Clear estimate** removes it, and the estimate ends by itself
  when the car sends data again; the car then continues from its real distance. An
  estimate set on a car quiet for less than five seconds waits for it to go quiet and
  ends once the car sends again within a second, logged as `estimate_end` with the
  reason `car_sending`, so a later dropout never brings back the old gap.
  For a car whose last data is at most a second old, **Set estimate** holds the gap
  instead, and the desk says which of the two it did (`Gap held as a correction` or
  `Estimated`): the relay puts
  the car that many seconds behind or ahead of the reference now, turns that into
  metres at that moment and adds them as a distance correction with the reason
  `3 s behind <car>`, marked as the team's held gap. The car's own data moves it on
  from there. The held gap is saved, survives a relay restart and reaches the league
  result like any correction; setting it again replaces it, and **Change now** for that
  team removes it, while every other correction stays. A hand correction against the
  held gap uses it up, never past zero, so a gap undone by hand is not removed twice.
  It is refused where an estimate
  is, so under a red flag and after the flag, and when the reference has not driven
  that long yet. With a lapped reference it counts in race distance like the estimate
  of a quiet car, laps included. An estimate holds still
  under a red flag (the estimated distance counts as its frozen distance) and after the car or
  its reference took the flag. An estimated car never takes the flag by itself and
  never holds it back: with an estimated car in the lead, the first real car past the
  count takes the flag, and the estimated car keeps its place in the classification.
  Estimates are not saved: a relay restart drops them.
- **A sender that stops while its car drives on** is no disconnect. The relay takes the
  sender back without a click on the desk. When the same sender sends again, the car
  counts on from its real distance. When the driver restarted the sender and registered
  anew, Race Control approves the new request as usual; the new code then takes the
  team over by itself once the old one has been quiet for more than 5 seconds and its
  car sends from where the team's car can be in the same lobby (on track, its lap
  counter and spot continuing the old car's). At its driver change in endurance the team's
  next driver takes over when leaving the next lobby's box like every other team: from
  the estimate when one is set, else from the team's last known distance, which Race
  Control corrects. Each takeover ends the estimate.

Corrections, rejoin marks, retirements and a red flag's crash survive a relay restart; a race reset and
the next [new event](#new-event-or-continued-event) drop them. Driver name changes
survive a race reset too and go with the next new event. The race reset itself (`POST /drivers/race/reset`) is a
call on the tailnet only: neither desk offers it, and the console refuses it for every
role. Every action is logged with who
and when in `runtime/<profile>/driver-race-audit.jsonl`. Race Control and the director
use them from the Race Control desk ([Console](Console)) and the Director Panel
([Director](Director#driver-telemetry)).

### Driver change hiccups

Drivers make mistakes at a change, and the league decides each case. The relay never
decides one by itself:

- **The old driver misses the box entry** and drives more laps in the old lobby: the
  team changes later, at the stop where its old car stands. Nothing to do on the desk,
  unless the league wants the result adjusted with a correction.
- **The next driver leaves the box before the old car stood**: the relay keeps the team
  on its old car and marks it. The live column shows a red box, one line per team
  (`<team>: <driver> left the box early`), and the race table an **Early box exit**
  pill, until Race Control decides. Meanwhile place the team with **Set estimate**: a
  held gap while the old car still sends, an estimate once it is quiet. Two answers,
  each with a second click: **Change now** counts the next car from the point picked
  next to it, the next car's box exit first, then the old car's box stop and now, each
  plus the metres that car drove since, up to the team's flag, with one pit stop for
  the change. A backdated change redraws the team's history from that point, so the
  gaps of the cars around it follow. **Keep old car** removes the mark and leaves the
  team on its old car, which then changes at a later stop as usual. Only the marked car
  counts from a box stop or exit; the plain Change now in Corrections counts from now.
- The box offers only the points that still work. The relay keeps each car's way for
  15 minutes, and a relay restart loses it: the mark itself is saved with the early
  car's and the old car's senders and survives the restart. The relay finds the early
  car again by its sender, or, when the driver registered anew, by its name while no
  other car of the team but the old one carries that name. While the mark is open only
  the old car counts: the relay knows it by its sender, or by the old driver's name
  when one car of the team carries it. When the old car's sender goes quiet and the old
  driver registers anew, the new sender takes over silently from the old car's spot as
  usual, and the mark stays open. Every other sender of the team waits, whatever its
  name, also one of the old driver's name that appears anywhere else. No car of a
  marked team changes the team by itself: no box exit, rejoin or old driver moving on
  to the next lobby counts a driver change until Race Control decides. An old driver
  who stays on into the next lobby holds the team where his car stood; **Keep old car**
  and **Change now** on his car then both count his change into the next lobby, with
  one pit stop, from there. Once Race Control keeps the old car, the early car never
  takes the team over silently when the old car's sender goes quiet, also after a relay
  restart. A real box exit of that car still counts as the driver change, and **Change
  now** on it does too. That holds while the field stays in the lobby in which Race
  Control decided: once the field moves on to its next lobby or the team changes, the
  early car can take over silently again. When the old car cannot be told apart, the team waits with the mark open
  until Race Control picks the sender with the plain **Change now** in Corrections.
  Picking any car but the old one is the driver change into the next lobby with one pit
  stop; picking the old car keeps it, like **Keep old car**. When the old and the early
  driver share a name and both registered anew, the relay cannot tell the two apart and
  either pick counts as the driver change. A mark saved by an older relay holds only the
  early driver's name: once that driver sends, the one other sender of the team counts
  as the old car. After a restart the box offers only **now**,
  or the old car's box stop once it stood after the restart; the box exit is never
  offered there. When only the early car
  sends after the restart, Change now counts it in the team's next lobby from its own
  lap counter, with one pit stop, like any car seen after a restart: correct its
  distance when it is off.
- A red flag or a retirement ends the mark: the restart places every team anew. A
  team marked for a rejoin and an early box exit rejoins only once the mark is decided.
- After the race ended under the red flag, Change now and Keep old car are refused like
  every action that moves cars, and so is a held gap like an estimate. A plain
  correction still applies there.

Each decision is logged with who made it: `change` with its anchor, `early_exit_dismiss`,
and the held gap as a `correct` line with `held_gap` true, its reference and seconds;
its removal by Change now is a `correct` line with `held_gap` false. The mark itself is
logged as `early_exit` by `race`.

### Race recording and disconnect events

The relay records the live race for Race Control to review after the fact.

- **Recording** runs in race mode only. It starts when the first car starts counting and
  stops at the finish, with the final classification as its last sample; a later race
  in the same event starts it again. The director and
  Race Control can start and stop it by hand; in qualifying the desk refuses a start. It
  stores one sample per second of the live, undelayed standings in one SQLite file per
  event, `runtime/<profile>/race-recording-<UTC stamp>.sqlite`, named by the pointer
  `race-recording.json`. A fresh `event start` with the relay stopped begins a new file.
  An `event start` on an already running relay continues the current recording, like the
  invite. A relay restart resumes the recording. The desk's **Download CSV** exports it
  with spreadsheet formulas neutralised, and **Browse recording** opens the frozen
  standings page at the end of the recording. A recording error never stops the race or the
  fastest-lap save; the desk warns when samples were dropped.
- **Disconnect events** open while the recording runs, when a car with a distance sends
  no data for five seconds. The event is dated by the car's last packet. There is none for
  the old car standing in its box for its team's driver change until the next car takes
  over (a car quiet at a regular pit stop or in a single lobby's box raises one), none under a red flag, none for a car
  still waiting for its red flag restart and none for a car that took the flag.
  States: **suspected**, **dropout** (data came back), **confirmed** and **dismissed**.
  A race reset ends every silence still open: its event stays in the list, marked
  **Before the race reset**, and marks no car of the new race, also not as DC. The
  recording itself continues.
  The director or Race Control confirms or dismisses an event on the desk; the decision
  is logged in `driver-race-audit.jsonl`. A desk can play a sound on a new suspicion
  (checkbox, per browser, off by default). The relay places no car after a disconnect:
  without a rejoin mark the team's next driver counts on from the team's last known
  distance, and Race Control corrects it or marks the rejoin.
- **A disconnect ends the stint for that car.** In GT7 a car that dropped out of a lobby
  cannot rejoin it, so a confirmed DC stays on every screen until the stint ends. Data
  that comes back in the same lobby means only the sender dropped: dismiss the event. In
  endurance, Race Control takes the car's last gap from **Show standings** for its rejoin
  in the next stint, the new lobby (see **Rejoin** above).
- **A DC recorded by hand** (#1444) covers what no suspicion catches: a car that runs on
  an estimate sends nothing, so it never raises one, and Race Control sees it leave the
  lobby. In **Corrections**, **Disconnect** takes the car and the time, now or 5 to 30
  seconds ago, and **Record DC** asks for a second click. The DC lands in the recording as
  a confirmed event with that time and the person's name. It takes over an open suspected
  or dismissed event of the car, which keeps the car's real last packet, and is refused for a car with a confirmed DC, a retired or
  finished car and after the [end under the red flag](#red-flag-rejoin-and-corrections).
  The row reads **DC**, the car leaves the track map and has no gap; the car behind it
  measures its interval to the car ahead. An estimated car's distance stops where the
  estimate showed it at that time, at the earliest where the estimate began or a red flag
  or restart point last put it; the estimate stays
  until the DC is withdrawn. Under a red flag the DC moves no car: its frozen distance and
  its restart row stay, and Race Control sorts the restart order by hand.
  A car that still sends keeps its own label until its data stops, and its DC ends when
  its data comes back after that. The rejoin mark and the GO countdown work as for any DC
  car. **Withdraw DC** in the event list undoes it like a dismiss: a suspicion it took
  over is open again, the estimate shows what it showed before the DC and follows its
  reference again. A DC whose car came back or whose race was reset stays, and so does one
  whose estimate follows a car that retired since. The league result lists
  it as a disconnect recorded by Race Control, without the name. The DC survives a relay
  restart, the frozen distance of an estimated car does not. After a restart the car reads
  DC without that distance, and Race Control has to enter it again. Set the estimate once
  more and place the car with the estimate's own seconds, then press Record DC with "now".
  An offset reaches no further back than the new estimate. On a car whose DC is already
  confirmed Record DC only stops the estimate, records no second event and says
  "Estimate stopped". Once the estimate is stopped, Record DC on that car is refused.
- **Show standings** opens the frozen standings page for a moment: 5, 10, 15, 20 or 30
  seconds before the event's last packet (default 10). Its slider covers the whole
  recording, and it follows a recording that still runs. It opens through the console,
  for the director and Race Control.
- **Lap times.** The recording also keeps every lap the relay timed with GT7's time:
  the car, the driver, the lap number, when the car crossed the line and whether GT7 took
  the lap as valid. A lap the relay
  could not time has no exact time and is missing from the recording. A recording made
  before this version has no lap times.

### Race review

The race review is one HTML file per race recording for Race Control, the league's
stewards, the director and the producer, days or weeks after the event. It opens in any
browser from the file itself, without racecast, a server or a network connection. Every
race of the event is in it, complete:

- the standings at any moment, with a slider over the whole event, as **Browse
  recording** shows them: state, red flag, positions, gaps, intervals, laps down, pit
  stops, tyre, tyre sets and corrections;
- the **Moments**: each race start, every pit stop with its count and tyre, each DC that
  Race Control did not dismiss or withdraw, each red flag, each Safety Car and VSC out and
  in, and each final lap, in time order, with a filter by kind and **Show** to put the
  standings at that moment. The same moments sit as marks under the slider, green for a
  start and a final lap, red for a DC and a red flag, amber for the Safety Car and the VSC,
  grey for a pit stop. While a Safety Car or VSC is out, a banner above the standings
  says so;
- the disconnects and red flags with their decisions, each with **Show standings**;
- the lap times per car and driver with the tyre and the pit stops. A lap GT7 kept out of
  its best lap while it was faster is marked invalid, and the best lap is the fastest one
  GT7 took as its best. A lap that touches a Safety Car or VSC phase carries an `SC` or
  `VSC` mark. A recording made before lap times were recorded shows no lap tables;
- every decision and correction of the event from `driver-race-audit.jsonl` with the
  person's name, with a filter.

Every result in it is provisional. The league publishes the final result in Discord after
its stewards reviewed the incidents, and the file is their material.

`racecast event stop` makes the review of the event's recording before it stops the relay,
like the post-event report, and skips it with `--no-report`. `racecast event review make
[RECORDING]` makes it for any stored recording, older ones too; the Control Center's
**Report** view lists the recordings with **Download** and **Make**. The file lands in
`runtime/<profile>/reviews/race-review-<UTC stamp>.html`. A 3 h race of 30 cars is about
2.4 MB. Nothing is sent or uploaded. The producer hands the file to the stewards, or sets a
**Race review folder** in the Control Center's Profile view, for example in the sync
folder of Google Drive for desktop, and every review is also copied there. `racecast event
review folder PATH` sets the same folder. It is a setting of this machine in
`runtime/<profile>/race-review.json`, so a profile export leaves it out and an import never
sets it. A missing or unwritable folder gives a warning, and the file under `runtime/`
stays. The file has no password, and the shared folder controls who reads it.

The review takes the audit lines of its own event, from the event's start, marked
`new_event` in the log, up to the next event's start. For an older recording, the review
shows only the audit lines from its own time span. After a takeover, each producer's
machine makes its own review file for its part of the event, so the stewards receive one
file per producer.

The box detection and the lap counter in the pit lane are not yet confirmed against a
recording of real pit stops. The relay keeps the race's count in the race recording once a
second, and a relay restart on the same track layout picks it up again; a race reset
or a new event drops it.
