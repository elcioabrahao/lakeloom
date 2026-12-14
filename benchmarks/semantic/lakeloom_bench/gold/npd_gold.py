"""NPD gold (FR-BEN-10, FR-BEN-21): the expert NPD ontology and its R2RML mappings.

**Scope.** Only the NPD vocabularies count: IRIs under ``http://sws.ifi.uio.no/vocab/npd-v2``
(``npd-v2#`` and ``npd-v2-ptl#``). The ontology also imports upper ontologies (GeoSPARQL,
BFO, GeoSciML, SKOS) that nobody could recover from a lake.

**From the ontology** (rdflib):

- Classes and terms: one term and one class per named NPD class. The label is
  ``rdfs:label`` when present, else the local name; NPD classes have no labels, so it is
  the local name in practice (the scorer splits camelCase).
- Hierarchy: ``rdfs:subClassOf`` between named NPD classes.
- Object and datatype properties: the NPD properties. A missing or unnamed domain is
  filled from the R2RML mappings: for each source table whose maps use the property, one
  representative subject class (the class that is an ancestor of most of that table's
  subject classes, ties by name; rows of one table are often split into many
  subclasses), and then only the most general of those. When that still gives several
  classes, the property appears once per domain class, with id
  ``prop:<name>@<Class>``; NPD reuses generic properties (``name``, ``dateUpdated``) across
  classes, and a lake-derived model has one property per class too. An object property
  needs exactly one range (declared, else the mappings' object class). A property with
  no domain, or with no single range, is left out and counted in the track notes.
  Datatypes come from ``rdfs:range``, else from ``rr:datatype``, else ``string``.

**From the R2RML mappings.** Every logical table is an SQL query. It is parsed with sqlglot
(PostgreSQL dialect) to resolve each output column (or alias) to its base table and
column. Qualifiers are resolved through the FROM/JOIN aliases; an unqualified column
belongs to the only table, or to the one table of the query that has it (from the
pinned ``npd-schema.psql``). Each term map then gives:

- ``(table, None)`` → subject class: the table of the subject template's first column;
- ``(table, column)`` → subject class term and property, for literal columns and for the
  columns of object templates.

A column reference that cannot be resolved this way (an expression, an unknown alias) is
recorded in ``unresolved_mappings`` and excluded from recall.

**Query vocabulary** (FR-BEN-21): the classes (``C:<name>``) and properties
(``prop:<name>``, covering every ``prop:<name>@<Class>``) that the 31 benchmark queries
mention, as prefixed names or full IRIs.
"""

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import sqlglot
from rdflib import OWL, RDF, RDFS, SKOS, Graph, Namespace, URIRef
from sqlglot import exp
from sqlglot.errors import ParseError

from lakeloom_bench.datasets.manifest import DatasetEntry
from lakeloom_bench.gold.model import (
    DatatypeProperty,
    Edge,
    GoldClass,
    GoldFile,
    GoldTrack,
    Mapping,
    ObjectProperty,
    Scope,
    SourceRef,
    Term,
    UnresolvedMapping,
)

__all__ = [
    "GOLD_VERSION",
    "NPD_NS",
    "build_npd_gold",
    "item_id",
    "query_terms",
    "resolve_select",
    "schema_columns",
]

GOLD_VERSION = "npd-1"
NPD_NS = "http://sws.ifi.uio.no/vocab/npd-v2"
RR = Namespace("http://www.w3.org/ns/r2rml#")
_REF = re.compile(r"\{([^}]*)\}")


def item_id(iri: str) -> str:
    """``…/npd-v2#Wellbore`` → ``Wellbore``; ``…/npd-v2-ptl#X`` → ``ptl.X``."""
    namespace, _, local = iri.partition("#")
    return f"ptl.{local}" if namespace.endswith("-ptl") else local


def _ours(node: object) -> bool:
    return isinstance(node, URIRef) and str(node).startswith(NPD_NS)


def schema_columns(path: Path) -> dict[str, list[str]]:
    """Table → columns from the ``CREATE TABLE`` statements of a PostgreSQL schema dump."""
    tables: dict[str, list[str]] = {}
    current: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        start = re.match(r'\s*CREATE TABLE "([^"]+)"', line)
        if start:
            current = str(start[1])
            tables[current] = []
            continue
        if current is None:
            continue
        if line.strip().startswith(")"):
            current = None
            continue
        column = re.match(r'\s*"([^"]+)"\s', line)
        if column:
            tables[current].append(column[1])
    return tables


