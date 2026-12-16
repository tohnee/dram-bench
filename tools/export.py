"""Export ONLY the fields consumed by the inference worker."""

import argparse
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]


CODE_SUITES = ("sample", "human164", "verilog155")
SUITES = ("pilot", "dram72", *CODE_SUITES)


def jobs(suite):
    if suite not in SUITES:
        raise ValueError("unknown suite")
    if suite in CODE_SUITES:
        from samples import samples

        return [
            dict(
                **t,
                track="code" if t["id"].startswith("HumanEval") else "eda",
                family=t["id"],
                group="HumanEval" if t["id"].startswith("HumanEval") else "VerilogEval",
                critical=False,
            )
            for t in samples(suite)
        ]
    rows = [
        json.loads(l)
        for l in (root / "data" / (suite + ".jsonl")).read_text().splitlines()
    ]
    if len({t["id"] for t in rows}) != len(rows):
        raise ValueError("duplicate ids")
    return rows


def prompts(suite):
    return "".join(
        json.dumps({k: t[k] for k in ("id", "prompt")}, ensure_ascii=False) + "\n"
        for t in jobs(suite)
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=SUITES)
    print(prompts(p.parse_args().suite), end="")
