"""OMOP gold (FR-BEN-09): a schema track from the CDM specification and a value track from
the vocabulary tables in the data. The two are scored separately.

**Schema track**, over the loaded tables only:

- Terms:
  - one per documentation category (the top of the hierarchy);
  - one per table (definition: ``tableDescription``);
  - one per distinct business field name (definition: ``userGuidance``, else
    ``etlConventions``, taken from the field's home table: the table where it is the
    primary key, else the first table in specification order that documents it).
- Technical fields are left out of every part of the track (spec Q2). These are fields
  matching :data:`TECHNICAL_FIELD_PATTERNS` (``*_source_concept_id``,
  ``*_type_concept_id``); the list is configurable. ``*_source_value`` fields stay.
- Hierarchy: table → its category.
- Ontology: one class per table. A foreign key whose target table is loaded is an object
  property from the table's class to the target's; every other field is a datatype
  property with its XSD datatype.
- Mappings: table → table term and class; column → field term and property.

**Value track**, from the vocabulary data:

- Terms:
  - every concept that a CDM-schema table references in a ``*_concept_id`` column
    (non-zero) and that exists in ``concept``;
  - plus those concepts' ancestors that also exist in ``concept``. Ancestors are needed to
    have a hierarchy at all, since GiBleed ships a 444-concept subset.
  - Label ``concept_name``; alternative labels ``concept_synonym``.
- Hierarchy: the transitive reduction of ``concept_ancestor`` restricted to those terms.
  Only 19 rows with ``min_levels_of_separation = 1`` have both ends in the subset, while
  the reduced closure gives the direct edges between the concepts that are present.
- Related: ``concept_relationship`` rows whose ``relationship_id`` is in
  :data:`RELATED_RELATIONSHIPS` (hierarchical ones are already in the hierarchy). An
  inverse pair (``Maps to``/``Mapped from``) is kept once, in its forward direction.
"""

import re
from collections import defaultdict
from collections.abc import Iterable

import pyarrow as pa

from lakeloom_bench.datasets.manifest import DatasetEntry
from lakeloom_bench.datasets.omop import OmopSource
from lakeloom_bench.datasets.omop_spec import OmopField, OmopSpec, OmopTable
from lakeloom_bench.gold.model import (
    DatatypeProperty,
    Edge,
    GoldClass,
    GoldFile,
    GoldTrack,
    Mapping,
    ObjectProperty,
    Scope,
    SourceRef,
    Term,
)

__all__ = [
    "GOLD_VERSION",
    "RELATED_RELATIONSHIPS",
    "TECHNICAL_FIELD_PATTERNS",
    "build_omop_gold",
    "is_technical",
    "schema_track",
    "transitive_reduction",
    "value_track",
]

GOLD_VERSION = "omop-1"
TECHNICAL_FIELD_PATTERNS: tuple[str, ...] = (r".*_source_concept_id", r".*_type_concept_id")
# relationship_id -> inverse relationship_id (the inverse is dropped as a duplicate).
RELATED_RELATIONSHIPS: dict[str, str] = {"Maps to": "Mapped from"}

_XSD = {"integer": "integer", "float": "double", "date": "date", "datetime": "dateTime"}
_TABLE_CSV = "OMOP_CDMv5.3_Table_Level.csv"
_FIELD_CSV = "OMOP_CDMv5.3_Field_Level.csv"


def is_technical(field: str, patterns: Iterable[str] = TECHNICAL_FIELD_PATTERNS) -> bool:
    return any(re.fullmatch(p, field) for p in patterns)


def _label(name: str) -> str:
    return name.replace("_", " ")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def _xsd(datatype: str) -> str:
    kind = datatype.strip().lower()
    return "string" if kind.startswith("varchar") else _XSD[kind]


def _home(occurrences: list[tuple[OmopTable, OmopField]]) -> tuple[OmopTable, OmopField]:
    for table, field in occurrences:
        if field.primary_key:
            return table, field
    for table, field in occurrences:
        if field.user_guidance or field.etl_conventions:
            return table, field
    return occurrences[0]


def schema_track(
    spec: OmopSpec, loaded: list[str], technical: Iterable[str] = TECHNICAL_FIELD_PATTERNS
) -> GoldTrack:
    patterns = tuple(technical)
    tables = [t for t in spec.tables if t.name in set(loaded)]
    names = {t.name for t in tables}
    terms: list[Term] = []
    hierarchy: list[Edge] = []
    classes: list[GoldClass] = []
    object_properties: list[ObjectProperty] = []
    datatype_properties: list[DatatypeProperty] = []
    mappings: list[Mapping] = []

    for category in sorted({t.category for t in tables}):
        terms.append(
            Term(
                id=f"category:{_slug(category)}",
                pref_label=category,
                source="CommonDataModel rmd/cdm53.Rmd (table grouping)",
            )
        )
    occurrences: dict[str, list[tuple[OmopTable, OmopField]]] = defaultdict(list)
    for table in tables:
        term_id = f"table:{table.name}"
        class_id = f"class:{table.name}"
        terms.append(
            Term(
                id=term_id,
                pref_label=_label(table.name),
                definition=table.description,
                source=f"{_TABLE_CSV}#{table.name.upper()}",
            )
        )
        hierarchy.append(Edge(source=term_id, target=f"category:{_slug(table.category)}"))
        classes.append(GoldClass(id=class_id, label=_label(table.name), term=term_id))
        mappings.append(Mapping(table=table.name, term=term_id, class_=class_id))
        for field in table.fields:
            if is_technical(field.name, patterns):
                continue
            occurrences[field.name].append((table, field))
            prop_id = f"prop:{table.name}.{field.name}"
            if field.foreign_key and field.fk_table in names:
                object_properties.append(
                    ObjectProperty(
                        id=prop_id,
                        label=_label(field.name),
                        domain=class_id,
                        range=f"class:{field.fk_table}",
                    )
                )
            else:
                datatype_properties.append(
                    DatatypeProperty(
                        id=prop_id,
                        label=_label(field.name),
                        domain=class_id,
                        datatype=_xsd(field.datatype),
                    )
                )
            mappings.append(
                Mapping(
                    table=table.name,
                    column=field.name,
                    term=f"field:{field.name}",
                    property=prop_id,
                )
            )
    for name, found in occurrences.items():
        table, field = _home(found)
        terms.append(
            Term(
                id=f"field:{name}",
                pref_label=_label(name),
                definition=field.user_guidance or field.etl_conventions,
                source=f"{_FIELD_CSV}#{table.name.upper()}.{name}",
            )
        )
    return GoldTrack(
        scope=Scope(
            stages=["vocabulary", "map", "taxonomy", "ontology"],
            notes="CDM v5.3 specification; technical fields excluded: " + ", ".join(patterns),
        ),
        terms=sorted(terms, key=lambda t: t.id),
        hierarchy=sorted(hierarchy, key=lambda e: (e.source, e.target)),
        classes=sorted(classes, key=lambda c: c.id),
        object_properties=sorted(object_properties, key=lambda p: p.id),
        datatype_properties=sorted(datatype_properties, key=lambda p: p.id),
        mappings=sorted(mappings, key=lambda m: (m.table, m.column or "")),
    )


