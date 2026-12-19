"""Create a standalone inspection view from sanitized frozen records."""

import json
from pathlib import Path

from .evidence import R, read, verify


def render():
    summary = verify()
    view = []
    for name in ("pilot", "stress"):
        report = read(R / (name + ".json"))
        plan = read(R / (name + "-plan.json"))
        for i, key in enumerate(plan["order"], 1):
            v = report["records"][key]
            view.append(
                [
                    name,
                    i,
                    v["track"],
                    v["graded"]["correct"],
                    v["graded"]["total"],
                    v["usage"]["input_tokens"],
                    v["usage"]["output_tokens"],
                    v["seconds"],
                    v["receipt"],
                ]
            )
    data = json.dumps([summary, view], ensure_ascii=False, allow_nan=False).replace(
        "<", r"\u003c"
    )
    return (
        Path(__file__)
        .with_name("report.html")
        .read_text()
        .replace("__EVIDENCE__", data)
    )


if __name__ == "__main__":
    Path("web/v8.html").write_text(render())
