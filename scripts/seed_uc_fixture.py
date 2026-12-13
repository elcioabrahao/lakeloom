"""Register the fixture lake's tables in Unity Catalog OSS (FR-SRC-02). Idempotent.

Usage::

    uv run python scripts/seed_uc_fixture.py --uc-url http://localhost:8081 \\
        [--lake tests/fixtures/lake] [--storage-root file:///lake]

Creates catalog ``retail``, schema ``sales`` and four EXTERNAL DELTA tables whose
``storage_location`` is ``<storage-root>/<table>``. Columns, comments, partitioning and the
``lakeloom.*`` conventions are read from the Delta tables with the package's own connector,
so UC and the lake cannot drift. The work is done by
:func:`lakeloom.devtools.seed_uc.seed_unity_catalog` (shared with the semantic benchmark,
FR-BEN-05); see that module for the property conventions. Re-runs delete and recreate each
table; the script waits for UC to answer (up to ``--wait`` seconds) so compose can start it
right away.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from lakeloom.devtools import read_delta_tables
from lakeloom.devtools.seed_uc import UCSeedManifest, seed_unity_catalog
from lakeloom.sources.models import TableDescription

CATALOG = "retail"
SCHEMA = "sales"
TABLES = ("customers", "products", "orders", "invoices")


def fixture_manifest(tables: Sequence[TableDescription], storage_root: str) -> UCSeedManifest:
    return UCSeedManifest(
        catalog=CATALOG,
        schema=SCHEMA,
        tables=tables,
        storage_root=storage_root,
        catalog_comment="Lakeloom fixture lake",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--uc-url", required=True)
    parser.add_argument("--lake", type=Path, default=Path("tests/fixtures/lake"))
    parser.add_argument("--storage-root", default="file:///lake")
    parser.add_argument("--wait", type=float, default=120)
    args = parser.parse_args(argv)
    tables = asyncio.run(read_delta_tables(args.lake, CATALOG, SCHEMA, TABLES))
    for name in seed_unity_catalog(
        args.uc_url, fixture_manifest(tables, args.storage_root), wait=args.wait
    ):
        print(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
