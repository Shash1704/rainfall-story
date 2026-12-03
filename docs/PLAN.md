# PLAN — Climate & Rainfall Pattern Analysis with Visual Storytelling

Status: **M1–M10 complete (2026-12-03).** See the README for running the app, and `docs/VALIDATION.md` and `docs/LIGHTHOUSE.md` for results. This plan is kept as it was approved; the cut list (§8) dropped ERA5 (MERRA-2 via NASA POWER is the reanalysis source) and IMERG.
Companion: [`DATA_SOURCES.md`](DATA_SOURCES.md) records every endpoint, verified on 2026-12-03.

---

## 0. What the source checks changed

The brief's design holds up. The live checks turned up seven facts that change details of the plan:

1. **CHIRPS is now v3.0** (released 2025-01-01). The `CHIRPS-2.0` path in the brief returns 404. v3 is wetter than v2 by design because of gauge-undercatch correction.
2. **CHIRPS v3 daily values are split into days using ERA5 or IMERG.** At the daily scale, CHIRPS is therefore not independent of ERA5. Consensus on daily extremes must not count it as a separate source (§3.2).
3. **IMD's gridded archive runs from 1901 to 2025.** 2026 exists only as the provisional daily real-time feed, so the current season (JJAS 2026) shows IMD as *provisional*.
4. **The newest pandas-stack releases need Python ≥ 3.12**, and the machine has 3.11. We target **3.12**.
5. **`xesmf` needs ESMF, which is conda-only.** For our grids, which are all regular lat-lon, we write an exact separable conservative regridder (§3.3) and cross-check it against xesmf in an optional test.
6. **The DMI (IOD) series ends in May 2026**, so the 2026 IOD phase is unknown until we find a current documented series. We will not guess it.
7. **ONI for ASO 2026 is +2.51 °C** (CPC file). The 2026 monsoon happened during a strong El Niño, which makes it the natural lead story. Its narrative must still come only from computed claims.

## 1. Blockers: decisions and actions only you can take

