"""Operator-declared vocabulary tables (FR-SRC-09, FR-PRO-01; benchmark value_level_semantics)."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from lakeloom.errors import LakeloomError
from lakeloom.sources.base import ProfilePolicy
from lakeloom.sources.config import DeltaSourceConfig, UnityCatalogSourceConfig
from lakeloom.sources.delta_storage import DeltaStorageSource
from lakeloom.sources.models import TableRef

POLICY = ProfilePolicy(
    samples=False, sensitive_tags=["PII.*"], top_k=5, low_cardinality=20, value_max_length=64
)
CONCEPT = TableRef(catalog="c", schema="cdm", name="concept")


def _lake(root: Path) -> None:
    import pyarrow as pa
    from deltalake import write_deltalake

    write_deltalake(
        str(root / "concept"),
        pa.table(
            {
                "concept_id": [8507, 8532, 9201, 1, 2],
                "concept_name": ["MALE", "FEMALE", "Inpatient Visit", "Gender", None],
                "secret": ["a", "b", "c", "d", "e"],
            }
        ),
    )
    write_deltalake(
        str(root / "concept_ancestor"),
        pa.table(
            {
                "ancestor_concept_id": [1, 1, 1, 77],
                "descendant_concept_id": [8507, 8532, 8507, 8507],
                "min_levels_of_separation": [1, 1, 0, 1],
            }
        ),
    )


def _source(root: Path, **spec: Any) -> DeltaStorageSource:
    vocabulary = {
        "table": "c.cdm.concept",
        "code": "concept_id",
        "label": "concept_name",
        "hierarchy": {
            "table": "c.cdm.concept_ancestor",
            "child": "descendant_concept_id",
            "parent": "ancestor_concept_id",
            "where": {"min_levels_of_separation": 1},
        },
        **spec,
    }
    return DeltaStorageSource(
        DeltaSourceConfig.model_validate(
            {
                "type": "delta",
                "name": "omop",
                "tables": [
                    {
                        "uri": (root / n).as_uri(),
                        "catalog": "c",
                        "schema": "cdm",
                        "column_tags": {"secret": ["PII.Name"]} if n == "concept" else {},
                    }
                    for n in ("concept", "concept_ancestor")
                ],
                "vocabularies": [vocabulary],
            }
        )
    )


async def test_declared_vocabulary_reads_codes_labels_and_parents(tmp_path: Path) -> None:
    _lake(tmp_path)
    source = _source(tmp_path)
    assert [v.table for v in source.vocabularies] == ["c.cdm.concept"]

    values = await source.read_vocabulary(CONCEPT, source.vocabularies[0], POLICY)

    assert (values.code_column, values.label_column) == ("concept_id", "concept_name")
    # A row without a label is skipped; codes are strings.
    assert values.rows == [
        ("8507", "MALE"),
        ("8532", "FEMALE"),
        ("9201", "Inpatient Visit"),
        ("1", "Gender"),
    ]
    # Only direct edges (the where filter) between codes that were read.
    assert values.parents == [("8507", "1"), ("8532", "1")]
    assert values.truncated is False and values.skipped == 1


async def test_max_rows_truncates(tmp_path: Path) -> None:
    _lake(tmp_path)
    source = _source(tmp_path, max_rows=2)
    values = await source.read_vocabulary(CONCEPT, source.vocabularies[0], POLICY)
    assert len(values.rows) == 2 and values.truncated is True


async def test_a_sensitive_column_is_never_read(tmp_path: Path) -> None:
    _lake(tmp_path)
    source = _source(tmp_path, label="secret", hierarchy=None)
    with pytest.raises(LakeloomError) as err:
        await source.read_vocabulary(CONCEPT, source.vocabularies[0], POLICY)
    assert err.value.code == "validation_error" and "sensitive" in err.value.message


async def test_unknown_column_is_a_validation_error(tmp_path: Path) -> None:
    _lake(tmp_path)
    source = _source(tmp_path, code="nope", hierarchy=None)
    with pytest.raises(LakeloomError) as err:
        await source.read_vocabulary(CONCEPT, source.vocabularies[0], POLICY)
    assert err.value.code == "validation_error" and "nope" in err.value.message


@pytest.mark.parametrize(
    "bad",
    [
        {"table": "concept"},
        {"max_rows": 0},
        {"max_rows": 100_001},
        {"code": ""},
    ],
)
def test_vocabulary_config_is_validated(bad: dict[str, Any]) -> None:
    spec = {"table": "cdm.concept", "code": "concept_id", "label": "concept_name", **bad}
    with pytest.raises(ValidationError):
        DeltaSourceConfig.model_validate(
            {"type": "delta", "name": "d", "tables": [], "vocabularies": [spec]}
        )


def test_unity_catalog_takes_vocabularies_only_with_read_storage() -> None:
    spec = {"table": "c.cdm.concept", "code": "concept_id", "label": "concept_name"}
    base = {"type": "unity_catalog", "name": "uc", "url": "http://uc.test"}
    ok = UnityCatalogSourceConfig.model_validate(
        {**base, "read_storage": True, "vocabularies": [spec]}
    )
    assert ok.vocabularies[0].max_rows == 5000
    with pytest.raises(ValidationError):
        UnityCatalogSourceConfig.model_validate({**base, "vocabularies": [spec]})


def _uc_table(name: str, columns: list[str], location: str) -> dict[str, Any]:
    return {
        "name": name,
        "catalog_name": "c",
        "schema_name": "cdm",
        "table_type": "EXTERNAL",
        "data_source_format": "DELTA",
        "storage_location": location,
        "columns": [
            {"name": c, "type_text": "string", "position": i, "nullable": True}
            for i, c in enumerate(columns)
        ],
    }


async def test_unity_catalog_reads_a_vocabulary_from_storage(
    tmp_path: Path, respx_mock: Any
) -> None:
    from lakeloom.sources.unity_catalog import UnityCatalogSource

    _lake(tmp_path)
    api = "http://uc.test/api/2.1/unity-catalog"
    respx_mock.get(f"{api}/tables/c.cdm.concept").respond(
        json=_uc_table("concept", ["concept_id", "concept_name", "secret"], "file:///lake/concept")
    )
    respx_mock.get(f"{api}/tables/c.cdm.concept_ancestor").respond(
        json=_uc_table(
            "concept_ancestor",
            ["ancestor_concept_id", "descendant_concept_id", "min_levels_of_separation"],
            "file:///lake/concept_ancestor",
        )
    )
    config = UnityCatalogSourceConfig.model_validate(
        {
            "type": "unity_catalog",
            "name": "uc",
            "url": "http://uc.test",
            "read_storage": True,
            "storage_root_map": {"file:///lake": str(tmp_path)},
            "vocabularies": [
                {
                    "table": "c.cdm.concept",
                    "code": "concept_id",
                    "label": "concept_name",
                    "hierarchy": {
                        "table": "cdm.concept_ancestor",
                        "child": "descendant_concept_id",
                        "parent": "ancestor_concept_id",
                        "where": {"min_levels_of_separation": 1},
                    },
                }
            ],
        }
    )
    source = UnityCatalogSource(config)

    values = await source.read_vocabulary(CONCEPT, source.vocabularies[0], POLICY)

    assert values.rows[:2] == [("8507", "MALE"), ("8532", "FEMALE")]
    assert values.parents == [("8507", "1"), ("8532", "1")]
