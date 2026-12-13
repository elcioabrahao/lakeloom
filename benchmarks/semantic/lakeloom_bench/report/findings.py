"""Findings (FR-BEN-26, FR-BEN-27): every miss and false positive, classified by cause.

Each scored item that is missing (in the gold, not predicted) or extra (predicted, not in
the gold) gets one root cause from deterministic rules, with its evidence. Matching uses
relaxed alignment, so a finding means "not there at all", not "named differently".
Findings are grouped by (dataset, track, stage, metric, cause) and ranked by impact: the
F1 gain if that group alone were fixed, averaged over the runs it appears in.

Causes (spec FR-BEN-26) and the Lakeloom component each points at are in :data:`CAUSES`.
``other`` carries a sub-cause (``other:column_as_attribute``, …) where a rule knows more
than the spec's list says.

The rules, first match wins:

- **Run level.** A failed run makes every miss ``tool_error`` (with the FR-AGT-05 code). An
  agent stopped by a budget adds one ``budget_exhausted`` finding for the run, and its
  misses keep their own causes. Failed reviews are ``tool_error`` findings of their own.
- **Terms, missed.**
  - value track → ``value_level_semantics``;
  - a category term (the gold's grouping) → ``other:grouping_not_inferred``;
  - a field term whose column the model has as an attribute → ``other:column_as_attribute``;
  - a source name that only matches after abbreviation expansion → ``abbreviated_name``.
- **Terms, extra.**
  - several predicted terms competing for one gold term → ``duplicate_concept``;
  - a term made from a table whose columns are all keys → ``junction_table``.
- **Hierarchy, missed.** The inverse edge was predicted → ``wrong_hierarchy_direction``;
  otherwise ``missing_relation``.
- **Object properties, missed.** No keys at this level (L0) → ``no_key``; a predicted
  property with the same domain but another range → ``wrong_domain_range``; otherwise
  ``missing_relation``.
- **Datatype properties, extra.** A technical column (dataset pattern) →
  ``technical_column_promoted``; a foreign-key column kept as an attribute →
  ``other:fk_column_as_attribute``.
- **Column mappings, missed.** No realization at all → ``other:no_realizations``; a column
  realized on its table's concept instead of the gold's field term →
  ``other:column_as_attribute``; a column left unrealized while others are realized →
  ``other:column_not_realized``.
- **Definitions.** A predicted term with only a template definition, at a level without
  comments (L0/L1) → ``no_comment``.
- Everything else → ``other``.
"""

import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from lakeloom_bench.gold.model import GoldFile, GoldTrack
from lakeloom_bench.gold.omop_gold import TECHNICAL_FIELD_PATTERNS
from lakeloom_bench.load.levels import Level
from lakeloom_bench.score.align import Item, align, best_candidates
from lakeloom_bench.score.metrics import templated_definitions
from lakeloom_bench.score.normalise import Normaliser, jaccard
from lakeloom_bench.score.predict import Prediction, read_prediction
from lakeloom_bench.score.scorer import load_gold, normaliser_for

__all__ = [
    "CAUSES",
    "Finding",
    "Group",
    "cause_info",
    "classify_run",
    "group_findings",
    "render_findings",
    "session_findings",
]


@dataclass(frozen=True)
class Cause:
    component: str
    improvement: str
    requirements: str


