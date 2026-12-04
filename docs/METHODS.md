# Methods

Plain-language notes on each method, with the exact formula and the code that implements it. The `/methods` page will be generated from this file.

## Common grid

All India analysis uses **IMD's native 0.25° grid**: 135 × 129 cells, with centres from 66.5°E to 100.0°E and 6.5°N to 38.5°N. Using the gauge-based reference's own grid means it is never resampled. Other sources are moved onto it.

## Conservative regridding (`backend/rainfall/harmonise/regrid.py`)

When a fine grid such as CHIRPS (0.05°) is moved onto a coarser one such as IMD (0.25°), each new cell gets the **area-weighted average** of the fine cells that overlap it. This keeps the total amount of rain the same: nothing is invented or lost at cell edges.

On a sphere, a latitude-longitude cell has area R² · Δλ · (sin φ_north − sin φ_south). For regular grids, the overlap area between a source cell *s* and a target cell *t* therefore splits into two parts:

A_ts = (overlap in longitude) × (overlap in sin latitude)

target value = Σ A_ts · x_s / Σ A_ts, summed over source cells with valid data

This is first-order conservative remapping, the same scheme as ESMF/xESMF "conservative_normed", for the special case of rectilinear grids. We wrote it ourselves because ESMF can only be installed through conda.

- **Coverage:** the fraction of a target cell covered by valid source data. A target cell with coverage below 0.5 (for example, mostly ocean in CHIRPS) is left empty rather than estimated from a sliver of land.
- **Tests** (`backend/tests/test_regrid.py`) check:
  - a hand-computed 2×2→1 case on the sphere (2.3452994616)
  - that a constant field is preserved across the half-pixel-offset CHIRPS→IMD grids
  - that the area integral is conserved between incommensurate grids
  - the exact mean of a linear field
  - renormalisation where data are missing, and the coverage threshold

## Units and calendars

- Internally everything is in **mm/day**. CHIRPS monthly totals (mm/month) are divided by the number of days in the month; the original total is kept as `pr_total` (mm).
- An IMD monthly value counts only if **every day in the month is valid**. Otherwise it is left empty: no partial-month averages.
- IMD's rainfall day ends at 03 UTC. CHIRPS dates are UTC calendar labels. This matters only for daily comparisons and is recorded in the Zarr attributes.

## Region means (`backend/rainfall/pipeline.py`)

- **Region masks** come from Natural Earth 1:10m admin-1 polygons (India point-of-view admin-0 for the country). A 0.25° cell belongs to a region if its **centre is inside the polygon** and it is an IMD land cell. Regions with fewer than 4 such cells fall back to any overlap.
- **Area weights:** each cell is weighted by its spherical area (∝ Δλ · Δsin φ).
- **Footprint per source:** a source counts cells that are valid in ≥ 99% of its months. If that footprint covers less than **95% of the region's area**, the source is **dropped for that region** rather than averaged over a different area.
- **Strict means:** a monthly region mean is empty if any footprint cell is missing that month. GPCP (2.5°) is used only for regions of at least 400 IMD cells (about four GPCP cells).

## Climatology and anomalies (`analysis/climatology.py`)

- **Baseline:** 1991–2020, the WMO standard normal. A normal needs ≥ 25 valid years.
- **Season totals:** JJAS = June–September, summed only when all four months are valid.
- **Percent of normal** = 100 · total / normal. **Departure** = percent of normal − 100.
- **Rank in record:** the driest rank is 1 + the number of years drier; the wettest rank is 1 + the number of years wetter. **Percentile** = 100 · (share of years ≤ this one).
- **IMD categories** (`rainfall/categories.py`): the departure is rounded to a whole percent, then classified as LE ≥ +60, E +20…+59, N −19…+19, D −20…−59, LD −60…−99, NR −100. The thresholds are IMD's; the normal is ours (see DATA_SOURCES.md).

## Trends (`analysis/trend.py`)

