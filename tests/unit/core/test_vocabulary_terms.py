"""Rows of operator-declared vocabulary tables as terms (R-VOCAB, FR-PRO-01)."""

from test_dedupe import ASSETS, RETAIL, make, of
from test_mapper import POLICY, col, record, table

from lakeloom.core.dedupe import dedupe
from lakeloom.core.definitions import is_definition
from lakeloom.core.mapper import map_scan
from lakeloom.core.operations import AddConcept, AddRealization, ProposalOperation
from lakeloom.sources.models import VocabularyValues
from lakeloom.state.scans import ScannedTable


def vocabulary_table(
    name: str, rows: list[tuple[str, str]], parents: list[tuple[str, str]] | None = None
) -> ScannedTable:
    scanned = table(name, [col("code", "string", 0), col("label", "string", 1)])
    scanned.vocabulary = VocabularyValues(
        code_column="code", label_column="label", rows=rows, parents=parents or []
    )
    return scanned


def values(ops: list[ProposalOperation]) -> list[AddConcept]:
    return [o for o in ops if isinstance(o, AddConcept) and "R-VOCAB" in o.rule_ids]


def test_each_row_becomes_a_term_under_the_table_concept() -> None:
    ops = map_scan(record(vocabulary_table("gender", [("M", "Male"), ("F", "Female")])), POLICY)
    terms = values(ops.operations)

    assert [(t.name, t.parent, t.display_name) for t in terms] == [
        ("Male", "Gender", "Male"),
        ("Female", "Gender", "Female"),
    ]
    first = terms[0]
    assert first.description is not None and not is_definition(first.description.text)
    assert "M" in first.description.text
    assert [(e.kind, e.ref, e.detail) for e in first.evidence] == [
        ("column", "sales.gender.label", "code=M")
    ]
    assert ops.operations.index(first) > ops.operations.index(
        next(o for o in ops.operations if isinstance(o, AddConcept) and o.name == "Gender")
    )


def test_hierarchy_parents_come_first_and_one_parent_each() -> None:
    rows = [("8507", "MALE"), ("1", "Gender"), ("9", "Visit"), ("8532", "FEMALE"), ("2", "Sex")]
    parents = [("8507", "1"), ("8532", "1"), ("8507", "2")]
    result = map_scan(record(vocabulary_table("concept", rows, parents)), POLICY)
    terms = values(result.operations)

    assert [(t.name, t.parent) for t in terms] == [
        ("Gender", "Concept"),
        ("Visit", "Concept"),
        ("Sex", "Concept"),
        ("MALE", "Gender"),
        ("FEMALE", "Gender"),
    ]
    assert any("more than one parent" in w for w in result.warnings)


def test_a_parent_cycle_is_cut_with_a_warning() -> None:
    rows = [("a", "Alpha"), ("b", "Beta")]
    result = map_scan(record(vocabulary_table("letters", rows, [("a", "b"), ("b", "a")])), POLICY)
    terms = {t.name: t.parent for t in values(result.operations)}
    assert set(terms) == {"Alpha", "Beta"}
    assert "Letter" in terms.values()
    assert any("cycle" in w for w in result.warnings)


def test_long_repeated_labels_still_make_valid_distinct_names() -> None:
    # Live OMOP concept labels can be long and repeat under different codes; the
    # collision suffix must not push a name past the 128-character limit.
    label = ("Ethinyl Estradiol 0.035 MG / Norethindrone 0.5 MG " * 6)[:255]  # OMOP's limit
    rows = [("1", label), ("2", label), ("3", label)]
    terms = values(map_scan(record(vocabulary_table("drug", rows)), POLICY).operations)

    names = [t.name for t in terms]
    assert len(set(names)) == 3
    assert all(len(n) <= 128 for n in names)
    # The first keeps the label; the repeats name their code, cut to fit 256 characters.
    shown = [t.display_name or "" for t in terms]
    assert shown[0] == label
    assert [s[-4:] for s in shown[1:]] == [" (2)", " (3)"]
    assert all(len(s) <= 256 for s in shown) and len(set(shown)) == 3


def test_a_repeated_label_names_its_code() -> None:
    rows = [("1118088", "Celecoxib"), ("44923712", "Celecoxib")]
    terms = values(map_scan(record(vocabulary_table("drug", rows)), POLICY).operations)
    assert [(t.name, t.display_name) for t in terms] == [
        ("Celecoxib", "Celecoxib"),
        ("Celecoxib2", "Celecoxib (44923712)"),
    ]


async def test_second_pass_drops_values_that_exist_and_keeps_new_children() -> None:
    turtle = RETAIL + (
        "r:Male a <http://www.w3.org/2004/02/skos/core#Concept> ; "
        '<http://www.w3.org/2004/02/skos/core#prefLabel> "Male" ; '
        '<https://open-metadata.org/ontology/fullyQualifiedName> "retail.Gender.Male" .\n'
    )
    models, om = make({"retail": turtle})
    ops = map_scan(
        record(vocabulary_table("gender", [("M", "Male"), ("B", "Boy")], [("B", "M")])), POLICY
    ).operations

    async def none(_: str) -> dict[str, str]:
        return {}

    res = await dedupe(
        ops, model="retail", models=models, om=om.client, pending=none, asset_by_table=ASSETS
    )

    names = {c.name: c.parent for c in of(res, AddConcept)}
    assert "Male" not in names
    assert names["Boy"] == "Male"  # same-model refs are bare names (dedupe _Target.ref)
    assert [m.candidate_fqn for m in res.matches] == ["retail.Gender.Male"]
    assert not [r for r in of(res, AddRealization) if r.concept == "retail.Gender.Male"]
    assert not any("Male" in w and "kept as new" in w for w in res.warnings)
