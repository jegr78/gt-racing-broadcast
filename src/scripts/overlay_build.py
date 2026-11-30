"""Pure overlay-layout compiler for the Control Center's visual overlay builder
(#114). Turns a layout model, per-slot position and style overrides, uploaded
fonts and a verbatim customCss escape hatch, into the override CSS the relay
already serves at /<page>/override.css. No I/O and no dependencies. Tests:
tests/test_overlay.py. Spec:
docs/superpowers/specs/2026-06-13-visual-overlay-builder-design.md.

The editable slots are NOT hardcoded here: extract_slots() reads the data-edit
markers from the base page (src/obs/hud.html), so the markup is the single source
of truth and a new marked element becomes editable automatically.
"""
from html import escape, unescape
import math
import re

# Font name and type whitelist, DUPLICATED from src/relay/racecast-feeds.py and
# pinned byte-identical by a cross-check in tests/test_overlay.py. Keep them in
# sync.
FONT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
FONT_CTYPES = {"woff2": "font/woff2", "woff": "font/woff",
               "ttf": "font/ttf", "otf": "font/otf"}
FONT_EXTS = tuple(FONT_CTYPES)

# Property key -> CSS property name. The single canonical map; the builder's live
# canvas applies the same standard properties inline, so nothing drifts.
_PX_PROPS = {
    "left": "left", "top": "top", "width": "width", "height": "height",
    "offsetRight": "margin-right", "offsetTop": "margin-top",
    "fontSize": "font-size", "borderWidth": "border-width",
    "teamNameMax": "--team-name-max", "teamNameMin": "--team-name-min",
    "fitMax": "--fit-max", "fitMin": "--fit-min",
    "padding": "padding", "borderRadius": "border-radius",
    "letterSpacing": "letter-spacing",
}
# Auto-fit bounds (team names, every text slot since #957). overlay-fit.js shrinks 1px per
# step from max, so a huge max would never finish; the page caps at the same FIT_SIZE_MAX.
_FIT_BOUND_PROPS = frozenset({"teamNameMax", "teamNameMin", "fitMax", "fitMin"})
FIT_SIZE_MAX = 500
_TEXT_PROPS = {"color": "color", "background": "background",
               "borderColor": "border-color", "borderStyle": "border-style"}
_ALIGN = {"left": "flex-start", "center": "center", "right": "flex-end"}
_VALIGN = {"top": "flex-start", "middle": "center", "bottom": "flex-end"}
_TEXT_TRANSFORM = {"none": "none", "uppercase": "uppercase",
                   "lowercase": "lowercase", "capitalize": "capitalize"}
_FONT_WEIGHT = {"normal": "normal", "bold": "bold"}
_FONT_STYLE = {"normal": "normal", "italic": "italic"}

# The default property set offered for a text slot with no data-edit-props attr.
DEFAULT_PROPS = ("left", "top", "width", "height", "fontSize",
                 "fontFamily", "color", "background", "align")

# Stable emit order within a slot rule, independent of dict insertion order.
PROP_ORDER = ("left", "top", "offsetRight", "offsetTop", "width", "height", "padding",
              "fontSize", "lineHeight", "letterSpacing",
              # slant (clip-path) emits after the border props and before the
              # text-sizing vars; shear rides with rotation in one transform.
              "borderWidth", "borderRadius", "slant",
              "teamNameMax", "teamNameMin", "fitMax", "fitMin", "fontFamily", "fontWeight",
              "fontStyle", "color", "background", "borderColor", "borderStyle",
              "align", "valign", "textTransform", "opacity",
              "rotation", "shear", "textShadow", "visible", "presentation",
              "showNumber", "showPercent", "barColor", "trackColor", "showBrands")

# Slot kinds: the single source for which properties a slot offers. extract_slots
# derives slot["props"] from the element's data-edit-kind. `text` is a strict
# superset of `box`, which covers a container or image (position, size, fill,
# border, opacity, rotation); text adds the type properties. Spec:
# docs/superpowers/specs/2026-06-15-overlay-builder-standard-properties-design.md.
KIND_BOX = ("left", "top", "width", "height", "padding",
            "background", "borderWidth", "borderStyle", "borderColor",
            "borderRadius", "slant", "opacity", "rotation", "shear", "visible")
# The auto-fit bounds (#957) belong to every text slot: --fit-max/--fit-min shrink a
# long text between them (src/ui/overlay-fit.js), unset keeps the fixed font size.
FIT_PROPS = ("fitMax", "fitMin")
KIND_TEXT = KIND_BOX + ("fontSize", "lineHeight", "letterSpacing",
                        "fontFamily", "fontWeight", "fontStyle", "color",
                        "align", "valign", "textTransform", "textShadow") + FIT_PROPS
KIND_PROPS = {"text": KIND_TEXT, "box": KIND_BOX}
# A slot that names its own fit pair keeps it instead of the generic one, so it never
# shows two competing max/min controls. The team names (#136) predate the generic
# pair; their page CSS feeds --team-name-max/min into --fit-max/min.
FIT_ALIASES = ("teamNameMax", "teamNameMin")