def _unquote(ref: str) -> str:
    return ref.replace('\\"', '"').strip().strip('"')


def resolve_select(
    sql: str, columns: dict[str, list[str]]
) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    """Output column (lower-case) → (base table, column), and unresolved output → reason."""
    resolved: dict[str, tuple[str, str]] = {}
    failed: dict[str, str] = {}
    try:
        tree = sqlglot.parse_one(sql, read="postgres")
    except ParseError as exc:
        failed["*"] = f"SQL does not parse: {str(exc)[:120]}"
        return resolved, failed
    if not isinstance(tree, exp.Select):
        failed["*"] = "not a plain SELECT"
        return resolved, failed
    aliases: dict[str, str] = {}
    for table in tree.find_all(exp.Table):
        aliases[table.alias_or_name] = table.name
        aliases[table.name] = table.name
    in_query = sorted(set(aliases.values()))
    for projection in tree.expressions:
        inner = projection.this if isinstance(projection, exp.Alias) else projection
        if isinstance(inner, exp.Star) or (isinstance(inner, exp.Column) and inner.is_star):
            if len(in_query) == 1:
                for column in columns.get(in_query[0], []):
                    resolved[column.lower()] = (in_query[0], column)
            else:
                failed["*"] = "SELECT * over several tables"
            continue
        out = projection.alias_or_name.lower()
        if not isinstance(inner, exp.Column):
            failed[out] = f"expression, not a column: {inner.sql()[:80]}"
            continue
        name, qualifier = inner.name, inner.table
        if qualifier:
            table = aliases.get(qualifier)
            if table is None:
                failed[out] = f"unknown qualifier {qualifier!r}"
                continue
        else:
            owners = [t for t in in_query if name in columns.get(t, [])] or in_query
            if len(owners) != 1:
                failed[out] = f"ambiguous column {name!r}"
                continue
            table = owners[0]
        resolved[out] = (table, name)
    return resolved, failed


def query_terms(queries: list[Path], known: set[str]) -> list[str]:
    """Gold ids (classes and properties) mentioned by SPARQL queries."""
    found: set[str] = set()
    for path in queries:
        text = path.read_text(encoding="utf-8")
        prefixes = dict(re.findall(r"PREFIX\s+(\w*):\s*<([^>]+)>", text, re.IGNORECASE))
        iris = set(re.findall(r"<(http[^>]+)>", text))
        for prefix, local in re.findall(r"\b(\w*):([A-Za-z_][\w-]*)", text):
            if prefix in prefixes:
                iris.add(prefixes[prefix] + local)
        found.update(item_id(i) for i in iris if i.startswith(NPD_NS))
    return sorted(found & known)


