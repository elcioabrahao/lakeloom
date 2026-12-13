# ruff: noqa: E501, S608 - fixture R2RML text with embedded SQL, kept on one line per map
"""NPD dataset, gold, abbreviations and proposal batching (FR-BEN-04, -07, -10, -21; B3).

The ontology, mappings, schema and query here are synthetic and small, shaped like the
pinned NPD files; no NPD content is committed.
"""

import json
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from rdflib import Graph

from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.datasets.npd import NpdDataset, arrow_type, group_tag
from lakeloom_bench.gold.npd_gold import (
    build_npd_gold,
    query_terms,
    resolve_select,
    schema_columns,
)
from lakeloom_bench.leakage import check_leakage
from lakeloom_bench.load.levels import Level, apply_level
from lakeloom_bench.runner.batches import plan_batches, scan_graph
from lakeloom_bench.score.metrics import query_coverage
from lakeloom_bench.score.normalise import ABBREVIATIONS_DIR, Normaliser, load_abbreviations

V = "http://sws.ifi.uio.no/vocab/npd-v2#"
D = "http://sws.ifi.uio.no/data/npd-v2/"

ONTOLOGY = f"""
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
@prefix npdv: <{V}> .
npdv:Wellbore a owl:Class .
npdv:ExplorationWellbore a owl:Class ; rdfs:subClassOf npdv:Wellbore .
npdv:Company a owl:Class .
<http://sws.ifi.uio.no/vocab/npd-v2-ptl#Licence> a owl:Class .
<http://www.opengis.net/ont/geosparql#Feature> a owl:Class .
npdv:drillingOperatorCompany a owl:ObjectProperty ; rdfs:range npdv:Company .
npdv:name a owl:DatatypeProperty ; rdfs:range xsd:string .
npdv:wellboreCompletionYear a owl:DatatypeProperty ; rdfs:domain npdv:Wellbore ;
    rdfs:range xsd:integer .
npdv:orphanProp a owl:DatatypeProperty .
"""

R2RML = f"""
@prefix rr: <http://www.w3.org/ns/r2rml#> .
@prefix npdv: <{V}> .
<Mapping:1> a rr:TriplesMap ;
  rr:logicalTable [ rr:sqlQuery "SELECT \\"wlbNpdidWellbore\\", \\"wlbName\\" FROM \\"wellbore_exploration_all\\"" ] ;
  rr:subjectMap [ rr:template "{D}wellbore/{{\\"wlbNpdidWellbore\\"}}" ;
                  rr:class npdv:ExplorationWellbore, npdv:Wellbore ] ;
  rr:predicateObjectMap [ rr:predicate npdv:name ; rr:objectMap [ rr:column "\\"wlbName\\"" ] ] .
<Mapping:2> a rr:TriplesMap ;
  rr:logicalTable [ rr:sqlQuery "SELECT w.\\"wlbNpdidWellbore\\" w_id, c.\\"cmpNpdidCompany\\" c_id, upper(w.\\"wlbName\\") up FROM \\"wellbore_exploration_all\\" w JOIN \\"company\\" c ON w.\\"wlbDrillingOperator\\" = c.\\"cmpLongName\\"" ] ;
  rr:subjectMap [ rr:template "{D}wellbore/{{\\"w_id\\"}}" ] ;
  rr:predicateObjectMap [ rr:predicate npdv:drillingOperatorCompany ;
                          rr:objectMap [ rr:template "{D}company/{{\\"c_id\\"}}" ] ] ;
  rr:predicateObjectMap [ rr:predicate npdv:name ; rr:objectMap [ rr:column "\\"up\\"" ] ] .
<Mapping:3> a rr:TriplesMap ;
  rr:logicalTable [ rr:sqlQuery "SELECT \\"cmpNpdidCompany\\", \\"cmpLongName\\" FROM \\"company\\"" ] ;
  rr:subjectMap [ rr:template "{D}company/{{\\"cmpNpdidCompany\\"}}" ; rr:class npdv:Company ] ;
  rr:predicateObjectMap [ rr:predicate npdv:name ; rr:objectMap [ rr:column "\\"cmpLongName\\"" ] ] .
"""

