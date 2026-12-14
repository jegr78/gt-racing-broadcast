"""What Race Control's flag signals put on air (#1579): RED FLAG, Safety Car, Virtual
Safety Car, the chequered flag at the leader's finish and green at a release. A league
picks it once for all of them with FLAG_ON_AIR in its profile.env: the flag graphic, the
HUD flag chip, both, or off. Unset or unknown means the chip. Stdlib only: the relay
reads it at each signal, so a change needs no restart."""
import flag_graphic   # sibling in src/scripts

KEY = "FLAG_ON_AIR"
CHOICES = ("graphic", "chip", "both", "off")
DEFAULT = "chip"
GREEN = "green"
KINDS = {"sc": "safety-car", "vsc": "virtual-safety-car"}   # the desk's Safety Car kinds
NAMES = {"green": "Green Flag", "red": "Red Flag", "safety-car": "Safety Car",
         "virtual-safety-car": "Virtual Safety Car", "checkered": "Chequered Flag"}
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


def flag_key(word):
    """The flag key of a Flag vocabulary word: 'Green Flag' and 'Green' are 'green'."""
    slug = "-".join(str(word or "").strip().lower().split())
    if slug.endswith("-flag") and slug not in flag_graphic.FLAG_GRAPHIC_ALIASES:
        slug = slug[:-len("-flag")]
    return flag_graphic.normalize_flag_value(slug)


def chip_value(vocab, key):
    """The league's own word for flag `key` in its Flag vocabulary, or None."""
    for word in vocab or ():
        if flag_key(word) == key:
            return word
    return None