# A structured value must never close the rule or inject extra CSS; the only
# verbatim path is customCss. Reject anything carrying CSS-structural characters,
# and quotes or backslashes, which would open a string that swallows the rule.
_UNSAFE_VALUE = re.compile(r"[;{}<>\"'\\]|/\*|\*/")
# A value that uses var() must be exactly one reference to a custom property, with
# at most a hex, keyword or rgb()/rgba() fallback.
_VAR_VALUE = re.compile(r"var\(\s*--[A-Za-z0-9_-]+\s*(?:,\s*(?:#[0-9A-Fa-f]{3,8}|[A-Za-z]+"
                        r"|rgba?\([0-9.%\s,/]+\))\s*)?\)")

# Sample content for the same-origin builder canvas, so the operator positions
# slots against realistic text. Each team is four slots (#136): number, name and
# brand carry text, the logo is an image. An image slot, the round flag or a team
# logo, carries a {"flag"/"brand": key} entry so the offline canvas previews it
# from bundled src/assets/, served at /api/overlay/asset/{flags,brands}/<key>.
SAMPLE = {
    "intermission": {"ichat": "RaceFan: Welcome back!\nPitWall: Ready for the next stint"},
    "hud": {
        "stint": "STINT 3", "session": "Race",
        "streamer": "twitch.tv/commentary",
        "round-top": "Round 4", "round-country": "Belgium",
        "team1-num": "7", "team1-name": "Team Redline", "team1-brand": "BMW",
        "team1-quali": "1:38.973",
        "team2-num": "23", "team2-name": "Apex Racing", "team2-brand": "Porsche",
        "team2-quali": "1:39.104",
        "team3-num": "99", "team3-name": "Night Shift Motorsport", "team3-brand": "Ferrari",
        "team3-quali": "1:40.512",
        "race-control": "FCY: Full Course Yellow",
        "race-engineer": "Fuel 15.0 litres, usable range 5.0 laps. Comparable pace is stable.",
        "coach": ("Personal lap consistency: Consider repeating the same approach over "
                  "several suitable laps before making another change."),
        "clock": "1:23:45",
        "pov-name": "John Doe",
        "flag-status": "Safety Car",
        "tele-delta": "-0.42s",
        "tele-pred-lbl": "PRED. LAP",
        "tele-pred": "1:35.812",
        "tele-fuel-lbl": "FUEL",
        "tele-fuel": "42.0L\n12.0 laps\n2.8/lap · 33:36",
        "tele-top-lbl": "TOP SPEED",
        "tele-top": "291 km/h",
        "tele-clock": "18:10:38",
        "tele-avg-lbl": "AVG LAP",
        "tele-avg": "1:36.205",
        "tele-dist-lbl": "DISTANCE",
        "tele-dist": "1234.5 km",
        "tele-car": "Alfa Romeo 155 2.5 V6 TI '93",
        # The stream chat is a message list; one "user: text" line per message.
        "chat": ("SpeedFan: What a start!\n"
                 "PitWall: Box this lap for fresh softs\n"
                 "Marco_R: That overtake into turn 1 was clean\n"
                 "lena.gt: Tyre temps look good, pace holding up nicely"),
        "round-flag": {"flag": "belgium"},
        "team1-logo": {"brand": "bmw"},
        "team2-logo": {"brand": "porsche"},
        "team3-logo": {"brand": "ferrari"},
    },
}

# Flag states offered in the builder's session-only preview picker. Each entry is
# {state, label}: `state` is the #flag-status[data-state="..."] CSS hook in
# src/obs/hud.html, which the canvas sets to preview the colour, and `label` is the
# banner text. Every `state` MUST exist as a data-state rule in hud.html;
# tests/test_overlay.py guards the drift.
FLAG_PRESETS = (
    {"state": "green-flag", "label": "Green Flag"},
    {"state": "yellow-flag", "label": "Yellow Flag"},
    {"state": "double-yellow", "label": "Double Yellow"},
    {"state": "safety-car", "label": "Safety Car"},
    {"state": "virtual-safety-car", "label": "Virtual Safety Car"},
    {"state": "full-course-yellow", "label": "Full Course Yellow"},
    {"state": "code-60", "label": "Code 60"},
    {"state": "red-flag", "label": "Red Flag"},
    {"state": "checkered-flag", "label": "Checkered Flag"},
)

# Curated free Google Fonts offered in the builder. Self-hosted on pick: the
# .woff2 is downloaded once into overlay/fonts/, so the live overlay stays offline
# and the canvas can preview it. Condensed and display families lead the list.
GOOGLE_FONTS = (
    "Oswald", "Teko", "Rajdhani", "Saira", "Saira Condensed", "Barlow",
    "Barlow Condensed", "Anton", "Bebas Neue", "Montserrat", "Roboto",
    "Roboto Condensed", "Inter", "Poppins", "Orbitron", "Exo 2",
    "Titillium Web", "Archivo", "Archivo Narrow", "Chakra Petch",
    "Russo One", "Michroma",
)


def font_family(filename):
    """The @font-face family name for an uploaded font: its file stem."""
    return filename.rsplit(".", 1)[0]


def google_font_filename(name):
    """Local filename for a self-hosted Google font: spaces and punctuation
    stripped plus .woff2, since FONT_NAME_RE forbids spaces. The CSS family is
    font_family() of it, so 'Saira Condensed' -> 'SairaCondensed.woff2'."""
    return re.sub(r"[^A-Za-z0-9]", "", name) + ".woff2"


