"""Public recomputation and offline custody of unreleased artifacts."""

import base64
import json
import secrets
import tempfile
from pathlib import Path
from statistics import median

from v6.seal import digest, encode, private, read, require, sha, unique, valid

from . import blind, study, trial

R = Path("results/v8")
LABEL = b"DRAM Bench offline packet 0.8"


def validate(p, r, v, per_track):
    require(digest(p) == r["plan"] and p["bank"] == r["bank"] and valid(p["bank"]))
    require(p["author_lock"] == digest(v) and p["created_ns"] >= v["time_ns"])
    require(p["code"] == study.fingerprint() and p["config"] == trial.BUDGET)
    require(
        p["providers"] == {"OpenAI": trial.MODEL, **dict.fromkeys(study.ABSENT)}
        and r["model"] == trial.MODEL
    )
    require(not p["production"] and not p["automation"])
    rows = r["records"]
    require(set(rows) == set(p["order"]) == set(p["tasks"]))
    require(
        len(rows)
        == len(p["order"])
        == v["mechanisms"]
        == per_track * 6
        == len(v["mutations"])
    )
    require(all(len(x) == 2 and all(0 <= n < 48 for n in x) for x in v["mutations"]))
    require(digest({k: a["receipt"] for k, a in rows.items()}) == r["closure"])
    for i, a in rows.items():
        require(valid(a["receipt"]) and a["track"] == p["tasks"][i]["track"])
        require(0 < a["seconds"] <= trial.BUDGET["seconds"] and a["status"] == "ok")
        u = a["usage"]
        require(
            0 <= u["cached_input_tokens"] <= u["input_tokens"]
            and 0 <= u["reasoning_output_tokens"] <= u["output_tokens"]
        )
        require(u["input_tokens"] + u["output_tokens"] <= trial.BUDGET["tokens"])
        x = a["graded"]
        require(x["total"] == 48 and 0 <= x["correct"] <= 48)
        require(
            a["delivered"]
            == x["passed"]
            == (x["correct"] == 48 and x.get("examples") == 2)
        )
    out = trial.summarize({i: z["track"] for i, z in rows.items()}, {"OpenAI": rows})
    require(all(encode(r[k]) == encode(val) for k, val in out.items()))
    tracks = {}
    for t in blind.TRACKS:
        group = [a for a in rows.values() if a["track"] == t]
        require(len(group) == per_track)
        tracks[t] = {
            "passed": sum(x["delivered"] for x in group),
            "tasks": len(group),
            "vectors": sum(x["graded"]["correct"] for x in group),
        }
    return {
        "tracks": tracks,
        "planned": len(rows),
        "passed": sum(t["passed"] for t in tracks.values()),
        "hidden_pass": sum(t["vectors"] for t in tracks.values()),
        "hidden_total": len(rows) * 48,
        "p50": median(row["seconds"] for row in rows.values()),
        "tokens": {
            k: sum(row["usage"][k] for row in rows.values())
            for k in ("input_tokens", "output_tokens", "cached_input_tokens")
        },
    }


def check_resample(records, ids):
    details = records["replay"]
    require(set(details) == ids and records["spec"]["n"] == 256 and len(ids) == 24)
    for y in details.values():
        require(
            valid(y["vectors"])
            and y["n"] == y["oracle"] == 256
            and 0 <= y["matched"] <= 256
        )
    return {
        "n": sum(y["n"] for y in details.values()),
        "matched": sum(y["matched"] for y in details.values()),
    }


def verify():
    reports = {}
    families = []
    for name, n in [("pilot", 3), ("stress", 1)]:
        plan = read(R / (name + "-plan.json"))
        r = read(R / (name + ".json"))
        validation = read(R / (name + "-validation.json"))
        if name == "stress":
            require(plan["pilot_closure"] == read(R / "pilot.json")["closure"])
            require(
                plan["registration_sha256"]
                == sha(Path(__file__).with_name("stress.py").read_bytes())
            )
            require(
                validation["sweep"] == sha(Path("results/v7/sweep.json").read_bytes())
            )
        reports[name] = validate(plan, r, validation, n)
        families.extend(x["family_sha256"] for x in plan["tasks"].values())
    require(len(set(families)) == 24)
    reserve = read(R / "reserve.json")
    require(
        reserve["mechanisms"] == reserve["mutants_rejected"] == 12
        and reserve["hidden"] == 576
        and reserve["status"] == "never_dispatched"
    )
    require(reserve["control_min_detected_inputs"] >= 8)
    ids = set(read(R / "pilot.json")["records"]) | set(
        read(R / "stress.json")["records"]
    )
    reports["resample"] = check_resample(read(R / "resample.json"), ids)
    reports["reserve"] = 12
    reports["matched_families_across_providers"] = 0
    reports["enterprise_acceptance"] = "pending"
    return reports


