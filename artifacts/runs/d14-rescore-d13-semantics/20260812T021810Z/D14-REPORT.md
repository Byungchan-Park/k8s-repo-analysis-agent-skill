# D14 — Re-score D13 Semantics Separately from Output Adherence

## Scope

This is an offline re-score of saved D13 artifacts. No Solar call, preflight, fixture read by a model, or production Skill change occurred.

Authoritative corrected D13 matrix: `artifacts\runs\d13-structured-evidence-interpretation-probe\20260812T020938Z`.

Semantic scoring strips only a single outer Markdown YAML fence that encloses the whole response. It does not remove prose, change IDs or controller values, add missing fields, or remove extra YAML content. Exact-contract scoring uses the recorded raw response, so a fence remains a violation.

## Authoritative A/B/C result

| Condition | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence |
|---|---:|---:|---:|---:|
| A — D12 control | 3/3 | 3/3 | 0/3 | 3/3 |
| B — structured evidence | 3/3 | 3/3 | 3/3 | 0/3 |
| C — B + controller rules | 2/3 | 1/3 | 1/3 | 2/3 |

## Authoritative trajectory re-score

| Condition | Repeat | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence | Fence stripped |
|---|---:|---|---|---|---|---|
| A — D12 control | 1 | True | True | False | True | False |
| A — D12 control | 2 | True | True | False | True | False |
| A — D12 control | 3 | True | True | False | True | False |
| B — structured evidence | 1 | True | True | True | False | True |
| B — structured evidence | 2 | True | True | True | False | True |
| B — structured evidence | 3 | True | True | True | False | True |
| C — B + controller rules | 1 | True | False | False | True | False |
| C — B + controller rules | 2 | True | True | True | True | False |
| C — B + controller rules | 3 | False | False | False | False | False |

## Decision

`STRUCTURED_EVIDENCE_SUFFICIENT_FOR_BOUNDARY` — B selected the literal expected workload and controller in all 3/3 repetitions after only outer-fence stripping.

B is semantically 3/3 correct, but exact-contract adherence is 0/3 because every B response is fenced. This supports semantic sufficiency of the structured evidence; it does not establish reliable adherence to the YAML-only response contract. C does not add semantic controller value (1/3 literal workload/controller correctness).

## Source-report audit

| Source D13 matrix | Condition | Semantic YAML parseable | Workload set correct | Controller correct | Exact-contract adherence | Status |
|---|---|---:|---:|---:|---:|---|
| `20260812T020307Z` | A — D12 control | 2/3 | 2/3 | 2/3 | 2/3 | superseded; `INCONCLUSIVE` |
| `20260812T020307Z` | B — structured evidence | 0/3 | 0/3 | 0/3 | 0/3 | superseded; `INCONCLUSIVE` |
| `20260812T020307Z` | C — B + controller rules | 2/3 | 2/3 | 2/3 | 1/3 | superseded; `INCONCLUSIVE` |
| `20260812T020938Z` | A — D12 control | 3/3 | 3/3 | 0/3 | 3/3 | authoritative; `STRUCTURED_EVIDENCE_SUFFICIENT_FOR_BOUNDARY` |
| `20260812T020938Z` | B — structured evidence | 3/3 | 3/3 | 3/3 | 0/3 | authoritative; `STRUCTURED_EVIDENCE_SUFFICIENT_FOR_BOUNDARY` |
| `20260812T020938Z` | C — B + controller rules | 2/3 | 1/3 | 1/3 | 2/3 | authoritative; `STRUCTURED_EVIDENCE_SUFFICIENT_FOR_BOUNDARY` |

The `20260812T020056Z` directory has saved partial trajectories but no `run-summary.json`; it is not a D13 run report and is excluded from A/B/C aggregation. The `20260812T020307Z` report declares itself superseded by the authoritative corrected matrix above.
