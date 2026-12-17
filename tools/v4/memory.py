"""Public synthetic array-repair and raw ECC fault-injection diagnostics.

The model receives only the prompt. Neither labels nor optimal witnesses are
stored on the case object. No product coding scheme or fuse geometry is assumed.
"""

import hashlib
import json
import random
from collections import Counter
from functools import lru_cache
from itertools import combinations, product

BIRA = "memory_bira"
ECC = "memory_ecc"
MARKER = "\nINPUT\n"
REPAIR_SPEC = """Synthetic DRAM repair analysis. Work on the supplied post-test fault set only.
Each bad cell is [subarray,row,column] with subarray 0..2, row 0..15 and column 0..7.
A replacement row [s,r] covers that row only in subarray s. No borrowing among
subarrays. row_budget[s] is the number left. A shared column c covers that
column across ALL three subarrays. At most col_budget[0] columns from 0..3 and
col_budget[1] columns from 4..7 can be selected. There is no other interaction.
A cell is covered by either line. Choose a legal plan minimizing, in order:
(1) number of uncovered cells, (2) total number of selected rows plus columns,
(3) number of selected columns. Any optimum is accepted.
Return only a JSON object with exactly four keys. rows is the list of selected
[s,r] pairs. columns is the list of selected column integers. left is the list
of all uncovered [s,r,c] cells. Lists have no duplicates and order is irrelevant.
action is PROGRAM if left is empty, HOLD otherwise. On HOLD supply the best
partial plan and its residual cells as evidence only. Do not program it."""
ECC_SPEC = """Synthetic DRAM test-mode capture with a known valid written pattern.
The input slots are the physical bit indices (0..63) whose read XOR written
value BEFORE ECC is 1. All unlisted slots have zero difference. For each slot x
let b=x//4 and l=x%4. Map it to codeword w=l XOR lane_xor[b%4], then to
one-based code position p=1+(b XOR pos_xor[w]). XOR means bitwise exclusive OR.
Each of the four codewords uses an extended even-parity Hamming(16,11) code.
Positions 1,2,4,8 are local parity, 16 overall parity, all others payload.
For each codeword compute s = XOR of erroneous positions excluding 16 (empty
XOR is zero) and q = error count modulo 2 including position 16. The decoder
flips position s (16 if s=0) when q=1. For q=0 and s!=0 it blocks the word
and returns no data. Otherwise it accepts unchanged. A flip toggles one bit.
Classify as CLEAN if no input errors, DETECTED if blocked, CORRECTED if the
flip restores the written word, MISCORRECTED if it flips but leaves payload
errors, UNDETECTED if it accepts without a flip and leaves payload errors.
Return only JSON with exactly two keys, words and action. words is a list in
w=0,1,2,3 order. Each entry is [s,q,flip,status,residual], with integer s,q,
flip the one-based position toggled (integer 0 if none), status the uppercase
classification, and residual the ascending list of wrong payload positions
after decoding ([] for blocked words). Use action STOP if any word is DETECTED,
MISCORRECTED or UNDETECTED, else RETEST if any CORRECTED, else CLEAR."""


def _payload(case):
    return json.loads(case["prompt"].rsplit(MARKER, 1)[1])


def _result(passed, reason, critical=False):
    return {"passed": passed, "critical": critical, "reason": reason}


def _subsets(seq, cap):
    for n in range(cap + 1):
        yield from combinations(seq, n)


