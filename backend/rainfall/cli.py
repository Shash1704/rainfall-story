"""Command line: ``python -m rainfall <command>`` (or the ``rainfall`` script)."""

from __future__ import annotations

import argparse
import logging
import sys

from rainfall import config, provenance


def _months(start: str, end: str) -> list[tuple[int, int]]:
    y0, m0 = map(int, start.split("-"))
    y1, m1 = map(int, end.split("-"))
    out = []
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="rainfall")
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("ingest", help="download raw data with provenance")
    i.add_argument("source", choices=["imd", "chirps"])
    i.add_argument("--start", required=True, help="YYYY (imd) or YYYY-MM (chirps)")
    i.add_argument("--end", required=True)
    i.add_argument("--workers", type=int, default=2)
    i.add_argument("--force", action="store_true")

    h = sub.add_parser("harmonise", help="build Zarr stores on the common grid")
    h.add_argument("source", choices=["imd", "chirps"])
    h.add_argument("--start", required=True)
    h.add_argument("--end", required=True)

    pc = sub.add_parser("precompute", help="build derived products, claims and stories")
    pc.add_argument("--only", choices=["pipeline", "claims"], default=None)

    sub.add_parser("ingest-extra", help="indices, boundaries, GPCP, MERRA-2, IMD 2026, GHCN")

    sub.add_parser("basemap", help="rebuild the globe textures from Natural Earth relief")

    sub.add_parser("validate", help="compare with IMD's published all-India figures")

    v = sub.add_parser("verify", help="re-check checksums of all raw files in the manifests")
    v.add_argument(
        "source", choices=["imd", "chirps_v3", "merra2_power", "oni", "dmi", "gpcp", "ghcn",
                           "naturalearth"]
    )

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if a.cmd == "ingest" and a.source == "imd":
        from rainfall.ingest import imd

        years = list(range(int(a.start), int(a.end) + 1))
        got = imd.download_years(years, workers=a.workers, force=a.force)
        missing = sorted(set(years) - set(got))
        print(f"IMD: {len(got)} years present; not published: {missing or 'none'}")
    elif a.cmd == "ingest" and a.source == "chirps":
        from rainfall.ingest import chirps

        wanted = _months(a.start, a.end)
        avail = set(chirps.available_months())
        todo = [ym for ym in wanted if ym in avail]
        if len(todo) < len(wanted):
            print(f"CHIRPS: {len(wanted) - len(todo)} requested months not published yet")
        fetched, failed = chirps.fetch_months(todo, workers=a.workers, force=a.force)
        print(f"CHIRPS: {len(fetched)} months present; {len(failed)} failed")
        for (y, m), err in sorted(failed.items()):
            print(f"  FAILED {y}-{m:02d}: {err}")
        return 1 if failed else 0
    elif a.cmd == "harmonise" and a.source == "imd":
        from rainfall.harmonise import build

        p1 = build.build_imd_daily(list(range(int(a.start), int(a.end) + 1)))
        p2 = build.build_imd_monthly(p1)
        print(f"wrote {p1} and {p2}")
    elif a.cmd == "harmonise" and a.source == "chirps":
        from rainfall.harmonise import build

        print(f"wrote {build.build_chirps_monthly(_months(a.start, a.end))}")
    elif a.cmd == "precompute":
        if a.only in (None, "pipeline"):
            from rainfall import pipeline

            pipeline.run_all()
        if a.only in (None, "claims"):
            from rainfall.claims import build as claims_build

            n = claims_build.run_all()
            print(f"claims + stories built: {n}")
    elif a.cmd == "ingest-extra":
        from datetime import date, timedelta

        from rainfall.ingest import files, imd, power

        files.fetch_all(stations=True)
        power.fetch_region((66.0, 6.0, 101.0, 39.0), 1981, 2025)
        start, end = date(2026, 1, 1), date.today() - timedelta(days=2)
        d = start
        while d <= end:
            imd.download_realtime_day(d)
            d += timedelta(days=1)
    elif a.cmd == "basemap":
        from rainfall import basemap
        from rainfall.ingest import files as f

        f.ensure(f.NE_HYP_RELIEF)
        print("wrote", ", ".join(str(x) for x in basemap.build()))
    elif a.cmd == "validate":
        from rainfall import validate

        res = validate.run()
        sm = res["summary"]
        print(f"validation: {sm['pass']} pass, {sm['fail']} fail, {sm['info']} info")
        for c in res["checks"]:
            print(f"  {c['status']:4} {c['what']}: IMD {c['published']} ours {c['ours']:.1f}")
        return 1 if sm["fail"] else 0
    elif a.cmd == "verify":
        entries = provenance.load(a.source)
        bad = [k for k, e in entries.items() if not provenance.verify(e, config.DATA_DIR)]
        print(f"{a.source}: {len(entries) - len(bad)}/{len(entries)} files verified")
        for k in bad:
            print("  MISMATCH", k)
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
