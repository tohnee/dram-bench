"""Adaptive identification of faults in a one-entry ready/valid buffer."""

from functools import lru_cache


def simulate(stream, h):
    q = -1
    out = []
    for tick, (offer, ready) in enumerate(stream, 1):
        full = q != -1
        pop = full and ready
        bypass = h == 3 and not full and offer and ready
        out.append(tick if bypass else q if pop else -1)
        if bypass:
            continue
        if pop:
            if offer and h != 2:
                q = tick
            elif not (h == 4 and not offer):
                q = -1
        elif not full and offer:
            q = tick
        elif full:
            if h == 1 and offer:
                q = tick
            if h == 5:
                q = -1
    return out


def diagnose(x):
    """Minimax total elapsed cost. Tie-break on lowest test index."""
    table = []
    for stream, samples in zip(x["tests"], x["observe"], strict=True):
        view = {}
        for h in x["hypotheses"]:
            trace = simulate(stream, h)
            view[h] = tuple(trace[i] for i in samples)
        table.append(view)

    @lru_cache(None)
    def cost(group):
        if len(group) == 1:
            return 0, -1, 0
        options = []
        for i, view in enumerate(table):
            branches = set()
            for observation in set(view.values()):
                b = tuple(
                    (h, left - int(observation != view[h]))
                    for h, left in group
                    if left or observation == view[h]
                )
                if b:
                    branches.add(b)
            if group in branches:
                continue
            rest = [cost(b)[0] for b in branches]
            if min(rest) >= 0:
                options.append((x["costs"][i] + max(rest), i))
        if not options:
            return -1, -1, 0
        v, j = min(options)
        return v, j, sum(c == v for c, _ in options)

    n, t, ties = cost(tuple((h, x.get("lies", 0)) for h in x["hypotheses"]))
    return [0 <= n <= x["budget"], n, t, ties]


def generate(rng, held):
    for i in range(12):
        while True:
            tests = [
                [[rng.randrange(2), rng.randrange(2)] for _ in range(8)]
                for j in range(10)
            ]
            x = {
                "kind": "dv",
                "lies": int(held and i % 3 != 0),
                "tests": tests,
                "costs": [rng.randint(1, 7) for _ in tests],
                "observe": [
                    sorted(rng.sample(range(1, 8), rng.randint(1, 2))) for _ in tests
                ],
                "hypotheses": [0, 1, 3, 5, 2, 4] if held else [0, 1, 3],
                "budget": 0,
            }
            level = diagnose(x)[1]
            if level > 0:
                break
        good = {**x, "budget": level}
        bad = {**x, "budget": level - 1}
        if i % 4 == 0:
            bad = {**good, "observe": [[0] for _ in tests]}
        yield ("lost_replace_replay" if held else "overwrite_bypass"), [good, bad]
