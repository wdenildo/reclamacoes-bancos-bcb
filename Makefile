.PHONY: all ingest model checks stats test lint clean

all: ingest model checks stats test lint

ingest:
	uv run python -m reclamacoes_bcb ingest

model:
	uv run python -m reclamacoes_bcb model

checks:
	uv run python -m reclamacoes_bcb checks

stats:
	uv run python -m reclamacoes_bcb stats

test:
	uv run pytest -q

lint:
	uv run ruff check .

clean:
	rm -rf data/raw/* data/silver/* data/gold/* .pytest_cache .ruff_cache
