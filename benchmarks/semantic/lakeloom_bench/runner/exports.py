"""Pull every deliverable and stage report of a run (FR-BEN-15).

Raw outputs are stored under ``<run>/exports/`` exactly as Lakeloom returned them (text
content for documents; structured content as JSON for reports), next to ``index.json``,
which lists each file with the tool and arguments that produced it. ``export_model``
returns a large model in pieces; they are concatenated (``meta.pieces`` counts them).
Scoring reads only these files (``replay`` mode re-scores them without calling Lakeloom).
"""

import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lakeloom_bench.runner.mcp_client import LakeloomClient, ToolError

__all__ = ["ExportSpec", "pull_exports", "stage_reports"]


@dataclass(frozen=True)
class ExportSpec:
    filename: str
    tool: str
    args: Callable[[str, str], dict[str, Any]]  # (model, scan_id) -> arguments
    body: str = "text"  # "text": the document; "json": the structured content


def _m(fmt: str) -> Callable[[str, str], dict[str, Any]]:
    return lambda model, _scan: {"model": model, "format": fmt}


def _ms(fmt: str) -> Callable[[str, str], dict[str, Any]]:
    return lambda model, scan: {"model": model, "scan_id": scan, "format": fmt}


DOCUMENTS: tuple[ExportSpec, ...] = (
    ExportSpec("glossary.csv", "export_glossary", _m("csv")),
    ExportSpec("glossary.md", "export_glossary", _m("markdown")),
    ExportSpec("data-dictionary.csv", "export_data_dictionary", _ms("csv")),
    ExportSpec("data-dictionary.md", "export_data_dictionary", _ms("markdown")),
    ExportSpec("map.json", "export_map", _ms("json"), body="json"),
    ExportSpec("map.md", "export_map", _ms("markdown")),
    ExportSpec("taxonomy.csv", "export_taxonomy", _m("csv")),
    ExportSpec("taxonomy.md", "export_taxonomy", _m("markdown")),
    ExportSpec("synonyms.csv", "export_synonyms", _m("csv")),
    ExportSpec("synonyms.txt", "export_synonyms", _m("solr")),
    ExportSpec("model.ttl", "export_model", _m("turtle")),
    ExportSpec("model.skos.ttl", "export_model", _m("skos")),
    ExportSpec("model.jsonld", "export_model", _m("jsonld")),
    ExportSpec("model.owl", "export_model", _m("rdfxml")),
)


def stage_reports(model: str, scan: str) -> tuple[ExportSpec, ...]:
    del model, scan
    m = lambda model, _scan: {"model": model}  # noqa: E731
    return (
        ExportSpec(
            "report.build_map.json",
            "build_map",
            lambda mo, sc: {"model": mo, "scan_id": sc},
            "json",
        ),
        ExportSpec(
            "report.validate_map.json",
            "validate_map",
            lambda mo, sc: {"model": mo, "scan_id": sc},
            "json",
        ),
        ExportSpec("report.get_model_stats.json", "get_model_stats", m, "json"),
        ExportSpec("report.get_annotation_stats.json", "get_annotation_stats", m, "json"),
        ExportSpec(
            "report.assess_realization_coverage.json", "assess_realization_coverage", m, "json"
        ),
        ExportSpec("report.validate_thesaurus.json", "validate_thesaurus", m, "json"),
        ExportSpec("report.validate_model.json", "validate_model", m, "json"),
        ExportSpec("report.get_next_steps.json", "get_next_steps", m, "json"),
    )


async def pull_exports(
    client: LakeloomClient, model: str, scan_id: str, folder: Path
) -> list[dict[str, Any]]:
    """Write every document and report to ``folder``; return the index entries."""
    folder.mkdir(parents=True, exist_ok=True)
    index: list[dict[str, Any]] = []
    for spec in (*DOCUMENTS, *stage_reports(model, scan_id)):
        args = spec.args(model, scan_id)
        entry: dict[str, Any] = {"file": spec.filename, "tool": spec.tool, "args": args}
        try:
            content, text = await client.call_raw(spec.tool, args)
        except ToolError as exc:
            entry["error"] = {"code": exc.code, "message": exc.message}
            index.append(entry)
            continue
        if spec.body == "json":
            payload = content.get("content") if spec.tool == "export_map" else content
            if isinstance(payload, str):
                payload = json.loads(payload)
            data = json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        else:
            data, pieces = text, 1
            # export_model comes in pieces on a large model: follow next_offset.
            while spec.tool == "export_model" and content.get("next_offset") is not None:
                content, text = await client.call_raw(
                    spec.tool, {**args, "offset": content["next_offset"]}
                )
                data += text
                pieces += 1
            meta = {k: v for k, v in content.items() if k not in ("content", "offset")}
            if spec.tool == "export_model":
                meta["pieces"] = pieces
            entry["meta"] = meta
        (folder / spec.filename).write_text(data, encoding="utf-8")
        index.append(entry)
    shapes = await client.read_resource(f"lakeloom://models/{model}/shapes.ttl")
    (folder / "shapes.ttl").write_text(shapes, encoding="utf-8")
    index.append(
        {
            "file": "shapes.ttl",
            "tool": "resource",
            "args": {"uri": f"lakeloom://models/{model}/shapes.ttl"},
        }
    )
    (folder / "index.json").write_text(
        json.dumps(index, indent=1, sort_keys=True) + "\n", encoding="utf-8"
    )
    return index
