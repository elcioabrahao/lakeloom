# Benchmark findings, 2026-12-13

From session(s) `20261213-175517-adhoc, 20261213-180943-adhoc, 20261213-174321-agent` (`lakeloom-bench findings`, FR-BEN-27). Each group is a set of misses or false positives that share a root cause, ranked by the F1 gain if the group alone were fixed (relaxed alignment, mean over the runs it appears in). This file is input for improvement pull requests; it does not change product code.

| # | Cause | Dataset / track | Stage · metric | Side | Items | F1 gain | Suspected component |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | `other:no_realizations` | npd / schema | 2_map · column_mappings | missed | 2296 | 1.000 | core/proposals propose_from_scan (realizations) |
| 2 | `other:no_realizations` | omop / schema | 2_map · column_mappings | missed | 1745 | 1.000 | core/proposals propose_from_scan (realizations) |
| 3 | `missing_relation` | omop / value | 3_taxonomy · edges | missed | 931 | 1.000 | core/taxonomy (no deterministic hierarchy) |
| 4 | `missing_relation` | npd / schema | 3_taxonomy · edges | missed | 628 | 1.000 | core/taxonomy (no deterministic hierarchy) |
| 5 | `missing_relation` | omop / schema | 3_taxonomy · edges | missed | 245 | 1.000 | core/taxonomy (no deterministic hierarchy) |
| 6 | `no_key` | omop / schema | 5_ontology · object_properties | missed | 121 | 1.000 | core/mapper R-FK |
| 7 | `no_key` | npd / schema | 5_ontology · object_properties | missed | 88 | 1.000 | core/mapper R-FK |
| 8 | `other:column_not_realized` | omop / schema | 2_map · column_mappings | missed | 690 | 0.989 | core/proposals realizations / the agent's coverage |
| 9 | `value_level_semantics` | omop / value | 1_vocabulary · terms | missed | 2835 | 0.959 | core/vocabulary (harvest_vocabulary_candidates) and profiles |
| 10 | `missing_relation` | omop / schema | 5_ontology · object_properties | missed | 198 | 0.800 | core/mapper R-FK / core/taxonomy |
| 11 | `other:column_as_attribute` | omop / schema | 1_vocabulary · terms | missed | 1560 | 0.782 | core/mapper (column → attribute rule) |
| 12 | `missing_relation` | npd / schema | 5_ontology · object_properties | missed | 180 | 0.461 | core/mapper R-FK / core/taxonomy |
| 13 | `other` | npd / schema | 1_vocabulary · terms | missed | 376 | 0.453 | unclassified |
| 14 | `abbreviated_name` | npd / schema | 1_vocabulary · terms | missed | 360 | 0.439 | core/mapper naming (R-TABLE, R-COLUMN) and core/dedupe |
| 15 | `wrong_domain_range` | omop / schema | 5_ontology · object_properties | missed | 23 | 0.238 | core/mapper R-FK |

## 1. `other:no_realizations`: 2296 missed in npd schema, 2_map column_mappings

- **Finding id:** `BF-2026-12-13-01`
- **Runs:** npd_l0_deterministic_r1, npd_l1_deterministic_r1, npd_l2_deterministic_r1, npd_l3_deterministic_r1
- **Suspected component:** core/proposals propose_from_scan (realizations)
- **Proposed improvement:** Realize each table-derived concept on its source table when proposing from a scan.
- **Requirements:** FR-PRO-01, FR-CTX-05
- **Examples:**
  - `574 columns`: the model realizes no table or column
  - `574 columns`: the model realizes no table or column
  - `574 columns`: the model realizes no table or column
  - `574 columns`: the model realizes no table or column

## 2. `other:no_realizations`: 1745 missed in omop schema, 2_map column_mappings

- **Finding id:** `BF-2026-12-13-02`
- **Runs:** omop_l0_deterministic_r1, omop_l1_deterministic_r1, omop_l2_agent_r1, omop_l2_deterministic_r1, omop_l3_deterministic_r1
- **Suspected component:** core/proposals propose_from_scan (realizations)
- **Proposed improvement:** Realize each table-derived concept on its source table when proposing from a scan.
- **Requirements:** FR-PRO-01, FR-CTX-05
- **Examples:**
  - `349 columns`: the model realizes no table or column
  - `349 columns`: the model realizes no table or column
  - `349 columns`: the model realizes no table or column
  - `349 columns`: the model realizes no table or column
  - `349 columns`: the model realizes no table or column

