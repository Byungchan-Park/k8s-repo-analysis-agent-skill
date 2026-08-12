# D19 — Evidence-Based Real-Repository Topology Generalization Probe

## Result

`INCONCLUSIVE` — HARNESS_FAILURE: all eight condition-specific preflights failed at OpenCode input readiness; zero scored runs were started or aggregated.

| Repository | A workload exact | A controller | B workload exact | B controller | A/B external deps | Boundary errors |
|---|---:|---:|---:|---:|---:|---:|
| repo-01 | not scored | not scored | not scored | not scored | not scored | preflight A: HARNESS_FAILURE; B: HARNESS_FAILURE |
| repo-02 | not scored | not scored | not scored | not scored | not scored | preflight A: HARNESS_FAILURE; B: HARNESS_FAILURE |
| repo-03 | not scored | not scored | not scored | not scored | not scored | preflight A: HARNESS_FAILURE; B: HARNESS_FAILURE |
| repo-04 | not scored | not scored | not scored | not scored | not scored | preflight A: HARNESS_FAILURE; B: HARNESS_FAILURE |

## Harness failure

All eight condition-specific preflights failed before OpenCode reached input-ready state. Fixture integrity, snapshot stability, evidence readability/provenance, leakage checks, OpenCode availability, and provider-key availability passed. No scored trajectory was started; this is not model-performance evidence.

## Evidence and isolation

Frozen evaluator-side records include ground truth, qualification, sanitization actions, evidence provenance, and snapshot hashes. The unchanged D15 extractor omitted executable process facts for repos 02–04; that gap is recorded, not repaired or rerun under D19.
