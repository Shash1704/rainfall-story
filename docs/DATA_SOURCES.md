# Data Sources — verification log

**Checked:** 2026-12-03, by scripted HTTP probes from the dev machine (curl, plus a small Python read of one IMD file).
**Legend:** ✅ verified by a live request on the date above · 🟡 reachable, but some detail is taken from documentation or memory and still needs confirming (listed under *To confirm*) · ⛔ blocked or unavailable.

Nothing in this file is served to users. Ingestion modules write their own per-file manifest (URL, access time, byte size, SHA-256) to `data/manifests/`. This file is the human-readable record of *how* each source is accessed and what has been confirmed.

---

## Summary

| # | Source | Role | Access | Key needed | Status |
|---|---|---|---|---|---|
| 1 | IMD gridded rainfall 0.25° daily | Gauge-based (India) | HTTP POST, binary | No | ✅ archive 1901–2025; 2026 only as provisional real-time |
| 2 | CHIRPS **v3.0** | Satellite + gauge blend | HTTPS (COG / NetCDF) | No | ✅ 1981 → Oct 2026 (monthly) |
| 3 | ERA5 / ERA5-Land (Copernicus CDS) | Reanalysis | `cdsapi` | **Yes (CDS)** | 🟡 catalogue ✅; download needs your key |
| 4 | Open-Meteo Historical (ERA5-based) | Point fallback for ERA5 | REST | No | ✅ |
| 5 | NASA POWER (MERRA-2) | Point API; a second, independent reanalysis | REST | No | ✅ |
| 6 | NASA GPM IMERG V07 Final, daily | Satellite (optional) | Earthdata HTTPS | **Yes (Earthdata)** | 🟡 listing ✅ 1998–2025; download needs login |
| 7 | NOAA GHCN-Daily | Stations (ground-truth check) | HTTPS | No | ✅ |
| 8 | NOAA CPC ONI | ENSO index | HTTPS text | No | ✅ through ASO 2026 |
| 9 | NOAA PSL DMI (HadISST1.1) | IOD index | HTTPS text | No | ✅, but **ends May 2026** |
| 10 | Natural Earth 1:10m | Boundaries | HTTPS zip | No | ✅ public domain |
| 11 | NASA Blue Marble NG (topo) | Globe texture | HTTPS | No | ✅ (new asset host) |
| 12 | NOAA ETOPO 2022 | Relief / bathymetry | HTTPS | No | 🟡 product page ✅; file to choose in M6 |
| — | GADM | Boundaries | — | — | ⛔ **not used**: no redistribution without permission |
| — | BoM ENSO/IOD pages | IOD (alt.) | — | — | ⛔ HTTP 403 to scripted access |

---

## 1. IMD gridded rainfall, 0.25° daily ✅

- **Dataset:** IMD New High Spatial Resolution (0.25° × 0.25°) Long Period Daily Gridded Rainfall over India.
- **Reference:** Pai, D.S. et al. (2014), *MAUSAM* 65(1), 1–18 (linked from the IMD page as `ref_paper_MAUSAM.pdf`).
- **Landing page:** https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html. Its text says "1901 to 2024", but the download endpoint also serves 2025 (see below).
- **Archive endpoint (verified):** `POST https://imdpune.gov.in/cmpg/Griddata/rainfall.php` with form field `rain=<YYYY>`. This is the same endpoint `imdlib` 0.4.0 uses (`imdlib/util.py::ARCHIVE_URLS`).
  - 2024 → HTTP 200, 25,495,560 B = 366 × 129 × 135 × 4 ✅ (leap year)
  - 2025 → HTTP 200, 25,425,900 B = 365 × 129 × 135 × 4 ✅
  - 2026 → HTTP 200, **0 B**: not yet published in the archive
