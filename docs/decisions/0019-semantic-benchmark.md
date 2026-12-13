# 0019. Semantic benchmark (OMOP + NPD)

- Status: accepted (B0 to B6, 2026-12-13)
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

## B2: deterministic run and scoring (2026-12-13)

### Principals (FR-BEN-13)

- **Agent:** `lakeloom-admin-agent`, with read, propose and admin, plus the optional
  `lakeloom:publish` scope for `create_release`. It never requests `lakeloom:review`.
- **Reviewer:** the realm user `alice`, signed in with the password grant of
  `lakeloom-dev-cli`, as in the M2b contract tests. She approves with `review_proposal`
  (preview, then confirm).
- **Cleanup:** `om-admin` hard-deletes bench models in OpenMetadata.
- **Review policy:** `approve_all` by default, since a proposal with an invalid operation
  is refused when it is created, so there is nothing left to reject (spec Q6).
  `reject_on_warnings` exists for experiments. Every report says approvals were automatic.

### Run (FR-BEN-11, FR-BEN-15)

- **Model:** `bench_<dataset>_<level>`. Each run first deletes the model left by an earlier
  run.
  - Lakeloom has no delete tool, so cleanup goes to OpenMetadata, as the contract tests'
    teardown does.
  - It finds the model's change sets by their glossary or ontology reference, discards
    their Lakeloom proposals, then hard-deletes the change sets, the ontology and the
    glossary.
  - It refuses any slug without the `bench_` prefix.
- **Steps:**
  1. create the model;
  2. scan with profiles;
  3. `propose_from_scan` → submit → approval;
  4. `harvest_vocabulary_candidates` (scanned column names) and `assess_taxonomy_coverage`
     (scanned table names as topics). Their suggestions are recorded, not proposed: no
     tool turns them into operations without an author;
  5. `create_release`, then each RDF format exported twice;
  6. every deliverable and stage report into `exports/`, plus the SHACL shapes (resource
     `lakeloom://models/<slug>/shapes.ttl`).
- **Releases:** they accumulate in the dev Gitea under `bench_<…>/v<version>`. A re-created
  model is diffed against the previous release (the second run released `2.0.0`), so tags
  never collide.
- **Sessions:** a session (`.bench-data/runs/<UTC stamp>-<profile>/`) holds one folder per
  run, `session.json` (metadata FR-BEN-25, notes) and `surface.json` (`tools/list`,
  `prompts/list`, `get_server_info`, FR-BEN-12). A missing tool stops the session before
  any run.
- **Replay:** `score` reads only stored files, so it *is* the spec's `replay` mode.

### Scoring (FR-BEN-16 … 20)

- **Prediction:** from `model.ttl` (SKOS concepts, broader/narrower, related; OWL classes,
  object and datatype properties with domain/range), restricted to the model's base IRI.
  Mappings come from the MAP export's `implementation_layer`.
- **Alignment:** tiers as specified. Hungarian assignment (SciPy) on the scores 4 / 3 /
  2+J/2 / 1+share/2. Strict = tiers 1–2, relaxed = tiers 1–4, each with its own assignment.
- **Conventions** (documented in `score/metrics.py`):
  - **F1 = 0, not undefined, when one side is empty and the other is not** (everything
    missed, or everything wrong). F1 is undefined only when both sides are empty.
  - Hierarchy precision and recall count every edge, not only edges between aligned
    terms.
  - Object properties match on aligned domain and range, one-to-one by label.
  - Datatype properties match on aligned domain plus label tier.
- **Two added metrics:**
  - **Substantive definition coverage:** Lakeloom fills a missing definition with a
    template ("Concept derived from table omop_l0.cdm.person."). A definition shared as a
    template by three or more terms (identifiers masked) does not count.
  - **SHACL data pass rate:** sample rows of *realized* tables become class instances,
    validated with pySHACL. With no realization the rate is `None` and the reason is
    given.
- **Determinism:** no clock values are added at scoring time, floats are rounded to four
  places, and keys are sorted. Scoring twice is byte-identical (unit and contract tests).
- **Repetitions:** mean and standard deviation of every rate, precision, recall and F1
  across repetitions, in `aggregates` (FR-BEN-19).

