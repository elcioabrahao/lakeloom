"""A benchmark session: one or more runs, stored under ``.bench-data/runs/<session>/``.

``session.json`` lists the runs and holds the metadata (FR-BEN-25) and the notes every
report repeats (automatic approvals, sample policy, workarounds). Before any run, the
session checks Lakeloom's MCP surface (FR-BEN-12) and stores ``surface.json``.
"""

import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from lakeloom_bench.datasets import get_dataset, get_dataset_schema
from lakeloom_bench.datasets.base import catalog_name
from lakeloom_bench.load.levels import Level
from lakeloom_bench.profiles import Mode
from lakeloom_bench.runner.agent import AgentConfig, ClaudeAgentDriver
from lakeloom_bench.runner.agent_run import REQUIRED_PROMPTS, run_agent
from lakeloom_bench.runner.deterministic import (
    REQUIRED_TOOLS,
    RunRecord,
    model_slug,
    run_deterministic,
)
from lakeloom_bench.runner.mcp_client import LakeloomClient, TokenSource
from lakeloom_bench.runner.metadata import compose_argv, run_metadata
from lakeloom_bench.score.scorer import load_gold

__all__ = ["NOTES", "PlannedRun", "SurfaceError", "new_session_id", "run_session"]

NOTES: tuple[str, ...] = (
    "Approvals were automatic: the runner approved every proposal as the dev stack's human "
    "reviewer `alice` (FR-BEN-13); the agent never reviews.",
    "Profile samples were on for the bench stack (NFR-BEN-04): Lakeloom has no per-source "
    "switch, so LAKELOOM_PROFILE_SAMPLES is set stack-wide; PII.* columns stay withheld.",
    "The bench stack sets LAKELOOM_MAX_PROPOSAL_OPS=5000 so a catalog is one proposal part: "
    "with the default, parts whose relations point at a later part cannot be approved "
    "(finding, ADR 0019 B2).",
    "Deterministic mode uses only Lakeloom's rules: `propose_from_scan` creates no "
    "realizations, so the MAP (stage 2) and the SHACL data check stay empty in that mode.",
    "Agent mode: an LLM agent (model and budgets in the run metadata) drives Lakeloom over "
    "MCP from Lakeloom's own bootstrap_data_product and build_ontology prompts; the dev "
    "reviewer approves what it submits while it works. Agent scores never gate.",
    "Strict F1 counts alignment tiers 1-2 (equal or synonym labels), relaxed tiers 1-4 "
    "(adds token overlap and shared columns). `—` means not measurable.",
)


class SurfaceError(RuntimeError):
    pass


@dataclass(frozen=True)
class PlannedRun:
    dataset: str
    level: Level
    mode: Mode
    repetition: int

    @property
    def folder(self) -> str:
        return f"{self.dataset}_{self.level.value.lower()}_{self.mode}_r{self.repetition}"


def new_session_id(profile: str | None) -> str:
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{profile or 'adhoc'}"


def _samples_enabled(repo: Path) -> bool:
    try:
        proc = subprocess.run(  # noqa: S603 - fixed argv
            [*compose_argv(repo), "exec", "-T", "lakeloom", "printenv", "LAKELOOM_PROFILE_SAMPLES"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.stdout.strip().lower() in ("1", "true", "yes")


def _write(path: Path, body: dict[str, Any]) -> None:
    path.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8")


async def run_session(
    planned: list[PlannedRun],
    *,
    runs_dir: Path,
    repo: Path,
    lakeloom_url: str,
    token_url: str,
    om_url: str,
    profile: str | None,
    data_dir: Path,
    agent: AgentConfig | None = None,
    progress: Callable[[str], None] = lambda _m: None,
) -> Path:
    session_id = new_session_id(profile)
    folder = runs_dir / session_id
    folder.mkdir(parents=True, exist_ok=True)
    client = LakeloomClient(lakeloom_url, TokenSource(token_url))
    surface = await client.surface()
    _write(folder / "surface.json", surface)
    if any(p.mode == "agent" for p in planned):
        if agent is None:
            raise SurfaceError("agent mode needs an agent configuration (model, endpoint, key)")
        agent.key()  # fail before any run when the key is missing
        absent = sorted(set(REQUIRED_PROMPTS) - set(surface["prompts"]))
        if absent:
            raise SurfaceError(
                f"Lakeloom at {lakeloom_url} lacks prompts the agent needs: {absent}"
            )
    missing = sorted(set(REQUIRED_TOOLS) - set(surface["tools"]))
    if missing:
        raise SurfaceError(
            f"Lakeloom at {lakeloom_url} lacks tools the deterministic runner needs: {missing}"
        )
    samples = _samples_enabled(repo)
    session: dict[str, Any] = {
        "session": session_id,
        "profile": profile,
        "runs": [p.folder for p in planned],
        "notes": list(NOTES),
        "metadata": run_metadata(
            repo,
            {
                "planned": [
                    {
                        "dataset": p.dataset,
                        "level": p.level.value,
                        "mode": p.mode,
                        "repetition": p.repetition,
                    }
                    for p in planned
                ],
                "profile_samples": samples,
                "profiling": {"profile": True, "samples": samples},
                "agent": agent.public() if agent is not None else None,
                "lakeloom_server": surface["server_info"],
                "started_at": datetime.now(UTC).isoformat(),
            },
        ),
    }
    _write(folder / "session.json", session)
    started = time.monotonic()
    for plan in planned:
        record = RunRecord(
            dataset=plan.dataset,
            level=plan.level.value,
            mode=plan.mode,
            repetition=plan.repetition,
            source=f"bench_{plan.dataset}_uc",
            catalog=catalog_name(plan.dataset, plan.level.value),
            model=model_slug(plan.dataset, plan.level.value),
        )
        progress(
            f"run {plan.folder}: {record.model} on "
            f"{record.catalog}.{get_dataset_schema(plan.dataset)}"
        )
        client.calls.clear()
        if plan.mode == "agent" and agent is not None:
            dataset = get_dataset(plan.dataset, data_dir / "cache")
            await run_agent(
                client,
                ClaudeAgentDriver(agent),
                agent,
                record,
                folder / plan.folder,
                dataset=dataset,
                gold=load_gold(data_dir, plan.dataset),
                om_url=om_url,
                repo=repo,
                progress=progress,
            )
        else:
            await run_deterministic(
                client, record, folder / plan.folder, om_url=om_url, repo=repo, progress=progress
            )
    session["metadata"]["finished_at"] = datetime.now(UTC).isoformat()
    session["metadata"]["wall_seconds"] = round(time.monotonic() - started, 1)
    _write(folder / "session.json", session)
    return folder
