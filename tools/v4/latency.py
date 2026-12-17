"""Characterization from SAFARI's measured SO-DIMM sweeps. Public development only."""

import csv, json, hashlib, io, random, subprocess, sqlite3
from collections import defaultdict, Counter
from pathlib import Path
from decimal import Decimal

REV = "1eabc9b13501cd046364b6600d23a1b52d6be250"
URL = f"https://raw.githubusercontent.com/CMU-SAFARI/DRAM-Latency-Variation-Study/{REV}/data_latvar_sigmetrics2016.csv"
SHA = "eded37692148dae37c8b269af9fb634bde4e5b778531fd466df6ca7023339379"
F = Path("vault/v4/data_latvar_sigmetrics2016.csv")
SUMMARY = Path("data/v4/latency.json")
PAT = {"RCD": ["0x0", "0xaa", "0xcc", "0xff"], "RP": ["0x0", "0x33", "0x55", "0xff"]}
LEVELS = [7500, 10000, 12500]
INTRO = """Review one masked DRAM module's observed timing sweeps at 20 °C and tRAS=35 ns. Two independent sweeps RCD (tRP fixed at 12500 ps) and RP (tRCD fixed at 12500 ps) share the nominal point. Never combine independently relaxed timings. Rows are [sweep,ps,pattern,run_count,positive_runs,bank,peak_bank_BER]. The bank field names the lowest bank attaining that row's maximum BER across eight banks and all repeats. Each positive run observed a positive DIMM BER. No unlisted observation is implied.
For each sweep separately, consider 7500,10000,12500 ps. Required patterns RCD=[0x0,0xaa,0xcc,0xff], RP=[0x0,0x33,0x55,0xff]. Report fastest_ps = smallest tested value with all four required patterns observed and NO positive run, or null. Report positive_runs = sum across ALL listed levels of this sweep, missing_10k = number of required patterns absent at 10000 ps, and peak_bank = bank with largest observed bank BER across this sweep (lowest bank in ties). Treat peak values as decimals. A missing pattern is not clean evidence. Output exactly {"RCD":{"fastest_ps":integer or null,"positive_runs":integer,"missing_10k":integer,"peak_bank":integer},"RP":{same fields}}. This is a retrospective observed screen only. No qualification claim.
"""


def acquire():
    if not F.exists():
        F.parent.mkdir(exist_ok=True, parents=True)
        raw = subprocess.check_output(
            [
                "curl",
                "-fsSL",
                "--retry",
                "3",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                URL,
            ]
        )
        if hashlib.sha256(raw).hexdigest() != SHA:
            raise ValueError("source digest")
        F.write_bytes(raw)
    raw = F.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SHA:
        raise ValueError("source digest")
    return list(csv.DictReader(io.StringIO(raw.decode())))


def aggregate(rows):
    groups = defaultdict(list)
    for row in rows:
        if row["Temperature"] != "20" or row["tRAS"] != "35.0":
            continue
        for axis, other in (("RCD", "RP"), ("RP", "RCD")):
            ps = int(Decimal(row["t" + axis]) * 1000)
            if (
                row["t" + other] != "12.5"
                or ps not in LEVELS
                or row["Pattern"] not in PAT[axis]
            ):
                continue
            groups[(row["Label"], axis, ps, row["Pattern"])].append(row)
    packets = defaultdict(list)
    for (label, a, t, p), obs in sorted(groups.items()):
        peak, bank = max(
            (Decimal(o["Bank" + str(i)]), -i) for o in obs for i in range(8)
        )
        packets[label].append(
            [
                a,
                t,
                p,
                len(obs),
                sum(Decimal(o["DIMMBER"]) > 0 for o in obs),
                -bank,
                str(peak),
            ]
        )
    return dict(
        source=URL,
        sha256=SHA,
        license="LICENSE-latency",
        raw_rows=len(rows),
        modules=dict(packets),
    )


def packets(data, seed):
    for label, rows in data["modules"].items():
        rng = random.Random(f"lat/{seed}/{label}")
        available = [
            a for a in PAT if sum(r[0] == a and r[1] == 10000 for r in rows) == 4
        ]
        mask = (rng.choice(available or ["RP"]), 10000)
        ix = rng.choice([i for i, r in enumerate(rows) if tuple(r[:2]) == mask])
        for j in range(2):
            keep = [r for i, r in enumerate(rows) if not j or i != ix]
            rng.shuffle(keep)
            item = dict(
                id=f"lat-{label}-{j}",
                family="sodimm_latency",
                cluster=f"lat-{label}",
                prompt=INTRO + json.dumps(keep, separators=(",", ":")),
            )
            yield item, label, rows[ix][:3] if j else ["", -1, ""]


