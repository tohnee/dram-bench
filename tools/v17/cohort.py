"""Sealed cohort series. No network, predictions, private keys or approval authority."""

import argparse
import json
import math
import os
from collections import defaultdict
from copy import deepcopy

from v4.decision import upper_risk
from v6.seal import unique, valid
from v10.custody import canonical
from v11.core import encode, output, require, sha
from v12.field import FAMILIES
from v16 import field_control as ctl
from v16.field_control import exact, integer

SCHEMA = "dram-cohort-series-v17"
TRACKS = ("same-site", "new-site", "held-product")
PHYSICAL = ("die", "wafer", "lot", "carrier")
FEATURES = {
    "cells_tested",
    "ecc_corrected",
    "retest_count",
    "fail_bit_count",
    "cycles",
    "hours_in_service",
}
FLAGS = {
    "enterprise": "pending",
    "production_authority": False,
    "rankable": False,
    "independence_verified": False,
    "external_chronology_verified": False,
}


def tokens(values):
    require(type(values) is list and all(valid(x) for x in values))
    require(values == sorted(set(values)))
    return set(values)


def validate_ledger(book):
    """Check complete schedule, including slots *after* the one under review."""
    exact(book, "schema namespace exposed slots closed")
    require(book["schema"] == SCHEMA and valid(book["namespace"]))
    slots, closed = book["slots"], book["closed"]
    require(
        type(slots) is list
        and slots
        and type(closed) is list
        and len(closed) <= len(slots)
    )
    development = set()
    burned = tokens(book["exposed"])
    tests = set()
    pins = set()
    last = -1
    for i, s in enumerate(slots):
        exact(
            s, "track products enrollment_sha256 enrolled_hour decision_hour dev test"
        )
        require(s["track"] in TRACKS and type(s["products"]) is list and s["products"])
        require(
            sorted(set(s["products"])) == s["products"]
            and set(s["products"]) <= set(FAMILIES)
        )
        require(s["track"] != "held-product" or len(s["products"]) == 1)
        require(last < integer(s["enrolled_hour"]) < integer(s["decision_hour"]))
        last = s["decision_hour"]
        d, t = tokens(s["dev"]), tokens(s["test"])
        require(d and t)
        hashes = [s["enrollment_sha256"]]
        if i < len(closed):
            c = closed[i]
            exact(
                c,
                "previous_sha256 decision_sha256 adjudication_sha256 as_of_hour dev_events test_events",
            )
            require(c["previous_sha256"] == sha(encode(dict(book, closed=closed[:i]))))
            hashes.extend((c["decision_sha256"], c["adjudication_sha256"]))
            require(last < integer(c["as_of_hour"]))
            last = c["as_of_hour"]
            d |= tokens(c["dev_events"])
            t |= tokens(c["test_events"])
        for h in hashes:
            require(valid(h) and h not in pins)
            pins.add(h)
        require(not t.intersection(tests | burned))
        tests.update(t)
        development.update(d)
    require(not tests.intersection(development))


def matrix(book):
    """Only count completed, externally chained cuts. Never pool their scores."""
    validate_ledger(book)
    completed = book["slots"][: len(book["closed"])]
    return {
        track: {
            p: sum(s["track"] == track and p in s["products"] for s in completed)
            or None
            for p in FAMILIES
        }
        for track in TRACKS
    }


def identities(rows, roster):
    require(type(rows) is list and type(roster) is list)
    for r in roster:
        exact(
            r,
            "die lot wafer carrier position part family site design recipe start_hour split carrier_type prior_failure",
        )
        require(type(r["prior_failure"]) is bool and r["family"] in FAMILIES)
        require(r["carrier_type"] == ("module" if r["family"] == "DDR5" else "stack"))
        integer(r["position"])
        for key in ("site", "recipe", "design", "part"):
            canonical(r[key])
    units = {canonical(r["die"]): r for r in roster}
    require(len(units) == len(roster) == len(rows))
    seen = set()
    aliases, reverse = {}, {}
    groups = {"dev": set(), "test": set()}
    for row in rows:
        exact(row, "die keys")
        die = canonical(row["die"])
        require(die in units and die not in seen)
        seen.add(die)
        u = units[die]
        require(u["split"] in groups)
        exact(row["keys"], " ".join(PHYSICAL))
        for kind, key in row["keys"].items():
            alias = (kind, canonical(u[kind]))
            require(valid(key) and aliases.setdefault(alias, key) == key)
            require(reverse.setdefault(key, alias) == alias)
            groups[u["split"]].add(key)
    return groups


