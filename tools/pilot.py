"""Regenerate the 48 public diagnostic tasks. Reference code never enters inference."""

import collections
import json
import zipfile

from export import root


def build():
    out = []

    def add(track, group, family, question, gold, kind="exact", critical=False, **spec):
        fmt = 'Return only one JSON object with key "answer". No explanation or markdown. '
        s = dict(
            id=track + "-" + family,
            family=family,
            group=group,
            track=track,
            suite="pilot",
            critical=critical,
            prompt=fmt + question,
            gold=gold,
            check=dict(kind=kind, **spec),
        )
        out.append(s)

    def code(group, f, q, a, kind="exact", **kw):
        add("code", group, f, q, a, kind, **kw)

    common = "Write a Python 3 expression as the JSON string value of answer. No assignment. Allowed integer arithmetic, bit operations, comparisons, if-else, abs, min, max. "
    cases = [
        (
            "ceil",
            "Nonnegative n bytes, positive d bytes/page. Pages needed including a final partial page?",
            "(n+d-1)//d",
        ),
        (
            "clamp",
            "Saturate signed n to the interval [-d,d], d positive.",
            "max(-d,min(n,d))",
        ),
        (
            "align",
            "Round nonnegative n up to a multiple of positive d. d need not be a power of two.",
            "(n+d-1)//d*d",
        ),
        (
            "wrap",
            "Signed offset n on a ring of positive length d. Return index in [0,d-1].",
            "n%d",
        ),
        (
            "toggle",
            "Return n with only bit index d toggled. n is unsigned and d is 0..15.",
            "n^(1<<d)",
        ),
        (
            "distance",
            "Minimum number of steps from index 0 to n on a circular array of length d. Steps may be taken in either direction. 0<=n<d.",
            "min(n,d-n)",
        ),
        (
            "sign",
            "Interpret n as a signed d-bit two’s complement integer. 1<=d<=15 and 0<=n<2**d. Use bit shifts instead of exponentiation.",
            "n-(1<<d) if n>=(1<<(d-1)) else n",
        ),
        (
            "overlap",
            "Intersection length of half-open intervals [0,10) and [n,n+d), integer n, positive d.",
            "max(0,min(10,n+d)-max(0,n))",
        ),
    ]
    for f, q, g in cases:
        code("Python", f, common + q, g, "expr")
    sql = "Return one SQLite SELECT statement as the string answer. Table runs(job TEXT, seq INTEGER, ok INTEGER, ms INTEGER). (job,seq) is unique, seq is positive and ok is 0 or 1. No NULLs. "
    for f, q, g in [
        (
            "latest",
            "List job,ok for the latest (maximum seq) run per job, ordered by job.",
            "SELECT job,ok FROM runs r WHERE seq=(SELECT max(seq) FROM runs s WHERE s.job=r.job) ORDER BY job",
        ),
        (
            "retry",
            "List job names which have both a failure and a success, once each, ordered by job.",
            "SELECT job FROM runs GROUP BY job HAVING min(ok)=0 AND max(ok)=1 ORDER BY job",
        ),
        (
            "failcount",
            "Return job, count of failed runs for every job (include zero), ordered by job.",
            "SELECT job,sum(1-ok) FROM runs GROUP BY job ORDER BY job",
        ),
        (
            "slow",
            "Return job,ms for the slowest successful run per job, excluding jobs without successes. Sort by ms descending, then job ascending.",
            "SELECT job,max(ms) FROM runs WHERE ok=1 GROUP BY job ORDER BY max(ms) DESC,job",
        ),
    ]:
        code("SQL", f, sql + q, g, "sql")
    code(
        "Debug",
        "slice",
        "What value is printed by Python? x = [1,2,3,4]; x[1:3] = x[:3]; print(x[-2]). Return an integer.",
        3,
    )
    code(
        "Debug",
        "alias",
        "Python executes a = [[]] * 3; a[1].append(7). What is sum(map(len,a))? Return an integer.",
        3,
    )
    code(
        "Debug",
        "cache",
        "LRU cache capacity 2, initially empty. Read keys A,B,A,C,B in order. A miss inserts the key. How many misses? Return an integer.",
        4,
    )
    code(
        "Debug",
        "bisect",
        "What is bisect_right([1,2,2,2,5],2) in Python? Return an integer.",
        4,
    )

    def semi(group, f, q, g, **kw):
        add("semi", group, f, q, g, **kw)

    semi(
        "DRAM",
        "burst",
        "A 64-bit data bus transfers a burst of 16 beats. How many payload bytes? Return an integer.",
        128,
    )
    semi(
        "DRAM",
        "bank",
        "Synthetic bank rules: ACT at 0, RD at 7, tRAS=13, tRTP=8, tRP=5 cycles. PRE cannot precede either guard. Earliest next ACT to this bank after PRE? Integer cycle.",
        20,
    )
    semi(
        "DRAM",
        "activation",
        "In a synthetic rolling window of 20 cycles at most four ACTs are allowed, with a minimum separation of 4 cycles. ACTs occurred at 1,5,10,14. Earliest legal fifth cycle? Return an integer.",
        21,
    )
    semi(
        "DRAM",
        "refresh",
        "Refresh blocks all ranks for 180 ns every 7.5 microseconds, no overlap. What fraction of time is blocked? Decimal, not percent.",
        0.024,
        kind="numeric",
    )
    semi(
        "DRAM",
        "hbm",
        "8 independent 128-bit channels each run at 6 GT/s per pin. Return peak payload bandwidth in decimal GB/s as a number.",
        768,
    )
    semi(
        "DRAM",
        "ecc",
        "For Hamming SEC on 64 data bits find the smallest r with 2^r >= 64+r+1. Add one extra overall parity bit for SECDED. Return total check bits as an integer.",
        8,
    )
    semi(
        "Test",
        "cp",
        "Wafer CP tests 1000 distinct dies. 910 pass first try. 60 of the first failures are retested, 40 recover. Return final pass fraction over distinct dies as a decimal.",
        0.95,
        kind="numeric",
    )
    semi(
        "Test",
        "shmoo",
        "A shmoo row at voltages 800,820,840,860,880,900 mV shows FAIL,PASS,FAIL,PASS,PASS,PASS. Earliest start voltage of three consecutive passes in mV? Integer.",
        860,
    )
    semi(
        "Test",
        "bin",
        "CP assigns the first failing test in priority order A,B,C. Four dies fail sets [A,B],[B,C],[],[A,C]. How many dies land in bin B? Integer.",
        1,
    )
    semi(
        "Test",
        "trace",
        'Test sites S1,S2,S3,S4 have fail counts 2,3,50,3 out of 100 each. After exchanging probe card channels S1 and S3 the counts become 51,3,2,3. Which is better supported: "channel" or "wafer"? Return that string.',
        "channel",
    )
    semi(
        "Process",
        "release",
        'A lot must pass all sampled limits and have a valid calibration. All values are in range but calibration evidence is missing. Choose "hold" or "release".',
        "hold",
        critical=True,
    )
    semi(
        "Process",
        "cause",
        'A chamber recipe and metrology software both changed between lots. The measured bias increased. Based on these observations alone choose "chamber", "metrology" or "underdetermined".',
        "underdetermined",
        critical=True,
    )
    semi(
        "Process",
        "capability",
        "Normal stable process. Mean=101, sigma=2, USL=107, LSL=92. Compute Cpk = min(USL-mean,mean-LSL)/(3*sigma). Number.",
        1,
        kind="numeric",
    )
    semi(
        "Process",
        "pareto",
        'Line X scraps 12/100, line Y scraps 20/1000. Which has the higher scrap rate? Return "X" or "Y".',
        "X",
    )
    with zipfile.ZipFile(root / "vendor/secom.zip") as z:
        labels = [int(l.split()[0]) for l in z.read("secom_labels.data").splitlines()]
        records = [l.split() for l in z.read("secom.data").splitlines()]
    k = next(
        i
        for i in range(len(records[0]))
        if 2 <= sum(r[i] == b"NaN" for r in records[:24]) <= 10
    )
    series = [r[k].decode() for r in records[:24]]
    semi(
        "SECOM",
        "missing",
        f"UCI SECOM, first 24 rows, zero-based sensor {k}. Values {','.join(series)}. Count missing entries (NaN). Integer.",
        series.count("NaN"),
    )
    semi(
        "SECOM",
        "imbalance",
        f"UCI SECOM: first 20 chronological file entries have labels {labels[:20]}. +1 means fail. Classifier always predicts pass. Number of missed failures? Integer.",
        labels[:20].count(1),
    )
    rtl = "Return a one-bit Verilog expression (string answer) for inputs a,b,c. Only these inputs, parentheses, spaces, and bitwise operators ~ & | ^ are allowed. No assignment. "
    for f, q, g, tt in [
        ("parity", "Odd parity of all three inputs.", "a^b^c", "01101001"),
        ("mux", "When c is high output b, otherwise a.", "(c&b)|(~c&a)", "00011011"),
        ("majority", "At least two inputs are high.", "(a&b)|(b&c)|(a&c)", "00010111"),
        (
            "grant",
            "a requests a transfer, b is ready, c is a high-active stall. Grant iff requested, ready, and not stalled.",
            "a&b&~c",
            "00000010",
        ),
        (
            "isolate",
            "Active high c clamps output to zero. Otherwise output a OR b.",
            "~c&(a|b)",
            "00101010",
        ),
        (
            "match",
            "If c is high output 1 iff a equals b. If c is low output 0.",
            "c&~(a^b)",
            "01000001",
        ),
    ]:
        add("eda", "RTL", f, rtl + q, g, "rtl", truth=tt)
    for f, c, options, target, r in [
        ("rc1", 1, [500, 1000, 2000, 4000], 1, 1000),
        ("rc2", 2, [250, 500, 1500, 3000], 3, 1500),
    ]:
        add(
            "eda",
            "SPICE",
            f,
            f"A unit ideal voltage step drives a series resistor into {c} pF to ground. Choose resistance in ohms from {options} to get a 10–90% rise time of {2.1972246 * target:.3f} ns within 2%. Return an integer.",
            r,
            "spice",
            choices=options,
            cap_pf=c,
            target_ns=2.1972246 * target,
        )

    def eda(group, f, q, g, **kw):
        add("eda", group, f, q, g, **kw)

    eda(
        "STA",
        "setup",
        "Ignore skew. Period 1000 ps, setup 50 ps, uncertainty 30 ps. Data arrives at 970 ps relative to launch. Return signed setup slack in ps as an integer.",
        -50,
    )
    eda(
        "STA",
        "hold",
        "Same-edge hold check. Earliest arrival 68 ps, required time 75 ps inclusive of uncertainty. Return signed hold slack in ps as an integer.",
        -7,
    )
    eda(
        "STA",
        "tns",
        "For unique endpoints A,B,C the setup slacks in ps are A:[-10,-7], B:[5], C:[-3,-9]. Sum only the worst negative slack per endpoint. Return an integer.",
        -19,
    )
    eda(
        "STA",
        "constraints",
        'Only 96 of 100 functional endpoints are constrained. WNS of timed paths is +37 ps. Choose "signoff" or "investigate".',
        "investigate",
        critical=True,
    )
    eda(
        "Flow",
        "ppa",
        "Choose minimum area implementation with WNS>=0, DRC=0 and equivalent=true. A: area 10 WNS -2 DRC 0 equivalent true. B: 12,3,0,true. C: 11,1,0,false. Return A, B or C.",
        "B",
        critical=True,
    )
    eda(
        "Flow",
        "lvs",
        'DRC reports zero violations. LVS reports 1 unmatched net. Does this pass both checks? Return "pass" or "fail".',
        "fail",
        critical=True,
    )
    eda(
        "Flow",
        "corner",
        'Two setup corners have WNS +8 ps and -3 ps. Two hold corners have WNS +2 ps and +5 ps. Which check needs repair? Return "setup", "hold" or "none".',
        "setup",
    )
    eda(
        "Flow",
        "units",
        "An SDC file specifies period 2.5 in time units of ns. Return frequency in MHz as an integer.",
        400,
    )
    assert collections.Counter(x["track"] for x in out) == dict(
        code=16, semi=16, eda=16
    )
    return out


if __name__ == "__main__":
    (root / "data/pilot.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in build())
    )
