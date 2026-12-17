"""Crash a real KLayout GDS revision store. SQLite is authoritative, cache is disposable."""

import json, os, sqlite3, sys, tempfile, subprocess
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("layout invariant failed")


def open_db(d):
    db = sqlite3.connect(d / "eco.db", isolation_level=None)
    db.execute("pragma journal_mode=WAL")
    db.execute("pragma synchronous=FULL")
    db.execute(
        "create table if not exists versions(v integer primary key, request text unique, payload text, gds blob)"
    )
    db.execute("begin immediate")
    return db


def publish(d, raw):
    p = d / "staging.gds"
    p.write_bytes(raw)
    os.replace(p, d / "current.gds")


def edit(d, request, base, offset, crash=""):
    import klayout.db as k

    db = open_db(d)
    try:
        row = db.execute(
            "select v,gds from versions order by v desc limit 1"
        ).fetchone()
        version = 0 if not row else row[0]
        old = db.execute(
            "select v,payload from versions where request=?", (request,)
        ).fetchone()
        payload = json.dumps([base, offset])
        if row:
            publish(d, row[1])
        if old:
            require(old[1] == payload)
            return old[0]
        require(
            version == base
            and type(offset) == int
            and 0 <= offset <= 9000
            and offset % 200 == 0
        )
        l = k.Layout()
        if row:
            l.read(str(d / "current.gds"))
        else:
            l.dbu = 0.001
            l.create_cell("TOP").shapes(l.layer(1, 0)).insert(k.Box(0, 0, 10000, 1000))
        layer = l.top_cell().shapes(l.layer(2, 0))
        require(all(abs(s.box.left - offset) >= 400 for s in layer.each()))
        layer.insert(k.Box(offset, 200, offset + 200, 400))
        l.write(str(d / "staging.gds"))
        raw = (d / "staging.gds").read_bytes()
        db.execute(
            "insert into versions values(?,?,?,?)", (version + 1, request, payload, raw)
        )
        if crash == "prepared":
            os._exit(61)
        db.commit()
        if crash == "committed":
            os._exit(62)
        publish(d, raw)
        return version + 1
    finally:
        db.close()


def inspect(d, expected):
    import klayout.db as k

    db = open_db(d)
    require(db.execute("pragma integrity_check").fetchone() == ("ok",))
    rows = db.execute("select v,gds from versions order by v").fetchall()
    require(
        len(rows) == len(expected) and (d / "current.gds").read_bytes() == rows[-1][1]
    )
    for n, raw in rows:
        (d / "verify.gds").write_bytes(raw)
        l = k.Layout()
        l.read(str(d / "verify.gds"))
        require(
            l.dbu == 0.001
            and l.cells() == 1
            and l.layers() == 2
            and l.top_cell().name == "TOP"
        )

        def geometry(layer):
            return sorted(
                (s.box.left, s.box.bottom, s.box.right, s.box.top)
                for s in l.top_cell().shapes(l.layer(layer, 0)).each()
            )

        require(
            geometry(1) == [(0, 0, 10000, 1000)]
            and geometry(2) == sorted((x, 200, x + 200, 400) for x in expected[:n])
        )
    db.close()


def run():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        require(edit(d, "r1", 0, 400) == 1)
        for phase, code, n in [("prepared", 61, 1), ("committed", 62, 2)]:
            p = subprocess.run([sys.executable, __file__, t, phase], timeout=15)
            require(p.returncode == code)
            db = open_db(d)
            require(db.execute("select count(*) from versions").fetchone()[0] == n)
            db.close()
        (d / "current.gds").write_bytes(b"torn")
        require(edit(d, "r2", 1, 1000) == 2)
        inspect(d, [400, 1000])
        for a in [("r2", 1, 1600), ("stale", 1, 1600), ("too-close", 2, 1200)]:
            try:
                edit(d, *a)
            except ValueError:
                continue
            raise RuntimeError("illegal edit accepted")
        ps = [
            subprocess.Popen([sys.executable, __file__, t, "race", str(x)])
            for x in [2000, 2600]
        ]
        require(sorted(p.wait(timeout=20) for p in ps) == [0, 9])
        db = open_db(d)
        win = json.loads(
            db.execute("select payload from versions where v=3").fetchone()[0]
        )[1]
        db.close()
        require(win in (2000, 2600) and edit(d, "r1", 0, 400) == 1)
        inspect(d, [400, 1000, win])
        return dict(
            crash_before_commit="rollback",
            crash_before_ack="recovered",
            cache_corruption="repaired",
            conflicts_rejected=3,
            concurrent_commits=1,
            verified_versions=3,
            replay="idempotent",
        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        print(json.dumps(run()))
    elif sys.argv[2] == "race":
        try:
            edit(Path(sys.argv[1]), sys.argv[3], 2, int(sys.argv[3]))
        except ValueError:
            sys.exit(9)
    else:
        edit(Path(sys.argv[1]), "r2", 1, 1000, sys.argv[2])
