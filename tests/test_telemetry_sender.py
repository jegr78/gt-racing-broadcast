#!/usr/bin/env python3
"""The driver telemetry sender and the simulated PS5 (#1110), end to end on loopback.
Run: python3 tests/test_telemetry_sender.py"""
import ast, errno, importlib.util, io, json, os, socket, struct, sys, tempfile, threading, time, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import telemetry_probe as tp  # noqa: E402
import gt7_crypto as repo_crypto  # noqa: E402


def _load(name, *rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


snd = _load("racecast_sender", "src", "relay", "racecast-sender.py")
snd.real_settings_path = snd.settings_path   # test_sender_settings checks the real one
_SETTINGS_DIR = tempfile.mkdtemp()
snd.settings_path = lambda: os.path.join(_SETTINGS_DIR, "racecast-sender-settings.json")   # never this machine's
# The tests never follow this machine's proxy: none from the environment, none from the system.
for _k in [k for k in os.environ if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")]:
    del os.environ[_k]
import urllib.request  # noqa: E402
urllib.request.getproxies = urllib.request.getproxies_environment
sim = _load("gt7_sim_ps5", "tools", "gt7-sim-ps5.py")
sys.path.insert(0, os.path.join(ROOT, "tools"))
sync = _load("sync_sender_copies", "tools", "sync-sender-copies.py")


class _Reply:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self, n=-1):
        return self.body


def t_batch_format_matches_the_relay():
    packets = [b"\x01" * 296, b"\x02" * 344]
    assert snd.encode_batch(packets) == tp.encode_batch(packets)
    assert snd.MAX_BATCH <= tp.MAX_BATCH, "the sender must never post more than the relay accepts"
    assert snd.MAX_BATCH == tp.MAX_BATCH, "the relay reads a full batch as a backlog"
    assert snd.BACKLOG <= tp.SENDER_BACKLOG, "the relay dates no backlog older than it knows of"


def t_uploader_follows_the_rate_and_reports_outages_once():
    said, calls = [], []

    def opener(req, timeout):
        calls.append((req.full_url, dict(req.header_items()), req.data))
        if len(calls) in (2, 3):
            raise OSError("offline")
        return _Reply(json.dumps({"ok": True, "rate_hz": 10}).encode())
    up = snd.Uploader("https://h/console/probe/ingest", "KEY", "Car 7", opener=opener, say=said.append)
    up.put(b"p1")
    assert up.post_once() == 0.1 and up.rate_hz == 10, "the relay sets the send rate"
    url, headers, data = calls[0]
    assert url.endswith("?sender=Car%207") and headers["X-probe-key"] == "KEY", (url, headers)
    assert headers["User-agent"].startswith("racecast-sender/"), "a bare Python UA is refused by some hosts"
    assert tp.decode_batch(data) == [b"p1"]
    up.put(b"p2")
    up.post_once(); up.post_once()
    assert up.pending() == 1 and up.stats["post_failed"] == 2, "a failed post keeps its packets"
    assert [s for s in said if s.startswith("upload interrupted")] == ["upload interrupted: cannot reach the relay (offline). Retrying"], said
    up.post_once()
    assert up.pending() == 0 and any(s.startswith("upload works again") for s in said), said
    for i in range(snd.BACKLOG + 5):
        up.put(bytes([i % 256]))
    assert up.pending() == snd.BACKLOG and up.stats["dropped"] == 5, "an outage keeps only the newest packets"


def _recording(d, seconds=3.0, hz=60):
    import gt7_recording
    from test_gt7_telemetry import _packet
    import struct
    w = gt7_recording.RecordingWriter(d, "Solo", "dev", flush_s=0.05)
    t0 = 1_700_000_000.0
    n = int(seconds * hz)
    for i in range(1, n + 1):
        plain = bytearray(_packet(lap=1, speed_mps=40.0))
        struct.pack_into("<i", plain, 0x70, i)
        w.put(t0 + i / hz, "~", bytes(plain) + bytes(0x158 - len(plain)))
    w.close()
    return w.path, n


def _wire_a(pid):
    import struct
    import gt7_crypto
    from test_gt7_telemetry import _packet
    plain = bytearray(_packet())
    struct.pack_into("<i", plain, 0x70, pid)
    return gt7_crypto.encrypt(bytes(plain), "A", iv=pid)


def _udp(port=0):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", port))
    return s


def t_sender_relays_the_simulated_console_through_the_relay_probe():
    import test_console_gate as g
    probe = tp.Probe("probe-key-0123456789")
    srv = g._serve(telemetry_probe_obj=probe)
    url = f"http://127.0.0.1:{srv.server_address[1]}/console/probe/ingest"
    with tempfile.TemporaryDirectory() as d:
        path, n = _recording(d)
        hb = _udp()
        tx = _udp()
        local_app = _udp()
        local_app.settimeout(0.2)
        forwarded = [0]

        def drain():
            while not stop.is_set():
                try:
                    local_app.recvfrom(4096)
                    forwarded[0] += 1
                except OSError:
                    pass  # a timeout: keep reading until the test ends
        up = snd.Uploader(url, probe.key, "Car 7", say=lambda line: None)
        sender = snd.Sender(up, console="127.0.0.1", bind="127.0.0.1", receive_port=0,
                            console_port=hb.getsockname()[1], forward=local_app.getsockname(),
                            say=lambda line: None)
        console = sim.Console(sim.load(path), tx.sendto, reply_port=sender.sock.getsockname()[1])
        stop = threading.Event()

        def answer():
            hb.settimeout(0.2)
            while not stop.is_set():
                try:
                    data, addr = hb.recvfrom(64)
                except OSError:
                    continue
                console.heartbeat(data, addr)
        threading.Thread(target=answer, daemon=True).start()
        threading.Thread(target=drain, daemon=True).start()
        threading.Thread(target=up.run, args=(stop,), daemon=True).start()
        sender_stop = threading.Event()
        runner = threading.Thread(target=sender.run, args=(sender_stop, 8.0), daemon=True)
        runner.start()
        deadline = time.monotonic() + 3
        while not console.receivers and time.monotonic() < deadline:
            time.sleep(0.02)
        assert console.receivers, "the sender must heartbeat the console"
        console.run(stop, speed=3.0)
        deadline = time.monotonic() + 5
        while ((probe.snapshot()["senders"].get("Car 7", {}).get("packets", {}).get("received", 0) < n
                or forwarded[0] < n) and time.monotonic() < deadline):
            time.sleep(0.05)
        stop.set()
        sender_stop.set()
        runner.join(2)
        snap = probe.snapshot()["senders"]["Car 7"]
        srv.shutdown()
        for s in (hb, tx, local_app, sender.sock):
            s.close()
    assert snap["packets"]["received"] == n and snap["packets"]["lost"] == 0, snap["packets"]
    assert snap["kinds"] == {"A": n}, f"the sender asks for format A: {snap['kinds']}"
    assert forwarded[0] == n, f"the forwarder passes every packet to the local app: {forwarded[0]}/{n}"
    assert sender.stats["heartbeats"] >= 1 and snap["sender_stats"]["heartbeats"] >= 1, snap["sender_stats"]


def t_listener_sends_no_heartbeat_and_takes_forwarded_packets():
    posted = []
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: posted.append(req.data) or _Reply(b"{}"))
    said = []
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append)
    port = sender.sock.getsockname()[1]
    other_app = _udp()
    for i in range(3):
        other_app.sendto(bytes([i]) * 296, ("127.0.0.1", port))
    other_app.sendto(b"short", ("127.0.0.1", port))
    sender.run(threading.Event(), duration=0.8)
    up.post_once()
    other_app.close(); sender.sock.close()
    assert sender.stats["heartbeats"] == 0 and not any("heartbeat" in line for line in said), \
        f"listener mode must leave the console to the other app: {said}"
    assert sender.stats["received"] == 3 and len(tp.decode_batch(posted[0])) == 3, sender.stats


def t_interruptions_are_reported_once_per_gap():
    said = []
    clock = [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])
    other = _udp()
    other.sendto(b"\0" * 296, ("127.0.0.1", sender.sock.getsockname()[1]))
    assert sender.receive_once()
    clock[0] = 2.5
    sender.check_quiet(); sender.check_quiet()
    other.sendto(b"\0" * 296, ("127.0.0.1", sender.sock.getsockname()[1]))
    sender.receive_once()
    other.close(); sender.sock.close()
    assert said == ["no packets from the console for 2 s (menu, replay or network?)",
                    "packets again after 2.5 s"], said
    assert sender.stats["interruptions"] == 1


def t_load_tool_reports_what_the_relay_counted():
    import contextlib
    import test_console_gate as g
    load = _load("gt7_probe_load", "tools", "gt7-probe-load.py")
    probe = tp.Probe("probe-key-0123456789")
    probe.ingest("load 01", tp.encode_batch([_wire_a(999)]), None)     # an earlier run
    srv = g._serve(telemetry_probe_obj=probe)
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            assert load.main(["--url", base + "/console/probe/ingest", "--key", probe.key,
                              "--senders", "2", "--duration", "1",
                              "--status", base + "/telemetry/probe", "--reset"]) == 0
    finally:
        srv.shutdown()
    text = out.getvalue()
    report = json.loads(text[text.index("{"):])
    assert report["senders"] == 2 and report["post_failed"] == 0, report
    assert report["relay"]["received"] == report["packets_sent"] > 100, report
    assert report["relay"]["lost"] == 0 and report["latency_ms"]["p50"] > 0, report
    assert report["generated_hz_per_sender"] > 20, f"the report shows the rate it achieved: {report}"


def t_status_line_reports_the_rate_of_the_last_interval():
    said, clock = [], [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])
    stop = threading.Event()

    def receive_once():
        sender.stats["received"] += 6
        clock[0] = round(clock[0] + 0.1, 6)
        if clock[0] > 10.05:
            stop.set()
        return True
    sender.receive_once = receive_once
    sender.run(stop)
    sender.sock.close()
    status = [line for line in said if line.startswith("received")]
    assert len(status) == 1, f"one status line after ten seconds, none at the start: {said}"
    rate = float(status[0].split()[1].rstrip("/s,"))
    assert 59.0 <= rate <= 61.0, f"the status reports the interval's packet rate: {status[0]}"


def t_the_practice_status_line_names_the_received_rate_only():
    said, clock = [], [0.0]
    sender = snd.Sender(snd.NullUploader(), listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])
    stop = threading.Event()

    def receive_once():
        sender.stats["received"] += 6
        clock[0] = round(clock[0] + 0.1, 6)
        if clock[0] > 10.05:
            stop.set()
        return True
    sender.receive_once = receive_once
    sender.run(stop)
    sender.sock.close()
    status = [line for line in said if line.startswith("received")]
    import re
    assert len(status) == 1 and re.fullmatch(r"received \d+\.\d/s", status[0]), \
        f"nothing uploads in practice, so no upload counters: {said}"


def _drain(sock):
    """Every datagram waiting on sock, until a 0.3 s gap."""
    sock.settimeout(0.3)
    got = []
    while True:
        try:
            got.append(sock.recvfrom(4096)[0])
        except OSError:
            return got


class _Sink:
    def __init__(self):
        self.got, self.stats = [], {"posted": 0, "dropped": 0, "post_failed": 0}

    def put(self, data):
        self.got.append(data)


def _closed_port():
    """The discard port: no system hands it out as an ephemeral port, unlike a just closed one."""
    return ("127.0.0.1", 9)


def t_the_sender_forwards_every_packet_to_each_app_and_a_dead_one_stops_nothing():
    apps = [_udp(), _udp()]
    dead = _closed_port()
    sink, said = _Sink(), []
    apps_t = [apps[0].getsockname(), apps[1].getsockname()]
    sender = snd.Sender(sink, listen=0, bind="127.0.0.1",
                        forward=[apps_t[0], dead, apps_t[1]], say=said.append)
    tx = _udp()
    packets = [bytes([n]) * 300 for n in range(5)]
    try:
        for data in packets:
            tx.sendto(data, sender.sock.getsockname())
            assert sender.receive_once(), "the packet arrives"
        got = [_drain(a) for a in apps]
    finally:
        for sock in apps + [tx]:
            sock.close()
        sender.close()
    assert got == [packets, packets], "each app gets every packet byte-identical, in order"
    assert sink.got == packets, "the relay upload gets everything though one app is dead"
    per = sender.forward_stats
    assert [per[t]["sent"] for t in apps_t] == [5, 5] and per[dead]["failed"] >= 1, per
    assert sender.stats["forwarded"] == 10 + per[dead]["sent"], (per, sender.stats)
    assert sum(_target(dead) in line for line in said) == 1, f"a closed app is named once: {said}"


def _target(t):
    return "%s:%d" % t


def t_forward_targets_resolve_once_and_a_bad_or_repeated_one_is_skipped():
    asked, said = [], []

    def resolve(host, port):
        asked.append(host)
        if host == "gone.example":
            raise OSError("name not known")
        return ("127.0.0.1", port)
    real, snd._resolve = snd._resolve, resolve
    try:
        sender = snd.Sender(_Sink(), listen=0, bind="127.0.0.1", say=said.append,
                            forward=[("localhost", 20777), ("127.0.0.1", 20777), ("gone.example", 5300)])
    finally:
        snd._resolve = real
    try:
        assert sender.forward == [("localhost", 20777)], sender.forward
        assert asked == ["localhost", "127.0.0.1", "gone.example"], f"each name is looked up once: {asked}"
        assert any("127.0.0.1:20777 skipped: the same app as localhost:20777" in x for x in said), said
        assert any("gone.example:5300 skipped: name not known" in x for x in said), said
    finally:
        sender.close()


def t_cli_refuses_a_forward_port_out_of_range():
    import argparse
    for bad in ("127.0.0.1:0", "127.0.0.1:207770", "h\u00e9st:20777", "a b:1"):
        try:
            got = snd._hostport(bad)
        except argparse.ArgumentTypeError as exc:
            assert "port 1-65535" in str(exc), exc
        else:
            raise AssertionError(f"--forward {bad} must be refused, not {got}")
    assert snd._hostport(":20777") == ("127.0.0.1", 20777), "no host means this device"


def t_cli_takes_forward_more_than_once():
    seen = {}

    class Refuse(snd.Sender):
        def __init__(self, *_a, forward=None, **_k):
            seen["forward"] = forward
            raise OSError("stop here")
    real, snd.Sender = snd.Sender, Refuse
    try:
        code = snd.main(["--url", "u", "--key", "k", "--name", "n", "--forward", "127.0.0.1:20777",
                         "--forward", "192.0.2.9:33740"])
    finally:
        snd.Sender = real
    assert code == 2 and seen["forward"] == [("127.0.0.1", 20777), ("192.0.2.9", 33740)], seen


def t_cli_resolves_console_once_and_refuses_a_name_that_does_not_resolve():
    seen = {}

    class Refuse(snd.Sender):
        def __init__(self, *_a, console=None, **_k):
            seen["console"] = console
            raise OSError("stop here")
    names = {"ps5.lan": "192.0.2.20", "192.0.2.020": "192.0.2.16"}
    real_lookup = snd.socket.getaddrinfo

    def lookup(host, port, family=0, *rest):
        if host in names:
            return [(snd.socket.AF_INET, snd.socket.SOCK_DGRAM, 17, "", (names[host], port or 0))]
        if host == "nowhere.invalid":
            raise snd.socket.gaierror(-2, "Name or service not known")
        return real_lookup(host, port, family, *rest)
    real, snd.Sender, snd.socket.getaddrinfo = snd.Sender, Refuse, lookup
    err, old = io.StringIO(), sys.stderr
    try:
        for given, want in (("ps5.lan", "192.0.2.20"), ("192.0.2.020", "192.0.2.16")):
            code = snd.main(["--url", "u", "--key", "k", "--name", "n", "--console", given])
            assert code == 2 and seen["console"] == want, \
                f"--console {given} reaches the sender as the address packets come from: {seen}"
        sys.stderr = err
        try:
            snd.main(["--url", "u", "--key", "k", "--name", "n", "--console", "nowhere.invalid"])
        except SystemExit as exc:
            assert exc.code == 2, exc.code
        else:
            raise AssertionError("a --console that does not resolve must be refused at start")
    finally:
        snd.Sender, snd.socket.getaddrinfo, sys.stderr = real, real_lookup, old
    text = err.getvalue()
    assert "--console" in text and "nowhere.invalid" in text and text.isascii(), \
        f"the refusal names the option and the value: {text}"


def t_cli_refuses_listen_with_forward_and_bad_names():
    out = io.StringIO()
    old = sys.stderr
    sys.stderr = out
    try:
        snd.main(["--url", "u", "--key", "k", "--name", "n", "--listen", "1", "--forward", "h:2"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("--listen with --forward must be refused")
    finally:
        sys.stderr = old
    assert "do not combine" in out.getvalue(), out.getvalue()


def t_the_default_bind_is_one_interface_never_all():
    assert snd.default_bind(listen=5000) == "127.0.0.1", "listen mode receives from this device only"
    assert snd.default_bind(console="127.0.0.1") == "127.0.0.1", "the interface that reaches the console"
    found = snd.default_bind()
    assert found is None or (found != "0.0.0.0" and socket.inet_aton(found)), found
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None)
    sender = snd.Sender(up, console="127.0.0.1", receive_port=0, say=lambda line: None)
    try:
        assert sender.sock.getsockname()[0] == "127.0.0.1", sender.sock.getsockname()
    finally:
        sender.sock.close()


def t_an_invite_code_authenticates_and_a_quiet_console_keeps_the_slot():
    import urllib.error
    calls, clock, said = [], [0.0], []

    def opener(req, timeout):
        calls.append((req.full_url, dict(req.header_items()), req.data))
        if len(calls) == 3:
            raise urllib.error.HTTPError(req.full_url, 409, "Conflict", {}, None)
        return _Reply(b'{"ok": true}')
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:abc.def", opener=opener,
                      say=said.append, clock=lambda: clock[0])
    up.put(b"p1")
    up.post_once()
    url, headers, data = calls[0]
    assert url == "https://h/console/drive/ingest" and headers["X-driver-code"] == "D1:abc.def", (url, headers)
    assert "X-probe-key" not in headers and tp.decode_batch(data) == [b"p1"]
    clock[0] = snd.KEEPALIVE_S - 1
    up.post_once()
    assert len(calls) == 1, "no empty post while packets flow or the console was quiet only briefly"
    clock[0] = 1 + snd.KEEPALIVE_S
    up.post_once()
    assert len(calls) == 2 and tp.decode_batch(calls[1][2]) == [], "a keepalive is an empty batch"
    clock[0] = 2 * snd.KEEPALIVE_S + 2
    assert up.post_once() == snd.REFUSED_WAIT_S
    assert said and "Someone else sends for this entry" in said[-1], said


