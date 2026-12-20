"""Matched mechanism challenges. No labels, ordering or partner identity in x."""

import random
from decimal import Decimal
from itertools import combinations

from v7 import protocol
from v11.core import encode, require, sha
from v12 import timing as device
from v15 import state as sta
from v15 import timing
from v16.eng_state import BLOCKS

from . import dv, theory

THEORY = ("repair", "screen", "eco")
ENGINEERING = ("ddr", "chain", "bank", "state", "circuit")
ALL = THEORY + ENGINEERING + ("dv",)
SPLITS = ("dev", "challenge")
GATES = ("tRCD_RD", "tRRD_L", "tRRD_S", "tFAW")


def ddr(x):
    masks = []
    for t in x["ticks"]:
        failures = protocol.violations(
            x["speed"], x["width"], x["prefix"], [t, *x["query"]]
        )
        masks.append(sum(1 << GATES.index(k) for k in failures))
    return [not masks[0], *masks]


def chain(x):
    p = x["prefix"]
    edge = timing.schedule(x["family"], x["params"])
    delay = p[-1][1] - (256 if len(p) == 2 else edge["RDA"])
    bound = edge[x["query"]] + delay
    return [x["ticks"][0] >= bound, bound, *[int(t >= bound) for t in x["ticks"]]]


def bank(x):
    service = []
    for t in range(64):
        if t in x["stall"]:
            continue
        for i, (arrival, ready) in enumerate(x["requests"]):
            if i in service or arrival > t:
                continue
            if ready <= t:
                service.append(i)
                if i == 0:
                    first = t
                break
            if x["policy"] == "fifo":
                break
        if len(service) == len(x["requests"]):
            return [first <= x["deadline"], first, *service]
    raise ValueError("unfinished trace")


def state(x):
    def parse(commands):
        fields = {}
        for line in commands[1:7]:
            tokens = line.split()
            index = 2 if tokens[0] == "set_clock_uncertainty" else 4
            value = int(Decimal(tokens.pop(index)) * 1000)
            fields[tuple(tokens)] = value
        require(len(fields) == 6)
        return fields

    a, b = map(parse, [x["reference"], x["candidate"]])
    diff = [b[k] - a[k] for k in a]
    return [not any(diff), *diff]


def circuit(x):
    m = x["measurements"]
    tests = [
        m["supply"] > 0,
        m["high"] > 800,
        m["low"] < 200,
        0 < m["delay"] < 1000,
        400 < m["z"] < 600,
    ]
    return [all(tests), sum(1 << i for i, v in enumerate(tests) if not v)]


SOLVE = {k: getattr(theory, k) for k in THEORY}
SOLVE.update(
    dv=dv.diagnose, ddr=ddr, chain=chain, bank=bank, state=state, circuit=circuit
)


def protocols(rng, held):
    for speed, width in protocol.PROFILES:
        if (speed == 5600) != held:
            continue
        lim = protocol.limits(speed, width)
        for j in range(12):
            start = rng.randrange(50 * j, 50 * j + 45)
            bg, ba = rng.randrange(4), rng.randrange(4)
            p = [[start, "ACT", bg, ba]]
            q = [
                ["RD", bg, ba],
                ["ACT", bg, (ba + 1) % 4],
                ["ACT", (bg + 1) % 4, ba],
                ["ACT", bg, (ba + 1) % 4],
            ][j % 4]
            if j % 4 == 3:
                p += [[start + 8 * i, "ACT", (bg + i) % 4, ba] for i in range(1, 4)]
            t = start + lim[GATES[j % 4]]
            x = {
                "kind": "ddr",
                "speed": speed,
                "width": width,
                "prefix": p,
                "query": q,
                "limits": [lim[k] for k in GATES],
            }
            others = [t + rng.choice([-3, -2, 0, 2]), t + rng.choice([1, 3, 5])]
            rng.shuffle(others)
            yield (
                str(speed),
                [
                    {**x, "ticks": [t + offset, *others]}
                    for offset in (rng.randrange(3), -rng.randint(1, 3))
                ],
            )
    for f, o, s, kw in device.profiles():
        if kw.get("prac") == "on" or (f == "HBM4" or s == "DDR5_5600B") != held:
            continue
        base = timing.values(f, s)
        for j, cmd in enumerate(timing.schedule(f, base)):
            key = "nWR" if j == 0 else "nRP"
            params = list(base)
            idx = timing.KEYS.index(key)
            params[idx] += rng.choice([-1, 1])
            edge = timing.schedule(f, params)
            a = rng.randrange(1, 50) * 2
            t = edge[cmd] + a
            x = {
                "kind": "chain",
                "family": f,
                "org": o,
                "preset": s,
                "options": kw,
                "override": {key: params[idx]},
                "params": params,
                "query": cmd,
                "ticks": [
                    t + rng.randrange(3),
                    t - rng.randint(1, 5),
                    t + rng.randint(4, 7),
                ],
            }
            pair = []
            for lag in (0, rng.choice([4, 6, 8])):
                history = [["ACT", 0], ["WR", 256 + a + (0 if j else lag)]]
                if j:
                    history.append(["RDA", edge["RDA"] + a + lag])
                pair.append({**x, "prefix": history})
            yield s, pair


