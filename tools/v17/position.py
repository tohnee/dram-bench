"""Post-hoc, aggregate-only location audit. Does not alter sealed inputs or predictions."""

import csv
import io
import struct
import sys
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from v11.core import digest, encode, output, read, require, sha

from v17 import source
from v17.field import attach, div, quota

RESULT = Path("results/v17/position.json")
PANELS = ("primary", "replica")


def inspect(raw, row):
    t = row["t"]
    f = io.BytesIO(raw)
    header = f.readline().decode().strip().split(",")
    require(
        [header[k] for k in (3, 5, 6, 8)] == ["ChannelId", "CpuId", "DimmId", "LogTime"]
    )
    positions = set()
    all_seen = set()
    loc_addresses = Counter()
    original = Counter()
    obs = []
    latest = 0
    for line in f:
        cols = line.split(b",", 9)
        h = int(cols[8])
        latest = max(latest, h)
        loc = (cols[5], cols[3], cols[6])
        require(all(x.isdigit() for x in loc))
        all_seen.add(loc)
        if h < t:
            r = next(csv.reader([line.decode()]))
            require(
                len(r) == 24
                and h == int(r[8])
                and loc == tuple(r[k].encode() for k in (5, 3, 6))
            )
            positions.add(loc)
            address = (r[15], r[1], r[0], r[18], r[4])
            original[address] += 1
            loc_addresses[loc, address] += 1
            obs.append((h, *address, r[20], r[21]))
    require(obs and min(r[0] for r in obs) + source.DAY == t)
    require(
        row["x"] == source.features(obs, t)
        and row["tail"] == (latest >= t + 60 * source.DAY)
    )
    return {
        "multi": len(positions) > 1,
        "later_additional": bool(all_seen - positions),
        "cpu_varies": len({z[0] for z in positions}) > 1,
        "channel_varies": len({z[1] for z in positions}) > 1,
        "dimm_varies": len({z[2] for z in positions}) > 1,
        "address_collision": len(loc_addresses) > len(original),
        "bank_collision": len({(loc, a[:3]) for loc, a in loc_addresses}) > row["x"][2],
        "peak_overcount": max(loc_addresses.values()) < max(original.values()),
        "distinct_with_position": len(loc_addresses),
        "peak_with_position": max(loc_addresses.values()),
    }


def stripe(job):
    j, second, rows = job
    data = b"".join(
        source.segment(j, k, second).read_bytes() for k in range(2 if second else 4)
    )
    found = {}
    with source.directory() as z:
        for m in z.infolist():
            start = m.header_offset - source.span(j, 0, second)
            if (
                start < 0
                or start + 30 > len(data)
                or not m.filename.startswith("type_A/sn_")
            ):
                continue
            key = sha(Path(m.filename).stem.encode())
            if key not in rows:
                continue
            n, e = struct.unpack_from("<HH", data, start + 26)
            offset = start + 30 + n + e
            require(
                data[start : start + 4] == b"PK\x03\x04"
                and data[start + 30 : start + 30 + n] == m.filename.encode()
            )
            require(
                offset + m.compress_size <= len(data)
                and m.file_size < 300_000_000
                and key not in found
            )
            raw = zlib.decompress(data[offset : offset + m.compress_size], -15)
            require(len(raw) == m.file_size and zlib.crc32(raw) == m.CRC)
            found[key] = inspect(raw, rows[key])
            del raw
    require(found.keys() == rows.keys())
    print("position audit", j, second, len(found), file=sys.stderr, flush=True)
    return found


def group(rows):
    n = len(rows)
    positive = sum(r["y"] for r in rows)
    return {
        "n": n,
        "registered": positive,
        "rate": div(positive, n),
        "without_tail_negative": sum(not r["tail"] and not r["y"] for r in rows),
    }


