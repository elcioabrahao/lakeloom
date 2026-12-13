"""Run profiles (``benchmarks/semantic/profiles/*.yaml``): what ``all`` runs."""

from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from lakeloom_bench.load.levels import Level

__all__ = ["PROFILES_DIR", "DatasetPlan", "Mode", "Profile", "load_profile"]

PROFILES_DIR = Path(__file__).resolve().parents[1] / "profiles"
Mode = Literal["deterministic", "agent"]


class DatasetPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    levels: list[Level]


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str
    datasets: dict[str, DatasetPlan]
    modes: list[Mode]
    repetitions: dict[Mode, int]


def load_profile(name: str) -> Profile:
    path = PROFILES_DIR / f"{name}.yaml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in PROFILES_DIR.glob("*.yaml")))
        raise ValueError(f"unknown profile {name!r}; available: {known}")
    return Profile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
