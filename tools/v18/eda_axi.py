"""Sensitivity at equal scenario count, local read-path mutation study."""

import itertools
import subprocess
import tarfile
import tempfile
from math import comb
from pathlib import Path

from v11.core import encode, require, sha
from v14.inputs import src
from v17 import eda_axi as old

# Extra control- and data-path checks; local perturbations only.
EXTRA = {
    "reverse_32": "t==1 && !idle_read_upsizer[0] && r_req_q.burst_len==31",
    "wrap_at_16": "r_req_q.burst_len==16 && mst_port_offset==8",
    "backpressure_user": "!slv_r_ready_tran[t] && r_req_q.burst_len==15 && mst_resp.r.user",
    "odd_response": "r_req_q.burst_len==1 && mst_resp.r.resp==2 && mst_port_offset==0",
    "id31_stall": "t==1 && r_req_q.burst_len==30 && !slv_r_ready_tran[t]",
    "late_lane": "r_req_q.burst_len==21 && mst_port_offset==0",
    "tail_context": "t==1 && !idle_read_upsizer[0] && mst_resp.r.resp==2 && r_req_q.burst_len==0",
    "cross_256": "r_req_q.ar.addr[7:0]==248 && t==0 && !idle_read_upsizer[1]",
    "shared_17": "!idle_read_upsizer[1-t] && r_req_q.burst_len==16 && mst_resp.r.user",
    "upper_id": "t==0 && r_req_q.burst_len==14 && mst_port_offset==8 && !slv_r_ready_tran[t]",
}
FAULTS = old.FAULTS | {
    k: f"if({cond}) slv_r_tran[t].{field}=~slv_r_tran[t].{field};"
    for (k, cond), field in zip(
        EXTRA.items(),
        [
            "id[0]",
            "data[5]",
            "user",
            "resp[1]",
            "id[1]",
            "data[56]",
            "resp[0]",
            "data[7]",
            "user",
            "id[1]",
        ],
        strict=True,
    )
}


def cases():
    return old.cases() + [
        list(c)
        for c in itertools.product([0, 1], [16, 17, 31, 32], [0, 2], range(4), [0, 1])
    ]


def study():
    # A fresh interpreter keeps the v17 runner's mutation and case lists isolated.
    old.FAULTS = FAULTS
    table = cases()
    old.cases = lambda: table
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for f in ("axi.tgz", "common_cells.tgz"):
            with tarfile.open(src(f)) as archive:
                archive.extractall(root, filter="data")
        previous = old.FAULTS, old.cases
        try:
            old.FAULTS = FAULTS
            old.cases = lambda: table
            raw = old.run(root, False) | old.run(root, True)
        finally:
            old.FAULTS, old.cases = previous
    reference = [old.signature(old.reference(c)) for c in table]
    result = {}
    for name, chunks in raw.items():
        signatures = [old.signature(s.splitlines()) for s in chunks]
        masks = [
            "".join(
                str(int(actual[i] != ref[i]))
                for actual, ref in zip(signatures, reference, strict=True)
            )
            for i in range(2)
        ]
        result[name] = {"mask": masks, "trace": sha(encode(signatures))}
    return result


def native():
    import json
    import sys

    p = subprocess.run(
        [sys.executable, "-m", "v18.eda_axi"],
        check=False,
        capture_output=True,
        text=True,
        timeout=320,
    )
    if p.returncode:
        raise RuntimeError(p.stderr[-1600:])
    return json.loads(p.stdout)


