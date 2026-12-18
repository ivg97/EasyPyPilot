.PHONY: check fmt test locales

check: locales
	uv run ruff check .
	uv run mypy src
	uv run pytest

fmt:
	uv run ruff format .
	uv run ruff check --fix .

test:
	uv run pytest

locales:
	uv run pybabel compile -d locales -D easypypilot
