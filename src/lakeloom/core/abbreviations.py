"""Abbreviation expansion for labels (FR-PRO-01).

Lake names are often abbreviated (``order_qty``, NPD's ``wlbNsDeg``). The mapper keeps
concept names as they are, so a model mapped before and after a list change keeps its
names, and puts the expanded words in the label (``display_name``), with the raw name as a
synonym (rule ``R-ABBREV``).

The expansions are a small generic list (:data:`GENERIC_ABBREVIATIONS`) plus the model's
own list (``mapping.abbreviations`` in the model policy), which wins on the same key.
Matching is per word, case-insensitive; words come from splitting on non-alphanumerics,
camelCase humps and letter/digit boundaries.
"""

import re
from collections.abc import Mapping

__all__ = ["GENERIC_ABBREVIATIONS", "expand_label", "label_words"]

# Unambiguous, domain-neutral abbreviations only; a domain list belongs in the model policy.
GENERIC_ABBREVIATIONS: dict[str, str] = {
    "acct": "account",
    "addr": "address",
    "amt": "amount",
    "avg": "average",
    "cnt": "count",
    "cust": "customer",
    "dept": "department",
    "desc": "description",
    "dob": "date of birth",
    "dt": "date",
    "emp": "employee",
    "id": "identifier",
    "info": "information",
    "msg": "message",
    "num": "number",
    "pct": "percent",
    "qty": "quantity",
    "ref": "reference",
    "seq": "sequence",
    "src": "source",
    "tgt": "target",
    "ts": "timestamp",
    "txn": "transaction",
    "yr": "year",
}

_WORD = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|[0-9]+")


def label_words(raw: str) -> list[str]:
    """``wlbNsDeg`` -> ``[wlb, Ns, Deg]``; ``care_site_ID`` -> ``[care, site, ID]``."""
    return _WORD.findall(raw)


def _singular(word: str) -> str:
    from lakeloom.core.mapper import singularize

    return singularize(word)


def expand_label(
    raw: str, abbreviations: Mapping[str, str], *, singular: bool = False
) -> str | None:
    """Title-cased label with abbreviations expanded, or ``None`` when none applies."""
    words = label_words(raw)
    expanded = False
    out: list[str] = []
    for word in words:
        full = abbreviations.get(word.lower())
        if full:
            expanded = True
            out.extend(full.split())
        else:
            out.append(word)
    if not expanded:
        return None
    if singular and out:
        out[-1] = _singular(out[-1])
    return " ".join(w if w.isupper() and len(w) > 1 else w[:1].upper() + w[1:] for w in out)
