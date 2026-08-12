# ACI Tool Design Review Backlog

## Purpose

This directory records the evidence-backed review of the Repository to
Kubernetes Deployment Model agent interface. It is a review backlog, not an
approved implementation plan. A ticket moves to `docs/superpowers/specs/` and
then `docs/superpowers/plans/` only after its architectural decisions are
approved.

## Evidence baseline

- The production surface is the OpenCode slash command, `SKILL.md`, and host
  filesystem tools. `handoff_model.py` is used only by tests and the offline
  evaluator; it is not an agent-callable MCP tool.
- The D21-Qwen topology regression produced 7/8 semantically correct workload
  outcomes, but only 2/8 raw YAML outputs parsed. Six outputs required
  evaluator-side normalization.
- The v0.1 repo-04 handoff assigns `celery_app` evidence to the API workload
  when its build context is the repository root, and labels image-only Compose
  services as external dependencies.

Primary records:

- `artifacts/runs/d21-qwen-topology-regression/20260812T081159Z/run-summary.json`
- `artifacts/runs/handoff-model-v0.1/20260812T084404Z/examples/repo-04.json`
- `docs/HANDOFF-MODEL-V0.1-REPORT.md`

## Priority order

| Priority | Ticket | State | Why it comes next |
| --- | --- | --- | --- |
| P0 | [ACI-001](tickets/ACI-001-output-contract.md) | Proposed | A semantically correct answer can still fail its machine-readable contract. |
| P1 | [ACI-002](tickets/ACI-002-evidence-attribution.md) | Proposed | Incorrect evidence-to-workload attribution can cause incorrect deployment guidance. |
| P1 | [ACI-003](tickets/ACI-003-evidence-delivery-eval.md) | Proposed | Determines whether deterministic evidence should be automatic or model-selected. |
| P2 | [ACI-004](tickets/ACI-004-mcp-adoption-decision.md) | Blocked by ACI-003 | Prevents speculative MCP construction. |

## Working rules

- Do not begin an implementation ticket from this backlog alone.
- Preserve model control over workload boundary and controller decisions.
- Assign deterministic protocol mechanics—evidence association, identifiers,
  validation, and output serialization—to the runtime.
- Run live experiments only under `EXPERIMENT-PROTOCOL.md` and after the
  required condition-specific preflight.
