"""Select upstream project-level reference, testbench and injected faults by manifest."""

from pathlib import Path
import hashlib, json, tarfile

ROOT = Path("vault/v9")


def stage():
    shards = json.loads((ROOT / "rtl/benchmark/dataset-lock.json").read_text())[
        "shards"
    ]
    selected = {}
    for idx in [-1, *range(9)]:
        item = shards[idx]
        p = ROOT / item["path"]
        if hashlib.sha256(p.read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError("shard changed")
        with tarfile.open(p, mode="r|gz") as files:
            for f in files:
                if idx == -1 and any(
                    f.name.endswith("task-1.2/payloads/1.2-%05d.json" % n)
                    for n in (3, 17, 44)
                ):
                    spec = json.load(files.extractfile(f))
                    for a in spec["files"]:
                        if (
                            Path(a["name"]).is_absolute()
                            or ".." in Path(a["name"]).parts
                        ):
                            raise ValueError()
                        target = ROOT / "cases" / spec["browser_id"] / a["name"]
                        selected.setdefault(a["asset"], []).append(
                            (target, a["sha256"])
                        )
                elif f.name in selected:
                    b = files.extractfile(f).read()
                    for dest, sha in selected.pop(f.name):
                        if hashlib.sha256(b).hexdigest() != sha:
                            raise ValueError(dest)
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(b)
    if selected:
        raise ValueError("missing asset")


def replay():
    """Only run local, pinned upstream controls. No untrusted candidate source."""
    import shutil, subprocess, tempfile

    cases = ROOT / "cases/1.2-00044/private"
    src = cases / "reference/rtl"
    results = {}
    for mutation in (
        "golden",
        "bank_alias",
        "read_invert",
        "write_invert",
        "write_mask",
    ):
        folder = cases / "qualification" / mutation
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(src, root / "rtl")
            if mutation != "golden":
                (fault,) = folder.glob("*.v")
                (dest,) = (root / "rtl").rglob(fault.name)
                shutil.copyfile(fault, dest)
            files = [
                p.relative_to(root).as_posix()
                for p in sorted((root / "rtl").rglob("*.v"))
                if p.name != "sdrc_define.v"
            ]
            points = {}
            for name in (
                "byte_masks",
                "random_words",
                "refresh_retention",
                "row_crossing",
            ):
                tb = cases / "verification" / (name + ".v")
                shutil.copyfile(tb, root / "testbench.v")
                cmd = [
                    "iverilog",
                    "-g2012",
                    "-Wall",
                    "-s",
                    "tb",
                    "-o",
                    "point.vvp",
                    *files,
                    "testbench.v",
                ]
                c = subprocess.run(cmd, cwd=root, capture_output=True, timeout=30)
                if c.returncode:
                    raise ValueError(c.stderr[:300])
                r = subprocess.run(
                    ["vvp", "point.vvp"], cwd=root, capture_output=True, timeout=60
                )
                points[name] = {
                    "exit": r.returncode,
                    "passed": r.returncode == 0
                    and r.stdout.splitlines().count(b"RTL_BENCHLS_PASS") == 1
                    and b"FATAL:" not in r.stdout,
                    "output_sha256": hashlib.sha256(r.stdout).hexdigest(),
                }
            expected = json.loads((folder / "score.json").read_text())
            results[mutation] = {
                "observed": points,
                "upstream": {i["id"]: i["passed"] for i in expected["points"]},
            }
    return results


if __name__ == "__main__":
    print(json.dumps(replay(), sort_keys=True, indent=2))
