# Lakeloom semantic benchmark (OMOP + NPD)

This benchmark measures **how much of a known reference model Lakeloom recovers from a
lake**, stage by stage of the Ontology Pipeline: glossary, metadata profile (MAP), taxonomy,
thesaurus, ontology and knowledge graph. Two public datasets each come with an independent
"gold" model:

| Dataset | What is in the lake | What Lakeloom is scored against |
| --- | --- | --- |
| **OMOP CDM v5.3, Eunomia GiBleed** (OHDSI) | Synthetic patient records and the vocabulary tables | The official CDM table and field specification, and the vocabulary hierarchy and synonyms |
| **NPD Benchmark v1.10.1** (Ontop) | The Norwegian Petroleum Directorate's FactPages tables | The expert NPD OWL ontology and R2RML mappings |

The datasets are loaded at four metadata levels: L0 names and types only, L1 adding keys,
L2 adding documentation comments, and L3 adding tags. That shows how much the quality
depends on what the lake documents. Lakeloom never sees the gold models.

- Requirements: [`docs/superpowers/specs/2026-12-13-semantic-benchmark-omop-npd.md`](../../docs/superpowers/specs/2026-12-13-semantic-benchmark-omop-npd.md)
- Design decisions, dataset versions and licences: [ADR 0019](../../docs/decisions/0019-semantic-benchmark.md)

## Status

The benchmark is built in milestones B0 to B6 (spec §12). **B0, Foundations, is done**: it
pins the datasets and downloads them, and it prepares the dev stack. `load`, `gold`, `run`,
`score`, `report`, `findings`, `compare` and `baseline` come with B1 to B5.

## Set up

From the repository root:

```sh
uv sync --group bench                  # installs lakeloom-bench and its dependencies
uv run --group bench lakeloom-bench --help
```

Always pass `--group bench` to `uv run`. A plain `uv run` re-syncs the default groups and
removes the benchmark packages.

On macOS, if a command fails with `No module named 'lakeloom_bench'` or `'lakeloom'`, run
`chflags -R nohidden .venv`. macOS can mark the editable install's `.pth` file as hidden, and
Python then skips it (see `CONTRIBUTING.md`).

## Download the datasets

```sh
uv run --group bench lakeloom-bench fetch omop    # ~7 MB
uv run --group bench lakeloom-bench fetch npd     # ~40 MB
uv run --group bench lakeloom-bench fetch all
```

- Files go to `.bench-data/cache/` at the repository root. Git ignores this folder, so
  nothing downloaded is ever committed.
- Every file is pinned by URL (at a fixed commit) and SHA-256 in
  [`lakeloom_bench/datasets/manifest.yaml`](lakeloom_bench/datasets/manifest.yaml). A file
  already present with the right checksum is not downloaded again.
- A checksum that differs stops the command with both hashes and what to do next.
- `.bench-data/cache/<dataset>/provenance.json` lists each file's source, version and
  licence.

Use `--data-dir` or `LAKELOOM_BENCH_DATA_DIR` to keep the data elsewhere.

## The bench stack

The benchmark runs against the normal dev stack plus an overlay. From `deploy/compose/`:

```sh
mkdir -p ../../.bench-data/lake        # first, or Docker creates it owned by root
docker compose -f docker-compose.yml -f docker-compose.bench.yml --profile bench up -d --wait
```

The overlay changes three things:

- It mounts `.bench-data/lake` read-only at `/bench-lake` into Unity Catalog and Lakeloom.
- It gives Lakeloom `lakeloom-sources.bench.yaml`. That file holds every fixture source, so
  the contract tests still pass, plus `bench_omop_uc` and `bench_npd_uc`.
- It turns on profile samples. Lakeloom has only a stack-wide switch; values of `PII.*`
  columns are still withheld.

The overlay also defines `npd-db`, a throwaway PostgreSQL used only while the NPD dump is
loaded (B3). It is never started by `up`.

The benchmark adds no long-running service, so the dev stack's 8 GB memory guidance still
holds.

## Tests

```sh
uv run --group bench pytest benchmarks/semantic/tests
```

## Adding a dataset

Add the dataset to `manifest.yaml` with commit-pinned URLs, checksums and licences, and
record the licence review in ADR 0019. Later milestones will add a `Dataset` protocol
(`datasets/base.py`) for its loader and gold builder.
