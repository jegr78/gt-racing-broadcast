"""Simulated GT7 drivers: cars on a racing line whose senders post encrypted packets.

`Field` holds the cars and steps them on a clock the caller passes in, so a seed fixes
every packet. It knows mechanisms only: start, pit, box, lobby, release, drop, rejoin,
crash, restart_lobby, stop. `send(code, body)` is the transport (`Client.ingest` against a relay); `Runner`
steps a field on real time in a thread. `write_track_data` gives an app home a racing
line: the host's downloaded one when it fits, else a simulated lap. Used by the event simulation's drivers role and by
`tools/driver-replay.py`."""
import bisect
import http.client
import json
import math
import os
import random
import shutil
import struct
import sys
import threading
import time
from urllib.parse import quote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
_SCRIPTS = os.path.join(ROOT, "src", "scripts")
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import gt7_crypto  # noqa: E402
import gt7_data  # noqa: E402
import gt7_telemetry  # noqa: E402
import gt7_tracks  # noqa: E402
import telemetry_probe  # noqa: E402

TICK_S = 0.2
MAX_CATCH_UP_S = 5.0        # a paused process resumes with a gap, not a replayed race
PACKETS_PER_TICK = 6        # one sample per batch at the probe's SAMPLE_EVERY
PIT_IN_M = 250.0            # pit entry to the first box, and box to the pit exit
BOX_BACK_M = 180.0          # the first box stands this far before the finish line
BOX_AFTER_M = 80.0          # ... or this far after it: the lap counter then steps in the pit lane
LAT_RAMP_M = 150.0
BOX_LAT_M = 22.0
LANE_MPS = 22.0             # GT7's pit lane limit
STALL_M = 5.0               # boxes apart, the first one furthest forward
GRID_GAP_M = 16.0
RACE_MPS = 55.0
MIN_LENGTH_M = 2 * (PIT_IN_M + BOX_BACK_M)
MAX_CARS = 15
PATH_STEP_M = 20.0
FUEL_CAP = 100.0
REJOIN_STAND_S = 3.0        # a rejoining driver stands in the box at least this long
NEXT_START_FUEL = 5.0       # a next lobby's driver starts low and refuels at the change
NEXT_FILL_L = (70.0, 100.0)  # each fills to its own amount in this range
NEW_TYRES_C = 10.0          # any step of all four tyres at once reads as new ones
TYRE_CHANGE_S = 4.5         # the change stop's tyres, from the old car's stop (the go signal)
REFUEL_LPS = 3.0            # then refuelling until the next car leaves
DEFAULT_TRACK_M = 1200.0
STARTS = ("standing", "flying")
BOXES = ("before", "after")
FINISH_TAIL_S = 3.0            # a car runs on past the line after its flag, sending, as GT7 does
SLOT_STEP_MPS = 0.12           # each grid slot down starts this much slower
LAP_SPREAD_MPS = 0.45          # each lap's pace lies this far either way around the car's own
HOLD_GAIN = 0.5                # 1/s: how fast a held car closes on its wanted gap
GRID_FRONT_M = 15.0            # the first grid slot stands this far behind the start line
ROLL_FUEL_LPM = 0.003          # a loaded car burns this much per metre from its grid slot to the line
LAP_FUEL_L = 2.6               # the fuel a lap burns, taken at the line
MIN_FUEL_L = 3.0

TEAMS = ("Apex Works #11", "Blue Harbor Racing #22", "Cedar Motorsport #33", "Delta Sim Team #44",
         "Echo Racing #55", "Falcon Engineering #66", "Granite GP #77", "Harbor Lights #88",
         "Ion Racing #9", "Juniper Motorsport #10", "Kestrel Sim Racing #12", "Lakeside Racing #14",
         "Meridian Team #16", "Northwind Racing #18", "Orbit Motorsport #20")
# Per team: a brand of src/assets/brands and a tile colour (Configuration Brand, BG Color).
TEAM_LOOKS = (("Porsche", "#c8102e"), ("BMW", "#1c69d4"), ("Ferrari", "#e8b70a"), ("Audi", "#5c6670"),
              ("Aston Martin", "#00665e"), ("Lamborghini", "#7ab800"), ("McLaren", "#ff8000"), ("AMG", "#00a19c"),
              ("Ford", "#003478"), ("Nissan", "#8a1538"), ("Toyota", "#eb0a1e"), ("Honda", "#6d2077"),
              ("Lexus", "#d9d9d6"), ("Mazda", "#101820"), ("Chevy", "#cd9834"))


class DriveError(Exception):
    """An action the field cannot take: an unknown entry, a car in the wrong state."""


def roster(cars):
    """The first `cars` team labels of the simulated roster (Configuration, Teams)."""
    if type(cars) is not int or not 1 <= cars <= MAX_CARS:
        raise ValueError(f"cars is a whole number 1-{MAX_CARS}, not {cars!r}")
    return list(TEAMS[:cars])


def text_colour(bg):
    """A readable text colour on the tile colour `bg` (#rrggbb)."""
    r, g, b = (int(bg[i:i + 2], 16) for i in (1, 3, 5))
    return "#12161c" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"


def driver_name(entry, stint):
    """A stable driver name for `entry` in 0-based `stint`."""
    number = entry.rsplit("#", 1)[-1].strip()
    return f"Driver {number}-{stint + 1}"


def device_address(car, stint):
    """A documentation address (TEST-NET-2) per driver, as the Funnel proxy would append
    it, so each driver registers as its own device."""
    return f"198.51.100.{10 + car * 4 + stint % 4}"


def packet(pid, lap, speed, x, z, last_ms, best_ms, fuel, fuel_cap=FUEL_CAP, position=None, cars=None,
           loading=False, tyres=0.0):
    """One encrypted GT7 'A' packet with the fields the race engine reads; `position`
    and `cars` fill 0x84, which stays empty without them."""
    return gt7_crypto.encrypt(plain_packet(pid, lap, speed, x, z, last_ms, best_ms, fuel, fuel_cap,
                                           position, cars, loading, tyres), "A", iv=pid)


