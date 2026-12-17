"""Vendor-timed DDR5 diagnostic. Neither a standards transcription nor product signoff."""

import hashlib, json, os, sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

D = Path("data/v6")
R = Path("results/v6")
PROFILES = [(speed, width) for speed in (4800, 5600) for width in (8, 16)]


def digest(x):
    return hashlib.sha256(
        json.dumps(
            x,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    ).hexdigest()


def cases():
    rows = []
    for speed, width in PROFILES:
        ck = 2000000 // speed

        def minimum(ps, cycles=0):
            return max(cycles, (ps * 997) // (1000 * ck) + 1)

        rc = minimum(16000)
        ras = minimum(32000)
        long = minimum(5000, 8)
        faw = minimum(
            {(4800, 8): 13333, (4800, 16): 16666, (5600, 8): 11428, (5600, 16): 14285}[
                speed, width
            ],
            32 if width == 8 else 40,
        )
        spec = "248" if speed == 4800 else "250"
        timing = "295" if speed == 4800 else "297"
        act = [0, "ACT", 0, 0]
        started = [act, [16, "ACT", 0, 1], [100, "RD", 0, 0]]

        def add(rule, src, events, cmd, g, b, nominal, explanation, masked=False):
            before = events[0][1] if rule == "tFAW" else events[-1][1]
            duration = lambda op: 2 if op in ("ACT", "WR", "RD") else 1
            anchor = 0 if rule == "tFAW" else events[-1][0]
            gap = nominal + duration(before) - duration(cmd)
            t = anchor + gap
            rows.append(
                dict(
                    id=f"{speed}B-x{width}-{rule}",
                    speed=speed,
                    width=width,
                    ck_ps=ck,
                    rule=rule,
                    source_table=src,
                    nominal_ck=nominal,
                    first_beat_gap=gap,
                    derivation=explanation,
                    prefix=events,
                    query=[cmd, g, b],
                    ticks=[t - 1, t, t + 1],
                    expected=[False, True, True],
                    masked=masked,
                )
            )

        for cmd in ["RD", "WR"]:
            add("tRCD_" + cmd, spec, [act], cmd, 0, 0, rc, "16 ns")
        for cmd in ["PREpb", "PREab"]:
            add("tRAS_" + cmd, spec, [act], cmd, 0, 0, ras, "32 ns")
        add("tRP", spec, [act, [100, "PREpb", 0, 0]], "ACT", 0, 0, rc, "16 ns")
        add("tRRD_L", timing, [act], "ACT", 0, 1, long, "max(8 CK, 5 ns)")
        add("tRRD_S", timing, [act], "ACT", 1, 0, 8, "8 CK")
        add("tCCD_L", timing, started, "RD", 0, 1, long, "max(8 CK, 5 ns)")
        add(
            "tCCD_S",
            timing,
            [act, [16, "ACT", 1, 0], [100, "RD", 0, 0]],
            "RD",
            1,
            0,
            8,
            "8 CK",
        )
        add(
            "tRTP",
            timing,
            [act, [100, "RD", 0, 0]],
            "PREpb",
            0,
            0,
            minimum(7500, 12),
            "max(12 CK, 7.5 ns)",
        )
        add(
            "tFAW",
            timing,
            [[8 * i, "ACT", i, 0] for i in range(4)],
            "ACT",
            0,
            1,
            faw,
            "1 KiB page" if width == 8 else "2 KiB page",
            width == 8,
        )
        for cmd in ["ACT", "REFab"]:
            add(
                "tRFC1_" + cmd,
                "67",
                [[0, "REFab", 0, 0]],
                cmd,
                0,
                0,
                minimum(295000),
                "295 ns",
            )
    return rows


WORKER = """
import sys,json
sys.path[:0]=["/work/python","/work","/extra"]
import ramulator
from tests.device_timings.harness import DeviceUnderTest
def run(x):
 d=DeviceUnderTest(ramulator.dram.DDR5(org_preset='DDR5_16Gb_x'+str(x['width']),timing_preset='DDR5_'+str(x['speed'])+'B',rank=1))
 def addr(cmd,g,b):
  if cmd in ('REFab','PREab'):return d.addr_vec(BankGroup=-1,Bank=-1,Row=-1,Column=-1)
  return d.addr_vec(BankGroup=g,Bank=b)
 for t,op,g,b in x['prefix']:d.issue(op,addr(op,g,b),t)
 op,g,b=x['query']
 return [d.probe(op,addr(op,g,b),t).ready for t in x['ticks']]
print(json.dumps([run(row) for row in json.load(sys.stdin)]))
"""


def native(rows):
    import box

    base = Path("vault/v5").resolve()
    root = Path(sys.base_prefix).resolve()
    mounts = [(base / "rpy", "/extra")]
    if root != Path("/usr"):
        mounts.append((root, str(root)))
    query = [
        {k: r[k] for k in ("width", "speed", "prefix", "query", "ticks")} for r in rows
    ]
    with patch.dict(os.environ, BENCH_DEPS=str(base / "rpy"), BENCH_EDA="/usr"):
        p = box.run(
            [
                "/usr/bin/env",
                "LD_LIBRARY_PATH=/work",
                str(Path(sys.executable).resolve()),
                "-c",
                WORKER,
            ],
            base / "ram",
            json.dumps(query),
            mounts=mounts,
            timeout=60,
            leaf=False,
        )
    if p.returncode:
        raise RuntimeError(p.stderr[-640:])
    return json.loads(p.stdout)


def simulate(rows, mask=0, source=None):
    import box

    ops = ["ACT", "RD", "WR", "PREpb", "PREab", "REFab"]
    tb = [
        "module tb; reg [31:0] rate,width,mask,count,now_ck,op,grp,bank,t[0:3],cmd[0:3],g[0:3],b[0:3]; wire ready; history dut(.*); initial begin"
    ]
    for r in rows:
        a, g, b = r["query"]
        tb.append(
            f"rate={r['speed']};width={r['width']};mask={mask};count={len(r['prefix'])};op={ops.index(a)};grp={g};bank={b};"
        )
        for j, (t, c, y, z) in enumerate(r["prefix"]):
            tb.append(f"t[{j}]={t};cmd[{j}]={ops.index(c)};g[{j}]={y};b[{j}]={z};")
        for t in r["ticks"]:
            tb.append(f'now_ck={t}; #1; $display("%b",ready);')
    tb.append("end endmodule")
    with TemporaryDirectory() as tmp:
        p = Path(tmp)
        (p / "dut.sv").write_bytes(
            (source or Path(__file__).with_name("history.sv")).read_bytes()
        )
        (p / "tb.sv").write_text("\n".join(tb))
        result = box.run(
            [
                "bash",
                "-ec",
                "iverilog -g2012 -s tb -o /tmp/a dut.sv tb.sv && exec vvp /tmp/a",
            ],
            p,
            timeout=20,
            leaf=False,
        )
        bits = result.stdout.splitlines()
        if result.returncode or len(bits) != 3 * len(rows) or set(bits) - {"0", "1"}:
            raise ValueError(result.stderr[-350:])
        return [[x == "1" for x in bits[i : i + 3]] for i in range(0, len(bits), 3)]


def run():
    rows = cases()
    ref = native(rows)
    sv = simulate(rows)
    for i in range(13):
        subset = rows[i::13]
        muts = simulate(subset, 1 << i)
        late = simulate(subset, 1 << (i + 13))
        for j, (r, m) in enumerate(zip(subset, muts)):
            k = 13 * j + i
            r.update(
                ramulator=ref[k],
                icarus=sv[k],
                minus_one=m,
                plus_one=late[j],
                killed=m != r["expected"] and late[j] != r["expected"],
                witness_sha256=digest(
                    [r["prefix"], r["query"], r["ticks"], ref[k], sv[k], m, late[j]]
                ),
            )
    mask = 8191
    feedback = []
    while True:
        result = simulate(rows, mask)
        err = [x for x, y in zip(rows, result) if x["expected"] != y]
        feedback.append(
            dict(mask=mask, failed=len(err), first=err[0]["id"] if err else None)
        )
        if not err:
            break
        bit = rows.index(err[0]) % 13
        if not mask & (1 << bit):
            raise ValueError("not correctable")
        mask ^= 1 << bit
    return dict(
        scope="16Gb 1 rank BL16 1N normal REFab; local timing only",
        vendor_sha256="e0d4974c15bfdc4f3b6be3e7fdbe6f1309576d2d954e205e7e550030dca14bcb",
        ramulator_revision=json.loads(Path("results/v5/ramulator.json").read_text())[
            "upstream"
        ],
        standard_coverage=None,
        feedback=feedback,
        rows=rows,
    )


if __name__ == "__main__":
    result = run()
    print(
        sum(r["killed"] for r in result["rows"]),
        len(result["feedback"]),
        [
            r["id"]
            for r in result["rows"]
            if not r["expected"] == r["ramulator"] == r["icarus"]
        ],
    )
    (R / "ddr.json").write_text(json.dumps(result, indent=2) + "\n")
