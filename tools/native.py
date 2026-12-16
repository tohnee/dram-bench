"""Prepare isolated upstream Docker/Harbor workspaces. No model key or paid model calls."""

import argparse
import json
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from export import root
from extra_track import locked
from harbor_run import prepare


def unpack(vault, key, dest):
    src = locked(vault, "gh/" + key + ".tar.gz")
    with tempfile.TemporaryDirectory(dir=dest.parent) as d:
        with tarfile.open(src) as z:
            z.extractall(d, filter="data")
        (child,) = Path(d).iterdir()
        child.rename(dest)


def stage(vault, suite, folder):
    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    runner = folder / "runner"
    if suite == "cvdp":
        unpack(vault, suite, runner)
        src = locked(
            vault, "hf/cvdp/cvdp_v1.1.0_nonagentic_code_generation_no_commercial.jsonl"
        )
        ids = [json.loads(s)["id"] for s in src.open()]
        if len(ids) != len(set(ids)) or len(ids) != 302:
            raise ValueError("CVDP version mismatch")
        data = folder / "tasks.jsonl"
        shutil.copyfile(src, data)

        def cmd(mode):
            return [
                "python",
                "run_benchmark.py",
                "-f",
                str(data),
                "--model",
                "local_" + mode,
                "--prompts-responses-file",
                str(
                    folder
                    / ("prompts.jsonl" if mode == "export" else "responses.jsonl")
                ),
                "--llm",
                "--prefix",
                "dram_external",
            ]

        steps = dict(
            install=["python", "-m", "pip", "install", "-r", "requirements.txt"],
            build=[
                "docker",
                "build",
                "-f",
                "docker/Dockerfile.sim",
                "-t",
                "nvidia/cvdp-sim:v1.0.0",
                ".",
            ],
            export=cmd("export"),
            grade=cmd("import"),
        )
    else:
        unpack(vault, "harbor", runner)
        path, ids = prepare(suite, vault)
        steps = dict(
            install=["python", "-m", "pip", "install", "."],
            reference=[
                "harbor",
                "run",
                "-p",
                str(path.resolve()),
                "-a",
                "oracle",
                "--jobs-dir",
                str(folder / "jobs"),
                "-n",
                "1",
            ],
        )
    (folder / "ids.json").write_text(json.dumps(sorted(ids), indent=1) + "\n")
    (folder / "steps.json").write_text(json.dumps(steps, indent=1) + "\n")
    return dict(suite=suite, selected=len(ids), steps=sorted(steps))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=["tb41", "tb21", "swepro", "deep", "cvdp"])
    p.add_argument("--vault", type=Path, default=root / "vault")
    p.add_argument("--dir", type=Path, required=True)
    p.add_argument(
        "--step",
        choices=["stage", "install", "reference", "build", "export", "grade"],
        default="stage",
    )
    p.add_argument("--id", action="append")
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    if a.step == "stage":
        print(json.dumps(stage(a.vault, a.suite, a.dir)))
        return
    steps = json.loads((a.dir / "steps.json").read_text())
    ids = json.loads((a.dir / "ids.json").read_text())
    if a.step not in steps:
        p.error("unsupported stage")
    cmd = steps[a.step]
    if a.step == "reference":
        if not a.id or not set(a.id) <= set(ids) or len(a.id) != len(set(a.id)):
            p.error("select distinct valid --id")
        for i in a.id:
            cmd += ["-i", i]
    print(json.dumps(cmd))
    if a.execute:
        if a.step in ("build", "reference", "grade"):
            subprocess.run(["docker", "info"], check=True, stdout=subprocess.DEVNULL)
        subprocess.run(cmd, check=True, cwd=a.dir / "runner")


if __name__ == "__main__":
    main()
