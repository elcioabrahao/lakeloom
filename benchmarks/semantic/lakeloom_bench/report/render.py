"""``report.md`` (FR-BEN-24): a one-screen summary, then stage detail, operations and notes.

Rendered only from ``results.json`` and the session metadata, so it is reproducible too.
Strict scores lead; relaxed ones are shown next to them. ``—`` means "not measurable"
(nothing predicted and nothing in the gold, or a stage the track does not cover).
"""

from typing import Any

from lakeloom_bench.report.results import ResultsFile, RunResult

__all__ = ["render_report"]

_SUMMARY: tuple[tuple[str, str, str], ...] = (
    ("S1 terms", "1_vocabulary", "terms"),
    ("S2 column→term", "2_map", "column_mappings"),
    ("S3 BT/NT edges", "3_taxonomy", "edges"),
    ("S4 related", "4_thesaurus", "related"),
    ("S5 classes", "5_ontology", "classes"),
    ("S5 object props", "5_ontology", "object_properties"),
    ("S5 datatype props", "5_ontology", "datatype_properties"),
)


def _f(value: Any) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.3f}"
    return str(value)


def _cell(stages: dict[str, Any], stage: str, metric: str) -> str:
    block = stages.get(stage) or {}
    strict = (block.get(f"{metric}_strict") or {}).get("f1")
    relaxed = (block.get(f"{metric}_relaxed") or {}).get("f1")
    if stage not in stages:
        return "n/a"
    return f"{_f(strict)} / {_f(relaxed)}"


def _prf(block: dict[str, Any] | None) -> str:
    if not block:
        return "—"
    return (
        f"P {_f(block.get('precision'))} · R {_f(block.get('recall'))} · "
        f"F1 {_f(block.get('f1'))} ({block.get('tp', '?')} of {block.get('predicted', '?')} "
        f"predicted, {block.get('gold', '?')} gold)"
    )


