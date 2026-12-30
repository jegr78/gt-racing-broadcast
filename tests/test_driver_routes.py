#!/usr/bin/env python3
"""The driver telemetry routes under /console/drive and on the tailnet (#1111).
Run: python3 tests/test_driver_routes.py"""
import gzip, json, math, os, struct, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "src", "scripts"))
import driver_ingest  # noqa: E402
import brand_logos  # noqa: E402
import driver_race  # noqa: E402
import qualifying_result  # noqa: E402
import driver_invite  # noqa: E402
import timing_link  # noqa: E402
import gt7_crypto  # noqa: E402
import telemetry_probe as tp  # noqa: E402
import test_console_gate as g  # noqa: E402
from test_gt7_telemetry import _packet  # noqa: E402

ENTRIES = ["Team A #1", "Team B #2"]


class _Hud:
    def roster_names(self):
        return list(ENTRIES)

    def roster_details(self):
        return {"Team A #1": {"brandKey": "bmw", "brandName": "BMW"},
                "Team B #2": {"brandKey": "ghost", "brandName": "Ghost"}}


def _wire(pid):
    plain = bytearray(_packet(lap=1))
    struct.pack_into("<i", plain, 0x70, pid)
    return gt7_crypto.encrypt(bytes(plain), "A", iv=pid)


def _req(port, path, data=None, headers=None, method=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read().decode(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def _req_raw(port, path, headers=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read(), dict(e.headers)


def _timing_server(**extra):
    d = tempfile.mkdtemp()
    link_path = os.path.join(d, "timing-link.json")
    srv, port, _path, hub = _serve(timing_link_path=link_path,
                                   timing_page_path=os.path.join(ROOT, "src", "console", "timing.html"),
                                   **extra)
    return srv, port, link_path, timing_link.create(link_path)["id"], hub


def _serve(solo=True, segments=(), clock=None, recording_dir=None, enabled=lambda: True, context=None,
           invite_path=None, **extra):
    d = tempfile.mkdtemp()
    path = invite_path or os.path.join(d, "driver-invite.json")
    from test_race_distance import TRACE
    race = driver_race.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "t"},
                               trace_for=lambda _i: TRACE, multi_lobby=lambda: not solo,
                               enabled=enabled, recording_dir=recording_dir,
                               **({"clock": clock} if clock else {}),
                               **({"context": context} if context else {}))
    race.open_recording()
    hub = driver_ingest.Hub(multi_lobby=lambda: not solo, on_sample=race.update,
                            **({"clock": clock} if clock else {}))
    extra.setdefault("sender_script_path", os.path.join(ROOT, "src", "relay", "racecast-sender.py"))
    extra.setdefault("race_snapshot_page_path", os.path.join(ROOT, "src", "console", "race-snapshot.html"))
    extra.setdefault("hud_source", _Hud())
    srv = g._serve(solo=solo, driver_hub=hub, driver_invite_path=path,
                   drive_page_path=os.path.join(ROOT, "src", "console", "drive.html"),
                   driver_segments=lambda: list(segments), driver_race_svc=race,
                   driver_desk_path=os.path.join(ROOT, "src", "console", "driver-desk.js"), **extra)
    srv.race_svc = race
    return srv, srv.server_address[1], path, hub


def t_the_dashboard_page_and_its_override_are_served_on_the_tailnet():
    od = tempfile.mkdtemp()
    with open(os.path.join(od, "drivers.css"), "w", encoding="utf-8") as fh:
        fh.write("#drivers-tower{left:90px}")
    srv = g._serve(drivers_path=os.path.join(ROOT, "src", "obs", "drivers.html"), overlay_dir=od)
    port = srv.server_address[1]
    try:
        st, text, _h = _req(port, "/drivers")
        assert st == 200 and 'id="drivers-tower"' in text and "/drivers/override.css" in text, (st, text[:80])
        st, text, h = _req(port, "/drivers/override.css")
        assert st == 200 and text == "#drivers-tower{left:90px}" and h["Content-Type"].startswith("text/css"), text
        assert _req(port, "/console/drivers")[0] in (401, 403), "the overlay page is not funnelled"
    finally:
        srv.shutdown()


with open(os.path.join(ROOT, "src", "assets", "brands", "bmw.png"), "rb") as _fh:
    BMW_PNG = _fh.read()


def _brand_dirs(override=None):
    """(assets_dir, brands_dir): bmw and other bundled, `override` {name: bytes} on top."""
    assets, brands = tempfile.mkdtemp(), tempfile.mkdtemp()
    os.makedirs(os.path.join(assets, "brands"))
    for name in ("bmw.png", "other.png"):
        with open(os.path.join(assets, "brands", name), "wb") as fh:
            fh.write(BMW_PNG)
    for name, data in (override or {}).items():
        with open(os.path.join(brands, name), "wb") as fh:
            fh.write(data)
    return assets, brands


def t_the_public_timing_link_serves_roster_brand_logos_and_nothing_else():
    assets, brands = _brand_dirs()
    srv, port, _lp, link, _hub = _timing_server(assets_dir=assets, brands_dir=brands)
    try:
        st, body, h = _req_raw(port, f"/console/timing/brand/bmw?l={link}")
        assert st == 200 and body == BMW_PNG and h["Content-Type"] == "image/png", (st, h)
        assert "max-age=" in h.get("Cache-Control", "") and h.get("X-Content-Type-Options") == "nosniff", h
        assert _req_raw(port, f"/console/timing/brand/bmw?l={link}&from=host")[0] == 200, \
            "a viewer back from the host keeps its logos"
        for key in ("other", "ghost", "BMW", "..", "..%2Fbrands%2Fbmw", "bmw.png", "%2e%2e", "a" * 65):
            assert _req_raw(port, f"/console/timing/brand/{key}?l={link}")[0] == 404, \
                f"only a roster brand with a PNG resolves: {key}"
        for tail in ("/console/timing/brand?l=", "/console/timing/brand/bmw/x?l="):
            assert _req_raw(port, tail + link)[0] == 404, tail
        assert _req(port, f"/console/timing/brand/bmw?l={link}", b"{}",
                    {"Content-Type": "application/json"})[0] == 404, "GET only"
        assert _req_raw(port, "/console/timing/brand/bmw?l=wrong")[0] == 403, "the timing link guards the logos"
        codes = [_req_raw(port, "/console/timing/brand/bmw?l=wrong")[0] for _ in range(130)]
        assert 429 in codes, "wrong links on the logo route share the timing link's failure cap"
    finally:
        srv.shutdown()


def t_the_public_data_names_only_brands_with_a_logo():
    assets, brands = _brand_dirs()
    srv, port, _lp, link, _hub = _timing_server(assets_dir=assets, brands_dir=brands)
    srv.race_svc.dashboard = lambda audience="tower": {"v": 1, "mode": "race", "entries": [
        {"pos": 1, "entry": "Team A #1", "brand": "bmw", "brand_name": "BMW"},
        {"pos": 2, "entry": "Team B #2", "brand": "ghost", "brand_name": "Ghost"}]}
    try:
        rows = json.loads(_req(port, f"/console/timing/data?l={link}")[1])["entries"]
        assert [r["brand"] for r in rows] == ["bmw", ""], f"Funnel and host get only logos that load: {rows}"
    finally:
        srv.shutdown()


def t_logo_bytes_stay_within_the_timing_budget():
    assets, brands = _brand_dirs()
    old = g.m.TIMING_BUDGET_KBPS
    g.m.TIMING_BUDGET_KBPS = 1
    try:
        srv, port, _lp, link, _hub = _timing_server(assets_dir=assets, brands_dir=brands)
    finally:
        g.m.TIMING_BUDGET_KBPS = old
    try:
        got = [_req_raw(port, f"/console/timing/brand/bmw?l={link}") for _ in range(30)]
        codes = [st for st, _b, _h in got]
        assert codes[0] == 200 and 429 in codes, f"a crowd's logo burst waits for the uplink: {codes}"
        assert next(h for st, _b, h in got if st == 429).get("Retry-After"), "the page learns when to ask again"
    finally:
        srv.shutdown()


def t_a_brand_override_wins_and_only_a_small_png_is_served():
    fake = b"\x89PNG\r\n\x1a\n" + b"override"
    assets, brands = _brand_dirs({"bmw.png": fake, "ghost.png": b"<svg onload=alert(1)>"})
    srv, port, _lp, link, _hub = _timing_server(assets_dir=assets, brands_dir=brands)
    try:
        assert _req_raw(port, f"/console/timing/brand/bmw?l={link}")[1] == fake, "the league's override first"
        assert _req_raw(port, f"/console/timing/brand/ghost?l={link}")[0] == 404, "a file that is no PNG never goes out"
        with open(os.path.join(brands, "bmw.png"), "wb") as fh:
            fh.write(b"\x89PNG\r\n\x1a\n" + bytes(brand_logos.MAX_BYTES))
        assert _req_raw(port, f"/console/timing/brand/bmw?l={link}")[0] == 404, "an oversized logo is left out"
    finally:
        srv.shutdown()


def t_brand_logos_reach_every_console_role_and_the_desk_standings():
    assets, brands = _brand_dirs()
    srv, port, _p, _hub = _serve(assets_dir=assets, brands_dir=brands)
    try:
        assert _req_raw(port, "/drivers/brand/bmw")[1] == BMW_PNG, "the OBS tower and tailnet desks"
        for who in ("alice", "bob", "dave"):
            st, body, _h = _req_raw(port, f"/console/drivers/brand/bmw?t={g._tok(who)}")
            assert st == 200 and body == BMW_PNG, f"{who}: the cockpit and both desks show logos ({st})"
        assert _req_raw(port, "/console/drivers/brand/bmw")[0] in (401, 403), "a console route needs a sign-in"
        assert _req_raw(port, "/drivers/brand/other")[0] == 404, "only roster brands"
        srv.race_svc.standings = lambda: {"state": "racing", "entries": [{"entry": "Team A #1"}]}
        rows = json.loads(_req(port, "/drivers/race")[1])["entries"]
        assert rows[0]["brand"] == "bmw", f"the desks' race table shows the logo: {rows}"
    finally:
        srv.shutdown()


def t_tower_gap_column_reads_the_leader_gap():
    with open(os.path.join(ROOT, "src", "obs", "drivers.html"), encoding="utf-8") as fh:
        src = fh.read()
    col = src[src.index("function column("):src.index("function row(")]
    assert "e.gap_s" in col, "the tower column shows the gap to the leader"
    assert "e.interval_s" in col, "the interval to the car ahead is a phase of its own"


def t_the_public_timing_link_reaches_timing_data_and_nothing_else():
    d = tempfile.mkdtemp()
    link_path = os.path.join(d, "timing-link.json")
    from test_race_distance import TRACE
    race = driver_race.Service(os.path.join(d, "driver-race.json"), pick=lambda: {"id": "t"},
                               trace_for=lambda _i: TRACE, multi_lobby=lambda: False)
    srv = g._serve(driver_race_svc=race, timing_link_path=link_path,
                   timing_page_path=os.path.join(ROOT, "src", "console", "timing.html"))
    port = srv.server_address[1]
    try:
        assert _req(port, "/console/timing?l=x")[0] == 403, "no event, no timing link"
        link = timing_link.create(link_path)["id"]
        invite_like = driver_invite.create(os.path.join(d, "driver-invite.json"))["id"]
        assert _req(port, f"/console/timing?l={invite_like}")[0] == 403, "the drivers' invite is no timing link"
        st, text, h = _req(port, f"/console/timing?l={link}")
        assert st == 200 and "Live timing" in text and "Set-Cookie" not in h, (st, h)
        race.set_settings({"delay_s": 5, "public_delay_s": 45})
        race.tick()
        st, text, _h = _req(port, f"/console/timing/data?l={link}")
        data = json.loads(text)
        assert st == 200 and data["v"] == 1 and "entries" in data, text[:200]
        for leak in ("conn", "https://", "visible", '"x"'):
            assert leak not in text, f"{leak} must not reach the public page"
        assert data["delay_s"] == 45, f"the public timing follows its own delay, not the tower's: {data['delay_s']}"
        assert _req(port, f"/console/timing/data?l={link}", b"{}", {"Content-Type": "application/json"})[0] == 404
        assert _req(port, f"/console/race-control/drivers/timing-link?t={g._tok('dave')}")[0] == 200
        assert _req(port, "/console/drivers/race?l=" + link)[0] in (401, 403), "the link opens nothing else"
        timing_link.clear(link_path)
        assert _req(port, f"/console/timing?l={link}")[0] == 403, "event stop ends the link"
    finally:
        srv.shutdown()


def t_cross_site_clicks_open_the_public_pages_and_timing_failures_spare_the_drivers():
    link_path = os.path.join(tempfile.mkdtemp(), "timing-link.json")
    srv, port, path, _hub = _serve(timing_link_path=link_path,
                                   timing_page_path=os.path.join(ROOT, "src", "console", "timing.html"))
    cross = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    try:
        invite = driver_invite.create(path)["id"]
        link = timing_link.create(link_path)["id"]
        st, text, _h = _req(port, f"/console/drive?i={invite}", headers=cross)
        assert st == 200 and "Cross-origin" not in text, "an invite clicked in Discord or webmail opens"
        assert _req(port, f"/console/timing?l={link}", headers=cross)[0] == 200
        assert _req(port, "/console/drive/register", b"{}", dict(cross, **{"Content-Type": "application/json"}))[0] == 403, \
            "only the page GET is exempt"
        codes = [_req(port, "/console/timing?l=wrong")[0] for _ in range(130)]
        assert 429 in codes, "wrong timing links are capped"
        st, _t, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": "D1:x.y"})
        assert st == 403, f"a scan of the timing link never answers a driver with 429: {st}"
    finally:
        srv.shutdown()


def t_failure_caps_behind_funnel_count_each_client():
    link_path = os.path.join(tempfile.mkdtemp(), "timing-link.json")
    srv, port, path, _hub = _serve(timing_link_path=link_path,
                                   timing_page_path=os.path.join(ROOT, "src", "console", "timing.html"))
    scanner, driver = {"X-Forwarded-For": "198.51.100.7"}, {"X-Forwarded-For": "203.0.113.5"}
    batch = tp.encode_batch([_wire(1)])
    try:
        driver_invite.create(path)
        timing_link.create(link_path)
        for route, data in (("/console/drive/ingest", batch), ("/console/timing?l=wrong", None)):
            codes = [_req(port, route, data, dict(scanner, **{"X-Driver-Code": "D1:x.y"}))[0] for _ in range(125)]
            assert 429 in codes, (route, "a scanner behind the Funnel proxy is capped")
            st = _req(port, route, data, dict(driver, **{"X-Driver-Code": "D1:x.y"}))[0]
            assert st == 403, (route, f"another client still hears why it failed, not 429: {st}")
    finally:
        srv.shutdown()


def _register(port, invite, **body):
    return _req(port, f"/console/drive/register?i={invite}", json.dumps(body).encode(),
                {"Content-Type": "application/json"})


def _conn_of(path, issued):
    return driver_invite.verify(driver_invite.current(path), issued)["conn"]


def _approved(port, path, invite, **body):
    """A registration Race Control approved on the tailnet: its code."""
    code, text, _h = _register(port, invite, **body)
    assert code == 200, (code, text)
    issued = json.loads(text)["code"]
    st, text, _h = _req(port, "/drivers/requests/approve", json.dumps({"conn": _conn_of(path, issued)}).encode(),
                        {"Content-Type": "application/json"})
    assert st == 200, (st, text)
    return issued


def t_invite_page_data_register_and_ingest_in_a_single_lobby():
    srv, port, path, hub = _serve()
    try:
        assert _req(port, "/console/drive/data?i=x")[0] == 403, "no event, no invite"
        invite = driver_invite.create(path)["id"]
        code, text, headers = _req(port, f"/console/drive?i={invite}")
        assert code == 200 and "<html" in text.lower() and "Set-Cookie" not in headers, (code, headers)
        code, text, _h = _req(port, f"/console/drive/data?i={invite}")
        data = json.loads(text)
        assert data == {"v": 1, "multi_lobby": False, "roster": True, "entries": ENTRIES,
                        "segments": [], "rate_hz": 20, "mode": "race"}, data
        assert "https://" not in text, "the invite data carries no stream URLs"
        code, text, _h = _req(port, f"/console/drive/sender.py?i={invite}")
        assert code == 200 and "racecast relay" in text, code
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        assert issued.startswith("D1:"), issued
        for bad in ({"entry": "Nobody", "name": "Max"}, {"entry": "Team A #1", "name": "Car #7"}):
            assert _register(port, invite, **bad)[0] == 400, bad
        batch = tp.encode_batch([_wire(1), _wire(2)])
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
        assert code == 200 and json.loads(text) == {"ok": True, "v": 1, "sender": g.m.driver_ingest.SENDER_PROTOCOL, "release": "dev", "rate_hz": 20, "accepted": 2}, text
        code, text, _h = _register(port, invite, entry="Team A #1", name="Ann")
        assert code == 409 and "already has its live senders" in text, \
            ("a full entry refuses the registration, so the invite page shows it", code, text)
        code, text, _h = _req(port, "/drivers/data")
        conns = json.loads(text)["connections"]
        assert [(c["entry"], c["name"], c["packets"]["received"]) for c in conns] == [("Team A #1", "Max", 2)], conns
        ENTRIES.append("Team C #3")
        try:
            late = _approved(port, path, invite, entry="Team C #3", name="Lea")
        finally:
            ENTRIES.remove("Team C #3")                               # the league dropped the entry
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": late})
        assert code == 403 and "no longer in the league" in text, (code, text)
        driver_invite.create(path)                                    # the producer regenerates
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
        assert code == 403 and "register again" in text, (code, text)
        assert _req(port, f"/console/drive/data?i={invite}")[0] == 403, "the old link is dead"
    finally:
        srv.shutdown()


def t_the_invite_data_lists_the_segments_of_the_event_mode_only():
    srv, port, path, _hub = _serve(solo=False, segments=["Stint 1", "Stint 2", "Q1"],
                                   driver_mode_segments=lambda: ["Q1"])
    try:
        invite = driver_invite.create(path)["id"]
        data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
        assert data["segments"] == ["Q1"] and data["mode"] == "race", \
            f"qualifying offers only its segments, the race only its stints: {data}"
    finally:
        srv.shutdown()


def t_a_mode_without_labels_registers_by_entry_although_the_other_mode_has_some():
    srv, port, path, _hub = _serve(solo=False, segments=["Q1", "Q2"], driver_mode_segments=lambda: [])
    try:
        invite = driver_invite.create(path)["id"]
        data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
        assert data["segments"] == [], data
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max")
        assert code == 200 and json.loads(text).get("pending"), \
            f"the page offered no segment, so the registration needs none: {code} {text}"
    finally:
        srv.shutdown()


def t_a_registration_names_a_segment_the_page_offered():
    srv, port, path, _hub = _serve(solo=False, segments=["Stint 1", "Q1"], driver_mode_segments=lambda: ["Q1"])
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max")
        assert code == 400 and "segment" in text, f"a listed segment is still required: {code} {text}"
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max", segment="Q1")
        assert code == 200, (code, text)
    finally:
        srv.shutdown()


QROSTER = {"Team A #1": {"carClass": "GT3", "qualiGroup": "A"},
           "Team B #2": {"carClass": "GT3", "qualiGroup": "B"},
           "Team C #3": {"carClass": "Hyper", "qualiGroup": "A"}}


class _PlanHud:
    def __init__(self, change=True):
        self.change = change

    def roster_names(self):
        return list(QROSTER)

    def roster_details(self):
        return {k: dict(v) for k, v in QROSTER.items()}

    def quali_driver_change(self):
        return self.change


def _quali_serve(plan, labels, mode="qualifying", change=True, advanced=None):
    """A multi-lobby relay whose Qualifying tab has `labels` rows with `plan` cells."""
    qs = g.m.ScheduleSource("", os.path.join(tempfile.mkdtemp(), "q.txt"), None)
    qs.rows = [("", "", label, line) for line, label in enumerate(labels, 2)]
    qs._segment_plan = plan
    extra = {"quali_advanced": advanced} if advanced else {}
    srv, port, path, hub = _serve(solo=False, hud_source=_PlanHud(change), segments=labels,
                                  driver_mode_segments=lambda: g.m.segment_labels(srv.relay.source), **extra)
    srv.relay.qual_source = qs
    srv.relay.mode = mode
    return srv, port, path, hub


GROUPS = {2: {"class": "", "entrants": "A"}, 3: {"class": "", "entrants": "B"},
          4: {"class": "", "entrants": "top 2 of Q1 A, Q1 B"}}


def t_the_invite_offers_each_entry_its_own_qualifying_segments():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"])
    try:
        invite = driver_invite.create(path)["id"]
        data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
        assert data["segments"] == ["Q1 A", "Q1 B", "SP"], data
        assert data["entry_segments"] == {"Team A #1": ["Q1 A"], "Team B #2": ["Q1 B"], "Team C #3": ["Q1 A"]}, \
            f"each team sees its group, and SP only once it advanced: {data}"
    finally:
        srv.shutdown()


def t_the_invite_offers_per_class_segments_and_the_confirmed_advance():
    plan = {2: {"class": "GT3", "entrants": ""}, 3: {"class": "Hyper", "entrants": ""},
            4: {"class": "GT3", "entrants": "top 1 of Q1 GT3"}}
    srv, port, path, _hub = _quali_serve(plan, ["Q1 GT3", "Q1 Hyper", "SP GT3"],
                                         advanced={"SP GT3": ["Team B #2"]}.get)
    try:
        invite = driver_invite.create(path)["id"]
        data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
        assert data["entry_segments"] == {"Team A #1": ["Q1 GT3"], "Team B #2": ["Q1 GT3", "SP GT3"],
                                          "Team C #3": ["Q1 Hyper"]}, data
        code, text, _h = _register(port, invite, entry="Team B #2", name="Max", segment="SP GT3")
        assert code == 200, f"an advanced team signs up for the next segment: {code} {text}"
    finally:
        srv.shutdown()


def t_a_team_cannot_sign_up_for_a_segment_it_does_not_drive():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"])
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max", segment="Q1 B")
        assert code == 400 and "your team does not drive Q1 B" in text, (code, text)
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max", segment="SP")
        assert code == 400 and "does not drive SP" in text, f"SP waits for the advance: {code} {text}"
        assert _register(port, invite, entry="Team A #1", name="Max", segment="Q1 A")[0] == 200
    finally:
        srv.shutdown()


def _reregister(port, code, **body):
    return _req(port, "/console/drive/reregister", json.dumps(body).encode(),
                {"Content-Type": "application/json", "X-Driver-Code": code})


def t_a_registered_driver_signs_up_for_the_next_segment_with_the_code():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        q1 = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        st, text, _h = _reregister(port, q1, segment="SP", entry="Team B #2", name="Ann")
        assert st == 200 and json.loads(text)["pending"], (st, text)
        sp = json.loads(text)["code"]
        reg = driver_invite.verify(driver_invite.current(path), sp)
        assert (reg["entry"], reg["name"], reg["segment"]) == ("Team A #1", "Max", "SP"), \
            f"entry and name stay the registration's, only the segment changes: {reg}"
        st, text, _h = _req(port, "/console/drive/status", headers={"X-Driver-Code": sp})
        assert st == 200 and json.loads(text)["state"] == "pending", f"Race Control approves it anew: {text}"
        st, text, _h = _req(port, "/console/drive/status", headers={"X-Driver-Code": q1})
        assert json.loads(text)["state"] == "approved", f"the Q1 registration stays as it was: {text}"
    finally:
        srv.shutdown()


def _reference(port, code, ref=None):
    headers = {"X-Driver-Code": code}
    if ref is None:
        return _req(port, "/console/drive/reference", headers=headers)
    headers["Content-Type"] = "application/json"
    return _req(port, "/console/drive/reference", json.dumps(ref).encode(), headers)


REF = {"lap_s": 90.0, "d": [0.0, 2250.0, 4500.0], "t": [0.0, 45.0, 90.0]}


def t_a_drivers_reference_lap_goes_back_only_to_that_driver():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        ann = _approved(port, path, invite, entry="Team A #1", name="Ann")
        st, text, _h = _reference(port, ann)
        assert st == 200 and json.loads(text) == {"ref": None}, (st, text)
        st, text, _h = _reference(port, ann, REF)
        assert st == 200, (st, text)
        st, text, h = _reference(port, ann)
        assert json.loads(text) == {"ref": REF} and "no-store" in h.get("Cache-Control", ""), text
        ben = _approved(port, path, invite, entry="Team A #1", name="Ben")
        assert json.loads(_reference(port, ben)[1]) == {"ref": None}, "the team mate gets no lap of Ann's"
        assert _reference(port, ann, {"lap_s": 90.0})[0] == 400, "a malformed lap is refused"
        assert _reference(port, "D1:forged.code")[0] == 403, "no code, no lap"
    finally:
        srv.shutdown()


def t_an_entry_the_league_dropped_gets_no_reference_lap():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        ENTRIES.append("Team C #3")
        try:
            lea = _approved(port, path, invite, entry="Team C #3", name="Lea")
            assert _reference(port, lea)[0] == 200
        finally:
            ENTRIES.remove("Team C #3")
        st, text, _h = _reference(port, lea)
        assert st == 403 and "no longer in the league" in text, (st, text)
    finally:
        srv.shutdown()


def t_a_waiting_registration_gets_no_reference_lap():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        st, text, _h = _register(port, invite, entry="Team A #1", name="Ann")
        pending = json.loads(text)["code"]
        st, text, _h = _reference(port, pending)
        assert st == 423 and "approval" in text, (st, text)
        assert _reference(port, pending, REF)[0] == 423
    finally:
        srv.shutdown()


def t_the_driver_status_lists_the_entrys_segments():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        q1 = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        body = json.loads(_req(port, "/console/drive/status", headers={"X-Driver-Code": q1})[1])
        assert body["segments"] == ["Q1 A", "SP"], f"the team's own segments: {body}"
        assert body["release"] == "dev", f"a waiting sender learns the relay's release: {body}"
    finally:
        srv.shutdown()


def t_a_second_sign_up_drops_the_first_that_still_waits():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        q1 = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        first = json.loads(_reregister(port, q1, segment="SP")[1])["code"]
        second = json.loads(_reregister(port, q1, segment="SP")[1])["code"]
        st, text, _h = _req(port, "/console/drive/status", headers={"X-Driver-Code": first})
        assert json.loads(text)["state"] == "dropped", f"Race Control sees only the newest sign-up: {text}"
        st, text, _h = _req(port, "/console/drive/status", headers={"X-Driver-Code": second})
        assert json.loads(text)["state"] == "pending", text
    finally:
        srv.shutdown()


def t_the_new_code_takes_over_the_slot_of_the_code_it_follows():
    srv, port, path, hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        mine = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        mate = _approved(port, path, invite, entry="Team A #1", name="Ann", segment="Q1 A")
        batch = tp.encode_batch([_wire(1)])
        for code in (mine, mate):
            assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": code})[0] == 200
        sp = json.loads(_reregister(port, mine, segment="SP")[1])["code"]
        assert _post(port, "/drivers/requests/approve", {"conn": _conn_of(path, sp)})[0] == 200
        st, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(2)]), {"X-Driver-Code": sp})
        assert st == 200, f"the switch is no third sender while the old code still counts as live: {st} {text}"
        st, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(3)]), {"X-Driver-Code": mine})
        assert st == 409 and "two senders" in text, \
            f"the old code gave up its slot, so it cannot make a third sender: {st} {text}"
    finally:
        srv.shutdown()


def t_a_new_segment_sign_up_is_checked_like_a_registration():
    srv, port, path, hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"])
    try:
        invite = driver_invite.create(path)["id"]
        q1 = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        st, text, _h = _reregister(port, q1, segment="SP")
        assert st == 400 and "does not drive SP" in text, f"SP waits for the advance: {st} {text}"
        st, text, _h = _reregister(port, q1, segment="Q1 A")
        assert st == 400 and "already registered for Q1 A" in text, (st, text)
        st, text, _h = _reregister(port, q1, segment="Nope")
        assert st == 400 and "pick your stint or segment" in text, (st, text)
        st, text, _h = _reregister(port, "D1:forged.sig", segment="SP")
        assert st == 403 and "register again on the invite page" in text, (st, text)
        other = json.loads(_register(port, invite, entry="Team B #2", name="Lea", segment="Q1 B")[1])["code"]
        assert _post(port, "/drivers/requests/reject", {"conn": _conn_of(path, other)})[0] == 200
        st, text, _h = _reregister(port, other, segment="Q1 B")
        assert st == 410 and "Race Control rejected" in text, f"a rejected registration starts over: {st} {text}"
        driver_invite.create(path)
        st, text, _h = _reregister(port, q1, segment="SP")
        assert st == 403 and "register again" in text, f"a new invite revokes the code: {st} {text}"
    finally:
        srv.shutdown()


