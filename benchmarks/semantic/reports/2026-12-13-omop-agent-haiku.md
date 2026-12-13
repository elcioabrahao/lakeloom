# Lakeloom semantic benchmark: session `20261213-174321-agent`

Profile: `agent` · scorer 1 · gold omop omop-1 · Lakeloom `2b0984aa5639f7544296e11ba858b7cd866f7e7f`

## Summary

Strict / relaxed F1 per stage, schema track; S6 is the release check (pass/fail).

| Run | Status | S1 terms | S2 column→term | S3 BT/NT edges | S4 related | S5 classes | S5 object props | S5 datatype props | S6 release |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| omop L2 agent #1 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.000 / 0.000 | 0.000 / 0.000 | pass |
| omop L2 agent #2 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.296 / 0.296 | 0.745 / 0.745 | pass |
| omop L2 agent #3 | completed | 0.208 / 0.208 | 0.000 / 0.000 | 0.000 / 0.000 | n/a | 1.000 / 1.000 | 0.877 / 0.877 | 0.745 / 0.745 | pass |

Value track (OMOP vocabulary data), strict / relaxed F1:

| Run | S1 terms | S3 BT/NT edges | S4 related | S4 synonyms |
| --- | --- | --- | --- | --- |
| omop L2 agent #1 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| omop L2 agent #2 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| omop L2 agent #3 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |

## How to read this

- Approvals were automatic: the runner approved every proposal as the dev stack's human reviewer `alice` (FR-BEN-13); the agent never reviews.
- Profile samples were on for the bench stack (NFR-BEN-04): Lakeloom has no per-source switch, so LAKELOOM_PROFILE_SAMPLES is set stack-wide; PII.* columns stay withheld.
- The bench stack sets LAKELOOM_MAX_PROPOSAL_OPS=5000 so a catalog is one proposal part: with the default, parts whose relations point at a later part cannot be approved (finding, ADR 0019 B2).
- Deterministic mode uses only Lakeloom's rules: `propose_from_scan` creates no realizations, so the MAP (stage 2) and the SHACL data check stay empty in that mode.
- Agent mode: an LLM agent (model and budgets in the run metadata) drives Lakeloom over MCP from Lakeloom's own bootstrap_data_product and build_ontology prompts; the dev reviewer approves what it submits while it works. Agent scores never gate.
- Strict F1 counts alignment tiers 1-2 (equal or synonym labels), relaxed tiers 1-4 (adds token overlap and shared columns). `—` means not measurable.

## omop L2 agent #1

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - table_coverage: 0.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 1
- **5 ontology**
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 121 gold)
  - datatype_properties_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 228 gold)
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 121 gold)
  - datatype_properties_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 228 gold)
  - datatype_accuracy: —
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 35, data_pass_rate —, instances 0, realized_tables 0, reason no realized table: no lake rows can be mapped to class instances

### Track `value`

