"""The OMOP CDM v5.3 specification CSVs, parsed (spec §5.1, FR-BEN-04, FR-BEN-09).

Source files (pinned in ``manifest.yaml``): ``OMOP_CDMv5.3_Table_Level.csv`` and
``OMOP_CDMv5.3_Field_Level.csv`` from OHDSI/CommonDataModel v5.3.2. Names are lower-cased
here; the GiBleed CSVs use upper case.

CDM datatype → Arrow / Delta type (FR-BEN-03):

=================  ==========================  ==================
CDM datatype       Arrow                       Delta (Spark text)
=================  ==========================  ==================
``integer``        ``int32``                   ``int``
``float``          ``float64``                 ``double``
``varchar(n)``     ``string``                  ``string``
``varchar(MAX)``   ``string``                  ``string``
``date``           ``date32``                  ``date``
``datetime``       ``timestamp[us, UTC]``      ``timestamp``
=================  ==========================  ==================

``integer`` stays 32-bit: it is the CDM's declared type and every GiBleed value fits
(largest: 600,000,010). ``float`` is SQL ``float``, i.e. double precision. The GiBleed
``datetime`` values are ISO 8601 with ``Z``, hence UTC timestamps.

Table categories (L3 tags) follow the CDM documentation, which groups the tables of
``Table_Level.csv`` *in file order*, starting a new group at six boundary tables
(``rmd/cdm53.Rmd`` at the pinned commit): PERSON → clinical data, LOCATION → health system
data, PAYER_PLAN_PERIOD → health economics data, DRUG_ERA → standardized derived
elements, METADATA → metadata, CONCEPT → vocabulary.
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import pyarrow as pa

__all__ = [
    "CATEGORY_BOUNDARIES",
    "OmopField",
    "OmopSpec",
    "OmopTable",
    "arrow_type",
    "load_spec",
]

# First table of each documentation group, in Table_Level.csv order -> category label.
CATEGORY_BOUNDARIES: tuple[tuple[str, str], ...] = (
    ("person", "Clinical Data"),
    ("location", "Health System Data"),
    ("payer_plan_period", "Health Economics Data"),
    ("drug_era", "Standardized Derived Elements"),
    ("metadata", "Metadata"),
    ("concept", "Vocabulary"),
)

_EMPTY = {"", "NA"}


def _text(value: str | None) -> str | None:
    """Spec text, or None for the CSV's empty markers (``""`` and ``NA``)."""
    if value is None:
        return None
    stripped = value.strip()
    return None if stripped in _EMPTY else stripped


def arrow_type(cdm_datatype: str) -> pa.DataType:
    """Map a CDM datatype (case-insensitive) onto an Arrow type; see the module table."""
    kind = cdm_datatype.strip().lower()
    if kind == "integer":
        return pa.int32()
    if kind == "float":
        return pa.float64()
    if kind == "date":
        return pa.date32()
    if kind == "datetime":
        return pa.timestamp("us", tz="UTC")
    if re.fullmatch(r"varchar\((\d+|max)\)", kind):
        return pa.string()
    raise ValueError(f"unmapped CDM datatype {cdm_datatype!r}")


@dataclass(frozen=True)
class OmopField:
    table: str
    name: str
    datatype: str
    required: bool
    user_guidance: str | None
    etl_conventions: str | None
    primary_key: bool
    foreign_key: bool
    fk_table: str | None
    fk_field: str | None
    fk_domain: str | None
    fk_class: str | None

    @property
    def arrow_type(self) -> pa.DataType:
        return arrow_type(self.datatype)


@dataclass(frozen=True)
class OmopTable:
    name: str
    schema: str  # CDM or VOCAB, as in the spec
    required: bool
    description: str | None
    user_guidance: str | None
    etl_conventions: str | None
    category: str
    fields: tuple[OmopField, ...]

    @property
    def primary_key(self) -> list[str]:
        return [f.name for f in self.fields if f.primary_key]

    def field(self, name: str) -> OmopField:
        for f in self.fields:
            if f.name == name:
                return f
        raise KeyError(f"{self.name}.{name}")


@dataclass(frozen=True)
class OmopSpec:
    tables: tuple[OmopTable, ...]  # Table_Level.csv order

    def table(self, name: str) -> OmopTable:
        for t in self.tables:
            if t.name == name:
                return t
        raise KeyError(name)

    @property
    def names(self) -> list[str]:
        return [t.name for t in self.tables]


def _yes(value: str) -> bool:
    return value.strip().lower() == "yes"


def _field_name(raw: str) -> str:
    # The spec quotes SQL keywords (NOTE_NLP."offset"); the data does not.
    return raw.strip().strip('"').lower()


def load_spec(table_level: Path, field_level: Path) -> OmopSpec:
    with field_level.open(encoding="utf-8", newline="") as handle:
        field_rows = list(csv.DictReader(handle))
    fields: dict[str, list[OmopField]] = {}
    for r in field_rows:
        table = r["cdmTableName"].strip().lower()
        fk_table = _text(r["fkTableName"])
        fk_field = _text(r["fkFieldName"])
        fields.setdefault(table, []).append(
            OmopField(
                table=table,
                name=_field_name(r["cdmFieldName"]),
                datatype=r["cdmDatatype"].strip(),
                required=_yes(r["isRequired"]),
                user_guidance=_text(r["userGuidance"]),
                etl_conventions=_text(r["etlConventions"]),
                primary_key=_yes(r["isPrimaryKey"]),
                foreign_key=_yes(r["isForeignKey"]),
                fk_table=fk_table.lower() if fk_table else None,
                fk_field=fk_field.lower() if fk_field else None,
                fk_domain=_text(r["fkDomain"]),
                fk_class=_text(r["fkClass"]),
            )
        )
    with table_level.open(encoding="utf-8", newline="") as handle:
        table_rows = list(csv.DictReader(handle))
    boundaries = dict(CATEGORY_BOUNDARIES)
    category: str | None = None
    tables: list[OmopTable] = []
    for r in table_rows:
        name = r["cdmTableName"].strip().lower()
        category = boundaries.get(name, category)
        if category is None:
            raise ValueError(f"table {name!r} precedes the first category boundary")
        tables.append(
            OmopTable(
                name=name,
                schema=r["schema"].strip(),
                required=_yes(r["isRequired"]),
                description=_text(r["tableDescription"]),
                user_guidance=_text(r["userGuidance"]),
                etl_conventions=_text(r["etlConventions"]),
                category=category,
                fields=tuple(fields.get(name, [])),
            )
        )
    return OmopSpec(tables=tuple(tables))
