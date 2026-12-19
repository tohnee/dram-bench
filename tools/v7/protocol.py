"""DDR5-16Gb, one rank, start-cycle probes. Inputs are command histories, not simulator verdicts."""

import random
from collections import deque

from v6.ddr import PROFILES, cases, digest


# Independent implementation of the selected timing relations. The added turnarounds
# are pinned simulator contracts, not a claim of normative JEDEC conformance.
def limits(rate, width):
    if (rate, width) not in PROFILES or type(rate) != int or type(width) != int:
        raise ValueError("unsupported DDR5 organization")
    fast = rate == 5600
    rcd, ras, rrdl, rtp, rfc = (45, 91, 14, 22, 824) if fast else (39, 78, 12, 19, 708)
    cwl, wr, wtrs, wtrl, rtw = (44, 84, 7, 28, 16) if fast else (38, 72, 6, 24, 14)
    return {
        "tRCD_RD": rcd,
        "tRCD_WR": rcd,
        "tRAS_PREpb": ras,
        "tRAS_PREab": ras,
        "tRP": rcd - 1,
        "tRRD_L": rrdl,
        "tRRD_S": 8,
        "tCCD_L": rrdl,
        "tCCD_S": 8,
        "tRTP": rtp,
        "tFAW": 32 if width == 8 else 40,
        "tRFC1_ACT": rfc - 1,
        "tRFC1_REFab": rfc,
        "write_pre": cwl + 8 + wr + 1,
        "write_preall": cwl + 8 + wr + 1,
        "write_read_L": cwl + 8 + wtrl,
        "write_read_S": cwl + 8 + wtrs,
        "read_write": rtw,
        "write_write_L": wtrl,
        "write_write_S": 8,
        "pre_ref": rcd,
        "preall_ref": rcd,
        "preall_act": rcd - 1,
        "read_preall": rtp,
    }


def refresh_due(rate, prefix, now):
    """Strict periodic diagnostic policy only. No deferral, no inferred reset epoch."""
    limits(rate, 8)
    last = next((t for t, c, g, b in reversed(prefix) if c == "REFab"), None)
    if type(now) != int or now < 0 or (prefix and now < prefix[-1][0]):
        raise ValueError("clock")
    if last is None:
        return "insufficient"
    d = now - last - 3900000 // (2000000 // rate)
    return "late" if d > 0 else "due" if d == 0 else "early"


def violations(rate, width, prefix, query, mutation=None):
    """Return all failed gates. Invalid stimulated histories and unsupported inputs are errors."""
    lim = limits(rate, width)
    if mutation:
        rule, d = mutation
        if d not in (-1, 1) or rule not in lim:
            raise ValueError("mutation")
        lim[rule] += d
    active = set()
    acts = deque(maxlen=4)
    past = []
    for event in [*prefix, query]:
        t, op, g, b = event
        if (
            any(type(n) != int or n < 0 for n in (t, g, b))
            or g >= (8 if width == 8 else 4)
            or b >= 4
            or op not in ("ACT", "RD", "WR", "PREpb", "PREab", "REFab")
            or (past and t <= past[-1][0])
        ):
            raise ValueError("command out of scope")
        failures = set()
        bank = (g, b)
        if op == "ACT" and bank in active:
            failures.add("activate_open")
        if op in ("RD", "WR") and bank not in active:
            failures.add("read_closed" if op == "RD" else "write_closed")
        if op == "REFab" and active:
            failures.add("refresh_open")
        if op == "ACT" and len(acts) == 4 and t - acts[0] < lim["tFAW"]:
            failures.add("tFAW")
        if past and t - past[-1][0] < (2 if past[-1][1] in ("ACT", "WR", "RD") else 1):
            failures.add("command_busy")
        for start, prev, group, bk in past:
            same = bank == (group, bk)
            distance = "L" if g == group else "S"
            label = None
            if prev == "ACT":
                if op == "ACT" and not same:
                    label = "tRRD_" + distance
                elif op in ("RD", "WR") and same:
                    label = "tRCD_" + op
                elif op == "PREab" or (op == "PREpb" and same):
                    label = "tRAS_" + op
            elif prev == "RD":
                if op == "RD":
                    label = "tCCD_" + distance
                if op == "WR":
                    label = "read_write"
                if op == "PREpb" and same:
                    label = "tRTP"
                if op == "PREab":
                    label = "read_preall"
            elif prev == "WR":
                if op == "RD":
                    label = "write_read_" + distance
                if op == "WR":
                    label = "write_write_" + distance
                if op == "PREpb" and same:
                    label = "write_pre"
                if op == "PREab":
                    label = "write_preall"
            elif prev in ("PREpb", "PREab"):
                if op == "ACT" and (same or prev == "PREab"):
                    label = "tRP" if prev == "PREpb" else "preall_act"
                if op == "REFab":
                    label = "pre_ref" if prev == "PREpb" else "preall_ref"
            elif prev == "REFab" and op in ("ACT", "REFab"):
                label = "tRFC1_" + op
            if label and t - start < lim[label]:
                failures.add(label)
        if len(past) == len(prefix):
            return sorted(failures)
        if failures:
            raise ValueError("illegal prefix: " + ",".join(sorted(failures)))
        if op == "ACT":
            active.add(bank)
            acts.append(t)
        elif op == "PREpb":
            active.discard(bank)
        elif op == "PREab":
            active.clear()
        past.append(event)