def t_the_own_live_sender_does_not_fill_the_entry_for_the_next_segment():
    srv, port, path, hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        mine = _approved(port, path, invite, entry="Team A #1", name="Max", segment="Q1 A")
        mate = _approved(port, path, invite, entry="Team A #1", name="Ann", segment="Q1 A")
        batch = tp.encode_batch([_wire(1)])
        for code in (mine, mate):
            assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": code})[0] == 200
        assert hub.entry_full("Team A #1"), "two live senders fill a multi-lobby entry"
        st, text, _h = _reregister(port, mine, segment="SP")
        assert st == 200, f"the caller's own sender leaves the slot it moves out of: {st} {text}"
    finally:
        srv.shutdown()


def t_a_league_without_driver_change_keeps_the_first_segments_driver():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], change=False,
                                         advanced=lambda _l: ["Team A #1", "Team B #2"])
    try:
        invite = driver_invite.create(path)["id"]
        assert _register(port, invite, entry="Team A #1", name="Max  Power", segment="Q1 A")[0] == 200
        code, text, _h = _register(port, invite, entry="Team A #1", name="Ann", segment="SP")
        assert code == 409 and "one driver per team through qualifying: Max  Power drove Q1 A" in text, (code, text)
        code, text, _h = _register(port, invite, entry="Team A #1", name="max power", segment="SP")
        assert code == 200, f"the same driver, spelled loosely, goes on: {code} {text}"
        assert _register(port, invite, entry="Team B #2", name="Ann", segment="SP")[0] == 200, \
            "a team without an earlier registration picks its driver freely"
        assert _register(port, invite, entry="Team A #1", name="Lea", segment="Q1 A")[0] == 200, \
            "the rule binds later segments only, never a second sender of the same one"
    finally:
        srv.shutdown()


def t_a_rejected_earlier_registration_binds_nobody():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], change=False,
                                         advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max", segment="Q1 A")[1])["code"]
        st, text, _h = _req(port, "/drivers/requests/reject", json.dumps({"conn": _conn_of(path, issued)}).encode(),
                            {"Content-Type": "application/json"})
        assert st == 200, (st, text)
        assert _register(port, invite, entry="Team A #1", name="Ann", segment="SP")[0] == 200
    finally:
        srv.shutdown()


def t_a_league_with_driver_change_takes_any_driver_later():
    srv, port, path, _hub = _quali_serve(GROUPS, ["Q1 A", "Q1 B", "SP"], advanced=lambda _l: ["Team A #1"])
    try:
        invite = driver_invite.create(path)["id"]
        assert _register(port, invite, entry="Team A #1", name="Max", segment="Q1 A")[0] == 200
        assert _register(port, invite, entry="Team A #1", name="Ann", segment="SP")[0] == 200
    finally:
        srv.shutdown()


def t_race_mode_and_a_plain_qualifying_tab_sign_up_as_before():
    for plan, mode in ((GROUPS, "race"), ({}, "qualifying")):
        srv, port, path, _hub = _quali_serve(plan, ["Q1 A", "Q1 B", "SP"], mode=mode, change=False)
        try:
            invite = driver_invite.create(path)["id"]
            data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
            assert "entry_segments" not in data, (mode, data)
            if mode == "qualifying":
                assert _register(port, invite, entry="Team A #1", name="Max", segment="Q1 B")[0] == 200
                assert _register(port, invite, entry="Team A #1", name="Ann", segment="SP")[0] == 200, \
                    "without a plan the driver rule never applies"
        finally:
            srv.shutdown()


def t_the_qualifying_editor_data_carries_class_entrants_and_the_plan_error():
    plan = {2: {"class": "GT3", "entrants": "A"}, 3: {"class": "", "entrants": "top 3 of SP"}}
    srv, port, _path, _hub = _quali_serve(plan, ["Q1", "Q2", "SP"])
    try:
        rows = json.loads(_req(port, "/qualifying/data")[1])["rows"]
        got = [(r["stint"], r["class"], r["entrants"], bool(r["error"])) for r in rows]
        assert got == [("Q1", "GT3", "A", False), ("Q2", "", "top 3 of SP", True), ("SP", "", "", False)], rows
    finally:
        srv.shutdown()


def _advance_serve():
    """A qualifying relay with GROUPS on air at Q1 A and a Service that reads the plan."""
    qs = g.m.ScheduleSource("", os.path.join(tempfile.mkdtemp(), "q.txt"), None)
    qs.rows = [("", "", label, line) for line, label in enumerate(["Q1 A", "Q1 B", "SP"], 2)]
    qs._segment_plan = GROUPS
    ctx = {"roster": _PlanHud().roster_details(), "mode": "qualifying", "segment": "Q1 B", "stint": "Q1 B",
           "connections": [], "quali_segments": g.m.quali_segments(qs)}
    held = {}

    def advanced(label):   # the Service exists only once _serve built it
        return held["svc"].quali_advanced(label)
    srv, port, path, hub = _serve(solo=False, hud_source=_PlanHud(), context=lambda: ctx,
                                  driver_mode_segments=lambda: g.m.segment_labels(srv.relay.source),
                                  quali_advanced=advanced)
    held["svc"] = srv.race_svc
    srv.relay.qual_source = qs
    srv.relay.mode = "qualifying"

    def post(route, tok, **body):
        st, text, _h = _req(port, f"{route}?t={g._tok(tok)}", json.dumps(body).encode(),
                            {"Content-Type": "application/json"})
        return st, json.loads(text)
    return srv, port, path, post


def t_the_confirmed_advance_opens_the_next_segments_sign_up():
    srv, port, path, post = _advance_serve()
    rc, desk = "/console/race-control/drivers/race/quali-advance", "/console/drivers/race/quali-advance"
    try:
        invite = driver_invite.create(path)["id"]
        segs = lambda: json.loads(_req(port, f"/console/drive/data?i={invite}")[1])["entry_segments"]
        assert "SP" not in segs()["Team A #1"], segs()
        assert _register(port, invite, entry="Team A #1", name="Max", segment="SP")[0] == 400, \
            "no sign-up before Race Control confirms"
        st, body = post(rc, "dave", segment="SP", entries=["Team A #1", "Team C #3"])
        assert st == 200 and body["race"]["quali_advance"][0]["confirmed"] == ["Team A #1", "Team C #3"], body
        audit = _audit_of(srv)
        assert (audit[-1]["action"], audit[-1]["who"], audit[-1]["entries"]) == \
            ("quali_advance", "race_control:dave", ["Team A #1", "Team C #3"]), audit[-1]
        assert segs() == {"Team A #1": ["Q1 A", "SP"], "Team B #2": ["Q1 B"], "Team C #3": ["Q1 A", "SP"]}, segs()
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max", segment="SP")
        assert code == 200, f"a confirmed team signs up for the Super Pole: {code} {text}"
        assert _register(port, invite, entry="Team B #2", name="Ann", segment="SP")[0] == 400, \
            "a team left out stays out"
        rows = json.loads(_req(port, "/qualifying/data")[1])["rows"]
        assert [r.get("advance") for r in rows] == [None, None, {"confirmed": True, "count": 2}], rows
        for bad in ({"segment": "Q9", "entries": ["Team A #1"]}, {"segment": "Q1 A", "entries": ["Team A #1"]},
                    {"segment": "SP", "entries": ["Team Z #9"]}, {"segment": "SP", "entries": ["Team A #1"] * 2}):
            assert post(rc, "dave", **bad)[0] == 400, bad
        assert _audit_of(srv) == audit, "a refused list is not audited"
        st, body = post(desk, "bob", segment="SP", clear=True)
        assert st == 200 and body["race"]["quali_advance"][0]["confirmed"] is None, body
        assert _audit_of(srv)[-1]["who"] == "director:bob" and "SP" not in segs()["Team A #1"]
        rows = json.loads(_req(port, "/qualifying/data")[1])["rows"]
        assert rows[2]["advance"] == {"confirmed": False, "count": 0}, rows[2]
    finally:
        srv.shutdown()


def t_the_relay_gates_sign_up_by_the_race_services_advance_lists():
    with open(os.path.join(ROOT, "src", "relay", "racecast-feeds.py"), encoding="utf-8") as fh:
        main = fh.read().split("\ndef main():", 1)[1]
    assert "quali_advanced=race_svc.quali_advanced" in main, \
        "the relay's handler reads Race Control's confirmed lists, else an advance segment never opens"


def t_the_invite_lists_each_label_of_the_mode_source_once_in_sheet_order():
    class Source:
        def get_rows(self):
            return [("u", "A", "Stint 1", 2), ("u", "B", " Stint 2 ", 3), ("", "", "", 4), ("u", "C", "Stint 1", 5)]
    assert g.m.segment_labels(Source()) == ["Stint 1", "Stint 2"]
    assert g.m.segment_labels(None) == [], "no source (a relay without the tab) lists nothing"


def t_a_driver_follows_the_registration_from_waiting_to_live():
    now = [1000.0]
    srv, port, path, _hub = _serve(clock=lambda: now[0])
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        conn = _conn_of(path, issued)

        def status(code=issued, link=invite):
            st, text, h = _req(port, f"/console/drive/status?i={link}", headers={"X-Driver-Code": code})
            return st, (json.loads(text) if text.startswith("{") else text), h
        st, body, h = status()
        assert st == 200 and body == {"state": "pending", "entry": "Team A #1", "segment": None, "name": "Max",
                                      "release": "dev", "quiet_s": None, "segments": []}, body
        assert "no-store" in h.get("Cache-Control", ""), "a status is never cached"
        assert _post(port, "/drivers/requests/approve", {"conn": conn})[0] == 200
        assert status()[1]["state"] == "approved", "approved, no data from the sender yet"
        batch = tp.encode_batch([_wire(1)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200
        assert status()[1]["state"] == "receiving"
        now[0] += 30.0
        body = status()[1]
        assert body["state"] == "quiet" and body["quiet_s"] == 30, body
        assert _post(port, "/drivers/disconnect", {"conn": conn})[0] == 200
        assert status()[1]["state"] == "disconnected"
        other = json.loads(_register(port, invite, entry="Team B #2", name="Ann")[1])["code"]
        assert _post(port, "/drivers/requests/reject", {"conn": _conn_of(path, other)})[0] == 200
        assert status(other)[1]["state"] == "rejected"
        first = json.loads(_register(port, invite, entry="Team B #2", name="Lea")[1])["code"]
        for name in ("Lea", "Lea", "Lea"):
            assert _register(port, invite, entry="Team B #2", name=name)[0] == 200
        assert status(first)[1]["state"] == "dropped", "a waiting registration the client's cap dropped says so"
        assert status("D1:forged.sig")[0] == 403, "a code the invite did not sign sees nothing"
        assert status(link="x")[0] == 403, "the invite link is checked first"
    finally:
        srv.shutdown()


def t_the_sender_reads_its_own_status_with_the_code_alone():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        st, text, _h = _req(port, "/console/drive/status", headers={"X-Driver-Code": issued})
        assert st == 200 and json.loads(text)["state"] == "pending", \
            f"the sender knows the ingest URL and the code, not the invite link: {st} {text}"
        assert _req(port, "/console/drive/status", headers={"X-Driver-Code": "D1:forged.sig"})[0] == 403, \
            "without the link a code the invite did not sign still sees nothing"
        assert _req(port, "/console/drive/status")[0] == 403, "no code, no status"
        assert _req(port, "/console/drive/data")[0] == 403, "the other invite routes still need the link"
    finally:
        srv.shutdown()


def t_endurance_asks_for_the_stint_and_allows_two_per_team():
    srv, port, path, _hub = _serve(solo=False, segments=["Stint 1", "Stint 2", "Q1"])
    try:
        invite = driver_invite.create(path)["id"]
        data = json.loads(_req(port, f"/console/drive/data?i={invite}")[1])
        assert data["multi_lobby"] is True and data["segments"] == ["Stint 1", "Stint 2", "Q1"], data
        assert _register(port, invite, entry="Team A #1", name="Max")[0] == 400, "endurance needs the stint"
        codes = [_approved(port, path, invite, entry="Team A #1", name=n, segment=s)
                 for n, s in (("Max", "Stint 1"), ("Ann", "Stint 2"), ("Lea", "Q1"))]
        batch = tp.encode_batch([_wire(1)])
        replies = [_req(port, "/console/drive/ingest", batch, {"X-Driver-Code": c})[0] for c in codes]
        assert replies == [200, 200, 409], replies
    finally:
        srv.shutdown()


def t_endurance_without_stint_labels_registers_by_entry():
    srv, port, path, _hub = _serve(solo=False, segments=[])
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max", segment="whatever")
        assert code == 200, (code, text)
        reg = driver_invite.verify(driver_invite.current(path), json.loads(text)["code"])
        assert reg["segment"] is None, reg
    finally:
        srv.shutdown()


JSON_HDR = {"Content-Type": "application/json"}


def _post(port, route, body):
    return _req(port, route, json.dumps(body).encode(), JSON_HDR)


def t_an_unapproved_code_waits_and_its_telemetry_reaches_nothing():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _register(port, invite, entry="Team A #1", name="Max")
        issued = json.loads(text)["code"]
        assert code == 200 and issued.startswith("D1:"), text
        batch = tp.encode_batch([_wire(1), _wire(2)])
        for _ in range(130):
            code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
            body = json.loads(text)
            assert code == 423 and body["pending"] is True and "waiting for approval" in body["error"], \
                ("a pending code is refused with its own status, never the failed-auth bucket", code, text)
        assert hub.connections() == [], "a pending sender never reaches the hub"
        assert json.loads(_req(port, "/drivers/data")[1])["connections"] == []
        assert not any(e.get("driver") for e in srv.race_svc.standings()["entries"]), \
            "a pending sender never reaches the race"
        assert _register(port, invite, entry="Team A #1", name="Ann")[0] == 200, \
            "a pending request holds no entry slot"
        rows = json.loads(_req(port, "/drivers/readiness")[1])["rows"]
        team_a = next(r for r in rows if r["entry"] == "Team A #1")
        assert not team_a["ready"] and sorted((s["name"], s["approval"]) for s in team_a["senders"]) == \
            [("Ann", "pending"), ("Max", "pending")], team_a
        conn = _conn_of(path, issued)
        code, text, _h = _post(port, "/drivers/requests/approve", {"conn": conn, "entry": "Team B #2", "name": "Max P"})
        assert code == 200 and json.loads(text)["request"]["status"] == "approved", text
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
        assert code == 200, (code, text)
        assert [(c["entry"], c["name"]) for c in hub.connections()] == [("Team B #2", "Max P")], \
            "the approval's corrections replace what the code names"
        rows = json.loads(_req(port, "/drivers/readiness")[1])["rows"]
        team_b = next(r for r in rows if r["entry"] == "Team B #2")
        assert team_b["ready"] and [(s["name"], s["approval"]) for s in team_b["senders"]] == [("Max P", "approved")]
        forged = driver_invite.issue(driver_invite.current(path), entry="Team A #1", name="Eve")
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": forged})
        assert code == 403 and "register again" in text, ("a code without a request is refused", code, text)
    finally:
        srv.shutdown()


def t_a_rejected_code_is_revoked_even_while_it_sends():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        batch = tp.encode_batch([_wire(1)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200
        conn = _conn_of(path, issued)
        code, text, _h = _post(port, "/drivers/requests/reject", {"conn": conn})
        assert code == 200 and json.loads(text)["request"]["status"] == "rejected", text
        assert hub.connections() == [], "a rejection drops the live sender"
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
        assert code == 410 and "rejected" in text, ("a rejection stops the sender", code, text)
        for route in ("approve", "correct", "reject"):
            code, text, _h = _post(port, f"/drivers/requests/{route}", {"conn": conn})
            assert code == 409, (route, code, text)
        pending = json.loads(_register(port, invite, entry="Team A #1", name="Ann")[1])["code"]
        assert _post(port, "/drivers/requests/reject", {"conn": _conn_of(path, pending)})[0] == 200
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": pending})[0] == 410, \
            "a request rejected before it sent never sends"
    finally:
        srv.shutdown()


def _next_tick():
    """Wait until the relay's arrival clock moves on: Windows' monotonic clock steps by about 15.6 ms."""
    start = time.monotonic()
    while time.monotonic() - start < 0.05:
        time.sleep(0.01)


def t_approval_corrections_are_checked_like_a_registration():
    srv, port, path, hub = _serve(solo=False, segments=["Stint 1", "Stint 2"])
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max", segment="Stint 1")[1])["code"]
        conn = _conn_of(path, issued)
        for bad in ({"entry": "Nobody #0"}, {"segment": "Stint 9"}, {"name": "Car;7"}, {"name": ""},
                    {"entry": 5}, {"segment": None}):
            code, text, _h = _post(port, "/drivers/requests/approve", dict(bad, conn=conn))
            assert code == 400, (bad, code, text)
        assert _post(port, "/drivers/requests/approve", {"conn": "nobody00"})[0] == 404
        assert _post(port, "/drivers/requests/correct", {"conn": conn, "name": "Max"})[0] == 409, \
            "only an approved request is corrected"
        code, text, _h = _post(port, "/drivers/requests/approve", {"conn": conn, "segment": "Stint 2"})
        assert code == 200, text
        batch = tp.encode_batch([_wire_at(6, -20.0, 0)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200
        assert [(c["entry"], c["segment"]) for c in hub.connections()] == [("Team A #1", "Stint 2")]
        code, text, _h = _post(port, "/drivers/requests/correct",
                               {"conn": conn, "entry": "Team B #2", "segment": "Stint 1", "name": "Max P"})
        assert code == 200, text
        assert [(c["entry"], c["segment"], c["name"]) for c in hub.connections()] == \
            [("Team B #2", "Stint 1", "Max P")], "a correction moves the live sender at once"
        _next_tick()
        batch = tp.encode_batch([_wire_at(12, -10.0, 0)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200
        assert [c["entry"] for c in hub.connections()] == ["Team B #2"], "and keeps it there"
        assert [e.get("driver") for e in srv.race_svc.standings()["entries"] if e["entry"] == "Team B #2"] \
            == ["Max P"], "the race shows the corrected name"
        code, text, _h = _post(port, "/drivers/reassign", {"conn": conn, "entry": "Team A #1"})
        assert code == 200, text
        req = next(r for r in json.loads(_req(port, "/drivers/requests")[1])["requests"] if r["conn"] == conn)
        assert req["entry"] == "Team A #1", ("a Move is a correction of the approval", req)
        actions = [(r["action"], r.get("entry"), r.get("before", {}).get("entry")) for r in _audit_of(srv)]
        assert actions == [("driver_approve", "Team A #1", "Team A #1"),
                           ("driver_correct", "Team B #2", "Team A #1"),
                           ("reassign", "Team A #1", None)], actions
        first = _audit_of(srv)[0]
        assert first["who"] == "tailnet" and first["segment"] == "Stint 2" and first["before"]["segment"] == "Stint 1", first
    finally:
        srv.shutdown()


def t_requests_reach_both_desks_and_never_the_driver_routes():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        conn = _conn_of(path, issued)
        rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
        st, text, _h = _req(port, f"/console/race-control/drivers/requests?t={rc}")
        data = json.loads(text)
        assert st == 200 and [(r["conn"], r["status"]) for r in data["requests"]] == [(conn, "pending")], text
        assert data["entries"] == ENTRIES and data["multi_lobby"] is False, data
        assert set(data["requests"][0]) == {"conn", "entry", "segment", "name", "status", "ts", "registered",
                                            "who", "decided", "disconnected"}, "a request shows no telemetry"
        for route in (f"/console/drivers/requests?t={alice}", f"/console/race-control/drivers/requests?t={alice}",
                      f"/console/race-control/drivers/requests?t={director}"):
            assert _req(port, route)[0] == 403, route
        for route in (f"/console/drive/requests?i={invite}", f"/console/drive/requests/approve?i={invite}",
                      f"/console/drive/approve?i={invite}"):
            st, _t, _h = _req(port, route, json.dumps({"conn": conn}).encode(),
                              dict(JSON_HDR, **{"X-Driver-Code": issued}))
            assert st == 404, (route, st)
        st, _t, _h = _req(port, f"/console/drivers/requests/approve?t={alice}", json.dumps({"conn": conn}).encode(),
                          JSON_HDR)
        assert st == 403, "a commentator never approves"
        st, text, _h = _req(port, f"/console/race-control/drivers/requests/approve?t={rc}",
                            json.dumps({"conn": conn}).encode(), JSON_HDR)
        assert st == 200 and json.loads(text)["request"]["who"] == "race_control:dave", text
        st, text, _h = _req(port, f"/console/drivers/requests/correct?t={director}",
                            json.dumps({"conn": conn, "name": "Max P"}).encode(), JSON_HDR)
        assert st == 200, text
        st, text, _h = _req(port, f"/console/drivers/requests/reject?t={director}",
                            json.dumps({"conn": conn}).encode(), JSON_HDR)
        assert st == 200, text
        assert [(r["action"], r["who"]) for r in _audit_of(srv)] == [
            ("driver_approve", "race_control:dave"), ("driver_correct", "director:bob"),
            ("driver_reject", "director:bob")], _audit_of(srv)
    finally:
        srv.shutdown()


def t_a_full_batch_of_a_waiting_code_gets_its_answer():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        full = tp.encode_batch([_wire(i) for i in range(1, tp.MAX_BATCH + 1)])
        for _ in range(3):
            code, text, _h = _req(port, "/console/drive/ingest", full, {"X-Driver-Code": issued})
            assert code == 423 and json.loads(text)["pending"] is True, (code, text)
    finally:
        srv.shutdown()


def t_registration_is_rate_limited_per_client():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        extra = [f"Team Z{i}" for i in range(g.m.DRIVE_REGISTER_PER_MIN + 1)]
        ENTRIES.extend(extra)
        replies = [_register(port, invite, entry=e, name="Max") for e in extra]
        codes = [r[0] for r in replies]
        assert codes[:-1] == [200] * g.m.DRIVE_REGISTER_PER_MIN and codes[-1] == 429, codes
        assert "try again in a minute" in replies[-1][1], replies[-1]
    finally:
        del ENTRIES[2:]
        srv.shutdown()


def t_the_register_limit_keys_on_the_funnel_client():
    srv, port, path, _hub = _serve()
    extra = [f"Team Z{i}" for i in range(g.m.DRIVE_REGISTER_PER_MIN + 3)]
    ENTRIES.extend(extra)
    try:
        invite = driver_invite.create(path)["id"]

        def reg(entry, client):
            return _req(port, f"/console/drive/register?i={invite}",
                        json.dumps({"entry": entry, "name": "Max"}).encode(),
                        dict(JSON_HDR, **{"X-Forwarded-For": f"198.51.100.9, {client}"}))[0]
        codes = [reg(e, "203.0.113.5") for e in extra[:g.m.DRIVE_REGISTER_PER_MIN + 1]]
        assert codes[-1] == 429 and set(codes[:-1]) == {200}, codes
        assert reg(extra[-2], "203.0.113.6") == 200, "another Funnel client keeps its own bucket"
        assert _post(port, "/drivers/requests/reject-pending", {})[0] == 200
        assert reg(extra[-1], "203.0.113.5") == 429, "Reject all waiting leaves the flooding client limited"
    finally:
        del ENTRIES[2:]
        srv.shutdown()


def t_wrong_invites_never_count_toward_the_register_limit():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        for _ in range(g.m.DRIVE_REGISTER_PER_MIN + 5):
            assert _register(port, "wrong", entry="Team A #1", name="Max")[0] == 403
        assert _register(port, invite, entry="Team A #1", name="Max")[0] == 200, \
            "the invite is checked before the registration counts"
    finally:
        srv.shutdown()


def t_a_flood_for_one_slot_never_blocks_the_real_driver():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]

        def reg(name, client):
            return _req(port, f"/console/drive/register?i={invite}",
                        json.dumps({"entry": "Team A #1", "name": name}).encode(),
                        dict(JSON_HDR, **{"X-Forwarded-For": client}))[0]
        assert [reg(f"Bot {i}", "198.51.100.1") for i in range(8)] == [200] * 8
        assert reg("Max", "203.0.113.7") == 200, "another client registers for the same entry"
        data = json.loads(_req(port, "/drivers/requests")[1])
        assert sum(r["name"].startswith("Bot") for r in data["requests"]) == 3, data["requests"]
        assert all("client" not in r for r in data["requests"]), "the desk gets no client address"
    finally:
        srv.shutdown()


def t_an_evicted_registration_is_told_to_register_again():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        codes = [json.loads(_req(port, f"/console/drive/register?i={invite}",
                                 json.dumps({"entry": "Team A #1", "name": f"Bot {i}"}).encode(),
                                 dict(JSON_HDR, **{"X-Forwarded-For": "198.51.100.1"}))[1])["code"] for i in range(4)]
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": codes[0]})
        assert code == 410 and "dropped" in text and "register again" in text, (code, text)
        assert _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": codes[1]})[0] == 423
    finally:
        srv.shutdown()


def t_only_the_local_funnel_proxy_names_the_client():
    fwd = {"X-Forwarded-For": "198.51.100.9, 203.0.113.5"}
    assert g.m.drive_client_key("127.0.0.1", fwd) == "203.0.113.5", "the proxy appends the real client last"
    assert g.m.drive_client_key("::1", fwd) == "203.0.113.5"
    assert g.m.drive_client_key("100.64.0.7", fwd) == "100.64.0.7", "a tailnet peer cannot pick its bucket"
    assert g.m.drive_client_key("127.0.0.1", {}) == "127.0.0.1"
    assert g.m.drive_client_key("127.0.0.1", {"X-Forwarded-For": "2001:db8:1:2:aaaa::1"}) == \
        g.m.drive_client_key("2001:db8:1:2:bbbb::9", {}) == "2001:db8:1:2::/64", "IPv6 counts per /64"


def t_a_rejected_driver_cannot_be_moved_or_made_the_active_car():
    srv, port, path, _hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        _req(port, "/console/drive/ingest", tp.encode_batch([_wire_at(6, -20.0, 0)]), {"X-Driver-Code": issued})
        conn = _conn_of(path, issued)
        assert _post(port, "/drivers/requests/reject", {"conn": conn})[0] == 200
        for route, body in (("/drivers/reassign", {"conn": conn, "entry": "Team B #2"}),
                            ("/drivers/race/change", {"entry": "Team A #1", "conn": conn})):
            code, text, _h = _post(port, route, body)
            assert code == 409 and "rejected" in text, (route, code, text)
    finally:
        srv.shutdown()


def t_a_decision_survives_a_renewed_invite_and_a_failed_write_cleanly():
    import driver_requests
    srv, port, path, _hub = _serve()
    real_approve, real_save = driver_requests.Store.approve, driver_requests.Store._save
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        conn = _conn_of(path, issued)

        def gone(self, *a, **k):
            raise KeyError(conn)
        driver_requests.Store.approve = gone
        code, text, _h = _post(port, "/drivers/requests/approve", {"conn": conn})
        assert code == 404 and "renewed" in text, (code, text)
        driver_requests.Store.approve = real_approve

        def broken(self):
            raise OSError("disk full")
        driver_requests.Store._save = broken
        for route in ("approve", "reject", "reject-pending", "approve-pending"):
            code, text, _h = _post(port, f"/drivers/requests/{route}", {"conn": conn, "requests": [{"conn": conn}]})
            assert code == 500 and "could not be saved" in text and "disk full" not in text, (route, code, text)
        code, text, _h = _register(port, invite, entry="Team B #2", name="Ann")
        assert code == 500 and "could not be saved" in text, (code, text)
        driver_requests.Store._save = real_save
        reqs = json.loads(_req(port, "/drivers/requests")[1])["requests"]
        assert [(r["conn"], r["status"]) for r in reqs] == [(conn, "pending")], \
            ("a failed write leaves memory as it was", reqs)
    finally:
        driver_requests.Store.approve, driver_requests.Store._save = real_approve, real_save
        srv.shutdown()


def t_a_move_that_cannot_be_saved_leaves_the_sender_where_it_was():
    import driver_requests
    srv, port, path, hub = _serve()
    real_save, real_correct = driver_requests.Store._save, driver_requests.Store.correct
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": issued})
        conn = _conn_of(path, issued)

        def broken(self):
            raise OSError("disk full at /home/producer/runtime")
        driver_requests.Store._save = broken
        code, text, _h = _post(port, "/drivers/reassign", {"conn": conn, "entry": "Team B #2"})
        assert code == 500 and "could not be saved" in text and "disk full" not in text, (code, text)
        assert hub.connections()[0]["entry"] == "Team A #1", "the hub stays with the saved request"
        driver_requests.Store._save = real_save

        def gone(self, *a, **k):
            raise KeyError(conn)
        driver_requests.Store.correct = gone
        code, text, _h = _post(port, "/drivers/reassign", {"conn": conn, "entry": "Team B #2"})
        assert code == 404 and "renewed" in text, (code, text)
        assert hub.connections()[0]["entry"] == "Team A #1"
    finally:
        driver_requests.Store._save, driver_requests.Store.correct = real_save, real_correct
        srv.shutdown()


def t_both_desks_reject_every_waiting_request_at_once():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        kept = _approved(port, path, invite, entry="Team A #1", name="Max")
        waiting = [json.loads(_register(port, invite, entry="Team B #2", name=n)[1])["code"] for n in ("Ann", "Lea")]
        rc, alice = g._tok("dave"), g._tok("alice")
        for route in (f"/console/drive/requests/reject-pending?i={invite}",
                      f"/console/drivers/requests/reject-pending?t={alice}"):
            assert _post(port, route, {})[0] in (403, 404), route
        st, text, _h = _post(port, f"/console/race-control/drivers/requests/reject-pending?t={rc}", {})
        assert st == 200 and json.loads(text)["rejected"] == 2, text
        batch = tp.encode_batch([_wire(1)])
        assert [_req(port, "/console/drive/ingest", batch, {"X-Driver-Code": c})[0] for c in waiting] == [410, 410]
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": kept})[0] == 200, "approvals stay"
        last = _audit_of(srv)[-1]
        assert last["action"] == "driver_reject_pending" and last["who"] == "race_control:dave" \
            and len(last["conns"]) == 2, last
    finally:
        srv.shutdown()


def _waiting(port):
    reqs = json.loads(_req(port, "/drivers/requests")[1])["requests"]
    return [{k: r[k] for k in ("conn", "entry", "segment", "name")} for r in reqs if r["status"] == "pending"]


def t_both_desks_approve_the_waiting_requests_on_screen():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        kept = _approved(port, path, invite, entry="Team A #1", name="Max")
        ENTRIES.append("Team Z #3")
        waiting = {n: json.loads(_register(port, invite, entry=e, name=n)[1])["code"]
                   for e, n in (("Team B #2", "Ann"), ("Team Z #3", "Lea"))}
        ENTRIES.remove("Team Z #3")
        shown = _waiting(port)
        shown[0]["name"] = "Ann K"
        late = json.loads(_register(port, invite, entry="Team B #2", name="Late")[1])["code"]
        rc, alice = g._tok("dave"), g._tok("alice")
        for route in (f"/console/drive/requests/approve-pending?i={invite}",
                      f"/console/drivers/requests/approve-pending?t={alice}"):
            assert _post(port, route, {"requests": shown})[0] in (403, 404), route
        for bad in ({}, {"requests": "all"}, {"requests": [{"name": "Ann"}]}):
            st, text, _h = _post(port, f"/console/race-control/drivers/requests/approve-pending?t={rc}", bad)
            assert st == 400, f"a malformed body is refused: {bad} -> {st} {text}"
        st, text, _h = _post(port, f"/console/race-control/drivers/requests/approve-pending?t={rc}",
                             {"requests": shown})
        reply = json.loads(text)
        assert st == 200 and [a["name"] for a in reply["approved"]] == ["Ann K"], \
            f"the desk's edit is what gets approved: {text}"
        assert [(x["name"], x.get("reason")) for x in reply["skipped"]] == \
            [("Lea", "pick an entry from the list")], f"a request the single approve refuses stays waiting: {text}"
        batch = tp.encode_batch([_wire(1)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": waiting["Ann"]})[0] == 200
        assert [_req(port, "/console/drive/ingest", batch, {"X-Driver-Code": c})[0]
                for c in (waiting["Lea"], late)] == [423, 423], "skipped and late requests stay waiting"
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": kept})[0] == 200
        last = _audit_of(srv)[-1]
        assert (last["action"], last["who"], last["name"], last["entry"]) == \
            ("driver_approve", "race_control:dave", "Ann K", "Team B #2") and last["before"]["name"] == "Ann", \
            f"each approval is logged like a single one: {last}"
        again = json.loads(_post(port, "/drivers/requests/approve-pending", {"requests": shown})[1])
        assert again["approved"] == [] and [x["reason"] for x in again["skipped"]] == \
            ["this request is approved", "pick an entry from the list"], f"a decided request is skipped: {again}"
    finally:
        del ENTRIES[2:]
        srv.shutdown()


def t_approve_all_waiting_hands_the_hub_the_approved_values():
    srv, port, path, hub = _serve(solo=False, segments=["Stint 1", "Stint 2"])
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max", segment="Stint 2")[1])["code"]
        seen = []
        hub.update = lambda conn, **values: seen.append((conn, values))
        reply = json.loads(_post(port, "/drivers/requests/approve-pending", {"requests": _waiting(port)})[1])
        assert [(a["entry"], a["segment"]) for a in reply["approved"]] == [("Team A #1", "Stint 2")], reply
        assert seen == [(_conn_of(path, issued), {"entry": "Team A #1", "segment": "Stint 2", "name": "Max"})], \
            f"the hub counts the approved values, like a single approval: {seen}"
    finally:
        srv.shutdown()


def t_approvals_survive_a_relay_restart_and_a_new_invite_resets_them():
    path = os.path.join(tempfile.mkdtemp(), "driver-invite.json")
    srv, port, _p, _hub = _serve(invite_path=path)
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        waiting = json.loads(_register(port, invite, entry="Team B #2", name="Ann")[1])["code"]
    finally:
        srv.shutdown()
    srv, port, _p, hub = _serve(invite_path=path)
    try:
        batch = tp.encode_batch([_wire(1)])
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200, \
            "an approval holds across a restart"
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": waiting})[0] == 423
        driver_invite.create(path)
        assert json.loads(_req(port, "/drivers/requests")[1])["requests"] == [], "a renewed link resets them"
    finally:
        srv.shutdown()


def t_driver_credentials_reach_nothing_else():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = json.loads(_register(port, invite, entry="Team A #1", name="Max")[1])["code"]
        for route in ("/console", "/console/cockpit", "/console/status", "/console/drivers/data"):
            code, _t, _h = _req(port, f"{route}?i={invite}", headers={"X-Driver-Code": issued})
            assert code in (401, 403, 404), (route, code)
        code, _t, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]),
                            {"X-Driver-Code": "D1:forged.sig"})
        assert code == 403, code
        assert _req(port, "/console/drive/ingest", b"RCT1", {"X-Driver-Code": issued}, method="GET")[0] in (403, 405)
    finally:
        srv.shutdown()


def t_a_non_ascii_driver_code_is_refused_like_any_bad_code():
    srv, port, path, _hub = _serve()
    try:
        driver_invite.create(path)
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]),
                              {"X-Driver-Code": "D1:\u00e9.abc"})
        assert code == 403 and "register again" in text, (code, text)
    finally:
        srv.shutdown()


def t_the_served_sender_carries_the_relays_release():
    srv, port, path, _hub = _serve(app_version="v2.0.0")
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _req(port, f"/console/drive/sender.py?i={invite}")
        assert code == 200 and '\nRELEASE = "2.0.0"\n' in text, (code, "the invite's sender names the relay's release")
    finally:
        srv.shutdown()

def t_a_missing_sender_script_never_names_a_server_path():
    srv, port, path, _hub = _serve(sender_script_path=os.path.join(tempfile.mkdtemp(), "gone.py"))
    try:
        invite = driver_invite.create(path)["id"]
        code, text, _h = _req(port, f"/console/drive/sender.py?i={invite}")
        assert code == 404 and "looked_for" not in text and "gone.py" not in text, \
            ("a Funnel-reachable 404 must not leak the producer's path", code, text)
    finally:
        srv.shutdown()


def t_a_reassigned_sender_keeps_uploading_after_its_typo_entry_leaves():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        ENTRIES.append("Team Typo")
        try:
            issued = _approved(port, path, invite, entry="Team Typo", name="Max")
            _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": issued})
            assert hub.reassign(hub.connections()[0]["conn"], "Team B #2")
        finally:
            ENTRIES.remove("Team Typo")
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(2)]),
                              {"X-Driver-Code": issued})
        assert code == 200, ("the roster check must use the reassigned entry", code, text)
    finally:
        srv.shutdown()


