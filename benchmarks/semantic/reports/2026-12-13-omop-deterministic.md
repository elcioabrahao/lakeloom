# Lakeloom semantic benchmark: session `20261213-175517-adhoc`

Profile: `none` · scorer 1 · gold omop omop-1 · Lakeloom `2b0984aa5639f7544296e11ba858b7cd866f7e7f` (dirty)

## Summary

Strict / relaxed F1 per stage, schema track; S6 is the release check (pass/fail).

| Run | Status | S1 terms | S2 column→term | S3 BT/NT edges | S4 related | S5 classes | S5 object props | S5 datatype props | S6 release |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| omop L0 deterministic #1 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.000 / 0.000 | 0.745 / 0.745 | pass |
| omop L1 deterministic #1 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.877 / 0.877 | 0.745 / 0.745 | pass |
| omop L2 deterministic #1 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.877 / 0.877 | 0.745 / 0.745 | pass |
| omop L3 deterministic #1 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.877 / 0.877 | 0.745 / 0.745 | pass |

Value track (OMOP vocabulary data), strict / relaxed F1:

| Run | S1 terms | S3 BT/NT edges | S4 related | S4 synonyms |
| --- | --- | --- | --- | --- |
| omop L0 deterministic #1 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| omop L1 deterministic #1 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| omop L2 deterministic #1 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| omop L3 deterministic #1 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |

## How to read this

- Approvals were automatic: the runner approved every proposal as the dev stack's human reviewer `alice` (FR-BEN-13); the agent never reviews.
- Profile samples were on for the bench stack (NFR-BEN-04): Lakeloom has no per-source switch, so LAKELOOM_PROFILE_SAMPLES is set stack-wide; PII.* columns stay withheld.
- The bench stack sets LAKELOOM_MAX_PROPOSAL_OPS=5000 so a catalog is one proposal part: with the default, parts whose relations point at a later part cannot be approved (finding, ADR 0019 B2).
- Deterministic mode uses only Lakeloom's rules: `propose_from_scan` creates no realizations, so the MAP (stage 2) and the SHACL data check stay empty in that mode.
- Agent mode: an LLM agent (model and budgets in the run metadata) drives Lakeloom over MCP from Lakeloom's own bootstrap_data_product and build_ontology prompts; the dev reviewer approves what it submits while it works. Agent scores never gate.
- Strict F1 counts alignment tiers 1-2 (equal or synonym labels), relaxed tiers 1-4 (adds token overlap and shared columns). `—` means not measurable.

## omop L0 deterministic #1

### Track `schema`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
- **2 map**
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - columns_realized: 0.000
  - table_coverage: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - depth_gold: 1
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **5 ontology**
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - datatype_accuracy: 0.855
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - object_properties_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 121 gold)
  - object_properties_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 121 gold)
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - shacl: data_pass_rate —, instances 0, node_shapes 35, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances, shapes_parse yes
  - validate_model: conforms yes

