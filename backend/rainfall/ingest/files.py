"""Single-file sources: climate indices, boundaries, GPCP, GHCN metadata/stations.

All URLs verified 2026-12-03 (docs/DATA_SOURCES.md).
"""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from rainfall import config, provenance
from rainfall.ingest import http

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class RemoteFile:
    source: str
    dataset: str
    version: str
    url: str
    rel: str
    notes: str = ""


ONI = RemoteFile("oni", "NOAA CPC Oceanic Niño Index", "ERSSTv5 (CPC operational)",
                 "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
                 "raw/indices/oni.ascii.txt")
DMI = RemoteFile("dmi", "NOAA PSL Dipole Mode Index (HadISST1.1)", "HadISST1.1, preliminary",
                 "https://psl.noaa.gov/gcos_wgsp/Timeseries/Data/dmi.had.long.data",
                 "raw/indices/dmi.had.long.data")
NE_ADMIN0_IND = RemoteFile(
    "naturalearth", "Natural Earth admin-0 countries, India point of view", "1:10m",
    "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_0_countries_ind.zip",
    "raw/boundaries/ne_10m_admin_0_countries_ind.zip")
NE_ADMIN1 = RemoteFile(
    "naturalearth", "Natural Earth admin-1 states and provinces", "1:10m",
    "https://naciscdn.org/naturalearth/10m/cultural/ne_10m_admin_1_states_provinces.zip",
    "raw/boundaries/ne_10m_admin_1_states_provinces.zip")
GPCP = RemoteFile("gpcp", "GPCP Version 2.3 Combined Precipitation (monthly)", "V2.3",
                  "https://downloads.psl.noaa.gov/Datasets/gpcp/precip.mon.mean.nc",
                  "raw/gpcp/precip.mon.mean.nc",
                  "Interim data from 2021-11 onward (file attribute data_comment).")
GHCN_STATIONS = RemoteFile("ghcn", "GHCN-Daily station list", "v3 (ghcnd-stations.txt)",
                           "https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-stations.txt",
                           "raw/ghcn/ghcnd-stations.txt")
GHCN_INVENTORY = RemoteFile("ghcn", "GHCN-Daily inventory", "ghcnd-inventory.txt",
                            "https://www.ncei.noaa.gov/pub/data/ghcn/daily/ghcnd-inventory.txt",
                            "raw/ghcn/ghcnd-inventory.txt")
NE_HYP_RELIEF = RemoteFile(
    "naturalearth", "Natural Earth Cross-Blended Hypsometric Tints with Shaded Relief and Water",
    "1:50m (HYP_50M_SR_W)", "https://naciscdn.org/naturalearth/50m/raster/HYP_50M_SR_W.zip",
    "raw/basemap/HYP_50M_SR_W.zip", "Globe basemap only (no data values are read from it).")
GHCN_ACCESS = "https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/"


def ensure(f: RemoteFile, *, force: bool = False, data_dir: Path | None = None,
           manifest_dir: Path | None = None) -> provenance.ManifestEntry:
    data_dir = data_dir or config.DATA_DIR
    existing = provenance.load(f.source, manifest_dir).get(f.rel)
    if existing and not force and provenance.verify(existing, data_dir):
        return existing
    d = http.fetch(f.url, data_dir / f.rel)
    e = provenance.ManifestEntry(
        source=f.source, dataset=f.dataset, version=f.version, url=f.url,
        request={"method": "GET"}, local_path=f.rel, bytes=d.bytes, sha256=d.sha256,
        accessed=provenance.utc_now(), remote=d.remote, notes=f.notes)
    provenance.append(e, manifest_dir)
    return e


def ghcn_station_file(station_id: str) -> RemoteFile:
    return RemoteFile("ghcn", "GHCN-Daily station record", "access CSV",
                      f"{GHCN_ACCESS}{station_id}.csv", f"raw/ghcn/stations/{station_id}.csv")


def india_prcp_stations(first_by: int = 1981, last_from: int = 2023,
                        data_dir: Path | None = None) -> list[tuple[str, float, float, int, int]]:
    """(id, lat, lon, first, last) of Indian GHCN stations with a long PRCP record."""
    data_dir = data_dir or config.DATA_DIR
    out = []
    for line in (data_dir / GHCN_INVENTORY.rel).read_text().splitlines():
        p = line.split()
        if len(p) == 6 and p[0].startswith("IN") and p[3] == "PRCP":
            first, last = int(p[4]), int(p[5])
            if first <= first_by and last >= last_from:
                out.append((p[0], float(p[1]), float(p[2]), first, last))
    return out


def fetch_all(stations: bool = True, workers: int = 3) -> None:
    for f in (ONI, DMI, NE_ADMIN0_IND, NE_ADMIN1, GPCP, GHCN_STATIONS, GHCN_INVENTORY):
        ensure(f)
        log.info("ok %s", f.rel)
    if stations:
        ids = [s[0] for s in india_prcp_stations()]
        log.info("GHCN: %d Indian stations qualify", len(ids))
        with ThreadPoolExecutor(workers) as ex:
            list(ex.map(lambda i: ensure(ghcn_station_file(i)), ids))
