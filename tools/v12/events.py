"""Custodian-side scoring. No trial inputs or labels are embedded in this module."""

import csv, math, itertools, collections
from statistics import mean
from pathlib import Path
from v11.core import require

D = Path("data/v12")
R = Path("results/v12")
V = Path("vault/v12")
CMU = Path("vault/v10/voltage/characterization_results/retention_time_profile.csv")
TASKS = ("repair", "refresh", "swap", "bank")
MODELS = ("gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol")
HEADER = """Return only ES2020 JavaScript source function solve(x), no markdown, prose, tools, modules, clock or randomness. One case per fresh QuickJS VM, 50 ms, 8 MiB. Be efficient and deterministic. Zero-based indices. Treat these as local diagnostic contracts. No outside standard or preset applies. """
PROMPTS = {
    "repair": """A DRAM die has hard faults x.f, one entry per distinct faulty bit. Each is [ECCwordA,ECCwordB] for two operating layouts. Each layout separately must have <=1 remaining bad bit per word. Repair choice i in x.s is [cost,pool,coveredBits], where coveredBits lists indices into f. Selected choices remove the union of their covered bits in both layouts. Select each at most once. Use at most x.cap[p] choices from pool p. x.ban lists incompatible pairs of choice indices. Return [minCost,remainingBadBitCount,mask] lexicographically minimal among feasible repairs (mask is the integer sum of 2^i for selected choices, NOT a list). If impossible return []. Up to 16 choices, 24 bits, 5 pools, 20 words per layout, positive integer costs.""",
    "refresh": """A local two-pseudochannel DRAM scheduler must issue all jobs x.jobs each once on one shared command bus in integer ticks. Job i is [release,deadline,pc,bank,duration]. Issue at s >= release. End e=s+duration-1 <= deadline. Occupy [s,e] inclusive. For EVERY ordered pair i before j, require e_j >= e_i + gap, where gap=x.diff across PCs, x.same for same PC and bank, x.other for same PC different bank. Additionally for any FIVE jobs of the same PC in issue order, the last end minus the first end must be >= x.window. All gaps >=1. Return [minimum possible final end, count of job permutations that can attain that minimum] or [] if infeasible. Count orders, not start time assignments. 4 to 7 jobs, all times 0..100.""",
    "swap": """Diagnose intermittent module errors from controlled swap tests. Each row x.rows is [module,slot,channel,hot,errors,repeats]. hot is 0/1. Diagnose the exact subset of faulty components, sorted ascending (return [] for healthy). Suspect codes: module 0..3, slot 4..7 (slot+4), channel 8..9 (channel+8), heat-only defect 10. Row IDs are local starting at zero. There are 0, 1 or 2 distinct active faults. Counts are independent binomial draws conditional on the causes. Base error probability varies per incident between .005 and .055. Each present active fault independently causes an error with probability between .09 and .38 per trial when its component is used (for code 10 only on hot rows). Hence per-trial survival is (1-base) times the product of all applicable (1-strength), strengths constant within an incident. Tests may be missing or imbalanced. Exact set accuracy averaged over cases. Up to 52 rows.""",
    "bank": """For one held-out DRAM module under accelerated retention testing, choose TWO distinct bank indices (0..7) for priority inspection to maximize their combined share of observed errors at 70 C and 2048 ms refresh interval. Return [i,j] ascending. x.query is an array of eight feature vectors, one per bank, [20C 2048ms,70C 512ms,70C 1024ms,70C 1536ms], all entries are mean bit error counts per run summed across available matched voltage settings. x.train holds up to 30 [features,labels] pairs for other modules from OTHER vendors. features has same shape as query. labels are eight actual 70C 2048ms error counts on that scale. Some modules have very sparse low-count observations. Metric is captured count divided by true top-two total, averaged per module. Do not assume same behavior across vendors.""",
}


