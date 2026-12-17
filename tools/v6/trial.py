"""Frozen small-model paired protocol. Aggregates only for noncommercial field research."""

import random, json, statistics, datetime, zipfile, math
from pathlib import Path
from . import ddr

BASE = Path("vault/v6")
WEIGHTS = [
    "qwen2.5-0.5b-instruct-q4_k_m",
    "qwen2.5-coder-0.5b-instruct-q4_k_m",
    "qwen2.5-coder-1.5b-instruct-q4_k_m",
]


def secom():
    with zipfile.ZipFile("vendor/secom.zip") as z:
        labels = [
            (
                datetime.datetime.strptime(r.split('"')[1], "%d/%m/%Y %H:%M:%S"),
                int(r.split()[0]) == 1,
                i,
            )
            for i, r in enumerate(z.read("secom_labels.data").decode().splitlines())
        ]
        values = [
            list(map(float, r.split()))
            for r in z.read("secom.data").decode().splitlines()
        ]
    # Calendar split. Fit centering, scaling and signed feature order using training rows only.
    sep = datetime.datetime(2008, 10, 1)
    tr = [r for r in labels if r[0] < sep]

    def mean(a):
        return sum(a) / len(a)

    feats = []
    for j in range(len(values[0])):
        good = [(y, values[i][j]) for _, y, i in tr if math.isfinite(values[i][j])]
        if len(good) < 0.9 * len(tr):
            continue
        sd = statistics.pstdev(v for _, v in good)
        if sd < 1e-6:
            continue
        base = mean([v for y, v in good if not y])
        delta = (mean([v for y, v in good if y]) - base) / sd
        feats.append((abs(delta), j, base, (1 if delta > 0 else -1) / sd))
    best = sorted(feats, reverse=True)[:5]

    def score(i):
        return [
            round((values[i][j] - b) * scale, 1) if math.isfinite(values[i][j]) else 0
            for _, j, b, scale in best
        ]

    pairs = []
    rng = random.Random(512)
    for date in sorted({d.date() for d, y, i in labels if d >= sep}):
        day = [r for r in labels if r[0].date() == date]
        good, bad = ([i for d, y, i in day if y == k] for k in [False, True])
        rng.shuffle(good)
        rng.shuffle(bad)
        for x, y in zip(good, bad):
            sides = [x, y]
            rng.shuffle(sides)
            pairs.append(
                dict(
                    left=score(sides[0]),
                    right=score(sides[1]),
                    target="A" if sides[0] == y else "B",
                    cluster=str(date),
                )
            )
    return dict(
        train=len(tr),
        holdout=len(labels) - len(tr),
        selected=[x[1] for x in best],
        pairs=pairs,
    )


def experiment():
    rng = random.Random(20261218)
    rows = []

    def insert(track, cluster, question, a, b, correct):
        for flip in [False, True]:
            x, y = (b, a) if flip else (a, b)
            target = ("B" if correct == "A" else "A") if flip else correct
            rows.append(
                dict(
                    id=format(rng.getrandbits(64), "016x"),
                    prompt=f"{question}\nA: {x}\nB: {y}\nReply with A or B only.",
                    track=track,
                    cluster=cluster,
                    target=target,
                    flip=flip,
                )
            )

    for x in ddr.cases():
        for j in (0, 1):
            t = x["ticks"][j]
            prompt = (
                f"DDR5 {x['speed']}B x{x['width']}. Check only {x['rule']}. All timestamps are first beats. "
                f"The required minimum separation from the {'first' if x['rule'] == 'tFAW' else 'last'} event is {x['first_beat_gap']} cycles inclusive. "
                f"History [time,op,group,bank]: {x['prefix']}. Is {x['query']} at cycle {t} legal?"
            )
            insert("ddr", x["rule"], prompt, "legal", "illegal", "A" if j else "B")
    for i, x in enumerate(
        json.loads((BASE / "field.private.json").read_text())["pairs"]
    ):
        insert(
            "smartmem",
            str(i),
            "Which DIMM has a higher risk of a replacement ticket over the next four months? January correctable error features: [count, last 7 days count, active days, distinct banks, distinct addresses].",
            x["left"],
            x["right"],
            x["target"],
        )
    for x in secom()["pairs"]:
        insert(
            "secom",
            x["cluster"],
            "Which semiconductor sample is more likely to fail? Five sensor deviations from passing means in standard deviations, signed so higher points toward historical failures. Missing is zero.",
            x["left"],
            x["right"],
            x["target"],
        )
    rng.shuffle(rows)
    return rows


def emit(path):
    rows = experiment()
    path.mkdir(exist_ok=False)
    public = [dict(id=r["id"], prompt=r["prompt"]) for r in rows]
    (path / "prompts.json").write_text(json.dumps(public))
    print(
        {k: v for k, v in secom().items() if k != "pairs"}, len(rows), ddr.digest(rows)
    )


if __name__ == "__main__":
    emit(BASE / "experiment")
