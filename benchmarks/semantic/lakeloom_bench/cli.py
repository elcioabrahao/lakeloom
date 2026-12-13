"""``lakeloom-bench``: the semantic benchmark's command line (FR-BEN-28).

B0 provides ``fetch``; B1 adds ``load`` and ``gold``. The other subcommands arrive with
later milestones.
"""

import dataclasses
import json
from pathlib import Path
from typing import Annotated

import typer

from lakeloom_bench.config import BenchSettings, find_repo_root
from lakeloom_bench.datasets import DATASETS, get_dataset
from lakeloom_bench.datasets.base import catalog_name
from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.fetch import FetchError, FetchResult, fetch_dataset
from lakeloom_bench.gold import gold_path
from lakeloom_bench.gold.model import dump_gold
from lakeloom_bench.load.levels import parse_levels
from lakeloom_bench.load.register import om_bot_token, register_catalog
from lakeloom_bench.load.runner import LeakageError, load_level

app = typer.Typer(
    help=(
        "Lakeloom semantic benchmark. Loads public datasets that come with an independent "
        "reference model (OMOP CDM 'GiBleed', NPD FactPages) into the local dev stack, runs "
        "Lakeloom over them and scores what it extracts against that reference. Data lives "
        "in .bench-data/ at the repository root (never committed)."
    ),
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="markdown",
)


@app.callback()
def _root() -> None:
    """Keep ``fetch`` a subcommand while it is the only one (B0); later milestones add more."""


DataDir = Annotated[
    Path | None,
    typer.Option(
        "--data-dir",
        help="Where downloads, the lake and run outputs go. Default: <repo>/.bench-data "
        "(or $LAKELOOM_BENCH_DATA_DIR).",
    ),
]


def _human(size: int) -> str:
    if size < 1 << 20:
        return f"{size / 1024:.1f} KiB"
    return f"{size / (1 << 20):.1f} MiB"


@app.command()
def fetch(
    dataset: Annotated[
        str,
        typer.Argument(help="Dataset to download: 'omop', 'npd', or 'all'."),
    ],
    data_dir: DataDir = None,
) -> None:
    """Download the pinned files a dataset needs and verify their SHA-256 checksums.

    Files already in the cache with the right checksum are kept, so a second run downloads
    nothing. The pins (URL, version, checksum, licence) are in
    benchmarks/semantic/lakeloom_bench/datasets/manifest.yaml. A checksum that differs
    stops the command with an explanation; nothing unverified is left in the cache.
    """
    settings = BenchSettings() if data_dir is None else BenchSettings(data_dir=data_dir)
    manifest = load_manifest()
    names = sorted(manifest.datasets) if dataset == "all" else [dataset]
    if any(name not in manifest.datasets for name in names):
        known = ", ".join([*sorted(manifest.datasets), "all"])
        raise typer.BadParameter(f"unknown dataset {dataset!r}; choose one of: {known}")
    cache = settings.cache_dir

    def show(result: FetchResult) -> None:
        typer.echo(f"  {result.status:<10} {result.artefact.path} ({_human(result.artefact.size)})")

    for name in names:
        entry = manifest.dataset(name)
        typer.echo(f"{name}: {entry.title} -> {cache / name}")
        try:
            results = fetch_dataset(manifest, name, cache, on_result=show)
        except FetchError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(1) from None
        downloaded = sum(r.status == "downloaded" for r in results)
        typer.echo(
            f"{name}: {len(results)} artefacts verified ({downloaded} downloaded); "
            f"licences and versions in {cache / name / 'provenance.json'}"
        )


def _settings(data_dir: Path | None) -> BenchSettings:
    return BenchSettings() if data_dir is None else BenchSettings(data_dir=data_dir)


def _verified_cache(settings: BenchSettings, dataset: str) -> Path:
    """Fetch (a no-op when cached) so every later step reads verified files."""
    if dataset not in DATASETS:
        raise typer.BadParameter(
            f"dataset {dataset!r} cannot be loaded yet; available: {', '.join(DATASETS)}"
        )
    try:
        fetch_dataset(load_manifest(), dataset, settings.cache_dir)
    except FetchError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    return settings.cache_dir


