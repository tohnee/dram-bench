"""B115 SiGe trial. Infer strict-gate intervals from the published raster, preserving censoring."""

import io

from v11.core import output, require

from v13.assets import source


def replay():
    import numpy as np
    import pymupdf
    from PIL import Image

    with pymupdf.open(source("B115"), filetype="pdf") as doc:
        ref = doc[3].get_images()[0][0]
        a = np.asarray(
            Image.open(io.BytesIO(doc.extract_image(ref)["image"])).convert("RGB")
        )
    require(a.shape == (1145, 914, 3))

    def centers(k):
        mask = (
            (a[:, :, k] > 180) & (a[:, :, 2 - k] < 105) & (a[:, :, 1] < 110)
        ).astype(int)
        ys = np.arange(42, 463)[:, None, None]
        u, v = np.mgrid[-4:5, -4:5]
        ring = np.maximum(abs(u), abs(v)) == 3
        # Score marker perimeter against its nominally white center.
        coef = ring.astype(float) - 1.5 * (np.maximum(abs(u), abs(v)) < 3)
        y = None
        for i in range(1, 51):
            x = 122 + i * 14
            if k == 0 and i == 25:  # red peak outside the plot area
                yield None
                continue
            if i == 50:
                # Axis obscures the last marker. Use just the preceding visible stroke.
                require(y is not None)
                val = np.flatnonzero(mask[50:453, 819]) + 50
                val = [
                    z
                    for z in val
                    if abs(z - (236 if k == 0 else 410)) > 2 and abs(z - y) <= 30
                ]
                yield int(np.median(val)) if val else None
                continue
            candidates = []
            for dx in (-1, 0, 1):
                score = (mask[ys + u, x + dx + v] * coef).sum(axis=(1, 2))
                candidates.append((float(score.max()), int(ys[score.argmax(), 0, 0])))
            best, y = max(candidates)
            yield y if best >= 9 else None

    red, blue = list(centers(0)), list(centers(2))

    def classify(y, z, pixels):
        if (y is not None and y >= 236 + pixels) or (
            z is not None and z <= 410 - pixels
        ):
            return "fail"
        if None in (y, z) or y >= 236 - pixels or z <= 410 + pixels:
            return "unresolved"
        return "pass"

    stats = []
    for eps in [0, 1, 2, 3]:
        states = [classify(y, z, eps) for y, z in zip(red, blue)]
        stats.append(
            {
                "tolerance_px": eps,
                "certain": states.count("pass"),
                "possible": 50 - states.count("fail"),
                "first_certain": next(
                    (i for i, s in enumerate(states, 1) if s == "pass"), None
                ),
                "uncertain": [i for i, s in enumerate(states, 1) if s == "unresolved"],
            }
        )
    return {
        "iterations": 50,
        "missing_centers": [i for i, p in enumerate(zip(red, blue), 1) if None in p],
        "bounds": stats,
        "printed_first": 27,
        "printed_count": 17,
        "simulator_runs": 0,
    }


if __name__ == "__main__":
    output(replay())
