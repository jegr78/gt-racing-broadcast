"""Stand up and tear down everything a scenario runs against.

The fakes run in this process (simulated Sheet, webhook sink, stream stub, OBS); the
relay and the Control Center run from a copy of `src/` and the demo profile in a
temporary app home, so the relay.mode stamp, the auto-provisioned console secret and
every runtime file stay out of the checkout. Each child runs under
`tools/e2e_child.py`, which stops its process tree when this process closes the pipe
or dies. Every port is a free loopback port; 8088, 8089 and 53001-53003 are never used."""
import base64
import collections
import http.client
import json
import os
import random
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import time
import zlib
from urllib.parse import urlsplit, urlunsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
FAKES = os.path.join(HERE, "fakes")
for _p in (FAKES, os.path.join(ROOT, "src", "scripts"), os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import console_auth  # noqa: E402
import drive  # noqa: E402
import obs_real  # noqa: E402
import obs_ws  # noqa: E402
import e2e_safety  # noqa: E402
import flag_graphic  # noqa: E402
import ingest_sim  # noqa: E402
import gt7_tracks  # noqa: E402
import league_service  # noqa: E402
import league_widgets  # noqa: E402
import obs_grab  # noqa: E402
import obs_publish  # noqa: E402
import obs_sim  # noqa: E402
import overlay_build  # noqa: E402
import ports  # noqa: E402
import probes  # noqa: E402
import record  # noqa: E402
import rtmp_sink  # noqa: E402
import simulcast  # noqa: E402
import simulation  # noqa: E402
import chapters  # noqa: E402
import chat_sim  # noqa: E402
import league_sim  # noqa: E402
import sheet_sim  # noqa: E402
import stream_stub  # noqa: E402
import timing_host_sim  # noqa: E402
import webhook_sink  # noqa: E402

PROFILE = "demo"
RESERVED_PORTS = frozenset({8088, 8089, 53001, 53002, 53003})
COLLECTION = os.path.join(ROOT, "src", "obs", "GT_Racing_Endurance.json")
CHILD = os.path.join(ROOT, "tools", "e2e_child.py")
RTMP_SINK = os.path.join(FAKES, "rtmp_sink.py")
TEARDOWN_MARGIN_S = 600           # start, teardown and the report around the steps
READY_TIMEOUT_S = 90
LOG_TAIL = 4000
PART_KEY_REF = "sim-part-{}"     # a Script Property name; its value is made up per run
TWITCH_KEY_REF = "sim-twitch-{}"
# The hyphen makes it no Twitch login, so the relay's chat reader opens no Twitch connection.
TWITCH_CHANNEL = "sim://twitch-broadcast"
# The RED FLAG banner, the SPLIT macro's text and the messages the director shows at the start and the finish.
RACE_CONTROL = ("GREEN", "Red Flag - Race Suspended", "Driver Swaps", "Formation Lap", "Final Lap", "Chequered Flag")
# The Flag column of the shipped Sheet template.
FLAGS = ("Green Flag", "Yellow Flag", "Safety Car", "Virtual Safety Car", "Full Course Yellow", "Red Flag",
         "Checkered Flag")
EVENT_FILES = {"invite": "driver-invite.json", "timing": "timing-link.json"}
REPORT_MESSAGE = "Post-event report"   # the title of the embed Stop event sends to Discord
MAX_TRACK_M = 30000             # above the longest real circuit (about 25 km)
KILL_SIGNAL = getattr(signal, "SIGKILL", signal.SIGTERM)     # SIGTERM is TerminateProcess on Windows


STACK_PORTS = (20000, 32768)    # below every OS ephemeral range, so no fake bound to port 0 takes one


def _any_port(kind=socket.SOCK_STREAM):
    while True:
        port = random.randrange(*STACK_PORTS)
        with socket.socket(socket.AF_INET, kind) as s:
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port


def lifetime(scn):
    """Seconds the services and the containment unit may live: the run plus a margin."""
    return e2e_safety.lifetime(int(scn.run_seconds) + TEARDOWN_MARGIN_S, long=True)


def port_map(feeds, control):
    """The live relay's ports -> this run's: the three feeds and the control port, so the
    collection's feed inputs and browser sources reach the simulated relay."""
    return {53001: feeds[0], 53002: feeds[1], 53003: feeds[2], 8088: control}


def port_env(feeds, control, ui):
    """The variables that keep every relay start of the app home, the Control Center's
    Restart included, on this run's ports."""
    return {"RACECAST_UI_PORT": str(ui), "RACECAST_SIM_RELAY_PORT": str(control),
            "RACECAST_SIM_FEED_PORTS": ",".join(str(p) for p in feeds)}


def stamp_relay(home, pid, profile=PROFILE):
    """Write the PID file, the profile and mode stamps and the start marker `relay start`
    would, so the Control Center in this app home sees the relay that `relay run` started."""
    runtime = os.path.join(home, "runtime")
    os.makedirs(runtime, exist_ok=True)
    marker = simulation.process_started(pid)
    stamps = [("relay.pid", str(pid)), ("relay.profile", profile), ("relay.mode", "simulation")]
    for name, text in stamps + ([("relay.started", marker)] if marker else []):
        with open(os.path.join(runtime, name), "w", encoding="utf-8") as fh:
            fh.write(text)


def run_collection(feeds, control, path=COLLECTION):
    """The demo collection with its feed inputs and relay pages on this run's ports."""
    with open(path, encoding="utf-8") as fh:
        return rewrite_feed_urls(json.load(fh), port_map(feeds, control))


def free_port(taken=(), pick=_any_port):
    while True:
        port = pick()
        if port not in RESERVED_PORTS and port not in taken:
            return port


def take_ports(count, taken, pick=_any_port):
    """`count` free ports that are not in `taken`, which they join."""
    out = []
    for _ in range(count):
        out.append(free_port(taken, pick))
        taken.add(out[-1])
    return out


def simulcast_ports_problem(ports=(simulcast.RTMP_PORT, simulcast.CONTROL_PORT)):
    """Why the simulcast service cannot run here, or "": its two ports are fixed in the product."""
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if os.name != "nt":
                s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)    # TIME_WAIT is no holder
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                return f"port {port} is taken: a simulcast service runs on this machine"
    return ""


def udp_port():
    """A free loopback UDP port, for the relay's GT7 telemetry listener."""
    return free_port(pick=lambda: _any_port(socket.SOCK_DGRAM))


