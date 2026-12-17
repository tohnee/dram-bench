"""SmartMem type B research-only replication. Never expose IDs or labels to the solver."""

import csv, hashlib, io, json, random, subprocess, zipfile
from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

URL = "https://zenodo.org/records/15516113/files/Smartmem_dataset.zip"
SIZE = 5621070729
DIR = Path("vault/v6")
LOCK = Path("data/v6/field-lock.json")
DAY = 86400
CUTOFF = int(datetime(2024, 2, 1, tzinfo=timezone.utc).timestamp())
END = int(datetime(2024, 6, 1, tzinfo=timezone.utc).timestamp())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def fetch():
    lock = json.loads(LOCK.read_text())
    DIR.mkdir(parents=True, exist_ok=True)

    def chunk(rec):
        a, b, digest = rec
        f = DIR / f"part-{a}"
        if not f.exists() or sha(f) != digest:
            subprocess.run(
                [
                    "curl",
                    "--retry",
                    "3",
                    "-fsSL",
                    "--max-filesize",
                    str(b - a + 1),
                    "-r",
                    f"{a}-{b}",
                    URL,
                    "-o",
                    str(f),
                ],
                check=True,
            )
        if sha(f) != digest or f.stat().st_size != b - a + 1:
            raise ValueError("changed range")

    with ThreadPoolExecutor(3) as tp:
        list(tp.map(chunk, lock["ranges"]))
    with (DIR / "smartmem.partial").open("wb") as out:
        for a, b, h in lock["ranges"]:
            out.seek(a)
            out.write((DIR / f"part-{a}").read_bytes())


def aggregate(full=False):
    path = DIR / "smartmem.partial"
    with path.open("rb") as file:
        for a, b, h in json.loads(LOCK.read_text())["ranges"]:
            file.seek(a)
            if hashlib.sha256(file.read(b - a + 1)).hexdigest() != h:
                raise ValueError("source drift")
    with zipfile.ZipFile(path) as z:
        names = [
            n for n in z.namelist() if n.startswith("type_B/sn_") and n.endswith(".csv")
        ]
        if len(set(names)) != len(names) or len(names) != 7175:
            raise ValueError("unexpected type B population")
        tickets = {}
        for row in csv.DictReader(io.StringIO(z.read("failure_ticket.csv").decode())):
            if row["sn_type"] == "B":
                ident = row["sn_name"]
                if ident in tickets:
                    raise ValueError("duplicate ticket")
                tickets[ident] = int(row["alarm_time"])
        if len(tickets) != 68 or not set(tickets) <= {Path(n).stem for n in names}:
            raise ValueError("unmatched ticket")
        rows = []
        for name in names:
            ident = Path(name).stem
            total = recent = 0
            days, banks, locations = set(), set(), set()
            with z.open(name) as f:
                cols = f.readline().decode().strip().split(",")
                if [cols[i] for i in (0, 1, 4, 8, 15, 18)] != [
                    "BankId",
                    "BankgroupId",
                    "ColumnId",
                    "LogTime",
                    "RankId",
                    "RowId",
                ]:
                    raise ValueError("schema drift")
                for line in f:
                    a = line.split(b",", 19)
                    when = int(a[8])
                    if not CUTOFF - 31 * DAY <= when < CUTOFF:
                        continue
                    total += 1
                    days.add(when // DAY)
                    recent += int(when >= CUTOFF - 7 * DAY)
                    banks.add((a[15], a[1], a[0]))
                    locations.add((a[15], a[1], a[0], a[18], a[4]))
            alarm = tickets.get(ident, END)
            if total and alarm >= CUTOFF:
                rows.append(
                    (
                        ident,
                        [total, recent, len(days), len(banks), len(locations)],
                        int(alarm < END),
                    )
                )
    if full:
        return [(v, y) for _, v, y in rows]
    rng = random.Random(220617)
    groups = {v: sorted(x for x in rows if x[2] == v) for v in [0, 1]}
    for g in groups.values():
        rng.shuffle(g)
    pairs = []
    for a, b in zip(groups[1], groups[0]):
        sides = [a, b]
        rng.shuffle(sides)
        pairs.append(
            dict(
                left=sides[0][1], right=sides[1][1], target="A" if sides[0][2] else "B"
            )
        )
    return dict(
        modules=len(names),
        tickets=len(tickets),
        eligible=len(rows),
        future_tickets=len(groups[1]),
        prior=sum(v < CUTOFF for v in tickets.values()),
        pairs=pairs,
    )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["fetch"]:
        fetch()
    elif sys.argv[1:]:
        raise SystemExit("expected fetch or no arguments")
    data = aggregate()
    (DIR / "field.private.json").write_text(json.dumps(data))
    print({k: v for k, v in data.items() if k != "pairs"})


def cohort():
    rows = aggregate(True)
    npos = sum(y for x, y in rows)
    out = {}
    for i, k in enumerate(["count", "last_week", "days", "banks", "addresses"]):
        pos = [v[i] for v, y in rows if y]
        neg = [v[i] for v, y in rows if not y]
        auc = (
            sum((x > y) + 0.5 * (x == y) for x in pos for y in neg)
            / len(pos)
            / len(neg)
        )
        # Include every tie at the alert boundary.
        threshold = sorted([x[i] for x, y in rows], reverse=True)[len(rows) // 20]
        selected = [y for v, y in rows if v[i] >= threshold]
        out[k] = dict(
            auc=round(auc, 5),
            alerts=len(selected),
            hits=sum(selected),
            precision=round(sum(selected) / len(selected), 5),
            recall=round(sum(selected) / npos, 5),
        )
    return dict(
        modules=len(rows), outcomes=npos, policy="top 5% incl ties", results=out
    )