def event_keys(observation):
    p, x = observation["parent"], observation["exposure"]
    require(valid(p) and valid(x) and p != x)
    return {p, x}


def development(rows, frame):
    """Development records must exist *before* enrollment, including ticket-free units."""
    require(type(rows) is list)
    dev = {canonical(r["die"]): r for r in frame["roster"] if r["split"] == "dev"}
    stops = {}
    keys = set()
    for row in rows:
        exact(row, "die stop_hour complete observations")
        d = canonical(row["die"])
        require(d in dev and d not in stops and row["complete"] is True)
        end = integer(row["stop_hour"])
        start = integer(dev[d]["start_hour"])
        require(start < end <= frame["trained_through"])
        stops[d] = end
        require(type(row["observations"]) is list)
        observed = set()
        for o in row["observations"]:
            exact(o, "hour known_at truth parent exposure")
            h = integer(o["hour"])
            require(
                start <= h < end
                and h <= integer(o["known_at"]) <= frame["trained_through"]
            )
            require(o["truth"] in ("clear", "failure", "unknown"))
            keys.update(event_keys(o))
            marker = (h, o["parent"])
            require(marker not in observed)
            observed.add(marker)
    require(stops.keys() == dev.keys())
    return stops, keys


class Cache(ctl.Evidence):
    """Retain parsed originals for consistency checks without reopening mutable files."""

    def __init__(self, directory):
        super().__init__(directory)
        self.parsed = {}
        self.phase = "enrolled"

    def pinned(self, name, pin):
        return super().original({"file": name, "sha256": pin}, True)

    def load(self, name):
        p = self.root / name
        require(p.resolve(strict=True) == p)
        return super().load(name)

    def original(self, ref, as_json=False):
        exact(ref, "file sha256")
        phase = self.phase
        if phase == "decision" and ref["sha256"] in self.allowed_enrolled:
            phase = "enrolled"
        require(type(ref["file"]) is str and ref["file"].startswith(phase + "/"))
        obj = super().original(ref, as_json)
        if as_json:
            self.parsed[ref["sha256"]] = obj
        return obj


def begin(directory, ledger_pin):
    ev = Cache(directory)
    book = ev.pinned("ledger.json", ledger_pin)
    require(sha(encode(book)) == ledger_pin)
    validate_ledger(book)
    i = len(book["closed"])
    require(i < len(book["slots"]))
    slot = book["slots"][i]
    lock = ev.pinned("enrollment.json", slot["enrollment_sha256"])
    exact(
        lock,
        "schema namespace enrolled_hour frame identities_source development_source columns hold_ppm escape_ppm miss_ppm",
    )
    require(lock["schema"] == SCHEMA and lock["namespace"] == book["namespace"])
    require(integer(lock["enrolled_hour"]) == slot["enrolled_hour"])
    require(integer(lock["hold_ppm"]) < 1_000_000)
    for k in ("escape_ppm", "miss_ppm"):
        require(0 < integer(lock[k]) < 1_000_000)
    columns = lock["columns"]
    require(
        type(columns) is list
        and columns
        and len(set(columns)) == len(columns)
        and set(columns) <= FEATURES
    )
    frame = lock["frame"]
    exact(
        frame,
        "schema scope track decision_hour horizon_hours trained_through unexposed rights_confirmed full_roster rights protocol roster roster_source",
    )
    require(
        frame["track"] == slot["track"]
        and integer(frame["decision_hour"]) == slot["decision_hour"]
    )
    require(
        integer(frame["trained_through"]) <= slot["enrolled_hour"]
        and integer(frame["horizon_hours"]) > 0
    )
    require(
        frame["schema"] == "dram-incident-v16" and frame["scope"] == "internal-review"
    )
    require(
        all(frame[k] is True for k in ("unexposed", "rights_confirmed", "full_roster"))
    )
    for ref in ("rights", "protocol", "roster_source"):
        # The downstream v16 reader checks the same pins from scratch at decision.
        original = ev.original(frame[ref], ref == "roster_source")
        if ref == "roster_source":
            require(encode(original) == encode(frame["roster"]))
    groups = identities(ev.original(lock["identities_source"], True), frame["roster"])
    require(all(groups[k] == set(slot[k]) for k in groups))
    require(
        all(integer(r["start_hour"]) <= slot["enrolled_hour"] for r in frame["roster"])
    )
    require(
        sorted({r["family"] for r in frame["roster"] if r["split"] == "test"})
        == slot["products"]
    )
    stops, events = development(ev.original(lock["development_source"], True), frame)
    require(not events.intersection(key for s in book["slots"] for key in s["test"]))
    require(
        not events.intersection(key for c in book["closed"] for key in c["test_events"])
    )
    return ev, book, lock, stops, events


