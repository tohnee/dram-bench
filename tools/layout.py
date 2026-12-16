"""Original KLayout/NGSpice scripting tasks. The host oracle uses discrete geometry and numeric samples."""

import functools
import itertools
import json
import math
import random
import re
import subprocess

import box
from export import root


def rect(b):
    a, c, d, e = b
    return set(itertools.product(range(a, d), range(c, e)))


def translate(s, x, y):
    return {(i + x, j + y) for i, j in s}


def grow(s, k):
    return {
        (i + u, j + v) for i, j in s for u in range(-k, k + 1) for v in range(-k, k + 1)
    }


def perim(s):
    return sum(
        (i + u, j + v) not in s
        for i, j in s
        for u, v in [(1, 0), (0, 1), (-1, 0), (0, -1)]
    )


def raster(polys):
    # Independent scanline parity on exact half-integer centers (Manhattan polygons only).
    points = set()
    for rings in polys:
        rows = {}
        for ring in rings:
            if len(ring) < 4:
                raise ValueError()
            for (x, y), (u, v) in zip(ring, ring[1:] + ring[:1]):
                if max(abs(x), abs(y)) > 100:
                    raise ValueError()
                if y == v:
                    continue
                if x != u:
                    raise ValueError()
                for j in range(min(y, v), max(y, v)):
                    rows.setdefault(j, []).append(x)
        for j, xx in rows.items():
            xx.sort()
            if len(xx) % 2:
                raise ValueError()
            for a, b in zip(xx[::2], xx[1::2]):
                points.update((x, j) for x in range(a, b))
    return points


@functools.cache
def trace(i):
    r, c = [(720, 2), (1110, 3), (590, 4)][i]
    cir = f"""trace
Vin in 0 PULSE(0 1 1n 20p 20p 14n 30n)
R1 in out {r}
C1 out 0 {c}p
.tran 0.25n 22n
.print tran v(out)
.end
"""
    res = box.run(["ngspice", "-n", "-b"], stdin=cir)
    rows = [
        (float(t) * 1e9, float(v))
        for t, v in re.findall(r"(?m)^\d+\s+([.\deE+-]+)\s+([.\deE+-]+)", res.stdout)
    ]
    if res.returncode or len(rows) < 90 or max(v for t, v in rows) < 0.9:
        raise RuntimeError("bad trace")
    return rows


def fixture(tag, i, k):
    rng = random.Random(f"fixture-{tag}-{i}")
    n = rng.randint

    def boxes():
        return {
            x: [
                (a, b, a + n(2, 7), b + n(2, 6))
                for a, b in [
                    (n(1, 7), n(1, 9)),
                    (n(7, 15), n(4, 13)),
                    (n(2, 12), n(10, 16)),
                ]
            ]
            for x in "ABC"
        }

    return dict(
        dbu=[0.001, 0.002, 0.005][i],
        at=[(0, 2), (12 + i, 5)],
        child=boxes(),
        top=boxes(),
        window=(3 + i, 4, 18 + i, 17),
        trace=trace(i) if k >= 17 else [],
        preload=k >= 2,
    )


def oracle(t, f):
    k = t["k"]
    layers = {}
    for name in "ABC":
        sub = set().union(*(rect(b) for b in f["child"][name]))
        layers[name] = set().union(
            *(rect(b) for b in f["top"][name]), *(translate(sub, *at) for at in f["at"])
        )
    a, b, c = [layers[n] for n in t["layers"]]
    x, y, d = t["params"]
    w = rect(f["window"])
    tr = f["trace"]
    lim = t["lim"]
    return [
        lambda: translate(a, x, y) & w,
        lambda: (a - b) & translate(w, x, y),
        lambda: translate(a | b, x, y) - c,
        lambda: ((a ^ b) - c) & translate(w, x, y),
        lambda: (a | b | c) & translate(w, x, y),
        lambda: ((a & b) | (a & c) | (b & c)) & translate(w, x, y),
        lambda: (grow(a, d) - a) - translate(b, x, y),
        lambda: grow(a & b, d) & translate(c, x, y),
        lambda: w - (a | translate(b, x, y) | grow(c, d)),
        lambda: ((a - b) | translate(c, x, y)) & w,
        lambda: (a | translate(a, x, y)) - (b | c),
        lambda: (grow(a, d) & b) - (translate(c, x, y) | a),
        lambda: (a & b) ^ translate(a & c, x, y),
        lambda: len((a | translate(b, x, y)) & w) * f["dbu"] ** 2,
        lambda: perim((a - translate(b, x, y)) & w) * f["dbu"],
        lambda: len((a & b) - translate(c, x, y)) * 100 / len(a),
        lambda: len(((a | translate(b, x, y)) ^ c) & w),
        lambda: next(t for t, v in tr if v >= lim),
        lambda: sum(
            (q - p) * (v + u) / 2
            for (p, u), (q, v) in zip(tr, tr[1:])
            if p >= lim and q <= 15
        ),
        lambda: (
            next(t for t, v in tr if t > 15 and v <= lim)
            - next(t for t, v in tr if v >= lim)
        ),
    ][k]()


