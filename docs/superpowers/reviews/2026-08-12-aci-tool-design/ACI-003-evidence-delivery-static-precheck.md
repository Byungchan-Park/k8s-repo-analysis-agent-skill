# ACI-003 Evidence Delivery Evaluation — Static Precheck Report

## State

Static precheck completed. Live scored trials were not started.

## Why live trials did not run

Initial PATH lookup missed the installed binary because OpenCode is installed at `/opt/data/.npm-global/bin/opencode`, outside the default PATH. After using that explicit executable and the existing Upstage credential, the ACI-001 OpenCode harness preflight passed for both `structured_intermediate` and `freeform_normalized` conditions.

The ACI-003 live scored repetition matrix is still not recorded in this report because this ticket has not yet implemented the separate read-only evidence tool condition required for the full three-way comparison.

## Conditions

| Condition | Status | Evidence |
| --- | --- | --- |
| Automatic evidence bundle | Static precheck PASS | ACI-002 handoff example generated from `fixtures/api-worker` with service-scoped runtime/evidence attribution. OpenCode ACI-001 harness preflight also PASS with `/opt/data/.npm-global/bin/opencode`. |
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

1. Use the explicit OpenCode executable path `/opt/data/.npm-global/bin/opencode` unless PATH is updated.
2. Run condition-specific preflight for all three ACI-003 conditions.
3. Run scored Solar Pro 2 repetitions with the user-approved cap: max 2 per condition.
4. Compare outcome quality, raw validity, evidence-grounded claims, invalid tool calls, repeated reads, context size, and latency.
