# Sender dashboard (issue #1392)

Copy of the issue body as decided with the maintainer on 2026-11-28.

The driver telemetry sender shows the driver's own GT7 telemetry as a browser dashboard, so a driver needs no extra app (EzioDash, Sim Dashboard) next to our sender. Decisions from the design session with the maintainer:

**Where it runs**
- The sender decrypts the packets itself and serves the page locally. It is on by default and listens on `127.0.0.1` only.
- `--dashboard-lan` serves it on the LAN for a tablet at the rig. The URL then carries a random token, which the sender prints.
- `--no-dashboard` turns it off.
- The sender prints the URL at start. The invite page names it after registration in one sentence.
- It is for the driver only. Nothing goes through the relay or the Funnel.
- It also runs without an event and without upload, for practice (no `--code`). In an event it runs next to the upload.

**Data and load**
- Packet format `A` stays. There is no steering angle.
- The sender fully decrypts every second packet (30 Hz) and streams each update to the page
  as server-sent events (`/data/stream`, 30 s per connection); the page draws once per display
  frame and polls `/data` only without EventSource (#1611).
- The upload always wins: when the upload queue runs short, the dashboard backs off first.

**Values**
- Tyres FL/FR/RL/RR: a 30 s average on top and the current value below. A tap cycles both, average only and current only. The colour bands come from the HUD.
- Fuel in litres, use per lap, and range in laps and in time. The time is laps times the average lap.
- Speed, gear, and rpm with a shift bar that flashes at GT7's own shift point for the car.
- Throttle and brake as bars and as a 5 s trace.
- Lap clock, predicted lap, and delta to the best lap with a trend.
- Last, best, average and optimal lap.
- Position and lap X/Y.

**Rules**
- Optimal lap: the sum of the best 200 m mini-sectors of clean laps per GT7 session, capped at the fastest lap. It resets on a new session (track change, lap counter back).
- The average lap and the fuel use count clean laps only. Excluded:
  - laps with a pit stop or a refuel;
  - the out lap;
  - laps with a pause or a loading screen;
  - laps over 110 % of the best.

**Units and settings**
- km/h or mph and °C or °F, set separately and stored per browser.
- Widgets can be hidden per browser.

**Look**
- Modelled on EzioDash, the common iOS app, so drivers find their way at once. Dark, big numbers.
- Two views, switched by swipe or tab:
  - **Full**: rpm bar on top. Speed and position on the left. Gear and rpm between the throttle and brake bars. Tyres 2×2 on the right. Below them fuel and lap times with a delta bar, and at the bottom the trace.
  - **Simple**: big tyres, fuel in the middle, the average lap and the gear.
- Landscape for a tablet is the main layout. In portrait on a phone the blocks stack.

**Code**
- New shared modules:
  - `src/scripts/gt7_dash_engine.py`: the computation, taken out of `gt7_telemetry.TelemetryEngine`, stdlib only.
  - `src/ui/telemetry-widgets.js`: the widgets.
- The single-file sender carries copies of both and of `gt7_crypto`. A test pins each copy byte-identical to its source, as `STREAMLINK_TWITCH` is pinned.
- HUD and Race Engineer desk move to the shared modules in their own follow-up issues.

**Deliverables**
- Tests for the engine rules: clean laps, 110 %, optimal lap, fuel range.
- Tests for the local server: localhost by default, the LAN token, the off switch, and the upload priority.
- A visual check of both views in portrait and landscape.
- A wiki screenshot on Driver-Telemetry and a driver slide.

