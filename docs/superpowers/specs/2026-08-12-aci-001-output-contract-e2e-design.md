# ACI-001 Output Contract Solar E2E Experiment Design

## Goal

Choose between two runtime-owned final-output contract strategies using a
small, host-executed Solar E2E ablation. The experiment isolates output
serialization from workload-boundary reasoning and does not modify the
production Skill.

## Scope

The experiment uses the fixed D21-F repo-04 snapshot and its existing
diagnostic topology task. Repo-04 is chosen because the retained D21-Qwen
trajectories were semantically correct while both raw YAML outputs violated the
contract. The result is directional evidence for the output-contract choice;
it is not a claim of repository-shape generalization.

There are four primary trajectories:

| Condition | Primary trajectories | Runtime behavior |
| --- | ---: | --- |
| `structured_output` | 2 | The harness requests a schema-constrained final response from the active OpenCode/provider path, then validates it deterministically. |
| `validate_repair` | 2 | The harness validates a free-form response; on validation failure it permits one bounded correction turn containing only the parser/schema error and the original contract. |

A correction turn is part of a `validate_repair` trajectory, not an additional
primary trajectory. The report records every model turn, including any repair,
so latency and call overhead remain visible.

## Fixed inputs and isolation

- The runner accepts an explicit immutable D21-F evidence/snapshot source and
  copies the required files into its timestamped run root before preflight.
- The copied evidence, source paths, snapshots, and ground truth are hashed
  and recorded before any model turn.
- Each candidate uses the same model, provider, terminal dimensions, fixture,
  evidence, task semantics, and diagnostic YAML schema.
- Per-run OpenCode homes and short disposable runtime paths remain isolated.
- Raw responses, terminal traces, validation results, and final delivered
  payloads are retained separately. No raw response is overwritten.

## Condition contracts

### `structured_output`

The condition is valid only when the current OpenCode/provider transport can
actually transmit and enforce a response schema. Its condition-specific
preflight must prove that a short schema-constrained probe returns exactly the
required structured payload without model-side repair.

If this transport feature cannot be configured, record
`HARNESS_FAILURE`/`UNAVAILABLE` for this condition, start no scored matrix,
and do not infer a winner from the repair condition alone.

### `validate_repair`

The first turn receives the same repository task and output contract as the
structured condition, without provider schema enforcement. The runtime parses
and validates the raw response. If it fails, it sends one correction prompt
that includes:

- the exact parser or schema error;
- the unchanged required output contract;
- an instruction to return only the corrected payload.

The runtime never changes workload IDs, controller choices, classifications,
or YAML syntax on the model's behalf. A failed correction is a final model
failure, not a reason to retry again.

## Preflight and scoring

Before any scored trajectory, run one independent host-execution preflight for
each condition. Every preflight verifies the immutable fixture, isolated
runtime, OpenCode/provider availability, input readiness, a terminal response,
and its condition-specific output behavior.

Primary outcome metrics:

1. final delivered payload is valid YAML and meets the exact diagnostic schema;
2. final workload, controller, and external-dependency classifications match
   the frozen ground truth.

Supporting metrics: first-turn raw validity, correction count, total model
turns, latency, invalid tool calls, evidence reads, and unrecoverable failures.

The report must distinguish `HARNESS_FAILURE`, `UNAVAILABLE`, and model
failures. Harness failures are excluded from model-performance denominators.

## Selection rule

- Reject either candidate that produces a semantic regression in either of its
  two primary trajectories.
- If only one candidate returns two valid final payloads with no semantic
  regression, select that candidate.
- If both candidates meet that result, prefer `structured_output` when it uses
  no more model turns and does not materially increase latency; otherwise
  select `validate_repair`.
- If results split, a condition is unavailable, or either condition has a
  harness failure, classify the ablation as inconclusive and do not promote an
  implementation to the review branch.

## Harness contingency

An alternative coding harness CLI may be evaluated only if OpenCode cannot
support the structured-output condition. It must run *both* conditions with
the same Solar model, fixture, prompts, isolation, and outcome grader. This is
a new harness baseline, so it cannot be pooled with historical OpenCode
results.

A Pi-agent implementation is a separate agent/harness comparison, not a
substitute baseline for this ablation. It changes the agent loop and tool
surface, and therefore requires its own ticket and evaluation design.

## Out of scope

- MCP introduction or tool-surface redesign.
- Changes to workload-boundary evidence or controller criteria.
- Broad repository-generalization claims.
- More than one repair turn or any ground-truth-assisted correction.
