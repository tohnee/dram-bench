"""Four paired shadow decisions over a pinned v17 cut. No inference or external I/O."""

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

from v6.seal import unique, valid
from v10.custody import canonical
from v11.core import encode, output, require, sha
from v12.field import FAMILIES
from v14.risk import rate
from v16 import field_control as ctl
from v16.field_control import exact, integer
from v17 import cohort

SCHEMA = "dram-shadow-arms-v18"
ROLES = ("current_rule", "senior", "model", "assisted")
HUMANS = ("senior", "assisted")


def status():
    """The public release has no externally verified enterprise observations."""
    return {
        **cohort.FLAGS,
        "arms": dict.fromkeys(ROLES),
        "matrix": {track: dict.fromkeys(FAMILIES) for track in cohort.TRACKS},
        "scores": None,
    }


def signed(key, signature, payload):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    require(valid(key) and type(signature) is str and len(signature) == 128)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(signature), encode(payload)
        )
    except InvalidSignature:
        raise ValueError("Unverified shadow receipt") from None


def protocol(ev, book, lock, ledger_pin, protocol_pin):
    p = ev.pinned("arms-plan.json", protocol_pin)
    exact(
        p,
        "schema ledger_sha256 shadow_only input_hour min_lead_hours review_source credentials max_human_seconds max_model_tokens",
    )
    t = lock["frame"]["decision_hour"]
    require(
        p["schema"] == SCHEMA
        and p["ledger_sha256"] == ledger_pin
        and p["shadow_only"] is True
        and lock["enrolled_hour"] <= integer(p["input_hour"]) < t
        and 0 < integer(p["min_lead_hours"]) <= lock["frame"]["horizon_hours"]
        and 0 < integer(p["max_human_seconds"]) <= 3600 * (t - p["input_hour"])
        and 0 < integer(p["max_model_tokens"])
    )
    ev.phase = "arms-enrolled"
    source = ev.original(p["review_source"], True)
    exact(source, "unit budgets roster")
    require(source["unit"] == "review_seconds")
    roster = {
        canonical(r["die"]): r["family"]
        for r in lock["frame"]["roster"]
        if r["split"] == "test"
    }
    budgets = source["budgets"]
    require(type(budgets) is dict and set(budgets) == set(roster.values()))
    forbidden = set(book["exposed"])
    for row in lock["frame"]["roster"]:
        forbidden.update(
            canonical(row[k])
            for k in (*cohort.PHYSICAL, "part", "design", "recipe", "site")
        )
    for slot in book["slots"]:
        forbidden.update(slot["dev"] + slot["test"])
    for entry in book["closed"]:
        forbidden.update(entry["dev_events"] + entry["test_events"])
    costs = {}
    totals = Counter()
    require(type(source["roster"]) is list)
    for r in source["roster"]:
        exact(r, "die alias seconds")
        die, alias = canonical(r["die"]), r["alias"]
        require(
            die in roster
            and valid(alias)
            and alias not in forbidden
            and alias not in costs
        )
        family = roster.pop(die)
        require(integer(r["seconds"]) > 0)
        costs[alias] = (die, family, r["seconds"])
        totals[family] += r["seconds"]
    require(not roster)
    for family, budget in budgets.items():
        require(0 < integer(budget) < totals[family])
    # A distinct service owner for rule and model, and different humans for the two judgments.
    exact(p["credentials"], " ".join(ROLES))
    identities, keys, credentials = set(), set(), {}
    for role in ROLES:
        r = ev.original(p["credentials"][role], True)
        exact(r, "role principal key qualification valid_from valid_until original")
        require(
            r["role"] == role
            and valid(r["principal"])
            and r["principal"] not in identities
            and valid(r["key"])
            and r["key"] not in keys
            and integer(r["valid_from"]) <= lock["enrolled_hour"]
            and integer(r["valid_until"]) > t
        )
        if role in HUMANS:
            require(r["qualification"] == "senior_engineer")
        else:
            require(
                r["qualification"]
                == ("deployed_rule" if role == "current_rule" else "frozen_model")
            )
        ev.original(r["original"])
        identities.add(r["principal"])
        keys.add(r["key"])
        credentials[role] = r
    return p, budgets, costs, credentials


