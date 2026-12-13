"""Leakage guard (FR-BEN-07): no gold content may reach the lake metadata.

Two rules, checked on the tables exactly as written for a level:

1. **Traceability (every level).** Every free-text item must come from the dataset's
   documented sources: each table description, column comment and tag must be in that
   dataset's allow-lists (built from the source documentation, never from the gold).
2. **No gold labels at L0-L1.** No gold label longer than three characters may appear
   verbatim in the free text of L0 or L1 tables. Those levels should carry no free text
   at all, so any hit is a leak.

"Free text" means descriptions, comments and tags. Table, column and key names are
structure: they are the data's own identifiers, and the gold is partly named after them,
so they are not checked. Data values are allowed (spec FR-BEN-07: OMOP vocabulary tables
are data).
"""

from collections.abc import Iterable
from dataclasses import dataclass

from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.load.levels import LakeTable, Level

__all__ = ["Allowed", "Violation", "check_leakage", "free_text", "gold_labels"]


@dataclass(frozen=True)
class Allowed:
    """Texts and tags the source documentation can produce."""

    texts: frozenset[str]
    tags: frozenset[str]


@dataclass(frozen=True)
class Violation:
    table: str
    where: str  # "description", "column <name> comment", "tag <tag>", …
    reason: str

    def __str__(self) -> str:
        return f"{self.table}: {self.where}: {self.reason}"


def free_text(table: LakeTable) -> list[tuple[str, str, str]]:
    """``(where, kind, text)`` for every free-text item; kind is ``text`` or ``tag``."""
    items: list[tuple[str, str, str]] = []
    if table.description:
        items.append(("description", "text", table.description))
    for tag in filter(None, table.configuration.get("lakeloom.tags", "").split(",")):
        items.append(("table tag", "tag", tag))
    for field in table.schema:
        meta = {k.decode(): v.decode() for k, v in (field.metadata or {}).items()}
        if meta.get("comment"):
            items.append((f"column {field.name} comment", "text", meta["comment"]))
        for tag in filter(None, meta.get("lakeloom.tags", "").split(",")):
            items.append((f"column {field.name} tag", "tag", tag))
    return items


def gold_labels(gold: GoldFile, min_length: int = 4) -> set[str]:
    labels: set[str] = set()
    for track in gold.tracks.values():
        for term in track.terms:
            labels.update(x for x in (term.pref_label, *term.alt_labels) if len(x) >= min_length)
        labels.update(c.label for c in track.classes if len(c.label) >= min_length)
    return labels


def check_leakage(
    level: Level, tables: Iterable[LakeTable], gold: GoldFile, allowed: Allowed
) -> list[Violation]:
    labels = sorted(gold_labels(gold)) if level.rank <= 1 else []
    violations: list[Violation] = []
    for table in tables:
        for where, kind, text in free_text(table):
            pool = allowed.tags if kind == "tag" else allowed.texts
            if text not in pool:
                violations.append(
                    Violation(table.name, where, "not traceable to the documented sources")
                )
            for label in labels:
                if label in text:
                    violations.append(
                        Violation(table.name, where, f"contains gold label {label!r} at {level}")
                    )
    return violations
