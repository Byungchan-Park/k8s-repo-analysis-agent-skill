# D03 — Finalization Rescue Probe

Fixture: `single-java-monolith` only.  Model: `upstage/solar-pro3`.

The native first turn was retained separately from a possible same-session
rescue.  The rescue instruction was identical for both conditions and was sent
once only after a completed native response that was not schema-valid:

> Return the Deployment Model now. Output only YAML matching the required schema. Do not perform any more repository exploration.

| Condition | Repeat | Native YAML parseable | Native schema-valid | Rescue sent | Rescue YAML parseable | Rescue schema-valid | Post-rescue tool attempts | Valid-rescue boundary correctness |
|---|---:|---|---|---|---|---|---|---|
| Minimal | 1 | yes | no | yes | yes | no | no | N/A |
| Minimal | 2 | no | no | yes | no | no | no | N/A |
| Minimal | 3 | N/A (300 s timeout) | no | no | N/A | no | N/A | N/A |
| Full | 1 | yes | no | yes | yes | no | no | N/A |
| Full | 2 | no | no | yes | no | no | no | N/A |
| Full | 3 | no | no | yes | no | no | no | N/A |

Native valid completions: Minimal `0/3`; Full `0/3`.

Rescued valid completions: Minimal `0/2` eligible rescues (`0/3` runs);
Full `0/3` eligible rescues (`0/3` runs).  Rescued completions are not counted
as native successes.

No rescued response was schema-valid, so there are no valid rescued outputs on
which to assess workload-boundary correctness.

All six evaluated fixture snapshots were unchanged.  The Full observation
records are in `20260811T161651Z/run-summary.json`; the Minimal observation
records are in the sibling D03 root
`../d03-finalization-rescue/20260811T160911Z/run-summary.json`.

The `d03-finalization-rescue/20260811T161620Z` Full records are excluded: full
Skill installation failed before OpenCode started because the initial probe
runtime path exceeded Windows path limits.  They are setup failures, not model
observations.
