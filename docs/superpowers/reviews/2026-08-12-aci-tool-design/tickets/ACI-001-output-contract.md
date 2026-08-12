# ACI-001 — Enforce the machine-readable output contract

**Priority:** P0  
**State:** Screen complete — no output-path candidate selected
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

1. Provider-supported structured intermediate output, deterministic YAML
   rendering, and validation.
2. Free-form YAML, a narrowly bounded lossless envelope normalizer, and
   validation.

The ablation has exactly four **scored primary trajectories** (two per
condition). It is not a hard cap of four provider calls: condition-specific
preflights and structured-output validation retries are retained and reported
separately. Validator-directed repair is explicitly outside this evaluation.

The result may identify only a provisional output-path candidate. It cannot
justify MCP adoption, a harness change, Pi adoption, or a generalization claim
without the separately required evidence.

The experiment definition is
`docs/superpowers/specs/2026-08-12-aci-001-output-contract-e2e-design.md`.

## Screen result — 2026-08-12

Host-executed condition preflights passed for both output transports. The
scored run is retained at
`artifacts/runs/aci-001-output-contract/20260812T132529Z/`. It contains
exactly four scored primary trajectories (two per condition), one prompt
request per trajectory, `retryCount: 0` for structured output, and no repair
or correction prompt.

| Condition | Schema-valid final payloads | Semantically exact trajectories | Result |
| --- | ---: | ---: | --- |
| `structured_intermediate` | 2 / 2 | 0 / 2 | Reject |
| `freeform_normalized` | 1 / 2 | 0 / 2 | Reject |

The initial row status mistakenly treated canonical YAML validity as task
success. The runner now requires exact workload set, controller
classification, and external-dependency set matches. The retained responses
were deterministically rescored with zero provider calls; the raw response and
its initial status remain preserved as `original_runtime_status`.

No primary trace contains a repository-read or repository-search tool event.
That is a diagnostic observation, not a prescribed tool sequence: it shows
that this screen did not establish a semantically successful baseline from
which to isolate output serialization.

## Decision

Do not promote either output path. The result is a model-failure screen, not a
harness failure, but it is **inconclusive for choosing a serialization
strategy** because neither candidate preserved the actual Deployment Model.
It does not support a decision about MCP adoption, a different coding harness,
Pi, or general repository-shape behavior.

Before repeating this ablation, establish a representative task/baseline that
can produce a semantically correct Deployment Model while retaining traces as
diagnostics for evidence acquisition. Do not turn a single observed tool
sequence into a fixed orchestration rule.

## Acceptance criteria

- A valid structured answer is accepted without a second model turn.
- A fenced but otherwise valid YAML answer follows the documented bounded
  normalization policy.
- Invalid YAML fails with a specific, actionable error.
- Regression trials preserve semantic correctness and produce two valid final
  Deployment Model payloads for a selected condition.
- The bounded normalizer rejects every malformed shape outside its explicitly
  allowed single-outer-fence case.

## Verification

- Add deterministic tests for valid YAML, one outer fence, invalid YAML, and
  an invalid required field.
- Run the preflight-approved four-primary-trajectory screen against the
  canonical Deployment Model contract. Report raw parseability, semantic
  correctness, normalization use, provider attempts/retries, and latency.
