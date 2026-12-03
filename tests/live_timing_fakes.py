"""Recording OBS and race-service stand-ins for the live timing on-air tests (#1416)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "src", "scripts"))
import obs_ws as _real  # noqa: E402

DOWN = "obs down"


class FakeObs:
    """The obs_ws calls the relay makes for live timing, recorded in `calls`; `up=False`
    answers each as an unreachable OBS, and an item not in `items` reads `enabled: None`."""

    STINT_SCENE = _real.STINT_SCENE
    SPLIT_DISCORD_INPUT = _real.SPLIT_DISCORD_INPUT
    feed_state_intents = staticmethod(_real.feed_state_intents)
    graphic_scene = staticmethod(_real.graphic_scene)

    def __init__(self, program="Splitscreen", items=None, up=True):
        self.program = program
        self.items = dict({("Stint", "Live Timing"): False} if items is None else items)
        self.up = up
        self.calls = []
        self.stream_calls = []

    def read_obs_state(self, sources, inputs, **_kw):
        self.calls.append(("read",))
        if not self.up:
            return None, DOWN
        return {"scene": self.program,
                "sources": [{"scene": sc, "source": src, "enabled": self.items.get((sc, src))}
                            for sc, src in sources],
                "audio": [{"input": i, "muted": None, "volumeDb": None} for i in inputs],
                "stream": None}, ""

    def set_scene_item_enabled(self, scene, source, enabled, **_kw):
        self.calls.append(("enable", scene, source, bool(enabled)))
        if not self.up:
            return False, DOWN
        self.items[(scene, source)] = bool(enabled)
        return True, ""

    def set_current_program_scene(self, scene, **_kw):
        self.calls.append(("scene", scene))
        if not self.up:
            return False, DOWN
        self.program = scene
        return True, ""

    def set_input_mute(self, name, muted, **_kw):
        self.calls.append(("mute", name, bool(muted)))
        return (True, "") if self.up else (False, DOWN)

    def set_stream(self, on, **_kw):
        self.stream_calls.append(on)
        return (True, "") if self.up else (False, DOWN)

    def calls_of(self, kind):
        return [c for c in self.calls if c[0] == kind]

    def enabled(self, scene, source):
        return bool(self.items.get((scene, source)))


class FakeRace:
    """A driver race service that only records its audit log."""

    def __init__(self):
        self.logged = []

    def log(self, who, action, **fields):
        self.logged.append((who, action, fields))
