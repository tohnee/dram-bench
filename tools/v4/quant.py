"""Free response recalibration of the historical quantitative panel. No API.

Public dispatch files contain opaque IDs and unit-constrained free responses.
Only the post-hoc audit touches the old answer generator.
"""

import argparse
import hashlib
import hmac
import json
import re
import secrets
import sys
from collections import Counter
from decimal import ROUND_CEILING, localcontext
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = "semi-open-v4.0"
SOURCE = "d4eaf76ad03b2b8f1905a8546a4a18f82e028ac2277593c6240313c5d0836d35"
REL = D("0.000005")
ABS = D("1e-9")
EXACT = {"touchdown", "die", "cycle"}


def ceil(x):
    return x.to_integral_value(rounding=ROUND_CEILING)


# All arguments are numbers as printed in the corresponding pinned stem.
# No latent RNG variables, rounded MCQ distractors or alphabetic keys.
RULES = {
    "S01.1": ("ns", lambda r, c, lo, hi: r * c * ((100 - lo) / (100 - hi)).ln() / 1000),
    "S01.2": ("mV", lambda ri, rf, vi: -vi * rf / ri),
    "S01.3": ("1", lambda gm, rd, rl: gm * rd * rl / (rd + rl) / 1000),
    "S02.1": ("ms", lambda c, i, dv: c * dv / i),
    "S02.2": ("mV", lambda c, dv, bl: c * dv / (bl + c)),
    "S02.3": ("fF", lambda k, area, t, eps: eps * k * area / t),
    "S03.1": ("ns", lambda rp, rcd, cl: rp + rcd + cl),
    "S03.2": ("%", lambda period, busy: 100 * busy / period),
    "S03.3": ("MiB", lambda width, rows, banks: width * rows * banks / 2**20),
    "S04.1": ("ps", lambda cq, path, setup, skew: cq + path + setup - skew),
    "S04.2": (
        "ps",
        lambda launch, capture, cq, path, hold: launch + cq + path - capture - hold,
    ),
    "S04.3": ("MHz", lambda half, freq: freq / (2 * half)),
    "S05.1": ("1", lambda z, load: abs((load - z) / (load + z))),
    "S05.2": ("1", lambda f, bw: f / bw),
    "S05.3": ("µW", lambda r, vpp: (vpp / 2) ** 2 / (2 * r)),
    "S06.1": ("kHz", lambda f, fs: abs(f - (f / fs).to_integral_value() * fs)),
    "S06.2": ("Hz", lambda fs, n: fs / n),
    "S06.3": ("µs", lambda taps, fs: (taps - 1) / 2 / fs),
    "S07.1": ("%", lambda n, fail, recovered: 100 * (1 - (fail - recovered) / n)),
    "S07.2": ("touchdown", lambda n, sites: ceil(n / sites)),
    "S07.3": ("die/h", lambda minutes, n: n * 60 / minutes),
    "S08.1": ("ppm", lambda test, retest: test / 100 * retest / 100 * 10**6),
    "S08.2": ("%", lambda n1, f1, n2, f2: 100 * (f1 + f2) / (n1 + n2)),
    "S08.3": (
        "ppm",
        lambda n, confidence: (1 - ((1 - confidence / 100).ln() / n).exp()) * 10**6,
    ),
    "S09.1": ("Ω", lambda i, v, lead: (v - 2 * lead * i) / i),
    "S09.2": ("die", lambda leak, func, both: leak + func - both),
    "S09.3": ("mV", lambda limit, err, guard: limit - err - guard),
    "S10.1": ("Ω", lambda sheet, length, width: sheet * length / width),
    "S10.2": ("µA", lambda k, ratio, v: k * ratio * (v / 1000) ** 2 / 2),
    "S10.3": ("fF", lambda density, width, length: density * width * length),
    "S11.1": ("GB/s", lambda rate, bits, pct: rate * bits / 8 * pct / 100 / 1000),
    "S11.2": ("cycle", lambda delay, period: ceil(delay / period)),
    "S11.3": ("ns", lambda start, wr_end, ras, wr: max(start + ras, wr_end + wr)),
    "S13.1": ("pJ", lambda c, vi, vf: c * (vf**2 - vi**2) / 2),
    "S13.2": ("°C", lambda ambient, theta, power: ambient + theta * power),
    "S13.3": ("µW", lambda c, v, rate, *_: c * v**2 * rate),
    "S14.1": ("%", lambda density, area: 100 * (-density * area / 100).exp()),
    "S14.2": ("min", lambda t, rate, extra: t / rate * (1 + extra / 100)),
    "S14.3": ("µΩ·cm", lambda nm, sheet: sheet * nm * D("1e-7") * 10**6),
    "S15.1": ("V", lambda v, top, bottom: v * bottom / (top + bottom)),
    "S15.2": ("MHz", lambda gbw, noise_gain: gbw / noise_gain),
    "S15.3": ("ns", lambda i, c, dv: c * dv / i),
    "S16.1": ("S/cm", lambda n, base, mu, q, b: n * base**15 * mu * q * b ** (-19)),
    "S16.2": ("1", lambda ideality, vt, dv: (dv / (ideality * vt)).exp()),
    "S16.3": (
        "µm",
        lambda diff, lifetime: (diff * lifetime * D("1e-9")).sqrt() * 10**4,
    ),
}