- **1 vocabulary**
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: 0.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 2
- **4 thesaurus**
  - related_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 1 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - related_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 1 gold)
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - scope_note_coverage: 0.000
  - deprecated_concepts: 0
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 11.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 143.820 s: agent 130.39 s, clean 1.83 s, exports 6.61 s, final_review 0.06 s, release 3.86 s, scan 1.07 s
- proposals 1, operations 35, approvals 1, rejections 0; peak Lakeloom memory 1006.000 MiB
- MCP calls: 51 (assess_realization_coverage 1, build_map 1, create_release 2, discard_proposal 1, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, get_proposal 1, list_pending_reviews 12, list_tables 1, resource:shapes.ttl 1, review_proposal 2, scan_lake_source 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- agent `anthropic/claude-haiku-5.5` via https://openrouter.ai/api: completed after 2 rounds, 64 turns, 129.700 s, tokens in 3468992 (cached 3240295) / out 27203, cost 0.281 USD; transcript leakage check: pass
- agent tool calls: create_model 2, describe_table 35, diff_proposal 1, get_next_steps 3, get_proposal 1, list_models 1, list_tables 1, propose_add_concepts 1, propose_from_scan 8, propose_realization 1, scan_lake_source 7, submit_proposal 1
- errors by code: validation_error 1

## omop L2 agent #2

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - column_mappings_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 349 gold)
  - table_coverage: 1.000
  - columns_realized: 0.000
  - validate_map: errors 0, warnings 35
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 1
- **5 ontology**
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_strict: P 1.000 · R 0.174 · F1 0.296 (21 of 21 predicted, 121 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_relaxed: P 1.000 · R 0.174 · F1 0.296 (21 of 21 predicted, 121 gold)
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_accuracy: 0.855
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 35, data_pass_rate 1.000, instances 329, realized_tables 35, violating_instances 0

### Track `value`

- **1 vocabulary**
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: 0.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 2
- **4 thesaurus**
  - related_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 14 predicted, 1 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - related_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 14 predicted, 1 gold)
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - scope_note_coverage: 0.000
  - deprecated_concepts: 0
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 12.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 282.940 s: agent 268.95 s, clean 2.37 s, exports 6.42 s, final_review 0.15 s, release 4.03 s, scan 1.02 s
- proposals 13, operations 501, approvals 13, rejections 0; peak Lakeloom memory 1003.000 MiB
- MCP calls: 97 (assess_realization_coverage 1, build_map 1, create_release 2, discard_proposal 3, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, get_proposal 13, list_pending_reviews 20, list_tables 1, resource:shapes.ttl 1, review_proposal 26, scan_lake_source 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- agent `anthropic/claude-haiku-5.5` via https://openrouter.ai/api: budget_exhausted after 3 rounds, 164 turns, 265.900 s, tokens in 5496992 (cached 4970620) / out 38456, cost 0.839 USD; transcript leakage check: pass
- agent tool calls: build_map 1, create_model 2, describe_table 35, get_model_stats 1, get_next_steps 5, get_proposal 1, list_models 1, list_tables 1, propose_from_scan 15, propose_realization 75, scan_lake_source 6, submit_proposal 13, suggest_related_terms 1
- errors by code: validation_error 1

## omop L2 agent #3

### Track `schema`

- **1 vocabulary**
  - terms_strict: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - terms_relaxed: P 1.000 · R 0.116 · F1 0.208 (35 of 35 predicted, 301 gold)
  - match_tiers_relaxed: 1 35, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: —
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **2 map**
  - column_mappings_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 8 predicted, 349 gold)
  - column_mappings_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 8 predicted, 349 gold)
  - table_coverage: 1.000
  - columns_realized: 0.021
  - validate_map: errors 0, warnings 34
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 35 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 1
- **5 ontology**
  - classes_strict: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_strict: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - datatype_properties_strict: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - classes_relaxed: P 1.000 · R 1.000 · F1 1.000 (35 of 35 predicted, 35 gold)
  - object_properties_relaxed: P 0.781 · R 1.000 · F1 0.877 (121 of 155 predicted, 121 gold)
  - datatype_properties_relaxed: P 0.594 · R 1.000 · F1 0.745 (228 of 384 predicted, 228 gold)
  - datatype_accuracy: 0.855
  - object_property_domain_range_accuracy: —
  - object_property_label_matches: 0
  - validate_model: conforms yes
  - shacl: shapes_parse yes, node_shapes 35, data_pass_rate 1.000, instances 329, realized_tables 35, violating_instances 0

### Track `value`

- **1 vocabulary**
  - terms_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - terms_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 35 predicted, 405 gold)
  - match_tiers_relaxed: 1 0, 2 0, 3 0, 4 0
  - definition_coverage: 1.000
  - substantive_definition_coverage: 1.000
  - synonym_recall: 0.000
  - duplicate_rate: 0.000
  - lakeloom_glossary_quality: defined 35, defined_ratio 1.000, deprecated 0, terms 35, with_scope_note 0, with_synonyms 0
- **3 taxonomy**
  - edges_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 133 gold)
  - edges_ancestor_relaxed: P — · R 0.000 · F1 0.000 (? of ? predicted, ? gold)
  - inverted_edges: 0
  - orphan_rate: 1.000
  - depth_predicted: 0
  - depth_gold: 2