def t_cli_takes_a_code_or_the_probe_key_and_name_never_both():
    quick = ["--listen", "0", "--bind", "127.0.0.1", "--duration", "0"]
    for argv, text in ((["--url", "http://127.0.0.1:9/i", "--code", "D1:a.b", "--name", "n"] + quick,
                        "leave out --key and --name"),
                       (["--url", "http://127.0.0.1:9/i"] + quick, "pass --code from the invite page")):
        err = io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            snd.main(argv)
        except SystemExit as exc:
            assert exc.code == 2, argv
        else:
            raise AssertionError(f"{argv} must be refused")
        finally:
            sys.stderr = old
        assert text in err.getvalue(), (argv, err.getvalue())


def t_cli_help_is_ascii():
    out = io.StringIO()
    old = sys.stdout
    sys.stdout = out
    try:
        snd.main(["--help"])
    except SystemExit:
        pass  # argparse exits after printing the help
    finally:
        sys.stdout = old
    assert "--forward" in out.getvalue() and out.getvalue().isascii(), out.getvalue()


def t_names_the_relay_refuses_are_refused_at_start():
    for bad in ("Car #7", "J\u00f6rg", "x" * 33):
        err = io.StringIO()
        old = sys.stderr
        sys.stderr = err
        try:
            snd.main(["--url", "http://127.0.0.1:9/ingest", "--key", "k", "--name", bad,
                      "--listen", "0", "--bind", "127.0.0.1", "--duration", "0"])
        except SystemExit as exc:
            assert exc.code == 2, bad
        else:
            raise AssertionError(f"{bad!r} must be refused before any post")
        finally:
            sys.stderr = old
        assert "--name takes" in err.getvalue(), err.getvalue()
        assert not snd.NAME.match(bad) and not tp._NAME.match(bad), "the sender and relay rules must agree"


def t_packets_queued_during_a_post_are_never_lost_or_sent_twice():
    posted = []
    up = None

    def opener(req, timeout):
        packets = tp.decode_batch(req.data)
        posted.append(packets)
        if len(posted) == 1:             # the queue overflows while this post is in flight
            for i in range(60):
                up.put(b"new%03d" % i)
        return _Reply(b"{}")
    up = snd.Uploader("http://x/ingest", "K", "L", opener=opener, say=lambda line: None)
    for i in range(snd.BACKLOG):
        up.put(b"old%03d" % i)
    while up.pending():
        up.post_once()
    flat = [p for batch in posted for p in batch]
    assert len(flat) == len(set(flat)), "a packet was posted twice"
    assert flat[-60:] == [b"new%03d" % i for i in range(60)], "packets queued during a post were lost"
    assert len(flat) == snd.BACKLOG + 60 and up.stats["dropped"] == 0, \
        f"evicted packets of a delivered post are not dropped: {len(flat)} {up.stats}"


def t_packets_evicted_during_a_failed_post_count_as_dropped():
    up = None

    def opener(req, timeout):
        for i in range(10):
            up.put(b"new%03d" % i)
        raise OSError("offline")
    up = snd.Uploader("http://x/ingest", "K", "L", opener=opener, say=lambda line: None)
    for i in range(snd.BACKLOG):
        up.put(b"old%03d" % i)
    up.post_once()
    assert up.stats["dropped"] == 10 and up.pending() == snd.BACKLOG, up.stats


def t_refused_posts_drop_or_wait_instead_of_retrying_forever():
    import urllib.error
    said, codes = [], [400, 403, 403]

    def opener(req, timeout):
        code = codes.pop(0) if codes else 200
        if code != 200:
            raise urllib.error.HTTPError(req.full_url, code, "x", {}, None)
        return _Reply(b"{}")
    up = snd.Uploader("http://x/ingest", "K", "L", opener=opener, say=said.append)
    up.put(b"bad batch")
    assert up.post_once() == 0.05 and up.pending() == 0 and up.stats["rejected"] == 1, \
        "a batch the relay refuses (400) is dropped, not retried"
    up.put(b"p")
    assert up.post_once() == snd.REFUSED_WAIT_S and up.post_once() == snd.REFUSED_WAIT_S, \
        "a refused key waits a minute between tries"
    assert sum("Register again on the invite page" in line for line in said) == 2, said
    assert up.post_once() == 0.05 and up.pending() == 0


def t_a_sender_waits_while_driver_telemetry_is_off_and_goes_on_after():
    import urllib.error
    said, codes = [], [503, 503]

    def opener(req, timeout):
        code = codes.pop(0) if codes else 200
        if code != 200:
            raise urllib.error.HTTPError(req.full_url, code, "driver telemetry is off for this event", {}, None)
        return _Reply(b"{}")
    up = snd.Uploader("http://x/ingest", code="D1:a.b", opener=opener, say=said.append)
    up.put(b"p")
    assert up.post_once() == snd.REFUSED_WAIT_S and up.post_once() == snd.REFUSED_WAIT_S, \
        "a switched-off event is tried again once a minute"
    assert up.ended is None, "the code still works once the switch is on again"
    assert up.post_once() != snd.REFUSED_WAIT_S and up.pending() == 0, "the queued data goes out"


def t_an_outdated_sender_tells_the_driver_once():
    import driver_ingest
    assert snd.PROTOCOL == driver_ingest.SENDER_PROTOCOL, "the relay announces the sender it ships"
    said, told = [], []
    up = snd.Uploader("http://x/ingest", code="D1:a.b", say=said.append, tell=told.append,
                      opener=lambda req, timeout: _Reply(b'{"ok": true, "sender": %d}' % (snd.PROTOCOL + 1)))
    for _ in range(3):
        up.put(b"p")
        up.post_once()
    assert sum("newer racecast-sender" in line for line in told) == 1, told
    current = snd.Uploader("http://x/ingest", code="D1:a.b", say=said.append, tell=told.append,
                           opener=lambda req, timeout: _Reply(b'{"ok": true, "sender": %d}' % snd.PROTOCOL))
    current.put(b"p")
    current.post_once()
    assert sum("newer racecast-sender" in line for line in told) == 1, "the current sender says nothing"


def t_a_refused_keepalive_keeps_a_packet_queued_during_its_post():
    import urllib.error
    clock, up = [0.0], None

    def opener(req, timeout):
        up.put(b"late")
        raise urllib.error.HTTPError(req.full_url, 400, "x", {}, None)
    up = snd.Uploader("http://x/ingest", "K", "L", opener=opener, say=lambda line: None,
                      clock=lambda: clock[0])
    clock[0] = snd.KEEPALIVE_S + 1
    try:
        up.post_once()
    except TypeError as exc:
        raise AssertionError(f"a refused empty keepalive must not touch the queue: {exc!r}") from None
    assert up.pending() == 1 and up.stats["rejected"] == 0, \
        f"the packet queued during a refused keepalive stays queued: {up.pending()} {up.stats}"


def t_an_unexpected_post_error_does_not_end_the_poster():
    said, calls, waits = [], [], []

    class Stop:
        def is_set(self):
            return len(calls) >= 4

        def wait(self, s):
            waits.append(s)

    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"), say=said.append)

    def post_once():
        calls.append(1)
        if len(calls) <= 2:
            raise RuntimeError("boom")
        return 0.05
    up.post_once = post_once
    up.run(Stop())
    assert len(calls) == 4, f"the poster keeps posting after an unexpected error: {calls}"
    assert sum("boom" in line for line in said) == 1, f"the error is reported once: {said}"
    assert waits[0] > 0.05, f"the poster backs off after an unexpected error: {waits}"


def t_a_pending_code_waits_quietly_and_announces_the_approval():
    import io
    import urllib.error
    said, replies = [], [423, 423, 423, 200]

    def opener(req, timeout):
        code = replies.pop(0)
        if code != 200:
            body = io.BytesIO(json.dumps({"ok": False, "pending": True,
                                          "error": "waiting for approval by Race Control"}).encode())
            raise urllib.error.HTTPError(req.full_url, code, "Locked", {}, body)
        return _Reply(b'{"ok": true}')
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:abc.def", opener=opener, say=said.append)
    for _ in range(3):
        up.put(b"p")
        assert up.post_once() == snd.PENDING_WAIT_S, "a pending code is asked again every few seconds"
    assert up.pending() == 0 and up.stats["dropped"] == 0 and up.stats["post_failed"] == 0, \
        ("packets the relay will not take are no upload failure", up.stats)
    assert len(said) == 1 and "waiting for approval by Race Control" in said[0], said
    assert all(ord(ch) < 128 for ch in said[0]), "the console text stays ASCII"
    up.put(b"p")
    up.post_once()
    assert len(said) == 2 and "approved" in said[1], said


def t_a_dropped_registration_stops_the_sender_once():
    import io
    import threading
    import urllib.error
    said, calls = [], []

    def opener(req, timeout):
        calls.append(1)
        body = io.BytesIO(json.dumps({"error": "your registration was dropped: register again on the invite page"}).encode())
        raise urllib.error.HTTPError(req.full_url, 410, "Gone", {}, body)
    up = snd.Uploader("https://h/console/drive/ingest", code="D1:abc.def", opener=opener, say=said.append)
    up.put(b"p")
    stop = threading.Event()
    up.run(stop)
    assert stop.is_set() and len(calls) == 1, "a code the relay dropped is never tried again"
    assert len(said) == 1 and "register again" in said[0], said


def t_receiver_survives_windows_udp_errors_and_skips_oversized_packets():
    class Sock:
        def __init__(self, events):
            self.events = events

        def recvfrom(self, n):
            event = self.events.pop(0)
            if isinstance(event, BaseException):
                raise event
            return event, ("10.0.0.5", 1)
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=lambda line: None)
    sender.sock.close()
    win = OSError("message too long")
    win.winerror = 10040
    sender.sock = Sock([ConnectionResetError(10054, "reset"), win, b"\0" * 600, b"\0" * 296])
    assert [sender.receive_once() for _ in range(4)] == [False, False, False, True]
    assert sender.stats["oversized"] == 2 and up.pending() == 1, sender.stats



def t_a_socket_the_system_took_away_opens_again_on_the_same_port():
    class Taken:
        closed = False

        def recvfrom(self, n):
            raise OSError(errno.ENOTCONN, "Socket is not connected")   # iOS after a suspended app

        def close(self):
            Taken.closed = True
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    said = []
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append)
    port = sender.sock.getsockname()[1]
    sender.sock.close()
    sender.sock = Taken()
    assert sender.receive_once() is False, "a lost socket costs one round, not the sender"
    assert Taken.closed, "the lost socket is closed before a new one opens"
    tx = _udp()
    try:
        assert sender.sock.getsockname() == ("127.0.0.1", port), "the new socket listens where the old one did"
        tx.sendto(b"\0" * 296, ("127.0.0.1", port))
        assert sender.receive_once(), "the new socket receives"
    finally:
        tx.close()
        sender.close()
    assert any("opened it again" in x for x in said), said


def t_the_stop_keys_name_the_dashboards_stop_on_an_iphone():
    assert snd.stop_keys(platform="linux", machine="x86_64") == "press Ctrl+C"
    for platform, machine in (("ios", ""), ("darwin", "iPhone15,2"), ("darwin", "iPad13,1")):
        keys = snd.stop_keys(platform=platform, machine=machine)
        assert "Stop sender" in keys and "^" not in keys and keys.isascii(), \
            f"a-Shell's Ctrl+C may leave the sender running: name the dashboard's Stop ({platform}, {machine}): {keys}"
        tui = snd.stop_keys(platform=platform, machine=machine, page=False)
        assert "^" in tui and "then c" in tui, f"without the page only a-Shell's control button stops it: {tui}"

def t_a_stuck_sender_gets_one_plain_step():
    desk = snd.fresh_start(platform="linux", machine="x86_64")
    assert "window" in desk and "--" not in desk and desk.isascii(), desk
    for platform, machine in (("ios", ""), ("darwin", "iPhone15,2")):
        phone = snd.fresh_start(platform=platform, machine=machine)
        assert "a-Shell" in phone and "app switcher" in phone and "--" not in phone, phone

def t_a_closed_sender_never_opens_its_socket_again():
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=lambda line: None)
    sender.close()
    try:
        sender.receive_once()
    except OSError:
        pass  # a closed sender may fail its last read
    assert sender.sock.fileno() == -1, "close() is final: no socket opens after it"

def t_a_failed_search_tells_the_driver_to_name_the_console():
    class Sock:
        def sendto(self, data, addr):
            raise OSError(65, "No route to host")
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    said = []
    searching = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)
    pinned = snd.Sender(up, console="10.0.0.9", bind="127.0.0.1", receive_port=0, say=said.append)
    for s in (searching, pinned):
        s.sock.close()
        s.sock = Sock()
    searching.heartbeat()
    assert "--console <PlayStation IP>" in said[-1], f"a failed search must name the fix: {said}"
    searching.heartbeat()
    assert sum("--console" in line for line in said) == 1, f"the hint shows once: {said}"
    pinned.heartbeat()
    assert "--console" not in said[-1], f"a sender that has --console needs no hint: {said}"


class _NoBroadcast:
    """A socket on a network that refuses the broadcast, as iOS does, and takes unicast."""

    def __init__(self, refuse=("255.255.255.255",)):
        self.sent, self.refused, self.refuse = [], [], refuse

    def sendto(self, data, addr):
        if addr[0] in self.refuse or "*" in self.refuse:
            self.refused.append(addr[0])
            raise OSError(65, "No route to host")
        self.sent.append(addr)

    def close(self):
        pass


def t_without_a_broadcast_the_search_heartbeats_every_address_of_the_network():
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    said = []
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)
    sender.sock.close()
    sender.bind_addr = "192.168.178.129"
    sender.sock = _NoBroadcast()
    sender.heartbeat()
    targets = [a for a, _port in sender.sock.sent]
    assert len(targets) == 253 and "192.168.178.129" not in targets and "192.168.178.58" in targets, \
        f"one heartbeat to each other address of the /24: {len(targets)}"
    assert {p for _a, p in sender.sock.sent} == {snd.CONSOLE_PORT}
    assert sender.stats["heartbeats"] == 1 and sender.heartbeat_failed == 0, sender.stats
    assert "address by address" in said[-1] and "--console" not in " ".join(said), said
    sender.sock.sent.clear()
    sender.heartbeat()
    assert len(sender.sock.sent) == 253 and sender.sock.refused == ["255.255.255.255"] * 2, \
        f"each round tries the broadcast first, so a short network drop never ends it: {sender.sock.refused}"
    assert sum("address by address" in line for line in said) == 1, f"the search is announced once: {said}"
    sender.console = "192.168.178.58"
    sender.sock.sent.clear()
    sender.heartbeat()
    assert sender.sock.sent == [("192.168.178.58", snd.CONSOLE_PORT)], "a found console gets the only heartbeat"
    sender.sock.refuse = ()
    sender.console = None
    sender.sock.sent.clear()
    sender.heartbeat()
    assert sender.sock.sent == [("255.255.255.255", snd.CONSOLE_PORT)], \
        "a search after the network came back uses the broadcast again"
    sender.sock.refuse = ("255.255.255.255",)
    clock = [0.0]
    sender.clock = lambda: clock[0]
    sender.console, sender._last_rx = "192.168.178.58", 0.0
    clock[0] = snd.RELATCH_S
    sender.check_relatch()
    sender.sock.sent.clear()
    sender.heartbeat()
    assert len(sender.sock.sent) == 253, "a console silent for RELATCH_S is searched again address by address"


def t_a_sender_bound_to_no_network_address_names_the_console_option():
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    for bind in ("0.0.0.0", "127.0.0.1"):
        said = []
        sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)
        sender.sock.close()
        sender.bind_addr = bind
        sender.sock = _NoBroadcast()
        sender.heartbeat()
        assert sender.sock.sent == [] and sender.heartbeat_failed == 1, (bind, sender.sock.sent)
        assert "--console <PlayStation IP>" in said[-1], f"{bind}: the fix is named: {said}"


def t_a_search_that_reaches_no_address_names_the_console_option_once():
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    said = []
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)
    sender.sock.close()
    sender.bind_addr = "10.0.0.7"
    sender.sock = _NoBroadcast(refuse=("*",))
    sender.heartbeat()
    sender.heartbeat()
    assert sender.heartbeat_failed == 2 and sender.stats["heartbeats"] == 0, sender.stats
    assert sum("--console <PlayStation IP>" in line for line in said) == 1, f"the fix is named once: {said}"


def _blocked_mac_sender(errno_=65, console=None, on_mac=True):
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    told = []
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=lambda line: None, tell=told.append)
    sender.sock.close()
    sender.bind_addr, sender.console, sender.on_mac = "10.0.0.7", console, on_mac
    sock = _NoBroadcast(refuse=("*",))
    sock.sendto = lambda data, addr: (_ for _ in ()).throw(OSError(errno_, "No route to host"))
    sender.sock = sock
    return sender, told


def t_on_a_mac_a_blocked_local_network_is_named_once_with_the_setting():
    for console in (None, "10.0.0.9"):
        sender, told = _blocked_mac_sender(console=console)
        sender.heartbeat()
        sender.heartbeat()
        named = [line for line in told if "Local Network" in line]
        assert len(named) == 1 and "Privacy & Security" in named[0] and "restart the Mac" in named[0], \
            f"console={console}: told once: {told}"
        assert "Local Network" in sender.link_view().get("hint", ""), sender.link_view()


