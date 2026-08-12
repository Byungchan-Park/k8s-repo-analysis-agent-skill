# D17 — Cross-Repository Deployment Criterion Probe

## Result

`DEPLOYMENT_CRITERION_GENERALIZES` — The same criterion produced correct Deployment decisions in all three repetitions for both repositories.

| Condition | Repository | Workload | Controller | Dependency | Semantic | Exact contract |
|---|---|---:|---:|---:|---:|---:|
| A — Structured Evidence only | spring-petclinic | 3/3 | 0/3 | 3/3 | 3/3 | 1/3 |
| A — Structured Evidence only | jpetstore-6 | 3/3 | 0/3 | 3/3 | 3/3 | 0/3 |
| B — Structured Evidence + Seed Deployment Criterion | spring-petclinic | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |
| B — Structured Evidence + Seed Deployment Criterion | jpetstore-6 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 |

## Treatment control

Both conditions received byte-identified frozen evidence from D15/D16. B added only the stated runtime-semantics criterion—no repository-specific evidence, filename, framework mapping, or other controller rule. Per-run `evidence-reliance.json` records observable citations and source-path mentions; the exact YAML contract does not allow the model to provide a rationale or expose internal reasoning.