def plain_packet(pid, lap, speed, x, z, last_ms, best_ms, fuel, fuel_cap=FUEL_CAP, position=None, cars=None,
                 loading=False, tyres=0.0):
    """`packet` before encryption, as a recording holds it."""
    b = bytearray(0x128)
    struct.pack_into("<I", b, gt7_telemetry.OFF_MAGIC, 0x47375330)
    struct.pack_into("<f", b, gt7_telemetry.OFF_FUEL_LEVEL, fuel)
    struct.pack_into("<f", b, gt7_telemetry.OFF_FUEL_CAP, fuel_cap)
    struct.pack_into("<f", b, gt7_telemetry.OFF_SPEED, speed)
    struct.pack_into("<4f", b, gt7_telemetry.OFF_TYRE_FL, *[tyres] * 4)
    struct.pack_into("<h", b, gt7_telemetry.OFF_LAP, lap)
    struct.pack_into("<i", b, gt7_telemetry.OFF_BEST_MS, best_ms)
    struct.pack_into("<i", b, gt7_telemetry.OFF_LAST_MS, last_ms)
    struct.pack_into("<H", b, gt7_telemetry.OFF_FLAGS,
                     gt7_telemetry.FLAG_ON_TRACK | (gt7_telemetry.FLAG_LOADING if loading else 0))
    struct.pack_into("<3f", b, gt7_telemetry.OFF_POS, x, 0.0, z)
    struct.pack_into("<i", b, 0x70, pid)
    if position is not None:
        struct.pack_into("<hh", b, gt7_telemetry.OFF_RACE_POSITION, position, cars)
    return bytes(b)


class Line:
    """Position along a closed reference line, wrapping at its length."""

    def __init__(self, trace):
        self.trace = trace
        self.length = trace[-1]["d"]
        self.ds = [p["d"] for p in trace]

    def at(self, s, lateral=0.0):
        s %= self.length
        i = max(1, bisect.bisect_left(self.ds, s))
        a, b = self.trace[i - 1], self.trace[i]
        u = (s - a["d"]) / ((b["d"] - a["d"]) or 1)
        x, z = a["x"] + u * (b["x"] - a["x"]), a["z"] + u * (b["z"] - a["z"])
        if lateral:
            dx, dz = b["x"] - a["x"], b["z"] - a["z"]
            n = math.hypot(dx, dz) or 1.0
            x, z = x - dz / n * lateral, z + dx / n * lateral
        return x, z


