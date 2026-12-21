PYTHON ?= python3
.PHONY: test verify site preflight
test:
	$(PYTHON) -m unittest discover -s tests -v
verify:
	$(PYTHON) tools/check_data.py
site:
	$(PYTHON) tools/site.py
preflight:
	$(PYTHON) tools/run.py

.PHONY: verify7 test7 replay7
verify7:
	$(PYTHON) tools/bench7.py verify
test7:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v7.py' -v
replay7:
	PYTHON="$(PYTHON)" bash tools/v7/replay.sh

.PHONY: verify8 test8
verify8:
	PYTHONPATH=tools $(PYTHON) -m v8.evidence
test8:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v8.py' -v

.PHONY: handbook handbook-check
handbook:
	$(PYTHON) tools/handbook.py index
	$(PYTHON) tools/render_handbook.py
	$(PYTHON) tools/handbook.py check
handbook-check:
	$(PYTHON) -m unittest discover -s tests -p 'test_handbook.py' -v

.PHONY: verify9 test9 replay9
verify9:
	PYTHONPATH=tools $(PYTHON) -m v9.evidence
test9:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v9.py' -v
replay9:
	PYTHONPATH=tools $(PYTHON) -m v9.pilot replay
	PYTHONPATH=tools $(PYTHON) -m v9.stress replay
	PYTHONPATH=tools $(PYTHON) -m v9.statistics9 | diff - results/v9/intervals.json

.PHONY: verify10 test10 replay10
verify10:
	PYTHONPATH=tools $(PYTHON) -m v10.evidence
test10:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v10.py' -v
replay10: verify10
	PYTHONPATH=tools $(PYTHON) -m v10.assets --phm
	@set -e; for module in rtl dft drc fab netlist wafer cases phm transfer diagnostics; do \
		echo "Replaying $$module"; \
		PYTHONPATH=tools $(PYTHON) -m v10.$$module | diff - results/v10/$$module.json; \
	done
	PYTHONPATH=tools $(PYTHON) -m v10.pilot replay

.PHONY: verify11 test11 replay11
verify11:
	PYTHONPATH=tools $(PYTHON) -m v11.evidence
test11:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v11.py' -v
replay11: verify11
	PYTHONPATH=tools $(PYTHON) -m v11.assets
	PYTHONPATH=tools $(PYTHON) -m v11.wafer_source
	@set -e; for module in curves wafer refresh vendor rtl timing placement archive rca diagnostics; do \
		echo "Replaying $$module"; \
		PYTHONPATH=tools $(PYTHON) -m v11.$$module | diff - results/v11/$$module.json; \
	done
	PYTHONPATH=tools $(PYTHON) -m v11.pilot replay

.PHONY: verify12 test12 assets12 replay12
verify12:
	PYTHONPATH=tools $(PYTHON) -m v12.evidence
test12:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v12.py' -v
assets12:
	PYTHONPATH=tools $(PYTHON) -m v12.evidence --timing-assets
	PYTHONPATH=tools $(PYTHON) -m v12.upstream --fetch
	PYTHONPATH=tools $(PYTHON) -m v12.bank_replay --fetch
	PYTHONPATH=tools $(PYTHON) -m v12.device --fetch | diff - results/v12/device.json
replay12: verify12
	@set -e; for module in upstream device timing timing_rtl bank_replay statistics12 sensitivity transfer; do \
		case $$module in timing_rtl) name=timing-rtl;; bank_replay) name=bank;; statistics12) name=statistics;; *) name=$$module;; esac; \
		echo "Replaying $$module"; \
		PYTHONPATH=tools $(PYTHON) -m v12.$$module | diff - results/v12/$$name.json; \
	done

.PHONY: verify13 test13 assets13 replay13
verify13:
	PYTHONPATH=tools $(PYTHON) -m v13.evidence
test13:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v13.py' -v
assets13:
	PYTHONPATH=tools $(PYTHON) -m v13.assets
	PYTHONPATH=tools $(PYTHON) -m v12.evidence --timing-assets
replay13: verify13
	@set -e; for module in timing papers fin shift constraint mixed device gate analysis followup witness field_trial strata; do \
		case $$module in analysis) name=summary;; gate) name=gates;; field_trial) name=field;; *) name=$$module;; esac; \
		echo "Replaying $$module"; \
		OPENBLAS_NUM_THREADS=1 PYTHONPATH=tools $(PYTHON) -m v13.$$module | diff - results/v13/$$name.json; \
	done

.PHONY: verify14 test14 assets14 replay14
verify14:
	PYTHONPATH=tools $(PYTHON) -m v14.evidence
test14:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v14.py' -v
assets14: assets13
	PYTHONPATH=tools $(PYTHON) -m v14.inputs
	PYTHONPATH=tools $(PYTHON) -m v14.dfi --assets
	PYTHONPATH=tools $(PYTHON) -m v14.maps --assets
replay14: verify14
	@set -e; for module in appendix field constraints timing dfi dwc maps lab transfer prospective traced; do \
		case $$module in prospective) name=windows;; *) name=$$module;; esac; \
		echo "Replaying $$module"; \
		PYTHONPATH=tools $(PYTHON) -m v14.$$module | diff - results/v14/$$name.json; \
	done
	PYTHONPATH=tools $(PYTHON) -m v14.audit --replay | diff - results/v14/summary.json

.PHONY: verify15 test15 assets15 replay15
verify15:
	PYTHONPATH=tools $(PYTHON) -m v15.evidence
test15:
	$(PYTHON) -m unittest discover -s tests -p 'test_*v15.py' -v
