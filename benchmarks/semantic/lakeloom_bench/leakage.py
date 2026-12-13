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

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from lakeloom_bench.gold.model import GoldFile
from lakeloom_bench.load.levels import LakeTable, Level

__all__ = [
    "Allowed",
    "Violation",
    "check_agent_prompts",
    "check_leakage",
    "check_transcript",
    "free_text",
    "gold_fingerprints",
    "gold_labels",
]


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


# --- Agent prompts and transcripts (FR-BEN-07, B4) -----------------------------------------

_SPACE = re.compile(r"\s+")


def _norm(text: str) -> str:
    return _SPACE.sub(" ", text).strip().casefold()


def gold_fingerprints(gold: GoldFile, *, min_definition: int = 40) -> dict[str, set[str]]:
    """What counts as gold content in free text.

    - ``definitions``: the first 80 characters of every gold definition of at least
      ``min_definition`` characters (normalised);
    - ``labels``: every gold label of two or more words (normalised).

    Single-word labels ("person", "concept", "domain") are ordinary words that any task
    text may use, so they are not fingerprints.
    """
    definitions: set[str] = set()
    labels: set[str] = set()
    for track in gold.tracks.values():
        for term in track.terms:
            if term.definition and len(term.definition) >= min_definition:
                definitions.add(_norm(term.definition)[:80])
            for label in (term.pref_label, *term.alt_labels):
                if len(label.split()) >= 2:
                    labels.add(_norm(label))
    return {"definitions": definitions, "labels": labels}


def check_agent_prompts(texts: dict[str, str], gold: GoldFile) -> list[Violation]:
    """The runner-authored texts (system and task prompts) must hold no gold content."""
    marks = gold_fingerprints(gold)
    violations: list[Violation] = []
    for where, text in texts.items():
        body = _norm(text)
        for kind, items in marks.items():
            for item in sorted(items):
                if (kind == "labels" and re.search(rf"\b{re.escape(item)}\b", body)) or (
                    kind == "definitions" and item in body
                ):
                    violations.append(
                        Violation("agent", where, f"contains gold {kind[:-1]} {item[:60]!r}")
                    )
    return violations


def check_transcript(
    lines: list[dict[str, Any]], gold: GoldFile, lake_texts: frozenset[str]
) -> dict[str, Any]:
    """Gold definitions in an agent transcript, by origin.

    - ``prompt``: in a runner-authored line (system or task prompt): leakage.
    - ``tool_result``: in what Lakeloom returned. It is allowed only when the same text is
      documented lake metadata of the level (``lake_texts``, empty at L0-L1); otherwise
      it is leakage through the stack.
    - ``model``: in the model's own words, without having come from a tool. That is the
      model's prior knowledge (OMOP is public), not leakage; it is counted for the report.
    """
    marks = gold_fingerprints(gold)["definitions"]
    lake = {_norm(t)[:80] for t in lake_texts}
    found: dict[str, set[str]] = {"prompt": set(), "tool_result": set(), "model": set()}
    seen_in_tools: set[str] = set()
    for line in lines:
        kind = str(line.get("_type", ""))
        body = _norm(json.dumps(line, ensure_ascii=False))
        hits = {m for m in marks if m in body}
        if not hits:
            continue
        if kind in ("SystemPrompt", "TaskPrompt"):
            found["prompt"] |= hits
        elif kind == "UserMessage":  # tool results come back as user messages
            found["tool_result"] |= hits
            seen_in_tools |= hits
        elif kind == "AssistantMessage":
            found["model"] |= hits - seen_in_tools
    leaked = found["prompt"] | (found["tool_result"] - lake)
    return {
        "leaks": sorted(leaked),
        "definitions_from_lake": len(found["tool_result"] & lake),
        "definitions_from_model_knowledge": len(found["model"]),
        "ok": not leaked,
    }