def t_the_local_network_hint_needs_a_mac_and_no_route_to_host():
    for errno_, on_mac in ((65, False), (61, True)):
        sender, told = _blocked_mac_sender(errno_=errno_, on_mac=on_mac)
        sender.heartbeat()
        assert not any("Local Network" in line for line in told), (errno_, on_mac, told)
        assert "hint" not in sender.link_view(), (errno_, on_mac, sender.link_view())


class _MacBlocked(_NoBroadcast):
    """macOS without the Local Network setting: the broadcast and most addresses refuse, a few
    (the Mac's own, a host it already talks to) take the heartbeat."""

    def __init__(self, blocked=True):
        super().__init__(refuse=("*",) if blocked else ())
        self.open = ("10.0.0.7", "10.0.0.38")

    def sendto(self, data, addr):
        if addr[0] in self.open:
            self.sent.append(addr)
            return
        super().sendto(data, addr)


def _searching_sender(sock, on_mac=True):
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    told = []
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=lambda line: None, tell=told.append)
    sender.sock.close()
    sender.bind_addr, sender.on_mac, sender.sock = "10.0.0.7", on_mac, sock
    return sender, told


def t_a_mac_whose_search_reaches_a_few_addresses_still_names_the_local_network_setting():
    sender, told = _searching_sender(_MacBlocked())
    sender.heartbeat()
    sender.heartbeat()
    sender.not_found()
    assert sum("Local Network" in line for line in told) == 1, f"the blocked setting is named once: {told}"
    assert not any("not found yet" in line for line in told), f"no GT7 advice for a blocked Mac: {told}"
    assert "Local Network" in sender.link_view().get("hint", ""), sender.link_view()


def t_one_refused_broadcast_while_macos_decides_is_no_block():
    sock = _MacBlocked(blocked=False)
    sender, told = _searching_sender(sock)
    sock.refuse = ("255.255.255.255",)
    sender.heartbeat()
    sock.refuse = ()
    sender.heartbeat()
    sock.refuse = ("255.255.255.255",)
    sender.heartbeat()
    assert not any("Local Network" in line for line in told) and "hint" not in sender.link_view(), \
        f"refusals that a working broadcast separates name no setting: {told}"


def t_a_search_on_an_open_network_still_asks_for_a_gt7_session():
    for sock, on_mac in ((_MacBlocked(blocked=False), True), (_MacBlocked(), False)):
        sender, told = _searching_sender(sock, on_mac=on_mac)
        sender.heartbeat()
        sender.not_found()
        assert any("not found yet" in line for line in told) and not any("Local Network" in line for line in told), \
            (on_mac, told)


def t_a_searching_sender_latches_only_on_a_gt7_packet():
    said = []
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)
    peer = _udp()
    try:
        port = sender.sock.getsockname()[1]
        peer.sendto(b"\0" * 296, ("127.0.0.1", port))
        assert sender.receive_once() is False and sender.console is None and up.pending() == 0, \
            f"a datagram that is no GT7 packet neither latches nor uploads: {sender.console} {said}"
        peer.sendto(_wire_a(1), ("127.0.0.1", port))
        assert sender.receive_once() and sender.console == "127.0.0.1", "a GT7 packet latches the console"
    finally:
        peer.close()
        sender.sock.close()


def t_a_discovered_console_is_searched_again_after_silence():
    said, clock = [], [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", opener=lambda r, timeout: _Reply(b"{}"))
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append, clock=lambda: clock[0])
    peer = _udp()
    peer.sendto(_wire_a(1), ("127.0.0.1", sender.sock.getsockname()[1]))
    assert sender.receive_once() and sender.console == "127.0.0.1"
    clock[0] = snd.RELATCH_S
    sender.check_relatch()
    assert sender.console is None and "searching again" in said[-1], said
    pinned = snd.Sender(up, console="10.0.0.9", bind="127.0.0.1", receive_port=0,
                        say=said.append, clock=lambda: clock[0])
    pinned._last_rx = 0.0
    clock[0] = 10 * snd.RELATCH_S
    pinned.check_relatch()
    assert pinned.console == "10.0.0.9", "--console is never searched again"
    for s in (peer, sender.sock, pinned.sock):
        s.close()


def t_simulated_console_keeps_a_receiver_through_a_late_heartbeat_and_lapses_after():
    clock, sent = [0.0], []
    console = sim.Console([], lambda data, addr: sent.append((len(data), addr)),
                          clock=lambda: clock[0], reply_port=7)
    plain = bytes(0x158)
    console.heartbeat(b"A", ("10.0.0.2", 1))
    clock[0] = 10.2                      # the sender's next heartbeat is a little late
    console.emit(plain)
    assert sent == [(296, ("10.0.0.2", 7))], f"no packet may be lost at the heartbeat boundary: {sent}"
    console.heartbeat(b"~", ("10.0.0.2", 1))
    console.emit(plain)
    assert sent[-1][0] == 296, "a running stream keeps its format"
    clock[0] += sim.ALIVE_S + 1
    console.heartbeat(b"~", ("10.0.0.2", 1))
    console.emit(plain)
    assert sent[-1][0] == 344, "after a lapse the console takes the newly requested format"
    console.heartbeat(b"A", ("10.0.0.3", 1))
    clock[0] += sim.ALIVE_S + 1
    console.emit(plain)
    assert len(sent) == 3 and not console.receivers, "a lapsed receiver gets nothing and is forgotten"


class _Relay:
    """A loopback HTTP/1.1 server that counts connections and keeps the batches it
    answered. `script` maps a 1-based request number to what goes wrong with it."""

    def __init__(self, script=None, idle_close=False):
        import socketserver
        from http.server import BaseHTTPRequestHandler
        outer = self
        self.connections, self.requests, self.accepted = 0, 0, []
        self.script, self.idle_close = dict(script or {}), idle_close

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                outer.connections += 1

            def log_message(self, *a):
                pass

            def do_POST(self):
                outer.requests += 1
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fault = outer.script.get(outer.requests)
                if fault == "drop":
                    self.close_connection = True
                    return
                if fault == "garble":
                    self.wfile.write(b"no http here\r\n\r\n")
                    self.close_connection = True
                    return
                if fault == "redirect":
                    page = b"<a href='elsewhere'>moved</a>"
                    self.send_response(302)
                    self.send_header("Location", outer.location)
                    self.send_header("Content-Length", str(len(page)))
                    self.end_headers()
                    self.wfile.write(page)
                    return
                if fault == "stall":
                    time.sleep(1.0)
                    self.close_connection = True
                    return
                outer.accepted.append(tp.decode_batch(body))
                reply = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)
                if outer.idle_close:
                    self.close_connection = True   # closes without saying so, like an idle timeout

        class S(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True
        self.srv = S(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d/console/probe/ingest" % self.srv.server_address[1]
        self.location = self.url
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _uploader(relay):
    return snd.Uploader(relay.url, "K", "L", say=lambda line: None)


def t_the_frozen_mac_sender_finds_the_system_certificates():
    paths = type("Paths", (), {"openssl_cafile": "/build/ssl/cert.pem", "openssl_capath": "/build/ssl/certs"})()
    system = {"/etc/ssl/cert.pem"}
    pick = lambda **kw: snd.ca_bundle(**dict(dict(frozen=True, platform="darwin", env={}, paths=paths,  # noqa: E731
                                                  exists=system.__contains__), **kw))
    assert pick() == "/etc/ssl/cert.pem", "the build machine's OpenSSL paths do not exist on the driver's Mac"
    assert pick(frozen=False) is None, "a Python of its own knows its certificates"
    assert pick(platform="win32") is None, "Windows uses its own store"
    assert pick(env={"SSL_CERT_FILE": "/x.pem"}) is None, "the driver's own setting wins"
    assert pick(exists=lambda p: p in system | {"/build/ssl/cert.pem"}) is None, "working default paths stay"
    assert pick(exists=lambda p: False) is None, "nothing to point at"


def t_posts_reuse_one_connection():
    relay = _Relay()
    try:
        up = _uploader(relay)
        for i in range(5):
            up.put(b"p%d" % i)
            up.post_once()
    finally:
        relay.close()
    assert up.stats["posted"] == 5 and up.stats["post_failed"] == 0, up.stats
    assert relay.connections == 1, f"five posts must share one connection, not {relay.connections}"


def t_a_connection_the_relay_closed_is_opened_again_without_a_failure():
    relay = _Relay(idle_close=True)
    try:
        up = _uploader(relay)
        for i in range(3):
            up.put(b"p%d" % i)
            up.post_once()
    finally:
        relay.close()
    assert up.stats["post_failed"] == 0, f"a closed idle connection is no upload failure: {up.stats}"
    assert relay.accepted == [[b"p0"], [b"p1"], [b"p2"]], relay.accepted


def t_a_dropped_post_is_sent_again_and_delivered_once():
    relay = _Relay(script={2: "drop", 4: "drop", 5: "drop"})
    try:
        up = _uploader(relay)
        up.put(b"p0")
        up.post_once()                      # request 1 opens the connection
        up.put(b"p1")
        up.post_once()                      # request 2 drops on the reused connection, 3 retries
        assert up.stats["post_failed"] == 0 and relay.connections == 2, (up.stats, relay.connections)
        up.put(b"p2")
        up.post_once()                      # 4 drops on the reused one, 5 drops on a fresh one
        assert up.stats["post_failed"] == 1 and up.pending() == 1, \
            f"a drop on a fresh connection is an upload failure and keeps the batch: {up.stats}"
        up.post_once()                      # 6 delivers it
    finally:
        relay.close()
    assert relay.accepted == [[b"p0"], [b"p1"], [b"p2"]], \
        f"every batch arrives once, in order: {relay.accepted}"


def t_a_garbled_reply_is_an_upload_failure():
    relay = _Relay(script={1: "garble"})
    try:
        up = _uploader(relay)
        up.put(b"p0")
        up.post_once()
        up.post_once()
    finally:
        relay.close()
    assert up.stats["post_failed"] == 1 and relay.accepted == [[b"p0"]], (up.stats, relay.accepted)


def t_a_redirect_is_never_followed():
    relay, other = _Relay(script={1: "redirect"}), _Relay()
    relay.location = other.url
    try:
        up = _uploader(relay)
        up.put(b"p0")
        up.post_once()
    finally:
        relay.close()
        other.close()
    assert other.connections == 0, "the sender posts to the relay's host only"
    assert up.stats["post_failed"] == 1 and up.pending() == 1, up.stats


def t_https_checks_the_certificate_and_the_host_name():
    import http.client
    import ssl
    conn = snd.Connection()._new("https", "relay.example", None, 5)
    assert isinstance(conn, http.client.HTTPSConnection) and conn.port == 443
    assert conn._context.verify_mode == ssl.CERT_REQUIRED and conn._context.check_hostname, \
        "the sender never posts telemetry over an unverified TLS connection"
    assert isinstance(snd.Connection()._new("http", "127.0.0.1", 8, 5), http.client.HTTPConnection)


class _ConnectProxy:
    """A loopback CONNECT proxy that counts tunnels and keeps what each one asked for."""

    def __init__(self):
        import socketserver
        outer = self
        self.tunnels, self.auth = [], []

        class H(socketserver.BaseRequestHandler):
            def handle(self):
                f = self.request.makefile("rb")
                target = f.readline().split()[1].decode()
                for line in iter(f.readline, b"\r\n"):
                    if line.lower().startswith(b"proxy-authorization:"):
                        outer.auth.append(line.split(b":", 1)[1].strip().decode())
                outer.tunnels.append(target)
                host, port = target.rsplit(":", 1)
                up = socket.create_connection((host, int(port)))
                self.request.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")

                def back():
                    try:
                        for chunk in iter(lambda: up.recv(65536), b""):
                            self.request.sendall(chunk)
                    except OSError:
                        pass  # the relay closed its side
                    try:
                        self.request.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass  # the client is already gone
                threading.Thread(target=back, daemon=True).start()
                try:
                    for chunk in iter(lambda: f.read1(65536), b""):
                        up.sendall(chunk)
                except OSError:
                    pass  # the client closed its side
                up.close()

        class S(socketserver.ThreadingMixIn, socketserver.TCPServer):
            daemon_threads = True
        self.srv = S(("127.0.0.1", 0), H)
        self.url = "http://user:secret@127.0.0.1:%d" % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def _proxy_env(**values):
    """Replace every proxy variable of the environment; returns the undo."""
    keys = [k for k in os.environ if k.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy")]
    saved = {k: os.environ.pop(k) for k in keys}
    os.environ.update(values)

    def undo():
        for k in values:
            os.environ.pop(k, None)
        os.environ.update(saved)
    return undo


def t_a_proxy_from_the_environment_tunnels_to_the_relay():
    import base64
    relay, proxy = _Relay(), _ConnectProxy()
    undo = _proxy_env(HTTP_PROXY=proxy.url)
    try:
        up = _uploader(relay)
        for i in range(3):
            up.put(b"p%d" % i)
            up.post_once()
    finally:
        undo()
        relay.close()
        proxy.close()
    host_port = relay.url.split("/")[2]
    assert proxy.tunnels == [host_port], f"one CONNECT tunnel to the relay, not {proxy.tunnels}"
    assert proxy.auth == ["Basic " + base64.b64encode(b"user:secret").decode()], proxy.auth
    assert relay.accepted == [[b"p0"], [b"p1"], [b"p2"]] and up.stats["post_failed"] == 0, up.stats


def t_no_proxy_reaches_the_relay_directly():
    relay, proxy = _Relay(), _ConnectProxy()
    undo = _proxy_env(HTTP_PROXY=proxy.url, NO_PROXY="127.0.0.1")
    try:
        up = _uploader(relay)
        up.put(b"p0")
        up.post_once()
    finally:
        undo()
        relay.close()
        proxy.close()
    assert proxy.tunnels == [] and relay.accepted == [[b"p0"]], (proxy.tunnels, relay.accepted)


def t_a_tunnel_still_checks_the_relays_certificate():
    import ssl
    undo = _proxy_env(HTTPS_PROXY="http://127.0.0.1:3128")
    try:
        conn = snd.Connection()._new("https", "relay.example", None, 5)
    finally:
        undo()
    assert (conn.host, conn.port) == ("127.0.0.1", 3128), (conn.host, conn.port)
    assert conn._tunnel_host == "relay.example" and conn._tunnel_port == 443, \
        "TLS runs inside the tunnel and checks the relay's name, not the proxy's"
    assert conn._context.verify_mode == ssl.CERT_REQUIRED and conn._context.check_hostname


def _request(relay, **headers):
    return urllib.request.Request(relay.url, data=tp.encode_batch([b"p"]), method="POST",
                                  headers=dict({"Content-Type": "application/octet-stream"}, **headers))


def t_a_redirect_body_is_read_and_the_connection_kept():
    relay = _Relay(script={2: "redirect"})
    try:
        up = _uploader(relay)
        for i in range(3):
            up.put(b"p%d" % i)
            up.post_once()
    finally:
        relay.close()
    assert relay.connections == 1, f"a refused 302 with a body leaves the connection usable: {relay.connections}"
    assert relay.accepted == [[b"p0"], [b"p1", b"p2"]] and up.stats["post_failed"] == 1, \
        (relay.accepted, up.stats)


def t_a_timeout_is_never_retried():
    relay = _Relay(script={2: "stall"})
    conn = snd.Connection()
    try:
        with conn(_request(relay), timeout=0.3) as resp:
            resp.read()
        try:
            conn(_request(relay), timeout=0.3)
        except TimeoutError:
            pass  # expected: the relay did not answer in time
        else:
            raise AssertionError("a stalled post must time out")
        time.sleep(0.8)
        requests = relay.requests
    finally:
        relay.close()
    assert requests == 2, f"a timed-out post may have arrived: it is not sent again at once ({requests})"
    assert conn._conn is None, "a timed-out connection is not reused"


def t_a_bad_header_leaves_no_half_sent_request_behind():
    relay = _Relay()
    conn = snd.Connection()
    try:
        with conn(_request(relay), timeout=5) as resp:
            resp.read()
        try:
            conn(_request(relay, **{"X-Bad": "a\nb"}), timeout=5)
        except ValueError:
            pass  # expected: http.client refuses the header
        else:
            raise AssertionError("a header with a line break must be refused")
        with conn(_request(relay), timeout=5) as resp:
            resp.read()
    finally:
        relay.close()
    assert len(relay.accepted) == 2, f"the next post goes out on a fresh connection: {relay.accepted}"


def t_a_tls_eof_on_a_reused_connection_is_sent_again_once():
    import ssl

    class Fake:
        def __init__(self, fail):
            self.fail, self.closed = fail, False

        def request(self, *a, **kw):
            if self.fail:
                self.fail -= 1
                raise ssl.SSLEOFError("EOF occurred in violation of protocol")

        def getresponse(self):
            class R:
                status, reason, headers, will_close = 200, "OK", {}, False

                def read(self):
                    return b"{}"
            return R()

        def close(self):
            self.closed = True
    made = []

    class Conn(snd.Connection):
        def _new(self, *a):
            made.append(Fake(fail=0))
            return made[-1]
    conn = Conn()
    req = urllib.request.Request("https://relay.example/x", data=b"RCT1", method="POST")
    conn(req, timeout=5)
    made[0].fail = 1                       # the relay's side ended while the connection idled
    conn(req, timeout=5)
    assert len(made) == 2 and made[0].closed, f"one new connection after a TLS EOF: {len(made)}"


def t_an_ipv6_relay_without_a_port_gets_the_scheme_port():
    conn = snd.Connection()._new("https", "::1", None, 5)
    assert (conn.host, conn.port) == ("::1", 443), (conn.host, conn.port)
    undo = _proxy_env(HTTP_PROXY="http://127.0.0.1:3128")
    try:
        conn = snd.Connection()._new("http", "::1", None, 5)
    finally:
        undo()
    assert (conn._tunnel_host, conn._tunnel_port) == ("::1", 80), (conn._tunnel_host, conn._tunnel_port)


def t_no_proxy_matches_the_host_with_its_port_and_a_proxy_without_port_uses_the_default():
    undo = _proxy_env(HTTPS_PROXY="http://127.0.0.1", NO_PROXY="relay.example:8443")
    try:
        direct = snd.Connection()._new("https", "relay.example", 8443, 5)
        tunnel = snd.Connection()._new("https", "relay.example", 443, 5)
    finally:
        undo()
    assert (direct.host, direct.port) == ("relay.example", 8443), "no_proxy names the host with its port"
    assert (tunnel.host, tunnel.port) == ("127.0.0.1", 443), \
        f"a proxy without a port gets the scheme's port, as urlopen does: {(tunnel.host, tunnel.port)}"


def t_the_shutdown_flush_waits_for_a_poster_that_still_runs():
    class Poster:
        def __init__(self, alive):
            self.alive = alive

        def join(self, timeout=None):
            pass

        def is_alive(self):
            return self.alive
    posted = []
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: posted.append(1) or _Reply(b"{}"))
    up.put(b"p")
    assert snd.flush(up, Poster(alive=True)) is False and posted == [], \
        "a poster still posting: a second post beside it could send the batch twice"
    assert snd.flush(up, Poster(alive=False)) is True and posted == [1] and up.pending() == 0


def _free_udp_port():
    s = _udp()
    port = s.getsockname()[1]
    s.close()
    return port


class _SimConsole:
    """The simulated PS5 on loopback: answers heartbeats and loops a recording to `reply_port`."""

    def __init__(self, path, reply_port):
        self.hb, self.tx = _udp(), _udp()
        self.hb.settimeout(0.2)
        self.console = sim.Console(sim.load(path), self.tx.sendto, reply_port=reply_port)
        self.stop = threading.Event()
        threading.Thread(target=self._answer, daemon=True).start()
        threading.Thread(target=self.console.run, args=(self.stop,), kwargs={"loop": True}, daemon=True).start()

    def _answer(self):
        while not self.stop.is_set():
            try:
                data, addr = self.hb.recvfrom(64)
            except OSError:
                continue
            self.console.heartbeat(data, addr)

    def close(self):
        self.stop.set()
        self.hb.close()
        self.tx.close()


def _check(argv):
    out = io.StringIO()
    old = sys.stdout
    sys.stdout = out
    try:
        code = snd.main(argv)
    finally:
        sys.stdout = old
    return code, out.getvalue()


def t_check_proves_heartbeat_receive_and_a_waiting_code_and_sends_no_telemetry():
    import test_driver_routes as r
    import driver_invite
    srv, port, path, hub = r._serve()
    with tempfile.TemporaryDirectory() as d:
        rec, _n = _recording(d, seconds=1.0)
        rx_port = _free_udp_port()
        ps5 = _SimConsole(rec, rx_port)
        try:
            invite = driver_invite.create(path)["id"]
            st, text, _h = r._register(port, invite, entry="Team A #1", name="Max")
            assert st == 200, text
            pending = json.loads(text)["code"]
            base = ["--url", f"http://127.0.0.1:{port}/console/drive/ingest", "--check", "--duration", "2",
                    "--console", "127.0.0.1", "--bind", "127.0.0.1", "--receive-port", str(rx_port),
                    "--console-port", str(ps5.hb.getsockname()[1])]
            code, out = _check(base + ["--code", pending])
            assert code == 0, f"a waiting code is ready for the session: {out}"
            for part in ("heartbeat: OK", "receive: OK", "relay: OK", "waiting for approval", "RESULT: OK"):
                assert part in out, f"the check prints {part!r}: {out}"
            approved = r._approved(port, path, invite, entry="Team B #2", name="Ann")
            code, out = _check(base + ["--code", approved])
            assert code == 0 and "approved" in out, out
            conns = json.loads(r._req(port, "/drivers/data")[1])["connections"]
            assert all(c["packets"].get("received", 0) == 0 for c in conns), \
                f"a check posts empty batches only, never telemetry into the race: {conns}"
            driver_invite.create(path)                      # the producer renews the invite
            code, out = _check(base + ["--code", approved])
            assert code == 1 and "relay: FAIL" in out and "RESULT: FAIL" in out, out
            assert "Register again" in out, f"a refused code tells the driver what to do: {out}"
        finally:
            ps5.close()
            srv.shutdown()


def t_check_without_a_console_fails_and_names_the_fix():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    silent = _udp()
    said = []
    sender = snd.Sender(up, console="127.0.0.1", bind="127.0.0.1", receive_port=0,
                        console_port=silent.getsockname()[1], say=said.append)
    try:
        code = snd.self_check(sender, up, duration=0.6, say=said.append)
    finally:
        sender.sock.close()
        silent.close()
    text = "\n".join(said)
    assert code == 1 and "receive: FAIL" in text and "RESULT: FAIL" in text, text
    assert "--console" in text and "UDP" in text, f"a check without packets names the console and the firewall: {text}"
    assert "relay: OK" in text, f"the upload verdict stands on its own: {text}"


def t_check_in_listen_mode_skips_the_heartbeat():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    said, clock = [], [0.0]
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])
    other = _udp()
    for _ in range(60):                       # one second of packets, queued once the port is bound
        other.sendto(b"\0" * 296, ("127.0.0.1", sender.sock.getsockname()[1]))
    real = sender.receive_once

    def receive_once():
        got = real()                           # the real socket path, on a clock of 60 packets a second
        clock[0] += 1 / 60
        return got
    sender.receive_once = receive_once
    try:
        code = snd.self_check(sender, up, duration=1.0, say=said.append)
    finally:
        sender.sock.close()
        other.close()
    text = "\n".join(said)
    assert code == 0 and "heartbeat: skipped" in text and "receive: OK 60 packets" in text, \
        f"listen mode: heartbeat skipped, 60 packets at 60/s, check output:\n{text}"
    assert sender.stats["heartbeats"] == 0, "listen mode leaves the console to the other app"
    assert up.pending() == 0, "packets of a check are counted, never queued for upload"


