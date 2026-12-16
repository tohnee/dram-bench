"""Process-local Python / SQLite diagnostic worker. No command strings from the model."""

import contextlib
import io
import json
import os
import sqlite3
import sys
import unittest


def judge(d):
    os.chdir("/tmp")
    if d.get("fonts"):
        from pathlib import Path

        path = Path("/tmp/.cache/matplotlib")
        path.mkdir(parents=True, exist_ok=True)
        for name, cache in d["fonts"].items():
            (path / Path(name).name).write_text(cache)
    env = {"__name__": "__main__"}
    if d["mode"] == "sqlite":
        con = sqlite3.connect(
            "file:/input/database.sqlite?immutable=1&mode=ro", uri=True
        )
        con.execute("PRAGMA query_only=ON")
        con.set_authorizer(
            lambda op, a, b, *_: (
                sqlite3.SQLITE_OK
                if op in (20, 21, 33)
                or op == 31
                and b not in ("load_extension", "writefile", "readfile")
                else sqlite3.SQLITE_DENY
            )
        )
        rows = con.execute(d["source"]).fetchmany(20001)
        if len(rows) > 20000:
            raise OverflowError()
        return rows
    with (
        contextlib.redirect_stdout(io.StringIO()),
        contextlib.redirect_stderr(io.StringIO()),
    ):
        exec(compile(d["source"], "solution", "exec"), env)
        if d["mode"] == "big":
            exec(compile(d["checks"], "checks", "exec"), env)
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(env["TestCases"])
            r = unittest.TestResult()
            suite.run(r)
            return dict(
                passed=bool(r.testsRun and r.wasSuccessful() and not r.skipped),
                tests=r.testsRun,
            )
        f = (
            getattr(env["Solution"](), d["func"])
            if "Solution" in env
            else env[d["func"]]
        )
        return f(*[json.loads(x) for x in d["input"].splitlines()])


try:
    print(json.dumps(judge(json.load(sys.stdin)), allow_nan=False))
except (Exception, SystemExit) as e:
    print(json.dumps({"error": type(e).__name__}))
