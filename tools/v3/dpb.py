"""Mount four external packs and engineering diagnostics in a copy of DRAM-ProBench."""

import sys, shutil, json
from pathlib import Path
from v3.engine import read, save
from v3.bridge import crosswalk
from v3.sources import LOCK
from v3.native import unique

VENDOR = Path("vendor/dpb022")
PACKS = [
    (
        "drambench",
        "d03 d10",
        "Q D",
        "public-proxy",
        "DDR3 local trace questions, no JEDEC compliance claim",
        "petri",
        8,
    ),
    (
        "siliconbench",
        "d03 d04",
        "D E",
        "public-proxy",
        "General digital design, only one local RTL task",
        "siliconbench",
        94,
    ),
    (
        "semiconductor-agent",
        "d05 d06 d08 d09",
        "D E X",
        "contract-ready",
        "Mixed domain agents, requires original software profiles and independent verifier",
        "semiconductor_agent",
        197,
    ),
    (
        "iclayout-bench",
        "d02 d04",
        "E",
        "contract-ready",
        "Four public PDKs, no DRAM production signoff",
        "iclayout",
        92,
    ),
    (
        "engineering-workflows",
        "d03 d04 d06 d08 d09",
        "E D X",
        "public-proxy",
        "Diagnostic controls and synthetic manufacturing decisions only",
        "engineering",
        11,
    ),
]


def integrate(dest, src=VENDOR):
    dest = Path(dest).resolve()
    src = Path(src).resolve()
    if dest.exists() or dest.is_relative_to(src):
        raise ValueError("new destination required, outside source")
    sys.path.insert(0, str(VENDOR.resolve()))
    from dramprobench.project_validation import validate_project_files
    from dramprobench.grading import grade_case

    if not validate_project_files(src)["valid"]:
        raise ValueError("project version or gate policy mismatch")
    # A full project copy is local only. A minimal patch uses just the MIT validation package.
    shutil.copytree(
        src,
        dest,
        symlinks=True,
        ignore=shutil.ignore_patterns(".git", ".venv", "__pycache__", ".env*", "runs"),
    )
    task = "tasks/external/taskpacks.json"
    reg = "external/registry.json"
    ef = "evalforge/suite-manifest.json"
    for f in (task, reg, ef):
        if (dest / f).resolve() != dest / f:
            raise ValueError("registry cannot be a symlink")
    a, b, c = (read(dest / f) for f in (task, reg, ef))
    if c["version"] != "0.2.2":
        raise ValueError("unsupported version")
    for key, domains, caps, maturity, limitation, source, n in PACKS:
        name = "dram-bench-v3-" + key
        a["taskpacks"].append(
            dict(
                id=name,
                domains=domains.split(),
                capabilities=caps.split(),
                tools=[source],
                maturity=maturity,
                realism_caps={
                    "public_tasks": "R2" if maturity == "public-proxy" else "R1"
                },
                limitation=limitation,
                external_dependency=True,
                evidence={
                    "catalog": "external/engineering-map.json",
                    "eligible_for_benchmark_gold": False,
                },
            )
        )
        c["profiles"][name] = dict(
            provider="dram-bench-0.3",
            expected_cases=n,
            leaderboard_eligible=False,
            taskpack=name,
            source=source,
        )
        if source == "engineering":
            continue
        resource = (
            read("data/extensions.json")[0]
            if source == "petri"
            else LOCK["git"][
                dict(iclayout="ic", semiconductor_agent="mi", siliconbench="si")[source]
            ]
        )
        b["bundles"].append(
            dict(
                id=name,
                download_mode="git-lock",
                resources=[
                    dict(
                        name=key,
                        url=resource["url"],
                        revision=resource["revision"],
                        sha256=resource["sha256"],
                        license="See upstream and per-task license",
                        redistribute=False,
                    )
                ],
            )
        )
    for f, v in zip((task, reg, ef), (a, b, c)):
        save(dest / f, v)
    save(dest / "external/engineering-map.json", crosswalk())
    save(dest / "external/engineering-sources.json", LOCK)
    check = validate_project_files(dest)
    if not check["valid"]:
        raise ValueError(check["errors"])
    dev = src / "datasets/public-dev/cases.jsonl"

    def lines(f):
        return list(map(json.loads, f.read_text().splitlines()))

    cases = (
        lines(dev)
        if dev.exists()
        else [
            dict(
                task_id=x["id"],
                family=x["family"],
                domain=x["id"].split("-")[1],
                capability=x["capability"],
                expected=x["gold"],
                grader=x["check"],
                safety={"critical_if_wrong": x["critical"]},
            )
            for x in lines(Path("data/dram72.jsonl"))
        ]
    )
    ans = unique(lines(Path("results/v2/answers/dram72.jsonl")), "id")
    original = {
        i["id"]: i["state"] == "pass" for i in read("results/v2/dram72.json")["items"]
    }
    recomputed = {
        v["task_id"]: grade_case(v, ans[v["task_id"]]["output"])["passed"]
        for v in cases
    }
    if original != recomputed or len(recomputed) != 72:
        raise ValueError("native public-dev mismatch")
    return dict(
        benchmark_version=check["benchmark_version"],
        project_valid=True,
        added_packs=len(PACKS),
        added_bundles=4,
        public_dev=len(recomputed),
        passed=sum(recomputed.values()),
        official_eligible=False,
        full_dev_input=dev.exists(),
    )
