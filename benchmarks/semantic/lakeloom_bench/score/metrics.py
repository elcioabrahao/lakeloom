"""Per-stage metrics (spec §7, FR-BEN-17-19).

Every set metric is precision / recall / F1, *strict* (alignment tiers 1-2) and *relaxed*
(tiers 1-4). A value is ``None`` when it is undefined (nothing predicted, or nothing in
the gold), never 0 by convention, so "not measurable" and "wrong" stay distinct.

Which stages a track is scored on comes from its ``scope`` (gold): ``vocabulary`` → stage 1,
``map`` → 2, ``taxonomy`` → 3, ``thesaurus`` → 4, ``ontology`` → 5. Stage 6 (release) and
the operational figures belong to the run, not to a track.

Conventions, where the spec leaves room:

- **Hierarchy P/R** count every predicted and every gold edge, not only edges between
  aligned terms. Unaligned edges are misses on both sides.
- **Ancestor-relaxed:** a predicted edge is right if the gold's transitive closure holds
  it. A gold edge is recalled if the predicted closure holds it.
- **Orphan rate:** the share of predicted terms that have neither a broader nor a
  narrower term.
- **Substantive definition coverage:** like definition coverage, but a definition shared as a
  template by three or more terms (identifiers masked) does not count.
- **Duplicate rate:** the share of predicted terms whose best gold candidate is also the
  best candidate of another predicted term (counting every term after the first).
- **Object properties:** match when domain and range align (class alignment of the same
  strictness), one-to-one by label similarity. **Domain/range accuracy** is the share of
  label-aligned (relaxed) property pairs whose domain and range both align.
- **Query-vocabulary coverage** (FR-BEN-21, NPD): the share of the classes and
  properties the dataset's own queries use that have a matched counterpart (classes
  through class alignment, properties through property matching), strict and relaxed.
- **Datatype properties:** match when the domain aligns and the labels align in the same
  tiers as terms. **Datatype accuracy** compares XSD families (integer, decimal, string,
  date, dateTime, boolean) over relaxed matches.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment  # pyright: ignore[reportUnknownVariableType]

from lakeloom_bench.gold.model import GoldTrack
from lakeloom_bench.score.align import Item, Match, align, best_candidates, tier_of
from lakeloom_bench.score.normalise import Normaliser
from lakeloom_bench.score.predict import Prediction, PTerm

__all__ = [
    "StageInputs",
    "closure",
    "datatype_family",
    "depth",
    "prf",
    "query_coverage",
    "score_track",
    "templated_definitions",
]

_STAGES = {
    "vocabulary": "1_vocabulary",
    "map": "2_map",
    "taxonomy": "3_taxonomy",
    "thesaurus": "4_thesaurus",
    "ontology": "5_ontology",
}


def _r(value: float | None) -> float | None:
    return None if value is None else round(value, 4)


def _f1(precision: float | None, recall: float | None) -> float | None:
    """Harmonic mean; when one side is undefined (nothing predicted, or an empty gold), F1 is
    0 if the other side is 0 (everything missed, or everything wrong) and undefined otherwise."""
    if precision is None or recall is None:
        other = recall if precision is None else precision
        return 0.0 if other == 0 else None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def prf(tp: int, n_pred: int, n_gold: int) -> dict[str, Any]:
    precision = tp / n_pred if n_pred else None
    recall = tp / n_gold if n_gold else None
    f1 = _f1(precision, recall)
    return {
        "tp": tp,
        "predicted": n_pred,
        "gold": n_gold,
        "precision": _r(precision),
        "recall": _r(recall),
        "f1": _r(f1),
    }


def closure(edges: Iterable[tuple[str, str]]) -> set[tuple[str, str]]:
    parents: dict[str, set[str]] = defaultdict(set)
    for child, parent in edges:
        parents[child].add(parent)
    result: set[tuple[str, str]] = set()
    for start in list(parents):
        stack, seen = list(parents[start]), set[str]()
        while stack:
            node = stack.pop()
            if node in seen or node == start:
                continue
            seen.add(node)
            result.add((start, node))
            stack.extend(parents.get(node, ()))
    return result


def depth(edges: Iterable[tuple[str, str]]) -> int:
    """Longest child → … → root path, in edges (cycles are cut)."""
    parents: dict[str, set[str]] = defaultdict(set)
    for child, parent in edges:
        parents[child].add(parent)
    memo: dict[str, int] = {}

    def up(node: str, trail: frozenset[str]) -> int:
        if node in memo:
            return memo[node]
        best = 0
        for parent in parents.get(node, ()):
            if parent not in trail:
                best = max(best, 1 + up(parent, trail | {node}))
        memo[node] = best
        return best

    return max((up(n, frozenset()) for n in list(parents)), default=0)


_FAMILIES = {
    "integer": "integer",
    "int": "integer",
    "long": "integer",
    "short": "integer",
    "byte": "integer",
    "nonnegativeinteger": "integer",
    "positiveinteger": "integer",
    "decimal": "decimal",
    "double": "decimal",
    "float": "decimal",
    "string": "string",
    "normalizedstring": "string",
    "token": "string",
    "anyuri": "string",
    "date": "date",
    "datetime": "dateTime",
    "datetimestamp": "dateTime",
    "boolean": "boolean",
}


def datatype_family(xsd: str | None) -> str | None:
    if xsd is None:
        return None
    local = xsd.rsplit("#", 1)[-1].rsplit(":", 1)[-1].lower()
    return _FAMILIES.get(local, local)


_IDENTIFIER = re.compile(r"\S*[._/]\S*")


def templated_definitions(terms: Iterable[PTerm], norm: Normaliser, minimum: int = 3) -> set[str]:
    """Ids of terms whose definition is a template shared by at least ``minimum`` terms.

    Identifiers (tokens with ``.``, ``_`` or ``/``) and the term's own name tokens are
    masked first, so "Concept derived from table omop.cdm.person." and the same sentence
    for another table are one template. Such text says nothing about the term.
    """
    reduced: dict[str, str] = {}
    for term in terms:
        if not term.definition:
            continue
        own = set(norm.tokens(term.pref_label)) | set(norm.tokens(term.id))
        masked = _IDENTIFIER.sub("<id>", term.definition)
        words = [w for w in re.findall(r"<id>|\w+", masked.casefold()) if w not in own]
        reduced[term.id] = " ".join(words)
    counts = Counter(reduced.values())
    return {tid for tid, text in reduced.items() if counts[text] >= minimum}


def query_coverage(vocabulary: Iterable[str], matched: set[str]) -> dict[str, Any]:
    """FR-BEN-21: share of the query vocabulary with an aligned counterpart.

    ``C:<name>`` is covered when that gold class is aligned; ``prop:<name>`` when the gold
    property ``prop:<name>`` or any ``prop:<name>@<Class>`` is matched.
    """
    items = sorted(set(vocabulary))
    covered = [
        q
        for q in items
        if q in matched or (q.startswith("prop:") and any(m.startswith(q + "@") for m in matched))
    ]
    return {
        "covered": len(covered),
        "total": len(items),
        "coverage": _r(len(covered) / len(items) if items else None),
        "missing": [q for q in items if q not in covered],
    }


@dataclass(frozen=True)
class StageInputs:
    """What a run contributes besides its prediction: Lakeloom's own reports."""

    reports: dict[str, dict[str, Any]]  # report.<tool>.json contents by tool
    glossary_quality: dict[str, Any] | None
    shacl: dict[str, Any]