def transitive_reduction(pairs: Iterable[tuple[int, int]]) -> set[tuple[int, int]]:
    """Direct ``(descendant, ancestor)`` edges of a transitively closed relation."""
    ancestors: dict[int, set[int]] = defaultdict(set)
    for descendant, ancestor in pairs:
        if descendant != ancestor:
            ancestors[descendant].add(ancestor)
    return {
        (d, a)
        for d, ups in ancestors.items()
        for a in ups
        if not any(a in ancestors.get(mid, set()) for mid in ups if mid != a)
    }


def _ints(column: pa.ChunkedArray) -> list[int]:
    return [int(v) for v in column.to_pylist() if v is not None]


def value_track(source: OmopSource, related: dict[str, str] = RELATED_RELATIONSHIPS) -> GoldTrack:
    spec = source.spec
    loaded = set(source.tables())
    concept = source.read("concept").to_pylist()
    by_id = {int(r["concept_id"]): r for r in concept}

    referenced: set[int] = set()
    for table in spec.tables:
        if table.schema != "CDM" or table.name not in loaded:
            continue
        columns = [f.name for f in table.fields if f.name.endswith("concept_id")]
        if not columns:
            continue
        data = source.read(table.name)
        for column in columns:
            referenced.update(v for v in _ints(data.column(column)) if v != 0)
    referenced &= by_id.keys()

    ancestor_rows = source.read("concept_ancestor")
    closure = [
        (d, a)
        for d, a in zip(
            _ints(ancestor_rows.column("descendant_concept_id")),
            _ints(ancestor_rows.column("ancestor_concept_id")),
            strict=True,
        )
        if d in by_id and a in by_id and d != a
    ]
    members = set(referenced)
    members.update(a for d, a in closure if d in referenced)
    direct = transitive_reduction((d, a) for d, a in closure if d in members and a in members)

    synonyms: dict[int, set[str]] = defaultdict(set)
    for row in source.read("concept_synonym").to_pylist():
        cid = int(row["concept_id"])
        name = (row["concept_synonym_name"] or "").strip()
        if cid in members and name and name != by_id[cid]["concept_name"]:
            synonyms[cid].add(name)

    related_edges: set[tuple[int, int, str]] = set()
    inverse = {v: k for k, v in related.items()}
    for row in source.read("concept_relationship").to_pylist():
        rel = row["relationship_id"]
        a, b = int(row["concept_id_1"]), int(row["concept_id_2"])
        if a == b or a not in members or b not in members:
            continue
        if rel in related:
            related_edges.add((a, b, rel))
        elif rel in inverse:
            related_edges.add((b, a, inverse[rel]))

    terms = [
        Term(
            id=f"concept:{cid}",
            pref_label=by_id[cid]["concept_name"],
            alt_labels=sorted(synonyms.get(cid, set())),
            source=f"CONCEPT.csv#{cid} {by_id[cid]['vocabulary_id']}:{by_id[cid]['concept_code']}",
        )
        for cid in sorted(members)
    ]
    return GoldTrack(
        scope=Scope(
            stages=["vocabulary", "taxonomy", "thesaurus"],
            notes=(
                f"{len(referenced)} concepts referenced by CDM tables, "
                f"{len(members) - len(referenced)} ancestors added; hierarchy is the transitive "
                "reduction of concept_ancestor within these concepts; related: "
                + ", ".join(sorted(related))
            ),
        ),
        terms=terms,
        hierarchy=sorted(
            (Edge(source=f"concept:{d}", target=f"concept:{a}") for d, a in direct),
            key=lambda e: (e.source, e.target),
        ),
        related=sorted(
            (
                Edge(source=f"concept:{a}", target=f"concept:{b}", kind=rel)
                for a, b, rel in related_edges
            ),
            key=lambda e: (e.source, e.target, e.kind),
        ),
    )


def build_omop_gold(source: OmopSource, manifest_entry: DatasetEntry) -> GoldFile:
    return GoldFile(
        gold_version=GOLD_VERSION,
        dataset="omop",
        sources=[SourceRef(artefact=a.id, sha256=a.sha256) for a in manifest_entry.artefacts],
        tracks={
            "schema": schema_track(source.spec, source.tables()),
            "value": value_track(source),
        },
    )