def safe_name(name):
    require(
        name
        and not Path(name).is_absolute()
        and ".." not in Path(name).parts
        and str(Path(name)) == name
        and name != "."
    )


def lock_files(files, packet, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    packet, key = private(packet), private(key)
    require(files and packet != key and not packet.exists() and not key.exists())
    for name in files:
        safe_name(name)
    raw = encode({f: base64.b64encode(v).decode() for f, v in files.items()})
    secret = secrets.token_bytes(32)
    nonce = secrets.token_bytes(12)
    data = nonce + AESGCM(secret).encrypt(nonce, raw, LABEL)
    blind.exclusive(key, secret)
    blind.exclusive(packet, data)
    return sha(data)


def unpack(packet, key, pin):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    packet, key = private(packet), private(key)
    require(key.stat().st_mode & 0o077 == 0)
    data = packet.read_bytes()
    require(sha(data) == pin)
    o = json.loads(
        AESGCM(key.read_bytes()).decrypt(data[:12], data[12:], LABEL),
        object_pairs_hook=unique,
    )
    for k in o:
        safe_name(k)
    return {k: base64.b64decode(v, validate=True) for k, v in o.items()}


def replay(packet, keydir, pin):
    keydir = private(keydir)
    files = unpack(packet, keydir / "packet.key", pin)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in files.items():
            f = root / name
            f.parent.mkdir(exist_ok=True, parents=True)
            blind.exclusive(f, data)
        families = set()
        audit = read(R / "resample.json")
        vectors = read(root / "seal" / "resample.vectors")
        require(digest(vectors) == audit["bank_sha256"])
        require(
            audit["spec"]["author"]
            == sha((root / "author" / "robustness.py").read_bytes())
        )
        checked = 0
        for cohort, name, folder in (
            ("R1", "pilot", "answers"),
            ("R2", "stress", "answers2"),
        ):
            r = read(R / (name + ".json"))
            tasks = blind.opened(
                root / "seal" / (cohort + ".enc"), keydir / (cohort + ".key"), r["bank"]
            )
            require(not families.intersection(t["family"] for t in tasks.values()))
            families.update(t["family"] for t in tasks.values())
            score = study.review(
                root / "release" / cohort,
                r["plan"],
                root / "release" / folder,
                r["closure"],
                tasks,
            )
            require(digest(score) == digest(r))
            for f, h in read(R / (name + "-validation.json"))["code"].items():
                require(sha((root / "author" / f).read_bytes()) == h)
            for k, t in tasks.items():
                require(blind.grade(t, t["reference"])["passed"])
                z = vectors[k]["checks"]
                extra = audit["replay"][k]
                require(
                    len(z) == 256
                    and extra["vectors"] == digest(z)
                    and extra["cohort"] == name
                )
                require(
                    len({digest(x) for x, y in z + t["examples"] + t["checks"]}) == 306
                )
                source = read(root / "release" / folder / (k + ".json"))["response"][
                    "text"
                ]
                hits = 0
                for j in range(0, 256, 32):
                    tmpitem = dict(t, checks=z[j : j + 32])
                    require(blind.grade(tmpitem, t["reference"])["passed"])
                    hits += blind.grade(tmpitem, source)["correct"]
                require(hits == extra["matched"])
                checked += len(z)
        reserve = read(R / "reserve.json")
        for f, h in reserve["author"].items():
            require(sha((root / "author" / f).read_bytes()) == h)
        bank = root / "seal" / "reserve.enc"
        require(sha(bank.read_bytes()) == reserve["sha256"])
        hidden = blind.opened(bank, keydir / "reserve.key", reserve["sha256"])
        require(
            len(hidden) == 12
            and not families.intersection(t["family"] for t in hidden.values())
        )
        require(len({i["family"] for i in hidden.values()}) == len(hidden))
        blind.validate(list(hidden.values()))
    return {
        "resample": checked,
        "reference_tasks": 36,
        "candidate_replay": 24,
        "reserve_candidate_calls": 0,
    }


if __name__ == "__main__":
    import sys

    result = verify() if len(sys.argv) == 1 else replay(*sys.argv[1:])
    print(json.dumps(result, indent=2))