- **Mann-Kendall test** with the tie-corrected variance and a normal approximation (two-sided). No pre-whitening, because seasonal totals show weak lag-1 autocorrelation; this is stated as a limitation.
- **Sen's slope:** the median of all pairwise slopes. The confidence interval follows Gilbert (1987); the intercept follows Conover, median(y) − slope · median(t).
- **Field significance:** for trend and composite maps, cells are tested together with the **Benjamini–Hochberg FDR at q = 0.10** (Wilks 2016). The map shows only cells that pass.
- **Tests:** hand-computed series, and agreement with `pymannkendall`.

## Extremes: ETCCDI indices (`analysis/etccdi.py`)

- **Wet day:** ≥ 1 mm. Indices computed: PRCPTOT, Rx1day, Rx5day, R95p, R99p, SDII, CDD, CWD, plus R10mm, R20mm and WETDAYS (counts).
- **Percentile thresholds** (R95p, R99p) are taken from wet days in 1991–2020. Spells are counted within the calendar year. A year is empty if any day is missing.
- **Rainy vs heavy-rain days:** WETDAYS (≥ 1 mm) and R20mm (≥ 20 mm), each with a Mann-Kendall/Sen trend.

## SPI (`analysis/spi.py`)

- A **gamma distribution**, fitted by Thom's (1958) maximum-likelihood approximation for each calendar month over 1991–2020, with a mixed distribution for zero totals. The result is transformed to a standard normal and clipped to ±3.09.
- **SPI-4** at September covers the JJAS season. Classes follow McKee et al. (1993).
- **Tests:** agreement with the `climate-indices` package.

## Return periods (`analysis/gev.py`)

- A **GEV** is fitted by maximum likelihood to annual maxima (Rx1day), starting from Hosking (1990) L-moment estimates. In SciPy the shape is c = −ξ.
- **Return level** for T years = the (1 − 1/T) quantile. **Return period** of an event = 1 / exceedance probability.
- **95% CIs** come from a nonparametric bootstrap: 500 resamples, seed 20261203.
- Return periods above 10,000 years are not reported. Anything beyond about twice the record length carries a caveat.
- **Test:** reproduces the Port Pirie example in Coles (2001).

## Monsoon onset and withdrawal (`analysis/onset.py`)

- Uses **anomalous accumulation** (Liebmann et al. 2012): the cumulative sum of (daily rain − the annual mean daily rain). Onset is the day after its minimum; withdrawal is the day of its following maximum. Both are calculated on the region-mean daily IMD series.

## Multi-source consensus: agreement_v1 (`analysis/consensus.py`)

- For each source: z = (total − normal) / sd over 1991–2020. Each source is then assigned a category: **dry** if z < −0.4307, **wet** if z > +0.4307 (tercile bounds of a normal distribution), otherwise **near normal**.
- **Score** = round(100 · category agreement · (1 − min(CV, 1))). Category agreement is the share of sources in the modal category; CV is the coefficient of variation of the sources' totals.
- **Labels:** ≥ 75 strong, 50–74 moderate, < 50 sources disagree. A score needs at least two sources.

## Seasonal forecast (`analysis/forecast.py`)

- **Question:** could this season have been predicted before it started? The target is the region's JJAS total from IMD.
- **Predictors** (all known by the end of May): ONI for Mar–May (ENSO state), ONI Mar–May minus Dec–Feb (ENSO *tendency*), the Mar–May mean DMI (IOD) and Mar–May rainfall as a % departure from the training mean.
- **Model:** ridge regression on standardised predictors. The penalty is picked from a fixed grid by closed-form leave-one-out error, using training years only. It is numpy only, so `reproduce.py` refits it from `slice.csv`.
- **Walk-forward backtest, 1981–2025:** each year is predicted by a model fitted only on the years before it (from 1951). The comparison is a climatology forecast: the mean of those same earlier years. Scores: MSE skill score = 1 − MSE_model / MSE_climatology, correlation, and tercile hit rate (33% = chance).
- **The current year:** fitted on 1951–2025 and applied to 2026's pre-June predictors. The 80% interval comes from the 10th–90th percentile of backtest errors. The provisional outcome is shown alongside it.
- **Result for All-India:** about 17% lower squared error than climatology, and the strongest predictor is ENSO tendency (a developing El Niño means less rain). Most single states show little or no skill. The story says so rather than hiding it.
- **Not** IMD's operational forecast.