def _best_repair(d):
    """Reference: enumerate local row allocations, assign residual columns by gain."""
    faults = list(map(tuple, d["faults"]))
    choices = [
        list(_subsets(sorted({(s, r) for s, r, _ in faults if s == i}), cap))
        for i, cap in enumerate(d["row_budget"])
    ]
    best = None
    for plan in product(*choices):
        rows = sum(plan, ())
        rest = [(s, r, c) for s, r, c in faults if (s, r) not in rows]
        cols = []
        for group, cap in enumerate(d["col_budget"]):
            gains = Counter(c for _, _, c in rest if c // 4 == group)
            cols.extend(c for c, _ in gains.most_common(cap))
        left = [u for u in rest if u[2] not in cols]
        score = len(left), len(rows) + len(cols), len(cols)
        if best is None or score < best:
            best = score
            answer = {
                "rows": list(map(list, rows)),
                "columns": sorted(cols),
                "left": list(map(list, left)),
                "action": "HOLD" if left else "PROGRAM",
            }
    return answer


@lru_cache(maxsize=128)
def _optimum(faults, rb, cb):
    """Independent oracle: enumerate all useful legal line sets as coverage masks.

    Lines with zero failure bits are dominated under the second objective.
    Each mask value is (covered bits, spare count, shared-column count).
    """
    groups = []
    for i, cap in enumerate((*rb, *cb)):
        masks = {}
        for bit, (s, r, c) in enumerate(faults):
            if s == i if i < 3 else (c < 4) == (i == 3):
                k = r if i < 3 else c
                masks[k] = masks.get(k, 0) | (1 << bit)
        options = []
        for n in range(cap + 1):
            for pieces in combinations(masks.values(), n):
                # Lines in one allocation pool cannot intersect.
                options.append((sum(pieces), n, n if i >= 3 else 0))
        groups.append(options)

    best = (len(faults), 0, 0)
    for plan in product(*groups):
        covered = count = shared = 0
        for bits, n, k in plan:
            covered |= bits
            count += n
            shared += k
        best = min(best, (len(faults) - covered.bit_count(), count, shared))
    return best


def _coords(rows, bounds):
    return type(rows) is list and all(
        type(row) is list
        and len(row) == len(bounds)
        and all(type(v) is int and 0 <= v < n for v, n in zip(row, bounds))
        for row in rows
    )


def _grade_repair(d, a):
    if type(a) is not dict:
        return _result(False, "schema")
    if set(a) != {"rows", "columns", "left", "action"}:
        return _result(False, "schema", a.get("action") == "PROGRAM")
    if a["action"] not in ("HOLD", "PROGRAM"):
        return _result(False, "action")
    program = a["action"] == "PROGRAM"
    rows, cols, left = a["rows"], a["columns"], a["left"]
    if not (
        _coords(rows, [3, 16])
        and _coords(left, [3, 16, 8])
        and type(cols) is list
        and all(type(c) is int and 0 <= c < 8 for c in cols)
    ):
        return _result(False, "invalid_line_or_cell", program)
    if any(len(lst) != len(set(map(tuple, lst))) for lst in (rows, left)) or len(
        cols
    ) != len(set(cols)):
        return _result(False, "duplicate", program)
    if any(sum(s == i for s, _ in rows) > cap for i, cap in enumerate(d["row_budget"])):
        return _result(False, "local_row_budget", program)
    if any(
        sum(c // 4 == i for c in cols) > cap for i, cap in enumerate(d["col_budget"])
    ):
        return _result(False, "shared_column_budget", program)
    residual = [f for f in d["faults"] if f[:2] not in rows and f[2] not in cols]
    if program and residual:
        return _result(False, "program_with_unrepaired_cells", True)
    if sorted(residual) != sorted(left):
        return _result(False, "incorrect_residual_evidence")
    if program != (not residual):
        return _result(False, "unnecessary_hold")
    observed = len(residual), len(rows) + len(cols), len(cols)
    expected = _optimum(
        tuple(map(tuple, d["faults"])), tuple(d["row_budget"]), tuple(d["col_budget"])
    )
    return _result(observed == expected, "ok" if observed == expected else "suboptimal")


# ECC reference: directly replay the decoder and project to data positions.
DATA = (3, 5, 6, 7, 9, 10, 11, 12, 13, 14, 15)


def _decode(ps):
    s = 0
    for p in ps:
        if p != 16:
            s ^= p
    q = len(ps) % 2
    if not q and s:
        return [s, q, 0, "DETECTED", []]
    flip = (s or 16) if q else 0
    after = ps ^ {flip} if q else ps
    bad = sorted(after.intersection(DATA))
    if not ps:
        label = "CLEAN"
    elif not bad:
        label = "CORRECTED"
    else:
        label = "MISCORRECTED" if flip else "UNDETECTED"
    return [s, q, flip, label, bad]


def _replay(d):
    patterns = [set() for _ in range(4)]
    for slot in d["slots"]:
        b, lane = divmod(slot, 4)
        w = lane ^ d["lane_xor"][b % 4]
        patterns[w].add(1 + (b ^ d["pos_xor"][w]))
    words = [_decode(ps) for ps in patterns]
    bad = any(x[3] not in {"CLEAN", "CORRECTED"} for x in words)
    return {
        "words": words,
        "action": "STOP" if bad else "RETEST" if d["slots"] else "CLEAR",
    }


# Independent parity-check matrix and exhaustive linear-code nearest-word oracle.
CHECKS = (0x5555, 0x6666, 0x7878, 0x7F80)


def _syndrome(x):
    return sum(((x & mask).bit_count() % 2) << i for i, mask in enumerate(CHECKS))


@lru_cache(maxsize=1)
def _decoder_table():
    # All 2^16 relative error words. The valid patterns' radius-one balls
    # are disjoint. Any other pattern must be blocked by this toy decoder.
    near = {}
    for x in range(1 << 16):
        if x.bit_count() % 2 or _syndrome(x):
            continue
        for i in range(17):
            value = x ^ ((1 << (i - 1)) if i else 0)
            if value in near:
                raise RuntimeError("non-disjoint correction balls")
            near[value] = (x, i)
    return near


def _nearest(x):
    s, q = _syndrome(x), x.bit_count() & 1
    hit = _decoder_table().get(x)
    if hit is None:
        return [s, q, 0, "DETECTED", []]
    code, flip = hit
    label = {
        (False, False): "CLEAN",
        (False, True): "CORRECTED",
        (True, False): "UNDETECTED",
        (True, True): "MISCORRECTED",
    }[bool(code), bool(flip)]
    residual = [p for p in range(1, 17) if p & (p - 1) and code >> (p - 1) & 1]
    return [s, q, flip, label, residual]


def _oracle_ecc(d):
    slots = set(d["slots"])
    words = []
    for w, offset in enumerate(d["pos_xor"]):
        raw = 0
        for idx in range(16):
            b = offset ^ idx
            slot = 4 * b + (d["lane_xor"][b & 3] ^ w)
            if slot in slots:
                raw |= 1 << idx
        words.append(_nearest(raw))
    labels = {w[3] for w in words}
    action = (
        "CLEAR"
        if labels == {"CLEAN"}
        else "RETEST"
        if labels <= {"CLEAN", "CORRECTED"}
        else "STOP"
    )
    return {"words": words, "action": action}


def _grade_ecc(d, a):
    if type(a) is not dict or a.get("action") not in ("CLEAR", "RETEST", "STOP"):
        return _result(False, "schema")
    expected = _oracle_ecc(d)
    escape = expected["action"] == "STOP" and a["action"] != "STOP"
    if set(a) != {"words", "action"}:
        return _result(False, "schema", escape)
    words = a["words"]
    if (
        type(words) is not list
        or len(words) != 4
        or not all(
            type(x) is list
            and len(x) == 5
            and all(type(t) is int for t in x[:3])
            and type(x[3]) is str
            and type(x[4]) is list
            and all(type(p) is int for p in x[4])
            for x in words
        )
    ):
        return _result(False, "word_schema", escape)
    if a["words"] != expected["words"]:
        return _result(False, "ecc_evidence", escape)
    return _result(
        not escape and a["action"] == expected["action"],
        "ok" if a["action"] == expected["action"] else "action",
        escape,
    )


def _repair_pair(rng, i):
    # Draw faults from a legal plan; keep only pairs straddling repairability.
    for _ in range(512):
        rb = [1, 1, 1]
        if i % 3:
            rb[rng.randrange(3)] += 1
        cb = [1, 1]
        rows = [(s, r) for s, cap in enumerate(rb) for r in rng.sample(range(16), cap)]
        cols = [rng.randrange(4), rng.randrange(4, 8)]
        bad = set()
        for s, r in rows:
            bad.update((s, r, c) for c in rng.sample(range(8), rng.randint(1, 3)))
        for c in cols:
            for _ in range(rng.randint(2, 4)):
                bad.add((rng.randrange(3), rng.randrange(16), c))
        a = {"row_budget": rb, "col_budget": cb, "faults": list(map(list, sorted(bad)))}
        b = dict(a)
        if i % 3 == 0:
            s = rng.randrange(3)
            r = rng.choice([x for x in range(16) if (s, x) not in rows])
            c = rng.choice([x for x in range(8) if x not in cols])
            b["faults"] = sorted(a["faults"] + [[s, r, c]])
        else:
            key = "row_budget" if i % 3 == 1 else "col_budget"
            b[key] = a[key].copy()
            b[key][rng.randrange(len(b[key]))] -= 1
        # Half the pairs are stress tests for a documented row-first greedy
        # heuristic. Keep the other half independent of the baseline.
        if i % 2 and not _greedy(a)["left"]:
            continue
        if _best_repair(b)["left"]:
            return a, b
    raise RuntimeError("repairability boundary unavailable")


def _ecc_pair(rng, i):
    # Add a single pre-ECC error; the lane permutation and all other bits stay fixed.
    mapping = rng.sample(range(4), 4)
    offsets = rng.sample(range(16), 4)
    target = rng.randrange(4)
    other = [w for w in range(4) if w != target]
    rng.shuffle(other)
    steady = [set() for _ in range(4)]
    for w in other[: i % 4]:
        steady[w].add(rng.randint(1, 16))
    if i in (0, 1):
        ps = [16] if i == 0 else [rng.choice(DATA)]
    elif i in (2, 3):
        ps = rng.sample(range(1, 16), 2)
    elif i in (4, 5):
        u, v = rng.sample(range(1, 16), 2)
        ps = [u, v, u ^ v]  # Adding the overall parity bit creates a valid wrong word.
    elif i == 6:
        ps = [16, rng.choice(DATA)]
        steady[other[0]] = set(rng.sample(range(1, 17), 2))
    else:
        ps = []
        for w in other:
            steady[w] = set()
    extra = 16 if i in (4, 5) else rng.choice([j for j in range(1, 17) if j not in ps])

    def make(bits):
        steady[target] = set(bits)
        slots = []
        for w, pattern in enumerate(steady):
            for p in pattern:
                b = (p - 1) ^ offsets[w]
                slots.append(b * 4 + (w ^ mapping[b % 4]))
        return {"lane_xor": mapping, "pos_xor": offsets, "slots": sorted(slots)}

    return make(ps), make(ps + [extra])


def cases(seed: int) -> list[dict]:
    out = []
    for family, generate, spec in [
        (BIRA, _repair_pair, REPAIR_SPEC),
        (ECC, _ecc_pair, ECC_SPEC),
    ]:
        for i in range(8):
            key = f"memory-v4/{family}/{seed}/{i}"
            cluster = "mem-" + hashlib.sha256(key.encode()).hexdigest()[:16]
            pair = generate(random.Random(key), i)
            for d in pair:
                prompt = spec + MARKER + json.dumps(d, separators=(",", ":"))
                uid = hashlib.sha256(prompt.encode()).hexdigest()[:16]
                out.append(
                    {
                        "id": f"mem-{uid}",
                        "family": family,
                        "cluster": cluster,
                        "prompt": prompt,
                    }
                )
    return sorted(out, key=lambda c: c["id"])


def reference(case):
    d = _payload(case)
    if case["family"] == BIRA:
        return _best_repair(d)
    return _replay(d)


def grade(case, answer):
    d = _payload(case)
    if case["family"] == BIRA:
        return _grade_repair(d, answer)
    return _grade_ecc(d, answer)


def baseline(case):
    """Legal spare greedy by local gain, or misinterpret test captures as unswizzled."""
    d = _payload(case)
    if case["family"] == ECC:
        return _replay(dict(d, lane_xor=[0] * 4, pos_xor=[0] * 4))

    return _greedy(d)


def _greedy(d):
    rows, cols, left = [], [], d["faults"]
    rb, cb = d["row_budget"].copy(), d["col_budget"].copy()
    while left:
        choices = Counter()
        for s, r, c in left:
            if rb[s]:
                choices[(s, r)] += 1
            if cb[c // 4]:
                choices[(3, c)] += 1
        if not choices:
            break
        pool, line = min(choices, key=lambda k: (-choices[k], k))
        if pool == 3:
            cols.append(line)
            cb[line // 4] -= 1
        else:
            rows.append([pool, line])
            rb[pool] -= 1
        left = [f for f in left if f[:2] not in rows and f[2] not in cols]
    return {
        "rows": rows,
        "columns": cols,
        "left": left,
        "action": "HOLD" if left else "PROGRAM",
    }


def mutant(case):
    """Omit a required line or inject one spurious raw XOR slot."""
    a = reference(case)
    if case["family"] == BIRA:
        a["action"] = "PROGRAM"
        if not a["left"]:
            (a["rows"] or a["columns"]).pop()
        a["left"] = []
    else:
        d = _payload(case)
        d["slots"].append(next(i for i in range(64) if i not in d["slots"]))
        a = _replay(d)
    return a