## 3. `missing_relation`: 931 missed in omop value, 3_taxonomy edges

- **Finding id:** `BF-2026-12-13-03`
- **Runs:** omop_l0_deterministic_r1, omop_l1_deterministic_r1, omop_l2_agent_r1, omop_l2_agent_r2, omop_l2_agent_r3, omop_l2_deterministic_r1, omop_l3_deterministic_r1
- **Suspected component:** core/taxonomy (no deterministic hierarchy)
- **Proposed improvement:** Propose broader terms from data: table tags and schemas, name prefixes, ancestor tables in the lake (e.g. concept_ancestor), subset relations between key sets.
- **Requirements:** FR-TAX-*
- **Examples:**
  - `concept:1107882 -> concept:1107830`
  - `concept:1115171 -> concept:1115008`
  - `concept:1127078 -> concept:1125315`
  - `concept:1127433 -> concept:1125315`
  - `concept:1150771 -> concept:1150770`

## 4. `missing_relation`: 628 missed in npd schema, 3_taxonomy edges

- **Finding id:** `BF-2026-12-13-04`
- **Runs:** npd_l0_deterministic_r1, npd_l1_deterministic_r1, npd_l2_deterministic_r1, npd_l3_deterministic_r1
- **Suspected component:** core/taxonomy (no deterministic hierarchy)
- **Proposed improvement:** Propose broader terms from data: table tags and schemas, name prefixes, ancestor tables in the lake (e.g. concept_ancestor), subset relations between key sets.
- **Requirements:** FR-TAX-*
- **Examples:**
  - `class:AbandonedWell -> class:Well`
  - `class:AppraisalWell -> class:ExplorationWell`
  - `class:AppraisalWellbore -> class:Wellbore`
  - `class:AssociatedGas -> class:Gas`
  - `class:AwardArea -> class:Area`

## 5. `missing_relation`: 245 missed in omop schema, 3_taxonomy edges

- **Finding id:** `BF-2026-12-13-05`
- **Runs:** omop_l0_deterministic_r1, omop_l1_deterministic_r1, omop_l2_agent_r1, omop_l2_agent_r2, omop_l2_agent_r3, omop_l2_deterministic_r1, omop_l3_deterministic_r1
- **Suspected component:** core/taxonomy (no deterministic hierarchy)
- **Proposed improvement:** Propose broader terms from data: table tags and schemas, name prefixes, ancestor tables in the lake (e.g. concept_ancestor), subset relations between key sets.
- **Requirements:** FR-TAX-*
- **Examples:**
  - `table:care_site -> category:health_system_data`
  - `table:cdm_source -> category:metadata`
  - `table:concept -> category:vocabulary`
  - `table:concept_ancestor -> category:vocabulary`
  - `table:concept_class -> category:vocabulary`

## 6. `no_key`: 121 missed in omop schema, 5_ontology object_properties

- **Finding id:** `BF-2026-12-13-06`
- **Runs:** omop_l0_deterministic_r1
- **Suspected component:** core/mapper R-FK
- **Proposed improvement:** Infer candidate relations without declared keys: name patterns (<table>_id), value inclusion from profiles.
- **Requirements:** FR-PRO-01
- **Examples:**
  - `prop:care_site.location_id`: class:care_site -> class:location
  - `prop:care_site.place_of_service_concept_id`: class:care_site -> class:concept
  - `prop:concept.concept_class_id`: class:concept -> class:concept_class
  - `prop:concept.domain_id`: class:concept -> class:domain
  - `prop:concept.vocabulary_id`: class:concept -> class:vocabulary

## 7. `no_key`: 88 missed in npd schema, 5_ontology object_properties

