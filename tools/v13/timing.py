"""Column command mode and scope probes. Explicit model/handbook boundaries."""

import sys
from functools import partial

from v11.core import output, require
from v12.timing import RAM, SOURCE, A, B, G, probe, profiles, ram_check, source_check


def sources():
    from pypdf import PdfReader

    h = source_check()
    reader = PdfReader(SOURCE)
    compact = lambda n: "".join(reader.pages[n - 1].extract_text().split()).lower()
    rules = compact(169)
    require(
        all(
            t in rules
            for t in (
                "4.8.5",
                "table48",
                "table49",
                "table50",
                "tccd_l_wr2",
                "rmw",
                "jw",
            )
        )
    )
    for n in (427, 428):
        page = compact(n)
        require(
            all(
                t in page
                for t in (
                    "tccd_l_wr2",
                    "max(16nck,10ns)",
                    "max(32nck,20ns)",
                    "tccd_l_wr",
                    "max(4nck,2.5ns)",
                )
            )
        )
    return {"ddr5": h, "archive": ram_check()}


def templates(f, s):
    # Gap in issue ticks; all source and target commands have equal lengths.
    if f == "DDR5":
        ps, cwl = (416, 38) if s == "DDR5_4800B" else (357, 44)

        def cycles(t, n):
            return max(n, 997 * t // (1000 * ps) + 1)

        long = cycles(5000, 8)
        fast = cycles(10000, 16)
        slow = cycles(20000, 32)
        for addr, k in ((A, "L"), (B, "M"), (G, "S")):
            yield "RD", "RD", addr, 8 if addr == G else long, "nCCD" + k, "read"
            yield (
                "WR",
                "RD",
                addr,
                cwl + 8 + (cycles(2500, 4) if addr == G else fast),
                "nWTR" + k,
                "write-read",
            )
            for label, gap in [("JW", fast), ("RMW", slow)]:
                yield (
                    "WR",
                    "WR",
                    addr,
                    8 if addr == G else gap,
                    "nCCD" + k + "_WR",
                    label,
                )
    else:
        # Reproduction assumptions from Ramulator2, not an independent standard.
        l, w, m, t = (4, 10, 7, 17) if f == "HBM3" else (5, 13, 9, 18)
        for addr in A, B, G:
            suffix = "S" if addr == G else "L"
            yield (
                "WR",
                "WR",
                addr,
                2 * (2 if addr == G else l),
                "nCCD" + suffix,
                "write",
            )
            yield (
                "WR",
                "RD",
                addr,
                2 * (12 + (m if addr == G else w)),
                "nWTR" + suffix,
                "write-read",
            )
            yield "RD", "WR", addr, 2 * t, "nRTW", "read-write"


def summary(rows):
    stats = {}
    for family in ("DDR5", "HBM3", "HBM4"):
        r = [a for a in rows if a["family"] == family]
        stats[family] = {
            "histories": len(r),
            "base_match": sum(a["default"] == "011" for a in r),
            "adjusted_match": sum(a["adjusted"] == "011" for a in r),
            "changed_probes": sum(a["default"] != a["adjusted"] for a in r),
            "early": sum(a["default"][0] == "1" for a in r),
            "blocked": sum(a["default"][1] == "0" for a in r),
        }
    keys = {}
    for r in rows:
        for j, y in enumerate(r["mutant"]):
            key = (r["profile"], r["field"], r["setting"], j)
            keys[key] = keys.get(key, False) or y != r["adjusted"]
    return {
        "families": stats,
        "unique_mutations": len(keys),
        "detected": sum(keys.values()),
        "masked": sorted([list(k) for k, v in keys.items() if not v]),
        "probes": 3 * len(rows),
    }


def replay():
    refs = sources()
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    rows = []
    for f, o, s, k in profiles():
        if k.get("prac") == "on":
            continue
        make = partial(getattr(ramulator.dram, f), org_preset=o, timing_preset=s, **k)
        base = make().resolve()[1]
        for src, tgt, addr, gap, key, mode in templates(f, s):
            prefix = [("ACT", A, 0)]
            if addr != A:
                prefix.append(("ACT", addr, 128))
            prefix.append((src, A, 256))

            def run(params, make=make, f=f, prefix=prefix, tgt=tgt, addr=addr, gap=gap):
                obj = make(**params)
                require(all(obj.resolve()[1][i] == v for i, v in params.items()))
                bits = probe(
                    DeviceUnderTest(obj),
                    f,
                    prefix,
                    tgt,
                    addr,
                    [255 + gap, 256 + gap, 257 + gap],
                )
                require(bits is not None)
                return bits

            value = gap if f == "DDR5" and mode in ("RMW", "JW") else base[key]
            original = run({})
            adapted = run({key: value})
            rows.append(
                {
                    "family": f,
                    "profile": o + "/" + s,
                    "source": src,
                    "target": tgt,
                    "mode": mode,
                    "scope": {A: "same", B: "sibling", G: "other_group"}[addr],
                    "field": key,
                    "gap": gap,
                    "default": original,
                    "preset": base[key],
                    "setting": value,
                    "adjusted": adapted,
                    "mutant": [run({key: value + delta}) for delta in (-1, 1)],
                }
            )
    return {
        "references": refs,
        "summary": summary(rows),
        "rows": rows,
        "jedec_coverage": None,
        "device_measurement": False,
    }


if __name__ == "__main__":
    output(replay())
