"""Benchmark settings (environment prefix ``LAKELOOM_BENCH_``)."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

__all__ = ["BenchSettings", "find_repo_root"]


def find_repo_root(start: Path | None = None) -> Path:
    """The nearest directory at or above ``start`` that holds ``benchmarks/semantic``.

    Falls back to ``start`` (default: the working directory) outside a checkout.
    """
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / "benchmarks" / "semantic").is_dir():
            return candidate
    return here


class BenchSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LAKELOOM_BENCH_", extra="ignore")

    # Downloads, Delta lake and run outputs; git-ignored (NFR-BEN-05).
    data_dir: Path | None = None
    # Dev stack endpoints as published on the host (deploy/compose).
    uc_url: str = "http://localhost:8081"
    om_url: str = "http://localhost:8585"
    lakeloom_url: str = "http://localhost:8000"
    token_url: str = "http://localhost:8180/realms/lakeloom/protocol/openid-connect/token"  # noqa: S105 - a URL

    def resolved_data_dir(self) -> Path:
        return self.data_dir if self.data_dir is not None else find_repo_root() / ".bench-data"

    @property
    def cache_dir(self) -> Path:
        return self.resolved_data_dir() / "cache"

    @property
    def lake_dir(self) -> Path:
        return self.resolved_data_dir() / "lake"

    @property
    def runs_dir(self) -> Path:
        return self.resolved_data_dir() / "runs"
