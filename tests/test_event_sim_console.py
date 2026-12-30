#!/usr/bin/env python3
"""The event simulation's solo POV console: one car's GT7 packets on the relay's UDP
listener, and what the Driver Radio makes of the race the solo-pov scenario drives.
Simulated time, no relay, no network."""
import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(SIM, "fakes"), os.path.join(ROOT, "src", "scripts"), os.path.join(ROOT, "tools")):
    sys.path.insert(0, _p)

import drive  # noqa: E402
import driver_radio_access  # noqa: E402
import driver_radio_service  # noqa: E402
import engine  # noqa: E402
import gt7_crypto  # noqa: E402
import gt7_dash_engine  # noqa: E402
import gt7_telemetry  # noqa: E402
import race_engineer_live  # noqa: E402
import race_setups  # noqa: E402
import roles  # noqa: E402
import scenario  # noqa: E402

drive.PACKETS_PER_TICK = 1   # the cipher is pure Python: one packet a tick keeps this quick
REG = roles.default_registry()
console = roles.console
PORT = 33740
ANSWERS = {"Confirm pit stop?": "yes", "No tyre change seen, confirm?": "changed", "Which compound?": "RH"}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class Relay:
    """The relay's telemetry path behind its UDP listener, and the Driver Radio on it."""

    def __init__(self, home, clock):
        self.clock, self.packets, self.targets = clock, [], set()
        self.telemetry = gt7_telemetry.TelemetryStore(dash=gt7_dash_engine, clock=clock)
        self.live = race_engineer_live.Store(lambda: True, clock=clock, fuel=self.telemetry.fuel, queue_max=8192)
        self.telemetry.engineer = self.live
        self.access = driver_radio_access.Store(home, True)
        self.setups = race_setups.Library()
        self.radio = driver_radio_service.Service(self.access, race_setups.Session(self.setups), self.live.snapshot,
                                                  clock=clock, wall=clock)
        self.closed = False

    def socket(self, *_kind):
        return self

    def bind(self, addr):
        self.bound = addr

    def sendto(self, raw, target):
        self.targets.add(target)
        _kind, plain = gt7_crypto.decrypt_typed(raw)
        assert plain is not None, "the relay decrypts every packet the console sends"
        packet = gt7_telemetry.parse_packet(plain)
        self.packets.append(packet)
        self.telemetry.update(packet, self.clock.t)

    def close(self):
        self.closed = True

    def end(self):
        self.radio.close()
        self.live.close()

    def texts(self):
        return [m["text"] for m in self.radio.history()["messages"]]


class Stepped:
    """Stands in for drive.Runner: the test steps the field on simulated time."""
    error = ""

    def __init__(self, field):
        self.field, self.lock, self.closed = field, threading.Lock(), False

    def start(self):
        pass

    def close(self):
        self.closed = True
        return True


def make(tmp, event=None, port=PORT):
    """(role, relay, tick): an opened console whose packets reach a relay's telemetry path."""
    clock = Clock()
    relay = Relay(tmp, clock)
    ctx = engine.RunContext(urls={}, event=dict({"track_length_m": 2400}, **(event or {})), gt7_port=port)
    role = console.ConsoleRole(ctx, "console")
    role.runner_factory, role.socket_factory, role.clock = Stepped, relay.socket, clock
    asked = []

    def tick(seconds=drive.TICK_S):
        for _ in range(max(1, round(seconds / drive.TICK_S))):
            clock.t += drive.TICK_S
            role.field.step(clock.t, drive.TICK_S)
            assert relay.live.flush(5), "the engineer's worker keeps up"
            relay.radio.refresh(force=True)
            question = relay.radio.history()["question"]
            if question and question["id"] not in asked:   # the driver presses the button a second later
                asked.append(question["id"])
                tick(1.0)
                relay.radio.answer_question(question["id"], ANSWERS[question["text"]])
    role.sleep = tick
    try:
        role.open()
    except roles.StepError:
        relay.end()
        raise
    return role, relay, tick


def fails(fn, *needles):
    try:
        fn()
    except roles.StepError as exc:
        for needle in needles:
            assert needle in str(exc), f"{needle!r} not in {exc}"
        return
    raise AssertionError("a StepError was expected")