SCHEMA = """
CREATE TABLE "company" (
    "cmpNpdidCompany" integer NOT NULL,
    "cmpLongName" varchar(200) NOT NULL,
    PRIMARY KEY ("cmpNpdidCompany")
);
CREATE TABLE "wellbore_exploration_all" (
    "wlbNpdidWellbore" integer NOT NULL,
    "wlbName" varchar(60) NOT NULL,
    "wlbDrillingOperator" varchar(60),
    PRIMARY KEY ("wlbNpdidWellbore")
);
"""

QUERY = f"""
PREFIX npdv: <{V}>
SELECT ?w WHERE {{
  ?w a npdv:Wellbore ; npdv:name ?n ; npdv:drillingOperatorCompany ?c .
  ?c a <{V}Company> . ?x npdv:unknownThing ?y .
}}
"""


@pytest.fixture
def npd_cache(tmp_path: Path) -> Path:
    cache = tmp_path / "cache"
    npd = cache / "npd"
    (npd / "queries").mkdir(parents=True)
    Graph().parse(data=ONTOLOGY, format="turtle").serialize(npd / "npd-v2-ql.owl", format="xml")
    (npd / "npd-v2-ql.r2rml").write_text(R2RML, encoding="utf-8")
    (npd / "npd-schema.psql").write_text(SCHEMA, encoding="utf-8")
    (npd / "queries" / "01.rq").write_text(QUERY, encoding="utf-8")
    return cache


COLUMNS = {
    "company": ["cmpNpdidCompany", "cmpLongName"],
    "wellbore_exploration_all": ["wlbNpdidWellbore", "wlbName", "wlbDrillingOperator"],
}


def test_fr_ben_10_schema_columns(npd_cache: Path) -> None:
    assert schema_columns(npd_cache / "npd" / "npd-schema.psql") == COLUMNS


@pytest.mark.parametrize(
    ("sql", "resolved", "failed"),
    [
        (
            'SELECT "wlbName" FROM "wellbore_exploration_all"',
            {"wlbname": ("wellbore_exploration_all", "wlbName")},
            {},
        ),
        (
            'SELECT w."wlbName" n FROM "wellbore_exploration_all" w',
            {"n": ("wellbore_exploration_all", "wlbName")},
            {},
        ),
        # unqualified, but only one table of the join has it
        (
            'SELECT "cmpLongName" FROM "company" JOIN "wellbore_exploration_all" ON 1=1',
            {"cmplongname": ("company", "cmpLongName")},
            {},
        ),
        (
            'SELECT upper("wlbName") u FROM "wellbore_exploration_all"',
            {},
            {"u": 'expression, not a column: UPPER("wlbName")'},
        ),
        (
            'SELECT x."wlbName" FROM "wellbore_exploration_all" w',
            {},
            {"wlbname": "unknown qualifier 'x'"},
        ),
        (
            'SELECT * FROM "company"',
            {
                "cmpnpdidcompany": ("company", "cmpNpdidCompany"),
                "cmplongname": ("company", "cmpLongName"),
            },
            {},
        ),
    ],
)
def test_fr_ben_10_resolve_select(
    sql: str, resolved: dict[str, tuple[str, str]], failed: dict[str, str]
) -> None:
    assert resolve_select(sql, COLUMNS) == (resolved, failed)


