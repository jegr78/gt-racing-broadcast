# Solo simulcast to YouTube and Twitch (design)

Status: approved 2026-12-21, built in #1636. Scope: `KIND=solo` profiles only.

## Intent

A solo broadcaster (commentary or driver POV) wants to stream the same program to
their own YouTube and Twitch channels at once. Today OBS streams to exactly one
platform: `_apply_stream_target` (`src/racecast.py`) takes the first platform of the
Channel tab (`stream_target.event_platform`) and one key reference from the Producer
tab, fetches the key through the `get_stream_key` webhook and hands it to
`obs_ws.set_stream_service`.

## Decisions by the maintainer

- The configuration comes from the Sheet, always. Platforms from the Channel tab,
  key references from the Producer tab, real keys from the Apps Script properties.
- One platform in the Sheet: OBS streams to it directly, exactly as today.
- Two platforms in the Sheet: YouTube is primary, Twitch is secondary.
- A stream key is never typed into a plugin configuration by hand. Approach B (an OBS
  multistream plugin) is rejected for that reason; see Approaches.
- Endurance is out of scope and keeps its behaviour unchanged.
- Start Part fetches both keys from the Sheet on every click (2026-12-21).
- Start Part succeeds once YouTube accepts the stream; Twitch is reported separately.
- YouTube down is an alarm, Twitch down is a warning while YouTube stays on air.
- The merged YouTube and Twitch chat stays on air in dual mode, as today.

## Goals

- A solo profile with a YouTube row and a Twitch row in the Channel tab goes live on
  both with the existing "Set target" and Go Live controls.
- A failure on one platform never stops the other.
- Each platform's state is visible to the Director and the health monitor.
- A key never appears in a log, a status response, the Control Center or a Discord post.

## Non-goals

- Endurance profiles, the producer handover and Parts with more than one producer.
- More than two platforms, or platforms other than YouTube and Twitch.
- Different encodings per platform. Both get the same bytes (see Quality).
- Changing the broadcast chat. It already reads every Channel row and merges them
  (`BroadcastChatSupervisor._desired`), and the merged chat stays on air in dual mode
  (maintainer decision: the usual practice of streamers who simulcast).

## Anti-goals

- Our code must not become a new way to cut a running single-platform stream. The
  single-platform path stays byte-for-byte today's path.
- No key on disk that we write, no key in argv of a process we could avoid it in.

## Approaches

**A. Loopback fan-out in racecast (chosen).** OBS streams to an RTMP listener on
`127.0.0.1`. A racecast daemon copies the stream (`-c copy`) to YouTube and Twitch, one
pusher process per platform with its own restart.

- For: keys come from the Sheet on every start; no plugin; ffmpeg is already a
  runtime dependency on all three OSes; per-platform restart and status are ours.
- Against: our daemon sits in the on-air path of a dual stream; OBS's own stream stats
  only measure the loopback hop; OBS's Twitch integration (auto ingest, Enhanced
  Broadcasting) is not used; the key sits in the pusher's argv (see Key handling).

