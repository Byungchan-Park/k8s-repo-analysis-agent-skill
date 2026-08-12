# Solar single E2E verification

## Scope

One host-context OpenCode trajectory against `upstage/solar-pro2`, using the
existing D21 topology diagnostic contract and frozen repo-04 evidence. This is
one scored repetition, not a repeated matrix or a handoff-schema evaluation.

## Preflight

`PASS` — isolated runtime, repo-04 fixture, frozen evidence, OpenCode input
readiness, terminal response, provider credential, and snapshot integrity all
passed. The scored run started only after this fresh preflight.

## Scored result

The trajectory completed in 45.9 seconds without tool calls and left the
snapshot unchanged. Its raw response appended prose after diagnostic YAML, so
the raw contract was invalid. The fixed semantic normalization recovered the
leading YAML.

Semantic topology/controller result: **not correct**. Solar selected
`api`, `worker`, and `flower` as Deployments and retained only `redis` as an
external dependency. This creates one fabricated workload (`flower`), has
workload precision 0.667 and recall 1.0, and reproduces the documented Flower
ownership limitation. No tuning or additional trajectory was run.

## Evidence

- Preflight: `preflight-summary.json`
- Run and scores: `run-summary.json`, `repo-04/repeat-01/run.json`, and
  `repo-04/repeat-01/score.json`
- Raw response and terminal trace: `repo-04/repeat-01/model-output.txt` and
  `repo-04/repeat-01/terminal.log`
