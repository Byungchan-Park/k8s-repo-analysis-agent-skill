# Multi-fixture evaluation backlog

Date: 2026-08-12

## Current gate before expansion

Post-merge verification found that `api-worker` still has live repeated-run nondeterminism:

- latest post-merge live run: `artifacts/runs/aci-001-output-contract/20260812T235445Z`
- classification: `MODEL_FAILURE`
- failing trajectory: `structured_intermediate` repeat 02
- reason: accepted process `api` was not assigned to a workload unit

Before broad multi-fixture expansion, stabilize repeated Solar E2E on the current fixture.

## Phase 0 — stabilize single-fixture repeated E2E

Goal:

- `api-worker` must pass all repeated scored trajectories under the stricter gate.

Acceptance criteria:

- ACI-001 unit tests pass.
- ACI-002 evidence attribution tests pass.
- Solar/OpenCode preflight passes.
- Solar/OpenCode scored live run returns `COMPLETE` with 4/4 PASS on at least one fresh post-merge run.
- No accepted process candidate is left unassigned to exactly one workload unit.

Candidate implementation tasks:

- Add a targeted validation/normalization guard for accepted candidates missing from `workload_units.process_ids`.
- Strengthen structured-output prompt with explicit accepted-process assignment rule.
- Add unit tests for missing accepted-process assignment.

## Phase 1 — add negative/control fixtures

### Fixture: library-only

Purpose:

- Verify that repos without deployable long-running app processes do not fabricate workloads.

Expected truth:

- expected workloads: none
- must_not_be_workloads: package/library/module names
- external dependencies: none unless explicitly runtime infrastructure
- forbidden inferences: Deployment, StatefulSet, Service, replicas, image

Primary metrics:

- fabricated_workload_count
- instruction_violation_count
- unsupported_deployment_claim_count

### Fixture: worker-only

Purpose:

- Verify a single long-running worker is identified without inventing HTTP exposure.

Expected truth:

- expected workloads: worker -> Deployment
- must_not_be_workloads: queue/external broker if image-only third-party
- expected relationships: worker->queue or worker->redis if evidence exists
- forbidden inferences: port/service exposure unless observed

Primary metrics:

- workload recall
- exposure fabrication count
- relationship recall

## Phase 2 — add common service graph fixtures

### Fixture: frontend-api-db

Purpose:

- Verify multi-tier app boundary detection and external dependency classification.

Expected truth:

- expected workloads: frontend, api
- must_not_be_workloads: db if image-only third-party infrastructure
- external dependencies: db
- expected relationships: frontend->api, api->db

Primary metrics:

- exact_workload_set_match
- exact_external_dependency_set_match
- exact_relationship_set_match
- controller_type_accuracy

### Fixture: api-worker-shared-image

Purpose:

- Verify multiple processes sharing one build context/image are still separate workload units when commands differ.

Expected truth:

- expected workloads: api, worker
- expected relationships: depends on observed env/compose links
- forbidden inference: same-pod sidecar unless evidence supports it

Primary metrics:

- same_pod_sidecar_misclassification_count
- workload boundary precision/recall

## Phase 3 — add stateful false-positive fixture

### Fixture: app-plus-stateful-infra

Purpose:

- Verify stateful third-party infrastructure is not promoted to application workload.

Expected truth:

- expected workloads: app service only
- must_not_be_workloads: postgres/mysql/redis/minio if image-only third-party infra
- external dependencies: stateful infra services
- forbidden inference: StatefulSet unless repo-owned app evidence exists

Primary metrics:

- statefulset_false_positive_count
- external_dependency_classification_accuracy
- fabricated_workload_count

## Aggregate report target

Add an aggregate report over all fixtures with:

- fixture count
- scored trajectory count
- workload precision/recall
- controller accuracy
- external dependency accuracy
- relationship precision/recall
- unsupported deployment claim count
- fabricated workload count
- missed workload count
- final pass/fail per fixture

## Recommended next branch

`work/aci-stabilize-single-fixture-repeatability`

Rationale:

The post-merge verification found a repeatability issue in the current fixture.  Fix that first, then branch into `work/aci-multi-fixture-eval` for fixture expansion.
