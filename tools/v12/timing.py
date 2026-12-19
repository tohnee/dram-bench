"""Native issue-edge replay. Vendor minima, hypotheses and open model estimates stay separate."""

import logging
import sys
import tarfile
from collections import Counter, defaultdict
from functools import partial
from pathlib import Path

from v11.core import digest, output
from v11.refresh import RAM


def require(cond, message="source mismatch"):
    if not cond:
        raise ValueError(message)


SOURCE = Path("vault/v11/hynix.pdf")
VENDOR_SHA = "e0d4974c15bfdc4f3b6be3e7fdbe6f1309576d2d954e205e7e550030dca14bcb"
NATIVE = "open_model"
VENDOR = "vendor_minima_and_interface"
CONDITIONAL = "conditional_prac_candidate"
SHARED = "same_tick_row_bus_candidate"


def ram_check():
    archive = Path("vendor/ramulator2.tar.gz")
    h = digest(archive)
    require(h == "13085ead38025b0045572d9dca05ea4168f1edfb175d2438f294691f82fc33b1")
    with tarfile.open(archive) as ram:
        names = ram.getnames()
        for file in ("ddr5", "hbm3", "hbm4"):
            rel = f"python/ramulator/dram/{file}.py"
            (name,) = [n for n in names if n.endswith("/" + rel)]
            require(ram.extractfile(name).read() == (RAM / rel).read_bytes(), file)
    return h


def source_check():
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    require(digest(SOURCE) == VENDOR_SHA)
    doc = PdfReader(SOURCE)
    common = ("tCCD_WTRA CWL + WBL/2 + tWR - tRTP", "tRTP Max(12nCK, 7.5ns)", "tWR 30")
    common += ("Max(16nCK,10ns)", "Max(4nCK,2.5ns)", "tRRD_S(1K) 8", "tRRD_S(2K) 8")
    pages = {
        23: ("Configuration 4 Gb x4 2 Gb x8 1 Gb x16", "Page size  1KB 1KB 2KB"),
        396: ("DDR5-4800B ", "40-39-39", "tRAS 32.000"),
        398: ("DDR5-5600B ", "46-45-45", "tRAS 32.000"),
        426: ("TwrMin * (1000 - Correction)", "Correction    = 3"),
        427: common + ("0.416", "Max(32nCK, 13.333ns)", "Max(40nCK, 16.666ns)"),
        428: common
        + ("0.357", "Max(32nCK, 11.428ns)", "Max(40nCK, 14.285ns)", "CWL=CL-2"),
    }
    for i, keys in pages.items():
        page = doc.pages[i - 1].extract_text()
        for k in keys:
            require(k in page, f"X08 p{i}: anchor {k} missing")
    return {
        "source": "v11/X08",
        "sha256": VENDOR_SHA,
        "page_anchor_counts": {str(i): len(keys) for i, keys in pages.items()},
    }


def profiles():
    for width in (8, 16):
        for rate in (4800, 5600):
            for prac in ("off", "on"):
                yield (
                    "DDR5",
                    f"DDR5_16Gb_x{width}",
                    f"DDR5_{rate}B",
                    {"prac": prac, "rank": 2},
                )
    for height in (4, 8):
        yield "HBM3", f"HBM3_16Gb_{height}hi", "HBM3_6400Mbps", {}
    for height in (4, 8, 16):
        yield "HBM4", f"HBM4_32Gb_{height}Hi", "HBM4_8000Mbps", {}


# Addresses are (group, bank, rank-or-SID, pseudochannel). First issue tick, not command end.
A = (0, 0, 0, 0)
B = (0, 1, 0, 0)
G = (1, 0, 0, 0)
S = (0, 0, 1, 0)
P = (0, 0, 0, 1)
ALL = (-1, -1, 0, 0)