def probes(seed=0):
    rng = random.Random(seed)

    def extend(rate, w, label, prefix, q, ticks, expected, kind, source):
        shift = rng.randrange(500, 50000) if seed else 0
        gx, bx = (rng.randrange(4), rng.randrange(4)) if seed else (0, 0)

        def remap(cmd, g, b):
            return [cmd, 0, 0] if cmd in ("PREab", "REFab") else [cmd, g ^ gx, b ^ bx]

        ev = [[t + shift, *remap(*ev)] for t, *ev in prefix]
        out.append(
            {
                "id": f"{rate}B-x{w}-{label}",
                "kind": kind,
                "rule": label,
                "speed": rate,
                "width": w,
                "prefix": ev,
                "query": remap(*q),
                "ticks": [v + shift for v in ticks],
                "expected": expected,
                "source": source,
            }
        )

    out = []
    edge = [False, True, True]
    for c in cases():
        extend(
            c["speed"],
            c["width"],
            c["rule"],
            c["prefix"],
            c["query"],
            c["ticks"],
            edge,
            "minimum",
            "SK-16Gb-rev1.1/table-" + c["source_table"],
        )
    for rate, w in PROFILES:
        a = [0, "ACT", 0, 0]
        two = [a, [20, "ACT", 1, 0]]
        rd = [a, [100, "RD", 0, 0]]
        wr = [a, [100, "WR", 0, 0]]
        pre = [a, [100, "PREpb", 0, 0]]
        allp = [a, [100, "PREab", 0, 0]]
        # Nominal first-issue cycles frozen independently of violations().
        for name, h, cmd, g, lo, hi in [
            ("write_pre", wr, "PREpb", 0, 219, 237),
            ("write_preall", wr, "PREab", 0, 219, 237),
            ("write_read_L", wr, "RD", 0, 170, 180),
            ("write_read_S", two + wr[1:], "RD", 1, 152, 159),
            ("read_write", rd, "WR", 0, 114, 116),
            ("write_write_L", wr, "WR", 0, 124, 128),
            ("write_write_S", two + wr[1:], "WR", 1, 108, 108),
            ("pre_ref", pre, "REFab", 0, 139, 145),
            ("preall_ref", allp, "REFab", 0, 139, 145),
            ("preall_act", allp, "ACT", 0, 138, 144),
            ("read_preall", rd, "PREab", 0, 119, 122),
        ]:
            t = lo if rate == 4800 else hi
            extend(
                rate,
                w,
                name,
                h,
                [cmd, g, 0],
                [t - 1, t, t + 1],
                edge,
                "minimum",
                "Ramulator-7bead6c/ddr5.py",
            )
        for label, h, cmd, b, ts in [
            ("read_closed", [a], "RD", 1, [100, 101, 102]),
            ("activate_open", [a], "ACT", 0, [100, 101, 102]),
            ("early_pre", wr, "PREpb", 0, [102, 104, 106]),
            ("early_read", wr, "RD", 0, [102, 104, 106]),
        ]:
            extend(
                rate,
                w,
                label,
                h,
                [cmd, 0, b],
                ts,
                [False] * 3,
                "scope",
                "audit-scope-48",
            )
        for label, h, cmd, b in [
            ("read_closed", two, "RD", 0),
            ("activate_open", allp, "ACT", 0),
            ("early_pre", wr, "PREpb", 0),
            ("early_read", wr, "RD", 0),
        ]:
            extend(
                rate,
                w,
                "control_" + label,
                h,
                [cmd, 0, b],
                [300, 301, 302],
                [True] * 3,
                "positive",
                "legal-control",
            )
    return out


def mutations(rows):
    isolated = detected = n = 0
    masked = []
    for r in rows:
        if r["kind"] != "minimum":
            continue
        for delta in (-1, 1):
            n += 1
            results = [
                violations(
                    r["speed"],
                    r["width"],
                    r["prefix"],
                    [t, *r["query"]],
                    (r["rule"], delta),
                )
                for t in r["ticks"]
            ]
            isolated += [r["rule"] not in v for v in results] != r["expected"]
            if [not v for v in results] != r["expected"]:
                detected += 1
            else:
                masked.append(r["id"])
    return {
        "isolated": isolated,
        "detected": detected,
        "injections": n,
        "masked": masked,
        "jedec_coverage": None,
    }


def native(rows):
    """Compare against the compiled pinned device without passing it rule or expectations."""
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    for r in rows:
        dut = DeviceUnderTest(
            ramulator.dram.DDR5(
                org_preset=f"DDR5_16Gb_x{r['width']}",
                timing_preset=f"DDR5_{r['speed']}B",
                rank=1,
            )
        )

        def addr(c, g, b, dut=dut):
            return (
                dut.addr_vec(BankGroup=-1, Bank=-1, Row=-1, Column=-1)
                if c in ("PREab", "REFab")
                else dut.addr_vec(BankGroup=g, Bank=b)
            )

        for t, *c in r["prefix"]:
            dut.issue(c[0], addr(*c), t)
        q = r["query"]
        got = [dut.probe(q[0], addr(*q), t).ready for t in r["ticks"]]
        gates = [
            violations(r["speed"], r["width"], r["prefix"], [t, *q]) for t in r["ticks"]
        ]
        if got != r["expected"] or got != [not v for v in gates]:
            raise RuntimeError((r["id"], got, gates))
        yield dict(**r, gates=gates, device=got, evidence=digest([r, got, gates]))


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    sys.path[:0] = ["vault/v7/ram", "vault/v7/ram/python"]
    samples = list(native(probes()))
    checks = {}
    for s in (5119, 195018):
        shifted = list(native(probes(s)))
        checks[s] = {"points": 3 * len(shifted), "digest": digest(shifted)}
    result = {
        "rows": samples,
        "mutations": mutations(samples),
        "metamorphic": checks,
        "standard_baseline": None,
        "closure": False,
        "source_lock": digest(json.loads(Path("data/extensions.json").read_text())[1]),
    }
    print(len(samples), result["mutations"], checks)
    Path("results/v7/ddr.json").write_text(json.dumps(result, indent=1) + "\n")
