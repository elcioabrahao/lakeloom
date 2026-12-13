"""Agent run mode (FR-BEN-11, FR-BEN-13, FR-BEN-14).

For one dataset, level and repetition, against model ``bench_<dataset>_<level>``:

1. ``clean``: delete the model left by an earlier run.
2. **Task.** The task is Lakeloom's own ``bootstrap_data_product`` prompt (source, model,
   and every table of the level's catalog), then its ``build_ontology`` prompt for the
   model. The fixed system prompt (``prompts/agent_system_<version>.md``) adds only the
   role, autonomy (nobody is there to agree) and one neutral sentence on the domain. A
   leakage check on these texts must pass before the agent starts.
3. **Agent.** It runs through :mod:`~lakeloom_bench.runner.agent` and reaches Lakeloom via
   the token proxy, as ``lakeloom-admin-agent`` (read, propose, admin; never review or
   publish).
   - **Reviewer:** while it works, the dev reviewer ``alice`` checks the model's pending
     reviews every ``review_every`` seconds and decides them under the review policy, as
     a person would (FR-REV-01 holds; approvals are automatic and the report says so).
   - **Guards:** a time guard and a cost guard stop the agent cleanly when a budget runs
     out.
   - **Rounds:** an agent often ends its turn right after submitting, waiting for a
     review. When it does, and the reviewer approved something meanwhile, the runner
     resumes the same session with the reviewer's fixed message
     (``prompts/agent_continue_<version>.md``). This happens up to ``max_rounds`` times,
     within the same time and cost budgets.
4. **Final sweep:** a last review of anything still pending.
5. **Tail,** as in deterministic mode: a fresh scan of the catalog (for the MAP exports),
   a release, and every export.
6. **Transcript check:** gold definitions in the transcript are classified by origin
   (prompt, tool result, the model's own knowledge); any leak is recorded and fails the
   run.
"""

import asyncio
import json
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from lakeloom_bench.datasets.base import Dataset
from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.leakage import check_agent_prompts, check_transcript
from lakeloom_bench.load.levels import Level
from lakeloom_bench.runner.agent import (
    AgentConfig,
    AgentDriver,
    AgentOutcome,
    AgentTask,
    continue_prompt,
    openrouter_usage,
    system_prompt,
)
from lakeloom_bench.runner.cleanup import delete_model
from lakeloom_bench.runner.deterministic import RunRecord, release_model
from lakeloom_bench.runner.exports import pull_exports
from lakeloom_bench.runner.mcp_client import LakeloomClient, ToolError
from lakeloom_bench.runner.metadata import container_memory_mib
from lakeloom_bench.runner.review import Policy, review
from lakeloom_bench.runner.token_proxy import token_proxy

__all__ = ["REQUIRED_PROMPTS", "pending_proposals", "run_agent"]

REQUIRED_PROMPTS = ("bootstrap_data_product", "build_ontology")


def pending_proposals(listing: Any) -> list[str]:
    """Proposal ids anywhere in a ``list_pending_reviews`` result."""
    found: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            value = node.get("id")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
            if isinstance(value, str) and value.startswith("prop_"):
                found.add(value)
            for item in node.values():  # pyright: ignore[reportUnknownVariableType]
                walk(item)
        elif isinstance(node, list):
            for item in node:  # pyright: ignore[reportUnknownVariableType]
                walk(item)

    walk(listing)
    return sorted(found)


async def _prompt_text(client: LakeloomClient, name: str, args: dict[str, str]) -> str:
    async with client._session("agent") as session:  # pyright: ignore[reportPrivateUsage]
        result = await session.get_prompt(name, args)
    return "\n".join(str(getattr(m.content, "text", "")) for m in result.messages).strip()


async def _review_pending(
    client: LakeloomClient, record: RunRecord, decided: set[str], policy: Policy
) -> None:
    listing = await client.call("list_pending_reviews", {"model": record.model}, who="reviewer")
    for pid in pending_proposals(listing):
        if pid in decided:
            continue
        shown = await client.call("get_proposal", {"proposal_id": pid}, who="reviewer")
        proposal: dict[str, object] = dict(shown.get("proposal") or {"id": pid})
        if proposal.get("status") not in (None, "submitted"):
            continue
        outcome = await review(client, proposal, policy)
        decided.add(pid)
        record.reviews.append(asdict(outcome))
        if pid not in record.proposals:
            record.proposals.append(pid)