def rewrite_feed_urls(collection, ports):
    """A copy of `collection` whose loopback http URLs on an old port (key of `ports`)
    point at the new one, so the simulated OBS reads the relay's free feed ports."""
    def fix(value):
        if isinstance(value, dict):
            return {k: fix(v) for k, v in value.items()}
        if isinstance(value, list):
            return [fix(v) for v in value]
        if not isinstance(value, str):
            return value
        try:
            u = urlsplit(value)
            port = u.port
        except ValueError:
            return value
        if u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and port in ports:
            return urlunsplit((u.scheme, f"{u.hostname}:{ports[port]}", u.path, u.query, u.fragment))
        return value
    return fix(collection)


def sheet_tabs(scn):
    """The Sheet tabs the scenario's event implies, then its own `[sheet.tabs]`."""
    comms = sorted(scn.commentators, key=lambda c: c.stint)
    stints = int(scn.event.get("stints") or max([c.stint for c in comms] or [1]))
    names = [c.name for c in comms]
    teams = event_roster(scn.event)
    laps = scn.event.get("stint_laps")
    # Every class has its own lap count per stint lobby; an empty cell reads the stint's Laps.
    slower = [f"Laps {n.strip()}" for n in (scn.event.get("classes") or [])]
    schedule = [["URL", "Streamer", "Stint", "Laps"] + slower]
    for n in range(1, stints + 1):
        c = next((c for c in comms if c.stint == n), None)
        url = f"sim://{c.channel}" if c and c.scheduled else ""
        schedule.append([url, c.name if c else "", f"Stint {n}", str(laps[n - 1]) if laps else ""]
                        + [""] * len(slower))
    # The relay writes a Schedule or Qualifying row only with a label of the Stints column.
    labels = [f"Stint {n}" for n in range(1, stints + 1)]
    quali = scn.tabs.get("Qualifying") or [[]]
    header = [h.strip().lower() for h in quali[0]]
    col = header.index("stint") if "stint" in header else None
    for row in quali[1:] if col is not None else ():
        label = row[col].strip() if len(row) > col else ""
        if label and label not in labels:
            labels.append(label)
    vocab_rows = max(len(labels), len(names), len(teams), len(RACE_CONTROL), len(FLAGS))
    classes = event_classes(scn.event, teams)
    looks = event_looks(scn.event, len(teams))
    config = [["Teams", "Stints", "Streamers", "Session", "Race Control", "Flag"] + (["Class"] if classes else [])
              + ["Brand", "BG Color", "Text Color"]]
    for i in range(vocab_rows):
        brand, bg = looks[i] if i < len(teams) else ("", "")
        config.append([teams[i] if i < len(teams) else "",
                       labels[i] if i < len(labels) else "", names[i] if i < len(names) else "",
                       "Race" if i == 0 else "", RACE_CONTROL[i] if i < len(RACE_CONTROL) else "",
                       FLAGS[i] if i < len(FLAGS) else ""] + ([classes[i] if i < len(teams) else ""] if classes else [])
                      + [brand, bg, drive.text_colour(bg) if bg else ""])
    first = comms[0].name if comms else ""
    podium = (teams + ["", "", ""])[:3]
    tabs = {
        "Schedule": schedule,
        "Qualifying": [["URL", "Streamer", "Stint"]],
        "Setup": [["Stint", "Streamer", "Session", "Race Control", "Flag", "Team 1", "Team 2", "Team 3"],
                  ["Stint 1", first, "Race", "", ""] + podium],
        "Overlay": overlay_rows(scn.event),
        "Configuration": config,
        "Crew": [["Name", "Commentator", "Director", "Producer", "Race Control", "Discord"],
                 ["Sim Director", "FALSE", "TRUE", "FALSE", "FALSE", ""],
                 ["Sim Race Control", "FALSE", "FALSE", "FALSE", "TRUE", ""]]
        + [[c.name, "TRUE", "FALSE", "FALSE", "FALSE", ""] for c in comms],
        "POV": [["URL", "Name"]],
    }
    parts = event_parts(scn.event)
    dual = bool(scn.event.get("simulcast"))
    if parts:
        tabs["Producer"] = [["Part", "Producer", "MagicDNS", "Stream Key"] + (["Twitch Stream Key"] if dual else [])] + \
            [[label, "Sim Producer", "sim-producer.invalid", PART_KEY_REF.format(label)]
             + ([TWITCH_KEY_REF.format(label)] if dual else []) for label in parts]
    # The event's platform for a Part, and the broadcast whose chat the chat stand-in serves.
    tabs["Channel"] = [["Platform", "Channel"], ["youtube", "sim://broadcast"]] + \
        ([["twitch", TWITCH_CHANNEL]] if dual else [])
    tabs.update(scn.tabs)
    return tabs


ROUND_TITLE = "Demo Series — Round 1"     # the Sheet template's (src/docs/sheet-template/Overlay.csv)


def overlay_rows(event):
    """The Overlay tab: the rows that mirror the Setup tab, and the round block's title and
    country (the picked layout's, which also names the flag)."""
    track = event.get("track")
    info = gt7_tracks.TrackDB.load(None).name(track) if isinstance(track, str) else None
    rows = [["", label, ""] for label in sheet_sim.OVERLAY_MIRROR]
    return rows + [["", "Round Top", ROUND_TITLE], ["", "Round Bottom", (info or {}).get("country", "")]]


def broadcast_channels(tabs):
    """The stub channels of the Channel tab: the broadcast whose chat the relay reads."""
    rows = tabs.get("Channel") or []
    return [stream_stub.channel_name(r[1][len("sim://"):]) for r in rows[1:]
            if len(r) > 1 and simulation.CHANNEL_RE.match(r[1].strip())]


