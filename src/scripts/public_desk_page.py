"""The guests' page of the public Race Engineer desk (#1714): race-engineer.html without its
crew parts and with the host's transport, as one self-contained document."""
import re

CREW_HTML = re.compile(r"<!--crew-->.*?<!--/crew-->", re.S)
CREW_JS = re.compile(r"/\*crew\*/.*?/\*/crew\*/", re.S)
GUEST_HTML = re.compile(r"<!--guest (.*?) guest-->", re.S)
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
    out = out.replace(WIDGETS_TAG, f"<script>{widgets_js}</script>\n<script>{transport_js}</script>")
    out = out.replace('<select id="lap-a">', '<select id="lap-a" disabled>')
    out = out.replace("Checking access…", "Connecting…").replace("__RC_API_BASE__", "")
    return out