CAUSES: dict[str, Cause] = {
    "abbreviated_name": Cause(
        "core/mapper naming (R-TABLE, R-COLUMN) and core/dedupe",
        "Expand known abbreviations and prefixes in table/column names before naming concepts "
        "and matching them (a per-source abbreviation list, or one learned from comments).",
        "FR-PRO-01, FR-PRO-02",
    ),
    "no_comment": Cause(
        "lake metadata (dataset level) / core/mapper R-COMMENT",
        "Nothing to fix in code when the lake has no comments; avoid placeholder definitions "
        "that count as defined, and ask the agent to write definitions.",
        "FR-PRO-01, FR-VOC-*",
    ),
    "no_key": Cause(
        "core/mapper R-FK",
        "Infer candidate relations without declared keys: name patterns (<table>_id), value "
        "inclusion from profiles.",
        "FR-PRO-01",
    ),
    "value_level_semantics": Cause(
        "core/vocabulary (harvest_vocabulary_candidates) and profiles",
        "Recognise reference/vocabulary tables and offer their values (top-k, hierarchies in "
        "ancestor tables) as vocabulary candidates.",
        "FR-PRO-01, FR-VOC-01",
    ),
    "junction_table": Cause(
        "core/mapper",
        "Map tables whose columns are all keys to relations between the referenced concepts, "
        "not to concepts.",
        "FR-PRO-01",
    ),
    "technical_column_promoted": Cause(
        "core/mapper R-COLUMN",
        "Skip or demote technical columns (type/source codes) instead of making them "
        "attributes, or mark them so reviewers can drop them.",
        "FR-PRO-01",
    ),
    "duplicate_concept": Cause(
        "core/dedupe",
        "Normalise names (case, spacing, camelCase, plurals) before duplicate detection, at "
        "proposal time rather than at approval.",
        "FR-PRO-02",
    ),
    "wrong_hierarchy_direction": Cause(
        "core/taxonomy, propose_add_hierarchy",
        "Validate broader/narrower direction against data (subset relations) and warn.",
        "FR-TAX-*",
    ),
    "missing_relation@3_taxonomy": Cause(
        "core/taxonomy (no deterministic hierarchy)",
        "Propose broader terms from data: table tags and schemas, name prefixes, ancestor "
        "tables in the lake (e.g. concept_ancestor), subset relations between key sets.",
        "FR-TAX-*",
    ),
    "missing_relation": Cause(
        "core/mapper R-FK / core/taxonomy",
        "Propose relations and hierarchy deterministically where the data shows them "
        "(keys, shared columns, tags).",
        "FR-PRO-01, FR-TAX-*",
    ),
    "wrong_domain_range": Cause(
        "core/mapper R-FK",
        "Check relation domain and range against the referenced tables' concepts.",
        "FR-PRO-01",
    ),
    "tool_error": Cause(
        "the failing tool (see codes), core/review, core/proposals",
        "Fix the tool error; see the examples for codes and messages.",
        "FR-AGT-05",
    ),
    "budget_exhausted": Cause(
        "agent budget (benchmark settings) / tool verbosity",
        "Reduce tool output size and turns needed; raise the budget only after that.",
        "FR-AGT-*",
    ),
    "other:column_as_attribute": Cause(
        "core/mapper (column → attribute rule)",
        "Offer business columns as vocabulary terms too (glossary entries for attributes), "
        "or document that columns are attributes by design.",
        "FR-PRO-01, FR-VOC-*",
    ),
    "other:grouping_not_inferred": Cause(
        "core/taxonomy",
        "Propose top-level groups from table tags, schemas or name prefixes.",
        "FR-TAX-*",
    ),
    "other:fk_column_as_attribute": Cause(
        "core/mapper R-FK + R-COLUMN",
        "Do not add a datatype attribute for a column that already becomes a relation.",
        "FR-PRO-01",
    ),
    "other:no_realizations": Cause(
        "core/proposals propose_from_scan (realizations)",
        "Realize each table-derived concept on its source table when proposing from a scan.",
        "FR-PRO-01, FR-CTX-05",
    ),
    "other:column_not_realized": Cause(
        "core/proposals realizations / the agent's coverage",
        "Realize every scanned column whose concept exists (bulk realization from a scan), "
        "instead of one propose_realization call per asset.",
        "FR-CTX-05",
    ),
    "other": Cause("unclassified", "Inspect the examples.", "-"),
}


def cause_info(cause: str, stage: str) -> Cause:
    """The cause's component and advice, specialised by stage where that differs."""
    return CAUSES.get(f"{cause}@{stage}") or CAUSES.get(cause) or CAUSES["other"]


@dataclass(frozen=True)
class Finding:
    run: str
    dataset: str
    level: str
    mode: str
    track: str
    stage: str
    metric: str
    side: str  # missed | extra
    cause: str
    item: str
    evidence: str
    weight: int = 1  # items this finding stands for (e.g. every unrealized column)


@dataclass
class Group:
    dataset: str
    track: str
    stage: str
    metric: str
    side: str
    cause: str
    count: int = 0
    impact: float = 0.0  # mean F1 gain if fixed
    runs: list[str] = field(default_factory=list[str])
    examples: list[Finding] = field(default_factory=list[Finding])


def _technical(name: str) -> bool:
    return any(re.fullmatch(p, name) for p in TECHNICAL_FIELD_PATTERNS)


