"""B111 option-order audit. Public MixedWM maps and authorized Q2 projections stay distinct."""

import sys
from collections import Counter
from pathlib import Path

from v6.seal import valid
from v11.core import encode, output, read, require, sha
from v13 import mixed
from v14.maps import REV, paths
from v15.vqa import mask
from v16.field_control import Evidence, exact
from v17 import wafer_review as previous

RESULT = Path("results/v18/wafer.json")
META = Path("vault/v18/wafervqaanon.json")


def order(key, view):
    return sorted(range(8), key=lambda k: sha(encode([key, view, k])))


def selected(bits, permutation):
    require(type(bits) is int and 0 <= bits <= 255 and mask(permutation) == 255)
    return [i for i, b in enumerate(permutation) if bits & (1 << b)]


def paired(rows):
    """Each row consists of one truth and two independently decoded predictions."""
    n = agree = answered = passed = release = escape = defect = 0
    omissions = extras = correct_detection = 0
    breakdown = Counter()
    totals = Counter()
    for y, a, b in rows:
        require(type(y) is int and 0 <= y < 256)
        require(all(v is None or type(v) is int and 0 <= v < 256 for v in (a, b)))
        n += 1
        defect += y != 0
        totals[y] += 1
        if a is None or b is None:
            continue
        answered += 1
        agree += a == b
        omissions += bool(y & ~(a & b))
        extras += bool((a | b) & ~y)
        correct_detection += bool(a) == bool(y) == bool(b)
        if a == b == y:
            passed += 1
            breakdown[y] += 1
        if a == b == 0:
            release += 1
            escape += y != 0
    require(n)
    return {
        "n": n,
        "both_answered": answered,
        "consistent": agree,
        "paired_exact": passed,
        "exact_all": passed / n,
        "defect": defect,
        "binary_pair_correct": correct_detection,
        "omits_component": omissions,
        "adds_component": extras,
        "macro_pair": sum(breakdown[k] / totals[k] for k in sorted(totals))
        / len(totals),
        "release": release,
        "escape": escape,
        "risk_released": escape / release if release else None,
        "miss_rate": escape / defect if defect else None,
    }


def authorized(root, auth_pin, tuple_pin, step_pin, qa, fa):
    # Reuse the signed v17 schema, not a re-keyed or re-labeled table.
    baseline = previous.audit(root, auth_pin, tuple_pin, qa, fa)
    ev = Evidence(root)
    form = ev.pinned("authorization.json", auth_pin)
    refs = ev.original(form["projection"], True)
    first = ev.pinned("predictions.json", tuple_pin)["choices"]
    second = ev.pinned("step.json", step_pin)
    exact(second, "authorization_sha256 view choices")
    require(second["authorization_sha256"] == auth_pin and second["view"] == "step")
    require(type(second["choices"]) is dict and set(first) == set(second["choices"]))

    def decode(v, key):
        return None if v is None else mask(previous.decode(key, v))

    def records():
        for r in refs.values():
            token = r["token"]
            yield (
                mask(r["reference"]),
                decode(first[token], r["tuple_order"]),
                decode(second["choices"][token], r["step_order"]),
            )

    result = paired(records())
    require(result["n"] == baseline["n"])
    return {"reviewed_projection": result, "official_score": None, "rankable": False}


def proxy(y, p):
    def coded(mode):
        for j, (actual, pred) in enumerate(zip(y, p, strict=True)):
            t = sha(encode(["map18", j]))
            a, b = order(t, 0), order(t, 1)
            u = selected(pred, a)
            v = selected(pred, b) if mode == "semantic" else u
            yield actual, mask(previous.decode(a, u)), mask(previous.decode(b, v))

    return {mode: paired(coded(mode)) for mode in ("semantic", "copy_positions")}


def native():
    require(len(paths(read(META))) == 38015)
    audit, x, t, q, y = mixed.prepare()
    require(audit == read("results/v13/mixed.json")["audit"])
    import numpy as np

    # Sorted hash of the dihedral class, one member per class, no per-label tuning.
    test = np.arange(len(t)) % 5 == 0
    test_x = np.concatenate([x[test], q])
    test_y = [int(v) for v in t[test]] + y
    p = mixed.predict(x[~test], t[~test], test_x)
    return {
        "revision": REV,
        "gated": "manual",
        "official_score": None,
        "official_questions_run": 0,
        "proxy": "public MixedWM38 source maps, local permutation diagnostic, mixed real/synthetic",
        "dev": int((~test).sum()),
        "test": len(test_y),
        "control_1_in_5": int(test.sum()),
        "answer_pin": sha(encode(p)),
        "local": proxy(test_y, p),
        "rankable": False,
    }


def verify():
    a = read(RESULT)
    require(
        a["revision"] == REV
        and a["gated"] == "manual"
        and a["official_score"] is None
        and not a["official_questions_run"]
    )
    require(
        a["rankable"] is False
        and valid(a["answer_pin"])
        and a["dev"] + a["test"] == 36890
        and a["control_1_in_5"] == 1578
    )
    x, z = [a["local"][k] for k in ("semantic", "copy_positions")]
    for h in [x, z]:
        require(h["n"] == h["both_answered"] == a["test"])
        require(
            0 <= h["paired_exact"] <= h["consistent"] <= h["n"]
            and h["exact_all"] == h["paired_exact"] / h["n"]
        )
        require(0 <= h["escape"] <= min(h["defect"], h["release"]) <= h["n"])
        require(0 < h["defect"] <= h["n"] and h["release"] > 0)
        require(
            h["escape"] <= h["omits_component"] <= h["defect"]
            and h["paired_exact"] <= h["binary_pair_correct"] <= h["n"]
        )
        require(
            max(h["omits_component"], h["adds_component"])
            <= h["n"] - h["paired_exact"]
            <= h["omits_component"] + h["adds_component"]
        )
        require(
            h["risk_released"] == h["escape"] / h["release"]
            and h["miss_rate"] == h["escape"] / h["defect"]
        )
    require(
        x["consistent"] == x["n"]
        and x["paired_exact"] > z["paired_exact"]
        and x["release"] == z["release"]
    )
    return a


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            output(verify())
        case ["fetch"]:
            import requests
            from v14.maps import SOURCE

            r = requests.get(SOURCE, timeout=60)
            r.raise_for_status()
            require(len(paths(r.json())) == 38015)
            META.parent.mkdir(exist_ok=True, parents=True)
            META.write_bytes(r.content)
        case ["native"]:
            output(native())
        case ["authorized", *args]:
            output(authorized(*args))
        case _:
            raise ValueError("unexpected args")
