#!/usr/bin/env python3
"""Feed offset estimate from the HLS playlist time (#1456).
Run: python3 tests/test_feed_offset.py"""
import datetime, importlib.util, json, logging, os, shutil, subprocess, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
spec = importlib.util.spec_from_file_location(
    "irofeeds_offset", os.path.join(ROOT, "src", "relay", "racecast-feeds.py"))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
logging.disable(logging.CRITICAL)

T0 = datetime.datetime(2026, 12, 9, 6, 0, 0, tzinfo=datetime.timezone.utc).timestamp()

# YouTube: one date-time at the window start, the edge is it plus every #EXTINF after it.
YOUTUBE = ("#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:5\n#EXT-X-MEDIA-SEQUENCE:100\n"
           "#EXT-X-PROGRAM-DATE-TIME:2026-12-09T06:00:00.000+00:00\n"
           "#EXTINF:5.005,\nhttps://h/sq/100/seg.ts\n#EXTINF:5.005,\nhttps://h/sq/101/seg.ts\n"
           "#EXTINF:4.99,\nhttps://h/sq/102/seg.ts\n")
# Twitch: a date-time on every segment, plus prefetch hints that are not segments yet.
TWITCH = ("#EXTM3U\n#EXT-X-TARGETDURATION:6\n"
          "#EXT-X-PROGRAM-DATE-TIME:2026-12-09T05:59:56.000Z\n#EXTINF:2.000,live\nhttps://t/a.ts\n"
          "#EXT-X-PROGRAM-DATE-TIME:2026-12-09T05:59:58.000Z\n#EXTINF:2.000,live\nhttps://t/b.ts\n"
          "#EXT-X-TWITCH-PREFETCH:https://t/c.ts\n")
NO_TIME = "#EXTM3U\n#EXT-X-TARGETDURATION:5\n#EXTINF:5.0,\nseg.ts\n"


def t_the_youtube_edge_is_the_date_time_plus_every_segment_after_it():
    assert m.playlist_edge_time(YOUTUBE) == T0 + 15.0, m.playlist_edge_time(YOUTUBE)


def t_the_twitch_edge_is_the_last_date_time_plus_its_segment():
    assert m.playlist_edge_time(TWITCH) == T0, "prefetch hints are no segment yet"


def t_a_playlist_without_a_date_time_has_no_edge():
    assert m.playlist_edge_time(NO_TIME) is None
    assert m.playlist_edge_time("") is None
    bad = YOUTUBE.replace("2026-12-09T06:00:00.000+00:00", "yesterday")
    assert m.playlist_edge_time(bad) is None, "an unreadable date-time gives no edge, not a wrong one"
    assert m.playlist_edge_time(YOUTUBE.replace("#EXTINF:4.99,", "#EXTINF:-inf,")) is None, \
        "an endless duration would reach /status as Infinity and break the panel's JSON"
    late_bad = TWITCH.replace("2026-12-09T05:59:58.000Z", "soon")
    assert m.playlist_edge_time(late_bad) is None, "an older date-time would put the edge too early"


def t_the_offset_is_the_mean_platform_lag_plus_the_relay_lag():
    assert m.feed_offset_s([2.4, 5.0, 2.6, 5.2], 3.0) == 6.8, \
        "the playlist refreshes per segment, so its lag is a sawtooth and the mean is the lag"
    assert m.feed_offset_s([], 3.0) is None, "no playlist read yet: no estimate"


def t_the_relay_lag_is_the_obs_backlog_else_the_prebuffer_else_the_streamlink_hold():
    assert m.feed_relay_lag_s(4.2, fanout=True, prebuffer_s=3.0, hold_s=10.0) == 4.2, \
        "OBS's backlog already holds the prebuffer and streamlink's live-edge hold"
    assert m.feed_relay_lag_s(None, fanout=True, prebuffer_s=3.0, hold_s=10.0) == 3.0, \
        "no consumer attached yet: OBS joins prebuffer seconds behind the live edge"
    assert m.feed_relay_lag_s(None, fanout=False, prebuffer_s=3.0, hold_s=10.0) == 10.0, \
        "direct serve: OBS plays from streamlink's live-edge hold"


