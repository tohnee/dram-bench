"""First-order bitline charge sharing. Independent ngspice transient witness."""

from pathlib import Path
import hashlib, json, math, random, re, tempfile

TS = [200, 400, 700, 1100, 1800]
RULE = """One ideal switched DRAM cell. At t=0 the wordline connects a storage capacitor Cs to a bitline capacitance Cb via a constant on resistance R. Before sensing there is no source, gain, leakage, parasitic or other path. The cell starts at either low_mV or high_mV, the bitline at pre_mV. Each table row is an independent corner [Cs_fF,Cb_fF,R_ohm,low_mV,high_mV,pre_mV]. For each time in times_ps, evaluate the minimum absolute bitline change from precharge across BOTH data states and ALL corners, then subtract guard_mV once. Use unrounded differences, no interpolation between allowed times. Return exactly {"earliest_ps":first listed time with nonnegative margin or null,"final_margin_mV":signed worst margin at the last time within 0.05 mV}. This is a reduced-order diagnostic only.
"""


def curves(rows):
    out = []
    for cs, cb, r, lo, hi, pre in rows:
        tau = r * cs * cb / (cs + cb) / 1000
        for state in (lo, hi):
            out.append(
                [
                    abs(state - pre) * cs / (cs + cb) * (-math.expm1(-t / tau))
                    for t in TS
                ]
            )
    return out


def decode(c):
    return json.loads(c["prompt"].splitlines()[-1])


def cases(seed):
    out = []
    for n in range(8):
        rng = random.Random(f"charge/{seed}/{n}")
        rows = [
            [
                rng.randint(18, 28),
                rng.randint(160, 285),
                rng.randint(18000, 34000),
                rng.randint(45, 175),
                rng.randint(895, 1060),
                rng.randint(530, 600),
            ]
            for _ in range(3)
        ]
        worst = [min(x) for x in zip(*curves(rows))]
        # Two guard settings. Some pairs switch to no feasible operating point.
        i = n % 4 + 1
        for j, guard in enumerate(
            [
                (worst[i - 1] + worst[i]) / 2,
                (worst[i] + worst[i + 1]) / 2 if i < 4 else worst[-1] + 1.5,
            ]
        ):
            spec = dict(corners=rows, times_ps=TS, guard_mV=round(guard, 2))
            out.append(
                dict(
                    id=f"bl-{n}-{j}",
                    family="bitline_charge",
                    cluster=f"bl-{n}",
                    prompt=RULE + json.dumps(spec, separators=(",", ":")),
                )
            )
    return out


def reference(case):
    spec = decode(case)
    margins = [min(x) - spec["guard_mV"] for x in zip(*curves(spec["corners"]))]
    return dict(
        earliest_ps=next((t for t, m in zip(TS, margins) if m >= 0), None),
        final_margin_mV=round(margins[-1], 8),
    )


def grade(case, answer):
    key = reference(case)
    if type(answer) != dict:
        return dict(passed=False, critical=False, reason="format")
    t = answer.get("earliest_ps")
    m = answer.get("final_margin_mV")
    critical = type(t) in (float, int) and (
        key["earliest_ps"] is None or t < key["earliest_ps"]
    )
    ok = (
        set(answer) == set(key)
        and (t is None or type(t) == int)
        and t == key["earliest_ps"]
        and type(m) in (float, int)
        and -1e6 < m < 1e6
        and abs(m - key["final_margin_mV"]) <= 0.05
    )
    return dict(
        passed=ok,
        critical=critical,
        reason="pass" if ok else "premature" if critical else "margin_or_time",
    )


def mutant(case):
    return dict(reference(case), earliest_ps=TS[0])


def netlist(rows):
    lines = [
        "Bitline charge sharing after WL activation",
        ".options reltol=1e-7 abstol=1e-15",
    ]
    for i, (cs, cb, r, lo, hi, pre) in enumerate(rows):
        for b, v in enumerate((lo, hi)):
            k = 2 * i + b
            lines.extend(
                [
                    f"Cs{k} s{k} 0 {cs}f ic={v}m",
                    f"Cb{k} b{k} 0 {cb}f ic={pre}m",
                    f"R{k} s{k} b{k} {r}",
                ]
            )
    lines.append(".tran 0.5p 1801p 0 0.5p uic")
    for k in range(2 * len(rows)):
        for t in TS:
            lines.append(f".measure tran q{k}t{t} find v(b{k}) at={t}p")
    return "\n".join(lines + [".end", ""])


def verify(seed=20261217):
    import box

    traces = []
    items = cases(seed)
    for case in items[::2]:
        rows = decode(case)["corners"]
        deck = netlist(rows)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "share.cir").write_text(deck)
            proc = box.run(["ngspice", "-n", "-b", "share.cir"], tmp)
            vals = {
                key: float(v)
                for key, v in re.findall(
                    r"(?m)^(q\d+t\d+)\s+=\s+([.eE+0-9-]+)", proc.stdout
                )
            }
            if proc.returncode or len(vals) != 30:
                raise RuntimeError((proc.stderr[:180], proc.stdout[-300:]))
        sim = [
            [abs(vals[f"q{k}t{t}"] * 1000 - rows[k // 2][-1]) for t in TS]
            for k in range(6)
        ]
        err = max(abs(a - b) for x, y in zip(sim, curves(rows)) for a, b in zip(x, y))
        if err > 0.01:
            raise ValueError(err)
        for paired in items[len(traces) * 2 : len(traces) * 2 + 2]:
            guard = decode(paired)["guard_mV"]
            earliest = next((t for t, v in zip(TS, zip(*sim)) if min(v) >= guard), None)
            if earliest != reference(paired)["earliest_ps"]:
                raise ValueError("bin disagreement")
        traces.append(
            dict(
                cluster=case["cluster"],
                deck_sha256=hashlib.sha256(deck.encode()).hexdigest(),
                max_error_mV=err,
                volts=vals,
            )
        )
    return dict(
        measurements=30 * len(traces),
        max_error_mV=max(t["max_error_mV"] for t in traces),
        traces=traces,
    )
