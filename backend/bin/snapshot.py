"""Save every API response the frontend can request into a static snapshot (GitHub Pages).

    python bin/snapshot.py OUT_DIR [--api http://127.0.0.1:8000]

Each URL (exactly as the frontend's apiUrl builds it: params sorted) is saved at
OUT_DIR/snap/<snapKey(url)>. Non-200 answers are saved as {"__status": code, ...body},
so "Source unavailable" stays honest in the snapshot. Nothing is computed here: every
file is a byte-for-byte API response (or the API's own reproduce zip).
"""

from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlencode

import requests

ROOT = Path(__file__).resolve().parents[2]


def snap_key(url: str) -> str:
    def h(seed: int) -> str:
        x = seed
        for ch in url:
            x = ((x ^ ord(ch)) * 16777619) & 0xFFFFFFFF
        return f"{x:08x}"

    return h(2166136261) + h(3735928559)


def js_str(v: object) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def url(path: str, **params: object) -> str:
    q = urlencode([(k, js_str(params[k])) for k in sorted(params) if params[k] is not None])
    return f"/api{path}" + (f"?{q}" if q else "")


def months(a: str, b: str) -> list[str]:
    y, m = map(int, a.split("-"))
    y1, m1 = map(int, b.split("-"))
    out = []
    while (y, m) <= (y1, m1):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    out = Path(a.out) / "snap"
    out.mkdir(parents=True, exist_ok=True)
    api = a.api.rstrip("/")
    s = requests.Session()

    def get(u: str) -> requests.Response:
        return s.get(api + u, timeout=600)

    def save(u: str, suffix: str = "") -> requests.Response:
        r = get(u)
        dest = out / (snap_key(u) + suffix)
        if r.status_code == 200:
            dest.write_bytes(r.content)
        else:
            try:
                body = r.json()
            except ValueError:
                body = {"detail": r.text[:200]}
            if not isinstance(body, dict):
                body = {"detail": body}
            dest.write_text(json.dumps({"__status": r.status_code, **body}))
        return r

    tl = get(url("/timeline")).json()
    regions = [r["id"] for r in get(url("/regions")).json()["regions"]]
    maps = get("/api/maps").json()["maps"]
    year = tl["current_year"]
    src = tl["sources"]

    urls: list[str] = [url(p) for p in ("/health", "/sources", "/categories", "/methods",
                                        "/validation", "/timeline", "/regions", "/boundaries")]
    for r in regions:
        urls += [url(f"/dashboard/{r}"), url(f"/daily/{r}"), url(f"/heatgrid/{r}", start=1951),
                 url(f"/stories/{r}-monsoon")]

    claims = get("/api/claims").json()["claims"]
    kinds = sorted({c["kind"] for c in claims})
    urls += [url("/claims", kind=k) for k in kinds]

    grids: list[tuple[str, dict[str, object]]] = []
    grids += [("season_departure", {"source": x, "year": year})
              for x in ("imd", "chirps_v3", "merra2")]
    grids += [("consensus", {"year": year})]
    grids += [(f"map:{m}", {}) for m in maps]
    grids += [("gpcp_precip", {"month": src["gpcp"]["last"]})]
    for x, meta in src.items():
        grids += [("month_departure", {"source": x, "month": m})
                  for m in months(meta["first"], meta["last"])]
    for name, prm in grids:
        urls += [url(f"/grid/{name}.bin", **prm), url(f"/grid/{name}/meta", **prm)]
    urls += [url("/month-table", month=m) for m in months(src["imd"]["first"], src["imd"]["last"])]

    # location presets (parsed from the component, so the list cannot drift)
    loc_src = (ROOT / "frontend/src/components/location/Location.tsx").read_text()
    presets = re.findall(r"lat:\s*(-?[\d.]+),\s*lon:\s*(-?[\d.]+)", loc_src)
    claim_ids = {c["id"] for c in claims}
    for la, lo in presets:
        u = url("/location", lat=la, lon=lo)
        j = get(u).json()
        if j.get("status") != "complete" and j.get("job_id"):
            for _ in range(200):
                jj = get(f"/api/jobs/{j['job_id']}").json()
                if jj.get("status") in ("complete", "failed"):
                    break
                time.sleep(1.5)
            j = ({"status": "complete", "result": jj["result"]} if jj.get("status") == "complete"
                 else {"__status": 503, "source": "location", "reason": str(jj.get("error"))})
        (out / snap_key(u)).write_text(json.dumps(j))
        for c in (j.get("result") or {}).get("claims", []):
            claim_ids.add(c["id"])
        print("location", la, lo, j.get("status", j.get("__status")))

    for cid in sorted(claim_ids):
        urls += [url(f"/claims/{cid}"), url(f"/claims/{cid}/data")]

    print(f"saving {len(urls)} responses + {len(claim_ids)} reproduce zips")
    t0 = time.time()
    with ThreadPoolExecutor(12) as ex:
        bad = [u for u, r in zip(urls, ex.map(save, urls), strict=True)
               if r.status_code not in (200, 503)]
        list(ex.map(lambda c: save(url(f"/claims/{c}/reproduce"), ".zip"), sorted(claim_ids)))
    print(f"done in {time.time() - t0:.0f}s; non-200/503: {len(bad)}", bad[:10])


if __name__ == "__main__":
    main()
