.PHONY: install lint format typecheck test run-sim

install:
	python -m pip install -e .[dev]

lint:
	ruff check src tests

format:
	ruff check --select I src tests
	black src tests
	ruff check --fix --exit-zero src tests

typecheck:
	mypy src

test:
	pytest

run-sim:
	python -m drane --help
