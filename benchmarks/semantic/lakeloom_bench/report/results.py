"""``results.json`` (FR-BEN-24): the scores of one benchmark session.

A *session* is one ``lakeloom-bench run`` (or ``all``): one or more runs (dataset x level x
mode x repetition), stored under ``.bench-data/runs/<session id>/``. Metric blocks are
plain JSON objects (see ``score/metrics.py`` for their keys); the envelope is typed here.
The JSON Schema in ``docs/schemas/bench-results.schema.json`` is generated from these
models, and a unit test keeps it current.

Determinism (FR-BEN-20): no wall-clock values are added at scoring time; everything comes
from the stored run, floats are rounded to four places, and keys are sorted. Scoring the
same session twice gives byte-identical files.
"""

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

__all__ = [
    "RESULTS_SCHEMA_VERSION",
    "SCORER_VERSION",
    "Aggregate",
    "ResultsFile",
    "RunResult",
    "dump_results",
    "results_schema_text",
]

RESULTS_SCHEMA_VERSION = 1
SCORER_VERSION = "1"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunResult(_Model):
    run: str  # folder name inside the session
    dataset: str
    level: str
    mode: str
    repetition: int
    status: str
    stopped_at: str | None = None
    error: dict[str, str] | None = None
    tracks: dict[str, dict[str, Any]]  # track -> {"stages": {...}}
    release: dict[str, Any]  # stage 6
    operational: dict[str, Any]


class Aggregate(_Model):
    """Mean and standard deviation of one numeric metric across repetitions (FR-BEN-19)."""

    dataset: str
    level: str
    mode: str
    track: str
    metric: str  # dotted path inside the track's stages
    n: int
    mean: float
    std: float


class ResultsFile(_Model):
    schema_version: Literal[1] = RESULTS_SCHEMA_VERSION
    scorer_version: str = SCORER_VERSION
    gold_versions: dict[str, str]
    session: str
    profile: str | None
    notes: list[str]
    runs: list[RunResult]
    aggregates: list[Aggregate]


def results_schema_text() -> str:
    schema = ResultsFile.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = (
        "https://github.com/elcioabrahao/lakeloom/docs/schemas/bench-results.schema.json"
    )
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def dump_results(results: ResultsFile, path: Path) -> None:
    path.write_text(
        json.dumps(results.model_dump(mode="json"), indent=1, sort_keys=True, ensure_ascii=False)
        + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    # Regenerate: uv run --group bench python -m lakeloom_bench.report.results \
    #     > docs/schemas/bench-results.schema.json
    print(results_schema_text(), end="")
