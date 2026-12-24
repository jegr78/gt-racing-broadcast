"""One pit stop detection for every GT7 packet consumer (#1660).

GT7 sends no pit flag. It moves the car through the pit lane in steps, wherever the start
line lies: the position jumps, a standing car rolls at lane speed at once, and one packet
carries `loading`. A visit opens with any of these signs, so a lost packet or a sampled
stream loses no stop. It is a stop once the car rolled on to its box, stood there and GT7
then stepped it out again, and ends when the car leaves the lane's speed limit behind. A
spin shows no step, a car put back on the track stands at once and drives off without a
second step, a menu restart drops the lap counter."""
import collections
import math

STAND_MPS = 0.5        # the box shows readings slightly above zero
ROLL_MPS = 3.0         # GT7 rolls the car on to its box at once; after a reset onto the track it stands
STAND_S = 1.0          # the shortest stop, without any service, stands 1.6 s
LANE_EXIT_MPS = 25.0   # the pit lane limit is 80 km/h
VISIT_MAX_S = 180.0
MIN_DRIVEN_M = 500.0   # loading and standing before this is the start of a session
TYRE_STEP_C = 0.3      # GT7 sets all four new tyres to one temperature in one packet
TYRE_SPREAD_C = 0.1
FUEL_RISE_L = 0.05
AWAY_S = 2.0           # off track this long is the menu or a replay
MAX_GAP_S = 2.0
MAX_SPEED_MPS = 120.0
JUMP_M = 30.0          # past what the car can drive; the shortest step into a lane is 80 m
JUMP_GAP_S = 1.0       # after a longer silence a jump says nothing
KICK_MPS = 2.0         # GT7 steps the car out at the lane's limit, faster than it can accelerate
KICK_MPS2 = 15.0
START_MPS = 5.0        # GT7 sets a standing car rolling at the pit entry, past any launch
START_MPS2 = 20.0

Stop = collections.namedtuple("Stop", ["lap", "entry", "exit", "stand_s", "tyres", "fuel_l", "line"])
Stop.__doc__ = """`lap` is the counter at the entry, `entry` and `exit` are packet times, `stand_s`
the longest stand, `line` where the lap counter stepped: 'before' or 'after' the box, or None."""


class _Visit(object):
    __slots__ = ("lap", "entry", "stand", "longest", "stood_at", "tyres", "fuel", "stepped", "rolled", "released")

    def __init__(self, lap, now):
        self.lap = lap
        self.entry = now
        self.stand = 0.0
        self.longest = 0.0
        self.stood_at = None
        self.tyres = False
        self.fuel = 0.0
        self.stepped = None
        self.rolled = False
        self.released = False

    @property
    def stood(self):
        return self.longest >= STAND_S


def _jumped(last, pkt, dt):
    if dt > JUMP_GAP_S or None in (last.pos_x, last.pos_z, pkt.pos_x, pkt.pos_z):
        return False
    return math.hypot(pkt.pos_x - last.pos_x, pkt.pos_z - last.pos_z) > MAX_SPEED_MPS * dt + JUMP_M


def _stepped(last, pkt, dt):
    return pkt.loading or _jumped(last, pkt, dt)


def _set_rolling(last, pkt, dt):
    return last.speed_mps <= STAND_MPS and dt <= JUMP_GAP_S and pkt.speed_mps > START_MPS + START_MPS2 * dt


def _new_tyres(before, now):
    return max(now) - min(now) <= TYRE_SPREAD_C and max(abs(now[i] - before[i]) for i in range(4)) >= TYRE_STEP_C


