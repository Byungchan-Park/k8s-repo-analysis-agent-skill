# D16 — JPetStore-6 Real-Repository Transfer Probe

## Isolation and frozen truth

Solar received only a sanitized JPetStore copy. The copy excludes `.git` and every `k8s/` directory; no generated answers or evaluation artifacts existed in the source checkout. Ground truth was authored and written before preflight/model execution from application, build, and runtime evidence only.

## D15 / D16 comparison

| Repository | Condition | Workload set | Controller | Fabricated | Missed | External dependency | Semantic YAML | Exact contract | Tool calls | Failed/speculative | Excluded probes |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| D15 Spring PetClinic | A — open repository analysis | 1/3 | 0/3 | 0 | 2 | 1/3 | 1/3 | 1/3 | 8 | 1 | 1 |
| D15 Spring PetClinic | B — structured evidence | 3/3 | 0/3 | 0 | 0 | 3/3 | 3/3 | 0/3 | 0 | 0 | 0 |
| D16 JPetStore-6 | A — open repository analysis | 3/3 | 0/3 | 0 | 0 | 3/3 | 3/3 | 3/3 | 8 | 1 | 1 |
| D16 JPetStore-6 | B — structured evidence | 3/3 | 0/3 | 0 | 0 | 3/3 | 3/3 | 3/3 | 12 | 0 | 0 |

## Classification

`CONTROLLER_GAP_REPRODUCED` — Structured evidence reached workload and dependency correctness in all repeats, while controller inference did not; controller scoring is independent of workload-boundary scoring.

Semantic scoring removes only one whole-document outer Markdown YAML fence. Exact-contract scoring uses the raw response, so a fenced response fails exact-contract adherence. Neither condition used a Skill, and no production Skill or extractor code was changed.
