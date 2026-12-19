"""Private signed v16 intake for per-die prospective cases. This code cannot grant production approval.

The separate plan pin must have been placed in custody before any follow-up was
revealed. Both reviewers sign both pins. Neither role is a model submitter.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from v6.seal import private, unique, valid
from v10.custody import canonical
from v11.core import bounded, encode, output, require, sha
from v12.field import FAMILIES
from v14.risk import rate


def exact(obj, keys):
    require(type(obj) is dict and set(obj) == set(keys.split()))


def integer(x):
    require(type(x) is int and x >= 0)
    return x


def message(role, plan_pin, adjudication_pin):
    require(role in ("QA", "FA") and valid(plan_pin) and valid(adjudication_pin))
    return encode(
        {
            "schema": "dram-incident-v16",
            "role": role,
            "plan_sha256": plan_pin,
            "adjudication_sha256": adjudication_pin,
        }
    )


def reviews(signatures, pins, qa_key, fa_key):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    require(valid(qa_key) and valid(fa_key) and qa_key != fa_key)
    exact(signatures, "QA FA")
    for role, key in (("QA", qa_key), ("FA", fa_key)):
        signature = signatures[role]
        require(type(signature) is str and len(signature) == 128)
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
                bytes.fromhex(signature), message(role, *pins)
            )
        except InvalidSignature:
            raise ValueError("Invalid external review") from None


class Evidence:
    """Read hashes and parse the very same bytes. Resolve paths inside a sealed root only."""

    def __init__(self, directory):
        self.root = private(directory)
        self.seen = set()
        require(self.root.is_dir())

    def load(self, name):
        p = Path(name)
        require(not p.is_absolute())
        absolute = (self.root / p).resolve(strict=True)
        require(absolute.is_relative_to(self.root) and absolute.is_file())
        raw = absolute.read_bytes()
        require(raw)
        return raw

    def original(self, ref, as_json=False):
        exact(ref, "file sha256")
        require(type(ref["file"]) is str and valid(ref["sha256"]))
        raw = self.load(ref["file"])
        pin = sha(raw)
        require(pin == ref["sha256"] and pin not in self.seen)
        self.seen.add(pin)
        if as_json:
            return json.loads(raw, object_pairs_hook=unique)
        return pin

    def pinned(self, name, pin):
        return self.original({"file": name, "sha256": pin}, True)


class Lineage:
    """Connected components for shared physical and incident exposures, not site or product."""

    def __init__(self):
        self.parents = {}

    def root(self, key):
        self.parents.setdefault(key, key)
        while self.parents[key] != key:
            self.parents[key] = self.parents[self.parents[key]]
            key = self.parents[key]
        return key

    def join(self, die, kind, value):
        a, b = self.root(("die", die)), self.root((kind, canonical(value)))
        if a != b:
            self.parents[a] = b

    def group(self, die):
        return self.root(("die", die))


def baseline(ev, plan, graph, units, decisions):
    """Classify *before* follow-up. No legacy negative or absent history can establish first onset."""
    modes = {die: "history_unknown" for die in decisions}
    prior_parents = set()
    if "history_source" not in plan:
        return modes, prior_parents
    source = ev.original(plan["history_source"], True)
    require(type(source) is list)
    covered = set()
    t = plan["decision_hour"]
    for z in source:
        exact(z, "die from_hour through_hour continuous replaced observations")
        die = canonical(z["die"])
        require(die in decisions and die not in covered)
        covered.add(die)
        u = units[die]
        start = integer(z["from_hour"])
        end = integer(z["through_hour"])
        require(
            u["start_hour"] <= start <= end <= t
            and type(z["continuous"]) is bool
            and type(z["replaced"]) is bool
        )
        require(type(z["observations"]) is list)
        clear = (
            start == u["start_hour"]
            and start < t
            and end == t
            and z["continuous"]
            and not z["replaced"]
        )
        previous = False
        seen = set()
        for o in z["observations"]:
            exact(o, "hour known_at truth parent exposure")
            h = integer(o["hour"])
            require(start <= h <= end and h <= integer(o["known_at"]) <= t)
            require(o["truth"] in ("clear", "failure", "unknown"))
            parent = canonical(o["parent"])
            require((parent, h) not in seen)
            seen.add((parent, h))
            prior_parents.add(parent)
            graph.join(die, "case", parent)
            graph.join(die, "exposure", o["exposure"])
            previous |= o["truth"] == "failure"
            clear &= o["truth"] == "clear"
        require(u["prior_failure"] == previous)
        if previous and not z["replaced"]:
            modes[die] = "recurrence"
        elif clear:
            modes[die] = "first_risk"
    require(covered == set(decisions))
    return modes, prior_parents


def enrollment(ev, plan, graph):
    exact(
        plan,
        "schema scope track decision_hour horizon_hours trained_through unexposed rights_confirmed full_roster rights protocol roster roster_source decisions"
        + (" history_source" if "history_source" in plan else ""),
    )
    require(
        plan["schema"] == "dram-incident-v16" and plan["scope"] == "internal-review"
    )
    require(
        all(plan[k] is True for k in ("unexposed", "rights_confirmed", "full_roster"))
    )
    ev.original(plan["rights"])
    ev.original(plan["protocol"])
    track = plan["track"]
    require(track in ("same-site", "new-site", "held-product"))
    t = integer(plan["decision_hour"])
    require(integer(plan["horizon_hours"]) > 0 and integer(plan["trained_through"]) < t)
    roster = plan["roster"]
    require(type(roster) is list and type(plan["decisions"]) is list)
    require(encode(ev.original(plan["roster_source"], True)) == encode(roster))
    units = {}
    assignments = {}
    slots = set()
    by_side = {"test": [], "dev": []}
    test_strata = defaultdict(set)
    for row in roster:
        exact(
            row,
            "die lot wafer carrier position part family site design recipe start_hour split carrier_type prior_failure",
        )
        family = row["family"]
        require(
            family in FAMILIES
            and row["carrier_type"] == ("module" if family == "DDR5" else "stack")
        )
        require(type(row["prior_failure"]) is bool and integer(row["start_hour"]) <= t)
        require(
            not row["prior_failure"]
            or ("history_source" in plan and row["split"] == "test")
        )
        split = row["split"]
        require(split in by_side)
        u = {
            k: canonical(row[k])
            for k in (
                "die",
                "carrier",
                "wafer",
                "lot",
                "part",
                "design",
                "recipe",
                "site",
            )
        }
        die = u["die"]
        require(die not in units)
        u.update(
            split=split,
            family=family,
            start_hour=row["start_hour"],
            prior_failure=row["prior_failure"],
        )
        slot = (u["carrier"], integer(row["position"]))
        require(slot not in slots)
        slots.add(slot)
        # Compound identifiers are globally scoped within one submitted cohort.
        for k, parent in [
            ("wafer", u["lot"]),
            ("lot", family),
            ("part", family),
            ("carrier", (family, u["part"], u["site"])),
        ]:
            require(assignments.setdefault((k, u[k]), parent) == parent)
        for k in ("carrier", "lot", "wafer"):
            graph.join(die, k, u[k])
        units[die] = u
        by_side[split].append(u)
        if split == "test":
            test_strata[family, u["part"], u["design"], u["recipe"], u["site"]].add(
                u["lot"]
            )
    dev, test = by_side["dev"], by_side["test"]
    require(dev and test)
    # Cross-lot comparisons require at least two distinct lots under the same conditions.
    require(all(len(lots) >= 2 for lots in test_strata.values()))
    if track == "held-product":
        train_families = {r["family"] for r in dev}
        test_families = {r["family"] for r in test}
        require(
            len(test_families) == 1
            and len(train_families) == 2
            and train_families | test_families == set(FAMILIES)
        )
        for k in ("design", "part"):
            require({r[k] for r in dev}.isdisjoint(r[k] for r in test))
    else:
        design_keys = ("family", "part", "design", "recipe")
        if track == "same-site":
            design_keys += ("site",)
        else:
            require({r["site"] for r in dev}.isdisjoint(r["site"] for r in test))
        dev_profiles = {tuple(r[k] for k in design_keys) for r in dev}
        require(all(tuple(r[k] for k in design_keys) in dev_profiles for r in test))
    decisions = {}
    for d in plan["decisions"]:
        exact(d, "die release snapshot")
        die = canonical(d["die"])
        require(die not in decisions and die in units and units[die]["split"] == "test")
        require(type(d["release"]) is bool)
        snap = ev.original(d["snapshot"], True)
        exact(snap, "die feature_end features")
        require(
            canonical(snap["die"]) == die
            and units[die]["start_hour"] <= integer(snap["feature_end"]) <= t
        )
        require(
            type(snap["features"]) is list
            and snap["features"]
            and all(bounded(z, -1e100, 1e100) for z in snap["features"])
        )
        decisions[die] = d["release"]
    require(set(decisions) == {r["die"] for r in test})
    return units, decisions


def followup(ev, plan, outcomes, units):
    t = plan["decision_hour"]
    final = integer(outcomes["as_of_hour"])
    require(final >= t + plan["horizon_hours"])
    source = outcomes["followup"]
    require(
        type(source) is list
        and encode(ev.original(outcomes["followup_source"], True)) == encode(source)
    )
    ends = {}
    incomplete = set()
    ledger = {}
    for entry in source:
        die = canonical(entry["die"])
        require(die in units and die not in ends)
        u = units[die]
        if "history_source" in plan and u["split"] == "test":
            exact(entry, "die stop_hour complete replaced tickets")
            require(type(entry["complete"]) is bool and type(entry["replaced"]) is bool)
            if not entry["complete"] or entry["replaced"]:
                incomplete.add(die)
            tickets = entry["tickets"]
            require(
                type(tickets) is list
                and all(valid(v) for v in tickets)
                and len(tickets) == len(set(tickets))
            )
            ledger[die] = set(tickets)
        else:
            exact(entry, "die stop_hour")
        end = integer(entry["stop_hour"])
        require(u["start_hour"] < end <= final)
        require(end <= plan["trained_through"] if u["split"] == "dev" else t < end)
        ends[die] = end
    require(ends.keys() == units.keys())
    return ends, incomplete, ledger


def incidents(ev, plan, outcomes, units, ends, graph, prior_parents, ledger):
    """Count mother cases, preserving multiple die links and repeated observations."""
    t = plan["decision_hour"]
    target = t + plan["horizon_hours"]
    require(type(outcomes["cases"]) is list)
    parents = set(prior_parents)
    matched = defaultdict(set)
    observations = set()
    test_parents = set()
    linked = set()
    critical = defaultdict(set)
    bad = set()
    unknown = set()
    for row in outcomes["cases"]:
        exact(row, "ticket closure projection")
        ticket = ev.original(row["ticket"], True)
        close = ev.original(row["closure"], True)
        # A new pin on an altered projection does not change the original signed resolution.
        require(encode(row["projection"]) == encode(close))
        exact(ticket, "parent observations")
        exact(close, "parent ticket_sha256 resolved exposure source findings")
        # Independent structured export must agree with the adjudicated projection.
        raw = ev.original(close["source"], True)
        exact(raw, "parent ticket_sha256 resolved exposure findings")
        require(encode(raw) == encode({k: close[k] for k in raw}))
        parent = canonical(ticket["parent"])
        require(parent not in parents and parent == canonical(close["parent"]))
        parents.add(parent)
        require(close["ticket_sha256"] == row["ticket"]["sha256"])
        resolved = integer(close["resolved"])
        require(resolved <= outcomes["as_of_hour"])
        seq = ticket["observations"]
        require(
            type(seq) is list
            and seq
            and type(close["findings"]) is list
            and len(close["findings"]) == len(seq)
        )
        for obs, f in zip(seq, close["findings"], strict=True):
            exact(obs, "die step hour")
            exact(f, "die step hour truth critical")
            require(encode(obs) == encode({k: f[k] for k in obs}))
            die = canonical(f["die"])
            step = f["step"]
            h = integer(f["hour"])
            require(step in ("CP", "FT", "FA", "FIELD") and die in units)
            u = units[die]
            marker = (die, step, h)
            require(
                marker not in observations
                and u["start_hour"] <= h < ends[die]
                and h < resolved
            )
            observations.add(marker)
            truth = f["truth"]
            require(
                truth in ("clear", "failure", "unknown")
                and type(f["critical"]) is bool
                and (not f["critical"] or truth == "failure")
            )
            graph.join(die, "case", parent)
            graph.join(die, "exposure", close["exposure"])
            if u["split"] == "dev":
                require(resolved <= plan["trained_through"])
                continue
            require(h > t)
            matched[die].add(row["ticket"]["sha256"])
            if h > target:
                continue
            test_parents.add(parent)
            linked.add(die)
            if truth == "failure":
                bad.add(die)
                if f["critical"]:
                    critical[parent].add(die)
            elif truth == "unknown":
                unknown.add(die)
    if "history_source" in plan:
        require(all(matched[die] == tickets for die, tickets in ledger.items()))
    return bad, unknown, critical, test_parents, linked


def counts(freq):
    """An incomplete exposure without confirmed failure stays unknown, even with no ticket."""
    missed = freq[True, True]
    unknown = freq[True, None]
    released = missed + unknown + freq[True, False]
    failed = missed + freq[False, True]
    return {
        "n": sum(freq.values()),
        "released": released,
        "failed_dies": failed,
        "missed_dies": missed,
        "miss_fraction_observed": rate(missed, failed),
        "unknown_released": unknown,
        "unknown_held": freq[False, None],
        "risk_interval": [rate(missed, released), rate(missed + unknown, released)],
    }


def evaluate(ev, plan, outcomes):
    exact(outcomes, "as_of_hour followup followup_source cases plan_sha256")
    graph = Lineage()
    units, decisions = enrollment(ev, plan, graph)
    modes, prior_parents = baseline(ev, plan, graph, units, decisions)
    ends, incomplete, ledger = followup(ev, plan, outcomes, units)
    bad, unknown, critical, parents, linked = incidents(
        ev, plan, outcomes, units, ends, graph, prior_parents, ledger
    )
    dev_clusters = {graph.group(k) for k, u in units.items() if u["split"] == "dev"}
    test_clusters = {graph.group(k) for k in decisions}
    require(dev_clusters.isdisjoint(test_clusters))
    family = defaultdict(list)
    target = plan["decision_hour"] + plan["horizon_hours"]
    for die, release in decisions.items():
        u = units[die]
        y = (
            True
            if die in bad
            else None
            if die in unknown or die in incomplete or ends[die] <= target
            else False
        )
        family[u["family"]].append((die, release, y))
    results = {}
    for key, v in family.items():
        total = Counter((a, y) for _, a, y in v)
        summary = counts(total)
        summary["baseline_strata"] = {}
        for mode in ("first_risk", "recurrence", "history_unknown"):
            sub = [(k, a, y) for k, a, y in v if modes[k] == mode]
            summary["baseline_strata"][mode] = {
                **counts(Counter((a, y) for _, a, y in sub)),
                "components": len({graph.group(k) for k, a, y in sub}),
                "failed_components": len(
                    {graph.group(k) for k, a, y in sub if y is True}
                ),
            }
        profile_clusters = defaultdict(set)
        site_profiles = defaultdict(set)
        for die, release, y in v:
            u = units[die]
            profile = u["part"], u["design"], u["recipe"], u["site"]
            site_profiles[profile].add(u["lot"])
            profile_clusters[profile].add(graph.group(die))
        summary["min_components_per_profile"] = min(map(len, profile_clusters.values()))
        summary["multiple_disjoint_components_per_profile"] = (
            summary["min_components_per_profile"] >= 2
        )
        summary["min_lots_per_profile"] = min(map(len, site_profiles.values()))
        # Aggregate once, then take complements by subtracting the six cell counts.
        for kind in ("component", "lot", "site"):
            split = defaultdict(Counter)
            for die, release, y in v:
                label = graph.group(die) if kind == "component" else units[die][kind]
                split[label][release, y] += 1
            summary[kind + "s"] = len(split)
            summary["failed_" + kind + "s"] = sum(
                (q[True, True] + q[False, True]) > 0 for q in split.values()
            )
            summary["leave_" + kind + "_out"] = sorted(
                [
                    {kind: counts(z), "complement": counts(total - z)}
                    for z in split.values()
                ],
                key=encode,
            )
        summary["max_lot_upper_if_all_release"] = (
            max(row["lot"]["risk_interval"][1] for row in summary["leave_lot_out"])
            if all(row["lot"]["released"] for row in summary["leave_lot_out"])
            else None
        )
        results[key] = summary

    return {
        "track": plan["track"],
        "history_and_followup_linked": "history_source" in plan,
        "test_lineage_components": len(test_clusters),
        "test_parent_cases": len(parents),
        "linked_test_dies": len(linked),
        "test_dies": len(decisions),
        "critical_parents": len(critical),
        "critical_escaped_parents": sum(
            any(decisions[k] for k in group) for group in critical.values()
        ),
        "products": results,
        "enterprise": "pending",
        "independence_verified": False,
        "rankable": False,
        "production_authority": False,
    }


def audit(directory, plan_pin, adjudication_pin, qa_key, fa_key):
    ev = Evidence(directory)
    plan = ev.pinned("plan.json", plan_pin)
    outcomes = ev.pinned("adjudication.json", adjudication_pin)
    require(outcomes["plan_sha256"] == plan_pin)
    reviews(
        json.loads(ev.load("review.json"), object_pairs_hook=unique),
        (plan_pin, adjudication_pin),
        qa_key,
        fa_key,
    )
    return evaluate(ev, plan, outcomes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("directory", "plan_pin", "adjudication_pin", "qa_key", "fa_key"):
        cli.add_argument(name)
    args = cli.parse_args()
    try:
        output(audit(**vars(args)))
    except (ValueError, OSError, KeyError, TypeError, OverflowError):
        raise SystemExit(
            "Ineligible or incomplete private evidence; no score produced."
        ) from None
