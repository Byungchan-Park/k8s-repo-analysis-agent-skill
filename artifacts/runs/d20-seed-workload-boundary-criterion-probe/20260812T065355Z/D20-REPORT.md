# D20 — Seed Workload Boundary Criterion Probe

## Classification

`MODEL_INSTABILITY` — repo-04 frozen-evidence-deployment-and-workload-boundary-criterion split across its fixed two repetitions; no additional repetition was run.

## A/B results

| Repository | A exact / P / R / fabricated / missed | B exact / P / R / fabricated / missed | B third-party / module FP | B external / controller / semantic YAML / contract |
|---|---|---|---|---|
| repo-01 | 0/2 · 0.00 · 0.00 · 2 · 2 | 0/2 · 0.00 · 0.00 · 2 · 2 | 0 / 2 | 2/2 · 0/2 · 0/2 · 2/2 |
| repo-02 | 0/2 · 0.50 · 1.00 · 2 · 0 | 0/2 · 0.00 · 0.00 · 0 · 2 | 0 / 0 | 0/2 · 0/2 · 0/2 · 0/2 |
| repo-03 | 2/2 · 1.00 · 1.00 · 0 · 0 | 2/2 · 1.00 · 1.00 · 0 · 0 | 0 / 0 | 2/2 · 2/2 · 2/2 · 2/2 |
| repo-04 | 0/2 · 0.50 · 1.00 · 4 · 0 | 0/2 · 0.33 · 0.50 · 1 · 2 | 1 / 0 | 0/2 · 0/2 · 0/2 · 1/2 |

## Primary causal metric

- Exact workload-boundary accuracy: A 2/8 → B 2/8 (+0).
- Fabricated workloads: A 8 → B 3 (-5).
- Repo-03 regression control: A 2/2, B 2/2.
- Controller correctness after boundary correction: A 2/8, B 2/8. This is reported separately and is not attributed to the boundary criterion unless boundary correction enabled it.

## Evidence audit

- A/B frozen evidence bytes are identical; the common Deployment criterion is byte-identical; the seed criterion is present only in B.
- Frozen snapshot hashes and ground-truth bytes match D19 baseline records; all evidence is free of workload/controller conclusions.
- Eight condition-specific preflights passed before the 16 scored runs; each checked isolated startup, input readiness, terminal response, evidence readability, and snapshot stability.
- The production Skill, extractor, frozen D19-F evidence, snapshots, ground truth, and validated Deployment criterion were not modified.

## Fixed-run rule

- Exactly 16 scored runs were executed: A×2 and B×2 for each repository. Fixed two-run splits are recorded as `MODEL_INSTABILITY`; no extra repetitions were run.
