"""Register loaded catalogs in Unity Catalog OSS and OpenMetadata (FR-BEN-05, FR-BEN-06).

Uses the generalised seeders in ``lakeloom.devtools``. Tables are described from the Delta
files the loader just wrote, so UC, OpenMetadata and the lake cannot disagree. UC sees the
lake at ``/bench-lake`` (the compose overlay mounts ``.bench-data/lake`` there), so each
table's storage location is ``file:///bench-lake/<catalog>/<schema>/<table>``.

OpenMetadata: database service ``lakeloom_bench``, one database per catalog (NFR-BEN-02).
The bot token comes from ``OM_BOT_TOKEN`` or, as in the contract tests, from the running
stack (``docker compose exec lakeloom cat /secrets/om_bot_token``). It is never printed.
"""

import asyncio
import os
import subprocess
from pathlib import Path

from lakeloom.devtools import read_delta_tables
from lakeloom.devtools.seed_om import OMSeedManifest, seed_openmetadata
from lakeloom.devtools.seed_uc import UCSeedManifest, seed_unity_catalog

__all__ = ["CONTAINER_LAKE", "OM_SERVICE", "om_bot_token", "register_catalog"]

CONTAINER_LAKE = "file:///bench-lake"
OM_SERVICE = "lakeloom_bench"


def om_bot_token(repo: Path) -> str:
    token = os.environ.get("OM_BOT_TOKEN", "").strip()
    if token:
        return token
    compose = repo / "deploy" / "compose"
    argv = [
        "docker",
        "compose",
        "-f",
        str(compose / "docker-compose.yml"),
        "-f",
        str(compose / "docker-compose.bench.yml"),
        "exec",
        "-T",
        "lakeloom",
        "cat",
        "/secrets/om_bot_token",
    ]
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no untrusted input
            argv, capture_output=True, text=True, timeout=60, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"cannot read the OM bot token from the stack: {exc!r}") from None
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError(
            "OM bot token unavailable: set OM_BOT_TOKEN or start the bench stack "
            "(see benchmarks/semantic/README.md)"
        )
    return proc.stdout.strip()


def register_catalog(
    lake: Path,
    catalog: str,
    schema: str,
    tables: list[str],
    *,
    uc_url: str,
    om_url: str | None,
    om_token: str | None,
    wait: float = 30,
) -> None:
    descriptions = asyncio.run(read_delta_tables(lake / catalog / schema, catalog, schema, tables))
    seed_unity_catalog(
        uc_url,
        UCSeedManifest(
            catalog=catalog,
            schema=schema,
            tables=descriptions,
            storage_root=f"{CONTAINER_LAKE}/{catalog}/{schema}",
            catalog_comment=None,
        ),
        wait=wait,
    )
    if om_url is not None and om_token is not None:
        seed_openmetadata(
            om_url,
            om_token,
            OMSeedManifest(
                service=OM_SERVICE,
                database=catalog,
                schema=schema,
                tables=descriptions,
                service_description="Lakeloom semantic benchmark (benchmarks/semantic)",
            ),
        )
