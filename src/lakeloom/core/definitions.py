"""What counts as a definition (FR-PRO-01 R-DESC-DEFAULT, ADR 0019 finding 3).

When a table has no comment, the mapper gives its concept the placeholder description
"Concept derived from table <name>." so the proposal says where the concept came from. That
text describes provenance, not meaning: quality figures, thesaurus checks and next steps
must not count it as a definition, or a model built from an undocumented lake reports
itself 100 % defined.
"""

import re

__all__ = [
    "column_placeholder_definition",
    "is_definition",
    "placeholder_definition",
    "value_placeholder_definition",
]

_PLACEHOLDER = re.compile(
    r"(Concept derived from table|Term derived from column) \S+\."
    r"|Value .+ of (vocabulary )?\S+\."  # vocabulary rows (R-VOCAB) and enum children (R-ENUM)
)


def placeholder_definition(table: str) -> str:
    """The mapper's description of a concept made from an undocumented table."""
    return f"Concept derived from table {table}."


def column_placeholder_definition(column: str) -> str:
    """The mapper's text for a column term without a comment (R-COLTERM)."""
    return f"Term derived from column {column}."


def value_placeholder_definition(code: str, table: str) -> str:
    """The mapper's text for a row of a vocabulary table (R-VOCAB)."""
    return f"Value {code} of vocabulary {table}."


def is_definition(text: str | None) -> bool:
    """True for real definition text; False for nothing, blanks and the placeholder."""
    if text is None or not text.strip():
        return False
    return _PLACEHOLDER.fullmatch(text.strip()) is None