- **Real-time (provisional) endpoint (verified):** `POST https://imdpune.gov.in/cmpg/Realtimedata/Rainfall/rain.php` with `rain=<DDMMYYYY>`. For 15072026 it returned 69,660 B = 129 × 135 × 4 ✅. The format `15/07/2026` returns 0 B.
- **Format:** little-endian float32, day-major, each day `[129 lat][135 lon]`. The first cell centre is 66.5°E, 6.5°N, with 0.25° spacing (to 100.0°E, 38.5°N). The missing value is `-999` (from `imdlib`'s `RAIN_MISSING`). Units are mm/day.
- **Probe checksum:** SHA-256 of 2024 file = `09d3c89a084f13f3ec534170ce9d98fafc6ff8c29b87d1c83cc2fcd82b495601`. This came from a probe download. The ingest manifest will record its own.
- **Smoke test (probe only; not a validation):** the 2024 file has a maximum daily value of 660.5 mm. A crude cos(lat)-weighted mean JJAS total over all non-missing cells is **951.3 mm**. This uses neither IMD's official land mask nor its averaging method, so it is *not* comparable to IMD's published all-India figure yet. That comparison is the job of `make validate` (M10).
- **Volume:** about 25 MB per year, so about 3.1 GB raw for 1901–2025.
- **To confirm:** IMD data-use terms for display in a public demo. The page shows no licence, so we will look for IMD's data supply policy and record it here.
- **UI rule:** IMD values for 2026 come from the real-time feed and must always carry a **"provisional"** badge.

## 2. CHIRPS v3.0 ✅

- **Important change from the brief:** the path `https://data.chc.ucsb.edu/products/CHIRPS-2.0/` now returns **404**. Products have moved to `https://data.chc.ucsb.edu/products/CHIRPS/{v2.0,v3.0}/`. **v3.0 was released on 2025-01-01** (from `README-CHIRPSv3.0.txt`). v2.0 is still hosted at `/products/CHIRPS/v2.0/`.
- **v3.0 summary (from README, verified):** 0.05°, 60°N–60°S, 1981 to near-real time. It uses gauge-undercatch-corrected stations, so it is wetter overall than v2.0. Gaps are filled with ERA5 at 0.25° (v2 used CFS). A preliminary product is released 2 days after each pentad; the final product is updated monthly, around the third week of the following month.
- **Files (verified listings):**
  - Monthly global COGs, one per month, latest `chirps-v3.0.2026.10.cog`: `…/CHIRPS/v3.0/monthly/global/cogs/`
  - Monthly global NetCDF, single file, 8,960,342,547 B, last modified 2026-10-15: `…/monthly/global/netcdf/chirps-v3.0.monthly.nc`
  - Daily final: `…/v3.0/daily/final/{rnl,sat}/` (byYear / byMonth NetCDF)
- **⚠️ Independence caveat (from `daily/readme.txt`, verified):** CHIRPS is fundamentally a pentadal and monthly product. Daily v3 values take the pentad total and spread it across days using **ERA5** (`rnl`, 1981–) or **IMERG Late V07** (`sat`, 1998–). This means that at the daily scale, CHIRPS-rnl is **not independent of ERA5** and CHIRPS-sat is not independent of IMERG. CHC also warns that splitting evenly can create artificial wet spells.
  → **Decision:** CHIRPS joins the consensus at **monthly / seasonal** scale only. Daily-scale indices (Rx1day, CDD, CWD, onset) use it only as a labelled, non-independent comparison.
- **Access plan:** windowed HTTP-range reads of the monthly COGs over the India box (rasterio `/vsicurl/`), so we avoid the 9 GB NetCDF.
- **COG details (verified 2026-12-03, M2):** each monthly COG is about 30 MB (for example `1981.01`: 30,142,896 B; `2026.10`: 30,995,751 B), with `Accept-Ranges: bytes` and an ETag. GDAL reports a float32 GeoTIFF, EPSG:4326, 7200 × 2400 px, 512² LZW tiles, overviews ×2/4/8/16, and `AREA_OR_POINT=Area`. The origin is (−180, 60) and the pixel size is stored as 0.05000000074505806 (float32 rounding; we use 0.05 nominal). **No nodata value is declared, yet ocean pixels are `-9999`**, so we mask them explicitly. Units are not written in the file; the README and the CHIRPS convention give mm per month (a July 2024 maximum of 4,383.8 over the India window is consistent with that).
- **Directory listing:** 551 monthly COGs, 1981-01 → 2026-10 (that is, the final product through October 2026).
- **India window:** pixel columns 4927–5602 and rows 427–1072 (676 × 646 px, 66.35–100.15°E, 6.35–38.65°N). This is the smallest whole-pixel window covering every IMD 0.25° cell, and each read touches 6 of the 70 tiles.
- **Provenance for windowed reads:** we don't download the whole remote file, so we can't hash it. The manifest therefore records the remote object's identity (ETag, Last-Modified, Content-Length from a HEAD request), the exact pixel window, and the SHA-256 of the stored subset GeoTIFF, whose values are unchanged float32. On re-ingest, a month is fetched again if its ETag or Last-Modified changed.
- **Rate limiting:** CHC returned **HTTP 429** to 4 parallel workers. Ingest now uses 2 workers and honours `Retry-After`.
- **Reference:** Funk et al. (2015), *Sci. Data* 2:150066, doi:10.1038/sdata.2015.66 (v2 paper).
- **To confirm:** the v3.0-specific citation/DOI and the licence wording from CHC.

## 3. ERA5 / ERA5-Land via Copernicus CDS 🟡

- **Catalogue (verified, no key needed):** `https://cds.climate.copernicus.eu/api/catalogue/v1/collections/<id>`

| Collection id | Temporal extent (catalogue, 2026-12-03) | DOI | Licence |
|---|---|---|---|
| `reanalysis-era5-single-levels` | 1940-01-01 → 2026-11-27 | 10.24381/cds.adbb2d47 | CC-BY |
| `reanalysis-era5-single-levels-monthly-means` | 1940-01-01 → 2026-10-01 | 10.24381/cds.f17050d7 | CC-BY |
| `derived-era5-single-levels-daily-statistics` | 1940-01-01 → 2026-11-27 | 10.24381/cds.4991cf48 | CC-BY |
| `reanalysis-era5-land` | 1950-01-01 → 2026-11-27 | 10.24381/cds.e2161bac | CC-BY |

- **Client:** `cdsapi` 0.7.7 (PyPI, 2025-09-30), which targets the new CDS (`url: https://cds.climate.copernicus.eu/api`, single `key`).
- **Needs from you:** a free CDS account, the API key in `.env` (`CDSAPI_URL`, `CDSAPI_KEY`), and acceptance of the ERA5 licence once on each dataset page in the CDS web UI. Only you can do these.
- **Keyless bulk alternative considered and rejected:** the Google ARCO-ERA5 Zarr (`gs://gcp-public-data-arco-era5/ar/…`, listing verified) is public. However, its chunks hold one global field per time step, so a regional 85-year series would mean reading hundreds of thousands of global chunks.
- **To confirm in M2/M7:** the exact unit and aggregation convention of `total_precipitation` in the monthly-means and daily-statistics products (accumulation per day versus mean hourly rate), using CDS documentation. A unit-conversion test goes with it.

## 4. Open-Meteo Historical Weather API ✅

- **Endpoint (verified):** `https://archive-api.open-meteo.com/v1/archive?latitude=&longitude=&start_date=&end_date=&daily=precipitation_sum&timezone=UTC`
- **Sample:** lat 10.0, lon 76.3, 2024-06-01..03 gave grid point 10.0176, 76.2872 and `precipitation_sum` = 13.8, 33.8, 26.9 mm.
- **Terms (verified on open-meteo.com/en/terms):** free API for **non-commercial** use only, with limits of fewer than 10,000 calls/day, 5,000/hour and 600/minute.
- **Use:** point fallback for ERA5 in the location view only, when CDS-derived grids don't cover the point. All responses are cached.
- **To confirm:** data licence and attribution wording (the licence page could not be parsed by script).

## 5. NASA POWER ✅

- **Endpoint (verified):** `https://power.larc.nasa.gov/api/temporal/daily/point?parameters=PRECTOTCORR&community=AG&longitude=&latitude=&start=YYYYMMDD&end=YYYYMMDD&format=JSON`
- **Response header:** API `v2.10.5`; `sources: ["MERRA2"]`; units `mm/day`; fill `-999.0`; `time_standard: LST`.
- **Why it matters:** POWER precipitation comes from **MERRA-2**, a reanalysis independent of ERA5. It is a useful fourth voice in point-level consensus.
- **To confirm:** native resolution (MERRA-2 is documented as 0.5° × 0.625°) and any regional or grid endpoint limits.

## 6. NASA GPM IMERG V07 Final Run, daily (optional) 🟡

- **Listing (verified):** `https://gpm1.gesdisc.eosdis.nasa.gov/data/GPM_L3/GPM_3IMERGDF.07/` has year folders `1998/` … `2025/`.
- **Needs:** a NASA Earthdata login (`EARTHDATA_USERNAME` / `EARTHDATA_PASSWORD` or token in `.env`). Client: `earthaccess` 1.0.0.
- **Caveat:** CHIRPS v3 `sat` daily uses IMERG *Late* V07 for timing, so the two are not independent at daily scale.
- **First to cut** if time runs short (per the brief).

## 7. NOAA GHCN-Daily ✅

- **Metadata (verified):** `https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-stations.txt` (11.4 MB) and `…/ghcnd-inventory.txt` (26.1 MB).
- **India coverage (from inventory):** 3,807 stations with `PRCP`, of which **147** have PRCP records reaching 2020 or later.
- **Per-station CSV (verified):** `https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<ID>.csv`. Example: `IN022021900` (New Delhi Safdarjung), with latest row dated 2025-08-24.
- **Reference:** Menne et al. (2012), *J. Atmos. Oceanic Technol.* 29, 897–910, doi:10.1175/JTECH-D-11-00103.1.
- **Caveat:** GHCN stations feed into CHIRPS, and Indian gauges also underlie the IMD grid. The ground-truth check therefore shows *representativeness bias* (point versus grid cell), not a fully independent validation. The UI will say so.
- **To confirm:** PRCP units in the access CSV (tenths of mm in `.dly`) and the meaning of quality flags.

## 8. NOAA CPC Oceanic Niño Index ✅

- **File (verified):** `https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt`, columns `SEAS YR TOTAL ANOM`, running from DJF 1950 to **ASO 2026 (ANOM = +2.51)**.
- **Classification rule:** CPC's El Niño / La Niña episode definition (±0.5 °C for at least 5 consecutive overlapping seasons).
- **To confirm:** CPC's current base-period convention (rolling 30-year centred climatology, ERSSTv5) with a citation.

## 9. Indian Ocean Dipole — DMI ✅ (with a gap)

- **File (verified):** `https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data`. Header `1870 2026`; footer: "DMI HadISST1.1 … SST anomaly 10S:10N,50E-70E minus 10S:0,90E-110E … Preliminary", created 2026-07-25.
- **Gap:** the last valid month is **May 2026**; June–Dec 2026 are `-9999`. Without a second source, **the 2026 monsoon's IOD phase cannot be classified**. The UI will show "IOD index not yet available for 2026" instead of guessing.
- `psl.noaa.gov/data/timeseries/monthly/DMI/` → 404. BoM (`bom.gov.au/climate/enso/indices.shtml`) → 403 to scripted requests.
- **To do in M9:** look for an up-to-date, documented DMI series (for example OISST-based) and record its baseline. The IOD classification threshold (±0.4 °C, BoM convention) needs a citation.

## 10. Natural Earth ✅ (public domain)

- Verified: `https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries.zip` (4.9 MB) and `…/ne_10m_admin_1_states_provinces.zip` (14.9 MB).
- **India point-of-view variant (verified):** `…/ne_10m_admin_0_countries_ind.zip` (4.9 MB). We use it so India's borders follow India's official depiction.
- Terms (verified): "All versions of Natural Earth raster + vector map data … are in the public domain."
- **Globe basemap (verified 2026-12-03):** `https://naciscdn.org/naturalearth/50m/raster/HYP_50M_SR_W.zip` ("Cross-Blended Hypsometric Tints with Shaded Relief and Water", 1:50m, 102,197,904 B, sha256 `57d89405…527a`, Last-Modified 2021-09-08). `rainfall.basemap` re-tints it (pale water, muted land) into `frontend/public/textures/earth_{4k,2k}.jpg`. It is decoration only: no value is read from it. It replaces Blue Marble (§11) because its pastel relief matches the design reference; ETOPO (§12) is not needed.
- Simplified state/country outlines for the flat map: `rainfall.boundaries` simplifies the India-POV admin-0 and admin-1 layers (tolerance 0.02°) into `data/derived/boundaries.geojson`.
- **GADM: not used.** GADM's licence (verified) says: "Redistribution or commercial use is not allowed without prior permission."

## 11. NASA Blue Marble Next Generation (topography + bathymetry) ✅

- Working URL (verified, 1,887,996 B, image/jpeg): `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography/december/world.topo.200412.3x5400x2700.jpg`
- The older `eoimages.gsfc.nasa.gov/...` path timed out.
- Collection page: https://visibleearth.nasa.gov/collection/1484/blue-marble. Credit: NASA Earth Observatory / Visible Earth.

## 12. NOAA ETOPO 2022 🟡

- Product page reachable: https://www.ncei.noaa.gov/products/etopo-global-relief-model. We will pick a coarse (60 arc-second or coarser) GeoTIFF for the globe's displacement map in M6.

### "Rain clouds" globe layer (decided 2026-12-03)

The globe's cloud layer is real GPCP v2.3 monthly precipitation (mm/day; white alpha rises from 3 to 15 mm/day), not a cloud photograph. The NASA cloud-texture URLs we tried did not respond and shadedrelief.com returned 403, and a picture of clouds would suggest data we do not show.

## 13. Font: Gantari ✅

- `https://fonts.googleapis.com/css2?family=Gantari:wght@100..900` is served (variable weight 100–900). We self-host it with `next/font/google`.

## 14. IMD published reference figures (validation only) ✅ verified 2026-12-03

`rainfall validate` downloads these IMD PDFs (manifest `data/manifests/imd_reference.jsonl`, SHA-256 each), extracts text with `pypdf` and parses the All-India rows. The figures are never typed in by hand and are used only in `docs/VALIDATION.md`.

| Document | URL |
|---|---|
| Press release 14 Apr 2022: 1971–2020 normals (JJAS LPA and monthly normals) | https://internal.imd.gov.in/press_release/20220414_pr_1572.pdf |
| End of Season Report, SW Monsoon 2023 | https://internal.imd.gov.in/press_release/20230930_pr_2553.pdf |
| Salient Features, SW Monsoon 2024 | https://internal.imd.gov.in/press_release/20241001_pr_3310.pdf |
| Salient Features, SW Monsoon 2025 (final) | https://mausam.imd.gov.in/Forecast/marquee_data/Salient%20Features%20of%20the%20MONSOON%202025%20_Final.pdf |
| Salient Features, SW Monsoon 2026 (30 Sep) | https://mausam.imd.gov.in/Forecast/marquee_data/Salient_Features_SW_MONSOON%20_2026_30_sep.pdf |

All five returned HTTP 200 application/pdf on 2026-12-03. The 2026 filename contains a space, which must be sent as `%20`.

---

## Rainfall category definitions (status-bar card): confirmed 2026-12-03

IMD's scheme for state, subdivision and district rainfall departures from the long-period average, as published in IMD's rainfall-distribution maps:

| Category | Departure from normal |
|---|---|
| Large Excess (LE) | ≥ +60% |
| Excess (E) | +20% to +59% |
| Normal (N) | −19% to +19% |
| Deficient (D) | −20% to −59% |
| Large Deficient (LD) | −60% to −99% |
| No Rain (NR) | −100% |
| Not available (ND) | no data |

- Primary source: IMD, *State-wise rainfall distribution* map legend: https://mausam.imd.gov.in/Rainfall/STATE_RAINFALL_DISTRIBUTION_COUNTRY_INDIA_cd.pdf
- The same thresholds appear in ICAR-CRIDA weekly and daily rainfall reports that reproduce IMD data, for example https://icar-crida.res.in/season_c/Jun_2025/23-June-2025.pdf and https://icar-crida.res.in/season_c/Sep_2025/Daily_Rainfall_report_10-Sept-2025.pdf, and in a Ministry of Earth Sciences parliamentary reply (https://www.moes.gov.in/sites/default/files/RS-English-165-03082021.pdf).
- **How we apply it.** The departure is rounded to the nearest whole percent, as IMD reports it, before classifying. **Our normal is the 1991–2020 mean of the IMD gridded archive**, which is not IMD's official LPA for every unit. The card says "IMD category scheme applied to our 1991–2020 normal", not "IMD's official category".
- The brief asked for four classes. We show IMD's six (plus ND) rather than invent a four-class split, and the UI groups LE+E and D+LD into colour families.

---

## Python package versions (PyPI, 2026-12-03)

| Package | Latest | Requires Python | Note |
|---|---|---|---|
| xarray | 2026.12.0 | ≥3.12 | |
| zarr | 3.4.2 | ≥3.12 | Zarr v3 format |
| numpy | 2.5.5 | ≥3.12 | |
| scipy | 1.18.1 | ≥3.12 | GEV via `scipy.stats.genextreme` (note: shape `c = −ξ`) |
| pandas | 3.1.2 | ≥3.11 | |
| dask | 2026.11.0 | ≥3.10 | |
| fastapi | 0.165.0 | ≥3.11 | |
| pydantic | 2.14.4 | ≥3.10 | |
| imdlib | 0.4.0 (2026-10-19) | ≥3.10 | reference for IMD format; we may call our own thin client |
| xesmf | 0.9.2 | ≥3.11 | **needs ESMF/esmpy, which is not on PyPI (conda only)** |
| pymannkendall | 1.4.3 (2023-01-14) | — | unmaintained since 2023; cross-check with own MK |
| climate-indices | 3.3.0 | 3.11–3.15 | SPI reference implementation |
| lmoments3 | 1.0.8 | ≥3.8 | L-moment GEV cross-check |
| cdsapi | 0.7.7 | ≥3.8 | new CDS |
| earthaccess | 1.0.0 | ≥3.12 | IMERG |
| duckdb | 2.0.1 | ≥3.11 | |
| arq | 0.28.0 | ≥3.9 | |
| redis (py) | 8.2.0 | ≥3.11 | |
| geopandas | 1.2.1 | ≥3.11 | |
| rioxarray | 0.25.2 | **≥3.13** | use `rasterio` directly on 3.12 |
| regionmask | 0.13.0 | ≥3.10 | |

**Consequence:** the backend targets **Python 3.12** (the brief says 3.11+). The machine has 3.11.16, so the backend runs in Docker or a 3.12 virtualenv.
