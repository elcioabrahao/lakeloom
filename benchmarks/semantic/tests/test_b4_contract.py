"""B4 acceptance on the live stack with a real model (spec §12).

It costs money, so besides the ``contract`` marker it runs only with
``BENCH_AGENT_CONTRACT=1`` and an agent key (``$OPENROUTER_API_KEY`` or the default key
file). It checks one cheap repetition end to end: the run completes or stops cleanly on its
budget, is scored, and its transcript passes the leakage check. The three-repetition
acceptance run is ``lakeloom-bench all --profile agent``.
"""

import json
import os

import httpx
import pytest
from typer.testing import CliRunner

from lakeloom_bench.cli import app
from lakeloom_bench.config import BenchSettings
from lakeloom_bench.profiles import AgentSettings

pytestmark = [
    pytest.mark.contract,
    pytest.mark.skipif(
        os.environ.get("BENCH_AGENT_CONTRACT") != "1",
        reason="spends API credit: set BENCH_AGENT_CONTRACT=1 to run",
    ),
]


def test_b4_one_agent_repetition_end_to_end() -> None:
    settings = BenchSettings()
    try:
        httpx.get(f"{settings.lakeloom_url}/healthz", timeout=5).raise_for_status()
        AgentSettings().config().key()
    except (httpx.HTTPError, RuntimeError) as exc:
        pytest.skip(str(exc))
    runner = CliRunner()
    ran = runner.invoke(
        app,
        [
            "run",
            "omop",
            "--levels",
            "L2",
            "--mode",
            "agent",
            "--max-cost",
            "0.30",
            "--timeout-minutes",
            "15",
        ],
    )
    assert ran.exit_code == 0, ran.output[-3000:]
    assert runner.invoke(app, ["report", "latest"]).exit_code == 0
    session = sorted(p for p in settings.runs_dir.iterdir() if (p / "report.md").exists())[-1]
    results = json.loads((session / "results.json").read_text(encoding="utf-8"))
    run = results["runs"][0]
    assert run["mode"] == "agent" and run["status"] == "completed", run.get("error")
    agent = run["operational"]["agent"]
    assert agent["status"] in ("completed", "budget_exhausted", "timeout", "max_turns")
    assert agent["transcript_leakage_ok"] is True
    assert "agent `" in (session / "report.md").read_text(encoding="utf-8")
