"""Self-contained, full-tree repository tasks. Assertions stay in the supervisor."""

import json, random, tempfile, subprocess
from pathlib import Path
import box

BASE = {
    "warehouse": (
        """Field report: quantities on the stock ledger occasionally disagree between file import, dashboard and shipment export. Duplicate transmissions are being charged twice. Repair end to end. A CSV line is event ID, SKU, signed integer units. Normalize surrounding spaces and SKU to uppercase everywhere. IDs are case-sensitive after trimming. At each public ledger-consuming interface keep only the first occurrence of each ID even when it is redelivered with a different payload. Preserve order and zero-net SKUs. Movement history must contain the accepted events exactly once. The dashboard is a mapping SKU -> units. Export as sorted SKU,units lines, no header or trailing newline. Direct calls with legacy lists (rows of [id,sku,int], not yet normalized or deduplicated) remain supported. Empty input is valid. Preserve all public signatures and data formats.""",
        {
            "readers.py": """def ingest(text):
    rows = []
    for line in text.splitlines():
        k, sku, units = line.split(',')
        rows.append([k.strip(),sku.strip(),int(units)])
    return rows
""",
            "ledger.py": """def balances(rows):
    d = {}
    for key, sku, n in rows:
        d[sku] = d.get(sku,0)+n
    return d
""",
            "shipping.py": """def dump(rows):
    return '\\n'.join(f'{s},{n}' for _,s,n in rows)
""",
            "ui.py": """from readers import ingest
from ledger import balances
from shipping import dump
def view(csv):
    rows = ingest(csv)
    return {'history':rows, 'dashboard':balances(rows), 'export':dump(rows)}
""",
            "billing.py": "def charge(n,price):\n    return max(n,0)*price\n",
            "theme.py": "def foreground():\n    return 'cyan'\n",
        },
        "from ui import view;from readers import ingest;from ledger import balances;from shipping import dump;from billing import charge\nr,t=item; result=[ingest(t),balances(r),dump(r),view(t),charge(-2,9)]",
    ),
    "calendar": (
        """Implement a new maintenance-window mode for a slot booking service. In addition to existing 'begin:end' half-open reservations now accept '!begin:end' closures. Inputs are integer minutes within 0..1440, begin < end. The parse operation must keep pairs for reservations, represent closures as tuples (begin,end,'closed'). Every public slot-query interface, including direct calls on parsed tuples, returns only free STARTS that are multiples of step from zero, whose full length fits within [0,limit), never intersecting either type. Duplicates, nested and unsorted intervals are valid. Count only reservations in the public report's existing count field and add a 'closures' count (lines, before union). The new key must also appear with zero. Preserve previous defaults and field names. Ignore blank lines.""",
        {
            "codec.py": """def parse(s):
    return [tuple(map(int, line.split(':'))) for line in s.splitlines() if line.strip()]
""",
            "slots.py": """def available(windows,limit=60,step=10,length=10):
    return [i for i in range(0,limit,step) if not any(a<=i<b for a,b in windows)]
""",
            "report.py": """from codec import parse
from slots import available
def summary(text,**opts):
    w = parse(text)
    return {'count':len(w),'starts':available(w,**opts)}
""",
            "client.py": """from report import summary
def first(text,**options):
    starts=summary(text,**options)['starts']
    return starts[0] if starts else None
""",
            "styles.py": "DEFAULT_EXPIRE=45\n",
            "names.py": "DAYS='MTWTFSS'\n",
        },
        "from codec import parse;from slots import available;from report import summary;from client import first\ns,w,opt=item;result=[parse(s),available(list(map(tuple,w)),**opt),summary(s,**opt),first(s,**opt)]",
    ),
    "registry": (
        """Fix rollout of pre-release builds and restore the CLI and direct API contract. A valid release is exactly three ASCII decimal integers separated by dots, each without leading zeros unless zero; optionally '-rc.N' where N follows the same integer rule. Every other string must be ignored by list-taking operations, and rejected by valid(). For every supported direct operation and CLI list, deduplicate exact strings and sort DESCENDING, comparing major/minor/patch numerically then final ahead of its RCs, larger RC first. New stable=True option on select and show excludes RCs before applying limit (None means unlimited, nonnegative integer otherwise). Preserve show output as space-separated and preserve prior positional limit argument. latest now accepts stable=False too and returns None if none qualify. No external packages.""",
        {
            "check.py": "def valid(s):\n    return len(s.split('.'))==3\n",
            "rollout.py": """from check import valid
def select(tags,limit=None):
    return sorted([x for x in tags if valid(x)], reverse=True)[:limit]
def latest(tags):
    return select(tags)[0]
""",
            "console.py": """from rollout import select
def show(tags,limit=None):
    return ' '.join(select(tags,limit))
""",
            "api.py": "from rollout import latest\ndef choose(tags):\n    return latest(tags)\n",
            "paths.py": "CACHE='registry.v1'\n",
            "policy.py": "def experimental(user):\n    return user=='developer'\n",
        },
        "from check import valid;from rollout import select,latest;from console import show;from api import choose\nt,n=item;result=[list(map(valid,t)),select(t,n),select(t,n,stable=True),show(t,n),show(t,n,stable=True),latest(t),latest(t,stable=True),choose(t)]",
    ),
    "stream": (
        """Add explicit delete events and out-of-order handling to our replicated preference store. Input is a list of JSON lines containing a string key, nonnegative integer revision rev, and either value (any JSON including null/false) or delete:true. Keep the raw event objects, including tombstones, unchanged. At each key, the largest revision wins. At equal revision deletion beats writes; among writes last arrival wins. The persisted checkpoint mapping key->winning event must retain tombstones across all boundaries, including direct calls with two successive batches. Only the client snapshot mapping key->value omits tombstones. Existing mapping arguments must never be mutated. Keep API names and defaults. Empty inputs are valid.""",
        {
            "transport.py": "import json\ndef receive(lines):\n    return [j for j in map(json.loads,lines) if j.get('value')]\n",
            "state.py": """def merge(base, events):
    for e in events:
        base[e['key']]=e
    return base
""",
            "views.py": "def render(base):\n    return {k:v['value'] for k,v in base.items()}\n",
            "runner.py": """from transport import receive
from state import merge
from views import render
def replay(batches):
    cache={}
    for lines in batches:
        cache=merge(cache,receive(lines))
    return render(cache)
""",
            "audit.py": "def tag(event):\n    return event['rev']\n",
            "health.py": "def alive():\n    return True\n",
        },
        "from runner import replay;from transport import receive;from state import merge;from views import render\nx,y,lines=item;a=merge({},x);snap=json.loads(json.dumps(a));b=merge(a,y);result=[receive(lines[0]),snap,a,b,render(b),replay(lines)]",
    ),
}