async def run_agent(
    client: LakeloomClient,
    driver: AgentDriver,
    config: AgentConfig,
    record: RunRecord,
    folder: Path,
    *,
    dataset: Dataset,
    gold: GoldFile,
    om_url: str,
    repo: Path,
    policy: Policy = "approve_all",
    review_every: float = 15,
    progress: Callable[[str], None] = lambda _m: None,
) -> RunRecord:
    record.started_at = time.time()
    record.agent = {"config": config.public(), "driver": driver.name}
    step = "clean"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        t = time.monotonic()
        await delete_model(client, om_url, record.model)
        record.stage_seconds[step] = round(time.monotonic() - t, 2)

        step = "task"
        tables = await client.call(
            "list_tables", {"source": record.source, "catalog": record.catalog, "limit": 200}
        )
        names = [f"{t['catalog']}.{t['schema']}.{t['name']}" for t in tables.get("items") or []]
        bootstrap = await _prompt_text(
            client,
            "bootstrap_data_product",
            {"source": record.source, "model": record.model, "tables": ",".join(names)},
        )
        build = await _prompt_text(client, "build_ontology", {"model": record.model})
        prompt = (
            f"{bootstrap}\n\nWhen the model is bootstrapped and its proposal approved, "
            f"continue with this:\n\n{build}"
        )
        system = system_prompt(record.dataset)
        leaks = check_agent_prompts({"system prompt": system, "task prompt": prompt}, gold)
        if leaks:
            raise RuntimeError("leakage in the agent prompts: " + "; ".join(map(str, leaks)))

        step = "agent"
        t = time.monotonic()
        decided: set[str] = set()
        key = config.key() if config.is_openrouter else None
        usage_before = await openrouter_usage(key) if key else None
        stop_reason: str | None = None
        deadline = time.monotonic() + config.timeout_minutes * 60
        total: AgentOutcome | None = None
        round_prompt, resume = prompt, None
        async with token_proxy(client.url, client.tokens, "agent") as proxy:
            while True:
                round_started = time.monotonic()
                approved_before = len(decided)
                task = AgentTask(system, round_prompt, f"{proxy}/mcp", folder / "agent", resume)
                agent_task = asyncio.create_task(driver.run(task))
                while not agent_task.done():
                    await asyncio.wait({agent_task}, timeout=review_every)
                    try:
                        await _review_pending(client, record, decided, policy)
                    except ToolError as exc:
                        progress(f"{record.model}: review sweep failed: {exc}")
                    if agent_task.done():
                        break
                    if time.monotonic() > deadline:
                        stop_reason = "timeout"
                    elif key and usage_before is not None:
                        now = await openrouter_usage(key)
                        if now is not None and now - usage_before >= config.max_cost_usd:
                            stop_reason = "budget_exhausted"
                    if stop_reason:
                        progress(f"{record.model}: stopping the agent ({stop_reason})")
                        agent_task.cancel()
                        break
                try:
                    outcome: AgentOutcome = await agent_task
                except asyncio.CancelledError:
                    live = getattr(driver, "live", None)
                    outcome = (
                        live if isinstance(live, AgentOutcome) else AgentOutcome(status="error")
                    )
                    outcome.seconds = round(time.monotonic() - round_started, 1)
                if stop_reason:
                    outcome.status = "timeout" if stop_reason == "timeout" else "budget_exhausted"
                if total is None:
                    total = outcome
                else:
                    total.absorb(outcome)
                # The reviewer looks once more, as a person would before answering the agent.
                await _review_pending(client, record, decided, policy)
                approved_now = len(decided) - approved_before
                progress(
                    f"{record.model}: round {total.rounds} {outcome.status}, "
                    f"{approved_now} proposals reviewed"
                )
                if (
                    stop_reason
                    or outcome.status != "completed"
                    or total.rounds >= config.max_rounds
                    or approved_now == 0
                    or not outcome.session_id
                ):
                    break
                round_prompt, resume = continue_prompt(), outcome.session_id
        outcome = total or AgentOutcome(status="error")
        if key and usage_before is not None:
            after = await openrouter_usage(key)
            if after is not None:
                outcome.billed_cost_usd = round(after - usage_before, 6)
        record.stage_seconds[step] = round(time.monotonic() - t, 2)
        memory = container_memory_mib(repo)
        if memory is not None:
            record.memory_mib[step] = memory
        progress(
            f"{record.model}: agent {outcome.status} after {outcome.rounds} rounds, "
            f"{outcome.turns} turns, {outcome.seconds}s, "
            f"cost {outcome.billed_cost_usd or outcome.sdk_cost_usd}"
        )

        step = "final_review"
        t = time.monotonic()
        await _review_pending(client, record, decided, policy)
        record.stage_seconds[step] = round(time.monotonic() - t, 2)

        transcript_path = folder / "agent" / "transcript.jsonl"
        lines = [
            json.loads(line)
            for line in transcript_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        lake_texts = dataset.allowed().texts if Level(record.level).rank >= 2 else frozenset()
        leakage = check_transcript(lines, gold, lake_texts)
        record.agent.update(
            {
                "outcome": asdict(outcome),
                "transcript_leakage": leakage,
                "tool_calls": outcome.tool_calls,
            }
        )

        step = "scan"
        t = time.monotonic()
        scan = await client.call(
            "scan_lake_source",
            {"source": record.source, "catalogs": [record.catalog], "profile": True},
        )
        record.scan_id = str(scan["scan_id"])
        record.scan_tables = len((scan.get("record") or {}).get("tables") or [])
        record.stage_seconds[step] = round(time.monotonic() - t, 2)

        step = "release"
        t = time.monotonic()
        record.release = await release_model(client, record.model)
        record.stage_seconds[step] = round(time.monotonic() - t, 2)

        step = "exports"
        t = time.monotonic()
        await pull_exports(client, record.model, record.scan_id, folder / "exports")
        record.stage_seconds[step] = round(time.monotonic() - t, 2)

        if not leakage["ok"]:
            raise RuntimeError(f"gold content leaked into the agent transcript: {leakage['leaks']}")
        record.status = "completed"
    except Exception as exc:  # any failure ends the run; it is recorded, not raised
        record.status = "failed"
        record.stopped_at = step
        code = exc.code if isinstance(exc, ToolError) else type(exc).__name__
        record.error = {"code": code, "message": str(exc)[:2000]}
        progress(f"{record.model}: stopped at {step}: {exc}")
    finally:
        record.finished_at = time.time()
        record.calls = [asdict(c) for c in client.calls]
        record.save(folder)
    return record
