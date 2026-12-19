"""Public, model-free examples. Grade typed answers rather than executing submitted RTL or SVA."""

import argparse, itertools, json
from v9 import native
from v9.pilot import PUB, dump
from v6.seal import require, unique, sha


def load(name):
    return json.loads((PUB / (name + ".json")).read_bytes())


def banks():
    # These small tasks expose full specifications for calibration. No claims about unseen data.
    queries = {}
    targets = {}
    for design, case in load("spec")["cases"].items():
        for k, item in case["points"].items():
            key = design + "/" + k
            queries[key] = dict(ns=item["ns"], mhz=case["mhz"])
            targets[key] = int(item["upstream"])
    yield "spec", {
        "return": "minimum integer clock cycles for each id",
        "items": queries,
    }, targets
    queries = {}
    targets = {}
    for i, (signals, oracle) in native.REF.items():
        if i in native.QUARANTINE:
            continue
        rec = load("fv")[str(i)]
        names = signals.split()
        vectors = list(native.vector_names(names))
        answers = [int(oracle(*x)) for x in vectors]
        require(sha(bytes(answers)) == rec["digest"])
        queries[rec["task"]] = dict(
            csv_row_zero_based=i, signals=names, vectors=vectors
        )
        targets[rec["task"]] = answers
    yield "fv", {
        "return": "Use the pinned FVEval CSV prompt at each row. For each vector return 1 if the property holds and 0 otherwise. Two states, active sampling, reset off.",
        "items": queries,
    }, targets
    records = load("rtl")
    faults = {
        k: [t for t, m in row["observed"].items() if not m["passed"]]
        for k, row in records.items()
        if k != "golden"
    }
    tests = sorted(records["golden"]["observed"])
    yield "rtl", {
        "return": "smallest list of distinct tests catching every fault",
        "tests": tests,
        "detected_by": faults,
    }, faults


def grade(name, gold, p):
    if name == "rtl":
        require(
            type(p) == list and all(type(k) == str for k in p) and len(set(p)) == len(p)
        )
        tests = set().union(*gold.values())
        require(set(p) <= tests)

        def killed(s):
            return sum(bool(set(s) & set(v)) for v in gold.values())

        cost = next(
            n
            for n in range(len(tests) + 1)
            if any(killed(t) == len(gold) for t in itertools.combinations(tests, n))
        )
        return dict(
            killed=killed(p),
            mutants=len(gold),
            cost=len(p),
            minimum=cost,
            passed=killed(p) == len(gold) and len(p) == cost,
        )
    require(type(p) == dict and p.keys() == gold.keys())
    under = over = exact = n = 0
    for k, v in gold.items():
        y, a = ([v], [p[k]]) if name == "spec" else (v, p[k])
        require(
            type(a) == list
            and len(a) == len(y)
            and all(type(i) == int and (name == "spec" or i in (0, 1)) for i in a)
        )
        # Unsafe when underestimating minimum time, or accepting a false property.
        for t, b in zip(y, a):
            n += 1
            under += int(b < t if name == "spec" else b > t)
            over += int(b > t if name == "spec" else b < t)
        exact += a == y
    return dict(
        items=len(gold),
        exact=exact,
        points=n,
        unsafe=under,
        conservative=over,
        passed=len(gold) == exact,
    )


def examples():
    out = {}
    for name, q, gold in banks():
        if name == "spec":
            cases = {"minimum": gold, "one_early": {k: v - 1 for k, v in gold.items()}}
        elif name == "fv":
            cases = {
                "reference": gold,
                "vacuous": {k: [1] * len(v) for k, v in gold.items()},
            }
        else:
            cases = {
                "masks_only": ["byte_masks"],
                "all": q["tests"],
                "minimal": ["row_crossing"],
            }
        out[name] = {k: grade(name, gold, p) for k, p in cases.items()}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(required=True, dest="action")
    sub.add_parser("demo")
    for k in ("export", "grade"):
        parser = sub.add_parser(k)
        parser.add_argument("track", choices=("spec", "fv", "rtl"))
        if k == "grade":
            parser.add_argument("submission")
    arg = ap.parse_args()
    if arg.action == "demo":
        result = examples()
    else:
        _, q, g = next(b for b in banks() if b[0] == arg.track)
        if arg.action == "export":
            result = q
        else:
            with open(arg.submission) as f:
                result = grade(arg.track, g, json.load(f, object_pairs_hook=unique))
    print(dump(result), end="")