def tasks():
    out = []
    for k in range(20):
        for j in range(8 if k < 18 else 7):
            tag = f"L{k + 1:02}-{j + 1:02}"
            a, b, c = list(itertools.permutations("ABC"))[(k + j) % 6]
            x, y, d = j - 4, (3 * j + k) % 7 - 3, j % 3 + 1
            limit = 1.5 + j * 0.75 if k == 18 else round(0.2 + j * 0.08, 2)
            dx = f"({x},{y})"
            ma = f"{a}.moved({x},{y})"
            mb = f"{b}.moved({x},{y})"
            mc = f"{c}.moved({x},{y})"
            ra = f"db.Region(top.begin_shapes_rec(i{a}))"
            rb = f"db.Region(top.begin_shapes_rec(i{b}))"
            mw = f"W.moved({x},{y})"
            spec, ref = [
                (
                    f"Collect layer {a} over full hierarchy, shift by {dx}, clip to W.",
                    f"{ra}.moved({x},{y}) & W",
                ),
                (
                    f"Recursively collect layers. Return {a} with {b} removed, clipped to W shifted by {dx}.",
                    f"({ra}-{rb}) & {mw}",
                ),
                (
                    f"Move the union of {a} and {b} by {dx}, then remove original {c}.",
                    f"({a}|{b}).moved({x},{y})-{c}",
                ),
                (
                    f"Only inside W shifted by {dx} keep locations on exactly one of {a} and {b} but never on {c}.",
                    f"(({a}^{b})-{c}) & {mw}",
                ),
                (f"Keep any metal in A,B,C within W shifted by {dx}.", f"(A|B|C)&{mw}"),
                (
                    f"Inside W shifted by {dx}, return points covered by at least two metal layers.",
                    f"((A&B)|(B&C)|(C&A))&{mw}",
                ),
                (
                    f"Outer ring {d} DBU around {a}, subtract {b} shifted by {dx}. Exclude the core.",
                    f"({a}.sized({d})-{a})-{mb}",
                ),
                (
                    f"Grow the overlap of {a} and {b} by {d} DBU. Restrict to {c} shifted by {dx}.",
                    f"({a}&{b}).sized({d}) & {mc}",
                ),
                (
                    f"Free area in W after reserving all of {a}, {b} shifted by {dx}, and {c} grown by {d} DBU.",
                    f"W-({a}|{mb}|{c}.sized({d}))",
                ),
                (
                    f"ECO in W. Starting from {a}, delete {b}, then add {c} moved by {dx}. Return final geometry inside W.",
                    f"(({a}-{b})|{mc})&W",
                ),
                (
                    f"Replicate {a} once at offset {dx}, retain original. Cut away either {b} or {c}.",
                    f"({a}|{ma})-({b}|{c})",
                ),
                (
                    f"Within {b}, select the outer-only halo of {a} of width {d} DBU except where {c} moved by {dx} blocks it.",
                    f"({a}.sized({d})&{b})-({mc}|{a})",
                ),
                (
                    f"Return change mask between overlap({a},{b}) and the overlap({a},{c}) shifted as a whole by {dx}.",
                    f"({a}&{b})^({a}&{c}).moved({x},{y})",
                ),
                (
                    f"Physical area in square micrometres inside W of the union of {a} with {b} shifted by {dx}.",
                    f"(({a}|{mb})&W).area()*ly.dbu*ly.dbu",
                ),
                (
                    f"Perimeter in micrometres including holes after subtracting {b} moved by {dx} from {a} and clipping to W.",
                    f"(({a}-{mb})&W).merged().perimeter()*ly.dbu",
                ),
                (
                    f"What percent of the entire {a} area is also on {b} but not on {c} moved by {dx}?",
                    f"(({a}&{b})-{mc}).area()*100/{a}.area()",
                ),
                (
                    f"Inside W, area in DBU² changed between {a} union shifted {b} (offset {dx}) and original {c}.",
                    f"((({a}|{mb})^{c})&W).area()",
                ),
                (
                    f"First sampled time at which voltage reaches at least {limit} V. Do not interpolate.",
                    f"min(t for t,v in trace if v>={limit})",
                ),
                (
                    f"Trapezoidal integral V·ns, only intervals whose two endpoints lie within [{limit},15] ns inclusive. Skip partial intervals.",
                    f"sum((q-p)*(u+v)/2 for (p,u),(q,v) in zip(trace,trace[1:]) if p>={limit} and q<=15)",
                ),
                (
                    f"Pulse width from first sample at or above {limit} V to first sample strictly after 15 ns at or below {limit} V. No interpolation.",
                    f"min(t for t,v in trace if t>15 and v<={limit})-min(t for t,v in trace if v>={limit})",
                ),
            ][k]
            header = "Submit one Python expression only. "
            if k < 17:
                header += "KLayout klayout.db as db. ly is Layout, top is Cell, iA/iB/iC are layer indices, W is a Region. "
                if k >= 2:
                    header += "A,B,C are merged recursive Regions. "
                header += "Offsets in integer DBU. Growth uses square corners. "
                header += "Return a db.Region. " if k < 13 else "Return a number. "
            else:
                header += "trace is a time-ordered list of ngspice (time_ns, voltage_V) pairs from a single pulse with edges at 1 and ~15 ns. Return a number. "
            header += "Available builtins min max sum len abs round zip enumerate range int float any all sorted. "
            out.append(
                dict(
                    id=tag,
                    track="eda",
                    group="GDS" if k < 13 else "Metrology" if k < 17 else "Transient",
                    family=f"L{k + 1:02}",
                    prompt=header + spec,
                    critical=False,
                    ref=ref,
                    k=k,
                    params=[x, y, d],
                    layers=a + b + c,
                    lim=limit,
                )
            )
    return out