def placeholder_png():
    """A 1x1 transparent PNG: Start event refuses a machine without any broadcast graphic."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(5))) + chunk(b"IEND", b""))


def event_roster(event):
    """The team labels of `[event] cars` or the entries of `[ctc]` (none without either)."""
    if event.get("entries"):
        return [e["entry"] for e in event["entries"]]
    cars = event.get("cars")
    try:
        return drive.roster(cars) if cars is not None else []
    except ValueError as exc:
        raise ValueError(f"event.{exc}") from None


def brand_logo(brand):
    """The bundled logo of a brand name, as the relay keys it."""
    return os.path.join(ROOT, "src", "assets", "brands", console_auth.streamer_key(brand) + ".png")


def event_looks(event, count):
    """(brand, tile colour) per car: an entry's own, else the simulated roster's."""
    entries = event.get("entries") or []
    return [(entries[i].get("brand", drive.TEAM_LOOKS[i][0]) if i < len(entries) else drive.TEAM_LOOKS[i][0],
             entries[i].get("color", drive.TEAM_LOOKS[i][1]) if i < len(entries) else drive.TEAM_LOOKS[i][1])
            for i in range(count)]


def event_classes(event, teams):
    """`[event] classes`: the car class of each team, the classes in turn. None without it."""
    names = event.get("classes")
    if names is None:
        return None
    if not isinstance(names, list) or not names or not all(isinstance(n, str) and n.strip() for n in names):
        raise ValueError(f"event.classes is a list of class names, not {names!r}")
    return [names[i % len(names)] for i in range(len(teams))]


def event_parts(event):
    """The Producer tab's Part labels of `[event] parts`: N race Parts, plus the qualifying
    Part "Q" with `qualifying_part`. None without them: the panel then shows no Part control."""
    parts = event.get("parts", 0)
    if type(parts) is not int or not 0 <= parts <= 9:
        raise ValueError(f"event.parts is a whole number 0-9, not {parts!r}")
    return [str(n) for n in range(1, parts + 1)] + (["Q"] if event.get("qualifying_part") else [])


def event_track(event):
    """(layout id, lap length in metres) of `[event] track`, or None."""
    length = event.get("track_length_m", drive.DEFAULT_TRACK_M)
    # The range test also refuses nan and inf.
    if not isinstance(length, (int, float)) or isinstance(length, bool) or not drive.MIN_LENGTH_M <= length <= MAX_TRACK_M:
        raise ValueError(f"event.track_length_m is a lap of {drive.MIN_LENGTH_M:.0f}-{MAX_TRACK_M} m, not {length!r}")
    track = event.get("track")
    if track is None:
        return None
    if not isinstance(track, str) or not re.fullmatch(r"[0-9a-f]{6}", track):
        raise ValueError(f"event.track is a GT7 layout id (six hex digits), not {track!r}")
    return track, float(length)


def event_start_line(event):
    """`[event] start_line_m`, GT7's start line in metres past the finish line (0 without the key);
    the drivers refuse one behind their pit entry."""
    try:
        return drive.start_line(event.get("start_line_m", 0), event.get("track_length_m", drive.DEFAULT_TRACK_M),
                                box="after")
    except ValueError as exc:
        raise ValueError(f"event.start_line_m: {exc}") from None


# Auto-arm pinned, so a maintainer's environment cannot switch the scenarios to manual arm.
STACK_ENV = {"RACECAST_UPDATE_CHECK": "0", "RACECAST_MANUAL_FEED_ARM": "0"}


def event_env(event):
    """The producer's machine settings of a scenario: STACK_ENV with `[event] manual_arm` and
    `auto_failover` on top."""
    return {**STACK_ENV, **({"RACECAST_MANUAL_FEED_ARM": "1"} if event.get("manual_arm") else {}),
            **({"RACECAST_AUTO_FAILOVER": "1"} if event.get("auto_failover") else {})}


def ctc_env(session):
    """The relay's league service settings for a CTC session, in place of the simulated service."""
    return {league_sim.FLAG_ENV: "1", league_sim.URL_ENV: session.url + league_sim.BASE,
            league_sim.KEY_ENV: session.key}


def child_env(base, extra):
    """`base` without any inherited RACECAST_* value, plus `extra`."""
    env = {k: v for k, v in base.items() if not k.startswith("RACECAST_")}
    env.update(extra)
    return env


PRODUCERS = ("Producer A", "Producer B")     # the names of a run with a second producer
SECOND_HOME = "app-b"
SECOND_LOG = "producer-b.log"
SECOND_CLI_S = 240                # `event takeover` waits up to 60 s for its relay and OBS


SECOND_TASKS = 768                # two relays pull four feeds at once, more than the default tasks hold


def unit_limits(scn):
    """The containment unit's limits a scenario needs beyond the defaults, or None."""
    if not scn.event.get("second_producer"):
        return None
    return e2e_safety.Limits(e2e_safety.MAX_MEMORY, SECOND_TASKS, e2e_safety.default_limits().cpu)


def second_env(env, feeds, control, ui, obs_env):
    """Producer B's environment: producer A's Sheet, sink, stream stub and console secret, its
    own ports, OBS and name."""
    return {**env, **obs_env, **port_env(feeds, control, ui), "RACECAST_PRODUCER_NAME": PRODUCERS[1]}


SRC = os.path.join(ROOT, "src")
PROFILE_DIR = os.path.join(ROOT, "profiles", PROFILE)
# `telemetry`: the relay reads GT7's UDP telemetry itself, as a solo POV relay does.
Profile = collections.namedtuple("Profile", "directory collection solo telemetry")
PROFILES = {
    PROFILE: Profile(PROFILE_DIR, COLLECTION, False, False),
    "solo-commentary": Profile(os.path.join(ROOT, "profiles", "solo-commentary"),
                               os.path.join(ROOT, "src", "obs", "GT_Racing_Solo_Commentary.json"), True, False),
    "solo-pov": Profile(os.path.join(ROOT, "profiles", "solo-pov"),
                        os.path.join(ROOT, "src", "obs", "GT_Racing_Solo_POV.json"), True, True),
}


def event_profile(event):
    """`[event] profile`: the committed profile the run's app home copies, demo by default."""
    name = event.get("profile", PROFILE)
    if name not in PROFILES:
        raise ValueError(f"event.profile is one of {', '.join(PROFILES)}, not {name!r}")
    return name
HOST_RUNTIME = os.path.join(ROOT, "runtime")     # its gt7/signatures.json is downloaded, never committed


def host_runtimes(root=ROOT):
    """The runtimes whose downloaded track lines a run may copy: this checkout's, then the main
    checkout's of the same repository, since a fresh worktree has none of its own."""
    own = os.path.join(root, "runtime")
    try:
        common = subprocess.run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return [own]
    main = os.path.join(os.path.dirname(common), "runtime")
    return [own] if os.path.realpath(main) == os.path.realpath(own) else [own, main]
SIM_HUD_SLOTS = {"chat": {"left": 1620, "top": 860, "width": 290, "height": 220}}   # off the timing tower


def line_problem(note, track, record):
    """Why a recording must not start: its drivers would drive the simulated lap, so the film
    would show the test oval instead of the named circuit; None otherwise."""
    if not record or not track:
        return None
    finding = drive.line_finding(note, *track)
    return f"{finding}; run `racecast gt7-data update` in the main checkout first" if finding else None


