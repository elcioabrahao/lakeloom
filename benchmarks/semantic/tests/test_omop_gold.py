"""OMOP gold builders and the gold format (FR-BEN-08, FR-BEN-09, NFR-BEN-01)."""

import json
from pathlib import Path

import jsonschema
import pytest
from pydantic import ValidationError

from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.datasets.omop import OmopDataset, OmopSource
from lakeloom_bench.gold.model import Edge, GoldTrack, Scope, Term, dump_gold, schema_text
from lakeloom_bench.gold.omop_gold import is_technical, schema_track, transitive_reduction

SCHEMA_FILE = Path(__file__).resolve().parents[3] / "docs" / "schemas" / "bench-gold.schema.json"


def _gold(cache: Path):
    return OmopDataset(cache).build_gold(load_manifest().dataset("omop"))


def test_fr_ben_08_committed_json_schema_is_current() -> None:
    assert SCHEMA_FILE.read_text(encoding="utf-8") == schema_text(), (
        "regenerate: uv run --group bench python -m lakeloom_bench.gold.model "
        "> docs/schemas/bench-gold.schema.json"
    )


def test_fr_ben_08_gold_is_deterministic_and_validates(omop_cache: Path, tmp_path: Path) -> None:
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    dump_gold(_gold(omop_cache), first)
    dump_gold(_gold(omop_cache), second)
    assert first.read_bytes() == second.read_bytes()
    jsonschema.validate(
        json.loads(first.read_text(encoding="utf-8")),
        json.loads(SCHEMA_FILE.read_text(encoding="utf-8")),
        cls=jsonschema.Draft202012Validator,
    )


def test_fr_ben_08_track_rejects_dangling_edges() -> None:
    with pytest.raises(ValidationError, match="unknown term"):
        GoldTrack(
            scope=Scope(stages=["taxonomy"]),
            terms=[Term(id="a", pref_label="a", source="s")],
            hierarchy=[Edge(source="a", target="b")],
        )


def test_fr_ben_09_technical_fields() -> None:
    assert is_technical("gender_source_concept_id")
    assert is_technical("visit_type_concept_id")
    assert not is_technical("gender_source_value")
    assert not is_technical("gender_concept_id")


def test_fr_ben_09_schema_track(omop_cache: Path) -> None:
    source = OmopSource(omop_cache)
    track = schema_track(source.spec, source.tables())
    terms = {t.id: t for t in track.terms}
    assert {
        "category:clinical_data",
        "category:health_system_data",
        "category:vocabulary",
    } <= terms.keys()
    assert terms["table:visit_occurrence"].pref_label == "visit occurrence"
    assert terms["table:person"].definition is not None
    assert terms["table:person"].definition.startswith("This table serves")
    # A field shared by several tables is one term, defined at its home (primary-key) table.
    assert terms["field:person_id"].source.endswith("#PERSON.person_id")
    assert "field:visit_type_concept_id" not in terms  # technical
    assert "field:gender_source_value" in terms
    edges = {(e.source, e.target) for e in track.hierarchy}
    assert ("table:location", "category:health_system_data") in edges
    props = {p.id: p for p in track.object_properties}
    gender = props["prop:person.gender_concept_id"]
    assert (gender.domain, gender.range) == ("class:person", "class:concept")
    assert "prop:person.provider_id" not in props  # provider is not loaded: datatype property
    dtypes = {p.id: p.datatype for p in track.datatype_properties}
    assert dtypes["prop:person.year_of_birth"] == "integer"
    assert dtypes["prop:person.birth_datetime"] == "dateTime"
    assert dtypes["prop:person.provider_id"] == "integer"
    columns = {(m.table, m.column): m for m in track.mappings}
    assert columns[("person", "person_id")].term == "field:person_id"
    assert columns[("person", None)].class_ == "class:person"


def test_fr_ben_09_value_track(omop_cache: Path) -> None:
    track = _gold(omop_cache).tracks["value"]
    terms = {t.id: t for t in track.terms}
    # Referenced by CDM tables (type concepts included), plus their in-subset ancestors.
    assert set(terms) == {
        "concept:8507",
        "concept:8532",
        "concept:9201",
        "concept:44818517",
        "concept:9202",
        "concept:9000",
    }
    assert terms["concept:9201"].alt_labels == ["IP visit"]  # pref-label duplicate dropped
    assert {(e.source, e.target) for e in track.hierarchy} == {
        ("concept:9201", "concept:9202"),
        ("concept:9202", "concept:9000"),
    }
    # "Mapped from" is stored as its forward "Maps to", and the duplicate collapses.
    assert [(e.source, e.target, e.kind) for e in track.related] == [
        ("concept:8532", "concept:8507", "Maps to")
    ]
    assert track.scope.stages == ["vocabulary", "taxonomy", "thesaurus"]


def test_fr_ben_09_transitive_reduction() -> None:
    closure = {(1, 2), (2, 3), (1, 3), (1, 1), (4, 3)}
    assert transitive_reduction(closure) == {(1, 2), (2, 3), (4, 3)}