class _RefusedSocket:
    """A forward socket to a closed port whose ICMP error has arrived."""
    def send(self, data):
        raise ConnectionRefusedError(61, "Connection refused")

    def recv(self, size):
        raise BlockingIOError

    def close(self):
        pass


def t_check_reports_each_forward_target_and_fails_on_a_dead_one():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    said, clock = [], [0.0]
    app = _udp()
    app.settimeout(0.2)
    dead = _closed_port()
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", forward=[app.getsockname(), dead],
                        say=said.append, clock=lambda: clock[0])
    other = _udp()
    for _ in range(60):
        other.sendto(b"\0" * 296, ("127.0.0.1", sender.sock.getsockname()[1]))
    real = sender.receive_once
    # Whether a closed port answers with ICMP depends on the host (it did not once on a macOS
    # runner); the kernel path is covered above, here the check's report is the point.
    sender._fwd[dead].close()
    sender._fwd[dead] = _RefusedSocket()

    def receive_once():
        got = real()
        clock[0] += 1 / 60
        return got
    sender.receive_once = receive_once
    try:
        code = snd.self_check(sender, up, duration=1.0, say=said.append)
    finally:
        sender.close()
        other.close()
        app.close()
    line = next((x for x in said if " forward: " in x), "")
    assert code == 1 and "forward: FAIL" in line and "sent 60, failed 0" in line \
        and _target(dead) + " sent" in line and "is the app running" in line, \
        f"the check names each app, a closed one fails it: {said}"
    assert said[-1] == "RESULT: FAIL (forward)", said[-1]


def t_a_closed_app_reported_on_the_receive_counts_as_failed():
    class WindowsUdp:
        """Takes every send and reports the earlier ICMP port unreachable on the receive."""
        def send(self, data):
            return len(data)

        def recv(self, _n):
            raise ConnectionResetError(10054, "forcibly closed")

        def close(self):
            pass  # nothing to release
    said = []
    sender = snd.Sender(_Sink(), listen=0, bind="127.0.0.1", say=said.append)
    target = ("127.0.0.1", 20777)
    sender.forward, sender._fwd = [target], {target: WindowsUdp()}
    sender.forward_stats = {target: {"sent": 0, "failed": 0}}
    tx = _udp()
    try:
        tx.sendto(b"\0" * 296, sender.sock.getsockname())
        assert sender.receive_once()
    finally:
        tx.close()
        sender.close()
    assert sender.forward_stats[target] == {"sent": 0, "failed": 1}, sender.forward_stats
    assert any("127.0.0.1:20777 failed" in x for x in said), said


def t_check_skips_the_forward_part_without_packets():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    said, app = [], _udp()
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", forward=[app.getsockname()], say=said.append)
    try:
        snd.self_check(sender, up, duration=0.3, say=said.append)
    finally:
        app.close()
    assert any("forward: skipped" in x for x in said), f"an untested forward never reads OK: {said}"


def t_sender_stats_carry_the_post_latency_the_relay_keeps():
    headers = []
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: headers.append(dict(req.header_items())) or _Reply(b"{}"))
    up.latencies.extend([0.010, 0.020, 0.030, 0.200])
    up.put(b"p")
    up.post_once()
    stats = json.loads(headers[0]["X-sender-stats"])
    assert stats["post_ms_p50"] == 30 and stats["post_ms_p95"] == 200, stats
    probe = tp.Probe("k")
    probe.ingest("L", tp.encode_batch([]), stats)
    kept = probe.snapshot()["senders"]["L"]["sender_stats"]
    assert kept["post_ms_p50"] == 30 and kept["post_ms_p95"] == 200, f"the relay keeps the latency: {kept}"


def t_a_full_length_check_prints_verdicts_not_upload_status_lines():
    said, clock = [], [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])

    def receive_once():
        sender.stats["received"] += 6
        clock[0] = round(clock[0] + 0.1, 6)
        return True
    sender.receive_once = receive_once
    try:
        code = snd.self_check(sender, up, duration=snd.CHECK_S, say=said.append)
    finally:
        sender.sock.close()
    assert code == 0, said
    assert not [line for line in said if line.startswith("received")], \
        f"a check posts nothing, so it prints no upload status line: {said}"


def t_a_check_whose_heartbeats_all_fail_names_the_console_option():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    said = []
    sender = snd.Sender(up, bind="127.0.0.1", receive_port=0, say=said.append)

    def refused():
        sender.heartbeat_failed += 1            # iOS: the broadcast has no route
    sender.heartbeat = refused
    try:
        code = snd.self_check(sender, up, duration=0.3, say=said.append)
    finally:
        sender.sock.close()
    text = "\n".join(said)
    assert code == 1 and "heartbeat: FAIL 1 failed: pass --console" in text, text
    assert "Connection status" in text, f"the check says where the PlayStation shows its address: {text}"


def t_a_check_that_receives_too_few_packets_fails():
    said, clock = [], [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])

    def receive_once():
        sender.stats["received"] += 1
        clock[0] = round(clock[0] + 0.1, 6)
        return True
    sender.receive_once = receive_once
    try:
        code = snd.self_check(sender, up, duration=3.0, say=said.append)
    finally:
        sender.sock.close()
    text = "\n".join(said)
    assert code == 1 and "receive: FAIL" in text and "about 60/s" in text, \
        f"10 packets/s is not what GT7 sends: {text}"


def t_the_check_rate_counts_from_the_first_packet():
    said, clock = [], [0.0]
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None,
                      opener=lambda req, timeout: _Reply(b'{"ok": true}'))
    sender = snd.Sender(up, listen=0, bind="127.0.0.1", say=said.append, clock=lambda: clock[0])

    def receive_once():
        clock[0] = round(clock[0] + 0.1, 6)
        if clock[0] <= 4.0:                       # the console answers after 4 s
            return False
        sender.stats["received"] += 6
        return True
    sender.receive_once = receive_once
    try:
        code = snd.self_check(sender, up, duration=snd.CHECK_S, say=said.append)
    finally:
        sender.sock.close()
    line = [x for x in said if "receive:" in x][0]
    assert code == 0 and ", 60.0/s," in line, f"a late first packet is no low rate: {line}"


def t_on_windows_the_receive_port_is_bound_exclusively():
    calls = []

    class Fake:
        def __init__(self, *a):
            pass

        def setsockopt(self, level, opt, value):
            calls.append(("opt", opt))

        def bind(self, addr):
            calls.append(("bind", addr))

        def settimeout(self, t):
            pass

        def getsockname(self):
            return ("127.0.0.1", 1)
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None)   # before the patch: ssl reads the OS
    old_socket, old_platform = snd.socket.socket, snd.sys.platform
    had = hasattr(snd.socket, "SO_EXCLUSIVEADDRUSE")
    old_opt = getattr(snd.socket, "SO_EXCLUSIVEADDRUSE", None)
    snd.socket.socket, snd.sys.platform, snd.socket.SO_EXCLUSIVEADDRUSE = Fake, "win32", -5
    try:
        snd.Sender(up, console="127.0.0.1", bind="127.0.0.1", receive_port=33740, say=lambda line: None)
        win = list(calls)
        calls.clear()
        snd.sys.platform = "linux"
        snd.Sender(up, console="127.0.0.1", bind="127.0.0.1", receive_port=33740, say=lambda line: None)
    finally:
        snd.socket.socket, snd.sys.platform = old_socket, old_platform
        if had:
            snd.socket.SO_EXCLUSIVEADDRUSE = old_opt
        else:
            del snd.socket.SO_EXCLUSIVEADDRUSE
    assert ("opt", -5) in win and win.index(("opt", -5)) < win.index(("bind", ("127.0.0.1", 33740))), \
        f"Windows lets a second program share UDP 33740 unless the port is exclusive: {win}"
    assert ("opt", -5) not in calls, calls


def t_post_latency_stats_stay_within_a_minute():
    up = snd.Uploader("http://x/ingest", "K", "L", say=lambda line: None)
    up.latencies.extend([500.0, 600.0])
    assert up._latency_stats() == {"post_ms_p50": 60000, "post_ms_p95": 60000}
    probe = tp.Probe("k")
    probe.ingest("L", tp.encode_batch([]), {"post_ms_p50": 10 ** 12, "post_ms_p95": -4, "received": 3})
    kept = probe.snapshot()["senders"]["L"]["sender_stats"]
    assert kept["post_ms_p50"] == 60000 and kept["post_ms_p95"] == 0 and kept["received"] == 3, kept


