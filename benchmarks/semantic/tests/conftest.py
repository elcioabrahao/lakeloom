"""Shared fixtures: a synthetic OMOP cache built from the committed specification excerpt.

The archive mimics GiBleed's shape: upper-case headers, a ``GiBleed_5.3/`` folder,
``__MACOSX`` entries, a header-only table, a results-schema table without a
specification, columns out of specification order, and a datetime given as a plain date.
Its vocabulary content is invented, not OMOP's.
"""

import csv
import io
import shutil
import zipfile
from pathlib import Path

import pytest

FIXTURES = Path(__file__).with_name("fixtures")
SPEC_DIR = FIXTURES / "omop"

# Synthetic rows by table; columns not given are empty.
ROWS: dict[str, list[dict[str, str]]] = {
    "person": [
        {
            "person_id": "1",
            "gender_concept_id": "8507",
            "year_of_birth": "1970",
            "birth_datetime": "1970-01-01",  # a plain date in a datetime column
            "race_concept_id": "0",
            "ethnicity_concept_id": "0",
        },
        {
            "person_id": "2",
            "gender_concept_id": "8532",
            "year_of_birth": "1980",
            "birth_datetime": "1980-05-06T00:00:00Z",
            "race_concept_id": "0",
            "ethnicity_concept_id": "0",
        },
    ],
    "visit_occurrence": [
        {
            "visit_occurrence_id": "10",
            "person_id": "1",
            "visit_concept_id": "9201",
            "visit_start_date": "2020-01-02",
            "visit_end_date": "2020-01-03",
            "visit_type_concept_id": "44818517",
        }
    ],
    "location": [],
    "domain": [],
    "concept": [
        {
            "concept_id": c,
            "concept_name": n,
            "domain_id": d,
            "vocabulary_id": v,
            "concept_class_id": "Test",
            "concept_code": code,
            "valid_start_date": "1970-01-01",
            "valid_end_date": "2099-12-31",
        }
        for c, n, d, v, code in [
            ("8507", "MALE", "Gender", "Gender", "M"),
            ("8532", "FEMALE", "Gender", "Gender", "F"),
            ("9201", "Inpatient Visit", "Visit", "Visit", "IP"),
            ("9202", "Hospital stay", "Visit", "Visit", "HS"),
            ("9000", "Any visit", "Visit", "Visit", "AV"),
            ("44818517", "Visit derived from EHR", "Type Concept", "Visit Type", "OMOP1"),
            ("777", "Unreferenced thing", "Observation", "Test", "U"),
        ]
    ],
    "concept_ancestor": [
        {
            "ancestor_concept_id": a,
            "descendant_concept_id": d,
            "min_levels_of_separation": lv,
            "max_levels_of_separation": lv,
        }
        for a, d, lv in [
            ("9202", "9201", "1"),
            ("9000", "9202", "1"),
            ("9000", "9201", "2"),
            ("9201", "9201", "0"),
        ]
    ],
    "concept_synonym": [
        {"concept_id": "9201", "concept_synonym_name": "IP visit", "language_concept_id": "0"},
        {
            "concept_id": "9201",
            "concept_synonym_name": "Inpatient Visit",
            "language_concept_id": "0",
        },
        {"concept_id": "777", "concept_synonym_name": "ignored", "language_concept_id": "0"},
    ],
    "concept_relationship": [
        {
            "concept_id_1": a,
            "concept_id_2": b,
            "relationship_id": r,
            "valid_start_date": "1970-01-01",
            "valid_end_date": "2099-12-31",
        }
        for a, b, r in [
            ("9201", "9202", "Is a"),
            ("8507", "8532", "Mapped from"),
            ("8532", "8507", "Maps to"),
        ]
    ],
}


def _spec_columns() -> dict[str, list[str]]:
    columns: dict[str, list[str]] = {}
    with (SPEC_DIR / "OMOP_CDMv5.3_Field_Level.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            columns.setdefault(row["cdmTableName"].lower(), []).append(
                row["cdmFieldName"].strip('"').lower()
            )
    return columns


def _csv(columns: list[str], rows: list[dict[str, str]]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([c.upper() for c in columns])
    for row in rows:
        writer.writerow([row.get(c, "") for c in columns])
    return out.getvalue().encode("utf-8")


def build_omop_cache(cache: Path) -> Path:
    omop = cache / "omop"
    omop.mkdir(parents=True, exist_ok=True)
    for name in ("OMOP_CDMv5.3_Table_Level.csv", "OMOP_CDMv5.3_Field_Level.csv"):
        shutil.copy(SPEC_DIR / name, omop / name)
    columns = _spec_columns()
    with zipfile.ZipFile(omop / "GiBleed_5.3.zip", "w") as archive:
        archive.writestr("GiBleed_5.3/", "")
        for table, rows in ROWS.items():
            cols = columns[table]
            if table == "visit_occurrence":
                cols = list(reversed(cols))  # out of specification order
            archive.writestr(f"GiBleed_5.3/{table.upper()}.csv", _csv(cols, rows))
            archive.writestr(f"__MACOSX/GiBleed_5.3/._{table.upper()}.csv", b"\x00junk")
        archive.writestr(
            "GiBleed_5.3/COHORT.csv",
            b"COHORT_DEFINITION_ID,SUBJECT_ID,COHORT_START_DATE,COHORT_END_DATE\n",
        )
    return cache


@pytest.fixture
def omop_cache(tmp_path: Path) -> Path:
    return build_omop_cache(tmp_path / "cache")