def packets(lock, p, features, costs, budgets):
    """The only projected case inputs. Keep the alias-to-die table in separate custody."""
    return {
        "columns": lock["columns"],
        "horizon_hours": lock["frame"]["horizon_hours"],
        "min_lead_hours": p["min_lead_hours"],
        "hold_ppm": lock["hold_ppm"],
        "review_seconds": budgets,
        "cases": [
            {
                "alias": alias,
                "family": family,
                "seconds": seconds,
                "values": features[die],
            }
            for alias, (die, family, seconds) in sorted(costs.items())
        ],
    }


def project_inputs(lock, p, entries, costs, budgets):
    starts = {
        canonical(r["die"]): r["start_hour"]
        for r in lock["frame"]["roster"]
        if r["split"] == "test"
    }
    require(type(entries) is list)
    features = {}
    for r in entries:
        exact(r, "die feature_end known_at features")
        d = canonical(r["die"])
        require(
            d in starts
            and starts.pop(d)
            <= integer(r["feature_end"])
            <= integer(r["known_at"])
            <= p["input_hour"]
        )
        require(
            type(r["features"]) is list and len(r["features"]) == len(lock["columns"])
        )
        for v in r["features"]:
            integer(v)
        features[d] = r["features"]
    require(not starts)
    return packets(lock, p, features, costs, budgets)


def project(directory, ledger_pin, protocol_pin, features_ref):
    """Only the custodian may access this blinded packet. No assessments required yet."""
    ev, book, lock, *_ = cohort.begin(directory, ledger_pin)
    p, budgets, costs, _ = protocol(ev, book, lock, ledger_pin, protocol_pin)
    ev.phase = "decision"
    ev.allowed_enrolled = set()
    entries = ev.original(features_ref, True)
    return project_inputs(lock, p, entries, costs, budgets)


def validate_receipt(
    ev,
    role,
    ref,
    credential,
    p,
    protocol_pin,
    input_pin,
    available,
    current,
    costs,
    budgets,
    deadline,
):
    receipt = ev.original(ref, True)
    exact(receipt, "payload signature")
    z = receipt["payload"]
    exact(
        z,
        "schema role protocol_sha256 input_sha256 advice_sha256 start_second finish_second human_seconds model_tokens session actions usage_source",
    )
    signed(credential["key"], receipt["signature"], z)
    require(
        z["schema"] == SCHEMA
        and z["role"] == role
        and z["protocol_sha256"] == protocol_pin
        and z["input_sha256"] == input_pin
        and valid(z["session"])
        and 3600 * p["input_hour"]
        <= integer(z["start_second"])
        < integer(z["finish_second"])
        <= 3600 * deadline
    )
    elapsed = z["finish_second"] - z["start_second"]
    require(0 <= integer(z["human_seconds"]) <= min(elapsed, p["max_human_seconds"]))
    require(0 <= integer(z["model_tokens"]) <= p["max_model_tokens"])
    require((z["human_seconds"] > 0) == (role in HUMANS))
    require((z["model_tokens"] > 0) == (role == "model"))
    if role == "assisted":
        # Exactly the same frozen advice. No extra generation to improve only this arm.
        require(
            z["advice_sha256"] == available["pin"]
            and z["start_second"] >= available["finish"]
        )
    else:
        require(z["advice_sha256"] is None)
    require(type(z["actions"]) is list)
    decisions = {}
    spent = Counter()
    for action in z["actions"]:
        exact(action, "alias release")
        alias = action["alias"]
        require(valid(alias) and alias in costs and type(action["release"]) is bool)
        die, family, seconds = costs[alias]
        require(die not in decisions)
        decisions[die] = action["release"]
        if not action["release"]:
            spent[family] += seconds
    require(decisions.keys() == current.keys() and dict(spent) == budgets)
    if role == "current_rule":
        require(decisions == current)
    usage = ev.original(z["usage_source"], True)
    # The recorded session projection and actions must agree byte-for-byte after encoding.
    expected = {
        k: z[k]
        for k in (
            "role",
            "input_sha256",
            "advice_sha256",
            "session",
            "start_second",
            "finish_second",
            "human_seconds",
            "model_tokens",
        )
    }
    expected.update(
        actions_sha256=sha(encode(z["actions"])),
        review_seconds=dict(spent),
        principal=credential["principal"],
    )
    require(encode(usage) == encode(expected))
    return (
        z,
        decisions,
        {
            "triage_seconds": elapsed,
            "human_seconds": z["human_seconds"],
            "model_tokens": z["model_tokens"],
            "review_seconds": dict(spent),
        },
    )


