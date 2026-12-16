"""Small fixed-harness repair experiment. Only allowlisted guards reach the HDL tools.
The second test is withheld from the message, but its source is public.
"""

import argparse
import itertools
import json
import subprocess
import tempfile
from pathlib import Path

from assets import sha
from export import root
from weights import MODELS

BASE = root / "vendor/refresh"
START = (BASE / "refresh_credit_manager.sv").read_text()
REF = (BASE / "refresh_credit_manager_ref.sv").read_text()
INC = {
    "A": "interval_tick && debt < MAX_DEBT",
    "B": "interval_tick && !refresh_accept && debt < MAX_DEBT",
    "C": "interval_tick && (!refresh_accept || debt == 0) && debt < MAX_DEBT",
    "D": "interval_tick && (!refresh_accept || debt == 0)",
}
DEC = {
    "1": "refresh_accept && debt > 0",
    "2": "refresh_accept && !interval_tick && debt > 0",
    "3": "refresh_accept && debt > 0 && (!interval_tick || debt == MAX_DEBT)",
    "4": "refresh_accept && !interval_tick",
}
SPEC = (
    """Repair this refresh-credit manager by replacing exactly two guards.
At a clock edge, synchronous reset clears debt. Otherwise create one credit on interval_tick.
Retire one credit on refresh_accept only when pre-edge debt is positive.
Apply both updates before clamping the result to [0, MAX_DEBT]. No wrap.
Pick a letter for the increment guard, then a digit for the decrement guard.
Output just the two characters.
"""
    + START
    + "\nIncrement guard choices\n"
    + "\n".join(f"{i}: {g}" for i, g in INC.items())
    + "\nDecrement guard choices\n"
    + "\n".join(f"{i}: {g}" for i, g in DEC.items())
)


def patched(token):
    if len(token) != 2 or token[0] not in INC or token[1] not in DEC:
        raise ValueError("invalid guard pair")
    return START.replace("if (" + INC["A"] + ")", "if (" + INC[token[0]] + ")").replace(
        "if (" + DEC["1"] + ")", "if (" + DEC[token[1]] + ")"
    )


def extra_tb():
    # Reset before each transition and reach state by clocked ticks.
    body = []
    count = 0
    for pre, reset, tick, accept in itertools.product(
        range(5), range(2), range(2), range(2)
    ):
        body.append("step(1,0,0,0);")
        body.extend(f"step(0,1,0,{d});" for d in range(1, pre + 1))
        expected = 0 if reset else min(4, pre - int(accept and pre > 0) + tick)
        body.append(f"step({reset},{tick},{accept},{expected});")
        count += 1
    return (
        """module extra;
logic clk=0, rst=1, interval_tick=0, refresh_accept=0;
wire [2:0] debt;
wire refresh_request, urgent;
refresh_credit_manager dut (.*);
always #5 clk = ~clk;
task automatic step(input logic r,t,a,input integer expected);
begin
 rst=r; interval_tick=t; refresh_accept=a; @(posedge clk); #1;
 if (debt !== expected[2:0] || refresh_request !== (expected>0) || urgent !== (expected>=3))
   $fatal(1,"debt=%0d expected=%0d rst=%0b tick=%0b accept=%0b",debt,expected,r,t,a);
end endtask
initial begin
"""
        + "\n".join(body)
        + '\n$display("PASS"); $finish;\nend\nendmodule\n',
        count,
    )


def validate(src):
    with tempfile.TemporaryDirectory() as d:

        def run(cmd):
            return subprocess.run(
                cmd, cwd=d, text=True, capture_output=True, timeout=10
            )

        (Path(d) / "dut.sv").write_text(src)
        result = {}
        for top, tb in [
            ("public_tb", (BASE / "public_tb.sv").read_text()),
            ("extra", extra_tb()[0]),
        ]:
            (Path(d) / "tb.sv").write_text(tb)
            run(
                ["iverilog", "-g2012", "-s", top, "-o", "sim", "dut.sv", "tb.sv"]
            ).check_returncode()
            p = run(["vvp", "sim"])
            if p.returncode and "FATAL:" not in p.stdout:
                raise RuntimeError("simulator error")
            result[top] = p.stdout.splitlines()[0]
        p = run(
            [
                "yosys",
                "-Q",
                "-q",
                "-p",
                "read_verilog -sv dut.sv; hierarchy -check -top refresh_credit_manager; synth -noabc; check -assert",
            ]
        )
        p.check_returncode()
        result["synth"] = True
        return result


def trial(path, digest):
    import llama_cpp

    if sha(path) != digest:
        raise ValueError("weights drift")
    model = llama_cpp.Llama(
        model_path=str(path),
        verbose=False,
        n_ctx=4096,
        n_threads=6,
        n_threads_batch=6,
        chat_format="chatml",
        seed=42,
    )
    msgs = [dict(role="user", content=SPEC)]
    rows = []
    for _ in range(2):
        grammar = llama_cpp.LlamaGrammar.from_string(
            "root ::= [A-D] [1-4]", verbose=False
        )
        r = model.create_chat_completion(
            messages=msgs, grammar=grammar, max_tokens=8, temperature=0, seed=42
        )
        choice = r["choices"][0]["message"]["content"]
        result = validate(patched(choice))
        rows.append(dict(choice=choice, checks=result, usage=r["usage"]))
        if result["public_tb"] == "PASS":
            break
        msgs.extend(
            [
                dict(role="assistant", content=choice),
                dict(
                    role="user",
                    content="Public simulation failed. "
                    + result["public_tb"]
                    + "\nRevise your patch. Output only the two characters.",
                ),
            ]
        )
    model.close()
    return dict(
        model=path.stem,
        revision=digest,
        engine=llama_cpp.__version__,
        attempts=rows,
        messages=msgs,
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--weights", type=Path, help="also run the three GGUF checkpoints")
    args = p.parse_args()
    matrix = {a + b: validate(patched(a + b)) for a, b in itertools.product(INC, DEC)}
    ref = validate(REF)
    if (
        not ref["public_tb"] == ref["extra"] == "PASS"
        or matrix["A1"]["public_tb"] == "PASS"
    ):
        raise RuntimeError("positive or negative control failed")
    trials = []
    if args.weights:
        trials = [
            trial(args.weights / (m.lower() + "-q4_k_m.gguf"), h)
            for m, rev, h in MODELS
        ]
    print(
        json.dumps(
            dict(
                type="single public repair case",
                transitions=extra_tb()[1],
                reference=ref,
                patches=matrix,
                trials=trials,
            ),
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
