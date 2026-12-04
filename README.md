# Rainfall Story

**Live demo:** https://shash1704.github.io/rainfall-story/ · start with the story at [`/story/india`](https://shash1704.github.io/rainfall-story/story/india/).

This is a static snapshot on GitHub Pages. Every page and API response was pre-saved from the real backend by `frontend/scripts/build-static.sh`. Two features need the live server: `/location` covers only the preset places, not any point on Earth, and reproduce zips are the pre-built ones. To use them, run the app locally (below).

**Climate and rainfall pattern analysis with visual storytelling.** The app focuses on India and the South Asian monsoon, and the architecture works for any region. Every number on screen comes from a named dataset that the backend downloaded or computed. Each number is a *claim* you can open, check against its source and method, and reproduce from a zip file.

| Page | What it shows |
|---|---|
| `/` | Globe dashboard: this season's rainfall, how it compares with the record, state categories, multi-source agreement, and departure, agreement, trend and 100-year return-level maps |
| `/story/india` | A scrolling data story. Every sentence is built from claims and checked by the number validator |
| `/explore` | Month-by-month scrubber, two sources side by side, and a region table |
| `/location` | "Your place in the record": any point on Earth, with the IMD cell inside India or MERRA-2 + GPCP outside it |
| `/sources` · `/methods` | Every dataset, with version, licence and fetched files; every method, plus the validation report |
| `/design-system` | Palette, type, data ramps (colour-vision checked) and components with live charts |

## Data

The app uses four precipitation sources, plus climate indices and boundaries. All of them were verified, with dates, in [`docs/DATA_SOURCES.md`](docs/DATA_SOURCES.md):

- **IMD** 0.25° gridded daily rainfall, 1901–2025. 2026 comes from IMD's real-time grids and always carries a **provisional** badge.
- **CHIRPS v3.0** monthly, 1981 onward.
- **MERRA-2**, through the NASA POWER API, 1981–2025.
- **GPCP v2.3** monthly, global.
- ONI (ENSO) and DMI (IOD) indices, GHCN-Daily stations, and Natural Earth boundaries (India point of view; GADM is not used because of its licence).

When a source can't be reached, the API returns **503 "Source unavailable"** and the UI says so. Nothing is ever substituted. Test fixtures live only in `backend/tests/fixtures/` and are labelled `SYNTHETIC` or `REFERENCE`.

**Validation:** `make validate` downloads IMD's own published reports and compares their All-India figures with ours. It covers the 1971–2020 normal and the 2023–2026 seasons and months. The results are in [`docs/VALIDATION.md`](docs/VALIDATION.md); rows outside tolerance are reported, not hidden.

## How a number gets to the screen

```
ingest (manifest + SHA-256) → harmonise (common 0.25° grid, mm/day, Zarr v3)
  → analysis (pure, tested functions) → Claim (value, dataset, version, DOI/URL,
    extent, method, parameters, p-value/CI, agreement, reproduce bundle)
  → story text built only from claims → number validator → API → UI
```

Open any source chip to see the claim ledger. **Reproduce (.zip)** downloads `claim.json`, the exact input slice, the region mask, raw-file pointers with SHA-256 and a standalone `reproduce.py`.

## Run it (native, as developed)

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 24 + pnpm, Redis.

```bash
cp .env.example .env
```

```bash
make setup && (cd frontend && pnpm install)
```

```bash
sh backend/bin/build_all.sh
```

This downloads and precomputes everything. It needs several GB of disk and takes hours on the first run. Re-runs skip files whose checksums already match.

```bash
make dev
```

This starts the API on :8000, the worker, Redis and the web app on http://localhost:3000.

Other targets:

| Target | What it runs |
|---|---|
| `make test` | ruff, mypy and pytest (backend); typecheck, lint and vitest (frontend) |
| `make precompute` | Rebuild derived products, claims, stories and bundles |
| `make validate` | Compare with IMD's published figures and write `docs/VALIDATION.md` |
| `make verify` | Re-check raw-file checksums against the manifests |

Lighthouse: build and start the frontend on :3100, then run `node frontend/scripts/lighthouse.mjs`. That writes [`docs/LIGHTHOUSE.md`](docs/LIGHTHOUSE.md).

## Run it with Docker

```bash
cp .env.example .env
```

```bash
docker compose run --rm pipeline
```

This does the same download and precompute as above. `./data` is bind-mounted.

```bash
docker compose up
```

Then open http://localhost:3000.

**Docker was not available on the development machine, so these Docker files have not been run.** As a stand-in, the backend's declared dependencies were installed into a fresh virtual environment, which is what the image does, and the full backend test suite passed there.

## Credentials

None are needed for the default sources. `.env.example` lists the optional ones: Copernicus CDS for ERA5 (not used in this build), NASA Earthdata for IMERG (cut), and an LLM key for optional rephrasing (off). Secrets are read only from `.env`, which is never committed.

## Repository

```
backend/   rainfall package: ingest, harmonise, analysis, claims, stories, api, validate
frontend/  Next.js App Router, react-three-fiber globe, visx charts, Framer Motion
docs/      PLAN, DATA_SOURCES, METHODS, VALIDATION, LIGHTHOUSE
data/      git-ignored except data/manifests/ (what was downloaded, when, with SHA-256)
```

See [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) for a five-minute walkthrough.
