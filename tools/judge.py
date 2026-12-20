"""Deterministic diagnostic judges. No exec, eval, model-authored netlist, shell, or arbitrary RTL."""

import ast
from decimal import Decimal, InvalidOperation
import functools
import json
import math
import operator as op
import random
import re
import sqlite3
import subprocess
import tempfile
from pathlib import Path

OPS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.FloorDiv: op.floordiv,
    ast.Mod: op.mod,
    ast.BitAnd: op.and_,
    ast.BitOr: op.or_,
    ast.BitXor: op.xor,
    ast.LShift: op.lshift,
    ast.RShift: op.rshift,
    ast.Gt: op.gt,
    ast.Eq: op.eq,
    ast.GtE: op.ge,
    ast.Lt: op.lt,
    ast.LtE: op.le,
    ast.NotEq: op.ne,
}


def calc(node, n, d):
    def sub(x):
        return calc(x, n, d)

    if type(node) == ast.Name and node.id in ("n", "d"):
        return n if node.id == "n" else d
    if (
        type(node) == ast.Constant
        and type(node.value) == int
        and node.value.bit_length() <= 32
    ):
        return node.value
    if type(node) == ast.UnaryOp and type(node.op) in [ast.USub, ast.UAdd, ast.Invert]:
        v = {ast.USub: op.neg, ast.UAdd: op.pos, ast.Invert: op.invert}[type(node.op)](
            sub(node.operand)
        )
    elif type(node) == ast.Compare and len(node.ops) == 1:
        v = OPS[type(node.ops[0])](sub(node.left), sub(node.comparators[0]))
    elif type(node) == ast.BinOp:
        r = sub(node.right)
        if isinstance(node.op, (ast.LShift, ast.RShift)) and not 0 <= r <= 32:
            raise ValueError()
        v = OPS[type(node.op)](sub(node.left), r)
    elif type(node) == ast.IfExp:
        v = sub(node.body if sub(node.test) else node.orelse)
    elif type(node) == ast.Call and type(node.func) == ast.Name and not node.keywords:
        v = dict(abs=abs, min=min, max=max)[node.func.id](*map(sub, node.args))
    else:
        raise ValueError()
    if v.bit_length() > 64:
        raise ValueError()
    return v


def expr(f, s):
    if not isinstance(s, str) or len(s) > 300:
        return False
    node = ast.parse(s.strip(), mode="eval").body
    if sum(1 for _ in ast.walk(node)) > 80:
        return False
    rng = random.Random(711)
    for i in range(300):
        d = i % 15 + 1
        n = (
            [0, 1, d, d - 1, d + 1, 2 * d, 2 * d - 1][i // 15]
            if i < 105
            else rng.randrange(65536)
        )
        if f in ("clamp", "wrap", "overlap") and i % 2:
            n = -n
        if f == "toggle":
            d = i % 16
        if f == "sign":
            n = (
                [0, 1, (1 << (d - 1)) - 1, 1 << (d - 1), (1 << d) - 1][i // 15]
                if i < 75
                else n % (1 << d)
            )
        if f == "distance":
            n %= d
        if f == "overlap" and i % 3 == 0:
            n = i % 31 - 15
        if f == "ceil":
            v = math.ceil(n / d)
        elif f == "clamp":
            v = sorted([-d, n, d])[1]
        elif f == "align":
            v = n + (-n) % d
        elif f == "wrap":
            v = divmod(n, d)[1]
        elif f == "toggle":
            v = n + (1 << d) * (-1 if n & (1 << d) else 1)
        elif f == "distance":
            v = min(abs(n), abs(d - n))
        elif f == "sign":
            v = n if n.bit_length() < d else n - (1 << d)
        elif f == "overlap":
            v = len(set(range(10)).intersection(range(n, n + d)))
        else:
            raise KeyError(f)
        ans = calc(node, n, d)
        if type(ans) != int or ans != v:
            return False
    return True


def sql(t, query):
    if (
        not isinstance(query, str)
        or len(query) > 768
        or not re.match(r"^\s*SELECT\s", query, re.I)
    ):
        return False

    def allow(code, table, field, db, view):
        ok = (
            code == sqlite3.SQLITE_SELECT
            or (code == sqlite3.SQLITE_READ and table == "runs")
            or (
                code == sqlite3.SQLITE_FUNCTION
                and field
                in (
                    "min",
                    "max",
                    "count",
                    "sum",
                    "avg",
                    "coalesce",
                    "iif",
                    "row_number",
                )
            )
        )
        return sqlite3.SQLITE_OK if ok else sqlite3.SQLITE_DENY

    con = sqlite3.connect(":memory:")
    try:
        con.execute(
            "CREATE TABLE runs(job TEXT,seq INTEGER,ok INTEGER,ms INTEGER,PRIMARY KEY(job,seq))"
        )
        rand = random.Random(105)
        for i in range(12):
            rows = (
                [
                    (j, k, rand.randrange(2), rand.randrange(1, 6))
                    for j in "WABCD"
                    for k in range(1, rand.randrange(2, 7))
                ]
                if i
                else []
            )
            rand.shuffle(rows)
            con.execute("DELETE FROM runs")
            con.executemany("INSERT INTO runs VALUES(?,?,?,?)", rows)
            want = con.execute(t["gold"]).fetchall()
            budget = iter(range(600))
            con.set_progress_handler(lambda: next(budget, None) is None, 100)
            con.set_authorizer(allow)
            cur = con.execute(query)
            if cur.fetchmany(8) != want:
                return False
            con.set_authorizer(None)
            con.set_progress_handler(None, 0)
        return True
    finally:
        con.close()


def command(d, *cmd):
    p = subprocess.run(cmd, cwd=d, capture_output=True, text=True, timeout=8)
    if p.returncode:
        raise RuntimeError("judge error " + cmd[0] + " " + p.stderr[:180])
    return p.stdout


def expression(s):
    if type(s) != str or len(s) > 110 or not re.fullmatch(r"[abc()~ ^&|\t]+", s):
        raise ValueError()

    def render(x):
        if type(x) == ast.Name and x.id in ("a", "b", "c"):
            return x.id
        if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.Invert):
            return "(~" + render(x.operand) + ")"
        if isinstance(x, ast.BinOp) and type(x.op) in (
            ast.BitAnd,
            ast.BitOr,
            ast.BitXor,
        ):
            return (
                "("
                + render(x.left)
                + {ast.BitAnd: "&", ast.BitOr: "|", ast.BitXor: "^"}[type(x.op)]
                + render(x.right)
                + ")"
            )
        raise ValueError()

    return render(ast.parse(s.strip(), mode="eval").body)


@functools.lru_cache(maxsize=128)
def rtl(s):
    exp = expression(s)
    design = "module chip(input a,b,c,output y); assign y = " + exp + "; endmodule\n"
    tb = """module top;
reg [2:0] q; wire y; integer i;
chip dut(q[2],q[1],q[0],y);
initial begin for(i=0;i<8;i=i+1) begin q=i; #1; $write("%b",y); end end
endmodule
"""
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "design.v").write_text(design)
        (Path(d) / "tb.v").write_text(tb)
        command(d, "iverilog", "-g2012", "-s", "top", "-o", "sim", "design.v", "tb.v")
        result = command(d, "vvp", "sim").strip()
        command(
            d,
            "yosys",
            "-Q",
            "-q",
            "-p",
            "read_verilog design.v; hierarchy -check -top chip; synth -noabc; check -assert",
        )
        if not re.fullmatch("[01]{8}", result):
            raise RuntimeError("unexpected truth table")
        return result


