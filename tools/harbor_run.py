"""Launch official Harbor workflows in a prepared environment; no model prompts or credentials in the command line except model/agent names."""

import argparse
import shlex
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from assets import LOCK, valid
from export import root


def prepare(suite, vault):
    import tomllib

    rec = next(x for x in LOCK if x["key"] == "gh/" + suite)
    file = rec["files"][0]
    arc = vault / file["path"]
    if not valid(arc, file):
        raise SystemExit("Missing or changed archive. Run tools/assets.py first")
    dest = vault / "unpacked" / suite / rec["revision"]
    if not dest.is_dir():
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as d:
            with tarfile.open(arc) as tar:
                tar.extractall(d, filter="data")
            (child,) = Path(d).iterdir()
            child.rename(dest)
    path = (
        dest
        / {"tb41": "tasks", "tb21": "tasks", "deep": "tasks", "swepro": "v2/tasks"}[
            suite
        ]
    )
    if not path.is_dir():
        raise SystemExit("unexpected upstream directory")
    ids = {t.parent.name for t in path.glob("*/task.toml")}
    if suite == "tb41":
        manifest = tomllib.loads((path / "dataset.toml").read_text())
        selected = {t["name"].split("/")[-1] for t in manifest["tasks"]}
        if not selected <= ids or len(selected) != 66:
            raise SystemExit("release registry mismatch")
        ids = selected
    if not ids:
        raise SystemExit("no tasks")
    return path, ids


def main():
    p = argparse.ArgumentParser()
    p.add_argument("suite", choices=["tb41", "tb21", "swepro", "deep"])
    p.add_argument("--vault", type=Path, default=root / "vault")
    p.add_argument(
        "--list", action="store_true", help="print the selected release task IDs"
    )
    p.add_argument("--agent")
    p.add_argument("--model")
    p.add_argument("--task", action="append", default=[])
    p.add_argument("--jobs", type=Path)
    p.add_argument("--execute", action="store_true")
    a = p.parse_args()
    path, ids = prepare(a.suite, a.vault)
    if a.list:
        print("\n".join(sorted(ids)))
        return
    if not a.task:
        print(len(ids), "tasks. Select reviewed tasks explicitly with --task.")
        return
    if set(a.task) - ids or len(a.task) != len(set(a.task)):
        p.error("unknown or duplicate task")
    if not a.agent or not a.model or not a.jobs:
        p.error("set --agent, --model and --jobs")
    cmd = [
        "harbor",
        "run",
        "-p",
        str(path),
        "-a",
        a.agent,
        "-m",
        a.model,
        "--jobs-dir",
        str(a.jobs),
        "-n",
        "1",
    ]
    for k in a.task:
        cmd += ["-i", k]
    print(shlex.join(cmd))
    if a.execute:
        if not shutil.which("docker") or not shutil.which("harbor"):
            raise SystemExit("use an isolated Docker + Harbor worker")
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