def synthetic_path(length_m):
    """[[x, z], ...] of a stadium-shaped lap of about `length_m`: two straights joined by
    two half circles, a point every PATH_STEP_M, starting on the finish line."""
    if not isinstance(length_m, (int, float)) or isinstance(length_m, bool) or length_m < MIN_LENGTH_M:
        raise ValueError(f"a simulated lap is at least {MIN_LENGTH_M:.0f} m, not {length_m!r}")
    straight = length_m / 4
    radius = length_m / (4 * math.pi)
    half = math.pi * radius
    out = []
    for i in range(int(length_m // PATH_STEP_M)):
        s = i * PATH_STEP_M
        if s < straight:
            x, z = s - straight / 2, -radius
        elif s < straight + half:
            a = (s - straight) / radius - math.pi / 2
            x, z = straight / 2 + radius * math.cos(a), radius * math.sin(a)
        elif s < 2 * straight + half:
            x, z = straight / 2 - (s - straight - half), radius
        else:
            a = (s - 2 * straight - half) / radius + math.pi / 2
            x, z = -straight / 2 + radius * math.cos(a), radius * math.sin(a)
        out.append([round(x, 1), round(z, 1)])
    return out


def trace(path):
    """The closed d/x/z trace of `path`, as the relay's TrackDB builds it."""
    out, d = [], 0.0
    for i, (x, z) in enumerate(path):
        if i:
            d += math.hypot(x - path[i - 1][0], z - path[i - 1][1])
        out.append({"d": d, "x": float(x), "z": float(z)})
    d += math.hypot(path[0][0] - path[-1][0], path[0][1] - path[-1][1])
    out.append({"d": d, "x": float(path[0][0]), "z": float(path[0][1])})
    return out


def signatures_doc(track_id, path):
    """A `signatures.json` whose one drivable layout is `track_id` on `path`. The rows
    without a path only fill the file up to the size the relay's validator asks for."""
    xs, zs = [p[0] for p in path], [p[1] for p in path]
    row = {"official_id": track_id, "official_name": "Simulated circuit",
           "length_m": round(trace(path)[-1]["d"], 1),
           "min_x": min(xs), "max_x": max(xs), "min_z": min(zs), "max_z": max(zs),
           "provenance": "simulation", "path": path, "reverse": None, "ambiguous_with": [], "flags": []}
    pad = [{"official_id": f"sim-pad-{i:02d}", "length_m": 0, "min_x": 0, "max_x": 0, "min_z": 0, "max_z": 0}
           for i in range(gt7_data.MIN_SIGNATURES)]
    return {"format": "gt7-datalogger-track-signatures", "version": 1, "signatures": [row] + pad}


def home_trace(runtime_base, track_id):
    """The d/x/z line of `track_id` the relay reads from `runtime_base`, or None."""
    return gt7_tracks.TrackDB.load(runtime_base, gt7_data.bundled_dir()).reference_trace(track_id)


def line_note(runtime_base, track_id):
    """Where the line of `track_id` in `runtime_base` came from, for the run's output."""
    line = home_trace(runtime_base, track_id)
    if not line:
        return "none"
    with open(os.path.join(gt7_data.data_dir(runtime_base), "signatures.json"), encoding="utf-8") as fh:
        rows = json.load(fh)["signatures"]
    if any(r.get("official_id") == track_id and r.get("provenance") == "simulation" for r in rows):
        return f"simulated lap ({line[-1]['d']:.0f} m)"
    db = gt7_tracks.TrackDB.load(runtime_base, gt7_data.bundled_dir())
    name = (db.name(track_id) or {}).get("official_name") or track_id
    return f"host signatures.json ({name}, {line[-1]['d']:.0f} m)"


def line_finding(note, track_id, length_m):
    """The soft finding for a run whose drivers drive a simulated lap of `track_id`: the host
    runtime had no line of that layout within the length tolerance, so no real circuit is drawn."""
    if not note.startswith("simulated lap"):
        return None
    return (f"track line: a simulated lap, not the line of {track_id}: the host runtime has no downloaded "
            f"line of it within {gt7_tracks.LENGTH_TOL:.0%} of {length_m:.0f} m")


def _host_signatures(host, track_id, length_m):
    """The host's downloaded signatures.json when it holds a line of `track_id` within the
    relay's length tolerance of `length_m` (a scenario times its laps by that length), else None."""
    if not host:
        return None
    path = os.path.join(gt7_data.data_dir(host), "signatures.json")
    if gt7_data.resolve("signatures.json", host) != path:
        return None
    line = home_trace(host, track_id)
    if not line or abs(line[-1]["d"] - length_m) > gt7_tracks.LENGTH_TOL * length_m:
        return None
    return path


def write_track_data(runtime_base, track_id, length_m, host=None):
    """Give `runtime_base`/gt7 a line of `track_id`: a copy of the first `host` runtime's
    downloaded signatures.json that fits (`_host_signatures`), else the simulated lap. `host`
    is one runtime or a sequence of them."""
    target = gt7_data.data_dir(runtime_base)
    os.makedirs(target, exist_ok=True)
    hosts = (host,) if host is None or isinstance(host, str) else tuple(host)
    source = next((p for p in (_host_signatures(h, track_id, length_m) for h in hosts) if p), None)
    if source:
        shutil.copyfile(source, os.path.join(target, "signatures.json"))
        return
    with open(os.path.join(target, "signatures.json"), "w", encoding="utf-8") as fh:
        json.dump(signatures_doc(track_id, synthetic_path(length_m)), fh)


def start_line(metres, length_m, box="before", gap_m=GRID_GAP_M):
    """`metres` as the start line's station on a lap of `length_m`: 0, the finish line, or past
    it by more than a full grid and before the pit entry."""
    low = GRID_FRONT_M + gap_m * (MAX_CARS - 1)
    high = length_m + (BOX_AFTER_M if box == "after" else -BOX_BACK_M) - PIT_IN_M
    if type(metres) not in (int, float) or metres and not low < metres < high:
        raise ValueError(f"the start line lies on the finish line (0) or {low:.0f}-{high:.0f} m past it, "
                         f"not {metres!r}")
    return float(metres)


class Sender:
    """One driver's connection: a code, its packet counter and its lap times."""

    def __init__(self, name):
        self.name = name
        self.code = None
        self.pid = 0
        self.last_ms = self.best_ms = -1
        self.line_t = None
        self.timed = 0             # laps timed in this session
        self.lap_1_valid = False   # the session began with a flying start

    def new_session(self):
        self.line_t = None
        self.timed = 0
        self.lap_1_valid = False
        self.last_ms = self.best_ms = -1          # GT7 clears both in a new session


class Car:
    def __init__(self, k, entry, senders, base, fuel, gap_m):
        self.k, self.entry = k, entry
        self.senders = senders
        self.active = 0
        self.odo = -GRID_FRONT_M - gap_m * k
        self.lap = 0
        self.base = self.pace = base
        self.v = 0.0
        self.fuel = fuel
        self.lat = 0.0
        self.mode = "grid"           # grid, drive, pit_in, stand, pit_out, dropped, off
        self.pit = None
        self.requests = []
        self.left_at = None
        self.flagged = False         # crossed the line after the chequered flag
        self.flag_sent_at = None     # ... and when that crossing went out: FINISH_TAIL_S later the sender stops
        self.next = None             # the next lobby's car while this one still races
        self.owner = None            # on a next car: the old lobby's car it takes over from
        self.fill = None             # on a next car: the litres it refuels to at the change
        self.session = 0             # the GT7 lobby it drives in; 0x84 ranks each lobby on its own
        self.muted = False           # its sender stopped while the car drives on in the lobby
        self.early = False           # on a next car: it leaves its box without waiting for the go signal
        self.stepped = False         # GT7 stepped it through the pit lane and no batch has said so yet
        self.hold = None             # (entry, seconds): it keeps that far behind that car until the flag
        self.loading = 0.0           # seconds GT7 still loads the race: the counter reads -1
        self.tyres = 0.0             # temperature of all four tyres; it only steps when new ones go on
        self.roll = 0.0              # litres per metre it burns on lap 0, from its grid slot to the line

    @property
    def sender(self):
        return self.senders[self.active]

    @property
    def driver(self):
        return self.sender.name


# What a chapter state keeps of a field, its cars and their senders; every runner-clock time
# is kept as its age at the save and set back on the clock of the run that restores it.
FIELD_STATE = ("spread", "fill", "box_side", "flying", "positions", "rnd", "pace", "gap_m", "cars", "stint", "released_at",
               "_release", "box_lead", "boxed", "chequered", "change_allowed", "next_stint",
               "_finish_order", "errors", "start_m", "laps")
FIELD_REBUILT = ("line", "_places", "send", "box_station", "outbox")
CAR_STATE = ("k", "entry", "senders", "active", "odo", "lap", "base", "pace", "v", "fuel", "lat",
             "mode", "pit", "requests", "left_at", "flagged", "flag_sent_at", "next", "owner",
             "fill", "session", "muted", "early", "stepped", "hold", "loading", "roll", "tyres")
SENDER_STATE = ("name", "code", "pid", "last_ms", "best_ms", "line_t", "timed", "lap_1_valid")
_TIMES = {"released_at", "left_at", "flag_sent_at", "line_t"}
ADDED_STATE = {"start_m": 0.0, "laps": None, "loading": 0.0, "roll": 0.0, "tyres": 0.0}   # absent from a state saved before them
PIT_TIMES = ("stood", "go", "posted")


def _age(t, now):
    return None if t is None else now - t


def _at(age, now):
    return None if age is None else now - age


def _sender_doc(s, now):
    return {k: _age(getattr(s, k), now) if k in _TIMES else getattr(s, k) for k in SENDER_STATE}


def _sender_of(doc, now):
    s = Sender(doc["name"])
    for k in SENDER_STATE:
        setattr(s, k, _at(doc[k], now) if k in _TIMES else doc[k])
    return s


def _car_doc(car, now):
    unique, slots = [], []
    for s in car.senders:
        found = next((i for i, u in enumerate(unique) if u is s), None)
        if found is None:
            unique.append(s)
            found = len(unique) - 1
        slots.append(found)
    doc = {k: getattr(car, k) for k in CAR_STATE if k not in ("senders", "next", "owner")}
    doc["left_at"], doc["flag_sent_at"] = _age(car.left_at, now), _age(car.flag_sent_at, now)
    if car.pit is not None:
        doc["pit"] = dict(car.pit, **{k: _age(car.pit[k], now) for k in PIT_TIMES if k in car.pit})
    doc["hold"] = None if car.hold is None else list(car.hold)
    doc["requests"] = [dict(r) for r in car.requests]
    doc["senders"] = {"unique": [_sender_doc(u, now) for u in unique], "slots": slots}
    doc["next"] = None if car.next is None else _car_doc(car.next, now)
    return doc


def _car_of(doc, now, senders=None, owner=None):
    if senders is None:
        unique = [_sender_of(d, now) for d in doc["senders"]["unique"]]
        senders = [unique[i] for i in doc["senders"]["slots"]]
    car = Car(doc["k"], doc["entry"], senders, doc["base"], doc["fuel"], 0.0)
    for k in CAR_STATE:
        if k not in ("senders", "next", "owner"):
            setattr(car, k, doc[k] if k in doc else ADDED_STATE[k])
    car.left_at, car.flag_sent_at = _at(doc["left_at"], now), _at(doc["flag_sent_at"], now)
    if car.pit is not None:
        car.pit = dict(car.pit, **{k: _at(car.pit[k], now) for k in PIT_TIMES if k in car.pit})
    car.hold = None if doc["hold"] is None else tuple(doc["hold"])
    car.owner = owner
    car.next = None if doc["next"] is None else _car_of(doc["next"], now, senders, car)
    return car


class Field:
    """The cars of one race. Every method but `step` is an instruction; `step(now, dt)`
    moves the cars and posts one batch per sending driver. Not thread-safe: `Runner`
    serialises a field with its lock."""

    def __init__(self, line_trace, send, seed=7, pace_mps=RACE_MPS, gap_m=GRID_GAP_M, positions=False,
                 start="standing", spread=LAP_SPREAD_MPS, fill=None, box="before", start_line_m=0.0):
        """`positions` fills GT7's race position (0x84) with each car's place on the road. `start`
        is GT7's race start: standing, where lap 1 is no valid lap, or flying, where the cars
        leave the grid at racing speed and lap 1 counts. `spread` (m/s) bounds each lap's pace
        either way around the car's own. `fill` is the litres every next car refuels to at a
        driver change; None gives each its own amount in NEXT_FILL_L. `box` puts the boxes before
        or after the finish line. `start_line_m` puts GT7's start line that far past the finish
        line: every grid stands behind it and the counter steps onto lap 1 there."""
        if box not in BOXES:
            raise ValueError(f"the box is before or after the line, not {box!r}")
        if start not in STARTS:
            raise ValueError(f"the start is standing or flying, not {start!r}")
        if type(spread) not in (int, float) or not 0 <= spread <= LAP_SPREAD_MPS:
            raise ValueError(f"the lap spread is 0-{LAP_SPREAD_MPS} m/s, not {spread!r}")
        if fill is not None and (type(fill) not in (int, float) or not NEXT_START_FUEL < fill <= FUEL_CAP):
            raise ValueError(f"the fill is above {NEXT_START_FUEL:g} and up to {FUEL_CAP:g} litres, not {fill!r}")
        self.spread, self.fill, self.box_side = spread, fill, box
        self.flying = start == "flying"
        self.line = Line(line_trace)
        self.positions = positions
        self._places = {}
        if self.line.length < MIN_LENGTH_M:
            raise ValueError(f"a lap is at least {MIN_LENGTH_M:.0f} m, not {self.line.length:.0f}")
        self.send = send
        self.rnd = random.Random(seed)
        self.pace, self.gap_m = pace_mps, gap_m
        self.cars = []
        self.stint = 0
        self.released_at = None
        self._release = False
        self.box_lead = None         # a leader-first box call: no car enters the pit lane before it
        self.boxed = 0               # cars that stood in the box since the last box call
        self.chequered = False
        self.change_allowed = False  # the broadcast switched stints: a staying driver or a dropped team's next car goes
        self.next_stint = None       # the open next lobby's stint until every team changed
        self._finish_order = []      # GT7 keeps a finished car at its finishing place
        self.box_station = self._box_station()
        self.start_m = start_line(start_line_m, self.line.length, box, gap_m)
        self.laps = None             # the lobby's lap count: GT7 flags the field itself
        self.errors = 0
        self.outbox = []

    def add(self, entry, drivers):
        """A car on the next grid slot; `drivers` names its driver per stint (the same
        name twice in a row is one driver staying on)."""
        if any(c.entry == entry for c in self.cars):
            raise DriveError(f"entry {entry!r} is already on the grid")
        if len(self.cars) >= MAX_CARS:
            raise DriveError(f"the grid holds {MAX_CARS} cars")
        k = len(self.cars)
        senders = []
        for i, name in enumerate(drivers):
            senders.append(senders[i - 1] if i and name == drivers[i - 1] else Sender(name))
        base = self.pace + 0.6 - SLOT_STEP_MPS * k - self.rnd.uniform(0, 0.15)
        car = Car(k, entry, senders, base, FUEL_CAP - 0.6 * k, self.gap_m)
        car.odo = self._grid(k)
        self.cars.append(car)
        return car

    def _box_station(self):
        return self.line.length + (BOX_AFTER_M if self.box_side == "after" else -BOX_BACK_M)

    def _grid(self, slot, base=0.0):
        """The station of 0-based grid `slot` behind the start line of the lap that begins at `base`."""
        return base + self.start_m - GRID_FRONT_M - self.gap_m * slot

    def car(self, entry):
        for c in self.cars:
            if c.entry == entry:
                return c
        raise DriveError(f"no car of entry {entry!r} on the grid")

    def _pick(self, entries):
        return list(self.cars) if entries is None else [self.car(e) for e in entries]

    def set_code(self, entry, stint, code):
        car = self.car(entry)
        if not 0 <= stint < len(car.senders):
            raise DriveError(f"{entry!r} has no driver for stint {stint + 1}")
        car.senders[stint].code = code

    # -- instructions --------------------------------------------------------------
    def start(self, laps=None):
        """The cars leave the grid. In a race of `laps` laps GT7 shows the chequered flag itself:
        to the first car that completes them, then to each car at its next crossing."""
        if any(c.mode == "grid" and c.loading > 0 for c in self.cars):
            raise DriveError("GT7 still loads the race")
        self.laps = laps
        for c in self.cars:
            if c.mode == "grid":
                c.mode = "drive"
                if self.flying:
                    c.v = c.pace
                    c.sender.lap_1_valid = True

    def race_session(self, entries=None):
        """GT7 moves the room from qualifying to its race session: every running car stands on
        a new grid in `entries` order (the others behind, in their order), on lap 0 with its
        driver and cleared lap times, and waits for `start`, which is standing."""
        order = self._pick(entries)
        order += [c for c in self.cars if c not in order]
        running = [c for c in order if c.mode not in ("dropped", "off")]
        base = (max((math.floor(c.odo / self.line.length) for c in running), default=0) + 2) * self.line.length
        self.flying, self.chequered, self._finish_order, self.laps = False, False, [], None
        self.released_at, self._release, self.box_lead, self.boxed = None, False, None, 0
        for i, c in enumerate(running):
            c.requests, c.pit, c.hold = [], None, None
            c.lap, c.session = 0, c.session + 1
            c.sender.new_session()
            c.odo, c.lat, c.v, c.mode = self._grid(i, base), 0.0, 0.0, "grid"
            c.loading, c.roll = 0.0, 0.0
        self.cars = order

    def load(self, entry, slot, seconds):
        """GT7 loads the race for the standing car of `entry` on 1-based grid `slot`: the counter
        reads -1 for `seconds`, then 0, and the roll to the line burns ROLL_FUEL_LPM."""
        car = self.car(entry)
        if car.mode != "grid" or car.lap != 0:
            raise DriveError(f"{entry!r} stands on no grid")
        if type(slot) is not int or not 1 <= slot <= MAX_CARS:
            raise DriveError(f"a grid slot is 1-{MAX_CARS}, not {slot!r}")
        if type(seconds) not in (int, float) or not 0 <= seconds <= 60:
            raise DriveError(f"GT7 loads a race for 0-60 s, not {seconds!r}")
        ahead = math.ceil((car.odo - self.start_m) / self.line.length) * self.line.length
        car.odo, car.loading, car.roll = self._grid(slot - 1, ahead), float(seconds), ROLL_FUEL_LPM

    def best_order(self):
        """The entries by their own best lap, as GT7 ranks its qualifying: untimed cars last, in their order."""
        timed = sorted((c for c in self.cars if c.sender.best_ms > 0), key=lambda c: c.sender.best_ms)
        return [c.entry for c in timed] + [c.entry for c in self.cars if c.sender.best_ms <= 0]

    def hold_gap(self, entry, behind, seconds):
        """From now until the flag `entry` keeps `seconds` behind `behind` and never passes it."""
        if entry == behind:
            raise DriveError("a car cannot hold a gap to itself")
        if not 0 < float(seconds) <= 60:
            raise DriveError(f"a held gap is 0-60 s, not {seconds!r}")
        self.car(behind)
        self.car(entry).hold = (behind, float(seconds))

    def push(self, entry, mps):
        """From now on `entry` drives `mps` metres per second faster (slower when negative)."""
        if type(mps) not in (int, float) or not 0.1 <= abs(mps) <= 5:
            raise DriveError(f"a push is 0.1-5 m/s either way, not {mps!r}")
        car = self.car(entry)
        car.base += mps
        car.pace += mps

    def pit(self, entry, seconds=10.0, lap=None, tyres=False):
        """The car stops at its box the next time it reaches the pit entry, with `lap` not
        before that lap of its GT7 counter. `tyres`: it gets new ones there."""
        self.car(entry).requests.append({"seconds": float(seconds), "stall": 0, "lap": lap, "tyres": tyres})

    def box(self, entries=None, leader_first=False, laps=None):
        """Each car drives into the box at its next pit entry and waits for `release`;
        `entries` sets the box order, the first one furthest forward. With `leader_first`
        a car reaching the pit entry before the first of them drives on another lap. In a
        lobby of `laps` laps each car boxes at the end of its lap `laps - 1`."""
        self.released_at, self._release = None, False
        self.box_lead, self.boxed = None, 0
        for i, c in enumerate(self._pick(entries)):
            if c.mode in ("grid", "drive", "pit_out"):
                c.requests.append({"hold": True, "stall": i, "lap": laps - 1 if laps else None})
                if leader_first and self.box_lead is None:
                    self.box_lead = c.entry

    def end_session(self, entries=None):
        """The host ends the race without the cars boxing (a red flag without a lobby crash)
        and opens a new session of the same room: every running car lines up in `entries`
        order with its driver, and goes on as in `restart_lobby`."""
        self._restart_grid([c for c in self._pick(entries) if c.mode not in ("dropped", "off")])

    def open_next(self, stint, rejoin=()):
        """The lobby of 0-based `stint` opens while the current one still races: each running
        car's next driver starts there on the grid with NEXT_START_FUEL, drives lap 1 and
        waits in the box. Once
        its team's old car stood in the old lobby's box (the go signal, which never waits for
        the broadcast's switch), the next car changes tyres in TYRE_CHANGE_S, then refuels to
        its own fill at REFUEL_LPS, leaves
        and takes over; the old sender stops.
        A dropped team of `rejoin` starts there with its next driver too, and waits in its
        box for `rejoin`: nobody joins a session that runs."""
        if stint < 0:
            raise DriveError("a stint counts from 1")
        if self.next_stint is not None:
            raise DriveError("the open next lobby has teams still to change")
        back = self._pick(rejoin)
        for c in back:
            if c.mode != "dropped":
                raise DriveError(f"{c.entry!r} is not dropped")
        for c in self.cars:
            if (c in back or c.mode not in ("dropped", "off")) \
                    and c.senders[min(stint, len(c.senders) - 1)] is c.sender:
                raise DriveError(f"{c.entry!r} has no other driver for stint {stint + 1}: nobody drives in two lobbies")
        self.next_stint, self.change_allowed = stint, False
        for c in self.cars:
            if c.mode in ("dropped", "off") and c not in back:
                continue
            nxt = min(stint, len(c.senders) - 1)
            twin = Car(c.k, c.entry, c.senders, c.base, NEXT_START_FUEL, self.gap_m)
            twin.odo = self._grid(c.k)
            twin.active, twin.owner, twin.session = nxt, c, c.session + 1
            twin.fill = self.fill or round(self.rnd.uniform(*NEXT_FILL_L), 1)
            twin.mode = "drive"
            twin.requests = [{"hold": True, "rejoin" if c in back else "change": True, "stall": 0, "lap": 1}]
            twin.sender.new_session()
            c.next = twin

    def leave_early(self, entry):
        """The next car of `entry` waiting in its box leaves now, before its team's old car
        stood: it drives on in the next lobby, and the old car stops once it stands in its box."""
        twin = self.car(entry).next
        if twin is None or twin.mode != "stand" or not (twin.pit or {}).get("change"):
            raise DriveError(f"{entry!r} has no next car waiting in its box")
        twin.early = True

    def allow_change(self):
        """The broadcast switched stints: the next car of a team whose old car dropped gets its
        go, and the stint moves on once every team changed. The other next cars go on their old
        car's change stop alone."""
        self.change_allowed = True
        self._advance()

    def _advance(self):
        """Every team changed: the next lobby's stint is the current one."""
        if self.next_stint is not None and self.change_allowed and \
                not any(c.next is not None for c in self.cars):
            self.stint, self.next_stint = self.next_stint, None

    def crash(self):
        """The GT7 lobby crashes: every sending car's connection ends at once, where it is."""
        if self.next_stint is not None:
            raise DriveError("a next lobby is open: its teams change first")
        for c in self.cars:
            if c.mode not in ("dropped", "off"):
                c.mode, c.v, c.pit, c.requests = "dropped", 0.0, None, []
        self.box_lead = None

    def restart_lobby(self, stint, order):
        """After a lobby crash the host opens a new race session: the cars of `order` line up
        on the grid in that order with the drivers of 0-based `stint`, and once `start`
        drives them, each drives lap 1 and waits in the box at its end for `release`."""
        if stint < 0:
            raise DriveError("a stint counts from 1")
        cars = [self.car(e) for e in order]
        for c in cars:
            if c.mode != "dropped":
                raise DriveError(f"{c.entry!r} is not waiting after a lobby crash")
        self.stint = stint
        for c in cars:
            c.active = min(stint, len(c.senders) - 1)
        self._restart_grid(cars)

    def _restart_grid(self, cars):
        """`cars` stand on the grid of a new session in that order; after `start` each drives
        lap 1 and holds in the box at its end. GT7 starts no car from the box."""
        self.released_at, self._release, self.box_lead, self.boxed = None, False, None, 0
        session = max(c.session for c in self.cars) + 1
        for i, c in enumerate(cars):
            c.session, c.muted = session, False
            c.sender.new_session()
            c.lap, c.odo, c.lat, c.v, c.mode, c.pit = 0, self._grid(i), 0.0, 0.0, "grid", None
            c.loading, c.roll = 0.0, 0.0
            c.requests = [{"hold": True, "stall": i, "lap": 1}]

    def release(self, delays=None):
        """The held cars leave the box in box order, each by the gap it arrived with, or
        by its seconds in `delays` ({entry: s}, a keep restart's frozen gaps); a held car
        without one leaves with the last."""
        for entry in delays or {}:
            self.car(entry)
        held = [c for c in self.cars if c.mode in ("pit_in", "stand") and c.pit.get("hold")]
        stood = [c.pit["stood"] for c in held if c.pit.get("stood") is not None]
        first = min(stood) if stood else None
        for c in held:
            if delays is not None:
                c.pit["delay"] = max(0.0, float(delays.get(c.entry, max(delays.values(), default=0.0))))
                continue
            # A car still on its way in, or stopped this very tick, leaves once it stood.
            gap = c.pit["stood"] - first if c.pit.get("stood") is not None else 0.0
            c.pit["delay"] = max(0.0, gap - c.pit["stall"] * STALL_M / self.pace)
        self._release = True

    def drop(self, entry):
        """The driver's connection ends where the car is."""
        car = self.car(entry)
        if car.mode in ("dropped", "off"):
            raise DriveError(f"{entry!r} is not sending")
        car.mode, car.v, car.pit, car.requests = "dropped", 0.0, None, []
        if self.box_lead == entry:
            self.box_lead = None

    def mute(self, entry):
        """The driver's sender stops while the car drives on in the lobby; the team's next
        driver sends again."""
        car = self.car(entry)
        if car.mode in ("dropped", "off") or car.muted:
            raise DriveError(f"{entry!r} is not sending")
        car.muted = True

    def unmute(self, entry):
        """The quiet car's sender starts again where the car drives."""
        car = self.car(entry)
        if car.mode in ("dropped", "off") or not car.muted:
            raise DriveError(f"{entry!r} is no quiet car that drives on")
        car.muted = False

    def rejoin(self, entry, seconds=5.0):
        """The next driver of a dropped team, who started the open lobby with the others,
        leaves its box `seconds` from now, once it stood there at least REJOIN_STAND_S."""
        twin = self.car(entry).next
        req = next((r for r in ([twin.pit or {}] + twin.requests if twin else []) if r.get("rejoin")), None)
        if req is None:
            raise DriveError(f"{entry!r} did not start the next lobby as a rejoining team")
        req["seconds"] = float(seconds)

    def chequer(self, done=()):
        """The chequered flag is out: the cars in `done` have finished and stop sending, and
        so has every car that crossed the line after the first of them took the flag, as in
        GT7; every other car stops once it next crosses the line."""
        self.chequered = True
        for c in self.cars:
            c.next, c.hold = None, None         # no team changes after the flag
        self.next_stint = None
        finished = self._pick(list(done))
        flags = [c.sender.line_t for c in finished if c.sender.line_t is not None]
        after = sorted((c for c in self.cars if flags and c not in finished and not c.flagged
                        and c.mode not in ("dropped", "off") and c.sender.line_t is not None
                        and c.sender.line_t > min(flags)), key=lambda c: c.sender.line_t)
        for car in finished + after:
            if car not in self._finish_order:
                self._finish_order.append(car)
        for car in after:                        # it runs out from its own crossing
            car.flagged, car.flag_sent_at = True, car.sender.line_t
        self.stop(list(done))

    def stop(self, entries=None):
        """The senders of `entries` (default all) close."""
        for c in self._pick(entries):
            c.mode, c.v, c.requests = "off", 0.0, []
            c.next = None
            if self.box_lead == c.entry:
                self.box_lead = None

    def state(self, now):
        """This field as JSON for a chapter state, its times as ages at runner time `now`."""
        doc = {k: getattr(self, k) for k in FIELD_STATE
               if k not in ("rnd", "cars", "_finish_order", "released_at")}
        version, internal, gauss = self.rnd.getstate()
        doc["rnd"] = [version, list(internal), gauss]
        doc["released_at"] = _age(self.released_at, now)
        doc["cars"] = [_car_doc(c, now) for c in self.cars]
        doc["_finish_order"] = [c.entry for c in self._finish_order]
        return doc

    @classmethod
    def from_state(cls, doc, line_trace, send, now):
        """The field `state` kept, on the line of `line_trace`, posting through `send`, its times
        on runner time `now`."""
        f = cls.__new__(cls)
        f.line = Line(line_trace)
        f.send, f._places, f.outbox = send, {}, []
        for k in FIELD_STATE:
            if k not in ("rnd", "cars", "_finish_order", "released_at"):
                setattr(f, k, doc[k] if k in doc else ADDED_STATE[k])
        f.box_station = f._box_station()
        version, internal, gauss = doc["rnd"]
        f.rnd = random.Random()
        f.rnd.setstate((version, tuple(internal), gauss))
        f.released_at = _at(doc["released_at"], now)
        f.cars = [_car_of(c, now) for c in doc["cars"]]
        by_entry = {c.entry: c for c in f.cars}
        f._finish_order = [by_entry[e] for e in doc["_finish_order"]]
        return f

    def snapshot(self):
        return [{"entry": c.entry, "mode": c.mode, "lap": c.lap, "driver": c.driver,
                 "sending": c.mode not in ("dropped", "off") and not c.muted and c.sender.code is not None,
                 "next": c.next.mode if c.next is not None else None}
                for c in self.cars]

    # -- the clock -----------------------------------------------------------------
    def step(self, now, dt, flush=True, post=True):
        """Move every car one tick. The batches go out at once, or with `flush=False`
        wait in `outbox` for a `flush()` outside the caller's lock; `post=False` moves
        the cars without building a batch."""
        if self._release:
            self._release, self.released_at = False, now
        if self.positions:
            live = [c for c in self.cars if c.mode not in ("dropped", "off") or c in self._finish_order] + \
                [c.next for c in self.cars if c.next is not None]
            self._places = {}
            for session in {c.session for c in live}:
                lobby = [c for c in live if c.session == session]
                ranked = [c for c in self._finish_order if c in lobby] + sorted(
                    (c for c in lobby if c not in self._finish_order), key=lambda c: -c.odo)
                self._places.update({id(c): (k, len(ranked)) for k, c in enumerate(ranked, 1)})
        for car in list(self.cars):
            self._step(car, now, dt, post)
            if car.next is not None:
                self._step(car.next, now, dt, post)
        if flush:
            self.flush(self.take())

    def take(self):
        batches, self.outbox = self.outbox, []
        return batches

    def flush(self, batches):
        """Post `batches` ((code, body) pairs); a refused or failed post only counts."""
        for code, body in batches:
            try:
                self.send(code, body)
            except (OSError, http.client.HTTPException):
                self.errors += 1

    def _crossed(self, car, now):
        s = car.sender
        if s.line_t is not None:
            s.last_ms = round((now - s.line_t) * 1000)
            s.timed += 1
            if s.timed > 1 or s.lap_1_valid:      # GT7 marks lap 1 of a standing start red
                s.best_ms = s.last_ms if s.best_ms < 0 else min(s.best_ms, s.last_ms)
        s.line_t = now
        car.lap += 1
        car.pace = car.base + self.rnd.uniform(-self.spread, self.spread)
        car.fuel = max(MIN_FUEL_L, car.fuel - LAP_FUEL_L)

    def _stand_done(self, car, now):
        p = car.pit
        if p["stood"] is None:
            p["stood"] = now
            if p.get("tyres"):
                car.tyres += NEW_TYRES_C
        if car.next is not None and car.next.early and car.next.mode != "stand":
            self._take_over(car.next)
            return False
        if p.get("change"):
            if "go" not in p:
                old = car.owner
                if car.early:
                    p["go"] = now
                elif old.mode == "stand" and old.pit.get("hold") and old.pit.get("stood") is not None:
                    p["go"] = old.pit["stood"]        # the old driver stopped for the change: the go signal
                elif old.mode in ("off", "dropped") and self.change_allowed:
                    p["go"] = now                     # nobody to give it: the stint switch does
                else:
                    return False
                p["fuel0"] = car.fuel
            refuel = now - max(p["go"], p["stood"]) - TYRE_CHANGE_S
            if refuel > 0:
                car.fuel = min(car.fill, p["fuel0"] + refuel * REFUEL_LPS)
            return car.fuel >= car.fill
        if p.get("rejoin"):
            if "seconds" not in p:
                return False
            p.setdefault("go", now)
            # the relay must see it stand: a catch-up step posts no batch
            return (now - p["go"] >= p["seconds"] and p.get("posted") is not None
                    and now - p["posted"] >= REJOIN_STAND_S)
        if p.get("hold"):
            return self.released_at is not None and "delay" in p and now >= self.released_at + p["delay"]
        return now - p["stood"] >= p["seconds"]

    def _take_over(self, twin):
        """`twin` leaves its box: it is its team's car from now on, the old one stops."""
        old = twin.owner
        old.mode, old.v, old.requests, old.next = "off", 0.0, [], None
        twin.owner = None
        self.cars[self.cars.index(old)] = twin
        if self.box_lead == old.entry:
            self.box_lead = None
        self._advance()

    def _target_speed(self, car):
        """The car's pace, or under `hold_gap` the speed that closes on its gap to the car ahead."""
        if car.hold is None:
            return car.pace
        lead = self.car(car.hold[0])
        if lead.mode != "drive":
            return car.pace
        want_m = car.hold[1] * max(lead.v, 1.0)
        target = lead.v + (lead.odo - car.odo - want_m) * HOLD_GAIN
        return max(0.3 * lead.v, min(1.25 * max(lead.v, car.pace), target))

    def _step(self, car, now, dt, post=True):
        if car.flag_sent_at is not None and now - car.flag_sent_at >= FINISH_TAIL_S and car.mode != "off":
            car.mode, car.v, car.requests = "off", 0.0, []
        if car.mode in ("dropped", "off"):
            return
        length = self.line.length
        before, speed, stepped = car.odo, 0.0, False
        if car.mode == "grid":
            car.loading = max(0.0, car.loading - dt)
        elif car.mode == "drive":
            car.v += max(-3.0, min(2.0, self._target_speed(car) - car.v)) * dt * 2
            speed = car.v
            car.odo += speed * dt
            car.lat = 0.0
            if car.lap < 1:
                car.fuel -= car.roll * speed * dt
            entry_s = self.box_station - PIT_IN_M
            pos = car.odo % length
            waits = car.requests and (
                (car.owner is None and self.box_lead not in (None, car.entry) and car.requests[0].get("hold"))
                or car.lap < (car.requests[0].get("lap") or 0))
            if car.requests and not waits and entry_s <= pos < entry_s + speed * dt + 1:
                if car.owner is None and self.box_lead == car.entry and car.requests[0].get("hold"):
                    self.box_lead = None
                req = car.requests.pop(0)
                car.mode = "pit_in"
                car.pit = dict(req, p=0.0, stop=PIT_IN_M - req["stall"] * STALL_M, v0=max(car.v, 1.0),
                               start_odo=car.odo - (pos - entry_s), stood=None)
        elif car.mode == "pit_in":
            p = car.pit
            brake = p["v0"] ** 2 / (2 * p["stop"])
            speed = max(0.6, math.sqrt(max(0.0, p["v0"] ** 2 - 2 * brake * p["p"])))
            stepped = speed < LANE_MPS and not p.get("stepped")
            p["stepped"] = p.get("stepped") or stepped
            p["p"] = min(p["stop"], p["p"] + speed * dt)
            car.odo = p["start_odo"] + p["p"]
            car.lat = BOX_LAT_M * min(1.0, max(0.0, (p["p"] - (p["stop"] - LAT_RAMP_M)) / LAT_RAMP_M))
            if p["p"] >= p["stop"] - 0.5:
                p["p"], speed = p["stop"], 0.0
                car.odo = p["start_odo"] + p["stop"]
                car.lat = BOX_LAT_M
                car.mode, car.v = "stand", 0.0
                if p.get("hold") and car.owner is None:
                    self.boxed += 1
        elif car.mode == "stand":
            if post and car.pit.get("rejoin") and car.pit.get("posted") is None:
                car.pit["posted"] = now
            if self._stand_done(car, now):
                car.fuel = car.fill if car.owner is not None else FUEL_CAP
                car.mode, car.pit["q"], car.left_at, stepped = "pit_out", 0.0, now, True
                if car.owner is not None and not car.early:
                    self._take_over(car)
        elif car.mode == "pit_out":
            p = car.pit
            accel = car.pace ** 2 / (2 * PIT_IN_M)
            speed = max(2.5, math.sqrt(2 * accel * p["q"]))
            p["q"] = min(PIT_IN_M, p["q"] + speed * dt)
            car.odo = p["start_odo"] + p["stop"] + p["q"]
            car.lat = BOX_LAT_M * max(0.0, 1 - p["q"] / LAT_RAMP_M)
            car.v = speed
            if p["q"] >= PIT_IN_M:
                car.mode, car.pit = "drive", None
        at = 0.0 if car.lap else self.start_m     # the counter steps onto lap 1 at the start line
        if math.floor((car.odo - at) / length) > math.floor((before - at) / length):
            line = math.floor((car.odo - at) / length) * length + at
            frac = (car.odo - line) / max(car.odo - before, 1e-6)
            self._crossed(car, now - frac * dt)
            if self.laps and car.lap > self.laps and not self.chequered:
                self.chequer()
            if (car.lap > 1 or not self.start_m) and self.chequered and not car.flagged and car.owner is None:
                car.flagged = True
                self._finish_order.append(car)
        car.stepped = car.stepped or stepped
        if not post:
            return
        stepped, car.stepped = car.stepped, False
        x, z = self.line.at(car.odo, car.lat)
        place = self._places.get(id(car), (None, None))
        if not car.muted:
            self._post(car.sender, -1 if car.loading > 0 else car.lap, speed, x, z, car.fuel, place, stepped,
                       car.tyres)
        if car.flagged and car.flag_sent_at is None:
            car.flag_sent_at = now

    def _post(self, sender, lap, speed, x, z, fuel, place=(None, None), stepped=False, tyres=0.0):
        """`stepped`: GT7 sets the loading flag as it steps the car into the pit lane and out of its box."""
        if sender.code is None:
            return
        batch = []
        for _ in range(PACKETS_PER_TICK):
            sender.pid += 1
            batch.append(packet(sender.pid, lap, speed, x, z, sender.last_ms, sender.best_ms, fuel,
                                position=place[0], cars=place[1], loading=stepped, tyres=tyres))
        self.outbox.append((sender.code, telemetry_probe.encode_batch(batch)))


class Client:
    """The driver's side of a relay: the invite's data, a registration and the ingest
    route. Loopback only, unless the caller names another relay on purpose."""

    def __init__(self, base, timeout=10.0, loopback_only=True, ingest_timeout=2.0):
        u = urlsplit(base)
        if u.scheme != "http" or not u.hostname:
            raise ValueError(f"a relay address is http://host:port, not {base!r}")
        if loopback_only and u.hostname not in ("127.0.0.1", "localhost"):
            raise ValueError(f"the simulated drivers post to a loopback relay only, not {base!r}")
        self.host, self.port, self.timeout = u.hostname, u.port, timeout
        self.ingest_timeout = ingest_timeout     # a stuck post must not stall the field

    def call(self, method, path, body=None, headers=None, timeout=None):
        conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout or self.timeout)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            status = resp.status
        finally:
            conn.close()
        try:
            data = json.loads(raw) if raw else {}
        except ValueError:
            data = {}
        return status, data if isinstance(data, dict) else {}

    def data(self, invite):
        status, data = self.call("GET", "/console/drive/data?i=" + quote(invite, safe=""))
        if status != 200:
            raise DriveError(f"the invite's data: HTTP {status}")
        return data

    def register(self, invite, entry, name, segment=None, device=None):
        """Register a driver on the invite; returns the sender code. The registration
        waits for Race Control's approval."""
        body = {"entry": entry, "name": name} | ({"segment": segment} if segment else {})
        headers = {"Content-Type": "application/json"} | ({"X-Forwarded-For": device} if device else {})
        status, data = self.call("POST", "/console/drive/register?i=" + quote(invite, safe=""),
                                  json.dumps(body).encode(), headers)
        if status != 200 or not data.get("code"):
            raise DriveError(f"register {name!r} on {entry!r}: HTTP {status} {data.get('error') or ''}".strip())
        return data["code"]

    def ingest(self, code, body):
        status, _ = self.call("POST", "/console/drive/ingest", body, {"X-Driver-Code": code},
                              timeout=self.ingest_timeout)
        if status != 200:
            raise OSError(f"ingest: HTTP {status}")


class Runner:
    """Steps a field on real time in its own thread. Take `lock` around an instruction."""

    def __init__(self, field, clock=time.monotonic, sleep=time.sleep, tick_s=TICK_S):
        self.field = field
        self.clock, self.sleep, self.tick_s = clock, sleep, tick_s
        self.lock = threading.Lock()
        self.halt = threading.Event()
        self.thread = None
        self.error = ""          # why the loop ended on its own

    def loop(self, until=None):
        """Step until halted, or until the clock reaches `until`."""
        last = self.clock()
        while not self.halt.is_set() and (until is None or self.clock() < until):
            now = self.clock()
            try:
                with self.lock:
                    backlog = min(max(now - last, 0.0), MAX_CATCH_UP_S)
                    steps = max(1, math.ceil(backlog / self.tick_s - 1e-6))
                    dt = backlog / steps or self.tick_s
                    for k in range(steps, 0, -1):
                        self.field.step(now - (k - 1) * dt, dt, flush=False, post=k == 1)
                    batches = self.field.take()
                self.field.flush(batches)        # outside the lock: an instruction never waits for HTTP
            except Exception as exc:  # a dead sender thread must not look like quiet cars
                self.error = f"{type(exc).__name__}: {exc}"
                return
            last = now
            self.sleep(max(0.0, self.tick_s - (self.clock() - now)))

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.loop, name="event-sim-drivers", daemon=True)
            self.thread.start()

    def close(self, timeout=5.0):
        """Stop stepping; True when the thread ended."""
        self.halt.set()
        if self.thread is not None:
            self.thread.join(timeout)
            return not self.thread.is_alive()
        return True
