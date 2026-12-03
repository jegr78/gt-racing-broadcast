#!/usr/bin/env python3
"""The program opacity check of a record run: the PNG reader, the comparison of the program
against a source alone, the `obs` role's `opaque` action on the simulated OBS, and its
program screenshot and check through the real OBS's mirror against the simulated OBS's
WebSocket.
Run: python3 tests/test_event_sim_opacity.py"""
import json
import os
import struct
import sys
import tempfile
import zlib
from types import SimpleNamespace

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SIM = os.path.join(ROOT, "tools", "event-sim")
for _p in (SIM, os.path.join(SIM, "fakes"), os.path.join(ROOT, "src", "scripts")):
    sys.path.insert(0, _p)
import obs_real  # noqa: E402
import obs_sim  # noqa: E402
import obs_state  # noqa: E402
import obs_ws  # noqa: E402
import opacity  # noqa: E402
import roles  # noqa: E402

REG = roles.default_registry()
COLLECTION = os.path.join(ROOT, "src", "obs", "GT_Racing_Endurance.json")
LT = "Live Timing"


def _collection():
    with open(COLLECTION, encoding="utf-8") as fh:
        return json.load(fh)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    return a if pa <= pb and pa <= pc else b if pb <= pc else c


def _png(pixels, w, h, colour=6, filters=(0,)):
    """A PNG of `pixels` (rgba rows top down), colour type 6 (RGBA) or 2 (RGB), each row
    written with the next filter of `filters` in turn, as an adaptive writer does."""
    bpp = 4 if colour == 6 else 3
    rows = [bytes(v for x in range(w) for v in pixels[(y * w + x) * 4:(y * w + x) * 4 + bpp]) for y in range(h)]
    raw, prev = bytearray(), bytes(w * bpp)
    for y, row in enumerate(rows):
        kind = filters[y % len(filters)]
        out = bytearray()
        for i, v in enumerate(row):
            left = row[i - bpp] if i >= bpp else 0
            up, up_left = prev[i], prev[i - bpp] if i >= bpp else 0
            pred = (0, left, up, (left + up) >> 1, _paeth(left, up, up_left))[kind]
            out.append((v - pred) & 0xFF)
        raw += bytes([kind]) + out
        prev = row

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body) & 0xFFFFFFFF)
    return (opacity.PNG_MAGIC + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, colour, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


def _pattern(w, h, alpha=lambda x, y: 255):
    return bytes(v for y in range(h) for x in range(w)
                 for v in ((x * 37 + y) % 256, (y * 53) % 256, (x * y) % 256, alpha(x, y)))


def _flat(w, h, rgba):
    return bytes(rgba) * (w * h), w, h


def t_png_reads_every_filter_and_both_colour_types():
    w, h = 9, 6
    pixels = _pattern(w, h, alpha=lambda x, y: (x * 29) % 256)
    for kind in range(5):
        got = opacity.png_rgba(_png(pixels, w, h, 6, (kind,)))
        assert got == (pixels, w, h), f"filter {kind} of an RGBA picture reads back exactly"
    mixed = opacity.png_rgba(_png(pixels, w, h, 6, (4, 1, 2, 3, 0)))
    assert mixed == (pixels, w, h), "a picture with a different filter on each row reads back exactly"
    opaque = bytes(v if i % 4 != 3 else 255 for i, v in enumerate(pixels))
    for kind in range(5):
        assert opacity.png_rgba(_png(pixels, w, h, 2, (kind,))) == (opaque, w, h), \
            f"an RGB picture (filter {kind}) reads as opaque"


def t_png_refuses_what_it_cannot_read():
    w, h = 4, 3
    good = _png(_pattern(w, h), w, h)
    sixteen = good.replace(struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0), struct.pack(">IIBBBBB", w, h, 16, 6, 0, 0, 0))
    for bad, why in ((b"BM...", "not a PNG"), (good[:40], "cut"), (sixteen, "16 bit")):
        try:
            opacity.png_rgba(bad)
        except ValueError:
            continue
        raise AssertionError(f"{why}: refused, not read as noise")