def _term_items(track: GoldTrack, pred: Prediction) -> tuple[list[Item], list[Item]]:
    gold_cols: dict[str, set[tuple[str, str | None]]] = defaultdict(set)
    for m in track.mappings:
        if m.term:
            gold_cols[m.term].add((m.table, m.column))
    pred_cols: dict[str, set[tuple[str, str | None]]] = defaultdict(set)
    for pm in pred.mappings:
        pred_cols[pm.concept].add((pm.table, pm.column))
    gold = [
        Item(t.id, (t.pref_label, *t.alt_labels), frozenset(gold_cols.get(t.id, set())))
        for t in track.terms
    ]
    predicted = [
        Item(t.id, (t.pref_label, *t.alt_labels), frozenset(pred_cols.get(t.id, set())))
        for t in pred.terms
    ]
    return predicted, gold


def _tiers(matches: list[Match]) -> dict[str, int]:
    counts = Counter(m.tier for m in matches)
    return {str(t): counts.get(t, 0) for t in (1, 2, 3, 4)}


def _vocabulary(
    track: GoldTrack,
    pred: Prediction,
    norm: Normaliser,
    align_s: list[Match],
    align_r: list[Match],
    predicted: list[Item],
    gold: list[Item],
    inputs: StageInputs,
) -> dict[str, Any]:
    n_pred, n_gold = len(pred.terms), len(track.terms)
    matched = {m.pred: m.gold for m in align_r}
    by_gold = {t.id: t for t in track.terms}
    by_pred = {t.id: t for t in pred.terms}
    gold_alts = sum(len(t.alt_labels) for t in track.terms)
    found = 0
    for p_id, g_id in matched.items():
        p_keys = {norm.key(x) for x in (by_pred[p_id].pref_label, *by_pred[p_id].alt_labels)}
        found += sum(norm.key(a) in p_keys for a in by_gold[g_id].alt_labels)
    boilerplate = templated_definitions(pred.terms, norm)
    best = best_candidates(predicted, gold, norm)
    groups = Counter(best.values())
    duplicates = sum(n - 1 for n in groups.values() if n > 1)
    return {
        "terms_strict": prf(len(align_s), n_pred, n_gold),
        "terms_relaxed": prf(len(align_r), n_pred, n_gold),
        "match_tiers_relaxed": _tiers(align_r),
        "definition_coverage": _r(
            sum(1 for t in pred.terms if t.definition) / n_pred if n_pred else None
        ),
        "substantive_definition_coverage": _r(
            sum(1 for t in pred.terms if t.definition and t.id not in boilerplate) / n_pred
            if n_pred
            else None
        ),
        "synonym_recall": _r(found / gold_alts if gold_alts else None),
        "duplicate_rate": _r(duplicates / n_pred if n_pred else None),
        "lakeloom_glossary_quality": inputs.glossary_quality,
    }