- **Finding id:** `BF-2026-12-13-07`
- **Runs:** npd_l0_deterministic_r1
- **Suspected component:** core/mapper R-FK
- **Proposed improvement:** Infer candidate relations without declared keys: name patterns (<table>_id), value inclusion from profiles.
- **Requirements:** FR-PRO-01
- **Examples:**
  - `prop:DSTForWellbore`: C:WellboreDrillStemTest -> C:Wellbore
  - `prop:LOTForWellbore`: C:WellboreCasingAndLeakoffTest -> C:Wellbore
  - `prop:baaLicensee`: C:BAALicensee -> C:Company
  - `prop:baaOperatorCompany`: C:BAA -> C:Company
  - `prop:baaTransferCompany`: C:BAATransfer -> C:Company

## 8. `other:column_not_realized`: 690 missed in omop schema, 2_map column_mappings

- **Finding id:** `BF-2026-12-13-08`
- **Runs:** omop_l2_agent_r2, omop_l2_agent_r3
- **Suspected component:** core/proposals realizations / the agent's coverage
- **Proposed improvement:** Realize every scanned column whose concept exists (bulk realization from a scan), instead of one propose_realization call per asset.
- **Requirements:** FR-CTX-05
- **Examples:**
  - `care_site.care_site_id`: the model realizes other columns, not this one
  - `care_site.care_site_name`: the model realizes other columns, not this one
  - `care_site.care_site_source_value`: the model realizes other columns, not this one
  - `care_site.location_id`: the model realizes other columns, not this one
  - `care_site.place_of_service_concept_id`: the model realizes other columns, not this one

## 9. `value_level_semantics`: 2835 missed in omop value, 1_vocabulary terms

