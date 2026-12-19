"""Frozen public calibration tasks. Selection by risk, regret and tail loss. No answer is sent to a provider."""

from pathlib import Path
import json, math, random, statistics as st, itertools
from v6.seal import encode, sha, require
from v9 import fab, controller
from v8 import blind

HEADER = """Implement function solve(x) in standalone deterministic JavaScript (QuickJS). Output only code.
One call per fresh VM. No tools, I/O or external dependencies. Limit 50ms CPU and 8 MiB per call.
Your function receives unseen data at evaluation time. No named identifiers or additional files.
"""
REPAIR = """Choose robust redundant DRAM lines for two banks. x={n,r,c,now,future}. n rows per bank and n columns.
Each fault [b,i,j] is covered by fusing local row [b,i] or shared column j (both banks).
You can fuse at most r rows PER BANK and at most c columns total. All now faults must be covered.
future is a list of [weight, array of faults] scenarios. No later repair. Maximize sum of weights of
scenarios for which every fault is already covered, including any benefit from spare fuses.
Return [rows0,rows1,columns], each an array of distinct zero-based line indices (in any order).
No tie break. n=5..12, r=c=1 or 2, 8..24 scenarios of 1..3 faults each. A feasible plan always exists."""
POLICY = """Choose one DDR4-3200AA controller per trace. Return an integer index 0..5 to minimize cycles until
last request accepted, evaluated by geometric mean ratio to the best option. Ramulator2 FRFCFS,
4 channels 2 ranks DDR4_8Gb_x8, all-bank refresh, write low/high 0.2/0.8. Options in order:
0 RoBaRaCoCh cap 4, 1 same open, 2 MOP4CLXOR cap 4, 3 same open, 4 RoBaRaCoCh cap 16,
5 ChRaBaRoCo open. Address unit 64 bytes. x={train:[[features,cycles6],...],query:features,allowed:[permitted option indices]}.
Only return an allowed index. Some boards have fixed address mapping and only allow 0,1,4.
Features in order: request count, store fraction, unique block fraction, unique 8KiB-page fraction,
fraction of adjacent requests to same 8KiB page, sequential block fraction, fraction of adjacent
requests matching each individual address bit from bit 6 through 33 (byte addressing).
Nine labeled development traces. Expect unseen access patterns and very different length scales."""
FAB = """x={train:[[features,number],...],query:[features,...]}. There are 256 labeled training rows,
and 1..8 queries per call. Return a same-length array of finite numbers with magnitude <=1e9.
Features are raw (not standardized). Use comparable scores across calls. """
ETCH = (
    FAB
    + """Rank unseen etch wafers by anomaly risk, high = abnormal. Training labels 0/1.
Maximize average precision, secondary recall with a top 10% review budget. Runs held out.
Six vacuum-chamber sensor channels, each represented consecutively by
[mean,population standard deviation,min,max,mean absolute first difference,last minus first]."""
)
CMP = (
    FAB
    + """Predict continuous mean wafer CMP removal rate per process stage. Minimize MAE, also report MSE and
95th percentile absolute error. Held-out wafer IDs. Features are [is_stage_B,record_count] followed
by [mean,max] for each of these sensors in order: """
    + ", ".join(fab.COLS)
)
PROMPTS = {"repair": REPAIR, "controller": POLICY, "etch": ETCH, "cmp": CMP}


def instances():
    rng = random.Random(932001)
    for n, r, count in [(5, 1, 8), (8, 2, 16), (12, 2, 24)]:
        for i in range(16):
            rows = [rng.sample(range(n), r) for b in range(2)]
            cols = rng.sample(range(n), r)
            cells = list(itertools.product(range(2), range(n), range(n)))
            now = rng.sample(
                [v for v in cells if v[1] in rows[v[0]] or v[2] in cols],
                1 + i % (2 * r + 1),
            )
            future = [
                [rng.randint(1, 10), rng.sample(cells, rng.randint(1, 3))]
                for j in range(count)
            ]
            yield dict(n=n, r=r, c=r, now=now, future=future)


def feasible(x, plan):
    return (
        isinstance(plan, (list, tuple))
        and len(plan) == 3
        and all(
            isinstance(v, (list, tuple))
            and len(v) <= k
            and all(type(a) == int and 0 <= a < x["n"] for a in v)
            and len(v) == len(set(v))
            for v, k in zip(plan, [x["r"], x["r"], x["c"]])
        )
        and covered(x["now"], plan)
    )


def covered(points, plan):
    return all(i in plan[b] or j in plan[2] for b, i, j in points)


def benefit(x, plan):
    return sum(w for w, points in x["future"] if covered(points, plan))


def repair_labels(x):
    # Enumerate columns, derive mandatory local rows, then fill unused fuses.
    # Nonnegative weights make saturated plans sufficient for the maximum.
    def choices(required):
        for extra in itertools.combinations(
            sorted(set(range(x["n"])) - required), x["r"] - len(required)
        ):
            yield sorted(required.union(extra))

    best = -1
    first = None
    for cols in itertools.combinations(range(x["n"]), x["c"]):
        need = [
            {i for b, i, j in x["now"] if b == bank and j not in cols}
            for bank in (0, 1)
        ]
        if max(map(len, need)) > x["r"]:
            continue
        for r, s in itertools.product(*map(choices, need)):
            plan = [r, s, list(cols)]
            if first is None:
                first = plan
            best = max(best, benefit(x, plan))
    require(best >= 0)
    return best, first


