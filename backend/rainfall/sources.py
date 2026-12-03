"""Registry of datasets and their provenance metadata (see docs/DATA_SOURCES.md).

Only facts verified on the recorded date belong here. Anything unconfirmed is
marked in ``to_confirm`` and is shown as such by the API, not hidden.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class SourceInfo(BaseModel):
    id: str
    name: str
    role: str
    version: str
    doi_or_url: str
    citation: str
    licence: str
    spatial_resolution: str
    temporal_resolution: str
    coverage: str
    access: str
    verified_on: str
    caveats: list[str] = Field(default_factory=list)
    to_confirm: list[str] = Field(default_factory=list)


IMD = SourceInfo(
    id="imd",
    name="IMD gridded rainfall 0.25°",
    role="gauge-based (India)",
    version="IMD Pune 0.25° daily archive (Pai et al. 2014 method); 1901–2025",
    doi_or_url="https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html",
    citation=(
        "Pai, D.S., Sridhar, L., Rajeevan, M., Sreejith, O.P., Satbhai, N.S., Mukhopadhyay, B. "
        "(2014). Development of a new high spatial resolution (0.25° × 0.25°) long period "
        "(1901–2010) daily gridded rainfall data set over India and its comparison with "
        "existing data sets over the region. MAUSAM 65(1), 1–18."
    ),
    licence="Not stated on the download page (to confirm: IMD data supply policy)",
    spatial_resolution="0.25° × 0.25° (135 × 129 cells, 66.5–100°E, 6.5–38.5°N)",
    temporal_resolution="daily (IMD rainfall day ends 03 UTC)",
    coverage="1901-01-01 to 2025-12-31 (archive); 2026 via provisional real-time feed",
    access="HTTP POST https://imdpune.gov.in/cmpg/Griddata/rainfall.php rain=<YYYY>",
    verified_on="2026-12-03",
    caveats=[
        "2026 data are provisional (real-time feed) until IMD publishes the archive year.",
        "Station density varies through time; early decades have fewer gauges.",
    ],
    to_confirm=["IMD data-use terms for public display"],
)

CHIRPS_V3 = SourceInfo(
    id="chirps_v3",
    name="CHIRPS v3.0 monthly",
    role="satellite + gauge blend",
    version="3.0 (released 2025-01-01), final monthly",
    doi_or_url="https://data.chc.ucsb.edu/products/CHIRPS/v3.0/",
    citation=(
        "Climate Hazards Center, UC Santa Barbara. CHIRPS v3.0. Method paper for v2: Funk, C. "
        "et al. (2015) The climate hazards infrared precipitation with stations—a new "
        "environmental record for monitoring extremes. Sci. Data 2, 150066, "
        "doi:10.1038/sdata.2015.66"
    ),
    licence="To confirm from CHC (v3.0 licence wording)",
    spatial_resolution="0.05° (regridded conservatively to the IMD 0.25° grid)",
    temporal_resolution="monthly",
    coverage="1981-01 to latest final month; 60°N–60°S, land only",
    access="HTTPS range reads of monthly COGs: .../CHIRPS/v3.0/monthly/global/cogs/",
    verified_on="2026-12-03",
    caveats=[
        "v3.0 applies gauge-undercatch correction and is wetter overall than v2.0.",
        "Daily CHIRPS v3 is disaggregated with ERA5/IMERG timing and is not used as an "
        "independent daily source.",
        "Gauge inputs overlap with GHCN; not independent of station checks.",
    ],
    to_confirm=["v3.0-specific DOI/citation", "licence wording"],
)

MERRA2 = SourceInfo(
    id="merra2",
    name="MERRA-2 (via NASA POWER)",
    role="reanalysis",
    version="MERRA-2 PRECTOTCORR, NASA POWER API v2.10.x",
    doi_or_url="https://power.larc.nasa.gov/",
    citation=(
        "Gelaro, R. et al. (2017) The Modern-Era Retrospective Analysis for Research and "
        "Applications, Version 2 (MERRA-2). J. Climate 30, 5419–5454, "
        "doi:10.1175/JCLI-D-16-0758.1. Data accessed via the NASA POWER project."
    ),
    licence="NASA open data (to confirm POWER attribution wording)",
    spatial_resolution="0.5° × 0.625° (regridded conservatively to 0.25°)",
    temporal_resolution="monthly",
    coverage="1981-01 to 2025-12 (2026 not yet published by POWER on 2026-12-03)",
    access="GET power.larc.nasa.gov/api/temporal/monthly/regional (≤10° boxes)",
    verified_on="2026-12-03",
    caveats=[
        "Independent of ERA5 but not of all observations: MERRA-2 corrected precipitation "
        "is constrained by gauge/satellite analyses (Reichle et al. 2017).",
        "Coarser than the 0.25° grid; fine-scale structure is not resolved.",
    ],
    to_confirm=["POWER attribution/licence wording"],
)

GPCP = SourceInfo(
    id="gpcp",
    name="GPCP v2.3 monthly",
    role="satellite + gauge (coarse, global)",
    version="V2.3 (interim from 2021-11), NOAA PSL copy",
    doi_or_url="https://psl.noaa.gov/data/gridded/data.gpcp.html",
    citation=(
        "Adler, R.F. et al. (2003) The Version 2 Global Precipitation Climatology Project "
        "(GPCP) Monthly Precipitation Analysis (1979–Present). J. Hydrometeor. 4, 1147–1167."
    ),
    licence="NOAA public data (to confirm)",
    spatial_resolution="2.5° global",
    temporal_resolution="monthly",
    coverage="1979-01 to 2026-10",
    access="GET https://downloads.psl.noaa.gov/Datasets/gpcp/precip.mon.mean.nc",
    verified_on="2026-12-03",
    caveats=[
        "2.5° cells: used for region means and the global globe layer only, never per 0.25° cell.",
        "Uses GPCC gauges, so it is not independent of other gauge-based products.",
        "Months from 2021-11 are interim analyses.",
    ],
)

ONI_SRC = SourceInfo(
    id="oni", name="Oceanic Niño Index (NOAA CPC)", role="ENSO index",
    version="CPC operational ONI (ERSSTv5)",
    doi_or_url="https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
    citation="NOAA Climate Prediction Center, Oceanic Niño Index.",
    licence="US Government public data", spatial_resolution="Niño 3.4 region index",
    temporal_resolution="3-month running mean", coverage="DJF 1950 to ASO 2026",
    access="GET oni.ascii.txt", verified_on="2026-12-03",
    to_confirm=["base-period convention citation"],
)

DMI_SRC = SourceInfo(
    id="dmi", name="Dipole Mode Index (NOAA PSL, HadISST1.1)", role="IOD index",
    version="HadISST1.1-based, preliminary",
    doi_or_url="https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data",
    citation=("Saji, N.H. et al. (1999) A dipole mode in the tropical Indian Ocean. Nature 401, "
              "360–363. Series computed by NOAA PSL from HadISST1.1."),
    licence="US Government public data", spatial_resolution="index",
    temporal_resolution="monthly", coverage="1870-01 to 2026-05",
    access="GET dmi.had.long.data", verified_on="2026-12-03",
    caveats=["Ends May 2026: the 2026 monsoon-season IOD phase cannot be classified."],
    to_confirm=["±0.4 °C IOD threshold citation"],
)

GHCN_SRC = SourceInfo(
    id="ghcn", name="GHCN-Daily (NOAA NCEI)", role="stations",
    version="GHCN-Daily, access CSV", doi_or_url="https://doi.org/10.7289/V5D21VHZ",
    citation=("Menne, M.J. et al. (2012) An overview of the Global Historical Climatology "
              "Network-Daily database. J. Atmos. Oceanic Technol. 29, 897–910."),
    licence="US Government public data", spatial_resolution="station points",
    temporal_resolution="daily", coverage="varies by station",
    access="GET ncei.noaa.gov/data/global-historical-climatology-network-daily/access/<id>.csv",
    verified_on="2026-12-03",
    caveats=["Indian gauges also feed the IMD grid and CHIRPS: the station check measures "
             "point-vs-grid representativeness, not fully independent validation."],
)

NATURAL_EARTH = SourceInfo(
    id="naturalearth", name="Natural Earth 1:10m", role="boundaries", version="1:10m",
    doi_or_url="https://www.naturalearthdata.com/", citation="Natural Earth (public domain).",
    licence="Public domain", spatial_resolution="1:10m", temporal_resolution="static",
    coverage="global (India point-of-view admin-0)", access="naciscdn.org zip files",
    verified_on="2026-12-03",
)

ERA5_SRC = SourceInfo(
    id="era5", name="ERA5 monthly means (Copernicus CDS)", role="reanalysis",
    version="ERA5", doi_or_url="https://doi.org/10.24381/cds.f17050d7",
    citation=("Hersbach, H. et al. (2020) The ERA5 global reanalysis. Q. J. R. Meteorol. Soc. "
              "146, 1999–2049. Copernicus Climate Change Service (C3S) CDS."),
    licence="CC-BY 4.0", spatial_resolution="0.25°", temporal_resolution="monthly",
    coverage="1940-01 to 2026-10", access="cdsapi (needs CDSAPI_KEY)", verified_on="2026-12-03",
    caveats=["Not ingested: no CDS API key configured. Enabled automatically when present."],
)

REGISTRY: dict[str, SourceInfo] = {
    s.id: s
    for s in (IMD, CHIRPS_V3, MERRA2, GPCP, ERA5_SRC, ONI_SRC, DMI_SRC, GHCN_SRC, NATURAL_EARTH)
}
