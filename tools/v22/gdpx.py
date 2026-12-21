"""Audit one manually supplied aggregate. No network, task runner or leaderboard."""

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from v20.source import digest, load, need, unique

DATA = Path("data/v22")


def reference():
    spec = load(DATA / "gdpx.json")
    partners = spec["partners"]
    need(
        {k: p["tasks"] for k, p in partners.items()}
        == {"aria": 10, "arcverex": 10, "ergodex": 14},
        "review new task inventory",
    )
    need(
        spec["id"] == "B001"
        and spec["version"] == "1.0"
        and spec["domain"] == "chip-design"
        and spec["attribution"] == "GDPx by SemiAnalysis"
    )
    need(
        all(
            p["example"].startswith("https://gdpx.semianalysis.com/rollouts/")
            for p in partners.values()
        )
    )
    need(len({p["example"] for p in partners.values()}) == 3)
    need(
        spec["available_locally"]
        == dict.fromkeys(
            (
                "authorized_task_bundle",
                "frozen_environment",
                "hidden_tests",
                "official_grader",
                "official_execution_receipts",
            ),
            False,
        ),
        "new assets require a separate review",
    )
    return {
        **spec,
        "listed_tasks": sum(p["tasks"] for p in partners.values()),
        "public_examples": len(partners),
        "local_runs": 0,
        "local_score": None,
        "native_available": False,
        "mode": "external_reference",
    }


def fields(obj, names):
    need(
        type(obj) is dict and obj.keys() == set(names.split()),
        "expected fields: " + names,
    )


def reconcile(raw):
    """Check consistency, never assert the identity or authenticity of the source."""
    spec = reference()
    need(0 < len(raw) <= 65536, "expected a single small UTF-8 record")
    x = json.loads(
        raw.decode("utf-8"),
        object_pairs_hook=unique,
        parse_float=Decimal,
        parse_constant=lambda v: need(False, v),
    )
    fields(x, "origin version domain metric unit updatedAt model results")
    need(x["origin"] in ("synthetic_example", "external_reference"))
    need(x["domain"] == spec["domain"] and x["version"] == spec["version"])
    need(
        x["metric"] == "score" and x["unit"] == "percent", "use default score, 0 to 100"
    )
    stamp = x["updatedAt"]
    need(isinstance(stamp, str) and date.fromisoformat(stamp).isoformat() == stamp)
    model = x["model"]
    fields(model, "id harness reasoning")
    need(all(type(v) is str and v.strip() and v.isprintable() for v in model.values()))
    expected = spec["partners"]
    need(type(x["results"]) is list and len(x["results"]) == len(expected))
    scores = {}
    for row in x["results"]:
        fields(row, "modelId partnerId tasks tasksScored score")
        key, value = row["partnerId"], row["score"]
        need(
            row["modelId"] == model["id"]
            and isinstance(key, str)
            and key in expected
            and key not in scores,
            "duplicate or mismatched partner/model",
        )
        need(
            all(
                type(row[k]) is int and row[k] == expected[key]["tasks"]
                for k in ("tasks", "tasksScored")
            ),
            "incomplete denominator",
        )
        need(
            type(value) in (int, Decimal) and 0 <= value <= 100, "invalid partner score"
        )
        scores[key] = Decimal(value)
    mean = sum(scores.values()) / len(expected)
    return {
        **{k: v for k, v in x.items() if k != "results"},
        "source_authenticated": False,
        "input_sha256": digest(raw),
        "attribution": spec["attribution"],
        "reference_url": spec["sources"]["leaderboard"],
        "terms": spec["terms"],
        "weights": "1/3 per partner",
        "input_percent": {k: str(v) for k, v in scores.items()},
        "partner_mean_percent": str(
            mean.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        ),
        "local_runs": 0,
        "local_score": None,
        "rankable": False,
    }
