# Lakeloom Semantic Benchmark (OMOP + NPD) — Requirements Specification

> **Audience:** Claude Code (and human contributors) implementing and running the benchmark inside the Lakeloom repository.
> **Status:** v0.1 draft, 2026-12-13. Owner: Elcio Abrahão.
> **Parent document:** [`REQUIREMENTS.md`](../../../REQUIREMENTS.md). Requirement IDs in this file use the prefixes `FR-BEN-…` and `NFR-BEN-…`.
> **Licence:** benchmark code is Apache-2.0 like the rest of the project. Third-party datasets keep their own licences and are never committed (NFR-BEN-05).

---

## 0. How to use this document (instructions for Claude Code)

1. Read the whole document before writing code. Section 12 (milestones) defines the build order; do not jump ahead.
2. Keywords **MUST / SHOULD / MAY** follow RFC 2119. Reference requirement IDs in commit messages, docstrings and test names (e.g. `test_fr_ben_07_no_gold_leakage`).
3. **Verify every external artefact before coding against it.** URLs, release tags, file names and table lists of the OHDSI and NPD datasets given here come from desk research and MAY be outdated. Download them, inspect them, pin exact versions and SHA-256 checksums (FR-BEN-02). Where reality differs from this document, reality wins; record the difference in an ADR.
4. **Verify Lakeloom's own MCP surface at runtime.** Tool and prompt names in this document were read from `src/lakeloom/server/` on 2026-12-13 (commit `2113aed`). Call `tools/list` and `prompts/list` at start-up and fail with a clear message if a tool the runner needs is missing (FR-BEN-12).
5. Write one ADR before starting, `docs/decisions/NNNN-semantic-benchmark.md`, that records the design choices below and any deviation.
6. **The benchmark measures Lakeloom; it does not change it.** Benchmark milestones MUST NOT modify `src/lakeloom/` except for the two generalisations named in FR-BEN-05 and FR-BEN-06 (UC and OpenMetadata seeders), which keep the existing fixture behaviour unchanged. Improvements suggested by results go through the findings loop (section 9) as separate, normal pull requests.
7. When a requirement is ambiguous, choose the simplest option that satisfies it, record it in the ADR, and continue. Open questions with default answers are in section 13.

---

## 1. Summary

Lakeloom has connectors for Delta, Unity Catalog OSS, Snowflake and upstream MCP servers, and it implements the six stages of Jessica Talisman's *Ontology Pipeline*. What has not been measured yet is **how well** it extracts semantic context from a realistic lake.

This benchmark loads two public datasets that come with an independent reference model into the local development stack as Delta tables registered in Unity Catalog OSS. It then runs Lakeloom over them, exports every deliverable, and scores the results against the reference model, stage by stage:

| Dataset | Domain | What it brings | Primary gold standard |
| --- | --- | --- | --- |
| **OMOP CDM, Eunomia GiBleed** (OHDSI) | Healthcare, synthetic patients | Rich official table and field documentation, declared keys, and a vocabulary (concepts, hierarchy, synonyms, relationships) stored *inside* the data | CDM table/field specification + OMOP vocabulary tables |
| **NPD Benchmark** (Ontop / NPD FactPages) | Oil and gas, real data | Real, terse relational schema, an expert OWL 2 QL ontology and expert R2RML mappings | NPD ontology (OWL) + R2RML mappings |

The results feed a **findings loop**: every run produces a report that lists misses and their likely root causes, so the team can turn them into improvements to Lakeloom and then confirm with the next run that the scores improved.

---

## 2. Goals and non-goals

### 2.1 Goals

| ID | Goal |
| --- | --- |
| BG-1 | Measure, per pipeline stage, how much of a known reference model Lakeloom recovers from lake metadata (and, optionally, data profiles). |
| BG-2 | Show how the quality depends on the richness of the lake metadata (names only → keys → comments → tags). |
| BG-3 | Separate what the deterministic tools achieve from what an AI agent adds on top of them. |
| BG-4 | Produce actionable findings, each traced to a likely root cause and a Lakeloom component, that become backlog items. |
| BG-5 | Give the project a regression baseline so later changes can be checked against the same scores. |
| BG-6 | Run entirely on a developer laptop with the existing dev stack, with no cloud account. |

### 2.2 Non-goals