def public():
    return {
        key: {"issue": v[0], "tree": dict(sorted(v[1].items()))}
        for key, v in BASE.items()
    }


def vectors(key):
    rng = random.Random(77651)
    r = rng.randrange
    for i in range(36):
        if key == "warehouse":
            rows = [
                [
                    rng.choice([" a", "A", "b ", "c", "a ", "Z"]),
                    rng.choice(["Tc ", " tC", "Q", "xY "]),
                    r(-9, 9),
                ]
                for _ in range(i % 14)
            ]
            unique = {}
            for k, sku, n in rows:
                unique.setdefault(k.strip(), [k.strip(), sku.strip().upper(), n])
            keep = list(unique.values())
            d = {s: sum(x[2] for x in keep if x[1] == s) for _, s, _ in keep}
            s = "\n".join(f"{k},{v}" for k, v in sorted(d.items()))
            yield (
                [rows, "\n".join(",".join(map(str, p)) for p in rows)],
                [keep, d, s, dict(history=keep, dashboard=d, export=s), 0],
            )
        if key == "calendar":
            w = []
            for j in range(i % 9):
                a = r(88)
                w.append([a, a + r(1, 20)] + (["closed"] if r(2) else []))
            t = "\n".join(("!" if len(x) > 2 else "") + f"{x[0]}:{x[1]}" for x in w)
            o = (
                {}
                if i % 8 == 0
                else {"step": r(3, 15), "length": r(1, 25), "limit": r(1, 100)}
            )
            d = {"step": 10, "length": 10, "limit": 60} | o
            occupied = {q for x in w for q in range(x[0], x[1])}
            starts = [
                q
                for q in range(0, d["limit"] - d["length"] + 1, d["step"])
                if not occupied.intersection(range(q, q + d["length"]))
            ]
            count = sum(len(x) == 2 for x in w)
            yield (
                [t, w, o],
                [
                    w,
                    starts,
                    dict(count=count, closures=len(w) - count, starts=starts),
                    next(iter(starts), None),
                ],
            )
        if key == "registry":
            choices = [
                "0.0.0",
                "10.0.1",
                "1.3.2",
                "1.3.11",
                "2.0.0-rc.0",
                "1.3.11-rc.10",
                "1.3.11-rc.2",
            ]
            bad = [
                "٠.0.0",
                "2.0.1-rc.01",
                "X.Y.Z",
                "01.0.0",
                "3.0.0\n",
                "1.0",
                "1..0",
                "1.0.0+abc",
                "",
            ]
            t = rng.choices(choices + bad, k=i)
            n = rng.choice([None, 0, 2, 3, 5])
            order = [choices[idx] for idx in (1, 4, 3, 5, 6, 2, 0) if choices[idx] in t]
            stable = [v for v in order if "-" not in v]
            head = next(iter(order), None)
            yield (
                [t, n],
                [
                    [v in choices for v in t],
                    order[:n],
                    stable[:n],
                    " ".join(order[:n]),
                    " ".join(stable[:n]),
                    head,
                    next(iter(stable), None),
                    head,
                ],
            )
        if key == "stream":
            batches = [
                [
                    dict(
                        key=rng.choice("ab"),
                        rev=r(4),
                        **(
                            {"delete": True}
                            if not r(3)
                            else {"value": rng.choice([False, None, 0, 1, "", {}, [1]])}
                        ),
                    )
                    for _ in range((i + j) % 10)
                ]
                for j in (0, 3)
            ]

            def win(events):
                return {
                    e["key"]: e
                    for e in sorted(events, key=lambda z: (z["rev"], "delete" in z))
                }

            x, y = batches
            a = win(x)
            b = win(x + y)
            v = {k: z["value"] for k, z in b.items() if "value" in z}
            yield (
                [x, y, [list(map(json.dumps, z)) for z in batches]],
                [x, a, a, b, v, v],
            )