def _source(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def t_every_copy_in_the_sender_equals_its_source():
    for rel, const in sync.COPIES:
        assert getattr(snd, const) == _source(rel), f"{const} differs from {rel}: run python3 tools/sync-sender-copies.py"


def t_a_copy_has_no_triple_quote():
    for rel, _const in sync.COPIES:
        assert "'''" not in _source(rel), f"{rel} contains a triple quote and cannot sit in a string literal"


def t_the_sender_decrypts_with_its_own_crypto_copy():
    plain = bytearray(0x128)
    struct.pack_into("<I", plain, 0, repo_crypto.MAGIC)
    plain[0x4C:0x50] = b"\x01\x02\x03\x04"
    plain = bytes(plain)
    wire = repo_crypto.encrypt(plain, "A")
    got = snd.gt7_crypto.decrypt_packet(wire)
    assert got is not None and got[:0x40] == plain[:0x40] and got[0x44:0x128] == plain[0x44:0x128], \
        "the sender's crypto copy must decrypt format A (0x40 holds the clear IV)"
    assert got == repo_crypto.decrypt_packet(wire), "the copy and its source decrypt alike"
    assert snd.gt7_crypto is not repo_crypto, "the sender runs its own copy"
    assert callable(snd.gt7_dash_engine.parse) and hasattr(snd.gt7_dash_engine, "DashEngine")


def t_the_sender_and_its_copies_run_on_python_38():
    ast.parse(_source("src/relay/racecast-sender.py"), feature_version=(3, 8))
    for rel, _const in sync.COPIES:
        if rel.endswith(".py"):
            ast.parse(_source(rel), feature_version=(3, 8))


def t_loading_the_sender_leaves_the_repo_modules_registered():
    import gt7_crypto as again
    assert sys.modules["gt7_crypto"] is repo_crypto is again, "the sender's copies must not replace sys.modules entries"


def _imports(source):
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            found.add(node.module.split(".")[0])
    return found


def t_every_import_of_a_copy_is_imported_by_the_sender_or_bundled():
    top = set()
    for node in ast.parse(_source("src/relay/racecast-sender.py")).body:
        if isinstance(node, ast.Import):
            top.update(a.name.split(".")[0] for a in node.names)
    for node in ast.parse(_source("tools/build-binary.py")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "SENDER_HIDDEN_IMPORTS":
            top.update(ast.literal_eval(node.value))
    for rel, _const in sync.COPIES:
        if rel.endswith(".py"):
            missing = _imports(_source(rel)) - top
            assert not missing, f"{rel} imports {sorted(missing)} that neither the sender nor SENDER_HIDDEN_IMPORTS in tools/build-binary.py names (a frozen build would miss them)"
            top.add(os.path.basename(rel)[:-3])   # a later copy may import this one


_TREES = []


def _tree(sender, sources=None):
    tmp = tempfile.TemporaryDirectory()
    _TREES.append(tmp)                     # removed when the test run ends
    root = tmp.name
    for rel, _c in sync.COPIES:
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "w", encoding="utf-8", newline="") as fh:
            fh.write((sources or {}).get(rel, "x = 1\n"))
    os.makedirs(os.path.join(root, "src", "relay"), exist_ok=True)
    with open(os.path.join(root, sync.SENDER), "w", encoding="utf-8", newline="") as fh:
        fh.write(sender)
    return root


def t_sync_is_idempotent_and_appends_a_missing_block_once():
    srcs = {rel: "v = %d\n" % i for i, (rel, _c) in enumerate(sync.COPIES)}
    base = "import sys\n\n\ndef _load_copy(a):\n    pass\n"
    once = sync.sync(base, srcs)
    assert once != base and sync.sync(once, srcs) == once, "a second run must change nothing"
    for rel, const in sync.COPIES:
        assert once.count("# copy of %s:" % rel) == 1 and once.count(const + " = r'''") == 1, rel
    srcs[sync.COPIES[0][0]] = "v = 99\n"
    assert "v = 99" in sync.sync(once, srcs) and sync.sync(once, srcs).count("# copy of") == len(sync.COPIES)


def t_sync_refuses_sources_a_raw_literal_cannot_hold():
    for bad in ("a = \"'''\"\n", "a = 1\n'", "a = 1\n\\"):
        srcs = {rel: "a = 1\n" for rel, _c in sync.COPIES}
        srcs[sync.COPIES[0][0]] = bad
        try:
            sync.sync("def _load_copy(a):\n    pass\n", srcs)
        except ValueError:
            continue
        raise AssertionError("sync must refuse %r" % bad)


def t_check_exits_1_on_a_difference_and_0_when_equal():
    srcs = {rel: "x = 1\n" for rel, _c in sync.COPIES}
    current = sync.sync("def _load_copy(a):\n    pass\n", srcs)
    old_root, old_out = sync.ROOT, sys.stdout
    try:
        sys.stdout = io.StringIO()
        sync.ROOT = _tree(current)
        assert sync.main(["--check"]) == 0, "equal copies must pass --check"
        sync.ROOT = _tree("def _load_copy(a):\n    pass\n")
        assert sync.main(["--check"]) == 1, "a difference must fail --check"
        with open(os.path.join(sync.ROOT, sync.SENDER), encoding="utf-8") as fh:
            assert "# copy of" not in fh.read(), "--check must not write"
    finally:
        sync.ROOT, sys.stdout = old_root, old_out


def _wire_packet():
    plain = bytearray(0x128)
    struct.pack_into("<I", plain, 0, repo_crypto.MAGIC)
    struct.pack_into("<f", plain, 0x4C, 30.0)
    return repo_crypto.encrypt(bytes(plain), "A")


class _Queue:
    def __init__(self, n):
        self.n, self.stats = n, {"posted": 0, "dropped": 0, "post_failed": 0}

    def queued(self):
        return self.n


def _fed(waiting, offers):
    feed = snd.DashboardFeed(_Queue(waiting))
    wire = _wire_packet()
    for _ in range(offers):
        feed.offer(wire)
        feed.drain()
    return feed


def t_the_dashboard_decrypts_every_second_packet():
    feed = _fed(0, 30)
    assert feed.decrypted == 15, f"30 Hz of 60: every second packet, got {feed.decrypted} of 30"
    assert feed.snapshot() is not None and abs(feed.snapshot()["speed_mps"] - 30.0) < 1e-6, feed.snapshot()


def t_stale_data_reads_as_waiting_for_gt7():
    clock = [100.0]
    feed = snd.DashboardFeed(_Queue(0), clock=lambda: clock[0])
    wire = _wire_packet()
    for _ in range(3):
        feed.offer(wire)
        feed.drain()
    clock[0] += snd.QUIET_S - 0.1
    assert feed.snapshot() is not None, "data younger than QUIET_S is live"
    clock[0] += 0.2
    assert feed.snapshot() is None, "no packet for QUIET_S: /data answers ok false, the page waits for GT7"
    assert json.loads(snd._snapshot_json(feed.snapshot())) == {"ok": False}


class _RefFeed:
    def __init__(self, ref=None):
        self.ref, self.adopted = ref, []

    def reference(self):
        return self.ref

    def adopt_reference(self, lap_s, dists, times):
        self.adopted.append((lap_s, dists, times))
        if self.ref is None:
            self.ref = (lap_s, dists, times)
            return True
        return False


class _RelayRefs:
    """The relay's /console/drive/reference: answers in order, records each request."""

    def __init__(self, *answers):
        self.answers, self.seen = list(answers), []

    def __call__(self, req, timeout):
        self.seen.append((req.get_method(), req.full_url, req.get_header("X-driver-code"), req.data))
        status, body = self.answers.pop(0) if self.answers else (200, {"ok": True})
        if status != 200:
            raise urllib.error.HTTPError(req.full_url, status, "x", {}, io.BytesIO(b"{}"))
        return _Reply(json.dumps(body).encode())


INGEST = "https://relay.example/console/drive/ingest"


def t_a_new_device_takes_the_drivers_reference_lap_once_approved():
    feed = _RefFeed()
    relay = _RelayRefs((423, None), (200, {"ref": {"lap_s": 90.0, "d": [0, 4500.0], "t": [0, 90.0]}}))
    sync = snd.ReferenceSync(feed, lambda: (INGEST, "D1:code"), opener=relay)
    sync.step()
    assert feed.adopted == [], "nothing before Race Control approves"
    sync.step()
    assert feed.adopted == [(90.0, [0.0, 4500.0], [0.0, 90.0])], feed.adopted
    assert relay.seen[-1][:3] == ("GET", "https://relay.example/console/drive/reference", "D1:code"), relay.seen
    sync.step()
    assert [m for m, *_ in relay.seen] == ["GET", "GET"], "an adopted lap is neither asked again nor sent back"
    empty = _RelayRefs((200, {"ref": None}))
    none = snd.ReferenceSync(_RefFeed(), lambda: (INGEST, "D1:code"), opener=empty)
    none.step()
    none.step()
    assert len(empty.seen) == 1, "a relay without a lap is asked once per code: %r" % empty.seen


def t_a_new_reference_lap_goes_to_the_relay_thinned_once():
    lap = (88.5, [float(i) for i in range(3001)], [i * 88.5 / 3000 for i in range(3001)])
    feed = _RefFeed(lap)
    relay = _RelayRefs()
    sync = snd.ReferenceSync(feed, lambda: (INGEST, "D1:code"), opener=relay)
    sync.step()
    sync.step()
    posts = [s for s in relay.seen if s[0] == "POST"]
    assert len(posts) == 1, "each lap goes once: %r" % [s[0] for s in relay.seen]
    body = json.loads(posts[0][3])
    assert body["lap_s"] == 88.5 and len(body["d"]) == len(body["t"]) <= snd.REF_MAX_POINTS, len(body["d"])
    assert body["d"][-1] == 3000.0 and body["t"][-1] == 88.5, "the thinned lap keeps its end"
    assert relay.seen[0][0] == "POST", "a device with its own lap asks for none"


class _EngineFeed:
    """A DashboardFeed's reference calls over a bare engine."""

    def __init__(self, eng):
        self.eng = eng

    def reference(self):
        return self.eng.reference()

    def adopt_reference(self, lap_s, dists, times):
        return self.eng.adopt_reference(lap_s, dists, times)


class _RelayStore:
    def __init__(self):
        self.ref = None

    def __call__(self, req, timeout):
        if req.get_method() == "POST":
            self.ref = json.loads(req.data)
            return _Reply(b'{"ok": true}')
        return _Reply(json.dumps({"ref": self.ref}).encode())


def t_a_device_switched_mid_session_shows_the_delta_from_its_first_lap_at_the_line():
    import test_gt7_dash_engine as eng_tests
    relay = _RelayStore()
    first = eng_tests._Sim()
    first.lap_of(95.0)
    first.lap_of(90.0)
    first.run(1.0)
    snd.ReferenceSync(_EngineFeed(first.eng), lambda: (INGEST, "D1:code"), opener=relay).step()
    assert relay.ref and relay.ref["lap_s"] == 90.0, relay.ref

    second = eng_tests._Sim(lap=first.lap)
    second.x = first.x
    second.run(20.0)                                       # the new device joins mid-lap
    snd.ReferenceSync(_EngineFeed(second.eng), lambda: (INGEST, "D1:code"), opener=relay).step()
    second.line(90.0)
    second.run(46.0, speed=50.0 * 45.0 / 46.0)
    s = second.snap()
    assert s["ref_s"] == 90.0 and abs(s["delta_s"] - 1.0) < 0.2, \
        f"the delta shows on the first lap at the line: {s['ref_s']}, {s['delta_s']}"


def t_a_refused_or_malformed_reference_lap_is_left_alone():
    lap = (88.5, [0.0, 4500.0], [0.0, 88.5])
    relay = _RelayRefs((400, None))
    sync = snd.ReferenceSync(_RefFeed(lap), lambda: (INGEST, "D1:code"), opener=relay)
    sync.step()
    sync.step()
    assert [m for m, *_ in relay.seen] == ["POST"], "a lap the relay refused is not sent again: %r" % relay.seen
    for bad in ({"lap_s": 90.0, "d": [], "t": []}, {"lap_s": 90.0, "d": [0, 1], "t": [0]},
                {"lap_s": "x", "d": [0, 1], "t": [0, 1]}, {"lap_s": 90.0, "d": [0, 2, 1], "t": [0, 1, 2]}):
        feed = _RefFeed()
        snd.ReferenceSync(feed, lambda: (INGEST, "D1:code"), opener=_RelayRefs((200, {"ref": bad}))).step()
        assert feed.adopted == [], "a malformed lap from the relay is not taken: %r" % bad


def t_practice_hands_no_reference_lap():
    relay = _RelayRefs()
    snd.ReferenceSync(_RefFeed(), lambda: None, opener=relay).step()
    assert relay.seen == []
    up = snd.Uploader(INGEST, code="D1:code")
    assert snd.reference_target(up) == (INGEST, "D1:code")
    assert snd.reference_target(snd.NullUploader()) is None
    assert snd.reference_target(snd.EventSwitch(say=lambda line: None, tell=lambda line: None)) is None


def t_a_waiting_reader_wakes_on_the_next_dashboard_update():
    feed = snd.DashboardFeed(_Queue(0))
    seq, snap = feed.wait_newer(0, 0.01)
    assert (seq, snap) == (0, None), "nothing fed: the wait times out with the old number"
    wire = _wire_packet()
    got = []
    reader = threading.Thread(target=lambda: got.append(feed.wait_newer(0, 5.0)))
    reader.start()
    for _ in range(snd.DASH_STRIDE):
        feed.offer(wire)
    began = time.monotonic()
    feed.drain()
    reader.join(5.0)
    woke = time.monotonic() - began
    assert woke < 1.0, f"the update wakes the reader at once, not at its timeout: {woke:.2f} s"
    assert got[0][0] == 1 and got[0][1]["speed_mps"] == 30.0, got


def t_the_dashboard_backs_off_while_the_upload_queue_waits():
    up = snd.Uploader("http://127.0.0.1:9/i", "K", "L", say=lambda line: None)
    for i in range(snd.MAX_BATCH + 1):
        up.put(bytes([i % 256]))
    assert up.queued() == snd.MAX_BATCH + 1
    feed = snd.DashboardFeed(up)
    wire = _wire_packet()
    for _ in range(12):
        feed.offer(wire)
        feed.drain()
    assert feed.decrypted == 1 and feed.stride == snd.DASH_STRIDE_BUSY, \
        f"a waiting upload queue slows the dashboard to every twelfth packet, got {feed.decrypted} of 12"
    assert up.stats["dropped"] == 0, "the dashboard never costs the upload a packet"


def _get(url, host=None):
    import http.client
    import urllib.parse
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
    try:
        conn.putrequest("GET", (u.path or "/") + ("?" + u.query if u.query else ""), skip_host=True)
        conn.putheader("Host", host or u.netloc)
        conn.endheaders()
        resp = conn.getresponse()
        return resp.status, resp.getheader("Content-Type") or "", resp.getheader("Cache-Control"), resp.read()
    finally:
        conn.close()


def _serving(feed=None, **kw):
    server = snd.DashboardServer(feed or snd.DashboardFeed(_Queue(0)), port=0, **kw)
    return server, server.start()


def t_the_dashboard_serves_localhost_only_by_default():
    server, url = _serving()
    try:
        assert url.startswith("http://127.0.0.1:") and url.endswith(":%d/" % server.server_address[1]), url
        assert server.server_address[0] == "127.0.0.1", "the dashboard stays on this device by default"
        status, ctype, cache, body = _get(url + "data")
        assert status == 200 and ctype.startswith("application/json") and cache == "no-store", (status, ctype, cache)
        assert json.loads(body) == {"ok": False}, "no packet yet: the page waits for GT7"
        assert _get(url + "data", host="localhost:%d" % server.server_address[1])[0] == 200, \
            "localhost names the same server"
        assert _get(url + "nothing")[0] == 404
    finally:
        server.close()


def _stream(url, host=None, events=2, origin=None):
    import http.client
    import urllib.parse
    u = urllib.parse.urlsplit(url)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
    try:
        conn.putrequest("GET", u.path + ("?" + u.query if u.query else ""), skip_host=True)
        conn.putheader("Host", host or u.netloc)
        if origin:
            conn.putheader("Origin", origin)
        conn.endheaders()
        resp = conn.getresponse()
        if resp.status != 200:
            return resp.status, resp.getheader("Content-Type") or "", []
        got = []
        while len(got) < events:
            line = resp.fp.readline()
            if not line:
                break
            if line.startswith(b"data: "):
                got.append(json.loads(line[6:]))
        return resp.status, resp.getheader("Content-Type") or "", got
    finally:
        conn.close()


def t_the_data_stream_sends_each_dashboard_update_as_it_comes():
    feed = snd.DashboardFeed(_Queue(0))
    server, url = _serving(feed)
    wire = _wire_packet()

    def feed_later():
        time.sleep(0.3)
        for _ in range(snd.DASH_STRIDE):
            feed.offer(wire)
        feed.drain()

    feeder = threading.Thread(target=feed_later)
    try:
        feeder.start()
        status, ctype, events = _stream(url + "data/stream")
        assert status == 200 and ctype.startswith("text/event-stream"), (status, ctype)
        assert events[0] == {"ok": False}, "the stream opens with the current state: %r" % events
        assert events[1]["ok"] is True and events[1]["speed_mps"] == 30.0, events
    finally:
        feeder.join()
        server.close()


def t_each_dashboard_update_reaches_the_stream_without_waiting_for_the_next_second():
    import http.client
    feed = snd.DashboardFeed(_Queue(0))
    server, url = _serving(feed)
    wire, got, arrived = _wire_packet(), [], threading.Condition()
    port = int(url.rsplit(":", 1)[1].strip("/"))
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)

    def read():
        resp = conn.getresponse()
        while True:
            line = resp.fp.readline()
            if not line:
                return
            if line.startswith(b"data: "):
                with arrived:
                    got.append(time.monotonic())
                    arrived.notify_all()

    try:
        conn.request("GET", "/data/stream")
        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        with arrived:
            assert arrived.wait_for(lambda: got, 5), "the stream opens with the current state"
        updates, began = 30, time.monotonic()
        for i in range(updates):
            for _ in range(snd.DASH_STRIDE):
                feed.offer(wire)
            feed.drain()
            with arrived:
                assert arrived.wait_for(lambda n=i + 2: len(got) >= n, 5), f"update {i + 1} reached the stream"
        took = time.monotonic() - began
        assert took < updates * 0.5, \
            f"{updates} updates reach the stream as they come, not once a second: {took:.1f} s"
    finally:
        conn.close()
        server.close()


def t_another_sites_page_cannot_hold_the_data_stream():
    server, url = _serving()
    try:
        own = url.rstrip("/")
        assert _stream(url + "data/stream", origin="http://evil.example", events=1)[0] == 403, \
            "a foreign page in the driver's browser gets no stream slot"
        assert _stream(url + "data/stream", origin=own, events=1)[0] == 200, "the dashboard's own page streams"
    finally:
        server.close()


def t_the_data_stream_needs_the_lan_token_and_ends_so_the_page_reconnects():
    server, url = _serving(token="abc")
    old = snd.DASH_STREAM_S
    try:
        base = "http://127.0.0.1:%d/" % server.server_address[1]
        lan = "192.0.2.7:%d" % server.server_address[1]
        assert _stream(base + "data/stream", host=lan)[0] == 403, "no token, no stream"
        snd.DASH_STREAM_S = 0.5
        began = time.monotonic()
        status, _ctype, events = _stream(base + "data/stream?t=abc", host=lan, events=5)
        took = time.monotonic() - began
        assert status == 200 and events, (status, events)
        assert len(events) < 5 and took < 3.0, f"the stream ends after DASH_STREAM_S: {len(events)} events in {took:.1f} s"
    finally:
        snd.DASH_STREAM_S = old
        server.close()


def t_a_foreign_host_header_is_refused():
    server, url = _serving()
    try:
        assert _get(url + "data", host="evil.example")[0] == 403, "a rebound DNS name must not read the dashboard"
        assert _get(url, host="evil.example:%d" % server.server_address[1])[0] == 403
    finally:
        server.close()


def t_the_lan_dashboard_needs_its_token():
    feed = _fed(0, 3)
    server, url = _serving(feed, token="abc")
    try:
        base = "http://127.0.0.1:%d/" % server.server_address[1]
        status, ctype, _c, body = _get(base + "data?t=abc", host="lan.example")
        assert status == 200 and json.loads(body)["ok"] is True, (status, body)
        lan = "192.0.2.7:%d" % server.server_address[1]
        assert _get(base + "data", host=lan)[0] == 403, "no token, no data"
        assert _get(base + "data?t=abd", host=lan)[0] == 403, "a wrong token, no data"
        assert _get(base + "data?t=%C3%A4", host=lan)[0] == 403, "a non-ASCII token is refused, not an error"
        assert _get(base, host=lan)[0] == 403, "no token, no page"
        status, ctype, _c, _b = _get(base + "?t=abc")
        assert status == 200 and ctype.startswith("text/html"), (status, ctype)
        assert url.endswith(":%d/?t=abc" % server.server_address[1]), url
    finally:
        server.close()


def t_the_drivers_own_browser_needs_no_token_on_the_lan_dashboard():
    server, _url = _serving(token="abc")
    port = server.server_address[1]
    try:
        for host in ("127.0.0.1:%d" % port, "localhost:%d" % port):
            assert _get("http://127.0.0.1:%d/data" % port, host=host)[0] == 200, \
                "this device's browser reaches the LAN dashboard without the token via " + host
        assert _get("http://127.0.0.1:%d/data" % port, host="evil.example:%d" % port)[0] == 403, \
            "a rebound DNS name on this device still needs the token"
        handler = snd._DashboardHandler.__new__(snd._DashboardHandler)
        handler.server, handler.headers = server, {"Host": "127.0.0.1:%d" % port}
        handler.client_address = ("192.0.2.7", 50000)
        assert handler._allowed("") is False, "a LAN client naming localhost in Host still needs the token"
        handler.client_address = ("127.0.0.1", 50000)
        assert handler._allowed("") is True
    finally:
        server.close()


