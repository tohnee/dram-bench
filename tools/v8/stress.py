"""Follow-up after the pilot ceiling. Deliberately separate protocol, same runner and budget."""

import importlib.metadata
import secrets
import time
from pathlib import Path

from v6.seal import digest, encode, private, require, sha, valid

from . import blind, study, trial


def register(directory, items, pin, author, previous):
    require(all(valid(x) for x in (pin, author, previous)))
    require(
        len(items) == len(blind.TRACKS)
        and {v["track"] for v in items.values()} == set(blind.TRACKS)
    )
    require(len({r["family"] for r in items.values()}) == len(items))
    d = private(directory)
    order = list(items)
    secrets.SystemRandom().shuffle(order)
    tasks = {}
    for k, i in items.items():
        require(len(i["checks"]) == 48 and len(i["examples"]) == 2)
        tasks[k] = {
            "track": i["track"],
            "family_sha256": digest(i["family"]),
            "prompt_sha256": sha(blind.prompt(i).encode()),
        }
    plan = {
        "study": "private-stress-v1",
        "pilot_closure": previous,
        "created_ns": time.time_ns(),
        "bank": pin,
        "tasks": tasks,
        "order": order,
        "config": trial.BUDGET,
        "providers": {"OpenAI": trial.MODEL, **dict.fromkeys(study.ABSENT)},
        "client": study.subprocess.check_output(
            ["codex", "--version"], text=True
        ).strip(),
        "quickjs": importlib.metadata.version("quickjs"),
        "code": study.fingerprint(),
        "registration_sha256": sha(Path(__file__).read_bytes()),
        "author_lock": author,
        "primary": "first attempt, all public examples and all 48 hidden vectors; no retries",
        "missing_rule": "Not scheduled = missing; invalid session, timeout, over budget or partial = no delivery.",
        "eligibility": "subscription only, 20% headroom, no paid fallback",
        "automation": False,
        "production": False,
    }
    d.mkdir(mode=0o700)
    for k in order:
        blind.exclusive(d / (k + ".txt"), blind.prompt(items[k]).encode())
    blind.exclusive(d / "plan.json", encode(plan))
    return digest(plan)