def judge(key, changes):
    issue, tree, call = BASE[key]
    if (
        not isinstance(changes, dict)
        or changes.keys() - tree.keys()
        or not all(isinstance(v, str) and len(v) < 30000 for v in changes.values())
    ):
        return {"passed": False, "stage": "format"}
    files = {p for p, s in changes.items() if s.strip() != tree[p].strip()}
    examples = list(vectors(key))
    program = (
        "import json,sys\nfor item in json.load(sys.stdin):\n"
        + "".join("    " + line + "\n" for line in call.splitlines())
        + "    print(json.dumps(result,allow_nan=False,sort_keys=True))"
    )
    with tempfile.TemporaryDirectory() as d:
        for name, s in (tree | changes).items():
            (Path(d) / name).write_text(s)
        try:
            p = box.run(
                ["python3", "-c", program],
                d,
                json.dumps([x for x, _ in examples]),
                timeout=12,
            )
        except subprocess.TimeoutExpired:
            return dict(passed=False, stage="timeout")
    lines = p.stdout.splitlines()

    def match(line, desired):
        try:
            return json.dumps(json.loads(line), sort_keys=True) == json.dumps(
                desired, sort_keys=True
            )
        except (ValueError, RecursionError):
            return False

    n = sum(match(line, expected) for line, (_, expected) in zip(lines, examples))
    return dict(
        passed=bool(
            not p.returncode and n == len(lines) == len(examples) and len(files) >= 2
        ),
        matched=n,
        total=len(examples),
        files=sorted(files),
        exit=p.returncode,
    )