def test_fr_ben_10_npd_gold(npd_cache: Path) -> None:
    gold = build_npd_gold(npd_cache, load_manifest().dataset("npd"))
    track = gold.tracks["schema"]
    assert [t.id for t in track.terms] == [
        "class:Company",
        "class:ExplorationWellbore",
        "class:Wellbore",
        "class:ptl.Licence",
    ]  # the GeoSPARQL class is out of scope
    assert next(t for t in track.terms if t.id == "class:ptl.Licence").pref_label == "Licence"
    assert [(e.source, e.target) for e in track.hierarchy] == [
        ("class:ExplorationWellbore", "class:Wellbore")
    ]
    # Domain inferred from the mappings: the representative class of wellbore rows.
    assert [(p.id, p.domain, p.range) for p in track.object_properties] == [
        ("prop:drillingOperatorCompany", "C:Wellbore", "C:Company")
    ]
    assert [(p.id, p.domain, p.datatype) for p in track.datatype_properties] == [
        ("prop:name@Company", "C:Company", "string"),
        ("prop:name@Wellbore", "C:Wellbore", "string"),
        ("prop:wellboreCompletionYear", "C:Wellbore", "integer"),
    ]
    assert "1 properties without a resolvable domain/range" in track.scope.notes  # orphanProp
    maps = {(m.table, m.column, m.term, m.property) for m in track.mappings}
    assert ("company", None, "class:Company", None) in maps
    assert ("wellbore_exploration_all", None, "class:Wellbore", None) in maps
    assert ("company", "cmpLongName", "class:Company", "prop:name") in maps
    assert ("wellbore_exploration_all", "wlbName", "class:Wellbore", "prop:name") in maps
    # Mapping 2 has no class of its own: its subject template matches mapping 1's.
    assert ("company", "cmpNpdidCompany", "class:Wellbore", "prop:drillingOperatorCompany") in maps
    assert [(u.mapping, u.item) for u in track.unresolved_mappings] == [("Mapping:2", "up")]
    assert track.query_vocabulary == [
        "C:Company",
        "C:Wellbore",
        "prop:drillingOperatorCompany",
        "prop:name",
    ]


def test_fr_ben_21_query_terms_ignore_unknown(npd_cache: Path) -> None:
    queries = [npd_cache / "npd" / "queries" / "01.rq"]
    assert query_terms(queries, {"Wellbore"}) == ["Wellbore"]


def test_fr_ben_21_query_coverage() -> None:
    out = query_coverage(
        ["C:Company", "C:Wellbore", "prop:name", "prop:drillingOperatorCompany"],
        {"C:Wellbore", "prop:name@Company"},
    )
    assert (out["covered"], out["total"], out["coverage"]) == (2, 4, 0.5)
    assert out["missing"] == ["C:Company", "prop:drillingOperatorCompany"]


@pytest.mark.parametrize(
    ("pg", "precision", "scale", "arrow"),
    [
        ("integer", None, None, pa.int32()),
        ("bigint", None, None, pa.int64()),
        ("numeric", 13, 6, pa.decimal128(13, 6)),
        ("numeric", None, None, pa.float64()),
        ("character varying", None, None, pa.string()),
        ("text", None, None, pa.string()),
        ("date", None, None, pa.date32()),
    ],
)
def test_fr_ben_03_npd_types(
    pg: str, precision: int | None, scale: int | None, arrow: pa.DataType
) -> None:
    assert arrow_type(pg, precision, scale) == arrow


def test_fr_ben_04_npd_group_tags() -> None:
    assert group_tag("wellbore_core") == "TableGroup.wellbore"
    assert group_tag("wlbPoint") == "TableGroup.wlb"
    assert group_tag("field_production_totalt_NCS_year") == "TableGroup.field"