@app.command()
def gold(
    dataset: Annotated[str, typer.Argument(help="Dataset whose gold to build: 'omop'.")],
    data_dir: DataDir = None,
) -> None:
    """Build the reference ("gold") model a dataset is scored against.

    The gold comes from the dataset's independent documentation (for OMOP: the CDM
    specification and the vocabulary tables). It is written to .bench-data/gold/<dataset>.json
    and is deterministic: building it twice gives identical bytes. Lakeloom never sees it.
    """
    settings = _settings(data_dir)
    cache = _verified_cache(settings, dataset)
    built = get_dataset(dataset, cache).build_gold(load_manifest().dataset(dataset))
    target = gold_path(settings.resolved_data_dir(), dataset)
    dump_gold(built, target)
    for name, track in sorted(built.tracks.items()):
        typer.echo(
            f"{dataset} {name}: {len(track.terms)} terms, {len(track.hierarchy)} hierarchy "
            f"edges, {len(track.related)} related, {len(track.classes)} classes, "
            f"{len(track.object_properties)} object / {len(track.datatype_properties)} "
            f"datatype properties, {len(track.mappings)} mappings"
        )
    typer.echo(f"written {target}")


@app.command()
def load(
    dataset: Annotated[str, typer.Argument(help="Dataset to load: 'omop'.")],
    levels: Annotated[
        str,
        typer.Option(
            "--levels",
            help="Comma list of metadata levels. L0: names and types; L1: + keys; "
            "L2: + documentation comments; L3: + tags.",
        ),
    ] = "L0,L1,L2,L3",
    register: Annotated[
        bool,
        typer.Option(
            "--register/--no-register",
            help="Register the tables in Unity Catalog and OpenMetadata (needs the bench "
            "stack running).",
        ),
    ] = True,
    data_dir: DataDir = None,
) -> None:
    """Write a dataset into the local lake, once per metadata level, and register it.

    Each level becomes one catalog (<dataset>_l0 … <dataset>_l3) of Delta tables under
    .bench-data/lake. Re-running replaces the tables. Before anything is written, a leakage
    guard checks that no reference-model content reaches the metadata (FR-BEN-07). With
    --register (the default) the tables are registered in Unity Catalog OSS and in
    OpenMetadata (service lakeloom_bench); start the stack with the bench overlay first
    (see benchmarks/semantic/README.md).
    """
    settings = _settings(data_dir)
    try:
        wanted = parse_levels(levels)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    cache = _verified_cache(settings, dataset)
    ds = get_dataset(dataset, cache)
    reference = ds.build_gold(load_manifest().dataset(dataset))
    lake = settings.lake_dir
    token = om_bot_token(find_repo_root()) if register else None
    reports: list[dict[str, object]] = []
    for level in wanted:
        catalog = catalog_name(dataset, level.value)
        typer.echo(f"{catalog}: writing {len(ds.tables())} tables")
        try:
            report = load_level(ds, level, lake, reference)
        except LeakageError as exc:
            typer.echo(f"error: {exc}", err=True)
            raise typer.Exit(1) from None
        typer.echo(
            f"{catalog}: {sum(report.rows.values())} rows, {report.foreign_keys} foreign keys, "
            f"{report.described_tables} table descriptions, {report.commented_columns} "
            f"column comments, {report.tagged_columns} tagged columns"
        )
        if register:
            register_catalog(
                lake,
                catalog,
                ds.schema,
                ds.tables(),
                uc_url=settings.uc_url,
                om_url=settings.om_url,
                om_token=token,
            )
            typer.echo(f"{catalog}: registered in Unity Catalog and OpenMetadata")
        reports.append(dataclasses.asdict(report))
    target = lake / f"{dataset}-load.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"dataset": dataset, "levels": reports, "notes": ds.notes()}, indent=2) + "\n",
        encoding="utf-8",
    )
    typer.echo(f"load report: {target}")


def main() -> None:
    app()


if __name__ == "__main__":
    main()