def t_the_simulated_obs_screenshot_reads_as_its_picture():
    state = obs_state.ObsState(_collection())
    image, fmt = state.screenshot("Stint", opacity.WIDTH)
    rgba, w, h = opacity.png_rgba(image)
    assert fmt == "png" and (w, h) == (640, 360) and len(rgba) == w * h * 4, (fmt, w, h)


def t_an_opaque_source_matches_the_program_and_a_see_through_one_fails():
    w, h = 40, 30
    points = opacity.grid_points(*opacity.GRID)
    table = _flat(w, h, (20, 24, 30, 255))
    assert opacity.compare(table, table, points)[0] == [], "the program shows the source itself"
    below = _flat(w, h, (200, 40, 40, 255))
    clear = _flat(w, h, (0, 0, 0, 0))
    fails, _, least = opacity.compare(below, clear, points)
    assert len(fails) == len(points) and {f["why"] for f in fails} == {"see-through"} and least == 0, \
        "a source whose own picture is transparent lets the picture below show through"
    dark_below = _flat(w, h, (0, 0, 0, 255))
    fails, worst, _ = opacity.compare(dark_below, clear, points)
    assert fails and worst == 0, "the alpha tells even over a black picture, where the colours agree"
    near = _flat(w, h, (20 + opacity.TOLERANCE, 24, 30, 255))
    assert opacity.compare(near, table, points)[0] == [], "scaling noise within the tolerance is the same picture"
    off = _flat(w, h, (21 + opacity.TOLERANCE, 24, 30, 255))
    fails = opacity.compare(off, table, points)[0]
    assert len(fails) == len(points) and fails[0]["why"] == "differs", "beyond the tolerance it differs"


