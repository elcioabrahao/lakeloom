"""OMOP CDM v5.3, Eunomia GiBleed: lake tables and their documentation (spec §5.1, FR-BEN-04).

Tables loaded: every table of the CDM 5.3 specification that the GiBleed archive contains
(35 of 37). Two archive tables, ``cohort`` and ``cohort_attribute``, belong to the CDM's
results schema and have no specification, so they are not loaded; the spec's
``cohort_definition`` and ``attribute_definition`` are not in the archive. Columns follow
the specification's order and types (``omop_spec``); the archive's upper-case CSV headers
are matched by name.

Metadata by level (FR-BEN-04), all taken from the specification CSVs:

- L1 keys: ``isPrimaryKey``; ``isForeignKey`` with ``fkTableName``/``fkFieldName`` when
  the target table is loaded.
- L2 text: table ``tableDescription``; column ``userGuidance``.
- L3 tags:
  - table ``CDMCategory.<category>`` from the documentation's grouping (``omop_spec``);
  - column ``ConceptDomain.<fkDomain>`` where the spec names a concept domain;
  - ``PII.*`` on the person-identifying fields listed in :data:`PII_FIELDS`. That list
    applies the HIPAA Safe Harbor identifier categories (names, addresses, birth and death
    dates, record and licence numbers, free text) to the specification's field names and
    descriptions. It is the project's sensitive-tag pattern (``PII.*``).
"""

import io
import re
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv

from lakeloom_bench.datasets.omop_spec import OmopSpec, OmopTable, load_spec
from lakeloom_bench.load.levels import ColumnDoc, TableDoc

if TYPE_CHECKING:
    from lakeloom_bench.datasets.manifest import DatasetEntry
    from lakeloom_bench.gold.model import GoldFile
    from lakeloom_bench.leakage import Allowed

__all__ = [
    "ARCHIVE",
    "FIELD_LEVEL",
    "PII_FIELDS",
    "SCHEMA",
    "TABLE_LEVEL",
    "OmopDataset",
    "OmopSource",
    "allowed_metadata",
    "category_tag",
    "domain_tag",
    "table_docs",
]

SCHEMA = "cdm"
ARCHIVE = "omop/GiBleed_5.3.zip"
TABLE_LEVEL = "omop/OMOP_CDMv5.3_Table_Level.csv"
FIELD_LEVEL = "omop/OMOP_CDMv5.3_Field_Level.csv"
_ARCHIVE_DIR = "GiBleed_5.3/"

# (table, field) -> PII tag. See the module docstring for the rule.
PII_FIELDS: dict[tuple[str, str], str] = {
    ("person", "year_of_birth"): "PII.BirthDate",
    ("person", "month_of_birth"): "PII.BirthDate",
    ("person", "day_of_birth"): "PII.BirthDate",
    ("person", "birth_datetime"): "PII.BirthDate",
    ("person", "person_source_value"): "PII.Identifier",
    ("death", "death_date"): "PII.DeathDate",
    ("death", "death_datetime"): "PII.DeathDate",
    ("location", "address_1"): "PII.Address",
    ("location", "address_2"): "PII.Address",
    ("location", "city"): "PII.Address",
    ("location", "zip"): "PII.Address",
    ("location", "county"): "PII.Address",
    ("location", "location_source_value"): "PII.Address",
    ("provider", "provider_name"): "PII.Name",
    ("provider", "npi"): "PII.Identifier",
    ("provider", "dea"): "PII.Identifier",
    ("provider", "provider_source_value"): "PII.Identifier",
    ("note", "note_text"): "PII.FreeText",
    ("note_nlp", "snippet"): "PII.FreeText",
    ("note_nlp", "lexical_variant"): "PII.FreeText",
}


def _camel(text: str) -> str:
    return "".join(part[:1].upper() + part[1:] for part in re.split(r"[^0-9A-Za-z]+", text) if part)


def category_tag(category: str) -> str:
    return f"CDMCategory.{_camel(category)}"


def domain_tag(fk_domain: str) -> str:
    return f"ConceptDomain.{_camel(fk_domain)}"


def _doc(table: OmopTable, loaded: set[str]) -> TableDoc:
    schema = pa.schema([pa.field(f.name, f.arrow_type) for f in table.fields])
    foreign_keys: dict[str, str] = {}
    columns: dict[str, ColumnDoc] = {}
    for f in table.fields:
        if f.foreign_key and f.fk_table in loaded and f.fk_field:
            foreign_keys[f.name] = f"{SCHEMA}.{f.fk_table}.{f.fk_field}"
        tags: list[str] = []
        if f.fk_domain:
            tags.append(domain_tag(f.fk_domain))
        if (table.name, f.name) in PII_FIELDS:
            tags.append(PII_FIELDS[(table.name, f.name)])
        columns[f.name] = ColumnDoc(comment=f.user_guidance, tags=tuple(tags))
    return TableDoc(
        name=table.name,
        schema=schema,
        description=table.description,
        primary_key=tuple(table.primary_key),
        foreign_keys=foreign_keys,
        tags=(category_tag(table.category),),
        columns=columns,
    )


def table_docs(spec: OmopSpec, loaded: list[str]) -> list[TableDoc]:
    """Full documentation of the ``loaded`` tables, in specification order."""
    names = set(loaded)
    return [_doc(t, names) for t in spec.tables if t.name in names]


def _is_timestamp(arrow: pa.DataType) -> bool:
    return pa.types.is_timestamp(arrow)


