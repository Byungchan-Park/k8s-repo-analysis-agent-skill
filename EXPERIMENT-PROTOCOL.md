# Experiment Harness Protocol

Use this protocol for every live repeated evaluation. It prevents a condition-
specific harness defect from being repeated and reported as model evidence.

## Required execution gate

1. Read the most recent experiment report and `preflight-summary.json` before
   starting a related experiment.
2. Run one preflight for **every** condition before any scored repetition.
3. Start the repeated matrix only when every condition reports `PASS`.
4. If any preflight reports `HARNESS_FAILURE`, fix the harness and run a fresh
   preflight. Do not reuse or aggregate partial scored runs.

`scripts/run_d11_minimal_exploration_policy_probe.py` enforces this gate by
default. Use `--preflight-only` to verify only the harness.

## Preflight checks

Every condition must verify:

- the requested fixture exists and remains unchanged;
- the configured OpenCode executable and provider credential are available;
- a fresh isolated runtime can start OpenCode and reach the input-ready state;
- a short no-repository-inspection probe receives a terminal response;
- for a Skill condition, the copied `SKILL.md` exists and is readable from its
  isolated configuration directory.

Keep disposable runtimes under a short path such as `artifacts/d11rt`; do not
copy Skills beneath deep per-run trace directories on Windows.

## Result classification

- `HARNESS_FAILURE`: setup, path, copy, permission, startup, or fixture-
  integrity failure. It is not a model trajectory and is excluded from all
  scored denominators.
- Model failure: a preflight-passing scored trajectory completes but misses the
  requested correctness, contract, or policy metric.
- `UNAVAILABLE`: a required external dependency is absent before a live
  trajectory can start. Treat it as a blocked experiment, not model evidence.

Store `preflight-summary.json`, prompt/output/terminal traces, and the scored
`run-summary.json` under the same timestamped experiment root. New sessions
must use those records as the starting context.