def _feed():
    return m.Feed("A", 53001, 0, lambda: ["https://youtu.be/x"], tempfile.mkdtemp())


def t_the_feed_keeps_a_window_of_playlist_lags_while_it_serves():
    f = _feed()
    f.offset_source = lambda: YOUTUBE
    for k in range(m.FEED_OFFSET_SAMPLES + 2):
        f.poll_offset(T0 + 15.0 + k)
    assert list(f.offset_lags) == [float(k) for k in range(2, m.FEED_OFFSET_SAMPLES + 2)], \
        f"the newest {m.FEED_OFFSET_SAMPLES} lags: {list(f.offset_lags)}"
    f.offset_source = None
    f.poll_offset(T0 + 30.0)
    assert list(f.offset_lags) == [], "the serve ended: the next one starts a fresh window"


def t_a_failed_or_dateless_read_adds_no_lag():
    f = _feed()
    def boom():
        raise OSError("403")
    f.offset_source = boom
    f.poll_offset(T0 + 20.0)
    f.offset_source = lambda: NO_TIME
    f.poll_offset(T0 + 20.0)
    assert list(f.offset_lags) == [], list(f.offset_lags)


def t_a_read_that_outlasts_its_serve_adds_no_lag():
    f = _feed()
    def slow():
        f.offset_source = lambda: YOUTUBE     # the next serve started during the read
        return YOUTUBE
    f.offset_source = slow
    f.poll_offset(T0 + 20.0)
    assert list(f.offset_lags) == [], "the old serve's lag would open the new serve's window"


def t_a_truncated_playlist_adds_no_lag():
    f = _feed()
    f.offset_source = lambda: None
    f.poll_offset(T0 + 20.0)
    assert list(f.offset_lags) == [], "a body cut at the read cap would put the edge too early"


def t_the_youtube_source_follows_the_master_to_its_media_playlist():
    master = "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=1\nv/index.m3u8\n"
    seen = []
    def get(url):
        seen.append(url)
        return master if url.endswith("master.m3u8") else YOUTUBE
    src = m.offset_playlist_source("https://h/a/master.m3u8", get)
    assert src() == YOUTUBE and src() == YOUTUBE
    assert seen == ["https://h/a/master.m3u8", "https://h/a/v/index.m3u8", "https://h/a/v/index.m3u8"], \
        f"the master is read once, then only the media playlist: {seen}"


def t_a_body_at_the_read_cap_counts_as_truncated():
    assert m.complete_playlist(b"x" * m.OFFSET_PLAYLIST_CAP, m.OFFSET_PLAYLIST_CAP) is None
    assert m.complete_playlist(b"#EXTM3U\n", m.OFFSET_PLAYLIST_CAP) == "#EXTM3U\n"


def t_the_twitch_playlist_url_comes_from_streamlink_with_the_viewer_token():
    cmd = m.twitch_stream_url_cmd("https://www.twitch.tv/x", "tok", "full")
    assert cmd[1] == "--stream-url" and cmd[-3:] == ["--", "https://www.twitch.tv/x", m.quality_twitch_selector("full")], cmd
    assert "Authorization=OAuth tok" in cmd, cmd
    assert "Authorization=OAuth" not in " ".join(m.twitch_stream_url_cmd("https://www.twitch.tv/x", None, "full"))


def t_the_twitch_source_resolves_again_after_a_failed_read():
    runs, gets = [], []
    def run(cmd):
        runs.append(cmd)
        return "[cli][info] Found matching plugin twitch\nhttps://usher/p%d.m3u8\n" % len(runs)
    def get(url):
        gets.append(url)
        if url.endswith("p1.m3u8") and len(gets) == 2:
            raise OSError("403 token expired")
        return TWITCH
    src = m.twitch_offset_source("https://www.twitch.tv/x", None, "full", resolve=run, get=get)
    assert src() == TWITCH
    try:
        src()
        raise AssertionError("a failed read reaches poll_offset, which skips the sample")
    except OSError:
        pass
    assert src() == TWITCH
    assert gets == ["https://usher/p1.m3u8", "https://usher/p1.m3u8", "https://usher/p2.m3u8"], gets
    assert len(runs) == 2, "the expired playlist URL is resolved once more"


