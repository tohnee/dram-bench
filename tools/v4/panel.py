"""Public DRAM paired diagnostics. Never use for a production release decision."""

import json, hashlib, secrets, hmac
from collections import Counter, defaultdict
from pathlib import Path
from . import memory, metrology, latency, charge

SEED = 20261217
VERSION = "dram-diagnostic-0.4.0"
GROUPS = [("device", memory), ("fab", metrology), ("lab", latency), ("lab", charge)]


def encode(x):
    return json.dumps(
        x, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def digest(x):
    return hashlib.sha256(encode(x)).hexdigest()


def check(x, msg):
    if not x:
        raise ValueError(msg)


def unique(rows):
    d = dict(rows)
    check(len(rows) == len(d), "duplicate key")
    return d


def strict(raw):
    obj = json.loads(raw, object_pairs_hook=unique)
    encode(obj)
    return obj


def read(p):
    return strict(Path(p).read_bytes())


def save(p, value):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("x") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=1)
        f.write("\n")


def collect(seed):
    check(type(seed) == int and 0 <= seed < 2**64, "bad seed")
    items = {}
    paired = defaultdict(list)
    seen = set()
    for batch, m in GROUPS:
        for x in m.cases(seed):
            cid = x["id"]
            check(cid not in items and x["prompt"] not in seen, "duplicate item")
            items[cid] = (batch, m, x)
            paired[x["cluster"]].append(cid)
            seen.add(x["prompt"])
    check(len(items) == 140 and len(paired) == 70, "expected 70 diagnostic pairs")
    for ids in paired.values():
        check(
            len(ids) == 2 and len({items[i][2]["family"] for i in ids}) == 1,
            "invalid cluster",
        )
    return items, paired


def freeze(seed, nonce):
    items, pairs = collect(seed)

    def token(k):
        return hmac.digest(bytes.fromhex(nonce), k.encode(), "sha256").hex()

    packets = defaultdict(list)
    key = {}
    for cluster, ids in sorted(pairs.items()):
        for side, cid in zip("AB", sorted(ids, key=token)):
            group, _, x = items[cid]
            label = token("q/" + cid)[:24]
            key[label] = cid
            packets[group + side].append(dict(id=label, prompt=x["prompt"]))
    packets = {
        k: sorted(v, key=lambda obj: obj["id"]) for k, v in sorted(packets.items())
    }
    check(len(key) == len(items), "id collision")
    lock = dict(
        version=VERSION,
        seed=seed,
        nonce=nonce,
        panel=digest([items[i][2] for i in sorted(items)]),
        keys=key,
        batches={k: digest(v) for k, v in packets.items()},
    )
    return lock, packets


def export(dest, seed=SEED):
    p = Path(dest)
    p.mkdir(parents=True, exist_ok=False)
    lock, packets = freeze(seed, secrets.token_hex(32))
    save(p / "private.json", lock)
    for k, v in packets.items():
        save(p / k / "tasks.json", v)
    return dict(
        manifest_sha256=digest(lock),
        panel=lock["panel"],
        batches={k: len(v) for k, v in packets.items()},
    )


def summary(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["family"]].append(r)
    out = []
    for fam, group in sorted(by.items()):
        pair = defaultdict(list)
        for r in group:
            pair[r["cluster"]].append(r["passed"])
        check(all(len(v) == 2 for v in pair.values()), "lost pair")
        out.append(
            dict(
                family=fam,
                items=len(group),
                passed=sum(x["passed"] for x in group),
                pairs=len(pair),
                both=sum(all(z) for z in pair.values()),
                one=sum(sum(z) == 1 for z in pair.values()),
                neither=sum(not any(z) for z in pair.values()),
                critical_flags=sum(x["critical"] for x in group),
                missing=sum(x["reason"] == "missing" for x in group),
            )
        )
    return out


def grade(folder, model, expected, archive=False):
    root = Path(folder)
    check(
        type(model) == str
        and model == model.strip()
        and 0 < len(model) <= 140
        and model.isprintable(),
        "invalid model",
    )
    lock = read(root / "private.json")
    check(digest(lock) == expected, "manifest changed after freeze")
    mirror, packets = freeze(lock["seed"], lock["nonce"])
    check(mirror == lock, "generator or packet assignment drift")
    items, _ = collect(lock["seed"])
    rows = []
    submissions = {}
    for name, packet in packets.items():
        if not archive:
            check(
                digest(read(root / name / "tasks.json")) == lock["batches"][name],
                "changed packet",
            )
        p = root / (name + ".json") if archive else root / name / "answers.json"
        check(
            p.is_file() and p.stat().st_size <= 2**20,
            "missing batch or oversized payload",
        )
        answers = read(p)
        check(
            type(answers) == dict and answers.keys() <= {t["id"] for t in packet},
            "unknown or cross-batch id",
        )
        submissions[name] = hashlib.sha256(p.read_bytes()).hexdigest()
        for obj in packet:
            uid = obj["id"]
            cid = lock["keys"][uid]
            _, m, x = items[cid]
            verdict = (
                m.grade(x, answers[uid])
                if uid in answers
                else dict(passed=False, critical=False, reason="missing")
            )
            check(
                not (verdict["passed"] and verdict["critical"]), "inconsistent judgment"
            )
            rows.append(
                dict(
                    id=cid,
                    family=x["family"],
                    cluster=x["cluster"],
                    batch=name,
                    submission_id=uid,
                    **verdict,
                )
            )
    return dict(
        protocol=VERSION,
        model=model,
        identity="operator label, no provider attestation",
        cohort="public",
        eligible_for_benchmark_gold=False,
        production_authorized=False,
        panel=lock["panel"],
        assignment=expected,
        submissions=submissions,
        summary=summary(rows),
        items=rows,
    )