def _f1(tp: int, pred: int, gold: int) -> float:
    if pred == 0 or gold == 0 or tp == 0:
        return 0.0
    p, r = tp / pred, tp / gold
    return 2 * p * r / (p + r)


def _items(track: GoldTrack, pred: Prediction) -> tuple[list[Item], list[Item]]:
    cols: dict[str, set[tuple[str, str | None]]] = defaultdict(set)
    for m in track.mappings:
        if m.term:
            cols[m.term].add((m.table, m.column))
    pcols: dict[str, set[tuple[str, str | None]]] = defaultdict(set)
    for pm in pred.mappings:
        pcols[pm.concept].add((pm.table, pm.column))
    gold = [Item(t.id, (t.pref_label, *t.alt_labels), frozenset(cols[t.id])) for t in track.terms]
    predicted = [
        Item(t.id, (t.pref_label, *t.alt_labels), frozenset(pcols[t.id])) for t in pred.terms
    ]
    return predicted, gold


def classify_run(folder: Path, gold: GoldFile, data_dir: Path) -> list[Finding]:
    run: dict[str, Any] = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    level = Level(run["level"])
    base = {
        "run": folder.name,
        "dataset": run["dataset"],
        "level": run["level"],
        "mode": run["mode"],
    }
    out: list[Finding] = []
    for review in run.get("reviews") or []:
        if str(review.get("outcome", "")).startswith("error:"):
            out.append(
                Finding(
                    **base,
                    track="-",
                    stage="review",
                    metric="proposals",
                    side="missed",
                    cause="tool_error",
                    item=str(review.get("proposal_id")),
                    evidence=f"{review['outcome'][6:]}: {str(review.get('message'))[:200]}",
                )
            )
    agent_status = ((run.get("agent") or {}).get("outcome") or {}).get("status")
    run_cause = "tool_error" if run.get("status") != "completed" else None
    if agent_status in ("budget_exhausted", "timeout"):
        # One finding for the run: the misses keep their own causes.
        out.append(
            Finding(
                **base,
                track="-",
                stage="run",
                metric="agent",
                side="missed",
                cause="budget_exhausted",
                item=str(agent_status),
                evidence="the agent was stopped by its budget; what it built is scored",
            )
        )
    pred = read_prediction(folder / "exports", run["model"])
    norm: Normaliser = normaliser_for(run["dataset"])
    plain = Normaliser()
    for track_name, track in sorted(gold.tracks.items()):
        if run.get("status") != "completed":
            out.append(
                Finding(
                    **base,
                    track=track_name,
                    stage="run",
                    metric="all",
                    side="missed",
                    cause="tool_error",
                    item=str(run.get("stopped_at")),
                    evidence=str((run.get("error") or {}).get("message"))[:300],
                )
            )
            continue
        predicted, gold_items = _items(track, pred)
        matches = align(predicted, gold_items, norm, strict=False)
        to_gold = {m.pred: m.gold for m in matches}
        matched_gold = set(to_gold.values())
        stages = set(track.scope.stages)
        prop_labels = {(dp.domain, dp.label) for dp in pred.datatype_properties}

        def add(
            stage: str,
            metric: str,
            side: str,
            cause: str,
            item: str,
            evidence: str,
            weight: int = 1,
            track: str = track_name,
        ) -> None:
            out.append(
                Finding(
                    **base,
                    track=track,
                    stage=stage,
                    metric=metric,
                    side=side,
                    cause=run_cause or cause,
                    item=item,
                    evidence=evidence,
                    weight=weight,
                )
            )

        if "vocabulary" in stages:
            gold_by_id = {g.id: g for g in gold_items}
            for g in track.terms:
                if g.id in matched_gold:
                    continue
                cause = "other"
                evidence = g.pref_label
                if track_name == "value":
                    cause, evidence = "value_level_semantics", f"{g.pref_label} ({g.source})"
                elif g.id.startswith("category:"):
                    cause = "other:grouping_not_inferred"
                elif g.id.startswith("field:"):
                    column = g.id.split(":", 1)[1]
                    if any(label == column for _, label in prop_labels):
                        cause = "other:column_as_attribute"
                        evidence = f"column {column} is an attribute"
                else:
                    sources = gold_by_id[g.id].columns
                    names = [t for t, _ in sources] + [c or "" for _, c in sources]
                    for name in filter(None, names):
                        raw = jaccard(plain.tokens(name), plain.tokens(g.pref_label))
                        expanded = jaccard(norm.tokens(name), norm.tokens(g.pref_label))
                        if expanded > raw:
                            cause, evidence = "abbreviated_name", f"{name} vs {g.pref_label}"
                            break
                add("1_vocabulary", "terms", "missed", cause, g.id, evidence)
            best = best_candidates(predicted, gold_items, norm)
            competing = Counter(best.values())
            boiler = templated_definitions(pred.terms, norm)
            for p in pred.terms:
                if p.id in to_gold:
                    if p.id in boiler and level.rank < 2:
                        add(
                            "1_vocabulary",
                            "definitions",
                            "missed",
                            "no_comment",
                            p.id,
                            f"template definition: {(p.definition or '')[:80]}",
                        )
                    continue
                cause, evidence = "other", p.pref_label
                if best.get(p.id) and competing[best[p.id]] > 1:
                    cause, evidence = "duplicate_concept", f"competes for {best[p.id]}"
                add("1_vocabulary", "terms", "extra", cause, p.id, evidence)

        if "taxonomy" in stages:
            gold_edges = {(e.source, e.target) for e in track.hierarchy}
            mapped = {
                (to_gold[c], to_gold[q]) for c, q in pred.hierarchy if c in to_gold and q in to_gold
            }
            for child, parent in sorted(gold_edges - mapped):
                cause = (
                    "wrong_hierarchy_direction" if (parent, child) in mapped else "missing_relation"
                )
                add("3_taxonomy", "edges", "missed", cause, f"{child} -> {parent}", "")

        if "map" in stages:
            gold_cols: set[tuple[str, str | None]] = {
                (m.table, m.column) for m in track.mappings if m.column and m.term
            }
            pred_cols = {(pm.table, pm.column) for pm in pred.mappings if pm.column}
            if not pred.mappings:
                add(
                    "2_map",
                    "column_mappings",
                    "missed",
                    "other:no_realizations",
                    f"{len(gold_cols)} columns",
                    "the model realizes no table or column",
                    weight=len(gold_cols),
                )
            else:
                for table, column in sorted(gold_cols - pred_cols):
                    add(
                        "2_map",
                        "column_mappings",
                        "missed",
                        "other:column_not_realized",
                        f"{table}.{column}",
                        "the model realizes other columns, not this one",
                    )
                gold_term: dict[tuple[str, str | None], str | None] = {
                    (m.table, m.column): m.term for m in track.mappings if m.column
                }
                for pm in pred.mappings:
                    key = (pm.table, pm.column)
                    if (
                        pm.column
                        and key in gold_cols
                        and to_gold.get(pm.concept) != gold_term.get(key)
                    ):
                        add(
                            "2_map",
                            "column_mappings",
                            "missed",
                            "other:column_as_attribute",
                            f"{pm.table}.{pm.column}",
                            f"realized on {pm.concept}, gold term {gold_term.get(key)}",
                        )

        if "ontology" in stages:
            classes = align(
                [Item(c.id, (c.label,)) for c in pred.classes],
                [Item(c.id, (c.label,)) for c in track.classes],
                norm,
                strict=False,
            )
            cmap = {m.pred: m.gold for m in classes}
            pred_pairs = {
                (cmap.get(op.domain or ""), cmap.get(op.range or ""))
                for op in pred.object_properties
            }
            pred_domains = {d for d, _ in pred_pairs}
            for op in track.object_properties:
                if (op.domain, op.range) in pred_pairs:
                    continue
                if level.rank < 1:
                    cause = "no_key"
                elif op.domain in pred_domains:
                    cause = "wrong_domain_range"
                else:
                    cause = "missing_relation"
                add(
                    "5_ontology",
                    "object_properties",
                    "missed",
                    cause,
                    op.id,
                    f"{op.domain} -> {op.range}",
                )
            gold_dp = {(dp.domain, norm.key(dp.label)) for dp in track.datatype_properties}
            op_ids = {op.id for op in track.object_properties}
            fk_columns = {m.column for m in track.mappings if m.column and m.property in op_ids}
            for dp in pred.datatype_properties:
                if (cmap.get(dp.domain or ""), norm.key(dp.label)) in gold_dp:
                    continue
                if _technical(dp.label):
                    cause = "technical_column_promoted"
                elif dp.label in fk_columns:
                    cause = "other:fk_column_as_attribute"
                else:
                    cause = "other"
                add("5_ontology", "datatype_properties", "extra", cause, dp.id, dp.label)
    return out