# A plausible Google font family name: letters, digits and single spaces, 1 to 50
# long, no leading or trailing space. This is the gate for fetching ANY Google font,
# since the curated GOOGLE_FONTS is only the UI quick-pick. With the fixed
# googleapis host and the gstatic-only woff2 check it keeps the fetch SSRF-safe.
GOOGLE_FONT_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9 ]{0,48}[A-Za-z0-9])?$")
# A layout font name (library stem or Google family): nothing that can leave a CSS string.
LAYOUT_FONT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}$")


def font_name_ok(name):
    """True for a font name a layout may reference in bodyFont or a slot fontFamily."""
    return isinstance(name, str) and bool(LAYOUT_FONT_RE.match(name))


def drop_unsafe_fonts(layout):
    """The layout without a bodyFont or slot fontFamily that font_name_ok refuses."""
    if "bodyFont" in layout and not font_name_ok(layout["bodyFont"]):
        layout = {k: v for k, v in layout.items() if k != "bodyFont"}
    slots = layout.get("slots")
    if isinstance(slots, dict):
        layout = dict(layout, slots={sid: ({k: v for k, v in ov.items() if k != "fontFamily"}
                                           if isinstance(ov, dict) and "fontFamily" in ov
                                           and not font_name_ok(ov["fontFamily"]) else ov)
                                     for sid, ov in slots.items()})
    return layout


def is_google_font_name(name):
    """True for a syntactically valid Google font family name, with no host or
    path tricks."""
    return isinstance(name, str) and bool(GOOGLE_FONT_NAME_RE.match(name))


def google_font_css_url(name, weight=700):
    """The Google Fonts css2 URL for `name`. `weight` requests that weight, 700
    being the overlay's bold default; pass None to omit it and take the family's
    default face, the fallback for a display font with no 700, where a `:wght@700`
    request 400s. `name` is validated upstream as alphanumerics and spaces, so
    replacing a space with '+' is already URL-safe."""
    spec = (":wght@%d" % weight) if weight else ""
    return ("https://fonts.googleapis.com/css2?family="
            + name.strip().replace(" ", "+") + spec + "&display=swap")


def google_font_cuts_url(name):
    """The css2 URL requesting the four overlay cuts, regular, bold, italic and
    bold-italic, as the named-instance set `ital,wght@0,400;0,700;1,400;1,700`.
    This form NEVER errors: Google returns exactly the cuts the family has, and a
    family with no italic simply omits those blocks."""
    return ("https://fonts.googleapis.com/css2?family="
            + name.strip().replace(" ", "+")
            + ":ital,wght@0,400;0,700;1,400;1,700&display=swap")


def google_font_cut_filename(name, style, weight):
    """Deterministic self-host filename for one downloaded Google cut:
    `<Stem>.woff2` for regular, `<Stem>-Bold.woff2` for 700, `<Stem>-Italic.woff2`
    for italic 400 and `<Stem>-BoldItalic.woff2` for italic 700. The suffix is what
    font_cut() and _font_faces() group back together under the base family."""
    stem = re.sub(r"[^A-Za-z0-9]", "", name)
    bold = str(weight) == "700"
    ital = style == "italic"
    suffix = ("-BoldItalic" if (bold and ital)
              else "-Italic" if ital else "-Bold" if bold else "")
    return stem + suffix + ".woff2"


def parse_google_font_cuts(css):
    """Map {(style, weight): gstatic-woff2-url} for the **latin** subset blocks of a
    css2 response, the blocks whose unicode-range includes U+0000-00FF. Other
    subsets are dropped: the overlay is latin-only and one file per cut keeps the
    self-host small. Only gstatic woff2 URLs are accepted."""
    out = {}
    for block in re.split(r"@font-face", css or "")[1:]:
        if "U+0000-00FF" not in block:                # latin subset only
            continue
        style = re.search(r"font-style:\s*(normal|italic)", block)
        weight = re.search(r"font-weight:\s*(\d+)", block)
        url = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.woff2)\)", block)
        if style and weight and url:
            out[(style.group(1), weight.group(1))] = url.group(1)
    return out


_GSTATIC_WOFF2_RE = re.compile(r"url\((https://fonts\.gstatic\.com/[^)]+\.woff2)\)")


def google_font_woff2_url(css):
    """The gstatic woff2 URL of a css2 response's latin block (U+0000-00FF). A
    response without subset blocks has one face, which is taken. None if no
    gstatic woff2 is present."""
    blocks = re.split(r"@font-face", css or "")[1:]
    for block in blocks:
        m = _GSTATIC_WOFF2_RE.search(block)
        if m and "U+0000-00FF" in block:
            return m.group(1)
    if not any("unicode-range" in b for b in blocks):
        m = _GSTATIC_WOFF2_RE.search(css or "")
        return m.group(1) if m else None
    return None


# Recognized cut suffixes on a self-hosted font file, longest first so
# "-BoldItalic" wins over "-Italic". Each maps to (font-style, font-weight).
_FONT_CUT_SUFFIXES = (
    ("-bolditalic", ("italic", "700")),
    ("-italic", ("italic", "1 1000")),
    ("-bold", ("normal", "700")),
)