def controllers(rng, held):
    policy = "ready" if held else "fifo"
    for j in range(18):
        a = 2 * j
        c = a + rng.randrange(1, 5)
        d = c + rng.choice([2, 3, 7, 9])
        arrivals = [a, a, c, d]
        requests = [[t, t + rng.randrange(0, 7)] for t in arrivals]
        x = {
            "kind": "bank",
            "a": a,
            "c": c,
            "d": d,
            "policy": policy,
            "requests": requests,
            "stall": [a + 8, a + 11],
            "deadline": 0,
        }
        t = bank(x)[1]
        x["deadline"] = t
        # Equal-sized stall sets, one overlaps the first grant.
        yield policy, [{**x, "stall": sorted(x["stall"] + [v])} for v in [a + 10, t]]
    block, pin, out = BLOCKS[int(held)]
    swaps = list(combinations(range(1, 7), 2))
    for i, (a, b) in enumerate(swaps):
        ref = next(sta.rules(pin, out, 2 + i))[1]
        order = list(range(1, 7))
        rng.shuffle(order)
        pair = []
        for change in (False, True):
            lines = ref[:]
            for j in order:
                target = b if change and j == a else a if change and j == b else j
                pos = 2 if j <= 2 else 4
                val = Decimal(ref[target].split()[2 if target <= 2 else 4])
                words = ref[j].split()
                words[pos] = f"{val:.3f}"
                lines[j] = " ".join(words)
            pair.append(
                {
                    "kind": "state",
                    "block": block,
                    "reference": ref,
                    "candidate": [ref[0], *[lines[j] for j in order], ref[7]],
                }
            )
        yield block, pair


def circuits(rng, held):
    # Ideal RC step from zero, sampled after 1 ns. The other channels are imposed stimuli.
    import math

    for i in range(16):
        supply = rng.randint(1, 10000)
        cap = rng.randint(150, 450)

        def item(c, z, supply=supply):
            m = {
                "high": round(1000 * (1 - math.exp(-1000 / c))),
                "low": round(1000 * math.exp(-1000 / c)),
                "delay": round(c * math.log(2)),
                "supply": supply,
                "z": z,
            }
            return {"kind": "circuit", "cap_fF": c, "measurements": m}

        z = rng.randint(450, 550)
        yield (
            ("RC_load" if held else "Z_bias"),
            [
                item(cap, z),
                item(rng.randint(700, 2100), z)
                if held
                else item(cap, rng.choice([350, 635])),
            ],
        )


def make(seed, split):
    require(split in SPLITS and type(seed) == int)
    rng = random.Random(seed)
    groups = []
    for factory in (theory.generate, protocols, controllers, circuits, dv.generate):
        for tag, items in factory(rng, split == "challenge"):
            k = items[0]["kind"]
            paired = [(x, SOLVE[k](x)) for x in items]
            require([y[0] for _, y in paired] == [True, False])
            groups.append((k, tag, paired))
    # Regroup some opposite contrasts into both-positive and both-negative
    # controls without reusing any instances. Do not expose matching information.
    rows = []
    for k in ALL:
        units = [(tag, p) for kind, tag, p in groups if kind == k]
        for i in range(0, len(units) - 1, 6):
            if units[i][0] != units[i + 1][0]:
                continue
            a, b = units[i][1], units[i + 1][1]
            a[1], b[0] = b[0], a[1]
        for tag, p in units:
            label = "stable" if p[0][1][0] == p[1][1][0] else "opposite"
            pair = rng.getrandbits(96)
            for x, y in p:
                rows.append(
                    {
                        "id": f"{rng.getrandbits(96):024x}",
                        "group": k + "/" + tag,
                        "pair": str(pair),
                        "mode": label,
                        "x": x,
                        "y": y,
                    }
                )
    rng.shuffle(rows)
    require(len({sha(encode(r["x"])) for r in rows}) == len(rows))
    return rows
