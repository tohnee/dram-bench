"""Re-interpret existing HBM2 alerts as hypothetical hold/release actions with censored follow-up."""

from collections import defaultdict

from v11.core import bounded, output, read, require
from v13 import field_trial as t

from v14.cohort import bounds


def replay():
    cases, _ = t.samples()
    require(len(cases) == 360)
    res = {}
    for m, a in read(t.RAW).items():
        groups = defaultdict(list)
        all_pairs = []
        first = {}
        for (ts, g, _, _, y), p in zip(cases, a["votes"], strict=True):
            require(bounded(p, 0, 1))
            pair = (p <= 1 / 9, None if y is None else bool(y))
            groups[g[0]].append(pair)
            all_pairs.append(pair)
            first.setdefault(g, pair)
        results = [bounds(v) for v in groups.values()]
        res[m] = {
            "alerts": bounds(all_pairs),
            "first_per_source": bounds(list(first.values())),
            "sites": len(groups),
            "sites_no_release": sum(r["released"] == 0 for r in results),
            "sites_confirmed_escape": sum(r["confirmed_escapes"] > 0 for r in results),
        }
    return {
        "scope": "Calchas HBM2 conditional on trigger, retrospective only",
        "models": res,
        "rankable": False,
        "new_calls": 0,
    }


if __name__ == "__main__":
    output(replay())
