"""Additional private bundle checks: die/stack binding, trace evidence and observation intervals."""

from v6.seal import private, valid
from v7.custody import evidence
from v10.custody import canonical
from v11.core import digest, output, read, require
from v12.field import aggregate, audit


def inspect(directory, pin):
    root = private(directory)
    path = root / "field.json"
    require(valid(pin) and digest(path) == pin and path.resolve().is_relative_to(root))
    x = read(path)
    require(
        x["scope"] == "field-audit"
        and x["roster_complete"] is True
        and x["unit_mapping_reviewed"] is True
    )
    require(type(x["as_of_hour"]) is int and x["as_of_hour"] > x["cutoff_hour"])
    placements = set()
    sites = {}
    dies = {}
    existing = {
        evidence(root, x[k]) for k in ("rights", "roster_evidence", "adjudication")
    }
    closures = {e["closure_digest"] for e in x["events"]}
    channels = {}
    for row in x["roster"]:
        d = canonical(row["die"])
        product, carrier = canonical(row["part"]), canonical(row["carrier"])
        require(
            row["carrier_type"] == ("module" if row["family"] == "DDR5" else "stack")
        )
        require(type(row["position"]) is int and row["position"] >= 0)
        slot = (carrier, row["position"])
        require(slot not in placements and row["stop_hour"] <= x["as_of_hour"])
        placements.add(slot)
        map_hash = evidence(root, row["mapping"])
        require(map_hash not in existing | closures)
        context = (
            row["family"],
            product,
            row["split"],
            canonical(row["site"]),
            map_hash,
        )
        require(sites.setdefault(carrier, context) == context)
        require(channels.setdefault(map_hash, carrier) == carrier)
        dies[d] = (slot, row)
    events = {}
    for e in x["events"]:
        d = canonical(e["die"])
        require(
            d in dies and e["resolution"] == "die" and e["independent_review"] is True
        )
        slot, r = dies[d]
        require(
            type(e["position"]) is int
            and slot == (canonical(e["carrier"]), e["position"])
        )
        require(e["closed_hour"] <= x["as_of_hour"] and e["family"] == r["family"])
        h = evidence(root, e["trace"])
        require(h not in existing | closures | set(channels))
        require(
            events.setdefault(h, canonical(e["incident"])) == canonical(e["incident"])
        )
    require(digest(path) == pin)
    result = audit(root, pin)
    require(result == aggregate(x["roster"], x["events"], x["cutoff_hour"]))
    require(digest(path) == pin)
    result.update(
        carriers=len(sites),
        distinct_trace_files=len(events),
        authorization_verified=False,
    )
    return result


if __name__ == "__main__":
    import argparse

    cli = argparse.ArgumentParser()
    cli.add_argument("directory")
    cli.add_argument("pin")
    args = cli.parse_args()
    output(inspect(args.directory, args.pin))
