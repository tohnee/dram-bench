"""B067-inspired local experiment. Separate binary, all reads, 1:1 clocks, drain to final callback."""

from pathlib import Path
import json, re, statistics as st, shutil, subprocess, tempfile
from v9.controller import V, config, traces
from v6.seal import require, sha, encode
from v9.fab import regression


def build():
    source = V / "reads"
    shutil.copytree(
        V / "ramulator2", source, ignore=shutil.ignore_patterns("*.dylib", "*.so")
    )
    f = source / "src/frontend/impl/memory_trace/loadstore_trace.cpp"
    s = f.read_text()
    start = s.index("    void tick()")
    end = s.index("  private:", start)
    s = s[:start] + """    size_t done = 0, tick_count = 0;
    void tick() override {
      ++tick_count;
      if (m_trace_count == m_trace_length) return;
      const Trace& t = m_trace[m_trace_count];
      Request req(t.addr, Request::Type::Read, 0, [this, id=m_trace_count](Request& r) {
        ++done;
        std::cout << "V9 " << id << " " << r.arrive << " " << r.depart
                  << " " << tick_count << std::endl;
      });
      if (m_memory_system->send(req)) ++m_trace_count;
    }
  """ + s[end:]
    require(s.count("return m_trace_count >= m_trace_length;") == 1)
    f.write_text(
        "#include <iostream>\n"
        + s.replace(
            "return m_trace_count >= m_trace_length;", "return done == m_trace_length;"
        )
    )
    deps = {"YAML-CPP": "yaml", "ARGPARSE": "argparse", "SPDLOG": "spdlog"}
    flags = [
        f"-DFETCHCONTENT_SOURCE_DIR_{name}={(V/folder).resolve()}"
        for name, folder in deps.items()
    ]
    subprocess.run(
        [
            "cmake",
            "-S",
            "reads",
            "-B",
            "lb",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
            "-DCMAKE_CXX_FLAGS=-DFMT_CONSTEVAL=",
            *flags,
        ],
        cwd=V,
        check=True,
    )
    subprocess.run(["cmake", "--build", "lb", "-j4"], cwd=V, check=True)


def latency(trace, policy):
    cfg = trace.with_suffix(".yaml")
    cfg.write_text(config(trace, policy).replace("clock_ratio: 8", "clock_ratio: 1"))
    raw = subprocess.check_output(
        [str((V / "lb/ramulator2").resolve()), "-f", cfg.name],
        cwd=trace.parent,
        text=True,
        timeout=45,
    )
    points = sorted(
        tuple(map(int, line.split()[1:]))
        for line in raw.splitlines()
        if line.startswith("V9 ")
    )
    require(
        len(points) == 4096
        and all(i == k and 0 <= a < d <= t for k, (i, a, d, t) in enumerate(points))
    )
    require(
        int(re.search(r"memory_system_cycles: (\d+)", raw)[1])
        == max(t for i, a, d, t in points)
    )
    require(all(a[1] < b[1] for a, b in zip(points, points[1:])))
    return points


def run():
    info = json.load(open("data/v9/protocol.json"))["tasks"]["controller"]["info"]
    keys = info["dev"] + info["keys"][:12]
    obs = {}
    seen = set()
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "read.trace"
        for k, b, h in traces(V / "mcx/TestSuites/RegressionSuite.tar"):
            if k not in keys:
                continue
            data = b"".join(
                b"LD " + line[3:] + b"\n" for line in b.splitlines()[48000:52096]
            )
            digest = sha(data)
            if digest in seen:
                raise ValueError("aliased windows after read conversion: " + k)
            seen.add(digest)
            p.write_bytes(data)
            rec = {"window": digest}
            for policy in ("base", "open_xor"):
                pts = latency(p, policy)
                require(latency(p, policy) == pts)
                y = [t - a for i, a, d, t in pts]
                # Causal proxy. Only values of requests already retired by admission are observable.
                history = iter(sorted((t, t - a) for i, a, d, t in pts))
                retired = next(history, None)
                last = 64
                pred = []
                for _, a, _, _ in pts:
                    while retired and retired[0] <= a:
                        last = retired[1]
                        retired = next(history, None)
                    pred.append(last)
                rec[policy] = dict(
                    n=len(y),
                    mean=st.mean(y),
                    max=max(y),
                    drained=max(t for i, a, d, t in pts),
                    callbacks_late=sum(t > d for i, a, d, t in pts),
                    record_sha256=sha(encode(pts)),
                    last_completed=regression(y, pred),
                    constant64=regression(y, [64] * len(y)),
                )
            obs[k] = rec
    require(set(obs) == set(keys))
    return obs


if __name__ == "__main__":
    import argparse

    p = argparse.ArgumentParser()
    p.add_argument("--build", action="store_true")
    if p.parse_args().build:
        build()
    else:
        print(json.dumps(run(), sort_keys=True, indent=2))