| # | Item | Why | Options |
|---|---|---|---|
| B1 | **Docker is not installed** | The brief requires `docker compose up` | (a) Install Docker Desktop or OrbStack. **Recommended**, because it meets the definition of done. (b) Native dev via Homebrew (`python@3.12`, `redis`), with DuckDB embedded so no DB server is needed. Compose is still written, but tested only once Docker exists. |
| B2 | **Copernicus CDS API key** | ERA5 is our reanalysis source. The keyless fallbacks are point-only. | Create a free CDS account, accept the ERA5 licence on each dataset page, and put `CDSAPI_KEY` in `.env`. |
| B3 | NASA Earthdata login (optional) | IMERG is the 4th gridded source | Skip at first (it's first on the cut list) or add credentials later |
| B4 | **Reference screenshots are missing** | `/design/reference/` doesn't exist yet. The UI milestone (M5) needs them. | Put the two images in `design/reference/` before M5 |
| B5 | IMD data-use terms | Public demo display | I'll search for them; you decide whether the hackathon demo counts as acceptable use |

None of these block M2. IMD and CHIRPS are keyless, and M2 uses exactly those two.

## 2. Architecture

```
                ┌──────────────────────────── precompute (make precompute) ─────────────────────────────┐
 IMD (POST bin) │ ingest/  ──► data/raw/  (+ manifest: url, accessed, bytes, sha256)                     │
 CHIRPS v3 COG  │    │                                                                                   │
 ERA5 (cdsapi)  │ harmonise/ ─► regrid to common grid, mm/day, calendar align ─► data/zarr/<src>.zarr     │
 GHCN, ONI, DMI │    │                                                                                   │
 (IMERG opt.)   │ analysis/  (pure functions, tested) ─► data/zarr/derived/*.zarr                        │
                │    │                                                                                   │
                │ claims/    ─► Claim rows (DuckDB) + reproduce bundles (data/reproduce/<id>.zip)         │
                │ stories/   ─► Story rows (ordered claim ids + chart specs)                             │
                └────────────────────────────────────────────────────────────────────────────────────────┘
                                    │ read-only
 Next.js (App Router) ◄── JSON / binary ── FastAPI (api/) ── Redis cache ── arq worker (on-demand jobs:
   R3F globe, cards,                         /api/...                        location queries for new
   story, explore                                                            points, reproduce builds)
```

### 2.1 Stack decisions (with justification)

| Decision | Choice | Why |
|---|---|---|
| Backend language | Python **3.12**, FastAPI, xarray + dask, **Zarr v3** | Current stack versions need 3.12 (DATA_SOURCES §packages) |
| Relational store | **DuckDB + spatial extension**, rather than Postgres/PostGIS | The heavy data lives in Zarr. The DB only holds claims, stories, sources, manifests, station metadata and region polygons (≈ MBs). The API is read-mostly with one writer (precompute). DuckDB needs no server, so it can be shipped as a single file and a clean clone can run without Docker if needed. If we later need concurrent writers, the SQL is portable to Postgres. |
| Cache / queue | **Redis + arq** | arq is async-native and fits FastAPI. Cache keys are `sha256(route + sorted params + data_version)`. |
| Regridding | **Own exact conservative regridder for rectilinear grids** (separable overlap weights in lon × sin(lat), NaN-aware renormalisation), plus an optional xesmf cross-check test | Avoids the conda/ESMF dependency. For regular lat-lon grids this is mathematically the same as first-order conservative remapping, and it's about 80 lines that can be tested exactly. |
| Globe | **react-three-fiber / three.js** | The references need a custom look: a displaced relief globe, a translucent cloud shell, an atmosphere rim, glowing pulse markers and tag pins. That's straightforward with shaders and hard to do in MapLibre's globe projection. Data layers are a `DataTexture` (equirectangular) on a slightly larger sphere shell, so there's one draw call per layer and 60 fps is realistic. The `/explore` detail map reuses the same textures on a 2D canvas plane, so no second map library is needed. |
| Charts | **visx** | Low-level enough to match the reference card styling exactly. Every chart gets a sibling `<table>` for accessibility. |
| Scrollytelling | IntersectionObserver hook, no Scrollama dependency | Fewer dependencies and works with `prefers-reduced-motion`. |
| Frontend | Next.js (App Router) + TypeScript + Tailwind + Framer Motion, **pnpm** | pnpm 12 and Node 26 are already installed. |
| Optional LLM rewording | Off by default. If enabled, `claude-sonnet-5-5` with `ANTHROPIC_API_KEY`, rewording only, behind the number validator | Keeps narrative fully reproducible without an API key |

### 2.2 Region-agnostic design

- A `Region` is `{id, name, kind: country|state|subdivision|bbox|point, geometry, grid: GridSpec}`. Every analysis function takes `(DataArray, Region, period)` and never assumes India.
- **India deep analysis:** the common grid is **IMD's native 0.25° grid** (cell centres 66.5–100.0°E, 6.5–38.5°N). Using it means the gauge reference itself is never resampled.
- **Global globe layer:** ERA5 and CHIRPS monthly anomalies on a 1° global grid. That's enough for the hero texture and works anywhere.
- **Location view anywhere on Earth:** precomputed grids if the point is inside one. Otherwise an on-demand arq job pulls the ERA5 point series (Open-Meteo) and MERRA-2 (NASA POWER), computes the same statistics and caches them. Results are labelled with which sources were available.

## 3. Science design

### 3.1 Periods

- **Baseline:** 1991–2020 (WMO standard normal) for climatology, anomalies and SPI calibration, for every source that covers it (IMD, CHIRPS, ERA5). IMERG starts in 1998, so its anomalies use 2001–2020, and they are badged as a different baseline.
- **Trends:** each source over its own full record (IMD since 1901, ERA5 since 1940), *plus* a **common-period** trend over 1981–2025 used for cross-source agreement. Only common-period numbers are compared across sources.
- **Current season:** JJAS 2026, with IMD provisional.

### 3.2 Multi-source consensus and the Agreement Score

Sources that take part depend on the time scale:

| Time scale | Independent voices |
|---|---|
| Monthly / seasonal totals | IMD (gauge) · CHIRPS v3 (satellite + gauge) · ERA5 (reanalysis) · [IMERG] · [MERRA-2 at points] |
| Daily (Rx1day, CDD, onset…) | IMD · ERA5 · [IMERG]. CHIRPS-daily is shown, but tagged *derived from ERA5 timing* and left out of the score. |

**Agreement Score (0–100)** per cell or region, per period. Its components are always shown next to it:

1. Each source's anomaly is standardised against its own 1991–2020 climatology. This removes level biases between products.
2. Each source is placed in one of three categories: **dry** (z < −0.43), **near normal**, or **wet** (z > +0.43). ±0.43σ are the tercile boundaries of a normal distribution.
3. `category_agreement = n_modal / n_sources`, which ranges from 1/3 to 1.
4. `magnitude_agreement = 1 − min(CV, 1)`, where CV is the coefficient of variation of the sources' *absolute* period totals. It measures disagreement in "how much rain fell".
5. **Score = round(100 × category_agreement × magnitude_agreement)**.
   Labels: ≥ 75 *strong*, 50–74 *moderate*, < 50 *sources disagree*. When a source is missing, the badge shows "2 of 3 sources".

The formula is versioned (`agreement_v1`) and explained on `/methods`. Every claim records the components, not just the score.

### 3.3 Harmonisation

- Units are converted to mm/day. Each source's own conventions (ERA5 accumulation, CHIRPS mm per month, IMD mm/day) are normalised in a per-source adapter, and each adapter has a unit test using a hand-computed value.
- Calendar: proleptic Gregorian, UTC days. IMD's 03 UTC–03 UTC observation day and CHIRPS's UTC labelling are documented as known misalignments in daily comparisons.
- The regridder is first-order conservative. Tests check that a constant field is preserved, that the area integral is conserved on full-coverage cells, that NaN (ocean) cells are renormalised correctly, and that an analytic test field gives the expected result.

### 3.4 Methods (all pure functions with known-answer tests)

| Method | Implementation | Known-answer test |
|---|---|---|
| Climatology and anomalies | xarray groupby month/season | Hand-computed 3-year example |
| Trend | Our own Mann-Kendall (tie-corrected variance) + Sen's slope with its CI. Cross-checked against `pymannkendall`. | Textbook series with a hand-computed S, Var(S), Z and p; identical to pymannkendall output |
| Field significance | Benjamini–Hochberg FDR with α_FDR = 0.10, giving roughly 0.05 global (Wilks 2016, *BAMS*) | Fixed p-vector with a known rejection set |
| ETCCDI indices | Rx1day, Rx5day, R95p, R99p (percentiles from wet days ≥ 1 mm, 1991–2020), CDD, CWD, SDII, PRCPTOT, following ETCCDI definitions | Small hand-built daily series, labelled SYNTHETIC, with each index computed by hand |
| SPI-1/3/6 | Gamma fit with zero-probability mixing, calibrated on 1991–2020 | Equal to `climate-indices` 3.3.0 within 1e-3 on a fixture |
| Monsoon onset / withdrawal | **Liebmann et al. anomalous-accumulation method** applied to daily gridded data: cumulative (daily − annual-mean) rainfall, with onset at the minimum and withdrawal at the maximum. Labelled *"gridded-data onset; not IMD's official Kerala onset"*, which uses station, OLR and wind criteria. | Synthetic step series with known turning points |
| Return periods | GEV fitted by MLE (`scipy.stats.genextreme`, shape sign convention handled) on annual maxima. L-moments cross-check. Return-level CIs from 1,000 bootstrap resamples. | Coles (2001) Port Pirie example: published MLE μ, σ, ξ (fixture labelled REFERENCE, with source) |
| ENSO / IOD composites | Years classified by ONI (CPC episode rule) and DMI (±0.4 °C, citation to confirm). Composite anomaly = mean(phase years) − mean(neutral years). Significance by a two-sample permutation test (10,000 draws), FDR across cells. | Fixed toy arrays with a known p-value |
| Ground-truth check | Nearest-cell versus station JJAS totals; bias, RMSE and correlation over overlapping valid years (≥ 80 % daily completeness) | Hand-computed |

## 4. Claim Ledger

- `Claim` is a Pydantic model (schema as in the brief), stored in DuckDB `claims`. The `values` field holds **only** computed outputs and their extents.
- `id = uuid5(namespace, query_hash)`, where `query_hash = sha256(method name + params + source versions + extent + code version)`. Recomputing the same thing gives the same id, so links stay stable.
- **Reproduce bundle** (`GET /api/claims/{id}/reproduce` → zip):
  - `slice.csv`: the exact input series (region-mean or cell series per source) after harmonisation
  - `raw_pointer.json`: raw file URLs, SHA-256 checksums and byte ranges, so the slice can be re-derived from the raw source
  - `reproduce.py`: standalone, using only numpy, scipy and pandas. It recomputes the value from `slice.csv` and asserts it equals `claim.json` within tolerance.
  - `claim.json`, `README.txt` (citations and licences)
  - CI check: for every claim generated by `make precompute`, unzip the bundle, run `reproduce.py` and assert a match.
- **Story Engine:** `notability = |effect size| × (1 − p) × agreement/100`, normalised by claim type. Chapters are picked from the top-ranked claims, with at most one claim type per chapter so the story isn't six trend charts in a row.
- **Template rendering + number validator:** sentences are filled from `statement_template` and `values`. The validator pulls every numeric token out of the final text (including years, %, ±, "1.2k" and Unicode minus) and requires each one to equal a value or extent in one of the chapter's claims, after applying the declared formatting (rounding, units). Any unmatched number makes the build fail. The optional LLM rewording runs through the same validator, and any rewrite that fails it is discarded in favour of the template text.
- **"No fabricated data" enforcement:** the API reads only from `data/zarr`, `data/derived` and DuckDB. `tests/fixtures/**` is excluded from the package, and a test asserts that no file under `api/` imports anything from `tests`. When a source is unavailable, the endpoint returns `503 {source, reason, last_success}`, and the UI shows "Source unavailable".

## 5. API surface

As in the brief, plus:
- `GET /api/regions`: the region catalogue
- `GET /api/stories/{id}` (chapters, each with claim ids and chart spec)
- `GET /api/heatgrid?region=&source=`: years × months anomaly matrix
- Grid layers are served as `application/octet-stream`: a 16-byte header (`nlat`, `nlon`, `lat0`, `lon0`, `dlat`, `dlon`, `scale`, `offset`) followed by an int16 body. That's about 7 KB for India at 0.25° and about 130 KB for a 1° global field. They're cacheable and immutable per `data_version`.
- Every response includes `data_version` and `sources[]`. The OpenAPI docs live at `/api/docs`.
- Performance target: p95 < 300 ms on cached routes. A locust or `hey` smoke benchmark result is recorded in `docs/VALIDATION.md`.

## 6. Frontend plan

- **Design system first** (`/design-system`): GlassCard, MetricCard (light numerals with a bar sparkline, period chip and delta chip), TrendCard (line with tooltip bubble), CategoryBar (segmented), PillTabs, SourceChip + ClaimDrawer, AgreementRing, PercentOfNormalRing, HeatGrid, RangeRow, ActionButton, TimeScrubber.
- Tokens: `ink #424242`, `surface #D5DEE3`, `accent #93B1C2`, `card #FFFFFF`, and a cool-grey page gradient. Glass cards are `rgba(255,255,255,.55)` + `backdrop-blur(18px)` + `1px rgba(255,255,255,.4)` border + soft shadow, with an `@supports not (backdrop-filter)` fallback at 0.85 opacity for AA contrast.
- **Colour ramps:** sequential rainfall uses a perceptually uniform blue ramp that passes through `#93B1C2`. The diverging anomaly ramp goes warm sand → neutral → `#93B1C2` → deep blue. Both are checked with a CVD simulation (deuteranopia, protanopia, tritanopia) and ΔE steps in the design-system page.
- **Globe:** Blue Marble topo texture + ETOPO displacement (exaggerated relief) + a translucent cloud sphere + Fresnel atmosphere. It auto-rotates until the first interaction. Markers are additive-blended glow discs, and pulse-ring radius encodes |anomaly z|. Hover shows a tag pin. Camera fly-tos use quaternion slerp. Reduced motion turns off rotation and fly-tos and swaps them for cross-fades.
- **URL state:** `?region=&period=&tab=&source=`, synced with `useSearchParams`.
- **Mobile:** cards collapse into a draggable bottom sheet over the globe.
- **Targets:** Lighthouse performance ≥ 85 and accessibility ≥ 90. The globe is lazy-loaded with `next/dynamic` and the textures are compressed to KTX2/basis.

## 7. Repo layout

As specified in brief §6, plus `data/manifests/` (committed) and `backend/tests/fixtures/` (SYNTHETIC- or REFERENCE-labelled only).

## 8. Milestones and acceptance criteria

| M | Scope | Done when |
|---|---|---|
| **1** | PLAN.md, DATA_SOURCES.md, CLAUDE.md, repo skeleton docs | **← you are here; awaiting approval** |
| 2 | Data spine: IMD + CHIRPS v3 ingest (manifest + sha256), adapters, conservative regridder, Zarr on IMD grid, `make ingest`, tests | `pytest` green. Zarr for 1981–2025 for both sources. Regridder known-answer tests pass. |
| 3 | Analysis core: climatology, anomalies, MK + Sen + FDR, ETCCDI, SPI, GEV + bootstrap, onset | Every function has a known-answer test. `mypy` and `ruff` clean. |
| 4 | Claims + API: Claim model, DuckDB, claims/stories tables, all endpoints, reproduce zips, Redis cache | The reproduce-bundle CI check passes for every claim. OpenAPI docs render. |
| 5 | Design system at `/design-system` | Side-by-side check against the reference screenshots (needs B4) |
| 6 | Globe dashboard wired to live API | Every number on `/` has a working SourceChip |
| 7 | ERA5 (third source) + consensus + source switcher | Agreement Score on the globe and cards (needs B2) |
| 8 | Story Engine + `/story/india-monsoon` | Number validator passes. Story built only from claims. |
| 9 | `/location`, teleconnections, `/sources`, `/methods`, station check | Return periods with CIs. Composites with p-values. |
| 10 | Polish: Lighthouse, a11y, `make validate` → VALIDATION.md (IMD all-India JJAS LPA versus our recomputation from the IMD grid, against IMD's published figure), DEMO_SCRIPT.md, README, compose from clean clone | All definition-of-done boxes ticked |

Every milestone ends with tests, a commit, and a stop-and-report. The cut order if time runs short is as in the brief: IMERG → station check → teleconnections → mobile polish. Provenance and the Claim Ledger are never cut.

## 9. Data and compute budget

| Item | Size (approx.) |
|---|---|
| IMD 1901–2025 raw | 3.1 GB |
| CHIRPS v3 monthly, India window via COG range reads, 1981–2026 | < 1 GB transferred |
| ERA5 monthly (India + 1° global) and ERA5 daily India 1940–2026 | ~2–3 GB |
| Zarr (harmonised + derived) | ~2 GB |
| Precompute time (10-core M-series, 16 GB RAM) | Estimated 20–40 min, dominated by bootstrap GEV and permutation tests (vectorised and chunked with dask) |

`data/` is git-ignored. Precomputed artefacts are regenerable with `make precompute` and can optionally be published as a release tarball with checksums.

## 10. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| CDS queue delays (hours) for ERA5 requests | Medium | Request on day 1 of M7 as an arq background job. Monthly means are small. Open-Meteo covers points. |
| IMD server slow or unavailable | Medium | Resumable downloads, keep raw files with checksums, retry with backoff. The `/api/health` endpoint shows source status. |
| CHIRPS v3 versus v2 level difference confuses comparisons | Low | Everything is labelled v3. Anomalies are against v3's own climatology. |
| 2026 IMD data provisional; DMI missing for 2026 | Certain | Provisional badge; "not yet available" state; never filled with guesses |
| Glass cards fail AA contrast | Medium | Opacity fallback. Contrast checked in design-system page tests (axe). |
| Globe below 60 fps on mid-range laptops | Medium | Texture LOD, a single data shell, instanced markers, devicePixelRatio cap at 2 |
| No Docker | Certain today | B1 |
| Licence surprises (IMD terms, CHIRPS v3 wording) | Low–Med | Recorded in DATA_SOURCES. GADM is already excluded. |
