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

REGISTRY: dict[str, SourceInfo] = {s.id: s for s in (IMD, CHIRPS_V3)}
