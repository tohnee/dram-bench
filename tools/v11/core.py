"""Public diagnostic paths, canonical JSON and finite, length-checked scores."""

from pathlib import Path
from v10.core import (
    bounded as bounded,
    require as require,
    read as read,
    digest as digest,
    sha as sha,
    encode as encode,
    strict_pairs as strict_pairs,
    output as output,
)

V = Path("vault/v11")
D = Path("data/v11")
R = Path("results/v11")
