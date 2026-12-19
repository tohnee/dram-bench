"""Small, strictly typed helpers for public calibration and sealed transfer."""

import hashlib
import json
import math
from pathlib import Path

from v6.seal import encode as encode
from v6.seal import read as read
from v6.seal import require
from v6.seal import sha as sha
from v6.seal import unique as unique

V = Path("vault/v10")
D = Path("data/v10")
R = Path("results/v10")


def output(obj):
    print(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False, sort_keys=True)
    )


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def bounded(v, low, high):
    return type(v) in (int, float) and low <= v <= high and math.isfinite(v)


def strict_pairs(y, p):
    require(isinstance(p, list) and len(y) == len(p) and len(y) > 0)
    return zip(y, p, strict=True)