- Benchmarking query performance, SPARQL engines or OBDA systems.
- Re-implementing OHDSI or Ontop tooling. R and Java MUST NOT be needed at run time.
- Judging the *clinical* or *geological* correctness of generated definitions. Text quality is scored only through the optional LLM judge (FR-BEN-23), labelled as such.
- Shipping the benchmark in the Lakeloom container image or PyPI package.

---

## 3. Glossary

| Term | Meaning in this document |
| --- | --- |
| **Gold** | The reference model a run is scored against, normalised to the gold format (FR-BEN-08). |
| **Metadata level (L0–L3)** | How much metadata the loaded lake exposes (FR-BEN-04). |
| **Run mode** | `deterministic`, `agent` or `replay` (FR-BEN-11). |
| **Run** | One execution of one mode against one dataset at one metadata level. Identified by a run ID. |
| **Prediction** | Lakeloom's output for a run, read from its exports and normalised to the prediction format (FR-BEN-15). |
| **Leakage** | Any path by which gold content reaches the lake metadata or the agent prompt. Forbidden (FR-BEN-07). |
| **Finding** | A scored miss or false positive, grouped with others that share a root cause (FR-BEN-26). |

---

## 4. Architecture

### 4.1 Flow

```mermaid
flowchart LR
    F[fetch<br/>pinned downloads] --> L[load<br/>Delta + lakeloom.* metadata<br/>per level L0–L3]
    L --> UC[(Unity Catalog OSS)]
    L --> OM[(OpenMetadata<br/>service lakeloom_bench)]
    F --> G[gold<br/>normalised gold files]
    UC --> R[run<br/>deterministic / agent]
    OM --> R
    R -->|MCP| LL[Lakeloom]
    R --> E[exports<br/>glossary, map, taxonomy,<br/>synonyms, SKOS/OWL/SHACL]
    E --> S[score]
    G --> S
    S --> REP[report + findings<br/>+ baseline check]
```

### 4.2 Repository layout

```
benchmarks/
  semantic/
    README.md                 # how to run, in plain language (dependencies: NFR-BEN-08)
    lakeloom_bench/
      __init__.py
      cli.py                  # `lakeloom-bench` entry point (FR-BEN-28)
      config.py               # pydantic settings, YAML run profiles
      datasets/
        base.py               # Dataset protocol: fetch, load, gold
        omop.py
        npd.py
      fetch.py                # downloads, checksums, cache
      load/
        delta_writer.py       # writes Delta + lakeloom.* metadata per level
        levels.py             # L0–L3 rules (FR-BEN-04)
        uc.py / om.py         # call the generalised seeders (FR-BEN-05/06)
      gold/
        model.py              # gold format (pydantic) + JSON schema
        omop_gold.py
        npd_gold.py
      runner/
        mcp_client.py         # token refresh, session, tools/list check
        deterministic.py
        agent.py              # AgentDriver protocol + Claude Agent SDK driver
        review.py             # approves proposals as the dev human reviewer
        exports.py            # pulls every deliverable after a run
      score/
        normalise.py          # term normalisation, abbreviation lists
        align.py              # prediction ↔ gold alignment
        metrics.py            # per-stage metrics (section 7)
        judge.py              # optional LLM judge (FR-BEN-23)
      report/
        render.py             # Markdown + JSON report
        findings.py           # root-cause classification (FR-BEN-26)
        baseline.py           # regression gate (FR-BEN-29)
    profiles/
      quick.yaml              # OMOP L0+L2, deterministic only
      full.yaml               # both datasets, all levels, both modes
    abbreviations/
      npd.csv                 # NPD column-prefix expansions used by the scorer only
    baselines/
      omop.json
      npd.json
    tests/                    # unit tests for loader, gold, scorer, report
deploy/compose/
  docker-compose.bench.yml    # overlay: profile `bench` (FR-BEN-10)
  lakeloom-sources.bench.yaml # bench sources for the Lakeloom service
.bench-data/                  # git-ignored: downloads, Delta lake, run outputs
```

`.bench-data/` MUST be added to `.gitignore`. Run outputs default to `.bench-data/runs/<run-id>/`; a run MAY be promoted into `benchmarks/semantic/baselines/` by an explicit command (FR-BEN-29).

---

## 5. Datasets

### 5.1 OMOP CDM — Eunomia GiBleed

