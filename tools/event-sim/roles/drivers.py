"""The drivers of an event: senders that register on the event's invite and post GT7
telemetry through the relay's ingest route, as `racecast-sender.py` does for a real
driver. No page: the `driver` page role shows the registration form for one of them.

`register` only asks (with `now` only some stints; `register_stint` registers a later
one before its lobby); Race Control approves on its desk. The other actions are what
happens on track: `start`, `pit`, `box`, `lobby`, `next_lobby`, `leave_early`, `change`,
`release`, `drop`, `mute`, `unmute`, `rejoin`, `stop`."""
import http.client
import time

import drive
import probes
from roles import Role, StepError, register

UNGAPPED_STEP_S = 1.0    # cars without a gap (lapped) leave after the last, this far apart


@register
class DriversRole(Role):
    """`register` (cars, stints or segment: one invite label such as Qualifying, whose
    qualifying plan registers only the entries the invite offers it, pace: {entry: m/s} on
    top of each car's own, spread: m/s each lap's pace lies around it, at most the default 0.45, fill:
    litres every car takes at a driver change instead of an amount of its own, positions:
    GT7's 0x84 position from the road order, start: standing (default, lap 1 is no valid lap) or
    flying (lap 1 counts), box: before (default) or after the finish line, skip: [{entry, stint}] seats the `driver`
    page registers, now: the stints that register at once), `register_stint` (stint),
    `start` (laps: the race's lap count, at whose end GT7 flags the cars itself), `pit` (entry, seconds), `push` (entry, mps), `box` (order: "race",
    "grid" or a list of entries; leader_first), `release` (gaps), `drop` (entry),
    `mute` (entry: its sender stops while the car drives on, also on the grid), `unmute` (entry: it sends again),
    `rejoin` (entry, seconds), `stop` (entries), `next_lobby` (stint: opens while the current
    lobby still races), `leave_early` (entry: its next car leaves its box before the old car
    stood), `change` (the broadcast switched stints: a driver staying on and a dropped team's next
    car go, the stint moves on). An entry is its
    team label or its grid slot."""
    kind = "drivers"
    client_factory = drive.Client
    runner_factory = drive.Runner

    def open(self):
        self.field = self.runner = self.client = None
        self.registered = 0
        self.waiting = {}        # (entry, 0-based stint) -> its key in ctx.driver_codes
        self.later = {}          # (entry, 0-based stint) -> (grid slot, segment): registers before its lobby

    def saved(self):
        """Drivers that wait or register later, and the field with its cars where they are."""
        doc = {"registered": self.registered,
               "waiting": [[e, s, list(k)] for (e, s), k in self.waiting.items()],
               "later": [[e, s, list(v)] for (e, s), v in self.later.items()]}
        if self.field is not None:
            if self.runner is None:
                doc["field"], doc["running"] = self.field.state(time.monotonic()), False
            else:
                with self.runner.lock:
                    doc["field"], doc["running"] = self.field.state(self.runner.clock()), True
        return doc

    def restore(self, doc):
        """Take back `saved`: a kept field drives on from where it was, posting to this run's relay."""
        self.registered = int(doc["registered"])
        self.waiting = {(e, s): tuple(k) for e, s, k in doc["waiting"]}
        self.later = {(e, s): tuple(v) for e, s, v in doc["later"]}
        if doc.get("field") is None:
            return
        self.client = self.client_factory(self.ctx.url("relay"))
        length = float(self.ctx.event.get("track_length_m", drive.DEFAULT_TRACK_M))
        line = self.ctx.track_trace or drive.trace(drive.synthetic_path(length))
        self.field = drive.Field.from_state(doc["field"], line, self.client.ingest, time.monotonic())
        self.ctx.fields[self.name] = self
        if doc.get("running"):
            self.runner = self.runner_factory(self.field)
            self.runner.start()

    def _field(self):
        if self.field is None:
            raise StepError("the drivers have not registered yet")
        return self.field

    def _entry(self, value):
        cars = self._field().cars
        if type(value) is int and 1 <= value <= len(cars):
            return cars[value - 1].entry
        if not any(c.entry == value for c in cars):
            raise StepError(f"no car {value!r} (the grid: {', '.join(c.entry for c in cars)})")
        return value

    def _name(self, entry, stint):
        """The driver of `entry`: its `[[event.entries]]` driver, else the simulated name of the stint."""
        for e in self.ctx.event.get("entries") or ():
            if e["entry"] == entry:
                return e["driver"]
        return drive.driver_name(entry, stint)

    def _do(self, act, what="act"):
        """One instruction to the field, between two of the runner's ticks."""
        try:
            if self.runner is None:
                return act()
            with self.runner.lock:
                return act()
        except drive.DriveError as exc:
            raise StepError(str(exc)) from None
        except Exception as exc:  # a bug in the field is this step's failure, named as such
            raise StepError(f"the drivers could not {what}: {type(exc).__name__}: {exc}") from None

    def act_register(self, args):
        """Every driver of `stints` (default: all), or of the one `segment`, registers on the invite;
        with `now` (1-based stints) only those, the others with `register_stint` before their lobby."""
        if self.field is not None:
            raise StepError("the drivers registered already")
        event = self.ctx.event
        track = event.get("track")
        if not track:
            raise StepError("the drivers need [event] track")
        invite = self.ctx.event_link("invite")
        self.client = self.client_factory(self.ctx.url("relay"))
        try:
            data = self.client.data(invite)
            entries = list(data.get("entries") or [])[:int(args.get("cars") or drive.MAX_CARS)]
            segments = list(data.get("segments") or [])
            if "segment" in args:
                if args.get("stints") not in (None, 1):
                    raise StepError(f"register: a named segment is one stint, not stints {args['stints']!r}")
                if args["segment"] not in segments:
                    raise StepError(f"the invite has no segment {args['segment']!r} "
                                    f"(it offers {', '.join(segments) or 'none'})")
                segments = [args["segment"]]
                planned = data.get("entry_segments")
                if isinstance(planned, dict):
                    # A qualifying plan offers each entry only its own segments, as the invite page does.
                    entries = [e for e in entries if args["segment"] in (planned.get(e) or ())]
                    if not entries:
                        raise StepError(f"the invite offers {args['segment']} to no entry yet")
            if not entries:
                raise StepError("the invite lists no entries: the roster ([event] cars) is empty")
            stints = int(args.get("stints") or len(segments) or 1)
            skip = self._skips(args.get("skip", []), entries, stints)
            now = args.get("now", list(range(1, stints + 1)))
            if not isinstance(now, list) or not all(type(n) is int and 1 <= n <= stints for n in now):
                raise StepError(f"register: now lists stints 1-{stints}, not {now!r}")
            start = args.get("start", "standing")
            if start not in drive.STARTS:
                raise StepError(f"register: the start is standing or flying, not {start!r}")
            length = float(event.get("track_length_m", drive.DEFAULT_TRACK_M))
            line = self.ctx.track_trace or drive.trace(drive.synthetic_path(length))
            field = drive.Field(line, self.client.ingest,
                                seed=int(event.get("seed", 7)), positions=bool(args.get("positions")),
                                start=start, spread=args.get("spread", drive.LAP_SPREAD_MPS), fill=args.get("fill"),
                                box=args.get("box", "before"), start_line_m=event.get("start_line_m", 0))
            for entry in entries:
                field.add(entry, [self._name(entry, s) for s in range(stints)])
            self._pace(field, args.get("pace", {}))
            for k, entry in enumerate(entries):
                for s in range(stints):
                    segment = segments[s] if s < len(segments) else None
                    if (entry, s) in skip:
                        self.waiting[(entry, s)] = (entry, segment or "")
                        continue
                    if s + 1 not in now:
                        self.later[(entry, s)] = (k, segment)
                        continue
                    field.set_code(entry, s, self.client.register(
                        invite, entry, self._name(entry, s), segment, drive.device_address(k, s)))
                    self.registered += 1
        except (drive.DriveError, ValueError, OSError, http.client.HTTPException) as exc:
            made, self.registered = self.registered, 0
            why = str(exc) if isinstance(exc, (drive.DriveError, ValueError)) else \
                f"the relay did not answer the drivers: {exc}"
            left = f" {made} registrations were already made and stay waiting at the relay." if made else ""
            raise StepError(why + "." + left + " No driver of this role is registered.") from None
        self.field = field
        self.ctx.fields[self.name] = self
        return {"registered": self.registered, "skipped": len(self.waiting), "entries": entries, "stints": stints}

    @staticmethod
    def _pace(field, pace):
        """Add `pace` {entry: m/s, 0.1-5 either way} to those cars' own pace before they drive."""
        if not isinstance(pace, dict):
            raise StepError(f"register: pace is a table of entry = m/s, not {pace!r}")
        for entry, mps in pace.items():
            field.push(entry, mps)

    def act_register_stint(self, args):
        """The drivers of 1-based `stint` that `register` left for later register now."""
        field, stint = self._field(), args.get("stint")
        stints = len(field.cars[0].senders) if field.cars else 0
        if type(stint) is not int or not 1 <= stint <= stints:
            raise StepError(f"register_stint: no stint {stint!r} (stints 1-{stints})")
        seats = [(seat, slot) for seat, slot in self.later.items() if seat[1] == stint - 1]
        if not seats:
            raise StepError(f"stint {stint} registered already")
        made = 0
        try:
            for (entry, s), (k, segment) in seats:
                code = self.client.register(self.ctx.event_link("invite"), entry, self._name(entry, s), segment,
                                            drive.device_address(k, s))
                self._do(lambda e=entry, s=s, c=code: field.set_code(e, s, c), "register")
                del self.later[(entry, s)]
                made += 1
                self.registered += 1
        except (drive.DriveError, ValueError, OSError, http.client.HTTPException) as exc:
            raise StepError(f"stint {stint}: {made} drivers registered, then the relay did not answer: {exc}") from None
        return {"stint": stint, "registered": made}

    @staticmethod
    def _skips(skip, entries, stints):
        """The seats `skip` names as {(entry, 0-based stint)}."""
        if not isinstance(skip, list) or not all(isinstance(s, dict) for s in skip):
            raise StepError("skip is a list of {entry, stint}")
        out = set()
        for seat in skip:
            entry, stint = seat.get("entry"), seat.get("stint", 1)
            if entry not in entries:
                raise StepError(f"skip: no entry {entry!r} on the invite")
            if type(stint) is not int or not 1 <= stint <= stints:
                raise StepError(f"skip: {entry} has no stint {stint!r} (stints 1-{stints})")
            out.add((entry, stint - 1))
        return out

    def _seats_of(self, stint):
        """Give the page-registered seats of 0-based `stint` the code their page showed;
        a seat still without one fails, as its car would send nothing."""
        for (entry, s), key in list(self.waiting.items()):
            code = self.ctx.driver_codes.get(key)
            if code:
                self.field.set_code(entry, s, code)
                del self.waiting[(entry, s)]
            elif s == stint:
                raise drive.DriveError(f"{entry} has no sender code for stint {s + 1}: "
                                       "the driver page has not registered that seat")

    def _registered_for(self, stint):
        """Refuse a 0-based `stint` (past the last counts as the last) whose drivers `register`
        left for later: their cars would drive without a code and send nothing."""
        stints = len(self._field().cars[0].senders) if self._field().cars else 1
        stint = min(stint, stints - 1)
        if any(s == stint for _e, s in self.later):
            raise StepError(f"the stint {stint + 1} drivers have not registered: register_stint first")

    def act_start(self, args):
        """The senders start and the cars leave the grid. With `laps`, the race's lap count, GT7
        shows the chequered flag itself: to the first car that completes them, then to each
        car at its next crossing of the line."""
        field = self._field()
        laps = args.get("laps")
        if laps is not None and (type(laps) is not int or laps < 1):
            raise StepError(f"start: laps is a whole number from 1 (the race's lap count), not {laps!r}")
        self._registered_for(field.stint)
        self._do(lambda: self._seats_of(field.stint), "start")
        if self.runner is None:
            self.runner = self.runner_factory(field)
            self.runner.start()
        self._do(lambda: field.start(laps), "start")
        return {"laps": laps} if laps else None

    def act_pit(self, args):
        entry = self._entry(args.get("entry"))
        self._do(lambda: self._field().pit(entry, float(args.get("seconds", 10))), "pit")

    def _race_rows(self):
        """The relay's race rows of this field's cars, in race order."""
        try:
            status, data = probes.http_json(self.ctx.url("relay"), "/drivers/race")
        except (OSError, http.client.HTTPException) as exc:
            raise StepError(f"the race order: {exc}") from None
        rows = data.get("entries") if status == 200 and isinstance(data, dict) else None
        if not rows:
            raise StepError(f"the relay has no race order (HTTP {status})")
        known = {c.entry for c in self._field().cars}
        return [r for r in rows if r.get("entry") in known]

    def _race_order(self):
        return [r["entry"] for r in self._race_rows()]

    def act_chequer(self, args):
        """The chequered flag: the cars the relay counts finished stop sending at once,
        every other car once it next crosses the line."""
        self._do(lambda: self._field().chequer(), "chequer")    # first, so no crossing slips past
        done = [r["entry"] for r in self._race_rows() if r.get("finished") is True]
        self._do(lambda: self._field().chequer(done), "chequer")
        return {"finished": done}

    def act_box(self, args):
        """Every car drives into its box and waits there for `release`; with `leader_first`
        none enters the pit lane before the first of the order, with `laps` (the lobby's
        lap count) none before the end of its lap `laps - 1`."""
        order = args.get("order", "race")
        leader_first = args.get("leader_first", False)
        if not isinstance(leader_first, bool):
            raise StepError(f"box: leader_first is true or false, not {leader_first!r}")
        laps = args.get("laps")
        if laps is not None and (type(laps) is not int or laps < 1):
            raise StepError(f"box: laps is a whole number from 1 (the lobby's lap count), not {laps!r}")
        if order == "race":
            entries = self._race_order()
        elif order == "grid":
            entries = None
        elif isinstance(order, list):
            entries = [self._entry(e) for e in order]
        else:
            raise StepError("box order is 'race', 'grid' or a list of entries")
        self._do(lambda: self._field().box(entries, leader_first, laps), "box")
        out = {"order": entries or [c.entry for c in self._field().cars]}
        return dict(out, laps=laps) if laps else out

    def act_end_session(self, args):
        """The host ends the race without the cars boxing (a red flag without a lobby crash):
        every running car lines up on the grid of a new session of the same room, its driver
        kept, in `order` ('race', 'grid' or a list). `start` drives them; each boxes at the
        end of lap 1."""
        order = args.get("order", "race")
        if order == "race":
            entries = self._race_order()
        elif order == "grid":
            entries = None
        elif isinstance(order, list):
            entries = [self._entry(e) for e in order]
        else:
            raise StepError("end_session order is 'race', 'grid' or a list of entries")
        self._do(lambda: self._field().end_session(entries), "end the session")
        return {"order": entries or [c.entry for c in self._field().cars]}

    def act_race_session(self, args):
        """GT7 moves the room from qualifying to its race session: every car stands on lap 0
        on a new grid in `order`, 'qualifying' (the relay's qualifying ranking, which GT7 keeps
        as its own result; the relay must still be in qualifying mode, else the moving cars
        would start its race), 'grid' (the relay's starting grid from the qualifying result)
        or a list of entries, and waits for `start`, which is standing. `best_order` is the
        ranking by the laps the cars drove themselves, read before GT7 clears them."""
        order = args.get("order", "qualifying")
        if order == "qualifying":
            try:
                status, data = probes.http_json(self.ctx.url("relay"), "/drivers/race")
            except (OSError, http.client.HTTPException) as exc:
                raise StepError(f"the qualifying ranking: {exc}") from None
            data = data if status == 200 and isinstance(data, dict) else {}
            if data.get("mode") != "qualifying":
                raise StepError(f"the relay is not in qualifying mode (HTTP {status}): switch race mode after this")
            known = {c.entry for c in self._field().cars}
            rows = sorted(data.get("qualifying") or (), key=lambda r: r.get("pos") or 0)
            timed = [r["entry"] for r in rows if r.get("best_ms") and r.get("entry") in known]
            entries = timed + [c.entry for c in self._field().cars if c.entry not in timed]
        elif order == "grid":
            entries = self._grid_order()
        elif isinstance(order, list):
            entries = [self._entry(e) for e in order]
        else:
            raise StepError("race_session order is 'qualifying', 'grid' or a list of entries")
        best = self._do(self._field().best_order, "rank the best laps")
        self._do(lambda: self._field().race_session(entries), "the race session")
        return {"order": [c.entry for c in self._field().cars], "best_order": best}

    def _grid_order(self):
        """The relay's starting grid from the qualifying result, each of its cars in this field."""
        try:
            status, data = probes.http_json(self.ctx.url("relay"), "/drivers/race")
        except (OSError, http.client.HTTPException) as exc:
            raise StepError(f"the starting grid: {exc}") from None
        grid = (data.get("grid") if status == 200 and isinstance(data, dict) else None) or {}
        if grid.get("source") != "qualifying":
            raise StepError(f"the relay has no starting grid from qualifying (HTTP {status}, "
                            f"source {grid.get('source')!r})")
        known = [c.entry for c in self._field().cars]
        order = grid.get("order") or []
        unknown = [e for e in order if e not in known]
        if unknown:
            raise StepError("the starting grid names cars this field lacks: " + ", ".join(map(str, unknown)))
        return list(order)   # race_session lines up the cars the grid lacks behind it

    def act_hold_gap(self, args):
        """From now until the flag `entry` keeps `seconds` behind `behind` and never passes it."""
        seconds = args.get("seconds")
        if type(seconds) not in (int, float):
            raise StepError(f"hold_gap: seconds is a number, not {seconds!r}")
        entry, behind = self._entry(args.get("entry")), self._entry(args.get("behind"))
        self._do(lambda: self._field().hold_gap(entry, behind, seconds), "hold the gap")
        return {"entry": entry, "behind": behind, "seconds": float(seconds)}

    def act_push(self, args):
        """From now until the flag `entry` drives `mps` metres per second faster (slower when negative)."""
        entry, mps = self._entry(args.get("entry")), args.get("mps")
        self._do(lambda: self._field().push(entry, mps), "push")
        return {"entry": entry, "mps": mps}

    def act_crash(self, args):
        """The GT7 lobby crashes: every sending car goes quiet at once."""
        before = sum(1 for c in self._field().cars if c.mode not in ("dropped", "off"))
        self._do(lambda: self._field().crash(), "crash")
        return {"dropped": before}

    def act_restart_lobby(self, args):
        """After a lobby crash the host opens the restart lobby of `stint`: the cars line up
        in the order of `order`, the rows of a race reading from before the crash. A team with
        a DC comes back, a retired team does not. `start` drives them; each boxes at the end
        of lap 1."""
        stint, rows = args.get("stint"), args.get("order")
        if type(stint) is not int or stint < 1:
            raise StepError("restart_lobby needs args.stint, counted from 1")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise StepError("restart_lobby order is the rows of a race reading, e.g. ${before_red.entries}")
        self._registered_for(stint - 1)
        entries = [self._entry(r.get("entry")) for r in rows if r.get("status") != "retired"]
        self._do(lambda: (self._seats_of(stint - 1), self._field().restart_lobby(stint - 1, entries)),
                 "open the restart lobby")
        return {"order": entries}

    def act_next_lobby(self, args):
        """The `stint` lobby opens while the current one races its last laps: the next
        drivers start there, drive lap 1 and wait in the box for their team's car. The teams
        of `rejoin` had a DC: their next driver starts there too and waits for `rejoin`."""
        stint = args.get("stint")
        if type(stint) is not int or stint < 1:
            raise StepError("next_lobby needs args.stint, counted from 1")
        back = args.get("rejoin", [])
        if not isinstance(back, list):
            raise StepError(f"next_lobby: rejoin is a list of entries, not {back!r}")
        back = [self._entry(e) for e in back]
        self._registered_for(stint - 1)
        self._do(lambda: (self._seats_of(stint - 1), self._field().open_next(stint - 1, back)), "open the next lobby")

    def act_leave_early(self, args):
        """The next car of `entry` leaves its box before its team's old car stood."""
        entry = self._entry(args.get("entry"))
        self._do(lambda: self._field().leave_early(entry), "leave early")

    def act_change(self, args):
        """The broadcast switched stints. Each next car goes on its old car's change stop
        alone; this lets a dropped team's next car go."""
        self._do(self._field().allow_change, "allow the change")

    def act_release(self, args):
        """The held cars leave the box; with `gaps` (the rows of a race reading, such as
        race right before a red flag) each leaves its gap after the first; a car without
        a gap, such as a lapped one, leaves after the last in the reading's order; with `go`
        each leaves on its restart GO countdown, which starts at the first car's exit."""
        delays = None
        if args.get("go"):
            delays = self._go_delays()
            self._do(lambda: self._field().release(delays), "release")
            return {"go": delays}
        if "gaps" in args:
            rows = args["gaps"]
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise StepError("release gaps are the rows of a race reading, e.g. ${before_red.entries}")
            known = {c.entry for c in self._field().cars}
            rows = [r for r in rows if r.get("entry") in known]    # a roster entry may have no car
            gaps = {r.get("entry"): float(r["gap_s"]) for r in rows
                    if isinstance(r.get("gap_s"), (int, float)) and not isinstance(r.get("gap_s"), bool)}
            if not gaps:
                raise StepError("the race reading has no gap to release by")
            first = min(gaps.values())
            delays = {entry: gap - first for entry, gap in gaps.items()}
            last = max(delays.values())
            for r in rows:
                if r.get("entry") not in delays:
                    last += UNGAPPED_STEP_S
                    delays[r.get("entry")] = last
        self._do(lambda: self._field().release(delays), "release")
        return None

    def act_drop(self, args):
        entry = self._entry(args.get("entry"))
        self._do(lambda: self._field().drop(entry), "drop")

    def act_mute(self, args):
        entry = self._entry(args.get("entry"))
        self._do(lambda: self._field().mute(entry), "mute")

    def act_unmute(self, args):
        entry = self._entry(args.get("entry"))
        self._do(lambda: self._field().unmute(entry), "unmute")

    def _go_rows(self):
        try:
            status, data = probes.http_json(self.ctx.url("relay"), "/drivers/race")
        except (OSError, http.client.HTTPException) as exc:
            raise StepError(f"the GO countdowns: {exc}") from None
        go = data.get("go") if status == 200 and isinstance(data, dict) else None
        return (go or {}).get("rows") or []

    def _go_delays(self):
        """{entry: seconds} of Race Control's waiting restart GO countdowns."""
        delays = {r["entry"]: float(r.get("seconds") or 0.0) for r in self._go_rows()
                  if r.get("kind") == "restart" and r.get("state") == "pending"}
        if not delays:
            raise StepError("no restart GO countdown waits")
        return delays

    def _go_left(self, entry):
        """Seconds until Race Control's running GO countdown of `entry` reaches zero."""
        row = next((r for r in self._go_rows() if r.get("entry") == entry), None)
        if row is None or row.get("state") != "running":
            raise StepError(f"{entry} has no running GO countdown ({(row or {}).get('state', 'none')})")
        if not isinstance(row.get("left_s"), (int, float)):
            raise StepError(f"{entry}'s GO countdown waits for its reference")
        return max(0.0, float(row["left_s"]))

    def act_rejoin(self, args):
        """The next driver of a DC team, whom `next_lobby` started with the others, leaves its
        box after `seconds`, or with `go` on its running GO countdown's zero."""
        entry = self._entry(args.get("entry"))
        seconds = self._go_left(entry) if args.get("go") else float(args.get("seconds", 5))
        self._do(lambda: self._field().rejoin(entry, seconds), "rejoin")
        return {"seconds": round(seconds, 1)}

    def act_stop(self, args):
        entries = [self._entry(e) for e in args["entries"]] if args.get("entries") else None
        self._do(lambda: self._field().stop(entries), "stop")

    def out_of_box(self, stint):
        """The entries whose car drives with its 1-based `stint` driver, the change done."""
        if self.field is None:
            return []
        return self._do(lambda: [c.entry for c in self.field.cars if c.next is None and c.mode in ("pit_out", "drive")
                                 and c.active == stint - 1], "out of box")

    def page(self):
        if self.field is None:
            return {"registered": 0, "cars": []}
        cars = self._do(self.field.snapshot, "report")
        modes = [c["mode"] for c in cars]
        waiting = [c["next"] for c in cars if c.get("next")]
        finished = self._do(lambda: [c.entry for c in self.field._finish_order], "report")
        return {"registered": self.registered, "cars": cars, "finished": finished, "driving": modes.count("drive"),
                "standing": modes.count("stand"), "sending": sum(1 for c in cars if c["sending"]),
                "next_driving": waiting.count("drive"), "next_standing": waiting.count("stand"),
                "next_waiting": len(waiting), "boxed": self.field.boxed, "ingest_errors": self.field.errors}

    def close(self):
        out = []
        if self.runner is not None and not self.runner.close():
            out.append(("soft", "the drivers' sender thread did not stop in time"))
        if self.runner is not None and getattr(self.runner, "error", ""):
            out.append(("hard", f"the drivers stopped sending: {self.runner.error}"))
        if self.field is not None and self.field.errors:
            out.append(("soft", f"{self.field.errors} telemetry posts were refused or failed"))
        return out
