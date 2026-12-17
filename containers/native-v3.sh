#!/usr/bin/env bash
# From repository root. Model generation is deliberately separate.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD/vault/v3"
mode=$1; shift
case "$mode" in
  silicon-image)
    python3 tools/probench.py check trial
    docker build -t siliconbench-eda:1.0 -f "$root/si/environments/siliconbench-eda/Dockerfile" "$root/si/environments"
    ;;
  silicon)
    # Invoke the official candidate verifier; never mount solutions into a solver.
    python3 tools/probench.py check trial
    sub=$(realpath "$1"); dest=$2
    test -d "$sub"; test ! -e "$dest"
    mkdir -p "$dest"
    docker run --rm --network none --pids-limit 512 --memory=16g --cpus=4 \
        -v "$root/si:/suite:ro" -v "$sub:/submissions:ro" -v "$(realpath "$dest"):/reports" \
        -v "$PWD/tools/v3/seedlog.py:/collector.py:ro" \
        --entrypoint python3 siliconbench-eda:1.0 /collector.py \
        --mode candidate --submissions-dir /submissions --workers 1 --output /reports/results.json
    python3 tools/probench.py normalize siliconbench "$dest/results.json" --out "$dest/import.json"
    ;;
  mi-image)
    python3 tools/probench.py check catalog
    docker build -f "$root/mi/docker/eval.Dockerfile" -t drambench-micius:v3 "$root/mi"
    ;;
  mi-setup)
    python3 tools/probench.py check runtime
    docker run --rm --network none -v "$root/midata:/data/semiconductor_agent" \
      --entrypoint python drambench-micius:v3 -m micius_eval.semiconductor_agent.setup_data --data-root /data/semiconductor_agent
    ;;
  mi-report)
    python3 tools/probench.py normalize semiconductor_agent "$1/summary.json" --out "$2"
    ;;
  ic-image)
    (cd "$root/ic"; docker pull "$(python3 -m benchmarking.eda image)")
    ;;
  ic)
    # Requires a machine with upstream toolchain/PDK profiles installed.
    python3 tools/probench.py check catalog
    casefile=$(realpath "$root/icdata/$1")
    case "$casefile" in "$root/icdata/tasks/"*/case.toml) ;; *) echo 'invalid task path' >&2;exit 2;; esac
    artifact=$(realpath "$2"); dest=$(realpath -m "$3")
    (cd "$root/ic"; python3 -m benchmarking.evaluation evaluate "$casefile" "$artifact" --output "$dest") || {
      rc=$?
      if [[ $rc != 1 || ! -f "$dest/report.json" ]]; then exit "$rc"; fi
    }
    python3 tools/probench.py normalize iclayout "$dest" --out "$dest/import.json"
    ;;
  *) echo 'Select silicon-image, silicon SUBMISSIONS OUT, mi-image, mi-setup, mi-report RUN OUT, ic-image or ic CASE GDS OUT.' >&2;exit 2;;
esac
