"""NPD Benchmark v1.10.1: lake tables and their documentation (spec §5.2, FR-BEN-04).

**Staging.** The PostgreSQL dump is loaded once into the throwaway ``npd-db`` container
(compose profile ``bench-npd``), with ``psql`` because the dump sets
``standard_conforming_strings=off``. Then :func:`stage` reads every table back with
psycopg, writes it as Parquet under ``.bench-data/staging/npd/``, and writes
``schema.json`` from the catalog: columns with types, primary keys, foreign keys and the
source row counts. Finally it removes the container. Loads read the staging, so the
database is needed only once.

PostgreSQL type → Arrow / Delta type (FR-BEN-03):

======================  ======================  ==================
PostgreSQL              Arrow                   Delta (Spark text)
======================  ======================  ==================
``integer``             ``int32``               ``int``
``bigint``              ``int64``               ``bigint``
``smallint``            ``int16``               ``smallint``
``numeric(p,s)``        ``decimal128(p,s)``     ``decimal(p,s)``
``double precision``    ``float64``             ``double``
``real``                ``float32``             ``float``
``character varying``,  ``string``              ``string``
``character``, ``text``
``date``                ``date32``              ``date``
``timestamp``           ``timestamp[us]``       ``timestamp_ntz``
``boolean``             ``bool``                ``boolean``
======================  ======================  ==================

**Metadata by level** (FR-BEN-04):

- **L1 keys:** the primary keys and the single-column foreign keys of the database
  catalog. A ``lakeloom.foreignKey.<column>`` carries one column, so composite foreign
  keys are left out and listed in the load notes.
- **L2:** nothing more. The dump has no comments, and descriptions MUST NOT come from the
  NPD ontology, which is the gold (spec §5.2). So L2 equals L1, and the report says so.
- **L3:** one table-group tag per table, ``TableGroup.<prefix>``. The prefix is the table
  name's first word: the text before the first ``_`` or the first upper-case letter
  (``wellbore_core`` → ``wellbore``, ``wlbPoint`` → ``wlb``). It is derived from the
  table name only.
"""

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pyarrow as pa
import pyarrow.parquet as pq

from lakeloom_bench.load.levels import ColumnDoc, TableDoc

if TYPE_CHECKING:
    from lakeloom_bench.datasets.manifest import DatasetEntry
    from lakeloom_bench.gold.model import GoldFile
    from lakeloom_bench.leakage import Allowed

__all__ = [
    "SCHEMA",
    "NpdDataset",
    "NpdSchema",
    "arrow_type",
    "group_tag",
    "stage",
]

SCHEMA = "factpages"
DUMP = "npd/npd.psql"
_DB_URL = "postgresql://npd:npd@localhost:5433/npd"  # DEV ONLY: the throwaway npd-db


def arrow_type(data_type: str, precision: int | None, scale: int | None) -> pa.DataType:
    kind = data_type.lower()
    simple: dict[str, pa.DataType] = {
        "integer": pa.int32(),
        "bigint": pa.int64(),
        "smallint": pa.int16(),
        "double precision": pa.float64(),
        "real": pa.float32(),
        "character varying": pa.string(),
        "character": pa.string(),
        "text": pa.string(),
        "date": pa.date32(),
        "timestamp without time zone": pa.timestamp("us"),
        "boolean": pa.bool_(),
    }
    if kind in simple:
        return simple[kind]
    if kind == "numeric":
        if precision is None:
            return pa.float64()
        return pa.decimal128(precision, scale or 0)
    raise ValueError(f"unmapped PostgreSQL type {data_type!r}")


def group_tag(table: str) -> str:
    match = re.match(r"[a-z0-9]+", table)
    return f"TableGroup.{match[0] if match else table}"