def t_the_producer_disconnects_a_sender_on_the_tailnet():
    srv, port, path, hub = _serve()
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": issued})
        conn = hub.connections()[0]["conn"]
        code, text, _h = _req(port, "/drivers/disconnect", json.dumps({"conn": conn}).encode(),
                              {"Content-Type": "application/json"})
        assert code == 200 and json.loads(text) == {"ok": True}, (code, text)
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(2)]), {"X-Driver-Code": issued})
        assert code == 410 and "disconnected" in text, (code, text)
        req = json.loads(_req(port, "/drivers/requests")[1])["requests"][0]
        assert req["status"] == "approved" and req["disconnected"] is True, ("the desks see the disconnect", req)
        senders = [s for r in json.loads(_req(port, "/drivers/readiness")[1])["rows"] for s in r["senders"]]
        assert [s["approval"] for s in senders] == ["disconnected"], ("readiness says disconnected", senders)
    finally:
        srv.shutdown()


def t_a_disconnect_holds_across_a_relay_restart():
    path = os.path.join(tempfile.mkdtemp(), "driver-invite.json")
    srv, port, _p, hub = _serve(invite_path=path)
    batch = tp.encode_batch([_wire(1)])
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        assert _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})[0] == 200
        assert _post(port, "/drivers/disconnect", {"conn": _conn_of(path, issued)})[0] == 200
    finally:
        srv.shutdown()
    srv, port, _p, hub = _serve(invite_path=path)
    try:
        code, text, _h = _req(port, "/console/drive/ingest", batch, {"X-Driver-Code": issued})
        assert code == 410 and "disconnected" in text, ("a restart never lets a disconnected code back", code, text)
        assert hub.connections() == []
    finally:
        srv.shutdown()


def t_a_disconnect_that_cannot_be_saved_says_so_without_a_path():
    import driver_requests
    srv, port, path, _hub = _serve()
    real_save = driver_requests.Store._save
    try:
        invite = driver_invite.create(path)["id"]
        issued = _approved(port, path, invite, entry="Team A #1", name="Max")
        _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]), {"X-Driver-Code": issued})

        def broken(self):
            raise OSError("disk full at /home/producer/runtime")
        driver_requests.Store._save = broken
        code, text, _h = _post(port, "/drivers/disconnect", {"conn": _conn_of(path, issued)})
        assert code == 500 and "could not be saved" in text and "disk full" not in text, (code, text)
        driver_requests.Store._save = real_save
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(2)]), {"X-Driver-Code": issued})
        assert code == 410, ("the hub still refuses it until the relay restarts", code, text)
    finally:
        driver_requests.Store._save = real_save
        srv.shutdown()


def _wire_at(pid, along, lap):
    from test_race_distance import _pos
    x, z = _pos(along)
    plain = bytearray(_packet(lap=lap, speed_mps=50.0, pos=(x, 0.0, z)))
    struct.pack_into("<i", plain, 0x70, pid)
    return gt7_crypto.encrypt(bytes(plain), "A", iv=pid)


def t_ingested_telemetry_becomes_the_race_order_on_the_tailnet():
    sim = [100.0]                    # the relay's clock follows the simulated packets, not the host
    srv, port, path, _hub = _serve(clock=lambda: sim[0])
    try:
        invite = driver_invite.create(path)["id"]
        _req(port, "/drivers/race/settings", json.dumps({"formation": False}).encode(),
             {"Content-Type": "application/json"})
        codes = {e: _approved(port, path, invite, entry=e, name="N") for e in ENTRIES}
        for i in range(0, 600, 6):                      # ten seconds at 60 Hz, sampled at 10 Hz
            sim[0] = 100.0 + i / 60
            for entry, behind in ((ENTRIES[0], 20.0), (ENTRIES[1], 60.0)):
                along = 50.0 * i / 60 - behind               # from the grid across the line
                _req(port, "/console/drive/ingest",
                     tp.encode_batch([_wire_at(i + 6, along, 1 if along >= 0 else 0)]),
                     {"X-Driver-Code": codes[entry]})
        code, text, _h = _req(port, "/drivers/race")
        race = json.loads(text)
        assert code == 200 and race["state"] == "racing" and race["track"] == "t", race
        assert [r["entry"] for r in race["entries"]] == ENTRIES, race["entries"]
        assert race["settings"]["formation"] is False
        code, text, _h = _req(port, "/drivers/race/settings", json.dumps({"lap_count": 0}).encode(),
                              {"Content-Type": "application/json"})
        assert code == 400 and "lap_count" in text, (code, text)
        hdr = {"Content-Type": "application/json"}
        code, text, _h = _req(port, "/drivers/race/correct", json.dumps(
            {"entry": ENTRIES[1], "metres": 200, "reason": "missed lap"}).encode(), hdr)
        race = json.loads(text)["race"]
        assert code == 200 and [r["entry"] for r in race["entries"]] == ENTRIES[::-1], race["entries"]
        assert race["last_action"]["who"] == "tailnet" and race["last_action"]["action"] == "correct"
        code, text, _h = _req(port, "/drivers/race/correct", json.dumps(
            {"entry": ENTRIES[1], "metres": 200}).encode(), hdr)
        assert code == 400 and "reason" in text, (code, text)
        code, text, _h = _req(port, "/drivers/race/red-flag", json.dumps({"mode": "neutralise"}).encode(), hdr)
        assert code == 200 and json.loads(text)["race"]["red_flag"]["mode"] == "neutralise", text
        code, text, _h = _req(port, "/drivers/race/release", b"{}", hdr)
        assert code == 200 and json.loads(text)["race"]["red_flag"] is None
        code, text, _h = _req(port, "/drivers/race/change", json.dumps(
            {"entry": ENTRIES[0], "conn": "nobody"}).encode(), hdr)
        assert code == 400 and "sender" in text, (code, text)
        for action, state in (("final-lap", "final_lap"), ("finish", "finished"), ("reset", "waiting")):
            code, text, _h = _req(port, f"/drivers/race/{action}", b"{}", {"Content-Type": "application/json"})
            assert code == 200 and json.loads(text)["state"] == state, (action, code, text)
        assert _req(port, "/console/drivers/race")[0] in (401, 403, 404), "the race controls stay on the tailnet"
    finally:
        srv.shutdown()


def _lap_two_with_a_resent_batch(resend):
    """One car drives from the grid into lap 2; the batch across that line is posted, its
    reply is lost, and five seconds later the sender posts it again with what it queued
    since. Returns the car's distance after that post."""
    from test_race_distance import L
    sim = [100.0]
    srv, port, path, _hub = _serve(clock=lambda: sim[0])
    try:
        invite = driver_invite.create(path)["id"]
        _req(port, "/drivers/race/settings", json.dumps({"formation": False}).encode(),
             {"Content-Type": "application/json"})
        code = _approved(port, path, invite, entry=ENTRIES[0], name="N")

        def wire(i):
            along = 50.0 * i / 60 - 25.0
            return _wire_at(6 + i, along, max(0, math.floor(along / L) + 1))

        def deliver(wires):
            assert _req(port, "/console/drive/ingest", tp.encode_batch(wires), {"X-Driver-Code": code})[0] == 200
        cross = math.ceil((L + 25.0) * 60 / 50.0 / 6) * 6
        for i in range(0, cross - 36, 6):           # one sampled packet per post
            sim[0] = 100.0 + i / 60
            deliver([wire(i)])
        crossing = [wire(i) for i in range(cross - 36, cross + 36, 6)]
        sim[0] = 100.0 + (cross + 30) / 60
        deliver(crossing)
        sim[0] += 5.0
        deliver((crossing if resend else []) + [wire(i) for i in range(cross + 36, cross + 36 + 300, 6)])
        race = json.loads(_req(port, "/drivers/race")[1])
        return race["entries"][0]["distance_m"]
    finally:
        srv.shutdown()


def t_a_batch_posted_twice_never_restarts_the_race():
    clean, twice = _lap_two_with_a_resent_batch(False), _lap_two_with_a_resent_batch(True)
    assert clean > 3000, f"the car is in lap 2: {clean}"
    assert twice == clean, f"a resent batch must not cost the team its distance: {twice} != {clean}"

def t_both_desks_set_and_clear_an_estimate_and_bad_input_is_refused():
    sim = [100.0]
    srv, port, path, _hub = _serve(clock=lambda: sim[0])
    hdr = {"Content-Type": "application/json"}
    try:
        invite = driver_invite.create(path)["id"]
        _req(port, "/drivers/race/settings", json.dumps({"formation": False}).encode(), hdr)
        codes = {e: _approved(port, path, invite, entry=e, name="N") for e in ENTRIES}
        for i in range(0, 600, 6):
            sim[0] = 100.0 + i / 60
            quiet = i >= 600 - (driver_race.race_distance.NO_DATA_S + 1) * 60
            for entry, behind in ((ENTRIES[0], 20.0),) + (() if quiet else ((ENTRIES[1], 60.0),)):
                along = 50.0 * i / 60 - behind
                _req(port, "/console/drive/ingest",
                     tp.encode_batch([_wire_at(i + 6, along, 1 if along >= 0 else 0)]),
                     {"X-Driver-Code": codes[entry]})
        rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
        body = json.dumps({"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": 1.5}).encode()
        st, text, _h = _req(port, f"/console/race-control/drivers/race/estimate?t={rc}", body, hdr)
        race = json.loads(text)["race"] if st == 200 else {}
        assert st == 200 and race["last_action"]["who"] == "race_control:dave", (st, text[:300])
        assert race["entries"][1]["estimate"] == {"ref": ENTRIES[0], "seconds": 1.5, "ahead": False, "frozen": False}, \
            race["entries"][1]
        ahead = json.dumps({"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": 1.5, "ahead": True}).encode()
        st, text, _h = _req(port, f"/console/race-control/drivers/race/estimate?t={rc}", ahead, hdr)
        est = [e["estimate"] for e in json.loads(text)["race"]["entries"] if e["entry"] == ENTRIES[1]] \
            if st == 200 else None
        assert est == [{"ref": ENTRIES[0], "seconds": 1.5, "ahead": True, "frozen": False}], (st, text[:300])
        st, text, _h = _req(port, f"/console/drivers/race/estimate?t={director}",
                            json.dumps({"entry": ENTRIES[1], "clear": True}).encode(), hdr)
        assert st == 200 and json.loads(text)["race"]["entries"][1]["estimate"] is None, (st, text[:300])
        assert _req(port, f"/console/drivers/race/estimate?t={alice}", body, hdr)[0] == 403, \
            "a commentator never sets an estimate"
        for bad in ({"entry": "Invented Team", "ref": ENTRIES[0], "seconds": 1},
                    {"entry": ENTRIES[1], "ref": "Invented Team", "seconds": 1},
                    {"entry": ENTRIES[1], "ref": ENTRIES[1], "seconds": 1},
                    {"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": -1},
                    {"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": "1"},
                    {"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": 1, "ahead": "yes"},
                    {"entry": ENTRIES[1], "ref": ENTRIES[0], "seconds": 1, "ahead": 1}):
            st, text, _h = _req(port, f"/console/race-control/drivers/race/estimate?t={rc}",
                                json.dumps(bad).encode(), hdr)
            assert st == 400, (bad, st, text)
        raw = ('{"entry": "%s", "ref": "%s", "seconds": Infinity}' % (ENTRIES[1], ENTRIES[0])).encode()
        st, text, _h = _req(port, "/drivers/race/estimate", raw, hdr)
        assert st == 400, f"a non-finite estimate is refused: {st} {text}"
    finally:
        srv.shutdown()


def t_both_desks_retire_a_car_and_name_a_driver_and_bad_input_is_refused():
    srv, port, _path, _hub = _serve()
    hdr = {"Content-Type": "application/json"}
    try:
        rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
        st, text, _h = _req(port, f"/console/race-control/drivers/race/retire?t={rc}",
                            json.dumps({"entry": ENTRIES[1], "on": True}).encode(), hdr)
        race = json.loads(text)["race"] if st == 200 else {}
        assert st == 200 and race["last_action"]["who"] == "race_control:dave", (st, text[:300])
        assert race["last_action"]["action"] == "retire"
        st, text, _h = _req(port, f"/console/drivers/race/retire?t={director}",
                            json.dumps({"entry": ENTRIES[1], "on": False}).encode(), hdr)
        assert st == 200 and json.loads(text)["race"]["last_action"]["who"] == "director:bob", (st, text[:300])
        st, text, _h = _req(port, f"/console/drivers/race/driver-name?t={director}",
                            json.dumps({"entry": ENTRIES[0], "driver": "", "name": "Kim Berg"}).encode(), hdr)
        assert st == 200 and json.loads(text)["race"]["driver_overrides"] == [
            {"entry": ENTRIES[0], "driver": "", "name": "Kim Berg"}], (st, text[:300])
        st, text, _h = _req(port, f"/console/race-control/drivers/race/driver-name?t={rc}",
                            json.dumps({"entry": ENTRIES[0], "name": ""}).encode(), hdr)
        assert st == 200 and json.loads(text)["race"]["driver_overrides"] == [], (st, text[:300])
        for action, body in (("retire", {"entry": ENTRIES[0], "on": True}),
                             ("driver-name", {"entry": ENTRIES[0], "name": "X"})):
            assert _req(port, f"/console/drivers/race/{action}?t={alice}", json.dumps(body).encode(),
                        hdr)[0] == 403, f"a commentator never reaches {action}"
        for action, bad in (("retire", {"entry": "Invented Team", "on": True}),
                            ("retire", {"entry": ENTRIES[0], "on": "yes"}),
                            ("driver-name", {"entry": "Invented Team", "name": "X"}),
                            ("driver-name", {"entry": ENTRIES[0], "name": "x" * 25}),
                            ("driver-name", {"entry": ENTRIES[0], "name": "x\ud800"}),
                            ("driver-name", {"entry": ENTRIES[0], "driver": "a\nb", "name": "Ann"}),
                            ("driver-name", {"entry": ENTRIES[0], "name": 5})):
            st, text, _h = _req(port, f"/console/race-control/drivers/race/{action}?t={rc}",
                                json.dumps(bad).encode(), hdr)
            assert st == 400, (action, bad, st, text)
    finally:
        srv.shutdown()


def t_race_control_sets_a_class_lap_count_per_stint():
    roster = {ENTRIES[0]: {"carClass": "GT3"}, ENTRIES[1]: {"carClass": "GT4"}}
    sched, ctl = _stint_schedule()
    srv, port, _path, _hub = _serve(solo=False, setup_ctl=ctl,
                                    context=lambda: {"roster": roster, "stint": "Stint 1", "mode": "race"})
    srv.relay.race_source = sched
    rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
    url = "/console/race-control/drivers/race/stint-laps?t="
    try:
        st, text, _h = _post(port, url + rc, {"row": 2, "class": "gt4", "laps": 54})
        race = json.loads(text)["race"] if st == 200 else {}
        assert st == 200 and race["class_laps"] == {"GT4": 54}, \
            f"the count of the row on air reaches the race at once, under the roster's name: {st} {text[:300]}"
        assert race["last_action"]["who"] == "race_control:dave" and race["last_action"]["action"] == "stint_laps"
        seen = []
        real = ctl.schedule_class_laps
        audit = driver_race.audit_path_for(srv.race_svc._path)

        def spy(*a):
            with open(audit, encoding="utf-8") as fh:
                seen.append(fh.read().count('"stint_laps"'))
            return real(*a)
        ctl.schedule_class_laps = spy
        st, text, _h = _post(port, url + rc, {"row": 3, "class": "GT4", "laps": 50})
        assert seen == [2], f"the change is audited before it applies: {seen}"
        assert st == 200 and json.loads(text)["race"]["class_laps"] == {"GT4": 54}, "another stint keeps its own"
        stints = json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["stints"]
        assert [x["class_laps"] for x in stints] == [{"GT4": 54}, {"GT4": 50}], stints
        assert ctl.saves.next_job() == (g.m.CLASS_LAPS_PREFIX + "GT4", 2,
                                        {"class": "GT4", "class_laps": "54"}, 1), "the sheet gets it after"
        st, text, _h = _post(port, f"/console/drivers/race/stint-laps?t={director}", {"row": 2, "class": "GT4",
                                                                                     "laps": None})
        assert st == 200 and json.loads(text)["race"]["class_laps"] == {}, (st, text[:300])
        assert _post(port, f"/console/drivers/race/stint-laps?t={alice}",
                     {"row": 2, "class": "GT4", "laps": 5})[0] == 403, "a commentator never sets a class lap count"
        for bad in ({"row": 2, "class": "GT4", "laps": 0}, {"row": 2, "class": "GT4", "laps": "x"},
                    {"row": 2, "class": "LMP", "laps": 5}, {"row": 2, "class": ["GT4"], "laps": 5},
                    {"row": 2, "class": "GT4"}, {"row": 9, "class": "GT4", "laps": 5}):
            st, text, _h = _post(port, url + rc, bad)
            assert st == 400, (bad, st, text)
        assert _post(port, url + rc, {"class": "GT4", "laps": 5, "row": 2})[0] == 200
        assert _req(port, f"/console/race-control/drivers/race/class-laps?t={rc}",
                    json.dumps({"class": "GT4", "laps": 5}).encode(), {"Content-Type": "application/json"})[0] in (403, 404), \
            "the old per-stint store is gone"
    finally:
        srv.shutdown()


def t_the_fastest_lap_route_takes_a_class():
    roster = {ENTRIES[0]: {"carClass": "GT3"}, ENTRIES[1]: {"carClass": "GT4"}}
    srv, port, _path, _hub = _serve(context=lambda: {"roster": roster, "stint": "S1", "mode": "race"})
    hdr = {"Content-Type": "application/json"}
    try:
        rc = g._tok("dave")
        url = f"/console/race-control/drivers/race/fastest?t={rc}"
        st, text, _h = _req(port, url, json.dumps({"entry": ENTRIES[0], "driver": "Ann", "ms": 61000}).encode(), hdr)
        assert st == 200, (st, text[:300])
        st, text, _h = _req(port, url, json.dumps({"entry": ENTRIES[1], "driver": "Bo", "ms": 62000,
                                                   "class": "GT4"}).encode(), hdr)
        race = json.loads(text)["race"] if st == 200 else {}
        assert st == 200 and race["class_fastest"]["GT4"]["entry"] == ENTRIES[1], (st, text[:300])
        assert race["fastest"]["entry"] == ENTRIES[0], f"a class lap never replaces the overall one: {race['fastest']}"
        st, text, _h = _req(port, url, json.dumps({"class": "GT3"}).encode(), hdr)
        race = json.loads(text)["race"] if st == 200 else {}
        assert st == 200 and race["class_fastest"]["GT3"] is None and race["fastest"]["entry"] == ENTRIES[0], \
            (st, text[:300])
        for bad in ({"class": "LMP"}, {"class": ""}, {"class": 5},
                    {"entry": ENTRIES[0], "driver": "Ann", "ms": 61000, "class": "GT4"}):
            st, text, _h = _req(port, url, json.dumps(bad).encode(), hdr)
            assert st == 400, (bad, st, text)
    finally:
        srv.shutdown()