def _map(
    track: GoldTrack,
    pred: Prediction,
    align_s: list[Match],
    align_r: list[Match],
    inputs: StageInputs,
) -> dict[str, Any]:
    gold_cols: dict[tuple[str, str], set[str]] = defaultdict(set)
    for m in track.mappings:
        if m.column and m.term:
            gold_cols[(m.table, m.column)].add(m.term)
    gold_tables = {m.table for m in track.mappings if m.column is None}
    pred_cols = [(pm.table, pm.column, pm.concept) for pm in pred.mappings if pm.column]
    out: dict[str, Any] = {}
    for name, matches in (("strict", align_s), ("relaxed", align_r)):
        to_gold = {m.pred: m.gold for m in matches}
        tp = sum(
            1 for t, c, concept in pred_cols if to_gold.get(concept) in gold_cols.get((t, c), set())
        )
        out[f"column_mappings_{name}"] = prf(tp, len(pred_cols), len(gold_cols))
    mapped_tables = {pm.table for pm in pred.mappings}
    out["table_coverage"] = _r(
        len(gold_tables & mapped_tables) / len(gold_tables) if gold_tables else None
    )
    build = inputs.reports.get("build_map") or {}
    total = build.get("total_columns") or 0
    out["columns_realized"] = _r((build.get("mapped_columns") or 0) / total if total else None)
    check = inputs.reports.get("validate_map") or {}
    out["validate_map"] = {
        "errors": check.get("error_count"),
        "warnings": check.get("warning_count"),
    }
    return out


