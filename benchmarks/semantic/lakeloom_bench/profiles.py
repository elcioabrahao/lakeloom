"""Run profiles (``benchmarks/semantic/profiles/*.yaml``): what ``all`` runs."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from lakeloom_bench.load.levels import Level
from lakeloom_bench.runner.agent import AgentConfig

__all__ = ["PROFILES_DIR", "AgentSettings", "DatasetPlan", "Mode", "Profile", "load_profile"]

PROFILES_DIR = Path(__file__).resolve().parents[1] / "profiles"
Mode = Literal["deterministic", "agent"]


class DatasetPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    levels: list[Level]


class AgentSettings(BaseModel):
    """Agent model and budgets (FR-BEN-14). The key comes from ``key_env`` or ``key_file``."""

    model_config = ConfigDict(extra="forbid")
    model: str = "anthropic/claude-haiku-5.5"
    base_url: str | None = "https://openrouter.ai/api"
    key_env: str = "OPENROUTER_API_KEY"
    key_file: str | None = "~/.config/lakeloom-bench/openrouter.key"
    max_turns: int = 80
    timeout_minutes: float = 30
    max_cost_usd: float = 0.75
    max_rounds: int = 3

    def config(self) -> AgentConfig:
        return AgentConfig(
            model=self.model,
            base_url=self.base_url,
            key_env=self.key_env,
            key_file=Path(self.key_file).expanduser() if self.key_file else None,
            max_turns=self.max_turns,
            timeout_minutes=self.timeout_minutes,
            max_cost_usd=self.max_cost_usd,
            max_rounds=self.max_rounds,
        )


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str
    datasets: dict[str, DatasetPlan]
    modes: list[Mode]
    repetitions: dict[Mode, int]
    agent: AgentSettings = AgentSettings()


def load_profile(name: str) -> Profile:
    path = PROFILES_DIR / f"{name}.yaml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in PROFILES_DIR.glob("*.yaml")))
        raise ValueError(f"unknown profile {name!r}; available: {known}")
    return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
