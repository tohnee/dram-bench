"""Noncommercial research only. Pull bounded ranges. Raw serials always stay local."""

import csv
import io
import os
import struct
import subprocess
import sys
import zipfile
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from v6.field import DAY, DIR, END, LOCK, URL
from v11.core import digest, encode, output, read, require, sha

from v17.trial import check

V = Path("vault/v17")
ASSETS = Path("data/v17/source.json")
CACHE = V / "stream.json"
SLICE = 16777216
SECOND = Path("data/v17/replica-source.json")
SECOND_CACHE = V / "replica.json"


def span(j, k, second=False):
    return (340006789 if second else 6789) + j * 680000000 + k * SLICE


def segment(j, k, second=False):
    if second:
        return V / f"replica-{j}-{k}"
    return V / f"segment-{j}-{k}"


def spec(second=False):
    out = []
    for j in range(8):
        for k in range(2 if second else 4):
            f = segment(j, k, second)
            require(f.stat().st_size == SLICE)
            out.append([span(j, k, second), SLICE, digest(f)])
    return {
        "url": URL,
        "license": "CC BY-NC 4.0, academic methods only. No raw redistribution.",
        "pin": check(),
        "ranges": out,
    }


def fetch(second=False):
    V.mkdir(parents=True, exist_ok=True)
    for r, (start, n, h) in enumerate(read(SECOND if second else ASSETS)["ranges"]):
        j, k = divmod(r, 2 if second else 4)
        require(span(j, k, second) == start and n == SLICE)
        f = segment(j, k, second)
        if not f.exists() or digest(f) != h:
            subprocess.run(
                [
                    "curl",
                    "--retry",
                    "3",
                    "--max-time",
                    "220",
                    "-fsSL",
                    "--max-filesize",
                    str(n),
                    "-r",
                    f"{start}-{start + n - 1}",
                    URL,
                    "-o",
                    f,
                ],
                check=True,
            )
        require(digest(f) == h)
    require(spec(second) == read(SECOND if second else ASSETS))


def directory():
    path = DIR / "smartmem.partial"
    with path.open("rb") as f:
        for a, b, h in read(LOCK)["ranges"]:
            f.seek(a)
            require(sha(f.read(b - a + 1)) == h)
    return zipfile.ZipFile(path)


def features(obs, t):
    # Keep strictly historical rows; the observation at the cutoff is excluded.
    x = [r for r in obs if t - DAY <= r[0] < t]
    hits = Counter(r[1:6] for r in x)
    return [
        len(x),
        len({(r[0] - t + DAY) // 3600 for r in x}),
        len({r[1:4] for r in x}),
        len({r[1:5] for r in x}),
        len(hits),
        max(hits.values()),
        sum(r[0] >= t - 21600 for r in x),
        sum(r[0] >= t - 3600 for r in x),
        (t - max(r[0] for r in x)) // 60,
        len({r[6] for r in x}),
        len({r[7] for r in x}),
    ]


def reduce_member(raw):
    f = io.BytesIO(raw)
    cols = f.readline().decode().strip().split(",")
    require(
        [cols[i] for i in (0, 1, 4, 8, 14, 15, 18, 20, 21, 22, 23)]
        == [
            "BankId",
            "BankgroupId",
            "ColumnId",
            "LogTime",
            "PN",
            "RankId",
            "RowId",
            "deviceID",
            "error_type_full_name",
            "memory_type",
            "region",
        ]
    )
    earliest = 10**12
    latest = 0
    for line in f:
        when = int(line.split(b",", 9)[8])
        earliest = min(earliest, when)
        latest = max(latest, when)
    if not latest:
        return {"reason": "empty"}
    t = earliest + DAY
    if t + 60 * DAY > END:
        return {"reason": "late"}
    f.seek(0)
    f.readline()
    historic = []
    for line in f:
        if int(line.split(b",", 9)[8]) < t:
            r = next(csv.reader([line.decode()]))
            require(len(r) == 24)
            historic.append(r)
    if any(len({r[k] for r in historic}) != 1 or not historic[0][k] for k in (14, 22)):
        return {"reason": "ambiguous"}
    regions = {r[23] for r in historic}
    obs = [(int(r[8]), r[15], r[1], r[0], r[18], r[4], r[20], r[21]) for r in historic]
    return {
        "t": t,
        "tail": latest >= t + 60 * DAY,
        "part": sha(historic[0][14].encode()),
        "memory": historic[0][22],
        "region": sha(next(iter(regions)).encode()) if len(regions) == 1 else "mixed",
        "x": features(obs, t),
    }


def stripe(j, second=False):
    data = b"".join(
        segment(j, k, second).read_bytes() for k in range(2 if second else 4)
    )
    result = []
    with directory() as z:
        for m in z.infolist():
            start = m.header_offset - span(j, 0, second)
            if not (
                0 <= start <= len(data) - 30
                and m.filename.startswith("type_A/sn_")
                and m.filename.endswith(".csv")
            ):
                continue
            require(
                data[start : start + 4] == b"PK\x03\x04"
                and m.compress_type == 8
                and m.flag_bits == 0
            )
            n, extras = struct.unpack_from("<HH", data, start + 26)
            offset = start + 30 + n + extras
            end = offset + m.compress_size
            if end > len(data):
                continue
            require(
                data[start + 30 : start + 30 + n] == m.filename.encode()
                and m.file_size < 300_000_000
            )
            raw = zlib.decompress(data[offset:end], -15)
            require(len(raw) == m.file_size and zlib.crc32(raw) == m.CRC)
            row = reduce_member(raw)
            del raw
            result.append(
                {"id": sha(Path(m.filename).stem.encode()), "stripe": j, **row}
            )
    print("validated stripe", j, len(result), file=sys.stderr, flush=True)
    return result


def extract(second=False):
    require(spec(second) == read(SECOND if second else ASSETS))
    with ProcessPoolExecutor(max_workers=3) as pool:
        data = [r for rows in pool.map(stripe, range(8), [second] * 8) for r in rows]
    ids = {r["id"] for r in data}
    with directory() as z:
        old = {
            sha(Path(m).stem.encode())
            for m in z.namelist()
            if m.startswith("type_B/sn_")
        }
        all_a = {
            sha(Path(m).stem.encode())
            for m in z.namelist()
            if m.startswith("type_A/sn_")
        }
    require(
        len(old) == 7175
        and len(all_a) == 64794
        and ids <= all_a
        and not ids & old
        and len(ids) == len(data)
    )
    return data


def labels():
    # Separate action, never used by extraction or the candidate function.
    tickets = {}
    with directory() as z:
        for r in csv.DictReader(io.StringIO(z.read("failure_ticket.csv").decode())):
            if r["sn_type"] == "A":
                key = sha(r["sn_name"].encode())
                require(key not in tickets)
                tickets[key] = int(r["alarm_time"])
    return tickets


if __name__ == "__main__":
    os.umask(0o077)
    second = sys.argv[-1] == "--second"
    match sys.argv[1:-1] if second else sys.argv[1:]:
        case ["spec"]:
            output(spec(second))
        case ["fetch"]:
            fetch(second)
        case ["extract"]:
            data = extract(second)
            destination = SECOND_CACHE if second else CACHE
            destination.write_bytes(encode(data))
            output({"sampled": len(data), "data": digest(destination)})
        case _:
            raise ValueError("expected spec, fetch or extract")
