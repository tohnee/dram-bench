"""Disposable read-only SQLite evaluation."""

import json
import sqlite3
import sys


def query(q, rows):
    con = sqlite3.connect(":memory:")
    con.execute(
        "CREATE TABLE s(rid INTEGER PRIMARY KEY, ts TEXT, fail INTEGER, a REAL,b REAL,c REAL)"
    )
    con.executemany("INSERT INTO s VALUES(?,?,?,?,?,?)", rows)
    con.execute("PRAGMA query_only=ON")
    con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 65536)
    con.set_authorizer(
        lambda op, a, b, *_: (
            sqlite3.SQLITE_OK
            if op in (sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ)
            or op == sqlite3.SQLITE_FUNCTION
            and b not in ("load_extension", "writefile", "readfile")
            else sqlite3.SQLITE_DENY
        )
    )
    res = con.execute(q).fetchmany(12)
    con.close()
    return res


q, sets = json.load(sys.stdin)
try:
    print(json.dumps([query(q, r) for r in sets], allow_nan=False))
except (sqlite3.Error, TypeError, ValueError):
    print("null")
