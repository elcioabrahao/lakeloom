"""SHACL check of stage 5 (spec §7): do Lakeloom's shapes parse, and does sample lake data
conform to them?

Data validation needs to know which table a class describes. That comes from the run's
realizations (table-level entries of the MAP): for each realized table, up to ``rows`` rows
(first rows of the Delta table, so the sample is stable) become instances of the
realizing concept. Each column whose name equals the label of a datatype property of that
concept becomes a literal of the property's datatype. The pass rate is the share of
instances without a violation. Without any realized table the rate is ``None`` and the
reason is stated.
"""

from pathlib import Path
from typing import Any

from deltalake import DeltaTable
from pyshacl import validate  # pyright: ignore[reportUnknownVariableType]
from rdflib import RDF, SH, Graph, Literal, URIRef

from lakeloom_bench.score.predict import Prediction

__all__ = ["shacl_check"]


def shacl_check(
    exports: Path, pred: Prediction, lake_table: Path | None, *, rows: int = 20
) -> dict[str, Any]:
    """``lake_table``: ``<lake>/<catalog>/<schema>`` of the run; None skips data validation."""
    shapes = Graph()
    try:
        shapes.parse(exports / "shapes.ttl", format="turtle")
        parses = True
    except Exception:  # any parser failure means "does not parse"
        parses = False
    out: dict[str, Any] = {
        "shapes_parse": parses,
        "node_shapes": len(set(shapes.subjects(RDF.type, SH.NodeShape))),
        "data_pass_rate": None,
        "instances": 0,
        "realized_tables": 0,
    }
    realized = {pm.table: pm.concept for pm in pred.mappings if pm.column is None}
    out["realized_tables"] = len(realized)
    if not parses or not realized or lake_table is None or not pred.base:
        out["reason"] = (
            "shapes do not parse"
            if not parses
            else "no realized table: no lake rows can be mapped to class instances"
            if not realized
            else "no lake available"
        )
        return out
    props: dict[str, dict[str, tuple[str, str | None]]] = {}
    for dp in pred.datatype_properties:
        if dp.domain:
            props.setdefault(dp.domain, {})[dp.label] = (dp.id, dp.datatype)
    data = Graph()
    instances: list[URIRef] = []
    xsd = "http://www.w3.org/2001/XMLSchema#"
    for table, concept in sorted(realized.items()):
        path = lake_table / table
        if not (path / "_delta_log").is_dir():
            continue
        sample = DeltaTable(str(path)).to_pyarrow_table().slice(0, rows).to_pylist()
        for i, row in enumerate(sample):
            node = URIRef(f"urn:lakeloom-bench:{table}:{i}")
            instances.append(node)
            data.add((node, RDF.type, URIRef(pred.base + concept)))
            for column, value in row.items():
                hit = props.get(concept, {}).get(column)
                if hit is None or value is None:
                    continue
                prop_id, datatype = hit
                literal = Literal(value, datatype=URIRef(xsd + datatype) if datatype else None)
                data.add((node, URIRef(pred.base + prop_id), literal))
    out["instances"] = len(instances)
    if not instances:
        out["reason"] = "realized tables have no rows"
        return out
    _conforms, report, _text = validate(data, shacl_graph=shapes, inference="none")
    if not isinstance(report, Graph):
        out["reason"] = "pySHACL returned no results graph"
        return out
    failing = {str(n) for n in report.objects(None, SH.focusNode)}
    out["violating_instances"] = len(failing)
    out["data_pass_rate"] = round(1 - len(failing) / len(instances), 4)
    return out
