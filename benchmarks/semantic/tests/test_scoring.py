"""Predictions from exports (FR-BEN-16), SHACL check, scoring determinism (FR-BEN-20) and
the results/report files (FR-BEN-24)."""

import json
from pathlib import Path

import pyarrow as pa
import pytest
from deltalake import write_deltalake

from lakeloom_bench.gold.model import (
    Edge,
    GoldClass,
    GoldFile,
    GoldTrack,
    Mapping,
    Scope,
    SourceRef,
    Term,
    dump_gold,
)
from lakeloom_bench.report.render import render_report
from lakeloom_bench.report.results import dump_results, results_schema_text
from lakeloom_bench.score.predict import read_prediction
from lakeloom_bench.score.scorer import score_session
from lakeloom_bench.score.shacl import shacl_check

MODEL = "bench_omop_l2"
BASE = f"http://localhost:8000/ontology/{MODEL}/"
SCHEMA_FILE = Path(__file__).resolve().parents[3] / "docs" / "schemas" / "bench-results.schema.json"

TTL = f"""
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <{BASE}> .

<{BASE[:-1]}> a owl:Ontology .
ex:Person a skos:Concept, owl:Class ; skos:prefLabel "Person" ; skos:altLabel "Human" ;
    skos:definition "A human." ; skos:broader ex:Party ; skos:related ex:Visit .
ex:Party a skos:Concept ; skos:prefLabel "Party" .
ex:Visit a skos:Concept, owl:Class ; skos:prefLabel "Visit" ; skos:related ex:Person .
ex:Visit.hasPerson a owl:ObjectProperty ; rdfs:label "hasPerson" ;
    rdfs:domain ex:Visit ; rdfs:range ex:Person .
ex:Person.year a owl:DatatypeProperty ; rdfs:label "year" ;
    rdfs:domain ex:Person ; rdfs:range xsd:int .
<http://elsewhere.test/X> a skos:Concept ; skos:prefLabel "External" .
"""

SHAPES = f"""
@prefix sh: <http://www.w3.org/ns/shacl#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix ex: <{BASE}> .
ex:PersonShape a sh:NodeShape ; sh:targetClass ex:Person ;
    sh:property [ sh:path ex:Person.year ; sh:datatype xsd:int ; sh:minCount 1 ] .
"""

MAP = {
    "implementation_layer": {
        "lakeloom_bench.omop_l2.cdm.person": f"{MODEL}.Person",
        "lakeloom_bench.omop_l2.cdm.person.year": f"{MODEL}.Person",
    }
}


def _exports(folder: Path) -> Path:
    folder.mkdir(parents=True)
    (folder / "model.ttl").write_text(TTL, encoding="utf-8")
    (folder / "shapes.ttl").write_text(SHAPES, encoding="utf-8")
    (folder / "map.json").write_text(json.dumps(MAP), encoding="utf-8")
    (folder / "report.build_map.json").write_text(
        json.dumps({"total_columns": 2, "mapped_columns": 1}), encoding="utf-8"
    )
    (folder / "index.json").write_text(
        json.dumps([{"file": "glossary.csv", "meta": {"quality": {"defined_ratio": 0.5}}}]),
        encoding="utf-8",
    )
    return folder


def test_fr_ben_16_prediction_from_rdf_and_map(tmp_path: Path) -> None:
    pred = read_prediction(_exports(tmp_path / "exports"), MODEL)
    assert pred.base == BASE
    assert [t.id for t in pred.terms] == ["Party", "Person", "Visit"]  # External is not ours
    person = next(t for t in pred.terms if t.id == "Person")
    assert (person.alt_labels, person.definition, person.ref) == (
        ("Human",),
        "A human.",
        BASE + "Person",
    )
    assert pred.hierarchy == [("Person", "Party")]
    assert pred.related == [("Person", "Visit")]  # symmetric pair once
    assert [c.id for c in pred.classes] == ["Person", "Visit"]
    op = pred.object_properties[0]
    assert (op.label, op.domain, op.range) == ("hasPerson", "Visit", "Person")
    dp = pred.datatype_properties[0]
    assert (dp.label, dp.domain, dp.datatype) == ("year", "Person", "int")
    assert [(m.table, m.column, m.concept) for m in pred.mappings] == [
        ("person", None, "Person"),
        ("person", "year", "Person"),
    ]


def test_shacl_check_validates_sample_rows(tmp_path: Path) -> None:
    exports = _exports(tmp_path / "exports")
    lake = tmp_path / "lake" / "omop_l2" / "cdm"
    write_deltalake(str(lake / "person"), pa.table({"year": pa.array([1970, None], pa.int32())}))
    out = shacl_check(exports, read_prediction(exports, MODEL), lake)
    # Row 2 has no year: sh:minCount 1 fails for one of two instances.
    assert out["shapes_parse"] is True and out["node_shapes"] == 1
    assert (out["instances"], out["violating_instances"], out["data_pass_rate"]) == (2, 1, 0.5)