def t_schedule_laps_columns_per_class_are_parsed():
    text = ("URL,Stint,Laps,Laps GT3,laps gt4,Laps \n"
            "UCaaaaaaaaaaaaaaaaaaaaaa,S1,20,54,x,7\n"
            "UCbbbbbbbbbbbbbbbbbbbbbb,S2,,0,1000,\n"
            "UCcccccccccccccccccccccc,S3,,12,\n")
    assert g.m.ScheduleSource._parse_laps(text) == {2: 20}, "the plain Laps column stays the fastest class's"
    assert g.m.ScheduleSource._parse_class_laps(text) == {2: {"GT3": 54}, 4: {"GT3": 12}}, \
        g.m.ScheduleSource._parse_class_laps(text)
    src = g.m.ScheduleSource("", os.path.join(tempfile.mkdtemp(), "c.txt"), None)
    src.rows = g.m.ScheduleSource._parse_rows(text)
    src.class_laps = g.m.ScheduleSource._parse_class_laps(text)
    assert [src.class_laps_at(i) for i in (0, 1, 2, 3)] == [{"GT3": 54}, {}, {"GT3": 12}, {}]


def t_the_qualifying_tab_reads_class_and_entrants_per_row():
    text = ("URL,Stint,Class,Entrants\n"
            "UCaaaaaaaaaaaaaaaaaaaaaa,Q1 A,,A\n"
            ",Q1 B, , b \n"
            ",SP,GT3,top 7 of Q1 A, Q1 B\n")
    assert g.m.ScheduleSource._parse_segment_plan(text) == {
        2: {"class": "", "entrants": "A"}, 3: {"class": "", "entrants": "b"},
        4: {"class": "GT3", "entrants": "top 7 of Q1 A"}}, \
        "an unquoted comma splits the cell, the Sheet's CSV export quotes it"
    quoted = 'URL,Stint,Entrants\n,SP,"top 7 of Q1 A, Q1 B"\n'
    assert g.m.ScheduleSource._parse_segment_plan(quoted) == {2: {"class": "", "entrants": "top 7 of Q1 A, Q1 B"}}
    assert g.m.ScheduleSource._parse_segment_plan("URL,Stint\n,Q1\n") == {}, "no columns, no plan"
    src = g.m.ScheduleSource("", os.path.join(tempfile.mkdtemp(), "c.txt"), None)
    src.csv_url = "http://sheet"
    real = g.m.urlopen

    class _Resp:
        def __init__(self, body): self.body = body
        def read(self): return self.body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    g.m.urlopen = lambda req, timeout=15: _Resp(quoted.encode())
    try:
        assert src.refresh() is True
    finally:
        g.m.urlopen = real
    assert src.segment_plan() == {2: {"class": "", "entrants": "top 7 of Q1 A, Q1 B"}}, src.segment_plan()


def t_the_stint_watch_hands_every_rows_class_counts_whatever_row_is_on_air():
    import threading, time

    class Source:
        counts = [{"GT4": 40}, {"GT4": 41}, {}]

        def get_rows(self):
            return [("u", "A", "S1", 2), ("u", "B", "S2", 3), ("u", "C", "S3", 4)]

        def final_laps(self):
            return None

        def class_laps_at(self, idx):
            return dict(self.counts[idx])

    class Relay:
        solo, mode, race_source, idx = False, "race", Source(), 0
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok

        def on_air_row_idx(self):
            return self.idx

    got = []

    class Svc:
        def set_stints(self, count, final_laps, class_laps):
            got.append((count, final_laps, class_laps))

    relay, stop = Relay(), threading.Event()
    worker = threading.Thread(target=g.m.stint_watch,
                              args=(relay, Svc(), stop, lambda: None, 0.01), daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 2
        while not got and time.monotonic() < deadline:
            time.sleep(0.01)
        Source.counts[0] = {"GT4": 39}
        while len(got) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        relay.idx = 2
        time.sleep(0.1)
    finally:
        stop.set()
        worker.join(2)
    assert got == [(3, None, [{"GT4": 40}, {"GT4": 41}, {}]), (3, None, [{"GT4": 39}, {"GT4": 41}, {}])], \
        f"every row's counts reach the race, a desk change once, NEXT nothing: {got}"


def t_a_solo_stint_watch_never_reads_the_schedule():
    import threading, time

    class Source:
        def get_rows(self):
            raise AssertionError("solo read the Schedule rows")

        def final_laps(self):
            raise AssertionError("solo read the final lap count")

        def class_laps_at(self, _idx):
            raise AssertionError("solo read the class lap counts")

    class Relay:
        solo, mode, race_source = True, "race", Source()
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok
        errors = []

        def on_air_row_idx(self):
            raise AssertionError("solo has no row on air")

    got = []

    class Svc:
        def set_stints(self, *args):
            got.append(args)

    relay, stop = Relay(), threading.Event()
    relay._warn_tick_error = lambda what, exc: relay.errors.append((what, exc))
    worker = threading.Thread(target=g.m.stint_watch, args=(relay, Svc(), stop, lambda: None, 0.01), daemon=True)
    worker.start()
    time.sleep(0.2)
    stop.set()
    worker.join(2)
    assert got == [] and relay.errors == [], f"solo passes nothing and logs nothing: {got} {relay.errors}"


def t_the_stint_watch_records_the_race_stint_on_air():
    class Source:
        def get_rows(self):
            return [("u", "A", "S1", 2), ("u", "B", "S2", 3), ("u", "C", "S3", 4)]

        def final_laps(self):
            return None

        def class_laps_at(self, idx):
            return {}

    class Relay:
        solo, mode, race_source, idx = False, "race", Source(), 0
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok

        def on_air_row_idx(self):
            return self.idx

    class Svc:
        def set_stints(self, *_args):
            pass

    def _read(path):
        try:
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return None

    def _wait(path, want):
        deadline = time.monotonic() + 2
        while _read(path) != want and time.monotonic() < deadline:
            time.sleep(0.01)
        return _read(path)

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "on-air.json")
        relay, stop = Relay(), threading.Event()
        worker = threading.Thread(target=g.m.stint_watch,
                                  args=(relay, Svc(), stop, lambda: None, 0.01),
                                  kwargs={"on_air_path": path, "clock": lambda: 1000.0},
                                  daemon=True)
        worker.start()
        try:
            want = {"stint": 1, "alive": 1000.0}
            assert _wait(path, want) == want, "the start row is recorded with the relay's stamp"
            relay.idx = 2
            want = {"stint": 3, "alive": 1000.0}
            assert _wait(path, want) == want, "a stint switch is recorded"
            relay.mode, relay.idx = "qualifying", 0
            time.sleep(0.1)
            assert _read(path)["stint"] == 3, "qualifying never overwrites the race stint"
        finally:
            stop.set()
            worker.join(2)


def t_a_failed_on_air_write_is_retried_on_the_next_tick():
    import tempfile

    class Source:
        def get_rows(self):
            return [("u", "A", "S1", 2), ("u", "B", "S2", 3)]

    class Relay:
        solo, mode, race_source = False, "race", Source()

        def on_air_row_idx(self):
            return 1

    with tempfile.TemporaryDirectory() as tmp:
        folder = os.path.join(tmp, "later")
        path = os.path.join(folder, "on-air.json")
        state = {"stint": None, "at": None}
        g.m._on_air_tick(Relay(), path, state, lambda: 100.0)
        os.makedirs(folder)
        g.m._on_air_tick(Relay(), path, state, lambda: 101.0)
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"stint": 2, "alive": 101.0}, "the next tick retries a failed write"


def t_the_on_air_record_waits_for_the_schedule():
    import tempfile

    class Source:
        rows = []

        def get_rows(self):
            return self.rows

    class Relay:
        solo, mode, race_source = False, "race", Source()

        def on_air_row_idx(self):
            return 0

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "on-air.json")
        state = {"stint": 5, "at": None}
        relay = Relay()
        g.m._on_air_tick(relay, path, state, lambda: 100.0)
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"stint": 5, "alive": 100.0}, \
                "an empty schedule cache keeps the recorded stint, never stint 1"
        relay.race_source.rows = [("u", "A", "S1", 2)]
        g.m._on_air_tick(relay, path, state, lambda: 101.0)
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"stint": 1, "alive": 101.0}, "a loaded schedule records its row"


def t_the_on_air_record_follows_a_live_mode_switch():
    import tempfile

    class Source:
        def get_rows(self):
            return [("u", "A", "S1", 2), ("u", "B", "S2", 3)]

    class Relay:
        solo, mode, race_source = False, "race", Source()

        def on_air_row_idx(self):
            return 1

    def record(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "on-air.json")
        state, relay = {"stint": None, "at": None}, Relay()
        g.m._on_air_tick(relay, path, state, lambda: 100.0)
        assert record(path) == {"stint": 2, "alive": 100.0}
        relay.mode = "qualifying"
        g.m._on_air_tick(relay, path, state, lambda: 101.0)
        assert record(path) == {"stint": 2, "alive": 101.0, "mode": "qualifying"}, \
            "a switch to qualifying is recorded on the next tick, with the race stint kept"
        relay.mode = "race"
        g.m._on_air_tick(relay, path, state, lambda: 102.0)
        assert record(path) == {"stint": 2, "alive": 102.0}, "and so is the switch back"
        g.m._on_air_tick(relay, path, state, lambda: 103.0)
        assert record(path)["alive"] == 102.0, "an unchanged tick writes nothing"


def t_main_hands_the_profiles_invite_to_the_stint_watch():
    import inspect

    class Cache:
        invite = None

        def get(self):
            return self.invite

    cache = Cache()
    kw = g.m._on_air_watch_kwargs("/rt", cache)
    assert kw["on_air_path"] == os.path.join("/rt", "on-air.json")
    assert kw["invite_active"]() is False, "no invite: no record"
    cache.invite = {"id": "x"}
    assert kw["invite_active"]() is True, "the watch follows the invite file through the cache"
    src = inspect.getsource(g.m.main)
    assert "_hub_invite = driver_invite.Cache(driver_invite.path_in(runtime))" in src
    assert "kwargs=_on_air_watch_kwargs(runtime, _hub_invite)" in src, \
        "main gives the stint watch the profile's invite cache"


def t_any_relay_of_an_unstopped_event_records_the_stint_and_its_stamp():
    import tempfile, threading, time

    class Source:
        def get_rows(self):
            return [("u", "A", "S%d" % i, i) for i in range(1, 9)]

        def final_laps(self):
            return None

        def class_laps_at(self, idx):
            return {}

    class Relay:
        solo, mode, race_source, idx = False, "race", Source(), 6
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok

        def on_air_row_idx(self):
            return self.idx

    class Svc:
        def set_stints(self, *_args):
            pass

    def _run(path, active):
        stop = threading.Event()
        worker = threading.Thread(target=g.m.stint_watch,
                                  args=(Relay(), Svc(), stop, lambda: None, 0.01),
                                  kwargs={"on_air_path": path, "clock": lambda: 500.0,
                                          "invite_active": lambda: active}, daemon=True)
        worker.start()
        deadline = time.monotonic() + (2 if active else 0.2)
        while not os.path.exists(path) and time.monotonic() < deadline:
            time.sleep(0.01)
        stop.set()
        worker.join(2)

    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "on-air.json")
        _run(path, active=False)
        assert not os.path.exists(path), "no invite, no event: the relay writes no record"
        _run(path, active=True)
        with open(path, encoding="utf-8") as fh:
            assert json.load(fh) == {"stint": 7, "alive": 500.0}, \
                "a relay restarted by hand mid-event records the latest stint and its stamp"


def _watch(relay, svc, settings_laps, until):
    import threading, time
    stop = threading.Event()
    worker = threading.Thread(target=g.m.stint_watch, args=(relay, svc, stop, settings_laps, 0.01), daemon=True)
    worker.start()
    try:
        deadline = time.monotonic() + 2
        while not until() and time.monotonic() < deadline:
            time.sleep(0.01)
        time.sleep(0.05)
    finally:
        stop.set()
        worker.join(2)


def t_the_stint_watch_hands_the_same_stints_whatever_row_is_on_air():
    class Source:
        rows = [("u", "A", "S1", 2), ("u", "B", "S2", 3), ("u", "C", "S3", 4)]

        def get_rows(self):
            return list(self.rows)

        def final_laps(self):
            return 24

        def class_laps_at(self, idx):
            return {}

    class Relay:
        solo, mode, race_source, idx = False, "race", Source(), 0
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok

        def on_air_row_idx(self):
            return self.idx

    want = [(3, 24, [{}, {}, {}])]
    for presses in ((), (1, 2), (2,)):                  # NEXT never, row by row, straight to the last
        calls, relay = [], Relay()

        class Svc:
            def set_stints(self, count, final_laps, class_laps, calls=calls):
                calls.append((count, final_laps, class_laps))

        def press(relay=relay, presses=presses, calls=calls):
            for idx in presses:
                relay.idx = idx
            return bool(calls)
        _watch(relay, Svc(), lambda: 9, press)
        assert calls == want, f"the stints never follow the row on air ({presses}): {calls}"
    calls, relay = [], Relay()
    relay.idx = 2

    class Svc:
        def set_stints(self, *args):
            calls.append(args)
    Source.final_laps = lambda self: None
    _watch(relay, Svc(), lambda: 9, lambda: bool(calls))
    assert calls == [(3, 9, [{}, {}, {}])], f"without a Laps cell the event setting counts: {calls}"
    calls.clear()
    Source.rows = []
    _watch(Relay(), Svc(), lambda: 9, lambda: False)
    assert calls == [], "an unread Schedule hands no stint count"
    Source.rows = [("u", "A", "S1", 2)]
    quali = Relay()
    quali.mode = "qualifying"
    _watch(quali, Svc(), lambda: 9, lambda: False)
    assert calls == [], "qualifying hands the race no stints"


def t_a_changed_final_lap_count_reaches_the_race_at_once():
    laps = {"n": 24}

    class Source:
        def get_rows(self):
            return [("u", "A", "S1", 2), ("u", "B", "S2", 3)]

        def final_laps(self):
            return laps["n"]

        def class_laps_at(self, idx):
            return {}

    class Relay:
        solo, mode, race_source, idx = False, "race", Source(), 0
        _warn_tick_error, _tick_ok = g.m.Relay._warn_tick_error, g.m.Relay._tick_ok

        def on_air_row_idx(self):
            return self.idx

    got = []

    class Svc:
        def set_stints(self, count, final_laps, _class_laps):
            got.append((count, final_laps))
            if final_laps == 24:
                laps["n"] = 20
            elif final_laps == 20:
                laps["n"] = None
    _watch(Relay(), Svc(), lambda: 30, lambda: got[-1:] == [(2, 30)])
    assert got == [(2, 24), (2, 20), (2, 30)], \
        f"each change of the last row's count reaches the race once, a cleared one falls back to the setting: {got}"


def _stint_schedule():
    sched = g.m.ScheduleSource("http://sched", os.path.join(tempfile.mkdtemp(), "c.txt"), None)
    sched.fetch = lambda timeout=15: [("https://youtu.be/a", "A", "Stint 1", 2),
                                      ("https://youtu.be/b", "B", "Stint 2", 3)]
    sched._fetched_laps = {2: 14, 3: 14}
    sched.refresh()
    ctl = g.m.SetupControl("http://push", None, schedule_source=sched)
    ctl.autostart_worker = False
    return sched, ctl


def t_race_control_sets_a_stint_lap_count_that_the_race_shows_at_once():
    sched, ctl = _stint_schedule()
    srv, port, _path, _hub = _serve(solo=False, setup_ctl=ctl)
    srv.relay.race_source = sched
    rc, alice = g._tok("dave"), g._tok("alice")
    try:
        st, text, _h = _post(port, f"/console/race-control/drivers/race/stint-laps?t={rc}", {"row": 3, "laps": 11})
        assert st == 200 and json.loads(text)["ok"] is True, (st, text)
        race = json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])
        assert race["stints"] == [{"row": 2, "stint": "Stint 1", "laps": 14, "sync": None,
                                   "class_laps": {}, "class_sync": {}},
                                  {"row": 3, "stint": "Stint 2", "laps": 11, "sync": "saving",
                                   "class_laps": {}, "class_sync": {}}], race["stints"]
        assert race["stint_row"] == 2, "the row on air"
        assert ctl.saves.next_job() == (g.m.LAPS_TARGET, 3, {"laps": "11"}, 1), "the sheet gets the count after"
        assert (srv.race_svc._stints, srv.race_svc._final_laps) == (2, 11), \
            "the race gets the last row's count at once, before the next watch tick"
        srv.relay.mode = "qualifying"
        st, _t, _h = _post(port, f"/console/race-control/drivers/race/stint-laps?t={rc}", {"row": 3, "laps": 12})
        assert st == 200 and srv.race_svc._final_laps == 11, "qualifying hands the race no stints"
        srv.relay.mode = "race"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/stint-laps?t={rc}", {"row": 3, "laps": 0})
        assert st == 400 and "1 to 999" in json.loads(text)["error"], (st, text)
        st, text, _h = _post(port, f"/console/race-control/drivers/race/stint-laps?t={rc}", {"row": 3})
        assert st == 400, "a missing count is no clear"
        st, _t, _h = _post(port, f"/console/race-control/drivers/race/stint-laps?t={alice}", {"row": 3, "laps": 9})
        assert st == 403, "a commentator sets no lap count"
        with open(driver_race.audit_path_for(srv.race_svc._path), encoding="utf-8") as fh:
            assert '"stint_laps"' in fh.read(), "the change is logged with its author"
    finally:
        srv.shutdown()


def t_a_solo_race_has_no_stint_list():
    roster = {ENTRIES[0]: {"carClass": "GT3"}, ENTRIES[1]: {"carClass": "GT4"}}
    sched, ctl = _stint_schedule()
    srv, port, _path, _hub = _serve(solo=True, setup_ctl=ctl,
                                    context=lambda: {"roster": roster, "stint": None, "mode": "race"})
    srv.relay.race_source = sched
    try:
        race = json.loads(_req(port, "/drivers/race")[1])
        assert "stints" not in race, "a single lobby keeps its own lap count"
        st, _t, _h = _post(port, "/drivers/race/stint-laps", {"row": 2, "laps": 9})
        assert st == 409, st
        st, _t, _h = _post(port, "/drivers/race/stint-laps", {"row": 2, "class": "GT4", "laps": 9})
        assert st == 409, st
        assert len(ctl.saves) == 0, "solo never queues a Sheet write"
        st, text, _h = _post(port, "/drivers/race/settings", {"class_laps": {"GT4": 9}})
        race = json.loads(_req(port, "/drivers/race")[1])
        assert st == 200 and race["class_laps"] == {"GT4": 9}, \
            f"solo keeps the class count in the event settings: {st} {text[:200]}"
        assert len(ctl.saves) == 0, "and nothing reaches the Sheet"
    finally:
        srv.shutdown()


def t_race_control_times_an_entry_whose_driver_never_sent_in_qualifying():
    import json as _json
    ctx = {"roster": {e: {"number": str(i + 1), "cupTeam": "Cup " + str(i)} for i, e in enumerate(ENTRIES)},
           "stint": "Q", "remaining": None, "mode": "qualifying", "segment": "Q", "connections": []}
    srv, port, path, _hub = _serve(context=lambda: ctx)
    hdr = {"Content-Type": "application/json"}
    try:
        invite = driver_invite.create(path)["id"]
        _approved(port, path, invite, entry=ENTRIES[1], name="Lea")
        rc = g._tok("dave")
        st, text, _h = _req(port, f"/console/race-control/drivers/readiness?t={rc}")
        assert st == 200 and [r["entry"] for r in _json.loads(text)["rows"]] == ENTRIES, \
            f"the entry picker lists every roster entry, sender or not: {text}"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali-lap?t={rc}",
                            _json.dumps({"entry": ENTRIES[1], "ms": 91000}).encode(), hdr)
        assert st == 200, (st, text)
        row = _json.loads(text)["race"]["qualifying"][0]
        assert (row["entry"], row["number"], row["team"], row["driver"], row["best_ms"], row["last_lap_ms"]) == \
            (ENTRIES[1], "2", "Cup 1", "Lea", 91000, 91000), f"the approved driver's lap, as GT7 would send it: {row}"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali?t={rc}",
                            _json.dumps({"entry": ENTRIES[0], "ms": 90000}).encode(), hdr)
        rows = _json.loads(text)["race"]["qualifying"]
        assert st == 200 and [(r["entry"], r["gap_ms"], r["interval_ms"]) for r in rows] == [
            (ENTRIES[0], 0, None), (ENTRIES[1], 1000, 1000)], f"a set time ranks an entry without a sender: {rows}"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali-lap?t={rc}",
                            _json.dumps({"entry": "Invented Team", "ms": 91000}).encode(), hdr)
        assert st == 400 and "unknown entry" in text, "only roster entries get a lap"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/dc?t={rc}",
                            _json.dumps({"entry": "Invented Team"}).encode(), hdr)
        assert st == 400 and "unknown entry" in text, "only roster entries get a DC"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali-lap?t={rc}",
                            _json.dumps({"entry": ENTRIES[0], "ms": "1:30"}).encode(), hdr)
        assert st == 400 and "milliseconds" in text, (st, text)
        srv.race_svc.tick()
        st, text, _h = _req(port, f"/console/drivers/dashboard?t={rc}")
        assert st == 200 and [r["driver"] for r in _json.loads(text)["qualifying"]] == ["", "Lea"], text
        assert [r["action"] for r in _audit_of(srv)][-2:] == ["quali_lap", "quali"], _audit_of(srv)
    finally:
        srv.shutdown()


def t_the_desk_status_says_whether_a_tower_sync_exists():
    for solo, want in ((True, False), (False, True)):
        srv, port, _path, _hub = _serve(solo=solo)
        try:
            race = json.loads(_req(port, "/drivers/race")[1])
        finally:
            srv.shutdown()
        assert race["tower_sync"] is want, f"solo={solo}: a solo relay has no feed on air to sync on"


def t_a_fresh_event_drops_every_tower_sync():
    srv, port, _path, _hub = _serve()
    try:
        store = g.m.TowerSync(os.path.join(tempfile.mkdtemp(), "tower-sync.json"))
        store.put(0, "https://twitch.tv/a", 1.2, "director:bob")
        srv.relay.tower_sync = store
        st, text, _h = _req(port, "/drivers/race/new-event", b"{}", {"Content-Type": "application/json"})
        assert st == 200, text
        assert store.get(0, "https://twitch.tv/a") is None, "a new event starts without the old corrections"
    finally:
        srv.shutdown()


def t_both_desks_act_with_their_identity():
    import json as _json
    srv, port, path, hub = _serve()
    hdr = {"Content-Type": "application/json"}
    try:
        invite = driver_invite.create(path)["id"]
        code = _approved(port, path, invite, entry=ENTRIES[0], name="Max")
        _req(port, "/console/drive/ingest", tp.encode_batch([_wire_at(6, -20.0, 0)]),
             {"X-Driver-Code": code})
        conn = hub.connections()[0]["conn"]
        rc, director = g._tok("dave"), g._tok("bob")
        st, text, _h = _req(port, f"/console/race-control/drivers/race/correct?t={rc}", _json.dumps(
            {"entry": ENTRIES[0], "metres": 50, "reason": "cut"}).encode(), hdr)
        assert st == 200 and _json.loads(text)["race"]["last_action"]["who"] == "race_control:dave", text
        st, text, _h = _req(port, f"/console/drivers/race/final-lap?t={director}", b"{}", hdr)
        assert st == 200 and srv.race_svc.standings()["last_action"]["who"] == "director:bob", text
        assert _req(port, f"/console/drivers/race?t={rc}")[0] == 403, "the panel route is director-tier"
        on_air = _json.dumps({"visible": True}).encode()
        st, text, _h = _req(port, f"/console/race-control/drivers/race/settings?t={rc}", on_air, hdr)
        assert st == 403 and not driver_race.read_settings(srv.race_svc._path)["visible"], \
            f"race control never puts the dashboard on air: {st} {text}"
        st, _t, _h = _req(port, f"/console/race-control/drivers/race/settings?t={rc}",
                          _json.dumps({"delay_s": 10}).encode(), hdr)
        assert st == 200, "race control keeps the other race settings"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali?t={rc}",
                            _json.dumps({"entry": ENTRIES[0], "ms": None}).encode(), hdr)
        assert st == 200 and _json.loads(text)["race"]["quali_overrides"] == {ENTRIES[0]: None}, text
        st, text, _h = _req(port, f"/console/race-control/drivers/race/compound?t={rc}",
                            _json.dumps({"entry": ENTRIES[0], "code": "RS"}).encode(), hdr)
        tyre = _json.loads(text)["race"]["compounds"][ENTRIES[0]]
        assert st == 200 and tyre["code"] == "RS" and tyre["who"] == "race_control:dave", text
        st, _t, _h = _req(port, f"/console/race-control/drivers/race/compound?t={rc}",
                          _json.dumps({"entry": "Invented Team", "code": "RS"}).encode(), hdr)
        assert st == 400, "only roster entries carry a compound"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/quali?t={rc}",
                            _json.dumps({"entry": "Invented Team", "ms": 1000}).encode(), hdr)
        assert st == 400 and "unknown entry" in text, "only roster entries get a qualifying time"
        st, _t, _h = _req(port, f"/console/drivers/race/settings?t={director}", on_air, hdr)
        assert st == 200 and driver_race.read_settings(srv.race_svc._path)["visible"], "the director does"
        st, text, _h = _req(port, f"/console/race-control/drivers/readiness?t={rc}")
        rows = _json.loads(text)["rows"]
        assert st == 200 and [r["entry"] for r in rows if r["ready"]] == [ENTRIES[0]], rows
        st, text, _h = _req(port, f"/console/race-control/drivers/invite?t={rc}")
        assert st == 200 and _json.loads(text)["id"] == invite, text
        st, text, _h = _req(port, f"/console/race-control/drivers/reassign?t={rc}",
                            _json.dumps({"conn": conn, "entry": ENTRIES[1]}).encode(), hdr)
        assert st == 200 and hub.connections()[0]["entry"] == ENTRIES[1], text
        st, text, _h = _req(port, f"/console/race-control/drivers/reassign?t={rc}",
                            _json.dumps({"conn": conn, "entry": "Nobody #0"}).encode(), hdr)
        assert st == 400 and "entry" in text, (st, text)
        st, text, _h = _req(port, f"/console/race-control/red-flag?t={rc}",
                            _json.dumps({"on": False}).encode(), hdr)
        body = _json.loads(text)
        assert st == 200 and body["banner"] == "not raised here" and body["note"] == "not raised from this desk", \
            "a cover or banner this desk did not raise is never lowered from it"
        time.sleep(g.m.RED_FLAG_MIN_S + 0.1)
        st, text, _h = _req(port, f"/console/race-control/red-flag?t={rc}", b"{}", hdr)
        body = _json.loads(text)
        assert st == 200 and body["on"] and body["race"]["red_flag"] is not None, text
        assert body["note"] == "cover not changed" and "127.0.0.1" not in text and ":4455" not in text, \
            f"no OBS address reaches the desk: {body['note']}"
        assert _req(port, f"/console/race-control/red-flag?t={rc}", b"{}", hdr)[0] == 429, \
            "one red flag change per person in 2 s"
        assert _req(port, f"/console/race-control/red-flag?t={director}", b"{}", hdr)[0] == 403
        actions = [r["action"] for r in _audit_of(srv)]
        assert actions == ["driver_approve", "correct", "final_lap", "settings", "quali", "compound", "settings",
            "reassign", "red_flag_cover_down", "red_flag"], actions
        carol = g._tok("carol")                                   # producer: every role
        assert _req(port, f"/console/race-control/drivers/data?t={carol}")[0] == 403
        assert _req(port, f"/console/drivers/data?t={carol}")[0] == 404
        assert _req(port, f"/console/drivers/race/reset?t={carol}", b"{}", hdr)[0] == 404, \
            "the race reset stays on the tailnet"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/reset?t={rc}", b"{}", hdr)
        assert (st, _json.loads(text)) == (403, {"error": "forbidden"}), \
            f"Race Control cannot reset the race: {st} {text}"
        assert "reset" not in [r["action"] for r in _audit_of(srv)], "a refused reset changes nothing"
        assert _req(port, f"/console/drivers/race/new-event?t={carol}", b"{}", hdr)[0] == 404, \
            "the new event reset stays on the tailnet"
        assert _req(port, f"/console/race-control/drivers/race/new-event?t={rc}", b"{}", hdr)[0] == 403
        assert "new_event" not in [r["action"] for r in _audit_of(srv)], "a refused new event changes nothing"
        quali = qualifying_result.path_in(os.path.dirname(srv.race_svc._path))
        written = qualifying_result.write(quali, "6e378b", "Q", [{"entry": "A", "best_ms": 90000}])
        assert written
        st, text, _h = _req(port, "/drivers/race/new-event", b"{}", hdr)
        assert st == 200 and _json.loads(text)["ok"], (st, text)
        assert _audit_of(srv)[-1]["action"] == "new_event", "the tailnet starts a new event"
        assert os.path.exists(quali), "a new race event keeps the qualifying result"
        st, text, _h = _req(port, "/drivers/race/new-event", _json.dumps({"qualifying": True}).encode(), hdr)
        assert st == 200 and not os.path.exists(quali), "a new qualifying event clears it on the relay"
        srv.race_svc.tick()
        st, text, _h = _req(port, f"/console/drivers/line?t={rc}")
        assert st == 200 and _json.loads(text)["points"], f"Race Control reads the line its map draws: {st}"
        alice = g._tok("alice")                                   # a commentator
        st, text, _h = _req(port, f"/console/drivers/dashboard?t={alice}")
        dash = _json.loads(text)
        assert st == 200 and dash["v"] == 1 and "conn" not in text, (st, text[:200])
        srv.race_svc.set_settings({"delay_s": 7, "public_delay_s": 40})
        st, text, _h = _req(port, f"/console/drivers/dashboard/live?t={alice}")
        assert st == 200 and _json.loads(text)["delay_s"] == 0, f"the cockpit reads the race live: {st} {text[:120]}"
        assert _json.loads(_req(port, f"/console/drivers/dashboard?t={alice}")[1])["delay_s"] == 7, \
            "the dashboard route keeps the tower's delay"
        assert _req(port, "/console/drivers/dashboard/live")[0] in (401, 403), "the live timing needs a console identity"
        st, text, _h = _req(port, f"/console/drivers/line?t={alice}")
        assert st == 200 and len(_json.loads(text)["points"]) > 100, text[:120]
        assert _req(port, f"/console/drivers/readiness?t={alice}")[0] == 403, "controls stay crew-only"
        st, text, h = _req(port, "/console/driver-desk.js")
        assert st == 200 and "javascript" in h.get("Content-Type", ""), (st, h)
        for path in ("/track-map.js", "/console/track-map.js"):
            st, text, h = _req(port, path)
            assert st == 200 and "TrackMap" in text and "javascript" in h.get("Content-Type", ""), \
                f"the shared map module is public static code at {path}: {st} {h}"
    finally:
        srv.shutdown()


