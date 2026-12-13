# 0019. Semantic benchmark (OMOP + NPD)

- Status: accepted (B0 and B1, 2026-12-13); later milestones add to it
- Date: 2026-12-13
- Requirements: FR-BEN-01 … FR-BEN-32, NFR-BEN-01 … NFR-BEN-10

## Context

We want to measure how well Lakeloom extracts semantic context from a realistic lake, stage
by stage, against reference models it never sees. The requirements are in
[`docs/superpowers/specs/2026-12-13-semantic-benchmark-omop-npd.md`](../superpowers/specs/2026-12-13-semantic-benchmark-omop-npd.md)
(the "spec"). It asks for one ADR before any benchmark code, recording the design choices
and every place where reality differed from the spec's desk research (spec §0.3, §0.5, §5.3).

This record covers milestone **B0, Foundations**: ADR, manifest, `fetch`, generalised UC and
OM seeders, compose overlay, `.gitignore` and the `bench` dependency group. Later milestones
append their decisions here.

## Decision

### Datasets, as verified on 2026-12-13

Every artefact was downloaded, inspected and pinned by a commit URL and a SHA-256 in
`benchmarks/semantic/lakeloom_bench/datasets/manifest.yaml`. A URL always contains a commit
hash, never a branch or tag name, so it cannot move.

**OMOP (Eunomia GiBleed).**

- `OHDSI/EunomiaDatasets` (commit `3d349dc`, 2026-10-07) has no releases. It ships GiBleed
  as **`GiBleed_5.3.zip` and `GiBleed_5.5.zip`**, not 5.3/5.4 as the spec expected.
- **Decision: GiBleed 5.3** (spec Q1).
  - Why: it is the archive the Eunomia R package uses by default, so most published OHDSI
    work on GiBleed is on 5.3. It has been unchanged since 2023, and CDM 5.3 is the best
    documented version.
  - The 5.5 archive was rebuilt in September–October 2026, is newer and is larger. It can
    be added later as a second OMOP variant.
- The archive holds 38 CSV files (upper-case file and column names) plus macOS `__MACOSX/`
  metadata entries, which the loader must skip.
  - Size: 2,694 persons, 444 concepts.
  - Vocabularies used: RxNorm, SNOMED, LOINC, CVX, ICD10CM, NDC, Visit, Gender.
  - `CDM_SOURCE.CDM_VERSION` says **v5.3.1**.
- Specification: `OMOP_CDMv5.3_Table_Level.csv` and `OMOP_CDMv5.3_Field_Level.csv` from
  `OHDSI/CommonDataModel` **tag v5.3.2** (commit `dd85c0d`). It is the newest 5.3.x tag and
  carries the 5.3 CSVs.
  - The spec's field-level column list matches, plus `fkClass` and
    `unique DQ identifiers`.
  - The table-level file has `tableDescription`, `userGuidance` and `etlConventions`, but
    no table "category" column. B1 must derive the L3 table categories (clinical data,
    health system, vocabulary, …) from the CDM documentation's grouping and document the
    mapping.

**NPD Benchmark.**

- `ontop/npd-benchmark` has **no GitHub releases or `v1.10.x` tags**. Its only tags are
  branches (`v1.0` … `v1.9`). `master` (commit `5b1eeb3`, 2020-12-06) is v1.10.1 according
  to its README and CHANGELOG, so we pin that commit.
- The repository has a **PostgreSQL dump** (`data/postgres/npd.psql`, 36 MiB: 70 tables with
  inline primary keys and the data) next to the MySQL one.
  - **Decision:** load the PostgreSQL dump into the throwaway PostgreSQL container. The
    spec's "MySQL dump + PostgreSQL schema" reconciliation (§5.2) is then not needed.
  - Foreign keys come from `schema_only/npd-fkeys.psql`, which is also pinned.
  - The dump sets `standard_conforming_strings=off`, so B3 must load it with `psql`
    inside the container, not with a Python SQL parser.
- Gold sources pinned: `ontology/npd-v2-ql.owl`, `mappings/postgres/npd-v2-ql.r2rml` (the
  PostgreSQL variant, to match the dump) and the 31 queries `queries/01.rq` … `31.rq`.
- The dump has no `COMMENT ON` statements. As the spec expected, NPD L2 will equal L1 and
  the report must say so.

### Licences (spec §5.3, NFR-BEN-05)

Nothing downloaded is committed. The datasets are used locally and are not redistributed.

- **EunomiaDatasets**: repository licence Apache-2.0 (GitHub licence metadata and
  `LICENSE`). The Eunomia README: "Eunomia is licensed under Apache License 2.0", and its
  datasets include "a subset of the Standardized Vocabularies".
