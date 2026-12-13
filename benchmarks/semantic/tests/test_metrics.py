"""Per-stage metrics on a hand-built gold and prediction (spec §7, NFR-BEN-07).

Every expected number below is worked out by hand in the comments.
"""

import pytest

from lakeloom_bench.gold.model import (
    DatatypeProperty,
    Edge,
    GoldClass,
    GoldTrack,
    Mapping,
    ObjectProperty,
    Scope,
    Term,
)
from lakeloom_bench.score.metrics import (
    StageInputs,
    closure,
    datatype_family,
    depth,
    prf,
    score_track,
    templated_definitions,
)
from lakeloom_bench.score.normalise import Normaliser
from lakeloom_bench.score.predict import (
    PClass,
    PDatatypeProperty,
    PMapping,
    PObjectProperty,
    Prediction,
    PTerm,
)

GOLD = GoldTrack(
    scope=Scope(stages=["vocabulary", "map", "taxonomy", "thesaurus", "ontology"]),
    terms=[
        Term(id="t:person", pref_label="person", source="s"),
        Term(id="t:visit", pref_label="visit occurrence", source="s"),
        Term(id="f:pid", pref_label="person id", alt_labels=["patient id"], source="s"),
        Term(id="cat:c", pref_label="clinical data", source="s"),
    ],
    hierarchy=[Edge(source="t:person", target="cat:c"), Edge(source="t:visit", target="cat:c")],
    related=[Edge(source="t:visit", target="t:person", kind="rel")],
    classes=[
        GoldClass(id="C:person", label="person"),
        GoldClass(id="C:visit", label="visit occurrence"),
    ],
    object_properties=[
        ObjectProperty(id="op1", label="person id", domain="C:visit", range="C:person")
    ],
    datatype_properties=[
        DatatypeProperty(id="dp1", label="year of birth", domain="C:person", datatype="integer"),
        DatatypeProperty(id="dp2", label="visit start date", domain="C:visit", datatype="date"),
    ],
    mappings=[
        Mapping(table="person", term="t:person", class_="C:person"),
        Mapping(table="person", column="person_id", term="f:pid"),
        Mapping(table="visit", term="t:visit", class_="C:visit"),
    ],
)

PRED = Prediction(
    base="http://x/",
    terms=[
        PTerm("Person", "Person", (), "A human being.", "r"),
        PTerm("VisitOccurrence", "VisitOccurrence", (), None, "r"),
        PTerm("PatientNumber", "Patient Number", ("patient id",), None, "r"),
        PTerm("Foo", "Foo", (), None, "r"),
    ],
    hierarchy=[("VisitOccurrence", "Person")],
    related=[("Person", "VisitOccurrence")],
    classes=[
        PClass("Person", "Person", "r"),
        PClass("VisitOccurrence", "VisitOccurrence", "r"),
        PClass("Bar", "Bar", "r"),
    ],
    object_properties=[
        PObjectProperty("VisitOccurrence.hasPerson", "hasPerson", "VisitOccurrence", "Person", "r"),
        PObjectProperty("Person.hasBar", "hasBar", "Person", "Bar", "r"),
    ],
    datatype_properties=[
        PDatatypeProperty("Person.year_of_birth", "year_of_birth", "Person", "int", "r"),
        PDatatypeProperty(
            "VisitOccurrence.visit_start_date",
            "visit_start_date",
            "VisitOccurrence",
            "dateTime",
            "r",
        ),
    ],
    mappings=[
        PMapping("person", "person_id", "PatientNumber", "r"),
        PMapping("visit", None, "VisitOccurrence", "r"),
    ],
)

INPUTS = StageInputs(
    reports={
        "build_map": {"total_columns": 4, "mapped_columns": 1},
        "validate_map": {"error_count": 0, "warning_count": 2},
        "get_annotation_stats": {"total_concepts": 4, "with_scope_note": 1, "deprecated": 0},
        "validate_thesaurus": {"error_count": 0, "warning_count": 3},
        "validate_model": {"conforms": True, "counts": {"error": 0}},
    },
    glossary_quality={"defined_ratio": 0.25},
    shacl={"shapes_parse": True},
)


@pytest.fixture(scope="module")
def stages() -> dict[str, dict[str, object]]:
    return score_track(GOLD, PRED, Normaliser(), INPUTS)["stages"]


def _f(block: object) -> tuple[object, object, object]:
    assert isinstance(block, dict)
    return block["precision"], block["recall"], block["f1"]  # pyright: ignore[reportUnknownVariableType]


def test_prf_conventions() -> None:
    assert prf(1, 2, 4) == {
        "tp": 1,
        "predicted": 2,
        "gold": 4,
        "precision": 0.5,
        "recall": 0.25,
        "f1": 0.3333,
    }
    assert _f(prf(0, 0, 3)) == (None, 0.0, 0.0)  # nothing predicted: all missed
    assert _f(prf(0, 2, 0)) == (0.0, None, 0.0)  # empty gold: all wrong
    assert _f(prf(0, 0, 0)) == (None, None, None)  # not measurable