class _CoverObs:
    """OBS with one Standby Cover: reads and switches it."""
    def __init__(self, up):
        self.up = up

    def graphic_scene(self, solo):
        return "Stint"

    def read_obs_state(self, items, _inputs):
        return {"scene": "Stint", "sources": [{"enabled": self.up}]}, None

    def set_scene_item_enabled(self, scene, source, on):
        if source == "Standby Cover":
            self.up = bool(on)
        return True, None


def t_race_control_lowers_only_a_cover_it_raised():
    obs, hdr = _CoverObs(up=True), {"Content-Type": "application/json"}
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, obs, 0.0
    srv, port, _path, _hub = _serve()
    rc = g._tok("dave")
    flag = lambda on: _req(port, f"/console/race-control/red-flag?t={rc}",
                           json.dumps({"on": on}).encode(), hdr)
    try:
        assert flag(True)[0] == 200 and flag(False)[0] == 200
        assert obs.up, "an auto-cover that was already up stays up"
        obs.up = False
        flag(True)
        assert obs.up, "a raise from the desk shows the cover"
        st, _t, _h = _req(port, "/obs/source", json.dumps(
            {"scene": "Stint", "source": "Standby Cover", "on": True}).encode(), hdr)
        assert st == 200
        flag(False)
        assert obs.up, "once the director switched the cover, the desk no longer owns it"
        obs.up = False
        flag(True)
        assert _req(port, "/obs/graphic/show/Standby%20Cover")[0] == 200
        flag(False)
        assert obs.up, "a Companion switch of the cover ends the desk's ownership too"
        obs.up = False
        flag(True)
        flag(False)
        assert not obs.up, "the desk lowers the cover it raised"
        flag(True)
        flag(True)
        flag(False)
        assert not obs.up, "a second raise over the desk's own cover keeps the desk's claim"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_a_cover_someone_raises_over_the_auto_cover_is_no_longer_the_auto_covers_to_lower():
    obs, hdr = _CoverObs(up=True), {"Content-Type": "application/json"}
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, obs, 0.0
    srv, port, _path, _hub = _serve()
    rc = g._tok("dave")
    try:
        presses = [("RED FLAG", lambda: _req(port, f"/console/race-control/red-flag?t={rc}",
                                             json.dumps({"on": True}).encode(), hdr)),
                   ("the director's cover", lambda: _req(port, "/obs/source", json.dumps(
                       {"scene": "Stint", "source": "Standby Cover", "on": True}).encode(), hdr)),
                   ("Companion", lambda: _req(port, "/obs/graphic/show/Standby%20Cover"))]
        for what, press in presses:
            srv.relay._cover_auto_owned = True
            assert press()[0] == 200, what
            assert srv.relay._cover_auto_owned is False, \
                f"{what} over the auto-cover keeps the cover up when the feed comes back"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


class _ItemObs:
    """OBS with scene items: a source maps to its state, None when OBS cannot report it."""
    def __init__(self, items):
        self.items, self.sets = dict(items), []

    def read_obs_state(self, items, _inputs):
        return {"scene": "Stint", "sources": [{"enabled": self.items.get(src)} for _sc, src in items]}, None

    def set_scene_item_enabled(self, _scene, source, on):
        self.items[source] = bool(on)
        self.sets.append((source, bool(on)))
        return True, None


def _toggle_server(obs, **extra):
    """(srv, post) for one relay over `obs`; post(path, **body) returns (status, json)."""
    import json as _json
    srv, port, _path, _hub = _serve(**extra)

    def post(path, **body):
        st, text, _h = _req(port, path, _json.dumps(body).encode(), {"Content-Type": "application/json"})
        return st, _json.loads(text)
    return srv, post


def t_obs_source_toggle_switches_only_from_the_state_the_caller_shows():
    obs = _ItemObs({"Standings": False, "Standby Cover": False})
    orig_obs, g.m._obs_ws = g.m._obs_ws, obs
    srv, post = _toggle_server(obs)
    key = lambda source, **body: post("/obs/source", scene="Stint", source=source, **body)
    try:
        assert key("Standings", toggle=True, **{"from": False}) == \
            (200, {"ok": True, "enabled": True, "changed": True})
        assert key("Standings", toggle=True, **{"from": False}) == \
            (200, {"ok": True, "enabled": True, "changed": False}), \
            "a second panel that still shows the old state changes nothing and learns the real one"
        assert obs.sets == [("Standings", True)], obs.sets
        assert key("Standings", toggle=True, **{"from": True})[1] == {"ok": True, "enabled": False, "changed": True}
        assert key("Standings", toggle=True)[1] == {"ok": True, "enabled": True, "changed": True}, \
            "without from the toggle flips what OBS reports"
        obs.sets.clear()
        st, d = key("Missing", toggle=True, **{"from": False})
        assert st == 503 and d["ok"] is False and "Missing" in d["error"] and obs.sets == [], \
            f"an item OBS cannot report is never switched on a guess: {(st, d)}"
        assert key("Standings", on=False)[1] == {"ok": True, "enabled": False, "changed": True}
        assert key("Standings")[1]["enabled"] is False and obs.sets == [("Standings", False)] * 2, \
            "without toggle the body keeps its meaning: on shows, anything else hides"
    finally:
        g.m._obs_ws = orig_obs
        srv.shutdown()
        srv.server_close()


def t_a_panel_red_flag_never_lowers_a_cover_it_did_not_see():
    obs, hdr = _CoverObs(up=False), {"Content-Type": "application/json"}
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, obs, 0.0
    srv, post = _toggle_server(obs)
    port, rc = srv.server_address[1], g._tok("dave")
    desk = lambda on: _req(port, f"/console/race-control/red-flag?t={rc}", json.dumps({"on": on}).encode(), hdr)
    panel = lambda shown: post("/obs/source", scene="Stint", source="Standby Cover", toggle=True,
                               **{"from": shown})[1]
    try:
        desk(True)
        assert panel(False) == {"ok": True, "enabled": True, "changed": False} and obs.up, \
            "the desk raised the cover a moment ago: a panel that still shows it down does not lower it"
        assert srv.relay.rc_red_flag_raised is True, "and the desk keeps its claim on the cover"
        desk(False)
        assert not obs.up, "so the desk can still lower it"
        assert panel(False)["changed"] is True and obs.up
        assert panel(False) == {"ok": True, "enabled": True, "changed": False} and obs.up, \
            "a second director with the same old state does not undo the first one's red flag"
        srv.relay.rc_red_flag_raised = True
        assert panel(True) == {"ok": True, "enabled": False, "changed": True}
        assert srv.relay.rc_red_flag_raised is False, "a panel that lowered the cover ends the desk's claim"
        srv.relay.rc_red_flag_raised = True
        assert panel(False)["enabled"] is True and srv.relay.rc_red_flag_raised is True, \
            "raising it does not"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()
        srv.server_close()


class _MuteObs:
    """OBS with audio inputs: an input maps to its mute state, None when OBS cannot report it."""
    def __init__(self, inputs):
        self.inputs, self.sets = dict(inputs), []

    def read_obs_state(self, _items, inputs):
        return {"scene": "Stint", "sources": [],
                "audio": [{"input": n, "muted": self.inputs.get(n), "volumeDb": 0.0} for n in inputs]}, None

    def set_input_mute(self, name, muted):
        self.inputs[name] = bool(muted)
        self.sets.append((name, bool(muted)))
        return True, None


def t_obs_audio_toggle_switches_only_from_the_mute_the_caller_shows():
    obs = _MuteObs({"Feed A": False})
    orig_obs, g.m._obs_ws = g.m._obs_ws, obs
    srv, post = _toggle_server(obs)
    noted = []
    srv.relay.note_director_mute = lambda name, muted: noted.append((name, muted))
    key = lambda name, **body: post("/obs/audio", input=name, **body)
    try:
        assert key("Feed A", toggle=True, **{"from": False}) == (200, {"ok": True, "muted": True, "changed": True})
        assert key("Feed A", toggle=True, **{"from": False}) == \
            (200, {"ok": True, "muted": True, "changed": False}), \
            "a second panel that still shows unmuted changes nothing and learns the real state"
        assert key("Feed A", toggle=True, **{"from": True})[1] == {"ok": True, "muted": False, "changed": True}
        assert key("Feed A", toggle=True)[1] == {"ok": True, "muted": True, "changed": True}, \
            "without from the toggle flips what OBS reports"
        assert noted == [("Feed A", True), ("Feed A", False), ("Feed A", True)], \
            f"the relay notes each mute that was switched, and only those: {noted}"
        obs.sets.clear()
        st, d = key("Missing", toggle=True, **{"from": False})
        assert st == 503 and d["ok"] is False and "Missing" in d["error"] and obs.sets == [], \
            f"an input OBS cannot report is never switched on a guess: {(st, d, obs.sets)}"
        assert key("Feed A", mute=True) == (200, {"ok": True}) and obs.sets == [("Feed A", True)], \
            "an explicit mute keeps its contract"
    finally:
        g.m._obs_ws = orig_obs
        srv.shutdown()
        srv.server_close()


class _BannerHud:
    def __init__(self, banner=""):
        self.banner = banner

    def data(self):
        return {"raceControl": self.banner}

    def roster_names(self):
        return []

    def roster_details(self):
        return {}


def t_red_flag_toggle_without_a_readable_cover_takes_the_relays_own_state():
    hud = _BannerHud()
    orig_obs, g.m._obs_ws = g.m._obs_ws, _ItemObs({"Standings": None})
    srv, post = _toggle_server(g.m._obs_ws, hud_source=hud)
    toggle = lambda source, **body: post("/obs/source", scene="Stint", source=source, toggle=True, **body)

    def forget(banner="", claim=False):
        hud.banner, srv.relay.rc_red_flag_raised, srv.relay.cover_last = banner, claim, None
    try:
        for obs in (g.m._obs_ws, None):                  # OBS cannot report the item, then no OBS at all
            g.m._obs_ws = obs
            forget()
            st, d = toggle("Standby Cover", **{"from": False})
            assert st == 503 and d["ok"] is False and d["error"] and (d["red_flag"], d["changed"]) == (True, True), \
                f"no red flag on record: the press raises one, and says the cover was not switched: {d}"
            st, d = toggle("Standby Cover")
            assert st == 503 and (d["red_flag"], d["changed"]) == (False, True), \
                f"the next press without OBS lowers the red flag the last one raised: {d}"
            forget(banner=g.m.RED_FLAG_BANNER)
            d = toggle("Standby Cover", **{"from": False})[1]
            assert (d["red_flag"], d["changed"]) == (True, False), \
                f"a second panel that still shows it down does not end the red flag on record: {d}"
            assert toggle("Standby Cover", **{"from": True})[1]["red_flag"] is False, "the panel that shows it ends it"
            forget(banner=g.m.RED_FLAG_BANNER)
            assert toggle("Standby Cover")[1]["red_flag"] is False, "without a known cover state the banner decides"
            forget(banner="Driver Swaps", claim=True)
            assert toggle("Standby Cover")[1]["red_flag"] is False, "or a cover the desk raised"
            st, d = toggle("Standings", **{"from": False})
            assert st == 503 and "red_flag" not in d, f"a graphic key gets no direction to act on: {d}"
            if obs is not None:
                assert obs.sets == [], "nothing was switched in OBS"
    finally:
        g.m._obs_ws = orig_obs
        srv.shutdown()
        srv.server_close()


class _StuckObs(_ItemObs):
    """OBS that reports its items but refuses to switch them."""
    def set_scene_item_enabled(self, _scene, source, on):
        self.sets.append((source, bool(on)))
        return False, "switch refused"


def t_red_flag_counts_when_obs_reads_the_cover_but_cannot_switch_it():
    obs = _StuckObs({"Standby Cover": False, "Standings": False})
    orig_obs, g.m._obs_ws = g.m._obs_ws, obs
    srv, post = _toggle_server(obs)
    try:
        st, d = post("/obs/source", scene="Stint", source="Standby Cover", toggle=True, **{"from": False})
        assert st == 503 and d == {"ok": False, "error": "switch refused", "red_flag": True, "changed": True}, \
            f"the press still raises the red flag and names the failed switch: {(st, d)}"
        assert srv.relay.cover_last is False, "the relay keeps the state it read, not the one it failed to set"
        st, d = post("/obs/source", scene="Stint", source="Standings", toggle=True, **{"from": False})
        assert st == 503 and "red_flag" not in d, f"a graphic key just fails: {d}"
    finally:
        g.m._obs_ws = orig_obs
        srv.shutdown()
        srv.server_close()


def t_red_flag_fallback_prefers_the_last_cover_state_the_relay_saw():
    hud, obs = _BannerHud(), _ItemObs({"Standby Cover": False})
    orig_obs, g.m._obs_ws = g.m._obs_ws, obs
    srv, post = _toggle_server(obs, hud_source=hud)
    press = lambda shown: post("/obs/source", scene="Stint", source="Standby Cover", toggle=True,
                               **{"from": shown})[1]

    def lost(cover_in_obs=None):
        """OBS drops out; with a state, the relay read it through /obs/state just before."""
        g.m._obs_ws = obs
        if cover_in_obs is not None:
            obs.items["Standby Cover"] = cover_in_obs
            post("/obs/state", sources=[{"scene": "Stint", "source": "Standby Cover"}], inputs=[])
        g.m._obs_ws = None
    try:
        assert press(False)["enabled"] is True
        lost()
        hud.banner = ""                                   # the banner write never arrived
        d = press(True)
        assert (d["red_flag"], d["changed"]) == (False, True), \
            f"the cover the relay itself raised counts, whatever the banner says: {d}"
        lost(cover_in_obs=True)                           # raised in OBS by hand meanwhile
        d = press(False)
        assert (d["red_flag"], d["changed"]) == (True, False), \
            f"a cover read as up through /obs/state is not raised again: {d}"
        lost(cover_in_obs=False)
        hud.banner = g.m.RED_FLAG_BANNER                  # an old banner over a lowered cover
        d = press(False)
        assert (d["red_flag"], d["changed"]) == (True, True), \
            f"the cover state read through /obs/state wins over the banner: {d}"
    finally:
        g.m._obs_ws = orig_obs
        srv.shutdown()
        srv.server_close()


class _Setup:
    """The Setup tab control: `banner` is the Sheet, the HUD shows its last poll."""
    def __init__(self):
        self.banner = self.polled = ""
        self.hud = self

    def data(self):
        return {"raceControl": self.polled}

    def refresh(self, timeout=10):
        self.polled = self.banner
        return True

    def set_field(self, key, value):
        if value not in ("", g.m.RED_FLAG_BANNER, "Driver Swaps"):
            return {"error": "not in the Configuration vocabulary"}
        if key == "racecontrol":
            self.banner = self.polled = value
        return {"ok": True, "field": key, "value": value}


def t_race_control_clears_the_banner_its_red_flag_set_whoever_owns_the_cover():
    hdr = {"Content-Type": "application/json"}
    setup = _Setup()
    orig_obs, orig_min, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, 0.0
    srv, port, _path, _hub = _serve(setup_ctl=setup)
    rc = g._tok("dave")
    flag = lambda on: json.loads(_req(port, f"/console/race-control/red-flag?t={rc}",
                                      json.dumps({"on": on}).encode(), hdr)[1])
    try:
        for obs in (None, _CoverObs(up=True)):
            g.m._obs_ws = obs
            assert flag(True)["banner"] == "ok" and setup.banner == g.m.RED_FLAG_BANNER
            assert flag(False)["banner"] == "ok" and setup.banner == "", \
                f"Restart released clears the banner this desk set, cover {'up' if obs else 'unreachable'}"
            assert obs is None or obs.up, "a cover the desk did not raise stays up"
        flag(True)
        assert _req(port, "/setup/set/racecontrol/Driver%20Swaps")[0] == 200
        flag(False)
        assert setup.banner == "Driver Swaps", "a banner the director set afterwards stays"
        flag(True)
        setup.banner = "Driver Swaps"                    # typed into the Setup tab, not polled yet
        flag(False)
        assert setup.banner == "Driver Swaps", "a banner changed in the Sheet stays, even before the next poll"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_restart_released_brings_back_the_banner_the_red_flag_replaced():
    hdr = {"Content-Type": "application/json"}
    setup = _Setup()
    setup.banner = setup.polled = "Driver Swaps"
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, None, 0.0
    srv, port, _path, _hub = _serve(setup_ctl=setup)
    rc = g._tok("dave")
    flag = lambda on: json.loads(_req(port, f"/console/race-control/red-flag?t={rc}",
                                      json.dumps({"on": on}).encode(), hdr)[1])
    try:
        assert flag(True)["banner"] == "ok" and setup.banner == g.m.RED_FLAG_BANNER
        assert flag(True)["banner"] == "ok", "a second raise keeps the banner to bring back"
        assert flag(False)["banner"] == "ok" and setup.banner == "Driver Swaps", \
            ("Restart released shows the director's banner again", setup.banner)
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_a_rate_limited_lower_never_reads_the_sheet():
    hdr = {"Content-Type": "application/json"}
    setup, reads = _Setup(), []
    setup.refresh = lambda timeout=10: reads.append(timeout)
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, None, 60.0
    srv, port, _path, _hub = _serve(setup_ctl=setup)
    rc = g._tok("dave")
    flag = lambda on: _req(port, f"/console/race-control/red-flag?t={rc}", json.dumps({"on": on}).encode(), hdr)[0]
    try:
        assert flag(True) == 200
        assert [flag(False) for _ in range(3)] == [429] * 3
        assert reads == [], ("a refused lower costs no outbound Sheet fetch", reads)
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_a_refused_banner_write_keeps_the_desk_claim():
    hdr = {"Content-Type": "application/json"}
    setup = _Setup()
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, None, 0.0
    srv, port, _path, _hub = _serve(setup_ctl=setup)
    rc = g._tok("dave")
    flag = lambda on: _req(port, f"/console/race-control/red-flag?t={rc}", json.dumps({"on": on}).encode(), hdr)
    try:
        flag(True)
        assert _req(port, "/setup/set/racecontrol")[0] == 404
        assert "error" in json.loads(_req(port, "/setup/set/racecontrol/Not%20Listed")[1])
        flag(False)
        assert setup.banner == "", "a write that changed nothing leaves Restart released its banner to clear"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_a_failing_dashboard_tick_warns_once_per_distinct_error():
    import logging

    class _Relay:
        _warn_tick_error = g.m.Relay._warn_tick_error
        _tick_ok = g.m.Relay._tick_ok

    class _Svc:
        results = [ValueError("a")] * 4 + [None] + [ValueError("a")] * 3 + [KeyError("b")]

        def tick(self):
            r = self.results.pop(0)
            if r is not None:
                raise r

    class _Stop:
        n = len(_Svc.results)

        def wait(self, _s):
            self.n -= 1
            return self.n < 0
    warnings = []
    handler = logging.Handler()
    handler.emit = lambda rec: warnings.append(rec.getMessage()) if rec.levelno >= logging.WARNING else None
    g.m.LOG.addHandler(handler)
    try:
        g.m.dashboard_ticks(_Relay(), _Svc(), _Stop(), 0)
    finally:
        g.m.LOG.removeHandler(handler)
    assert len(warnings) == 3, f"one warning per distinct error and again after recovery: {warnings}"


def t_timing_data_is_gzipped_revalidated_and_paced():
    srv, port, _lp, link, _hub = _timing_server()
    path = f"/console/timing/data?l={link}"
    try:
        st, body, h = _req_raw(port, path, {"Accept-Encoding": "gzip"})
        assert st == 200 and h.get("Content-Encoding") == "gzip", (st, h)
        assert json.loads(gzip.decompress(body))["v"] == 1
        etag = h.get("ETag")
        assert etag and float(h["X-Poll-After"]) >= 2.0, h
        st, body, h = _req_raw(port, path, {"Accept-Encoding": "gzip", "If-None-Match": etag})
        assert st == 304 and body == b"" and float(h["X-Poll-After"]) >= 2.0, (st, h)
        st, body, h = _req_raw(port, path)
        assert st == 200 and "Content-Encoding" not in h and json.loads(body)["v"] == 1, h
        assert h.get("ETag") not in (None, etag), "a plain body has its own strong ETag"
    finally:
        srv.shutdown()


def t_no_viewer_is_turned_away_by_load():
    srv, port, _lp, link, _hub = _timing_server()
    try:
        codes = {_req_raw(port, f"/console/timing/data?l={link}")[0] for _ in range(60)}
        assert codes <= {200, 304}, f"load stretches the interval, it never rejects: {codes}"
    finally:
        srv.shutdown()


def t_ended_link_beats_a_held_etag():
    srv, port, link_path, link, _hub = _timing_server()
    path = f"/console/timing/data?l={link}"
    try:
        etag = _req_raw(port, path)[2]["ETag"]
        timing_link.clear(link_path)
        assert _req_raw(port, path, {"If-None-Match": etag})[0] == 403, "event stop ends the link"
    finally:
        srv.shutdown()


def t_timing_page_is_gzipped_and_revalidated():
    srv, port, _lp, link, _hub = _timing_server()
    path = f"/console/timing?l={link}"
    try:
        st, body, h = _req_raw(port, path, {"Accept-Encoding": "gzip"})
        assert st == 200 and h.get("Content-Encoding") == "gzip", (st, h)
        assert "Live timing" in gzip.decompress(body).decode("utf-8")
        st, body, h = _req_raw(port, path, {"If-None-Match": h["ETag"]})
        assert st == 304 and body == b"", st
    finally:
        srv.shutdown()



def t_timing_revalidation_handles_lists_weak_tags_and_encodings():
    srv, port, _lp, link, _hub = _timing_server()
    path = f"/console/timing/data?l={link}"
    try:
        _s, _b, hg = _req_raw(port, path, {"Accept-Encoding": "gzip"})
        _s, _b, hp = _req_raw(port, path)
        assert hg["ETag"] != hp["ETag"], "gzip and plain bodies need their own strong ETags"
        for inm in (hg["ETag"], hp["ETag"], f'"other", {hg["ETag"]}', "W/" + hp["ETag"], "*"):
            st, _b, h = _req_raw(port, path, {"If-None-Match": inm})
            assert st == 304 and h.get("Vary") == "Accept-Encoding", (inm, st, h)
        st, _b, h = _req_raw(port, path, {"Accept-Encoding": "gzip;q=0"})
        assert st == 200 and "Content-Encoding" not in h, "q=0 refuses gzip"
        assert float(h["X-Data-Age"]) >= 0, h
    finally:
        srv.shutdown()


def t_a_failing_timing_build_answers_503_with_a_pace():
    srv, port, _lp, link, _hub = _timing_server()
    srv.race_svc.dashboard = lambda audience="tower": 1 / 0
    try:
        st, _b, h = _req_raw(port, f"/console/timing/data?l={link}")
        assert st == 503 and float(h["X-Poll-After"]) >= 2.0, (st, h)
    finally:
        srv.shutdown()