def compare_locked(directory, ledger_pin, protocol_pin, decision_pin, submissions_pin):
    frozen = cohort.freeze(directory, ledger_pin, decision_pin)
    ev, book, lock, decision, plan, _, _, current, *_ = frozen
    p, budgets, costs, credentials = protocol(ev, book, lock, ledger_pin, protocol_pin)
    entries = ev.parsed[decision["features_source"]["sha256"]]
    input_pin = sha(encode(project_inputs(lock, p, entries, costs, budgets)))
    batch = ev.pinned("arms-bundle.json", submissions_pin)
    exact(batch, "schema protocol_sha256 decision_sha256 receipts")
    require(
        batch["schema"] == SCHEMA
        and batch["protocol_sha256"] == protocol_pin
        and batch["decision_sha256"] == decision_pin
    )
    exact(batch["receipts"], " ".join(ROLES))
    ev.phase = "arms-decided"
    seen = set()
    decisions, usage, advice = {}, {}, {}
    test_counts = Counter(family for _, family, _ in costs.values())
    for role in ROLES:
        ref = batch["receipts"][role]
        record, decisions[role], usage[role] = validate_receipt(
            ev,
            role,
            ref,
            credentials[role],
            p,
            protocol_pin,
            input_pin,
            advice,
            current,
            costs,
            budgets,
            plan["decision_hour"],
        )
        holds = Counter(
            family for d, family, _ in costs.values() if not decisions[role][d]
        )
        require(
            all(
                holds[f] * 1_000_000 <= n * lock["hold_ppm"]
                for f, n in test_counts.items()
            )
        )
        require(record["session"] not in seen)
        seen.add(record["session"])
        if role == "model":
            advice = {
                "pin": ref["sha256"],
                "finish": record["finish_second"],
                "start": record["start_second"],
            }
        if role == "assisted":
            usage[role]["triage_seconds"] = record["finish_second"] - advice["start"]
            usage[role]["model_tokens"] = usage["model"]["model_tokens"]
    return frozen, p, credentials, decisions, usage


def preflight(
    directory, ledger_pin, protocol_pin, decision_pin=None, submissions_pin=None
):
    """No closure, ticket or outcome signatures are opened at either phase."""
    require((decision_pin is None) == (submissions_pin is None))
    if decision_pin is None:
        ev, book, lock, *_ = cohort.begin(directory, ledger_pin)
        protocol(ev, book, lock, ledger_pin, protocol_pin)
        stage = "enrollment"
    else:
        compare_locked(
            directory, ledger_pin, protocol_pin, decision_pin, submissions_pin
        )
        stage = "decision"
    return {**status(), "stage": stage}


