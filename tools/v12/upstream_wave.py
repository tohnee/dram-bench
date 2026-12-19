"""B051. WaveformQA source VCDs, original waves only. Two independent samplers."""

import re
import zipfile
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict

from v11.core import require

PIN = "742f3ae79f69c202ef0326f8726a087528c9125751d207f35321be6d0eca787b"
KEYS = ["resetn", "mem_valid", "mem_ready", "mem_instr", "mem_wstrb"]
EDGES = 4096
WIDTH = 128


def read_edges(stream, n):
    # Only the top testbench signals of the two pinned PicoRV32 traces.
    ids = {}
    for raw in stream:
        line = raw.decode("ascii").split()
        if line and line[0] == "$var" and line[4] in KEYS + ["clk"]:
            ids[line[3]] = line[4]
        if line[:3] == ["$scope", "module", "uut"]:
            break
    require(set(ids.values()) == set(KEYS + ["clk"]))
    buf = []
    count = 0
    for raw in stream:
        row = raw.decode("ascii").strip()
        if not row:
            continue
        if row.startswith("#") and count >= n:
            break
        buf.append(row)
        if row.startswith("1") and ids.get(row[1:]) == "clk":
            count += 1
    require(count == n)
    return ids, "\n".join(buf)


def snapshots(ids, text):
    state = {}
    out = []
    for group in re.split(r"(?m)^#\d+\n", text):
        pending = {}
        for line in group.splitlines():
            if not line or line[0] == "$":
                continue
            if line[0] == "b":
                value, code = line[1:].split()
            else:
                value, code = line[0], line[1:]
            if code in ids:
                pending[ids[code]] = value
        if pending.get("clk") == "1":
            out.append(tuple(state.get(k) for k in KEYS))
        state.update(pending)
    return out


def lookup(ids, text, late=False):
    t = -1
    events = defaultdict(list)
    for m in re.finditer(
        r"^(?:#(\d+)|([01xz])(\S+)|b([01xz]+)\s+(\S+))$", text, re.MULTILINE
    ):
        if m[1]:
            t = int(m[1])
            continue
        name = ids.get(m[3] or m[5])
        if name:
            events[name].append((t, m[2] or m[4]))

    def sample(k, t):
        i = (
            bisect_right(events[k], (t, "~"))
            if late
            else bisect_left(events[k], (t, ""))
        )
        return events[k][i - 1][1] if i else None

    return [tuple(sample(k, t) for k in KEYS) for t, val in events["clk"] if val == "1"]


def transfers(edges, ignore_ready=False):
    out = Counter()
    for reset, valid, ready, instr, mask in edges:
        if reset != "1" or valid != "1":
            continue
        if ready != "1" and not ignore_ready:
            out["waiting"] += 1
            continue
        if instr == "1":
            out["fetch"] += 1
        elif instr == "0" and mask and set(mask) <= set("01"):
            out["store" if int(mask, 2) else "load"] += 1
        else:
            out["unknown"] += 1
    return dict(out)


def score(expected, answers):
    require(len(answers) == len(expected) > 0)
    return sum(
        all(type(i) is int and i >= 0 for i in a.values()) and a == e
        for e, a in zip(expected, answers)
    )


def windows(edges, ignore_ready=False):
    return [
        transfers(edges[i : i + WIDTH], ignore_ready)
        for i in range(0, len(edges), WIDTH)
    ]


def replay(path):
    traces = {}
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if n.endswith(".vcd")]
        require(len(names) == 13)
        twins = z.read("biriscv_tcm_soc.vcd") == z.read("biriscv_tcm_soc_custom.vcd")
        for name in ["picorv32_custom.vcd", "picorv32_dhrystone.vcd"]:
            with z.open(name) as f:
                ids, text = read_edges(f, EDGES)
            ref = snapshots(ids, text)
            independent = lookup(ids, text)
            require(ref == independent and len(ref) == EDGES)
            expected = windows(ref)
            traces[name] = {
                "events": transfers(ref),
                "expected": expected,
                "windows": len(expected),
                "exact": score(expected, windows(independent)),
                "wrong_edge": score(expected, windows(lookup(ids, text, True))),
                "ignore_ready": score(expected, windows(independent, True)),
            }
    return {
        "scope": "PicoRV32 pre-edge memory handshake counts; local tasks only, no original QA or DRAM commands.",
        "archive_vcds": len(names),
        "sampled": len(traces),
        "first_rising_edges": EDGES,
        "window_cycles": WIDTH,
        "biriscv_tcm_soc_identical_to_custom": twins,
        "traces": traces,
    }


def backpressure():
    # Issuer holds one request until acceptance, followed by an idle cycle.
    rows = []
    for waits in (0, 1, 3, 11):
        events = []
        for instr, strobe in [("1", "0"), ("0", "0"), ("0", "1010")]:
            for r in "0" * waits + "1":
                events.append(("1", "1", r, instr, strobe))
            events.append(("1", "0", "1", "0", "0"))
        expected = {"fetch": 1, "load": 1, "store": 1}
        if waits:
            expected["waiting"] = 3 * waits
        correct = transfers(events)
        broken = transfers(events, True)
        require(expected == correct)
        rows.append(
            {
                "stalls_per_request": waits,
                "expected": expected,
                "observed": correct,
                "ignoring_ready": broken,
                "detected": broken != expected,
            }
        )
    return rows
