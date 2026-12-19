#!/bin/bash
# Source from the checkout root to select a local venv and optional user-space EDA tools.
if [ -x "$PWD/.venv/bin/python" ]; then export PATH="$PWD/.venv/bin:$PATH"; fi
export PYTHONPATH="$PWD/tools${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
if [ -x "$PWD/vault/v7/OpenSTA/build/sta" ]; then export PATH="$PWD/vault/v7/OpenSTA/build:$PATH"; fi
if [ -d "$PWD/../tmp/tools7" ]; then
  base=$(cd "$PWD/../tmp/tools7" && pwd)
  export PATH="$base/shims:$base/icarus-verilog/13.0/bin:$base/yosys/0.72/bin:$base/ns/bin:$PATH"
  unset base
fi
