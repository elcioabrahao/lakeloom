"""``lakeloom-bench``: the semantic benchmark's command line (FR-BEN-28).

B0 provides ``fetch``; B1 ``load`` and ``gold``; B2 ``run``, ``score``, ``report``, ``all`` and
``clean``; B4 agent mode; B5 ``findings``, ``compare`` and ``baseline``.
"""

import asyncio
import dataclasses
import json
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Any, cast

import typer

from lakeloom_bench.config import BenchSettings, find_repo_root
from lakeloom_bench.datasets import DATASETS, get_dataset, staging_dir
from lakeloom_bench.datasets.base import catalog_name
from lakeloom_bench.datasets.manifest import load_manifest
from lakeloom_bench.fetch import FetchError, FetchResult, fetch_dataset
from lakeloom_bench.gold import gold_path
from lakeloom_bench.gold.model import dump_gold
from lakeloom_bench.load.levels import Level, parse_levels
from lakeloom_bench.load.register import om_bot_token, register_catalog
from lakeloom_bench.load.runner import LeakageError, load_level
from lakeloom_bench.profiles import AgentSettings, Mode, load_profile
from lakeloom_bench.report.baseline import (
    BASELINES_DIR,
    Delta,
    VersionMismatchError,
    baseline_from_results,
)
from lakeloom_bench.report.baseline import check as check_baseline
from lakeloom_bench.report.baseline import compare as compare_results
from lakeloom_bench.report.findings import (
    Finding,
    group_findings,
    render_findings,
    session_findings,
)
from lakeloom_bench.report.render import render_report
from lakeloom_bench.report.results import ResultsFile, dump_results
from lakeloom_bench.runner.agent import AgentConfig, openrouter_usage
from lakeloom_bench.runner.cleanup import delete_model, list_bench_models
from lakeloom_bench.runner.mcp_client import LakeloomClient, TokenSource
from lakeloom_bench.runner.session import PlannedRun, SurfaceError, run_session
from lakeloom_bench.score.judge import JudgeConfig, judge_session
from lakeloom_bench.score.scorer import load_gold, score_session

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
    dataset: Annotated[str, typer.Argument(help="Dataset whose gold to build: 'omop' or 'npd'.")],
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
    dataset: Annotated[str, typer.Argument(help="Dataset to load: 'omop' or 'npd'.")],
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
    if dataset == "npd" and not (staging_dir(cache, "npd") / "schema.json").exists():
        from lakeloom_bench.datasets.npd import stage

        typer.echo("npd: staging the dump through the throwaway npd-db container")
        stage(cache, staging_dir(cache, "npd"), find_repo_root(), progress=typer.echo)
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
        entry = dataclasses.asdict(report)
        source_rows = getattr(ds, "source_rows", None)
        if callable(source_rows):
            expected = cast("dict[str, int]", source_rows())
            mismatched = {
                t: (expected[t], n) for t, n in report.rows.items() if expected.get(t) != n
            }
            entry["row_counts_match_source"] = not mismatched
            entry["row_count_mismatches"] = mismatched
            typer.echo(
                f"{catalog}: row counts "
                + ("match the source" if not mismatched else f"DIFFER: {mismatched}")
            )
        reports.append(entry)
    target = lake / f"{dataset}-load.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps({"dataset": dataset, "levels": reports, "notes": ds.notes()}, indent=2) + "\n",
        encoding="utf-8",
    )
    typer.echo(f"load report: {target}")


def _session_dir(settings: BenchSettings, session: str) -> Path:
    folder = settings.runs_dir / session
    if session == "latest":
        found = sorted(p for p in settings.runs_dir.glob("*") if (p / "session.json").exists())
        if not found:
            raise typer.BadParameter(f"no sessions in {settings.runs_dir}")
        folder = found[-1]
    if not (folder / "session.json").exists():
        raise typer.BadParameter(f"no session {session!r} in {settings.runs_dir}")
    return folder


