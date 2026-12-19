"""DDR5 density, mode and temperature controls from one pinned public device sheet."""

import logging, re
from fractions import Fraction
from v11.core import V, require, output, digest
from v11.refresh import cycles, TABLE
from itertools import product


def extract():
    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    src = V / "hynix.pdf"
    require(
        digest(src)
        == "e0d4974c15bfdc4f3b6be3e7fdbe6f1309576d2d954e205e7e550030dca14bcb"
    )
    pdf = PdfReader(src)
    schedule, table, management = [
        pdf.pages[k - 1].extract_text() for k in (189, 190, 315)
    ]
    require("Table 65" in schedule and "tREFSBRD" in schedule and "tRFCsb" in schedule)
    require(
        "tRFM1,min tRFC1,min" in management and "tRFMsb,min tRFCsb,min" in management
    )
    a = {
        sym: int(value)
        for sym, value in re.findall(r"tRFC(1|2|sb)\(min\)\s+(\d+) ns", table)
    }
    periods = re.findall(r"([\d.]+)(/n)? us 1,2", table)
    require(len(periods) == 6 and "16G: n=4" in table and set(a) == {"1", "2", "sb"})
    p = [int(Fraction(v) * 1000000 / (4 if n else 1)) for v, n in periods]
    require((a["1"], a["sb"]) == TABLE["DDR5"][16][:2])
    return a, p


def check(rate, mode, temperature, gaps_ps):
    require(rate in (4800, 5600) and mode in ("1", "2", "sb"))
    require(type(temperature) == int and 0 <= temperature <= 95 and len(gaps_ps) == 8)
    require(all(type(z) == int and z > 0 for z in gaps_ps))
    div = (1 if mode == "1" else 2 if mode == "2" else 8) * (
        2 if temperature > 85 else 1
    )
    # Synthetic periodic stream, no credit carried between periods. Not a scheduler legality proof.
    minimum = cycles("DDR5", rate, {"1": 295, "2": 160, "sb": 130}[mode])
    return dict(min_ck=minimum, average_ok=sum(gaps_ps) * div <= 3900000 * len(gaps_ps))


def replay():
    minima, p = extract()
    rows = []
    for rate, temp, mode in product([4800, 5600], [0, 85, 86, 95], ["1", "2", "sb"]):
        limit = p[2 * ["1", "2", "sb"].index(mode) + int(temp > 85)]
        ck = 2000000 // rate
        minimum = (997 * minima[mode]) // ck + 1
        for offset in [-1, 0, 1]:
            # Exercise a compensated long-short pair. Test at and either side of the average budget.
            gaps = [limit + ck, limit - ck] + [limit] * 5 + [limit + offset * ck]
            result = check(rate, mode, temp, gaps)
            require(result == dict(min_ck=minimum, average_ok=offset <= 0))
            rows.append(
                dict(
                    rate=rate,
                    temp=temp,
                    mode=mode,
                    budget_ps=limit,
                    last_offset_ck=offset,
                    all_intervals_within_average=max(gaps) <= limit,
                    **result,
                )
            )
    return dict(
        density_gb=16,
        banks_per_group=4,
        pages=[189, 190, 315],
        rfc_min_ns=minima,
        rows=rows,
        accepted=sum(r["average_ok"] for r in rows),
        naive_false_reject=sum(
            r["average_ok"] and not r["all_intervals_within_average"] for r in rows
        ),
    )


if __name__ == "__main__":
    output(replay())