def t_a_twitch_resolve_without_a_url_waits_before_the_next():
    now, runs = [100.0], []
    def resolve(cmd):
        runs.append(cmd)
        return "error: No playable streams found\n" if len(runs) == 1 else "https://usher/p.m3u8\n"
    src = m.twitch_offset_source("https://www.twitch.tv/x", None, "full", resolve=resolve,
                                 get=lambda url: TWITCH, clock=lambda: now[0])
    assert src() is None
    now[0] += m.TWITCH_RESOLVE_RETRY_S - 1
    assert src() is None and len(runs) == 1, "no streamlink start every 5 s for a channel that is not live"
    now[0] += 1
    assert src() == TWITCH and len(runs) == 2


def t_a_new_serve_between_two_polls_starts_a_fresh_window():
    f = _feed()
    f.offset_source = lambda: YOUTUBE
    f.poll_offset(T0 + 25.0)
    f.offset_source = lambda: YOUTUBE     # a quick re-serve, no poll saw the gap
    assert list(f.offset_lags) == [], f"the old stint's lags leave with its source: {list(f.offset_lags)}"
    f.poll_offset(T0 + 17.0)
    assert list(f.offset_lags) == [2.0], f"only the new serve's lag counts: {list(f.offset_lags)}"


def t_a_twitch_url_that_never_reads_waits_before_the_next_resolve():
    now, runs = [100.0], []
    def resolve(cmd):
        runs.append(cmd)
        return "https://usher/p.m3u8\n"
    def get(url):
        raise OSError("403")
    src = m.twitch_offset_source("https://www.twitch.tv/x", None, "full", resolve=resolve,
                                 get=get, clock=lambda: now[0])
    for _ in range(12):                  # one minute of 5 s polls
        try:
            src()
        except OSError:
            pass  # poll_offset skips a failed read
        now[0] += 5.0
    assert len(runs) <= 2, f"a playlist that never reads starts streamlink at most once a minute: {len(runs)}"


def _redirect_to(location):
    import http.server, threading
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", location)
            self.end_headers()
        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def t_a_playlist_read_never_follows_a_redirect_to_http():
    import urllib.error
    target = _redirect_to("http://127.0.0.1:9/sq.m3u8")
    url = f"http://127.0.0.1:{target.server_port}/p.m3u8"
    try:
        for read in (m._read_playlist, m._get_manifest):
            try:
                read(url)
                raise AssertionError(f"{read.__name__} followed a redirect to http")
            except urllib.error.URLError as e:
                assert "non-https redirect" in str(e), f"{read.__name__} must refuse the http hop: {e}"
    finally:
        target.shutdown()
    req = m.Request("https://h/p.m3u8")
    nxt = m._HttpsOnlyRedirect().redirect_request(req, None, 302, "Found", {}, "https://h2/p.m3u8")
    assert nxt is not None and nxt.full_url == "https://h2/p.m3u8", "an https redirect is still followed"


def t_the_status_reports_the_feed_offset_of_a_serving_feed():
    f = _feed()
    f.phase = "serving"
    f.offset_lags.extend([3.0, 5.0])
    assert m.feed_offset_status(f, backlog_s=4.0, prebuffer_s=3.0) == {"feed_offset_s": 8.0}
    f.phase = "connecting"
    assert m.feed_offset_status(f, backlog_s=4.0, prebuffer_s=3.0) == {"feed_offset_s": None}, \
        "a feed that does not serve has no picture to be late"



