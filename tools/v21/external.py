"""Audit one generation per primary ID and one verifier status per version."""

import json
from collections import Counter, defaultdict

from v20 import panel
from v20.source import ROOT, bank, digest, load, need, seal, unique

from .caps import CAP_PLAN, legacy, sampled
from .evidence import read_first
from .plan import SLOTS, SYSTEM


def catalog():
    return {
        x["id"]: x
        for x in load(ROOT / "data/v20/catalog.json")
        if x["kind"] != "commercial"
    }


def snapshot(base, folder, extra):
    index = catalog()
    cards = bank()
    rows = [
        json.loads(s, object_pairs_hook=unique)
        for s in (folder / "ledger.jsonl").read_text().splitlines()
    ]
    need(len(rows) == 1619 and len({r["id"] for r in rows}) == len(rows))
    requests = {}
    for p in sorted((base / "deepseek").glob("*.request")):
        q = load(p)
        r = load(p.with_suffix(".response"))
        k = q["id"]
        need(
            k in index
            and p.stem == digest(k)
            and q["model"] == SLOTS["deepseek"]
            and q["instruction"] == digest(SYSTEM)
        )
        need(
            q["input"] == index[k]["input_hash"]
            and r["ticket"] == seal(q)
            and r["http"] == 200
        )
        msg = (
            load(base / "engineering" / (p.stem + ".json"))["text"]
            if q["limit"] == 20000
            else panel.question(cards[k])
        )
        need(
            digest(msg) == q["prompt"]
            and digest(legacy(msg, q["limit"])) == r["payload"]
        )
        u = r["usage"]
        need(
            r["tokens"]
            == u["total_tokens"]
            == u["prompt_tokens"] + u["completion_tokens"]
        )
        requests[k] = {
            "id": k,
            "limit": q["limit"],
            "input": u["prompt_tokens"],
            "output": u["completion_tokens"],
            "http": r["http"],
            "finish": r["finish"],
            "nonempty": bool(r["text"].strip()),
            "seconds": r["seconds"],
            "prompt": q["prompt"],
            "receipt": seal(q),
            "response": seal(r),
            "answer": digest(r["text"]),
            "kind": index[k]["kind"],
            "wire": r["reply_model"],
        }
    versions = {}
    for row in rows:
        k = row["id"]
        if k not in index:
            continue
        m = row["models"]["deepseek"]
        source = row["source_id"]
        q = requests[source]
        need(
            m["id"] == k
            and m["source_id"] == source
            and m["prompt"] == q["prompt"]
            and m["receipt"] == q["receipt"]
            and m["response"] == q["response"]
            and m["harness"] == index[k]["harness"]
            and m["finish"] == q["finish"]
        )
        if m["submitted"]:
            need(m["answer"] == q["answer"])
        z = {
            "id": k,
            "source": source,
            "status": m["status"],
            "eligible": row["control"]["eligible"],
            "evidence": seal(m),
        }
        if "previous" in m:
            z["previous"] = m["previous"]["status"]
        for name in ("passed", "rouge2", "value", "dual_pass"):
            if name in m and m[name] is not None:
                z[name] = m[name]
        new = extra / (digest(k) + ".json")
        if new.exists():
            t = load(new)
            need(
                t["id"] == k
                and t["answer"] == q["answer"]
                and t["receipt"] == q["receipt"]
                and t["harness"] == m["harness"]
            )
            need(
                t["initial"]
                == seal(load(ROOT / "runs/external/grades/deepseek" / new.name))
            )
            z["extended"] = {
                a: t[a]
                for a in ("status", "limit", "elapsed", "passed", "log_hash")
                if a in t
            }
            if t["status"] == "verdict":
                if m["status"] == "verdict":
                    need(t["passed"] == m["passed"])
                else:
                    need(m["status"] == "timeout")
                    z.update(previous=m["status"], status="verdict", passed=t["passed"])
        versions[k] = z
    return [requests[k] for k in sorted(requests)], [
        versions[k] for k in sorted(versions)
    ]


