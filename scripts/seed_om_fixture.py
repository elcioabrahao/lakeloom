"""Seed the fixture lake's tables into OpenMetadata (FR-SRC-07, FR-OM-01). Idempotent.

Usage::

    uv run python scripts/seed_om_fixture.py --om-url http://localhost:8585 \\
        --token-file /secrets/om_bot_token [--lake tests/fixtures/lake]

Creates database service ``lakeloom_fixture`` (type ``UnityCatalog``), database ``retail``,
schema ``sales`` and one table per fixture Delta table, using PUT create-or-update so a
second run updates in place and keeps the same ids. Table metadata is read with the
package's own Delta connector, so OM and the lake cannot drift. The work is done by
:func:`lakeloom.devtools.seed_om.seed_openmetadata` (shared with the semantic benchmark,
FR-BEN-06). The bot token is read from the token file and only ever sent in the
Authorization header; it is never printed.

Tag mapping: OM's built-in ``PII`` classification has only ``Sensitive`` and
``NonSensitive``, so fixture tags ``PII.*`` map to ``PII.Sensitive``. Other fixture tags
(``Domain.*``) are not OM classifications and are not seeded.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence
from pathlib import Path

from lakeloom.devtools import read_delta_tables
from lakeloom.devtools.seed_om import OMSeedManifest, seed_openmetadata
from lakeloom.sources.models import TableDescription

SERVICE = "lakeloom_fixture"
DATABASE = "retail"
SCHEMA = "sales"
TABLES = ("customers", "products", "orders", "invoices")


def fixture_manifest(tables: Sequence[TableDescription]) -> OMSeedManifest:
    return OMSeedManifest(
        service=SERVICE,
        database=DATABASE,
        schema=SCHEMA,
        tables=tables,
        service_description="Lakeloom fixture lake (tests/fixtures/lake)",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else "")
    parser.add_argument("--om-url", required=True)
    parser.add_argument("--token-file", type=Path, default=Path("/secrets/om_bot_token"))
    parser.add_argument("--lake", type=Path, default=Path("tests/fixtures/lake"))
    args = parser.parse_args(argv)
    token = args.token_file.read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit(f"token file {args.token_file} is empty")
    tables = asyncio.run(read_delta_tables(args.lake, DATABASE, SCHEMA, TABLES))
    ids = seed_openmetadata(args.om_url, token, fixture_manifest(tables))
    for name in TABLES:
        print(f"{SERVICE}.{DATABASE}.{SCHEMA}.{name} {ids[name]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
