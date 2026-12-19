"""Rejudge published artifacts, never execute spreadsheet macros or vendor code."""

from collections import Counter, defaultdict
import re, operator, math
from v11.core import V, output, read, require, bounded

OPS = {
    "==": operator.eq,
    ">=": operator.ge,
    "<=": operator.le,
    ">": operator.gt,
    "<": operator.lt,
}
SPEC = r"(>=|<=|==|<|>)\s*([-+]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"


def judge(expr, v):
    [(op, t)] = re.findall(SPEC, expr)
    require(bounded(v, -1e100, 1e100))
    return OPS[op](v, float(t))


def analog():
    tasks = {}
    for f in sorted((V / "B082/tasks").glob("*/results/reference.json")):
        record = read(f)
        rows = record["metrics"]
        disputes = []
        exact = 0
        for r in rows:
            expr = r["spec"]
            [(op, t)] = re.findall(SPEC, expr)
            bound = float(t)
            bad = math.nextafter(bound, math.inf if op.startswith("<") else -math.inf)
            require(not judge(expr, bad))
            if judge(expr, r["measured_value"]) != (r["status"] == "pass"):
                disputes.append(r["id"])
            exact += r["measured_value"] == bound
        tasks[f.parents[1].name] = dict(
            metrics=len(rows), at_limit=exact, disputes=disputes
        )
    return dict(
        rows=tasks,
        metrics=sum(t["metrics"] for t in tasks.values()),
        negative_rejected=sum(t["metrics"] for t in tasks.values()),
        discrepancies=sum(len(t["disputes"]) for t in tasks.values()),
    )


def corners():
    base = V / "B086/benchmark/results"
    scores = defaultdict(Counter)
    by_task = defaultdict(Counter)
    causes = Counter()
    items = read(base / "corner_eval.json")
    for r in items:
        require(set(r["corners"]) == set("sf fs ff ss".split()))
        failed = []
        for name, z in r["corners"].items():
            require(type(z["pass"]) == bool and z["pass"] == (len(z["fails"]) == 0))
            if z["fails"]:
                failed.append(name)
            causes.update(z["fails"])
        require(r["all_corners"] == (not failed))
        for group in (scores[r["mode"]], by_task[r["task"]]):
            group.update(["tt_selected"])
            group.update(failed or ["all_pass"])
    return dict(
        by_mode=dict(scores),
        by_task=dict(by_task),
        violations=causes,
        tt_selected=len(items),
    )


def geometry(code):
    pat = r'\(sdegeo:create-(?:rectangle|cuboid)\s+\(position\s+([^)]+)\)\s+\(position\s+([^)]+)\)\s+"([^"]+)"'
    return [
        (m, tuple(map(float, p.split() + q.split())))
        for p, q, m in re.findall(pat, code)
    ]


def tcad():
    import openpyxl

    root = V / "B114/tcad"
    with (root / "QA_test/TCAD_QA_testset.xlsx").open("rb") as f:
        workbook = openpyxl.load_workbook(f, data_only=True, read_only=True)
        rows = list(workbook.active.values)
        workbook.close()
    actual = [r for r in rows if type(r[0]) == int]
    require(
        [r[0] for r in actual] == list(range(1, 265))
        and all(r[4] and r[5] for r in actual)
    )
    models = {}
    for i in range(6, 16):
        vals = Counter(r[i] for r in actual)
        require(vals.keys() <= {None, 1})
        models[rows[0][i]] = dict(
            marked=vals[1], blank=vals[None], sheet_total=rows[7][i + 13]
        )
    # Hand transcribed first required regions, before boolean and fillet operations.
    expected = {
        1: [("Silicon", (0, 0, 0, 1, 1, 0))],
        3: [
            ("Silicon", (0, -0.5, 0, 1.9, 0.5, 0)),
            ("SiO2", (0, -0.3, 0, 0.001, 0.3, 0)),
        ],
        4: [("Silicon", (0, 0, 0, 1, 0.183, 0)), ("SiO2", (0, 0, 0, 0, 0.084, 0))],
        5: [("Silicon", (0, 0, 0, 5, 5, 5)), ("Silver", (-1, 0, 0, 0, 5, 5))],
        6: [("Silicon", (0, 0, 0, 1, 0.187, 0)), ("SiO2", (0, 0, 0, 0, 0.084, 0))],
    }
    checks = {}
    for k, want in expected.items():
        p = root / "code_test" / str(k)
        require(p.with_suffix(".txt").stat().st_size > 100)
        code = p.with_suffix(".cmd").read_text()
        got = geometry(code)
        require(len(got) >= len(want))
        checks[str(k)] = dict(
            matches=[v == w for v, w in zip(got[: len(want)], want, strict=True)],
            altered_material_rejected=geometry(
                code.replace('"Silicon"', '"Silver"', 1)
            )[0]
            != want[0],
        )
    return dict(
        questions=len(actual),
        marks=models,
        disagree=[m for m, t in models.items() if t["marked"] != t["sheet_total"]],
        geometry=checks,
    )


def replay():
    return dict(B082=analog(), B086=corners(), B114=tcad())


if __name__ == "__main__":
    output(replay())
