"""Digitize the SHARP paper's published curves; no instrument or SHARP code involved."""

from statistics import mean

from v11.core import output, require

from v13.assets import source


def crossing(items, y):
    # Vector paths are leftward cubic Bezier segments. Exclude unsupported extrapolation.
    segs = [v for v in items if min(v[1].y, v[-1].y) <= y <= max(v[1].y, v[-1].y)]
    if not segs:
        return None
    _, a, b, c, d = segs[0]
    require(a.y < d.y and a.x > d.x and a.y <= b.y <= c.y <= d.y)
    lo = 0.0
    hi = 1.0
    for _ in range(40):
        t = (lo + hi) / 2
        q = (
            a * ((1 - t) ** 3)
            + b * (3 * t * (1 - t) ** 2)
            + c * (3 * t * t * (1 - t))
            + d * (t**3)
        )
        if q.y > y:
            hi = t
        else:
            lo = t
    return q.x


def replay():
    import pymupdf

    with pymupdf.open(source("B116"), filetype="pdf") as doc:
        shifts = doc[35].get_drawings()
        curves = doc[36].get_drawings()
        require(len(shifts) == 522 and len(curves) == 333)
    rows = []
    all_errors = []
    for i in range(9):
        temp, stack = divmod(i, 3)
        p = curves[i * 37 : (i + 1) * 37]
        # Fig S8 x tick marks -1V to +1V; 30 uA dashed reference.
        x0, x1 = p[4]["items"][0][1].x, p[4]["items"][4][1].x
        y = p[2]["items"][4][1].y
        require(
            abs(p[29]["rect"].y0 - y) < 1
            and p[27]["color"] == p[30]["fill"]
            and p[28]["color"] == p[35]["fill"]
        )
        series = [p[27], *p[5:27], p[28]]
        require(len(series) == 24 and all(len(z["items"]) == 19 for z in series))
        v = [crossing(z["items"], y) for z in series]
        require(v[0] is not None)
        delta = [
            (a - v[0]) * 2000 / (x1 - x0) if a is not None else None for a in v[1:]
        ]
        # Fig S7 top panels, origin at upper left. Markers 18..22 denote five holdouts.
        b = stack * 83
        frame = shifts[b]["rect"]
        ymax, ymin = [(400, -800), (250, -1250), (250, -1500)][stack]
        dots = shifts[b + 8 + 23 * temp : b + 8 + 23 * (temp + 1)]
        require(
            len(dots) == 23
            and all(z["type"] == "fs" and len(z["items"]) == 4 for z in dots)
        )
        require(
            all(z["rect"].width > 2 for z in dots[-5:])
            and all(z["rect"].width < 2 for z in dots[:-5])
        )
        ref = [
            ymax
            - (z["rect"].y0 + z["rect"].y1 - 2 * frame.y0)
            / 2
            / frame.height
            * (ymax - ymin)
            for z in dots
        ]
        errors = [abs(v - w) if v is not None else None for v, w in zip(delta, ref)]
        all_errors.extend(errors)
        rows.append(
            {
                "stack": ["AH", "H", "NH"][stack],
                "condition": ["RT", "80C", "120C"][temp],
                "shift_mV": [None if x is None else round(x, 2) for x in delta],
                "figure_mV": [round(x, 2) for x in ref],
                "errors_mV": [None if e is None else round(e, 2) for e in errors],
            }
        )

    def score(e):
        vals = [x for x in e if x is not None]
        return {
            "total": len(e),
            "readable": len(vals),
            "within10mV": sum(x <= 10 for x in vals),
            "mae_mV": round(mean(vals), 3),
        }

    return {
        "curves": 216,
        "rows": rows,
        "all": score(all_errors),
        "holdout": score([e for j, e in enumerate(all_errors) if j % 23 >= 18]),
        "source": "Supplementary Figures 7 and 8, same experiment",
        "instrument_runs": 0,
    }


if __name__ == "__main__":
    output(replay())
