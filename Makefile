PYTHON ?= .venv/python.exe

.PHONY: install test lint phase1 phase2 phase3 phase4 demo clean

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest tests -v
	$(PYTHON) -m pytest examples/shop_app/tests -v
	$(PYTHON) -m pytest examples/todo_api/tests -v

lint:
	$(PYTHON) -m ruff check src tests examples scripts

phase1:
	$(PYTHON) -m taskgen.cli --repo ./examples/shop_app --n 1 --seed 42 --phase 1 --sandbox-mode docker

phase2:
	$(PYTHON) -m taskgen.cli --repo ./examples/shop_app --n 5 --seed 42 --phase 2 --sandbox-mode docker

phase3:
	$(PYTHON) -m taskgen.cli --repo ./examples/shop_app --n 8 --seed 42 --phase 3 --sandbox-mode docker --output ./output/shop_app
	$(PYTHON) -m taskgen.cli --repo ./examples/todo_api --n 3 --seed 42 --phase 3 --sandbox-mode docker --output ./output/todo_api

phase4:
	$(PYTHON) -m taskgen.cli --repo ./examples/shop_app --n 8 --seed 42 --phase 4 --sandbox-mode docker --output ./output/shop_app
	$(PYTHON) -m taskgen.cli --repo ./examples/todo_api --n 3 --seed 42 --phase 4 --sandbox-mode docker --output ./output/todo_api

demo:
	$(PYTHON) scripts/demo.py

clean:
	rm -rf output .taskgen_cache .pytest_cache .ruff_cache
