"""Synthetic WAT-to-FT and tester-mix diagnostics. No JEDEC or fab sign-off.

The prompt is the sole evidence used by both the Python and SQLite graders.
As-of filtering happens before delivery, including removal of late records.
"""

import argparse
import hashlib
import json
import random
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path

SEED = 20261217
SEP = "\nTABLES\n"
CHAIN, MIX = "chain-yield", "mix-shift"
RULES = {
    CHAIN: """Synthetic DRAM engineering review. Apply ONLY these local conventions, not production limits. At cutoff C the following unordered tables contain only posted records.
Target lot only. Wafer IDs and die IDs are local: join on the full (lot,wafer,die). die_map is the planned CP population [lot,wafer,die]. wat=[lot,wafer,sampled,posted,monitor_nA]. cp=[lot,wafer,die,tested,posted,bin]. assembly=[serial,lot,wafer,die,posted] with one die per package and at most one package per die; serial is global. ft=[serial,tested,posted,bin]. All times are minutes. No ties within a key. Select the latest WAT sample by sampled time even if null. Order CP/FT by tested time, never posting time.
At both CP and FT, ignore X (void). P pass, R retestable failure, H hard failure. Per die or serial with a nonvoid test count tested once. First pass means first nonvoid was P. Final pass means latest nonvoid was P AND no nonvoid H anywhere in that history. Only packages whose die is CP final pass are eligible for FT. List every other target package serial as blocked; ignore its FT tests.
Return exactly one JSON object keyed by each target wafer. Values are {"cp":[planned,tested,firstPass,finalPass],"ft":[eligible,tested,firstPass,finalPass],"blocked":[sorted serials],"bp":[CPfirst,CPfinal,FTfirst,FTfinal,flow],"action":"HOLD" or "RECHECK" or "CLEAR"}. Counts and rates are integers. For stage rates divide the corresponding pass count by tested (null if zero). For flow divide FT final passes by all planned CP dies. Multiply by 10000 and floor once.
HOLD takes precedence for ANY blocked serial, latest WAT monitor strictly above limit_nA, or complete CP or FT with final rate below floor_bp. Stage complete means tested equals that stage's first count and is positive. Otherwise RECHECK if WAT absent or latest null, either stage incomplete, or some CP final pass lacks a visible package. Otherwise CLEAR. These are wafer review flags, never shipping permission.""",
    MIX: """Synthetic lot review at cutoff C. Exercise flags only. All data are as posted by C. Do not infer causation. lots=[lot,period,route] with B=baseline and N=new; use ONLY the requested route. wafers=[lot,wafer,FTtester,cpFinalPass,ftTested,ftFinalPass]. Wafer IDs are lot-local. Each row refers to a disjoint wafer. Counts already deduplicated across retests. Two specified testers.
Aggregate counts BEFORE taking ratios. Yield = ftFinalPass / ftTested, undefined on zero. For each tester find the yield drop B minus N. Also compute raw drop using pooled counts per period and standardized drop using the equally weighted mean of both tester drops. For display multiply each exact drop by 10000 and floor toward negative infinity, with null for undefined. Never floor intermediate values. A missing cell has zero counts. A standardized drop with missing inputs is null.
Return only {"drop_bp":[raw,standardized,firstTester,secondTester],"unsupported":[sorted strings period+"/"+tester],"action":flag}. List each period/tester cell with ftTested <20 OR ftTested <90% of cpFinalPass. Report observed drops even when support is weak.
Ordered flags: INSUFFICIENT if unsupported nonempty. Else QUARANTINE if BOTH tester drops >=500 bp. Else CHECK_TESTER if either >=500 bp. Else MIX_SHIFT if raw >=500 bp and both tester drops <=0. Else REVIEW if raw >=500 bp. Else STABLE. A change in shares can hide or reverse the direction of a pooled signal.""",
}


def _ids(rng, letter, n):
    return [letter + str(x) for x in rng.sample(range(100, 999), n)]


