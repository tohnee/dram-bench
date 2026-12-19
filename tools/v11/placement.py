"""B057. Macro geometry only, no pin access, routing or physical signoff."""

import re, itertools
from decimal import Decimal
from v11.core import V, require, output


def extract(f):
    text = f.read_text()
    dbu = int(re.search(r"UNITS DISTANCE MICRONS (\d+)", text)[1])
    sizes = {}
    for lef in sorted((f.parents[1] / "lef").glob("*.lef")):
        name, w, h = re.search(
            r"MACRO (\S+).*?SIZE ([\d.]+) BY ([\d.]+)", lef.read_text(), re.S
        ).groups()
        sizes[name] = (int(Decimal(w) * dbu), int(Decimal(h) * dbu))
    rows = [
        tuple(map(int, z))
        for z in re.findall(
            r"^ROW \S+ \S+ (\d+) (\d+) \S+ DO (\d+) BY 1 STEP (\d+) 0", text, re.M
        )
    ]
    x, y, n, step = rows[0]
    pitch = rows[1][1] - y
    require(all(r == (x, y + i * pitch, n, step) for i, r in enumerate(rows)))
    components = text.split("\nCOMPONENTS ")[1].split("END COMPONENTS")[0]
    macros = {
        n: sizes[t]
        for n, t in re.findall(r"^\s*-\s+(\S+)\s+(\S+)", components, re.M)
        if t in sizes
    }
    require(len(macros) == {"VeriGPU": 12, "vga_lcd": 62}[f.parents[1].name])
    nets = []
    for net in text.split("\nNETS ")[1].split("END NETS")[0].split(";"):
        use = set(re.findall(r"\(\s+(\S+)\s+\S+\s+\)", net)) & macros.keys()
        if len(use) > 1:
            nets.append(sorted(use))
    return macros, (n * step, len(rows) * pitch), nets, dbu


def score(macros, core, nets, dbu, positions):
    require(positions.keys() == macros.keys())
    require(
        all(len(t) == 2 and all(type(v) is int for v in t) for t in positions.values())
    )

    def overlap(i, j):
        return all(
            positions[i][a] < positions[j][a] + macros[j][a]
            and positions[j][a] < positions[i][a] + macros[i][a]
            for a in [0, 1]
        )

    outside = sum(
        any(pos[a] < 0 or pos[a] + macros[k][a] > core[a] for a in [0, 1])
        for k, pos in positions.items()
    )
    conflicts = sum(overlap(i, j) for i, j in itertools.combinations(macros, 2))
    length = None
    if not outside and not conflicts:
        length = 0
        for net in nets:
            for a in [0, 1]:
                centers = [positions[k][a] + macros[k][a] / 2 for k in net]
                length += (max(centers) - min(centers)) / dbu
    return dict(outside=outside, overlap_pairs=conflicts, macro_center_hpwl_um=length)


def pack(macros, core, axis):
    p = {}
    for k in sorted(macros, key=lambda i: (-macros[i][1 - axis], -macros[i][axis], i)):
        xs = {0}
        ys = {0}
        for t, (x, y) in p.items():
            xs.add(x + macros[t][0])
            ys.add(y + macros[t][1])
        sizes = {t: macros[t] for t in [*p, k]}
        for pos in sorted(
            itertools.product(xs, ys), key=lambda z: (z[1 - axis], z[axis])
        ):
            if any(pos[a] + macros[k][a] > core[a] for a in [0, 1]):
                continue
            if all(
                any(
                    pos[a] >= q[a] + sizes[t][a] or q[a] >= pos[a] + sizes[k][a]
                    for a in [0, 1]
                )
                for t, q in p.items()
            ):
                p[k] = pos
                break
        if k not in p:
            return None
    return p


def replay():
    rows = {}
    for f in sorted((V / "place").glob("*/def/*.def")):
        m, c, n, d = extract(f)
        row = dict(
            macros=len(m),
            shared_nets=len(n),
            core_dbu=list(c),
            dbu_per_um=d,
            collapsed=score(m, c, n, d, dict.fromkeys(m, (0, 0))),
        )
        for i in [0, 1]:
            p = pack(m, c, i)
            row["xy"[i]] = score(m, c, n, d, p) if p is not None else "packing_failed"
        rows[f.parents[1].name + "/" + f.name] = row
    require(len(rows) == 4)
    return rows


if __name__ == "__main__":
    output(replay())
