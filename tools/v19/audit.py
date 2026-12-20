"""Falsification controls. These scores are properties of the graders, never model performance."""

from pathlib import Path

from v11.core import digest, encode, read, require, sha

from . import entry, score, tasks

PROGRAM = Path("tools/v19/reference.js")


def legacy():
    import bench7
    from v16 import engineering as old

    suites = old.suites()
    pred = {}
    for k, rows in suites.items():
        p = []
        for x, y, _ in rows:

            def key(t, k=k):
                return score.projection({**t, "kind": k})

            if k in ("ddr", "state"):
                predrow = [key(x)] * len(y)
            else:

                def fold(t, k=k):
                    return (
                        t["a"]
                        if k == "bank"
                        else (
                            t["family"],
                            t["org"],
                            t["preset"],
                            tuple(sorted(t["options"].items())),
                        )
                    )

                choices = {
                    tuple(label)
                    for item, label, _ in rows
                    if fold(item) != fold(x) and key(item) == key(x)
                }
                require(len(choices) == 1)
                predrow = list(choices.pop())
            p.append(predrow)
        pred[k] = p
    report = {k: r["passed_pairs"] for k, r in old.score(suites, pred).items()}
    circuits = bench7.export("circuits")
    report["circuit"] = bench7.grade(
        "circuits", {k: r["measurements"]["supply"] > 0 for k, r in circuits.items()}
    )["correct"]
    return report


def faulty(x):
    """One plausible implementation error per task. No knowledge of the label."""
    k = x["kind"]
    if k == "repair":
        x = dict(x, faults=[[a, b, 0] for a, b, _ in x["faults"]])
    if k == "screen":
        x = dict(x, sites=x["sites"][::-1])
    if k == "eco":
        x = dict(x, conflicts=[])
    if k == "chain":
        actual = x["prefix"]
        if len(actual) == 3:
            rd = (
                tasks.timing.schedule(x["family"], x["params"])["RDA"]
                + actual[1][1]
                - 256
            )
            x = dict(x, prefix=[*actual[:2], ["RDA", rd]])
    if k == "ddr":
        x = dict(x, ticks=[t + 1 for t in x["ticks"]])
    if k == "bank":
        x = dict(x, policy="fifo")
    if k == "state":
        return [True, 0, 0, 0, 0, 0, 0]
    if k == "circuit":
        return [x["measurements"]["supply"] > 0, 0]
    if k == "dv":
        x = dict(x, lies=0)
    return tasks.SOLVE[k](x)


def calibrate():
    result = {}
    for split in tasks.SPLITS:
        rows = entry.material(split)
        report = score.grade(rows, {r["id"]: faulty(r["x"]) for r in rows})
        result[split] = {
            k: {
                "pairs": r["pairs"],
                "broken_pairs": r["pairs"] - r["complete"],
                "false_pass": r["wrong_release"],
            }
            for k, r in report["metrics"].items()
        }
    return result


def archives(fetch=False):
    """Fetch only pinned source archives if explicitly requested. No test execution."""
    import assets
    from export import jobs

    for c in read("data/v2/repairs.json"):
        a = c["archive"]
        require(
            a["url"]
            == f"https://codeload.github.com/{c['repo']}/tar.gz/{c['revision']}"
            and a["path"] == "repos/" + c["id"] + ".tar.gz"
        )
        path = Path("vault/v2") / a["path"]
        if fetch and not path.exists():
            assets.fetch(path, a)
        require(assets.valid(path, a) and assets.normalized(path) == a["tree"])
    rows = jobs("repair14")
    return {
        "mode": "export only",
        "cases": len(rows),
        "prompt_sha256": sha(encode(rows)),
        "tree_matches": [True] * len(rows),
    }


def controls():
    from v4 import panel

    return dict(
        entry.control(),
        historical=legacy(),
        faults=calibrate(),
        admission140=panel.controls(),
    )


def reference():
    from . import panel

    rows = entry.material("challenge")
    a = panel.execute(rows, PROGRAM.read_text())
    result = score.grade(rows, a)
    require(all(r["complete"] == r["pairs"] for r in result["metrics"].values()))
    return dict(program=digest(PROGRAM), answer_sha256=sha(encode(a)), **result)


def gaps(rows):
    report = score.grade(rows, {r["id"]: faulty(r["x"]) for r in rows})["metrics"]
    return [
        k
        for k in tasks.ALL
        if k not in report or report[k]["pairs"] == report[k]["complete"]
    ]


def freeze(root):
    import secrets

    from v6.seal import private

    from . import panel

    root = private(root)
    require(not root.stat().st_mode & 0o077 and not list(root.iterdir()))
    for attempt in range(1, 33):
        seed = secrets.randbits(128)
        rows = tasks.make(seed, "challenge")
        if gaps(rows):
            continue
        for k in tasks.ENGINEERING:
            a = score.attack([r for r in rows if r["x"]["kind"] == k])
            require(
                not a["opposite_pairs_solvable"]
                and a["key_ceiling"] * 2 == a["n"]
                and a["stable"]
            )
        plan = panel.freeze(root, seed)
        require(sha(encode({"seed": seed, "rows": rows})) == plan["hidden"])
        return {
            "plan": digest(root / "plan.json"),
            "contract": plan["contract"],
            "attempt": attempt,
            "verifier": digest(Path(__file__)),
            "rankable": False,
        }
    raise ValueError("No adequate packet within fixed draw budget")