def test_graph_helpers() -> None:
    assert closure({("a", "b"), ("b", "c")}) == {("a", "b"), ("b", "c"), ("a", "c")}
    assert depth({("a", "b"), ("b", "c"), ("x", "c")}) == 2
    assert depth({("a", "b"), ("b", "a")}) == 1  # cycle cut
    assert datatype_family("xsd:int") == datatype_family("integer") == "integer"
    assert datatype_family("http://www.w3.org/2001/XMLSchema#double") == "decimal"
    assert datatype_family(None) is None


def test_stage_1_vocabulary(stages: dict[str, dict[str, object]]) -> None:
    s1 = stages["1_vocabulary"]
    # Person↔t:person (tier 1), VisitOccurrence↔t:visit (1), PatientNumber↔f:pid (2, alt
    # label "patient id"); Foo unmatched. 3 of 4 predicted, 3 of 4 gold.
    assert _f(s1["terms_strict"]) == (0.75, 0.75, 0.75)
    assert s1["match_tiers_relaxed"] == {"1": 2, "2": 1, "3": 0, "4": 0}
    assert s1["definition_coverage"] == 0.25  # only Person
    assert s1["substantive_definition_coverage"] == 0.25
    assert s1["synonym_recall"] == 1.0  # the one gold alt label is found
    assert s1["duplicate_rate"] == 0.0
    assert s1["lakeloom_glossary_quality"] == {"defined_ratio": 0.25}


def test_stage_2_map(stages: dict[str, dict[str, object]]) -> None:
    s2 = stages["2_map"]
    # One predicted column mapping person.person_id → PatientNumber, aligned to f:pid, the
    # gold term of that column: 1/1 predicted, 1/1 gold column.
    assert _f(s2["column_mappings_strict"]) == (1.0, 1.0, 1.0)
    assert s2["table_coverage"] == 1.0  # person (column) and visit (table) both mapped
    assert s2["columns_realized"] == 0.25
    assert s2["validate_map"] == {"errors": 0, "warnings": 2}


def test_stage_3_taxonomy(stages: dict[str, dict[str, object]]) -> None:
    s3 = stages["3_taxonomy"]
    # Predicted visit→person is not a gold edge (gold: person→cat, visit→cat).
    assert _f(s3["edges_strict"]) == (0.0, 0.0, 0.0)
    assert _f(s3["edges_ancestor_relaxed"]) == (0.0, 0.0, 0.0)
    assert s3["inverted_edges"] == 0
    assert s3["orphan_rate"] == 0.5  # PatientNumber and Foo have no edge
    assert (s3["depth_predicted"], s3["depth_gold"]) == (1, 1)


def test_stage_4_thesaurus(stages: dict[str, dict[str, object]]) -> None:
    s4 = stages["4_thesaurus"]
    assert _f(s4["related_strict"]) == (1.0, 1.0, 1.0)  # Person-VisitOccurrence, undirected
    assert _f(s4["synonyms_strict"]) == (1.0, 1.0, 1.0)  # (f:pid, "patient id")
    assert s4["scope_note_coverage"] == 0.25
    assert s4["validate_thesaurus"] == {"errors": 0, "warnings": 3}


def test_stage_5_ontology(stages: dict[str, dict[str, object]]) -> None:
    s5 = stages["5_ontology"]
    assert _f(s5["classes_strict"]) == (0.6667, 1.0, 0.8)  # Bar is extra
    # hasPerson: domain visit, range person, as op1; hasBar has no gold counterpart.
    assert _f(s5["object_properties_strict"]) == (0.5, 1.0, 0.6667)
    assert s5["object_property_domain_range_accuracy"] is None  # no label-level match
    # Both datatype properties match by domain and label; only year_of_birth has the
    # gold's datatype family (dateTime vs date): accuracy 1/2.
    assert _f(s5["datatype_properties_strict"]) == (1.0, 1.0, 1.0)
    assert s5["datatype_accuracy"] == 0.5
    assert s5["shacl"] == {"shapes_parse": True}


def test_stages_follow_track_scope() -> None:
    value = GOLD.model_copy(update={"scope": Scope(stages=["vocabulary", "taxonomy"])})
    assert set(score_track(value, PRED, Normaliser(), INPUTS)["stages"]) == {
        "1_vocabulary",
        "3_taxonomy",
    }


def test_templated_definitions_are_found() -> None:
    terms = [
        PTerm("A", "A", (), "Concept derived from table lake.cdm.a.", "r"),
        PTerm("B", "B", (), "Concept derived from table lake.cdm.b.", "r"),
        PTerm("C", "C", (), "Concept derived from table lake.cdm.c.", "r"),
        PTerm("D", "D", (), "A real definition of D.", "r"),
    ]
    assert templated_definitions(terms, Normaliser()) == {"A", "B", "C"}
