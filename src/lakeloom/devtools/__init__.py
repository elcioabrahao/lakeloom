"""Development-stack helpers: register Delta tables in Unity Catalog OSS and OpenMetadata.

Used by the fixture seed scripts (``scripts/seed_uc_fixture.py``,
``scripts/seed_om_fixture.py``) and by the semantic benchmark (FR-BEN-05, FR-BEN-06). Not
part of Lakeloom's runtime surface: the server never imports this package.
"""

from collections.abc import Sequence
from pathlib import Path

from lakeloom.sources.config import DeltaSourceConfig, DeltaTableEntry
from lakeloom.sources.delta_storage import DeltaStorageSource
from lakeloom.sources.models import TableDescription, TableRef

__all__ = ["read_delta_tables"]


async def read_delta_tables(
    lake: Path, catalog: str, schema: str, names: Sequence[str]
) -> list[TableDescription]:
    """Describe ``<lake>/<name>`` Delta tables with the package's own connector.

    Columns, comments, partitioning and the ``lakeloom.*`` conventions come from the Delta
    log, so whatever the seeders register cannot drift from the lake (ADR 0008).
    """
    entries = [
        DeltaTableEntry(uri=str(lake / name), catalog=catalog, schema=schema, name=name)
        for name in names
    ]
    source = DeltaStorageSource(DeltaSourceConfig(type="delta", name="seed", tables=entries))
    refs = [TableRef(catalog=catalog, schema=schema, name=name) for name in names]
    return [await source.describe_table(ref) for ref in refs]
