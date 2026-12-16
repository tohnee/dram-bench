#!/usr/bin/env bash
# Requires an offline disposable Linux worker for generated code.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "$#" -lt 1 || "$1" != --isolated || "$(uname -s)" != Linux ]]; then
  echo "Run in a disposable Linux environment: bash tools/reproduce.sh --isolated [--infer]" >&2
  exit 2
fi
mode=${2:-replay}
if [[ "$mode" != replay && "$mode" != --infer ]] || (( $# > 2 )); then exit 2; fi
for command in python3 iverilog vvp yosys ngspice; do command -v "$command" >/dev/null; done
python3 tools/check_data.py
python3 -m unittest discover -s tests
mkdir -p runs
dest=$(mktemp -d runs/check.XXXXXXXX)
echo "Output directory $dest"
python3 tools/execute.py > "$dest/controls.json"
python3 tools/reference.py > "$dest/reference.json"
if [[ "$mode" == --infer ]]; then
  for suite in pilot dram72 sample; do
    limit=128
    if [[ "$suite" == sample ]]; then limit=448; fi
    python3 tools/export.py "$suite" > "$dest/$suite.jsonl"
    python3 tools/local.py "$dest/$suite.jsonl" weights/qwen2.5*.gguf --out "$dest/$suite" --limit "$limit"
  done
  python3 tools/local.py "$dest/pilot.jsonl" weights/qwen2.5*.gguf --out "$dest/structured" --limit 128 --json
  python3 tools/refresh.py --weights weights > "$dest/repair.json"
  python3 tools/build_results.py --isolated --dir "$dest" --out "$dest/local.json"
else
  python3 tools/refresh.py > "$dest/repair.json"
  python3 tools/build_results.py --isolated --out "$dest/local.json"
  cmp results/local.json "$dest/local.json"
fi
python3 - "$dest" <<'PY'
import json, pathlib, sys
d=pathlib.Path(sys.argv[1])
def read(name):
    return json.loads((d/name).read_text()),json.loads((pathlib.Path("results")/name).read_text())
a,b=read("controls.json")
assert a==b
a,b=read("reference.json")
assert [(r["id"],r["status"]) for r in a["rows"]]==[(r["id"],r["status"]) for r in b["rows"]]
assert {k:v["passed"] for k,v in a["refresh"].items()}=={k:v["passed"] for k,v in b["refresh"].items()}
a,b=read("repair.json")
for key in ("patches","reference","transitions"):
    assert a[key]==b[key], key
if a["trials"]:
    print("New guard choices",[[r["choice"] for r in t["attempts"]] for t in a["trials"]])
a,b=read("local.json")
changed=[(x["profile"],x["meta"]["model"],m["id"]) for x,y in zip(a["runs"],b["runs"]) for m,n in zip(x["items"],y["items"]) if m["state"]!=n["state"]]
print("Changed grades vs published run:",len(changed),changed[:20])
print("Control checks passed. Results in",d)
PY
