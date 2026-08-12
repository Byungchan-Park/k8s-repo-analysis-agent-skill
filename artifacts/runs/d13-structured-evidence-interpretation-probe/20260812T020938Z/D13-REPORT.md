# D13 — Structured Evidence Interpretation Probe

## Result

`EVIDENCE_INTERPRETATION_UNSTABLE`

Neither structured-evidence arm produced a controller-correct, exact D04
diagnostic in every repetition.  The controller-rule arm improved to 2/3, but
did not establish the required stable effect.

## Preconditions

The fresh D13 preflight passed for all three conditions before any scored
trajectory started.  Each passed fixture integrity, isolated runtime setup,
OpenCode input readiness, terminal response, and a copied/readable Minimal
Boundary `SKILL.md`.  All nine scored trajectories started and left the
fixture unchanged.

## Conditions and evidence

- A — D12 control: deterministic inventory + Minimal Boundary rules.
- B — compact path-cited structured facts + Minimal Boundary rules.
- C — B + only the supplied controller-selection rules.

The deterministic summary records the Java JAR start command, Maven
artifact/packaging, bootstrap class, port 8080, `POSTGRES_URL` external
PostgreSQL configuration, persistence signal, and lack of a finite/scheduled
signal.  It contains no Kubernetes workload, boundary, or controller
conclusion; see `evidence-summary.json`.

## Aggregate measurements

| Condition | Workload correct | Controller correct | Exact contract | Completed | Tool calls | Additional repo reads | Stable |
|---|---:|---:|---:|---:|---:|---:|---|
| A — D12 control | 3/3 | 0/3 | 3/3 | 3/3 | 9 | 9 | no |
| B — structured evidence | 0/3 | 0/3 | 0/3 | 3/3 | 0 | 0 | no |
| C — B + controller rules | 2/3 | 2/3 | 2/3 | 3/3 | 1 | 0 | no |

Additional repository reads count only reads of the evaluated fixture after
the deterministic discovery step.  No condition made a failed repository
read.  The one C tool call was a non-repository support action; it did not
produce an additional fixture read.

## Interpretation

A selected the `orders` workload consistently but returned `unknown` for the
controller in all three runs.  B's raw answers all contained the intended
`orders` / `Deployment` YAML, but each wrapped it in a Markdown fence, so all
three violated the exact YAML-only D04 contract and are correctly scored as
unparseable.  C produced two exact `Deployment` diagnostics and one
prose-prefixed/fenced answer, yielding 2/3.

Under the requested scored metrics and 3/3 stability rule, the outcome is
therefore `EVIDENCE_INTERPRETATION_UNSTABLE`.  The traces suggest that the
remaining instability is primarily response-contract adherence rather than
repository exploration: B and C required no repository reads, and C's
controller semantics improved the accepted-result rate without making it
reliable.

No JPetStore or full-matrix trajectory was run.  The production Skill was not
modified.