- **Finding id:** `BF-2026-12-13-09`
- **Runs:** omop_l0_deterministic_r1, omop_l1_deterministic_r1, omop_l2_agent_r1, omop_l2_agent_r2, omop_l2_agent_r3, omop_l2_deterministic_r1, omop_l3_deterministic_r1
- **Suspected component:** core/vocabulary (harvest_vocabulary_candidates) and profiles
- **Proposed improvement:** Recognise reference/vocabulary tables and offer their values (top-k, hierarchies in ancestor tables) as vocabulary candidates.
- **Requirements:** FR-PRO-01, FR-VOC-01
- **Examples:**
  - `concept:8507`: MALE (CONCEPT.csv#8507 Gender:M)
  - `concept:8532`: FEMALE (CONCEPT.csv#8532 Gender:F)
  - `concept:9201`: Inpatient Visit (CONCEPT.csv#9201 Visit:IP)
  - `concept:28060`: Streptococcal sore throat (CONCEPT.csv#28060 SNOMED:43878008)
  - `concept:30753`: Esophagitis (CONCEPT.csv#30753 SNOMED:16761005)

## 10. `missing_relation`: 198 missed in omop schema, 5_ontology object_properties

- **Finding id:** `BF-2026-12-13-10`
- **Runs:** omop_l2_agent_r1, omop_l2_agent_r2
- **Suspected component:** core/mapper R-FK / core/taxonomy
- **Proposed improvement:** Propose relations and hierarchy deterministically where the data shows them (keys, shared columns, tags).
- **Requirements:** FR-PRO-01, FR-TAX-*
- **Examples:**
  - `prop:care_site.location_id`: class:care_site -> class:location
  - `prop:care_site.place_of_service_concept_id`: class:care_site -> class:concept
  - `prop:concept.concept_class_id`: class:concept -> class:concept_class
  - `prop:concept.domain_id`: class:concept -> class:domain
  - `prop:concept.vocabulary_id`: class:concept -> class:vocabulary

## 11. `other:column_as_attribute`: 1560 missed in omop schema, 1_vocabulary terms

- **Finding id:** `BF-2026-12-13-11`
- **Runs:** omop_l0_deterministic_r1, omop_l1_deterministic_r1, omop_l2_agent_r2, omop_l2_agent_r3, omop_l2_deterministic_r1, omop_l3_deterministic_r1
- **Suspected component:** core/mapper (column → attribute rule)
- **Proposed improvement:** Offer business columns as vocabulary terms too (glossary entries for attributes), or document that columns are attributes by design.
- **Requirements:** FR-PRO-01, FR-VOC-*
- **Examples:**
  - `field:address_1`: column address_1 is an attribute
  - `field:address_2`: column address_2 is an attribute
  - `field:admitting_source_value`: column admitting_source_value is an attribute
  - `field:amount_allowed`: column amount_allowed is an attribute
  - `field:amount_unit_concept_id`: column amount_unit_concept_id is an attribute

## 12. `missing_relation`: 180 missed in npd schema, 5_ontology object_properties

- **Finding id:** `BF-2026-12-13-12`
- **Runs:** npd_l1_deterministic_r1, npd_l2_deterministic_r1, npd_l3_deterministic_r1
- **Suspected component:** core/mapper R-FK / core/taxonomy
- **Proposed improvement:** Propose relations and hierarchy deterministically where the data shows them (keys, shared columns, tags).
- **Requirements:** FR-PRO-01, FR-TAX-*
- **Examples:**
  - `prop:LOTForWellbore`: C:WellboreCasingAndLeakoffTest -> C:Wellbore
  - `prop:baaOperatorCompany`: C:BAA -> C:Company
  - `prop:belongsToWell`: C:Wellbore -> C:Well
  - `prop:containsWellbore`: C:Block -> C:Wellbore
  - `prop:coordinateForSurvey`: C:SeismicSurveyCoordinate -> C:SeismicSurvey

## 13. `other`: 376 missed in npd schema, 1_vocabulary terms

- **Finding id:** `BF-2026-12-13-13`
- **Runs:** npd_l0_deterministic_r1, npd_l1_deterministic_r1, npd_l2_deterministic_r1, npd_l3_deterministic_r1
- **Suspected component:** unclassified
- **Proposed improvement:** Inspect the examples.
- **Requirements:** -
- **Examples:**
  - `class:AbandonedWell`: AbandonedWell
  - `class:Agent`: Agent
  - `class:AppraisalWell`: AppraisalWell
  - `class:Area`: Area
  - `class:AreaFee`: AreaFee

## 14. `abbreviated_name`: 360 missed in npd schema, 1_vocabulary terms

- **Finding id:** `BF-2026-12-13-14`
- **Runs:** npd_l0_deterministic_r1, npd_l1_deterministic_r1, npd_l2_deterministic_r1, npd_l3_deterministic_r1
- **Suspected component:** core/mapper naming (R-TABLE, R-COLUMN) and core/dedupe
- **Proposed improvement:** Expand known abbreviations and prefixes in table/column names before naming concepts and matching them (a per-source abbreviation list, or one learned from comments).
- **Requirements:** FR-PRO-01, FR-PRO-02
- **Examples:**
  - `class:AppraisalWellbore`: wlbDateUpdated vs AppraisalWellbore
  - `class:BlowoutWellbore`: wlbDateUpdated vs BlowoutWellbore
  - `class:ConcreteStructureFacility`: fclEwDeg vs ConcreteStructureFacility
  - `class:Condeep3ShaftsFacility`: fclEwDeg vs Condeep3ShaftsFacility
  - `class:Condeep4ShaftsFacility`: fclEwDeg vs Condeep4ShaftsFacility

## 15. `wrong_domain_range`: 23 missed in omop schema, 5_ontology object_properties

- **Finding id:** `BF-2026-12-13-15`
- **Runs:** omop_l2_agent_r2
- **Suspected component:** core/mapper R-FK
- **Proposed improvement:** Check relation domain and range against the referenced tables' concepts.
- **Requirements:** FR-PRO-01
- **Examples:**
  - `prop:concept_relationship.concept_id_1`: class:concept_relationship -> class:concept
  - `prop:concept_relationship.concept_id_2`: class:concept_relationship -> class:concept
  - `prop:payer_plan_period.payer_concept_id`: class:payer_plan_period -> class:concept
  - `prop:payer_plan_period.plan_concept_id`: class:payer_plan_period -> class:concept
  - `prop:payer_plan_period.sponsor_concept_id`: class:payer_plan_period -> class:concept

13 smaller groups are left out; see `findings.json` in the session.