def t_the_page_carries_the_widgets_at_their_marker():
    old = snd.DASHBOARD_HTML, snd.TELEMETRY_WIDGETS_JS
    snd.DASHBOARD_HTML, snd.TELEMETRY_WIDGETS_JS = "<p>a</p><!--WIDGETS--><p>b</p>", "var w = 1;"
    try:
        server, url = _serving()
        try:
            body = _get(url)[3].decode()
        finally:
            server.close()
    finally:
        snd.DASHBOARD_HTML, snd.TELEMETRY_WIDGETS_JS = old
    assert body == "<p>a</p><script>var w = 1;</script><p>b</p>", body


def t_non_finite_numbers_reach_the_page_as_null():
    assert json.loads(snd._snapshot_json({"a": float("nan"), "b": {"c": [1.0, float("inf")]}})) == \
        {"a": None, "b": {"c": [1.0, None]}, "ok": True}


def _stub_relay():
    import http.server

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def _run_main(argv, packets_to=None, seconds=0.0):
    stop = threading.Event()
    if packets_to is not None:
        def feed():
            tx = _udp()
            wire = _wire_packet()
            while not stop.is_set():
                try:
                    tx.sendto(wire, ("127.0.0.1", packets_to))
                except OSError:
                    pass  # the sender has not bound its port yet
                time.sleep(1 / 60)
            tx.close()
        threading.Thread(target=feed, daemon=True).start()
    try:
        return _check(argv)
    finally:
        stop.set()


def t_a_taken_port_keeps_the_upload_running():
    relay = _stub_relay()
    taken = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    taken.bind(("127.0.0.1", 0))
    taken.listen(1)
    port = taken.getsockname()[1]
    listen = _free_udp_port()
    try:
        code, out = _run_main(["--url", "http://127.0.0.1:%d/i" % relay.server_address[1], "--key", "k",
                               "--name", "n", "--dashboard-port", str(port), "--duration", "0.6",
                               "--listen", str(listen), "--verbose"], packets_to=listen)
    finally:
        taken.close()
        relay.shutdown()
        relay.server_close()
    lines = [line for line in out.splitlines() if "dashboard off: cannot serve on port %d" % port in line]
    assert code == 0 and len(lines) == 1, f"a taken port is named once and the sender goes on: {out}"
    stopped = [line for line in out.splitlines() if "stopped:" in line]
    assert stopped and " posted 0 batches" not in stopped[0], f"the upload still runs: {out}"