def verify(old, versions):
    cat = catalog()
    twins = load(ROOT / "data/v20/twins.json")
    mapping = {"verified/" + k.split("/", 1)[1]: k for k in twins}
    need(len(old) == 1115 and len(versions) == len(cat) == 1339)
    need(
        {r["id"] for r in old} == set(cat) - set(mapping)
        and {r["id"] for r in versions} == set(cat)
    )
    need(len({r["receipt"] for r in old}) == len(old))
    by_id = {}

    def group(rows):
        cuts = [r for r in rows if r["finish"] == "length"]
        return {
            "n": len(rows),
            "cut": len(cuts),
            "empty": sum(not r["nonempty"] for r in cuts),
            "partial": sum(r["nonempty"] for r in cuts),
            "longest_seconds": max((r["seconds"] for r in cuts), default=None),
            "max_input": max((r["input"] for r in cuts), default=None),
            "max_total": max((r["input"] + r["output"] for r in cuts), default=None),
        }

    for r in old:
        k = r["id"]
        need(
            r["wire"] == "deepseek-flash"
            and r["kind"] == cat[k]["kind"]
            and r["http"] == 200
        )
        need(
            r["limit"] in (4096, 12288, 20000)
            and 0 < r["input"]
            and 0 < r["output"] <= r["limit"]
        )
        need(0 <= r["seconds"] <= 240 and r["input"] + r["output"] <= 64000)
        need(
            (r["finish"] == "length" and r["output"] == r["limit"])
            or (r["finish"] == "stop" and r["nonempty"])
        )
        by_id[k] = r
    for v in versions:
        k = v["id"]
        need(v["source"] == mapping.get(k, k))
        source = by_id[v["source"]]
        need((source["finish"] == "length") == (v["status"] == "incomplete"))
        need(
            v["status"]
            in {
                "incomplete",
                "verdict",
                "metric",
                "invalid_output",
                "timeout",
                "native_compose_required",
                "repository_unsupported",
                "environment_error",
            }
        )
        need((v["status"] == "verdict") == (type(v.get("passed")) == bool))
        if v["status"] == "metric":
            need(all(0 <= v[n] <= 1 for n in ("value", "rouge2")))

    def counts(rows):
        good = [v for v in rows if v["status"] == "verdict" and v["eligible"]]
        return {
            "n": len(rows),
            "status": dict(Counter(v["status"] for v in rows)),
            "eligible_binary": len(good),
            "eligible_pass": sum(v["passed"] for v in good),
        }

    return {
        "generation": group(old),
        "limits": {
            str(l): group([r for r in old if r["limit"] == l])
            for l in (4096, 12288, 20000)
        },
        "kind": {
            k: group([r for r in old if r["kind"] == k])
            for k in sorted({r["kind"] for r in old})
        },
        "versions": counts(versions),
        "primary_versions": counts([r for r in versions if r["id"] == r["source"]]),
        "scope": {
            k: counts([r for r in versions if r["id"].startswith(k + "/")])
            for k in ("silicon", "cvdp", "verified", "extension")
        },
        "unresolved": [
            r["id"]
            for r in versions
            if r["status"] not in ("verdict", "metric", "incomplete", "invalid_output")
        ],
    }


def pack_caps(home, grades):
    policy = load(CAP_PLAN)
    for i, row in enumerate(policy["rows"]):
        for arm in ("base", "wide"):
            key = f"{i:02}-{arm}"
            q, r, _ = read_first(home / "caps", key, policy, "deepseek")
            need(
                row["prompt"] == q["prompt"]
                and r["http"] == 200
                and r["reply_model"] == "deepseek-flash"
            )
            out = dict(
                id=row["id"],
                arm=arm,
                limit=row[arm],
                prompt=q["prompt"],
                receipt=seal(q),
                response=seal(r),
                http=r["http"],
                finish=r["finish"],
                seconds=r["seconds"],
                nonempty=bool(r["text"].strip()),
                **r["usage"],
            )
            if r["status"] == "ok":
                g = load(grades / (key + ".json"))
                need(
                    g["id"] == row["id"]
                    and g["answer"] == digest(r["text"])
                    and g["receipt"] == seal(q)
                    and g["response"] == seal(r)
                )
                out["evaluation"] = g
            yield out


def caps_report(old, rows):
    plan = sampled(old)
    need(plan == load(CAP_PLAN) and len(rows) == 2 * len(plan["rows"]) == 48)
    need(len({x["receipt"] for x in rows}) == 48)
    groups = defaultdict(dict)
    for i, x in enumerate(rows):
        a = plan["rows"][i // 2]
        arm = ("base", "wide")[i % 2]
        need(
            x["id"] == a["id"]
            and x["prompt"] == a["prompt"]
            and x["arm"] == arm
            and x["limit"] == a[arm]
        )
        need(
            x["http"] == 200
            and 0 <= x["seconds"] <= 240
            and 0
            < x["total_tokens"]
            == x["prompt_tokens"] + x["completion_tokens"]
            <= 64000
        )
        need(0 <= x["reasoning_tokens"] <= x["completion_tokens"] <= x["limit"])
        ok = x["finish"] == "stop" and x["nonempty"]
        need(ok == ("evaluation" in x))
        if ok:
            g = x["evaluation"]
            need(
                g["receipt"] == x["receipt"]
                and g["response"] == x["response"]
                and g["id"] == x["id"]
            )
        else:
            need(x["finish"] == "length" and x["completion_tokens"] == x["limit"])
        groups[x["id"]][arm] = ok

    def stats(sub):
        failed = [r for r in sub if r["finish"] == "length"]
        gs = [r["evaluation"] for r in sub if "evaluation" in r]
        return {
            "n": len(sub),
            "stop": len(gs),
            "length": len(failed),
            "only_reasoning": sum(
                r["completion_tokens"] == r["reasoning_tokens"] for r in failed
            ),
            "empty": sum(not r["nonempty"] for r in failed),
            "grades": dict(Counter(x["status"] for x in gs)),
            "binary_pass": sum(x.get("passed") is True for x in gs),
            "qa_dual": sum(x.get("dual_pass") is True for x in gs),
        }

    return {
        "arms": {
            arm: stats([r for r in rows if r["arm"] == arm]) for arm in ("base", "wide")
        },
        "by_cap": {
            str(x): {
                a: stats(
                    [
                        r
                        for r in rows
                        if r["arm"] == a and plan["rows"][i // 2]["base"] == x
                    ]
                )
                for a in ("base", "wide")
            }
            for x in (4096, 12288, 20000)
        },
        "extra": sum(y["wide"] and not y["base"] for y in groups.values()),
        "lost": sum(y["base"] and not y["wide"] for y in groups.values()),
    }
