"""Offline engineering diagnostics. Public calibration only, no external calls."""

import sys

from v11.core import output, read, require

from v15.pack import R


def mark(pred):
    require(
        type(pred) == dict and set(pred) == {"write", "clock", "exceptions", "state"}
    )
    writes = read(R / "burst.json")
    selected = pred["write"]
    require(
        type(selected) == list
        and 1 <= len(selected) <= 2
        and all(type(i) == int and 0 <= i < len(writes["inputs"]) for i in selected)
    )
    require(len(set(selected)) == len(selected))
    kills = sum(not set(f).isdisjoint(selected) for f in writes["kill"])
    expected = {
        "clock": {
            k: v["clock_only"] for k, v in read(R / "clock.json")["trials"].items()
        },
        "exceptions": {
            k: v["preserves_edges"] for k, v in read(R / "clock.json")["trials"].items()
        },
        "state": {
            f"{v['block']}:{v['period']}:{v['case']}": v["state_equal"]
            for v in read(R / "state.json")["rows"]
            if v["case"] != "reference"
        },
    }
    result = {"write": {"detected": kills, "total": 17}}
    for key, y in expected.items():
        xs = pred[key]
        require(
            type(xs) == dict
            and xs.keys() == y.keys()
            and all(type(x) == bool for x in xs.values())
        )
        result[key] = {
            "correct": sum(xs[k] == v for k, v in y.items()),
            "total": len(y),
            "unsafe_accepted": sum(xs[k] and not v for k, v in y.items()),
        }
    return result


def sample():
    trials = read(R / "clock.json")["trials"]
    rows = read(R / "state.json")["rows"]
    return {
        "write": [0],
        "clock": {k: v["clock_only"] for k, v in trials.items()},
        "exceptions": {k: v["clock_only"] for k, v in trials.items()},
        "state": {
            f"{v['block']}:{v['period']}:{v['case']}": v["path_equal"]
            for v in rows
            if v["case"] != "reference"
        },
    }


def replay():
    weak = sample()
    good = sample()
    good["write"] = read(R / "burst.json")["minimum_short"]
    good["exceptions"] = {
        k: v["preserves_edges"] for k, v in read(R / "clock.json")["trials"].items()
    }
    good["state"] = {
        f"{v['block']}:{v['period']}:{v['case']}": v["state_equal"]
        for v in read(R / "state.json")["rows"]
        if v["case"] != "reference"
    }
    return {"weak": mark(weak), "answer_key": mark(good), "official": False}


if __name__ == "__main__":
    output(
        replay()
        if len(sys.argv) == 1
        else sample()
        if sys.argv[1] == "sample"
        else mark(read(sys.argv[1]))
    )