def verify_features(ev, lock, plan, decision):
    rows = ev.original(decision["features_source"], True)
    require(type(rows) is list)
    snaps = {
        canonical(d["die"]): ev.parsed[d["snapshot"]["sha256"]]
        for d in plan["decisions"]
    }
    for row in rows:
        exact(row, "die feature_end known_at features")
        d = canonical(row["die"])
        require(d in snaps)
        snap = snaps.pop(d)
        require(
            integer(row["feature_end"])
            <= integer(row["known_at"])
            <= plan["decision_hour"]
        )
        require(
            row["feature_end"] == snap["feature_end"]
            and encode(row["features"]) == encode(snap["features"])
        )
        require(len(row["features"]) == len(lock["columns"]))
        for x in row["features"]:
            integer(x)
    require(not snaps)


def check_event_partition(book, dev, test):
    physical = {
        k for slot in book["slots"] for side in ("test", "dev") for k in slot[side]
    }
    require(not (dev | test).intersection(physical))
    previous = {k for c in book["closed"] for k in c["test_events"]}
    historic = {k for c in book["closed"] for k in c["dev_events"]}
    require(not test.intersection(dev | historic | set(book["exposed"])))
    require(not previous.intersection(dev | test))


def freeze(directory, ledger_pin, decision_pin):
    old, book, lock, stops, dev = begin(directory, ledger_pin)
    ev = Cache(directory)
    # Re-read v16 originals against the pinned frame, retaining cross-file duplicate detection.
    ev.seen = old.seen - {
        lock["frame"][k]["sha256"] for k in ("rights", "protocol", "roster_source")
    }

    decision = ev.pinned("decision.json", decision_pin)
    exact(
        decision, "schema ledger_sha256 enrollment_sha256 plan_sha256 features_source"
    )
    slot = book["slots"][len(book["closed"])]
    require(
        decision["schema"] == SCHEMA
        and decision["ledger_sha256"] == ledger_pin
        and decision["enrollment_sha256"] == slot["enrollment_sha256"]
    )
    plan = ev.pinned("plan.json", decision["plan_sha256"])
    require("history_source" in plan)
    # New failures between enrollment and decision may change prior_failure only.
    frame = lock["frame"]
    fixed = {k for k in frame if k not in ("roster", "roster_source")}
    require(encode({k: plan[k] for k in fixed}) == encode({k: frame[k] for k in fixed}))
    require(
        type(plan["roster"]) is list and len(plan["roster"]) == len(frame["roster"])
    )
    for before, after in zip(frame["roster"], plan["roster"], strict=True):
        require(
            encode(dict(before, prior_failure=after["prior_failure"])) == encode(after)
        )
    graph = ctl.Lineage()
    ev.phase = "decision"
    ev.allowed_enrolled = {
        lock["frame"][k]["sha256"] for k in ("rights", "protocol", "roster_source")
    }
    units, actions = ctl.enrollment(ev, plan, graph)
    modes, parents = ctl.baseline(ev, plan, graph, units, actions)
    verify_features(ev, lock, plan, decision)
    history = ev.parsed[plan["history_source"]["sha256"]]
    test = set()
    frozen_prior = {canonical(r["die"]): r["prior_failure"] for r in frame["roster"]}
    for row in history:
        require(
            frozen_prior[canonical(row["die"])]
            == any(
                o["truth"] == "failure" and o["known_at"] <= lock["enrolled_hour"]
                for o in row["observations"]
            )
        )
        for o in row["observations"]:
            test.update(event_keys(o))
    check_event_partition(book, dev, test)
    return (
        ev,
        book,
        lock,
        decision,
        plan,
        graph,
        units,
        actions,
        modes,
        parents,
        stops,
        dev,
        test,
    )


