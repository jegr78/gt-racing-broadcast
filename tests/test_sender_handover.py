#!/usr/bin/env python3
"""Two senders on one device (#1545): a second start hands an event to a running practice
sender, refuses one already in an event, and --stop and --replace end the running one.
Run: python3 tests/test_sender_handover.py"""
import os, socket, sys, threading, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_sender_settings as ts  # noqa: E402

snd, base = ts.snd, ts.base
_CODE = ts._CODE


def _ingest(relay):
    return relay.base + "/console/drive/ingest"


def _second(argv, port):
    """A second main() on this device, against the running sender's dashboard `port`."""
    return snd.main(argv + ["--dashboard-port", str(port), "--no-browser", "--duration", "2"])


@ts._slow_poll
def t_a_second_start_hands_the_event_to_a_running_practice_sender():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=6.0, packets_to=listen)
    try:
        run.token()
        code = _second(["--url", _ingest(relay), "--code", _CODE, "--listen", str(listen)], run.port)
        assert code == 0, f"the handover ends the second start without an error: {code}"
        event = ts._get(run.port, "/settings")[1]["event"]
        assert event and event["joined"], f"the running sender joined the event: {event}"
        out = run.out.getvalue()
        assert "The running sender now sends to the event" in out, out
        assert "http://127.0.0.1:%d/" % run.port in out, "the note names the running sender's dashboard"
    finally:
        code, out = run.finish()
        relay.close()
    assert code == 0, out


@ts._slow_poll
def t_a_handover_names_the_options_the_running_sender_does_not_take():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=5.0, packets_to=listen)
    try:
        run.token()
        code = _second(["--url", _ingest(relay), "--code", _CODE, "--listen", str(listen), "--tui",
                        "--units", "imperial"], run.port)
        assert code == 0
        out = run.out.getvalue()
        assert "--tui" in out and "--units" in out and "--replace" in out, \
            f"the note lists the options left out and how to start with them: {out}"
    finally:
        run.finish()
        relay.close()


@ts._slow_poll
def t_a_second_start_does_not_take_over_a_sender_in_an_event():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(ts._event_argv(relay, listen), seconds=5.0, packets_to=listen)
    try:
        run.token()
        code = _second(["--url", _ingest(relay), "--code", _CODE + "x", "--listen", str(listen)], run.port)
        assert code == 2, f"a sender already in an event is not taken over: {code}"
        out = run.out.getvalue()
        assert "already sends to an event" in out and "--replace" in out, out
        assert run.status()["mode"] == "event", "the running sender goes on"
    finally:
        code, out = run.finish()
        relay.close()


@ts._slow_poll
def t_a_practice_sender_that_joined_an_event_is_not_taken_over_either():
    relay, listen = ts._FakeRelay(), base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=6.0, packets_to=listen)
    try:
        token = run.token()
        st, _ = ts._request("POST", run.port, "/settings", body={"join": ts._cmd(relay)},
                            headers={"X-Sender-Token": token})
        assert st == 200
        code = _second(["--url", _ingest(relay), "--code", _CODE + "x", "--listen", str(listen)], run.port)
        assert code == 2 and "already sends to an event" in run.out.getvalue()
    finally:
        run.finish()
        relay.close()


def t_stop_ends_a_running_sender():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    run.token()
    started = time.monotonic()
    code = snd.main(["--stop", "--dashboard-port", str(run.port)])
    assert code == 0, f"--stop ends with success: {code}"
    run._thread.join(10)
    assert not run._thread.is_alive() and time.monotonic() - started < 10, "the running sender stopped"
    code, out = run.finish()
    assert code == 0 and "stopped" in out, out
    assert snd.main(["--stop", "--dashboard-port", str(run.port)]) == 1, "--stop with nothing running fails"


def t_replace_ends_the_running_sender_and_starts_this_one():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=30.0, packets_to=listen)
    run.token()
    done = {}
    second = threading.Thread(target=lambda: done.update(code=snd.main(
        ["--replace", "--listen", str(listen), "--dashboard-port", str(run.port), "--no-browser",
         "--duration", "3", "--speed-unit", "mph"])), daemon=True)
    second.start()
    run._thread.join(10)
    assert not run._thread.is_alive(), "the running sender stopped for the new one"
    run.until(lambda: (ts._get(run.port, "/status")[1] or {}).get("speed_unit") == "mph",
              "the new sender serving on the same ports")
    second.join(15)
    out = run.finish()[1]
    assert done.get("code") == 0, f"the new sender ran: {done} {out}"


def t_a_busy_port_names_a_running_sender():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=5.0, packets_to=listen)
    try:
        run.token()
        code = _second(["--listen", str(listen)], run.port)
        out = run.out.getvalue()
        assert code == 2 and "A racecast sender already runs on this device" in out, out
        assert "--stop" in out and "--replace" in out, out
    finally:
        run.finish()


def t_a_busy_port_of_another_app_says_so():
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    listen = blocker.getsockname()[1]
    port = ts._free_tcp()
    import io
    old, sys.stdout = sys.stdout, io.StringIO()
    try:
        code = _second(["--listen", str(listen), "--bind", "127.0.0.1"], port)
        out = sys.stdout.getvalue()
    finally:
        sys.stdout = old
        blocker.close()
    assert code == 2 and "another app on this device uses UDP port %d" % listen in out, out
    assert "racecast sender" not in out, "no sender answers on the dashboard port"


def t_the_stop_route_takes_only_this_device_with_the_run_token():
    listen = base._free_udp_port()
    run = ts._Run(["--listen", str(listen)], seconds=3.0, packets_to=listen)
    try:
        token = run.token()
        assert ts._request("POST", run.port, "/quit", headers={"X-Sender-Token": "x" + token})[0] == 403
        assert ts._request("POST", run.port, "/quit", host="evil.example:%d" % run.port,
                           headers={"X-Sender-Token": token})[0] == 403, "a rebound DNS name is refused"
        assert run._thread.is_alive(), "a refused stop leaves the sender running"
    finally:
        run.finish()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