### Stack change

`docker-compose.bench.yml` sets `LAKELOOM_MAX_PROPOSAL_OPS=5000` (finding 1). It is an
operator setting, not a code change. No contract test depends on the server's limit; the
split test uses its own in-process settings.

### Findings (input for the findings loop, B5)

1. **Multi-part proposals cannot be approved when relations cross parts** (FR-PRO-08,
   FR-REV-01).
   - `split_parts` packs whole tables into parts of at most `max_proposal_ops` (default
     50), in table-name order, and approval applies the parts in order.
   - On OMOP L2, 38 of 155 relations in a 16-part proposal point at concepts proposed in a
     later part.
   - Approving part 1 fails in OpenMetadata: `Entity not found: glossaryTerm …`.
   - Any scan larger than about 50 operations with foreign keys hits this. The fixture
     model (4 tables, 1 part) never did.
2. **`propose_from_scan` creates no realizations** (FR-PRO-01, FR-CTX-05). Every concept
   comes from a table (rule `R-TABLE`, with the table as evidence), yet the concept is not
   realized on that table. The MAP is therefore empty (0 of 384 columns), as are the data
   dictionary terms and `assess_realization_coverage`, until someone proposes realizations
   by hand.
3. **Placeholder definitions count as defined.** At L0, every concept gets "Concept derived
   from table …", and `export_glossary`'s quality block and `get_annotation_stats` report
   100 % defined.

### First quick-profile numbers (OMOP, deterministic, schema track, strict F1)

| Level | S1 terms | S2 column→term | S3 edges | S5 classes | S5 object props | S5 datatype props | S6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| L0 | 0.208 | 0.000 | 0.000 | 1.000 | 0.000 | 0.745 | pass |
| L2 | 0.208 | 0.000 | 0.000 | 1.000 | 0.877 | 0.745 | pass |

How to read these numbers:

- **Terms:** precision is 1.0 at both levels. All 35 table concepts match the gold's table
  terms exactly. Recall is low because the gold also has 260 field terms and 6 categories,
  while Lakeloom models columns as attributes, not terms.
- **Keys (L0 → L2):** keys add the object properties, from 0 to 0.877.
- **Comments (L0 → L2):** comments turn placeholder definitions into real ones
  (substantive definition coverage 0.0 → 1.0).
- **Value track:** zero in deterministic mode. The mapper does not look at vocabulary
  data.

## B3: NPD (2026-12-13)

### Load (spec §5.2, FR-BEN-03, FR-BEN-04)

- **Staging:** the first `load npd` stages the dump.
  1. It starts `npd-db` (profile `bench-npd`).
  2. It loads `npd.psql` with `psql`, because the dump sets
     `standard_conforming_strings=off`.
  3. It reads every table back with psycopg (identifiers quoted by `psycopg.sql`).
  4. It writes Parquet and `schema.json` (columns, types, primary keys, foreign keys,
     source row counts) to `.bench-data/staging/npd/`.
  5. It removes the container.

  Later loads read the staging. The whole first load takes about 20 s.
- **Size:** 70 tables, 962 columns and 257,271 rows; every table has a primary key, some
  composite.
- **Row counts:** the load report compares the rows of each *written* Delta table with the
  source `count(*)`. They match at every level.
- **Types:** the type table is in `datasets/npd.py`. `numeric(p,s)` becomes
  `decimal(p,s)`.
- **Levels:**
  - **L1:** primary keys and the 89 single-column foreign keys. Composite foreign keys
    would be left out (a `lakeloom.foreignKey.<column>` carries one column); the dump has
    none.
  - **L2:** equals L1. The dump has no comments. The ontology's `sql:comment` /
    `sql:label` annotations are column documentation, but they are part of the gold and
    are not used (spec §5.2).
  - **L3:** one table tag, `TableGroup.<first word of the table name>`.

### Gold (FR-BEN-10)

- **Scope:** only the NPD vocabularies (`npd-v2#`, `npd-v2-ptl#`, ids `ptl.<name>`). The
  ontology also carries GeoSPARQL, BFO, GeoSciML and SKOS classes that a lake cannot
  yield.