def score_arm(members, actions, groups, labels, lead, critical, minimum):
    """A confirmed failed component escapes if any confirmed failing die ships."""
    counts = Counter((actions[d], labels[d]) for d in members)
    failed = defaultdict(list)
    missed, released, unknown_free, unknown_held = set(), set(), set(), set()
    for d in members:
        group = groups[d]
        if actions[d]:
            released.add(group)
        if labels[d] is None:
            (unknown_free if actions[d] else unknown_held).add(group)
        elif labels[d] is True:
            failed[group].append(lead[d])
            if actions[d]:
                missed.add(group)
    hit_leads = {g: min(times) for g, times in failed.items() if g not in missed}
    timely = {g for g, h in hit_leads.items() if h >= minimum}
    possible = unknown_free | missed
    n = len(failed)
    return (
        {
            "dies": {
                **ctl.counts(counts),
                "held": sum(not actions[d] for d in members),
                "clear_held": counts[False, False],
                "clear_hold_fraction": rate(
                    counts[False, False], counts[False, False] + counts[True, False]
                ),
                "known_released": counts[True, False] + counts[True, True],
                "escape_fraction_known_released": rate(
                    counts[True, True], counts[True, False] + counts[True, True]
                ),
                "critical_escaped": sum(
                    actions[d] for d in critical.intersection(members)
                ),
            },
            "components": {
                "n": len({groups[d] for d in members}),
                "failed": n,
                "released": len(released),
                "missed": len(missed),
                "observed_miss_fraction": rate(len(missed), n),
                "miss_sensitivity": [
                    rate(len(missed), len(set(failed) | unknown_held)),
                    rate(len(possible), len(set(failed) | possible)),
                ],
                "escape_sensitivity": [
                    rate(len(missed), len(released)),
                    rate(len(possible), len(released)),
                ],
                "timely": len(timely),
                "timely_fraction": rate(len(timely), n),
                "median_detected_lead_hours": median(hit_leads.values())
                if hit_leads
                else None,
                "mean_lead_hours_misses_zero": rate(sum(hit_leads.values()), n),
            },
        },
        missed,
        timely,
    )


def paired(members, decisions, groups, labels, lead, critical, minimum):
    reports, missed, timely = {}, {}, {}
    for role in ROLES:
        reports[role], missed[role], timely[role] = score_arm(
            members, decisions[role], groups, labels, lead, critical, minimum
        )
    comparisons = []
    for left, right in combinations(ROLES, 2):
        comparisons.append(
            {
                "left": left,
                "right": right,
                "missed_left_only": len(missed[left] - missed[right]),
                "missed_right_only": len(missed[right] - missed[left]),
                "timely_left_only": len(timely[left] - timely[right]),
                "timely_right_only": len(timely[right] - timely[left]),
            }
        )
    return {"arms": reports, "paired_components": comparisons}


def report(frozen, p, decisions, usage, outcomes):
    ev, book, _, _, plan, graph, units, current, modes, parents, *_ = frozen
    ends, incomplete, tickets = ctl.followup(ev, plan, outcomes, units)
    bad, unknown, critical, *_ = ctl.incidents(
        ev, plan, outcomes, units, ends, graph, parents, tickets
    )
    t = plan["decision_hour"]
    target = t + plan["horizon_hours"]
    lead = {}
    for row in outcomes["cases"]:
        for r in row["projection"]["findings"]:
            if r["truth"] == "failure" and t < r["hour"] <= target:
                d = canonical(r["die"])
                lead[d] = min(lead.get(d, plan["horizon_hours"]), r["hour"] - t)
    require(lead.keys() == bad and bad <= current.keys())
    labels = {}
    joined = defaultdict(set)
    products = defaultdict(set)
    groups = {d: graph.group(d) for d in current}
    for d in current:
        labels[d] = (
            True
            if d in bad
            else None
            if d in unknown or d in incomplete or ends[d] <= target
            else False
        )
        products[units[d]["family"]].add(d)
        joined[groups[d]].add(units[d]["family"])
    critical_dies = set().union(*critical.values())
    minimum = p["min_lead_hours"]

    def scores(ds):
        return paired(ds, decisions, groups, labels, lead, critical_dies, minimum)

    results = {}
    for product, members in products.items():
        results[product] = {
            **scores(members),
            "history_strata": {
                mode: scores({d for d in members if modes[d] == mode})
                for mode in ("first_risk", "recurrence", "history_unknown")
            },
        }
    return {
        **cohort.FLAGS,
        "stage": "adjudication",
        "track": plan["track"],
        "slot": len(book["closed"]) + 1,
        "products": results,
        "usage": usage,
        "min_lead_hours": minimum,
        "horizon_hours": plan["horizon_hours"],
        "unique_components": len(joined),
        "cross_product_components": sum(len(v) > 1 for v in joined.values()),
        "independent_arm_sessions": False,
        "cost_basis": "matched_standard_review_seconds_per_product",
    }


