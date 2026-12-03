"""The Claim object: every number and sentence the app shows is one of these."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from typing import Any

from pydantic import BaseModel, Field

NAMESPACE = uuid.UUID("6f1c2b9e-5d0a-4f43-9a3e-6a7b8c9d0e1f")


class SourceRef(BaseModel):
    source_id: str
    dataset: str
    version: str
    doi_or_url: str
    accessed: str
    provisional: bool = False


class Method(BaseModel):
    name: str
    params: dict[str, Any] = Field(default_factory=dict)
    alpha: float | None = None
    p_value: float | None = None
    ci: list[float] | None = None
    references: list[str] = Field(default_factory=list)


class AgreementInfo(BaseModel):
    score: float | None
    label: str
    sources_compared: list[str]
    sign_agreement: str
    components: dict[str, Any] = Field(default_factory=dict)
    version: str = "agreement_v1"


class Extent(BaseModel):
    region_id: str
    region_name: str
    bbox: list[float]
    time: list[str]
    season: str | None = None
    point: list[float] | None = None


class Reproduce(BaseModel):
    query_hash: str
    script_path: str


class Claim(BaseModel):
    id: str
    kind: str
    region_id: str
    statement_template: str
    values: dict[str, Any]
    formats: dict[str, str] = Field(default_factory=dict)
    unit: str
    method: Method
    sources: list[SourceRef]
    agreement: AgreementInfo | None = None
    extent: Extent
    reproduce: Reproduce
    computed_at: str
    code_version: str
    provisional: bool = False
    caveats: list[str] = Field(default_factory=list)
    notability: float = 0.0
    chart: dict[str, Any] = Field(default_factory=dict)

    def formatted(self) -> dict[str, str]:
        out = {}
        for k, v in self.values.items():
            f = self.formats.get(k)
            out[k] = f.format(v) if f and v is not None else str(v)
        return out

    def render(self) -> str:
        return self.statement_template.format(**self.formatted())


def query_hash(kind: str, region_id: str, params: dict[str, Any], sources: list[str],
               code_version: str) -> str:
    payload = json.dumps({"kind": kind, "region": region_id, "params": params,
                          "sources": sorted(sources), "code": code_version.split("+")[0]},
                         sort_keys=True, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def claim_id(qhash: str) -> str:
    return str(uuid.uuid5(NAMESPACE, qhash))


# ------------------------------------------------------------------ number validator
_NUM = re.compile(r"(?<![\w.])[-+−]?\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> list[str]:
    return [_norm(m.group(0)) for m in _NUM.finditer(text)]


def _norm(s: str) -> str:
    s = s.replace("−", "-").replace(",", "").lstrip("+")
    try:
        f = float(s)
    except ValueError:
        return s
    return f"{f:.6g}"


def allowed_numbers(claims: list[Claim]) -> set[str]:
    allowed: set[str] = set()
    for c in claims:
        for v in c.formatted().values():
            allowed.update(numbers_in(v))
    return allowed


def validate_text(text: str, claims: list[Claim]) -> list[str]:
    """Numbers in ``text`` that are not values of ``claims`` (empty list = valid)."""
    allowed = allowed_numbers(claims)
    return [n for n in numbers_in(text) if n not in allowed]


def template_has_literal_numbers(template: str) -> bool:
    stripped = re.sub(r"\{[^}]*\}", "", template)
    return bool(re.search(r"\d", stripped))