def t_only_the_sample_points_count():
    w, h = 40, 30
    alone = _flat(w, h, (10, 10, 10, 255))
    rgba = bytearray(alone[0])
    for y in range(h):
        for x in range(w // 2):
            rgba[(y * w + x) * 4:(y * w + x) * 4 + 3] = b"\xff\xff\xff"
    program = (bytes(rgba), w, h)
    assert opacity.compare(program, alone, [[0.75, 0.5]])[0] == [], "a layer above elsewhere does not count"
    fails = opacity.compare(program, alone, [[0.25, 0.5], [0.75, 0.5]])[0]
    assert [f["point"] for f in fails] == [[0.25, 0.5]], fails
    try:
        opacity.compare(program, _flat(w, h + 1, (10, 10, 10, 255)), [[0.5, 0.5]])
    except ValueError as exc:
        assert "size" in str(exc), exc
    else:
        raise AssertionError("pictures of different sizes are never compared")


def t_points_and_grids_are_fractions_inside_the_picture():
    pts = opacity.grid_points(4, 3)
    assert len(pts) == 12 and all(0 < v < 1 for p in pts for v in p), pts
    assert min(p[1] for p in pts) > 1 / 8, "clear of the simulated OBS's title bar over the top eighth"
    for bad in ([], [[0, 0.5]], [[0.5]], [[0.5, 1.2]], "x", [[True, 0.5]]):
        try:
            opacity.check_points(bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} is no list of points")
    for bad in ((0, 3), (3, 17), (2.5, 2)):
        try:
            opacity.grid_points(*bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad!r} is no grid")


def _role(state, out_dir=""):
    ctx = SimpleNamespace(obs=SimpleNamespace(state=state), out_dir=out_dir)
    return REG["obs"](ctx, "obs")


def _show(state, source, on=True, scene="Stint"):
    item = state.request("GetSceneItemId", {"sceneName": scene, "sourceName": source})["sceneItemId"]
    state.request("SetSceneItemEnabled", {"sceneName": scene, "sceneItemId": item, "sceneItemEnabled": on})


def t_opaque_passes_a_shown_full_screen_source_on_the_simulated_obs():
    state = obs_state.ObsState(_collection(), scene="Stint")
    _show(state, LT)
    got = _role(state).do("opaque", {"source": LT, "wait": 0})
    assert got["source"] == LT and got["scene"] == "Stint" and got["points"] == 12 and got["least_alpha"] == 255, got
    _show(state, "Standby Cover")
    cover = _role(state).do("opaque", {"source": "Standby Cover", "points": [[0.5, 0.5]], "wait": 0})
    assert cover["points"] == 1, cover


def t_opaque_fails_where_the_feed_shows_through_and_keeps_both_pictures():
    state = obs_state.ObsState(_collection(), scene="Stint", opaque=[n for n in obs_state.OPAQUE_DEFAULT if n != LT])
    _show(state, LT)
    with tempfile.TemporaryDirectory() as out:
        try:
            _role(state, out).do("opaque", {"source": LT, "wait": 0})
        except roles.StepError as exc:
            text = str(exc)
        else:
            raise AssertionError("a source the program does not paint over the feed must fail")
        assert "shows through at 12 of 12 points" in text and "differs" in text, text
        kept = sorted(os.listdir(os.path.join(out, "shots")))
        assert kept == ["opaque-Live_Timing-program.png", "opaque-Live_Timing-source.png"], kept
        assert f"shots/{kept[0]}" in text, "the error names the pictures it kept"


def t_opaque_needs_the_source_shown_in_the_program_scene():
    state = obs_state.ObsState(_collection(), scene="Stint")
    for args, says in (({"source": LT, "wait": 0}, "not shown in the program scene 'Stint'"),
                       ({"source": "Intermission Background", "wait": 0}, "has no item of it"),
                       ({"wait": 0}, "needs args.source"),
                       ({"source": LT, "grid": [0, 2], "wait": 0}, "a grid is"),
                       ({"source": LT, "tolerance": "x", "wait": 0}, "opaque: could not convert"),
                       ({"source": LT, "wait": "soon"}, "opaque: could not convert")):
        try:
            _role(state).do("opaque", args)
        except roles.StepError as exc:
            assert says in str(exc), f"{args}: {exc}"
        else:
            raise AssertionError(f"{args}: refused")


class _Session:
    """The simulated OBS's WebSocket as the real OBS's mirror asks it, logging each request."""

    def __init__(self, port):
        self.inner = obs_ws._open_session("127.0.0.1", port, "", 5)
        self.log = []

    def request(self, kind, data):
        self.log.append((kind, dict(data)))
        return self.inner.request(kind, data)

    def close(self):
        self.inner.close()


def t_under_a_real_obs_the_shot_and_the_check_are_obs_s_own_pictures():
    sim = obs_sim.ObsSim(collection=_collection(), scene="Stint", grabber=None).start()
    session = _Session(sim.port)
    try:
        role = _role(obs_real.ObsMirror(_collection(), session))
        with tempfile.TemporaryDirectory() as out:
            path = os.path.join(out, "program.png")
            role.shot(path)
            with open(path, "rb") as fh:
                shot = fh.read()
        shots = [d for k, d in session.log if k == "GetSourceScreenshot"]
        assert shots == [{"sourceName": "Stint", "imageFormat": "png", "imageWidth": 1280}], \
            f"the obs role's shot is OBS's picture of its program scene: {shots}"
        assert shot == sim.state.screenshot("Stint", 1280)[0], "the shot is the picture OBS answered"
        _show(sim.state, LT)
        session.log.clear()
        got = role.do("opaque", {"source": LT, "wait": 0})
        assert got["scene"] == "Stint", got
        asked = [(k, d.get("sourceName")) for k, d in session.log if k in ("GetCurrentProgramScene", "GetSourceScreenshot")]
        assert asked[0][0] == "GetCurrentProgramScene" and asked[1:] == [("GetSourceScreenshot", "Stint"),
                                                                          ("GetSourceScreenshot", LT)], \
            f"the check reads OBS afresh, then the program and the source alone: {asked}"
    finally:
        session.close()
        sim.stop()


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
