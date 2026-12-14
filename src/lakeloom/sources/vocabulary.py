# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false
"""Read an operator-declared vocabulary table in place (ADR 0008, mapper R-VOCAB).

Synchronous helpers over pyarrow datasets (wrap them in ``to_thread``). Only the declared
columns are read; a column tagged sensitive is refused before any data is touched.
"""

from typing import Any

from lakeloom.errors import LakeloomError
from lakeloom.sources.base import ProfilePolicy
from lakeloom.sources.config import VocabularyHierarchy, VocabularySpec
from lakeloom.sources.models import TableDescription, VocabularyValues
from lakeloom.sources.privacy import is_sensitive

__all__ = ["check_columns", "read_edges", "read_rows", "values_of"]

_MAX_LABEL = 256


def check_columns(description: TableDescription, columns: list[str], policy: ProfilePolicy) -> None:
    """Every column exists and none is sensitive, else ``validation_error``."""
    by_name = {c.name: c for c in description.columns}
    for name in columns:
        column = by_name.get(name)
        if column is None:
            raise LakeloomError(
                "validation_error",
                f"vocabulary column {name!r} is not in table {description.ref.full_name!r}",
                "fix the vocabularies entry in LAKELOOM_CONFIG_FILE; "
                f"columns are {sorted(by_name)}",
            )
        if is_sensitive(column.tags, policy.sensitive_tags):
            raise LakeloomError(
                "validation_error",
                f"vocabulary column {description.ref.full_name}.{name} is tagged sensitive; "
                "its values are never read",
                "declare another column, or remove the vocabulary entry",
            )


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def read_rows(dataset: Any, spec: VocabularySpec) -> tuple[list[tuple[str, str]], bool, int]:
    """``(code, label)`` rows in table order, whether ``max_rows`` cut them, rows skipped."""
    table = dataset.head(spec.max_rows + 1, columns=[spec.code, spec.label])
    codes = table.column(spec.code).to_pylist()
    labels = table.column(spec.label).to_pylist()
    truncated = len(codes) > spec.max_rows
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    skipped = 0
    for raw_code, raw_label in list(zip(codes, labels, strict=True))[: spec.max_rows]:
        code, label = _text(raw_code), _text(raw_label)
        if code is None or label is None or len(label) > _MAX_LABEL or code in seen:
            skipped += 1
            continue
        seen.add(code)
        rows.append((code, label))
    return rows, truncated, skipped


def read_edges(dataset: Any, spec: VocabularyHierarchy, codes: set[str]) -> list[tuple[str, str]]:
    """``(child, parent)`` edges between ``codes``, after the equality filters, sorted."""
    import pyarrow as pa
    import pyarrow.dataset as pads

    condition = None
    for column, value in sorted(spec.where.items()):
        test = (
            pads.field(column).cast(pa.string()) == str(value).lower()
            if isinstance(value, bool)
            else pads.field(column).cast(pa.string()) == str(value)
        )
        condition = test if condition is None else condition & test
    table = dataset.head(spec.max_rows, columns=[spec.child, spec.parent], filter=condition)
    edges = {
        (child, parent)
        for child, parent in zip(
            (_text(v) for v in table.column(spec.child).to_pylist()),
            (_text(v) for v in table.column(spec.parent).to_pylist()),
            strict=True,
        )
        if child in codes and parent in codes and child != parent
    }
    return sorted(edges)


def values_of(
    spec: VocabularySpec,
    rows: list[tuple[str, str]],
    truncated: bool,
    skipped: int,
    parents: list[tuple[str, str]],
) -> VocabularyValues:
    return VocabularyValues(
        code_column=spec.code,
        label_column=spec.label,
        rows=rows,
        parents=parents,
        truncated=truncated,
        skipped=skipped,
    )
