"""Abbreviation expansion for labels (FR-PRO-01; benchmark finding: abbreviated names)."""

import pytest
from pydantic import ValidationError
from test_mapper import col, record, table

from lakeloom.core.abbreviations import GENERIC_ABBREVIATIONS, expand_label, label_words
from lakeloom.core.mapper import map_scan
from lakeloom.core.model_policy import MappingPolicy, ModelPolicyEntry
from lakeloom.core.operations import AddConcept


def test_label_words_split_snake_camel_and_digits() -> None:
    assert label_words("wlbNsDeg") == ["wlb", "Ns", "Deg"]
    assert label_words("care_site_ID") == ["care", "site", "ID"]
    assert label_words("address_1") == ["address", "1"]
    assert label_words("HTTPStatus") == ["HTTP", "Status"]


def test_expand_label_only_when_something_expands() -> None:
    assert expand_label("order_qty_amt", GENERIC_ABBREVIATIONS) == "Order Quantity Amount"
    assert expand_label("customers", GENERIC_ABBREVIATIONS) is None
    assert expand_label("wlbNsDeg", {"wlb": "wellbore", "ns": "north south", "deg": "degrees"}) == (
        "Wellbore North South Degrees"
    )


def test_expand_label_singular_last_word() -> None:
    assert expand_label(
        "cust_addrs", {"cust": "customer", "addrs": "addresses"}, singular=True
    ) == ("Customer Address")


def test_policy_list_is_merged_over_the_generic_one() -> None:
    entry = ModelPolicyEntry.model_validate(
        {"name": "npd", "mapping": {"abbreviations": {"WLB": "wellbore", "dt": "data type"}}}
    )
    policy = entry.to_policy()
    assert policy.abbreviations["wlb"] == "wellbore"
    assert policy.abbreviations["dt"] == "data type"
    assert policy.abbreviations["qty"] == "quantity"
    assert MappingPolicy(model="m").abbreviations == GENERIC_ABBREVIATIONS


@pytest.mark.parametrize("bad", [{"two words": "x"}, {"ok": " "}])
def test_policy_rejects_bad_abbreviations(bad: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        ModelPolicyEntry.model_validate({"name": "m", "mapping": {"abbreviations": bad}})


def test_mapper_puts_the_expansion_in_the_label_not_the_name() -> None:
    policy = ModelPolicyEntry.model_validate(
        {"name": "retail", "mapping": {"abbreviations": {"cust": "customer"}}}
    ).to_policy()
    ops = map_scan(
        record(
            table("cust_addr", [col("id", "bigint", 0)]),
            table("orders", [col("id", "bigint", 0)]),
        ),
        policy,
    ).operations
    concepts = {op.name: op for op in ops if isinstance(op, AddConcept)}

    abbreviated = concepts["CustAddr"]
    assert abbreviated.display_name == "Customer Address"
    assert abbreviated.synonyms == ["cust_addr"]
    assert "R-ABBREV" in abbreviated.rule_ids
    plain = concepts["Order"]
    assert plain.display_name is None and plain.synonyms == []
    assert "R-ABBREV" not in plain.rule_ids