def t_practice_runs_without_url_or_code():
    listen = _free_udp_port()
    code, out = _run_main(["--listen", str(listen), "--dashboard-port", "0", "--duration", "0.2", "--verbose"])
    assert code == 0 and "practice: no upload" in out and "dashboard: http://127.0.0.1:" in out, out
    assert "stopped:" in out and "posted" not in out, f"practice uploads nothing, so it counts no posts: {out}"
    err, old = io.StringIO(), sys.stderr
    sys.stderr = err
    try:
        snd.main(["--no-dashboard", "--listen", str(listen), "--duration", "0.2"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("practice without the dashboard does nothing and must be refused")
    finally:
        sys.stderr = old
    assert "--url" in err.getvalue(), err.getvalue()



def t_ctrl_c_right_after_the_start_line_stops_like_any_ctrl_c():
    old = snd._wants_browser

    def interrupted(args, tui):
        raise KeyboardInterrupt
    snd._wants_browser = interrupted
    before = {t for t in threading.enumerate() if not t.daemon}
    try:
        code, out = _run_main(["--listen", str(_free_udp_port()), "--dashboard-port", "0", "--duration", "5"])
    finally:
        snd._wants_browser = old
    left = [t.name for t in threading.enumerate() if not t.daemon and t not in before]
    assert code == 0 and out.rstrip().endswith(" stopped"), f"a Ctrl+C after the start line is a plain stop: {out}"
    assert left == [], f"the dashboard and its feed close, nothing keeps the sender alive: {left}"

def t_a_code_or_check_without_url_is_refused():
    for argv in (["--code", "D1:a.b"], ["--check"], ["--key", "k", "--name", "n"]):
        err, old = io.StringIO(), sys.stderr
        sys.stderr = err
        try:
            snd.main(argv + ["--listen", "0", "--duration", "0"])
        except SystemExit as exc:
            assert exc.code == 2, argv
        else:
            raise AssertionError(f"{argv} without --url must be refused")
        finally:
            sys.stderr = old
        assert "--url" in err.getvalue(), (argv, err.getvalue())


def t_no_dashboard_switch_serves_nothing():
    listen = _free_udp_port()
    code, out = _run_main(["--url", "http://127.0.0.1:9/i", "--key", "k", "--name", "n", "--no-dashboard",
                           "--duration", "0.2", "--listen", str(listen)])
    assert code == 0 and not [line for line in out.splitlines() if "dashboard:" in line], out


def t_the_lan_url_names_this_device_or_a_placeholder():
    assert snd._lan_url("192.0.2.7", 33780, "tok") == "http://192.0.2.7:33780/?t=tok"
    for unknown in (None, "0.0.0.0", "127.0.0.1"):
        assert snd._lan_url(unknown, 33780, "tok") == "http://<this device's IP>:33780/?t=tok", unknown


def t_the_dashboard_feed_stops_within_a_second():
    feed = snd.DashboardFeed(_Queue(0))
    feed.start()
    feed.offer(b"not a packet at all" * 20)
    feed.offer(_wire_packet())
    started = time.monotonic()
    feed.stop()
    assert time.monotonic() - started < 1.0 and not feed._thread.is_alive(), "stop() ends the worker"


def t_every_received_packet_is_offered_to_the_dashboard():
    sink, offered = _Sink(), []
    sender = snd.Sender(sink, listen=0, bind="127.0.0.1", say=lambda line: None)
    assert sender.dash is None, "no dashboard unless main sets one"
    tx = _udp()
    try:
        tx.sendto(_wire_packet(), sender.sock.getsockname())
        assert sender.receive_once() and len(sink.got) == 1, "no dashboard: the packet goes to the uploader only"
        sink.got.clear()
        sender.dash = type("D", (), {"offer": lambda self, data: offered.append(data)})()
        tx.sendto(_wire_packet(), sender.sock.getsockname())
        assert sender.receive_once()
    finally:
        tx.close()
        sender.close()
    assert len(offered) == 1 and offered == sink.got, "the dashboard sees what the uploader gets"


def _lan_main(argv, lan_address=None):
    seen = []

    class Record(snd.DashboardServer):
        def __init__(self, feed, host="127.0.0.1", port=snd.DASH_PORT, token=None, address=None):
            super().__init__(feed, "127.0.0.1", 0, token=token, address=address)
            seen.append(dict(host=host, port=port, token=token, bound=self.server_address[1]))
    real, real_bind = snd.DashboardServer, snd.default_bind
    snd.DashboardServer = Record
    if lan_address is not None:
        snd.default_bind = lambda console=None, listen=None: "127.0.0.1" if listen is not None else lan_address
    try:
        code, out = _run_main(argv + ["--listen", str(_free_udp_port()), "--duration", "0.2"])
    finally:
        snd.DashboardServer, snd.default_bind = real, real_bind
    return code, out, seen


def t_the_lan_dashboard_binds_all_interfaces_with_a_random_token():
    code, out, seen = _lan_main(["--dashboard-lan", "--bind", "127.0.0.1"])
    assert code == 0 and len(seen) == 1 and seen[0]["host"] == "0.0.0.0", \
        f"no LAN address known: one listener on every interface: {seen}"
    token = seen[0]["token"]
    assert len(token) >= 20, "secrets.token_urlsafe(16) guards the LAN dashboard"
    assert "dashboard: http://127.0.0.1:" in out and "?t=" not in out.split("dashboard: ")[1].splitlines()[0], \
        f"the driver's own browser gets the URL without a token: {out}"
    assert "dashboard on the network: http://<this device's IP>:" in out and "?t=" + token in out, \
        f"a loopback bind gives no LAN address, so the URL names the placeholder: {out}"


def t_the_lan_dashboard_listens_on_every_interface_and_names_the_lan_address():
    code, out, seen = _lan_main(["--dashboard-lan"], lan_address="192.0.2.7")
    assert code == 0 and [s["host"] for s in seen] == ["0.0.0.0"], \
        f"one listener on every interface, so a second network card or another interface reaches it: {seen}"
    port, token = seen[0]["bound"], seen[0]["token"]
    assert "dashboard: http://127.0.0.1:%d/\n" % port in out, out
    assert "dashboard on the network: http://192.0.2.7:%d/?t=%s" % (port, token) in out, out


def t_the_dashboard_serves_again_on_its_port_right_after_a_restart():
    server, url = _serving()
    port = server.server_address[1]
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(b"GET /data HTTP/1.0\r\nHost: 127.0.0.1:%d\r\n\r\n" % port)
            reply = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break                      # the server closed first: its side waits in TIME_WAIT
                reply += chunk
        assert reply.startswith(b"HTTP/1.0 200"), reply[:40]
    finally:
        server.close()
    try:
        again = snd.DashboardServer(snd.DashboardFeed(_Queue(0)), port=port)
    except OSError as exc:
        raise AssertionError(f"a restarted sender must serve on its port again at once: {exc}") from None
    again.close()


def _refused_at_once(addr):
    extra = socket.create_connection(addr, timeout=1)
    try:
        return extra.recv(1) == b""
    except ConnectionResetError:
        return True
    except socket.timeout:
        return False
    finally:
        extra.close()


def _answers(url):
    for _ in range(40):
        try:
            return _get(url + "data")[0] == 200
        except OSError:
            time.sleep(0.05)   # a freed slot comes back when its thread ends
    return False


def t_idle_connections_beyond_the_cap_are_closed_at_once():
    server, url = _serving()
    addr = ("127.0.0.1", server.server_address[1])
    others = [("192.0.2.%d" % i, 0) for i in range(1, snd.DASH_CONNECTIONS - snd.DASH_LOCAL_SLOTS + 1)]
    others += [("127.0.0.1", 0)] * (snd.DASH_LOCAL_SLOTS - 1)
    idle = None
    try:
        assert all(server._admit(a) for a in others), "other devices and this one take their slots"
        idle = socket.create_connection(addr, timeout=5)
        assert _refused_at_once(addr), f"connection {snd.DASH_CONNECTIONS + 1} must be closed at once"
        idle.close()
        assert _answers(url), "a closed connection frees its slot for the next request"
    finally:
        if idle is not None:
            idle.close()
        for a in others:
            server._leave(a)
        server.close()


def t_one_device_cannot_take_every_slot():
    server, _url = _serving()
    taken = []

    def admit(addr):
        if server._admit(addr):
            taken.append(addr)
            return True
        return False
    try:
        for _ in range(snd.DASH_PER_CLIENT):
            assert admit(("192.0.2.5", 0))
        assert not admit(("192.0.2.5", 0)), "a device over its share is refused"
        assert admit(("192.0.2.9", 0)), "another device still gets a slot"
        server._leave(taken.pop(0))
        assert admit(("192.0.2.5", 0)), "the device gets its slot back once a connection closes"
    finally:
        for addr in taken:
            server._leave(addr)
        server.close()


def t_this_device_is_bound_by_the_server_cap_only():
    server, _url = _serving()
    taken = []
    try:
        for host in ("127.0.0.1", "127.0.0.1", "127.0.0.1", "::1", "::1", "::1"):
            assert server._admit((host, 0)), f"the driver's own browser on {host} is not held to {snd.DASH_PER_CLIENT}"
            taken.append((host, 0))
        while len(taken) < snd.DASH_CONNECTIONS:
            assert server._admit(("127.0.0.2", 0))
            taken.append(("127.0.0.2", 0))
        assert not server._admit(("127.0.0.1", 0)), f"loopback still counts against the cap of {snd.DASH_CONNECTIONS}"
    finally:
        for addr in taken:
            server._leave(addr)
        server.close()


def _closed_after(server, drip=None):
    sock = socket.create_connection(("127.0.0.1", server.server_address[1]), timeout=1.0 if drip else 0.5)
    started = time.monotonic()
    try:
        while time.monotonic() - started < 10:
            try:
                if sock.recv(64) == b"":
                    break
            except socket.timeout:
                if drip:
                    try:
                        sock.send(drip)
                    except OSError:
                        break
            except OSError:
                break
        return time.monotonic() - started
    finally:
        sock.close()


def t_a_slow_client_is_closed_after_the_request_deadline():
    server, _url = _serving()
    try:
        idle = _closed_after(server)
        assert 2.5 <= idle <= 4.5, f"an idle connection is closed after about {snd.DASH_REQUEST_S} s, took {idle:.1f} s"
        drip = _closed_after(server, drip=b"X")
        assert drip <= 4.5, f"a client dripping header bytes is closed by the whole-request deadline, took {drip:.1f} s"
    finally:
        server.close()


WIDGETS_JS = os.path.join(ROOT, "src", "ui", "telemetry-widgets.js")
DASH_PAGE = os.path.join(ROOT, "src", "relay", "sender-dashboard.html")


def _text(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _node(js):
    import shutil, subprocess
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    out = subprocess.run([node, "-"], input=js, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _outside_try(src):
    """The source with every `try { ... }` block cut out, by brace matching."""
    import re
    out, at = [], 0
    for m in re.finditer(r"\btry\s*\{", src):
        if m.start() < at:
            continue
        out.append(src[at:m.start()])
        depth, i = 0, m.end() - 1
        while True:
            depth += {"{": 1, "}": -1}.get(src[i], 0)
            i += 1
            if depth == 0:
                break
        at = i
    out.append(src[at:])
    return "".join(out)


def t_the_widgets_build_no_markup_from_data():
    src = _text(WIDGETS_JS)
    assert "TelemetryWidgets" in src and "createElement" in src, "the widgets build their own elements"
    assert "innerHTML" not in src and "insertAdjacentHTML" not in src, "the widgets never parse markup"


def t_the_page_has_no_steering_angle():
    for path in (WIDGETS_JS, DASH_PAGE):
        assert "steer" not in _text(path).lower(), path + " shows no steering angle"


def t_the_page_keeps_working_without_storage():
    src = _text(DASH_PAGE)
    assert "localStorage" in src, "the page keeps its settings in localStorage"
    assert "localStorage" not in _outside_try(src), "every localStorage access sits in a try block"


def t_the_page_keeps_the_screen_awake_while_live():
    src = _text(DASH_PAGE)
    assert 'wakeLock.request("screen")' in src, "the page asks for a screen wake lock"
    assert "wakeLock" not in _outside_try(src), "every wake lock call sits in a try block"
    assert "visibilitychange" in src, "the lock is asked for again when the page shows again"
    assert "WAKE_GRACE_MS = 10000;" in src, "a short loss of data keeps the lock for 10 s"


def t_a_hung_fetch_ends_in_no_data():
    src = _text(DASH_PAGE)
    assert "DATA_TIMEOUT_MS = 2000;" in src and "ctl.abort()" in src, "a /data fetch is aborted after 2 s"
    assert 'typeof AbortController === "function"' in src, "the page still polls where AbortController is missing"
    assert ".then(show, lost).then(later, later)" in src, "the next poll is scheduled whatever happened"
    assert "console.error" in src, "a render error is logged, not shown as no data"


def t_the_page_polls_ten_times_a_second():
    import re
    src = _text(DASH_PAGE)
    assert src.count("<!--WIDGETS-->") == 1, "the page carries the widget marker once"
    assert '"/data"' in src, "the page polls /data"
    assert re.search(r"setTimeout\(\s*poll\s*,\s*100\s*\)", src), "the next poll follows the last one by 100 ms"
    assert "setInterval" not in src, "polls never overlap"


def t_units_convert():
    got = _node("var window = {};\n" + _text(WIDGETS_JS) + "\nvar W = window.TelemetryWidgets;"
                "\nconsole.log(JSON.stringify([W.speed(27.78, \"kmh\"), W.speed(27.78, \"mph\"),"
                " W.temp(100, \"f\"), W.temp(100, \"c\"), W.speed(null, \"kmh\"), W.WIDGETS,"
                " W.lapTime(61.2345), W.lapTime(null), W.lapTime(3723.456), W.delta(-0.004), W.delta(0.07),"
                " W.delta(-1.234), W.clock(2101.6), W.clock(3902)]));")
    if got is None:
        return
    assert got[:4] == ["100", "62", "212", "100"], got
    assert got[4] == "-", "a missing value shows a dash: %r" % got[4]
    assert got[5] == ["rpm", "speed", "position", "gear", "pedals", "tyres", "fuel", "laps", "delta", "trace"], got
    assert got[6:9] == ["1:01.235", "-:--.---", "1:02:03.456"], "lap times as the page shows them: %r" % got[6:9]
    assert got[9:12] == ["0.00", "+0.07", "-1.23"], "deltas as the page shows them: %r" % got[9:12]
    assert got[12:] == ["35:02", "1:05:02"], "time left as the pages show it: %r" % got[12:]


FAKE_DOM = """
var made = [];
function Node(tag) {
  this.tag = tag; this.className = ""; this.textContent = ""; this.children = []; this.attrs = {};
  this.style = {}; this.clientWidth = 0; this.scrollWidth = 0; this.parentNode = null;
  var self = this;
  this.classList = {add: function () {}, toggle: function (c, on) { self["cls_" + c] = on; }};
  made.push(this);
}
Node.prototype.appendChild = function (c) { c.parentNode = this; this.children.push(c); return c; };
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = String(v); };
Node.prototype.getAttribute = function (k) { return k in this.attrs ? this.attrs[k] : null; };
Node.prototype.hasAttribute = function (k) { return k in this.attrs; };
Node.prototype.removeAttribute = function (k) { delete this.attrs[k]; };
var document = {createElement: function (t) { return new Node(t); }};
var window = {getComputedStyle: function () { return {fontSize: "10px"}; }};
"""


def _render(widget, snap, prefs):
    """The text and data-band of every element the widget builds, by class name."""
    js = (FAKE_DOM + _text(WIDGETS_JS) +
          "\nvar slot = new Node('div'); slot.setAttribute('data-widget', %s);"
          "\nvar root = {querySelectorAll: function () { return [slot]; }};"
          "\nwindow.TelemetryWidgets.render(root, %s, %s);"
          "\nconsole.log(JSON.stringify(made.filter(function (n) { return n !== slot; }).map(function (n) {"
          " return [n.className, n.textContent, n.attrs['data-band'] || null]; })));"
          % (json.dumps(widget), json.dumps(snap), json.dumps(prefs)))
    return _node(js)


def t_tyres_in_both_modes_show_the_average_big_and_the_current_value_below():
    snap = {"tyre_now": [100.0, 80, 80, 80], "tyre_avg": [84.0, 80, 80, 80],
            "tyre_band_now": ["critical", "optimal", "optimal", "optimal"],
            "tyre_band_avg": ["optimal", "optimal", "optimal", "optimal"]}
    expect = {"both": ("84\u00b0", "now 100\u00b0", "optimal"), "avg": ("84\u00b0", "", "optimal"),
              "now": ("100\u00b0", "", "critical")}
    for mode, (big, small, band) in expect.items():
        got = _render("tyres", snap, {"tyre": mode, "temp": "c"})
        if got is None:
            return
        cell = [n for n in got if n[0] == "tw-tyre"][0]
        tv = [n for n in got if n[0] == "tw-tv"][0]
        ta = [n for n in got if n[0] == "tw-ta"][0]
        assert (tv[1], ta[1], cell[2]) == (big, small, band), \
            "%s mode: big %r, small %r, band %r" % (mode, tv[1], ta[1], cell[2])


def t_the_tyre_colour_follows_the_shown_number():
    got = _node("var window = {};\n" + _text(WIDGETS_JS) + "\nvar W = window.TelemetryWidgets;"
                "\nconsole.log(JSON.stringify([W.band(69.6, 'c', [70, 85, 95]), W.band(69.4, 'c', [70, 85, 95]),"
                " W.band(69.6, 'f', [70, 85, 95]), W.band(70, 'f', [70, 85, 95]), W.band(95.5, 'c', [70, 85, 95]),"
                " W.band(null, 'c', [70, 85, 95])]));")
    if got is None:
        return
    assert got == ["optimal", "cold", "cold", "optimal", "critical", None], \
        "70 C and 158 F take the 70 C colour, 157 F does not: %r" % got
    snap = {"tyre_now": [69.6, 80, 80, 80], "tyre_avg": [69.6, 80, 80, 80], "tyre_bands": [70, 85, 95],
            "tyre_band_now": ["optimal"] * 4, "tyre_band_avg": ["optimal"] * 4}
    got = _render("tyres", snap, {"tyre": "now", "temp": "f"})
    cell = [n for n in got if n[0] == "tw-tyre"][0]
    tv = [n for n in got if n[0] == "tw-tv"][0]
    assert (tv[1], cell[2]) == ("157\u00b0", "cold"), "157 F is below 158 F: %r" % [tv, cell]


def t_the_delta_names_its_reference_lap():
    got = _render("delta", {"delta_s": 0.4, "ref_s": 119.5}, {})
    if got is None:
        return
    ref = [n for n in got if n[0] == "tw-ref"]
    assert ref and ref[0][1] == "vs 1:59.500", "the delta names the lap it compares to: %r" % got
    got = _render("delta", {"delta_s": None, "ref_s": None}, {})
    assert [n for n in got if n[0] == "tw-ref"][0][1] == "", "no reference lap yet, no reference text"


def t_the_average_lap_counts_one_clean_lap_in_the_singular():
    def clean(n):
        js = (FAKE_DOM + _text(WIDGETS_JS) +
              "\nvar slot = new Node('div'); slot.setAttribute('data-widget', 'laps'); slot.setAttribute('data-variant', 'avg');"
              "\nwindow.TelemetryWidgets.render({querySelectorAll: function () { return [slot]; }}, %s, {});"
              "\nconsole.log(JSON.stringify(made.filter(function (n) { return n.className === 'tw-unit'; })"
              ".map(function (n) { return n.textContent; })));" % json.dumps({"avg_s": 90.0, "clean_laps": n}))
        return _node(js)
    one, two = clean(1), clean(2)
    if one is None:
        return
    assert one == ["1 clean lap"] and two == ["2 clean laps"], (one, two)


def t_the_demo_feeder_sends_packets_the_sender_reads():
    import subprocess
    sender = snd.Sender(snd.NullUploader(), listen=0, bind="127.0.0.1", say=lambda line: None)
    sender.sock.settimeout(0.2)
    port = sender.sock.getsockname()[1]
    try:
        proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "sender-dashboard-demo.py"),
                                 "--port", str(port), "--seconds", "0.5"])
        end = time.monotonic() + 10
        while proc.poll() is None and time.monotonic() < end:
            sender.receive_once()
        proc.wait(timeout=10)
    finally:
        sender.sock.close()
    assert proc.returncode == 0 and sender.stats["received"] > 0, \
        f"the demo feeder sent nothing the sender reads: exit {proc.returncode}, {sender.stats}"



_ANSI = __import__("re").compile(r"\x1b\[[0-9;?]*[A-Za-z]")


def _visible(line):
    return _ANSI.sub("", line)


def _tui_snapshot():
    return {"speed_mps": 52.0, "gear": 4, "tyre_now": [84.0, 92.0, 66.0, 97.0],
            "tyre_band_now": ["optimal", "hot", "cold", "critical"],
            "fuel": {"level": 42.3, "capacity": 100.0, "per_lap": 3.1, "laps_left": 13.6,
                     "time_left_s": 1265.0},
            "delta_s": -0.42, "ref_s": 92.415, "last_s": 93.102, "best_s": 92.415, "avg_s": 93.01,
            "position": 3, "car_count": 16, "lap": 5, "total_laps": 12}


def _tui(utf8=True, units="metric"):
    speed, temp = snd.UNIT_SETS.get(units, units)
    return snd.Tui(io.StringIO(), size_fn=lambda: (80, 24), speed_unit=speed, temp_unit=temp, utf8=utf8)


def _screen(lines):
    return "\n".join(_visible(line) for line in lines)


def t_the_tui_shows_every_value_in_exactly_the_window_width():
    for width, height in ((40, 20), (80, 24)):
        for utf8 in (True, False):
            lines = _tui(utf8).render(_tui_snapshot(), width, height, [])
            assert len(lines) == height, (width, height, len(lines))
            for line in lines:
                assert len(_visible(line)) == width, f"{width}x{height} utf8={utf8}: {line!r}"
            text = _screen(lines)
            for want in ("GEAR", " 4 ", "187 km/h", "-0.42", "1:32.415", "42.3 L", "13.6 laps", "21:05",
                         "FL", "84", "FR", "92", "RL", "66", "RR", "97", "1:33.102", "1:33.010",
                         "P3/16", "5/12"):
                assert want in text, f"{want!r} missing at {width}x{height} utf8={utf8}:\n{text}"


def t_the_tui_colours_tyres_delta_and_low_fuel():
    snap = _tui_snapshot()
    text = "\n".join(_tui().render(snap, 80, 24, []))
    for colour, value in (("39", "66"), ("40", "84"), ("220", "92"), ("196", "97"), ("40", "-0.42")):
        assert "\x1b[38;5;%sm%s" % (colour, value) in text, f"{value} in colour {colour}: {text!r}"
    snap["delta_s"], snap["fuel"]["laps_left"] = 0.31, 1.5
    text = "\n".join(_tui().render(snap, 80, 24, []))
    assert "\x1b[38;5;196m+0.31" in text, "a slower delta is red"
    assert "\x1b[38;5;196m1.5 laps" in text, "fuel for less than two laps is red"


def t_the_tui_follows_the_units():
    text = _screen(_tui(units="imperial").render(_tui_snapshot(), 80, 24, []))
    assert "116 mph" in text and "183" in text and "km/h" not in text, text
    assert "F" in text and "42.3 L" in text, f"fuel stays in litres: {text}"
    text = _screen(_tui(units=("mph", "c")).render(_tui_snapshot(), 80, 24, []))
    assert "116 mph" in text and "84\u00b0C" in text and "183" not in text, f"mph with degrees C: {text}"


def t_a_tall_window_adds_a_large_gear_speed_and_delta():
    for width, height in ((40, 30), (100, 30)):
        lines = _tui().render(_tui_snapshot(), width, height, [])
        large = [_visible(line) for line in lines if "\u2588" in line]
        assert len(large) == 10 if width < 60 else len(large) == 5, f"{width}x{height}: {large}"
        assert "GEAR 4" in _screen(lines) and "187 km/h" in _screen(lines), "the plain values stay"
    gear_only = [_visible(line) for line in _tui().render(_tui_snapshot(), 40, 22, []) if "\u2588" in line]
    assert len(gear_only) == 5, f"40x22 has room for the large gear and speed only: {gear_only}"
    assert "\u2588" not in "".join(_tui().render(_tui_snapshot(), 40, 20, [])), \
        "at 40x20 the separators win over the large digits"


def t_the_wide_layout_starts_at_sixty_columns():
    def row_with(lines, word):
        return next(_visible(line) for line in lines if word in _visible(line))
    wide = row_with(_tui().render(_tui_snapshot(), 60, 24, []), "GEAR")
    compact = row_with(_tui().render(_tui_snapshot(), 59, 24, []), "GEAR")
    assert "DELTA" in wide and "DELTA" not in compact, (wide, compact)


def t_the_ascii_tui_writes_nothing_above_127():
    long_line = "upload interrupted: Verbindung wurde abgelehnt, f\u00fcr \u00b0 \x07 \x1b[2J"
    for snap in (_tui_snapshot(), None, {"ok": False}):
        for width, height in ((40, 20), (80, 24), (20, 8), (40, 30), (100, 30)):
            for units in ("metric", "imperial"):
                for line in _tui(False, units).render(snap, width, height, [long_line]):
                    bad = [c for c in _visible(line) if ord(c) > 127 or (ord(c) < 32)]
                    assert not bad, f"{width}x{height} {units}: {line!r}"
                    assert "\x07" not in line and "\x1b[2J" not in line, f"a message never controls the terminal: {line!r}"


def t_a_missing_value_shows_two_dashes():
    empty = {k: None for k in _tui_snapshot()}
    for snap in (empty, dict(empty, fuel={"level": None, "laps_left": None, "time_left_s": None},
                             tyre_now=[None] * 4, tyre_band_now=[None] * 4), {"speed_mps": float("nan")}):
        for width, height in ((40, 20), (80, 24)):
            text = _screen(_tui().render(snap, width, height, []))
            assert "GEAR --" in text and "-- km/h" in text and "FL --" in text and "LAST --" in text, text
    for quiet in (None, {"ok": False}):
        text = _screen(_tui().render(quiet, 40, 20, []))
        assert "waiting for GT7" in text and "GEAR" not in text, text
    assert "GEAR" in _screen(_tui().render(dict(_tui_snapshot(), ok=True), 40, 20, [])), "ok: true is live"


def t_the_message_line_shows_the_newest_message_clipped():
    tui = _tui()
    plain = tui.render(_tui_snapshot(), 40, 20, [])
    long_line = "12:00:00 upload interrupted: cannot reach the relay (timed out). Retrying " * 3
    lines = tui.render(_tui_snapshot(), 40, 20, ["12:00:00 older", long_line])
    assert lines[:-1] == plain[:-1], "a message never moves the layout"
    assert _visible(lines[-1]) == long_line[:40], lines[-1]
    assert "older" not in _screen(lines), "only the newest message shows"


def t_the_tui_fits_every_window_size():
    for snap in (_tui_snapshot(), {k: None for k in _tui_snapshot()}, None):
        for utf8 in (True, False):
            tui = _tui(utf8)
            for width in range(1, 121):
                for height in range(1, 41):
                    lines = tui.render(snap, width, height, ["a message"])
                    assert len(lines) == height and all(len(_visible(x)) == width for x in lines), \
                        (width, height, utf8, lines)


def t_a_small_window_says_so():
    for width, height in ((29, 20), (40, 11), (18, 3)):
        text = _screen(_tui().render(_tui_snapshot(), width, height, []))
        assert "too small" in text and "GEAR" not in text, (width, height, text)
    assert "GEAR" in _screen(_tui().render(_tui_snapshot(), 30, 12, [])), "30x12 still shows the values"


def t_a_frame_rewrites_only_changed_lines_and_never_scrolls():
    out, size = io.StringIO(), [(40, 20)]
    tui = snd.Tui(out, size_fn=lambda: size[0], utf8=True)
    tui.start()
    tui.frame(_tui_snapshot())
    first = out.getvalue()
    assert "\x1b[?1049h" in first and "\x1b[?25l" in first and "\x1b[?7l" in first, repr(first)
    out.seek(0); out.truncate()
    tui.frame(_tui_snapshot())
    assert out.getvalue() == "", "an unchanged frame writes nothing"
    tui.frame(dict(_tui_snapshot(), gear=5))
    changed = out.getvalue()
    assert changed.count("\x1b[") >= 1 and changed.count(";1H") == 2 and "\n" not in changed, repr(changed)
    out.seek(0); out.truncate()
    size[0] = (50, 22)
    tui.frame(_tui_snapshot())
    assert out.getvalue().count(";1H") == 23 and "\x1b[2J" in out.getvalue(), "a resize redraws everything"
    tui.stop()


def t_stop_restores_the_terminal_once_and_prints_the_last_messages():
    out = io.StringIO()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.stop()
    assert out.getvalue() == "", "stop before start writes nothing"
    tui.start()
    for i in range(8):
        assert tui.message("message %d" % i)
    out.seek(0); out.truncate()
    tui.stop()
    done = out.getvalue()
    assert "\x1b[?25h" in done and "\x1b[?1049l" in done and "\x1b[?7h" in done, repr(done)
    tail = done[done.index("\x1b[?1049l"):]
    assert "message 7" in tail and "message 3" in tail and "message 2" not in tail, \
        f"the last five messages show after the screen is restored: {done!r}"
    out.seek(0); out.truncate()
    tui.stop()
    tui.frame(_tui_snapshot())
    assert out.getvalue() == "" and not tui.message("late"), "a second stop and a late frame write nothing"


class _FakeTty(io.StringIO):
    encoding = "utf-8"

    def isatty(self):
        return True


def _main_on(stdout, argv, run=None):
    old_out, old_run, old_vt = sys.stdout, snd.Sender.run, snd._enable_vt
    sys.stdout = stdout
    snd._enable_vt = lambda: (lambda: None)
    if run is not None:
        snd.Sender.run = run
    try:
        return snd.main(argv)
    finally:
        sys.stdout, snd.Sender.run, snd._enable_vt = old_out, old_run, old_vt


def t_main_with_tui_restores_the_screen_after_ctrl_c():
    seen = {}

    def run(self, stop, duration=None, status=True):
        seen["status"] = status
        snd._say("a warning while the TUI runs")
        raise KeyboardInterrupt
    out = _FakeTty()
    code = _main_on(out, ["--tui", "--no-dashboard", "--listen", str(_free_udp_port()), "--verbose"], run)
    text = out.getvalue()
    assert code == 0 and seen == {"status": False}, f"the TUI replaces the status line: {seen}"
    assert "\x1b[?1049h" in text and "\x1b[?1049l" in text.split("\x1b[?1049h", 1)[-1], \
        f"the alternate screen opens and closes again: {text!r}"
    after = text[text.rindex("\x1b[?1049l"):]
    assert "\x1b[?25h" in text and "a warning while the TUI runs" in after and "stopped:" in after, repr(text)
    out2 = io.StringIO()
    old = sys.stdout
    sys.stdout = out2
    try:
        snd._say("after the run")
    finally:
        sys.stdout = old
    assert "after the run" in out2.getvalue(), "the message sink is cleared after the run"


def t_a_line_before_start_shows_on_the_first_frame_and_prints_once():
    out = io.StringIO()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    assert not tui.message("08:00:00 practice: no upload"), "before start the caller prints the line"
    tui.start()
    tui.frame(None)
    assert "practice: no upload" in out.getvalue(), "the startup line fills the message row"
    out.seek(0); out.truncate()
    tui.stop()
    assert "practice" not in out.getvalue(), f"a line printed before start is not printed again: {out.getvalue()!r}"


def t_tui_without_the_page_still_feeds_the_dashboard():
    seen = {}

    def run(self, stop, duration=None, status=True):
        seen["feed"] = self.dash
        raise KeyboardInterrupt
    out = _FakeTty()
    try:
        _main_on(out, ["--tui", "--no-dashboard", "--listen", str(_free_udp_port())], run)
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(f"--tui with --no-dashboard must still run the feed: {exc!r}") from exc
    assert isinstance(seen.get("feed"), snd.DashboardFeed), "the TUI reads the feed without the page"
    assert "dashboard:" not in out.getvalue(), "--no-dashboard serves no page"


def t_the_units_switch_reaches_the_tui():
    old, old_vt = sys.stdout, snd._enable_vt
    sys.stdout, snd._enable_vt = _FakeTty(), lambda: (lambda: None)
    try:
        tui = snd._open_tui("mph", "c")
    finally:
        sys.stdout, snd._enable_vt = old, old_vt
    assert tui is not None and (tui.speed_unit, tui.temp_unit) == ("mph", "c") and tui.utf8, \
        "the speed and temperature units reach the TUI on a UTF-8 terminal"
    assert (snd.Tui(io.StringIO()).speed_unit, snd.Tui(io.StringIO()).temp_unit) == ("kmh", "c")


def t_tui_on_a_pipe_prints_the_hint_and_runs():
    code, out = _check(["--tui", "--no-dashboard", "--listen", str(_free_udp_port()), "--duration", "0.2",
                        "--verbose"])
    assert code == 0 and "--tui needs a terminal" in out and "stopped:" in out, out
    assert "\x1b[" not in out, repr(out)


def t_tui_with_check_is_refused():
    err, old = io.StringIO(), sys.stderr
    sys.stderr = err
    try:
        snd.main(["--tui", "--check", "--url", "http://127.0.0.1:9/i", "--code", "D1:a.b"])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError("--tui with --check must be refused")
    finally:
        sys.stderr = old
    assert "--tui" in err.getvalue() and "--check" in err.getvalue(), err.getvalue()


def t_windows_console_gets_vt_processing():
    class Kernel32:
        def __init__(self, mode, ok=True):
            self.mode, self.ok, self.set = mode, ok, None

        def GetStdHandle(self, n):
            assert n in (-11, -10), "the stdout and stdin handles"
            return 7

        def GetConsoleMode(self, handle, ref):
            ref._obj.value = self.mode
            return self.ok

        def SetConsoleMode(self, handle, mode):
            self.set = mode
            return 1

        def FlushConsoleInputBuffer(self, handle):
            self.flushed = handle
            return 1
    k = Kernel32(0x3)
    restore = snd._enable_vt(platform="win32", kernel32=k)
    assert callable(restore) and k.set == 0x7, k.set
    restore()
    assert k.set == 0x3, f"stop puts the console mode back: {k.set}"
    assert getattr(k, "flushed", None) == 7, "keys typed meanwhile are dropped from the console input"
    assert snd._enable_vt(platform="win32", kernel32=Kernel32(0x3, ok=False)) is None, "no console, no TUI"
    assert callable(snd._enable_vt(platform="linux", kernel32=None))



def t_the_tui_reads_the_window_size_from_the_terminal_not_a_stale_columns():
    os.environ["COLUMNS"], old = "200", os.environ.get("COLUMNS")
    real = snd.os.get_terminal_size
    snd.os.get_terminal_size = lambda fd: os.terminal_size((40, 22))
    try:
        assert tuple(snd._terminal_size()) == (40, 22), "a resize must win over an exported COLUMNS"
    finally:
        snd.os.get_terminal_size = real
        if old is None:
            del os.environ["COLUMNS"]
        else:
            os.environ["COLUMNS"] = old


class _Flaky(io.StringIO):
    def __init__(self):
        super().__init__()
        self.fail = 0

    def write(self, text):
        if self.fail:
            self.fail -= 1
            raise OSError("terminal gone")
        return super().write(text)


def t_a_failed_write_still_restores_the_screen():
    out = _Flaky()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    tui.frame(_tui_snapshot())
    out.fail = 1
    tui.frame(dict(_tui_snapshot(), gear=5))
    out.seek(0); out.truncate()
    tui.frame(dict(_tui_snapshot(), gear=5))
    assert out.getvalue().count(";1H") >= 20, "after a failed write the next frame draws every row"
    assert tui.message("still drawing"), "one failed write keeps the TUI"
    out.fail = 3
    for gear in (1, 2, 3):
        tui.frame(dict(_tui_snapshot(), gear=gear))
    out.seek(0); out.truncate()
    tui.frame(_tui_snapshot())
    assert out.getvalue() == "", "after three failed writes in a row the TUI stops drawing"
    assert not tui.message("printed by the caller"), "and the status lines print again"
    tui.stop()
    assert "\x1b[?1049l" in out.getvalue() and "\x1b[?25h" in out.getvalue(), \
        f"once on the alternate screen, stop always leaves it: {out.getvalue()!r}"


def t_typed_keys_neither_echo_nor_buffer_while_the_tui_runs():
    try:
        import termios
    except ImportError:
        return  # no termios on Windows: its console does not echo into the alternate screen
    master, slave = os.openpty()
    old_fg = snd._foreground
    snd._foreground = lambda fd: True
    try:
        before = termios.tcgetattr(slave)
        tui = snd.Tui(io.StringIO(), size_fn=lambda: (40, 20), utf8=True, keys_fd=slave)
        tui.start()
        lflag = termios.tcgetattr(slave)[3]
        assert not lflag & termios.ECHO and not lflag & termios.ICANON, "typed keys must not draw"
        assert lflag & termios.ISIG, "Ctrl+C still interrupts"
        attrs = termios.tcgetattr(slave)
        off = bytes([os.fpathconf(slave, "PC_VDISABLE") % 256])
        assert attrs[6][termios.VSUSP] == off and attrs[6][termios.VQUIT] == off, \
            "Ctrl+Z and Ctrl+\\ do nothing while the TUI runs"
        assert not attrs[0] & (termios.IXON | termios.IXOFF), "Ctrl+S never freezes the screen"
        os.write(master, b"ls\n")
        time.sleep(0.1)
        tui.stop()
        assert termios.tcgetattr(slave) == before, "stop restores the terminal's key settings"
        os.set_blocking(slave, False)
        try:
            left = os.read(slave, 100)
        except BlockingIOError:
            left = b""
        assert left == b"", f"keys typed into the TUI never reach the shell afterwards: {left!r}"
    finally:
        snd._foreground = old_fg
        os.close(master); os.close(slave)


def t_a_background_job_never_touches_the_terminal_settings():
    try:
        import termios
    except ImportError:
        return  # no termios on Windows
    master, slave = os.openpty()
    old_fg = snd._foreground
    snd._foreground = lambda fd: False
    try:
        before = termios.tcgetattr(slave)
        tui = snd.Tui(io.StringIO(), size_fn=lambda: (40, 20), utf8=True, keys_fd=slave)
        tui.start()
        assert termios.tcgetattr(slave) == before, "a background job must not change the settings (SIGTTOU)"
        tui.stop()
        snd._restore_keys(slave, [0, 0, 0, 0, 0, 0, before[6]])
        assert termios.tcgetattr(slave) == before, "nor restore them from the background"
    finally:
        snd._foreground = old_fg
        os.close(master); os.close(slave)
    assert snd._foreground(-1) is False, "a bad descriptor is never the foreground"


def t_the_cursor_parks_on_the_first_row_and_a_full_redraw_comes_every_five_seconds():
    out, now = io.StringIO(), [0.0]
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True, clock=lambda: now[0])
    tui.start()
    tui.frame(_tui_snapshot())
    assert out.getvalue().endswith("\x1b[1;1H"), "after a frame the cursor waits where it cannot scroll"
    out.seek(0); out.truncate()
    now[0] = 4.9
    tui.frame(_tui_snapshot())
    assert out.getvalue() == "", "an unchanged frame writes nothing"
    now[0] = 5.0
    tui.frame(_tui_snapshot())
    assert out.getvalue().count(";1H") == 21, f"every 5 s all rows are drawn again: {out.getvalue().count(';1H')}"
    tui.stop()