**B. Aitum Multistream for the secondary target (rejected).** YouTube stays the OBS
main output, Twitch is a plugin output. Checked in the plugin source
([Aitum/obs-aitum-multistream](https://github.com/Aitum/obs-aitum-multistream), 1.1.0,
2026-12-14): its obs-websocket vendor `aitum-multistream` offers only `version`,
`get_outputs`, `start_output`, `stop_output` and the events `output_started` /
`output_stopped`. There is no request to set a server or key; keys live in plain text
in the plugin's `config.json`, read when the OBS profile loads. A shared-encoder output
started while the main stream is off opens a modal dialog in OBS. Rejected because the
key would have to be written into that file, which the maintainer does not accept.

**obs-multi-rtmp (rejected).** [sorayuki/obs-multi-rtmp](https://github.com/sorayuki/obs-multi-rtmp)
has no obs-websocket interface at all, stores targets in `obs-multi-rtmp.json` in the
OBS profile, and names every output `multi-output`, so the health monitor could not
tell the platforms apart.

**ffmpeg `tee` (rejected as the fan-out).** With `onfail=ignore` a failed slave is
dropped and never reconnected ([FFmpeg wiki](https://trac.ffmpeg.org/wiki/Creating%20multiple%20outputs)).
A reconnect needs one pusher process per platform.

## Design

### Sheet

- **Channel tab:** unchanged format. A solo profile is in dual mode when the tab holds
  both a `youtube` and a `twitch` row. Row order does not matter: YouTube is primary.
- **Producer tab:** the existing `Stream Key` column stays the reference for the
  single platform, or for YouTube in dual mode. A new optional column `Twitch Stream
  Key` holds the Twitch reference and is read only in dual mode. *(Builder proposal:
  the maintainer may prefer another header name.)*
- **Apps Script:** unchanged. Both references resolve through `get_stream_key`.
- A dual Channel tab with no Twitch reference is an error at "Set target", not a silent
  single-platform stream.

### Mode selection

A pure helper in `stream_target.py` returns the stream mode from the profile kind and
the Channel rows: `single(<platform>)` or `dual(youtube, twitch)`. Endurance always gets
`single(event_platform(rows))`, so its behaviour cannot change. `event_platform()`
itself stays as it is.

### Start Part in dual mode (the Director's normal path)

`POST /parts/start` in the relay calls `apply_stream_service_for_ref`, which fetches
the key, sets the OBS service and starts streaming in one click. It works for solo
today. In dual mode, on every click, it:

1. fetches both keys through `get_stream_key`,
2. makes sure the simulcast daemon runs (starts it detached when it does not) and hands
   it both keys over its loopback control channel,
3. sets OBS to its Twitch preset (`rtmp_common`, for the 2 s keyframe interval, #1644) with
   the daemon's loopback URL as the server, then sends `StartStream`,
4. waits at most 20 s for the YouTube pusher to report `live`. Not live in time: the
   click reports a failure naming YouTube, and the stream keeps running; stopping it is
   the Director's call. Twitch's state is reported next to it and never fails the click.

In single mode every click sets the direct OBS service as today, so OBS never keeps
pointing at a dead loopback port after a reboot or a mode change.

### Set target in dual mode

The existing verb `racecast obs stream-target <part>` and the Control Center "Set
target" button keep their names. In dual mode they:

1. fetch both keys through `get_stream_key`,
2. start or reconfigure the simulcast daemon and hand it both keys over its loopback control port,
3. set OBS to its Twitch preset with the daemon's loopback URL as the server through
   `SetStreamServiceSettings`. The existing guard stays: refused while OBS streams.

Going back to one platform in the Sheet and pressing "Set target" again restores the
direct OBS service and stops the daemon.

### Simulcast daemon

A new standalone script (working name `src/scripts/simulcast.py`), spawned and stopped
by `services.py` like the relay and streams daemons, with a PID file at `runtime/`
top level. It is a separate process so a relay restart (`relay start`, `event start`)
never cuts the broadcast. `relay start` and `event start` start it when the solo
Sheet has two platforms; Start Part starts it when it is missing; `event stop` stops
it. Keys reach it over a loopback control channel (or its stdin at spawn), never argv
or environment, and live only in its memory.

- **Listener:** one `ffmpeg -listen 1 -i rtmp://127.0.0.1:<port>/live/<random path>`
  that remuxes to MPEG-TS on stdout. Bound to `127.0.0.1` only: ffmpeg's listener does
  not check the stream key. When OBS disconnects, the daemon starts the next listener,
  as `tools/event-sim/fakes/rtmp_sink.py` does.
- **Fan-out:** the daemon reads the listener's stdout into a bounded ring and feeds each
  pusher's stdin. A slow or dead pusher never blocks the reader or the other pusher.
  The relay's `FeedRing` is the model; read the fan-out section of `src/relay/CLAUDE.md`
  first. A restarted pusher should start at a keyframe. *(Builder: decide whether to
  parse TS for a keyframe or accept a short artefact on reconnect.)*
- **Pushers:** one `ffmpeg -f mpegts -i pipe:0 -c copy -f flv <platform url>` per
  platform, restarted with backoff while OBS publishes. YouTube uses
  `rtmps://a.rtmps.youtube.com:443/live2` (the server `OBS_STREAM_SERVICES` already
  uses). The Twitch ingest URL is unverified: the builder confirms Twitch's current
  RTMPS ingest or the ingest API that OBS's `auto` uses.
- **Status:** a loopback-only status (file or HTTP) per platform: `idle`, `connecting`,
  `live`, `retrying` with the last error text after redaction, bytes sent. Never a key.
- **Stop:** when OBS stops streaming the listener ends, the pushers get EOF and end,
  and both platform streams end.

### Key handling

- Keys reach the daemon over its loopback control channel or its stdin at spawn,
  never argv or environment.
- The pusher needs the full URL in its argv. Checked on ffmpeg n9.1: the `-/option file`
  form does not load protocol options (`-/rtmp_playpath` is rejected), so the key
  cannot be moved out of the pusher's argv this way. Accepted residual exposure: the
  pusher's command line is readable by other processes on the producer machine, as the
  OBS profile's `service.json` already holds the key in plain text today. The builder
  may find a better way (for example an RTMP option that ffmpeg reads from a file).
- The daemon pipes every pusher's stderr and replaces the key with `***` before
  anything is logged or put in a status. A test proves no key survives in the log.
- Status, Control Center, Director Panel and Discord show platform names only.

### Health and Director

- OBS's `stream_active` still means "OBS is publishing", now to the loopback.
- The health monitor reads the daemon status. YouTube down is an alarm like a stopped
  stream today; Twitch down is a warning, YouTube stays on air and the daemon keeps
  reconnecting Twitch (maintainer decision).
- The Director Panel shows one state chip per platform next to the stream state.
- The broadcast chat compose target already takes the first live source; in dual mode
  it should prefer YouTube. *(Builder proposal.)*

### Quality

Both platforms get the same bytes. OBS's output settings must fit Twitch: H.264, a
2 s keyframe interval, around 6000 kbps (third-party figures, Twitch's own creator page
was not checked). Twitch's simulcast rules forbid a Twitch picture worse than on other
platforms ([Simulcasting Guidelines FAQ](https://help.twitch.tv/s/article/simulcasting-guidelines)),
which the identical stream satisfies. Preflight warns in dual mode when the OBS bitrate
or keyframe interval exceeds the Twitch limits it can read via obs-websocket.

### CLI and Control Center parity

- `racecast obs stream-target <part>`: handles dual mode, as above.
- New: `racecast simulcast status|stop` (working name). Each gets a Control Center
  action (`src/ui/ui_ops.py` plus a control in the Home view next to "Set target").
- Refresh `src/docs/wiki/images/cc-home.png` (or the view that shows the control) and
  `director-panel.png` in the same change.

### Docs

Sheet-Template and Sheet-Webhook (the new column), OBS-Setup (dual mode and the bitrate
limit), Health-Monitor (per-platform states), Director (the chips), Relay-Mode or a new
wiki page for the daemon.

### Tests

- Pure: mode selection (solo dual, solo single, endurance with two rows stays single),
  Producer parsing of the new column, key redaction.
- Daemon: a test with a loopback listener and two `rtmp_sink.py`-style fake platforms;
  kill one fake sink and assert the other keeps receiving bytes and the dead one
  reconnects when it comes back.
- The event simulation (`RACECAST_SIM_RTMP`) gets a dual solo case where both pushers
  target loopback sinks, so nothing leaves the machine.
- All ffmpeg-based tests must run on the Windows runner: no named pipes, no POSIX-only
  signals.

## Open questions for the team

None left. The maintainer answered start, failure, priority and chat on 2026-12-21.

## Decided while building (#1636)

- The listener needs no random path: ffmpeg's listener accepts any path, so loopback
  binding is the boundary. OBS gets `rtmp://127.0.0.1:53005/live` with key `obs`.
- Keys reach the daemon over the loopback control port (53006) with a random token from
  `runtime/simulcast.json` (mode 0600); stdin was not needed.
- `relay start` starts the daemon, so on Windows it is no child of the relay and a
  `taskkill /T` of the relay does not reach it. Start Part starts it only when missing;
  a daemon the relay started is its child on Windows.
- Twitch ingest: `rtmps://ingest.global-contribute.live-video.net/app/<key>`, the
  "Default" entry of `https://ingest.twitch.tv/ingests`.
- A restarted pusher starts at the live edge without waiting for a keyframe; the
  platform may show a short artefact on a reconnect.
- The bitrate warning is a Health Monitor yellow at a measured stream rate above
  6500 kbps instead of a preflight check: obs-websocket does not expose the advanced
  output encoder settings. The keyframe interval is documented, not checked.
- The health alarm counts from the first moment a platform left `live` in a session
  (`down_since`), so a retry cycle does not reset the 15 s grace.
- A pusher whose platform takes no bytes for 10 s while input arrives is killed and
  reconnects (`STALL_S`), and ffmpeg gets `-rw_timeout` 10 s, so a half-open connection
  never shows as live.
- OBS publishing to a daemon without keys (OBS started by hand after a restart) counts
  both platforms down from the moment OBS started publishing.
- `event stop` and `racecast simulcast stop` leave a daemon OBS still streams through
  (`--force` overrides; the Control Center's Stop asks first and passes it). An
  `event stop` after the relay died still stops an idle daemon.
- The daemon records its mode (simulation or live); `ensure_running` replaces a daemon
  of the other mode unless OBS streams through it.
- The event simulation's `simulcast` scenario plays the dual case against
  `tools/event-sim/fakes/ingest_sim.py`, which takes both publishers on one
  `RACECAST_SIM_RTMP` port. `tests/test_simulcast.py` runs the fan-out against two real
  loopback ffmpeg sinks.

## Left to the builder

Ports, ring size, restart backoff, the status transport, the daemon's name, whether to
reuse code from the relay's fan-out (the relay must stay importable as is), and the
keyframe question above.

## Sources

- obs-websocket `GetOutputList` / `GetOutputStatus` cover every OBS output
  ([source](https://github.com/obsproject/obs-websocket/blob/master/src/requesthandler/RequestHandler_Outputs.cpp)).
- Aitum Multistream and obs-multi-rtmp: repositories linked above, read at their
  current default branch on 2026-12-21.
- ffmpeg's RTMP listener has no key check: [Stream Sprout](https://github.com/wimpysworld/stream-sprout).
- Twitch: [Simulcasting Guidelines FAQ](https://help.twitch.tv/s/article/simulcasting-guidelines).
