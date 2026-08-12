# D21-R — Final Real-Repository Topology Regression

## Classification

`OWNERSHIP_FAILURE_REMAINS` — Repo-04 still promoted an image-only dependency to a repository-owned workload.

## Per-repository results

| Repo | Semantic workload | Controller | Fabricated | Missed | Exact contract | Stability |
|---|---|---|---:|---:|---|---|
| repo-01 | 2/2 | 2/2 | 0 | 0 | 2/2 | stable |
| repo-02 | 2/2 | 2/2 | 0 | 0 | 2/2 | stable |
| repo-03 | 2/2 | 2/2 | 0 | 0 | 1/2 | stable |
| repo-04 | 0/2 | 0/2 | 2 | 0 | 1/2 | stable |

## Aggregate semantic scoring

- Exact workload boundary: 6/8; controller correctness: 6/8; fabricated workloads: 2; missed workloads: 0.
- Raw YAML parseable: 7/8; exact contract adherence: 6/8; serialization failures: 2/8.

## D20-S comparison

| Repo | D20-S (seed criterion) | D21-R |
|---|---|---|
| repo-01 | 0/2 exact; aggregator identity selected | 2/2 exact; controller 2/2; contract 2/2 |
| repo-02 | 2/2 semantic exact (both serialization failures) | 2/2 exact; controller 2/2; contract 2/2 |
| repo-03 | 2/2 semantic exact | 2/2 exact; controller 2/2; contract 1/2 |
| repo-04 | 0/2 exact; Flower promoted | 0/2 exact; controller 0/2; contract 1/2 |

## Evidence, isolation, and stop condition

- D21-F evidence was copied and hashed before the smoke and first scored run. Deterministic checks covered source paths, no workload/controller conclusions, snapshot hashes, unchanged ground truth, and both exact criteria.
- One host-context OpenCode readiness smoke passed before the eight scored trajectories. Raw outputs and terminal traces are retained per run. D20-S Rules 1–4 were used for semantic scoring only; raw outputs were not modified.
- Exactly eight scored runs were started (four repositories × two repetitions). No tuning, repository repair, or additional topology experiment was started.