### Track `value`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 0.000
  - synonym_recall: 0.000
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
- **3 taxonomy**
  - depth_gold: 2
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **4 thesaurus**
  - deprecated_concepts: 0
  - related_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 1 gold)
  - related_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 1 gold)
  - scope_note_coverage: 0.000
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 5.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 16.920 s: clean 0.9 s, create_model 0.12 s, exports 5.13 s, propose 0.6 s, release 5.38 s, review 3.71 s, scan 0.98 s, stage_tools 0.1 s
- proposals 1, operations 419, approvals 1, rejections 0; peak Lakeloom memory 1016.000 MiB
- MCP calls: 43 (assess_realization_coverage 1, assess_taxonomy_coverage 1, build_map 1, create_model 2, create_release 2, discard_proposal 1, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 1, resource:shapes.ttl 1, review_proposal 2, scan_lake_source 1, submit_proposal 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 1

## omop L1 deterministic #1

### Track `schema`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
- **2 map**
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - columns_realized: 0.000
  - table_coverage: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - depth_gold: 1
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **5 ontology**
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - datatype_accuracy: 0.855
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - object_properties_relaxed: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_properties_strict: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - shacl: data_pass_rate —, instances 0, node_shapes 35, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances, shapes_parse yes
  - validate_model: conforms yes

### Track `value`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 0.000
  - synonym_recall: 0.000
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
- **3 taxonomy**
  - depth_gold: 2
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **4 thesaurus**
  - deprecated_concepts: 0
  - related_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - related_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - scope_note_coverage: 0.000
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 1.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 18.450 s: clean 0.2 s, create_model 0.24 s, exports 5.74 s, propose 0.76 s, release 4.88 s, review 5.65 s, scan 0.88 s, stage_tools 0.1 s
- proposals 1, operations 600, approvals 1, rejections 0; peak Lakeloom memory 1019.000 MiB
- MCP calls: 42 (assess_realization_coverage 1, assess_taxonomy_coverage 1, build_map 1, create_model 2, create_release 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 1, resource:shapes.ttl 1, review_proposal 2, scan_lake_source 1, submit_proposal 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: none

## omop L2 deterministic #1

### Track `schema`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 1.000
  - synonym_recall: —
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
- **2 map**
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - columns_realized: 0.000
  - table_coverage: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - depth_gold: 1
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **5 ontology**
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - datatype_accuracy: 0.855
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - object_properties_relaxed: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_properties_strict: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - shacl: data_pass_rate —, instances 0, node_shapes 35, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances, shapes_parse yes
  - validate_model: conforms yes

### Track `value`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 1.000
  - synonym_recall: 0.000
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
- **3 taxonomy**
  - depth_gold: 2
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **4 thesaurus**
  - deprecated_concepts: 0
  - related_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - related_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - scope_note_coverage: 0.000
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 14.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 25.100 s: clean 1.42 s, create_model 0.15 s, exports 8.07 s, propose 0.87 s, release 7.01 s, review 6.45 s, scan 0.9 s, stage_tools 0.23 s
- proposals 1, operations 600, approvals 1, rejections 0; peak Lakeloom memory 1035.300 MiB
- MCP calls: 47 (assess_realization_coverage 1, assess_taxonomy_coverage 1, build_map 1, create_model 2, create_release 2, discard_proposal 5, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 1, resource:shapes.ttl 1, review_proposal 2, scan_lake_source 1, submit_proposal 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 5

## omop L3 deterministic #1

### Track `schema`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 1.000
  - synonym_recall: —
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
- **2 map**
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - columns_realized: 0.000
  - table_coverage: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - depth_gold: 1
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **5 ontology**
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - datatype_accuracy: 0.855
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - object_properties_relaxed: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_properties_strict: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - shacl: data_pass_rate —, instances 0, node_shapes 35, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances, shapes_parse yes
  - validate_model: conforms yes

### Track `value`

- **1 vocabulary**
  - definition_coverage: 1.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - substantive_definition_coverage: 1.000
  - synonym_recall: 0.000
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
- **3 taxonomy**
  - depth_gold: 2
  - depth_predicted: 0
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
- **4 thesaurus**
  - deprecated_concepts: 0
  - related_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - related_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - scope_note_coverage: 0.000
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 1.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 21.240 s: clean 0.21 s, create_model 0.15 s, exports 6.47 s, propose 0.89 s, release 5.91 s, review 6.59 s, scan 0.91 s, stage_tools 0.11 s
- proposals 1, operations 600, approvals 1, rejections 0; peak Lakeloom memory 1035.300 MiB
- MCP calls: 42 (assess_realization_coverage 1, assess_taxonomy_coverage 1, build_map 1, create_model 2, create_release 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 1, resource:shapes.ttl 1, review_proposal 2, scan_lake_source 1, submit_proposal 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: none

## Findings

Root-cause classification of misses arrives with milestone B5 (`lakeloom-bench findings`). Per-run alignments are in `<run>/alignment.json`.