def _taxonomy(
    track: GoldTrack, pred: Prediction, align_s: list[Match], align_r: list[Match]
) -> dict[str, Any]:
    gold_direct = {(e.source, e.target) for e in track.hierarchy}
    gold_closure = closure(gold_direct)
    out: dict[str, Any] = {}
    for name, matches in (("strict", align_s), ("relaxed", align_r)):
        to_gold = {m.pred: m.gold for m in matches}
        mapped = {
            (to_gold[c], to_gold[p]) for c, p in pred.hierarchy if c in to_gold and p in to_gold
        }
        out[f"edges_{name}"] = prf(len(mapped & gold_direct), len(pred.hierarchy), len(gold_direct))
        if name == "relaxed":
            pred_closure = closure(mapped)
            tp_pred = len(mapped & gold_closure)
            tp_gold = len(gold_direct & pred_closure)
            precision = tp_pred / len(pred.hierarchy) if pred.hierarchy else None
            recall = tp_gold / len(gold_direct) if gold_direct else None
            out["edges_ancestor_relaxed"] = {
                "precision": _r(precision),
                "recall": _r(recall),
                "f1": _r(_f1(precision, recall)),
            }
            out["inverted_edges"] = sum(1 for c, p in mapped if (p, c) in gold_closure)
    linked = {c for c, _ in pred.hierarchy} | {p for _, p in pred.hierarchy}
    n_pred = len(pred.terms)
    out["orphan_rate"] = _r(
        sum(1 for t in pred.terms if t.id not in linked) / n_pred if n_pred else None
    )
    out["depth_predicted"] = depth(pred.hierarchy)
    out["depth_gold"] = depth(gold_direct)
    return out


def _thesaurus(
    track: GoldTrack,
    pred: Prediction,
    norm: Normaliser,
    align_s: list[Match],
    align_r: list[Match],
    inputs: StageInputs,
) -> dict[str, Any]:
    gold_related = {tuple(sorted((e.source, e.target))) for e in track.related}
    gold_syn = {(t.id, norm.key(a)) for t in track.terms for a in t.alt_labels}
    pred_syn_total = sum(len(t.alt_labels) for t in pred.terms)
    out: dict[str, Any] = {}
    for name, matches in (("strict", align_s), ("relaxed", align_r)):
        to_gold = {m.pred: m.gold for m in matches}
        mapped = {
            tuple(sorted((to_gold[a], to_gold[b])))
            for a, b in pred.related
            if a in to_gold and b in to_gold
        }
        out[f"related_{name}"] = prf(
            len(mapped & gold_related), len(pred.related), len(gold_related)
        )
        pred_syn = {
            (to_gold[t.id], norm.key(a))
            for t in pred.terms
            if t.id in to_gold
            for a in t.alt_labels
        }
        out[f"synonyms_{name}"] = prf(len(pred_syn & gold_syn), pred_syn_total, len(gold_syn))
    notes = inputs.reports.get("get_annotation_stats") or {}
    total = notes.get("total_concepts") or 0
    out["scope_note_coverage"] = _r((notes.get("with_scope_note") or 0) / total if total else None)
    out["deprecated_concepts"] = notes.get("deprecated")
    check = inputs.reports.get("validate_thesaurus") or {}
    out["validate_thesaurus"] = {
        "errors": check.get("error_count"),
        "warnings": check.get("warning_count"),
    }
    return out


def _assign(scores: Any) -> list[tuple[int, int]]:
    if scores.size == 0:
        return []
    rows, cols = linear_sum_assignment(-scores)
    return [(i, j) for i, j in zip(rows.tolist(), cols.tolist(), strict=True) if scores[i, j] > 0]