def features(raw):
    lines = raw.splitlines()
    a = [int(line[3:], 0) >> 6 for line in lines]
    n = len(a)
    del lines
    pairs = list(zip(a, a[1:]))
    # Equal adjacent bits and page locality, with no oracle counters.
    delta = [i ^ j for i, j in pairs]
    return [
        n,
        raw.count(b"ST ") / n,
        len(set(a)) / n,
        len({i >> 7 for i in a}) / n,
        sum(d < 128 for d in delta) / (n - 1),
        sum(j == i + 1 for i, j in pairs) / (n - 1),
        *(1 - sum((v >> b) & 1 for v in delta) / (n - 1) for b in range(28)),
    ]


def prepare(name):
    if name == "repair":
        inputs = list(instances())
        gold, first = zip(*(repair_labels(x) for x in inputs))
        return (
            inputs,
            list(gold),
            {"first": list(first), "none": [[[], [], []] for x in inputs]},
            {},
        )
    if name == "controller":
        obs = json.loads(Path("results/v9/controller.json").read_text())
        dev, held = [], []
        traces = itertools.chain(
            controller.traces(controller.V / "mcx/TestSuites/RegressionSuite.tar"),
            (
                ("decode-" + str(seed), controller.decode(seed), None)
                for seed in (413, 971)
            ),
        )
        for k, raw, h in traces:
            require(obs[k]["sha256"] == sha(raw) and h == obs[k]["upstream"])
            v = [obs[k]["policies"][p]["cycles"] for p in controller.POLICY]
            item = (features(raw), v, k)
            (
                dev
                if any(
                    k.startswith(f"ROW_{p}_")
                    for p in ("1000hits", "conflict", "linear")
                )
                else held
            ).append(item)
        require(len(held) == 14 and len(dev) == 12)
        # Held-out content takes precedence over aliases in development.
        seen = {obs[k]["sha256"] for x, v, k in held}
        require(len(seen) == 14)
        unique = []
        dropped = []
        for x, v, k in dev:
            h = obs[k]["sha256"]
            if h not in seen:
                unique.append((x, v, k))
                seen.add(h)
            else:
                dropped.append(k)
        require(len(unique) == 9)

        def query(x, allowed):
            return dict(train=[[a, b] for a, b, k in unique], query=x, allowed=allowed)

        inputs = [query(x, list(range(6))) for x, v, k in held] + [
            query(x, [0, 1, 4]) for x, v, k in held[:12]
        ]
        controls = {
            k: [i] * 14 + [i if i in (0, 1, 4) else 0] * 12
            for i, k in enumerate(controller.POLICY)
        }
        return (
            inputs,
            [v for x, v, k in held + held[:12]],
            controls,
            {
                "keys": [k for x, v, k in held],
                "dev": [k for x, v, k in unique],
                "excluded": dropped,
            },
        )
    train, test, info = {"etch": fab.etch, "cmp": fab.cmp}[name]()
    sub = train[:256]
    learn = [[x, y] for x, y, r in sub]
    inputs = [
        dict(train=learn, query=[x for x, y, r in test[j : j + 8]])
        for j in range(0, len(test), 8)
    ]
    if name == "etch":
        controls = {"constant": [0] * len(test)}
    else:
        controls = {"stage_median": fab.stage(sub, test)}
    mean = list(map(st.mean, zip(*(x for x, y, g in sub))))
    sd = [v or 1 for v in map(st.pstdev, zip(*(x for x, y, g in sub)))]

    def norm(x):
        return [(a - b) / c for a, b, c in zip(x, mean, sd)]

    points = [(norm(x), y) for x, y, g in sub]

    def predict(q):
        z = norm(q)
        return st.mean(
            y for _, y in sorted((math.dist(x, z), y) for x, y in points)[:5]
        )

    controls["knn5"] = [predict(x) for x, y, g in test]
    return inputs, [y for x, y, g in test], controls, info


def ratio(gold, p, allowed=None):
    require(bool(gold) and bool(gold[0]) and len(p) == len(gold))
    if allowed is None:
        allowed = range(len(gold[0]))
    require(
        bool(allowed)
        and all(0 <= j < len(a) and a[j] > 0 for a in gold for j in allowed)
    )
    require(all(type(i) == int and i in allowed for i in p))
    r = [a[i] / min(a[j] for j in allowed) for a, i in zip(gold, p, strict=True)]
    return dict(exact=r.count(1), n=len(r), geomean=st.geometric_mean(r), worst=max(r))


def score(name, inputs, gold, p):
    require(type(p) == list and len(p) == len(gold))
    if name == "repair":
        valid = [feasible(x, z) for x, z in zip(inputs, p, strict=True)]
        u = [benefit(x, z) if ok else 0 for x, z, ok in zip(inputs, p, valid)]
        exact = [ok and a == b for ok, a, b in zip(valid, u, gold)]
        return dict(
            feasible=sum(valid),
            exact=sum(exact),
            by_tier=[sum(exact[i : i + 16]) for i in (0, 16, 32)],
            n=len(p),
            weight_score=sum(u) / sum(gold),
        )
    if name == "controller":
        return {
            "mcx": ratio(gold[:12], p[:12]),
            "decode": ratio(gold[12:14], p[12:14]),
            "fixed_map": ratio(gold[14:], p[14:], [0, 1, 4]),
        }
    require(all(type(x) in (float, int) and abs(x) <= 1e9 for x in p))
    return (fab.risk if name == "etch" else fab.regression)(gold, p)


def evaluate(name, inputs, gold, src):
    require(isinstance(src, str) and 0 < len(src) <= 32000)
    r = blind.guest(src, inputs)
    require("outputs" in r)
    out = r["outputs"]
    require(len(out) == len(inputs))
    if name in ("etch", "cmp"):
        require(
            all(
                isinstance(a, list) and len(a) == len(x["query"])
                for a, x in zip(out, inputs)
            )
        )
        out = list(itertools.chain.from_iterable(out))
    return out, score(name, inputs, gold, out)