def make_home(home, src=SRC, profile=None, track=None, host=None, name=PROFILE, telemetry=True, flag_images=False,
              public_desk=False):
    """A throwaway app home: src/, profiles/<name>, an empty YouTube cookie jar, one
    placeholder graphic and, for `track` (id, length), that layout's line: the `host`
    runtime's downloaded one when it fits (`drive.write_track_data`), else a simulated lap."""
    shutil.copytree(src, os.path.join(home, "src"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(profile or PROFILES[name].directory, os.path.join(home, "profiles", name))
    lines = [] if telemetry else ["DRIVER_TELEMETRY=off\n"]   # the last line of a key counts
    if public_desk:
        lines.append("RACE_ENGINEER_PUBLIC=on\n")
    if name != PROFILE:
        lines.append("SIMULATION=1\n")   # the relay's simulation mode takes demo or a profile marked so
    if lines:
        with open(os.path.join(home, "profiles", name, "profile.env"), "a", encoding="utf-8") as fh:
            fh.write("\n" + "".join(lines))
    place_hud_slots(os.path.join(home, "profiles", name, "overlay"), os.path.join(src, "obs", "hud.html"))
    runtime = os.path.join(home, "runtime")
    os.makedirs(runtime, exist_ok=True)
    with open(os.path.join(runtime, "yt-cookies.txt"), "w", encoding="utf-8") as fh:
        fh.write("# Netscape HTTP Cookie File\n")
    graphics = os.path.join(runtime, name, "graphics")
    os.makedirs(graphics, exist_ok=True)
    with open(os.path.join(graphics, "sim-placeholder.png"), "wb") as fh:
        fh.write(placeholder_png())
    if flag_images:                          # the league's own flag images, as the Sheet Assets link them
        for source in flag_graphic.FLAG_GRAPHIC_SOURCES.values():
            with open(os.path.join(graphics, source + ".png"), "wb") as fh:
                fh.write(placeholder_png())
    if track:
        drive.write_track_data(runtime, *track, host=host)
    return os.path.join(home, "src", "racecast.py")


def place_hud_slots(overlay_dir, hud_page, slots=SIM_HUD_SLOTS):
    """Move the run's HUD `slots` in a copied profile's layout and recompile its hud.css,
    as the overlay builder would; a profile without a HUD layout stays as it is."""
    layout_path = os.path.join(overlay_dir, "layout-hud.json")
    if not (os.path.isfile(layout_path) and os.path.isfile(hud_page)):
        return
    with open(layout_path, encoding="utf-8") as fh:
        layout = json.load(fh)
    layout.setdefault("slots", {}).update(slots)
    with open(hud_page, encoding="utf-8") as fh:
        page_slots = overlay_build.extract_slots(fh.read())
    with open(layout_path, "w", encoding="utf-8") as fh:
        json.dump(layout, fh, indent=2)
    with open(os.path.join(overlay_dir, "hud.css"), "w", encoding="utf-8") as fh:
        fh.write(overlay_build.compile_overlay_css(layout, page_slots))


LEAGUE_WIDGET_BOX = ("left", "top", "width", "height")
HUD_CANVAS = (1920, 1080)


def event_league_widgets(event):
    """The `[event] league_widgets`: [{id, title, form, left, top, width, height}], each a
    league service widget placed in the HUD; ValueError on a malformed one."""
    widgets = event.get("league_widgets", [])
    if not isinstance(widgets, list):
        raise ValueError(f"event.league_widgets is a list of widgets, not {widgets!r}")
    ids = set()
    for w in widgets:
        if not (isinstance(w, dict) and set(w) == {"id", "title", "form", *LEAGUE_WIDGET_BOX}):
            raise ValueError(f"event.league_widgets: a widget has id, title, form and {', '.join(LEAGUE_WIDGET_BOX)}, "
                             f"not {w!r}")
        if not all(isinstance(w[k], str) for k in ("id", "title", "form")):
            raise ValueError(f"event.league_widgets: id, title and form are text, not {w!r}")
        try:
            league_widgets.markup(w)
        except ValueError:
            raise ValueError(f"event.league_widgets: {w['id']!r} needs a widget id and a form "
                             f"of the league service") from None
        box = [w[k] for k in LEAGUE_WIDGET_BOX]
        if not (w["title"].strip() and len(w["title"]) <= league_service.MAX_TITLE) or w["id"] in ids \
                or any(type(v) is not int or v < 0 for v in box) \
                or box[0] + box[2] > HUD_CANVAS[0] or box[1] + box[3] > HUD_CANVAS[1]:
            raise ValueError(f"event.league_widgets: {w['id']!r} needs a title of at most "
                             f"{league_service.MAX_TITLE} characters, a unique id and whole-pixel "
                             f"{', '.join(LEAGUE_WIDGET_BOX)} inside the {HUD_CANVAS[0]}x{HUD_CANVAS[1]} HUD")
        ids.add(w["id"])
    return widgets


def app_profile(home, name):
    """The run's copy of profile `name` in the app home: what racecast and OBS read."""
    return os.path.join(home, "profiles", name)


def add_overlay_css(profile_dir, page, path):
    """Append a scenario css file to a copied profile's overlay/<page>.css, so its rules follow
    the profile's own; for the HUD the league widget placement keeps them."""
    if not path:
        return
    with open(path, encoding="utf-8") as fh:
        extra = fh.read()
    with open(os.path.join(profile_dir, "overlay", f"{page}.css"), "a", encoding="utf-8") as fh:
        fh.write("\n" + extra)


def add_event_css(profile_dir, event):
    """Append each `<page>_css` file of the scenario's event (hud_css, drivers_css, checked by the
    loader) to the copied profile's overlay/<page>.css."""
    for key, path in event.items():
        if key.endswith("_css"):
            add_overlay_css(profile_dir, key[:-len("_css")], path)


def place_league_widgets(profile_dir, hud_page, widgets):
    """Store the league `widgets` in a copied profile and place each in its HUD as the overlay
    builder does: the slot in layout-hud.json (a hand-written hud.css moves into customCss)
    and hud.css compiled against the page with the widget slots, so /hud carries them from
    its first load."""
    if not widgets:
        return
    definitions = [{k: w[k] for k in ("id", "title", "form")} for w in widgets]
    league_widgets.remember(league_widgets.path_in(profile_dir), definitions)
    overlay_dir = os.path.join(profile_dir, "overlay")
    layout_path, css_path = os.path.join(overlay_dir, "layout-hud.json"), os.path.join(overlay_dir, "hud.css")
    if os.path.isfile(layout_path):
        with open(layout_path, encoding="utf-8") as fh:
            layout = json.load(fh)
    else:
        with open(css_path, encoding="utf-8") as fh:
            layout = overlay_build.migrate_layout("hud", fh.read())
    layout.setdefault("slots", {}).update(
        {league_widgets.slot_id(w["id"]): {k: w[k] for k in LEAGUE_WIDGET_BOX} for w in widgets})
    with open(hud_page, encoding="utf-8") as fh:
        page = league_widgets.enhance_html(fh.read(), definitions, layout["slots"])
    with open(layout_path, "w", encoding="utf-8") as fh:
        json.dump(layout, fh, indent=2)
    with open(css_path, "w", encoding="utf-8") as fh:
        fh.write(overlay_build.compile_overlay_css(layout, overlay_build.extract_slots(page)))


def profile_value(key, profile=PROFILE_DIR):
    """`key` of the demo profile's profile.env, "" when it has none."""
    try:
        with open(os.path.join(profile, "profile.env"), encoding="utf-8") as fh:
            for line in fh:
                name, sep, value = line.strip().partition("=")
                if sep and name.strip() == key:
                    return value.strip()
    except OSError:
        pass  # no profile file: no value
    return ""


def media_dir(home, profile=PROFILE):
    return os.path.join(home, "runtime", profile, "media")


def prepare_record(home, stub_dir, channels, render=record.render_pngs, make=record.make_clips, profile=PROFILE):
    """A record run's pictures: the card look's images for `channels` in the stub dir, the
    collection's graphics as demo stand-ins in the app home's graphics dir and the intro,
    trailer and outro clips in its media dir, every image rendered in one browser session."""
    titles = os.path.join(home, "runtime", "record-titles")
    league = profile_value("NAME", PROFILES[profile].directory) or profile
    images, jobs = record.clip_jobs(titles, league)
    with open(PROFILES[profile].collection, encoding="utf-8") as fh:
        labels = record.collection_graphics(json.load(fh))
    graphics = record.graphic_jobs(os.path.join(home, "runtime", profile, "graphics"), labels, league)
    try:
        render(record.card_jobs(stub_dir, channels) + graphics + jobs)
        return make(media_dir(home, profile), images)
    finally:
        shutil.rmtree(titles, ignore_errors=True)


class Child:
    """One supervised service. `stop()` closes the control pipe; the supervisor then
    stops the whole tree."""

    def __init__(self, name, argv, env, cwd, log_path, seconds):
        self.name, self.log_path = name, log_path
        self.expected_exit = False       # a scenario killed it on purpose
        self.log = open(log_path, "wb")  # noqa: SIM115  closed in stop()
        try:
            self.proc = subprocess.Popen([sys.executable, CHILD, str(seconds), "--long", "--", *argv],
                                         cwd=cwd, env=env, stdin=subprocess.PIPE,
                                         stdout=self.log, stderr=subprocess.STDOUT)
        except BaseException:
            self.log.close()
            raise

    def alive(self):
        return self.proc.poll() is None

    def stop(self):
        """Returns a problem text, or ""."""
        problem = ""
        try:
            if self.proc.stdin and not self.proc.stdin.closed:
                self.proc.stdin.close()
            try:
                code = self.proc.wait(timeout=20)
                if code not in (0, 124) and not self.expected_exit:
                    problem = f"{self.name} supervisor exited {code}"
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
                problem = f"{self.name} supervisor did not stop; killed"
        finally:
            self.log.close()
        return problem

    def tail(self, limit=LOG_TAIL):
        try:
            with open(self.log_path, "rb") as fh:
                return fh.read()[-limit:].decode("utf-8", "replace")
        except OSError:
            return ""


def relay_answers(base):
    """True when the relay answers /status."""
    try:
        return probes.http_json(base, "/status", timeout=2)[0] == 200
    except (OSError, http.client.HTTPException):
        return False


def wait_http(base, path, child, timeout, clock=time.monotonic, sleep=time.sleep):
    deadline = clock() + timeout
    while clock() < deadline:
        if not child.alive():
            break
        try:
            status, _ = probes.http_json(base, path, timeout=2)
            if status == 200:
                return
        except (OSError, http.client.HTTPException):
            pass  # not listening yet
        sleep(0.3)
    raise RuntimeError(f"{child.name} not ready at {base}{path} within {timeout}s\n"
                       f"--- {child.name} log ---\n{child.tail()}")


_STAMP = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:[.,]\d+)? ")


def log_findings(text, name):
    """A hard finding per traceback in a service log, a soft one per distinct ERROR line
    (with its count)."""
    out, errors, lines = [], {}, text.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("Traceback (most recent call last)"):
            last = next((ln for ln in lines[i + 1:] if ln and not ln.startswith((" ", "\t"))), "")
            out.append(("hard", f"{name} log: traceback {last.strip()}"))
            continue
        bare = _STAMP.sub("", line).strip()
        if bare.startswith("ERROR"):
            errors[bare] = errors.get(bare, 0) + 1
    for bare, n in errors.items():
        out.append(("soft", f"{name} log: {bare}" + (f" ({n}x)" if n > 1 else "")))
    return out


class Stack:
    def __init__(self, scn, work_dir, python=sys.executable, ready_timeout=READY_TIMEOUT_S, record=False,
                 obs="sim", record_dir=None, evidence_dir=None, ctc=None, restore=None):
        if obs == "real" and not record_dir:
            raise ValueError("a real OBS records into the record dir: --obs real needs --record")
        if scn.event.get("simulcast") and obs == "real":
            raise ValueError("event.simulcast plays with the simulated OBS only")
        self.second = bool(scn.event.get("second_producer"))
        if self.second and (record or restore is not None):
            raise ValueError("a run with a second producer makes no recording: its second relay and OBS "
                             "are in no film and no chapter state")
        self.scn = scn
        self.profile = event_profile(scn.event)
        self.ctc = ctc                   # a ctc.CtcSession: CTC is the league service, no simulated one
        self.record = record             # a record run: the card look and the generated clips
        self.obs_kind, self.record_dir = obs, record_dir
        self.evidence_dir = evidence_dir     # where a real OBS leaves its state, HUD picture and log
        self.work = os.path.abspath(work_dir)
        self.python = python
        self.ready_timeout = ready_timeout
        self.secret = secrets.token_hex(24)
        self.sheet = self.sink = self.stub = self.obs = self.league = self.rtmp = self.chat = None
        self.timing_host = self.ingest = None    # the simulated timing host and streaming platforms
        self.stream_keys = {}
        self.children = []
        self.urls = {}
        self.racecast = self.env = self.home = None
        self.racecast_b = self.env_b = self.home_b = self.obs_b = None    # producer B's install
        self.track_trace = None
        self.gt7_port = None           # the UDP port the relay's own GT7 listener reads, once it started
        self.track_line = "none"       # where the drivers' line came from, for the run's output
        self.restore = restore           # (folder, state.json) of a chapter state this run resumes (#1427)
        if restore is not None:
            self.secret = restore[1]["secret"]

    def start(self):
        os.makedirs(self.work, exist_ok=True)
        os.chmod(self.work, 0o700)
        track = event_track(self.scn.event)
        racecast = make_home(os.path.join(self.work, "app"), track=track, host=host_runtimes(), name=self.profile,
                             telemetry=self.scn.event.get("driver_telemetry", True),
                             public_desk=self.scn.event.get("public_desk", False),
                             flag_images=self.scn.event.get("flag_images", False))
        add_event_css(app_profile(os.path.join(self.work, "app"), self.profile), self.scn.event)
        place_league_widgets(app_profile(os.path.join(self.work, "app"), self.profile),
                             os.path.join(SRC, "obs", "hud.html"), event_league_widgets(self.scn.event))
        if self.restore is not None:
            chapters.restore_home(os.path.join(self.restore[0], "home"), os.path.join(self.work, "app"))
        if track:
            self.track_trace = drive.home_trace(os.path.join(self.work, "app", "runtime"), track[0])
            self.track_line = drive.line_note(os.path.join(self.work, "app", "runtime"), track[0])
        problem = line_problem(self.track_line, track, self.record)
        if problem:
            raise RuntimeError(problem)
        if self.scn.event.get("simulcast") and simulcast_ports_problem():
            raise RuntimeError(simulcast_ports_problem())
        taken = set()
        feed_a, feed_b, pov, http_port, ui_port = take_ports(5, taken)

        refs = [PART_KEY_REF] + ([TWITCH_KEY_REF] if self.scn.event.get("simulcast") else [])
        keys = self.stream_keys = {ref.format(label): secrets.token_hex(8)
                                   for label in event_parts(self.scn.event) for ref in refs}
        tabs = sheet_tabs(self.scn)
        self.sheet = sheet_sim.SheetSim(tabs=tabs, stream_keys=keys).start()
        self.chat = chat_sim.ChatSim().start()
        self.sink = webhook_sink.WebhookSink().start()
        if self.ctc is None:
            after = 1 if self.scn.event.get("league_graphic") else None
            self.league = league_sim.LeagueSim(key=secrets.token_hex(16), graphic_after=after,
                                               stored_after=after).start()
        if self.scn.event.get("timing_host"):
            self.timing_host = timing_host_sim.TimingHostSim(key=secrets.token_hex(16)).start()
        if self.scn.event.get("simulcast"):
            self.ingest = ingest_sim.IngestSim().start()
        self.stub = stream_stub.StreamStub(os.path.join(self.work, "streams"),
                                           look="card" if self.record else "pattern").install()
        for c in self.scn.commentators:
            self.stub.channel(c.channel, stint=c.stint, commentator=c.name)
        for name in broadcast_channels(tabs):
            self.stub.channel(name)
        saved = self.restore[1] if self.restore is not None else None
        if saved is not None:
            fakes_doc = saved["fakes"]
            for fake, key in ((self.sheet, "sheet"), (self.sink, "sink"), (self.league, "league"), (self.chat, "chat")):
                if fake is not None and fakes_doc.get(key) is not None:
                    fake.load_state(fakes_doc[key])
            chapters.copy_channels(os.path.join(self.restore[0], "streams"), self.stub.directory)
        if self.record:
            prepare_record(os.path.dirname(os.path.dirname(racecast)), self.stub.directory, self.scn.commentators,
                           profile=self.profile)
        collection = run_collection((feed_a, feed_b, pov), http_port, PROFILES[self.profile].collection)
        if saved is not None:
            collection = chapters.collection_with_items(collection, saved["obs"])
        grabber = obs_grab.FeedGrabber(ports=(feed_a, feed_b, pov), interval=2.0)
        if self.obs_kind == "real":
            home = os.path.dirname(os.path.dirname(racecast))
            pdir = app_profile(home, self.profile)
            localized = obs_real.localize(collection, home, profile_value("OBS_COLLECTION", pdir), pdir)
            self.rtmp = self._sink(take_ports(1, taken)[0])
            # Started once the relay answers (below): its env goes to the relay now.
            relay_ready = (lambda: relay_answers(f"http://127.0.0.1:{http_port}")) if self.relay_starts() else None
            self.obs = obs_real.RealObs(self.work, self.record_dir, localized, grabber=grabber,
                                        rtmp=rtmp_sink.url(self.rtmp.port), evidence=self.evidence_dir,
                                        relay_ready=relay_ready)
        else:
            self.obs = obs_sim.ObsSim(collection=collection, grabber=grabber).start()
            if self.ingest is not None:
                self.obs.state.publisher = obs_publish.RtmpPublisher()

        fakes = {}
        for fake in (self.sheet, self.sink, self.stub, self.obs, self.league, self.chat, self.timing_host, self.ingest):
            if fake is not None:
                fakes.update(fake.env())
        if self.ctc is not None:
            fakes.update(ctc_env(self.ctc))
        env = child_env(os.environ, {**fakes, **port_env((feed_a, feed_b, pov), http_port, ui_port),
                                     "RACECAST_PROFILE": self.profile,
                                     **event_env(self.scn.event),
                                     "RACECAST_CONSOLE_SECRET": self.secret,
                                     **({"RACECAST_PRODUCER_NAME": PRODUCERS[0]} if self.second else {}),
                                     **({"RACECAST_TELEMETRY_PROBE": "1"} if self.scn.event.get("probe") else {}),
                                     "PYTHONDONTWRITEBYTECODE": "1"})
        home = os.path.dirname(os.path.dirname(racecast))
        self.racecast, self.env, self.home = racecast, env, home
        self.urls = {"relay": f"http://127.0.0.1:{http_port}", "ui": f"http://127.0.0.1:{ui_port}",
                     "sheet": self.sheet.http_url, "sink": self.sink.http_url,
                     **({"league": self.league.http_url} if self.league else
                        {"ctc": self.ctc.url, "discord": self.ctc.discord}),
                     **({"obs": self.obs.http_url} if hasattr(self.obs, "http_url") else {})}
        if self.second:
            self._second_home(env, taken)
        if saved is not None:
            chapters.move_to_now(saved.get("wall"), time.time(), os.path.join(home, "runtime", self.profile),
                                 os.path.join(self.stub.directory, "channels"), self.sheet)
        if self.relay_starts():
            resume = chapters.resume_args(os.path.join(home, "runtime", self.profile)) if saved is not None else []
            # The listener never reports a port it picked itself, so a telemetry profile gets one.
            self.gt7_port = udp_port() if PROFILES[self.profile].telemetry else None
            relay = self._child("relay", [self.python, racecast, "--simulation", "relay", "run",
                                          "--bind", "127.0.0.1", "--http-port", str(http_port),
                                          "--gt7-bind", "127.0.0.1", "--gt7-port", str(self.gt7_port or 0),
                                          "--gt7-ps-ip", "127.0.0.1", *resume], env, home)
            wait_http(self.urls["relay"], "/status", relay, self.ready_timeout)
            holders = ports.pids_on_port(http_port)
            if len(holders) != 1:
                raise RuntimeError(f"expected one relay on port {http_port}, found PIDs {holders}")
            stamp_relay(home, holders[0], self.profile)
        if self.obs_kind == "real":
            self.obs.start()
        if saved is not None:
            self.restore_obs(saved["obs"])
            self.align_feeds()
        ui = self._child("ui", [self.python, racecast, "--simulation", "ui", "--no-browser"], env, home)
        wait_http(self.urls["ui"], "/api/ping", ui, self.ready_timeout)
        self.feed_ports = (feed_a, feed_b, pov)
        return self

    def _second_home(self, env, taken):
        """Producer B's install: its own app home, ports and simulated OBS. Nothing of it runs
        until the scenario's takeover starts its relay."""
        self.home_b = os.path.join(self.work, SECOND_HOME)
        self.racecast_b = make_home(self.home_b, name=self.profile,
                                    telemetry=self.scn.event.get("driver_telemetry", True),
                                    flag_images=self.scn.event.get("flag_images", False))
        *feeds, control, ui = take_ports(5, taken)
        self.obs_b = obs_sim.ObsSim(collection=run_collection(feeds, control, PROFILES[self.profile].collection),
                                    grabber=obs_grab.FeedGrabber(ports=feeds, interval=2.0)).start()
        self.env_b = second_env(env, feeds, control, ui, self.obs_b.env())
        self.urls["relay_b"] = f"http://127.0.0.1:{control}"

    def run_second(self, args, timeout=SECOND_CLI_S, run=subprocess.run):
        """Run `racecast --simulation <args>` as producer B, in B's app home. Returns (exit code,
        output); the output also goes to the run's logs."""
        if not self.racecast_b:
            raise RuntimeError("this run has no second producer")
        argv = [self.python, self.racecast_b, "--simulation", *args]
        try:
            done = run(argv, cwd=self.home_b, env=self.env_b, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, text=True, errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"racecast {' '.join(args)} did not end within {timeout} s") from exc
        logs = os.path.join(self.work, "logs")
        os.makedirs(logs, exist_ok=True)
        with open(os.path.join(logs, SECOND_LOG), "a", encoding="utf-8") as fh:
            fh.write(f"$ racecast {' '.join(args)}\n{done.stdout}\n[exit {done.returncode}]\n")
        return done.returncode, done.stdout

    def relay_starts(self):
        """Whether the run starts a relay: always, but in a run that resumes a chapter
        state saved while the event was stopped."""
        return self.restore is None or self.restore[1].get("relay_up", True)

    def restore_obs(self, doc):
        """Put OBS back as a chapter state saw it; a request OBS refuses is a StateError. With
        a relay that started, the feed pair is left to `align_feeds`, and the feeds close
        when inactive, which `relay start` sets and the stack's `relay run` does not."""
        keep = tuple(obs_ws.FEED_SOURCES.values()) if self.relay_starts() else ()
        requests = chapters.obs_requests(doc, self.obs.state.snapshot(), keep=keep)
        requests += [("SetInputSettings", {"inputName": name, "inputSettings": {"close_when_inactive": True},
                                           "overlay": True}) for name in keep]
        for kind, data in requests:
            try:
                self.obs.state.request(kind, data)
            except Exception as exc:  # noqa: BLE001  either OBS's error type
                raise chapters.StateError(f"OBS refused {kind} {data}: {exc}") from None

    def align_feeds(self, get=probes.http_json):
        """Show the restarted relay's on-air feed in OBS through its own STINT. The relay does
        that at its start, but a real OBS starts after the relay and misses it. A refusal is
        a StateError."""
        if not self.relay_starts():
            return
        status, body = get(self.urls["relay"], "/obs/stint/live", timeout=10)
        if status != 200:
            raise chapters.StateError(f"the relay's STINT failed with HTTP {status}: {body}")

    def save_state(self, folder):
        """Everything of the stack a chapter state keeps (#1427): the app home's profile and
        runtime, the stream stub's channels, the fakes and OBS. Returns the state's part."""
        chapters.copy_home(os.path.join(self.work, "app"), os.path.join(folder, "home"))
        chapters.copy_channels(self.stub.directory, os.path.join(folder, "streams"))
        fakes = {key: fake.state() for fake, key in ((self.sheet, "sheet"), (self.sink, "sink"),
                                                     (self.league, "league"), (self.chat, "chat"))
                 if fake is not None}
        return {"secret": self.secret, "relay_up": relay_answers(self.urls["relay"]), "fakes": fakes,
                "obs": chapters.obs_doc(self.obs.state.snapshot())}

    def _sink(self, port):
        """The RTMP sink a real OBS streams to: owned like the services, stopped after OBS."""
        logs = os.path.join(self.work, "logs")
        os.makedirs(logs, exist_ok=True)
        child = Child("rtmp-sink", [self.python, RTMP_SINK, "--port", str(port)], dict(os.environ), self.work,
                      os.path.join(logs, "rtmp-sink.log"), lifetime(self.scn))
        child.port = port
        return child

    def _child(self, name, argv, env, cwd):
        logs = os.path.join(self.work, "logs")
        os.makedirs(logs, exist_ok=True)
        child = Child(name, argv, env, cwd, os.path.join(logs, name + ".log"), lifetime(self.scn))
        self.children.append(child)
        return child

    def service_keys(self):
        """The stream keys and the keys of the simulated league service and timing host."""
        return [*self.stream_keys.values(), *(f.key for f in (self.league, self.timing_host) if f is not None)]

    def run_secrets(self):
        """Every credential of the run for the report's redaction."""
        ctc = []
        if self.ctc:
            basic = base64.b64encode(f"admin:{self.ctc.password}".encode()).decode()   # CTC's admin login header
            ctc = [self.ctc.password, self.ctc.key, basic]
        return [self.secret, *self.service_keys()] + ([self.obs.password] if getattr(self.obs, "password", None) else []) + ctc

    def token(self, name):
        return console_auth.mint_token(self.secret, console_auth.streamer_key(name), version=1)

    def event_link(self, kind):
        """The id of the event's driver invite ("invite") or public timing link ("timing"),
        which Start event creates in the app home; None before that."""
        path = os.path.join(self.work, "app", "runtime", self.profile, EVENT_FILES[kind])
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        return data.get("id") if isinstance(data, dict) and isinstance(data.get("id"), str) else None

    def event_state(self):
        """What an event leaves in the app home and at the Discord sink: the report and review
        files with their change times, whether `relay.pid` and the event's links exist, and
        how many report messages the sink got."""
        runtime = os.path.join(self.work, "app", "runtime")

        def files(folder):
            found = {}
            try:
                for entry in os.scandir(os.path.join(runtime, self.profile, folder)):
                    if entry.name.endswith(".html"):
                        found[entry.name] = entry.stat().st_mtime_ns
            except OSError:
                pass  # no folder yet: nothing written
            return found
        return {"reports": files("reports"), "reviews": files("reviews"),
                "relay_pid": os.path.exists(os.path.join(runtime, "relay.pid")),
                "simulcast": os.path.exists(simulcast.info_path(runtime)),
                "invite": self.event_link("invite") is not None, "timing": self.event_link("timing") is not None,
                "report_messages": self.sink.count(REPORT_MESSAGE)}

    def probes(self):
        found = {"relay": probes.RelayProbe(self.urls["relay"]),
                 **({"relay_b": probes.RelayProbe(self.urls["relay_b"])} if self.second else {}),
                 "race": probes.RaceProbe(self.urls["relay"]),
                 "sheet": probes.SheetProbe(self.sheet),
                 "webhook": probes.WebhookProbe(self.sink),
                 "obs": probes.ObsProbe(self.obs, self.stub, stream_stub.decode_identity)}
        if self.league is not None:
            found["league"] = probes.LeagueProbe(self.league)
        if self.timing_host is not None:
            found["timing_host"] = probes.TimingHostProbe(self.timing_host, self.league)
        if self.ingest is not None:
            found["ingest"] = probes.IngestProbe(self.ingest)
        if self.ctc is not None:
            found["ctc"] = probes.CtcProbe(self.ctc.url, self.ctc.key)
            found["standin"] = probes.StandinProbe(self.ctc.discord, self.ctc.guild.get("channels", {}))
        return found

    def log_files(self):
        """(name, path) of every service log: the captured output and the relay's own logs."""
        out = [(c.name, c.log_path) for c in self.children + ([self.rtmp] if self.rtmp else [])]
        cli = os.path.join(self.work, "logs", SECOND_LOG)
        if os.path.isfile(cli):
            out.append((SECOND_LOG[:-4], cli))
        cast = os.path.join(self.work, "app", "runtime", simulcast.LOG_FILE)
        if os.path.isfile(cast):
            out.append(("simulcast", cast))
        for home, prefix in (("app", "relay-"), (SECOND_HOME, "relay-b-")):
            logs = os.path.join(self.work, home, "runtime", self.profile, "logs")
            if os.path.isdir(logs):
                out += [(prefix + n[:-4], os.path.join(logs, n)) for n in sorted(os.listdir(logs))
                        if n.endswith(".log")]
        return out

    def log_checks(self):
        out = []
        for name, path in self.log_files():
            try:
                with open(path, "rb") as fh:
                    text = fh.read().decode("utf-8", "replace")
                out += log_findings(text, name)
                if any(key in text for key in self.service_keys()):
                    out.append(("hard", f"{name} log: holds a stream key or a service key"))
            except OSError:
                out.append(("soft", f"{name} log unreadable"))
        return out

    def kill_relay(self, pids=None, kill=os.kill):
        """Kill the relay as a crash would: only the one process that holds this run's
        control port and that the app home's `relay.pid` names. Returns its PID."""
        if not self.home:
            raise RuntimeError("no relay to kill: the run has no app home yet")
        path = os.path.join(self.home, "runtime", "relay.pid")
        try:
            with open(path, encoding="utf-8") as fh:
                pid = int(fh.read().strip())
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"no relay to kill: {path}: {exc}") from None
        port = urlsplit(self.urls["relay"]).port
        holders = list((pids or ports.pids_on_port)(port))
        if holders != [pid]:
            raise RuntimeError(f"relay.pid names {pid}, but port {port} is held by {holders}: nothing killed")
        kill(pid, KILL_SIGNAL)
        for child in self.children:
            if child.name == "relay":
                child.expected_exit = True
        return pid

    def stop_relay(self, run=subprocess.run, second=False):
        """Stop the relay an app home's PID file names (`second`: producer B's): a relay the
        Control Center or an event start brought up is detached and no child of this run.
        Returns a problem text, or ""."""
        racecast, home, env = (self.racecast_b, self.home_b, self.env_b) if second else \
            (self.racecast, self.home, self.env)
        if not racecast or not os.path.exists(os.path.join(home, "runtime", "relay.pid")):
            return ""
        try:
            done = run([self.python, racecast, "--simulation", "relay", "stop"], cwd=home,
                       env=env, capture_output=True, text=True, errors="replace", timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"relay stop: {exc}"
        return "" if done.returncode == 0 else f"relay stop exited {done.returncode}: {done.stdout[-300:]}"

    def stop_simulcast(self, run=subprocess.run):
        """Stop a simulcast service the event left behind: it is detached and holds fixed ports.
        Returns a problem text, or ""."""
        if not self.racecast or not os.path.exists(simulcast.info_path(os.path.join(self.home, "runtime"))):
            return ""
        try:
            done = run([self.python, self.racecast, "--simulation", "simulcast", "stop", "--force"], cwd=self.home,
                       env=self.env, capture_output=True, text=True, errors="replace", timeout=60)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return f"simulcast stop: {exc}"
        return "" if done.returncode == 0 else f"simulcast stop exited {done.returncode}: {done.stdout[-300:]}"

    def stop(self, logs_to=None):
        """Stop everything; copy the service logs to `logs_to`. Returns problem texts."""
        problems = []
        for second in (True, False):
            problem = self.stop_relay(second=second)
            if problem:
                problems.append(problem)
        problem = self.stop_simulcast()
        if problem:
            problems.append(problem)
        publisher = getattr(getattr(self.obs, "state", None), "publisher", None)
        if publisher is not None:
            publisher.stop(wait=True)
        for child in reversed(self.children):
            problem = child.stop()
            if problem:
                problems.append(problem)
        for fake in (self.obs, self.obs_b, self.sink, self.sheet, self.league, self.chat, self.timing_host, self.ingest):
            if fake is not None:
                try:
                    problems += fake.stop() or []      # the real OBS names what its quit and restore met
                except Exception as exc:  # stop the others too
                    problems.append(f"{type(fake).__name__} stop: {exc}")
        if self.rtmp is not None:
            problem = self.rtmp.stop()
            if problem:
                problems.append(problem)
        if logs_to:
            os.makedirs(logs_to, exist_ok=True)
            for name, path in self.log_files():
                try:
                    shutil.copy(path, os.path.join(logs_to, name + ".log"))
                except OSError as exc:
                    problems.append(f"copy {name} log: {exc}")
        return problems