- **Classes:** 211 classes = 211 terms. NPD classes have no `rdfs:label`, so the label is
  the local name.
- **Hierarchy:** 157 `rdfs:subClassOf` edges.
- **Property domains (deviation):** only 117 of 228 datatype properties and 73 of 104
  object properties declare a named domain, and NPD reuses generic properties (`name`,
  `dateUpdated`, `dateSyncNPD`) across many classes. A missing domain is therefore taken
  from the R2RML mappings:
  1. for each source table, pick **one representative subject class**: the class that is
     an ancestor of most of that table's subject classes. One table is often split into
     many subclasses, such as the facility kinds;
  2. keep only the most general of those representatives;
  3. if several remain, the property appears once per domain (`prop:<name>@<Class>`).

  A lake-derived model has one property per class too. The result: 88 object and 521
  datatype properties; 29 properties without a domain, or without a single range, are
  left out.
- **Mappings:** every R2RML logical table is an SQL query (1177 triples maps, 91 with
  joins and aliased columns).
  - They are parsed with sqlglot; each referenced output column is resolved through
    FROM/JOIN aliases, or through the pinned schema for unqualified columns.
  - A map without `rr:class` takes the classes of the map with the same subject template
    (canonicalised to base columns).
  - Result: 2896 mappings over 69 tables. The **2 unresolvable** references are SQL
    expressions; they are listed in `unresolved_mappings` and excluded from recall.
- **Format:** the gold format gained `unresolved_mappings` and `query_vocabulary`. Both
  are additive; OMOP leaves them empty.

### Query-vocabulary coverage (FR-BEN-21)

- The 31 queries mention 52 gold items: classes, plus properties by base name.
- The metric is the share with a matched counterpart (class alignment, or a matched
  `prop:<name>` / `prop:<name>@…`), strict and relaxed, with the missing items listed.
- Stage 2 now accepts several gold terms per column: an NPD table's rows can belong to
  several classes.

### Abbreviations (FR-BEN-17)

`benchmarks/semantic/abbreviations/npd.csv` expands the FactPages prefixes (`wlb`
wellbore, `prl` production licence, `fcl` facility, …). It was compiled from the schema's
column prefixes and table names, not from the ontology, and is used by the scorer only.

### Runner changes found with NPD

- **Proposal batches.** OpenMetadata accepts **at most 1000 operations per native change
  set**. NPD L2 is about 1100 operations, so it cannot be one proposal part. Several parts
  fail on approval (finding 1). The runner therefore proposes in batches of tables, each
  approved before the next (`runner/batches.py`):
  - foreign-key strongly connected components in topological order, targets first;
  - packed under an estimate of 800 operations per batch.

  Every relation then points inside its batch or at an approved concept. The resulting
  model is the same; only the review is split. OMOP is one batch, NPD two (50 + 20
  tables).
- **Large responses.** The bench client raises the MCP SDK's limit of 1 MiB per
  server-sent event to 64 MiB (finding 4).
- **Taxonomy coverage.** `assess_taxonomy_coverage` takes at most 50 topics, so it is
  called in chunks.
- **Failures.** Any exception now ends a run as `failed` with the step recorded, instead of
  escaping.

### Findings (added)

1. *(extended)* **Large scans cannot be proposed in one piece.** OpenMetadata accepts at
   most 1000 operations per native change set, and splitting into parts breaks on
   cross-part relations. Together, these leave no single proposal for a scan of about 70
   tables. The workaround lives in the bench runner, not in Lakeloom.
4. **Exports arrive as one MCP response.** NPD's `export_model` (JSON-LD and Turtle) is
   larger than the 1 MiB per event that the MCP Python SDK accepts by default. An agent
   using the default client cannot fetch the NPD model (relevant for B4). The deliverable
   resources (`lakeloom://models/<slug>/deliverables/…`) or chunked exports would avoid
   this.

### First NPD numbers (deterministic, L2, strict / relaxed F1)

