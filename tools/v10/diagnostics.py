"""Describe sensitivity to cluster removal. No independent observation claims or cross-model rankings."""

from statistics import mean

from v10 import phm
from v10.core import D, R, output, read, require


def paired(a, b):
    require(a.keys() == b.keys() and len(a) >= 2)
    delta = {k: a[k] - b[k] for k in a}
    return dict(
        average=mean(delta.values()),
        clusters=len(a),
        delta=delta,
        leave_one_out={k: mean(v for t, v in delta.items() if k != t) for k in delta},
        minimum_two_sided_sign_p=min(1, 2 ** (1 - len(a))),
    )


def replay():
    plan = read(D / "protocol.json")["tasks"]
    actual = read(R / "pilot.json")["providers"]["OpenAI"]
    t = actual["transfer"]["metrics"]
    control = plan["transfer"]["controls"]["condition_mean"]
    vendors = paired(t["by_vendor"], control["by_vendor"])
    debt = [(e - control["per_module"][k]) for k, e in t["per_module"].items()]
    xs, y, c = phm.prepare()
    pred = actual["phm"]["predictions"]
    sh = []
    for prefix in ["08", "09", "10"]:
        keep = [
            (a, p, r)
            for b, v, w in zip(y, pred, c["centroid"], strict=True)
            for a, p, r in zip(b, v, w, strict=True)
            if not a[0].startswith(prefix)
        ]
        rows, p, base = map(list, zip(*keep))
        trial = phm.score([rows], [p])["all_modes"]
        simple = phm.score([rows], [base])["all_modes"]
        sh.append(
            dict(
                omitted=prefix,
                trial=trial,
                centroid=simple,
                delta_ap=trial["ap"] - simple["ap"],
            )
        )
    return dict(
        enterprise="pending",
        rankable=False,
        transfer=dict(
            vendors=vendors,
            improved=sum(v < 0 for v in debt),
            tied=debt.count(0),
            worse=sum(v > 0 for v in debt),
            module_mae_change=mean(debt),
            brier_change=t["event_brier"] - control["event_brier"],
        ),
        phm_leave_group_out=sh,
    )


if __name__ == "__main__":
    output(replay())
