from pathlib import Path
from tempfile import TemporaryDirectory

import klayout.db as db


def _eligible(top, via_layer, obstacle_layer, req):
    existing = db.Region(top.begin_shapes_rec(via_layer))
    seen = set()
    for polygon in existing.each():
        if polygon.is_box():
            box = polygon.bbox()
            seen.add((box.left, box.bottom, box.right, box.top))

    obstacles = db.Region(top.begin_shapes_rec(obstacle_layer))
    side, gap = req["side"], req["gap"]
    accepted = []
    for x, y in req["points"]:
        right, upper = x + side, y + side
        coords = (x, y, right, upper)
        if coords in seen:
            continue
        window = db.Box(x - gap, y - gap, right + gap, upper + gap)
        if not (obstacles & db.Region(window)).is_empty():
            continue
        seen.add(coords)
        accepted.append(db.Box(*coords))
    return accepted


def _patch(gds, req):
    with TemporaryDirectory() as directory:
        source = Path(directory) / "source.gds"
        output = Path(directory) / "output.gds"
        source.write_bytes(gds)
        layout = db.Layout()
        layout.read(str(source))
        top = layout.cell("TOP")
        via_layer = layout.layer(11, 0)
        obstacle_layer = layout.layer(40, 0)
        boxes = _eligible(top, via_layer, obstacle_layer, req)
        for box in boxes:
            top.shapes(via_layer).insert(box)
        layout.write(str(output))
        return output.read_bytes()


def apply(conn, req):
    name, token = req["name"], req["token"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        owner = conn.execute(
            "SELECT name FROM ops WHERE token = ?", (token,)
        ).fetchone()
        if owner is not None:
            conn.execute("ROLLBACK")
            return "already" if owner[0] == name else "conflict"

        row = conn.execute(
            "SELECT rev, gds FROM designs WHERE name = ?", (name,)
        ).fetchone()
        if row is None or row[0] != req["expected"]:
            conn.execute("ROLLBACK")
            return "conflict"

        rev = row[0] + 1
        gds = _patch(row[1], req)
        updated = conn.execute(
            "UPDATE designs SET gds = ?, rev = ? WHERE name = ?",
            (gds, rev, name),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Design update was ignored")
        logged = conn.execute(
            "INSERT INTO ops (token, name, rev) VALUES (?, ?, ?)",
            (token, name, rev),
        )
        if logged.rowcount != 1:
            raise RuntimeError("Operation insert was ignored")
        conn.execute("COMMIT")
        return "ok"
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
