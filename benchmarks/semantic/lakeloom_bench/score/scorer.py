"""Score a session (FR-BEN-16 … 20): every run's exports against its dataset's gold.

Reads only stored files (the session folder, the gold and the lake for the SHACL sample),
so ``score`` can be repeated at any time, also on old sessions (``replay``), and gives
byte-identical results.
"""

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from lakeloom_bench.datasets import get_dataset_schema
from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.report.results import Aggregate, ResultsFile, RunResult
from lakeloom_bench.score.metrics import StageInputs, score_track
from lakeloom_bench.score.normalise import ABBREVIATIONS_DIR, Normaliser, load_abbreviations
from lakeloom_bench.score.predict import read_prediction
from lakeloom_bench.score.shacl import shacl_check

__all__ = ["load_gold", "normaliser_for", "score_run", "score_session"]


def load_gold(data_dir: Path, dataset: str) -> GoldFile:
    path = data_dir / "gold" / f"{dataset}.json"
    if not path.exists():
        raise FileNotFoundError(f"no gold for {dataset}: run `lakeloom-bench gold {dataset}` first")
    return GoldFile.model_validate_json(path.read_text(encoding="utf-8"))


def normaliser_for(dataset: str) -> Normaliser:
    path = ABBREVIATIONS_DIR / f"{dataset}.csv"
    return Normaliser(abbreviations=load_abbreviations(path) if path.exists() else {})


def _reports(exports: Path) -> dict[str, dict[str, Any]]:
    reports: dict[str, dict[str, Any]] = {}
    for path in sorted(exports.glob("report.*.json")):
        reports[path.name[len("report.") : -len(".json")]] = json.loads(
            path.read_text(encoding="utf-8")
        )
    return reports


def _glossary_quality(exports: Path) -> dict[str, Any] | None:
    index = exports / "index.json"
    if not index.exists():
        return None
    for entry in json.loads(index.read_text(encoding="utf-8")):
        if entry.get("file") == "glossary.csv":
            return (entry.get("meta") or {}).get("quality")
    return None


def _release(run: dict[str, Any]) -> dict[str, Any]:
    release = run.get("release") or {}
    formats: dict[str, dict[str, Any]] = release.get("formats") or {}
    created = bool(release.get("created"))
    return {
        "created": created,
        "version": release.get("version") or None,
        "all_exports_parse": created
        and bool(formats)
        and all(f["parses"] for f in formats.values()),
        "exports_byte_identical": created
        and bool(formats)
        and all(f["identical"] for f in formats.values()),
        "formats": formats,
        "pass": created
        and bool(formats)
        and all(f["parses"] and f["identical"] for f in formats.values()),
    }


def _operational(run: dict[str, Any]) -> dict[str, Any]:
    calls: list[dict[str, Any]] = run.get("calls") or []
    reviews: list[dict[str, Any]] = run.get("reviews") or []
    memory: dict[str, float] = run.get("memory_mib") or {}
    seconds: dict[str, float] = run.get("stage_seconds") or {}
    return {
        "stage_seconds": seconds,
        "total_seconds": round(sum(seconds.values()), 2),
        "mcp_calls_by_tool": dict(sorted(Counter(c["tool"] for c in calls).items())),
        "errors_by_code": dict(
            sorted(Counter(c["outcome"] for c in calls if c["outcome"] != "ok").items())
        ),
        "proposals": len(run.get("proposals") or []),
        "operations": sum(r.get("operations", 0) for r in reviews),
        "approvals": sum(1 for r in reviews if r.get("decision") == "approve"),
        "rejections": sum(1 for r in reviews if r.get("decision") == "reject"),
        "review_outcomes": dict(sorted(Counter(r.get("outcome") for r in reviews).items())),
        "peak_memory_mib": max(memory.values()) if memory else None,
        "agent": _agent_figures(run.get("agent") or {}),
    }


def _agent_figures(agent: dict[str, Any]) -> dict[str, Any] | None:
    """Agent-mode figures (spec §7): model, outcome, turns, tokens and cost."""
    if not agent:
        return None
    outcome: dict[str, Any] = agent.get("outcome") or {}
    usage: dict[str, Any] = outcome.get("usage") or {}
    config: dict[str, Any] = agent.get("config") or {}
    leakage: dict[str, Any] = agent.get("transcript_leakage") or {}
    billed = outcome.get("billed_cost_usd")
    return {
        "model": config.get("model"),
        "endpoint": config.get("base_url") or "anthropic",
        "status": outcome.get("status"),
        "turns": outcome.get("turns"),
        "seconds": outcome.get("seconds"),
        "rounds": outcome.get("rounds"),
        # Prompt caching splits input tokens; the total is what the model read.
        "input_tokens": sum(
            int(usage.get(k) or 0)
            for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
        )
        if usage
        else None,
        "cache_read_tokens": usage.get("cache_read_input_tokens"),
        "output_tokens": usage.get("output_tokens"),
        "cost_usd": billed if billed is not None else outcome.get("sdk_cost_usd"),
        "tool_calls": dict(sorted((agent.get("tool_calls") or {}).items())),
        "transcript_leakage_ok": leakage.get("ok"),
        "definitions_from_model_knowledge": leakage.get("definitions_from_model_knowledge"),
    }