def font_cut(filename):
    """For a self-hosted cut file, return (base_family, font-style, font-weight),
    or None for a plain base file with no recognized suffix, so a hyphenated family
    like 'My-Font' is NOT mis-split. The base cut uses a weight RANGE so a single
    variable roman renders true bold; -Bold and -BoldItalic pin the exact 700
    cut."""
    stem = font_family(filename)
    low = stem.lower()
    for suf, (style, weight) in _FONT_CUT_SUFFIXES:
        if low.endswith(suf) and len(stem) > len(suf):
            return (stem[:-len(suf)], style, weight)
    return None


def _good_font_name(name):
    """A syntactically valid, servable font filename: whitelisted name and a known
    extension."""
    return (isinstance(name, str) and bool(FONT_NAME_RE.match(name)) and "." in name
            and name.rsplit(".", 1)[1].lower() in FONT_EXTS)


def font_families(filenames):
    """Sorted unique family names a picker should offer. Cut siblings collapse onto
    their base family when the base is present, so 'NunitoSans-Italic' is not
    offered as a separate, unmatchable family. A lone sibling with no base stays
    selectable."""
    valid = [n for n in (filenames or []) if _good_font_name(n)]
    stems = {font_family(n) for n in valid}
    out = set()
    for n in valid:
        cut = font_cut(n)
        out.add(cut[0] if (cut and cut[0] in stems) else font_family(n))
    return sorted(out)


def empty_layout(page):
    """A fresh, no-override layout for `page`, preserving the base look."""
    return {"version": 1, "page": page, "slots": {}, "fonts": [], "customCss": ""}


def migrate_layout(page, existing_css):
    """First-use layout for a profile that already has a hand-written <page>.css.
    The CSS is preserved VERBATIM in customCss and never reverse-parsed, so nothing
    is lost, and the slot map starts empty for the operator to build on top."""
    layout = empty_layout(page)
    layout["customCss"] = existing_css or ""
    return layout


def extract_slots(html):
    """Editable slots from a base page's data-edit markers, in document order.
    Each is {id, label, props}. props is the KIND_PROPS set for the element's
    data-edit-kind, with any data-edit-props appended as extras; the explicit
    data-edit-props comma list when no kind is given, for back-compat; else
    DEFAULT_PROPS. Every text slot then gets the fit bounds (_with_fit). Markup
    can also declare data-edit-lock-aspect="true" as the editor's default lock.
    A DEFAULT_HIDDEN_SLOTS slot carries defaultHidden. It is the single source
    of truth, so there is no hardcoded slot list to drift."""
    slots = []
    css = _CSS_COMMENT_RE.sub("", base_style(html))
    for tag in re.finditer(r"<[^>]*\bdata-edit=\"[^\"]*\"[^>]*>", html):
        text = tag.group(0)
        mid = re.search(r"\bid=\"([^\"]+)\"", text)
        if not mid:
            continue
        label = unescape(re.search(r"\bdata-edit=\"([^\"]*)\"", text).group(1))
        mk = re.search(r"\bdata-edit-kind=\"([^\"]*)\"", text)
        mp = re.search(r"\bdata-edit-props=\"([^\"]*)\"", text)
        extras = [p.strip() for p in mp.group(1).split(",") if p.strip()] if mp else []
        if mk and mk.group(1) in KIND_PROPS:
            props = list(KIND_PROPS[mk.group(1)])
            props += [p for p in extras if p not in props]   # extras appended, de-duped
        elif extras:
            props = extras                                   # back-compat
        else:
            props = list(DEFAULT_PROPS)
        slot = {"id": mid.group(1), "label": label, "props": _with_fit(props)}
        if re.search(r'\bdata-edit-lock-aspect="true"', text):
            slot["lockAspect"] = True
        if slot["id"] in DEFAULT_HIDDEN_SLOTS:
            slot["defaultHidden"] = True    # the builder's Visible starts unchecked
        refs = {p: v for p, v in _variable_colours(css, slot["id"]).items() if p in slot["props"]}
        if refs:
            slot["vars"] = refs
        slots.append(slot)
    return slots


# Builder colour prop -> the declarations that set it on the slot itself.
_VAR_DECLS = {"color": ("color",), "background": ("background", "background-color"),
              "borderColor": ("border-color",)}
_DECL_RE = re.compile(r"(?<![\w-])([a-z-]+)\s*:\s*([^;]+)")


def _variable_colours(css, slot_id):
    """{prop: "var(--name)"} for the slot's colour props whose last declaration in a
    plain #id rule is a whole var() value. color falls back to an html/body rule, as
    the slot inherits it, when no #id rule declares one."""
    own, inherited = {}, {}
    for selectors, body in _top_level_rules(css):
        items = {s.strip() for s in selectors.split(",")}
        target = own if "#" + slot_id in items else inherited if items & {"html", "body"} else None
        if target is None:
            continue
        for name, value in _DECL_RE.findall(body):
            for prop, decls in _VAR_DECLS.items():
                if name.lower() in decls and (target is own or prop == "color"):
                    target[prop] = value.strip()
    merged = {**inherited, **own}
    return {p: v for p, v in merged.items() if _VAR_VALUE.fullmatch(v)}


