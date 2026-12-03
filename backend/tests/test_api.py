"""API tests against the real precomputed data (skipped before `make precompute`)."""

from __future__ import annotations

import io
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from rainfall import categories, ledger
from rainfall.api import grid
from rainfall.api.app import app
from rainfall.claims.model import validate_text

pytestmark = pytest.mark.skipif(not ledger.db_path().exists(), reason="no ledger")


@pytest.fixture(scope="module")
def client() -> TestClient:
    with TestClient(app) as c:
        yield c


def test_health_and_sources(client: TestClient) -> None:
    h = client.get("/api/health").json()
    assert h["ok"] and h["season_status_claims"] > 0
    s = client.get("/api/sources").json()["sources"]
    ids = {x["id"] for x in s if x["ingested"]}
    assert {"imd", "chirps_v3", "merra2", "gpcp"} <= ids


def test_regions_rows_come_from_claims(client: TestClient) -> None:
    rows = client.get("/api/regions").json()["regions"]
    india = next(r for r in rows if r["id"] == "india")
    c = client.get(f"/api/claims/{india['season_status']['claim_id']}").json()
    assert india["season_status"]["pct_of_normal"] == c["values"]["pct_of_normal"]
    assert india["season_status"]["category"]["code"] == categories.classify(
        c["values"]["departure"])["code"]


def test_dashboard_category_counts_cover_all_states(client: TestClient) -> None:
    d = client.get("/api/dashboard/india").json()
    cat = d["categories"]
    assert sum(b["n"] for b in cat["bins"]) == cat["n_regions"] == 34
    assert d["metric"]["claim"]["kind"] == "season_status"
    assert len(d["metric"]["sparkline"]["months"]) >= 9


def test_story_numbers_validate(client: TestClient) -> None:
    s = client.get("/api/stories/india-monsoon").json()
    from rainfall.claims.model import Claim

    cl = {k: Claim.model_validate(v) for k, v in s["claims"].items()}
    for ch in s["chapters"]:
        assert validate_text(" ".join(ch["text"]), [cl[i] for i in ch["claim_ids"]]) == []


def test_reproduce_zip_and_data(client: TestClient) -> None:
    cid = client.get("/api/claims", params={"region": "kerala", "kind": "trend"}).json()[
        "claims"][0]["id"]
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/claims/{cid}/reproduce").content))
    assert {"claim.json", "slice.csv", "reproduce.py", "raw_pointer.json"} <= set(z.namelist())
    rows = client.get(f"/api/claims/{cid}/data").json()["rows"]
    assert rows and "jjas_total_mm" in rows[0]


def test_grid_binary_roundtrip(client: TestClient) -> None:
    b = client.get("/api/grid/season_departure.bin", params={"source": "imd", "year": 2025})
    assert b.status_code == 200
    v = grid.decode(b.content)
    meta = client.get("/api/grid/season_departure/meta",
                      params={"source": "imd", "year": 2025}).json()
    assert v.shape == (meta["nlat"], meta["nlon"]) == (129, 135)
    lay = grid.season_departure("imd", 2025)
    ok = np.isfinite(lay.values)
    assert np.array_equal(ok, np.isfinite(v))
    assert np.nanmax(np.abs(v - lay.values)) < 0.01


def test_unavailable_is_503_not_a_substitute(client: TestClient) -> None:
    r = client.get("/api/grid/season_departure.bin", params={"source": "merra2", "year": 2026})
    assert r.status_code == 503 and r.json()["message"] == "Source unavailable"


def test_location_india_is_synchronous(client: TestClient) -> None:
    r = client.get("/api/location", params={"lat": 19.07, "lon": 72.88}).json()
    assert r["status"] == "complete"
    kinds = {c["kind"] for c in r["result"]["claims"]}
    assert {"location_status", "location_rank", "location_return_levels"} <= kinds
    cid = r["result"]["claims"][0]["id"]
    assert client.get(f"/api/claims/{cid}/reproduce").status_code == 200


def test_categories_boundaries() -> None:
    assert categories.classify(19.4)["code"] == "N"
    assert categories.classify(19.5)["code"] == "E"
    assert categories.classify(-19.5)["code"] == "D"
    assert categories.classify(-60)["code"] == "LD"
    assert categories.classify(60)["code"] == "LE"
    assert categories.classify(-100)["code"] == "NR"
    assert categories.classify(None)["code"] == "ND"


def test_encode_ignores_non_finite() -> None:
    lay = grid.Layer(np.array([[1.0, np.inf], [np.nan, -2.0]]), 0, 0, 1, 1, {})
    v = grid.decode(grid.encode(lay))
    assert np.isnan(v[0, 1]) and np.isnan(v[1, 0])
    assert abs(v[0, 0] - 1.0) < 1e-3 and abs(v[1, 1] + 2.0) < 1e-3


def test_month_table_matches_region_series(client: TestClient) -> None:
    import pandas as pd

    from rainfall import store

    t = client.get("/api/month-table", params={"month": "2025-07"}).json()
    row = next(r for r in t["rows"] if r["region_id"] == "india")
    ds = store.region_monthly()
    want = float(ds["pr_total"].sel(source="imd", region="india", time=pd.Timestamp("2025-07-01")))
    assert abs(row["imd"]["total_mm"] - want) < 1e-6
    assert client.get("/api/month-table", params={"month": "1850-07"}).status_code == 503
