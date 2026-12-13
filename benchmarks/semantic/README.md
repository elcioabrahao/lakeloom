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

The benchmark is built in milestones B0 to B6 (spec §12).

- **B0, Foundations:** pins and downloads the datasets and prepares the dev stack.
- **B1, OMOP load and gold:** writes OMOP into the lake at the four metadata levels,
  registers it, and builds its gold.
- **B2, deterministic run and scoring:** runs Lakeloom's own rules over the loaded
  catalogs, then scores and reports the result.

- **B3, NPD:** stages the NPD dump through a throwaway database and loads it at the four
  levels. Builds its gold from the expert ontology and R2RML mappings, and scores the
  query-vocabulary coverage.

- **B4, agent mode:** an LLM agent drives Lakeloom over MCP, with budgets and
  repetitions.

- **B5, findings and regression:** root-cause findings, comparisons, committed
  baselines and a CI job.
- **B6, optional:** an LLM judge for definitions. Ontop query answering and a Synthea
  scale-up are deferred (ADR 0019).

## Quick start

With the bench stack running (see below):

```sh
uv sync --group bench
uv run --group bench lakeloom-bench all --profile quick
```

That fetches, builds the gold, loads OMOP at L0 and L2, runs Lakeloom in deterministic
mode, scores it and writes the report. It takes about a minute after the first download;
the budget is 20 minutes. The report is `.bench-data/runs/<session>/report.md`.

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

## Load a dataset and build its gold

With the bench stack running (next section):

```sh
uv run --group bench lakeloom-bench load omop     # all levels: --levels L0,L1,L2,L3
uv run --group bench lakeloom-bench gold omop
```

**`load`** writes one catalog per level (`omop_l0` … `omop_l3`, schema `cdm`, 35 tables)
under `.bench-data/lake/`. It then registers the tables in Unity Catalog and in
OpenMetadata, under the service `lakeloom_bench`.

- Before writing, a leakage guard checks that no reference-model content reaches the
  metadata. If it finds any, nothing is written.
- Re-running replaces the tables.
- `--no-register` writes the lake without touching the stack.
- `.bench-data/lake/omop-load.json` records row counts and exclusions.

The levels:

| Level | Metadata added (OMOP source) |
| --- | --- |
| L0 | none: names and types only |
| L1 | primary and foreign keys from the CDM specification |
| L2 | table descriptions and column comments from the CDM specification |
| L3 | tags: CDM table category, the concept domain of each concept column, `PII.*` on person-identifying fields |

**NPD** (`load npd`) loads the same way, into `npd_l0` … `npd_l3` with schema
`factpages`:

- The first load stages the PostgreSQL dump through the throwaway `npd-db` container
  (needs Docker; about 20 s) into `.bench-data/staging/npd/`.
- The load report checks that every Delta table has the source's row count.
- NPD has no column documentation that may be used, so L2 equals L1; L3 adds a
  table-group tag.
- `gold npd` needs no database. It reads the ontology and the R2RML mappings, and lists
  the mappings it cannot resolve.

**`gold`** writes `.bench-data/gold/omop.json`, which has two tracks:

- **schema:** CDM tables and fields, their hierarchy, classes and properties;
- **value:** vocabulary concepts, their hierarchy, synonyms and related concepts.

The file validates against `docs/schemas/bench-gold.schema.json`, and two builds are
byte-identical.

## Run, score and report

```sh
uv run --group bench lakeloom-bench run omop --levels L0,L2     # prints a session id
uv run --group bench lakeloom-bench score latest                # or the session id
uv run --group bench lakeloom-bench report latest
uv run --group bench lakeloom-bench clean                       # deletes every bench_* model
```

**`run`** rebuilds the model `bench_omop_<level>` from scratch for each level:

1. scan the level's catalog with column profiles;
2. propose from the scan;
3. approve as the dev reviewer `alice` (the agent never reviews);
4. release the model;
5. export every deliverable.

Everything Lakeloom returned is kept in the session folder under `.bench-data/runs/`.

Large catalogs are proposed and approved in batches of tables, in foreign-key order,
because OpenMetadata takes at most 1000 operations per change set (ADR 0019).

**`score`** reads only those stored files, so it can be repeated at any time and gives
identical results.

### Agent mode

In agent mode an LLM agent builds the model through Lakeloom's MCP tools, starting from
Lakeloom's own `bootstrap_data_product` and `build_ontology` prompts. The dev reviewer
`alice` approves what it submits, as a person would.

The agent runs on the Claude Agent SDK, so any endpoint that speaks the Anthropic Messages
API works:

| Endpoint | How | Cost |
| --- | --- | --- |
| OpenRouter (default) | key in `$OPENROUTER_API_KEY` or `~/.config/lakeloom-bench/openrouter.key` | about US$ 0.2–0.8 per OMOP run with `anthropic/claude-haiku-5.5` |
| LM Studio on this machine | `--agent-base-url http://localhost:1234 --agent-model gemma-4-e4b-it` | free; slower and weaker |
| Anthropic | `--agent-base-url anthropic`, key in `$ANTHROPIC_API_KEY` | Anthropic prices |

```sh
uv run --group bench lakeloom-bench all --profile agent    # OMOP L2, 3 repetitions
uv run --group bench lakeloom-bench run omop --levels L2 --mode agent \
    --agent-model qwen/qwen3.7-flash --max-cost 0.25
```

- **Budgets per repetition:** `--max-cost` (USD, checked against the OpenRouter key's
  usage) and `--timeout-minutes`. A run that hits one stops cleanly and is scored on
  what it built.
- **Isolation:**
  - the agent sees only Lakeloom's tools, through a local proxy that renews its token;
  - it never gets the key to the stack;
  - it runs with an empty private Claude Code configuration, so nothing of yours (memories,
    CLAUDE.md) reaches the model.
- **Records:** the full transcript is `<run>/agent/transcript.jsonl`. A leakage check
  verifies that no reference-model content reached the prompts, and that the reference
  definitions in the transcript came from the lake.
- **Gating:** agent scores are reported but never gate.

### Reading the report

`report.md` opens with one row per run.

- Each stage cell shows **strict / relaxed F1**:
  - *strict* counts terms whose names match exactly after normalisation, or through a
    synonym;
  - *relaxed* also accepts word overlap and terms that describe the same columns.
- `—` means not measurable; `n/a` means the gold has nothing for that stage.
- Below the table come every metric per stage, the release check, timings, MCP calls,
  memory, and notes on how the numbers were produced (automatic approvals, sample policy,
  workarounds).
- `results.json` holds the same numbers for tools. Its schema is
  `docs/schemas/bench-results.schema.json`.
- `<run>/alignment.json` lists which predicted item matched which gold item.

## LLM judge for definitions (optional)

```sh
uv run --group bench lakeloom-bench judge latest     # uses the OpenRouter key; cents per session
```

- **What it rates:** how well each predicted definition conveys the reference one, from
  1 (wrong or placeholder) to 5 (same meaning), with an LLM (default
  `anthropic/claude-haiku-5.5`).
- **Where results go:** a report section labelled "LLM-judged", never the scores or the
  gate.
- **Cost:** ratings are cached, so repeating costs nothing.

## Findings, comparisons and the regression gate

```sh
uv run --group bench lakeloom-bench findings latest               # docs/backlog/bench-findings-<date>.md
uv run --group bench lakeloom-bench compare <old-session> latest  # how every F1 moved
uv run --group bench lakeloom-bench baseline check latest         # exit 1 on a regression
uv run --group bench lakeloom-bench baseline promote <session>    # accept new scores
```

**`findings`** gives every miss and false positive one root cause, by fixed rules:

- causes include `abbreviated_name`, `no_key`, `value_level_semantics`,
  `technical_column_promoted`, `duplicate_concept`, `missing_relation` and `tool_error`;
- it groups them and ranks the groups by how much F1 fixing them would gain;
- each group names the Lakeloom component it points at, a proposed improvement and the
  requirements it touches.

The backlog file is the input for improvement pull requests. It never changes product
code.

**`baseline check`** compares a session with `benchmarks/semantic/baselines/<dataset>.json`:

- the baselines hold scores only, no data;
- the check fails when a deterministic strict F1 drops by more than 0.02, or disappears
  because a run failed;
- agent scores never gate.

**The findings loop** (spec §9):

1. Run the benchmark and `findings`.
2. Fix one group in a normal pull request that cites its finding id.
3. Re-run, then `compare`.
4. `baseline promote` in the same pull request once the new scores are accepted.

`compare` refuses sessions scored with different scorer or gold versions unless you pass
`--force`.

The GitHub Actions workflow `Semantic benchmark` runs the quick profile and the gate on
demand, plus nightly when the repository variable `BENCH_NIGHTLY` is `true`. It uploads
the report.

## Tests

```sh
uv run --group bench pytest benchmarks/semantic/tests                 # unit tests
uv run --group bench pytest -m contract benchmarks/semantic/tests     # live stack (~4 min)
```

## Adding a dataset

Add the dataset to `manifest.yaml` with commit-pinned URLs, checksums and licences, and
record the licence review in ADR 0019. Later milestones will add a `Dataset` protocol
(`datasets/base.py`) for its loader and gold builder.