def panel(rows, details):
    for r in rows:
        r.update(details[r["id"]])
    counts = {
        key: sum(int(r[key]) for r in rows)
        for key in (
            "cpu_varies",
            "channel_varies",
            "dimm_varies",
            "address_collision",
            "bank_collision",
            "peak_overcount",
        )
    }
    groups = {
        label: group([r for r in rows if r["multi"] == flag])
        for flag, label in enumerate(("single", "multiple"))
    }
    post = {
        label: group([r for r in rows if r["later_additional"] == flag])
        for flag, label in enumerate(("unchanged", "additional"))
    }
    q = {}
    y = [r["y"] for r in rows]
    for name, column in (("distinct", 4), ("peak", 5)):
        for mode in ("original", "with_position"):
            z = [
                r["x"][column] if mode == "original" else r[name + "_with_position"]
                for r in rows
            ]
            q[name + "_" + mode] = quota(z, y, len(rows) // 20)
    vectors = Counter(tuple(r["x"]) for r in rows)
    return {
        "all": group(rows),
        "first_day": groups,
        "post_decision_sensitivity_only": post,
        "first_day_counts": counts,
        "distinct_vectors": len(vectors),
        "largest_tie": max(vectors.values()),
        "exploratory_5pct": q,
    }


def reproduce():
    out = {
        "scope": "post-hoc position audit; same public source; no new model sessions",
        "rankable": False,
        "enterprise": "pending",
        "panels": {},
    }
    used = set()
    tickets = source.labels()
    jobs = []
    panels = []
    for second in (False, True):
        asset = source.SECOND if second else source.ASSETS
        path = source.SECOND_CACHE if second else source.CACHE
        require(read(asset) == source.spec(second))
        data = read(path)
        ids = {r["id"] for r in data}
        require(len(ids) == len(data) and not used.intersection(ids))
        used.update(ids)
        rows = attach([r for r in data if "x" in r], tickets)
        panels.append((rows, digest(path), digest(asset)))
        for j in range(8):
            jobs.append((j, second, {r["id"]: r for r in rows if r["stripe"] == j}))
    with ProcessPoolExecutor(max_workers=4) as pool:
        details = {k: v for d in pool.map(stripe, jobs) for k, v in d.items()}
    for label, (rows, cache, pin) in zip(PANELS, panels, strict=True):
        out["panels"][label] = {"cache": cache, "material": pin, **panel(rows, details)}
    return out


def validate(report):
    require(report["enterprise"] == "pending" and report["rankable"] is False)
    require(set(report["panels"]) == set(PANELS))
    summary = {}
    for label, p in report["panels"].items():
        replica = label == "replica"
        methods = read(RESULT.parent / ("secondary.json" if replica else "field.json"))
        cohort = methods if replica else methods["cohort"]
        receipt = read(
            RESULT.parent / ("replica-votes.json" if replica else "predictions.json")
        )
        require(p["cache"] == receipt["cache"] and p["material"] == receipt["material"])
        require(p["material"] == digest(source.SECOND if replica else source.ASSETS))
        total = p["all"]
        n, b = total["n"], total["registered"]
        require(
            n == cohort["n"]
            and b == cohort["positives"]
            and total["without_tail_negative"] == cohort["without_tail_negative"]
        )
        for key, names in (
            ("first_day", {"single", "multiple"}),
            ("post_decision_sensitivity_only", {"unchanged", "additional"}),
        ):
            require(set(p[key]) == names)
            for g in [total, *p[key].values()]:
                require(
                    all(
                        type(g[k]) is int and g[k] >= 0
                        for k in ("n", "registered", "without_tail_negative")
                    )
                )
                require(
                    g["registered"] + g["without_tail_negative"] <= g["n"]
                    and g["rate"] == div(g["registered"], g["n"])
                )
            for k in ("n", "registered", "without_tail_negative"):
                require(total[k] == sum(g[k] for g in p[key].values()))
        m = p["first_day"]["multiple"]["n"]
        c = p["first_day_counts"]
        require(all(type(v) is int and 0 <= v <= m for v in c.values()))
        require(c["peak_overcount"] <= c["address_collision"] <= c["bank_collision"])
        require(c["cpu_varies"] + c["channel_varies"] + c["dimm_varies"] >= m)
        require(0 < p["distinct_vectors"] <= n and 0 < p["largest_tie"] <= n)
        require(p["distinct_vectors"] * p["largest_tie"] >= n)
        for q in p["exploratory_5pct"].values():
            k = n // 20
            require(
                q["review"] == k
                and 0
                <= q["hit_range"][0]
                <= q["hits"]
                <= q["hit_range"][1]
                <= min(k, b)
            )
            require(
                q["precision"] == div(q["hits"], k) and q["recall"] == div(q["hits"], b)
            )
        control = methods["methods"]["addresses"]["all"]
        require(
            p["exploratory_5pct"]["distinct_original"]
            == dict(control["queues"]["5"], AP=control["AP"])
        )
        summary[label] = {
            "n": n,
            "multi_position": m,
            "address_collision": c["address_collision"],
            "registered_multi": p["first_day"]["multiple"]["registered"],
        }
    return {**summary, "post_hoc": True, "enterprise": "pending", "rankable": False}


def verify(native=False):
    report = read(RESULT)
    summary = validate(report)
    require(
        sha(encode(report))
        == "547035aeb1c3fb033543d2d2d03f119c8e452804ac097323ad178f45af0bcf45"
    )
    if native:
        require(encode(report) == encode(reproduce()))
    return summary


if __name__ == "__main__":
    if sys.argv[1:] == ["--reproduce"]:
        output(reproduce())
    else:
        require(sys.argv[1:] in ([], ["--native"]))
        output(verify(native=bool(sys.argv[1:])))