def valid_aspect_settings(slot):
    """Validate editor-only aspect metadata; it never becomes a CSS declaration."""
    if not isinstance(slot, dict):
        return True  # The compiler already ignores non-object slot overrides.
    if "lockAspect" in slot and type(slot["lockAspect"]) is not bool:
        return False
    if "aspectRatio" not in slot:
        return True
    pair = slot["aspectRatio"]
    if not isinstance(pair, list) or len(pair) != 2:
        return False
    try:
        return (all(type(n) in (int, float) and math.isfinite(n) and n > 0 for n in pair)
                and math.isfinite(pair[0] / pair[1]) and pair[0] / pair[1] > 0)
    except (OverflowError, ZeroDivisionError):
        return False  # JSON integers can exceed the float range.


def _with_fit(props):
    """*props* with the generic fit pair on every text slot (one that offers a font
    size), whatever declared its props: a kind, an explicit list or the default. A
    slot carrying its own aliased pair (the team names) drops the generic one."""
    if any(p in props for p in FIT_ALIASES):
        return [p for p in props if p not in FIT_PROPS]
    if "fontSize" in props:
        return props + [p for p in FIT_PROPS if p not in props]
    return props


def base_style(html):
    """Contents of the base page's first <style> block, for the canvas, or ''."""
    m = re.search(r"<style[^>]*>(.*?)</style>", html, re.S)
    return m.group(1).strip() if m else ""


def base_body(html):
    """The static slot markup: the <body> content up to the first <script>, or
    </body>. It carries the slot elements the canvas renders, without page JS."""
    m = re.search(r"<body[^>]*>(.*?)(?:<script|</body>)", html, re.S)
    return m.group(1).strip() if m else ""


def canvas_logo(body, logo_url):
    """*body* with the league logo loaded from *logo_url* instead of the relay-only
    /hud/logo, and the timing tower's sample brand logos (``data-sample-brand``, no src
    on the live page) from the Control Center. Without a URL the src is empty, which hides
    the slot through its onerror like the live HUD does, without a request."""
    body = re.sub(r'data-sample-brand="([a-z0-9-]+)"', r'src="/api/overlay/asset/brands/\1"', body)
    return body.replace('src="/hud/logo"', f'src="{escape(logo_url or "", quote=True)}"')


# Overlay slot id -> the OBS scene item that slot's box drives, as scene plus
# source name. Only the overlay elements that map to a positioned OBS video source
# appear here: the POV picture-in-picture in endurance and the solo-mode webcam
# frame. Feed A and B are full-screen, and the clock, race control, flags and the
# telemetry panel are pure overlay with no OBS source behind them.
#
# `scene` is where the LIVE sync (SetSceneItemTransform via GetSceneItemId) targets
# the item; `solo_scene` replaces it for a solo collection. The optional `export_scene` scopes the setup-time bake's tree-walk to a
# single scene: the 'Solo Webcam' item is repositioned ONLY where it is embedded in
# 'Program', never in the standalone fullscreen 'Solo Webcam' scene or its device.
# POV omits it and bakes the whole tree, because 'Feed POV' may live in different
# scenes across collections and every instance should track the box.
OVERLAY_SLOT_OBS_SOURCES = {
    "pov":    {"scene": "Stint",   "source": "Feed POV", "solo_scene": "Program"},
    "webcam": {"scene": "Program", "source": "Solo Webcam", "export_scene": "Program"},
    "tyres-capture": {"scene": "Program", "source": "Solo Tyres/Fuel Capture",
                       "export_scene": "Program"},
}

SCENE_NAMES = {"intermission": "Intermission", "splitscreen": "Splitscreen"}

SCENE_SLOT_OBS_SOURCES = {
    "splitscreen": {"split-feed-a": "Feed A", "split-feed-b": "Feed B"},
    "intermission": {
        "intermission-webcam": "Solo Webcam",
        "intermission-capture": "Solo Capture",
    },
}


def scene_boxes(page, base_css, override_css):
    """Video bounds for one scene; scene-local slot ids cannot affect the HUD."""
    return {sid: {**box_from_css(base_css, sid), **box_from_css(override_css, sid)}
            for sid in SCENE_SLOT_OBS_SOURCES.get(page, {})
            if box_from_css(base_css, sid)}

def slot_scene(slot_id, solo):
    """The scene the live sync targets for *slot_id*; `solo_scene` overrides it in a
    solo collection."""
    tgt = OVERLAY_SLOT_OBS_SOURCES[slot_id]
    return tgt.get("solo_scene", tgt["scene"]) if solo else tgt["scene"]


# HUD slots that stay off unless the profile turns Visible on: the AI Race Engineer
# and AI Coach lines exist only in Solo POV, so hud.html hides them and only an
# explicit `visible: true` compiles the rule that shows them. extract_slots marks
# them `defaultHidden` so the builder's Visible toggle starts unchecked.
DEFAULT_HIDDEN_SLOTS = ("race-engineer", "coach")

# Slots whose OBS item visibility the profile CSS owns (#766): `display: none` on the
# slot hides the item, any other state shows it. Feed POV is deliberately absent: the
# director's live POV toggle (/pov/toggle, paused at relay start) owns its visibility.
VISIBILITY_SLOTS = ("webcam", "tyres-capture")

