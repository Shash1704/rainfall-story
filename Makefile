# Native development (Python 3.12 via Homebrew + uv). See CLAUDE.md.
PY      := backend/.venv/bin/python
RAIN    := cd backend && .venv/bin/python -m rainfall
IMD_Y0  ?= 1901
IMD_Y1  ?= 2025
CH_M0   ?= 1981-01
CH_M1   ?= 2026-12

.PHONY: setup test lint typecheck ingest ingest-imd ingest-chirps harmonise verify

setup:
	cd backend && uv venv -p python3.12 .venv && uv pip install -e ".[dev]"

lint:
	cd backend && .venv/bin/ruff check . && .venv/bin/ruff format --check .

typecheck:
	cd backend && .venv/bin/mypy rainfall

test: lint typecheck
	cd backend && .venv/bin/pytest -q

ingest: ingest-imd ingest-chirps

ingest-imd:
	$(RAIN) ingest imd --start $(IMD_Y0) --end $(IMD_Y1)

ingest-chirps:
	$(RAIN) ingest chirps --start $(CH_M0) --end $(CH_M1)

harmonise:
	$(RAIN) harmonise imd --start $(IMD_Y0) --end $(IMD_Y1)
	$(RAIN) harmonise chirps --start $(CH_M0) --end $$(ls ../data/raw/chirps_v3/monthly/india | sort | tail -1 | sed -E 's/chirps-v3\.0\.([0-9]{4})\.([0-9]{2}).*/\1-\2/')

verify:
	$(RAIN) verify imd
	$(RAIN) verify chirps_v3
