#!/bin/bash
# Build a clean set of public inputs. The grader and answer files stay separate.
set -euo pipefail
dest=${1:?supply a new destination directory}
mkdir "$dest"
for suite in cvdp drampy circuits micius ddr power etch semi dream latency pilot timing-certificate eco; do
  "${PYTHON:-python3}" tools/bench7.py export "$suite" > "$dest/$suite.json"
done
for item in 907 2420 4625; do
  "${PYTHON:-python3}" tools/bench7.py hwe "$item" export "$dest/hwe-$item"
done
"${PYTHON:-python3}" tools/bench7.py lite export "$dest/controller"
cp docs/tasks-v7.zh.md "$dest/README.md"
