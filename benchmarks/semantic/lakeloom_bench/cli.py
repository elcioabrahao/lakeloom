"""``lakeloom-bench``: the semantic benchmark's command line (FR-BEN-28).

Milestone B0 provides ``fetch``; the other subcommands arrive with later milestones.
"""

from pathlib import Path
from typing import Annotated

import typer

from lakeloom_bench.config import BenchSettings
from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.fetch import FetchError, FetchResult, fetch_dataset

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


def main() -> None:
    app()


if __name__ == "__main__":
    main()
