"""B2 acceptance on the live bench stack (spec §12, NFR-BEN-03, NFR-BEN-07): the quick profile
runs end to end within the laptop budget, the report shows every stage for OMOP L0 and
L2, and scoring the same session twice gives identical JSON.

Marked ``contract``: skipped by default. Needs the stack with the bench overlay; uses the
real ``.bench-data`` folder (downloads, lake, runs) like a user would.
"""

import time

import httpx
import pytest
from typer.testing import CliRunner

from lakeloom_bench.cli import app
from lakeloom_bench.config import BenchSettings

pytestmark = pytest.mark.contract

QUICK_BUDGET_SECONDS = 20 * 60  # NFR-BEN-03


def test_b2_quick_profile_end_to_end() -> None:
    settings = BenchSettings()
    try:
        httpx.get(f"{settings.lakeloom_url}/healthz", timeout=5).raise_for_status()
    except httpx.HTTPError as exc:
        pytest.skip(f"bench stack not reachable: {exc!r}")
    runner = CliRunner()
    started = time.monotonic()
    result = runner.invoke(app, ["all", "--profile", "quick"])
    elapsed = time.monotonic() - started
    assert result.exit_code == 0, result.output[-3000:]
    assert elapsed < QUICK_BUDGET_SECONDS

    session = sorted(p for p in settings.runs_dir.iterdir() if p.name.endswith("-quick"))[-1]
    report = (session / "report.md").read_text(encoding="utf-8")
    for row in (
        "| omop L0 deterministic #1 | completed |",
        "| omop L2 deterministic #1 | completed |",
    ):
        assert row in report
    for stage in ("1 vocabulary", "2 map", "3 taxonomy", "5 ontology", "Stage 6: release"):
        assert stage in report

    first = (session / "results.json").read_bytes()
    rescored = runner.invoke(app, ["score", session.name])
    assert rescored.exit_code == 0, rescored.output
    assert (session / "results.json").read_bytes() == first  # FR-BEN-20
