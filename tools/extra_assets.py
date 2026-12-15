"""Optional DRAM and analog extensions, independent of the bulk corpus."""

import json

from assets import fetch, root, valid

if __name__ == "__main__":
    for x in json.loads((root / "data/extensions.json").read_text()):
        p = root / x["path"]
        if not valid(p, x):
            fetch(p, x)
        print(x["origin"], x["revision"], "verified")