assets15: assets13
	PYTHONPATH=tools $(PYTHON) -m v14.inputs
	PYTHONPATH=tools $(PYTHON) -m v14.maps --assets
	PYTHONPATH=tools $(PYTHON) -m v15.plic --fetch
	PYTHONPATH=tools $(PYTHON) -c "from v6.field import fetch;fetch()"
replay15: verify15
	@set -e; mkdir -p runs/v15; for module in field rig burst timing plic clock state vqa lab; do \
		echo "Replaying $$module"; \
		PYTHONPATH=tools $(PYTHON) -m v15.$$module > runs/v15/$$module.json; \
		diff -q runs/v15/$$module.json results/v15/$$module.json; \
	done
	PYTHONPATH=tools $(PYTHON) -m v15.audit --full | diff - results/v15/summary.json

.PHONY: verify16 test16 replay16
verify16:
	PYTHONPATH=tools $(PYTHON) -m v16.evidence

test16:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v16*.py' -v

# Offline replay only. Never create new requests, measurements or private outputs here.
replay16: verify16
	PYTHONPATH=tools $(PYTHON) -m v16.field --native
	PYTHONPATH=tools $(PYTHON) -m v16.plant --native
	@set -e; mkdir -p runs/v16; for module in devices stimuli engineering; do \
		PYTHONPATH=tools $(PYTHON) -m v16.$$module > runs/v16/$$module.json; \
		diff -q runs/v16/$$module.json results/v16/$$module.json; \
	done

.PHONY: verify17 test17 assets17 replay17 device17
verify17:
	PYTHONPATH=tools $(PYTHON) -m v17.evidence

test17:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v17*.py' -v

# Optional, public network. Research-only SmartMem terms and prior prerequisites in docs.
assets17:
	PYTHONPATH=tools $(PYTHON) -m v17.source fetch
	PYTHONPATH=tools $(PYTHON) -m v17.source fetch --second
	PYTHONPATH=tools $(PYTHON) -m v17.eda fetch
device17:
	PYTHONPATH=tools $(PYTHON) -m v17.device --native

# No model calls. Repopulate the local feature cache with 'v17.source extract' first.
replay17: verify17
	PYTHONPATH=tools $(PYTHON) -m v17.replay public
	PYTHONPATH=tools $(PYTHON) -m v17.position --native
	PYTHONPATH=tools $(PYTHON) -m v17.wafer --native
	@mkdir -p runs/v17
	PYTHONPATH=tools $(PYTHON) -m v17.eda native > runs/v17/eda.json
	diff -q runs/v17/eda.json results/v17/eda.json

.PHONY: verify18 test18 assets18 device18 replay18 sources18 controls18 circuits18
verify18:
	PYTHONPATH=tools $(PYTHON) -m v18.evidence

test18:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v18*.py' -v

# Optional network. Requires the previous SmartMem index, research permissions and native assets.
assets18:
	PYTHONPATH=tools $(PYTHON) -m v18.source fetch
	PYTHONPATH=tools $(PYTHON) -m v18.source extract
	PYTHONPATH=tools $(PYTHON) -m v18.wafer fetch

device18:
	PYTHONPATH=tools $(PYTHON) -m v18.device --native

# Rebuild both inputs and public controls, then exercise the original design files.
replay18: verify18 sources18 controls18 circuits18

sources18:
	PYTHONPATH=tools $(PYTHON) -m v18.source verify

controls18:
	PYTHONPATH=tools $(PYTHON) -m v18.field public

circuits18:
	@mkdir -p runs/v18
	PYTHONPATH=tools $(PYTHON) -m v18.wafer native > runs/v18/wafer.json
	diff -q runs/v18/wafer.json results/v18/wafer.json
	PYTHONPATH=tools $(PYTHON) -m v18.eda native > runs/v18/eda.json
	diff -q runs/v18/eda.json results/v18/eda.json

.PHONY: verify19 test19 replay19 program19
verify19:
	PYTHONPATH=tools $(PYTHON) -m v19 verify
test19:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v19*.py' -v
replay19: verify19
	PYTHONPATH=tools $(PYTHON) -m v19 replay
program19: verify19
	PYTHONPATH=tools $(PYTHON) -m v19 program-control

.PHONY: verify20 test20 fetch20 audit20 replay20
verify20:
	PYTHONPATH=tools $(PYTHON) -m v20 verify
	PYTHONPATH=tools $(PYTHON) -m v20_saved verify
test20:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v20*.py' -v
fetch20:
	PYTHONPATH=tools $(PYTHON) -m v20 fetch
audit20:
	PYTHONPATH=tools $(PYTHON) -m v20 audit
replay20: verify20
	PYTHONPATH=tools $(PYTHON) -m v20 replay-dram
	PYTHONPATH=tools $(PYTHON) -m v20 replay-boundaries

.PHONY: verify22 test22 replay22 layers22 gdpx22 native22
verify22:
	PYTHONPATH=tools $(PYTHON) -m v22 verify
test22:
	PYTHONPATH=tools $(PYTHON) -m unittest discover -s tests -p 'test_v22.py' -v
layers22:
	PYTHONPATH=tools $(PYTHON) -m v22 layers
gdpx22:
	PYTHONPATH=tools $(PYTHON) -m v22 reference
	PYTHONPATH=tools $(PYTHON) -m v22 gdpx data/v22/example.json
# Offline. Historical submissions and local controls only.
replay22: verify22 test22 handbook-check
	PYTHONPATH=tools $(PYTHON) -m v22 controls
# Requires the pinned v19 hardware tools and assets, never calls a model.
native22: replay19
