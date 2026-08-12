# D15 — Spring PetClinic Real-Repository Probe

## Isolation

Solar received only a sanitized copy of the repository. The copy omitted every `k8s/` directory; deterministic discovery and structured extraction operated only on that copy. The ground truth was authored before model runs from non-Kubernetes application/build/runtime evidence.

## Results

| Condition | Workload set | Controller | Fabricated workloads | External-dependency class. | Semantic YAML | Exact contract | Tool calls | Failed/speculative reads | k8s accesses |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A — open repository analysis | 2/3 | 0/3 | 0 | 0/3 | 2/3 | 2/3 | 0 | 0 | 3 |
| B — structured evidence | 0/3 | 0/3 | 0 | 0/3 | 0/3 | 0/3 | 0 | 0 | 0 |

## Verdict

`STRUCTURED_EVIDENCE_DOES_NOT_YET_GENERALIZE` — The structured-evidence condition did not satisfy every requested correctness, contract, and isolation metric in all three real-repository repetitions.

Semantic scoring removes only one whole-document outer Markdown YAML fence; exact-contract scoring uses raw responses. The production Skill was not modified; B used only a copied pre-existing Minimal Boundary Skill and no added boundary or controller rules.
