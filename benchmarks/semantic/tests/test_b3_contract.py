"""B3 acceptance on the live bench stack (spec §12): NPD is staged through the throwaway
database, loaded at every level with row counts that match the source, its gold lists
the unresolvable mappings, and an NPD report includes stage 5 and FR-BEN-21.

Marked ``contract``: skipped by default. Needs the stack with the bench overlay; uses the
real ``.bench-data`` folder. Takes about three minutes.
"""

import json
import shutil
from typing import Any

import httpx
import pytest
from typer.testing import CliRunner

from lakeloom_bench.cli import app
from lakeloom_bench.config import BenchSettings
from lakeloom_bench.datasets import staging_dir
from lakeloom_bench.runner.mcp_client import LakeloomClient, TokenSource

pytestmark = pytest.mark.contract

LEVELS = ("npd_l0", "npd_l1", "npd_l2", "npd_l3")


@pytest.fixture(scope="module")
def settings() -> BenchSettings:
    found = BenchSettings()
    try:
        httpx.get(f"{found.lakeloom_url}/healthz", timeout=5).raise_for_status()
    except httpx.HTTPError as exc:
        pytest.skip(f"bench stack not reachable: {exc!r}")
    return found


def _ok(args: list[str]) -> str:
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output[-3000:]
    return result.output


def test_b3_npd_staged_and_loaded_with_matching_row_counts(settings: BenchSettings) -> None:
    shutil.rmtree(staging_dir(settings.cache_dir, "npd"), ignore_errors=True)
    output = _ok(["load", "npd"])
    assert "staged 70 tables" in output
    report: dict[str, Any] = json.loads(
        (settings.lake_dir / "npd-load.json").read_text(encoding="utf-8")
    )
    assert [lv["catalog"] for lv in report["levels"]] == list(LEVELS)
    for level in report["levels"]:
        assert len(level["rows"]) == 70
        assert level["row_counts_match_source"] is True, level["row_count_mismatches"]
    assert report["levels"][1]["foreign_keys"] > 0  # keys from L1 on


async def test_b3_npd_tables_visible_through_lakeloom(settings: BenchSettings) -> None:
    client = LakeloomClient(settings.lakeloom_url, TokenSource(settings.token_url))
    for catalog in LEVELS:
        page = await client.call(
            "list_tables", {"source": "bench_npd_uc", "catalog": catalog, "limit": 200}
        )
        assert len(page["items"]) == 70, catalog


def test_b3_npd_gold_lists_unresolvable_mappings(settings: BenchSettings) -> None:
    _ok(["gold", "npd"])
    gold = json.loads((settings.resolved_data_dir() / "gold" / "npd.json").read_text("utf-8"))
    track = gold["tracks"]["schema"]
    assert "unresolved_mappings" in track
    assert all(u["mapping"] and u["item"] and u["reason"] for u in track["unresolved_mappings"])
    assert len(track["query_vocabulary"]) > 0


def test_b3_npd_report_has_stage_5_and_query_coverage(settings: BenchSettings) -> None:
    _ok(["run", "npd", "--levels", "L2"])
    _ok(["report", "latest"])
    session = sorted(p for p in settings.runs_dir.iterdir() if (p / "report.md").exists())[-1]
    report = (session / "report.md").read_text(encoding="utf-8")
    assert "| npd L2 deterministic #1 | completed |" in report
    assert "5 ontology" in report
    assert "query_vocabulary_coverage_strict" in report
