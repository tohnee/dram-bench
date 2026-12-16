"""SQLite ECOs using real GDS streams. Each stage reopens a persisted file."""

import json, tempfile, subprocess
from pathlib import Path
import box

COMMON = """Write Python 3.13 function apply(conn, req) using sqlite3 connection (autocommit isolation_level=None, no open transaction) and klayout.db 0.30.5. Tables designs(name TEXT PRIMARY KEY, rev INTEGER, gds BLOB) and ops(token TEXT PRIMARY KEY, name TEXT, rev INTEGER). req contains name, token (globally unique for this immutable request), expected (current revision) and task fields. Use one explicit BEGIN IMMEDIATE transaction, updating only that design's GDS and rev (+1), then INSERT the token, name and new rev into ops. If token already recorded for that name return 'already' even on stale replay. Other token owner, missing design or stale expected revision: return 'conflict'. Any failure including SQLite trigger abort must roll back all changes, propagate exception and leave connection clean for retry. On commit return 'ok'. Never close connection, change schema, disable triggers or print. GDS read/write via unique temporary files allowed. Integer DBU, preserve units, hierarchy, all unrelated layers and existing geometry. Author two independent full scripts."""
TASKS = {
    "vias": """Add square vias to top cell TOP on layer 11/0. req['points'] is a list of [x,y] lower-left corners, req['side'] positive integer, req['gap'] nonnegative. Existing vias and new accepted boxes must not be duplicated (same box). Do not add a via if its gap-enlarged box overlaps with nonzero area any shape on layer 40/0 recursively under TOP in top coordinates. Touching is legal. Other spacing and overlap constraints out of scope. Obstacles are boxes. An operation with zero eligible points still commits.""",
    "eco": """TOP contains two separate non-array, unrotated instances of shared leaf cell BIT. req['at'] is [x,y] absolute DBU translation of the instance to patch. Clone BIT as cell named req['clone'] (fresh valid name), retaining every old shape and layer. Retarget just the selected instance, preserving translation. In clone only, replace all shapes on 12/0 by a single box req['box'] = [left,bottom,right,top] in LOCAL coordinates. Original leaf, other instance and TOP shapes stay unchanged. Raise ValueError and roll back if no instance matches.""",
}


def public():
    return {"instructions": COMMON, "tasks": TASKS}


# This worker builds fixtures and inspects states, without importing submitted code.
CONTROL = r'''
import sqlite3,sys,json,os,base64,hashlib
import klayout.db as db
from pathlib import Path
op,kind,seed,encoded=json.load(sys.stdin)
d=Path('/tmp/design.db')
def digest(v):return hashlib.sha256(v).hexdigest()
def stream(layout):
    layout.write('/tmp/top.gds')
    return Path('/tmp/top.gds').read_bytes()
if op=="init":
    c=sqlite3.connect(d)
    c.executescript("""CREATE TABLE designs(name TEXT PRIMARY KEY,rev INTEGER,gds BLOB);
CREATE TABLE ops(token TEXT PRIMARY KEY,name TEXT,rev INTEGER);
CREATE TABLE faults(active INTEGER);
INSERT INTO faults VALUES(0);
CREATE TRIGGER fail_on_journal BEFORE INSERT ON ops WHEN (SELECT active FROM faults)=1
BEGIN SELECT RAISE(ABORT,'journal unavailable'); END;""")
    l=db.Layout();l.dbu=0.002
    top=l.create_cell("TOP"); child=l.create_cell("BIT")
    for li,b in [(12,(1,4,15,26)),(13,(-3,-8,7,6)),(40,(0,0,20,20))]:child.shapes(l.layer(li,0)).insert(db.Box(*b))
    for x,y in [(seed,30),(-70,150)]:top.insert(db.CellInstArray(child.cell_index(),db.Trans(x,y)))
    for li,b in [(11,(60,90,68,98)),(40,(250,200,290,240)),(9,(-100,-100,150,90))]:top.shapes(l.layer(li,0)).insert(db.Box(*b))
    g=stream(l)
    c.executemany("INSERT INTO designs VALUES(?,?,?)",[("D",3,g),("Q",9,g)])
    c.execute("INSERT INTO ops VALUES('old','Q',9)")
    c.commit();c.close()
    print(base64.b64encode(d.read_bytes()).decode())
else:
    d.write_bytes(base64.b64decode(encoded,validate=True))
    c=sqlite3.connect("file:/tmp/design.db?mode=ro&immutable=1",uri=True)
    c.execute("PRAGMA trusted_schema=off")
    assert c.execute('PRAGMA integrity_check').fetchone()==('ok',)
    ds=c.execute('SELECT name,rev,gds FROM designs ORDER BY name').fetchall()
    blobs=[[name,rev,digest(g)] for name,rev,g in ds]
    Path('/tmp/top.gds').write_bytes(ds[0][2])
    l=db.Layout();l.read('/tmp/top.gds')
    cells={}
    for cell in l.each_cell():
        shapes=[]
        for ix in l.layer_indexes():
            for shape in cell.shapes(ix).each():
                assert shape.is_box()
                b=shape.box;info=l.get_info(ix)
                shapes.append([info.layer,info.datatype,b.left,b.bottom,b.right,b.top])
        cells[cell.name]=dict(shapes=sorted(shapes),instances=sorted([[i.cell.name,i.trans.disp.x,i.trans.disp.y,i.trans.angle,i.trans.is_mirror(),i.size()] for i in cell.each_inst()]))
    print(json.dumps(dict(dbu=l.dbu,cells=cells,blobs=blobs,ops=c.execute("select * from ops order by token").fetchall(),schema=c.execute("select sql from sqlite_master order by name").fetchall(),fault=c.execute("select * from faults").fetchall())))
'''
RUN = r"""
import json,sqlite3,sys,base64
from pathlib import Path
import candidate
blob,req,fault=json.load(sys.stdin)
p=Path('/tmp/work.db');p.write_bytes(base64.b64decode(blob))
c=sqlite3.connect(p,isolation_level=None)
c.execute('update faults set active=?',(int(fault),))
try:result=candidate.apply(c,req)
except Exception as e:result='error:'+type(e).__name__
if c.in_transaction:result='dirty'
c.close()
print(json.dumps([result,base64.b64encode(p.read_bytes()).decode()]))
"""


