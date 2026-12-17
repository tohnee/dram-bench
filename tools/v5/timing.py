"""DRAM command diagnostics for an invented, fixed, synchronous profile.

The two executable definitions below share the input grammar and numerical
parameters only. No JEDEC coverage, compliance or silicon claim follows.
"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict, deque
from pathlib import Path

PROFILE = "DB-SYN-2R4G2B-1"
PARAMS = {
    "tRCD": 10,
    "tRAS": 24,
    "tRP": 10,
    "tRC": 36,
    "tRRD_S": 4,
    "tRRD_L": 7,
    "tFAW": 19,
    "tCCD_S": 4,
    "tCCD_L": 6,
    "tWTR_S": 3,
    "tWTR_L": 6,
    "tRTW": 2,
    "tRTRS": 2,
    "tWR": 12,
    "tRTP": 6,
    "tRFC": 44,
    "RL": 11,
    "WL": 8,
    "BURST": 4,
}
TIMERS = tuple(list(PARAMS)[:16])
STATES = ("CA_BUSY", "ALREADY_OPEN", "NEED_OPEN", "ROW_MISS", "NEED_CLOSED")
RULES = TIMERS + STATES
READ_WRITE = ("RD", "WR")
OPS = ("ACT", "PRE", "PREA", "REFab", *READ_WRITE)
BANKS = tuple((r, g, b) for r in range(2) for g in range(4) for b in range(2))

SPEC = (
    """Public DRAM diagnostic, synthetic profile, no external standard. All times in integer clock cycles.
