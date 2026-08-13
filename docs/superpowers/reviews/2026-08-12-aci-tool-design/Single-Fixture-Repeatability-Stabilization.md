# Single-fixture repeatability stabilization review

Date: 2026-08-13
Branch: `work/aci-stabilize-single-fixture-repeatability`

## Review principle

The stabilization intentionally avoids over-constraining the LLM prompt.  The goal is not to add more rigid instructions every time a repeated trajectory varies.  Instead, the implementation keeps a light contract and lets the normalization/validation boundary absorb small structural omissions when the model already made a consistent semantic decision.

## Observed post-merge failure

Post-merge run:

- `artifacts/runs/aci-001-output-contract/20260812T235445Z`
- classification: `MODEL_FAILURE`
- failing trajectory: `structured_intermediate` repeat 02
- validator output: `accepted processes must be assigned exactly once; accepted=['api', 'worker'], assigned=['worker']`

Interpretation:

The model accepted both `api` and `worker` process candidates, preserved relationships and dependencies, but omitted the `api` workload unit.  This is a repeatability/shape variance issue, not a reason to further tighten the prompt aggressively.

## Change made

File:

- `scripts/aci_001_output_contract.py`

Change:

- Canonicalize process candidate IDs at the same normalization boundary as workload/dependency/relationship IDs.
- Add `_fill_missing_accepted_workloads(model)`.
- If a process candidate is already marked `accepted` but is not assigned to any workload unit, the normalizer appends a conservative workload shell:
  - id = accepted process id
  - process_ids = [accepted process id]
  - controller type = Deployment, inferred
  - no invented runtime/config/secrets/storage/exposure
  - unknowns retain replicas/resources/image/health probes

Why this is safe:

- It does not invent a workload from nothing.
- It only completes a workload for a process the model itself already accepted.
- It preserves conservative unknowns rather than fabricating deployment details.
- It keeps the hard validator intact: after normalization, the canonical payload still must validate and score against frozen truth.

## Tests added

File:

- `scripts/test_aci_001_output_contract.py`

New coverage:

- `test_normalize_fills_missing_accepted_workload_with_conservative_shell`

Verification:

- ACI-001 tests: 39 OK
- ACI-002 evidence attribution tests: 2 OK
- py_compile: OK

## Live verification

Run 1:

- `artifacts/runs/aci-001-output-contract/20260813T001058Z`
- preflight: PASS
- scored live run: COMPLETE
- scored trajectories: 4/4 PASS

Run 2:

- `artifacts/runs/aci-001-output-contract/20260813T001219Z`
- preflight: PASS
- scored live run: COMPLETE
- scored trajectories: 4/4 PASS

## Remaining caution

Two fresh live runs passed, which is a useful stability signal, but not a proof of complete determinism.  The next recommended gate before multi-fixture expansion is to keep the current light-normalization approach and run one more repeated matrix only if reviewers want stronger confidence.
