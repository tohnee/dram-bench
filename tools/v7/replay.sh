#!/bin/bash
set -euo pipefail
ulimit -c 0
python_bin="${PYTHON:-python3}"
work=$(mktemp -d "${TMPDIR:-/tmp}/dram-replay.XXXXXXXX")
echo "Results directory $work"
for task in circuits controls cvdp drampy dramsys dream eda etch hwe litedram micius power semi sim; do
  echo "Running $task"
  "$python_bin" tools/bench7.py native "$task" > "$work/replay-$task.json"
done
"$python_bin" tools/bench7.py check-replay "$work"