class _Stop:
    def __init__(self, turns):
        self.turns, self.waits = turns, []

    def is_set(self):
        return len(self.waits) >= self.turns

    def wait(self, seconds):
        self.waits.append(seconds)


def t_a_failing_frame_is_skipped_and_the_next_one_redraws():
    out = io.StringIO()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    tui.frame(_tui_snapshot())
    calls = []

    def snapshot():
        calls.append(1)
        if len(calls) == 1:
            raise ValueError("odd snapshot")
        return _tui_snapshot()
    out.seek(0); out.truncate()
    tui.follow(snapshot, _Stop(2)).join(5)
    assert len(calls) == 2, f"the thread survives a failing frame: {calls}"
    assert out.getvalue().count(";1H") >= 20 and "Traceback" not in out.getvalue(), \
        "the frame after a failure draws every row"
    tui.stop()


def t_the_frame_interval_stretches_while_the_upload_queue_waits():
    tui = snd.Tui(io.StringIO(), size_fn=lambda: (40, 20), utf8=True)
    busy = [False]
    stop = _Stop(3)

    def snapshot():
        busy[0] = len(stop.waits) >= 1
        return None
    tui.follow(snapshot, stop, busy=lambda: busy[0]).join(5)
    assert stop.waits == [0.5, 2.0, 2.0], f"2 s between frames while uploads wait: {stop.waits}"


class _Stalled(io.StringIO):
    def __init__(self):
        super().__init__()
        self.release, self.entered = threading.Event(), threading.Event()

    def write(self, text):
        if "racecast" in text:
            self.entered.set()
            self.release.wait(5)
        return super().write(text)


def t_a_stalled_terminal_never_blocks_a_status_line():
    out = _Stalled()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    drawer = threading.Thread(target=tui.frame, args=(_tui_snapshot(),), daemon=True)
    drawer.start()
    assert out.entered.wait(5)
    t0 = time.monotonic()
    tui.message("upload interrupted")
    took = time.monotonic() - t0
    out.release.set()
    drawer.join(5)
    tui.stop()
    assert took < 0.5, f"a status line waited {took:.1f} s for the terminal"


def t_a_c_locale_draws_ascii():
    tty = _FakeTty()
    for env, utf8 in (({"LANG": "C"}, False), ({"LC_ALL": "POSIX", "LANG": "en_US.UTF-8"}, False),
                      ({"LC_CTYPE": "C", "LANG": "de_DE.UTF-8"}, False),
                      ({"LC_ALL": "en_US.UTF-8", "LANG": "C"}, True), ({"LANG": "C.UTF-8"}, True), ({}, True)):
        assert snd._draws_utf8(tty, env) is utf8, env
    assert snd._draws_utf8(io.StringIO(), {"LANG": "en_US.UTF-8"}) is False, "a non-UTF-8 stdout stays ASCII"


def t_sigterm_restores_the_screen():
    import signal
    seen = {}

    def run(self, stop, duration=None, status=True):
        handler = signal.getsignal(signal.SIGTERM)
        seen["installed"] = callable(handler) and handler not in (signal.SIG_DFL, signal.SIG_IGN)
        if seen["installed"]:
            handler(signal.SIGTERM, None)
    old_stop = snd.Tui.stop

    def stop(self):
        seen["during_stop"] = signal.getsignal(signal.SIGTERM)
        old_stop(self)
    before = signal.getsignal(signal.SIGTERM)
    out = _FakeTty()
    snd.Tui.stop = stop
    try:
        _main_on(out, ["--tui", "--no-dashboard", "--listen", str(_free_udp_port())], run)
    except SystemExit:
        pass  # what SIGTERM is meant to raise
    else:
        raise AssertionError("SIGTERM must end the sender")
    finally:
        snd.Tui.stop = old_stop
    assert seen.get("during_stop") == signal.SIG_IGN, f"a second SIGTERM cannot cut the restore: {seen}"
    assert seen.get("installed"), "the TUI installs a SIGTERM handler"
    assert "\x1b[?1049l" in out.getvalue().split("\x1b[?1049h", 1)[-1], f"the screen is restored: {out.getvalue()!r}"
    assert signal.getsignal(signal.SIGTERM) == before, "the old handler is back"


def t_the_tui_keeps_drawing_through_the_shutdown_flush():
    seen = {}
    old_flush = snd.flush

    def flush(up, poster, wait=10.0):
        sink = snd._say_sink
        seen["message"] = sink is not None and list(sink._messages)[-1:]
        drawer = [t for t in threading.enumerate() if t.name == "tui"]
        for t in drawer:
            t.join(1.0)
        seen["drawing"] = any(t.is_alive() for t in drawer)
        return True

    def run(self, stop, duration=None, status=True):
        stop.set()
    snd.flush = flush
    try:
        _main_on(_FakeTty(), ["--tui", "--no-dashboard", "--url", "http://127.0.0.1:9/i", "--key", "k",
                              "--name", "n", "--listen", str(_free_udp_port())], run)
    finally:
        snd.flush = old_flush
    assert seen.get("drawing"), f"the TUI still draws while the last packets go out: {seen}"
    assert seen["message"] and "stopping: sending the last packets" in seen["message"][0], seen


def t_invisible_and_wide_characters_never_break_the_row():
    odd = "a\u200bb\ufeffc\u2028d\u2029e\ue000f\U000f0000g\u65e5\u672ch\ud800i" * 4
    for utf8 in (True, False):
        lines = _tui(utf8).render(_tui_snapshot(), 40, 20, [odd])
        last = _visible(lines[-1])
        assert len(last) == 40 and all(unicodedata.category(c) not in ("Cf", "Cs", "Co", "Zl", "Zp") for c in last), \
            (utf8, repr(last))
        assert all(unicodedata.east_asian_width(c) not in "WF" for c in last), (utf8, repr(last))


def t_a_none_handler_is_left_alone():
    import signal
    before = signal.getsignal(signal.SIGTERM)
    try:
        snd._restore_signals({signal.SIGTERM: None})
    except TypeError as exc:
        raise AssertionError(f"a None handler must be skipped: {exc}") from exc
    assert signal.getsignal(signal.SIGTERM) == before, "a handler Python did not install stays as it is"


def t_lang_c_draws_ascii_also_after_pythons_locale_coercion():
    import subprocess
    env = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT") if k in os.environ}
    env["LANG"] = "C"
    code = ("import importlib.util, io, sys\n"
            "spec = importlib.util.spec_from_file_location('s', sys.argv[1])\n"
            "m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)\n"
            "t = io.TextIOWrapper(io.BytesIO(), encoding='utf-8')\n"
            "print(m._draws_utf8(t))\n")
    out = subprocess.run([sys.executable, "-c", code, os.path.join(ROOT, "src", "relay", "racecast-sender.py")],
                         env=env, capture_output=True, text=True, timeout=60, errors="replace")
    assert out.stdout.strip() == "False", f"LANG=C draws ASCII: {out.stdout!r} {out.stderr[-300:]!r}"
    for env, utf8 in (({"LC_CTYPE": "C.UTF-8"}, False), ({"LC_CTYPE": "C.UTF-8", "LANG": "POSIX"}, False),
                      ({"LC_CTYPE": "C.UTF-8", "LANG": "en_US.UTF-8"}, True),
                      ({"LC_ALL": "C", "LC_CTYPE": "en_US.UTF-8"}, False)):
        assert snd._draws_utf8(_FakeTty(), env) is utf8, env


def t_a_message_while_stop_runs_is_never_lost():
    out = io.StringIO()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    real = tui._out_lock
    said = []

    class Gate:
        def __enter__(self):
            real.acquire()
            if not said:
                said.append(tui.message("late warning"))

        def __exit__(self, *exc):
            real.release()
    tui._out_lock = Gate()
    tui.stop()
    assert said == [True] and "late warning" in out.getvalue().split("\x1b[?1049l", 1)[-1], \
        f"a line said while stop runs is printed after the restore: {said} {out.getvalue()!r}"


def t_lines_after_a_failed_write_are_printed_after_the_restore():
    out = _Flaky()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    out.fail = 1
    tui.frame(_tui_snapshot())
    assert tui.message("upload interrupted"), "the TUI still owns the screen, so it keeps the line"
    tui.stop()
    assert "upload interrupted" in out.getvalue().split("\x1b[?1049l", 1)[-1], out.getvalue()


def _cells_shown(text):
    cells = 0
    for i, c in enumerate(text):
        if unicodedata.category(c) in ("Mn", "Me", "Cf", "Cn"):
            continue
        cells += 2 if unicodedata.east_asian_width(c) in "WF" or text[i + 1:i + 2] == "\ufe0f" else 1
    return cells


def t_marks_and_emoji_never_break_the_row():
    odd = "e\u0301 \u2764\ufe0f ok \u20dd x\u0378y \u263a\ufe0f" * 4
    for utf8 in (True, False):
        last = _visible(_tui(utf8).render(_tui_snapshot(), 40, 20, [odd])[-1])
        assert _cells_shown(last) == 40, f"utf8={utf8}: {last!r} shows {_cells_shown(last)} cells"
        assert "\u2764" not in last and "\u263a" not in last, f"an emoji shown in two cells becomes ?: {last!r}"


def t_a_failing_busy_check_keeps_the_frames_coming():
    tui = snd.Tui(io.StringIO(), size_fn=lambda: (40, 20), utf8=True)
    stop, frames = _Stop(3), []

    def busy():
        raise RuntimeError("queue gone")
    tui.follow(lambda: frames.append(1), stop, busy=busy).join(5)
    assert len(frames) == 3 and stop.waits == [0.5, 0.5, 0.5], (frames, stop.waits)


def t_the_first_error_of_each_kind_shows_once_on_the_message_line():
    tui = snd.Tui(io.StringIO(), size_fn=lambda: (40, 20), utf8=True)
    tui.start()
    errors = [ValueError("odd snapshot"), ValueError("odd again"), KeyError("fuel")]

    def snapshot():
        raise errors.pop(0)
    tui.follow(snapshot, _Stop(3)).join(5)
    shown = [m for m in tui._messages if "Error" in m]
    tui.stop()
    assert len(shown) == 2 and "ValueError: odd snapshot" in shown[0] and "KeyError" in shown[1], shown


class _LeaveWatch(io.StringIO):
    def __init__(self):
        super().__init__()
        self.tui, self.seen = None, {}

    def write(self, text):
        if "\x1b[?1049l" in text:
            import signal
            self.seen = {"sigint": signal.getsignal(signal.SIGINT), "entered": self.tui._entered}
        return super().write(text)


def t_stop_ignores_ctrl_c_until_the_screen_is_back():
    import signal
    out = _LeaveWatch()
    tui = snd.Tui(out, size_fn=lambda: (40, 20), utf8=True)
    out.tui = tui
    before = signal.getsignal(signal.SIGINT)
    tui.start()
    tui.stop()
    assert out.seen == {"sigint": signal.SIG_IGN, "entered": True}, \
        f"Ctrl+C cannot cut the restore, which runs as the owner of the screen: {out.seen}"
    assert signal.getsignal(signal.SIGINT) == before, "Ctrl+C works again after stop"


def t_an_ignored_signal_stays_ignored():
    import signal
    names = [n for n in ("SIGTERM", "SIGHUP") if hasattr(signal, n)]
    old = {n: signal.signal(getattr(signal, n), signal.SIG_IGN) for n in names}
    try:
        taken = snd._exit_on_signals()
        assert taken == {} and all(signal.getsignal(getattr(signal, n)) == signal.SIG_IGN for n in names), \
            f"nohup's ignored SIGHUP is not turned into an exit: {taken}"
    finally:
        for n, h in old.items():
            signal.signal(getattr(signal, n), h)

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