def t_a_menu_packet_is_the_same_packet_off_the_track():
    sent = []
    f = drive.Field(drive.trace(drive.synthetic_path(2400.0)), lambda _code, body: sent.append(body), positions=True)
    f.add("Solo", ["Driver"])
    f.set_code("Solo", 0, "x")
    f.step(1.0, drive.TICK_S)
    raw = console.telemetry_probe.decode_batch(sent[0])[0]
    live = gt7_telemetry.parse_packet(gt7_crypto.decrypt_typed(raw)[1])
    kind, plain = gt7_crypto.decrypt_typed(console.in_menus(raw))
    menu = gt7_telemetry.parse_packet(plain)
    assert live.on_track and not menu.on_track, "a menu packet is off the track"
    assert kind == "A" and menu == live._replace(on_track=False, flags=menu.flags), \
        "a menu packet keeps its type, its packet id and every other value"
    assert console.in_menus(b"\0" * 8) == b"\0" * 8, "bytes GT7 never sent go out untouched"


def t_the_console_needs_a_relay_that_reads_gt7():
    with tempfile.TemporaryDirectory() as tmp:
        fails(lambda: make(tmp, port=None), "solo-pov")
        role, relay, tick = make(tmp)
        try:
            _refusals(role, relay, tick)
        finally:
            relay.end()


def _refusals(role, relay, tick):
    tick(1.0)
    assert relay.targets == {("127.0.0.1", PORT)} and relay.bound == ("127.0.0.1", 0), \
        "the console sends to the relay's listener on loopback only"
    assert not any(p.on_track for p in relay.packets), "before a session the console sits in GT7's menus"
    fails(lambda: role.do("start", {}), "stands on no grid")
    fails(lambda: role.do("laps", {"n": 1}), "not driving")
    fails(lambda: role.do("leave", {}), "in the menus already")
    assert role.do("session", {})["mode"] == "grid"
    fails(lambda: role.do("session", {}), "in a session already")
    fails(lambda: role.do("start", {"start": "rolling"}), "standing or flying")
    fails(lambda: role.do("laps", {"n": 0}), "whole number")
    fails(lambda: role.do("pit", {"lap": 0}), "GT7 lap of the stop")
    fails(lambda: role.do("pit", {"lap": 2, "seconds": 500}), "1-120")
    role.do("start", {"start": "flying"})
    fails(lambda: role.do("laps", {"n": 5, "timeout": 20}), "closed 0 of 5 laps within 20s")
    stopped = role.do("stop", {})
    assert stopped["sent"] == len(relay.packets) and relay.closed and role.runner is None
    fails(lambda: role.do("session", {}), "switched off")
    late = role.close()
    assert late == [], "a console already off closes without a finding"


def t_the_scenarios_race_gives_the_radio_its_messages_in_the_products_order():
    with tempfile.TemporaryDirectory() as tmp:
        role, relay, tick = make(tmp)
        try:
            _race(role, relay, tick)
        finally:
            role.close()
            relay.end()


