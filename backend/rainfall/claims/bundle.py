"""Reproduce bundles: data/reproduce/<claim id>.zip

Contents: claim.json, slice.csv, mask.csv (region cells + area weights + per-source
footprints, when the claim is a region mean), raw_pointer.json (raw files with
URLs, request parameters and SHA-256), reproduce.py (standalone), README.txt.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING

from rainfall import config
from rainfall.sources import REGISTRY

if TYPE_CHECKING:
    from rainfall.claims.build import Built

TEMPLATE = Path(__file__).with_name("reproduce_template.py")


def reproduce_dir() -> Path:
    p = config.DATA_DIR / "reproduce"
    p.mkdir(parents=True, exist_ok=True)
    return p


def bundle_path(claim_id: str) -> Path:
    return reproduce_dir() / f"{claim_id}.zip"


def _readme(b: Built) -> str:
    c = b.claim
    lines = [
        f"Claim {c.id} — {c.kind} — {c.extent.region_name}",
        "",
        "Statement:",
        f"  {c.render()}",
        "",
        "Method: " + c.method.name + " " + json.dumps(c.method.params, default=str),
        "",
        "Recompute:  python reproduce.py            (from slice.csv)",
        "            python reproduce.py --from-raw (IMD seasonal claims: rebuild slice from raw)",
        "",
        "Sources and licences:",
    ]
    for s in c.sources:
        info = REGISTRY.get(s.source_id)
        lines.append(f"  - {s.dataset} ({s.version}); {s.doi_or_url}; accessed {s.accessed}"
                     + (" [PROVISIONAL]" if s.provisional else ""))
        if info:
            lines.append(f"    citation: {info.citation}")
            lines.append(f"    licence: {info.licence}")
    if c.caveats:
        lines += ["", "Caveats:"] + [f"  - {x}" for x in c.caveats]
    lines += ["", f"Computed {c.computed_at} with code version {c.code_version}."]
    return "\n".join(lines) + "\n"


def make_zip(b: Built) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("claim.json", b.claim.model_dump_json(indent=2))
        z.writestr("slice.csv", b.slice.to_csv(index=False))
        if b.mask is not None:
            z.writestr("mask.csv", b.mask.to_csv(index=False))
        z.writestr("raw_pointer.json", json.dumps(b.raw, indent=1))
        z.writestr("reproduce.py", TEMPLATE.read_text())
        z.writestr("README.txt", _readme(b))
    return buf.getvalue()


def write_all(built: list[Built]) -> None:
    d = reproduce_dir()
    for old in d.glob("*.zip"):
        old.unlink()
    for b in built:
        bundle_path(b.claim.id).write_bytes(make_zip(b))