def ddr(speed, prac, width):
    ps, cl, rcd, rp = {
        "DDR5_4800B": (416, 40, 39, 39),
        "DDR5_5600B": (357, 46, 45, 45),
    }[speed]

    def ck(t_ps):
        return 997 * t_ps // (1000 * ps) + 1

    act = [("ACT", A, 0)]
    if prac == "on":
        # Compare the model's conservative PREab guard with the conditional interpretation
        # in its source notes. Do not assign JEDEC verdicts.
        for rows in (1, 8, 9, 16):
            prefix = [("ACT", (i // 4, i % 4, 0, 0), i * 256) for i in range(rows)]
            at = rows * 256
            hist = prefix + [("PREab", ALL, at)]
            yield (
                f"PREab_{rows}_open",
                hist,
                "ACT",
                A,
                at + ck(40000 if rows > 8 else 36000) - 1,
                "nRPab",
                CONDITIONAL,
            )
        yield (
            "PREpb_1_open",
            act + [("PREpb", A, 256)],
            "ACT",
            A,
            256 + ck(36000) - 1,
            "nRP",
            NATIVE,
        )
        for cmd, addr, value, key in (
            ("RFMab", ALL, 350000, "nRFM"),
            ("RFMsb", (-1, 0, 0, 0), 300000, "nRFMsb"),
        ):
            yield (
                cmd + "_to_ACT",
                [(cmd, addr, 0)],
                "ACT",
                G,
                ck(value) - 1,
                key,
                NATIVE,
            )
        return
    cwl = cl - 2
    wr = ck(30000)
    rtp = max(12, ck(7500))
    for label, target, rest, field in (
        ("same_bank", A, wr - rtp, "nWR"),
        ("same_group", B, max(16, ck(10000)), "nWTRM"),
        ("other_group", G, max(4, ck(2500)), "nWTRS"),
    ):
        hist = act + ([("ACT", target, 128)] if target != A else []) + [("WR", A, 256)]
        yield (
            "WR_RDA_" + label,
            hist,
            "RDA",
            target,
            256 + cwl + 8 + rest,
            field,
            VENDOR,
        )
    yield (
        "WR_RD_same_bank",
        act + [("WR", A, 256)],
        "RD",
        A,
        256 + cwl + 8 + max(16, ck(10000)),
        "nWTRL",
        VENDOR,
    )
    # Same 0/8/16/24 ACT prefix, but x8 has a masked tFAW decrease.
    page_ns_ps = {"DDR5_4800B": (13333, 16666), "DDR5_5600B": (11428, 14285)}[speed]
    faw = max(32, ck(page_ns_ps[0])) if width == 8 else max(40, ck(page_ns_ps[1]))
    window = [("ACT", (i, 0, 0, 0), 8 * i) for i in range(4)]
    yield "fifth_ACT", window, "ACT", B, max(faw, 24 + 8), "nFAW", VENDOR
    yield "fifth_ACT_other_rank", window, "ACT", S, 26, None, NATIVE
    for cmd, delay, field in (("RDA", rtp, "nRTP"), ("WRA", cwl + 8 + wr, "nWR")):
        hist = act + [(cmd, A, 256)]
        yield cmd + "_ACT", hist, "ACT", A, 256 + delay + rp, field, VENDOR
        yield cmd + "_REFab", hist, "REFab", ALL, 256 + delay + rp + 1, field, VENDOR
    yield (
        "early_RDA_ACT",
        act + [("RDA", A, rcd)],
        "ACT",
        A,
        max(ck(32000), rcd + rtp) + rp,
        "nRTP",
        VENDOR,
    )
    for src, delay in (("RD", 10), ("WR", cwl + 8 + 2 - cl)):
        yield (
            src + "_RD_other_rank",
            act + [("ACT", S, 128), (src, A, 256)],
            "RD",
            S,
            256 + delay,
            "nCS",
            NATIVE,
        )


def hbm(family, org):
    # HBM3/4 settings are public-model assumptions, including estimated latencies.
    is3 = family == "HBM3"
    height = int(org.split("_")[-1][:-2])
    ps = 625 if is3 else 500

    def ck(ns):
        return (ns * 1000 + ps - 1) // ps

    rfc = ck(({4: 260, 8: 350} if is3 else {4: 400, 8: 450, 16: 530})[height])
    pb = ck(200 if is3 else 280)
    other = ck(8)
    rcd, rcdw, rp, rtp, wr, rrds, faw, ccdr = (
        (31, 15, 26, 9, 33, 4, 24, 3) if is3 else (39, 19, 33, 12, 42, 5, 30, 4)
    )
    for src in ("REF", "RFM"):
        yield (
            src + "ab_ACT",
            [(src + "ab", ALL, 0)],
            "ACT",
            A,
            2 * rfc - 2,
            "n" + ("RFC" if src == "REF" else "RFMab"),
            NATIVE,
        )
        yield src + "ab_other_PC", [(src + "ab", ALL, 0)], "ACT", P, 1, None, SHARED
        for label, tgt, delay, field in (
            ("same", A, pb, "n" + ("RFCpb" if src == "REF" else "RFMpb")),
            ("group", G, other, "nRREFD"),
            ("index", B, other, "nRREFD"),
            ("SID", S, other, "nRREFD"),
        ):
            if tgt == S and height == 4:
                continue
            hist = [(src + "pb", A, 0)]
            yield (
                src + "pb_ACT_" + label,
                hist,
                "ACT",
                tgt,
                2 * delay - 2,
                field,
                NATIVE,
            )
            yield (
                src + "pb_RFMpb_" + label,
                hist,
                "RFMpb",
                tgt,
                2 * delay,
                field,
                NATIVE,
            )
    act = [("ACT", A, 0)]
    for cmd, delay, pre, key in (
        ("RD", rcd, rtp, "nRTP"),
        ("WR", rcdw, 10 + 2 + wr, "nWR"),
    ):
        yield "ACT_" + cmd, act, cmd, A, 2 * delay + 1, "nRCD" + cmd, NATIVE
        yield (
            cmd + "_PREpb",
            act + [(cmd, A, 256)],
            "PREpb",
            A,
            256 + 2 * pre + 1,
            key,
            NATIVE,
        )
        yield (
            cmd + "A_REFpb",
            act + [(cmd + "A", A, 256)],
            "REFpb",
            A,
            256 + 2 * (pre + rp) + 1,
            key,
            NATIVE,
        )
    for label, dst, edge, field in (
        ("group", B, 2 * max(4, (2500 + ps - 1) // ps), "nCCDL"),
        ("different_group", G, 4, "nCCDS"),
        ("SID", S, 2 * ccdr, "nCCDR"),
        ("PC", P, 2, None),
    ):
        if dst == S and height == 4:
            continue
        yield (
            "RD_RD_" + label,
            act + [("ACT", dst, 128), ("RD", A, 256)],
            "RD",
            dst,
            256 + edge,
            field,
            NATIVE,
        )
    hist = [
        ("ACT", addr, i * 2 * rrds) for i, addr in enumerate((A, G, B, (1, 1, 0, 0)))
    ]
    yield "four_ACT_REFpb", hist, "REFpb", (0, 2, 0, 0), 2 * faw + 2, "nFAW", NATIVE


def matrix(p):
    family, org, speed, extra = p
    return (
        ddr(speed, extra["prac"], int(org.split("x")[-1]))
        if family == "DDR5"
        else hbm(family, org)
    )


def probe(device, family, history, target, addr, ticks):
    def vector(a):
        g, b, r, pc = a
        opts = (
            {"Rank": r}
            if family == "DDR5"
            else {"PseudoChannel": pc, "Sid": -1 if b < 0 else r}
        )
        return device.addr_vec(
            BankGroup=g,
            Bank=b,
            Row=0 if b >= 0 else -1,
            Column=0 if b >= 0 else -1,
            **opts,
        )

    for cmd, a, t in history:
        v = vector(a)
        if not device.probe(cmd, v, t).ready:
            return None
        device.issue(cmd, v, t)
    return "".join(
        "1" if device.probe(target, vector(addr), t).ready else "0" for t in ticks
    )


def summarize(rows):
    counts = Counter()
    scopes = defaultdict(Counter)
    unique = defaultdict(set)
    expected = {}
    for p in profiles():
        _, org, speed, opts = p
        label = "/".join([org, speed, opts.get("prac", "")]).rstrip("/")
        for name, _, _, _, edge, field, tier in matrix(p):
            require((label, name) not in expected)
            expected[label, name] = (edge, field, tier)
    triples = {"000", "001", "011", "111"}
    for r in rows:
        k = (r["profile"], r["case"])
        require(
            expected.pop(k, None) == (r["edge"], r["field"], r["scope"]),
            f"invalid or duplicate case {k}",
        )
        require(r["ready"] in triples, "invalid ready triple")
        if r["scope"] == CONDITIONAL:
            require(r["at_40ns"] in triples)
        require(
            len(r["mutations"]) == (2 if r["field"] and r["ready"] == "011" else 0),
            "mutation pair missing",
        )
        require(all(v is None or v in triples for v in r["mutations"]))
        counts["histories"] += 1
        for k in ("histories", "matched" if r["ready"] == "011" else "conflicts"):
            scopes[r["scope"]][k] += 1
        for bit, ideal in zip(r["ready"], "011", strict=True):
            counts["probes"] += 1
            if bit != ideal:
                counts["early_accept" if bit == "1" else "late_block"] += 1
        for i, bits in enumerate(r["mutations"]):
            kind = (
                "prefix_blocked"
                if bits is None
                else "unchanged"
                if bits == r["ready"]
                else "changed"
            )
            counts["mutation_" + kind] += 1
            unique[(r["profile"], r["field"], (-1, 1)[i])].add(kind)
    require(not expected, "omitted histories")
    return {
        "counts": dict(counts),
        "scopes": {k: dict(v) for k, v in scopes.items()},
        "distinct_mutations": len(unique),
        "detected": sum("changed" in v for v in unique.values()),
        "undetected": [
            list(k) for k, v in sorted(unique.items()) if "changed" not in v
        ],
    }


def replay():
    src = source_check()
    src["ramulator2_archive_sha256"] = ram_check()
    sys.path[:0] = [str(RAM / "python"), str(RAM)]
    import ramulator
    from tests.device_timings.harness import DeviceUnderTest

    excluded = {}
    for h in (4, 8, 16):
        org = f"HBM4_32Gb_{h}Hi"
        resolved = ramulator.dram.HBM4(
            org_preset=org, timing_preset="HBM4_16000Mbps"
        ).resolve()[1]
        excluded[org + "/HBM4_16000Mbps"] = sorted(
            k for k, v in resolved.items() if v < 0
        )
        require("nCWL" in excluded[org + "/HBM4_16000Mbps"])
    rows = []
    for p in profiles():
        family, org, speed, opts = p

        create = partial(
            getattr(ramulator.dram, family), org_preset=org, timing_preset=speed, **opts
        )

        baseline = create().resolve()[1]
        for name, hist, tgt, addr, edge, field, tier in matrix(p):
            points = [edge - 1, edge, edge + 1]

            run = partial(
                probe, family=family, history=hist, target=tgt, addr=addr, ticks=points
            )
            bits = run(DeviceUnderTest(create()))
            require(bits is not None, f"blocked baseline prefix: {p} {name}")
            conservative = None
            if tier == CONDITIONAL:
                ps = 416 if speed == "DDR5_4800B" else 357
                other_edge = hist[-1][-1] + (40000 * 997) // (1000 * ps)
                conservative = probe(
                    DeviceUnderTest(create()),
                    family,
                    hist,
                    tgt,
                    addr,
                    [other_edge - 1, other_edge, other_edge + 1],
                )
            mutation = []
            if field and bits == "011":
                for delta in (-1, 1):
                    val = baseline[field] + delta
                    require(
                        create(**{field: val}).resolve()[1][field] == val,
                        f"mutation ignored {field}",
                    )
                    mutation.append(run(DeviceUnderTest(create(**{field: val}))))
            rows.append(
                {
                    "profile": "/".join([org, speed, opts.get("prac", "")]).rstrip("/"),
                    "case": name,
                    "edge": edge,
                    "scope": tier,
                    "ready": bits,
                    "field": field,
                    "mutations": mutation,
                    **({"at_40ns": conservative} if tier == CONDITIONAL else {}),
                }
            )
    return {
        "reference": src,
        "excluded": excluded,
        "summary": summarize(rows),
        "rows": rows,
    }


if __name__ == "__main__":
    output(replay())
