"""FastAPI application: `uvicorn rainfall.api.app:app` (or `make api`).

Every number served comes from the ledger (claims), the harmonised stores or a
dynamic claim computed on request. A data endpoint whose source is missing
returns 503 {"error": "source_unavailable"} rather than any substitute value.
Data endpoints carry a `provenance` block (sources, method, extent).
"""

from __future__ import annotations

import io
import json
import logging
import math
import zipfile
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response

from rainfall import categories, config, ledger, provenance, store
from rainfall.analysis import climatology
from rainfall.api import grid, jobs
from rainfall.api.cache import cache
from rainfall.claims import bundle, location
from rainfall.claims.build import BASE, CURRENT_YEAR
from rainfall.claims.model import Claim
from rainfall.sources import REGISTRY

log = logging.getLogger(__name__)
DOCS = config.REPO_ROOT / "docs"


@asynccontextmanager
async def lifespan(_: FastAPI) -> Any:
    await cache.connect()
    yield


app = FastAPI(title="Rainfall Story API", version="0.1.0", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"],
                   allow_headers=["*"])


# ------------------------------------------------------------------ helpers
def clean(o: Any) -> Any:
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, list | tuple):
        return [clean(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    return o


def dumps(o: Any) -> bytes:
    return json.dumps(clean(o), ensure_ascii=False, separators=(",", ":"),
                      default=str).encode()


def jresp(o: Any, status: int = 200) -> Response:
    return Response(dumps(o), status_code=status, media_type="application/json",
                    headers={"Cache-Control": "public, max-age=60"} if status == 200 else None)


@app.exception_handler(store.SourceUnavailableError)
async def _unavailable(_: Request, e: store.SourceUnavailableError) -> JSONResponse:
    return JSONResponse({"error": "source_unavailable", "source": e.source, "reason": e.reason,
                         "message": "Source unavailable"}, status_code=503)


@app.exception_handler(FileNotFoundError)
async def _missing(_: Request, e: FileNotFoundError) -> JSONResponse:
    return JSONResponse({"error": "source_unavailable", "source": "ledger", "reason": str(e),
                         "message": "Source unavailable"}, status_code=503)


@lru_cache(maxsize=4)
def _data_version(mtime: float) -> str:
    return ledger.data_version()


def data_version() -> str:
    p = ledger.db_path()
    return _data_version(p.stat().st_mtime if p.exists() else 0.0)


async def cached(route: str, params: dict[str, Any], produce: Callable[[], bytes],
                 media: str = "application/json") -> Response:
    k = cache.key(route, params, data_version())
    hit = await cache.get(k)
    if hit is None:
        import anyio

        hit = await anyio.to_thread.run_sync(produce)
        await cache.set(k, hit)
    return Response(hit, media_type=media, headers={"Cache-Control": "public, max-age=60",
                                                    "X-Data-Version": data_version()})


def claim_out(c: Claim) -> dict[str, Any]:
    d = c.model_dump()
    d["statement"] = c.render()
    d["formatted"] = c.formatted()
    d["category"] = (categories.classify(c.values.get("departure"))
                     if c.kind in ("season_status", "location_status") else None)
    return d


def find_claim(cid: str) -> Claim:
    c = ledger.get_claim(cid) or location.load_dynamic(cid)
    if c is None:
        raise HTTPException(404, f"claim {cid} not found")
    return c


def claim_bundle(cid: str) -> Path:
    for p in (bundle.bundle_path(cid), location.dynamic_bundle_path(cid)):
        if p.exists():
            return p
    raise HTTPException(404, "reproduce bundle not found")


def _src_prov(ids: list[str]) -> list[dict[str, Any]]:
    out = []
    for s in ids:
        info = REGISTRY.get(s)
        if info:
            out.append({"source_id": s, "dataset": info.name, "version": info.version,
                        "doi_or_url": info.doi_or_url, "licence": info.licence})
    return out


def _region_or_404(rid: str) -> dict[str, Any]:
    try:
        return store.region(rid)
    except KeyError:
        raise HTTPException(404, f"unknown region {rid}") from None


# ------------------------------------------------------------------ meta
@app.get("/api/health")
def health() -> Response:
    present = {s: store.zarr_path(m["zarr"]).exists() for s, m in store.MONTHLY_SOURCES.items()}
    try:
        dv = data_version()
        n = len(ledger.claims(kind="season_status"))
        ok = True
    except FileNotFoundError:
        dv, n, ok = "none", 0, False
    return jresp({"ok": ok, "data_version": dv, "cache": cache.backend, "sources": present,
                  "season_status_claims": n})


@app.get("/api/sources")
def sources() -> Response:
    out = []
    for sid, info in REGISTRY.items():
        man = provenance.load({"merra2": "merra2_power"}.get(sid, sid))
        out.append({**info.model_dump(),
                    "files": len(man), "bytes": sum(e.bytes for e in man.values()),
                    "last_accessed": max((e.accessed for e in man.values()), default=None),
                    "ingested": bool(man)})
    return jresp({"sources": out})


@app.get("/api/categories")
def get_categories() -> Response:
    return jresp({"categories": categories.CATEGORIES, "not_available": categories.ND,
                  "source": categories.SOURCE})


@app.get("/api/methods")
def methods() -> Response:
    p = DOCS / "METHODS.md"
    used: dict[str, set[str]] = {}
    for c in ledger.claims():
        used.setdefault(c.method.name, set()).update(c.method.references)
    return jresp({"markdown": p.read_text() if p.exists() else None,
                  "methods": [{"name": k, "references": sorted(v)} for k, v in sorted(
                      used.items())]})


@app.get("/api/validation")
def validation() -> Response:
    p = DOCS / "VALIDATION.md"
    j = config.DATA_DIR / "derived" / "validation.json"
    return jresp({"markdown": p.read_text() if p.exists() else None,
                  "results": json.loads(j.read_text()) if j.exists() else None})


@app.get("/api/timeline")
def timeline() -> Response:
    out = {}
    for s, m in store.MONTHLY_SOURCES.items():
        try:
            ds = store.monthly(s)
        except store.SourceUnavailableError:
            continue
        t = pd.DatetimeIndex(ds.time.values)
        prov = [d.strftime("%Y-%m") for d, p in zip(t, ds["provisional"].values, strict=True)
                if p]
        out[s] = {"label": m["label"], "first": t.min().strftime("%Y-%m"),
                  "last": t.max().strftime("%Y-%m"), "provisional_months": prov,
                  "per_cell": m["cell"]}
    return jresp({"sources": out, "current_year": CURRENT_YEAR, "baseline": list(BASE)})


# ------------------------------------------------------------------ regions + dashboard
def _summary_rows() -> list[dict[str, Any]]:
    status = {c.region_id: c for c in ledger.claims(kind="season_status")}
    cons = {c.region_id: c for c in ledger.claims(kind="season_consensus")}
    rows = []
    for r in store.regions():
        s, k = status.get(r["id"]), cons.get(r["id"])
        rows.append({
            **r,
            "season_status": None if s is None else {
                "claim_id": s.id, "pct_of_normal": s.values["pct_of_normal"],
                "departure": s.values["departure"], "total": s.values["total"],
                "normal": s.values["normal"], "formatted": s.formatted(),
                "provisional": s.provisional,
                "category": categories.classify(s.values["departure"])},
            "consensus": None if k is None else {
                "claim_id": k.id, "score": k.values["score"], "label": k.values["label"],
                "category": k.values["category"], "n_sources": k.values["n_sources"]},
            "sources": store.sources_for_region(r["id"]),
        })
    return rows


@app.get("/api/regions")
async def regions() -> Response:
    return await cached("regions", {}, lambda: dumps({"regions": _summary_rows()}))


@app.get("/api/regions/{rid}")
def region(rid: str) -> Response:
    r = _region_or_404(rid)
    return jresp({**r, "sources": store.sources_for_region(rid),
                  "claims": [claim_out(c) for c in ledger.claims(region_id=rid)]})


def _monthly_sparkline(rid: str, year: int) -> dict[str, Any]:
    s = store.region_series("imd", rid)
    prov = store.region_provisional()
    base = s.loc[f"{BASE[0]}":f"{BASE[1]}-12"]
    clim = base.groupby(base.index.month).mean()
    cur = s.loc[f"{year}-01":f"{year}-12"]
    return {
        "months": [d.strftime("%Y-%m") for d in cur.index],
        "total_mm": cur.values.tolist(),
        "normal_mm": [float(clim.loc[d.month]) for d in cur.index],
        "provisional": [bool(prov.get(d, False)) for d in cur.index],
        "provenance": {"sources": _src_prov(["imd"]),
                       "method": "area-weighted region mean of monthly totals; normal = "
                                 f"{BASE[0]}–{BASE[1]} mean for each calendar month",
                       "extent": {"region_id": rid, "time": [f"{year}-01", f"{year}-12"]}}}


def _category_counts(kind: str = "state") -> dict[str, Any]:
    rows = [r for r in _summary_rows() if r["kind"] == kind]
    counts: dict[str, dict[str, Any]] = {c["code"]: {**c, "n": 0, "regions": [], "claim_ids": []}
                                         for c in [*categories.CATEGORIES, categories.ND]}
    for r in rows:
        st = r["season_status"]
        code = st["category"]["code"] if st else "ND"
        counts[code]["n"] += 1
        counts[code]["regions"].append(r["id"])
        if st:
            counts[code]["claim_ids"].append(st["claim_id"])
    return {"kind": kind, "n_regions": len(rows), "season": "JJAS", "year": CURRENT_YEAR,
            "bins": list(counts.values()), "source": categories.SOURCE,
            "provisional": True}


def _dashboard(rid: str) -> bytes:
    _region_or_404(rid)
    by_kind: dict[str, list[Claim]] = {}
    for c in ledger.claims(region_id=rid):
        by_kind.setdefault(c.kind, []).append(c)

    def one(k: str) -> dict[str, Any] | None:
        return claim_out(by_kind[k][0]) if by_kind.get(k) else None

    trend = by_kind.get("trend", [])
    series = None
    if trend:
        rows = _claim_slice(trend[0].id)
        series = {"year": [r["year"] for r in rows], "jjas_total_mm": [r["jjas_total_mm"]
                                                                       for r in rows]}
    return dumps({
        "region": store.region(rid),
        "metric": {"claim": one("season_status"), "rank": one("season_rank"),
                   "sparkline": _monthly_sparkline(rid, CURRENT_YEAR)},
        "trend": {"claim": one("trend"), "consensus": one("trend_consensus"), "series": series},
        "consensus": one("season_consensus"),
        "spi": one("spi"),
        "extremes": one("extremes_trend"),
        "extreme_event": one("extreme_event"),
        "categories": _category_counts("state"),
        "story_id": f"{rid}-monsoon" if ledger.story(f"{rid}-monsoon") else None,
    })


@app.get("/api/dashboard/{rid}")
async def dashboard(rid: str) -> Response:
    return await cached("dashboard", {"rid": rid}, lambda: _dashboard(rid))


@app.get("/api/category-counts")
async def category_counts() -> Response:
    return await cached("catcounts", {}, lambda: dumps(_category_counts("state")))


def _series(rid: str, season: str) -> bytes:
    _region_or_404(rid)
    if season not in climatology.SEASONS:
        raise HTTPException(400, "unknown season")
    months = climatology.SEASONS[season]
    prov = store.region_provisional()
    out: dict[str, Any] = {"region_id": rid, "season": season, "baseline": list(BASE),
                           "sources": {}}
    for s in store.sources_for_region(rid):
        ser = store.region_series(s, rid)
        ser = ser[ser.index.month.isin(months)]
        cnt = ser.groupby(ser.index.year).count()
        tot = ser.groupby(ser.index.year).sum()[cnt == len(months)]
        pv = {int(d.year) for d in ser.index if s == "imd" and bool(prov.get(d, False))}
        b = tot.loc[BASE[0]:BASE[1]]
        out["sources"][s] = {
            "label": store.MONTHLY_SOURCES[s]["label"], "year": tot.index.tolist(),
            "total_mm": tot.values.tolist(),
            "normal_mm": float(b.mean()) if len(b) >= 25 else None,
            "provisional_years": sorted(pv)}
    out["provenance"] = {"sources": _src_prov(list(out["sources"])),
                         "method": "area-weighted region mean of monthly totals summed over "
                                   "the season; complete seasons only"}
    return dumps(out)


@app.get("/api/series/{rid}")
async def series(rid: str, season: str = "JJAS") -> Response:
    return await cached("series", {"rid": rid, "season": season}, lambda: _series(rid, season))


def _heatgrid(rid: str, source: str, start: int) -> bytes:
    _region_or_404(rid)
    if source not in store.sources_for_region(rid):
        raise store.SourceUnavailableError(source, f"not available for {rid}")
    s = store.region_series(source, rid)
    base = s.loc[f"{BASE[0]}":f"{BASE[1]}-12"]
    clim = base.groupby(base.index.month).mean()
    s = s.loc[f"{start}":]
    years = sorted(set(s.index.year))
    mat = np.full((len(years), 12), np.nan)
    for d, v in s.items():
        n = clim.loc[d.month]
        if n >= 5:  # months with a tiny normal give meaningless percentages
            mat[years.index(d.year), d.month - 1] = 100 * (v - n) / n
    prov = store.region_provisional()
    return dumps({"region_id": rid, "source": source, "years": years, "months": list(range(1, 13)),
                  "departure_pct": mat.round(1).tolist(),
                  "normal_mm": clim.round(1).tolist(),
                  "provisional_months": [d.strftime("%Y-%m") for d in s.index
                                         if source == "imd" and bool(prov.get(d, False))],
                  "provenance": {"sources": _src_prov([source]),
                                 "method": "100 x (month total - 1991–2020 mean for that calendar "
                                           "month) / mean; blank where the normal is under 5 mm"}})


def _month_table(month: str) -> bytes:
    t = pd.Timestamp(month + "-01")
    ds = store.region_monthly()
    if t not in pd.DatetimeIndex(ds.time.values):
        raise store.SourceUnavailableError("region_monthly", f"{month} not available")
    tot = ds["pr_total"]
    base = tot.sel(time=slice(f"{BASE[0]}", f"{BASE[1]}-12"))
    clim = base.where(base.time.dt.month == t.month, drop=True).mean("time")
    cur = tot.sel(time=t)
    names = {r["id"]: r["name"] for r in store.regions()}
    rows = []
    for rid in ds.region.values:
        row: dict[str, Any] = {"region_id": str(rid), "name": names.get(str(rid), str(rid))}
        for s in ds.source.values:
            v = float(cur.sel(source=s, region=rid))
            n = float(clim.sel(source=s, region=rid))
            ok = math.isfinite(v)
            row[str(s)] = {"total_mm": v if ok else None,
                           "departure_pct": 100 * (v - n) / n if ok and n > 5 else None}
        rows.append(row)
    return dumps({"month": month, "provisional": bool(ds["provisional"].sel(time=t)),
                  "sources": [str(s) for s in ds.source.values], "rows": rows,
                  "provenance": {"sources": _src_prov([str(s) for s in ds.source.values]),
                                 "method": "region-mean monthly total; departure vs 1991–2020 "
                                           "mean of the same month; blank where normal < 5 mm"}})


@app.get("/api/month-table")
async def month_table(month: str) -> Response:
    return await cached("monthtable", {"month": month}, lambda: _month_table(month))


@app.get("/api/heatgrid/{rid}")
async def heatgrid(rid: str, source: str = "imd", start: int = 1951) -> Response:
    return await cached("heatgrid", {"rid": rid, "source": source, "start": start},
                        lambda: _heatgrid(rid, source, start))


def _daily(rid: str, year: int) -> bytes:
    _region_or_404(rid)
    import xarray as xr

    if year < CURRENT_YEAR:
        raise HTTPException(400, f"daily series is served for {CURRENT_YEAR} only")
    d = store.open_zarr("imd_2026_daily.zarr")["pr"].load()
    m = store.mask(rid).values
    w = store.weights().values
    x = d.values[:, m]
    ok = np.isfinite(x).all(axis=1)
    ww = w[m] / w[m].sum()
    vals = np.where(ok, np.nan_to_num(x) @ ww, np.nan)
    t = pd.DatetimeIndex(d.time.values)
    # daily normal: 1991–2020 mean for each calendar day, then a centred 15-day running mean
    arch = xr.open_dataset(store.derived_dir() / "region_daily_imd.nc")["pr"].sel(region=rid)
    a = arch.sel(time=slice(f"{BASE[0]}", f"{BASE[1]}")).to_series()
    a = a[~((a.index.month == 2) & (a.index.day == 29))]
    clim = a.groupby([a.index.month, a.index.day]).mean()
    ext = pd.concat([clim.iloc[-7:], clim, clim.iloc[:7]])
    sm = ext.rolling(15, center=True).mean().iloc[7:-7]
    normal = [float(sm.loc[(dd.month, min(dd.day, 28) if dd.month == 2 else dd.day)])
              for dd in t]
    return dumps({"region_id": rid, "dates": [dd.strftime("%Y-%m-%d") for dd in t],
                  "pr_mm": vals.round(2).tolist(), "normal_mm": np.round(normal, 2).tolist(),
                  "provisional": True,
                  "provenance": {
                      "sources": _src_prov(["imd"]),
                      "method": "area-weighted region mean of IMD real-time daily grids "
                                "(provisional); normal = 1991–2020 mean for each calendar day "
                                "from the IMD archive, centred 15-day running mean",
                      "extent": {"region_id": rid, "time": [t.min().strftime("%Y-%m-%d"),
                                                           t.max().strftime("%Y-%m-%d")]}}})


@app.get("/api/daily/{rid}")
async def daily(rid: str, year: int = CURRENT_YEAR) -> Response:
    return await cached("daily", {"rid": rid, "year": year}, lambda: _daily(rid, year))


@app.get("/api/boundaries")
async def boundaries_q() -> Response:
    from rainfall import boundaries

    return await cached("boundaries", {}, boundaries.geojson, "application/geo+json")


# ------------------------------------------------------------------ grids
LAYERS: dict[str, Callable[..., grid.Layer]] = {
    "season_departure": lambda source="imd", year=CURRENT_YEAR, season="JJAS", **_:
        grid.season_departure(source, int(year), season),
    "month_departure": lambda source="imd", month=f"{CURRENT_YEAR}-07", **_:
        grid.month_departure(source, month),
    "consensus": lambda year=CURRENT_YEAR, season="JJAS", **_:
        grid.consensus_layer(int(year), season),
    "gpcp_precip": lambda month=f"{CURRENT_YEAR}-07", **_: grid.gpcp_precip(month),
    "gpcp_departure": lambda month=None, year=CURRENT_YEAR, season="JJAS", **_:
        grid.gpcp_global_departure(month, None if month else int(year), season),
}


def _layer(name: str, params: dict[str, str]) -> grid.Layer:
    if name in LAYERS:
        return LAYERS[name](**params)
    if name.startswith("map:"):
        return grid.derived_map(name[4:])
    raise HTTPException(404, f"unknown layer {name}")


def _layer_meta(name: str, params: dict[str, str]) -> bytes:
    lay = _layer(name, params)
    v = lay.values[np.isfinite(lay.values)]
    src = lay.meta.get("sources") or [lay.meta.get("source", "imd")]
    return dumps({"layer": name, "params": params, "nlat": lay.values.shape[0],
                  "nlon": lay.values.shape[1], "lat0": lay.lat0, "lon0": lay.lon0,
                  "dlat": lay.dlat, "dlon": lay.dlon, **lay.meta,
                  "stats": {"n": int(v.size), "min": float(v.min()) if v.size else None,
                            "max": float(v.max()) if v.size else None,
                            "p02": float(np.percentile(v, 2)) if v.size else None,
                            "p98": float(np.percentile(v, 98)) if v.size else None},
                  "provenance": {"sources": _src_prov(src)}})


@app.get("/api/grid/{name}/meta")
async def grid_meta(name: str, request: Request) -> Response:
    p = dict(request.query_params)
    return await cached("gridmeta", {"name": name, **p}, lambda: _layer_meta(name, p))


@app.get("/api/grid/{name}.bin")
async def grid_bin(name: str, request: Request) -> Response:
    p = dict(request.query_params)
    return await cached("gridbin", {"name": name, **p},
                        lambda: grid.encode(_layer(name, p)), "application/octet-stream")


@app.get("/api/maps")
def maps() -> Response:
    import xarray as xr

    ds = xr.open_zarr(store.derived_dir() / "maps.zarr", consolidated=False)
    return jresp({"maps": sorted(str(v) for v in ds.data_vars), "layers": sorted(LAYERS)})


# ------------------------------------------------------------------ claims
@app.get("/api/claims")
def claims(region: str | None = None, kind: str | None = None) -> Response:
    return jresp({"claims": [claim_out(c) for c in ledger.claims(region, kind)]})


@app.get("/api/claims/{cid}")
def claim(cid: str) -> Response:
    return jresp(claim_out(find_claim(cid)))


def _claim_slice(cid: str) -> list[dict[str, Any]]:
    with zipfile.ZipFile(claim_bundle(cid)) as z:
        df = pd.read_csv(io.BytesIO(z.read("slice.csv")))
    return list(clean(df.to_dict(orient="records")))


@app.get("/api/claims/{cid}/data")
def claim_data(cid: str) -> Response:
    c = find_claim(cid)
    return jresp({"claim_id": c.id, "chart": c.chart, "rows": _claim_slice(cid)})


@app.get("/api/claims/{cid}/reproduce")
def claim_reproduce(cid: str) -> Response:
    p = claim_bundle(cid)
    return Response(p.read_bytes(), media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="claim-{cid}.zip"'})


# ------------------------------------------------------------------ stories
@app.get("/api/stories")
def stories() -> Response:
    return jresp({"stories": [{"id": s["id"], "region_id": s["region_id"], "title": s["title"],
                               "n_chapters": len(s["chapters"])} for s in ledger.stories()]})


@app.get("/api/stories/{sid}")
def story(sid: str) -> Response:
    s = ledger.story(sid)
    if s is None:
        raise HTTPException(404, "story not found")
    ids = set(s["title_claim_ids"]) | {i for ch in s["chapters"] for i in ch["claim_ids"]}
    cl = {i: claim_out(find_claim(i)) for i in ids}
    return jresp({**s, "claims": cl})


# ------------------------------------------------------------------ teleconnections
@app.get("/api/teleconnections/{rid}")
def teleconnections(rid: str) -> Response:
    _region_or_404(rid)
    out: dict[str, Any] = {"region_id": rid, "claims": [], "years": {}}
    for kind in ("enso_composite", "iod_composite"):
        for c in ledger.claims(rid, kind):
            out["claims"].append(claim_out(c))
            for r in _claim_slice(c.id):
                y = out["years"].setdefault(int(r["year"]), {"year": int(r["year"]),
                                                             "departure_pct": r["departure_pct"]})
                if r["phase"] and isinstance(r["phase"], str) and r["phase"] != "Neutral":
                    y["enso" if kind == "enso_composite" else "iod"] = r["phase"]
    out["years"] = sorted(out["years"].values(), key=lambda r: r["year"])
    out["maps"] = {k: f"map:composite_{k}" for k in ("elnino", "lanina", "iodpos", "iodneg")}
    return jresp(out)


# ------------------------------------------------------------------ stations
@app.get("/api/stations")
def stations() -> Response:
    p = store.derived_dir() / "stations.json"
    if not p.exists():
        raise store.SourceUnavailableError("ghcn", "station check not built")
    sc = ledger.claims("india", "station_check")
    return jresp({**json.loads(p.read_text()),
                  "claim": claim_out(sc[0]) if sc else None})


# ------------------------------------------------------------------ consensus + location
@app.get("/api/consensus")
def consensus_q(region: str | None = None, bbox: str | None = None,
                year: int = CURRENT_YEAR) -> Response:
    if region:
        cl = ledger.claims(region, "season_consensus")
        if not cl:
            raise store.SourceUnavailableError("consensus", "fewer than two sources here")
        return jresp(claim_out(cl[0]))
    if bbox:
        try:
            b = tuple(float(x) for x in bbox.split(","))
            assert len(b) == 4 and b[0] < b[2] and b[1] < b[3]
        except (ValueError, AssertionError):
            raise HTTPException(400, "bbox = minlon,minlat,maxlon,maxlat") from None
        c = location.build_bbox_consensus((b[0], b[1], b[2], b[3]), year)
        if c is None:
            raise store.SourceUnavailableError("consensus",
                                               "fewer than two sources cover this box")
        return jresp(claim_out(c))
    raise HTTPException(400, "give region or bbox")


@app.get("/api/location")
async def location_q(lat: float = Query(ge=-90, le=90),
                     lon: float = Query(ge=-180, le=180)) -> Response:
    if location.in_india(lat, lon):
        import anyio

        k = cache.key("location", {"lat": round(lat, 3), "lon": round(lon, 3)}, data_version())
        hit = await cache.get(k)
        if hit is None:
            res = await anyio.to_thread.run_sync(location.build, lat, lon)
            res["claims"] = [claim_out(Claim.model_validate(c)) for c in res["claims"]]
            hit = dumps({"status": "complete", "result": res})
            await cache.set(k, hit)
        return Response(hit, media_type="application/json")
    jid = await jobs.submit_location(lat, lon)
    return jresp({"status": "queued", "job_id": jid,
                  "note": "Outside the IMD grid: fetching MERRA-2 daily (NASA POWER) and "
                          "using GPCP v2.3; poll /api/jobs/{job_id}"}, status=202)


@app.get("/api/jobs/{jid}")
async def job(jid: str) -> Response:
    st = await jobs.status(jid)
    if st is None:
        raise HTTPException(404, "job not found")
    if st.get("status") == "complete":
        res = dict(st["result"])
        res["claims"] = [claim_out(Claim.model_validate(c)) for c in res["claims"]]
        st = {"status": "complete", "result": res}
    if st.get("status") == "failed":
        return jresp({**st, "error_kind": "source_unavailable",
                      "message": "Source unavailable"}, status=503)
    return jresp(st)