@functools.lru_cache(maxsize=12)
def rise(r, c):
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "rc.cir").write_text(f"""RC rise time
V1 in 0 pulse(0 1 1n 1p 1p 100n 200n)
R1 in out {int(r)}
C1 out 0 {int(c)}p
.tran 2p 35n
.meas tran trise trig v(out) val=0.1 rise=1 targ v(out) val=0.9 rise=1
.end
""")
        log = command(d, "ngspice", "-n", "-b", "rc.cir")
        m = re.search(r"trise\s*=\s*([0-9.eE+-]+)", log)
        if not m:
            raise RuntimeError("ngspice measurement missing")
        return float(m[1]) * 1e9


def canonical(x):
    if isinstance(x, str):
        return " ".join(x.casefold().split())
    if isinstance(x, list):
        return [canonical(i) for i in x]
    if isinstance(x, dict):
        return {k.strip().casefold(): canonical(v) for k, v in x.items()}
    return x


def equal(x, y):
    if type(x) != type(y):
        return type(x) in (int, float) and type(y) in (int, float) and x == y
    if isinstance(x, dict):
        return x.keys() == y.keys() and all(equal(x[k], y[k]) for k in y)
    if isinstance(x, list):
        return len(x) == len(y) and all(map(lambda z: equal(*z), zip(x, y)))
    return x == y


def matches(t, x):
    g = t["gold"]
    s = t["check"]
    k = s["kind"]
    if k == "expr":
        return expr(t["family"], x)
    if k == "sql":
        return sql(t, x)
    if k == "rtl":
        return type(x) == str and rtl(x) == s["truth"]
    if k == "spice":
        return (
            type(x) == int
            and x in s["choices"]
            and math.isclose(rise(x, s["cap_pf"]), s["target_ns"], rel_tol=0.02)
        )
    if k == "numeric":
        # Explicitly rounded or discrete tasks are not measurement tolerances.
        if s.get("representation") == "integer":
            return type(x) is int and x == g
        if s.get("representation") == "decimal":
            return (
                type(x) in (int, float, Decimal)
                and Decimal(str(x)).is_finite()
                and Decimal(str(x)) == Decimal(str(g))
            )
        return (
            type(x) in (int, float)
            and math.isfinite(x)
            and math.isclose(
                x,
                float(g),
                abs_tol=s.get("abs_tol", 1e-6),
                rel_tol=s.get("rel_tol", 1e-6),
            )
        )
    if k not in ("exact", "mapping", "list"):
        raise RuntimeError("unknown judge " + k)
    a, b = canonical(x), canonical(g)
    if k == "list" and s.get("unordered") and isinstance(a, list):
        a = sorted(a, key=repr)
        b = sorted(b, key=repr)
    return equal(a, b)


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("duplicate JSON keys")
    return dict(pairs)


def grade(t, r):
    if r is None:
        return "missing"
    if r.get("error"):
        return "service_error"
    if r["finish"] in (
        "max_tokens",
        "length",
        "MAX_TOKENS",
        "incomplete",
        "max_output_tokens",
    ):
        return "truncated"
    if r["finish"] not in ("stop", "end_turn", "completed", "STOP", "stop_sequence"):
        return "nonstop"
    if not r.get("output"):
        return "empty"
    try:
        v = json.loads(
            r["output"],
            parse_float=Decimal if t.get("check", {}).get("representation") else float,
            object_pairs_hook=unique,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()),
        )
        if type(v) != dict or set(v.keys()) != {"answer"}:
            return "format"
    except (TypeError, ValueError, RecursionError, InvalidOperation):
        return "format"
    try:
        return "pass" if matches(t, v["answer"]) else "wrong"
    except (
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
        SyntaxError,
        sqlite3.Error,
        RecursionError,
    ):
        return "invalid"
