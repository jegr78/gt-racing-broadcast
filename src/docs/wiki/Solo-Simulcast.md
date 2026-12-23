# Solo simulcast (YouTube and Twitch)

A **solo** profile can stream the same program to its own YouTube channel and its own
Twitch channel at once. Endurance profiles do not have this: they stream to one platform.

## When it is on

The **Channel** tab decides it. With one platform row, OBS streams to that platform
directly, as always. With a `youtube` row **and** a `twitch` row in a solo profile's
Channel tab, racecast streams to both. YouTube is the primary platform, Twitch the
secondary one.

## Sheet setup

1. **Channel tab:** one row per platform.

   ```
   Platform | Channel
   youtube  | @your-channel
   twitch   | https://www.twitch.tv/your-channel
   ```

2. **Producer tab:** the `Stream Key` column holds the YouTube reference, a new
   **`Twitch Stream Key`** column holds the Twitch reference. Both are reference labels,
   never real keys.

   ```
   Part | Producer | MagicDNS               | Stream Key | Twitch Stream Key
   1    | Me       | my-pc.tailnet-demo.ts.net | yt-main | tw-main
   ```

3. **Script Properties:** one property per reference (`yt-main`, `tw-main`) with the real
   key as its value, as described in
   [Sheet-Webhook, Stream keys](Sheet-Webhook#stream-keys-per-producer-part).

With two platforms but no `Twitch Stream Key` reference, Start Part and **Set target**
refuse with an error instead of streaming to YouTube alone.

## How it works

OBS streams to a listener on this machine (`rtmp://127.0.0.1:53005/live`). The
**simulcast service**, a separate racecast process, copies that stream unchanged to
YouTube and Twitch, one sender per platform. When one platform drops the connection,
its sender restarts on its own (1 s, then up to every 30 s) and the other platform keeps
receiving. A platform that stops taking data for 10 s without dropping the connection
gets a new connection the same way.

- `racecast relay start` and `event start` start the service when the Channel tab names
  both platforms. `event stop` stops it, but never while OBS still streams through it:
  end the Part first. A relay restart does not stop it. `racecast simulcast stop`
  refuses while OBS streams unless you add `--force`.
- **Start Part** in the Director Panel fetches both keys from the Sheet on every click,
  hands them to the service and points OBS at the listener. It then waits up to 20 s for
  YouTube to accept the stream. If YouTube does not, the click reports an error naming
  YouTube; OBS stays live, and stopping it is the Director's call. Twitch's state is
  shown next to it and never fails the click.
- **Set target** in the Control Center and `racecast obs stream-target <part>` do the
  same without starting the stream.

The keys reach the service over a local control port guarded by a random token, and the
service keeps them only in memory. In logs, status pages, the Control Center and Discord
they appear as `***`. They are part of the command line of the two sender processes, the
same way OBS keeps its own key in plain text in its profile.

## The Twitch title follows YouTube

Switch it on with **Twitch title follows the YouTube title** in the Control Center's
Profile view, `racecast simulcast title on` or `TWITCH_TITLE_SYNC=1` in the profile. It is
off by default, and then racecast never changes the Twitch title.

- **Start Part** reads the title from the YouTube channel's public streams and sets it on
  Twitch before OBS sends. A live stream counts first, then the next planned one.
- During the stream, a title changed on YouTube reaches Twitch within about a minute.
- A title typed on Twitch is overwritten at the next Start Part or YouTube change. The
  Twitch category stays as it is.
- Without a title, or when Twitch refuses, the stream starts anyway. The Director Panel's
  log names the reason, and racecast tries again while the stream runs.

Two things to know:

- Unlisted and private YouTube streams are not in the public list. racecast cannot read
  their title.
- An old planned stream that never went live counts as the next planned one. Delete it in
  YouTube Studio. If it was used at the start, the live stream's title replaces it within
  about a minute.

It needs the [Twitch connection](HUD-Overlays#twitch-output-metrics) with the channel of
the Channel tab, approved by that channel's own account. A connection approved before the
switch was on only reads: open **Twitch connection** once more, choose **Start Twitch
authorization**, approve, then **Activate verified channel**. racecast then also asks for
`channel:manage:broadcast`. The audience widgets keep running until then.

## What you see

- **Director Panel:** next to the Part status, a `YT` and a `TW` chip: green when live,
  grey while connecting, red while retrying or when the service is down.
- **Control Center Home:** a **Simulcast** row under the Producer schedule while the
  service runs, with **Refresh** and **Stop**. `racecast simulcast status` prints the same.
- **Health Monitor:** YouTube not live for 15 s while OBS streams is red. Twitch not live
  for 15 s is yellow, and YouTube stays on air. Starting the stream in OBS itself instead
  of with Start Part after a restart leaves the service without keys: the Health Monitor
  then names "no stream key".

## Quality

Both platforms get the same bytes, so the OBS output must fit Twitch: H.264, a keyframe
every 2 s, constant bitrate (CBR), 6000 kbps video and at most 160 kbps AAC audio, as
Twitch's [broadcasting guidelines](https://help.twitch.tv/s/article/broadcasting-guidelines)
recommend for 1080p60. For the simulcast, racecast selects OBS's own Twitch preset with the
local listener as its server. In the Simple output mode OBS then sets the 2 s keyframe
interval by itself. In the Advanced output mode, check the interval yourself. OBS shows
**Twitch** as its service while the simulcast is set up; YouTube still gets the same
stream. The Health Monitor shows a yellow line when the
stream runs above 6500 kbps. Twitch's
[simulcasting guidelines](https://help.twitch.tv/s/article/simulcasting-guidelines) ask
that the Twitch picture is not worse than elsewhere; the identical stream meets that.

The broadcast chat already merges both platforms. On air it shows both chats, and the
chat compose window opens the YouTube chat first.
