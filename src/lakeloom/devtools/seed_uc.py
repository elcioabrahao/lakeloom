"""Register Delta tables in Unity Catalog OSS as EXTERNAL DELTA tables (FR-SRC-02, FR-BEN-05).

A :class:`UCSeedManifest` names one catalog, one schema, the tables (as connector
descriptions) and the storage root; :func:`seed_unity_catalog` creates the catalog and
schema if needed, then deletes and recreates each table, so re-runs are idempotent. Each
table's ``storage_location`` is ``<storage_root>/<table>``.

UC OSS v0.7.0 has no tag or constraint API, so tags, owners and keys travel as table
``properties`` (ADR 0008): ``lakeloom.tags``, ``lakeloom.owners``, ``lakeloom.primaryKey``,
``lakeloom.foreignKey.<column>`` and ``lakeloom.columnTags.<column>``.
"""

import json
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from lakeloom.sources.models import ColumnInfo, TableDescription

__all__ = [
    "API",
    "UCSeedManifest",
    "seed_unity_catalog",
    "uc_column",
    "uc_table_payload",
    "wait_for_uc",
]

API = "/api/2.1/unity-catalog"

# Spark type text -> (UC ColumnTypeName, Delta JSON type)
_TYPES = {
    "bigint": ("LONG", "long"),
    "int": ("INT", "integer"),
    "smallint": ("SHORT", "short"),
    "tinyint": ("BYTE", "byte"),
    "string": ("STRING", "string"),
    "boolean": ("BOOLEAN", "boolean"),
    "double": ("DOUBLE", "double"),
    "float": ("FLOAT", "float"),
    "date": ("DATE", "date"),
    "timestamp": ("TIMESTAMP", "timestamp"),
    "timestamp_ntz": ("TIMESTAMP_NTZ", "timestamp_ntz"),
    "binary": ("BINARY", "binary"),
}


@dataclass(frozen=True)
class UCSeedManifest:
    """What to register: one catalog and schema, its tables, and where their data lives."""

    catalog: str
    schema: str
    tables: Sequence[TableDescription]
    storage_root: str
    catalog_comment: str | None = None

    def storage_location(self, table: str) -> str:
        return f"{self.storage_root.rstrip('/')}/{table}"


def uc_column(column: ColumnInfo, partition_columns: list[str]) -> dict[str, Any]:
    """Map a connector column onto a UC ``ColumnInfo``."""
    spark = column.data_type.lower()
    out: dict[str, Any] = {
        "name": column.name,
        "type_text": column.data_type,
        "position": column.position,
        "nullable": column.nullable,
        "partition_index": (
            partition_columns.index(column.name) if column.name in partition_columns else None
        ),
    }
    decimal = re.fullmatch(r"decimal\((\d+),\s*(\d+)\)", spark)
    if decimal:
        type_name, json_type = "DECIMAL", spark.replace(" ", "")
        out.update(type_precision=int(decimal[1]), type_scale=int(decimal[2]))
    else:
        type_name, json_type = _TYPES.get(spark, ("STRING", "string"))
    out["type_name"] = type_name
    out["type_json"] = json.dumps(
        {"name": column.name, "type": json_type, "nullable": column.nullable, "metadata": {}}
    )
    if column.comment is not None:
        out["comment"] = column.comment.text
    return out


def uc_table_payload(desc: TableDescription, manifest: UCSeedManifest) -> dict[str, Any]:
    """The ``POST /tables`` body for one table of ``manifest``."""
    properties: dict[str, str] = dict(desc.properties)
    if desc.tags:
        properties["lakeloom.tags"] = ",".join(desc.tags)
    if desc.owners:
        properties["lakeloom.owners"] = ",".join(desc.owners)
    for constraint in desc.constraints:
        if constraint.kind == "primary_key":
            properties["lakeloom.primaryKey"] = ",".join(constraint.columns)
        elif constraint.ref_table is not None:
            target = f"{constraint.ref_table.schema_}.{constraint.ref_table.name}"
            properties[f"lakeloom.foreignKey.{constraint.columns[0]}"] = (
                f"{target}.{constraint.ref_columns[0]}"
            )
    for column in desc.columns:
        if column.tags:
            properties[f"lakeloom.columnTags.{column.name}"] = ",".join(column.tags)
    payload: dict[str, Any] = {
        "name": desc.ref.name,
        "catalog_name": manifest.catalog,
        "schema_name": manifest.schema,
        "table_type": "EXTERNAL",
        "data_source_format": "DELTA",
        "storage_location": manifest.storage_location(desc.ref.name),
        "columns": [uc_column(c, desc.partition_columns) for c in desc.columns],
        "properties": properties,
    }
    if desc.comment is not None:
        payload["comment"] = desc.comment.text
    return payload


def wait_for_uc(http: httpx.Client, seconds: float, *, poll: float = 2) -> None:
    """Block until UC answers ``GET /catalogs`` with 200, or raise after ``seconds``."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            if http.get(f"{API}/catalogs").status_code == 200:
                return
        except httpx.TransportError:
            pass
        if time.monotonic() > deadline:
            raise SystemExit(f"Unity Catalog did not answer within {seconds:.0f}s")
        time.sleep(poll)


def _create(http: httpx.Client, path: str, body: dict[str, Any]) -> None:
    response = http.post(f"{API}{path}", json=body)
    if response.status_code == 409 or "ALREADY_EXISTS" in response.text:
        return
    if response.status_code >= 400:
        raise SystemExit(f"POST {path} failed: HTTP {response.status_code} {response.text[:500]}")


def seed_unity_catalog(
    uc_url: str,
    manifest: UCSeedManifest,
    *,
    wait: float = 120,
    transport: httpx.BaseTransport | None = None,
) -> list[str]:
    """Register every table of ``manifest``; return their full names in manifest order."""
    with httpx.Client(base_url=uc_url.rstrip("/"), timeout=30, transport=transport) as http:
        wait_for_uc(http, wait)
        catalog: dict[str, Any] = {"name": manifest.catalog}
        if manifest.catalog_comment is not None:
            catalog["comment"] = manifest.catalog_comment
        _create(http, "/catalogs", catalog)
        _create(http, "/schemas", {"name": manifest.schema, "catalog_name": manifest.catalog})
        names: list[str] = []
        for desc in manifest.tables:
            full = f"{manifest.catalog}.{manifest.schema}.{desc.ref.name}"
            deleted = http.delete(f"{API}/tables/{full}")
            if deleted.status_code not in (200, 404):
                raise SystemExit(f"DELETE {full} failed: HTTP {deleted.status_code}")
            _create(http, "/tables", uc_table_payload(desc, manifest))
            names.append(full)
    return names
