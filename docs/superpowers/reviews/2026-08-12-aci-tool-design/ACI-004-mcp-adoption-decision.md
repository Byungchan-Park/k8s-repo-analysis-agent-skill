# ACI-004 MCP Adoption Decision

## Decision

Do not implement a new MCP/read-only evidence tool in this ticket. Keep automatic evidence bundles plus generic file reads as the selected default for now.

## Basis

ACI-003 has a passing ACI-001 OpenCode harness preflight when invoked with the explicit executable `/opt/data/.npm-global/bin/opencode`; however, it has not completed the full three-condition scored delivery evaluation yet. The static precheck still shows that the automatic evidence bundle can carry ACI-002's deterministic, workload-scoped evidence without adding a new tool surface.

## Selected option

Option 1: keep automatic evidence bundles and generic file reads.

## Rejected or deferred options

### Option 2: add a single read-only evidence tool

Deferred. It remains plausible, but there is not enough live evidence yet to justify the operational surface. A future implementation must be gated by successful ACI-003 live trials and a separate spec/plan.

### Option 3: retain filesystem-only exploration

Rejected as the default. Filesystem-only exploration increases the chance of missed evidence, repeated reads, larger context, and inconsistent workload-boundary reasoning.

## Evidence

- ACI-002 added deterministic tests for root-context sibling process attribution and image-only first-party ambiguity.
- ACI-002 implementation keeps Compose service command, inbound network, environment, state, health, and relationship evidence scoped to the workload where deterministic ownership exists.
- ACI-003 static precheck generated an automatic evidence bundle example.
- ACI-001 OpenCode harness preflight passed for both structured and freeform conditions with `/opt/data/.npm-global/bin/opencode`.

## Operational trade-off

Automatic evidence bundles may increase initial context, but they avoid premature MCP surface area and reduce model-driven evidence discovery variance. A read-only evidence tool should be reconsidered only if live trials show equal-or-better outcomes with materially better context size or latency.

## Follow-up gate for MCP

Before any MCP implementation:

1. Use the explicit OpenCode executable path `/opt/data/.npm-global/bin/opencode` unless PATH is updated.
2. Run ACI-003 preflight for automatic bundle, read-only evidence tool, and filesystem baseline.
3. Run max 2 scored Solar Pro 2 repetitions per condition.
4. Show that read-only evidence tool equals or beats automatic bundle on workload/controller quality and improves operational characteristics.
5. Create a separate MCP spec and implementation plan.