def _do_run(
    settings: BenchSettings,
    planned: list[PlannedRun],
    profile: str | None,
    agent: AgentConfig | None = None,
) -> Path:
    try:
        return asyncio.run(
            run_session(
                planned,
                runs_dir=settings.runs_dir,
                repo=find_repo_root(),
                lakeloom_url=settings.lakeloom_url,
                token_url=settings.token_url,
                om_url=settings.om_url,
                profile=profile,
                data_dir=settings.resolved_data_dir(),
                agent=agent,
                progress=typer.echo,
            )
        )
    except (SurfaceError, RuntimeError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None


def _do_score(settings: BenchSettings, folder: Path) -> ResultsFile:
    results = score_session(folder, settings.resolved_data_dir())
    dump_results(results, folder / "results.json")
    return results


def _do_report(folder: Path, results: ResultsFile) -> Path:
    metadata = json.loads((folder / "session.json").read_text(encoding="utf-8"))["metadata"]
    judged = folder / "judge.json"
    judge = json.loads(judged.read_text(encoding="utf-8")) if judged.exists() else None
    target = folder / "report.md"
    target.write_text(render_report(results, metadata, judge), encoding="utf-8")
    return target


@app.command()
def run(
    dataset: Annotated[str, typer.Argument(help="Dataset to run on: 'omop'.")],
    levels: Annotated[str, typer.Option("--levels", help="Comma list of levels.")] = "L2",
    mode: Annotated[
        str,
        typer.Option(
            "--mode",
            help="'deterministic' (Lakeloom's rules, no LLM) or 'agent' (an LLM agent drives "
            "Lakeloom over MCP).",
        ),
    ] = "deterministic",
    repetitions: Annotated[int, typer.Option("--repetitions", min=1)] = 1,
    agent_model: Annotated[
        str | None,
        typer.Option("--agent-model", help="Model id, e.g. anthropic/claude-haiku-5.5."),
    ] = None,
    agent_base_url: Annotated[
        str | None,
        typer.Option(
            "--agent-base-url",
            help="Anthropic-compatible endpoint: https://openrouter.ai/api (default), "
            "http://localhost:1234 (LM Studio), or 'anthropic' for Anthropic's API.",
        ),
    ] = None,
    agent_key_file: Annotated[
        Path | None, typer.Option("--agent-key-file", help="File holding the API key.")
    ] = None,
    max_turns: Annotated[int | None, typer.Option("--max-turns", min=1)] = None,
    timeout_minutes: Annotated[float | None, typer.Option("--timeout-minutes")] = None,
    max_cost: Annotated[
        float | None, typer.Option("--max-cost", help="USD per repetition.")
    ] = None,
    data_dir: DataDir = None,
) -> None:
    """Run Lakeloom over loaded catalogs and keep everything it produces.

    For each level, the run deletes the model bench_<dataset>_<level> left by earlier runs,
    builds it again from a scan of the level's catalog, approves the proposals as the dev
    reviewer, releases it and exports every deliverable into a new session folder under
    .bench-data/runs/. Needs the bench stack and `load` first. Prints the session id for
    `score` and `report`.
    """
    settings = _settings(data_dir)
    try:
        wanted = parse_levels(levels)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    if mode not in ("deterministic", "agent"):
        raise typer.BadParameter("mode must be 'deterministic' or 'agent'")
    chosen: Mode = "deterministic" if mode == "deterministic" else "agent"
    planned = [
        PlannedRun(dataset, level, chosen, rep)
        for level in wanted
        for rep in range(1, repetitions + 1)
    ]
    agent: AgentConfig | None = None
    if chosen == "agent":
        updates: dict[str, object] = {
            k: v
            for k, v in {
                "model": agent_model,
                "key_file": str(agent_key_file) if agent_key_file else None,
                "max_turns": max_turns,
                "timeout_minutes": timeout_minutes,
                "max_cost_usd": max_cost,
            }.items()
            if v is not None
        }
        if agent_base_url == "anthropic":
            updates.update(base_url=None, key_env="ANTHROPIC_API_KEY", key_file=None)
        elif agent_base_url is not None:
            updates["base_url"] = agent_base_url
        agent = AgentSettings().model_copy(update=updates).config()
    folder = _do_run(settings, planned, None, agent)
    typer.echo(f"session {folder.name}: {folder}")


@app.command()
def score(
    session: Annotated[str, typer.Argument(help="Session id, or 'latest'.")],
    data_dir: DataDir = None,
) -> None:
    """Score a session's stored exports against the gold (results.json).

    Reads only stored files: scoring twice gives identical results, and old sessions can be
    re-scored without Lakeloom (the spec's `replay` mode).
    """
    settings = _settings(data_dir)
    folder = _session_dir(settings, session)
    results = _do_score(settings, folder)
    typer.echo(f"scored {len(results.runs)} runs: {folder / 'results.json'}")


@app.command()
def report(
    session: Annotated[str, typer.Argument(help="Session id, or 'latest'.")],
    data_dir: DataDir = None,
) -> None:
    """Render report.md from a scored session (runs `score` first if needed)."""
    settings = _settings(data_dir)
    folder = _session_dir(settings, session)
    path = folder / "results.json"
    results = (
        ResultsFile.model_validate_json(path.read_text(encoding="utf-8"))
        if path.exists()
        else _do_score(settings, folder)
    )
    typer.echo(f"report: {_do_report(folder, results)}")


@app.command(name="all")
def all_(
    profile: Annotated[
        str, typer.Option("--profile", help="'quick', 'agent' or 'full'.")
    ] = "quick",
    data_dir: DataDir = None,
) -> None:
    """Do everything a profile asks: fetch, gold, load, run, score and report.

    `quick` is OMOP at L0 and L2 in deterministic mode (under 20 minutes on a laptop after
    the first download). `agent` is OMOP L2 in agent mode, three repetitions (needs an
    OpenRouter key). `full` is both datasets, all levels, both modes. Needs the bench stack
    running; see benchmarks/semantic/README.md.
    """
    settings = _settings(data_dir)
    try:
        plan = load_profile(profile)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from None
    started = time.monotonic()
    planned: list[PlannedRun] = []
    for dataset, spec in plan.datasets.items():
        if dataset not in DATASETS:
            typer.echo(f"skipping {dataset}: no loader yet")
            continue
        levels = ",".join(level.value for level in spec.levels)
        fetch(dataset, data_dir)
        gold(dataset, data_dir)
        load(dataset, levels, True, data_dir)
        for mode in plan.modes:
            for level in spec.levels:
                for rep in range(1, plan.repetitions.get(mode, 1) + 1):
                    planned.append(PlannedRun(dataset, Level(level), mode, rep))
    agent = plan.agent.config() if "agent" in plan.modes else None
    folder = _do_run(settings, planned, plan.name, agent)
    results = _do_score(settings, folder)
    path = _do_report(folder, results)
    minutes = (time.monotonic() - started) / 60
    typer.echo(f"session {folder.name} done in {minutes:.1f} min; report: {path}")


@app.command()
def clean(
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask for confirmation.")] = False,
    data_dir: DataDir = None,
) -> None:
    """Delete every bench model (bench_*) from Lakeloom and OpenMetadata.

    Fixture models and contract-test state are never touched. The lake, gold and session
    folders under .bench-data/ stay; delete that folder to remove them.
    """
    settings = _settings(data_dir)
    client = LakeloomClient(settings.lakeloom_url, TokenSource(settings.token_url))
    models = list_bench_models(settings.om_url, client.tokens.get("om_admin"))
    if not models:
        typer.echo("no bench models")
        return
    typer.echo("bench models: " + ", ".join(models))
    if not yes and not typer.confirm("delete them?"):
        raise typer.Exit(1)
    for slug in models:
        counts = asyncio.run(delete_model(client, settings.om_url, slug))
        typer.echo(f"deleted {slug}: {counts}")


def _results(settings: BenchSettings, session: str) -> tuple[Path, dict[str, object]]:
    folder = _session_dir(settings, session)
    path = folder / "results.json"
    if not path.exists():
        _do_score(settings, folder)
    return folder, json.loads(path.read_text(encoding="utf-8"))


@app.command()
def findings(
    sessions: Annotated[list[str], typer.Argument(help="One or more session ids, or 'latest'.")],
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print the backlog file instead of writing it.")
    ] = False,
    top: Annotated[int, typer.Option("--top", min=1, help="Groups to detail.")] = 15,
    data_dir: DataDir = None,
) -> None:
    """Classify every miss and false positive by root cause.

    Groups them (cause, stage, track), ranks the groups by how much F1 fixing them would
    gain, and names the Lakeloom component each points at. With several sessions (e.g. the
    deterministic runs of both datasets and an agent session) the findings are merged.
    Writes docs/backlog/bench-findings-<date>.md, the input for improvement pull requests,
    and findings.json in each session. It never edits product code.
    """
    settings = _settings(data_dir)
    found: list[Finding] = []
    merged: dict[str, Any] = {"runs": []}
    names: list[str] = []
    for session in sessions:
        folder, results = _results(settings, session)
        names.append(folder.name)
        run_findings, groups = session_findings(folder, settings.resolved_data_dir())
        found += run_findings
        merged["runs"] += cast("list[Any]", results.get("runs") or [])
        (folder / "findings.json").write_text(
            json.dumps(
                {
                    "groups": [
                        {k: v for k, v in dataclasses.asdict(g).items() if k != "examples"}
                        for g in groups
                    ],
                    "findings": [dataclasses.asdict(f) for f in run_findings],
                },
                indent=1,
                sort_keys=True,
            )
            + "\n",
            encoding="utf-8",
        )
    groups = group_findings(found, merged)
    text = render_findings(groups, ", ".join(names), top=top)
    if dry_run:
        typer.echo(text)
        return
    target = find_repo_root() / "docs" / "backlog" / f"bench-findings-{date.today().isoformat()}.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    typer.echo(f"{len(found)} findings in {len(groups)} groups: {target}")


