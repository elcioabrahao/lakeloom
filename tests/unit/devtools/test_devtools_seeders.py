"""Generalised UC and OM seeders (FR-BEN-05, FR-BEN-06) against mocked HTTP transports."""

import json
from pathlib import Path

import httpx
import pytest

from lakeloom.devtools import read_delta_tables
from lakeloom.devtools.seed_om import OMSeedManifest, om_table_payload, seed_openmetadata
from lakeloom.devtools.seed_uc import UCSeedManifest, seed_unity_catalog, uc_table_payload
from lakeloom.sources.models import ColumnInfo, Constraint, TableDescription, TableRef, TableVersion
from lakeloom.untrusted import UntrustedText

LAKE = Path(__file__).resolve().parents[2] / "fixtures" / "lake"
FIXTURE_TABLES = ("customers", "products", "orders", "invoices")


def _table(name: str, *, fk_to: str | None = None, pii: bool = False) -> TableDescription:
    ref = TableRef(catalog="omop_l1", schema="cdm", name=name)
    columns = [
        ColumnInfo(name=f"{name}_id", data_type="bigint", nullable=False, position=0),
        ColumnInfo(
            name="note",
            data_type="decimal(10, 2)",
            nullable=True,
            position=1,
            comment=UntrustedText(text="a note", source="delta"),
            tags=["PII.Name"] if pii else [],
        ),
    ]
    constraints = [Constraint(kind="primary_key", columns=[f"{name}_id"])]
    if fk_to is not None:
        constraints.append(
            Constraint(
                kind="foreign_key",
                columns=[f"{fk_to}_id"],
                ref_table=TableRef(catalog="omop_l1", schema="cdm", name=fk_to),
                ref_columns=[f"{fk_to}_id"],
            )
        )
    return TableDescription(
        ref=ref,
        columns=columns,
        constraints=constraints,
        tags=["Category.Clinical"],
        version=TableVersion(),
    )


def test_fr_ben_05_uc_payload_uses_manifest_catalog_schema_and_root() -> None:
    manifest = UCSeedManifest(
        catalog="omop_l1",
        schema="cdm",
        tables=[_table("visit", fk_to="person")],
        storage_root="file:///bench-lake/omop_l1/cdm/",
    )
    payload = uc_table_payload(manifest.tables[0], manifest)
    assert payload["catalog_name"] == "omop_l1"
    assert payload["schema_name"] == "cdm"
    assert payload["storage_location"] == "file:///bench-lake/omop_l1/cdm/visit"
    assert payload["properties"] == {
        "lakeloom.tags": "Category.Clinical",
        "lakeloom.primaryKey": "visit_id",
        "lakeloom.foreignKey.person_id": "cdm.person.person_id",
    }
    note = payload["columns"][1]
    assert (note["type_name"], note["type_precision"], note["type_scale"]) == ("DECIMAL", 10, 2)
    assert json.loads(note["type_json"])["type"] == "decimal(10,2)"
    assert note["comment"] == "a note"


def test_fr_ben_05_seed_unity_catalog_recreates_each_table() -> None:
    calls: list[tuple[str, str]] = []
    bodies: dict[str, dict[str, object]] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "POST":
            bodies[request.url.path + ":" + json.loads(request.content)["name"]] = json.loads(
                request.content
            )
            if request.url.path.endswith("/catalogs"):
                return httpx.Response(409, text="ALREADY_EXISTS")
        if request.method == "DELETE":
            return httpx.Response(404)
        return httpx.Response(200, json={})

    manifest = UCSeedManifest(
        catalog="omop_l1",
        schema="cdm",
        tables=[_table("person"), _table("visit", fk_to="person")],
        storage_root="file:///bench-lake/omop_l1/cdm",
    )
    names = seed_unity_catalog(
        "http://uc.test", manifest, wait=0, transport=httpx.MockTransport(handler)
    )
    assert names == ["omop_l1.cdm.person", "omop_l1.cdm.visit"]
    api = "/api/2.1/unity-catalog"
    assert ("DELETE", f"{api}/tables/omop_l1.cdm.visit") in calls
    assert [c for c in calls if c == ("POST", f"{api}/tables")] == [("POST", f"{api}/tables")] * 2
    assert "comment" not in bodies[f"{api}/catalogs:omop_l1"]


def test_fr_ben_05_seed_unity_catalog_fails_on_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path.endswith("/tables"):
            return httpx.Response(400, text="bad column")
        return httpx.Response(200, json={})

    manifest = UCSeedManifest(
        catalog="c", schema="s", tables=[_table("person")], storage_root="file:///x"
    )
    with pytest.raises(SystemExit, match="bad column"):
        seed_unity_catalog(
            "http://uc.test", manifest, wait=0, transport=httpx.MockTransport(handler)
        )


