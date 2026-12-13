"""Leakage guard (FR-BEN-07)."""

from dataclasses import replace
from pathlib import Path

import pyarrow as pa
import pytest

from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.datasets.omop import OmopDataset
from lakeloom_bench.leakage import check_leakage, gold_labels
from lakeloom_bench.load.levels import Level, apply_level
from lakeloom_bench.load.runner import LeakageError, load_level


def _setup(cache: Path):
    dataset = OmopDataset(cache)
    gold = dataset.build_gold(load_manifest().dataset("omop"))
    return dataset, gold


@pytest.mark.parametrize("level", list(Level))
def test_fr_ben_07_no_gold_leakage(omop_cache: Path, level: Level) -> None:
    dataset, gold = _setup(omop_cache)
    tables = [apply_level(doc, level) for doc in dataset.table_docs()]
    assert check_leakage(level, tables, gold, dataset.allowed()) == []


def test_fr_ben_07_gold_label_in_l1_metadata_is_caught(omop_cache: Path) -> None:
    dataset, gold = _setup(omop_cache)
    assert "Inpatient Visit" in gold_labels(gold)
    table = apply_level(dataset.table_docs()[0], Level.L1)
    leaked = replace(table, description="All about Inpatient Visit")
    violations = check_leakage(Level.L1, [leaked], gold, dataset.allowed())
    reasons = {v.reason for v in violations}
    assert "contains gold label 'Inpatient Visit' at L1" in reasons
    assert "not traceable to the documented sources" in reasons


def test_fr_ben_07_untraceable_comment_or_tag_is_caught(omop_cache: Path) -> None:
    dataset, gold = _setup(omop_cache)
    table = apply_level(dataset.table_docs()[0], Level.L3)
    fields = [
        pa.field(
            f.name, f.type, metadata={"comment": "written by hand", "lakeloom.tags": "Made.Up"}
        )
        if i == 0
        else f
        for i, f in enumerate(table.schema)
    ]
    tampered = replace(table, schema=pa.schema(fields))
    wheres = {v.where for v in check_leakage(Level.L3, [tampered], gold, dataset.allowed())}
    assert wheres == {"column person_id comment", "column person_id tag"}


def test_fr_ben_07_loader_refuses_to_write_on_leakage(omop_cache: Path, tmp_path: Path) -> None:
    _, gold = _setup(omop_cache)

    class Leaky(OmopDataset):
        def table_docs(self):  # type: ignore[override]
            docs = super().table_docs()
            return [replace(docs[0], description="Inpatient Visit"), *docs[1:]]

    with pytest.raises(LeakageError, match="FR-BEN-07"):
        load_level(Leaky(omop_cache), Level.L2, tmp_path / "lake", gold)
    assert not (tmp_path / "lake").exists()


def test_fr_ben_04_load_level_writes_every_table(omop_cache: Path, tmp_path: Path) -> None:
    dataset, gold = _setup(omop_cache)
    report = load_level(dataset, Level.L3, tmp_path / "lake", gold)
    assert report.catalog == "omop_l3"
    assert report.rows["person"] == 2 and report.rows["location"] == 0
    assert report.described_tables == len(dataset.tables())
    assert report.tagged_columns > 0
    assert (tmp_path / "lake" / "omop_l3" / "cdm" / "concept_ancestor" / "_delta_log").is_dir()
