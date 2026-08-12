# ACI-003 — Evaluate deterministic evidence delivery before choosing MCP

**Priority:** P1  
**State:** Static precheck complete; live evaluation blocked by missing OpenCode  
**Type:** Vertical slice / architecture experiment  
**Dependencies:** ACI-001 and ACI-002 designs must define the tested output and
evidence contracts; their implementations are not required unless needed by a
condition.

## User outcome

The selected agent interface gives the model enough repository evidence to
make correct deployment decisions without unnecessary context, redundant file
reads, or missed evidence.

## Question

Should deterministic runtime evidence be supplied automatically at analysis
start, exposed through a read-only MCP tool, or omitted in favor of generic
filesystem exploration?

## Conditions

1. **Automatic evidence bundle** — runtime supplies a compact summary and
   provenance references before the model acts.
2. **Read-only evidence tool** — model may request scoped evidence when useful.
3. **Filesystem baseline** — model uses only the existing generic tools.

## Required task shapes

- Single-process monolith.
- Frontend plus backend application.
- Root-context API plus worker.
- Compose application with database or cache.
- Repository with no container configuration.
- Existing Kubernetes repository.
- Prebuilt first-party image without a repository-local build context.

## Measures

Primary measure: correct workload boundaries and controller classifications.

Supporting measures: raw output validity, evidence-grounded claims, invalid
tool calls, repeated reads, evidence omissions, context size, latency, and
non-convergence.

## Acceptance criteria

- Every condition receives the same task goal and outcome grader.
- Each condition passes its own host-execution preflight before scored trials.
- Multiple trials are used where reliability matters.
- The report distinguishes harness failures from model outcomes.
- The selected approach wins on outcome quality or demonstrates a measurable
  operational advantage without degrading it.

## Decision rule

Do not add MCP solely because it reduces initial prompt size. Prefer automatic
evidence delivery unless the read-only tool produces equal-or-better task
outcomes with materially better context or operational characteristics.
