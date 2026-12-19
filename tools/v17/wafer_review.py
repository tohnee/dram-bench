"""Offline, independent sign-off for a local MixedWM38-VQA Q2 projection only."""

import sys

from v6.seal import valid
from v11.core import encode, output, read, require
from v14.maps import REV, V, paths
from v15 import vqa
from v16.field_control import Evidence, exact

ARTIFACTS = [
    "metadata/class_taxonomy",
    "metadata/eval_reference_pool",
    "tuple_generation/train_5pct",
] + [m + "/" + s for m in vqa.MODES for s in vqa.SPLITS]


def public_native():
    meta = read(V / "hf")
    public = vqa.public()
    require(
        public["verified_annotation_names"]
        == sorted("annotations/" + k + ".json" for k in ARTIFACTS)
    )
    return {
        "revision": REV,
        "gated": meta["gated"],
        "files": len(meta["siblings"]),
        "image_names": public["images_indexed"],
        "annotation_names": len(ARTIFACTS),
        "official_questions_run": 0,
        "official_score": None,
        "acquired_annotations": 0,
    }


def message(role, pin):
    require(role in ("QA", "FA") and valid(pin))
    return encode(
        {"scope": "v17-reviewed-Q2", "role": role, "authorization_sha256": pin}
    )


def approve(signatures, pin, qa, fa):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    require(valid(qa) and valid(fa) and qa != fa)
    exact(signatures, "QA FA")
    for role, key in (("QA", qa), ("FA", fa)):
        sig = signatures[role]
        require(type(sig) is str and len(sig) == 128)
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
                bytes.fromhex(sig), message(role, pin)
            )
        except InvalidSignature:
            raise ValueError("review signature invalid") from None


def decode(order, indices):
    require(vqa.mask(order) == 255)
    vqa.mask(indices)
    return sorted(order[j] for j in indices)


def grade(keys, projection, pred):
    require(keys and set(projection) == set(keys) and len(keys) == len(projection))
    ref = {}
    decisions = {}
    for key in keys:
        row = projection[key]
        exact(
            row, "token step_order tuple_order step_selected tuple_selected reference"
        )
        t = row["token"]
        require(valid(t) and t not in ref)
        truth = decode(row["step_order"], row["step_selected"])
        require(truth == decode(row["tuple_order"], row["tuple_selected"]))
        require(vqa.mask(truth) == vqa.mask(row["reference"]))
        ref[t] = truth
        require(t in pred)
        if pred[t] is not None:
            decisions[t] = decode(row["tuple_order"], pred[t])
    require(type(pred) is dict and set(pred) == set(ref))
    selected = sorted(decisions)
    scored = (
        vqa.grade(selected, {t: ref[t] for t in selected}, decisions)
        if selected
        else None
    )
    released = [k for k, v in decisions.items() if not v]
    escapes = sum(bool(ref[t]) for t in released)
    positives = sum(map(bool, ref.values()))
    return {
        "n": len(ref),
        "defect": positives,
        "refused": len(ref) - len(selected),
        "local_Q2_answered": scored,
        "exact_all": (scored["exact"] if scored else 0) / len(ref),
        "released": len(released),
        "escape": escapes,
        "risk_released": escapes / len(released) if released else None,
        "miss": escapes / positives if positives else None,
        "official_score": None,
        "redistribute": False,
    }


def audit(directory, pin, pred_pin, qa, fa):
    ev = Evidence(directory)
    info = ev.pinned("authorization.json", pin)
    exact(info, "approved revision scope pins rights projection")
    require(
        info["approved"] is True
        and info["scope"] == "v17-reviewed-Q2"
        and info["revision"] == REV
    )
    import json

    from v6.seal import unique

    approve(json.loads(ev.load("reviews.json"), object_pairs_hook=unique), pin, qa, fa)
    ev.original(info["rights"])
    require(set(info["pins"]) == set(ARTIFACTS))

    def load(key):
        return ev.pinned("annotations/" + key + ".json", info["pins"][key])

    require(load(ARTIFACTS[0]) and load(ARTIFACTS[1]))
    joined = vqa.verify(lambda m, s: load(m + "/" + s), set(paths(read(V / "hf"))))
    keys = sorted(i for s, i in joined.values() if s == "test")
    answers = ev.pinned("predictions.json", pred_pin)
    exact(answers, "authorization_sha256 choices")
    require(answers["authorization_sha256"] == pin)
    return grade(keys, ev.original(info["projection"], True), answers["choices"])


if __name__ == "__main__":
    output(audit(*sys.argv[1:]) if len(sys.argv) > 1 else public_native())
