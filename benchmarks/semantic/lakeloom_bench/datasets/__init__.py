"""Benchmark datasets: the pinned manifest, and one loader + gold builder per dataset."""

from pathlib import Path

from lakeloom_bench.datasets.base import Dataset

__all__ = ["DATASETS", "get_dataset", "get_dataset_schema"]

DATASETS = ("omop",)  # NPD joins in B3


def get_dataset(name: str, cache: Path) -> Dataset:
    if name == "omop":
        from lakeloom_bench.datasets.omop import OmopDataset

        return OmopDataset(cache)
    known = ", ".join(DATASETS)
    raise KeyError(f"dataset {name!r} has no loader yet; available: {known}")


def get_dataset_schema(name: str) -> str:
    """The single schema inside each catalog of ``name`` (OMOP: ``cdm``)."""
    return {"omop": "cdm", "npd": "factpages"}[name]
