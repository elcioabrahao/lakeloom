"""Deterministic run mode (FR-BEN-11): Lakeloom's own rules, no LLM.

For one dataset at one level, against model ``bench_<dataset>_<level>``:

1. ``clean``: delete the model left by an earlier run (NFR-BEN-02).
2. ``create_model`` (dry run, then confirm).
3. ``scan_lake_source`` of the level's catalog with column profiles.
4. ``propose_from_scan`` → ``submit_proposal`` → approval by the human reviewer
   (``review``), in foreign-key-ordered batches of tables that each fit one proposal part
   (``batches``; ADR 0019 finding 1). Then the same scan is proposed once more, which
   realizes the tables and columns of the approved concepts (R-DEDUPE, ADR 0012), and
   that proposal is approved too. The deterministic mapper is the only author.
5. Stage tools that need no agent:
   - ``harvest_vocabulary_candidates`` on the scanned column names;
   - ``assess_taxonomy_coverage`` with the scanned table names as topics.
   Their output is recorded. Nothing they suggest is proposed, because no tool turns
   their suggestions into operations without an author.
6. ``create_release`` (stage 6). The released model is exported twice per RDF format, to
   check that releases are byte-identical and parse.
7. Every deliverable and stage report (``exports``).

Each step's wall time, the MCP calls and the Lakeloom container's memory are recorded. A
failure stops the run, keeps everything gathered so far and records where it stopped
(NFR-BEN-09).
"""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from rdflib import Graph

from lakeloom_bench.runner.batches import plan_batches, scan_graph
from lakeloom_bench.runner.cleanup import delete_model
from lakeloom_bench.runner.exports import pull_exports
from lakeloom_bench.runner.mcp_client import LakeloomClient, ToolError
from lakeloom_bench.runner.metadata import container_memory_mib
from lakeloom_bench.runner.review import Policy, ReviewRecord, review

__all__ = ["REQUIRED_TOOLS", "RunRecord", "model_slug", "release_model", "run_deterministic"]

REQUIRED_TOOLS: tuple[str, ...] = (
    "create_model",
    "scan_lake_source",
    "propose_from_scan",
    "submit_proposal",
    "review_proposal",
    "discard_proposal",
    "harvest_vocabulary_candidates",
    "assess_taxonomy_coverage",
    "build_map",
    "validate_map",
    "validate_thesaurus",
    "validate_model",
    "get_model_stats",
    "get_annotation_stats",
    "assess_realization_coverage",
    "get_next_steps",
    "create_release",
    "export_glossary",
    "export_data_dictionary",
    "export_map",
    "export_taxonomy",
    "export_synonyms",
    "export_model",
)

# Estimated operations per proposal batch: below OpenMetadata's limit of 1000 operations
# per native change set, with room for axioms the estimate does not count.
BATCH_BUDGET = 800
# How long a release waits for the Git publication of just-approved changes.
GIT_WAIT_SECONDS = 300

_RDF_FORMATS = {"turtle": "turtle", "skos": "turtle", "jsonld": "json-ld", "rdfxml": "xml"}


def model_slug(dataset: str, level: str) -> str:
    return f"bench_{dataset}_{level.lower()}"


