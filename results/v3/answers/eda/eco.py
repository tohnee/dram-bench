from pathlib import Path
from tempfile import TemporaryDirectory

import klayout.db as db


def _find_instance(top, bit, at):
    x, y = at
    if top is not None and bit is not None:
        for instance in top.each_inst():
            if instance.cell_index == bit.cell_index():
                disp = instance.trans.disp
                if disp.x == x and disp.y == y:
                    return instance
    raise ValueError("No BIT instance at the requested translation")


def _patch(gds, req):
    with TemporaryDirectory() as directory:
        source = Path(directory) / "source.gds"
        output = Path(directory) / "output.gds"
        source.write_bytes(gds)
        layout = db.Layout()
        layout.read(str(source))
        top = layout.cell("TOP")
        bit = layout.cell("BIT")
        target = _find_instance(top, bit, req["at"])
        clone = layout.create_cell(req["clone"])
        clone.copy_shapes(bit)
        shapes = clone.shapes(layout.layer(12, 0))
        shapes.clear()
        shapes.insert(db.Box(*req["box"]))
        target.cell_index = clone.cell_index()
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
