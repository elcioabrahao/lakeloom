"""``lakeloom-bench load``: write a dataset's levels as Delta tables and register them."""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from deltalake import DeltaTable

from lakeloom_bench.datasets.base import Dataset, catalog_name
from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.leakage import Violation, check_leakage
from lakeloom_bench.load.delta_writer import write_table
from lakeloom_bench.load.levels import LakeTable, Level, apply_level

__all__ = ["LeakageError", "LevelReport", "load_level"]


class LeakageError(Exception):
    def __init__(self, level: Level, violations: list[Violation]) -> None:
        self.violations = violations
        shown = "\n".join(f"  {v}" for v in violations[:20])
        more = f"\n  … and {len(violations) - 20} more" if len(violations) > 20 else ""
        super().__init__(f"leakage guard failed at {level} (FR-BEN-07):\n{shown}{more}")


@dataclass
class LevelReport:
    level: str
    catalog: str
    rows: dict[str, int] = field(default_factory=dict[str, int])
    foreign_keys: int = 0
    described_tables: int = 0
    commented_columns: int = 0
    tagged_columns: int = 0


def load_level(
    dataset: Dataset,
    level: Level,
    lake: Path,
    gold: GoldFile,
    *,
    on_table: Callable[[str, int], None] | None = None,
) -> LevelReport:
    """Check the level's metadata for leakage, then write every table. Raises on leakage."""
    docs = dataset.table_docs()
    tables: list[LakeTable] = [apply_level(doc, level) for doc in docs]
    violations = check_leakage(level, tables, gold, dataset.allowed())
    if violations:
        raise LeakageError(level, violations)
    catalog = catalog_name(dataset.name, level.value)
    report = LevelReport(level=level.value, catalog=catalog)
    for table in tables:
        data = dataset.read(table.name)
        written = write_table(lake, catalog, dataset.schema, table, data)
        # Count what was written, not what was read: the check is on the lake (B3).
        report.rows[table.name] = DeltaTable(str(written)).to_pyarrow_dataset().count_rows()
        report.foreign_keys += sum(
            k.startswith("lakeloom.foreignKey.") for k in table.configuration
        )
        report.described_tables += table.description is not None
        for f in table.schema:
            keys = set((f.metadata or {}).keys())
            report.commented_columns += b"comment" in keys
            report.tagged_columns += b"lakeloom.tags" in keys
        if on_table is not None:
            on_table(table.name, report.rows[table.name])
    return report