@dataclass
class RunRecord:
    dataset: str
    level: str
    mode: str
    repetition: int
    source: str
    catalog: str
    model: str
    status: str = "running"  # running | completed | failed
    stopped_at: str | None = None
    error: dict[str, str] | None = None
    scan_id: str | None = None
    scan_tables: int = 0
    proposals: list[str] = field(default_factory=list[str])
    batches: list[int] = field(default_factory=list[int])  # tables per proposal batch
    agent: dict[str, Any] = field(default_factory=dict[str, Any])  # agent mode only
    reviews: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    release: dict[str, Any] = field(default_factory=dict[str, Any])
    stage_seconds: dict[str, float] = field(default_factory=dict[str, float])
    memory_mib: dict[str, float] = field(default_factory=dict[str, float])
    calls: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    started_at: float = 0.0
    finished_at: float = 0.0

    def save(self, folder: Path) -> None:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "run.json").write_text(
            json.dumps(asdict(self), indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )


async def release_model(client: LakeloomClient, model: str) -> dict[str, Any]:
    # Approval publishes to Git asynchronously; a release asked for too early is refused
    # with "not in Git yet". Wait for the publication, as an operator would.
    waited = 0.0
    while True:
        try:
            out = await client.confirm("create_release", {"model": model})
            break
        except ToolError as exc:
            if "not in Git yet" not in exc.message or waited >= GIT_WAIT_SECONDS:
                raise
            await asyncio.sleep(10)
            waited += 10
    released = (out.get("result") or {}).get("release") or {}
    version = str(released.get("version") or "") if out.get("released") else ""
    result: dict[str, Any] = {
        "waited_for_git_seconds": waited,
        "created": bool(version),
        "version": version,
        "tag": released.get("tag"),
        "formats": {},
    }
    if not version:
        result["detail"] = {k: v for k, v in out.items() if k not in ("summary", "preview")}
        return result
    for fmt, parser in _RDF_FORMATS.items():
        args = {"model": model, "format": fmt, "version": version}
        _, first = await client.call_raw("export_model", args)
        _, second = await client.call_raw("export_model", args)
        try:
            triples = len(Graph().parse(data=first, format=parser))
            parsed = True
        except Exception:  # any parser failure is a stage-6 failure
            triples, parsed = 0, False
        result["formats"][fmt] = {
            "identical": first == second,
            "parses": parsed,
            "triples": triples,
        }
    return result


async def run_deterministic(
    client: LakeloomClient,
    record: RunRecord,
    folder: Path,
    *,
    om_url: str,
    repo: Path,
    policy: Policy = "approve_all",
    progress: Callable[[str], None] = lambda _msg: None,
) -> RunRecord:
    record.started_at = time.time()
    step = "start"

    def mark(name: str, started: float) -> None:
        record.stage_seconds[name] = round(time.monotonic() - started, 2)
        memory = container_memory_mib(repo)
        if memory is not None:
            record.memory_mib[name] = memory
        progress(f"{record.model}: {name} done in {record.stage_seconds[name]}s")

    try:
        step = "clean"
        t = time.monotonic()
        await delete_model(client, om_url, record.model)
        mark(step, t)

        step = "create_model"
        t = time.monotonic()
        await client.confirm(
            "create_model",
            {"name": record.model, "description": f"Lakeloom benchmark: {record.catalog}"},
        )
        mark(step, t)

        step = "scan"
        t = time.monotonic()
        scan = await client.call(
            "scan_lake_source",
            {"source": record.source, "catalogs": [record.catalog], "profile": True},
        )
        record.scan_id = str(scan["scan_id"])
        tables = (scan.get("record") or {}).get("tables") or []
        record.scan_tables = len(tables)
        mark(step, t)

        # Propose and approve in foreign-key-ordered batches (runner/batches.py, finding 1).
        graph, estimates = scan_graph(tables)
        batches = plan_batches(graph, estimates, BATCH_BUDGET)
        record.batches = [len(b) for b in batches]
        propose_seconds = review_seconds = 0.0
        for number, batch in enumerate(batches, start=1):
            step = "propose"
            t = time.monotonic()
            names = [
                f"{record.catalog}.{tb['ref']['schema']}.{name}"
                for name in batch
                for tb in tables
                if tb["ref"]["name"] == name
            ]
            proposed = await client.call(
                "propose_from_scan",
                {"scan_id": record.scan_id, "model": record.model, "tables": names},
            )
            proposal = proposed.get("proposal") or {}
            propose_seconds += time.monotonic() - t
            if not proposal.get("id"):
                continue
            record.proposals.append(str(proposal["id"]))
            step = "review"
            t = time.monotonic()
            await client.call("submit_proposal", {"proposal_id": proposal["id"]})
            decided: ReviewRecord = await review(client, proposal, policy)
            record.reviews.append(asdict(decided))
            review_seconds += time.monotonic() - t
            if decided.outcome.startswith("error:"):
                raise ToolError(
                    "review_proposal",
                    decided.outcome[6:],
                    f"batch {number}/{len(batches)}: {decided.message or ''}",
                )
            progress(
                f"{record.model}: batch {number}/{len(batches)} ({len(batch)} tables) approved"
            )
        record.stage_seconds["propose"] = round(propose_seconds, 2)
        record.stage_seconds["review"] = round(review_seconds, 2)

        # Second pass (ADR 0012, R-DEDUPE): proposing the same scan again realizes the
        # tables and columns of the concepts approved above.
        step = "realize"
        t = time.monotonic()
        again = await client.call(
            "propose_from_scan", {"scan_id": record.scan_id, "model": record.model}
        )
        realization = again.get("proposal") or {}
        if realization.get("id"):
            record.proposals.append(str(realization["id"]))
            await client.call("submit_proposal", {"proposal_id": realization["id"]})
            decided = await review(client, realization, policy)
            record.reviews.append(asdict(decided))
            if decided.outcome.startswith("error:"):
                raise ToolError("review_proposal", decided.outcome[6:], decided.message or "")
        mark(step, t)

        step = "stage_tools"
        t = time.monotonic()
        columns = sorted(
            {
                c["name"]
                for tb in tables
                for c in ((tb.get("description") or {}).get("columns") or [])
            }
        )
        topics = sorted({tb["ref"]["name"] for tb in tables})
        stage_out: dict[str, Any] = {}
        stage_out["harvest_vocabulary_candidates"] = await client.call(
            "harvest_vocabulary_candidates", {"tags": columns[:1000]}
        )
        # The tool takes at most 50 topics per call.
        stage_out["assess_taxonomy_coverage"] = {
            "chunks": [
                await client.call(
                    "assess_taxonomy_coverage",
                    {"model": record.model, "topics": topics[i : i + 50]},
                )
                for i in range(0, len(topics), 50)
            ]
        }
        exports = folder / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        for name, body in stage_out.items():
            (exports / f"report.{name}.json").write_text(
                json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8"
            )
        mark(step, t)

        step = "release"
        t = time.monotonic()
        record.release = await release_model(client, record.model)
        mark(step, t)

        step = "exports"
        t = time.monotonic()
        await pull_exports(client, record.model, record.scan_id, exports)
        mark(step, t)

        record.status = "completed"
    except Exception as exc:  # any failure ends the run; it is recorded, not raised
        record.status = "failed"
        record.stopped_at = step
        cause: BaseException = exc
        while isinstance(cause, BaseExceptionGroup) and cause.exceptions:  # anyio task groups
            cause = cause.exceptions[0]
        code = exc.code if isinstance(exc, ToolError) else type(cause).__name__
        record.error = {"code": code, "message": f"{type(cause).__name__}: {cause}"[:2000]}
        progress(f"{record.model}: stopped at {step}: {exc}")
    finally:
        record.finished_at = time.time()
        record.calls = [asdict(c) for c in client.calls]
        record.save(folder)
    return record
