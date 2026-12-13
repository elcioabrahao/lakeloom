"""Prediction ↔ gold alignment (FR-BEN-18).

Deterministic and tiered. A pair (predicted item, gold item) is a candidate in the best
tier it reaches:

====  ==================================================================  ============
Tier  Rule                                                                Score
====  ==================================================================  ============
1     normalised preferred labels are equal                               4
2     any normalised label of one equals any label of the other           3
      (alternative labels)
3     token-set Jaccard of some label pair ≥ threshold (default 0.8)      2 + J/2
4     both realize at least one same lake column (mapping-based)          1 + share/2
====  ==================================================================  ============

The one-to-one assignment maximises the total score with the Hungarian algorithm (SciPy).
*Strict* alignment allows tiers 1-2, *relaxed* tiers 1-4. Each match keeps its tier.
Items are sorted by id first, so equal inputs always give equal matches.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import linear_sum_assignment  # pyright: ignore[reportUnknownVariableType]

from lakeloom_bench.score.normalise import Normaliser, jaccard

__all__ = ["Item", "Match", "align", "best_candidates", "tier_of"]

Column = tuple[str, str | None]


@dataclass(frozen=True)
class Item:
    id: str
    labels: tuple[str, ...]  # preferred label first
    columns: frozenset[Column] = field(default_factory=frozenset[Column])


@dataclass(frozen=True)
class Match:
    pred: str
    gold: str
    tier: int
    score: float


def tier_of(
    pred: Item,
    gold: Item,
    pred_keys: Sequence[tuple[str, ...]],
    gold_keys: Sequence[tuple[str, ...]],
    threshold: float,
    max_tier: int,
) -> tuple[int, float] | None:
    if pred_keys and gold_keys and pred_keys[0] == gold_keys[0] and pred_keys[0]:
        return 1, 4.0
    if max_tier < 2:
        return None
    gold_set = {k for k in gold_keys if k}
    if any(k in gold_set for k in pred_keys if k):
        return 2, 3.0
    if max_tier < 3:
        return None
    best = max((jaccard(p, g) for p in pred_keys for g in gold_keys), default=0.0)
    if best >= threshold:
        return 3, 2.0 + best / 2
    if max_tier < 4:
        return None
    if pred.columns and gold.columns:
        shared = len(pred.columns & gold.columns)
        if shared:
            return 4, 1.0 + shared / len(pred.columns | gold.columns) / 2
    return None


def align(
    predicted: Iterable[Item],
    gold: Iterable[Item],
    normaliser: Normaliser,
    *,
    strict: bool,
    threshold: float = 0.8,
) -> list[Match]:
    preds = sorted(predicted, key=lambda i: i.id)
    golds = sorted(gold, key=lambda i: i.id)
    if not preds or not golds:
        return []
    max_tier = 2 if strict else 4
    pred_keys = [[normaliser.tokens(label) for label in p.labels] for p in preds]
    gold_keys = [[normaliser.tokens(label) for label in g.labels] for g in golds]
    scores = np.zeros((len(preds), len(golds)))
    tiers = np.zeros((len(preds), len(golds)), dtype=int)
    for i, p in enumerate(preds):
        for j, g in enumerate(golds):
            hit = tier_of(p, g, pred_keys[i], gold_keys[j], threshold, max_tier)
            if hit is not None:
                tiers[i, j], scores[i, j] = hit
    rows, cols = linear_sum_assignment(-scores)
    matches = [
        Match(preds[i].id, golds[j].id, int(tiers[i, j]), round(float(scores[i, j]), 6))
        for i, j in zip(rows.tolist(), cols.tolist(), strict=True)
        if scores[i, j] > 0
    ]
    return sorted(matches, key=lambda m: (m.gold, m.pred))


def best_candidates(
    predicted: Iterable[Item],
    gold: Iterable[Item],
    normaliser: Normaliser,
    *,
    threshold: float = 0.8,
) -> dict[str, str]:
    """Each predicted item's best relaxed candidate (ties: smallest gold id), before the
    one-to-one assignment. Used for the duplicate rate (spec §7, stage 1)."""
    golds = sorted(gold, key=lambda i: i.id)
    gold_keys = [[normaliser.tokens(label) for label in g.labels] for g in golds]
    best: dict[str, str] = {}
    for p in sorted(predicted, key=lambda i: i.id):
        keys = [normaliser.tokens(label) for label in p.labels]
        top: tuple[float, str] | None = None
        for j, g in enumerate(golds):
            hit = tier_of(p, g, keys, gold_keys[j], threshold, 4)
            if hit is not None and (top is None or hit[1] > top[0]):
                top = (hit[1], g.id)
        if top is not None:
            best[p.id] = top[1]
    return best