def _staging(root: Path) -> Path:
    staging = root / "staging" / "npd"
    staging.mkdir(parents=True)
    tables = {
        "company": {
            "columns": [
                {"name": "cmpNpdidCompany", "type": "integer"},
                {"name": "cmpLongName", "type": "character varying"},
            ],
            "primary_key": ["cmpNpdidCompany"],
            "foreign_keys": [],
            "rows": 1,
        },
        "wellbore_exploration_all": {
            "columns": [
                {"name": "wlbNpdidWellbore", "type": "integer"},
                {"name": "wlbName", "type": "character varying"},
                {"name": "cmpNpdidCompany", "type": "integer"},
            ],
            "primary_key": ["wlbNpdidWellbore"],
            "foreign_keys": [
                {
                    "name": "fk1",
                    "columns": ["cmpNpdidCompany"],
                    "ref_table": "company",
                    "ref_columns": ["cmpNpdidCompany"],
                },
                {
                    "name": "fk2",
                    "columns": ["wlbNpdidWellbore", "wlbName"],
                    "ref_table": "company",
                    "ref_columns": ["cmpNpdidCompany", "cmpLongName"],
                },
            ],
            "rows": 1,
        },
    }
    (staging / "schema.json").write_text(json.dumps({"tables": tables}), encoding="utf-8")
    pq.write_table(
        pa.table({"cmpNpdidCompany": [1], "cmpLongName": ["Statoil"]}), staging / "company.parquet"
    )
    pq.write_table(
        pa.table({"wlbNpdidWellbore": [7], "wlbName": ["7/11-1"], "cmpNpdidCompany": [1]}),
        staging / "wellbore_exploration_all.parquet",
    )
    return staging


def test_fr_ben_04_npd_docs_from_staging(npd_cache: Path, tmp_path: Path) -> None:
    dataset = NpdDataset(npd_cache, _staging(tmp_path))
    assert dataset.tables() == ["company", "wellbore_exploration_all"]
    docs = {d.name: d for d in dataset.table_docs()}
    well = docs["wellbore_exploration_all"]
    assert well.foreign_keys == {"cmpNpdidCompany": "factpages.company.cmpNpdidCompany"}
    assert well.tags == ("TableGroup.wellbore",)
    assert all(c.comment is None for c in well.columns.values())  # L2 adds nothing for NPD
    assert dataset.read("company").schema.field("cmpNpdidCompany").type == pa.int32()
    assert dataset.source_rows() == {"company": 1, "wellbore_exploration_all": 1}
    assert any("fk2" in note for note in dataset.notes())  # composite key left out


@pytest.mark.parametrize("level", list(Level))
def test_fr_ben_07_no_gold_leakage_npd(npd_cache: Path, tmp_path: Path, level: Level) -> None:
    dataset = NpdDataset(npd_cache, _staging(tmp_path))
    gold = dataset.build_gold(load_manifest().dataset("npd"))
    tables = [apply_level(doc, level) for doc in dataset.table_docs()]
    assert check_leakage(level, tables, gold, dataset.allowed()) == []


def test_fr_ben_17_npd_abbreviations() -> None:
    norm = Normaliser(abbreviations=load_abbreviations(ABBREVIATIONS_DIR / "npd.csv"))
    assert norm.key("wlbNsDeg") == "wellbore ns deg"  # short tokens stay as they are
    assert norm.key("fclNpdidFacility") == "facility npd id facility"
    assert norm.key("prlName") == "production licence name"


def _table(name: str, columns: int, refs: list[str]) -> dict[str, object]:
    return {
        "ref": {"name": name, "schema": "s"},
        "description": {
            "columns": [{"name": f"c{i}"} for i in range(columns)],
            "constraints": [{"kind": "foreign_key", "ref_table": {"name": r}} for r in refs],
        },
    }


def test_batches_follow_foreign_keys_and_budget() -> None:
    tables = [
        _table("a", 3, ["b"]),  # a -> b
        _table("b", 3, ["c"]),  # b -> c
        _table("c", 3, []),
        _table("concept", 3, ["domain"]),  # cycle: concept <-> domain
        _table("domain", 3, ["concept"]),
        _table("x", 3, ["outside"]),  # target not in the scan: ignored
    ]
    graph, ops = scan_graph(tables)
    assert ops["a"] == 1 + 3 + 1 + 1
    assert graph["x"] == set()
    batches = plan_batches(graph, ops, budget=12)
    flat = [t for b in batches for t in b]
    assert flat.index("c") < flat.index("b") < flat.index("a")  # targets first
    together = [b for b in batches if "concept" in b]
    assert together and "domain" in together[0]  # a cycle is never split
    assert all(sum(ops[t] for t in b) <= 12 for b in batches if len(b) > 1)
    assert plan_batches(graph, ops, budget=10_000) == [sorted(flat, key=flat.index)]
