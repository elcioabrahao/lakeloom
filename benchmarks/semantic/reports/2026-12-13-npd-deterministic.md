# Lakeloom semantic benchmark: session `20261213-180943-adhoc`

Profile: `none` · scorer 1 · gold npd npd-1 · Lakeloom `2b0984aa5639f7544296e11ba858b7cd866f7e7f` (dirty)

## Summary

Strict / relaxed F1 per stage, schema track; S6 is the release check (pass/fail).

| Run | Status | S1 terms | S2 column→term | S3 BT/NT edges | S4 related | S5 classes | S5 object props | S5 datatype props | S6 release |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| npd L0 deterministic #1 | completed | 0.135 / 0.192 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 0.135 / 0.192 | 0.000 / 0.000 | 0.019 / 0.055 | pass |
| npd L1 deterministic #1 | completed | 0.135 / 0.192 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 0.135 / 0.192 | 0.102 / 0.181 | 0.019 / 0.055 | pass |
| npd L2 deterministic #1 | completed | 0.135 / 0.192 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 0.135 / 0.192 | 0.102 / 0.181 | 0.019 / 0.055 | pass |
| npd L3 deterministic #1 | completed | 0.135 / 0.192 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 0.135 / 0.192 | 0.102 / 0.181 | 0.019 / 0.055 | pass |

## How to read this

- Approvals were automatic: the runner approved every proposal as the dev stack's human reviewer `alice` (FR-BEN-13); the agent never reviews.
- Profile samples were on for the bench stack (NFR-BEN-04): Lakeloom has no per-source switch, so LAKELOOM_PROFILE_SAMPLES is set stack-wide; PII.* columns stay withheld.
- The bench stack sets LAKELOOM_MAX_PROPOSAL_OPS=5000 so a catalog is one proposal part: with the default, parts whose relations point at a later part cannot be approved (finding, ADR 0019 B2).
- Deterministic mode uses only Lakeloom's rules: `propose_from_scan` creates no realizations, so the MAP (stage 2) and the SHACL data check stay empty in that mode.
- Agent mode: an LLM agent (model and budgets in the run metadata) drives Lakeloom over MCP from Lakeloom's own bootstrap_data_product and build_ontology prompts; the dev reviewer approves what it submits while it works. Agent scores never gate.
- Strict F1 counts alignment tiers 1-2 (equal or synonym labels), relaxed tiers 1-4 (adds token overlap and shared columns). `—` means not measurable.