def _to_timestamp(column: pa.ChunkedArray, arrow: pa.DataType) -> pa.ChunkedArray:
    """ISO 8601 text to UTC timestamps; a date-only value (``1983-07-09``) is midnight UTC."""
    text = column.combine_chunks()
    # call_function: pyarrow's stubs do not declare the generated compute functions.
    date_only = pc.call_function("equal", [pc.call_function("utf8_length", [text]), 10])
    suffixed = pc.call_function("binary_join_element_wise", [text, "T00:00:00Z", ""])
    padded = pc.call_function("if_else", [date_only, suffixed, text])
    return pa.chunked_array([pc.cast(padded, arrow)])


class OmopSource:
    """The fetched OMOP artefacts in ``cache`` (see ``manifest.yaml``)."""

    def __init__(self, cache: Path) -> None:
        self.cache = cache
        self.spec = load_spec(cache / TABLE_LEVEL, cache / FIELD_LEVEL)
        self._zip = cache / ARCHIVE

    def _members(self) -> dict[str, str]:
        with zipfile.ZipFile(self._zip) as archive:
            return {
                n[len(_ARCHIVE_DIR) : -4].lower(): n
                for n in archive.namelist()
                if n.startswith(_ARCHIVE_DIR) and n.endswith(".csv")
            }

    def archive_tables(self) -> list[str]:
        return sorted(self._members())

    def tables(self) -> list[str]:
        """Tables to load: in the specification *and* the archive, in specification order."""
        present = set(self._members())
        return [name for name in self.spec.names if name in present]

    def read(self, table: str) -> pa.Table:
        """One archive CSV as Arrow, with the specification's column names, order and types."""
        spec_table = self.spec.table(table)
        member = self._members()[table]
        with zipfile.ZipFile(self._zip) as archive:
            raw = archive.read(member)
        header = next(iter(io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8"))).strip()
        columns = [c.strip().strip('"') for c in header.split(",")]
        by_lower = {c.lower(): c for c in columns}
        missing = [f.name for f in spec_table.fields if f.name not in by_lower]
        if missing:
            raise ValueError(f"{table}: archive lacks specified columns {missing}")
        if not raw.strip().count(b"\n"):
            # Header only: pyarrow cannot read a CSV without a data row.
            return pa.table({f.name: pa.array([], type=f.arrow_type) for f in spec_table.fields})
        # datetime columns are read as text first: some GiBleed values are plain dates.
        types = {
            by_lower[f.name]: pa.string() if _is_timestamp(f.arrow_type) else f.arrow_type
            for f in spec_table.fields
        }
        data = pacsv.read_csv(
            io.BytesIO(raw),
            convert_options=pacsv.ConvertOptions(
                column_types=types,
                null_values=[""],
                strings_can_be_null=True,
                include_columns=[by_lower[f.name] for f in spec_table.fields],
            ),
        )
        return pa.table(
            [
                _to_timestamp(data.column(by_lower[f.name]), f.arrow_type)
                if _is_timestamp(f.arrow_type)
                else data.column(by_lower[f.name])
                for f in spec_table.fields
            ],
            names=[f.name for f in spec_table.fields],
        )

    def iter_tables(self) -> Iterator[tuple[str, pa.Table]]:
        for name in self.tables():
            yield name, self.read(name)


def allowed_metadata(spec: OmopSpec) -> "Allowed":
    """Every text and tag the specification can produce (leakage allow-lists, FR-BEN-07)."""
    from lakeloom_bench.leakage import Allowed

    texts: set[str] = set()
    tags: set[str] = set()
    for table in spec.tables:
        if table.description:
            texts.add(table.description)
        tags.add(category_tag(table.category))
        for f in table.fields:
            if f.user_guidance:
                texts.add(f.user_guidance)
            if f.fk_domain:
                tags.add(domain_tag(f.fk_domain))
    tags.update(PII_FIELDS.values())
    return Allowed(texts=frozenset(texts), tags=frozenset(tags))


class OmopDataset:
    """The :class:`~lakeloom_bench.datasets.base.Dataset` for OMOP GiBleed."""

    name = "omop"
    schema = SCHEMA

    def __init__(self, cache: Path) -> None:
        self.source = OmopSource(cache)

    def tables(self) -> list[str]:
        return self.source.tables()

    def read(self, table: str) -> pa.Table:
        return self.source.read(table)

    def table_docs(self) -> list[TableDoc]:
        return table_docs(self.source.spec, self.tables())

    def allowed(self) -> "Allowed":
        return allowed_metadata(self.source.spec)

    def build_gold(self, entry: "DatasetEntry") -> "GoldFile":
        from lakeloom_bench.gold.omop_gold import build_omop_gold

        return build_omop_gold(self.source, entry)

    def notes(self) -> list[str]:
        loaded = set(self.tables())
        archive_only = sorted(set(self.source.archive_tables()) - loaded)
        spec_only = sorted(set(self.source.spec.names) - loaded)
        skipped = sorted(
            f"{t.name}.{f.name} -> {f.fk_table}"
            for t in self.source.spec.tables
            if t.name in loaded
            for f in t.fields
            if f.foreign_key and f.fk_table not in loaded
        )
        return [
            f"archive tables without a CDM 5.3 specification, not loaded: {archive_only}",
            f"specified tables absent from the archive: {spec_only}",
            f"foreign keys to tables that are not loaded, left out of L1+: {skipped}",
            "datetime values given as plain dates are read as midnight UTC",
        ]