def build_npd_gold(cache: Path, entry: DatasetEntry) -> GoldFile:
    onto = Graph().parse(cache / "npd" / "npd-v2-ql.owl", format="xml")
    mappings_graph = Graph().parse(cache / "npd" / "npd-v2-ql.r2rml", format="turtle")
    columns = schema_columns(cache / "npd" / "npd-schema.psql")

    classes = sorted({c for c in onto.subjects(RDF.type, OWL.Class) if _ours(c)}, key=str)
    class_ids = {item_id(str(c)) for c in classes}

    # --- R2RML: resolve every triples map -------------------------------------------------
    maps = sorted(mappings_graph.subjects(RDF.type, RR.TriplesMap), key=str)
    parsed: dict[str, tuple[dict[str, tuple[str, str]], dict[str, str]]] = {}
    subject_index: dict[str, set[str]] = defaultdict(set)  # canonical template -> classes

    def canonical(template: str, resolved: dict[str, tuple[str, str]]) -> str:
        def swap(m: re.Match[str]) -> str:
            hit = resolved.get(_unquote(m[1]).lower())
            return "{" + (f"{hit[0]}.{hit[1]}" if hit else _unquote(m[1])) + "}"

        return _REF.sub(swap, template)

    for tm in maps:
        logical = mappings_graph.value(tm, RR.logicalTable)
        sql = mappings_graph.value(logical, RR.sqlQuery) if logical is not None else None
        table_name = mappings_graph.value(logical, RR.tableName) if logical is not None else None
        if sql is None and table_name is not None:
            sql = f'SELECT * FROM "{_unquote(str(table_name))}"'  # noqa: S608 - parsed, never run
        parsed[str(tm)] = resolve_select(str(sql or ""), columns)
        subject = mappings_graph.value(tm, RR.subjectMap)
        template = mappings_graph.value(subject, RR.template) if subject is not None else None
        if template is not None:
            key = canonical(str(template), parsed[str(tm)][0])
            for cls in mappings_graph.objects(subject, RR["class"]):
                if _ours(cls):
                    subject_index[key].add(item_id(str(cls)))

    gold_maps: set[tuple[str, str | None, str | None, str | None, str | None]] = set()
    unresolved: set[tuple[str, str, str]] = set()
    domains: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    ranges: dict[str, set[str]] = defaultdict(set)
    datatypes: dict[str, set[str]] = defaultdict(set)

    def locate(tm: str, ref: str) -> tuple[str, str] | None:
        resolved, failed = parsed[tm]
        hit = resolved.get(_unquote(ref).lower())
        if hit is None:
            reason = (
                failed.get(_unquote(ref).lower()) or failed.get("*") or "not in the SELECT list"
            )
            unresolved.add((tm, _unquote(ref), reason))
        return hit

    for tm_node in maps:
        tm = str(tm_node)
        subject = mappings_graph.value(tm_node, RR.subjectMap)
        template = mappings_graph.value(subject, RR.template) if subject is not None else None
        if template is None:
            unresolved.add((tm, "subjectMap", "subject is not a template"))
            continue
        refs = _REF.findall(str(template))
        located = [loc for r in refs if (loc := locate(tm, r)) is not None]
        subject_classes = sorted(subject_index.get(canonical(str(template), parsed[tm][0]), set()))
        subject_table = located[0][0] if located else None
        if subject_table is not None:
            for cls in subject_classes:
                gold_maps.add((subject_table, None, f"class:{cls}", f"C:{cls}", None))
        for pom in mappings_graph.objects(tm_node, RR.predicateObjectMap):
            for predicate in mappings_graph.objects(pom, RR.predicate):
                if not _ours(predicate):
                    continue
                prop = item_id(str(predicate))
                if subject_table is not None:
                    domains[prop][subject_table].update(subject_classes)
                for om in mappings_graph.objects(pom, RR.objectMap):
                    column = mappings_graph.value(om, RR.column)
                    object_template = mappings_graph.value(om, RR.template)
                    datatype = mappings_graph.value(om, RR.datatype)
                    if datatype is not None:
                        datatypes[prop].add(str(datatype).rsplit("#", 1)[-1])
                    refs = [str(column)] if column is not None else []
                    if object_template is not None:
                        refs = _REF.findall(str(object_template))
                        ranges[prop].update(
                            subject_index.get(canonical(str(object_template), parsed[tm][0]), set())
                        )
                    for ref in refs:
                        hit = locate(tm, ref)
                        if hit is None:
                            continue
                        for cls in subject_classes or [None]:
                            gold_maps.add(
                                (
                                    hit[0],
                                    hit[1],
                                    f"class:{cls}" if cls else None,
                                    None,
                                    f"prop:{prop}",
                                )
                            )

    # --- Ontology -------------------------------------------------------------------------
    def label(node: Any) -> str:
        found = onto.value(node, RDFS.label)
        return str(found) if found is not None else item_id(str(node)).removeprefix("ptl.")

    terms = [
        Term(
            id=f"class:{item_id(str(c))}",
            pref_label=label(c),
            alt_labels=sorted(str(a) for a in onto.objects(c, SKOS.altLabel)),
            definition=(
                str(onto.value(c, SKOS.definition) or onto.value(c, RDFS.comment) or "") or None
            ),
            source=f"npd-v2-ql.owl#{item_id(str(c))}",
        )
        for c in classes
    ]
    hierarchy = sorted(
        {
            (f"class:{item_id(str(s))}", f"class:{item_id(str(o))}")
            for s, o in onto.subject_objects(RDFS.subClassOf)
            if _ours(s)
            and _ours(o)
            and item_id(str(s)) in class_ids
            and item_id(str(o)) in class_ids
            and s != o
        }
    )

    supers: dict[str, set[str]] = defaultdict(set)  # class -> all its superclasses
    parents: dict[str, set[str]] = defaultdict(set)
    for child, parent in hierarchy:
        parents[child.removeprefix("class:")].add(parent.removeprefix("class:"))
    for cls in class_ids:
        stack = list(parents.get(cls, ()))
        while stack:
            up = stack.pop()
            if up not in supers[cls]:
                supers[cls].add(up)
                stack.extend(parents.get(up, ()))

    def general(found: set[str]) -> list[str]:
        return sorted(c for c in found if not (supers.get(c, set()) & found))

    def representative(found: set[str]) -> str | None:
        """The class of a table's rows that is an ancestor of most of the others."""
        found &= class_ids
        if not found:
            return None
        return min(found, key=lambda c: (-sum(c in supers.get(o, set()) for o in found), c))

    def candidates(declared: object, inferred: set[str]) -> list[str]:
        """The declared NPD class, else the most general classes the mappings use."""
        if _ours(declared) and item_id(str(declared)) in class_ids:
            return [item_id(str(declared))]
        return general(inferred & class_ids)

    def domain_candidates(declared: object, by_table: dict[str, set[str]]) -> list[str]:
        """Declared domain, else one representative class per source table, generalised."""
        if _ours(declared) and item_id(str(declared)) in class_ids:
            return [item_id(str(declared))]
        reps = {r for classes in by_table.values() if (r := representative(set(classes)))}
        return general(reps)

    def pid_for(pid: str, domain: str, many: bool) -> str:
        return f"prop:{pid}@{domain}" if many else f"prop:{pid}"

    object_props: list[ObjectProperty] = []
    datatype_props: list[DatatypeProperty] = []
    skipped = 0
    for prop in sorted(
        {p for p in onto.subjects(RDF.type, OWL.ObjectProperty) if _ours(p)}, key=str
    ):
        pid = item_id(str(prop))
        doms = domain_candidates(onto.value(prop, RDFS.domain), domains.get(pid, {}))
        rans = candidates(onto.value(prop, RDFS.range), ranges.get(pid, set()))
        if not doms or len(rans) != 1:
            skipped += 1
            continue
        for domain in doms:
            object_props.append(
                ObjectProperty(
                    id=pid_for(pid, domain, len(doms) > 1),
                    label=label(prop),
                    domain=f"C:{domain}",
                    range=f"C:{rans[0]}",
                )
            )
    for prop in sorted(
        {p for p in onto.subjects(RDF.type, OWL.DatatypeProperty) if _ours(p)}, key=str
    ):
        pid = item_id(str(prop))
        doms = domain_candidates(onto.value(prop, RDFS.domain), domains.get(pid, {}))
        if not doms:
            skipped += 1
            continue
        declared = onto.value(prop, RDFS.range)
        datatype = (
            str(declared).rsplit("#", 1)[-1]
            if isinstance(declared, URIRef)
            else min(datatypes.get(pid, {"string"}))
        )
        for domain in doms:
            datatype_props.append(
                DatatypeProperty(
                    id=pid_for(pid, domain, len(doms) > 1),
                    label=label(prop),
                    domain=f"C:{domain}",
                    datatype=datatype,
                )
            )

    known = class_ids | {
        p.id.removeprefix("prop:").split("@", 1)[0] for p in [*object_props, *datatype_props]
    }
    queries = sorted((cache / "npd" / "queries").glob("*.rq"))
    vocabulary = [
        (f"C:{i}" if i in class_ids else f"prop:{i}") for i in query_terms(queries, known)
    ]
    track = GoldTrack(
        scope=Scope(
            stages=["vocabulary", "map", "taxonomy", "ontology"],
            notes=(
                f"NPD ontology classes and properties under {NPD_NS}; {skipped} properties "
                f"without a resolvable domain/range left out; {len(unresolved)} R2RML term "
                "map references unresolved (excluded from recall)"
            ),
        ),
        terms=terms,
        hierarchy=[Edge(source=s, target=o) for s, o in hierarchy],
        classes=[
            GoldClass(id=f"C:{item_id(str(c))}", label=label(c), term=f"class:{item_id(str(c))}")
            for c in classes
        ],
        object_properties=object_props,
        datatype_properties=datatype_props,
        mappings=[
            Mapping(table=t, column=c, term=term, class_=cls, property=prop)
            for t, c, term, cls, prop in sorted(
                gold_maps, key=lambda m: tuple("" if x is None else x for x in m)
            )
            if term is None or term.removeprefix("class:") in class_ids
        ],
        unresolved_mappings=[
            UnresolvedMapping(mapping=m, item=i, reason=r) for m, i, r in sorted(unresolved)
        ],
        query_vocabulary=vocabulary,
    )
    return GoldFile(
        gold_version=GOLD_VERSION,
        dataset="npd",
        sources=[SourceRef(artefact=a.id, sha256=a.sha256) for a in entry.artefacts],
        tracks={"schema": track},
    )
