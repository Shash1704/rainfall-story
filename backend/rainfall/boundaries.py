"""Simplified region boundaries (GeoJSON) for maps and globe outlines.

States/UTs: Natural Earth 1:10m admin-1 (IND). Country outline: Natural Earth
India point-of-view admin-0. Simplified to ~0.02° for the web.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

from rainfall import config, provenance, store
from rainfall.harmonise.extra import _slug
from rainfall.ingest import files

TOLERANCE = 0.02


def _read(f: files.RemoteFile) -> Any:
    import geopandas as gpd

    e = provenance.load(f.source)[f.rel]
    zpath = config.DATA_DIR / e.local_path
    with zipfile.ZipFile(zpath) as z:
        shp = next(n for n in z.namelist() if n.endswith(".shp"))
    return gpd.read_file(f"zip://{zpath}!{shp}")


def path() -> Path:
    return store.derived_dir() / "boundaries.geojson"


def build() -> Path:
    ids = {r["id"] for r in store.regions()}
    feats = []
    a1 = _read(files.NE_ADMIN1)
    for _, r in a1[a1["adm0_a3"] == "IND"].iterrows():
        rid = _slug(str(r["name"]))
        if rid not in ids:
            continue
        g = r.geometry.simplify(TOLERANCE, preserve_topology=True)
        feats.append({"type": "Feature", "id": rid,
                      "properties": {"id": rid, "name": str(r["name"]), "kind": "state"},
                      "geometry": json.loads(json.dumps(g.__geo_interface__))})
    a0 = _read(files.NE_ADMIN0_IND)
    a0 = a0[a0["ADM0_A3"] == "IND"] if "ADM0_A3" in a0 else a0[a0["adm0_a3"] == "IND"]
    g = a0.geometry.union_all().simplify(TOLERANCE, preserve_topology=True)
    feats.append({"type": "Feature", "id": "india",
                  "properties": {"id": "india", "name": "All India", "kind": "country"},
                  "geometry": json.loads(json.dumps(g.__geo_interface__))})
    out = {"type": "FeatureCollection", "features": feats,
           "source": "Natural Earth (public domain): 1:10m admin-1; admin-0 India point of view",
           "simplified_deg": TOLERANCE}
    path().write_text(json.dumps(out, separators=(",", ":")))
    return path()


def geojson() -> bytes:
    p = path()
    if not p.exists():
        build()
    return p.read_bytes()