def _race(role, relay, tick):
    role.do("session", {})
    role.do("start", {})
    assert role.do("laps", {"n": 1})["lap"] == 2, "GT7's counter reads 2 once the first lap is closed"
    left = role.do("leave", {})
    assert (left["lap"], left["mode"]) == (0, "menus"), left
    relay.access.update({"expected": 0, "features": {"engineer": {"enabled": True, "agent": None},
                                                     "coach": {"enabled": False, "agent": None}},
                         "announcements": {"lap_updates": True, "race_reports": True, "pit_interview": True}})
    relay.setups.command({"action": "create", "name": "Solo race"})
    relay.setups.command({"action": "save", "values": {"laps": 6, "mandatory_stops": 1}})
    tick(20.0)
    assert relay.texts() == [], f"in GT7's menus the radio says nothing: {relay.texts()}"
    role.do("session", {"slot": 8, "loading": 5})
    tick(4.0)
    assert relay.packets[-1].lap == -1 and relay.texts() == [], "while GT7 loads the race the radio waits"
    tick(15.0)
    assert relay.packets[-1].lap == 0 and relay.texts() == ["Starting P1, 6 laps. Let's go!"], \
        f"the start report comes on the grid: {relay.texts()}"
    role.do("start", {})
    role.do("pit", {"lap": 3, "seconds": 8})
    role.do("laps", {"n": 6})
    tick(4.0)
    messages = relay.radio.history()["messages"]
    assert [m["preset"] for m in messages] == ["lap", "lap", "lap", "interview", "interview", "interview",
                                               "pit_status", "lap", "lap", "lap"], \
        f"solo-pov.toml expects this order: {[(m['preset'], m['text']) for m in messages]}"
    assert [m["kind"] for m in messages] == ["lap"] * 3 + ["question"] * 3 + ["lap"] * 4
    texts = [m["text"] for m in messages]
    for at, parts in enumerate((("Starting P1, 6 laps. Let's go!",),
                                ("Lap 2, P1, last lap was a ", "5 to go", "1 mandatory stop left"),
                                ("Lap 3, P1, last lap was a ", "4 to go", "1 mandatory stop left"),
                                ("Confirm pit stop?",), ("No tyre change seen, confirm?",), ("Which compound?",),
                                ("Copy, now on racing hard. P1, 3 to go",),
                                ("Lap 5, P1, last lap was a ", "2 to go"), ("Lap 6, P1, last lap was a ", "final lap"),
                                ("Started P1, finished P1, best lap: ",))):
        assert all(part in texts[at] for part in parts), f"message {at + 1} is {texts[at]!r}, not {parts}"
    assert [t for t in texts if "mandatory stop left" in t] == texts[1:3], \
        f"after the stop no status asks for it again: {texts}"
    assessment = relay.radio.refresh()["assessment"]
    assert assessment["mandatory"]["stops_done"] == 1 and assessment["completed_laps"] == 6 \
        and assessment["race_finished"], assessment
    fuel = relay.telemetry.fuel()
    assert fuel["laps"] == 6 and 2.5 < fuel["per_lap"] < 2.7, \
        f"solo-pov.toml expects six laps of fuel use, the way from grid slot 8 to the line is none: {fuel}"


def t_a_session_with_a_slot_or_loading_shows_gt7s_counter_before_the_line():
    with tempfile.TemporaryDirectory() as tmp:
        role, relay, tick = make(tmp, event={"start_line_m": 400})
        try:
            fails(lambda: role.do("session", {"slot": 16}), "grid slot")
            fails(lambda: role.do("session", {"loading": 90}), "0-60 s")
            assert role.page()["mode"] == "menus", "a refused session stays in the menus"
            role.do("session", {"slot": 3, "loading": 2})
            assert role.car.odo == 400 - 15.0 - 16.0 * 2, "grid slot 3 behind the start line"
            tick(1.0)
            assert relay.packets[-1].lap == -1 and relay.packets[-1].on_track
            role.do("start", {})
            before = [p.lap for p in relay.packets if p.on_track]
            assert before[-1] == 0 and -1 in before, f"`start` waits until GT7 loaded the race: {before[-3:]}"
            assert role.do("laps", {"n": 1})["lap"] == 2
        finally:
            role.close()
            relay.end()
        fails(lambda: make(tmp, event={"start_line_m": 100}), "start_line_m", "start line")


def t_the_console_runs_only_on_a_profile_whose_relay_reads_gt7():
    def load(event, steps):
        return scenario.from_dict({"event": event, "step": steps}, REG, name="t")
    drive_step = [{"role": "console", "do": "session"}]
    assert load({"profile": "solo-pov"}, drive_step).steps[0].role == "console"
    for event in ({}, {"profile": "solo-commentary"}):
        try:
            load(event, drive_step)
        except scenario.ScenarioError as exc:
            assert "only a solo POV profile reads" in str(exc), exc
        else:
            raise AssertionError(f"{event}: no relay of this profile reads GT7")
    try:
        load({"profile": "solo-pov"}, [{"role": "producer", "do": "relay_restart"}])
    except scenario.ScenarioError as exc:
        assert "GT7's own telemetry port" in str(exc), exc
    else:
        raise AssertionError("a restarted relay would bind GT7's real port")
    load({"profile": "solo-commentary"}, [{"role": "producer", "do": "relay_restart"}])


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
