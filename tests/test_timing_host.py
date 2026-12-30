#!/usr/bin/env python3
"""The timing host publish protocol helpers (#1161).
Run: python3 tests/test_timing_host.py"""
import json, os, re, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src", "scripts"))
import timing_host as th  # noqa: E402

LINK = "abcDEF123_-xyzABC456789"


def t_state_frame_embeds_body():
    frame = json.loads(th.state_frame(3, 1.5, b'{"v":1}', None))
    assert frame == {"t": "state", "seq": 3, "age_s": 1.5, "data": {"v": 1}, "fallback": None}, frame


def t_state_frame_carries_fallback():
    url = "https://host.example.ts.net/console/timing?l=" + LINK
    assert json.loads(th.state_frame(1, 0.0, b"{}", url))["fallback"] == url


def t_end_and_moved_frames():
    assert json.loads(th.end_frame()) == {"t": "end"}
    assert json.loads(th.moved_frame("https://x/y")) == {"t": "moved", "to": "https://x/y"}


def t_brand_frame_carries_the_png_as_base64():
    import base64
    frame = json.loads(th.brand_frame("bmw", b"\x89PNG\r\n\x1a\nxyz"))
    assert frame["t"] == "brand" and frame["key"] == "bmw", frame
    assert base64.b64decode(frame["png"]) == b"\x89PNG\r\n\x1a\nxyz", frame


def t_parse_host_frame_reads_ack():
    ack = th.parse_host_frame('{"t":"ack","seq":5,"viewers":12,"requests_today":40}')
    assert ack == {"t": "ack", "seq": 5, "viewers": 12, "requests_today": 40}, ack


def t_parse_host_frame_rejects_unknown():
    for text in ('{"t":"x"}', "not json", "[]", '{"t":"ack","seq":"5","viewers":1,"requests_today":1}',
                 '{"t":"ack","seq":true,"viewers":1,"requests_today":1}'):
        assert th.parse_host_frame(text) is None, text


def t_script_name_is_valid():
    for profile in ("ERF Endurance_2", "demo", "x" * 200, "Ünïcode league"):
        name = th.script_name(profile)
        assert re.fullmatch(r"racecast-timing-[a-z0-9-]{1,47}", name), (profile, name)
        assert not name.endswith("-"), name


def t_script_name_differs_per_profile():
    assert th.script_name("league-a") != th.script_name("league-b")


def t_urls():
    host = "https://racecast-timing-demo.example.workers.dev"
    assert th.publish_url(host, LINK) == \
        f"wss://racecast-timing-demo.example.workers.dev/t/{LINK}/publish?v=1"
    assert th.viewer_url(host + "/", LINK) == f"{host}/t/{LINK}"


def t_only_the_simulated_loopback_host_is_reached_without_tls():
    sim = {"RACECAST_SIM_TIMING_HOST_URL": "http://127.0.0.1:9", "RACECAST_SIM_TIMING_HOST_KEY": "k"}
    saved = {k: os.environ.pop(k, None) for k in (*sim, "RACECAST_SIMULATION")}
    try:
        os.environ.update(sim)
        assert th.publish_url("http://127.0.0.1:9", LINK).startswith("wss://"), "outside simulation always TLS"
        assert th.viewer_url("http://127.0.0.1:9", LINK).startswith("https://")
        os.environ["RACECAST_SIMULATION"] = "1"
        assert th.publish_url("http://127.0.0.1:9", LINK) == f"ws://127.0.0.1:9/t/{LINK}/publish?v=1"
        assert th.viewer_url("http://127.0.0.1:9", LINK) == f"http://127.0.0.1:9/t/{LINK}"
        assert th.publish_url("http://h.example.workers.dev", LINK).startswith("wss://"), "any other host keeps TLS"
    finally:
        for k, v in saved.items():
            os.environ.pop(k, None)
            if v is not None:
                os.environ[k] = v


def t_link_id_re_matches_generated_ids():
    import secrets
    for _ in range(50):
        assert th.LINK_ID_RE.fullmatch(secrets.token_urlsafe(18))
    assert not th.LINK_ID_RE.fullmatch("../x")
    assert not th.LINK_ID_RE.fullmatch("short")


def t_read_settings_needs_url_and_key():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, "profile.env")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("NAME=Demo\nTIMING_HOST_URL=https://h.example.workers.dev\n")
        assert th.read_settings(path) is None
        with open(path, "a", encoding="utf-8") as fh:
            fh.write('TIMING_HOST_PUBLISH_KEY="k1"\n')
        assert th.read_settings(path) == th.Settings("https://h.example.workers.dev", "k1")
        assert th.read_settings(os.path.join(td, "missing.env")) is None
        assert th.read_settings("") is None



def t_profile_env_parser_matches_the_cli():
    import config
    text = ('# league\n\nTIMING_HOST_URL = "https://h.example.workers.dev"\n'
            "TIMING_HOST_PUBLISH_KEY='abc=def'\nODD=\"half\n"
            "MIXED=\"'both'\"\nexport NAME=x\nNOVALUE\nEMPTY=\n")
    assert th._parse_env(text) == config.parse_env_text(text), \
        "the relay must read profile.env exactly like the CLI that writes and resolves it"


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn(); print("ok", name)
    print("ALL PASS")
