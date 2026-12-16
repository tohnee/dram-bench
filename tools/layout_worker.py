"""Evaluate only the expression subset in an isolated process. No oracle enters this process."""

import ast
import json
import sys

import klayout.db as db


def load(src):
    tree = ast.parse(src, mode="eval")
    if len(src) > 1100 or len(list(ast.walk(tree))) > 150:
        raise ValueError("size")
    allowed = set(
        "Region Box Trans Vector begin_shapes_rec layer area perimeter dbu sized moved merged bbox width height is_empty each count size inside interacting selected_interacting and_ or_ not_ xor transformed length".split()
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("name")
        if isinstance(node, ast.Attribute) and node.attr not in allowed:
            raise ValueError("attribute")
        if isinstance(
            node,
            (ast.NamedExpr, ast.Lambda, ast.JoinedStr, ast.Pow, ast.LShift, ast.RShift),
        ):
            raise ValueError("operation")
        if isinstance(node, ast.Constant) and type(node.value) not in (
            float,
            int,
            bool,
            type(None),
        ):
            raise ValueError("type")
    return compile(tree, "task", "eval")


def fixture(t):
    ly = db.Layout()
    ly.dbu = t["dbu"]
    top = ly.create_cell("BANK")
    child = ly.create_cell("SUB")
    for i, key in enumerate("ABC", 1):
        ix = ly.layer(i, 0)
        for group, cell in [("child", child), ("top", top)]:
            for b in t[group][key]:
                cell.shapes(ix).insert(db.Box(*b))
    for x, y in t["at"]:
        top.insert(db.CellInstArray(child.cell_index(), db.Trans(x, y)))
    ly.write("/tmp/in.gds")
    ly = db.Layout()
    ly.read("/tmp/in.gds")
    top = ly.cell("BANK")
    env = dict(
        db=db, ly=ly, top=top, trace=t["trace"], W=db.Region(db.Box(*t["window"]))
    )
    for i, key in enumerate("ABC", 1):
        ix = ly.layer(i, 0)
        env["i" + key] = ix
        if t["preload"]:
            env[key] = db.Region(top.begin_shapes_rec(ix)).merged()
    env["__builtins__"] = {
        x.__name__: x
        for x in (
            min,
            max,
            sum,
            len,
            abs,
            round,
            zip,
            enumerate,
            range,
            int,
            float,
            any,
            all,
            sorted,
        )
    }
    return env


def canonical(v):
    if type(v) in (int, float):
        return v
    if not isinstance(v, db.Region):
        raise ValueError("return type")
    # Round trip the candidate output through a new GDS before exporting polygon boundaries.
    l = db.Layout()
    cell = l.create_cell("OUT")
    cell.shapes(l.layer(9, 0)).insert(v)
    l.write("/tmp/out.gds")
    read = db.Layout()
    read.read("/tmp/out.gds")
    r = db.Region(read.top_cell().begin_shapes_rec(read.layer(9, 0)))
    polys = []
    for poly in r.each_merged():
        rings = [list(poly.each_point_hull())] + [
            list(poly.each_point_hole(i)) for i in range(poly.holes())
        ]
        polys.append([[[p.x, p.y] for p in ring] for ring in rings])
    return polys


def main():
    data = json.load(sys.stdin)
    try:
        expr = load(data["source"])
        results = [canonical(eval(expr, fixture(f))) for f in data["fixtures"]]
        print(json.dumps(dict(actual=results), allow_nan=False))
    except (Exception, MemoryError) as e:
        print(json.dumps(dict(error=type(e).__name__)))


if __name__ == "__main__":
    main()