- **4 thesaurus**
  - related_strict: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - synonyms_strict: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - related_relaxed: P 0.000 · R 0.000 · F1 0.000 (0 of 78 predicted, 1 gold)
  - synonyms_relaxed: P — · R 0.000 · F1 0.000 (0 of 0 predicted, 601 gold)
  - scope_note_coverage: 0.000
  - deprecated_concepts: 0
  - validate_thesaurus: errors 0, warnings 0

### Stage 6: release

- created: yes (version 13.0.0); all exports parse: yes; two exports byte-identical: yes

### Operations

- wall time 259.180 s: agent 245.31 s, clean 1.65 s, exports 6.75 s, final_review 0.08 s, release 4.52 s, scan 0.87 s
- proposals 6, operations 643, approvals 6, rejections 0; peak Lakeloom memory 1003.000 MiB
- MCP calls: 84 (assess_realization_coverage 1, build_map 1, create_release 2, discard_proposal 10, export_data_dictionary 2, export_glossary 2, export_map 2, export_model 12, export_synonyms 2, export_taxonomy 2, get_annotation_stats 1, get_model_stats 1, get_next_steps 1, get_proposal 6, list_pending_reviews 21, list_tables 1, resource:shapes.ttl 1, review_proposal 12, scan_lake_source 1, validate_map 1, validate_model 1, validate_thesaurus 1)
- agent `anthropic/claude-haiku-5.5` via https://openrouter.ai/api: completed after 3 rounds, 113 turns, 236.200 s, tokens in 8624673 (cached 8150082) / out 41472, cost 0.683 USD; transcript leakage check: pass
- agent tool calls: create_model 2, describe_table 35, diff_proposal 1, get_next_steps 7, list_models 2, list_tables 1, propose_from_scan 10, propose_realization 35, scan_lake_source 9, submit_proposal 6, validate_map 1
- errors by code: validation_error 10

## Variance across repetitions

| Dataset | Level | Mode | Track | Metric | n | mean | std |
| --- | --- | --- | --- | --- | --- | --- | --- |
| omop | L2 | agent | schema | 1_vocabulary.terms_relaxed.f1 | 3 | 0.208 | 0.000 |
| omop | L2 | agent | schema | 1_vocabulary.terms_strict.f1 | 3 | 0.208 | 0.000 |
| omop | L2 | agent | schema | 2_map.column_mappings_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | schema | 2_map.column_mappings_strict.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | schema | 3_taxonomy.edges_ancestor_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | schema | 3_taxonomy.edges_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | schema | 3_taxonomy.edges_strict.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | schema | 5_ontology.classes_relaxed.f1 | 3 | 1.000 | 0.000 |
| omop | L2 | agent | schema | 5_ontology.classes_strict.f1 | 3 | 1.000 | 0.000 |
| omop | L2 | agent | schema | 5_ontology.datatype_properties_relaxed.f1 | 3 | 0.497 | 0.430 |
| omop | L2 | agent | schema | 5_ontology.datatype_properties_strict.f1 | 3 | 0.497 | 0.430 |
| omop | L2 | agent | schema | 5_ontology.object_properties_relaxed.f1 | 3 | 0.391 | 0.446 |
| omop | L2 | agent | schema | 5_ontology.object_properties_strict.f1 | 3 | 0.391 | 0.446 |
| omop | L2 | agent | value | 1_vocabulary.terms_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 1_vocabulary.terms_strict.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 3_taxonomy.edges_ancestor_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 3_taxonomy.edges_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 3_taxonomy.edges_strict.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 4_thesaurus.related_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 4_thesaurus.related_strict.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 4_thesaurus.synonyms_relaxed.f1 | 3 | 0.000 | 0.000 |
| omop | L2 | agent | value | 4_thesaurus.synonyms_strict.f1 | 3 | 0.000 | 0.000 |

## Findings

Root-cause classification of misses arrives with milestone B5 (`lakeloom-bench findings`). Per-run alignments are in `<run>/alignment.json`.
