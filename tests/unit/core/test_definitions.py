"""Placeholder definitions are not definitions (benchmark finding 3, ADR 0019)."""

from rdflib import Graph, Literal, URIRef
from rdflib.namespace import RDF, SKOS

from lakeloom.core.definitions import is_definition, placeholder_definition
from lakeloom.core.deliverables import ConceptEntry, quality_score
from lakeloom.core.thesaurus import validate_ansi_z39

PLACEHOLDER = placeholder_definition("omop_l0.cdm.person")


def test_placeholder_is_the_mapper_text_and_not_a_definition() -> None:
    assert PLACEHOLDER == "Concept derived from table omop_l0.cdm.person."
    assert not is_definition(PLACEHOLDER)
    assert not is_definition("  ")
    assert not is_definition(None)
    assert is_definition("A person whose records are in the database.")
    # Only the exact mapper text counts as a placeholder.
    assert is_definition("Concept derived from table person and its visits, kept daily.")


def _entry(label: str, definition: str | None) -> ConceptEntry:
    return ConceptEntry(iri=f"urn:x:{label}", fqn=f"m.{label}", label=label, definition=definition)


def test_quality_score_does_not_count_placeholders_as_defined() -> None:
    q = quality_score([_entry("Person", PLACEHOLDER), _entry("Visit", "A care encounter.")])
    assert (q.total, q.defined) == (2, 1)
    assert q.undefined == ("Person",)


def test_thesaurus_report_does_not_count_placeholders() -> None:
    g = Graph()
    for name, text in (("Person", PLACEHOLDER), ("Visit", "A care encounter.")):
        node = URIRef(f"urn:x:{name}")
        g.add((node, RDF.type, SKOS.Concept))
        g.add((node, SKOS.definition, Literal(text)))
    assert validate_ansi_z39(g).concepts_with_definition == 1