- **Data:** the `GiBleed` dataset from the OHDSI `EunomiaDatasets` GitHub repository (about 2.7 k synthetic persons, about 216 k records, a vocabulary subset of a few hundred concepts). Fetch the archive directly over HTTPS; do not require R. Pin the CDM version the archive actually contains (5.3 or 5.4) and use the matching specification files.
- **Specification:** `OMOP_CDMv5.x_Table_Level.csv` and `OMOP_CDMv5.x_Field_Level.csv` from the OHDSI `CommonDataModel` repository (`inst/csv/`), at a pinned tag. Field-level columns include `cdmTableName`, `cdmFieldName`, `isRequired`, `cdmDatatype`, `userGuidance`, `etlConventions`, `isPrimaryKey`, `isForeignKey`, `fkTableName`, `fkFieldName`, `fkDomain`.
- **Lake layout:** one Unity Catalog catalog per level (`omop_l0` … `omop_l3`), schema `cdm`, one table per CDM table present in the dataset, including the vocabulary tables (`concept`, `concept_ancestor`, `concept_relationship`, `concept_synonym`, `vocabulary`, `domain`, `concept_class`, `relationship`).
- **Optional scale-up (MAY):** one Synthea-derived Eunomia dataset (e.g. `synthea-heart-10k`), same pipeline, for volume and profiling tests.

### 5.2 NPD Benchmark

- **Data and model:** the `ontop/npd-benchmark` release (v1.10.x at the time of writing): the original NPD dataset dump, the PostgreSQL schema, the OWL 2 QL NPD ontology, the R2RML mappings and the 31 benchmark queries.
- **Loading:** the dump MUST be loaded once into a throwaway database container started by the `bench` compose profile (FR-BEN-10), read back with a Python driver, and written as Delta. If the PostgreSQL schema declares keys and the MySQL dump holds the data, the loader MUST reconcile them and record any gaps in the load report.
- **Lake layout:** catalogs `npd_l0` … `npd_l3`, schema `factpages`, one table per NPD table. Large tables MAY be capped to a configured number of rows (default: no cap); the cap is recorded in run metadata because it affects profiles.
- **Comments:** the NPD schema is expected to have few or no column comments. If no documentation source with column descriptions ships with the benchmark, L2 for NPD equals L1 plus whatever table comments exist, and the report MUST say so. Descriptions MUST NOT be taken from the NPD ontology (`rdfs:comment`, labels), because that ontology is the gold (FR-BEN-07).

### 5.3 Licences

The loader MUST record the licence and source URL of every downloaded artefact in the run metadata and in `THIRD_PARTY.md` (benchmark section). Eunomia is Apache-2.0; the OMOP vocabulary subset, the NPD dataset and the NPD ontology MUST be checked and their terms quoted in the ADR before the first commit of benchmark code.

---

## 6. Functional requirements