def t_the_tower_reads_the_offset_of_the_feed_on_air():
    import types
    a, b = _feed(), _feed()
    a.phase = b.phase = "serving"
    a.offset_lags.extend([5.0])
    b.offset_lags.extend([1.0])
    live = ["B"]
    relay = types.SimpleNamespace(A=a, B=b, live_feed=lambda: live[0],
                                  _backlog_status=lambda k, f: {"backlog_s": 2.0},
                                  _prebuffer_of=lambda f: 3.0)
    assert m.Relay.tower_offset(relay) == {"feed": "B", "offset_s": 3.0, "estimate_s": 3.0, "correction_s": None,
                                          "serving": True}, m.Relay.tower_offset(relay)
    live[0] = None
    assert m.Relay.tower_offset(relay) is None, "solo has no feed change to follow"
    live[0] = "A"
    a.phase = "connecting"
    assert m.Relay.tower_offset(relay) == {"feed": "A", "offset_s": None, "estimate_s": None, "correction_s": None,
                                          "serving": False}, \
        "a feed that does not serve gives no offset and says so"


def t_a_sync_correction_belongs_to_its_row_and_url():
    path = os.path.join(tempfile.mkdtemp(), "tower-sync.json")
    store = m.TowerSync(path)
    assert store.get(2, "https://y/1") is None
    store.put(2, "https://y/1", 1.4, "director:ann")
    assert store.get(2, "https://y/1") == 1.4
    assert store.get(2, "https://y/other") is None, "a row with another URL drops the correction"
    assert store.get(3, "https://y/1") is None, "another row has none"
    assert m.TowerSync(path).get(2, "https://y/1") == 1.4, "it survives a relay restart"
    store.clear(2)
    assert store.get(2, "https://y/1") is None and m.TowerSync(path).get(2, "https://y/1") is None
    store.put(1, "https://twitch.tv/a", 0.8, "director:ann")
    store.clear_all()
    assert m.TowerSync(path).get(1, "https://twitch.tv/a") is None, "a fresh event drops every correction"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{broken")
    assert m.TowerSync(path).get(2, "https://y/1") is None, "a broken file reads as no correction"


def _sync_relay(est=5.0, row=1, rows=("https://y/0", "https://y/1"), store=None):
    import types
    a = _feed()
    a.phase = "serving"
    if est is not None:
        a.offset_lags.extend([est])
    src = types.SimpleNamespace(get=lambda: list(rows))
    relay = types.SimpleNamespace(A=a, B=_feed(), live_feed=lambda: "A", source=src,
                                  on_air_row_idx=lambda: row, tower_sync=store,
                                  _backlog_status=lambda k, f: {"backlog_s": 0.0},
                                  _prebuffer_of=lambda f: 0.0)
    relay.tower_offset = lambda: m.Relay.tower_offset(relay)
    return relay


def t_the_tower_offset_adds_the_rows_sync_correction():
    store = m.TowerSync(os.path.join(tempfile.mkdtemp(), "tower-sync.json"))
    relay = _sync_relay(store=store)
    assert m.Relay.tower_offset(relay) == {"feed": "A", "offset_s": 5.0, "estimate_s": 5.0,
                                          "correction_s": None, "serving": True}
    store.put(1, "https://y/1", 2.5, "director:ann")
    got = m.Relay.tower_offset(relay)
    assert got["offset_s"] == 7.5 and got["correction_s"] == 2.5, f"the sync shifts the estimate: {got}"
    store.put(1, "https://y/1", -9.0, "director:ann")
    assert m.Relay.tower_offset(relay)["offset_s"] == 0.0, "a correction never makes the delay negative"
    store.put(1, "https://y/1", 2.5, "director:ann")
    assert m.Relay.tower_offset(_sync_relay(store=store, row=-1))["correction_s"] is None, \
        "a negative row never reads a row from the end"


def t_the_director_sync_stores_the_difference_to_the_estimate():
    store = m.TowerSync(os.path.join(tempfile.mkdtemp(), "tower-sync.json"))
    relay = _sync_relay(store=store)
    since = {"A1": 7.3}
    svc = types_ns(since_line=since.get, log=lambda *a, **k: None)
    code, body = m.tower_sync_post(relay, svc, {"entry": "A1"}, "director:ann")
    assert code == 200 and body["correction_s"] == 2.3 and body["measured_s"] == 7.3, (code, body)
    assert store.get(1, "https://y/1") == 2.3
    code, body = m.tower_sync_post(relay, svc, {"entry": "A1"}, "race_control:dave")
    assert code == 403, "the director syncs, Race Control does not"
    code, body = m.tower_sync_post(relay, svc, {"entry": "B2"}, "director:ann")
    assert code == 409 and "crossed" in body["error"], body
    since["A1"] = 130.0
    code, body = m.tower_sync_post(relay, svc, {"entry": "A1"}, "director:ann")
    assert code == 409 and "120" in body["error"], body
    code, body = m.tower_sync_post(relay, svc, {"entry": 5}, "director:ann")
    assert code == 400, "an entry is a name"
    code, body = m.tower_sync_post(_sync_relay(store=store, est=None), svc, {"entry": "A1"}, "director:ann")
    assert code == 409 and "offset" in body["error"], body
    code, body = m.tower_sync_post(relay, svc, {"clear": True}, "director:ann")
    assert code == 200 and store.get(1, "https://y/1") is None, "clear drops the row's correction"


def types_ns(**kw):
    import types
    return types.SimpleNamespace(**kw)


def _health_line(feed):
    node = shutil.which("node")
    if not node:
        print("  (node not installed, JS check skipped)")
        return None
    with open(os.path.join(ROOT, "src", "director", "director-panel.html"), encoding="utf-8") as fh:
        page = fh.read()
    i = page.index("\nfunction healthLine(") + 1
    j = page.index("\n}\n", i) + 3
    js = ("const FEED_PLATFORM_TAG = {youtube: 'YT'}; const fmtDur = s => s + 's';"
          "const qualityHeight = () => null; const escapeHtml = s => s;\n" + page[i:j]
          + f"\nprocess.stdout.write(healthLine('Feed A', {json.dumps(feed)}));")
    proc = subprocess.run([node, "-"], input=js, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=30)
    assert proc.returncode == 0, f"the health line must render for {feed}: {proc.stderr[-300:]}"
    return proc.stdout


def t_the_panel_shows_the_offset_of_a_serving_feed():
    serving = {"state": "serving", "stint": 2, "state_age_s": 60, "platform": "youtube",
               "feed_offset_s": 7.94}
    line = _health_line(serving)
    if line is None:
        return
    assert "feed offset ~7.9 s" in line, line
    assert "feed offset" not in _health_line(dict(serving, feed_offset_s=None)), \
        "no estimate yet: nothing to show"



def _floor(channels, tracker_ids=None, resolve=None, playlists=None, clock=None):
    reads = []
    def read(url):
        reads.append(url)
        body = (playlists or {}).get(url)
        if isinstance(body, Exception):
            raise body
        return body
    tracker = types_ns(lookup=(tracker_ids or {}).get)
    src = types_ns(get=lambda: list(channels))
    fl = m.BroadcastFloor(src, tracker, cookies=None,
                          resolve=resolve or (lambda vid: f"https://hls/{vid}.m3u8"),
                          read=read, twitch_source=lambda login: (lambda: read(f"https://tw/{login}.m3u8")))
    return fl, reads


def _media(edge_iso, seg=2.0):
    return f"#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-PROGRAM-DATE-TIME:{edge_iso}\n#EXTINF:{seg},\nseg1.ts\n"


def t_the_broadcast_floor_reads_the_leagues_live_playlist():
    edge = datetime.datetime(2026, 12, 10, 20, 0, 0, tzinfo=datetime.timezone.utc)
    body = _media(edge.isoformat())
    fl, reads = _floor([("youtube", "https://youtube.com/@league")], {"https://youtube.com/@league": ["vid1"]},
                       playlists={"https://hls/vid1.m3u8": body})
    assert fl.floor_s() is None, "nothing before the first read"
    fl.poll(now=edge.timestamp() + 2.0 + 4.0)
    fl.poll(now=edge.timestamp() + 2.0 + 6.0)
    assert fl.floor_s() == 5.0, f"the mean lag of the playlist edge: {fl.floor_s()}"
    assert reads == ["https://hls/vid1.m3u8"] * 2, f"only the broadcast's playlist is read: {reads}"


def t_the_broadcast_floor_drops_when_the_broadcast_ends():
    edge = datetime.datetime(2026, 12, 10, 20, 0, 0, tzinfo=datetime.timezone.utc)
    ids = {"https://youtube.com/@league": ["vid1"]}
    fl, _reads = _floor([("youtube", "https://youtube.com/@league")], ids,
                        playlists={"https://hls/vid1.m3u8": _media(edge.isoformat()),
                                   "https://hls/vid2.m3u8": _media(edge.isoformat())})
    fl.poll(now=edge.timestamp() + 6.0)
    assert fl.floor_s() == 4.0, fl.floor_s()
    ids["https://youtube.com/@league"] = ["vid2"]
    fl.poll(now=edge.timestamp() + 10.0)
    assert fl.floor_s() == 8.0, "a new broadcast starts a fresh window"
    ids["https://youtube.com/@league"] = []
    fl.poll(now=edge.timestamp() + 12.0)
    assert fl.floor_s() is None, "no live broadcast, no floor"


def t_a_simulated_broadcast_channel_has_no_playlist_to_resolve():
    resolves = []
    fl, reads = _floor([("youtube", "sim://broadcast")], {"sim://broadcast": ["sim:broadcast"]},
                       resolve=lambda vid: resolves.append(vid))
    old = os.environ.get(m.simulation.FLAG)
    os.environ[m.simulation.FLAG] = "1"
    try:
        fl.poll(now=1.0)
    finally:
        if old is None:
            del os.environ[m.simulation.FLAG]
        else:
            os.environ[m.simulation.FLAG] = old
    assert not resolves and not reads, f"a stand-in channel is neither resolved nor read: {resolves} {reads}"
    assert fl.floor_s() is None, "no measured floor in simulation"
    fl.poll(now=2.0)
    assert resolves == ["sim:broadcast"], "outside simulation the id is resolved like any other"


def t_a_failed_broadcast_read_resolves_again_and_never_raises():
    edge = datetime.datetime(2026, 12, 10, 20, 0, 0, tzinfo=datetime.timezone.utc)
    resolves = []
    def resolve(vid):
        resolves.append(vid)
        return None if len(resolves) == 1 else f"https://hls/{vid}.m3u8"
    pl = {"https://hls/vid1.m3u8": OSError("gone")}
    fl, _reads = _floor([("youtube", "c")], {"c": ["vid1"]}, resolve=resolve, playlists=pl)
    fl.poll(now=edge.timestamp())
    assert fl.floor_s() is None and resolves == ["vid1"], "a failed resolve reads nothing"
    fl.poll(now=edge.timestamp())
    assert fl.floor_s() is None and resolves == ["vid1", "vid1"], "the read failed after the resolve"
    pl["https://hls/vid1.m3u8"] = _media(edge.isoformat())
    fl.poll(now=edge.timestamp() + 5.0)
    assert resolves == ["vid1"] * 3 and fl.floor_s() == 3.0, (resolves, fl.floor_s())
    fl.poll(now=edge.timestamp() + 5.0)
    assert resolves == ["vid1"] * 3, "a good playlist is read again without a resolve"
    pl["https://hls/vid1.m3u8"] = OSError("expired")
    fl.poll(now=edge.timestamp() + 5.0)
    assert fl.floor_s() is None, "a read that fails drops the old floor"
    pl["https://hls/vid1.m3u8"] = _media(edge.isoformat())
    fl.poll(now=edge.timestamp() + 5.0)
    assert resolves == ["vid1"] * 4, "an expired playlist is resolved again"


def t_a_twitch_broadcast_reads_its_playlist_too():
    edge = datetime.datetime(2026, 12, 10, 20, 0, 0, tzinfo=datetime.timezone.utc)
    fl, reads = _floor([("twitch", "https://twitch.tv/league")],
                       playlists={"https://tw/league.m3u8": _media(edge.isoformat())})
    fl.poll(now=edge.timestamp() + 5.0)
    assert fl.floor_s() == 3.0 and reads == ["https://tw/league.m3u8"], (fl.floor_s(), reads)
    fl2, _r = _floor([("twitch", "https://twitch.tv/league")], playlists={})
    fl2.poll(now=edge.timestamp())
    assert fl2.floor_s() is None, "an offline Twitch channel has no playlist and no floor"

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