def group_findings(findings: list[Finding], results: dict[str, Any]) -> list[Group]:
    """Group, count and rank by F1 impact (from ``results.json`` metric blocks)."""
    blocks: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for run in results.get("runs", []):
        for track, body in (run.get("tracks") or {}).items():
            for stage, metrics in ((body or {}).get("stages") or {}).items():
                for metric, block in metrics.items():
                    if isinstance(block, dict) and metric.endswith("_relaxed"):
                        blocks[(run["run"], track, stage, metric[: -len("_relaxed")])] = block
    grouped: dict[tuple[str, str, str, str, str, str], Group] = {}
    per_run: dict[tuple[str, str, str, str, str, str], Counter[str]] = defaultdict(Counter)
    for f in findings:
        key = (f.dataset, f.track, f.stage, f.metric, f.side, f.cause)
        g = grouped.setdefault(key, Group(*key))
        g.count += f.weight
        per_run[key][f.run] += f.weight
        if len(g.examples) < 5:
            g.examples.append(f)
    for key, g in grouped.items():
        gains: list[float] = []
        for run_name, k in per_run[key].items():
            block = blocks.get((run_name, g.track, g.stage, g.metric))
            if not block:
                continue
            tp, pred, gold = int(block["tp"]), int(block["predicted"]), int(block["gold"])
            fixed = (
                _f1(tp + k, pred + k, gold)
                if g.side == "missed"
                else _f1(tp, max(pred - k, 0), gold)
            )
            gains.append(max(fixed - _f1(tp, pred, gold), 0.0))
        g.runs = sorted(per_run[key])
        g.impact = round(sum(gains) / len(gains), 4) if gains else 0.0
    return sorted(grouped.values(), key=lambda g: (-g.impact, -g.count, g.cause, g.stage))