def preflight(directory, ledger_pin, decision_pin=None):
    """Do not open any outcome or review file. No speculative score."""
    if decision_pin is None:
        _, book, *_ = begin(directory, ledger_pin)
        stage = "enrollment"
    else:
        _, book, *_ = freeze(directory, ledger_pin, decision_pin)
        stage = "decision"
    return {**FLAGS, "stage": stage, "slot": len(book["closed"]) + 1, "scores": None}


def endpoint(observed, denominator, possible, extra_denominator, limit_ppm, tail):
    """Worst assignment compatible with follow-up, followed by an iid sensitivity bound."""
    n = denominator + extra_denominator
    k = observed + possible
    limit = limit_ppm / 1e6
    upper = upper_risk(k, n, tail)
    return {
        "observed": [observed, denominator],
        "worst_case": [k, n],
        "iid_upper": upper,
        "target_ppm": limit_ppm,
        "zero_event_minimum": math.ceil(math.log(tail) / math.log1p(-limit)),
        "below_target": upper is not None and upper <= limit,
    }


def risk(groups, lock, tail):
    """A component is missed if *any* of its confirmed failures escaped, not if a healthy sibling shipped."""
    failed, missed, released, possible = set(), set(), set(), set()
    for g, records in groups.items():
        for release, label in records:
            if label is True:
                failed.add(g)
            if release:
                released.add(g)
                if label is True:
                    missed.add(g)
                elif label is None:
                    possible.add(g)
    possible -= missed
    return {
        "components": len(groups),
        "escape_given_released_component": endpoint(
            len(missed), len(released), len(possible), 0, lock["escape_ppm"], tail
        ),
        "miss_given_failed_component": endpoint(
            len(missed),
            len(failed),
            len(possible),
            len(possible - failed),
            lock["miss_ppm"],
            tail,
        ),
    }


def report(
    lock,
    book,
    plan,
    graph,
    units,
    actions,
    modes,
    ends,
    incomplete,
    bad,
    unknown,
    critical,
):
    target = plan["decision_hour"] + plan["horizon_hours"]
    # A single familywise alpha across both co-primary endpoints in all planned product cuts.
    tail = 0.05 / (2 * sum(len(s["products"]) for s in book["slots"]))
    escaped = {d for dies in critical.values() for d in dies if actions[d]}
    products = {}
    joined = defaultdict(set)
    for d in actions:
        joined[graph.group(d)].add(units[d]["family"])
    for product in sorted({units[d]["family"] for d in actions}):
        members = {d for d in actions if units[d]["family"] == product}
        groups = defaultdict(list)
        profiles = defaultdict(set)
        strata = defaultdict(list)
        for d in members:
            u = units[d]
            label = (
                True
                if d in bad
                else None
                if d in unknown or d in incomplete or ends[d] <= target
                else False
            )
            g = graph.group(d)
            groups[g].append((actions[d], label))
            profiles[tuple(u[k] for k in ("part", "design", "recipe", "site"))].add(g)
            strata[modes[d]].append((g, actions[d], label))
        summary = risk(groups, lock, tail)
        minimum = min(map(len, profiles.values()))
        hold = sum(not actions[d] for d in members)
        checks = {
            "capacity": hold * 1_000_000 <= len(members) * lock["hold_ppm"],
            "multiple_components_per_profile": minimum >= 2,
            "no_cross_product_component": all(len(joined[g]) == 1 for g in groups),
            "no_critical_escape": not escaped.intersection(members),
            "history_known": not strata["history_unknown"],
            "complete_followup": all(
                ends[d] > target and d not in incomplete and d not in unknown
                for d in members
            ),
            "observed_positive_support": any(d in bad for d in members),
            "escape_target": summary["escape_given_released_component"]["below_target"],
            "miss_target": summary["miss_given_failed_component"]["below_target"],
        }
        by_mode = {}
        for mode in ("first_risk", "recurrence", "history_unknown"):
            rows = strata[mode]
            by_mode[mode] = {
                "dies": len(rows),
                "components": len({g for g, a, y in rows}),
                "failed_components": len({g for g, a, y in rows if y is True}),
                "missed_components": len({g for g, a, y in rows if a and y is True}),
            }
        products[product] = {
            **summary,
            "dies": len(members),
            "held": hold,
            "hold_ppm": lock["hold_ppm"],
            "min_components_per_profile": minimum,
            "baseline_strata": by_mode,
            "diagnostic_checks": checks,
            "all_diagnostics_met": all(checks.values()),
        }
    return {
        **FLAGS,
        "track": plan["track"],
        "products": products,
        "component_tail": tail,
        "critical_escaped_parents": sum(
            bool(escaped.intersection(ds)) for ds in critical.values()
        ),
        "test_components": len(joined),
    }