def test_fr_ben_06_om_payload_maps_pii_and_foreign_keys() -> None:
    manifest = OMSeedManifest(
        service="lakeloom_bench",
        database="omop_l1",
        schema="cdm",
        tables=[_table("visit", fk_to="person", pii=True)],
    )
    payload = om_table_payload(manifest.tables[0], manifest)
    assert payload["databaseSchema"] == "lakeloom_bench.omop_l1.cdm"
    fk = payload["tableConstraints"][1]
    assert fk["referredColumns"] == ["lakeloom_bench.omop_l1.cdm.person.person_id"]
    assert payload["columns"][1]["tags"][0]["tagFQN"] == "PII.Sensitive"
    assert payload["columns"][1]["dataType"] == "DECIMAL"


def test_fr_ben_06_seed_openmetadata_puts_fk_targets_first_and_hides_token() -> None:
    order: list[str] = []
    auth: set[str] = set()

    def handler(request: httpx.Request) -> httpx.Response:
        auth.add(request.headers["Authorization"])
        body = json.loads(request.content)
        if request.url.path.endswith("/v1/tables"):
            order.append(body["name"])
        return httpx.Response(200, json={"id": f"id-{body['name']}"})

    manifest = OMSeedManifest(
        service="lakeloom_bench",
        database="omop_l1",
        schema="cdm",
        # visit references person, which comes later in the input; note references visit.
        tables=[
            _table("visit", fk_to="person"),
            _table("person"),
            _table("note", fk_to="visit"),
        ],
    )
    ids = seed_openmetadata(
        "http://om.test", "secret-token", manifest, transport=httpx.MockTransport(handler)
    )
    assert order == ["person", "visit", "note"]
    assert ids == {"person": "id-person", "visit": "id-visit", "note": "id-note"}
    assert auth == {"Bearer secret-token"}


def _table_puts(manifest: OMSeedManifest) -> list[tuple[str, list[str]]]:
    """Seed with a fake OM; return each table PUT as (name, FK target tables)."""
    puts: list[tuple[str, list[str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path.endswith("/v1/tables"):
            targets = [
                c["referredColumns"][0].split(".")[-2]
                for c in body["tableConstraints"]
                if c["constraintType"] == "FOREIGN_KEY"
            ]
            puts.append((body["name"], targets))
        return httpx.Response(200, json={"id": f"id-{body['name']}"})

    seed_openmetadata("http://om.test", "t", manifest, transport=httpx.MockTransport(handler))
    return puts


def test_fr_ben_06_seed_openmetadata_breaks_fk_cycles_in_two_passes() -> None:
    # OMOP has such cycles: concept.domain_id -> domain, domain.domain_concept_id -> concept.
    manifest = OMSeedManifest(
        service="s",
        database="d",
        schema="cdm",
        tables=[_table("concept", fk_to="domain"), _table("domain", fk_to="concept")],
    )
    assert _table_puts(manifest) == [
        ("concept", []),  # created without its FK: domain does not exist yet
        ("domain", ["concept"]),
        ("concept", ["domain"]),  # second pass restores the FK
    ]


def test_fr_ben_06_seed_openmetadata_self_reference_needs_a_second_pass() -> None:
    manifest = OMSeedManifest(
        service="s", database="d", schema="cdm", tables=[_table("care_site", fk_to="care_site")]
    )
    assert _table_puts(manifest) == [("care_site", []), ("care_site", ["care_site"])]


def test_fr_ben_06_fk_targets_outside_the_manifest_are_kept() -> None:
    manifest = OMSeedManifest(
        service="s", database="d", schema="cdm", tables=[_table("visit", fk_to="person")]
    )
    assert _table_puts(manifest) == [("visit", ["person"])]


async def test_fr_ben_05_fixture_tables_read_from_the_lake() -> None:
    tables = await read_delta_tables(LAKE, "retail", "sales", FIXTURE_TABLES)
    assert [t.ref.full_name for t in tables] == [f"retail.sales.{n}" for n in FIXTURE_TABLES]
    orders = tables[2]
    manifest = UCSeedManifest(
        catalog="retail", schema="sales", tables=tables, storage_root="file:///lake"
    )
    payload = uc_table_payload(orders, manifest)
    assert payload["storage_location"] == "file:///lake/orders"
    assert payload["properties"]["lakeloom.foreignKey.customer_id"] == "sales.customers.customer_id"
