"""What the loader and gold builder need from a dataset (spec §4.2)."""

from typing import Protocol

import pyarrow as pa

from lakeloom_bench.datasets.manifest import DatasetEntry
from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.leakage import Allowed
from lakeloom_bench.load.levels import TableDoc

__all__ = ["Dataset", "catalog_name"]


class Dataset(Protocol):
    name: str  # manifest key, catalog prefix: <name>_l0 … <name>_l3
    schema: str  # the one schema inside each catalog

    def tables(self) -> list[str]:
        """Tables to load, in a stable order."""
        ...

    def read(self, table: str) -> pa.Table: ...

    def table_docs(self) -> list[TableDoc]:
        """Full documentation of every table; levels filter it (FR-BEN-04)."""
        ...

    def allowed(self) -> Allowed:
        """Texts and tags the documented sources can produce (FR-BEN-07)."""
        ...

    def build_gold(self, entry: DatasetEntry) -> GoldFile: ...

    def notes(self) -> list[str]:
        """Facts for the load report: exclusions, gaps, quirks."""
        ...


def catalog_name(dataset: str, level: str) -> str:
    return f"{dataset}_{level.lower()}"
