"""Verify, fetch, or restore independently downloadable DRAM-Bench source artifacts."""

import argparse
import concurrent.futures
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from export import root

LOCK = json.loads((root / "data/sources.lock.json").read_text())
OFFLINE = json.loads((root / "data/offline.json").read_text())


def sha(p):
    with open(p, "rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def normalized(p):
    # Codeload's root and archive header depend on the ref. Hash extracted file streams without extracting paths.
    sig = hashlib.sha256()
    with tarfile.open(p, "r:gz") as t:
        for entry in t:
            name = entry.name.partition("/")[2]
            if not name:
                continue
            sig.update(
                json.dumps(
                    [name, entry.mode, entry.type.decode(), entry.size, entry.linkname],
                    separators=(",", ":"),
                ).encode()
                + b"\0"
            )
            if entry.isfile():
                fd = t.extractfile(entry)
                while block := fd.read(1048576):
                    sig.update(block)
    return sig.hexdigest()


def valid(path, f):
    return path.is_file() and (
        (path.stat().st_size == f["size"] and sha(path) == f["sha256"])
        or ("tree" in f and normalized(path) == f["tree"])
    )


def atomic(dest, record, writer):
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as scratch:
        part = Path(scratch) / "file"
        with part.open("wb") as out:
            writer(out)
        if not valid(part, record):
            raise ValueError("checksum mismatch " + record["path"])
        part.replace(dest)


def fetch(dest, f):
    def download(out):
        subprocess.run(
            [
                "curl",
                "--fail",
                "--silent",
                "--show-error",
                "--location",
                "--proto",
                "=https",
                "--proto-redir",
                "=https",
                "--retry",
                "3",
                "--connect-timeout",
                "30",
                "--max-time",
                "3600",
                f["url"],
            ],
            check=True,
            stdout=out,
        )

    atomic(dest, f, download)


def restore(src, dest, f, checked, volumes=OFFLINE):
    parts = [
        x
        for x in volumes
        if x.get("path") == f["path"] or f["path"] in x.get("paths", [])
    ]
    if not parts:
        raise FileNotFoundError(f["path"])
    for part in parts:
        p = src / part["file"]
        if p not in checked:
            if not valid(p, part):
                raise ValueError("bad or missing package " + p.name)
            checked.add(p)

    def copy(out):
        if parts[0]["format"] == "zip":
            with (
                zipfile.ZipFile(src / parts[0]["file"]) as z,
                z.open("vault/" + f["path"]) as stream,
            ):
                shutil.copyfileobj(stream, out, 2**20)
            return
        proc = None
        if parts[0]["format"] == "zstd":
            proc = subprocess.Popen(["zstd", "-dc"], stdin=subprocess.PIPE, stdout=out)
        try:
            for part in sorted(parts, key=lambda p: p["part"]):
                with open(src / part["file"], "rb") as fp:
                    shutil.copyfileobj(fp, proc.stdin if proc else out, 2**20)
        finally:
            if proc:
                proc.stdin.close()
                if proc.wait() != 0:
                    raise ValueError("zstd decode error")

    atomic(dest, f, copy)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["list", "verify", "fetch", "restore"])
    ap.add_argument("ids", nargs="*", help="gh/ve hf/swepro etc., or all")
    ap.add_argument("--vault", type=Path, default=root / "vault")
    ap.add_argument("--from-dir", type=Path, default=Path.cwd())
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument(
        "--workload",
        action="store_true",
        help="select the three SWE-smith replay splits instead of the benchmark corpus",
    )
    args = ap.parse_args()
    records, volumes = LOCK, OFFLINE
    if args.workload:
        spec = json.loads((root / "data/workload.json").read_text())
        records = [
            dict(
                key="smith/" + k,
                origin=spec["origin"],
                revision=spec["revision"],
                files=[
                    f
                    for f in spec["files"]
                    if f["path"].startswith("smith/data/" + k + "-")
                ],
            )
            for k in ("tool", "ticks", "xml")
        ]
        volumes = spec["volumes"]
    ids = set(args.ids or ["all"])
    if ids - {"all"} - {s["key"] for s in records}:
        ap.error("unknown source ID")
    selected = [s for s in records if "all" in ids or s["key"] in ids]
    if args.action == "list":
        for s in selected:
            print(
                s["key"],
                s["revision"][:12],
                sum(f["size"] for f in s["files"]),
                s["origin"],
            )
        return
    checked = set()

    def one(f):
        try:
            dest = args.vault / f["path"]
            if not valid(dest, f):
                if args.action == "verify":
                    raise ValueError("missing or drifted")
                local = root / "vendor" / dest.name
                if local.exists() and valid(local, f):
                    atomic(dest, f, lambda fd: fd.write(local.read_bytes()))
                elif args.action == "fetch":
                    fetch(dest, f)
                else:
                    restore(args.from_dir, dest, f, checked, volumes)
            print("OK", f["path"], flush=True)
            return 0
        except Exception as e:
            print("FAILED", f["path"], str(e)[:180], flush=True)
            return 1

    with concurrent.futures.ThreadPoolExecutor(
        1 if args.action == "restore" else args.workers
    ) as pool:
        failed = sum(pool.map(one, [f for s in selected for f in s["files"]]))
    print("sources", len(selected), "failed files", failed)
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
