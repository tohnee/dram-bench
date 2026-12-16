#!/bin/bash
# Prepare on Debian 13 x86-64. The worker is /usr/bin/python3 (3.13).
set -euo pipefail
cd "$(dirname "$0")/.."
mode=$1
req=(-r containers/worker-requirements.txt)
dest=vault/deps
if [[ "$mode" == science ]]; then
    req+=(-r containers/science-requirements.txt)
    dest=vault/science-deps
elif [[ "$mode" != core ]]; then
    echo 'Use one of core or science' >&2
    exit 2
fi
download=()
if [[ -d vault/wheels ]]; then
    download=(--no-index --find-links vault/wheels)
fi
mkdir -p vault
tmp=$(mktemp -d vault/install-XXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
python3 -m pip install --no-deps --disable-pip-version-check --target "$tmp" --no-compile \
  --only-binary=:all: --python-version 3.13 --require-hashes "${download[@]}" "${req[@]}"
if [[ -e "$dest" ]]; then
    echo "Destination $dest exists. Leaving it unchanged." >&2
    exit 1
fi
mv -- "$tmp" "$dest"
BENCH_DEPS="$PWD/$dest" python3 tools/box.py
