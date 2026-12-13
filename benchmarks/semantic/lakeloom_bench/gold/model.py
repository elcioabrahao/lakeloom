"""The gold format (FR-BEN-08): one reference model per dataset, split into tracks.

A gold file is ``.bench-data/gold/<dataset>.json``. It holds one :class:`GoldTrack` per
track (OMOP: ``schema`` and ``value``, scored separately per FR-BEN-09). Each track's
``scope`` says which pipeline stages it can score.

Determinism (NFR-BEN-01): every list is sorted by a stable key and IDs are derived from
source names or codes, never from counters. :func:`dump_gold` writes sorted keys with a
fixed indent, so two builds from the same inputs are byte-identical.

The JSON Schema in ``docs/schemas/bench-gold.schema.json`` is generated from these models
(:func:`gold_json_schema`); a unit test keeps the committed copy current.
"""

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "GOLD_SCHEMA_VERSION",
    "DatatypeProperty",
    "Edge",
    "GoldClass",
    "GoldFile",
    "GoldTrack",
    "Mapping",
    "ObjectProperty",
    "Scope",
    "SourceRef",
    "Stage",
    "Term",
    "UnresolvedMapping",
    "dump_gold",
    "gold_json_schema",
    "schema_text",
]

GOLD_SCHEMA_VERSION = 1

Stage = Literal["vocabulary", "map", "taxonomy", "thesaurus", "ontology", "knowledge_graph"]


class _Gold(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Term(_Gold):
    """A controlled-vocabulary term."""

    id: str
    pref_label: str
    alt_labels: list[str] = []
    definition: str | None = None
    # Where the term comes from, e.g. "OMOP_CDMv5.3_Table_Level.csv#PERSON".
    source: str


class Edge(_Gold):
    """A directed edge between two term IDs: hierarchy ``narrower -> broader``, or related."""

    source: str
    target: str
    kind: str = "broader"  # "broader" in hierarchy; relationship name in related


class GoldClass(_Gold):
    id: str
    label: str
    term: str | None = None  # the term that names this class, if any


class ObjectProperty(_Gold):
    id: str
    label: str
    domain: str  # class ID
    range: str  # class ID


class DatatypeProperty(_Gold):
    id: str
    label: str
    domain: str  # class ID
    datatype: str  # XSD local name, e.g. "integer", "string", "date", "dateTime"


class Mapping(_Gold):
    """A lake table or column and the gold items it realizes."""

    table: str
    column: str | None = None
    term: str | None = None
    class_: str | None = Field(
        default=None,
        validation_alias=AliasChoices("class", "class_"),
        serialization_alias="class",
    )
    property: str | None = None


class Scope(_Gold):
    stages: list[Stage]
    notes: str = ""


class UnresolvedMapping(_Gold):
    """A source mapping the builder could not attribute to base tables and columns (NPD:
    an R2RML term map whose SQL expression is not a plain column). Excluded from recall."""

    mapping: str  # e.g. the R2RML triples map IRI
    item: str  # the column, template or alias concerned
    reason: str


class SourceRef(_Gold):
    artefact: str  # manifest artefact id
    sha256: str


class GoldTrack(_Gold):
    scope: Scope
    terms: list[Term] = []
    hierarchy: list[Edge] = []
    related: list[Edge] = []
    classes: list[GoldClass] = []
    object_properties: list[ObjectProperty] = []
    datatype_properties: list[DatatypeProperty] = []
    mappings: list[Mapping] = []
    unresolved_mappings: list[UnresolvedMapping] = []
    # Gold class and property ids that the dataset's own queries use (FR-BEN-21).
    query_vocabulary: list[str] = []

    @model_validator(mode="after")
    def _consistent(self) -> "GoldTrack":
        term_ids = [t.id for t in self.terms]
        if len(term_ids) != len(set(term_ids)):
            raise ValueError("duplicate term id")
        known = set(term_ids)
        for edge in [*self.hierarchy, *self.related]:
            if edge.source not in known or edge.target not in known:
                raise ValueError(f"edge {edge.source} -> {edge.target} names an unknown term")
        class_ids = {c.id for c in self.classes}
        for prop in self.object_properties:
            if prop.domain not in class_ids or prop.range not in class_ids:
                raise ValueError(f"object property {prop.id} names an unknown class")
        for dprop in self.datatype_properties:
            if dprop.domain not in class_ids:
                raise ValueError(f"datatype property {dprop.id} names an unknown class")
        return self


class GoldFile(_Gold):
    schema_version: Literal[1] = GOLD_SCHEMA_VERSION
    gold_version: str  # bumped when a builder's output changes (spec §9)
    dataset: str
    sources: list[SourceRef]
    tracks: dict[str, GoldTrack]


def gold_json_schema() -> dict[str, Any]:
    schema = GoldFile.model_json_schema(by_alias=True)
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = "https://github.com/elcioabrahao/lakeloom/docs/schemas/bench-gold.schema.json"
    return schema


def dump_gold(gold: GoldFile, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = gold.model_dump(mode="json", by_alias=True, exclude_none=False)
    path.write_text(
        json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def schema_text() -> str:
    return json.dumps(gold_json_schema(), indent=2, sort_keys=True) + "\n"


if __name__ == "__main__":
    # Regenerate the committed schema:
    #   uv run --group bench python -m lakeloom_bench.gold.model \\
    #       > docs/schemas/bench-gold.schema.json
    print(schema_text(), end="")
