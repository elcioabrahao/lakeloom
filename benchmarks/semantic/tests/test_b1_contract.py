"""B1 acceptance against the live bench stack (spec §12): the loaded OMOP catalogs as
Lakeloom's agents see them, and the same in OpenMetadata.

Needs the stack with the bench overlay and ``lakeloom-bench load omop`` (with registration)
run first. Marked ``contract``: skipped by default, run with
``uv run --group bench pytest -m contract benchmarks/semantic/tests``.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx
import httpx2
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr

from lakeloom.om.client import OMClient
from lakeloom_bench.config import find_repo_root
from lakeloom_bench.load.register import om_bot_token

pytestmark = pytest.mark.contract

LAKELOOM_URL = os.environ.get("LAKELOOM_TEST_URL", "http://localhost:8000").rstrip("/")
KEYCLOAK_URL = os.environ.get("KEYCLOAK_URL", "http://localhost:8180").rstrip("/")
OM_URL = os.environ.get("OM_URL", "http://localhost:8585").rstrip("/")
LEVELS = ("omop_l0", "omop_l1", "omop_l2", "omop_l3")


@pytest.fixture(scope="module")
def agent_token() -> str:
    try:
        httpx.get(f"{LAKELOOM_URL}/healthz", timeout=5).raise_for_status()
        r = httpx.post(
            f"{KEYCLOAK_URL}/realms/lakeloom/protocol/openid-connect/token",
            data={
                "grant_type": "client_credentials",
                "client_id": "lakeloom-agent",
                "client_secret": "dev-agent-secret",  # DEV ONLY public dev secret
            },
            timeout=10,
        )
    except httpx.HTTPError as exc:
        pytest.skip(f"bench stack not reachable: {exc!r}")
    assert r.status_code == 200, r.text
    return str(r.json()["access_token"])


@asynccontextmanager
async def _session(token: str) -> AsyncIterator[ClientSession]:
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http,
        streamable_http_client(f"{LAKELOOM_URL}/mcp", http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def _call(token: str, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    async with _session(token) as session:
        result = await session.call_tool(tool, args)
    assert result.is_error is not True, result
    return dict(result.structured_content or {})


async def test_b1_omop_catalogs_visible_through_list_sources_and_list_tables(
    agent_token: str,
) -> None:
    sources = await _call(agent_token, "list_sources", {})
    bench = next(s for s in sources["sources"] if s["name"] == "bench_omop_uc")
    assert bench["available"] is True, bench["error"]
    for catalog in LEVELS:
        page = await _call(
            agent_token,
            "list_tables",
            {"source": "bench_omop_uc", "catalog": catalog, "limit": 100},
        )
        names = {t["name"] for t in page["items"]}
        assert len(names) == 35, (catalog, sorted(names))
        assert {"person", "concept", "drug_exposure", "concept_ancestor"} <= names


async def test_b1_describe_omop_l3_person_shows_comments_keys_and_tags(agent_token: str) -> None:
    person = await _call(
        agent_token,
        "describe_table",
        {"source": "bench_omop_uc", "table": "omop_l3.cdm.person"},
    )
    assert person["comment"]["text"].startswith("This table serves as the central identity")
    assert person["tags"] == ["CDMCategory.ClinicalData"]
    kinds = {(c["kind"], tuple(c["columns"])) for c in person["constraints"]}
    assert ("primary_key", ("person_id",)) in kinds
    assert ("foreign_key", ("gender_concept_id",)) in kinds
    columns = {c["name"]: c for c in person["columns"]}
    assert columns["gender_concept_id"]["tags"] == ["ConceptDomain.Gender"]
    assert columns["year_of_birth"]["tags"] == ["PII.BirthDate"]
    assert columns["year_of_birth"]["comment"]["text"] == "Compute age using year_of_birth."
    # Data is readable from the container's view of the lake (read_storage).
    assert person["version"]["version"] == 0


async def test_b1_omop_l0_person_has_names_and_types_only(agent_token: str) -> None:
    person = await _call(
        agent_token,
        "describe_table",
        {"source": "bench_omop_uc", "table": "omop_l0.cdm.person"},
    )
    assert person.get("comment") is None
    assert person["tags"] == []
    assert person["constraints"] == []
    assert all(c.get("comment") is None and c["tags"] == [] for c in person["columns"])


async def test_b1_omop_tables_registered_in_openmetadata() -> None:
    try:
        token = om_bot_token(find_repo_root())
    except RuntimeError as exc:
        pytest.skip(str(exc))
    client = OMClient(OM_URL, SecretStr(token))
    try:
        for catalog in LEVELS:
            table = await client.get_table_by_fqn(f"lakeloom_bench.{catalog}.cdm.person")
            assert table is not None, catalog
        l3 = await client.get_table_by_fqn("lakeloom_bench.omop_l3.cdm.person")
        assert l3 is not None
        assert l3.description and l3.description.startswith("This table serves")
    finally:
        await client.aclose()