_CSS_COMMENT_RE = re.compile(r"/\*.*?(?:\*/|\Z)", re.S)    # an unclosed one runs to the end
_DISPLAY_RE = re.compile(r"(?<![\w-])display\s*:\s*([^;!}]+?)\s*(!\s*important)?\s*(?:;|$)", re.I)


def _top_level_rules(css):
    """(selectors, body) of each top-level rule, in one linear pass. A rule nested in
    an at-rule block (@media, @supports) is never top-level: it applies only sometimes."""
    rules, depth, sel_start, body_start, selectors = [], 0, 0, 0, ""
    for i, ch in enumerate(css):
        if ch == "{":
            if depth == 0:
                selectors, body_start = css[sel_start:i], i + 1
            depth += 1
        elif ch == "}":
            if depth == 0:
                sel_start = i + 1
                continue
            depth -= 1
            if depth == 0:
                rules.append((selectors, css[body_start:i]))
                sel_start = i + 1
    return rules


def slot_has_rule(css_text, slot_id):
    """Whether CSS explicitly configures this plain ID, including visibility only."""
    return any("#" + slot_id in (s.strip() for s in selectors.split(","))
               for selectors, body in _top_level_rules(_CSS_COMMENT_RE.sub("", css_text))
               if body.strip())


def slot_hidden(css_text, slot_id):
    """True when the effective `display` of the plain `#<slot_id>` selector is
    `none`. Only rules whose selector list holds `#<slot_id>` as a whole item
    count, so `:not(#webcam)` or `#webcam .inner` never hide the slot. Later rules
    win, and an `!important` one beats a later plain one, like the CSS cascade."""
    if not isinstance(css_text, str):
        return False
    target = "#" + slot_id
    value, important = None, False
    for selectors, body in _top_level_rules(_CSS_COMMENT_RE.sub("", css_text)):
        if target not in (s.strip() for s in selectors.split(",")):
            continue
        for val, imp in _DISPLAY_RE.findall(body):
            if imp or not important:
                value, important = val.strip().lower(), bool(imp)
    return value == "none"


def slot_visibility(override_css):
    """{slot_id: visible} for every VISIBILITY_SLOTS entry, from the profile's
    override CSS alone: the profile decides, a slot it never hides is shown."""
    return {s: not slot_hidden(override_css, s) for s in VISIBILITY_SLOTS}


def slot_boxes(base_css, override_css=""):
    """{slot_id: box} for every mapped OBS slot, the override's props layered over
    the hud.html base. A slot without a base rule is left out: nothing to anchor."""
    boxes = {}
    for slot_id in OVERLAY_SLOT_OBS_SOURCES:
        base = box_from_css(base_css, slot_id)
        if base:
            boxes[slot_id] = {**base, **box_from_css(override_css, slot_id)}
    return boxes


# The px props we map onto an OBS scene-item transform. The lookbehind bars a
# hyphenated prefix: `\b` alone matched `border-width: 3px` as the width and shrank
# a framed webcam's OBS box to 3 px.
_POV_PX_RE = re.compile(r"(?<![\w-])(left|top|width|height)\s*:\s*(-?\d+(?:\.\d+)?)px")

# Compiled per-slot `#<slot_id>{...}` rule regexes, built on first use and cached.
# The slot set is small and fixed, so this never grows unbounded.
_SLOT_RULE_RE_CACHE = {}


def _slot_rule_re(slot_id):
    """Regex matching `#<slot_id>{...}` rule bodies, but not `#<slot_id>-name` or
    `#<slot_id>foo`: the negative lookahead bars a longer ident or a hyphen after
    the id. `[^{}]*` lets `#<slot_id>.empty` and `#<slot_id>:hover` through to the
    brace."""
    rx = _SLOT_RULE_RE_CACHE.get(slot_id)
    if rx is None:
        rx = re.compile(r"#" + re.escape(slot_id) + r"(?![\w-])[^{}]*\{([^{}]*)\}")
        _SLOT_RULE_RE_CACHE[slot_id] = rx
    return rx


def box_from_css(css_text, slot_id="pov"):
    """Effective #<slot_id> box overrides from override CSS: a dict with any subset
    of {'left','top','width','height'} in px, int or float. Every #<slot_id> rule is
    read in document order, later properties overriding earlier ones like the CSS
    cascade, so a customCss override appended after a generated rule wins. Returns
    an empty dict when the input is not a string, has no #<slot_id> rule, or the
    rule carries no px box props; the caller then applies no transform."""
    if not isinstance(css_text, str):
        return {}
    out = {}
    for body in _slot_rule_re(slot_id).findall(css_text):     # document order
        for key, val in _POV_PX_RE.findall(body):
            f = float(val)
            out[key] = int(f) if f.is_integer() else f
    return out


def pov_box_from_css(css_text):
    """Back-compat wrapper: the #pov box overrides. See box_from_css()."""
    return box_from_css(css_text, "pov")


def _parens_balanced(v):
    """An unclosed parenthesis makes a CSS function that runs to the next one."""
    depth = 0
    for ch in v:
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            return False
    return depth == 0


