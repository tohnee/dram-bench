"""Intranet-only custody and independent adjudication. No release authority."""

import os, json, hmac, hashlib, re, sys
from pathlib import Path
from .ddr import digest


def require(ok):
    if not ok:
        raise ValueError("invalid evidence or separation violation")


def encode(x):
    return json.dumps(
        x, sort_keys=True, allow_nan=False, separators=(",", ":"), ensure_ascii=False
    ).encode()


def unique(pairs):
    require(len(pairs) == len(dict(pairs)))
    return dict(pairs)


def read(p):
    return json.loads(Path(p).read_bytes(), object_pairs_hook=unique)


def sha(x):
    return hashlib.sha256(x).hexdigest()


def valid(x):
    return type(x) == str and re.fullmatch("[0-9a-f]{64}", x) is not None


def adjudicate(case, votes, pins):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    require(len(pins) == 3 and len(set(pins)) == 3 and all(valid(x) for x in pins))
    require(len(votes) in [2, 3])
    decisions = []
    for i, v in enumerate(votes):
        payload = v["payload"]
        require(
            payload["case_sha256"] == digest(case)
            and payload["role"] == ["design", "verification", "chair"][i]
        )
        require(
            payload["decision"] in ("A", "B", "exclude")
            and valid(payload["evidence_sha256"])
            and len(payload["rationale"].strip()) >= 12
        )
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pins[i])).verify(
            bytes.fromhex(v["signature"]), encode(payload)
        )
        decisions.append(payload["decision"])
    split = decisions[0] != decisions[1]
    require(len(votes) == 2 + int(split))
    if split:
        require(votes[2]["payload"]["reviews_sha256"] == digest(votes[:2]))
    return dict(
        decision=decisions[-1],
        arbitrated=split,
        review_sha256=digest(votes),
        production_authority=False,
    )


def queue():
    src = read("results/v5/dram-native.json")
    result = []
    for r in src["rows"]:
        if r["id"] not in src["disagreements"]:
            continue
        a, b = sorted(
            [r["expected"], r["observed"]], key=lambda v: digest([r["id"], v])
        )
        result.append(
            dict(
                id=r["id"],
                prefix=r["prefix"],
                query=r["query"],
                ticks=r["ticks"],
                A=a,
                B=b,
                revision=src["revision"],
            )
        )
    return result


def freeze(plan, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    require(
        len(key) == 32
        and valid(plan["rights_sha256"])
        and valid(plan["protocol_sha256"])
    )
    require(plan["scope"] in ("public-replay", "internal-review"))
    train = set()
    test = set()
    seen = set()
    features = set()
    prompts = {}
    truth = {}
    cutoff = plan["cutoff"]
    require(type(cutoff) == int)
    for r in plan["events"]:
        require(r["origin"] in ["ticket", "measurement", "signed-rca", "merged-patch"])
        require(valid(r["artifact_sha256"]) and r["artifact_sha256"] not in seen)
        seen.add(r["artifact_sha256"])
        require(
            type(r["groups"]) is list
            and r["groups"]
            and all(type(g) == str and g.strip() for g in r["groups"])
        )
        require(all(type(r[k]) == int for k in ("latest_input", "as_of", "resolved")))
        require(r["latest_input"] <= r["as_of"] < r["resolved"])
        require(type(r["critical"]) == bool and r["truth"] in ("A", "B"))
        require(r["split"] in ["dev", "test"])
        dev = r["split"] == "dev"
        require(r["resolved"] < cutoff if dev else r["as_of"] >= cutoff)
        (train if dev else test).update(g.strip().casefold() for g in r["groups"])
        # Only pre-cleared numeric signals allowed. Never include raw tickets.
        obs = r["observations"]
        require(
            type(obs) == list
            and 1 <= len(obs) <= 512
            and all(type(v) in (float, int) for v in obs)
        )
        require(digest(obs) not in features)
        features.add(digest(obs))
        if dev:
            continue
        ident = hmac.new(
            key, b"event-v1" + r["artifact_sha256"].encode(), hashlib.sha256
        ).hexdigest()
        prompts[ident] = obs
        truth[ident] = [r["truth"], r["critical"]]
    require(not train & test and test and (train or plan["scope"] == "public-replay"))
    release = dict(protocol=plan["protocol_sha256"], items=prompts)
    nonce = os.urandom(12)
    encrypted = nonce + AESGCM(key).encrypt(
        nonce, encode(dict(plan=plan, truth=truth)), encode(release)
    )
    return release, encrypted, sha(encode(release) + encrypted)


def score(release, encrypted, commitment, key, pred):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    require(sha(encode(release) + encrypted) == commitment)
    raw = json.loads(
        AESGCM(key).decrypt(encrypted[:12], encrypted[12:], encode(release))
    )
    gold = raw["truth"]
    require(
        pred.keys() == gold.keys()
        and all(p in ("A", "B", "abstain") for p in pred.values())
    )
    return dict(
        n=len(gold),
        correct=sum(pred[i] == y for i, (y, c) in gold.items()),
        abstain=list(pred.values()).count("abstain"),
        critical=sum(c for y, c in gold.values()),
        critical_wrong=sum(
            c and pred[i] not in (y, "abstain") for i, (y, c) in gold.items()
        ),
        scope=raw["plan"]["scope"],
        production_authority=False,
    )


def exercise():
    data = read("vault/v6/field.private.json")
    events = [
        dict(
            groups=[str(i)],
            artifact_sha256=digest([i, x]),
            latest_input=1706745599,
            as_of=1706745600,
            resolved=1717200000,
            split="test",
            origin="ticket",
            observations=x["left"] + x["right"],
            truth=x["target"],
            critical=False,
        )
        for i, x in enumerate(data["pairs"])
    ]
    plan = dict(
        scope="public-replay",
        cutoff=1706745600,
        rights_sha256=digest(read("data/v6/field-lock.json")),
        protocol_sha256=digest("Higher January count, A on ties"),
        events=events,
    )
    key = os.urandom(32)
    release, c, pin = freeze(plan, key)
    return score(
        release,
        c,
        pin,
        key,
        {k: "A" if v[0] >= v[5] else "B" for k, v in release["items"].items()},
    )


def private(x):
    p = Path(x).resolve()
    require(not p.is_relative_to(Path(__file__).resolve().parents[2]))
    return p


if __name__ == "__main__":
    op, *args = sys.argv[1:]
    os.umask(0o077)
    if op == "exercise":
        print(exercise())
    elif op == "review":
        case, votes, *pins = args
        print(adjudicate(read(private(case)), read(private(votes)), pins))
    else:
        directory, keyfile, *args = private(args[0]), private(args[1]), *args[2:]
        require(
            keyfile.stat().st_mode & 0o077 == 0
            and not keyfile.is_relative_to(directory)
        )
        key = keyfile.read_bytes()
        if op == "freeze":
            release, c, pin = freeze(read(private(args[0])), key)
            directory.mkdir(mode=0o700)
            (directory / "prompts.json").write_bytes(encode(release))
            (directory / "truth.enc").write_bytes(c)
            print(pin)
        elif op == "score":
            print(
                score(
                    read(directory / "prompts.json"),
                    (directory / "truth.enc").read_bytes(),
                    args[0],
                    key,
                    read(private(args[1])),
                )
            )
        else:
            raise ValueError("freeze, score, review or exercise")
