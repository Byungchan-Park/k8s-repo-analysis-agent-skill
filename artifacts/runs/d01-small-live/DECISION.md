# Solar Pro 3 Skill ablation decision

Decision: `INCONCLUSIVE`

At least one condition has no successful live trajectories.

## Evidence

| Condition | Runs | Exact set match | Boundary precision | Boundary recall | Controller accuracy |
|---|---:|---:|---:|---:|---:|
| baseline | 1 | None | None | None | None |
| full | 1 | None | None | None | None |
| minimal | 1 | 0 | 0.0 | 0.0 | 0.0 |

## Integrity

Live provider results present: `True`. `PASS`, `FAIL`, and `UNAVAILABLE` are retained per trajectory; no unavailable result is interpreted as a model score.

## Solar Pro 3 observations

The per-run `score.json` files record observed directory/library/dependency promotion, StatefulSet false positives, schema-completion overreach, instruction drift, unknown preservation, and any runtime trace fields OpenCode exposed. Null observability fields are intentionally not estimated.
