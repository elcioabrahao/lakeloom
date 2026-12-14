"""Findings (FR-BEN-26, -27) and the regression gate (FR-BEN-29)."""

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from lakeloom_bench.gold.model import (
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
from lakeloom_bench.report.baseline import (
    VersionMismatchError,
    baseline_as_results,
    baseline_from_results,
    check,
    compare,
    scores,
)
from lakeloom_bench.report.findings import (
    CAUSES,
    Finding,
    classify_run,
    group_findings,
    render_findings,
)

MODEL = "bench_omop_l0"
BASE = f"http://localhost:8000/ontology/{MODEL}/"

GOLD = GoldFile(
    gold_version="omop-test",
    dataset="omop",
    sources=[SourceRef(artefact="a", sha256="0" * 64)],
    tracks={
        "schema": GoldTrack(
            scope=Scope(stages=["vocabulary", "map", "taxonomy", "ontology"]),
            terms=[
                Term(id="category:clinical_data", pref_label="Clinical Data", source="s"),
                Term(id="table:person", pref_label="person", source="s"),
                Term(id="table:visit", pref_label="visit", source="s"),
                Term(id="field:year_of_birth", pref_label="year of birth", source="s"),
            ],
            hierarchy=[Edge(source="table:person", target="category:clinical_data")],
            classes=[
                GoldClass(id="C:person", label="person"),
                GoldClass(id="C:visit", label="visit"),
            ],
            object_properties=[
                ObjectProperty(
                    id="prop:visit.person_id", label="person id", domain="C:visit", range="C:person"
                )
            ],
            mappings=[
                Mapping(table="person", term="table:person", class_="C:person"),
                Mapping(table="person", column="year_of_birth", term="field:year_of_birth"),
                Mapping(
                    table="visit",
                    column="person_id",
                    term="field:person_id",
                    property="prop:visit.person_id",
                ),
            ],
        ),
        "value": GoldTrack(
            scope=Scope(stages=["vocabulary"]),
            terms=[Term(id="concept:1", pref_label="Inpatient Visit", source="CONCEPT.csv#1")],
        ),
    },
)

TTL = f"""
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <{BASE}> .
<{BASE[:-1]}> a owl:Ontology .
ex:Person a skos:Concept, owl:Class ; skos:prefLabel "Person" ;
    skos:definition "Concept derived from table omop_l0.cdm.person." .
ex:Persons a skos:Concept ; skos:prefLabel "Persons" ;
    skos:definition "Concept derived from table omop_l0.cdm.persons." .
ex:Visit a skos:Concept, owl:Class ; skos:prefLabel "Visit" ;
    skos:definition "Concept derived from table omop_l0.cdm.visit." .
ex:Person.year_of_birth a owl:DatatypeProperty ; rdfs:label "year_of_birth" ;
    rdfs:domain ex:Person ; rdfs:range xsd:int .
ex:Person.gender_source_concept_id a owl:DatatypeProperty ; rdfs:label "gender_source_concept_id" ;
    rdfs:domain ex:Person ; rdfs:range xsd:int .
ex:Visit.person_id a owl:DatatypeProperty ; rdfs:label "person_id" ;
    rdfs:domain ex:Visit ; rdfs:range xsd:int .
"""


def _run(root: Path, **extra: Any) -> Path:
    folder = root / "omop_l0_deterministic_r1"
    (folder / "exports").mkdir(parents=True)
    (folder / "exports" / "model.ttl").write_text(TTL, encoding="utf-8")
    (folder / "exports" / "map.json").write_text(json.dumps({"implementation_layer": {}}), "utf-8")
    run = {
        "dataset": "omop",
        "level": "L0",
        "mode": "deterministic",
        "model": MODEL,
        "status": "completed",
        "reviews": [],
        **extra,
    }
    (folder / "run.json").write_text(json.dumps(run), encoding="utf-8")
    return folder


def _by_cause(findings: list[Finding]) -> dict[tuple[str, str, str], list[str]]:
    out: dict[tuple[str, str, str], list[str]] = {}
    for f in findings:
        out.setdefault((f.stage, f.side, f.cause), []).append(f.item)
    return out


def test_fr_ben_26_root_causes(tmp_path: Path) -> None:
    found = _by_cause(classify_run(_run(tmp_path), GOLD, tmp_path))
    assert found[("1_vocabulary", "missed", "other:grouping_not_inferred")] == [
        "category:clinical_data"
    ]
    assert found[("1_vocabulary", "missed", "other:column_as_attribute")] == ["field:year_of_birth"]
    assert found[("1_vocabulary", "missed", "value_level_semantics")] == ["concept:1"]
    assert found[("1_vocabulary", "extra", "duplicate_concept")] == [
        "Persons"
    ]  # competes with Person
    assert sorted(found[("1_vocabulary", "missed", "no_comment")]) == ["Person", "Visit"]
    assert found[("3_taxonomy", "missed", "missing_relation")] == [
        "table:person -> category:clinical_data"
    ]
    assert found[("2_map", "missed", "other:no_realizations")] == ["2 columns"]
    assert found[("5_ontology", "missed", "no_key")] == ["prop:visit.person_id"]  # L0: no keys
    assert found[("5_ontology", "extra", "technical_column_promoted")] == [
        "Person.gender_source_concept_id"
    ]
    assert found[("5_ontology", "extra", "other:fk_column_as_attribute")] == ["Visit.person_id"]
    assert all(f.cause in CAUSES for f in classify_run(_run(tmp_path / "again"), GOLD, tmp_path))


def test_fr_ben_26_failed_runs_and_reviews(tmp_path: Path) -> None:
    failed = classify_run(
        _run(
            tmp_path,
            status="failed",
            stopped_at="review",
            error={"code": "conflict", "message": "x"},
            reviews=[
                {
                    "proposal_id": "prop_1",
                    "outcome": "error:upstream_unavailable",
                    "message": "exists",
                }
            ],
        ),
        GOLD,
        tmp_path,
    )
    assert {f.cause for f in failed} == {"tool_error"}
    assert any(f.stage == "review" and "upstream_unavailable" in f.evidence for f in failed)
    budget = classify_run(
        _run(tmp_path / "b", agent={"outcome": {"status": "budget_exhausted"}}), GOLD, tmp_path
    )
    stopped = [f for f in budget if f.cause == "budget_exhausted"]
    assert [(f.stage, f.metric) for f in stopped] == [("run", "agent")]  # one finding per run
    assert any(f.cause == "no_key" for f in budget)  # the misses keep their own causes


def _results(
    f1: float = 0.5, version: str = "1", level: str = "L0", mode: str = "deterministic"
) -> dict[str, Any]:
    return {
        "session": "s",
        "scorer_version": version,
        "gold_versions": {"omop": "omop-test"},
        "runs": [
            {
                "run": f"omop_{level.lower()}_{mode}_r1",
                "dataset": "omop",
                "level": level,
                "mode": mode,
                "tracks": {
                    "schema": {
                        "stages": {
                            "1_vocabulary": {
                                "terms_strict": {
                                    "tp": 1,
                                    "predicted": 2,
                                    "gold": 2,
                                    "precision": 0.5,
                                    "recall": 0.5,
                                    "f1": f1,
                                },
                                "terms_relaxed": {
                                    "tp": 1,
                                    "predicted": 2,
                                    "gold": 2,
                                    "precision": 0.5,
                                    "recall": 0.5,
                                    "f1": f1,
                                },
                            }
                        }
                    }
                },
            }
        ],
    }


def test_fr_ben_27_groups_ranked_by_f1_gain() -> None:
    base: dict[str, Any] = {
        "run": "omop_l0_deterministic_r1",
        "dataset": "omop",
        "level": "L0",
        "mode": "deterministic",
        "track": "schema",
        "stage": "1_vocabulary",
        "metric": "terms",
        "evidence": "",
    }
    findings = [
        Finding(**base, side="missed", cause="abbreviated_name", item="a"),
        Finding(**base, side="extra", cause="duplicate_concept", item="b"),
    ]
    groups = group_findings(findings, _results())
    # tp 1 of 2 predicted, 2 gold: F1 0.5. Fixing the miss: tp 2, pred 3 -> F1 0.8 (+0.3);
    # dropping the extra: tp 1, pred 1 -> F1 0.667 (+0.167).
    assert [(g.cause, g.impact) for g in groups] == [
        ("abbreviated_name", 0.3),
        ("duplicate_concept", 0.1667),
    ]
    text = render_findings(groups, "s")
    assert "BF-" in text and "core/dedupe" in text and "FR-PRO-02" in text


def test_fr_ben_29_compare_and_versions() -> None:
    deltas, notes = compare(_results(0.5), _results(0.6))
    assert [(d.key[-1], d.change) for d in deltas] == [
        ("1_vocabulary.terms_relaxed.f1", 0.1),
        ("1_vocabulary.terms_strict.f1", 0.1),
    ]
    assert notes == []
    with pytest.raises(VersionMismatchError, match="--force"):
        compare(_results(version="1"), _results(version="2"))
    _, forced = compare(_results(version="1"), _results(version="2"), force=True)
    assert forced and forced[0].startswith("FORCED")


def test_fr_ben_29_gate_fails_on_artificial_regression(tmp_path: Path) -> None:
    folder = tmp_path / "baselines"
    folder.mkdir()
    baseline = baseline_from_results(_results(0.5), "omop")
    assert baseline["levels"] == {
        "L0": {
            "schema": {"1_vocabulary.terms_relaxed.f1": 0.5, "1_vocabulary.terms_strict.f1": 0.5}
        }
    }
    (folder / "omop.json").write_text(json.dumps(baseline), encoding="utf-8")
    assert scores(baseline_as_results(baseline)) == scores(_results(0.5))

    ok, _, _ = check(_results(0.49), folder=folder)  # within tolerance 0.02
    assert ok == []
    regressions, _, _ = check(_results(0.40), folder=folder)  # e.g. the FK rule disabled
    assert [(r.key[-1], r.change) for r in regressions] == [("1_vocabulary.terms_strict.f1", -0.1)]
    # A vanished score (failed run, skipped track) is a regression too.
    vanished = copy.deepcopy(_results(0.5))
    vanished["runs"][0]["tracks"]["schema"] = {"skipped": "run stopped"}
    assert len(check(vanished, folder=folder)[0]) == 1
    # Agent scores never gate; levels the session did not run are not checked.
    assert check(_results(0.0, mode="agent"), folder=folder)[0] == []
    assert check(_results(0.0, level="L2"), folder=folder)[0] == []
