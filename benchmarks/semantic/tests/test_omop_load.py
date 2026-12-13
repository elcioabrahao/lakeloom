"""OMOP specification, levels L0-L3 and the Delta writer (FR-BEN-03, FR-BEN-04)."""

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pytest

from lakeloom.devtools import read_delta_tables
from lakeloom_bench.datasets.omop import OmopDataset, OmopSource, category_tag, domain_tag
from lakeloom_bench.datasets.omop_spec import arrow_type, load_spec
from lakeloom_bench.load.delta_writer import write_table
from lakeloom_bench.load.levels import ColumnDoc, Level, TableDoc, apply_level, parse_levels

SPEC_DIR = Path(__file__).with_name("fixtures") / "omop"


def _spec():
    return load_spec(
        SPEC_DIR / "OMOP_CDMv5.3_Table_Level.csv", SPEC_DIR / "OMOP_CDMv5.3_Field_Level.csv"
    )


@pytest.mark.parametrize(
    ("cdm", "arrow"),
    [
        ("integer", pa.int32()),
        ("Integer", pa.int32()),
        ("float", pa.float64()),
        ("varchar(50)", pa.string()),
        ("varchar(MAX)", pa.string()),
        ("date", pa.date32()),
        ("datetime", pa.timestamp("us", tz="UTC")),
    ],
)
def test_fr_ben_03_cdm_types_map_explicitly(cdm: str, arrow: pa.DataType) -> None:
    assert arrow_type(cdm) == arrow


def test_fr_ben_03_unknown_cdm_type_is_an_error() -> None:
    with pytest.raises(ValueError, match="unmapped"):
        arrow_type("geometry")


def test_fr_ben_04_categories_follow_documentation_order() -> None:
    spec = _spec()
    assert {t.name: t.category for t in spec.tables} == {
        "person": "Clinical Data",
        "visit_occurrence": "Clinical Data",
        "location": "Health System Data",
        "concept": "Vocabulary",
        "domain": "Vocabulary",
        "concept_relationship": "Vocabulary",
        "concept_synonym": "Vocabulary",
        "concept_ancestor": "Vocabulary",
    }
    person = spec.table("person")
    assert person.primary_key == ["person_id"]
    gender = person.field("gender_concept_id")
    assert (gender.fk_table, gender.fk_field, gender.fk_domain) == (
        "concept",
        "concept_id",
        "Gender",
    )


def test_fr_ben_04_level_rules_are_cumulative() -> None:
    doc = TableDoc(
        name="t",
        schema=pa.schema([pa.field("id", pa.int32()), pa.field("x", pa.string())]),
        description="Table text",
        primary_key=("id",),
        foreign_keys={"x": "cdm.other.id"},
        tags=("CDMCategory.ClinicalData",),
        columns={"x": ColumnDoc(comment="Column text", tags=("PII.Name",))},
    )
    l0, l1, l2, l3 = (apply_level(doc, lv) for lv in Level)
    assert (l0.description, l0.configuration) == (None, {})
    assert all(f.metadata is None for f in l0.schema)
    assert l1.configuration == {
        "lakeloom.primaryKey": "id",
        "lakeloom.foreignKey.x": "cdm.other.id",
    }
    assert l1.description is None and l1.schema.field("x").metadata is None
    assert l2.description == "Table text"
    assert l2.schema.field("x").metadata == {b"comment": b"Column text"}
    assert "lakeloom.tags" not in l2.configuration
    assert l3.configuration["lakeloom.tags"] == "CDMCategory.ClinicalData"
    assert l3.schema.field("x").metadata == {
        b"comment": b"Column text",
        b"lakeloom.tags": b"PII.Name",
    }
    assert all(f.nullable for f in l3.schema)


def test_fr_ben_04_parse_levels() -> None:
    assert parse_levels("l2, L0,L2") == [Level.L0, Level.L2]
    with pytest.raises(ValueError, match="comma list"):
        parse_levels("L4")


def test_fr_ben_04_omop_docs_carry_spec_metadata(omop_cache: Path) -> None:
    docs = {d.name: d for d in OmopDataset(omop_cache).table_docs()}
    person = docs["person"]
    assert person.tags == (category_tag("Clinical Data"),) == ("CDMCategory.ClinicalData",)
    assert person.foreign_keys["gender_concept_id"] == "cdm.concept.concept_id"
    assert person.foreign_keys["location_id"] == "cdm.location.location_id"
    assert "provider_id" not in person.foreign_keys  # provider is not loaded
    assert person.columns["gender_concept_id"].tags == (domain_tag("Gender"),)
    assert person.columns["year_of_birth"].tags == ("PII.BirthDate",)
    assert domain_tag("Type Concept") == "ConceptDomain.TypeConcept"


def test_fr_ben_03_source_reads_archive_by_name_and_type(omop_cache: Path) -> None:
    source = OmopSource(omop_cache)
    assert "cohort" in source.archive_tables()
    assert "cohort" not in source.tables()  # no specification
    assert source.tables() == [
        "person",
        "visit_occurrence",
        "location",
        "concept",
        "domain",
        "concept_relationship",
        "concept_synonym",
        "concept_ancestor",
    ]
    person = source.read("person")
    assert person.column_names[:3] == ["person_id", "gender_concept_id", "year_of_birth"]
    assert person.schema.field("person_id").type == pa.int32()
    assert person.column("birth_datetime").to_pylist() == [
        datetime(1970, 1, 1, tzinfo=UTC),
        datetime(1980, 5, 6, tzinfo=UTC),
    ]
    visit = source.read("visit_occurrence")  # archive columns were reversed
    assert visit.column_names[0] == "visit_occurrence_id"
    assert visit.column("visit_concept_id").to_pylist() == [9201]
    location = source.read("location")  # header only
    assert location.num_rows == 0 and location.num_columns > 0


def test_fr_ben_03_delta_writer_round_trips_through_lakeloom_connector(
    omop_cache: Path, tmp_path: Path
) -> None:
    dataset = OmopDataset(omop_cache)
    doc = next(d for d in dataset.table_docs() if d.name == "person")
    lake = tmp_path / "lake"
    target = lake
    for _ in range(2):  # idempotent: the second write replaces the first
        target = write_table(
            lake, "omop_l3", "cdm", apply_level(doc, Level.L3), dataset.read("person")
        )
    log = sorted((target / "_delta_log").glob("*.json"))
    assert [p.name for p in log] == [f"{0:020d}.json"]
    meta = next(
        json.loads(line)["metaData"]
        for line in log[0].read_text(encoding="utf-8").splitlines()
        if "metaData" in line
    )
    assert meta["configuration"]["lakeloom.primaryKey"] == "person_id"

    desc = asyncio.run(read_delta_tables(lake / "omop_l3" / "cdm", "omop_l3", "cdm", ["person"]))[0]
    assert desc.comment is not None and desc.comment.text.startswith("This table serves")
    assert desc.tags == ["CDMCategory.ClinicalData"]
    kinds = {(c.kind, c.columns[0]) for c in desc.constraints}
    assert ("primary_key", "person_id") in kinds
    assert ("foreign_key", "gender_concept_id") in kinds
    year = next(c for c in desc.columns if c.name == "year_of_birth")
    assert year.data_type == "int" and year.tags == ["PII.BirthDate"]
