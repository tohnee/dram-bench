"""Query upstream nets for every registered point. The questions are local."""

import importlib
import json
import sys
from copy import deepcopy

from v5 import dram_native as d


def observe(profiles):
    prototypes = {}
    out = {}
    last = None
    for row in d.plan(profiles):
        label = row["id"].split("/")[0]
        family = label.split("_")[0] if label in d.MODIFIED else label
        if label not in prototypes:
            specs = importlib.import_module("drampyml.memspecs." + family.split("_")[0])
            settings = dict(getattr(specs, profiles[family]["spec"]))
            settings.update(d.MODIFIED.get(label, {}))
            create = importlib.import_module(
                "drampyml.standards." + family
            ).create_standard
            prototypes[label] = create(settings).petri_net
        state = (label, row["prefix"])
        if state != last:
            net = deepcopy(prototypes[label])
            for t, action in row["prefix"]:
                d.issue(net, action, t)
            last = state
        ids = d.transitions(net, row["query"])
        result = []
        for tick in row["ticks"]:
            net.current_time = tick
            result.append(any(net.can_fire_transition(i) for i in ids))
        out[row["id"]] = result
    return out


if __name__ == "__main__":
    print(json.dumps(observe(json.load(sys.stdin))))
