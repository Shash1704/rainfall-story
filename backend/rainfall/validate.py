"""Compare our IMD-grid All-India series with figures IMD itself published.

Every published figure is parsed at run time from an IMD PDF that this module downloads
(with a manifest entry and SHA-256), so nothing in here is typed in by hand. Writes
docs/VALIDATION.md and data/derived/validation.json.

What is compared, and why it should not match exactly: IMD's all-India numbers are
area-weighted means of meteorological-subdivision rainfall from its station network
(real-time network for the current year); ours are means of the 0.25° IMD gridded
product over the Natural Earth (India point of view) land mask. Small differences are
expected; the tolerances below say how small.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rainfall import config, store
from rainfall.ingest import files

SEASON_TOL_PCT = 3.0  # seasonal total: |ours − IMD| / IMD
MONTH_TOL_PCT = 6.0  # single months are noisier (fewer days, network differences)
NUM = r"(\d+(?:\.\d+)?)"
MONTHS = ["June", "July", "August", "September"]


@dataclass(frozen=True)
class Doc:
    key: str
    title: str
    year: int | None
    remote: files.RemoteFile


def _doc(key: str, title: str, year: int | None, url: str) -> Doc:
    return Doc(key, title, year, files.RemoteFile(
        "imd_reference", f"IMD: {title}", "published PDF", url,
        f"raw/reference/imd/{key}.pdf", "Reference figures for validation only."))


DOCS = [
    _doc("lpa_1971_2020", "Press release, 14 April 2022: updated rainfall normals (1971–2020)",
         None, "https://internal.imd.gov.in/press_release/20220414_pr_1572.pdf"),
    _doc("eos_2023", "End of Season Report: Southwest Monsoon 2023", 2023,
         "https://internal.imd.gov.in/press_release/20230930_pr_2553.pdf"),
    _doc("eos_2024", "Salient Features of the 2024 Southwest Monsoon Season", 2024,
         "https://internal.imd.gov.in/press_release/20241001_pr_3310.pdf"),
    _doc("eos_2025", "Salient Features of the 2025 Southwest Monsoon Season (final)", 2025,
         "https://mausam.imd.gov.in/Forecast/marquee_data/"
         "Salient%20Features%20of%20the%20MONSOON%202025%20_Final.pdf"),
    _doc("eos_2026", "Salient Features of the 2026 Southwest Monsoon Season (30 Sep)", 2026,
         "https://mausam.imd.gov.in/Forecast/marquee_data/"
         "Salient_Features_SW_MONSOON%20_2026_30_sep.pdf"),
]


@dataclass
class Check:
    id: str
    what: str
    published: float
    ours: float
    units: str
    tolerance_pct: float | None
    document: str
    url: str
    quote: str
    provisional: bool = False
    diff: float = field(init=False)
    diff_pct: float = field(init=False)
    status: str = field(init=False)

    def __post_init__(self) -> None:
        self.diff = self.ours - self.published
        self.diff_pct = 100 * self.diff / self.published if self.published else float("nan")
        if self.tolerance_pct is None:
            self.status = "info"
        else:
            self.status = "pass" if abs(self.diff_pct) <= self.tolerance_pct else "fail"


def pdf_text(path: Path) -> str:
    from pypdf import PdfReader

    txt = "\n".join(p.extract_text() or "" for p in PdfReader(str(path)).pages)
    return re.sub(r"[ \t ]+", " ", txt)


def _find(pattern: str, text: str, what: str) -> re.Match[str]:
    m = re.search(pattern, text, flags=re.S | re.I)
    if not m:
        raise ValueError(f"could not find {what} in the IMD document (pattern {pattern!r})")
    return m


def parse_lpa(text: str) -> dict[str, Any]:
    """Seasonal LPA and the 1971–2020 monthly normals (Table 1(a), right-hand columns)."""
    m = _find(r"\(June-September\)\s*is\s*" + NUM + r"\s*mm", text, "JJAS LPA")
    out: dict[str, Any] = {"jjas": float(m.group(1)), "jjas_quote": " ".join(m.group(0).split())}
    for mon in MONTHS:
        r = _find(rf"\n\s*{mon}\s+" + r"\s+".join([NUM] * 6), text, f"{mon} normal row")
        out[mon] = float(r.group(4))
        out[mon + "_quote"] = " ".join(r.group(0).split())
    return out


def parse_season(text: str) -> dict[str, Any]:
    """'All India <LPA> <actual> <% of LPA>' and the monthly rows of an IMD season report."""
    m = _find(r"All India\s+" + NUM + r"\s+" + NUM + r"\s+" + NUM, text, "All India row")
    out: dict[str, Any] = {"lpa": float(m.group(1)), "actual": float(m.group(2)),
                           "pct": float(m.group(3)), "quote": " ".join(m.group(0).split())}
    anchor = _find(r"Monthly\s*&\s*second half", text, "monthly table").end()
    for mon in MONTHS:
        r = _find(rf"\n\s*{mon}\s+" + NUM + r"\s+" + NUM + r"\s+" + NUM, text[anchor:],
                  f"{mon} row")
        out[mon] = float(r.group(2))
        out[mon + "_quote"] = " ".join(r.group(0).split())
    rk = re.search(r"(\d+)\s*(?:st|nd|rd|th)\s+(highest|lowest)\s+since\s+1901", text)
    if rk:
        out["rank"] = (int(rk.group(1)), rk.group(2), " ".join(rk.group(0).split()))
    return out


def _ours() -> tuple[Any, Any, Any]:
    s = store.region_series("imd", "india")
    prov = store.region_provisional()
    jj = s[s.index.month.isin([6, 7, 8, 9])]
    season = jj.groupby(jj.index.year).sum()
    nmon = jj.groupby(jj.index.year).count()
    season = season[nmon == 4]
    return s, season, prov


def run(out_md: Path | None = None, out_json: Path | None = None) -> dict[str, Any]:
    out_md = out_md or config.REPO_ROOT / "docs" / "VALIDATION.md"
    out_json = out_json or config.DATA_DIR / "derived" / "validation.json"
    s, season, prov = _ours()
    checks: list[Check] = []
    docs_out = []
    for d in DOCS:
        e = files.ensure(d.remote)
        text = pdf_text(config.DATA_DIR / d.remote.rel)
        docs_out.append({"key": d.key, "title": d.title, "url": d.remote.url,
                         "sha256": e.sha256, "accessed": e.accessed})
        if d.year is None:
            lpa = parse_lpa(text)
            base = season.loc[1971:2020]
            checks.append(Check("lpa_jjas", "All-India JJAS normal, 1971–2020 mean", lpa["jjas"],
                                float(base.mean()), "mm", SEASON_TOL_PCT, d.title, d.remote.url,
                                lpa["jjas_quote"]))
            mon = s[s.index.year.isin(range(1971, 2021))]
            mm = mon.groupby(mon.index.month).mean()
            for i, name in enumerate(MONTHS, start=6):
                checks.append(Check(f"lpa_{name.lower()}", f"All-India {name} normal, 1971–2020",
                                    lpa[name], float(mm.loc[i]), "mm", MONTH_TOL_PCT, d.title,
                                    d.remote.url, lpa[name + "_quote"]))
            continue
        y = d.year
        r = parse_season(text)
        if y not in season.index:
            continue
        is_prov = bool(prov.loc[f"{y}-06":f"{y}-09"].any())
        checks.append(Check(f"jjas_{y}", f"All-India JJAS {y} total", r["actual"],
                            float(season.loc[y]), "mm", SEASON_TOL_PCT, d.title, d.remote.url,
                            r["quote"], is_prov))
        for i, name in enumerate(MONTHS, start=6):
            t = f"{y}-{i:02d}-01"
            checks.append(Check(f"{name.lower()[:3]}_{y}", f"All-India {name} {y}", r[name],
                                float(s.loc[t]), "mm", MONTH_TOL_PCT, d.title, d.remote.url,
                                r[name + "_quote"], is_prov))
        if "rank" in r:
            n, kind, quote = r["rank"]
            upto = season.loc[1901:y]
            ours_rank = int((upto > season.loc[y]).sum() + 1 if kind == "highest"
                            else (upto < season.loc[y]).sum() + 1)
            checks.append(Check(f"rank_{y}", f"Rank of {y} JJAS since 1901 ({kind})", float(n),
                                float(ours_rank), "rank", None, d.title, d.remote.url, quote,
                                is_prov))
    res = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "ours": {"dataset": ("IMD gridded rainfall 0.25° (Pai et al. 2014), with IMD "
                             "real-time grids for the current year"),
                 "region": "All India (Natural Earth, India POV)",
                 "method": "area-weighted mean of grid cells inside the region mask"},
        "tolerances_pct": {"season": SEASON_TOL_PCT, "month": MONTH_TOL_PCT},
        "documents": docs_out,
        "checks": [asdict(c) for c in checks],
        "summary": {k: sum(c.status == k for c in checks) for k in ("pass", "fail", "info")},
    }
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(res, indent=1))
    out_md.write_text(render_md(res))
    return res


def _f(v: float, unit: str) -> str:
    return f"{v:.0f}" if unit == "rank" else f"{v:.1f}"


def render_md(res: dict[str, Any]) -> str:
    sm = res["summary"]
    lines = [
        "# Validation against IMD's published figures",
        "",
        f"Generated by `rainfall validate` at {res['generated_at']}. "
        f"Result: **{sm['pass']} pass, {sm['fail']} fail**, {sm['info']} informational.",
        "",
        "Every *published* number below was parsed from the IMD PDF named in its row. "
        "The command downloads each PDF, records it with its SHA-256 in "
        "`data/manifests/imd_reference.jsonl`, and extracts the figure, so the published "
        "numbers are never typed in by hand. "
        f"*Ours* is the {res['ours']['dataset']}, {res['ours']['method']} "
        f"({res['ours']['region']}).",
        "",
        "Why they differ at all: IMD's all-India figures are area-weighted means of "
        "meteorological-subdivision rainfall from its station network (the real-time network "
        "for the current season), while ours average the 0.25° gridded product over our own "
        "India mask. Tolerances: seasonal totals within "
        f"±{res['tolerances_pct']['season']:.0f}%, single months within "
        f"±{res['tolerances_pct']['month']:.0f}%. Ranks are shown for information only: "
        "years a few millimetres apart can swap places.",
        "",
        "| Check | IMD published | Ours | Difference | Status | IMD text |",
        "|---|---:|---:|---:|---|---|",
    ]
    for c in res["checks"]:
        badge = " (provisional)" if c["provisional"] else ""
        diff = (f"{c['diff']:+.0f}" if c["units"] == "rank"
                else f"{c['diff']:+.1f} mm ({c['diff_pct']:+.1f}%)")
        lines.append(
            f"| {c['what']}{badge} | {_f(c['published'], c['units'])} | "
            f"{_f(c['ours'], c['units'])} | {diff} | {c['status']} | "
            f"“{c['quote']}” ([source]({c['url']})) |")
    fails = [c for c in res["checks"] if c["status"] == "fail"]
    if fails:
        lines += ["", "**Outside tolerance:** " + "; ".join(
            f"{c['what']}{' (provisional)' if c['provisional'] else ''}: ours "
            f"{c['diff_pct']:+.1f}% against IMD" for c in fails) + ". "
            "Provisional rows use IMD's real-time grids, which are built from fewer stations "
            "than IMD's end-of-season figures."]
    lines += ["", "## Documents", ""]
    for d in res["documents"]:
        lines.append(f"- {d['title']}: <{d['url']}> · sha256 `{d['sha256'][:16]}…` · "
                     f"accessed {d['accessed'][:10]}")
    lines += [
        "",
        "## Reading this",
        "",
        "- The 2026 row compares IMD's end-of-season figures with our grid built from IMD's "
        "real-time daily grids, which IMD itself labels provisional; the final 2026 archive "
        "grid is not published yet.",
        "- A failing row is reported, not hidden, and the tolerance is not widened to make it "
        "pass. Re-run with `make validate`.",
        "",
    ]
    return "\n".join(lines)
