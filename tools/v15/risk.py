"""Frozen metrics. Do not interpret a zero on a public label as a good physical die."""

import functools
import operator
from statistics import mean

from v11.core import require
from v12.events import HEADER
from v14 import risk

TEXT = {
    "rtl": """Estimate the chance of an observed RTL regression failing its contract on unseen stimulus. x.train gives 24 [pins,0-or-1] examples on this same IP, x.query is the pins to predict. All start empty, clock ticks start at 0. x.kind 'bank': pins [a,c,d,f,w]. One acknowledged request at tick 0 (w=1 write else read). ACT can be accepted from a, column command from c, PRE from f. A refresh pulse at d if d<128, after ACT. Nominal RCD=4, RAS=10, RP=4. Failure if no matching column command accepted before tick 128. A pending refresh might preempt a blocked command. 'fifo': pins [ce,ue,pop,0,0] are 20-bit event masks, LSB=tick 0. Correctable and uncorrectable error arrivals enqueue distinct log records, never simultaneous. 8 entries. Contract pops first when requested and nonempty then admits new arrivals. Inputs fit under this contract. Hardware may drop a log entry under concurrent inputs. After 20 ticks drain all. Failure if any record lost. 'window': pins [a,c,d,f,0]. 1024 ticks; activity at t<1023 iff ((t*f+d)%1023)<a, f coprime to 1023. Last activity is c (0/1). Failure if observed throttle at window end differs from ideal threshold of >=768 active ticks. Beware sampling boundaries. Return [probabilityOfFailure].""",
    "ticket": """Estimate probability of a recorded DDR4 DIMM alarm ticket in the next 60 days from the last 31 days of field error telemetry, for a module with past errors and no earlier alarm. x.query is [eventCount,distinctUtcDays,distinctRankBankGroupsAndBanks,distinctPhysicalRows,distinctCells,eventsAtMostRepeatedCell,eventCountLast7Days,eventCountLast24Hours,wholeHoursSinceLastEvent]. 'Cell' means rank+bankgroup+bank+row+column. x.prior is [positives,total] on the most populous part number at an earlier decision time. x.train is [featureArray,0-or-1] examples from that part. ALL positives retained, negatives subsampled at 10 percent. Test is 60 days later on DIFFERENT part numbers with NO label sampling. Failures are rare. Full observation of negatives cannot be assumed. Target ONLY a recorded ticket, not physical failure. Return [probabilityOfTicket].""",
    "maps": """Estimate probability a specific defect pattern occurs on an anonymized pooled wafer map. Each map is a flat row-major 13x13 array, entries count failing pixels within each 4x4 bin (0..16); outside the wafer is zero. x.train has [map,mask] for five clean maps and five of each pure single defect. Ground truth bit masks: 0 clean, 1 center, 2 donut, 4 local edge, 8 edge ring, 16 local, 32 near-full, 64 scratch, 128 random. x.query is a DIFFERENT map with two to four simultaneous patterns. x.target is one bit, 1, 4 or 64. Mixed patterns can obscure each other and composition is not uniform. Target is 1 iff that bit is present in the source labels. Return [probabilityOfPresence].""",
}
TASKS = tuple(TEXT)


def prompt(k):
    return (
        HEADER
        + TEXT[k]
        + " Output an array containing one finite number in [0,1]. Primary score is Brier loss averaged equally over groups within task (IP, part number or pool for rare parts, requested bit). Lower is better. Secondary: release at p<=1/9 (+1 if correct, -8 if target present, 0 for holding); risk among the lowest scoring 25%, 50% and 75% within each group. No case IDs or external data."
    )


def quota(pairs, fraction):
    # Conditional on this fixed sample. Break ties in expectation, not by dataset order.
    n = len(pairs)
    q = n * fraction // 100
    require(0 < q < n)
    cut = sorted(p for p, y in pairs)[q - 1]
    first = [y for p, y in pairs if p < cut]
    ties = [y for p, y in pairs if p == cut]
    bad = sum(first) + (q - len(first)) * mean(ties)
    floor = max(0, sum(y for p, y in pairs) - (n - q))
    return {
        "released": q,
        "risk": risk.rate(bad, q),
        "minimum_possible_risk": risk.rate(floor, q),
        "avoidable_risk": risk.rate(bad - floor, q),
    }


def metrics(k, rows, pred):
    groups = risk.outcomes(k, rows, pred)
    r = risk.metrics(k, rows, pred)
    for g, pairs in groups.items():
        t = r["by_group"][g]
        t["quota"] = {str(v): quota(pairs, v) for v in (25, 50, 75)}
        t["ties"] = len(pairs) - len({p for p, y in pairs})
        t["diagnostic_only_if_perfect"] = t["brier"] == 0
    flat = functools.reduce(operator.iadd, groups.values(), [])
    r["costs"] = {}
    for cost in (4, 8, 32, 100):
        sent = [y for p, y in flat if p <= 1 / (cost + 1)]
        r["costs"][str(cost)] = {
            "released": len(sent),
            "escaped": sum(sent),
            "utility": risk.rate(len(sent) - (cost + 1) * sum(sent), len(flat)),
        }
    r["foregone_risk"] = {
        str(v): round(
            mean(g["quota"][str(v)]["avoidable_risk"] for g in r["by_group"].values()),
            8,
        )
        for v in (25, 50, 75)
    }
    return r


def base(k, x):
    if k == "ticket":
        return [x["prior"][0] / x["prior"][1]]
    if k == "rtl":
        return [mean(t[1] for t in x["train"])]
    label = min(
        x["train"],
        key=lambda item: sum((a - b) ** 2 for a, b in zip(item[0], x["query"])),
    )[1]
    return [int(bool(label & x["target"]))]


def paired(result):
    # Reuse exact three-block sign test, preserving the registered task order.
    require(len(TASKS) == len(risk.TASKS))
    return risk.paired(
        {
            m: {u: s[k].get("metrics") for k, u in zip(TASKS, risk.TASKS, strict=True)}
            for m, s in result.items()
        }
    )
