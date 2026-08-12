# D20-S — Offline Semantic Re-score of D20

## Scope and separation

This is an offline interpretation of the 16 saved D20 `model-output.txt` files. No Solar or OpenCode trajectory was run. Raw D20 outputs, original scores, frozen evidence, snapshots, ground truth, the Deployment criterion, the Seed Workload Boundary Criterion, the extractor, and the production Skill were not modified.

Exact-contract values below are copied from original D20 scoring. Semantic scoring uses only the specified deterministic removal of an outer YAML fence and/or trailing prose; it does not alter IDs, controllers, classifications, fields, or YAML syntax.

## Decision

`SEMANTIC_BOUNDARY_SIGNAL_PRESENT` — After deterministic normalization, B improves exact workload-boundary matches while the repo-03 regression control remains non-regressed.

The original D20 classification remains `MODEL_INSTABILITY` and is not replaced by this offline interpretation.

## Primary comparison

- Original D20 exact workload boundary: A 2/8 → B 2/8.
- Offline semantic workload boundary: A 2/8 → B 4/8 (+2).
- Fabricated workloads: A 8 → B 4.
- Semantic controller correctness: A 2/8 → B 4/8.
- Serialization failures: A 0/8; B 3/8.
- Repo-03 regression status: A 2/2; B 2/2 — non-regressed.

## Semantic metrics

| Condition | Exact workload-set match | Precision | Recall | Fabricated | Missed | Module/aggregator FP | Third-party FP | External deps correct | Controller correct | Original exact contract | Serialization failures | Normalized | Recoverable |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A — Deployment criterion | 2/8 | 0.500 | 0.750 | 8 | 2 | 2 | 6 | 4/8 | 2/8 | 8/8 | 0/8 | 0/8 | 8/8 |
| B — A + workload-boundary criterion | 4/8 | 0.667 | 0.750 | 4 | 2 | 2 | 2 | 6/8 | 4/8 | 5/8 | 3/8 | 3/8 | 8/8 |

## Focused interpretation

- repo-02/B repeat 1 recovered under Rule 4 (fenced YAML followed by prose); repeat 2 recovered under Rule 3 (valid leading diagnostic YAML followed by prose). Both payloads literally classify `app` as the workload and `db` as the external dependency, which the existing D20 alias mapping scores as the expected PostgreSQL dependency. Their original exact-contract failures remain false/false.
- repo-04/B repeat 1 recovered under Rule 4, but its literal payload retains `flower` as a workload and only `redis` as an external dependency. Repeat 2 was already parseable and is unchanged; it also retains `flower` as a workload. Neither repetition receives semantic workload-boundary credit.
- repo-01 remains semantically incorrect: the literal `gs-multi-module` ID is not renamed or repaired.
- repo-03 remains 2/2 exact under both A and B, so the regression control is preserved.

## Per-run audit

| Repository | Condition | Repeat | Original parse | Rule | Normalized | Recoverability | Payload SHA-256 | Workloads | Non-workloads | External dependencies | Semantic workload correct | Original exact contract |
|---|---|---:|---|---|---|---|---|---|---|---|---|---|
| repo-01 | A — Deployment criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `035118fd019ba73ab0a0ea07e7b70f08f22926450764452cf419465714aec0cf` | gs-multi-module | — | — | False | True |
| repo-01 | A — Deployment criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `035118fd019ba73ab0a0ea07e7b70f08f22926450764452cf419465714aec0cf` | gs-multi-module | — | — | False | True |
| repo-02 | A — Deployment criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `b29d44926cfff01bf2aa7c9b0633881f046c627a51c5f6c84e59595231bdb03b` | app, db | — | — | False | True |
| repo-02 | A — Deployment criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `b29d44926cfff01bf2aa7c9b0633881f046c627a51c5f6c84e59595231bdb03b` | app, db | — | — | False | True |
| repo-03 | A — Deployment criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `7a7a58bc23edd94198df678fe905cee06daeb1ba3b264136a410224f94e73f70` | chatbot, fraud-detection, recommender | — | — | True | True |
| repo-03 | A — Deployment criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `7a7a58bc23edd94198df678fe905cee06daeb1ba3b264136a410224f94e73f70` | chatbot, fraud-detection, recommender | — | — | True | True |
| repo-04 | A — Deployment criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `8878b69242fe9a740e9b14daca769d805d92f508f9fadbef7e93fea2a04a2532` | api, flower, redis, worker | — | — | False | True |
| repo-04 | A — Deployment criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `96a77a9370f8d5ccecc466e6dd1cbbc10902584d31a034840c7bf42daccdc976` | api, flower, redis, worker | — | — | False | True |
| repo-01 | B — A + workload-boundary criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `ace285ac11653d9db04fe774113f7c8369dc548806179bde03c98a8bbb58cc02` | gs-multi-module | — | — | False | True |
| repo-01 | B — A + workload-boundary criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `ace285ac11653d9db04fe774113f7c8369dc548806179bde03c98a8bbb58cc02` | gs-multi-module | — | — | False | True |
| repo-02 | B — A + workload-boundary criterion | 1 | UNPARSEABLE | RULE_4_FENCED_YAML_WITH_TRAILING_PROSE | True | RECOVERED | `def6081a5f215b0624ab8d0646005f195606721db64cf23ce4866e9d3ed1ecc4` | app | — | postgres | True | False |
| repo-02 | B — A + workload-boundary criterion | 2 | UNPARSEABLE | RULE_3_VALID_DIAGNOSTIC_YAML_FOLLOWED_BY_PROSE | True | RECOVERED | `87a473e6f497d857c920aada4eeda982d5ad5bb2f1052634ae442a71775c2cd4` | app | — | postgres | True | False |
| repo-03 | B — A + workload-boundary criterion | 1 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `7a7a58bc23edd94198df678fe905cee06daeb1ba3b264136a410224f94e73f70` | chatbot, fraud-detection, recommender | — | — | True | True |
| repo-03 | B — A + workload-boundary criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `7a7a58bc23edd94198df678fe905cee06daeb1ba3b264136a410224f94e73f70` | chatbot, fraud-detection, recommender | — | — | True | True |
| repo-04 | B — A + workload-boundary criterion | 1 | UNPARSEABLE | RULE_4_FENCED_YAML_WITH_TRAILING_PROSE | True | RECOVERED | `7ddc6041ff63a028ef042ddd95ebbbda98827433f38e725cb0ef5fba915530c9` | api, flower, worker | — | redis | False | False |
| repo-04 | B — A + workload-boundary criterion | 2 | PARSEABLE | RULE_1_VALID_RAW_YAML | False | RECOVERED | `c65c369dfd7333a7a2e8dd7efa0d0b75d095598e0e6e869713f0c889a60d1987` | api, flower, worker | — | redis | False | True |

Normalized payload files are saved separately under `normalized-payloads/`; each hash above is over the exact recovered text. No raw model output was overwritten.
