"""Term normalisation for matching (FR-BEN-17).

``normalise("VisitOccurrence")`` and ``normalise("visit_occurrences")`` both give
``("visit", "occurrence")``. Steps, in order:

1. Unicode NFKC and case folding;
2. split camelCase, snake_case, kebab-case, digits and punctuation into tokens;
3. expand abbreviations (scorer-only lists in ``benchmarks/semantic/abbreviations/``, e.g. NPD
   ``wlb`` → ``wellbore``; never fed to Lakeloom);
4. drop configured table prefixes (whole leading tokens) when something remains;
5. singularise each token (simple English rules);
6. drop stop words when something remains.

Abbreviation lists are CSV files ``abbreviation,expansion`` (a header row and ``#`` comment
lines are allowed); an expansion may have several words.
"""

import csv
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["ABBREVIATIONS_DIR", "Normaliser", "jaccard", "load_abbreviations", "singular"]

ABBREVIATIONS_DIR = Path(__file__).resolve().parents[2] / "abbreviations"

STOP_WORDS = frozenset(
    {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_KEEP = frozenset(
    {
        "is",
        "has",
        "was",
        "this",
        "status",
        "gas",
        "bus",
        "analysis",
        "basis",
        "series",
        "species",
        "news",
    }
)


def singular(token: str) -> str:
    if len(token) <= 3 or token in _KEEP or not token.isalpha():
        return token
    if token.endswith("ies") and len(token) > 4:
        return token[:-3] + "y"
    if token.endswith(("sses", "shes", "ches", "xes", "zes")):
        return token[:-2]
    if token.endswith("s") and not token.endswith(("ss", "us", "is")):
        return token[:-1]
    return token


def load_abbreviations(path: Path) -> dict[str, tuple[str, ...]]:
    table: dict[str, tuple[str, ...]] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            first = row[0].strip() if row else ""
            if (
                len(row) < 2
                or not first
                or first.startswith("#")
                or first.lower() == "abbreviation"
            ):
                continue
            table[row[0].strip().casefold()] = tuple(row[1].strip().casefold().split())
    return table


def jaccard(a: Iterable[str], b: Iterable[str]) -> float:
    left, right = set(a), set(b)
    if not left and not right:
        return 0.0
    return len(left & right) / len(left | right)


@dataclass(frozen=True)
class Normaliser:
    abbreviations: Mapping[str, tuple[str, ...]] = field(default_factory=dict[str, tuple[str, ...]])
    prefixes: tuple[str, ...] = ()

    def tokens(self, label: str) -> tuple[str, ...]:
        text = unicodedata.normalize("NFKC", label)
        text = _CAMEL.sub(" ", text)
        raw = [t.casefold() for t in _TOKEN.findall(text)]
        expanded: list[str] = []
        for token in raw:
            expanded.extend(self.abbreviations.get(token, (token,)))
        while expanded and expanded[0] in self.prefixes and len(expanded) > 1:
            expanded = expanded[1:]
        words = [singular(t) for t in expanded]
        kept = [w for w in words if w not in STOP_WORDS]
        return tuple(kept or words)

    def key(self, label: str) -> str:
        return " ".join(self.tokens(label))