def _print_deltas(deltas: list[Delta], only_changes: bool = True) -> None:
    for d in deltas:
        if only_changes and (d.change is None or abs(d.change) < 0.0005):
            continue
        dataset, level, mode, track, metric = d.key
        typer.echo(
            f"  {dataset} {level} {mode} {track} {metric}: "
            f"{d.before} -> {d.after} ({'+' if (d.change or 0) >= 0 else ''}{d.change})"
        )


@app.command()
def compare(
    before: Annotated[str, typer.Argument(help="Earlier session id.")],
    after: Annotated[str, typer.Argument(help="Later session id, or 'latest'.")],
    force: Annotated[
        bool, typer.Option("--force", help="Compare across scorer or gold versions.")
    ] = False,
    data_dir: DataDir = None,
) -> None:
    """Show how every F1 changed between two sessions (spec §9 findings loop)."""
    settings = _settings(data_dir)
    _, a = _results(settings, before)
    _, b = _results(settings, after)
    try:
        deltas, notes = compare_results(a, b, force=force)
    except VersionMismatchError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    for note in notes:
        typer.echo(note)
    changed = [d for d in deltas if d.change is not None and abs(d.change) >= 0.0005]
    typer.echo(f"{len(deltas)} shared scores, {len(changed)} changed:")
    _print_deltas(deltas)