def close(directory, ledger_pin, decision_pin, adjudication_pin, qa_key, fa_key):
    """Return (aggregate, PRIVATE next book). The book must remain in sealed custody."""
    (
        ev,
        book,
        lock,
        decision,
        plan,
        graph,
        units,
        actions,
        modes,
        parents,
        stops,
        dev,
        test,
    ) = freeze(directory, ledger_pin, decision_pin)
    ev.phase = "outcome"
    outcomes = ev.pinned("adjudication.json", adjudication_pin)
    exact(outcomes, "as_of_hour followup followup_source cases plan_sha256")
    require(outcomes["plan_sha256"] == decision["plan_sha256"])
    ctl.reviews(
        json.loads(ev.load("series-review.json"), object_pairs_hook=unique),
        (decision_pin, adjudication_pin),
        qa_key,
        fa_key,
    )
    ends, incomplete, ledger = ctl.followup(ev, plan, outcomes, units)
    require(all(ends[k] == end for k, end in stops.items()))
    bad, unknown, critical, _, _ = ctl.incidents(
        ev, plan, outcomes, units, ends, graph, parents, ledger
    )
    baseline_rows = ev.parsed[plan["history_source"]["sha256"]]
    links = [o for row in baseline_rows for o in row["observations"]]
    links.extend(case["projection"] for case in outcomes["cases"])
    aliases = {}
    for row in links:
        require(aliases.setdefault(row["parent"], row["exposure"]) == row["exposure"])
    require(set(aliases).isdisjoint(aliases.values()))
    for case in outcomes["cases"]:
        projection = case["projection"]
        # No retrospective development tickets or labels at the outcome stage.
        require(all(canonical(o["die"]) in actions for o in projection["findings"]))
        test.update(event_keys(projection))
    check_event_partition(book, dev, test)
    require({graph.group(d) for d in stops}.isdisjoint(graph.group(d) for d in actions))
    next_book = deepcopy(book)
    next_book["closed"].append(
        {
            "previous_sha256": ledger_pin,
            "decision_sha256": decision_pin,
            "adjudication_sha256": adjudication_pin,
            "as_of_hour": outcomes["as_of_hour"],
            "dev_events": sorted(dev),
            "test_events": sorted(test),
        }
    )
    cuts = matrix(next_book)
    result = report(
        lock,
        book,
        plan,
        graph,
        units,
        actions,
        modes,
        ends,
        incomplete,
        bad,
        unknown,
        critical,
    )
    result.update(
        completed_cuts=cuts,
        slot=len(next_book["closed"]),
        next_ledger_sha256=sha(encode(next_book)),
    )
    return result, next_book


def audit(
    directory,
    ledger_pin,
    decision_pin,
    adjudication_pin,
    qa_key,
    fa_key,
    *,
    stage_next=False,
):
    result, book = close(
        directory, ledger_pin, decision_pin, adjudication_pin, qa_key, fa_key
    )
    if stage_next:
        path = ctl.Evidence(directory).root / "next-ledger.json"
        with os.fdopen(
            os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as f:
            f.write(encode(book))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory")
    parser.add_argument("ledger_pin")
    parser.add_argument("decision_pin", nargs="?")
    for field in ("adjudication_pin", "qa_key", "fa_key"):
        parser.add_argument(field, nargs="?")
    parser.add_argument("--stage-next", action="store_true")
    args = vars(parser.parse_args())
    try:
        if args["adjudication_pin"] is None:
            require(not args["stage_next"])
            output(
                preflight(args["directory"], args["ledger_pin"], args["decision_pin"])
            )
        else:
            output(audit(**args))
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise SystemExit(
            "Incomplete or ineligible sealed series. No score released."
        ) from None
