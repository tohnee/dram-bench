"""MCXplore regression traces and a DMI-inspired decode workload on pinned Ramulator 2.0."""

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
import hashlib
import itertools
import random
import re
import subprocess
import tarfile

V = Path("vault/v9")
POLICY = {
    "base": ("ClosedRowPolicy", "RoBaRaCoCh", 4),
    "open": ("OpenRowPolicy", "RoBaRaCoCh", None),
    "xor": ("ClosedRowPolicy", "MOP4CLXOR", 4),
    "open_xor": ("OpenRowPolicy", "MOP4CLXOR", None),
    "cap16": ("ClosedRowPolicy", "RoBaRaCoCh", 16),
    "hi": ("OpenRowPolicy", "ChRaBaRoCo", None),
}
PATTERNS = ("1000hits", "hit", "conflict", "linear", "random", "locality%")
SCHEDULE = (
    ("same", "same", "same", "rd"),
    ("linear", "random", "linear", "random"),
    ("interleave", "interleave", "interleave", "sw"),
    ("random", "linear", "same", "0.5sw"),
)


def traces(archive):
    with tarfile.open(archive) as tar:
        for row, tail in itertools.product(PATTERNS, SCHEDULE):
            k = "ROW_{}_RNK_{}_BNK_{}_CH_{}_{}".format(row, *tail)
            raw = tar.extractfile("RegressionSuite/" + k + ".trc").read()
            lines = raw.splitlines()
            if len(lines) != 100000:
                raise ValueError((k, len(lines)))
            converted = bytearray()
            for line in lines:
                addr, op = line.split()
                if (
                    not re.fullmatch(rb"0x[0-9a-fA-F]{8,9}", addr)
                    or int(addr, 16) >= 64 * 2**30
                    or int(addr, 16) % 64
                ):
                    raise ValueError(addr)
                converted += {b"R": b"LD ", b"W": b"ST "}[op] + addr + b"\n"
            yield k, bytes(converted), hashlib.sha256(raw).hexdigest()


def decode(seed, steps=4, layers=8):
    """New synthetic trace. Match the published public volume, not its identity."""
    rng = random.Random(seed)
    lens = [512, 768, 1024, 1280, 1536, 1632, 1792, 1908]
    pools = [iter(rng.sample(range(131072), 12000)) for _ in range(2)]
    pages = {
        (l, i, h, j): 0x40000000 + h * 2**29 + 4096 * next(pools[h])
        for l in range(layers)
        for i, n in enumerate(lens)
        for h in range(2)
        for j in range((n + steps + 15) // 16)
    }
    out = bytearray()

    def bursts(streams):
        while streams:
            stream = rng.choice(streams)
            for _ in range(rng.randint(2, 8)):
                try:
                    out.extend(b"LD %d\n" % next(stream))
                except StopIteration:
                    streams.remove(stream)
                    break

    def kv(layer, i0, s):
        for i in (i0, i0 + 4):
            for t in range(lens[i] + s):
                for h in (0, 1):
                    for b in (0, 64):
                        yield pages[layer, i, h, t // 16] + (t % 16) * 128 + b

    for s in range(steps):
        for l in range(layers):
            w = 0x10000000 + l * 3 * 1024**2
            bursts(
                [iter(range(w, w + 19660 * 64, 64))] + [kv(l, i, s) for i in range(4)]
            )
            for i, n in enumerate(lens):
                for h in (0, 1):
                    for b in (0, 64):
                        out.extend(
                            b"ST %d\n"
                            % (pages[l, i, h, (n + s) // 16] + (n + s) % 16 * 128 + b)
                        )
            bursts(
                [
                    iter(range(w + a * 64, w + b * 64, 64))
                    for a, b in ((19660, 34406), (34406, 49152))
                ]
            )
    return bytes(out)


def config(trace, policy):
    typ, mapper, cap = POLICY[policy]
    yaml = f"""Frontend:
  impl: LoadStoreTrace
  clock_ratio: 8
  path: {trace.name}
MemorySystem:
  impl: GenericDRAM
  clock_ratio: 1
  DRAM:
    impl: DDR4
    org:
      preset: DDR4_8Gb_x8
      channel: 4
      rank: 2
    timing:
      preset: DDR4_3200AA
  Controller:
    impl: Generic
    wr_low_watermark: 0.2
    wr_high_watermark: 0.8
    Scheduler:
      impl: FRFCFS
    RefreshManager:
      impl: AllBank
    RowPolicy:
      impl: {typ}
{f"      cap: {cap}" if cap else ""}
    plugins:
  AddrMapper:
    impl: {mapper}
"""
    return yaml


def run_one(trace, policy):
    yaml = config(trace, policy)
    cfg = trace.with_suffix("." + policy + ".yaml")
    cfg.write_text(yaml)
    r = subprocess.run(
        [str((V / "rb/ramulator2").resolve()), "-f", cfg.name],
        cwd=trace.parent,
        timeout=120,
        capture_output=True,
        text=True,
        check=True,
    )

    def metric(name):
        nums = re.findall(r"^\s*" + name + r": (\d+)\s*$", r.stdout, re.M)
        if len(nums) != 1:
            raise ValueError(name)
        return int(nums[0])

    return dict(
        cycles=metric("memory_system_cycles"),
        reads=metric("total_num_read_requests"),
        writes=metric("total_num_write_requests"),
        hits=sum(metric("row_hits_" + str(k)) for k in range(4)),
    )


def run():
    out = {}
    workload = itertools.chain(
        traces(V / "mcx/TestSuites/RegressionSuite.tar"),
        (("decode-" + str(seed), decode(seed), None) for seed in (413, 971)),
    )
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(3) as pool:
        p = Path(tmp) / "input.trace"
        for name, data, original in workload:
            p.write_bytes(data)
            reads, writes = data.count(b"LD "), data.count(b"ST ")
            if not original and (reads, writes) != (2912256, 1024):
                raise ValueError((reads, writes))
            rows = {}
            for _ in range(2):
                obs = dict(zip(POLICY, pool.map(lambda k: run_one(p, k), POLICY)))
                if rows and rows != obs:
                    raise ValueError("nondeterministic simulator")
                for item in obs.values():
                    if (item["reads"], item["writes"]) != (reads, writes) or item[
                        "cycles"
                    ] <= 0:
                        raise ValueError((name, item, reads, writes))
                rows = obs
            out[name] = dict(
                upstream=original,
                sha256=hashlib.sha256(data).hexdigest(),
                policies=rows,
                repeat=2,
            )
    return out


if __name__ == "__main__":
    import json

    print(json.dumps(run(), sort_keys=True, indent=2))
