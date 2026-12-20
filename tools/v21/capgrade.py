"""Score the capability probe separately. Optional VM bridge for two compound verifiers."""

import argparse
import fcntl
import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from v20 import native, panel
from v20.source import bank, digest, load, need, nv, save, seal, targets, unique

from .caps import CAP_PLAN
from .evidence import read_first


def vm_grade(compound):
    from external_run import compose

    def vm(*argv):
        return subprocess.check_output(
            [str(compose.LIMA / "dist/bin/limactl"), *argv],
            cwd=compose.LIMA,
            env=compose.lima_env(),
            timeout=270,
            text=True,
        ).strip()

    with (compose.OUT / ".lock").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        state = vm("list", "cb", "--format", "{{.Status}}")
        need(state in {"Running", "Stopped"})
        try:
            if state == "Stopped":
                vm("start", "--tty=false", "--timeout=4m", "cb")
            checksum = vm(
                "shell",
                "--workdir=/tmp",
                "cb",
                "bash",
                "-c",
                "sha256sum ~/bench/guest.py",
            ).split()[0]
            need(
                checksum
                == digest(Path(compose.__file__).with_name("guest.py").read_bytes())
            )
            for meta, k, card, edits, dest in compound:
                with tempfile.TemporaryDirectory() as folder:
                    blob = compose.pack(k, card, edits, Path(folder).resolve())
                result = compose.send(blob, compose.scope(k))
                need(result["status"] == "verdict")
                finish(dest, meta, result)
        finally:
            if state == "Stopped":
                vm("stop", "cb")


def finish(dest, meta, result):
    fields = (
        "status",
        "passed",
        "stage",
        "mode",
        "metric",
        "value",
        "rouge2",
        "dual_pass",
        "log_hash",
        "service_exits",
        "service_started",
        "upstream_sha256",
    )
    save(
        dest,
        dict(meta, grade=seal(result), **{k: result[k] for k in fields if k in result}),
    )
    print(dest.name, result["status"], result.get("passed"), flush=True)


def run(home, out, bridge):
    if bridge:
        import importlib.util

        need(
            importlib.util.find_spec("external_run") is not None,
            "optional VM bridge missing on this host",
        )
    cards = bank()
    nv()
    out.mkdir(parents=True, exist_ok=True)
    policy = load(CAP_PLAN)
    jobs = []
    compound = []
    for i, x in enumerate(policy["rows"]):
        k = x["id"]
        card = cards[k]
        for arm in ("base", "wide"):
            name = f"{i:02}-{arm}"
            q, r, _ = read_first(home / "caps", name, policy, "deepseek")
            need(q["prompt"] == x["prompt"])
            dest = out / (name + ".json")
            if r["status"] != "ok" or dest.exists():
                continue
            meta = {
                "id": k,
                "receipt": seal(q),
                "answer": digest(r["text"]),
                "response": seal(r),
            }
            try:
                if card[0] == "heavy":
                    edits = json.loads(r["text"], object_pairs_hook=unique)
                    need(
                        type(edits) == dict
                        and edits
                        and edits.keys() <= set(targets(card))
                    )
                    if not all(type(v) == str for v in edits.values()):
                        if not bridge:
                            print(
                                name,
                                "requires local full-workspace adapter",
                                flush=True,
                            )
                            continue
                        from external_run.workspace import submission

                        edits = submission(k, card, r["text"])
                else:
                    edits = panel.answer(card, r["text"])
            except (ValueError, TypeError, KeyError):
                finish(dest, meta, {"status": "invalid_output"})
                continue
            if bridge:
                from external_run.compose import scope

                if scope(k):
                    compound.append((meta, k, card, edits, dest))
                    continue
            jobs.append((dest, meta, card, edits))

    def execute(job):
        dest, meta, card, edits = job
        try:
            result = native.evaluate(card, edits)
        except native.Blocked as exc:
            result = {"status": str(exc)}
        except (ValueError, TypeError, UnicodeError):
            result = {"status": "invalid_output"}
        finish(dest, meta, result)

    with ThreadPoolExecutor(3) as pool:
        fs = [pool.submit(execute, job) for job in jobs]
        if compound:
            vm_grade(compound)
        for f in fs:
            f.result()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("home", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--with-local-vm", action="store_true")
    a = p.parse_args()
    run(a.home, a.out, a.with_local_vm)
