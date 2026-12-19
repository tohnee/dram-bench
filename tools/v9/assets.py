"""Optional pinned source acquisition, separate from the network-free public checks."""

import argparse, hashlib, json, os, subprocess, tarfile, tempfile
from pathlib import Path
from v6.seal import require

V = Path("vault/v9")
LOCK = Path("data/v9/assets.json")


def check(path, item):
    with path.open("rb") as stream:
        require(
            path.stat().st_size == item["size"]
            and hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"]
        )


def fetch(path, item):
    import requests

    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            tmp = Path(f.name)
            try:
                with requests.get(item["url"], timeout=(20, 150), stream=True) as r:
                    r.raise_for_status()
                    for chunk in r.iter_content(1024 * 1024):
                        f.write(chunk)
                        require(f.tell() <= item["size"])
                f.close()
                check(tmp, item)
                tmp.replace(path)
            finally:
                tmp.unlink(missing_ok=True)
    check(path, item)


def extract(path, dest):
    # Extract into a fresh temporary root. Refuse to overwrite existing sources.
    target = V / dest
    if target.exists() and any(target.iterdir()):
        raise ValueError(f"extraction requires fresh directory: {target}")
    with tempfile.TemporaryDirectory(dir=V) as tmp, tarfile.open(path) as t:
        members = t.getmembers()
        if dest == "boost_1_83_0":
            members = [m for m in members if m.name.startswith("boost_1_83_0/boost/")]
        t.extractall(tmp, members=members, filter="data")
        (src,) = Path(tmp).iterdir()
        require(src.is_dir() and not src.is_symlink())
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.rmdir()
        src.rename(target)


def build():
    d = V / "DRAMSpec"
    (d / "build/debug").mkdir(parents=True, exist_ok=True)
    parts = [
        str(p.relative_to(d))
        for folder in ("core", "utils")
        for p in sorted((d / folder).glob("*.cpp"))
    ]
    parts += [
        "parser/" + s + ".cpp"
        for s in ("ArgumentsParser", "TechnologyValues", "DramSpec")
    ]
    for main, target in (
        ("main.cpp", "dramspec"),
        ("unit_tests/unitTestRunner.cpp", "build/debug/dramspec_test"),
    ):
        subprocess.run(
            [
                os.environ.get("CXX", "c++"),
                "-I../boost_1_83_0",
                "-std=c++14",
                "-O1",
                "-w",
                *parts,
                main,
                "-o",
                target,
            ],
            cwd=d,
            check=True,
        )
    p = V / "ramulator2/src/base/param.h"
    data = p.read_bytes()
    if b"[_name].as<T>" in data:
        p.write_bytes(data.replace(b"[_name].as<T>", b"[_name].template as<T>"))
    deps = {"YAML-CPP": "yaml", "ARGPARSE": "argparse", "SPDLOG": "spdlog"}
    flags = [
        f"-DFETCHCONTENT_SOURCE_DIR_{name}={(V/folder).resolve()}"
        for name, folder in deps.items()
    ]
    subprocess.run(
        [
            "cmake",
            "-S",
            "ramulator2",
            "-B",
            "rb",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_POLICY_VERSION_MINIMUM=3.5",
            "-DCMAKE_CXX_FLAGS=-DFMT_CONSTEVAL=",
            *flags,
        ],
        cwd=V,
        check=True,
    )
    subprocess.run(["cmake", "--build", "rb", "-j4"], cwd=V, check=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=("fetch", "verify", "extract", "build"))
    p.add_argument("--calibration-only", action="store_true")
    args = p.parse_args()
    if args.step == "build":
        require(not args.calibration_only)
        build()
        return
    lock = json.loads(LOCK.read_text())
    if args.calibration_only:
        lock = {
            k: v for k, v in lock.items() if k in ("cmp.tgz", "wafer.tar.gz", "mcx.tgz")
        }
    for name, item in lock.items():
        path = V / name
        if args.step == "fetch":
            fetch(path, item)
        else:
            check(path, item)
        if args.step == "extract" and item["dest"]:
            extract(path, item["dest"])
        print(args.step, name, flush=True)
    if args.step == "extract" and not args.calibration_only:
        (V / "openram").symlink_to("oram", target_is_directory=True)
        from v9 import rtl

        rtl.stage()


if __name__ == "__main__":
    main()
