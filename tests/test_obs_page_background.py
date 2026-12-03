#!/usr/bin/env python3
"""Pages that OBS shows as browser sources keep their background off `body`: an OBS
browser source's default custom CSS sets the body background transparent, so a page
that must cover what lies below paints `html`.
Run: python3 tests/test_obs_page_background.py"""
import os, re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OBS_PAGES = ("hud.html", "splitscreen.html", "intermission.html", "drivers.html", "live-timing.html")
CLEAR = re.compile(r"^(transparent|none|rgba\([^)]*,\s*0(\.0+)?\s*\))$", re.I)


def body_backgrounds(page):
    """[(selector, value)] of the rules that paint a visible background on body without html."""
    out = []
    for style in re.findall(r"<style[^>]*>(.*?)</style>", page, re.S | re.I):
        style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)
        for selector, block in re.findall(r"([^{}]+)\{([^{}]*)\}", style):
            names = {s.strip() for s in selector.split(",")}
            if "body" not in names or "html" in names:
                continue
            for prop, value in re.findall(r"(background(?:-color)?)\s*:\s*([^;]+)", block):
                if not CLEAR.match(value.strip().split()[0] if prop == "background" else value.strip()):
                    out.append((selector.strip(), value.strip()))
    return out


def t_a_body_background_is_found_and_html_or_transparent_is_not():
    assert body_backgrounds("<style>body { background: var(--bg); }</style>") == [("body", "var(--bg)")]
    assert body_backgrounds("<style>body{background-color:#000}</style>") == [("body", "#000")]
    assert body_backgrounds("<style>html, body { background: #06080b; }</style>") == [], \
        "html carries the same background, which OBS's CSS leaves alone"
    assert body_backgrounds("<style>html { background: #000; } body { margin: 0; }</style>") == []
    assert body_backgrounds("<style>body { background: transparent; }</style>") == []
    assert body_backgrounds("<style>body { background-color: rgba(0, 0, 0, 0); }</style>") == []
    assert body_backgrounds("<style>/* body { background: red; } */</style>") == []


def t_no_obs_page_paints_its_background_on_body_alone():
    for name in OBS_PAGES:
        with open(os.path.join(ROOT, "src", "obs", name), encoding="utf-8") as fh:
            found = body_backgrounds(fh.read())
        assert found == [], f"{name}: OBS clears a body background, paint html instead: {found}"


def t_every_page_the_relay_serves_to_obs_is_checked():
    with open(os.path.join(ROOT, "src", "relay", "racecast-feeds.py"), encoding="utf-8") as fh:
        relay = fh.read()
    paths = re.search(r"OBS_PAGE_PATHS = \(([^)]*)\)", relay).group(1)
    pages = {p.split("/")[1] for p in re.findall(r'"(/[^"]+)"', paths) if not p.endswith(".css")}
    assert {p + ".html" for p in pages} == set(OBS_PAGES), \
        f"a new OBS page joins OBS_PAGES: {sorted(pages)}"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("t_") and callable(fn):
            fn()
            print("ok", name)
    print("ALL PASS")
