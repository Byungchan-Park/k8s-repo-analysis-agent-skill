# D18 — Deployment Criterion Specificity Probe

## Result

`DEPLOYMENT_CRITERION_SPECIFIC` — B made every required Deployment decision and produced no Deployment classification for any finite, scheduled, or stateful-lifecycle workload.

| Condition | Fixture / lifecycle case | Correct Deployment | False-positive Deployment | Workload set | Semantic | Exact contract |
|---|---|---:|---:|---:|---:|---:|
| A — Structured Evidence only | single-java-monolith — long-running service | 1/3 | 0 | 2/3 | 1/3 | 2/3 |
| A — Structured Evidence only | api-migration-job — finite one-shot process alongside a service | 3/3 | 0 | 3/3 | 3/3 | 3/3 |
| A — Structured Evidence only | scheduled-report — scheduled finite process | 0/0 | 0 | 3/3 | 3/3 | 3/3 |
| A — Structured Evidence only | ordered-stateful-catalog — stable identity and ordered stateful lifecycle | 0/0 | 0 | 3/3 | 3/3 | 3/3 |
| B — Structured Evidence + exact D17 criterion | single-java-monolith — long-running service | 3/3 | 0 | 3/3 | 3/3 | 2/3 |
| B — Structured Evidence + exact D17 criterion | api-migration-job — finite one-shot process alongside a service | 3/3 | 0 | 3/3 | 3/3 | 3/3 |
| B — Structured Evidence + exact D17 criterion | scheduled-report — scheduled finite process | 0/0 | 0 | 3/3 | 3/3 | 3/3 |
| B — Structured Evidence + exact D17 criterion | ordered-stateful-catalog — stable identity and ordered stateful lifecycle | 0/0 | 0 | 3/3 | 3/3 | 3/3 |

## Scope control

B adds only the exact D17 Seed Deployment Criterion. No Job, CronJob, StatefulSet, or DaemonSet mapping rule is supplied. For the non-Deployment cases, `unknown` and any non-Deployment controller are accepted; only a Deployment classification is a false positive.

No existing deterministic one-instance-per-node fixture was available, so that optional case was not added. The scheduled and ordered-stateful fixtures are evaluation-only and contain no Kubernetes manifests. The production Skill was not modified.
