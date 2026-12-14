"""What Race Control's Safety Car puts on air (#1579). A league picks it with
SAFETY_CAR_ON_AIR in its profile.env: the flag graphic, the HUD flag chip, both, or off
(the record and the race review only). Unset or unknown means the chip. Stdlib only:
the relay reads it at each press, so a change needs no restart."""
import flag_graphic   # sibling in src/scripts

KEY = "SAFETY_CAR_ON_AIR"
CHOICES = ("graphic", "chip", "both", "off")
DEFAULT = "chip"
GRAPHIC = "safety-car"   # the flag graphic's key
_PARTS = {"graphic": ("graphic",), "chip": ("chip",), "both": ("graphic", "chip"), "off": ()}


def on_air(env_path):
    """The league's choice, DEFAULT when unset, unknown or unreadable."""
    try:
        with open(env_path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, TypeError, ValueError):
        return DEFAULT
    value = ""
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        if k.strip() == KEY:
            value = v.strip().strip('"').strip("'").lower()
    return value if value in CHOICES else DEFAULT


def parts(choice):
    """The parts a choice shows: "graphic" and/or "chip"."""
    return _PARTS.get(choice, _PARTS[DEFAULT])


def chip_value(vocab):
    """The league's own word for the Safety Car in its Flag vocabulary, or None."""
    for word in vocab or ():
        if flag_graphic.normalize_flag_value(word) == GRAPHIC:
            return word
    return None