baseline_app = typer.Typer(
    help="Committed regression baselines (scores only) and the gate (FR-BEN-29).",
    no_args_is_help=True,
)
app.add_typer(baseline_app, name="baseline")


@baseline_app.command("promote")
def baseline_promote(
    session: Annotated[str, typer.Argument(help="Session id, or 'latest'.")],
    data_dir: DataDir = None,
) -> None:
    """Make a session's deterministic scores the committed baselines.

    Writes benchmarks/semantic/baselines/<dataset>.json for every dataset in the session
    (scores only, no data). Commit them in the pull request that changed the scores.
    """
    settings = _settings(data_dir)
    _, results = _results(settings, session)
    BASELINES_DIR.mkdir(parents=True, exist_ok=True)
    for dataset in sorted(cast("dict[str, str]", results.get("gold_versions") or {})):
        baseline = baseline_from_results(results, dataset)
        if not baseline["levels"]:
            continue
        path = BASELINES_DIR / f"{dataset}.json"
        path.write_text(json.dumps(baseline, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        typer.echo(f"{dataset}: baseline for levels {sorted(baseline['levels'])}: {path}")


@baseline_app.command("check")
def baseline_check(
    session: Annotated[str, typer.Argument(help="Session id, or 'latest'.")],
    tolerance: Annotated[
        float, typer.Option("--tolerance", help="Largest allowed strict-F1 drop.")
    ] = 0.02,
    force: Annotated[bool, typer.Option("--force")] = False,
    data_dir: DataDir = None,
) -> None:
    """Fail (exit 1) when a deterministic strict F1 dropped below the baseline.

    Only deterministic runs gate; agent scores are reported elsewhere and never gate. A
    level the session did not run is not checked.
    """
    settings = _settings(data_dir)
    _, results = _results(settings, session)
    try:
        regressions, deltas, notes = check_baseline(results, tolerance=tolerance, force=force)
    except VersionMismatchError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(2) from None
    for note in notes:
        typer.echo(note)
    if regressions:
        typer.echo(
            f"REGRESSION: {len(regressions)} strict F1 scores dropped by more than {tolerance}:"
        )
        _print_deltas(regressions, only_changes=False)
        raise typer.Exit(1)
    typer.echo(f"baseline check passed ({len(deltas)} scores compared, tolerance {tolerance})")


@app.command()
def judge(
    session: Annotated[str, typer.Argument(help="Session id, or 'latest'.")],
    model: Annotated[
        str, typer.Option("--model", help="Judge model on OpenRouter.")
    ] = "anthropic/claude-haiku-5.5",
    max_pairs: Annotated[int, typer.Option("--max-pairs", min=1, help="Per run.")] = 200,
    max_cost: Annotated[float, typer.Option("--max-cost", help="USD for the session.")] = 0.25,
    data_dir: DataDir = None,
) -> None:
    """Rate predicted definitions against the gold's with an LLM (optional, FR-BEN-23).

    For each aligned term pair where both have a definition, the judge model rates the
    match from 1 (wrong or placeholder) to 5 (same meaning). Results go to judge.json and a
    report section labelled "LLM-judged"; they never enter results.json or the regression
    gate. Ratings are cached, so repeating costs nothing. Uses the OpenRouter key.
    """
    settings = _settings(data_dir)
    folder, _ = _results(settings, session)
    agent = AgentSettings().config()
    try:
        key = agent.key()
    except RuntimeError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    data = settings.resolved_data_dir()
    result = asyncio.run(
        judge_session(
            folder,
            lambda dataset: load_gold(data, dataset),
            JudgeConfig(model=model, key=key, max_pairs=max_pairs, max_cost_usd=max_cost),
            data / "judge-cache.json",
            usage=lambda: openrouter_usage(key),
        )
    )
    for name, run in result["runs"].items():
        typer.echo(f"{name}: {run['pairs']} pairs, mean {run['mean_score']} {run['counts']}")
    typer.echo(
        f"cost about {result['cost_usd_approx']} USD; "
        f"report: {_do_report(folder, _load_results(folder))}"
    )


def _load_results(folder: Path) -> ResultsFile:
    return ResultsFile.model_validate_json((folder / "results.json").read_text(encoding="utf-8"))


def main() -> None:
    app()


if __name__ == "__main__":
    main()
