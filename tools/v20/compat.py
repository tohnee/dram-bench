"""Supplementary host execution for non-commercial Compose tasks rejected by Harbor.

Only the orchestration is translated. A local result never replaces missing Docker
evidence in the primary register. Never build an image or join a license network.
"""

import json
from copy import deepcopy

from . import native
from .source import DATA, bank, load, need, nv, seal


def translate(row, heavy):
    nv()
    import yaml

    clone = deepcopy(row)
    files = clone["harness"].get("files", clone["harness"])
    spec = yaml.safe_load(files["docker-compose.yml"])
    services = spec["services"]
    if heavy:
        need(
            list(services) == ["xrun"]
            and spec["networks"]["licnetwork"]["external"] is True
        )
        del spec["networks"]
        need(services["xrun"].pop("networks") == ["licnetwork"])
        need(
            services["xrun"]["image"] == "__OSS_SIM_IMAGE__"
            and "iverilog" in services["xrun"]["command"]
        )
    else:
        need(
            set(services) == {"synth", "sanity"}
            and services["synth"].pop("build") == {"dockerfile": "src/Dockerfile.synth"}
        )
        need(
            services["sanity"]["image"] == "__OSS_SIM_IMAGE__"
            and "yosys" in files["src/synth.py"]
        )
        services["synth"]["image"] = "__OSS_SIM_IMAGE__"
    files["docker-compose.yml"] = yaml.safe_dump(spec)
    return clone


def diagnostic(card, w, answer=None):
    heavy = card[0] == "heavy"
    h, _, _ = nv()
    ported = translate(card[2], heavy)
    base = h.convert_task(ported, w / "task", "no_commercial")
    code = base / "environment/workspace/code"
    test = base / "tests"
    # The upstream verifier remaps argv for host runs but not paths inside scripts.
    if not heavy:
        for p in (test / "src").rglob("*"):
            if p.is_file() and p.suffix in (".py", ".tcl"):
                p.write_text(
                    p.read_text()
                    .replace(h.CODE_ROOT, str(code))
                    .replace("/tests/src/", str(test / "src") + "/")
                )
    r = native.execute_cvdp(card, w, answer, base)
    path = w / "logs/commands.jsonl"
    commands = (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.exists()
        else []
    )
    need(len(commands) == (1 if heavy else 2), "service not attempted")
    return r | {
        "mode": "host_compose_diagnostic",
        "plan": seal(load(test / h.PLAN_NAME)),
        "service_exits": [c["returncode"] for c in commands],
    }


def controls(out):
    import tempfile
    from pathlib import Path

    items = bank()
    with out.open("x") as f:
        for row in load(DATA / "catalog.json"):
            key = row["id"]
            if "unsupported" not in row or key.startswith("extension/"):
                continue
            with tempfile.TemporaryDirectory() as d:
                try:
                    r = diagnostic(items[key], Path(d).resolve())
                except native.Blocked as exc:
                    r = {"status": str(exc)}
                print(json.dumps(dict(id=key, **r)), file=f, flush=True)
                print(key, r["status"], r.get("service_exits"), flush=True)


def bundle_diagnostic(card, w, answer=None):
    """Export an unpopulated-submodule checkout from the locked public bundle only."""
    import shutil
    import subprocess
    import tarfile

    from .source import HEAVY, save

    h, _, _ = nv()
    x = card[2]
    ctx = x["context"]
    need(card[0] == "heavy" and ctx["repo"] == "cvdp_agentic_heavy_cva6_riscv_core")
    mirror = w / "mirror.git"
    env = native.machine(w) | {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_TERMINAL_PROMPT": "0",
    }

    def git(*args):
        return subprocess.check_output(
            ["git", *args], env=env, cwd=w, timeout=180, stderr=subprocess.PIPE
        )

    git(
        "clone",
        "--mirror",
        "--no-recurse-submodules",
        "--",
        HEAVY / (ctx["repo"] + ".bundle"),
        mirror,
    )
    commit = ctx["commit"]
    need(git("--git-dir", mirror, "cat-file", "-t", commit).strip() == b"commit")
    links = sum(
        t.startswith(b"160000 ")
        for t in git("--git-dir", mirror, "ls-tree", "-rz", commit).split(b"\0")
    )
    need(links > 0)
    base = w / "task"
    code = base / "environment/workspace/code"
    code.mkdir(parents=True)
    archive = w / "public.tar"
    git("--git-dir", mirror, "archive", "--format=tar", "--output", archive, commit)
    with tarfile.open(archive) as z:
        z.extractall(code, filter="data")
    test = base / "tests"
    for name in ("src", "rundir"):
        (test / "harness" / name).mkdir(parents=True)
    files = h._files(x["harness"], harness=True)
    native.apply_files(
        test / "harness",
        files,
        {k: v for k, v in files.items() if k != "docker-compose.yml"},
    )
    plan = h.extract_verifier_plan(files, heavy=True)
    save(test / h.PLAN_NAME, plan)
    shutil.copyfile(h.TEMPLATES_DIR / "heavy_verifier.py", test / "verifier.py")
    r = native.execute_cvdp(card, w, answer, base)
    commands = [
        json.loads(line)
        for line in (w / "logs/commands.jsonl").read_text().splitlines()
    ]
    need(len(commands) == len(plan["services"]))
    return r | {
        "mode": "host_unpopulated_gitlinks",
        "plan": seal(plan),
        "gitlinks": links,
        "service_exits": [c["returncode"] for c in commands],
    }


def gitlink_controls(out):
    import tempfile
    from pathlib import Path

    items = bank()
    with out.open("x") as f:
        for k, card in items.items():
            if k.startswith("verified/cvdp_agentic_heavy_cva6_riscv_core_"):
                with tempfile.TemporaryDirectory() as d:
                    try:
                        r = bundle_diagnostic(card, Path(d).resolve())
                    except native.Blocked as e:
                        r = {"status": str(e)}
                    print(json.dumps(dict(id=k, **r)), file=f, flush=True)
                    print(k, r["status"], r.get("service_exits"), flush=True)


def timeout_controls(out):
    """A separate 360 s diagnostic for the six initial 150 s starter timeouts."""
    import tempfile
    from concurrent.futures import ThreadPoolExecutor
    from pathlib import Path

    items = bank()
    nv()

    def replay(k):
        with tempfile.TemporaryDirectory() as t:
            try:
                r = native.cvdp(items[k], Path(t).resolve(), seconds=360)
            except native.Blocked as e:
                r = {"status": str(e)}
            return dict(id=k, seconds_limit=360, **r)

    keys = [
        g + "/" + k
        for g in ("cvdp", "verified")
        for k in (
            "cvdp_agentic_phase_rotation_0019",
            "cvdp_copilot_gcd_0023",
            "cvdp_copilot_manchester_enc_0005",
        )
    ]
    with out.open("x") as f, ThreadPoolExecutor(3) as pool:
        for result in pool.map(replay, keys):
            print(json.dumps(result), file=f, flush=True)
            print(result["id"], result["status"], flush=True)
