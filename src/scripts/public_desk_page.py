"""The guests' page of the public Race Engineer desk (#1714): race-engineer.html without its
crew parts and with the host's transport, as one self-contained document."""
import re

CREW_HTML = re.compile(r"<!--crew-->.*?<!--/crew-->", re.S)
CREW_JS = re.compile(r"/\*crew\*/.*?/\*/crew\*/", re.S)
GUEST_HTML = re.compile(r"<!--guest (.*?) guest-->", re.S)
# Without the OBS picture and the shared references the shift points move beside the inputs,
# under the map, and the context takes the whole row.
SHIFT_CARD = re.compile(r'<section class="tile shift-card".*?</section>\n?', re.S)
MAP_END = '<p id="map-turns" class="sub"></p></section>'
# The input trace fills what the inputs leave free there, and the chart takes the whole row
# while the track has no reviewed sections.
GUEST_CSS = """<style>.live-side .shift-card{flex:1;margin-top:0;overflow-x:auto}.live-side .shift-card table{font-size:13px}
#context-grid,.plots:not(:has(.section-row)){grid-template-columns:minmax(0,1fr)}.live-side{align-items:stretch!important}
@media(min-width:1101px){.live-grid{align-items:stretch}.live-main{display:flex;flex-direction:column}
.trace-box{flex:1;display:flex;flex-direction:column;margin:0;min-height:176px}.trace-box canvas{flex:1 1 150px;height:auto;min-height:150px;contain:size}}
@media(min-width:601px) and (max-width:1100px){.headline{grid-template-columns:repeat(6,minmax(0,1fr))}
.headline .tile{grid-column:span 2}.headline .tile:nth-child(n+4){grid-column:span 3}}
</style></head>"""
WIDGETS_TAG = '<script src="__RC_API_BASE__/telemetry-widgets.js"></script>'


def build(page, widgets_js, transport_js):
    """The page for the host. Raises ValueError when the desk page no longer has the
    expected shape, so a deploy never publishes crew parts."""
    if page.count(WIDGETS_TAG) != 1:
        raise ValueError("race-engineer.html lacks its telemetry-widgets script")
    out = CREW_JS.sub("", GUEST_HTML.sub(r"\1", CREW_HTML.sub("", page)))
    left = [m for m in ("crew-->", "crew*/", "guest-->", "id=\"chatlog\"", "/chat/", "race-engineer/pin", "/cockpit/program", "reference-source\"")
            if m in out]
    if left:
        raise ValueError(f"race-engineer.html keeps crew parts in the public page: {', '.join(left)}")
    for script in (widgets_js, transport_js):
        if "</script" in script.lower():
            raise ValueError("a script of the public desk would end its own tag")
    shift = SHIFT_CARD.findall(out)
    if len(shift) != 1 or out.count(MAP_END) != 1 or out.count("</head>") != 1:
        raise ValueError("race-engineer.html lacks the shift points or the track map")
    out = out.replace(shift[0], "").replace(MAP_END, MAP_END + shift[0]).replace("</head>", GUEST_CSS)
    out = out.replace(WIDGETS_TAG, f"<script>{widgets_js}</script>\n<script>{transport_js}</script>")
    out = out.replace('<select id="lap-a">', '<select id="lap-a" disabled>')
    out = out.replace("Checking access…", "Connecting…").replace("__RC_API_BASE__", "")
    return out