class Detector(object):
    """Fold packets; `update` returns the finished Stop with the packet that left the lane."""
    __slots__ = ("_last", "_now", "_driven", "_away", "_visit", "rejected")

    def __init__(self):
        self._last = None
        self._now = None
        self._driven = 0.0
        self._away = 0.0
        self._visit = None
        self.rejected = False      # this packet ended a visit whose stand was no stop

    @property
    def in_box(self):
        """From the first stand in the pits until the car left the lane."""
        return self._visit is not None and self._visit.stood

    @property
    def visiting(self):
        """From the first step into the pit lane, before it is known to be a stop."""
        return self._visit is not None

    @property
    def in_lane(self):
        """GT7 rolls the car through the pit lane: a stand now is one in the pits."""
        return self._visit is not None and self._visit.rolled

    @property
    def known(self):
        """It has seen enough of this session to tell a pit stop from any other stand."""
        return self._driven >= MIN_DRIVEN_M

    @property
    def standing(self):
        """The car stands in the pits now, long enough to count."""
        return self._visit is not None and self._visit.stand >= STAND_S

    @property
    def confirmed(self):
        """GT7 stepped the car on after its stand: the visit is a pit stop."""
        return self._visit is not None and self._visit.released

    @property
    def entry_lap(self):
        """The lap in which the car entered the pits, None outside a visit."""
        return None if self._visit is None else self._visit.lap

    def state(self):
        """A JSON-safe copy for `restore`, without the last packet."""
        visit = self._visit
        return {"now": self._now, "driven": self._driven, "away": self._away,
                "visit": None if visit is None else {k: getattr(visit, k) for k in _Visit.__slots__}}

    def restore(self, state, last):
        """Continue from `state()` after the packet `last`."""
        self._last, self._now = last, state["now"]
        self._driven, self._away, visit = state["driven"], state["away"], state["visit"]
        self._visit = None
        if visit is not None:
            self._visit = _Visit(visit["lap"], visit["entry"])
            for k in _Visit.__slots__:
                setattr(self._visit, k, visit[k])

    def update(self, pkt, now):
        last, self._last = self._last, pkt
        before, self._now = self._now, now
        self.rejected = False
        if last is None:
            return None
        dt = max(0.0, now - before)
        if pkt.lap < last.lap or pkt.car_id != last.car_id:
            self._visit, self._driven, self._away = None, 0.0, 0.0
            return None
        self._away = 0.0 if pkt.on_track else self._away + dt
        if self._away >= AWAY_S:
            self._visit = None
            return None
        if pkt.paused:
            return None
        if dt <= MAX_GAP_S:
            self._driven += max(0.0, pkt.speed_mps) * dt
        if self._visit is None and (_stepped(last, pkt, dt) or _set_rolling(last, pkt, dt)) and self._driven >= MIN_DRIVEN_M \
                and last.lap >= 1:
            self._visit = _Visit(last.lap, now)
        visit = self._visit
        if visit is None:
            return None
        if pkt.lap > last.lap:
            visit.stepped = now
        if now - visit.entry > VISIT_MAX_S and pkt.speed_mps > STAND_MPS:
            return self._end(visit, now)
        return self._fold(visit, last, pkt, now, dt)

    def _end(self, visit, now):
        self._visit = None
        self.rejected = visit.stood and not visit.released
        return self._stop(visit, now) if visit.released else None

    def _fold(self, visit, last, pkt, now, dt):
        if visit.stood and (_stepped(last, pkt, dt) or
                            0.0 <= dt <= JUMP_GAP_S and pkt.speed_mps - last.speed_mps > KICK_MPS + KICK_MPS2 * dt):
            visit.released = True
        if pkt.speed_mps >= ROLL_MPS or dt > JUMP_GAP_S:
            visit.rolled = True
        if pkt.speed_mps <= STAND_MPS and visit.rolled:
            visit.stand += dt
            if visit.stand > visit.longest:
                visit.longest, visit.stood_at = visit.stand, now
        else:
            visit.stand = 0.0
        if pkt.speed_mps <= STAND_MPS and _new_tyres(last.tyre_temp, pkt.tyre_temp):
            visit.tyres = True
        visit.fuel += max(0.0, pkt.fuel_level - last.fuel_level)
        if pkt.loading or pkt.speed_mps <= LANE_EXIT_MPS:
            return None
        return self._end(visit, now)

    @staticmethod
    def _stop(visit, now):
        line = None
        if visit.stepped is not None:
            line = "before" if visit.stepped < visit.stood_at else "after"
        return Stop(visit.lap, visit.entry, now, round(visit.longest, 1), visit.tyres,
                    round(visit.fuel, 1) if visit.fuel > FUEL_RISE_L else 0.0, line)