Events [cycle,command,rank,group,bank,row]. Ranks 0..1, groups 0..3 per rank, banks 0..1 per group. -1 = unused. RD/WR carry the intended open row. Process in given order. Check ALL rules using accepted commands only, even if another rule blocks this line. Reject any line with violations; it changes nothing and occupies no bus. Duplicate rule names on one line count once. Equality at any minimum is legal.
All banks initially closed. CA_BUSY if a command was accepted this cycle anywhere. ACT opens a closed bank or raises ALREADY_OPEN. RD/WR and PRE require an open bank (NEED_OPEN); RD/WR to a different row of an open bank raise ROW_MISS. PRE closes one bank. PREA closes all currently open banks in the rank, legal even if none open; closed banks receive no new PRE timer. REFab needs every bank in rank closed (NEED_CLOSED).
Check against every accepted command, not just the last one. ACT to RD/WR same bank tRCD; ACT to precharge of its open bank tRAS; ACT to ACT same bank tRC. Precharge of an open bank (PRE or PREA) to ACT there or REFab of its rank tRP. RD to precharge there tRTP. WR to precharge there WL+BURST+tWR (label tWR). REFab to ANY command same rank tRFC. Fifth ACT in a rank must be at least tFAW after the first in each rolling set of five.
Within rank, S means different bank groups, L same group. ACT to ACT different banks tRRD_S or tRRD_L. RD to RD or WR to WR tCCD_S or tCCD_L (including same bank). WR to RD WL+BURST+tWTR_S or WL+BURST+tWTR_L; report only the applicable tWTR label. RD to WR RL+BURST+tRTW-WL (label tRTW). Across ranks only, each RD/WR data start must be at least BURST+tRTRS after every earlier accepted RD/WR data start (label tRTRS). Data start is command cycle plus RL for RD or WL for WR. No other rules.
Return exactly {"violations":[[one_based_line,["rule",...]],...]} for rejected lines only. Use the exact rule names. Omit valid lines, no duplicates; ordering immaterial. A legal trace requires an empty list.
Parameters: """
    + json.dumps(PARAMS, separators=(",", ":"))
    + "\nEvents: "
)


def validate(events):
    previous = -1
    for row in events:
        if not isinstance(row, (list, tuple)) or len(row) != 6:
            raise ValueError("six fields per command")
        t, op, rank, group, bank, page = row
        if (
            type(op) != str
            or op not in OPS
            or any(type(x) != int for x in (t, rank, group, bank, page))
            or t < 0
            or t < previous
            or rank not in range(2)
        ):
            raise ValueError("invalid command, ordering or rank")
        previous = t
        if op in ("PREA", "REFab"):
            if (group, bank, page) != (-1, -1, -1):
                raise ValueError("rank command address")
        elif (rank, group, bank) not in BANKS or (
            page != -1 if op == "PRE" else page not in range(65536)
        ):
            raise ValueError("invalid bank/row")


def diagnose(events, disabled=None):
    """Incremental deadline scoreboard. A disabled label is a single-rule mutant."""
    validate(events)
    if disabled is not None and disabled not in RULES:
        raise ValueError("unknown mutation")
    p = PARAMS
    page = {}
    deadlines = defaultdict(dict)
    window = [deque(maxlen=4) for _ in range(2)]
    busy = None
    errors = []

    def delay(key, op, name, deadline):
        limits = deadlines[key, op]
        limits[name] = max(deadline, limits.get(name, -1))

    def blockers(key, op, cycle):
        return {k for k, v in deadlines[key, op].items() if cycle < v}

    for i, (t, op, r, g, b, a) in enumerate(events, 1):
        key = (r, g, b)
        opened = [k for k in page if k[0] == r]
        bad = blockers(key, op, t) | blockers(r, "*", t)
        if busy == t:
            bad.add("CA_BUSY")
        if op == "ACT":
            if key in page:
                bad.add("ALREADY_OPEN")
            if len(window[r]) == 4 and t < window[r][0] + p["tFAW"]:
                bad.add("tFAW")
        if op in ("RD", "WR", "PRE"):
            if key not in page:
                bad.add("NEED_OPEN")
            elif op != "PRE" and page[key] != a:
                bad.add("ROW_MISS")
        if op == "PREA":
            for k in opened:
                bad.update(blockers(k, "PRE", t))
        if op == "REFab":
            if opened:
                bad.add("NEED_CLOSED")
            bad.update(blockers(r, "REFab", t))
        bad.discard(disabled)
        if bad:
            errors.append([i, sorted(bad)])
            continue
        busy = t
        if op == "ACT":
            window[r].append(t)
            page[key] = a
            delay(key, "PRE", "tRAS", t + p["tRAS"])
            delay(key, "ACT", "tRC", t + p["tRC"])
            for direction in READ_WRITE:
                delay(key, direction, "tRCD", t + p["tRCD"])
            for target in BANKS:
                if target[0] == r and target != key:
                    name = "tRRD_L" if target[1] == g else "tRRD_S"
                    delay(target, "ACT", name, t + p[name])
        elif op in ("PRE", "PREA"):
            for k in opened if op == "PREA" else [key]:
                if k in page:
                    page.pop(k)
                    delay(k, "ACT", "tRP", t + p["tRP"])
                    delay(r, "REFab", "tRP", t + p["tRP"])
        elif op == "REFab":
            delay(r, "*", "tRFC", t + p["tRFC"])
        else:
            if op == "WR":
                delay(key, "PRE", "tWR", t + p["WL"] + p["BURST"] + p["tWR"])
            else:
                delay(key, "PRE", "tRTP", t + p["tRTP"])
            for target in BANKS:
                if target[0] != r:
                    end = t + p["RL" if op == "RD" else "WL"] + p["BURST"] + p["tRTRS"]
                    delay(target, "RD", "tRTRS", end - p["RL"])
                    delay(target, "WR", "tRTRS", end - p["WL"])
                else:
                    suffix = "L" if target[1] == g else "S"
                    ccd = "tCCD_" + suffix
                    delay(target, op, ccd, t + p[ccd])
                    if op == "WR":
                        turn = "tWTR_" + suffix
                        delay(target, "RD", turn, t + p["WL"] + p["BURST"] + p[turn])
                    else:
                        delay(
                            target,
                            "WR",
                            "tRTW",
                            t + p["RL"] + p["BURST"] + p["tRTW"] - p["WL"],
                        )
    return {"violations": errors}


def scan(events):
    """Slow independent definition. Look back at committed history and bus intervals."""
    validate(events)
    history = []
    results = []
    p = PARAMS
    for i, (now, cmd, rank, group, bank, row) in enumerate(events, 1):
        here = (rank, group, bank)
        active = {}
        acts = []
        for old, operation, address, tag, closed in history:
            if address[0] == rank:
                if operation == "ACT":
                    active[address] = tag
                    acts.append(old)
                for k in closed:
                    del active[k]
        closing = set()
        if cmd == "PRE" and here in active:
            closing.add(here)
        if cmd == "PREA":
            closing = set(active)
        violations = set()
        if cmd in {"RD", "WR", "PRE"} and here not in active:
            violations.add("NEED_OPEN")
        if cmd in {"RD", "WR"} and here in active and row != active[here]:
            violations.add("ROW_MISS")
        if cmd == "ACT":
            if here in active:
                violations.add("ALREADY_OPEN")
            if sum(now - x < p["tFAW"] for x in acts) >= 4:
                violations.add("tFAW")
        if cmd == "REFab" and active:
            violations.add("NEED_CLOSED")
        for old, operation, address, tag, closed in history:
            gap = now - old
            if gap == 0:
                violations.add("CA_BUSY")
            same = address[0] == rank
            prefix = "_L" if address[1] == group else "_S"
            if same:
                if operation == "REFab" and gap < p["tRFC"]:
                    violations.add("tRFC")
                if operation == "ACT":
                    if cmd in {"RD", "WR"} and here == address and gap < p["tRCD"]:
                        violations.add("tRCD")
                    if cmd == "ACT":
                        name = "tRC" if here == address else "tRRD" + prefix
                        if gap < p[name]:
                            violations.add(name)
                    if address in closing and gap < p["tRAS"]:
                        violations.add("tRAS")
                if (
                    (cmd == "ACT" and here in closed) or (cmd == "REFab" and closed)
                ) and gap < p["tRP"]:
                    violations.add("tRP")
                if address in closing:
                    if operation == "RD" and gap < p["tRTP"]:
                        violations.add("tRTP")
                    if (
                        operation == "WR"
                        and now - (old + p["WL"] + p["BURST"]) < p["tWR"]
                    ):
                        violations.add("tWR")
            if operation in {"RD", "WR"} and cmd in {"RD", "WR"}:
                prev_start = old + (p["RL"] if operation == "RD" else p["WL"])
                next_start = now + (p["RL"] if cmd == "RD" else p["WL"])
                distance = next_start - prev_start - p["BURST"]
                if not same:
                    if distance < p["tRTRS"]:
                        violations.add("tRTRS")
                elif operation == cmd:
                    if gap < p["tCCD" + prefix]:
                        violations.add("tCCD" + prefix)
                elif cmd == "WR" and distance < p["tRTW"]:
                    violations.add("tRTW")
                elif cmd == "RD" and now - prev_start - p["BURST"] < p["tWTR" + prefix]:
                    violations.add("tWTR" + prefix)
        if violations:
            results.append([i, sorted(violations)])
        else:
            history.append((now, cmd, here, row, closing))
    return {"violations": results}


# Independent witnesses. Absolute dates are literal hand calculations, never
# obtained from a timing-engine query or from PARAMS. Address indices 0..15.
def _event(t, op, index=0, row=7):
    r, g, b = BANKS[index]
    if op in ("PREA", "REFab"):
        g = b = row = -1
    elif op == "PRE":
        row = -1
    return [t, op, r, g, b, row]


def _traces():
    e = _event
    a = e(0, "ACT")
    p = e(31, "PRE")
    remote = e(1, "ACT", 8)
    group = e(4, "ACT", 2)
    local = e(7, "ACT", 1)
    rd = e(20, "RD")
    wr = e(20, "WR")
    ref = e(0, "REFab")
    # Per rule: prefix, first legal cycle, operation, address.
    edges = [
        ("tRCD", [a], 10, "RD", 0),
        ("tRCD", [a], 10, "WR", 0),
        ("tRAS", [a], 24, "PRE", 0),
        ("tRAS", [a, group], 28, "PREA", 0),
        ("tRP", [a, p], 41, "ACT", 0),
        ("tRP", [a, p], 41, "REFab", 0),
        ("tRP", [a, group, e(31, "PREA")], 41, "REFab", 0),
        ("tRP", [a, group, e(31, "PREA")], 41, "ACT", 2),
        ("tRC", [a, e(24, "PRE")], 36, "ACT", 0),
        ("tRRD_L", [a], 7, "ACT", 1),
        ("tRRD_S", [a], 4, "ACT", 2),
        ("tFAW", [a, group, e(8, "ACT", 4), e(12, "ACT", 6)], 19, "ACT", 1),
        ("tCCD_S", [a, group, rd], 24, "RD", 2),
        ("tCCD_L", [a, local, rd], 26, "RD", 1),
        ("tCCD_S", [a, group, wr], 24, "WR", 2),
        ("tCCD_L", [a, wr], 26, "WR", 0),
        ("tWTR_S", [a, group, wr], 35, "RD", 2),
        ("tWTR_L", [a, local, wr], 38, "RD", 1),
        ("tRTW", [a, rd], 29, "WR", 0),
        ("tRTRS", [a, remote, rd], 29, "WR", 8),
        ("tRTRS", [a, remote, wr], 23, "RD", 8),
        ("tRTRS", [a, remote, rd], 26, "RD", 8),
        ("tRTRS", [a, remote, wr], 26, "WR", 8),
        ("tWR", [a, wr], 44, "PRE", 0),
        ("tWR", [a, group, wr], 44, "PREA", 0),
        ("tRTP", [a, rd], 26, "PRE", 0),
        ("tRTP", [a, group, e(24, "RD")], 30, "PREA", 0),
        ("tRFC", [ref], 44, "ACT", 0),
        ("tRFC", [ref], 44, "REFab", 0),
    ]
    for j, (name, base, at, op, idx) in enumerate(edges):
        for delta in (-1, 0, 1):
            events = base + [e(at + delta, op, idx)]
            gold = [[len(events), [name]]] if delta < 0 else []
            yield "boundary", f"edge{j}", events, gold, name, str(delta)
    for name, prefix, invalid, valid in [
        ("CA_BUSY", [a], e(0, "ACT", 8), remote),
        ("ROW_MISS", [a], e(15, "RD", 0, 9), e(15, "RD")),
        ("NEED_OPEN", [a], e(14, "WR", 1), e(14, "WR")),
        ("ALREADY_OPEN", [a], e(60, "ACT"), e(60, "ACT", 1)),
        ("NEED_CLOSED", [a], e(61, "REFab"), e(61, "REFab", 8)),
    ]:
        for bad, command in [(True, invalid), (False, valid)]:
            gold = [[len(prefix) + 1, [name]]] if bad else []
            yield (
                "state",
                "state" + name,
                prefix + [command],
                gold,
                name,
                "reject" if bad else "accept",
            )

    # Mixed traces include rejection recovery, missed non-adjacent constraints,
    # and legal controls. Each row explicitly labels every violation.
    mixed = [
        (
            [a, e(3, "RD", 0, 5), e(3, "ACT", 8), e(3, "PREA"), rd],
            [[2, ["ROW_MISS", "tRCD"]], [4, ["CA_BUSY", "tRAS"]]],
        ),
        (
            [
                a,
                group,
                e(15, "RD"),
                e(19, "RD", 2),
                e(20, "PREA"),
                e(28, "PREA"),
                e(38, "REFab"),
            ],
            [[5, ["tRAS", "tRTP"]]],
        ),
        (
            [
                ref,
                e(3, "ACT", 8),
                e(10, "RD", 8, 3),
                e(43, "ACT"),
                e(44, "ACT"),
                e(54, "RD"),
            ],
            [[3, ["ROW_MISS", "tRCD"]], [4, ["tRFC"]]],
        ),
        (
            [
                a,
                group,
                e(8, "ACT", 4),
                e(12, "ACT", 6),
                e(13, "ACT", 7),
                e(18, "ACT", 1),
                e(19, "ACT", 1),
                e(22, "ACT", 3),
                e(23, "ACT", 3),
            ],
            [[5, ["tFAW", "tRRD_L"]], [6, ["tFAW"]], [8, ["tFAW", "tRRD_S"]]],
        ),
        (
            [
                a,
                e(24, "PRE"),
                e(28, "ACT"),
                e(34, "ACT"),
                e(36, "ACT", 0, 4),
                e(46, "RD"),
            ],
            [[3, ["tRC", "tRP"]], [4, ["tRC"]], [6, ["ROW_MISS"]]],
        ),
        (
            [a, remote, group, wr, e(23, "RD", 8), e(24, "RD", 2), e(35, "RD", 2)],
            [[6, ["tRTRS", "tWTR_S"]]],
        ),
        (
            [
                a,
                group,
                e(8, "ACT", 4),
                e(12, "ACT", 6),
                e(16, "ACT", 8),
                e(19, "ACT", 1),
                e(43, "PREA"),
                e(53, "REFab"),
                e(54, "RD", 8),
                e(97, "ACT"),
            ],
            [],
        ),
        (
            [
                a,
                remote,
                e(24, "PREA"),
                e(25, "PREA"),
                e(34, "REFab"),
                e(35, "PRE", 8),
                e(45, "REFab", 8),
            ],
            [],
        ),
        (
            [
                a,
                e(13, "WR"),
                e(25, "PRE"),
                e(25, "PREA"),
                e(37, "PREA"),
                e(47, "REFab"),
            ],
            [[3, ["tWR"]], [4, ["tWR"]]],
        ),
        (
            [
                a,
                remote,
                group,
                e(14, "RD"),
                e(18, "RD", 2),
                e(27, "WR", 8),
                e(30, "RD"),
                e(39, "WR"),
                e(63, "PREA"),
                e(73, "REFab"),
            ],
            [],
        ),
        (
            [a, e(1, "ACT", 8), e(2, "ACT", 1), e(3, "ACT", 2), e(4, "ACT", 2)],
            [[3, ["tRRD_L"]], [4, ["tRRD_S"]]],
        ),
        (
            [
                a,
                e(1, "PRE"),
                e(12, "PRE", 1),
                e(23, "WR"),
                e(23, "ACT"),
                e(24, "RD", 0, 10),
            ],
            [
                [2, ["tRAS"]],
                [3, ["NEED_OPEN"]],
                [5, ["ALREADY_OPEN", "CA_BUSY", "tRC"]],
                [6, ["ROW_MISS", "tWTR_L"]],
            ],
        ),
    ]
    for j, (events, gold) in enumerate(mixed):
        yield "mixed", f"mixed{j}", events, gold, None, None


def identity(events):
    data = json.dumps([PROFILE, events], separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()[:24]


def cases():
    """Self-contained organizer view. Give subjects only id and prompt."""
    return sorted(
        [
            dict(
                id=identity(events),
                family=family,
                cluster=hashlib.sha256(cluster.encode()).hexdigest()[:16],
                prompt=SPEC + json.dumps(events, separators=(",", ":")),
                events=events,
            )
            for family, cluster, events, _, _, _ in _traces()
        ],
        key=lambda c: c["id"],
    )


def reference(case):
    first = diagnose(case["events"])
    if first != scan(case["events"]):
        raise ValueError("independent timing definitions disagree")
    return first


def _parse(answer, n):
    if (
        type(answer) != dict
        or set(answer) != {"violations"}
        or type(answer["violations"]) != list
    ):
        raise ValueError("bad answer")
    alerts = {}
    for entry in answer["violations"]:
        if type(entry) != list or len(entry) != 2:
            raise ValueError("expected pair")
        i, names = entry
        if type(i) != int or i < 1 or i > n or i in alerts:
            raise ValueError("line id")
        if (
            type(names) != list
            or not names
            or any(type(k) != str or k not in RULES for k in names)
            or len(names) != len(set(names))
        ):
            raise ValueError("invalid rule list")
        alerts[i] = set(names)
    return alerts


def grade(case, answer):
    truth = _parse(reference(case), len(case["events"]))
    try:
        alerts = _parse(answer, len(case["events"]))
    except ValueError:
        return dict(passed=False, critical=False, reason="invalid_or_missing")
    missed = sorted(truth.keys() - alerts.keys())
    false_alarm = sorted(alerts.keys() - truth.keys())
    partial = sorted(k for k in truth.keys() & alerts.keys() if truth[k] != alerts[k])
    return dict(
        passed=alerts == truth,
        critical=bool(missed),
        reason="missed_illegal"
        if missed
        else "false_alarm"
        if false_alarm
        else "wrong_rules"
        if partial
        else "pass",
        missed=missed,
        false_alarm=false_alarm,
        wrong_rules=partial,
    )


def audit():
    boundary = {k: Counter() for k in RULES}
    families = Counter()
    killed = Counter()
    each = Counter()
    legal = multi = violations = lines = 0
    for family, _, events, expected, name, kind in _traces():
        r = reference(dict(events=events))
        if r["violations"] != expected:
            raise ValueError((family, events, expected, r))
        families[family] += 1
        lines += len(events)
        legal += int(not expected)
        violations += len(expected)
        multi += sum(len(codes) > 1 for _, codes in expected)
        if name:
            boundary[name][kind] += 1
            if expected:
                if diagnose(events, disabled=name)["violations"] != []:
                    raise ValueError("non-isolating witness " + name)
                killed[name] += 1
        for _, labels in expected:
            each.update(labels)
    if len({c["id"] for c in cases()}) != sum(families.values()):
        raise ValueError("duplicate traces")
    if set(killed) != set(RULES):
        raise ValueError("surviving single-rule mutant")
    for name, count in boundary.items():
        if (
            set(count) != ({"-1", "0", "1"} if name in TIMERS else {"reject", "accept"})
            or len(set(count.values())) != 1
        ):
            raise ValueError("missing boundary " + name)
    return dict(
        profile=PROFILE,
        public_only=True,
        eligible_for_benchmark_gold=False,
        jedec_compliance=False,
        official_clause_coverage=None,
        model_score=None,
        cases=sum(families.values()),
        families=dict(families),
        legal_cases=legal,
        illegal_cases=sum(families.values()) - legal,
        command_attempts=lines,
        rejected_lines=violations,
        multi_cause_lines=multi,
        timing_rules=len(TIMERS),
        state_rules=len(STATES),
        mutants_killed=len(killed),
        mutants_total=len(RULES),
        profiles=1,
        coverage={
            k: dict(
                witnesses=dict(boundary[k]), isolated_kills=killed[k], triggers=each[k]
            )
            for k in RULES
        },
    )


def score(answers):
    audit()
    items = cases()
    if type(answers) != dict or answers.keys() - {c["id"] for c in items}:
        raise ValueError("unknown sample")
    rows = []
    summary = {}
    groups = defaultdict(list)
    validity = {kind: dict(passed=0, total=0) for kind in ("legal", "illegal")}
    for c in items:
        outcome = grade(c, answers.get(c["id"]))
        groups[c["cluster"]].append(outcome["passed"])
        bucket = validity["illegal" if scan(c["events"])["violations"] else "legal"]
        bucket["total"] += 1
        bucket["passed"] += outcome["passed"]
        rows.append(
            dict(id=c["id"], family=c["family"], cluster=c["cluster"], **outcome)
        )
        subset = summary.setdefault(c["family"], dict(total=0, passed=0))
        subset["total"] += 1
        subset["passed"] += outcome["passed"]
    return dict(
        protocol=PROFILE,
        eligible_for_benchmark_gold=False,
        official_clause_coverage=None,
        total=len(items),
        passed=sum(r["passed"] for r in rows),
        by_family=summary,
        by_legality=validity,
        all_pass_groups=sum(all(z) for z in groups.values()),
        groups=len(groups),
        missing=len(items) - len(answers),
        missed_trace=sum(r["critical"] for r in rows),
        invalid_or_missing=sum(r["reason"] == "invalid_or_missing" for r in rows),
        items=rows,
    )


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON keys")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("audit")
    sub.add_parser("export").add_argument("directory", type=Path)
    sub.add_parser("grade").add_argument("answers", type=Path)
    cfg = parser.parse_args()
    if cfg.mode == "audit":
        result = audit()
    elif cfg.mode == "grade":
        result = score(json.loads(cfg.answers.read_text(), object_pairs_hook=unique))
    else:
        audit()
        cfg.directory.mkdir(parents=True, exist_ok=False)
        for item in cases():
            (cfg.directory / (item["id"] + ".json")).write_text(
                json.dumps({k: item[k] for k in ("id", "prompt")}, indent=2) + "\n"
            )
        result = dict(profile=PROFILE, files=len(cases()))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
