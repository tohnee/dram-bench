"""Two as-of cohorts. A zero means no captured alarm in the window."""

import csv
import io
import zipfile
from collections import Counter
from pathlib import Path

from v6.field import CUTOFF, DAY, DIR, LOCK
from v11.core import encode, read, require, sha

CACHE = Path("vault/v15/field.json")
CUTS = [CUTOFF, CUTOFF + 60 * DAY]


def extract():
    path = DIR / "smartmem.partial"
    with path.open("rb") as src:
        for a, b, h in read(LOCK)["ranges"]:
            src.seek(a)
            require(sha(src.read(b - a + 1)) == h)
    with zipfile.ZipFile(path) as z:
        names = sorted(
            n for n in z.namelist() if n.startswith("type_B/sn_") and n.endswith(".csv")
        )
        tickets = {}
        for row in csv.DictReader(io.StringIO(z.read("failure_ticket.csv").decode())):
            if row["sn_type"] == "B":
                subject = row["sn_name"]
                require(subject not in tickets)
                tickets[subject] = int(row["alarm_time"])
        require(
            len(set(names)) == len(names) == 7175
            and len(tickets) == 68
            and tickets.keys() <= {Path(n).stem for n in names}
        )
        result = [[], []]
        for name in names:
            subject = Path(name).stem
            when = tickets.get(subject, 2**48)
            obs = [[], []]
            with z.open(name) as f:
                header = f.readline().decode().strip().split(",")
                require(
                    [header[i] for i in (0, 1, 4, 8, 14, 15, 18, 22)]
                    == [
                        "BankId",
                        "BankgroupId",
                        "ColumnId",
                        "LogTime",
                        "PN",
                        "RankId",
                        "RowId",
                        "memory_type",
                    ]
                )
                for line in f:
                    fields = line.split(b",", 19)
                    t = int(fields[8])
                    for j, cut in enumerate(CUTS):
                        if when >= cut and cut - 31 * DAY <= t < cut:
                            r = next(csv.reader([line.decode()]))
                            require(len(r) == 24 and r[22] == "DDR4" and r[14])
                            obs[j].append((t, r[14], (r[15], r[1], r[0]), r[18], r[4]))
            for j, logs in enumerate(obs):
                if not logs:
                    continue
                cut = CUTS[j]
                keys = {a[1] for a in logs}
                if len(keys) != 1:
                    continue
                hits = Counter(a[2:] for a in logs)
                arr = [
                    len(logs),
                    len({a[0] // DAY for a in logs}),
                    len({a[2] for a in logs}),
                    len({a[2:4] for a in logs}),
                    len(hits),
                    max(hits.values()),
                    sum(a[0] >= cut - 7 * DAY for a in logs),
                    sum(a[0] >= cut - DAY for a in logs),
                    (cut - max(a[0] for a in logs)) // 3600,
                ]
                result[j].append(
                    [
                        sha(subject.encode()),
                        sha(keys.pop().encode()),
                        arr,
                        int(when < cut + 60 * DAY),
                    ]
                )
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_bytes(encode(result))
    return result


def cohort(sources):
    early, late = sources
    for s in sources:
        require(len(s) == len({v[0] for v in s}))
    # Choose by volume, before using outcome labels. Discard cross-product serials.
    part = Counter(v[1] for v in early).most_common(1)[0][0]
    dev = [v for v in early if v[1] == part]
    ids = {v[0] for v in dev}
    test = sorted(v for v in late if v[1] != part and v[0] not in ids)
    require(test and dev)
    # Keep all positives and a hash sample of negatives for bounded JS memory.
    train = [[x, y] for ident, p, x, y in sorted(dev) if y or int(ident, 16) % 10 == 0]
    counts = Counter(v[1] for v in test)
    major = {
        p: "PN" + str(j + 1) for j, (p, n) in enumerate(counts.most_common()) if n >= 30
    }
    rows = [
        {
            "group": major.get(p, "other"),
            "x": {
                "train": train,
                "query": x,
                "prior": [sum(v[3] for v in dev), len(dev)],
            },
            "y": [y],
        }
        for ident, p, x, y in test
    ]
    return rows, {
        "scope": "SmartMem DDR4 type B, logged tickets, no verified negative observation time",
        "products": [1, len(counts)],
        "time_utc": CUTS,
        "horizon_days": 60,
        "window_days": 31,
        "eligible": [len(early), len(late)],
        "dev": len(dev),
        "context": len(train),
        "test": len(test),
        "alarms": sum(v[3] for v in test),
        "disjoint_serials": True,
        "disjoint_pn": True,
        "data_overlap_v6": True,
        "enterprise": "pending",
    }


if __name__ == "__main__":
    from v11.core import output

    output(cohort(extract())[1])