@dataclass(frozen=True)
class NpdSchema:
    """``schema.json`` of the staging."""

    tables: dict[str, dict[str, Any]]

    @classmethod
    def read(cls, path: Path) -> "NpdSchema":
        return cls(tables=json.loads(path.read_text(encoding="utf-8"))["tables"])

    def arrow_schema(self, table: str) -> pa.Schema:
        return pa.schema(
            [
                pa.field(c["name"], arrow_type(c["type"], c.get("precision"), c.get("scale")))
                for c in self.tables[table]["columns"]
            ]
        )


def _compose(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    compose = repo / "deploy" / "compose"
    argv = [
        "docker",
        "compose",
        "-f",
        str(compose / "docker-compose.yml"),
        "-f",
        str(compose / "docker-compose.bench.yml"),
        "--profile",
        "bench-npd",
        *args,
    ]
    return subprocess.run(argv, capture_output=True, text=True, timeout=900, check=False)  # noqa: S603


_CATALOG_SQL = {
    "columns": """
        select table_name, column_name, data_type, numeric_precision, numeric_scale,
               ordinal_position
        from information_schema.columns where table_schema = 'public'
        order by table_name, ordinal_position""",
    "keys": """
        select tc.table_name, tc.constraint_type, tc.constraint_name, k.column_name,
               k.ordinal_position, ccu.table_name, ccu.column_name
        from information_schema.table_constraints tc
        join information_schema.key_column_usage k
          on k.constraint_name = tc.constraint_name and k.table_schema = tc.table_schema
        left join information_schema.constraint_column_usage ccu
          on ccu.constraint_name = tc.constraint_name and tc.constraint_type = 'FOREIGN KEY'
        where tc.table_schema = 'public' and tc.constraint_type in ('PRIMARY KEY', 'FOREIGN KEY')
        order by tc.table_name, tc.constraint_name, k.ordinal_position""",
}


def _read_catalog(conn: Any) -> dict[str, dict[str, Any]]:
    from psycopg import sql

    tables: dict[str, dict[str, Any]] = {}
    with conn.cursor() as cur:
        cur.execute(_CATALOG_SQL["columns"])
        for table, column, dtype, precision, scale, _pos in cur.fetchall():
            entry = tables.setdefault(
                table, {"columns": [], "primary_key": [], "foreign_keys": [], "rows": 0}
            )
            entry["columns"].append(
                {"name": column, "type": dtype, "precision": precision, "scale": scale}
            )
        cur.execute(_CATALOG_SQL["keys"])
        fks: dict[tuple[str, str], dict[str, Any]] = {}
        for table, kind, name, column, _pos, ref_table, ref_column in cur.fetchall():
            if kind == "PRIMARY KEY":
                if column not in tables[table]["primary_key"]:
                    tables[table]["primary_key"].append(column)
            else:
                fk = fks.setdefault(
                    (table, name),
                    {"name": name, "columns": [], "ref_table": ref_table, "ref_columns": []},
                )
                if column not in fk["columns"]:
                    fk["columns"].append(column)
                if ref_column not in fk["ref_columns"]:
                    fk["ref_columns"].append(ref_column)
        for (table, _name), fk in sorted(fks.items()):
            tables[table]["foreign_keys"].append(fk)
        for table in tables:
            cur.execute(sql.SQL("select count(*) from {}").format(sql.Identifier(table)))
            tables[table]["rows"] = int(cur.fetchone()[0])
    return dict(sorted(tables.items()))


def stage(cache: Path, staging: Path, repo: Path, progress: Any = print) -> NpdSchema:
    """Load the dump into npd-db, stage every table as Parquet, remove the container."""
    import psycopg

    up = _compose(repo, "up", "-d", "--wait", "npd-db")
    if up.returncode != 0:
        raise RuntimeError(f"cannot start npd-db: {up.stderr[-800:]}")
    try:
        progress("npd-db: loading the dump with psql")
        loaded = _compose(
            repo,
            "exec",
            "-T",
            "npd-db",
            "psql",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "npd",
            "-d",
            "npd",
            "-f",
            f"/{DUMP}",
        )
        if loaded.returncode != 0:
            raise RuntimeError(f"psql failed to load the NPD dump: {loaded.stderr[-800:]}")
        staging.mkdir(parents=True, exist_ok=True)
        from psycopg import sql

        with psycopg.connect(_DB_URL) as conn:
            tables = _read_catalog(conn)
            schema = NpdSchema(tables)
            for name in tables:
                arrow = schema.arrow_schema(name)
                with conn.cursor() as cur:
                    cur.execute(sql.SQL("select * from {}").format(sql.Identifier(name)))
                    rows = cur.fetchall()
                columns = list(zip(*rows, strict=True)) if rows else [[] for _ in arrow]
                data = pa.table(
                    [
                        pa.array(list(col), type=f.type)
                        for col, f in zip(columns, arrow, strict=True)
                    ],
                    schema=arrow,
                )
                pq.write_table(data, staging / f"{name}.parquet")
        (staging / "schema.json").write_text(
            json.dumps({"tables": tables}, indent=1, sort_keys=True) + "\n", encoding="utf-8"
        )
        progress(f"npd-db: staged {len(tables)} tables in {staging}")
    finally:
        _compose(repo, "rm", "-sf", "npd-db")
    return NpdSchema.read(staging / "schema.json")


class NpdDataset:
    """The :class:`~lakeloom_bench.datasets.base.Dataset` for NPD (reads the staging)."""

    name = "npd"
    schema = SCHEMA

    def __init__(self, cache: Path, staging: Path) -> None:
        self.cache = cache
        self.staging = staging
        self._db: NpdSchema | None = None

    @property
    def db(self) -> NpdSchema:
        """The staged catalog; the gold does not need it, only loading does."""
        if self._db is None:
            path = self.staging / "schema.json"
            if not path.exists():
                raise FileNotFoundError(
                    f"NPD is not staged yet ({path}); `lakeloom-bench load npd` stages it first"
                )
            self._db = NpdSchema.read(path)
        return self._db

    def tables(self) -> list[str]:
        return list(self.db.tables)

    def read(self, table: str) -> pa.Table:
        return pq.read_table(self.staging / f"{table}.parquet").cast(self.db.arrow_schema(table))

    def table_docs(self) -> list[TableDoc]:
        docs: list[TableDoc] = []
        names = set(self.db.tables)
        for table, info in self.db.tables.items():
            foreign_keys = {
                fk["columns"][0]: f"{SCHEMA}.{fk['ref_table']}.{fk['ref_columns'][0]}"
                for fk in info["foreign_keys"]
                if len(fk["columns"]) == 1 and fk["ref_table"] in names
            }
            docs.append(
                TableDoc(
                    name=table,
                    schema=self.db.arrow_schema(table),
                    primary_key=tuple(info["primary_key"]),
                    foreign_keys=foreign_keys,
                    tags=(group_tag(table),),
                    columns={c["name"]: ColumnDoc() for c in info["columns"]},
                )
            )
        return docs

    def allowed(self) -> "Allowed":
        from lakeloom_bench.leakage import Allowed

        return Allowed(texts=frozenset(), tags=frozenset(group_tag(t) for t in self.db.tables))

    def build_gold(self, entry: "DatasetEntry") -> "GoldFile":
        from lakeloom_bench.gold.npd_gold import build_npd_gold

        return build_npd_gold(self.cache, entry)

    def source_rows(self) -> dict[str, int]:
        return {t: int(info["rows"]) for t, info in self.db.tables.items()}

    def notes(self) -> list[str]:
        composite = sorted(
            f"{t}.{fk['name']} ({', '.join(fk['columns'])})"
            for t, info in self.db.tables.items()
            for fk in info["foreign_keys"]
            if len(fk["columns"]) > 1
        )
        return [
            "L2 equals L1 for NPD: the dump has no comments, and the NPD ontology (the gold) "
            "may not be used as a description source (spec 5.2)",
            "L3 tags: TableGroup.<first word of the table name>",
            f"composite foreign keys left out of L1+ (one column per lakeloom.foreignKey): "
            f"{composite}",
        ]
