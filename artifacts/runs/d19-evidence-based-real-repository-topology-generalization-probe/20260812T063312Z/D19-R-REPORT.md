# D19-R — Real-Repository Topology Generalization Scored Run

## Per-repository A/B results

| Repository | A: workload exact / controller / external | B: workload exact / controller / external | A/B workload P/R | Stability | Boundary anomalies |
|---|---|---|---|---|---|
| repo-01 | 0/2 · 0/2 · 2/2 | 1/2 · 1/2 · 2/2 | A 0.00/0.00; B 0.50/0.50 | unstable (fixed 1/2 split; no extra runs) | fabricated 3; missed 3; over 0; under 0 |
| repo-02 | 0/2 · 0/2 · 0/2 | 0/2 · 0/2 · 0/2 | A 0.50/1.00; B 0.50/1.00 | unstable (fixed 1/2 split; no extra runs) | fabricated 4; missed 0; over 4; under 0 |
| repo-03 | 2/2 · 0/2 · 2/2 | 2/2 · 2/2 · 2/2 | A 1.00/1.00; B 1.00/1.00 | stable | fabricated 0; missed 0; over 0; under 0 |
| repo-04 | 0/2 · 0/2 · 0/2 | 0/2 · 0/2 · 0/2 | A 0.50/1.00; B 0.50/1.00 | stable | fabricated 8; missed 0; over 8; under 0 |

## Aggregate classification

`MODEL_INSTABILITY` — repo-02 structured-evidence-only split across its fixed two repetitions; no additional repetition was run.

## Primary comparison

- Controller accuracy: A 0/8 → B 3/8 (+3).
- Exact workload-boundary accuracy: A 2/8 → B 3/8 (+1).
- Interpretation: The fixed A/B results do not support attributing a workload-boundary improvement to the Deployment criterion.

## Anomalies

- Harness: none; the host smoke passed and all 16 trajectories completed with unchanged snapshots.
- Evidence: none; all frozen-source, snapshot-hash, readability, provenance, and leakage checks passed before scoring.
- Model/contract anomalies (all exact per-run values are in `run-summary.json`):
  - repo-01 structured-evidence-only repeat 1: workload exact=False; controller=False; external=True; semantic YAML=False; contract=True; fabricated=1; missed=1.
  - repo-01 structured-evidence-only repeat 2: workload exact=False; controller=False; external=True; semantic YAML=False; contract=True; fabricated=1; missed=1.
  - repo-02 structured-evidence-only repeat 1: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=1; missed=0.
  - repo-02 structured-evidence-only repeat 2: workload exact=False; controller=False; external=False; semantic YAML=False; contract=False; fabricated=1; missed=0.
  - repo-03 structured-evidence-only repeat 1: workload exact=True; controller=False; external=True; semantic YAML=False; contract=True; fabricated=0; missed=0.
  - repo-03 structured-evidence-only repeat 2: workload exact=True; controller=False; external=True; semantic YAML=False; contract=True; fabricated=0; missed=0.
  - repo-04 structured-evidence-only repeat 1: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=2; missed=0.
  - repo-04 structured-evidence-only repeat 2: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=2; missed=0.
  - repo-01 structured-evidence-deployment-criterion repeat 1: workload exact=False; controller=False; external=True; semantic YAML=False; contract=True; fabricated=1; missed=1.
  - repo-02 structured-evidence-deployment-criterion repeat 1: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=1; missed=0.
  - repo-02 structured-evidence-deployment-criterion repeat 2: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=1; missed=0.
  - repo-04 structured-evidence-deployment-criterion repeat 1: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=2; missed=0.
  - repo-04 structured-evidence-deployment-criterion repeat 2: workload exact=False; controller=False; external=False; semantic YAML=False; contract=True; fabricated=2; missed=0.

## Protocol records

- Frozen D19-F evidence and provenance were copied into this run before the smoke check and before the first scored trajectory.
- The one host-context OpenCode readiness smoke is retained in `smoke/`; the already validated eight-condition readiness record is referenced in `prior-host-preflight.json`.
- Per-run `run.json`, `score.json`, `model-output.txt`, `terminal.log`, and `stderr.log` retain raw outputs and traces. No extra repetitions were run.