def _safe_value(value):
    """A style value safe to drop into a generated rule, else None."""
    if isinstance(value, bool):                 # bool is an int subclass, reject
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        v = value.strip()
        if "var(" in v.lower() and not _VAR_VALUE.fullmatch(v):
            return None
        return v if v and not _UNSAFE_VALUE.search(v) and _parens_balanced(v) else None
    return None


def _text_shadow_decl(value):
    """One 'text-shadow: Xpx Ypx Bpx COLOR' from a {x,y,blur,color} dict, or None.
    Each part is validated on its own, the offsets and blur as numbers and the
    color through _safe_value, so no value can inject CSS. It returns None when the
    color is absent or unsafe, or when x, y and blur are all 0."""
    if not isinstance(value, dict):
        return None
    nums = []
    for k in ("x", "y", "blur"):
        n = value.get(k, 0)
        if isinstance(n, bool) or not isinstance(n, (int, float)):
            return None
        nums.append(int(n) if float(n).is_integer() else n)
    color = _safe_value(value.get("color"))
    if not isinstance(color, str) or nums == [0, 0, 0]:
        return None
    return f"text-shadow: {nums[0]}px {nums[1]}px {nums[2]}px {color}"


def _slant_decl(value):
    """A 'clip-path: polygon(...)' parallelogram from a signed px slant, or None.
    The sign is the lean direction, positive leaning '/' and negative '\\', and
    |value| is the horizontal edge offset. Both vertical edges slant equally, so
    text content stays upright. 0, |value| > 400, a non-number or a bool clips
    nothing and returns None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value == 0 or not -400 <= value <= 400:
        return None
    a = abs(value)
    a = int(a) if float(a).is_integer() else a
    if value > 0:
        poly = f"polygon({a}px 0, 100% 0, calc(100% - {a}px) 100%, 0 100%)"
    else:
        poly = f"polygon(0 0, calc(100% - {a}px) 0, 100% 100%, {a}px 100%)"
    return f"clip-path: {poly}"


def _declaration(prop, value):
    """CSS 'name: value' for one (prop, value), or None when it is unsupported or
    unsafe."""
    if prop == "presentation":
        return {"number": "--audience-target: none; --audience-track: none; --audience-percent-mode: none",
                "target": "--audience-target: inline; --audience-track: none; --audience-percent-mode: none",
                "bar": "--audience-target: inline; --audience-track: block; --audience-percent-mode: block"}.get(value) if isinstance(value, str) else None
    if prop in ("showNumber", "showPercent"):
        if not isinstance(value, bool):
            return None
        name = "number" if prop == "showNumber" else "percent"
        return f"--audience-{name}: {'block' if value else 'none'}"
    if prop == "showBrands":
        # The timing tower's logos (drivers.html reads --dd-brands); unset keeps them on.
        return f"--dd-brands: {'flex' if value else 'none'}" if isinstance(value, bool) else None
    if prop in ("barColor", "trackColor"):
        safe = _safe_value(value)
        name = "bar" if prop == "barColor" else "track"
        return f"--audience-{name}-color: {safe}" if isinstance(safe, str) else None
    if prop == "textShadow":
        return _text_shadow_decl(value)
    if prop == "visible":
        # Only an explicit False hides the slot; anything else stays shown. This
        # must precede _safe_value: bool is an int subclass, so _safe_value(False)
        # returns False rather than None and would fall through to a no-op.
        return "display: none" if value is False else None
    if prop == "slant":
        return _slant_decl(value)
    value = _safe_value(value)
    if value is None:
        return None
    if prop in _PX_PROPS:
        if not isinstance(value, (int, float)):
            return None                         # px props take numbers only
        if prop in ("width", "height") and value <= 0:
            return None                         # a 0px box only erases the slot
        if prop in _FIT_BOUND_PROPS and _num_in_range(value, 1, FIT_SIZE_MAX) is None:
            return None                         # the fit steps 1px from max: keep it finite
        num = int(value) if float(value).is_integer() else value
        return f"{_PX_PROPS[prop]}: {num}px"
    if prop in _TEXT_PROPS:
        return f"{_TEXT_PROPS[prop]}: {value}" if isinstance(value, str) else None
    if prop == "fontFamily":
        return f'font-family: "{value}"' if isinstance(value, str) else None
    if prop == "align":
        mapped = _ALIGN.get(value) if isinstance(value, str) else None
        return f"justify-content: {mapped}" if mapped else None
    if prop == "valign":
        mapped = _VALIGN.get(value) if isinstance(value, str) else None
        return f"align-items: {mapped}" if mapped else None
    if prop == "textTransform":
        mapped = _TEXT_TRANSFORM.get(value) if isinstance(value, str) else None
        return f"text-transform: {mapped}" if mapped else None
    if prop == "fontWeight":
        mapped = _FONT_WEIGHT.get(value) if isinstance(value, str) else None
        return f"font-weight: {mapped}" if mapped else None
    if prop == "fontStyle":
        mapped = _FONT_STYLE.get(value) if isinstance(value, str) else None
        return f"font-style: {mapped}" if mapped else None
    if prop == "opacity":
        if not isinstance(value, (int, float)) or not 0 <= value <= 1:
            return None
        num = int(value) if float(value).is_integer() else value
        return f"opacity: {num}"
    if prop == "lineHeight":
        if not isinstance(value, (int, float)) or not 0 < value <= 5:
            return None
        num = int(value) if float(value).is_integer() else value
        return f"line-height: {num}"
    return None


def _num_in_range(value, lo, hi):
    """A normalized number, int when integral, if `value` is a real number in
    [lo, hi], else None. A bool is rejected, being an int subclass."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not lo <= value <= hi:
        return None
    return int(value) if float(value).is_integer() else value