def score_run(
    folder: Path, gold: GoldFile, data_dir: Path, *, samples_enabled: bool
) -> tuple[RunResult, dict[str, Any]]:
    run: dict[str, Any] = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    exports = folder / "exports"
    pred = read_prediction(exports, run["model"])
    lake_table = data_dir / "lake" / run["catalog"] / get_dataset_schema(run["dataset"])
    inputs = StageInputs(
        reports=_reports(exports),
        glossary_quality=_glossary_quality(exports),
        shacl=shacl_check(exports, pred, lake_table if lake_table.is_dir() else None)
        if (exports / "shapes.ttl").exists()
        else {"shapes_parse": False, "reason": "no shapes exported"},
    )
    norm = normaliser_for(run["dataset"])
    tracks: dict[str, dict[str, Any]] = {}
    alignment: dict[str, Any] = {}
    completed = run.get("status") == "completed"
    for name, track in sorted(gold.tracks.items()):
        if name == "value" and not samples_enabled:
            tracks[name] = {"skipped": "profile samples were off for this run (NFR-BEN-04)"}
            continue
        if not completed:
            tracks[name] = {"skipped": f"run stopped at {run.get('stopped_at')}"}
            continue
        scored = score_track(track, pred, norm, inputs)
        tracks[name] = {"stages": scored["stages"]}
        alignment[name] = scored["alignment"]
    result = RunResult(
        run=folder.name,
        dataset=run["dataset"],
        level=run["level"],
        mode=run["mode"],
        repetition=run["repetition"],
        status=run["status"],
        stopped_at=run.get("stopped_at"),
        error=run.get("error"),
        tracks=tracks,
        release=_release(run),
        operational=_operational(run),
    )
    return result, alignment


def _leaves(prefix: str, value: Any, out: dict[str, float]) -> None:
    if isinstance(value, bool) or value is None:
        return
    if isinstance(value, int | float):
        out[prefix] = float(value)
    elif isinstance(value, dict):
        for key, item in value.items():  # pyright: ignore[reportUnknownVariableType]
            _leaves(f"{prefix}.{key}" if prefix else str(key), item, out)  # pyright: ignore[reportUnknownArgumentType]


def _aggregates(runs: list[RunResult]) -> list[Aggregate]:
    groups: dict[tuple[str, str, str, str], list[dict[str, float]]] = defaultdict(list)
    for run in runs:
        for track, body in run.tracks.items():
            if "stages" not in body:
                continue
            values: dict[str, float] = {}
            _leaves("", body["stages"], values)
            groups[(run.dataset, run.level, run.mode, track)].append(values)
    out: list[Aggregate] = []
    for (dataset, level, mode, track), reps in sorted(groups.items()):
        metrics = sorted(set().union(*(r.keys() for r in reps)))
        for metric in metrics:
            if not metric.endswith(("precision", "recall", "f1", "rate", "coverage", "accuracy")):
                continue
            xs = [r[metric] for r in reps if metric in r]
            out.append(
                Aggregate(
                    dataset=dataset,
                    level=level,
                    mode=mode,
                    track=track,
                    metric=metric,
                    n=len(xs),
                    mean=round(statistics.fmean(xs), 4),
                    std=round(statistics.stdev(xs), 4) if len(xs) > 1 else 0.0,
                )
            )
    return out


def score_session(session_dir: Path, data_dir: Path) -> ResultsFile:
    session: dict[str, Any] = json.loads((session_dir / "session.json").read_text(encoding="utf-8"))
    samples = bool((session.get("metadata") or {}).get("profile_samples", False))
    golds: dict[str, GoldFile] = {}
    runs: list[RunResult] = []
    for name in session["runs"]:
        folder = session_dir / name
        dataset = json.loads((folder / "run.json").read_text(encoding="utf-8"))["dataset"]
        gold = golds.setdefault(dataset, load_gold(data_dir, dataset))
        result, alignment = score_run(folder, gold, data_dir, samples_enabled=samples)
        (folder / "alignment.json").write_text(
            json.dumps(alignment, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        runs.append(result)
    return ResultsFile(
        gold_versions={d: g.gold_version for d, g in sorted(golds.items())},
        session=session["session"],
        profile=session.get("profile"),
        notes=list(session.get("notes") or []),
        runs=sorted(runs, key=lambda r: (r.dataset, r.level, r.mode, r.repetition)),
        aggregates=_aggregates(runs),
    )
