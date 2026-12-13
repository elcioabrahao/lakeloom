"""Predictions: a run's exports turned into the gold's shape (FR-BEN-16).

The primary source is the RDF export ``model.ttl``, parsed with rdflib:

- ``skos:Concept``s are terms (``skos:prefLabel``, ``skos:altLabel``, ``skos:definition``);
- ``skos:broader`` / ``skos:narrower`` give the hierarchy;
- ``skos:related`` gives the related pairs (undirected);
- ``owl:Class``, ``owl:ObjectProperty`` and ``owl:DatatypeProperty`` with ``rdfs:domain`` and
  ``rdfs:range`` give the ontology.

Only IRIs under the model's base IRI count; blank nodes and external vocabulary do not.

Mappings come from the MAP export (``map.json``): its ``implementation_layer`` maps
``"<om fqn>[.<column>]"`` to a concept FQN ``<model>.<Name>``. RDF has no MAP, which is why
that CSV-like source is used there (FR-BEN-16: other exports only for what RDF lacks).

Every item keeps ``ref``, the IRI or MAP key it came from.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from rdflib import OWL, RDF, RDFS, SKOS, Graph, Literal, URIRef

__all__ = [
    "PClass",
    "PDatatypeProperty",
    "PMapping",
    "PObjectProperty",
    "PTerm",
    "Prediction",
    "read_prediction",
]


@dataclass(frozen=True)
class PTerm:
    id: str
    pref_label: str
    alt_labels: tuple[str, ...]
    definition: str | None
    ref: str


@dataclass(frozen=True)
class PClass:
    id: str
    label: str
    ref: str


@dataclass(frozen=True)
class PObjectProperty:
    id: str
    label: str
    domain: str | None
    range: str | None
    ref: str


@dataclass(frozen=True)
class PDatatypeProperty:
    id: str
    label: str
    domain: str | None
    datatype: str | None
    ref: str


@dataclass(frozen=True)
class PMapping:
    table: str
    column: str | None
    concept: str  # term id
    ref: str


@dataclass
class Prediction:
    base: str
    terms: list[PTerm] = field(default_factory=list[PTerm])
    hierarchy: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])  # child, parent
    related: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])  # sorted pair
    classes: list[PClass] = field(default_factory=list[PClass])
    object_properties: list[PObjectProperty] = field(default_factory=list[PObjectProperty])
    datatype_properties: list[PDatatypeProperty] = field(default_factory=list[PDatatypeProperty])
    mappings: list[PMapping] = field(default_factory=list[PMapping])


def _local(iri: str, base: str) -> str:
    return iri[len(base) :] if iri.startswith(base) else iri


def _text(graph: Graph, subject: URIRef, predicate: URIRef) -> str | None:
    values = sorted(str(o) for o in graph.objects(subject, predicate) if isinstance(o, Literal))
    return values[0] if values else None


def _base(graph: Graph, model: str) -> str:
    for ontology in graph.subjects(RDF.type, OWL.Ontology):
        iri = str(ontology)
        if iri.rstrip("/").endswith(f"/{model}"):
            return iri.rstrip("/") + "/"
    for concept in graph.subjects(RDF.type, SKOS.Concept):
        iri = str(concept)
        marker = f"/ontology/{model}/"
        if marker in iri:
            return iri[: iri.index(marker) + len(marker)]
    return ""


def read_prediction(exports: Path, model: str) -> Prediction:
    graph = Graph()
    ttl = exports / "model.ttl"
    if ttl.exists():
        graph.parse(ttl, format="turtle")
    base = _base(graph, model)
    own = lambda node: isinstance(node, URIRef) and bool(base) and str(node).startswith(base)  # noqa: E731
    pred = Prediction(base=base)

    for concept in sorted({c for c in graph.subjects(RDF.type, SKOS.Concept) if own(c)}, key=str):
        if not isinstance(concept, URIRef):
            continue
        local = _local(str(concept), base)
        pred.terms.append(
            PTerm(
                id=local,
                pref_label=_text(graph, concept, SKOS.prefLabel) or local,
                alt_labels=tuple(sorted(str(o) for o in graph.objects(concept, SKOS.altLabel))),
                definition=_text(graph, concept, SKOS.definition),
                ref=str(concept),
            )
        )
    edges: set[tuple[str, str]] = set()
    for child, parent in graph.subject_objects(SKOS.broader):
        if own(child) and own(parent):
            edges.add((_local(str(child), base), _local(str(parent), base)))
    for parent, child in graph.subject_objects(SKOS.narrower):
        if own(child) and own(parent):
            edges.add((_local(str(child), base), _local(str(parent), base)))
    pred.hierarchy = sorted(edges)
    pairs: set[tuple[str, str]] = set()
    for a, b in graph.subject_objects(SKOS.related):
        if own(a) and own(b) and a != b:
            x, y = sorted((_local(str(a), base), _local(str(b), base)))
            pairs.add((x, y))
    pred.related = sorted(pairs)

    for cls in sorted({c for c in graph.subjects(RDF.type, OWL.Class) if own(c)}, key=str):
        if not isinstance(cls, URIRef):
            continue
        local = _local(str(cls), base)
        label = _text(graph, cls, RDFS.label) or _text(graph, cls, SKOS.prefLabel) or local
        pred.classes.append(PClass(id=local, label=label, ref=str(cls)))

    def _ref(node: object) -> str | None:
        return _local(str(node), base) if own(node) else (str(node) if node is not None else None)

    for prop in sorted(
        {p for p in graph.subjects(RDF.type, OWL.ObjectProperty) if own(p)}, key=str
    ):
        if not isinstance(prop, URIRef):
            continue
        local = _local(str(prop), base)
        pred.object_properties.append(
            PObjectProperty(
                id=local,
                label=_text(graph, prop, RDFS.label) or local.rsplit(".", 1)[-1],
                domain=_ref(next(iter(sorted(graph.objects(prop, RDFS.domain), key=str)), None)),
                range=_ref(next(iter(sorted(graph.objects(prop, RDFS.range), key=str)), None)),
                ref=str(prop),
            )
        )
    for prop in sorted(
        {p for p in graph.subjects(RDF.type, OWL.DatatypeProperty) if own(p)}, key=str
    ):
        if not isinstance(prop, URIRef):
            continue
        local = _local(str(prop), base)
        datatype = next(iter(sorted(graph.objects(prop, RDFS.range), key=str)), None)
        pred.datatype_properties.append(
            PDatatypeProperty(
                id=local,
                label=_text(graph, prop, RDFS.label) or local.rsplit(".", 1)[-1],
                domain=_ref(next(iter(sorted(graph.objects(prop, RDFS.domain), key=str)), None)),
                datatype=str(datatype).rsplit("#", 1)[-1] if datatype is not None else None,
                ref=str(prop),
            )
        )

    map_file = exports / "map.json"
    if map_file.exists():
        layer: dict[str, str] = (
            json.loads(map_file.read_text(encoding="utf-8")).get("implementation_layer") or {}
        )
        for key, concept_fqn in sorted(layer.items()):
            parts = key.split(".")
            # <service>.<database>.<schema>.<table>[.<column>]
            table, column = (parts[3], None) if len(parts) == 4 else (parts[3], ".".join(parts[4:]))
            concept = concept_fqn.split(".", 1)[1] if "." in concept_fqn else concept_fqn
            pred.mappings.append(PMapping(table=table, column=column, concept=concept, ref=key))
    return pred
