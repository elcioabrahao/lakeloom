"""Metadata levels L0-L3 (FR-BEN-04), independent of any dataset.

A dataset describes each table *fully* as a :class:`TableDoc`: the Arrow schema (names and
types) plus everything its source documentation says (keys, descriptions, comments, tags),
each piece with the source it came from. :func:`apply_level` keeps only what a level may
expose. Each level adds to the previous one:

====  ================================================================================
L0    names and types only
L1    + primary key (``lakeloom.primaryKey``) and foreign keys (``lakeloom.foreignKey.<c>``)
L2    + table description and column comments from the source documentation
L3    + tags from the source documentation (table ``lakeloom.tags``, column ``lakeloom.tags``)
====  ================================================================================

The names follow ADR 0008. Every column is written nullable at every level: "required" is
documentation, not structure, and enforcing it would reject source rows that break it.
"""

from dataclasses import dataclass, field
from enum import StrEnum

import pyarrow as pa

__all__ = ["ColumnDoc", "LakeTable", "Level", "TableDoc", "apply_level", "parse_levels"]


class Level(StrEnum):
    L0 = "L0"
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"

    @property
    def rank(self) -> int:
        return int(self.value[1])


def parse_levels(text: str) -> list[Level]:
    """``"L0,L2"`` -> ``[Level.L0, Level.L2]`` (sorted, de-duplicated)."""
    try:
        levels = {Level(part.strip().upper()) for part in text.split(",") if part.strip()}
    except ValueError:
        raise ValueError(f"levels must be a comma list of L0, L1, L2, L3; got {text!r}") from None
    if not levels:
        raise ValueError("no level given")
    return sorted(levels, key=lambda lv: lv.rank)


@dataclass(frozen=True)
class ColumnDoc:
    comment: str | None = None
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class TableDoc:
    """Everything a dataset's documentation says about one table."""

    name: str
    schema: pa.Schema  # names and types; field metadata is ignored
    description: str | None = None
    primary_key: tuple[str, ...] = ()
    # column -> "schema.table.column" (ADR 0008)
    foreign_keys: dict[str, str] = field(default_factory=dict[str, str])
    tags: tuple[str, ...] = ()
    columns: dict[str, ColumnDoc] = field(default_factory=dict[str, ColumnDoc])


@dataclass(frozen=True)
class LakeTable:
    """What gets written for one table at one level."""

    name: str
    schema: pa.Schema  # with field metadata ``comment`` / ``lakeloom.tags``
    description: str | None
    configuration: dict[str, str]


def apply_level(doc: TableDoc, level: Level) -> LakeTable:
    configuration: dict[str, str] = {}
    if level.rank >= 1:
        if doc.primary_key:
            configuration["lakeloom.primaryKey"] = ",".join(doc.primary_key)
        for column, target in sorted(doc.foreign_keys.items()):
            configuration[f"lakeloom.foreignKey.{column}"] = target
    if level.rank >= 3 and doc.tags:
        configuration["lakeloom.tags"] = ",".join(doc.tags)
    fields: list[pa.Field] = []
    for f in doc.schema:
        meta: dict[str, str] = {}
        col = doc.columns.get(f.name, ColumnDoc())
        if level.rank >= 2 and col.comment:
            meta["comment"] = col.comment
        if level.rank >= 3 and col.tags:
            meta["lakeloom.tags"] = ",".join(col.tags)
        fields.append(pa.field(f.name, f.type, nullable=True, metadata=meta or None))
    return LakeTable(
        name=doc.name,
        schema=pa.schema(fields),
        description=doc.description if level.rank >= 2 else None,
        configuration=configuration,
    )
