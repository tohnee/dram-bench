"""Exploratory, paired cluster bootstrap of calibration error. No between-model inference."""

import json, random, statistics as st
from collections import defaultdict
from v6.seal import require
from v9 import fab
from v9.challenge import score, prepare
from v9.pilot import PUB, dump


def resample(y, a, b, groups, metric, draws=2000):
    require(len(y) == len(a) == len(b) == len(groups) > 0)
    blocks = defaultdict(list)
    for i, g in enumerate(groups):
        blocks[g].append(i)
    block_list = list(blocks.values())

    def contrast(ids):
        target = [y[i] for i in ids]
        return metric(target, [a[i] for i in ids]) - metric(target, [b[i] for i in ids])

    rng = random.Random(910730)
    diffs = []
    for i in range(draws):
        indices = [j for block in rng.choices(block_list, k=len(blocks)) for j in block]
        if not any(y[j] for j in indices):
            continue
        diffs.append(contrast(indices))
    diffs.sort()
    return dict(
        groups=len(blocks),
        n=len(y),
        draws=draws,
        valid=len(diffs),
        seed=910730,
        delta=contrast(range(len(y))),
        lo=diffs[int(len(diffs) * 0.025)],
        hi=diffs[int(len(diffs) * 0.975)],
    )


def run():
    report = {}
    for name in ("cmp", "etch"):
        _, test, _ = {"etch": fab.etch, "cmp": fab.cmp}[name]()
        a, y, controls, _ = prepare(name)
        require(y == [v for _, v, g in test])
        if name == "etch":
            data = json.loads((PUB / "diagnostic.json").read_bytes())["ms"]["250"]
            metric = lambda y, p: fab.risk(y, p)["ap"]
            control = "knn5"
        else:
            data = json.loads((PUB / "pilot.json").read_bytes())["providers"]["OpenAI"][
                "cmp"
            ]
            metric = lambda y, p: st.mean(abs(i - j) for i, j in zip(y, p))
            control = "stage_median"
        p = data["predictions"]
        require(score(name, a, y, p) == data["metrics"])
        report[name] = dict(
            post_hoc=True,
            diagnostic_only=name == "etch",
            control=control,
            **resample(y, p, controls[control], [g for x, v, g in test], metric)
        )
    return report


if __name__ == "__main__":
    print(dump(run()), end="")