def test_shacl_check_without_realizations_says_why(tmp_path: Path) -> None:
    exports = _exports(tmp_path / "exports")
    (exports / "map.json").write_text(json.dumps({"implementation_layer": {}}), encoding="utf-8")
    out = shacl_check(exports, read_prediction(exports, MODEL), None)
    assert out["data_pass_rate"] is None
    assert "no realized table" in out["reason"]


def _session(root: Path) -> Path:
    data = root / "data"
    track = GoldTrack(
        scope=Scope(stages=["vocabulary", "taxonomy", "ontology"]),
        terms=[
            Term(id="t:person", pref_label="person", source="s"),
            Term(id="t:party", pref_label="party", source="s"),
        ],
        hierarchy=[Edge(source="t:person", target="t:party")],
        classes=[GoldClass(id="C:person", label="person")],
        mappings=[Mapping(table="person", term="t:person", class_="C:person")],
    )
    dump_gold(
        GoldFile(
            gold_version="omop-test",
            dataset="omop",
            sources=[SourceRef(artefact="a", sha256="0" * 64)],
            tracks={"schema": track, "value": track},
        ),
        data / "gold" / "omop.json",
    )
    session = data / "runs" / "s1"
    run = session / "omop_l2_deterministic_r1"
    _exports(run / "exports")
    (run / "run.json").write_text(
        json.dumps(
            {
                "dataset": "omop",
                "level": "L2",
                "mode": "deterministic",
                "repetition": 1,
                "model": MODEL,
                "catalog": "omop_l2",
                "status": "completed",
                "release": {
                    "created": True,
                    "version": "1.0.0",
                    "formats": {"turtle": {"parses": True, "identical": True}},
                },
                "stage_seconds": {"scan": 1.5, "review": 2.0},
                "memory_mib": {"scan": 500.0},
                "calls": [
                    {"tool": "scan_lake_source", "outcome": "ok"},
                    {"tool": "create_release", "outcome": "forbidden"},
                ],
                "proposals": ["p1"],
                "reviews": [{"decision": "approve", "operations": 7, "outcome": "applied"}],
            }
        ),
        encoding="utf-8",
    )
    (session / "session.json").write_text(
        json.dumps(
            {
                "session": "s1",
                "profile": "quick",
                "runs": [run.name],
                "metadata": {"profile_samples": False, "lakeloom": {"commit": "abc"}},
                "notes": ["approvals were automatic"],
            }
        ),
        encoding="utf-8",
    )
    return session


def test_fr_ben_20_scoring_twice_is_byte_identical(tmp_path: Path) -> None:
    session = _session(tmp_path)
    data = tmp_path / "data"
    dump_results(score_session(session, data), tmp_path / "a.json")
    dump_results(score_session(session, data), tmp_path / "b.json")
    assert (tmp_path / "a.json").read_bytes() == (tmp_path / "b.json").read_bytes()


def test_fr_ben_24_results_content_and_report(tmp_path: Path) -> None:
    results = score_session(_session(tmp_path), tmp_path / "data")
    run = results.runs[0]
    assert results.gold_versions == {"omop": "omop-test"}
    assert run.tracks["value"] == {"skipped": "profile samples were off for this run (NFR-BEN-04)"}
    stages = run.tracks["schema"]["stages"]
    # Person and Party match; Visit is not in this gold: P 2/3, R 2/2, F1 0.8.
    assert stages["1_vocabulary"]["terms_strict"]["f1"] == 0.8
    assert stages["3_taxonomy"]["edges_strict"]["f1"] == 1.0  # Person → Party
    assert run.release["pass"] is True
    ops = run.operational
    assert ops["total_seconds"] == 3.5 and ops["peak_memory_mib"] == 500.0
    assert ops["errors_by_code"] == {"forbidden": 1} and ops["operations"] == 7
    assert any(a.metric == "1_vocabulary.terms_strict.f1" for a in results.aggregates)
    report = render_report(results, {"lakeloom": {"commit": "abc"}})
    assert "| omop L2 deterministic #1 | completed | 0.800 / 0.800 |" in report
    assert "- approvals were automatic" in report


def test_fr_ben_24_committed_results_schema_is_current() -> None:
    assert SCHEMA_FILE.read_text(encoding="utf-8") == results_schema_text(), (
        "regenerate: uv run --group bench python -m lakeloom_bench.report.results "
        "> docs/schemas/bench-results.schema.json"
    )


@pytest.mark.parametrize("missing", ["gold"])
def test_scoring_without_gold_says_what_to_do(tmp_path: Path, missing: str) -> None:
    session = _session(tmp_path)
    (tmp_path / "data" / missing / "omop.json").unlink()
    with pytest.raises(FileNotFoundError, match="lakeloom-bench gold omop"):
        score_session(session, tmp_path / "data")
