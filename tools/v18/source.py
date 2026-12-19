"""Disjoint slices of the SmartMem A archive. Extraction never reads the ticket file."""

import csv
import io
import os
import struct
import subprocess
import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from v6.field import DAY, END, URL
from v11.core import digest, encode, output, read, require, sha
from v17.source import SLICE, directory, span

D = Path("data/v18")
R = Path("results/v18")
V = Path("vault/v18")
CACHE = V / "history.json"
ASSETS = D / "source.json"
WIDTH = 14


def segments():
    for j in range(8):
        lo = 100006789 + j * 680000000
        require(span(j, 0) + 4 * SLICE < lo and lo + WIDTH * SLICE < span(j, 0, True))
        for k in range(WIDTH):
            yield lo + k * SLICE, V / f"segment-{j}-{k}"


def spec():
    ranges = []
    for a, p in segments():
        require(p.stat().st_size == SLICE)
        ranges.append([a, SLICE, digest(p)])
    return {
        "url": URL,
        "ranges": ranges,
        "license": "SmartMem CC BY-NC 4.0, public research replay, no raw redistribution",
    }


def fetch():
    V.mkdir(exist_ok=True, parents=True)
    for (a, p), (start, n, pin) in zip(segments(), read(ASSETS)["ranges"], strict=True):
        require(a == start and n == SLICE)
        if not p.exists() or digest(p) != pin:
            subprocess.run(
                [
                    "curl",
                    "--retry",
                    "3",
                    "--max-time",
                    "200",
                    "-fsSL",
                    "--max-filesize",
                    str(n),
                    "-r",
                    f"{a}-{a + n - 1}",
                    URL,
                    "-o",
                    p,
                ],
                check=True,
            )
        require(digest(p) == pin)


def reduce(raw):
    f = io.BytesIO(raw)
    header = f.readline().decode().strip().split(",")
    cols = (0, 1, 3, 4, 5, 6, 8, 14, 15, 18, 20, 21, 22, 23)
    require(
        [header[i] for i in cols]
        == [
            "BankId",
            "BankgroupId",
            "ChannelId",
            "ColumnId",
            "CpuId",
            "DimmId",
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
    first, last = 10**12, 0
    for line in f:
        stamp = int(line.split(b",", 9)[8])
        first, last = min(first, stamp), max(last, stamp)
    if not last:
        return {"reason": "empty"}
    cutoff = first + DAY
    t = (cutoff + DAY - 1) // DAY * DAY
    if t + 60 * DAY > END:
        return {"reason": "late"}
    f.seek(0)
    f.readline()
    parts, memory, regions, positions, devices, types, hours = (set() for i in range(7))
    addresses, banks, rows, bins = Counter(), Counter(), Counter(), Counter()
    n = recent = final = 0
    latest = 0
    for line in f:
        h = int(line.split(b",", 9)[8])
        if h >= cutoff:
            continue
        r = next(csv.reader([line.decode()]))
        require(len(r) == 24 and h == int(r[8]))
        pos = (r[5], r[3], r[6])
        b = (*pos, r[15], r[1], r[0])
        a = (*b, r[18], r[4])
        parts.add(r[14])
        memory.add(r[22])
        regions.add(r[23])
        positions.add(pos)
        devices.add((*pos, r[20]))
        types.add(r[21])
        hours.add((h - first) // 3600)
        addresses[a] += 1
        rows[a[:-1]] += 1
        banks[b] += 1
        bins[(h - first) // 600] += 1
        n += 1
        recent += h >= cutoff - 21600
        final += h >= cutoff - 3600
        latest = max(latest, h)
    if len(parts) != 1 or len(memory) != 1 or "" in parts | memory:
        return {"reason": "ambiguous"}
    return {
        "part": sha(parts.pop().encode()),
        "memory": memory.pop(),
        "region": sha(encode(sorted(regions))),
        "t": t,
        "tail": last >= t + 60 * DAY,
        "x": [
            n,
            len(hours),
            len(banks),
            len(rows),
            len(addresses),
            max(addresses.values()),
            recent,
            final,
            (cutoff - latest) // 60,
            len(devices),
            len(types),
            len(positions),
            max(rows.values()),
            max(banks.values()),
            max(bins.values()),
            sum(v > 1 for v in addresses.values()),
            (t - cutoff) // 60,
        ],
    }


def extract_one(j):
    slices = list(segments())[j * WIDTH : (j + 1) * WIDTH]
    start = slices[0][0]
    data = b"".join(p.read_bytes() for _, p in slices)
    out = []
    with directory() as z:
        for m in z.infolist():
            s = m.header_offset - start
            if not (
                0 <= s <= len(data) - 30
                and m.filename.startswith("type_A/sn_")
                and m.filename.endswith(".csv")
            ):
                continue
            require(
                data[s : s + 4] == b"PK\x03\x04"
                and m.compress_type == 8
                and not m.flag_bits
            )
            n, extras = struct.unpack_from("<HH", data, s + 26)
            offset = s + 30 + n + extras
            end = offset + m.compress_size
            if end > len(data):
                continue
            require(
                m.file_size < 300_000_000
                and data[s + 30 : s + 30 + n] == m.filename.encode()
            )
            raw = zlib.decompress(data[offset:end], -15)
            require(len(raw) == m.file_size and zlib.crc32(raw) == m.CRC)
            row = reduce(raw)
            del raw
            out.append({"id": sha(Path(m.filename).stem.encode()), "stripe": j, **row})
    print("validated", j, len(out), file=sys.stderr, flush=True)
    return out


def extract():
    require(spec() == read(ASSETS))
    with ProcessPoolExecutor(3) as pool:
        data = [x for rows in pool.map(extract_one, range(8)) for x in rows]
    ids = {r["id"] for r in data}
    with directory() as z:
        old = {
            sha(Path(m).stem.encode())
            for m in z.namelist()
            if m.startswith("type_B/sn_")
        }
    require(len(ids) == len(data) > 0 and not ids & old and len(old) == 7175)
    return data


if __name__ == "__main__":
    os.umask(0o077)
    match sys.argv[1:]:
        case ["spec"]:
            output(spec())
        case ["fetch"]:
            fetch()
        case ["extract"]:
            raw = extract()
            CACHE.write_bytes(encode(raw))
            output({"n": len(raw), "digest": digest(CACHE)})
        case ["verify"]:
            require(encode(extract()) == CACHE.read_bytes())
        case _:
            raise ValueError("spec, fetch, extract or verify")
