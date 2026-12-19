"""B107 reduced evidence retrieval calibration, never an upstream answer score."""

import math
import re
from collections import Counter
from statistics import mean

from v10.core import V, output, read, require, sha, strict_pairs


def tokens(s):
    return re.findall("[a-z0-9]+", s.casefold())


def canonical(s):
    return " ".join(s.split())


def prepare():
    docs = {}
    items = []
    for f in sorted((V / "fab-bench/QAs").glob("*/*.json")):
        o = read(f)
        expected = set()
        for source in o["gold_context_sources"]:
            text = canonical(source["evidence"])
            k = sha(text.encode())
            docs[k] = text
            expected.add(k)
        require(expected and o["question"])
        items.append((o["test_id"], o["test_type"], o["question"], expected))
    require(len(items) == len(set(x[0] for x in items)) == 200)
    return docs, items


def retrieve(docs, questions):
    bags = {k: Counter(tokens(v)) for k, v in docs.items()}
    df = Counter(t for bag in bags.values() for t in bag)
    avg = mean(b.total() for b in bags.values())

    def score(terms, k):
        bag = bags[k]
        b = 1.2 * (0.25 + 0.75 * bag.total() / avg)
        return sum(
            math.log((len(docs) + 1) / (df[t] + 0.5)) * bag[t] * 2.2 / (bag[t] + b)
            for t in sorted(set(terms) & bag.keys())
        )

    return [
        sorted(docs, key=lambda k: (-score(tokens(q), k), k))[:6] for q in questions
    ]


def grade(docs, items, pred):
    table = {}
    for (_, kind, _, expected), p in strict_pairs(items, pred):
        require(
            isinstance(p, list) and len(p) == len(set(p)) == 6 and set(p) <= docs.keys()
        )
        rank = next((1 / i for i, k in enumerate(p, 1) if k in expected), 0)
        for key in ("overall", kind, "single" if len(expected) == 1 else "multiple"):
            table.setdefault(key, []).append(
                (int(expected <= set(p)), len(expected & set(p)) / len(expected), rank)
            )
    return {
        k: dict(
            n=len(v),
            complete=sum(t[0] for t in v),
            recall_at_6=mean(t[1] for t in v),
            mrr_at_6=mean(t[2] for t in v),
        )
        for k, v in table.items()
    }


def replay():
    docs, items = prepare()
    candidates = retrieve(docs, [z[2] for z in items])
    oracle = [(sorted(z[3]) + sorted(set(docs) - z[3]))[:6] for z in items]
    wrong = [sorted(set(docs) - z[3])[:6] for z in items]
    return dict(
        documents=len(docs),
        scope="gold excerpts only",
        bm25=grade(docs, items, candidates),
        static=grade(docs, items, [sorted(docs)[:6]] * len(items)),
        oracle=grade(docs, items, oracle)["overall"],
        negative=grade(docs, items, wrong)["overall"],
    )


if __name__ == "__main__":
    output(replay())
