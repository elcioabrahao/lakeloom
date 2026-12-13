"""LLM judge for definitions (FR-BEN-23), with a fake model API."""

import json
from pathlib import Path
from typing import Any

from lakeloom_bench.gold.model import GoldFile, GoldTrack, Scope, SourceRef, Term
from lakeloom_bench.report.render import render_report
from lakeloom_bench.report.results import ResultsFile
from lakeloom_bench.score.judge import JudgeConfig, judge_session, pairs_for_run, rubric

MODEL = "bench_omop_l2"
BASE = f"http://localhost:8000/ontology/{MODEL}/"
GOLD = GoldFile(
    gold_version="t",
    dataset="omop",
    sources=[SourceRef(artefact="a", sha256="0" * 64)],
    tracks={
        "schema": GoldTrack(
            scope=Scope(stages=["vocabulary"]),
            terms=[
                Term(
                    id="table:person",
                    pref_label="person",
                    definition="A person in the data.",
                    source="s",
                ),
                Term(
                    id="table:visit", pref_label="visit", definition="A care encounter.", source="s"
                ),
                Term(id="table:note", pref_label="note", source="s"),  # no gold definition
            ],
        )
    },
)
TTL = f"""
@prefix skos: <http://www.w3.org/2004/02/skos/core#> .
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix ex: <{BASE}> .
<{BASE[:-1]}> a owl:Ontology .
ex:Person a skos:Concept ; skos:prefLabel "Person" ; skos:definition "Someone recorded." .
ex:Visit a skos:Concept ; skos:prefLabel "Visit" ;
    skos:definition "Concept derived from table visit." .
ex:Note a skos:Concept ; skos:prefLabel "Note" ; skos:definition "A clinical note." .
"""


def _session(root: Path) -> Path:
    session = root / "s"
    run = session / "omop_l2_deterministic_r1"
    (run / "exports").mkdir(parents=True)
    (run / "exports" / "model.ttl").write_text(TTL, encoding="utf-8")
    (run / "run.json").write_text(json.dumps({"dataset": "omop", "model": MODEL}), encoding="utf-8")
    alignment = {
        "schema": {
            "relaxed": [
                ["Person", "table:person", 1],
                ["Visit", "table:visit", 1],
                ["Note", "table:note", 1],
            ]
        }
    }
    (run / "alignment.json").write_text(json.dumps(alignment), encoding="utf-8")
    (session / "session.json").write_text(json.dumps({"runs": [run.name]}), encoding="utf-8")
    return session


def test_fr_ben_23_pairs_need_both_definitions(tmp_path: Path) -> None:
    pairs = pairs_for_run(_session(tmp_path) / "omop_l2_deterministic_r1", GOLD)
    assert [(p.pred, p.gold) for p in pairs] == [
        ("Person", "table:person"),
        ("Visit", "table:visit"),
    ]
    assert "1 - wrong, empty of content, or a placeholder" in rubric()


async def test_fr_ben_23_judge_scores_caches_and_stays_out_of_results(tmp_path: Path) -> None:
    session = _session(tmp_path)
    calls: list[dict[str, Any]] = []

    async def post(body: dict[str, Any]) -> dict[str, Any]:
        calls.append(body)
        reply = {
            "ratings": [
                {"id": "p0", "score": 4, "reason": "close"},
                {"id": "p1", "score": 1, "reason": "placeholder"},
            ]
        }
        return {"choices": [{"message": {"content": "```json\n" + json.dumps(reply) + "\n```"}}]}

    config = JudgeConfig(model="judge-model", key="k")
    cache = tmp_path / "cache.json"
    first = await judge_session(session, lambda _d: GOLD, config, cache, post=post)
    run = first["runs"]["omop_l2_deterministic_r1"]
    assert first["label"] == "LLM-judged" and first["judge_model"] == "judge-model"
    assert (run["mean_score"], run["distribution"]["1"], run["distribution"]["4"]) == (2.5, 1, 1)
    assert calls[0]["temperature"] == 0 and calls[0]["model"] == "judge-model"
    assert "Someone recorded." in calls[0]["messages"][1]["content"]
    second = await judge_session(session, lambda _d: GOLD, config, cache, post=post)
    assert len(calls) == 1  # all from the cache
    assert second["runs"]["omop_l2_deterministic_r1"]["counts"]["cached"] == 2

    results = ResultsFile(
        gold_versions={"omop": "t"}, session="s", profile=None, notes=[], runs=[], aggregates=[]
    )
    report = render_report(results, {}, first)
    assert "LLM-judged" in report and "| omop_l2_deterministic_r1 | 2 | 2.500 |" in report
    assert "judge" not in results.model_dump_json()


async def test_fr_ben_23_unparseable_replies_are_counted(tmp_path: Path) -> None:
    async def post(body: dict[str, Any]) -> dict[str, Any]:
        return {"choices": [{"message": {"content": "I cannot rate these."}}]}

    out = await judge_session(
        _session(tmp_path),
        lambda _d: GOLD,
        JudgeConfig(model="m", key="k"),
        tmp_path / "c.json",
        post=post,
    )
    run = out["runs"]["omop_l2_deterministic_r1"]
    assert run["counts"]["unparsed"] == 2 and run["mean_score"] is None