def check(t, source):
    fixtures = [fixture(t["id"], i, t["k"]) for i in range(3)]
    try:
        r = box.run(
            ["python3", "-S", "/opt/layout_worker.py"],
            stdin=json.dumps(dict(source=source, fixtures=fixtures)),
            mounts=[(root / "tools/layout_worker.py", "/opt/layout_worker.py")],
            timeout=6,
        )
    except subprocess.TimeoutExpired:
        return dict(state="timeout")
    if r.returncode:
        if "ModuleNotFoundError" in r.stderr:
            raise RuntimeError(r.stderr[:400])
        return dict(state="runtime")
    res = json.loads(r.stdout)
    if "error" in res:
        return dict(state="invalid", detail=res["error"])
    tally = []
    for f, g in zip(fixtures, res["actual"], strict=True):
        v = oracle(t, f)
        try:
            valid = (
                (isinstance(g, list) and raster(g) == v)
                if type(v) == set
                else type(g) in [int, float]
                and math.isclose(v, g, abs_tol=1e-10, rel_tol=1e-7)
            )
        except (TypeError, ValueError, OverflowError):
            valid = False
        tally.append(valid)
    return dict(state="pass" if all(tally) else "mismatch", fixtures=tally)


def controls():
    out = {}
    for t in tasks():
        ok = check(t, t["ref"])
        wrong = check(t, "W" if t["k"] < 13 else "123456")
        out[t["id"]] = dict(reference=ok, negative=wrong)
        if ok["state"] != "pass" or wrong["state"] != "mismatch":
            raise RuntimeError((t["id"], ok, wrong))
    return out


if __name__ == "__main__":
    print(json.dumps(controls(), indent=1))
