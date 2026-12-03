# CLAUDE.md — Rainfall Story (hackathon project)

Problem statement: *Climate and rainfall pattern analysis with visual storytelling.* Default focus is India and the South Asian monsoon. The architecture is region-agnostic.
Plan: `docs/PLAN.md` · Sources: `docs/DATA_SOURCES.md` · Methods: `docs/METHODS.md` · Validation: `docs/VALIDATION.md`

## Non-negotiable rules
1. **No fabricated data.** Every number shown comes from a named dataset the backend fetched or computed. No hardcoded figures and no placeholder rainfall. If a source is unreachable, the API returns 503 and the UI says "Source unavailable"; never substitute values.
2. Test fixtures live only in `backend/tests/fixtures/`. Each is labelled `SYNTHETIC` (hand-made) or `REFERENCE` (a published example, with citation). They are never imported by `api/` or served.
3. **Every claim is traceable.** Stats, chart values and narrative sentences come from `Claim` objects carrying dataset, version, DOI/URL, extent, method, parameters, p-value/CI, agreement and a reproduce bundle.
4. Narrative text is built only from claims. The number validator must pass: every number in the text must match a claim value. Optional LLM rewording may only rephrase.
5. **Verify before assuming.** Before writing or changing an ingest module, re-check the access method and record it, with the date, in `docs/DATA_SOURCES.md`.
6. Work milestone by milestone (PLAN §8). Stop and report after each. Run tests before every commit.
7. Ask the user before irreversible decisions or anything needing credentials. Secrets come only from `.env`, which is never committed. Keep `.env.example` current.

## Known data facts (verified 2026-12-03; see DATA_SOURCES.md)
- CHIRPS is **v3.0** at `data.chc.ucsb.edu/products/CHIRPS/v3.0/` (the old `CHIRPS-2.0/` path returns 404). CHIRPS daily is disaggregated with ERA5/IMERG, so it is **not independent at daily scale** and is excluded from daily consensus.
- IMD archive: 1901–2025. 2026 is real-time/provisional only and must carry a "provisional" badge.
- DMI (PSL HadISST) ends in May 2026, so the 2026 IOD phase is unknown. Do not infer it.
- GADM is not used (licence). Use Natural Earth (India point-of-view admin-0).

## Conventions
- Backend: Python 3.12, FastAPI, xarray/dask, Zarr v3, DuckDB(+spatial), Redis, arq. Analysis functions are pure, typed and unit-tested with known answers.
- Units are mm/day internally. The baseline is 1991–2020 unless a claim states otherwise.
- The common India grid is IMD native 0.25° (centres 66.5–100°E, 6.5–38.5°N). Regridding uses our conservative rectilinear regridder.
- Frontend: Next.js App Router + TS + Tailwind, react-three-fiber globe, visx charts, Gantari font. Palette: `#424242` ink, `#D5DEE3` surface, `#93B1C2` accent, `#FFFFFF` card.
- `data/` is git-ignored except `data/manifests/`.

## Commands (created in M2+; not all exist yet)
- `make dev`: run API + frontend (+ redis)
- `make test`: pytest + mypy + ruff (backend), and typecheck + lint + tests (frontend)
- `make ingest`: download raw sources with manifests and checksums
- `make precompute`: harmonise, analyse, build claims, stories and reproduce bundles
- `make validate`: compare with published reference figures, writing `docs/VALIDATION.md`