def approval(role, submissions_pin, adjudication_pin, surveillance_pin):
    return {
        "schema": SCHEMA,
        "role": role,
        "bundle_sha256": submissions_pin,
        "adjudication_sha256": adjudication_pin,
        "surveillance_sha256": surveillance_pin,
    }


def audit(
    directory,
    ledger_pin,
    protocol_pin,
    decision_pin,
    submissions_pin,
    adjudication_pin,
    qa_key,
    fa_key,
):
    frozen, p, credentials, decisions, usage = compare_locked(
        directory, ledger_pin, protocol_pin, decision_pin, submissions_pin
    )
    # External reviewers also countersign the joint decision commitment for all arms.
    ev = frozen[0]
    keys = [credential["key"] for credential in credentials.values()] + [qa_key, fa_key]
    require(len(set(keys)) == len(keys))
    signatures = json.loads(ev.load("arms-review.json"), object_pairs_hook=unique)
    exact(signatures, "QA FA surveillance")
    ev.phase = "arms-outcome"
    evidence = ev.original(signatures["surveillance"], True)
    exact(
        evidence,
        "protocol_sha256 followup_sha256 concealed_until_hour uniform_followup no_trial_intervention reviewers original",
    )
    exact(evidence["reviewers"], "QA FA")
    owners = [r["principal"] for r in credentials.values()] + list(
        evidence["reviewers"].values()
    )
    require(all(valid(x) for x in owners) and len(set(owners)) == len(owners))
    ev.original(evidence["original"])
    for role, key in (("QA", qa_key), ("FA", fa_key)):
        signed(
            key,
            signatures[role],
            approval(
                role,
                submissions_pin,
                adjudication_pin,
                signatures["surveillance"]["sha256"],
            ),
        )
    # Enforce the entire v17 enrollment, lineage and outcome-ledger chain, independently.
    cohort.close(directory, ledger_pin, decision_pin, adjudication_pin, qa_key, fa_key)
    ev.phase = "outcome"
    outcomes = ev.pinned("adjudication.json", adjudication_pin)
    require(
        evidence["no_trial_intervention"] is True
        and evidence["uniform_followup"] is True
        and evidence["protocol_sha256"] == frozen[2]["frame"]["protocol"]["sha256"]
        and evidence["followup_sha256"] == outcomes["followup_source"]["sha256"]
        and integer(evidence["concealed_until_hour"]) >= outcomes["as_of_hour"]
    )
    return report(frozen, p, decisions, usage, outcomes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("inputs", nargs="*")
    cli.add_argument("--input", nargs=2, metavar=("FILE", "PIN"))
    parsed = cli.parse_args()
    args = parsed.inputs
    try:
        if parsed.input:
            require(len(args) == 3)
            packet = project(
                *args, {"file": parsed.input[0], "sha256": parsed.input[1]}
            )
            output({**status(), "stage": "input", "input_sha256": sha(encode(packet))})
        elif not args:
            output(status())
        elif len(args) in (3, 5):
            output(preflight(*args))
        elif len(args) == 8:
            output(audit(*args))
        else:
            raise ValueError("Wrong stage")
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise SystemExit(
            "Four-arm records incomplete or inconsistent. No score."
        ) from None
