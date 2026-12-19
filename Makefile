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
