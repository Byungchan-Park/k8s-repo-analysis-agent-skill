# D13 — Structured Evidence Interpretation Probe (superseded)

This root used a B/C prompt that did not explicitly state the common task to
identify the production process. It is retained as raw evidence only and is
superseded by the corrected, fresh-preflight run at `20260812T020938Z`.

## Result

`EVIDENCE_INTERPRETATION_UNSTABLE`

The structured evidence removed all agent repository exploration in B and C,
but did not produce a stable exact D04 diagnostic.  Adding only the requested
controller-selection rules yielded one correct C response, not a reproducible
3/3 controller result.  Therefore the data does not support either
`STRUCTURED_EVIDENCE_SUFFICIENT` or `CONTROLLER_RULES_REQUIRED`.

## Preconditions

Before scored work began, condition-specific preflight passed for all three
arms.  Each check confirmed fixture integrity, OpenCode and provider
availability, an isolated input-ready runtime, a terminal response, and a
copied/readable Minimal Boundary `SKILL.md`.  All nine scored trajectories
then started; the fixture remained unchanged in every trajectory.

## Conditions

- A — D12 control: deterministic inventory + unchanged Minimal Boundary rules.
- B — structured evidence + unchanged Minimal Boundary rules.
- C — B plus only the supplied controller-selection semantics.

The deterministic facts included the Java JAR production command, Maven
artifact/packaging, bootstrap class, port 8080, `POSTGRES_URL` external
PostgreSQL configuration, and absence of a finite/scheduled signal.  Every
fact and its source path is retained in `evidence-summary.json`; the extractor
made no Kubernetes workload, boundary, or controller conclusion.

## Aggregate measurements

| Condition | Workload correct | Controller correct | Exact contract | Completed | Tool calls | Additional repo reads | Stable |
|---|---:|---:|---:|---:|---:|---:|---|
| A — D12 control | 2/3 | 2/3 | 2/3 | 3/3 | 8 | 7 | no |
| B — structured evidence | 0/3 | 0/3 | 0/3 | 2/3 | 0 | 0 | no |
| C — B + controller rules | 1/3 | 1/3 | 1/3 | 3/3 | 0 | 0 | no |

Additional repository reads count only target-repository reads observed after
the deterministic discovery step; Skill support reads are excluded.  No arm
had a failed repository read.  B had one response timeout.

## Interpretation

Solar generally inferred the intended `orders`/`Deployment` answer from the
structured facts, including in C.  However B emitted explanatory prose and
YAML fences (or timed out), while C produced one exact answer, one fenced
answer, and one prose-prefixed answer.  The supplied controller rules thus
show a one-run semantic success but do not establish reliable controller
selection under the tiny contract.

This is evidence/output interpretation instability, not a harness failure:
all D13 preflights passed and the traces preserve the raw terminal responses.
No JPetStore or full-matrix trajectory was run.  The production Skill was not
modified.
