"""Parse only the fixed array payloads of the pinned WM-811K v1 archive; never unpickle."""

import csv, mmap, re, shutil, tempfile, zipfile, gzip
from v11.core import V, require, digest, sha

N = 811457
LOCK = "0e4bd4316a110a04e475a88071f5e1c7fe4303b12ee53c851d2cae4d995a93e2"
MARK = b"h\x10h\x11K\x00\x85U\x01b\x87R"
SPLIT = 1957680388
LOTS_END = 2021942072
OUT = V / "yield.csv.gz"
SHAPE = re.compile(rb"(?:q.|r....)\(K\x01([KM])", re.S)


def number(a, p):
    if a[p] == 75:
        return a[p + 1], p + 2
    require(a[p] == 77)
    return int.from_bytes(a[p + 1 : p + 3], "little"), p + 3


def payload(a, pos):
    match = SHAPE.match(a, pos + len(MARK))
    require(match)
    h, j = number(a, match.end() - 1)
    w, j = number(a, j)
    require(a[j] == 134)
    for k in (4, 7, 44, 47):
        i = j + k
        if a[i] in (136, 137) and a[i + 1] in (84, 85):
            n = 4 if a[i + 1] == 84 else 1
            off = i + 2 + n
            size = int.from_bytes(a[i + 2 : off], "little")
            if a[off + size : off + size + 2] == b"tb":
                return h, w, a[i] == 136, a[off : off + size]
    # Alternate fresh dtype lengths. Use only a short local header, never the full stream.
    for match in re.compile(rb"[\x88\x89][UT]").finditer(a, j + 1, j + 86):
        i = match.start()
        n = 4 if a[i + 1] == 84 else 1
        off = i + 2 + n
        size = int.from_bytes(a[i + 2 : off], "little")
        if size <= max(h * w, 64) and a[off + size : off + size + 2] == b"tb":
            return h, w, a[i] == 136, a[off : off + size]
    raise ValueError(("unknown fixed record layout", pos))


def spatial(pix, h, w, label):
    """Radial fail rates, center of mass, second moment anisotropy and 4-neighbor clustering."""
    import numpy as np

    if label == "unlabeled":
        return [""] * 8
    a = np.frombuffer(pix, dtype="uint8").reshape(h, w)
    y, x = np.nonzero(a)
    y = (2 * y + 1) / h - 1
    x = (2 * x + 1) / w - 1
    ring = np.searchsorted([0.40, 0.75, 0.90], x * x + y * y)
    bad = a == 2
    fail = bad[a != 0]
    rates = np.bincount(ring[fail], minlength=4) / np.maximum(
        1, np.bincount(ring, minlength=4)
    )
    if not fail.any():
        return [0] * 8
    x, y = x[fail], y[fail]
    dx, dy = x - x.mean(), y - y.mean()
    xx, yy, xy = dx @ dx, dy @ dy, dx @ dy
    aniso = np.hypot(xx - yy, 2 * xy) / max(1e-8, xx + yy)
    adj = ((bad[:-1] & bad[1:]).sum() + (bad[:, :-1] & bad[:, 1:]).sum()) / (2 * len(x))
    return [round(float(i), 6) for i in (*rates, x.mean(), y.mean(), aniso, adj)]


def parse(a, f):
    import numpy as np
    from itertools import islice

    require(a[335:345] == b"U\x08waferMap" and a[584] == 84)
    meta = np.frombuffer(a[589:12983901], dtype="<f8").reshape(2, N)
    marker = re.compile(re.escape(MARK))
    lots = re.compile(rb"l\0\0\0o\0\0\0t\0\0\0(?:[0-9]\0\0\0){1,6}")
    lots = [int(z[0].decode("utf-32le")[3:]) for z in lots.finditer(a, SPLIT, LOTS_END)]
    require(len(lots) == N)
    tags = marker.finditer(a, LOTS_END)
    first = next(tags)
    require(first.start() == LOTS_END)
    for _ in range(N - 1):
        next(tags)
    maps = marker.finditer(a, 12983935, SPLIT)
    wr = csv.writer(f)
    wr.writerow(
        "lot index nominal valid failed shape fingerprint label r0 r1 r2 r3 cx cy eccentricity adjacent".split()
    )
    for i, (m, z) in enumerate(zip(maps, islice(tags, N), strict=True)):
        h, w, fortran, pix = payload(a, m.start())
        require(len(pix) == h * w)
        fail = pix.count(2)
        valid = fail + pix.count(1)
        require(valid + pix.count(0) == len(pix))
        label = payload(a, z.start())[3].decode("utf-32le") or "unlabeled"
        # Canonical storage order, retaining the measured orientation.
        if fortran:
            pix = np.frombuffer(pix, dtype="uint8").reshape(w, h).T.tobytes()
        shape = f"{h}x{w}"
        wr.writerow(
            [
                lots[i],
                int(meta[1, i]),
                int(meta[0, i]),
                valid,
                fail,
                shape,
                sha(shape.encode() + b":" + pix),
                label,
                *spatial(pix, h, w, label),
            ]
        )
        if i % 100000 == 0:
            print(i, flush=True)
    require(i + 1 == N)


def build():
    src = V / "wm.zip"
    require(digest(src) == LOCK)
    with zipfile.ZipFile(src) as z, tempfile.TemporaryDirectory(dir=V) as tmp:
        from pathlib import Path

        raw = Path(tmp) / "records"
        require(z.getinfo("LSWMD.pkl").file_size == 2095505977)
        with z.open("LSWMD.pkl") as f, raw.open("wb") as out:
            shutil.copyfileobj(f, out, length=2**20)
        cache = Path(tmp) / "yield.csv.gz"
        with (
            raw.open("rb") as inp,
            mmap.mmap(inp.fileno(), 0, access=mmap.ACCESS_READ) as a,
            gzip.open(cache, "wt", newline="") as output,
        ):
            parse(a, output)
        cache.replace(OUT)


if __name__ == "__main__":
    build()
