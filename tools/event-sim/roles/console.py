"""The driver's own PlayStation in a solo POV broadcast: one car whose GT7 packets go to the
relay's UDP telemetry listener, as the console sends them on the driver's network. No page.

Between two sessions the console sits in GT7's menus: it keeps sending, with the on-track
flag cleared, so the relay reads no live session. `session` puts the car on a grid, `start`
drives it, `leave` returns to the menus. With `slot` or `loading`, `session` plays GT7's race
loading: the counter reads -1 for `loading` seconds, then 0 on that grid slot, and the way
from the slot to the line burns fuel. `[event] start_line_m` puts the start line past the
finish line."""
import socket
import struct
import time

import drive
import gt7_crypto
import gt7_telemetry
import telemetry_probe
from roles import Role, StepError, register

ENTRY = "console"
LAPS_S = 900.0           # the longest a `laps` wait may take, unless the step says otherwise
POLL_S = 0.2
LOADING_S = 90.0         # the longest `start` waits for GT7 to load the race
IV_OFFSET = 0x40         # the packet's nonce travels in clear


def in_menus(raw):
    """The encrypted packet `raw` as GT7 sends it outside a session: not on track."""
    kind, plain = gt7_crypto.decrypt_typed(raw)
    if plain is None:
        return raw
    data = bytearray(plain)
    flags = struct.unpack_from("<H", data, gt7_telemetry.OFF_FLAGS)[0]
    struct.pack_into("<H", data, gt7_telemetry.OFF_FLAGS, flags & ~gt7_telemetry.FLAG_ON_TRACK)
    return gt7_crypto.encrypt(bytes(data), kind, iv=struct.unpack_from("<I", raw, IV_OFFSET)[0])


@register
class ConsoleRole(Role):
    """`session` (the car stands on the grid of a new session; slot: its grid slot, loading:
    seconds GT7's counter reads -1 first), `start` (start: standing, the default, or flying;
    it waits until GT7 loaded the race), `laps` (n: returns once the car closed n laps of the session;
    timeout), `pit` (lap, seconds: a stop in that lap; tyres: new ones go on, default true), `leave` (back to GT7's menus) and
    `stop` (the console is switched off)."""
    kind = "console"
    runner_factory = drive.Runner
    socket_factory = socket.socket
    sleep = staticmethod(time.sleep)
    clock = staticmethod(time.monotonic)

    def open(self):
        port = self.ctx.gt7_port
        if not port:
            raise StepError('this run\'s relay reads no GT7 telemetry: [event] profile = "solo-pov" does')
        self.target = ("127.0.0.1", port)
        self.sock = self.socket_factory(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        event = self.ctx.event
        length = float(event.get("track_length_m", drive.DEFAULT_TRACK_M))
        line = self.ctx.track_trace or drive.trace(drive.synthetic_path(length))
        try:
            self.field = drive.Field(line, self._send, seed=int(event.get("seed", 7)), positions=True,
                                     start_line_m=event.get("start_line_m", 0))
        except ValueError as exc:
            raise StepError(f"event.start_line_m: {exc}") from None
        self.car = self.field.add(ENTRY, ["driver"])
        self.field.set_code(ENTRY, 0, ENTRY)
        self.menus, self.sent = True, 0
        self.runner = self.runner_factory(self.field)
        self.runner.start()

    def _send(self, _code, body):
        for raw in telemetry_probe.decode_batch(body):
            self.sock.sendto(in_menus(raw) if self.menus else raw, self.target)
            self.sent += 1

    def _do(self, act):
        if self.runner is None:
            raise StepError("the console is switched off")
        if self.runner.error:
            raise StepError(f"the console stopped sending: {self.runner.error}")
        try:
            with self.runner.lock:
                return act()
        except drive.DriveError as exc:
            raise StepError(str(exc)) from None

    def act_session(self, args):
        """The driver enters a session: the car stands on its grid, on GT7 lap 0."""
        loaded = "slot" in args or "loading" in args

        def enter():
            if not self.menus:
                raise StepError("session: the console is in a session already, `leave` it first")
            if loaded:
                self.field.load(ENTRY, args.get("slot", 1), args.get("loading", 0))
            self.menus = False
        self._do(enter)
        return self.page()

    def act_start(self, args):
        start = args.get("start", "standing")
        if start not in drive.STARTS:
            raise StepError(f"start is {' or '.join(drive.STARTS)}, not {start!r}")

        begin = self.clock()
        while self._do(lambda: not self.menus and self.car.loading > 0):
            if self.clock() - begin >= LOADING_S:
                raise StepError(f"start: GT7 still loads the race after {LOADING_S:g}s")
            self.sleep(POLL_S)

        def go():
            if self.menus or self.car.mode != "grid":
                raise StepError("start: the car stands on no grid, `session` puts it there")
            self.field.flying = start == "flying"
            self.field.start()
        self._do(go)
        return {"start": start}

    def act_laps(self, args):
        n, timeout = args.get("n"), args.get("timeout", LAPS_S)
        if type(n) is not int or n < 1:
            raise StepError(f"laps: n is a whole number of at least 1, not {n!r}")
        if type(timeout) not in (int, float) or timeout <= 0:
            raise StepError(f"laps: timeout is a number of seconds, not {timeout!r}")
        if self._do(lambda: self.menus or self.car.mode == "grid"):
            raise StepError("laps: the car is not driving")
        begin = self.clock()
        # GT7 counts the grid as lap 0, so its counter reads n + 1 once n laps are closed.
        while self._do(lambda: self.car.lap) <= n:
            if self.clock() - begin >= timeout:
                raise StepError(f"laps: the car closed {self.car.lap - 1} of {n} laps within {timeout:g}s")
            self.sleep(POLL_S)
        return self.page()

    def act_pit(self, args):
        lap, seconds = args.get("lap"), args.get("seconds", 8.0)
        if type(lap) is not int or lap < 1:
            raise StepError(f"pit: lap is the GT7 lap of the stop, 1 or more, not {lap!r}")
        if type(seconds) not in (int, float) or not 1 <= seconds <= 120:
            raise StepError(f"pit: seconds is the standing time, 1-120, not {seconds!r}")
        tyres = args.get("tyres", True)
        if type(tyres) is not bool:
            raise StepError(f"pit: tyres is true or false, not {tyres!r}")
        self._do(lambda: self.field.pit(ENTRY, seconds, lap=lap, tyres=tyres))
        return {"lap": lap, "seconds": seconds, "tyres": tyres}

    def act_leave(self, args):
        """The driver leaves the session: the next one's grid waits behind GT7's menus."""
        def leave():
            if self.menus:
                raise StepError("leave: the console is in the menus already")
            self.menus = True
            self.field.race_session()
        self._do(leave)
        return self.page()

    def act_stop(self, args):
        self._off()
        return {"sent": self.sent}

    def _off(self):
        runner, self.runner = self.runner, None
        if runner is None:
            return True
        ended = runner.close()
        self.sock.close()
        return ended

    def page(self):
        return {"lap": self.car.lap, "mode": "menus" if self.menus else self.car.mode, "sent": self.sent,
                "errors": self.field.errors}

    def close(self):
        return [] if self._off() else [("soft", "the console's sender thread did not end")]
