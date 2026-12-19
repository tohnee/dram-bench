"""Verify the portable HBM2 replay against the locked pre-request runner.

The original plan contained an absolute path. Its bytes stay in custody.
The public export changes only that path and the digest of the replay driver.
Request receipts keep their original plan identifier.
"""

from pathlib import Path

from v11.core import digest, read, require, sha

ORIGINAL = "7920f755727bac395d3f8fac500e70721a58397701853e3430d127bbef0a1452"
RUNNER = "a325eba9e1d0fb3051f38513f29da009ff6765b38b349709921fe52ad41000e0"
PUBLIC = "44c316e772c65a575765681dcf99acde59540a72bddd058c68c365e81298c6e3"
RELATIVE = "tools/v13/field_trial.py"


def receipt_plan(path):
    pin = digest(path)
    if pin != PUBLIC:
        return pin
    driver = Path(RELATIVE)
    require(read(path)["sources"][RELATIVE] == digest(driver))
    # Undo exactly the portable path, helper import and receipt lookup edits.
    source = driver.read_bytes()
    for new, old, n in [
        (b"from v13.field_lock import receipt_plan\n", b"", 1),
        (b'Path("tools/v13/field_trial.py"),', b"Path(__file__),", 1),
        (b"receipt_plan(LOCK)", b"digest(LOCK)", 3),
    ]:
        require(source.count(new) == n)
        source = source.replace(new, old)
    require(sha(source) == RUNNER)
    return ORIGINAL


def compare_private_plan(path, original):
    """Only the custodian has the pre-export plan and its private filesystem prefix."""
    require(digest(original) == ORIGINAL and receipt_plan(path) == ORIGINAL)
    normalized = read(original)
    sources = normalized["sources"]
    (name,) = [k for k in sources if k.endswith("/" + RELATIVE)]
    require(Path(name).is_absolute() and sources.pop(name) == RUNNER)
    sources[RELATIVE] = digest(Path(RELATIVE))
    require(normalized == read(path))
