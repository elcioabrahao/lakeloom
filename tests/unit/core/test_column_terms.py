"""Business columns as glossary terms (R-COLTERM, FR-PRO-01; benchmark column_as_attribute)."""

from test_dedupe import ASSETS, PREFIXES, RETAIL, make, of
from test_mapper import col, customers, orders, record, table

from lakeloom.core.dedupe import dedupe
from lakeloom.core.definitions import is_definition
from lakeloom.core.mapper import map_scan
from lakeloom.core.model_policy import MappingPolicy, ModelPolicyEntry
from lakeloom.core.operations import AddConcept, AddRealization, ProposalOperation
from lakeloom.sources.models import Constraint

ON = MappingPolicy(model="retail", column_terms=True)


def shipments() -> object:
    return table(
        "shipments",
        [
            col("shipment_id", "bigint", 0),
            col("order_date", "date", 1),
            col("carrier_key", "string", 2),
            col("order_qty", "int", 3),
        ],
        constraints=[Constraint(kind="primary_key", columns=["shipment_id"])],
    )


def terms(ops: list[ProposalOperation]) -> dict[str, AddConcept]:
    return {o.name: o for o in ops if isinstance(o, AddConcept) and "R-COLTERM" in o.rule_ids}


def test_column_terms_are_off_by_default() -> None:
    assert MappingPolicy(model="m").column_terms is False
    ops = map_scan(record(orders(), customers()), MappingPolicy(model="retail")).operations
    assert terms(ops) == {}
    entry = ModelPolicyEntry.model_validate({"name": "m", "mapping": {"column_terms": True}})
    assert entry.to_policy().column_terms is True


def test_one_term_per_business_column_name_keys_excluded() -> None:
    ops = map_scan(record(orders(), customers(), shipments()), ON).operations  # type: ignore[arg-type]
    found = terms(ops)

    assert set(found) == {"OrderDate", "Status", "TotalAmount", "Name", "OrderQty"}
    date = found["OrderDate"]
    assert [e.ref for e in date.evidence if e.kind == "column"] == [
        "sales.orders.order_date",
        "sales.shipments.order_date",
    ]
    assert date.description is not None
    assert date.description.text == "Calendar date the order was placed"
    assert "R-COMMENT" in date.rule_ids
    name = found["Name"]
    assert name.description is not None and not is_definition(name.description.text)
    assert "R-DESC-DEFAULT" in name.rule_ids
    qty = found["OrderQty"]
    assert qty.display_name == "Order Quantity" and qty.synonyms == ["order_qty"]
    # Column terms come after every table's operations, sorted by name.
    tail = [o.name for o in ops[-len(found) :] if isinstance(o, AddConcept)]
    assert tail == sorted(found)


def test_a_column_named_like_a_table_concept_gets_no_term() -> None:
    status = table("status", [col("code", "string", 0)])
    result = map_scan(record(orders(), status), ON)  # type: ignore[arg-type]
    assert "Status" not in terms(result.operations)
    assert any("column term Status" in w for w in result.warnings)


async def test_second_pass_realizes_the_columns_on_the_existing_term() -> None:
    turtle = RETAIL + (
        "r:OrderDate a <http://www.w3.org/2004/02/skos/core#Concept> ; "
        '<http://www.w3.org/2004/02/skos/core#prefLabel> "OrderDate" ; '
        '<https://open-metadata.org/ontology/fullyQualifiedName> "retail.OrderDate" .\n'
    )
    assert PREFIXES in turtle
    models, om = make({"retail": turtle})
    ops = map_scan(record(orders()), ON).operations

    async def none(_: str) -> dict[str, str]:
        return {}

    res = await dedupe(
        ops, model="retail", models=models, om=om.client, pending=none, asset_by_table=ASSETS
    )

    assert "OrderDate" not in {c.name for c in of(res, AddConcept)}
    real = {(r.concept, r.asset_fqn, r.column) for r in of(res, AddRealization)}
    assert ("retail.OrderDate", "lake.sales.orders", "order_date") in real
    assert ("retail.OrderDate", "lake.sales.orders", None) not in real