def _snapshot(data):
    """The posted timestamp immediately precedes bin/monitor in event tables."""
    d = data.copy()
    for k, pos in (("cp", -2), ("ft", -2), ("wat", -2), ("assembly", -1)):
        d[k] = [r for r in d[k] if r[pos] <= d["C"]]
    return d


def _chain(rng, mode, flip):
    lot, decoy = _ids(rng, "L", 2)
    wafers = _ids(rng, "W", 2)
    dies = _ids(rng, "D", 4)
    packages = iter(_ids(rng, "S", 12))
    t = rng.randrange(140, 261)
    lim = rng.randint(45, 62)
    d = {
        "C": t,
        "target": lot,
        "limit_nA": lim,
        "floor_bp": 7500,
        "die_map": [],
        "wat": [],
        "cp": [],
        "assembly": [],
        "ft": [],
    }
    for j, (l, w) in enumerate(
        ((lot, wafers[0]), (lot, wafers[1]), (decoy, wafers[0]))
    ):
        k = mode if not j else -1
        older = None if k == 1 else lim - 4
        cur = lim + flip if k == 0 else lim - 2
        if j == 2 or (j == 1 and mode in (0, 4, 7)):
            cur = lim + 10
        if j == 1 and mode in (3, 5):
            cur = None
        d["wat"].extend(
            [
                [l, w, t - 120, t - 12, older],
                [l, w, t - 110, t + flip if k == 1 else t - 96, cur],
                [l, w, t - 100, t + 2, lim + 1],
            ]
        )
        for i, die in enumerate(dies):
            key = [l, w, die]
            d["die_map"].append(key)
            serial = next(packages)
            initial = "R" if i == 0 else "P"
            if i == 0 and k == 2 and flip:
                initial = "H"
            if i == 3 and k == 5 and flip:
                initial = "R"
            if i == 3 and k == 6:
                initial = "X" if flip else "R"
            d["cp"].append(key + [t - 90, t - 38, initial])
            if i == 0:
                d["cp"].append(key + [t - 70, t - 62, "P"])
            d["cp"].extend([key + [t - 60, t - 50, "X"], key + [t - 55, t + 9, "H"]])
            if k in (5, 6) and i == 3:
                continue
            d["assembly"].append(
                [serial, *key, t + flip if k == 7 and i == 0 else t - 35]
            )
            b = "R" if i == 1 else "P"
            if k == 3 and (i == 3 or (i == 2 and flip)):
                b = "R"
            if k == 4 and i == 2 and flip:
                b = "X"
            if j == 2 or (j == 1 and mode == 2 and i == 1):
                b = "H"
            if j == 1 and mode == 6:
                b = "X"
            d["ft"].append([serial, t - 25, t - 7, b])
            if i == 1 and not (j == 1 and mode == 6):
                d["ft"].append([serial, t - 15, t - 11, "P"])
            d["ft"].append([serial, t - 4, t + 5, "H"])
    for k in ("cp", "ft", "wat", "assembly", "die_map"):
        rng.shuffle(d[k])
    return d


def _mix(rng, mode, flip):
    # Each triple is (passed CP, tested FT, passed FT). Some rows intentionally
    # produce Simpson reversals or incomplete evidence at the decision point.
    x, y = _ids(rng, "T", 2)
    rows = [
        [(100, 100, 96), (100, 100, 75), (100, 100, 91), (100, 100, 70 + flip)],
        [(100, 100, 96), (100, 100, 75), (100, 100, 92 - flip), (100, 100, 75)],
        [(180, 180, 171), (20, 20, 16), (20, 20, 19), (180, 180, 144 - flip)],
        [(180, 180, 171), (20, 20, 16), (20, 20, 19), (200 + flip, 180, 144)],
        [(100, 100, 96), (100, 100, 74), (100, 100, 91), (111 + flip, 100, 69)],
        [(100, 100, 96), (100, 100, 74), (111 + flip, 100, 96), (100, 100, 74)],
        [(180, 180, 171), (20, 20, 16), (180, 180, 170), (20, 20 - flip, 14)],
        [(20, 20, 19), (180, 180, 135), (180, 180, 162), (20, 20, 14 + flip)],
    ][mode]
    route, bad = _ids(rng, "R", 2)
    m = {
        "C": rng.randrange(200, 500),
        "route": route,
        "testers": [x, y],
        "lots": [],
        "wafers": [],
    }
    for l, period, rc, cells in zip(
        _ids(rng, "L", 3),
        ["B", "N", "N"],
        [route, route, bad],
        [rows[:2], rows[2:], [(400, 400, 9), (400, 400, 400)]],
    ):
        m["lots"].append([l, period, rc])
        for idx, (cp, n, g) in enumerate(cells):
            # Unequal wafer sizes make averaging individual wafer yields wrong.
            m["wafers"].append([l, 2 * idx + 1, [x, y][idx], 9, 9, 9])
            m["wafers"].append([l, 2 * idx + 2, [x, y][idx], cp - 9, n - 9, g - 9])
    rng.shuffle(m["wafers"])
    rng.shuffle(m["lots"])
    return m


