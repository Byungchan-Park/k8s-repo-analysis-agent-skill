# ACI-004 — Gate MCP adoption on evidence-delivery results

**Priority:** P2  
**State:** Decided — keep automatic evidence bundle pending live ACI-003  
**Type:** Architecture decision  
**Dependency:** ACI-003

## Purpose

Prevent a new MCP surface from being created because it appears architecturally
cleaner. The decision must be supported by ACI-003 task outcomes and traces.

## Candidate if MCP is justified

`k8s_inspect_repository_runtime_evidence`

**Intent:** return read-only, repository-grounded runtime evidence for the
current analysis scope.

**Must not:** decide workload boundaries, choose a Kubernetes controller,
generate manifests, mutate the repository, or accept model-created session and
analysis identifiers.

**Potential constrained inputs:**

- analysis scope, defaulting to the current repository scope;
- `detail: summary | provenance`.

**Required outputs:**

- compact evidence summary;
- source references usable with generic file reads;
- explicit `unassigned`, `ambiguous`, and `unknown` evidence states;
- actionable invalid-scope errors.

## Explicit non-design

Do not create a `manage_deployment_model(action, ...)` God Tool. Combining
evidence discovery, semantic decisions, rendering, validation, and repair
would create invalid action/parameter combinations and make the model own
deterministic workflow mechanics.

## Decision options

1. Keep automatic evidence bundles and generic file reads.
2. Add the single read-only evidence tool above.
3. Retain filesystem-only exploration.

## Completion criteria

- ACI-003 supplies multiple-trial outcome results and transcript review.
- The decision records the selected option, rejected options, evidence, and
  its expected operational trade-off.
- If option 2 is selected, create a separate spec and implementation plan;
  this ticket does not authorize implementation.
