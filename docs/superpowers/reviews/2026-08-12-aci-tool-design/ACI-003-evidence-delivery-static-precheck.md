# ACI-003 Evidence Delivery Evaluation — Static Precheck Report

## State

Static precheck completed. Live scored trials were not started.

## Why live trials did not run

The current runtime does not have an `opencode` binary available, so the host-execution preflight required by `EXPERIMENT-PROTOCOL.md` cannot be performed. Per the repository protocol, no scored repetition matrix should start before every condition passes condition-specific preflight.

This is recorded as an execution-environment blocker, not as a model-performance result.

## Conditions

| Condition | Status | Evidence |
| --- | --- | --- |
| Automatic evidence bundle | Static precheck PASS | ACI-002 handoff example generated from `fixtures/api-worker` with service-scoped runtime/evidence attribution. |
| Read-only evidence tool | NOT RUN | ACI-004 does not authorize production MCP/tool implementation in this ticket. |
| Filesystem baseline | NOT RUN | Requires OpenCode/Solar host-execution preflight. |

## Static finding

The automatic evidence bundle is currently the safest default because it can deliver deterministic evidence without requiring the model to discover the right files or call a new tool surface. The ACI-002 changes also reduce evidence contamination for root build-context sibling services.

## Decision implication

Do not add MCP/read-only tool solely to reduce initial prompt size. Keep automatic evidence bundle as the default until a live ACI-003 run shows that a read-only evidence tool provides equal-or-better workload-boundary/controller outcomes with materially better operational characteristics.

## Evidence artifacts

- `artifacts/runs/aci-003-evidence-delivery-eval/20260812T-static-analysis/automatic-evidence-bundle-example.json`
- `artifacts/runs/aci-003-evidence-delivery-eval/20260812T-static-analysis/run-summary.json`

## Required follow-up for live evaluation

1. Install/verify `opencode` in host execution.
2. Run condition-specific preflight for all three ACI-003 conditions.
3. Run scored Solar Pro 2 repetitions with the user-approved cap: max 2 per condition.
4. Compare outcome quality, raw validity, evidence-grounded claims, invalid tool calls, repeated reads, context size, and latency.
