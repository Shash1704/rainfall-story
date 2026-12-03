"""The Claim Ledger: DuckDB tables for claims, stories, sources and regions.

DuckDB is opened read-only by the API and read-write only by precompute.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import duckdb

from rainfall import config, provenance, store
from rainfall.claims.model import Claim
from rainfall.sources import REGISTRY


def db_path() -> Path:
    return Path(os.environ.get("DUCKDB_PATH", config.DATA_DIR / "ledger.duckdb"))


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    p = db_path()
    if read_only and not p.exists():
        raise FileNotFoundError(f"{p} missing: run make precompute")
    return duckdb.connect(str(p), read_only=read_only)


def write_claims(claims: list[Claim]) -> None:
    with connect(read_only=False) as con:
        con.execute("DROP TABLE IF EXISTS claims")
        con.execute("""CREATE TABLE claims (id VARCHAR PRIMARY KEY, kind VARCHAR,
                       region_id VARCHAR, notability DOUBLE, provisional BOOLEAN,
                       statement VARCHAR, body JSON)""")
        con.executemany("INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [(c.id, c.kind, c.region_id, c.notability, c.provisional, c.render(),
                          c.model_dump_json()) for c in claims])


def write_stories(stories: list[dict[str, Any]]) -> None:
    with connect(read_only=False) as con:
        con.execute("DROP TABLE IF EXISTS stories")
        con.execute("CREATE TABLE stories (id VARCHAR PRIMARY KEY, region_id VARCHAR, body JSON)")
        con.executemany("INSERT INTO stories VALUES (?, ?, ?)",
                        [(s["id"], s["region_id"], json.dumps(s)) for s in stories])


def write_reference_tables() -> None:
    with connect(read_only=False) as con:
        con.execute("DROP TABLE IF EXISTS sources")
        con.execute("CREATE TABLE sources (id VARCHAR PRIMARY KEY, body JSON)")
        con.executemany("INSERT INTO sources VALUES (?, ?)",
                        [(k, v.model_dump_json()) for k, v in REGISTRY.items()])
        con.execute("DROP TABLE IF EXISTS regions")
        con.execute("CREATE TABLE regions (id VARCHAR PRIMARY KEY, body JSON)")
        con.executemany("INSERT INTO regions VALUES (?, ?)",
                        [(r["id"], json.dumps(r)) for r in store.regions()])
        con.execute("DROP TABLE IF EXISTS build")
        con.execute("CREATE TABLE build (key VARCHAR, value VARCHAR)")
        from rainfall.harmonise.build import code_version

        con.executemany("INSERT INTO build VALUES (?, ?)",
                        [("built_at", provenance.utc_now()), ("code_version", code_version())])


def data_version() -> str:
    with connect() as con:
        row = con.execute("SELECT value FROM build WHERE key='built_at'").fetchone()
    return str(row[0]) if row else "unknown"


def get_claim(cid: str) -> Claim | None:
    with connect() as con:
        row = con.execute("SELECT body FROM claims WHERE id = ?", [cid]).fetchone()
    return Claim.model_validate_json(row[0]) if row else None


def claims(region_id: str | None = None, kind: str | None = None) -> list[Claim]:
    q, args = "SELECT body FROM claims WHERE 1=1", []
    if region_id:
        q += " AND region_id = ?"
        args.append(region_id)
    if kind:
        q += " AND kind = ?"
        args.append(kind)
    q += " ORDER BY notability DESC"
    with connect() as con:
        rows = con.execute(q, args).fetchall()
    return [Claim.model_validate_json(r[0]) for r in rows]


def stories(region_id: str | None = None) -> list[dict[str, Any]]:
    q, args = "SELECT body FROM stories", []
    if region_id:
        q += " WHERE region_id = ?"
        args.append(region_id)
    with connect() as con:
        return [json.loads(r[0]) for r in con.execute(q, args).fetchall()]


def story(sid: str) -> dict[str, Any] | None:
    with connect() as con:
        row = con.execute("SELECT body FROM stories WHERE id = ?", [sid]).fetchone()
    return json.loads(row[0]) if row else None
