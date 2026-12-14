"""Term normalisation (FR-BEN-17) and alignment (FR-BEN-18)."""

from pathlib import Path

import pytest

from lakeloom_bench.score.align import Item, align, best_candidates
from lakeloom_bench.score.normalise import Normaliser, jaccard, load_abbreviations, singular

N = Normaliser()


@pytest.mark.parametrize(
    ("label", "tokens"),
    [
        ("VisitOccurrence", ("visit", "occurrence")),
        ("visit_occurrences", ("visit", "occurrence")),
        ("Visit Occurrence", ("visit", "occurrence")),
        ("hasLocation", ("has", "location")),
        ("HTTPServer", ("http", "server")),
        ("care-sites", ("care", "site")),
        ("\uff30\uff45\uff52\uff53\uff4f\uff4e", ("person",)),  # NFKC folds full-width
        ("Office of the Director", ("office", "director")),
        ("of the", ("of", "the")),  # only stop words: kept
        ("drug_strength_2", ("drug", "strength", "2")),
    ],
)
def test_fr_ben_17_tokens(label: str, tokens: tuple[str, ...]) -> None:
    assert N.tokens(label) == tokens


@pytest.mark.parametrize(
    ("word", "single"),
    [
        ("categories", "category"),
        ("classes", "class"),
        ("boxes", "box"),
        ("status", "status"),
        ("analysis", "analysis"),
        ("bus", "bus"),
        ("gas", "gas"),
        ("ids", "ids"),
        ("persons", "person"),
    ],
)
def test_fr_ben_17_singular(word: str, single: str) -> None:
    assert singular(word) == single


def test_fr_ben_17_abbreviations_and_prefixes(tmp_path: Path) -> None:
    path = tmp_path / "npd.csv"
    path.write_text("abbreviation,expansion\nwlb,wellbore\nfcl,facility\n", encoding="utf-8")
    norm = Normaliser(abbreviations=load_abbreviations(path), prefixes=("tbl",))
    assert norm.tokens("wlbNpdidWellbore") == ("wellbore", "npdid", "wellbore")
    assert norm.key("tbl_fcl_kind") == "facility kind"
    assert norm.key("tbl") == "tbl"  # a prefix alone is kept


def test_fr_ben_17_jaccard() -> None:
    assert jaccard(("a", "b"), ("b", "c")) == pytest.approx(1 / 3)
    assert jaccard((), ()) == 0.0


def test_fr_ben_18_tiers_and_strictness() -> None:
    gold = [
        Item("g:person", ("person",)),
        Item("g:pid", ("person id", "patient id")),
        Item("g:visit", ("visit occurrence detail record",)),
        Item("g:loc", ("location",), frozenset({("location", None)})),
    ]
    pred = [
        Item("Person", ("Person",)),
        Item("PatientNumber", ("Patient Number", "patient id")),
        Item("VisitOccurrenceDetail", ("VisitOccurrenceDetailRecords",)),
        Item("Place", ("Place",), frozenset({("location", None)})),
    ]
    strict = {(m.pred, m.gold, m.tier) for m in align(pred, gold, N, strict=True)}
    # Plural and camelCase normalise away: "VisitOccurrenceDetailRecords" is tier 1.
    assert strict == {
        ("Person", "g:person", 1),
        ("PatientNumber", "g:pid", 2),
        ("VisitOccurrenceDetail", "g:visit", 1),
    }
    relaxed = {(m.pred, m.gold, m.tier) for m in align(pred, gold, N, strict=False)}
    assert relaxed == strict | {("Place", "g:loc", 4)}


def test_fr_ben_18_jaccard_tier_respects_threshold() -> None:
    gold = [Item("g", ("drug exposure record",))]
    pred = [Item("p", ("drug exposure",))]  # J = 2/3
    assert align(pred, gold, N, strict=False) == []
    matches = align(pred, gold, N, strict=False, threshold=0.6)
    assert [(m.tier, m.score) for m in matches] == [(3, pytest.approx(2 + 1 / 3))]


def test_fr_ben_18_assignment_is_one_to_one_and_deterministic() -> None:
    gold = [Item("g1", ("person",)), Item("g2", ("persons",))]  # both normalise to "person"
    pred = [Item("b", ("Person",)), Item("a", ("person",)), Item("c", ("people",))]
    first = align(pred, gold, N, strict=True)
    assert len(first) == 2
    assert len({m.gold for m in first}) == 2 and len({m.pred for m in first}) == 2
    assert align(list(reversed(pred)), list(reversed(gold)), N, strict=True) == first


def test_fr_ben_18_best_candidates_expose_duplicates() -> None:
    gold = [Item("g", ("person",))]
    pred = [Item("a", ("Person",)), Item("b", ("persons",)), Item("c", ("thing",))]
    assert best_candidates(pred, gold, N) == {"a": "g", "b": "g"}
