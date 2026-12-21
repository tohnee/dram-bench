# DRAM Bench v0.22.0

From the repository root with Python 3.12, run `make replay22` for the offline evidence checks. Run `make gdpx22` for attribution, public links and a synthetic arithmetic example. [GDPx by SemiAnalysis](https://gdpx.semianalysis.com/domains/chip-design) is an external reference only. See the [terms](https://gdpx.semianalysis.com/terms), [four-layer runner](../tools/v22/README.md) and [research report](review-v22.zh.md). L1 through L3 have separate local forms. L4 requires controlled field evidence.

## Historical quickstart for DRAM Bench 0.1.0

The release contains 600 recorded generations from three Q4_K_M Qwen2.5 Instruct checkpoints, plus one separate two-turn RTL repair exercise. Each model saw 152 distinct primary prompts. The 48 diagnostic prompts were repeated with constrained decoding. These are public development scores. They cannot establish frontier model quality or production readiness.

Open `web/index.html` locally. Use `make site` to regenerate it from the published data.

## Audit the release

In a disposable offline Linux worker, install CPython 3.12, libseccomp2, iverilog and vvp, yosys and ngspice. No model access is needed to regrade.

```bash
make verify
bash tools/reproduce.sh --isolated
```

For fresh inference, provision `requirements-local.txt` and run `python3 tools/weights.py` during networked setup. Then disconnect networking and run `bash tools/reproduce.sh --isolated --infer`. The flag acknowledges isolation. It does not provision the worker. Use read-only inputs, no secrets, bounded resources and separate storage for predictions.

## Download and score

```bash
python3 tools/assets.py list
python3 tools/assets.py fetch gh/ve gh/rtl hf/cvdp gh/cvdp
python3 tools/assets.py verify gh/ve gh/rtl hf/cvdp gh/cvdp
python3 tools/run.py --suite pilot
python3 tools/score.py pilot results/predictions/pilot/*.jsonl > report.json
```

The provider command only checks configuration by default. The scoring command creates a browser-importable report. The full catalog is in [the source lock](../data/sources.lock.json), [extensions](../data/extensions.json) and [replay data](../data/workload.json). Check [attribution and licenses](../NOTICE.md) before redistributing. The full [protocol](protocol.zh.md) and [dataset review](datasets.zh.md) are in Chinese.