| S1 terms | S2 column→term | S3 edges | S5 classes | S5 object props | S5 datatype props | query vocab. | S6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.135 / 0.192 | 0.000 / 0.000 | 0.000 / 0.000 | 0.135 / 0.192 | 0.102 / 0.181 | 0.019 / 0.055 | 3 / 5 of 52 | pass |

- **Terse names:** NPD names (`wlbNsDeg`, `fclPoint`) and the lack of comments leave the
  mapper's table concepts far from the expert classes. The abbreviation list is what
  lifts the relaxed scores.
- **Runtime:** the run takes about 2 minutes, mostly release (51 s), approval (35 s) and
  exports (24 s).

## B4: agent mode (2026-12-13)

### Model and endpoint (deviation, owner decision)

The spec names the Claude Agent SDK, with the key in `ANTHROPIC_API_KEY`. The owner asked
for a cheap or free model instead. The SDK runs the Claude Code CLI, which speaks the
Anthropic Messages API to whatever `ANTHROPIC_BASE_URL` points at, so the driver is the
SDK as specified and only the endpoint changes:

- **OpenRouter** (default, owner's account): `https://openrouter.ai/api`. Its Anthropic
  endpoint with tool use was verified for `anthropic/claude-haiku-5.5` and
  `qwen/qwen3.7-flash`. Free models there (`google/gemma-4-31b-it:free`) were refused with
  upstream rate limits, so they are not used for repetitions.
- **LM Studio** on this machine (`http://localhost:1234`, free): Anthropic endpoint with
  tool use verified for `gemma-4-e4b-it`.
- **Anthropic:** `--agent-base-url anthropic`.

The key comes from `$OPENROUTER_API_KEY` or `~/.config/lakeloom-bench/openrouter.key` and
is passed only to the CLI's environment. It is never in run metadata, transcripts or
reports (unit-tested).

### Driver and isolation (FR-BEN-14)

- **Protocol:** `AgentDriver`, implemented by `ClaudeAgentDriver` on `claude-agent-sdk`
  (MIT; the wheel bundles the Claude Code CLI, under Anthropic's terms).
- **Isolation:**
  - **Tools:** no built-in tools (`tools=[]`); only `mcp__lakeloom` is allowed, and
    `permission_mode="dontAsk"` denies everything else. In the qwen run the model tried
    `bash` and `read`, and both were refused.
  - **Configuration:** no user or project settings (`setting_sources=[]`). `HOME` and
    `CLAUDE_CONFIG_DIR` point inside the run folder, so the operator's own Claude Code
    memories and CLAUDE.md never reach the model.
- **Principal:** the agent connects as `lakeloom-admin-agent` (read, propose, admin; it
  creates the model as the bootstrap prompt asks). It never has review or publish; its
  attempts to `create_release` are refused.
- **Token renewal:** dev tokens live 5 minutes, and the MCP header the CLI sends is fixed.
  So the agent talks to a loopback proxy (`runner/token_proxy.py`) that adds a renewed
  token to each request and streams responses through. The token never reaches the CLI.
- **System prompt:** `prompts/agent_system_v1.md`, fixed and versioned. It holds the role,
  the autonomy rule (nobody is there to agree; a separate reviewer approves) and one
  neutral domain sentence.
- **Task:** Lakeloom's own `bootstrap_data_product` (source, model, every table of the
  level's catalog), then its `build_ontology`.

### Review rounds (deviation)

- **Problem:** in the first acceptance run, all three Haiku repetitions ended right after
  submitting their bootstrap proposals ("a human reviewer must approve them"). They did
  not wait, although the system prompt asked them to check again. Agent mode then measured
  bootstrap only.
- **Fix:** when an agent run ends, the reviewer reviews what is pending. If it approved
  something, the runner **resumes the same session** with the reviewer's fixed message
  (`prompts/agent_continue_v1.md`), as a person would. This repeats up to `max_rounds`
  (default 3) times, within the same time and cost budgets. The message says nothing
  about the data.

### Budgets and figures

- **Enforced by the bench, per repetition:** `max_cost_usd` (default 0.75, checked against
  the OpenRouter key's usage every review interval) and `timeout_minutes` (default 30).
  Hitting either stops the agent cleanly, and the run is scored on what was built.
- **`max_turns`** is passed to the CLI, but it counts conversation turns, not tool calls,
  and did not bind.
- **Recorded:** rounds, assistant turns, seconds, tool calls, tokens and billed cost.
  Prompt caching splits input tokens into new, cache-write and cache-read; the report
  shows their sum and the cached part.

### Transcript leakage (FR-BEN-07)

- **Before the agent starts:** the runner-authored prompts must contain no gold
  definition (≥ 40 characters) and no multi-word gold label. Single words such as
  "person" are ordinary task words and are not checked.
- **After the run,** gold definitions found in the transcript are classified:
  - **in a prompt:** leak;
  - **in a tool result:** allowed only when it is documented lake metadata of the level;
    otherwise a leak through the stack;
  - **in the model's own words first:** prior knowledge (OMOP is public), counted but not
    a leak.

  A leak fails the run.

### Acceptance run (OMOP L2, `anthropic/claude-haiku-5.5`, 3 repetitions, before review rounds)

| Rep | Agent | Cost (USD) | S1 terms | S5 classes | S5 object props | S5 datatype props | Leakage |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | completed, 125 s | 0.30 | 0.208 | 1.000 | 0.429 | 0.745 | pass |
| 2 | completed, 181 s | 0.53 | 0.208 | 1.000 | 0.284 | 0.745 | pass |
| 3 | completed, 153 s | 0.39 | 0.208 | 1.000 | 0.877 | 0.745 | pass |

- **Totals:** 8.6 minutes and US$ 1.22.
- **Variance:** object properties have mean 0.530 and std 0.309; every other stage metric
  has std 0.
- **Why it varies:** the agent splits the scan (finding 6), and relations across the
  pieces are refused. Only repetition 3 kept them all.
- **Leakage:** in each repetition, 148 gold definitions reached the transcript, all from L2
  lake comments (allowed); none came from the prompts or the model's prior knowledge.

### Review rounds, validation (`qwen/qwen3.7-flash`, 1 repetition)

- **Run:** 3 rounds, 166 turns, 9 minutes and US$ 0.20; 24 proposals reviewed.
- **Beyond bootstrap:** the agent went past bootstrap. It made 8 realizations, so the SHACL
  data check ran for the first time (80 instances, 100 % conform), and 14 hierarchy
  proposals.
- **No taxonomy:** none of the hierarchy proposals applied (finding 5).

### Acceptance re-run with review rounds (OMOP L2, Haiku 5.5, 3 repetitions)

| Rep | Agent | Rounds | Cost (USD) | Reviews applied | Realizations | S5 object props | S5 datatype props |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | completed | 2 | 0.28 | 1 | 1 | 0.000 | 0.000 |
| 2 | budget exhausted | 3 | 0.84 | 13 | 75 | 0.296 | 0.745 |
| 3 | completed | 3 | 0.68 | 6 | 35 | 0.877 | 0.745 |

- **Totals:** 11.6 minutes and US$ 1.80. Every transcript passed the leakage check.
- **Rounds matter:** they let the agent go on to realizations (75 and 35).
- **What they did not change:**
  - The MAP column metric stays 0, because Lakeloom realizes columns on the table's
    concept while the gold maps each column to a field term (`other:column_as_attribute`).
  - Haiku never attempted a hierarchy.
- **Repetition 1:** `propose_from_scan` failed on the agent's partial scans several times
  (finding 6). The agent then gave up on it and proposed bare concepts by hand, so the
  repetition has no properties.
- **Budget overshoot:** the cost guard reads OpenRouter usage once per review interval
  (15 s), so a run can overshoot `max_cost_usd` by one interval's spend (repetition 2:
  US$ 0.84 for a US$ 0.75 budget).

### Findings (added)

5. **Name collisions surface only at approval, with a misleading code.** An agent's
   `propose_add_hierarchy` creates broader terms with spaced names ("Payer Plan Period",
   "Provider") that collide with existing concepts (`PayerPlanPeriod`). The proposal is
   accepted. Approval then fails in OpenMetadata (`A term with the name … already
   exists`), and Lakeloom reports this as `upstream_unavailable`. Duplicate detection does
   not normalise names, and the error code points at the wrong cause.
6. **A whole-catalog scan is too large for an agent.** The `scan_lake_source` result for
   35 OMOP tables with profiles exceeds what the Claude Code CLI returns inline. The CLI
   saves it to a file the agent cannot read, so the agent loses the `scan_id` and
   re-scans in pieces. `propose_from_scan` on a piece then refuses relations to concepts
   of other pieces (finding 1 again). A compact scan result (summary plus `scan_id`,
   records on request) would avoid this.

## B5: findings and regression (2026-12-13)

### Findings (FR-BEN-26, FR-BEN-27)

- **Classification:** `report/findings.py` gives every miss (gold item not matched,
  relaxed alignment) and every false positive one root cause, by first-match rules
  documented in the module. It uses the spec's causes plus sub-causes of `other` where a
  rule knows more (`other:column_as_attribute`, `other:no_realizations`,
  `other:column_not_realized`, `other:fk_column_as_attribute`,
  `other:grouping_not_inferred`).
- **Weighting:**
  - A finding that stands for many items (no realization at all: every gold column) has
    a weight.
  - An agent stopped by its budget adds **one** `budget_exhausted` finding for the run;
    its misses keep their own causes, since marking every miss "budget" hid the real
    ones.
  - A failed run makes its misses `tool_error`.
- **Grouping and ranking:** findings are grouped by (dataset, track, stage, metric, side,
  cause) and ranked by the F1 gain if the group alone were fixed, averaged over the runs
  it appears in. Each group gets a finding id `BF-<date>-<n>`, the suspected component
  (stage-specific where it differs: a missing hierarchy points at `core/taxonomy`, a
  missing relation at `core/mapper R-FK`), a proposed improvement and the requirement ids.
- **Sessions:** `findings` takes several sessions and merges them. It writes
  `docs/backlog/bench-findings-<date>.md` and `findings.json` per session, and never edits
  product code.

### Comparison and gate (FR-BEN-29, spec §9)

- **`compare a b`:** every F1 the two sessions share. Different scorer or gold versions
  are refused unless `--force`, and a forced comparison says so.
- **Baselines:** `benchmarks/semantic/baselines/<dataset>.json` holds scores only: every
  strict and relaxed F1 of the deterministic runs, per level and track, with the scorer
  and gold versions.
- **`baseline check`:**
  - **Fails** (exit 1) when a deterministic **strict** F1 drops by more than 0.02 below
    the baseline, **or disappears** (failed run, skipped track) for a level the session
    ran.
  - **Ignores** levels the session did not run.
  - Agent scores never gate.
- **Committed baselines:** OMOP from session `20261213-175517-adhoc` and NPD from
  `20261213-180943-adhoc`, deterministic, L0–L3, scorer 1, gold `omop-1` / `npd-1`.

### Artificial regression (acceptance)

1. **Disable the rule:** in a throwaway worktree on branch `scratch/no-fk-rule` (never
   pushed, deleted afterwards), `core/mapper.py`'s R-FK function returned no relations.
   The `lakeloom:dev` image was built from that worktree and the Lakeloom container
   restarted.
2. **Run with the rule off:** `run omop --levels L1` then `baseline check latest` gave
   `REGRESSION: omop L1 deterministic schema 5_ontology.object_properties_strict.f1:
   0.8768 -> 0.0`, exit code 1.
3. **Restore:** the image was rebuilt from the real code. The same run and check passed
   again (22 scores compared).

### Runner fix found while baselining

`create_release` right after the last approval can be refused with "approved changes …
are not in Git yet": the Git publication is asynchronous, and NPD's is large. The release
step now retries every 10 s while that is the reason, for up to 5 minutes, and records
`waited_for_git_seconds` (up to 40 s for NPD).

### CI (NFR-BEN-10)

The `.github/workflows/bench.yml` workflow (`Semantic benchmark`):

- **Triggers:** manual, plus a nightly schedule that runs only when the repository variable
  `BENCH_NIGHTLY` is `true`.
- **Steps:** start the stack with the bench overlay, run the quick profile, then
  `baseline check`.
- **Output:** uploads report, results and findings. Agent mode never runs in CI.

### First full run (deviation)

The spec asks for the `full` profile once after B5. Its agent part (two datasets, four
levels, three repetitions: 24 agent runs) would cost about US$ 15 at the measured Haiku
prices, more than the owner's OpenRouter budget. The first "full" record is therefore:

- the deterministic sessions of both datasets at every level;
- the OMOP L2 agent session (3 repetitions, with review rounds).

Their reports are in `benchmarks/semantic/reports/` and their merged findings in
`docs/backlog/bench-findings-2026-12-13.md` (28 groups).

The top groups:

- no realizations from `propose_from_scan` (MAP empty);
- no hierarchy at all;
- no relations without declared keys;
- columns modelled as attributes instead of terms;
- vocabulary values not used;
- NPD abbreviations.

## B6: stretch items (2026-12-13)

### LLM judge for definitions (FR-BEN-23): done

- **What:** `lakeloom-bench judge <session>` rates, for every aligned term pair where both
  sides have a definition, how well the predicted definition conveys the gold one, on a
  1–5 rubric (`prompts/judge_definitions_v1.md`).
- **How it runs:**
  - through OpenRouter's chat API, temperature 0, ten pairs per request, default judge
    `anthropic/claude-haiku-5.5`;
  - ratings are cached by (model, rubric version, both texts) in
    `.bench-data/judge-cache.json`, so a repeat costs nothing and gives the same scores.
- **Where results go:** `judge.json` and a report section labelled "LLM-judged". They never
  enter `results.json`, the aggregates or the gate.
- **First results (US$ 0.002):**
  - OMOP deterministic L0/L1 mean 1.0 (template definitions);
  - L2/L3 mean 5.0 (the lake comment is the CDM text);
  - Haiku agent repetition 1 mean 3.9, where it wrote its own definitions; repetitions
    2–3 mean 5.0.
- **Cost figure:** OpenRouter's usage counter lags, so the recorded cost is approximate and
  floored at zero.

### Synthea scale-up: not done

At the pinned EunomiaDatasets commit, the only Synthea dataset is `Synthea27Nj_5.4.zip`
(3.3 MB, CDM 5.4). It is smaller than GiBleed. The `synthea-heart-10k` the spec mentions is
not published there, so a volume test has no dataset to run on. A larger Synthea export
could be added later as a new manifest entry, with the CDM 5.4 specification.

### Ontop query answering (FR-BEN-22): not done

Answering the NPD queries over Lakeloom's model needs two things:

- R2RML generated from Lakeloom's realizations;
- the queries' vocabulary rewritten to the model's IRIs through the alignment.

Deterministic runs create no realizations (finding 2), so every query would return
nothing, and the agent runs realize only some tables. The item becomes meaningful once
`propose_from_scan` realizes table concepts. It is left for then.

## Follow-up: realization pass and long calls (2026-12-13)

- **Realization pass.** Finding 2 was partly the runner's: Lakeloom realizes the tables
  and columns of approved concepts when the same scan is proposed a **second** time
  (`R-DEDUPE`, ADR 0012). The deterministic runner now does that pass and approves it.
  - MAP table coverage goes from 0 to 1.0 on both datasets, at every level.
  - The SHACL data check now runs: 329 OMOP and 1383 NPD instances, all conforming.
  - Strict F1 scores do not change. Column→term stays 0 because Lakeloom realizes a column
    on its table's concept, while the gold expects a field term (`column_as_attribute`).
  - OMOP L2 showed 0.90 of columns realized in one run; Lakeloom's 60 s model cache
    probably still served the model as it was before the approval.
  - The Lakeloom side, `get_next_steps` pointing at `build_map` instead of
    `propose_from_scan`, is fixed in #48.
- **Token renewal.** Approving NPD's realization proposal takes about 100 s, which is long
  enough for a 5-minute dev token to expire before the MCP session's last requests. The
  client now renews a token whenever less than 270 s of its life is left. Failures inside
  anyio task groups are unwrapped, so the recorded error names the real cause.
- **Baselines** re-promoted from sessions `20261213-201251-adhoc` (OMOP) and
  `20261213-214327-adhoc` (NPD).