def render_findings(groups: list[Group], session: str, top: int = 15) -> str:
    today = date.today().isoformat()
    lines = [
        f"# Benchmark findings, {today}",
        "",
        f"From session(s) `{session}` (`lakeloom-bench findings`, FR-BEN-27). "
        "Each group is a set of "
        "misses or false positives that share a root cause, ranked by the F1 gain if the "
        "group alone were fixed (relaxed alignment, mean over the runs it appears in). This "
        "file is input for improvement pull requests; it does not change product code.",
        "",
        "| # | Cause | Dataset / track | Stage · metric | Side | Items | F1 gain "
        "| Suspected component |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for i, g in enumerate(groups[:top], start=1):
        cause = cause_info(g.cause, g.stage)
        lines.append(
            f"| {i} | `{g.cause}` | {g.dataset} / {g.track} | {g.stage} · {g.metric} | {g.side} "
            f"| {g.count} | {g.impact:.3f} | {cause.component} |"
        )
    for i, g in enumerate(groups[:top], start=1):
        cause = cause_info(g.cause, g.stage)
        lines += [
            "",
            f"## {i}. `{g.cause}`: {g.count} {g.side} in {g.dataset} {g.track}, "
            f"{g.stage} {g.metric}",
            "",
            f"- **Finding id:** `BF-{today}-{i:02d}`",
            f"- **Runs:** {', '.join(g.runs)}",
            f"- **Suspected component:** {cause.component}",
            f"- **Proposed improvement:** {cause.improvement}",
            f"- **Requirements:** {cause.requirements}",
            "- **Examples:**",
        ]
        lines += [f"  - `{e.item}`" + (f": {e.evidence}" if e.evidence else "") for e in g.examples]
    if len(groups) > top:
        lines += [
            "",
            f"{len(groups) - top} smaller groups are left out; see `findings.json` in the session.",
        ]
    return "\n".join(lines) + "\n"


def session_findings(session: Path, data_dir: Path) -> tuple[list[Finding], list[Group]]:
    meta = json.loads((session / "session.json").read_text(encoding="utf-8"))
    results = json.loads((session / "results.json").read_text(encoding="utf-8"))
    findings: list[Finding] = []
    golds: dict[str, GoldFile] = {}
    for name in meta["runs"]:
        folder = session / name
        dataset = json.loads((folder / "run.json").read_text(encoding="utf-8"))["dataset"]
        gold = golds.setdefault(dataset, load_gold(data_dir, dataset))
        findings.extend(classify_run(folder, gold, data_dir))
    return findings, group_findings(findings, results)