def repair(x):
    valid = []
    for subset in itertools.product(
        *[
            list(
                itertools.chain.from_iterable(
                    itertools.combinations(
                        [i for i, s in enumerate(x["s"]) if s[1] == p], n
                    )
                    for n in range(cap + 1)
                )
            )
            for p, cap in enumerate(x["cap"])
        ]
    ):
        used = set(itertools.chain(*subset))
        if any(a in used and b in used for a, b in x["ban"]):
            continue
        bits = set(range(len(x["f"]))).difference(*(x["s"][i][2] for i in used))
        if all(len({x["f"][i][d] for i in bits}) == len(bits) for d in (0, 1)):
            valid.append(
                [sum(x["s"][i][0] for i in used), len(bits), sum(1 << i for i in used)]
            )
    return min(valid, default=[])


def refresh(x):
    best = math.inf
    count = 0
    for seq in itertools.permutations(x["jobs"]):
        ends = []
        per = [[], []]
        for release, limit, pc, bank, d in seq:
            end = max(release, ends[-1] + 1 if ends else 0) + d - 1
            for t, prev in zip(ends, seq):
                end = max(
                    end,
                    t
                    + x[
                        "diff"
                        if prev[2] != pc
                        else "same"
                        if prev[3] == bank
                        else "other"
                    ],
                )
            if len(per[pc]) >= 4:
                end = max(end, per[pc][-4] + x["window"])
            if end > limit or end > best:
                break
            ends.append(end)
            per[pc].append(end)
        else:
            if end < best:
                best, count = end, 0
            count += 1
    return [best, count] if count else []


def bank():
    by = collections.defaultdict(list)
    with CMU.open() as f:
        for r in csv.DictReader(f):
            if not r["dimm_name"]:
                continue
            v = [int(float(r[f"bank{i}_bit_err_count"])) for i in range(8)]
            require(sum(v) == float(r["total_dimm_bit_err_count"]))
            by[
                r["dimm_name"],
                r["vdd"],
                int(float(r["temperature(C)"])),
                int(float(r["refresh_interval(ms)"])),
            ].append(v)
    settings = [(20, 2048), (70, 512), (70, 1024), (70, 1536), (70, 2048)]
    rows = {}
    for name in sorted({a[0] for a in by}):
        volts = sorted(
            {
                v
                for n, v, _, _ in by
                if n == name and all((n, v, t, q) in by for t, q in settings)
            }
        )
        if not volts:
            continue
        counts = [
            [
                round(sum(mean(z[i] for z in by[name, v, t, q]) for v in volts), 8)
                for i in range(8)
            ]
            for t, q in settings
        ]
        rows[name] = [list(map(list, zip(*counts[:-1]))), counts[-1]]
    return [
        dict(
            x=dict(query=x, train=[r for k, r in rows.items() if k[0] != name[0]]),
            y=y,
            group=name[0],
        )
        for name, (x, y) in rows.items()
        if sum(y) > 0
    ]


def metric(task, y, z):
    if not isinstance(z, list) or not all(type(i) is int for i in z):
        return None
    if task == "bank":
        if len(z) != 2 or not 0 <= z[0] < z[1] < 8:
            return None
        return round(sum(y[i] for i in z) / sum(sorted(y)[-2:]), 8)
    if task == "swap" and (
        z != sorted(set(z)) or len(z) > 2 or not set(z) <= set(range(11))
    ):
        return None
    if (
        task in ("refresh", "repair")
        and z
        and (len(z) != (2 if task == "refresh" else 3) or min(z) < 0)
    ):
        return None
    return int(y == z)


def baseline(k, x):
    if k == "bank":
        return sorted(sorted(range(8), key=lambda j: -x["query"][j][3])[:2])
    if k == "swap":

        def rate(c):
            rows = [
                r
                for r in x["rows"]
                if c in (r[0], 4 + r[1], 8 + r[2], 10 if r[3] else -1)
            ]
            return sum(r[4] for r in rows) / max(1, sum(r[5] for r in rows))

        return [max(range(11), key=rate)]
    return []
