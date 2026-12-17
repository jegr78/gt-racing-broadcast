"""The racecast release a copy of the driver sender carries (#1600).

The source tree's racecast-sender.py says `RELEASE = "dev"`; the binary build, the
release workflow and the relay that serves the script stamp their version into a copy.
Stdlib only: the relay, tools/build-binary.py and tools/stamp-sender.py use it."""
import re

LINE = re.compile(r'^RELEASE = "[^"\n]*"$', re.M)
SAFE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]{0,63}$")


def normalize(version):
    """`version` without a leading v and surrounding space, or None when it cannot sit in the line."""
    if not isinstance(version, str):
        return None
    bare = version.strip().removeprefix("v")
    return bare if SAFE.match(bare) and ".." not in bare else None


def release_of(text):
    """The release a sender text carries, or None when it has no single release line."""
    found = LINE.findall(text)
    return found[0][len('RELEASE = "'):-1] if len(found) == 1 else None


def stamp(text, version):
    """`text` with its one release line set to `version`. Raises ValueError for an unusable
    version or a text without exactly one release line."""
    bare = normalize(version)
    if bare is None:
        raise ValueError("not a release version: %r" % (version,))
    if len(LINE.findall(text)) != 1:
        raise ValueError("the sender text needs exactly one RELEASE line")
    return LINE.sub('RELEASE = "%s"' % bare, text)