## Teleconnections (`analysis/composites.py`)

- **ENSO:** a year counts as El Niño or La Niña if its JAS ONI falls in a NOAA CPC episode, meaning at least five consecutive overlapping seasons at ±0.5 °C.
- **IOD:** the JJAS mean of the DMI (PSL, HadISST-based) ≥ +0.4 °C is positive, ≤ −0.4 °C is negative. The DMI ends in May 2026, so 2026 is not classified.
- **Composite** = mean JJAS departure in phase years − mean in neutral years (1951–2025). Significance comes from a **two-sided permutation test**: 10,000 label shuffles for region claims, 2,000 for maps, seed 20261203.

## Station check (`pipeline.build_station_check`)

- GHCN-Daily PRCP values are in tenths of mm; values with a quality flag are dropped. Only JJAS seasons with all 122 days present are used, compared with the nearest IMD cell.
- **Caveat:** Indian gauges also feed the IMD grid, so this checks representativeness, not independence.

## Claims, the number validator and reproduce bundles (`rainfall/claims/`)

- **Claims:** every number shown is a value in a `Claim`. Each claim carries its dataset, version, DOI/URL, extent, method, parameters, p-value/CI, agreement and a reproduce pointer. Claim ids are UUID5 of a hash of the query (kind, region, parameters, sources, code version).
- **Templates** may not contain literal digits, so every number in a sentence is a formatted claim value.
- **Number validator:** every number in story text must equal a formatted value of a claim in that chapter. The story build fails otherwise.
- **Reproduce bundle:** `claim.json`, `slice.csv` (the exact input series), `mask.csv` (cells, area weights, footprints), `raw_pointer.json` (raw files, URLs and SHA-256) and a standalone `reproduce.py`. The script recomputes each value within the rounding of its displayed format. For IMD seasonal claims, `--from-raw` rebuilds the slice from the IMD binary files. CI runs every bundle.

## Location view (`claims/location.py`)

- **Inside India (IMD land cells):** the cell's JJAS total and rank (IMD, 2026 provisional), and consensus with CHIRPS v3 and MERRA-2 when those have the year. ETCCDI trends cover 1951–2025; GEV return levels use Rx1day from 1901–2025.
- **Elsewhere:** MERRA-2 daily from the NASA POWER point API (fetched on request, saved with a manifest) plus GPCP v2.3 monthly. The period is the **calendar year 2025**, because JJAS is not meaningful everywhere and POWER has no 2026 data.
- Both produce dynamic claims with reproduce bundles, saved under `data/dynamic/`.

## Data endpoints that are not claims

Chart series (`/api/series`, `/api/heatgrid`, sparklines) and grid layers (`/api/grid/...`) are direct reads of the harmonised stores. Each response carries a `provenance` block (sources, method, extent). Sentences and headline numbers always come from claims.

## Display smoothing (maps and globe only)

Gridded layers are drawn smoothed: a NaN-aware Gaussian blur (σ = 1.1 cells, i.e. about 0.27°) followed by 4× bilinear upsampling (`frontend/src/lib/smooth.ts`). Gaps never enter as zeros; the share of valid cells under the kernel sets a soft coastline. On the globe, near-normal values are drawn more transparent so the relief shows through, and stronger departures tint it more. This is presentation only. Every number the app states comes from a claim or from the raw cell (the Map view's hover reads the unsmoothed grid).
