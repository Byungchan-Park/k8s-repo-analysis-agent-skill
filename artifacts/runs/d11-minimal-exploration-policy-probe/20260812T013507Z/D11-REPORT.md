# D11 — Minimal Exploration Policy Probe

## Result

`OPEN_EXPLORATION_STILL_UNSTABLE`

D10 is reclassified as `OPEN_EXPLORATION_UNSTABLE`.  On the only requested
fixture, the compact exploration policy did not recover the stable behavior
seen in D10's fixed-evidence arm, and adding the existing Minimal Boundary
Skill did not make the guided exploration trajectories reliable.

## Design

- Fixture: `single-java-monolith` only.
- Model/runtime: `upstage/solar-pro2` in an isolated OpenCode mini PTY.
- Contract: the unchanged tiny D04 diagnostic YAML contract.
- Repetitions: three live runs per condition.
- A: no Skill and unrestricted exploration.
- B: no Skill and only the supplied compact exploration policy.
- C: the same policy plus the pre-existing `k8s-workload-boundaries-minimal`
  Skill. No production Skill was installed or modified.

A stable run had to complete, return parseable YAML matching the exact D04
shape, identify `orders` with controller `Deployment`, and make no explicit
failed speculative Read in the terminal trace.

## Aggregate measurements

| Condition | Workload correct | Controller correct | Completed | Exact contract | Files read | Tool calls | Failed/speculative reads | Stable |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| A — open baseline | 1/3 | 0/3 | 3/3 | 2/3 | 7 | 7 | 5 | no |
| B — minimal exploration | 0/3 | 0/3 | 3/3 | 3/3 | 0 | 0 | 0 | no |
| C — policy + Minimal Boundary Skill | 0/3 | 0/3 | 3/3 | 0/3 | 0 | 0 | 0 | no |

Terminal counts are observed counts only; they do not infer hidden tool use.
The full per-run outputs, traces, scores, prompts, and runtime metadata are in
this directory's condition subdirectories and `run-summary.json`.

## Interpretation

The fixed-evidence benefit was not recovered. B was not reliable, and C did
not produce an exact-contract, correct workload/controller result in any
trial. Therefore there is no evidence on this fixture that the compact policy
is sufficient, nor evidence that Minimal Boundary rules rescue it.

No JPetStore trajectory or full matrix was run.
