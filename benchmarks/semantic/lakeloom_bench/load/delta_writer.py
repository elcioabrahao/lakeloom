"""Write a :class:`~lakeloom_bench.load.levels.LakeTable` as a Delta table (FR-BEN-03).

Layout: ``<lake>/<catalog>/<schema>/<table>``. Writes are idempotent: an existing table
directory is removed first, so a re-run replaces the table with a fresh version 0.

The table name and description go through ``write_deltalake``. Column comments and tags are
Arrow field metadata, which delta-rs stores in the schema string. The ``lakeloom.*`` table
configuration is patched into the ``metaData`` action of commit 0 after the write, because
delta-rs rejects unknown table properties on write while every reader accepts them. This is
the same approach as ``scripts/make_fixture_lake.py`` (ADR 0008).
"""

import json
import shutil
from pathlib import Path

import pyarrow as pa
from deltalake import write_deltalake

from lakeloom_bench.load.levels import LakeTable

__all__ = ["table_path", "write_table"]


def table_path(lake: Path, catalog: str, schema: str, table: str) -> Path:
    return lake / catalog / schema / table


def _patch_configuration(table_dir: Path, configuration: dict[str, str]) -> None:
    commit = table_dir / "_delta_log" / f"{0:020d}.json"
    patched: list[str] = []
    for line in commit.read_text(encoding="utf-8").splitlines():
        action = json.loads(line)
        if "metaData" in action:
            action["metaData"]["configuration"].update(configuration)
        patched.append(json.dumps(action, separators=(",", ":")))
    commit.write_text("\n".join(patched) + "\n", encoding="utf-8")


def write_table(lake: Path, catalog: str, schema: str, table: LakeTable, data: pa.Table) -> Path:
    """Write ``data`` (cast to ``table.schema``) and return the table directory."""
    target = table_path(lake, catalog, schema, table.name)
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    write_deltalake(
        str(target),
        data.cast(table.schema),
        mode="overwrite",
        name=table.name,
        description=table.description,
    )
    if table.configuration:
        _patch_configuration(target, table.configuration)
    return target
