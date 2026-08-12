# ACI-001 Output Contract Solar E2E Experiment Design

## Goal

Screen two one-turn, runtime-owned final-output paths using a small,
host-executed Solar E2E ablation. The experiment isolates output serialization
from workload-boundary reasoning and does not modify the production Skill. It
does not make an MCP, agent-framework, or general repository-shape decision.

## Scope

The scored experiment uses the existing canonical Deployment Model output
contract and its deterministic validator. The selected fixture, frozen truth,
and source hashes must be recorded in the runner before its preflight; the
D21-F diagnostic task is not a scored input because its contract expressly
forbids a validation or repair loop.

The retained D21-Qwen outputs are used only for an offline regression of the
bounded normalizer. They show that five of six raw serialization failures were
recoverable without changing semantic content, while one failure was not. This
is evidence for testing a narrow normalizer, not evidence that formatting is
the only output risk or that a general solution has already been selected.

There are exactly four **scored primary trajectories**: two for each condition.
This is not a four-provider-request cap. Each condition also requires an
unscored, condition-specific preflight, and the report must record every
provider/model attempt performed by the harness, including any structured-output
validation retry. A result may not describe itself as a four-call experiment.

| Condition | Primary trajectories | Runtime behavior |
| --- | ---: | --- |
| `structured_intermediate` | 2 | The harness requests a schema-constrained intermediate object from the active OpenCode/provider path, renders canonical YAML deterministically, then validates it. |
| `freeform_normalized` | 2 | The harness accepts one free-form YAML response, applies only the documented lossless envelope normalization, then validates it. |

No repair or correction prompt is sent in either condition. A validation
failure is the final outcome of that trajectory.

## Fixed inputs and isolation

- The runner accepts an explicit immutable D21-F evidence/snapshot source and
  copies the required files into its timestamped run root before preflight.
- The copied evidence, source paths, snapshots, and ground truth are hashed
  and recorded before any model turn.
- Each candidate uses the same model, provider, terminal dimensions, fixture,
  evidence, task semantics, and canonical Deployment Model contract.
- Per-run OpenCode homes and short disposable runtime paths remain isolated.
- Raw responses, terminal traces, validation results, and final delivered
  payloads are retained separately. No raw response is overwritten.

## Condition contracts

### `structured_intermediate`

The condition is valid only when the current OpenCode/provider transport can
actually transmit and enforce a response schema. Its condition-specific
preflight must prove that a short schema-constrained probe returns the required
intermediate object. The runtime, not the model, serializes that object to the
canonical YAML response and then runs the existing validator.

If this transport feature cannot be configured, record
`HARNESS_FAILURE`/`UNAVAILABLE` for this condition, start no scored matrix,
and do not infer a winner from the free-form condition alone.

### `freeform_normalized`

The one turn receives the same repository task and output contract as the
structured condition, without provider schema enforcement. The runtime may
apply only a predeclared, lossless envelope transformation before parsing:

- accept raw YAML unchanged when it is valid;
- otherwise remove exactly one outer Markdown YAML fence only when the
  remaining complete document validates as YAML;
- reject every other malformed payload, including prose prefixes/suffixes,
  multiple documents, field insertion, value alteration, or inferred repair.

The runtime never changes workload IDs, controller choices, classifications,
or YAML syntax on the model's behalf. A parse or schema failure is final for
this trajectory.

## Preflight and scoring

Before any scored trajectory, run one independent host-execution preflight for
each condition. Every preflight verifies the immutable fixture, isolated
runtime, OpenCode/provider availability, input readiness, a terminal response,
and its condition-specific output behavior.

Primary outcome metrics:

1. final delivered payload is valid YAML and meets the exact Deployment Model
   schema;
2. final workload, controller, and external-dependency classifications match
   the frozen ground truth.

Supporting metrics: raw validity before normalization, normalization-rule use,
structured-output retry count, total model turns/provider attempts, latency,
invalid tool calls, evidence reads, and unrecoverable failures.

The report must distinguish `HARNESS_FAILURE`, `UNAVAILABLE`, and model
failures. Harness failures are excluded from model-performance denominators.

## Selection rule

- Reject either candidate that produces a semantic regression in either of its
  two primary trajectories.
- If only one candidate returns two valid final payloads with no semantic
  regression, mark it as the **provisional output-path candidate**.
- If both candidates meet that result, prefer `structured_intermediate` only
  when its total provider attempts and latency are not materially higher;
  otherwise mark `freeform_normalized` as provisional.
- If results split, a condition is unavailable, or either condition has a
  harness failure, classify the screen as inconclusive and do not promote an
  implementation to the review branch.

Even a provisional result is not a general architecture decision. Confirm it
against at least one contrasting repository shape before production promotion.

## Observed screen limitation — 2026-08-12

The completed `api-worker` screen did not meet the semantic-success premise
needed to isolate output serialization: neither condition produced an exact
Deployment Model in its two primary trajectories. The retained primary traces
contain no repository-read or repository-search tool event. This is evidence
that the screen cannot attribute the failures to the final-output transport;
it is not evidence that every future agent must follow one fixed read sequence.

Accordingly, no output path is selected from this screen. A repeat must first
establish a representative semantically successful baseline, then compare the
two output transports without adding repair or changing the agent loop.

## Harness contingency

An alternative coding harness CLI may be evaluated only after the
production-equivalent OpenCode path fails the structured-intermediate
preflight. It must run *both* conditions with the same Solar model, fixture,
prompts, isolation, and outcome grader. This is a new harness baseline, so it
cannot be pooled with historical OpenCode results.

A Pi-agent implementation is a separate agent/harness comparison, not a
substitute baseline for this ablation. It changes the agent loop and tool
surface, and therefore requires its own ticket and evaluation design.

## Out of scope

- MCP introduction or tool-surface redesign.
- Changes to workload-boundary evidence or controller criteria.
- Broad repository-generalization claims.
- Any repair or correction turn, including validator-directed repair.
- A hard cap of four total provider/model calls.