def synthetic(case, lines):
    # Independent interface-level oracle. Infer ownership and byte offsets only
    # from protocol events. Mutants cannot alter the driver handshake in this set.
    n = case[1]
    outputs = {k: [] for k in FAULTS}
    address = {}
    remaining = {}
    for line in lines:
        if line.startswith("A "):
            _, sid, addr, _, _ = line.split()
            address[int(sid)] = int(addr)
            remaining[int(sid)] = n
        if not line.startswith("R "):
            for out in outputs.values():
                out.append(line)
            continue
        ready, sid, last, err, tag, data = map(int, line.split()[1:])
        pos = address[sid]
        left = remaining[sid] - 1
        multiple = sum(x > 0 for x in remaining.values()) == 2
        hi = pos % 16 == 8
        replace = {}
        if hi:
            replace["upper_lane"] = (-1, data ^ (1 << 63))
        replace["drop_id"] = (1, sid & 1)
        replace["swallow_error"] = (3, 0)
        replace["first_last"] = (2, int(last or (left == 1 and not hi)))
        replace["tag"] = (4, 0)
        if not ready:
            replace["stall_corrupt"] = (-1, data ^ 1)
        if sid == 3 and multiple:
            if hi and not left:
                replace["context"] = (-1, 0)
            if left == 31:
                replace["reverse_32"] = (1, 2)
            if err and not left:
                replace["tail_context"] = (3, 1 ^ err)
        if left == 16:
            if hi:
                replace["wrap_at_16"] = (-1, data ^ 32)
            if multiple and tag:
                replace["shared_17"] = (4, 0)
        if not ready:
            if left == 15 and tag:
                replace["backpressure_user"] = (4, 0)
            if sid == 3 and left == 30:
                replace["id31_stall"] = (1, 1)
            if sid == 1 and hi and left == 14:
                replace["upper_id"] = (1, 3)
        if not hi:
            if left == 1 and err:
                replace["odd_response"] = (3, err ^ 2)
            if left == 21:
                replace["late_lane"] = (-1, data ^ (1 << 56))
        if sid == 1 and multiple and pos % 256 == 248:
            replace["cross_256"] = (-1, data ^ 128)
        for name, out in outputs.items():
            if name not in replace:
                out.append(line)
                continue
            i, value = replace[name]
            fields = [ready, sid, last, err, tag, data]
            fields[i] = value
            out.append("R " + " ".join(map(str, fields)))
        if ready:
            address[sid] += 8
            remaining[sid] -= 1
    return outputs


def reconstruct(table):
    baseline = []
    all_cases = {k: [] for k in FAULTS}
    for c in table:
        lines = old.reference(c)
        baseline.append(old.signature(lines))
        for key, obs in synthetic(c, lines).items():
            all_cases[key].append(old.signature(obs))
    return baseline, all_cases


def verify(rows):
    from v6.seal import valid

    table = cases()
    n = len(table)
    baseline, traces = reconstruct(table)
    ref = sha(encode(baseline))
    require(n == 256 and set(rows) == {"gold", "control", *FAULTS})
    require(rows["gold"] == rows["control"] == {"mask": ["0" * n] * 2, "trace": ref})
    errors = {}
    for key in FAULTS:
        r = rows[key]
        require(
            set(r) == {"mask", "trace"} and valid(r["trace"]) and len(r["mask"]) == 2
        )
        weak, strong = r["mask"]
        require(
            all(
                type(mask) is str and len(mask) == n and set(mask) <= {"0", "1"}
                for mask in [weak, strong]
            )
        )
        require(r["trace"] == sha(encode(traces[key])))
        for i, mask in enumerate(r["mask"]):
            require(
                all(
                    (m == "1") == (t[i] != b[i])
                    for t, b, m in zip(traces[key], baseline, mask, strict=True)
                )
            )
        require(all(x <= y for x, y in zip(weak, strong, strict=True)))
        require(("1" in strong) == (r["trace"] != ref))
        errors[key] = strong

    # Expected number of distinct faults found when k scenarios are sampled
    # uniformly *without replacement*. No event independence assumption.
    def panel(indices):
        N = len(indices)
        hits = [sum(int(m[i]) for i in indices) for m in errors.values()]
        return {
            "available": N,
            "detected": sum(bool(h) for h in hits),
            "expected_at_4": round(
                sum(1 - comb(N - h, 4) / comb(N, 4) for h in hits), 5
            ),
        }

    return {
        "local_faults": len(errors),
        "simulations": len(rows) * n,
        "unchanged_short": panel(range(128)),
        "long": panel(range(128, n)),
        "mixed": panel(range(n)),
        "single": panel([i for i, c in enumerate(table) if c[3] == 0]),
        "interleaved": panel([i for i, c in enumerate(table) if c[3] == 3]),
        "data_only": sum("1" in rows[k]["mask"][0] for k in FAULTS),
        "undetected": [k for k, v in errors.items() if "1" not in v],
    }


if __name__ == "__main__":
    from v11.core import output

    output(study())
