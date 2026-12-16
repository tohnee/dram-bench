"""Sequential RTL recovery and mutation-DV with separately compiled simulators."""

import re, tempfile, random, subprocess
from pathlib import Path
import box

HEADER = "module queue(input clk, rst, flush, push, pop, input [7:0] din, output [2:0] used, output [7:0] head);"
RTL = (
    HEADER
    + """
 reg [7:0] q[0:2];
 reg [2:0] n;
 assign head = n==0 ? 8'hff : q[0];
 assign used=n;
 wire take=pop && n!=0;
 wire put=push && (n<3 || take);
 always @(posedge clk)
   if (rst) n<=0;
   else if(flush) begin n<=push; q[0]<=din; end
   else begin
     n<=n+put-take;
     if(take) begin q[0]<=q[1]; q[1]<=q[2]; end
     if(put) q[n-take]<=din;
   end
endmodule
"""
)
MUT = [
    ("n<3 || take", "n<3"),
    ("n<=push;", "n<=0;"),
    ("if (rst) n<=0;", "if (rst && !push) n<=0;"),
    ("q[1]<=q[2]", "q[1]<=q[1]"),
    ("q[n-take]<=din;", "q[n-take]<=n==2 && !take ? {1'b0,din[6:0]}:din;"),
    ("8'hff", "8'h00"),
    ("wire take=pop && n!=0;", "wire take=pop && n!=0 && !(n==1 && push);"),
    ("q[0]<=din;", "q[0]<=din^8'h80;"),
]
PROBE = """Vectors are a JSON array of rows [rst,flush,push,pop,din], all numbers integers. Controls 0/1; data 0..255. First row must be [1,0,0,0,0]. Sample [used,head] after each rising edge, including reset. One trace, no other resets implied. Round 1: submit a diagnostic trace up to 32 cycles to observe the live design. This probe is not a scored submission. Round 2: after receiving traces, submit the repair/test. One more submission allowed only if feedback indicates failure."""


def prompt(mode):
    if mode == "rtl":
        issue = (
            """Implement synthesizable FIFO compatible with this partially documented reference. """
            + HEADER
            + """ Unknown constant logical depth in 2..5, synchronous reset empties it. Pop takes the oldest word if present, push appends if space, no fall-through. Infer simultaneous operations (including at full/empty), flush priority, and empty head value by probing. Output entire plain Verilog module on implementation rounds. Only this module, no system tasks/functions, directives, delays, simulation-only constructs or hierarchy references. A mismatch returns a short counterexample."""
        )
    else:
        issue = """Write a short directed verification trace for an 8-bit synchronous FIFO, depth 3. Reset dominates all; flush discards everything, accepting a simultaneous push as the new sole element. Else pop if nonempty, then push if space after pop. Return head FF when empty. Eight anonymous single-defect implementations have different response to one or more of simultaneous operations, reset, shifting, bit errors or empty data. You receive the good response and the first difference for each implementation on your probe. Submit a single NEW compact trace of at most 14 cycles killing ALL eight (any [used,head] mismatch) including the initial reset. Score is all or nothing. No changes to DUT."""
    return {"protocol": PROBE, "issue": issue}


def valid(trace, cap):
    return (
        type(trace) == list
        and 1 <= len(trace) <= cap
        and trace[0] == [1, 0, 0, 0, 0]
        and all(
            type(r) == list
            and len(r) == 5
            and all(
                type(v) == int and 0 <= v <= (255 if i == 4 else 1)
                for i, v in enumerate(r)
            )
            for r in trace
        )
    )


def simulate(rtl, trace, synth=False):
    tb = """module tb;
 reg clk,rst,flush,push,pop;
 reg [7:0] din;
 wire [2:0] used;
 wire [7:0] head;
 queue dut(clk,rst,flush,push,pop,din,used,head);
 integer f,ok;
 initial begin
 clk=0; f=$fopen("/work/stim","r");
 while(!$feof(f))begin
 ok=$fscanf(f,"%d %d %d %d %d\\n",rst,flush,push,pop,din);
 if(ok==5) begin #5;clk=1;#2;$display("%0d %0d",used,head);#3;clk=0; end
 end
 $finish;
 end
endmodule
"""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d)
        (p / "dut.v").write_text(rtl)
        (p / "tb.v").write_text(tb)
        (p / "stim").write_text("".join(" ".join(map(str, r)) + "\n" for r in trace))
        cmd = "iverilog -g2012 -s tb -o /tmp/sim dut.v tb.v && vvp /tmp/sim"
        if synth:
            cmd = (
                "yosys -q -p 'read_verilog -sv dut.v; hierarchy -check -top queue; proc; opt; memory; opt; check -assert' && "
                + cmd
            )
        res = box.run(["bash", "-ec", cmd], p, leaf=False, timeout=20)
        if res.returncode:
            raise ValueError(res.stderr[-400:])
        out = [
            x.split()
            for x in res.stdout.splitlines()
            if re.fullmatch(r"[0-9xz]+ [0-9xz]+", x)
        ]
        if len(out) != len(trace):
            raise RuntimeError((res.stdout[:240], res.stderr[:230]))
        return [[int(x) if x.isdigit() else x for x in row] for row in out]


def difference(a, b):
    return next((dict(cycle=i, observed=v) for i, v in enumerate(b) if a[i] != v), None)


def survey(trace, mutants):
    g = simulate(RTL, trace)
    result = dict(reference=g)
    if mutants:
        result["mutants"] = {
            f"M{i}": difference(g, simulate(RTL.replace(a, b), trace))
            for i, (a, b) in enumerate(MUT)
        }
    return result


def probe(mode, trace):
    if not valid(trace, 32):
        return {"invalid_probe": True}
    return survey(trace, mode == "dv")


def regression(seed):
    rng = random.Random(seed)
    cases = [[1, 0, 0, 0, 0]]
    for fill in range(5):
        for mask in range(16):
            cases.append([1, 0, 0, 0, 0])
            cases.extend([0, 0, 1, 0, rng.randrange(256)] for _ in range(fill))
            cases.append([(mask >> k) & 1 for k in range(4)] + [rng.randrange(256)])
            cases.extend([[0, 0, 0, 1, 0]] * 4)
    cases.extend(
        [
            int(rng.random() < 0.04),
            int(rng.random() < 0.09),
            rng.randrange(2),
            rng.randrange(2),
            rng.randrange(256),
        ]
        for _ in range(400)
    )
    return cases


def grade(mode, ans):
    if mode == "dv":
        if not valid(ans, 14):
            return dict(passed=False, stage="format")
        report = survey(ans, True)
        return dict(passed=all(report["mutants"].values()), **report)
    if not isinstance(ans, str) or len(ans) > 12000:
        return dict(passed=False, stage="format")
    clean = re.sub(r"(?s:/\*.*?\*/)|//[^\n]*", "", ans)
    if (
        re.search(r"[$#\x60.]|\b(initial|force|release|bind|wait|fork|tb)\b", clean)
        or len(re.findall(r"\bmodule\b", clean)) != 1
    ):
        return dict(passed=False, stage="restricted RTL")
    t = regression(1027)
    ref = simulate(RTL, t)
    try:
        got = simulate(ans, t, True)
    except (ValueError, subprocess.TimeoutExpired) as e:
        return dict(passed=False, stage="compile", reason=str(e)[:300])
    bad = difference(ref, got)
    if bad:
        i = bad["cycle"]
        return dict(
            passed=False,
            stage="sim",
            recent=t[max(0, i - 6) : i + 1],
            reference=ref[i],
            **bad,
        )
    return dict(passed=True, cycles=len(t))
