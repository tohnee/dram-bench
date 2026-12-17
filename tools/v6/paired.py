"""Auditable paired decisions, independent cluster sign flips and conditional power."""

from .trial import BASE, WEIGHTS, ddr, experiment, secom
import hashlib, json, math, random
from collections import Counter, defaultdict
from itertools import combinations
from fractions import Fraction
from weights import MODELS


def collect(path):
    data = experiment()
    inputs = json.dumps([dict(id=r["id"], prompt=r["prompt"]) for r in data]).encode()
    if inputs != (path / "prompts.json").read_bytes():
        raise ValueError("prompt drift")
    meta = []
    answers = []
    for name, (_, _, sha) in zip(WEIGHTS, MODELS):
        f = path / (name + ".jsonl")
        header, *rows = map(json.loads, f.read_text().splitlines())
        if (
            header["model"],
            header["weights"],
            header["cap"],
            header["seed"],
            header["threads"],
            header["ctx"],
            header["input_sha256"],
        ) != (name + ".gguf", sha, 1, 42, 5, 512, hashlib.sha256(inputs).hexdigest()):
            raise ValueError("wrong model or budget")
        if [x["id"] for x in rows] != [x["id"] for x in data]:
            raise ValueError("missing or reordered answers")
        if any(
            not math.isfinite(r["margin"])
            or r["choice"] != ("A" if r["margin"] >= 0 else "B")
            for r in rows
        ):
            raise ValueError("bad response")
        meta.append(
            dict(
                **header,
                log_sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
                tokens=sum(x["n"] for x in rows),
            )
        )
        answers.append(rows)
    if len({(m["tokens"], m["mode"], m["engine"]) for m in meta}) != 1:
        raise ValueError("budget mismatch")
    # Match prompt twins by reversing A and B, without assuming row adjacency.
    groups = defaultdict(dict)
    for j, r in enumerate(data):
        a, b, c, d = r["prompt"].splitlines()
        sides = [b[3:], c[3:]][:: (-1 if r["flip"] else 1)]
        key = (r["track"], r["cluster"], a, *sides)
        if r["flip"] in groups[key]:
            raise ValueError("duplicate")
        groups[key][r["flip"]] = j
    tracks = defaultdict(list)
    for (track, cluster, _, left, right), pair in groups.items():
        i, j = pair[False], pair[True]
        sign = 1 if data[i]["target"] == "A" else -1
        if data[i]["target"] == data[j]["target"]:
            raise ValueError("not mirrored")

        def rate(v):
            return int(v > 0) * 2 + int(v == 0)

        if track == "ddr":
            base = 2
        else:
            stat = sum if track == "secom" else lambda x: x[0]
            base = rate(sign * (stat(json.loads(left)) - stat(json.loads(right))))
        scores = []
        for ans in answers:
            hits = sum(ans[k]["choice"] == data[k]["target"] for k in [i, j])
            centered = rate(sign * (ans[i]["margin"] - ans[j]["margin"]))
            scores.append([hits, centered])
        tracks[track].append([cluster, base, scores])
    field = json.loads((BASE / "field.private.json").read_text())
    return dict(
        models=meta,
        rows=tracks,
        field={k: v for k, v in field.items() if k != "pairs"},
        secom={k: v for k, v in secom().items() if k != "pairs"},
    )


def exact(ds):
    hist = {0: 1}
    for v in ds:
        new = Counter()
        for x, n in hist.items():
            new[x + v] += n
            new[x - v] += n
        hist = new
    return sum(c for x, c in hist.items() if abs(x) >= abs(sum(ds))) / 2 ** len(ds)


def power():
    # Fixed discordant count, two-sided equal-tail exact test, family of three.
    probs = [0.0]
    for n in range(1, 501):
        cutoff = -1
        s = 0
        for k in range(n // 2 + 1):
            s += math.comb(n, k)
            if 120 * s > 2**n:
                break
            cutoff = k
        p = (
            sum(
                math.comb(n, k) * 2**k
                for k in range(n + 1)
                if k <= cutoff or k >= n - cutoff
            )
            / 3**n
        )
        probs.append(p)
        if n < 2:
            continue
        uncond = math.fsum(
            probs[k] * math.comb(n, k) * 0.3**k * 0.7 ** (n - k)
            for k in range(1, n + 1)
        )
        if uncond >= 0.8:
            first = next(k for k, v in enumerate(probs) if v >= 0.8)
            return dict(
                first_discordant=first,
                conditional_power=round(probs[first], 6),
                independent_pairs=n,
                unconditional_power=round(uncond, 6),
            )


def analyze(raw):
    out = {"power": power(), "tracks": {}}
    for name, rows in raw["rows"].items():
        groups = defaultdict(list)
        for g, b, ss in rows:
            if len(ss) != 3 or any(v not in (0, 1, 2) for s in ss for v in s):
                raise ValueError("invalid decisions")
            groups[g].append(ss)

        def metrics(i):
            hits = [ss[i][0] for g, b, ss in rows]
            return dict(
                correct=sum(hits),
                both=hits.count(2),
                fixed_position=hits.count(1),
                centered=sum(ss[i][1] for g, b, ss in rows) / 2,
            )

        tests = []
        for i, j in combinations(range(3), 2):
            ds = [
                Fraction(sum(s[i][0] - s[j][0] for s in members), 2 * len(members))
                for members in groups.values()
            ]
            rng = random.Random(1712)
            nums = list(map(float, ds))
            boot = sorted(
                sum(rng.choices(nums, k=len(nums))) / len(nums) for _ in range(5000)
            )
            tests.append(
                dict(
                    pair=[i, j],
                    delta=round(float(sum(ds) / len(ds)), 6),
                    p=exact(ds),
                    ci95=[round(boot[k], 6) for k in (124, 4874)],
                )
            )
        adj = 0
        for k, t in enumerate(sorted(tests, key=lambda t: t["p"])):
            adj = max(adj, min(1, (3 - k) * t["p"]))
            t["holm"] = adj
        out["tracks"][name] = dict(
            pairs=len(rows),
            clusters=len(groups),
            baseline=sum(b for g, b, s in rows) / 2,
            models=[metrics(i) for i in range(3)],
            tests=tests,
        )
    return out


if __name__ == "__main__":
    raw = collect(BASE / "experiment")
    for k, v in [("paired", raw), ("stats", analyze(raw))]:
        (ddr.R / (k + ".json")).write_text(json.dumps(v, sort_keys=True) + "\n")
