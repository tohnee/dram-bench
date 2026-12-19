"""B053. Port only complete, single-input width or spacing checks. No Ruby eval or model script execution."""

import collections
import json
import re
from decimal import Decimal

from v10.core import V, output, require, sha


def parse(s):
    if any(len(json.loads(s[k])) != 1 for k in ("layers_json", "categories_json")):
        return
    code = [
        line.strip()
        for line in s["gold_drc"].splitlines()
        if line.strip() and not line.strip().startswith(("#", "report(", "source("))
    ]
    if len(code) != 2:
        return
    source = re.fullmatch(r"(\w+)\s*=\s*input\((\d+),\s*(\d+)\)", code[0])
    rule = re.fullmatch(
        r"(\w+)\.(width|space)\((\d+(?:\.\d+)?)\.um\)\.output\(.*\)", code[1]
    )
    if source and rule and source[1] == rule[1]:
        return int(source[2]), int(source[3]), rule[2], Decimal(rule[3])


def violation(region, op, d):
    require(d > 0 and op in ("width", "space"))
    return int(
        not (
            region.width_check(d) if op == "width" else region.space_check(d)
        ).is_empty()
    )


def probe(op, width):
    import klayout.db as db

    masks = []
    for d in range(width - 1, width + 2):
        b = width * 5
        region = db.Region(db.Box(0, 0, d if op == "width" else b, b))
        if op == "space":
            region.insert(db.Box(b + d, 0, 2 * b + d, b))
        masks.append([violation(region, op, width + delta) for delta in (0, -1, 1)])
    require(masks == [[1, 0, 1], [0, 0, 1], [0, 0, 0]])
    return masks


def replay():
    import klayout.db as db
    import pyarrow.parquet as pq

    tasks = pq.read_table(V / "tasks.parquet").to_pylist()
    cases = pq.read_table(V / "testcases.parquet").to_pylist()
    grouped = collections.defaultdict(list)
    for g in cases:
        require(sha(g["gds"]) == g["gds_sha256"])
        grouped[g["problem_id"]].append(g)
    detail = {}
    for s in tasks:
        rule = parse(s)
        if not rule:
            continue
        lay, dt, op, value = rule
        k = s["problem_id"]
        original = grouped[k]
        require(original and len(original) == s["testcase_count"])
        gold = []
        observations = []
        for x in original:
            l = db.Layout()
            l.read_bytes(x["gds"])
            num = l.find_layer(lay, dt)
            require(num is not None and l.top_cell() is not None)
            shapes = db.Region(l.top_cell().begin_shapes_rec(num)).merged()
            threshold = value / Decimal(str(l.dbu))
            require(threshold == int(threshold))
            obs = [
                violation(shapes, op, int(threshold) + delta) for delta in (0, -1, 1)
            ]
            observations.append(obs)
            gold.append(int(x["label"]))
        hits = sum(t == o[0] for t, o in zip(gold, observations))
        eligible = hits == len(gold) and set(gold) == {0, 1}
        row = dict(
            op=op, cases=len(gold), hits=hits, eligible=eligible, positive=sum(gold)
        )
        if eligible:
            probe(op, int(threshold))
            row.update(
                minus=any(z[1] != z[0] for z in observations),
                plus=any(z[2] != z[0] for z in observations),
            )
        detail[k] = row
    clean = [v for v in detail.values() if v["eligible"]]
    return dict(
        upstream_rules=len(tasks),
        upstream_layouts=len(cases),
        matched_rules=len(detail),
        raw_n=sum(v["cases"] for v in detail.values()),
        raw_hits=sum(v["hits"] for v in detail.values()),
        clean_rules=len(clean),
        clean_cases=sum(v["cases"] for v in clean),
        original_kills=sum(int(v["minus"]) + int(v["plus"]) for v in clean),
        mutants=len(clean) * 2,
        additional_local_geometries=len(clean) * 3,
        augmented_kills=len(clean) * 2,
        details=detail,
    )


if __name__ == "__main__":
    output(replay())