def cases(seed=SEED):
    out = []
    for fam, gen in ((CHAIN, _chain), (MIX, _mix)):
        for i in range(8):
            key = f"manufacturing/v5/{fam}/{seed}/{i}"
            cluster = "flow-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            for flip in (0, 1):
                d = gen(random.Random(key), i, flip)
                if fam == CHAIN:
                    d = _snapshot(d)
                prompt = RULES[fam] + SEP + json.dumps(d, separators=(",", ":"))
                out.append(
                    {
                        "id": "flow-"
                        + hashlib.sha256(prompt.encode()).hexdigest()[:20],
                        "family": fam,
                        "cluster": cluster,
                        "prompt": prompt,
                    }
                )
    return sorted(out, key=lambda r: r["id"])


def _stage(keys, events):
    histories = defaultdict(list)
    for unit, tested, b in events:
        if unit in keys and b != "X":
            histories[unit].append((tested, b))
    first = {k for k, h in histories.items() if min(h)[1] == "P"}
    final = {
        k
        for k, h in histories.items()
        if max(h)[1] == "P" and all(b != "H" for _, b in h)
    }
    return [len(keys), len(histories), len(first), len(final)], final


def _chain_ref(d):
    lot = d["target"]
    result = {}
    for wafer in sorted({w for l, w, k in d["die_map"] if l == lot}):
        dies = {k for l, w, k in d["die_map"] if (l, w) == (lot, wafer)}
        wat = max(
            ((ts, value) for l, w, ts, _, value in d["wat"] if (l, w) == (lot, wafer)),
            default=(0, None),
        )[1]
        cp, passing_dies = _stage(
            dies,
            [(k, ts, b) for l, w, k, ts, _, b in d["cp"] if (l, w) == (lot, wafer)],
        )
        links = {s: k for s, l, w, k, _ in d["assembly"] if (l, w) == (lot, wafer)}
        blocked = sorted(s for s, k in links.items() if k not in passing_dies)
        ft, _ = _stage(
            set(links) - set(blocked), [(s, ts, b) for s, ts, _, b in d["ft"]]
        )
        rates = [
            10000 * v[i] // v[1] if v[1] else None for v in (cp, ft) for i in (2, 3)
        ]
        rates.append(10000 * ft[3] // cp[0])
        complete = [v[0] == v[1] > 0 for v in (cp, ft)]
        hold = (
            blocked
            or (wat is not None and wat > d["limit_nA"])
            or any(ok and rates[k] < d["floor_bp"] for ok, k in zip(complete, [1, 3]))
        )
        pending = wat is None or not all(complete) or cp[3] != ft[0]
        action = "HOLD" if hold else "RECHECK" if pending else "CLEAR"
        result[wafer] = {
            "cp": cp,
            "ft": ft,
            "blocked": blocked,
            "bp": rates,
            "action": action,
        }
    return result


def _mix_ref(d):
    lookup = {l: period for l, period, r in d["lots"] if r == d["route"]}
    gaps = []
    bad = []
    for period in ("B", "N"):
        agg = []
        for tester in d["testers"]:
            rows = [
                r[3:]
                for r in d["wafers"]
                if lookup.get(r[0]) == period and r[2] == tester
            ]
            c, n, y = (sum(row[i] for row in rows) for i in range(3))
            if n < 20 or n * 10 < 9 * c:
                bad.append(period + "/" + tester)
            agg.append((n, y))
        n, y = map(sum, zip(*agg))
        gaps.append([Fraction(g, t) if t else None for t, g in [(n, y)] + agg])
    loss = [
        (b - n) * 10000 if b is not None and n is not None else None
        for b, n in zip(*gaps)
    ]
    raw, a, b = loss
    std = None if a is None or b is None else (a + b) / 2
    action = (
        "INSUFFICIENT"
        if bad
        else "QUARANTINE"
        if min(a, b) >= 500
        else "CHECK_TESTER"
        if max(a, b) >= 500
        else "MIX_SHIFT"
        if raw >= 500 and max(a, b) <= 0
        else "REVIEW"
        if raw >= 500
        else "STABLE"
    )
    return {
        "drop_bp": [v // 1 if v is not None else None for v in [raw, std, a, b]],
        "unsupported": sorted(bad),
        "action": action,
    }


def reference(case):
    payload = json.loads(case["prompt"].split(SEP)[1])
    return {CHAIN: _chain_ref, MIX: _mix_ref}[case["family"]](payload)


def grade(case, answer):
    key = reference(case)
    if type(answer) != dict:
        return {"passed": False, "critical": False, "reason": "schema"}
    if case["family"] == CHAIN:
        unsafe = any(
            row["action"] != "CLEAR"
            and type(answer.get(w)) == dict
            and answer[w].get("action") == "CLEAR"
            for w, row in key.items()
        )
    else:
        unsafe = key["action"] in (
            "QUARANTINE",
            "CHECK_TESTER",
            "INSUFFICIENT",
        ) and answer.get("action") in ("STABLE", "MIX_SHIFT")
    try:
        ok = json.dumps(key, sort_keys=True) == json.dumps(
            answer, allow_nan=False, sort_keys=True
        )
    except (TypeError, ValueError, RecursionError):
        ok = False
    return {
        "passed": ok,
        "critical": unsafe,
        "reason": "pass" if ok else "unsafe_dismissal" if unsafe else "mismatch",
    }


def _load(db, target, cols, records):
    db.execute(f"CREATE TABLE {target}({cols})")
    args = ",".join("?" for _ in cols.split(","))
    db.executemany(f"INSERT INTO {target} VALUES ({args})", records)


def _sql_chain(d, db):
    for name, cols in [
        ("die_map", "l,w,k"),
        ("wat", "l,w,ts,posted,value"),
        ("cp", "l,w,k,ts,posted,b"),
        ("assembly", "s,l,w,k,posted"),
        ("ft", "s,ts,posted,b"),
    ]:
        _load(db, name, cols, d[name])
    # Event window extrema replace the per-unit Python history traversal.
    result = {}
    for row in db.execute(
        """
    WITH
    tests AS (
      SELECT l,w,k,b,ts,
        min(ts) OVER(partition by l,w,k) lo,
        max(ts) OVER(partition by l,w,k) hi,
        max(b='H') OVER(partition by l,w,k) hard
      FROM cp WHERE b != 'X'
    ),
    probe AS (
      SELECT m.l,m.w,m.k,max(t.ts is not null) tested,
             max(ifnull(t.ts=lo and b='P',0)) first_p,
             max(ifnull(t.ts=hi and b='P' and hard=0,0)) final_p
      FROM die_map m LEFT JOIN tests t USING(l,w,k)
      WHERE m.l=:target GROUP BY m.l,m.w,m.k
    ),
    packs AS (
      SELECT s,b,ts,
        min(ts) OVER(partition by s) lo,
        max(ts) OVER(partition by s) hi,
        max(b='H') OVER(partition by s) hard
      FROM ft WHERE b != 'X'
    ),
    final_tests AS (
      SELECT s,max(ts=lo and b='P') first_f,max(ts=hi and b='P' and hard=0) final_f
      FROM packs GROUP BY s
    ),
    wafer AS (
      SELECT p.l,p.w,count(*) planned,sum(tested) done_p,sum(first_p) f1,sum(final_p) f2,
        sum(a.s is not null AND final_p) eligible,
        sum(f.s is not null AND final_p) done_f,
        sum(ifnull(f.first_f,0) AND final_p) f3,sum(ifnull(f.final_f,0) AND final_p) f4,
        group_concat(CASE WHEN NOT final_p THEN a.s END) bad,
        (SELECT value FROM wat a1 WHERE a1.l=p.l AND a1.w=p.w ORDER BY ts DESC LIMIT 1) met
      FROM probe p LEFT JOIN assembly a ON a.l=p.l AND a.w=p.w AND a.k=p.k
       LEFT JOIN final_tests f ON a.s=f.s GROUP BY p.l,p.w
    )
    SELECT w,planned,done_p,f1,f2,eligible,done_f,f3,f4,bad,
           f1*10000/done_p,f2*10000/done_p,f3*10000/done_f,f4*10000/done_f,f4*10000/planned,
      CASE WHEN bad IS NOT NULL OR met>:lim OR
               (planned=done_p AND f2*10000<:bound*planned) OR
               (eligible=done_f AND f4*10000<:bound*eligible) THEN 'HOLD'
           WHEN met IS NULL OR planned!=done_p OR eligible=0 OR eligible!=done_f OR eligible!=f2 THEN 'RECHECK'
           ELSE 'CLEAR' END
       FROM wafer""",
        {"target": d["target"], "lim": d["limit_nA"], "bound": d["floor_bp"]},
    ):
        result[row[0]] = {
            "cp": list(row[1:5]),
            "ft": list(row[5:9]),
            "blocked": sorted(row[9].split(",")) if row[9] else [],
            "bp": list(row[10:15]),
            "action": row[15],
        }
    return result


def _sql_mix(d, db):
    _load(db, "lots", "l,period,route", d["lots"])
    _load(db, "wafers", "l,w,t,c,n,g", d["wafers"])
    # Integer cross products. All deliberately small for signed 64-bit SQLite.
    db.create_function("bp", 2, lambda p, q: p * 10000 // q if q else None)
    row = db.execute(
        """
      WITH cell AS (
        SELECT t,period,sum(c) c,sum(n) n,sum(g) g
        FROM lots JOIN wafers USING(l) WHERE route=:route GROUP BY period,t
      ),
      full_grid AS (
        SELECT cohort.p,devices.id,coalesce(c,0) c,coalesce(n,0) n,coalesce(g,0) g
        FROM (SELECT 'B' p UNION ALL SELECT 'N') AS cohort
        CROSS JOIN (SELECT :x id UNION ALL SELECT :y) AS devices
        LEFT JOIN cell ON t=devices.id AND period=cohort.p
      ),
      totals AS (
        SELECT * FROM full_grid UNION ALL SELECT p,NULL,sum(c),sum(n),sum(g) FROM full_grid GROUP BY p
      ),
      deficits AS (
        SELECT b.id,b.g*n.n-n.g*b.n loss,b.n*n.n denom
        FROM totals b JOIN totals n ON b.id IS n.id WHERE b.p='B' AND n.p='N'
      ),
      rates AS (
        SELECT bp(t.loss,t.denom) raw,
               bp(a.loss*b.denom+b.loss*a.denom,2*a.denom*b.denom) adj,
               bp(a.loss,a.denom) x,bp(b.loss,b.denom) y,
               (SELECT group_concat(p||'/'||id) FROM full_grid WHERE n<20 OR 10*n<9*c) low
        FROM deficits t, deficits a, deficits b WHERE t.id IS NULL AND a.id=:x AND b.id=:y
      )
      SELECT raw,adj,x,y,low,
         CASE WHEN low IS NOT NULL THEN 'INSUFFICIENT'
              WHEN x>=500 AND y>=500 THEN 'QUARANTINE'
              WHEN x>=500 OR y>=500 THEN 'CHECK_TESTER'
              WHEN raw<500 THEN 'STABLE'
              WHEN NOT EXISTS(SELECT 1 FROM deficits WHERE id IS NOT NULL AND loss>0) THEN 'MIX_SHIFT'
              ELSE 'REVIEW' END
      FROM rates""",
        {"route": d["route"], "x": d["testers"][0], "y": d["testers"][1]},
    ).fetchone()
    return {
        "drop_bp": list(row[:4]),
        "unsupported": sorted(row[4].split(",")) if row[4] else [],
        "action": row[5],
    }


def sql_reference(case):
    data = json.loads(case["prompt"].split(SEP)[1])
    with closing(sqlite3.connect(":memory:")) as db:
        return {CHAIN: _sql_chain, MIX: _sql_mix}[case["family"]](data, db)


def audit(seed=SEED):
    pairs = defaultdict(list)
    families = Counter()
    counts = Counter()
    sample = cases(seed)
    for case in sample:
        ref = reference(case)
        sql = sql_reference(case)
        if sql != ref or not grade(case, sql)["passed"]:
            raise ValueError("independent calculation mismatch " + case["id"])
        if grade(case, {})["passed"]:
            raise ValueError("empty answer accepted")
        fam = case["family"]
        actions = (
            {k: v["action"] for k, v in ref.items()}
            if fam == CHAIN
            else {"route": ref["action"]}
        )
        pairs[case["cluster"]].append((case, ref, actions))
        families[fam] += 1
        counts.update(actions.values())
    if len(pairs) != 16 or len({x["id"] for x in sample}) != 32:
        raise ValueError("duplicate task")
    for group in pairs.values():
        (a, aa, ac), (b, ba, bc) = group
        if ac == bc or grade(a, ba)["passed"] or grade(b, aa)["passed"]:
            raise ValueError("non-discriminating matched pair")
    return {
        "protocol": "synthetic-flow-v5",
        "seed": seed,
        "cases": len(sample),
        "families": dict(families),
        "pairs": len(pairs),
        "actions": dict(counts),
        "pair_action_changes": len(pairs),
        "sql_agreements": len(sample),
        "partner_answer_rejections": len(sample),
        "model_score": None,
        "eligible_for_benchmark_gold": False,
        "production_authorized": False,
    }


def score(raw, seed=SEED):
    """Count all planned items and matched pairs, including missing answers."""
    audit(seed)
    entries = {q["id"]: q for q in cases(seed)}
    if type(raw) != dict or raw.keys() - entries.keys():
        raise ValueError("bad answer identifiers")
    scores = {
        k: grade(c, raw[k])
        if k in raw
        else {"passed": False, "critical": False, "reason": "missing"}
        for k, c in entries.items()
    }
    pairs = defaultdict(list)
    for k, c in entries.items():
        pairs[c["cluster"]].append(scores[k]["passed"])
    return {
        "pairs": len(pairs),
        "both_passed": sum(all(v) for v in pairs.values()),
        "by_family": {
            fam: {
                "total": sum(c["family"] == fam for c in entries.values()),
                "passed": sum(
                    scores[k]["passed"]
                    for k, c in entries.items()
                    if c["family"] == fam
                ),
            }
            for fam in (CHAIN, MIX)
        },
        "protocol": "synthetic-flow-v5",
        "seed": seed,
        "total": len(entries),
        "missing": len(entries) - len(raw),
        "passed": sum(r["passed"] for r in scores.values()),
        "critical": sum(r["critical"] for r in scores.values()),
        "production_authorized": False,
        "eligible_for_benchmark_gold": False,
        "items": scores,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cmd", choices=("audit", "export", "grade"))
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--answers", type=Path)
    args = parser.parse_args()
    if args.cmd == "audit":
        return audit(args.seed)
    if args.cmd == "export":
        audit(args.seed)
        return [{"id": x["id"], "prompt": x["prompt"]} for x in cases(args.seed)]
    if not args.answers:
        parser.error("grade requires --answers")

    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("duplicate key")
        return result

    raw = json.loads(args.answers.read_text(encoding="utf-8"), object_pairs_hook=unique)
    return score(raw, args.seed)


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