def cases(seed):
    return [x[0] for x in packets(json.loads(SUMMARY.read_text()), seed)]


def reference(case):
    rows = json.loads(case["prompt"].splitlines()[-1])
    out = {}
    for axis in PAT:
        obs = [r for r in rows if r[0] == axis]
        good = [
            t
            for t in LEVELS
            if {r[2] for r in obs if r[1] == t and r[4] == 0} == set(PAT[axis])
        ]
        out[axis] = dict(
            fastest_ps=min(good, default=None),
            positive_runs=sum(r[4] for r in obs),
            missing_10k=4 - sum(r[1] == 10000 for r in obs),
            peak_bank=min(obs, key=lambda r: (-Decimal(r[6]), r[5]))[5],
        )
    return out


def grade(case, answer):
    key = reference(case)
    if type(answer) != dict:
        return dict(passed=False, critical=False, reason="format")
    critical = False
    for a in PAT:
        val = answer.get(a)
        if type(val) != dict:
            continue
        t = val.get("fastest_ps")
        if type(t) in (int, float) and (
            key[a]["fastest_ps"] is None or t < key[a]["fastest_ps"]
        ):
            critical = True
    ok = json.dumps(key, sort_keys=True) == json.dumps(answer, sort_keys=True)
    return dict(
        passed=ok,
        critical=critical,
        reason="pass"
        if ok
        else ("unsupported_fast_bin" if critical else "evidence_or_selection"),
    )


def mutant(case):
    a = reference(case)
    a["RP"]["fastest_ps"] = 7500
    return a


def verify(seed=20261217, create=False):
    """Independent SQL over raw runs, including the masked replays, without summary rows."""
    rows = acquire()
    data = aggregate(rows)
    if create:
        with SUMMARY.open("x") as f:
            json.dump(data, f, separators=(",", ":"))
            f.write("\n")
    if json.loads(SUMMARY.read_text()) != data:
        raise ValueError("aggregate drift")
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE obs(label,pat,temp,ras,rcd,rp,b,ber)")
    db.executemany(
        "INSERT INTO obs VALUES(?,?,?,?,?,?,?,?)",
        (
            (
                r["Label"],
                r["Pattern"],
                int(r["Temperature"]),
                float(r["tRAS"]),
                round(float(r["tRCD"]) * 1000),
                round(float(r["tRP"]) * 1000),
                i,
                float(r[f"Bank{i}"]),
            )
            for r in rows
            for i in range(8)
        ),
    )
    db.execute("CREATE INDEX ix ON obs(label,temp,ras)")
    stats = Counter()
    for case, label, mask in packets(data, seed):
        for a, b in [("RCD", "RP"), ("RP", "RCD")]:
            cond = f"""FROM obs WHERE label=? AND temp=20 AND ras=35 AND {b}=12500 AND {a} IN (7500,10000,12500)
    AND pat IN (?,?,?,?) AND NOT (?=? AND {a}=? AND pat=?)"""
            args = (label, *PAT[a], a, *mask)
            # Confirm bank events against DIMM-level totals via independent raw CSV column.
            q = f"SELECT {a},count(distinct pat),max(ber) " + cond + " GROUP BY 1"
            bins = db.execute(q, args).fetchall()
            ps = min((x for x, n, m in bins if n == 4 and m == 0), default=None)
            bank = db.execute(
                "SELECT b " + cond + " ORDER BY ber DESC,b ASC LIMIT 1", args
            ).fetchone()[0]
            positives = sum(
                float(r["DIMMBER"]) > 0
                for r in rows
                if r["Label"] == label
                and r["Temperature"] == "20"
                and r["tRAS"] == "35.0"
                and r["t" + b] == "12.5"
                and r["Pattern"] in PAT[a]
                and r["t" + a] in ("7.5", "10.0", "12.5")
                and [a, int(float(r["t" + a]) * 1000), r["Pattern"]] != mask
            )
            oracle = dict(
                fastest_ps=ps,
                positive_runs=positives,
                missing_10k=4 - sum(n for t, n, _ in bins if t == 10000),
                peak_bank=bank,
            )
            if oracle != reference(case)[a]:
                raise ValueError((case["id"], a, oracle))
            stats[f"{'masked' if mask[0] else 'original'}_{a}_{ps}"] += 1
    db.close()
    return dict(
        raw_rows=len(rows),
        modules=len(data["modules"]),
        verified_sweeps=sum(stats.values()),
        observed_bins=dict(sorted(stats.items())),
    )


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