- **OMOP vocabulary subset** (SNOMED CT, RxNorm, LOINC, CVX, ICD-10-CM, NDC):
  - The owners' terms apply to that content. SNOMED CT and LOINC in particular have their
    own licences.
  - We could not retrieve a primary-source statement of those terms: Athena's vocabulary
    page renders client-side, and the `OHDSI/Vocabulary-v5.0` README has no licence text.
    So no verbatim quote is recorded here. The maintainer reviewed this on 2026-12-13 and
    accepted it as is.
  - Risk is low. The content arrives inside an Apache-2.0 OHDSI distribution, is used
    only locally, and is never committed or published. Published reports contain scores
    and short concept labels as examples only.
- **OMOP CDM specification**: Apache-2.0 (`OHDSI/CommonDataModel` `DESCRIPTION`:
  "License: Apache License 2.0").
- **NPD Benchmark** (dump, schema, ontology, mappings, queries): repository licence
  Apache-2.0 (`LICENSE`, GitHub licence metadata). The README adds: "The Norwegian Petroleum
  Directorate (NPD) does not provide any warranty nor takes any responsibility on this work
  nor on any of the provided files."
- **NPD FactPages data**, from which the dump derives. The FactPages site
  (factpages.sodir.no, read 2026-12-13) states:
  - "The content on the FactPages may be used in accordance with Norwegian Licence for
    Open Government Data (NLOD)";
  - "there may be limitations with respect to the use of information subject to third
    party rights, such as reports, core images and logs etc."
  - The benchmark uses only the tabular facts in the dump. The NLOD text itself
    (data.norge.no) refused automated retrieval, so its clauses are not quoted here.
- New `bench` group libraries: SciPy, NumPy (BSD-3-Clause), SQLGlot (MIT) and Psycopg 3
  (LGPL-3.0-only, used unmodified as a library by a tool that is not shipped).
  `THIRD_PARTY.md` lists them and the datasets.

### Fetch (FR-BEN-01, FR-BEN-02)

- `lakeloom-bench fetch <omop|npd|all>` downloads to `.bench-data/cache/<path>`.
- A download is written to `<path>.part` while it is hashed, and replaces the target only
  after the SHA-256 matches. The cache never holds an unverified file.
- A cached file with the right checksum is skipped.
- A cached file with a **different** checksum is not re-downloaded silently: the command
  stops, prints the expected and actual hashes, and says to delete the file or update the
  pin. (The spec says only "fails clearly"; a corrupted or edited cache is worth a human
  look.)
- After a successful fetch, `.bench-data/cache/<dataset>/provenance.json` records URL,
  version, checksum and licence of each artefact, for run metadata (FR-BEN-25).

### Generalised seeders (FR-BEN-05, FR-BEN-06)

- The seeding logic moved from `scripts/seed_uc_fixture.py` and
  `scripts/seed_om_fixture.py` into **`src/lakeloom/devtools/`**:
  - `read_delta_tables`;
  - `seed_uc.UCSeedManifest` / `seed_unity_catalog`;
  - `seed_om.OMSeedManifest` / `seed_openmetadata`.
- Why `src/`:
  - The fixture scripts run inside the `lakeloom:dev` image (compose `uc-init`, `om-seed`),
    where only the installed package is importable.
  - The benchmark runs on the host, so a module under `scripts/` would need path hacks.
  - The spec allows exactly these two changes under `src/lakeloom/` (§0.6).
- The server never imports `devtools`.
- The scripts keep their CLI and output and call the new functions.
- The fixture payloads are unchanged. Before the change we captured the UC and OM request
  bodies the old scripts produced for `tests/fixtures/lake`; the new code produces the same
  bodies, byte for byte.
- Generalisations:
  - the catalog comment and the service description are optional;
  - an `httpx` transport can be injected for unit tests;
  - the OM seeder no longer aborts on a foreign-key cycle or a self-reference. The CDM has
    cycles (`concept.domain_id → domain`, `domain.domain_concept_id → concept`), and
    OpenMetadata can only resolve a foreign key to a table that exists. Such tables are
    created first without the constraints whose targets are missing, then PUT again with
    all of them once every table exists. Targets outside the manifest are assumed to
    exist. The fixture tables have no cycle, so their order and payloads are unchanged.

### Compose overlay and bench sources (FR-BEN-30, FR-BEN-31, NFR-BEN-04)

- `deploy/compose/docker-compose.bench.yml`:
  - mounts `.bench-data/lake` read-only at `/bench-lake` into `unitycatalog` and `lakeloom`;
  - swaps the sources file;
  - adds `npd-db`.