def _transform_decl(overrides, allowed):
    """One combined 'transform: rotate(Rdeg) skewX(Kdeg)' from a slot's rotation and
    shear overrides, each gated by `allowed` and its range, or None when neither
    applies. Merging both into a SINGLE declaration stops one transform from
    silently overriding the other, since of two `transform:` lines the later
    wins."""
    parts = []
    if "rotation" in allowed:
        r = _num_in_range(overrides.get("rotation"), -360, 360)
        if r is not None:
            parts.append(f"rotate({r}deg)")
    if "shear" in allowed:
        k = _num_in_range(overrides.get("shear"), -89, 89)
        if k is not None:
            parts.append(f"skewX({k}deg)")
    return f"transform: {' '.join(parts)}" if parts else None


def _slot_rule(slot_id, overrides, allowed):
    """A '#id { ... }' rule for one slot's overrides, gated by its allowed props.
    rotation and shear are emitted together as one combined transform by
    _transform_decl, so they are skipped in the per-prop loop."""
    decls = []
    if (slot_id in SCENE_SLOT_OBS_SOURCES.get("intermission", {})
            and "visible" in allowed and overrides.get("visible") is True):
        decls.append("display: block")
    if slot_id in DEFAULT_HIDDEN_SLOTS and "visible" in allowed and overrides.get("visible") is True:
        # flex, not block: these are .el text boxes whose align/valign are flex props.
        # hud.html's `#<id>.empty` still outranks this, so an empty line stays hidden.
        decls.append("display: flex")
    for prop in PROP_ORDER:
        if prop in ("rotation", "shear"):
            continue
        if prop not in allowed or prop not in overrides:
            continue
        decl = _declaration(prop, overrides[prop])
        if decl:
            decls.append(decl)
    tdecl = _transform_decl(overrides, allowed)
    if tdecl:
        decls.append(tdecl)
    if not decls:
        return ""
    return f"#{slot_id} {{ {'; '.join(decls)}; }}\n"


def _font_faces(fonts):
    """@font-face blocks for the valid fonts the layout references. A file carrying
    a cut suffix (-Bold, -Italic, -BoldItalic) groups under its base family and
    emits font-style and font-weight descriptors, so a self-hosted family renders
    TRUE bold and TRUE italic instead of the browser synthesizing them. A single
    base file with no cut sibling stays a descriptor-less face."""
    valid = [n for n in (fonts or []) if _good_font_name(n)]
    groups = {}                       # base family -> [(filename, style, weight)]
    plain = []                        # (stem, filename) with no recognized cut suffix
    for n in valid:
        cut = font_cut(n)
        if cut:
            groups.setdefault(cut[0], []).append((n, cut[1], cut[2]))
        else:
            plain.append((font_family(n), n))
    # A plain file whose stem matches a group is that group's base.
    absorbed = set()
    for stem, n in plain:
        if stem in groups:
            groups[stem].insert(0, (n, "normal", "1 1000"))
            absorbed.add(n)
    # A 700 sibling owns the heavy weights; a ranged face covering them would win.
    for members in groups.values():
        bold = {style for _n, style, weight in members if weight == "700"}
        members[:] = [(n, style, "1 699" if weight == "1 1000" and style in bold else weight)
                      for n, style, weight in members]
    out = []
    for stem, n in plain:
        if n in absorbed:
            continue
        out.append(f'@font-face {{ font-family: "{stem}"; '
                   f"src: url(/overlay/fonts/{n}); }}\n")
    for base, members in groups.items():
        for n, style, weight in members:
            out.append(f'@font-face {{ font-family: "{base}"; '
                       f"src: url(/overlay/fonts/{n}); "
                       f"font-style: {style}; font-weight: {weight}; }}\n")
    return out


def compile_overlay_css(layout, slots):
    """Compile a layout model into override CSS for `slots`, the authoritative list
    from the base page. Order: @font-face, an optional global body font, the
    per-slot rules in document order, then customCss appended verbatim last.
    Unknown slot ids, disallowed props and bad fonts are dropped; only the
    customCss escape hatch passes through unfiltered."""
    layout = layout or {}
    allowed = {s["id"]: set(s.get("props") or ()) for s in slots}
    overrides = layout.get("slots") or {}
    out = _font_faces(layout.get("fonts"))

    body_font = _safe_value(layout.get("bodyFont"))
    if isinstance(body_font, str):
        out.append(f'html, body {{ font-family: "{body_font}"; }}\n')

    for slot in slots:                          # document order, not dict order
        sid = slot["id"]
        if sid in overrides and isinstance(overrides[sid], dict):
            rule = _slot_rule(sid, overrides[sid], allowed.get(sid, set()))
            if rule:
                out.append(rule)

    custom = layout.get("customCss")
    if isinstance(custom, str) and custom.strip():
        if out and not out[-1].endswith("\n"):
            out.append("\n")
        out.append(custom)
    return "".join(out)