def controls(seed=SEED):
    items, pairs = collect(seed)
    stats = defaultdict(Counter)
    answers = {}
    for cid, (_, m, case) in items.items():
        ref = m.reference(case)
        answers[cid] = ref
        st = stats[case["family"]]
        st["tasks"] += 1
        check(m.grade(case, ref)["passed"], "positive control " + cid)
        st["reference_passed"] += 1
        check(not m.grade(case, m.mutant(case))["passed"], "negative control " + cid)
        st["mutant_rejected"] += 1
        for malformed in (None, True, 1, "", [], {}, {"junk": 1}):
            check(not m.grade(case, malformed)["passed"], "invalid schema accepted")
            st["invalid_rejected"] += 1
        if m == memory:
            st["heuristic_passed"] += int(m.grade(case, m.baseline(case))["passed"])
    for ids in pairs.values():
        a, b = ids
        check(answers[a] != answers[b], "unchanged reference")
        for u, v in ((a, b), (b, a)):
            _, mod, case = items[u]
            st = stats[case["family"]]
            st["partner_answer_accepted"] += int(mod.grade(case, answers[v])["passed"])
    return dict(
        protocol=VERSION,
        seed=seed,
        families=dict(sorted(stats.items())),
        pairs=len(pairs),
        model_score=None,
    )


def overlay(path, root=None):
    from v3 import dpb

    p = Path(path).resolve()
    base = dpb.integrate(p, root or dpb.VENDOR)
    from dramprobench.project_validation import validate_project_files

    manifest = p / "evalforge/suite-manifest.json"
    packs = p / "tasks/external/taskpacks.json"
    ef = read(manifest)
    groups = read(packs)
    catalog = []
    cfg = {
        "memory_bira": (["d01", "d08"], ["D", "Q"]),
        "memory_ecc": (["d08", "d09"], ["D", "Q"]),
        "bitline_charge": (["d01", "d02"], ["Q"]),
        "sodimm_latency": (["d08", "d11"], ["D", "Q"]),
        "fab-genealogy": (["d06", "d09"], ["D", "X"]),
        "fab-retention": (["d06", "d08"], ["D", "Q"]),
    }
    for _, _, x in collect(SEED)[0].values():
        catalog.append(
            dict(
                id=x["id"],
                source_family=x["family"],
                pair=x["cluster"],
                prompt_sha256=digest(x["prompt"]),
                split="public-dev",
                eligible_for_benchmark_gold=False,
            )
        )
    for family, (domains, caps) in cfg.items():
        name = "dram-bench-v4-" + family
        groups["taskpacks"].append(
            dict(
                id=name,
                domains=domains,
                capabilities=caps,
                tools=["dramcheck"],
                maturity="public-proxy",
                realism_caps={"public_tasks": "R1"},
                limitation="Public paired controls only. No fab qualification.",
                external_dependency=False,
                evidence={
                    "catalog": "external/diagnostics-v4.json",
                    "eligible_for_benchmark_gold": False,
                },
            )
        )
        ef["profiles"][name] = dict(
            provider=VERSION,
            expected_cases=sum(i["source_family"] == family for i in catalog),
            leaderboard_eligible=False,
            taskpack=name,
            source=family,
        )
    dpb.save(manifest, ef)
    dpb.save(packs, groups)
    save(p / "external/diagnostics-v4.json", catalog)
    report = validate_project_files(p)
    check(report["valid"], report["errors"])
    return dict(
        previous=base,
        added_v4_packs=len(cfg),
        new_cases=len(catalog),
        validated=True,
        official_eligible=False,
    )


def evalforge(db, reports):
    from v3 import bridge

    cards = []
    for report in reports:
        check(
            report["assignment"] == reports[0]["assignment"],
            "use the same exact blind assignment",
        )
        check(
            not any(s["missing"] for s in report["summary"]),
            "missing answers cannot enter comparison",
        )
        for s in report["summary"]:
            fam = s["family"]
            cards.append(
                bridge._card(
                    report["model"],
                    VERSION,
                    fam,
                    {
                        r["id"]: int(r["passed"])
                        for r in report["items"]
                        if r["family"] == fam
                    },
                    report["assignment"],
                    "v4-regraded-public",
                )
            )
    return bridge.evalforge(db, cards)
