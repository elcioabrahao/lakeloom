"""Gold standards (FR-BEN-08 … 10)."""

from pathlib import Path

__all__ = ["gold_path"]


def gold_path(data_dir: Path, dataset: str) -> Path:
    return data_dir / "gold" / f"{dataset}.json"
