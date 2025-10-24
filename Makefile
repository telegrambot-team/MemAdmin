.PHONY: install format lint type-check test pre-commit run

install:
	uv sync --dev

format:
	uv run isort app tests
	uv run black app tests

lint:
	uv run ruff check app tests
	uv run mypy app

type-check:
	uv run mypy app

test:
	uv run pytest

pre-commit:
	uv run pre-commit run --all-files

run:
	uv run python main.py