## npd L0 deterministic #1

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - terms_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - match_tiers_relaxed: 1 19, 2 0, 3 8, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 70, defined_ratio 1.000, deprecated 0, terms 70, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - table_coverage: 0.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 70
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 3
- **5 ontology**
  - classes_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - object_properties_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 88 gold)
  - datatype_properties_strict: P 0.015 · R 0.027 · F1 0.019 (14 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_strict: covered 2, total 52, coverage 0.038
  - classes_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - object_properties_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 88 gold)
  - datatype_properties_relaxed: P 0.043 · R 0.079 · F1 0.055 (41 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_relaxed: covered 4, total 52, coverage 0.077
  - datatype_accuracy: 0.366
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 70, data_pass_rate —, instances 0, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances

### Stage 6: release

- created: yes (version 2.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 523.650 s: clean 1.83 s, create_model 0.12 s, exports 76.02 s, propose 1.55 s, release 236.71 s, review 205.7 s, scan 0.87 s, stage_tools 0.85 s
- proposals 2, operations 1032, approvals 2, rejections 0; peak Lakeloom memory 1086.500 MiB
- MCP calls: 53 (assess_realization_coverage 1, assess_taxonomy_coverage 2, build_map 1, create_model 2, create_release 6, discard_proposal 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 2, resource:shapes.ttl 1, review_proposal 4, scan_lake_source 1, submit_proposal 2, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 6

## npd L1 deterministic #1

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - terms_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - match_tiers_relaxed: 1 19, 2 0, 3 8, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 70, defined_ratio 1.000, deprecated 0, terms 70, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - table_coverage: 0.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 70
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 3
- **5 ontology**
  - classes_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - object_properties_strict: P 0.101 · R 0.102 · F1 0.102 (9 of 89 predicted, 88 gold)
  - datatype_properties_strict: P 0.015 · R 0.027 · F1 0.019 (14 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_strict: covered 3, total 52, coverage 0.058
  - classes_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - object_properties_relaxed: P 0.180 · R 0.182 · F1 0.181 (16 of 89 predicted, 88 gold)
  - datatype_properties_relaxed: P 0.043 · R 0.079 · F1 0.055 (41 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_relaxed: covered 5, total 52, coverage 0.096
  - datatype_accuracy: 0.366
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 70, data_pass_rate —, instances 0, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances

### Stage 6: release

- created: yes (version 2.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 327.170 s: clean 1.8 s, create_model 0.15 s, exports 53.65 s, propose 1.77 s, release 145.78 s, review 122.71 s, scan 0.89 s, stage_tools 0.42 s
- proposals 2, operations 1191, approvals 2, rejections 0; peak Lakeloom memory 1098.800 MiB
- MCP calls: 49 (assess_realization_coverage 1, assess_taxonomy_coverage 2, build_map 1, create_model 2, create_release 2, discard_proposal 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 2, resource:shapes.ttl 1, review_proposal 4, scan_lake_source 1, submit_proposal 2, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 2

## npd L2 deterministic #1

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - terms_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - match_tiers_relaxed: 1 19, 2 0, 3 8, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 70, defined_ratio 1.000, deprecated 0, terms 70, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - table_coverage: 0.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 70
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 3
- **5 ontology**
  - classes_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - object_properties_strict: P 0.101 · R 0.102 · F1 0.102 (9 of 89 predicted, 88 gold)
  - datatype_properties_strict: P 0.015 · R 0.027 · F1 0.019 (14 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_strict: covered 3, total 52, coverage 0.058
  - classes_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - object_properties_relaxed: P 0.180 · R 0.182 · F1 0.181 (16 of 89 predicted, 88 gold)
  - datatype_properties_relaxed: P 0.043 · R 0.079 · F1 0.055 (41 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_relaxed: covered 5, total 52, coverage 0.096
  - datatype_accuracy: 0.366
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 70, data_pass_rate —, instances 0, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances

### Stage 6: release

- created: yes (version 5.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 336.670 s: clean 1.8 s, create_model 0.14 s, exports 55.72 s, propose 1.63 s, release 156.72 s, review 118.54 s, scan 0.9 s, stage_tools 1.22 s
- proposals 2, operations 1191, approvals 2, rejections 0; peak Lakeloom memory 1097.700 MiB
- MCP calls: 50 (assess_realization_coverage 1, assess_taxonomy_coverage 2, build_map 1, create_model 2, create_release 3, discard_proposal 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 2, resource:shapes.ttl 1, review_proposal 4, scan_lake_source 1, submit_proposal 2, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 3

## npd L3 deterministic #1

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - terms_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - match_tiers_relaxed: 1 19, 2 0, 3 8, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 0.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 70, defined_ratio 1.000, deprecated 0, terms 70, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 574 gold)
  - table_coverage: 0.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 70
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 157 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 3
- **5 ontology**
  - classes_strict: P 0.271 · R 0.090 · F1 0.135 (19 of 70 predicted, 211 gold)
  - object_properties_strict: P 0.101 · R 0.102 · F1 0.102 (9 of 89 predicted, 88 gold)
  - datatype_properties_strict: P 0.015 · R 0.027 · F1 0.019 (14 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_strict: covered 3, total 52, coverage 0.058
  - classes_relaxed: P 0.386 · R 0.128 · F1 0.192 (27 of 70 predicted, 211 gold)
  - object_properties_relaxed: P 0.180 · R 0.182 · F1 0.181 (16 of 89 predicted, 88 gold)
  - datatype_properties_relaxed: P 0.043 · R 0.079 · F1 0.055 (41 of 962 predicted, 521 gold)
  - query_vocabulary_coverage_relaxed: covered 5, total 52, coverage 0.096
  - datatype_accuracy: 0.366
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 70, data_pass_rate —, instances 0, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances

### Stage 6: release

- created: yes (version 1.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 271.950 s: clean 1.75 s, create_model 0.12 s, exports 54.58 s, propose 1.75 s, release 92.59 s, review 119.75 s, scan 0.86 s, stage_tools 0.55 s
- proposals 2, operations 1191, approvals 2, rejections 0; peak Lakeloom memory 1109.000 MiB
- MCP calls: 49 (assess_realization_coverage 1, assess_taxonomy_coverage 2, build_map 1, create_model 2, create_release 2, discard_proposal 2, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, harvest_vocabulary_candidates 1, propose_from_scan 2, resource:shapes.ttl 1, review_proposal 4, scan_lake_source 1, submit_proposal 2, validate_map 1, validate_model 1, validate_thesaurus 1)
- errors by code: validation_error 2

## Findings

Root-cause classification of misses arrives with milestone B5 (`lakeloom-bench findings`). Per-run alignments are in `<run>/alignment.json`.