- **`npd-db`**:
  - It is in its own profile, `bench-npd`, not `bench`. The spec wants it started only by
    `lakeloom-bench load npd`, and putting it in `bench` would make the documented `up`
    start it.
  - It reuses the stack's PostgreSQL image, so nothing new is pulled. Its data are in
    tmpfs, so it is throwaway.
  - The documented command still passes `--profile bench`. The profile selects nothing
    today and is reserved for bench-only services.
- **Sources file.** Lakeloom reads a single sources file, so
  `lakeloom-sources.bench.yaml` repeats the fixture sources and model policies verbatim,
  then adds the bench sources. The contract tests therefore still pass on the bench stack.
  A unit test fails if the copy drifts from `lakeloom-sources.yaml`.
- **Bench sources:**
  - `bench_omop_uc` (catalogs `omop_l0` … `omop_l3`) and `bench_npd_uc` (`npd_l0` …
    `npd_l3`);
  - `read_storage: true`, `om_service: lakeloom_bench`;
  - no `delta` duplicates (that is a MAY, deferred).
- **Samples (deviation from NFR-BEN-04).** Lakeloom has no per-source samples policy: it
  has one global switch, `LAKELOOM_PROFILE_SAMPLES`, in settings. A per-source switch
  would change product code, which the spec forbids for the benchmark (§0.6). So the
  overlay turns samples on **for the whole bench stack**, and every report must say so.
  - Sensitive-tag globs (`PII.*`) still withhold values.
  - The fixture lake is synthetic too.
  - No contract test depends on samples being off.
  - A per-source switch is a candidate improvement for the normal backlog.

### Packaging and dependencies (NFR-BEN-08)

- The benchmark is a small package, `benchmarks/semantic` (`lakeloom-bench`, entry point
  `lakeloom-bench`). It is installed only through the root `bench` dependency group, as an
  editable path source.
- Its third-party dependencies are declared in that group, not in its own `pyproject.toml`:
  `deltalake`, `pyarrow`, `psycopg[binary]`, `scipy` and `sqlglot`.
- `uv sync --frozen --no-dev` (the Dockerfile) does not install the group, and does not
  need `benchmarks/` in the build context. We checked this with a build-context-only copy
  of `pyproject.toml` and `uv.lock`. Neither the image nor the wheel changes.
- **`claude-agent-sdk` is deferred to B4**, when the agent driver needs it, so B0–B3 do not
  pull in the agent runtime.
- Run with `uv run --group bench lakeloom-bench …`. Benchmark tests run with
  `uv run --group bench pytest benchmarks/semantic/tests`.
- The default `pytest` run (testpaths `tests`) and CI's lint, type-check and unit jobs are
  unchanged. Ruff now also covers `benchmarks/semantic`.

## Consequences

- `fetch omop` and `fetch npd` work offline after the first run, and they detect any
  upstream or local change to a pinned file.
- Changing a pin is a manifest edit plus a note here. The datasets' upstreams have no
  releases, so commit pins are the only stable reference.
- B1 must:
  - derive OMOP table categories (no column for them in the CDM CSVs);
  - map the upper-case CSV columns to the CDM's lower-case field names;
  - skip `__MACOSX/` entries.
