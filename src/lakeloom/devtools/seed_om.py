"""Register Delta tables in OpenMetadata (FR-SRC-07, FR-OM-01, FR-BEN-06).

An :class:`OMSeedManifest` names one database service, one database, one schema and the
tables (as connector descriptions); :func:`seed_openmetadata` creates or updates all of
them with PUT, so a second run updates in place and keeps the same ids. Several manifests
may share a service (the benchmark registers one database per catalog). The bot token is
only ever sent in the Authorization header; it is never printed.

Tag mapping: OM's built-in ``PII`` classification has only ``Sensitive`` and
``NonSensitive``, so any ``PII.*`` column tag maps to ``PII.Sensitive``. Other tags are
not OM classifications and are not seeded.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from lakeloom.sources.models import ColumnInfo, TableDescription

__all__ = [
    "PII_TAG",
    "OMSeedManifest",
    "om_column",
    "om_table_payload",
    "seed_openmetadata",
]

PII_TAG = "PII.Sensitive"

_SIMPLE = {
    "bigint": "BIGINT",
    "int": "INT",
    "smallint": "SMALLINT",
    "tinyint": "TINYINT",
    "string": "STRING",
    "boolean": "BOOLEAN",
    "double": "DOUBLE",
    "float": "FLOAT",
    "date": "DATE",
    "timestamp": "TIMESTAMP",
    "timestamp_ntz": "TIMESTAMP",
    "binary": "BINARY",
}


@dataclass(frozen=True)
class OMSeedManifest:
    """What to register: one service, database and schema, and its tables."""

    service: str
    database: str
    schema: str
    tables: Sequence[TableDescription]
    service_type: str = "UnityCatalog"  # present in the 2.1.0-rc1 serviceType enum
    service_description: str | None = None

    def fqn(self, *parts: str) -> str:
        return ".".join((self.service, *parts))


def om_column(column: ColumnInfo) -> dict[str, Any]:
    """Map a connector column onto an OM ``Column`` (dataType enum from the spec)."""
    spark = column.data_type.lower()
    out: dict[str, Any] = {
        "name": column.name,
        "dataTypeDisplay": column.data_type,
        "ordinalPosition": column.position + 1,
    }
    decimal = re.fullmatch(r"decimal\((\d+),\s*(\d+)\)", spark)
    if decimal:
        out.update(dataType="DECIMAL", precision=int(decimal[1]), scale=int(decimal[2]))
    elif spark in _SIMPLE:
        out["dataType"] = _SIMPLE[spark]
    else:
        out["dataType"] = "UNKNOWN"
    if column.comment is not None:
        out["description"] = column.comment.text
    if any(tag.upper().startswith("PII.") for tag in column.tags):
        out["tags"] = [
            {
                "tagFQN": PII_TAG,
                "source": "Classification",
                "labelType": "Manual",
                "state": "Confirmed",
            }
        ]
    return out


def om_table_payload(
    desc: TableDescription,
    manifest: OMSeedManifest,
    *,
    skip_targets: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """The ``PUT /v1/tables`` body for one table of ``manifest``.

    Foreign keys to the tables named in ``skip_targets`` are left out (first pass of a
    foreign-key cycle, see :func:`seed_openmetadata`).
    """
    constraints: list[dict[str, Any]] = []
    for c in desc.constraints:
        if c.kind == "primary_key":
            constraints.append({"constraintType": "PRIMARY_KEY", "columns": c.columns})
        elif c.ref_table is not None and c.ref_table.name not in skip_targets:
            target = manifest.fqn(manifest.database, c.ref_table.schema_, c.ref_table.name)
            constraints.append(
                {
                    "constraintType": "FOREIGN_KEY",
                    "columns": c.columns,
                    "referredColumns": [f"{target}.{col}" for col in c.ref_columns],
                    "relationshipType": "MANY_TO_ONE",
                }
            )
    payload: dict[str, Any] = {
        "name": desc.ref.name,
        "databaseSchema": manifest.fqn(manifest.database, manifest.schema),
        "tableType": "Regular",
        "columns": [om_column(c) for c in desc.columns],
        "tableConstraints": constraints,
    }
    if desc.comment is not None:
        payload["description"] = desc.comment.text
    return payload


def _put(http: httpx.Client, path: str, body: dict[str, Any]) -> dict[str, Any]:
    response = http.put(path, json=body)
    if response.status_code >= 400:
        raise SystemExit(f"PUT {path} failed: HTTP {response.status_code} {response.text[:500]}")
    result: dict[str, Any] = response.json()
    return result


def _fk_targets(desc: TableDescription, names: set[str]) -> set[str]:
    """Foreign-key targets of ``desc`` inside the manifest (others must already exist)."""
    return {c.ref_table.name for c in desc.constraints if c.ref_table} & names


def _fk_order(tables: Sequence[TableDescription]) -> list[TableDescription]:
    """Tables without foreign keys first, then each table once all its FK targets precede it.

    Tables caught in a foreign-key cycle (OMOP: ``concept`` <-> ``domain``) or pointing at
    themselves follow at the end, by name; :func:`seed_openmetadata` creates those in two
    passes.
    """
    names = {d.ref.name for d in tables}
    ordered: list[TableDescription] = [
        d
        for d in sorted(tables, key=lambda d: (len(d.constraints), d.ref.name))
        if not any(c.kind == "foreign_key" for c in d.constraints)
    ]
    done = {d.ref.name for d in ordered}
    pending = [d for d in tables if d.ref.name not in done]
    for _ in range(len(pending)):
        for desc in list(pending):
            if _fk_targets(desc, names) <= done:
                ordered.append(desc)
                done.add(desc.ref.name)
                pending.remove(desc)
    return ordered + sorted(pending, key=lambda d: d.ref.name)


def seed_openmetadata(
    om_url: str,
    token: str,
    manifest: OMSeedManifest,
    *,
    transport: httpx.BaseTransport | None = None,
) -> dict[str, str]:
    """Create-or-update everything in ``manifest``; return ``{table name: id}``.

    A foreign key can only name a table that exists. A table whose targets do not exist yet
    (a cycle or a self-reference) is first created without those constraints and updated
    with all of them once every table exists.
    """
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    names = {d.ref.name for d in manifest.tables}
    with httpx.Client(
        base_url=f"{om_url.rstrip('/')}/api", headers=headers, timeout=30, transport=transport
    ) as http:
        service: dict[str, Any] = {"name": manifest.service, "serviceType": manifest.service_type}
        if manifest.service_description is not None:
            service["description"] = manifest.service_description
        _put(http, "/v1/services/databaseServices", service)
        _put(http, "/v1/databases", {"name": manifest.database, "service": manifest.service})
        _put(
            http,
            "/v1/databaseSchemas",
            {"name": manifest.schema, "database": manifest.fqn(manifest.database)},
        )
        ids: dict[str, str] = {}
        deferred: list[TableDescription] = []
        for desc in _fk_order(manifest.tables):
            missing = frozenset(_fk_targets(desc, names) - ids.keys())
            if missing:
                deferred.append(desc)
            payload = om_table_payload(desc, manifest, skip_targets=missing)
            ids[desc.ref.name] = str(_put(http, "/v1/tables", payload)["id"])
        for desc in deferred:
            _put(http, "/v1/tables", om_table_payload(desc, manifest))
    return ids
