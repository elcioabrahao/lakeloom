"""Comparison and the regression gate (FR-BEN-29, spec §9).

A **baseline** is ``benchmarks/semantic/baselines/<dataset>.json``: scores only, no data
(NFR-BEN-05). It holds every strict and relaxed F1 of the deterministic runs, per level and
track, with the scorer and gold versions they were computed with.

- ``compare`` sets two sessions (or a session and the baseline) side by side. It refuses
  different scorer or gold versions unless forced, and says so in its output.
- ``check`` fails when any **strict** F1 of a deterministic run drops by more than the
  tolerance (default 0.02) below the baseline for the same dataset, level and track.
  Agent-mode scores are compared and reported, but never gate.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

__all__ = [
    "BASELINES_DIR",
    "Delta",
    "VersionMismatchError",
    "baseline_from_results",
    "check",
    "compare",
    "scores",
]

BASELINES_DIR = Path(__file__).resolve().parents[2] / "baselines"
DEFAULT_TOLERANCE = 0.02

Key = tuple[str, str, str, str, str]  # dataset, level, mode, track, metric


class VersionMismatchError(Exception):
    pass


@dataclass(frozen=True)
class Delta:
    key: Key
    before: float | None
    after: float | None

    @property
    def change(self) -> float | None:
        if self.before is None or self.after is None:
            return None
        return round(self.after - self.before, 4)


def _f1_leaves(prefix: str, node: Any, out: dict[str, float | None]) -> None:
    if isinstance(node, dict):
        if "f1" in node and {"precision", "recall"} <= set(node):  # pyright: ignore[reportUnknownArgumentType]
            value = node["f1"]  # pyright: ignore[reportUnknownVariableType]
            out[f"{prefix}.f1"] = float(value) if value is not None else None  # pyright: ignore[reportUnknownArgumentType]
            return
        for key, child in node.items():  # pyright: ignore[reportUnknownVariableType]
            _f1_leaves(f"{prefix}.{key}" if prefix else str(key), child, out)  # pyright: ignore[reportUnknownArgumentType]


def scores(results: dict[str, Any]) -> dict[Key, float | None]:
    """Every F1 of a results file, averaged over repetitions."""
    sums: dict[Key, list[float | None]] = {}
    for run in results.get("runs", []):
        for track, body in (run.get("tracks") or {}).items():
            leaves: dict[str, float | None] = {}
            _f1_leaves("", (body or {}).get("stages") or {}, leaves)
            for metric, value in leaves.items():
                key = (run["dataset"], run["level"], run["mode"], track, metric)
                sums.setdefault(key, []).append(value)
    out: dict[Key, float | None] = {}
    for key, values in sums.items():
        known = [v for v in values if v is not None]
        out[key] = round(sum(known) / len(known), 4) if known else None
    return out


def _versions(results: dict[str, Any]) -> tuple[str, dict[str, str]]:
    return str(results.get("scorer_version")), dict(results.get("gold_versions") or {})


def compare(
    before: dict[str, Any], after: dict[str, Any], *, force: bool = False
) -> tuple[list[Delta], list[str]]:
    """Deltas for every F1 the two results share; notes on version differences."""
    notes: list[str] = []
    sv_a, gv_a = _versions(before)
    sv_b, gv_b = _versions(after)
    shared = set(gv_a) & set(gv_b)
    gold_diff = {d: (gv_a[d], gv_b[d]) for d in shared if gv_a[d] != gv_b[d]}
    if sv_a != sv_b or gold_diff:
        message = f"scorer {sv_a} vs {sv_b}; gold {gold_diff or 'same'}"
        if not force:
            raise VersionMismatchError(
                f"cannot compare results with different versions ({message}); use --force"
            )
        notes.append(f"FORCED comparison across versions: {message}")
    a, b = scores(before), scores(after)
    deltas = [Delta(k, a.get(k), b.get(k)) for k in sorted(set(a) & set(b))]
    return deltas, notes


def baseline_from_results(results: dict[str, Any], dataset: str) -> dict[str, Any]:
    """The committed form: deterministic scores of one dataset, scores only."""
    entries: dict[str, dict[str, dict[str, float | None]]] = {}
    for (ds, level, mode, track, metric), value in sorted(scores(results).items()):
        if ds != dataset or mode != "deterministic":
            continue
        entries.setdefault(level, {}).setdefault(track, {})[metric] = value
    return {
        "dataset": dataset,
        "scorer_version": results.get("scorer_version"),
        "gold_version": (results.get("gold_versions") or {}).get(dataset),
        "session": results.get("session"),
        "levels": entries,
    }


def baseline_as_results(baseline: dict[str, Any]) -> dict[str, Any]:
    """A baseline in the shape :func:`scores` reads, for :func:`compare`."""
    runs: list[dict[str, Any]] = []
    for level, tracks in (baseline.get("levels") or {}).items():
        stage_tracks: dict[str, Any] = {}
        for track, metrics in tracks.items():
            stages: dict[str, Any] = {}
            for metric, value in metrics.items():
                parts = metric.split(".")[:-1]  # drop the trailing "f1"
                node = stages
                for part in parts[:-1]:
                    node = node.setdefault(part, {})
                node[parts[-1]] = {"precision": None, "recall": None, "f1": value}
            stage_tracks[track] = {"stages": stages}
        runs.append(
            {
                "dataset": baseline["dataset"],
                "level": level,
                "mode": "deterministic",
                "tracks": stage_tracks,
            }
        )
    return {
        "scorer_version": baseline.get("scorer_version"),
        "gold_versions": {baseline["dataset"]: baseline.get("gold_version")},
        "runs": runs,
    }


def load_baseline(dataset: str, folder: Path = BASELINES_DIR) -> dict[str, Any] | None:
    path = folder / f"{dataset}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def check(
    results: dict[str, Any],
    *,
    folder: Path = BASELINES_DIR,
    tolerance: float = DEFAULT_TOLERANCE,
    force: bool = False,
) -> tuple[list[Delta], list[Delta], list[str]]:
    """``(regressions, all deltas, notes)`` against the committed baselines.

    Only deterministic strict F1s gate; a missing baseline is a note, not a failure.
    """
    regressions: list[Delta] = []
    deltas: list[Delta] = []
    notes: list[str] = []
    for dataset in sorted(results.get("gold_versions") or {}):
        baseline = load_baseline(dataset, folder)
        if baseline is None:
            notes.append(f"no baseline for {dataset} in {folder}")
            continue
        before = baseline_as_results(baseline)
        found, more = compare(before, results, force=force)
        notes += more
        deltas += found
        now = scores(results)
        covered = {
            (r["dataset"], r["level"])
            for r in results.get("runs", [])
            if r.get("mode") == "deterministic"
        }
        for key, value in sorted(scores(before).items()):
            ds, level, mode, _, metric = key
            if mode != "deterministic" or not metric.endswith("_strict.f1") or value is None:
                continue
            if (ds, level) not in covered:
                continue  # this session did not run that level
            after = now.get(key)
            # A metric that vanished (failed run, skipped track) is a regression too.
            if after is None or after - value < -tolerance:
                regressions.append(Delta(key, value, after))
    return regressions, deltas, notes
