"""Serialize commits through GDS publication, including recovery and idempotent retries."""

import fcntl
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from v6 import recover
from v6.seal import require


def edit(d, *args):
    with (d / "publication.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return recover.edit(d, *args)


def inspect(d, expected):
    with (d / "publication.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        recover.inspect(d, expected)


def run():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        # Independent processes must release the lock on an unclean exit.
        cmd = [
            sys.executable,
            "-c",
            'import sys;sys.path.insert(0,"tools");from v7.recovery import worker;worker()',
            t,
        ]
        require(edit(d, "r1", 0, 400) == 1)
        for phase, rc, total in [("prepared", 61, 1), ("committed", 62, 2)]:
            p = subprocess.run(cmd + [phase], timeout=25, check=False)
            require(p.returncode == rc)
            db = recover.open_db(d)
            try:
                require(
                    db.execute("select count(*) from versions").fetchone()[0] == total
                )
            finally:
                db.close()
        (d / "current.gds").write_bytes(b"torn")
        require(edit(d, "r2", 1, 1000) == 2)
        inspect(d, [400, 1000])
        for case in [("r2", 1, 1600), ("stale", 1, 1600), ("near", 2, 1200)]:
            try:
                edit(d, *case)
            except ValueError:
                continue
            raise RuntimeError("illegal edit accepted")
        candidates = [2000, 2600, 3200, 3800]
        ps = [subprocess.Popen(cmd + ["race", str(x)]) for x in candidates]
        require(sorted(p.wait(timeout=30) for p in ps) == [0, 9, 9, 9])
        db = recover.open_db(d)
        try:
            win = json.loads(
                db.execute("select payload from versions where v=3").fetchone()[0]
            )[1]
        finally:
            db.close()
        require(win in candidates and edit(d, "r1", 0, 400) == 1)
        inspect(d, [400, 1000, win])
        return {
            "crash_before_commit": "rollback",
            "crash_before_ack": "recovered",
            "cache_corruption": "repaired",
            "conflicts_rejected": 3,
            "competing_writers": len(ps),
            "concurrent_commits": 1,
            "verified_versions": 3,
            "replay": "idempotent",
        }


def worker():
    d = Path(sys.argv[1])
    if sys.argv[2] == "race":
        try:
            edit(d, sys.argv[3], 2, int(sys.argv[3]))
        except ValueError:
            sys.exit(9)
    else:
        edit(d, "r2", 1, 1000, sys.argv[2])