def worker(code, args, work=None):
    r = box.run(["python3", "-c", code], work, json.dumps(args), timeout=12)
    if r.returncode:
        raise ValueError(r.stderr[-280:])
    return r.stdout.strip()


def expected(base, kind, seed, req):
    import copy

    e = copy.deepcopy(base)
    e["blobs"][0][1] = 4
    e["ops"].append([req["token"], "D", 4])
    e["ops"].sort()
    cells = e["cells"]
    if kind == "vias":
        for x, y in {(seed - 10, 33), (111, 125), (292, 200), (-56, 172)}:
            cells["TOP"]["shapes"].append([11, 0, x, y, x + 8, y + 8])
        cells["TOP"]["shapes"].sort()
    else:
        new = copy.deepcopy(cells["BIT"])
        new["shapes"] = [s for s in new["shapes"] if s[0] != 12] + [
            [12, 0, *req["box"]]
        ]
        new["shapes"].sort()
        cells[req["clone"]] = new
        for inst in cells["TOP"]["instances"]:
            if inst[1:3] == req["at"]:
                inst[0] = req["clone"]
        cells["TOP"]["instances"].sort()
    return e


def scenario(kind, seed, d):
    req = dict(name="D", expected=3, token="job_" + str(seed))
    if kind == "vias":
        req.update(
            points=[
                [seed - 10, 33],
                [seed - 9, 33],
                [seed + 4, 35],
                [-56, 172],
                [-62, 154],
                [60, 90],
                [111, 125],
                [111, 125],
                [292, 200],
                [291, 200],
                [253, 201],
            ],
            side=8,
            gap=2,
        )
    else:
        req.update(
            at=[seed, 30] if seed == 7 else [-70, 150],
            clone="E" + str(seed),
            box=[-4, 1, seed + 21, 120],
        )
    blob = worker(CONTROL, ["init", kind, seed, ""])

    def state(blob):
        return json.loads(worker(CONTROL, ["state", kind, seed, blob]))

    base = state(blob)
    after = expected(base, kind, seed, req)
    stages = [
        ("stale", req | {"expected": 2}, "conflict"),
        ("wrong_owner", req | {"token": "old"}, "conflict"),
    ]
    if kind == "eco":
        stages.append(("bad_target", req | {"at": [777, 999]}, "error:ValueError"))
    stages.extend(
        [
            ("failure", req, "error:IntegrityError"),
            ("retry", req, "ok"),
            ("replay", req, "already"),
            ("repeat", req, "already"),
        ]
    )
    log = []
    for stage, q, want in stages:
        actual, blob = json.loads(worker(RUN, [blob, q, stage == "failure"], d))
        result = state(blob)
        target = after if stage in {"retry", "replay", "repeat"} else base
        if stage == "retry":
            after["blobs"][0][2] = result["blobs"][0][2]
        target["fault"] = [[int(stage == "failure")]]
        fields = [k for k in target if target[k] != result[k]]
        log.append(dict(step=stage, status=actual, unexpected=fields))
        if actual != want or fields:
            break
    return dict(
        passed=len(log) == len(stages) and not fields and actual == want, steps=log
    )


def grade(kind, source):
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "candidate.py").write_text(source)
        try:
            checks = [scenario(kind, i, d) for i in (7, 162)]
        except (ValueError, subprocess.TimeoutExpired, TypeError) as e:
            return dict(passed=False, stage="worker", detail=str(e)[:250])
    return dict(passed=all(x["passed"] for x in checks), checks=checks)