- B3 loads NPD with `psql` inside `npd-db` (PostgreSQL dump), not MySQL.
- The missing primary-source quotes (OMOP vocabulary owners' terms, NLOD clauses) were
  accepted by the maintainer on 2026-12-13.

## B1: OMOP load and gold (2026-12-13)

### Lake

- **Tables:** the 35 tables that are both in the CDM 5.3 specification and in the GiBleed
  archive.
  - `cohort` and `cohort_attribute` are in the archive but belong to the results schema and
    have no specification, so they are not loaded.
  - `cohort_definition` and `attribute_definition` are specified but absent from the archive.
  - Empty tables (header-only CSVs, e.g. `location`, `provider`) are loaded with their
    schema and no rows.
- **Columns:** they follow the specification's names, order and types; the archive's
  upper-case headers are matched by name (two tables have them in another order). The spec
  quotes `NOTE_NLP."offset"`; the quotes are dropped.
- **Types** (table in `datasets/omop_spec.py`):
  - `integer` → `int32` (every value fits; the CDM's declared type);
  - `float` → `float64`;
  - `varchar` → `string`;
  - `date` → `date32`;
  - `datetime` → UTC timestamp. Some GiBleed `datetime` values are plain dates; they are
    read as midnight UTC.
- **Nullability:** every column is nullable at every level. `isRequired` is documentation,
  and enforcing it would reject source rows that break it.
- **Writing:** Delta tables are written with `deltalake`. The `lakeloom.*` table
  configuration is patched into commit 0, exactly as the fixture lake does (delta-rs rejects
  unknown properties on write). Re-running a load deletes and rewrites each table, so every
  table stays at version 0.

### Levels (FR-BEN-04)

- **L1:** `isPrimaryKey`, plus every foreign key whose target table is loaded (155).
- **L2:** table `tableDescription` and column `userGuidance`. There is no fallback to
  `etlConventions`, so 264 of the 384 loaded columns carry a comment.
- **L3** tags:
  - **`CDMCategory.<Category>`** on tables. The category comes from the documentation's
    own rule: `rmd/cdm53.Rmd` starts a new group at PERSON, LOCATION, PAYER_PLAN_PERIOD,
    DRUG_ERA, METADATA and CONCEPT, in `Table_Level.csv` order. The table-level CSV has no
    category column.
  - **`ConceptDomain.<fkDomain>`** on columns.
  - **`PII.*`** on 20 person-identifying fields (`PII_FIELDS` in `datasets/omop.py`).
    These are the HIPAA Safe Harbor identifier categories applied to the spec's field
    names: birth and death dates, names, address parts, record and licence numbers, and
    free text. `PII.*` matches Lakeloom's default sensitive-tag glob, so these columns
    never expose sample values.

### Registration

- Unity Catalog: `EXTERNAL DELTA` tables at
  `file:///bench-lake/<catalog>/cdm/<table>`, through `lakeloom.devtools`.
- OpenMetadata: service `lakeloom_bench`, one database per catalog.
- The bot token comes from `OM_BOT_TOKEN` or from the running stack, as in the contract
  tests.
- `--no-register` writes the lake only.

### Gold (FR-BEN-08, FR-BEN-09)

- **Format:** `gold/model.py` holds one file per dataset with named tracks. Its JSON Schema
  is generated into `docs/schemas/bench-gold.schema.json`, and a unit test keeps that copy
  current. Lists are sorted and IDs are derived from source names, so builds are
  byte-identical.
- **Schema track:** 301 terms (6 categories, 35 tables, 260 business fields), 35 hierarchy
  edges (table → category), 35 classes, 121 object properties, 228 datatype properties and
  384 mappings.
  - **Fields:** a field shared by several tables (`person_id`) is **one** term, defined at
    its home table: the table where it is the primary key, else the first table that
    documents it. A glossary has one entry per concept, not one per column. Every column
    still maps to it.
  - **Technical fields:** `*_source_concept_id` and `*_type_concept_id` are left out of
    every part of the track (spec Q2); the list is configurable.
- **Value track:** 405 concepts, 133 hierarchy edges and 1 related edge.
  - **Terms:** the concepts that CDM-schema tables reference (non-zero, present in
    `concept`), plus their ancestors that are present in `concept`. With GiBleed, all such
    ancestors were already referenced.
  - **Hierarchy (deviation):** only 19 rows of `concept_ancestor` with
    `min_levels_of_separation = 1` have both ends in the 444-concept subset. So the
    hierarchy is the **transitive reduction of `concept_ancestor` restricted to those
    concepts**: the direct edges among the concepts the lake actually has.
  - **Related:** `concept_relationship` rows with relationship `Maps to`. `Mapped from` is
    folded into its forward direction; `Is a`/`Subsumes` are already in the hierarchy.
    GiBleed ships only 8 relationship rows, so this part of the value track is too small
    to say much.
  - **Excluded:** 15 referenced concept IDs are missing from `concept` and are left out,
    since they have no label.

### Leakage guard (FR-BEN-07)

- Checked before anything is written, at every level; the load stops on any violation.
- **Traceability (every level):** every description, comment and tag must come from the
  allow-lists built from the specification.
- **No gold labels at L0–L1:** no gold label longer than three characters may appear in
  L0–L1 free text.
- Names of tables, columns and keys are structure and are not checked, because the gold
  is partly named after them.
- The unit test `test_fr_ben_07_no_gold_leakage` runs on the committed specification
  excerpt.

### Tests

- **Committed fixtures:** an excerpt of the two specification CSVs (eight tables;
  Apache-2.0, attributed in `tests/fixtures/omop/README.md`).
- **Synthetic archive:** the tests build an archive with GiBleed's quirks. Its vocabulary
  content is invented, so no OMOP vocabulary text is committed.
- **pytest path:** `benchmarks/semantic` was added to pytest's `pythonpath`, so the tests
  do not depend on the editable install (macOS hides its `.pth` file after each `uv` sync).
