# Post-merge verification and artifact inventory

Date: 2026-08-12
Branch: `work/post-merge-aci-verification`
Base verified: `origin/eval/aci-001-output-contract` at `ff4f76900da147003e287d4f218d108be6e93aaf`

## 1. Post-merge verification

Commands executed:

- `PYTHONPATH=. python scripts/test_aci_001_output_contract.py`
- `PYTHONPATH=. python scripts/test_aci_002_evidence_attribution.py`
- `PYTHONPATH=. python -m py_compile scripts/aci_001_output_contract.py scripts/run_aci_001_output_contract_screen.py scripts/score_ablation.py scripts/handoff_model.py`
- `python scripts/run_aci_001_output_contract_screen.py --opencode /opt/data/.npm-global/bin/opencode --timeout 300`

Results:

- ACI-001 unit tests: 38 OK
- ACI-002 evidence attribution tests: 2 OK
- Python compile: OK
- Solar/OpenCode preflight: PASS
- Solar/OpenCode scored live run: MODEL_FAILURE

Live run artifact:

- `artifacts/runs/aci-001-output-contract/20260812T235445Z`

Failure details:

- Overall classification: `MODEL_FAILURE`
- Scored primary trajectories: 4
- Passing trajectories: 3
- Failing trajectory: `structured_intermediate` repeat 02
- Failure reason: `canonical payload validation failed`
- Validator output: `INVALID: accepted processes must be assigned exactly once; accepted=['api', 'worker'], assigned=['worker']`

Interpretation:

The post-merge unit-level verification is healthy, but the live Solar E2E run is still nondeterministic under repeated scored execution.  The failing structured-output sample preserved the relationship and dependency graph, but omitted the `api` workload unit while retaining `api` as an accepted process candidate.  This is now correctly detected by the canonical validator.

## 2. Artifact inventory

Tracked representative artifacts already in git:

- `artifacts/runs/aci-001-output-contract/20260812T231503Z` — PR #2 evidence, stricter evaluator catches hidden failure, `MODEL_FAILURE`
- `artifacts/runs/aci-001-output-contract/20260812T232953Z` — PR #3 evidence, Solar canonical output stabilization, `COMPLETE`

New untracked post-merge artifact:

- `artifacts/runs/aci-001-output-contract/20260812T235445Z` — post-merge verification, `MODEL_FAILURE`, useful evidence for live nondeterminism

Untracked intermediate exploration artifacts moved out of the normal artifact tree:

- `.tmp-untracked-runs/20260812T231019Z` — `MODEL_FAILURE`, relationship set missing
- `.tmp-untracked-runs/20260812T231148Z` — `MODEL_FAILURE`, partial pass after relationship prompt update
- `.tmp-untracked-runs/20260812T231319Z` — `MODEL_FAILURE`, partial pass after rejected-candidate prompt update

Recommendation:

- Keep `20260812T235445Z` as evidence for post-merge nondeterminism if the next task is to stabilize repeated Solar E2E runs.
- Do not commit `.tmp-untracked-runs/*` unless a reviewer explicitly asks for the intermediate prompt-debugging trail.
- Do not delete untracked artifacts without explicit approval.

## 3. Next backlog direction

Before expanding to multi-fixture evaluation, the immediate blocker is repeated-run stability on the single `api-worker` fixture.  The next development task should be:

- make structured-output runs consistently assign every accepted process exactly once;
- add a targeted unit test or normalization guard for missing workload units when accepted process candidates exist;
- rerun Solar/OpenCode scored live E2E until repeated runs are stable under the stricter gate.

After single-fixture repeat stability is restored, proceed to multi-fixture evaluation.