### 6.1 Fetch and load (FR-BEN-01 … 07)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-01 | MUST | `lakeloom-bench fetch <dataset>` downloads every artefact the dataset needs into `.bench-data/cache/`, skips files already present with a matching checksum, and fails clearly when a checksum differs. |
| FR-BEN-02 | MUST | A manifest `benchmarks/semantic/lakeloom_bench/datasets/manifest.yaml` pins, per artefact: URL, version/tag, SHA-256, licence, retrieval date. The manifest is committed; the files are not. |
| FR-BEN-03 | MUST | `lakeloom-bench load <dataset> --levels L0,L1,L2,L3` writes Delta tables with `deltalake` into `.bench-data/lake/<dataset>_<level>/<schema>/<table>`, preserving column types (map source types to Delta types explicitly, with a table in the module docstring). Loads are idempotent: re-running replaces the tables. |
| FR-BEN-04 | MUST | **Metadata levels.** Each level adds to the previous one, using the conventions of ADR 0008 (`description`, field metadata `comment` and `lakeloom.tags`, table configuration `lakeloom.tags`, `lakeloom.primaryKey`, `lakeloom.foreignKey.<column>`, `lakeloom.owners`): **L0** names and types only; **L1** + primary and foreign keys; **L2** + table descriptions and column comments from the *source documentation* (OMOP: `Table_Level.tableDescription`, `Field_Level.userGuidance`; NPD: see 5.2); **L3** + tags derived from the source documentation only (OMOP: table category such as clinical data, health system, vocabulary, derived elements, metadata; `fkDomain` as a column tag; person-identifying fields tagged `PII.*` following the project's sensitive-tag patterns). NPD L3 MAY add only table-group tags derived from table name prefixes, and MUST document the derivation. |
| FR-BEN-05 | MUST | **Generalise the Unity Catalog seeder.** Extract the logic of `scripts/seed_uc_fixture.py` into a reusable function that takes a manifest (catalog, schema, tables, storage root) and registers EXTERNAL DELTA tables with their `lakeloom.*` properties. `seed_uc_fixture.py` MUST keep its current CLI and behaviour by calling the new function. The benchmark registers its catalogs with it. |
| FR-BEN-06 | MUST | **Generalise the OpenMetadata seeder** (`scripts/seed_om_fixture.py`) the same way, so benchmark tables are registered in OpenMetadata under the database service `lakeloom_bench` (one database per catalog). Realizations need these assets to exist. The fixture behaviour MUST NOT change. |
| FR-BEN-07 | MUST | **No gold leakage.** The loader MUST NOT write any content taken from the gold (ontology labels, `rdfs:comment`, R2RML class names, OMOP concept names used as gold terms when they are not data) into lake metadata, and the agent prompt MUST NOT contain gold content. A unit test asserts that no gold label longer than three characters appears verbatim in L0–L1 metadata, and that L2–L3 metadata contains only text traceable to the documented source files. Data values are allowed (OMOP vocabulary tables are data). |

### 6.2 Gold standards (FR-BEN-08 … 10)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-08 | MUST | **Gold format.** One pydantic model with a published JSON Schema (`docs/schemas/bench-gold.schema.json`) holding: `terms` (id, preferred label, alternative labels, definition, source), `hierarchy` (broader/narrower edges), `related` (associative edges), `classes`, `object_properties` (domain, range), `datatype_properties` (domain, datatype), `mappings` (table/column → term/class/property), and a `scope` block stating which stages the gold supports. Gold files are written to `.bench-data/gold/<dataset>.json` and are deterministic (sorted, stable IDs). |
| FR-BEN-09 | MUST | **OMOP gold.** Schema track, built from the CDM specification: one term per CDM table and per business field (excluding pure technical fields such as `*_source_concept_id` when the ADR decides so), definitions from the specification text, FK edges as object properties, field→term mappings, table categories as the top of the hierarchy. Value track, built from the vocabulary tables in the dataset: concepts actually referenced by the clinical tables, `concept_ancestor` (min levels of separation = 1) as hierarchy, `concept_synonym` as alternative labels, `concept_relationship` (selected relationship IDs, configurable) as related edges. The two tracks are scored separately. |
| FR-BEN-10 | MUST | **NPD gold**, built from the NPD ontology and R2RML mappings with `rdflib`: named classes with labels, `rdfs:subClassOf` edges between named classes as hierarchy, object and datatype properties with domain and range, and mappings from each R2RML logical table/column to the classes and properties it produces. Mappings whose logical table is an SQL query MUST be resolved to the base tables and columns the query reads (parse with `sqlglot`); unresolvable ones are listed and excluded from recall. |

### 6.3 Running Lakeloom (FR-BEN-11 … 14)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-11 | MUST | **Run modes.** `deterministic`: no LLM; the runner calls Lakeloom's tools in a fixed script (scan with profiling → `propose_from_scan` → submit → approve → the remaining stage tools that work without an agent, e.g. `harvest_vocabulary_candidates`, `build_map`/`validate_map`, `assess_taxonomy_coverage`, `validate_thesaurus`, `validate_model`) and accepts deterministic suggestions only where a tool offers them. `agent`: an LLM agent connected to Lakeloom over MCP is given the `build_ontology` prompt (and `bootstrap_data_product` first if the model does not exist) for the run's model and works until it reports done or hits a budget. `replay`: re-scores the stored exports of an earlier run without calling Lakeloom. |
| FR-BEN-12 | MUST | At start-up the runner reads `tools/list` and `prompts/list`, checks them against the list it needs for the chosen mode, records the full lists and the `get_server_info` output in the run metadata, and stops with a clear error if something is missing. |
| FR-BEN-13 | MUST | **Review in the benchmark.** Proposals are approved by the runner as the dev stack's human reviewer user (reuse the token-exchange approach of the M2b contract tests), never by the agent, so FR-REV-01 still holds. The policy (approve all, or reject proposals with validation errors) is configurable; default approve all with zero validation errors and record every rejection. The report MUST state that approvals were automatic. |
| FR-BEN-14 | MUST | **Agent driver.** An `AgentDriver` protocol with one implementation on the Claude Agent SDK for Python, connecting to Lakeloom's Streamable HTTP MCP endpoint with a dev agent token refreshed before expiry. Model ID, max turns, max tokens and max cost are configurable and recorded; the API key comes from `ANTHROPIC_API_KEY` and is never logged. The agent's system prompt is fixed and versioned in the repository, states the business domain in one neutral sentence (e.g. "an observational health database" / "a petroleum regulator's fact database"), and nothing else about the data. Default: 3 repetitions per agent run to measure variance. |

### 6.4 Exports and predictions (FR-BEN-15 … 16)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-15 | MUST | After a run the runner pulls every deliverable through MCP tools and stores the raw output under the run folder: glossary (`export_glossary`, CSV and Markdown), MAP / data dictionary (`export_map`, `export_data_dictionary`), taxonomy (`export_taxonomy`), synonyms (`export_synonyms`), and the model as SKOS, OWL (Turtle) and JSON-LD plus SHACL shapes (`export_model`). It also stores the output of `get_model_stats`, `get_annotation_stats`, `assess_realization_coverage`, `assess_taxonomy_coverage`, `validate_thesaurus`, `validate_model`, and the deliverables status reported by `get_next_steps`. |
| FR-BEN-16 | MUST | A normaliser turns the exports into the **prediction format**, which mirrors the gold format (FR-BEN-08). The primary source is the RDF export (parsed with `rdflib`); CSV exports are used only for fields absent from RDF. Every predicted item keeps a pointer to the export line or triple it came from. |

### 6.5 Scoring (FR-BEN-17 … 23)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-17 | MUST | **Term normalisation** for matching: Unicode NFKC, case folding, splitting snake_case and camelCase, removing the dataset's table prefixes where configured, singularisation, and stop-word removal. Abbreviation expansion lists (e.g. NPD `wlb` → wellbore, `fcl` → facility) live in `benchmarks/semantic/abbreviations/` and are used **by the scorer only**, never fed to Lakeloom. |
| FR-BEN-18 | MUST | **Alignment** is deterministic and runs in tiers, each match labelled with its tier: (1) exact normalised label; (2) match against gold alternative labels; (3) token-set Jaccard ≥ a configured threshold (default 0.8); (4) mapping-based: a predicted term and a gold term are aligned when they realize the same column(s). One-to-one assignment uses the Hungarian algorithm on tier-ranked scores. Metrics are reported strict (tiers 1–2) and relaxed (tiers 1–4). |
| FR-BEN-19 | MUST | Every metric in section 7 is computed per dataset × level × mode × repetition, with mean and standard deviation across repetitions. |
| FR-BEN-20 | MUST | Scores are reproducible: scoring the same exports twice gives byte-identical JSON. |
| FR-BEN-21 | SHOULD | **NPD query-vocabulary coverage:** the share of ontology terms used by the 31 NPD queries that have an aligned counterpart in the Lakeloom model. This approximates query utility without an OBDA engine. |
| FR-BEN-22 | MAY | **Query answering:** generate R2RML from Lakeloom realizations and run the NPD queries with Ontop in a container, comparing answers with the reference mappings. Stretch goal, separate milestone. |
| FR-BEN-23 | MAY | **LLM judge** for definitions and scope notes: pairwise comparison against gold definitions on a 1–5 rubric, run only on request, labelled "LLM-judged" in every table, with the judge model ID recorded. Never part of the regression gate. |

### 6.6 Reports, findings and regression (FR-BEN-24 … 29)

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-24 | MUST | Each run writes `results.json` (schema in `docs/schemas/bench-results.schema.json`) and `report.md`. The report opens with a one-screen summary table (dataset × level × mode, F1 per stage), then per-stage detail, operational figures, and findings. |
| FR-BEN-25 | MUST | Run metadata records: Lakeloom git commit and dirty flag, image tags of the stack, dataset manifest versions, levels, mode, agent model and budgets, profiling settings, start/end time, host OS and CPU/RAM. |
| FR-BEN-26 | MUST | **Findings.** Every false negative and false positive is classified into a root cause by deterministic rules, with the evidence: `abbreviated_name`, `no_comment`, `no_key`, `value_level_semantics` (meaning lives in data values), `junction_table`, `technical_column_promoted`, `duplicate_concept`, `wrong_hierarchy_direction`, `missing_relation`, `wrong_domain_range`, `tool_error` (with FR-AGT-05 code), `budget_exhausted`, `other`. Findings are grouped by cause, counted, and each group is linked to the Lakeloom component most likely responsible (e.g. `core/mapper` rule ID, a source connector, a stage tool). |
| FR-BEN-27 | MUST | `lakeloom-bench findings <run-id>` writes `docs/backlog/bench-findings-<date>.md` (or prints it with `--dry-run`): the top groups by impact on F1, each with examples, the suspected component, a proposed improvement and the requirement IDs it touches. This file is the input for improvement pull requests. It MUST NOT edit product code. |
| FR-BEN-28 | MUST | CLI `lakeloom-bench` with subcommands `fetch`, `load`, `gold`, `run`, `score`, `report`, `findings`, `compare <run-a> <run-b>`, `baseline promote <run-id>`, `clean`, and `all --profile <quick|full>` that chains them. `--help` text is written for a reader who has not seen this document. |
| FR-BEN-29 | MUST | **Regression gate.** `lakeloom-bench compare` and `baseline check` compare a run with the committed baseline for the same dataset, level and mode, and exit non-zero when any strict F1 of the deterministic mode drops by more than a configured tolerance (default 0.02). Agent-mode scores are reported but never gate. |

---

## 7. Metrics per stage

All set metrics report precision, recall and F1 (strict and relaxed, FR-BEN-18). "Gold" refers to the track of FR-BEN-09/10 that applies.

| Stage | Deliverable | Metrics |
| --- | --- | --- |
| 1. Controlled vocabulary | Glossary | Term P/R/F1; definition coverage (% of predicted terms with a definition); synonym recall against gold alternative labels; duplicate rate (predicted terms aligned to the same gold term); Lakeloom's own glossary quality score as reported. |
| 2. Metadata profile (MAP) | Data dictionary / MAP | Column→term mapping P/R/F1 (a mapping is correct when the predicted term aligns to the gold term of that column); table coverage; % columns realized; `validate_map` issue counts. |
| 3. Taxonomy | Taxonomy tree | Direct broader/narrower edge P/R/F1 over aligned terms; ancestor-based relaxed F1 (edge correct if the gold transitive closure contains it); orphan rate; inverted-edge count; depth of predicted vs gold tree. |
| 4. Thesaurus | Synonyms, related terms, notes | Related-edge P/R/F1; synonym P/R/F1; scope-note coverage; `validate_thesaurus` warnings; deprecated-concept handling (count only). |
| 5. Ontology | OWL, SHACL, JSON-LD | Class P/R/F1; object-property P/R/F1 with domain/range accuracy; datatype-property P/R/F1 with datatype accuracy; SHACL shapes parse and validate the loaded sample data (pass rate); `validate_model` issue counts; NPD query-vocabulary coverage (FR-BEN-21). |
| 6. Knowledge graph | Release | Release created; all exports parse with `rdflib`; two exports of the same release are byte-identical. Pass/fail. |
| Operational | — | Wall time per stage; MCP calls by tool; proposals and operations created; approvals and rejections; errors by FR-AGT-05 code; agent tokens and cost; peak memory of the Lakeloom container. |

The OMOP value track (FR-BEN-09) is scored only for stages 1, 3 and 4, and only when profiling samples are enabled for the run (NFR-BEN-04).

---

## 8. Non-functional requirements

| ID | Level | Requirement |
| --- | --- | --- |
| NFR-BEN-01 | MUST | **Reproducibility:** pinned dataset versions and checksums, pinned stack images (the dev compose tags), fixed seeds wherever sampling happens, and deterministic gold, prediction and score files. |
| NFR-BEN-02 | MUST | **Isolation:** benchmark models use a `bench_` prefix (e.g. `bench_omop_l2`), the OpenMetadata service `lakeloom_bench`, and their own Gitea repository or branch, so a benchmark never touches fixture models or contract-test state. `lakeloom-bench clean` removes all of them (asking for confirmation unless `--yes`). |
| NFR-BEN-03 | MUST | **Laptop budget:** the `quick` profile (OMOP L0 and L2, deterministic) finishes in under 20 minutes on a machine that meets the dev stack's 8 GB requirement, after the first download. The `full` profile has no time target but prints an estimate before starting agent runs. |
| NFR-BEN-04 | MUST | **Privacy settings:** the bench Lakeloom service enables profile samples (`policy.samples`) only for benchmark sources, through `lakeloom-sources.bench.yaml`. OMOP GiBleed is synthetic; NPD data is public. The setting and the reason are stated in the report. |
| NFR-BEN-05 | MUST | **Licences and size:** no dataset file, Delta table or run output is committed. Committed artefacts are limited to code, manifests, abbreviation lists, baselines (scores only, no data) and reports chosen for publication. |
| NFR-BEN-06 | MUST | **Security:** only the dev stack's public development credentials are used; the API key for agent mode is read from the environment and never written to logs, run metadata or reports. Anything read from the lake reaches the agent through Lakeloom, which already treats comments as untrusted text (NFR-SEC-14). |
| NFR-BEN-07 | MUST | **Tests:** unit tests for level rules, leakage guard (FR-BEN-07), gold builders (on small committed excerpts), normalisation, alignment, every metric (hand-computed expectations), findings rules and the regression gate. Coverage ≥ 85 % for `lakeloom_bench/score` and `lakeloom_bench/gold`. A contract test runs the `quick` profile against the live stack and is marked so CI can skip it by default. |
| NFR-BEN-08 | MUST | **Dependencies** are added to a `bench` dependency group in `pyproject.toml` (e.g. `deltalake`, `rdflib`, `sqlglot`, `scipy` for assignment, `claude-agent-sdk`, a MySQL/PostgreSQL driver), not to the runtime dependencies. Python version as the project's. |
| NFR-BEN-09 | MUST | **Observability:** structured logs with run ID; a progress line per stage; on failure the run folder keeps everything gathered so far and `report.md` explains where it stopped. |
| NFR-BEN-10 | SHOULD | **CI:** a manual (`workflow_dispatch`) and optional nightly GitHub Actions job runs the `quick` profile in deterministic mode and the regression gate, and uploads the report as an artefact. Agent mode never runs in CI by default. |

---

## 9. Findings loop (how results become improvements)

1. Run `lakeloom-bench all --profile full`.
2. Run `lakeloom-bench findings <run-id>`; review `docs/backlog/bench-findings-<date>.md` with the maintainer.
3. For each accepted group, open a normal Lakeloom pull request that cites the finding ID and the requirement IDs it touches (e.g. a new mapper rule for junction tables under FR-PRO-01, abbreviation handling in duplicate avoidance under FR-PRO-02). Benchmark code is not changed in the same pull request unless the finding was a scorer bug.
4. Re-run the same profile; `lakeloom-bench compare <old> <new>` MUST show the change, and the regression gate MUST pass for the other datasets and levels.
5. When the maintainer accepts the new scores, `lakeloom-bench baseline promote <run-id>` updates the committed baselines in the same pull request.

Scorer and gold changes are versioned (`scorer_version`, `gold_version` in `results.json`); `compare` refuses to compare runs with different versions unless `--force` is given, and then says so in its output.

---

## 10. Development stack changes

| ID | Level | Requirement |
| --- | --- | --- |
| FR-BEN-30 | MUST | `deploy/compose/docker-compose.bench.yml` is an overlay used as `docker compose -f docker-compose.yml -f docker-compose.bench.yml --profile bench up -d --wait`. It mounts `.bench-data/lake` read-only at `/bench-lake` into `unitycatalog` and `lakeloom`, mounts `lakeloom-sources.bench.yaml` as the Lakeloom sources file (keeping the fixture sources so contract tests still pass), and adds a throwaway database container for loading NPD that is started only by `lakeloom-bench load npd` and stopped afterwards. |
| FR-BEN-31 | MUST | The bench sources file declares one `unity_catalog` source per dataset (`bench_omop_uc`, `bench_npd_uc`) with `catalogs:` restricted to that dataset's level catalogs, `read_storage: true`, and `om_service: lakeloom_bench`. It MAY also declare `delta` sources for the same tables (`bench_omop_delta`) to compare connectors. |
| FR-BEN-32 | SHOULD | The bench stack documents the extra memory it needs; if the NPD load or Fuseki needs more than the dev defaults, the overlay sets limits explicitly and the README says so. |

---

## 11. Documentation

- `benchmarks/semantic/README.md`: what the benchmark measures, quick start (three commands), how to read a report, how to add a dataset.
- A page in `docs/guide/operators/` linking to it.
- The ADR from section 0.5.
- `CHANGELOG.md` entry when the benchmark lands.

---

## 12. Milestones and acceptance criteria

| Milestone | Scope | Acceptance criteria |
| --- | --- | --- |
| **B0 — Foundations** | ADR, manifest, `fetch`, generalised UC and OM seeders (FR-BEN-05/06), compose overlay, `.gitignore`, `bench` dependency group. | Existing unit and contract tests still pass; `fetch omop` and `fetch npd` download and verify all artefacts; licences recorded. |
| **B1 — OMOP load and gold** | Delta writer, levels L0–L3, UC/OM registration, OMOP gold (both tracks), leakage test. | `load omop` creates four catalogs visible through `list_sources`/`list_tables`; `describe_table` on `omop_l3.cdm.person` shows comments, keys and tags; the leakage test passes; gold JSON validates against its schema and is identical across two builds. |
| **B2 — Deterministic run and scoring** | MCP client, review helper, deterministic runner, exports, normaliser, alignment, metrics, `report.md`, `results.json`. | `all --profile quick` completes within NFR-BEN-03; the report shows all stage metrics for OMOP L0 and L2; scoring the same run twice gives identical JSON; metric unit tests pass. |
| **B3 — NPD** | NPD load via the throwaway DB, NPD gold from OWL + R2RML (with SQL resolution), abbreviation list, query-vocabulary coverage. | `load npd` produces Delta tables for all NPD tables with row counts matching the source; NPD gold lists the unresolvable mappings; the NPD report includes stage 5 metrics and FR-BEN-21. |
| **B4 — Agent mode** | `AgentDriver` with the Claude Agent SDK, budgets, repetitions, operational metrics. | Three agent repetitions on OMOP L2 complete or stop cleanly on budget; mean and standard deviation are reported; no gold content appears in the agent transcript (checked by the leakage guard). |
| **B5 — Findings and regression** | Root-cause rules, `findings`, `compare`, baselines, CI job. | `findings` produces a backlog file with grouped causes and suspected components; baselines committed for OMOP and NPD (deterministic, all levels); an artificial regression (e.g. disabling the FK rule in a scratch branch) makes `baseline check` fail. |
| **B6 — Stretch (optional)** | FR-BEN-22 (Ontop query answering), FR-BEN-23 (LLM judge), Synthea scale-up. | Each is opt-in, documented and excluded from the regression gate. |

After B5, run the `full` profile once and attach the first report and findings file to the pull request that closes B5.

---

## 13. Open questions (with default decisions)

| # | Question | Default |
| --- | --- | --- |
| Q1 | Which OMOP CDM version? | The version the pinned GiBleed archive contains; spec files from the matching tag. |
| Q2 | Are `*_source_value` and `*_source_concept_id` fields part of the OMOP schema gold? | Yes for `*_source_value` (business meaning), no for `*_source_concept_id` and `*_type_concept_id` (technical); configurable list. |
| Q3 | Does the agent see profile samples? | Yes in the benchmark (needed for the value track); reported. |
| Q4 | How many agent repetitions? | 3. |
| Q5 | Agent model? | Configurable; the report always records the exact model ID. Use the same model when comparing runs. |
| Q6 | Approve proposals with warnings? | Approve when there are no validation errors; warnings are counted, not blocking. |
| Q7 | Score against the OMOP vocabulary tables even though they are in the lake? | Yes, as the separate value track: recognising that reference data in the lake is a thesaurus is part of what we want to measure. |
| Q8 | Where do published reports live? | Only reports the maintainer chooses are copied to `benchmarks/semantic/reports/<date>-<profile>.md`; everything else stays in `.bench-data/`. |

---

## 14. References

- Talisman, J. *Ontology Pipeline* (method followed by Lakeloom's stages).
- OHDSI: `OHDSI/EunomiaDatasets`, `OHDSI/Eunomia`, `OHDSI/CommonDataModel` (`inst/csv/OMOP_CDMv5.x_*_Level.csv`).
- Ontop: `ontop/npd-benchmark` (dataset, OWL 2 QL ontology, R2RML mappings, queries); Lanti et al., *The NPD Benchmark for OBDA Systems*, SSWS 2014.
- Skjæveland, Lian, Horrocks, *Publishing the Norwegian Petroleum Directorate's FactPages as Semantic Web Data*, ISWC 2013.
- Pinkel et al., *RODI: Benchmarking Relational-to-Ontology Mapping Generation Quality*, Semantic Web 9(1), 2018 (method inspiration for scoring mappings by utility).
- Lakeloom: `REQUIREMENTS.md`, ADR 0008 (lake sources and `lakeloom.*` conventions), `docs/guide/concepts/deliverables.md`.
