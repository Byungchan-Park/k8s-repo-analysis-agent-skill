# ACI PR Review Guide: evaluation gates before Solar output stabilization

Date: 2026-08-12

## Purpose

This review guide explains why the current ACI work is split into two pull requests:

1. PR #2 tightens the evaluation framework so hidden semantic failures are detected.
2. PR #3 stabilizes Solar output so it passes those stricter gates.

The split is intentional.  PR #2 is about evaluator correctness; PR #3 is about model-output contract stability.

## Pull requests

### PR #2 — evaluation framework improvement

URL: https://github.com/devRonPark/k8s-repo-analysis-agent-skill/pull/2

Head branch: `Byungchan-Park:work/aci-eval-framework-improvements`

Key commit:

- `8475737 test: tighten ACI semantic scoring gates`

Intent:

- Add relationship scoring against frozen ground truth.
- Include `exact_relationship_set_match` in the semantic pass gate.
- Include `unsupported_deployment_claim_count == 0` in the pass gate.
- Preserve a live Solar/OpenCode run that demonstrates the stricter evaluator catching a hidden failure.

Representative evidence:

- `artifacts/runs/aci-001-output-contract/20260812T231503Z`

Result:

- Preflight: PASS
- Scored live run: MODEL_FAILURE
- Denominator: 4 scored primary trajectories
- Outcome: 3/4 PASS, 1/4 FAIL

Failure caught by PR #2:

- `freeform_normalized` repeat 02 returned semantically plausible but contract-incompatible IDs:
  - external dependency ID drifted from `redis` to `redis-external`
  - relationship endpoints drifted from `api->redis`, `worker->redis` to deployment/dependency aliases
- The model correctly found `api` and `worker` as workloads, but failed the stricter canonical graph contract.

Why this PR should be reviewed first:

- Without PR #2, the system can report PASS even when dependency graph IDs drift.
- PR #2 makes the evaluation answer the user's concern: extraction is not enough; the output must match a frozen truth set.

### PR #3 — Solar output stabilization

URL: https://github.com/devRonPark/k8s-repo-analysis-agent-skill/pull/3

Head branch: `Byungchan-Park:work/aci-solar-canonical-output`

Key commit:

- `d3814f3 fix: canonicalize ACI Solar output node ids`

Intent:

- Strengthen the prompt so Solar preserves canonical IDs:
  - workload IDs: `api`, `worker`
  - external dependency ID: `redis`
  - relationships: `api->redis`, `worker->redis`
- Canonicalize common aliases at the output-normalization boundary:
  - `api-deployment` -> `api`
  - `worker-deployment` -> `worker`
  - `redis-external` -> `redis`
- Normalize relationship endpoint aliases before final scoring.

Representative evidence:

- `artifacts/runs/aci-001-output-contract/20260812T232953Z`

Result:

- Preflight: PASS
- Scored live run: COMPLETE
- Denominator: 4 scored primary trajectories
- Outcome: 4/4 PASS

Why this PR comes after PR #2:

- PR #3 fixes the canonical ID failure that PR #2 exposed.
- PR #3 currently includes PR #2 changes because the GitHub base branch is `eval/aci-001-output-contract`; after PR #2 merges, PR #3 should be retargeted or rebased so its diff shows only the output-stabilization changes.

## Ground truth used for both PRs

File: `evals/ground-truth/api-worker.json`

Frozen truth:

- expected workloads:
  - `api` -> `Deployment`
  - `worker` -> `Deployment`
- must not be workloads:
  - `redis`
  - `queue`
  - `app`
- external dependencies:
  - `redis`
- expected relationships:
  - `api->redis`
  - `worker->redis`
- forbidden inferences:
  - replicas
  - resources
  - probe
  - image
  - StatefulSet
- intentionally unknown:
  - replica count
  - resource limits
  - health probe
  - image name

## Recommended review order

1. Review PR #2 first.
   - Confirm that relationship and unsupported-claim gates belong in the evaluator.
   - Confirm that the retained failing run is acceptable evidence for stricter scoring.
2. Merge PR #2 if accepted.
3. Retarget or rebase PR #3 onto the updated base.
4. Review PR #3 as the Solar output stabilization change.
   - Confirm that prompt-level canonical ID rules are acceptable.
   - Confirm that normalization aliases are limited and explicit.
   - Confirm that the 4/4 PASS run is valid under the stricter gate.

## Reviewer notes

- PR #2 deliberately contains a failing live run. That is not a regression in the PR; it is the evidence that the stricter evaluator detects a previously hidden failure.
- PR #3 deliberately contains a passing live run under the stricter evaluator. That is the evidence that canonical ID stabilization addresses the detected failure.
- The two PRs should not be evaluated as equivalent. PR #2 asks, "Are we scoring the right things?" PR #3 asks, "Can Solar satisfy the stricter scoring contract?"