def t_the_timing_page_is_built_once_under_concurrent_first_requests():
    import threading
    srv, port, _lp, link, _hub = _timing_server()
    real, calls = g.m.timing_feed.encode, []

    def slow(raw):
        calls.append(1)
        time.sleep(0.2)
        return real(raw)
    g.m.timing_feed.encode = slow
    try:
        threads = [threading.Thread(target=_req_raw, args=(port, f"/console/timing?l={link}")) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(calls) == 1, f"concurrent first viewers build the page once: {len(calls)}"
    finally:
        g.m.timing_feed.encode = real
        srv.shutdown()

class _SpyBudget:
    """Wraps the real Budget and keeps every served() call and the live instance."""
    made = []

    real_class = g.m.timing_feed.Budget

    def __init__(self, kbps):
        self.real, self.calls = _SpyBudget.real_class(kbps), []
        _SpyBudget.made.append(self)

    def served(self, nbytes, interval_s):
        self.calls.append(nbytes)
        self.real.served(nbytes, interval_s)

    def interval(self):
        return self.real.interval()


def _wait_for(cond, timeout=2.0):
    import time as _time
    end = _time.monotonic() + timeout
    while not cond() and _time.monotonic() < end:
        _time.sleep(0.01)


def _with_spy(**patch):
    saved = {k: getattr(g.m, k) for k in patch}
    budget, _SpyBudget.made[:] = g.m.timing_feed.Budget, []
    g.m.timing_feed.Budget = _SpyBudget
    for k, v in patch.items():
        setattr(g.m, k, v)
    try:
        srv, port, link_path, link, hub = _timing_server()
    finally:
        g.m.timing_feed.Budget = budget
        for k, v in saved.items():
            setattr(g.m, k, v)
    return srv, port, link, _SpyBudget.made[-1]


def t_the_budget_counts_headers_and_rejected_requests():
    srv, port, link, spy = _with_spy(TIMING_ABUSE_RPS=1)
    path = f"/console/timing/data?l={link}"
    try:
        st, body, h = _req_raw(port, path, {"Accept-Encoding": "gzip"})
        _wait_for(lambda: spy.calls)      # the server counts after the body is written
        assert spy.calls[0] == len(body) + g.m.timing_feed.HEADER_BYTES, (spy.calls, len(body))
        statuses = [_req_raw(port, path) for _ in range(12)]
        rejected = [x for x in statuses if x[0] == 429]
        assert rejected and all(float(x[2]["X-Poll-After"]) >= 5 for x in rejected), \
            "a rejected viewer is told when to come back"
        _wait_for(lambda: len(spy.calls) >= 13)
        assert len(spy.calls) == 13, f"rejected requests count as demand: {len(spy.calls)}"
    finally:
        srv.shutdown()



def t_retry_after_never_comes_before_the_pace():
    srv, port, link, spy = _with_spy(TIMING_ABUSE_RPS=1)
    spy.interval = lambda: 5.5
    try:
        rejected = [x for x in (_req_raw(port, f"/console/timing/data?l={link}") for _ in range(12)) if x[0] == 429]
        assert rejected and all(int(x[2]["Retry-After"]) >= 5.5 for x in rejected), \
            [x[2].get("Retry-After") for x in rejected]
    finally:
        srv.shutdown()

def t_internal_dashboard_routes_ignore_the_timing_budget():
    srv, port, link, spy = _with_spy(TIMING_BUDGET_KBPS=50)
    try:
        for _ in range(3000):
            spy.real.served(5000, 2.0)
        h = _req_raw(port, f"/console/timing/data?l={link}")[2]
        assert float(h["X-Poll-After"]) > 2.0, f"the budget must be exhausted for this test: {h}"
        for _ in range(2):
            srv.race_svc.tick()
            want = json.loads(json.dumps(srv.race_svc.dashboard() or {"v": 1, "entries": []}))
            st, body, h = _req_raw(port, "/drivers/dashboard")
            assert st == 200 and json.loads(body) == want, "the overlay gets the newest snapshot at once"
            for route in ("/drivers/dashboard", "/drivers/race", "/drivers/data"):
                st, _b, h = _req_raw(port, route)
                assert st == 200 and "X-Poll-After" not in h and "ETag" not in h, (route, st, h)
    finally:
        srv.shutdown()

class _FakePublisher:
    def __init__(self, connected=True):
        self.connected, self.reloads, self.fns = connected, 0, None
        self.quota_low = False

    def make(self, **fns):
        self.fns = fns
        return self

    def status(self):
        return {"configured": True, "connected": self.connected, "viewers": 4,
                "quota_low": self.quota_low}

    def host_url(self):
        return "https://racecast-timing-demo.example.workers.dev"

    def reload(self):
        self.reloads += 1


def t_the_timing_publisher_waits_for_the_control_port():
    import inspect
    runs = []

    class _Pub:
        def __init__(self, *_a, **_k):
            pass

        def run(self, stop):
            runs.append(stop)
    real, g.m.timing_publish.Publisher = g.m.timing_publish.Publisher, _Pub
    try:
        go, stop = threading.Event(), threading.Event()
        g.m._start_timing_publisher(go=go, stop=stop, link_fn=lambda: None)
        time.sleep(0.2)
        assert runs == [], "a relay that may still lose the port bind never opens the host socket"
        go.set()
        deadline = time.monotonic() + 5
        while not runs and time.monotonic() < deadline:
            time.sleep(0.01)
        assert runs == [stop], "the publisher runs once the port is bound"
    finally:
        g.m.timing_publish.Publisher = real
    src = inspect.getsource(g.m.main)
    assert src.index("Could not bind the control server") < src.index("timing_go.set()"), \
        "main releases the publisher only after the bind succeeded"


def t_a_relay_stopping_before_the_bind_ends_the_waiting_publisher():
    before = set(threading.enumerate())
    g.m._start_timing_publisher(go=threading.Event(), stop=(stop := threading.Event()), link_fn=lambda: None,
                                body_fn=lambda: (b"{}", 0.0), served_fn=lambda: "funnel", fallback_fn=lambda: None)
    waiting = [t for t in set(threading.enumerate()) - before if t.name == "timing-host"]
    assert len(waiting) == 1, waiting
    stop.set()
    waiting[0].join(3)
    assert not waiting[0].is_alive(), "a stop before the control port bind ends the waiting thread"


def t_a_relay_shutdown_gives_the_publisher_a_bounded_close():
    import inspect

    class _Pub:
        def __init__(self, closes):
            self.woke, self.closed = threading.Event(), []
            self.thread = threading.Thread(target=lambda: self.woke.wait(5 if closes else 30)
                                           and closes and self.closed.append(True), daemon=True)
            self.thread.start()

        def wake(self):
            if self.thread.name != "stuck":
                self.woke.set()
    quick = _Pub(closes=True)
    g.m._stop_timing_publisher(quick, timeout=1.0)
    assert quick.closed == [True], "the shutdown wakes the publisher and waits for its close"
    stuck = _Pub(closes=False)
    stuck.thread.name = "stuck"
    started = time.monotonic()
    g.m._stop_timing_publisher(stuck, timeout=0.3)
    assert time.monotonic() - started < 1.5, "a publisher stuck in a connect never holds the exit"
    src = inspect.getsource(g.m.main)
    assert src.index("_stop_timing_publisher(") < src.index("os._exit(0)"), \
        "the shutdown lets the publisher close before the hard exit"


FUNNEL_HOST = "relay.example.ts.net"


def t_the_invite_offers_the_funnel_base_when_funnel_serves_the_console():
    for host, base in ((FUNNEL_HOST, f"https://{FUNNEL_HOST}"), (None, None)):
        srv, port, path, _hub = _serve(funnel_host=lambda h=host: h)
        try:
            invite = driver_invite.create(path)["id"]
            d = json.loads(_req(port, "/drivers/invite")[1])
            assert d["id"] == invite and d["base"] == base, \
                f"drivers need the public Funnel address, not the desk's tailnet origin: {d}"
        finally:
            srv.shutdown()


def t_timing_link_route_reports_host():
    pub = _FakePublisher()
    srv, port, _lp, link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST)
    try:
        d = json.loads(_req(port, "/drivers/timing-link")[1])
        assert d["served"] == "hosted" and d["host"]["viewers"] == 4, d
        assert d["hosted_url"] == f"https://racecast-timing-demo.example.workers.dev/t/{link}", d
        body, age = pub.fns["body_fn"]()
        assert json.loads(body)["v"] == 1 and isinstance(age, float)
        assert pub.fns["link_fn"]() == link and pub.fns["served_fn"]() == "hosted"
        assert pub.fns["fallback_fn"]() == f"https://{FUNNEL_HOST}/console/timing?l={link}"
        assert d["funnel_url"] == pub.fns["fallback_fn"](), d
    finally:
        srv.shutdown()


def t_the_funnel_and_the_host_carry_the_shown_qualifying_result():
    assets, brands = _brand_dirs()
    page = {"title": "Qualifying result", "kind": "result", "class": "", "rows": [
        {"pos": 1, "entry": "Team A #1", "number": "1", "team": "Team A", "color": "", "text_color": "",
         "brand": "bmw", "brand_name": "BMW", "best_ms": 90000, "gap_ms": 0},
        {"pos": 2, "entry": "Team B #2", "number": "2", "team": "Team B", "color": "", "text_color": "",
         "brand": "ghost", "brand_name": "Ghost", "best_ms": 90500, "gap_ms": 500}]}
    for shown in (False, True):
        pub = _FakePublisher()
        srv, port, _lp, link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST,
                                                    assets_dir=assets, brands_dir=brands)
        srv.race_svc.dashboard = lambda audience="tower", shown=shown: {
            "v": 1, "mode": "qualifying", "qualifying": [], "result_shown": shown, "result_pages": [page]}
        try:
            funnel = json.loads(_req(port, f"/console/timing/data?l={link}")[1])
            hosted = json.loads(pub.fns["body_fn"]()[0])
            for body in (funnel, hosted):
                if not shown:
                    assert "result_pages" not in body, f"the result stays off the public page until shown: {body}"
                    continue
                rows = body["result_pages"][0]["rows"]
                assert [r["brand"] for r in rows] == ["bmw", ""], f"only logos that load: {rows}"
                assert "class" not in body["result_pages"][0], body["result_pages"][0]
        finally:
            srv.shutdown()


def t_the_crew_dashboards_leave_the_result_pages_to_the_switch():
    srv, port, _path, _hub = _serve()
    snap = {"v": 1, "mode": "qualifying", "qualifying": [], "result_shown": False,
            "result_pages": [{"title": "Qualifying result", "kind": "result", "class": "", "rows": []}]}
    srv.race_svc.dashboard = lambda audience="tower": dict(snap)
    try:
        for path in ("/drivers/dashboard", "/drivers/dashboard/live"):
            body = json.loads(_req(port, path)[1])
            assert body["mode"] == "qualifying" and "result_pages" not in body, \
                f"the result pages reach the table and the public page only through the Director's switch: {body}"
    finally:
        srv.shutdown()


def t_the_publisher_gets_the_same_logos_as_the_funnel_page():
    pub = _FakePublisher()
    assets, brands = _brand_dirs()
    srv, _port, _lp, _link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST,
                                                  assets_dir=assets, brands_dir=brands)
    try:
        assert pub.fns["brands_fn"]() == {"bmw": BMW_PNG}, "the hosted page shows what Funnel shows"
    finally:
        srv.shutdown()


def t_timing_link_route_without_host():
    srv, port, _lp, _link, _hub = _timing_server()
    try:
        d = json.loads(_req(port, "/drivers/timing-link")[1])
        assert d["served"] == "funnel" and d["hosted_url"] is None and d["host"] is None, d
    finally:
        srv.shutdown()


def t_funnel_data_moved_to_when_hosted():
    pub = _FakePublisher()
    srv, port, _lp, link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST)
    try:
        data = json.loads(_req(port, f"/console/timing/data?l={link}")[1])
        assert data.get("moved_to") == f"https://racecast-timing-demo.example.workers.dev/t/{link}", data
    finally:
        srv.shutdown()


def t_funnel_data_stays_when_funnel_served_or_host_down():
    for served, connected in (("funnel", True), (None, False)):
        pub = _FakePublisher(connected=connected)
        srv, port, lp, link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST)
        try:
            if served:
                timing_link.set_served(lp, served)
            data = json.loads(_req(port, f"/console/timing/data?l={link}")[1])
            assert "moved_to" not in data, (served, connected, data)
        finally:
            srv.shutdown()


def t_funnel_data_stays_when_the_host_quota_is_nearly_used():
    pub = _FakePublisher()
    pub.quota_low = True
    srv, port, _lp, link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST)
    try:
        data = json.loads(_req(port, f"/console/timing/data?l={link}")[1])
        assert "moved_to" not in data, "Cloudflare stops serving soon: Funnel viewers must stay"
    finally:
        srv.shutdown()


def t_no_funnel_no_fallback_and_no_funnel_url():
    pub = _FakePublisher()
    srv, port, _lp, _link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=lambda: None)
    try:
        d = json.loads(_req(port, "/drivers/timing-link")[1])
        assert d["funnel_url"] is None, d
        assert pub.fns["fallback_fn"]() is None, "hosted viewers are never sent to a Funnel that is off"
    finally:
        srv.shutdown()


def t_funnel_watch_reports_the_host_only_while_funnel_serves():
    import time as _time
    ts = g.m.tailscale
    saved = (ts.detect_magicdns_name, ts.funnel_on)
    calls = []
    try:
        ts.detect_magicdns_name = lambda *a, **k: calls.append(1) or FUNNEL_HOST
        for on, want in ((True, FUNNEL_HOST), (False, None)):
            ts.funnel_on = lambda *a, on=on, **k: on
            get = g.m._funnel_watch()
            first = get()
            _wait_for(lambda get=get, on=on: get() is not None or not on)
            _time.sleep(0.05)
            assert first is None and get() == want, (on, first, get())
        n = len(calls)
        for _ in range(20):
            get()
        assert len(calls) == n, "the cache answers; no tailscale call per request"
    finally:
        ts.detect_magicdns_name, ts.funnel_on = saved


def t_funnel_watch_learns_the_magicdns_name_without_funnel():
    ts = g.m.tailscale
    saved = (ts.detect_magicdns_name, ts.funnel_on)
    try:
        ts.detect_magicdns_name = lambda *a, **k: FUNNEL_HOST
        ts.funnel_on = lambda *a, **k: False
        get = g.m._funnel_watch()
        assert get.magicdns() is None, "the first call answers from the empty cache"
        _wait_for(lambda: get.magicdns() is not None)
        assert get.magicdns() == FUNNEL_HOST and get() is None, (get.magicdns(), get())
    finally:
        ts.detect_magicdns_name, ts.funnel_on = saved


def t_a_polling_funnel_watch_learns_a_late_name_without_requests():
    ts = g.m.tailscale
    saved = (ts.detect_magicdns_name, ts.funnel_on)
    calls, stop = [], threading.Event()
    try:
        ts.detect_magicdns_name = lambda *a, **k: calls.append(1) or (FUNNEL_HOST if len(calls) > 2 else None)
        ts.funnel_on = lambda *a, **k: False
        get = g.m._funnel_watch(max_age_s=0.05, poll=stop)
        _wait_for(lambda: len(calls) > 3)
        assert get.magicdns() == FUNNEL_HOST, \
            ("the watch refreshes by itself, so the first request after Tailscale comes up finds the name", calls)
    finally:
        stop.set()
        time.sleep(0.2)                       # let the poll thread see the stop before the restore
        ts.detect_magicdns_name, ts.funnel_on = saved


def t_a_magicdns_name_learned_after_start_is_a_browser_host():
    known = {"name": None}

    def funnel_host():
        return None
    funnel_host.magicdns = lambda: known["name"]
    srv, port, path, _hub = _serve(funnel_host=funnel_host)
    try:
        issued = _approved(port, path, driver_invite.create(path)["id"], entry="Team A #1", name="Max")
        code, text, _h = _req(port, "/console/drive/ingest", tp.encode_batch([_wire(1)]),
                              {"X-Driver-Code": issued, "Host": FUNNEL_HOST})
        assert code == 200, ("a sender authenticates by header, so the Host check never blocks it", code, text)
        assert _req(port, "/drivers/data", headers={"Host": FUNNEL_HOST})[0] == 403, \
            "an unknown name stays refused"
        known["name"] = FUNNEL_HOST           # Tailscale came up after the relay started
        code, text, _h = _req(port, "/drivers/data", headers={"Host": FUNNEL_HOST})
        assert code == 200, ("the late MagicDNS name must be accepted without a restart", code, text)
    finally:
        srv.shutdown()


def t_timing_host_reload_is_tailnet_only():
    pub = _FakePublisher()
    srv, port, _lp, _link, _hub = _timing_server(timing_publisher=pub.make, funnel_host=FUNNEL_HOST)
    try:
        assert _req(port, "/drivers/timing-host/reload", b"{}", {"Content-Type": "application/json"})[0] == 200
        assert pub.reloads == 1
        st = _req(port, f"/console/drivers/timing-host/reload?t={g._tok('dave')}", b"{}",
                  {"Content-Type": "application/json"})[0]
        assert st in (403, 404) and pub.reloads == 1, st
    finally:
        srv.shutdown()


def t_internal_dashboard_routes_ignore_a_dead_host():
    import threading
    import time as _time
    import timing_host
    import timing_publish

    def hang(*_a, **_k):
        _time.sleep(3)
        raise OSError("host unreachable")

    stop = threading.Event()

    def make(**fns):
        pub = timing_publish.Publisher(lambda: timing_host.Settings("https://h.example.workers.dev", "k"),
                                       connect=hang, **fns)
        threading.Thread(target=pub.run, args=(stop,), daemon=True).start()
        return pub
    srv, port, _lp, link, _hub = _timing_server(timing_publisher=make, funnel_host=FUNNEL_HOST)
    try:
        _time.sleep(0.2)
        for _ in range(3):
            srv.race_svc.tick()
            t0 = _time.monotonic()
            st, _b, _h = _req_raw(port, "/drivers/dashboard")
            assert st == 200 and _time.monotonic() - t0 < 1.0, "a hanging host never delays the overlay"
            assert _req_raw(port, f"/console/timing/data?l={link}")[0] == 200
    finally:
        stop.set()
        srv.shutdown()


def t_recording_routes_serve_both_desks_and_refuse_a_commentator():
    import csv as _csv, io as _io, json as _json
    hdr = {"Content-Type": "application/json"}
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        for token, prefix in ((g._tok("bob"), "/console/drivers"),
                              (g._tok("dave"), "/console/race-control/drivers")):
            def url(tail, token=token, prefix=prefix):
                return f"{prefix}/race/recording{tail}" + ("&" if "?" in tail else "?") + f"t={token}"
            st, text, _h = _req(port, url(""))
            assert st == 200 and "running" in _json.loads(text), (st, text)
            st, text, _h = _req(port, url(""), _json.dumps({"action": "start"}).encode(), hdr)
            assert st == 200 and _json.loads(text)["recording"]["running"], text
            st, text, _h = _req(port, url(""), _json.dumps({"action": "stop"}).encode(), hdr)
            assert st == 200 and not _json.loads(text)["recording"]["running"], text
            assert _req(port, url(""), _json.dumps({"action": "bogus"}).encode(), hdr)[0] == 400
            at = f"{prefix}/race/recording/at?t={token}"
            assert _req(port, f"{at}&time=100")[0] == 404, "an empty recording has no sample"
            assert _req(port, f"{at}&time=nan")[0] == 400
            assert _req(port, f"{at}&time=inf")[0] == 400
            assert _req(port, at)[0] == 400
            st, text, h = _req(port, url("/csv"))
            assert st == 200 and h["Content-Type"].startswith("text/csv"), (st, h)
            assert "race-recording.csv" in h["Content-Disposition"], h
            assert next(_csv.reader(_io.StringIO(text)))[0] == "time_utc", text
            ev = _json.dumps({"id": 999, "decision": "confirm"}).encode()
            assert _req(port, url("/event"), ev, hdr)[0] == 404, "unknown event id"
            bad = _json.dumps({"id": "x", "decision": "confirm"}).encode()
            assert _req(port, url("/event"), bad, hdr)[0] == 400
        for prefix in ("/console/drivers", "/console/race-control/drivers"):
            alice = g._tok("alice")
            for tail, data in (("", None), ("/at?time=1", None), ("/csv", None),
                               ("", b'{"action":"start"}'), ("/event", b'{"id":1,"decision":"confirm"}')):
                head = {"Cookie": f"rc_console={alice}", **(hdr if data else {})}
                assert _req(port, f"{prefix}/race/recording{tail}", data, head)[0] == 403, (prefix, tail)
    finally:
        srv.shutdown()


def t_recording_flush_is_tailnet_only():
    import json as _json
    hdr = {"Content-Type": "application/json"}
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        body = _json.dumps({"action": "flush"}).encode()
        st, text, _h = _req(port, "/drivers/race/recording", body, hdr)
        assert st == 200 and _json.loads(text)["ok"], (st, text)
        for url in (f"/console/drivers/race/recording?t={g._tok('bob')}",
                    f"/console/race-control/drivers/race/recording?t={g._tok('dave')}"):
            assert _req(port, url, body, hdr)[0] == 403, f"a desk never writes held laps early: {url}"
    finally:
        srv.shutdown()


def t_recording_flush_answers_the_real_result():
    import json as _json
    hdr = {"Content-Type": "application/json"}
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        srv.race_svc.recording_flush = lambda: {"ok": False, "error": "the recording did not finish writing in time"}
        st, text, _h = _req(port, "/drivers/race/recording", _json.dumps({"action": "flush"}).encode(), hdr)
        assert st == 200 and _json.loads(text) == {"ok": False, "error": "the recording did not finish writing in time"}, (st, text)
    finally:
        srv.shutdown()


def t_recording_routes_answer_503_without_a_recording_dir():
    srv, port, _p, _hub = _serve()
    try:
        director = g._tok("bob")
        assert _req(port, f"/console/drivers/race/recording?t={director}")[0] == 503
        assert _req(port, f"/console/drivers/race/recording/csv?t={director}")[0] == 503
        assert _req(port, f"/console/drivers/race/recording/at?t={director}&time=1")[0] == 503
        st, _t, _h = _req(port, f"/console/drivers/race/recording?t={director}", b'{"action":"start"}',
                          {"Content-Type": "application/json"})
        assert st == 503
    finally:
        srv.shutdown()


def t_recording_at_authenticates_with_t_and_reads_time():
    import json as _json
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        director = g._tok("bob")
        _req(port, f"/console/drivers/race/recording?t={director}", b'{"action":"start"}',
             {"Content-Type": "application/json"})
        srv.race_svc.tick()
        assert srv.race_svc._recorder()._writer.flush(60.0), "the sample reaches the store"
        now = time.time()
        st, text, _h = _req(port, f"/console/drivers/race/recording/at?t={director}&time={now}")
        assert st == 200 and "rows" in _json.loads(text), (st, text)
    finally:
        srv.shutdown()


def t_snapshot_page_is_served_to_both_desks():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        for token, prefix in ((g._tok("bob"), "/console/drivers"),
                              (g._tok("dave"), "/console/race-control/drivers")):
            st, text, h = _req(port, f"{prefix}/snapshot?t={token}&time=100")
            assert st == 200 and "<title>Race snapshot</title>" in text, (prefix, st)
            assert h["Cache-Control"] == "no-store", h
        st, text, _h = _req(port, "/drivers/snapshot?time=100")
        assert st == 200 and "<title>Race snapshot</title>" in text, "the tailnet panel opens it too"
        cross = {"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
        st, _t, _h = _req(port, f"/console/race-control/drivers/snapshot?t={g._tok('dave')}", headers=cross)
        assert st == 200, "a snapshot link posted in the crew chat opens"
        alice = g._tok("alice")
        for prefix in ("/console/drivers", "/console/race-control/drivers"):
            assert _req(port, f"{prefix}/snapshot?t={alice}")[0] == 403, prefix
    finally:
        srv.shutdown()


def t_snapshot_links_use_time_never_the_token_parameter():
    import pathlib
    console = pathlib.Path(ROOT, "src", "console")
    page = (console / "race-snapshot.html").read_text(encoding="utf-8")
    desk = (console / "driver-desk.js").read_text(encoding="utf-8")
    for name, text in (("page", page), ("desk", desk)):
        assert "?time=" in text, f"the {name} names the sample time as time"
        assert "snapshot?t=" not in text and "at?t=" not in text, f"t is the console token ({name})"
    assert "innerHTML" not in page, "server strings go in through textContent"
    assert "./race/recording" in page, "relative fetches work under both desk prefixes"


def _raw_get(port, path):
    """One GET without following redirects: (status, headers)."""
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        c.request("GET", path)
        r = c.getresponse()
        r.read()
        return r.status, dict(r.getheaders())
    finally:
        c.close()


def t_recording_routes_answer_503_when_the_store_cannot_open():
    d = tempfile.mkdtemp()
    blocker = os.path.join(d, "file")
    open(blocker, "w").close()
    srv, port, _p, _hub = _serve(recording_dir=os.path.join(blocker, "sub"))
    try:
        director = g._tok("bob")
        for tail in ("", "/csv", "/at?time=1"):
            sep = "&" if "?" in tail else "?"
            st, text, _h = _req(port, f"/console/drivers/race/recording{tail}{sep}t={director}")
            assert st == 503 and "unavailable" in text, (tail, st, text)
        st, _t, _h = _req(port, f"/console/drivers/race/recording?t={director}", b'{"action":"start"}',
                          {"Content-Type": "application/json"})
        assert st == 503, st
    finally:
        srv.shutdown()


def t_recording_event_rejects_bad_types_with_400():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        url = f"/console/drivers/race/recording/event?t={g._tok('bob')}"
        for body in (b'{"id":1,"decision":[]}', b'{"id":1.5,"decision":"confirm"}',
                     b'{"id":1e999,"decision":"confirm"}', b'{"id":[1],"decision":"confirm"}'):
            st, text, _h = _req(port, url, body, {"Content-Type": "application/json"})
            assert st == 400, (body, st, text)
    finally:
        srv.shutdown()


def t_a_manual_start_outside_race_mode_is_refused():
    import json as _json
    d = tempfile.mkdtemp()
    srv, port, _p, _hub = _serve(recording_dir=d, enabled=lambda: False)
    try:
        url = f"/console/race-control/drivers/race/recording?t={g._tok('dave')}"
        st, text, _h = _req(port, url)
        assert st == 200 and _json.loads(text)["running"] is False, (st, text)
        st, text, _h = _req(port, url, b'{"action":"start"}', {"Content-Type": "application/json"})
        assert st == 409 and _json.loads(text)["error"] == "recording runs in race mode only", (st, text)
        assert not [f for f in os.listdir(d) if f.startswith("race-recording")], os.listdir(d)
    finally:
        srv.shutdown()


def t_recording_routes_refuse_the_other_desks_role():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        hdr = {"Content-Type": "application/json"}
        for token, prefix in ((g._tok("bob"), "/console/race-control/drivers"),
                              (g._tok("dave"), "/console/drivers")):
            for tail, data in (("/race/recording", None), ("/race/recording/csv", None),
                               ("/race/recording/at?time=1", None), ("/snapshot", None),
                               ("/race/recording", b'{"action":"start"}'),
                               ("/race/recording/event", b'{"id":1,"decision":"confirm"}')):
                head = {"Cookie": f"rc_console={token}", **(hdr if data else {})}
                st = _req(port, f"{prefix}{tail}", data, head)[0]
                assert st == 403, f"a director reaches only /console/drivers, Race Control only " \
                                  f"/console/race-control/drivers: {prefix}{tail} gave {st}"
    finally:
        srv.shutdown()


def t_the_snapshot_page_sets_the_console_cookie_only_through_the_console():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        dave = g._tok("dave")
        st, _t, h = _req(port, f"/console/race-control/drivers/snapshot?t={dave}&time=5")
        cookie = h.get("Set-Cookie", "")
        assert st == 200 and "rc_console=" in cookie and "Path=/console" in cookie, h
        st, _t, h = _req(port, "/drivers/snapshot?t=junk&time=5")
        assert st == 200 and "Set-Cookie" not in h, "an unverified ?t= never becomes a cookie"
    finally:
        srv.shutdown()


def t_a_trailing_slash_on_the_snapshot_page_redirects():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp())
    try:
        dave = g._tok("dave")
        st, h = _raw_get(port, f"/console/race-control/drivers/snapshot/?t={dave}&time=5")
        assert st == 302 and h["Location"] == f"/console/race-control/drivers/snapshot?t={dave}&time=5", (st, h)
        st, h = _raw_get(port, "//drivers/snapshot/?time=5")
        assert st == 302 and h["Location"] == "/drivers/snapshot?time=5", (st, h)
        st, h = _raw_get(port, "/drivers/snapshot?time=5")
        assert st == 200, st
    finally:
        srv.shutdown()


def t_the_snapshot_redirect_never_carries_a_line_break():
    loc = g.m._slashless_location("/drivers//snapshot/", "time=5&x=a\r\nSet-Cookie:%20y")
    assert "\r" not in loc and "\n" not in loc, loc
    assert loc.startswith("/drivers/snapshot?time=5&x=a"), loc
    assert g.m._slashless_location("//drivers/snapshot/", "") == "/drivers/snapshot"

def t_an_unauthenticated_snapshot_visit_with_oauth_gets_the_launcher():
    srv, port, _p, _hub = _serve(recording_dir=tempfile.mkdtemp(),
                                 discord_client_id="cid", discord_client_secret="secret")
    try:
        for path in ("/console/race-control/drivers/snapshot?time=5", "/console/drivers/snapshot"):
            st, text, h = _req(port, path)
            assert st == 200 and "<title>Race snapshot</title>" not in text, (path, st)
            assert "Set-Cookie" not in h or "rc_console=" not in h["Set-Cookie"], h
            with open(os.path.join(ROOT, "src", "console", "console.html"), encoding="utf-8") as fh:
                title = fh.read().split("<title>", 1)[1].split("</title>", 1)[0]
            assert f"<title>{title}</title>" in text, f"{path} serves the launcher"
        st, _t, _h = _req(port, "/console/race-control/drivers/race/recording/at?time=5")
        assert st == 401, "the data stays behind the login"
    finally:
        srv.shutdown()


def _console_src(name):
    with open(os.path.join(ROOT, "src", "console", name), encoding="utf-8") as fh:
        return fh.read()


def t_the_desk_never_waits_for_the_recording_before_the_race_table():
    desk = _console_src("driver-desk.js")
    body = desk[desk.index("async function poll()"):desk.index("async function refreshInvite()")]
    assert "await call(\"/drivers/race/recording\"" not in body, "a slow recording call delays the race table"
    assert body.index("call(\"/drivers/race\"") < body.index("await"), \
        "the race fetch starts before the desk awaits anything"


def t_the_desk_links_the_whole_recording():
    desk = _console_src("driver-desk.js")
    assert "Browse recording" in desk and 'href("/drivers/snapshot")' in desk, \
        "the slider over the whole recording is reachable from the desk"


def t_the_desk_lapped_gap_wraps_only_between_laps_and_time():
    desk = _console_src("driver-desk.js")
    assert '"\\u00a0L" + (typeof time === "number" ? " \\u00b7\\u00a0" + secs(time)' in desk, \
        "+1 L and the dot with its time are each joined by NBSPs, one plain space between them"
    assert '".dd td.num.lap{white-space:normal}"' in desk and 'cls: "num" + (gap.lap ? " lap" : "")' in desk, \
        "the lapped Gap cell wraps there, or the race table with its Sets overflows the desk's 526 px column"


