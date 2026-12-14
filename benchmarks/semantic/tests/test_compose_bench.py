"""Bench compose overlay and sources file (FR-BEN-30, FR-BEN-31, NFR-BEN-04)."""

from pathlib import Path
from typing import Any

import yaml

from lakeloom.sources.config import UnityCatalogSourceConfig, load_sources_config

COMPOSE = Path(__file__).resolve().parents[3] / "deploy" / "compose"


def _yaml(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((COMPOSE / name).read_text(encoding="utf-8"))
    return data


def test_fr_ben_31_bench_sources_keep_every_fixture_source_unchanged() -> None:
    fixture = _yaml("lakeloom-sources.yaml")
    bench = _yaml("lakeloom-sources.bench.yaml")
    n = len(fixture["sources"])
    assert bench["sources"][:n] == fixture["sources"]
    assert bench["models"] == fixture["models"]


def test_fr_ben_31_bench_sources_validate_and_restrict_catalogs() -> None:
    config = load_sources_config(COMPOSE / "lakeloom-sources.bench.yaml")
    bench = {s.name: s for s in config.sources if s.name.startswith("bench_")}
    assert set(bench) == {"bench_omop_uc", "bench_npd_uc"}
    for dataset in ("omop", "npd"):
        source = bench[f"bench_{dataset}_uc"]
        assert isinstance(source, UnityCatalogSourceConfig)
        assert source.catalogs == [f"{dataset}_l{i}" for i in range(4)]
        assert source.read_storage
        assert source.om_service == "lakeloom_bench"


def test_fr_ben_30_overlay_mounts_lake_read_only_and_swaps_sources() -> None:
    services = _yaml("docker-compose.bench.yml")["services"]
    lake = "../../.bench-data/lake:/bench-lake:ro"
    assert lake in services["unitycatalog"]["volumes"]
    assert lake in services["lakeloom"]["volumes"]
    assert (
        "./lakeloom-sources.bench.yaml:/etc/lakeloom/sources.yaml:ro"
        in services["lakeloom"]["volumes"]
    )
    # The base file mounts its sources at the same target, so the overlay replaces it.
    base = _yaml("docker-compose.yml")["services"]["lakeloom"]["volumes"]
    assert "./lakeloom-sources.yaml:/etc/lakeloom/sources.yaml:ro" in base
    env = services["lakeloom"]["environment"]
    assert env["LAKELOOM_PROFILE_SAMPLES"] == "true"
    # One proposal part per catalog: relations across parts cannot be approved (ADR 0019 B2).
    assert int(env["LAKELOOM_MAX_PROPOSAL_OPS"]) >= 2000


def test_fr_ben_30_npd_db_is_throwaway_and_never_started_by_up() -> None:
    npd = _yaml("docker-compose.bench.yml")["services"]["npd-db"]
    assert npd["profiles"] == ["bench-npd"]
    assert npd["tmpfs"] == ["/var/lib/postgresql/data"]
    assert all(str(p).startswith("127.0.0.1:") for p in npd["ports"])
