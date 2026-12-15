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