# Resolve missing boundary conditions before delivery, without numerical hints.
CLARIFY = {
    "S01.1": "电容初始无电荷，测量电容两端电压。",
    "S01.2": "同相端接地。",
    "S01.3": "源极交流接地，负载与漏极电阻交流并联。",
    "S02.1": "只考虑给定的恒定放电漏电流。",
    "S03.2": "间隔按刷新开始到下一次开始计。",
    "S05.3": "正弦电压的直流分量为零。",
    "S06.1": "求频率的理论折叠值，不考虑相位导致的采样值抵消。",
    "S07.1": "首测通过者不再复测。",
    "S08.2": "两个 site 对应不同 die 集合。",
    "S09.3": "工程余量从合格上限向下预留。",
    "S10.1": "电流沿长度方向均匀流动。",
    "S10.2": "求强反型区的漏极电流绝对值。",
    "S13.3": "采用理想电源、电容与完全充放电假设。",
    "S16.3": "采用标准少子扩散长度定义。",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def cases():
    lines = []
    for g in range(1, 17):
        f = ROOT / "data/v2/questions" / f"S{g:02}.jsonl"
        lines.extend(f.read_text(encoding="utf-8").splitlines()[:20])
    if len(lines) != 320 or sha("\n".join(lines).encode()) != SOURCE:
        raise ValueError("changed v2 source, review before regenerating")
    rows = {}
    for line in lines:
        x = json.loads(line)
        key = x["id"]
        group, slot = key.split("-")
        eng = group == "S12"
        family = ("S11" if eng else group) + "." + str((int(slot) - 1) % 3 + 1)
        text, sep, _ = x["prompt"].partition(" A)")
        if not sep or key in rows:
            raise ValueError(key)
        nums = [D(n) for n in re.findall(r"[0-9]+(?:\.[0-9]+)?", text)]
        if eng and family == "S11.1":
            nums = nums[1:] + nums[:1]
        unit, fn = RULES[family]
        with localcontext() as ctx:
            ctx.prec = 48
            value = fn(*nums)
        if not value.is_finite():
            raise ValueError(key)
        text = text.replace("漏电流大小", "漏极电流大小")
        stem = (" ".join([CLARIFY.get(family, ""), text])).strip()
        fmt = '{"id":"<id>","value":<number>,"unit":"' + unit + '"}'
        if eng:
            suffix = "Return a single JSON line using the given ID and exact unit. "
            suffix += (
                "Exact integer required."
                if unit in EXACT
                else "Keep at least six significant digits, or give the exact value."
            )
        else:
            suffix = "按给定 ID 和指定单位仅答一行 JSON。"
            suffix += (
                "给出准确整数。"
                if unit in EXACT
                else "给出精确值或至少六位有效数字。单位 1 表示无量纲。"
            )
        rows[key] = {
            "prompt": f"{stem}\n{suffix} {fmt}",
            "unit": unit,
            "value": value,
            "family": family,
            "language": "en" if eng else "zh",
        }
    return rows


def check(row, answer):
    if answer is None:
        return "missing"
    if type(answer) is not dict or set(answer) != {"value", "unit"}:
        return "format"
    value = answer["value"]
    if type(value) not in (int, float, D):
        return "format"
    z = D(str(value))
    if not z.is_finite() or (z and abs(z.adjusted()) > 100):
        return "format"
    if answer["unit"] != row["unit"]:
        return "unit"
    ref = row["value"]
    with localcontext() as ctx:
        ctx.prec = 48
        tolerance = D(0) if row["unit"] in EXACT else max(ABS, abs(ref) * REL)
        return "pass" if abs(z - ref) <= tolerance else "numeric"


def audit():
    """Historical equivalence check only. Never read these keys in grade/export."""
    sys.path.insert(0, str(ROOT / "tools"))
    try:
        import silicon

        old = {r["id"]: r for r in silicon.tasks(short=True)}
    finally:
        sys.path.pop(0)
    rows = cases()
    if set(rows) != set(old):
        raise ValueError("historical sample changed")
    for key, row in rows.items():
        if row["family"] != old[key]["family"] or abs(
            row["value"] - D(str(old[key]["value"]))
        ) > max(D("1e-10"), abs(row["value"]) * D("1e-10")):
            raise ValueError(f"historical discrepancy on {key}")
        if row["language"] == "en":
            other = rows["S11-" + key.split("-")[1]]
            if (row["value"], row["unit"]) != (other["value"], other["unit"]):
                raise ValueError("translation mismatch")
    return {
        "protocol": PROTOCOL,
        "source_sha256": SOURCE,
        "formula_matches": len(rows),
        "families": len({r["family"] for r in rows.values()}),
        "units": len({r["unit"] for r in rows.values()}),
        "clarified": sum(r["family"] in CLARIFY for r in rows.values()),
        "languages": Counter(r["language"] for r in rows.values()),
        "model_score": None,
        "eligible_for_benchmark_gold": False,
    }


def dispatch(rows, secret):
    masked = {
        hmac.digest(secret, key.encode(), "sha256").hex()[:32]: key for key in rows
    }
    if len(masked) != len(rows):
        raise ValueError("ID collision")
    packs = {}
    for language in ("zh", "en"):
        packs[language + ".jsonl"] = "".join(
            json.dumps({"id": uid, "prompt": rows[key]["prompt"]}, ensure_ascii=False)
            + "\n"
            for uid, key in sorted(masked.items())
            if rows[key]["language"] == language
        ).encode()
    return masked, packs


def export(dest):
    dest = Path(dest)
    secret = secrets.token_bytes(32)
    _, packets = dispatch(cases(), secret)
    dest.mkdir(parents=True, exist_ok=False, mode=0o700)
    (dest / "public").mkdir()
    for name, payload in packets.items():
        (dest / "public" / name).write_bytes(payload)
    (dest / "private.key").write_bytes(secret)
    (dest / "private.key").chmod(0o600)
    return {"protocol": PROTOCOL, "sha256": {k: sha(v) for k, v in packets.items()}}


def unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate JSON key")
        out[k] = v
    return out


def grade(dest, answers):
    dest = Path(dest)
    rows = cases()
    secret = (dest / "private.key").read_bytes()
    if len(secret) != 32:
        raise ValueError("wrong key length")
    mapping, packets = dispatch(rows, secret)
    for name, payload in packets.items():
        if (dest / "public" / name).read_bytes() != payload:
            raise ValueError("changed prompt packet")
    answers = Path(answers)
    if answers.stat().st_size > 2**20:
        raise ValueError("answer packet too large")
    raw = answers.read_bytes()
    submitted = {}
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        if len(line) > 2048:
            raise ValueError("oversized record")
        a = json.loads(line, object_pairs_hook=unique, parse_float=D, parse_constant=D)
        if type(a) is not dict or type(a.get("id")) is not str:
            raise ValueError("invalid answer envelope")
        uid = a.pop("id")
        if uid not in mapping or uid in submitted:
            raise ValueError("unknown or duplicate answer")
        submitted[uid] = a
    detail = []
    for uid, key in sorted(mapping.items()):
        row = rows[key]
        state = check(row, submitted.get(uid))
        detail.append(
            {
                "id": uid,
                "family": row["family"],
                "language": row["language"],
                "state": state,
                "passed": state == "pass",
            }
        )
    marks = {mapping[t["id"]]: t["passed"] for t in detail}
    by_family = {}
    for family in sorted(RULES):
        a = [r for r in detail if r["family"] == family and r["language"] == "zh"]
        by_family[family] = {"n": len(a), "passed": sum(t["passed"] for t in a)}
    split = {}
    for label, flag in (("original_stem", False), ("clarified_stem", True)):
        sub = [
            r
            for r in detail
            if r["language"] == "zh" and (r["family"] in CLARIFY) == flag
        ]
        split[label] = {"n": len(sub), "passed": sum(t["passed"] for t in sub)}
    pairs = Counter()
    for slot in range(1, 21):
        zh, en = (marks[f"S{g}-{slot:03}"] for g in [11, 12])
        pairs[
            "both" if zh and en else "zh_only" if zh else "en_only" if en else "neither"
        ] += 1
    return {
        "protocol": PROTOCOL,
        "eligible_for_benchmark_gold": False,
        "answers_sha256": sha(raw),
        "source_sha256": SOURCE,
        "question_sha256": {k: sha(v) for k, v in packets.items()},
        "main": {
            "n": 300,
            "passed": sum(t["passed"] for t in by_family.values()),
            "by_family": by_family,
            "stem_status": split,
        },
        "en_translation": {
            "n": 20,
            "passed": pairs["both"] + pairs["en_only"],
            "paired": pairs,
        },
        "states": Counter(r["state"] for r in detail),
        "items": detail,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("audit")
    sub.add_parser("export").add_argument("dest", type=Path)
    a = sub.add_parser("grade")
    a.add_argument("dest", type=Path)
    a.add_argument("answers", type=Path)
    args = p.parse_args()
    if args.cmd == "audit":
        result = audit()
    elif args.cmd == "export":
        result = export(args.dest)
    else:
        result = grade(args.dest, args.answers)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
