# ACI-001 — Enforce the machine-readable output contract

**Priority:** P0  
**State:** Proposed  
**Type:** Vertical slice  
**Dependencies:** None

## User outcome

A downstream consumer receives a valid, schema-conforming Deployment Model or
an explicit validation failure. A semantically correct model answer must not
be rejected merely because it is wrapped in Markdown or contains invalid YAML.

## Evidence

The D21-Qwen topology regression recorded 7/8 semantically exact workload
outcomes, but only 2/8 raw YAML outputs were parseable. Six trajectories were
treated as serialization failures and recovered only by evaluation-side
normalization.

Source: `artifacts/runs/d21-qwen-topology-regression/20260812T081159Z/run-summary.json`.

## Scope

- Move final-output parsing and schema enforcement to the deterministic
  runtime boundary.
- Permit only lossless deterministic normalization, such as removing one outer
  YAML fence when the remaining document is valid YAML.
- Return actionable validation errors that name the failing field or syntax.
- Preserve the model's responsibility for deployment reasoning.

## Out of scope

- Changing workload-boundary criteria.
- Adding an MCP tool.
- Treating evaluator normalization as a production solution without a runtime
  contract.

## Decision method

Do not select an implementation strategy by intuition. Compare these candidates
through the approved Solar E2E ablation before promoting either one to a spec
and implementation plan:

1. Provider-supported structured output plus deterministic validation
   (**recommended**).
2. Free-form YAML followed by deterministic validation and one bounded repair
   turn.

The experiment definition is
`docs/superpowers/specs/2026-08-12-aci-001-output-contract-e2e-design.md`.

## Acceptance criteria

- A valid structured answer is accepted without a second model turn.
- A fenced but otherwise valid YAML answer follows the documented bounded
  normalization policy.
- Invalid YAML fails with a specific, actionable error.
- Regression trials preserve or improve semantic topology correctness while
  materially improving raw parseability.

## Verification

- Add deterministic tests for valid YAML, one outer fence, invalid YAML, and
  an invalid required field.
- Run a preflight-approved multi-trial comparison against the existing output
  path. Report raw parseability, semantic correctness, retries, and latency.
