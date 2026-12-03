"""Whether a full-screen source hides what lies below it on program: OBS's picture of the
program scene against its picture of the source alone, compared at sample points.

A see-through source shows in two ways: its own picture has alpha below opaque (OBS clears
a screenshot to transparent black), and the program differs from it where the picture
below shows through. Both are read as the mean of a small block around each point."""
import struct
import zlib

WIDTH = 640            # the width both pictures are taken at
BLOCK = 7              # px side of the block averaged around a point
TOLERANCE = 20         # largest channel difference of two block means that still counts as equal
ALPHA_MIN = 250        # a block mean of alpha below this is see-through
GRID = (4, 3)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_CHANNELS = {2: 3, 6: 4}       # PNG colour type -> channels: RGB and RGBA, 8 bit


def grid_points(cols, rows):
    """`cols` x `rows` points spread inside the picture, as [x, y] fractions; the outer
    rows stay clear of the edges, where the simulated OBS paints its title bar."""
    if not (isinstance(cols, int) and isinstance(rows, int) and 1 <= cols <= 16 and 1 <= rows <= 16):
        raise ValueError(f"a grid is [cols, rows], each 1 to 16, not {[cols, rows]}")
    return [[(i + 1) / (cols + 1), (j + 1) / (rows + 1)] for j in range(rows) for i in range(cols)]


def check_points(points):
    """`points` as a list of [x, y] fractions in (0, 1); ValueError for anything else."""
    if not isinstance(points, list) or not points:
        raise ValueError("points is a non-empty list of [x, y] fractions of the picture")
    out = []
    for p in points:
        if not (isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                                                            and 0 < v < 1 for v in p)):
            raise ValueError(f"a point is [x, y] with both between 0 and 1, not {p!r}")
        out.append([float(p[0]), float(p[1])])
    return out


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _unfilter(kind, row, prev, bpp):
    if kind == 0:
        return row
    if kind == 2:
        return bytearray((x + y) & 0xFF for x, y in zip(row, prev, strict=True))
    out = bytearray(row)
    n = len(out)
    if kind == 1:
        for i in range(bpp, n):
            out[i] = (out[i] + out[i - bpp]) & 0xFF
    elif kind == 3:
        for i in range(n):
            left = out[i - bpp] if i >= bpp else 0
            out[i] = (out[i] + ((left + prev[i]) >> 1)) & 0xFF
    elif kind == 4:
        for i in range(n):
            left = out[i - bpp] if i >= bpp else 0
            up_left = prev[i - bpp] if i >= bpp else 0
            out[i] = (out[i] + _paeth(left, prev[i], up_left)) & 0xFF
    else:
        raise ValueError(f"an unknown PNG filter {kind}")
    return out


def png_rgba(data):
    """(rgba bytes top down, width, height) of an 8 bit RGB or RGBA PNG without interlace,
    as OBS and the simulated OBS write a screenshot; RGB reads as opaque. ValueError for
    anything else."""
    if not data.startswith(PNG_MAGIC):
        raise ValueError("not a PNG")
    pos, header, idat = len(PNG_MAGIC), None, []
    while pos + 8 <= len(data):
        size, tag = struct.unpack_from(">I4s", data, pos)
        body = data[pos + 8:pos + 8 + size]
        if len(body) != size:
            raise ValueError("a cut PNG")
        if tag == b"IHDR":
            header = struct.unpack(">IIBBBBB", body)
        elif tag == b"IDAT":
            idat.append(body)
        elif tag == b"IEND":
            break
        pos += 12 + size
    if header is None or not idat:
        raise ValueError("a PNG without its header or image data")
    w, h, depth, colour, _compression, _filter, interlace = header
    if depth != 8 or colour not in _CHANNELS or interlace:
        raise ValueError(f"an unsupported PNG: depth {depth}, colour type {colour}, interlace {interlace}")
    bpp = _CHANNELS[colour]
    stride = w * bpp
    try:
        raw = zlib.decompress(b"".join(idat))
    except zlib.error as exc:
        raise ValueError(f"a broken PNG: {exc}") from None
    if len(raw) < (stride + 1) * h:
        raise ValueError("a cut PNG")
    out = bytearray(w * h * 4)
    prev = bytearray(stride)
    for y in range(h):
        at = y * (stride + 1)
        row = _unfilter(raw[at], bytearray(raw[at + 1:at + 1 + stride]), prev, bpp)
        dst = y * w * 4
        if bpp == 4:
            out[dst:dst + w * 4] = row
        else:
            for c in range(3):
                out[dst + c:dst + w * 4:4] = row[c::3]
            out[dst + 3:dst + w * 4:4] = b"\xff" * w
        prev = row
    return bytes(out), w, h


def block_mean(picture, fx, fy, block=BLOCK):
    """[r, g, b, a] mean of the block around the point at fractions (fx, fy)."""
    rgba, w, h = picture
    cx, cy = min(w - 1, int(fx * w)), min(h - 1, int(fy * h))
    half = block // 2
    xs = range(max(0, cx - half), min(w, cx + half + 1))
    ys = range(max(0, cy - half), min(h, cy + half + 1))
    sums, n = [0, 0, 0, 0], len(xs) * len(ys)
    for y in ys:
        for x in xs:
            i = (y * w + x) * 4
            for c in range(4):
                sums[c] += rgba[i + c]
    return [round(s / n, 1) for s in sums]


def compare(program, alone, points, tolerance=TOLERANCE, alpha_min=ALPHA_MIN, block=BLOCK):
    """(failures, worst difference, least alpha) of the program picture against the source's
    picture alone, both (rgba, width, height) of the same size. A failure is a point where
    the source alone is see-through or the program differs from it beyond `tolerance`."""
    if program[1:] != alone[1:]:
        raise ValueError(f"the pictures differ in size: program {program[1]}x{program[2]}, "
                         f"source {alone[1]}x{alone[2]}")
    failures, worst, least = [], 0.0, 255.0
    for fx, fy in points:
        p, s = block_mean(program, fx, fy, block), block_mean(alone, fx, fy, block)
        diff = max(abs(a - b) for a, b in zip(p[:3], s[:3], strict=True))
        worst, least = max(worst, diff), min(least, s[3])
        why = "see-through" if s[3] < alpha_min else "differs" if diff > tolerance else None
        if why:
            failures.append({"point": [fx, fy], "why": why, "program": p[:3], "source": s, "diff": round(diff, 1)})
    return failures, round(worst, 1), least