def _stage_lines(stages: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    for stage in sorted(stages):
        lines.append(f"- **{stage.replace('_', ' ', 1)}**")
        for key, value in stages[stage].items():
            if isinstance(value, dict) and {"precision", "recall", "f1"} <= set(value):  # pyright: ignore[reportUnknownArgumentType]
                lines.append(f"  - {key}: {_prf(value)}")  # pyright: ignore[reportUnknownArgumentType]
            elif isinstance(value, dict):
                inner = ", ".join(
                    f"{k} {_f(v)}" for k, v in value.items() if not isinstance(v, dict | list)
                )  # pyright: ignore[reportUnknownVariableType]
                lines.append(f"  - {key}: {inner or '—'}")
            else:
                lines.append(f"  - {key}: {_f(value)}")
    return lines


def _run_title(run: RunResult) -> str:
    return f"{run.dataset} {run.level} {run.mode} #{run.repetition}"


def _judge_lines(judge: dict[str, Any]) -> list[str]:
    lines = [
        "",
        "## Definitions, LLM-judged (optional, FR-BEN-23)",
        "",
        f"Judge `{judge.get('judge_model')}`, rubric {judge.get('rubric_version')}: "
        "how well each predicted definition conveys the gold one, 1 (wrong or placeholder) "
        "to 5 (same meaning). LLM-judged: not part of the scores or the regression gate.",
        "",
        "| Run | Pairs | Mean | 1 | 2 | 3 | 4 | 5 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, run in sorted((judge.get("runs") or {}).items()):
        dist = run.get("distribution") or {}
        lines.append(
            f"| {name} | {run.get('pairs')} | {_f(run.get('mean_score'))} | "
            + " | ".join(str(dist.get(str(k), 0)) for k in range(1, 6))
            + " |"
        )
    if judge.get("stopped"):
        lines += ["", f"Stopped early: {judge['stopped']}."]
    return lines


def render_report(
    results: ResultsFile, metadata: dict[str, Any], judge: dict[str, Any] | None = None
) -> str:
    out: list[str] = [
        f"# Lakeloom semantic benchmark: session `{results.session}`",
        "",
        f"Profile: `{results.profile or 'none'}` · scorer {results.scorer_version} · gold "
        + ", ".join(f"{d} {v}" for d, v in results.gold_versions.items())
        + f" · Lakeloom `{(metadata.get('lakeloom') or {}).get('commit', '?')}`"
        + (" (dirty)" if (metadata.get("lakeloom") or {}).get("dirty") else ""),
        "",
        "## Summary",
        "",
        "Strict / relaxed F1 per stage, schema track; S6 is the release check (pass/fail).",
        "",
        "| Run | Status | " + " | ".join(h for h, _, _ in _SUMMARY) + " | S6 release |",
        "| --- | --- | " + " | ".join("---" for _ in _SUMMARY) + " | --- |",
    ]
    for run in results.runs:
        stages = (run.tracks.get("schema") or {}).get("stages") or {}
        cells = [_cell(stages, s, m) for _, s, m in _SUMMARY]
        status = run.status if run.status == "completed" else f"{run.status} at {run.stopped_at}"
        release = "pass" if run.release.get("pass") else "fail"
        out.append(f"| {_run_title(run)} | {status} | " + " | ".join(cells) + f" | {release} |")
    value_rows = [r for r in results.runs if "stages" in (r.tracks.get("value") or {})]
    if value_rows:
        out += [
            "",
            "Value track (OMOP vocabulary data), strict / relaxed F1:",
            "",
            "| Run | S1 terms | S3 BT/NT edges | S4 related | S4 synonyms |",
            "| --- | --- | --- | --- | --- |",
        ]
        for run in value_rows:
            stages = run.tracks["value"]["stages"]
            out.append(
                f"| {_run_title(run)} | {_cell(stages, '1_vocabulary', 'terms')} | "
                f"{_cell(stages, '3_taxonomy', 'edges')} | "
                f"{_cell(stages, '4_thesaurus', 'related')} | "
                f"{_cell(stages, '4_thesaurus', 'synonyms')} |"
            )
    out += ["", "## How to read this", ""]
    out += [f"- {note}" for note in results.notes]
    for run in results.runs:
        out += ["", f"## {_run_title(run)}", ""]
        if run.error:
            out.append(
                f"Stopped at **{run.stopped_at}**: `{run.error.get('code')}` "
                f"{run.error.get('message', '')[:500]}"
            )
            out.append("")
        for track, body in sorted(run.tracks.items()):
            out.append(f"### Track `{track}`")
            out.append("")
            if "stages" not in body:
                out.append(f"Not scored: {body.get('skipped')}")
                out.append("")
                continue
            out += _stage_lines(body["stages"])
            out.append("")
        rel = run.release
        out += [
            "### Stage 6: release",
            "",
            f"- created: {_f(rel.get('created'))} (version {_f(rel.get('version'))}); all exports "
            f"parse: {_f(rel.get('all_exports_parse'))}; two exports byte-identical: "
            f"{_f(rel.get('exports_byte_identical'))}",
            "",
            "### Operations",
            "",
        ]
        ops = run.operational
        out.append(
            f"- wall time {_f(ops.get('total_seconds'))} s: "
            + ", ".join(f"{k} {v} s" for k, v in (ops.get("stage_seconds") or {}).items())
        )
        out.append(
            f"- proposals {ops.get('proposals')}, operations {ops.get('operations')}, approvals "
            f"{ops.get('approvals')}, rejections {ops.get('rejections')}; peak Lakeloom memory "
            f"{_f(ops.get('peak_memory_mib'))} MiB"
        )
        calls = ops.get("mcp_calls_by_tool") or {}
        out.append(
            f"- MCP calls: {sum(calls.values())} ("
            + ", ".join(f"{k} {v}" for k, v in calls.items())
            + ")"
        )
        agent = ops.get("agent")
        if agent:
            out.append(
                f"- agent `{agent.get('model')}` via {agent.get('endpoint')}: "
                f"{agent.get('status')} after {agent.get('rounds')} rounds, "
                f"{agent.get('turns')} turns, "
                f"{_f(agent.get('seconds'))} s, tokens in {_f(agent.get('input_tokens'))} "
                f"(cached {_f(agent.get('cache_read_tokens'))}) / out "
                f"{_f(agent.get('output_tokens'))}, cost {_f(agent.get('cost_usd'))} USD; "
                "transcript leakage check: "
                + ("pass" if agent.get("transcript_leakage_ok") else "FAIL")
            )
            calls_by_agent = agent.get("tool_calls") or {}
            out.append(
                "- agent tool calls: "
                + (", ".join(f"{k} {v}" for k, v in calls_by_agent.items()) or "none")
            )
        errors = ops.get("errors_by_code") or {}
        out.append(
            "- errors by code: " + (", ".join(f"{k} {v}" for k, v in errors.items()) or "none")
        )
    if results.aggregates and any(a.n > 1 for a in results.aggregates):
        out += [
            "",
            "## Variance across repetitions",
            "",
            "| Dataset | Level | Mode | Track | Metric | n | mean | std |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for a in results.aggregates:
            if a.n > 1 and a.metric.endswith("f1"):
                out.append(
                    f"| {a.dataset} | {a.level} | {a.mode} | {a.track} | {a.metric} | "
                    f"{a.n} | {a.mean:.3f} | {a.std:.3f} |"
                )
    if judge:
        out += _judge_lines(judge)
    out += [
        "",
        "## Findings",
        "",
        "Root-cause classification of misses arrives with milestone B5 "
        "(`lakeloom-bench findings`). "
        "Per-run alignments are in `<run>/alignment.json`.",
        "",
    ]
    return "\n".join(out)