def t_the_desk_pills_do_not_wrap_inside():
    desk = _console_src("driver-desk.js")
    assert ".dd .race .pill{white-space:normal}" not in desk, "a pill keeps its words on one line"


def t_the_desk_forgets_suspicions_when_the_status_fails():
    desk = _console_src("driver-desk.js")
    fn = desk[desk.index("function renderRecording(rec, race)"):]
    assert fn.index("suspected = Object.create(null)") < fn.index("if (!rec) return"), \
        "a failed status poll leaves no stale Suspected DC marks"


def t_the_desk_marks_no_car_from_an_event_before_the_race_reset():
    fn = _console_src("driver-desk.js")
    fn = fn[fn.index("function renderRecording(rec, race)"):]
    assert 'if (ev.state === "suspected" && !ev.reset_at) {' in fn, \
        "an old race's suspicion puts no Suspected DC on a car of the new race"


def t_the_desk_swallows_a_refused_audio_resume():
    assert "audio.resume().catch(function () {})" in _console_src("driver-desk.js")


def t_the_snapshot_slider_follows_a_running_recording():
    page = _console_src("race-snapshot.html")
    assert "setInterval(loadSpan, 10000)" in page, "the span refreshes every 10 s"


def t_the_snapshot_page_shows_the_first_sample_a_later_span_brings():
    page = _console_src("race-snapshot.html")
    fn = page[page.index("async function loadSpan()"):page.index("(async function start()")]
    assert "if (!shown)" in fn and "show(" in fn, \
        "a page opened before any sample shows one once the span appears"
    show = page[page.index("async function show(t)"):page.index("var timer = null;")]
    assert "shown = true" in show, "only a rendered sample counts as shown"


def t_race_control_and_the_director_arm_the_race_start():
    import json as _json
    srv, port, _path, _hub = _serve()
    hdr = {"Content-Type": "application/json"}
    try:
        rc, director = g._tok("dave"), g._tok("bob")
        st, text, _h = _req(port, f"/console/race-control/drivers/race/start?t={rc}", b"{}", hdr)
        assert st == 200 and "race" in _json.loads(text), f"Race Control arms the race start: {st} {text}"
        race = _json.loads(text)["race"]
        assert race["start_armed"] and not race["start_rearmed"], (st, text)
        assert race["last_action"] == dict(race["last_action"], who="race_control:dave", action="race_start_arm"), \
            race["last_action"]
        st, text, _h = _req(port, f"/console/drivers/race/start?t={director}", b"{}", hdr)
        assert st == 200 and _json.loads(text)["race"]["start_rearmed"], "pressed again it says it re-arms"
        code, text, _h = _req(port, "/drivers/race/start", b"{}", hdr)
        assert code == 200 and _json.loads(text)["race"]["last_action"]["who"] == "tailnet", text
    finally:
        srv.shutdown()


def _drive_race(srv, sim, armed):
    """Lobby laps, then (with `armed`) Race start on the grid and the first race lap."""
    import test_driver_race as tdr
    cars = [tdr._GridCar(ENTRIES[0], -20.0)]
    tdr._run(srv.race_svc, sim, cars, 50.0, tdr.L / 50 * 2)
    if armed:
        cars[0].along = -20.0
        srv.race_svc.race_start("tailnet")
        tdr._run(srv.race_svc, sim, cars, 50.0, tdr.L / 50 + 4)      # the formation lap, then lap 2
        assert srv.race_svc.race_started(), "the armed race counts"


def _lock(port, rc):
    import json as _json
    return _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["start_locked"]


def t_race_start_lock_names_why():
    import json as _json
    sim = [100.0]
    timer = g.m.TimerStore(None, None, os.path.join(tempfile.mkdtemp(), "timer.json"))
    srv, port, _path, _hub = _serve(timer_store=timer, clock=lambda: sim[0])
    hdr = {"Content-Type": "application/json"}
    try:
        rc = g._tok("dave")
        start = f"/console/race-control/drivers/race/start?t={rc}"
        assert _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["counting"] is False
        _drive_race(srv, sim, armed=False)
        assert srv.race_svc.race_state() == "racing" and _lock(port, rc) is None, \
            "lobby laps before the first Race start leave it open"
        assert _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["counting"] is True, \
            "the desk learns that the race counts, so it warns before Race start"
        for setup, why in ((timer.start, "runs"), (timer.stop, "paused"),
                           (lambda: (timer.reset(), timer.start(now=0.0)), "finished")):
            setup()
            st, text, _h = _req(port, start, b"{}", hdr)
            assert st == 409 and why in text and "reset the timer" in text, f"locked, {why}: {st} {text}"
            assert why in _lock(port, rc), f"the desk learns why: {_lock(port, rc)}"
        timer.reset()
        assert _req(port, start, b"{}", hdr)[0] == 200, "a reset timer unlocks Race start"
        _drive_race(srv, sim, armed=False)       # the press above armed it: these laps count
        assert srv.race_svc.race_started(), "the armed race counts"
        timer.start()
        timer.reset()
        st, text, _h = _req(port, start, b"{}", hdr)
        assert st == 409 and "a race is under way" in text, \
            f"a TIMER RESET mid-race does not unlock a race under way: {st} {text}"
        srv.race_svc.new_event()
        assert _req(port, start, b"{}", hdr)[0] == 200, "a new event unlocks it"
        assert _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["start_timer"] is True
    finally:
        srv.shutdown()


def t_without_a_timer_a_race_under_way_still_locks_race_start():
    import json as _json
    sim = [100.0]
    srv, port, _path, _hub = _serve(clock=lambda: sim[0])
    hdr = {"Content-Type": "application/json"}
    try:
        rc = g._tok("dave")
        race = _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])
        assert race["start_timer"] is False and race["start_locked"] is None, race
        _drive_race(srv, sim, armed=True)
        st, text, _h = _req(port, f"/console/race-control/drivers/race/start?t={rc}", b"{}", hdr)
        assert st == 409 and "a race is under way" in text, f"--no-timer still locks: {st} {text}"
    finally:
        srv.shutdown()


def t_race_start_rechecks_its_lock_after_the_route_check():
    srv, port, _path, _hub = _serve()
    hdr = {"Content-Type": "application/json"}
    real = g.m.race_start_lock

    def first_lap_lands_after_the_check(svc, timer):
        out = real(svc, timer)
        svc._race_started = True          # the first race lap counts between check and press
        return out
    g.m.race_start_lock = first_lap_lands_after_the_check
    try:
        rc = g._tok("dave")
        st, text, _h = _req(port, f"/console/race-control/drivers/race/start?t={rc}", b"{}", hdr)
        assert st == 409 and "a race is under way" in text, f"a late first lap still locks the press: {st} {text}"
    finally:
        g.m.race_start_lock = real
        srv.shutdown()


def t_only_the_director_unlocks_race_start():
    import json as _json
    sim = [100.0]
    timer = g.m.TimerStore(None, None, os.path.join(tempfile.mkdtemp(), "timer.json"))
    srv, port, _path, _hub = _serve(timer_store=timer, clock=lambda: sim[0])
    hdr = {"Content-Type": "application/json"}
    try:
        rc, director = g._tok("dave"), g._tok("bob")
        _drive_race(srv, sim, armed=True)
        timer.start()
        fresh = _json.dumps({"timer": "fresh"}).encode()
        st, text, _h = _req(port, f"/console/race-control/drivers/race/unlock-start?t={rc}", fresh, hdr)
        assert st == 403 and srv.race_svc.race_started(), f"Race Control cannot unlock: {st} {text}"
        st, text, _h = _req(port, f"/console/drivers/race/unlock-start?t={director}",
                            _json.dumps({"timer": "sometimes"}).encode(), hdr)
        assert st == 400, f"the timer choice is fresh or keep: {st} {text}"
        st, text, _h = _req(port, f"/console/drivers/race/unlock-start?t={director}", fresh, hdr)
        race = _json.loads(text)["race"]
        assert st == 200 and race["last_action"]["who"] == "director:bob", (st, text)
        assert timer.state["end"] is None, "fresh resets the race timer"
        assert _lock(port, rc) is None, "the unlock opens Race start"
        st, text, _h = _req(port, f"/console/race-control/drivers/race/start?t={rc}", b"{}", hdr)
        assert st == 200, f"Race Control presses Race start as usual: {st} {text}"
        timer.start()
        st, text, _h = _req(port, f"/console/drivers/race/unlock-start?t={director}",
                            _json.dumps({"timer": "keep"}).encode(), hdr)
        end = timer.state["end"]
        assert st == 200 and end is not None, "keep leaves the running timer alone"
        assert _lock(port, rc) is None, "keep opens Race start past the running timer"
        start = f"/console/race-control/drivers/race/start?t={rc}"
        assert _req(port, start, b"{}", hdr)[0] == 200
        race = _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])
        assert race["start_locked"] is None and race["start_armed"] and race["start_timer"] is False, \
            f"after keep the desk shows Armed, not a timer start: {race['start_locked']} {race['start_timer']}"
        assert _req(port, start, b"{}", hdr)[0] == 200, "a false start before the first lap needs no second unlock"
        assert timer.state["end"] == end
        assert _req(port, "/drivers/race/unlock-start", _json.dumps({"timer": "keep"}).encode(), hdr)[0] == 200, \
            "the tailnet route is the producer's"
    finally:
        srv.shutdown()


def t_the_timer_half_of_the_lock_is_checked_again_under_the_race_lock():
    timer = g.m.TimerStore(None, None, os.path.join(tempfile.mkdtemp(), "timer.json"))
    srv, port, _path, _hub = _serve(timer_store=timer)
    hdr = {"Content-Type": "application/json"}
    real = g.m.race_start_lock
    g.m.race_start_lock = lambda _svc, _timer: None      # the route's check missed it
    try:
        timer.start()
        st, text, _h = _req(port, f"/console/race-control/drivers/race/start?t={g._tok('dave')}", b"{}", hdr)
        assert st == 409 and "timer runs" in text, f"the race lock checks the timer again: {st} {text}"
    finally:
        g.m.race_start_lock = real
        srv.shutdown()


def t_the_desk_learns_that_a_finished_race_would_be_dropped():
    import json as _json
    sim = [100.0]
    srv, port, _path, _hub = _serve(clock=lambda: sim[0])
    try:
        rc = g._tok("dave")
        _drive_race(srv, sim, armed=False)
        assert _req(port, "/drivers/race/finish", b"{}", {"Content-Type": "application/json"})[0] == 200
        race = _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])
        assert race["finished"] is True and race["start_locked"] is None, \
            f"an unarmed finished race warns but does not lock: {race['finished']} {race['start_locked']}"
    finally:
        srv.shutdown()


def t_an_unread_sheet_refuses_a_fresh_unlock_and_keeps_the_timer():
    import json as _json
    timer = g.m.TimerStore("http://sheet", None, os.path.join(tempfile.mkdtemp(), "timer.json"))
    srv, port, _path, _hub = _serve(timer_store=timer)
    hdr = {"Content-Type": "application/json"}
    try:
        director = g._tok("bob")
        race = _json.loads(_req(port, f"/console/drivers/race?t={director}")[1])
        assert race["timer_known"] is False, "the desk learns that the Timer tab was never read"
        unlock = f"/console/drivers/race/unlock-start?t={director}"
        st, text, _h = _req(port, unlock, _json.dumps({"timer": "fresh"}).encode(), hdr)
        assert st == 409 and "unlock with the timer kept" in text, f"no fresh unlock on an unread Sheet: {st} {text}"
        assert timer.state["updated"] == 0.0 and srv.race_svc.start_unlock() is None, \
            "a refused fresh unlock neither resets the timer nor unlocks"
        st, text, _h = _req(port, unlock, _json.dumps({"timer": "keep"}).encode(), hdr)
        assert st == 200 and timer.state["updated"] == 0.0, "keep unlocks and leaves the timer alone"
    finally:
        srv.shutdown()


def t_a_start_waiting_for_the_sheet_shows_on_the_desk():
    import json as _json
    timer = g.m.TimerStore("http://sheet", None, os.path.join(tempfile.mkdtemp(), "timer.json"))
    srv, port, _path, _hub = _serve(timer_store=timer)
    auto = g.m.TimerAutostart(timer, srv.race_svc)
    srv.relay.timer_autostart = auto
    try:
        rc = g._tok("dave")
        assert _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["start_pending"] is False
        auto._due = (time.time(), srv.race_svc.start_generation())
        assert _json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])["start_pending"] is True, \
            "a start waiting for the Sheet is visible on the desk"
    finally:
        srv.shutdown()


def _audit_of(srv):
    import json as _json
    with open(driver_race.audit_path_for(srv.race_svc._path), encoding="utf-8") as fh:
        return [_json.loads(line) for line in fh]


class _MsgHud(_Hud):
    """The HUD's Race Control message and its Configuration vocabulary."""
    def __init__(self):
        self.msg = ""

    def data(self):
        return {"raceControl": self.msg}

    def vocab(self):
        return {"racecontrol": ["Formation Lap", "Final Lap", "Chequered Flag", "Driver Swaps"]}


class _MsgCtl:
    push_url = "http://push"

    def __init__(self, hud):
        self.hud, self.calls = hud, []

    def set_field(self, key, value, now=None):
        self.calls.append((key, value))
        if value and value not in self.hud.vocab()["racecontrol"]:
            return {"error": f"not in the Configuration vocabulary: {value!r}"}
        self.hud.msg = value
        return {"ok": True, "field": key, "value": value}


def t_race_control_sets_the_hud_message_with_shortcuts_and_from_the_vocabulary():
    hud = _MsgHud()
    ctl = _MsgCtl(hud)
    srv, port, _path, _hub = _serve(solo=False, hud_source=hud, setup_ctl=ctl)
    rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
    audit = driver_race.audit_path_for(srv.race_svc._path)
    limit, g.m.HUD_MESSAGE_MIN_S = g.m.HUD_MESSAGE_MIN_S, 0.0
    try:
        race = json.loads(_req(port, f"/console/race-control/drivers/race?t={rc}")[1])
        assert race["hud_messages"] == hud.vocab()["racecontrol"] and race["hud_message"] == "", \
            f"the desk offers the league's messages and shows the one on air: {race.get('hud_messages')}"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/formation-lap?t={rc}", {})
        assert st == 200 and hud.msg == "Formation Lap", (st, text, hud.msg)
        with open(audit, encoding="utf-8") as fh:
            last = json.loads(fh.read().splitlines()[-1])
        assert (last["who"], last["action"], last["text"]) == ("race_control:dave", "hud_message", "Formation Lap"), last
        st, text, _h = _post(port, f"/console/race-control/drivers/race/hud-message?t={rc}", {"text": "Driver Swaps"})
        assert st == 200 and hud.msg == "Driver Swaps", "any message of the vocabulary, like the director's"
        st, text, _h = _post(port, f"/console/race-control/drivers/race/hud-message?t={rc}", {"text": ""})
        assert st == 200 and hud.msg == "", "an empty text clears it"
        with open(audit, encoding="utf-8") as fh:
            before = fh.read().count('"hud_message"')
        for bad in ({"text": "Invented"}, {}, {"text": 5}):
            st, text, _h = _post(port, f"/console/race-control/drivers/race/hud-message?t={rc}", bad)
            assert st == 400 and hud.msg == "", (bad, st, text)
        with open(audit, encoding="utf-8") as fh:
            assert fh.read().count('"hud_message"') == before, "a refused message leaves no audit line"
        assert _post(port, f"/console/drivers/race/hud-message?t={alice}", {"text": "Final Lap"})[0] == 403, \
            "a commentator never puts a message on air"
        st, text, _h = _post(port, f"/console/drivers/race/final-lap?t={director}", {})
        assert st == 200 and hud.msg == "Final Lap", f"Final lap also shows it on the HUD: {st} {text} {hud.msg!r}"
        assert json.loads(text)["state"] == srv.race_svc.standings()["state"]
        g.m.HUD_MESSAGE_MIN_S = 60.0
        st, _t, _h = _post(port, f"/console/drivers/race/formation-lap?t={director}", {})
        st2, _t, _h = _post(port, f"/console/drivers/race/formation-lap?t={director}", {})
        assert (st, st2) == (200, 429), f"one HUD message change per person and second: {st} {st2}"
        g.m.HUD_MESSAGE_MIN_S = 0.0
        real = srv.race_svc.standings
        srv.race_svc.standings = lambda: dict(real(), state="finishing")
        st, text, _h = _post(port, f"/console/drivers/race/final-lap?t={director}", {})
        srv.race_svc.standings = real
        assert st == 200 and hud.msg == "Chequered Flag", \
            f"a Final lap press after the leader's flag shows Chequered Flag, never a lasting Final Lap: {hud.msg!r}"
        ctl.push_url = ""
        with open(audit, encoding="utf-8") as fh:
            before = fh.read().count('"hud_message"')
        st, text, _h = _post(port, f"/console/race-control/drivers/race/hud-message?t={rc}", {"text": "Final Lap"})
        assert st == 409 and "webhook" in json.loads(text)["error"], (st, text)
        with open(audit, encoding="utf-8") as fh:
            assert fh.read().count('"hud_message"') == before, "without a webhook nothing is logged as changed"
    finally:
        g.m.HUD_MESSAGE_MIN_S = limit
        srv.shutdown()

class _FlagHud(_Hud):
    """The HUD's flag chip, its Race Control message and the Configuration vocabulary."""
    def __init__(self, words=("Green Flag", "Yellow Flag", "Safety Car", "Red Flag", "Chequered Flag")):
        self.flag, self.msg, self.words = "", "", list(words)

    def data(self):
        return {"raceControl": self.msg, "flag": self.flag}

    def vocab(self):
        return {"flag": self.words, "racecontrol": []}


class _FlagCtl:
    push_url = "http://push"

    def __init__(self, hud):
        self.hud = hud

    def set_field(self, key, value, now=None):
        if key == "racecontrol":
            self.hud.msg = value
            return {"ok": True}
        assert key == "flag", key
        if value and value not in self.hud.words:
            return {"error": f"not in the Configuration vocabulary: {value!r}"}
        self.hud.flag = value
        return {"ok": True}


class _FlagGfx:
    """The flag graphics store; `keys` are the images the league has in its Sheet Assets."""
    def __init__(self, keys=("green", "red", "safety-car", "virtual-safety-car", "checkered")):
        self.active, self.keys = "", list(keys)

    def get(self):
        return self.active

    def available(self):
        return list(self.keys)

    def set(self, key):
        if key and key not in self.keys:
            return {"error": f"flag graphic not in the Sheet Assets: {key!r}"}
        self.active = key
        return {"ok": True, "active": key}

    def clear(self):
        return self.set("")


def _flag_env(value):
    path = os.path.join(tempfile.mkdtemp(), "profile.env")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("FLAG_ON_AIR=%s\n" % value)
    return path


def _with_env(value):
    old = os.environ.get("RACECAST_PROFILE_ENV_FILE")
    os.environ["RACECAST_PROFILE_ENV_FILE"] = _flag_env(value)
    return old


def _restore_env(old):
    if old is None:
        os.environ.pop("RACECAST_PROFILE_ENV_FILE", None)
    else:
        os.environ["RACECAST_PROFILE_ENV_FILE"] = old


def t_a_flag_signal_shows_what_the_league_chose_and_green_always_takes_the_flag_off_air():
    hud, gfx = _FlagHud(), _FlagGfx()
    ctl = _FlagCtl(hud)
    show = g.m.show_flag
    assert show("red", ctl, hud, gfx, _flag_env("both")) == (["graphic", "chip"], [], [])
    assert (gfx.active, hud.flag) == ("red", "Red Flag")
    assert show("green", ctl, hud, gfx, _flag_env("both")) == (["graphic", "chip"], [], [])
    assert (gfx.active, hud.flag) == ("green", "Green Flag")
    show("safety-car", ctl, hud, gfx, _flag_env("graphic"))
    assert (gfx.active, hud.flag) == ("safety-car", "Green Flag"), "graphic only leaves the chip alone"
    gfx.keys.remove("green")
    hud.words.remove("Green Flag")
    show("red", ctl, hud, gfx, _flag_env("both"))
    shown, problems, hints = show("green", ctl, hud, gfx, _flag_env("both"))
    assert (gfx.active, hud.flag) == ("", "") and problems == hints == [], \
        f"without a green image or word, green takes red off air: {gfx.active!r} {hud.flag!r} {problems} {hints}"
    shown, problems, hints = show("virtual-safety-car", ctl, hud, _FlagGfx(keys=()), _flag_env("both"))
    assert shown == problems == [] and len(hints) == 2, \
        f"what the league's Sheet does not hold is a hint, never a problem: {problems} {hints}"
    assert any("Virtual Safety Car" in h and "Flag column" in h for h in hints), hints
    assert any("Virtual Safety Car" in h and "Sheet Assets" in h for h in hints), hints
    assert show("red", ctl, hud, gfx, _flag_env("off")) == ([], [], []) and hud.flag == "", "off shows nothing"
    shown, problems, hints = show("red", None, None, None, _flag_env("both"))
    assert shown == problems == [] and len(hints) == 2, "a relay without HUD or graphics shows nothing and hints at it"
    ctl.set_field = lambda *a, **k: {"error": "push failed"}
    assert show("red", ctl, hud, _FlagGfx(), _flag_env("chip")) == ([], ["push failed"], []), \
        "a push that fails stays a problem"
    refusing = _FlagGfx()
    refusing.set = lambda key: {"ok": True, "active": key, "obs_error": "obs unavailable"}
    shown, problems, _hints = show("red", ctl, hud, refusing, _flag_env("graphic"))
    assert shown == [] and problems and "OBS did not show" in problems[0] and "unavailable" not in problems[0], \
        f"a flag graphic OBS did not show is a problem, without the OBS note: {shown} {problems}"


def t_race_control_sends_out_the_safety_car_and_the_vsc_and_brings_them_in_under_green():
    hud, gfx = _FlagHud(words=("Green Flag", "Safety Car", "VSC")), _FlagGfx()
    srv, port, _path, _hub = _serve(solo=False, hud_source=hud, setup_ctl=_FlagCtl(hud), flag_graphic_store=gfx)
    rc, director, alice = g._tok("dave"), g._tok("bob"), g._tok("alice")
    sc_url = f"/console/race-control/drivers/race/safety-car?t={rc}"
    old, limit = _with_env("chip"), g.m.HUD_MESSAGE_MIN_S
    g.m.HUD_MESSAGE_MIN_S = 0.0
    try:
        st, text, _h = _post(port, sc_url, {"on": True})
        d = json.loads(text)
        assert st == 200 and hud.flag == "Safety Car" and gfx.active == "", (st, text, hud.flag, gfx.active)
        sc = d["race"]["safety_car"]
        assert (sc["by"], sc["kind"], sc["shown"], d["problems"]) == ("race_control:dave", "sc", ["chip"], []), d
        st, text, _h = _post(port, f"/console/drivers/race/safety-car?t={director}", {"on": True, "kind": "vsc"})
        assert st == 200 and hud.flag == "VSC" and json.loads(text)["race"]["safety_car"]["kind"] == "vsc", \
            "the director too, and the VSC replaces the Safety Car"
        assert _post(port, sc_url, {"on": False})[0] == 200
        assert hud.flag == "Green Flag" and srv.race_svc.safety_car_state() is None, "in under green"

        _with_env("off")
        assert _post(port, sc_url, {"on": True})[0] == 200 and (hud.flag, gfx.active) == ("Green Flag", ""), \
            "off in the league: only the record"
        assert srv.race_svc.safety_car_state()["shown"] == []
        _post(port, sc_url, {"on": False})

        _with_env("both")
        gfx.keys = []
        st, text, _h = _post(port, sc_url, {"on": True, "kind": "vsc"})
        d = json.loads(text)
        assert st == 200 and d["race"]["safety_car"]["shown"] == ["chip"], d
        assert d["problems"] == [] and any("Sheet Assets" in h for h in d["hints"]), \
            f"the desk learns what the Sheet lacks, without an error: {d}"

        for bad in ({}, {"on": "yes"}, {"on": True, "kind": "fcy"}):
            assert _post(port, sc_url, bad)[0] == 400, bad
        assert _post(port, f"/console/drivers/race/safety-car?t={alice}", {"on": False})[0] == 403, \
            "a commentator never sets the Safety Car"
    finally:
        g.m.HUD_MESSAGE_MIN_S = limit
        _restore_env(old)
        srv.shutdown()


def t_red_flag_shows_the_red_flag_and_restart_released_the_green_one():
    hud, gfx = _FlagHud(), _FlagGfx()
    srv, port, _path, _hub = _serve(solo=False, hud_source=hud, setup_ctl=_FlagCtl(hud), flag_graphic_store=gfx)
    rc = g._tok("dave")
    old, limit = _with_env("both"), g.m.RED_FLAG_MIN_S
    g.m.RED_FLAG_MIN_S = 0.0
    try:
        st, text, _h = _post(port, f"/console/race-control/red-flag?t={rc}", {})
        d = json.loads(text)
        assert st == 200 and (gfx.active, hud.flag) == ("red", "Red Flag") and d["flag"] == "ok", (st, text)
        assert hud.msg == g.m.RED_FLAG_BANNER, "the HUD message stays"
        st, text, _h = _post(port, f"/console/race-control/red-flag?t={rc}", {"on": False})
        assert st == 200 and (gfx.active, hud.flag) == ("green", "Green Flag"), (st, text, gfx.active, hud.flag)
        gfx.active, hud.flag = "checkered", "Chequered Flag"
        _post(port, f"/console/race-control/red-flag?t={rc}", {"on": False})
        assert (gfx.active, hud.flag) == ("checkered", "Chequered Flag"), \
            "a release leaves a flag that is not the red one, the director's for example"
        _post(port, f"/console/race-control/red-flag?t={rc}", {})
        srv.race_svc.safety_car("race_control:dave", True, (), kind="sc")
        _post(port, f"/console/race-control/drivers/race/safety-car?t={rc}", {"on": False})
        assert (gfx.active, hud.flag) == ("red", "Red Flag") and srv.race_svc.safety_car_state() is None, \
            "the Safety Car in under a red flag keeps the red flag up"
        srv.race_svc.safety_car("race_control:dave", True, (), kind="vsc")
        _post(port, f"/console/race-control/red-flag?t={rc}", {"on": False})
        assert gfx.active == "virtual-safety-car", f"released while the VSC is out shows its flag: {gfx.active}"
        srv.race_svc.safety_car("race_control:dave", False)
        assert _post(port, f"/console/race-control/drivers/race/safety-car?t={rc}", {"on": True, "kind": ["sc"]})[0] == 400
        gfx.keys = ["red"]
        d = json.loads(_post(port, f"/console/race-control/red-flag?t={rc}", {})[1])
        assert d["flag"] == "ok" and gfx.active == "red"
        d = json.loads(_post(port, f"/console/race-control/red-flag?t={rc}", {"on": False})[1])
        assert (d["flag"], gfx.active, hud.flag) == ("ok", "", "Green Flag"), \
            f"without a green image the release takes the red one off air: {d['flag']} {gfx.active!r}"
        gfx.keys = []
        d = json.loads(_post(port, f"/console/race-control/red-flag?t={rc}", {})[1])
        assert d["flag"] == "ok" and "Sheet Assets" in d["flag_hint"] and hud.flag == "Red Flag", f"the desk learns what did not go on air: {d}"
    finally:
        g.m.RED_FLAG_MIN_S = limit
        _restore_env(old)
        srv.shutdown()


def t_the_race_is_held_before_a_slow_obs_shows_the_red_flag_graphic():
    hud, order = _FlagHud(), []

    class _SlowGfx(_FlagGfx):
        def set(self, key):
            order.append("graphic")
            return super().set(key)
    srv, port, _path, _hub = _serve(solo=False, hud_source=hud, setup_ctl=_FlagCtl(hud), flag_graphic_store=_SlowGfx())
    hold = srv.race_svc.red_flag
    srv.race_svc.red_flag = lambda who: order.append("hold") or hold(who)
    old, limit = _with_env("graphic"), g.m.RED_FLAG_MIN_S
    g.m.RED_FLAG_MIN_S = 0.0
    try:
        assert _post(port, f"/console/race-control/red-flag?t={g._tok('dave')}", {})[0] == 200
        assert order == ["hold", "graphic"], f"OBS never delays the hold: {order}"
    finally:
        g.m.RED_FLAG_MIN_S = limit
        _restore_env(old)
        srv.shutdown()