def _ontology(
    track: GoldTrack, pred: Prediction, norm: Normaliser, inputs: StageInputs
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    gold_classes = [Item(c.id, (c.label,)) for c in track.classes]
    pred_classes = [Item(c.id, (c.label,)) for c in pred.classes]
    gold_ops = sorted(track.object_properties, key=lambda p: p.id)
    gold_dps = sorted(track.datatype_properties, key=lambda p: p.id)
    pred_ops = sorted(pred.object_properties, key=lambda p: p.id)
    pred_dps = sorted(pred.datatype_properties, key=lambda p: p.id)
    for name, strict in (("strict", True), ("relaxed", False)):
        cls = align(pred_classes, gold_classes, norm, strict=strict)
        out[f"classes_{name}"] = prf(len(cls), len(pred_classes), len(gold_classes))
        cmap = {m.pred: m.gold for m in cls}
        max_tier = 2 if strict else 3

        def label_score(a: str, b: str, tier_cap: int) -> float:
            hit = tier_of(
                Item("p", (a,)), Item("g", (b,)), [norm.tokens(a)], [norm.tokens(b)], 0.8, tier_cap
            )
            return hit[1] if hit else 0.0

        scores = np.zeros((len(pred_ops), len(gold_ops)))
        for i, p in enumerate(pred_ops):
            for j, g in enumerate(gold_ops):
                if (
                    p.domain
                    and p.range
                    and cmap.get(p.domain) == g.domain
                    and cmap.get(p.range) == g.range
                ):
                    scores[i, j] = 0.5 + label_score(p.label, g.label, max_tier)
        op_pairs = _assign(scores)
        out[f"object_properties_{name}"] = prf(len(op_pairs), len(pred_ops), len(gold_ops))
        matched: set[str] = set(cmap.values()) | {gold_ops[j].id for _, j in op_pairs}

        scores = np.zeros((len(pred_dps), len(gold_dps)))
        for i, p in enumerate(pred_dps):
            for j, g in enumerate(gold_dps):
                if p.domain and cmap.get(p.domain) == g.domain:
                    scores[i, j] = label_score(p.label, g.label, max_tier)
        pairs = _assign(scores)
        out[f"datatype_properties_{name}"] = prf(len(pairs), len(pred_dps), len(gold_dps))
        matched |= {gold_dps[j].id for _, j in pairs}
        if track.query_vocabulary:
            out[f"query_vocabulary_coverage_{name}"] = query_coverage(
                track.query_vocabulary, matched
            )
        if not strict:
            same = sum(
                datatype_family(pred_dps[i].datatype) == datatype_family(gold_dps[j].datatype)
                for i, j in pairs
            )
            out["datatype_accuracy"] = _r(same / len(pairs) if pairs else None)
            label_matches = align(
                [Item(p.id, (p.label,)) for p in pred_ops],
                [Item(g.id, (g.label,)) for g in gold_ops],
                norm,
                strict=False,
            )
            by_p = {p.id: p for p in pred_ops}
            by_g = {g.id: g for g in gold_ops}
            ok = sum(
                1
                for m in label_matches
                if by_p[m.pred].domain is not None
                and cmap.get(by_p[m.pred].domain or "") == by_g[m.gold].domain
                and cmap.get(by_p[m.pred].range or "") == by_g[m.gold].range
            )
            out["object_property_domain_range_accuracy"] = _r(
                ok / len(label_matches) if label_matches else None
            )
            out["object_property_label_matches"] = len(label_matches)
    check = inputs.reports.get("validate_model") or {}
    out["validate_model"] = {"conforms": check.get("conforms"), "counts": check.get("counts")}
    out["shacl"] = inputs.shacl
    return out


def score_track(
    track: GoldTrack, pred: Prediction, norm: Normaliser, inputs: StageInputs
) -> dict[str, Any]:
    predicted, gold = _term_items(track, pred)
    align_s = align(predicted, gold, norm, strict=True)
    align_r = align(predicted, gold, norm, strict=False)
    stages: dict[str, Any] = {}
    for stage in track.scope.stages:
        key = _STAGES.get(stage)
        if key is None:
            continue
        if stage == "vocabulary":
            stages[key] = _vocabulary(track, pred, norm, align_s, align_r, predicted, gold, inputs)
        elif stage == "map":
            stages[key] = _map(track, pred, align_s, align_r, inputs)
        elif stage == "taxonomy":
            stages[key] = _taxonomy(track, pred, align_s, align_r)
        elif stage == "thesaurus":
            stages[key] = _thesaurus(track, pred, norm, align_s, align_r, inputs)
        elif stage == "ontology":
            stages[key] = _ontology(track, pred, norm, inputs)
    return {
        "stages": stages,
        "alignment": {
            "strict": [[m.pred, m.gold, m.tier] for m in align_s],
            "relaxed": [[m.pred, m.gold, m.tier] for m in align_r],
        },
    }