class _States:
    def __init__(self):
        self.state, self.logged = None, []

    def race_state(self):
        return self.state

    def log(self, who, action, **fields):
        self.logged.append((who, action, fields.get("text")))


def t_the_hud_message_follows_the_race_by_itself():
    hud = _MsgHud()
    ctl, race = _MsgCtl(hud), _States()
    auto = g.m.HudMessageAuto(ctl, hud, race)
    hud.msg = "Formation Lap"
    for state in (None, "waiting", "waiting"):
        race.state = state
        auto.observe()
    assert hud.msg == "Formation Lap", "the formation lap stays until the race counts"
    race.state = "racing"
    auto.observe()
    assert hud.msg == "" and race.logged[-1] == ("race", "hud_message", ""), \
        f"the leader on the line clears Formation Lap: {hud.msg!r} {race.logged}"
    hud.msg = "Driver Swaps"
    race.state = "final_lap"
    auto.observe()
    race.state = "finishing"
    auto.observe()
    assert hud.msg == "Driver Swaps", "another message is never replaced"
    hud.msg, race.state = "Final Lap", "final_lap"
    auto.observe()
    race.state = "finishing"
    auto.observe()
    assert hud.msg == "Chequered Flag", f"the leader's flag turns Final Lap into Chequered Flag: {hud.msg!r}"
    race.state = "finished"
    auto.observe()
    assert hud.msg == "Chequered Flag", "Chequered Flag stays until someone clears it"
    race.state = "racing"
    auto.observe()
    hud.msg, race.state = "Formation Lap", "final_lap"
    auto.observe()
    assert hud.msg == "Formation Lap", "only the step into the counting race clears it, not a later change"
    calls = len(ctl.calls)
    ctl.hud.vocab = lambda: {"racecontrol": ["Final Lap"]}
    hud.msg, race.state = "Final Lap", "final_lap"
    auto.observe()
    race.state = "finishing"
    auto.observe()
    assert hud.msg == "Final Lap" and len(ctl.calls) == calls, \
        "without Chequered Flag in the vocabulary Final Lap stays"


def t_the_leaders_finish_shows_the_chequered_flag_once():
    import threading
    hud = _MsgHud()
    ctl, race, shown = _MsgCtl(hud), _States(), []
    lock = threading.Lock()
    auto = g.m.HudMessageAuto(ctl, hud, race, lock=lock, flag=lambda key: (shown.append(key), (["chip"], [], []))[1])
    for state in ("racing", "final_lap"):
        race.state = state
        auto.observe()
    assert shown == [], "no flag before the leader's finish"
    race.state = "finishing"
    with lock:
        auto.observe()
    assert shown == [], "a desk holding the lock defers the flag"
    auto.observe()
    race.state = "finished"
    auto.observe()
    assert shown == ["checkered"], f"one chequered flag at the leader's finish: {shown}"
    assert ("race", "flag", None) in race.logged, f"and it is in the race log: {race.logged}"
    race.state = "racing"
    auto.observe()
    race.state = "finishing"
    auto.observe()
    assert shown == ["checkered", "checkered"], "the next race's finish shows it again"
    hud_less = g.m.HudMessageAuto(None, None, race, flag=lambda key: (shown.append(key), ([], [], []))[1])
    race.state = "racing"
    hud_less.observe()
    race.state = "finishing"
    hud_less.observe()
    assert shown[-1] == "checkered", "a graphics-only league without a HUD webhook gets it too"
    held = []
    late = g.m.HudMessageAuto(None, None, race, lock=lock, flag=lambda key: (held.append(lock.locked()), ([], [], []))[1])
    race.state = "finished"
    late.observe()
    assert held == [], "a relay restart after the finish shows no chequered flag again"
    race.state = "racing"
    late.observe()
    race.state = "finishing"
    late.observe()
    assert held == [False], f"the flag goes out after the lock is free, so OBS never holds the desks: {held}"
    frozen = _States()
    frozen.result_frozen = lambda: True
    under_red = g.m.HudMessageAuto(None, None, frozen, flag=lambda key: (shown.append("frozen"), ([], [], []))[1])
    for state in ("racing", "finished"):
        frozen.state = state
        under_red.observe()
    assert "frozen" not in shown, "the end under the red flag keeps the red flag, no chequered one"


def t_a_failed_hud_message_change_runs_again_on_the_next_tick():
    hud = _MsgHud()
    ctl, race = _MsgCtl(hud), _States()
    auto = g.m.HudMessageAuto(ctl, hud, race)
    hud.msg, race.state = "Formation Lap", "waiting"
    auto.observe()
    real, fails = ctl.set_field, [1]

    def flaky(*a):
        if fails:
            fails.pop()
            raise OSError("push failed")
        return real(*a)
    ctl.set_field = flaky
    race.state = "racing"
    try:
        auto.observe()
    except OSError:
        pass  # dashboard_ticks warns and goes on
    auto.observe()
    assert hud.msg == "", "the start is taken again on the next tick"
    ctl.push_url, hud.msg, race.state = "", "Final Lap", "final_lap"
    auto.observe()
    race.state = "finishing"
    auto.observe()
    assert hud.msg == "Final Lap" and race.logged[-1][2] == "", "without a webhook nothing changes or is logged"



def t_the_hud_message_follow_up_reads_and_writes_under_the_desks_lock():
    hud = _MsgHud()
    ctl, race = _MsgCtl(hud), _States()
    lock = g.m._RACECONTROL_LOCK
    held = []
    real_data, real_set = hud.data, ctl.set_field
    hud.data = lambda: (held.append(("read", lock.locked())), real_data())[1]
    ctl.set_field = lambda k, v, now=None: (held.append(("write", lock.locked())), real_set(k, v))[1]
    auto = g.m.HudMessageAuto(ctl, hud, race)
    hud.msg, race.state = "Formation Lap", "waiting"
    auto.observe()
    race.state = "racing"
    auto.observe()
    assert hud.msg == "", hud.msg
    i = [k for k, _l in held].index("write")
    assert held[i - 1:i + 1] == [("read", True), ("write", True)], \
        f"the deciding read and the write hold the lock the desk routes write under: {held}"


def t_a_held_race_control_lock_defers_the_hud_message_to_the_next_tick():
    import threading, time as _t
    hud = _MsgHud()
    ctl, race = _MsgCtl(hud), _States()
    lock = threading.Lock()
    auto = g.m.HudMessageAuto(ctl, hud, race, lock=lock)
    hud.msg, race.state = "Formation Lap", "waiting"
    auto.observe()
    race.state = "racing"
    with lock:                                 # a red flag press is in its OBS calls
        t0 = _t.monotonic()
        auto.observe()
        took = _t.monotonic() - t0
    assert took < 0.5 and ctl.calls == [] and hud.msg == "Formation Lap", \
        f"a busy lock makes the tick return at once without writing: {took:.2f} s {ctl.calls}"
    auto.observe()
    assert hud.msg == "" and ctl.calls == [("racecontrol", "")], \
        f"the next tick writes the deferred change: {hud.msg!r} {ctl.calls}"


def t_a_hud_message_change_the_sheet_refused_runs_again_on_the_next_tick():
    hud = _MsgHud()
    ctl, race = _MsgCtl(hud), _States()
    auto = g.m.HudMessageAuto(ctl, hud, race)
    hud.msg, race.state = "Formation Lap", "waiting"
    auto.observe()
    real, fails = ctl.set_field, [1]
    def refused(k, v, now=None):
        if fails:
            fails.pop()
            return {"error": "not in the Configuration vocabulary"}
        return real(k, v)
    ctl.set_field = refused
    race.state = "racing"
    auto.observe()
    assert hud.msg == "Formation Lap" and not race.logged, f"a refused change is not logged: {race.logged}"
    auto.observe()
    assert hud.msg == "", "the refused change runs again on the next tick"
    assert race.logged == [("race", "hud_message", "")], race.logged


def _crash_desk(box_exit=False):
    """A relay over a recorded crash (A, B, C held under crash 1); with `box_exit`
    Restart released went out and A left the restart lobby's box."""
    import test_driver_race as tdr
    from test_race_distance import _new_lobby
    svc, wall, _d, cars = tdr._crash()
    if box_exit:
        for car in cars:
            _new_lobby(car, tdr.L - 15)
        tdr._ticking(svc, wall, cars, [None] * 3, 3)
        svc.release("rc:Anna")
        cars[0].box = False
        tdr._ticking(svc, wall, cars, [40, None, None], 5)
    tdr._flush(svc)
    setup = _Setup()
    srv = g._serve(driver_race_svc=svc, setup_ctl=setup, hud_source=None)
    srv.race_svc = svc
    port = srv.server_address[1]

    def post(path, tok, **body):
        st, text, _h = _req(port, f"{path}?t={g._tok(tok)}", json.dumps(body).encode(),
                            {"Content-Type": "application/json"})
        return st, json.loads(text)
    return srv, post, setup


def t_both_desks_answer_the_crash_question_once():
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, None, 0.0
    srv, post, setup = _crash_desk(box_exit=True)
    rc, desk = "/console/race-control", "/drivers/race/red-flag-answer"
    try:
        st, body = post(rc + "/red-flag", "dave")
        assert st == 200 and body["banner"] == "ok" and setup.banner == g.m.RED_FLAG_BANNER, body
        race = body["race"]
        assert race["crash_question"] == {"crash": 1, "by": "race_control:dave", "at": race["crash_question"]["at"],
                                          "mode": "keep"} and race["red_flag"] is None, \
            f"the RC press after a box exit raises the banner and asks: {race['crash_question']}"
        assert post(rc + desk, "dave", choice="later", crash=1)[0] == 400, "the choice is new or repeat"
        assert post(rc + desk, "dave", choice="repeat", crash="1")[0] == 400, "the crash is a whole number"
        st, body = post("/console" + desk, "bob", choice="repeat", crash=1)
        assert st == 200 and body["race"]["red_flag"] and body["race"]["crash_question"] is None, body
        audit = _audit_of(srv)
        assert (audit[-1]["action"], audit[-1]["who"], audit[-1]["crash"]) == ("red_flag", "director:bob", "repeat"), \
            audit[-1]
        st, body = post(rc + desk, "dave", choice="new", crash=1)
        assert st == 409 and body["error"] == "the crash question is already answered", (st, body)
        assert _audit_of(srv) == audit and srv.race_svc.standings()["restart"]["crash"] == 1, \
            "a second answer changes nothing"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_both_desks_pick_the_restart_point_and_a_missing_recording_is_503():
    srv, post, _setup = _crash_desk()
    route = "/drivers/race/restart-point"
    try:
        st, body = post("/console/race-control" + route, "dave", time=1030.0, crash=1)
        assert st == 200 and body["race"]["restart"]["point"] is not None, body
        audit = _audit_of(srv)
        assert (audit[-1]["action"], audit[-1]["who"]) == ("restart_point", "race_control:dave"), audit[-1]
        for bad in ({"time": "soon", "crash": 1}, {"time": 1030.0, "crash": "1"}, {"time": 1030.0, "crash": 2}):
            assert post("/console" + route, "bob", **bad)[0] == 400, bad
        assert _audit_of(srv) == audit, "a refused pick is not audited"

        def broken(_t):
            raise RuntimeError("recording unavailable")
        srv.race_svc.recording_at = broken
        st, body = post("/console" + route, "bob", time=1030.0, crash=1)
        assert (st, body["error"]) == (503, "recording unavailable"), (st, body)
    finally:
        srv.shutdown()


def t_a_restart_order_on_an_old_revision_is_409_and_keeps_the_other_desks_order():
    srv, post, _setup = _crash_desk()
    route = "/drivers/race/restart-order"
    try:
        restart = srv.race_svc.standings()["restart"]
        order = [p["entry"] for p in restart["places"]]
        swapped = [order[1], order[0]] + order[2:]
        assert post("/console" + route, "bob", order=swapped, rev=restart["rev"])[0] == 400, "the order names its crash"
        st, body = post("/console" + route, "bob", order=swapped, rev=restart["rev"], crash=restart["crash"] + 1)
        assert (st, body["error"]) == (409, "that crash is not the red flag on now"), (st, body)
        st, body = post("/console" + route, "bob", order=swapped, rev=restart["rev"], crash=restart["crash"])
        assert st == 200 and [p["entry"] for p in body["race"]["restart"]["places"]] == swapped, body
        audit = _audit_of(srv)
        assert (audit[-1]["action"], audit[-1]["who"]) == ("restart_order", "director:bob"), audit[-1]
        st, body = post("/console/race-control" + route, "dave", order=order, rev=restart["rev"], crash=restart["crash"])
        assert st == 409 and body["error"] == "the restart order changed meanwhile", (st, body)
        assert [p["entry"] for p in srv.race_svc.standings()["restart"]["places"]] == swapped \
            and _audit_of(srv) == audit, "the order stays as the other desk set it"
        rev = srv.race_svc.standings()["restart"]["rev"]
        for bad in ({"order": "A,B,C", "rev": rev}, {"order": order[:1], "rev": rev}, {"order": order, "rev": "1"}):
            bad["crash"] = restart["crash"]
            assert post("/console/race-control" + route, "dave", **bad)[0] == 400, bad
        st, body = post("/console/race-control" + route, "dave", order=order, rev=rev, crash=restart["crash"])
        assert st == 200 and _audit_of(srv)[-1]["who"] == "race_control:dave", (st, body)
    finally:
        srv.shutdown()


def t_both_desks_choose_the_restart_stint_with_their_identity():
    srv, post, _setup = _crash_desk()
    route = "/drivers/race/restart-stint"
    try:
        crash = srv.race_svc.standings()["restart"]["crash"]
        for bad in ({"next": "yes", "crash": crash}, {"next": True}, {"next": False, "crash": crash + 1}):
            assert post("/console/race-control" + route, "dave", **bad)[0] == 400, bad
        st, body = post("/console/race-control" + route, "dave", next=True, crash=crash)
        assert (st, body.get("error")) == (400, "a single-lobby race restarts in its stint"), (st, body)
        audit = _audit_of(srv)
        st, body = post("/console" + route, "bob", next=False, crash=crash)
        assert st == 200 and body["race"]["restart"]["next"] is False, body
        assert (_audit_of(srv)[-1]["action"], _audit_of(srv)[-1]["who"]) == ("restart_stint", "director:bob")
        assert len(_audit_of(srv)) == len(audit) + 1, "a refused choice is not audited"
        st, _body = post("/console/race-control" + route, "dave", next=False, crash=crash)
        assert st == 200 and _audit_of(srv)[-1]["who"] == "race_control:dave"
    finally:
        srv.shutdown()


def t_both_desks_set_the_restart_tyres_and_decide_a_stop_with_their_identity():
    srv, post, _setup = _crash_desk()
    route = "/drivers/race/restart-tyres"
    try:
        crash = srv.race_svc.standings()["restart"]["crash"]
        for bad in ({"new": "no", "crash": crash}, {"new": False}, {"new": False, "crash": crash + 1}):
            assert post("/console/race-control" + route, "dave", **bad)[0] == 400, bad
        st, body = post("/console/race-control" + route, "dave", new=False, crash=crash)
        assert st == 200 and body["race"]["tyre_restart"] == {"crash": crash, "new": False}, (st, body)
        assert (_audit_of(srv)[-1]["action"], _audit_of(srv)[-1]["who"]) == ("restart_tyres", "race_control:dave")
        st, body = post("/console/drivers/race/tyre-set", "bob", entry="A", index=99, change=False)
        assert (st, body.get("error")) == (400, "no tyre set of that entry at that index"), (st, body)
        svc = srv.race_svc
        svc._tyres.observe([{"entry": "A", "tyre_log": [], "distance_m": 1.0}], True, {"A": "RM"}, True)
        st, body = post("/console/drivers/race/tyre-set", "bob", entry="A", index=0, change=False)
        assert (st, body.get("error")) == (400, "a start, lobby or restart set counts: name its compound"), (st, body)
        svc.set_compound("pit", "A", "RM")
        svc._tyres.observe([{"entry": "A", "tyre_log": ["box"], "distance_m": 1.0}], True, {"A": "RM"}, True)
        (stop,) = [p for p in svc.standings()["tyre_sets"]["A"]["pending"] if p["kind"] == "stop"]
        st, body = post("/console/race-control/drivers/race/tyre-set", "dave", entry="A", index=stop["index"],
                        change=True, code="RH")
        assert st == 200 and body["race"]["tyre_sets"]["A"]["text"] == "RM 1 · RH 1", (st, body)
        assert (_audit_of(srv)[-1]["action"], _audit_of(srv)[-1]["who"]) == ("tyre_set", "race_control:dave")
    finally:
        srv.shutdown()


def t_both_desks_end_the_race_under_the_red_flag_with_their_identity():
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, None, 0.0
    srv, post, setup = _crash_desk()
    route = "/drivers/race/red-flag-end"
    try:
        crash = srv.race_svc.standings()["restart"]["crash"]
        for bad in ({}, {"crash": "1"}, {"crash": crash + 1}):
            assert post("/console/race-control" + route, "dave", **bad)[0] == 400, bad
        audit = _audit_of(srv)
        st, body = post("/console/race-control" + route, "dave", crash=crash)
        assert st == 200 and body["race"]["state"] == "finished" and not body["race"]["red_flag"], (st, body)
        assert (_audit_of(srv)[-1]["action"], _audit_of(srv)[-1]["who"]) == ("red_flag_end", "race_control:dave")
        assert len(_audit_of(srv)) == len(audit) + 1, "the refused ends are not audited"
        st, body = post("/console" + route, "bob", crash=crash)
        assert (st, body.get("error")) == (400, "the race has finished"), (st, body)
        st, body = post("/console/drivers/race/red-flag", "bob")
        assert (st, body.get("error")) == (400, driver_race.RESULT_FROZEN), (st, body)
        audit = _audit_of(srv)
        st, body = post("/console/race-control/red-flag", "dave")
        assert (st, body.get("error")) == (409, driver_race.RESULT_FROZEN), (st, body)
        assert setup.banner == "" and _audit_of(srv) == audit, "the RC RED FLAG after the end raises no banner"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_both_desks_run_the_go_countdowns_with_their_identity():
    srv, post, _setup = _crash_desk()
    rc = "/console/race-control/drivers/race/"
    try:
        st, body = post(rc + "go-time", "dave", entry="B", seconds=6)
        row = next(r for r in body["race"]["go"]["rows"] if r["entry"] == "B")
        assert st == 200 and row["seconds"] == 6.0 and row["edited"], (st, body)
        for bad in ({"entry": "B", "seconds": "6"}, {"entry": "B", "seconds": -1}, {"seconds": 6}):
            assert post(rc + "go-time", "dave", **bad)[0] == 400, bad
        assert post(rc + "go-start", "dave")[0] == 400, "a start names a class or an entry"
        st, body = post("/console/drivers/race/go-start", "bob", **{"class": ""})
        assert st == 200 and all(r["state"] == "running" for r in body["race"]["go"]["rows"]), body
        assert post(rc + "go-start", "dave", **{"class": ""})[0] == 400, "nothing waits any more"
        st, body = post(rc + "go-given", "dave", entry="C")
        assert st == 200 and next(r for r in body["race"]["go"]["rows"] if r["entry"] == "C")["state"] == "given"
        audit = [(a["action"], a["who"]) for a in _audit_of(srv)[-3:]]
        assert audit == [("go_time", "race_control:dave"), ("go_start", "director:bob"),
                         ("go_given", "race_control:dave")], audit
        st, body = post(rc + "go-manual", "dave", entry="Z")
        row = next(r for r in body["race"]["go"]["rows"] if r["entry"] == "Z")
        assert st == 200 and row["noref"] and row["state"] == "pending", (st, body)
        assert post(rc + "go-manual", "dave", entry="C")[0] == 400, "a held car keeps its restart countdown"
        assert post(rc + "go-manual", "dave", entry="Z", on="yes")[0] == 400
        assert _audit_of(srv)[-1]["action"] == "go_manual" and _audit_of(srv)[-1]["who"] == "race_control:dave"
    finally:
        srv.shutdown()

def t_both_desks_record_and_withdraw_a_hand_dc_with_their_identity():
    srv, post, _setup = _crash_desk()
    rc = "/console/race-control/drivers/race/"
    try:
        for bad in ({"entry": "B", "seconds": "5"}, {"entry": "B", "seconds": -1}, {"seconds": 0},
                    {"entry": "Nobody"}):
            assert post(rc + "dc", "dave", **bad)[0] == 400, bad
        st, body = post(rc + "dc", "dave", entry="B", seconds=5)
        assert st == 200 and next(r for r in body["race"]["entries"] if r["entry"] == "B"), (st, body)
        assert isinstance(body["race"]["dc_event"], int), f"the desk tells a recorded DC from a stopped estimate: {body}"
        last = _audit_of(srv)[-1]
        assert (last["action"], last["who"], last["entry"], last["seconds"]) == \
            ("dc_hand", "race_control:dave", "B", 5.0), last
        ev = next(e for e in srv.race_svc.recording_status()["events"] if e.get("hand"))
        assert ev["decided_by"] == "race_control:dave" and ev["entry"] == "B", ev
        st, body = post("/console/drivers/race/dc", "bob", entry="B")
        assert (st, body.get("error")) == (400, "that car's DC is already confirmed"), (st, body)
        st, body = post("/console/drivers/race/recording/event", "bob", id=ev["id"], decision="dismiss")
        assert st == 200 and body["event"]["withdrawn_by"] == "director:bob", (st, body)
        assert post("/console/drivers/race/dc", "alice", entry="B")[0] == 403, "a commentator records no DC"

        def broken(*_a):
            raise RuntimeError("recording unavailable")
        srv.race_svc.hand_dc = broken
        assert post(rc + "dc", "dave", entry="B")[0] == 503, "a missing recording is a 503"
    finally:
        srv.shutdown()


def t_both_desks_resolve_a_driver_change_hiccup_with_their_identity():
    import test_driver_race as tdr
    svc, _feed, _cars, _path, _league = tdr._hiccup_service()
    srv = g._serve(driver_race_svc=svc, setup_ctl=_Setup(), hud_source=None)
    srv.race_svc = svc
    port = srv.server_address[1]

    def post(path, tok, **body):
        st, text, _h = _req(port, f"{path}?t={g._tok(tok)}", json.dumps(body).encode(),
                            {"Content-Type": "application/json"})
        return st, json.loads(text)
    rc = "/console/race-control/drivers/race/"
    try:
        st, body = post(rc + "estimate", "dave", entry="A", ref="B", seconds=2.0)
        assert st == 200 and next(r for r in body["race"]["entries"] if r["entry"] == "A")["correction_m"] < 0, \
            (st, body)
        last = _audit_of(srv)[-1]
        assert (last["action"], last["who"], last["ref"], last["reason"], last["held_gap"]) == \
            ("correct", "race_control:dave", "B", "2 s behind B", True), last
        for bad in ({"entry": "B", "ref": "A", "seconds": "2"}, {"entry": "B", "ref": "B", "seconds": 1}):
            assert post(rc + "estimate", "dave", **bad)[0] == 400, bad
        assert post(rc + "change", "dave", entry="A", conn="a2", anchor="soon")[0] == 400
        st, body = post("/console/drivers/race/early-exit-dismiss", "bob", entry="B")
        assert (st, body.get("error")) == (400, "that team has no early box exit to decide"), (st, body)
        st, body = post(rc + "change", "dave", entry="A", conn="a2", anchor="exit")
        row = next(r for r in body["race"]["entries"] if r["entry"] == "A")
        assert st == 200 and row["driver"] == "Lea" and row["early_exit"] is None and row["correction_m"] == 0, (st, body)
        change, removed = _audit_of(srv)[-2:]
        assert (change["action"], change["who"], change["anchor"]) == ("change", "race_control:dave", "exit"), change
        assert (removed["action"], removed["who"], removed["held_gap"]) == ("correct", "race_control:dave", False), \
            removed
        assert post("/console/drivers/race/early-exit-dismiss", "alice", entry="A")[0] == 403
        st, body = post(rc + "session-doubt", "dave", entry="A", new=False)
        assert (st, body.get("error")) == (400, "that team has no session change to decide"), (st, body)
        assert post("/console/drivers/race/session-doubt", "alice", entry="A", new=False)[0] == 403
    finally:
        srv.shutdown()
    svc, _feed, _cars, _path, _league = tdr._hiccup_service()
    srv = g._serve(driver_race_svc=svc, setup_ctl=_Setup(), hud_source=_Hud())
    port = srv.server_address[1]
    try:
        for action, body in (("estimate", {"entry": "B", "ref": "A", "seconds": 1.0}),
                             ("early-exit-dismiss", {"entry": "A"}), ("session-doubt", {"entry": "A", "new": True})):
            assert post(rc + action, "dave", **body)[1].get("error") == "unknown entry", \
                f"{action} names roster entries only"
    finally:
        srv.shutdown()

def t_a_recorder_failure_outside_the_pick_is_no_503():
    srv, post, _setup = _crash_desk()

    def broken(_who):
        raise RuntimeError("recording unavailable")
    srv.race_svc.release = broken
    try:
        try:
            st = post("/console/drivers/race/release", "bob")[0]
        except Exception:  # noqa: BLE001
            st = None    # the handler dropped the request
        assert st != 503, "only the pick reports a missing recording as 503"
    finally:
        srv.shutdown()

def t_a_refused_race_hold_still_raises_the_cover_and_says_why():
    obs, hdr = _CoverObs(up=False), {"Content-Type": "application/json"}
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, obs, 0.0
    srv, port, _path, _hub = _serve()

    def waits(_who, mode=None):
        raise ValueError("the red flag of the relay restart waits for the track's line")
    srv.race_svc.red_flag = waits
    try:
        st, text, _h = _req(port, f"/console/race-control/red-flag?t={g._tok('dave')}",
                            json.dumps({"on": True}).encode(), hdr)
        body = json.loads(text)
        assert st == 200 and obs.up and body["race"] is None, (st, body)
        assert body["race_error"] == "the red flag of the relay restart waits for the track's line", body
        st, text, _h = _req(port, "/drivers/race/red-flag", b"{}", hdr)
        assert st == 400 and "waits for the track's line" in json.loads(text)["error"], (st, text)
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        srv.shutdown()


def t_restart_released_after_a_relay_restart_lowers_what_race_control_raised():
    obs, hdr, setup = _CoverObs(up=False), {"Content-Type": "application/json"}, _Setup()
    setup.banner = setup.polled = "Driver Swaps"
    orig_obs, orig_min, g.m._obs_ws, g.m.RED_FLAG_MIN_S = g.m._obs_ws, g.m.RED_FLAG_MIN_S, obs, 0.0
    srv, port, path, _hub = _serve(setup_ctl=setup)
    race_path = srv.race_svc._path
    servers = [srv]

    def relay_restart():
        from test_race_distance import TRACE
        race = driver_race.Service(race_path, pick=lambda: {"id": "t"}, trace_for=lambda _i: TRACE,
                                   multi_lobby=lambda: False)
        again = g._serve(driver_race_svc=race, setup_ctl=setup, hud_source=_Hud(), driver_invite_path=path)
        servers.append(again)
        return again, again.server_address[1]
    flag = lambda port, on: json.loads(_req(port, f"/console/race-control/red-flag?t={g._tok('dave')}",
                                            json.dumps({"on": on}).encode(), hdr)[1])
    try:
        flag(port, True)
        assert obs.up and setup.banner == g.m.RED_FLAG_BANNER
        again, port2 = relay_restart()
        assert again.relay.rc_red_flag_raised and again.relay.rc_red_flag_banner, "the desk's claim came back"
        body = flag(port2, False)
        assert not obs.up and setup.banner == "Driver Swaps" and body["banner"] == "ok", \
            f"Restart released lowers the cover and brings back the banner after a relay restart: {body}"
        flag(port2, True)
        assert _req(port2, "/obs/source", json.dumps({"scene": "Stint", "source": "Standby Cover",
                                                      "on": True}).encode(), hdr)[0] == 200
        assert _req(port2, "/setup/set/racecontrol/Driver%20Swaps")[0] == 200
        third, port3 = relay_restart()
        assert not third.relay.rc_red_flag_raised and not third.relay.rc_red_flag_banner, \
            "a director's switch ended the claim, and that is saved too"
        flag(port3, False)
        assert obs.up and setup.banner == "Driver Swaps", "so the director's cover and banner stay"
    finally:
        g.m._obs_ws, g.m.RED_FLAG_MIN_S = orig_obs, orig_min
        for s in servers:
            s.shutdown()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
